"""Versioned S5–S14 workspaces, bound to the previous lesson and native build evidence."""
from __future__ import annotations

import base64
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
import stat
import threading
import zipfile

import modern_projects
import qt_build
import qt_deploy
import s4_project
from software_track import TrackError, digest, read_project, write_project

# Limit native compilers without holding a state lock across a build. Nested reads
# only go backwards to prerequisites, never to dependent lessons.
_BUILD = threading.Lock()


class DesktopLesson:
    def __init__(self, stage, prerequisite):
        self.stage = stage
        self.name = f"S{stage}"
        self.prerequisite = prerequisite
        self.state = f".software-s{stage}.json"
        self.options = qt_build.OPTIONS[stage]
        self.fields = qt_build.fields(stage)
        self.app = "ReadLog" if stage == 14 else "TaskBook"
        self.archive = f".software-s{stage}.package" if stage in (13, 14) else None
        self.lock = threading.Lock()
        self.material = digest([self.options, qt_build.TOKEN.pattern,
                                qt_build.sources(stage, qt_build.solution(stage))])

    def _validate(self, answers):
        if not isinstance(answers, dict) or answers.keys() != set(self.fields):
            raise TrackError(400, f"请提交完整的 {self.name} 练习。")
        for value in answers.values():
            if not isinstance(value, str) or len(value) > 320 or any(
                    (ord(c) < 32 and c != "\t") or 0xD800 <= ord(c) <= 0xDFFF for c in value):
                raise TrackError(400, "每处限一行代码，最多 320 字。")
        if self.stage == 14 and answers["threshold"] not in ("", "50", "80", "90"):
            raise TrackError(400, "请选择有效的超限阈值。")
        return answers

    def _current(self, root: Path):
        previous = self.prerequisite.load(root)
        if previous["status"] != "PASS":
            raise TrackError(409, f"请先通过 S{self.stage - 1}。{self.name} 草稿已保留。")
        initial = dict(answers=dict.fromkeys(self.fields, ""), build=None, png="")
        record = read_project(root / self.state, self.name, initial, self._validate, ("build",))
        if not isinstance(record["png"], str):
            raise TrackError(400, "预览记录损坏，原文件已保留。")
        return previous, record

    def _key(self, parent, answers):
        # Screenshot bytes and compiler logs may change on an identical rebuild.
        # Keep those in the download/optimistic-lock revision, not in lesson credit.
        return digest([parent.get("content_revision", parent["revision"]), self.material, answers])

    def _view(self, parent, record):
        answers, report = record["answers"], record["build"]
        feedback = []
        status = "DRAFT" if any(answers.values()) else "NEW"
        if report:
            if report["key"] != self._key(parent, answers):
                status = "STALE"
            else:
                packaged = not self.archive or re.fullmatch("[a-f0-9]{64}", str(report.get("archive_sha256")))
                status = "PASS" if report["ok"] and record["png"] and packaged else "REVISE"
                feedback.append(dict(field="build", ok=report["ok"], message=report["message"], log=report["log"]))
        return dict(revision=digest([parent["revision"], self.material, record]),
                    content_revision=self._key(parent, answers), answers=answers, status=status,
                    feedback=feedback, options=self.options, tips=qt_build.TIPS[self.stage],
                    template=qt_build.template(self.stage), filename=qt_build.filename(self.stage))

    def load(self, root: Path):
        with self.lock:
            return self._view(*self._current(root))

    def submit(self, root: Path, action: str, payload: dict):
        if action not in ("save", "check"):
            raise TrackError(404, "未知的桌面工程操作。")
        if not isinstance(payload, dict) or payload.keys() != {"answers", "revision"}:
            raise TrackError(400, "请提交本课实现和当前版本。")
        answers = self._validate(payload["answers"])

        def snapshot():
            parent, record = self._current(root)
            if self._view(parent, record)["revision"] != payload["revision"]:
                raise TrackError(409, "前置工程或当前草稿已经更新。请复制本页改动，再重新读取。")
            return parent, record

        with self.lock:
            parent, old = snapshot()
            if action == "save":
                if old["answers"] == answers:
                    return self._view(parent, old)
                stale = dict(old["build"], key="stale") if old["build"] else None
                record = dict(answers=answers, build=stale, png="")
                write_project(root / self.state, self.name, record)
                return self._view(parent, record)

        if not _BUILD.acquire(blocking=False):
            raise TrackError(409, "另一项桌面工程正在构建，请稍后重试。")
        try:
            result = qt_build.verify(self.stage, answers)
            with self.lock:
                parent, _ = snapshot()
                report = dict(ok=result["ok"], log=result["log"], message=result["message"],
                              key=self._key(parent, answers))
                if self.archive and result["ok"]:
                    data = result.get("archive")
                    if not isinstance(data, bytes) or not 0 < len(data) <= qt_build.MAX_ARCHIVE:
                        raise TrackError(500, "未生成有效的应用包，请重新构建。")
                    report["archive_sha256"] = hashlib.sha256(data).hexdigest()
                    report["archive_name"] = qt_deploy.archive_name(self.app)
                    try:
                        modern_projects.atomic_write(root / self.archive, data)
                    except (OSError, modern_projects.ProjectError) as exc:
                        raise TrackError(500, "无法保存应用包，请检查工作区权限和可用空间。") from exc
                record = dict(answers=answers, build=report, png=result["png"])
                write_project(root / self.state, self.name, record)
                return self._view(parent, record)
        finally:
            _BUILD.release()

    def _checked(self, root, revision):
        parent, record = self._current(root)
        view = self._view(parent, record)
        if view["status"] != "PASS" or view["revision"] != revision:
            raise TrackError(409, f"请先通过当前版本的 {self.name} 桌面测试。")
        return parent, record

    def preview(self, root: Path, revision: str) -> bytes:
        with self.lock:
            _, record = self._checked(root, revision)
            try:
                image = base64.b64decode(record["png"], validate=True)
                if not image.startswith(qt_build.PNG) or not 32 < len(image) < qt_build.MAX_PNG:
                    raise ValueError
                return image
            except ValueError as exc:
                raise TrackError(400, "请重新运行测试生成窗口截图。") from exc

    def package(self, root: Path, revision: str) -> bytes:
        if not self.archive:
            raise TrackError(404, "本课不提供应用包。")
        with self.lock:
            _, record = self._checked(root, revision)
            path = root / self.archive
            try:
                modern_projects.native_path_guard(path)
                flags = os.O_BINARY if os.name == "nt" else os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(path, os.O_RDONLY | flags), "rb") as stream:
                    info = os.fstat(stream.fileno())
                    modern_projects.native_path_guard(path)
                    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                            not os.path.samestat(info, path.lstat()) or not 0 < info.st_size <= qt_build.MAX_ARCHIVE):
                        raise ValueError
                    data = stream.read(info.st_size + 1)
                report = record["build"]
                if (report.get("archive_name") != qt_deploy.archive_name(self.app) or
                        hashlib.sha256(data).hexdigest() != report["archive_sha256"]):
                    raise ValueError
                return data
            except (OSError, ValueError, modern_projects.ProjectError) as exc:
                raise TrackError(409, "当前平台的应用包缺失或已改变，请重新构建。") from exc

    def download(self, root: Path, revision: str) -> bytes:
        with self.lock:
            parent, record = self._checked(root, revision)
            if self.stage == 14:
                target = BytesIO()
                with zipfile.ZipFile(target, "w") as dst:
                    for path, source in qt_build.sources(14, record["answers"]).items():
                        dst.writestr(zipfile.ZipInfo("readlog/" + path), source.encode(),
                                     compress_type=zipfile.ZIP_DEFLATED)
                return target.getvalue()
            previous = self.prerequisite.download(root, parent["revision"])
        # Only replace files owned by this exercise. Do not unpack, execute or
        # otherwise trust project text or paths from a downloaded ZIP.
        files = qt_build.sources(self.stage, record["answers"])
        target = BytesIO()
        allowed = {"todo/" + path for path in (".git/HEAD", ".git/index", ".git/config", ".git/refs/heads/main",
                                                ".git/refs/heads/feature/demo", ".gitignore", "requirements.md",
                                                "docs/design.md")}
        replaced = {"todo/" + path for path in files}
        try:
            with zipfile.ZipFile(BytesIO(previous)) as src, zipfile.ZipFile(target, "w") as dst:
                names = src.namelist()
                if len(names) != len(set(names)) or sum(item.file_size for item in src.infolist()) > 2**20:
                    raise ValueError
                for path, content in qt_build.core().items():
                    if path != "CMakeLists.txt" and src.read("todo/" + path) != content.encode():
                        raise ValueError
                for name in names:
                    if name in allowed or re.fullmatch(r"todo/\.git/objects/[0-9a-f]{2}/(?:[0-9a-f]{38}|[0-9a-f]{62})", name):
                        dst.writestr(zipfile.ZipInfo(name), src.read(name), compress_type=zipfile.ZIP_DEFLATED)
                    elif name not in replaced:
                        raise ValueError
                for path, source in files.items():
                    dst.writestr(zipfile.ZipInfo("todo/" + path), source.encode(), compress_type=zipfile.ZIP_DEFLATED)
        except (KeyError, ValueError, zipfile.BadZipFile) as exc:
            raise TrackError(409, "上游源码与实际构建版本不符，请重新验收。") from exc
        return target.getvalue()


LESSONS = {}
_previous = s4_project
for _stage in range(5, 15):
    _previous = LESSONS[f"s{_stage}"] = DesktopLesson(_stage, _previous)

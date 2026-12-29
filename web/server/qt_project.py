"""Versioned S5–S11 workspaces, bound to the previous lesson and native build evidence."""
from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
import re
import threading
import zipfile

import qt_build
import s4_project
from software_track import TrackError, digest, read_project, write_project

# Limit native compilers without holding a state lock across a build. Nested reads
# only go backwards (S8 to S4), never from a prerequisite to its dependants.
_BUILD = threading.Lock()


class DesktopLesson:
    def __init__(self, stage, prerequisite):
        self.stage = stage
        self.name = f"S{stage}"
        self.prerequisite = prerequisite
        self.state = f".software-s{stage}.json"
        self.options = qt_build.OPTIONS[stage]
        self.lock = threading.Lock()
        self.material = digest([self.options, qt_build.TOKEN.pattern,
                                qt_build.sources(stage, qt_build.correct(self.options))])

    def _validate(self, answers):
        if not isinstance(answers, dict) or answers.keys() != self.options.keys():
            raise TrackError(400, f"请提交完整的 {self.name} 练习。")
        for value in answers.values():
            if not isinstance(value, str) or len(value) > 320 or any(
                    (ord(c) < 32 and c != "\t") or 0xD800 <= ord(c) <= 0xDFFF for c in value):
                raise TrackError(400, "每处限一行代码，最多 320 字。")
        return answers

    def _current(self, root: Path):
        previous = self.prerequisite.load(root)
        if previous["status"] != "PASS":
            raise TrackError(409, f"请先通过 S{self.stage - 1}。{self.name} 草稿已保留。")
        initial = dict(answers=dict.fromkeys(self.options, ""), build=None, png="")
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
                status = "PASS" if report["ok"] and record["png"] else "REVISE"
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

    def download(self, root: Path, revision: str) -> bytes:
        with self.lock:
            parent, record = self._checked(root, revision)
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
for _stage in range(5, 12):
    _previous = LESSONS[f"s{_stage}"] = DesktopLesson(_stage, _previous)

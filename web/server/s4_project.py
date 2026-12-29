"""Run the S4 service contract against the learner's current S2 and S3 source files."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import threading
import zipfile

import s3_design
import s3_project
import s4_build
from software_track import TrackError, digest, read_project, write_project

_STATE = ".software-s4.json"
_LOCK = threading.Lock()
_CHECK = threading.Lock()
# A passing test must correspond to the same project and tests that are exported.
_MATERIAL = digest([s4_build.TEMPLATE, s4_build.OPTIONS,
                    s4_build.files({k: v[0] for k, v in s4_build.OPTIONS.items()})])


def _answers(data) -> dict:
    if not isinstance(data, dict) or data.keys() != s4_build.OPTIONS.keys():
        raise TrackError(400, "请提交完整的 S4 实现。")
    for line in data.values():
        if not isinstance(line, str) or len(line) > 320 or any(
                (ord(c) < 32 and c != "\t") or 0xD800 <= ord(c) <= 0xDFFF for c in line):
            raise TrackError(400, "每处限一行代码，最多 320 字。")
    return data


def _current(root: Path) -> tuple[dict, dict]:
    design = s3_project.load(root)
    if design["status"] != "PASS":
        raise TrackError(409, "请先在 S3 检查模块与接口。已保存的 S4 代码将保留。")
    initial = {"answers": dict.fromkeys(s4_build.OPTIONS, ""), "build": None}
    return design, read_project(root / _STATE, "S4", initial, _answers, ("build",))


def _base(design: dict) -> dict:
    return {"include/task.hpp": design["title_header"], "src/task.cpp": design["source"],
            "include/task_design.hpp": s3_design.HEADER}


def _key(design: dict, answers: dict) -> str:
    # Rebuilding identical inputs changes the logs, but not the validated service.
    return digest([design.get("content_revision", design["revision"]), _MATERIAL, answers])


def _view(design: dict, record: dict) -> dict:
    answers, build = record["answers"], record["build"]
    feedback = []
    if build is None:
        status = "DRAFT" if any(answers.values()) else "NEW"
    # Older S4 records used the full design revision. Accept only an exact match.
    elif build["key"] not in (_key(design, answers), digest([design["revision"], _MATERIAL, answers])):
        status = "STALE"
    else:
        status = "PASS" if build["ok"] else "REVISE"
        feedback.append(dict(field="build", ok=build["ok"], message=build["message"], log=build["log"]))
    return dict(revision=digest([design["revision"], _MATERIAL, record]), content_revision=_key(design, answers),
                status=status, answers=answers,
                header=s3_design.HEADER, template=s4_build.TEMPLATE, options=s4_build.OPTIONS, feedback=feedback)


def load(workspace_root: Path) -> dict:
    with _LOCK:
        return _view(*_current(workspace_root))


def submit(workspace_root: Path, action: str, payload: dict) -> dict:
    if action not in ("save", "check"):
        raise TrackError(404, "未知的 S4 操作。")
    if not isinstance(payload, dict) or payload.keys() != {"answers", "revision"}:
        raise TrackError(400, "请提交 S4 实现和当前版本。")
    answers = _answers(payload["answers"])

    def snapshot():
        design, previous = _current(workspace_root)
        if _view(design, previous)["revision"] != payload["revision"]:
            raise TrackError(409, "工程、设计或实现已变更。请先复制本页代码，再重新读取。")
        return design, previous

    with _LOCK:
        design, previous = snapshot()
        if action == "save":
            if answers == previous["answers"]:
                return _view(design, previous)
            record = dict(answers=answers, build=None)
            if previous["build"]:
                record["build"] = dict(previous["build"], key="stale")
            write_project(workspace_root / _STATE, "S4", record)
            return _view(design, record)

    # Keep other courses and draft saves responsive while the compiler runs.
    if not _CHECK.acquire(blocking=False):
        raise TrackError(409, "S4 测试正在运行，请稍后重试。")
    try:
        result = s4_build.verify(answers, _base(design))
        with _LOCK:
            design, _ = snapshot()
            build = dict(result, key=_key(design, answers))
            record = dict(answers=answers, build=build)
            write_project(workspace_root / _STATE, "S4", record)
            return _view(design, record)
    finally:
        _CHECK.release()


def download(workspace_root: Path, revision: str) -> bytes:
    with _LOCK:
        design, record = _current(workspace_root)
        view = _view(design, record)
        if view["status"] != "PASS" or view["revision"] != revision:
            raise TrackError(409, "请先通过当前版本的 S4 测试。")
        prior = s3_project.download(workspace_root, design["revision"])
    changes = {"todo/" + path: text.encode() for path, text in s4_build.files(record["answers"]).items()}
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(prior)) as source, zipfile.ZipFile(out, "w") as archive:
        for name, text in _base(design).items():
            if source.read("todo/" + name) != text.encode():
                raise TrackError(409, "上游工程与本次编译的文件不一致，请重新验收。")
        for name in source.namelist():
            if name not in changes:
                archive.writestr(zipfile.ZipInfo(name), source.read(name), compress_type=zipfile.ZIP_DEFLATED)
        for name, content in changes.items():
            archive.writestr(zipfile.ZipInfo(name), content, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()

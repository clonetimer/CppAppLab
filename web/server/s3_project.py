"""S3 keeps the learner's diagram choices alongside, never inside, the S2 repository."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import threading
import zipfile

import modern_projects
import s2_build
import s2_project
import s3_design
from software_track import TrackError, digest, encode, read_draft

_LOCK = threading.Lock()
_STATE = ".software-s3.json"


def _answers(values) -> dict:
    if not isinstance(values, dict) or values.keys() != s3_design.OPTIONS.keys():
        raise TrackError(400, "请提交完整的 S3 设计表单。")
    for key, value in values.items():
        if not isinstance(value, str) or (value and value not in s3_design.OPTIONS[key]):
            raise TrackError(400, "请从本课提供的模块和接口中选择。")
    return values


def _current(root: Path) -> tuple[dict, dict]:
    project = s2_project.load(root)
    if project["status"] != "PASS":
        raise TrackError(409, "请先完成 S2 构建与 Git 演练。已保存的设计草稿将保留。")
    return project, read_draft(root / _STATE, "S3", s3_design.OPTIONS, _answers)


def _key(project: dict, answers: dict) -> str:
    # Rechecking identical code in a new temporary directory changes the build log,
    # but not the diagram. Invalidate on changes to the actual teaching material.
    return digest([project["requirements"], project["answers"], project["templates"],
                   s3_design.HEADER, s3_design.DOCUMENT, answers])


def _view(project: dict, record: dict) -> dict:
    answers = record["answers"]
    feedback = []
    if record["checked"] is None:
        status = "DRAFT" if any(answers.values()) else "NEW"
    elif record["checked"] != _key(project, answers):
        status = "STALE"
    else:
        feedback = s3_design.feedback(answers)
        status = "PASS" if all(item["ok"] for item in feedback) else "REVISE"
    sources = s2_build.sources(project["answers"])
    content_revision = _key(project, answers)
    return dict(revision=digest([project["revision"], record, content_revision]), content_revision=content_revision,
                answers=answers, status=status, feedback=feedback, requirements=project["requirements"],
                source=sources["src/task.cpp"], title_header=sources["include/task.hpp"])


def load(workspace_root: Path) -> dict:
    with _LOCK:
        return _view(*_current(workspace_root))


def submit(workspace_root: Path, action: str, payload: dict) -> dict:
    if action not in ("save", "check"):
        raise TrackError(404, "未知的 S3 操作。")
    if not isinstance(payload, dict) or payload.keys() != {"revision", "answers"}:
        raise TrackError(400, "请提交 S3 设计与当前版本。")
    answers = _answers(payload["answers"])
    with _LOCK:
        project, previous = _current(workspace_root)
        if payload["revision"] != _view(project, previous)["revision"]:
            raise TrackError(409, "工程或设计已变更，请先复制草稿，再重新读取。")
        checked = previous["checked"]
        if action == "check":
            checked = _key(project, answers)
        elif checked is not None and answers != previous["answers"]:
            checked = "stale"
        record = {"answers": answers, "checked": checked}
        if record != previous:
            try:
                modern_projects.atomic_write(workspace_root / _STATE, encode(record))
            except (OSError, modern_projects.ProjectError) as exc:
                raise TrackError(500, "无法保存 S3 设计，请检查工作区权限和可用空间。") from exc
        return _view(project, record)


def download(workspace_root: Path, revision: str) -> bytes:
    with _LOCK:
        project, record = _current(workspace_root)
        view = _view(project, record)
        if view["status"] != "PASS" or view["revision"] != revision:
            raise TrackError(409, "请先检查当前版本的模块与接口设计。")
        data = BytesIO(s2_project.download(workspace_root, project["revision"]))
    # Leave both additions unstaged for the learner to review. Never unpack a
    # project on the server or modify the prior lesson's archive in place.
    with zipfile.ZipFile(data, "a") as archive:
        for name, text in (("docs/design.md", s3_design.DOCUMENT),
                           ("include/task_design.hpp", s3_design.HEADER)):
            archive.writestr(zipfile.ZipInfo("todo/" + name), text.encode("utf-8"),
                             compress_type=zipfile.ZIP_DEFLATED)
    return data.getvalue()

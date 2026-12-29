"""Local S2 state. Bind the project, evidence and ZIP to the same S1 and S2 revisions."""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import stat
import threading

import modern_projects
import s2_build
import s2_git
import software_track
from software_track import TrackError

_FIELDS = ("cmake", "header", "logic", "main", "git")
_STATE = ".software-s2.json"
_LIMIT = 1024 * 1024
_LOCK = threading.Lock()
_CHECK = threading.Lock()


def _encode(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _digest(value) -> str:
    return hashlib.sha256(_encode(value)).hexdigest()


def _answers(data) -> dict:
    if not isinstance(data, dict) or set(data) != set(_FIELDS):
        raise TrackError(400, "请提交完整的 S2 练习。")
    for key, value in data.items():
        if (not isinstance(value, str) or len(value) > (2048 if key == "git" else 320)
                or any((ord(c) < 32 and c not in "\t\n\r") or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
            raise TrackError(400, "代码行最多 320 字，Git 练习最多 2048 字，请检查输入。")
    return data


def _read(path: Path) -> dict:
    try:
        modern_projects.directory(path.parent)
        try:
            st = path.lstat()
        except FileNotFoundError:
            return {"answers": dict.fromkeys(_FIELDS, ""), "build": None, "git": None, "zip": ""}
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError
        data = json.loads(modern_projects.read_file(path, _LIMIT))
        if not isinstance(data, dict) or data.pop("checksum", None) != _digest(data):
            raise ValueError
        if set(data) != {"answers", "build", "git", "zip"} or not isinstance(data["zip"], str):
            raise ValueError
        _answers(data["answers"])
        for key in ("build", "git"):
            item = data[key]
            if item is not None and (not isinstance(item, dict) or type(item.get("ok")) is not bool or
                                     not all(isinstance(item.get(k), str) for k in ("key", "message", "log"))):
                raise ValueError
        return data
    except (OSError, ValueError, RecursionError, modern_projects.ProjectError) as exc:
        raise TrackError(400, "无法读取 S2 记录，已保留原文件。请检查工作区。") from exc


def _keys(s1: dict, answers: dict) -> tuple[str, str]:
    code = [answers[k] for k in _FIELDS if k != "git"]
    build = _digest(["s2-v1", s1["revision"], s2_build.TEMPLATES, code])
    return build, _digest([build, s2_git.SOLUTION, answers["git"]])


def _view(s1: dict, record: dict) -> dict:
    answers = record["answers"]
    status = "DRAFT" if any(answers.values()) else "NEW"
    feedback = []
    for phase, key in zip(("build", "git"), _keys(s1, answers)):
        item = record[phase]
        if item is None:
            break
        if item["key"] != key:
            status = "STALE"
            break
        feedback.append(dict(field=phase, ok=item["ok"], log=item["log"], message=item["message"]))
        status = "REVISE"
        if not item["ok"]:
            break
        if phase == "git" and record["zip"]:
            status = "PASS"
    return dict(revision=_digest([s1["revision"], record]), answers=answers, status=status,
                requirements=software_track.specification(s1), feedback=feedback,
                templates=s2_build.TEMPLATES, options=s2_build.OPTIONS,
                git_commands=sorted(s2_git.SOLUTION.splitlines()))


def _current(root: Path) -> tuple[dict, dict]:
    s1 = software_track.load(root)
    if s1["status"] != "PASS":
        raise TrackError(409, "请先在 S1 通过需求自查。已保存的 S2 草稿将保留。")
    return s1, _read(root / _STATE)


def load(workspace_root: Path) -> dict:
    with _LOCK:
        return _view(*_current(workspace_root))


def download(workspace_root: Path, revision: str) -> bytes:
    with _LOCK:
        s1, data = _current(workspace_root)
        view = _view(s1, data)
        if view["status"] != "PASS" or view["revision"] != revision:
            raise TrackError(409, "当前版本尚未完成 S2 验收。")
        return base64.b64decode(data["zip"], validate=True)


def _report(result: dict, key: str) -> dict:
    return dict(key=key, ok=result["ok"], message=result["message"], log=result["log"][:16000])


def _verify(s1: dict, answers: dict) -> dict:
    build_key, git_key = _keys(s1, answers)
    build = s2_build.verify(answers)
    record = dict(answers=answers, build=_report(build, build_key), git=None, zip="")
    if build["ok"]:
        files = s2_build.sources(answers)
        files["requirements.md"] = software_track.specification(s1)
        files[".gitignore"] = "/build/\n"
        repo = s2_git.verify(answers, files)
        record["git"] = _report(repo, git_key)
        if repo["ok"]:
            record["zip"] = base64.b64encode(repo["archive"]).decode("ascii")
    return record


def submit(workspace_root: Path, action: str, payload: dict) -> dict:
    if action not in ("save", "check"):
        raise TrackError(404, "未知的 S2 操作。")
    if (not isinstance(payload, dict) or set(payload) != {"answers", "revision"}
            or not isinstance(payload["revision"], str)):
        raise TrackError(400, "请提交 S2 答案和当前版本。")
    answers = _answers(payload["answers"])

    def snapshot():
        s1, record = _current(workspace_root)
        if _view(s1, record)["revision"] != payload["revision"]:
            raise TrackError(409, "需求或项目已变更，请先保留本页草稿，再重新读取。")
        return s1, record

    # No workspace lock during compilation. A concurrent save invalidates this run.
    checked = None
    if action == "check":
        if not _CHECK.acquire(blocking=False):
            raise TrackError(409, "另一项工程验收正在进行，请稍后重试。")
        try:
            with _LOCK:
                s1, _ = snapshot()
            checked = _verify(s1, answers)
        finally:
            _CHECK.release()
    with _LOCK:
        s1, previous = snapshot()
        if checked is None and previous["answers"] == answers:
            return _view(s1, previous)
        record = checked or dict(previous, answers=answers, zip="")
        if not checked:
            # Restoring the old text after an edit still requires a fresh check.
            for phase, key in zip(("build", "git"), _keys(s1, answers)):
                if record[phase] and record[phase]["key"] != key:
                    record[phase] = dict(record[phase], key="stale")
        data = _encode(dict(record, checksum=_digest(record)))
        if len(data) > _LIMIT:
            raise TrackError(413, "工程验收记录过大，原文件已保留。")
        try:
            modern_projects.atomic_write(workspace_root / _STATE, data)
        except (OSError, modern_projects.ProjectError) as exc:
            raise TrackError(500, "无法保存 S2 练习，请检查工作区权限和可用空间。") from exc
        return _view(s1, record)

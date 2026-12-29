"""S1 self-checks and independent learner state. Never run learner text as code."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import stat
import threading

import modern_projects

_FIELDS = ("choice", "requirement", "acceptance", "boundary", "excluded")
_LOCK = threading.Lock()
_TITLE = re.compile(r"""“([^”\n]+)”|‘([^’\n]+)’|"([^"\n]+)"|'([^'\n]+)'|「([^」\n]+)」|《([^》\n]+)》""")
_ADD = r"新增|添加|创建|新建|记录|录入|增加|加入|\b(add|create|record)\b"


class TrackError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _answers(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or value.keys() != set(_FIELDS):
        raise TrackError(400, "请提交完整的 S1 练习表单。")
    for text in value.values():
        if (not isinstance(text, str) or len(text) > 500 or
                re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", text)):
            raise TrackError(400, "每项请填写不超过 500 字的有效文本。")
    if value["choice"] not in ("", "fast", "nice", "persist"):
        raise TrackError(400, "情境题选项无效。")
    return {key: value[key] for key in _FIELDS}


def _feedback(answers: dict[str, str]) -> list[dict]:
    """Check explicit cues, not the semantic correctness of free-form writing."""
    comments = []

    def note(field: str, checks: list[tuple[object, str]], success: str):
        problem = next((hint for ok, hint in checks if not ok), None)
        comments.append({"field": field, "ok": problem is None, "message": problem or success})

    note("choice", [(answers["choice"] == "persist", "选择能按相同步骤复现、且结果可观察的场景。")],
         "这个场景给出了操作步骤和可核对的结果。")
    requirement = answers["requirement"].casefold()
    note("requirement", [
        (re.search(r"我|用户|使用者|学生|学员|个人|自己|\b(i|user|student)\b", requirement), "写明谁在使用软件。"),
        (re.search(_ADD, requirement), "写明使用者要执行的新增操作。"),
        (re.search(r"任务|待办|事项|todo|task", requirement), "说明要新增的对象，例如一条待办任务。"),
    ], "包含使用者、操作和任务对象。")
    acceptance = answers["acceptance"]
    # Mask quoted titles without moving offsets. A task could itself be named “重启”.
    steps = _TITLE.sub(lambda match: " " * len(match.group()), acceptance)
    restart = re.search(r"重启|重新(?:启动|打开|进入|运行)|再次(?:打开|启动)|重开|再打开|restart|reopen|relaunch",
                        steps, re.IGNORECASE)
    split = restart.start() if restart else len(steps)
    titles = [m.group(0)[1:-1].strip() for m in _TITLE.finditer(acceptance, 0, split)]
    result_titles = [m.group(0)[1:-1].strip() for m in _TITLE.finditer(acceptance, split)]
    result = steps[restart.end():].casefold() if restart else ""
    note("acceptance", [
        (re.search(_ADD, steps[:split], re.IGNORECASE), "先写明新增任务的操作，再写重启步骤。"),
        (titles and all(titles), "用引号写出测试时实际输入的任务标题。"),
        (restart, "补充关闭并重新打开软件的步骤，验证任务是否保留。"),
        (result_titles and set(titles) == set(result_titles),
         "重启前后都用引号写出同一任务标题，便于逐字核对。"),
        (re.search(r"看到|可见|显示|找到|存在|仍有|仍在|还在|仍然有|依然有|还有|保留|可查|查到|包含|列出|visible|see|show|remain|present", result)
         and not re.search(r"看不到|找不到|消失|丢失|不(?:会|再)?(?:显示|存在|可见|保留|能看到|能找到)|not visible", result),
         "重启后，列表中应当可以找到刚才添加的任务。写明观察到的结果。"),
    ], "包含新增操作、重启步骤和相同标题的可观察结果。")
    boundary = answers["boundary"].casefold()
    note("boundary", [
        (re.search(r"标题|任务名|名称|title|name", boundary), "指出要检查的字段，例如任务标题。"),
        (re.search(r"空|未填|未输入|没有输入|blank|empty|whitespace", boundary), "考虑只输入空格或不填标题的情况。"),
        (re.search(r"拒绝|禁止|阻止|拦截|不(?:予|能|应|允许|可|会|得|要)?(?:新增|创建|添加|保存|提交|写入|入库|接受|通过)|"
                   r"不变|未创建|不可为空|不能为空|reject|not (?:add|save|create)|unchanged", boundary),
         "说明无效输入如何处理，例如拒绝创建并保持任务数不变。"),
    ], "考虑了空白标题和拒绝创建的行为。")
    excluded = answers["excluded"].casefold()
    note("excluded", [
        (not re.search(r"(?<!不)(?:必须|首版要|首版需|第一版要|立即)(?:实现|支持|做|提供)?(?:云|跨设备|多端)同步", excluded),
         "用户希望首版推迟同步功能，请检查这里是否写成了本次必须实现。"),
        (re.search(r"云|跨设备|多设备|多端|跨端|cloud|device", excluded) and re.search(r"同步|sync", excluded),
         "聚焦单机离线使用。哪项跨设备的数据同步需求可以推迟？"),
    ], "列出了首版暂缓的同步功能。")
    return comments


def encode(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def digest(value: object) -> str:
    return hashlib.sha256(encode(value)).hexdigest()


def _view(record: dict) -> dict:
    answers, checked = record["answers"], record["checked"]
    feedback = []
    if checked is None:
        status = "DRAFT" if any(answers.values()) else "NEW"
    elif checked != digest(answers):
        status = "STALE"
    else:
        feedback = _feedback(answers)
        status = "PASS" if all(item["ok"] for item in feedback) else "REVISE"
    return {"revision": digest(record), "answers": answers, "status": status, "feedback": feedback}


def read_draft(path: Path, lesson: str, fields, validate) -> dict:
    """Read a self-check draft with the same file safeguards across the track."""
    try:
        modern_projects.directory(path.parent)
        try:
            info = path.lstat()
        except FileNotFoundError:
            return {"answers": dict.fromkeys(fields, ""), "checked": None}
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise TrackError(400, f"{lesson} 记录必须是独立的常规文件。")
        record = json.loads(modern_projects.read_file(path, 64 * 1024))
        if not isinstance(record, dict) or record.keys() != {"answers", "checked"}:
            raise ValueError
        checked = record["checked"]
        if checked is not None and (not isinstance(checked, str) or not re.fullmatch("stale|[a-f0-9]{64}", checked)):
            raise ValueError
        return {"answers": validate(record["answers"]), "checked": checked}
    except (OSError, ValueError, RecursionError, modern_projects.ProjectError) as exc:
        raise TrackError(400, f"无法安全读取 {lesson} 记录，原文件已保留。请检查工作区。") from exc


def _read(path: Path) -> dict:
    return read_draft(path, "S1", _FIELDS, _answers)


def load(workspace_root: Path) -> dict:
    with _LOCK:
        return _view(_read(workspace_root / ".software-s1.json"))


def submit(workspace_root: Path, action: str, payload: dict) -> dict:
    if action not in ("save", "check"):
        raise TrackError(404, "未知的 S1 操作。")
    if (not isinstance(payload, dict) or payload.keys() != {"revision", "answers"}
            or not isinstance(payload["revision"], str)):
        raise TrackError(400, "请提交 S1 练习答案与版本号。")
    answers = _answers(payload["answers"])
    path = workspace_root / ".software-s1.json"
    with _LOCK:
        previous = _read(path)
        if payload["revision"] != digest(previous):
            raise TrackError(409, "另一页面已更新练习。请先复制你的改动，再重新打开 S1。")
        checked = previous["checked"]
        if action == "check":
            checked = digest(answers)
        elif checked is not None and answers != previous["answers"]:
            checked = "stale"
        record = {"answers": answers, "checked": checked}
        if record != previous:
            try:
                modern_projects.atomic_write(path, encode(record))
            except (OSError, modern_projects.ProjectError) as exc:
                raise TrackError(500, "S1 记录保存失败，请检查可用空间和工作区权限。") from exc
        return _view(record)


def specification(snapshot: dict) -> str:
    """Use precisely the same Markdown for the S1 download and S2 repository."""
    if snapshot["status"] != "PASS":
        raise TrackError(409, "请先在 S1 完成并通过需求自查，再开始 S2。")
    lines = ["# 个人任务管理软件 · 首版需求规格", "", "S1 · 单人离线使用"]
    for field, title in (("requirement", "功能需求"), ("acceptance", "验收场景"),
                         ("boundary", "边界情况"), ("excluded", "首版不做的功能")):
        lines.extend(["", "## " + title, ""])
        # Indentation keeps learner text literal in Markdown (including HTML and links).
        lines.extend("    " + line for line in snapshot["answers"][field].splitlines())
    return ("\n".join(lines) + "\n")


PROJECT_LIMIT = 1024 * 1024


def read_project(path: Path, lesson: str, initial: dict, validate, phases: tuple[str, ...]) -> dict:
    """Verify a saved project, including the evidence linked to each build step."""
    try:
        modern_projects.directory(path.parent)
        try:
            st = path.lstat()
        except FileNotFoundError:
            return initial
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError
        data = json.loads(modern_projects.read_file(path, PROJECT_LIMIT))
        if not isinstance(data, dict) or data.pop("checksum", None) != digest(data):
            raise ValueError
        if data.keys() != initial.keys() or not isinstance(data.get("zip", ""), str):
            raise ValueError
        validate(data["answers"])
        for key in phases:
            item = data[key]
            if item is not None and (not isinstance(item, dict) or type(item.get("ok")) is not bool or
                                     not all(isinstance(item.get(k), str) for k in ("key", "message", "log"))):
                raise ValueError
        return data
    except (OSError, ValueError, RecursionError, modern_projects.ProjectError) as exc:
        raise TrackError(400, f"无法读取 {lesson} 记录，已保留原文件。请检查工作区。") from exc


def write_project(path: Path, lesson: str, record: dict) -> None:
    data = encode(dict(record, checksum=digest(record)))
    if len(data) > PROJECT_LIMIT:
        raise TrackError(413, "工程验收记录过大，原文件已保留。")
    try:
        modern_projects.atomic_write(path, data)
    except (OSError, modern_projects.ProjectError) as exc:
        raise TrackError(500, f"无法保存 {lesson} 练习，请检查工作区权限和可用空间。") from exc

"""Render and test a fixed, cumulative TaskBook project. Never execute learner text."""
from __future__ import annotations

import base64
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import qt_audit
import qt_chart
import qt_ci
import qt_package
import qt_capstone
import qt_deploy
import qt_plugin
import qt_sources
import qt_storage
import qt_window
import s2_build
import s3_design
import s4_build


OPTIONS = {**qt_window.OPTIONS, **qt_storage.OPTIONS, **qt_audit.OPTIONS, **qt_chart.OPTIONS, **qt_plugin.OPTIONS,
           **qt_ci.OPTIONS, **qt_package.OPTIONS, **qt_capstone.OPTIONS}
TIPS = {**qt_window.TIPS, **qt_storage.TIPS, **qt_audit.TIPS, **qt_chart.TIPS, **qt_plugin.TIPS,
        **qt_ci.TIPS, **qt_package.TIPS, **qt_capstone.TIPS}
TOKEN = s2_build._TOKEN
PNG = b"\x89PNG\r\n\x1a\n"
MAX_PNG = 512 * 1024
MAX_ARCHIVE = 200 * 1024 * 1024
WORKFLOW = ".github/workflows/ci.yml"


def fields(stage):
    return (*OPTIONS[stage], "threshold", "scenario") if stage == 14 else tuple(OPTIONS[stage])


def solution(stage):
    answers = correct(OPTIONS[stage])
    if stage == 14:
        answers.update(threshold="80", scenario="录入 80 和 81，重启后保留两条，超限 1 条。")
    return answers


def scenario(answers):
    if not isinstance(answers, dict):
        raise ValueError("scenario: 请提交完整的读数簿练习。")
    threshold = answers.get("threshold")
    if threshold not in ("50", "80", "90"):
        raise ValueError("threshold: 请先选定超限阈值。")
    text = answers.get("scenario")
    if not isinstance(text, str) or not 12 <= len(text.strip()) <= 320 or "\n" in text or "\r" in text:
        raise ValueError("scenario: 请用一行 12–320 个字写下自己的验收场景。")
    values, _, result = text.partition("重启")
    readings = re.findall(r"(?<![0-9.])[0-9]+(?![0-9.])", values)
    if (len(readings) < 2 or readings[-2] != threshold or not int(threshold) < int(readings[-1]) <= 100
            or re.search(r"[+−-][0-9]", values)):
        raise ValueError("scenario: 请按顺序写出阈值本身和一个更大且不超过 100 的读数，再说明重启结果。")
    if (not re.search(r"(保留|恢复|读到|看到|显示).{0,8}?(?<![0-9.十百千万+−-])[2两二]\s*(条|个|笔)", result)
            or not re.search(r"超限.{0,4}?(?<![0-9.十百千万+−-])(?:1|一)\s*(条|个|笔)", result)
            or re.search(r"不|未|没|丢失", result)):
        raise ValueError("scenario: 重启后应保留两条记录。请写明超限 1 条，等于阈值时不计超限。")
    return int(threshold), int(readings[-1])


def template(stage: int) -> str:
    if stage <= 6:
        return qt_window.template(stage)
    if stage <= 8:
        return qt_storage.template(stage)
    if stage == 9:
        return qt_audit.template(stage)
    return {10: qt_chart.TEMPLATE, 11: qt_plugin.TEMPLATE, 12: qt_ci.TEMPLATE,
            13: qt_package.TEMPLATE, 14: qt_capstone.TEMPLATE}[stage]


def filename(stage: int) -> str:
    if stage <= 8:
        return "src/task_window.hpp" if stage < 7 else "src/task_storage.hpp"
    return {9: "src/audit_panel.hpp", 10: "src/length_chart.hpp", 11: "src/duplicate_check.hpp",
            12: WORKFLOW, 13: "cmake/install.cmake", 14: "src/readings.hpp"}[stage]


def correct(options: dict) -> dict:
    return {key: choices[0] for key, choices in options.items()}


def render(stage: int, answers: dict) -> str:
    if not isinstance(answers, dict) or answers.keys() != set(fields(stage)):
        raise ValueError(f"请补全 S{stage} 的三处代码。")
    code = template(stage)
    for key, options in OPTIONS[stage].items():
        value = answers[key]
        if isinstance(value, str) and len(value) <= 320 and "\n" not in value and "\r" not in value:
            # Indentation, command flags and YAML syntax matter in delivery recipes.
            if stage in (12, 13):
                selected = next((line for line in options if line == value.strip()), None)
            else:
                tokens = TOKEN.findall(value)
                selected = next((line for line in options if TOKEN.findall(line) == tokens), None)
            if selected:
                code = code.replace(f"__{key}__", selected)
                continue
        raise ValueError(f"{TIPS[stage][key][0]}（{key}）尚未完成。请从本课提供的写法中选择。")
    return code


def core() -> dict[str, str]:
    # The earlier lessons have exactly one canonical accepted source per slot.
    sources = s2_build.sources(correct(s2_build.OPTIONS))
    return {**sources, "include/task_design.hpp": s3_design.HEADER, **s4_build.files(correct(s4_build.OPTIONS))}


def sources(stage: int, answers: dict) -> dict[str, str]:
    if stage == 14:
        threshold, high = scenario(answers)
        files = qt_capstone.files(threshold, high)
        files[filename(stage)] = render(stage, answers)
        files[WORKFLOW] = render(12, solution(12))
        files["requirements.md"] = (f"# ReadLog · 实验读数簿\n\n输入范围为 0–100 的整数，严格大于 {threshold} 才计入超限。"
                                    f"\n\n学员验收场景\n\n    {answers['scenario']}\n\n"
                                    f"自动复验按顺序录入 {threshold}、{high}，重启后应有 2 条记录，超限 1 条。\n")
        qt_package.add_tools(files, "readlog")
        return files
    if stage in (12, 13):
        files = sources(11, solution(11))
        files["CMakeLists.txt"] = files["CMakeLists.txt"].replace("desktop.s11", f"desktop.s{stage}") + qt_ci.CMAKE
        files.update(qt_ci.FILES)
        files[WORKFLOW] = render(12, answers if stage == 12 else solution(12))
        if stage == 13:
            files[filename(13)] = render(13, answers)
            qt_package.add_upgrade(files)
            qt_package.add_tools(files, "todo_desktop")
        return files
    files = core()
    files["CMakeLists.txt"] += qt_sources.cmake(stage)
    files.update(qt_sources.files(stage))
    if stage >= 7:
        files["src/task_window.hpp"] = qt_window.template(min(stage, 8))
    if stage >= 9:
        files[filename(8)] = render(8, correct(OPTIONS[8]))
    if stage >= 10:
        audit = qt_audit.template(stage)
        for key, line in correct(OPTIONS[9]).items():
            audit = audit.replace(f"__{key}__", line)
        files[filename(9)] = audit
    if stage >= 11:
        files[filename(10)] = render(10, correct(OPTIONS[10]))
        files.update(qt_plugin.FILES)
        files["CMakeLists.txt"] += qt_plugin.CMAKE
    files[filename(stage)] = render(stage, answers)
    return files


def _toolchain():
    configure, cmake, env = s2_build._tools()
    # Use the compiler's own prefix for MinGW, never another Qt distribution
    # discovered by an unrelated project or launcher on this machine.
    for key in list(env):
        if key.upper().startswith(("QT_", "QML_", "QT6_", "QTDIR")):
            env.pop(key)
    if os.name == "nt":
        compiler = next(option.split("=", 1)[1] for option in configure if option.startswith("-DCMAKE_CXX_COMPILER:"))
        prefix = Path(compiler).parent.parent
        configure.append("-DCMAKE_PREFIX_PATH:PATH=" + prefix.as_posix())
    ctest = Path(cmake).with_name("ctest.exe" if os.name == "nt" else "ctest")
    if not ctest.is_file():
        raise ValueError("找不到 CTest，请在当前开发环境中安装完整的 CMake。")
    return configure, cmake, str(ctest), env


def verify(stage: int, answers: dict) -> dict:
    log = []

    def result(ok, message, image=b""):
        return dict(ok=ok, message=message, log="\n".join(log)[-16000:],
                    png=base64.b64encode(image).decode("ascii"))

    try:
        files = sources(stage, answers)
        if stage == 12:
            for field, line in solution(12).items():
                if answers[field].strip() != line:
                    log.append(f"[FAIL] {field}: {answers[field]}")
                    return result(False, TIPS[12][field][1])
        configure, cmake, ctest, env = _toolchain()
        with tempfile.TemporaryDirectory(prefix=f"cppapplab-s{stage}-") as directory:
            root = Path(directory)
            for name, text in files.items():
                path = root / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(text.encode("utf-8"))

            def run(args, timeout, cwd=root):
                return s2_build._run(args, cwd, env, timeout, log)

            if run([*configure, "-DBUILD_TESTING=ON"], 75)[0]:
                modules = "Widgets 和 Sql" if stage >= 7 else "Widgets"
                return result(False, f"配置失败。请核对 Qt 6.2+ 的 {modules} 开发组件和编译器路径。"
                              "Windows 请使用同一 UCRT64 环境的 GCC 与 Qt，Ubuntu 请安装 qt6-base-dev。")
            if run([cmake, "--build", "build", "--parallel", "2"], 180)[0]:
                return result(False, "桌面工程构建失败。请展开日志，检查第一处编译或链接错误。")
            build = root / "build"
            flags = ["--output-on-failure"] + (["--no-tests=error"] if stage >= 12 else [])
            code, out, err = run([ctest, *flags], 75, build)
            if code:
                failed = re.search(r"\[FAIL\] (\w+):", out + err)
                field = failed.group(1) if failed else ""
                if field in TIPS[stage]:
                    label, hint = TIPS[stage][field]
                    return result(False, f"{label}未通过。{hint}")
                if field == "database" or "QSQLITE" in out + err:
                    return result(False, "无法使用临时 SQLite 库。请检查 QSQLITE 驱动和目录写入权限。")
                if field == "font":
                    return result(False, "窗口缺少简体中文字符。Windows 请安装简体中文字体，Ubuntu 请安装 fonts-noto-cjk。")
                return result(False, "桌面测试未通过。请检查日志中的控件行为或 Qt 平台插件。")
            expected = ["service.contracts", "cli.add", f"desktop.s{stage}"]
            if stage in (12, 13):
                expected.append("cli.blank")
            if stage == 14:
                expected = ["readings.contracts", "desktop.s14"]
            if any(test not in out for test in expected):
                return result(False, "缺少指定的验收测试，请检查 CTest 配置。")
            screenshot = build / "preview.png"
            if not screenshot.is_file() or not 32 < screenshot.stat().st_size < MAX_PNG:
                return result(False, "未生成可用的窗口截图，请检查 Qt 图像支持。")
            image = screenshot.read_bytes()
            if not image.startswith(PNG):
                return result(False, "窗口截图格式错误。")
            evidence = {
                5: "列表顺序、只读模式和任务数",
                6: "点击与回车、空白校验和写入失败保留输入",
                7: "原文写入、写入失败时保留原记录和新进程重读顺序",
                8: "紧凑模式恢复、原有记录和连续两次失败日志",
                9: "界面响应、取消、快照隔离、重跑和关闭清理",
                10: "实时长度、最近 12 项、坐标换算和折线绘制",
                11: "插件版本、重复标题统计和缺失插件时的提示",
                12: "工作流配置与本机四项回归",
                13: "独立安装、解压启动、数据库升级和偏好保留",
                14: "读数边界、超限、重启恢复、保存失败和应用包自测",
            }[stage]
            passed = result(True, f"{evidence}均已验证。下图来自编译后的 Qt 窗口。", image)
            if stage in (13, 14):
                code, out, err = run([sys.executable, "-I", "tools/package.py", "build"], 260)
                if code:
                    failed = re.search(r"\[FAIL\] (\w+):", out + err)
                    if failed and failed[1] in TIPS[stage]:
                        return result(False, TIPS[stage][failed[1]][1])
                    return result(False, "打包或解压启动失败，请检查运行库、Qt 插件与打包日志。")
                archive = root / "dist" / qt_deploy.archive_name("TaskBook" if stage == 13 else "ReadLog")
                if not archive.is_file() or not 0 < archive.stat().st_size <= MAX_ARCHIVE:
                    return result(False, "没有生成有效的本机应用包。")
                passed["archive"] = archive.read_bytes()
                passed["log"] = "\n".join(log)[-16000:]
            return passed
    except ValueError as exc:
        return result(False, str(exc))
    except subprocess.TimeoutExpired:
        return result(False, "配置、构建或桌面测试超时。请检查本机工具和可用资源。")
    except OSError as exc:
        return result(False, f"无法运行本机 Qt 工程。请检查开发环境和临时目录权限。{exc}")

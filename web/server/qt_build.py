"""Render and test a fixed, cumulative TaskBook project. Never execute learner text."""
from __future__ import annotations

import base64
import os
from pathlib import Path
import re
import subprocess
import tempfile

import qt_audit
import qt_chart
import qt_plugin
import qt_sources
import qt_storage
import qt_window
import s2_build
import s3_design
import s4_build


OPTIONS = {**qt_window.OPTIONS, **qt_storage.OPTIONS, **qt_audit.OPTIONS, **qt_chart.OPTIONS, **qt_plugin.OPTIONS}
TIPS = {**qt_window.TIPS, **qt_storage.TIPS, **qt_audit.TIPS, **qt_chart.TIPS, **qt_plugin.TIPS}
TOKEN = s2_build._TOKEN
PNG = b"\x89PNG\r\n\x1a\n"
MAX_PNG = 512 * 1024


def template(stage: int) -> str:
    if stage <= 6:
        return qt_window.template(stage)
    if stage <= 8:
        return qt_storage.template(stage)
    if stage == 9:
        return qt_audit.template(stage)
    return {10: qt_chart.TEMPLATE, 11: qt_plugin.TEMPLATE}[stage]


def filename(stage: int) -> str:
    if stage <= 8:
        return "src/task_window.hpp" if stage < 7 else "src/task_storage.hpp"
    return {9: "src/audit_panel.hpp", 10: "src/length_chart.hpp", 11: "src/duplicate_check.hpp"}[stage]


def correct(options: dict) -> dict:
    return {key: choices[0] for key, choices in options.items()}


def render(stage: int, answers: dict) -> str:
    if not isinstance(answers, dict) or answers.keys() != OPTIONS[stage].keys():
        raise ValueError(f"请补全 S{stage} 的三处代码。")
    code = template(stage)
    for key, options in OPTIONS[stage].items():
        value = answers[key]
        if isinstance(value, str) and len(value) <= 320 and "\n" not in value and "\r" not in value:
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
        configure, cmake, ctest, env = _toolchain()
        with tempfile.TemporaryDirectory(prefix=f"cppapplab-s{stage}-") as directory:
            root = Path(directory)
            for name, text in files.items():
                path = root / name
                path.parent.mkdir(exist_ok=True)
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
            code, out, err = run([ctest, "--output-on-failure"], 60, build)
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
            if any(test not in out for test in ("service.contracts", "cli.add", f"desktop.s{stage}")):
                return result(False, "缺少指定的服务、命令行或桌面测试，请检查 CTest 配置。")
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
            }[stage]
            return result(True, f"{evidence}均已验证。下图来自编译后的 Qt 窗口。", image)
    except ValueError as exc:
        return result(False, str(exc))
    except subprocess.TimeoutExpired:
        return result(False, "配置、构建或桌面测试超时。请检查本机工具和可用资源。")
    except OSError as exc:
        return result(False, f"无法运行本机 Qt 工程。请检查开发环境和临时目录权限。{exc}")

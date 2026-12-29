"""Build S2 from four fixed CMake/C++ choices in a fresh local directory."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile


TEMPLATES = {
    "CMakeLists.txt": """cmake_minimum_required(VERSION 3.18)
project(TaskBook LANGUAGES CXX)
__LINE__
target_include_directories(todo PRIVATE include)
target_compile_features(todo PRIVATE cxx_std_17)
""",
    "include/task.hpp": """#pragma once
#include <string>

__LINE__
""",
    "src/task.cpp": """#include "task.hpp"

bool valid_title(const std::string& title) {
    __LINE__
}
""",
    "src/main.cpp": r"""#include "task.hpp"
#include <iostream>

int main(int argc, char* argv[]) {
    const std::string title = argc == 2 ? argv[1] : "";
    __LINE__
        std::cerr << "Invalid title\n";
        return 2;
    }
    std::cout << "Added: " << title << '\n';
    return 0;
}
""",
}
OPTIONS = {
    "cmake": ("add_executable(todo src/main.cpp src/task.cpp)", "add_executable(todo src/main.cpp)"),
    "header": ("bool valid_title(const std::string& title);", "bool valid_title(std::string title);"),
    "logic": (r'return title.find_first_not_of(" \t") != std::string::npos;', "return !title.empty();"),
    "main": ("if (!valid_title(title)) {", "if (valid_title(title)) {"),
}
_SLOTS = {
    "CMakeLists.txt": "cmake", "include/task.hpp": "header",
    "src/task.cpp": "logic", "src/main.cpp": "main",
}
# Only canonical choices are rendered. Whitespace between tokens is immaterial.
_TOKEN = re.compile(r'"[^"]*"|src/\w+\.cpp|\w+|::|!=|==|->|[^ \t]')
_LIMIT = 4096
_CASES = (
    ("普通标题", ["Buy milk"], 0, "Added: Buy milk\n", ""),
    ("空白标题", ["  \t "], 2, "", "Invalid title\n"),
    ("缺少标题", [], 2, "", "Invalid title\n"),
)


def sources(answers: dict) -> dict[str, str]:
    if not isinstance(answers, dict):
        raise ValueError("请先填写四个工程文件。")
    files = {}
    for path, template in TEMPLATES.items():
        field = _SLOTS[path]
        line = answers.get(field)
        if not isinstance(line, str) or len(line) > 320 or not line.strip():
            raise ValueError(f"{path} 尚未填写有效代码行。")
        tokens = _TOKEN.findall(line)
        match = next((choice for choice in OPTIONS[field] if tokens == _TOKEN.findall(choice)), None)
        if match is None:
            raise ValueError(f"{path} 的代码行不在本课选项内。请核对拼写、符号与参数。")
        files[path] = template.replace("__LINE__", match)
    return files


def _tools() -> tuple[list[str], str, dict[str, str]]:
    # CMake flags, launcher programs and search paths belong to this exercise only.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("CMAKE_", "CTEST_")) and k.upper() not in {
               "CC", "CXX", "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "MAKEFLAGS", "MFLAGS", "CPATH",
               "CPLUS_INCLUDE_PATH", "COMPILER_PATH", "GCC_EXEC_PREFIX", "LIBRARY_PATH"}}
    env.update(LC_ALL="C", LANG="C")
    prefix = os.environ.get("CPPAPPLAB_NATIVE_SYSROOT") if os.name == "nt" else None
    if prefix:
        root = Path(prefix)
        if not root.is_absolute() or not (root / "include/windows.h").is_file():
            raise ValueError("Windows 私有工具链不完整，请从工作台启动器重新启动。")
        system = Path(os.environ["SystemRoot"])
        env["PATH"] = os.pathsep.join(map(str, (root / "bin", system / "System32", system)))

    def find(name: str) -> str:
        if prefix:
            tool = Path(prefix) / "bin" / (name + ".exe")
        else:
            found = shutil.which(name)
            tool = Path(found).absolute() if found else None
        if tool is None or not tool.is_file():
            raise ValueError(f"找不到 {name}。请检查本机开发环境或从完整工作台启动。")
        return tool.as_posix()

    cmake = find("cmake")
    configure = [cmake, "-S", ".", "-B", "build", "-DCMAKE_CXX_COMPILER:FILEPATH=" + find("g++")]
    if os.name == "nt":
        configure += ["-G", "Ninja", "-DCMAKE_MAKE_PROGRAM:FILEPATH=" + find("ninja")]
        if prefix:
            configure.append("-DCMAKE_SYSROOT:PATH=" + Path(prefix).as_posix())
    return configure, cmake, env


def _run(cmd: list[str], cwd: Path, env: dict, seconds: int, log: list[str]) -> tuple[int, str, str]:
    log.append("$ " + subprocess.list2cmdline(cmd))
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=err, start_new_session=os.name != "nt")
        try:
            code = process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                try:
                    # A plain dict made from Windows os.environ has upper-case keys.
                    # Use the case-insensitive host mapping to locate the system tool.
                    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
                    subprocess.run([str(system / "System32/taskkill.exe"),
                                    "/PID", str(process.pid), "/T", "/F"],
                                   timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.kill()
            process.wait(timeout=5)
            raise
        output = []
        for stream in (out, err):
            size = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, size - _LIMIT))
            text = stream.read(_LIMIT).decode("utf-8", errors="replace").replace("\r\n", "\n")
            if size > _LIMIT:
                text = "[…]\n" + text
            output.append(text)
            if text:
                log.append(text.rstrip())
        log.append(f"exit {code}")
        return code, output[0], output[1]


def verify(answers: dict) -> dict:
    log = []

    def result(ok, message):
        return {"ok": ok, "message": message, "log": "\n".join(log)[-16000:]}

    try:
        files = sources(answers)
        configure, cmake, env = _tools()
        with tempfile.TemporaryDirectory(prefix="cppapplab-s2-") as base:
            stage = Path(base)
            for relative, code in files.items():
                target = stage / relative
                target.parent.mkdir(exist_ok=True)
                target.write_text(code, encoding="utf-8", newline="\n")
            if _run(configure, stage, env, 45, log)[0]:
                return result(False, "CMake 配置失败，请检查日志中的生成器和编译器路径。")
            if _run([cmake, "--build", "build", "--parallel", "2"], stage, env, 90, log)[0]:
                if "src/task.cpp" not in files["CMakeLists.txt"]:
                    return result(False, "链接失败。头文件只提供声明，请把定义 valid_title 的源文件加入 todo 目标。")
                if OPTIONS["header"][1] in files["include/task.hpp"]:
                    return result(False, "链接失败。按值和按常量引用传参是两个不同的函数，请核对声明和定义。")
                return result(False, "构建失败，请从日志中的第一处错误开始检查。")
            binary = stage / "build" / ("todo.exe" if os.name == "nt" else "todo")
            failures = []
            for name, args, code, stdout, stderr in _CASES:
                actual = _run([str(binary), *args], stage, env, 5, log)
                if actual != (code, stdout, stderr):
                    failures.append(name)
                    log.append(f"[FAIL] {name}  预期 exit {code} · {(stdout or stderr).strip()}")
                else:
                    log.append(f"[PASS] {name}")
            if failures:
                hint = ("检查 main 中拒绝分支的条件。" if "普通标题" in failures else
                        "空格和制表符也占用字符，非空字符串仍可能是空白标题。")
                return result(False, "、".join(failures) + "未通过。" + hint)
            return result(True, "已从空目录构建并运行，普通标题、空白标题和缺少标题 3/3 通过。")
    except subprocess.TimeoutExpired:
        return result(False, "本次构建或运行超时，请检查工具链后重试。")
    except ValueError as error:
        return result(False, str(error))
    except OSError as error:
        return result(False, f"本机无法完成 S2 练习，请检查临时目录及工具权限。{error}")

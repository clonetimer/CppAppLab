"""Build a Windows launcher ZIP with pinned downloads, excluding third-party binaries."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import runpy
import zipfile

from package_windows_native import Archive, digest, REQUIRED_TOOLS

NAME = "CppAppLab-Windows-x64-Native-Online-v0.2.0.zip"
ROOT = Path(__file__).resolve().parents[1]
PREPARE = ROOT / "packaging/windows/prepare-runtime.py"
SETUP = runpy.run_path(str(PREPARE))
README = """# CppAppLab · Windows x64 原生版 · 教学体系 R1

## 首次启动

1. 把整个 ZIP 解压到可写的短英文目录，例如 `D:\\CppLab`。升级时使用全新目录，保留旧工作区和学习记录。
2. 双击 `CppAppLab.exe`。第一次启动会联网从 python.org、repo.msys2.org 和 GitHub 的 Git for Windows 发布页下载并校验依赖。请等待窗口提示准备完成。
3. 保持启动窗口运行，在浏览器工作台中学习。原生课程 W1–W9 与“软件开发”S1–S14 分别记录进度。
4. 退出时先保存，再关闭启动窗口。下次直接启动即可，已配置的编译环境可离线使用。

无需 WSL、管理员安装或手动配置 Python、Git、GCC、Qt、CMake、Ninja、GoogleTest。依赖位于当前目录的 `runtime` 和 `toolchain` 中。需要符号链接的课程在系统限制创建链接时可能需要启用开发人员模式。若中文窗口显示方框，请检查简体中文字体。

## 独立编译导出的工程

在首次准备完成后，双击 `Dev-PowerShell.cmd`。用 `cd` 进入导出的源码目录，再执行教程里的 Git、CMake 或 g++ 命令。该终端自动定位解压后的编译器、系统头文件和 Qt，关闭后不影响其他项目。若移动过安装目录，请在新的构建目录重新配置工程。

## 检查与恢复

在解压目录的 PowerShell 中运行 `.\\CppAppLab.exe --verify-tools` 检查开发环境，运行 `.\\cppapplab.cmd --help` 查看命令行帮助。下载中断后重新启动即可继续使用已通过校验的缓存。若文件不完整，请重新解压到新的空目录，保留原有工作区。

S13 与 S14 验收通过后，工作台可下载源码 ZIP 及当前平台的练习应用包。练习应用解压运行无需安装开发工具。教材位于 `course/software`，学习路线见 [ROADMAP.md](course/software/ROADMAP.md)。
"""


def package(full: Path, lean: Path, out: Path, extra_lock: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    target = out / NAME
    extra = extra_lock.read_bytes()
    with zipfile.ZipFile(full) as src, zipfile.ZipFile(lean) as base:
        data = json.loads(src.read("package-manifest.json"))
        lean_data = json.loads(base.read("package-manifest.json"))
        if (data["source_commit"] != lean_data["source_commit"]
                or lean_data["full_candidate_sha256"] != digest(full)):
            raise ValueError("The verified Windows builds do not match")
        lock = base.read("provenance/ucrt64-archives.json")
        if hashlib.sha256(lock).hexdigest() != data["frozen_archive_lock_sha256"]:
            raise ValueError("Base archive lock does not match the native build")
        entries = SETUP["sources"](json.loads(lock), json.loads(extra))
        # Pacman's CA hook creates host-specific stores. Python and PowerShell
        # use Windows trust. Never add, replace or redistribute a CA store.
        ca = SETUP["EXCLUDED"]
        inventory = src.read(f"provenance/msys2/{ca}/files").decode().splitlines()
        omitted = {n.removeprefix("ucrt64/") for n in inventory if n.startswith("ucrt64/")}
        tools = {n.removeprefix("toolchain/"): item["sha256"] for n, item in data["files"].items()
                 if n.startswith("toolchain/") and n.removeprefix("toolchain/") not in omitted}
        if not all("bin/" + tool in tools for tool in REQUIRED_TOOLS):
            raise ValueError("Incomplete frozen toolchain")
        data.update(status="R1_NATIVE_ONLINE", profile="native-online", tool_files=tools, excluded_packages=[ca],
                    software_tools_sha256=hashlib.sha256(extra).hexdigest(),
                    first_start_tool_bytes=sum(e["bytes"] for e in entries),
                    limits=["First launch downloads private Python, UCRT64, Qt and MinGit."] + [
                        v for v in data["limits"] if not v.startswith("No public redistribution approval")])
        archive = Archive(target)
        try:
            for name in base.namelist():
                if name in {"EXTERNAL_TOOLCHAIN", "package-manifest.json", "README.md", "BUILD-INFO.txt",
                            "cppapplab.cmd", "Start-CppAppLab.cmd", "README-REPOSITORY.md",
                            "docs/PRODUCTIZATION_R1_EXTERNAL.md"}:
                    continue
                if (name.casefold().startswith(("runtime/", "toolchain/")) or
                        (Path(name).suffix.lower() in {".dll", ".exe", ".zip", ".zst", ".msi", ".pyd"}
                         and name not in {"bin/cppapplab.exe", "CppAppLab.exe"})):
                    raise ValueError("Unexpected online package payload: " + name)
                archive.bytes(name, base.read(name))
                if lean_data["files"][name] != archive.files[name]:
                    raise ValueError("Lean file identity mismatch: " + name)
            if not {"CppAppLab.exe", "bin/cppapplab.exe", "start-native.py", "web/server/qt_project.py",
                    "course/software/S14.md", "THIRD_PARTY_NOTICES.md"} <= archive.files.keys():
                raise ValueError("Missing R1 programs, course or notices")
            archive.bytes("prepare-runtime.py", PREPARE.read_bytes())
            shell = PREPARE.with_name("Dev-PowerShell.cmd").read_text(encoding="ascii")
            archive.bytes("Dev-PowerShell.cmd", shell.replace("\n", "\r\n").encode("ascii"))
            archive.bytes("private-toolchain.cmake", PREPARE.with_name("private-toolchain.cmake").read_bytes())
            archive.bytes("provenance/software-tools.json", extra)
            archive.bytes("README.md", README.encode("utf-8"))
            for name, args in (("cppapplab.cmd", "--cli "), ("Start-CppAppLab.cmd", "")):
                archive.bytes(name, ('@echo off\r\nsetlocal DisableDelayedExpansion\r\n'
                                     '"%~dp0CppAppLab.exe" ' + args + '%*\r\nexit /b %ERRORLEVEL%\r\n').encode())
            archive.finish(data)
        except BaseException:
            archive.zip.close()
            target.unlink(missing_ok=True)
            raise
    (out / "SHA256SUMS").write_text(f"{digest(target)}  {target.name}\n", encoding="ascii", newline="\n")
    print(f"[PASS] Windows native R1: {target.name}, {len(entries)} pinned downloads "
          f"({data['first_start_tool_bytes'] / 2**20:.1f} MiB plus Python)")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("full", "lean", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--extra-lock", type=Path, required=True)
    args = parser.parse_args()
    package(args.full, args.lean, args.output, args.extra_lock)

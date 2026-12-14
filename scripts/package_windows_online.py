"""Derive a first-run download ZIP from the allowlisted Windows package."""
import json
import sys
import zipfile
from pathlib import Path
from package_windows_native import Archive, digest

full, lean, out = map(Path, sys.argv[1:])
out.mkdir(exist_ok=True)
target = out / "CppAppLab-Windows-x64-Native-Online-rc5.zip"
with zipfile.ZipFile(full) as src, zipfile.ZipFile(lean) as base:
    data = json.loads(src.read("package-manifest.json"))
    lean_data = json.loads(base.read("package-manifest.json"))
    assert data["source_commit"] == lean_data["source_commit"]
    data["profile"] = "native-online"
    # The MSYS2 CA post-install hook generates machine-specific Java/trust stores.
    # Downloads use Windows trust via .NET and Python, never a private CA store.
    ca = "mingw-w64-ucrt-x86_64-ca-certificates"
    inventory = src.read(f"provenance/msys2/{ca}/files").decode().splitlines()
    omitted = {n.removeprefix("ucrt64/") for n in inventory if n.startswith("ucrt64/")}
    data["tool_files"] = {n[10:]: v["sha256"] for n, v in data["files"].items()
                          if n.startswith("toolchain/") and n[10:] not in omitted}
    data["excluded_packages"] = [ca]
    assert "bin/g++.exe" in data["tool_files"]
    data["limits"] = ["First run requires python.org and repo.msys2.org."] + data["limits"][1:]
    archive = Archive(target)
    for name in base.namelist():
        if name in {"EXTERNAL_TOOLCHAIN", "package-manifest.json", "README.md", "BUILD-INFO.txt",
                    "cppapplab.cmd", "Start-CppAppLab.cmd", "README-REPOSITORY.md"}:
            continue
        archive.bytes(name, base.read(name))
    archive.bytes("prepare-runtime.py", Path("packaging/windows/prepare-runtime.py").read_bytes())
    archive.bytes("README.md", """# CppAppLab Windows x64 RC5
完整解压到可写的短路径，例如 D:\\CppLab。双击 CppAppLab.exe，首次联网自动准备私有组件，完成后可离线使用。无需手动安装 Ninja、GoogleTest、Python 或 MSYS2。
W1–W9 全部 25 门正式课程均走 Windows 原生路径，无需 WSL。涉及真实符号链接的验收需要系统允许创建符号链接，例如启用开发人员模式。
命令行可运行 cppapplab.cmd --help。下载中断后重新启动即可重试。
""".encode())
    for name, args in [("cppapplab.cmd", "--cli "), ("Start-CppAppLab.cmd", "")]:
        archive.bytes(name, ('@echo off\r\nsetlocal DisableDelayedExpansion\r\n"%~dp0CppAppLab.exe" '+args+'%*\r\nexit /b %ERRORLEVEL%\r\n').encode())
    archive.finish(data)
(out / "SHA256SUMS").write_text(f"{digest(target)}  {target.name}\n", encoding="ascii")

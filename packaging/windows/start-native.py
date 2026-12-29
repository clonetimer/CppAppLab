"""Native Windows workbench launcher for bundled or explicitly selected external tools."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def ascii_tool_path(path: Path) -> Path | None:
    def suitable(value: Path) -> bool:
        return all(32 <= ord(ch) <= 126 and ch != ";" for ch in str(value))

    if suitable(path):
        return path
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    short_name = kernel.GetShortPathNameW
    short_name.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    short_name.restype = ctypes.c_uint32
    needed = short_name(str(path), None, 0)
    if needed:
        buffer = ctypes.create_unicode_buffer(needed)
        copied = short_name(str(path), buffer, needed)
        if 0 < copied < needed:
            alias = Path(buffer.value)
            if suitable(alias) and alias.is_absolute() and os.path.samefile(path, alias):
                return alias
    return None


def restrict_tool_path(tools: Path, system: Path, *, online: bool = False) -> None:
    # Keep only the S2 Git executable in memory, never its directory on PATH.
    import s2_git
    s2_git.remember_windows_git(tools / "mingit/cmd/git.exe" if online else None)
    os.environ["PATH"] = os.pathsep.join((str(tools / "bin"), str(system / "System32"), str(system)))


def check_online_tools(root: Path, web) -> None:
    prefix = root / "toolchain"
    for name in (".ready", "mingit/cmd/git.exe", "bin/objdump.exe", "bin/Qt6Widgets.dll",
                 "bin/Qt6Sql.dll", "lib/cmake/Qt6/Qt6Config.cmake", "lib/cmake/GTest/GTestConfig.cmake"):
        if not (prefix / name).is_file():
            raise RuntimeError(f"私有开发工具不完整，缺少 {name}。请重新解压到空目录并启动。")
        web._validate_native_path_chain(prefix / name)
    manifest = root / "package-manifest.json"
    web._validate_native_path_chain(manifest)
    try:
        sha = json.loads(manifest.read_bytes())["source_commit"]
        ready = (prefix / ".ready").read_text(encoding="ascii").strip()
        if not ready or ready != sha:
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("工具链与程序包版本不一致。请将新版解压到空目录，不要覆盖旧版。") from exc


def configure(root: Path, web) -> tuple[Path, Path]:
    if os.name != "nt" or struct.calcsize("P") != 8:
        raise RuntimeError("This package requires 64-bit Windows.")
    binary = root / "bin/cppapplab.exe"
    runtime = root / "runtime/python.exe"
    external = (root / "EXTERNAL_TOOLCHAIN").is_file()
    online = not external and (root / "prepare-runtime.py").is_file()
    if external:
        configured = os.environ.get("CPPAPPLAB_UCRT64_ROOT")
        if not configured or not Path(configured).is_absolute():
            raise RuntimeError("Install MSYS2 UCRT64 GCC and set CPPAPPLAB_UCRT64_ROOT to its absolute ucrt64 directory.")
        prefix = Path(configured).absolute()
        runtime = Path(sys.executable).absolute()
        if sys.version_info < (3, 12):
            raise RuntimeError("Install 64-bit Python 3.12 or newer.")
    else:
        prefix = root / "toolchain"
    for path in (root, binary, runtime, prefix, root / "course/tasks.tsv"):
        web._validate_native_path_chain(path)
    if not external and not os.path.samefile(sys.executable, runtime):
        raise RuntimeError("Launch with the bundled runtime/python.exe.")
    for name in ("g++.exe", "gcc.exe", "cmake.exe", "ctest.exe", "ninja.exe", "gdb.exe"):
        if not (prefix / "bin" / name).is_file():
            raise RuntimeError(f"Incomplete selected UCRT64 toolchain: {name}")
    if online:
        check_online_tools(root, web)
    tools = ascii_tool_path(prefix)
    if tools is None:
        raise RuntimeError("请将程序包解压到可写的英文目录（可含空格），例如 D:\\CppAppLab。"
                           "用户名、学员工作区和学习记录仍可使用中文。"
                           "MinGW toolchain needs an ASCII path or an existing verified short alias.")

    # Do not inherit unrelated host compilers, CMake packages, Python installs,
    # include/library search paths, or user-set compiler launcher flags.
    clear_exact = {
        "CC", "CXX", "CPP", "CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS",
        "CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "OBJC_INCLUDE_PATH",
        "INCLUDE", "LIB", "LIBPATH", "LIBRARY_PATH", "COMPILER_PATH",
        "GCC_EXEC_PREFIX", "MAKEFLAGS", "MFLAGS", "GTEST_ROOT",
        "GTest_DIR".upper(), "MSYSTEM", "MSYS", "MINGW_PREFIX"
    }
    for key in tuple(os.environ):
        upper = key.upper()
        if upper in clear_exact or upper.startswith(
                ("CMAKE_", "CTEST_", "GTEST_", "PYTHON", "PKG_CONFIG_", "MSYS2_",
                 "QT_", "QML_", "QT6_", "QTDIR")):
            os.environ.pop(key, None)
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    restrict_tool_path(tools, system, online=online)
    os.environ["CMAKE_PREFIX_PATH"] = str(tools)
    # MSYS2 GCC is built with --with-sysroot=/ucrt64 and native headers
    # relative to that root. A relocated prefix must not depend on the
    # driver rediscovering its original installation name or drive.
    for relative in ("include/wchar.h", "include/windows.h"):
        if not (tools / relative).is_file():
            raise RuntimeError(f"Incomplete selected native headers: {relative}")
    os.environ["CPPAPPLAB_NATIVE_SYSROOT"] = tools.as_posix()
    os.environ["CPPAPPLAB_DATA_DIR"] = str(root)
    os.environ["CPPAPPLAB_LAUNCH_COMMAND"] = str(root / "cppapplab.cmd")
    os.environ["CPPAPPLAB_NATIVE_PROFILE"] = "external" if external else "bundled"
    if external:
        os.environ["CPPAPPLAB_PYTHON"] = str(runtime)
        os.environ["CPPAPPLAB_UCRT64_ROOT"] = str(prefix)
        if not (prefix / "lib/cmake/GTest/GTestConfig.cmake").is_file():
            raise RuntimeError("Install mingw-w64-ucrt-x86_64-gtest in the selected UCRT64 prefix.")
        version = subprocess.check_output([str(tools / "bin/g++.exe"), "-dumpfullversion",
                                           "-dumpversion"], text=True, timeout=10).strip()
        if version != "16.2.0":
            raise RuntimeError(f"Validated external GCC 16.2.0 required; found {version}.")

    override = os.environ.get("CPPAPPLAB_NATIVE_BUILD_ROOT")
    cache = Path(override).absolute() if override else Path(tempfile.gettempdir()) / "CppAppLab-native-build"
    web._validate_native_path_chain(cache, allow_missing=True)
    cache.mkdir(parents=True, exist_ok=True)
    web._validate_native_path_chain(cache)
    ascii_cache = ascii_tool_path(cache)
    if ascii_cache is None and not override:
        # A writable package directory is the explicit second choice; never
        # create a global system folder or require elevation.
        cache = root / "build-cache"
        web._validate_native_path_chain(cache, allow_missing=True)
        cache.mkdir(exist_ok=True)
        web._validate_native_path_chain(cache)
        ascii_cache = ascii_tool_path(cache)
    if ascii_cache is None:
        raise RuntimeError("无法建立英文编译缓存目录，请设置 CPPAPPLAB_NATIVE_BUILD_ROOT "
                           "为当前用户可写的本地英文目录。")
    temp = ascii_cache / "tmp"
    web._validate_native_path_chain(temp, allow_missing=True)
    temp.mkdir(exist_ok=True)
    web._validate_native_path_chain(temp)
    os.environ["CPPAPPLAB_NATIVE_BUILD_ROOT"] = str(ascii_cache)
    os.environ["TEMP"] = os.environ["TMP"] = str(temp)
    # Reset Python's cached temp discovery after setting this child-only path.
    tempfile.tempdir = None
    return binary, tools


def symlink_capability() -> bool:
    with tempfile.TemporaryDirectory(prefix="cppapplab-link-check-") as directory:
        target = Path(directory) / "target.txt"
        link = Path(directory) / "link.txt"
        target.write_text("probe", encoding="ascii")
        try:
            os.symlink(target, link, target_is_directory=False)
            return link.is_symlink() and link.read_text(encoding="ascii") == "probe"
        except OSError:
            return False


def verify_tools(binary: Path, prefix: Path) -> None:
    target = subprocess.check_output([str(prefix / "bin/g++.exe"), "-dumpmachine"],
                                     text=True, timeout=10).strip()
    if target != "x86_64-w64-mingw32":
        raise RuntimeError("Selected compiler target is not native Windows x64.")
    print("Compiler target:", target, flush=True)
    for command in [binary, *(prefix / "bin" / name for name in
                              ("g++.exe", "cmake.exe", "ctest.exe", "ninja.exe", "gdb.exe"))]:
        output = subprocess.check_output([str(command), "--version"], timeout=30)
        print(command.name + ": " + output.decode("utf-8", errors="replace").splitlines()[0],
              flush=True)

    # Versions and -dumpmachine do not exercise the C/C++ header search,
    # startup objects, linker, or runtime DLLs. Test the actual relocated
    # toolchain with the same explicit sysroot used by the learning engine.
    compiler = prefix / "bin/g++.exe"
    sysroot = "--sysroot=" + prefix.as_posix()
    with tempfile.TemporaryDirectory(prefix="cppapplab-tool-probe-") as directory:
        work = Path(directory)
        (work / "probe.cpp").write_text(
            '#include <cwchar>\n#include <windows.h>\n#include <iostream>\n'
            'int main() { if (std::wcslen(L"ok") != 2 || !GetCurrentProcessId()) '
            'return 1; std::cout << "native-sysroot-ok\\n"; }\n',
            encoding="ascii")
        result = subprocess.run(
            [str(compiler), sysroot, "-std=c++17", "-Wall", "-Wextra",
             "-Wpedantic", "-Werror", "-v", "probe.cpp", "-o", "probe.exe"],
            cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=60, encoding="utf-8", errors="replace")
        if result.returncode:
            raise RuntimeError("Relocated GCC compile/link probe failed:\n" + result.stdout)
        output = subprocess.check_output([str(work / "probe.exe")], cwd=work, timeout=10)
        if output.strip() != b"native-sysroot-ok":
            raise RuntimeError("Relocated GCC executable probe returned unexpected output.")
    print("Native compiler sysroot:", prefix, flush=True)
    print("[PASS] Relocated GCC C++17 header, link and executable probe.", flush=True)


def verify_software_tools(prefix: Path) -> None:
    """Probe the same private Git, Qt and SQLite stack used by S2 and S7."""
    import qt_build
    import s2_git

    git = s2_git._windows_git()
    if git is None or not git.samefile(prefix / "mingit/cmd/git.exe"):
        raise RuntimeError("无法定位当前工具包的 Git。请检查完整解压的目录。")
    with tempfile.TemporaryDirectory(prefix="cppapplab-git-probe-") as directory:
        home = Path(directory)
        subprocess.run([str(git), "init", "-q", "-b", "main"], cwd=home,
                       env=s2_git._environment(git, home), check=True, timeout=20)
    result = qt_build.verify(7, qt_build.solution(7))
    if not result["ok"]:
        raise RuntimeError(result["message"] + "\n" + result["log"])
    print("[PASS] Private Git + Qt 6 Widgets/QSQLITE probe.", flush=True)


def main() -> int:
    # Embedded Python ignores PYTHONIOENCODING in isolated mode. Windows
    # redirected output may otherwise default to cp1252 (or another ANSI
    # codepage), crashing on the Chinese startup message before any tools run.
    # Set the encoding of our own streams, never the user's global codepage.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description="CppAppLab for native Windows x64")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--verify-tools", action="store_true")
    parser.add_argument("--cli", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    root = Path(__file__).absolute().parent
    # Official embeddable Python uses isolated ._pth mode. Explicitly insert
    # only this package's existing server directory; do not enable site/pip.
    sys.path.insert(0, str(root / "web/server"))
    import cppapplab_web as web
    try:
        binary, prefix = configure(root, web)
        if args.cli is not None:
            return subprocess.call([str(binary), *args.cli], cwd=root)
        online = (root / "prepare-runtime.py").is_file() and not (root / "EXTERNAL_TOOLCHAIN").is_file()
        print("CppAppLab Windows 原生版" if online else "CppAppLab Windows 原生候选包", flush=True)
        if (root / "EXTERNAL_TOOLCHAIN").is_file():
            print("外部工具链模式：使用已安装的 Python 与 UCRT64。", flush=True)
        if (root / "EXTERNAL_TOOLCHAIN").is_file() and not args.verify_tools:
            verify_tools(binary, prefix)
        if not symlink_capability():
            print("注意：当前账户不能创建真实文件符号链接。W1 可用；"
                  "W2–W4 完整验收需要 Windows 开发者模式或相应权限。"
                  "本程序不会修改系统设置。", flush=True)
        if args.verify_tools:
            verify_tools(binary, prefix)
            if online:
                verify_software_tools(prefix)
            return 0
        options = ["--root", str(root), "--cppapplab", str(binary),
                   "--host", "127.0.0.1", "--port", str(args.port)]
        if not args.no_browser:
            options.append("--open-browser")
        return web.main(options)
    except (OSError, RuntimeError, web.ApiError, subprocess.SubprocessError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

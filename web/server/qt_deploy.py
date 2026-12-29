"""Build a local teaching archive from the CMake install tree. Python 3.10+."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import zipfile


PROGRAM = "todo_desktop"
WINDOWS = os.name == "nt"
EXE = ".exe" if WINDOWS else ""
APP = "TaskBook" if PROGRAM == "todo_desktop" else "ReadLog"


def archive_name(app: str) -> str:
    if WINDOWS:
        return app + "-windows-x64.zip"
    info = Path("/etc/os-release").read_text(encoding="utf-8")
    match = re.search(r'^VERSION_ID="?([0-9]+\.[0-9]+)"?$', info, re.M)
    version = "ubuntu-" + match[1] if match and re.search(r'^ID="?ubuntu"?$', info, re.M) else "linux"
    return f"{app}-{version}-x64.tar.gz"


def checked(command, *, env=None, cwd=None, timeout=90):
    result = subprocess.run(command, env=env, cwd=cwd, timeout=timeout, capture_output=True)
    if result.returncode:
        tail = (result.stdout + result.stderr).decode("utf-8", "replace")[-1300:]
        raise RuntimeError(f"{command[0]} exited {result.returncode}: {tail}")
    return result.stdout.decode("utf-8", "replace")


def copy_plugins(qt: Path, base: Path) -> list[Path]:
    files = []
    for group, name in (("platforms", "qwindows" if WINDOWS else "qxcb"),
                        ("platforms", "qoffscreen"), ("sqldrivers", "qsqlite")):
        names = (name + ".dll", "lib" + name + ".dll") if WINDOWS else ("lib" + name + ".so",)
        source = next((qt / group / n for n in names if (qt / group / n).is_file()), None)
        if not source:
            raise RuntimeError(f"Qt plugin {name} missing in {qt}")
        target = base / "plugins" / group / source.name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(source, target)
        files.append(target)
    (base / "qt.conf").write_text("[Paths]\nPrefix=.\nPlugins=plugins\n", encoding="ascii")
    return files


def windows_runtime(inputs: list[Path], base: Path, tools: Path):
    # Restrict dependencies to the chosen UCRT64 distribution. Never copy System32.
    available = {p.name.lower(): p for p in tools.glob("*.dll")}
    seen = set()
    pending = list(inputs)
    while pending:
        path = pending.pop()
        report = checked([str(tools / "objdump.exe"), "-p", str(path)], timeout=20)
        for dll in re.findall(r"DLL Name:\s*([^\s]+)", report, re.I):
            name = dll.lower()
            if name in seen or name not in available:
                continue
            seen.add(name)
            source = available[name]
            shutil.copy2(source, base / source.name)
            pending.append(source)
    if not {"qt6core.dll", "qt6widgets.dll", "qt6sql.dll"} <= seen:
        raise RuntimeError("Missing Qt runtime DLLs in " + str(tools))


def linux_runtime(inputs: list[Path], base: Path):
    # Inspect only the application and modules built/selected by this project.
    # The host provides its own ELF loader and glibc. Use the same Ubuntu series.
    lib = base / "lib"
    lib.mkdir()
    for path in inputs:
        report = checked(["ldd", str(path)])
        if "=> not found" in report:
            raise RuntimeError(report)
        for name, source in re.findall(r"^\s*([^\s/]+) => (/[^\n]+?) \(0x", report, re.M):
            if re.match(r"lib(c|m|dl|pthread|rt|util|resolv|nss_\w+|anl)\.so\.", name):
                continue
            if not (lib / name).exists():
                shutil.copy2(source, lib / name)
    for name in ("Core", "Gui", "Widgets", "Sql"):
        if not (lib / f"libQt6{name}.so.6").is_file():
            raise RuntimeError(f"Missing Qt6{name} in bundle")
    launcher = base.parent / PROGRAM
    launcher.write_bytes(('#!/bin/sh\nset -eu\n'
                          'root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
                          'export LD_LIBRARY_PATH="$root/bin/lib"\n'
                          'unset QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH\n'
                          'exec "$root/bin/' + PROGRAM + '" "$@"\n').encode())
    launcher.chmod(0o755)


def bundle(build: Path, folder: Path):
    checked(["cmake", "--build", str(build), "--target", "qt_paths"])
    qt, tools = map(Path, checked([str(build / ("qt_paths" + EXE))]).strip().splitlines())
    base = folder if WINDOWS else folder / "bin"
    checked(["cmake", "--install", str(build), "--prefix", str(base)])
    program = base / (PROGRAM + EXE)
    if not program.is_file():
        raise RuntimeError("[FAIL] app: desktop executable missing")
    inputs = [program]
    if APP == "TaskBook":
        plugin = base / "task_plugins" / ("task_duplicates.dll" if WINDOWS else "task_duplicates.so")
        if not plugin.is_file():
            raise RuntimeError("[FAIL] plugin: expected module inside task_plugins")
        inputs.append(plugin)
    inputs += copy_plugins(qt, base)
    if WINDOWS:
        windows_runtime(inputs, base, tools)
    else:
        linux_runtime(inputs, base)


def clean_env():
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "TEMP", "TMP",
        "TMPDIR", "HOME", "LANG", "LC_ALL", "XDG_RUNTIME_DIR", "FONTCONFIG_PATH"}}
    env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32") if WINDOWS else "/usr/bin:/bin"
    env["QT_QPA_PLATFORM"] = "offscreen"
    return env


def run_app(folder: Path, *args: str) -> str:
    return checked([str(folder / (PROGRAM + EXE)), *args], cwd=folder.parent, env=clean_env(), timeout=30)


def upgrade(build: Path, new: Path, scratch: Path):
    # Stage the two distinct executable versions in different installation trees.
    checked(["cmake", "--build", str(build), "--target", "todo_previous", "--parallel", "2"], timeout=180)
    old = scratch / "v1" / APP
    shutil.copytree(new, old)
    shutil.copy2(build / ("todo_previous" + EXE), (old if WINDOWS else old / "bin") / (PROGRAM + EXE))
    home = scratch / "profile"
    home.mkdir()
    db = home / "CppAppLab" / "TaskBook" / "tasks.sqlite"
    for number, location, action in ((1, old, "--seed-v1"), (2, new, "--verify-v2"), (2, new, "--verify-v2")):
        output = run_app(location, action, str(home))
        if f"TASKBOOK_OK v{number}" not in output or not db.is_file():
            raise RuntimeError("Could not restore the original data folder")
        with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            index = connection.execute("SELECT count(*) FROM sqlite_master WHERE type='index' AND name='tasks_title'").fetchone()[0]
            rows = connection.execute("SELECT title FROM tasks ORDER BY id").fetchall()
        connection.close()
        if version != number or index != number - 1 or rows != [("  周报 'A'  ",)]:
            raise RuntimeError("Schema, index or data did not survive upgrade")
    print("[PASS] upgrade v1 -> v2 -> v2: SQLite, title index and compact setting")


def create(build: Path, out: Path):
    # Only the freshly installed tree enters the archive. Extract our own output
    # into an empty directory and test without the compiler or the Qt SDK on PATH.
    out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="deploy-", dir=out) as tmp:
        scratch = Path(tmp).resolve()
        root = scratch / "stage" / APP
        bundle(build, root)
        archive = scratch / archive_name(APP)
        unpack = scratch / "clean install"
        unpack.mkdir()
        if WINDOWS:
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as z:
                for p in sorted(root.rglob("*")):
                    if p.is_file():
                        z.write(p, p.relative_to(root.parent))
            with zipfile.ZipFile(archive) as z:
                z.extractall(unpack)
        else:
            with tarfile.open(archive, "w:gz", compresslevel=3) as tar:
                tar.add(root, arcname=APP)
            with tarfile.open(archive, "r:gz") as tar:
                tar.extractall(unpack, filter="data") if hasattr(tarfile, "data_filter") else tar.extractall(unpack)
        application = unpack / APP
        if APP == "TaskBook":
            try:
                upgrade(build, application, scratch)
            except RuntimeError as error:
                raise RuntimeError(f"[FAIL] data: {error}") from error
        expected = "TASKBOOK_OK v2" if APP == "TaskBook" else "READLOG_OK"
        if expected not in run_app(application, "--self-test"):
            raise RuntimeError("Self-test produced no success evidence")
        archive.replace(out / archive.name)
        print("[PASS] unpacked " + archive.name + " " + expected)


if __name__ == "__main__":
    try:
        create(Path(sys.argv[1] if len(sys.argv) > 1 else "build").resolve(), Path("dist").resolve())
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)

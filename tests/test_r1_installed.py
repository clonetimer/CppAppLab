"""Exercise the extracted R1 product, including first use, without a checkout server."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
import urllib.request

from test_software_track_browser import ROOT, exercise

WINDOWS = os.name == "nt"


def product_environment(scratch: Path, port: int) -> dict[str, str]:
    home = scratch / "学员 Home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith((
        "CPPAPPLAB_", "PYTHON", "GIT_", "CMAKE_", "CTEST_", "MSYS", "MINGW", "QT_", "QT6_", "QTDIR",
    ))}
    env.update(HOME=str(home), USERPROFILE=str(home), CPPAPPLAB_STATE_DIR=str(home / "state"),
               CPPAPPLAB_WEB_PORT=str(port), CPPAPPLAB_NO_PAUSE="1")
    if WINDOWS:
        system = Path(os.environ["SystemRoot"])
        env.update(PATH=os.pathsep.join(map(str, (system / "System32", system))),
                   CPPAPPLAB_NATIVE_BUILD_ROOT=str(scratch / "cache"))
    return env


def prepare(package: Path, scratch: Path, env: dict[str, str], port: int) -> list[str]:
    if not WINDOWS:
        subprocess.run([str(package / "prepare-ubuntu"), "--check"], cwd=scratch, env=env, check=True)
        subprocess.run([str(package / "cppapplab"), "--help"], cwd=scratch, env=env, check=True)
        return [str(package / "start-web-workbench")]
    launcher = str(package / "CppAppLab.exe")
    assert not (package / "runtime").exists() and not (package / "toolchain").exists()
    assert (package / "prepare-runtime.py").is_file()
    subprocess.run([launcher, "--verify-tools"], cwd=scratch, env=env, check=True, timeout=1800)
    assert (package / "runtime/python.exe").is_file() and (package / "toolchain/.ready").is_file()
    subprocess.run([launcher, "--cli", "--help"], cwd=scratch, env=env, check=True, timeout=30)
    subprocess.run([str(package / "Dev-PowerShell.cmd"), "--check"], cwd=scratch, env=env,
                   check=True, timeout=60)
    return [launcher, "--no-browser", "--port", str(port)]


def use_private_exports(package: Path) -> None:
    # Only the *test client* rebuilds downloads with these settings. The
    # independently launched product has to discover all the tools itself.
    prefix = package / "toolchain"
    system = Path(os.environ["SystemRoot"])
    for key in tuple(os.environ):
        if key.upper().startswith(("CMAKE_", "CTEST_", "QT_", "QT6_", "QTDIR", "GIT_", "MSYS", "MINGW")) or key in {
                "CC", "CXX", "CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "CPATH", "CPLUS_INCLUDE_PATH",
                "COMPILER_PATH", "LIBRARY_PATH", "GCC_EXEC_PREFIX"}:
            os.environ.pop(key)
    tools, mingit = prefix / "bin", prefix / "mingit/cmd"
    toolchain = package / "private-toolchain.cmake"
    assert toolchain.is_file()
    os.environ.update(PATH=os.pathsep.join(map(str, (tools, mingit, system / "System32", system))),
                      GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                      CMAKE_TOOLCHAIN_FILE=str(toolchain), CMAKE_PREFIX_PATH=str(prefix),
                      CMAKE_GENERATOR="Ninja", CPPAPPLAB_NATIVE_SYSROOT=str(prefix))
    for name in ("git", "cmake", "ctest", "g++", "ninja"):
        expected = (mingit if name == "git" else tools) / (name + ".exe")
        actual = shutil.which(name)
        assert actual and expected.samefile(actual), (name, expected, actual)


def wait_ready(process, base: str) -> None:
    deadline = time.monotonic() + 90
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while process.poll() is None and time.monotonic() < deadline:
        try:
            with opener.open(base + "/api/v1/health", timeout=8) as response:
                data = json.load(response)
            assert data["status"] == "ok" and data["service"] == "CppAppLab", data
            return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"Installed workbench failed to become ready, exit={process.poll()}")


def main(package: Path) -> None:
    from playwright.sync_api import sync_playwright

    images = ROOT / "build/screenshots"
    images.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="r1-") as tmp:
        scratch = Path(tmp).resolve()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            env = product_environment(scratch, port)
            command = prepare(package, scratch, env, port)
        base = f"http://127.0.0.1:{port}"
        process = subprocess.Popen(command, cwd=scratch, env=env, stdin=subprocess.DEVNULL)
        try:
            wait_ready(process, base)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_BIN"))
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                try:
                    with patch.dict(os.environ):
                        if WINDOWS:
                            use_private_exports(package)
                        exercise(page, base, images)
                    workspace = Path(env["HOME"]) / "cppapplab-work"
                    assert all((workspace / f".software-s{stage}.package").stat().st_size > 0
                               for stage in (13, 14))
                    assert process.poll() is None
                except Exception:
                    if not page.is_closed():
                        page.screenshot(path=images / "installed-failure.png")
                    raise
                finally:
                    browser.close()
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
        print("[PASS] Extracted product, S1-S14, both application downloads and exported source rebuilds.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))

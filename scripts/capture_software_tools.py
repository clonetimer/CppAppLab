"""Generate a reviewable incremental Qt/MinGit lock on a clean Windows acquisition runner."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import zipfile

from package_windows_native import digest
from verify_windows_toolchain_lock import PREFIX, installed_versions, parse_plan, verify_archives


def mingit():
    # Compare the upstream release digest and the actual portable ZIP before pinning it.
    data = json.loads(subprocess.check_output(
        ["gh", "api", "repos/git-for-windows/git/releases/latest"], timeout=90))
    asset, = [a for a in data["assets"] if re.fullmatch(r"MinGit-[0-9.]+(?:\.windows\.\d+)?-64-bit\.zip", a["name"])]
    name = asset["name"]
    url = asset["browser_download_url"]
    if not re.fullmatch(r"https://github.com/git-for-windows/git/releases/download/v[0-9.]+\.windows\.\d+/"
                        + re.escape(name), url) or not re.fullmatch(r"sha256:[0-9a-f]{64}", asset["digest"]):
        raise ValueError("Expected the official 64-bit MinGit release and SHA-256")
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / name
        with urlopen(url, timeout=120) as source, archive.open("xb") as target:
            target.write(source.read(asset["size"] + 1))
        if archive.stat().st_size != asset["size"] or "sha256:" + digest(archive) != asset["digest"]:
            raise ValueError("MinGit download did not match the GitHub release")
        with zipfile.ZipFile(archive) as z:
            if z.testzip() or "cmd/git.exe" not in z.namelist():
                raise ValueError("Invalid MinGit ZIP")
        return dict(filename=name, url=url, sha256=digest(archive), bytes=archive.stat().st_size)


def qt(msys: Path):
    # setup-msys2 performs signature verification when installing qt6-base.
    # Record only the incremental closure. Never overwrite the frozen compiler or runtime.
    base = json.loads(Path("packaging/windows/ucrt64-archives.json").read_bytes())["packages"]
    installed = installed_versions(msys)
    extra = {k: v for k, v in installed.items() if k not in base}
    if PREFIX + "qt6-base" not in extra:
        raise RuntimeError("Missing Qt 6")
    for name in sorted(installed.keys() & base.keys()):
        if installed[name] != base[name]["version"]:
            print(f"Reusing tested core package {name} {base[name]['version']} instead of {installed[name]}")
    pacman = msys / "usr/bin/pacman.exe"
    env = dict(os.environ, PATH=str(pacman.parent) + os.pathsep + os.environ["PATH"], MSYSTEM="MSYS", LC_ALL="C")
    names = [f"ucrt64/{k}={v}" for k, v in sorted(extra.items())]
    command = [str(pacman), "--noconfirm", "--noprogressbar", "--color", "never"]
    plan = subprocess.check_output(command + ["-Sp", "--print-format", "%n|%v|%r|%f|%h", *names],
                                   env=env, encoding="utf-8", timeout=120)
    records = parse_plan(plan, extra)
    subprocess.run(command + ["-Sw", "--cachedir", "/var/cache/pacman/pkg", *names],
                   env=env, check=True, timeout=600)
    verify_archives(records, msys / "var/cache/pacman/pkg")
    return {k: {field: v[field] for field in ("filename", "url", "sha256", "bytes")}
            for k, v in records.items()}


if __name__ == "__main__":
    packages = qt(Path(sys.argv[1]))
    print(f"Verified {len(packages)} additional packages")
    release = mingit()
    print("Verified", release["filename"], release["sha256"])
    Path(sys.argv[2]).write_text(json.dumps(dict(packages=packages, mingit=release),
                                            indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

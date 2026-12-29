"""Prepare a private, relocatable Windows UCRT64 + Qt + MinGit environment."""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tarfile
import tempfile
import time
from urllib.parse import unquote
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
PREFIX = "mingw-w64-ucrt-x86_64-"
MIRROR = "https://repo.msys2.org/mingw/ucrt64/"
MINGIT = "https://github.com/git-for-windows/git/releases/download/"
EXCLUDED = PREFIX + "ca-certificates"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_entry(entry, package=None):
    name = entry["filename"]
    url = unquote(entry["url"])
    if not re.fullmatch(r"[A-Za-z0-9_+.~@-]+", name):
        raise ValueError("Unsafe download filename")
    if package is None:
        if (not re.fullmatch(r"MinGit-[0-9.]+(?:\.windows\.\d+)?-64-bit\.zip", name)
                or not re.fullmatch(re.escape(MINGIT) + r"v[0-9.]+\.windows\.\d+/" + re.escape(name), url)):
            raise ValueError("Expected a versioned Git for Windows x64 MinGit release")
    elif (not package.startswith(PREFIX) or not name.startswith(package + "-")
          or not name.endswith((".pkg.tar.zst", ".pkg.tar.xz")) or url != MIRROR + name):
        raise ValueError("Invalid UCRT64 archive source: " + name)
    if (type(entry["bytes"]) is not int or entry["bytes"] <= 0
            or not re.fullmatch("[a-f0-9]{64}", entry["sha256"])):
        raise ValueError("Missing download size or digest: " + name)


def sources(frozen, extra):
    fixed = frozen["packages"]
    additions = extra["packages"]
    if PREFIX + "qt6-base" not in additions or fixed.keys() & additions.keys():
        raise ValueError("Qt lock missing or conflicts with frozen toolchain")
    entries = []
    for package, entry in {**fixed, **additions}.items():
        check_entry(entry, package)
        if package != EXCLUDED:
            entries.append(entry)
    check_entry(extra["mingit"])
    entries.append(extra["mingit"])
    if len({entry["filename"].casefold() for entry in entries}) != len(entries):
        raise ValueError("Conflicting download filenames")
    return entries


def download(cache, entry):
    """Reuse only complete, rehashed archives. Never expose a partial download."""
    path = cache / entry["filename"]
    expected = entry["bytes"]

    def verified(p):
        return p.is_file() and p.stat().st_size == expected and sha256(p) == entry["sha256"]

    if not path.is_symlink() and verified(path):
        return path
    for attempt in range(4):
        try:
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                part = Path(tmp) / "part"
                with urllib.request.urlopen(entry["url"], timeout=90) as response, part.open("xb") as target:
                    if not response.geturl().startswith("https://"):
                        raise ValueError("Insecure redirect: " + path.name)
                    while chunk := response.read(1024 * 1024):
                        if target.tell() + len(chunk) > expected:
                            raise ValueError("Unexpected download size: " + path.name)
                        target.write(chunk)
                if not verified(part):
                    raise ValueError("Checksum mismatch: " + path.name)
                part.replace(path)
            return path
        except (OSError, ValueError) as exc:
            if attempt == 3:
                raise RuntimeError(f"Download failed for {path.name}: {exc}") from exc
            time.sleep(2 ** attempt)


def relative(name):
    path = PurePosixPath(name)
    if not path.parts or path.is_absolute() or ".." in path.parts or ":" in name or "\\" in name:
        raise ValueError("Unsafe package path: " + name)
    return path


def extract_ucrt(path, tools, aliases):
    # MSYS2 uses forward-slash UCRT prefixes. Do not install its MSYS layer,
    # run post-install scripts, or create any links in the Windows file system.
    with tarfile.open(path, "r|xz" if path.suffix == ".xz" else "r|zst") as archive:
        for member in archive:
            if not member.name.startswith("ucrt64/") or member.isdir():
                continue
            destination = tools / relative(member.name.removeprefix("ucrt64/"))
            if member.isfile():
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as stream, destination.open("xb") as target:
                    shutil.copyfileobj(stream, target)
            elif member.islnk() or member.issym():
                # Hard links are relative to the archive root, symlinks to their parent.
                base = destination.parent if member.issym() else tools.parent
                target = member.linkname
                if target.startswith("/ucrt64/"):
                    base, target = tools.parent, target[1:]
                source = (base / target).resolve()
                if not source.is_relative_to(tools):
                    raise ValueError("Untrusted UCRT64 alias: " + member.name)
                aliases[destination] = source
            else:
                raise ValueError("Unexpected UCRT64 file type: " + member.name)


def verify_tools(tools, expected, aliases):
    # The base toolchain has an independent per-file inventory. Resolve MSYS2
    # aliases by that inventory first, then materialise additional Qt file aliases.
    verified = {}
    missing = []
    for name, digest in expected.items():
        path = tools / relative(name)
        if not path.exists():
            missing.append((path, digest))
        elif sha256(path) != digest:
            raise ValueError("Tool mismatch: " + name)
        else:
            verified[digest] = path
    for path, digest in missing:
        if digest not in verified:
            raise ValueError("No verified source for alias: " + str(path))
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(verified[digest], path)
        if sha256(path) != digest:
            raise ValueError("Alias mismatch: " + str(path))
    pending = {p: source for p, source in aliases.items() if not p.exists()}
    while pending:
        available = [p for p, source in pending.items() if source.is_file()]
        if not available:
            raise ValueError("Unresolved package alias: " + str(next(iter(pending))))
        for p in available:
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pending.pop(p), p)


def install(root):
    dest = root / "toolchain"
    if dest.exists():
        if (dest / ".ready").is_file():
            return
        raise RuntimeError("Existing incomplete toolchain. Extract the ZIP into a new empty folder.")
    manifest = json.loads((root / "package-manifest.json").read_bytes())

    def lock(name, key):
        raw = (root / "provenance" / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest[key]:
            raise ValueError("Toolchain lock changed: " + name)
        return json.loads(raw)

    entries = sources(lock("ucrt64-archives.json", "frozen_archive_lock_sha256"),
                      lock("software-tools.json", "software_tools_sha256"))
    cache = root / ".downloads"
    if cache.is_symlink() or cache.is_junction():
        raise ValueError("Download cache must be a real folder")
    cache.mkdir(exist_ok=True)
    print("Preparing private C++ tools, Qt 6 and Git. No system installation.", flush=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp, concurrent.futures.ThreadPoolExecutor(4) as pool:
        tools = Path(tmp) / "ucrt64"
        aliases = {}
        for i, path in enumerate(pool.map(lambda entry: download(cache, entry), entries), 1):
            print(f"[{i}/{len(entries)}] {path.name}", flush=True)
            if path.suffix == ".zip":
                with zipfile.ZipFile(path) as git:
                    for info in git.infolist():
                        relative(info.filename)
                    git.extractall(tools / "mingit")
            else:
                extract_ucrt(path, tools, aliases)
        verify_tools(tools, manifest["tool_files"], aliases)
        for name in ("bin/Qt6Core.dll", "bin/Qt6Widgets.dll", "bin/Qt6Sql.dll",
                     "bin/g++.exe", "bin/cmake.exe", "bin/ctest.exe", "bin/ninja.exe",
                     "bin/gdb.exe", "bin/objdump.exe", "mingit/cmd/git.exe"):
            if not (tools / name).is_file():
                raise ValueError("Missing tool component: " + name)
        (tools / ".ready").write_text(manifest["source_commit"] + "\n", encoding="ascii")
        tools.rename(dest)
    print("Private toolchain ready. Later starts can run offline.", flush=True)
    for item in entries:
        try:
            (cache / item["filename"]).unlink(missing_ok=True)
        except OSError:
            pass  # A failed cache cleanup must not invalidate a committed installation.


if __name__ == "__main__":
    try:
        install(ROOT)
    except (OSError, RuntimeError, ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
        print(f"Toolchain setup failed: {error}. Check your connection and retry.", file=sys.stderr)
        sys.exit(1)

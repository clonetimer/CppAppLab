"""First launch only. Populate an application-private UCRT64 tree from the CI lock."""
import concurrent.futures
import hashlib
import json
import shutil
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".downloads"


def download(entry):
    path = CACHE / entry["filename"]
    for attempt in range(4):
        try:
            if not path.exists():
                with urllib.request.urlopen(entry["url"], timeout=90) as response, path.open("xb") as out:
                    shutil.copyfileobj(response, out)
            with path.open("rb") as src:
                if (path.stat().st_size != entry["bytes"] or
                        hashlib.file_digest(src, "sha256").hexdigest() != entry["sha256"]):
                    raise ValueError(f"Checksum mismatch: {path.name}")
            return path
        except (OSError, ValueError):
            path.unlink(missing_ok=True)
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def main():
    if (ROOT / "toolchain").exists():
        raise RuntimeError("Existing incomplete toolchain. Extract the ZIP into a new empty folder.")
    CACHE.mkdir(exist_ok=True)
    lock = (ROOT / "provenance/ucrt64-archives.json").read_bytes()
    manifest = json.loads((ROOT / "package-manifest.json").read_bytes())
    if hashlib.sha256(lock).hexdigest() != manifest["frozen_archive_lock_sha256"]:
        raise ValueError("Invalid toolchain lock")
    entries = [entry for name, entry in json.loads(lock)["packages"].items()
               if name not in manifest["excluded_packages"]]
    print("Preparing private C++ tools from repo.msys2.org. No system installation.", flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as temp, concurrent.futures.ThreadPoolExecutor(4) as pool:
        dest = Path(temp)
        for i, path in enumerate(pool.map(download, entries), 1):
            print(f"[{i}/{len(entries)}] {path.name}", flush=True)
            with tarfile.open(path, "r|zst") as archive:
                for member in archive:
                    if member.name.startswith("ucrt64/") and member.isfile():
                        archive.extract(member, dest, filter="data")
        tools = dest / "ucrt64"
        # MSYS2 materializes archive hard links and symlink aliases on Windows.
        # Recreate their bytes only from an independently verified regular file.
        verified = {}
        missing = []
        for name, digest in manifest["tool_files"].items():
            path = tools / name
            if not path.exists():
                missing.append((path, digest))
                continue
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError("Tool mismatch: " + name)
            verified[digest] = path
        for path, digest in missing:
            if digest not in verified:
                raise ValueError("No verified source for alias: " + str(path))
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(verified[digest], path)
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError("Alias mismatch: " + str(path))
        print(f"Verified {len(manifest['tool_files'])} files including {len(missing)} aliases.", flush=True)
        (tools / ".ready").write_text("rc5")
        tools.rename(ROOT / "toolchain")
    for item in entries:
        (CACHE / item["filename"]).unlink(missing_ok=True)


if __name__ == "__main__":
    main()

"""Derive an allowlisted external-toolchain candidate from the verified full build.

No third-party toolchain/Python binaries are copied. Linked runtime and course
asset review is a separate public release gate, not a claim made by this tool.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

from package_windows_native import Archive, digest, git, safe_relative



def add_verified_file(archive: Archive, name: str, path: Path, root: Path) -> None:
    """Add a package-owned file once; tolerate only byte-identical case-exact repeats."""
    expected = {"sha256": digest(path), "bytes": path.stat().st_size}
    existing = next((item for item in archive.files if item.casefold() == name.casefold()), None)
    if existing is not None:
        if existing != name or archive.files[existing] != expected:
            raise RuntimeError("Conflicting duplicate archive entry: " + name)
        return
    archive.file(name, path, root)


def add_verified_bytes(archive: Archive, name: str, content: bytes) -> None:
    """Add generated provenance/notices once; reject any conflicting duplicate."""
    expected = {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
    existing = next((item for item in archive.files if item.casefold() == name.casefold()), None)
    if existing is not None:
        if existing != name or archive.files[existing] != expected:
            raise RuntimeError("Conflicting duplicate archive entry: " + name)
        return
    archive.bytes(name, content)


def package(root: Path, full: Path, prefix: Path, out: Path) -> Path:
    if os.name != "nt":
        raise RuntimeError("Native Windows build host required.")
    root, full, prefix = (p.resolve(strict=True) for p in (root, full, prefix))
    out = out.absolute()
    commit = git(root, "rev-parse", "HEAD").decode().strip()
    expected_sha, expected_name = (full.parent / "SHA256SUMS").read_text(
        encoding="ascii").strip().split(maxsplit=1)
    if expected_name != full.name or digest(full) != expected_sha:
        raise RuntimeError("Full candidate archive hash mismatch.")
    tracked = git(root, "ls-files", "-z", "--", "course", "labs", "cmake",
                  "web/server", "web/ui").decode("utf-8")
    payload = {safe_relative(name) for name in tracked.split("\0") if name and
               (not name.startswith("web/server/") or name.endswith(".py"))}
    # No executable/library/archive/font/image blobs may enter through the
    # course/UI allowlist. New file types require an explicit review.
    allowed_suffixes = {".cmake", ".tsv", ".md", ".txt", ".hpp", ".cpp",
                        ".sh", ".py", ".json", ".html", ".css", ".js"}
    for name in payload:
        if Path(name).suffix.lower() not in allowed_suffixes:
            raise RuntimeError("Unexpected learner asset type: " + name)
    fixed = {"CppAppLab.exe", "bin/cppapplab.exe", "start-native.py",
             "LICENSE", "README-REPOSITORY.md", "docs/CP7_WINDOWS_HANDOVER.md",
             "docs/CP7_WINDOWS_REDISTRIBUTION.md", "docs/PRODUCTIZATION_R1.md",
             "docs/COURSE_CONTENT_PROVENANCE.md",
             "provenance/acquisition-replay.json", "provenance/ucrt64-archives.json",
             "provenance/ucrt64-versions.json"}
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(full) as source:
        original = json.loads(source.read("package-manifest.json"))
        if (original["source_commit"] != commit or
                original["status"] != "CI_CANDIDATE_NOT_PUBLIC_RELEASE"):
            raise RuntimeError("Full candidate not bound to this checkout.")
        manifest = {key: value for key, value in original.items() if key != "files"}
        formal_task_ids = [
            line.split("\t", 1)[0]
            for line in (root / "course/tasks.tsv").read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")
        ]
        if len(formal_task_ids) != 25 or len(set(formal_task_ids)) != 25:
            raise RuntimeError("Expected exactly 25 unique formal Windows course task IDs.")
        manifest.update(
            formal_task_ids=formal_task_ids,
            profile="external-toolchain",
            python={"version": ".".join(map(str, sys.version_info[:3])),
                    "distribution": "external; not included", "minimum": "3.12"},
            toolchain_acquisition="External UCRT64; CI tested exact signed frozen versions",
            full_candidate_sha256=expected_sha,
            limits=[
                item for item in original["limits"]
                if not item.startswith("No public redistribution approval yet") and item != "W5-W9 need Linux/WSL2."
            ] + [
                "External Python and UCRT64 required; no compiler or Python distribution included.",
                "Owner-confirmed AI-generated source provenance review covers W1-W8 only; W9 was added in Windows Native R1 and is outside that earlier source-review scope.",
                "The W1-W8 provenance/content review and PE dependency review are engineering reviews, not legal advice or legal opinions.",
                "GCC/MinGW runtime import scope was inspected and six hash-pinned notices are included; the engine runtime DLLs are external UCRT64 dependencies and are not redistributed.",
                "Native 25-course Windows execution is validated by the separate 25/25 product acceptance; optional WSL2 handoff is not part of this native acceptance.",
            ],
        )
        dest = out / f"CppAppLab-Windows-x64-v{manifest['version']}-{commit[:12]}-lean-candidate.zip"
        archive = Archive(dest)
        try:
            for name in sorted(payload | fixed):
                with source.open(name) as stream:
                    archive.add(name, stream)
                if archive.files[name] != original["files"][name]:
                    raise RuntimeError("Copied file identity mismatch: " + name)
            for name, path in {
                "README.md": "packaging/windows/LEAN-README.md",
                "cppapplab.cmd": "packaging/windows/lean-cppapplab.cmd",
                "Start-CppAppLab.cmd": "packaging/windows/lean-start.cmd",
                "THIRD_PARTY_NOTICES.md": "THIRD_PARTY_NOTICES.md",
                "docs/PRODUCTIZATION_R1_EXTERNAL.md": "docs/PRODUCTIZATION_R1_EXTERNAL.md",
                "docs/COURSE_CONTENT_PROVENANCE.md": "docs/COURSE_CONTENT_PROVENANCE.md",
            }.items():
                add_verified_file(archive, name, root / path, root)
            course_provenance_path = root / "provenance/course-content-provenance.json"
            course_provenance = course_provenance_path.read_bytes()
            add_verified_bytes(archive, "provenance/course-content-provenance.json", course_provenance)
            course_provenance_sha256 = hashlib.sha256(course_provenance).hexdigest()
            archive.bytes("EXTERNAL_TOOLCHAIN", b"external-toolchain\n")
            archive.bytes("BUILD-INFO.txt", (
                f"CppAppLab {manifest['version']}\nSource: {commit}\n"
                "Profile: external-toolchain; no Python or UCRT64 distribution\n"
                "Status: CI candidate, not a public release\n"
            ).encode("utf-8"))
            # Record actual PE imports for later linked-runtime review. Static
            # runtime obligations cannot be determined from imports alone.
            objdump = prefix / "bin/objdump.exe"
            env = dict(os.environ, PATH=str(prefix / "bin") + os.pathsep + os.environ["PATH"])
            import tempfile
            imports = {}
            with tempfile.TemporaryDirectory(prefix="cppapplab-lean-pe-") as scratch:
                for name in ("CppAppLab.exe", "bin/cppapplab.exe"):
                    path = Path(scratch) / Path(name).name
                    path.write_bytes(source.read(name))
                    fmt = subprocess.check_output([str(objdump), "-f", str(path)],
                                                  env=env, text=True)
                    data = subprocess.check_output([str(objdump), "-p", str(path)],
                                                   env=env, text=True)
                    dlls = re.findall(r"(?im)^\s*DLL Name:\s*(\S+)", data)
                    if ("pei-x86-64" not in fmt or not dlls or
                            any(re.search(r"msys-2\.0\.dll|cygwin1\.dll", d, re.I) for d in dlls)):
                        raise RuntimeError("Unexpected PE format or imports: " + name)
                    if name == "CppAppLab.exe" and any(
                            re.search(r"libgcc|libstdc\+\+|libwinpthread", d, re.I) for d in dlls):
                        raise RuntimeError("Root launcher requires an external GCC DLL.")
                    imports[name] = {"sha256": archive.files[name]["sha256"], "dlls": dlls}
            # Copy exact notice texts from the same frozen MSYS2 toolchain
            # archive used to build this full candidate. Pin the content hashes:
            # a changed toolchain must trigger a deliberate notice review.
            notice_specs = {
                "third_party_licenses/GCC-Runtime-Library-Exception-3.1.txt": {
                    "sources": ["toolchain/share/licenses/gcc/COPYING.RUNTIME",
                                "toolchain/share/licenses/libgcc/COPYING.RUNTIME",
                                "toolchain/share/licenses/libstdc++/COPYING.RUNTIME"],
                    "sha256": "9d6b43ce4d8de0c878bf16b54d8e7a10d9bd42b75178153e3af6a815bdc90f74",
                    "license": "GPL-3.0-or-later WITH GCC-exception-3.1",
                },
                "third_party_licenses/GPL-3.0.txt": {
                    "sources": ["toolchain/share/licenses/gcc/COPYING3",
                                "toolchain/share/licenses/libgcc/COPYING3",
                                "toolchain/share/licenses/libstdc++/COPYING3"],
                    "sha256": "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
                    "license": "GPL-3.0-or-later (with the separate GCC Runtime Library Exception)",
                },
                "third_party_licenses/MinGW-w64-runtime-notices.txt": {
                    "sources": ["toolchain/share/licenses/crt/COPYING.MinGW-w64-runtime.txt",
                                "toolchain/share/licenses/headers/COPYING.MinGW-w64-runtime.txt"],
                    "sha256": "1db8da07b436c68833c0673ffee3d9fcb2526047f3820b81661865dfedc79a1f",
                    "license": "Multiple notices; see the included text",
                },
                "third_party_licenses/MinGW-w64-COPYING.txt": {
                    "sources": ["toolchain/share/licenses/crt/COPYING.MinGW-w64.txt",
                                "toolchain/share/licenses/headers/COPYING.MinGW-w64.txt"],
                    "sha256": "f38e6194bd3bfa1b654f118e5acefe0aead437bbe669eee43957ccc65a7127f1",
                    "license": "Multiple notices; see the included text",
                },
                "third_party_licenses/MinGW-w64-CRT-COPYING.txt": {
                    "sources": ["toolchain/share/licenses/crt/COPYING",
                                "toolchain/share/licenses/headers/COPYING"],
                    "sha256": "99a69660981156c21336fdb5661f89341b013c94e4bf9e1c7467b4745718397f",
                    "license": "Zope Public License 2.1",
                },
                "third_party_licenses/Winpthreads-COPYING.txt": {
                    "sources": ["toolchain/share/licenses/winpthreads/COPYING"],
                    "sha256": "63263614cdd29f2f93cba85e992f041b31f9fc7b4033692f31269489a8a1b177",
                    "license": "MIT AND BSD-3-Clause notices",
                },
            }
            runtime_notice_records = {}
            for destination, spec in notice_specs.items():
                candidates = [source.read(name) for name in spec["sources"]]
                if not candidates or any(candidate != candidates[0] for candidate in candidates[1:]):
                    raise RuntimeError("Duplicate runtime notice copies differ: " + destination)
                content = candidates[0]
                actual = hashlib.sha256(content).hexdigest()
                if actual != spec["sha256"]:
                    raise RuntimeError("Runtime notice hash changed; review required: " + destination)
                archive.bytes(destination, content)
                runtime_notice_records[destination] = {
                    "sha256": actual, "bytes": len(content),
                    "source_paths": spec["sources"], "license": spec["license"],
                    "status": "COPIED_FROM_FROZEN_FULL_CANDIDATE",
                }
            archive.bytes("third_party_licenses/README.md", (
                (root / "third_party_licenses/README.md").read_bytes()))
            archive.bytes("provenance/linked-runtime-review.json", (
                json.dumps({"status": "TECHNICAL_SCOPE_REVIEWED_NOTICES_INCLUDED",
                            "source_commit": commit, "imports": imports,
                            "runtime_notice_files": runtime_notice_records,
                            "runtime_components": {
                                "gcc": "16.2.0-7",
                                "libgcc": "16.2.0-7",
                                "libstdc++": "16.2.0-7",
                                "crt": "14.0.0.r598.ge3d18511f-1",
                                "headers": "14.0.0.r598.ge3d18511f-1",
                                "winpthreads": "14.0.0.r598.ge3d18511f-1",
                            },
                            "static_runtime_review": "PE_IMPORT_SCOPE_REVIEWED_REQUIRED_NOTICES_INCLUDED",
                            "third_party_source_asset_review": "OWNER_CONFIRMED_W1_W8_SOURCE_REVIEWED; W9_ADDED_IN_NATIVE_R1_OUTSIDE_PRIOR_REVIEW_SCOPE",
                            "review_scope": "Engineering content and PE dependency review; not legal advice or a legal opinion.",
                            "course_content_provenance_sha256": course_provenance_sha256},
                           indent=2) + "\n").encode("utf-8"))
            manifest["course_content_provenance_sha256"] = course_provenance_sha256
            manifest["runtime_notice_files"] = runtime_notice_records
            assert not any(name.startswith(("toolchain/", "runtime/")) for name in archive.files)
            assert {name for name in archive.files if name.lower().endswith((".exe", ".dll"))} == {
                "CppAppLab.exe", "bin/cppapplab.exe"}
            assert set(runtime_notice_records) == {
                "third_party_licenses/GCC-Runtime-Library-Exception-3.1.txt",
                "third_party_licenses/GPL-3.0.txt",
                "third_party_licenses/MinGW-w64-runtime-notices.txt",
                "third_party_licenses/MinGW-w64-COPYING.txt",
                "third_party_licenses/MinGW-w64-CRT-COPYING.txt",
                "third_party_licenses/Winpthreads-COPYING.txt",
            }
            archive.finish(manifest)
        except BaseException:
            archive.zip.close()
            dest.unlink(missing_ok=True)
            raise
    sha = digest(dest)
    (out / "SHA256SUMS").write_text(f"{sha}  {dest.name}\n", encoding="ascii", newline="\n")
    (out / "package-summary.json").write_text(json.dumps(
        {key: value for key, value in manifest.items() if key != "files"} |
        {"archive": dest.name, "archive_sha256": sha, "archive_bytes": dest.stat().st_size,
         "file_count": len(archive.files)}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[PASS] Lean native candidate: {dest.name}; {len(archive.files)} files; SHA-256 {sha}")
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "full", "prefix", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    package(args.root, args.full, args.prefix, args.output)

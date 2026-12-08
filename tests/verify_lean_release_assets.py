"""Verify the exact seven RC assets and all learner package bytes before publication."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import zipfile


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify(root: Path, source: str, tag: str) -> None:
    package_name = f"CppAppLab-Windows-x64-lean-{tag}.zip"
    expected = {package_name, "COURSE_CONTENT_PROVENANCE.md", "LEAN_REVIEW_R1.md",
                "THIRD_PARTY_NOTICES.md", "RELEASE_MANIFEST.json", "SHA256SUMS.txt",
                "VERIFICATION_EVIDENCE.zip"}
    assert {p.name for p in root.iterdir()} == expected
    sums = {}
    for line in (root / "SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        assert name not in sums and name in expected - {"SHA256SUMS.txt"}
        sums[name] = digest
    assert set(sums) == expected - {"SHA256SUMS.txt"}
    for name, digest in sums.items():
        assert sha((root / name).read_bytes()) == digest, name
    record = json.loads((root / "RELEASE_MANIFEST.json").read_bytes())
    assert record["source_commit"] == source and record["release_tag"] == tag
    assert record["release_type"] == "prerelease" and record["stable"] is False
    assert record["package"]["asset"] == package_name
    assert record["package"]["sha256"] == sums[package_name]
    assert record["package"]["bytes"] == (root / package_name).stat().st_size
    assert set(record["assets"]) == expected - {"RELEASE_MANIFEST.json", "SHA256SUMS.txt"}
    for name, item in record["assets"].items():
        assert item["sha256"] == sums[name] and item["bytes"] == (root / name).stat().st_size
    with zipfile.ZipFile(root / package_name) as z:
        assert z.testzip() is None
        m = json.loads(z.read("package-manifest.json"))
        assert m["source_commit"] == m["release_commit"] == source
        assert m["status"] == "PUBLIC_PRERELEASE_NOT_STABLE"
        assert m["release_tag"] == tag and m["stable"] is False
        assert m["profile"] == "external-toolchain"
        assert len(m["formal_task_ids"]) == 25 and len(set(m["formal_task_ids"])) == 25
        assert record["validation"]["windows_native_courses"] == "25/25; 617/617"
        assert len(m["files"]) == record["package"]["payload_files"]
        assert len(z.namelist()) == len({n.casefold() for n in z.namelist()})
        assert set(z.namelist()) == set(m["files"]) | {"package-manifest.json"}
        for name, item in m["files"].items():
            data = z.read(name)
            assert len(data) == item["bytes"] and sha(data) == item["sha256"], name
        assert {n for n in m["files"] if n.lower().endswith((".exe", ".dll"))} == {
            "CppAppLab.exe", "bin/cppapplab.exe"}
        assert not any(n.startswith(("runtime/", "toolchain/")) for n in m["files"])
        for name in ("CppAppLab.exe", "bin/cppapplab.exe"):
            assert z.read(name).startswith(b"MZ")
        runtime = json.loads(z.read("provenance/linked-runtime-review.json"))
        assert runtime["source_commit"] == source
        assert len(runtime["runtime_notice_files"]) == 6
        for name, item in runtime["runtime_notice_files"].items():
            data = z.read(name)
            assert len(data) == item["bytes"] and sha(data) == item["sha256"]
    with zipfile.ZipFile(root / "VERIFICATION_EVIDENCE.zip") as z:
        assert z.testzip() is None
    print(f"[PASS] Seven release assets, {len(m['files'])} payload hashes, six notices and ZIP CRCs; exact commit {source}.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), sys.argv[2], sys.argv[3])

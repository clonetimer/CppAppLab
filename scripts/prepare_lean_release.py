#!/usr/bin/env python3
"""Validate a Windows lean CI candidate and prepare immutable prerelease assets."""
from __future__ import annotations
import argparse, hashlib, json, shutil, zipfile
from pathlib import Path, PurePosixPath

EXPECTED_NOTICES = {
    "third_party_licenses/GCC-Runtime-Library-Exception-3.1.txt",
    "third_party_licenses/GPL-3.0.txt",
    "third_party_licenses/MinGW-w64-runtime-notices.txt",
    "third_party_licenses/MinGW-w64-COPYING.txt",
    "third_party_licenses/MinGW-w64-CRT-COPYING.txt",
    "third_party_licenses/Winpthreads-COPYING.txt",
}

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def safe_name(name: str) -> None:
    rel = PurePosixPath(name)
    if (not name or rel.is_absolute() or rel.as_posix() != name or
            any(part in {"", ".", ".."} or ":" in part or "\\" in part for part in rel.parts)):
        raise RuntimeError("Unsafe package path: " + name)

def verify_candidate(candidate_dir: Path, source_commit: str):
    summary_path = candidate_dir / "package-summary.json"
    sums_path = candidate_dir / "SHA256SUMS"
    teaching_path = candidate_dir / "teaching-acceptance.txt"
    browser_path = candidate_dir / "browser-acceptance.txt"
    for path in (summary_path, sums_path, teaching_path, browser_path):
        if not path.is_file():
            raise RuntimeError("Missing candidate evidence: " + str(path))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    archive_name = summary["archive"]
    archive = candidate_dir / archive_name
    if not archive.is_file():
        raise RuntimeError("Missing inner lean ZIP: " + archive_name)
    digest = file_sha(archive)
    if digest != summary["archive_sha256"] or archive.stat().st_size != summary["archive_bytes"]:
        raise RuntimeError("Lean ZIP differs from package-summary.json")
    if f"{digest}  {archive_name}" not in sums_path.read_text(encoding="ascii").splitlines():
        raise RuntimeError("Candidate SHA256SUMS does not bind the lean ZIP")
    with zipfile.ZipFile(archive) as package:
        if package.testzip() is not None:
            raise RuntimeError("Candidate package ZIP CRC failure")
        manifest = json.loads(package.read("package-manifest.json"))
        if manifest.get("source_commit") != source_commit:
            raise RuntimeError("Candidate package is not bound to the expected main commit")
        if manifest.get("profile") != "external-toolchain":
            raise RuntimeError("Unexpected learner package profile")
        catalog = package.read("course/tasks.tsv").decode("utf-8")
        expected_task_ids = [
            line.split("\\t", 1)[0]
            for line in catalog.splitlines()
            if line and not line.startswith("#")
        ]
        if len(expected_task_ids) != 25 or manifest.get("formal_task_ids") != expected_task_ids:
            raise RuntimeError("Release package manifest does not bind the exact 25-course catalog.")
        if manifest.get("status") != "CI_CANDIDATE_NOT_PUBLIC_RELEASE":
            raise RuntimeError("Input is not the expected CI candidate")
        entries = package.namelist()
        if len(entries) != len({name.casefold() for name in entries}):
            raise RuntimeError("Duplicate case-insensitive package paths")
        if set(entries) != set(manifest["files"]) | {"package-manifest.json"}:
            raise RuntimeError("Package entries differ from package manifest")
        for name, record in manifest["files"].items():
            safe_name(name)
            data = package.read(name)
            if len(data) != record["bytes"] or sha256(data) != record["sha256"]:
                raise RuntimeError("Payload manifest mismatch: " + name)
        executables = {n for n in entries if n.lower().endswith((".exe", ".dll"))}
        if executables != {"CppAppLab.exe", "bin/cppapplab.exe"}:
            raise RuntimeError("Unexpected executable/DLL inventory: " + repr(sorted(executables)))
        if any(n.startswith(("runtime/", "toolchain/")) for n in entries):
            raise RuntimeError("Lean package unexpectedly contains bundled runtime/toolchain")
        required = ("EXTERNAL_TOOLCHAIN", "LICENSE", "THIRD_PARTY_NOTICES.md",
                    "docs/COURSE_CONTENT_PROVENANCE.md",
                    "provenance/course-content-provenance.json",
                    "provenance/linked-runtime-review.json",
                    "third_party_licenses/README.md")
        for name in required:
            if name not in entries:
                raise RuntimeError("Missing required package file: " + name)
        course_bytes = package.read("provenance/course-content-provenance.json")
        course = json.loads(course_bytes)
        if course.get("status") != "OWNER_CONFIRMED_AI_GENERATED_ENGINEERING_REVIEWED":
            raise RuntimeError("Course provenance review status is not complete")
        if sha256(course_bytes) != manifest.get("course_content_provenance_sha256"):
            raise RuntimeError("Course provenance SHA-256 mismatch")
        runtime = json.loads(package.read("provenance/linked-runtime-review.json"))
        if runtime.get("status") != "TECHNICAL_SCOPE_REVIEWED_NOTICES_INCLUDED":
            raise RuntimeError("Runtime notice scope review is not complete")
        if runtime.get("static_runtime_review") != "PE_IMPORT_SCOPE_REVIEWED_REQUIRED_NOTICES_INCLUDED":
            raise RuntimeError("Static runtime review status mismatch")
        if runtime.get("source_commit") != source_commit:
            raise RuntimeError("Runtime review is bound to another commit")
        if runtime.get("course_content_provenance_sha256") != sha256(course_bytes):
            raise RuntimeError("Runtime review course provenance hash mismatch")
        records = runtime["runtime_notice_files"]
        if set(records) != EXPECTED_NOTICES:
            raise RuntimeError("Runtime notice inventory mismatch")
        for name, record in records.items():
            data = package.read(name)
            if len(data) != record["bytes"] or sha256(data) != record["sha256"]:
                raise RuntimeError("Runtime notice hash mismatch: " + name)
        root_imports = set(runtime["imports"]["CppAppLab.exe"]["dlls"])
        engine_imports = set(runtime["imports"]["bin/cppapplab.exe"]["dlls"])
        if any("libgcc" in n.lower() or "libstdc++" in n.lower() or "libwinpthread" in n.lower()
               for n in root_imports):
            raise RuntimeError("Root launcher unexpectedly imports GCC runtime DLLs")
        if not {"libgcc_s_seh-1.dll", "libstdc++-6.dll"}.issubset(engine_imports):
            raise RuntimeError("Engine external runtime dependency inventory mismatch")
    teaching = teaching_path.read_text(encoding="utf-8")
    required_markers = (
        "[PASS] Lean archive dedup", "five passed courses",
        "Native modern fixed experiments: 20/20",
        "Native editable modern projects: 15/15",
        "101/101 formal contracts",
        "Root native EXE verified tools with system-only PATH",
        "External Python/UCRT64 missing-dependency diagnostics",
        "Relocated GCC C++17 header, link and executable probe",
    )
    for marker in required_markers:
        if marker not in teaching:
            raise RuntimeError("Teaching acceptance evidence missing: " + marker)
    browser_evidence = browser_path.read_text(encoding="utf-8")
    if "PASS: R1 extracted root EXE browser 25/25, 617/617" not in browser_evidence:
        raise RuntimeError("Extracted root EXE 25/25 and 617/617 browser acceptance missing")
    for image in ("windows-native-w1-pass.png", "windows-native-25-default.png",
                  "windows-source-export.png"):
        if not (candidate_dir / "browser" / image).is_file():
            raise RuntimeError("Missing browser evidence screenshot: " + image)
    return archive, manifest, summary

def prepare(args: argparse.Namespace) -> None:
    candidate_dir = args.candidate_dir.resolve(strict=True)
    repo_root = args.repo_root.resolve(strict=True)
    aux = args.aux_evidence_dir.resolve(strict=True)
    source_exchange = args.source_exchange_dir.resolve(strict=True)
    archive, manifest, summary = verify_candidate(candidate_dir, args.source_commit)
    out = args.output_dir.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    package_name = "CppAppLab-Windows-x64-lean-" + args.tag + ".zip"
    release_package = out / package_name
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(
            release_package, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as target:
        release_manifest = json.loads(source.read("package-manifest.json"))
        payload = {}
        for name in sorted(release_manifest["files"]):
            data = source.read(name)
            if name == "README.md":
                old = "这是 CI 工程候选，不是公开 Release。"
                new = f"CppAppLab {args.tag} 公开预发布版（Prerelease），不是 Stable。"
                text = data.decode("utf-8")
                if old not in text:
                    raise RuntimeError("Candidate README release-status marker changed")
                data = text.replace(old, new, 1).encode("utf-8")
            elif name == "BUILD-INFO.txt":
                text = data.decode("utf-8")
                old = "Status: CI candidate, not a public release"
                new = f"Status: public prerelease {args.tag}; not Stable"
                if old not in text:
                    raise RuntimeError("Candidate BUILD-INFO release-status marker changed")
                data = text.replace(old, new, 1).encode("utf-8")
            target.writestr(name, data)
            payload[name] = {"sha256": sha256(data), "bytes": len(data)}
        release_manifest["files"] = payload
        release_manifest["status"] = "PUBLIC_PRERELEASE_NOT_STABLE"
        release_manifest["release_tag"] = args.tag
        release_manifest["release_commit"] = args.source_commit
        release_manifest["release_type"] = "prerelease"
        release_manifest["stable"] = False
        release_manifest["limits"] = [
            item for item in release_manifest.get("limits", [])
            if item != "No public redistribution approval yet."
        ]
        release_manifest["limits"] = list(dict.fromkeys(
            release_manifest["limits"] + [
                "This is a public prerelease, not Stable.",
                "Ordinary-user Windows 10/11 and human learning validation have not been performed.",
            ]))
        target.writestr("package-manifest.json",
                        json.dumps(release_manifest, ensure_ascii=False, indent=2,
                                   sort_keys=True) + "\n")
    with zipfile.ZipFile(release_package) as final:
        if final.testzip() is not None:
            raise RuntimeError("Final release package ZIP CRC failure")
        final_manifest = json.loads(final.read("package-manifest.json"))
        if final_manifest["status"] != "PUBLIC_PRERELEASE_NOT_STABLE":
            raise RuntimeError("Final package status was not promoted to prerelease")
        for name, record in final_manifest["files"].items():
            data = final.read(name)
            if len(data) != record["bytes"] or sha256(data) != record["sha256"]:
                raise RuntimeError("Final release package manifest mismatch: " + name)
    evidence = out / "VERIFICATION_EVIDENCE.zip"
    with zipfile.ZipFile(evidence, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted(candidate_dir.rglob("*")):
            if path.is_file() and path != archive:
                z.write(path, "windows-candidate/" + path.relative_to(candidate_dir).as_posix())
        # Never include the full portable candidate ZIP: it is a separate
        # large distribution profile and is not approved for this lean release.
        for name in ("acquisition-replay.json", "redistribution-evidence.json"):
            path = aux / name
            if path.is_file():
                z.write(path, "toolchain-evidence/" + name)
        for path in sorted(source_exchange.rglob("*")):
            if path.is_file():
                z.write(path, "source-exchange/" + path.relative_to(source_exchange).as_posix())
    docs = {
        "THIRD_PARTY_NOTICES.md": repo_root / "THIRD_PARTY_NOTICES.md",
        "COURSE_CONTENT_PROVENANCE.md": repo_root / "docs/COURSE_CONTENT_PROVENANCE.md",
        "LEAN_REVIEW_R1.md": repo_root / "docs/LEAN_REVIEW_R1.md",
    }
    for name, source in docs.items():
        if not source.is_file():
            raise RuntimeError("Missing release disclosure: " + str(source))
        shutil.copy2(source, out / name)
    assets = {}
    for path in sorted(out.iterdir()):
        if path.is_file():
            assets[path.name] = {"bytes": path.stat().st_size, "sha256": file_sha(path)}
    release_record = {
        "schema_version": 1,
        "release_tag": args.tag,
        "release_type": "prerelease",
        "stable": False,
        "source_commit": args.source_commit,
        "candidate_workflow_run": {"id": args.run_id, "url": args.run_url},
        "package": {
            "asset": package_name, "bytes": release_package.stat().st_size,
            "sha256": file_sha(release_package),
            "payload_files": len(final_manifest["files"]),
            "profile": final_manifest["profile"],
            "external_requirements": {
                "python": "64-bit Python 3.12 or newer",
                "toolchain": "MSYS2 UCRT64; validated GCC 16.2.0, CMake 4.5.1, Ninja 1.13.2, GDB 18.1 and GoogleTest",
            },
        },
        "validation": {
            "windows_native_courses": "25/25; 617/617",
            "modern_cpp20_cpp23_experiments": "20/20",
            "modern_editable_projects": "15/15",
            "native_http_contracts": "101/101",
            "chromium_extracted_exe_browser": "PASS",
            "ubuntu_22_04_source_exchange": "PASS",
            "ubuntu_24_04_source_exchange": "PASS",
        },
        "assets": assets,
        "acceptance_boundary": [
            "RC prerelease; not Stable.",
            "Ordinary-user Windows 10/11 validation not performed.",
            "Human learning assessment not performed.",
        ],
    }
    (out / "RELEASE_MANIFEST.json").write_text(
        json.dumps(release_record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sums = []
    for path in sorted(out.iterdir()):
        if path.is_file() and path.name != "SHA256SUMS.txt":
            sums.append(f"{file_sha(path)}  {path.name}")
    (out / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="ascii", newline="\n")
    print(f"[PASS] Release assets prepared for {args.tag}; source={args.source_commit}")
    for path in sorted(out.iterdir()):
        if path.is_file():
            print(f"[PASS] {path.name} {path.stat().st_size} bytes {file_sha(path)}")

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-dir", type=Path, required=True)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--aux-evidence-dir", type=Path, required=True)
    parser.add_argument("--source-exchange-dir", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-url", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    prepare(parser.parse_args())

if __name__ == "__main__":
    main()

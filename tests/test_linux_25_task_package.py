#!/usr/bin/env python3
"""Verify all 25 formal tasks using only a relocated Ubuntu learner package."""
from __future__ import annotations
import argparse, csv, hashlib, json, os, re, shutil, subprocess, tempfile, time
from pathlib import Path

REFERENCE_OVERRIDES = {
    "w8.http-connection-policy": "labs/w8/router/reference",
    "w8.http-keep-alive": "labs/w8/http-server/reference",
    "w8.http-connection-guards": "labs/w8/http-server/reference",
    "w8.http-graceful-shutdown": "labs/w8/http-server/reference",
    "w8.http-observability": "labs/w8/http-server/reference",
}

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def read_catalog(root: Path) -> list[list[str]]:
    rows = []
    with (root / "course/tasks.tsv").open(newline="", encoding="utf-8") as stream:
        for raw in stream:
            if not raw.strip() or raw.lstrip().startswith("#"):
                continue
            row = next(csv.reader([raw], delimiter="\t"))
            if len(row) != 13:
                raise AssertionError(f"Expected 13 catalog columns, got {len(row)}: {row}")
            rows.append(row)
    ids = [row[0] for row in rows]
    if len(ids) != 25 or len(set(ids)) != 25:
        raise AssertionError(f"Expected 25 unique formal tasks, found {len(ids)}")
    contracts = sum(1 if row[8] == "exact_stdout" else int(row[11]) for row in rows)
    if contracts != 617:
        raise AssertionError(f"Expected 617 frozen contracts, found {contracts}")
    return rows

def reference_path(root: Path, row: list[str], relative: str) -> Path:
    task_id, learner, fixture = row[0], row[6], row[10]
    default_root = str(Path(learner).parent / "reference")
    ref_root = root / REFERENCE_OVERRIDES.get(task_id, default_root)
    if task_id == "w1.hello-world":
        return ref_root / "main.cpp"
    if task_id == "w4.quality-gate" and relative.startswith("tests/"):
        return ref_root / "src" / Path(relative).name
    if task_id == "w5.system-lab":
        if relative.startswith("include/"):
            return root / fixture / relative
        if relative.startswith("tests/"):
            return ref_root / "src" / Path(relative).name
    return ref_root / relative

def run(command: list[str], cwd: Path, env: dict[str, str], log_path: Path,
        timeout: int = 300) -> subprocess.CompletedProcess[str]:
    started = time.monotonic()
    try:
        result = subprocess.run(command, cwd=cwd, env=env, text=True,
                                encoding="utf-8", errors="replace",
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=timeout, check=False)
        output, code = result.stdout, result.returncode
    except subprocess.TimeoutExpired as error:
        output = error.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        output += f"\nTIMEOUT after {timeout}s: {command!r}\n"
        code = 124
        result = subprocess.CompletedProcess(command, code, output, None)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(f"$ {' '.join(command)}\nexit_code={code}\nelapsed_seconds={time.monotonic()-started:.3f}\n\n{output}", encoding="utf-8")
    return result

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    archive = args.archive.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    (output / "task-logs").mkdir(exist_ok=True)
    archive_hash = sha256(archive)

    with tempfile.TemporaryDirectory(prefix="cppapplab-linux-25-package-") as temporary:
        base = Path(temporary)
        extract = base / "extract"
        extract.mkdir()
        subprocess.run(["tar", "-xzf", str(archive), "-C", str(extract)], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        candidates = list(extract.glob("CppAppLab-learner-ubuntu*-x86_64-*"))
        if len(candidates) != 1 or not candidates[0].is_dir():
            raise AssertionError(f"Expected one learner package directory, got {candidates}")
        package = base / "relocated learner package"
        shutil.copytree(candidates[0], package)
        launcher = package / "cppapplab"
        if not launcher.is_file() or not os.access(launcher, os.X_OK):
            raise AssertionError("Relocated package launcher is missing or not executable")
        build_info = (package / "BUILD-INFO.txt").read_text(encoding="utf-8")
        if "Package type: relocatable learner package" not in build_info or "Source commit:" not in build_info:
            raise AssertionError("Package build identity is incomplete")
        env = os.environ.copy()
        for key in ("CPPAPPLAB_DATA_DIR", "CPPAPPLAB_BINARY", "CPPAPPLAB_LAUNCH_COMMAND"):
            env.pop(key, None)
        env["HOME"] = str(base / "home")
        env["CPPAPPLAB_STATE_DIR"] = str(base / "state")
        Path(env["HOME"]).mkdir()
        version = run([str(launcher), "--version"], package, env, output / "version.log")
        if version.returncode or not version.stdout.strip():
            raise AssertionError("Relocated prebuilt CLI did not start")
        listed = run([str(launcher), "list"], package, env, output / "catalog.log")
        if listed.returncode:
            raise AssertionError("Packaged task catalog could not be read")
        rows = read_catalog(package)
        for row in rows:
            if row[0] not in listed.stdout:
                raise AssertionError(f"Packaged CLI list omitted {row[0]}")
        guide = run([str(launcher), "guide"], package, env, output / "guide.log")
        if guide.returncode:
            raise AssertionError("Packaged Chinese course guide did not open")

        results = []
        passed_contracts = 0
        for index, row in enumerate(rows, 1):
            task_id, title, week, _, _, _, _, source_list, kind, _, _, expected_text, _ = row
            expected = 1 if kind == "exact_stdout" else int(expected_text)
            task_log = output / "task-logs" / task_id
            workspace = Path(env["HOME"]) / "cppapplab-work" / task_id
            result = {"task_id": task_id, "week": int(week), "title": title,
                      "expected_contracts": expected, "starter": "NOT_RUN", "reference": "NOT_RUN"}
            opened = run([str(launcher), "learn", task_id], package, env, task_log / "learn.log", 60)
            if opened.returncode or not (workspace / ".cppapplab-workspace").is_file():
                raise AssertionError(f"{task_id}: failed to create real learner workspace")
            starter = run([str(launcher), "check", str(workspace)], package, env,
                          task_log / "starter-check.log", 300)
            starter_match = re.search(r"Result:\\s*(PASS|FAIL)", starter.stdout)
            starter_count = re.search(r"Acceptance:\\s*(\\d+)\\s*/\\s*(\\d+)", starter.stdout)
            if starter.returncode not in (0, 1) or starter_match is None or starter_count is None:
                raise AssertionError(f"{task_id}: starter check did not return a formal PASS/FAIL result; inspect {task_log}/starter-check.log")
            starter_total = int(starter_count.group(2))
            if starter_total != expected:
                raise AssertionError(f"{task_id}: starter reported {starter_total} checks, expected {expected}; inspect {task_log}/starter-check.log")
            result["starter"] = starter_match.group(1)
            result["starter_passed_contracts"] = int(starter_count.group(1))
            copied = []
            for relative in source_list.split(";"):
                source = reference_path(package, row, relative)
                if not source.is_file() or source.is_symlink():
                    raise AssertionError(f"{task_id}: missing regular reference source {source}")
                destination = workspace / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
                copied.append(relative)
            result["reference_files"] = copied
            accepted = run([str(launcher), "check", str(workspace)], package, env,
                           task_log / "reference-check.log", 600)
            match = re.search(r"Acceptance:\s*(\d+)\s*/\s*(\d+)", accepted.stdout)
            actual, total = (int(match.group(1)), int(match.group(2))) if match else (-1, -1)
            passed = accepted.returncode == 0 and actual == expected and total == expected and "Result: PASS" in accepted.stdout
            result["reference"] = "PASS" if passed else "FAIL"
            result["passed_contracts"] = actual
            result["reported_contracts"] = total
            results.append(result)
            if not passed:
                report = {
                    "status": "FAIL", "source_commit": next((x.split(":",1)[1].strip() for x in build_info.splitlines() if x.startswith("Source commit:")), ""),
                    "package": archive.name, "package_sha256": archive_hash,
                    "formal_tasks": 25, "formal_contracts": 617,
                    "passed_tasks": sum(x["reference"] == "PASS" for x in results),
                    "passed_contracts": sum(int(x.get("passed_contracts",0)) for x in results),
                    "tasks": results,
                }
                (output / "linux-25-task-acceptance.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
                raise AssertionError(f"{task_id}: reference expected {expected}/{expected}, got {actual}/{total}; inspect {task_log}/reference-check.log")
            passed_contracts += actual
            report = {
                "status": "IN_PROGRESS", "source_commit": next((x.split(":",1)[1].strip() for x in build_info.splitlines() if x.startswith("Source commit:")), ""),
                "package": archive.name, "package_sha256": archive_hash,
                "formal_tasks": 25, "formal_contracts": 617,
                "passed_tasks": len(results), "passed_contracts": passed_contracts,
                "tasks": results,
            }
            (output / "linux-25-task-acceptance.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
            print(f"[PASS] {index:02d}/25 {task_id}: starter {result['starter']}, reference {actual}/{expected}", flush=True)

        progress = run([str(launcher), "progress"], package, env, output / "progress.log")
        if progress.returncode:
            raise AssertionError("Final packaged progress command failed")
        for row in rows:
            if row[0] not in progress.stdout:
                raise AssertionError(f"Final progress omitted {row[0]}")
        if passed_contracts != 617:
            raise AssertionError(f"Expected 617 passing contracts, got {passed_contracts}")
        report = {
            "status": "PASS", "platform": "Ubuntu native x86_64",
            "source_commit": next((x.split(":",1)[1].strip() for x in build_info.splitlines() if x.startswith("Source commit:")), ""),
            "package": archive.name, "package_sha256": archive_hash,
            "formal_tasks": 25, "passed_tasks": 25,
            "formal_contracts": 617, "passed_contracts": passed_contracts,
            "starter_passes": sum(x["starter"] == "PASS" for x in results),
            "starter_failures": sum(x["starter"] == "FAIL" for x in results),
            "reference_passes": 25, "tasks": results,
        }
        (output / "linux-25-task-acceptance.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
        print(f"[PASS] Linux learner package: 25/25 reference PASS; {sum(x['starter'] == 'PASS' for x in results)} starter PASS, {sum(x['starter'] == 'FAIL' for x in results)} starter FAIL; 617/617 formal contracts.", flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

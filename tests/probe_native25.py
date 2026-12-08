"""Probe every frozen formal task with its real platform-owned fixture.

This is reference-fixture evidence, NOT learner progress or extracted EXE
acceptance. Unsupported tasks are reported with their actual failure stage.
Never enable a task in the product solely because this probe passes.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_OVERRIDES = {
    "w8.http-connection-policy": "labs/w8/router/reference",
    "w8.http-keep-alive": "labs/w8/http-server/reference",
    "w8.http-connection-guards": "labs/w8/http-server/reference",
    "w8.http-graceful-shutdown": "labs/w8/http-server/reference",
    "w8.http-observability": "labs/w8/http-server/reference",
}
REQUIRED_NATIVE = {
    "w1.hello-world", "w1.calculator", "w2.todo-cli", "w3.task-manager",
    "w4.quality-gate", "w5.system-lab",
}


def catalog():
    with (ROOT / "course/tasks.tsv").open(encoding="utf-8") as f:
        rows = list(csv.reader((line for line in f if not line.startswith("#")),
                               delimiter="\t"))
    assert len(rows) == 25 and len({r[0] for r in rows}) == 25
    assert sum(1 if r[8] == "exact_stdout" else int(r[11]) for r in rows) == 617
    return rows


def stage_reference(row, destination):
    task, learner, fixture = row[0], ROOT / row[6], ROOT / row[10]
    reference = ROOT / REFERENCE_OVERRIDES.get(task, str(learner.relative_to(ROOT).parent / "reference"))
    for name in row[7].split(";"):
        source = reference / name
        if task == "w1.hello-world":
            source = reference / "main.cpp"
        elif task in {"w4.quality-gate", "w5.system-lab"} and name.startswith("tests/"):
            source = reference / "src" / Path(name).name
        elif task == "w5.system-lab" and name.startswith("include/"):
            source = fixture / name
        if not source.is_file():
            raise RuntimeError(f"Missing reference input: {source}")
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def probe(row, out, prefix):
    task = row[0]
    expected = 1 if row[8] == "exact_stdout" else int(row[11])
    work = out / task
    work.mkdir(parents=True, exist_ok=True)
    result = {"task_id": task, "expected": expected, "passed": 0,
              "status": "FAIL", "stage": "stage_reference"}
    source = work / "reference-input"
    build = work / "build"
    env = os.environ.copy()
    native = os.name == "nt"
    if native:
        if prefix is None:
            raise ValueError("--ucrt64 is required on Windows")
        bin_dir = prefix / "bin"
        system = Path(os.environ["SystemRoot"])
        env["PATH"] = os.pathsep.join(map(str, (bin_dir, system / "System32", system)))
        def tool(name):
            return str(bin_dir / (name + ".exe"))
    else:
        def tool(name):
            return name

    def run(stage, command, timeout=180):
        result["stage"] = stage
        with (work / (stage + ".log")).open("w", encoding="utf-8") as log:
            log.write(repr(command) + "\n")
            try:
                p = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace",
                                   timeout=timeout, check=False)
            except subprocess.TimeoutExpired as exc:
                log.write(str(exc))
                raise RuntimeError(stage + " timed out") from exc
            log.write(p.stdout + "\n" + p.stderr)
        if p.returncode:
            raise RuntimeError(f"{stage} returned {p.returncode}")
        return p.stdout

    try:
        stage_reference(row, source)
        if row[8] == "exact_stdout":
            build.mkdir()
            executable = build / ("hello.exe" if native else "hello")
            run("build", [tool("g++"), "-std=c++17", "-Wall", "-Wextra", "-Werror",
                          str(source / "src/main.cpp"), "-o", str(executable)])
            actual = run("execute", [str(executable)], 10)
            assert actual == row[9].replace("\\n", "\n")
            result["passed"] = 1
        else:
            args = [tool("cmake"), "-S", str(ROOT / row[10]), "-B", str(build),
                    "-DCMAKE_BUILD_TYPE=Debug", "-DBUILD_TESTING=ON",
                    "-DCPPAPPLAB_LEARNER_SOURCE_DIR=" + str(source)]
            if native:
                args += ["-G", "Ninja", "-DCMAKE_CXX_COMPILER=" + tool("g++"),
                         "-DCMAKE_MAKE_PROGRAM=" + tool("ninja"),
                         "-DCMAKE_PREFIX_PATH=" + str(prefix)]
            run("configure", args)
            run("build", [tool("cmake"), "--build", str(build), "--parallel", "2"], 300)
            listing = json.loads(run("discover", [tool("ctest"), "--test-dir", str(build),
                                                 "--show-only=json-v1"]))
            result["discovered"] = len(listing["tests"])
            if result["discovered"] != expected:
                raise RuntimeError(f"Contract count mismatch: {result['discovered']} != {expected}")
            if native:
                # Native PE only; no Cygwin/MSYS POSIX runtime in test executables.
                exes = sorted(build.glob("*.exe"))
                if not exes:
                    raise RuntimeError("No native test executables")
                for exe in exes:
                    fmt = run("pe-" + exe.stem, [tool("objdump"), "-f", str(exe)])
                    imports = run("imports-" + exe.stem, [tool("objdump"), "-p", str(exe)])
                    if "pei-x86-64" not in fmt or any(x in imports.lower() for x in
                                                       ("msys-2.0.dll", "cygwin1.dll")):
                        raise RuntimeError("Not a native Windows PE: " + exe.name)
            junit = work / "ctest.xml"
            try:
                run("execute", [tool("ctest"), "--test-dir", str(build),
                                "--output-on-failure", "--no-tests=error",
                                "--output-junit", str(junit)], 180)
            finally:
                if junit.is_file():
                    cases = ET.parse(junit).findall(".//testcase")
                    result["passed"] = sum(not any(case.find(tag) is not None for tag in
                                                    ("failure", "error", "skipped"))
                                           for case in cases)
            if result["passed"] != expected:
                raise RuntimeError("Not all fixed contracts passed")
        result.update(status="PASS", stage="complete")
    except (OSError, RuntimeError, ValueError, AssertionError) as exc:
        result["error"] = str(exc)
    print(f"{result['status']} {task}: {result['passed']}/{expected} ({result['stage']})",
          flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ucrt64", type=Path)
    parser.add_argument("--only", nargs="+")
    args = parser.parse_args()
    rows = catalog()
    if args.only:
        rows = [row for row in rows if row[0] in args.only]
        assert len(rows) == len(set(args.only))
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    prefix = args.ucrt64.resolve(strict=True) if args.ucrt64 else None
    results = [probe(row, out, prefix) for row in rows]
    report = {"schema_version": 1, "source_commit": subprocess.check_output(
                  ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
              "platform": sys.platform, "scope": "reference_fixture_only",
              "formal_catalog_tasks": 25, "formal_catalog_contracts": 617,
              "probed": len(results), "passed_tasks": sum(r["status"] == "PASS" for r in results),
              "passed_contracts": sum(r["passed"] for r in results), "tasks": results}
    (out / "native25-probe.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    # Existing native courses and the new W5 candidate are mandatory.
    required = REQUIRED_NATIVE if os.name == "nt" else {r[0] for r in rows}
    if any(r["task_id"] in required and r["status"] != "PASS" for r in results):
        raise SystemExit("Required fixture gate failed; inspect native25-probe.json")


if __name__ == "__main__":
    main()

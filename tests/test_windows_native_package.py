"""Extract a real Windows candidate, verify every byte, exercise shipped tools.

This acceptance deliberately strips all non-system PATH entries before invoking
the candidate. It uses no repo server, repo binary, host GCC or host Python
for learner operations. It is not a clean physical-machine/network-isolation test.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from package_windows_lean import add_verified_bytes, add_verified_file
from package_windows_native import Archive


def verify_extract(archive: Path, destination: Path, *, external: bool = False) -> dict:
    with zipfile.ZipFile(archive) as z:
        manifest = json.loads(z.read("package-manifest.json"))
        assert manifest["status"] == ("R1_NATIVE_ONLINE" if manifest.get("profile") == "native-online" else "CI_CANDIDATE_NOT_PUBLIC_RELEASE")
        assert "CppAppLab.exe" in manifest["files"]
        assert "docs/CP7_WINDOWS_HANDOVER.md" in manifest["files"]
        assert "docs/CP7_WINDOWS_REDISTRIBUTION.md" in manifest["files"]
        if external:
            assert "docs/COURSE_CONTENT_PROVENANCE.md" in manifest["files"]
            assert "provenance/course-content-provenance.json" in manifest["files"]
            assert "THIRD_PARTY_NOTICES.md" in manifest["files"]
        assert "Native independent classic knowledge experiments are read-only." in manifest["limits"]
        entries = [info.filename for info in z.infolist()]
        assert len({entry.casefold() for entry in entries}) == len(entries)
        assert set(entries) == set(manifest["files"]) | {"package-manifest.json"}
        for name in entries:
            rel = PurePosixPath(name)
            assert not rel.is_absolute() and rel.as_posix() == name
            assert all(part not in {"", ".", ".."} and ":" not in part
                       and "\\" not in part for part in rel.parts)
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(name) as source, path.open("xb") as target:
                h = hashlib.sha256()
                count = 0
                while chunk := source.read(1024 * 1024):
                    h.update(chunk)
                    count += len(chunk)
                    target.write(chunk)
            if name != "package-manifest.json":
                assert manifest["files"][name] == {"sha256": h.hexdigest(), "bytes": count}, name
    if external:
        runtime_review = json.loads((destination / "provenance/linked-runtime-review.json").read_text(encoding="utf-8"))
        assert runtime_review["status"] == "TECHNICAL_SCOPE_REVIEWED_NOTICES_INCLUDED"
        assert runtime_review["static_runtime_review"] == "PE_IMPORT_SCOPE_REVIEWED_REQUIRED_NOTICES_INCLUDED"
        assert "not legal advice" in runtime_review["review_scope"].lower()
        for name, record in runtime_review["runtime_notice_files"].items():
            assert name in manifest["files"]
            data = (destination / name).read_bytes()
            assert len(data) == record["bytes"]
            assert hashlib.sha256(data).hexdigest() == record["sha256"]
        provenance = json.loads((destination / "provenance/course-content-provenance.json").read_text(encoding="utf-8"))
        assert provenance["owner_statement"]["status"] == "OWNER_CONFIRMED_AI_GENERATED"
        assert provenance["source_file"]["sha256"] == "bc342d7bf5736006f21285b3f46b7305e157e81560cf86d58038dec4adb0986f"
        print(f"[PASS] Extracted and verified {len(manifest['files'])} lean package files plus runtime notices and course provenance.")
    else:
        assert "EXTERNAL_TOOLCHAIN" not in manifest["files"]
        print(f"[PASS] Extracted and verified {len(manifest['files'])} full portable package files.")
    return manifest


def native_ipv4_listener_pids(port: int) -> set[int]:
    """Read actual Windows TCP LISTEN rows; never infer absence from a timeout."""
    import ctypes
    from ctypes import wintypes

    class Row(ctypes.Structure):
        _fields_ = [(name, wintypes.DWORD) for name in (
            "state", "local_addr", "local_port", "remote_addr", "remote_port", "pid")]

    class Table(ctypes.Structure):
        _fields_ = [("count", wintypes.DWORD), ("rows", Row * 1)]

    dll = ctypes.WinDLL("iphlpapi", use_last_error=True)
    api = dll.GetExtendedTcpTable
    api.argtypes = [wintypes.LPVOID, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                    wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
    api.restype = wintypes.DWORD
    size = wintypes.DWORD(0)
    # TCP_TABLE_OWNER_PID_LISTENER = 3, AF_INET = 2.
    result = api(None, ctypes.byref(size), False, socket.AF_INET, 3, 0)
    if result != 122:  # ERROR_INSUFFICIENT_BUFFER
        raise OSError(result, "GetExtendedTcpTable sizing failed")
    for _ in range(8):
        buffer = ctypes.create_string_buffer(size.value)
        result = api(buffer, ctypes.byref(size), False, socket.AF_INET, 3, 0)
        if result == 122:
            continue
        if result != 0:
            raise OSError(result, "GetExtendedTcpTable failed")
        count = wintypes.DWORD.from_buffer_copy(buffer).value
        offset = Table.rows.offset
        assert offset + count * ctypes.sizeof(Row) <= len(buffer), (count, len(buffer))
        rows = (Row * count).from_buffer_copy(buffer, offset)
        return {int(row.pid) for row in rows
                if row.state == 2 and socket.ntohs(row.local_port & 0xffff) == port}
    raise AssertionError("Windows TCP listener table kept growing")


@contextmanager
def track_native_listener(port: int, expected_app: Path):
    """Capture the actual listening process handle before stopping the service."""
    import ctypes
    from ctypes import wintypes

    owners = native_ipv4_listener_pids(port)
    assert len(owners) == 1, (port, owners)
    pid = next(iter(owners))
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION. A live HANDLE avoids PID reuse.
    handle = kernel.OpenProcess(0x00101000, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        name = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(name))
        if not kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(length)):
            raise ctypes.WinError(ctypes.get_last_error())
        assert Path(name.value).resolve() == expected_app.resolve(), (pid, name.value, expected_app)
        assert kernel.WaitForSingleObject(handle, 0) == 258, (pid, "listener not alive")
        assert native_ipv4_listener_pids(port) == {pid}, (port, pid)
        print(f"[R1] Observed native learner LISTEN port={port} pid={pid}", flush=True)

        def assert_closed() -> None:
            result = kernel.WaitForSingleObject(handle, 10000)
            assert result == 0, (port, pid, "learner process did not exit", result)
            deadline = time.monotonic() + 3
            while True:
                owners = native_ipv4_listener_pids(port)
                if not owners:
                    break
                assert time.monotonic() < deadline, (port, "listener survived cleanup", owners)
                time.sleep(0.05)
            # A successful connection is always a failure, never retry it.
            # Timeout alone is not closure evidence: require the signaled
            # original process handle and absent LISTEN rows before AND after.
            try:
                connection = socket.create_connection(("127.0.0.1", port), timeout=3)
            except (ConnectionRefusedError, TimeoutError) as exc:
                assert not native_ipv4_listener_pids(port), (port, "listener reappeared")
                assert kernel.WaitForSingleObject(handle, 0) == 0, (port, pid)
                print(f"[R1] Native learner exited; no LISTEN port={port} pid={pid}; "
                      f"connection={type(exc).__name__}", flush=True)
            else:
                connection.close()
                raise AssertionError(f"Native learner port {port} accepted a connection after cleanup")

        yield assert_closed
    finally:
        if not kernel.CloseHandle(handle):
            raise ctypes.WinError(ctypes.get_last_error())


def verify(archive: Path, external_prefix: Path | None = None,
           external_python: Path | None = None) -> None:
    # Keep the test harness itself capable of printing the captured UTF-8 output.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    if os.name != "nt":
        raise RuntimeError("Native Windows host required.")
    expected_sha, expected_file = (archive.parent / "SHA256SUMS").read_text(
        encoding="ascii").strip().split(maxsplit=1)
    assert expected_file == archive.name
    with archive.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == expected_sha

    with tempfile.TemporaryDirectory(prefix="cppapplab-portable-") as scratch:
        base = Path(scratch)
        # Deliberately use a relocated install directory containing spaces.
        # Chinese learner and progress locations remain independent of it.
        package = base / "Relocated learner package"
        external = external_prefix is not None
        manifest = verify_extract(archive, package, external=external)
        assert external == (manifest.get("profile") == "external-toolchain")
        assert external == (package / "EXTERNAL_TOOLCHAIN").is_file()
        if external:
            assert external_python is not None
            assert not (package / "runtime").exists() and not (package / "toolchain").exists()
            assert (package / "LICENSE").is_file()
            assert {p.relative_to(package).as_posix() for p in package.rglob("*")
                    if p.suffix.lower() in {".exe", ".dll"}} == {"CppAppLab.exe", "bin/cppapplab.exe"}
            prefix = external_prefix.resolve(strict=True)
            python = external_python.resolve(strict=True)
            # The selected compiler path is canonicalized, not left as a
            # possible MSYS2 symlink. C++20/23 probes must use the same path.
            server_root = Path(__file__).resolve().parents[1] / "web/server"
            sys.path.insert(0, str(server_root))
            import modern_cpp
            previous_sysroot = os.environ.get("CPPAPPLAB_NATIVE_SYSROOT")
            os.environ["CPPAPPLAB_NATIVE_SYSROOT"] = str(prefix)
            try:
                selected_compiler = modern_cpp.native_compiler()
                expected_compiler = (prefix / "bin/g++.exe").resolve(strict=True)
                assert selected_compiler == expected_compiler
            finally:
                if previous_sysroot is None:
                    os.environ.pop("CPPAPPLAB_NATIVE_SYSROOT", None)
                else:
                    os.environ["CPPAPPLAB_NATIVE_SYSROOT"] = previous_sysroot
        else:
            prefix = package / "toolchain"
            python = package / "runtime/python.exe"
        profile = "native-windows-external-gcc16" if external else "native-windows-bundled-gcc16"
        acquisition = package / "provenance/acquisition-replay.json"
        baseline = package / "provenance/ucrt64-versions.json"
        frozen = package / "provenance/ucrt64-archives.json"
        report = json.loads(acquisition.read_text(encoding="utf-8"))
        lock = json.loads(baseline.read_text(encoding="utf-8"))
        frozen_lock = json.loads(frozen.read_text(encoding="utf-8"))
        assert hashlib.sha256(acquisition.read_bytes()).hexdigest() == manifest["acquisition_report_sha256"]
        assert hashlib.sha256(baseline.read_bytes()).hexdigest() == report["version_baseline_sha256"]
        assert hashlib.sha256(frozen.read_bytes()).hexdigest() == manifest["frozen_archive_lock_sha256"] == report["frozen_lock_sha256"]
        assert report["status"] == "FROZEN_ARCHIVE_REPLAY_VERIFIED"
        assert frozen_lock["status"] == "FROZEN_ARCHIVE_LOCK"
        assert report["review"] == frozen_lock["review"]
        assert report["packages"] == frozen_lock["packages"]
        assert report["signature_policy"] == "Required TrustedOnly; no configured repositories"
        assert {name: value["version"] for name, value in report["packages"].items()} == lock["packages"]
        assert {meta["name"][0]: meta["version"][0] for meta in manifest["toolchain_packages"]} == lock["packages"]
        print(f"[PASS] Packaged acquisition provenance: {len(lock['packages'])} exact signed archive identities and replay receipt.")
        home = base / "学员 配置"
        home.mkdir()
        system = Path(os.environ["SystemRoot"])
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("CPPAPPLAB_", "PYTHON", "CMAKE_", "MSYS", "MINGW"))}
        env.update(PATH=os.pathsep.join((str(system / "System32"), str(system))),
                   USERPROFILE=str(home), CPPAPPLAB_STATE_DIR=str(base / "学习记录"),
                   CPPAPPLAB_NATIVE_BUILD_ROOT=str(base / "cache"),
                   CPPAPPLAB_NO_PAUSE="1", CPPAPPLAB_NATIVE_R1_DIAGNOSTIC_GATE="1")
        # A hostile toolchain variable must not leak through the package launcher.
        env["CMAKE_PREFIX_PATH"] = str(base / "nonexistent-host-cmake")
        env["GCC_EXEC_PREFIX"] = str(base / "nonexistent-host-gcc")
        env["CPPAPPLAB_NATIVE_SYSROOT"] = str(base / "nonexistent-host-sysroot")
        launcher = package / "CppAppLab.exe"
        online = manifest.get("profile") == "native-online"
        if online:
            assert not prefix.exists() and not python.exists()
            assert manifest["source_commit"] == os.environ.get("GITHUB_SHA", manifest["source_commit"])
            assert {name for name in manifest["files"] if name.lower().endswith((".dll", ".exe"))} == {
                "CppAppLab.exe", "bin/cppapplab.exe"}
            fresh = env.copy()
            fresh.pop("CPPAPPLAB_NATIVE_R1_DIAGNOSTIC_GATE")
            subprocess.run([str(launcher), "--verify-tools"], cwd=base, env=fresh,
                           check=True, timeout=1800)
            assert (prefix / ".ready").is_file() and (prefix / "mingit/cmd/git.exe").is_file()
            print("[PASS] Online first launch with system-only PATH and no external development tools.", flush=True)
        if external:
            # Explicit paths only: test absence of each prerequisite independently.
            def missing_dependency(settings, marker):
                result = subprocess.run([str(launcher), "--verify-tools"], env=settings,
                                        cwd=base, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        timeout=30)
                assert result.returncode != 0 and marker in result.stdout, result.stdout
            missing_dependency(env, b"CPPAPPLAB_PYTHON")
            env["CPPAPPLAB_PYTHON"] = str(python)
            missing_dependency(env, b"CPPAPPLAB_UCRT64_ROOT")
            env["CPPAPPLAB_UCRT64_ROOT"] = str(prefix)
            print("[PASS] External Python/UCRT64 missing-dependency diagnostics.")
        # The root executable is a genuine PE; whole-archive hashes alone do not prove launchability.
        with launcher.open("rb") as stream:
            assert stream.read(2) == b"MZ"
        incomplete = base / "Incomplete learner package"
        incomplete.mkdir()
        shutil.copy2(launcher, incomplete / launcher.name)
        missing = subprocess.run([str(incomplete / launcher.name), "--no-browser"],
                                 env=env, cwd=base, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, timeout=15)
        assert missing.returncode != 0 and b"Incomplete package" in missing.stdout, missing.stdout
        cmd = system / "System32/cmd.exe"

        def batch(file: str, arguments: str, timeout: int = 90):
            # cmd /s /c removes the outer pair, preserving the quoted batch path.
            command = f'"{cmd}" /d /s /c ""{package / file}" {arguments}"'
            return subprocess.run(command, executable=str(cmd), env=env, cwd=base,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  timeout=timeout, encoding="utf-8", errors="replace")

        versions = batch("Start-CppAppLab.cmd", "--verify-tools")
        assert versions.returncode == 0, versions.stdout
        assert "x86_64-w64-mingw32" in versions.stdout and "gdb.exe:" in versions.stdout
        banner = "CppAppLab Windows 原生版" if online else "CppAppLab Windows 原生候选包"
        assert banner in versions.stdout, versions.stdout
        if online:
            assert "[PASS] Private Git + Qt 6 Widgets/QSQLITE probe." in versions.stdout, versions.stdout
        assert "[PASS] Relocated GCC C++17 header, link and executable probe." in versions.stdout, versions.stdout
        print(versions.stdout)
        native_versions = subprocess.run([str(launcher), "--verify-tools"],
                                         env=env, cwd=base, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, timeout=90,
                                         encoding="utf-8", errors="replace")
        assert native_versions.returncode == 0, native_versions.stdout
        assert "[PASS] Relocated GCC C++17 header, link and executable probe." in native_versions.stdout
        print("[PASS] Root native EXE verified tools with system-only PATH and relocated cwd.")
        cli = batch("cppapplab.cmd", "--version")
        assert cli.returncode == 0 and manifest["version"] in cli.stdout, cli.stdout
        embedded_version = subprocess.check_output(
            [str(python), "--version"], env=env, cwd=base, text=True, timeout=10)
        assert manifest["python"]["version"] in embedded_version, embedded_version

        token, url = "", ""
        proc = None

        def request(path, method="GET", body=None, status=200):
            headers = {}
            if method != "GET":
                headers = {"Origin": url, "X-CppAppLab-Token": token,
                           "Content-Type": "application/json"}
            data = None if body is None else json.dumps(body).encode("utf-8")
            req = urllib.request.Request(url + path, data=data, method=method, headers=headers)
            try:
                response = urllib.request.urlopen(req, timeout=190)
            except urllib.error.HTTPError as exc:
                response = exc
            with response:
                raw = response.read()
                assert response.status == status, (path, response.status, raw[:4000])
                return json.loads(raw) if response.headers.get_content_type() == "application/json" else raw

        def start(log, expected_native_count=5):
            nonlocal url
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            url = f"http://127.0.0.1:{port}"
            process = subprocess.Popen([str(launcher), "--no-browser",
                                        "--port", str(port)],
                                       env=env, cwd=base, stdout=log, stderr=log)
            try:
                for _ in range(150):
                    if process.poll() is not None:
                        raise RuntimeError("Relocated candidate server exited during startup")
                    try:
                        health = request("/api/v1/health")
                        if health["status"] == "ok":
                            assert health["execution_environment"] == "native-windows"
                            assert health["native_course_count"] == expected_native_count and health["task_count"] == 25, (expected_native_count, health)
                            return process, port
                    except OSError:
                        pass
                    time.sleep(0.1)
                raise RuntimeError("Portable service readiness timed out")
            except BaseException:
                stop(process)
                raise

        def stop(process):
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)
                # The EXE owns its service process tree. Verify its port is released,
                # not merely that the parent executable stopped.
                for _ in range(100):
                    try:
                        request("/api/v1/health")
                    except OSError:
                        break
                    time.sleep(0.1)
                else:
                    raise RuntimeError("Native EXE left its HTTP service running after exit")

        def states():
            return {task["id"]: task["state"] for task in request("/api/v1/tasks")["tasks"]}

        log_path = base / "server.log"
        with log_path.open("w+", encoding="utf-8") as log:
            try:
                proc, port = start(log)
                token = request("/api/v1/session")["csrf_token"]
                assert b"CppAppLab" in request("/") and request("/app.js") and request("/app.css")
                assert states()["w1.hello-world"] == "AVAILABLE"
                assert sum(s == "LINUX/WSL2 REQUIRED" for s in states().values()) == 20
                request("/api/v1/tasks/w5.system-lab/start", "POST", {}, status=409)
                # Guarded rejection paths must not invoke WSL on CI or on
                # native-course startup. Real WSL2 handoff is a separate gate.
                request("/api/v1/tasks/w1.hello-world/handoff", "POST", {}, status=409)
                request("/api/v1/tasks/w5.system-lab/handoff", "POST", {"command": "anything"}, status=400)
                request("/api/v1/tasks/w9.unknown/handoff", "POST", {}, status=404)
                request("/api/v1/tasks/w5.system-lab/prerequisite-plan", status=409)
                assert states()["w1.hello-world"] == "AVAILABLE"
                catalog = request("/api/v1/tasks")["tasks"]
                expected = dict(zip(manifest["formal_task_ids"][:5], (1, 9, 19, 31, 41), strict=True))
                total = 0
                for task_id, count in expected.items():
                    assert states()[task_id] == "AVAILABLE", (task_id, states())
                    started = request(f"/api/v1/tasks/{task_id}/start", "POST", {})
                    assert started["workspace_ready"] and not started["resumed"], started
                    endpoint = f"/api/v1/workspaces/{task_id}"
                    if task_id == "w1.hello-world":
                        red = request(endpoint + "/check", "POST", {})
                        assert not red["passed"], red
                        # A broken compiler is not a legitimate wrong-output
                        # learner failure. Inspect the real fixed-check log.
                        red_log = (home / "cppapplab-work" / task_id /
                                   ".cppapplab/last-check.log").read_text(
                                       encoding="utf-8", errors="replace")
                        assert "Output did not match the task contract." in red_log, red_log
                    task = request(f"/api/v1/tasks/{task_id}")
                    # Resolve the original frozen test-only source seeding from
                    # the package's own task table and reference baselines.
                    row = next(line.split("\t") for line in
                               (package / "course/tasks.tsv").read_text(encoding="utf-8").splitlines()
                               if line.startswith(task_id + "\t"))
                    reference = (package / row[6]).parent / "reference"
                    for relative in task["source_files"]:
                        if task_id == "w1.hello-world":
                            source = '#include <iostream>\nint main(){std::cout<<"Hello, CppAppLab!\\n";}\n'
                        else:
                            ref = (reference / "src/task_manager_test.cpp"
                                   if task_id == "w4.quality-gate" and relative == "tests/task_manager_test.cpp"
                                   else reference / relative)
                            source = ref.read_text(encoding="utf-8")
                        saved = request(endpoint + "/files/" + relative, "PUT", {"content": source})
                        assert saved["saved"], saved
                    if task_id in {"w1.hello-world", "w1.calculator"}:
                        for action in ("build", "run"):
                            result = request(endpoint + "/" + action, "POST", {})
                            assert result["passed"] and not result["records_acceptance_evidence"], result
                        assert states()[task_id] != "PASSED"
                    result = request(endpoint + "/check", "POST", {})
                    assert result["passed"] and f"Acceptance: {count}/{count}" in result["summary"], result
                    assert states()[task_id] == "PASSED", states()
                    evidence = home / "cppapplab-work" / task_id / ".cppapplab/evidence.txt"
                    assert evidence.is_file()
                    total += count
                    print(f"[PASS] Relocated packaged native {task_id}: {count}/{count}.")
                assert total == 101

                # Actual native export uses passed learner bytes, not references
                # or a Windows PASS record. No mutation and no native import.
                before_export = states()
                export_state = base / "学习记录"
                records_before = {str(path.relative_to(export_state)): path.read_bytes()
                                  for path in export_state.rglob("*") if path.is_file()}
                exported = request("/api/v1/source-export", "POST", {})
                assert set(exported) == {"schema_version", "kind", "catalog_sha256", "origin", "tasks"}
                assert exported["kind"] == "cppapplab-source-reuse" and exported["origin"] == "native-windows"
                assert exported["catalog_sha256"] == request("/api/v1/health")["catalog_sha256"]
                assert [record["task_id"] for record in exported["tasks"]] == list(expected)
                for record in exported["tasks"]:
                    assert set(record) == {"task_id", "files"}
                    task_id = record["task_id"]
                    detail = request("/api/v1/tasks/" + task_id)
                    assert {item["path"] for item in record["files"]} == set(detail["source_files"])
                    for item in record["files"]:
                        assert set(item) == {"path", "content", "sha256"}
                        raw = (home / "cppapplab-work" / task_id / item["path"]).read_bytes()
                        assert item["content"].encode("utf-8") == raw
                        assert hashlib.sha256(raw).hexdigest() == item["sha256"]
                request("/api/v1/source-export", "POST", {"path": "anything"}, status=400)
                request("/api/v1/tasks/w1.hello-world/source-import", "POST", exported, status=409)
                assert states() == before_export
                assert {str(path.relative_to(export_state)): path.read_bytes()
                        for path in export_state.rglob("*") if path.is_file()} == records_before
                print("[PASS] Native source-only export: five passed courses, exact learner bytes; no evidence transfer.")

                # Exercise the frozen 10 modern topic pairs in the actual
                # relocated workbench using the bundled GCC, never host tools.
                state_before = states()
                history_root = base / "学习记录"
                history_before = {str(path.relative_to(history_root)): path.read_bytes()
                                  for path in history_root.rglob("*") if path.is_file()}
                topics = request("/api/v1/knowledge")["topics"]
                modern = [topic for topic in topics if topic["standard"] in (20, 23)]
                assert len(modern) == 10, modern
                assert all(topic["execution_available"] and topic["toolchain_present"]
                           for topic in modern), modern
                assert all(not topic["execution_available"] for topic in topics
                           if topic["standard"] == 17)
                for topic in modern:
                    route = "/api/v1/knowledge/" + topic["id"] + "/run"
                    request(route, "POST", {"variant": "repair", "compiler": "g++"}, status=400)
                    for variant in ("failure", "repair"):
                        result = request(route, "POST", {"variant": variant})
                        assert result["observed"] and not result["course_acceptance"], result
                        assert result["compiler_version"] == "16.2.0", result
                        assert result["compiler_profile"] == profile, result
                        steps = result["steps"]
                        assert [step["phase"] for step in steps[:3]] == ["toolchain", "target", "feature-check"], result
                        assert steps[1]["output"].strip() == "x86_64-w64-mingw32"
                        assert steps[2]["exit_code"] == 0 and not steps[2]["unavailable"]
                        assert os.path.samefile(steps[0]["command"][0], prefix / "bin/g++.exe")
                        assert steps[-1]["phase"] == (topic["phase"] if variant == "failure" else "run")
                        assert steps[-1]["exit_code"] != 0 if variant == "failure" else steps[-1]["output"].strip() == "42"
                        print(f"[PASS] Packaged native modern {topic['id']} {variant}.")
                assert states() == state_before
                assert {str(path.relative_to(history_root)): path.read_bytes()
                        for path in history_root.rglob("*") if path.is_file()} == history_before
                print("[PASS] Native modern fixed experiments: 20/20; classic evidence unchanged.")

                # Existing CP4 editable projects, fixed starters and fixtures;
                # reference is supplied only by this explicit test harness.
                projects = request("/api/v1/modern-projects")["projects"]
                expected_projects = {"sample-window": 7, "frame-header": 8}
                assert {project["id"]: project["count"] for project in projects} == expected_projects
                for project in projects:
                    assert project["execution_available"] and project["toolchain_present"], project
                    project_id = project["id"]
                    count = expected_projects[project_id]
                    route = "/api/v1/modern-projects/" + project_id
                    fixture = package / "course/modern_projects" / project_id
                    opened = request(route + "/start", "POST", {})
                    assert opened["source"] == (fixture / "starter.cpp").read_text(encoding="utf-8"), opened
                    assert opened["state"] == "UNTESTED", opened
                    request(route + "/check", "POST", {"revision": opened["revision"], "compiler": "g++"}, status=400)
                    red = request(route + "/check", "POST", {"revision": opened["revision"]})
                    assert not red["passed"] and red["status"] == "FAIL", red
                    assert red["observed_tests"] == count and red["steps"][-1]["phase"] == "project-test", red
                    assert red["steps"][-1]["exit_code"] != 0 and not red["steps"][-1]["timed_out"], red
                    reference = (fixture / "reference.cpp").read_text(encoding="utf-8")
                    saved = request(route + "/save", "POST", {"source": reference, "revision": opened["revision"]})
                    assert saved["state"] == "STALE" and saved["revision"] != opened["revision"], saved
                    request(route + "/save", "POST", {"source": "", "revision": opened["revision"]}, status=409)
                    request(route + "/check", "POST", {"revision": opened["revision"]}, status=409)
                    good = request(route + "/check", "POST", {"revision": saved["revision"]})
                    assert good["passed"] and good["status"] == "PASS" and good["observed_tests"] == count, good
                    assert not good["classic_course_acceptance"] and good["compiler_version"] == "16.2.0", good
                    assert good["compiler_profile"] == profile, good
                    actual = good["cmake_toolchain"]
                    assert os.path.samefile(actual["CMAKE_CXX_COMPILER"], prefix / "bin/g++.exe")
                    assert os.path.samefile(actual["CMAKE_SYSROOT"], prefix)
                    assert os.path.samefile(actual["CMAKE_MAKE_PROGRAM"], prefix / "bin/ninja.exe")
                    assert Path(actual["GTest_DIR"]).resolve().is_relative_to(prefix.resolve())
                    resumed = request(route + "/start", "POST", {})
                    assert resumed["source"] == reference and resumed["state"] == "PASS", resumed
                    changed = request(route + "/save", "POST", {"source": reference + "\n// new revision\n", "revision": saved["revision"]})
                    assert changed["state"] == "STALE", changed
                    print(f"[PASS] Packaged native editable modern {project_id}: starter FAIL, reference {count}/{count}, resume/stale/conflict.")
                assert states() == state_before
                assert {str(path.relative_to(history_root)): path.read_bytes()
                        for path in history_root.rglob("*") if path.is_file()} == history_before
                print("[PASS] Native editable modern projects: 15/15; classic evidence unchanged.")

                # At least four genuine CMake configurations must have used the
                # relocated compiler and relocated GTest config, not the host.
                caches = list((base / "cache").rglob("CMakeCache.txt"))
                assert len(caches) == 4, caches
                prefix = prefix.resolve()
                for cache in caches:
                    data = cache.read_text(encoding="utf-8", errors="replace")
                    selected = {line.split(":", 1)[0]: Path(line.split("=", 1)[1])
                                for line in data.splitlines()
                                if line.startswith(("CMAKE_CXX_COMPILER:", "GTest_DIR:", "CMAKE_SYSROOT:"))}
                    assert set(selected) == {"CMAKE_CXX_COMPILER", "GTest_DIR", "CMAKE_SYSROOT"}, (cache, selected)
                    assert os.path.samefile(selected["CMAKE_SYSROOT"], prefix), selected
                    assert os.path.samefile(selected["CMAKE_CXX_COMPILER"], prefix / "bin/g++.exe"), selected
                    assert selected["GTest_DIR"].resolve().is_relative_to(prefix), selected
                    assert (selected["GTest_DIR"] / "GTestConfig.cmake").is_file(), selected
                conflict = batch("Start-CppAppLab.cmd", f"--no-browser --port {port}")
                assert conflict.returncode != 0, conflict.stdout
                native_conflict = subprocess.run([str(launcher), "--no-browser", "--port", str(port)],
                                                 env=env, cwd=base, stdout=subprocess.PIPE,
                                                 stderr=subprocess.STDOUT, timeout=30)
                assert native_conflict.returncode != 0, native_conflict.stdout
                assert request("/api/v1/health")["status"] == "ok"
                stop(proc)
                proc = None
                proc, _ = start(log)
                token = request("/api/v1/session")["csrf_token"]
                assert all(states()[task] == "PASSED" for task in expected)
                assert request("/api/v1/tasks/w1.hello-world/start", "POST", {})["resumed"]
                request("/api/v1/workspaces/w1.hello-world/files/src/main.cpp", "PUT",
                        {"content": "int main(){return 0;}\n"})
                assert states()["w1.hello-world"] == "STALE"
                remaining = [task for task in expected if states()[task] == "PASSED"]
                if remaining:
                    after_stale = request("/api/v1/source-export", "POST", {})
                    assert [row["task_id"] for row in after_stale["tasks"]] == remaining
                    assert "w1.hello-world" not in remaining
                else:
                    request("/api/v1/source-export", "POST", {}, status=409)
                # Export only the synthetic CI learner payload actually returned
                # by the packaged Windows endpoint, never a reference reconstruction.
                exchange_dir = os.environ.get("CPPAPPLAB_CI_EXCHANGE_OUTPUT")
                if exchange_dir:
                    target = Path(exchange_dir)
                    target.mkdir(parents=True, exist_ok=True)
                    data = (json.dumps(exported, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
                    with (target / "windows-source-exchange.json").open("xb") as stream:
                        stream.write(data)
                    with (target / "SHA256SUMS").open("x", encoding="ascii", newline="\n") as stream:
                        stream.write(hashlib.sha256(data).hexdigest() + "  windows-source-exchange.json\n")
                    print("[PASS] Actual native HTTP source export fixture SHA-256: " + hashlib.sha256(data).hexdigest())
                print(f"[PASS] {profile} ZIP native HTTP: 101/101 formal contracts, selected "
                      "compiler and GTest paths, native EXE and batch launch, owned shutdown, restart/resume/stale, port conflict.")

                # R1 diagnostic only: keep the default five-course assertions and
                # source exchange unchanged. Enable W5 in a separate process
                # session, using the exact extracted package, never repo binaries.
                if os.environ.get("CPPAPPLAB_CI_NATIVE_R1_W5") == "1":
                    hello = "/api/v1/workspaces/w1.hello-world"
                    request(hello + "/files/src/main.cpp", "PUT",
                            {"content": '#include <iostream>\nint main(){std::cout<<"Hello, CppAppLab!\\n";}\n'})
                    assert request(hello + "/check", "POST", {})["passed"]
                    stop(proc)
                    proc = None
                    env["CPPAPPLAB_NATIVE_R1_W5_CANDIDATE"] = "1"
                    proc, _ = start(log, expected_native_count=6)
                    token = request("/api/v1/session")["csrf_token"]
                    task_id = "w5.system-lab"
                    assert states()[task_id] == "AVAILABLE", states()
                    assert states()["w6.thread-pool"] == "LINUX/WSL2 REQUIRED"
                    opened = request(f"/api/v1/tasks/{task_id}/start", "POST", {})
                    assert opened["workspace_ready"] and not opened["resumed"], opened
                    workspace = home / "cppapplab-work" / task_id
                    assert (workspace / ".cppapplab-workspace").is_file()
                    endpoint = f"/api/v1/workspaces/{task_id}"

                    def w5_cli(*arguments):
                        result = subprocess.run(
                            [str(python), str(package / "start-native.py"), "--cli", *arguments],
                            env=env, cwd=base, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=300, encoding="utf-8", errors="replace")
                        print(result.stdout, flush=True)
                        return result

                    def w5_log():
                        return (workspace / ".cppapplab/last-check.log").read_text(
                            encoding="utf-8", errors="replace")

                    red = w5_cli("check", str(workspace))
                    assert red.returncode == 1 and "Result: FAIL" in red.stdout and "Acceptance: 0/31" in red.stdout, red.stdout
                    assert "TODO(W5-TEST-" in w5_log(), w5_log()
                    assert states()[task_id] == "NEEDS WORK", states()
                    detail = request(f"/api/v1/tasks/{task_id}")
                    reference = package / "labs/w5/system-lab/reference"
                    fixture = package / "course/fixtures/w5/system-lab"
                    for relative in detail["source_files"]:
                        if relative.startswith("include/"):
                            source = fixture / relative
                        elif relative.startswith("tests/"):
                            source = reference / "src" / Path(relative).name
                        else:
                            source = reference / relative
                        saved = request(endpoint + "/files/" + relative, "PUT",
                                        {"content": source.read_text(encoding="utf-8")})
                        assert saved["saved"], saved
                    result = request(endpoint + "/check", "POST", {})
                    assert result["passed"] and "Acceptance: 31/31" in result["summary"], (result, w5_log())
                    assert states()[task_id] == "PASSED", states()
                    assert (workspace / ".cppapplab/evidence.txt").is_file()
                    built = request(endpoint + "/app-build", "POST", {})
                    assert built["success"], built
                    demo = request(endpoint + "/app-run", "POST", {"action": "echo", "values": []})
                    assert demo["success"] and not demo["records_evidence"], demo
                    assert "CppAppLab W5 fixed process demo" in demo["output"], demo
                    checked = w5_cli("check", str(workspace))
                    assert checked.returncode == 0 and "Acceptance: 31/31" in checked.stdout, (checked.stdout, w5_log())
                    stop(proc)
                    proc = None
                    proc, _ = start(log, expected_native_count=6)
                    token = request("/api/v1/session")["csrf_token"]
                    assert states()[task_id] == "PASSED", states()
                    assert request(f"/api/v1/tasks/{task_id}/start", "POST", {})["resumed"]
                    relative = "src/process_runner.cpp"
                    original = (reference / relative).read_text(encoding="utf-8")
                    request(endpoint + "/files/" + relative, "PUT",
                            {"content": original + "\n// R1 stale acceptance probe\n"})
                    assert states()[task_id] == "STALE", states()
                    result = request(endpoint + "/check", "POST", {})
                    assert result["passed"] and "Acceptance: 31/31" in result["summary"], (result, w5_log())
                    stop(proc)
                    proc = None
                    # W6 is a separate diagnostic, enabled only after W5 passes.
                    # Preserve both original candidate gating and default exchange.
                    if os.environ.get("CPPAPPLAB_CI_NATIVE_R1_W6") == "1":
                        env["CPPAPPLAB_NATIVE_R1_W6_CANDIDATE"] = "1"
                        proc, _ = start(log, expected_native_count=7)
                        token = request("/api/v1/session")["csrf_token"]
                        w6_id = "w6.thread-pool"
                        assert states()["w5.system-lab"] == "PASSED", states()
                        assert states()[w6_id] == "AVAILABLE", states()
                        assert states()["w7.tcp-echo"] == "LINUX/WSL2 REQUIRED", states()
                        opened = request(f"/api/v1/tasks/{w6_id}/start", "POST", {})
                        assert opened["workspace_ready"] and not opened["resumed"], opened
                        w6_workspace = home / "cppapplab-work" / w6_id
                        assert (w6_workspace / ".cppapplab-workspace").is_file()
                        w6_endpoint = f"/api/v1/workspaces/{w6_id}"
                        red = w5_cli("check", str(w6_workspace))
                        assert red.returncode == 1 and "Result: FAIL" in red.stdout, red.stdout
                        def w6_log():
                            return (w6_workspace / ".cppapplab/last-check.log").read_text(
                                encoding="utf-8", errors="replace")
                        assert "TODO(W6-TEST-" in w6_log(), w6_log()
                        assert states()[w6_id] == "NEEDS WORK", states()
                        detail = request(f"/api/v1/tasks/{w6_id}")
                        w6_reference = package / "labs/w6/thread-pool/reference"
                        for relative in detail["source_files"]:
                            source = (w6_reference / "src" / Path(relative).name
                                      if relative.startswith("tests/") else w6_reference / relative)
                            saved = request(w6_endpoint + "/files/" + relative, "PUT",
                                            {"content": source.read_text(encoding="utf-8")})
                            assert saved["saved"], saved
                        result = request(w6_endpoint + "/check", "POST", {})
                        assert result["passed"] and "Acceptance: 34/34" in result["summary"], (result, w6_log())
                        assert states()[w6_id] == "PASSED", states()
                        assert (w6_workspace / ".cppapplab/evidence.txt").is_file()
                        built = request(w6_endpoint + "/app-build", "POST", {})
                        assert built["success"], built
                        demo = request(w6_endpoint + "/app-run", "POST", {"action": "demo", "values": []})
                        assert demo["success"] and not demo["records_evidence"], demo
                        assert "CppAppLab W6" in demo["output"] and "42" in demo["output"], demo
                        checked = w5_cli("check", str(w6_workspace))
                        assert checked.returncode == 0 and "Acceptance: 34/34" in checked.stdout, (checked.stdout, w6_log())
                        stop(proc)
                        proc = None
                        proc, _ = start(log, expected_native_count=7)
                        token = request("/api/v1/session")["csrf_token"]
                        assert states()[w6_id] == "PASSED", states()
                        assert request(f"/api/v1/tasks/{w6_id}/start", "POST", {})["resumed"]
                        relative = "src/thread_pool.cpp"
                        original = (w6_reference / relative).read_text(encoding="utf-8")
                        request(w6_endpoint + "/files/" + relative, "PUT",
                                {"content": original + "\n// R1 W6 stale acceptance probe\n"})
                        assert states()[w6_id] == "STALE", states()
                        result = request(w6_endpoint + "/check", "POST", {})
                        assert result["passed"] and "Acceptance: 34/34" in result["summary"], (result, w6_log())
                        stop(proc)
                        proc = None
                        # Echo is intentionally the sole working guided starter.
                        if os.environ.get("CPPAPPLAB_CI_NATIVE_R1_W7_ECHO") == "1":
                            env["CPPAPPLAB_NATIVE_R1_W7_ECHO_CANDIDATE"] = "1"
                            proc, _ = start(log, expected_native_count=8)
                            token = request("/api/v1/session")["csrf_token"]
                            echo_id = "w7.tcp-echo"
                            assert states()[w6_id] == "PASSED", states()
                            assert states()[echo_id] == "AVAILABLE", states()
                            assert states()["w7.tcp-chat"] == "LINUX/WSL2 REQUIRED", states()
                            opened = request(f"/api/v1/tasks/{echo_id}/start", "POST", {})
                            assert opened["workspace_ready"] and not opened["resumed"], opened
                            echo_workspace = home / "cppapplab-work" / echo_id
                            assert (echo_workspace / ".cppapplab-workspace").is_file()
                            echo_endpoint = f"/api/v1/workspaces/{echo_id}"
                            def echo_log():
                                return (echo_workspace / ".cppapplab/last-check.log").read_text(
                                    encoding="utf-8", errors="replace")
                            starter = w5_cli("check", str(echo_workspace))
                            assert starter.returncode == 0 and "Acceptance: 32/32" in starter.stdout, (starter.stdout, echo_log())
                            assert states()[echo_id] == "PASSED", states()
                            detail = request(f"/api/v1/tasks/{echo_id}")
                            assert detail["service_profile"]["kind"] == "tcp_echo", detail
                            echo_reference = package / "labs/w7/tcp-echo/reference"
                            for relative in detail["source_files"]:
                                saved = request(echo_endpoint + "/files/" + relative, "PUT",
                                                {"content": (echo_reference / relative).read_text(encoding="utf-8")})
                                assert saved["saved"], saved
                            result = request(echo_endpoint + "/check", "POST", {})
                            assert result["passed"] and "Acceptance: 32/32" in result["summary"], (result, echo_log())
                            assert states()[echo_id] == "PASSED", states()
                            assert (echo_workspace / ".cppapplab/evidence.txt").is_file()
                            built = request(echo_endpoint + "/app-build", "POST", {})
                            assert built["success"], built
                            # Preserve independent real learner CLI loopback proof.
                            # Test the product-owned job path separately below.
                            app = echo_workspace / ".cppapplab/application/learner_app.exe"
                            assert app.is_file()
                            demo_env = dict(env)
                            demo_env["PATH"] = str(prefix / "bin") + os.pathsep + env["PATH"]
                            ready_log = base / "w7-echo-server.log"
                            with ready_log.open("wb") as output:
                                server = subprocess.Popen([str(app), "server", "0"], env=demo_env,
                                                          cwd=echo_workspace, stdout=output,
                                                          stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
                                try:
                                    deadline = time.monotonic() + 10
                                    echo_port = None
                                    while time.monotonic() < deadline:
                                        for line in ready_log.read_text(encoding="utf-8", errors="replace").splitlines():
                                            if line.startswith("listening on 127.0.0.1:"):
                                                echo_port = int(line.rsplit(":", 1)[1])
                                                break
                                        if echo_port is not None or server.poll() is not None:
                                            break
                                        time.sleep(0.05)
                                    assert echo_port is not None and 0 < echo_port <= 65535, ready_log.read_bytes()
                                    message = "CppAppLab W7 real loopback echo"
                                    client = w5_cli("app-run", str(echo_workspace), "client", str(echo_port), message)
                                    assert client.returncode == 0 and message in client.stdout, client.stdout
                                    assert server.wait(timeout=10) == 0, ready_log.read_bytes()
                                finally:
                                    if server.poll() is None:
                                        server.kill()
                                        server.wait(timeout=10)
                            service = request(echo_endpoint + "/service/start", "POST", {})
                            assert service["state"] == "RUNNING" and service["port"] > 0, service
                            original_port = service["port"]
                            with track_native_listener(original_port, app) as assert_closed:
                                same = request(echo_endpoint + "/service/start", "POST", {})
                                assert same["state"] == "RUNNING" and same["port"] == original_port, same
                                message = "CppAppLab native Web Job echo"
                                echoed = request(echo_endpoint + "/service/echo", "POST", {"message": message})
                                assert echoed["success"] and message in echoed["output"], echoed
                                ended = request(echo_endpoint + "/service/stop", "POST", {})
                                assert ended["state"] == "STOPPED", ended
                                assert_closed()

                            waiting = request(echo_endpoint + "/service/start", "POST", {})
                            assert waiting["state"] == "RUNNING", waiting
                            with track_native_listener(waiting["port"], app) as assert_closed:
                                stopped = request(echo_endpoint + "/service/stop", "POST", {})
                                assert stopped["state"] == "STOPPED", stopped
                                assert_closed()

                            waiting = request(echo_endpoint + "/service/start", "POST", {})
                            assert waiting["state"] == "RUNNING", waiting
                            # Kill the root EXE while the actual learner is blocked on accept.
                            with track_native_listener(waiting["port"], app) as assert_closed:
                                stop(proc)
                                proc = None
                                assert_closed()
                            proc, _ = start(log, expected_native_count=8)
                            token = request("/api/v1/session")["csrf_token"]
                            assert states()[echo_id] == "PASSED", states()
                            assert request(f"/api/v1/tasks/{echo_id}/start", "POST", {})["resumed"]
                            relative = "src/tcp_echo.cpp"
                            original = (echo_reference / relative).read_text(encoding="utf-8")
                            request(echo_endpoint + "/files/" + relative, "PUT",
                                    {"content": original + "\n// R1 W7 Echo stale acceptance probe\n"})
                            assert states()[echo_id] == "STALE", states()
                            result = request(echo_endpoint + "/check", "POST", {})
                            assert result["passed"] and "Acceptance: 32/32" in result["summary"], (result, echo_log())
                            stop(proc)
                            proc = None
                            if os.environ.get("CPPAPPLAB_CI_NATIVE_R1_W7_CHAT") == "1":
                                env["CPPAPPLAB_NATIVE_R1_W7_CHAT_CANDIDATE"] = "1"
                                proc, _ = start(log, expected_native_count=9)
                                token = request("/api/v1/session")["csrf_token"]
                                chat_id = "w7.tcp-chat"
                                assert states()[echo_id] == "PASSED", states()
                                assert states()[chat_id] == "AVAILABLE", states()
                                assert states()["w8.http-protocol"] == "LINUX/WSL2 REQUIRED", states()
                                opened = request(f"/api/v1/tasks/{chat_id}/start", "POST", {})
                                assert opened["workspace_ready"] and not opened["resumed"], opened
                                chat_workspace = home / "cppapplab-work" / chat_id
                                assert (chat_workspace / ".cppapplab-workspace").is_file()
                                chat_endpoint = f"/api/v1/workspaces/{chat_id}"
                                def chat_log():
                                    return (chat_workspace / ".cppapplab/last-check.log").read_text(
                                        encoding="utf-8", errors="replace")
                                red = w5_cli("check", str(chat_workspace))
                                assert red.returncode == 1 and "Result: FAIL" in red.stdout, (red.stdout, chat_log())
                                assert states()[chat_id] == "NEEDS WORK", states()
                                detail = request(f"/api/v1/tasks/{chat_id}")
                                assert detail["service_profile"]["kind"] == "tcp_chat", detail
                                chat_reference = package / "labs/w7/tcp-chat/reference"
                                for relative in detail["source_files"]:
                                    saved = request(chat_endpoint + "/files/" + relative, "PUT",
                                                    {"content": (chat_reference / relative).read_text(encoding="utf-8")})
                                    assert saved["saved"], saved
                                result = request(chat_endpoint + "/check", "POST", {})
                                assert result["passed"] and "Acceptance: 37/37" in result["summary"], (result, chat_log())
                                checked = w5_cli("check", str(chat_workspace))
                                assert checked.returncode == 0 and "Acceptance: 37/37" in checked.stdout, (checked.stdout, chat_log())
                                assert states()[chat_id] == "PASSED", states()
                                assert (chat_workspace / ".cppapplab/evidence.txt").is_file()
                                built = request(chat_endpoint + "/app-build", "POST", {})
                                assert built["success"], built
                                chat_app = chat_workspace / ".cppapplab/application/learner_app.exe"
                                assert chat_app.is_file()
                                service = request(chat_endpoint + "/service/start", "POST", {})
                                assert service["state"] == "RUNNING" and service["port"] > 0, service
                                with track_native_listener(service["port"], chat_app) as assert_closed:
                                    same = request(chat_endpoint + "/service/start", "POST", {})
                                    assert same["state"] == "RUNNING" and same["port"] == service["port"], same
                                    alice = request(chat_endpoint + "/service/chat/connect", "POST", {"nickname": "Alice"})
                                    bob = request(chat_endpoint + "/service/chat/connect", "POST", {"nickname": "Bob"})
                                    aid, bid = alice["client_id"], bob["client_id"]
                                    assert aid != bid and bob["service"]["clients_count"] == 2, bob
                                    assert "OK NICK Alice" in alice["messages"].get(aid, []), alice
                                    assert "OK NICK Bob" in bob["messages"].get(bid, []), bob
                                    assert "* Bob joined" in bob["messages"].get(aid, []), bob
                                    sent = request(chat_endpoint + "/service/chat/send", "POST",
                                                   {"client_id": aid, "message": "real native chat"})
                                    assert "Alice: real native chat" in sent["messages"].get(bid, []), sent
                                    replied = request(chat_endpoint + "/service/chat/send", "POST",
                                                      {"client_id": bid, "message": "native reply"})
                                    assert "Bob: native reply" in replied["messages"].get(aid, []), replied
                                    left = request(chat_endpoint + "/service/chat/disconnect", "POST", {"client_id": bid})
                                    assert left["service"]["clients_count"] == 1, left
                                    # Stop while Alice is still connected, not only while idle.
                                    ended = request(chat_endpoint + "/service/stop", "POST", {})
                                    assert ended["state"] == "STOPPED" and ended["clients_count"] == 0, ended
                                    assert_closed()
                                waiting = request(chat_endpoint + "/service/start", "POST", {})
                                assert waiting["state"] == "RUNNING", waiting
                                with track_native_listener(waiting["port"], chat_app) as assert_closed:
                                    connected = request(chat_endpoint + "/service/chat/connect", "POST", {"nickname": "RootExit"})
                                    assert connected["service"]["clients_count"] == 1, connected
                                    stop(proc)
                                    proc = None
                                    assert_closed()
                                proc, _ = start(log, expected_native_count=9)
                                token = request("/api/v1/session")["csrf_token"]
                                assert states()[chat_id] == "PASSED", states()
                                assert request(f"/api/v1/tasks/{chat_id}/start", "POST", {})["resumed"]
                                relative = "src/tcp_chat.cpp"
                                original = (chat_reference / relative).read_text(encoding="utf-8")
                                request(chat_endpoint + "/files/" + relative, "PUT",
                                        {"content": original + "\n// R1 W7 Chat stale acceptance probe\n"})
                                assert states()[chat_id] == "STALE", states()
                                result = request(chat_endpoint + "/check", "POST", {})
                                assert result["passed"] and "Acceptance: 37/37" in result["summary"], (result, chat_log())
                                stop(proc)
                                proc = None
                                del env["CPPAPPLAB_NATIVE_R1_W7_CHAT_CANDIDATE"]
                                print(f"[PASS] R1 {profile} W7 Chat extracted candidate: starter FAIL, reference 37/37; real Web two-client broadcast, disconnect, Job stop/root exit; restart/resume/stale.", flush=True)
                            if os.environ.get("CPPAPPLAB_CI_NATIVE_R1_W8_FOUNDATION") == "1":
                                # W8 is cumulative: re-enable the W7 Chat prerequisite
                                # after its isolated acceptance session has been closed.
                                env["CPPAPPLAB_NATIVE_R1_W7_CHAT_CANDIDATE"] = "1"
                                env["CPPAPPLAB_NATIVE_R1_W8_FOUNDATION_CANDIDATE"] = "1"
                                proc, _ = start(log, expected_native_count=20)
                                token = request("/api/v1/session")["csrf_token"]
                                w8_tasks = {
                                    "w8.http-protocol": 33, "w8.http-parser": 39,
                                    "w8.static-files": 31, "w8.router": 43,
                                    "w8.http-server": 34, "w8.http-connection-policy": 14,
                                    "w8.http-keep-alive": 8, "w8.http-connection-guards": 9,
                                    "w8.http-graceful-shutdown": 5, "w8.http-observability": 8,
                                    "w8.http-operational-load": 5,
                                }
                                for w8_id, expected in w8_tasks.items():
                                    assert states()[w8_id] == "AVAILABLE", (w8_id, states())
                                    opened = request(f"/api/v1/tasks/{w8_id}/start", "POST", {})
                                    assert opened["workspace_ready"] and not opened["resumed"], (w8_id, opened)
                                    workspace = home / "cppapplab-work" / w8_id
                                    assert (workspace / ".cppapplab-workspace").is_file(), w8_id
                                    endpoint = f"/api/v1/workspaces/{w8_id}"
                                    detail = request(f"/api/v1/tasks/{w8_id}")
                                    if w8_id == "w8.http-operational-load":
                                        reference = package / "labs/w8/http-load-probe/reference"
                                    elif w8_id == "w8.http-connection-policy":
                                        # This lesson extends HttpMessage; its canonical
                                        # reference implementation is shared with Router.
                                        reference = package / "labs/w8/router/reference"
                                    elif w8_id in {
                                        "w8.http-keep-alive", "w8.http-connection-guards",
                                        "w8.http-graceful-shutdown", "w8.http-observability",
                                    }:
                                        # These lessons extend the HTTP Server API; the
                                        # canonical implementation is maintained centrally.
                                        reference = package / "labs/w8/http-server/reference"
                                    else:
                                        lesson_dir = w8_id.split(".")[1]
                                        reference = package / "labs" / "w8" / lesson_dir / "reference"
                                    starter = w5_cli("check", str(workspace))
                                    assert starter.returncode != 0 and "Result: FAIL" in starter.stdout, (w8_id, starter.stdout)
                                    assert states()[w8_id] == "NEEDS WORK", (w8_id, states())
                                    for relative in detail["source_files"]:
                                        source = reference / relative
                                        assert source.is_file(), (w8_id, relative, source)
                                        saved = request(endpoint + "/files/" + relative, "PUT",
                                                        {"content": source.read_text(encoding="utf-8")})
                                        assert saved["saved"], (w8_id, relative, saved)
                                    checked = request(endpoint + "/check", "POST", {})
                                    assert detail["expected_test_count"] == expected, (w8_id, detail)
                                    assert checked["passed"] and f"Acceptance: {expected}/{expected}" in checked["summary"], (w8_id, checked)
                                    cli_checked = w5_cli("check", str(workspace))
                                    assert cli_checked.returncode == 0 and f"Acceptance: {expected}/{expected}" in cli_checked.stdout, (w8_id, cli_checked.stdout)
                                    assert states()[w8_id] == "PASSED", (w8_id, states())
                                    assert (workspace / ".cppapplab/evidence.txt").is_file(), w8_id
                                    if w8_id == "w8.http-server":
                                        built = request(endpoint + "/app-build", "POST", {})
                                        assert built["success"], (w8_id, built)
                                        app = workspace / ".cppapplab/application/learner_app.exe"
                                        assert app.is_file(), (w8_id, app)
                                        service = request(endpoint + "/service/start", "POST", {})
                                        assert service["state"] == "RUNNING" and service["port"] > 0, service
                                        with track_native_listener(service["port"], app) as assert_closed:
                                            same = request(endpoint + "/service/start", "POST", {})
                                            assert same["state"] == "RUNNING" and same["port"] == service["port"], same

                                            def exchange(method, target, body=None):
                                                import http.client
                                                connection = http.client.HTTPConnection("127.0.0.1", service["port"], timeout=5)
                                                try:
                                                    connection.request(method, target, body=body,
                                                                       headers={"Connection": "close"})
                                                    response = connection.getresponse()
                                                    return response.status, dict((k.lower(), v) for k, v in response.getheaders()), response.read()
                                                finally:
                                                    connection.close()

                                            status, headers, payload = exchange("GET", "/hello")
                                            assert status == 200 and payload == b"Hello from C++ HTTP Server!\n", (status, headers, payload)
                                            status, headers, payload = exchange("GET", "/health")
                                            assert status == 200 and json.loads(payload) == {"status": "ok"}, (status, headers, payload)
                                            message = b"R1 actual learner HTTP echo"
                                            status, headers, payload = exchange("POST", "/echo", message)
                                            assert status == 200 and payload == message, (status, headers, payload)
                                            # D5 router defines GET only for /hello; HEAD must not
                                            # silently succeed. Do not invent a new route contract.
                                            status, headers, _ = exchange("HEAD", "/hello")
                                            assert status == 405 and headers.get("allow") == "GET", (status, headers)
                                            status, headers, payload = exchange("GET", "/echo")
                                            assert status == 405 and headers.get("allow") == "POST", (status, headers, payload)
                                            status, headers, payload = exchange("GET", "/__r1_missing_7a0e9d__.txt")
                                            assert status == 404, (status, headers, payload)
                                            stopped = request(endpoint + "/service/stop", "POST", {})
                                            assert stopped["state"] == "STOPPED", stopped
                                            assert_closed()
                                        waiting = request(endpoint + "/service/start", "POST", {})
                                        assert waiting["state"] == "RUNNING", waiting
                                        with track_native_listener(waiting["port"], app) as assert_closed:
                                            stop(proc)
                                            proc = None
                                            assert_closed()
                                        proc, _ = start(log, expected_native_count=20)
                                        token = request("/api/v1/session")["csrf_token"]
                                        assert states()[w8_id] == "PASSED", states()
                                        assert request(f"/api/v1/tasks/{w8_id}/start", "POST", {})["resumed"]
                                        print(f"[PASS] R1 {profile} W8 actual HTTP GET/POST/HEAD method rejection, 404/405, Job stop/root exit and resume.", flush=True)
                                    print(f"[PASS] R1 {profile} {w8_id} extracted EXE/CLI/Web: starter FAIL, reference {expected}/{expected}, evidence and prerequisite progression.", flush=True)
                                stop(proc)
                                proc = None
                                # All five candidate switches are still enabled during this restart.
                                proc, _ = start(log, expected_native_count=20)
                                token = request("/api/v1/session")["csrf_token"]
                                assert all(states()[w8_id] == "PASSED" for w8_id in w8_tasks), states()
                                for w8_id in w8_tasks:
                                    resumed = request(f"/api/v1/tasks/{w8_id}/start", "POST", {})
                                    assert resumed["resumed"] and resumed["workspace_ready"], (w8_id, resumed)
                                router_endpoint = "/api/v1/workspaces/w8.router"
                                relative = "src/main.cpp"
                                original = (package / "labs/w8/router/reference" / relative).read_text(encoding="utf-8")
                                saved = request(router_endpoint + "/files/" + relative, "PUT",
                                                {"content": original + "\n// R1 W8 Router stale acceptance probe\n"})
                                assert saved["saved"], saved
                                assert states()["w8.router"] == "STALE", states()
                                checked = request(router_endpoint + "/check", "POST", {})
                                assert checked["passed"] and "Acceptance: 43/43" in checked["summary"], checked
                                assert states()["w8.router"] == "PASSED", states()
                                assert all(states()[w8_id] == "PASSED" for w8_id in w8_tasks), states()
                                assert states()["w9.http-chunked"] == "LINUX/WSL2 REQUIRED", states()
                                print(f"[PASS] R1 {profile} all 11 W8 lessons restart/resume, Router stale/recheck, W9 remains gated.", flush=True)
                                stop(proc)
                                proc = None
                                if os.environ.get("CPPAPPLAB_CI_NATIVE_R1_W9") == "1":
                                    env["CPPAPPLAB_NATIVE_R1_W9_CANDIDATE"] = "1"
                                    proc, _ = start(log, expected_native_count=25)
                                    token = request("/api/v1/session")["csrf_token"]
                                    w9_tasks = {
                                        "w9.http-chunked": 35, "w9.request-target": 39,
                                        "w9.static-root": 34, "w9.http-hardening": 24,
                                        "w9.http-fuzzing": 21,
                                    }
                                    assert sum(w9_tasks.values()) == 153
                                    for w9_id, expected in w9_tasks.items():
                                        assert states()[w9_id] == "AVAILABLE", (w9_id, states())
                                        opened = request(f"/api/v1/tasks/{w9_id}/start", "POST", {})
                                        assert opened["workspace_ready"] and not opened["resumed"], (w9_id, opened)
                                        workspace = home / "cppapplab-work" / w9_id
                                        assert (workspace / ".cppapplab-workspace").is_file(), w9_id
                                        endpoint = f"/api/v1/workspaces/{w9_id}"
                                        detail = request(f"/api/v1/tasks/{w9_id}")
                                        assert detail["expected_test_count"] == expected, (w9_id, detail)
                                        reference = package / "labs" / "w9" / w9_id.split(".")[1] / "reference"
                                        starter = w5_cli("check", str(workspace))
                                        assert starter.returncode != 0 and "Result: FAIL" in starter.stdout, (w9_id, starter.stdout)
                                        assert states()[w9_id] == "NEEDS WORK", (w9_id, states())
                                        for relative in detail["source_files"]:
                                            source = reference / relative
                                            assert source.is_file(), (w9_id, relative, source)
                                            saved = request(endpoint + "/files/" + relative, "PUT",
                                                            {"content": source.read_text(encoding="utf-8")})
                                            assert saved["saved"], (w9_id, relative, saved)
                                        checked = request(endpoint + "/check", "POST", {})
                                        assert checked["passed"] and f"Acceptance: {expected}/{expected}" in checked["summary"], (w9_id, checked)
                                        cli_checked = w5_cli("check", str(workspace))
                                        assert cli_checked.returncode == 0 and f"Acceptance: {expected}/{expected}" in cli_checked.stdout, (w9_id, cli_checked.stdout)
                                        assert states()[w9_id] == "PASSED", (w9_id, states())
                                        assert (workspace / ".cppapplab/evidence.txt").is_file(), w9_id
                                        print(f"[PASS] R1 {profile} {w9_id} extracted EXE/CLI/Web: starter FAIL, reference {expected}/{expected}, evidence and prerequisite progression.", flush=True)
                                    stop(proc)
                                    proc = None
                                    proc, _ = start(log, expected_native_count=25)
                                    token = request("/api/v1/session")["csrf_token"]
                                    assert all(states()[w9_id] == "PASSED" for w9_id in w9_tasks), states()
                                    for w9_id in w9_tasks:
                                        resumed = request(f"/api/v1/tasks/{w9_id}/start", "POST", {})
                                        assert resumed["resumed"] and resumed["workspace_ready"], (w9_id, resumed)
                                    endpoint = "/api/v1/workspaces/w9.http-fuzzing"
                                    relative = "src/admission_invariants.cpp"
                                    original = (package / "labs/w9/http-fuzzing/reference" / relative).read_text(encoding="utf-8")
                                    saved = request(endpoint + "/files/" + relative, "PUT",
                                                    {"content": original + "\n// R1 W9 stale acceptance probe\n"})
                                    assert saved["saved"], saved
                                    assert states()["w9.http-fuzzing"] == "STALE", states()
                                    checked = request(endpoint + "/check", "POST", {})
                                    assert checked["passed"] and "Acceptance: 21/21" in checked["summary"], checked
                                    assert all(states()[w9_id] == "PASSED" for w9_id in w9_tasks), states()
                                    assert all(states()[w8_id] == "PASSED" for w8_id in w8_tasks), states()
                                    print(f"[PASS] R1 {profile} all five W9 lessons restart/resume, fuzzing stale/recheck; 25-task candidate exercised.", flush=True)
                                    stop(proc)
                                    proc = None
                                    del env["CPPAPPLAB_NATIVE_R1_W9_CANDIDATE"]
                                del env["CPPAPPLAB_NATIVE_R1_W8_FOUNDATION_CANDIDATE"]
                                del env["CPPAPPLAB_NATIVE_R1_W7_CHAT_CANDIDATE"]
                            del env["CPPAPPLAB_NATIVE_R1_W7_ECHO_CANDIDATE"]
                            print(f"[PASS] R1 {profile} W7 Echo extracted candidate: starter/reference 32/32; real learner CLI loopback; Web Job start/echo/stop/root exit; restart/resume/stale.", flush=True)
                        del env["CPPAPPLAB_NATIVE_R1_W6_CANDIDATE"]
                        print(f"[PASS] R1 {profile} W6 extracted EXE/Web/CLI candidate: 34/34; starter FAIL, application demo, restart/resume/stale.", flush=True)
                    del env["CPPAPPLAB_NATIVE_R1_W5_CANDIDATE"]
                    del env["CPPAPPLAB_NATIVE_R1_DIAGNOSTIC_GATE"]
                    proc, _ = start(log, expected_native_count=25)
                    token = request("/api/v1/session")["csrf_token"]
                    default_catalog = request("/api/v1/tasks")["tasks"]
                    assert len(default_catalog) == 25, len(default_catalog)
                    assert all(task["execution_available"] for task in default_catalog), default_catalog
                    assert request("/api/v1/health")["native_course_count"] == 25
                    assert all(state != "LINUX/WSL2 REQUIRED" for state in states().values()), states()
                    final_workspace = home / "cppapplab-work" / "w9.http-fuzzing"
                    final_cli_check = w5_cli("check", str(final_workspace))
                    assert final_cli_check.returncode == 0 and "Acceptance: 21/21" in final_cli_check.stdout, final_cli_check.stdout
                    resumed_final = request("/api/v1/tasks/w9.http-fuzzing/start", "POST", {})
                    assert resumed_final["resumed"] and resumed_final["workspace_ready"], resumed_final
                    print(f"[PASS] R1 {profile} formal Windows default gate 25/25: CLI and Web expose all lessons without diagnostic environment; W9 21/21, resume passed.", flush=True)

            except BaseException:
                log.flush()
                print(log_path.read_text(encoding="utf-8", errors="replace"), file=sys.stderr)
                raise
            finally:
                if proc is not None:
                    stop(proc)



def verify_lean_archive_dedup() -> None:
    with tempfile.TemporaryDirectory(prefix="cppapplab-lean-dedup-") as tmp:
        root = Path(tmp)
        source = root / "provenance.md"
        source.write_bytes(b"identical provenance bytes")
        archive_path = root / "dedup.zip"
        archive = Archive(archive_path)
        add_verified_file(archive, "docs/COURSE_CONTENT_PROVENANCE.md", source, root)
        add_verified_file(archive, "docs/COURSE_CONTENT_PROVENANCE.md", source, root)
        add_verified_bytes(archive, "docs/COURSE_CONTENT_PROVENANCE.md",
                           b"identical provenance bytes")
        try:
            add_verified_bytes(archive, "docs/COURSE_CONTENT_PROVENANCE.md",
                               b"different content must never overwrite")
        except RuntimeError as error:
            assert "Conflicting duplicate archive entry" in str(error)
        else:
            raise AssertionError("Conflicting duplicate content was accepted")
        archive.finish({"status": "unit-test"})
        with zipfile.ZipFile(archive_path) as result:
            names = result.namelist()
            assert names.count("docs/COURSE_CONTENT_PROVENANCE.md") == 1
            assert result.read("docs/COURSE_CONTENT_PROVENANCE.md") == b"identical provenance bytes"
    print("[PASS] Lean archive dedup: identical file reused; conflicting bytes rejected.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--external-prefix", type=Path)
    parser.add_argument("--external-python", type=Path)
    args = parser.parse_args()
    if (args.external_prefix is None) != (args.external_python is None):
        parser.error("Specify both external paths or neither.")
    verify_lean_archive_dedup()
    verify(args.archive.resolve(), args.external_prefix, args.external_python)

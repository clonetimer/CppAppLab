"""Native acceptance for S12–14. Run the real CMake, CTest and package recipes."""
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web/server"))
import qt_build
import qt_deploy


def verify(stage, answers, failure=""):
    result = qt_build.verify(stage, answers)
    evidence = result.pop("archive", None)
    result.pop("png", None)
    if failure:
        assert not result["ok"] and f"[FAIL] {failure}:" in result["log"], result
        assert not evidence
        print(f"[PASS] S{stage} detected {failure}", flush=True)
    else:
        assert result["ok"], result
        if stage >= 13:
            assert evidence
            folder = ROOT / "build" / "delivery"
            folder.mkdir(parents=True, exist_ok=True)
            name = qt_deploy.archive_name("TaskBook" if stage == 13 else "ReadLog")
            (folder / name).write_bytes(evidence)
        print(result["log"][-1024:], flush=True)
        print(f"[PASS] S{stage} local build and contracts", flush=True)


def check_cli_regression():
    # Repeat the exercise from S12: keep the error text but return success.
    core = qt_build.core()
    assert core["src/main.cpp"].count("return 2;") == 1
    core["src/main.cpp"] = core["src/main.cpp"].replace("return 2;", "return 0;")
    with patch.object(qt_build, "core", return_value=core):
        result = qt_build.verify(12, qt_build.solution(12))
    assert not result["ok"] and "cli.blank expected exit code 2, got 0" in result["log"], result["log"]
    print("[PASS] S12 cli.blank caught an incorrect success exit code", flush=True)


if __name__ == "__main__":
    for n in (12, 13, 14):
        verify(n, qt_build.solution(n))
    check_cli_regression()
    for n in (12, 13, 14):
        for key, choices in qt_build.OPTIONS[n].items():
            verify(n, dict(qt_build.solution(n), **{key: choices[1]}), key)

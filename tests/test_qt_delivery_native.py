"""Native acceptance for S12–14. Run the real CMake, CTest and package recipes."""
from pathlib import Path
import sys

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


if __name__ == "__main__":
    for n in (12, 13, 14):
        verify(n, qt_build.solution(n))
    for n in (12, 13, 14):
        for key, choices in qt_build.OPTIONS[n].items():
            verify(n, dict(qt_build.solution(n), **{key: choices[1]}), key)

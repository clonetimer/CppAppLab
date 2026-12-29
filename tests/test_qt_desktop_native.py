"""Exercise each defective Qt implementation with the native compiler and CTest."""
import base64
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web/server"))
import qt_build


def main():
    out = ROOT / "build" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    for stage in range(5, 12):
        options = qt_build.OPTIONS[stage]
        valid = qt_build.correct(options)
        passed = qt_build.verify(stage, valid)
        assert passed["ok"], passed
        (out / f"S{stage}-native.png").write_bytes(base64.b64decode(passed["png"], validate=True))
        print(f"[PASS] S{stage} desktop and prior contracts", flush=True)
        for key, choices in options.items():
            failed = qt_build.verify(stage, dict(valid, **{key: choices[1]}))
            assert not failed["ok"] and f"[FAIL] {key}:" in failed["log"], (stage, key, failed)
            print(f"[PASS] S{stage} detected {key}", flush=True)


if __name__ == "__main__":
    main()

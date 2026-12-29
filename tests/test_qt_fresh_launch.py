"""Exercise the two learner archives on a separate runner without installing a compiler or Qt."""
from pathlib import Path
import os
import subprocess
import tarfile
import tempfile
import zipfile

WIN = os.name == "nt"


def launch(app, entry, proof):
    archives = list(Path("incoming").glob(app + "-*" + (".zip" if WIN else ".tar.gz")))
    assert len(archives) == 1, archives
    with tempfile.TemporaryDirectory(prefix="App test ") as temp:
        outer = Path(temp) / "New installation"
        outer.mkdir()
        if WIN:
            with zipfile.ZipFile(archives[0]) as archive:
                assert archive.testzip() is None
                archive.extractall(outer)
        else:
            with tarfile.open(archives[0]) as archive:
                archive.extractall(outer, filter="data")
        folder = outer / app
        base = folder if WIN else folder / "bin"
        exe = folder / (entry + (".exe" if WIN else ""))
        assert exe.is_file() and (base / "qt.conf").is_file()
        for file in folder.rglob("*"):
            assert file.suffix not in (".ini", ".sqlite", ".log", ".cpp", ".hpp", ".py"), file
            assert not file.name.startswith(("test_", "desktop_test", "todo_previous")), file
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "HOME", "WINDIR", "SYSTEMROOT", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "TEMP", "TMP", "LANG"}}
        env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32") if WIN else "/usr/bin:/bin"
        if not WIN:
            deps = subprocess.check_output(["ldd", str(base / entry)], text=True,
                                           env=dict(env, LD_LIBRARY_PATH=str(base / "lib")))
            assert "not found" not in deps
            for module in ("Core", "Widgets", "Sql"):
                assert f"libQt6{module}.so.6 => {base}/lib/" in deps, deps
        else:
            assert (base / "Qt6Widgets.dll").is_file()
        for platform in ("offscreen", "windows" if WIN else "xcb"):
            prefix = ["xvfb-run", "-a"] if platform == "xcb" else []
            result = subprocess.run([*prefix, str(exe), "--self-test"], cwd=temp,
                                    env=dict(env, QT_QPA_PLATFORM=platform), timeout=45, capture_output=True)
            assert result.returncode == 0 and proof.encode() in result.stdout, result
            print(f"[PASS] fresh {app} {platform}: {proof}", flush=True)


if __name__ == "__main__":
    launch("TaskBook", "todo_desktop", "TASKBOOK_OK v2")
    launch("ReadLog", "readlog", "READLOG_OK")

"""Windows launcher invariants that do not require a Windows host or network."""
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "web/server"))
import qt_build
import s2_git

WINDOWS = ROOT / "packaging/windows"
LAUNCHER = runpy.run_path(str(WINDOWS / "start-native.py"))


class PrivateToolsTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="private SDK ")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.prefix = self.root / "toolchain"
        self.git = self.prefix / "mingit/cmd/git.exe"
        for path in (self.git, self.root / "host/git.exe", self.prefix / "bin/git.exe"):
            path.parent.mkdir(exist_ok=True, parents=True)
            path.touch(mode=0o755)
        for scope in (patch.dict(os.environ, PATH=str(self.root / "host")),
                      patch.object(s2_git, "_HOST_GIT", None),
                      patch.object(s2_git, "_PRIVATE_GIT", None)):
            scope.start()
            self.addCleanup(scope.stop)
        LAUNCHER["restrict_tool_path"](self.prefix, self.root / "Windows", online=True)

    def test_online_git_never_uses_host_or_toolchain_path(self):
        self.assertEqual(s2_git._windows_git(), self.git)
        self.assertNotIn(str(self.git.parent), os.environ["PATH"].split(os.pathsep))
        self.git.unlink()
        self.assertIsNone(s2_git._windows_git())

    def test_online_requires_matching_private_tools_and_qt(self):
        check = LAUNCHER["check_online_tools"]
        web = Mock()
        for name in ("bin/Qt6Widgets.dll", "bin/Qt6Sql.dll", "bin/objdump.exe",
                     "lib/cmake/Qt6/Qt6Config.cmake", "lib/cmake/GTest/GTestConfig.cmake"):
            path = self.prefix / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.touch()
        (self.root / "package-manifest.json").write_text(json.dumps(dict(source_commit="a" * 40)))
        ready = self.prefix / ".ready"
        ready.write_text("a" * 40 + "\n")
        check(self.root, web)
        ready.write_text("b" * 40)
        with self.assertRaisesRegex(RuntimeError, "版本"):
            check(self.root, web)
        (self.prefix / "bin/Qt6Sql.dll").unlink()
        with self.assertRaisesRegex(RuntimeError, "Qt6Sql"):
            check(self.root, web)

    def test_private_probe_uses_s7_and_surfaces_failed_checks(self):
        verify = LAUNCHER["verify_software_tools"]
        with patch("subprocess.run") as run, patch.object(qt_build, "verify") as qt:
            qt.return_value = dict(ok=True)
            verify(self.prefix)
            self.assertEqual(run.call_args.args[0], [str(self.git), "init", "-q", "-b", "main"])
            self.assertEqual(run.call_args.kwargs["env"]["GIT_CONFIG_NOSYSTEM"], "1")
            qt.assert_called_once_with(7, qt_build.solution(7))
            qt.return_value = dict(ok=False, message="Qt error", log="missing QSQLITE")
            with self.assertRaisesRegex(RuntimeError, "missing QSQLITE"):
                verify(self.prefix)

    def test_bootstrap_matches_verified_embedded_python_archive(self):
        build = runpy.run_path(str(ROOT / "scripts/package_windows_native.py"))
        launcher = (WINDOWS / "launcher.cpp").read_text(encoding="utf-8")
        self.assertIn(build["PYTHON_URL"], launcher)
        self.assertIn(build["PYTHON_SHA256"], launcher)
        self.assertLess(launcher.index(build["PYTHON_SHA256"]), launcher.index("ExtractToDirectory"))


if __name__ == "__main__":
    unittest.main()

"""S2 only commits the course project, even inside a configured developer checkout."""
from __future__ import annotations

from io import BytesIO
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import s2_git


PROJECT = {
    "requirements.md": "# 个人任务管理器\n\n我想添加任务。\n",
    "CMakeLists.txt": "cmake_minimum_required(VERSION 3.16)\n",
    "include/task.hpp": "#pragma once\n",
    "src/task.cpp": '#include "task.hpp"\n',
    "src/main.cpp": "int main() { return 0; }\n",
    ".gitignore": "/build/\n",
}


class GitLabTests(unittest.TestCase):
    def test_launcher_remembers_only_git_without_extending_private_path(self):
        launcher = Path(__file__).resolve().parents[3] / "packaging/windows/start-native.py"
        restrict = runpy.run_path(str(launcher))["restrict_tool_path"]
        with tempfile.TemporaryDirectory() as scratch, patch.object(s2_git, "_HOST_GIT", None):
            root = Path(scratch).resolve()
            tools, system = root / "toolchain", root / "Windows"
            custom = root / "学员 Tools" / "git.exe"
            private = tools / "bin/git.exe"
            fallback = root / "Git/cmd/git.exe"
            for path in (custom, fallback):
                path.parent.mkdir(parents=True)
                path.touch(mode=0o755)
            with patch.dict(os.environ, {"PATH": f'"{custom.parent}"', "ProgramFiles": str(root)}), \
                    patch.object(subprocess, "Popen") as spawn:
                before = dict(os.environ)
                restrict(tools, system)
                expected = os.pathsep.join(map(str, (tools / "bin", system / "System32", system)))
                self.assertEqual(dict(os.environ), {**before, "PATH": expected})
                self.assertEqual(s2_git._windows_git(), custom)
                private.parent.mkdir(parents=True)
                private.touch(mode=0o755)
                self.assertEqual(s2_git._windows_git(), private)
                private.unlink()
                custom.unlink()
                self.assertEqual(s2_git._windows_git(), fallback)
                spawn.assert_not_called()

    def test_windows_git_ignores_current_and_relative_directories(self):
        with tempfile.TemporaryDirectory() as scratch, patch.object(s2_git, "_HOST_GIT", None):
            root = Path(scratch).resolve()
            (root / "git.exe").touch(mode=0o755)
            (root / "bin").mkdir()
            (root / "bin/git.exe").touch(mode=0o755)
            entries = ["", ".", "bin", str(root), str(root / "bin/..")]
            settings = {"PATH": os.pathsep.join(entries), "ProgramFiles": "",
                        "ProgramW6432": "", "LOCALAPPDATA": ""}
            old = Path.cwd()
            try:
                os.chdir(root)
                with patch.dict(os.environ, settings), patch.object(Path, "is_file") as probe:
                    s2_git.remember_windows_git()
                    self.assertIsNone(s2_git._HOST_GIT)
                    self.assertIsNone(s2_git._windows_git())
                    probe.assert_not_called()
            finally:
                os.chdir(old)

    def test_order_and_fixed_project_checked_before_launch(self):
        steps = s2_git.SOLUTION.splitlines()
        swapped = steps.copy()
        swapped[4], swapped[5] = swapped[5], swapped[4]
        with patch.object(subprocess, "run") as run:
            for value in ("", "\n".join(swapped), "git clone https://example.invalid",
                          s2_git.SOLUTION + "\ngit clean", steps, None):
                with self.subTest(value=value):
                    result = s2_git.verify({"git": value}, PROJECT)
                    self.assertFalse(result["ok"])
                    self.assertFalse(result["archive"])
                    self.assertTrue(result["message"])
            for key in ("../escape", ".git/config", ".git/hooks/pre-commit", ".gitattributes"):
                self.assertFalse(s2_git.verify({"git": s2_git.SOLUTION}, {**PROJECT, key: "x"})["ok"])
            run.assert_not_called()

    def test_missing_tool_and_timeout_are_actionable(self):
        with patch.object(s2_git, "_git", return_value=None):
            result = s2_git.verify({"git": s2_git.SOLUTION}, PROJECT)
            self.assertFalse(result["ok"])
            self.assertIn("Git", result["message"])
        with patch.object(s2_git, "_git", return_value=Path("git")), patch.object(
                subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 10)):
            result = s2_git.verify({"git": s2_git.SOLUTION}, PROJECT)
            self.assertFalse(result["ok"])
            self.assertIn("超时", result["message"])
            self.assertFalse(result["archive"])

    @unittest.skipUnless(shutil.which("git"), "Git required for a real repository")
    def test_exported_repository_has_the_expected_history_without_host_configuration(self):
        with tempfile.TemporaryDirectory(prefix="s2-git-test-") as scratch:
            root = Path(scratch)
            home = root / "学员 Home"
            home.mkdir()
            config = home / ".gitconfig"
            config.write_text("[commit]\n  gpgSign = true\n[user]\n  name = PrivateDeveloper\n",
                              encoding="utf-8")
            foreign = home / "other-repository"
            foreign.mkdir()
            with patch.dict(os.environ, {
                "HOME": str(home), "USERPROFILE": str(home), "GIT_CONFIG_GLOBAL": str(config),
                "GIT_DIR": str(foreign), "GIT_WORK_TREE": str(home), "GIT_AUTHOR_NAME": "PrivateDeveloper",
                "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "commit.gpgsign", "GIT_CONFIG_VALUE_0": "true",
            }):
                result = s2_git.verify({"git": s2_git.SOLUTION.replace("\n", "\r\n")}, PROJECT)
            self.assertTrue(result["ok"], (result["message"], result["log"]))
            self.assertIn("Revert", result["log"])
            self.assertIn("git log --oneline --graph --all", result["log"])
            self.assertFalse(list(foreign.iterdir()))
            self.assertNotIn(str(home), result["log"])
            with zipfile.ZipFile(BytesIO(result["archive"])) as archive:
                self.assertIsNone(archive.testzip())
                self.assertTrue(all(name.startswith("todo/") and "hooks/" not in name
                                    and "logs/" not in name for name in archive.namelist()))
                archive.extractall(home)
            project = home / "todo"
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, HOME=str(home))

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=project, env=env, timeout=15,
                                               encoding="utf-8").strip()

            self.assertEqual(git("status", "--porcelain"), "")
            self.assertEqual(git("branch", "--show-current"), "main")
            self.assertEqual(git("rev-list", "--count", "--all"), "4")
            self.assertEqual(git("rev-parse", "HEAD^{tree}"), git("rev-parse", "HEAD~2^{tree}"))
            self.assertEqual(git("rev-parse", "HEAD~1^2"), git("rev-parse", "feature/demo"))
            self.assertEqual(git("ls-tree", "--name-only", "feature/demo", "demo.txt"), "demo.txt")
            self.assertFalse((project / "demo.txt").exists())
            self.assertNotIn("PrivateDeveloper", git("log", "--all", "--format=%an %cn"))
            self.assertEqual(git("remote"), "")
            git("fsck", "--full")
            for name, source in PROJECT.items():
                self.assertEqual((project / name).read_bytes(), source.encode("utf-8"))

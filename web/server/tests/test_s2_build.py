"""Unit and native build checks for the S2 four-file task project."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import s2_build as build


GOOD = {
    "cmake": "add_executable(todo src/main.cpp src/task.cpp)",
    "header": "bool valid_title(const std::string& title);",
    "logic": r'return title.find_first_not_of(" \t") != std::string::npos;',
    "main": "if (!valid_title(title)) {",
}
HAS_COMPILER = bool(shutil.which("g++"))
HAS_CMAKE = HAS_COMPILER and shutil.which("cmake") and (os.name != "nt" or shutil.which("ninja"))


class ProjectBuildTests(unittest.TestCase):
    def test_only_render_fixed_lines_and_normalize_token_spacing(self):
        files = build.sources(GOOD)
        self.assertEqual(set(files), {"CMakeLists.txt", "include/task.hpp", "src/main.cpp", "src/task.cpp"})
        self.assertTrue(all("__LINE__" not in source for source in files.values()))
        self.assertEqual(files, build.sources(dict(GOOD, header=" bool valid_title (const std::string &title) ;")))
        self.assertEqual(files, build.sources(dict(GOOD, cmake="add_executable ( todo  src/main.cpp src/task.cpp )")))
        with patch.object(build, "_run") as run:
            for invalid in [None, [], {}, dict(GOOD, logic=None), dict(GOOD, main="x" * 257),
                            dict(GOOD, cmake=GOOD["cmake"] + "\ninclude(extra)"),
                            dict(GOOD, cmake="add_executable(todo ../main.cpp src/task.cpp)"),
                            dict(GOOD, header=GOOD["header"] + "\n"), dict(GOOD, logic='return true;'),
                            dict(GOOD, logic=GOOD["logic"].replace(" ", ""))]:
                with self.subTest(invalid=invalid):
                    with self.assertRaises(ValueError):
                        build.sources(invalid)
                    self.assertFalse(build.verify(invalid)["ok"])
            run.assert_not_called()

    def test_missing_tools_are_reported(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(shutil, "which", return_value=None):
            result = build.verify(GOOD)
        self.assertFalse(result["ok"])
        self.assertIn("cmake", result["message"])

    def test_subprocess_output_limit_and_deadline(self):
        with tempfile.TemporaryDirectory() as work:
            log = []
            code, stdout, stderr = build._run(
                [sys.executable, "-I", "-c", 'print("x" * 20000)'], Path(work), dict(os.environ), 15, log)
            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            self.assertLess(len(stdout), 4200)
            self.assertIn("[…]", stdout)
            with self.assertRaises(subprocess.TimeoutExpired):
                build._run([sys.executable, "-I", "-c", "import time; time.sleep(30)"],
                           Path(work), dict(os.environ), 1, log)

    @unittest.skipUnless(HAS_COMPILER, "requires native g++")
    def test_actual_two_translation_units_without_cmake(self):
        with tempfile.TemporaryDirectory(prefix="S2 sources ") as folder:
            work = Path(folder)
            for name, content in build.sources(GOOD).items():
                target = work / name
                target.parent.mkdir(exist_ok=True)
                target.write_text(content, encoding="utf-8")
            binary = work / ("todo.exe" if os.name == "nt" else "todo")
            subprocess.run(["g++", "-std=c++17", "-Iinclude", "src/main.cpp", "src/task.cpp",
                            "-o", str(binary)], cwd=work, check=True, timeout=60)
            for args, expected in [(["Call home"], (0, "Added: Call home\n", "")),
                                   ([""], (2, "", "Invalid title\n")),
                                   ([" \t "], (2, "", "Invalid title\n")), ([], (2, "", "Invalid title\n"))]:
                run = subprocess.run([str(binary), *args], cwd=work, text=True, capture_output=True, timeout=10)
                self.assertEqual((run.returncode, run.stdout, run.stderr), expected)

    @unittest.skipUnless(HAS_CMAKE, "requires CMake and a native toolchain")
    def test_real_cmake_fresh_build_and_failures(self):
        for field, hint in [("cmake", "链接"), ("header", "声明"), ("logic", "空白标题"), ("main", "普通标题")]:
            with self.subTest(field=field):
                report = build.verify(dict(GOOD, **{field: build.OPTIONS[field][1]}))
                self.assertFalse(report["ok"], report)
                self.assertIn(hint, report["message"], report)
                self.assertIn("--build", report["log"])
        report = build.verify(GOOD)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["log"].count("[PASS]"), 3, report)


if __name__ == "__main__":
    unittest.main()

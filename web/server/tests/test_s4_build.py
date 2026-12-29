"""Native S4 exercise tests. No third-party test framework or display required."""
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
import s2_build
import s3_design
import s4_build


S2 = s2_build.sources({key: choices[0] for key, choices in s2_build.OPTIONS.items()})
BASE = {"src/task.cpp": S2["src/task.cpp"], "include/task.hpp": S2["include/task.hpp"],
        "include/task_design.hpp": s3_design.HEADER}
GOOD = {key: choices[0] for key, choices in s4_build.OPTIONS.items()}
HAS_COMPILER = bool(shutil.which("g++"))
HAS_CMAKE = HAS_COMPILER and shutil.which("cmake") and (os.name != "nt" or shutil.which("ninja"))


class S4BuildTests(unittest.TestCase):
    def test_fixed_files_and_input_validation_before_launch(self):
        updates = s4_build.files(GOOD)
        self.assertEqual(set(updates), {"CMakeLists.txt", "src/main.cpp", "src/task_service.cpp",
                                        "tests/task_service_test.cpp"})
        self.assertFalse(set(BASE).intersection(updates))
        self.assertNotIn("GTest", updates["CMakeLists.txt"])
        self.assertEqual(set(GOOD), {"guard", "dispatch", "result", "append"})
        self.assertEqual(updates, s4_build.files(dict(GOOD, append=" titles_.push_back ( title ); ")))
        with patch.object(s2_build, "_run") as runner:
            for key in GOOD:
                self.assertEqual(s4_build.TEMPLATE.count(f"__{key}__"), 1)
                self.assertNotIn(f"__{key}__", updates["src/task_service.cpp"])
                for invalid in ("", None, "x" * 321, GOOD[key] + "\nreturn false;"):
                    with self.subTest(key=key, invalid=invalid):
                        result = s4_build.verify(dict(GOOD, **{key: invalid}), BASE)
                        self.assertFalse(result["ok"])
                        self.assertTrue(result["message"])
            for bad in [None, {}, dict(GOOD, extra=""), dict(GOOD, guard="return;")]:
                with self.assertRaises(ValueError):
                    s4_build.files(bad)
            for bad in [None, {}, dict(BASE, **{"../test.cpp": ""}),
                        dict(BASE, **{"src/task.cpp": "int x;"}),
                        dict(BASE, **{"include/task_design.hpp": "#pragma once"})]:
                self.assertFalse(s4_build.verify(GOOD, bad)["ok"])
            runner.assert_not_called()

    @unittest.skipUnless(HAS_COMPILER, "requires native g++")
    def test_real_service_contracts_and_cli_without_cmake(self):
        with tempfile.TemporaryDirectory(prefix="S4 project ") as folder:
            root = Path(folder)
            compiler = ["g++", "-std=c++17", "-Iinclude", "-Wall", "-Wextra", "-pedantic-errors"]
            if os.name == "nt" and os.environ.get("CPPAPPLAB_NATIVE_SYSROOT"):
                prefix = Path(os.environ["CPPAPPLAB_NATIVE_SYSROOT"])
                compiler[0] = str(prefix / "bin/g++.exe")
                compiler.append("--sysroot=" + prefix.as_posix())
            suffix = ".exe" if os.name == "nt" else ""
            probe = root / ("task_service_test" + suffix)
            cli = root / ("todo" + suffix)
            for name, content in {**BASE, **s4_build.files(GOOD)}.items():
                target = root / name
                target.parent.mkdir(exist_ok=True)
                target.write_text(content, encoding="utf-8")

            def compile_step(*args):
                subprocess.run([*compiler, *args], cwd=root, check=True, timeout=60)

            def run_step(*args):
                return subprocess.run(args, cwd=root, text=True, capture_output=True, timeout=10)

            compile_step("-c", "src/task.cpp", "src/main.cpp", "tests/task_service_test.cpp")
            for field in [None, *GOOD]:
                with self.subTest(field=field):
                    answers = dict(GOOD)
                    if field:
                        answers[field] = s4_build.OPTIONS[field][1]
                    implementation = s4_build.files(answers)["src/task_service.cpp"]
                    (root / "src/task_service.cpp").write_text(implementation, encoding="utf-8")
                    compile_step("-c", "src/task_service.cpp")
                    compile_step("task.o", "task_service.o", "task_service_test.o", "-o", str(probe))
                    execution = run_step(str(probe))
                    if field:
                        self.assertEqual(execution.returncode, 1)
                        self.assertIn(f"[FAIL] {field}:", execution.stderr)
                    else:
                        self.assertEqual(execution.returncode, 0, execution.stderr)
                        compile_step("task.o", "task_service.o", "main.o", "-o", str(cli))
                        for args, expected in [
                            (["Read"], (0, "Added: Read\n", "")),
                            ([" \t"], (2, "", "Invalid title\n")),
                            ([], (2, "", "Invalid title\n")),
                            (["--fail-save", "Read"], (3, "", "Storage error\n")),
                            (["--fail-save", "  "], (2, "", "Invalid title\n")),
                        ]:
                            run = run_step(str(cli), *args)
                            self.assertEqual((run.returncode, run.stdout, run.stderr), expected)

    @unittest.skipUnless(HAS_CMAKE, "requires native CMake and compiler")
    def test_clean_cmake_ctest_and_four_distinct_failures(self):
        for field, hint in [("guard", "空白"), ("dispatch", "注入"), ("result", "StorageError"), ("append", "顺序")]:
            with self.subTest(field=field):
                report = s4_build.verify(dict(GOOD, **{field: s4_build.OPTIONS[field][1]}), BASE)
                self.assertFalse(report["ok"], report)
                self.assertIn(hint, report["message"], report)
                self.assertIn(f"[FAIL] {field}:", report["log"], report)
        report = s4_build.verify(GOOD, BASE)
        self.assertTrue(report["ok"], report)
        self.assertIn("service.contracts", report["log"])
        self.assertIn("cli.add", report["log"])
        self.assertEqual(report["log"].count("[PASS]"), 5, report)


if __name__ == "__main__":
    unittest.main()

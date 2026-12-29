"""Offline S12–S14 tests. Native compilers and app launches belong to the OS matrix."""
from __future__ import annotations

import base64
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from itertools import product
from pathlib import Path
import re
import sqlite3
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qt_build
import qt_capstone
import qt_deploy
import qt_project
from software_track import TrackError

SLOTS = {
    12: ("matrix", "configure", "test"),
    13: ("app", "plugin", "data"),
    14: ("parse", "limit", "save"),
}
FILES = {12: ".github/workflows/ci.yml", 13: "cmake/install.cmake", 14: "src/readings.hpp"}
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


def readings(low, high):
    return dict(qt_build.solution(14), threshold=str(low),
                scenario=f"录入 {low} 和 {high}，重启后保留两条，超限 1 条。")


class DeliverySourceTests(unittest.TestCase):
    def test_each_choice_changes_only_the_exercise_file(self):
        for stage, slots in SLOTS.items():
            with self.subTest(stage=stage):
                fields = slots + (("threshold", "scenario") if stage == 14 else ())
                self.assertEqual(qt_build.fields(stage), fields)
                self.assertCountEqual(qt_build.solution(stage), fields)
                self.assertCountEqual(qt_build.TIPS[stage], slots)
                self.assertEqual(qt_build.filename(stage), FILES[stage])
                self.assertCountEqual(re.findall(r"__(\w+)__", qt_build.template(stage)), slots)
                baseline = qt_build.sources(stage, qt_build.solution(stage))
                del baseline[FILES[stage]]
                variants = set()
                for selection in product(*(qt_build.OPTIONS[stage][key] for key in slots)):
                    answers = dict(qt_build.solution(stage), **dict(zip(slots, selection)))
                    files = qt_build.sources(stage, answers)
                    code = files.pop(FILES[stage])
                    self.assertNotRegex(code, r"__\w+__")
                    variants.add(code)
                    self.assertEqual(files, baseline)
                self.assertEqual(len(variants), 8)

    def test_ci_and_package_keep_the_verified_taskbook_project(self):
        earlier = qt_build.sources(11, qt_build.solution(11))
        for stage in (12, 13):
            files = qt_build.sources(stage, qt_build.solution(stage))
            workflow = files[FILES[12]]
            self.assertIn("os: [windows-2025, ubuntu-22.04, ubuntu-24.04]", workflow)
            self.assertIn("runs-on: ${{ matrix.os }}", workflow)
            self.assertIn("cmake --build build --parallel 2", workflow)
            self.assertIn("ctest --test-dir build --output-on-failure --no-tests=error", workflow)
            for name in ("plugins/duplicates.cpp", "src/task_service.cpp", "tests/desktop_test.cpp"):
                self.assertEqual(files[name], earlier[name])
            self.assertIn("add_test(NAME cli.blank", files["CMakeLists.txt"])
            self.assertIn("Invalid title", files["tests/cli_blank.cmake"])
            self.assertIn(f"desktop.s{stage}", files["CMakeLists.txt"])
            self.assertEqual("tools/package.py" in files, stage == 13)
        self.assertIn("include(cmake/install.cmake)", files["CMakeLists.txt"])
        self.assertIn("TASKBOOK_RELEASE=1", files["CMakeLists.txt"])
        self.assertIn("TASKBOOK_RELEASE=2", files["CMakeLists.txt"])
        self.assertIn("tasks_title", files["src/desktop.cpp"])
        self.assertIn("--verify-v2", files["tools/package.py"])

    def test_unlisted_commands_and_incomplete_answers_never_reach_build_tools(self):
        with patch.object(qt_build, "_toolchain") as setup, patch.object(qt_build.s2_build, "_run") as run:
            for stage in SLOTS:
                good = qt_build.solution(stage)
                invalid = [None, {}, [], dict(good, other="unexpected")]
                for key in qt_build.fields(stage):
                    invalid.append({k: v for k, v in good.items() if k != key})
                for key in SLOTS[stage]:
                    line = good[key]
                    for text in (None, 1, "", line + " && echo extra", line + "\r", line + "\n#next",
                                 line + "\x00", "x" * 321, line + " #ignore", "${{ github.ref }}"):
                        invalid.append(dict(good, **{key: text}))
                    if stage in (12, 13):
                        invalid.append(dict(good, **{key: line.replace(" ", "  ", 1)}))
                for answers in invalid:
                    with self.subTest(stage=stage, answers=answers):
                        result = qt_build.verify(stage, answers)
                        self.assertFalse(result["ok"])
                        self.assertTrue(result["message"])
                        self.assertFalse(result["png"])
                        self.assertNotIn("archive", result)
            setup.assert_not_called()
            run.assert_not_called()

    def test_workflow_mistakes_return_specific_feedback_before_local_build(self):
        with patch.object(qt_build, "_toolchain") as setup:
            for field, (right, wrong) in qt_build.OPTIONS[12].items():
                result = qt_build.verify(12, dict(qt_build.solution(12), **{field: wrong}))
                self.assertFalse(result["ok"])
                self.assertIn(f"[FAIL] {field}:", result["log"])
                self.assertNotIn(right, result["log"])
            setup.assert_not_called()

    def test_only_the_scenario_numbers_enter_readlog_code(self):
        for threshold in (50, 80, 90):
            for high in (threshold + 1, 100):
                answers = readings(threshold, high)
                self.assertEqual(qt_build.scenario(answers), (threshold, high))
                clean = qt_build.sources(14, answers)
                marked = dict(answers, scenario="独立案例 ${{ marker }} " + answers["scenario"])
                other = qt_build.sources(14, marked)
                self.assertIn(marked["scenario"], other.pop("requirements.md"))
                del clean["requirements.md"]
                self.assertEqual(other, clean)
                self.assertIn(f"kThreshold = {threshold};", clean["src/threshold.hpp"])
                self.assertIn(f"kHigh = {high};", clean["src/threshold.hpp"])
                self.assertIn("kHigh", clean["tests/desktop_test.cpp"])
                self.assertIn("readings.contracts", clean["CMakeLists.txt"])
                self.assertNotIn("task_core", clean["CMakeLists.txt"])
                self.assertIn('PROGRAM = "readlog"', clean["tools/package.py"])
                self.assertNotIn("plugins/duplicates.cpp", clean)
                self.assertEqual(clean[FILES[12]], qt_build.render(12, qt_build.solution(12)))

    def test_reject_bad_scenarios_before_toolchain_discovery(self):
        bad = [readings(80, high) for high in (79, 80, 101, "-81", "+81", "81.5", "999999999999")]
        bad += [dict(readings(80, 81), threshold=value) for value in (None, 80, "", "60", "90", "80;")]
        bad += [dict(readings(80, 81), scenario=text) for text in (
            "", None, "验收" * 200, "80 81\n重启后保留两条，超限 1 条。",
            "输入 81 和 80，重启后保留两条，超限 1 条。",
            "输入 80 和 81，保留两条，超限 1 条。",
            "输入 80 和 81，重启后未保留两条，超限 1 条。",
            "输入 80 和 81，重启后保留 12 条，超限 1 条。",
            "输入 80 和 81，重启后保留两条，超限 -1 条。",
            "输入 80 和 81，重启后保留两条，超限 0.1 条。",
            "输入 80 和 81，重启后保留两条，超限 11 条。",
            "输入 80 和 81，重启后保留一条，超限 1 条。",
        )]
        with patch.object(qt_build, "_toolchain") as setup:
            for answers in bad:
                with self.subTest(answers=answers):
                    with self.assertRaises(ValueError):
                        qt_build.scenario(answers)
                    self.assertFalse(qt_build.verify(14, answers)["ok"])
            setup.assert_not_called()
        for pair in ((50.0, 51), (80, "81"), (90, 90), (80, 101), (77, 90)):
            with self.assertRaises(ValueError):
                qt_capstone.files(*pair)


class DeliveryVerificationTests(unittest.TestCase):
    def test_build_requires_current_ctest_results_and_a_bounded_package(self):
        def run(args, cwd, env, timeout, log):
            if args[0] == "ctest":
                self.assertIn("--no-tests=error", args)
                (cwd / "preview.png").write_bytes(base64.b64decode(PNG))
                return 0, output, ""
            if "-S" in args:
                (cwd / "build").mkdir()
                self.assertTrue((cwd / FILES[12]).is_file())
            if args[0] == sys.executable:
                self.assertEqual(args[1:], ["-I", "tools/package.py", "build"])
                self.assertIn(stage, (13, 14))
                if problem:
                    return 1, "", f"[FAIL] {problem}: packaging failed"
                if data is not None:
                    (cwd / "dist").mkdir()
                    name = qt_deploy.archive_name("TaskBook" if stage == 13 else "ReadLog")
                    (cwd / "dist" / name).write_bytes(data)
            return 0, "", ""

        tools = (["cmake", "-S", ".", "-B", "build"], "cmake", "ctest", {})
        with patch.object(qt_build, "_toolchain", return_value=tools), patch.object(
                qt_build.s2_build, "_run", run), patch.object(qt_build, "MAX_ARCHIVE", 32):
            for stage in SLOTS:
                required = (["readings.contracts", "desktop.s14"] if stage == 14 else
                            ["service.contracts", "cli.add", "cli.blank", f"desktop.s{stage}"])
                answers = qt_build.solution(stage)
                output, data, problem = " ".join(required), b"local package", None
                result = qt_build.verify(stage, answers)
                self.assertTrue(result["ok"], result)
                self.assertEqual(result.get("archive"), data if stage >= 13 else None)
                for missing in required:
                    output = " ".join(test for test in required if test != missing)
                    self.assertFalse(qt_build.verify(stage, answers)["ok"])
                if stage >= 13:
                    output = " ".join(required)
                    for data in (None, b"", b"x" * 33):
                        result = qt_build.verify(stage, answers)
                        self.assertFalse(result["ok"])
                        self.assertNotIn("archive", result)
                if stage == 13:
                    for problem in SLOTS[13]:
                        result = qt_build.verify(stage, answers)
                        self.assertFalse(result["ok"])
                        self.assertIn(qt_build.TIPS[13][problem][1], result["message"])
                        self.assertNotIn("archive", result)

    def test_archive_includes_only_the_install_tree_and_replaces_after_self_test(self):
        def install(build, root):
            root.mkdir(parents=True)
            (root / "app").write_bytes(b"installed")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            build, dist = root / "build", root / "dist"
            (build / ".git").mkdir(parents=True)
            (build / ".git/HEAD").write_text("private history")
            (build / "tasks.sqlite").write_bytes(b"private records")
            with redirect_stdout(StringIO()), patch.object(qt_deploy, "bundle", install), patch.object(
                    qt_deploy, "upgrade") as upgrade, patch.object(qt_deploy, "run_app") as launch:
                for app, marker in (("TaskBook", "TASKBOOK_OK v2"), ("ReadLog", "READLOG_OK")):
                    with patch.object(qt_deploy, "APP", app):
                        launch.return_value = marker
                        qt_deploy.create(build, dist)
                        archive = dist / qt_deploy.archive_name(app)
                        self.assertEqual(launch.call_args.args[1], "--self-test")
                        if qt_deploy.WINDOWS:
                            with zipfile.ZipFile(archive) as z:
                                names = z.namelist()
                        else:
                            with tarfile.open(archive) as tar:
                                names = [m.name for m in tar.getmembers() if m.isfile()]
                        self.assertEqual(names, [f"{app}/app"])
                        previous = archive.read_bytes()
                        launch.return_value = "failed"
                        with self.assertRaises(RuntimeError):
                            qt_deploy.create(build, dist)
                        self.assertEqual(archive.read_bytes(), previous)
                self.assertEqual(upgrade.call_count, 2)

    def test_upgrade_checks_the_original_database_even_when_processes_report_success(self):
        def launch(folder, mode, home):
            steps.append((folder, mode, home))
            data = Path(home) / "CppAppLab/TaskBook"
            data.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(data / "tasks.sqlite")
            try:
                if mode == "--seed-v1":
                    db.execute("CREATE TABLE tasks(id INTEGER PRIMARY KEY, title TEXT)")
                    db.execute("INSERT INTO tasks(title) VALUES (?)", ("  周报 'A'  ",))
                    db.execute("PRAGMA user_version = 1")
                else:
                    db.execute("PRAGMA user_version = 2")
                    if not omit_index:
                        db.execute("CREATE INDEX IF NOT EXISTS tasks_title ON tasks(title)")
                db.commit()
            finally:
                db.close()
            return "TASKBOOK_OK v1" if mode == "--seed-v1" else "TASKBOOK_OK v2"

        for omit_index in (False, True):
            steps = []
            with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()), patch.object(
                    qt_deploy, "checked"), patch.object(qt_deploy, "run_app", launch):
                root = Path(tmp).resolve()
                build, new = root / "build", root / "new"
                build.mkdir()
                (build / ("todo_previous" + qt_deploy.EXE)).write_bytes(b"old")
                (new / "bin").mkdir(parents=True)
                if omit_index:
                    with self.assertRaises(RuntimeError):
                        qt_deploy.upgrade(build, new, root)
                else:
                    qt_deploy.upgrade(build, new, root)
                    self.assertEqual([step[1] for step in steps], ["--seed-v1", "--verify-v2", "--verify-v2"])
                    self.assertNotEqual(steps[0][0], new)
                    self.assertEqual(steps[1][0], new)
                    self.assertEqual(len({step[2] for step in steps}), 1)


class DeliveryProjectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="S12 to S14 ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.lessons = {n: qt_project.LESSONS[f"s{n}"] for n in range(11, 15)}
        self.parent = dict(status="PASS", revision="verified-s11")
        parent = patch.object(self.lessons[11], "load", return_value=self.parent)
        parent.start()
        self.addCleanup(parent.stop)

        def verify(stage, answers):
            result = dict(ok=True, message="fixture", log=f"desktop.s{stage}", png=PNG)
            if stage >= 13:
                result["archive"] = f"verified application {stage}".encode()
            return result

        checks = patch.object(qt_build, "verify", side_effect=verify)
        self.verify = checks.start()
        self.addCleanup(checks.stop)

    def submit(self, stage, answers=None, action="check"):
        lesson = self.lessons[stage]
        if answers is None:
            answers = qt_build.solution(stage)
        return lesson.submit(self.root, action, dict(answers=answers, revision=lesson.load(self.root)["revision"]))

    def test_delivery_source_archives_retain_s11_history_without_bundling_binaries(self):
        prior = BytesIO()
        kept = {".git/HEAD": "ref: refs/heads/main\n", "requirements.md": "需求", "docs/design.md": "设计"}
        with zipfile.ZipFile(prior, "w") as archive:
            for path, source in {**kept, **qt_build.sources(11, qt_build.solution(11))}.items():
                archive.writestr("todo/" + path, source)
        with patch.object(self.lessons[11], "download", return_value=prior.getvalue()):
            for n in (12, 13):
                current = self.submit(n)
                source = self.lessons[n].download(self.root, current["revision"])
                expected = {**kept, **qt_build.sources(n, qt_build.solution(n))}
                with zipfile.ZipFile(BytesIO(source)) as z:
                    self.assertCountEqual(z.namelist(), ["todo/" + name for name in expected])
                    for name, content in expected.items():
                        self.assertEqual(z.read("todo/" + name), content.encode())

    def test_missing_changed_or_foreign_platform_package_is_unavailable(self):
        workflow = self.submit(12)
        with self.assertRaises(TrackError) as error:
            self.lessons[12].package(self.root, workflow["revision"])
        self.assertEqual(error.exception.status, 404)
        for n in (13, 14):
            lesson = self.lessons[n]
            revision = self.submit(n)["revision"]
            path = self.root / lesson.archive
            with patch.object(qt_deploy, "archive_name", return_value="another-platform.zip"):
                with self.assertRaises(TrackError) as error:
                    lesson.package(self.root, revision)
                self.assertEqual(error.exception.status, 409)
            path.write_bytes(b"x" * path.stat().st_size)
            with self.assertRaises(TrackError) as error:
                lesson.package(self.root, revision)
            self.assertEqual(error.exception.status, 409)
            path.unlink()
            with self.assertRaises(TrackError) as error:
                lesson.package(self.root, revision)
            self.assertEqual(error.exception.status, 409)
            rebuilt = self.submit(n)
            self.assertEqual(lesson.package(self.root, rebuilt["revision"]), f"verified application {n}".encode())

    def test_screenshot_without_application_does_not_earn_a_pass(self):
        self.submit(12)
        for n in (13, 14):
            lesson = self.lessons[n]
            self.submit(n, action="save")
            for extra in ({}, {"archive": b""}, {"archive": "not bytes"}):
                report = dict(ok=True, log="tests passed", message="fixture", png=PNG, **extra)
                with patch.object(qt_build, "verify", return_value=report):
                    with self.assertRaises(TrackError) as error:
                        self.submit(n)
                    self.assertEqual(error.exception.status, 500)
                unchanged = lesson.load(self.root)
                self.assertEqual(unchanged["status"], "DRAFT")
                with self.assertRaises(TrackError) as error:
                    lesson.package(self.root, unchanged["revision"])
                self.assertEqual(error.exception.status, 409)
            self.assertEqual(self.submit(n)["status"], "PASS")

    def test_readlog_zip_is_independent_and_bound_to_the_checked_scenario(self):
        self.submit(12)
        self.submit(13)
        capstone = self.lessons[14]
        form = readings(90, 96)
        draft = self.submit(14, form, "save")
        self.assertEqual(draft["status"], "DRAFT")
        self.assertEqual(capstone.load(self.root)["answers"], form)
        checked = self.submit(14, form)
        self.assertEqual(checked["status"], "PASS")
        self.verify.assert_called_with(14, form)
        self.assertEqual(capstone.package(self.root, checked["revision"]), b"verified application 14")
        with patch.object(self.lessons[13], "download") as download:
            data = capstone.download(self.root, checked["revision"])
            download.assert_not_called()
        with zipfile.ZipFile(BytesIO(data)) as z:
            expected = qt_build.sources(14, form)
            self.assertIsNone(z.testzip())
            self.assertCountEqual(z.namelist(), ["readlog/" + name for name in expected])
            self.assertFalse(any("/.git/" in name or name.startswith("todo/") for name in z.namelist()))
            for name, content in expected.items():
                self.assertEqual(z.read("readlog/" + name), content.encode())
        updated = self.submit(14, readings(90, 97), "save")
        self.assertEqual(updated["status"], "STALE")
        for read in (capstone.preview, capstone.download, capstone.package):
            with self.assertRaises(TrackError) as error:
                read(self.root, checked["revision"])
            self.assertEqual(error.exception.status, 409)

    def test_incomplete_parent_locks_delivery_without_losing_saved_work(self):
        with self.assertRaises(TrackError):
            self.lessons[13].load(self.root)
        self.submit(12)
        with self.assertRaises(TrackError):
            self.lessons[14].load(self.root)
        release = self.submit(13)
        self.assertEqual(self.lessons[13].package(self.root, release["revision"]), b"verified application 13")
        saved = self.submit(14, readings(50, 100))
        old = self.lessons[14]
        self.submit(12, dict(qt_build.solution(12), test=""), "save")
        for read, revision in ((old.download, saved["revision"]), (old.package, saved["revision"]),
                               (self.lessons[13].package, release["revision"])):
            with self.assertRaises(TrackError) as error:
                read(self.root, revision)
            self.assertEqual(error.exception.status, 409)
        self.submit(12)
        self.assertEqual(old.load(self.root)["answers"], saved["answers"])


if __name__ == "__main__":
    unittest.main()

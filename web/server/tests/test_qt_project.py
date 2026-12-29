"""Offline S5–S11 checks for project state, source selection and desktop build evidence."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from itertools import product
from pathlib import Path
import re
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qt_build
import qt_project
import s4_project
from software_track import TrackError


FIELDS = {5: ("populate", "readonly", "count"), 6: ("click", "enter", "commit"),
          7: ("bind", "exec", "order"), 8: ("read", "write", "log"),
          9: ("cancel", "poll", "launch"), 10: ("retain", "ratio", "project"),
          11: ("fallback", "version", "invoke")}
IMAGE = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
PASSED = dict(ok=True, message="通过", log="desktop_test", png=IMAGE)
KEPT = {
    "requirements.md": "重启后仍能看到任务".encode(), "docs/design.md": b"# S3",
    ".gitignore": b"build/\n", ".git/HEAD": b"ref: refs/heads/main\n", ".git/index": b"index",
    ".git/config": b"[core]\n\tbare = false\n", ".git/refs/heads/main": b"0" * 40 + b"\n",
    ".git/refs/heads/feature/demo": b"1" * 40 + b"\n", ".git/objects/ab/" + "c" * 38: b"object",
}


def good(stage):
    return {field: choices[0] for field, choices in qt_build.OPTIONS[stage].items()}


def previous_zip(files):
    data = BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, content in {**KEPT, **files}.items():
            archive.writestr("todo/" + name, content)
    return data.getvalue()


class DesktopBuildTests(unittest.TestCase):
    def test_all_eight_variants_are_distinct_and_only_extend_the_current_lesson(self):
        for stage in (9, 10, 11):
            options = qt_build.OPTIONS[stage]
            edited = qt_build.filename(stage)
            baseline = qt_build.sources(stage, good(stage))
            self.assertEqual("src/length_chart.hpp" in baseline, stage >= 10)
            self.assertEqual("plugins/duplicates.cpp" in baseline, stage == 11)
            self.assertEqual("tests/incompatible.cpp" in baseline, stage == 11)
            self.assertEqual("src/duplicate_counter.hpp" in baseline, stage == 11)
            self.assertEqual("checkPlugin()" in baseline["tests/desktop_test.cpp"], stage == 11)
            self.assertIn("return checkAudit();", baseline["tests/desktop_test.cpp"])
            self.assertNotIn("Qt6::Charts", baseline["CMakeLists.txt"])
            variants = set()
            for choices in product(*options.values()):
                files = qt_build.sources(stage, dict(zip(options, choices)))
                code = files.pop(edited)
                self.assertNotRegex(code, r"__\w+__")
                self.assertEqual(files, {name: data for name, data in baseline.items() if name != edited})
                variants.add(code)
            self.assertEqual(len(variants), 8)

    def test_each_option_changes_only_its_slot_and_prior_lessons_remain_complete(self):
        for stage, fields in FIELDS.items():
            with self.subTest(stage=stage):
                template = qt_build.template(stage)
                self.assertCountEqual(re.findall(r"__(\w+)__", template), fields)
                self.assertEqual(set(qt_build.OPTIONS[stage]), set(fields))
                self.assertEqual(set(qt_build.TIPS[stage]), set(fields))
                answers = good(stage)
                correct = qt_build.sources(stage, answers)
                path = {9: "src/audit_panel.hpp", 10: "src/length_chart.hpp", 11: "src/duplicate_check.hpp"}.get(
                    stage, "src/task_window.hpp" if stage < 7 else "src/task_storage.hpp")
                self.assertEqual(qt_build.filename(stage), path)
                self.assertEqual("src/task_storage.hpp" in correct, stage >= 7)
                self.assertEqual("Qt6::Sql" in correct["CMakeLists.txt"], stage >= 7)
                self.assertIn(f"desktop.s{stage}", correct["CMakeLists.txt"])
                self.assertIn("Qt6::Widgets", correct["CMakeLists.txt"])
                self.assertNotIn("GTest", correct["CMakeLists.txt"])
                for old in range(5, stage + 1):
                    header = correct[qt_build.filename(old)]
                    self.assertNotRegex(header, r"__\w+__")
                    for line in good(old).values():
                        self.assertIn(line, header)
                for key, (right, wrong) in qt_build.OPTIONS[stage].items():
                    spaced = dict(answers, **{key: "\t" + right + "  "})
                    self.assertEqual(qt_build.sources(stage, spaced), correct)
                    edited = qt_build.sources(stage, dict(answers, **{key: wrong}))
                    expected = correct.copy()
                    expected[path] = expected[path].replace(right, wrong, 1)
                    self.assertNotEqual(edited, correct)
                    self.assertEqual(edited, expected)

    def test_incomplete_or_injected_answers_never_reach_the_toolchain(self):
        with patch.object(qt_build, "_toolchain") as setup, patch.object(qt_build.s2_build, "_run") as run:
            for stage, key, operator in ((5, "populate", "->"), (6, "commit", "==")):
                answers = good(stage)
                answers[key] = answers[key].replace(operator, " ".join(operator))
                self.assertFalse(qt_build.verify(stage, answers)["ok"])
            for stage, fields in FIELDS.items():
                answers = good(stage)
                invalid = [None, {}, [], dict(answers, extra="x")]
                for key in fields:
                    for value in (None, "", 42, " " * 321, answers[key] + "\n", answers[key] + "\r",
                                  answers[key] + " /*extra*/", '#include "unexpected.hpp"',
                                  answers[key] + " return false;", "x\x00y"):
                        invalid.append(dict(answers, **{key: value}))
                for payload in invalid:
                    with self.subTest(stage=stage, payload=payload):
                        report = qt_build.verify(stage, payload)
                        self.assertFalse(report["ok"])
                        self.assertTrue(report["message"])
                        self.assertEqual((report["log"], report["png"]), ("", ""))
            setup.assert_not_called()
            run.assert_not_called()

    def test_ctest_must_report_all_three_tests_and_produce_a_bounded_png(self):
        # Exercise the real project writer, evidence checks and cleanup without installing Qt.
        def run(args, cwd, env, timeout, log):
            if args[0] == "ctest":
                if image is not None:
                    (cwd / "preview.png").write_bytes(image)
                return status, output, ""
            if "-S" in args:
                roots.append(cwd)
                self.assertFalse((cwd / "build").exists())
                self.assertIn("-DBUILD_TESTING=ON", args)
                for path, source in qt_build.sources(stage, good(stage)).items():
                    self.assertEqual((cwd / path).read_bytes(), source.encode())
                (cwd / "build").mkdir()
            return 0, "", ""

        roots = []
        tools = (["cmake", "-S", ".", "-B", "build"], "cmake", "ctest", {})
        with patch.object(qt_build, "_toolchain", return_value=tools), patch.object(qt_build.s2_build, "_run", run):
            for stage in FIELDS:
                names = ["service.contracts", "cli.add", f"desktop.s{stage}"]
                output, status, image = " ".join(names), 0, base64.b64decode(IMAGE)
                report = qt_build.verify(stage, good(stage))
                self.assertTrue(report["ok"], report)
                self.assertEqual(report["png"], IMAGE)
                for missing in names:
                    output = " ".join(n for n in names if n != missing)
                    self.assertFalse(qt_build.verify(stage, good(stage))["ok"])
                output = " ".join(names)
                for image in (None, qt_build.PNG, b"x" * 80, qt_build.PNG + b"x" * qt_build.MAX_PNG):
                    report = qt_build.verify(stage, good(stage))
                    self.assertFalse(report["ok"])
                    self.assertEqual(report["png"], "")
                status, image = 1, base64.b64decode(IMAGE)
                output = "[FAIL] font: test\n[FAIL] snapshot: snapshot(window)"
                report = qt_build.verify(stage, good(stage))
                self.assertFalse(report["ok"])
                self.assertIn("简体中文字体", report["message"])
                for field, (label, _) in qt_build.TIPS[stage].items():
                    output = f"[FAIL] {field}: condition"
                    report = qt_build.verify(stage, good(stage))
                    self.assertFalse(report["ok"])
                    self.assertIn(label, report["message"])
                    self.assertEqual(report["png"], "")
        self.assertTrue(roots)
        self.assertFalse(any(path.exists() for path in roots))


class DesktopProjectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="Desktop project ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.parent = dict(status="PASS", revision="s4-v1")
        self.lessons = {stage: qt_project.LESSONS[f"s{stage}"] for stage in FIELDS}
        prior = previous_zip(qt_build.core())
        for name, module, method, result in [
            ("load", s4_project, "load", self.parent),
            ("download", s4_project, "download", prior),
            ("verify", qt_build, "verify", PASSED),
        ]:
            mock = patch.object(module, method, return_value=result)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def submit(self, stage, action="check", **edits):
        lesson = self.lessons[stage]
        payload = dict(revision=lesson.load(self.root)["revision"], answers=dict(good(stage), **edits))
        return lesson.submit(self.root, action, payload)

    def rejected(self, status, function, *args, **kwargs):
        with self.assertRaises(TrackError) as error:
            function(*args, **kwargs)
        self.assertEqual(error.exception.status, status)

    def test_order_drafts_feedback_and_preview_require_the_checked_revision(self):
        self.parent["status"] = "REVISE"
        self.rejected(409, self.lessons[5].load, self.root)
        self.parent["status"] = "PASS"
        for stage, lesson in self.lessons.items():
            with self.subTest(stage=stage):
                start = lesson.load(self.root)
                self.assertEqual(start["status"], "NEW")
                self.assertEqual(start["answers"], dict.fromkeys(FIELDS[stage], ""))
                self.assertEqual(start["template"], qt_build.template(stage))
                key = FIELDS[stage][0]
                draft = self.submit(stage, "save", **{key: ""})
                self.assertEqual(draft["status"], "DRAFT")
                outdated = dict(revision=start["revision"], answers=good(stage))
                self.rejected(409, lesson.submit, self.root, "check", outdated)
                self.verify.assert_not_called()
                self.verify.return_value = dict(ok=False, message="待修改", log="[FAIL] " + key, png="")
                failed = self.submit(stage, **{key: lesson.options[key][1]})
                self.assertEqual(failed["status"], "REVISE")
                self.assertEqual(failed["feedback"][0]["log"], "[FAIL] " + key)
                if stage < 11:
                    self.rejected(409, self.lessons[stage + 1].load, self.root)
                for read in (lesson.preview, lesson.download):
                    self.rejected(409, read, self.root, failed["revision"])
                self.verify.return_value = PASSED
                checked = self.submit(stage)
                self.assertEqual(checked["status"], "PASS")
                self.assertEqual(self.submit(stage, "save"), checked)
                self.assertEqual(lesson.load(self.root), checked)
                self.assertNotIn("png", checked)
                self.assertEqual(lesson.preview(self.root, checked["revision"]), base64.b64decode(IMAGE))
                for read in (lesson.preview, lesson.download):
                    self.rejected(409, read, self.root, draft["revision"])
                self.verify.reset_mock()
        self.download.assert_not_called()

    def test_bad_payloads_and_corrupt_state_do_not_launch_or_overwrite(self):
        lesson = self.lessons[5]
        current = lesson.load(self.root)["revision"]
        self.rejected(404, lesson.submit, self.root, "build", {})
        for fields in (None, {}, dict(answers=good(5)), dict(revision=current, answers=good(5), png=IMAGE)):
            self.rejected(400, lesson.submit, self.root, "check", fields)
        for value in (None, ["x"], "x" * 321, "a\nb", "a\x00b", "\ud800"):
            self.rejected(400, self.submit, 5, "check", populate=value)
        self.verify.assert_not_called()
        checked = self.submit(5)
        path = self.root / ".software-s5.json"
        corrupt = path.read_bytes().replace(b"desktop_test", b"other")
        path.write_bytes(corrupt)
        self.rejected(400, lesson.preview, self.root, checked["revision"])
        self.rejected(400, lesson.download, self.root, checked["revision"])
        self.assertEqual(path.read_bytes(), corrupt)
        self.download.assert_not_called()

    def test_missing_and_malformed_screenshots_are_never_served(self):
        lesson = self.lessons[5]
        self.verify.return_value = dict(PASSED, png="")
        result = self.submit(5)
        self.assertNotEqual(result["status"], "PASS")
        self.rejected(409, lesson.preview, self.root, result["revision"])
        self.rejected(409, lesson.download, self.root, result["revision"])
        for image in ("!bad", base64.b64encode(qt_build.PNG).decode(), base64.b64encode(b"x" * 64).decode(),
                      base64.b64encode(qt_build.PNG + b"x" * qt_build.MAX_PNG).decode()):
            self.verify.return_value = dict(PASSED, png=image)
            with self.assertRaises(TrackError) as invalid:
                checked = self.submit(5)
                lesson.preview(self.root, checked["revision"])
            self.assertIn(invalid.exception.status, (400, 409))

    def test_cumulative_zip_contains_only_tested_sources_and_earlier_documents_and_history(self):
        for stage, lesson in self.lessons.items():
            checked = self.submit(stage)
            self.verify.assert_called_with(stage, good(stage))
            data = lesson.download(self.root, checked["revision"])
            self.download.assert_called_with(self.root, self.parent["revision"])
            expected = dict(KEPT)
            expected.update({name: text.encode() for name, text in qt_build.sources(stage, good(stage)).items()})
            with zipfile.ZipFile(BytesIO(data)) as archive:
                self.assertIsNone(archive.testzip())
                self.assertCountEqual(archive.namelist(), ["todo/" + name for name in expected])
                for name, content in expected.items():
                    self.assertEqual(archive.read("todo/" + name), content)

    def test_previous_source_mismatch_or_missing_file_blocks_zip(self):
        checked = self.submit(5)
        for missing in (False, True):
            files = qt_build.core()
            if missing:
                del files["include/task.hpp"]
            else:
                files["src/task.cpp"] += "// modified\n"
            self.download.return_value = previous_zip(files)
            self.rejected(409, self.lessons[5].download, self.root, checked["revision"])

    def test_bad_zip_oversized_data_or_one_unexpected_path_blocks_export(self):
        checked = self.submit(5)
        for name in ("../extra", "preview.png", "build/todo.exe", ".git/../extra", ".git/hooks/pre-commit",
                     ".git/objects/aa/../../extra", ".git/refs\\other", ".git/objects/ab/" + "z" * 38):
            with self.subTest(path=name):
                self.download.return_value = previous_zip({**qt_build.core(), name: b""})
                self.rejected(409, self.lessons[5].download, self.root, checked["revision"])
        self.download.return_value = previous_zip({**qt_build.core(), "requirements.md": b"x" * (2**20)})
        self.rejected(409, self.lessons[5].download, self.root, checked["revision"])
        self.download.return_value = b"invalid zip"
        self.rejected(409, self.lessons[5].download, self.root, checked["revision"])

    def test_repeat_check_keeps_later_progress_but_refreshes_evidence_links(self):
        self.parent["content_revision"] = "same-service"
        old = {stage: self.submit(stage) for stage in FIELDS}
        self.parent["revision"] = "new-service-log"
        self.verify.return_value = dict(PASSED, log="rebuild in another directory")
        self.submit(5)
        for n, lesson in self.lessons.items():
            current = lesson.load(self.root)
            self.assertEqual(current["status"], "PASS")
            self.assertEqual(current["content_revision"], old[n]["content_revision"])
            self.assertNotEqual(current["revision"], old[n]["revision"])
            self.rejected(409, lesson.download, self.root, old[n]["revision"])
            self.assertTrue(lesson.download(self.root, current["revision"]))

    def test_changed_answers_material_and_parent_invalidate_old_evidence(self):
        views = {stage: self.submit(stage) for stage in FIELDS}
        stage = self.lessons[7]
        self.assertEqual(self.submit(7, "save", order="")["status"], "STALE")
        self.assertEqual(self.submit(7, "save")["status"], "STALE")
        self.rejected(409, self.lessons[8].load, self.root)
        for read in (stage.preview, stage.download):
            self.rejected(409, read, self.root, views[7]["revision"])
        self.submit(7)
        self.assertEqual(self.lessons[8].load(self.root)["answers"], good(8))
        with patch.object(stage, "material", "changed-template"):
            self.assertEqual(stage.load(self.root)["status"], "STALE")
            self.rejected(409, self.lessons[8].load, self.root)
        self.parent["revision"] = "s4-v2"
        self.assertEqual(self.lessons[5].load(self.root)["status"], "STALE")
        self.rejected(409, self.lessons[8].load, self.root)
        for n, lesson in self.lessons.items():
            self.assertEqual(lesson.load(self.root)["status"], "STALE")
            self.assertEqual(lesson.load(self.root)["answers"], good(n))
            self.rejected(409, lesson.download, self.root, views[n]["revision"])
            self.submit(n)

    def test_build_does_not_block_saves_or_overwrite_a_newer_draft(self):
        started, finish = threading.Event(), threading.Event()

        def build(stage, answers):
            started.set()
            self.assertTrue(finish.wait(10))
            return PASSED

        self.submit(5)
        self.verify.side_effect = build
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.submit, 6)
            try:
                self.assertTrue(started.wait(10))
                self.rejected(409, self.submit, 5)
                draft = self.submit(6, "save", enter="")
            finally:
                finish.set()
            self.rejected(409, pending.result, 10)
        self.assertEqual(self.lessons[6].load(self.root), draft)
        self.verify.side_effect = None
        self.assertEqual(self.submit(6)["status"], "PASS")

    def test_changing_the_worker_while_verifying_plugin_preserves_the_new_draft(self):
        views = {n: self.submit(n) for n in FIELDS}

        def edit_predecessor(stage, answers):
            self.assertEqual(stage, 11)
            self.submit(9, "save", launch="")
            return PASSED

        self.verify.side_effect = edit_predecessor
        self.rejected(409, self.submit, 11)
        self.assertEqual(self.lessons[9].load(self.root)["answers"]["launch"], "")
        self.assertEqual(self.lessons[8].load(self.root), views[8])
        for n in (10, 11):
            for read in (self.lessons[n].preview, self.lessons[n].download):
                self.rejected(409, read, self.root, views[n]["revision"])
        self.verify.side_effect = None
        self.submit(9)
        self.assertEqual(self.lessons[11].load(self.root)["status"], "PASS")


if __name__ == "__main__":
    unittest.main()

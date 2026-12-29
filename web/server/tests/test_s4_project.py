"""Check that saved S4 results, downloads and in-flight builds refer to the same project."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import s2_build
import s3_design
import s3_project
import s4_build
import s4_project
from software_track import TrackError


class ServiceTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="S4 project ")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        source = s2_build.sources({k: v[0] for k, v in s2_build.OPTIONS.items()})
        self.design = dict(status="PASS", revision="v1", title_header=source["include/task.hpp"],
                           source=source["src/task.cpp"])
        prior = BytesIO()
        with zipfile.ZipFile(prior, "w") as archive:
            for path, text in source.items():
                archive.writestr("todo/" + path, text)
            archive.writestr("todo/include/task_design.hpp", s3_design.HEADER)
            archive.writestr("todo/docs/design.md", s3_design.DOCUMENT)
            archive.writestr("todo/requirements.md", "交报告")
        self.answers = {k: v[0] for k, v in s4_build.OPTIONS.items()}
        self.passed = dict(ok=True, message="ok", log="tested")
        for name, module, function, value in [
                ("parent", s3_project, "load", self.design),
                ("download", s3_project, "download", prior.getvalue()),
                ("verify", s4_build, "verify", self.passed)]:
            mock = patch.object(module, function, return_value=value)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def submit(self, action="check", **edits):
        return s4_project.submit(self.root, action, dict(revision=s4_project.load(self.root)["revision"],
                                                         answers=dict(self.answers, **edits)))

    def test_blocked_parent_malformed_input_and_bad_evidence(self):
        self.design["status"] = "REVISE"
        with self.assertRaises(TrackError) as blocked:
            s4_project.submit(self.root, "check", dict(answers=self.answers, revision="v1"))
        self.assertEqual(blocked.exception.status, 409)
        self.design["status"] = "PASS"
        for changes in (dict(guard=None), dict(result="\n"), dict(hook="bad"), dict(append="x"*321)):
            with self.assertRaises(TrackError) as invalid:
                self.submit(**changes)
            self.assertEqual(invalid.exception.status, 400)
        self.verify.assert_not_called()
        self.submit()
        path = self.root / ".software-s4.json"
        path.write_bytes(path.read_bytes().replace(b"tested", b"forged"))
        with self.assertRaises(TrackError):
            s4_project.download(self.root, "")
        self.download.assert_not_called()

    def test_feedback_draft_and_invalidated_download(self):
        self.assertEqual(s4_project.load(self.root)["status"], "NEW")
        self.assertEqual(self.submit("save", guard="")["status"], "DRAFT")
        self.verify.return_value = dict(ok=False, message="check store", log="failed")
        wrong = self.submit(dispatch=s4_build.OPTIONS["dispatch"][1])
        self.assertEqual(wrong["status"], "REVISE")
        self.assertEqual(wrong["feedback"][0]["log"], "failed")
        with self.assertRaises(TrackError):
            s4_project.download(self.root, wrong["revision"])
        self.verify.return_value = self.passed
        passed = self.submit()
        self.assertEqual(s4_project.load(self.root), passed)
        self.assertEqual(passed["status"], "PASS")
        self.assertEqual(self.submit("save", result="")["status"], "STALE")
        self.assertEqual(self.submit("save")["status"], "STALE")
        with self.assertRaises(TrackError):
            s4_project.download(self.root, passed["revision"])
        self.submit()
        self.design["revision"] = "v2"
        self.assertEqual(s4_project.load(self.root)["status"], "STALE")
        self.assertEqual(s4_project.load(self.root)["answers"], self.answers)
        with self.assertRaises(TrackError):
            s4_project.download(self.root, passed["revision"])

    def test_identical_design_with_fresh_build_log_does_not_reset_credit(self):
        self.design["content_revision"] = "same-design"
        checked = self.submit()
        self.design["revision"] = "new-log"
        current = s4_project.load(self.root)
        self.assertEqual(current["status"], "PASS")
        self.assertEqual(checked["content_revision"], current["content_revision"])
        self.assertNotEqual(checked["revision"], current["revision"])
        self.design["content_revision"] = "new-design"
        self.assertEqual(s4_project.load(self.root)["status"], "STALE")

    def test_no_duplicate_sources_and_checked_project_is_the_exported_one(self):
        checked = self.submit()
        result = s4_project.download(self.root, checked["revision"])
        self.download.assert_called_once_with(self.root, "v1")
        with zipfile.ZipFile(BytesIO(result)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(len(set(archive.namelist())), len(archive.namelist()))
            self.assertEqual(archive.read("todo/requirements.md").decode(), "交报告")
            self.assertEqual(archive.read("todo/docs/design.md").decode(), s3_design.DOCUMENT)
            for path, text in {**self.verify.call_args.args[1], **s4_build.files(self.answers)}.items():
                self.assertEqual(archive.read("todo/" + path).decode(), text)

    def test_newer_draft_wins_over_slow_compiler(self):
        def edit_while_building(answers, base):
            self.submit("save", append="newer")
            return self.passed

        self.verify.side_effect = edit_while_building
        with self.assertRaises(TrackError) as conflict:
            self.submit()
        self.assertEqual(conflict.exception.status, 409)
        self.assertEqual(s4_project.load(self.root)["answers"]["append"], "newer")


if __name__ == "__main__":
    unittest.main()

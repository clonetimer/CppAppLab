"""S3 requires a current build and never writes design files into W or S2."""
from __future__ import annotations

from io import BytesIO
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import s2_build
import s2_git
import s2_project as s2
import s3_design
import s3_project as s3
import software_track as s1


class DesignProgressTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="S3 ")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "学员 Home"
        self.root.mkdir()
        form = dict(choice="persist", requirement="我想添加一个任务。", acceptance="添加“看书”，重启后列表显示“看书”。",
                    boundary="空白标题拒绝添加。", excluded="云同步")
        s1.submit(self.root, "check", dict(answers=form, revision=s1.load(self.root)["revision"]))
        self.project = {k: choices[0] for k, choices in s2_build.OPTIONS.items()}
        self.project["git"] = s2_git.SOLUTION
        self.design = {k: choices[0] for k, choices in s3_design.OPTIONS.items()}

    def build(self, log="built"):
        raw = BytesIO()
        with zipfile.ZipFile(raw, "w") as package:
            package.writestr("todo/src/task.cpp", s2_build.sources(self.project)["src/task.cpp"])
        with patch.object(s2_build, "verify", return_value=dict(ok=True, message="ok", log=log)), \
                patch.object(s2_git, "verify", return_value=dict(ok=True, message="ok", log="git",
                                                                  archive=raw.getvalue())):
            return s2.submit(self.root, "check", dict(answers=self.project, revision=s2.load(self.root)["revision"]))

    def submit(self, action="check", **edits):
        return s3.submit(self.root, action, dict(answers=dict(self.design, **edits),
                                                revision=s3.load(self.root)["revision"]))

    def test_prerequisite_draft_wrong_dependency_and_recheck(self):
        for operation in [lambda: s3.load(self.root), lambda: s3.download(self.root, ""),
                          lambda: s3.submit(self.root, "check", dict(answers=self.design, revision=""))]:
            with self.assertRaises(s1.TrackError) as blocked:
                operation()
            self.assertEqual(blocked.exception.status, 409)
        self.build()
        start = s3.load(self.root)
        self.assertEqual(start["status"], "NEW")
        self.assertIn("看书", start["requirements"])
        self.assertIn("find_first_not_of", start["source"])
        draft = self.submit("save", service="", contract="void")
        self.assertEqual(draft["status"], "DRAFT")
        self.assertEqual(s3.load(self.root), draft)
        with self.assertRaises(s1.TrackError) as stale:
            s3.submit(self.root, "save", dict(answers=self.design, revision=start["revision"]))
        self.assertEqual(stale.exception.status, 409)
        wrong = self.submit(service="MemoryStore")
        self.assertEqual(wrong["status"], "REVISE")
        self.assertEqual([f["field"] for f in wrong["feedback"] if not f["ok"]], ["service"])
        with self.assertRaises(s1.TrackError):
            s3.download(self.root, wrong["revision"])
        self.assertEqual(self.submit()["status"], "PASS")

    def test_export_keeps_s2_intact_and_edits_invalidate_old_links(self):
        original = self.build()
        baseline = s2.download(self.root, original["revision"])
        passed = self.submit()
        data = s3.download(self.root, passed["revision"])
        with zipfile.ZipFile(BytesIO(data)) as package:
            self.assertIsNone(package.testzip())
            self.assertEqual(package.read("todo/src/task.cpp").decode(), passed["source"])
            self.assertEqual(package.read("todo/include/task_design.hpp").decode(), s3_design.HEADER)
            self.assertEqual(package.read("todo/docs/design.md").decode(), s3_design.DOCUMENT)
        self.assertEqual(s2.download(self.root, original["revision"]), baseline)
        self.assertEqual(self.submit("save", invalid="write")["status"], "STALE")
        self.assertEqual(self.submit("save")["status"], "STALE")
        with self.assertRaises(s1.TrackError):
            s3.download(self.root, passed["revision"])
        self.submit()
        self.build(log="rechecked identical code")
        self.assertEqual(s3.load(self.root)["status"], "PASS")
        self.project["header"] += " "
        s2.submit(self.root, "save", dict(answers=self.project, revision=s2.load(self.root)["revision"]))
        with self.assertRaises(s1.TrackError):
            s3.load(self.root)
        self.build()
        self.assertEqual(s3.load(self.root)["status"], "STALE")
        self.assertEqual(s3.load(self.root)["answers"], self.design)
        with self.assertRaises(s1.TrackError):
            s3.download(self.root, passed["revision"])

    def test_unknown_input_and_unsafe_state_are_rejected_before_write(self):
        self.build()
        for changes in (dict(view=""), dict(path="/tmp"), dict(contract=["bool"]), dict(view="unexpected")):
            if changes == dict(view=""):
                self.assertEqual(self.submit(**changes)["status"], "REVISE")
                continue
            with self.assertRaises(s1.TrackError) as invalid:
                self.submit(**changes)
            self.assertEqual(invalid.exception.status, 400)
        state = self.root / ".software-s3.json"
        state.write_bytes(b"bad file")
        with self.assertRaises(s1.TrackError):
            s3.load(self.root)
        self.assertEqual(state.read_bytes(), b"bad file")
        state.unlink()
        other = self.root / "other.cpp"
        other.write_bytes(b"keep")
        os.link(other, state)
        with self.assertRaises(s1.TrackError):
            s3.load(self.root)
        self.assertEqual(other.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()

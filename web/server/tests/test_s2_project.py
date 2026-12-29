"""Continuity, concurrency and export invariants across S1 and S2."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import software_track as s1
import s2_project as s2
import s2_build
import s2_git


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "学员 Home"
        self.root.mkdir()
        self.first = dict(choice="persist", requirement="我想添加一个任务。",
                          acceptance="添加“看书”，重启后列表显示“看书”。",
                          boundary="空白标题拒绝添加。", excluded="云同步")
        self.answers = {k: pair[0] for k, pair in s2_build.OPTIONS.items()}
        self.answers["git"] = s2_git.SOLUTION
        # Real builds and repositories are exercised by dedicated tests and Chromium.
        self.build = patch.object(s2_build, "verify", return_value=dict(ok=True, log="compiled", message="ok"))
        self.git = patch.object(s2_git, "verify", return_value=dict(ok=True, log="history", message="ok",
                                                                    archive=b"project"))
        self.compile = self.build.start()
        self.archive = self.git.start()
        self.addCleanup(self.build.stop)
        self.addCleanup(self.git.stop)

    def check_s1(self, **edits):
        return s1.submit(self.root, "check", {"answers": dict(self.first, **edits),
                                             "revision": s1.load(self.root)["revision"]})

    def submit(self, action="check", **edits):
        return s2.submit(self.root, action, {"answers": dict(self.answers, **edits),
                                             "revision": s2.load(self.root)["revision"]})

    def test_s1_required_and_modified_spec_invalidates_export(self):
        for action in (lambda: s2.load(self.root), lambda: s2.download(self.root, "unknown"),
                       lambda: s2.submit(self.root, "check", dict(answers=self.answers, revision="fake"))):
            with self.assertRaises(s1.TrackError) as failure:
                action()
            self.assertEqual(failure.exception.status, 409)
        self.compile.assert_not_called()
        baseline = self.check_s1()
        self.assertEqual(s2.load(self.root)["status"], "NEW")
        self.assertEqual(self.submit("save")["status"], "DRAFT")
        passed = self.submit()
        self.assertEqual(passed["status"], "PASS")
        self.assertEqual(s2.load(self.root), passed)
        self.assertEqual(s2.download(self.root, passed["revision"]), b"project")
        self.assertEqual(self.archive.call_args.args[1]["requirements.md"], s1.specification(baseline))
        self.assertEqual(s1.load(self.root), baseline)
        self.check_s1(requirement="个人用户希望新增待办。")
        reopened = s2.load(self.root)
        self.assertEqual(reopened["status"], "STALE")
        self.assertEqual(reopened["answers"], self.answers)
        self.assertFalse(reopened["feedback"])
        for rev in (reopened["revision"], passed["revision"]):
            with self.assertRaises(s1.TrackError):
                s2.download(self.root, rev)

    def test_git_draft_preserves_build_feedback_but_not_export(self):
        self.check_s1()
        self.submit()
        edited = self.submit("save", git="git init -b main")
        self.assertEqual(edited["status"], "STALE")
        self.assertEqual([x["field"] for x in edited["feedback"]], ["build"])
        self.assertEqual(s2.load(self.root), edited)
        self.assertEqual(self.submit("save")["status"], "STALE")
        with self.assertRaises(s1.TrackError):
            s2.download(self.root, edited["revision"])
        self.assertEqual(self.submit()["status"], "PASS")
        self.assertFalse(self.submit("save", logic="")["feedback"])

    def test_build_failure_prevents_git_and_stale_writes(self):
        self.check_s1()
        start = s2.load(self.root)
        self.compile.return_value = dict(ok=False, message="link failed", log="undefined reference")
        result = self.submit()
        self.assertEqual(result["status"], "REVISE")
        self.assertEqual(result["feedback"][0]["log"], "undefined reference")
        self.archive.assert_not_called()
        with self.assertRaises(s1.TrackError) as failure:
            s2.submit(self.root, "save", dict(answers=self.answers, revision=start["revision"]))
        self.assertEqual(failure.exception.status, 409)
        self.assertEqual(s2.load(self.root), result)

    def test_concurrent_save_cannot_be_overwritten_by_pending_build(self):
        self.check_s1()

        def during_build(_):
            self.submit("save", header="unfinished")
            return dict(ok=True, message="ok", log="compiled")

        self.compile.side_effect = during_build
        with self.assertRaises(s1.TrackError) as conflict:
            self.submit()
        self.assertEqual(conflict.exception.status, 409)
        self.assertEqual(s2.load(self.root)["answers"]["header"], "unfinished")

    def test_invalid_input_and_damaged_state_do_not_modify_files(self):
        self.check_s1()
        for changes in [{"logic": "\x00"}, {"path": "../bad"}, {"git": "x"*2049}, {"main": 1}]:
            with self.assertRaises(s1.TrackError):
                self.submit("check", **changes)
        self.compile.assert_not_called()
        path = self.root / ".software-s2.json"
        foreign = self.root / "w1"
        foreign.write_bytes(b"unchanged")
        os.link(foreign, path)
        with self.assertRaises(s1.TrackError):
            s2.load(self.root)
        self.assertEqual(foreign.read_bytes(), b"unchanged")
        path.unlink()
        path.write_bytes(b"{}")
        with self.assertRaises(s1.TrackError):
            s2.load(self.root)
        self.assertEqual(path.read_bytes(), b"{}")


if __name__ == "__main__":
    unittest.main()

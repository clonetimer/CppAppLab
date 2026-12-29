"""S1 runs without compilers, external services, or any W-course workspace."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import software_track as track


ANSWERS = {
    "choice": "persist",
    "requirement": "作为个人用户，我要新增一条有标题的任务。",
    "acceptance": "添加“买牛奶”，重启后列表仍显示“买牛奶”。",
    "boundary": "标题全为空格时拒绝添加。",
    "excluded": "首版不做云同步。",
}


class SoftwareTrackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "学员 space"
        self.root.mkdir()
        self.path = self.root / ".software-s1.json"

    def write(self, action="check", **changes):
        revision = track.load(self.root)["revision"]
        return track.submit(self.root, action, {"revision": revision, "answers": dict(ANSWERS, **changes)})

    def test_draft_check_edit_resume_and_recheck(self):
        initial = track.load(self.root)
        self.assertEqual(initial["status"], "NEW")
        self.assertTrue(all(value == "" for value in initial["answers"].values()))
        self.assertFalse(self.path.exists())
        draft = self.write("save", acceptance="")
        self.assertEqual(draft["status"], "DRAFT")
        self.assertEqual(draft, track.load(self.root))
        result = self.write()
        self.assertEqual(result["status"], "PASS")
        self.assertEqual({f["field"] for f in result["feedback"] if f["ok"]}, set(ANSWERS))
        self.assertEqual(self.write("save"), result)
        edited = self.write("save", requirement="我想添加一条待办")
        self.assertEqual(edited["status"], "STALE")
        self.assertEqual(edited["feedback"], [])
        self.assertEqual(track.load(self.root), edited)
        self.assertEqual(self.write("save")["status"], "STALE")
        self.assertEqual(self.write()["status"], "PASS")
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_specific_feedback_and_alternate_wording(self):
        for key, value in [
            ("choice", "nice"), ("requirement", "使用者想要更方便"),
            ("acceptance", "添加“看书”后重启，列表中看不到任务"),
            ("acceptance", "新增任务，重启后列表仍可见"),
            ("acceptance", "新建“看书”，重启后看到“喝水”。"),
            ("acceptance", "添加“  ”，重启后仍显示"),
            ("acceptance", "添加“报告”，重启后仍然显示。"),
            ("acceptance", "添加任务，重启后仍然显示“报告”。"),
            ("acceptance", "添加“Report”，重启后看到“report”。"),
            ("excluded", "首版必须实现云同步。"),
            ("boundary", "空白标题也允许添加"), ("excluded", "本地保存"),
        ]:
            with self.subTest(key=key, value=value):
                result = self.write(**{key: value})
                self.assertEqual(result["status"], "REVISE")
                failures = [f for f in result["feedback"] if not f["ok"]]
                self.assertEqual([f["field"] for f in failures], [key])
                self.assertTrue(failures[0]["message"])
                self.assertEqual(track.load(self.root), result)
        result = self.write(requirement="我想创建一个待办", acceptance='新建「读书」，重新打开后能看到「读书」。',
                            boundary="任务名只包含空白时不保存。", excluded="跨设备同步")
        self.assertEqual(result["status"], "PASS")

    def test_reject_bad_requests_without_writes(self):
        valid = {"answers": ANSWERS, "revision": track.load(self.root)["revision"]}
        for data in [None, [], {}, dict(valid, filename="../out"), dict(valid, revision=5),
                     dict(valid, answers={"choice": "fast"}),
                     *(dict(valid, answers=dict(ANSWERS, **changes)) for changes in
                       ({"check": True}, {"choice": "x"}, {"excluded": []}, {"requirement": "x" * 501},
                        {"acceptance": "\ud800"}, {"boundary": "abc\x00"}))]:
            with self.subTest(data=data), self.assertRaises(track.TrackError) as error:
                track.submit(self.root, "save", data)
            self.assertEqual(error.exception.status, 400)
        with self.assertRaises(track.TrackError):
            track.submit(self.root, "delete", valid)
        self.assertFalse(self.path.exists())

    def test_concurrent_writers_reject_old_revision(self):
        revision = track.load(self.root)["revision"]

        def writer(answer):
            try:
                track.submit(self.root, "save", {"revision": revision, "answers": dict(ANSWERS, excluded=answer)})
                return 200
            except track.TrackError as exc:
                return exc.status

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(writer, ["云同步", "云端同步"])), [200, 409])

    def test_modified_state_does_not_inherit_pass(self):
        self.write()
        data = json.loads(self.path.read_bytes())
        data["answers"]["choice"] = "fast"
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(track.load(self.root)["status"], "STALE")

    def test_preserve_previous_snapshot_if_replace_fails(self):
        self.write()
        before = self.path.read_bytes()
        with patch("os.replace", side_effect=OSError), self.assertRaises(track.TrackError):
            self.write("save", choice="fast")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_corrupt_files_and_links_are_never_overwritten(self):
        for data in (b"not-json", b"{}", b"x" * 65537):
            self.path.write_bytes(data)
            with self.assertRaises(track.TrackError):
                self.write()
            self.assertEqual(self.path.read_bytes(), data)
        self.path.unlink()
        other = self.root.parent / "other"
        other.write_bytes(b"outside")
        os.link(other, self.path)
        with self.assertRaises(track.TrackError):
            track.load(self.root)
        self.path.unlink()
        if os.name != "nt":
            self.path.symlink_to(other)
            with self.assertRaises(track.TrackError):
                track.load(self.root)
            self.assertEqual(other.read_bytes(), b"outside")


if __name__ == "__main__":
    unittest.main()

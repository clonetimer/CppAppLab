"""S3 design checks. The exported interface must compile alongside the real S2 header."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import s2_build
import s3_design as design


SOLUTION = {
    "view": "TaskService",
    "service": "ITaskStore",
    "implementation": "ITaskStore",
    "contract": "bool",
    "invalid": "reject",
}

PROBE = r"""
#include "task_design.hpp"
#include "task_design.hpp"
#include "task.hpp"
#include <type_traits>

static_assert(std::is_enum_v<AddResult>);
static_assert(!std::is_convertible_v<AddResult, int>);
static_assert(AddResult::InvalidTitle != AddResult::StorageError);
static_assert(AddResult::Added != AddResult::InvalidTitle);
static_assert(AddResult::Added != AddResult::StorageError);

static_assert(std::is_abstract_v<ITaskStore>);
static_assert(std::has_virtual_destructor_v<ITaskStore>);
static_assert(std::is_same_v<decltype(&ITaskStore::save),
                            bool (ITaskStore::*)(const std::string&)>);
static_assert(std::is_constructible_v<TaskService, ITaskStore&>);
static_assert(!std::is_convertible_v<ITaskStore&, TaskService>);
static_assert(!std::is_default_constructible_v<TaskService>);
static_assert(std::is_same_v<decltype(&TaskService::add),
                            AddResult (TaskService::*)(const std::string&)>);

static_assert(std::is_final_v<MemoryStore>);
static_assert(std::is_default_constructible_v<MemoryStore>);
static_assert(std::is_convertible_v<MemoryStore*, ITaskStore*>);
static_assert(!std::is_constructible_v<TaskService, MemoryStore&&>);
static_assert(std::is_same_v<decltype(&MemoryStore::save),
                            bool (MemoryStore::*)(const std::string&)>);
static_assert(std::is_same_v<decltype(&MemoryStore::titles),
                            const std::vector<std::string>& (MemoryStore::*)() const>);

class RejectingStore final : public ITaskStore {
public:
    bool save(const std::string&) override { return false; }
};

void exercise_interfaces() {
    MemoryStore memory;
    RejectingStore unavailable;
    TaskService first(memory);
    TaskService second(unavailable);
    if (valid_title("Read")) {
        (void)first.add("Read");
        (void)second.add("Read");
    }
    (void)memory.titles();
}
"""


class DesignTests(unittest.TestCase):
    def test_complete_design(self):
        self.assertEqual(list(design.OPTIONS), list(SOLUTION))
        response = design.feedback(SOLUTION)
        self.assertEqual([r["field"] for r in response], list(SOLUTION))
        for row in response:
            self.assertEqual(set(row), {"field", "ok", "message"})
            self.assertIs(row["ok"], True)
            self.assertTrue(row["message"].strip())

    def test_each_wrong_choice_and_missing_answer_has_specific_feedback(self):
        for field, choices in design.OPTIONS.items():
            self.assertEqual(choices[0], SOLUTION[field])
            self.assertNotIn("", choices)
            self.assertEqual(len(set(choices)), 3)
            messages = set()
            for wrong in (*choices[1:], ""):
                with self.subTest(field=field, answer=wrong):
                    result = design.feedback({**SOLUTION, field: wrong})
                    errors = [r for r in result if not r["ok"]]
                    self.assertEqual([r["field"] for r in errors], [field])
                    self.assertTrue(errors[0]["message"].strip())
                    messages.add(errors[0]["message"])
            self.assertEqual(len(messages), 3, field)
        blank = design.feedback({})
        self.assertEqual(len(blank), len(SOLUTION))
        self.assertFalse(any(row["ok"] for row in blank))
        self.assertEqual(blank, design.feedback(dict.fromkeys(SOLUTION, "")))

    def test_document_and_header_match(self):
        self.assertIn("classDiagram", design.DOCUMENT)
        self.assertIn("sequenceDiagram", design.DOCUMENT)
        for item in ("Added", "InvalidTitle", "StorageError", "ITaskStore", "TaskService", "MemoryStore"):
            self.assertIn(item, design.HEADER)
            self.assertIn(item, design.DOCUMENT)
        self.assertIn("ITaskStore <|.. MemoryStore", design.DOCUMENT)
        self.assertIn("TaskService --> ITaskStore", design.DOCUMENT)
        self.assertNotIn("valid_title", design.HEADER)
        self.assertIn("ITaskStore& store_;", design.HEADER)
        self.assertIn("std::vector<std::string> titles_;", design.HEADER)

    @unittest.skipUnless(shutil.which("g++"), "native g++ required for the C++ interface probe")
    def test_compile_complete_interface_and_test_double_with_s2(self):
        s2 = s2_build.sources({k: v[0] for k, v in s2_build.OPTIONS.items()})
        with tempfile.TemporaryDirectory(prefix="S3 interfaces ") as folder:
            root = Path(folder)
            (root / "include").mkdir()
            (root / "include/task.hpp").write_text(s2["include/task.hpp"], encoding="utf-8")
            (root / "include/task_design.hpp").write_text(design.HEADER, encoding="utf-8")
            (root / "probe.cpp").write_text(PROBE, encoding="utf-8")
            args = ["g++", "-std=c++17", "-pedantic-errors", "-Iinclude", "-fsyntax-only", "probe.cpp"]
            if os.name == "nt" and os.environ.get("CPPAPPLAB_NATIVE_SYSROOT"):
                prefix = Path(os.environ["CPPAPPLAB_NATIVE_SYSROOT"])
                args[0] = str(prefix / "bin/g++.exe")
                args.insert(1, "--sysroot=" + prefix.as_posix())
            subprocess.run(args, cwd=root, timeout=45, check=True)


if __name__ == "__main__":
    unittest.main()

"""S4 constructor injection exercise. Only fixed, reviewed project sources are compiled."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile

import s2_build
import s3_design


OPTIONS = {
    "guard": ("if (!valid_title(title)) return AddResult::InvalidTitle;",
              "if (title.empty()) return AddResult::InvalidTitle;"),
    "dispatch": ("const bool saved = store_.save(title);", "const bool saved = MemoryStore{}.save(title);"),
    "result": ("return saved ? AddResult::Added : AddResult::StorageError;",
               "return saved ? AddResult::Added : AddResult::InvalidTitle;"),
    "append": ("titles_.push_back(title);", "titles_.insert(titles_.begin(), title);"),
}

TEMPLATE = """#include "task_design.hpp"
#include "task.hpp"

TaskService::TaskService(ITaskStore& store) : store_(store) {}

AddResult TaskService::add(const std::string& title) {
    __guard__
    __dispatch__
    __result__
}

bool MemoryStore::save(const std::string& title) {
    __append__
    return true;
}

const std::vector<std::string>& MemoryStore::titles() const {
    return titles_;
}
"""

_CMAKE = """cmake_minimum_required(VERSION 3.18)
project(TaskBook LANGUAGES CXX)

add_library(task_core STATIC src/task.cpp src/task_service.cpp)
target_include_directories(task_core PUBLIC include)
target_compile_features(task_core PUBLIC cxx_std_17)

add_executable(todo src/main.cpp)
target_link_libraries(todo PRIVATE task_core)

include(CTest)
if(BUILD_TESTING)
    add_executable(task_service_test tests/task_service_test.cpp)
    target_link_libraries(task_service_test PRIVATE task_core)
    add_test(NAME service.contracts COMMAND task_service_test)
    add_test(NAME cli.add COMMAND todo "Buy milk")
    set_tests_properties(cli.add PROPERTIES PASS_REGULAR_EXPRESSION "Added: Buy milk")
endif()
"""

_MAIN = r"""#include "task_design.hpp"
#include <iostream>

class UnavailableStore final : public ITaskStore {
public:
    bool save(const std::string&) override { return false; }
};

int main(int argc, char* argv[]) {
    const bool simulate_failure = argc == 3 && std::string(argv[1]) == "--fail-save";
    const std::string title = simulate_failure ? argv[2] : (argc == 2 ? argv[1] : "");
    MemoryStore memory;
    UnavailableStore unavailable;
    ITaskStore& store = simulate_failure ? static_cast<ITaskStore&>(unavailable) : memory;
    TaskService service(store);

    switch (service.add(title)) {
    case AddResult::Added:
        std::cout << "Added: " << title << '\n';
        return 0;
    case AddResult::InvalidTitle:
        std::cerr << "Invalid title\n";
        return 2;
    case AddResult::StorageError:
        std::cerr << "Storage error\n";
        return 3;
    }
    return 1;
}
"""

_TEST = r"""#include "task_design.hpp"
#include <iostream>

// Record the request even when the backing store rejects the write.
class RecordingStore final : public ITaskStore {
public:
    bool save(const std::string& title) override {
        ++calls;
        received = title;
        return available;
    }
    int calls = 0;
    std::string received;
    bool available = false;
};

int main() {
    RecordingStore probe;
    TaskService service(probe);
    if (service.add("") != AddResult::InvalidTitle ||
        service.add(" \t ") != AddResult::InvalidTitle || probe.calls != 0) {
        std::cerr << "[FAIL] guard: invalid input must never reach storage\n";
        return 1;
    }
    const std::string original = "  Buy milk  ";
    const auto failed = service.add(original);
    if (probe.calls != 1 || probe.received != original) {
        std::cerr << "[FAIL] dispatch: call the supplied store exactly once with the original title\n";
        return 1;
    }
    if (failed != AddResult::StorageError) {
        std::cerr << "[FAIL] result: a failed save must produce StorageError\n";
        return 1;
    }
    probe.available = true;
    if (service.add("Retry") != AddResult::Added || probe.calls != 2 || probe.received != "Retry") {
        std::cerr << "[FAIL] dispatch: each valid request needs one independent save\n";
        return 1;
    }

    MemoryStore memory;
    TaskService local(memory);
    if (local.add(original) != AddResult::Added || local.add("Read") != AddResult::Added ||
        local.add("  ") != AddResult::InvalidTitle ||
        memory.titles() != std::vector<std::string>{original, "Read"}) {
        std::cerr << "[FAIL] append: keep valid titles in insertion order and ignore blank titles\n";
        return 1;
    }
    std::cout << "TaskService contracts passed\n";
    return 0;
}
"""

_HINTS = {
    "guard": "空白标题不能写入。请在调用存储前复用 S2 的 valid_title，注意空格和制表符。",
    "dispatch": "测试存储没有收到预期调用。请检查是否通过构造函数注入的对象保存原始标题。",
    "result": "标题合法但写入失败。请区分 StorageError 和 InvalidTitle，界面才能提示重试。",
    "append": "列表顺序不符合要求。连续新增两条任务后，第一条应该仍排在前面。",
}
_CLI = (
    ("普通标题", ["Buy milk"], 0, "Added: Buy milk\n", ""),
    ("空白标题", [" \t "], 2, "", "Invalid title\n"),
    ("缺少标题", [], 2, "", "Invalid title\n"),
    ("保存失败", ["--fail-save", "Buy milk"], 3, "", "Storage error\n"),
    ("无效输入优先", ["--fail-save", " "], 2, "", "Invalid title\n"),
)


def files(answers: dict) -> dict[str, str]:
    """Return only the changes relative to the checked S2 and S3 project."""
    if not isinstance(answers, dict) or answers.keys() != OPTIONS.keys():
        raise ValueError("请填写 S4 的四个代码位置。")
    implementation = TEMPLATE
    for key, options in OPTIONS.items():
        line = answers[key]
        if not isinstance(line, str) or len(line) > 320:
            raise ValueError(f"请检查 {key} 的代码行。")
        tokens = s2_build._TOKEN.findall(line)
        choice = next((item for item in options if s2_build._TOKEN.findall(item) == tokens), None)
        if choice is None:
            raise ValueError(f"请从本课提供的写法中补全 {key}。")
        implementation = implementation.replace(f"__{key}__", choice)
    return {"CMakeLists.txt": _CMAKE, "src/main.cpp": _MAIN, "src/task_service.cpp": implementation,
            "tests/task_service_test.cpp": _TEST}


def _project(answers: dict, base: dict[str, str]) -> dict[str, str]:
    # Validate the full inherited tree before creating any file in the temporary directory.
    s2 = s2_build.sources({field: choices[0] for field, choices in s2_build.OPTIONS.items()})
    required = {"include/task.hpp": s2["include/task.hpp"], "src/task.cpp": s2["src/task.cpp"],
                "include/task_design.hpp": s3_design.HEADER}
    if not isinstance(base, dict) or base != required:
        raise ValueError("前置文件与 S2、S3 的验收版本不一致，请先复核前置工程。")
    return {**required, **files(answers)}


def verify(answers: dict, base: dict[str, str]) -> dict:
    log = []

    def result(ok: bool, message: str) -> dict:
        return {"ok": ok, "message": message, "log": "\n".join(log)[-16000:]}

    try:
        project = _project(answers, base)
        configure, cmake, env = s2_build._tools()
        ctest = Path(cmake).with_name("ctest.exe" if os.name == "nt" else "ctest")
        if not ctest.is_file():
            return result(False, "未在 CMake 所在目录找到 CTest，请检查开发工具。")
        with tempfile.TemporaryDirectory(prefix="cppapplab-s4-") as folder:
            root = Path(folder)
            for name, source in project.items():
                path = root / name
                path.parent.mkdir(exist_ok=True)
                path.write_text(source, encoding="utf-8", newline="\n")
            if s2_build._run([*configure, "-DBUILD_TESTING=ON"], root, env, 45, log)[0]:
                return result(False, "CMake 配置失败，请核对工具链。")
            if s2_build._run([cmake, "--build", "build", "--parallel", "2"], root, env, 90, log)[0]:
                return result(False, "构建失败，请核对服务声明与实现并查看首条错误。")

            build = root / "build"
            code, out, err = s2_build._run([str(ctest), "--output-on-failure"], build, env, 30, log)
            binary = build / ("todo.exe" if os.name == "nt" else "todo")
            failures = []
            for label, args, expected, stdout, stderr in _CLI:
                actual = s2_build._run([str(binary), *args], root, env, 5, log)
                if actual != (expected, stdout, stderr):
                    failures.append(label)
                    log.append(f"[FAIL] {label}  预期 exit {expected} · {(stdout or stderr).strip()}")
                else:
                    log.append("[PASS] " + label)
            if code:
                for key, hint in _HINTS.items():
                    if f"[FAIL] {key}:" in out + err:
                        return result(False, hint)
                return result(False, "CTest 未通过，请对照服务测试日志检查预期结果。")
            # Older CTest versions also return zero when no tests were discovered.
            if "service.contracts" not in out or "cli.add" not in out:
                return result(False, "CTest 未运行全部验收用例，请检查测试注册与构建目录。")
            if "service.contracts" not in out or "cli.add" not in out:
                return result(False, "CTest 缺少服务或命令行测试，请检查配置。")
            if failures:
                return result(False, "、".join(failures) + "未通过，请核对命令行结果与退出码。")
            return result(True, "服务契约与 CTest 均通过，命令行 5/5 通过。")
    except ValueError as error:
        return result(False, str(error))
    except subprocess.TimeoutExpired:
        return result(False, "本轮构建或测试超时，请检查工具链后重试。")
    except OSError as error:
        return result(False, f"无法运行工程，请检查工具和临时目录权限。{error}")

#include "cppapplab/learning.hpp"

#include "cppapplab/app.hpp"
#include "cppapplab/process.hpp"
#include "cppapplab/progress.hpp"
#include "cppapplab/task.hpp"
#include "cppapplab/workspace.hpp"

#include <chrono>
#include <charconv>
#include <cctype>
#include <cstdlib>
#include <ctime>
#include <cstdint>
#include <filesystem>
#include <optional>
#include <fstream>
#include <iostream>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>
#include <cstdio>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <io.h>
#include "windows_state_io.hpp"
#else
#include <unistd.h>
#endif

namespace cppapplab {
namespace {

constexpr std::size_t kMaxLessonBytes = 64U * 1024U;
constexpr std::size_t kMaxHintBytes = 32U * 1024U;
constexpr std::size_t kMaxCompilerOutput = 128U * 1024U;
constexpr std::size_t kMaxProgramOutput = 16U * 1024U;

bool task_executable_here(const Task& task) {
#ifdef _WIN32
    // Normal Windows product builds expose all 25 native lessons. The staged
    // gate is retained only for the isolated migration regression harness and
    // is never set by the installed launcher or ordinary user environment.
    const char* diagnostic_gate = std::getenv("CPPAPPLAB_NATIVE_R1_DIAGNOSTIC_GATE");
    if (diagnostic_gate == nullptr || std::string_view(diagnostic_gate) != "1") {
        return true;
    }
    const char* w5 = std::getenv("CPPAPPLAB_NATIVE_R1_W5_CANDIDATE");
    const char* w6 = std::getenv("CPPAPPLAB_NATIVE_R1_W6_CANDIDATE");
    const char* w7_echo = std::getenv("CPPAPPLAB_NATIVE_R1_W7_ECHO_CANDIDATE");
    const char* w7_chat = std::getenv("CPPAPPLAB_NATIVE_R1_W7_CHAT_CANDIDATE");
    const char* w8_foundation = std::getenv("CPPAPPLAB_NATIVE_R1_W8_FOUNDATION_CANDIDATE");
    const bool w8_foundation_enabled = w8_foundation != nullptr && std::string_view(w8_foundation) == "1";
    const bool w7_chat_enabled = w7_chat != nullptr && std::string_view(w7_chat) == "1";
    const bool w7_echo_enabled = w7_echo != nullptr && std::string_view(w7_echo) == "1";
    const bool w5_enabled = w5 != nullptr && std::string_view(w5) == "1";
    const bool w6_enabled = w6 != nullptr && std::string_view(w6) == "1";
    const char* w9 = std::getenv("CPPAPPLAB_NATIVE_R1_W9_CANDIDATE");
    const bool w9_enabled = w9 != nullptr && std::string_view(w9) == "1";
    if (task.week <= 4U) {
        return true;
    }
    if (!w5_enabled) {
        return false;
    }
    if (task.id == "w5.system-lab") {
        return true;
    }
    if (!w6_enabled) {
        return false;
    }
    if (task.id == "w6.thread-pool") {
        return true;
    }
    if (!w7_echo_enabled) {
        return false;
    }
    if (task.id == "w7.tcp-echo") {
        return true;
    }
    if (!w7_chat_enabled) {
        return false;
    }
    if (task.id == "w7.tcp-chat") {
        return true;
    }
    return w8_foundation_enabled && (task.week == 8U || (w9_enabled && task.week == 9U));
#else
    (void)task;
    return true;
#endif
}

void require_task_environment(const Task& task) {
    if (!task_executable_here(task)) {
        throw std::invalid_argument(
            "Task requires Linux/WSL2: " + task.id +
            ". This task is disabled only in the staged Windows diagnostic session.");
    }
}

std::filesystem::path path_from_cli(std::string_view value) {
#ifdef _WIN32
    return std::filesystem::u8path(value.begin(), value.end());
#else
    return std::filesystem::path(value);
#endif
}

std::string tool_command(std::string_view tool) {
#ifdef _WIN32
    return std::string(tool) + ".exe";
#else
    return std::string(tool);
#endif
}

std::optional<std::string> native_package_sysroot() {
#ifdef _WIN32
    const auto root = windows_state_io::environment_path(L"CPPAPPLAB_NATIVE_SYSROOT");
    if (root.has_value()) {
        if (!root->is_absolute()) {
            throw std::runtime_error("Native package sysroot must be an absolute path.");
        }
        windows_state_io::require_directory(*root);
        if (!windows_state_io::regular_exists(*root / "include/wchar.h") ||
            !windows_state_io::regular_exists(*root / "include/windows.h")) {
            throw std::runtime_error("Native package sysroot is missing required Windows headers.");
        }
        return root->generic_u8string();
    }
#endif
    return std::nullopt;
}

void add_native_gcc_sysroot(std::vector<std::string>& arguments) {
    if (const auto sysroot = native_package_sysroot()) {
        arguments.insert(arguments.begin() + 1, "--sysroot=" + *sysroot);
    }
}

void log_native_package_sysroot(std::ostream& output) {
    if (const auto sysroot = native_package_sysroot()) {
        output << "Native compiler sysroot: " << *sysroot << '\n';
    }
}

std::filesystem::path learner_executable(const std::filesystem::path& directory) {
#ifdef _WIN32
    return directory / "learner_app.exe";
#else
    return directory / "learner_app";
#endif
}

bool interactive_console_available() {
#ifdef _WIN32
    return _isatty(_fileno(stdin)) != 0 && _isatty(_fileno(stdout)) != 0;
#else
    return ::isatty(STDIN_FILENO) != 0 && ::isatty(STDOUT_FILENO) != 0;
#endif
}

bool matches_expected_stdout(std::string_view actual, std::string_view expected) {
#ifdef _WIN32
    // Normalize only the Windows text-mode LF-to-CRLF conversion; all other bytes remain exact.
    std::string logical;
    logical.reserve(actual.size());
    for (std::size_t index = 0U; index < actual.size(); ++index) {
        if (actual[index] == '\r') {
            if (index + 1U >= actual.size() || actual[index + 1U] != '\n') {
                return false;
            }
            ++index;
            logical.push_back('\n');
        } else {
            logical.push_back(actual[index]);
        }
    }
    return logical == expected;
#else
    return actual == expected;
#endif
}

bool packaged_launcher_configured() {
#ifdef _WIN32
    return windows_state_io::environment_path(L"CPPAPPLAB_LAUNCH_COMMAND").has_value();
#else
    return std::getenv("CPPAPPLAB_LAUNCH_COMMAND") != nullptr;
#endif
}

std::string suggested_cli_command() {
#ifdef _WIN32
    const auto launcher = windows_state_io::environment_path(L"CPPAPPLAB_LAUNCH_COMMAND");
    if (launcher.has_value() && launcher->is_absolute() &&
        windows_state_io::regular_exists(*launcher)) {
        return "\"" + launcher->u8string() + "\"";
    }
    return "cppapplab.exe";
#else
    const char* launcher = std::getenv("CPPAPPLAB_LAUNCH_COMMAND");
    if (launcher != nullptr && launcher[0] != '\0') {
        const std::filesystem::path path(launcher);
        std::error_code ignored;
        if (path.is_absolute() && std::filesystem::is_regular_file(path, ignored) &&
            !std::filesystem::is_symlink(path, ignored)) {
            std::string result{"'"};
            for (const char character : path.u8string()) {
                if (character == '\'') {
                    result += "'\\''";
                } else {
                    result.push_back(character);
                }
            }
            result.push_back('\'');
            return result;
        }
    }
    return "./build/cppapplab";
#endif
}

std::string read_lesson_file(const std::filesystem::path& path, std::size_t max_bytes) {
#ifdef _WIN32
    return windows_state_io::read(path, max_bytes);
#else
    const auto status = std::filesystem::symlink_status(path);
    if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status)) {
        throw std::runtime_error("Course material must be a regular file: " + path.u8string());
    }

    const auto size = std::filesystem::file_size(path);
    if (size > max_bytes) {
        throw std::runtime_error("Course material exceeds the configured size limit.");
    }

    std::ifstream input(path, std::ios::binary);
    if (!input) {
        throw std::runtime_error("Cannot open course material: " + path.u8string());
    }

    std::string content{std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>()};
    if (!input.eof() && input.fail()) {
        throw std::runtime_error("Failed while reading course material.");
    }
    return content;
#endif
}

std::string extract_hint(const std::string& content, unsigned level) {
    const std::string heading = "## Hint " + std::to_string(level);
    const std::size_t heading_position = content.find(heading);
    if (heading_position == std::string::npos) {
        throw std::runtime_error("The requested hint level does not exist.");
    }

    const std::size_t body_start = content.find('\n', heading_position);
    if (body_start == std::string::npos) {
        return {};
    }

    const std::size_t next_heading = content.find("\n## Hint ", body_start + 1);
    const std::size_t body_end = next_heading == std::string::npos ? content.size() : next_heading;
    return content.substr(body_start + 1, body_end - body_start - 1);
}

void print_task_catalog() {
    std::cout << "CppAppLab · Available tasks\n\n";
    for (const Task& task : task_catalog()) {
        std::cout << task.id << "  |  " << task.title << "  |  W" << task.week;
        if (!task_executable_here(task)) {
            std::cout << "  |  Linux/WSL2 required";
        }
        if (!task.prerequisites.empty()) {
            std::cout << "  |  requires ";
            for (std::size_t index = 0; index < task.prerequisites.size(); ++index) {
                if (index != 0U) {
                    std::cout << ", ";
                }
                std::cout << task.prerequisites[index];
            }
        }
        std::cout << '\n';
    }
    std::cout << "\nStart or resume the next task with: cppapplab learn\n"
              << "Choose a task explicitly with: cppapplab learn <task-id>\n";
}

void ensure_real_directory(const std::filesystem::path& path) {
#ifdef _WIN32
    windows_state_io::ensure_directory(path);
#else
    if (std::filesystem::exists(path) || std::filesystem::is_symlink(path)) {
        const auto status = std::filesystem::symlink_status(path);
        if (!std::filesystem::is_directory(status) || std::filesystem::is_symlink(status)) {
            throw std::runtime_error("Refusing to use a non-directory or symlink: " +
                                     path.u8string());
        }
    } else {
        std::filesystem::create_directory(path);
    }
#endif
}

std::vector<std::string> diagnostic_excerpt(const std::string& output) {
    std::vector<std::string> selected;
    std::vector<std::string> recent;
    std::istringstream input(output);
    std::string line;

    while (std::getline(input, line)) {
        if (line.empty()) {
            continue;
        }
        recent.push_back(line);
        if (recent.size() > 6U) {
            recent.erase(recent.begin());
        }

        const bool relevant =
            line.find("[CppAppLab]") != std::string::npos ||
            line.find("error") != std::string::npos || line.find("Error") != std::string::npos ||
            line.find("warning:") != std::string::npos ||
            line.find("FAILED") != std::string::npos || line.find("Failed") != std::string::npos ||
            line.find("failed") != std::string::npos ||
            line.find("undefined reference") != std::string::npos ||
            line.find("not found") != std::string::npos ||
            line.find("No such file") != std::string::npos ||
            line.find("Expected bytes") != std::string::npos ||
            line.find("Actual bytes") != std::string::npos;
        if (relevant && selected.size() < 8U) {
            if (line.size() > 220U) {
                line = line.substr(0U, 217U) + "...";
            }
            selected.push_back(line);
        }
    }

    return selected.empty() ? recent : selected;
}

void print_check_guidance(const Workspace& workspace, bool passed, const std::string& log_output) {
    const std::string cli = suggested_cli_command();
    if (passed) {
        std::cout << "Next step: " << cli << " learn\n";
        return;
    }

    const auto diagnostics = diagnostic_excerpt(log_output);
    std::cout << "\nWhat needs attention:\n";
    if (diagnostics.empty()) {
        std::cout << "  The check did not pass. Open the full log for details.\n";
    } else {
        for (const auto& line : diagnostics) {
            std::cout << "  " << line << '\n';
        }
    }

    const auto log_path = workspace.root / ".cppapplab/last-check.log";
    std::cout << "\nSuggested next steps:\n"
              << "  1. Read the full log: cat \"" << log_path.u8string() << "\"\n"
              << "  2. Request a hint: " << cli << " hint \"" << workspace.root.u8string()
              << "\" 1\n"
              << "  3. Fix the listed source files and rerun: " << cli << " check \""
              << workspace.root.u8string() << "\"\n";
}

int check_exact_stdout_workspace(const std::filesystem::path& workspace_path) {
    const Workspace workspace = open_workspace(workspace_path);
    const Task& task = *workspace.task;

    if (task.acceptance_kind != AcceptanceKind::ExactStdout || task.source_files.size() != 1) {
        throw std::runtime_error("This task's acceptance runner is not implemented yet.");
    }

    const std::string fingerprint_before = source_fingerprint(task, workspace.root);

    const auto state_directory = workspace.root / ".cppapplab";
    ensure_real_directory(state_directory);

    const auto build_directory = state_directory / "build";
    ensure_real_directory(build_directory);

    const auto executable = learner_executable(build_directory);
    if (std::filesystem::exists(executable) || std::filesystem::is_symlink(executable)) {
        const auto status = std::filesystem::symlink_status(executable);
        if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status)) {
            throw std::runtime_error("Refusing to replace a non-regular build output.");
        }
        std::filesystem::remove(executable);
    }

#ifdef _WIN32
    const auto source = task.source_files.front();
    const std::string executable_argument =
        executable.lexically_relative(workspace.root).generic_string();
#else
    const auto source = workspace.root / task.source_files.front();
    const std::string executable_argument = executable.u8string();
#endif
    std::vector<std::string> compile_arguments{
        tool_command("g++"), "-std=c++17", "-Wall", "-Wextra", "-Wpedantic",
        "-Werror", "-g", source.generic_string(), "-o", executable_argument};
    add_native_gcc_sysroot(compile_arguments);

    std::ostringstream log;
    log_native_package_sysroot(log);
    log << "$ g++ -std=c++17 -Wall -Wextra -Wpedantic -Werror -g "
        << task.source_files.front().generic_string() << " -o .cppapplab/build/learner_app\n";

    const ProcessResult compilation = run_process(compile_arguments, workspace.root,
                                                  std::chrono::seconds(30), kMaxCompilerOutput);
    log << compilation.output;

    bool passed = false;
    if (compilation.timed_out) {
        log << "\n[CppAppLab] Compilation exceeded the 30-second time limit.\n";
    } else if (compilation.output_truncated) {
        log << "\n[CppAppLab] Compiler output exceeded the capture limit.\n";
    } else if (compilation.exit_code != 0) {
        log << "\n[CppAppLab] Compilation failed with exit code " << compilation.exit_code << ".\n";
    } else {
        log << "\n$ .cppapplab/build/learner_app\n";
        const ProcessResult execution = run_process({executable.u8string()}, workspace.root,
                                                    std::chrono::seconds(5), kMaxProgramOutput);
        log << execution.output;

        if (execution.timed_out) {
            log << "\n[CppAppLab] Program exceeded the 5-second time limit.\n";
        } else if (execution.output_truncated) {
            log << "\n[CppAppLab] Program output exceeded the capture limit.\n";
        } else if (execution.exit_code != 0) {
            log << "\n[CppAppLab] Program exited with code " << execution.exit_code << ".\n";
        } else if (!matches_expected_stdout(execution.output, task.expected_stdout)) {
            log << "\n[CppAppLab] Output did not match the task contract.\n"
                << "Expected bytes: " << task.expected_stdout.size() << '\n'
                << "Actual bytes: " << execution.output.size() << '\n';
        } else {
            passed = true;
        }
    }

    const std::string fingerprint_after = source_fingerprint(task, workspace.root);
    if (fingerprint_after != fingerprint_before) {
        passed = false;
        log << "\n[CppAppLab] Learner source changed while the check was running; "
               "this result is not accepted.\n";
    }

    Evidence evidence;
    evidence.task_id = task.id;
    evidence.fingerprint = fingerprint_before;
    evidence.passed = passed;
    evidence.tests_passed = passed ? 1U : 0U;
    evidence.tests_total = 1U;

    const auto now = std::chrono::system_clock::now();
    const std::time_t timestamp = std::chrono::system_clock::to_time_t(now);
    std::tm utc{};
#ifdef _WIN32
    const bool converted = ::gmtime_s(&utc, &timestamp) == 0;
#else
    const bool converted = ::gmtime_r(&timestamp, &utc) != nullptr;
#endif
    if (converted) {
        char formatted[32]{};
        if (std::strftime(formatted, sizeof(formatted), "%Y-%m-%dT%H:%M:%SZ", &utc) != 0) {
            evidence.timestamp = formatted;
        }
    }
    if (evidence.timestamp.empty()) {
        evidence.timestamp = "unknown";
    }

    write_evidence(workspace.root, evidence, log.str());
    write_progress(workspace.root, evidence);

    std::cout << "Task: " << task.id << '\n'
              << "Result: " << (passed ? "PASS" : "FAIL") << '\n'
              << "Acceptance: " << evidence.tests_passed << '/' << evidence.tests_total << '\n'
              << "Source fingerprint: " << evidence.fingerprint << '\n'
              << "Evidence: " << (workspace.root / ".cppapplab/evidence.txt").u8string() << '\n'
              << "Log: " << (workspace.root / ".cppapplab/last-check.log").u8string() << '\n';

    print_check_guidance(workspace, passed, log.str());
    return passed ? 0 : 1;
}

std::filesystem::path stage_declared_cpp_sources(const Task& task,
                                                 const std::filesystem::path& workspace_root,
                                                 const std::filesystem::path& build_directory) {
    const auto stage_directory = build_directory / "learner-source";
#ifdef _WIN32
    if (windows_state_io::entry_exists(stage_directory)) {
        windows_state_io::remove_tree(stage_directory);
    }
    windows_state_io::ensure_directory(stage_directory);
#else
    if (std::filesystem::exists(stage_directory) || std::filesystem::is_symlink(stage_directory)) {
        const auto status = std::filesystem::symlink_status(stage_directory);
        if (std::filesystem::is_symlink(status) || !std::filesystem::is_directory(status)) {
            throw std::runtime_error("Refusing to replace an unsafe learner staging path.");
        }
        std::filesystem::remove_all(stage_directory);
    }
    std::filesystem::create_directories(stage_directory);
#endif

    std::size_t staged_count = 0;
    for (const auto& relative_path : task.source_files) {
        // Stage declared implementation and interface files only. In particular,
        // W6's templated submit() must compile from the learner's own header.
        // Platform-owned dependencies such as W5 BoundedQueue are deliberately
        // omitted from the W6 task catalog and remain supplied by the fixture.
        if (relative_path.extension() != ".cpp" && relative_path.extension() != ".hpp") {
            continue;
        }

        const auto source = workspace_root / relative_path;
        const auto destination = stage_directory / relative_path;
#ifdef _WIN32
        windows_state_io::ensure_directory(destination.parent_path());
        windows_state_io::copy_file(source, destination);
#else
        std::filesystem::create_directories(destination.parent_path());
        std::filesystem::copy_file(source, destination);
#endif
        ++staged_count;
    }

    if (staged_count == 0U) {
        throw std::runtime_error("Task has no declared C++ implementation files to stage.");
    }
    return stage_directory;
}

bool process_succeeded(const ProcessResult& result) {
    return !result.timed_out && !result.output_truncated && result.exit_code == 0;
}

bool fixed_ctest_passed(const ProcessResult& result, unsigned expected_count) {
    if (!process_succeeded(result) || expected_count == 0U) {
        return false;
    }
    const auto count = std::to_string(expected_count);
    const std::string legacy = "100% tests passed, 0 tests failed out of " + count;
    const std::string modern = "100% tests passed out of " + count;
    std::istringstream output(result.output);
    for (std::string line; std::getline(output, line);) {
        const auto first = line.find_first_not_of(" \t\r");
        if (first == std::string::npos) {
            continue;
        }
        line = line.substr(first, line.find_last_not_of(" \t\r") - first + 1U);
        if (line == legacy || line == modern) {
            return true;
        }
    }
    return false;
}

#ifdef _WIN32
bool ascii_path(const std::filesystem::path& path) {
    for (const wchar_t character : path.native()) {
        if (character < 32 || character > 126 || character == L';') {
            return false;
        }
    }
    return true;
}

// MinGW and CMake's test discovery may use narrow paths internally even when
// their parent was launched with CreateProcessW. Keep build artifacts separate
// from the learner's Unicode source and progress paths.
std::filesystem::path native_build_root() {
    const auto configured =
        windows_state_io::environment_path(L"CPPAPPLAB_NATIVE_BUILD_ROOT");
    auto root = std::filesystem::absolute(
                    configured.has_value() ? *configured
                                           : std::filesystem::temp_directory_path() /
                                                 "CppAppLab-native-build")
                    .lexically_normal();
    if (!ascii_path(root)) {
        // A short alias is an optional convenience, never a prerequisite.
        // Create only the owned cache directory through our checked adapter.
        windows_state_io::ensure_directory(root);
        const DWORD required = GetShortPathNameW(root.c_str(), nullptr, 0U);
        if (required != 0U) {
            std::wstring alias(required, L'\0');
            const DWORD length = GetShortPathNameW(root.c_str(), alias.data(), required);
            if (length != 0U && length < required) {
                alias.resize(length);
                const std::filesystem::path candidate(alias);
                if (ascii_path(candidate) && std::filesystem::equivalent(root, candidate)) {
                    root = candidate;
                }
            }
        }
    }
    if (!ascii_path(root)) {
        throw std::runtime_error(
            "Native CMake needs an ASCII build-cache path. Set "
            "CPPAPPLAB_NATIVE_BUILD_ROOT to a writable local folder such as "
            "D:\\CppAppLabBuild. Your learner workspace and progress may remain Unicode.");
    }
    windows_state_io::ensure_directory(root);
    return root;
}

std::filesystem::path native_workspace_cache(const Workspace& workspace) {
    const std::string identity = workspace.root.u8string() + "\n" + workspace.task->id + "\n";
    std::uint64_t key = 14695981039346656037ULL;
    for (const unsigned char byte : identity) {
        key ^= byte;
        key *= 1099511628211ULL;
    }
    std::ostringstream name;
    name << workspace.task->id << '-' << std::hex << key;
    const auto cache = native_build_root() / name.str();
    const auto marker = cache / "workspace-owner.txt";
    if (!windows_state_io::entry_exists(cache)) {
        windows_state_io::create_directory_exclusive(cache);
        windows_state_io::atomic_write(marker, identity);
    }
    windows_state_io::require_directory(cache);
    if (!windows_state_io::regular_exists(marker) ||
        windows_state_io::read(marker, 64U * 1024U) != identity) {
        throw std::runtime_error(
            "Native build cache ownership does not match this workspace; refusing to reuse it.");
    }
    return cache;
}
#endif

std::filesystem::path build_directory_for(const Workspace& workspace) {
    const auto state_directory = workspace.root / ".cppapplab";
    if (workspace.task->acceptance_kind == AcceptanceKind::ExactStdout) {
        return state_directory / "build";
    }
#ifdef _WIN32
    return native_workspace_cache(workspace) / "build";
#else
    return state_directory / (workspace.task->id + "-build");
#endif
}

// Stage the trusted, platform-owned fixture, not learner CMakeLists or reference
// solutions. Preserve the original relative course/fixtures and cmake layout.
std::filesystem::path fixture_for_build(const Workspace& workspace,
                                        const std::filesystem::path& build_directory) {
    const auto fixture = data_root() / workspace.task->acceptance_fixture;
#ifdef _WIN32
    windows_state_io::require_directory(fixture);
    const auto platform_root = build_directory.parent_path() / "platform";
    if (windows_state_io::entry_exists(platform_root)) {
        windows_state_io::require_directory(platform_root);
        windows_state_io::remove_tree(platform_root);
    }
    const auto staged = platform_root / workspace.task->acceptance_fixture;
    windows_state_io::ensure_directory(staged);
    windows_state_io::copy_tree(fixture, staged);
    const auto stage_reference = [&](const char* dependency) {
        const auto source = data_root() / dependency;
        windows_state_io::require_directory(source);
        const auto destination = platform_root / dependency;
        // copy_tree requires the destination directory itself to exist;
        // creating only its parent still fails the native directory guard.
        windows_state_io::ensure_directory(destination);
        windows_state_io::copy_tree(source, destination);
    };
    // W8 server fixtures compose trusted Router and ThreadPool implementations.
    // The operational-load fixture additionally composes the fixed HTTP Server.
    // Preserve their relative CMake paths, never substituting learner files.
    const bool load_probe = workspace.task->id == "w8.http-operational-load";
    if (workspace.task->id == "w8.http-server" ||
        workspace.task->id == "w8.http-keep-alive" ||
        workspace.task->id == "w8.http-connection-guards" ||
        workspace.task->id == "w8.http-graceful-shutdown" ||
        workspace.task->id == "w8.http-observability" || load_probe) {

        stage_reference("labs/w8/router/reference");
        stage_reference("labs/w6/thread-pool/reference");
        if (load_probe) {
            stage_reference("labs/w8/http-server/reference");
        }
        // The HTTP server acceptance test includes this shared fixture helper
        // via ../../http_test_socket.hpp from course/fixtures/w8/http-server/tests.
        // Preserve that relative include topology in the isolated platform tree.
        const auto socket_helper = data_root() / "course/fixtures/w8/http_test_socket.hpp";
        if (!windows_state_io::regular_exists(socket_helper)) {
            throw std::runtime_error("HTTP test socket fixture header is missing.");
        }
        const auto helper_destination = platform_root / "course/fixtures/w8/http_test_socket.hpp";
        windows_state_io::ensure_directory(helper_destination.parent_path());
        windows_state_io::copy_file(socket_helper, helper_destination);
    }
    // A4 and A5 compile against fixed upstream parser/admission implementations.
    // Only these catalogued dependencies are staged; the current learner source
    // continues to be compiled from the learner workspace.
    if (workspace.task->id == "w9.http-hardening" || workspace.task->id == "w9.http-fuzzing") {
        stage_reference("labs/w9/http-chunked/reference");
        if (workspace.task->id == "w9.http-fuzzing") {
            stage_reference("labs/w9/http-hardening/reference");
            stage_reference("course/fixtures/w9/http-hardening/include");
        }
    }
    // Preserve trusted fixture-relative CMake helpers, including the
    // portable CLI smoke used by W6 and W8. Never copy learner CMake files.
    const auto scripts = platform_root / "cmake";
    windows_state_io::ensure_directory(scripts);
    for (const auto* name : {"AssertTodoCliWorkflow.cmake", "CppAppLabCliSmoke.cmake",
                             "AssertCliSmoke.cmake"}) {
        windows_state_io::copy_file(data_root() / "cmake" / name, scripts / name);
    }
    return staged;
#else
    (void)build_directory;
    const auto status = std::filesystem::symlink_status(fixture);
    if (!std::filesystem::is_directory(status) || std::filesystem::is_symlink(status)) {
        throw std::runtime_error("Platform acceptance fixture is missing or unsafe.");
    }
    return fixture;
#endif
}

void prepare_fixture_build_directory(const std::filesystem::path& path) {
#ifdef _WIN32
    if (windows_state_io::entry_exists(path)) {
        windows_state_io::require_directory(path);
        windows_state_io::remove_tree(path);
    }
    windows_state_io::create_directory_exclusive(path);
#else
    ensure_real_directory(path);
#endif
}

void add_native_cmake_profile(std::vector<std::string>& arguments) {
#ifdef _WIN32
    arguments.insert(arguments.end(), {"-G", "Ninja", "-DCMAKE_CXX_COMPILER=g++.exe"});
    if (const auto sysroot = native_package_sysroot()) {
        arguments.push_back("-DCMAKE_SYSROOT:PATH=" + *sysroot);
    }
#else
    (void)arguments;
#endif
}

std::filesystem::path fixture_process_directory(const Workspace& workspace,
                                                const std::filesystem::path& build_directory) {
#ifdef _WIN32
    (void)workspace;
    return build_directory;
#else
    (void)build_directory;
    return workspace.root;
#endif
}

std::filesystem::path build_fingerprint_path(const std::filesystem::path& build_directory) {
    return build_directory / "cppapplab-source.fingerprint";
}

void remove_build_fingerprint(const std::filesystem::path& path) {
#ifdef _WIN32
    windows_state_io::remove_file(path);
#else
    if (!std::filesystem::exists(path) && !std::filesystem::is_symlink(path)) {
        return;
    }
    const auto status = std::filesystem::symlink_status(path);
    if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status)) {
        throw std::runtime_error("Refusing to use an unsafe build fingerprint: " + path.u8string());
    }
    std::filesystem::remove(path);
#endif
}

void write_build_fingerprint(const std::filesystem::path& path, const std::string& fingerprint) {
#ifdef _WIN32
    windows_state_io::atomic_write(path, fingerprint + "\n");
#else
    remove_build_fingerprint(path);
    auto temporary = path;
    temporary += ".tmp";
    if (std::filesystem::is_symlink(temporary)) {
        throw std::runtime_error("Refusing to write through a build fingerprint symlink.");
    }
    {
        std::ofstream output(temporary, std::ios::binary | std::ios::trunc);
        if (!output) {
            throw std::runtime_error("Cannot create build fingerprint: " + temporary.u8string());
        }
        output << fingerprint << '\n';
        output.flush();
        if (!output) {
            throw std::runtime_error("Cannot write build fingerprint: " + temporary.u8string());
        }
    }
    std::error_code error;
    std::filesystem::rename(temporary, path, error);
    if (error) {
        std::filesystem::remove(temporary);
        throw std::runtime_error("Cannot publish build fingerprint: " + error.message());
    }
#endif
}

std::optional<std::string> read_build_fingerprint(const std::filesystem::path& path) {
#ifdef _WIN32
    if (!windows_state_io::regular_exists(path)) {
        return std::nullopt;
    }
    std::istringstream input(windows_state_io::read(path, 256U));
    std::string value;
    std::getline(input, value);
    return value;
#else
    if (!std::filesystem::exists(path) && !std::filesystem::is_symlink(path)) {
        return std::nullopt;
    }
    const auto status = std::filesystem::symlink_status(path);
    if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status) ||
        std::filesystem::file_size(path) > 256U) {
        throw std::runtime_error("Build fingerprint is missing, oversized, or unsafe.");
    }
    std::ifstream input(path, std::ios::binary);
    if (!input) {
        throw std::runtime_error("Cannot read build fingerprint: " + path.u8string());
    }
    std::string value;
    std::getline(input, value);
    if (!input.eof() && input.fail()) {
        throw std::runtime_error("Failed while reading build fingerprint.");
    }
    return value;
#endif
}

int build_exact_stdout_workspace(const Workspace& workspace) {
    const Task& task = *workspace.task;
    if (task.source_files.size() != 1U) {
        throw std::runtime_error("The direct-run build profile requires exactly one declared source file.");
    }
    const std::string fingerprint_before = source_fingerprint(task, workspace.root);
    const auto state_directory = workspace.root / ".cppapplab";
    ensure_real_directory(state_directory);
    const auto build_directory = build_directory_for(workspace);
    ensure_real_directory(build_directory);
    const auto stamp_path = build_fingerprint_path(build_directory);
    remove_build_fingerprint(stamp_path);

    const auto executable = learner_executable(build_directory);
    if (std::filesystem::exists(executable) || std::filesystem::is_symlink(executable)) {
        const auto status = std::filesystem::symlink_status(executable);
        if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status)) {
            throw std::runtime_error("Refusing to replace a non-regular build output.");
        }
        std::filesystem::remove(executable);
    }

#ifdef _WIN32
    const auto source = task.source_files.front();
    const std::string executable_argument =
        executable.lexically_relative(workspace.root).generic_string();
#else
    const auto source = workspace.root / task.source_files.front();
    const std::string executable_argument = executable.u8string();
#endif
    std::vector<std::string> arguments{
        tool_command("g++"), "-std=c++17", "-Wall", "-Wextra", "-Wpedantic",
        "-Werror", "-g", source.generic_string(), "-o", executable_argument};
    add_native_gcc_sysroot(arguments);
    log_native_package_sysroot(std::cout);
    std::cout << "$ g++ -std=c++17 -Wall -Wextra -Wpedantic -Werror -g "
              << task.source_files.front().generic_string()
              << " -o .cppapplab/build/learner_app\n";

    const ProcessResult compilation = run_process(
        arguments, workspace.root, std::chrono::seconds(30), kMaxCompilerOutput);
    std::cout << compilation.output;
    const std::string fingerprint_after = source_fingerprint(task, workspace.root);
    const bool passed = process_succeeded(compilation) && fingerprint_after == fingerprint_before;
    if (fingerprint_after != fingerprint_before) {
        std::cout << "\n[CppAppLab] Source changed during build; rebuild before running.\n";
    } else if (compilation.timed_out) {
        std::cout << "\n[CppAppLab] Compilation exceeded the 30-second time limit.\n";
    } else if (compilation.output_truncated) {
        std::cout << "\n[CppAppLab] Compiler output exceeded the capture limit.\n";
    } else if (compilation.exit_code != 0) {
        std::cout << "\n[CppAppLab] Compilation failed with exit code "
                  << compilation.exit_code << ".\n";
    }
    if (passed) {
        write_build_fingerprint(stamp_path, fingerprint_before);
    }
    std::cout << "Build result: " << (passed ? "PASS" : "FAIL") << '\n'
              << "Source fingerprint: " << fingerprint_before << '\n';
    return passed ? 0 : 1;
}

int build_cmake_gtest_workspace(const Workspace& workspace) {
    const Task& task = *workspace.task;
    if (task.expected_test_count == 0U) {
        throw std::runtime_error("This task has no configured CMake/GoogleTest build profile.");
    }
    const std::string fingerprint_before = source_fingerprint(task, workspace.root);
    const auto state_directory = workspace.root / ".cppapplab";
    ensure_real_directory(state_directory);
    const auto build_directory = build_directory_for(workspace);
    prepare_fixture_build_directory(build_directory);
    const auto stamp_path = build_fingerprint_path(build_directory);
    remove_build_fingerprint(stamp_path);

    const auto fixture = fixture_for_build(workspace, build_directory);

    const auto staged_sources = stage_declared_cpp_sources(task, workspace.root, build_directory);
    std::vector<std::string> configure_arguments{
        tool_command("cmake"), "-S", fixture.u8string(), "-B", build_directory.u8string(),
        "-DCMAKE_BUILD_TYPE=Debug",
        "-DCPPAPPLAB_LEARNER_SOURCE_DIR=" + staged_sources.u8string()};
    add_native_cmake_profile(configure_arguments);
    log_native_package_sysroot(std::cout);
    std::cout << "$ cmake -S " << fixture.u8string() << " -B " << build_directory.u8string()
              << " -DCPPAPPLAB_LEARNER_SOURCE_DIR=" << staged_sources.u8string() << '\n';

    const ProcessResult configure = run_process(
        configure_arguments, fixture_process_directory(workspace, build_directory), std::chrono::seconds(30), kMaxCompilerOutput);
    std::cout << configure.output;
    bool passed = process_succeeded(configure);
    if (passed) {
        std::cout << "\n$ cmake --build " << build_directory.u8string() << " --parallel 2\n";
        const ProcessResult build = run_process(
            {tool_command("cmake"), "--build", build_directory.u8string(), "--parallel", "2"},
            fixture_process_directory(workspace, build_directory), std::chrono::seconds(90), kMaxCompilerOutput);
        std::cout << build.output;
        passed = process_succeeded(build);
        if (build.timed_out) {
            std::cout << "\n[CppAppLab] Build exceeded the 90-second time limit.\n";
        } else if (build.output_truncated) {
            std::cout << "\n[CppAppLab] Build output exceeded the capture limit.\n";
        } else if (build.exit_code != 0) {
            std::cout << "\n[CppAppLab] CMake build failed with exit code "
                      << build.exit_code << ".\n";
        }
    } else if (configure.timed_out) {
        std::cout << "\n[CppAppLab] CMake configure exceeded the 30-second time limit.\n";
    } else if (configure.output_truncated) {
        std::cout << "\n[CppAppLab] CMake configure output exceeded the capture limit.\n";
    }

    const std::string fingerprint_after = source_fingerprint(task, workspace.root);
    if (fingerprint_after != fingerprint_before) {
        passed = false;
        std::cout << "\n[CppAppLab] Source changed during build; rebuild before running.\n";
    }
    if (passed) {
        write_build_fingerprint(stamp_path, fingerprint_before);
    }
    std::cout << "Build result: " << (passed ? "PASS" : "FAIL") << '\n'
              << "Source fingerprint: " << fingerprint_before << '\n';
    return passed ? 0 : 1;
}

int build_workspace(const std::filesystem::path& workspace_path) {
    const Workspace workspace = open_workspace(workspace_path);
    require_task_environment(*workspace.task);
    switch (workspace.task->acceptance_kind) {
        case AcceptanceKind::ExactStdout:
            return build_exact_stdout_workspace(workspace);
        case AcceptanceKind::CMakeGoogleTest:
            return build_cmake_gtest_workspace(workspace);
    }
    throw std::runtime_error("Unknown task build profile.");
}

void require_real_directory(const std::filesystem::path& path) {
#ifdef _WIN32
    windows_state_io::require_directory(path);
#else
    std::error_code error;
    const auto status = std::filesystem::symlink_status(path, error);
    if (status.type() == std::filesystem::file_type::not_found &&
        (!error || error == std::errc::no_such_file_or_directory)) {
        throw std::runtime_error(
            "Build is missing. Run 'cppapplab build <workspace-directory>' first.");
    }
    if (error || !std::filesystem::is_directory(status) || std::filesystem::is_symlink(status)) {
        throw std::runtime_error("Expected a real, non-symlink build directory: " + path.u8string());
    }
#endif
}

std::string require_current_build(const Workspace& workspace,
                                  const std::filesystem::path& build_directory) {
    require_real_directory(workspace.root / ".cppapplab");
    require_real_directory(build_directory);
    const auto stamp = read_build_fingerprint(build_fingerprint_path(build_directory));
    const std::string fingerprint = source_fingerprint(*workspace.task, workspace.root);
    if (!stamp.has_value() || *stamp != fingerprint) {
        throw std::runtime_error("Build is missing or stale. Save the current source and build again.");
    }
    return *stamp;
}

int run_exact_stdout_workspace(const Workspace& workspace) {
    const auto build_directory = build_directory_for(workspace);
    const std::string built_fingerprint = require_current_build(workspace, build_directory);
    const auto executable = learner_executable(build_directory);
    const auto status = std::filesystem::symlink_status(executable);
    if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status)) {
        throw std::runtime_error("The learner executable is missing or unsafe. Build the task first.");
    }

    std::cout << "$ .cppapplab/build/learner_app\n";
    const ProcessResult execution = run_process(
        {executable.u8string()}, workspace.root, std::chrono::seconds(5), kMaxProgramOutput);
    std::cout << execution.output;
    const bool unchanged = source_fingerprint(*workspace.task, workspace.root) == built_fingerprint;
    const bool passed = process_succeeded(execution) && unchanged;
    if (execution.timed_out) {
        std::cout << "\n[CppAppLab] Program exceeded the 5-second time limit.\n";
    } else if (execution.output_truncated) {
        std::cout << "\n[CppAppLab] Program output exceeded the capture limit.\n";
    } else if (execution.exit_code != 0) {
        std::cout << "\n[CppAppLab] Program exited with code " << execution.exit_code << ".\n";
    }
    if (!unchanged) {
        std::cout << "\n[CppAppLab] Source changed during execution; rebuild before running again.\n";
    }
    std::cout << "Run result: " << (passed ? "PASS" : "FAIL") << '\n';
    return passed ? 0 : 1;
}

int run_cmake_gtest_workspace(const Workspace& workspace) {
    const auto build_directory = build_directory_for(workspace);
    const std::string built_fingerprint = require_current_build(workspace, build_directory);
    const ProcessResult tests = run_process(
        {tool_command("ctest"), "--test-dir", build_directory.u8string(), "--output-on-failure"},
        fixture_process_directory(workspace, build_directory), std::chrono::seconds(45), kMaxCompilerOutput);
    std::cout << "$ ctest --test-dir " << build_directory.u8string() << " --output-on-failure\n"
              << tests.output;
    const bool unchanged = source_fingerprint(*workspace.task, workspace.root) == built_fingerprint;
    const bool passed = fixed_ctest_passed(tests, workspace.task->expected_test_count) && unchanged;
    if (tests.timed_out) {
        std::cout << "\n[CppAppLab] Test execution exceeded the 45-second time limit.\n";
    } else if (tests.output_truncated) {
        std::cout << "\n[CppAppLab] Test output exceeded the capture limit.\n";
    } else if (tests.exit_code != 0) {
        std::cout << "\n[CppAppLab] Test runner failed with exit code " << tests.exit_code << ".\n";
    }
    if (!unchanged) {
        std::cout << "\n[CppAppLab] Source changed during test execution; rebuild before running again.\n";
    }
    std::cout << "Run tests result: " << (passed ? "PASS" : "FAIL") << '\n';
    return passed ? 0 : 1;
}

struct ApplicationBuildProfile {
    std::vector<std::string> sources;
    bool link_threads{false};
    std::vector<std::string> platform_sources{};
    std::vector<std::string> platform_include_directories{};
};

std::optional<ApplicationBuildProfile> application_build_profile(const Task& task) {
    if (task.id == "w1.calculator") {
        return ApplicationBuildProfile{{"src/main.cpp", "src/calculator.cpp"}, false};
    }
    if (task.id == "w2.todo-cli") {
        return ApplicationBuildProfile{{"src/main.cpp", "src/todo.cpp"}, false};
    }
    if (task.id == "w3.task-manager" || task.id == "w4.quality-gate") {
        return ApplicationBuildProfile{{"src/main.cpp", "src/task.cpp", "src/task_manager.cpp"}, false};
    }
    if (task.id == "w5.system-lab") {
        return ApplicationBuildProfile{{"src/main.cpp", "src/process_runner.cpp"}, false};
    }
    if (task.id == "w6.thread-pool") {
        return ApplicationBuildProfile{{"src/main.cpp", "src/thread_pool.cpp"}, true};
    }
    if (task.id == "w7.tcp-echo") {
        return ApplicationBuildProfile{{"src/main.cpp", "src/tcp_echo.cpp"}, false};
    }
    if (task.id == "w7.tcp-chat") {
        return ApplicationBuildProfile{{"src/main.cpp", "src/tcp_chat.cpp"}, false};
    }
    if (task.id == "w8.http-protocol") {
        return ApplicationBuildProfile{{"src/main.cpp", "src/http_message.cpp"}, false};
    }
    if (task.id == "w8.static-files") {
        return ApplicationBuildProfile{
            {"src/main.cpp", "src/http_message.cpp", "src/static_file_handler.cpp"}, false};
    }
    if (task.id == "w8.http-parser") {
        return ApplicationBuildProfile{{"src/main.cpp", "src/http_request_parser.cpp"}, false};
    }
    if (task.id == "w8.router") {
        return ApplicationBuildProfile{
            {"src/main.cpp", "src/http_message.cpp", "src/http_request_parser.cpp",
             "src/static_file_handler.cpp", "src/router.cpp", "src/api_handlers.cpp",
             "src/dispatcher.cpp"}, false};
    }
    if (task.id == "w8.http-server") {
        return ApplicationBuildProfile{
            {"src/main.cpp", "src/http_server.cpp"},
            true,
            {"labs/w8/router/reference/src/http_message.cpp",
             "labs/w8/router/reference/src/http_request_parser.cpp",
             "labs/w8/router/reference/src/static_file_handler.cpp",
             "labs/w8/router/reference/src/router.cpp",
             "labs/w8/router/reference/src/api_handlers.cpp",
             "labs/w8/router/reference/src/dispatcher.cpp",
             "labs/w6/thread-pool/reference/src/thread_pool.cpp"},
            {"labs/w8/router/reference/include",
             "labs/w6/thread-pool/reference/include"}};
    }
    return std::nullopt;
}

std::filesystem::path application_build_directory(const Workspace& workspace) {
    return workspace.root / ".cppapplab" / "application";
}

std::filesystem::path application_fingerprint_path(const std::filesystem::path& directory) {
    return directory / "cppapplab-app-source.fingerprint";
}

#ifdef _WIN32
class ScopedEnvironmentValue {
   public:
    ScopedEnvironmentValue(const wchar_t* name, const std::filesystem::path& value)
        : name_(name), previous_(windows_state_io::environment_path(name)) {
        if (!SetEnvironmentVariableW(name_.c_str(), value.c_str())) {
            throw std::runtime_error("Cannot set application runtime environment.");
        }
    }

    ~ScopedEnvironmentValue() {
        (void)SetEnvironmentVariableW(name_.c_str(),
                                      previous_.has_value() ? previous_->c_str() : nullptr);
    }

    ScopedEnvironmentValue(const ScopedEnvironmentValue&) = delete;
    ScopedEnvironmentValue& operator=(const ScopedEnvironmentValue&) = delete;

   private:
    std::wstring name_;
    std::optional<std::filesystem::path> previous_;
};
#else
class ScopedEnvironmentValue {
   public:
    ScopedEnvironmentValue(std::string name, std::string value) : name_(std::move(name)) {
        if (const char* previous = std::getenv(name_.c_str())) {
            previous_ = previous;
            had_previous_ = true;
        }
        if (::setenv(name_.c_str(), value.c_str(), 1) != 0) {
            throw std::runtime_error("Cannot set application runtime environment.");
        }
    }

    ~ScopedEnvironmentValue() {
        if (had_previous_) {
            (void)::setenv(name_.c_str(), previous_.c_str(), 1);
        } else {
            (void)::unsetenv(name_.c_str());
        }
    }

    ScopedEnvironmentValue(const ScopedEnvironmentValue&) = delete;
    ScopedEnvironmentValue& operator=(const ScopedEnvironmentValue&) = delete;

   private:
    std::string name_;
    std::string previous_;
    bool had_previous_{false};
};
#endif

bool declared_source(const Task& task, const std::string& relative) {
    for (const auto& source : task.source_files) {
        if (source.generic_string() == relative) {
            return true;
        }
    }
    return false;
}

int build_application_workspace(const std::filesystem::path& workspace_path) {
    const Workspace workspace = open_workspace(workspace_path);
    const Task& task = *workspace.task;
    require_task_environment(task);
    const auto profile = application_build_profile(task);
    if (!profile.has_value()) {
        throw std::runtime_error("This task has no registered browser application profile.");
    }

    const std::string fingerprint_before = source_fingerprint(task, workspace.root);
    const auto state_directory = workspace.root / ".cppapplab";
    ensure_real_directory(state_directory);
    const auto build_directory = application_build_directory(workspace);
    ensure_real_directory(build_directory);
    const auto stamp_path = application_fingerprint_path(build_directory);
    remove_build_fingerprint(stamp_path);

    const auto executable = learner_executable(build_directory);
    if (std::filesystem::exists(executable) || std::filesystem::is_symlink(executable)) {
        const auto status = std::filesystem::symlink_status(executable);
        if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status)) {
            throw std::runtime_error("Refusing to replace a non-regular application build output.");
        }
        std::filesystem::remove(executable);
    }

    std::vector<std::string> arguments{
        tool_command("g++"), "-std=c++17", "-Wall", "-Wextra", "-Wpedantic", "-Werror", "-g"};
    add_native_gcc_sysroot(arguments);
    log_native_package_sysroot(std::cout);
    const auto include_directory = workspace.root / "include";
    if (std::filesystem::is_directory(include_directory) && !std::filesystem::is_symlink(include_directory)) {
        arguments.push_back("-I");
#ifdef _WIN32
        windows_state_io::require_directory(include_directory);
        arguments.push_back("include");
#else
        arguments.push_back(include_directory.u8string());
#endif
    }

    for (const std::string& relative : profile->platform_include_directories) {
        const std::filesystem::path relative_path(relative);
        if (relative_path.empty() || relative_path.is_absolute()) {
            throw std::runtime_error("Application platform include path must be relative.");
        }
        auto directory = data_root();
        for (const auto& component : relative_path) {
            if (component == "." || component == "..") {
                throw std::runtime_error("Application platform include path is unsafe.");
            }
            directory /= component;
            const auto status = std::filesystem::symlink_status(directory);
            if (std::filesystem::is_symlink(status)) {
                throw std::runtime_error("Application platform include path contains a symlink: " + relative);
            }
        }
        const auto status = std::filesystem::symlink_status(directory);
        if (!std::filesystem::is_directory(status) || std::filesystem::is_symlink(status)) {
            throw std::runtime_error("Application platform include directory is missing or unsafe: " + relative);
        }
        arguments.push_back("-I");
        arguments.push_back(directory.u8string());
    }

    for (const std::string& relative : profile->sources) {
        if (!declared_source(task, relative)) {
            throw std::runtime_error("Application profile references an undeclared learner source: " + relative);
        }
        const auto source = workspace.root / relative;
        const auto status = std::filesystem::symlink_status(source);
        if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status)) {
            throw std::runtime_error("Application source is missing or unsafe: " + relative);
        }
#ifdef _WIN32
        if (!windows_state_io::regular_exists(source)) {
            throw std::runtime_error("Application source is missing: " + relative);
        }
        arguments.push_back(std::filesystem::path(relative).generic_string());
#else
        arguments.push_back(source.u8string());
#endif
    }
    for (const std::string& relative : profile->platform_sources) {
        const std::filesystem::path relative_path(relative);
        if (relative_path.empty() || relative_path.is_absolute()) {
            throw std::runtime_error("Application platform source path must be relative.");
        }
        auto source = data_root();
        for (const auto& component : relative_path) {
            if (component == "." || component == "..") {
                throw std::runtime_error("Application platform source path is unsafe.");
            }
            source /= component;
            const auto status = std::filesystem::symlink_status(source);
            if (std::filesystem::is_symlink(status)) {
                throw std::runtime_error("Application platform source path contains a symlink: " + relative);
            }
        }
        const auto status = std::filesystem::symlink_status(source);
        if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status)) {
            throw std::runtime_error("Application platform source is missing or unsafe: " + relative);
        }
        arguments.push_back(source.u8string());
    }
    if (profile->link_threads) {
        arguments.push_back("-pthread");
    }
#ifdef _WIN32
    if (task.id == "w7.tcp-echo" || task.id == "w7.tcp-chat" || task.id == "w8.http-server") {
        arguments.push_back("-lws2_32");
    }
#endif
    arguments.push_back("-o");
#ifdef _WIN32
    arguments.push_back(executable.lexically_relative(workspace.root).generic_string());
#else
    arguments.push_back(executable.u8string());
#endif

    std::cout << "$ g++ -std=c++17 -Wall -Wextra -Wpedantic -Werror -g";
    if (profile->link_threads) {
        std::cout << " -pthread";
    }
    for (const std::string& relative : profile->sources) {
        std::cout << " " << relative;
    }
    for (const std::string& relative : profile->platform_sources) {
        std::cout << " [platform] " << relative;
    }
#ifdef _WIN32
    if (task.id == "w7.tcp-echo" || task.id == "w7.tcp-chat") {
        std::cout << " -lws2_32";
    }
#endif
    std::cout << " -o .cppapplab/application/learner_app\n";

    const ProcessResult compilation = run_process(
        arguments, workspace.root, std::chrono::seconds(60), kMaxCompilerOutput);
    std::cout << compilation.output;
    const std::string fingerprint_after = source_fingerprint(task, workspace.root);
    const bool passed = process_succeeded(compilation) && fingerprint_after == fingerprint_before;
    if (compilation.timed_out) {
        std::cout << "\n[CppAppLab] Application compilation exceeded the 60-second time limit.\n";
    } else if (compilation.output_truncated) {
        std::cout << "\n[CppAppLab] Application compiler output exceeded the capture limit.\n";
    } else if (compilation.exit_code != 0) {
        std::cout << "\n[CppAppLab] Application compilation failed with exit code "
                  << compilation.exit_code << ".\n";
    }
    if (fingerprint_after != fingerprint_before) {
        std::cout << "\n[CppAppLab] Source changed during application build; rebuild before running.\n";
    }
    if (passed) {
        write_build_fingerprint(stamp_path, fingerprint_before);
    }
    std::cout << "Application build result: " << (passed ? "PASS" : "FAIL") << '\n'
              << "Source fingerprint: " << fingerprint_before << '\n';
    return passed ? 0 : 1;
}

bool valid_positive_id(const std::string& value) {
    if (value.empty() || value.size() > 20U) {
        return false;
    }
    std::uint64_t parsed = 0U;
    const auto result = std::from_chars(value.data(), value.data() + value.size(), parsed);
    return result.ec == std::errc{} && result.ptr == value.data() + value.size() && parsed != 0U;
}

int run_application_workspace(const std::filesystem::path& workspace_path,
                              const std::vector<std::string>& requested) {
    const Workspace workspace = open_workspace(workspace_path);
    const Task& task = *workspace.task;
    require_task_environment(task);
    const auto profile = application_build_profile(task);
    if (!profile.has_value()) {
        throw std::runtime_error("This task has no registered browser application profile.");
    }
    if (requested.empty()) {
        throw std::invalid_argument("An application action is required.");
    }

    std::vector<std::string> application_arguments;
    std::string standard_input;
    const std::string& action = requested.front();
    if (task.id == "w1.calculator") {
        if (action != "calculate" || requested.size() != 4U) {
            throw std::invalid_argument("Calculator action requires: calculate <add|subtract|multiply|divide> <left> <right>.");
        }
        const std::string& operation = requested[1];
        if (operation != "add" && operation != "subtract" &&
            operation != "multiply" && operation != "divide") {
            throw std::invalid_argument("Unsupported calculator operation.");
        }
        for (std::size_t index = 2U; index < requested.size(); ++index) {
            if (requested[index].empty() || requested[index].size() > 128U ||
                requested[index].find_first_of("\r\n\t") != std::string::npos) {
                throw std::invalid_argument("Calculator operands must be short single-line values.");
            }
        }
        application_arguments = {operation, requested[2], requested[3]};
    } else if (task.id == "w2.todo-cli" || task.id == "w3.task-manager" ||
               task.id == "w4.quality-gate") {
        if (action == "list" && requested.size() == 1U) {
            application_arguments = {"list"};
        } else if (action == "add" && requested.size() == 2U) {
            const std::string& title = requested[1];
            if (title.empty() || title.size() > 200U ||
                title.find_first_of("\r\n\t") != std::string::npos) {
                throw std::invalid_argument("Todo title must be 1–200 characters on one line.");
            }
            application_arguments = {"add", title};
        } else if ((action == "done" || action == "remove") && requested.size() == 2U &&
                   valid_positive_id(requested[1])) {
            application_arguments = {action, requested[1]};
        } else {
            throw std::invalid_argument("Todo action must be add <title>, list, done <id>, or remove <id>.");
        }
    } else if (task.id == "w5.system-lab") {
        if (action != "echo" || requested.size() != 1U) {
            throw std::invalid_argument("System Lab supports only the fixed echo demonstration.");
        }
#ifdef _WIN32
        // Use a real Windows executable with ordinary argv semantics. cmd.exe
        // parses /c as shell text, which is incompatible with valid CRT quoting
        // strategies used by learner implementations. No shell is needed here.
        wchar_t system_directory[MAX_PATH]{};
        const UINT length = GetSystemDirectoryW(system_directory, MAX_PATH);
        if (length == 0U || length >= MAX_PATH) {
            throw std::runtime_error("Cannot locate the Windows system directory.");
        }
        application_arguments = {
            (std::filesystem::path(system_directory) / L"sort.exe").u8string(),
            "w5-demo.txt"};
#else
        application_arguments = {"/bin/echo", "CppAppLab W5 fixed process demo"};
#endif
    } else if (task.id == "w6.thread-pool") {
        if (action != "demo" || requested.size() != 1U) {
            throw std::invalid_argument("Thread-pool task supports only the fixed demo action.");
        }
    } else if (task.id == "w7.tcp-echo") {
        if (action != "client" || requested.size() != 3U) {
            throw std::invalid_argument("TCP Echo client requires: client <port> <message>.");
        }
        unsigned port = 0U;
        const auto parsed = std::from_chars(
            requested[1].data(), requested[1].data() + requested[1].size(), port);
        if (parsed.ec != std::errc{} || parsed.ptr != requested[1].data() + requested[1].size() ||
            port == 0U || port > 65535U) {
            throw std::invalid_argument("TCP Echo client port must be in the range 1..65535.");
        }
        const std::string& message = requested[2];
        if (message.empty() || message.size() > 1024U ||
            message.find_first_of("\r\n\t") != std::string::npos ||
            message.find('\0') != std::string::npos) {
            throw std::invalid_argument("TCP Echo message must be 1..1024 bytes on one line.");
        }
        application_arguments = {"client", requested[1], message};
    } else if (task.id == "w8.http-protocol") {
        if (action == "parse-line" && requested.size() == 2U) {
            const auto& request_line = requested[1];
            if (request_line.empty() || request_line.size() > 512U ||
                request_line.find_first_of("\r\n\t") != std::string::npos) {
                throw std::invalid_argument("HTTP request line must be short, non-empty and single-line.");
            }
            application_arguments = {"parse-line", request_line};
        } else if (action == "response" && requested.size() == 1U) {
            application_arguments = {"response"};
        } else {
            throw std::invalid_argument("HTTP protocol action must be parse-line <request-line> or response.");
        }
    } else if (task.id == "w8.static-files") {
        if (action != "handle" || requested.size() != 3U) {
            throw std::invalid_argument("Static-files action requires handle <GET|HEAD|POST> <target>.");
        }
        const auto& method = requested[1];
        const auto& target = requested[2];
        if (method != "GET" && method != "HEAD" && method != "POST") {
            throw std::invalid_argument("Static-files method is not registered.");
        }
        if (target.empty() || target.size() > 512U ||
            target.find_first_of("\r\n\t") != std::string::npos) {
            throw std::invalid_argument("Static-files target must be short, non-empty and single-line.");
        }
        application_arguments = {"handle", method, target};
    } else if (task.id == "w8.http-parser" || task.id == "w8.router") {
        const std::string expected_action =
            task.id == "w8.http-parser" ? "parse" : "dispatch";
        if (action != expected_action || requested.size() != 2U) {
            throw std::invalid_argument("This HTTP tool requires one bounded request payload.");
        }
        standard_input = requested[1];
        constexpr std::size_t kMaxHttpInputBytes = 256U * 1024U;
        if (standard_input.empty() || standard_input.size() > kMaxHttpInputBytes ||
            standard_input.find('\0') != std::string::npos) {
            throw std::invalid_argument("HTTP request input must be non-empty and at most 256 KiB.");
        }
        application_arguments = {"parse-stdin"};
    } else {
        throw std::runtime_error("The registered application profile is not enabled for this task yet.");
    }

    const auto build_directory = application_build_directory(workspace);
    ensure_real_directory(workspace.root / ".cppapplab");
    ensure_real_directory(build_directory);
    const auto stamp = read_build_fingerprint(application_fingerprint_path(build_directory));
    const std::string fingerprint = source_fingerprint(task, workspace.root);
    if (!stamp.has_value() || *stamp != fingerprint) {
        throw std::runtime_error("Application build is missing or stale. Build the current source first.");
    }

    const auto executable = learner_executable(build_directory);
    const auto executable_status = std::filesystem::symlink_status(executable);
    if (!std::filesystem::is_regular_file(executable_status) ||
        std::filesystem::is_symlink(executable_status)) {
        throw std::runtime_error("The learner application is missing or unsafe. Build the task first.");
    }

    const auto runtime_directory = build_directory / "runtime";
    ensure_real_directory(runtime_directory);
#ifdef _WIN32
    if (task.id == "w5.system-lab") {
        // A one-line file makes the real sort.exe child deterministic and
        // exercises the learner's process capture without invoking a shell.
        const auto sample_path = runtime_directory / "w5-demo.txt";
        constexpr std::string_view sample_text = "CppAppLab W5 fixed process demo\r\n";
        if (std::filesystem::exists(sample_path) || std::filesystem::is_symlink(sample_path)) {
            const auto status = std::filesystem::symlink_status(sample_path);
            if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status) ||
                std::filesystem::file_size(sample_path) != sample_text.size()) {
                throw std::runtime_error("The System Lab demo input is unsafe or modified.");
            }
            std::ifstream sample(sample_path, std::ios::binary);
            const std::string contents((std::istreambuf_iterator<char>(sample)),
                                       std::istreambuf_iterator<char>());
            if (contents != sample_text) {
                throw std::runtime_error("The System Lab demo input is modified.");
            }
        } else {
            std::ofstream sample(sample_path, std::ios::binary | std::ios::trunc);
            sample << sample_text;
            sample.flush();
            if (!sample) {
                throw std::runtime_error("Cannot write the System Lab demo input.");
            }
        }
    }
#endif
    if (task.id == "w8.static-files" || task.id == "w8.router") {
        const auto document_root = runtime_directory / "www";
        ensure_real_directory(document_root);
        const auto sample_index = document_root / "index.html";
        if (std::filesystem::exists(sample_index) || std::filesystem::is_symlink(sample_index)) {
            const auto status = std::filesystem::symlink_status(sample_index);
            if (!std::filesystem::is_regular_file(status) || std::filesystem::is_symlink(status)) {
                throw std::runtime_error("The application document-root sample is unsafe.");
            }
        } else {
            std::ofstream sample(sample_index, std::ios::binary | std::ios::trunc);
            if (!sample) {
                throw std::runtime_error("Cannot create the application document-root sample.");
            }
            sample << "CppAppLab local document root\n";
            sample.flush();
            if (!sample) {
                throw std::runtime_error("Cannot write the application document-root sample.");
            }
        }
    }
    if (task.id == "w2.todo-cli" || task.id == "w3.task-manager" ||
        task.id == "w4.quality-gate") {
#ifdef _WIN32
        // The child runs in runtime_directory; its ordinary narrow argv/getenv
        // need not encode the Unicode learner workspace's absolute path.
        ScopedEnvironmentValue todo_file(L"CPPAPPLAB_TODO_FILE", std::filesystem::path("todos.tsv"));
#else
        ScopedEnvironmentValue todo_file(
            "CPPAPPLAB_TODO_FILE", (runtime_directory / "todos.tsv").u8string());
#endif
        std::vector<std::string> command{executable.u8string()};
        command.insert(command.end(), application_arguments.begin(), application_arguments.end());
        const ProcessResult result = run_process(
            command, runtime_directory, std::chrono::seconds(10), kMaxProgramOutput);
        std::cout << result.output;
        const bool unchanged = source_fingerprint(task, workspace.root) == fingerprint;
        const bool passed = process_succeeded(result) && unchanged;
        if (result.timed_out) {
            std::cout << "\n[CppAppLab] Application exceeded the 10-second time limit.\n";
        } else if (result.output_truncated) {
            std::cout << "\n[CppAppLab] Application output exceeded the capture limit.\n";
        }
        if (!unchanged) {
            std::cout << "\n[CppAppLab] Source changed during application execution.\n";
        }
        std::cout << "Application result: " << (passed ? "PASS" : "FAIL") << '\n';
        return passed ? 0 : 1;
    }

    std::vector<std::string> command{executable.u8string()};
    command.insert(command.end(), application_arguments.begin(), application_arguments.end());
    const ProcessResult result = run_process(
        command, runtime_directory, std::chrono::seconds(10), kMaxProgramOutput, standard_input);
    std::cout << result.output;
    const bool unchanged = source_fingerprint(task, workspace.root) == fingerprint;
    const bool passed = process_succeeded(result) && unchanged;
    if (result.timed_out) {
        std::cout << "\n[CppAppLab] Application exceeded the 10-second time limit.\n";
    } else if (result.output_truncated) {
        std::cout << "\n[CppAppLab] Application output exceeded the capture limit.\n";
    }
    if (!unchanged) {
        std::cout << "\n[CppAppLab] Source changed during application execution.\n";
    }
    std::cout << "Application result: " << (passed ? "PASS" : "FAIL") << '\n';
    return passed ? 0 : 1;
}

int run_workspace(const std::filesystem::path& workspace_path) {
    const Workspace workspace = open_workspace(workspace_path);
    require_task_environment(*workspace.task);
    switch (workspace.task->acceptance_kind) {
        case AcceptanceKind::ExactStdout:
            return run_exact_stdout_workspace(workspace);
        case AcceptanceKind::CMakeGoogleTest:
            return run_cmake_gtest_workspace(workspace);
    }
    throw std::runtime_error("Unknown task run profile.");
}

int check_cmake_gtest_workspace(const std::filesystem::path& workspace_path) {
    const Workspace workspace = open_workspace(workspace_path);
    const Task& task = *workspace.task;
    if (task.acceptance_kind != AcceptanceKind::CMakeGoogleTest || task.expected_test_count == 0U) {
        throw std::runtime_error(
            "This task has no configured CMake/GoogleTest acceptance contract.");
    }

    const std::string fingerprint_before = source_fingerprint(task, workspace.root);
    const auto state_directory = workspace.root / ".cppapplab";
    ensure_real_directory(state_directory);
    const auto build_directory = build_directory_for(workspace);
    prepare_fixture_build_directory(build_directory);

    std::ostringstream log;
    unsigned tests_passed = 0U;
    const unsigned tests_total = task.expected_test_count;
    bool passed = false;

    const auto fixture = fixture_for_build(workspace, build_directory);

    const auto staged_sources = stage_declared_cpp_sources(task, workspace.root, build_directory);

    std::vector<std::string> configure_arguments{
        tool_command("cmake"),
        "-S",
        fixture.u8string(),
        "-B",
        build_directory.u8string(),
        "-DCMAKE_BUILD_TYPE=Debug",
        "-DCPPAPPLAB_LEARNER_SOURCE_DIR=" + staged_sources.u8string()};
    add_native_cmake_profile(configure_arguments);
    log_native_package_sysroot(log);
    log << "$ cmake -S " << fixture.u8string() << " -B " << build_directory.u8string()
        << " -DCPPAPPLAB_LEARNER_SOURCE_DIR=" << staged_sources.u8string() << '\n';

    const ProcessResult configure = run_process(configure_arguments, fixture_process_directory(workspace, build_directory),
                                                std::chrono::seconds(30), kMaxCompilerOutput);
    log << configure.output;

    const bool configured = process_succeeded(configure);
    if (!configured) {
        log << "\n[CppAppLab] CMake configure failed or exceeded its resource limit.\n";
    }

    bool built = false;
    if (configured) {
        const ProcessResult build =
            run_process({tool_command("cmake"), "--build", build_directory.u8string(), "--parallel", "2"},
                        fixture_process_directory(workspace, build_directory), std::chrono::seconds(90), kMaxCompilerOutput);
        log << "\n$ cmake --build " << build_directory.u8string() << " --parallel 2\n"
            << build.output;
        built = process_succeeded(build);
        if (!built) {
            log << "\n[CppAppLab] Platform-owned fixture build failed or exceeded its resource "
                   "limit.\n";
        }
    }

    bool acceptance_tests_passed = false;
    if (built) {
        const ProcessResult ctest =
            run_process({tool_command("ctest"), "--test-dir", build_directory.u8string(), "--output-on-failure"},
                        fixture_process_directory(workspace, build_directory), std::chrono::seconds(45), kMaxCompilerOutput);
        log << "\n$ ctest --test-dir " << build_directory.u8string() << " --output-on-failure\n"
            << ctest.output;

        acceptance_tests_passed = fixed_ctest_passed(ctest, task.expected_test_count);

        if (acceptance_tests_passed) {
            tests_passed = task.expected_test_count;
        } else {
            log << "\n[CppAppLab] Fixed acceptance test count/result did not match the task "
                   "contract.\n";
        }
    }

    const std::string fingerprint_after = source_fingerprint(task, workspace.root);
    if (fingerprint_after != fingerprint_before) {
        log << "\n[CppAppLab] Learner source changed while the check was running; "
               "the result is not accepted.\n";
    } else {
        passed = configured && built && acceptance_tests_passed && tests_passed == tests_total;
    }

    Evidence evidence;
    evidence.task_id = task.id;
    evidence.fingerprint = fingerprint_before;
    evidence.passed = passed;
    evidence.tests_passed = tests_passed;
    evidence.tests_total = tests_total;

    const auto now = std::chrono::system_clock::now();
    const std::time_t timestamp = std::chrono::system_clock::to_time_t(now);
    std::tm utc{};
#ifdef _WIN32
    const bool converted = ::gmtime_s(&utc, &timestamp) == 0;
#else
    const bool converted = ::gmtime_r(&timestamp, &utc) != nullptr;
#endif
    if (converted) {
        char formatted[32]{};
        if (std::strftime(formatted, sizeof(formatted), "%Y-%m-%dT%H:%M:%SZ", &utc) != 0) {
            evidence.timestamp = formatted;
        }
    }
    if (evidence.timestamp.empty()) {
        evidence.timestamp = "unknown";
    }

    write_evidence(workspace.root, evidence, log.str());
    write_progress(workspace.root, evidence);

    std::cout << "Task: " << task.id << '\n'
              << "Result: " << (passed ? "PASS" : "FAIL") << '\n'
              << "Acceptance: " << evidence.tests_passed << '/' << evidence.tests_total << '\n'
              << "Source fingerprint: " << evidence.fingerprint << '\n'
              << "Evidence: " << (workspace.root / ".cppapplab/evidence.txt").u8string() << '\n'
              << "Log: " << (workspace.root / ".cppapplab/last-check.log").u8string() << '\n';

    print_check_guidance(workspace, passed, log.str());
    return passed ? 0 : 1;
}

int check_workspace(const std::filesystem::path& workspace_path) {
    const Workspace workspace = open_workspace(workspace_path);
    require_task_environment(*workspace.task);
    switch (workspace.task->acceptance_kind) {
        case AcceptanceKind::ExactStdout:
            return check_exact_stdout_workspace(workspace_path);
        case AcceptanceKind::CMakeGoogleTest:
            return check_cmake_gtest_workspace(workspace_path);
    }
    throw std::runtime_error("Unknown task acceptance kind.");
}

int show_status(const std::filesystem::path& workspace_path) {
    const Workspace workspace = open_workspace(workspace_path);
    const auto evidence = read_evidence(workspace.root);

    std::cout << "Workspace: " << workspace.root.u8string() << '\n'
              << "Task: " << workspace.task->id << '\n';

    if (!evidence.has_value()) {
        std::cout << "Status: NOT CHECKED\n"
                  << "Run: cppapplab check \"" << workspace.root.u8string() << "\"\n";
        return 0;
    }

    const std::string current_fingerprint = source_fingerprint(*workspace.task, workspace.root);

    if (evidence->task_id != workspace.task->id) {
        throw std::runtime_error("Evidence task ID does not match this workspace.");
    }

    if (evidence->fingerprint != current_fingerprint) {
        std::cout << "Last recorded result: STALE\n"
                  << "Previous result: " << (evidence->passed ? "PASS" : "FAIL") << '\n'
                  << "Previous source: " << evidence->fingerprint << '\n'
                  << "Current source:  " << current_fingerprint << '\n'
                  << "The source changed after the last check; rerun check.\n";
        return 0;
    }

    std::cout << "Last recorded result: " << (evidence->passed ? "PASS" : "FAIL") << '\n'
              << "Acceptance: " << evidence->tests_passed << '/' << evidence->tests_total << '\n'
              << "Checked at: " << evidence->timestamp << '\n'
              << "Source fingerprint: " << evidence->fingerprint << '\n'
              << "Note: local evidence is a navigation record, not a certificate; "
                 "rerun check to verify the current source.\n";
    return 0;
}

int show_next(const std::filesystem::path& workspace_path) {
    const Workspace workspace = open_workspace(workspace_path);
    if (!has_current_pass(workspace.task->id)) {
        std::cout << "Current task does not have a current PASS in course progress.\n"
                  << "Complete the task and run cppapplab check first.\n";
        return 1;
    }

    std::cout << "Current task has a current PASS: " << workspace.task->id << '\n';
    bool found_current = false;
    for (const Task& candidate : task_catalog()) {
        if (candidate.id == workspace.task->id) {
            found_current = true;
            continue;
        }
        if (!found_current) {
            continue;
        }

        if (!task_executable_here(candidate)) {
            std::cout << "Next task requires Linux/WSL2: " << candidate.id << '\n';
            return 0;
        }
        std::string missing_prerequisite;
        if (prerequisites_satisfied(candidate, &missing_prerequisite)) {
            std::cout << "Next available task: " << candidate.id << " · " << candidate.title << '\n'
                      << "Continue with: cppapplab learn\n"
                      << "Or choose it explicitly: cppapplab learn " << candidate.id << '\n';
            std::cout << "Course progress is saved independently of this workspace.\n";
            return 0;
        }

        std::cout << "Next task is locked: " << candidate.id << " requires a current PASS for "
                  << missing_prerequisite << ".\n";
    }

    std::cout << "No later task is currently available.\n";
    return 0;
}

int show_progress() {
    std::cout << "CppAppLab · Course progress\n\n";
    for (const Task& task : task_catalog()) {
        const auto record = read_progress(task.id);
        std::string state;
        std::string detail;

        if (!task_executable_here(task)) {
            state = "LINUX/WSL2 REQUIRED";
            detail = "not executable in native Windows";
        } else if (!record.has_value()) {
            std::string missing_prerequisite;
            if (prerequisites_satisfied(task, &missing_prerequisite)) {
                state = "NOT STARTED";
            } else {
                state = "LOCKED";
                detail = "requires " + missing_prerequisite;
            }
        } else if (has_current_pass(task.id)) {
            state = "PASSED";
            detail = record->checked ? record->evidence.timestamp
                                     : "another workspace has a current PASS";
        } else if (!record->checked) {
            state = "IN PROGRESS";
            detail = record->workspace_root.u8string();
        } else if (record->evidence.passed) {
            state = "STALE";
            detail = "source changed or saved workspace is unavailable";
        } else {
            state = "NEEDS WORK";
            detail = record->evidence.timestamp;
        }

        std::cout << '[' << state << "] " << task.id << " · " << task.title;
        if (!detail.empty()) {
            std::cout << "  (" << detail << ')';
        }
        std::cout << '\n';
    }
    std::cout << "\nProgress records are local navigation data, not certificates.\n";
    return 0;
}

int resume_task(std::string_view task_id) {
    const auto record = read_progress(task_id);
    if (!record.has_value()) {
        std::cout << "No saved workspace record exists for task " << task_id << ".\n";
        return 1;
    }

    try {
        const Workspace workspace = open_workspace(record->workspace_root);
        if (workspace.task->id != task_id) {
            throw std::runtime_error("Saved workspace belongs to a different task.");
        }
        std::cout << "Resuming task: " << workspace.task->id << '\n'
                  << "Workspace: " << workspace.root.u8string() << '\n';
        return show_status(workspace.root);
    } catch (const std::exception& error) {
        std::cout << "Saved workspace is unavailable: " << record->workspace_root.u8string() << '\n'
                  << "Reason: " << error.what() << '\n'
                  << "Create a new workspace with cppapplab start if the original was moved or "
                     "deleted.\n";
        return 2;
    }
}

std::filesystem::path default_workspace_root(const Task& task) {
#ifdef _WIN32
    const auto home = windows_state_io::environment_path(L"USERPROFILE");
    if (!home.has_value()) {
        throw std::runtime_error(
            "USERPROFILE is not set; use the explicit start command or configure a Windows user profile.");
    }
    return *home / "cppapplab-work" / task.id;
#else
    const char* home = std::getenv("HOME");
    if (home == nullptr || home[0] == '\0') {
        throw std::runtime_error(
            "HOME is not set; use the explicit start command or set HOME before using learn.");
    }
    return std::filesystem::path(home) / "cppapplab-work" / task.id;
#endif
}

bool workspace_path_is_occupied(const std::filesystem::path& path) {
#ifdef _WIN32
    return windows_state_io::entry_exists(path);
#else
    return std::filesystem::exists(path) || std::filesystem::is_symlink(path);
#endif
}

std::optional<Workspace> find_existing_workspace(const Task& task) {
    const auto saved = read_progress(task.id);
    if (saved.has_value()) {
        try {
            const Workspace workspace = open_workspace(saved->workspace_root);
            if (workspace.task->id == task.id) {
                return workspace;
            }
        } catch (const std::exception& error) {
            std::cout << "Saved workspace could not be reopened; its files are left untouched.\n"
                      << "Reason: " << error.what() << '\n';
        }
    }

    const auto default_root = default_workspace_root(task);
    if (workspace_path_is_occupied(default_root)) {
        try {
            const Workspace workspace = open_workspace(default_root);
            if (workspace.task->id == task.id) {
                return workspace;
            }
        } catch (const std::exception&) {
            // An unrelated or invalid directory is never overwritten. A new suffix is used.
        }
    }
    return std::nullopt;
}

std::filesystem::path next_available_workspace_root(const Task& task) {
    const auto base = default_workspace_root(task);
    if (!workspace_path_is_occupied(base)) {
        return base;
    }

    for (unsigned suffix = 2U; suffix < 10000U; ++suffix) {
        auto candidate = base;
        candidate += "-" + std::to_string(suffix);
        if (!workspace_path_is_occupied(candidate)) {
            return candidate;
        }
    }
    throw std::runtime_error("Cannot find an unused workspace directory for task " + task.id + ".");
}

int guided_learn(std::string_view requested_task_id) {
    const Task* selected = nullptr;
    if (!requested_task_id.empty()) {
        selected = find_task(requested_task_id);
        if (selected == nullptr) {
            throw std::invalid_argument("Unknown task ID: " + std::string(requested_task_id));
        }

        require_task_environment(*selected);
        std::string missing_prerequisite;
        if (!prerequisites_satisfied(*selected, &missing_prerequisite)) {
            throw std::invalid_argument("Task is locked: complete " + missing_prerequisite +
                                        " and pass its current acceptance check first.");
        }
    } else {
        for (const Task& task : task_catalog()) {
            if (!task_executable_here(task) || has_current_pass(task.id)) {
                continue;
            }
            if (prerequisites_satisfied(task)) {
                selected = &task;
                break;
            }
        }
        if (selected == nullptr) {
#ifdef _WIN32
            std::cout << "No unpassed task is enabled in this staged Windows diagnostic session.\n";
#endif
            std::cout << "No unpassed task is currently available.\n"
                      << "Run 'cppapplab progress' to review the course, or choose a task with "
                         "'cppapplab learn <task-id>'.\n";
            return 0;
        }
    }

    std::optional<Workspace> existing = find_existing_workspace(*selected);
    const bool resumed = existing.has_value();
    Workspace workspace;
    if (existing.has_value()) {
        workspace = *existing;
    } else {
        workspace = create_workspace(*selected, next_available_workspace_root(*selected));
        register_workspace(workspace.root);
    }

    std::cout << "CppAppLab · Guided learning\n\n"
              << (resumed ? "Resuming your saved workspace\n" : "Created your learner workspace\n")
              << "Task: " << selected->id << " · " << selected->title << '\n'
              << "Workspace: " << workspace.root.u8string() << "\n\n"
              << "Files in this task:\n";
    for (const auto& source : selected->source_files) {
        std::cout << "  - " << source.generic_string() << '\n';
    }

    if (packaged_launcher_configured()) {
        std::cout << "提示：教程中 ./build/cppapplab 示例适用于源码版本；请使用页面底部自动生成的学习包命令。\n";
    }
    std::cout << "\n--- Task guide ---\n";
    const auto lesson = data_root() / selected->lesson_path;
    std::cout << read_lesson_file(lesson, kMaxLessonBytes);
    const std::string cli = suggested_cli_command();
    std::cout << "\n--- Your next steps ---\n"
              << "0. 中文学习路线与常见问题：" << cli << " guide\n"
              << "1. Open the workspace in your editor. VS Code users can run:\n"
              << "   code \"" << workspace.root.u8string() << "\"\n"
              << "2. If you need help, request the first hint:\n"
              << "   " << cli << " hint \"" << workspace.root.u8string() << "\" 1\n"
              << "3. When your implementation is ready, run the fixed acceptance check:\n"
              << "   " << cli << " check \"" << workspace.root.u8string() << "\"\n"
              << "4. After PASS, continue with the next available task:\n"
              << "   " << cli << " learn\n\n"
              << "Your workspace and progress are saved between sessions. "
                 "Running 'learn' again resumes an incomplete task; after PASS it advances to the "
                 "next task.\n";
    return 0;
}

std::string task_state_label(const Task& task) {
    if (!task_executable_here(task)) {
        return "LINUX/WSL2 REQUIRED";
    }
    if (has_current_pass(task.id)) {
        return "PASSED";
    }

    const auto record = read_progress(task.id);
    if (record.has_value()) {
        if (!record->checked) {
            return "IN PROGRESS";
        }
        return record->evidence.passed ? "STALE" : "NEEDS WORK";
    }

    return prerequisites_satisfied(task) ? "AVAILABLE" : "LOCKED";
}

std::string normalize_task_query(std::string_view value) {
    std::string normalized;
    normalized.reserve(value.size());
    for (const unsigned char character : value) {
        normalized.push_back(static_cast<char>(std::tolower(character)));
    }
    return normalized;
}

std::string trim_task_query(std::string_view value) {
    std::size_t first = 0U;
    while (first < value.size() && std::isspace(static_cast<unsigned char>(value[first])) != 0) {
        ++first;
    }

    std::size_t last = value.size();
    while (last > first && std::isspace(static_cast<unsigned char>(value[last - 1U])) != 0) {
        --last;
    }
    return std::string(value.substr(first, last - first));
}

bool task_matches_query(const Task& task, std::string_view normalized_query) {
    const std::string normalized_id = normalize_task_query(task.id);
    const std::string normalized_title = normalize_task_query(task.title);
    return normalized_id.find(normalized_query) != std::string::npos ||
           normalized_title.find(normalized_query) != std::string::npos;
}

int open_selected_task(const Task& task) {
    try {
        return guided_learn(task.id);
    } catch (const std::exception& error) {
        std::cerr << "Cannot open this task: " << error.what() << '\n';
        return 1;
    }
}

int choose_task_interactively() {
    const auto& tasks = task_catalog();
    std::cout << "\nChoose a task by number, task ID, or title keyword (0 to return):\n";
    for (std::size_t index = 0; index < tasks.size(); ++index) {
        const Task& task = tasks[index];
        std::cout << "  " << (index + 1U) << ". [" << task_state_label(task) << "] " << task.id
                  << " · " << task.title << '\n';
    }

    std::string selection;
    while (true) {
        std::cout << "Task: " << std::flush;
        if (!std::getline(std::cin, selection)) {
            return 0;
        }
        selection = trim_task_query(selection);
        if (selection.empty() || selection == "0") {
            return 0;
        }

        for (std::size_t index = 0; index < tasks.size(); ++index) {
            if (selection == std::to_string(index + 1U) || selection == tasks[index].id) {
                return open_selected_task(tasks[index]);
            }
        }

        const std::string normalized_query = normalize_task_query(selection);
        std::vector<std::size_t> matches;
        for (std::size_t index = 0; index < tasks.size(); ++index) {
            if (task_matches_query(tasks[index], normalized_query)) {
                matches.push_back(index);
            }
        }

        if (matches.size() == 1U) {
            return open_selected_task(tasks[matches.front()]);
        }
        if (matches.size() > 1U) {
            std::cout << "Several tasks match \"" << selection << "\":\n";
            for (const std::size_t index : matches) {
                std::cout << "  " << (index + 1U) << ". [" << task_state_label(tasks[index]) << "] "
                          << tasks[index].id << " · " << tasks[index].title << '\n';
            }
            std::cout << "Enter one of these numbers or a more specific keyword.\n";
        } else {
            std::cout << "No task matches \"" << selection
                      << "\". Try a number, task ID, or a word from its title.\n";
        }
    }
}

int show_learning_guide() {
    std::cout << read_lesson_file(data_root() / "course/LEARNING_GUIDE_ZH.md", kMaxLessonBytes);
    return 0;
}

int interactive_menu() {
    const auto& tasks = task_catalog();
    while (true) {
        std::size_t passed = 0U;
        std::size_t in_progress = 0U;
        std::size_t needs_work = 0U;
        std::size_t stale = 0U;
        std::size_t available = 0U;
        std::size_t locked = 0U;
        std::size_t environment_required = 0U;

        for (const Task& task : tasks) {
            const std::string state = task_state_label(task);
            if (state == "PASSED") {
                ++passed;
            } else if (state == "IN PROGRESS") {
                ++in_progress;
            } else if (state == "NEEDS WORK") {
                ++needs_work;
            } else if (state == "STALE") {
                ++stale;
            } else if (state == "AVAILABLE") {
                ++available;
            } else if (state == "LINUX/WSL2 REQUIRED") {
                ++environment_required;
            } else {
                ++locked;
            }
        }

        std::cout << "\nCppAppLab · Learning home\n"
                  << "Course: " << passed << '/' << tasks.size() << " passed"
                  << " · in progress: " << in_progress << " · needs work: " << needs_work
                  << " · stale: " << stale << " · available: " << available
                  << " · locked: " << locked;
        if (environment_required != 0U) {
            std::cout << " · Linux/WSL2 required: " << environment_required;
        }
        std::cout << "\n\n"
                  << "  1. Continue learning\n"
                  << "  2. Choose or search a task\n"
                  << "  3. View course progress\n"
                  << "  4. Help and commands\n"
                  << "  5. 中文学习路线 / Course guide\n"
                  << "  0. Exit\n"
                  << "Select [1]: " << std::flush;

        std::string choice;
        if (!std::getline(std::cin, choice)) {
            return 0;
        }

        try {
            if (choice.empty() || choice == "1") {
                (void)guided_learn({});
            } else if (choice == "2") {
                (void)choose_task_interactively();
            } else if (choice == "3") {
                (void)show_progress();
            } else if (choice == "4") {
                std::cout << usage();
            } else if (choice == "5") {
                (void)show_learning_guide();
            } else if (choice == "0" || choice == "q" || choice == "Q") {
                return 0;
            } else {
                std::cout << "Please enter 1, 2, 3, 4, 5 or 0.\n";
            }
        } catch (const std::exception& error) {
            std::cerr << "CppAppLab: " << error.what() << '\n';
        }
    }
}

int show_history(std::string_view task_id) {
    const auto records = read_progress_history(task_id);
    if (records.empty()) {
        std::cout << "No check history exists for task " << task_id << ".\n";
        return 0;
    }

    std::cout << "Check history: " << task_id << '\n';
    for (const ProgressRecord& record : records) {
        std::cout << record.evidence.timestamp << "  " << (record.evidence.passed ? "PASS" : "FAIL")
                  << "  " << record.evidence.tests_passed << '/' << record.evidence.tests_total
                  << '\n'
                  << "  Workspace: " << record.workspace_root.u8string() << '\n'
                  << "  Fingerprint: " << record.evidence.fingerprint << '\n';
    }
    return 0;
}

void print_help() {
    std::cout << usage();
}

}  // namespace

int run_cli(int argc, char* argv[]) {
    if (argc <= 1) {
        if (interactive_console_available()) {
            return interactive_menu();
        }
        print_help();
        return 0;
    }

    const std::string_view command{argv[1]};

    try {
        if (command == "--help" || command == "-h" || command == "help") {
            print_help();
            return 0;
        }
        if (command == "--version" || command == "-v") {
            std::cout << version() << '\n';
            return 0;
        }
        if (command == "menu") {
            if (argc != 2) {
                throw std::invalid_argument("Usage: cppapplab menu");
            }
            return interactive_menu();
        }
        if (command == "learn") {
            if (argc > 3) {
                throw std::invalid_argument("Usage: cppapplab learn [task-id]");
            }
            return guided_learn(argc == 3 ? std::string_view(argv[2]) : std::string_view{});
        }
        if (command == "guide") {
            if (argc != 2) {
                throw std::invalid_argument("Usage: cppapplab guide");
            }
            return show_learning_guide();
        }
        if (command == "list") {
            print_task_catalog();
            return 0;
        }
        if (command == "progress") {
            if (argc != 2) {
                throw std::invalid_argument("Usage: cppapplab progress");
            }
            return show_progress();
        }
        if (command == "resume") {
            if (argc != 3) {
                throw std::invalid_argument("Usage: cppapplab resume <task-id>");
            }
            if (find_task(argv[2]) == nullptr) {
                throw std::invalid_argument("Unknown task ID: " + std::string(argv[2]));
            }
            return resume_task(argv[2]);
        }
        if (command == "history") {
            if (argc != 3) {
                throw std::invalid_argument("Usage: cppapplab history <task-id>");
            }
            if (find_task(argv[2]) == nullptr) {
                throw std::invalid_argument("Unknown task ID: " + std::string(argv[2]));
            }
            return show_history(argv[2]);
        }
        if (command == "start") {
            if (argc != 4) {
                throw std::invalid_argument(
                    "Usage: cppapplab start <task-id> <workspace-directory>");
            }

            const Task* task = find_task(argv[2]);
            if (task == nullptr) {
                throw std::invalid_argument("Unknown task ID: " + std::string(argv[2]));
            }

            require_task_environment(*task);
            std::string missing_prerequisite;
            if (!prerequisites_satisfied(*task, &missing_prerequisite)) {
                throw std::invalid_argument("Task is locked: complete " + missing_prerequisite +
                                            " and pass its current acceptance check first.");
            }

            const Workspace workspace = create_workspace(*task, path_from_cli(argv[3]));
            register_workspace(workspace.root);
            std::cout << "Created learner workspace: " << workspace.root.u8string() << '\n'
                      << "Task: " << task->id << '\n'
                      << "Next: cppapplab lesson \"" << workspace.root.u8string() << "\"\n";
            return 0;
        }
        if (command == "lesson") {
            if (argc != 3) {
                throw std::invalid_argument("Usage: cppapplab lesson <workspace-directory>");
            }

            const Workspace workspace = open_workspace(path_from_cli(argv[2]));
            const auto lesson = data_root() / workspace.task->lesson_path;
            std::cout << read_lesson_file(lesson, kMaxLessonBytes);
            return 0;
        }
        if (command == "hint") {
            if (argc != 4) {
                throw std::invalid_argument("Usage: cppapplab hint <workspace-directory> <1|2|3>");
            }

            const Workspace workspace = open_workspace(path_from_cli(argv[2]));
            const std::string_view level_text{argv[3]};
            if (level_text.size() != 1 || level_text[0] < '1' || level_text[0] > '3') {
                throw std::invalid_argument("Hint level must be 1, 2, or 3.");
            }

            const auto hints = data_root() / workspace.task->hints_path;
            const std::string content = read_lesson_file(hints, kMaxHintBytes);
            std::cout << extract_hint(content, static_cast<unsigned>(level_text[0] - '0'));
            return 0;
        }
        if (command == "build") {
            if (argc != 3) {
                throw std::invalid_argument("Usage: cppapplab build <workspace-directory>");
            }
            return build_workspace(path_from_cli(argv[2]));
        }
        if (command == "app-build") {
            if (argc != 3) {
                throw std::invalid_argument("Usage: cppapplab app-build <workspace-directory>");
            }
            return build_application_workspace(path_from_cli(argv[2]));
        }
        if (command == "app-run") {
            if (argc < 4) {
                throw std::invalid_argument("Usage: cppapplab app-run <workspace-directory> <action> [values...]");
            }
            std::vector<std::string> requested;
            requested.reserve(static_cast<std::size_t>(argc - 3));
            for (int index = 3; index < argc; ++index) {
                requested.emplace_back(argv[index]);
            }
            return run_application_workspace(path_from_cli(argv[2]), requested);
        }
        if (command == "app-run-stdin") {
            if (argc != 4) {
                throw std::invalid_argument(
                    "Usage: cppapplab app-run-stdin <workspace-directory> <parse|dispatch>");
            }
            const Workspace workspace = open_workspace(path_from_cli(argv[2]));
            if ((workspace.task->id != "w8.http-parser" || std::string_view(argv[3]) != "parse") &&
                (workspace.task->id != "w8.router" || std::string_view(argv[3]) != "dispatch")) {
                throw std::invalid_argument("Only registered HTTP stdin actions are supported.");
            }
            constexpr std::size_t kMaxHttpInputBytes = 256U * 1024U;
            std::string input;
            char buffer[4096];
            while (std::cin) {
                std::cin.read(buffer, sizeof(buffer));
                const auto bytes = static_cast<std::size_t>(std::cin.gcount());
                if (bytes > kMaxHttpInputBytes - input.size()) {
                    throw std::invalid_argument("HTTP input exceeds the 256 KiB limit.");
                }
                input.append(buffer, bytes);
            }
            if (!std::cin.eof()) {
                throw std::runtime_error("Unable to read HTTP input from standard input.");
            }
            return run_application_workspace(path_from_cli(argv[2]), {argv[3], input});
        }
        if (command == "run") {
            if (argc != 3) {
                throw std::invalid_argument("Usage: cppapplab run <workspace-directory>");
            }
            return run_workspace(path_from_cli(argv[2]));
        }
        if (command == "check") {
            if (argc != 3) {
                throw std::invalid_argument("Usage: cppapplab check <workspace-directory>");
            }
            return check_workspace(path_from_cli(argv[2]));
        }
        if (command == "status") {
            if (argc != 3) {
                throw std::invalid_argument("Usage: cppapplab status <workspace-directory>");
            }
            return show_status(path_from_cli(argv[2]));
        }
        if (command == "next") {
            if (argc != 3) {
                throw std::invalid_argument("Usage: cppapplab next <workspace-directory>");
            }
            return show_next(path_from_cli(argv[2]));
        }

        throw std::invalid_argument("Unknown command: " + std::string(command));
    } catch (const std::exception& error) {
        std::cerr << "CppAppLab error: " << error.what() << "\n"
                  << "Run 'cppapplab --help' for usage.\n";
        return 2;
    }
}

}  // namespace cppapplab

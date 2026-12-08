#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "process_runner.hpp"
#include <windows.h>
#include <io.h>

#include <algorithm>
#include <cerrno>
#include <climits>
#include <stdexcept>
#include <system_error>
#include <thread>
#include <utility>

namespace cppapplab::system_lab {
namespace {
class Handle {
public:
    explicit Handle(HANDLE h = nullptr) : h_(h) {}
    ~Handle() { reset(); }
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
    HANDLE get() const { return h_; }
    bool valid() const { return h_ && h_ != INVALID_HANDLE_VALUE; }
    void reset(HANDLE h = nullptr) {
        if (valid()) CloseHandle(h_);
        h_ = h;
    }
private:
    HANDLE h_;
};
[[noreturn]] void fail(const char* operation) {
    throw std::system_error(static_cast<int>(GetLastError()), std::system_category(), operation);
}
std::wstring wide(const std::string& value) {
    if (value.find('\0') != std::string::npos || value.size() > INT_MAX)
        throw std::invalid_argument("invalid process argument");
    if (value.empty()) return {};
    const int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, value.data(),
                                      static_cast<int>(value.size()), nullptr, 0);
    if (!n) fail("MultiByteToWideChar");
    std::wstring result(static_cast<std::size_t>(n), L'\0');
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, value.data(),
                             static_cast<int>(value.size()), result.data(), n))
        fail("MultiByteToWideChar");
    return result;
}
// Windows CRT argument quoting: quote every argument and double backslashes
// before a quote or the closing quote. Never invoke cmd.exe implicitly.
std::wstring quote(const std::wstring& value) {
    std::wstring out(1, L'"');
    std::size_t slashes = 0;
    for (wchar_t ch : value) {
        if (ch == L'\\') { ++slashes; continue; }
        out.append(ch == L'"' ? 2 * slashes + 1 : slashes, L'\\');
        out.push_back(ch);
        slashes = 0;
    }
    out.append(2 * slashes, L'\\');
    out.push_back(L'"');
    return out;
}
class Attributes {
public:
    explicit Attributes(HANDLE (&handles)[2]) {
        SIZE_T size = 0;
        InitializeProcThreadAttributeList(nullptr, 1, 0, &size);
        storage_.resize(size);
        list_ = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(storage_.data());
        if (!InitializeProcThreadAttributeList(list_, 1, 0, &size))
            fail("InitializeProcThreadAttributeList");
        if (!UpdateProcThreadAttribute(list_, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                       handles, sizeof(handles), nullptr, nullptr)) {
            const DWORD error = GetLastError();
            DeleteProcThreadAttributeList(list_);
            list_ = nullptr;
            SetLastError(error);
            fail("UpdateProcThreadAttribute");
        }
    }
    ~Attributes() { if (list_) DeleteProcThreadAttributeList(list_); }
    LPPROC_THREAD_ATTRIBUTE_LIST get() const { return list_; }
private:
    std::vector<unsigned char> storage_;
    LPPROC_THREAD_ATTRIBUTE_LIST list_{nullptr};
};
}  // namespace

bool write_all(int fd, const char* data, std::size_t size) {
    std::size_t offset = 0;
    while (offset < size) {
        const auto chunk = static_cast<unsigned>(std::min(size - offset,
                                                          static_cast<std::size_t>(INT_MAX)));
        const int n = _write(fd, data + offset, chunk);
        if (n > 0) offset += static_cast<std::size_t>(n);
        else if (n < 0 && errno == EINTR) continue;
        else return false;
    }
    return true;
}

ProcessResult run_process(const std::vector<std::string>& arguments,
                          std::chrono::milliseconds timeout, std::size_t output_limit) {
    if (arguments.empty() || arguments.front().empty() || timeout.count() <= 0 || !output_limit)
        throw std::invalid_argument("invalid process arguments, timeout or output limit");
    std::wstring command;
    for (const auto& argument : arguments) {
        if (!command.empty()) command.push_back(L' ');
        command += quote(wide(argument));
    }
    SECURITY_ATTRIBUTES sa{sizeof(sa), nullptr, TRUE};
    HANDLE raw_read = nullptr, raw_write = nullptr;
    if (!CreatePipe(&raw_read, &raw_write, &sa, 0)) fail("CreatePipe");
    Handle read(raw_read), write(raw_write);
    if (!SetHandleInformation(read.get(), HANDLE_FLAG_INHERIT, 0))
        fail("SetHandleInformation");
    Handle input(CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                             &sa, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr));
    if (!input.valid()) fail("CreateFileW(NUL)");
    Handle job(CreateJobObjectW(nullptr, nullptr));
    if (!job.valid()) fail("CreateJobObjectW");
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!SetInformationJobObject(job.get(), JobObjectExtendedLimitInformation,
                                 &limits, sizeof(limits))) fail("SetInformationJobObject");
    HANDLE inherited[]{input.get(), write.get()};
    Attributes attributes(inherited);
    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = input.get();
    startup.StartupInfo.hStdOutput = write.get();
    startup.StartupInfo.hStdError = write.get();
    startup.lpAttributeList = attributes.get();
    PROCESS_INFORMATION info{};
    if (!CreateProcessW(nullptr, command.data(), nullptr, nullptr, TRUE,
                        CREATE_SUSPENDED | CREATE_NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT,
                        nullptr, nullptr, &startup.StartupInfo, &info)) fail("CreateProcessW");
    Handle process(info.hProcess), thread(info.hThread);
    if (!AssignProcessToJobObject(job.get(), process.get())) {
        const DWORD error = GetLastError();
        TerminateProcess(process.get(), 125);
        WaitForSingleObject(process.get(), INFINITE);
        SetLastError(error);
        fail("AssignProcessToJobObject");
    }
    if (ResumeThread(thread.get()) == static_cast<DWORD>(-1)) fail("ResumeThread");
    thread.reset();
    write.reset();
    input.reset();

    ProcessResult result;
    const auto deadline = std::chrono::steady_clock::now() + timeout;
    bool done = false;
    bool pipe_open = true;
    char buffer[4096];
    while (!done || pipe_open) {
        if (!done) {
            const DWORD state = WaitForSingleObject(process.get(), 0);
            if (state == WAIT_FAILED) fail("WaitForSingleObject");
            if (state == WAIT_OBJECT_0) {
                DWORD code = 0;
                if (!GetExitCodeProcess(process.get(), &code)) fail("GetExitCodeProcess");
                result.exited = true;
                result.exit_code = static_cast<int>(code);
                done = true;
                // A descendant must not retain the output pipe indefinitely.
                job.reset();
            } else if (std::chrono::steady_clock::now() >= deadline) {
                if (!TerminateJobObject(job.get(), 124)) fail("TerminateJobObject");
                if (WaitForSingleObject(process.get(), 5000) != WAIT_OBJECT_0)
                    throw std::runtime_error("Timed-out child was not reaped");
                result.timed_out = true;
                result.exit_code = 124;
                done = true;
                job.reset();
            }
        }
        if (pipe_open) {
            DWORD available = 0;
            if (!PeekNamedPipe(read.get(), nullptr, 0, nullptr, &available, nullptr)) {
                if (GetLastError() != ERROR_BROKEN_PIPE) fail("PeekNamedPipe");
                pipe_open = false;
            } else if (available) {
                DWORD n = 0;
                if (!ReadFile(read.get(), buffer, std::min(available, static_cast<DWORD>(sizeof(buffer))),
                              &n, nullptr)) {
                    if (GetLastError() != ERROR_BROKEN_PIPE) fail("ReadFile");
                    pipe_open = false;
                } else {
                    result.output.append(buffer, std::min(output_limit - result.output.size(),
                                                          static_cast<std::size_t>(n)));
                }
            } else if (done) {
                // All owned child handles are closed; no additional bytes remain.
                pipe_open = false;
            } else {
                std::this_thread::sleep_for(std::chrono::milliseconds(2));
            }
        } else if (!done) {
            std::this_thread::sleep_for(std::chrono::milliseconds(2));
        }
    }
    return result;
}
}  // namespace cppapplab::system_lab
#else
#include "process_runner.hpp"

#include <cerrno>
#include <csignal>
#include <cstring>
#include <fcntl.h>
#include <poll.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <limits>
#include <stdexcept>
#include <utility>

namespace cppapplab::system_lab {

bool write_all(int file_descriptor, const char* data, std::size_t size) {
    std::size_t written = 0U;
    while (written < size) {
        const ssize_t result = ::write(file_descriptor, data + written, size - written);
        if (result > 0) {
            written += static_cast<std::size_t>(result);
            continue;
        }
        if (result < 0 && errno == EINTR) {
            continue;
        }
        return false;
    }
    return true;
}

ProcessResult run_process(const std::vector<std::string>& arguments,
                          std::chrono::milliseconds timeout, std::size_t output_limit) {
    if (arguments.empty() || arguments.front().empty()) {
        throw std::invalid_argument("process arguments must contain a program name");
    }
    if (timeout.count() <= 0) {
        throw std::invalid_argument("process timeout must be positive");
    }
    if (output_limit == 0U) {
        throw std::invalid_argument("process output limit must be positive");
    }

    int pipe_descriptors[2]{-1, -1};
    if (::pipe2(pipe_descriptors, O_CLOEXEC) != 0) {
        throw std::runtime_error("pipe2 failed: " + std::string(std::strerror(errno)));
    }

    const int read_flags = ::fcntl(pipe_descriptors[0], F_GETFL, 0);
    if (read_flags < 0 || ::fcntl(pipe_descriptors[0], F_SETFL, read_flags | O_NONBLOCK) < 0) {
        const int saved_errno = errno;
        ::close(pipe_descriptors[0]);
        ::close(pipe_descriptors[1]);
        throw std::runtime_error("fcntl failed: " + std::string(std::strerror(saved_errno)));
    }

    const pid_t child = ::fork();
    if (child < 0) {
        const int saved_errno = errno;
        ::close(pipe_descriptors[0]);
        ::close(pipe_descriptors[1]);
        throw std::runtime_error("fork failed: " + std::string(std::strerror(saved_errno)));
    }

    if (child == 0) {
        ::close(pipe_descriptors[0]);
        if (::dup2(pipe_descriptors[1], STDOUT_FILENO) < 0 ||
            ::dup2(pipe_descriptors[1], STDERR_FILENO) < 0) {
            _exit(126);
        }
        ::close(pipe_descriptors[1]);

        std::vector<char*> argv;
        argv.reserve(arguments.size() + 1U);
        for (const auto& argument : arguments) {
            argv.push_back(const_cast<char*>(argument.c_str()));
        }
        argv.push_back(nullptr);
        ::execvp(argv.front(), argv.data());
        _exit(errno == ENOENT ? 127 : 126);
    }

    ::close(pipe_descriptors[1]);
    ProcessResult result;
    const auto deadline = std::chrono::steady_clock::now() + timeout;
    bool pipe_open = true;
    bool child_reaped = false;
    int wait_status = 0;
    char buffer[4096];

    while (pipe_open || !child_reaped) {
        if (!child_reaped) {
            const pid_t waited = ::waitpid(child, &wait_status, WNOHANG);
            if (waited == child) {
                child_reaped = true;
            } else if (waited < 0 && errno != EINTR) {
                ::close(pipe_descriptors[0]);
                throw std::runtime_error("waitpid failed: " + std::string(std::strerror(errno)));
            }
        }

        if (std::chrono::steady_clock::now() >= deadline && !child_reaped) {
            ::kill(child, SIGKILL);
            while (::waitpid(child, &wait_status, 0) < 0 && errno == EINTR) {
            }
            child_reaped = true;
            result.timed_out = true;
            result.signaled = true;
            result.signal_number = SIGKILL;
            result.exit_code = 128 + SIGKILL;
        }

        if (pipe_open) {
            pollfd descriptor{pipe_descriptors[0], POLLIN | POLLHUP, 0};
            const int polled = ::poll(&descriptor, 1, 10);
            if (polled < 0 && errno != EINTR) {
                ::close(pipe_descriptors[0]);
                throw std::runtime_error("poll failed: " + std::string(std::strerror(errno)));
            }
            if (polled > 0) {
                for (;;) {
                    const ssize_t count = ::read(pipe_descriptors[0], buffer, sizeof(buffer));
                    if (count > 0) {
                        const std::size_t available = output_limit > result.output.size()
                                                          ? output_limit - result.output.size()
                                                          : 0U;
                        result.output.append(buffer,
                                             std::min(available, static_cast<std::size_t>(count)));
                    } else if (count == 0) {
                        pipe_open = false;
                        break;
                    } else if (errno == EINTR) {
                        continue;
                    } else if (errno == EAGAIN || errno == EWOULDBLOCK) {
                        break;
                    } else {
                        pipe_open = false;
                        break;
                    }
                }
            }
        }
    }
    ::close(pipe_descriptors[0]);

    if (!result.signaled) {
        if (WIFEXITED(wait_status)) {
            result.exited = true;
            result.exit_code = WEXITSTATUS(wait_status);
        } else if (WIFSIGNALED(wait_status)) {
            result.signaled = true;
            result.signal_number = WTERMSIG(wait_status);
            result.exit_code = 128 + result.signal_number;
        }
    }
    return result;
}

}  // namespace cppapplab::system_lab

#endif  // _WIN32

// Native entry point for bundled or explicitly configured external Python.
// Online edition uses system PowerShell on first run only.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <cstdio>
#include <cwchar>
#include <string>

namespace {

class Handle {
   public:
    explicit Handle(HANDLE value) : value_(value) {}
    ~Handle() {
        if (value_ != nullptr) {
            CloseHandle(value_);
        }
    }
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
    HANDLE get() const { return value_; }

   private:
    HANDLE value_;
};

// Windows CRT argument encoding: preserve quotes and trailing backslashes.
std::wstring quote(const std::wstring& argument) {
    std::wstring result = L"\"";
    std::size_t slashes = 0;
    for (const wchar_t ch : argument) {
        if (ch == L'\\') {
            ++slashes;
            continue;
        }
        result.append(ch == L'"' ? 2 * slashes + 1 : slashes, L'\\');
        result += ch;
        slashes = 0;
    }
    result.append(2 * slashes, L'\\');
    result += L'"';
    return result;
}

bool regular_file(const std::wstring& path) {
    const DWORD attributes = GetFileAttributesW(path.c_str());
    return attributes != INVALID_FILE_ATTRIBUTES && !(attributes & FILE_ATTRIBUTE_DIRECTORY);
}

// The Python child receives the same console's Ctrl+C event. Keep the launcher
// alive until the child finishes; console close and force-stop close its job.
BOOL WINAPI console_event(DWORD event) {
    return event == CTRL_C_EVENT || event == CTRL_BREAK_EVENT;
}

int fail(const wchar_t* reason, DWORD error = 0) {
    std::fwprintf(stderr, L"[FAIL] CppAppLab: %ls (code %lu)\n", reason,
                  static_cast<unsigned long>(error));
    return 2;
}

int launch(int argc, wchar_t* argv[]) {
    std::wstring module(32768, L'\0');
    const DWORD length =
        GetModuleFileNameW(nullptr, module.data(), static_cast<DWORD>(module.size()));
    if (length == 0 || length >= module.size()) {
        return fail(L"Cannot locate application directory.", GetLastError());
    }
    module.resize(length);
    const auto separator = module.find_last_of(L"\\/");
    if (separator == std::wstring::npos) {
        return fail(L"Cannot locate application directory.");
    }
    const std::wstring root = module.substr(0, separator + 1);
    std::wstring python = root + L"runtime\\python.exe";
    const bool external = regular_file(root + L"EXTERNAL_TOOLCHAIN");
    if (!external && regular_file(root + L"prepare-runtime.py") &&
        !regular_file(root + L"toolchain\\.ready")) {
        wchar_t system[MAX_PATH]{};
        if (!GetSystemDirectoryW(system, MAX_PATH)) return fail(L"Missing system directory.");
        const std::wstring shell = std::wstring(system) + L"\\WindowsPowerShell\\v1.0\\powershell.exe";
        const std::wstring setup = LR"ps(
$ErrorActionPreference='Stop'
if (!(Test-Path -LiteralPath '.\runtime\python.exe')) {
    Write-Host 'First launch: downloading the private Python runtime from python.org ...'
    $ProgressPreference='SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
    $zip=[IO.Path]::GetTempFileName()
    $stage=Join-Path (Get-Location).Path ([guid]::NewGuid().ToString())
    try {
        (New-Object Net.WebClient).DownloadFile('https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip',$zip)
        $hash=[Security.Cryptography.SHA256]::Create()
        $digest=[BitConverter]::ToString($hash.ComputeHash([IO.File]::ReadAllBytes($zip))).Replace('-','')
        $hash.Dispose()
        if ($digest -ne '90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159') { throw 'Python SHA-256 mismatch' }
        [void][Reflection.Assembly]::LoadWithPartialName('System.IO.Compression.FileSystem')
        [IO.Compression.ZipFile]::ExtractToDirectory($zip,$stage)
        [IO.Directory]::Move($stage,(Join-Path (Get-Location).Path 'runtime'))
    } finally { [IO.File]::Delete($zip) }
}
& '.\runtime\python.exe' -I '.\prepare-runtime.py'
exit $LASTEXITCODE
)ps";
        auto cmd = quote(shell) + L" -NoLogo -NoProfile -NonInteractive -Command " + quote(setup);
        STARTUPINFOW startup{};
        startup.cb = sizeof(startup);
        PROCESS_INFORMATION info{};
        if (!CreateProcessW(shell.c_str(), cmd.data(), nullptr, nullptr, TRUE, 0, nullptr,
                            root.c_str(), &startup, &info)) return fail(L"Cannot start first-run setup.", GetLastError());
        Handle process(info.hProcess);
        Handle thread(info.hThread);
        DWORD code = 1;
        if (WaitForSingleObject(process.get(), INFINITE) != WAIT_OBJECT_0 ||
            !GetExitCodeProcess(process.get(), &code) || code != 0) {
            return fail(L"Setup failed. Check network access and retry from a writable directory.", code);
        }
    }
    if (external) {
        // Explicit absolute interpreter path avoids current-directory executable lookup.
        std::wstring configured(32768, L'\0');
        const DWORD count = GetEnvironmentVariableW(L"CPPAPPLAB_PYTHON", configured.data(),
                                                   static_cast<DWORD>(configured.size()));
        if (count == 0 || count >= configured.size()) {
            return fail(L"Install Python and set CPPAPPLAB_PYTHON to its full python.exe path.");
        }
        configured.resize(count);
        if (configured.size() < 3 || configured[1] != L':' ||
            (configured[2] != L'\\' && configured[2] != L'/')) {
            return fail(L"CPPAPPLAB_PYTHON must be an absolute local path.");
        }
        python = configured;
    }
    const std::wstring script = root + L"start-native.py";
    if (!regular_file(python) || !regular_file(script) ||
        !regular_file(root + L"bin\\cppapplab.exe")) {
        return fail(L"Incomplete package. Extract the entire learner ZIP to a writable folder.");
    }

    // Isolate installed Python from user site packages and PYTHONPATH before import.
    std::wstring command = quote(python) + (external ? L" -I " : L" ") + quote(script);
    for (int i = 1; i < argc; ++i) {
        command += L" ";
        command += quote(argv[i]);
    }
    if (command.size() >= 32767) {
        return fail(L"Launcher arguments are too long.");
    }

    Handle job(CreateJobObjectW(nullptr, nullptr));
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limit{};
    limit.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (job.get() == nullptr ||
        !SetInformationJobObject(job.get(), JobObjectExtendedLimitInformation, &limit,
                                 sizeof(limit))) {
        return fail(L"Cannot prepare workbench process lifetime.", GetLastError());
    }
    if (!SetConsoleCtrlHandler(console_event, TRUE)) {
        return fail(L"Cannot configure workbench console.", GetLastError());
    }

    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    startup.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
    startup.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    PROCESS_INFORMATION child{};
    // Attach the suspended child before any code can spawn another process.
    if (!CreateProcessW(python.c_str(), command.data(), nullptr, nullptr, TRUE, CREATE_SUSPENDED,
                        nullptr, root.c_str(), &startup, &child)) {
        return fail(L"Cannot start selected Python.", GetLastError());
    }
    Handle process(child.hProcess);
    Handle thread(child.hThread);
    if (!AssignProcessToJobObject(job.get(), process.get())) {
        const DWORD error = GetLastError();
        TerminateProcess(process.get(), 2);
        WaitForSingleObject(process.get(), INFINITE);
        return fail(L"Cannot attach the workbench to its launcher lifetime.", error);
    }
    if (ResumeThread(thread.get()) == static_cast<DWORD>(-1)) {
        return fail(L"Cannot resume workbench.", GetLastError());
    }
    if (WaitForSingleObject(process.get(), INFINITE) != WAIT_OBJECT_0) {
        return fail(L"Cannot wait for workbench.", GetLastError());
    }
    DWORD result = 2;
    if (!GetExitCodeProcess(process.get(), &result)) {
        return fail(L"Cannot read workbench exit status.", GetLastError());
    }
    return static_cast<int>(result);
}

}  // namespace

int wmain(int argc, wchar_t* argv[]) {
    const int result = launch(argc, argv);
    DWORD mode = 0;
    if (result != 0 && argc == 1 && GetEnvironmentVariableW(L"CPPAPPLAB_NO_PAUSE", nullptr, 0) == 0 &&
        GetConsoleMode(GetStdHandle(STD_INPUT_HANDLE), &mode)) {
        std::fwprintf(stderr, L"Press Enter to close this window.\n");
        (void)std::getwchar();
    }
    return result;
}

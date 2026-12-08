#include "static_file_handler.hpp"

#include "http_request_target.hpp"

#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <winternl.h>

#include <cstring>
#else
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace cppapplab::http {
namespace {

#ifdef _WIN32
class UniqueHandle {
   public:
    explicit UniqueHandle(HANDLE handle = INVALID_HANDLE_VALUE) noexcept : handle_(handle) {}
    UniqueHandle(const UniqueHandle&) = delete;
    UniqueHandle& operator=(const UniqueHandle&) = delete;
    UniqueHandle(UniqueHandle&& other) noexcept
        : handle_(std::exchange(other.handle_, INVALID_HANDLE_VALUE)) {}
    UniqueHandle& operator=(UniqueHandle&& other) noexcept {
        if (this != &other) {
            reset();
            handle_ = std::exchange(other.handle_, INVALID_HANDLE_VALUE);
        }
        return *this;
    }
    ~UniqueHandle() {
        reset();
    }

    [[nodiscard]] HANDLE get() const noexcept {
        return handle_;
    }
    [[nodiscard]] bool valid() const noexcept {
        return handle_ != INVALID_HANDLE_VALUE && handle_ != nullptr;
    }

   private:
    void reset() noexcept {
        if (valid()) {
            (void)::CloseHandle(handle_);
        }
        handle_ = INVALID_HANDLE_VALUE;
    }
    HANDLE handle_;
};

[[nodiscard]] bool disk_entry(HANDLE handle, bool directory) {
    BY_HANDLE_FILE_INFORMATION info{};
    if (::GetFileType(handle) != FILE_TYPE_DISK ||
        !::GetFileInformationByHandle(handle, &info)) {
        return false;
    }
    const DWORD attributes = info.dwFileAttributes;
    return (attributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DEVICE)) == 0 &&
           ((attributes & FILE_ATTRIBUTE_DIRECTORY) != 0) == directory;
}

#else
class UniqueFd {
   public:
    explicit UniqueFd(int fd = -1) noexcept : fd_(fd) {}
    UniqueFd(const UniqueFd&) = delete;
    UniqueFd& operator=(const UniqueFd&) = delete;
    UniqueFd(UniqueFd&& other) noexcept : fd_(other.fd_) {
        other.fd_ = -1;
    }
    UniqueFd& operator=(UniqueFd&& other) noexcept {
        if (this != &other) {
            reset();
            fd_ = other.fd_;
            other.fd_ = -1;
        }
        return *this;
    }
    ~UniqueFd() {
        reset();
    }

    [[nodiscard]] int get() const noexcept {
        return fd_;
    }

   private:
    void reset() noexcept {
        if (fd_ >= 0) {
            (void)::close(fd_);
            fd_ = -1;
        }
    }

    int fd_{-1};
};
#endif

enum class FileReadStatus { Success, NotFound, TooLarge };

struct FileReadResult {
    FileReadStatus status{FileReadStatus::NotFound};
    std::string contents;
};

[[nodiscard]] std::string content_type(const std::filesystem::path& path) {
    const std::string extension = path.extension().string();
    if (extension == ".html") {
        return "text/html; charset=utf-8";
    }
    if (extension == ".css") {
        return "text/css; charset=utf-8";
    }
    if (extension == ".js") {
        return "application/javascript";
    }
    if (extension == ".txt") {
        return "text/plain; charset=utf-8";
    }
    if (extension == ".json") {
        return "application/json";
    }
    if (extension == ".png") {
        return "image/png";
    }
    if (extension == ".jpg" || extension == ".jpeg") {
        return "image/jpeg";
    }
    if (extension == ".svg") {
        return "image/svg+xml";
    }
    return "application/octet-stream";
}

[[nodiscard]] HttpResponse text_response(int status, std::string reason, std::string body) {
    HttpResponse response;
    response.status_code = status;
    response.reason_phrase = std::move(reason);
    response.headers.emplace("Content-Type", "text/plain; charset=utf-8");
    response.headers.emplace("Connection", "close");
    response.body = std::move(body);
    return response;
}

[[nodiscard]] std::string resolve_document_path(std::string_view decoded_path) {
    if (decoded_path == "/") {
        return "/index.html";
    }
    std::string resolved(decoded_path);
    if (resolved.back() == '/') {
        resolved += "index.html";
    }
    return resolved;
}

#ifdef _WIN32
// Win32 CreateFileW has no directory-relative open. Use the documented native
// NtCreateFile RootDirectory parameter for ONE component at a time. Never
// reconstruct a path from the root handle: a rename would create a race.
using NtCreateFileFunction = NTSTATUS(NTAPI*)(PHANDLE, ACCESS_MASK, POBJECT_ATTRIBUTES,
                                             PIO_STATUS_BLOCK, PLARGE_INTEGER, ULONG, ULONG,
                                             ULONG, ULONG, PVOID, ULONG);

[[nodiscard]] NtCreateFileFunction native_open_function() noexcept {
    const HMODULE module = ::GetModuleHandleW(L"ntdll.dll");
    const FARPROC address = module ? ::GetProcAddress(module, "NtCreateFile") : nullptr;
    NtCreateFileFunction function = nullptr;
    static_assert(sizeof(function) == sizeof(address));
    std::memcpy(&function, &address, sizeof(function));
    return function;
}

[[nodiscard]] std::wstring native_component(std::string_view segment) {
    if (segment.empty() || segment == "." || segment == ".." ||
        segment.find_first_of("\\/:") != std::string_view::npos ||
        segment.find('\0') != std::string_view::npos ||
        segment.size() > 32767U) {
        return {};
    }
    const int length = static_cast<int>(segment.size());
    const int count = ::MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, segment.data(),
                                            length, nullptr, 0);
    if (count <= 0 || count > 32767) {
        return {};
    }
    std::wstring result(static_cast<std::size_t>(count), L'\0');
    if (::MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, segment.data(), length,
                              result.data(), count) != count) {
        return {};
    }
    return result;
}

[[nodiscard]] UniqueHandle open_component(HANDLE parent, std::string_view segment,
                                          bool directory) {
    std::wstring name = native_component(segment);
    static const auto open = native_open_function();
    if (name.empty() || open == nullptr) {
        return UniqueHandle{};
    }

    UNICODE_STRING relative{};
    relative.Length = static_cast<USHORT>(name.size() * sizeof(wchar_t));
    relative.MaximumLength = relative.Length;
    relative.Buffer = name.data();

    OBJECT_ATTRIBUTES attributes{};
    attributes.Length = sizeof(attributes);
    attributes.RootDirectory = parent;
    attributes.ObjectName = &relative;
    attributes.Attributes = 0x40UL;  // OBJ_CASE_INSENSITIVE; no OBJ_INHERIT.

    IO_STATUS_BLOCK status_block{};
    HANDLE raw = INVALID_HANDLE_VALUE;
    constexpr ULONG open_existing = 1U;  // FILE_OPEN
    constexpr ULONG no_follow = 0x00200000U;  // FILE_OPEN_REPARSE_POINT
    constexpr ULONG synchronous = 0x00000020U;  // FILE_SYNCHRONOUS_IO_NONALERT
    const ACCESS_MASK access = FILE_READ_ATTRIBUTES | SYNCHRONIZE |
                               (directory ? FILE_TRAVERSE : FILE_READ_DATA);
    const NTSTATUS status =
        open(&raw, access, &attributes, &status_block, nullptr, 0,
             FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, open_existing,
             no_follow | synchronous, nullptr, 0);
    if (status < 0) {
        return UniqueHandle{};
    }
    UniqueHandle entry(raw);
    if (!entry.valid() || !disk_entry(entry.get(), directory)) {
        return UniqueHandle{};
    }
    return entry;
}

[[nodiscard]] UniqueHandle open_file_beneath(HANDLE root, std::string_view decoded_path) {
    if (decoded_path.empty() || decoded_path.front() != '/') {
        return UniqueHandle{};
    }

    UniqueHandle current_directory;
    HANDLE parent = root;
    std::size_t cursor = 1U;
    while (cursor <= decoded_path.size()) {
        const auto separator = decoded_path.find('/', cursor);
        const bool last = separator == std::string_view::npos;
        const auto component = decoded_path.substr(cursor, last ? separator : separator - cursor);
        auto entry = open_component(parent, component, !last);
        if (!entry.valid() || last) {
            return entry;
        }
        current_directory = std::move(entry);
        parent = current_directory.get();
        cursor = separator + 1U;
    }
    return UniqueHandle{};
}

[[nodiscard]] FileReadResult read_regular_file(HANDLE handle, std::size_t max_file_bytes) {
    LARGE_INTEGER size{};
    if (!disk_entry(handle, false) || !::GetFileSizeEx(handle, &size) || size.QuadPart < 0) {
        return {};
    }
    const auto declared_size = static_cast<std::uintmax_t>(size.QuadPart);
    if (declared_size > max_file_bytes) {
        return {FileReadStatus::TooLarge, {}};
    }

    std::string contents;
    contents.reserve(static_cast<std::size_t>(declared_size));
    char buffer[8192];
    for (;;) {
        DWORD received = 0;
        if (!::ReadFile(handle, buffer, sizeof(buffer), &received, nullptr)) {
            if (::GetLastError() == ERROR_HANDLE_EOF) {
                break;
            }
            return {};
        }
        if (received == 0) {
            break;
        }
        const auto count = static_cast<std::size_t>(received);
        if (contents.size() > max_file_bytes || count > max_file_bytes - contents.size()) {
            return {FileReadStatus::TooLarge, {}};
        }
        contents.append(buffer, count);
    }
    return {FileReadStatus::Success, std::move(contents)};
}
#else
[[nodiscard]] UniqueFd open_file_beneath(int root_fd, std::string_view decoded_path) {
    if (decoded_path.empty() || decoded_path.front() != '/') {
        return UniqueFd{};
    }

    const std::string relative_path(decoded_path);

    UniqueFd current_directory;
    int current_fd = root_fd;
    std::size_t cursor = 1U;

    while (cursor <= relative_path.size()) {
        const std::size_t separator = relative_path.find('/', cursor);
        const std::size_t segment_end =
            separator == std::string::npos ? relative_path.size() : separator;
        const std::string_view segment(relative_path.data() + cursor, segment_end - cursor);

        if (segment.empty() || segment == "." || segment == ".." ||
            segment.find('\\') != std::string_view::npos) {
            return UniqueFd{};
        }

        const std::string component(segment);
        if (separator == std::string::npos) {
            return UniqueFd(::openat(current_fd, component.c_str(),
                                     O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK));
        }

        UniqueFd next_directory(::openat(current_fd, component.c_str(),
                                         O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW));
        if (next_directory.get() < 0) {
            return UniqueFd{};
        }
        current_directory = std::move(next_directory);
        current_fd = current_directory.get();
        cursor = separator + 1U;
    }

    return UniqueFd{};
}

[[nodiscard]] FileReadResult read_regular_file(int fd, std::size_t max_file_bytes) {
    struct stat metadata {};
    if (::fstat(fd, &metadata) < 0 || !S_ISREG(metadata.st_mode) || metadata.st_size < 0) {
        return {};
    }

    const std::uintmax_t declared_size = static_cast<std::uintmax_t>(metadata.st_size);
    if (declared_size > max_file_bytes) {
        return {FileReadStatus::TooLarge, {}};
    }

    std::string contents;
    contents.reserve(static_cast<std::size_t>(declared_size));
    char buffer[8192];

    for (;;) {
        const ssize_t received = ::read(fd, buffer, sizeof(buffer));
        if (received > 0) {
            const std::size_t count = static_cast<std::size_t>(received);
            if (contents.size() > max_file_bytes || count > max_file_bytes - contents.size()) {
                return {FileReadStatus::TooLarge, {}};
            }
            contents.append(buffer, count);
            continue;
        }
        if (received == 0) {
            break;
        }
        if (errno == EINTR) {
            continue;
        }
        return {};
    }

    return {FileReadStatus::Success, std::move(contents)};
}

#endif

}  // namespace

#ifdef _WIN32
struct StaticFileHandler::DirectoryRoot {
    explicit DirectoryRoot(const std::filesystem::path& path)
        : handle(::CreateFileW(path.c_str(), FILE_LIST_DIRECTORY | FILE_READ_ATTRIBUTES,
                               FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                               OPEN_EXISTING,
                               FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT,
                               nullptr)) {
        if (!handle.valid()) {
            throw std::system_error(static_cast<int>(::GetLastError()), std::system_category(),
                                    "cannot open static document root");
        }
        if (!disk_entry(handle.get(), true)) {
            throw std::system_error(std::make_error_code(std::errc::not_a_directory),
                                    "static document root must be a non-reparse directory");
        }
        if (native_open_function() == nullptr) {
            throw std::system_error(std::make_error_code(std::errc::function_not_supported),
                                    "directory-relative native open unavailable");
        }
    }

    UniqueHandle handle;
};
#else
struct StaticFileHandler::DirectoryRoot {
    explicit DirectoryRoot(const std::filesystem::path& path) {
        fd = ::open(path.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
        if (fd < 0) {
            throw std::system_error(errno, std::generic_category(),
                                    "cannot open static document root");
        }

        struct stat metadata {};
        if (::fstat(fd, &metadata) < 0) {
            const int error = errno;
            (void)::close(fd);
            fd = -1;
            throw std::system_error(error, std::generic_category(),
                                    "cannot inspect static document root");
        }
        if (!S_ISDIR(metadata.st_mode)) {
            (void)::close(fd);
            fd = -1;
            throw std::invalid_argument("static document root must be a directory");
        }
    }

    ~DirectoryRoot() {
        if (fd >= 0) {
            (void)::close(fd);
        }
    }

    int fd{-1};
};
#endif

StaticFileHandler::StaticFileHandler(std::filesystem::path document_root)
    : StaticFileHandler(std::move(document_root), std::numeric_limits<std::size_t>::max()) {}

StaticFileHandler::StaticFileHandler(std::filesystem::path document_root,
                                     std::size_t max_file_bytes)
    : root_(std::make_shared<DirectoryRoot>(document_root)), max_file_bytes_(max_file_bytes) {}

HttpResponse StaticFileHandler::handle(const HttpRequest& request) const {
    if (request.method != "GET") {
        HttpResponse response =
            text_response(405, "Method Not Allowed", "405 Method Not Allowed\n");
        response.headers.emplace("Allow", "GET");
        return response;
    }

    const RequestTargetParseResult parsed = parse_request_target(request.method, request.target);
    if (parsed.status != RequestTargetStatus::Complete || parsed.target.asterisk_form) {
        return text_response(400, "Bad Request", "400 Bad Request\n");
    }

    const std::string resolved_path = resolve_document_path(parsed.target.path);
#ifdef _WIN32
    const auto file = open_file_beneath(root_->handle.get(), resolved_path);
    if (!file.valid()) {
#else
    const UniqueFd file = open_file_beneath(root_->fd, resolved_path);
    if (file.get() < 0) {
#endif
        return text_response(404, "Not Found", "404 Not Found\n");
    }

    FileReadResult contents = read_regular_file(file.get(), max_file_bytes_);
    if (contents.status == FileReadStatus::TooLarge) {
        return text_response(413, "Content Too Large", "413 Content Too Large\n");
    }
    if (contents.status != FileReadStatus::Success) {
        return text_response(404, "Not Found", "404 Not Found\n");
    }

    HttpResponse response;
    response.status_code = 200;
    response.reason_phrase = "OK";
    response.headers.emplace("Content-Type", content_type(resolved_path));
    response.headers.emplace("Connection", "close");
    response.body = std::move(contents.contents);
    return response;
}

}  // namespace cppapplab::http

#pragma once

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <cerrno>
#include <sys/socket.h>
#include <sys/types.h>
#include <unistd.h>
#endif

#include <climits>
#include <cstddef>
#include <cstdint>
#include <string>

namespace cppapplab::net {

#ifdef _WIN32
using NativeSocket = SOCKET;
inline constexpr NativeSocket kInvalidSocket = INVALID_SOCKET;
inline int close_socket(NativeSocket socket) noexcept { return ::closesocket(socket); }
inline int shutdown_socket_send(NativeSocket socket) noexcept { return ::shutdown(socket, SD_SEND); }
inline std::ptrdiff_t receive_socket(NativeSocket socket, char* data, std::size_t size) noexcept {
    const auto bounded = size > static_cast<std::size_t>(INT_MAX) ? INT_MAX : static_cast<int>(size);
    return static_cast<std::ptrdiff_t>(::recv(socket, data, bounded, 0));
}
inline bool socket_interrupted() noexcept { return ::WSAGetLastError() == WSAEINTR; }
#else
using NativeSocket = int;
inline constexpr NativeSocket kInvalidSocket = -1;
inline int close_socket(NativeSocket socket) noexcept { return ::close(socket); }
inline int shutdown_socket_send(NativeSocket socket) noexcept { return ::shutdown(socket, SHUT_WR); }
inline std::ptrdiff_t receive_socket(NativeSocket socket, char* data, std::size_t size) noexcept {
    return static_cast<std::ptrdiff_t>(::recv(socket, data, size, 0));
}
inline bool socket_interrupted() noexcept { return errno == EINTR; }
#endif

class TcpEchoServer {
   public:
    explicit TcpEchoServer(std::uint16_t port, std::string bind_address = "127.0.0.1",
                           int backlog = 16);
    TcpEchoServer(const TcpEchoServer&) = delete;
    TcpEchoServer& operator=(const TcpEchoServer&) = delete;
    ~TcpEchoServer();

    [[nodiscard]] std::uint16_t port() const noexcept;
    void serve_one();

   private:
    NativeSocket listen_socket_{kInvalidSocket};
    std::uint16_t port_{0};
};

[[nodiscard]] NativeSocket connect_tcp(const std::string& address, std::uint16_t port);
[[nodiscard]] bool send_all(NativeSocket socket, const char* data, std::size_t size);

}  // namespace cppapplab::net

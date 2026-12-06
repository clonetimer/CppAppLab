#pragma once

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <cerrno>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
#endif

#include <algorithm>
#include <climits>
#include <cstddef>

namespace http_test_socket {

#ifdef _WIN32
using Socket = SOCKET;
inline constexpr Socket invalid = INVALID_SOCKET;
inline Socket open_stream() {
    return ::WSASocketW(AF_INET, SOCK_STREAM, IPPROTO_TCP, nullptr, 0,
                        WSA_FLAG_NO_HANDLE_INHERIT);
}
inline void close(Socket socket) {
    (void)::closesocket(socket);
}
inline bool interrupted() {
    return ::WSAGetLastError() == WSAEINTR;
}
inline bool timed_out() {
    const int error = ::WSAGetLastError();
    return error == WSAETIMEDOUT || error == WSAEWOULDBLOCK;
}
inline bool set_receive_timeout(Socket socket) {
    const DWORD timeout = 4000;
    return ::setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO,
                        reinterpret_cast<const char*>(&timeout), sizeof(timeout)) == 0;
}
inline auto send(Socket socket, const char* data, std::size_t size) {
    return ::send(socket, data, static_cast<int>(std::min(size, std::size_t{INT_MAX})), 0);
}
inline auto receive(Socket socket, char* data, std::size_t size) {
    return ::recv(socket, data, static_cast<int>(std::min(size, std::size_t{INT_MAX})), 0);
}
inline void shutdown_write(Socket socket) {
    (void)::shutdown(socket, SD_SEND);
}
inline void reset_on_close(Socket socket) {
    linger reset{1, 0};
    (void)::setsockopt(socket, SOL_SOCKET, SO_LINGER,
                       reinterpret_cast<const char*>(&reset), sizeof(reset));
}
#else
using Socket = int;
inline constexpr Socket invalid = -1;
inline Socket open_stream() {
    return ::socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
}
inline void close(Socket socket) {
    (void)::close(socket);
}
inline bool interrupted() {
    return errno == EINTR;
}
inline bool timed_out() {
    return errno == EAGAIN || errno == EWOULDBLOCK;
}
inline bool set_receive_timeout(Socket socket) {
    timeval timeout{};
    timeout.tv_sec = 4;
    return ::setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) == 0;
}
inline auto send(Socket socket, const char* data, std::size_t size) {
    return ::send(socket, data, size, MSG_NOSIGNAL);
}
inline auto receive(Socket socket, char* data, std::size_t size) {
    return ::recv(socket, data, size, 0);
}
inline void shutdown_write(Socket socket) {
    (void)::shutdown(socket, SHUT_WR);
}
inline void reset_on_close(Socket socket) {
    linger reset{1, 0};
    (void)::setsockopt(socket, SOL_SOCKET, SO_LINGER, &reset, sizeof(reset));
}
#endif

// All callers hold a live server (and thus its Winsock runtime) before opening sockets.
class Reservation {
   public:
    Reservation() : socket_(open_stream()) {}
    ~Reservation() {
        if (socket_ != invalid) {
            close(socket_);
        }
    }
    Reservation(const Reservation&) = delete;
    Reservation& operator=(const Reservation&) = delete;
    [[nodiscard]] bool valid() const noexcept {
        return socket_ != invalid;
    }

   private:
    Socket socket_;
};

}  // namespace http_test_socket

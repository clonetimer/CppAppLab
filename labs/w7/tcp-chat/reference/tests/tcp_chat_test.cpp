#include "tcp_chat.hpp"

#include <gtest/gtest.h>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <cerrno>
#include <sys/socket.h>
#include <unistd.h>
#endif
#include <chrono>
#include <cstdint>
#include <future>
#include <optional>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>

using namespace std::chrono_literals;

namespace net = cppapplab::net;

namespace {

class TestServer {
   public:
    explicit TestServer(net::ChatServerConfig config = {}) : server_(std::move(config)) {
        runner_ = std::thread([this] { server_.run(); });
        const auto deadline = std::chrono::steady_clock::now() + 1s;
        while (!server_.running() && std::chrono::steady_clock::now() < deadline) {
            std::this_thread::yield();
        }
        if (!server_.running()) {
            server_.request_stop();
            runner_.join();
            throw std::runtime_error("server did not start");
        }
    }
    ~TestServer() {
        if (runner_.joinable()) {
            server_.request_stop();
            runner_.join();
        }
    }
    [[nodiscard]] std::uint16_t port() const noexcept {
        return server_.port();
    }

   private:
    net::ChatServer server_;
    std::thread runner_;
};

class TestClient {
   public:
    explicit TestClient(std::uint16_t port) {
#ifdef _WIN32
        fd_ = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        if (fd_ == INVALID_SOCKET) throw std::runtime_error("socket failed");
        const DWORD timeout = 2000;
        if (::setsockopt(fd_, SOL_SOCKET, SO_RCVTIMEO,
                         reinterpret_cast<const char*>(&timeout), sizeof(timeout)) == SOCKET_ERROR) {
            (void)::closesocket(fd_);
            fd_ = INVALID_SOCKET;
            throw std::runtime_error("setsockopt timeout failed");
        }
#else
        fd_ = ::socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
        if (fd_ < 0) throw std::runtime_error("socket failed");
        timeval timeout{};
        timeout.tv_sec = 2;
        (void)::setsockopt(fd_, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
#endif
        sockaddr_in address{};
        address.sin_family = AF_INET;
        address.sin_port = ::htons(port);
#ifdef _WIN32
        if (::InetPtonA(AF_INET, "127.0.0.1", &address.sin_addr) != 1 ||
            ::connect(fd_, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) == SOCKET_ERROR) {
            (void)::closesocket(fd_);
            fd_ = INVALID_SOCKET;
            throw std::runtime_error("connect failed");
        }
#else
        (void)::inet_pton(AF_INET, "127.0.0.1", &address.sin_addr);
        if (::connect(fd_, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) < 0) {
            (void)::close(fd_);
            fd_ = -1;
            throw std::runtime_error("connect failed");
        }
#endif
    }
    ~TestClient() {
#ifdef _WIN32
        if (fd_ != INVALID_SOCKET) (void)::closesocket(fd_);
#else
        if (fd_ >= 0) (void)::close(fd_);
#endif
    }
    [[nodiscard]] bool send_text(const std::string& text) const {
        std::size_t offset = 0U;
        while (offset < text.size()) {
#ifdef _WIN32
            const auto remaining = text.size() - offset;
            const int amount = remaining > static_cast<std::size_t>(INT_MAX) ? INT_MAX : static_cast<int>(remaining);
            const int count = ::send(fd_, text.data() + offset, amount, 0);
            if (count == SOCKET_ERROR) {
                if (::WSAGetLastError() == WSAEINTR) continue;
                return false;
            }
#else
            const auto count = ::send(fd_, text.data() + offset, text.size() - offset, MSG_NOSIGNAL);
            if (count < 0) {
                if (errno == EINTR) continue;
                return false;
            }
#endif
            if (count <= 0) return false;
            offset += static_cast<std::size_t>(count);
        }
        return true;
    }
    [[nodiscard]] std::optional<std::string> read_line() {
        for (;;) {
            const auto newline = input_.find('\n');
            if (newline != std::string::npos) {
                auto line = input_.substr(0U, newline + 1U);
                input_.erase(0U, newline + 1U);
                return line;
            }
            char bytes[512];
#ifdef _WIN32
            const int count = ::recv(fd_, bytes, static_cast<int>(sizeof(bytes)), 0);
            if (count == SOCKET_ERROR) {
                if (::WSAGetLastError() == WSAEINTR) continue;
                return std::nullopt;
            }
#else
            const auto count = ::recv(fd_, bytes, sizeof(bytes), 0);
            if (count < 0) {
                if (errno == EINTR) continue;
                return std::nullopt;
            }
#endif
            if (count == 0) return std::nullopt;
            input_.append(bytes, static_cast<std::size_t>(count));
        }
    }
   private:
    net::NativeSocket fd_{net::kInvalidSocket};
    std::string input_;
};

void register_user(TestClient& client, const std::string& nickname) {
    ASSERT_TRUE(client.send_text("NICK " + nickname + "\n"));
    EXPECT_EQ(client.read_line(), "OK NICK " + nickname + "\n");
}

}  // namespace

TEST(TcpChatLearnerTest, BindsAnEphemeralPort) {
    TestServer server;
    EXPECT_NE(server.port(), 0U);
}

TEST(TcpChatLearnerTest, RejectsInvalidBacklog) {
    net::ChatServerConfig config;
    config.backlog = 0;
    EXPECT_THROW(net::ChatServer(std::move(config)), std::invalid_argument);
}

TEST(TcpChatLearnerTest, RejectsInvalidClientLimit) {
    net::ChatServerConfig config;
    config.max_clients = 0U;
    EXPECT_THROW(net::ChatServer(std::move(config)), std::invalid_argument);
}

TEST(TcpChatLearnerTest, RegistersNickname) {
    TestServer server;
    TestClient alice(server.port());
    register_user(alice, "alice");
}

TEST(TcpChatLearnerTest, RejectsDuplicateNickname) {
    TestServer server;
    TestClient alice(server.port());
    TestClient bob(server.port());
    register_user(alice, "alice");
    ASSERT_TRUE(bob.send_text("NICK alice\n"));
    EXPECT_EQ(bob.read_line(), "ERR nickname unavailable\n");
}

TEST(TcpChatLearnerTest, BroadcastsMessagesToOtherClients) {
    TestServer server;
    TestClient alice(server.port());
    TestClient bob(server.port());
    register_user(alice, "alice");
    register_user(bob, "bob");
    EXPECT_EQ(alice.read_line(), "* bob joined\n");
    ASSERT_TRUE(alice.send_text("MSG hello\n"));
    EXPECT_EQ(bob.read_line(), "alice: hello\n");
}

TEST(TcpChatLearnerTest, HandlesFragmentedCommands) {
    TestServer server;
    TestClient alice(server.port());
    ASSERT_TRUE(alice.send_text("NI"));
    std::this_thread::sleep_for(10ms);
    ASSERT_TRUE(alice.send_text("CK alice\n"));
    EXPECT_EQ(alice.read_line(), "OK NICK alice\n");
}

TEST(TcpChatLearnerTest, RejectsMessageBeforeRegistration) {
    TestServer server;
    TestClient alice(server.port());
    ASSERT_TRUE(alice.send_text("MSG hello\n"));
    EXPECT_EQ(alice.read_line(), "ERR register first\n");
}

TEST(TcpChatLearnerTest, DisconnectsOnQuit) {
    TestServer server;
    TestClient alice(server.port());
    TestClient bob(server.port());
    register_user(alice, "alice");
    register_user(bob, "bob");
    EXPECT_EQ(alice.read_line(), "* bob joined\n");
    ASSERT_TRUE(alice.send_text("QUIT\n"));
    EXPECT_EQ(bob.read_line(), "* alice left\n");
    EXPECT_EQ(alice.read_line(), std::nullopt);
}

TEST(TcpChatLearnerTest, StopRequestWakesEventLoop) {
    net::ChatServer server;
    auto finished = std::async(std::launch::async, [&server] { server.run(); });
    const auto deadline = std::chrono::steady_clock::now() + 1s;
    while (!server.running() && std::chrono::steady_clock::now() < deadline) {
        std::this_thread::yield();
    }
    ASSERT_TRUE(server.running());
    server.request_stop();
    EXPECT_EQ(finished.wait_for(1s), std::future_status::ready);
    finished.get();
    EXPECT_FALSE(server.running());
}

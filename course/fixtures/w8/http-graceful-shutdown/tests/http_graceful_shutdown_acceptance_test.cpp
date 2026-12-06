#include "../../http_test_socket.hpp"
#include "http_server.hpp"

#include <gtest/gtest.h>


#include <atomic>
#include <chrono>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <utility>

using namespace std::chrono_literals;
using namespace cppapplab::http;

namespace {

class TestServer {
   public:
    explicit TestServer(HttpServerConfig config = {}, Router router = make_default_router())
        : server_([&] {
              config.port = 0U;
              return HttpServer(std::move(config), std::move(router));
          }()) {
        runner_ = std::thread([this] { server_.run(); });
        const auto deadline = std::chrono::steady_clock::now() + 2s;
        while (!server_.running() && std::chrono::steady_clock::now() < deadline) {
            std::this_thread::yield();
        }
        if (!server_.running()) {
            server_.request_stop();
            runner_.join();
            throw std::runtime_error("HTTP server did not start");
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

    void request_stop() noexcept {
        server_.request_stop();
    }

    void join() {
        if (runner_.joinable()) {
            runner_.join();
        }
    }

   private:
    HttpServer server_;
    std::thread runner_;
};

class TestClient {
   public:
    explicit TestClient(std::uint16_t port) {
        fd_ = http_test_socket::open_stream();
        if (fd_ == http_test_socket::invalid) {
            throw std::runtime_error("socket failed");
        }

        if (!http_test_socket::set_receive_timeout(fd_)) {
            http_test_socket::close(fd_);
            fd_ = http_test_socket::invalid;
            throw std::runtime_error("setsockopt receive timeout failed");
        }

        sockaddr_in address{};
        address.sin_family = AF_INET;
        address.sin_port = htons(port);
        (void)::inet_pton(AF_INET, "127.0.0.1", &address.sin_addr);
        if (::connect(fd_, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) < 0) {
            (void)http_test_socket::close(fd_);
            fd_ = http_test_socket::invalid;
            throw std::runtime_error("connect failed");
        }
    }

    TestClient(const TestClient&) = delete;
    TestClient& operator=(const TestClient&) = delete;

    ~TestClient() {
        if (fd_ != http_test_socket::invalid) {
            (void)http_test_socket::close(fd_);
        }
    }

    [[nodiscard]] bool send_all(std::string_view bytes) const {
        std::size_t offset = 0U;
        while (offset < bytes.size()) {
            const auto sent =
                http_test_socket::send(fd_, bytes.data() + offset, bytes.size() - offset);
            if (sent > 0) {
                offset += static_cast<std::size_t>(sent);
            } else if (sent < 0 && http_test_socket::interrupted()) {
                continue;
            } else {
                return false;
            }
        }
        return true;
    }

    [[nodiscard]] std::string read_response() {
        std::size_t header_end = read_buffer_.find("\r\n\r\n");
        while (header_end == std::string::npos) {
            receive_more();
            header_end = read_buffer_.find("\r\n\r\n");
        }

        const std::string headers = read_buffer_.substr(0U, header_end);
        const std::string prefix = "Content-Length: ";
        const std::size_t position = headers.find(prefix);
        if (position == std::string::npos) {
            throw std::runtime_error("response is missing Content-Length");
        }
        const std::size_t value_begin = position + prefix.size();
        const std::size_t line_end = headers.find("\r\n", value_begin);
        const std::string length_text =
            headers.substr(value_begin, line_end == std::string::npos ? std::string::npos
                                                                      : line_end - value_begin);
        const std::size_t body_size = static_cast<std::size_t>(std::stoull(length_text));
        const std::size_t response_size = header_end + 4U + body_size;
        while (read_buffer_.size() < response_size) {
            receive_more();
        }

        std::string response = read_buffer_.substr(0U, response_size);
        read_buffer_.erase(0U, response_size);
        return response;
    }

    [[nodiscard]] std::string read_until_eof() {
        std::string result = std::move(read_buffer_);
        read_buffer_.clear();
        char buffer[4096];
        for (;;) {
            const auto received = http_test_socket::receive(fd_, buffer, sizeof(buffer));
            if (received > 0) {
                result.append(buffer, static_cast<std::size_t>(received));
            } else if (received < 0 && http_test_socket::interrupted()) {
                continue;
            } else if (received < 0 && http_test_socket::timed_out()) {
                throw std::runtime_error("timed out waiting for connection close");
            } else {
                break;
            }
        }
        return result;
    }

   private:
    void receive_more() {
        char buffer[4096];
        for (;;) {
            const auto received = http_test_socket::receive(fd_, buffer, sizeof(buffer));
            if (received > 0) {
                read_buffer_.append(buffer, static_cast<std::size_t>(received));
                return;
            }
            if (received < 0 && http_test_socket::interrupted()) {
                continue;
            }
            if (received < 0 && http_test_socket::timed_out()) {
                throw std::runtime_error("timed out waiting for HTTP response bytes");
            }
            throw std::runtime_error("connection closed before a complete HTTP response");
        }
    }

    http_test_socket::Socket fd_{http_test_socket::invalid};
    std::string read_buffer_;
};

[[nodiscard]] std::string make_request(std::string_view target) {
    std::string wire = "GET ";
    wire.append(target.data(), target.size());
    wire += " HTTP/1.1\r\nHost: localhost\r\n\r\n";
    return wire;
}

[[nodiscard]] std::string response_body(const std::string& response) {
    const std::size_t split = response.find("\r\n\r\n");
    return split == std::string::npos ? std::string{} : response.substr(split + 4U);
}

void wait_for_flag(const std::atomic<bool>& flag) {
    const auto deadline = std::chrono::steady_clock::now() + 1s;
    while (!flag.load() && std::chrono::steady_clock::now() < deadline) {
        std::this_thread::yield();
    }
    if (!flag.load()) {
        throw std::runtime_error("timed out waiting for test handler");
    }
}

}  // namespace

TEST(HttpGracefulShutdownAcceptanceTest, ClosesAnIdleKeepAliveConnection) {
    TestServer server;
    TestClient client(server.port());

    ASSERT_TRUE(client.send_all(make_request("/hello")));
    const std::string response = client.read_response();
    ASSERT_NE(response.find("Connection: keep-alive\r\n"), std::string::npos);

    server.request_stop();
    server.join();
    EXPECT_TRUE(client.read_until_eof().empty());
}

TEST(HttpGracefulShutdownAcceptanceTest, DrainsInFlightRequestAndForcesConnectionClose) {
    std::atomic<bool> entered{false};
    Router router = make_default_router();
    router.add_route("GET", "/slow", [&entered](const HttpRequest&) {
        entered.store(true);
        std::this_thread::sleep_for(120ms);
        HttpResponse response;
        response.body = "drained";
        return response;
    });

    HttpServerConfig config;
    config.shutdown_timeout = 1s;
    TestServer server(config, std::move(router));
    TestClient client(server.port());

    ASSERT_TRUE(client.send_all(make_request("/slow")));
    ASSERT_NO_THROW(wait_for_flag(entered));
    server.request_stop();

    const std::string response = client.read_response();
    EXPECT_NE(response.find("HTTP/1.1 200 OK\r\n"), std::string::npos);
    EXPECT_NE(response.find("Connection: close\r\n"), std::string::npos);
    EXPECT_EQ(response_body(response), "drained");
    server.join();
    EXPECT_TRUE(client.read_until_eof().empty());
}

TEST(HttpGracefulShutdownAcceptanceTest, Returns503ForAnIncompleteRequestDuringShutdown) {
    TestServer server;
    TestClient client(server.port());

    ASSERT_TRUE(client.send_all("GET /hello HTTP/1.1\r\nHost: localhost\r\nX-Partial:"));
    std::this_thread::sleep_for(30ms);
    server.request_stop();

    const std::string response = client.read_response();
    EXPECT_NE(response.find("HTTP/1.1 503 Service Unavailable\r\n"), std::string::npos);
    EXPECT_NE(response.find("Connection: close\r\n"), std::string::npos);
    EXPECT_EQ(response_body(response), "503 Service Unavailable\n");
    server.join();
    EXPECT_TRUE(client.read_until_eof().empty());
}

TEST(HttpGracefulShutdownAcceptanceTest, ShutdownDeadlineClosesConnectionWhileHandlerFinishes) {
    std::atomic<bool> entered{false};
    Router router = make_default_router();
    router.add_route("GET", "/slow", [&entered](const HttpRequest&) {
        entered.store(true);
        std::this_thread::sleep_for(350ms);
        HttpResponse response;
        response.body = "late";
        return response;
    });

    HttpServerConfig config;
    config.shutdown_timeout = 120ms;
    TestServer server(config, std::move(router));
    TestClient client(server.port());

    ASSERT_TRUE(client.send_all(make_request("/slow")));
    ASSERT_NO_THROW(wait_for_flag(entered));
    server.request_stop();

    const auto started = std::chrono::steady_clock::now();
    EXPECT_TRUE(client.read_until_eof().empty());
    const auto elapsed = std::chrono::steady_clock::now() - started;
    EXPECT_LT(elapsed, 250ms);

    server.join();
}

TEST(HttpGracefulShutdownAcceptanceTest, RejectsZeroShutdownTimeout) {
    HttpServerConfig config;
    config.shutdown_timeout = 0ms;
    EXPECT_THROW(HttpServer{config}, std::invalid_argument);
}

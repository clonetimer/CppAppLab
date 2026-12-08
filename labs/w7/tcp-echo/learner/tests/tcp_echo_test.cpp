#include "tcp_echo.hpp"

#include <gtest/gtest.h>

#include <array>
#include <chrono>
#include <cstdint>
#include <future>
#include <stdexcept>
#include <string>
#include <thread>

using namespace std::chrono_literals;

namespace net = cppapplab::net;

TEST(TcpEchoLearnerTest, ServerBindsAnEphemeralPort) {
    net::TcpEchoServer server(0U);
    EXPECT_NE(server.port(), 0U);
}

TEST(TcpEchoLearnerTest, EchoesOneClientPayload) {
    net::TcpEchoServer server(0U);
    auto finished = std::async(std::launch::async, [&] { server.serve_one(); });
    const net::NativeSocket client = net::connect_tcp("127.0.0.1", server.port());
    const std::string message = "hello tcp";
    ASSERT_TRUE(net::send_all(client, message.data(), message.size()));
    (void)net::shutdown_socket_send(client);
    std::string response;
    std::array<char, 64> buffer{};
    for (;;) {
        const auto count = net::receive_socket(client, buffer.data(), buffer.size());
        if (count <= 0) {
            break;
        }
        response.append(buffer.data(), static_cast<std::size_t>(count));
    }
    net::close_socket(client);
    EXPECT_EQ(response, message);
    EXPECT_EQ(finished.wait_for(1s), std::future_status::ready);
    finished.get();
}

TEST(TcpEchoLearnerTest, SendAllAcceptsAnEmptyPayload) {
    net::TcpEchoServer server(0U);
    auto finished = std::async(std::launch::async, [&] { server.serve_one(); });
    const auto client = net::connect_tcp("127.0.0.1", server.port());
    EXPECT_TRUE(net::send_all(client, nullptr, 0U));
    (void)net::shutdown_socket_send(client);
    net::close_socket(client);
    finished.get();
}

TEST(TcpEchoLearnerTest, RejectsInvalidBacklog) {
    EXPECT_THROW(net::TcpEchoServer(0U, "127.0.0.1", 0), std::invalid_argument);
}

TEST(TcpEchoLearnerTest, RejectsInvalidIPv4Address) {
    EXPECT_THROW(net::TcpEchoServer(0U, "localhost"), std::invalid_argument);
}

TEST(TcpEchoLearnerTest, ClientRejectsInvalidIPv4Address) {
    EXPECT_THROW((void)net::connect_tcp("not-an-ip", 8080U), std::invalid_argument);
}

TEST(TcpEchoLearnerTest, ServerReportsBoundPort) {
    net::TcpEchoServer server(0U);
    EXPECT_GT(server.port(), 0U);
}

TEST(TcpEchoLearnerTest, EchoesBinaryPayload) {
    net::TcpEchoServer server(0U);
    auto finished = std::async(std::launch::async, [&] { server.serve_one(); });
    const net::NativeSocket client = net::connect_tcp("127.0.0.1", server.port());
    const std::string message("A\0B\nC", 5U);
    ASSERT_TRUE(net::send_all(client, message.data(), message.size()));
    (void)net::shutdown_socket_send(client);
    std::string response;
    char buffer[16]{};
    for (;;) {
        const auto count = net::receive_socket(client, buffer, sizeof(buffer));
        if (count <= 0) {
            break;
        }
        response.append(buffer, static_cast<std::size_t>(count));
    }
    net::close_socket(client);
    EXPECT_EQ(response, message);
    finished.get();
}

TEST(TcpEchoLearnerTest, EchoesLargePayload) {
    net::TcpEchoServer server(0U);
    auto finished = std::async(std::launch::async, [&] { server.serve_one(); });
    const net::NativeSocket client = net::connect_tcp("127.0.0.1", server.port());
    const std::string message(128U * 1024U, 'x');
    ASSERT_TRUE(net::send_all(client, message.data(), message.size()));
    (void)net::shutdown_socket_send(client);
    std::string response;
    char buffer[8192]{};
    for (;;) {
        const auto count = net::receive_socket(client, buffer, sizeof(buffer));
        if (count <= 0) {
            break;
        }
        response.append(buffer, static_cast<std::size_t>(count));
    }
    net::close_socket(client);
    EXPECT_EQ(response, message);
    finished.get();
}

TEST(TcpEchoLearnerTest, ServerClosesAcceptedClientOnPeerShutdown) {
    net::TcpEchoServer server(0U);
    auto finished = std::async(std::launch::async, [&] { server.serve_one(); });
    const net::NativeSocket client = net::connect_tcp("127.0.0.1", server.port());
    (void)net::shutdown_socket_send(client);
    char byte{};
    EXPECT_EQ(net::receive_socket(client, &byte, 1U), 0);
    net::close_socket(client);
    EXPECT_EQ(finished.wait_for(1s), std::future_status::ready);
    finished.get();
}

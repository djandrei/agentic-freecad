// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <chrono>
#include <functional>
#include <string>
#include <thread>
#include <vector>

#include <nlohmann/json.hpp>

#include <Base/CancelRequest.h>
#include <Mod/Agentic/App/CallControl.h>
#include <Mod/Agentic/App/Protocol.h>
#include <Mod/Agentic/App/RequestQueue.h>

using json = nlohmann::json;
using Agentic::CallControl;
using Agentic::Protocol;
using Agentic::RequestQueue;

namespace
{

std::string callOf(const std::string& tool)
{
    return json {
        {"jsonrpc", "2.0"},
        {"id", tool},
        {"method", "tools/call"},
        {"params", {{"name", tool}}},
    }
        .dump();
}

}  // namespace

// A request that arrives while a tool runs (the tool ran the event loop) starts
// only after that tool has returned and was answered; the order is kept.
TEST(RequestQueueTest, requestDuringACallWaitsForItsAnswer)
{
    Protocol protocol;
    RequestQueue queue(protocol);
    std::vector<std::string> events;
    auto reply = [&events](const std::string& response, bool) {
        events.push_back("answered " + json::parse(response)["id"].get<std::string>());
    };
    const json schema = {{"type", "object"}};
    for (const std::string name : {"second", "third"}) {
        protocol.addTool({name, "", schema, [&events, name](const json&) -> json {
                              events.push_back("ran " + name);
                              return json::object();
                          }});
    }
    protocol.addTool({"first", "", schema, [&](const json&) -> json {
                          events.emplace_back("first begins");
                          queue.submit(callOf("second"), "second", reply);
                          queue.submit(callOf("third"), "third", reply);
                          events.emplace_back("first ends");
                          return json::object();
                      }});

    queue.submit(callOf("first"), "first", reply);

    const std::vector<std::string> expected {
        "first begins",
        "first ends",
        "answered first",
        "ran second",
        "answered second",
        "ran third",
        "answered third",
    };
    EXPECT_EQ(events, expected);
}

TEST(RequestQueueTest, notificationGetsAnEmptyReply)
{
    Protocol protocol;
    RequestQueue queue(protocol);
    std::vector<std::string> replies;
    queue.submit(
        R"({"jsonrpc":"2.0","method":"notifications/initialized"})",
        "",
        [&](const std::string& response, bool) { replies.push_back(response); }
    );
    EXPECT_EQ(replies, std::vector<std::string> {""});
}

// The transport's thread hands every message to CallControl first; here the
// tool itself does it, as if the cancellation came in while it runs.
class CancelTest: public ::testing::Test
{
protected:
    void SetUp() override
    {
        protocol.addTool({"work", "", {{"type", "object"}}, [this](const json&) -> json {
                              ++runs;
                              if (whileRunning) {
                                  whileRunning();
                              }
                              stopped = Base::CancelRequest::isSet();
                              return {{"done", !stopped}};
                          }});
    }

    static std::string cancellationOf(const std::string& id)
    {
        return json {
            {"jsonrpc", "2.0"},
            {"method", "notifications/cancelled"},
            {"params", {{"requestId", id}}},
        }
            .dump();
    }

    /// Receives and runs a call of the tool; returns its result.
    json run(const std::string& client)
    {
        std::string key;
        EXPECT_FALSE(CallControl::instance().receive(client, callOf("work"), key));
        return submit(key);
    }

    json submit(const std::string& key)
    {
        json result;
        queue.submit(callOf("work"), key, [&](const std::string& response, bool cancelled) {
            result = json::parse(response)["result"];
            reportedCancelled = cancelled;
        });
        return result;
    }

    Protocol protocol;
    RequestQueue queue {protocol};
    std::function<void()> whileRunning;
    int runs {0};
    bool stopped {false};
    bool reportedCancelled {false};
    std::string ignored;
};

TEST_F(CancelTest, cancellationStopsTheRunningCall)
{
    whileRunning = [this] {
        EXPECT_TRUE(CallControl::instance().receive("a", cancellationOf("work"), ignored));
    };
    const json result = run("a");
    EXPECT_TRUE(stopped);
    EXPECT_TRUE(reportedCancelled);
    EXPECT_TRUE(result["isError"].get<bool>());
    EXPECT_EQ(result["structuredContent"]["reason"], "client");
    EXPECT_EQ(result["structuredContent"]["result"]["done"], false);

    // The next call starts afresh.
    whileRunning = nullptr;
    const json next = run("a");
    EXPECT_FALSE(stopped);
    EXPECT_FALSE(reportedCancelled);
    EXPECT_FALSE(next["isError"].get<bool>());
}

TEST_F(CancelTest, aRequestCancelledWhileItWaitsDoesNotRun)
{
    std::string key;
    CallControl::instance().receive("a", callOf("work"), key);
    CallControl::instance().receive("a", cancellationOf("work"), ignored);
    const json result = submit(key);
    EXPECT_EQ(runs, 0);
    EXPECT_TRUE(result["isError"].get<bool>());
    EXPECT_TRUE(reportedCancelled);
}

TEST_F(CancelTest, anotherClientCannotCancelTheCall)
{
    whileRunning = [this] {
        CallControl::instance().receive("b", cancellationOf("work"), ignored);
    };
    EXPECT_FALSE(run("a")["isError"].get<bool>());
    EXPECT_FALSE(stopped);
}

TEST_F(CancelTest, cancellingAnUnknownRequestDoesNothing)
{
    EXPECT_TRUE(CallControl::instance().receive("a", cancellationOf("never made"), ignored));
    EXPECT_FALSE(run("a")["isError"].get<bool>());
}

TEST_F(CancelTest, malformedCancellationsAreAccepted)
{
    for (const char* params : {"null", "[]", "3", "{}", R"({"requestId":null})"}) {
        const std::string line
            = std::string(R"({"jsonrpc":"2.0","method":"notifications/cancelled","params":)")
            + params + "}";
        EXPECT_TRUE(CallControl::instance().receive("a", line, ignored)) << params;
    }
    for (const char* line : {"", "[1]", "nonsense", R"({"method":5})"}) {
        EXPECT_FALSE(CallControl::instance().receive("a", line, ignored)) << line;
    }
}

TEST_F(CancelTest, timeoutStopsTheCall)
{
    protocol.addTool(
        {"wait", "", {{"type", "object"}}, [](const json&) -> json {
             const auto end = std::chrono::steady_clock::now() + std::chrono::seconds(10);
             while (!Base::CancelRequest::isSet() && std::chrono::steady_clock::now() < end) {
                 std::this_thread::sleep_for(std::chrono::milliseconds(5));
             }
             return {{"stopped", Base::CancelRequest::isSet()}};
         }}
    );
    const json request = {
        {"jsonrpc", "2.0"},
        {"id", 1},
        {"method", "tools/call"},
        {"params", {{"name", "wait"}, {"arguments", {{"timeoutSeconds", 0.05}}}}},
    };
    const json result = protocol.handleRequest(request)["result"];
    EXPECT_TRUE(result["isError"].get<bool>());
    EXPECT_EQ(result["structuredContent"]["reason"], "timeout");
    EXPECT_EQ(result["structuredContent"]["result"]["stopped"], true);
    EXPECT_FALSE(Base::CancelRequest::isSet());
}

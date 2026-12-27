// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include <Mod/Agentic/App/Protocol.h>
#include <Mod/Agentic/App/RequestQueue.h>

using json = nlohmann::json;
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
    auto reply = [&events](const std::string& response) {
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
                          queue.submit(callOf("second"), reply);
                          queue.submit(callOf("third"), reply);
                          events.emplace_back("first ends");
                          return json::object();
                      }});

    queue.submit(callOf("first"), reply);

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
        [&](const std::string& r) { replies.push_back(r); }
    );
    EXPECT_EQ(replies, std::vector<std::string> {""});
}

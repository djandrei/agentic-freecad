// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include "CallControl.h"
#include "Protocol.h"
#include "RequestQueue.h"

namespace Agentic
{

RequestQueue::RequestQueue(Protocol& protocol)
    : protocol(protocol)
{}

void RequestQueue::submit(std::string line, std::string key, Reply reply)
{
    waiting.push_back({std::move(line), std::move(key), std::move(reply)});
    if (running) {
        return;  // the loop below, further up the stack, takes it
    }
    running = true;
    while (!waiting.empty()) {
        const Entry entry = std::move(waiting.front());
        waiting.pop_front();
        CallControl::instance().begin(entry.key);
        const std::string response = protocol.handleLine(entry.line);
        const CallControl::Reason stopped = CallControl::instance().end();
        entry.reply(response, stopped == CallControl::Reason::Client);
    }
    running = false;
}

}  // namespace Agentic

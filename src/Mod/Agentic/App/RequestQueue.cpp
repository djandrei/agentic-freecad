// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include "Protocol.h"
#include "RequestQueue.h"

namespace Agentic
{

RequestQueue::RequestQueue(Protocol& protocol)
    : protocol(protocol)
{}

void RequestQueue::submit(std::string line, Reply reply)
{
    waiting.push_back({std::move(line), std::move(reply)});
    if (running) {
        return;  // the loop below, further up the stack, takes it
    }
    running = true;
    while (!waiting.empty()) {
        const Entry entry = std::move(waiting.front());
        waiting.pop_front();
        entry.reply(protocol.handleLine(entry.line));
    }
    running = false;
}

}  // namespace Agentic

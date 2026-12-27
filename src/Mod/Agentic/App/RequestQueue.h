// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <deque>
#include <functional>
#include <string>

#include <Mod/Agentic/AgenticGlobal.h>

namespace Agentic
{

class Protocol;

/// Runs the requests of a transport one after the other, on the main thread.
///
/// FreeCAD runs the event loop inside long operations (the progress bar does it
/// during a recompute), so a transport can receive a request while an earlier
/// one is still being handled. Such a request waits here until the earlier one
/// is answered, instead of running in the middle of it.
class AgenticExport RequestQueue
{
public:
    /// Receives the response, or an empty string for a notification, and
    /// whether the client cancelled the request.
    using Reply = std::function<void(const std::string& response, bool cancelled)>;

    explicit RequestQueue(Protocol& protocol);

    /// Handles the request now, or after the ones before it when called from
    /// within one of them. `key` comes from CallControl::receive().
    void submit(std::string line, std::string key, Reply reply);

private:
    struct Entry
    {
        std::string line;
        std::string key;
        Reply reply;
    };

    Protocol& protocol;
    std::deque<Entry> waiting;
    bool running {false};
};

}  // namespace Agentic

// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <mutex>
#include <optional>
#include <set>
#include <string>

#include <Mod/Agentic/AgenticGlobal.h>

namespace Agentic
{

/// Stops the running tool call: when the client cancels it
/// (notifications/cancelled) or when its timeoutSeconds have passed.
///
/// Calls run on the main thread, so a request to stop comes from another one: a
/// transport's thread or the watching thread of this class. It reaches the work
/// in two ways. Base::CancelRequest ends C++ operations that look at it: a
/// recompute between two features, and OpenCASCADE operations that report
/// progress. Python code gets the exception Agentic.Cancelled, but only inside
/// an Interruptible scope, so that saving a document is never cut short.
/// Anything else runs to its end.
class AgenticExport CallControl
{
public:
    enum class Reason
    {
        None,
        Client,
        Timeout,
    };

    static CallControl& instance();

    /// For a transport, on its own thread, with every message it receives.
    /// `scope` keeps the ids of different clients apart. A cancellation is acted
    /// on at once and true is returned: the message needs no further handling.
    /// For a request, `key` is set to the name begin() expects.
    bool receive(const std::string& scope, const std::string& message, std::string& key);

    /// Around the handling of one request, on the main thread. A request that
    /// was cancelled while it waited starts out cancelled.
    void begin(const std::string& key);
    /// Returns why the request was stopped, if it was.
    Reason end();

    Reason reason() const;
    bool isCancelled() const;

    /// Limits the outermost tool call to `seconds`; 0 is no limit.
    class AgenticExport ToolScope
    {
    public:
        explicit ToolScope(double seconds);
        ~ToolScope();
        ToolScope(const ToolScope&) = delete;
        ToolScope& operator=(const ToolScope&) = delete;
    };

    /// While one exists, a cancelled call raises Agentic.Cancelled in the Python
    /// code that runs. Throws when the call is cancelled already.
    class AgenticExport Interruptible
    {
    public:
        Interruptible();
        ~Interruptible();
        Interruptible(const Interruptible&) = delete;
        Interruptible& operator=(const Interruptible&) = delete;
    };

    /// The same for Python callers, which cannot hold a scope.
    void enterInterruptible();
    void leaveInterruptible();

private:
    CallControl();
    void trigger(Reason why);  // with the mutex held
    void clear();              // with the mutex held
    void watch();
    static int raiseInPython(void*);

    std::mutex mutex;
    std::condition_variable changed;
    std::string current;
    std::set<std::string> waiting;
    std::set<std::string> cancelledWhileWaiting;
    std::optional<std::chrono::steady_clock::time_point> deadline;
    int toolDepth {0};
    std::atomic<Reason> why {Reason::None};
    std::atomic<int> interruptible {0};
};

}  // namespace Agentic

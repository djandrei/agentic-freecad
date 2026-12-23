// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <functional>
#include <memory>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include <Mod/Agentic/AgenticGlobal.h>

#include "AgentConfig.h"
#include "SessionObserver.h"

namespace Agentic
{

class Protocol;
class StdioServer;
class HttpServer;
class StderrLogger;
class MessageLog;
class SessionManager;

/// The one agent-mode runtime of the process.
///
/// It owns the protocol object with its tools and, when agent mode was
/// requested on the command line, the transport that feeds it. The GUI part of
/// the module announces itself through setGuiAvailable() and can listen to the
/// request/response stream to show it.
class AgenticExport Runtime
{
public:
    static Runtime& instance();

    const AgentConfig& config() const;
    /// The capabilities switched off by AGENTIC_CAPABILITIES_OFF, read once
    /// when the runtime is created and fixed for the process.
    const std::vector<std::string>& capabilitiesOff() const;
    Protocol& protocol();
    MessageLog& messages();
    SessionManager& sessions();
    ObserverList& observers();

    /// Starts the configured transport. Returns true when a transport is now
    /// running; false when agent mode is off or the transport failed.
    bool start();
    bool isRunning() const;

    /// For a process without a GUI event loop (FreeCADCmd): starts the
    /// transport and runs a QCoreApplication loop until the transport ends.
    /// Returns the process exit code.
    int serve();

    /// The HTTP endpoint while the HTTP transport runs, else empty.
    std::string httpUrl() const;
    /// The HTTP transport while it runs, else null. The viewer manages its
    /// access tokens through it.
    HttpServer* httpServer() const;

    void setGuiAvailable(bool available);
    bool guiAvailable() const;


    /// The tool whose call is running on the main thread, or empty.
    const std::string& currentTool() const;

    /// The person watching can pause the agent: every tool call then fails
    /// with a message saying so, until resumed.
    void setPaused(bool paused);
    bool isPaused() const;

    /// Modal dialogs auto-answered while a tool ran (filled by the GUI part).
    void noteDialog(nlohmann::json dialog);
    nlohmann::json takeDialogs();

private:
    Runtime();
    ~Runtime();

    /// Makes SIGTERM end the process in order (hosting contract H-4): no new
    /// tool call is taken, the call in progress finishes and is answered, the
    /// token file is removed and the exit code is 0.
    void installTerminationHandler();
    void requestShutdown();
    void finishShutdown();

    AgentConfig cfg;
    std::vector<std::string> capsOff;
    ObserverList observerList;
    std::unique_ptr<MessageLog> messageLog;
    std::unique_ptr<SessionManager> sessionManager;
    std::unique_ptr<Protocol> proto;
    std::unique_ptr<StdioServer> stdio;
    std::unique_ptr<HttpServer> http;
    std::unique_ptr<StderrLogger> logger;
    bool gui {false};
    std::string runningTool;
    bool paused {false};
    bool shuttingDown {false};
    nlohmann::json dialogs = nlohmann::json::array();
};

}  // namespace Agentic

// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <set>
#include <system_error>

#ifndef _WIN32
# include <csignal>
# include <fcntl.h>
# include <sys/stat.h>
# include <unistd.h>
#endif

#include <QRandomGenerator>
#include <QSocketNotifier>
#include <QTimer>

#include <Base/Console.h>
#include <Base/Interpreter.h>

#include "AddonTools.h"
#include "DocTools.h"
#include "DocumentTools.h"
#include "EngineSession.h"
#include "HttpServer.h"
#include "PreferenceTools.h"
#include "MessageLog.h"
#include "Protocol.h"
#include "Runtime.h"
#include "ScriptEngine.h"
#include "SessionManager.h"
#include "SessionTools.h"
#include "ShapeTools.h"
#include "SketchTools.h"
#include "StderrLogger.h"
#include "StdioServer.h"
#include "Tools.h"

namespace Agentic
{

namespace
{

/// Writes the bearer token to path, readable and writable by the owner only.
/// The token goes to a temporary file next to path, then is renamed into
/// place, so a process waiting for path never reads a partial token and an
/// existing file or symbolic link at path is replaced, not followed. Leaves no
/// temporary file on failure.
bool writeTokenFile(const std::filesystem::path& path, const std::string& token)
{
    std::error_code ec;
#ifdef _WIN32
    std::filesystem::path tmp = path;
    tmp += ".tmp";

    std::filesystem::remove(tmp, ec);

    {
        std::ofstream create(tmp, std::ios::trunc);
        if (!create) {
            return false;
        }
    }

    std::filesystem::permissions(
        tmp,
        std::filesystem::perms::owner_read | std::filesystem::perms::owner_write,
        std::filesystem::perm_options::replace,
        ec
    );
    if (!ec) {
        std::ofstream out(tmp, std::ios::trunc);
        out << token << '\n';
        out.close();
        if (!out) {
            ec = std::make_error_code(std::errc::io_error);
        }
    }
#else
    // The temporary file has a name nobody can predict and is created
    // exclusively, without following a link, and owner-only from the start
    // (hosting contract H-2): a file or link planted under its name makes the
    // open fail instead of receiving the token.
    std::filesystem::path tmp = path;
    tmp += "." + QString::number(QRandomGenerator::system()->generate64(), 16).toStdString() + ".tmp";

    const int fd
        = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, S_IRUSR | S_IWUSR);
    if (fd < 0) {
        return false;
    }
    // The umask can only have removed permission bits; set exactly 0600.
    const std::string line = token + '\n';
    bool written = ::fchmod(fd, S_IRUSR | S_IWUSR) == 0
        && ::write(fd, line.data(), line.size()) == static_cast<ssize_t>(line.size());
    written = ::close(fd) == 0 && written;
    if (!written) {
        ec = std::make_error_code(std::errc::io_error);
    }
#endif
    if (!ec) {
        std::filesystem::rename(tmp, path, ec);
    }
    if (ec) {
        std::error_code ignored;
        std::filesystem::remove(tmp, ignored);
        return false;
    }
    return true;
}

#ifndef _WIN32
/// SIGTERM reaches the event loop through this pipe: the signal handler may
/// only call async-signal-safe functions, so it writes one byte and a socket
/// notifier on the main thread does the rest.
int terminationPipe[2] = {-1, -1};

void onTerminationSignal(int /*signal*/)
{
    const int savedErrno = errno;
    const char byte = 1;
    // Nothing can be done about a failed write here; a full pipe means a
    // shutdown is already pending.
    [[maybe_unused]] const ssize_t written = ::write(terminationPipe[1], &byte, 1);
    errno = savedErrno;
}
#endif

/// The tools the `network` switch removes: every tool that downloads or
/// changes where downloads come from. A new downloading tool goes here.
const std::set<std::string> networkTools {
    "addon_catalog",
    "addon_install",
    "addon_registry_add",
    "docs_update",
};

/// The tools the `code` switch removes: every tool that runs Python the agent
/// supplies. Add-on loading, macro import and macro commands are refused where
/// they happen (agentic_addons.py, agentic_shapes.py, Gui/CommandEngine.cpp).
const std::set<std::string> codeTools {
    "python_run",
    "python_reset",
};

std::string trimmed(const std::string& text)
{
    std::size_t begin = 0;
    std::size_t end = text.size();
    while (begin < end && std::isspace(static_cast<unsigned char>(text[begin]))) {
        ++begin;
    }
    while (end > begin && std::isspace(static_cast<unsigned char>(text[end - 1]))) {
        --end;
    }
    return text.substr(begin, end - begin);
}

/// Parses AGENTIC_CAPABILITIES_OFF, a comma-separated list of capability names
/// (hosting contract H-11). Empty and unknown names are ignored; the known
/// names are `network` and `code`.
std::vector<std::string> capabilitiesFromEnvironment()
{
    std::vector<std::string> off;
    const char* value = std::getenv("AGENTIC_CAPABILITIES_OFF");
    if (!value) {
        return off;
    }
    const std::string list(value);
    std::size_t start = 0;
    while (start <= list.size()) {
        std::size_t comma = list.find(',', start);
        if (comma == std::string::npos) {
            comma = list.size();
        }
        const std::string name = trimmed(list.substr(start, comma - start));
        if ((name == "network" || name == "code")
            && std::find(off.begin(), off.end(), name) == off.end()) {
            off.push_back(name);
        }
        start = comma + 1;
    }
    return off;
}

}  // namespace

Runtime& Runtime::instance()
{
    // Never destroyed on purpose: the runtime holds a console observer and a
    // transport thread, and the order of static destruction against the
    // console singleton and Qt is not something to depend on at exit.
    static Runtime* runtime = new Runtime();
    return *runtime;
}

Runtime::Runtime()
    : cfg(AgentConfig::fromApplication())
    , capsOff(capabilitiesFromEnvironment())
    , messageLog(std::make_unique<MessageLog>())
    , sessionManager(std::make_unique<SessionManager>(observerList, *messageLog, *this))
    , proto(std::make_unique<Protocol>())
{
    Base::Console().attachObserver(messageLog.get());

    // Before any registration: the GUI part registers its tools later, through
    // the same addTool(), so they are filtered as well.
    if (std::find(capsOff.begin(), capsOff.end(), "network") != capsOff.end()) {
        proto->disableTools(networkTools);
    }
    if (std::find(capsOff.begin(), capsOff.end(), "code") != capsOff.end()) {
        proto->disableTools(codeTools);
    }

    registerCoreTools(*proto, *this);
    registerCoreResources(*proto, *this);
    registerCorePrompts(*proto);
    registerSessionTools(*proto, *this);
    registerDocumentTools(*proto, *this);
    registerPreferenceTools(*proto, *this);
    registerScriptTools(*proto, *this);
    registerShapeTools(*proto, *this);
    registerSketchTools(*proto, *this);
    registerAddonTools(*proto, *this);
    registerDocTools(*proto, *this);

    proto->setToolGate([this](const std::string&) -> std::string {
        if (shuttingDown) {
            return "FreeCAD is shutting down and takes no more calls; nothing was changed.";
        }
        if (paused) {
            return "The person watching FreeCAD has paused the agent. Wait, then retry the call; "
                   "nothing was changed.";
        }
        return {};
    });

    proto->setToolHooks(
        [this](const std::string& name, const nlohmann::json& args) {
            runningTool = name;
            for (EngineSession* session : sessionManager->list()) {
                session->setCurrentTool(name);
            }
            observerList.each([&](SessionObserver& o) { o.toolStarted(name, args); });
        },
        [this](const std::string& name, const nlohmann::json& args, double ms, bool ok) {
            runningTool.clear();
            observerList.each([&](SessionObserver& o) { o.toolCalled(name, args, ms, ok); });
            if (shuttingDown) {
                // SIGTERM arrived while this call ran. Back in the event loop
                // the transport has written the answer; then the process ends.
                QTimer::singleShot(0, QCoreApplication::instance(), [this] { finishShutdown(); });
            }
        }
    );
}

Runtime::~Runtime() = default;

const AgentConfig& Runtime::config() const
{
    return cfg;
}

const std::vector<std::string>& Runtime::capabilitiesOff() const
{
    return capsOff;
}

Protocol& Runtime::protocol()
{
    return *proto;
}

MessageLog& Runtime::messages()
{
    return *messageLog;
}

SessionManager& Runtime::sessions()
{
    return *sessionManager;
}

ObserverList& Runtime::observers()
{
    return observerList;
}

bool Runtime::start()
{
    if (!cfg.enabled) {
        return false;
    }
    if (isRunning()) {
        return true;
    }

    if (!cfg.project.empty()) {
        try {
            prepareOpenedProject(sessionManager->open(cfg.project, true));
        }
        catch (const std::exception& e) {
            Base::Console().error("Agentic: cannot open project {}: {}\n", cfg.project, e.what());
        }
    }

    if (cfg.stdio && !cfg.tokenFile.empty()) {
        // Straight to stderr: stdio mode silences the console and the stderr
        // logger is not attached yet.
        std::fprintf(stderr, "Agentic: --agent-token-file applies only to the HTTP transport\n");
        std::fflush(stderr);
        return false;
    }

    installTerminationHandler();

    if (cfg.stdio) {
        logger = std::make_unique<StderrLogger>();
        Base::Console().attachObserver(logger.get());

        stdio = std::make_unique<StdioServer>(*proto);
        stdio->start();
        Base::Console().log("Agentic: MCP server listening on stdin/stdout\n");
        return true;
    }

    // Checked before the cast to quint16, which would turn -1 into 65535.
    if (cfg.port < 0 || cfg.port > 65535) {
        Base::Console().error("Agentic: --agent-port must be between 0 and 65535, got {}\n", cfg.port);
        return false;
    }
    auto server = std::make_unique<HttpServer>(*proto);
    if (!server->listen(static_cast<quint16>(cfg.port))) {
        Base::Console().error("Agentic: cannot listen on 127.0.0.1:{}\n", cfg.port);
        return false;
    }
    // The token file is written only once the server listens, so its
    // appearance tells the launching process that requests can be sent.
    if (!cfg.tokenFile.empty()
        && !writeTokenFile(std::filesystem::path(cfg.tokenFile), server->token().toStdString())) {
        Base::Console().error("Agentic: cannot write the token file {}\n", cfg.tokenFile);
        return false;
    }
    http = std::move(server);
    if (!cfg.tokenFile.empty()) {
        // The token file goes away with the server, however the event loop
        // ends: SIGTERM, a closed window or sys.exit().
        QObject::connect(
            QCoreApplication::instance(),
            &QCoreApplication::aboutToQuit,
            QCoreApplication::instance(),
            [file = std::filesystem::path(cfg.tokenFile)] {
                std::error_code ec;
                std::filesystem::remove(file, ec);
                if (ec) {
                    Base::Console().error(
                        "Agentic: cannot remove the token file {}: {}\n",
                        file.string(),
                        ec.message()
                    );
                }
            }
        );
    }

    // The client needs these lines; they go to stderr whatever the console
    // settings are, in a form that can be pasted. With a token file the token
    // stays out of stderr, which a supervisor may collect into its logs.
    const std::string url = http->url().toStdString();
    const std::string token = http->token().toStdString();
    std::fprintf(stderr, "Agentic: MCP server at %s\n", url.c_str());
    if (cfg.tokenFile.empty()) {
        std::fprintf(stderr, "Agentic: token %s\n", token.c_str());
        std::fprintf(
            stderr,
            "Agentic: claude mcp add --transport http freecad %s --header \"Authorization: "
            "Bearer %s\"\n",
            url.c_str(),
            token.c_str()
        );
    }
    else {
        std::fprintf(stderr, "Agentic: token written to %s\n", cfg.tokenFile.c_str());
    }
    std::fflush(stderr);
    Base::Console().log("Agentic: MCP server at {}\n", url);
    return true;
}

void Runtime::installTerminationHandler()
{
#ifndef _WIN32
    if (::pipe(terminationPipe) != 0) {
        Base::Console().error(
            "Agentic: no pipe for SIGTERM, the process will not shut down in order\n"
        );
        return;
    }
    for (const int fd : terminationPipe) {
        ::fcntl(fd, F_SETFD, FD_CLOEXEC);
    }
    ::fcntl(terminationPipe[1], F_SETFL, O_NONBLOCK);

    auto notifier
        = new QSocketNotifier(terminationPipe[0], QSocketNotifier::Read, QCoreApplication::instance());
    QObject::connect(notifier, &QSocketNotifier::activated, notifier, [this, notifier] {
        notifier->setEnabled(false);
        requestShutdown();
    });

    struct sigaction action {};
    action.sa_handler = onTerminationSignal;
    sigemptyset(&action.sa_mask);
    action.sa_flags = SA_RESTART;
    sigaction(SIGTERM, &action, nullptr);
#endif
}

void Runtime::requestShutdown()
{
    Base::Console().log("Agentic: SIGTERM received, shutting down\n");
    shuttingDown = true;  // the tool gate refuses every call from here on
    if (runningTool.empty()) {
        finishShutdown();
    }
    // Otherwise a tool is running an event loop of its own (that is how this
    // was reached); the finish hook ends the process once the call returns.
}

void Runtime::finishShutdown()
{
    if (http) {
        http->close();
    }
    // Every mutating tool call has saved its documents before it returned, so
    // nothing is left to save. The token file is removed on aboutToQuit.
    QCoreApplication::exit(0);
}

bool Runtime::isRunning() const
{
    return stdio != nullptr || http != nullptr;
}

int Runtime::serve()
{
    std::unique_ptr<QCoreApplication> app;
    if (!QCoreApplication::instance()) {
        static int argc = 1;
        static char name[] = "FreeCAD";
        static char* argv[] = {name, nullptr};
        app = std::make_unique<QCoreApplication>(argc, argv);
    }
    if (!start()) {
        return 1;
    }
    // Called from Python (the AgenticServe script): release the GIL while the
    // loop runs; tools that touch Python take it back.
    Base::PyGILStateRelease release;
    return QCoreApplication::exec();
}

std::string Runtime::httpUrl() const
{
    return http ? http->url().toStdString() : std::string();
}

HttpServer* Runtime::httpServer() const
{
    return http.get();
}

void Runtime::setGuiAvailable(bool available)
{
    gui = available;
}

bool Runtime::guiAvailable() const
{
    return gui;
}

const std::string& Runtime::currentTool() const
{
    return runningTool;
}

void Runtime::setPaused(bool value)
{
    paused = value;
}

bool Runtime::isPaused() const
{
    return paused;
}

void Runtime::noteDialog(nlohmann::json dialog)
{
    dialogs.push_back(std::move(dialog));
}

nlohmann::json Runtime::takeDialogs()
{
    nlohmann::json out = dialogs;
    dialogs = nlohmann::json::array();
    return out;
}

}  // namespace Agentic

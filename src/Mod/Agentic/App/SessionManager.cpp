// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include <algorithm>

#include "EngineSession.h"
#include "PyBridge.h"
#include "Runtime.h"
#include "SessionManager.h"

namespace fs = std::filesystem;

namespace Agentic
{

namespace
{

/// Whether inner is outer or lies inside it; both are canonical paths.
bool isWithin(const fs::path& inner, const fs::path& outer)
{
    auto i = inner.begin();
    for (auto o = outer.begin(); o != outer.end(); ++o, ++i) {
        if (i == inner.end() || *i != *o) {
            return false;
        }
    }
    return true;
}

/// While the `code` capability is switched off, refuses a project folder that is,
/// lies inside or contains a folder Python imports code from. The agent's file
/// tools write only inside projects, so nothing it writes can then be imported
/// (by object_create's module import, a document's Python proxy, or FreeCAD's
/// start-up loading of the user's Mod folder).
void refuseImportFolder(const Runtime& runtime, const fs::path& folder)
{
    const auto& off = runtime.capabilitiesOff();
    if (std::find(off.begin(), off.end(), "code") == off.end()) {
        return;
    }
    const nlohmann::json out = callPython("agentic_script", "import_folders", nlohmann::json::object());
    for (const auto& entry : out["folders"]) {
        const fs::path imports(entry.get<std::string>());
        if (isWithin(folder, imports) || isWithin(imports, folder)) {
            throw std::invalid_argument(
                folder.string()
                + " cannot be a project while code is switched off "
                  "(AGENTIC_CAPABILITIES_OFF=code): Python imports code from "
                + imports.string()
            );
        }
    }
}

}  // namespace

SessionManager::SessionManager(ObserverList& observers, MessageLog& messages, Runtime& runtime)
    : observerList(observers)
    , messageLog(messages)
    , runtime(runtime)
{}

SessionManager::~SessionManager() = default;

EngineSession& SessionManager::open(const fs::path& root, bool create)
{
    refuseImportFolder(runtime, fs::weakly_canonical(fs::absolute(root)));
    fs::path folder = root;
    if (!fs::exists(folder)) {
        if (!create) {
            throw std::invalid_argument("no such folder: " + root.string());
        }
        fs::create_directories(folder);
    }
    if (!fs::is_directory(folder)) {
        throw std::invalid_argument("not a folder: " + root.string());
    }
    folder = fs::weakly_canonical(folder);

    for (const auto& session : sessions) {
        if (session->project().root() == folder) {
            setCurrent(session.get());
            return *session;
        }
    }

    auto session = std::make_unique<EngineSession>(folder, observerList, messageLog, runtime);
    EngineSession* raw = session.get();
    sessions.push_back(std::move(session));
    observerList.each([raw](SessionObserver& o) { o.projectOpened(raw->project()); });
    setCurrent(raw);
    return *raw;
}

EngineSession* SessionManager::find(const std::string& nameOrPath) const
{
    for (const auto& session : sessions) {
        if (session->project().settings().name == nameOrPath) {
            return session.get();
        }
    }
    std::error_code ec;
    const fs::path wanted = fs::weakly_canonical(fs::path(nameOrPath), ec);
    if (!ec) {
        for (const auto& session : sessions) {
            if (session->project().root() == wanted) {
                return session.get();
            }
        }
    }
    return nullptr;
}

std::vector<EngineSession*> SessionManager::list() const
{
    std::vector<EngineSession*> out;
    for (const auto& session : sessions) {
        out.push_back(session.get());
    }
    return out;
}

EngineSession* SessionManager::current() const
{
    return active;
}

void SessionManager::setCurrent(EngineSession* session)
{
    if (active == session) {
        return;
    }
    active = session;
    observerList.each([session](SessionObserver& o) {
        o.currentProjectChanged(session ? &session->project() : nullptr);
    });
}

ObserverList& SessionManager::observers()
{
    return observerList;
}

}  // namespace Agentic

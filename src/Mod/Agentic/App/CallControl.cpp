// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include <stdexcept>
#include <thread>

#include <Python.h>

#include <nlohmann/json.hpp>

#include <Base/CancelRequest.h>

#include "CallControl.h"
#include "PyBridge.h"

using json = nlohmann::json;

namespace Agentic
{

namespace
{

// Python code can swallow the exception (a feature's execute() reports it as an
// error of the feature), so it is raised again after this time.
constexpr std::chrono::milliseconds raiseInterval {500};

std::string keyOf(const std::string& scope, const json& id)
{
    return scope + "/" + id.dump(-1, ' ', false, json::error_handler_t::replace);
}

}  // namespace

CallControl& CallControl::instance()
{
    // Never destroyed on purpose: its thread runs until the process ends.
    static auto control = new CallControl();
    return *control;
}

CallControl::CallControl()
{
    std::thread([this] { watch(); }).detach();
}

bool CallControl::receive(const std::string& scope, const std::string& message, std::string& key)
{
    key.clear();
    const json parsed = json::parse(message, nullptr, false);
    if (!parsed.is_object()) {
        return false;  // the protocol answers it with an error
    }
    std::lock_guard<std::mutex> lock(mutex);
    if (parsed.contains("id")) {
        key = keyOf(scope, parsed["id"]);
        waiting.insert(key);
        return false;
    }
    if (parsed.value("method", json()) != "notifications/cancelled") {
        return false;
    }
    const json params = parsed.value("params", json::object());
    if (!params.is_object() || !params.contains("requestId")) {
        return true;
    }
    const std::string target = keyOf(scope, params["requestId"]);
    if (target == current) {
        trigger(Reason::Client);
    }
    else if (waiting.count(target) != 0) {
        cancelledWhileWaiting.insert(target);
    }
    // Otherwise the request is answered already or was never made.
    return true;
}

void CallControl::begin(const std::string& key)
{
    std::lock_guard<std::mutex> lock(mutex);
    current = key;
    waiting.erase(key);
    if (cancelledWhileWaiting.erase(key) != 0) {
        trigger(Reason::Client);
    }
}

CallControl::Reason CallControl::end()
{
    std::lock_guard<std::mutex> lock(mutex);
    current.clear();
    const Reason was = why;
    clear();
    return was;
}

CallControl::Reason CallControl::reason() const
{
    return why;
}

bool CallControl::isCancelled() const
{
    return why != Reason::None;
}

void CallControl::trigger(Reason reason)
{
    if (why != Reason::None) {
        return;
    }
    why = reason;
    Base::CancelRequest::set(true);
    changed.notify_all();
}

void CallControl::clear()
{
    why = Reason::None;
    deadline.reset();
    Base::CancelRequest::set(false);
    changed.notify_all();
}

void CallControl::watch()
{
    std::unique_lock<std::mutex> lock(mutex);
    while (true) {
        if (why != Reason::None) {
            if (interruptible > 0) {
                Py_AddPendingCall(&CallControl::raiseInPython, this);
            }
            changed.wait_for(lock, raiseInterval);
        }
        else if (!deadline) {
            changed.wait(lock);
        }
        else if (std::chrono::steady_clock::now() >= *deadline) {
            trigger(Reason::Timeout);
        }
        else {
            changed.wait_until(lock, *deadline);
        }
    }
}

// Python calls this on the main thread, between two of its instructions. The
// call may have ended since it was asked for.
int CallControl::raiseInPython(void* self)
{
    auto control = static_cast<CallControl*>(self);
    if (control->interruptible == 0 || !control->isCancelled()) {
        return 0;
    }
    PyErr_SetString(cancelledException(), "the tool call was stopped");
    return -1;
}

CallControl::ToolScope::ToolScope(double seconds)
{
    CallControl& control = instance();
    std::lock_guard<std::mutex> lock(control.mutex);
    // A script can call a tool in-process; the limit of the outer call holds.
    if (control.toolDepth++ == 0 && seconds > 0) {
        using namespace std::chrono;
        control.deadline = steady_clock::now()
            + duration_cast<steady_clock::duration>(duration<double>(std::min(seconds, 1e6)));
        control.changed.notify_all();
    }
}

CallControl::ToolScope::~ToolScope()
{
    CallControl& control = instance();
    std::lock_guard<std::mutex> lock(control.mutex);
    if (--control.toolDepth == 0) {
        // The reason stays until end() when a transport made the request.
        const Reason was = control.why;
        control.clear();
        if (!control.current.empty()) {
            control.why = was;
        }
    }
}

CallControl::Interruptible::Interruptible()
{
    instance().enterInterruptible();
}

CallControl::Interruptible::~Interruptible()
{
    instance().leaveInterruptible();
}

void CallControl::enterInterruptible()
{
    std::lock_guard<std::mutex> lock(mutex);
    if (why != Reason::None) {
        throw std::runtime_error("the tool call was stopped");
    }
    ++interruptible;
}

void CallControl::leaveInterruptible()
{
    --interruptible;
}

}  // namespace Agentic

// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include <Base/Console.h>
#include <Base/Interpreter.h>
#include <Base/PyObjectBase.h>
#include <Gui/MainWindow.h>

#include <Mod/Agentic/App/Runtime.h>

#include "CommandEngine.h"
#include "DialogGuard.h"
#include "GuiTools.h"
#include "ViewTools.h"
#include "ViewerBridge.h"
#include "ViewerShell.h"

namespace AgenticGui
{

class Module: public Py::ExtensionModule<Module>
{
public:
    Module()
        : Py::ExtensionModule<Module>("AgenticGui")
    {
        add_varargs_method(
            "viewerState",
            &Module::viewerState,
            "viewerState() -> str: the agent viewer's panels as JSON, or 'null' outside agent mode"
        );
        add_varargs_method(
            "isCommandActive",
            &Module::isCommandActive,
            "isCommandActive(name) -> bool: whether a GUI command can run now. Creates the "
            "command's action first, as the classic GUI does before testing a command."
        );
        initialize("The GUI part of the Agentic module: the agent viewer.");
    }

private:
    Py::Object viewerState(const Py::Tuple& args)
    {
        if (!PyArg_ParseTuple(args.ptr(), "")) {
            throw Py::Exception();
        }
        Agentic::ViewerBridge* bridge = Agentic::ViewerBridge::instance();
        if (!bridge) {
            return Py::String("null");
        }
        nlohmann::json state = bridge->viewerState();
        if (Agentic::ViewerShell* shell = Agentic::ViewerShell::instance()) {
            state.update(shell->panelState());
        }
        return Py::String(state.dump());
    }

    Py::Object isCommandActive(const Py::Tuple& args)
    {
        const char* name = nullptr;
        if (!PyArg_ParseTuple(args.ptr(), "s", &name)) {
            throw Py::Exception();
        }
        return Py::Boolean(Agentic::CommandEngine::isActive(name));
    }
};

PyObject* initModule()
{
    // NOLINTNEXTLINE(cppcoreguidelines-owning-memory): ownership passes to the interpreter
    auto newModule = new Module;
    return Base::Interpreter().addModule(newModule);
}

void installAgentMode()
{
    Agentic::Runtime& runtime = Agentic::Runtime::instance();
    runtime.setGuiAvailable(true);
    Agentic::registerGuiTools(runtime.protocol(), runtime);
    Agentic::registerViewTools(runtime.protocol(), runtime);
    Agentic::DialogGuard::install();
    if (!runtime.config().enabled) {
        return;
    }

    Gui::MainWindow* mw = Gui::getMainWindow();
    auto shell = new Agentic::ViewerShell(mw);

    // This runs during InitGui.py, before the event loop. A zero-timer fires as
    // soon as the loop starts, after the workbench, toolbars and window settings
    // are in place. MainWindow::guiInitialized is not used: it is skipped for a
    // hidden window and the module must not depend on how the window is shown.
    QTimer::singleShot(0, shell, [shell, &runtime] {
        shell->apply();
        if (!runtime.start()) {
            // The server cannot run (a bad port, a port in use, a refused option)
            // and has said why: exit with an error instead of running on without
            // listening. sys.exit raises Base::SystemExitException, which
            // GUIApplication::notify turns into the process's exit code.
            Base::Interpreter().runString("import sys\nsys.exit(1)");
        }
        if (Agentic::ViewerBridge* bridge = Agentic::ViewerBridge::instance()) {
            bridge->updateStatus();  // the server URL is known now
        }
    });
}

}  // namespace AgenticGui

/* Python entry */
PyMOD_INIT_FUNC(AgenticGui)
{
    Base::Console().log("Loading GUI of Agentic module... ");
    PyObject* mod = AgenticGui::initModule();
    AgenticGui::installAgentMode();
    Base::Console().log("done\n");
    PyMOD_Return(mod);
}

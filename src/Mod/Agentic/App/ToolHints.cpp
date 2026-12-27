// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include <map>

#include "ToolHints.h"

namespace Agentic
{

namespace
{

struct Hints
{
    bool readOnly;     ///< leaves the project, FreeCAD and the view as they were
    bool destructive;  ///< can replace or remove something that was there, undoable or not
    bool idempotent;   ///< the same call again changes nothing more
    bool openWorld;    ///< reaches beyond the project: the network, or code it runs
};

// One table for all tools, so that the choices can be reviewed together. A tool
// that writes a file under a name the caller gives counts as destructive, because
// it replaces a file of that name. Filling the download cache does not count as a
// change. `import` can run a macro, and a command or an addon can do anything.
const std::map<std::string, Hints> hintTable {
    // name, {readOnly, destructive, idempotent, openWorld}
    {"addon_catalog", {true, false, true, true}},
    {"addon_files", {true, false, true, false}},
    {"addon_install", {false, true, false, true}},
    {"addon_installed", {true, false, true, false}},
    {"addon_registry_add", {false, false, true, false}},
    {"addon_registry_list", {true, false, true, false}},
    {"addon_remove", {false, true, true, false}},
    {"camera_get", {true, false, true, false}},
    {"camera_set", {false, false, true, false}},
    {"changes_get", {true, false, true, false}},
    {"clearance_check", {true, false, true, false}},
    {"command_info", {true, false, true, false}},
    {"command_list", {false, false, true, false}},
    {"command_run", {false, true, false, true}},
    {"docs_api", {true, false, true, false}},
    {"docs_command", {true, false, true, false}},
    {"docs_page", {true, false, true, true}},
    {"docs_search", {true, false, true, false}},
    {"docs_status", {true, false, true, false}},
    {"docs_update", {false, false, true, true}},
    {"document_close", {false, true, true, false}},
    {"document_list", {true, false, true, false}},
    {"document_new", {false, true, false, false}},
    {"document_open", {false, false, true, false}},
    {"document_recompute", {false, false, true, false}},
    {"document_redo", {false, true, false, false}},
    {"document_save", {false, true, true, false}},
    {"document_undo", {false, true, false, false}},
    {"drawing_export", {false, true, true, false}},
    {"export", {false, true, true, false}},
    {"file_delete", {false, true, true, false}},
    {"file_formats", {true, false, true, false}},
    {"file_list", {true, false, true, false}},
    {"file_read", {true, false, true, false}},
    {"file_rename", {false, true, false, false}},
    {"file_write", {false, true, true, false}},
    {"geometry_check", {true, false, true, false}},
    {"geometry_info", {true, false, true, false}},
    {"import", {false, true, false, true}},
    {"log_get", {true, false, true, false}},
    {"object_create", {false, false, false, false}},
    {"object_delete", {false, true, true, false}},
    {"object_dependencies", {true, false, true, false}},
    {"object_edit", {false, false, true, false}},
    {"object_edit_end", {false, false, true, false}},
    {"object_get", {true, false, true, false}},
    {"object_list", {true, false, true, false}},
    {"object_set", {false, true, true, false}},
    {"preferences_get", {true, false, true, false}},
    {"preferences_set", {false, true, true, false}},
    {"project_info", {true, false, true, false}},
    {"project_list", {true, false, true, false}},
    {"project_open", {false, false, true, false}},
    {"project_set", {false, true, true, false}},
    {"python_reset", {false, true, true, false}},
    {"python_run", {false, true, false, true}},
    {"selection_clear", {false, false, true, false}},
    {"selection_get", {true, false, true, false}},
    {"selection_set", {false, false, true, false}},
    {"shape_elements", {true, false, true, false}},
    {"sketch_add", {false, false, false, false}},
    {"sketch_constrain", {false, false, false, false}},
    {"sketch_get", {true, false, true, false}},
    {"sketch_remove", {false, true, false, false}},
    {"sketch_solve", {false, false, true, false}},
    {"status", {true, false, true, false}},
    {"task_accept", {false, true, false, false}},
    {"task_get", {true, false, true, false}},
    {"task_reject", {false, true, true, false}},
    {"task_set", {false, true, true, false}},
    {"version", {true, false, true, false}},
    {"view_capture", {false, true, true, false}},
    {"view_options", {false, false, true, false}},
    {"workbench_activate", {false, false, true, false}},
    {"workbench_list", {true, false, true, false}},
};

}  // namespace

nlohmann::json toolAnnotations(const std::string& name)
{
    const auto it = hintTable.find(name);
    if (it == hintTable.end()) {
        return nullptr;
    }
    const Hints& hints = it->second;
    return {
        {"readOnlyHint", hints.readOnly},
        {"destructiveHint", hints.destructive},
        {"idempotentHint", hints.idempotent},
        {"openWorldHint", hints.openWorld},
    };
}

}  // namespace Agentic

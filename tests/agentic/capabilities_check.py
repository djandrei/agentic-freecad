#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""End-to-end check of AGENTIC_CAPABILITIES_OFF (hosting contract H-11).

The variable is read once per process, so each case starts its own server
over stdio, with HOME and the XDG folders in a temporary directory (the
preferences the check writes never reach the user's own).

Code that must not run writes a marker file: an addon installed in each project,
a macro in the project, and a module in the project folder (where an agent can
write, outside FreeCAD's module and macro folders) that a saved document names
as its Python proxy.

1. Unset: the four download tools are listed and status reports no
   switched-off capability. This is the baseline tool list. The project's
   addon loads at start (its marker appears), and a document whose proxy comes
   from the project's module is saved. Control for the next case: an agent
   opens FreeCAD's user Macro folder (on sys.path) as a project, writes a
   module there, and object_create imports it through its type prefix.
2. `network, foo,,`: the download tools are missing and a call gets
   "Unknown tool"; every other tool is still listed; status and
   agentic://status report ["network"]; project_set and preferences_set on the
   registries do not bring a tool back; command_run (GUI) refuses the Addon
   Manager commands, even with its first-run warning marked read; docs_page and agentic://wiki/{page}
   serve a cached page but refuse an uncached page and a refresh; the Python
   download helpers refuse even after python_run clears the variable.
3. `code, foo`: python_run and python_reset are missing and a call gets
   "Unknown tool"; every other tool is still listed; status reports ["code"];
   the project's addon is not loaded, at start or by project_open, which says
   `notLoaded`; import refuses a macro; command_run (GUI) refuses the macro
   commands and the Python package manager; opening the saved document does not import its proxy's module;
   project_open refuses the user Macro folder and a folder containing
   FreeCAD's user data folder, so nothing can be planted where Python imports
   from; preferences_set refuses Macro/MacroPath, which FreeCAD puts on sys.path
   at the next start. No marker appears.
4. `foo, ,bar`: unknown names are ignored: the tool list equals the baseline.

    python3 tests/agentic/capabilities_check.py build/relWithDebInfo/bin/FreeCADCmd
    python3 tests/agentic/capabilities_check.py build/relWithDebInfo/bin/FreeCAD
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcp_client import StdioClient, ToolError  # noqa: E402

NETWORK_TOOLS = {"addon_catalog", "addon_install", "addon_registry_add", "docs_update"}
CODE_TOOLS = {"python_run", "python_reset"}
CODE_REFUSED = "code is switched off"
MARKERS = ("addon", "addon2", "macro", "proxy", "planted")
PLANTED = "capcheck_planted"
CACHED_PAGE = "Agentic_Capabilities_Page"
REFUSED = "downloads are switched off"


def expect_error(fragment, function, *args, **kwargs):
    try:
        function(*args, **kwargs)
    except ToolError as err:
        assert fragment in str(err), f"expected {fragment!r} in: {err}"
        return
    raise AssertionError(f"expected an error containing {fragment!r}")


def server(binary, folder, capabilities):
    env = {
        "HOME": os.path.join(folder, "home"),
        "XDG_CONFIG_HOME": os.path.join(folder, "config"),
        "XDG_DATA_HOME": os.path.join(folder, "data"),
        "XDG_CACHE_HOME": os.path.join(folder, "cache"),
        "AGENTIC_FREECAD_CACHE": os.path.join(folder, "registries"),
        "AGENTIC_FREECAD_DOCS_CACHE": os.path.join(folder, "wiki"),
    }
    if capabilities is not None:
        env["AGENTIC_CAPABILITIES_OFF"] = capabilities
    return StdioClient(
        [binary, "--agent-stdio", "--project", os.path.join(folder, "project")], env=env
    )


def marker(folder, name):
    return os.path.join(folder, "markers", name)


def markers_written(folder):
    return sorted(n for n in MARKERS if os.path.exists(marker(folder, n)))


def clear_markers(folder):
    for name in MARKERS:
        if os.path.exists(marker(folder, name)):
            os.remove(marker(folder, name))


def touch_code(folder, name):
    return f"open({marker(folder, name)!r}, 'w').close()\n"


def write_code(folder):
    """Writes the code that leaves a marker when it runs."""

    def write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def touch(name):
        return touch_code(folder, name)

    os.makedirs(os.path.join(folder, "markers"))
    write(os.path.join(folder, "project", "Mod", "capcheck_addon", "Init.py"), touch("addon"))
    write(os.path.join(folder, "project2", "Mod", "capcheck_addon2", "Init.py"), touch("addon2"))
    write(os.path.join(folder, "project", "capcheck.FCMacro"), touch("macro"))
    write(
        os.path.join(folder, "project", "capcheck_proxy.py"),
        touch("proxy")
        + "\n\nclass Proxy:\n"
        "    def __init__(self, obj):\n"
        "        obj.Proxy = self\n\n"
        "    def dumps(self):\n"
        "        return None\n\n"
        "    def loads(self, state):\n"
        "        return None\n",
    )


def check_unset(binary, folder):
    with server(binary, folder, None) as fc:
        tools = set(fc.tools())
        assert NETWORK_TOOLS <= tools, f"missing with the variable unset: {NETWORK_TOOLS - tools}"
        assert CODE_TOOLS <= tools, f"missing with the variable unset: {CODE_TOOLS - tools}"
        assert fc.call("status")["capabilitiesOff"] == []
        assert markers_written(folder) == ["addon"], markers_written(folder)

        # A document whose proxy class comes from the project's module.
        fc.call("document_new", name="Proxied", file="proxied.FCStd")
        run = fc.call(
            "python_run",
            code="import sys\n"
            "sys.path.insert(0, project_root)\n"
            "import capcheck_proxy\n"
            "capcheck_proxy.Proxy(doc.addObject('App::FeaturePython', 'Proxied'))\n"
            "doc.save()\n",
        )
        assert run["ok"], run
        fc.call("document_close", document="Proxied")

        # The planting route the code switch closes.
        macro_dir = fc.call("python_run", code="FreeCAD.getUserMacroDir(True)")["value"]
        fc.call("project_open", path=macro_dir, create=True)
        fc.call("file_write", path=PLANTED + ".py", content=touch_code(folder, "planted"))
        fc.call("document_new", name="Planted")
        expect_error("unknown object type", fc.call, "object_create", type=PLANTED + "::Thing")
        os.remove(os.path.join(macro_dir, PLANTED + ".py"))
        assert markers_written(folder) == ["addon", "planted", "proxy"], markers_written(folder)
    clear_markers(folder)
    print(f"ok: unset, {len(tools)} tools including the download and Python tools")
    return tools, macro_dir


def check_network(binary, folder, baseline):
    with server(binary, folder, "network, foo,,") as fc:
        tools = set(fc.tools())
        assert tools == baseline - NETWORK_TOOLS, (
            f"unexpected tool list: missing {baseline - NETWORK_TOOLS - tools}, "
            f"extra {tools - (baseline - NETWORK_TOOLS)}"
        )
        for name in sorted(NETWORK_TOOLS):
            expect_error(f"Unknown tool: {name}", fc.call, name)

        assert fc.call("status")["capabilitiesOff"] == ["network"]
        status = json.loads(fc.request("resources/read", {"uri": "agentic://status"})
                            ["contents"][0]["text"])
        assert status["capabilitiesOff"] == ["network"], status

        # Project settings and preferences cannot switch the capability back on.
        fc.call("project_set", registries=["https://example.invalid/index.json"])
        fc.call("preferences_set", path="Mod/Agentic", key="UseDefaultRegistry", value=True)
        fc.call("preferences_set", path="Mod/Agentic", key="Registries",
                value="https://example.invalid/user.json")
        assert set(fc.tools()) == tools, "project_set or preferences_set changed the tool list"

        # The Addon Manager would download its catalogue (GUI only).
        if "command_run" in tools:
            fc.call("preferences_set", path="BaseApp/Preferences/Addons", key="readWarning2022",
                    value=True)
            for command in ("Std_AddonMgr", "Std_AddonMgrPip"):
                expect_error("network is switched off", fc.call, "command_run", name=command)

        # The wiki serves its cache only.
        page = fc.call("docs_page", page=CACHED_PAGE)
        assert page["fetched"] is False and "zorblax" in page["content"], page
        expect_error(REFUSED, fc.call, "docs_page", page=CACHED_PAGE, refresh=True)
        expect_error(REFUSED, fc.call, "docs_page", page="Part_Box")
        text = fc.request("resources/read", {"uri": f"agentic://wiki/{CACHED_PAGE}"})
        assert "zorblax" in text["contents"][0]["text"], text
        expect_error(REFUSED, fc.request, "resources/read", {"uri": "agentic://wiki/Part_Box"})

        # The download helpers refuse whatever python_run does to os.environ.
        script = (
            "import os, agentic_addons, agentic_docs\n"
            "os.environ.pop('AGENTIC_CAPABILITIES_OFF', None)\n"
            "for call in (lambda: agentic_addons._fetch('https://example.invalid/a.zip'),\n"
            "             lambda: agentic_addons._git_clone('https://example.invalid/a.git', None, '/nonexistent'),\n"
            "             lambda: agentic_docs._fetch('https://example.invalid/p.md', 10)):\n"
            "    try:\n"
            "        call()\n"
            "        print('DOWNLOADED')\n"
            "    except RuntimeError as err:\n"
            "        print('REFUSED', err)\n"
        )
        result = json.dumps(fc.call("python_run", code=script))
        assert result.count("REFUSED downloads are switched off") == 3, result
        assert "DOWNLOADED" not in result, result
    print(f"ok: network off, {len(NETWORK_TOOLS)} tools gone, cache-only wiki, helpers refuse")


def check_code(binary, folder, baseline, macro_dir):
    with server(binary, folder, "code, foo") as fc:
        tools = set(fc.tools())
        assert tools == baseline - CODE_TOOLS, (
            f"unexpected tool list: missing {baseline - CODE_TOOLS - tools}, "
            f"extra {tools - (baseline - CODE_TOOLS)}"
        )
        for name in sorted(CODE_TOOLS):
            expect_error(f"Unknown tool: {name}", fc.call, name)
        assert fc.call("status")["capabilitiesOff"] == ["code"]

        # Addons: not loaded at start (--project) nor by project_open.
        opened = fc.call("project_open", path=os.path.join(folder, "project2"))
        addons = opened["addons"]
        assert len(addons) == 1 and CODE_REFUSED in addons[0]["notLoaded"], addons
        fc.call("project_open", path=os.path.join(folder, "project"))

        # A document naming a proxy module outside FreeCAD's folders opens
        # without importing it.
        fc.call("document_open", file="proxied.FCStd")

        expect_error(CODE_REFUSED, fc.call, "import", path="capcheck.FCMacro")
        if "command_run" in tools:
            for command in ("Std_DlgMacroExecute", "Std_DlgMacroExecuteDirect", "Std_RecentMacros",
                            "Std_AddonMgrPip"):
                expect_error(CODE_REFUSED, fc.call, "command_run", name=command)

        # No project where Python imports from: inside it, or containing it.
        for path in (macro_dir, os.path.join(folder, "data")):
            expect_error(CODE_REFUSED, fc.call, "project_open", path=path, create=True)
        # Nor a project folder put on sys.path at the next start.
        for path in ("BaseApp/Preferences/Macro", "User parameter:BaseApp/Preferences/Macro"):
            expect_error(CODE_REFUSED, fc.call, "preferences_set", path=path, key="MacroPath",
                         value=os.path.join(folder, "project"))
        # Nor the CAM post-processor search path: a CAM Job's onDocumentRestored
        # exec()s every *_post.py it finds there, so a crafted document plus a
        # planted <name>_post.py in the project would run code with code off.
        for path in ("BaseApp/Preferences/Mod/CAM", "User parameter:BaseApp/Preferences/Mod/CAM"):
            expect_error(CODE_REFUSED, fc.call, "preferences_set", path=path,
                         key="DefaultFilePath", value=os.path.join(folder, "project"))
        assert markers_written(folder) == [], markers_written(folder)
    print(
        f"ok: code off, {len(CODE_TOOLS)} tools gone, no addon, macro or proxy code ran, "
        "import folders refused as projects"
    )


def check_ignored(binary, folder, baseline):
    with server(binary, folder, "foo, ,bar") as fc:
        assert set(fc.tools()) == baseline, "unknown names changed the tool list"
        assert fc.call("status")["capabilitiesOff"] == []
    print("ok: foo, ,bar ignored, tool list unchanged")


def main(binary):
    # StdioClient starts from this process's environment: None must mean unset.
    os.environ.pop("AGENTIC_CAPABILITIES_OFF", None)
    with tempfile.TemporaryDirectory() as folder:
        for sub in ("home", "config", "data", "cache", "registries", "wiki"):
            os.makedirs(os.path.join(folder, sub))
        with open(os.path.join(folder, "wiki", CACHED_PAGE + ".md"), "w") as handle:
            handle.write("# Cached page\n\nzorblax\n")
        write_code(folder)
        baseline, macro_dir = check_unset(binary, folder)
        check_network(binary, folder, baseline)
        clear_markers(folder)
        check_code(binary, folder, baseline, macro_dir)
        check_ignored(binary, folder, baseline)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))

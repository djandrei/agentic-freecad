#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""End-to-end check of AGENTIC_CAPABILITIES_OFF (hosting contract H-11).

The variable is read once per process, so each case starts its own server
over stdio, with HOME and the XDG folders in a temporary directory (the
preferences the check writes never reach the user's own).

1. Unset: the four download tools are listed and status reports no
   switched-off capability. This is the baseline tool list.
2. `network, foo,,`: the download tools are missing and a call gets
   "Unknown tool"; every other tool is still listed; status and
   agentic://status report ["network"]; project_set and preferences_set on the
   registries do not bring a tool back; docs_page and agentic://wiki/{page}
   serve a cached page but refuse an uncached page and a refresh; the Python
   download helpers refuse even after python_run clears the variable.
3. `code,foo`: unknown names (and `code`, not implemented) are ignored: the
   tool list equals the baseline.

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


def check_unset(binary, folder):
    with server(binary, folder, None) as fc:
        tools = set(fc.tools())
        assert NETWORK_TOOLS <= tools, f"missing with the variable unset: {NETWORK_TOOLS - tools}"
        assert fc.call("status")["capabilitiesOff"] == []
    print(f"ok: unset, {len(tools)} tools including the download tools")
    return tools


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


def check_ignored(binary, folder, baseline):
    with server(binary, folder, "code,foo") as fc:
        assert set(fc.tools()) == baseline, "unknown names changed the tool list"
        assert fc.call("status")["capabilitiesOff"] == []
    print("ok: code,foo ignored, tool list unchanged")


def main(binary):
    # StdioClient starts from this process's environment: None must mean unset.
    os.environ.pop("AGENTIC_CAPABILITIES_OFF", None)
    with tempfile.TemporaryDirectory() as folder:
        for sub in ("home", "config", "data", "cache", "registries", "wiki", "project"):
            os.makedirs(os.path.join(folder, sub))
        with open(os.path.join(folder, "wiki", CACHED_PAGE + ".md"), "w") as handle:
            handle.write("# Cached page\n\nzorblax\n")
        baseline = check_unset(binary, folder)
        check_network(binary, folder, baseline)
        check_ignored(binary, folder, baseline)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))

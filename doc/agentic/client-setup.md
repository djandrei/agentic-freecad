# Connecting a client

The server speaks the Model Context Protocol over two transports. Both run
every request on FreeCAD's main thread, one at a time.

## stdio: the client starts FreeCAD

The client spawns FreeCAD and talks JSON-RPC over its stdin and stdout, one
message per line. No window is shown.

```bash
claude mcp add freecad -- env QT_QPA_PLATFORM=offscreen \
    /path/to/build/bin/FreeCAD --agent-stdio --project /path/to/project
```

The 3D views still need an X server for OpenGL, even with the `offscreen`
platform: without one, `view_capture` fails with `Offscreen rendering
failed`. On a machine with no display (a server, a container), run FreeCAD
under Xvfb, which renders with Mesa's software OpenGL:

```bash
claude mcp add freecad -- xvfb-run -a env QT_QPA_PLATFORM=offscreen \
    /path/to/build/bin/FreeCAD --agent-stdio --project /path/to/project
```

A launcher that builds FreeCAD's environment itself must pass both `DISPLAY`
and `XAUTHORITY`; with `DISPLAY` alone the X server refuses the connection
and there is no OpenGL context.

`FreeCADCmd --agent-stdio` works too, without the GUI tools (commands, task
panels, selection, camera, captures, edit mode, drawings): `status` reports
`gui: false` there.

The server owns stdout: on start it keeps a private duplicate of the
descriptor for its responses and points descriptor 1 at stderr, so a
`print` in an addon or a library writing to stdout cannot corrupt the
transport. Diagnostics go to stderr.

## HTTP: FreeCAD runs on its own, with the viewer

```bash
/path/to/build/bin/FreeCAD --agent --project /path/to/project        # viewer window
/path/to/build/bin/FreeCAD --agent --agent-port 7331                 # fixed port
QT_QPA_PLATFORM=offscreen FreeCAD --agent --agent-headless --agent-port 7331
```

`--agent-headless` shows no window but has the same need for an X server
for captures: on a machine with no display, start it under `xvfb-run -a`.

On start the server prints three lines on stderr:

```
Agentic: MCP server at http://127.0.0.1:7331/mcp
Agentic: token 3f9c...
Agentic: claude mcp add --transport http freecad http://127.0.0.1:7331/mcp --header "Authorization: Bearer 3f9c..."
```

The last one is ready to paste. The server listens on `127.0.0.1` only,
requires a bearer token, and refuses requests whose `Origin`
header is not local. In the viewer, **Tokens...** next to the server URL adds
and deletes tokens for this run (see `viewer.md`). Each request is a POST of one JSON-RPC message to
`/mcp`; there is no SSE stream.

When another program launches FreeCAD (a supervisor, a container sidecar),
add `--agent-token-file FILE` with a fixed `--agent-port`: the token is
written to `FILE` (owner read and write only) once the server listens, and
stderr shows `Agentic: token written to FILE` instead of the token. The file
appears complete in one step, so waiting for it is a readiness check. It
holds the `startup` token and is written once: tokens added or deleted in
the viewer later do not change it. It is removed when FreeCAD exits. With
`--agent-stdio` the option is refused and the server does not start.

```bash
QT_QPA_PLATFORM=offscreen FreeCAD --agent --agent-headless --agent-port 7331 \
    --project /work/project --agent-token-file /run/session/token
```

To stop the server, send it `SIGTERM` (both transports, Linux and macOS). It
takes no new tool call, lets the call in progress finish and answers it,
removes the token file and exits with code 0. Every tool call saves the
documents it changed before it returns, so the process can also be killed at
any moment without losing an answered call's work.

## Switching capabilities off

The environment variable `AGENTIC_CAPABILITIES_OFF` turns capabilities off
for both transports. It is a comma-separated list of names; empty and unknown
names are ignored. It is read once when FreeCAD starts, and nothing the agent
can do changes it afterwards: not `project_set`, `preferences_set` or
`python_run` (which could change `os.environ`, but the server does not read it
again). `status` and `agentic://status` list the switched-off capabilities in
`capabilitiesOff`.

- `network`: the tools that download or change where downloads come from
  (`addon_catalog`, `addon_install`, `addon_registry_add`, `docs_update`) are
  not registered. They are missing from `tools/list`, and a call gets the usual
  `Unknown tool` error. `docs_page` and `agentic://wiki/{page}` serve cached
  pages only and refuse a page that is not cached, or `refresh`. The addon and
  wiki download helpers refuse as well, and `command_run` refuses the Addon
  Manager (`Std_AddonMgr`, `Std_AddonMgrPip`), so no download path is left. This
  does not cut the network for `python_run`; the sandbox (below) does that.

- `code`: the paths that run Python the agent or a project supplies are
  closed. `python_run` and `python_reset` are not registered. A project's
  installed addons are not loaded, by `project_open` or `--project`; each
  addon's entry in the result has `notLoaded` saying why, and `addon_install`
  installs without loading. `import` refuses macros (`.py`, `.FCMacro`,
  `.FCScript`), and `command_run` refuses the macro commands
  (`Std_DlgMacroExecute`, `Std_DlgMacroExecuteDirect`, `Std_DlgMacroRecord`,
  `Std_MacroAttachDebugger`, `Std_RecentMacros` and macros bound to commands)
  and the Python package manager (`Std_AddonMgrPip`).
  `project_open` and `--project` refuse a folder that is, lies inside or
  contains a folder Python imports code from (`sys.path`, FreeCAD's module and
  macro folders, FreeCAD's user data folder). The file tools write only inside
  projects, so nothing the agent writes can be imported: not through
  `object_create`, which imports the module a type names (`Part::Box` imports
  `Part`), not as a document's Python proxy, and not by FreeCAD's start-up
  loading of the user's `Mod` folder. `preferences_set` refuses
  `BaseApp/Preferences/Macro` `MacroPath`, the folder FreeCAD puts on
  `sys.path` at its next start. Python proxies in opened documents
  follow FreeCAD's own rule: a document imports only modules already loaded or
  found in FreeCAD's module and macro folders, so with no project addons
  loaded those are FreeCAD's workbenches and what was already installed in
  the user's `Mod` and `Macro` folders. FreeCAD's start-up loading of that
  `Mod` folder is outside the agentic module; start FreeCAD with
  `--safe-mode` to skip it.

```bash
AGENTIC_CAPABILITIES_OFF=network,code FreeCAD --agent-stdio --project /work/project
```

## Without an MCP SDK

`tests/agentic/mcp_client.py` is a small client in the standard library, for
both transports; the end-to-end tests use it:

```python
from mcp_client import StdioClient

with StdioClient(["FreeCAD", "--agent-stdio", "--project", "/tmp/demo"]) as fc:
    fc.call("document_new", name="Demo")
    fc.call("object_create", type="Part::Box", properties={"Length": 20})
    print(fc.call("geometry_info")["objects"][0]["volume"])   # 2000.0 (20 x 10 x 10)
    fc.call("view_capture", width=400, height=300)
    png = fc.images[0]["data"]                                  # base64
```

`tests/agentic/e2e.py` is a longer example: one scenario through every tool
group.

## Containing the agent

The server's sandbox contains bugs, not the agent: `python_run` executes
arbitrary Python in a process that has FreeCAD's full file and network
access, and installing an addon runs its code. To contain the agent itself,
run FreeCAD in an operating-system sandbox. With bubblewrap on Linux:

```bash
PROJECT=/path/to/project
STATE=$HOME/.local/state/agentic-freecad      # FreeCAD settings and caches
mkdir -p "$PROJECT" "$STATE"
bwrap \
  --ro-bind / / \
  --dev /dev --proc /proc \
  --tmpfs /tmp \
  --bind "$PROJECT" "$PROJECT" \
  --bind "$STATE" "$STATE" \
  --setenv XDG_CONFIG_HOME "$STATE/config" \
  --setenv XDG_DATA_HOME "$STATE/data" \
  --setenv XDG_CACHE_HOME "$STATE/cache" \
  --setenv QT_QPA_PLATFORM offscreen \
  --unshare-all \
  --die-with-parent \
  /path/to/build/bin/FreeCAD --agent-stdio --project "$PROJECT"
```

The whole filesystem is read-only except the project folder, FreeCAD's state
folder and a private `/tmp`; `--unshare-all` also cuts the network, so addon
installs and wiki fetches fail cleanly (use `--share-net` to allow them).
The private `/tmp` also hides the X server's socket (`/tmp/.X11-unix`), so
captures fail unless Xvfb runs inside the sandbox (wrap the FreeCAD command in
`xvfb-run -a`).
Only the stdio transport works without a network: the HTTP server's
loopback is private to the sandbox.

Not verified on the development machine: `bwrap` could not create a user
namespace there (`setting up uid map: Permission denied`, which Ubuntu's
AppArmor restriction on unprivileged user namespaces produces). Where that
restriction applies, a container (Podman, Docker) with the project folder as
its only writable volume gives the same containment.

Agentic-FreeCAD is a fork of [FreeCAD](https://www.freecad.org) built for AI agents: a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server inside FreeCAD offers it to an agent as structured tools, and a person can watch the agent work in the viewer or run everything headless. It is based on upstream FreeCAD `main` at `487bcfa1e0` (2026-11-07, version 27.1.0 development), with nine test and GUI fixes from the fork that are meant for upstream. This is the fork's first release.

## What the fork provides

- An MCP server over stdio and HTTP, in the GUI binary (74 tools, 5 resources, 2 prompts) and in the console binary (55 tools, no views): projects and files, documents, objects and properties, sketches, workbench commands and task panels, Python, geometry checks, camera and captures, import and export, add-ons, and FreeCAD's documentation.
- The agent viewer (`--agent`): the model, the agent's calls, the Python it runs, the change log and messages, with a button to pause the agent. Without `--agent` it is the usual FreeCAD.
- Projects whose folder is always the current state: every modifying call saves its documents, and every change is logged with the Python that makes it. `python_run` is one transaction, rolled back on an error.
- Session-only HTTP access tokens, managed from the viewer or a token file.
- **Capability switches.** The environment variable `AGENTIC_CAPABILITIES_OFF`, a comma-separated list read once at start (empty and unknown names are ignored), turns capabilities off for the whole process; `status` reports them as `capabilitiesOff`.
    - `network`: the download tools (`addon_catalog`, `addon_install`, `addon_registry_add`, `docs_update`) are not registered, the wiki is served from its cache only, the Addon Manager commands are refused, and every download helper refuses before it connects.
    - `code`: `python_run` and `python_reset` are not registered; project add-ons are not loaded; `import` refuses macros; `command_run` refuses the macro commands and the Python package manager; a folder Python imports code from cannot be opened as a project, and the macro folder preference cannot be changed, so nothing the agent writes can be imported. Python proxies in opened documents follow FreeCAD's own rule (FreeCAD's module and macro folders only).

Documentation: [`doc/agentic/README.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.1/doc/agentic/README.md), client setup in [`client-setup.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.1/doc/agentic/client-setup.md) and the tool reference in [`tools.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.1/doc/agentic/tools.md).

## Files

| File | What it is |
|---|---|
| `agentic-freecad-2026.12.1-x86_64.AppImage` | Linux x86_64, the GUI (with the viewer) and the console binary in one file (about 770 MB) |
| `agentic-freecad-2026.12.1-src.tar.gz` | The complete source, including the submodules that GitHub's "Source code" archives leave out |
| `SHA256SUMS` | SHA-256 checksums of both files |

The files are not signed. Check them against `SHA256SUMS`:

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

There are no Windows or macOS builds; build those from the source tarball.

## Running the AppImage

```bash
chmod +x agentic-freecad-2026.12.1-x86_64.AppImage

# Headless, for Claude Code: the console binary, which needs no display (no view tools)
claude mcp add freecad -- /path/to/agentic-freecad-2026.12.1-x86_64.AppImage freecadcmd --agent-stdio --project /path/to/project

# Every tool, captures included, on a server without a display
claude mcp add freecad -- xvfb-run -a /path/to/agentic-freecad-2026.12.1-x86_64.AppImage --agent-stdio --project /path/to/project

# The viewer (MCP over HTTP; prints the URL and the token)
./agentic-freecad-2026.12.1-x86_64.AppImage --agent --project /path/to/project
```

The AppImage is FreeCAD's own conda-based bundle, Python included, built with upstream's recipe. It needs an x86-64-v2 processor and uses the system's OpenGL and fontconfig, like every AppImage. It mounts itself with FUSE; where FUSE is not available, such as in a container, set `APPIMAGE_EXTRACT_AND_RUN=1`. The GUI binary starts on X11 (`FREECAD_QT_QPA_PLATFORM` overrides it), so views and captures need a display, or Xvfb on a server. Tested on Ubuntu 24.04 and Fedora 45. `freecadcmd --version` reports `FreeCAD 27.1.0 Revision: agentic-2026.12.1 (<commit>)`.

## Building from source

```bash
tar -xzf agentic-freecad-2026.12.1-src.tar.gz
cd agentic-freecad-2026.12.1
pixi install --locked
pixi run bash package/bundle/build.sh     # FreeCAD's release build, installed into .pixi/envs/default
.pixi/envs/default/bin/freecadcmd --version
```

No `git submodule update` is needed, and the version comes from the tarball's `src/Build/Version.h`, not from git.

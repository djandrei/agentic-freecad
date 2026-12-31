Agentic-FreeCAD is a fork of [FreeCAD](https://www.freecad.org) built for AI agents: a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server inside FreeCAD offers it to an agent as structured tools, and a person can watch the agent work in the viewer or run everything headless. This release is sandbox hardening and security fixes: the tools, their arguments and the FreeCAD base are the same as in [agentic-2026.12.5](https://github.com/djandrei/agentic-freecad/releases/tag/agentic-2026.12.5), and so is the FreeCAD base (upstream `main` at `487bcfa1e0`, version 27.1.0 development). If you come from an earlier release, read the [2026.12.4 notes](https://github.com/djandrei/agentic-freecad/releases/tag/agentic-2026.12.4) too: they list what you may have to change.

## Changes since agentic-2026.12.5

- **Sandbox hardening and security fixes.** This release tightens how writes are confined to the agent's project folder, and closes a gap in the capability switches (`AGENTIC_CAPABILITIES_OFF`). No tool, argument or output changes: a client needs no changes.
- **Upgrade recommended**, especially if you run agentic-freecad as a hosted or multi-tenant service, or expose it to untrusted projects or documents.

The tools and their arguments are unchanged, so the [tool reference](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.6/doc/agentic/tools.md) is the same as in the previous release.

Documentation: [`doc/agentic/README.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.6/doc/agentic/README.md), client setup in [`client-setup.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.6/doc/agentic/client-setup.md) and the tool reference in [`tools.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.6/doc/agentic/tools.md).

## Files

| File | What it is |
|---|---|
| `agentic-freecad-2026.12.6-x86_64.AppImage` | Linux x86_64, the GUI (with the viewer) and the console binary in one file (about 770 MB) |
| `agentic-freecad-2026.12.6-src.tar.gz` | The complete source, including the submodules that GitHub's "Source code" archives leave out |
| `SHA256SUMS` | SHA-256 checksums of both files |

The files are not signed. Check them against `SHA256SUMS`:

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

There are no Windows or macOS builds; build those from the source tarball.

## Running the AppImage

```bash
chmod +x agentic-freecad-2026.12.6-x86_64.AppImage

# Headless, for Claude Code: the console binary, which needs no display (no view tools)
claude mcp add freecad -- /path/to/agentic-freecad-2026.12.6-x86_64.AppImage freecadcmd --agent-stdio --project /path/to/project

# Every tool, captures included, on a server without a display
claude mcp add freecad -- xvfb-run -a /path/to/agentic-freecad-2026.12.6-x86_64.AppImage --agent-stdio --project /path/to/project

# The viewer (MCP over HTTP; prints the URL and the token)
./agentic-freecad-2026.12.6-x86_64.AppImage --agent --project /path/to/project
```

The AppImage is FreeCAD's own conda-based bundle, Python included, built with upstream's recipe. It needs an x86-64-v2 processor and uses the system's OpenGL and fontconfig, like every AppImage. It mounts itself with FUSE; where FUSE is not available, such as in a container, set `APPIMAGE_EXTRACT_AND_RUN=1`. The GUI binary starts on X11 (`FREECAD_QT_QPA_PLATFORM` overrides it), so views and captures need a display, or Xvfb on a server. The AppImages of the earlier releases were tested on Ubuntu 24.04 and Fedora 45. `freecadcmd --version` reports `FreeCAD 27.1.0 Revision: agentic-2026.12.6 (<commit>)`.

## Building from source

```bash
tar -xzf agentic-freecad-2026.12.6-src.tar.gz
cd agentic-freecad-2026.12.6
pixi install --locked
pixi run bash package/bundle/build.sh     # FreeCAD's release build, installed into .pixi/envs/default
.pixi/envs/default/bin/freecadcmd --version
```

No `git submodule update` is needed, and the version comes from the tarball's `src/Build/Version.h`, not from git.

Agentic-FreeCAD is a fork of [FreeCAD](https://www.freecad.org) built for AI agents: a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server inside FreeCAD offers it to an agent as structured tools, and a person can watch the agent work in the viewer or run everything headless. This release makes the server safer to run under a supervisor (a container sidecar, a hosting platform): it shuts down in order, and its downloads and its token file are stricter. The tools are the same as in [agentic-2026.12.1](https://github.com/djandrei/agentic-freecad/releases/tag/agentic-2026.12.1), and so is the FreeCAD base (upstream `main` at `487bcfa1e0`, version 27.1.0 development).

## Changes since agentic-2026.12.1

- **Shutdown on `SIGTERM`** (Linux and macOS, both transports). The server takes no new tool call, lets the call in progress finish and answers it, and exits with code 0. Before, the process died at once with status 143 and the call got no answer. Every tool call saves the documents it changed before it returns, so nothing is saved at shutdown and the process can still be killed at any moment without losing an answered call's work.
- **The token file is removed when FreeCAD exits**, after `SIGTERM`, a closed viewer window or `sys.exit()`. Before, it stayed behind.
- **The token file is written more carefully.** Its temporary file has a random name and is created exclusively, without following a link, readable and writable by the owner only from the start. Before, it was a fixed `<file>.tmp` whose permissions were set after it was created. A program that watched for `<file>.tmp` will not see it any more; `<file>` still appears complete in one step.
- **Downloads use https only, including every redirect.** This covers add-on registries and archives and the wiki pages. Before, an https URL could be redirected to http, and the wiki download did not check the scheme.
- **`git clone` is limited to https** (`GIT_ALLOW_PROTOCOL=https`); the `file` protocol is no longer accepted.
- **Local registries and archives must be inside the project folder.** A registry or a `zip_url` given as a file URL or a path is read only when it is inside the project, links resolved. This also holds for user-scope registries. A registry outside the project stays listed; `addon_catalog` reports an error for it and takes no entries from it. **If you use a local registry outside your project, copy it into the project.**

Documentation: [`doc/agentic/README.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.2/doc/agentic/README.md), client setup in [`client-setup.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.2/doc/agentic/client-setup.md) and the tool reference in [`tools.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.2/doc/agentic/tools.md).

## Files

| File | What it is |
|---|---|
| `agentic-freecad-2026.12.2-x86_64.AppImage` | Linux x86_64, the GUI (with the viewer) and the console binary in one file (about 770 MB) |
| `agentic-freecad-2026.12.2-src.tar.gz` | The complete source, including the submodules that GitHub's "Source code" archives leave out |
| `SHA256SUMS` | SHA-256 checksums of both files |

The files are not signed. Check them against `SHA256SUMS`:

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

There are no Windows or macOS builds; build those from the source tarball.

## Running the AppImage

```bash
chmod +x agentic-freecad-2026.12.2-x86_64.AppImage

# Headless, for Claude Code: the console binary, which needs no display (no view tools)
claude mcp add freecad -- /path/to/agentic-freecad-2026.12.2-x86_64.AppImage freecadcmd --agent-stdio --project /path/to/project

# Every tool, captures included, on a server without a display
claude mcp add freecad -- xvfb-run -a /path/to/agentic-freecad-2026.12.2-x86_64.AppImage --agent-stdio --project /path/to/project

# The viewer (MCP over HTTP; prints the URL and the token)
./agentic-freecad-2026.12.2-x86_64.AppImage --agent --project /path/to/project
```

The AppImage is FreeCAD's own conda-based bundle, Python included, built with upstream's recipe. It needs an x86-64-v2 processor and uses the system's OpenGL and fontconfig, like every AppImage. It mounts itself with FUSE; where FUSE is not available, such as in a container, set `APPIMAGE_EXTRACT_AND_RUN=1`. The GUI binary starts on X11 (`FREECAD_QT_QPA_PLATFORM` overrides it), so views and captures need a display, or Xvfb on a server. Tested on Ubuntu 24.04 and Fedora 45. `freecadcmd --version` reports `FreeCAD 27.1.0 Revision: agentic-2026.12.2 (<commit>)`.

## Building from source

```bash
tar -xzf agentic-freecad-2026.12.2-src.tar.gz
cd agentic-freecad-2026.12.2
pixi install --locked
pixi run bash package/bundle/build.sh     # FreeCAD's release build, installed into .pixi/envs/default
.pixi/envs/default/bin/freecadcmd --version
```

No `git submodule update` is needed, and the version comes from the tarball's `src/Build/Version.h`, not from git.

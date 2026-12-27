Agentic-FreeCAD is a fork of [FreeCAD](https://www.freecad.org) built for AI agents: a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server inside FreeCAD offers it to an agent as structured tools, and a person can watch the agent work in the viewer or run everything headless. This release fixes a crash in `geometry_check` and blank images from `view_capture`, both with PartDesign Bodies. The set of tools and their arguments are the same as in [agentic-2026.12.2](https://github.com/djandrei/agentic-freecad/releases/tag/agentic-2026.12.2), and so is the FreeCAD base (upstream `main` at `487bcfa1e0`, version 27.1.0 development).

## Changes since agentic-2026.12.2

- **`geometry_check` no longer ends the process.** Called without `objects` on a document with a PartDesign Body, it also checked the axes of the Body's origin. They are infinite lines, and OpenCASCADE's boolean check crashes on those.
- **Origins and datums are no longer default shapes.** Without `objects`, `geometry_check`, `geometry_info` and `export` leave out origin axes, planes and points, datum geometry and coordinate systems. Before, `geometry_info` could report a total bounding box of 2e+100, and an export contained the origin geometry. **If you want datum geometry in an export, name it in `objects`.**
- **The boolean check is skipped for infinite geometry**, such as an axis named in `objects`. The object's entry then has `booleanCheckSkipped`; the other checks still run. `shape.check(True)` in `python_run` calls OpenCASCADE directly and is not protected.
- **`view_capture` draws the Body, Part or feature named in `objects`.** Before, naming a Body, a Part that contains one, or a feature inside a Body returned a blank image. What is inside a named object keeps its own visibility, so a Body is drawn with its visible sketches, as in the viewer.
- **A blank picture of named objects is an error.** If `objects` is given and every pixel has the same colour, `view_capture` reports an error and keeps no file. A capture without `objects` can still be blank, for example of an empty document.
- **An unknown name in `view_capture`'s `objects` changes nothing.** Before, the call failed but left the other objects hidden.

Documentation: [`doc/agentic/README.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.3/doc/agentic/README.md), client setup in [`client-setup.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.3/doc/agentic/client-setup.md) and the tool reference in [`tools.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.3/doc/agentic/tools.md).

## Files

| File | What it is |
|---|---|
| `agentic-freecad-2026.12.3-x86_64.AppImage` | Linux x86_64, the GUI (with the viewer) and the console binary in one file (about 770 MB) |
| `agentic-freecad-2026.12.3-src.tar.gz` | The complete source, including the submodules that GitHub's "Source code" archives leave out |
| `SHA256SUMS` | SHA-256 checksums of both files |

The files are not signed. Check them against `SHA256SUMS`:

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

There are no Windows or macOS builds; build those from the source tarball.

## Running the AppImage

```bash
chmod +x agentic-freecad-2026.12.3-x86_64.AppImage

# Headless, for Claude Code: the console binary, which needs no display (no view tools)
claude mcp add freecad -- /path/to/agentic-freecad-2026.12.3-x86_64.AppImage freecadcmd --agent-stdio --project /path/to/project

# Every tool, captures included, on a server without a display
claude mcp add freecad -- xvfb-run -a /path/to/agentic-freecad-2026.12.3-x86_64.AppImage --agent-stdio --project /path/to/project

# The viewer (MCP over HTTP; prints the URL and the token)
./agentic-freecad-2026.12.3-x86_64.AppImage --agent --project /path/to/project
```

The AppImage is FreeCAD's own conda-based bundle, Python included, built with upstream's recipe. It needs an x86-64-v2 processor and uses the system's OpenGL and fontconfig, like every AppImage. It mounts itself with FUSE; where FUSE is not available, such as in a container, set `APPIMAGE_EXTRACT_AND_RUN=1`. The GUI binary starts on X11 (`FREECAD_QT_QPA_PLATFORM` overrides it), so views and captures need a display, or Xvfb on a server. The AppImages of the earlier releases were tested on Ubuntu 24.04 and Fedora 45. `freecadcmd --version` reports `FreeCAD 27.1.0 Revision: agentic-2026.12.3 (<commit>)`.

## Building from source

```bash
tar -xzf agentic-freecad-2026.12.3-src.tar.gz
cd agentic-freecad-2026.12.3
pixi install --locked
pixi run bash package/bundle/build.sh     # FreeCAD's release build, installed into .pixi/envs/default
.pixi/envs/default/bin/freecadcmd --version
```

No `git submodule update` is needed, and the version comes from the tarball's `src/Build/Version.h`, not from git.

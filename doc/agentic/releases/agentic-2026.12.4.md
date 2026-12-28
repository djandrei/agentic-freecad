Agentic-FreeCAD is a fork of [FreeCAD](https://www.freecad.org) built for AI agents: a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server inside FreeCAD offers it to an agent as structured tools, and a person can watch the agent work in the viewer or run everything headless. This release lets a client stop a running tool call, adds a tool that checks whether parts fit together, and tells clients which tools are read-only. It also fixes requests running inside one another. There is one new tool, `clearance_check`; the FreeCAD base is the same as in [agentic-2026.12.3](https://github.com/djandrei/agentic-freecad/releases/tag/agentic-2026.12.3) (upstream `main` at `487bcfa1e0`, version 27.1.0 development).

## What you may have to change

- **`python_run`: the time limit now also ends a recompute.** `timeoutSeconds` (default 60) used to stop Python code only. A script whose recompute takes longer than the limit is now stopped and rolled back; give it a higher `timeoutSeconds`, or 0 for no limit.
- **`import`: `created` lists at most 200 names.** The full number is in `createdCount`, and `topLevel` names the objects that hold the rest.
- **Clients may ask before more calls.** Every tool now carries hints, and those that can replace a file, `view_capture` and `export` included, are marked destructive.

## Changes since agentic-2026.12.3

- **Requests run one after the other.** FreeCAD handles events during a recompute, so a second request could run in the middle of the first: an `object_create` sent during a `document_recompute` ran inside it. It now waits until the first is answered, over HTTP and stdio.
- **Hints on every tool.** `tools/list` has `readOnlyHint`, `destructiveHint`, `idempotentHint` and `openWorldHint` for each tool. A tool that can replace something counts as destructive even when `document_undo` can reverse it. The server does not enforce the hints.
- **New tool `clearance_check`.** It compares two lists of objects and reports the volume they share, the smallest distance with its points, and every pair closer than `minClearance`. An App::Part stands for everything in it, so an enclosure can be checked against a circuit board imported from KiCad in one call. A board with 2,689 solids took 7 s on a desktop computer.
- **A call can be cancelled.** `notifications/cancelled` was ignored; it now stops the running call, or drops one that still waits. Over HTTP, send it on a second connection with the same token as the call. The cancelled call is answered with an error whose `structuredContent` has `cancelled` and `reason`; over stdio it gets no response, as MCP asks.
- **`timeoutSeconds` on more tools:** `document_recompute`, `import`, `geometry_check` and `clearance_check`. They have no limit by default.
- **What stopping leaves behind.** A stopped recompute keeps what was recomputed and leaves the rest touched, so a later one continues. A stopped `python_run` or `import` is rolled back.
- **`import` is one undo step.** `document_undo` reverses it, and an import that fails leaves nothing in the document.
- **`geometry_check` suits assemblies.** In an App::Part the boolean check looks at each solid by itself, so parts that touch are no longer reported as defects. Each different problem is listed once with its count, at most 50 per object.
- **Part booleans can be interrupted in the GUI too.** The Cut, Fuse, Common and MultiFuse features show progress, and cancelling during a recompute is no longer forgotten when one operation ends.

## Known limits

- One fillet, one distance or one check of a shape, reading a STEP file, exports and view captures cannot be interrupted. The call ends after that operation.
- The server sends no progress notifications, and tools have no `outputSchema`.
- The boolean check of `geometry_check` is slow on a large board (an estimated 45 s for 2,689 solids); `booleanCheck: false` leaves it out.

Documentation: [`doc/agentic/README.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.4/doc/agentic/README.md), client setup in [`client-setup.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.4/doc/agentic/client-setup.md) and the tool reference in [`tools.md`](https://github.com/djandrei/agentic-freecad/blob/agentic-2026.12.4/doc/agentic/tools.md).

## Files

| File | What it is |
|---|---|
| `agentic-freecad-2026.12.4-x86_64.AppImage` | Linux x86_64, the GUI (with the viewer) and the console binary in one file (about 770 MB) |
| `agentic-freecad-2026.12.4-src.tar.gz` | The complete source, including the submodules that GitHub's "Source code" archives leave out |
| `SHA256SUMS` | SHA-256 checksums of both files |

The files are not signed. Check them against `SHA256SUMS`:

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

There are no Windows or macOS builds; build those from the source tarball.

## Running the AppImage

```bash
chmod +x agentic-freecad-2026.12.4-x86_64.AppImage

# Headless, for Claude Code: the console binary, which needs no display (no view tools)
claude mcp add freecad -- /path/to/agentic-freecad-2026.12.4-x86_64.AppImage freecadcmd --agent-stdio --project /path/to/project

# Every tool, captures included, on a server without a display
claude mcp add freecad -- xvfb-run -a /path/to/agentic-freecad-2026.12.4-x86_64.AppImage --agent-stdio --project /path/to/project

# The viewer (MCP over HTTP; prints the URL and the token)
./agentic-freecad-2026.12.4-x86_64.AppImage --agent --project /path/to/project
```

The AppImage is FreeCAD's own conda-based bundle, Python included, built with upstream's recipe. It needs an x86-64-v2 processor and uses the system's OpenGL and fontconfig, like every AppImage. It mounts itself with FUSE; where FUSE is not available, such as in a container, set `APPIMAGE_EXTRACT_AND_RUN=1`. The GUI binary starts on X11 (`FREECAD_QT_QPA_PLATFORM` overrides it), so views and captures need a display, or Xvfb on a server. The AppImages of the earlier releases were tested on Ubuntu 24.04 and Fedora 45. `freecadcmd --version` reports `FreeCAD 27.1.0 Revision: agentic-2026.12.4 (<commit>)`.

## Building from source

```bash
tar -xzf agentic-freecad-2026.12.4-src.tar.gz
cd agentic-freecad-2026.12.4
pixi install --locked
pixi run bash package/bundle/build.sh     # FreeCAD's release build, installed into .pixi/envs/default
.pixi/envs/default/bin/freecadcmd --version
```

No `git submodule update` is needed, and the version comes from the tarball's `src/Build/Version.h`, not from git.

# Tracking upstream FreeCAD

The fork stays mergeable by keeping its code in its own module and touching
upstream files in as few places as possible. This page lists every upstream
edit and the procedure for merging upstream `main`.

## Branches

| Branch | Content |
|---|---|
| `main` | an exact mirror of upstream FreeCAD `main`: no fork commits, ever; only fast-forwarded to an upstream commit |
| `agentic` | all fork work, branched from `main`; upstream is merged into it, never rebased |

`git diff main...agentic` (with `--stat` or `-- <path>`) shows everything the
fork changes, and stays correct after each upstream merge because the merge
base moves with `main`. A general fix meant for upstream (rule 3) can be
cherry-picked onto a branch made from `main`, without fork code.

## Baseline

Forked from FreeCAD `main` at commit `487bcfa1e0` (2026-11-07, version 27.1.0).

## Where the fork lives

| Path | Content |
|---|---|
| `src/Mod/Agentic/` | the module: `App/` (protocol, transports, runtime, core tools), `Gui/` (viewer shell), `Init.py`, `InitGui.py`, Python test suites |
| `tests/src/Mod/Agentic/` | GoogleTest sources (`Agentic_tests_run`) |
| `tests/agentic/` | end-to-end clients run against a built binary |
| `doc/agentic/` | this documentation |
| `.github/workflows/agentic-ci.yml` | the fork's own CI |
| `.github/workflows/agentic-release.yml` | the fork's releases: a pushed `agentic-YYYY.MM.N` tag publishes the source tarball and the AppImage |
| `package/agentic/` | the release scripts `agentic-release.yml` runs (they also run locally); the AppImage follows upstream's `package/bundle/linux/create_bundle.sh`, which they do not change |

## Upstream files edited

Every hook is wrapped in `if(BUILD_AGENTIC)` or `#ifdef BUILD_AGENTIC`. The rows
described as general fixes are not hooks: they are unguarded, each in its own
commit, so they can be offered upstream (rule 3 below).

| File | Hook |
|---|---|
| `cMake/FreeCAD_Helpers/InitializeFreeCADBuildOptions.cmake` | the `BUILD_AGENTIC` option (default ON) |
| `src/App/CMakeLists.txt` | `BUILD_AGENTIC` compile definition for `FreeCADApp` only, so toggling the option does not rebuild the tree |
| `src/Mod/CMakeLists.txt` | `add_subdirectory(Agentic)` |
| `tests/CMakeLists.txt` | `Agentic_tests_run` in `TestExecutables` |
| `tests/src/Mod/CMakeLists.txt` | `add_subdirectory(Agentic)` |
| `src/App/Application.cpp` | the `--agent`, `--agent-stdio`, `--agent-port`, `--agent-headless`, `--agent-token-file` and `--project` options, stored as the `AgentMode`, `AgentStdio`, `AgentHeadless`, `AgentPort`, `AgentTokenFile` and `AgentProject` configuration keys; stdio mode also silences `LoggingConsole` because stdout is the transport; when the run mode is not `Gui` (FreeCADCmd, `-c`) the run mode becomes `Internal` with an `AgenticServe` script that calls `Agentic.serve()` |
| `.pre-commit-config.yaml` | `src/Mod/Agentic` added to the formatting allowlist |
| `README.md` | the fork's section at the top, above a `---` line; FreeCAD's own README below it is left unchanged, so an upstream change to it merges below the line |
| `.gitignore` | `/doc/` narrowed to `/doc/*` with `!/doc/agentic/`, so this documentation is tracked while the Doxygen output folder stays ignored |
| `.github/workflows/sub_buildPixi.yml` | the problem-matcher paths use `github.workspace` instead of `runner.workspace` plus `/FreeCAD`, which only exists when the repository is named FreeCAD; a general fix that can be offered upstream as is |
| `src/Main/MainCmd.cpp` | not a hook: the startup error handler checks `Py_IsInitialized()` before asking the interpreter for Python's path, which crashed `FreeCADCmd` when `Application::init()` failed early (a read-only `HOME`); a general fix in its own commit (`b0cd1599d3`), unguarded, that can be offered upstream as is |
| `src/Main/MainGui.cpp` | not a hook: `displayInfo()` and `displayCritical()` print to the terminal instead of opening a message box on the `offscreen` Qt platform, where nobody can answer it and startup hung; a general fix in its own commit (`de131a2e0d`), unguarded, that can be offered upstream as is. In another commit, also general: on Linux and macOS, `--help`, `--version` (also with `--verbose`) and an unknown option always answer on the terminal, on every Qt platform |
| `src/Base/CancelRequest.h`, `src/Base/CancelRequest.cpp` (new), `src/Base/CMakeLists.txt`, `src/Base/Sequencer.cpp`, `src/Gui/ProgressBar.cpp`, `src/App/Document.cpp`, `tests/src/Base/Sequencer.cpp` (new), `tests/src/Base/CMakeLists.txt` | not hooks: a program can cancel running work (`Base::CancelRequest`). The sequencer reports it as cancelled, the progress bar does not ask for a confirmation, and a recompute ends before the next feature. The end of a nested operation no longer ends the outer one or clears its cancel state. A general change in its own commit, unguarded |
| `src/Mod/Part/App/FCBRepAlgoAPI_BooleanOperation.cpp`, `src/Mod/Import/App/ImportOCAF2.cpp`, `src/Mod/Import/App/ReaderStep.cpp` | not hooks: the Part Cut, Fuse, Common and MultiFuse features report progress and can be cancelled, and so can a STEP import; in the same commit |

No hook is needed in `src/Main/MainGui.cpp` or `src/Gui/Application.cpp`
(the `src/Main` rows above are general fixes, not hooks):
the module's `Init.py` runs inside `App::Application::init()`, early enough
to select the `offscreen` Qt platform for a headless launch, and its
`InitGui.py` runs during GUI startup, early enough to queue a
zero-timer that starts the shell and the server when the event loop begins. The viewer
shell reshapes the main window through public Qt API only.

## Rules

1. Add a file rather than edit an upstream one.
2. When an edit is unavoidable, keep it to a few lines that call into the
   module, guarded by `BUILD_AGENTIC`, and list it in the table above.
3. A change that is useful to upstream on its own (a new seam, a bug fix)
   goes in its own commit without fork-specific code, so it can be offered
   upstream.
4. Upstream workflows under `.github/workflows/` are left untouched and
   disabled in the fork's Actions settings; `agentic-ci.yml` is the fork's CI.

## Merging upstream main

Merge at the end of a piece of work, not in the middle of one:

```bash
git remote add upstream https://github.com/FreeCAD/FreeCAD.git   # once
git fetch upstream
git switch agentic
git merge upstream/main
git fetch . upstream/main:main     # fast-forward the mirror to the same commit; refuses anything else
# resolve conflicts, which can only be in the files of the table above
pixi run configure && pixi run build
build/relWithDebInfo/tests/Agentic_tests_run
build/relWithDebInfo/bin/FreeCADCmd -t TestAgenticApp
QT_QPA_PLATFORM=xcb xvfb-run build/relWithDebInfo/bin/FreeCAD -t TestAgenticGui
python3 tests/agentic/stdio_smoke.py build/relWithDebInfo/bin/FreeCAD
```

Update the baseline line above after each merge. Push both branches.

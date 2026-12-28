#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""Checks that FreeCAD reports startup failures and exits when nobody can see a dialog.

An agent launch runs FreeCAD on the offscreen Qt platform (or as FreeCADCmd),
often under a supervisor. A startup message there must reach the terminal and
the process must exit, instead of waiting on a message box nobody can see:

1. FreeCADCmd with a read-only HOME (and no XDG folders) cannot create its
   data folder: it exits with 100 and prints the error, without crashing.
2. FreeCAD on the offscreen platform, same HOME: exits with 100 and prints the
   error on stderr, instead of waiting on a message box.
3. FreeCAD --version on the offscreen platform prints the version and exits 0.
4. An agent launch whose HTTP server cannot start (a port outside 0 to 65535,
   or a port in use) exits with 1 and says why, with FreeCAD and FreeCADCmd,
   instead of running on without listening.
5. An agent viewer that exits normally (a startup script calling sys.exit(0))
   exits with 0, without crashing while its main window is destroyed.
6. FreeCAD --help, --version, --version --verbose and an unknown option answer
   on the terminal on a platform that can show windows too, instead of opening
   one. All but --verbose, which reports the screen and the style, need no
   display.

    python3 tests/agentic/startup_failure_check.py build/relWithDebInfo/bin/FreeCAD
"""

import os
import socket
import subprocess
import sys
import tempfile

TIMEOUT = 60


def run(command, home, platform):
    env = {"PATH": os.environ["PATH"], "HOME": home, "QT_QPA_PLATFORM": platform}
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                                env=env, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise SystemExit(f"FAIL: {' '.join(command)} did not exit within {TIMEOUT} s")
    return result


def main(binary):
    cmd = os.path.join(os.path.dirname(binary), "FreeCADCmd")
    failures = 0
    with tempfile.TemporaryDirectory() as folder:
        writable_home = os.path.join(folder, "home")
        readonly_home = os.path.join(folder, "readonly")
        os.makedirs(writable_home)
        os.makedirs(readonly_home)
        os.chmod(readonly_home, 0o555)
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        busy_port = str(busy.getsockname()[1])
        exit_script = os.path.join(folder, "exit0.py")
        with open(exit_script, "w") as handle:
            handle.write("import sys\nsys.exit(0)\n")
        try:
            checks = [
                ("FreeCADCmd, read-only HOME", [cmd, "-c", "pass"], readonly_home, 100,
                 "stdout", "Could not create directories"),
                ("FreeCAD offscreen, read-only HOME", [binary], readonly_home, 100,
                 "stderr", "Could not create directories"),
                ("FreeCAD offscreen --version", [binary, "--version"], writable_home, 0,
                 "stdout", "FreeCAD"),
            ]
            for name, exe in (("FreeCAD", binary), ("FreeCADCmd", cmd)):
                agent = [exe, "--agent", "--agent-headless", "--agent-port"]
                for port in ("-1", "70000"):
                    checks.append((f"{name} --agent-port {port}", agent + [port], writable_home,
                                   1, "stderr", "--agent-port must be between 0 and 65535"))
                checks.append((f"{name} with its port in use", agent + [busy_port],
                               writable_home, 1, "stderr", "cannot listen on 127.0.0.1"))
            checks.append(("FreeCAD agent viewer, sys.exit(0)",
                           [binary, "--agent", "--agent-headless", "--agent-port", "0", exit_script],
                           writable_home, 0, "stderr", "Agentic: MCP server at"))
            checks = [check + ("offscreen",) for check in checks]
            # No DISPLAY is set, so starting Qt on xcb would abort. The minimal
            # platform needs no display, but a message box waits on it forever.
            for options, code, stream, text, platform in (
                ("--help", 0, "stdout", "Allowed options:", "xcb"),
                ("--version", 0, "stdout", "Revision:", "xcb"),
                ("--no-such-option", 1, "stderr", "unrecognised option", "xcb"),
                ("--version --verbose", 0, "stdout", "Stylesheet/Theme/QtStyle:", "minimal"),
            ):
                checks.append((f"FreeCAD {options} on {platform}", [binary, *options.split()],
                               writable_home, code, stream, text, platform))
            for label, command, home, code, stream, text, platform in checks:
                try:
                    result = run(command, home, platform)
                except SystemExit as err:
                    print(err)
                    failures += 1
                    continue
                output = getattr(result, stream)
                if result.returncode == code and text in output:
                    print(f"ok: {label}: exit {code}, {stream} has {text!r}")
                else:
                    print(f"FAIL: {label}: exit {result.returncode} (want {code}), "
                          f"{stream} {'has' if text in output else 'lacks'} {text!r}\n"
                          f"  stdout: {result.stdout[-300:]!r}\n  stderr: {result.stderr[-300:]!r}")
                    failures += 1
        finally:
            busy.close()
            os.chmod(readonly_home, 0o755)
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))

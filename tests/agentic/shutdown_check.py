#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""End-to-end check of the shutdown on SIGTERM (hosting contract H-4, H-2).

1. `FreeCAD --agent --agent-headless --agent-port P --project DIR
   --agent-token-file F`, idle: SIGTERM makes it exit with 0 within the grace
   period and remove F.
2. The same with a tool call running (python_run that changes a document and
   then runs the event loop for a while): the call still gets its answer, the
   document it changed is on disk, the exit code is 0 and F is removed.
3. `FreeCADCmd --agent-stdio` with stdin held open: SIGTERM makes it exit
   with 0.

    python3 tests/agentic/shutdown_check.py build/relWithDebInfo/bin/FreeCAD
"""

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

# The platform sends SIGKILL this long after SIGTERM.
GRACE_SECONDS = 10

# The call runs the event loop while it waits, as GUI tools do, so SIGTERM is
# seen while the call is still running and must not cut it short.
SLOW_CALL = """
import time
from PySide import QtCore
document = App.newDocument("Shutdown")
document.addObject("Part::Box", "Box")
document.recompute()
end = time.monotonic() + 3
while time.monotonic() < end:
    QtCore.QCoreApplication.processEvents()
    time.sleep(0.05)
6 * 7
"""


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def post(url, body, token):
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST")
    request.add_header("Content-Type", "application/json")
    request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def start_http(binary, folder, env):
    project = os.path.join(folder, "project")
    os.makedirs(project, exist_ok=True)
    token_file = os.path.join(folder, "token")
    port = free_port()
    proc = subprocess.Popen(
        [binary, "--agent", "--agent-headless", "--agent-port", str(port),
         "--project", project, "--agent-token-file", token_file],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
    )
    deadline = time.monotonic() + 120.0
    while not os.path.exists(token_file):
        if proc.poll() is not None:
            raise SystemExit(f"server exited before writing the token file:\n{proc.stderr.read()}")
        if time.monotonic() > deadline:
            proc.kill()
            raise SystemExit("no token file within the timeout")
        time.sleep(0.1)
    with open(token_file) as f:
        token = f.read().strip()
    return proc, f"http://127.0.0.1:{port}/mcp", token, token_file, project


def terminate(proc, what):
    """Sends SIGTERM and returns the seconds the process took to exit with 0."""
    started = time.monotonic()
    proc.send_signal(signal.SIGTERM)
    try:
        _, stderr = proc.communicate(timeout=GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise SystemExit(f"FAIL: {what} did not exit within {GRACE_SECONDS} s of SIGTERM")
    assert proc.returncode == 0, f"{what} should exit with 0, got {proc.returncode}:\n{stderr}"
    return time.monotonic() - started


def check_idle(binary, folder, env):
    proc, _, _, token_file, _ = start_http(binary, folder, env)
    seconds = terminate(proc, "the idle HTTP server")
    assert not os.path.exists(token_file), "the token file was left behind"
    print(f"ok: idle HTTP server exits with 0 after SIGTERM ({seconds:.1f} s), token file removed")


def check_during_call(binary, folder, env):
    proc, url, token, token_file, project = start_http(binary, folder, env)
    answer = {}

    def call():
        try:
            answer["body"] = post(url, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": "python_run",
                                                   "arguments": {"code": SLOW_CALL}}}, token)
        except Exception as err:  # reported by the assertion below
            answer["error"] = err

    thread = threading.Thread(target=call)
    thread.start()
    time.sleep(1.5)  # the call is in its loop now
    seconds = terminate(proc, "the HTTP server with a call running")
    thread.join(timeout=30)
    assert "body" in answer, f"the call in progress got no answer: {answer.get('error')}"
    result = answer["body"]["result"]
    assert not result.get("isError"), result
    assert result["structuredContent"]["value"] == 42, result
    assert seconds >= 1.0, f"the server exited after {seconds:.1f} s, before the call finished"
    saved = [name for name in os.listdir(project) if name.endswith(".FCStd")]
    assert saved, f"the document changed by the call is not on disk: {os.listdir(project)}"
    assert not os.path.exists(token_file), "the token file was left behind"
    print(f"ok: SIGTERM during a call: the call is answered, {saved[0]} is on disk, "
          f"exit 0 ({seconds:.1f} s), token file removed")


def check_stdio(binary, env):
    cmd = os.path.join(os.path.dirname(binary), "FreeCADCmd")
    proc = subprocess.Popen([cmd, "--agent-stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env, text=True, bufsize=1)
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}) + "\n")
    proc.stdin.flush()
    assert json.loads(proc.stdout.readline())["id"] == 1  # the server is up
    seconds = terminate(proc, "the stdio server")
    print(f"ok: stdio server exits with 0 after SIGTERM ({seconds:.1f} s)")


def main(binary):
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    with tempfile.TemporaryDirectory() as folder:
        check_idle(binary, folder, env)
    with tempfile.TemporaryDirectory() as folder:
        check_during_call(binary, folder, env)
    check_stdio(binary, env)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))

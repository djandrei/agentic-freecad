#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""End-to-end check of --agent-token-file.

1. Spawns `FreeCAD --agent --agent-headless --agent-port P --agent-token-file F`,
   waits for F to appear, checks it is owner read/write only and holds one
   token line, that no temporary file is left, that stderr announces the file
   but never prints the token, and that the token from F is accepted. A
   symbolic link planted at F is replaced, not followed, and a file planted at
   the old fixed temporary name F.tmp is left alone.
2. Spawns `FreeCADCmd --agent-stdio --agent-token-file F` and checks that it
   exits with an error and writes no file.

    python3 tests/agentic/token_file_check.py build/relWithDebInfo/bin/FreeCAD
"""

import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def post(url, body, headers):
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST")
    request.add_header("Content-Type", "application/json")
    for key, value in headers.items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = response.read()
            return response.status, (json.loads(payload) if payload else None)
    except urllib.error.HTTPError as err:
        return err.code, None


def check_http(binary, folder, env):
    token_file = os.path.join(folder, "token")
    victim = os.path.join(folder, "victim")
    planted = token_file + ".tmp"
    with open(victim, "w") as f:
        f.write("victim\n")
    os.symlink(victim, token_file)
    with open(planted, "w") as f:
        f.write("planted\n")
    port = free_port()
    url = f"http://127.0.0.1:{port}/mcp"
    proc = subprocess.Popen(
        [binary, "--agent", "--agent-headless", "--agent-port", str(port),
         "--agent-token-file", token_file],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
        bufsize=1,
    )
    stderr_lines = []
    reader = threading.Thread(target=lambda: stderr_lines.extend(proc.stderr), daemon=True)
    reader.start()
    try:
        deadline = time.monotonic() + 120.0
        while os.path.islink(token_file):
            if proc.poll() is not None:
                raise SystemExit(f"server exited before writing the token file:\n"
                                 f"{''.join(stderr_lines)}")
            if time.monotonic() > deadline:
                raise SystemExit("no token file within the timeout")
            time.sleep(0.1)

        mode = stat.S_IMODE(os.stat(token_file).st_mode)
        assert mode == 0o600, f"token file mode should be 0600, got {oct(mode)}"
        with open(victim) as f:
            assert f.read() == "victim\n", "the token was written through a symbolic link"
        with open(planted) as f:
            assert f.read() == "planted\n", "the fixed temporary name was used"
        assert sorted(os.listdir(folder)) == ["token", "token.tmp", "victim"], os.listdir(folder)
        with open(token_file) as f:
            content = f.read()
        assert content.endswith("\n") and content.count("\n") == 1, repr(content)
        token = content.strip()
        assert token and " " not in token, repr(content)

        # The file appears only once the server listens: no retry needed here.
        status, _ = post(url, {"jsonrpc": "2.0", "id": 0, "method": "ping"}, {})
        assert status == 401, f"missing token should be 401, got {status}"
        auth = {"Authorization": f"Bearer {token}"}
        status, init = post(url, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                             "clientInfo": {"name": "token_file_check",
                                                            "version": "0"}}}, auth)
        assert status == 200 and init["result"]["serverInfo"]["name"] == "agentic-freecad", init
        status, st = post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                "params": {"name": "status", "arguments": {}}}, auth)
        state = st["result"]["structuredContent"]
        assert status == 200 and state["transport"] == "http" and state["url"] == url, state
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        reader.join(timeout=10)

    stderr = "".join(stderr_lines)
    assert f"Agentic: token written to {token_file}" in stderr, stderr
    assert token not in stderr, "the token was printed on stderr"
    assert "claude mcp add" not in stderr, stderr
    print(f"ok: token file {token_file} (0600) accepted at {url}; token not on stderr")


def check_stdio_refused(binary, folder, env):
    cmd = os.path.join(os.path.dirname(binary), "FreeCADCmd")
    token_file = os.path.join(folder, "stdio-token")
    result = subprocess.run(
        [cmd, "--agent-stdio", "--agent-token-file", token_file],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        env=env,
        text=True,
        timeout=120,
    )
    assert result.returncode != 0, f"stdio with a token file should fail:\n{result.stderr}"
    assert "--agent-token-file applies only to the HTTP transport" in result.stderr, result.stderr
    assert not os.path.exists(token_file), "stdio wrote a token file"
    print(f"ok: FreeCADCmd --agent-stdio --agent-token-file refused (exit {result.returncode})")


def main(binary):
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    with tempfile.TemporaryDirectory() as folder:
        check_http(binary, folder, env)
        check_stdio_refused(binary, folder, env)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))

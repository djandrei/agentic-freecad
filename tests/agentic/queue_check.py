#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""End-to-end check that requests never run inside one another.

A tool call that runs the event loop (as a long recompute does through the
progress bar) lets the transport receive the next request. That request must
wait until the call has returned: here it reads a variable the running call
sets at its end. Checked over HTTP, from a second connection, and over stdio.

    python3 tests/agentic/queue_check.py build/relWithDebInfo/bin/FreeCAD
"""

import json
import sys
import tempfile
import threading
import time

from mcp_client import HttpClient, StdioClient

SLOW_CALL = """
import time
from PySide import QtCore
state = "running"
end = time.monotonic() + 3
while time.monotonic() < end:
    QtCore.QCoreApplication.processEvents()
    time.sleep(0.02)
state = "finished"
"""


def check_http(binary, project):
    with HttpClient.launch([binary, "--agent", "--agent-headless", "--agent-port", "0",
                            "--project", project]) as fc:
        thread = threading.Thread(target=lambda: fc.call("python_run", code=SLOW_CALL))
        thread.start()
        time.sleep(1)
        seen = fc.call("python_run", code="state")["value"]
        thread.join()
    assert seen == "finished", f"HTTP: the second request ran inside the first (state: {seen})"
    print("ok: HTTP: a request sent during a call runs after it")


def check_stdio(binary, project):
    with StdioClient([binary, "--agent-stdio", "--project", project]) as fc:
        for number, code in ((901, SLOW_CALL), (902, "state")):
            fc._send({"jsonrpc": "2.0", "id": number, "method": "tools/call",
                      "params": {"name": "python_run", "arguments": {"code": code}}})
        answers = [json.loads(fc.process.stdout.readline()) for _ in range(2)]
    assert [a["id"] for a in answers] == [901, 902], answers
    seen = answers[1]["result"]["structuredContent"]["value"]
    assert seen == "finished", f"stdio: the second request ran inside the first (state: {seen})"
    print("ok: stdio: a request sent during a call runs after it")


def main(binary):
    with tempfile.TemporaryDirectory() as project:
        check_http(binary, project)
    with tempfile.TemporaryDirectory() as project:
        check_stdio(binary, project)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))

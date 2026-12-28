#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""End-to-end check of stopping tool calls: notifications/cancelled and timeoutSeconds.

Each case starts work that takes several seconds and asserts that it ends soon
after it was told to, that the document is left as promised, and that the
server then does the same work to its end.

    python3 tests/agentic/cancel_check.py build/relWithDebInfo/bin/FreeCAD

AGENTIC_CANCEL_SECONDS sets how soon that is (default 2.5).
"""

import json
import os
import sys
import tempfile
import threading
import time

from mcp_client import HttpClient, StdioClient, ToolError

# Seconds a stopped call may still take; the work itself takes longer. A slow
# computer needs more.
SOON = float(os.environ.get("AGENTIC_CANCEL_SECONDS", "2.5"))

# A cut with many overlapping spheres: one long OpenCASCADE operation, and a
# second object that depends on it.
LONG_CUT = """
import random
random.seed(1)
spheres = []
for _ in range(80):
    s = doc.addObject('Part::Sphere', 'S')
    s.Radius = 6
    s.Placement.Base = App.Vector(*[random.uniform(0, 30) for _ in range(3)])
    spheres.append(s)
tools = doc.addObject('Part::Compound', 'Tools')
tools.Links = spheres
block = doc.addObject('Part::Box', 'Block')
block.Length = block.Width = block.Height = 30
doc.recompute()
cut = doc.addObject('Part::Cut', 'LongCut')
cut.Base, cut.Tool = block, tools
after = doc.addObject('Part::Cut', 'After')
after.Base, after.Tool = cut, doc.addObject('Part::Box', 'Small')
"""


def message(number, tool, **arguments):
    return {"jsonrpc": "2.0", "id": number, "method": "tools/call",
            "params": {"name": tool, "arguments": arguments}}


def cancellation(number):
    return {"jsonrpc": "2.0", "method": "notifications/cancelled",
            "params": {"requestId": number, "reason": "test"}}


def cancelled_call(fc, number, tool, delay=1.0, **arguments):
    """Start a call, cancel it after a while; return its result and the seconds it went on."""
    answer = {}

    def call():
        answer["body"] = fc._post(message(number, tool, **arguments))
        answer["at"] = time.monotonic()

    thread = threading.Thread(target=call)
    thread.start()
    time.sleep(delay)
    cancelled_at = time.monotonic()
    fc._post(cancellation(number))
    accepted = time.monotonic() - cancelled_at
    assert accepted < SOON, f"{tool}: the cancellation was accepted only after {accepted:.1f} s"
    thread.join(timeout=60)
    result = answer["body"]["result"]
    seconds = answer["at"] - cancelled_at
    assert result["isError"] and result["structuredContent"]["reason"] == "client", result
    assert seconds < SOON, f"{tool} went on for {seconds:.1f} s after the cancellation"
    return result["structuredContent"], seconds


def states(fc):
    return fc.call("python_run", code="{o.Name: o.State for o in (doc.LongCut, doc.After)}")["value"]


def check_recompute(fc):
    fc.call("document_new", name="Recompute")
    fc.call("python_run", code=LONG_CUT)
    _, seconds = cancelled_call(fc, 1001, "document_recompute")
    left = states(fc)
    assert "Touched" in left["LongCut"] and "Touched" in left["After"], left
    print(f"ok: a recompute stops {seconds:.1f} s after the cancellation; the rest stays touched")

    try:
        fc.call("document_recompute", timeoutSeconds=1)
        raise SystemExit("FAIL: document_recompute ignored timeoutSeconds")
    except ToolError as err:
        assert "timeoutSeconds" in str(err), err
    run = fc.call("python_run", code="doc.recompute()", timeoutSeconds=1)
    assert run["timedOut"] and not run["ok"] and run["duration"] < 1 + SOON, run
    print("ok: timeoutSeconds stops a recompute, called directly and from python_run")

    started = time.monotonic()
    result = fc.call("document_recompute")
    full = time.monotonic() - started
    assert not result["hasError"] and result["stillTouched"] == [], result
    assert full > SOON, f"the recompute takes only {full:.1f} s; the check proves nothing"
    print(f"ok: the same recompute then runs to its end ({full:.1f} s)")
    fc.call("document_close", document="Recompute")


def check_python(fc):
    fc.call("document_new", name="Python")
    code = ("doc.addObject('Part::Box', 'Leftover')\n"
            "while True:\n    try:\n        n = sum(range(1000))\n    except Exception:\n        pass\n")
    stopped, seconds = cancelled_call(fc, 1002, "python_run", code=code)
    assert stopped["result"]["exception"]["type"] == "Cancelled", stopped
    assert fc.call("object_list")["objects"] == [], "the stopped script was not rolled back"
    assert fc.call("python_run", code="print('still here')")["stdout"] == "still here\n"
    print(f"ok: an endless script stops {seconds:.1f} s after the cancellation, rolled back")

    # Python inside a recompute: the feature swallows the exception.
    code = ("import time\nclass Slow:\n    def execute(self, obj):\n"
            "        end = time.monotonic() + 8\n        while time.monotonic() < end: pass\n"
            "for _ in range(3):\n    doc.addObject('App::FeaturePython', 'Slow').Proxy = Slow()\n"
            "doc.recompute()\nwhile True: pass\n")
    _, seconds = cancelled_call(fc, 1003, "python_run", code=code, timeoutSeconds=0)
    print(f"ok: a script stops although a feature swallowed the exception ({seconds:.1f} s)")
    fc.call("document_close", document="Python")


def check_waiting(fc):
    fc.call("document_new", name="Waiting")
    first = threading.Thread(target=lambda: fc._post(message(1004, "python_run", code=(
        "import time\nend = time.monotonic() + 2\nwhile time.monotonic() < end: pass"))))
    first.start()
    time.sleep(0.5)
    cancelled_call(fc, 1005, "object_create", delay=0.5, type="Part::Box", name="Never")
    first.join()
    assert fc.call("object_list")["objects"] == []
    print("ok: a request cancelled while it waits does not run")
    fc.call("document_close", document="Waiting")


def check_import(fc):
    fc.call("document_new", name="Source")
    fc.call("python_run", timeoutSeconds=0, code=(
        "import Part\npart = doc.addObject('App::Part', 'Assembly')\n"
        "for i in range(1200):\n"
        "    o = doc.addObject('Part::Feature', 'Pin')\n"
        "    o.Shape = Part.makeCylinder(1 + i / 1e4, 5, App.Vector(4 * (i % 40), 4 * (i // 40), 0))\n"
        "    part.addObject(o)\ndoc.recompute()\n"))
    fc.call("export", path="many.step", objects=["Assembly"])
    fc.call("document_close", document="Source")
    fc.call("document_new", name="Target")
    fc.call("object_create", type="Part::Box", name="Kept")
    started = time.monotonic()
    try:
        fc.call("import", path="many.step", timeoutSeconds=1)
        raise SystemExit("FAIL: import ignored timeoutSeconds")
    except ToolError as err:
        assert "timeoutSeconds" in str(err), err
    seconds = time.monotonic() - started
    left = [o["name"] for o in fc.call("object_list")["objects"]]
    assert left == ["Kept"], f"a stopped import left {len(left)} objects"
    imported = fc.call("import", path="many.step")
    assert imported["createdCount"] > 1200, imported["createdCount"]
    fc.call("document_undo")
    left = [o["name"] for o in fc.call("object_list")["objects"]]
    assert left == ["Kept"], f"undoing the import left {len(left)} objects"
    print(f"ok: an import with timeoutSeconds 1 ends after {seconds:.1f} s and leaves nothing; "
          "a complete one can be undone")
    fc.call("document_close", document="Target")


def check_stdio(binary, project):
    with StdioClient([binary, "--agent-stdio", "--project", project]) as fc:
        fc.call("document_new", name="Stdio")
        fc.call("python_run", code=LONG_CUT)
        fc._send(message(2001, "document_recompute"))
        time.sleep(1)
        started = time.monotonic()
        fc._send(cancellation(2001))
        fc._send({"jsonrpc": "2.0", "id": 2002, "method": "ping"})
        answer = json.loads(fc.process.stdout.readline())
        seconds = time.monotonic() - started
        assert answer["id"] == 2002, f"the cancelled request was answered: {answer}"
        assert seconds < SOON, f"the recompute went on for {seconds:.1f} s"
        assert "Touched" in states(fc)["LongCut"]
    print(f"ok: stdio: a recompute stops {seconds:.1f} s after the cancellation, without a response")


def main(binary):
    def http(*checks):
        with tempfile.TemporaryDirectory() as project:
            with HttpClient.launch([binary, "--agent", "--agent-headless", "--agent-port", "0",
                                    "--project", project]) as fc:
                for check in checks:
                    check(fc)

    def stdio():
        with tempfile.TemporaryDirectory() as project:
            check_stdio(binary, project)

    failed = []

    def guarded(run, *args):
        try:
            run(*args)
        except BaseException as err:
            failed.append(f"{type(err).__name__}: {err}")

    # Separate servers, side by side: most of the time is spent waiting.
    threads = [threading.Thread(target=guarded, args=args) for args in (
        (http, check_recompute), (http, check_python, check_waiting), (http, check_import), (stdio,))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for failure in failed:
        print("FAIL:", failure)
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))

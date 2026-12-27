# SPDX-License-Identifier: LGPL-2.1-or-later
"""Console tests of the Agentic module: the MCP protocol answered in-process."""

import json
import os
import pathlib
import shutil
import tempfile
import unittest

import FreeCAD
import Agentic


def rpc(method, params=None, request_id=1):
    request = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        request["params"] = params
    response = Agentic.handleRequest(json.dumps(request))
    return json.loads(response)


def call(tool, **arguments):
    """Call a tool; return structuredContent, or raise with the tool error text."""
    response = rpc("tools/call", {"name": tool, "arguments": arguments})
    if "error" in response:
        raise AssertionError(f"{tool}: protocol error {response['error']}")
    result = response["result"]
    if result["isError"]:
        raise RuntimeError(result["content"][0]["text"])
    return result["structuredContent"]


class AgenticModuleTest(unittest.TestCase):
    def test_version_matches_freecad(self):
        version = FreeCAD.Version()
        self.assertTrue(Agentic.version().startswith(f"{version[0]}.{version[1]}"))

    def test_test_run_is_not_agent_mode(self):
        self.assertFalse(Agentic.isAgentMode())
        cfg = Agentic.config()
        self.assertFalse(cfg["enabled"])
        self.assertEqual(cfg["project"], "")


class AgenticProtocolTest(unittest.TestCase):
    def test_initialize(self):
        response = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})
        self.assertEqual(response["result"]["serverInfo"]["name"], "agentic-freecad")
        self.assertIn("tools", response["result"]["capabilities"])

    def test_tools_list(self):
        response = rpc("tools/list")
        names = [tool["name"] for tool in response["result"]["tools"]]
        self.assertIn("version", names)
        self.assertIn("status", names)

    def test_version_tool(self):
        response = rpc("tools/call", {"name": "version", "arguments": {}})
        result = response["result"]
        self.assertFalse(result["isError"])
        structured = result["structuredContent"]
        self.assertEqual(structured["build"]["major"], FreeCAD.Version()[0])
        self.assertEqual(json.loads(result["content"][0]["text"]), structured)

    def test_status_tool(self):
        response = rpc("tools/call", {"name": "status"})
        status = response["result"]["structuredContent"]
        self.assertFalse(status["agentMode"])
        self.assertEqual(status["transport"], "none")

    def test_unknown_method(self):
        response = rpc("completion/complete")
        self.assertEqual(response["error"]["code"], -32601)

    def test_notification_has_no_response(self):
        line = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual(Agentic.handleRequest(line), "")

    def test_parse_error(self):
        response = json.loads(Agentic.handleRequest("{"))
        self.assertEqual(response["error"]["code"], -32700)
        self.assertIsNone(response["id"])

    def test_invalid_arguments_rejected(self):
        response = rpc("tools/call", {"name": "version", "arguments": {"extra": 1}})
        self.assertEqual(response["error"]["code"], -32602)
        self.assertIn("unknown property 'extra'", response["error"]["message"])

    def test_resources(self):
        listed = rpc("resources/list")["result"]["resources"]
        self.assertIn("agentic://status", [r["uri"] for r in listed])
        read = rpc("resources/read", {"uri": "agentic://status"})["result"]["contents"][0]
        self.assertEqual(read["mimeType"], "application/json")
        self.assertFalse(json.loads(read["text"])["agentMode"])
        missing = rpc("resources/read", {"uri": "agentic://missing"})
        self.assertEqual(missing["error"]["code"], -32002)

    def test_prompts(self):
        listed = rpc("prompts/list")["result"]["prompts"]
        self.assertIn("agentic-loop", [p["name"] for p in listed])
        got = rpc("prompts/get", {"name": "agentic-loop"})["result"]
        self.assertEqual(got["messages"][0]["role"], "user")
        self.assertIn("FreeCAD", got["messages"][0]["content"]["text"])

    def test_tool_reference_renders(self):
        import tools_reference

        text = tools_reference.render()
        self.assertIn("### `version`", text)
        self.assertIn("agentic://status", text)
        self.assertIn("### `agentic-loop`", text)


class ProjectToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_project_open_creates_settings_and_is_current(self):
        info = call("project_open", path=self.root)
        self.assertEqual(info["root"], self.root)
        self.assertTrue(os.path.exists(os.path.join(self.root, ".freecad-project.json")))
        listed = call("project_list")
        self.assertEqual(listed["current"], self.root)
        self.assertIn(self.root, [p["root"] for p in listed["projects"]])
        created = os.path.join(self.root, "sub", "p")
        info = call("project_open", path=created, create=True)
        self.assertEqual(info["name"], "p")
        with self.assertRaises(RuntimeError):
            call("project_open", path=os.path.join(self.root, "missing"))

    def test_main_document_opens_with_the_project(self):
        call("project_open", path=self.root)
        call("document_new", name="AgenticMainDoc")
        call("object_create", type="Part::Box", name="Kept")
        call("project_set", mainDocument="AgenticMainDoc.FCStd")
        call("document_close", document="AgenticMainDoc")
        other = os.path.join(self.root, "elsewhere")
        call("project_open", path=other, create=True)
        # A second open of an already open project is a switch, not an open.
        self.assertNotIn("openedMainDocument", call("project_open", path=self.root))
        # Reopening in a fresh session is what opens it: emulate with a copy.
        copy = os.path.join(self.root, "copy")
        os.makedirs(copy)
        import shutil

        shutil.copy(
            os.path.join(self.root, "AgenticMainDoc.FCStd"), os.path.join(copy, "Main.FCStd")
        )
        with open(os.path.join(copy, ".freecad-project.json"), "w") as handle:
            json.dump({"mainDocument": "Main.FCStd"}, handle)
        opened = call("project_open", path=copy)
        self.assertEqual(opened["openedMainDocument"], "Main")
        self.assertEqual(
            [o["name"] for o in call("object_list", document="Main")["objects"]], ["Kept"]
        )
        call("document_close", document="Main")
        broken = os.path.join(self.root, "broken")
        os.makedirs(broken)
        with open(os.path.join(broken, ".freecad-project.json"), "w") as handle:
            json.dump({"mainDocument": "Missing.FCStd"}, handle)
        self.assertIn("no such file", call("project_open", path=broken)["mainDocumentError"])

    def test_project_set_persists(self):
        call("project_open", path=self.root)
        info = call("project_set", mainDocument="main.FCStd", autoRecompute=False)
        self.assertEqual(info["mainDocument"], "main.FCStd")
        self.assertFalse(info["autoRecompute"])
        with open(os.path.join(self.root, ".freecad-project.json")) as handle:
            self.assertEqual(json.load(handle)["mainDocument"], "main.FCStd")
        info = call("project_set", mainDocument=None)
        self.assertIsNone(info["mainDocument"])
        changes = call("changes_get")["changes"]
        self.assertEqual([c["kind"] for c in changes], ["project", "project"])

    def test_file_tools_round_trip(self):
        call("project_open", path=self.root)
        written = call("file_write", path="scripts/box.py", content="import Part\n")
        self.assertTrue(written["created"])
        self.assertEqual(written["hunk"]["linesAdded"], 1)
        read = call("file_read", path="scripts/box.py")
        self.assertEqual(read["content"], "import Part\n")
        self.assertEqual(read["version"], written["version"])

        edited = call(
            "file_write",
            path="scripts/box.py",
            edits=[{"oldText": "import Part", "newText": "import Part, FreeCAD"}],
            baseVersion=read["version"],
        )
        self.assertFalse(edited["created"])
        self.assertEqual(
            call("file_read", path="scripts/box.py")["content"], "import Part, FreeCAD\n"
        )
        with self.assertRaises(RuntimeError) as conflict:
            call("file_write", path="scripts/box.py", content="x", baseVersion=read["version"])
        self.assertIn("changed since", str(conflict.exception))
        with self.assertRaises(RuntimeError):
            call("file_write", path="scripts/box.py")

        listing = call("file_list", recursive=True)["entries"]
        self.assertIn("scripts/box.py", [e["path"] for e in listing])
        self.assertNotIn(".freecad-project.json", [e["path"] for e in listing])
        call("file_rename", **{"from": "scripts/box.py", "to": "box.py"})
        call("file_delete", path="box.py")
        call("file_delete", path="scripts")
        self.assertEqual(call("file_list")["entries"], [])
        with self.assertRaises(RuntimeError):
            call("file_read", path="../etc/passwd")

        kinds = [c["kind"] for c in call("changes_get")["changes"]]
        self.assertEqual(kinds, ["file"] * 5)
        summaries = [c["summary"] for c in call("changes_get")["changes"]]
        self.assertTrue(summaries[0].startswith("created scripts/box.py"))

    def test_log_get_sees_console_messages(self):
        before = call("log_get", limit=1)["next"]
        FreeCAD.Console.PrintWarning("agentic test warning\n")
        FreeCAD.Console.PrintError("agentic test error\n")
        FreeCAD.Console.PrintMessage("agentic test message\n")
        logged = call("log_get", since=before)["messages"]
        texts = [(m["level"], m["text"]) for m in logged]
        self.assertIn(("warning", "agentic test warning"), texts)
        self.assertIn(("error", "agentic test error"), texts)
        self.assertIn(("message", "agentic test message"), texts)
        errors = call("log_get", since=before, level="error")["messages"]
        self.assertEqual([m["level"] for m in errors], ["error"])

    def test_no_project_is_an_error(self):
        # Projects opened by other tests stay open; address a name that is not.
        with self.assertRaises(RuntimeError):
            call("file_list", project="no-such-project")


class DocumentToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        call("project_open", path=self.root)
        self.doc = call("document_new", name="AgenticDocTest")["name"]

    def tearDown(self):
        for info in call("document_list")["documents"]:
            call("document_close", document=info["name"])
        self.tmp.cleanup()

    def test_new_document_is_saved_and_listed(self):
        self.assertTrue(os.path.exists(os.path.join(self.root, self.doc + ".FCStd")))
        listed = call("document_list")
        self.assertEqual(listed["active"], self.doc)
        self.assertEqual([d["name"] for d in listed["documents"]], [self.doc])
        self.assertTrue(listed["files"][0]["open"])

    def test_create_set_get_box(self):
        created = call(
            "object_create",
            type="Part::Box",
            name="MyBox",
            properties={"Length": "20 mm", "Width": 10, "Height": 5},
        )
        self.assertEqual(created["object"], "MyBox")
        self.assertFalse(created["recompute"]["hasError"])
        self.assertTrue(created["saved"])

        info = call("object_get", object="MyBox")
        self.assertEqual(info["type"], "Part::Box")
        length = info["properties"]["Length"]
        self.assertEqual(length["type"], "App::PropertyLength")
        self.assertAlmostEqual(length["value"]["value"], 20.0)
        self.assertEqual(info["shape"]["shape"], "Solid")
        self.assertAlmostEqual(info["shape"]["volume"], 1000.0)
        # The console binary has no GUI layer; the GUI binary (FreeCAD -t) has.
        if FreeCAD.GuiUp:
            self.assertIn("view", info)
        else:
            self.assertNotIn("view", info)

        changed = call(
            "object_set",
            object="MyBox",
            properties={
                "Height": {"expression": "MyBox.Width * 2"},
                "Placement": {"base": [1, 2, 3], "rotation": {"axis": [0, 0, 1], "angle": 90}},
                "Label": "The box",
            },
        )
        self.assertEqual(sorted(changed["changed"]), ["Height", "Label", "Placement"])
        info = call("object_get", object="MyBox", properties=["Height", "Placement"])
        # FreeCAD stores a self reference without the object prefix.
        self.assertTrue(info["properties"]["Height"]["expression"].endswith("Width * 2"))
        self.assertAlmostEqual(info["properties"]["Height"]["value"]["value"], 20.0)
        self.assertEqual(info["properties"]["Placement"]["value"]["base"], [1.0, 2.0, 3.0])
        self.assertAlmostEqual(info["properties"]["Placement"]["value"]["rotation"]["angle"], 90.0)
        self.assertEqual(call("object_get", object="The box")["name"], "MyBox")

        with self.assertRaises(RuntimeError):
            call("object_set", object="MyBox", properties={"NoSuchProperty": 1})
        if FreeCAD.GuiUp:
            call("object_set", object="MyBox", view={"Transparency": 50})
        else:
            with self.assertRaises(RuntimeError):  # no view properties without the GUI layer
                call("object_set", object="MyBox", view={"Transparency": 50})

        kinds = [c["kind"] for c in call("changes_get")["changes"]]
        self.assertIn("object", kinds)
        self.assertIn("property", kinds)
        python = [c["python"] for c in call("changes_get")["changes"] if c["kind"] == "property"][0]
        self.assertIn('setExpression("Height"', python)
        self.assertIn("App.Placement(", python)

    def test_links_errors_undo_redo_dependencies(self):
        call("object_create", type="Part::Box", name="A")
        call(
            "object_create", type="Part::Cylinder", name="B", properties={"Radius": 2, "Height": 20}
        )
        cut = call("object_create", type="Part::Cut", name="Cut")
        self.assertTrue(cut["recompute"]["hasError"])
        self.assertEqual([e["name"] for e in cut["recompute"]["objectsInError"]], ["Cut"])

        fixed = call("object_set", object="Cut", properties={"Base": "A", "Tool": {"object": "B"}})
        self.assertFalse(fixed["recompute"]["hasError"])
        info = call("object_get", object="Cut", properties=["Base", "Tool"])
        self.assertEqual(info["properties"]["Base"]["value"], {"object": "A"})
        self.assertEqual(info["outList"], ["A", "B"])
        self.assertLess(info["shape"]["volume"], 1000.0)

        deps = call("object_dependencies", object="Cut")
        self.assertIn({"from": "Cut", "to": "A"}, deps["dependsOn"])
        self.assertEqual({n["name"] for n in deps["objects"]}, {"A", "B", "Cut"})

        undone = call("document_undo")
        self.assertTrue(undone["undone"])
        self.assertEqual(undone["transaction"], "object_set Cut")
        self.assertIsNone(
            call("object_get", object="Cut", properties=["Base"])["properties"]["Base"]["value"]
        )
        redone = call("document_redo")
        self.assertTrue(redone["redone"])
        self.assertEqual(
            call("object_get", object="Cut", properties=["Base"])["properties"]["Base"]["value"],
            {"object": "A"},
        )

        deleted = call("object_delete", object="B")
        self.assertEqual(deleted["dependentsTouched"], ["Cut"])
        self.assertTrue(deleted["recompute"]["hasError"])
        self.assertEqual(len(call("object_list")["objects"]), 2)
        boxes = call("object_list", type="Part::Box")["objects"]
        self.assertEqual([o["name"] for o in boxes], ["A"])

    def test_close_and_reopen_from_file(self):
        call("object_create", type="Part::Box", name="Kept")
        file = call("document_list")["documents"][0]["file"]
        closed = call("document_close")
        self.assertTrue(closed["closed"])
        self.assertIsNone(closed["active"])
        reopened = call("document_open", file=file)
        self.assertEqual(reopened["objects"], 1)
        self.assertEqual(call("object_list")["objects"][0]["name"], "Kept")
        with self.assertRaises(RuntimeError):
            call("document_open", file="../outside.FCStd")
        saved = call("document_save", **{"as": "copies/kept-copy.FCStd"})
        self.assertEqual(saved["file"], "copies/kept-copy.FCStd")
        self.assertTrue(os.path.exists(os.path.join(self.root, "copies", "kept-copy.FCStd")))

    def test_unknown_type_is_an_error(self):
        with self.assertRaises(RuntimeError) as err:
            call("object_create", type="Nope::Thing")
        self.assertIn("unknown object type", str(err.exception))


class PreferenceToolsTest(unittest.TestCase):
    PATH = "BaseApp/Preferences/Mod/AgenticTest"

    def tearDown(self):
        grp = FreeCAD.ParamGet("User parameter:" + self.PATH)
        grp.Clear()

    def test_set_and_get_round_trip(self):
        call("preferences_set", path=self.PATH, key="Flag", value=True)
        call("preferences_set", path=self.PATH, key="Count", value=3)
        call("preferences_set", path=self.PATH, key="Ratio", value=1.5)
        call("preferences_set", path=self.PATH, key="Name", value="box")
        call("preferences_set", path=self.PATH, key="Color", value=4294902015, type="unsigned")
        got = call("preferences_get", path=self.PATH)
        self.assertEqual(got["path"], "User parameter:" + self.PATH)
        values = got["values"]
        self.assertEqual(values["Flag"], {"type": "bool", "value": True})
        self.assertEqual(values["Count"], {"type": "int", "value": 3})
        self.assertEqual(values["Ratio"]["type"], "float")
        self.assertEqual(values["Name"], {"type": "string", "value": "box"})
        self.assertEqual(values["Color"], {"type": "unsigned", "value": 4294902015})
        self.assertTrue(FreeCAD.ParamGet("User parameter:" + self.PATH).GetBool("Flag"))
        removed = call("preferences_set", path=self.PATH, key="Flag", value=None)
        self.assertNotIn("Flag", removed["values"])
        units = call("preferences_get", path="BaseApp/Preferences/Units")
        self.assertIn("values", units)


class PythonRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        call("project_open", path=self.root)
        call("python_reset")
        self.doc = call("document_new", name="AgenticRunTest")["name"]

    def tearDown(self):
        for info in call("document_list")["documents"]:
            call("document_close", document=info["name"])
        self.tmp.cleanup()

    def test_value_output_and_namespace(self):
        run = call("python_run", code="x = 20\nprint('hello')\nx * 2")
        self.assertTrue(run["ok"])
        self.assertEqual(run["value"], 40)
        self.assertEqual(run["stdout"], "hello\n")
        again = call("python_run", code="x + 1")
        self.assertEqual(again["value"], 21)
        self.assertEqual(call("python_run", code="doc.Name")["value"], self.doc)
        self.assertEqual(call("python_run", code="project_root")["value"], self.root)
        vec = call("python_run", code="App.Vector(1, 2, 3)")["value"]
        self.assertEqual(vec, [1.0, 2.0, 3.0])
        call("python_reset")
        failed = call("python_run", code="x")
        self.assertFalse(failed["ok"])
        self.assertEqual(failed["exception"]["type"], "NameError")

    def test_exception_has_traceback_and_rolls_back(self):
        call("object_create", type="Part::Box", name="B", properties={"Length": 10})
        run = call("python_run", code="doc.B.Length = 99\nraise ValueError('boom')")
        self.assertFalse(run["ok"])
        self.assertEqual(run["exception"]["type"], "ValueError")
        self.assertEqual(run["exception"]["message"], "boom")
        self.assertIn("line 2", run["exception"]["traceback"])
        self.assertTrue(run["transaction"]["rolledBack"])
        length = call("object_get", object="B", properties=["Length"])["properties"]["Length"]
        self.assertAlmostEqual(length["value"]["value"], 10.0)

    def test_objects_are_tracked_and_saved(self):
        run = call(
            "python_run",
            code="b = doc.addObject('Part::Box', 'Made')\nb.Length = 5\ndoc.recompute()\nb.Shape.Volume",
        )
        self.assertTrue(run["ok"])
        self.assertAlmostEqual(run["value"], 500.0)
        self.assertEqual(run["objects"]["created"], [{"document": self.doc, "object": "Made"}])
        self.assertTrue(run["transaction"]["committed"])
        self.assertEqual([s["document"] for s in run["saved"]], [self.doc])
        self.assertTrue(os.path.exists(os.path.join(self.root, self.doc + ".FCStd")))

        run = call("python_run", code="doc.Made.Width = 7\ndoc.removeObject('Made')")
        self.assertEqual(run["objects"]["deleted"], [{"document": self.doc, "object": "Made"}])
        self.assertEqual(run["objects"]["changed"], [])
        undone = call("document_undo")
        self.assertEqual(undone["transaction"], "python_run")
        self.assertEqual([o["name"] for o in call("object_list")["objects"]], ["Made"])

    def test_file_mode_and_messages(self):
        call(
            "file_write",
            path="scripts/make.py",
            content="import FreeCAD\nFreeCAD.Console.PrintWarning('careful\\n')\nresult = 7\n",
        )
        run = call("python_run", file="scripts/make.py")
        self.assertTrue(run["ok"])
        self.assertEqual(
            [m["text"] for m in run["messages"] if m["level"] == "warning"], ["careful"]
        )
        self.assertEqual(run["warnings"], 1)
        self.assertEqual(call("python_run", code="result")["value"], 7)
        with self.assertRaises(RuntimeError):
            call("python_run", code="1", file="scripts/make.py")
        with self.assertRaises(RuntimeError):
            call("python_run", file="scripts/missing.py")
        changes = call("changes_get")["changes"]
        self.assertEqual(changes[-1]["kind"], "python")
        self.assertIn("scripts/make.py", changes[-2]["summary"])

    def test_timeout_stops_python(self):
        flood = call("python_run", code="print('x' * 1000000)")
        self.assertEqual(len(flood["stdout"]), 256 * 1024)
        self.assertEqual(flood["stdoutTruncated"], 1000001 - 256 * 1024)
        run = call("python_run", code="while True:\n    pass", timeoutSeconds=0.5)
        self.assertFalse(run["ok"])
        self.assertTrue(run["timedOut"])
        self.assertEqual(run["exception"]["type"], "TimeoutError")
        self.assertLess(run["duration"], 5.0)

    def test_script_created_document_is_adopted(self):
        run = call(
            "python_run",
            code="d = App.newDocument('FromScript')\nd.addObject('Part::Box', 'X')\nd.recompute()\nd.Name",
        )
        self.assertTrue(run["ok"])
        self.assertIn("FromScript", [s["document"] for s in run["saved"]])
        self.assertIn("FromScript", [d["name"] for d in call("document_list")["documents"]])
        self.assertTrue(os.path.exists(os.path.join(self.root, "FromScript.FCStd")))


class ShapeToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.cleanup)
        self.root = os.path.realpath(self.tmp.name)
        call("project_open", path=self.root)
        call("document_new", name="AgenticShapeTest")
        call(
            "object_create",
            type="Part::Box",
            name="Box",
            properties={"Length": 10, "Width": 20, "Height": 30},
        )
        call(
            "object_create",
            type="Part::Cylinder",
            name="Cyl",
            properties={"Radius": 2, "Height": 40},
        )
        call(
            "object_create", type="Part::Cut", name="Cut", properties={"Base": "Box", "Tool": "Cyl"}
        )

    def cleanup(self):
        for info in call("document_list")["documents"]:
            call("document_close", document=info["name"])
        self.tmp.cleanup()

    def test_geometry_info_of_results_and_listed_objects(self):
        info = call("geometry_info")
        self.assertEqual([o["object"] for o in info["objects"]], ["Cut"])
        cut = info["objects"][0]
        # The cylinder stands on the box's corner: a quarter of it is cut away.
        expected = 10 * 20 * 30 - 3.141592653589793 * 2 * 2 * 30 / 4
        self.assertAlmostEqual(cut["volume"], expected, places=3)
        self.assertEqual(cut["boundBox"]["size"], [10.0, 20.0, 30.0])
        self.assertEqual(cut["counts"]["solids"], 1)
        self.assertTrue(cut["valid"])
        both = call("geometry_info", objects=["Box", "Cyl"])
        self.assertEqual(len(both["objects"]), 2)
        self.assertAlmostEqual(both["total"]["volume"], 6000 + 3.141592653589793 * 4 * 40, places=3)
        self.assertEqual(both["total"]["boundBox"]["max"][2], 40.0)
        with self.assertRaises(RuntimeError):
            call("geometry_info", objects=["Missing"])

    def test_geometry_check(self):
        checked = call("geometry_check")
        self.assertTrue(checked["ok"])
        self.assertEqual(checked["objects"][0]["problems"], [])
        self.assertNotIn("booleanCheckSkipped", checked["objects"][0])

    def test_datums_are_not_result_shapes(self):
        call("document_new", name="AgenticDatumTest")
        call(
            "python_run",
            code=(
                "body = doc.addObject('PartDesign::Body', 'Body')\n"
                "body.addObject(doc.addObject('PartDesign::AdditiveBox', 'Block'))\n"
                "for kind in ('App::Line', 'Part::DatumPlane', 'PartDesign::Line',\n"
                "             'PartDesign::CoordinateSystem'):\n"
                "    doc.addObject(kind, 'Datum')\n"
                "doc.recompute()\n"
            ),
        )
        # First, because the boolean check of an infinite edge ends the process.
        info = call("geometry_info")
        self.assertEqual([o["object"] for o in info["objects"]], ["Body"])
        self.assertNotIn("total", info)
        checked = call("geometry_check")
        self.assertEqual([o["object"] for o in checked["objects"]], ["Body"])
        self.assertTrue(checked["ok"])
        self.assertEqual(call("export", path="body.step")["objects"], ["Body"])

    def test_geometry_check_skips_the_boolean_check_on_infinite_geometry(self):
        call(
            "python_run",
            code=(
                "import Part\n"
                "from FreeCAD import Vector\n"
                "line = Part.Line(Vector(), Vector(1, 0, 0))\n"
                "doc.addObject('App::Line', 'Axis')\n"
                "doc.addObject('Part::Feature', 'Ray').Shape = Part.Edge(line, 0, 1e100)\n"
                "doc.addObject('Part::Feature', 'Mixed').Shape = Part.makeCompound(\n"
                "    [Part.makeBox(1, 1, 1), line.toShape()])\n"
                "doc.recompute()\n"
            ),
        )
        for name in ("Axis", "Ray", "Mixed"):
            with self.subTest(name):
                entry = call("geometry_check", objects=[name])["objects"][0]
                self.assertEqual(entry["booleanCheckSkipped"], "infinite geometry")
                self.assertTrue(entry["ok"], entry)
        entry = call("geometry_check", objects=["Axis"], booleanCheck=False)["objects"][0]
        self.assertNotIn("booleanCheckSkipped", entry)  # not asked for, so not skipped

    def test_geometry_check_of_an_empty_shape(self):
        call(
            "python_run",
            code=(
                "import Part\n"
                "doc.addObject('Part::Feature', 'Nothing').Shape = Part.Compound([])\n"
            ),
        )
        entry = call("geometry_check", objects=["Nothing"])["objects"][0]
        self.assertNotIn("booleanCheckSkipped", entry)

    def test_geometry_check_of_an_assembly_allows_touching_parts(self):
        call(
            "python_run",
            code=(
                "part = doc.addObject('App::Part', 'Assembly')\n"
                "for x in (0, 10):\n"
                "    box = doc.addObject('Part::Box', 'Block')\n"
                "    box.Placement.Base.x = x\n"
                "    part.addObject(box)\n"
                "doc.recompute()\n"
            ),
        )
        entry = call("geometry_check", objects=["Assembly"])["objects"][0]
        self.assertTrue(entry["ok"], entry)

    def test_geometry_check_counts_repeated_problems(self):
        call(
            "python_run",
            code=(
                "import Part\n"
                "from FreeCAD import Vector\n"
                "a = Part.makeBox(10, 10, 10)\n"
                "b = Part.makeBox(10, 10, 10, Vector(5, 5, 5))\n"
                "doc.addObject('Part::Feature', 'Crossing').Shape = Part.makeCompound([a, b])\n"
            ),
        )
        entry = call("geometry_check", objects=["Crossing"])["objects"][0]
        self.assertFalse(entry["ok"])
        self.assertEqual(len(entry["problems"]), len(set(entry["problems"])))
        self.assertTrue(any(p.endswith(" times)") for p in entry["problems"]), entry)

    def test_shape_elements_find_the_top_face_and_the_hole(self):
        top = call("shape_elements", object="Cut", types=["Face"], direction=[0, 0, 1])
        self.assertEqual(len(top["elements"]), 1)
        face = top["elements"][0]
        self.assertEqual(face["surface"], "Plane")
        self.assertEqual(face["normal"], [0.0, 0.0, 1.0])
        self.assertAlmostEqual(face["centerOfMass"][2], 30.0)
        facing = call(
            "shape_elements",
            object="Cut",
            types=["Face"],
            direction=[0, 0, -1],
            directionMode="facing",
        )
        self.assertEqual([e["normal"] for e in facing["elements"]], [[0.0, 0.0, -1.0]])
        hole = call("shape_elements", object="Cut", surface="Cylinder")
        self.assertEqual(len(hole["elements"]), 1)
        self.assertAlmostEqual(hole["elements"][0]["radius"], 2.0)
        circles = call("shape_elements", object="Cut", types=["Edge"], curve="Circle")
        self.assertEqual(len(circles["elements"]), 2)
        near = call(
            "shape_elements", object="Box", types=["Vertex"], nearPoint=[10, 20, 30], limit=1
        )
        self.assertEqual(near["elements"][0]["point"], [10.0, 20.0, 30.0])
        self.assertEqual(near["matched"], 8)
        self.assertEqual(
            call("shape_elements", object="Box")["counts"], {"faces": 6, "edges": 12, "vertexes": 8}
        )

    def test_export_and_import_round_trip(self):
        formats = call("file_formats")
        self.assertIn("step", formats["export"])
        self.assertIn("stl", formats["export"])
        for ext in ("step", "brep", "stl"):
            out = call("export", path=f"out/part.{ext}")
            self.assertEqual(out["objects"], ["Cut"])
            self.assertGreater(out["size"], 0)
            self.assertTrue(os.path.exists(os.path.join(self.root, "out", f"part.{ext}")))
        self.assertEqual(call("changes_get")["changes"][-1]["kind"], "export")
        with self.assertRaises(RuntimeError):
            call("export", path="out/part.nothing")
        with self.assertRaises(RuntimeError):
            call("export", path="../escape.step")

        call("document_new", name="AgenticImportTest")
        imported = call("import", path="out/part.brep")
        self.assertEqual(len(imported["created"]), 1)
        info = call("geometry_info", objects=imported["created"])
        self.assertAlmostEqual(
            info["objects"][0]["volume"], 10 * 20 * 30 - 3.141592653589793 * 4 * 30 / 4, places=3
        )
        with self.assertRaises(RuntimeError):
            call("import", path="out/missing.step")

    def test_import_names_the_top_level_object(self):
        call(
            "python_run",
            code=(
                "part = doc.addObject('App::Part', 'Assembly')\n"
                "part.addObject(doc.addObject('Part::Box', 'One'))\n"
                "part.addObject(doc.addObject('Part::Sphere', 'Two'))\n"
                "doc.recompute()\n"
            ),
        )
        call("export", path="assembly.step", objects=["Assembly"])
        call("document_new", name="AgenticImportTest")
        imported = call("import", path="assembly.step")
        self.assertEqual([o["type"] for o in imported["topLevel"]], ["App::Part"])
        self.assertEqual(imported["createdCount"], len(imported["created"]))


class ClearanceCheckTest(unittest.TestCase):
    """An open 40 x 40 x 20 case with 2 mm walls and a 10 mm cube in a moved App::Part."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.cleanup)
        call("project_open", path=os.path.realpath(self.tmp.name))
        call("document_new", name="AgenticFitTest")
        self.run_python(
            "import Part\n"
            "V = App.Vector\n"
            "case = doc.addObject('Part::Feature', 'Case')\n"
            "case.Shape = Part.makeBox(40, 40, 20).cut(Part.makeBox(36, 36, 18, V(2, 2, 2)))\n"
            "board = doc.addObject('App::Part', 'Board')\n"
            "inner = doc.addObject('App::Part', 'Inner')\n"
            "board.addObject(inner)\n"
            "chip = doc.addObject('Part::Box', 'Chip')\n"
            "inner.addObject(chip)\n"
            "inner.Placement.Base = V(5, 0, 0)\n"
        )
        self.place(10, 15, 5)

    def cleanup(self):
        for info in call("document_list")["documents"]:
            call("document_close", document=info["name"])
        self.tmp.cleanup()

    def run_python(self, code):
        result = call("python_run", code=code)
        self.assertTrue(result["ok"], result.get("exception"))
        return result["value"]

    def place(self, x, y, z):
        """Put the chip's corner at a point, by moving only the outer App::Part."""
        self.run_python(f"board.Placement.Base = V({x} - 5, {y}, {z})\ndoc.recompute()")

    def check(self, **arguments):
        return call("clearance_check", **{"objects": ["Case"], "against": ["Board"], **arguments})

    def test_distance_uses_the_position_of_every_container(self):
        result = self.check()
        self.assertTrue(result["ok"])
        self.assertAlmostEqual(result["minDistance"], 3.0)  # above the 2 mm floor
        closest = result["closest"]
        self.assertEqual((closest["object"], closest["against"]), ("Case", "Chip"))
        self.assertAlmostEqual(closest["points"][0][2], 2.0)
        self.assertAlmostEqual(closest["points"][1][2], 5.0)
        self.assertEqual(result["solids"], {"objects": 1, "against": 1})

    def test_an_object_inside_a_container_is_measured_where_it_is(self):
        self.assertAlmostEqual(self.check(against=["Chip"])["minDistance"], 3.0)

    def test_required_clearance(self):
        self.assertTrue(self.check(minClearance=3)["ok"])
        result = self.check(minClearance=3.5)
        self.assertFalse(result["ok"])
        self.assertEqual(result["tooCloseCount"], 1)
        self.assertAlmostEqual(result["tooClose"][0]["distance"], 3.0)

    def test_interference_reports_the_shared_volume(self):
        self.place(31, 15, 5)  # 3 mm into the wall, which is 2 mm thick
        result = self.check()
        self.assertFalse(result["ok"])
        self.assertEqual(result["minDistance"], 0.0)
        entry = result["interferences"][0]
        self.assertAlmostEqual(entry["volume"], 2 * 10 * 10, places=4)
        self.assertAlmostEqual(entry["boundBox"]["min"][0], 38.0, places=4)
        self.assertNotIn("closest", result)

    def test_contact_is_not_interference(self):
        self.place(10, 15, 2)  # stands on the floor
        result = self.check()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["minDistance"], 0.0)
        self.assertFalse(self.check(minClearance=0.1)["ok"])

    def test_a_part_completely_inside_a_solid_interferes(self):
        self.run_python("doc.addObject('Part::Box', 'Block').Length = 100\ndoc.recompute()")
        self.run_python(
            "b = doc.getObject('Block')\nb.Width = b.Height = 100\n"
            "b.Placement.Base = V(-20, -20, -20)\ndoc.recompute()"
        )
        for objects, against in ((["Block"], ["Board"]), (["Board"], ["Block"])):
            result = self.check(objects=objects, against=against)
            self.assertEqual(result["interferenceCount"], 1)
            self.assertAlmostEqual(result["interferences"][0]["volume"], 1000.0, places=4)

    def test_a_link_is_measured_where_it_is(self):
        self.run_python(
            "link = doc.addObject('App::Link', 'Copy')\n"
            "link.LinkedObject = chip\n"
            "link.Placement.Base = V(50, 0, 0)\ndoc.recompute()"
        )
        self.assertAlmostEqual(self.check(against=["Copy"])["minDistance"], 10.0)

    def test_a_part_with_a_sketch_attached_still_counts(self):
        self.run_python(
            "sketch = doc.addObject('Sketcher::SketchObject', 'Sketch')\n"
            "sketch.AttachmentSupport = [(chip, 'Face6')]\ninner.addObject(sketch)\n"
            "doc.recompute()"
        )
        self.assertEqual(self.check()["solids"]["against"], 1)

    def test_what_is_left_out_is_named(self):
        self.run_python(
            "import Mesh\n"
            "inner.addObject(doc.addObject('Mesh::Feature', 'Scan'))\n"
            "cut = doc.addObject('Part::Cut', 'Cut')\ntool = doc.addObject('Part::Box', 'Tool')\n"
            "cut.Base, cut.Tool = chip, tool\n"
            "tool.Placement.Base = V(30, 0, 0)\n"  # through the wall, but not a part
            "for o in (cut, tool):\n    inner.addObject(o)\n"
            "chip.Visibility = tool.Visibility = False\ndoc.recompute()"
        )
        result = self.check()
        self.assertTrue(result["ok"], result)
        self.assertEqual(sorted(result["skipped"]), ["Chip", "Scan", "Tool"])
        self.assertEqual(result["closest"]["against"], "Cut")

    def test_surfaces_are_measured_and_named(self):
        self.run_python(
            "doc.addObject('Part::Plane', 'Sheet').Placement.Base.z = 30\ndoc.recompute()"
        )
        result = self.check(against=["Sheet"])
        self.assertAlmostEqual(result["minDistance"], 10.0)
        self.assertEqual(result["withoutVolume"], ["Sheet"])

    def test_errors(self):
        self.run_python("doc.addObject('App::Part', 'Empty')\ndoc.addObject('App::Line', 'Axis')")
        for against in ("Empty", "Axis", "Missing", "Case"):
            with self.subTest(against), self.assertRaises(RuntimeError):
                self.check(against=[against])


class SketchToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.cleanup)
        self.root = os.path.realpath(self.tmp.name)
        call("project_open", path=self.root)
        call("document_new", name="AgenticSketchTest")
        call("object_create", type="Sketcher::SketchObject", name="Sketch")

    def cleanup(self):
        for info in call("document_list")["documents"]:
            call("document_close", document=info["name"])
        self.tmp.cleanup()

    def constrain_plate(self):
        call(
            "sketch_add",
            sketch="Sketch",
            geometry=[
                {"type": "rectangle", "corner": [0, 0], "width": 40, "height": 20},
                {"type": "circle", "center": [20, 10], "radius": 4},
            ],
        )
        return call(
            "sketch_constrain",
            sketch="Sketch",
            constraints=[
                {"type": "Coincident", "elements": [[0, "start"], "origin"]},
                {"type": "DistanceX", "elements": [0], "value": 40, "name": "Length"},
                {"type": "DistanceY", "elements": [1], "value": "20 mm"},
                {"type": "Radius", "elements": [4], "value": 4},
                {"type": "DistanceX", "elements": ["origin", [4, "center"]], "value": 20},
                {"type": "DistanceY", "elements": ["origin", [4, "center"]], "value": 10},
            ],
        )

    def test_add_geometry_reports_indices_and_freedom(self):
        added = call(
            "sketch_add",
            sketch="Sketch",
            geometry=[
                {"type": "rectangle", "corner": [0, 0], "width": 40, "height": 20},
                {"type": "circle", "center": [20, 10], "radius": 4},
                {"type": "line", "start": [0, 0], "end": [40, 20], "construction": True},
            ],
        )
        self.assertEqual([a["indices"] for a in added["added"]], [[0, 1, 2, 3], [4], [5]])
        self.assertEqual(added["solver"]["degreesOfFreedom"], 11)
        self.assertTrue(added["geometry"][5]["construction"])
        self.assertEqual(added["geometry"][4]["radius"], 4.0)
        self.assertEqual(
            [c["type"] for c in added["constraints"]],
            ["Coincident"] * 4 + ["Horizontal", "Horizontal", "Vertical", "Vertical"],
        )
        with self.assertRaises(RuntimeError):
            call("sketch_add", sketch="Sketch", geometry=[{"type": "spiral"}])

    def test_fully_constrained_plate_extrudes(self):
        constrained = self.constrain_plate()
        self.assertTrue(constrained["solver"]["fullyConstrained"])
        self.assertEqual(constrained["created"], [8, 9, 10, 11, 12, 13])
        named = [c for c in constrained["constraints"] if c.get("name") == "Length"][0]
        self.assertEqual((named["type"], named["value"]), ("DistanceX", 40.0))
        self.assertEqual(constrained["closedWires"], 2)

        call(
            "object_create",
            type="Part::Extrusion",
            name="Ext",
            properties={"Base": "Sketch", "LengthFwd": 5, "Solid": True},
        )
        volume = call("geometry_info", objects=["Ext"])["objects"][0]["volume"]
        self.assertAlmostEqual(volume, 40 * 20 * 5 - 3.141592653589793 * 16 * 5, places=3)

        python = [c["python"] for c in call("changes_get")["changes"] if c["kind"] == "sketch"]
        self.assertIn("Sketcher.Constraint('DistanceX'", python[1])

    def test_conflict_is_reported_and_removed(self):
        self.constrain_plate()
        bad = call(
            "sketch_constrain",
            sketch="Sketch",
            constraints=[{"type": "DistanceX", "elements": [2], "value": -30}],
        )
        self.assertIn("warning", bad)
        self.assertIn(bad["created"][0], bad["solver"]["conflicting"])
        fixed = call("sketch_remove", sketch="Sketch", constraints=[bad["created"][0]])
        self.assertTrue(fixed["solver"]["fullyConstrained"])
        self.assertEqual(len(fixed["constraints"]), 14)
        undone = call("document_undo")
        self.assertEqual(undone["transaction"], "sketch_remove Sketch")
        self.assertFalse(call("sketch_solve", sketch="Sketch")["solver"]["fullyConstrained"])

    def test_remove_geometry_and_angles(self):
        call(
            "sketch_add",
            sketch="Sketch",
            geometry=[
                {"type": "line", "start": [0, 0], "end": [10, 0]},
                {"type": "line", "start": [0, 0], "end": [10, 10]},
                {"type": "arc", "center": [0, 0], "radius": 5, "startAngle": 0, "endAngle": 90},
            ],
        )
        angled = call(
            "sketch_constrain",
            sketch="Sketch",
            constraints=[
                {"type": "Coincident", "elements": [[0, "start"], [1, "start"]]},
                {"type": "Angle", "elements": [0, 1], "value": 30},
            ],
        )
        angle = [c for c in angled["constraints"] if c["type"] == "Angle"][0]
        self.assertAlmostEqual(angle["value"], 30.0, places=6)
        arc = angled["geometry"][2]
        self.assertAlmostEqual(arc["endAngle"], 90.0)
        removed = call("sketch_remove", sketch="Sketch", geometry=[1])
        self.assertEqual([g["type"] for g in removed["geometry"]], ["LineSegment", "ArcOfCircle"])
        self.assertEqual(removed["constraints"], [])
        with self.assertRaises(RuntimeError):
            call("sketch_remove", sketch="Sketch", geometry=[9])
        with self.assertRaises(RuntimeError):
            call("sketch_get", sketch="NoSketch")


def make_addon_registry(folder):
    """A local registry with two addons as zip archives, one of them unsafe.

    Local registries and archives are read only inside the project folder, so
    folder is the project's root or a folder below it.
    """
    import zipfile

    good = os.path.join(folder, "demo.zip")
    with zipfile.ZipFile(good, "w") as archive:
        archive.writestr(
            "DemoAddon-main/Init.py", "import FreeCAD\nFreeCAD.__agentic_demo_loaded__ = True\n"
        )
        archive.writestr(
            "DemoAddon-main/InitGui.py",
            "class DemoWorkbench(Workbench):\n"
            "    MenuText = 'Agentic Demo'\n"
            "    def Initialize(self):\n"
            "        pass\n"
            "    def GetClassName(self):\n"
            "        return 'Gui::PythonWorkbench'\n"
            "Gui.addWorkbench(DemoWorkbench())\n",
        )
        archive.writestr("DemoAddon-main/README.md", "# Demo addon\nA test addon.\n")
        archive.writestr(
            "DemoAddon-main/package.xml",
            '<?xml version="1.0"?><package format="1" xmlns="https://wiki.freecad.org/Package_Metadata">'
            "<name>Demo</name><version>1.2.3</version><description>demo</description>"
            "<license>LGPL-2.1</license><python_dependency>numpy</python_dependency></package>",
        )
        archive.writestr("DemoAddon-main/parts/bolt.txt", "M3\n")
    evil = os.path.join(folder, "evil.zip")
    with zipfile.ZipFile(evil, "w") as archive:
        archive.writestr("Evil-main/Init.py", "")
        archive.writestr("Evil-main/../../escaped.txt", "gotcha")
    registry = os.path.join(folder, "registry.json")
    with open(registry, "w") as handle:
        json.dump(
            {
                "_meta": {"description": "test registry"},
                "Demo": [
                    {
                        "repository": "https://example.invalid/demo",
                        "git_ref": "main",
                        "zip_url": pathlib.Path(good).as_uri(),
                        "freecad_min": "0.21.0",
                    }
                ],
                "Evil": [
                    {
                        "repository": "https://example.invalid/evil",
                        "git_ref": "main",
                        "zip_url": pathlib.Path(evil).as_uri(),
                    }
                ],
                "Future": [
                    {
                        "repository": "https://example.invalid/f",
                        "zip_url": pathlib.Path(good).as_uri(),
                        "freecad_min": "99.0.0",
                    }
                ],
            },
            handle,
        )
    return registry


class AddonToolsTest(unittest.TestCase):
    PREFS = "User parameter:BaseApp/Preferences/Mod/Agentic"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        prefs = FreeCAD.ParamGet(self.PREFS)
        self.addCleanup(
            prefs.SetBool, "UseDefaultRegistry", prefs.GetBool("UseDefaultRegistry", True)
        )
        self.addCleanup(prefs.SetString, "Registries", prefs.GetString("Registries", ""))
        prefs.SetBool("UseDefaultRegistry", False)  # stay offline
        prefs.SetString("Registries", "")
        self.root = os.path.realpath(os.path.join(self.tmp.name, "project"))
        call("project_open", path=self.root, create=True)
        self.registry = make_addon_registry(self.root)

    def test_registry_catalog_install_files_remove(self):
        call("addon_registry_add", location=self.registry)
        regs = call("addon_registry_list")["registries"]
        self.assertEqual([(r["location"], r["scope"]) for r in regs], [(self.registry, "project")])
        with open(os.path.join(self.root, ".freecad-project.json")) as handle:
            self.assertEqual(json.load(handle)["registries"], [self.registry])

        catalog = call("addon_catalog")
        self.assertEqual([a["id"] for a in catalog["addons"]], ["Demo", "Evil", "Future"])
        future = [a for a in catalog["addons"] if a["id"] == "Future"][0]
        self.assertFalse(future["entries"][0]["compatible"])
        self.assertEqual(
            [a["id"] for a in call("addon_catalog", filter="demo")["addons"]], ["Demo"]
        )

        installed = call("addon_install", id="Demo")
        self.assertEqual(installed["method"], "zip")
        self.assertEqual(installed["path"], "Mod/Demo")
        self.assertEqual(installed["package"]["version"], "1.2.3")
        self.assertIn(
            {"kind": "python_dependency", "name": "numpy"}, installed["package"]["dependencies"]
        )
        self.assertEqual(installed["loaded"]["init"], "ok")
        self.assertTrue(getattr(FreeCAD, "__agentic_demo_loaded__", False))
        self.assertTrue(os.path.exists(os.path.join(self.root, "Mod", "Demo", "Init.py")))
        with self.assertRaises(RuntimeError):
            call("addon_install", id="Demo")  # already installed
        self.assertEqual(call("addon_install", id="Demo", force=True)["method"], "zip")

        listed = call("addon_installed")["addons"]
        self.assertEqual([a["id"] for a in listed], ["Demo"])
        self.assertEqual(listed[0]["readme"], "README.md")
        self.assertEqual(listed[0]["source"]["method"], "zip")
        files = call("addon_files", id="Demo")["files"]
        self.assertIn("parts/bolt.txt", [f["path"] for f in files])
        readme = call("addon_files", id="Demo", path="README.md")
        self.assertIn("Demo addon", readme["content"])
        with self.assertRaises(RuntimeError):
            call("addon_files", id="Demo", path="../../.freecad-project.json")

        removed = call("addon_remove", id="Demo")
        self.assertTrue(removed["removed"])
        self.assertIsNotNone(removed["note"])
        self.assertEqual(call("addon_installed")["addons"], [])
        kinds = [c["kind"] for c in call("changes_get")["changes"]]
        self.assertEqual(kinds.count("addon"), 3)

    def test_unsafe_archive_and_unknown_addon_are_refused(self):
        call("addon_registry_add", location=self.registry)
        with self.assertRaises(RuntimeError) as err:
            call("addon_install", id="Evil", method="zip")
        self.assertIn("unsafe path", str(err.exception))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "escaped.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "Mod", "Evil")))
        with self.assertRaises(RuntimeError):
            call("addon_install", id="NotThere")
        with self.assertRaises(RuntimeError):
            call("addon_install", id="../escape")

    def test_user_registry_scope(self):
        call("addon_registry_add", location=self.registry, scope="user")
        regs = call("addon_registry_list")["registries"]
        self.assertEqual([(r["location"], r["scope"]) for r in regs], [(self.registry, "user")])
        self.assertIn("Demo", [a["id"] for a in call("addon_catalog")["addons"]])

    def test_local_files_outside_the_project_are_refused(self):
        import agentic_addons

        outside = os.path.realpath(os.path.join(self.tmp.name, "outside"))
        os.makedirs(outside)
        registry = make_addon_registry(outside)
        link = os.path.join(self.root, "link.json")
        os.symlink(registry, link)
        for location in (
            registry,
            pathlib.Path(registry).as_uri(),
            "../outside/registry.json",
            link,
        ):
            with self.assertRaises(ValueError) as err:
                agentic_addons._local_path(location, self.root)
            self.assertIn("outside the project folder", str(err.exception))
        for location in (self.registry, pathlib.Path(self.registry).as_uri(), "registry.json"):
            self.assertEqual(agentic_addons._local_path(location, self.root), self.registry)

        # A registry outside the project gives no catalog entries, only an error.
        call("addon_registry_add", location=registry)
        catalog = call("addon_catalog")
        self.assertEqual(catalog["addons"], [])
        self.assertIn("outside the project folder", catalog["registries"][0]["error"])

        # An archive outside the project, named by a registry inside it.
        inside = os.path.join(self.root, "inside.json")
        with open(inside, "w") as handle:
            json.dump(
                {
                    "Outside": [
                        {
                            "repository": "https://example.invalid/o",
                            "zip_url": pathlib.Path(os.path.join(outside, "demo.zip")).as_uri(),
                        }
                    ]
                },
                handle,
            )
        call("addon_registry_add", location=inside)
        with self.assertRaises(RuntimeError) as err:
            call("addon_install", id="Outside", method="zip")
        self.assertIn("outside the project folder", str(err.exception))
        self.assertFalse(os.path.exists(os.path.join(self.root, "Mod", "Outside")))

    def test_downloads_are_https_only(self):
        import urllib.request

        import agentic_addons
        import agentic_docs

        # The first URL, for the addon and the documentation downloads.
        for url in (
            "http://example.invalid/a.zip",
            "file:///etc/hostname",
            "ftp://example.invalid/a",
        ):
            with self.assertRaises(ValueError) as err:
                agentic_addons._fetch(url)
            self.assertIn("refusing to download", str(err.exception))
            with self.assertRaises(ValueError) as err:
                agentic_docs._fetch(url, 1024)
            self.assertIn("refusing to download", str(err.exception))

        # Every redirect: https goes on, anything else is refused.
        handler = agentic_addons._HttpsOnlyRedirects()
        request = urllib.request.Request("https://example.invalid/a.zip")
        followed = handler.redirect_request(
            request, None, 302, "Found", {}, "https://example.invalid/b.zip"
        )
        self.assertEqual(followed.full_url, "https://example.invalid/b.zip")
        for target in ("http://example.invalid/b.zip", "file:///etc/hostname"):
            with self.assertRaises(ValueError) as err:
                handler.redirect_request(request, None, 302, "Found", {}, target)
            self.assertIn("refusing to download", str(err.exception))

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_git_clones_over_https_only(self):
        import agentic_addons

        destination = os.path.join(self.tmp.name, "clone")
        for repository in (
            pathlib.Path(self.root).as_uri(),
            "http://example.invalid/a.git",
            self.root,
        ):
            with self.assertRaises(ValueError) as err:
                agentic_addons._git_clone(repository, None, destination)
            self.assertIn("https only", str(err.exception))
        self.assertFalse(os.path.exists(destination))


class DocToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        previous = os.environ.get("AGENTIC_FREECAD_DOCS_CACHE")
        os.environ["AGENTIC_FREECAD_DOCS_CACHE"] = os.path.join(self.tmp.name, "wiki")
        self.addCleanup(self.restore_env, previous)
        os.makedirs(os.environ["AGENTIC_FREECAD_DOCS_CACHE"])
        with open(
            os.path.join(os.environ["AGENTIC_FREECAD_DOCS_CACHE"], "Agentic_Test_Page.md"), "w"
        ) as handle:
            handle.write(
                "# Agentic test page\nA zorblax is how a [Part Box](Part_Box) gets its corners.\n"
            )

    @staticmethod
    def restore_env(previous):
        if previous is None:
            os.environ.pop("AGENTIC_FREECAD_DOCS_CACHE", None)
        else:
            os.environ["AGENTIC_FREECAD_DOCS_CACHE"] = previous

    def test_api_lookup(self):
        shape = call("docs_api", name="Part.Shape")
        self.assertEqual(shape["kind"], "class")
        names = [m["name"] for m in shape["members"]]
        self.assertIn("makeFillet", names)
        fillet = call("docs_api", name="Part.Shape.makeFillet")
        self.assertEqual(fillet["owner"], "Part.Shape")
        self.assertGreaterEqual(len(fillet["signatures"]), 2)
        self.assertEqual(call("docs_api", name="TopoShape")["name"], "Part.Shape")
        self.assertEqual(call("docs_api", name="FreeCAD.newDocument")["kind"], "function")
        self.assertEqual(call("docs_api", name="FreeCAD.Vector")["name"], "FreeCAD.Base.Vector")
        self.assertEqual(call("docs_api", name="App.Vector.cross")["owner"], "FreeCAD.Base.Vector")
        with self.assertRaises(RuntimeError) as err:
            call("docs_api", name="Part.NoSuchThing")
        self.assertIn("candidates", str(err.exception))

    def test_search_api_and_wiki(self):
        hits = call("docs_search", query="fillet", sources=["api"])["results"]
        self.assertTrue(any(h["id"] == "Part.Shape.makeFillet" for h in hits))
        wiki = call("docs_search", query="zorblax corners")
        self.assertEqual(wiki["results"][0]["id"], "Agentic_Test_Page")
        self.assertIn("zorblax", wiki["results"][0]["snippet"])
        self.assertEqual(call("docs_search", query="zorblax nothingelse")["results"], [])
        notes = " ".join(call("docs_search", query="box")["notes"])
        if FreeCAD.GuiUp:
            self.assertNotIn("GUI commands are not searched", notes)
        else:
            self.assertIn("GUI commands are not searched", notes)
        with self.assertRaises(RuntimeError):
            call("docs_search", query="!")

    def test_cached_page_status_and_resources(self):
        page = call("docs_page", page="Agentic_Test_Page")
        self.assertFalse(page["fetched"])
        self.assertIn("zorblax", page["content"])
        self.assertEqual(page["links"], ["Part_Box"])
        with self.assertRaises(RuntimeError):
            call("docs_page", page="../../etc/passwd")
        status = call("docs_status")
        self.assertEqual(status["wiki"]["pages"], 1)
        self.assertGreater(status["api"]["classes"], 200)
        if FreeCAD.GuiUp:
            self.assertIsNotNone(status["commands"])
        else:
            self.assertIsNone(status["commands"])

        templates = rpc("resources/templates/list")["result"]["resourceTemplates"]
        self.assertEqual(
            sorted(t["uriTemplate"] for t in templates),
            ["agentic://docs/api/{name}", "agentic://wiki/{page}"],
        )
        read = rpc("resources/read", {"uri": "agentic://wiki/Agentic_Test_Page"})["result"][
            "contents"
        ][0]
        self.assertEqual(read["mimeType"], "text/markdown")
        self.assertIn("zorblax", read["text"])
        api = json.loads(
            rpc("resources/read", {"uri": "agentic://docs/api/FreeCAD.Vector"})["result"][
                "contents"
            ][0]["text"]
        )
        self.assertEqual(api["kind"], "class")
        prompt = rpc("prompts/get", {"name": "freecad-object-model"})["result"]
        self.assertIn("recompute", prompt["messages"][0]["content"]["text"])

    def test_project_resources(self):
        root = os.path.realpath(os.path.join(self.tmp.name, "p"))
        call("project_open", path=root, create=True)
        call("file_write", path="a.txt", content="x")
        changes = json.loads(
            rpc("resources/read", {"uri": "agentic://project/changes"})["result"]["contents"][0][
                "text"
            ]
        )
        self.assertEqual(changes[-1]["summary"].split(" ")[0], "created")
        log = json.loads(
            rpc("resources/read", {"uri": "agentic://project/log"})["result"]["contents"][0]["text"]
        )
        self.assertIsInstance(log, list)

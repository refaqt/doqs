"""Tests for validate_assembly.py and cad_assembly.py.

Most tests need no FreeCAD. The class ``TestWithFreeCAD`` builds a small
stage assembly with FreeCADCmd, with and without the two faults of
refaqt/aqtuator#268, and runs the real check on it. It is skipped when no
FreeCADCmd is found. ``TestWithFreeCADWindow`` also starts a FreeCAD window;
it runs only when ``DOQS_FREECAD_GUI`` names the window binary, because a
window needs a screen (set ``QT_QPA_PLATFORM=offscreen`` on a server).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

_REPO = Path(__file__).resolve().parent.parent
_SCRIPTS = _REPO / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import freecad_rules  # noqa: E402
import validate_assembly  # noqa: E402
from cad_rules import GROUND, joints_closing_loops  # noqa: E402

BUILD_STAGE = Path(__file__).resolve().parent / "freecad_fixtures" / "build_stage.py"
FREECADCMD = freecad_rules.find_freecad(gui=False)
FREECAD_GUI = os.environ.get("DOQS_FREECAD_GUI")


def _document(path: Path, objects, links=None):
    """A minimal .FCStd: ``objects`` is ``[(name, type)]``, ``links`` is ``{name: file}``."""
    links = links or {}
    listed = "".join(f'<Object type="{t}" name="{n}"/>' for n, t in objects)
    data = "".join(
        f'<Object name="{n}"><Properties>'
        + (f'<Property name="LinkedObject" type="App::PropertyXLink"><XLink file="{links[n]}" '
           'stamp="" name="Part"/></Property>' if n in links else "")
        + "</Properties></Object>"
        for n, _ in objects)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Document.xml", f"<Document><Objects>{listed}</Objects>"
                                         f"<ObjectData>{data}</ObjectData></Document>")


class TestLoops(unittest.TestCase):
    """One body that moves gets exactly one motion joint."""

    def stage(self, sliders: int) -> list[tuple[str, str, str]]:
        edges = [("Grounded", "base", GROUND), ("Fixed_rail_0", "base", "rail_0"),
                 ("Fixed_rail_1", "base", "rail_1")]
        for n, (rail, block) in enumerate([("rail_0", "b00"), ("rail_0", "b01"),
                                           ("rail_1", "b10"), ("rail_1", "b11")]):
            if n < sliders:
                edges.append((f"Slider_{block}", rail, block))
            edges.append((f"Fixed_{block}", "carriage", block))
        return edges

    def test_four_sliders_on_one_carriage_close_three_loops(self):
        self.assertEqual(joints_closing_loops(self.stage(4)),
                         ["Fixed_b01", "Fixed_b10", "Fixed_b11"])

    def test_one_slider_closes_no_loop(self):
        self.assertEqual(joints_closing_loops(self.stage(1)), [])

    def test_two_grounded_parts_joined_close_a_loop(self):
        edges = [("G1", "a", GROUND), ("G2", "b", GROUND), ("Fixed", "a", "b")]
        self.assertEqual(joints_closing_loops(edges), ["Fixed"])


class TestFindings(unittest.TestCase):
    """How a result from FreeCAD becomes FAIL and WARN lines."""

    def fresh(self, **entry) -> dict:
        base = {"assembly": "stage", "joints": 9, "unresolved": [], "loops": [], "solve": 0,
                "redundant": None, "conflicting": None, "note": "", "error": ""}
        return {"file": "x", "partial": entry.pop("partial", []), "error": "",
                "assemblies": [{**base, **entry}]}

    def test_a_clean_assembly_passes(self):
        fails, warns, summary = validate_assembly.findings("a.FCStd", self.fresh(), None, "no window")
        self.assertEqual((fails, warns), ([], []))
        self.assertIn("9 joints resolve in a fresh session and solve", summary)

    def test_an_unresolved_reference_names_the_partly_loaded_part(self):
        fresh = self.fresh(unresolved=[["Fixed_bolt", "Reference1", "Frame020.XY_Plane022."]],
                           partial=["base.FCStd"])
        fails, _, _ = validate_assembly.findings("a.FCStd", fresh, None, "no window")
        self.assertEqual(fails, [
            "a.FCStd: joint 'Fixed_bolt' Reference1 does not resolve: Frame020.XY_Plane022. "
            "(base.FCStd loaded partly: an object outside the linked Part is not loaded)"])

    def test_a_failed_solve_fails(self):
        fails, _, _ = validate_assembly.findings("a.FCStd", self.fresh(solve=-1), None, "")
        self.assertEqual(fails, ["a.FCStd: assembly 'stage' does not solve: solve() returned -1"])

    def test_without_a_window_loops_are_warnings(self):
        fails, warns, _ = validate_assembly.findings(
            "a.FCStd", self.fresh(loops=["Slider_1"]), None, "no FreeCAD window answers")
        self.assertEqual(fails, [])
        self.assertEqual(len(warns), 1)
        self.assertIn("joint 'Slider_1' closes a loop", warns[0])
        self.assertIn("no FreeCAD window answers", warns[0])

    def test_the_window_list_fails_and_replaces_the_loop_warnings(self):
        window = {"assemblies": [{"assembly": "stage", "redundant": ["Slider_1", "Slider_2"],
                                  "conflicting": []}]}
        fails, warns, _ = validate_assembly.findings(
            "a.FCStd", self.fresh(loops=["Slider_1"]), window, "")
        self.assertEqual(fails, ["a.FCStd: FreeCAD marks these joints as redundant: Slider_1, Slider_2"])
        self.assertEqual(warns, [])


class TestDiscovery(unittest.TestCase):
    def setUp(self):
        self._tmp = Path(tempfile.mkdtemp(prefix="doqs-asm-"))
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)
        self.cad = self._tmp / "modules" / "stage" / "cad"
        self.assembly = self.cad / "assemblies" / "stage" / "stage.FCStd"
        _document(self.assembly, [("Assembly", "Assembly::AssemblyObject"), ("base", "App::Link"),
                                  ("rail", "App::Link")],
                  links={"base": "../../parts/base/base.FCStd", "rail": "../../parts/rail/rail.FCStd"})
        _document(self.cad / "parts" / "base" / "base.FCStd", [("Part", "App::Part")])

    def test_only_documents_with_an_assembly_are_found(self):
        self.assertEqual(validate_assembly.assemblies(self._tmp), [self.assembly])

    def test_missing_and_placeholder_links_are_named(self):
        missing, placeholders = validate_assembly.linked_files(self.assembly)
        self.assertEqual(missing, [(self.cad / "parts" / "rail" / "rail.FCStd").resolve()])
        rail = self.cad / "parts" / "rail" / "rail.FCStd"
        rail.parent.mkdir(parents=True)
        rail.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 1\n")
        missing, placeholders = validate_assembly.linked_files(self.assembly)
        self.assertEqual((missing, placeholders), ([], [rail.resolve()]))

    def test_without_freecadcmd_the_check_fails(self):
        out = io.StringIO()
        with mock.patch.object(freecad_rules, "find_freecad", return_value=None), \
                contextlib.redirect_stdout(out):
            code = validate_assembly.main(["--root", str(self._tmp)])
        self.assertEqual(code, 1)
        self.assertIn("FreeCADCmd was not found", out.getvalue())

    def test_a_missing_linked_file_fails_before_freecad_starts(self):
        out = io.StringIO()
        with mock.patch.object(freecad_rules, "find_freecad", return_value="/bin/true"), \
                mock.patch.object(validate_assembly, "run_fresh") as fresh, \
                contextlib.redirect_stdout(out):
            code = validate_assembly.main(["--root", str(self._tmp), "--window", "never"])
        self.assertEqual(code, 1)
        fresh.assert_not_called()
        self.assertIn("links to files that are missing", out.getvalue())


def _build_stage(folder: Path, faults: str) -> Path:
    env = {**os.environ, "DOQS_STAGE_OUT": str(folder), "DOQS_STAGE_FAULTS": faults}
    done = subprocess.run([FREECADCMD, str(BUILD_STAGE)], env=env, capture_output=True,
                          text=True, timeout=300)
    assembly = folder / "assemblies" / "stage" / "stage.FCStd"
    if "DOQS_STAGE_BUILT" not in done.stdout or not assembly.is_file():
        raise RuntimeError(f"the stage was not built: {done.stdout[-500:]} {done.stderr[-500:]}")
    return assembly


class _Stages(unittest.TestCase):
    """Three stages, built once: clean, a frame outside the Part, four sliders."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = Path(tempfile.mkdtemp(prefix="doqs-stage-"))
        cls.stages = {name: _build_stage(cls._tmp / name, faults)
                      for name, faults in (("clean", ""), ("frame", "frame"), ("sliders", "sliders"))}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def check(self, name: str, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = validate_assembly.main(["--root", str(self._tmp / name),
                                           "--file", str(self.stages[name]), *args])
        return code, out.getvalue()


@unittest.skipIf(FREECADCMD is None, "FreeCADCmd is not installed")
class TestWithFreeCAD(_Stages):
    """The real check, in a fresh FreeCADCmd session, without a window."""

    def test_the_clean_stage_passes(self):
        code, out = self.check("clean", "--window", "never")
        self.assertEqual(code, 0, out)
        self.assertIn("ok    assemblies/stage/stage.FCStd: 9 joints resolve", out)
        self.assertNotIn("WARN", out)

    def test_a_frame_outside_the_part_fails(self):
        code, out = self.check("frame", "--window", "never")
        self.assertEqual(code, 1, out)
        self.assertIn("joint 'Fixed_bolt' Reference1 does not resolve", out)
        self.assertIn("base.FCStd loaded partly", out)

    def test_four_sliders_warn_without_a_window(self):
        # The solve returns 0 here, like it did on the real stage.
        code, out = self.check("sliders", "--window", "never")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("closes a loop"), 3, out)

    def test_nothing_is_saved_and_no_part_moves(self):
        before = {p: p.read_bytes() for p in (self._tmp / "sliders").rglob("*.FCStd")}
        self.check("sliders", "--window", "never")
        after = {p: p.read_bytes() for p in (self._tmp / "sliders").rglob("*.FCStd")}
        self.assertEqual(before, after)


@unittest.skipIf(FREECADCMD is None or not FREECAD_GUI, "set DOQS_FREECAD_GUI to the FreeCAD window binary")
class TestWithFreeCADWindow(_Stages):
    """The window's own list of redundant joints, in a window started for the job."""

    def test_the_clean_stage_has_no_redundant_joints(self):
        code, out = self.check("clean", "--window", "start", "--freecad", FREECAD_GUI)
        self.assertEqual(code, 0, out)
        self.assertIn("none redundant (FreeCAD window)", out)

    def test_four_sliders_fail_in_the_window(self):
        code, out = self.check("sliders", "--window", "start", "--freecad", FREECAD_GUI)
        self.assertEqual(code, 1, out)
        self.assertIn("FreeCAD marks these joints as redundant:", out)
        for joint in ("Slider_0_1", "Slider_1_0", "Slider_1_1"):
            self.assertIn(joint, out)
        self.assertNotIn("closes a loop", out)

    def test_the_persons_window_is_left_as_it_was(self):
        # Like the open window of a person: the assembly and the base are
        # open, another document is active and something is selected.
        assembly = self.stages["sliders"]
        base = self._tmp / "sliders" / "parts" / "base" / "base.FCStd"
        body = f"""
import json
import FreeCADGui as Gui
import cad_assembly
asm = FreeCAD.openDocument({str(assembly)!r})
FreeCAD.openDocument({str(base)!r})
other = FreeCAD.newDocument("scratch")
FreeCAD.setActiveDocument("scratch")
Gui.Selection.addSelection("base", "Box")
links = [o for o in asm.Objects if o.TypeId == "App::Link"]
before = [str(o.Placement) for o in links]
result = cad_assembly.check({str(assembly)!r}, window=True)
print("DOQS_STATE=" + json.dumps({{
    "redundant": result["assemblies"][0]["redundant"],
    "already_open": result["already_open"],
    "open": sorted(FreeCAD.listDocuments()),
    "active": FreeCAD.ActiveDocument.Name,
    "selected": [o.Name for o in Gui.Selection.getSelection("base")],
    "moved": [str(o.Placement) for o in links] != before,
    "in_edit": Gui.getDocument(asm.Name).getInEdit() is not None,
}}))
"""
        macro = freecad_rules.render_macro(_SCRIPTS, body, close_gui=True)
        result = freecad_rules.run_macro(macro, mode="gui", freecad=FREECAD_GUI, timeout=300)
        line = next((l for l in result.output.splitlines() if l.startswith("DOQS_STATE=")), None)
        self.assertIsNotNone(line, result.output[-2000:])
        state = json.loads(line.split("=", 1)[1])
        self.assertTrue(state["redundant"])
        self.assertTrue(state["already_open"])
        self.assertIn("base", state["open"])
        self.assertIn("stage", state["open"])
        self.assertEqual(state["active"], "scratch")
        self.assertEqual(state["selected"], ["Box"])
        self.assertFalse(state["moved"])
        self.assertFalse(state["in_edit"])


if __name__ == "__main__":
    unittest.main()

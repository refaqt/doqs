"""Tests for `doqs sim`: cases that are re-run, not rebuilt."""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_SCRIPTS = _REPO / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import simulation  # noqa: E402
import validate_simulation  # noqa: E402

PARAMS = textwrap.dedent("""\
    alias,value,unit,basis,source,description
    beam_length,200,mm,design,test,Length
    beam_width,20,mm,design,test,Width
    beam_height,10,mm,design,test,Height
    tip_load,60,N,requirement,X::Load,Load
    """)

#: A closed-form study, so the tests need no solver.
RUN_PY = textwrap.dedent("""\
    import json, os
    from pathlib import Path
    inputs = json.loads(Path(os.environ["DOQS_INPUTS"]).read_text())
    p = {k: float(v["value"]) for k, v in inputs["params"].items()}
    i = p["beam_width"] * p["beam_height"] ** 3 / 12
    d = p["tip_load"] * p["beam_length"] ** 3 / (3 * 210000 * i)
    Path(os.environ["DOQS_RESULTS_DIR"], "outputs.json").write_text(json.dumps(
        {"values": {"max_deflection_mm": d, "stage": os.environ["DOQS_STAGE"]}}))
    """)

CASE_TOML = textwrap.dedent("""\
    schema   = "doqs-simulation-case-v1"
    question = "Does the beam bend less than its limit?"
    verifies = ["BeamStiffness"]
    [inputs]
    params = ["beam_length", "beam_width", "beam_height", "tip_load"]
    files  = ["cad/exports/beam.step"]
    [[criterion]]
    name  = "Tip deflection"
    value = "max_deflection_mm"
    max   = 0.5
    requirement = "BeamStiffness"
    """)


def _write(path: Path, text: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def _quiet(fn, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = fn(*args, **kwargs)
    return code, out.getvalue()


class SimulationTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.module = self.root / "modules" / "beam"
        _write(self.module / "okh.toml", 'name = "beam"\n')
        _write(self.module / "cad" / "params" / "default.csv", PARAMS)
        _write(self.module / "cad" / "exports" / "beam.step", "ISO-10303-21;\nEND-ISO-10303-21;\n")
        self.case_dir = self.module / "simulation" / "cases" / "tip-deflection"
        _write(self.case_dir / "case.toml", CASE_TOML)
        _write(self.case_dir / "run.py", RUN_PY)

    def sim(self, *args):
        return _quiet(simulation.main, ["--root", str(self.root), *args])

    def case(self):
        return simulation.find_case(self.root, "modules/beam/tip-deflection")

    def test_run_records_inputs_and_verdicts(self):
        code, out = self.sim("run", "modules/beam/tip-deflection")
        self.assertEqual(code, 0, out)
        record = json.loads((self.module / "simulation/results/tip-deflection/run.json").read_text())
        self.assertEqual(record["inputs"]["params"]["tip_load"]["value"], "60")
        self.assertIn("cad/exports/beam.step", record["inputs"]["files"])
        self.assertTrue(record["verdicts"][0]["pass"])
        self.assertEqual(simulation.status(self.case())[0], simulation.CURRENT)

    def test_changed_parameter_makes_the_case_stale_and_rerun_fixes_it(self):
        self.sim("run", "modules/beam/tip-deflection")
        csv = self.module / "cad/params/default.csv"
        csv.write_text(PARAMS.replace("tip_load,60", "tip_load,50"))
        word, detail = simulation.status(self.case())
        self.assertEqual(word, simulation.STALE)
        self.assertIn("parameter tip_load", detail)
        code, out = self.sim("run", "--stale")
        self.assertEqual(code, 0, out)
        self.assertEqual(simulation.status(self.case())[0], simulation.CURRENT)

    def test_changed_input_file_and_run_py_are_named(self):
        self.sim("run", "modules/beam/tip-deflection")
        _write(self.module / "cad/exports/beam.step", "ISO-10303-21;\n/* new */\nEND-ISO-10303-21;\n")
        (self.case_dir / "run.py").write_text(RUN_PY + "\n# changed\n")
        detail = simulation.status(self.case())[1]
        self.assertIn("input file cad/exports/beam.step", detail)
        self.assertIn("case file run.py", detail)

    def test_crlf_checkout_is_not_a_change(self):
        self.sim("run", "modules/beam/tip-deflection")
        toml = self.case_dir / "case.toml"
        toml.write_bytes(toml.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(simulation.status(self.case())[0], simulation.CURRENT)

    def test_lfs_placeholder_hashes_as_its_real_content(self):
        step = self.module / "cad/exports/beam.step"
        real = simulation.sha256_file(step)
        self.sim("run", "modules/beam/tip-deflection")
        step.write_text("version https://git-lfs.github.com/spec/v1\n"
                        f"oid sha256:{real}\nsize 36\n")
        self.assertEqual(simulation.status(self.case())[0], simulation.CURRENT)

    def test_failed_criterion_exits_1_and_is_reported(self):
        (self.case_dir / "case.toml").write_text(CASE_TOML.replace("max   = 0.5", "max   = 0.1"))
        code, out = self.sim("run", "modules/beam/tip-deflection")
        self.assertEqual(code, 1, out)
        self.assertIn("fails: Tip deflection", simulation.status(self.case())[1])

    def test_stage_reaches_run_py(self):
        self.sim("run", "modules/beam/tip-deflection", "--stage", "post")
        record = json.loads((self.module / "simulation/results/tip-deflection/run.json").read_text())
        self.assertEqual(record["values"]["stage"], "post")
        self.assertEqual(record["stage"], "post")

    def test_summary_keeps_human_text(self):
        self.sim("run", "modules/beam/tip-deflection")
        summary = self.module / "simulation/results/tip-deflection/summary.md"
        summary.write_text(summary.read_text().replace("What the numbers mean.", "OUR NOTE."))
        self.sim("run", "modules/beam/tip-deflection")
        text = summary.read_text()
        self.assertIn("OUR NOTE.", text)
        self.assertEqual(text.count(simulation.SUMMARY_START), 1)
        self.assertIn("| tip_load | 60 | N |", text)

    def test_run_py_without_outputs_is_an_error(self):
        (self.case_dir / "run.py").write_text("pass\n")
        code, out = self.sim("run", "modules/beam/tip-deflection")
        self.assertEqual(code, 2)
        self.assertIn("outputs.json", out)

    def test_unknown_parameter_is_broken(self):
        (self.case_dir / "case.toml").write_text(CASE_TOML.replace('"tip_load"]', '"tip_load", "nope"]'))
        word, detail = simulation.status(self.case())
        self.assertEqual(word, simulation.BROKEN)
        self.assertIn("nope", detail)

    def test_new_refuses_an_existing_case(self):
        code, out = self.sim("new", "modules/beam", "tip-deflection")
        self.assertEqual(code, 2)
        self.assertIn("Do not build it again", out)

    def test_new_seeds_both_tools(self):
        for tool, marker in (("python", "def solve"), ("freecad-fem", "ObjectsFem")):
            code, out = self.sim("new", "modules/beam", f"seed-{tool}", "--tool", tool)
            self.assertEqual(code, 0, out)
            case_dir = self.module / "simulation/cases" / f"seed-{tool}"
            self.assertIn(marker, (case_dir / "run.py").read_text())
            simulation.load_case(simulation.find_case(self.root, f"seed-{tool}"))
        self.assertTrue((self.module / "simulation/.gitignore").is_file())
        self.assertTrue((self.module / "simulation/README.md").is_file())

    def test_list_names_a_folder_without_case_toml(self):
        (self.module / "simulation/cases/old-study").mkdir(parents=True)
        code, out = self.sim("list")
        self.assertEqual(code, 0)
        self.assertIn("old-study: no case.toml", out)
        self.assertIn("never run", out)

    def test_validator_warns_by_default_and_fails_when_strict(self):
        code, out = _quiet(validate_simulation.main, ["--root", str(self.root)])
        self.assertEqual(code, 0)
        self.assertIn("WARN", out)
        code, out = _quiet(validate_simulation.main, ["--root", str(self.root), "--strict-simulation"])
        self.assertEqual(code, 1)
        self.sim("run", "modules/beam/tip-deflection")
        code, out = _quiet(validate_simulation.main, ["--root", str(self.root), "--strict-simulation"])
        self.assertEqual(code, 0, out)
        self.assertIn("1 cases, all current", out)

    def test_empty_repository_says_it_checked_nothing(self):
        empty = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, empty, ignore_errors=True)
        code, out = _quiet(simulation.main, ["--root", str(empty), "list"])
        self.assertEqual(code, 0)
        self.assertIn("0 checked", out)


@unittest.skipUnless(shutil.which("freecadcmd") or shutil.which("FreeCADCmd"),
                     "FreeCAD is not installed: the FEM seed is untested here")
class FreecadFemSeedTest(unittest.TestCase):
    """A real headless FreeCAD run of the FEM seed: Gmsh mesh, CalculiX solve."""

    def test_fem_seed_matches_the_hand_formula(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        module = root / "modules" / "beam"
        _write(module / "cad" / "params" / "default.csv", PARAMS)
        code, out = _quiet(simulation.main, ["--root", str(root), "new", "modules/beam", "tip", "--tool", "freecad-fem"])
        self.assertEqual(code, 0, out)
        toml = module / "simulation/cases/tip/case.toml"
        if not shutil.which("freecadcmd"):
            toml.write_text(toml.read_text().replace('"freecadcmd"', '"FreeCADCmd"'))
        code, out = _quiet(simulation.main, ["--root", str(root), "run", "modules/beam/tip"])
        self.assertIn(code, (0, 1), out)
        values = json.loads((module / "simulation/results/tip/run.json").read_text())["values"]
        self.assertAlmostEqual(values["fea_to_hand_ratio"], 1.0, delta=0.05)


if __name__ == "__main__":
    unittest.main()

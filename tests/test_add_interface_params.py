"""`add-interface --attribute name=alias` reads the value from the parameters."""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_SCRIPTS = _REPO / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import add_interface  # noqa: E402
import install_module  # noqa: E402
import naming_rules  # noqa: E402
import use_part  # noqa: E402
import validate_interfaces  # noqa: E402

_MACHINE = _REPO / "tests" / "fixtures" / "variant-machine"

PARAMS = (
    "alias,value,unit,basis,source,description\n"
    "guide_rail_hole_pitch,60,mm,catalogue,stoq:hiwin/hgr-rail p.12,Hole pitch of the rail\n"
    "guide_rail_bolt_count,=2 * 4,,,,Bolts per rail\n"
    "guide_rail_note,wide,,design,a reason,Not a number\n"
)


class TestParamAttributes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="doqs-ifparam-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "machine"
        shutil.copytree(_MACHINE, self.root)
        naming_rules.forget_library_roots()
        self.addCleanup(naming_rules.forget_library_roots)
        install_module.install_module(self.root, "compact-stage")
        self.module = Path("modules/compact-stage")
        install_module.install_part(self.root, self.module, "base", no_cad=True)
        use_part.use_part(self.root, self.module, "stoq:hiwin/hgr-rail#HGR20R500", usages=["referenceRail"],
                          job="GuideRail")
        self.params = self.root / self.module / "cad" / "params" / "default.csv"
        self.params.parent.mkdir(parents=True, exist_ok=True)
        self.params.write_text(PARAMS, encoding="utf-8")

    def add(self, *attributes):
        return add_interface.add_interface(self.root, self.module, "RailMount", "base.referenceRailMount",
                                           "referenceRail.baseMount", frames=False, attributes=list(attributes))

    def sysml(self) -> str:
        return "".join(p.read_text(encoding="utf-8")
                       for p in sorted((self.root / self.module).rglob("architecture/*.sysml")))

    def test_alias_becomes_a_typed_attribute_with_its_source(self):
        report = self.add("holePitch=guide_rail_hole_pitch", "boltCount=guide_rail_bolt_count")
        self.assertTrue(report.ok, report.errors)
        text = self.sysml()
        self.assertIn("attribute holePitch : LengthValue = 60 [mm]; // param guide_rail_hole_pitch "
                      "(catalogue, stoq:hiwin/hgr-rail p.12)", text)
        # A formula is resolved; a value without a unit is a Real.
        self.assertIn("attribute boltCount : Real = 8; // param guide_rail_bolt_count", text)

    def test_typed_form_still_works(self):
        report = self.add("holePitch : LengthValue = 60 [mm]")
        self.assertTrue(report.ok, report.errors)
        self.assertIn("attribute holePitch : LengthValue = 60 [mm];", self.sysml())

    def test_unknown_alias_or_text_value_fails_and_writes_nothing(self):
        before = self.sysml()
        report = self.add("holePitch=guide_rail_hole_pich")
        self.assertFalse(report.ok)
        self.assertIn("no parameter 'guide_rail_hole_pich'", " ".join(report.errors))
        self.assertIn("default.csv", " ".join(report.errors))
        report = self.add("note=guide_rail_note")
        self.assertFalse(report.ok)
        self.assertIn("is not a number", " ".join(report.errors))
        self.assertEqual(self.sysml(), before)

    def test_gate_warns_when_the_parameter_changes(self):
        self.assertTrue(self.add("holePitch=guide_rail_hole_pitch").ok)
        module_dir = self.root / self.module

        def param_findings():
            found = []
            for path in [module_dir, *sorted(p.parent for p in module_dir.rglob("modules/*/okh.toml"))]:
                found += [f for f in validate_interfaces.check_module(self.root, path) if "param" in f]
            return found

        self.assertEqual(param_findings(), [])
        self.params.write_text(PARAMS.replace("guide_rail_hole_pitch,60,", "guide_rail_hole_pitch,40,"),
                               encoding="utf-8")
        findings = param_findings()
        self.assertEqual(len(findings), 1, findings)
        self.assertIn("is 60 [mm], but param guide_rail_hole_pitch is now 40 [mm]", findings[0])


if __name__ == "__main__":
    unittest.main()

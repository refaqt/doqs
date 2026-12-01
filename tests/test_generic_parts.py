"""Tests for generic parts, brand realisations and configurations.

A job (a guide, an encoder) gets a generic part. Each approved brand fills it
as a realisation, and a configuration picks one realisation per role. The
checks warn when a generic part names a brand, and when a sketch types a
catalogue value. See docs/requirements-to-cad.md.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_SCRIPTS = _REPO / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import install_module  # noqa: E402
import naming_rules  # noqa: E402
import parametric_rules  # noqa: E402
import sysml_rules  # noqa: E402
import use_part  # noqa: E402
import validate_interfaces  # noqa: E402
from param_rules import ParamError, resolve_configuration  # noqa: E402
from validate_okh import validate  # noqa: E402
from validate_variants import check_all  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_roles import write_document  # noqa: E402

_MACHINE = _REPO / "tests" / "fixtures" / "variant-machine"
HIWIN = "hiwin/hgr-rail#HGR20R500"
THK = "thk/shs-rail#SHS20R500"

GENERIC_TEXT = """package P {
    abstract part def LinearGuide {
        doc /* Guides the carriage. */
        port blockMount : ~BlockMount_v1;
    }
    part def Stage {
        variation part guide : LinearGuide {
            variant part hiwin : HiwinGuide;
            variant part thk : ThkGuide;
        }
    }
    part stageHiwin : Stage {
        part :>> guide = guide::hiwin;
    }
}
"""


class TestSysml(unittest.TestCase):
    def test_abstract_specialisation_and_variants_are_read(self):
        text = GENERIC_TEXT.replace("}\n}\n", "}\n    part def HiwinGuide :> LinearGuide;\n}\n", 1)
        root = sysml_rules.parse(text)
        parts = {p["name"]: p for p in sysml_rules.parts(root)}
        self.assertTrue(parts["LinearGuide"]["abstract"])
        self.assertFalse(parts["Stage"]["abstract"])
        self.assertEqual(parts["HiwinGuide"]["specialises"], "LinearGuide")
        usage = parts["Stage"]["usages"][0]
        self.assertTrue(usage["variation"])
        self.assertEqual([v["name"] for v in usage["variants"]], ["hiwin", "thk"])

    def test_round_trip_is_unchanged(self):
        root = sysml_rules.parse(GENERIC_TEXT)
        self.assertEqual(root.text if root.text else GENERIC_TEXT, GENERIC_TEXT)

    def test_add_part_def_writes_abstract_and_specialises(self):
        text = "package P {\n}\n"
        text = sysml_rules.add_part_def(text, "P", "LinearGuide", doc="The job.", abstract=True)
        text = sysml_rules.add_part_def(text, "P", "HiwinGuide", specialises="LinearGuide")
        self.assertIn("abstract part def LinearGuide {", text)
        self.assertIn("part def HiwinGuide :> LinearGuide {", text)
        self.assertEqual(sysml_rules.add_part_def(text, "P", "HiwinGuide", specialises="LinearGuide"), text)


class _Machine(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="doqs-generic-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "machine"
        shutil.copytree(_MACHINE, self.root)
        naming_rules.forget_library_roots()
        self.addCleanup(naming_rules.forget_library_roots)
        install_module.install_module(self.root, "compact-stage", name="Compact Stage")
        self.module = Path("modules/compact-stage")
        self.stage = self.root / self.module

    def errors(self) -> list[str]:
        return [f.message for f in check_all(self.root)[0]]


class TestUsePartWithJob(_Machine):
    def test_the_job_is_generic_and_the_brand_is_a_realisation(self):
        report = use_part.use_part(self.root, self.module, f"stoq:{HIWIN}", job="GuideRail",
                                   usages=["referenceRail"])
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.warnings, [])
        arch = sysml_rules.parse((self.stage / "architecture" / "compact-stage.sysml").read_text(encoding="utf-8"))
        job = sysml_rules.find(arch, "CompactStage::GuideRail")
        self.assertIn("abstract", job.modifiers)
        self.assertNotIn("hiwin", (job.doc or "").lower())
        self.assertEqual(sysml_rules.find(arch, "CompactStage::CompactStage.referenceRail").type_name, "GuideRail")
        real = sysml_rules.parse((self.stage / "architecture" / "realisations.sysml").read_text(encoding="utf-8"))
        brand = sysml_rules.find(real, "CompactStageRealisations::HiwinHgrRail")
        self.assertEqual(brand.specialises, "GuideRail")
        okh = (self.stage / "okh.toml").read_text(encoding="utf-8")
        self.assertIn('sysml = "HiwinHgrRail"', okh)
        findings = validate_interfaces.check_module(self.root, self.stage)
        self.assertEqual([f for f in findings if "brand" in f], [], findings)

    def test_without_a_job_it_warns_and_the_gate_names_the_fix(self):
        report = use_part.use_part(self.root, self.module, f"stoq:{HIWIN}")
        self.assertTrue(report.ok, report.errors)
        self.assertTrue(any("--job" in w for w in report.warnings), report.warnings)
        findings = validate_interfaces.check_module(self.root, self.stage)
        self.assertTrue(any("HgrRail describes one brand's part (hiwin)" in f for f in findings), findings)


class TestBrandInGenericPart(_Machine):
    def write(self, text: str) -> None:
        (self.stage / "architecture" / "compact-stage.sysml").write_text(text, encoding="utf-8")

    def test_a_generic_part_that_names_a_brand_is_reported(self):
        self.write("package CompactStage {\n    abstract part def GuideRail {\n"
                   "        doc /* A HIWIN HGR20 rail. */\n    }\n}\n")
        findings = validate_interfaces.check_module(self.root, self.stage)
        self.assertTrue(any("generic part GuideRail names the brand hiwin" in f for f in findings), findings)

    def test_a_brand_word_in_realisations_is_fine(self):
        self.write("package CompactStage {\n    abstract part def GuideRail {\n"
                   "        doc /* Guides the carriage. */\n    }\n}\n")
        (self.stage / "architecture" / "realisations.sysml").write_text(
            "package R {\n    part def HiwinRail :> GuideRail {\n        doc /* HIWIN HGR20. */\n    }\n}\n",
            encoding="utf-8")
        findings = validate_interfaces.check_module(self.root, self.stage)
        self.assertEqual([f for f in findings if "brand" in f], [], findings)

    def test_a_standard_is_not_a_brand(self):
        self.write("package CompactStage {\n    abstract part def CapScrew {\n"
                   "        doc /* A DIN 912 cap screw. */\n    }\n}\n")
        findings = validate_interfaces.check_module(self.root, self.stage)
        self.assertEqual([f for f in findings if "brand" in f], [], findings)


class TestRoleRealisations(_Machine):
    def make_role(self) -> Path:
        report = install_module.install_role(self.root, self.module, "linear-guide", job="LinearGuide",
                                             part=HIWIN, realisation="hiwin")
        self.assertTrue(report.ok, report.errors)
        return self.stage / "modules" / "linear-guide"

    def add_thk(self, role: Path, *, approve: bool = True, params: str | None = None) -> None:
        okh = role / "okh.toml"
        text = okh.read_text(encoding="utf-8")
        if approve:
            text = text.replace(f'approved = ["{HIWIN}"]', f'approved = ["{HIWIN}", "{THK}"]')
        text += f'\n[[role.realisation]]\nname = "thk"\nparts = ["{THK}"]\n'
        if params:
            text += f'params = "{params}"\n'
        okh.write_text(text, encoding="utf-8")

    def test_a_scaffolded_role_inside_a_family_module_is_clean(self):
        role = self.make_role()
        self.assertEqual(validate(role / "okh.toml", root=self.root), [])
        self.assertEqual([e for e in self.errors() if "linear-guide" in e], [])
        generic = (role / "architecture" / "linear-guide.sysml").read_text(encoding="utf-8")
        self.assertIn("abstract part def LinearGuide", generic)
        self.assertIn("part def HiwinHgrRail :> LinearGuide",
                      (role / "architecture" / "realisations.sysml").read_text(encoding="utf-8"))
        self.assertFalse((role / "cad" / "params" / "default.csv").exists())

    def test_a_second_brand_must_be_approved(self):
        role = self.make_role()
        self.add_thk(role, approve=False)
        self.assertTrue(any("SHS20R500" in e and "approved" in e for e in validate(role / "okh.toml", root=self.root)))

    def test_a_realisation_document_must_link_its_parts(self):
        # The fixture library has CAD files for two HIWIN rails only; THK is
        # fetch-only. A second realisation with the 300 mm rail shows the check.
        role = self.make_role()
        short = "hiwin/hgr-rail#HGR20R300"
        okh = role / "okh.toml"
        text = okh.read_text(encoding="utf-8").replace(f'approved = ["{HIWIN}"]', f'approved = ["{HIWIN}", "{short}"]')
        okh.write_text(text + f'\n[[role.realisation]]\nname = "short"\nparts = ["{short}"]\n'
                       'document = "cad/linear-guide-short.FCStd"\n', encoding="utf-8")
        library = self.root / "modules/stoq/modules/hiwin/modules/hgr-rail/cad/parts"
        document = role / "cad" / "linear-guide-short.FCStd"
        write_document(document, str(library / "HGR20R500.FCStd"))
        self.assertTrue(any("realisation" in e and "HGR20R300" in e for e in self.errors()), self.errors())
        write_document(document, str(library / "HGR20R300.FCStd"))
        self.assertEqual([e for e in self.errors() if "realisation" in e], [])

    def test_a_configuration_merges_the_brand_override_last(self):
        role = self.make_role()
        (self.stage / "cad" / "params" / "default.csv").write_text(
            "alias,value,unit,basis,source,description\n"
            "rail_h,18,mm,catalogue,stoq:hiwin/hgr-rail,Rail height\n"
            "block_top,=rail_h + 10,mm,,,Top of the block\n", encoding="utf-8")
        options = role / "cad" / "params" / "options"
        (options / "thk.csv").write_text(
            "alias,value,unit,basis,source,description\n"
            "rail_h,17.5,mm,catalogue,stoq:thk/shs-rail,Rail height\n", encoding="utf-8")
        self.add_thk(role, params="cad/params/options/thk.csv")
        okh = self.stage / "okh.toml"
        okh.write_text(okh.read_text(encoding="utf-8")
                       + '\n[[configuration]]\nname = "thk"\noptions = ["linear-guide#thk"]\n'
                       + '\n[[configuration]]\nname = "hiwin"\noptions = ["linear-guide#hiwin"]\n',
                       encoding="utf-8")
        model, rows = resolve_configuration(self.stage, "thk")
        self.assertEqual(model, "default")
        self.assertEqual(rows["block_top"]["value"], "27.5")
        _, rows = resolve_configuration(self.stage, "hiwin")
        self.assertEqual(rows["block_top"]["value"], "28")
        self.assertEqual([e for e in self.errors() if "configuration" in e], [])
        result = subprocess.run([sys.executable, str(_SCRIPTS / "resolve_params.py"), "--root", str(self.root),
                                 "--module", str(self.module), "--configuration", "thk"],
                                capture_output=True, text=True, cwd=_REPO)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        active = (self.stage / "cad" / "params.csv").read_text(encoding="utf-8")
        self.assertIn("# configuration: thk", active)
        self.assertIn("rail_h,17.5", active)

    def test_a_configuration_that_names_a_missing_realisation_fails(self):
        self.make_role()
        okh = self.stage / "okh.toml"
        okh.write_text(okh.read_text(encoding="utf-8")
                       + '\n[[configuration]]\nname = "x"\noptions = ["linear-guide#bosch", "nothing#a"]\n',
                       encoding="utf-8")
        errors = self.errors()
        self.assertTrue(any("no realisation named 'bosch'" in e for e in errors), errors)
        self.assertTrue(any("no role module at modules/nothing/" in e for e in errors), errors)
        with self.assertRaises(ParamError):
            resolve_configuration(self.stage, "x")


class TestWholeChain(_Machine):
    make_role = TestRoleRealisations.make_role

    def test_scaffold_role_use_part_and_add_interface_give_a_clean_module(self):
        import add_interface
        install_module.install_part(self.root, self.module, "carriage", no_cad=True)
        role = self.make_role()
        report = use_part.use_part(self.root, self.module, f"stoq:{HIWIN}", job="LinearGuide",
                                   usages=["guide"])
        self.assertTrue(report.ok, report.errors)
        stage_sysml = (self.stage / "architecture" / "compact-stage.sysml").read_text(encoding="utf-8")
        self.assertIn("import LinearGuideRole::*;", stage_sysml)
        self.assertNotIn("abstract part def LinearGuide", stage_sysml)
        report = add_interface.add_interface(self.root, self.module, "BlockMount", "carriage.blockMount",
                                             "guide.carriageMount", frames=False)
        self.assertTrue(report.ok, report.errors)
        generic = sysml_rules.parse((role / "architecture" / "linear-guide.sysml").read_text(encoding="utf-8"))
        self.assertIsNotNone(sysml_rules.find(generic, "LinearGuideRole::BlockMountInterface_v1"))
        port = sysml_rules.find(generic, "LinearGuideRole::LinearGuide.carriageMount")
        self.assertTrue(port.conjugated)
        findings = validate_interfaces.check_module(self.root, self.stage)
        findings += validate_interfaces.check_module(self.root, role)
        self.assertEqual(findings, [])
        self.assertEqual([e for e in self.errors() if "compact-stage" in e], [])


class TestCatalogueInSketch(unittest.TestCase):
    PARAMETRIC = {"objects": {"Sketch": {"label": "RailHoles", "unlinked": [
        "Constraint3 (DistanceX) is a typed number: 60 mm",
        "Constraint4 (Radius) is a typed number: 4 mm",
        "Constraint5 (Distance) is a typed number: 0.55 mm",
        "2 degrees of freedom left. Add relations",
    ]}}}

    def test_a_typed_catalogue_value_is_named_with_its_alias(self):
        found = parametric_rules.catalogue_matches(self.PARAMETRIC, {
            "rail_hole_pitch": ("60", "mm"), "encoder_gap": ("0.55", "mm"), "hose_od": ("4", "mm"),
        })
        self.assertEqual(len(found), 2, found)
        self.assertIn("Constraint3 (DistanceX) is 60 mm", found[0])
        self.assertIn("rail_hole_pitch", found[0])
        self.assertIn("encoder_gap", found[1])

    def test_small_whole_numbers_and_other_units_do_not_match(self):
        self.assertEqual(parametric_rules.catalogue_matches(self.PARAMETRIC, {
            "hose_od": ("4", "mm"), "angle": ("60", "deg")}), [])


if __name__ == "__main__":
    unittest.main()

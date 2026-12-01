# SPDX-FileCopyrightText: 2025-2026 Refaqt (BE 0804.145.539) and contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the <case-slug> case: a finite element analysis in FreeCAD, headless.

Run it with `doqs sim run <module>/<case-slug>`; case.toml says
`[run] command = ["freecadcmd", "run.py"]`. doqs writes the inputs first and
records the run after.

This script is the study. The FreeCAD document, the mesh and the CalculiX files
in results/<case-slug>/work/ are a cache: this script makes them again. Do not
change the analysis in the FreeCAD window and save it there. Change this file
or case.toml, then run again.

Stages (`doqs sim run ... --stage <name>`, given to this script as DOQS_STAGE):

- `all` (default): build the geometry, mesh, solve, report.
- `solve`: reuse the document and mesh in work/ and solve again, for example
  after a CalculiX update or a solve that stopped. It refuses when a parameter,
  an input file or the mesh size changed after the mesh was made: the saved
  document would not match the inputs. Then run `all`.
- `post`: read the last CalculiX result again and report.

The example is a cantilever: a box fixed at one end with a load on the other.
It also writes the hand formula F*L^3 / (3*E*I), so a person sees at once if
the mesh or the boundary conditions are wrong. Replace `build_geometry()` and
`add_physics()` with your part. To use a STEP export from cad/exports/, list
it in [inputs] files and import it with Part.read().

FreeCADCmd runs this file with `__name__` set to the file name, not
"__main__" (doqs/docs/mistakes/2026-11-09_freecadcmd-builds-skipped-and-frames-lost-their-angle.md),
so the last line calls main() without a guard.
"""
import json
import os
import tomllib
from pathlib import Path

import FreeCAD
import ObjectsFem
import Part  # noqa: F401  (loads the Part module that Part::Box needs)

HERE = Path(os.environ["DOQS_CASE_DIR"])
RESULTS = Path(os.environ["DOQS_RESULTS_DIR"])
WORK = RESULTS / "work"
STAGE = os.environ.get("DOQS_STAGE", "all")
INPUTS = json.loads(Path(os.environ["DOQS_INPUTS"]).read_text(encoding="utf-8"))
CASE = tomllib.loads((HERE / "case.toml").read_text(encoding="utf-8"))
SETTINGS = CASE.get("settings", {})
DOC_PATH = WORK / "analysis.FCStd"
#: The parameters and input files the saved mesh was built from.
MESH_INPUTS = WORK / "mesh-inputs.json"


def param(alias):
    """A parameter from cad/params/, as a float (in the unit of its row)."""
    return float(INPUTS["params"][alias]["value"])


def build_geometry(doc):
    """The solid to analyse. Sizes come from cad/params/, in mm."""
    beam = doc.addObject("Part::Box", "Beam")
    beam.Length = param("beam_length")
    beam.Width = param("beam_width")
    beam.Height = param("beam_height")
    doc.recompute()
    return beam


def add_physics(doc, analysis, solid):
    """Material, supports and loads. Face and edge numbers are those of Part::Box."""
    material = ObjectsFem.makeMaterialSolid(doc, "Material")
    mat = material.Material
    mat["Name"] = SETTINGS.get("material_name", "Steel")
    mat["YoungsModulus"] = f"{SETTINGS['youngs_modulus_mpa']} MPa"
    mat["PoissonRatio"] = str(SETTINGS["poisson_ratio"])
    mat["Density"] = f"{SETTINGS.get('density_kg_m3', 7850)} kg/m^3"
    material.Material = mat
    analysis.addObject(material)

    fixed = ObjectsFem.makeConstraintFixed(doc, "Fixed")
    fixed.References = [(solid, "Face1")]          # the face at x = 0
    analysis.addObject(fixed)

    force = ObjectsFem.makeConstraintForce(doc, "TipLoad")
    force.References = [(solid, "Face2")]          # the face at x = length
    force.Force = f"{param('tip_load')} N"
    force.Direction = (solid, ["Edge1"])           # an edge along +z
    force.Reversed = True                          # so the load points down
    analysis.addObject(force)


def build_and_mesh():
    """Make the document and the mesh from nothing, and save them in work/."""
    WORK.mkdir(parents=True, exist_ok=True)
    doc = FreeCAD.newDocument("analysis")
    solid = build_geometry(doc)
    analysis = ObjectsFem.makeAnalysis(doc, "Analysis")
    solver = ObjectsFem.makeSolverCalculiXCcxTools(doc, "CalculiX")
    solver.AnalysisType = "static"
    analysis.addObject(solver)
    add_physics(doc, analysis, solid)

    mesh = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    mesh.Shape = solid
    mesh.CharacteristicLengthMax = f"{SETTINGS['mesh_size_mm']} mm"
    mesh.ElementOrder = "2nd"
    analysis.addObject(mesh)
    doc.recompute()
    from femmesh.gmshtools import GmshTools
    error = GmshTools(mesh).create_mesh()
    if error:
        raise RuntimeError(f"Gmsh failed: {error}")
    doc.recompute()
    doc.saveAs(str(DOC_PATH))
    MESH_INPUTS.write_text(json.dumps(geometry_inputs(), indent=2), encoding="utf-8")
    return doc


def geometry_inputs():
    """What the geometry and the mesh depend on. A change means: run the stage 'all'."""
    return {"params": INPUTS["params"], "files": INPUTS["files"],
            "mesh_size_mm": SETTINGS.get("mesh_size_mm")}


def open_saved():
    """The saved document, but only when it was built from the current inputs."""
    if not DOC_PATH.is_file() or not MESH_INPUTS.is_file():
        raise RuntimeError(f"no {DOC_PATH.name} in work/: run the stage 'all' first")
    if json.loads(MESH_INPUTS.read_text(encoding="utf-8")) != geometry_inputs():
        raise RuntimeError("a parameter, an input file or the mesh size changed after the mesh "
                           "was made: run the stage 'all', not 'solve' or 'post'")
    return FreeCAD.openDocument(str(DOC_PATH))


def solve(doc):
    from femtools import ccxtools
    analysis = doc.getObject("Analysis")
    fea = ccxtools.FemToolsCcx(analysis, doc.getObject("CalculiX"))
    fea.update_objects()
    ccx_dir = WORK / "ccx"
    ccx_dir.mkdir(parents=True, exist_ok=True)   # FreeCAD falls back to /tmp when it is missing
    fea.setup_working_dir(str(ccx_dir))
    fea.setup_ccx()
    message = fea.check_prerequisites()
    if message:
        raise RuntimeError(f"CalculiX prerequisites: {message}")
    fea.purge_results()
    fea.write_inp_file()
    fea.ccx_run()
    fea.load_results()
    doc.recompute()
    doc.save()
    return fea


def report(doc):
    results = [o for o in doc.Objects if o.isDerivedFrom("Fem::FemResultObject")]
    if not results:
        raise RuntimeError("no CalculiX result in the document: the solve did not finish")
    result = results[-1]
    max_disp = max(result.DisplacementLengths)
    max_vm = max(result.vonMises)

    e = float(SETTINGS["youngs_modulus_mpa"])
    w, h, length, f = param("beam_width"), param("beam_height"), param("beam_length"), param("tip_load")
    hand = f * length ** 3 / (3 * e * w * h ** 3 / 12)
    return {
        "max_deflection_mm": round(max_disp, 6),
        "max_von_mises_mpa": round(max_vm, 3),
        "hand_deflection_mm": round(hand, 6),
        "fea_to_hand_ratio": round(max_disp / hand, 4),
        "mesh_nodes": doc.getObject("Mesh").FemMesh.NodeCount,
    }


def main():
    if STAGE == "all":
        doc = build_and_mesh()
        solve(doc)
    elif STAGE == "solve":
        doc = open_saved()
        solve(doc)
    elif STAGE == "post":
        doc = open_saved()
    else:
        raise RuntimeError(f"unknown stage {STAGE!r}: use all, solve or post")
    values = report(doc)
    (RESULTS / "outputs.json").write_text(json.dumps({
        "values": values,
        "tool": {"version": "FreeCAD " + ".".join(FreeCAD.Version()[:3]) + ", Gmsh, CalculiX"},
    }, indent=2) + "\n", encoding="utf-8")
    FreeCAD.closeDocument(doc.Name)


main()

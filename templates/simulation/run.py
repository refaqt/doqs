# SPDX-FileCopyrightText: 2025-2026 Refaqt (BE 0804.145.539) and contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the <case-slug> case: build, solve and report, from the inputs only.

Run it with `doqs sim run <module>/<case-slug>`, not by hand: doqs writes the
inputs first and records the run after. This file is the study. To change the
study, change this file or case.toml and run it again. Do not start a new case.

doqs gives this script:

- `DOQS_INPUTS`: inputs.json, with the resolved parameters and the input files.
- `DOQS_RESULTS_DIR`: results/<case-slug>/. Write outputs.json there.
- `DOQS_STAGE`: `all`, or the stage to start from, for example `solve`, so an
  update can reuse the mesh in results/<case-slug>/work/.

The script must end by writing outputs.json:

    {"values": {"max_deflection_mm": 0.031}, "tool": {"version": "..."}}

Each key in "values" can be a `value` of a [[criterion]] in case.toml.

This seed is plain Python with a closed-form example. For a finite element
analysis in FreeCAD, start from doqs/templates/simulation/run_freecad_fem.py
(`doqs sim new --tool freecad-fem`).
"""
import json
import os
import platform
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = Path(os.environ["DOQS_RESULTS_DIR"])
WORK = RESULTS / "work"
STAGE = os.environ.get("DOQS_STAGE", "all")
INPUTS = json.loads(Path(os.environ["DOQS_INPUTS"]).read_text(encoding="utf-8"))
CASE = tomllib.loads((HERE / "case.toml").read_text(encoding="utf-8"))


def param(alias):
    """A parameter from cad/params/, as a float."""
    return float(INPUTS["params"][alias]["value"])


def solve():
    """Replace this with the study. Return the values to report."""
    return {}


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    values = solve()
    (RESULTS / "outputs.json").write_text(json.dumps({
        "values": values,
        "tool": {"version": f"python {platform.python_version()}"},
    }, indent=2) + "\n", encoding="utf-8")


main()

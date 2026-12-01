# 2026-12-01 — Simulations are run again, not built again

**Role(s):** simulation, software

## What changed

A simulation is now a case: two files, `case.toml` and `run.py`, that anyone can run again with
`doqs sim run`. Each run records a checksum of every input. `doqs sim list` shows which studies are
out of date after a change, and names the input that changed. A FreeCAD template for a finite
element analysis (FEA) is ready to copy.

## Why it matters

Before this, a study had a folder but no file to run and no record of its inputs. Agents built a
new model for every question, which costs time and repeats the errors in supports, units and mesh
that agents often make. Now the study is kept, updated and checked.

## What you need to do

- Before a study: run `doqs sim list`. If a case answers the question, change it and run it again.
- For a new study: `doqs sim new <module> <case-slug> --tool freecad-fem`.
- After a change to parameters or a STEP export: `doqs sim run --stale`, then commit `run.json`.
- Older studies without `case.toml` show up in `doqs check` as a warning. Move them when you next
  touch them.

## How it was checked

- 16 new tests in `tests/test_simulation.py`, all pass. They cover stale detection for parameters,
  input files and case files, CRLF line ends, Git LFS placeholders, failed criteria, and the check.
- One test runs the FreeCAD FEM template for real: FreeCAD 1.1.3, Gmsh and CalculiX, headless. The
  FEA tip deflection is within 0.6 % of the hand formula F·L³/(3·E·I) for a 200 × 20 × 10 mm
  steel beam. The test is skipped where FreeCAD is not installed.
- The full test suite passes, apart from the one `test_export_variant.py` test that always fails
  where FreeCAD is installed.
- Not tested: the FEM template on Windows, and with a STEP file as input.

<details>
<summary>Technical notes</summary>

- Decision: [ADR-025](../decisions/2026-12-01_simulations-are-rerunnable.md).
- Specification: [simulation-and-measurement.md](../architecture/simulation-and-measurement.md).
- Code: `scripts/simulation.py`, `scripts/validate_simulation.py`, `templates/simulation/`.
- FreeCADCmd exits 0 when a script raises. doqs therefore treats a missing `outputs.json` as a
  failed run.
- The agent skill `simulation` lives in the shared kit, refaqt/refaqt-agents.

</details>

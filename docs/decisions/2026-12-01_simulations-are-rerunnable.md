# ADR-025 — A simulation is a case that anyone can run again

- **Date:** 2026-12-01
- **Status:** Accepted
- **Works with:** [ADR-012 every dimension has a reason](2026-10-06_every-dimension-has-a-source.md),
  [ADR-018 a new check warns first](2026-10-07_new-checks-warn-first.md),
  [ADR-020 the agent starts the FreeCAD connection](2026-10-28_agent-starts-freecad-mcp.md)

## Context

A simulation, for example a finite element analysis (FEA, a stress and deflection calculation on
a mesh), must be easy to run again by a person or an agent, and easy to change. It should be built
once and then kept.

The specification gave `simulation/` a folder layout, but nothing to run:

- There was no entry point. Nobody could see which file to run, or with which inputs.
- A result did not record which parameters, which STEP export or which case files it came from.
  So nobody could tell whether it was still true after a change.
- No skill or agent route said "look for an existing case first".

So an agent that was asked for an FEA found nothing to run and built a new model each time. CAD
did not have this problem: `cad/build_model.py` is the source, the `.FCStd` follows from it, and a
fingerprint shows when they drift.

The tools review of 2026-11-20 ([log](../log/2026-11-20_ai-tools-review.md), point 6) came to the
same point from the other side: agents get supports, units and meshes wrong when they write a case
from nothing. A fixed template with a known answer works much better.

## Decision

- A study is a **case**: `simulation/cases/<case-slug>/case.toml` and `run.py`. The scripts and
  the config are the source. The FreeCAD document, the mesh and the solver files are a cache in
  `results/<case-slug>/work/`, which `run.py` makes again and git ignores.
- `case.toml` lists parameter **aliases** from `cad/params/`, never copies of their values, and
  the input files from the module root.
- `doqs sim run` runs `run.py` and writes `results/<case-slug>/run.json`: a SHA-256 of every case
  file, of every input file and the resolved value of each parameter, the output values, and a
  verdict per criterion. `summary.md` gets a generated table; the text people write stays.
- `doqs sim list` compares `run.json` with the disk and says `current`, `stale` (and what
  changed), `never run` or `broken`. `doqs sim run --stale` runs every case that is not current.
- `doqs sim new` starts a case from `templates/simulation/` and refuses a slug that exists. The
  `freecad-fem` seed is a FreeCAD FEM study with Gmsh and CalculiX that also reports the hand
  formula, so a wrong mesh or support shows at once.
- `validate_simulation.py` runs in `doqs check` as an advisory check (ADR-018). It never runs a
  solver. `--strict-simulation` turns its warnings into failures.
- The shared agent kit gets a `simulation` skill: run `doqs sim list` first, change and re-run the
  case that exists, and never build a second model for the same question.
- `scripts/simulation.py` has no verb at the start of its name. Like `syson.py` and
  `freecad_session.py` (ADR-020), it starts and drives other programs, here a solver, and no verb
  fits that.

## Consequences

- A change to a parameter, a STEP export or a case file shows up as a stale study, with its name,
  in `doqs sim list` and in `doqs check`.
- A study that was made before this decision, without `case.toml`, is reported as one that nobody
  can re-run. Moving it to a case is a separate task per machine repository.
- Hashes ignore CRLF line ends and treat a Git LFS placeholder as the file it stands for, so a
  clone on Windows or without LFS content does not look stale.
- The check cannot see a change inside a tool, such as a new CalculiX version. `run.json` records
  the tool version, so a person can compare it.
- A `solve` or `post` stage reuses the saved mesh. The FEM seed refuses that stage when a parameter,
  an input file or the mesh size changed after the mesh was made.

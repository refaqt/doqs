# Simulation

Design-time studies for this module: finite element analysis (FEA), thermal, dynamics and others.
Each study is a case that anyone can run again from the files in this folder.

| Command | What it does |
| ------- | ------------ |
| `doqs sim list` | Every case, the requirement it verifies, and whether its result is current |
| `doqs sim run <module>/<case-slug>` | Run one case. Writes `results/<case-slug>/run.json` and the table in `summary.md` |
| `doqs sim run --stale` | Run every case whose inputs changed |
| `doqs sim new <module> <case-slug>` | Start a new case from the templates |

## Layout

- `cases/<case-slug>/case.toml`: the question, the inputs and the pass criteria.
- `cases/<case-slug>/run.py`: the one script that builds, meshes, solves and reports.
- `results/<case-slug>/run.json`: what was run, with a checksum of every input. Committed.
- `results/<case-slug>/summary.md`: the result in words. Committed.
- `results/<case-slug>/work/`: meshes, solver files, `.FCStd` copies. Not committed: `run.py`
  makes them again.

## Tools

List the tools and versions here, for example: FreeCAD 1.1 with Gmsh and CalculiX.

See `doqs/docs/architecture/simulation-and-measurement.md`.

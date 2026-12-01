# Simulation and measurement

Part of the doqs specification. Start at the [overview](../architecture.md).

## Simulation

Every module has a `simulation/` folder for **design-time analysis** — physics and behavioral studies (FEA, thermal, kinematics, dynamics, etc.) that validate requirements declared in `architecture/`. This is distinct from:

- **`architecture/`** — SysML requirements and logical model (what must be true)
- **`cad/`** — geometry (what it looks like)
- **`firmware/`** / **`software/`** — control and host-side code at the project root (unit tests such as `test_kinematics.cpp` stay there)
- **`measurement/`** — the same quantity measured on real hardware rather than predicted

Simulation is **tool-agnostic** (CalculiX, OpenFOAM, custom Python, etc.). The folder convention is the same at every module depth, including extracted Git submodules — paths are unchanged, same as CAD and SysML.

### Directory layout

```
simulation/
├── README.md          # Tools, versions, how to reproduce
├── .gitignore         # Ignores results/*/work/ and results/*/exports/
├── cases/
│   └── <case-slug>/   # One folder per study (kebab-case; see naming.md)
│       ├── case.toml  # The question, the inputs, the pass criteria
│       └── run.py     # The one entry point: build, mesh, solve, report
└── results/
    └── <case-slug>/
        ├── run.json   # What was run: input checksums, values, verdicts (committed, generated)
        ├── summary.md # The result in words, plus a generated table (committed)
        ├── work/      # FreeCAD document, mesh, solver files: a cache (ignored)
        └── exports/   # Optional plots and meshes (ignored by default)
```

### Re-run a case, do not rebuild it

A study is built once and then kept. The scripts and the config are the source. The FreeCAD
document, the mesh and the solver files are a cache that `run.py` makes again. This is the same
rule as for CAD, where `cad/build_model.py` is the source and the `.FCStd` follows from it.

| You want to | Do this |
| ----------- | ------- |
| Know which studies exist and which are out of date | `doqs sim list` |
| Check a design after a change to parameters or a STEP export | `doqs sim run --stale` |
| Change a load, a material, the mesh or a criterion | Edit `case.toml`, then `doqs sim run <module>/<case-slug>` |
| Change how the model is built or solved | Edit `run.py`, then run the case again |
| Answer a new question | `doqs sim new <module> <case-slug>`. It refuses a slug that exists |

Never start a second case for a question that a case already answers. Never change an analysis
in the FreeCAD window and save it there: the next run overwrites it. Put the change in `run.py`.

**`case.toml`.** `schema = "doqs-simulation-case-v1"`, a `question`, `verifies` (SysML requirement
names), `model` (the `cad/params/` set), `[tool]`, optional `[run] command` (default
`python run.py`), `[inputs] params` (parameter aliases), `[inputs] files` (paths from the module
root, for example `cad/exports/frame.step`), `[settings]` (values that are not CAD parameters,
each with a source), and one `[[criterion]]` per check (`value`, `max` and/or `min`,
`requirement`). Never copy a value from `cad/params/` into `case.toml`: list its alias. Then a
change to the parameter makes the result stale, and the study reads the new value.

**`run.py`.** It runs in the case folder and gets these environment variables:

| Variable | Meaning |
| -------- | ------- |
| `DOQS_INPUTS` | `inputs.json`: the model, the resolved parameters (value and unit), and the input files |
| `DOQS_RESULTS_DIR` | `results/<case-slug>/`. The script writes `outputs.json` here |
| `DOQS_STAGE` | `all`, or a stage to start from (for example `solve` or `post`), so an update can reuse a mesh |
| `DOQS_CASE_DIR`, `DOQS_MODULE_DIR`, `DOQS_SCRIPTS` | The case folder, the module folder, `doqs/scripts/` |

It must end by writing `outputs.json`: `{"values": {"max_deflection_mm": 0.31}, "tool": {"version": "..."}}`.
It must need no person and must give the same result on a rerun. A FreeCAD study runs under
`FreeCADCmd`, which exits 0 even when the script fails; doqs therefore treats a missing
`outputs.json` as a failed run.

**`run.json`.** `doqs sim run` writes it after `run.py`: the time, the stage, the tool and its
version, the repository commit, a SHA-256 of each case file, of each input file and the resolved
value of each listed parameter, the output values, and a verdict per criterion. Text files are
hashed with LF line ends, and a Git LFS placeholder counts as the file it stands for, so a clone on
Windows or without LFS content does not look stale. Commit `run.json` with the change that caused
the run.

**Status.** `doqs sim list` compares `run.json` with the disk:

- `current`: nothing changed since the last run. It also says when a criterion failed.
- `stale`: it names what changed, for example `parameter tip_load` or `input file cad/exports/frame.step`.
- `never run`: there is no `run.json`.
- `broken`: `case.toml` cannot be read, a parameter does not exist, or an input file is missing.

A folder under `cases/` without `case.toml` is reported too: nobody can re-run it.

**The check.** `doqs check` runs `validate_simulation.py`. It never runs a solver, because a solver
can be slow or not installed. It warns about every case that is not current and passing, and fails
only with `--strict-simulation`.

**Templates.** `doqs sim new` copies from [`templates/simulation/`](../../templates/simulation/):
a plain Python seed, or with `--tool freecad-fem` a FreeCAD FEM study (Gmsh mesh, CalculiX solve)
that also reports the hand formula, so a wrong mesh or boundary condition shows at once.

### Rules

**Text-first.** `case.toml`, `run.py`, `run.json` and `summary.md` are source artefacts — readable, diffable, and agent-editable. Large binaries (meshes, plots, VTK) belong in `results/<case-slug>/work/` or `exports/` and are not committed (or tracked via Git LFS if a small set of reference outputs is needed).

**Requirement traceability.** Each case lists the SysML requirement(s) it verifies in `verifies`, and `summary.md` names them. Do not duplicate authoritative constraints into simulation results — requirements stay in `architecture/*.sysml`. A limit in a `[[criterion]]` comes from that requirement.

**Parametric models.** `model` in `case.toml` names the `[[model]]` / `cad/params/` set. `run.json` records the resolved values.

**CAD inputs.** List geometry from `cad/exports/` (e.g. `.step` files) in `[inputs] files`, with paths from the module root, so submodule extraction does not break links.

**A parameter from a simulation.** A row in `cad/params/` with `basis = simulation` names a file under `simulation/` as its source. Point it at the case's `results/<case-slug>/summary.md`.

**Empty modules.** A module may have no studies yet — `simulation/` can be omitted until the first case is added, or exist with only a `README.md`.

**Case slugs.** Use the same kebab-case charset as module folder names (`carriage-deflection`, not `carriage_deflection` or `500mm-travel`). Do not encode dimensions or materials in case folder names — put values in case config files.

## Measurement

Every module may have a `measurement/` folder for **physical test campaigns** - data recorded from real
hardware. It is the empirical counterpart to `simulation/`: where a simulation case predicts behaviour,
a measurement campaign records what the built machine actually did.

Keep the distinction sharp:

- **`simulation/`** - design-time prediction (FEA, dynamics, thermal). No hardware involved.
- **`measurement/`** - a campaign run on physical hardware, with instruments, at a date, in a configuration.
- **`architecture/`** - the requirement each of the above is trying to verify.

Measurement is **tool-agnostic** (DAQ vendor software, oscilloscopes, custom Python rigs). Like CAD and
SysML, the folder convention is identical at every module depth, including extracted submodules.

### Directory layout

```
measurement/
|-- README.md          # Instruments, sensors, calibration, how to reproduce a run
|-- cases/             # Text-first campaign definitions (protocol, channel maps, sensor config)
|   `-- <case-slug>/   # One folder per campaign type (kebab-case; see naming.md)
|-- results/           # Committed summaries; raw data lives in external storage
|   `-- <case-slug>/
|       |-- summary.md # Findings, key numbers, which requirement this verifies
|       `-- exports/   # Optional small reference plots (gitignored by default)
`-- data-index.csv     # Manifest of the raw data held outside Git - see below
```

**Text-first, same as simulation.** The campaign definition and `summary.md` are source artefacts:
readable, diffable, agent-editable. What differs from simulation is the scale of the raw output -
measurement campaigns routinely produce gigabytes, which is what `data-index.csv` exists to handle.

**Requirement traceability.** Each `summary.md` cites the SysML requirement(s) it verifies, by name.
Where a matching simulation case exists, cite it too - a measured-vs-predicted comparison is the whole
point of keeping both folders.

**Configuration provenance.** Record which `[[model]]` / `cad/params/` set the hardware was built to,
and which firmware version was flashed. A measurement is meaningless without knowing what was measured.

### External data references

Raw measurement data does not belong in Git. Instrument captures are large, binary, vendor-specific,
and never merge. Git LFS is not the answer either: LFS bills storage *and* bandwidth, so a growing
archive of multi-gigabyte captures becomes expensive precisely as the project matures.

**The rule: raw data lives in external storage; Git holds a manifest that describes it.**

Each module with measurement data commits a `measurement/data-index.csv` - one row per file:

```csv
campaign,relpath,tier,bytes,sha256,recorded_utc,notes
tap-tests,2026-05-07_001/Alu_x_S24000_F1800_1.WDH,raw,8183296,3f2a...,2026-05-07T09:14:02Z,
tap-tests,2026-05-07_001/Alu_x_S24000_F1800_1.CSV,export,1310720,9c41...,2026-05-07T09:14:02Z,8-channel export
```

| Column | Meaning |
| ------ | ------- |
| `campaign` | Case slug this file belongs to - matches a folder under `cases/` |
| `relpath` | Path relative to the storage root, stable across mounts |
| `tier` | `raw` (instrument original), `export` (derived selection), `derived` (analysis output) |
| `bytes`, `sha256` | Integrity - lets any consumer verify a fetched file, and detects silent loss |
| `recorded_utc` | When the measurement was taken, not when the file was written |
| `notes` | Free text |

Extra columns may be appended for campaign-specific metadata (axis, position, material, spindle speed,
feed). Keep the seven above as the stable prefix so generic tooling can read any manifest.

**Where the data actually lives** is declared once in `measurement/README.md`: the storage backend, the
root path or bucket, and how to obtain access. Consumers resolve the root from an environment variable
rather than hardcoding it, so the same manifest works on every machine:

```
Storage : Google Drive (shared drive "Projects")
Root    : $MACHINE_DATA_ROOT, default "H:/Shared drives/.../Data"
Access  : request from the project owner
```

**Why a manifest is worth the effort.** It makes the archive queryable without downloading any of it -
*"which tap tests ran on aluminium above 20 000 rpm?"* is answered from a committed CSV. It survives the
storage backend changing (only the README and the root variable move). It gives AI agents a complete
picture of the experimental record within their context budget. And the checksums turn "the data is on
a shared drive somewhere" into something you can actually verify.

**Empty modules.** A module may have no campaigns yet - `measurement/` can be omitted until the first
one, or exist with only a `README.md`. There is no validator enforcement for this folder.

**Case slugs.** Same kebab-case charset as module folders (`tap-tests`, `stability-tests`,
`thermal-drift`). Name the *study*, not the conditions - spindle speeds and materials are data, and
belong in the manifest and case config, never in the folder name.

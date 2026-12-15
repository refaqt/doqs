# Using doqs in your repository

This page is for someone working **in a machine repository** that has doqs as a
submodule. It says what to run, what gets copied, and what for.

Developing doqs itself is a different job: see [CONTRIBUTING.md](../CONTRIBUTING.md).

## 1. One command

```bash
bash doqs.sh check
```

That runs every gate on your repository. `doqs.bat check` is the same on Windows,
and `python doqs/doqs.py check` works without either launcher.

You never need to know a script name. `bash doqs.sh list` prints every command.

## 2. Add doqs to a repository

Do this once, by hand.

1. Copy `setup-tooling.sh` and `setup-tooling.bat` from
   [`templates/setup-tooling/`](../templates/setup-tooling/) to your **repository
   root**, the first time only. Commit them. Do not gitignore them. Do not run them
   from the templates folder — `dirname` would point at the wrong place. After that,
   each run of the helper, and the weekly sync job of the shared kit, keep them
   current.
2. Add this line to your `.gitattributes`, so Windows cannot store the wrong line
   endings in a shell helper:

   ```
   *.sh text eol=lf
   ```

3. Merge [`templates/setup-tooling/gitmodules.snippet`](../templates/setup-tooling/gitmodules.snippet)
   into your `.gitmodules`, or add the two submodules yourself. Set
   `branch = main` **only** on `doqs` and `.agents`. Modules under `modules/` stay
   pinned to a commit and must never get a branch.
4. Write `.agents-local/rules/repo.md` with the rules for this machine only. The next step
   writes `CLAUDE.md` and `AGENTS.md`, and a starting `repo.md` when you have none yet. The
   name comes from the first heading of your `README.md`. See the kit's
   [INSTALL.md](https://github.com/refaqt/refaqt-agents/blob/main/INSTALL.md).
5. From your repository root, run `bash setup-tooling.sh`.

Your clone token needs read access to
[refaqt/doqs](https://github.com/refaqt/doqs) and
[refaqt/refaqt-agents](https://github.com/refaqt/refaqt-agents). Both are public.

## 3. Every session

```bash
bash setup-tooling.sh
```

It checks every submodule out at its recorded pin, then moves **only** `doqs` and
`.agents` to the latest `main`, then installs the root launchers and agent
configuration (see section 9).

Two things to expect:

- `git status` shows `doqs` and `.agents` as modified. That is the `--remote` step
  doing its job. **Leave them uncommitted** unless you mean to set a new pin.
- Anything under `modules/` showing as modified means your `setup-tooling.sh` is an
  old copy. Replace it from the template.

Claude Code and Cursor run a `SessionStart` hook that does the submodule part for
you. It does not always run, and when it does not, it prints nothing. So check the
two folders: `bash doqs.sh doctor`, or `bash setup-tooling.sh --check` when even
`doqs/` is empty. Both look for `.agents/rules/core.md` and
`doqs/scripts/validate_all.py`. If one is missing, run `bash setup-tooling.sh`.
[The session hook README](../templates/session-hook/README.md#when-the-hook-does-not-run)
explains when the hook does not run, and what to do in plan mode.

`setup-tooling.sh` installs that hook at `.claude/hooks/session-start.sh` and
registers it in `.claude/settings.json`. The file on its own does nothing — the
settings entry is what starts it — so `doqs check` fails when the file is there and
nothing runs it. To use the same hook in Cursor, point `.cursor/environment.json`
at it:

```json
{ "name": "<your machine>", "install": "bash .claude/hooks/session-start.sh" }
```

## 4. The commands

`bash doqs.sh list` prints this table from the code, so it can never go stale.

| Command | What it does | When |
| --- | --- | --- |
| `doqs check` | Every gate, plus "are the generated files current?". With `--solve`, it also opens every assembly in FreeCAD: every joint resolves, it solves, and no joint is redundant | Before every commit and in CI. `--solve` where FreeCAD is installed |
| `doqs generate` | Writes every generated file, in the right order | After changing parameters, a BOM, an instance, or adding a content folder |
| `doqs setup` | Installs the root launchers and agent configuration | Rarely: `setup-tooling.sh` already does it |
| `doqs doctor` | Says if `.agents/` and `doqs/` are filled, which commit each holds, and whether it is ahead of its pin. Names the command to run when a folder is empty | At the start of a session, and when a command fails with a missing file |
| `doqs pre-pr` | Lists the documents you changed in the open FreeCAD, saves them after a yes (`--yes`), and rebuilds them headless. Then runs `generate` and `check`, opens each assembly in FreeCAD when a window answers, and prints `git status --short`. Stops at the first step that fails | Before every pull request — see [section 5](#5-before-a-pull-request) |
| `doqs log new <slug>` | Starts `docs/log/YYYY-MM-DD_<slug>.md` with the four report headings and adds a row to the log index. Never overwrites a file | After a working session worth recording |
| `doqs mistakes` | Rebuilds the index table in `docs/mistakes/README.md`. `--check` only says whether it is stale | After adding a mistake entry |
| `doqs context` | Prints how many bytes an agent reads at session start. `--budget N` fails above `N` | When you change `CLAUDE.md`, `AGENTS.md` or the rules they load |
| `doqs syson …` | Opens or saves `architecture/*.sysml` in SysON | Graphical SysML editing — see [syson.md](syson.md) |
| `doqs export …` | Exports geometry for one composition and model | Making a STEP file for one variant |
| `doqs bom …` | Resolves one module's BOM for one model | Checking what one variant is made of |
| `doqs restore-build …` | Fetches back the files a machine was built from | Supporting a machine in the field, or checking a record can still be opened |
| `doqs restore-private …` | Copies supplier files we may not share from the private library into place, after checking each checksum | Opening a model whose supplier files are `fetch-only` or `private` |
| `doqs unshare …` | Takes files out of git when their terms change to `fetch-only` or `private`, after checking the private library has the same file. The local copy stays on disk | A brand's terms changed, or a file turns out to be private |
| `doqs compare-own …` | Compares a model we drew with the brand's model in a headless FreeCAD, and writes only pass, fail or not-confirmed and the method | After building or changing an own model in a parts library |
| `doqs scaffold …` | Creates a module, an own part, a role (a job that a bought part fills), a library brand or a library family, with every folder and file the gates expect | Starting a new module, part or role |
| `doqs add-part …` | Takes a supplier's part into the private and the public library: files, rows, checksums, terms review, evidence, `.gitignore` | A new bought part |
| `doqs wrap …` | Builds a library part's FreeCAD wrapper from its STEP file, in the FreeCAD window, with the brand's colours, a Part on top and `IF_` frames | After `add-part`, before the part is used in an assembly |
| `doqs use-part …` | Puts a library part into a machine module: BOM row, `[[bought-part]]` entry, SysML part def and usages; can move the library pin to a merged commit | Buying a part for a module |
| `doqs add-interface …` | Adds one interface from one request: SysML port def, ports and connection, the `okh.toml` entry, and a mounting frame in each part file | Two parts touch |
| `doqs mirror …` | Compares the public and the private library file by file; with `--apply`, copies allowed files from private to public | After changing either library |
| `doqs freecad …` | `status` says if FreeCAD runs, if its MCP server answers, which files are open, and if a headless or an MCP edit is safe now. `start` starts FreeCAD with its MCP server when no FreeCAD runs. `autostart` makes the server start with FreeCAD every time. `save` saves the open documents that have unsaved changes, inside the window | Before an agent edits a FreeCAD model — see [agent-cad.md](agent-cad.md#headless-or-mcp-the-agent-decides) |
| `doqs hide-frames …` | Hides every mounting frame, its axes and planes, and every joint in the saved `.FCStd` files, without FreeCAD. Changes only those `Visibility` flags, adds a missing `Camera` element to the view data, and updates the fingerprints. `--check` changes nothing. Close the documents in FreeCAD first | `doqs check` warns about visible frames or joints, or FreeCAD prints "Reading failed from embedded file: GuiDocument.xml" |
| `doqs sim …` | `list` shows every simulation case, the requirement it verifies, and whether its result is current or stale (and which input changed). `run <module>/<case-slug>` runs one case and records `run.json`; `run --stale` runs every case whose inputs changed. `new <module> <case-slug>` starts a case from the templates (`--tool freecad-fem` for a FreeCAD FEM study) and refuses a case that exists | Before you start a study: re-run the case that exists. After you change parameters, a STEP export or a case — see [simulation](architecture/simulation-and-measurement.md#re-run-a-case-do-not-rebuild-it) |
| `doqs run <script> …` | Runs any script in `doqs/scripts/` by name | Something the commands above do not cover |
| `doqs list` | Every command, and the scripts each one runs | When you forget |

`doqs check` runs seven read-only gates, then three checks that your committed
generated files match what the resolvers produce today, then two advisory checks:
do SysML ports, `okh.toml` entries and FreeCAD frames agree, and is every simulation
case re-runnable, current and passing. They warn until you pass `--strict-interfaces`
or `--strict-simulation`. The simulation check never runs a solver. In the CAD gate,
a mounting frame or a joint saved visible is a warning until you pass
`--strict-visibility`, and so is view data that the FreeCAD window stops
reading; `doqs hide-frames` fixes both.

When the shared kit has them, `doqs check` also runs two kit checks that only
warn: is the `docs/mistakes/` index current, and do the shared root files match the
kit. An older kit without those scripts skips them.

The commands from `scaffold` to `mirror` write files. Each takes `--dry-run`
(report only) and `--json` (a report a tool can read), and changes nothing on
a rerun. They are what the fabriq design tool calls; an agent can call them
directly. See [Adding a part](#8-buying-a-part).

`python doqs/scripts/validate_all.py` still works and still runs the same **seven**
gates, without the three staleness checks. Repositories that have not moved their
CI over keep the behaviour they had.

### What each gate checks

When `doqs check` fails, this tells you which part of your repository it is about.

| Gate | Checks |
| --- | --- |
| `validate_okh.py` | Required OKH fields, the licence expression, file references, the `version` format, and in a parts library each brand's dated licence decisions |
| `validate_licenses.py` | Split-licence files, the README licence section, `TRADEMARKS.md` |
| `validate_names.py` | Module slugs, BOM ids and headers, model slugs, the naming lexicon |
| `validate_links.py` | SysML imports and OKH relative paths. With `--markdown`, markdown links too |
| `validate_build.py` | Every `builds/**/build.toml`: does each consumed interface have a provider? |
| `validate_variants.py` | Families, parts libraries and roles: catalogues, models, compositions, length-table coverage, supplier files and their checksums, instance freshness, and whether a role's chosen part still exists, is still sold and still fits. In a parts library also: every shared supplier file has a public licence decision, every own model has its feature list, its parameters and its check list, each value says where it came from, and no file we may not share is tracked by git |
| `validate_cad.py` | FreeCAD documents: the save guard, fingerprint currency, stale exports, build scripts that run headless, own models in a parts library, Bodies and frames inside the Part, joints that reach their frame through the link, and frames and joints saved hidden |
| `validate_assembly.py` | Only with `--solve`. Opens each assembly in a fresh FreeCAD session: every joint reference resolves and the solve returns 0. When a FreeCAD window answers, it also fails on joints the window marks as redundant or conflicting; without one, it warns about joints that close a loop |
| `resolve_params.py --check` | Is `cad/params-table.csv` current? |
| `resolve_instance.py --check` | Are the resolved instance files current? |
| `apply_licenses.py --check` | Do the licence files match the current templates? |

The last three are the staleness checks. `doqs generate` fixes all three.

Useful flags: `--root PATH` to work on another repository, `--strict-lexicon` to
treat naming warnings as errors, `--expected-version X.Y.Z` before a release tag,
and `validate_cad.py --check-clean` to catch a `.FCStd` an agent left modified.

## 5. Before a pull request

```bash
bash doqs.sh pre-pr        # save FreeCAD work, rebuild, generate, check, solve, git status
git diff                   # read what generate wrote, then commit it
```

`pre-pr` runs five steps and stops at the first one that fails:

1. If a FreeCAD window answers, it lists the documents in this repository that have
   unsaved changes, and asks before it saves them inside that window (`--yes` saves
   without asking). It never saves a document that FreeCAD loaded only partly through a
   link, or a document in a parts library or a submodule: FreeCAD can mark those as
   changed only because an assembly loaded them. Then it rebuilds each saved document
   headless, so its fingerprint matches the saved file. Git only sees what is on disk.
   See [agent-cad.md](agent-cad.md#working-with-a-file-open).
2. `doqs generate` writes the generated files.
3. `doqs check` proves everything is consistent.
4. If a FreeCAD window answers, it opens each assembly in a fresh FreeCAD session and
   asks the window for redundant joints, like `doqs check --solve`. Nothing is saved.
5. `git status --short` shows what changed.

`generate` writes files. Always read the diff before committing it.

## 6. In CI

```yaml
- uses: actions/checkout@v4
  with:
    submodules: recursive     # the recorded pin, not the latest main
- uses: actions/setup-python@v5
  with:
    python-version: "3.12"
- run: python doqs/doqs.py check
```

Use `submodules: recursive` and not `--remote`. CI should test the pin you
committed, not whatever landed in doqs this morning.

## 7. Which doqs page to read

| Page | When |
| --- | --- |
| [architecture.md](architecture.md) | New modules, versioning, interfaces, builds, licensing, folder layout |
| [variants.md](variants.md) | Product families: several lengths or options of one design |
| [parts-library.md](parts-library.md) | Recording parts other people make, so two projects do not research the same rail twice |
| [requirements-to-cad.md](requirements-to-cad.md) | Adding, choosing or switching a bought part that carries requirements (a guide, an encoder, a motor): generic parts, realisations per brand, configurations |
| [roles.md](roles.md) | The role module: buying a part into a machine or a family, and changing brand later without moving anything |
| [agent-cad.md](agent-cad.md) | Creating or editing FreeCAD models, the save guard, fingerprints |
| [naming.md](naming.md) | Naming modules, parts, campaigns, BOM ids |
| [naming-lexicon.md](naming-lexicon.md) | Approved words for BOM and part names |
| [readiness-levels.md](readiness-levels.md) | OTRL and ODRL values in `okh.toml` |
| [syson.md](syson.md) | Graphical SysML editing |
| [decisions/2026-06-24_freecad-master-sketches-body.md](decisions/2026-06-24_freecad-master-sketches-body.md) | FreeCAD top-down design and master sketches |

Your own `docs/architecture.md` should be a short overview that points here, not a
second copy of the specification.

## 8. Buying a part

A part somebody else makes comes from a **parts library** mounted like any other
external project:

```bash
git submodule add https://github.com/refaqt/stoq modules/stoq
```

Your own checks skip its contents. It is validated in its own repository, and a
machine should not re-run hundreds of supplier checks on every commit.

**An ordinary part is one extra cell** on a row you already write. No folder, no
generated file:

```csv
id,name,spec,category,qty,unit,unit_mass_g,equiv_class,brand,brand_pn,part,notes
STD-004,Cap Screw,DIN912 M4x10 A2-70,fastener,8,pc,2,M4X10-SHCS,DIN,M4X10,stoq:din/din-912#M4X10,
```

The reference names the brand and the family, then the brand's own part number.
Validation checks it resolves, is still sold, and agrees with the brand and part
number you wrote beside it.

**A part with requirements gets a role module** instead — a folder named after
the job, holding the requirements and one line saying what fills the job today.
Changing brand is then one line of text, and nothing above the role moves. See
[roles.md](roles.md).

**A guide, an encoder or a motor always carries requirements.** Its SysML part is generic and
names no brand (`abstract part def LinearGuide`); each brand is a realisation that specialises it.
Inside a product family too. Read [From requirements to CAD](requirements-to-cad.md) before step 3
below.

### Adding a part, step by step

The commands below do the whole chain. Each one reports what it wrote and what
to do next, takes `--dry-run` to show the plan first, and changes nothing on a
rerun. The private library comes first, then the public one, then the machine.

```bash
# 1. The supplier's files into both libraries: rows, checksums, terms review, evidence.
python doqs/doqs.py add-part --private ../stoq-private --public ../stoq \
    --brand hiwin --family hgl-block --pn HGL15CAZBC+E2 \
    --description "HGL15 flange block, long" --spec "size 15" --mass-g 180 \
    --step ~/Downloads/HGL15CAZBC+E2.step --datasheet ~/Downloads/hgl.pdf \
    --terms-pdf ~/Downloads/terms.pdf --source-url https://... --terms-url https://... \
    --decision customers --basis terms --reviewer "First Last"

# 2. The FreeCAD wrapper, in the FreeCAD window, with colours and frames at the origin.
python doqs/doqs.py wrap --library ../stoq-private --part hiwin/hgl-block#HGL15CAZBC+E2 \
    --frames IF_rail_mount,IF_carriage_mount --mirror ../stoq

# 3. Open the library pull requests. After the merge, in the machine:
python doqs/doqs.py use-part --module modules/compact-stage \
    --part stoq:hiwin/hgl-block#HGL15CAZBC+E2 --qty 4 --name "Guide block" \
    --category MEC --job GuideBlock --sysml HiwinHgl15Block \
    --usages blockFrontLeft,blockFrontRight --bump-pin merged --generate
#    --job is the generic part (abstract, no brand); --sysml is the brand's realisation,
#    written to architecture/realisations.sysml as `part def HiwinHgl15Block :> GuideBlock`.

# 4. One interface per pair of parts that touch: SysML, okh.toml, frames.
python doqs/doqs.py add-interface --module modules/compact-stage --name BlockMount \
    --a carriageBottom.blockMountFrontLeft --b blockFrontLeft.carriageMount

# 5. Place the frames in FreeCAD, assemble with joints on them, then:
python doqs/doqs.py check
```

An own part starts with `doqs scaffold part modules/<module> <part>`, which writes the
build script, the empty document with its `Params` sheet, the `[[part]]` entry and the
SysML part def. The fabriq design tool runs the same commands from a browser.

## 9. What doqs puts in your repository

| Template | Lands at | How | Who does it |
| --- | --- | --- | --- |
| `doqs-cli/doqs.sh`, `doqs.bat` | repository root | Overwritten when the template changes | `setup-tooling.sh` |
| `syson/syson.sh`, `syson.bat` | repository root | Overwritten when the template changes | `setup-tooling.sh` |
| `session-hook/session-start.sh` | `.claude/hooks/session-start.sh` | Overwritten when the template changes | `setup-tooling.sh` |
| `agent-cad/mcp.json` | `.mcp.json` | Written once, never touched again | `setup-tooling.sh` |
| `agent-cad/claude-settings.json` | `.claude/settings.json` | **Merged**: what doqs owns is added, nothing is removed | `setup-tooling.sh` |
| The shared kit's root files: `CLAUDE.md`, `AGENTS.md`, `.cursor/` rules, the pull request template | repository root | Written by `.agents/scripts/sync_root.py`. Skipped, with one hint line, when the kit has no such script. It never writes the session hook | `setup-tooling.sh` |
| `setup-tooling/setup-tooling.sh`, `.bat` | repository root | Copied once by you at the start, then overwritten when the template changes | `setup-tooling.sh`, and the kit's weekly sync job |
| `setup-tooling/gitmodules.snippet` | `.gitmodules` | Merge by hand | **You**, at the start |
| `setup-tooling/gitattributes.snippet` | `.gitattributes` | Merge by hand | **You**, at the start |
| `cad/build_model.py` | `modules/<module>/cad/` | Copy per module, then write `build()` | **You**, per module |
| `variants/*` (9 files) | a family root | Copy per family — see [`templates/variants/README.md`](../templates/variants/README.md) | **You**, per family |
| `measurement-case.md`, `measurement-summary.md` | a campaign folder | Copy per campaign | **You**, per campaign |
| `okh-module-with-parts.toml`, `data-index.csv` | wherever you need them | Copy and edit | **You** |
| `role/role-okh.toml`, `sysml/*.sysml` | a role module, a module's `architecture/` | Copy and edit — see [requirements-to-cad.md](requirements-to-cad.md) | **You**, per role |
| `licensing/**` | — | **Never copied.** `apply_licenses.py` renders these files, with the Refaqt copyright notice | `doqs generate` |
| `contributing/contributor-agreement.yml` | `.github/workflows/` | Copy once; it calls the shared check in `refaqt/.github` | **You**, at the start |
| `contributing/CONTRIBUTING.md` | repository root | Copy once, replace `{{PROJECT_NAME}}`, add your own steps | **You**, at the start |

Three rules follow from that table:

- **A launcher and the session hook are doqs's files.** Do not edit `doqs.sh`,
  `syson.sh` or `.claude/hooks/session-start.sh`; your change is lost on the next
  update. Change them in doqs instead.
- **`.mcp.json` is yours.** doqs writes it once and never again.
- **`.claude/settings.json` is shared.** doqs owns four things in it: the agent-CAD
  deny rules, the allow rules that let an agent check and start FreeCAD without
  asking you, the switch that turns on the FreeCAD MCP server from `.mcp.json`, and
  the line that starts the session hook. It adds those if they are
  missing and **removes nothing** — your own keys, and your own order, stay as they
  are. If you delete a deny rule on purpose, the next `setup-tooling.sh` run puts it
  back, and `doqs check` fails while it is gone.
- **`build_model.py` is a seed, not a tool.** There is no single place to put it, so
  no script puts it anywhere. Copy it into the module you are building and replace
  `build()` with your geometry.

## 10. Working in FreeCAD

Three scripts run **inside** FreeCAD, so no `doqs` command can reach them. `doqs list`
names them too.

```python
# in the FreeCAD Python console, from the module root
exec(open("doqs/scripts/cad_sync_params.py").read())
sync_active()          # writes cad/params.csv into the Params spreadsheet
```

```bash
# headless rebuild of one module's geometry
FreeCADCmd modules/<module>/cad/build_model.py
```

A good run ends with `Rebuilt and saved <document>`. A run that built nothing prints
an `ERROR` and exits 1.

`cad_fingerprint.py` runs for you from `build_model.py`; you never call it directly.
`cad_build.py` is imported by `build_model.py` and holds the transaction and save
handling, which is why a module must never carry its own copy.

Read [agent-cad.md](agent-cad.md) before letting an agent touch a model.

## 11. When something goes wrong

| What you see | What it means |
| --- | --- |
| `doqs/` is empty, every command fails | The clone had no submodules. Run `bash setup-tooling.sh` |
| The folders are empty, and the session is in plan mode | Plan mode is not the cause; the hook runs in every mode. Look at the session layout. Ask the user to approve `bash setup-tooling.sh`: it changes no file that git tracks |
| The session says nothing at start-up, and it holds several repositories | The session opened the parent folder, so nothing read `.claude/settings.json` and the hook never ran. Run `bash setup-tooling.sh` yourself |
| `--check` fails on a generated file | Run `doqs generate`, read the diff, commit it |
| `git status` shows `doqs` and `.agents` modified | Normal after `setup-tooling.sh`. Leave them uncommitted |
| Something under `modules/` shows as modified after the helper | Your `setup-tooling.sh` is an old copy. Replace it from the template |
| `.mcp.json` appears as an untracked file | The installer wrote it. Keep it if you use FreeCAD through an agent; otherwise delete it or gitignore it |
| A `.FCStd` has no fingerprint | Rebuild it: `FreeCADCmd <module>/cad/build_model.py` |
| `FreeCADCmd` runs a build script, prints nothing and changes nothing | The script ends with `if __name__ == "__main__":`. FreeCAD 1.1 never enters that block. End it with `main(build, globals())`, as the template does |

## 12. Where to change what

| Change | Repository |
| --- | --- |
| Cross-machine process rules, agent skills | **refaqt-agents**, mounted at `.agents/` |
| Layout, validators, naming rules, templates | **doqs**, mounted at `doqs/` |
| Anything about this machine | Your own repository, in `docs/` and `.agents-local/` |

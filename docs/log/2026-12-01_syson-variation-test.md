# 2026-12-01 — SysON reads variants, but its save loses them

**Role(s):** software

## What changed

We tested whether SysON, the graphical SysML editor that doqs starts in Docker, can work with a
model that keeps more than one brand of a bought part. Such a model uses the SysML words
`variation` and `variant`. The answer:

- SysON **opens** such a model correctly.
- The SysON **save** changes `variant part hiwin` into `part hiwin`. That is a different model.
  This happens in every released version we tested: v2026.7.0 (the version doqs starts) and
  v2026.11.2 (the newest). The development build of 2026-11-30 keeps the word, so a later
  release should fix it.
- `doqs/scripts/syson.py save` now puts the word back. It only changes names that the file in
  git already calls a variant, and it prints a line each time.

The test found a second problem, in doqs itself. SysON can only find a package that is already
in the project. `syson.py open` used to add the files in the order of their names, so
`configurations.sysml` came before `linear-guide.sysml`, and SysON dropped the types it could
not find. `open` now adds a file only after the files whose packages it imports.

## Why it matters

The decision on generic parts and brand variants
([ADR-024](../decisions/2026-11-30_generic-parts-and-variants.md)) said that SysON must handle
`variation` before anyone writes a configuration file. Without the fix, opening a stage in SysON
and saving it would silently remove every variant. The import-order bug affected every machine
whose files import each other's packages by name, not only variants.

## What you need to do

Nothing. Move your `doqs/` submodule to this change before you open a model with variants in
SysON. Still read `git diff` after every `save`.

## How it was checked

A test machine with three files (the generic guide, two brand realisations, and a stage with a
`variation`) went through `open` and `save` on three SysON images. With the fixes, the files
come back the same as before, apart from indentation and one name written in full
(`CompactStage::guide::hiwin` for `guide::hiwin`, which means the same). New unit tests cover
both fixes. All 782 doqs tests pass except the known one that expects no FreeCAD on the computer.

<details>
<summary>Technical notes</summary>

- `syson.py`: `import_order()` also follows `import <Package>::…` to the file that declares the
  package. New `restore_variant_keywords()`, called by `cmd_save()` for a file that exists in git.
- Images: `eclipsesyson/syson:v2026.7.0`, `v2026.11.2` and `main` (built 2026-11-30T21:52Z), run
  with `IMAGE_TAG=… python3 doqs/scripts/syson.py open --root <test machine>`.
- The `main` build writes `ref` in front of a port in a part def and in front of a part at
  package level. It does not change the meaning, but `git diff` will show it after an upgrade.
- In the SysON source, the exporter that writes `variant` is in
  `backend/application/syson-sysml-serializer` (`RelationshipRenderer`, `ElementSyntaxQueries`).

</details>

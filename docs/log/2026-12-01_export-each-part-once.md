# 2026-12-01 — An exported STEP file holds each part once

**Role(s):** software, cad

## What changed

`doqs/scripts/export_variant.py` makes a STEP file of one model of a module. It had two problems:

- **It looked for the assembly in the wrong place.** It opened
  `cad/assemblies/<module>.FCStd`. Modules keep each assembly in its own folder:
  `cad/assemblies/<module>/<module>.FCStd`. The script now opens that file first. A flat file
  still works.
- **It wrote every part twice.** It exported every object with a shape. In an assembly, the
  `Assembly` object and each link inside it all have a shape, so each part went out twice. The
  script now exports only top-level objects: objects that no other object uses.
- **It wrote hidden helper shapes.** A part can keep a hidden shape that only helps to build it.
  In AQTUATOR, the hidden `StripShape` in `sealing-strip` doubled the seal strip. The script now
  sets the FreeCAD option `ExportHiddenObject` to off during the export, and puts the person's
  own value back afterwards, also when the export fails.

## Why it matters

A STEP file with every part twice has twice the volume and twice the parts. It is wrong for a
supplier, a simulation or a check. In
[refaqt/aqtuator#220](https://github.com/refaqt/aqtuator/pull/220) the compact stage was exported
by hand in the new way: 100 solids, and the same volume as the assembly fingerprint.

## What you need to do

Nothing. Move your `doqs/` submodule to this change before you export a model.

## How it was checked

- Unit tests run the real macro text against the FreeCAD stub: only top-level objects are
  exported, the hidden option is off during the export and restored after it (also after a
  failure), and the folder layout wins over the flat file.
- In FreeCAD 1.1.3, a small assembly (two links to one part with a 1000 mm³ box and a hidden
  5000 mm³ helper): the old selection wrote 8 solids and 24000 mm³; the new one writes 2 solids
  and 2000 mm³. The option had its old value afterwards.
- Not checked: a full export of the AQTUATOR compact stage with this script. Its assembly has no
  `Params` sheet (an open question in the
  [export contract](../decisions/2026-09-16_export-variant-contract.md)), and its bought parts
  live in another repository that was not available.

# 2026-12-01 — An interface value now comes from a parameter name

**Role(s):** software, cad

## What changed

`doqs add-interface --attribute` now takes the name of a parameter instead of a typed number:
`--attribute holePitch=guide_block_hole_pitch`. The script reads that parameter in
`cad/params/default.csv` and writes the value, the unit and the source into the SysML model:

```sysml
attribute holePitch : LengthValue = 26 [mm]; // param guide_block_hole_pitch (catalogue, …)
```

The interface check (`validate_interfaces.py`) now warns when such a value no longer equals its
parameter. The old typed form still works, for a value that is not a parameter.

## Why it matters

Since the decision on generic parts, every value that a bought part sets lives in one place: a
parameter row with its source. A typed number in the interface was a second copy. It could drift
from the parameter without any warning.

## What you need to do

When you add an interface, add the parameters first, then pass them by name. The guide
[From requirements to CAD](../requirements-to-cad.md) now lists the steps in that order.

## How it was checked

Four new tests: an alias becomes a typed attribute with its source, a formula is resolved, an
unknown alias or a text value fails and writes nothing, and the check warns after a parameter
changes. All 782 doqs tests pass except the known one that expects no FreeCAD on the computer.

<details>
<summary>Technical notes</summary>

- `add_interface.param_attributes()`; `param_rules.nearest_params()` looks in the module, then in
  each parent, because a role module keeps no `default.csv` of its own.
- Units: `interface_rules.PARAM_UNITS` (mm, m, N, Nm, kg, g; none gives `Real`). Micrometre is left
  out: its spelling in the SI package was not confirmed.
- `sysml_rules.add_port_def()` writes the `;` before a `//` comment.

</details>

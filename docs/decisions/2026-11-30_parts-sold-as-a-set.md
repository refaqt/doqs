# ADR-023 — Parts that are sold only as a set

- **Date:** 2026-11-30
- **Status:** Proposed
- **Extends:** [ADR-004 a shared library for parts we buy](2026-09-18_parts-library.md)
- **Works with:** [ADR-005 role modules](2026-09-18_role-modules.md),
  [ADR-006 money leaves the bill of materials](2026-09-18_money-out-of-the-bom.md),
  [ADR-018 a new check warns first](2026-10-07_new-checks-warn-first.md)

Write this file in B2 English. Follow `.agents/rules/communication.md`. Keep official names, file paths, and numbers exact.

## Context

ADR-004 says a library row is **one part number you can order**. A machine's bill of materials
points one row at one library row, and the cost of a design (ADR-006) joins on that one
reference.

Some brands do not sell the parts one by one. THK sells an LM guide as a set: one rail with its
blocks, under one code. `SSR15XV1UU+418LY` is one SSR15X rail of 418 mm with one SSR15XV block.
The number of blocks is part of the code: with two blocks it is `SSR15XV2UU+418LY`, a different
thing to order.

The CAD files do not follow the order code. CADENAS, the portal that hosts the THK models, gives
one STEP file for the rail and one for the block. So `stoq` has two rows today, named after the
two files: `thk/ssr-rail#SSR15X-418LY` and `thk/ssr-xv-block#SSR15XV1UU`. Neither row is
something you can order, and the thing you can order has no row.

Nothing in doqs can say "this order code contains these parts". Without it, a machine has two
bad choices:

- **Two bill of materials lines, rail and block.** The price goes on one line and the other gets
  zero. Nothing says the two must be ordered together. It breaks as soon as the number of blocks
  changes, and it hides what purchasing really orders.
- **One line for the set, with no library row behind it.** `part` stays empty and `brand_pn` is
  typed by hand. The check that the model links the selected part has nothing to compare with.

## Decision

**A set is a library row of its own. A small table lists what is in it. The parts inside keep
their own rows for the geometry and the facts.**

### 1. A set family

A set is a family like any other, with one more file: `bom/contents.csv`.

```
modules/stoq/modules/thk/modules/ssr-set/
├── okh.toml            what this family is; no [[provides-interface]] of its own
├── bom/parts.csv       one row per set order code
└── bom/contents.csv    what each set contains
```

A family is a set family when `bom/contents.csv` exists. `parts.csv` keeps its ten columns, so
every tool that reads a library row reads a set row without a change.

```csv
# modules/thk/modules/ssr-set/bom/parts.csv
pn,description,spec,unit_mass_g,cad,datasheet,terms,revision,status,notes
SSR15XV1UU+418LY,SSR15X rail 418 mm with one SSR15XV block,...,582,,../../docs/datasheets/thk-lm-guide-general-catalog-515-3E.pdf,redistributable,A,active,
```

```csv
# modules/thk/modules/ssr-set/bom/contents.csv
set_pn,part,qty
SSR15XV1UU+418LY,thk/ssr-rail#SSR15X-418LY,1
SSR15XV1UU+418LY,thk/ssr-xv-block#SSR15XV1UU,1
```

| Column | Meaning |
| --- | --- |
| `set_pn` | A `pn` from the same family's `parts.csv` |
| `part` | A row in the same library: `<brand>/<family>#<part number>`, without the library name |
| `qty` | How many of that part are in one set. A whole number. |

Rules for a set row:

- `unit_mass_g` is the sum of the contents, in whole grams. The check recomputes it. A different
  mass in the brand's catalogue goes in `notes`.
- `cad` stays empty. The geometry lives in the contents. A file of the set as one assembly would
  copy the geometry, and the block positions depend on the machine anyway.
- `terms` describes the set row's own files, which is only the datasheet.
- `status` belongs to the set. When the brand stops the set, it gets `eol` like any row.
- A set does not contain another set.

### 2. A part sold only in a set

`status` gains a third value: `set-only`. It means the part exists and has geometry, but the
brand does not sell it alone. The rail and block rows above become `set-only`.

A `set-only` row must appear in at least one `contents.csv`. Its `notes` names the sets it
comes in.

Where a brand also sells the part alone, the row stays `active` and can still be in a set. A HIWIN
rail and block are sold one by one, so HIWIN needs no set family at all.

### 3. A machine buys the set

The bill of materials has **one line for the set**, and none for the parts inside it.

```csv
id,name,spec,category,qty,unit,unit_mass_g,equiv_class,brand,brand_pn,part,notes
B-012,Linear guide,SSR15 rail 418 mm with one block,motion,2,pcs,582,,THK,SSR15XV1UU+418LY,stoq:thk/ssr-set#SSR15XV1UU+418LY,
```

- `qty` counts sets. Two guides are two sets.
- `check_bom_part_refs` gives a warning when a `part` cell points at a `set-only` row, and names
  the sets that contain it.
- The purchase list and the machine mass need no change: they read one row with one mass.
- `doqs use-part` works unchanged for the bill of materials line.

### 4. The model links the parts inside the set

The FreeCAD model of the machine links the rail file and the block file, as it does today. The
check that the model matches the text (`_check_role_document` in `validate_variants.py`) learns
one rule: **when the selected part is a set, the model must link every part in its contents.**
It does not count how many times each part is linked, just as it does not count today.

### 5. Roles and interfaces

A role may select a set: `selected = "thk/ssr-set#SSR15XV1UU+418LY"`. The interfaces that a set
provides are the union of the `[[provides-interface]]` entries of the families of its contents.
So the THK set and a HIWIN choice can be checked against the same role.

A role that compares a set with parts sold one by one has a different number of bill of materials
lines per choice. That is correct: it is what purchasing orders.

### 6. Cost

Nothing changes in the contract of ADR-006. The join key is the `part` cell, and for a set that
is the set reference. A pricing system, such as maqers, keeps one offer per set reference. It
must not offer a price for a `set-only` row, because nobody can buy it.

### 7. Checks

Per ADR-018, the new findings in a machine warn first:

| Check | Where | Level |
| --- | --- | --- |
| Every `contents.csv` row points at a row that exists, in a set family that exists | library | error from day one |
| `set_pn` exists in the same family's `parts.csv`; `qty` is a whole number of at least 1 | library | error from day one |
| A set does not contain a set | library | error from day one |
| A set row's `unit_mass_g` equals the sum of its contents | library | warning |
| A `set-only` row appears in at least one `contents.csv` | library | error from day one |
| A bill of materials `part` points at a `set-only` row | machine | warning |
| A role's model links every part in the selected set | machine | as the existing model check |

The library errors protect the library's own data, so they fail at once, as ADR-018 allows.
They run only in a library's own repository, so no machine pin bump turns red because of them.

## Consequences

- The thing purchasing orders has a row, and a machine's bill of materials names it.
- The rail and block files stay where they are. A set adds a family; it moves nothing. That
  keeps the rule that nothing in a library is ever removed.
- The rail and block rows change `status` from `active` to `set-only`. Their part numbers stay
  the names of the CAD files, which are not order codes; `notes` says so.
- A brand that sells a different number of blocks per rail needs one set row per code. That is
  one row and two lines in `contents.csv`, not a new family.
- `PARTS_STATUS` in `scripts/naming_rules.py` gains `set-only`. Every check that treats
  `status` as `active` or `eol` must accept it.
- `use_part.py` writes one SysML `part def` for a set, as for any library family. The contents
  are not modelled in SysML in the first version.

## Migration

No existing repository breaks. `stoq` has one brand that needs a set today (THK).

1. doqs: add `set-only` to `PARTS_STATUS`, the `contents.csv` checks, the warning in
   `check_bom_part_refs`, and the set rule in `_check_role_document`. Add a set family to the
   test fixtures. Describe `contents.csv` in `docs/parts-library.md` and the `selected` rule in
   `docs/roles.md`.
2. stoq, after the doqs pin moves: add `thk/ssr-set`, set the rail and block rows to `set-only`.
3. A machine buys the set with `doqs use-part --part stoq:thk/ssr-set#SSR15XV1UU+418LY`.

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Two bill of materials lines, the price on one and zero on the other | A hack. Nothing ties the lines together, and it breaks when the number of blocks changes. |
| One line with the set code and an empty `part` cell | Loses the checks: the brand, the mass and the model are no longer compared with the library. |
| An eleventh column `contains` in `parts.csv` | Every library table in every repository would change for a few rows. A list inside one cell is also hard to read and to check. |
| A set as a sub-assembly module in the machine | A brand's order code is library knowledge. Every machine that uses the guide would repeat it. |
| A FreeCAD file of the whole set as the set row's `cad` | Copies the geometry of the contents. Where the blocks sit depends on the machine, so the file is wrong for most uses. |
| Name the rail and block rows after the set code | Two rows with the same `pn` in different families, and neither is the thing you order. |
| The word "kit" | Refaqt sells kits of its own machines. "Set" keeps the two apart. |

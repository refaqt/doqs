# From requirements to CAD

How to design with parts you buy (a guide, an encoder, a motor) so that the brand can change
without changing your design. Read this before you add a bought part that carries requirements.

The decision behind this page is
[ADR-024: generic parts and variants by brand](decisions/2026-11-30_generic-parts-and-variants.md).
It builds on [roles.md](roles.md) (a role module holds the job) and [variants.md](variants.md)
(our own product families).

---

## The rule in one sentence

**Every layer names the job. Only the last layer names the brand.**

```
requirement  →  generic part  →  interface (our side)  →  parameter  →  CAD frame
   STG-05        LinearGuide      BlockMountInterface     guide_block_hole_pitch   IF_block_*_mount
                     ▲
                     │ specialises (:>)
           realisation: HiwinQe15Guide, ThkSsr15xvGuide   ← the only place a brand appears
```

If a brand name appears anywhere left of the realisation, a brand change will touch your design.

---

## The six layers

| Layer | Where | What it holds | Names a brand? |
| --- | --- | --- | --- |
| Requirement | `architecture/<module>.sysml` | `requirement def` with a number and a reason | No |
| Generic part | the role module's `architecture/<job>.sysml` | `abstract part def LinearGuide`: the job, the values the design needs | No |
| Interface | the same file | `port def ..._vN`, written from **our** side: our pocket, our holes, our frame | No |
| Realisation | the role module's `architecture/realisations.sysml` | `part def HiwinQe15Guide :> LinearGuide` with the brand's values and the data sheet page | **Yes** |
| Parameter | `cad/params/default.csv` of the module that owns the numbers, plus one override file per realisation | one alias per value our parts take from a bought part | No |
| CAD | the role module's `cad/<job>.FCStd` | reference geometry and `IF_` frames; the realisation placed on them | Only inside the role document |

### 1. Requirements

Write them first, in SysML, as the skill `sysml-v2` says.
They hold for **any** part that fills the job. A requirement that only one brand can meet is a
sourcing decision written in the wrong place.

### 2. The generic part

One `abstract part def` per job: `LinearGuide`, `LinearEncoder`, `LinearMotor`. Use the words in
the [naming lexicon](naming-lexicon.md). A job that comes as a set has sub-parts: `LinearGuide`
holds the rails and the blocks; `LinearEncoder` holds the scale and the read head.

Its attributes are the values our design needs from **any** part: the height, the envelope, the
hole pattern, the gap. Its `doc` says what the job is, never which product fills it.

### 3. The interface, from our side

A `port def` describes what **our** part offers: a pocket, a hole pattern, a gap, a frame. It is
the same for every brand. When two brands need different values, the interface holds a parameter,
not a number. When they cannot share one interface at all, that is a design change: see
"three kinds of difference" below. More in [architecture/interfaces.md](architecture/interfaces.md).

### 4. A realisation per approved brand

```sysml
// modules/compact-stage/modules/linear-guide/architecture/realisations.sysml
part def HiwinQe15Guide :> LinearGuide {
    doc /* HIWIN EGR15U rail + QEH15SAZAH block. stoq:hiwin/qeh-block. Data sheet page: to check. */
    attribute :>> railToBlockTop = 24 [mm];
    attribute :>> blockHolePitch = 26 [mm];
}
```

Name it `<Brand><Series><Job>` in PascalCase. Only this file may name a brand. A realisation is in
the role's `approved` list only after someone checked it against the requirements, with the maker's
own data sheet (skill `source-documents`).

### 5. Parameters

Every value that our parts take from a bought part becomes a parameter with a generic alias, basis
`catalogue`, and the library reference as its source:

```csv
alias,value,unit,basis,source,description
guide_block_hole_pitch,26,mm,catalogue,stoq:hiwin/qeh-block,Distance between the two screw holes of a guide block
```

The sketches of our parts use the alias. They never hold the typed number. Each realisation has a
sparse override file in its role module, `cad/params/options/<realisation>.csv`, with only the
values that differ. See [architecture/parameters.md](architecture/parameters.md).

### 6. CAD

The role module has its own document, `cad/<job>.FCStd`. It holds the reference geometry of the
job and the `IF_` frames the parent assembly joins to. The frame names follow the port names
([ADR-015](decisions/2026-10-07_port-and-frame-share-a-name.md)). The realisation is placed on
those frames once. The parent never joins to a supplier face.

Until the brand switch inside one document is proven in FreeCAD, use the fallback: one document
per realisation, `cad/<job>-<realisation>.FCStd`, all with the same frame names. The parent links
the one for the active configuration.

---

## Worked example: the compact stage

The compact stage in [refaqt/aqtuator](https://github.com/refaqt/aqtuator) must exist with HIWIN
or THK guides, and with an RSF or a LAMOTION encoder.

```
modules/compact-stage/
├── okh.toml                     [[configuration]] hiwin-rsf, thk-rsf, hiwin-lamotion, thk-lamotion
├── architecture/
│   ├── compact-stage.sysml      requirements, our parts, interfaces; uses LinearGuide, LinearEncoder
│   └── configurations.sysml     variation guide / encoder, and the four configurations
├── cad/params/default.csv       guide_block_hole_pitch, encoder_head_h, encoder_gap, ...
└── modules/
    ├── linear-guide/            role module: [role], [[role.realisation]] hiwin and thk
    │   ├── architecture/linear-guide.sysml        abstract part def LinearGuide
    │   ├── architecture/realisations.sysml        HiwinQe15Guide, ThkSsr15xvGuide
    │   ├── cad/params/options/hiwin.csv, thk.csv
    │   └── cad/linear-guide.FCStd
    └── linear-encoder/          role module: realisations rsf and lamotion
```

What the logs say today. Every number must be checked against the maker's data sheet before use:

| Job | Difference between the brands | Kind |
| --- | --- | --- |
| Guide: HIWIN QEH15SA on EGR15U vs THK SSR15XV on SSR15 | Same holes (2 × M4, 26 mm apart) and the same 24 mm height. The gap under the block (4.0 mm vs 4.5 mm) and the block length differ. | 2: a realisation and an override |
| Encoder: RSF AK MC 15 vs LAMOTION ABS | Head 36 × 13.5 × 14.8 mm vs 36 × 16.5 × 18.4 mm. The parts library records two M3 holes 26 mm apart for both, but a different air gap (0.55 mm vs 0.8 mm) and a different optical centre. | 2 if one pocket fits both heads, else 3 |

A configuration picks one realisation per role:

```toml
# modules/compact-stage/okh.toml
[[configuration]]
name    = "thk-rsf"
options = ["linear-guide#thk", "linear-encoder#rsf"]
```

`resolve_params.py --module modules/compact-stage --configuration thk-rsf` writes the active
`cad/params.csv` from the defaults and the two override files.

---

## Three kinds of difference

| Kind | Example | What to do |
| --- | --- | --- |
| 1. Same interface, same values | Two part numbers that fit the same holes and the same space | One BOM row with an `equiv_class` tag. No realisation. |
| 2. Same interface, other values | The guide above | A realisation and an override file. Design our parts for both (see below). |
| 3. Other interface | A head that no shared pocket can take | A new interface version. If a part we make must change, an option module ([variants.md](variants.md)). |

**Design our parts for every approved brand where you can.** When two brands differ only in
envelope, size the pocket for the larger one, so one base and one carriage fit both. Only when that
hurts stiffness, sealing or machining does our part get two versions.

---

## Recipes

### Add a bought part that carries requirements

1. Write or check the requirements in the parent's `architecture/`.
2. Create the role module:

   ```bash
   python doqs/doqs.py scaffold role modules/compact-stage linear-guide \
       --job LinearGuide --part hiwin/egr-rail#EGR15U418H --realisation hiwin
   ```

   It writes `modules/compact-stage/modules/linear-guide/` with `[role]`, one
   `[[role.realisation]]`, `abstract part def LinearGuide` in the package `LinearGuideRole`, and
   the first brand part in `realisations.sysml`. The templates in
   [templates/role/](../templates/role/role-okh.toml) and [templates/sysml/](../templates/sysml/)
   show the same by hand.
3. Run `doqs use-part ... --job LinearGuide` for each part you buy. It writes the BOM row and the
   manifest entry, puts the brand part in the role's `realisations.sysml`, and makes the parent
   import the role's package. Usages in the parent are typed by the job.
4. Add the parameters with generic aliases. Link the sketches of our parts to them.
5. Run `doqs add-interface`. When one side is the job, the interface and its port go on the
   generic part in the role module: written from our side, the same for every brand. The frame
   goes into the role documents. Give each value of the interface by its alias:
   `--attribute holePitch=guide_block_hole_pitch`. The script copies the value, the unit and the
   source from `cad/params/default.csv`, and the check warns when the parameter changes later.
6. Draw the role document with its `IF_` frames and place the part on them.
7. `python doqs/doqs.py check`.

### Add a brand

1. Check the part against the requirements, with its data sheet. Write down the result.
2. Add a realisation to `realisations.sysml` and the parts to `approved`.
3. Add `[[role.realisation]]` with its override file and, if needed, its document.
4. Add a `variant` in `configurations.sysml` and a `[[configuration]]` in the parent.
5. `python doqs/doqs.py check`.

### Switch a configuration

Run `resolve_params.py` with `--configuration <name>`, sync the parameters into FreeCAD, and
recompute. Nothing above the role changes.

---

## What the checks catch

| Check | Result |
| --- | --- |
| A generic part (abstract, or specialised by others) names a library brand | warning |
| A realisation part is not in `approved`, does not exist, or does not provide the consumed interfaces | error |
| A realisation's override file or document is missing, or the document does not link its parts | error |
| A configuration names a role or realisation that does not exist, or two of one role | error |
| A sketch holds a typed number equal to a `catalogue` parameter of the module | warning; error with `--strict-parametric` |

New checks warn first ([ADR-018](decisions/2026-10-07_new-checks-warn-first.md)).

## Related

- [Roles](roles.md) — the role module, its manifest and its checks
- [Variants](variants.md) — our own product families, lengths and option modules
- [Parts library](parts-library.md) — where the brand parts come from
- [Naming](naming.md) and the [naming lexicon](naming-lexicon.md) — generic names

# ADR-024 — Generic parts from requirements to CAD, and variants by brand

- **Date:** 2026-11-30
- **Status:** Accepted
- **Extends:** [ADR-005 role modules](2026-09-18_role-modules.md),
  [ADR-003 product families](2026-09-15_product-family-variants.md)
- **Works with:** [ADR-004 parts library](2026-09-18_parts-library.md),
  [ADR-013 joints attach to frames](2026-10-06_joints-attach-to-frames.md),
  [ADR-012 every dimension has a reason](2026-10-06_every-dimension-has-a-source.md),
  [ADR-018 a new check warns first](2026-10-07_new-checks-warn-first.md)

## Context

The compact stage in [refaqt/aqtuator](https://github.com/refaqt/aqtuator) must exist in four
versions: HIWIN or THK guides, and an RSF or a LAMOTION encoder. Today the stage cannot switch.

What we found in `modules/compact-stage/` (aqtuator commit `fd7b093`):

| Layer | What it does today | Why a switch is hard |
| --- | --- | --- |
| SysML | `part def GuideRail` says "HIWIN EGR15U". `GuideBlock`, `Forcer`, `ReadHead` and `Scale` name one brand each. | The generic name holds one product. There is no place for a second one. |
| Interfaces | `ReadheadMountInterface_v2` holds RSF values (26 mm holes, 0.55 mm gap, 13.5 mm head). | The interface is written from the bought part, not from our design. |
| Parameters | `cad/params/default.csv` has no guide, encoder or motor value. | The rail spacing, block holes and head pocket are typed values inside the base and carriage sketches. |
| CAD | Bought parts are linked into the stage assembly directly. | There is no guide, encoder or motor document between the stage and the supplier part. |
| BOM | The guide, motor and encoder rows are missing or name one brand. | Nothing says "one of these two". |

The doqs rules already say the right thing in three places:

- [naming.md](../naming.md): name the role in the machine, not the product bought.
- [roles.md](../roles.md) (ADR-005): a role module holds the job; the brand is one line
  (`selected`) that you can change; the parent joins only to the role's reference geometry.
- aqtuator's own `linear-encoder.sysml` says: "The encoder is a job, not a brand."

So the rule is not missing. It did not reach the work. Six reasons:

1. **Roles were written for one case only:** a machine repository that buys one part. The
   compact stage is a product family, and its guide is a part *inside* the family. No page says
   whether that is a role. "When you do not need a role" in roles.md made a bill of materials row
   look like enough.
2. **A role chooses one part. It does not keep two designs alive.** `selected` swaps the brand.
   It does not build a HIWIN stage and a THK stage side by side. ADR-003 option modules do keep
   designs side by side, but they are meant for a different architecture (stepper or servo), not
   for a different brand. The case "same job, two brands, both built" falls between the two.
3. **SysML has no pattern for it.** No doqs page and no skill shows an abstract part with brand
   parts that specialise it, or the SysML v2 `variation` and `variant` keywords. The aqtuator rule
   "add the interface when you add a part" then leads to an interface copied from the part.
4. **The interface check has nothing to compare.** The role check needs `[[provides-interface]]` on
   library parts. No family in `stoq` declares one today.
5. **The CAD rule was never proven.** ADR-005 left one open question: does a parent hold when the
   brand inside a role document changes? Nobody built the test, so people linked supplier parts
   straight into the assembly.
6. **Agents are not sent there.** The table "Read only when the task needs it" in `AGENTS.md`
   has no line for roles. The `sysml-v2` and `freecad` skills do not mention them. Since ADR-022,
   agents read less at the start, so a rule that no route points to is never read.

## Decision

One chain, from the requirement to the CAD. Each layer names the **job**. Only the last layer
names a **brand**.

```
requirement  →  generic part  →  interface (our side)  →  parameter  →  CAD reference geometry
   STG-05         LinearGuide      BlockMountInterface     block_hole_pitch   IF_block_*_mount
                      ▲
                      │ specialises (:>)
              realisation: HiwinQe15Guide, ThkSsr15xvGuide   ← the only place a brand appears
```

### 1. A generic part for every job a bought part fills

In SysML, the job is an `abstract part def` with a generic name: `LinearGuide`, `GuideRail`,
`GuideBlock`, `LinearEncoder`, `EncoderScale`, `ReadHead`, `LinearMotor`, `MotorStator`,
`MotorForcer`. Its `doc` describes the job and never names a brand. Its attributes are the values
our design needs from any part: height, envelope, hole pattern, gap, ratings.

A job that comes as a set has one generic part with sub-parts: `LinearGuide` holds the rails and
the blocks, `LinearEncoder` holds the scale and the head. One brand change then changes one
part.

### 2. The interface is written from our side

A `port def` describes what **our** part offers: the pocket, the holes, the gap, the frame. It is
the same for every brand. When two brands need different holes, the interface holds a parameter,
not a number, and each realisation sets it. If they cannot share one interface at all, the job has
two interfaces and that is a design change (case 3 below).

### 3. A realisation per approved brand

Each approved brand part is a `part def` that specialises the generic part (`:>`) and sets its
values (`:>>`), with the library reference and the data sheet page. Realisations live in their
own file, `architecture/realisations.sysml`, so the generic model never imports a brand. When
the parts library can carry SysML, they move to `stoq`, next to the part data.

### 4. Variants with SysML v2 `variation`

The stage declares each brand choice as a `variation`. A named configuration picks one `variant`
for each. This is standard SysML v2, so any tool can read it.

```sysml
// architecture/compact-stage.sysml — generic, no brand
abstract part def LinearGuide {
    doc /* Guides the carriage on the base. Two rails, four blocks. */
    attribute railToBlockTop : LengthValue;   // rail foot to block top
    attribute blockHolePitch : LengthValue;
    attribute blockLength : LengthValue;      // with the lubrication unit
    port railMount : ~RailMountInterface_v2;
    port blockMount : ~BlockMountInterface_v2;
}

// architecture/realisations.sysml — the only file that names a brand
part def HiwinQe15Guide :> LinearGuide {
    doc /* HIWIN EGR15U rail + QEH15SAZAH+E2 block. stoq:hiwin/qeh-block#... */
    attribute :>> railToBlockTop = 24 [mm];
    attribute :>> blockHolePitch = 26 [mm];
}
part def ThkSsr15xvGuide :> LinearGuide {
    doc /* THK SSR15XV + SSR15 rail (Y). stoq:thk/ssr-xv-block#... */
    attribute :>> railToBlockTop = 24 [mm];
    attribute :>> blockHolePitch = 26 [mm];
}

// architecture/configurations.sysml
part def CompactStage {
    variation part guide : LinearGuide {
        variant part hiwin : HiwinQe15Guide;
        variant part thk : ThkSsr15xvGuide;
    }
    variation part encoder : LinearEncoder {
        variant part rsf : RsfMc15Encoder;
        variant part lamotion : LamotionAbsEncoder;
    }
}
part stageHiwinRsf : CompactStage {
    part :>> guide = guide::hiwin;
    part :>> encoder = encoder::rsf;
}
```

The sketch shows the shape only. It has not been parsed, and the numbers come from the aqtuator
log of 2026-11-24 and must be checked against the data sheets before use.

Requirements trace to the generic part (`satisfy`). Each realisation is checked against them, and
the check is recorded (`verify`, or a log entry that cites the data sheet page). Only a checked
realisation is in `approved`.

### 5. Parameters: one alias per value the design takes from a bought part

Every value our parts take from a bought part becomes a parameter in `cad/params/default.csv`,
with a generic alias (`guide_block_hole_pitch`, `encoder_head_h`, `encoder_gap`), basis
`catalogue` and the library reference as source. The sketches of the base and the carriages use
the alias and never a typed number.

Each realisation has a sparse override file, `cad/params/options/<job>-<brand>.csv`, with only the
values that differ. A configuration is the default file plus one override per job. This is the
"sparse overrides" mechanism of [variants.md](../variants.md), applied to options. It is not a
new model slug: slugs stay for lengths.

### 6. CAD: a role document per job, with fixed frames

Per job, one document `cad/roles/<job>/<job>.FCStd` (for example `linear-guide.FCStd`) holds:

- the reference geometry of the job: a master sketch and the `IF_` frames that the stage
  assembly joins to. The frame names follow the port names (ADR-015).
- a link to the realisation document of each approved brand, placed against those frames once.

The stage assembly joins only to the frames of the role document. It never joins to a supplier
face. A switch changes which realisation is visible and active, then re-runs the parameter sync.

Until the spike in section 9 passes, the fallback from ADR-005 holds: one role document per brand
(`linear-guide-hiwin.FCStd`, `linear-guide-thk.FCStd`), with the same frame names, and a script
re-points the one link in the stage assembly.

### 7. Design our parts for every approved brand where possible

When two brands differ in envelope only, design our part for the larger envelope, so one base and
one carriage fit both. This is the "prefer over-holing a shared carriage" rule of
[variants.md](../variants.md). Only when that hurts stiffness, sealing or machining does the made
part get two versions, and then the choice becomes an ADR-003 option module.

### 8. Three kinds of difference, now with a home each

| Kind | Example | Where it is handled |
| --- | --- | --- |
| 1. Same interface, same envelope | Two part numbers that fit the same holes and space | `equiv_class` on one BOM row. No variant. |
| 2. Same interface, other values | THK SSR15XV vs HIWIN QEH15SA: same holes and height, but 4.5 mm vs 4.0 mm under the block and a longer block | A realisation and a parameter override. Our parts are sized for both. |
| 3. Other interface | RSF head 36 × 13.5 × 14.8 mm vs LAMOTION head 36 × 16.5 × 18.4 mm, if one pocket cannot take both | A new interface version and, if a made part must change, an option module. |

The head sizes come from the `stoq` family manifests. Whether one pocket can take both heads, and
whether the gap and hole positions match, must be checked against both data sheets.

### 9. What doqs must add

| Change | Where | Kind |
| --- | --- | --- |
| A guide page "From requirements to CAD" with this chain and its recipes | `docs/` | Docs |
| A section on abstract parts, realisations and `variation` | skill `sysml-v2` | Kit |
| A route line: "you add, choose or switch a bought part that carries requirements → roles.md" | `AGENTS.md` table (kit template) | Kit |
| Roles inside a family module, not only in a machine repository | `roles.md`, `validate_variants.py` | Docs and check |
| More than one active realisation per role: `[[realisation]]` entries, each with its part and its override file, next to `selected` | role `okh.toml`, `validate_variants.py` | Check |
| `[[provides-interface]]` on the guide, encoder and motor families in `stoq` | `stoq` | Data |
| Close the ADR-005 FreeCAD spike, with the compact stage guide as the test case | `tests/`, ADR-005 | Proof |
| Warn when an abstract `part def` names a brand that is in the parts library | new check, warning first | Check |
| Warn when a sketch value equals a `catalogue` value of a bought part but is not linked to it | fingerprint check, warning first | Check |

## Changed on acceptance

The implementation changed four details of this record. The guide
[From requirements to CAD](../requirements-to-cad.md) describes the result.

- **A role is always its own module**, also inside a family: `modules/<family-module>/modules/<job>/`.
  This reuses the role module of ADR-005 and its checks. The role document is that module's
  `cad/<job>.FCStd`, not `cad/roles/<job>/<job>.FCStd` (section 6). The fallback is
  `cad/<job>-<realisation>.FCStd`.
- **Override files live in the role module**: `cad/params/options/<realisation>.csv`, not in the
  parent (section 5). They override the parameters of the module that owns
  `cad/params/default.csv`.
- **The manifest keys** are `[[role.realisation]]` (`name`, `parts`, `params`, `document`) in the
  role module, and `[[configuration]]` (`name`, `model`, `options`) in the module that owns the
  parameters. An option is written `<role>#<realisation>`.
- **Realisations stay in the role module's `architecture/realisations.sysml`** until the parts
  library can carry SysML.
- **The role's SysML package is `<Job>Role`** (`LinearGuideRole`), so it does not share a name with
  the job's part def. `doqs scaffold role` writes a role module this way, and `doqs use-part --job`
  and `doqs add-interface` write into it when it exists.
- **The two warnings** are in `validate_interfaces.py` (a generic part, or a bought part's part
  def, that names a brand) and in `validate_cad.py` (a typed sketch size equal to a `catalogue`
  parameter; whole numbers below 10 are skipped, because they match by chance). The second reads
  the lines the fingerprint already stores, so the fingerprint format did not change.

## Consequences

- A brand appears in one file per job. The requirements, the interfaces, the parts we make and
  the stage assembly do not change when a brand is added.
- Adding a brand is: a realisation in SysML, an override file, a realisation document placed on
  the frames, a check against the requirements, and a line in `approved`.
- The first migration of the compact stage is real work. The sketches of the base and carriage
  must move from typed values to aliases, and the role documents must be built.
- The SysML `variation` keyword must work in the tools we use (SysON). This must be tested before
  the configuration file is written.
  *Tested on 2026-12-01:* SysON reads `variation` and `variant`. Its released versions lose
  `variant` on export; `syson.py save` puts it back. See [SysON](../syson.md#generic-parts-and-variations).

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| One model slug per brand (`hiwin`, `thk`) | A slug is for numbers on one axis. Brands on two axes give four slugs that mix both. |
| An option module per brand under ADR-003 | Heavy: each needs its own CAD, BOM and assembly guide. Right only when a made part changes (case 3). |
| Keep the brand in the generic `part def` and copy the def for the second brand | Two copies of the same job, and the requirements trace to only one of them. |
| Join the stage to supplier faces and fix the joints after each switch | Face names change when the solid changes (ADR-013). Every switch breaks the assembly. |

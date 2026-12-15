# 2026-12-15 — SolidCraft rebuilt the two carriage parts exactly

**Role(s):** cad

## What happened

We tested SolidCraft 0.65.0 on real parts, as the
[CAD tools review of 24 November](2026-11-24_cad-tools-review.md) proposed. The test ran in a cloud
session with no changes to the environment: `pip install solidcraft` was enough, and the first run
downloaded the 155 MB engine once.

We took two parts of the compact stage in [aqtuator](https://github.com/refaqt/aqtuator):
`carriage-bottom` and `carriage-top`. A script read every sketch, pad, pocket, hole, mirror and
pattern from the FreeCAD files and built the same feature in SolidCraft. This is a rebuild feature by
feature, not a STEP import. After each FreeCAD feature, the script compared the volume in both tools.

The result matches FreeCAD:

| Part | FreeCAD | SolidCraft | Faces (both) |
| --- | --- | --- | --- |
| carriage-bottom | 473,900.85 mm³ | 473,901.05 mm³ | 424 |
| carriage-top | 398,276.653 mm³ | 398,276.653 mm³ | 313 |

The bounding boxes and surface areas also match. The bottom part has 43 FreeCAD features, and the top
part has 26.

We then assembled the two parts in SolidCraft, with the placement from the compact-stage assembly.
The top part's origin sits on the bottom part's `IF_carriage_joint` frame, 27.5 mm above its base.
SolidCraft's interference check found no overlap between the two parts.

![](images/2026-12-15-01.png)

The two parts in SolidCraft, with the top carriage lifted 45 mm.

![](images/2026-12-15-02.png)

A section through the middle of the assembly, across the direction of travel.

![](images/2026-12-15-03.png)

The bottom carriage from below.

**A finding in the FreeCAD model.** In `carriage-bottom`, the hole feature `Hole003` (two counterbored
M3 holes) stores a diameter of 3.4 mm, but FreeCAD builds the holes at 3.6 mm. The fit setting of the
hole (`ThreadFit Medium`) overrides the stored diameter. A drawing or a list that reads the stored
value shows the wrong size.

**What we learned about SolidCraft.**

- Its Python package and its command scripts are easy for an agent to drive. Every command has a
  readable schema, and its error messages name the cause and the fix.
- FreeCAD starts a hole at its sketch plane, even inside the material. SolidCraft starts a hole at the
  nearest face, unless you give `from_position: true`.
- FreeCAD can close a sketch profile with edges it projects from the model. A rebuild must read the
  finished sketch outline, not only the sketch's own curves.

**Limits of this test.**

- The SolidCraft models have no parameters. Sizes are plain numbers, not linked to the `Params` sheet.
  The sketches have no constraints, and the mounting frames (`IF_...`) were not carried over.
- Threads are tap-drill holes with a thread label, as in FreeCAD. They are not modelled threads.
- We did not test SolidCraft's drawings on these parts.
- The SolidCraft files and scripts stayed in the cloud session. They are not saved in any repository.

## Open Questions

- Which diameter does `Hole003` in `carriage-bottom` need: 3.4 mm or 3.6 mm?
- Can a rebuild keep the parameters, so that a change in the `Params` sheet also changes the
  SolidCraft model?

## Next Steps

- Fix or confirm the diameter of `Hole003` in aqtuator.
- Make a SolidCraft drawing of one carriage part, change one size, update the drawing and count the
  broken dimensions. This is still open from the 24 November review.

<details>
<summary>How the rebuild worked</summary>

- FreeCAD 26.3 (`freecadcmd`) read the real `.FCStd` files from the GitHub LFS server, `main` branch
  of aqtuator. The clone without LFS has only pointer files.
- The extractor followed the body's feature chain from the tip. For each pad or pocket it wrote the
  sketch plane, the finished sketch outline (lines, arcs, circles) and the extent along the plane
  normal, taken from the feature's tool shape. That covers "through all" and "up to face" too.
- For each hole it wrote the centre, the direction, the depth, and the counterbore or countersink.
  The bore diameter comes from the built tool shape, not from the `Diameter` property.
- Mirrors, linear patterns and combined transforms became copies of the original operations, so the
  SolidCraft timeline has no mirror or pattern features.
- SolidCraft built each pad or pocket with `sketch.create` on an explicit plane, then
  `solid.extrude`. Holes used `solid.hole` with `from_position: true`, and `measure_from: "position"`
  when the start lies on a face.
- The volume after each FreeCAD feature agreed to within 0.2 mm³ at every step.
- Two SolidCraft features report that they cut nothing. The same two features cut nothing in FreeCAD.
- The assembly used `component.insert_design`. The top part sits at (104, 90, 16.5) mm in the bottom
  part's coordinates, turned −90° about Z. This comes from the placements in
  `modules/compact-stage/cad/assemblies/compact-stage/compact-stage.FCStd`.

</details>

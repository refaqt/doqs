# 2026-12-15 — The checks missed frames outside the Part and redundant joints

## What happened

Two faults in the aqtuator compact stage reached review, and no doqs check caught them
([refaqt/aqtuator#268](https://github.com/refaqt/aqtuator/pull/268) fixed them; the machine's own
note is `docs/mistakes/2026-12-15_frames-outside-part-and-redundant-sliders.md` in that
repository):

1. Two new mounting frames of the base, `IF_preload_bolt_start` and `IF_preload_bolt_end`, were
   added at the top of the part document, beside its Part. The assembly links the base through
   that Part (`base#Part`), so the two bolt joints could not find their frames. FreeCAD reported
   "Reference1 … is bad".
2. One carriage on four guide blocks had four Slider joints and four Fixed joints. FreeCAD marked
   six joints as redundant and conflicting. `solve()` still returned 0.
3. A side issue: `doqs pre-pr` saved every document the window marked as changed. That included
   a part and four parts-library documents that FreeCAD marked only because the assembly loaded
   them. The saves were reverted by hand.

## Why it went wrong

- `validate_cad.py` checked that a joint's frame exists somewhere in the linked file, with an
  `IF_` label. It did not check that the object the link holds (the Part) contains the frame.
- The Part rule covered Bodies only, not frames.
- FreeCAD loads a linked part only partly: the Part and what it needs. A frame outside the Part
  is then not loaded at all. The agent's own test ran in a session where the base was fully open,
  so the references still worked there.
- Nothing opened an assembly in FreeCAD. `solve() == 0` was taken as proof, but consistent
  redundant joints also return 0. FreeCAD 26.3 shows them only through two window commands.
- `pre-pr` trusted the window's "changed" mark. A document loaded through a link can carry that
  mark without a real change.

## What we changed

- `validate_cad.py` fails a frame outside the Part, like a Body, and fails a joint whose frame is
  not inside the object the link holds. `frame()` in `cad_build` moves an old frame into the Part.
- `doqs check --solve` (`validate_assembly.py`) opens each assembly alone in a fresh FreeCADCmd
  process: every reference must resolve and the solve must return 0. When a window answers, the
  window is asked for redundant and conflicting joints. Without one, joints that close a loop are
  warnings. `doqs pre-pr` runs it when a window answers.
- `doqs pre-pr` never saves a partly loaded document or one in a parts library or a submodule. It
  lists the rest and asks before it saves (`--yes` for an agent after the person said yes).

## Prevention rule

**Prove an assembly the way a person opens it: alone, in a fresh session, and with FreeCAD's own
list of redundant joints.** A check in a session where a part is fully open does not count, and
`solve() == 0` is not proof. A check that reads a reference must follow it from the object the
link holds, not from the whole file. A tool that saves for a person lists what it will save and
never saves a file that belongs to another repository.

## Related

- [Assemblies broke after small changes to a part](2026-10-06_joints-on-faces.md)
- [Adding a part crashed the open FreeCAD window](2026-10-22_wrap-crashed-the-open-freecad.md)
- [Short view data broke every joint in an assembly](2026-12-03_short-view-data-broke-the-joints.md)
- [agent-cad.md, Prove an assembly in a fresh session](../agent-cad.md#prove-an-assembly-in-a-fresh-session)

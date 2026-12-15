# 2026-12-03 — Short view data broke every joint in an assembly

## What happened

The aqtuator compact stage assembly was saved headless, with `FreeCADCmd`.
`cad_build.save()` then wrote small view data (`GuiDocument.xml`) into the
file: one entry per object, with only its `Visibility`. That fix came from
[the note of 2026-10-20](2026-10-20_headless-builds-opened-hidden.md).

FreeCAD 1.1 with a window opened the file and reported "Reading failed from
embedded file: GuiDocument.xml". After that, every Python view provider had
the number `1` as its `Proxy`: the Assembly joints (`ViewProviderJoint`,
`ViewProviderGroundedJoint`) and the Fasteners screws (`FSViewProviderTree`).
Each recompute of the assembly then failed on every joint, with
`'int' object has no attribute 'redrawJointPlacements'`. The open session was
repaired by hand. `base.FCStd` and `roller-sleeve.FCStd` held the same short
view data.

A test in a FreeCAD 1.1 window showed two separate causes:

1. The short file had no `Camera` element. FreeCAD needs it at the end of the
   file and stops reading without it. That gives the "Reading failed" message.
2. The short file had no `Proxy` entry for a Python object. Document.xml names
   only the object's class (`JointObject.Joint`), never the class that draws it
   (`JointObject.ViewProviderJoint`). Without the entry, the window gives the
   view provider the number `1`. Adding only the camera did not fix this.

## Why it went wrong

1. The 2026-10-20 fix was tested with Part, Body and frame objects only. No
   Python object was in the test, and nobody recomputed an assembly after it.
2. The fix replaced the whole view data. A headless save drops the old view
   data, and with it the colours, the camera and the `Proxy` classes that
   FreeCAD had saved.

## What we changed

`cad_build.save()` reads the view data from the file before a headless save.
After the save, `write_view_data()` updates that copy: it changes only
`Visibility`, keeps every other setting, removes objects that left the
document, and adds new ones. A new joint or screw gets its `Proxy` from a
small table (`VIEW_PROXIES` in `scripts/cad_rules.py`), read from a file that
FreeCAD 1.1 saved with a window. The `Camera` element is always written.
The tests use a trimmed copy of that file in `tests/fixtures/view-data/`.

## Prevention rule

When a tool writes a part of a `.FCStd` that FreeCAD normally writes, start
from what FreeCAD wrote and change only what you must. Test it in a FreeCAD
window with an assembly that has joints and screws, and recompute it.

## Related

- **Happened again:** [old files kept view data without a Camera](2026-12-15_view-data-without-camera.md).
  The fix above changed new files only.
- [Models built without the FreeCAD window opened hidden](2026-10-20_headless-builds-opened-hidden.md)
- `docs/agent-cad.md`, the section on view data

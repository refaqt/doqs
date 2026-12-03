# View data saved by FreeCAD with a window

`GuiDocument.xml` is the view data of an AQTUATOR assembly, saved by FreeCAD 1.1
with a window. Five of its view providers are kept, unchanged: the Assembly, one
linked part, a grounded joint, a joint and a Fasteners screw. The last three
store a `Proxy` with the Python class that draws them. The `Camera` element is
kept too, because FreeCAD stops reading the file without it.

Tests use it to check that a save without the window keeps these entries. See
`docs/mistakes/2026-12-03_short-view-data-broke-the-joints.md`.

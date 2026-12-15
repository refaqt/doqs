"""Prove an assembly inside FreeCAD: references, solve, redundant joints.

This module runs inside FreeCAD. ``validate_assembly.py`` starts it, once
in a fresh FreeCADCmd process per assembly, and once more in the open
FreeCAD window when one answers. ``check`` returns a dict, and ``main``
prints it as JSON after ``MARKER``.

Why a fresh process: FreeCAD loads a linked part document only partly, the
Part and what it needs. A frame outside the Part is then not loaded at all,
and a joint on it does not resolve. A session where the part is fully open
finds the frame anyway, so a check there proves nothing. See
docs/mistakes/2026-12-15_checks-missed-frames-outside-the-part.md.

What it checks, per assembly in the document:

* every joint reference resolves (``UtilsAssembly.getObject(ref)``);
* the solve returns 0;
* in the window only: the joints that FreeCAD marks as redundant or
  conflicting. Only the GUI commands ``Assembly_SelectRedundantConstraints``
  and ``Assembly_SelectConflictingConstraints`` reach that list in FreeCAD
  26.3, and only with the assembly in edit mode, after a solve;
* the joints that close a loop in the joint graph (``joints_closing_loops``),
  for a caller with no window.

The solve is undone (``solve(True)``, then ``undoSolve()``), so no part
moves. Nothing is saved. Documents the check opened are closed again.
"""
from __future__ import annotations

import json
import os

from cad_rules import ASSEMBLY_TYPE, GROUND, KINEMATIC_JOINTS, joints_closing_loops

MARKER = "DOQS_ASSEMBLY_CHECK="

REDUNDANT_COMMAND = "Assembly_SelectRedundantConstraints"
CONFLICTING_COMMAND = "Assembly_SelectConflictingConstraints"


def _same_path(a: str, b: str) -> bool:
    return bool(a) and os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _joints(assembly) -> list:
    import UtilsAssembly

    group = UtilsAssembly.getJointGroup(assembly)
    return list(group.Group) if group is not None else []


def _resolves(ref) -> bool:
    import UtilsAssembly

    if not ref or len(ref) != 2 or ref[0] is None:
        return False
    try:
        return UtilsAssembly.getObject(ref) is not None
    except Exception:  # noqa: BLE001 - a broken reference raises all kinds of errors
        return False


def references(assembly) -> tuple[list[list[str]], list[tuple[str, str, str]], int]:
    """``(unresolved, edges, joint count)`` for one assembly.

    ``unresolved`` holds ``[joint label, property, sub-name]`` per reference
    that does not resolve. ``edges`` is the joint graph for
    ``joints_closing_loops``: the moving part of each reference, and a
    grounded part joined to ``GROUND``. Suppressed joints do not count.
    """
    unresolved: list[list[str]] = []
    edges: list[tuple[str, str, str]] = []
    count = 0
    for joint in _joints(assembly):
        if getattr(joint, "Suppressed", False):
            continue
        if hasattr(joint, "ObjectToGround"):
            count += 1
            grounded = joint.ObjectToGround
            if grounded is None:
                unresolved.append([joint.Label, "ObjectToGround", ""])
            else:
                edges.append((joint.Label, grounded.Name, GROUND))
            continue
        if not hasattr(joint, "JointType"):
            continue
        count += 1
        parts = []
        for prop in ("Reference1", "Reference2"):
            ref = getattr(joint, prop, None)
            subs = list(ref[1]) if ref and len(ref) == 2 and ref[1] else []
            if not _resolves(ref):
                unresolved.append([joint.Label, prop, subs[0] if subs else ""])
            parts.append(ref[0].Name if ref and ref[0] is not None else None)
        if joint.JointType in KINEMATIC_JOINTS and None not in parts:
            edges.append((joint.Label, parts[0], parts[1]))
    return unresolved, edges, count


def _selection_after(command: str) -> list[str]:
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    Gui.runCommand(command, 0)
    return [obj.Label for obj in Gui.Selection.getSelection()]


def _check_assembly(assembly, window: bool) -> dict:
    unresolved, edges, count = references(assembly)
    entry = {
        "assembly": assembly.Label,
        "joints": count,
        "unresolved": unresolved,
        "loops": joints_closing_loops(edges),
        "solve": None,
        "redundant": None,
        "conflicting": None,
        "note": "",
        "error": "",
    }
    gui_doc = None
    if window:
        import FreeCAD as App
        import FreeCADGui as Gui

        gui_doc = Gui.getDocument(assembly.Document.Name)
        if gui_doc.getInEdit() is not None:
            entry["note"] = ("something is in edit in the FreeCAD window, so the window "
                             "was not asked for redundant joints")
            gui_doc = None
        else:
            App.setActiveDocument(assembly.Document.Name)
            gui_doc.setEdit(assembly)
    try:
        entry["solve"] = int(assembly.solve(True))
        if gui_doc is not None:
            entry["redundant"] = _selection_after(REDUNDANT_COMMAND)
            entry["conflicting"] = _selection_after(CONFLICTING_COMMAND)
    except Exception as exc:  # noqa: BLE001 - report it, then restore the parts
        entry["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            assembly.undoSolve()
        except Exception as exc:  # noqa: BLE001
            entry["error"] = entry["error"] or f"undoSolve failed: {exc}"
        if gui_doc is not None:
            import FreeCADGui as Gui

            Gui.Selection.clearSelection()
            gui_doc.resetEdit()
    return entry


def check(path: str, window: bool = False) -> dict:
    """Check every assembly in the document at ``path``. Saves nothing.

    Uses the document when it is open already, else opens it and closes
    every document that the open brought in. With ``window`` the window is
    asked for redundant and conflicting joints; the person's active
    document and selection come back afterwards.
    """
    import FreeCAD as App

    result = {"file": path, "already_open": False, "partial": [], "assemblies": [], "error": ""}
    before = set(App.listDocuments())
    doc = next((d for d in App.listDocuments().values() if _same_path(d.FileName, path)), None)
    result["already_open"] = doc is not None
    restore = _window_state() if window else None
    try:
        if doc is None:
            doc = App.openDocument(path)
        result["partial"] = sorted(
            os.path.basename(d.FileName) for d in App.listDocuments().values()
            if getattr(d, "Partial", False))
        for obj in doc.Objects:
            if obj.TypeId == ASSEMBLY_TYPE:
                result["assemblies"].append(_check_assembly(obj, window))
    except Exception as exc:  # noqa: BLE001 - one broken file must not hide the others
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if not result["already_open"]:
            for name in list(App.listDocuments()):
                if name not in before:
                    App.closeDocument(name)
        if restore is not None:
            restore()
    return result


def _window_state():
    """A function that puts back the active document and the selection.

    ``App.setActiveDocument`` moves the window's active document too.
    """
    import FreeCAD as App
    import FreeCADGui as Gui

    active = App.ActiveDocument.Name if App.ActiveDocument else None
    selected = [(s.DocumentName, s.ObjectName, list(s.SubElementNames))
                for s in Gui.Selection.getSelectionEx("*")]

    def restore():
        if active and active in App.listDocuments():
            App.setActiveDocument(active)
        Gui.Selection.clearSelection()
        for doc_name, obj_name, subs in selected:
            if doc_name not in App.listDocuments():
                continue
            for sub in subs or [""]:
                try:
                    Gui.Selection.addSelection(doc_name, obj_name, sub)
                except Exception:  # noqa: BLE001 - the object may be gone
                    pass
    return restore


def main(paths, window: bool = False) -> None:
    """Check each file and print one JSON line per file after ``MARKER``."""
    for path in paths:
        print(MARKER + json.dumps(check(path, window)), flush=True)

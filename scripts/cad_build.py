"""Scaffolding for a module's `cad/build_model.py`.

A module's build script supplies `build(doc, params)` — its geometry, and the
reviewable text diff in a pull request where the `.FCStd` is an opaque binary
blob.  Everything around it lives here, because it is identical in every module
and must stay in step with the fingerprint schema in `cad_rules.py`.

Two contexts, one entry point:

*Interactive* — FreeCAD is running and the document is open.  `run()` edits the
document **you are looking at**, in memory, inside a single undo transaction,
and **never saves**.  Your unsaved work survives; one Ctrl+Z reverts the
agent's change; the `.FCStd` on disk is untouched until you press Ctrl+S.

*Headless* — no GUI.  `run()` opens the `.FCStd` from disk, rebuilds, saves,
and writes the fingerprint.  This is the CI path:

    FreeCADCmd cad/build_model.py

A build script ends with `main(build, globals())`, never with an
`if __name__ == "__main__":` guard.  FreeCADCmd 1.1 runs a script with
`__name__` set to the file name without its suffix, so that guard is false and
the run builds nothing, prints nothing and exits 0.  `main()` builds unless the
file is being imported, and a headless run that ends without a finished build
prints an error and exits 1.

Never run the headless path against a document you have open in the GUI:
FreeCAD does not notice that a file changed on disk and the next save from
either side silently overwrites the other (FreeCAD issue #8924).  That is why
the agent drives the interactive path instead, and why `execute_code_headless`
is denied in `.claude/settings.json`.  See `doqs/docs/agent-cad.md`.

FreeCAD is imported lazily inside the functions that need it, so this module
imports cleanly under plain Python and its path handling stays unit-testable.
"""

import atexit
import importlib
import os
import sys
from pathlib import Path

import cad_fingerprint
from cad_rules import (
    BODY_TYPE,
    FRAME_PREFIX,
    FRAME_TYPE,
    JOINT_MODULE,
    OWN_BUILD_SUFFIX,
    PART_TYPE,
    bodies_outside_part,
    frames_outside_part,
    is_assembly_path,
    read_view_data,
    visibility_for,
    write_view_data,
)

#: Builds that finished in this process: rebuilt, checked, fingerprinted. The
#: exit check below reads it.
_builds_done = 0


def _cad_dir(cad_dir=None):
    """The module's `cad/` directory. Defaults to `cwd/cad` (run from the root)."""
    return Path(cad_dir) if cad_dir else Path.cwd() / "cad"


def document_of_script(file):
    """`cad/own/HGR20R1000.build.py` -> `HGR20R1000`; None for `build_model.py`.

    A parts library keeps several own models in one `cad/own/` folder, each
    with its own build script. The script's name says which model it builds.
    """
    name = Path(file).name if file else ""
    if name.endswith(OWN_BUILD_SUFFIX) and len(name) > len(OWN_BUILD_SUFFIX):
        return name[: -len(OWN_BUILD_SUFFIX)]
    return None


def module_cad_dir(start):
    """The module's `cad/` folder at or above `start`.

    A part keeps its build script in `cad/parts/<part>/`, beside its
    `.FCStd`. The parameters it reads still belong to the whole module, in
    `cad/params.csv`. When no ancestor is called `cad`, `start` is returned.
    """
    start = Path(start)
    for base in [start, *start.parents]:
        if base.name == "cad":
            return base
    return start


def params_path(cad_dir=None, document=None, fcstd=None):
    """The parameter file a build reads.

    An own model in a parts library keeps `<pn>.params.csv` next to its
    `<pn>.FCStd`. A machine module keeps one `cad/params.csv`, also for a
    part built from `cad/parts/<part>/build_model.py`.
    """
    directory = _cad_dir(cad_dir)
    candidates = []
    if fcstd:
        candidates.append(Path(fcstd).with_name(Path(fcstd).stem + ".params.csv"))
    if document:
        candidates.append(directory / f"{document}.params.csv")
    candidates.append(directory / "params.csv")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return module_cad_dir(directory) / "params.csv"


def fcstd_path(cad_dir=None, document=None):
    """The .FCStd this build drives: the single one in the module's `cad/`.

    `document` names the stem when a folder keeps more than one.
    """
    directory = _cad_dir(cad_dir)
    candidates = sorted(directory.glob("*.FCStd"))
    if not candidates:
        raise RuntimeError(f"No .FCStd found in {directory}")
    if document:
        named = directory / f"{document}.FCStd"
        if not named.is_file():
            raise RuntimeError(f"No {named.name} in {directory}")
        return named
    if len(candidates) > 1:
        raise RuntimeError(
            f"{len(candidates)} .FCStd files in {directory}; "
            "pass document= to build_model.run()."
        )
    return candidates[0]


def open_document(cad_dir=None, document=None):
    """Return `(document, interactive)`.

    Interactive means a GUI document is already open — the human's document.
    In that case we work on it in memory and never touch the file on disk.
    """
    import FreeCAD

    if getattr(FreeCAD, "GuiUp", False) and FreeCAD.ActiveDocument is not None:
        return FreeCAD.ActiveDocument, True
    path = fcstd_path(cad_dir, document)
    for doc in FreeCAD.listDocuments().values():
        if doc.FileName and Path(doc.FileName) == path:
            return doc, bool(getattr(FreeCAD, "GuiUp", False))
    return FreeCAD.openDocument(str(path)), False


def sheet(doc, name="Params"):
    """The parameter Spreadsheet, whose aliases drive sketch expressions."""
    found = doc.getObjectsByLabel(name)
    if not found:
        raise RuntimeError(
            f"No Spreadsheet named {name!r} in {doc.Name}. "
            "Add one (Spreadsheet workbench) before building."
        )
    return found[0]


def bind(obj, prop, expr):
    """Drive ``obj.<prop>`` by an expression, like ``bind(pad, "Length", "Params.plate_t")``.

    Every size in a model is an expression over the parameter sheet, never a
    typed number. ``validate_cad.py`` reports a typed one. See
    docs/decisions/2026-10-06_every-dimension-has-a-source.md.
    """
    obj.setExpression(prop, expr)
    return obj


def dim(sketch, constraint, expr, name=None):
    """Add a dimension to ``sketch`` and drive it by ``expr``. Returns its index.

    ``constraint`` is a ``Sketcher.Constraint`` such as
    ``Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 1.0)``. Its number only
    seeds the solver: the expression sets the real value. Give a ``name`` when
    another dimension or feature reads this one.
    """
    index = sketch.addConstraint(constraint)
    if name:
        sketch.renameConstraint(index, name)
    sketch.setExpression(f"Constraints[{index}]", expr)
    return index


def tree(doc):
    """``(name, type_id, children)`` for every object, as ``cad_rules`` reads it."""
    return [
        (o.Name, o.TypeId, [c.Name for c in (getattr(o, "Group", None) or [])])
        for o in doc.Objects
    ]


def _set_visible(obj, flag):
    """Show or hide one object, in the file and on screen.

    ``Visibility`` on the object itself is saved in the document, so this also
    works headless, where there is no screen and no view data.
    """
    obj.Visibility = flag
    view = getattr(obj, "ViewObject", None)
    if view is not None:
        view.Visibility = flag


def _show(obj):
    """Show a new container and keep its coordinate system hidden."""
    _set_visible(obj, True)
    origin = getattr(obj, "Origin", None)
    if origin is not None:
        for item in [origin, *(getattr(origin, "OriginFeatures", None) or [])]:
            _set_visible(item, False)


def _hide_frame(obj):
    """Hide a mounting frame with its axes, planes and point.

    Shown, a frame covers the parts in every assembly that links the part.
    Joints still attach to a hidden frame. A person who needs to see one
    selects it and presses the space bar.
    See docs/decisions/2026-12-09_frames-and-joints-saved-hidden.md.
    """
    _set_visible(obj, False)
    for item in getattr(obj, "OriginFeatures", None) or []:
        _set_visible(item, False)


def _is_joint(obj):
    """True for an Assembly joint, grounded joints included."""
    proxy = getattr(obj, "Proxy", None)
    return proxy is not None and type(proxy).__module__ == JOINT_MODULE


def show_new_objects(doc, before):
    """Show what a build created and a person must see; hide the rest.

    Parts, bodies, assemblies, links and imported solids are shown. The
    coordinate system of a container, a mounting frame with its axes and
    planes, and a joint are hidden. ``before`` holds the object names that
    existed before the build. Only new objects change, so an object the
    person showed or hid on purpose keeps that.
    """
    frame_axes = set()
    for obj in doc.Objects:
        if obj.Name in before or obj.TypeId != FRAME_TYPE:
            continue
        frame_axes.update(
            item.Name for item in (getattr(obj, "OriginFeatures", None) or [])
        )
    for obj in doc.Objects:
        if obj.Name in before:
            continue
        if obj.TypeId == FRAME_TYPE:
            _hide_frame(obj)
            continue
        if obj.Name in frame_axes:
            continue
        if _is_joint(obj):
            _set_visible(obj, False)
            continue
        flag = visibility_for(obj.TypeId)
        if flag is not None:
            _set_visible(obj, flag)
        tip = getattr(obj, "Tip", None) if flag else None
        if tip is not None:
            # A visible Body shows nothing while its last feature is hidden.
            _set_visible(tip, True)


def part(doc, label=None):
    """The Part container at the top of this part's tree. Created if missing.

    A part document keeps its Bodies inside a Part, so an Assembly can insert
    and place it as one object. `label` defaults to the document name.
    """
    label = label or doc.Name
    for obj in doc.getObjectsByLabel(label):
        if obj.TypeId == PART_TYPE:
            return obj
    container = doc.addObject(PART_TYPE, "Part")
    container.Label = label
    _show(container)
    return container


def body(doc, label="Body", container=None):
    """A Body inside the Part container. Created if missing.

    An existing Body with this label that no Part holds is moved into the
    container, so an old document is repaired on the next build.
    """
    container = container or part(doc)
    for obj in doc.getObjectsByLabel(label):
        if obj.TypeId == BODY_TYPE:
            if obj.Name in bodies_outside_part(tree(doc)):
                container.addObject(obj)
            return obj
    new = doc.addObject(BODY_TYPE, "Body")
    new.Label = label
    container.addObject(new)
    _show(new)
    return new


def frame(doc, label, x=None, y=None, z=None, angle=None, axis=(0, 0, 1), container=None):
    """A mounting frame in the Part container, placed by expressions. Created if missing.

    Assembly joints attach to these frames, never to a face, an edge or a
    point of the solid. ``label`` starts with ``IF_``, like ``IF_mount_bottom``.
    ``x``, ``y``, ``z`` and ``angle`` are expressions over the parameter sheet,
    like ``"Params.rail_l / 2"``, so the frame moves with the feature it
    belongs to. ``axis`` is the direction the frame turns around. A rerun
    reuses the frame and sets its expressions again. A frame with this label
    that no Part holds is moved into the container.
    See docs/decisions/2026-10-06_joints-attach-to-frames.md.
    """
    if not label.startswith(FRAME_PREFIX):
        raise ValueError(
            f"Mounting frame {label!r} must start with {FRAME_PREFIX!r}, "
            f"like {FRAME_PREFIX}mount_bottom."
        )
    container = container or part(doc)
    found = [o for o in doc.getObjectsByLabel(label) if o.TypeId == FRAME_TYPE]
    if found:
        obj = found[0]
        # An old frame at the top of the document is moved into the Part.
        # Outside it, an assembly that links the Part cannot find the frame.
        if obj.Name in frames_outside_part(tree(doc)):
            container.addObject(obj)
    else:
        obj = doc.addObject(FRAME_TYPE, "Frame")
        obj.Label = label
        container.addObject(obj)
        _hide_frame(obj)
    for name, expr in (("x", x), ("y", y), ("z", z)):
        if expr is not None:
            obj.setExpression(f"Placement.Base.{name}", expr)
    if angle is not None:
        import FreeCAD

        # Set the real angle now, not 0. On a rebuild the expression is the
        # same text as before, so FreeCAD does not evaluate it again on the
        # next recompute: an angle of 0 here would stay 0, and the assembly
        # joints on this frame would read the wrong orientation.
        placement = obj.Placement
        placement.Rotation = FreeCAD.Rotation(
            FreeCAD.Vector(*axis), _angle_in_degrees(obj, angle))
        obj.Placement = placement
        obj.setExpression("Placement.Rotation.Angle", angle)
    return obj


def _angle_in_degrees(obj, expr):
    """The value of the angle expression in degrees, or 0 if FreeCAD cannot read it yet.

    It cannot on a new document, before the first recompute fills the
    parameter sheet. That recompute then evaluates the new expression.
    A number without a unit is in degrees, like in the FreeCAD expression.
    """
    try:
        value = obj.evalExpression(expr)
    except Exception:  # noqa: BLE001 - FreeCAD raises plain Exception types
        return 0.0
    to_unit = getattr(value, "getValueAs", None)
    if to_unit is not None:
        try:
            return float(to_unit("deg"))
        except Exception:  # noqa: BLE001 - a quantity that is not an angle
            return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def check_part_container(doc):
    """Raise when a Body or a frame sits outside a Part container in a part document."""
    if is_assembly_path(Path(doc.FileName or "")):
        return
    loose = bodies_outside_part(tree(doc))
    if loose:
        raise RuntimeError(
            f"Body not inside a Part container: {', '.join(loose)}. "
            "The top object of a part must be a Part. Get the Body with "
            "body(doc) from cad_build, which puts it inside part(doc)."
        )
    loose = frames_outside_part(tree(doc))
    if loose:
        raise RuntimeError(
            f"Mounting frame not inside the Part container: {', '.join(loose)}. "
            "An assembly cannot find it there. Make it with frame(doc, ...) "
            "from cad_build, which puts it inside part(doc)."
        )



def computed_solid_bodies(doc):
    """Labels of the Bodies whose base is a raw solid (`Part::Feature`).

    A raw solid hides its sizes: nobody can change it in FreeCAD, and the
    parameter check cannot see it. Build the part from features instead. An
    imported bought part is the usual reason to keep one.
    """
    found = []
    for obj in doc.Objects:
        if getattr(obj, "TypeId", "") != "PartDesign::Body":
            continue
        base = getattr(obj, "BaseFeature", None)
        if base is not None and getattr(base, "TypeId", "") == "Part::Feature":
            found.append(obj.Label)
    return found


def warn_computed_solids(doc):
    """Print a warning for each Body built on a raw solid."""
    found = computed_solid_bodies(doc)
    if found:
        print(
            f"WARNING: Body built on a raw solid: {', '.join(found)}. "
            "Build it from sketches, Pad, Pocket and Hole with sizes from Params. "
            "Keep a raw solid only when no feature can make the shape, and say "
            "why in the build script."
        )
    return found


def save(doc, path=None):
    """Save `doc`, to `path` when given, so it opens visible in the window.

    Without the window, FreeCAD saves no view data, and the window then opens
    every object hidden. So a save without the window writes that view data
    from the visibility the document stores. It starts from the view data the
    file held before the save, so each Python object (an Assembly joint, a
    screw) keeps its view provider class. Save the fingerprint after this,
    because it records the checksum of the final file.
    """
    headless = not getattr(sys.modules.get("FreeCAD"), "GuiUp", False)
    previous = None
    if headless:
        for source in (path, getattr(doc, "FileName", "")):
            if source and Path(source).is_file():
                previous = read_view_data(Path(source))
                if previous is not None:
                    break
    if path is None:
        doc.save()
    else:
        doc.saveAs(str(path))
    if headless:
        write_view_data(Path(doc.FileName), previous)
    return doc


def run(build_fn, cad_dir=None, document=None):
    """Rebuild via `build_fn`, then fingerprint.

    Saves only when there is no GUI document: an open document is the human's
    to write, and writing it from here is the data-loss path described above.
    """
    global _builds_done
    doc, interactive = open_document(cad_dir, document)
    params = cad_fingerprint.read_params(
        path=params_path(cad_dir, document, getattr(doc, "FileName", "") or None))

    # One transaction means the whole rebuild is a single Ctrl+Z for the human
    # working alongside the agent.
    before = {o.Name for o in doc.Objects}
    doc.openTransaction("agent: build_model")
    try:
        build_fn(doc, params)
        doc.recompute()
        check_part_container(doc)
        warn_computed_solids(doc)
        show_new_objects(doc, before)
    except Exception:
        doc.abortTransaction()
        raise
    doc.commitTransaction()

    failed = [
        o.Name for o in doc.Objects
        if getattr(o, "State", None) and "Invalid" in o.State
    ]
    if failed:
        raise RuntimeError(f"Objects invalid after recompute: {', '.join(failed)}")

    if interactive:
        # Deliberately not saving. The document on disk is the human's to write.
        print(
            f"Rebuilt {doc.Name} in the open GUI document — not saved. "
            "Review it, then save yourself (Ctrl+Z reverts)."
        )
        cad_fingerprint.write(doc, params=params, cad_dir=cad_dir)
    else:
        save(doc)
        cad_fingerprint.write(doc, params=params, cad_dir=cad_dir)
        print(f"Rebuilt and saved {doc.Name}")
    _builds_done += 1
    return doc


def _is_import(namespace, frame=None):
    """True when Python code imports the build script, not when FreeCAD runs it.

    `python file.py`, `runpy` and the FreeCAD console leave `__spec__` unset,
    or give it another name than `__name__`. Those runs always build.

    FreeCADCmd 1.1 runs `freecadcmd build_model.py` as a real import, from
    C++: the module gets a spec with its own name, just like
    `import build_model`. The difference is the caller. A Python import has a
    Python frame that asked for it, outside importlib. FreeCADCmd has none:
    above the script there are only importlib frames.

    ``frame`` is for the tests. By default it is the frame that called us.
    """
    spec = namespace.get("__spec__")
    if spec is None or getattr(spec, "name", None) != namespace.get("__name__"):
        return False
    if frame is None:
        frame = sys._getframe(1)
    while frame is not None and not _is_module_frame(frame, namespace):
        frame = frame.f_back
    if frame is None:
        # The script frame is not on the stack: we cannot tell. Keep the
        # safe answer, so a real import never builds by accident.
        return True
    caller = frame.f_back
    while caller is not None and _is_importlib_frame(caller):
        caller = caller.f_back
    return caller is not None


def _is_module_frame(frame, namespace):
    """True for the frame that runs the top level of the script with this namespace."""
    return frame.f_globals is namespace and frame.f_code.co_name == "<module>"


def _is_importlib_frame(frame):
    """True for a frame inside importlib: the frozen bootstrap or the package."""
    filename = frame.f_code.co_filename
    if filename.startswith("<frozen importlib"):
        return True
    package = Path(importlib.__file__).resolve().parent
    try:
        return Path(filename).resolve().parent == package
    except (OSError, ValueError):
        return False


def main(build_fn, namespace, cad_dir=None, document=None):
    """The last line of every build script: `main(build, globals())`.

    It builds unless the script is being imported. It does not look at
    `__name__ == "__main__"`, because FreeCADCmd 1.1 sets `__name__` to the
    file name, so that test is false and the run quietly builds nothing.
    """
    if _is_import(namespace):
        return None
    file = namespace.get("__file__")
    if cad_dir is None and file:
        cad_dir = Path(file).resolve().parent
    return run(build_fn, cad_dir=cad_dir, document=document or document_of_script(file))


def _fail_if_nothing_built():
    """At the end of a headless run: no finished build is an error, not silence."""
    if _builds_done:
        return
    print(
        "ERROR: this FreeCADCmd run built nothing. Nothing was rebuilt, saved or "
        "fingerprinted. If an error is printed above, fix it. If not, the build "
        "script never called main(build, globals()): copy the last lines of "
        "doqs/templates/cad/build_model.py into it.",
        file=sys.stderr,
    )
    sys.stdout.flush()
    sys.stderr.flush()
    # FreeCADCmd does not always pass on a failure as an exit code, so leave
    # with one ourselves.
    os._exit(1)


def _arm_exit_check():
    """Watch a headless FreeCAD run that imports this module.

    Only there: a GUI session runs many builds and many other things, and plain
    Python (the test suite) has no FreeCAD at all.
    """
    freecad = sys.modules.get("FreeCAD")
    if freecad is None or getattr(freecad, "GuiUp", False):
        return
    atexit.register(_fail_if_nothing_built)


_arm_exit_check()

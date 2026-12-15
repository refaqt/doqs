"""Geometric fingerprints and agent-CAD guard rules for FreeCAD documents.

A **fingerprint** is a small JSON file recording what a model measures — bounding
box, volume, area, centre of mass, topology counts — for every shaped object in a
document.  It is written by ``doqs/scripts/cad_fingerprint.py`` (inside FreeCAD) and
read back here, where FreeCAD is not available.

It exists because agents need to check their own work.  A screenshot of a model
costs thousands of tokens and still cannot answer "is this 500 mm long"; a
fingerprint diff costs tens of tokens and answers exactly that.  The same file
doubles as a geometric regression gate: a change that moves a volume by 40%
fails CI whether or not anyone thought to look at the render.

Values are rounded to a fixed significance so OCCT's last-bit variation between
runs and platforms does not produce a diff on every rebuild.  See
``docs/agent-cad.md``.
"""
from __future__ import annotations

import hashlib
import zipfile
import re
import xml.etree.ElementTree as ET
import json
import math
from pathlib import Path

#: Bumped when the on-disk fingerprint layout changes incompatibly.
FINGERPRINT_SCHEMA = 1

FINGERPRINT_SUFFIX = ".fingerprint.json"

#: The build script of one own model in a parts library:
#: `cad/own/<pn>.build.py` builds `cad/own/<pn>.FCStd`. Several own models
#: share one folder, so each script carries the part number in its name.
OWN_BUILD_SUFFIX = ".build.py"

#: Significant figures kept for every float. OCCT recomputes are not bit-stable
#: across platforms; six figures is far tighter than any real design change and
#: loose enough to absorb that noise.
SIG_FIGURES = 6

#: Magnitudes below this are float noise around zero and snap to 0.0.
ZERO_FLOOR = 1e-9

#: FreeCAD MCP tools that write a `.FCStd` on disk behind an open GUI document.
#: Denying them by bare name removes them from the agent's context entirely.
#: ``docs/agent-cad.md`` explains why these two and no others.
DENIED_MCP_TOOLS = (
    "mcp__freecad__execute_code_headless",
    "mcp__freecad__reload_document",
)

#: Datum and origin objects carry a Shape but no meaningful geometry.
SKIPPED_TYPE_PREFIXES = (
    "App::Origin",
    "App::Line",
    "App::Plane",
    # An origin's point was missing here while its line and its plane were on
    # the list, so every document measured its origin points. A vertex has no
    # mass and nothing worth fingerprinting.
    "App::Point",
    "App::Placement",
    "PartDesign::CoordinateSystem",
    "PartDesign::Line",
    "PartDesign::Plane",
    "PartDesign::Point",
    # The same datums made in a Part container instead of a Body. A mounting
    # frame is one of these.
    "Part::LocalCoordinateSystem",
    "Part::DatumLine",
    "Part::DatumPlane",
    "Part::DatumPoint",
)


class FingerprintError(Exception):
    """Raised for a malformed, missing, or schema-mismatched fingerprint."""


def round_sig(value: float, sig: int = SIG_FIGURES) -> float:
    """Round to ``sig`` significant figures, snapping float noise to zero."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise FingerprintError(f"not a number: {value!r}")
    value = float(value)
    if not math.isfinite(value):
        raise FingerprintError(f"non-finite measurement: {value!r}")
    if abs(value) < ZERO_FLOOR:
        return 0.0
    digits = -int(math.floor(math.log10(abs(value)))) + (sig - 1)
    return round(value, digits)


def normalise(data):
    """Recursively round every float in a fingerprint payload."""
    if isinstance(data, bool) or data is None or isinstance(data, (str, int)):
        return data
    if isinstance(data, float):
        return round_sig(data)
    if isinstance(data, dict):
        return {k: normalise(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [normalise(v) for v in data]
    raise FingerprintError(f"cannot normalise {type(data).__name__}")


#: The first line of every Git LFS pointer file (the LFS specification, v1).
LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/v1"

#: The LFS specification keeps pointer files below this size.
LFS_POINTER_MAX_BYTES = 1024

#: How many placeholders a grouped warning names before it says "and N more".
LFS_NAMES_SHOWN = 3


def is_lfs_pointer(path: Path) -> bool:
    """True for a Git LFS placeholder: the small text file left without `git lfs pull`.

    A clone made without LFS content (for example a cloud session, which must
    not spend LFS bandwidth) has these in place of CAD files. Their checksum
    can never match, so the checks skip them and warn instead. CI runs
    `git lfs pull` first, so it still checks the real files.
    """
    try:
        if path.stat().st_size >= LFS_POINTER_MAX_BYTES:
            return False
        with open(path, "rb") as f:
            return f.read(len(LFS_POINTER_PREFIX)) == LFS_POINTER_PREFIX
    except OSError:
        return False


def lfs_placeholder_warning(paths: list[str], what: str) -> str:
    """One short line for every placeholder a check skipped.

    ``what`` names the value that was not compared, for example "checksum".
    """
    paths = sorted(paths)
    shown = ", ".join(paths[:LFS_NAMES_SHOWN])
    more = len(paths) - LFS_NAMES_SHOWN
    if more > 0:
        shown += f" and {more} more"
    if len(paths) == 1:
        return (f"{shown} is a Git LFS placeholder, so its {what} was not checked. "
                "CI checks it after git lfs pull.")
    return (f"{len(paths)} files are Git LFS placeholders, so their {what}s were "
            f"not checked: {shown}. CI checks them after git lfs pull.")


def file_digest(path: Path) -> str:
    """SHA-256 of a file, used to tie a fingerprint to the bytes it describes."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(131072), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint_path(fcstd: Path) -> Path:
    """`cad/rail.FCStd` -> `cad/rail.fingerprint.json`."""
    return fcstd.with_suffix("").with_name(fcstd.stem + FINGERPRINT_SUFFIX)


def write_fingerprint(path: Path, data: dict) -> dict:
    """Normalise and write a fingerprint as stable, diff-friendly JSON."""
    payload = normalise(data)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return payload


def measured_nothing(payload: dict) -> bool:
    """True when every object in a fingerprint run failed to be measured.

    A document with no geometry at all — a spreadsheet, say — measures zero
    objects and reports zero errors, which is correct and must stay quiet. The
    case worth shouting about is zero measured *and* something failed: the file
    then describes no geometry while looking like a finished result. That is how
    the tool wrote empty fingerprints for every real model without anyone
    noticing.
    """
    return not payload.get("objects") and bool(payload.get("errors"))


def load_fingerprint(path: Path) -> dict:
    """Read a fingerprint, rejecting a layout this DOQS version cannot compare."""
    if not path.is_file():
        raise FingerprintError(f"no fingerprint at {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        raise FingerprintError(f"{path}: invalid JSON ({err})") from err
    if not isinstance(data, dict):
        raise FingerprintError(f"{path}: expected a JSON object")
    schema = data.get("schema")
    if schema != FINGERPRINT_SCHEMA:
        raise FingerprintError(
            f"{path}: schema {schema!r}, expected {FINGERPRINT_SCHEMA}. "
            "Rebuild with cad/build_model.py."
        )
    return data


def _diff_value(label: str, old, new, out: list[str]) -> None:
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(set(old) | set(new)):
            _diff_value(f"{label}.{key}", old.get(key), new.get(key), out)
        return
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        for i, (o, n) in enumerate(zip(old, new)):
            _diff_value(f"{label}[{i}]", o, n, out)
        return
    if old != new:
        out.append(f"{label}: {old!r} -> {new!r}")


def compare_fingerprints(old: dict, new: dict) -> list[str]:
    """Human-readable differences between two fingerprints.

    The output is what an agent reads instead of a screenshot, so it names the
    object and field that moved rather than dumping both documents.
    """
    diffs: list[str] = []
    old_objs = old.get("objects", {})
    new_objs = new.get("objects", {})
    for name in sorted(set(old_objs) - set(new_objs)):
        diffs.append(f"{name}: removed")
    for name in sorted(set(new_objs) - set(old_objs)):
        diffs.append(f"{name}: added")
    for name in sorted(set(old_objs) & set(new_objs)):
        _diff_value(name, old_objs[name], new_objs[name], diffs)
    _diff_value("params", old.get("params", {}), new.get("params", {}), diffs)
    return diffs


def missing_guard_rules(settings: dict) -> list[str]:
    """Denied MCP tools absent from a parsed `.claude/settings.json`.

    The deny list is what keeps an agent from writing a `.FCStd` behind an open
    GUI document, so its absence is a validation failure, not a warning.
    """
    permissions = settings.get("permissions")
    deny = permissions.get("deny", []) if isinstance(permissions, dict) else []
    present = set(deny) if isinstance(deny, list) else set()
    return [tool for tool in DENIED_MCP_TOOLS if tool not in present]


def hook_is_registered(settings: dict) -> bool:
    """True if `.claude/settings.json` runs a session-start script.

    The hook file on disk does nothing on its own: the settings file is what
    starts it. A repository with the file but no registration looks set up and
    is not, which is the quietest way to lose the tooling submodules.
    """
    hooks = settings.get("hooks")
    entries = hooks.get("SessionStart", []) if isinstance(hooks, dict) else []
    if not isinstance(entries, list):
        return False
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for hook in entry.get("hooks", []):
            if not isinstance(hook, dict):
                continue
            if str(hook.get("command", "")).rstrip().endswith("session-start.sh"):
                return True
    return False


#: An external link inside a FreeCAD document. A .FCStd is a zip whose
#: Document.xml records each link to another document as an XLink with the
#: path it points at. Reading it needs no FreeCAD, which matters because a
#: validator must run in CI where FreeCAD is not installed.
_XLINK_FILE = re.compile(r'<XLink\b[^>]*\bfile="([^"]+)"')


def document_links(fcstd: Path) -> list[str]:
    """Paths this document links to, as written inside it.

    Returns an empty list for a file that is not a readable FreeCAD document,
    so a stub or a partial download reports "links to nothing" rather than
    crashing a gate.
    """
    try:
        with zipfile.ZipFile(fcstd) as archive:
            xml = archive.read("Document.xml").decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, KeyError, OSError):
        return []
    return _XLINK_FILE.findall(xml)


def links_resolve_to(fcstd: Path, target: Path) -> bool:
    """True when this document links the given file.

    Link paths are written relative to the document, and FreeCAD is configured
    to keep them that way so a clone elsewhere still resolves.
    """
    target = target.resolve()
    for link in document_links(fcstd):
        try:
            if (fcstd.parent / link).resolve() == target:
                return True
        except OSError:
            continue
    return False


#: The container an Assembly inserts and places. A part document keeps its
#: Bodies inside one, so the top object of the tree is a Part, not a Body.
PART_TYPE = "App::Part"
BODY_TYPE = "PartDesign::Body"

#: An assembly document is exempt: its master sketches live in a Body inside a
#: plain Group. See docs/decisions/2026-06-24_freecad-master-sketches-body.md.
ASSEMBLY_TYPE = "Assembly::AssemblyObject"

#: A mounting frame: a named coordinate system inside a part's Part container.
#: Assembly joints attach to these, never to a face, an edge or a point.
#: See docs/decisions/2026-10-06_joints-attach-to-frames.md.
FRAME_TYPE = "Part::LocalCoordinateSystem"

#: A solid that came from a supplier's STEP file, as the GUI importer makes it.
IMPORTED_SOLID_TYPE = "Part::Feature"

#: Objects a person must see when a build creates them: the part, its Body,
#: the assembly, the links an assembly uses to hold its parts, and an imported
#: solid. A headless build writes no view data, so without this they open
#: hidden.
SHOWN_TYPES = (PART_TYPE, BODY_TYPE, ASSEMBLY_TYPE, "App::Link", IMPORTED_SOLID_TYPE)

#: The coordinate system of a Part, a Body or an Assembly: its axes, planes and
#: point. FreeCAD keeps them hidden, and so does a build.
ORIGIN_TYPES = ("App::Origin", "App::Line", "App::Plane", "App::Point")

#: Objects a build saves hidden. A mounting frame, with its axes and planes,
#: covers the parts in every assembly that links the part.
#: See docs/decisions/2026-12-09_frames-and-joints-saved-hidden.md.
HIDDEN_TYPES = ORIGIN_TYPES + (FRAME_TYPE,)


def visibility_for(type_id: str):
    """True to show a new object, False to hide it, None to leave it as it is.

    None covers sketches and in-between features, which FreeCAD hides on
    purpose once a later feature uses them.
    """
    if type_id in SHOWN_TYPES:
        return True
    if type_id in HIDDEN_TYPES:
        return False
    return None


#: The part of a `.FCStd` that holds what the FreeCAD window shows. A save
#: without the window (FreeCADCmd) does not write it, and the window then opens
#: every object hidden, whatever `Visibility` says in Document.xml.
#: See docs/mistakes/2026-10-20_headless-builds-opened-hidden.md.
VIEW_DATA = "GuiDocument.xml"


def saved_visibility(fcstd: Path) -> list[tuple[str, bool]]:
    """``(name, visible)`` for every object that stores a ``Visibility``.

    Read from Document.xml, so no FreeCAD is needed. Empty for a file that is
    not a readable FreeCAD document.
    """
    data = _object_data(fcstd)
    if data is None:
        return []
    _, objects = data
    states = []
    for obj in objects:
        for prop in obj.findall("./Properties/Property"):
            if prop.get("name") == "Visibility":
                flag = prop.find("Bool")
                if flag is not None:
                    states.append((obj.get("name", ""), flag.get("value") == "true"))
                break
    return states


#: The view provider class that FreeCAD with a window pairs with a Python
#: object, by the object's own ``(module, class)`` in Document.xml. Document.xml
#: names only the object's class, so a file saved without the window cannot
#: tell which class draws it. Without this entry the window gives the object's
#: view provider the number 1 as its ``Proxy``, and every Assembly recompute
#: then fails on the joints. Read from a file saved by FreeCAD 1.1 with a window.
#: See docs/mistakes/2026-12-03_short-view-data-broke-the-joints.md.
VIEW_PROXIES = {
    ("JointObject", "Joint"): ("JointObject", "ViewProviderJoint"),
    ("JointObject", "GroundedJoint"): ("JointObject", "ViewProviderGroundedJoint"),
    ("FastenersCmd", "FSScrewObject"): ("FastenersCmd", "FSViewProviderTree"),
}

#: What the view providers above save as their state: JSON ``null``, base64.
_EMPTY_PROXY_STATE = "bnVsbA=="


def _object_proxies(fcstd: Path) -> dict[str, tuple[str, str]]:
    """``{name: (module, class)}`` of every Python object in Document.xml."""
    data = _object_data(fcstd)
    if data is None:
        return {}
    _, objects = data
    found = {}
    for obj in objects:
        for prop in obj.findall("./Properties/Property"):
            if prop.get("name") == "Proxy":
                python = prop.find("Python")
                if python is not None and python.get("module"):
                    found[obj.get("name", "")] = (python.get("module"), python.get("class", ""))
                break
    return found


def _set_visibility(provider, visible: bool) -> None:
    """Set the ``Visibility`` of one view provider element, adding it if needed."""
    props = provider.find("Properties")
    if props is None:
        props = ET.SubElement(provider, "Properties", Count="0")
    for prop in props.findall("Property"):
        if prop.get("name") == "Visibility":
            flag = prop.find("Bool")
            if flag is None:
                flag = ET.SubElement(prop, "Bool")
            flag.set("value", "true" if visible else "false")
            return
    prop = ET.SubElement(
        props, "Property", name="Visibility", type="App::PropertyBool", status="1"
    )
    ET.SubElement(prop, "Bool", value="true" if visible else "false")
    props.set("Count", str(len(props.findall("Property"))))


def _new_provider(name: str, view_proxy):
    """A view provider element for an object the old view data does not know."""
    provider = ET.Element("ViewProvider", name=name)
    props = ET.SubElement(provider, "Properties", Count="0")
    if view_proxy is not None:
        prop = ET.SubElement(
            props, "Property", name="Proxy", type="App::PropertyPythonObject", status="1"
        )
        ET.SubElement(
            prop, "Python", value=_EMPTY_PROXY_STATE, encoded="yes",
            module=view_proxy[0], **{"class": view_proxy[1]},
        )
        props.set("Count", "1")
    return provider


def _parse_view_data(previous):
    """The root of earlier view data, or ``None`` when it cannot be used."""
    if not previous:
        return None
    try:
        root = ET.fromstring(previous)
    except ET.ParseError:
        return None
    if root.tag != "Document" or root.get("SchemaVersion") != "1":
        return None
    if root.find("ViewProviderData") is None:
        return None
    return root


def view_data_xml(states, previous=None, proxies=None, names=None) -> str:
    """View data that makes the window show what Document.xml says.

    ``states`` is ``(name, visible)`` for every object, in document order.
    ``previous`` is the view data the file held before a save without the
    window, as bytes or text. Its view providers are kept whole, with their
    ``Proxy``, colours and other settings: only ``Visibility`` changes.
    Objects it does not know get a view provider with ``Visibility`` and, for
    a Python object in ``VIEW_PROXIES``, the ``Proxy`` the window needs.
    ``proxies`` is ``{name: (module, class)}`` of the Python objects.
    ``names`` lists every object in the document: an object without a
    ``Visibility`` keeps its old view provider as it is. Objects that left the
    document lose their view provider.

    The ``Camera`` element is always there: FreeCAD stops reading the file
    without it ("Reading failed from embedded file: GuiDocument.xml").
    """
    proxies = proxies or {}
    root = _parse_view_data(previous)
    if root is None:
        root = ET.Element("Document", SchemaVersion="1")
        ET.SubElement(root, "ViewProviderData", Count="0")
    providers = root.find("ViewProviderData")
    old = {vp.get("name"): vp for vp in providers.findall("ViewProvider")}
    for vp in list(providers):
        providers.remove(vp)
    shown = dict(states)
    order = [name for name, _ in states]
    order += [name for name in names or () if name not in shown and name in old]
    for name in order:
        provider = old.get(name)
        if provider is None:
            provider = _new_provider(name, VIEW_PROXIES.get(proxies.get(name)))
        if name in shown:
            _set_visibility(provider, shown[name])
        providers.append(provider)
    providers.set("Count", str(len(order)))
    if root.find("Camera") is None:
        ET.SubElement(root, "Camera", settings="")
    return "<?xml version='1.0' encoding='utf-8'?>\n" + ET.tostring(root, encoding="unicode")


def has_view_data(fcstd: Path) -> bool:
    """True when the window will read view data from this file."""
    try:
        with zipfile.ZipFile(fcstd) as archive:
            return VIEW_DATA in archive.namelist()
    except (zipfile.BadZipFile, OSError):
        return False


def read_view_data(fcstd: Path):
    """The view data a `.FCStd` holds now, as bytes, or ``None``.

    Read it before a save without the window, because that save drops it.
    """
    try:
        with zipfile.ZipFile(fcstd) as archive:
            return archive.read(VIEW_DATA)
    except (zipfile.BadZipFile, KeyError, OSError):
        return None


def write_view_data(fcstd: Path, previous=None) -> int:
    """Write view data into a `.FCStd` saved without the window. Returns the count.

    The visibility comes from the file's own Document.xml, so the window shows
    exactly what the build set. ``previous`` is the view data from before the
    save (see ``read_view_data``); without it, the view data in the file is
    used. That view data is updated, not replaced, so each Python object keeps
    the view provider class FreeCAD saved for it. Every other part of the file
    is copied unchanged.
    """
    fcstd = Path(fcstd)
    states = saved_visibility(fcstd)
    if not states:
        return 0
    if previous is None:
        previous = read_view_data(fcstd)
    names = list((_object_data(fcstd) or ({}, []))[0])
    xml = view_data_xml(states, previous, _object_proxies(fcstd), names)
    tmp = fcstd.with_name(fcstd.name + ".tmp")
    with zipfile.ZipFile(fcstd) as source, zipfile.ZipFile(
        tmp, "w", zipfile.ZIP_DEFLATED
    ) as target:
        for item in source.infolist():
            if item.filename != VIEW_DATA:
                target.writestr(item, source.read(item.filename))
        target.writestr(VIEW_DATA, xml)
    tmp.replace(fcstd)
    return len(states)


#: An Assembly joint is a Python object made by this module of FreeCAD 1.1
#: (``JointObject.py``), grounded joints included.
JOINT_MODULE = "JointObject"

#: The folder of an Assembly that holds its joints.
JOINT_GROUP_TYPE = "Assembly::JointGroup"


def _link_list(obj, name: str) -> list[str]:
    """The object names in one link-list property of an ObjectData element."""
    for prop in obj.findall("./Properties/Property"):
        if prop.get("name") == name:
            return [link.get("value", "") for link in prop.iter("Link")]
    return []


def frames_and_joints(fcstd: Path) -> list[tuple[str, str, list[str]]]:
    """``(name, what, parts)`` for every frame and joint, in document order.

    ``what`` is ``"frame"`` or ``"joint"``. ``parts`` are the names that must
    be hidden for it: a frame and the axes, planes and point it lists in
    ``OriginFeatures`` (not in ``Group``), or the joint alone. A joint is a
    Python object of ``JOINT_MODULE``, or any object in a ``JOINT_GROUP_TYPE``.
    Read from Document.xml, so no FreeCAD is needed. Empty for an unreadable
    file. See docs/decisions/2026-12-09_frames-and-joints-saved-hidden.md.
    """
    data = _object_data(fcstd)
    if data is None:
        return []
    types, objects = data
    proxies = _object_proxies(fcstd)
    in_joint_group: set[str] = set()
    for obj in objects:
        if types.get(obj.get("name", "")) == JOINT_GROUP_TYPE:
            in_joint_group.update(_link_list(obj, "Group"))
    found: list[tuple[str, str, list[str]]] = []
    for obj in objects:
        name = obj.get("name", "")
        if types.get(name) == FRAME_TYPE:
            found.append((name, "frame", [name, *_link_list(obj, "OriginFeatures")]))
        elif proxies.get(name, ("", ""))[0] == JOINT_MODULE or name in in_joint_group:
            found.append((name, "joint", [name]))
    return found


def _view_visibility(view_data: bytes) -> dict[str, bool]:
    """``{name: visible}`` from view data, for each provider that stores it."""
    try:
        root = ET.fromstring(view_data)
    except ET.ParseError:
        return {}
    shown: dict[str, bool] = {}
    for provider in root.iter("ViewProvider"):
        for prop in provider.findall("./Properties/Property"):
            if prop.get("name") == "Visibility":
                flag = prop.find("Bool")
                if flag is not None:
                    shown[provider.get("name", "")] = flag.get("value") == "true"
                break
    return shown


def shown_in_window(fcstd: Path) -> dict[str, bool]:
    """``{name: visible}`` as the FreeCAD window shows the saved file.

    The window reads the view data. An object the view data does not cover,
    or a file without view data, falls back to Document.xml.
    """
    shown = dict(saved_visibility(fcstd))
    view_data = read_view_data(fcstd)
    if view_data:
        shown.update(_view_visibility(view_data))
    return shown


def visible_frames_and_joints(fcstd: Path) -> list[str]:
    """One line per frame or joint that the window shows, in any part.

    A hidden frame whose axes are visible still covers the parts, so it is
    reported with the number of its items that show.
    """
    shown = shown_in_window(fcstd)
    labels = object_labels(fcstd)
    lines: list[str] = []
    for name, what, parts in frames_and_joints(fcstd):
        visible = [part for part in parts if shown.get(part)]
        if not visible:
            continue
        label = labels.get(name, name)
        items = len([part for part in visible if part != name])
        if what == "joint":
            lines.append(f"joint {label!r} is visible")
        elif not items:
            lines.append(f"frame {label!r} is visible")
        elif name in visible:
            lines.append(f"frame {label!r} and {items} of its axes, planes and point are visible")
        else:
            lines.append(f"frame {label!r} is hidden, but {items} of its axes, planes and "
                         "point are visible")
    return lines


#: The ``Visibility`` flag inside one element, as FreeCAD writes it.
_VISIBLE_FLAG = re.compile(r'(<Property name="Visibility"[^>]*>\s*<Bool value=")true(")')


def _hide_in_xml(text: str, tag: str, names, start: int = 0) -> tuple[str, int]:
    """Set ``Visibility`` to false for the named elements. Nothing else changes.

    The text is edited in place, not parsed and written again, so every other
    byte stays as FreeCAD wrote it. ``start`` skips a leading part of the file:
    the list of objects in Document.xml repeats each name without properties.
    """
    changed = 0
    for name in names:
        opening = text.find(f'<{tag} name="{name}"', start)
        if opening < 0:
            continue
        tag_end = text.find(">", opening)
        if tag_end < 0 or text[tag_end - 1] == "/":
            # An empty element holds no flag; the next closing tag is another's.
            continue
        closing = text.find(f"</{tag}>", opening)
        if closing < 0:
            continue
        element, count = _VISIBLE_FLAG.subn(r"\1false\2", text[opening:closing], count=1)
        if count:
            text = text[:opening] + element + text[closing:]
            changed += count
    return text, changed


def hide_frames_and_joints(fcstd: Path) -> int:
    """Hide every frame, its axes and planes, and every joint. Returns the count.

    Only the ``Visibility`` flags of those objects change, in Document.xml and
    in the view data. Every other entry of the zip is copied unchanged. A file
    with nothing to hide is not written at all, so its digest stays the same.
    """
    fcstd = Path(fcstd)
    names = [part for _, _, parts in frames_and_joints(fcstd) for part in parts]
    if not names:
        return 0
    with zipfile.ZipFile(fcstd) as source:
        entries = [(item, source.read(item.filename)) for item in source.infolist()]
    changed = 0
    replaced: dict[str, bytes] = {}
    for item, data in entries:
        if item.filename == "Document.xml":
            text = data.decode("utf-8")
            text, count = _hide_in_xml(text, "Object", names, max(text.find("<ObjectData"), 0))
        elif item.filename == VIEW_DATA:
            text, count = _hide_in_xml(data.decode("utf-8"), "ViewProvider", names)
        else:
            continue
        if count:
            replaced[item.filename] = text.encode("utf-8")
            changed += count
    if not replaced:
        return 0
    _write_entries(fcstd, entries, replaced)
    return changed


def _write_entries(fcstd: Path, entries, replaced: dict[str, bytes]) -> None:
    """Write the zip again, with ``replaced`` entries changed and the rest as they were."""
    tmp = fcstd.with_name(fcstd.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as target:
        for item, data in entries:
            target.writestr(item, replaced.get(item.filename, data))
    tmp.replace(fcstd)


#: The window reads the view providers, then this element. Without it, the
#: window stops reading the view data and prints "Reading failed from embedded
#: file: GuiDocument.xml" for the file. An empty ``settings`` keeps the camera
#: the window has. See docs/mistakes/2026-12-15_view-data-without-camera.md.
CAMERA_ELEMENT = '<Camera settings=""/>'

#: Said when the Camera element is missing; ``add_camera`` repairs this one.
NO_CAMERA = "the view data has no Camera element"


def view_data_fault(fcstd: Path) -> str | None:
    """Why the FreeCAD window cannot read this file's view data whole, or ``None``.

    A file with no view data is not a fault here: ``has_view_data`` covers it.
    Only the layout FreeCAD writes (``SchemaVersion="1"`` with
    ``ViewProviderData``) is checked, because that is the one it reads.
    """
    data = read_view_data(fcstd)
    if data is None:
        return None
    try:
        root = ET.fromstring(data)
    except ET.ParseError as err:
        return f"the view data is not valid XML: {err}"
    if root.find("ViewProviderData") is not None and root.find("Camera") is None:
        return NO_CAMERA
    return None


def add_camera(fcstd: Path) -> bool:
    """Add the missing Camera element to the view data. True when the file changed.

    The element goes just before the closing ``</Document>``. Every other byte
    of the view data, and every other entry of the zip, stays as it was.
    """
    fcstd = Path(fcstd)
    if view_data_fault(fcstd) != NO_CAMERA:
        return False
    with zipfile.ZipFile(fcstd) as source:
        entries = [(item, source.read(item.filename)) for item in source.infolist()]
    text = dict((item.filename, data) for item, data in entries)[VIEW_DATA].decode("utf-8")
    end = text.rfind("</Document>")
    text = text[:end] + CAMERA_ELEMENT + text[end:]
    _write_entries(fcstd, entries, {VIEW_DATA: text.encode("utf-8")})
    return True


def group_members(objects, start: str) -> set[str]:
    """Every object that ``start`` holds, through nested groups.

    ``objects`` is a list of ``(name, type_id, children)``, like
    ``document_tree`` returns. ``start`` itself is not in the result, unless
    a group holds it again.
    """
    children = {name: list(kids) for name, _, kids in objects}
    held: set[str] = set()
    stack = [start]
    while stack:
        name = stack.pop()
        for child in children.get(name, []):
            if child not in held:
                held.add(child)
                stack.append(child)
    return held


def outside_part(objects, types=(BODY_TYPE, FRAME_TYPE)) -> list[str]:
    """Objects of ``types`` that no Part container holds, in document order.

    ``objects`` is a list of ``(name, type_id, children)``, where ``children``
    are the names in that object's ``Group`` property. The walk goes down from
    every Part through nested groups, so a Body in a Group inside a Part counts
    as held. An assembly document returns nothing.

    A mounting frame outside the Part is as wrong as a Body there. An
    assembly links the part through its Part (``base#Part``), so a joint
    cannot find the frame. FreeCAD also loads a linked document only partly,
    and a frame outside the Part is then not loaded at all. See
    docs/mistakes/2026-12-15_checks-missed-frames-outside-the-part.md.
    """
    objects = list(objects)
    if any(type_id == ASSEMBLY_TYPE for _, type_id, _ in objects):
        return []
    held: set[str] = set()
    for name, type_id, _ in objects:
        if type_id == PART_TYPE:
            held |= group_members(objects, name)
    return [
        name for name, type_id, _ in objects
        if type_id in types and name not in held
    ]


def bodies_outside_part(objects) -> list[str]:
    """Bodies that no Part container holds, in document order."""
    return outside_part(objects, (BODY_TYPE,))


def frames_outside_part(objects) -> list[str]:
    """Mounting frames that no Part container holds, in document order."""
    return outside_part(objects, (FRAME_TYPE,))


def document_tree(fcstd: Path) -> list[tuple[str, str, list[str]]]:
    """``(name, type_id, children)`` for every object in a saved document.

    Read from Document.xml, so no FreeCAD is needed. Returns an empty list for
    a file that is not a readable FreeCAD document, like ``document_links``.
    """
    try:
        with zipfile.ZipFile(fcstd) as archive:
            root = ET.fromstring(archive.read("Document.xml"))
    except (zipfile.BadZipFile, KeyError, OSError, ET.ParseError):
        return []
    groups: dict[str, list[str]] = {}
    for obj in root.findall("./ObjectData/Object"):
        for prop in obj.findall("./Properties/Property"):
            if prop.get("name") == "Group":
                groups[obj.get("name", "")] = [
                    link.get("value", "") for link in prop.iter("Link")
                ]
    return [
        (obj.get("name", ""), obj.get("type", ""), groups.get(obj.get("name", ""), []))
        for obj in root.findall("./Objects/Object")
    ]


def _object_data(fcstd: Path):
    """``(types by name, ObjectData elements)`` of a saved document, or ``None``."""
    try:
        with zipfile.ZipFile(fcstd) as archive:
            root = ET.fromstring(archive.read("Document.xml"))
    except (zipfile.BadZipFile, KeyError, OSError, ET.ParseError):
        return None
    types = {obj.get("name", ""): obj.get("type", "") for obj in root.findall("./Objects/Object")}
    return types, root.findall("./ObjectData/Object")


def object_labels(fcstd: Path) -> dict[str, str]:
    """``{object name: label}`` for every object in a saved document.

    A joint stores the internal name of the frame it uses (``Frame001``), and
    the rule names its label (``IF_rail_reference``). This is the bridge.
    An object with no saved label keeps its name. Empty for an unreadable file.
    """
    data = _object_data(fcstd)
    if data is None:
        return {}
    _, objects = data
    return {
        obj.get("name", ""): _property_value(obj, "Label") or obj.get("name", "")
        for obj in objects
    }


def frames(fcstd: Path) -> list[tuple[str, str]]:
    """``(name, label)`` of every mounting frame in a saved document, in order."""
    data = _object_data(fcstd)
    if data is None:
        return []
    types, objects = data
    return [
        (obj.get("name", ""), _property_value(obj, "Label") or obj.get("name", ""))
        for obj in objects
        if types.get(obj.get("name", "")) == FRAME_TYPE
    ]


def link_targets(fcstd: Path) -> dict[str, str]:
    """``{link object name: path it links to}`` for every App::Link in a document.

    An assembly holds each part as a link. The path is written relative to the
    assembly, as FreeCAD saved it. Empty for an unreadable file.
    """
    data = _object_data(fcstd)
    if data is None:
        return {}
    _, objects = data
    found: dict[str, str] = {}
    for obj in objects:
        for prop in obj.findall("./Properties/Property"):
            if prop.get("name") != "LinkedObject":
                continue
            for link in prop.iter("XLink"):
                if link.get("file"):
                    found[obj.get("name", "")] = link.get("file", "")
    return found


def link_objects(fcstd: Path) -> dict[str, tuple[str, str]]:
    """``{link name: (file, object name)}`` for every App::Link to another file.

    Like ``link_targets``, plus the object the link points at in that file:
    ``Part`` for a link saved as ``base#Part``. The object name is empty when
    the link holds the whole document. Empty for an unreadable file.
    """
    data = _object_data(fcstd)
    if data is None:
        return {}
    _, objects = data
    found: dict[str, tuple[str, str]] = {}
    for obj in objects:
        for prop in obj.findall("./Properties/Property"):
            if prop.get("name") != "LinkedObject":
                continue
            for link in prop.iter("XLink"):
                if link.get("file"):
                    found[obj.get("name", "")] = (link.get("file", ""), link.get("name", ""))
    return found


def joint_targets(fcstd: Path) -> list[tuple[str, str, str, str]]:
    """``(joint label, reference property, link name, sub-name)`` per reference.

    Like ``joint_references``, plus the name of the object the reference
    starts from: the App::Link that holds the part in the assembly, or an
    object of the assembly itself. ``resolve_joint_target`` turns the pair into
    a file and an object name.
    """
    data = _object_data(fcstd)
    if data is None:
        return []
    _, objects = data
    found: list[tuple[str, str, str, str]] = []
    for obj in objects:
        props = {p.get("name"): p for p in obj.findall("./Properties/Property")}
        if "JointType" not in props:
            continue
        label = _property_value(obj, "Label") or obj.get("name", "")
        for ref in JOINT_REFERENCES:
            prop = props.get(ref)
            if prop is None:
                continue
            for link in prop.iter("XLink"):
                subs = [link.get("sub")] if link.get("sub") is not None else []
                subs += [sub.get("value", "") for sub in link.iter("Sub")]
                found.extend((label, ref, link.get("name", ""), sub) for sub in subs)
    return found


def resolve_joint_target(assembly: Path, link_name: str, sub: str) -> tuple[Path, str]:
    """The file and the object name a joint reference ends on.

    ``Frame001.XY_Plane003.`` on the link ``base`` means object ``Frame001``
    in the file that ``base`` links to. A reference to an object of the
    assembly itself (no link) resolves to the assembly file. Nothing is read
    from the target file here, so the result may name a file that is missing.
    """
    first = sub.split(".", 1)[0] if sub else ""
    target = link_targets(assembly).get(link_name)
    if target is None:
        return Path(assembly), first or link_name
    return (Path(assembly).parent / target), first


def is_assembly_path(fcstd: Path) -> bool:
    """True when the document lives under a ``cad/assemblies/`` folder."""
    parts = Path(fcstd).parts
    return any(
        a == "cad" and b == "assemblies" for a, b in zip(parts, parts[1:])
    )


def cad_documents(root: Path) -> list[Path]:
    """Every committed `.FCStd` that this repository is responsible for.

    Skips the tooling submodules, and skips a mounted parts library: those
    documents were built from files a brand published, so there is no
    build_model.py to rebuild them from and no fingerprint to keep current.
    Their integrity is proved by the checksum in the library's own manifest.
    """
    from naming_rules import is_under_parts_library, is_under_tooling_submodule

    return [
        p
        for p in sorted(root.rglob("*.FCStd"))
        if not is_under_tooling_submodule(p, root)
        and not is_under_parts_library(p, root)
    ]


#: Every mounting frame label starts with this, like ``IF_mount_bottom``.
FRAME_PREFIX = "IF_"

#: The two references of an Assembly joint (FreeCAD 1.1, JointObject.py).
JOINT_REFERENCES = ("Reference1", "Reference2")

#: The last part of a reference that names one face, edge or point of a solid.
#: FreeCAD numbers these again when a feature changes, so the joint can move to
#: the wrong face, or lose its face, without any error.
_TOPOLOGY_ELEMENT = re.compile(r"^(Face|Edge|Vertex)\d+$")


def _property_value(obj, name: str) -> str:
    for prop in obj.findall("./Properties/Property"):
        if prop.get("name") == name:
            for child in prop:
                return child.get("value", "")
    return ""


def joint_references(fcstd: Path) -> list[tuple[str, str, str]]:
    """``(joint label, reference property, sub-name)`` for every joint reference.

    Read from Document.xml, so no FreeCAD is needed. A joint is any object
    with a ``JointType`` and a ``Reference1`` or ``Reference2``. A sub-name
    reads like ``Body.Pad.Face6``, ``IF_mount.`` or ``IF_mount.X_Axis``.
    Returns an empty list for a file that is not a readable FreeCAD document.
    """
    try:
        with zipfile.ZipFile(fcstd) as archive:
            root = ET.fromstring(archive.read("Document.xml"))
    except (zipfile.BadZipFile, KeyError, OSError, ET.ParseError):
        return []
    found: list[tuple[str, str, str]] = []
    for obj in root.findall("./ObjectData/Object"):
        props = {p.get("name"): p for p in obj.findall("./Properties/Property")}
        if "JointType" not in props:
            continue
        label = _property_value(obj, "Label") or obj.get("name", "")
        for ref in JOINT_REFERENCES:
            prop = props.get(ref)
            if prop is None:
                continue
            for link in prop.iter("XLink"):
                subs = [link.get("sub")] if link.get("sub") is not None else []
                subs += [sub.get("value", "") for sub in link.iter("Sub")]
                found.extend((label, ref, sub) for sub in subs)
    return found


def is_topology_reference(sub: str) -> bool:
    """True when a joint sub-name ends on a face, an edge or a point."""
    return bool(_TOPOLOGY_ELEMENT.match(sub.rsplit(".", 1)[-1]))


def joints_on_topology(references) -> list[str]:
    """One line per joint reference that uses a face, an edge or a point.

    ``references`` is what ``joint_references`` returns. Each joint is named
    once per reference, even when FreeCAD stores a face and one of its points.
    """
    out: list[str] = []
    for label, ref, sub in references:
        if not is_topology_reference(sub):
            continue
        line = f"joint {label!r} {ref} uses {sub}"
        if not any(o.startswith(f"joint {label!r} {ref} ") for o in out):
            out.append(line)
    return out


#: Joints that hold two parts together. A loop of them over-constrains the
#: assembly. Distance, Parallel, Perpendicular and Angle joints, and the
#: couplings (RackPinion, Screw, Gears, Belt), often close a loop on purpose,
#: so the loop search leaves them out.
KINEMATIC_JOINTS = ("Fixed", "Revolute", "Cylindrical", "Slider", "Ball")

#: The node that every grounded part is joined to in the loop search.
GROUND = "<ground>"


def joints_closing_loops(edges) -> list[str]:
    """The joints that close a loop in the joint graph, in the given order.

    ``edges`` is a list of ``(joint label, part a, part b)``. A grounded part
    is an edge to ``GROUND``. Union-find: a joint whose two parts are joined
    already, through other joints, closes a loop. One body that moves needs
    exactly one motion joint, so on a carriage with four guide blocks the
    second, third and fourth Slider each close a loop. A loop is not always
    wrong (a four-bar linkage is one), so a caller warns, never fails. Which
    joint of a loop is named depends on the order of ``edges``.
    """
    parent: dict[str, str] = {}

    def find(node: str) -> str:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    closing: list[str] = []
    for label, a, b in edges:
        root_a, root_b = find(a), find(b)
        if root_a == root_b:
            closing.append(label)
        else:
            parent[root_a] = root_b
    return closing

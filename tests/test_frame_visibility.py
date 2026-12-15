"""Mounting frames and joints are saved hidden (ADR-026). No FreeCAD needed."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_SCRIPTS = _REPO / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import apply_hidden_frames as hide_frames  # noqa: E402
from cad_rules import (  # noqa: E402
    CAMERA_ELEMENT,
    NO_CAMERA,
    add_camera,
    frames_and_joints,
    hide_frames_and_joints,
    shown_in_window,
    view_data_fault,
    visible_frames_and_joints,
)
from validate_cad import (  # noqa: E402
    report_view_data_faults,
    report_visibility,
    visibility_documents,
)

_FEATURES = ("X_Axis", "Y_Axis", "Z_Axis", "XY_Plane", "XZ_Plane", "YZ_Plane", "Origin")
_FEATURE_TYPES = ("App::Line",) * 3 + ("App::Plane",) * 3 + ("App::Point",)


def _bool(name: str, value: bool) -> str:
    return (f'            <Property name="{name}" type="App::PropertyBool" status="1">\n'
            f'                <Bool value="{"true" if value else "false"}"/>\n'
            '            </Property>\n')


def _links(name: str, names) -> str:
    items = "".join(f'<Link value="{n}"/>' for n in names)
    return (f'            <Property name="{name}" type="App::PropertyLinkList">'
            f'<LinkList count="{len(names)}">{items}</LinkList></Property>\n')


def _fcstd(path: Path, objects, view=None, extra=b"keep me"):
    """Write a small `.FCStd` laid out the way FreeCAD 1.1 writes one.

    ``objects``: ``[(name, type, label, visible, extra properties)]``.
    ``view``: ``{name: visible}`` for the view data, or None for a file
    saved without the window.
    """
    listed = "".join(f'        <Object type="{t}" name="{n}" id="{i}" />\n'
                     for i, (n, t, *_rest) in enumerate(objects))
    data = ""
    for name, _, label, visible, props in objects:
        data += (f'    <Object name="{name}" Extensions="True">\n'
                 '        <Properties Count="3" TransientCount="0">\n'
                 f'            <Property name="Label" type="App::PropertyString" status="134217728">'
                 f'<String value="{label}"/></Property>\n'
                 f'{props}{_bool("Visibility", visible)}'
                 '        </Properties>\n    </Object>\n')
    document = ('<?xml version="1.0" encoding="utf-8"?>\n<Document SchemaVersion="4">\n'
                f'    <Objects Count="{len(objects)}">\n{listed}    </Objects>\n'
                f'    <ObjectData Count="{len(objects)}">\n{data}    </ObjectData>\n</Document>\n')
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Document.xml", document)
        if view is not None:
            providers = ""
            for name, visible in view.items():
                providers += (f'        <ViewProvider name="{name}" expanded="0">\n'
                              '            <Properties Count="3" TransientCount="0">\n'
                              f'{_bool("ShowInTree", True)}{_bool("Visibility", visible)}'
                              '                <Property name="ShapeColor" type="App::PropertyColor">'
                              '<PropertyColor value="4294967295"/></Property>\n'
                              '            </Properties>\n        </ViewProvider>\n')
            archive.writestr("GuiDocument.xml", (
                "<?xml version='1.0' encoding='utf-8'?>\n<Document SchemaVersion=\"1\">\n"
                f'    <ViewProviderData Count="{len(view)}">\n{providers}    </ViewProviderData>\n'
                '    <Camera settings=""/>\n</Document>\n'))
        archive.writestr("thumbnails/Thumbnail.png", extra)


def _part(path: Path, frame_visible=False, axes_visible=True, with_view=True):
    """A part with a Body (and its origin) and one mounting frame."""
    frame_features = [f"{f}001" for f in _FEATURES]
    body_features = list(_FEATURES)
    objects = [
        ("Part", "App::Part", "base", True, _links("Group", ["Body", "Frame"])),
        ("Body", "PartDesign::Body", "Body", True, ""),
        ("Origin", "App::Origin", "Origin", False, _links("OriginFeatures", body_features)),
        *[(n, t, n, False, "") for n, t in zip(body_features, _FEATURE_TYPES)],
        ("Frame", "Part::LocalCoordinateSystem", "IF_rail_mount", frame_visible,
         _links("OriginFeatures", frame_features)),
        *[(n, t, n, axes_visible, "") for n, t in zip(frame_features, _FEATURE_TYPES)],
    ]
    view = {name: visible for name, _, _, visible, _ in objects} if with_view else None
    _fcstd(path, objects, view)
    return frame_features


def _joint(name: str, label: str, visible: bool, module="JointObject", klass="Joint"):
    proxy = (f'            <Property name="Proxy" type="App::PropertyPythonObject" status="1">'
             f'<Python value="bnVsbA==" encoded="yes" module="{module}" class="{klass}"/></Property>\n')
    return (name, "App::FeaturePython", label, visible, proxy)


def _assembly(path: Path, joint_visible=False, grounded_visible=False, group_member_visible=False):
    objects = [
        ("Assembly", "Assembly::AssemblyObject", "stage", True, ""),
        ("Joints", "Assembly::JointGroup", "Joints", True,
         _links("Group", ["Joint", "GroundedJoint", "Other"])),
        ("base", "App::Link", "base", True, ""),
        _joint("Joint", "Rail on base", joint_visible),
        _joint("GroundedJoint", "Base grounded", grounded_visible, klass="GroundedJoint"),
        # A joint from another workbench still sits in the joint group.
        ("Other", "App::FeaturePython", "Other joint", group_member_visible, ""),
    ]
    _fcstd(path, objects, {name: visible for name, _, _, visible, _ in objects})


def _set_view_data(path: Path, change) -> None:
    """Replace the view data of ``path`` with ``change(old text)``; keep the rest."""
    with zipfile.ZipFile(path) as source:
        entries = [(item, source.read(item.filename)) for item in source.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for item, data in entries:
            if item.filename == "GuiDocument.xml":
                data = change(data.decode("utf-8")).encode("utf-8")
            target.writestr(item, data)


def _drop_camera(path: Path) -> None:
    """Remove the Camera element, the way an older doqs wrote the view data."""
    _set_view_data(path, lambda text: text.replace('    <Camera settings=""/>\n', ""))


def _entries(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


class _Tmp(unittest.TestCase):
    def setUp(self):
        self._tmp = Path(tempfile.mkdtemp(prefix="doqs-hidden-"))
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)
        self.root = self._tmp / "m"
        self.cad = self.root / "modules" / "stage" / "cad"


class TestFindings(_Tmp):
    def test_a_hidden_frame_with_visible_axes_is_reported(self):
        # The case that covered the compact stage: the frame hidden, its
        # seven axes, planes and point shown.
        part = self.cad / "parts" / "base" / "base.FCStd"
        _part(part)
        self.assertEqual(visible_frames_and_joints(part), [
            "frame 'IF_rail_mount' is hidden, but 7 of its axes, planes and point are visible"])

    def test_a_visible_frame_is_reported(self):
        part = self.cad / "parts" / "base" / "base.FCStd"
        _part(part, frame_visible=True, axes_visible=False)
        self.assertEqual(visible_frames_and_joints(part), ["frame 'IF_rail_mount' is visible"])

    def test_the_origin_of_a_body_and_the_part_are_not_reported(self):
        part = self.cad / "parts" / "base" / "base.FCStd"
        _part(part, axes_visible=False)
        self.assertEqual(visible_frames_and_joints(part), [])
        names = [parts for _, _, parts in frames_and_joints(part)]
        self.assertEqual(len(names), 1)
        self.assertNotIn("X_Axis", names[0])

    def test_joints_are_found_by_class_and_by_joint_group(self):
        assembly = self.cad / "assemblies" / "stage" / "stage.FCStd"
        _assembly(assembly, joint_visible=True, grounded_visible=True, group_member_visible=True)
        self.assertEqual(visible_frames_and_joints(assembly), [
            "joint 'Rail on base' is visible",
            "joint 'Base grounded' is visible",
            "joint 'Other joint' is visible",
        ])

    def test_the_view_data_wins_over_document_xml(self):
        # The window reads the view data, so that is what a person sees.
        part = self.cad / "parts" / "base" / "base.FCStd"
        _part(part, axes_visible=False)
        with zipfile.ZipFile(part) as archive:
            document = archive.read("Document.xml")
            view = archive.read("GuiDocument.xml").decode().replace(
                '<ViewProvider name="Frame" expanded="0">\n'
                '            <Properties Count="3" TransientCount="0">\n'
                + _bool("ShowInTree", True) + _bool("Visibility", False),
                '<ViewProvider name="Frame" expanded="0">\n'
                '            <Properties Count="3" TransientCount="0">\n'
                + _bool("ShowInTree", True) + _bool("Visibility", True))
        with zipfile.ZipFile(part, "w") as archive:
            archive.writestr("Document.xml", document)
            archive.writestr("GuiDocument.xml", view)
        self.assertTrue(shown_in_window(part)["Frame"])
        self.assertEqual(visible_frames_and_joints(part), ["frame 'IF_rail_mount' is visible"])

    def test_without_view_data_document_xml_is_read(self):
        part = self.cad / "parts" / "base" / "base.FCStd"
        _part(part, with_view=False)
        self.assertEqual(len(visible_frames_and_joints(part)), 1)

    def test_a_file_that_is_not_a_document_has_no_findings(self):
        stub = self.cad / "parts" / "base" / "base.FCStd"
        stub.parent.mkdir(parents=True)
        stub.write_text("version https://git-lfs.github.com/spec/v1\n", encoding="utf-8")
        self.assertEqual(visible_frames_and_joints(stub), [])


class TestHide(_Tmp):
    def test_only_the_frame_and_its_axes_change(self):
        part = self.cad / "parts" / "base" / "base.FCStd"
        _part(part, frame_visible=True)
        with zipfile.ZipFile(part) as archive:
            before = {i.filename: archive.read(i.filename) for i in archive.infolist()}
        self.assertEqual(hide_frames_and_joints(part), 16)
        with zipfile.ZipFile(part) as archive:
            after = {i.filename: archive.read(i.filename) for i in archive.infolist()}
        self.assertEqual(list(before), list(after))
        self.assertEqual(before["thumbnails/Thumbnail.png"], after["thumbnails/Thumbnail.png"])
        for name in ("Document.xml", "GuiDocument.xml"):
            old, new = before[name].decode(), after[name].decode()
            # Eight flags turn from true to false; nothing else moves.
            flags = ('<Bool value="false"/>', '<Bool value="true"/>')
            self.assertEqual(new.replace(*flags), old.replace(*flags))
            self.assertEqual(old.count('value="true"') - new.count('value="true"'), 8)
            self.assertEqual(len(new) - len(old), 8)
        self.assertEqual(visible_frames_and_joints(part), [])
        shown = shown_in_window(part)
        self.assertTrue(shown["Part"] and shown["Body"])
        self.assertIn('ShapeColor', after["GuiDocument.xml"].decode())

    def test_joints_are_hidden_and_the_assembly_stays_shown(self):
        assembly = self.cad / "assemblies" / "stage" / "stage.FCStd"
        _assembly(assembly, joint_visible=True, grounded_visible=True)
        hide_frames_and_joints(assembly)
        shown = shown_in_window(assembly)
        self.assertFalse(shown["Joint"] or shown["GroundedJoint"])
        self.assertTrue(shown["Assembly"] and shown["base"] and shown["Joints"])

    def test_a_clean_file_is_not_written(self):
        part = self.cad / "parts" / "base" / "base.FCStd"
        _part(part, axes_visible=False)
        digest = hashlib.sha256(part.read_bytes()).digest()
        self.assertEqual(hide_frames_and_joints(part), 0)
        self.assertEqual(hashlib.sha256(part.read_bytes()).digest(), digest)

    def test_the_real_view_data_of_freecad_keeps_every_other_setting(self):
        # FreeCAD 1.1 saved this file with a window; the joints in it are
        # already hidden, so hiding changes nothing and rewrites nothing.
        fixture = (_REPO / "tests" / "fixtures" / "view-data" / "GuiDocument.xml").read_bytes()
        part = self.cad / "assemblies" / "stage" / "stage.FCStd"
        _assembly(part)
        with zipfile.ZipFile(part) as archive:
            document = archive.read("Document.xml")
        with zipfile.ZipFile(part, "w") as archive:
            archive.writestr("Document.xml", document)
            archive.writestr("GuiDocument.xml", fixture)
        hide_frames_and_joints(part)
        with zipfile.ZipFile(part) as archive:
            self.assertEqual(archive.read("GuiDocument.xml"), fixture)

    def test_an_empty_view_provider_does_not_hide_the_next_one(self):
        part = self.cad / "parts" / "base" / "base.FCStd"
        frame_features = _part(part, axes_visible=False)
        with zipfile.ZipFile(part) as archive:
            document = archive.read("Document.xml")
            view = archive.read("GuiDocument.xml").decode()
        # An empty element for the frame, right before the Part's provider.
        view = view.replace('<ViewProviderData Count="', '<ViewProvider name="Frame"/>\n'
                            '<ViewProviderData Count="')
        with zipfile.ZipFile(part, "w") as archive:
            archive.writestr("Document.xml", document)
            archive.writestr("GuiDocument.xml", view)
        hide_frames_and_joints(part)
        shown = shown_in_window(part)
        self.assertTrue(shown["Part"])
        self.assertFalse(any(shown[n] for n in frame_features))


class TestCheck(_Tmp):
    def _report(self, strict):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok = report_visibility(visibility_documents(self.root), self.root, strict)
        return ok, out.getvalue()

    def setUp(self):
        super().setUp()
        _part(self.cad / "parts" / "base" / "base.FCStd")

    def test_it_warns_by_default(self):
        ok, out = self._report(strict=False)
        self.assertTrue(ok)
        self.assertIn("WARN  frames and joints: 1 saved visible in 1 documents", out)
        self.assertIn("hide-frames", out)

    def test_it_fails_with_the_strict_flag(self):
        ok, out = self._report(strict=True)
        self.assertFalse(ok)
        self.assertIn("FAIL  frames and joints", out)
        self.assertIn("modules/stage/cad/parts/base/base.FCStd: frame 'IF_rail_mount'", out)

    def test_it_passes_after_the_fix(self):
        hide_frames_and_joints(self.cad / "parts" / "base" / "base.FCStd")
        ok, out = self._report(strict=True)
        self.assertTrue(ok)
        self.assertIn("ok    frames and joints", out)


class TestCamera(_Tmp):
    """The window stops reading view data that has no Camera element."""

    def setUp(self):
        super().setUp()
        self.part = self.cad / "parts" / "base" / "base.FCStd"
        _part(self.part, axes_visible=False)

    def test_view_data_with_a_camera_has_no_fault(self):
        self.assertIsNone(view_data_fault(self.part))

    def test_a_missing_camera_is_a_fault(self):
        _drop_camera(self.part)
        self.assertEqual(view_data_fault(self.part), NO_CAMERA)

    def test_a_file_without_view_data_is_left_to_the_other_check(self):
        bare = self.cad / "parts" / "bare" / "bare.FCStd"
        _part(bare, with_view=False)
        self.assertIsNone(view_data_fault(bare))

    def test_broken_xml_is_a_fault(self):
        _set_view_data(self.part, lambda text: text.replace("</Document>", ""))
        self.assertIn("not valid XML", view_data_fault(self.part))

    def test_add_camera_inserts_only_the_element(self):
        _drop_camera(self.part)
        before = _entries(self.part)
        self.assertTrue(add_camera(self.part))
        after = _entries(self.part)
        old = before["GuiDocument.xml"].decode("utf-8")
        end = old.rfind("</Document>")
        expected = old[:end] + CAMERA_ELEMENT + old[end:]
        self.assertEqual(after["GuiDocument.xml"].decode("utf-8"), expected)
        self.assertEqual({k: v for k, v in after.items() if k != "GuiDocument.xml"},
                         {k: v for k, v in before.items() if k != "GuiDocument.xml"})
        self.assertIsNone(view_data_fault(self.part))

    def test_add_camera_leaves_a_good_file_alone(self):
        before = self.part.read_bytes()
        self.assertFalse(add_camera(self.part))
        self.assertEqual(self.part.read_bytes(), before)

    def _report(self, strict):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ok = report_view_data_faults(visibility_documents(self.root), self.root, strict)
        return ok, out.getvalue()

    def test_the_check_warns_by_default_and_fails_when_strict(self):
        _drop_camera(self.part)
        ok, out = self._report(strict=False)
        self.assertTrue(ok)
        self.assertIn("WARN  view data: FreeCAD stops reading it in 1 documents", out)
        self.assertIn(f"modules/stage/cad/parts/base/base.FCStd: {NO_CAMERA}", out)
        ok, out = self._report(strict=True)
        self.assertFalse(ok)
        self.assertIn("FAIL  view data", out)
        self.assertIn("hide-frames", out)

    def test_the_check_passes_after_the_fix(self):
        _drop_camera(self.part)
        add_camera(self.part)
        ok, out = self._report(strict=True)
        self.assertTrue(ok)
        self.assertIn("ok    view data", out)

    def _main(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = hide_frames.main(["--root", str(self.root), *args])
        return code, out.getvalue()

    def test_the_command_finds_and_adds_a_missing_camera(self):
        _drop_camera(self.part)
        fingerprint = self.part.with_name("base.fingerprint.json")
        fingerprint.write_text(json.dumps(
            {"schema": 1, "objects": {}, "sources": {
                "base.FCStd": hashlib.sha256(self.part.read_bytes()).hexdigest()}},
            indent=2, sort_keys=True) + "\n", encoding="utf-8")
        before = self.part.read_bytes()
        code, out = self._main("--check")
        self.assertEqual(code, 1)
        self.assertIn(NO_CAMERA, out)
        self.assertEqual(self.part.read_bytes(), before)
        code, out = self._main()
        self.assertEqual(code, 0, out)
        self.assertIn("Camera added to the view data; fingerprint updated", out)
        self.assertIsNone(view_data_fault(self.part))
        recorded = json.loads(fingerprint.read_text(encoding="utf-8"))["sources"]["base.FCStd"]
        self.assertEqual(recorded, hashlib.sha256(self.part.read_bytes()).hexdigest())
        self.assertEqual(self._main("--check")[0], 0)

    def test_the_command_does_not_touch_broken_xml(self):
        _set_view_data(self.part, lambda text: text.replace("</Document>", ""))
        before = self.part.read_bytes()
        code, out = self._main()
        self.assertEqual(code, 1)
        self.assertIn("Open it in FreeCAD and save it there", out)
        self.assertEqual(self.part.read_bytes(), before)


class TestLibrary(_Tmp):
    """In a parts library every model is checked, except a checksummed supplier file."""

    def setUp(self):
        super().setUp()
        family = self.root / "modules" / "brand" / "modules" / "rail"
        (self.root / "modules" / "brand").mkdir(parents=True)
        (self.root / "library.toml").write_text("", encoding="utf-8")
        self.wrapped = family / "cad" / "parts" / "RAIL.FCStd"
        self.supplier = family / "cad" / "parts" / "SUPPLIER.FCStd"
        _part(self.wrapped)
        _part(self.supplier)
        (family / "vendor-index.csv").write_text(
            "supplier,pn,relpath,bytes,sha256,source_url,terms,retrieved_utc\n"
            "brand,SUPPLIER,cad/parts/SUPPLIER.FCStd,1,abc,,redistributable,2026-01-01T00:00:00Z\n"
            "brand,RAIL,cad/original/RAIL.step,1,def,,redistributable,2026-01-01T00:00:00Z\n",
            encoding="utf-8")

    def test_a_checksummed_supplier_file_is_left_alone(self):
        documents = visibility_documents(self.root)
        self.assertIn(self.wrapped, documents)
        self.assertNotIn(self.supplier, documents)

    def test_the_command_skips_it_too(self):
        digest = self.supplier.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = hide_frames.main(["--root", str(self.root), str(self.supplier)])
        self.assertEqual(code, 0)
        self.assertIn("skip", out.getvalue())
        self.assertEqual(self.supplier.read_bytes(), digest)


class TestCommand(_Tmp):
    def setUp(self):
        super().setUp()
        self.part = self.cad / "parts" / "base" / "base.FCStd"
        _part(self.part)
        self.fingerprint = self.part.with_name("base.fingerprint.json")

    def _fingerprint(self, digest):
        self.fingerprint.write_text(json.dumps(
            {"schema": 1, "objects": {}, "sources": {"base.FCStd": digest}},
            indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def _main(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = hide_frames.main(["--root", str(self.root), *args])
        return code, out.getvalue()

    def test_check_changes_nothing_and_fails(self):
        before = self.part.read_bytes()
        code, out = self._main("--check")
        self.assertEqual(code, 1)
        self.assertEqual(self.part.read_bytes(), before)
        self.assertIn("hide-frames", out)

    def test_fix_updates_a_current_fingerprint(self):
        self._fingerprint(hashlib.sha256(self.part.read_bytes()).hexdigest())
        code, out = self._main()
        self.assertEqual(code, 0, out)
        self.assertIn("fingerprint updated", out)
        recorded = json.loads(self.fingerprint.read_text(encoding="utf-8"))["sources"]["base.FCStd"]
        self.assertEqual(recorded, hashlib.sha256(self.part.read_bytes()).hexdigest())
        self.assertEqual(self._main("--check")[0], 0)

    def test_a_stale_fingerprint_stays_stale(self):
        self._fingerprint("0" * 64)
        code, out = self._main()
        self.assertEqual(code, 0)
        self.assertIn("already stale", out)
        recorded = json.loads(self.fingerprint.read_text(encoding="utf-8"))["sources"]["base.FCStd"]
        self.assertEqual(recorded, "0" * 64)

    def test_a_named_file_only(self):
        other = self.cad / "parts" / "rail" / "rail.FCStd"
        _part(other)
        before = other.read_bytes()
        code, _ = self._main(str(self.part))
        self.assertEqual(code, 0)
        self.assertEqual(visible_frames_and_joints(self.part), [])
        self.assertEqual(other.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

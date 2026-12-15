"""Hide every mounting frame, its axes and planes, and every joint in saved files.

It also adds the ``Camera`` element when the view data lacks it. Without that
element the FreeCAD window stops reading the view data and prints "Reading
failed from embedded file: GuiDocument.xml" (see
docs/mistakes/2026-12-15_view-data-without-camera.md).

Why this exists: a mounting frame (``IF_...``) and its seven axes, planes and
point cover the parts in every assembly that links the part, and so do
visible joints. Hiding them by hand, file by file, took a person's time on
every change. This command does it for every document the repository is
responsible for, without FreeCAD.

Only the ``Visibility`` flags of those objects change, in Document.xml and in
the view data the FreeCAD window reads, and a missing ``Camera`` element is
added to the view data. Every other byte of the file stays as
FreeCAD wrote it. A file with nothing to hide is not written. When the
fingerprint of a changed file recorded the old file, its digest is updated, so
the fingerprint stays current. A supplier file with a checksum in
``vendor-index.csv`` is never changed.

Close the documents in FreeCAD first, or reload them after: the window does
not see a change on disk, and its next save writes the old state back.

Run from the repository root:

    python doqs/doqs.py hide-frames             # every document
    python doqs/doqs.py hide-frames path.FCStd  # only these
    python doqs/doqs.py hide-frames --check     # change nothing; fail if any needs a fix

See docs/decisions/2026-12-09_frames-and-joints-saved-hidden.md.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from cad_rules import (
    NO_CAMERA,
    FingerprintError,
    add_camera,
    file_digest,
    fingerprint_path,
    hide_frames_and_joints,
    is_lfs_pointer,
    load_fingerprint,
    view_data_fault,
    visible_frames_and_joints,
)
from naming_rules import repo_root_from_script
from validate_cad import checksummed_documents, visibility_documents


def update_fingerprint(fcstd: Path, old_digest: str) -> str:
    """Move the fingerprint's digest to the new file. Returns what happened.

    Only a digest that matched the old file moves. A fingerprint that was
    already stale stays stale, so the check still reports it.
    """
    path = fingerprint_path(fcstd)
    if not path.is_file():
        return "no fingerprint"
    try:
        load_fingerprint(path)
    except FingerprintError as err:
        return f"fingerprint not updated: {err}"
    # Edit the raw JSON: the values are already rounded, and a second
    # rounding pass must not change anything but the digest.
    data = json.loads(path.read_text(encoding="utf-8"))
    sources = data.get("sources") or {}
    if sources.get(fcstd.name) != old_digest:
        return "fingerprint was already stale; not updated"
    sources[fcstd.name] = file_digest(fcstd)
    data["sources"] = sources
    path.write_text(
        json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return "fingerprint updated"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hide every mounting frame, its axes and planes, and every joint "
        "in the saved .FCStd files."
    )
    parser.add_argument("paths", nargs="*", type=Path,
                        help="Only these .FCStd files (default: every document)")
    parser.add_argument("--root", type=Path, default=None, help="Repository root")
    parser.add_argument("--check", action="store_true",
                        help="Change nothing; exit 1 when a frame or joint is visible")
    args = parser.parse_args(argv)
    root = args.root.resolve() if args.root else repo_root_from_script()

    if args.paths:
        fixed = checksummed_documents(root)
        documents = []
        for path in args.paths:
            path = path if path.is_absolute() else Path.cwd() / path
            if path.resolve() in fixed:
                print(f"skip  {path}: a supplier file with a checksum; it must not change")
                continue
            documents.append(path.resolve())
    else:
        documents = visibility_documents(root)

    def shown(path: Path) -> str:
        try:
            return path.relative_to(root).as_posix()
        except ValueError:
            return str(path)

    changed_files = 0
    visible_files = 0
    unfixable = 0
    for fcstd in documents:
        if not fcstd.is_file():
            print(f"FAIL  {shown(fcstd)}: not found")
            return 2
        if is_lfs_pointer(fcstd):
            print(f"skip  {shown(fcstd)}: a Git LFS placeholder; run git lfs pull first")
            continue
        findings = visible_frames_and_joints(fcstd)
        fault = view_data_fault(fcstd)
        if not findings and not fault:
            continue
        visible_files += 1
        if args.check:
            if findings:
                print(f"WARN  {shown(fcstd)}: {len(findings)} frames or joints visible")
            if fault:
                print(f"WARN  {shown(fcstd)}: {fault}")
            continue
        if fault and fault != NO_CAMERA:
            # Only a missing Camera has a safe fix without the window.
            print(f"FAIL  {shown(fcstd)}: {fault}. Open it in FreeCAD and save it there")
            unfixable += 1
            continue
        old_digest = file_digest(fcstd)
        count = hide_frames_and_joints(fcstd)
        camera = add_camera(fcstd)
        left = visible_frames_and_joints(fcstd)
        if left or view_data_fault(fcstd):
            print(f"FAIL  {shown(fcstd)}: still needs a fix after the fix")
            for line in left:
                print(f"      {line}")
            return 1
        changed_files += 1
        note = update_fingerprint(fcstd, old_digest)
        done = [f"{count} flags set to hidden"] if count else []
        if camera:
            done.append("Camera added to the view data")
        print(f"fixed {shown(fcstd)}: {'; '.join(done)}; {note}")

    if args.check:
        if visible_files:
            print(f"\n{visible_files} documents show frames or joints, or have view data "
                  "FreeCAD stops reading. Fix them with: python doqs/doqs.py hide-frames")
            return 1
        print(f"ok    frames and joints: saved hidden in {len(documents)} documents")
        return 0
    if changed_files:
        print(f"\nok    {changed_files} of {len(documents)} documents changed. "
              "Reload them in FreeCAD before you save there again.")
    elif not unfixable:
        print(f"ok    nothing to hide in {len(documents)} documents")
    return 1 if unfixable else 0


if __name__ == "__main__":
    raise SystemExit(main())

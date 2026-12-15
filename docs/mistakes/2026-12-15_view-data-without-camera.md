# 2026-12-15 — Old files kept view data without a Camera, and no check saw it

## What happened

The aqtuator compact stage printed "Reading failed from embedded file:
GuiDocument.xml" ten times when it opened in FreeCAD. The view data
(`GuiDocument.xml`) of one aqtuator part and of ten stoq library parts had no
`Camera` element. The FreeCAD window reads the view providers and then the
`Camera` element. Without it, the window stops reading and prints the error.

This is the same cause as [the note of 2026-12-03](2026-12-03_short-view-data-broke-the-joints.md).
That change made doqs write the `Camera` element on every build. It did not
repair the files that an older doqs had already written. `validate_cad.py`
passed on all of them, so nobody saw that they were still broken.

## Why it went wrong

1. The 2026-12-03 fix changed how new files are written. It did not look for
   files written the old way.
2. No check read the view data the way the window reads it. The check for view
   data only asked whether `GuiDocument.xml` was there.

## What we changed

- `view_data_fault()` in `scripts/cad_rules.py` says when the window cannot
  read the view data whole: no `Camera` element, or not valid XML.
- `validate_cad.py` reports it for the same documents as the frame visibility
  check: a warning, and a failure with `--strict-visibility`.
- `doqs hide-frames` adds a missing `Camera` element. It changes no other byte
  and moves the fingerprint digest, like it does for frames.
- The aqtuator and stoq files were repaired in
  [refaqt/aqtuator#269](https://github.com/refaqt/aqtuator/pull/269) and
  [refaqt/stoq#57](https://github.com/refaqt/stoq/pull/57).

## Prevention rule

When you fix how a tool writes a file, add a check that finds the files written
the old way, and repair them in the same change. A fix for new files only
leaves the old ones broken.

## Related

- [Short view data broke every joint in an assembly](2026-12-03_short-view-data-broke-the-joints.md)
- `docs/agent-cad.md`, the table of CAD checks

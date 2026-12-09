# 2026-12-09 — Mounting frames and joints are saved hidden, and a check says so

**Role(s):** software, cad

## What changed

Mounting frames (`IF_...`), their axes and planes, and assembly joints are now saved hidden.
A build creates them hidden. A new command, `doqs hide-frames`, hides them in the saved files
without FreeCAD. `doqs check` warns about a visible frame or joint, and fails with the new flag
`--strict-visibility`.

## Why it matters

The frames of every linked part covered the parts in a machine assembly, and a person had to
hide them by hand after each change. The frames themselves were often hidden already, but
their seven axes, planes and point were not: in aqtuator, 42 frames in 12 compact-stage files,
and in stoq, 48 frames in 31 parts. No check looked at this, and a build even showed every new
frame on purpose.

## What you need to do

- In a repository that holds parts: run `python doqs/doqs.py hide-frames` once, after you close
  the documents in FreeCAD. Then add `--strict-visibility` to `doqs check` in its CI.
- To see a frame while you work, select it and press the space bar. Hide it again before you
  save.

## How it was checked

- 21 new tests in `tests/test_frame_visibility.py`, and the changed build and wrap tests, pass.
- The full test suite gives the same result as `main` on this Windows computer: the tests that
  fail here fail on `main` too (symbolic links, shell scripts, line endings in checksums).
- On copies of the real aqtuator files, the command changed exactly the visibility flags of
  the frames (133 in each of the two XML parts of `base.FCStd`) and nothing else. The assembly
  file, which was already clean, stayed byte for byte the same.
- Not checked here: a file fixed by the command, opened in the FreeCAD window. That is checked
  in the aqtuator pull request, with the compact-stage assembly.

<details>
<summary>Technical notes</summary>

- Decision: [ADR-026](../decisions/2026-12-09_frames-and-joints-saved-hidden.md). It supersedes
  the frame part of ADR-014.
- `scripts/cad_rules.py`: `frames_and_joints()`, `shown_in_window()`,
  `visible_frames_and_joints()`, `hide_frames_and_joints()`, `HIDDEN_TYPES`, `JOINT_MODULE`,
  `JOINT_GROUP_TYPE`. A frame's axes are found through `OriginFeatures`, not `Group`. A joint is
  a Python object of module `JointObject`, or any member of an `Assembly::JointGroup`.
- The fixer edits the two XML files as text: it turns `<Bool value="true"/>` into `false` inside
  the `Visibility` property of the named objects only, and copies every other zip entry
  unchanged. A file with nothing to hide is not written.
- `scripts/apply_hidden_frames.py` is the command (`doqs hide-frames`). It moves the digest in a
  fingerprint only when that digest matched the old file. It skips a supplier `.FCStd` with a
  checksum in `vendor-index.csv`, and Git LFS placeholders.
- `scripts/validate_cad.py`: rule 11, `report_visibility()`, `visibility_documents()`,
  `checksummed_documents()`, `--strict-visibility`. In a parts library it checks every `.FCStd`,
  not only `cad/own/`, because a machine links the wrapped parts too.
- `scripts/cad_build.py`: `_hide_frame()` replaces `_show_frame()`; `show_new_objects()` also
  hides a new joint.
- `--strict-visibility` passes through `doqs check` and `validate_all.py`.

</details>

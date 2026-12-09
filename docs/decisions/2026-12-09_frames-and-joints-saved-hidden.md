# ADR-026 — Mounting frames and joints are saved hidden

- **Date:** 2026-12-09
- **Status:** Accepted. Niels Bosmans asked for it.
- **Supersedes:** the part of [ADR-014](2026-10-07_imported-solids-and-frames-visible.md)
  that shows a new mounting frame

Write this file in B2 English. Follow `.agents/rules/communication.md`. Keep official names, file paths, and numbers exact.

## Context

Every part has mounting frames: named points, with their own axes, where an assembly joint
attaches (`IF_...`). Each frame owns seven more objects: three axes, three planes and a
point. ADR-014 made a build show a new frame with all seven, so a designer could see where
to place it.

A machine assembly links many parts. It showed every frame of every part, and the frames
covered the parts. A person had to hide them by hand after each change. The stoq parts
library already saved its frames hidden (stoq ADR-005), but only the frame itself. Its axes
and planes stayed visible, and they still covered the parts. On 2026-12-09, all 12
compact-stage documents in aqtuator with frames and all 31 stoq parts saved the axes and
planes of their frames visible.

No check looked at this, so each new frame came back visible.

## Decision

- A mounting frame, its axes, planes and point, and every Assembly joint are saved
  hidden. Joints still attach to a hidden frame. A person who needs to see one selects it
  and presses the space bar, and hides it again before saving.
- A build creates a frame and a joint hidden (`HIDDEN_TYPES` in `scripts/cad_rules.py`,
  `_hide_frame()` in `scripts/cad_build.py`). An object that existed before the build
  keeps the visibility a person gave it, as before.
- `doqs hide-frames` hides them in the saved files without FreeCAD. It changes only those
  `Visibility` flags, in Document.xml and in the view data, so every other byte stays as
  FreeCAD wrote it. It updates the fingerprint digest when the fingerprint was current.
- `validate_cad.py` reports a visible frame, axis, plane, point or joint. Following
  [ADR-018](2026-10-07_new-checks-warn-first.md), it is a warning, and a failure with
  `--strict-visibility`. aqtuator and stoq turn the flag on in their CI.
- A supplier file with a checksum in `vendor-index.csv` is not checked and not changed:
  its bytes must match the checksum.

## Consequences

- An assembly that links our parts shows only the parts.
- A pull request to a repository with `--strict-visibility` fails when a frame or joint
  is saved visible. The message names the files and the command that fixes them.
- A designer who wants to place a new frame must show it first.
- A tool rewrites a `.FCStd`. If the same document is open in FreeCAD, the window does not
  see the change, and its next save writes the old state back. The command says so; the
  check catches it.
- Other machine repositories see a warning when they update doqs, and turn on the flag in
  their own time.

"""Prove each assembly in FreeCAD: joints resolve, it solves, no redundant joints.

    python doqs/scripts/validate_assembly.py [--root .] [--file cad/assemblies/x/x.FCStd]
    python doqs/doqs.py check --solve

The file checks in ``validate_cad.py`` read the saved XML. They cannot see
what FreeCAD does with it. This check opens each assembly in FreeCAD:

1. **A fresh session.** One FreeCADCmd process per assembly opens only the
   assembly file. FreeCAD then loads each linked part only partly, the way
   a person's window does when they open the assembly. A check in a session
   where a part is fully open can find a frame that the assembly cannot.
   Every joint reference must resolve, and the solve must return 0.
2. **The window, when one answers.** The open FreeCAD window is asked for
   the joints its solver marks as redundant or conflicting. The solve can
   return 0 with redundant joints that agree, so 0 is not enough. Any such
   joint fails the check. ``--window start`` starts a FreeCAD window for the
   job when none runs; ``--window never`` skips this step.
3. **No window.** The joints that close a loop in the joint graph are named
   as warnings instead (one body that moves needs exactly one motion joint).

The solve is undone and nothing is saved. An assembly whose linked files
are Git LFS placeholders is skipped with a warning: run ``git lfs pull``.
See docs/mistakes/2026-12-15_checks-missed-frames-outside-the-part.md.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import freecad_rules
from cad_assembly import MARKER
from cad_rules import (
    ASSEMBLY_TYPE,
    cad_documents,
    document_tree,
    is_lfs_pointer,
    link_targets,
)
from naming_rules import repo_root_from_script

SCRIPTS_DIR = Path(__file__).resolve().parent
WINDOW_MODES = ("auto", "never", "start")


def assemblies(root: Path) -> list[Path]:
    """Committed documents that hold an Assembly, skipping LFS placeholders."""
    return [
        fcstd for fcstd in cad_documents(root)
        if not is_lfs_pointer(fcstd)
        and any(type_id == ASSEMBLY_TYPE for _, type_id, _ in document_tree(fcstd))
    ]


def linked_files(assembly: Path) -> tuple[list[Path], list[Path]]:
    """``(missing, placeholders)`` among the files the assembly links, at any depth."""
    missing: list[Path] = []
    placeholders: list[Path] = []
    seen: set[Path] = set()
    stack = [assembly]
    while stack:
        current = stack.pop()
        for target in link_targets(current).values():
            path = (current.parent / target).resolve()
            if path in seen:
                continue
            seen.add(path)
            if not path.is_file():
                missing.append(path)
            elif is_lfs_pointer(path):
                placeholders.append(path)
            else:
                stack.append(path)
    return missing, placeholders


def _macro(paths: list[Path], window: bool, close_gui: bool = False) -> str:
    body = (
        "import cad_assembly\n"
        f"cad_assembly.main({[str(p) for p in paths]!r}, window={window!r})\n"
    )
    return freecad_rules.render_macro(SCRIPTS_DIR, body, close_gui=close_gui)


def _results(output: str) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for line in output.splitlines():
        if MARKER in line:
            data = json.loads(line.split(MARKER, 1)[1])
            found[data.get("file", "")] = data
    return found


def run_fresh(path: Path, freecadcmd: str | None, timeout: float) -> tuple[dict | None, str]:
    """Check one assembly in its own FreeCADCmd process. ``(result, error)``."""
    result = freecad_rules.run_macro(_macro([path], window=False), mode="cmd",
                                     freecad=freecadcmd, timeout=timeout)
    data = _results(result.output).get(str(path))
    if data is None:
        tail = " | ".join(result.output.strip().splitlines()[-3:])
        return None, result.error or f"FreeCADCmd printed no result ({tail})"
    return data, ""


def run_window(paths: list[Path], mode: str, freecad: str | None,
               timeout: float) -> tuple[dict[str, dict], str]:
    """Ask a FreeCAD window about every assembly. ``({file: result}, note)``.

    ``auto`` uses the open window when it answers. ``start`` also starts a
    window for the job when none answers, and closes it afterwards.
    """
    if mode == "never" or not paths:
        return {}, "the window was not asked (--window never)"
    if freecad_rules.rpc_available():
        result = freecad_rules.run_macro(_macro(paths, window=True), mode="rpc", timeout=timeout)
    elif mode == "start":
        result = freecad_rules.run_macro(_macro(paths, window=True, close_gui=True), mode="gui",
                                         freecad=freecad, timeout=timeout)
    else:
        return {}, "no FreeCAD window answers"
    found = _results(result.output)
    if not found:
        return {}, f"the FreeCAD window gave no result: {result.error or 'no output'}"
    return found, ""


def findings(rel: str, fresh: dict, window: dict | None, window_note: str) -> tuple[list[str], list[str], str]:
    """``(failures, warnings, summary)`` for one assembly file."""
    fails: list[str] = []
    warns: list[str] = []
    if fresh.get("error"):
        fails.append(f"{rel}: FreeCAD could not check it: {fresh['error']}")
    partial = ", ".join(fresh.get("partial", []))
    by_label = {a["assembly"]: a for a in (window or {}).get("assemblies", [])}
    joints = 0
    for entry in fresh.get("assemblies", []):
        name = entry["assembly"]
        joints += entry.get("joints", 0)
        for joint, prop, sub in entry.get("unresolved", []):
            where = f" ({partial} loaded partly: an object outside the linked Part is not loaded)" \
                if partial else ""
            fails.append(f"{rel}: joint {joint!r} {prop} does not resolve: {sub or '(empty)'}{where}")
        if entry.get("error"):
            fails.append(f"{rel}: assembly {name!r}: {entry['error']}")
        if entry.get("solve") not in (0, None):
            fails.append(f"{rel}: assembly {name!r} does not solve: solve() returned {entry['solve']}")
        seen = by_label.get(name)
        if seen is not None and seen.get("redundant") is not None:
            if seen["redundant"]:
                fails.append(f"{rel}: FreeCAD marks these joints as redundant: "
                             f"{', '.join(seen['redundant'])}")
            if seen["conflicting"]:
                fails.append(f"{rel}: FreeCAD marks these joints as conflicting: "
                             f"{', '.join(seen['conflicting'])}")
        else:
            reason = (seen or {}).get("note") or window_note
            for joint in entry.get("loops", []):
                warns.append(f"{rel}: joint {joint!r} closes a loop, so it may be redundant "
                             f"({reason}; open the assembly and use Assembly, Select "
                             "Redundant Constraints)")
    asked = any(a.get("redundant") is not None for a in by_label.values())
    summary = (f"{rel}: {joints} joints resolve in a fresh session and solve"
               + (", none redundant (FreeCAD window)" if asked else ""))
    return fails, warns, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--file", type=Path, action="append", default=None,
                        help="Check only this assembly (repeat for more)")
    parser.add_argument("--freecad", default=None,
                        help="FreeCAD window binary, for --window start")
    parser.add_argument("--freecadcmd", default=None,
                        help="FreeCADCmd binary for the fresh sessions (default: found on the PATH)")
    parser.add_argument("--window", choices=WINDOW_MODES, default="auto",
                        help="Ask the open window for redundant joints (auto), never, or "
                             "start a window for the job when none answers (start)")
    parser.add_argument("--timeout", type=float, default=600.0, help="Seconds per FreeCAD run")
    args = parser.parse_args(argv)
    root = args.root.resolve() if args.root else repo_root_from_script()

    paths = [p.resolve() for p in args.file] if args.file else assemblies(root)
    if not paths:
        print("ok    no assembly to solve")
        return 0
    if freecad_rules.find_freecad(args.freecadcmd, gui=False) is None:
        print("FAIL  FreeCADCmd was not found, so no assembly was opened. Install FreeCAD, "
              "or pass --freecadcmd")
        return 1

    def rel_of(path: Path) -> str:
        try:
            return path.relative_to(root).as_posix()
        except ValueError:
            return str(path)

    ready: list[Path] = []
    all_ok = True
    for path in paths:
        missing, placeholders = linked_files(path)
        if missing:
            all_ok = False
            print(f"FAIL  {rel_of(path)}: links to files that are missing:")
            for item in missing:
                print(f"      {item}")
        elif placeholders:
            print(f"WARN  {rel_of(path)}: not solved, {len(placeholders)} linked files are Git LFS "
                  "placeholders. Run git lfs pull (also in the submodules), then check again")
        else:
            ready.append(path)

    window_results, window_note = run_window(ready, args.window, args.freecad, args.timeout)
    for path in ready:
        rel = rel_of(path)
        fresh, error = run_fresh(path, args.freecadcmd, args.timeout)
        if fresh is None:
            all_ok = False
            print(f"FAIL  {rel}: {error}")
            continue
        fails, warns, summary = findings(rel, fresh, window_results.get(str(path)), window_note)
        if fails:
            all_ok = False
            print(f"FAIL  {rel}")
            for line in fails:
                print(f"      {line}")
        else:
            print(f"ok    {summary}")
        for line in warns:
            print(f"WARN  {line}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

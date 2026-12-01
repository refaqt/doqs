"""Check that every simulation case can be re-run and that its result is current.

A finding is one of these:

- a folder under `simulation/cases/` without a `case.toml`, so nobody can re-run it;
- a case whose `case.toml` or `run.py` cannot be read;
- a case that was never run with `doqs sim run`, so it has no `run.json`;
- a case whose inputs changed after its last run: a case file, a parameter
  value, or an input file such as a STEP export;
- a case whose last run failed a criterion.

This check never runs a solver. Solvers can be slow and may not be installed;
`doqs sim run --stale` runs the cases. Everything is a warning by default, so a
machine's CI stays green when its doqs pin moves. `--strict-simulation` turns
the findings into failures. Reads only; never writes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import simulation
from naming_rules import repo_root_from_script


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--strict-simulation", action="store_true", help="Fail on a finding")
    args = parser.parse_args(argv)
    root = args.root.resolve() if args.root else repo_root_from_script()
    cases, _ = simulation.find_cases(root)
    findings = simulation.check(root)
    if not findings:
        print(f"ok    simulation: {len(cases)} cases, all current and passing")
        return 0
    label = "FAIL" if args.strict_simulation else "WARN"
    print(f"{label}  simulation: {len(findings)} findings in {len(cases)} cases. "
          "Run 'doqs sim list'; re-run with 'doqs sim run --stale'. "
          "See doqs/docs/architecture/simulation-and-measurement.md")
    for line in findings:
        print(f"      {line}")
    return 1 if args.strict_simulation else 0


if __name__ == "__main__":
    sys.exit(main())

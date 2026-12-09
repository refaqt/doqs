"""Run the DOQS validation gates.

This runs the same seven gates it has always run, and nothing else. That is the
contract: a machine repository can bump its doqs pin without its CI suddenly
gaining checks nobody asked for.

`python doqs/doqs.py check` runs these seven **plus** three checks on generated
files (`resolve_params --table --check`, `resolve_instance --check`,
`apply_licenses --check`). Move your CI to that command when you are ready for
them; see `doqs list`.

The gate list itself lives in `cli.GATES`, so the two commands cannot drift.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from cli import GATES, report, run_steps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run all DOQS validation scripts.")
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Machine repo root (passed to scripts that support it)",
    )
    parser.add_argument(
        "--expected-version",
        default=None,
        help="Passed to validate_okh.py for release tagging",
    )
    parser.add_argument(
        "--strict-lexicon",
        action="store_true",
        help="Passed to validate_names.py",
    )
    parser.add_argument(
        "--strict-parametric",
        action="store_true",
        help="Passed to validate_variants.py and validate_cad.py: fail on a "
             "parameter with no source, a free sketch, a typed size, or a "
             "joint on a face, an edge or a point",
    )
    parser.add_argument(
        "--strict-visibility",
        action="store_true",
        help="Passed to validate_cad.py: fail on a mounting frame, its axes "
             "or planes, or a joint saved visible",
    )
    args = parser.parse_args(argv)

    extra: dict[str, list[str]] = {}
    if args.expected_version:
        extra["validate_okh.py"] = ["--expected-version", args.expected_version]
    if args.strict_lexicon:
        extra["validate_names.py"] = ["--strict-lexicon"]
    if args.strict_parametric:
        extra["validate_variants.py"] = ["--strict-parametric"]
        extra["validate_cad.py"] = ["--strict-parametric"]
    if args.strict_visibility:
        extra.setdefault("validate_cad.py", []).append("--strict-visibility")

    return report(run_steps(GATES, args.root, extra), "all validators passed")


if __name__ == "__main__":
    raise SystemExit(main())

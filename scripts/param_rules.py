"""Sparse parameter merging and safe expression evaluation for DOQS variant models.

A module's parameter set lives in ``cad/params/``:

* ``default.csv`` lists **every** alias (the dense base set).
* ``<model>.csv`` is a **sparse override** — only the rows that differ.

A ``value`` may start with ``=`` to make it a *derived* parameter, an arithmetic
expression over other aliases.  Derived rows live once, in ``default.csv``, so a
length override usually shrinks to a single row.  See ``docs/variants.md``.

Every other row is *independent*: a number someone chose.  ``basis`` and
``source`` say why it has that value — a requirement, a supplier part, a
standard, a simulation, or a recorded design choice.  A derived row needs
neither, because its expression is the reason.  See
``docs/decisions/2026-10-06_every-dimension-has-a-source.md``.
"""
from __future__ import annotations

import ast
import csv
import math
import operator
import re
import tomllib
from pathlib import Path

from naming_rules import family_root, is_under_tooling_submodule

PARAM_HEADERS = ("alias", "value", "unit", "basis", "source", "description")

#: Where an independent value comes from, and what ``source`` must then hold.
#: ``catalogue``, ``estimated`` and ``measured`` mean the same as for our own
#: models in a parts library (``intake_rules.VALUE_BASES``).
PARAM_BASES = {
    "requirement": "the SysML requirement it comes from, like XAxis::TravelRequirement.travel_mm",
    "catalogue": "the supplier document and page, like docs/datasheets/hgr.pdf p12",
    "estimated": "the figure it was read from",
    "measured": "who measured the real part, and when",
    "standard": "the standard and size, like ISO 4762 M6",
    "simulation": "the file under simulation/ that gives the value",
    "design": "a file in docs/decisions/, or a short reason",
}

#: Cap on ``**`` exponents so a stray formula cannot hang the resolver.
MAX_EXPONENT = 64

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_FUNCTIONS = {
    "min": min,
    "max": max,
    "abs": abs,
    "round": round,
    "ceil": math.ceil,
    "floor": math.floor,
}


class ParamError(Exception):
    """Raised for malformed parameter files, bad expressions, or cycles."""


def _eval_node(node: ast.AST, values: dict[str, float], alias: str) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, values, alias)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ParamError(f"alias {alias!r}: only numeric constants are allowed")
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in values:
            raise ParamError(f"alias {alias!r}: unknown alias {node.id!r} in expression")
        return values[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand, values, alias))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_node(node.left, values, alias)
        right = _eval_node(node.right, values, alias)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
            raise ParamError(f"alias {alias!r}: exponent {right} exceeds {MAX_EXPONENT}")
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ParamError(f"alias {alias!r}: division by zero")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS:
            allowed = ", ".join(sorted(_FUNCTIONS))
            raise ParamError(f"alias {alias!r}: only these functions are allowed: {allowed}")
        if node.keywords:
            raise ParamError(f"alias {alias!r}: keyword arguments are not allowed")
        args = [_eval_node(a, values, alias) for a in node.args]
        return _FUNCTIONS[node.func.id](*args)
    raise ParamError(
        f"alias {alias!r}: expression element {type(node).__name__} is not allowed"
    )


def evaluate(expression: str, values: dict[str, float], alias: str = "?") -> float:
    """Evaluate one ``=``-prefixed expression against already-resolved aliases."""
    text = expression.lstrip("=").strip()
    if not text:
        raise ParamError(f"alias {alias!r}: empty expression")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ParamError(f"alias {alias!r}: cannot parse expression {text!r}: {exc}") from exc
    return _eval_node(tree, values, alias)


def is_expression(value: str) -> bool:
    return value.strip().startswith("=")


def format_value(value: float) -> str:
    """Render a resolved number the way a hand-written CSV would."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _strip_comments(lines):
    """Drop ``#`` comment lines so a generated file can carry a provenance header.

    Only params CSVs may carry comments.  Generated BOM files must not:
    ``validate_names.check_bom_file`` reads them with a plain ``csv.DictReader``
    and requires the first row to be exactly ``naming_rules.BOM_HEADERS``.
    """
    for line in lines:
        if line.lstrip().startswith("#"):
            continue
        yield line


def load_param_csv(path: Path) -> dict[str, dict[str, str]]:
    """Read a params CSV into an ordered ``alias -> row`` mapping."""
    if not path.exists():
        raise ParamError(f"params file not found: {path}")
    rows: dict[str, dict[str, str]] = {}
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(_strip_comments(f))
        if reader.fieldnames is None:
            raise ParamError(f"empty params file: {path}")
        headers = tuple(h.strip() for h in reader.fieldnames)
        if headers[0] != "alias" or "value" not in headers:
            raise ParamError(
                f"{path}: header must start with 'alias' and contain 'value'; got {list(headers)}"
            )
        for line_no, row in enumerate(reader, start=2):
            alias = (row.get("alias") or "").strip()
            if not alias or alias.startswith("#"):
                continue
            if alias in rows:
                raise ParamError(f"{path}:{line_no}: duplicate alias {alias!r}")
            rows[alias] = {k: (v or "").strip() for k, v in row.items() if k}
    return rows


def merge_params(
    base: dict[str, dict[str, str]],
    *overrides: dict[str, dict[str, str]],
) -> dict[str, dict[str, str]]:
    """Apply sparse overrides onto a dense base set.

    An override row replaces the base ``value``.  ``unit``, ``basis``,
    ``source`` and ``description`` are inherited from the base when the
    override leaves them empty, so an override file can be a single
    ``alias,value`` pair.
    """
    merged = {alias: dict(row) for alias, row in base.items()}
    for override in overrides:
        for alias, row in override.items():
            if alias in merged:
                target = merged[alias]
                target["value"] = row.get("value", "")
                for key in ("unit", "basis", "source", "description"):
                    if row.get(key):
                        target[key] = row[key]
            else:
                merged[alias] = dict(row)
    return merged


def resolve(params: dict[str, dict[str, str]]) -> dict[str, str]:
    """Evaluate every ``=`` expression, returning ``alias -> literal value``.

    Resolution is iterative so derived parameters may reference each other in
    any order.  A parameter that can never be resolved is reported as a cycle.
    """
    literal: dict[str, float] = {}
    text: dict[str, str] = {}
    pending: dict[str, str] = {}

    for alias, row in params.items():
        value = row.get("value", "")
        if is_expression(value):
            pending[alias] = value
            continue
        try:
            literal[alias] = float(value)
        except ValueError:
            text[alias] = value

    while pending:
        progressed = False
        for alias in list(pending):
            try:
                literal[alias] = evaluate(pending[alias], literal, alias)
            except ParamError as exc:
                if "unknown alias" in str(exc):
                    continue
                raise
            del pending[alias]
            progressed = True
        if not progressed:
            stuck = ", ".join(sorted(pending))
            raise ParamError(
                f"cannot resolve (circular reference or unknown alias): {stuck}"
            )

    resolved = {alias: format_value(value) for alias, value in literal.items()}
    resolved.update(text)
    return {alias: resolved[alias] for alias in params if alias in resolved}


def params_dir(module_dir: Path) -> Path:
    return module_dir / "cad" / "params"


def declared_models(module_dir: Path) -> list[str]:
    """Model slugs implied by the CSV files present in ``cad/params/``."""
    directory = params_dir(module_dir)
    if not directory.is_dir():
        return []
    # Only the files directly in cad/params/. A role's brand overrides live in
    # cad/params/options/ of the role module and are not models.
    names = sorted(p.stem for p in directory.glob("*.csv") if p.is_file())
    return ["default"] + [n for n in names if n != "default"]


def params_owner(module_dir: Path) -> Path:
    """The module whose ``cad/params/`` drives ``module_dir``.

    A core — or any ordinary parametric module — owns its parameters and comes
    back unchanged, so a caller can pass whatever the user typed on
    ``--module``.  A **composition** module is thin by design: it holds no
    ``cad/`` at all, and its ``okh.toml`` names the core that holds the
    numbers, by a path relative to the family root::

        [composition]
        core = "modules/linear-stage"

    ``module_dir`` must be resolved: the family root is found by walking
    parents for a ``catalog.toml``.
    """
    if (params_dir(module_dir) / "default.csv").exists():
        return module_dir

    okh = module_dir / "okh.toml"
    if not okh.exists():
        raise ParamError(
            f"{module_dir.name} has no cad/params/default.csv and no okh.toml — "
            "nothing declares where its parameters live"
        )
    try:
        with open(okh, "rb") as f:
            manifest = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ParamError(f"{okh}: {exc}") from exc

    core_rel = manifest.get("composition", {}).get("core")
    if not core_rel:
        raise ParamError(
            f"{module_dir.name} has no cad/params/default.csv and its okh.toml "
            "declares no [composition] core — nothing owns its parameters"
        )

    family = family_root(module_dir)
    if family is None:
        raise ParamError(
            f"{module_dir.name}: [composition] found but no catalog.toml in any "
            "parent — compositions live inside a family repo"
        )

    core = family / core_rel
    if not (core / "okh.toml").exists():
        raise ParamError(
            f"{module_dir.name}: [composition] core {core_rel!r} not found in the family"
        )
    if not (params_dir(core) / "default.csv").exists():
        raise ParamError(
            f"{module_dir.name}: its core {core_rel} has no cad/params/default.csv"
        )
    return core

def resolve_model(module_dir: Path, model: str = "default") -> dict[str, dict[str, str]]:
    """Merge ``default.csv`` with ``<model>.csv`` and evaluate expressions.

    Returns the full rows with ``value`` replaced by the resolved literal, so
    callers keep ``unit`` and ``description`` for writing back out.
    """
    directory = params_dir(module_dir)
    merged = load_param_csv(directory / "default.csv")
    if model != "default":
        override_path = directory / f"{model}.csv"
        if not override_path.exists():
            raise ParamError(f"unknown model {model!r}: {override_path} does not exist")
        merged = merge_params(merged, load_param_csv(override_path))
    values = resolve(merged)
    out: dict[str, dict[str, str]] = {}
    for alias, row in merged.items():
        resolved_row = dict(row)
        resolved_row["value"] = values.get(alias, row.get("value", ""))
        out[alias] = resolved_row
    return out


def nearest_params(module_dir: Path) -> tuple[Path | None, dict[str, dict[str, str]]]:
    """The default parameters that drive ``module_dir``, with values resolved.

    A role module keeps no ``default.csv``: its override files change the
    parameters of the module above it. So this looks in ``module_dir``, then
    in each parent, and takes the first ``cad/params/default.csv``. Returns
    ``(that file, rows)``, or ``(None, {})`` when no module above has one.
    """
    for candidate in (module_dir, *module_dir.parents):
        if (params_dir(candidate) / "default.csv").is_file():
            return params_dir(candidate) / "default.csv", resolve_model(candidate)
        if (candidate / ".git").exists():
            break
    return None, {}


def resolve_option(module_dir: Path, option: str) -> Path | None:
    """The override file of one realisation: ``<role>#<realisation>``.

    ``<role>`` is the role module under ``module_dir/modules/``. Returns the
    path of the realisation's ``params`` file, or None when the realisation
    changes no parameter. Raises ParamError when the role or the realisation
    does not exist. See docs/requirements-to-cad.md.
    """
    job, sep, name = option.partition("#")
    if not sep or not job or not name:
        raise ParamError(f"option {option!r} must be <role module>#<realisation>, like linear-guide#hiwin")
    role_dir = module_dir / "modules" / job
    okh = role_dir / "okh.toml"
    if not okh.is_file():
        raise ParamError(f"option {option!r}: no role module at modules/{job}/")
    try:
        with open(okh, "rb") as f:
            manifest = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ParamError(f"{okh}: {exc}") from exc
    role = manifest.get("role")
    if not isinstance(role, dict):
        raise ParamError(f"option {option!r}: modules/{job}/okh.toml has no [role]")
    for entry in role.get("realisation", []) or []:
        if isinstance(entry, dict) and str(entry.get("name", "")) == name:
            params = entry.get("params")
            if not params:
                return None
            path = role_dir / str(params)
            if not path.is_file():
                raise ParamError(f"option {option!r}: params file not found: modules/{job}/{params}")
            return path
    raise ParamError(f"option {option!r}: modules/{job} has no realisation named {name!r}")


def configuration(module_dir: Path, name: str) -> dict:
    """The ``[[configuration]]`` entry called ``name`` in the module's okh.toml."""
    okh = module_dir / "okh.toml"
    try:
        with open(okh, "rb") as f:
            manifest = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ParamError(f"{okh}: {exc}") from exc
    for entry in manifest.get("configuration", []) or []:
        if isinstance(entry, dict) and str(entry.get("name", "")) == name:
            return entry
    known = [str(e.get("name")) for e in manifest.get("configuration", []) or [] if isinstance(e, dict)]
    raise ParamError(f"no [[configuration]] {name!r} in {okh} (known: {', '.join(known) or 'none'})")


def resolve_configuration(module_dir: Path, name: str) -> tuple[str, dict[str, dict[str, str]]]:
    """Merge ``default``, the configuration's model, then each option, in order.

    Returns the model slug and the resolved rows, like ``resolve_model``.
    A later file wins over an earlier one: the brand overrides come last.
    """
    entry = configuration(module_dir, name)
    model = str(entry.get("model") or "default")
    directory = params_dir(module_dir)
    merged = load_param_csv(directory / "default.csv")
    if model != "default":
        override_path = directory / f"{model}.csv"
        if not override_path.exists():
            raise ParamError(f"configuration {name!r}: unknown model {model!r}")
        merged = merge_params(merged, load_param_csv(override_path))
    for option in entry.get("options", []) or []:
        path = resolve_option(module_dir, str(option))
        if path is not None:
            merged = merge_params(merged, load_param_csv(path))
    values = resolve(merged)
    out: dict[str, dict[str, str]] = {}
    for alias, row in merged.items():
        resolved_row = dict(row)
        resolved_row["value"] = values.get(alias, row.get("value", ""))
        out[alias] = resolved_row
    return model, out


def write_param_csv(path: Path, rows: dict[str, dict[str, str]], *, header: str = "") -> None:
    """Write resolved params, sorted by alias, with an optional comment header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        for line in header.strip().splitlines() if header else []:
            f.write(f"# {line.lstrip('# ')}\n")
        writer = csv.DictWriter(f, fieldnames=list(PARAM_HEADERS))
        writer.writeheader()
        for alias in sorted(rows):
            row = rows[alias]
            writer.writerow({k: row.get(k, "") for k in PARAM_HEADERS})


#: ``requirement Name``, ``requirement def Name`` and ``attribute name`` in a
#: SysML v2 text file.  Quoted names (``'Travel requirement'``) count too.
_SYSML_NAME = re.compile(
    r"\b(requirement|attribute)\s+(?:def\s+)?(?:'([^']+)'|([A-Za-z_]\w*))")


def sysml_names(root: Path) -> tuple[set[str], set[str]]:
    """Requirement names and attribute names declared in ``*.sysml`` under root.

    The tooling submodules are skipped: their example models are not this
    machine's requirements.
    """
    requirements: set[str] = set()
    attributes: set[str] = set()
    for path in sorted(root.rglob("*.sysml")):
        if is_under_tooling_submodule(path, root):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for kind, quoted, plain in _SYSML_NAME.findall(text):
            (requirements if kind == "requirement" else attributes).add(quoted or plain)
    return requirements, attributes


def _requirement_problem(source: str, names: tuple[set[str], set[str]]) -> str | None:
    """Why ``Package::Requirement.attribute`` names nothing in the SysML model."""
    requirements, attributes = names
    last = source.split("::")[-1].strip()
    requirement, _, attribute = last.partition(".")
    requirement = requirement.strip().strip("'")
    attribute = attribute.strip().strip("'")
    if requirement not in requirements:
        return (f"no requirement called {requirement!r} in any architecture/*.sysml. "
                "Add it to the model, or fix the name")
    if attribute and attribute not in attributes:
        return f"requirement {requirement!r} has no attribute called {attribute!r}"
    return None


def param_source_problems(
    rows: dict[str, dict[str, str]],
    base_dir: Path,
    root: Path,
    names: tuple[set[str], set[str]] | None = None,
    *,
    override: bool = False,
) -> tuple[list[str], list[str]]:
    """Why a parameter file does not say where each independent value comes from.

    Returns ``(problems, notes)``.  A note is never an error: an estimate is a
    known placeholder, not a missing reason.

    ``base_dir`` is the module directory: ``simulation`` and ``design`` paths
    are read relative to it first, then relative to ``root``.  In an override
    file (``override=True``) an empty ``basis`` is inherited from
    ``default.csv``, so only a filled one is checked.
    """
    problems: list[str] = []
    notes: list[str] = []
    for alias, row in rows.items():
        value = row.get("value", "")
        basis = (row.get("basis") or "").strip()
        source = (row.get("source") or "").strip()
        if is_expression(value):
            if basis or source:
                problems.append(
                    f"{alias}: derived from {value.strip()!r}, so the expression is its "
                    "reason. Leave basis and source empty, or make it an independent value")
            continue
        if not basis:
            if not override:
                problems.append(
                    f"{alias}: independent value {value!r} has no basis. Say where it comes "
                    f"from ({', '.join(PARAM_BASES)}), or derive it with '=' from other values")
            continue
        if basis not in PARAM_BASES:
            problems.append(f"{alias}: basis must be one of {tuple(PARAM_BASES)}, got {basis!r}")
            continue
        if not source:
            problems.append(f"{alias}: basis is {basis!r}, so source must give {PARAM_BASES[basis]}")
            continue
        if basis == "requirement":
            if names is None:
                names = sysml_names(root)
            problem = _requirement_problem(source, names)
            if problem:
                problems.append(f"{alias}: {problem}")
        elif basis in ("simulation", "design"):
            target = source.split("#", 1)[0].strip()
            looks_like_path = basis == "simulation" or target.endswith(".md")
            if looks_like_path and not (
                (base_dir / target).exists() or (root / target).exists()
            ):
                problems.append(f"{alias}: source {target!r} does not exist")
        elif basis == "estimated":
            notes.append(
                f"{alias}: estimated from a figure, so only a placeholder. Replace it with "
                "a catalogue value or a measurement of a real part")
    return problems, notes

"""``fers``: the FERS command line.

A thin adapter over the SDK and the engine wheel for shells, scripts, CI jobs
and coding agents. Every large output (solved results, schemas, reports) goes to
a file; stdout carries one line per command, or a JSON object with ``--json``,
plus a "DO NOT USE" line when a solve's results must not be used.

Exit codes::

    0  done; for ``check``, every check passes
    1  the engine refused or failed the solve
    2  bad input: a missing file, invalid JSON, a model that fails the schema
       (for ``check``, and ``validate --strict``, also a key the schema does not know)
    3  licence: no key where one is needed, a rejected key, a licence timeout
    4  solved, but do not use the numbers: a result set has errors (a
       mechanism is ``singular_model``, a load that the solve lost
       ``reactions_miss_load``), did not converge, or the results
       record ``solve_failures`` or ``load_case_failures``, or self-weight
       reaches none of the load combinations (``self_weight_not_in_combinations``),
       or the engine ignored input fields it does not know (``ignored_input_fields``)
    5  ``check``: nothing decided: a check is Indeterminate, left combinations
       unsolved, did not check some members (NotChecked: a steel check on
       timber), or the model has no checks
    6  ``check``: a check fails (utilization above 1)

A ``check`` that meets several of these exits with the first of 4, 6, 5.

``FERS_API_KEY`` supplies the API key when ``--api-key`` is not given, and
``FERS_SOLVE_TOKEN`` the offline Premium token when ``--solve-token`` is not;
``FERS_LICENSE_TIMEOUT`` is read by the engine. Without a key the engine runs
at free-tier limits and makes no network call; a token is checked offline.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import warnings
from importlib import metadata
from pathlib import Path
from typing import Any, Optional

import fers_calculations

EXIT_OK = 0
EXIT_ENGINE = 1
EXIT_INPUT = 2
EXIT_LICENCE = 3
EXIT_UNTRUSTWORTHY = 4
EXIT_UNDECIDED = 5
EXIT_FAILS = 6

# The engine raises RuntimeError for a solve failure and for a licence failure
# alike; the message tells them apart.
_LICENCE_PATTERN = re.compile(
    r"licen[cs]e|api[ _-]?key|premium|unauthori[sz]ed|forbidden|\b40[13]\b"
    r"|member limit|limit exceeded|exceeds allowed maximum",
    re.IGNORECASE,
)

# Results files up to this size are read back for the summary line; above it
# only the size is reported, which is what a ResultRequest is for.
_SUMMARY_MAX_BYTES = 64 * 1024 * 1024

# Warnings whose results leave out part of what was asked for: a solve that
# carries one exits 4, as one with errors does.
_UNTRUSTWORTHY_WARNINGS = {"self_weight_not_in_combinations", "ignored_input_fields"}

# Keys FERS Cloud and earlier FERS versions write that the engine reads nowhere: not
# reported as ignored. The engine skips the same list when it warns about ignored
# fields (`fers_calculations`, src/functions/ignored_fields.rs); keep the two equal.
_KNOWN_EXTRA_KEYS = frozenset(
    {
        "$.model.nodes[].classification",
        "$.settings.unit_settings.weightUnit",
        "$.settings.general_info.description",
        "$.settings.id",
        "$.analysis.options.id",
        "$.analysis.options.solver",
        "$.analysis.load_cases[].rotation_imperfections",
        "$.analysis.load_cases[].translation_imperfections",
        "$.resultsbundle",
    }
)

_EXAMPLE_FILE = re.compile(r"^\d{3}_.*\.py$")


# Output


def _emit(as_json: bool, payload: dict[str, Any], line: str) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, default=str))
    else:
        print(line)


def _fail(code: int, message: str, as_json: bool = False) -> int:
    if as_json:
        print(json.dumps({"ok": False, "exit_code": code, "error": message}, indent=2))
    else:
        print(f"error: {message}", file=sys.stderr)
    return code


def _fmt_bytes(n: int) -> str:
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} kB"
    return f"{n / (1024 * 1024):.1f} MB"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


# Shared helpers


def _read_model(path: Path) -> tuple[str, Any]:
    """The file's text, and the JSON in it."""
    if not path.is_file():
        raise FileNotFoundError(f"no such file: {path}")
    text = path.read_text(encoding="utf-8-sig")
    return text, json.loads(text)


def _notes(document: Any) -> list[str]:
    """What the owner of this model should know of it, said on stderr and for the JSON answer."""
    from fers_core.members.older_curves import older_curves

    note = older_curves(document)
    return _say([note] if note else [])


def _say(notes: list[str]) -> list[str]:
    for note in notes:
        print(f"note: {note}", file=sys.stderr)
    return notes


def _api_key(args: argparse.Namespace) -> Optional[str]:
    key = getattr(args, "api_key", None) or os.environ.get("FERS_API_KEY")
    return key or None


def _engine_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    token = getattr(args, "solve_token", None) or os.environ.get("FERS_SOLVE_TOKEN")
    if token:
        kwargs["solve_token"] = token
    key = _api_key(args)
    if key:
        kwargs["api_key"] = key
    timeout = getattr(args, "license_timeout", None)
    if timeout is not None:
        kwargs["license_timeout"] = timeout
    return kwargs


def _classify_engine_error(exc: BaseException) -> int:
    if isinstance(exc, fers_calculations.FersTimeoutError):
        return EXIT_LICENCE
    if _LICENCE_PATTERN.search(str(exc)):
        return EXIT_LICENCE
    return EXIT_ENGINE


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _seismic_errors(results: Any) -> list[Any]:
    """The errors on the seismic results, each once: what combines the directions repeats theirs."""
    found: list[Any] = []
    for method in ("lateral_force", "modal_response_spectrum"):
        answer = _field(_field(results, "seismic"), method)
        directions = _field(answer, "per_direction") or []
        for result_set in [*(_field(d, "combined") for d in directions), _field(answer, "combined")]:
            errors = _field(_field(result_set, "errors_and_warnings"), "errors") or []
            found += [message for message in errors if message not in found]
    return found


def _assess(results: Any) -> dict[str, Any]:
    """What a solve produced and whether to trust it, from a results dict or ResultsBundle."""
    loadcases = _field(results, "loadcases") or {}
    loadcombinations = _field(results, "loadcombinations") or {}
    not_converged = 0
    error_codes: list[str] = []
    warning_codes: list[str] = []
    first_error = None
    untrustworthy_warning = None
    error_messages: list[Any] = []
    warning_messages: list[Any] = []
    for result_set in [*loadcases.values(), *loadcombinations.values()]:
        diagnostics = _field(result_set, "solver_diagnostics") or {}
        if _field(diagnostics, "converged") is False:
            not_converged += 1
        messages = _field(result_set, "errors_and_warnings") or {}
        error_messages += _field(messages, "errors") or []
        warning_messages += _field(messages, "warnings") or []
    seismic_errors = _seismic_errors(results)
    error_messages += seismic_errors
    for message in error_messages:
        code = message if isinstance(message, str) else _field(message, "code")
        if code and code not in error_codes:
            error_codes.append(code)
        if first_error is None:
            first_error = message if isinstance(message, str) else _field(message, "message")
    # These have a list of their own; the engine also puts some of it on the result sets above.
    said = {_field(message, "message") for message in [*error_messages, *warning_messages]}
    for analysis in ("seismic", "time_history"):
        own = _field(_field(results, analysis), "warnings") or []
        warning_messages += [message for message in own if _field(message, "message") not in said]
    for message in warning_messages:
        code = message if isinstance(message, str) else _field(message, "code")
        if code and code not in warning_codes:
            warning_codes.append(code)
        if code in _UNTRUSTWORTHY_WARNINGS and untrustworthy_warning is None:
            untrustworthy_warning = _field(message, "message")
    solve_failures = _field(results, "solve_failures") or []
    load_case_failures = _field(results, "load_case_failures") or []
    if first_error is None:
        # A failed load case or combination has no result set to carry its error.
        first_error = next(
            (_field(f, "error") for f in [*load_case_failures, *solve_failures] if _field(f, "error")),
            None,
        )
    return {
        "load_cases": len(loadcases),
        "load_combinations": len(loadcombinations),
        "solve_failures": len(solve_failures),
        "load_case_failures": len(load_case_failures),
        "not_converged": not_converged,
        "errors": len(error_messages),
        "seismic_errors": len(seismic_errors),
        "warnings": len(warning_messages),
        "error_codes": error_codes,
        "warning_codes": warning_codes,
        "first_error": first_error,
        "untrustworthy_warning": untrustworthy_warning,
        "unity_checks": len(_field(results, "unity_check_results") or []),
    }


def _untrustworthy(summary: dict[str, Any]) -> list[str]:
    """Why the numbers of a solve must not be used; empty when they can be."""
    reasons = []
    if summary["errors"]:
        codes = ", ".join(summary["error_codes"]) or "no code"
        reasons.append(f"{_count(summary['errors'], 'solver error')} ({codes})")
    if summary["not_converged"]:
        reasons.append(f"{_count(summary['not_converged'], 'result set')} did not converge")
    failures = summary["solve_failures"] + summary["load_case_failures"]
    if failures:
        reasons.append(_count(failures, "recorded failure"))
    flagged = [code for code in summary["warning_codes"] if code in _UNTRUSTWORTHY_WARNINGS]
    if flagged:
        reasons.append(f"warning {', '.join(flagged)}")
    return reasons


def _not_to_use(summary: dict[str, Any]) -> str:
    """The seismic results alone, where every load case and combination is sound."""
    beside = {**summary, "errors": summary["errors"] - summary["seismic_errors"]}
    return "these results" if _untrustworthy(beside) else "the seismic results"


def _do_not_use_detail(summary: dict[str, Any]) -> str:
    """What follows "DO NOT USE these results": the first error, or else the warning."""
    message = summary.get("first_error") or summary.get("untrustworthy_warning")
    return f": {message}" if message else ""


def _summarise_results_file(path: Path) -> dict[str, Any]:
    """Counts from a solved document: result sets, failures, convergence, messages."""
    size = path.stat().st_size
    summary: dict[str, Any] = {"path": str(path), "bytes": size}
    if size > _SUMMARY_MAX_BYTES:
        summary["note"] = "file too large to summarise; narrow it with result_requests"
        return summary
    with path.open("r", encoding="utf-8-sig") as fh:
        document = json.load(fh)
    summary.update(_assess(document.get("results") or {}))
    return summary


def _summary_line(summary: dict[str, Any], seconds: float) -> str:
    if "load_cases" not in summary:
        size = _fmt_bytes(summary["bytes"])
        return f"solved in {seconds:.1f} s -> {summary['path']} ({size}; {summary['note']})"
    parts = [
        _count(summary["load_cases"], "load case"),
        _count(summary["load_combinations"], "combination"),
    ]
    failures = summary["solve_failures"] + summary["load_case_failures"]
    if failures:
        parts.append(_count(failures, "recorded failure"))
    if summary["not_converged"]:
        parts.append(f"{summary['not_converged']} not converged")
    if summary["errors"]:
        parts.append(_count(summary["errors"], "error"))
    if summary["warnings"]:
        codes = f" ({', '.join(summary['warning_codes'])})" if summary["warning_codes"] else ""
        parts.append(f"{_count(summary['warnings'], 'warning')}{codes}")
    if summary["unity_checks"]:
        parts.append(_count(summary["unity_checks"], "unity check"))
    size = _fmt_bytes(summary["bytes"])
    line = f"solved: {', '.join(parts)} in {seconds:.1f} s -> {summary['path']} ({size})"
    if summary.get("verdict") == "untrustworthy":
        line += f"\nDO NOT USE {_not_to_use(summary)}{_do_not_use_detail(summary)}"
    return line


def _sdk_version() -> str:
    try:
        return metadata.version("FERS")
    except metadata.PackageNotFoundError:
        return "unknown"


def _examples_dir() -> Path:
    import fers_core

    return Path(fers_core.__file__).parent / "examples"


def _list_examples() -> list[Path]:
    return sorted(p for p in _examples_dir().iterdir() if _EXAMPLE_FILE.match(p.name))


def _find_example(selector: str) -> Path:
    candidates = [p for p in _list_examples() if p.name == selector or p.name.startswith(selector)]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise FileNotFoundError(f"no example matches {selector!r}; try `fers examples list --all`")
    names = ", ".join(p.name for p in candidates)
    raise ValueError(f"{selector!r} matches more than one example: {names}")


# Commands


def cmd_solve(args: argparse.Namespace) -> int:
    """Solve a model file with the engine and write the solved document to a file.

    The JSON goes to the engine as it is; the engine validates it. The results
    never pass through this process: the engine streams them to ``--out``
    (default: ``<model>_results.json`` beside the model). Only a summary is
    printed, so a large result does not land in a terminal or an agent's context.
    """
    model = Path(args.model)
    out = Path(args.out) if args.out else model.with_name(f"{model.stem}_results.json")
    try:
        text, document = _read_model(model)
    except (OSError, ValueError) as exc:
        return _fail(EXIT_INPUT, str(exc), args.json)
    notes = _notes(document)
    del document  # the engine reads the text
    started = time.perf_counter()
    try:
        fers_calculations.calculate_to_file(text, str(out), **_engine_kwargs(args))
    except Exception as exc:  # the wheel raises RuntimeError for every refusal
        return _fail(_classify_engine_error(exc), str(exc), args.json)
    seconds = time.perf_counter() - started
    try:
        summary = _summarise_results_file(out)
    except (OSError, ValueError) as exc:
        return _fail(EXIT_ENGINE, f"solved, but the results file could not be read back: {exc}", args.json)
    summary["seconds"] = round(seconds, 3)
    # A file too large to read back is not judged here; its own messages are.
    reasons = _untrustworthy(summary) if "load_cases" in summary else []
    summary["verdict"] = "untrustworthy" if reasons else "ok"
    summary["reasons"] = reasons
    summary["ok"] = not reasons
    summary["exit_code"] = EXIT_UNTRUSTWORTHY if reasons else EXIT_OK
    summary["notes"] = notes
    _emit(args.json, summary, _summary_line(summary, seconds))
    return summary["exit_code"]


def _validate_against_schema(raw: dict[str, Any]) -> tuple[dict[str, Any], Any, list[dict[str, Any]]]:
    """The document as validated, the parsed schema model and the older enum spellings it read.

    Raises pydantic's ``ValidationError`` when the document does not match the schema.
    """
    import copy

    from pydantic import ValidationError

    from fers_core.settings.engine_aliases import canonicalise_enum_spellings
    from fers_core.types.pydantic_models import FERS as InputSchema

    document = copy.deepcopy({**raw, "results": None})
    older: list[dict[str, Any]] = []
    try:
        parsed = InputSchema.model_validate(document)
    except ValidationError as first:
        older = canonicalise_enum_spellings(document, first.errors())
        if not older:
            raise
        parsed = InputSchema.model_validate(document)
    return document, parsed, older


def _ignored_keys(document: dict[str, Any], parsed: Any) -> list[str]:
    """Paths of the keys in `document` the engine ignores, less the ones callers are known to write."""
    known = parsed.model_dump(mode="json", by_alias=True, exclude_unset=True)
    return [
        path
        for path in _unknown_keys(document, known)
        if path != "$.results" and re.sub(r"\[\d+\]", "[]", path) not in _KNOWN_EXTRA_KEYS
    ]


def _unknown_keys(raw: Any, known: Any, path: str = "$") -> list[str]:
    """JSON paths of the keys in `raw` that validation dropped from `known`."""
    found: list[str] = []
    if isinstance(raw, dict) and isinstance(known, dict):
        for key, value in raw.items():
            where = f"{path}.{key}"
            if key not in known:
                found.append(where)
            else:
                found += _unknown_keys(value, known[key], where)
    elif isinstance(raw, list) and isinstance(known, list):
        for i, (item, kept) in enumerate(zip(raw, known)):
            found += _unknown_keys(item, kept, f"{path}[{i}]")
    return found


def _error_path(loc: tuple) -> str:
    return "$" + "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in loc)


def cmd_validate(args: argparse.Namespace) -> int:
    """Check a model file against the solver's input schema without solving.

    The file itself is validated, as the engine will read it: field names, enum
    values and nesting. An older enum spelling the engine still reads (``"Linear"``
    for ``"LINEAR"``) passes, with a note naming the schema's spelling. A key the
    schema does not know is reported with its path:
    the engine ignores it, so a misspelt optional field silently takes its default.
    ``--strict`` makes those an error. References between objects are checked by
    the engine at solve time. A model whose self-weight reaches none of its load
    combinations is refused, as ``run_analysis`` refuses it.
    """
    from pydantic import ValidationError

    from fers_core.settings.self_weight import self_weight_outside_combinations

    path = Path(args.model)
    try:
        _, raw = _read_model(path)
    except (OSError, ValueError) as exc:
        return _fail(EXIT_INPUT, str(exc), args.json)
    if not isinstance(raw, dict):
        return _fail(EXIT_INPUT, f"{path} holds a JSON {type(raw).__name__}, not a model object", args.json)
    notes = _notes(raw)
    try:
        document, parsed, older = _validate_against_schema(raw)
    except ValidationError as exc:
        problems = [f"{_error_path(e['loc'])}: {e['msg']}" for e in exc.errors()]
        if args.json:
            print(json.dumps({"ok": False, "exit_code": EXIT_INPUT, "errors": problems}, indent=2))
        else:
            print(f"error: {path} does not match the input schema:", file=sys.stderr)
            for problem in problems:
                print(f"  {problem}", file=sys.stderr)
        return EXIT_INPUT
    self_weight_problem = self_weight_outside_combinations(raw)
    if self_weight_problem:
        return _fail(EXIT_INPUT, f"{path}: {self_weight_problem}", args.json)
    unknown = _ignored_keys(document, parsed)
    model = raw.get("model") or {}
    analysis = raw.get("analysis") or {}
    counts = {
        "nodes": len(model.get("nodes") or []),
        "members": len(model.get("members") or []),
        "plates": len(model.get("plate_elements") or []),
        "solids": len(model.get("solid_bodies") or []),
        "load_cases": len(analysis.get("load_cases") or []),
        "load_combinations": len(analysis.get("load_combinations") or []),
    }
    code = EXIT_INPUT if unknown and args.strict else EXIT_OK
    older_spellings = [
        {"path": _error_path(o["loc"]), "value": o["found"], "schema_value": o["canonical"]} for o in older
    ]
    payload = {
        "ok": code == EXIT_OK,
        "exit_code": code,
        "path": str(path),
        **counts,
        "unknown_keys": unknown,
        "older_spellings": older_spellings,
        "notes": notes,
    }
    line = (
        f"valid: {_count(counts['nodes'], 'node')}, {_count(counts['members'], 'member')}, "
        f"{_count(counts['plates'], 'plate')}, "
        f"{_count(counts['solids'], 'solid') + ', ' if counts['solids'] else ''}"
        f"{_count(counts['load_cases'], 'load case')}, "
        f"{_count(counts['load_combinations'], 'combination')}"
    )
    if older_spellings:
        shown = ", ".join(
            f'{o["path"]} "{o["value"]}" (schema: "{o["schema_value"]}")' for o in older_spellings[:10]
        )
        if len(older_spellings) > 10:
            shown += f" and {len(older_spellings) - 10} more"
        line += f"\n{_count(len(older_spellings), 'older spelling')} the engine still reads: {shown}"
    if unknown:
        shown = ", ".join(unknown[:10]) + (f" and {len(unknown) - 10} more" if len(unknown) > 10 else "")
        verb = "refused" if args.strict else "ignored by the engine"
        line += f"\n{_count(len(unknown), 'unknown key')}, {verb}: {shown}"
        if code != EXIT_OK:
            line = line.replace("valid:", "invalid:", 1)
    _emit(args.json, payload, line)
    return code


def _keys_the_engine_would_ignore(path: Path) -> list[str]:
    """`_ignored_keys` of a model file; empty when it does not match the schema.

    ``check`` reads the file into SDK objects, which drop an unknown key before the
    engine could warn about it, so the file is scanned here. A file the schema
    rejects is left to the SDK reader, which has accepted such files all along.
    """
    from pydantic import ValidationError

    try:
        _, raw = _read_model(path)
        if not isinstance(raw, dict):
            return []
        document, parsed, _ = _validate_against_schema(raw)
    except (OSError, ValueError, ValidationError):
        return []
    return _ignored_keys(document, parsed)


def _first_sentence(text: Optional[str]) -> str:
    if not text:
        return ""
    return re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]


def cmd_schema(args: argparse.Namespace) -> int:
    """Print the solver's input schema, one of its definitions, or the list of them.

    The schema is the SDK's generated pydantic model of the engine's OpenAPI
    contract, so it is exactly what ``fers validate`` checks against.
    """
    from fers_core.types.pydantic_models import FERS as InputSchema

    schema = InputSchema.model_json_schema()
    definitions = schema.get("$defs") or {}
    # The whole schema runs to hundreds of kB: printed only when asked for by name.
    if args.list or not (args.root or args.all or args.out):
        rows = [("FERS", _first_sentence(schema.get("description")) or "the document root")]
        for name, definition in sorted(definitions.items()):
            rows.append((name, _first_sentence(definition.get("description"))))
        if args.json:
            print(json.dumps({"roots": [{"name": n, "description": d} for n, d in rows]}, indent=2))
        else:
            width = max(len(n) for n, _ in rows)
            for name, description in rows:
                print(f"{name:<{width}}  {description}")
            if not args.list:
                print(
                    "\n`fers schema <name>` prints one definition; `--all` or `--out FILE` the whole schema."
                )
        return EXIT_OK
    if args.root and args.root != "FERS":
        if args.root not in definitions:
            message = f"unknown schema root {args.root!r}; see `fers schema --list`"
            return _fail(EXIT_INPUT, message, args.json)
        payload: Any = definitions[args.root]
    else:
        payload = schema
    text = json.dumps(payload, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out} ({_fmt_bytes(len(text.encode('utf-8')))})")
    else:
        print(text)
    return EXIT_OK


def cmd_sections(args: argparse.Namespace) -> int:
    """List the section catalogues, or print one section's properties in SI units."""
    from fers_core import MaterialLibrary, list_sections, resolve_section
    from fers_core.sections.steel_sections_en import (
        matching_sections,
        section_catalogue,
        section_series,
    )

    searches = [t for t in (" ".join(args.text or []), args.contains) if t]
    if args.sections_command == "list" and not (args.series or searches or args.all):
        series = section_series()
        if args.json:
            print(json.dumps({"count": sum(series.values()), "series": series}, indent=2))
        else:
            print(f"{sum(series.values())} sections in {len(series)} series:")
            for name, count in series.items():
                print(f"  {name:<5} {count:>4}")
            print(
                "`sections list 40x40` searches, `--series NAME` lists one series, `--all` lists every name."
            )
        return EXIT_OK
    if args.sections_command == "list":
        try:
            names = list_sections(args.series)
        except (KeyError, ValueError) as exc:
            return _fail(EXIT_INPUT, str(exc), args.json)
        for text in searches:
            names = matching_sections(text, names)
        if args.json:
            print(json.dumps({"count": len(names), "sections": names}, indent=2))
        elif not names:
            print(
                "no section name contains that text; `fers sections list` names the series", file=sys.stderr
            )
        else:
            print("\n".join(names))
        return EXIT_OK
    try:
        material = MaterialLibrary.get(args.material)
        name = " ".join(args.name)
        section = resolve_section(name, material)
    except (KeyError, ValueError) as exc:
        return _fail(EXIT_INPUT, str(exc), args.json)
    properties = section.to_dict()
    for key in ("id", "material", "shape_path"):
        properties.pop(key, None)
    properties["catalogue"] = section_catalogue(name)
    properties["units"] = "m, m2, m4, m6"
    if args.json:
        print(json.dumps(properties, indent=2))
    else:
        for key, value in properties.items():
            print(f"{key:<13} {value}")
    return EXIT_OK


def cmd_materials(args: argparse.Namespace) -> int:
    """List the material presets, or print one in SI units."""
    from fers_core import MaterialLibrary

    if args.materials_command == "list":
        names = MaterialLibrary.list_available()
        if args.json:
            print(json.dumps({"count": len(names), "materials": names}, indent=2))
        else:
            print("\n".join(names))
        return EXIT_OK
    try:
        material = MaterialLibrary.get(args.name)
    except (KeyError, ValueError) as exc:
        return _fail(EXIT_INPUT, str(exc), args.json)
    properties = material.to_dict()
    properties.pop("id", None)
    properties["units"] = "Pa, kg/m3, per °C"
    if args.json:
        print(json.dumps(properties, indent=2))
    else:
        for key, value in properties.items():
            print(f"{key:<18} {value}")
    return EXIT_OK


def cmd_examples(args: argparse.Namespace) -> int:
    """List, print or run the numbered examples shipped with the package.

    Each example builds a model with the SDK, solves it and checks the result
    against a closed-form answer, which makes them the quickest reference for
    the object API. ``run`` executes one in a scratch directory (or ``--dir``)
    because the examples write their model JSON next to where they run.
    """
    if args.examples_command == "list":
        files = _list_examples()
        if args.json:
            listing = {"directory": str(_examples_dir()), "examples": [p.name for p in files]}
            print(json.dumps(listing, indent=2))
        else:
            print("\n".join(p.name for p in files))
        return EXIT_OK
    try:
        example = _find_example(args.example)
    except (FileNotFoundError, ValueError) as exc:
        return _fail(EXIT_INPUT, str(exc), args.json)
    if args.examples_command == "show":
        print(example.read_text(encoding="utf-8"))
        return EXIT_OK
    workdir = Path(args.dir) if args.dir else Path(tempfile.mkdtemp(prefix="fers-example-"))
    workdir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    completed = subprocess.run([sys.executable, str(example)], cwd=str(workdir), env=env)
    return EXIT_OK if completed.returncode == 0 else EXIT_ENGINE


_ENTITY_ID_KEYS = {
    "Member": "member_id",
    "MemberSet": "memberset_id",
    "PlateElement": "plate_element_id",
    "PlateSurface": "plate_surface_id",
    "SolidBody": "solid_body_id",
}


def _entity_label(model: Any, kind: Optional[str], entity_id: Any) -> Optional[str]:
    """How the model names a member, a member set or a solid body: "Column, HEA300"."""
    if model is None or entity_id is None:
        return None
    if kind == "Member":
        member = next((m for m in model.get_all_members() if m.id == entity_id), None)
        if member is None:
            return None
        member_set = next((s for s in model.member_sets if any(m.id == entity_id for m in s.members)), None)
        classification = member.classification or (member_set.classification if member_set else None)
        names = [classification, getattr(member.section, "name", None)]
        return ", ".join(n for n in names if n) or None
    if kind == "MemberSet":
        member_set = next((s for s in model.member_sets if s.id == entity_id), None)
        return (member_set.classification or None) if member_set else None
    if kind == "SolidBody":
        return next((body.name for body in model.solid_bodies if body.id == entity_id), None) or None
    return None


def _unity_row(result: Any, model: Any = None) -> dict[str, Any]:
    governing = _field(result, "governing") or {}
    entity = _field(governing, "entity")
    kind = _field(entity, "type")
    kind = str(getattr(kind, "value", kind)) if kind is not None else None
    entity_id = _field(entity, _ENTITY_ID_KEYS.get(kind, "id")) if entity is not None else None
    combination_id = _field(governing, "governing_combination_id")
    combination = None
    if model is not None and combination_id is not None:
        combination = model.get_load_combination_by_pk(combination_id)
    status = _field(result, "status")
    skipped = [
        e for e in (_field(result, "per_entity") or []) if _status_text(_field(e, "status")) == "NotChecked"
    ]
    return {
        "check": _field(result, "check_id") or _field(result, "name"),
        "name": _field(result, "name"),
        "status": _status_text(status),
        "utilization": _field(result, "max_utilization"),
        "governing_entity": entity_id,
        "governing_entity_type": kind,
        "governing_entity_label": _entity_label(model, kind, entity_id),
        "governing_combination": combination_id,
        "governing_combination_name": getattr(combination, "name", None),
        "unsolved_combinations": len(_field(result, "unsolved_combination_ids") or []),
        # A check that selected nothing has an empty trace: NotChecked with the engine's reason
        # in `message`, or Green at 0 from an engine before 0.2.144.
        "evaluated": any(
            isinstance(_field(step, "value"), (int, float)) and _field(step, "label") != "Governing"
            for step in _field(governing, "trace") or []
        ),
        "message": _field(result, "message"),
        "not_checked": len(skipped),
        "not_checked_reason": _field(skipped[0], "message") if skipped else None,
    }


def _status_text(status: Any) -> str:
    return str(_field(status, "value") or status or "")


def _governing_text(row: dict[str, Any]) -> str:
    """'member 4 (Column, HEA300) in "ULS 1.35G+1.5S" (combination 2)'."""
    kind = {
        "Member": "member ",
        "MemberSet": "member set ",
        "PlateElement": "plate element ",
        "PlateSurface": "plate surface ",
        "SolidBody": "solid body ",
    }
    text = f"{kind.get(row['governing_entity_type'], '')}{row['governing_entity']}"
    if row["governing_entity_label"]:
        text += f" ({row['governing_entity_label']})"
    combination = row["governing_combination"]
    name = row["governing_combination_name"]
    if name:
        return f'{text} in "{name}" (combination {combination})'
    return f"{text} in combination {combination}"


def cmd_check(args: argparse.Namespace) -> int:
    """Solve a model file and print its unity-check results and verdict.

    The model must carry unity-check definitions (``fers schema UnityCheckDefinition``
    or ``check_beam`` in the SDK). The solve runs in-process through the SDK, so
    this is for models whose results fit in memory; ``fers solve`` streams.
    Exit 0 means every check passes; 4, 6 and 5 say why not (module docstring).
    """
    from fers_core import FERS, SolveWarning

    path = Path(args.model)
    if not path.is_file():
        return _fail(EXIT_INPUT, f"no such file: {path}", args.json)
    ignored = _keys_the_engine_would_ignore(path)
    if ignored:
        shown = ", ".join(ignored[:10]) + (f" and {len(ignored) - 10} more" if len(ignored) > 10 else "")
        message = (
            f"{path} has {_count(len(ignored), 'key')} the engine does not know, so a misspelt "
            f"field would take its default and the check would judge another model: {shown}. "
            "Fix or remove them; `fers schema` gives the field names."
        )
        if args.json:
            payload = {"ok": False, "exit_code": EXIT_INPUT, "error": message, "ignored_keys": ignored}
            print(json.dumps(payload, indent=2))
        else:
            print(f"error: {message}", file=sys.stderr)
        return EXIT_INPUT
    try:
        with warnings.catch_warnings(record=True) as said:
            warnings.simplefilter("always", UserWarning)
            model = FERS.from_json(str(path))
    except Exception as exc:
        return _fail(EXIT_INPUT, f"could not read {path}: {exc}", args.json)
    notes = _say([str(warning.message) for warning in said])
    try:
        with warnings.catch_warnings():
            # The verdict below says it, in this command's own format.
            warnings.simplefilter("ignore", SolveWarning)
            model.run_analysis(**_engine_kwargs(args))
    except ValueError as exc:
        return _fail(EXIT_INPUT, str(exc), args.json)
    except Exception as exc:
        return _fail(_classify_engine_error(exc), str(exc), args.json)
    solve = _assess(model.resultsbundle)
    rows = [_unity_row(r, model) for r in model.unity_check_results()]
    if args.out:
        model.save_to_json(args.out)
    verdict, code, reasons = _check_verdict(solve, rows)
    if args.json:
        payload = {
            "ok": code == EXIT_OK,
            "exit_code": code,
            "verdict": verdict,
            "reasons": reasons,
            "checks": rows,
            "solve": solve,
            "output": args.out,
            "notes": notes,
        }
        print(json.dumps(payload, indent=2, default=str))
        return code
    if not rows:
        print("no unity checks in this model: nothing was checked")
    for row in rows:
        utilization = row["utilization"]
        value = f"{utilization:.3f}" if isinstance(utilization, (int, float)) else "-"
        line = f"{row['check']}: {row['status']}, utilization {value}"
        if row["governing_entity"] is not None:
            line += f", governing {_governing_text(row)}"
        if row["unsolved_combinations"]:
            line += f", {_count(row['unsolved_combinations'], 'combination')} unsolved"
        print(line)
    if args.out:
        print(f"-> {args.out}")
    if verdict == "untrustworthy":
        print(f"DO NOT USE {_not_to_use(solve)}{_do_not_use_detail(solve)}")
    elif verdict != "pass":
        print(f"{verdict}: {'; '.join(reasons)}")
    return code


def _check_verdict(solve: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[str, int, list[str]]:
    """pass, fail, undecided or untrustworthy, with its exit code and reasons."""
    untrustworthy = _untrustworthy(solve)
    if untrustworthy:
        return "untrustworthy", EXIT_UNTRUSTWORTHY, untrustworthy
    failing = []
    for r in rows:
        if isinstance(r["utilization"], (int, float)) and r["utilization"] > 1.0:
            failing.append(f"{r['check']} utilization {r['utilization']:.3f}")
        elif r["status"] == "Red":
            failing.append(f"{r['check']} is Red")
    if failing:
        return "fail", EXIT_FAILS, failing
    undecided = [f"{r['check']} is Indeterminate" for r in rows if r["status"] == "Indeterminate"]
    undecided += [
        f"{r['check']} left {_count(r['unsolved_combinations'], 'combination')} unsolved"
        for r in rows
        if r["unsolved_combinations"]
    ]
    undecided += [
        f"{r['check']} did not check {r['not_checked']} "
        f"{'entity' if r['not_checked'] == 1 else 'entities'}: {r['not_checked_reason']}"
        for r in rows
        if r["not_checked"]
    ]
    for r in rows:
        if r["status"] == "Indeterminate" or r["unsolved_combinations"] or r["not_checked"]:
            continue
        if not r["evaluated"]:
            reason = (r["message"] or "").removeprefix("Not checked: ").rstrip(".") or (
                "nothing it selects was loaded or solved, or no combination carries its limit_state"
            )
            undecided.append(f"{r['check']} evaluated no rule: {reason}")
        elif r["utilization"] == 0:
            undecided.append(
                f"{r['check']} reads zero everywhere: "
                "see that it reads the force component that carries the load"
            )
    if not rows:
        undecided.append("the model has no unity checks")
    if undecided:
        return "undecided", EXIT_UNDECIDED, undecided
    return "pass", EXIT_OK, []


def cmd_report(args: argparse.Namespace) -> int:
    """Render the unity-check HTML report of an already-solved document.

    No re-solve: the engine fills each check's report template from the results
    in the file and writes the consolidated ``report_html`` to ``--out``.
    """
    path = Path(args.solved)
    try:
        text, solved = _read_model(path)
    except (OSError, ValueError) as exc:
        return _fail(EXIT_INPUT, str(exc), args.json)
    notes = _notes(solved)
    del solved
    try:
        rendered = fers_calculations.render_reports_from_json(text)
    except Exception as exc:
        return _fail(_classify_engine_error(exc), str(exc), args.json)
    document = json.loads(rendered) if isinstance(rendered, str) else rendered
    html = (document.get("results") or {}).get("report_html") if isinstance(document, dict) else None
    if not html:
        return _fail(
            EXIT_INPUT,
            "the document has no report: it needs unity checks and solved results",
            args.json,
        )
    out = Path(args.out)
    out.write_text(html, encoding="utf-8")
    _emit(
        args.json,
        {"ok": True, "exit_code": EXIT_OK, "path": str(out), "bytes": out.stat().st_size, "notes": notes},
        f"wrote {out} ({_fmt_bytes(out.stat().st_size)})",
    )
    return EXIT_OK


def _licence_status(key: str, timeout: float) -> dict[str, Any]:
    import urllib.error
    import urllib.request

    base = os.environ.get("FERS_CLOUD_URL", "https://ferscloud.com").rstrip("/")
    request = urllib.request.Request(f"{base}/api/sdk/me", headers={"X-API-Key": key})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {"reachable": True, "accepted": False, "status": exc.code, "server": base}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"reachable": False, "accepted": False, "server": base, "error": str(exc)}
    premium = bool(body.get("is_premium"))
    return {
        "reachable": True,
        "accepted": True,
        "server": base,
        "premium": premium,
        # Servers from before Enterprise send no plan.
        "plan": body.get("plan") or ("premium" if premium else "free"),
    }


def _skill_path() -> Path:
    import fers_core

    return Path(fers_core.__file__).parent / "skills" / "fers" / "SKILL.md"


def _skill_files() -> list[tuple[Path, str]]:
    """Every file of the skill, with its path inside the skill folder."""
    folder = _skill_path().parent
    return [
        (path, path.relative_to(folder).as_posix())
        for path in sorted(folder.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    ]


def cmd_skill(args: argparse.Namespace) -> int:
    """Print the skill for coding and chat agents, install it, or zip it for upload.

    The skill is SKILL.md, the page agents read before a task (which route to
    take, the loop, the exit codes, the conventions that change answers), plus
    ``reference/`` read on demand. ``--install DIR`` copies the folder to
    ``DIR/.claude/skills/fers``, where Claude Code looks; ``--zip FILE`` writes it
    as the zip that Claude.ai accepts as an uploaded skill; ``--path`` names
    SKILL.md for any other agent.
    """
    import zipfile

    source = _skill_path()
    if args.path:
        print(source)
        return EXIT_OK
    if args.install:
        target = Path(args.install) / ".claude" / "skills" / "fers"
        for path, name in _skill_files():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            (target / name).write_bytes(path.read_bytes())
        _emit(args.json, {"ok": True, "exit_code": EXIT_OK, "path": str(target)}, f"wrote {target}")
        return EXIT_OK
    if args.zip:
        target = Path(args.zip)
        target.parent.mkdir(parents=True, exist_ok=True)
        # The archive holds the skill's folder, as an upload expects: fers/SKILL.md.
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for path, name in _skill_files():
                archive.write(path, f"fers/{name}")
        _emit(args.json, {"ok": True, "exit_code": EXIT_OK, "path": str(target)}, f"wrote {target}")
        return EXIT_OK
    print(source.read_text(encoding="utf-8"), end="")
    return EXIT_OK


def cmd_doctor(args: argparse.Namespace) -> int:
    """Report the installed versions and, with a key, whether the licence server accepts it."""
    report: dict[str, Any] = {
        "python": sys.version.split()[0],
        "sdk": _sdk_version(),
        "engine": fers_calculations.__version__,
        "examples": str(_examples_dir()),
    }
    key = _api_key(args)
    report["api_key"] = "set" if key else "not set (free tier: non-commercial use, no network call)"
    code = EXIT_OK
    if key and not args.offline:
        status = _licence_status(key, args.license_timeout or 10.0)
        report["licence"] = status
        if not status["accepted"]:
            code = EXIT_LICENCE
    if args.json:
        report["ok"] = code == EXIT_OK
        report["exit_code"] = code
        print(json.dumps(report, indent=2))
        return code
    for name, value in report.items():
        if name == "licence":
            if value["accepted"]:
                print(f"licence      accepted by {value['server']} ({value['plan']})")
            elif value["reachable"]:
                print(f"licence      rejected by {value['server']} (HTTP {value['status']})")
            else:
                print(f"licence      {value['server']} not reachable: {value['error']}")
        else:
            print(f"{name:<12} {value}")
    return code


def cmd_version(args: argparse.Namespace) -> int:
    """Print the SDK and engine versions."""
    payload = {"sdk": _sdk_version(), "engine": fers_calculations.__version__}
    _emit(args.json, payload, f"FERS {payload['sdk']} / fers_calculations {payload['engine']}")
    return EXIT_OK


# Parser


def _add_json(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="print a JSON object instead of a line")


def _add_licence(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--api-key",
        help="API key for Premium limits and commercial use; default $FERS_API_KEY; omit for the free tier",
    )
    parser.add_argument(
        "--license-timeout",
        type=float,
        metavar="SECONDS",
        help="bound on the licence handshake, not on the solve (engine default 30, or $FERS_LICENSE_TIMEOUT)",
    )
    parser.add_argument(
        "--solve-token",
        help="short-lived Premium token from FERS Cloud, checked offline with no network call; "
        "default $FERS_SOLVE_TOKEN; takes precedence over a key",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fers",
        description="FERS from the command line: solve, validate and inspect structural models.",
        epilog=(
            "Exit codes: 0 done (check: every check passes), 1 engine error, 2 bad input, 3 licence, "
            "4 solved but do not use the numbers (errors, not converged, recorded failures), "
            "5 check undecided, 6 check fails."
        ),
    )
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    commands.required = True

    solve = commands.add_parser("solve", help="solve a model file; results stream to a file")
    solve.add_argument("model", help="model JSON file")
    solve.add_argument("--out", help="results file (default: <model>_results.json beside the model)")
    _add_licence(solve)
    _add_json(solve)
    solve.set_defaults(func=cmd_solve)

    validate = commands.add_parser("validate", help="check a model file against the input schema")
    validate.add_argument("model", help="model JSON file")
    validate.add_argument(
        "--strict", action="store_true", help="refuse keys the schema does not know (the engine ignores them)"
    )
    _add_json(validate)
    validate.set_defaults(func=cmd_validate)

    schema = commands.add_parser("schema", help="print the input schema, one definition, or list them")
    schema.add_argument(
        "root", nargs="?", help="a definition name, e.g. Analysis or Member (default: list the definitions)"
    )
    schema.add_argument("--list", action="store_true", help="list the definitions with one line each")
    schema.add_argument("--all", action="store_true", help="print the whole schema (hundreds of kB)")
    schema.add_argument("--out", help="write the schema (the whole one without a name) to a file")
    _add_json(schema)
    schema.set_defaults(func=cmd_schema)

    sections = commands.add_parser("sections", help="section catalogues (EN, British Steel, AISC)")
    sections_commands = sections.add_subparsers(dest="sections_command", metavar="SUBCOMMAND")
    sections_list = sections_commands.add_parser(
        "list", help="the series and their sizes, or section names with a filter or --all"
    )
    sections_list.add_argument(
        "--series", help="IPE, HEA, HEB, HEM, UPE, CHS, RHS, SHS, L, UB, UC, PFC, W, HP, HSS, HSSR, PIPE"
    )
    # "*" would take nothing when an option comes first, and then refuse the text after it.
    sections_text = sections_list.add_argument(
        "text", nargs="+", help='optional: keep names containing this text, e.g. 40x40 or "SHS 40"'
    )
    sections_text.required = False
    sections_list.add_argument("--contains", help="the same filter as an option")
    sections_list.add_argument("--all", action="store_true", help="every section name")
    _add_json(sections_list)
    sections_get = sections_commands.add_parser(
        "get", aliases=["show"], help="one section's properties in SI units"
    )
    sections_get.add_argument(
        "name", nargs="+", help='designation, e.g. IPE200, "RHS 200x100x8", "UB 457x191x67", W10X22'
    )
    sections_get.add_argument(
        "--material", default="S235", help="material preset for the section (default S235)"
    )
    _add_json(sections_get)
    sections.set_defaults(
        func=cmd_sections,
        sections_command="list",
        text=None,
        series=None,
        contains=None,
        all=False,
        json=False,
    )

    materials = commands.add_parser("materials", help="material presets")
    materials_commands = materials.add_subparsers(dest="materials_command", metavar="SUBCOMMAND")
    materials_commands.required = True
    materials_list = materials_commands.add_parser("list", help="list preset names")
    _add_json(materials_list)
    materials_get = materials_commands.add_parser("get", help="one preset's properties in SI units")
    materials_get.add_argument("name", help="preset name, e.g. S235")
    _add_json(materials_get)
    materials.set_defaults(func=cmd_materials)

    examples = commands.add_parser("examples", help="the numbered examples shipped with the package")
    examples_commands = examples.add_subparsers(dest="examples_command", metavar="SUBCOMMAND")
    examples_commands.required = True
    examples_list = examples_commands.add_parser("list", help="list the examples")
    examples_list.add_argument(
        "--all", action="store_true", help="accepted for older scripts; every example is listed"
    )
    _add_json(examples_list)
    examples_show = examples_commands.add_parser("show", help="print an example's source")
    examples_show.add_argument("example", help="number or file name prefix, e.g. 001")
    examples_run = examples_commands.add_parser("run", help="run an example")
    examples_run.add_argument("example", help="number or file name prefix, e.g. 001")
    examples_run.add_argument(
        "--dir", help="working directory for the example's files (default: a scratch directory)"
    )
    examples.set_defaults(func=cmd_examples)

    check = commands.add_parser("check", help="solve a model file and print its unity-check results")
    check.add_argument("model", help="model JSON file carrying unity-check definitions")
    check.add_argument("--out", help="also write the solved document here")
    _add_licence(check)
    _add_json(check)
    check.set_defaults(func=cmd_check)

    report = commands.add_parser("report", help="render the unity-check HTML report of a solved document")
    report.add_argument("solved", help="solved model JSON file")
    report.add_argument("--out", required=True, help="HTML file to write")
    _add_json(report)
    report.set_defaults(func=cmd_report)

    skill = commands.add_parser(
        "skill", help="the skill for coding and chat agents: print, install or zip it"
    )
    skill.add_argument("--install", metavar="DIR", help="copy it to DIR/.claude/skills/fers")
    skill.add_argument("--zip", metavar="FILE", help="write it as a zip to upload, e.g. to Claude.ai")
    skill.add_argument("--path", action="store_true", help="print SKILL.md's path instead of its text")
    _add_json(skill)
    skill.set_defaults(func=cmd_skill)

    doctor = commands.add_parser(
        "doctor", help="versions, and whether a key is accepted by the licence server"
    )
    doctor.add_argument("--offline", action="store_true", help="do not contact the licence server")
    _add_licence(doctor)
    _add_json(doctor)
    doctor.set_defaults(func=cmd_doctor)

    version = commands.add_parser("version", help="print the SDK and engine versions")
    _add_json(version)
    version.set_defaults(func=cmd_version)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    # Captured output on Windows is cp1252, and engine messages carry Greek
    # letters (gamma_M1, chi_LT): escape what the stream cannot encode, never crash.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    args = build_parser().parse_args(argv)
    if not hasattr(args, "json"):
        args.json = False
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

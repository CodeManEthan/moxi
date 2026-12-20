"""The shown-time check: shipped code formats moments through the shared formatter.

The check reads every shipped Python and TypeScript source file.  A source line that
reads a local zone, formats a date or time, or puts a time-like value into text is a
hit.  The two formatter implementations are exempt.  A hit passes with an ``MX7``
mark that gives its reason, or while a package is being converted, with an identical
row in that package's ``times-pending.txt`` file.

Pending rows are a multiset of ``<path>: <source line>``.  The source text, rather
than its line number, lets an unrelated edit above the line leave the row valid while
still making an edit to the line settle it.  Once this check exists at the merge base,
a scoped check also refuses a pending list that grew.
"""

from __future__ import annotations

import ast
import collections
import re
import string
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

from .marks import marked_lines

CODE = "MX7"
FIX = ("call moxi.times.<form> (times.<form> on a page), or mark the line "
       "`# noqa: MX7 -- <why>`")
EXEMPT = {
    "packages/moxi/src/moxi/times.py",
    "packages/ui/web/src/times.ts",
}

_TIME_NAMES = {
    "at", "since", "created", "started", "opened", "updated", "modified",
    "timestamp", "stamp", "when", "until", "expires", "made",
}
_DIRECTIVE = re.compile(
    r"%(?:[-_0^#]*\d*(?:\.\d+)?[EO]?[aAbBcdDeFHIjklmMprRSTUwWxXyYZfz])")
_NUMERIC_DIRECTIVE = re.compile(r"%(?:[-_0^#]*\d*(?:\.\d+)?[EO]?[YymdHMSfj])")
# A compact run of numeric date or time directives with no separator, or an ISO 8601
# date and time.
_MACHINE_RUN = re.compile(
    rf"(?:{_NUMERIC_DIRECTIVE.pattern}){{2,}}|"
    r"%Y-?%m-?%dT%H(?::?%M(?::?%S(?:\.%f)?)?)?(?:%z)?")
_T1 = re.compile(r"\.get(?:UTC)?(?:FullYear|Month|Date|Day|Hours|Minutes|Seconds)\s*\(")
_T2 = re.compile(
    r"\.(?:toLocaleTimeString|toLocaleDateString|toTimeString|toDateString|"
    r"toUTCString|toISOString)\s*\(|\bIntl\.(?:DateTimeFormat|RelativeTimeFormat)\b|"
    r"\b(?:dateStyle|timeStyle|hourCycle|hour12)\b")
_TO_LOCALE = re.compile(r"\.toLocaleString\s*\((?P<args>[^)]*)\)")
_ONLY_LOCALE = re.compile(r"\s*(['\"])[A-Za-z0-9-]+\1\s*,?\s*")
_T3 = re.compile(
    r"\.(?:slice|substring|substr)\s*\(\s*(?:0\s*,\s*(?:10|16|19)\s*|11\b)|"
    r"\.replace\s*\(\s*(['\"])T\1\s*,")
_T5 = re.compile(
    r"(['\"])(?:Jan(?:uary)?|Sun(?:day)?|Mon(?:day)?)\1\s*,\s*"
    r"(['\"])(?:Feb(?:ruary)?|Mon(?:day)?|Tue(?:sday)?)\2")
_TEMPLATE = re.compile(r"\$\{(?P<value>[^{}]+)\}")
_TS_TIME_NAME = (
    r"at|since|created|started|opened|updated|modified|timestamp|stamp|when|until|"
    r"expires|made|[A-Za-z_$][\w$]*(?:At|Since)")
_TS_FIELD = re.compile(
    rf"\b[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*\.(?P<name>{_TS_TIME_NAME})\b")
_TS_CALL = re.compile(
    rf"\b(?:[A-Za-z_$][\w$]*\.)*(?P<name>{_TS_TIME_NAME})\s*\(")


@dataclass(frozen=True, order=True)
class Hit:
    """One source line the check found."""

    path: str
    line: int
    shape: str
    text: str

    @property
    def pending_row(self) -> str:
        return f"{self.path}: {self.text}"


@dataclass(frozen=True, order=True)
class Finding:
    """One problem printed by ``moxi-dev check``."""

    path: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: time: {self.message}"


def _parts(node: ast.AST) -> tuple[str, ...]:
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        return (*_parts(node.value), node.attr)
    return ()


def _last_name(node: ast.AST) -> str | None:
    """The name at the end of an expression, after harmless display operations."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
            return node.slice.value
        return _last_name(node.value)
    if isinstance(node, ast.Call):
        parts = _parts(node.func)
        if parts and parts[-1] == "get" and node.args:
            key = node.args[0]
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                return key.value
        return parts[-1] if parts else None
    if isinstance(node, ast.IfExp):
        left, right = _last_name(node.body), _last_name(node.orelse)
        return left if left == right else left or right
    if isinstance(node, ast.BoolOp):
        names = [name for name in map(_last_name, node.values) if name]
        return next((name for name in names if _time_name(name)), names[0] if names else None)
    return None


def _time_name(name: str | None) -> bool:
    return bool(name and (name in _TIME_NAMES or name.endswith("_at")
                          or name.endswith("_since")))


def _safe_value(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return True
    if isinstance(node, ast.IfExp):
        return _safe_value(node.body) and _safe_value(node.orelse)
    if isinstance(node, ast.Call):
        parts = _parts(node.func)
        return len(parts) >= 2 and parts[-2] == "times"
    return False


def _assigned_names(target: ast.AST) -> Iterable[str]:
    if isinstance(target, ast.Name):
        yield target.id
    elif isinstance(target, (ast.Tuple, ast.List)):
        for item in target.elts:
            yield from _assigned_names(item)


def _time_expr(node: ast.AST, safe: set[str]) -> bool:
    if isinstance(node, ast.Name) and node.id in safe:
        return False
    if _time_name(_last_name(node)):
        return True
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return any(_time_expr(item, safe) for item in node.elts)
    if isinstance(node, ast.Dict):
        return any(_time_expr(item, safe) for item in node.values)
    if isinstance(node, ast.IfExp):
        return _time_expr(node.body, safe) or _time_expr(node.orelse, safe)
    return False


def _constant_text(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _machine_format(text: str) -> bool:
    """Whether every directive of a format is in a compact numeric run or an ISO date and time."""
    return not _DIRECTIVE.search(_MACHINE_RUN.sub("", text))


def _template_specs(template: str) -> list[str]:
    """The format specs of a ``str.format`` template's fields."""
    try:
        return [spec for _, field, spec, _ in string.Formatter().parse(template)
                if field is not None and spec]
    except ValueError:
        return []


_LOCAL_CALLS = {("time", "localtime"), ("time", "ctime"), ("time", "asctime"),
                ("time", "strftime")}
_CLOCK_OWNERS = {("datetime",), ("date",), ("datetime", "datetime"), ("datetime", "date")}


def _imported_names(tree: ast.AST) -> dict[str, tuple[str, ...]]:
    """What each name bound by an import of ``time`` or ``datetime`` stands for."""
    names: dict[str, tuple[str, ...]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {"time", "datetime"} and alias.asname:
                    names[alias.asname] = (alias.name,)
        elif isinstance(node, ast.ImportFrom) and not node.level \
                and node.module in {"time", "datetime"}:
            for alias in node.names:
                names[alias.asname or alias.name] = (node.module, alias.name)
    return names


def _numeric_spec(node: ast.FormattedValue) -> bool:
    if node.conversion == ord("r"):
        return True
    spec = "".join(part.value for part in getattr(node.format_spec, "values", ())
                   if isinstance(part, ast.Constant) and isinstance(part.value, str))
    return bool(re.fullmatch(r"[<>^]?\d*(?:\.\d+)?[gfde%]", spec))


def _python_shapes(tree: ast.AST, lines: list[str]) -> dict[int, str]:
    shapes: dict[int, tuple[int, str]] = {}
    assigned: dict[int, dict[str, list[ast.AST]]] = collections.defaultdict(
        lambda: collections.defaultdict(list))
    candidates: list[tuple[ast.AST, tuple[ast.AST, ...], int]] = []
    imported = _imported_names(tree)

    def add(node: ast.AST, priority: int, shape: str) -> None:
        line = getattr(node, "lineno", 0)
        if line and (line not in shapes or priority < shapes[line][0]):
            shapes[line] = (priority, shape)

    class Visitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self.scopes = [0]

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802 -- ast API
            self.scopes.append(id(node))
            self.generic_visit(node)
            self.scopes.pop()

        def visit_AsyncFunctionDef(  # noqa: N802 -- ast API
                self, node: ast.AsyncFunctionDef) -> None:
            self.visit_FunctionDef(node)

        def visit_Lambda(self, node: ast.Lambda) -> None:  # noqa: N802 -- ast API
            self.scopes.append(id(node))
            self.generic_visit(node)
            self.scopes.pop()

        def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802 -- ast API
            self.scopes.append(-id(node))
            self.generic_visit(node)
            self.scopes.pop()

        def visit_Assign(self, node: ast.Assign) -> None:  # noqa: N802 -- ast API
            self._record(node.targets, node.value)
            self.generic_visit(node)

        def visit_AnnAssign(self, node: ast.AnnAssign) -> None:  # noqa: N802 -- ast API
            if node.value is not None:
                self._record([node.target], node.value)
            self.generic_visit(node)

        def visit_NamedExpr(self, node: ast.NamedExpr) -> None:  # noqa: N802 -- ast API
            self._record([node.target], node.value)
            self.generic_visit(node)

        def _record(self, targets: Iterable[ast.AST], value: ast.AST) -> None:
            for target in targets:
                for name in _assigned_names(target):
                    assigned[self.scopes[-1]][name].append(value)

        def visit_Call(self, node: ast.Call) -> None:  # noqa: N802 -- ast API
            parts = _parts(node.func)
            last = parts[-1] if parts else ""
            full = (*imported[parts[0]], *parts[1:]) if parts and parts[0] in imported \
                else parts
            if parts in _LOCAL_CALLS or full in _LOCAL_CALLS:
                add(node, 1, "local zone")
            elif last == "astimezone" and not node.args and not node.keywords:
                add(node, 1, "local zone")
            elif last == "fromtimestamp" and len(node.args) < 2 and not any(
                    key.arg in {"tz", "tzinfo"} for key in node.keywords):
                add(node, 1, "local zone")
            elif last in {"now", "today"} and (
                    parts[:-1] in _CLOCK_OWNERS or full[:-1] in _CLOCK_OWNERS) \
                    and not node.args and not node.keywords:
                add(node, 1, "local zone")

            format_texts: list[str] = []
            if last == "strftime" and node.args:
                format_texts.append(_constant_text(node.args[0]) or "")
            elif isinstance(node.func, ast.Name) and node.func.id == "format" and len(node.args) > 1:
                format_texts.append(_constant_text(node.args[1]) or "")
            for text in format_texts:
                if _DIRECTIVE.search(text) and not _machine_format(text):
                    add(node, 2, "format directive")

            if last == "format" and isinstance(node.func, ast.Attribute):
                template = _constant_text(node.func.value)
                if template is not None:
                    if any(_DIRECTIVE.search(spec) and not _machine_format(spec)
                           for spec in _template_specs(template)):
                        add(node, 2, "format directive")
                    candidates.append((node, (*node.args,
                                              *(key.value for key in node.keywords)),
                                       self.scopes[-1]))
            self.generic_visit(node)

        def visit_FormattedValue(self, node: ast.FormattedValue) -> None:  # noqa: N802 -- ast API
            spec = "".join(part.value for part in getattr(node.format_spec, "values", ())
                           if isinstance(part, ast.Constant) and isinstance(part.value, str))
            if _DIRECTIVE.search(spec) and not _machine_format(spec):
                add(node, 2, "format directive")
            if not _numeric_spec(node):
                candidates.append((node, (node.value,), self.scopes[-1]))
            self.generic_visit(node)

        def visit_BinOp(self, node: ast.BinOp) -> None:  # noqa: N802 -- ast API
            if isinstance(node.op, ast.Mod):
                candidates.append((node, (node.right,), self.scopes[-1]))
            self.generic_visit(node)

        def visit_Tuple(self, node: ast.Tuple) -> None:  # noqa: N802 -- ast API
            if len(node.elts) == 2 and _constant_text(node.elts[0]) is not None:
                candidates.append((node, (node.elts[1],), self.scopes[-1]))
            self.generic_visit(node)

    Visitor().visit(tree)
    safe_for = {
        scope: {name for name, values in names.items()
                if values and all(map(_safe_value, values))}
        for scope, names in assigned.items()
    }
    for node, values, scope in candidates:
        safe = safe_for.get(scope, set()) if scope > 0 else set()
        if any(_time_expr(value, safe) for value in values):
            add(node, 3, "stamp in text")

    # These two chained forms are clearer and less error-prone at the source-line level.
    cut = re.compile(
        r"(?:\b(?:at|since|created|started|opened|updated|modified|timestamp|stamp|when|"
        r"until|expires|made|\w+_(?:at|since))\b[^\n]*\[:(?:10|16|19)\][^\n]*"
        r"\.replace\s*\(|\.isoformat\s*\([^)]*\)\s*\[:(?:10|16|19)\])")
    for number, line in enumerate(lines, 1):
        if cut.search(line) and number not in shapes:
            shapes[number] = (3, "stamp cut")
    return {line: shape for line, (_, shape) in shapes.items()}


def _without_ts_comments(text: str) -> list[str]:
    """Return TypeScript lines with comments blanked and strings left intact."""
    out = [[]]
    quote: str | None = None
    block = False
    escaped = False
    index = 0
    while index < len(text):
        char = text[index]
        nxt = text[index + 1] if index + 1 < len(text) else ""
        if char == "\n":
            out.append([])
            escaped = False
            index += 1
            continue
        if block:
            if char == "*" and nxt == "/":
                block = False
                index += 2
            else:
                out[-1].append(" ")
                index += 1
            continue
        if quote:
            out[-1].append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            index += 1
            continue
        if char in "'\"`":
            quote = char
            out[-1].append(char)
            index += 1
        elif char == "/" and nxt == "*":
            block = True
            index += 2
        elif char == "/" and nxt == "/":
            while index < len(text) and text[index] != "\n":
                index += 1
        else:
            out[-1].append(char)
            index += 1
    return ["".join(line) for line in out]


def _template_time(value: str) -> bool:
    matches = sorted([*_TS_FIELD.finditer(value), *_TS_CALL.finditer(value)],
                     key=lambda found: found.start())
    if not matches:
        return False
    match = matches[0]
    before = value[:match.start("name")]
    # A time handed to another call is not itself put into the template.
    return before.rfind("(") <= before.rfind(")")


def _typescript_shapes(text: str) -> dict[int, str]:
    shapes: dict[int, str] = {}
    lines = _without_ts_comments(text)
    joined = "\n".join(lines)
    # A call's arguments may run over several lines; the hit is the line it opens on.
    localized = {joined.count("\n", 0, match.start()) + 1
                 for match in _TO_LOCALE.finditer(joined)
                 if not _ONLY_LOCALE.fullmatch(match.group("args"))}
    for number, line in enumerate(lines, 1):
        if _T1.search(line):
            shapes[number] = "Date parts"
        elif _T2.search(line) or number in localized:
            shapes[number] = "platform time format"
        elif _T3.search(line):
            shapes[number] = "stamp cut"
        elif any(_template_time(match.group("value")) for match in _TEMPLATE.finditer(line)):
            shapes[number] = "stamp in text"
        elif _T5.search(line):
            shapes[number] = "month or weekday table"
    return shapes


def source_hits(path: str, text: str) -> tuple[list[Hit], set[int]]:
    """The hits and bare MX7 marks in one shipped source file."""
    marked, bare = marked_lines(text, CODE) if CODE in text else (set(), set())
    lines = text.splitlines()
    try:
        if path.endswith(".py"):
            shapes = _python_shapes(ast.parse(text, filename=path), lines)
        else:
            shapes = _typescript_shapes(text)
    except (SyntaxError, ValueError):
        # Ruff or the TypeScript build reports malformed source; this step stays a
        # detector of time shapes rather than becoming a second parser diagnostic.
        shapes = {}
    hits = [Hit(path, line, shape, lines[line - 1].strip())
            for line, shape in sorted(shapes.items()) if line not in marked]
    return hits, bare


def _source_paths(root: Path) -> list[Path]:
    paths: set[Path] = set()
    for package in (root / "packages").glob("*"):
        paths.update((package / "src").glob("**/*.py"))
        paths.update((package / "src").glob("**/*.ts"))
        paths.update((package / "web" / "src").glob("**/*.ts"))
    return sorted(path for path in paths
                  if path.is_file() and not path.name.endswith(".d.ts")
                  and not {"_vendor", "tests", "testing"}.intersection(
                      path.relative_to(root).parts))


def hits(root: Path) -> tuple[list[Hit], list[Finding]]:
    """All unmarked source hits and malformed marks in the tree."""
    found: list[Hit] = []
    findings: list[Finding] = []
    for path in _source_paths(root):
        rel = path.relative_to(root).as_posix()
        if rel in EXEMPT:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        source, bare = source_hits(rel, text)
        found.extend(source)
        for line in sorted(bare):
            findings.append(Finding(rel, line,
                                    f"the {CODE} mark gives no reason; add -- <why> after {CODE}"))
    return found, findings


def _pending(root: Path) -> dict[str, tuple[Path, list[str]]]:
    pending = {}
    for path in sorted((root / "packages").glob("*/times-pending.txt")):
        pending[path.parent.name] = (path, path.read_text(encoding="utf-8").splitlines())
    return pending


def _base_rows(root: Path, base: str) -> Mapping[str, int] | None:
    """Pending row counts at the fork, or None before this check first landed."""
    fork = subprocess.run(["git", "merge-base", base, "HEAD"], cwd=root,
                          capture_output=True, text=True, encoding="utf-8")
    if fork.returncode:
        raise OSError(f"git merge-base {base} HEAD: {fork.stderr.strip()}")
    commit = fork.stdout.strip()
    owner = "packages/moxi-dev/src/moxi_dev/times.py"
    exists = subprocess.run(["git", "cat-file", "-e", f"{commit}:{owner}"], cwd=root,
                            capture_output=True, text=True, encoding="utf-8")
    if exists.returncode:
        return None
    counts = {}
    listed = subprocess.run(["git", "ls-tree", "-r", "--name-only", commit, "packages"],
                            cwd=root, capture_output=True, text=True, encoding="utf-8")
    if listed.returncode:
        raise OSError(f"git ls-tree {commit}: {listed.stderr.strip()}")
    for rel in listed.stdout.splitlines():
        if not rel.endswith("/times-pending.txt"):
            continue
        shown = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8")
        if shown.returncode:
            raise OSError(f"git show {commit}:{rel}: {shown.stderr.strip()}")
        counts[rel] = len(shown.stdout.splitlines())
    return counts


def scan(root: Path, base: str | None = None) -> list[Finding]:
    """Check the tree; with ``base``, also refuse pending lists that grew."""
    source, findings = hits(root)
    pending = _pending(root)
    rows = {package: collections.Counter(lines) for package, (_, lines) in pending.items()}

    for hit in source:
        parts = Path(hit.path).parts
        package = parts[1] if len(parts) > 2 and parts[0] == "packages" else ""
        available = rows.get(package)
        if available and available[hit.pending_row]:
            available[hit.pending_row] -= 1
        else:
            findings.append(Finding(hit.path, hit.line,
                                    f"{hit.shape} — fix: {FIX}"))

    for package, counter in rows.items():
        path, lines = pending[package]
        rel = path.relative_to(root).as_posix()
        remaining = counter.copy()
        for number, row in enumerate(lines, 1):
            if remaining[row]:
                findings.append(Finding(rel, number,
                                        "stale pending row — fix: remove the row"))
                remaining[row] -= 1

    if base is not None:
        before = _base_rows(root, base)
        if before is not None:
            for _, (path, lines) in pending.items():
                rel = path.relative_to(root).as_posix()
                old = before.get(rel, 0)
                if len(lines) > old:
                    findings.append(Finding(
                        rel, 1, f"pending list grew from {old} to {len(lines)} rows — fix: "
                        "switch the added line through the shared formatter"))

    return sorted(findings)


__all__ = ["CODE", "EXEMPT", "FIX", "Finding", "Hit", "hits", "scan", "source_hits"]

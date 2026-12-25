"""The starts step: a helper Python that shipped code starts runs the same from every folder.

The step reads every `.py` file under a package's `src/`, vendored code left out, as a
syntax tree. It refuses:

1. a list, a tuple or a call's arguments where `-m` or `-c` follows a Python with neither
   `-P` nor `-I` between them. Lists and tuples added in one expression count as one. A
   Python is `sys.executable`, or a name, a call or a text that reads as an interpreter
   (`python`, `venv_python()`, `pythonw`, `py`);
2. the same three where `-m` is followed by a module of Moxi's own (`moxi`, `moxi.x`,
   `moxi_x`) or by `__name__`, with neither option before it, whatever comes first;
3. an import of `multiprocessing`, and `ProcessPoolExecutor` imported or used as an
   attribute (`concurrent.futures.ProcessPoolExecutor`).

`-m pytest` passes: the project's own tests import the project's code from its folder.
Short options written together count as their letters (`-Pm` is `-P` then `-m`). A
rightful exception carries `# noqa: MX8 -- <why>` on the line the hit names: the line of
the `-m` or `-c`, or of the import or the attribute.

The step can't see a command line built out of pieces in several statements, or one
inside a string.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Sequence

from .marks import marked_lines

CODE = "MX8"
MESSAGE = "a helper Python starts with -P or -I, so it runs the same from every folder"
FIX = 'put "-P" before "-m" or "-c", or mark the line'

#: The options a helper Python starts with, one of them at least.
_SAFE = frozenset("PI")
#: A run of short options written together, such as `-m`, `-u` or `-Pm`.
_SHORT = re.compile(r"-[A-Za-z]+")
#: A text that names an interpreter, with a folder, a version or `.exe`.
_INTERPRETER_TEXT = re.compile(r"(?:.*[/\\])?(?:python|pythonw|py)(?:\d+(?:\.\d+)*)?(?:\.exe)?",
                               re.IGNORECASE)
_INTERPRETER_WORDS = frozenset({"py", "python", "python3", "pythonw"})
_OWN_MODULE = re.compile(r"moxi(?:[._][A-Za-z0-9_.]*)?")
_WRAPPERS = frozenset({"fspath", "str"})
#: What a file must hold for any hit or mark: the step parses only such files.
_LOOK = re.compile(r"""['"]-[A-Za-z]*[mc]['"]|multiprocessing|ProcessPoolExecutor|""" + CODE)


@dataclass(frozen=True, order=True)
class Finding:
    """One problem printed by ``moxi-dev check``."""

    path: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: starts: {self.message}"


def _parts(node: ast.AST) -> tuple[str, ...]:
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        return (*_parts(node.value), node.attr)
    return ()


def _unwrapped(node: ast.AST) -> ast.AST:
    """`node` without the `str(...)` or `os.fspath(...)` around it."""
    while (isinstance(node, ast.Call) and len(node.args) == 1 and not node.keywords
           and _parts(node.func)[-1:] and _parts(node.func)[-1] in _WRAPPERS):
        node = node.args[0]
    return node


def _text(node: ast.AST) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _is_python(node: ast.AST) -> bool:
    node = _unwrapped(node)
    text = _text(node)
    if text is not None:
        return bool(_INTERPRETER_TEXT.fullmatch(text))
    if isinstance(node, ast.Call):
        node = node.func
    parts = _parts(node)
    if not parts:
        return False
    if parts[-1] == "executable" and parts[0] == "sys":
        return True
    return any(word in _INTERPRETER_WORDS for word in parts[-1].lower().split("_"))


def _options(node: ast.AST) -> str:
    """The letters of a run of short options, or '' for anything else."""
    text = _text(node)
    return text[1:] if text is not None and _SHORT.fullmatch(text) else ""


def _run_letter(letters: str) -> tuple[str, bool]:
    """The `m` or `c` a run of options ends its options with, and whether `-P` or `-I`
    stands before it in the same run."""
    for index, letter in enumerate(letters):
        if letter in "mc":
            return letter, bool(_SAFE.intersection(letters[:index]))
    return "", bool(_SAFE.intersection(letters))


def _own_module(node: ast.AST | None) -> bool:
    if node is None:
        return False
    if isinstance(node, ast.Name) and node.id == "__name__":
        return True
    text = _text(node)
    return text is not None and bool(_OWN_MODULE.fullmatch(text))


def _shape(items: Sequence[ast.AST]) -> Iterator[tuple[ast.AST, str]]:
    """Each `-m` or `-c` in a sequence of arguments that starts a Python without the
    option, with the hit's shape."""
    python_at: int | None = None
    safe_since_python = False
    safe_before = False
    for index, item in enumerate(items):
        if isinstance(item, ast.Starred):
            continue
        if _is_python(item):
            python_at, safe_since_python = index, False
            continue
        letter, safe = _run_letter(_options(item))
        if not letter:
            safe_since_python = safe_since_python or safe
            safe_before = safe_before or safe
            continue
        if safe:
            safe_since_python = safe_before = True
            continue
        after = items[index + 1] if index + 1 < len(items) else None
        if letter == "m" and after is not None and _text(after) == "pytest":
            continue
        if python_at is not None and not safe_since_python:
            yield item, f"-{letter} after a Python"
        elif letter == "m" and not safe_before and _own_module(after):
            yield item, "-m before a module of Moxi's own"


def _added(node: ast.AST, seen: set[ast.AST]) -> list[ast.AST]:
    """The items of lists and tuples added in one expression, in order, with anything else
    added there as itself. Each part read is put in `seen`."""
    seen.add(node)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [*_added(node.left, seen), *_added(node.right, seen)]
    if isinstance(node, (ast.List, ast.Tuple)):
        return node.elts
    return [ast.Starred(node)]


def _shapes(tree: ast.AST) -> dict[int, str]:
    shapes: dict[int, str] = {}
    seen: set[ast.AST] = set()

    def add(node: ast.AST, shape: str) -> None:
        shapes.setdefault(getattr(node, "lineno", 0), shape)

    for node in ast.walk(tree):
        if node not in seen and (isinstance(node, (ast.List, ast.Tuple)) or (
                isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add))):
            for hit, shape in _shape(_added(node, seen)):
                add(hit, shape)
        elif isinstance(node, ast.Call):
            for hit, shape in _shape(node.args):
                add(hit, shape)
        elif isinstance(node, ast.Import):
            if any(alias.name.split(".")[0] == "multiprocessing" for alias in node.names):
                add(node, "process pool")
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            if node.module.split(".")[0] == "multiprocessing":
                add(node, "process pool")
            elif any(alias.name == "ProcessPoolExecutor" for alias in node.names):
                add(node, "process pool")
        elif isinstance(node, ast.Attribute) and node.attr == "ProcessPoolExecutor":
            add(node, "process pool")
    shapes.pop(0, None)
    return shapes


def source_findings(path: str, text: str) -> list[Finding]:
    """The unmarked hits and the bare MX8 marks in one shipped source file."""
    if not _LOOK.search(text):
        return []
    marked, bare = marked_lines(text, CODE) if CODE in text else (set(), set())
    try:
        shapes = _shapes(ast.parse(text, filename=path))
    except (SyntaxError, ValueError):
        # Ruff reports malformed source; this step reads only what parses.
        shapes = {}
    found = [Finding(path, line, f"{shape}: {MESSAGE} — fix: {FIX}")
             for line, shape in sorted(shapes.items()) if line not in marked]
    found.extend(Finding(path, line, f"the {CODE} mark gives no reason; add -- <why> after {CODE}")
                 for line in sorted(bare))
    return found


def _source_paths(root: Path) -> list[Path]:
    return sorted(path for path in (root / "packages").glob("*/src/**/*.py")
                  if path.is_file() and "_vendor" not in path.relative_to(root).parts)


def scan(root: Path) -> list[Finding]:
    """Every unmarked hit and bare mark in the tree's shipped Python."""
    findings: list[Finding] = []
    for path in _source_paths(root):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        findings.extend(source_findings(path.relative_to(root).as_posix(), text))
    return sorted(findings)


__all__ = ["CODE", "FIX", "MESSAGE", "Finding", "scan", "source_findings"]

"""Find the calls that list the installed modules in a package's code and tests.

A call lists when it walks the installed distributions or their entry points instead of
naming one module: `moxi.modules.scan()` and `moxi.modules.installed()`, and
`importlib.metadata.entry_points()` and `distributions()`, under any name the file binds
the module or the function to. `moxi.modules.extensions(group)` reads one plugin group
and is not listing; nor is a call of the same name on anything else.

A package lists in src when a file under its `src` makes such a call. A test file lists
when it makes one, when a `conftest.py` in its folder or a folder above it within the
package does, or when a module of the package's own tests that it (or such a conftest)
imports or names in `pytest_plugins` does, directly or through another. The files are
read with `ast`; nothing is imported and nothing runs.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

#: The calls that list, each by the dotted name of the function it calls.
LISTING_CALLS = frozenset({
    "importlib.metadata.distributions",
    "importlib.metadata.entry_points",
    "importlib_metadata.distributions",
    "importlib_metadata.entry_points",
    "moxi.modules.installed",
    "moxi.modules.scan",
})

_LISTING_MODULES = frozenset(name.rpartition(".")[0] for name in LISTING_CALLS)
#: The listing functions' own names, as a file's text holds them.
_NAMES = tuple(sorted({name.rpartition(".")[2].encode() for name in LISTING_CALLS}))

SRC_DIR = "src"


@dataclass(frozen=True)
class Listing:
    """What a package's files list: whether its src does, and which test files do, as
    paths relative to the package's folder with `/` between parts."""

    src: bool
    files: tuple[str, ...]


@dataclass(frozen=True)
class _Read:
    lists: bool
    #: (level, dotted module, names imported from it) for each import and each
    #: `pytest_plugins` name; names is empty for a plain `import`.
    imports: tuple[tuple[int, str, tuple[str, ...]], ...]


def read(package: Path) -> Listing:
    """What `package`'s files list (see the module's docstring). A file that can't be
    read or parsed lists nothing."""
    src = package / SRC_DIR
    src_lists = any(_read(path, _module_parts(path, src), imports=False).lists
                    for path in _python_files(src))
    others = [path for path in _python_files(package) if not _under(path, src)]
    lists = _closure(package, others)
    found = [path.relative_to(package).as_posix() for path in others
             if _is_test_file(path) and (path in lists or any(
                 conftest in lists for conftest in _conftests(package, path)))]
    return Listing(src=src_lists, files=tuple(sorted(found)))


def lists_in(source: str, module: Iterable[str] | None = None) -> bool:
    """Whether Python `source` makes a listing call; `module` is the dotted package the
    file is in, as parts, for its relative imports (None reads them as no binding)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return False
    return _lists(_Nodes.of(tree), None if module is None else tuple(module))


def _python_files(top: Path) -> list[Path]:
    if not top.is_dir():
        return []
    return sorted(path for path in top.rglob("*.py")
                  if not any(part.startswith(".") or part == "__pycache__"
                             for part in path.relative_to(top).parts[:-1]))


def _under(path: Path, parent_dir: Path) -> bool:
    try:
        path.relative_to(parent_dir)
    except ValueError:
        return False
    return True


def _is_test_file(path: Path) -> bool:
    return path.name.startswith("test_") or path.name.endswith("_test.py")


def _module_parts(path: Path, src: Path) -> tuple[str, ...]:
    """The dotted package `path` is in, as parts: its folders under `src`."""
    return path.relative_to(src).parent.parts


@dataclass(frozen=True)
class _Nodes:
    """The nodes of one file the finder reads, gathered in one walk."""

    imports: tuple[ast.Import | ast.ImportFrom, ...]
    assigns: tuple[ast.Assign, ...]
    calls: tuple[ast.Call, ...]

    @classmethod
    def of(cls, tree: ast.AST) -> _Nodes:
        imports, assigns, calls = [], [], []
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                imports.append(node)
            elif isinstance(node, ast.Assign):
                assigns.append(node)
            elif isinstance(node, ast.Call):
                calls.append(node)
        return cls(tuple(imports), tuple(assigns), tuple(calls))


def _read(path: Path, module: tuple[str, ...] | None, *, imports: bool) -> _Read:
    """What one file lists, and with `imports` what it imports. A file whose text names
    no listing function can't call one (a binding names what it binds), so it is only
    parsed for its imports."""
    try:
        data = path.read_bytes()
    except OSError:
        return _Read(lists=False, imports=())
    named = any(name in data for name in _NAMES)
    if not named and not imports:
        return _Read(lists=False, imports=())
    try:
        tree = ast.parse(data, filename=str(path))
    except (SyntaxError, ValueError):
        return _Read(lists=False, imports=())
    nodes = _Nodes.of(tree)
    return _Read(lists=named and _lists(nodes, module),
                 imports=tuple(_imports(tree, nodes)) if imports else ())


def _lists(nodes: _Nodes, module: tuple[str, ...] | None) -> bool:
    bound = _bindings(nodes, module)
    if not bound:
        return False
    for node in nodes.calls:
        name = _dotted(node.func)
        if name is None:
            continue
        head, _, rest = name.partition(".")
        if head in bound and bound[head] + ("." + rest if rest else "") in LISTING_CALLS:
            return True
    return False


def _bindings(nodes: _Nodes, module: tuple[str, ...] | None) -> dict[str, str]:
    """Each name the file binds by an import, with the dotted name it stands for."""
    bound: dict[str, str] = {}
    for node in nodes.imports:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bound[alias.asname] = alias.name
                else:
                    head = alias.name.split(".", 1)[0]
                    bound[head] = head
        elif isinstance(node, ast.ImportFrom):
            source = _absolute(node.level, node.module, module)
            if source is None:
                continue
            for alias in node.names:
                if alias.name != "*":
                    bound[alias.asname or alias.name] = f"{source}.{alias.name}"
    # A plain assignment of a listing module or function binds it too
    # (`scan = moxi.modules.scan`), through any chain of such assignments.
    assigned = [(node.targets[0].id, node.value) for node in nodes.assigns
                if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)]
    grew = True
    while grew:
        grew = False
        for target, value in assigned:
            name = _dotted(value)
            if name is None or target in bound:
                continue
            head, _, rest = name.partition(".")
            if head not in bound:
                continue
            full = bound[head] + ("." + rest if rest else "")
            if full in LISTING_CALLS or full in _LISTING_MODULES:
                bound[target] = full
                grew = True
    return bound


def _absolute(level: int, name: str | None, module: tuple[str, ...] | None) -> str | None:
    """The dotted module a `from` import names; None for a relative one that can't be
    resolved."""
    if not level:
        return name
    if module is None or level - 1 > len(module):
        return None
    # `module` is the file's own package: level 1 names it, each level above its parent.
    parts = list(module[:len(module) - level + 1])
    if name:
        parts.append(name)
    return ".".join(parts) or None


def _dotted(node: ast.AST) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _imports(tree: ast.AST, nodes: _Nodes) -> Iterator[tuple[int, str, tuple[str, ...]]]:
    for node in nodes.imports:
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield 0, alias.name, ()
        elif isinstance(node, ast.ImportFrom):
            yield (node.level, node.module or "",
                   tuple(alias.name for alias in node.names if alias.name != "*"))
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "pytest_plugins"
                for target in node.targets):
            for name in _strings(node.value):
                yield 0, name, ()


def _strings(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [item.value for item in node.elts
                if isinstance(item, ast.Constant) and isinstance(item.value, str)]
    return []


def _resolve(package: Path, path: Path, level: int, name: str, names: tuple[str, ...],
             known: set[Path]) -> list[Path]:
    """The package's own non-src files an import in `path` loads, found as pytest's
    import modes put a test's folders on the path: from the file's folder or any folder
    above it within the package (or, for a relative import, from the folder its level
    names)."""
    if level:
        start = path.parent
        for _ in range(level - 1):
            start = start.parent
        roots = [start]
    else:
        roots = path.parents[:len(path.parts) - len(package.parts)]
    dotted = [part for part in name.split(".") if part]
    found: list[Path] = []
    for root in roots:
        base = root.joinpath(*dotted)
        candidates = [base.with_suffix(".py"), base / "__init__.py"] if dotted else []
        candidates += [base / f"{one}.py" for one in names]
        candidates += [base / one / "__init__.py" for one in names]
        found += [candidate for candidate in candidates
                  if candidate in known and candidate != path]
    return found


def _closure(package: Path, files: Sequence[Path]) -> set[Path]:
    """The files of `files` that list, directly or through the package's own modules
    they import or name in `pytest_plugins`. Only a file whose text holds the name of a
    module found listing can import it, so only such files are read for their imports."""
    lists = {path for path in files if _read(path, None, imports=False).lists}
    return set(_reading_files(package, files, lists))


def _module_names(files: Iterable[Path]) -> set[str]:
    return {path.parent.name if path.name == "__init__.py" else path.stem for path in files}


def _reading_files(package: Path, files: Sequence[Path], sources: set[Path], *,
                   texts: dict[Path, bytes] | None = None,
                   read_imports: Callable[[Path], Iterable[tuple[int, str, tuple[str, ...]]]]
                   | None = None) -> dict[Path, set[Path]]:
    """The files that reach the given sources, and which sources each reaches."""
    known = set(files)
    found = {path: {path} for path in sources}
    texts = {} if texts is None else texts
    modules = _module_names(files)
    edges: dict[Path, set[Path]] = {}
    grew = bool(found)
    while grew:
        grew = False
        names = {name.encode() for name in _module_names(found)}
        for path in files:
            if path not in edges:
                if path not in texts:
                    try:
                        texts[path] = path.read_bytes()
                    except OSError:
                        texts[path] = b""
                if not any(name in texts[path] for name in names):
                    continue
                named = (_read(path, None, imports=True).imports if read_imports is None
                         else read_imports(path))
                edges[path] = {target for level, name, imported in named
                               if name.rpartition(".")[2] in modules or modules.intersection(imported)
                               for target in _resolve(package, path, level, name, imported,
                                                      known)}
            reached = {source for one in edges[path] for source in found.get(one, ())}
            old = found.get(path, set())
            if reached - old:
                found[path] = old | reached
                grew = True
    return found


def _conftests(package: Path, path: Path) -> list[Path]:
    test_dirs = [path.parent, *(parent for parent in path.parent.parents
                                if _under(parent, package))]
    return [test_dir / "conftest.py" for test_dir in test_dirs]


__all__ = ["LISTING_CALLS", "Listing", "lists_in", "read"]

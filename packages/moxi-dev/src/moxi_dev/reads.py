"""Find the named reads of another workspace member that a package doesn't declare.

The check's `reads` step reads every member's `.py` files (git's tracked and untracked
files, less the ignored ones) with `ast` for a read that names another member without
importing it plainly:

- a dynamic import, by its call's last name: `import_module`, `files`
  (`importlib.resources`), `importorskip`, `__import__`, `find_spec`, `patch`,
  `setattr` and `delattr`, whose first argument names a member's import package (a
  dotted name, `"pkg.mod:attr"` too), and a module-level `pytest_plugins` naming one;
- `moxi.modules`' `load`, `announced` or `available` naming a member's module (the
  distribution `moxi-<name>`);
- a string holding an `import` or `from` line of a member's import package (a script a
  test runs in a child process); a docstring is not one;
- another member's folder pulled by a path: a `/` chain or a `join` that starts from
  `__file__` and reaches the member's folder, followed from the file's own folder (a
  form the step doesn't follow counts its first named folder, unless the reader holds a
  folder of that name), or one that holds `packages` and then the folder;
- a `touches` mark's glob under `packages/<folder>`.

An argument counts when it is a string constant, an f-string whose constant head names a
member's import package up to a dot, a name bound at module level to a string or to a
tuple, list or set of them, or a loop or comprehension variable over such. A plain
`import` is left to the lint's deptry run. A read is declared when the member is in the
reader's set (`moxi_dev.passes.member_sets`), which holds what its own `pyproject.toml`
declares; a read of a member outside it fails the step with the fix, the declaration.
An import or module-load call whose name the step can't read is `unread` and fails
nothing. Nothing is imported and nothing runs; no list is changed.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from moxi.names import HARNESS

from . import check, gitcalls, listing, passes

#: The dynamic-import calls whose first argument is a module's dotted name, by their
#: last name.
DYNAMIC_CALLS = frozenset({
    "__import__",
    "delattr",
    "files",
    "find_spec",
    "import_module",
    "importorskip",
    "patch",
    "setattr",
})
#: The calls whose first argument is always a module's name: one the step can't read
#: is `unread`. The others also take an object there.
NAMED_CALLS = frozenset({
    "__import__",
    "find_spec",
    "import_module",
    "importorskip",
})
#: `moxi.modules`' functions that read one module by its name.
MODULE_CALLS = frozenset({
    "announced",
    "available",
    "load",
})
_MODULES = "moxi.modules"
PLUGINS = "pytest_plugins"
#: The marks of a read that isn't a call.
IMPORT_LINE = "import line"
PATH = "path"
TOUCHES = "touches"
#: The folder every member sits in under the root.
PACKAGES_DIR = "packages"


@dataclass(frozen=True)
class Read:
    """A named read of `member` by `package` that its set doesn't hold; both by their
    folder's name, `path` relative to the package's folder."""

    package: str
    member: str
    dist: str
    path: str
    line: int
    mark: str

    def __str__(self) -> str:
        owner = self.package + ("'" if self.package.endswith("s") else "'s")
        return (f"reads: {self.package} reaches {self.member} ({self.path}:{self.line}, "
                f"{self.mark}) and doesn't declare it; add \"{self.dist}\" to {owner} "
                "[dependency-groups] dev, or remove the read")


@dataclass(frozen=True)
class Unread:
    """A call whose name the step can't read, in `package`'s `path`."""

    package: str
    path: str
    line: int
    mark: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line} {self.mark}"


def unread_lines(unread: Sequence[Unread]) -> list[str]:
    """One line a package for the names the step can't read, each site as
    `path:line mark`."""
    by_package: dict[str, list[str]] = {}
    for one in unread:
        by_package.setdefault(one.package, []).append(str(one))
    return [f"reads: unread in {package}, which fails nothing: {', '.join(sites)}"
            for package, sites in sorted(by_package.items())]


@dataclass(frozen=True)
class Found:
    """What the step finds: the undeclared reads and the unread names."""

    reads: tuple[Read, ...]
    unread: tuple[Unread, ...]


@dataclass(frozen=True)
class _Members:
    """The workspace's members as a file names them, each mapped to its folder."""

    #: import package (`moxi_comms`) -> folder
    imports: Mapping[str, str]
    #: module name (`comms`, from the distribution `moxi-comms`) -> folder
    modules: Mapping[str, str]
    #: every member's folder, as a path names it
    dirs: frozenset[str]
    #: each member's path relative to the root (`packages/comms`) -> folder
    paths: Mapping[str, str] = field(default_factory=dict)

    def of_import(self, name: str) -> str | None:
        return self.imports.get(name.partition(":")[0].partition(".")[0])

    def of_module(self, name: str) -> str | None:
        return self.modules.get(name)


def scan(root: Path | str) -> Found:
    """Every named read in the workspace at `root` outside its reader's set, and every
    name the step can't read. Raises `check.CheckError` when the workspace or a
    member's `pyproject.toml` can't be read, and `OSError` or `subprocess.SubprocessError`
    when git can't list the files."""
    root = Path(root)
    packages = check.load_workspace(root)
    sets = passes.member_sets(packages)
    members = _members(root, packages)
    dists = {package.dir: package.dist for package in packages}
    prefixes = {prefix + "/": name for prefix, name in members.paths.items()}
    found: dict[tuple[str, str, str, int, str], Read] = {}
    unread: dict[tuple[str, str, int, str], Unread] = {}
    for path in gitcalls.files(root, "*.py"):
        prefix, package = next(((prefix, name) for prefix, name in prefixes.items()
                                if path.startswith(prefix)), ("", None))
        if package is None:
            continue
        inner = path[len(prefix):]
        for member, line, mark in reads_in(root / path, members, where=path):
            if member is None:
                unread[package, inner, line, mark] = Unread(package, inner, line, mark)
            elif member != package and member not in sets.get(package, frozenset()):
                found[package, member, inner, line, mark] = Read(
                    package, member, dists[member], inner, line, mark)
    return Found(reads=tuple(found[key] for key in sorted(found)),
                 unread=tuple(unread[key] for key in sorted(unread)))


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _members(root: Path, packages: Sequence[check.Package]) -> _Members:
    imports, modules = {}, {}
    for package in packages:
        src_dir = package.path / listing.SRC_DIR
        if src_dir.is_dir():
            for child in src_dir.iterdir():
                if (child / "__init__.py").is_file():
                    imports[child.name] = package.dir
        head, _, rest = package.dist.partition("-")
        if head == check.normalize(HARNESS) and rest:
            modules[rest] = package.dir
    return _Members(imports=imports, modules=modules,
                    dirs=frozenset(package.dir for package in packages),
                    paths={_relative(root, package.path): package.dir
                           for package in packages})


def reads_in(path: Path, members: _Members, *, where: str | None = None
             ) -> list[tuple[str | None, int, str]]:
    """Each named read in one file: (member's folder, line, mark), the folder None for
    a name the step can't read. `where` is the file's path relative to the root, as
    git names it; with it a path from `__file__` is followed to the folder it names. A
    file that can't be read or parsed reads nothing."""
    try:
        data = path.read_bytes()
        tree = ast.parse(data, filename=str(path))
    except (OSError, SyntaxError, ValueError):
        return []
    reader = _Reader(tree, members, has_file=b"__file__" in data, file=path, where=where)
    return sorted(set(reader.reads()), key=lambda one: (one[1], one[2], one[0] or ""))


_DOCUMENTED = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)


class _Reader:
    """The reads of one parsed file, its nodes gathered in one walk."""

    def __init__(self, tree: ast.Module, members: _Members, *, has_file: bool,
                 file: Path, where: str | None) -> None:
        self.tree = tree
        self.members = members
        self.has_file = has_file
        self.file = file
        self.where = where
        imports: list[ast.Import | ast.ImportFrom] = []
        assigns: list[ast.Assign] = []
        self.calls: list[ast.Call] = []
        self.chains: list[ast.BinOp] = []
        self.texts: list[ast.Constant] = []
        loops: list[tuple[ast.AST, ast.AST]] = []
        inner: set[int] = set()
        docstrings: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                self.calls.append(node)
            elif isinstance(node, ast.Constant):
                if isinstance(node.value, str) and id(node) not in docstrings:
                    self.texts.append(node)
            elif isinstance(node, ast.BinOp):
                # The walk meets a chain's outer `/` first; only it is read whole.
                if isinstance(node.op, ast.Div):
                    if id(node) not in inner:
                        self.chains.append(node)
                    inner.update(id(side) for side in (node.left, node.right))
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                imports.append(node)
            elif isinstance(node, ast.Assign):
                assigns.append(node)
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                loops.append((node.target, node.iter))
            elif isinstance(node, _COMPREHENSIONS):
                loops += [(one.target, one.iter) for one in node.generators]
            if isinstance(node, _DOCUMENTED) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                    docstrings.add(id(first.value))
        self.nodes = listing._Nodes(tuple(imports), tuple(assigns), tuple(self.calls))
        self.bound = listing._bindings(self.nodes, None)
        self.consts = _module_strings(tree)
        self.loops = _loop_strings(loops, self.consts)
        names = "|".join(sorted(map(re.escape, members.imports)))
        self.import_line = (re.compile(rf"(?:^|\s)(?:from|import)\s+({names})\b", re.M)
                            if names else None)

    def strings(self, node: ast.AST) -> list[str] | None:
        """The names `node` can hold, or None when the step can't read them."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if (isinstance(node, ast.JoinedStr) and node.values
                and isinstance(head := node.values[0], ast.Constant)
                and isinstance(head.value, str) and "." in head.value
                and self.members.of_import(head.value) is not None):
            return [head.value]
        if isinstance(node, ast.Name):
            return self.consts.get(node.id, self.loops.get(node.id))
        return None

    def reads(self) -> Iterator[tuple[str | None, int, str]]:
        for site, member, mark in self.sites():
            yield member, site.lineno, mark

    def sites(self) -> Iterator[tuple[ast.expr | ast.stmt, str | None, str]]:
        """The syntax node of each read, as well as the member and form it names."""
        yield from self.plugins()
        for call in self.calls:
            for member, _, mark in self.call(call):
                yield call, member, mark
        for chain in self.chains:
            for member, _, mark in self.path(_flat(chain), chain.lineno):
                yield chain, member, mark
        if self.import_line is not None:
            for text in self.texts:
                if "import" in text.value:
                    for name in self.import_line.findall(text.value):
                        yield text, self.members.of_import(name), IMPORT_LINE

    def plugins(self) -> Iterator[tuple[ast.stmt, str, str]]:
        for node in self.tree.body:
            targets = (node.targets if isinstance(node, ast.Assign)
                       else [node.target] if isinstance(node, ast.AnnAssign) else [])
            if any(isinstance(target, ast.Name) and target.id == PLUGINS
                   for target in targets):
                for name in self.consts.get(PLUGINS, []):
                    if (member := self.members.of_import(name)) is not None:
                        yield node, member, PLUGINS

    def call(self, node: ast.Call) -> Iterator[tuple[str | None, int, str]]:
        dotted = listing._dotted(node.func)
        last = (dotted.rpartition(".")[2] if dotted is not None
                else node.func.attr if isinstance(node.func, ast.Attribute) else "")
        if last in DYNAMIC_CALLS and node.args:
            names = self.strings(node.args[0])
            if names is None:
                if last in NAMED_CALLS:
                    yield None, node.lineno, last
            else:
                for name in names:
                    if (member := self.members.of_import(name)) is not None:
                        yield member, node.lineno, last
        if last in MODULE_CALLS and dotted is not None and self.is_modules_call(dotted):
            mark = f"modules.{last}"
            names = self.strings(node.args[0]) if node.args else []
            if names is None:
                yield None, node.lineno, mark
            else:
                for name in names:
                    if (member := self.members.of_module(name)) is not None:
                        yield member, node.lineno, mark
        if last == TOUCHES:
            for arg in node.args:
                for name in self.strings(arg) or []:
                    yield from self.path(name.split("/"), node.lineno, mark=TOUCHES)
        if last == "joinpath" and isinstance(node.func, ast.Attribute):
            yield from self.path([node.func.value, *node.args], node.lineno)
        elif last == "join":
            yield from self.path(node.args, node.lineno)

    def from_file(self, node: ast.AST) -> list[str] | None:
        """The folder a part holding `__file__` names, as its path's parts under the
        root, or None when the step doesn't follow it. A folder above the root is
        `[".."]`, which reaches no member."""
        levels = _levels(node)
        if self.where is None or levels is None:
            return None
        parts = self.where.split("/")
        return parts[:len(parts) - levels] if levels <= len(parts) else [".."]

    def holds(self, name: str) -> bool:
        """Whether the reader holds a folder `name` beside the file or beside one of
        its folders up to its own, which a path from `__file__` may name."""
        if self.where is None:
            return False
        inner = next((self.where[len(prefix) + 1:] for prefix in self.members.paths
                      if self.where.startswith(prefix + "/")), None)
        if inner is None:
            return False
        return any((parent_dir / name).is_dir()
                   for parent_dir in self.file.parents[:inner.count("/") + 1])

    def is_modules_call(self, dotted: str) -> bool:
        """Whether a call of `dotted` calls one of `moxi.modules`' functions: through
        any name the file binds the module or the function to, or on a name `modules`."""
        head, _, rest = dotted.partition(".")
        if head in self.bound:
            full = self.bound[head] + ("." + rest if rest else "")
            if full.rpartition(".")[0] == _MODULES:
                return True
        return dotted.rpartition(".")[0].rpartition(".")[2] == "modules"

    def path(self, parts: Sequence[ast.AST | str], line: int, *, mark: str = PATH
             ) -> Iterator[tuple[str | None, int, str]]:
        """The member folders a path's parts name: the member folder a path from a part
        that holds `__file__` reaches, and a folder after `packages`.

        A path from `__file__` is followed from the file's own folder when the step
        knows where the file is and the part is one it follows (`parent`, `parents[n]`,
        `dirname`, `resolve` and the like); otherwise its first named folder counts,
        unless the reader holds a folder of that name on the file's way up to its own
        folder."""
        segments: list[str | None] = []
        after_file = False
        here: list[str] | None = None
        for part in parts:
            if self.has_file and not isinstance(part, str) and _has_file(part):
                here = self.from_file(part)
                after_file = here is None
                segments.append(None)
                continue
            words = [part] if isinstance(part, str) else self.strings(part)
            if words is None or len(words) != 1:
                after_file = False
                here = None
                segments.append(None)
                continue
            pieces = [piece for piece in words[0].split("/") if piece and piece != "."]
            named = [piece for piece in pieces if piece != ".."]
            if (after_file and named and named[0] in self.members.dirs
                    and not self.holds(named[0])):
                yield named[0], line, mark
            after_file = after_file and not named
            if here is not None:
                here, member = _follow(here, pieces, self.members.paths)
                if member is not None:
                    yield member, line, mark
            segments.extend(pieces)
        for one, two in zip(segments, segments[1:], strict=False):
            if one == PACKAGES_DIR and two in self.members.dirs:
                yield two, line, mark


def _follow(here: list[str], pieces: Sequence[str], paths: Mapping[str, str]
            ) -> tuple[list[str] | None, str | None]:
    """Walk `pieces` from the folder `here`: the folder they reach, or None once it
    leaves the root or enters a member, and the member it enters."""
    here = list(here)
    for piece in pieces:
        if piece == "..":
            if not here or here == [".."]:
                return None, None
            here.pop()
            continue
        if here == [".."]:
            return None, None
        here.append(piece)
        if (member := paths.get("/".join(here))) is not None:
            return None, member
    return here, None


#: The calls that name the path they are given.
_SAME_CALLS = frozenset({
    "Path",
    "PosixPath",
    "PurePath",
    "PurePosixPath",
    "PureWindowsPath",
    "WindowsPath",
    "abspath",
    "fspath",
    "normpath",
    "realpath",
    "str",
})


def _levels(node: ast.AST) -> int | None:
    """How many folders up from the file a part holding `__file__` names, 0 for the
    file itself, or None for a form the step doesn't follow."""
    if isinstance(node, ast.Name):
        return 0 if node.id == "__file__" else None
    up, inner = 0, None
    if isinstance(node, ast.Attribute) and node.attr == "parent":
        up, inner = 1, node.value
    elif (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute)
          and node.value.attr == "parents" and isinstance(node.slice, ast.Constant)
          and type(node.slice.value) is int and node.slice.value >= 0):
        up, inner = node.slice.value + 1, node.value.value
    elif isinstance(node, ast.Call):
        func = node.func
        name = (func.attr if isinstance(func, ast.Attribute)
                else func.id if isinstance(func, ast.Name) else "")
        if (isinstance(func, ast.Attribute) and name in {"absolute", "resolve"}
                and not node.args):
            inner = func.value
        elif len(node.args) == 1 and name in _SAME_CALLS | {"dirname"}:
            up, inner = int(name == "dirname"), node.args[0]
    levels = _levels(inner) if inner is not None else None
    return None if levels is None else levels + up


def _flat(node: ast.AST) -> list[ast.AST]:
    """The parts of a `/` chain, left to right."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return [*_flat(node.left), *_flat(node.right)]
    return [node]


def _has_file(node: ast.AST) -> bool:
    return any(isinstance(one, ast.Name) and one.id == "__file__" for one in ast.walk(node))


def _string_values(node: ast.AST | None) -> list[str] | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)) and node.elts and all(
            isinstance(one, ast.Constant) and isinstance(one.value, str) for one in node.elts):
        return [one.value for one in node.elts]
    return None


def _module_strings(tree: ast.Module) -> dict[str, list[str]]:
    """Each name bound at module level to a string, or a tuple, list or set of them."""
    found: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        else:
            continue
        values = _string_values(value)
        for target in targets:
            if isinstance(target, ast.Name) and values is not None:
                found[target.id] = values
    return found


def _loop_strings(loops: Sequence[tuple[ast.AST, ast.AST]],
                  consts: Mapping[str, list[str]]) -> dict[str, list[str]]:
    """Each loop or comprehension variable over a literal of strings or a name bound to
    one at module level."""
    found: dict[str, list[str]] = {}
    for target, over in loops:
        if not isinstance(target, ast.Name):
            continue
        values = consts.get(over.id) if isinstance(over, ast.Name) else _string_values(over)
        if values:
            found.setdefault(target.id, []).extend(values)
    return found


__all__ = ["DYNAMIC_CALLS", "MODULE_CALLS", "NAMED_CALLS", "Found", "Read", "Unread",
           "reads_in", "scan", "unread_lines"]

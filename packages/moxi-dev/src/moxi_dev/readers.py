"""Pick dependent test files whose source names what the change touched."""

from __future__ import annotations

import ast
import codecs
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from . import check, listing, reads
from .kit_names import touches_match

_DIST_WORD = re.compile(r"[A-Za-z0-9_](?:[A-Za-z0-9._-]*[A-Za-z0-9_])?")
_ADJACENT_STRINGS = re.compile(
    rb"""['"]{1,3}(?:\s|\#[^\r\n]*\r?\n)*+[bfru]{0,2}['"]{1,3}""",
    re.IGNORECASE,
)
_ESCAPED_CHAR = re.compile(
    rb"\\(?:[0-7]{1,3}|x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}"
    rb"|N\{[^}\r\n]+\}|\r?\n)"
)
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_DEFINITIONS = (*_FUNCTIONS, ast.ClassDef)


@dataclass(frozen=True, order=True)
class Reason:
    package: str
    via: str


@dataclass(frozen=True)
class File:
    package: str
    file: str
    reads: tuple[Reason, ...]


def pick(root: Path, packages: Sequence[check.Package], touched: Sequence[check.Package],
         changed: Sequence[str]) -> tuple[File, ...]:
    """The test files outside the touched suites, each with the reads that picked it."""
    excluded = {"moxi", check.CHECK_DIST}
    seeds = [package for package in touched if package.dist not in excluded]
    if not seeds:
        return ()
    reached = check.dependent_dists(packages, {package.dist for package in seeds})
    running = {package.dist for package in touched}
    others = [package for package in packages if package.dist in reached - running - excluded]
    if not others:
        return ()
    members = reads._members(root, seeds)
    dists = {package.dist: package.dir for package in seeds}
    paths = {}
    for name in changed:
        path = name.replace("\\", "/")
        if reach := check.touch(packages, path).touched:
            paths[path] = reach & members.dirs

    @cache
    def glob_reads(glob: str) -> frozenset[str]:
        try:
            return frozenset(package for path, reached_dirs in paths.items()
                             if reached_dirs and touches_match(glob, path)
                             for package in reached_dirs)
        except re.error:
            return frozenset()

    may_read = _read_names(members, dists, match_touches=any(paths.values()))
    found = []
    for package in others:
        tests_dir = package.path / "tests"
        files = [path for path in listing._python_files(tests_dir) if path.name != "conftest.py"]
        texts = {}
        trees: dict[Path, ast.Module] = {}
        nodes: dict[Path, listing._Nodes] = {}
        reasons = {}

        def read_imports(path: Path) -> Iterable[tuple[int, str, tuple[str, ...]]]:
            if path not in trees:
                try:
                    trees[path] = ast.parse(texts[path], filename=str(path))
                except (SyntaxError, ValueError):
                    return ()
                nodes[path] = listing._Nodes.of(trees[path])
            return listing._imports(trees[path], nodes[path])

        for path in files:
            try:
                data = path.read_bytes()
                if may_read(data):
                    tree = ast.parse(data, filename=str(path))
                else:
                    texts[path] = data
                    continue
            except (OSError, SyntaxError, ValueError):
                continue
            texts[path] = data
            source = reads._Reader(tree, members, has_file=b"__file__" in data, file=path,
                                   where=path.relative_to(root).as_posix())
            trees[path] = tree
            nodes[path] = source.nodes
            if sites := _read_sites(source, dists, glob_reads):
                reasons[path] = sites
        reachable = listing._reading_files(package.path, files, set(reasons),
                                           texts=texts, read_imports=read_imports)
        modules = _Modules(package.path, set(reachable), trees, nodes, reasons)
        for path in files:
            if (path in reachable and listing._is_test_file(path)
                    and not check._BROWSER_MARK.search(texts[path])):
                if why := modules.reads(path):
                    found.append(File(package.dir, path.relative_to(package.path).as_posix(), why))
    return tuple(found)


def _read_names(members: reads._Members, dists: Mapping[str, str], *,
                match_touches: bool) -> Callable[[bytes], bool]:
    """Find byte spellings that warrant an AST read. The AST decides what counts."""
    imports = tuple(name.encode() for name in members.imports)
    modules = _literal_names(members.modules, before=rb"['\"]", after=rb"['\"]")
    dirs = _literal_names(members.dirs, before=rb"['\"/]", after=rb"['\"/]")
    parts = {part.encode() for dist in dists for part in dist.split("-") if part != "moxi"}
    hints = tuple((*imports, *modules[0], *dirs[0], *sorted(parts)))
    distributions = re.compile(b"|".join(rb"[-_.]+".join(re.escape(part.encode())
                                                         for part in dist.split("-"))
                                         for dist in sorted(dists)), re.IGNORECASE)

    def has_name(data: bytes) -> bool:
        return bool((match_touches and b"touches" in data)
                    or any(name in data for name in imports)
                    or distributions.search(data)
                    or (b"modules" in data and _has_literal(data, modules))
                    or ((b"packages" in data or b"__file__" in data) and _has_literal(data, dirs)))

    def named(data: bytes) -> bool:
        if has_name(data):
            return True
        # Approximate the spelling Python sees in adjoining literals and escaped
        # characters. Only the original source goes to the parser.
        lower = data.lower()
        if not any(hint in lower for hint in hints):
            return False
        decoded = _ESCAPED_CHAR.sub(_decode_char, data)
        if decoded != data and has_name(decoded):
            return True
        joined = _ADJACENT_STRINGS.sub(b"", decoded)
        return joined != decoded and has_name(joined)

    return named


def _literal_names(names: Iterable[str], *, before: bytes, after: bytes
                   ) -> tuple[tuple[bytes, ...], re.Pattern[bytes]]:
    names_bytes = tuple(name.encode() for name in sorted(names))
    words = b"|".join(re.escape(name) for name in names_bytes)
    return names_bytes, re.compile(before + rb"(?:" + (words or rb"(?!)") + rb")" + after)


def _has_literal(data: bytes, names: tuple[tuple[bytes, ...], re.Pattern[bytes]]) -> bool:
    words, pattern = names
    return any(word in data for word in words) and pattern.search(data) is not None


def _decode_char(match: re.Match[bytes]) -> bytes:
    value = match[0].replace(b"\r\n", b"\n")
    try:
        return codecs.decode(value, "unicode_escape").encode("ascii", errors="replace")
    except UnicodeError:
        return value


def _read_sites(source: reads._Reader, dists: Mapping[str, str],
                glob_reads: Callable[[str], frozenset[str]]) -> dict[ast.AST, set[Reason]]:
    """Keep each reason on its syntax node so a helper can contribute only part of it."""
    found = defaultdict(set)
    for node in source.nodes.imports:
        names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                 else [node.module] if not node.level and node.module else [])
        for name in names:
            if (member := source.members.of_import(name)) is not None:
                found[node].add(Reason(member, "import"))
    for node, member, mark in source.sites():
        if member is not None and mark != reads.TOUCHES:
            found[node].add(Reason(member, "import"))
    for node in source.texts:
        for word in _DIST_WORD.findall(node.value):
            if (dist := check.normalize(word)) in dists:
                found[node].add(Reason(dists[dist], "distribution"))
    for call in source.calls:
        dotted = listing._dotted(call.func) or ""
        head, dot, rest = dotted.partition(".")
        if source.bound.get(head, head) + dot + rest == "pytest.mark.touches":
            for arg in call.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    for member in glob_reads(arg.value):
                        found[call].add(Reason(member, "touches"))
    return found


# None takes a module whole. The empty name takes only code that runs on import.
_Use = tuple[Path, str | None]


def _eager_nodes(tree: ast.AST, *, enter_classes: bool = True) -> Iterator[ast.AST]:
    yield tree
    for field, value in ast.iter_fields(tree):
        if field == "body" and (isinstance(tree, _FUNCTIONS)
                                or (not enter_classes and isinstance(tree, ast.ClassDef))):
            continue
        if isinstance(value, ast.AST):
            yield from _eager_nodes(value, enter_classes=enter_classes)
        elif isinstance(value, list):
            for node in value:
                if isinstance(node, ast.AST):
                    yield from _eager_nodes(node, enter_classes=enter_classes)


def _used_names(nodes: Iterable[ast.AST], *, follow_fixtures: bool) -> set[str | None]:
    names = set()
    for node in nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            names.add(node.id)
        elif follow_fixtures and isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Call):
            dotted = listing._dotted(node.func) or ""
            last = dotted.rpartition(".")[2]
            if last == "getfixturevalue" or (follow_fixtures and last == "usefixtures"):
                for arg in [*node.args, *(kw.value for kw in node.keywords)]:
                    names.add(arg.value if isinstance(arg, ast.Constant)
                              and isinstance(arg.value, str) else None)
            elif dotted in {"eval", "exec", "globals"}:
                names.add(None)
    return names


class _Modules:
    def __init__(self, package: Path, known: set[Path], trees: Mapping[Path, ast.Module],
                 nodes: Mapping[Path, listing._Nodes],
                 reasons: Mapping[Path, Mapping[ast.AST, set[Reason]]]
                 ) -> None:
        self.package = package
        self.known = known
        self.names = listing._module_names(known)
        self.trees = trees
        self.nodes = nodes
        self.reasons = reasons
        self.slices: dict[_Use, tuple[set[Reason], set[_Use]]] = {}
        self.bindings: dict[Path, dict[str, list[ast.AST]]] = {}

    def reads(self, path: Path) -> tuple[Reason, ...]:
        pending: list[_Use] = [(path, None)]
        seen: set[_Use] = set()
        found: set[Reason] = set()
        while pending:
            use = pending.pop()
            if use in seen:
                continue
            seen.add(use)
            if use not in self.slices:
                self.slices[use] = self._slice(*use)
            reasons, more = self.slices[use]
            found.update(reasons)
            pending.extend(more - seen)
        return tuple(sorted(found))

    def _slice(self, path: Path, name: str | None) -> tuple[set[Reason], set[_Use]]:
        if name is None:
            sites = self.reasons.get(path, {})
            nodes = self.nodes[path]
            found = {reason for reasons in sites.values() for reason in reasons}
            return found, self._local_uses(path, (*nodes.imports, *nodes.assigns))
        tree = self.trees[path]
        if path not in self.bindings:
            self.bindings[path] = _bindings(tree)
        bindings = self.bindings[path]
        if not name:
            return self._scan(path, list(_eager_nodes(tree)), eager=True)
        if name not in bindings:
            return set(), {(path, None)}
        found: set[Reason] = set()
        more: set[_Use] = {(path, "")}
        for node in bindings[name]:
            if isinstance(node, ast.ImportFrom):
                used = [alias.name for alias in node.names if (alias.asname or alias.name) == name]
                more.update(self._from(path, node, used))
            elif isinstance(node, _DEFINITIONS):
                why, used = self._scan(path, list(ast.walk(node)))
                found.update(why)
                more.update(used)
        return found, more

    def _scan(self, path: Path, nodes: Sequence[ast.AST], *,
              eager: bool = False) -> tuple[set[Reason], set[_Use]]:
        sites = self.reasons.get(path, {})
        found = {reason for node in nodes for reason in sites.get(node, ())}
        more = self._local_uses(path, nodes, eager=eager)
        for name in _used_names(nodes, follow_fixtures=not eager):
            if name is None or name in self.bindings[path]:
                more.add((path, name))
        return found, more

    def _local_uses(self, path: Path, nodes: Iterable[ast.AST], *,
                    eager: bool = False) -> set[_Use]:
        more: set[_Use] = set()
        for node in nodes:
            if isinstance(node, ast.ImportFrom):
                more.update(self._from(path, node, [alias.name for alias in node.names],
                                       eager=eager))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    more.update(self._whole(path, alias.name))
            elif isinstance(node, ast.Assign) and any(
                    isinstance(target, ast.Name) and target.id == reads.PLUGINS
                    for target in node.targets):
                for name in listing._strings(node.value):
                    more.update(self._whole(path, name))
        return more

    def _whole(self, path: Path, name: str) -> Iterator[_Use]:
        if name.rpartition(".")[2] in self.names:
            for target in listing._resolve(self.package, path, 0, name, (), self.known):
                yield target, None

    def _from(self, path: Path, node: ast.ImportFrom, names: Sequence[str], *,
              eager: bool = False) -> Iterator[_Use]:
        module = node.module or ""
        has_module = module.rpartition(".")[2] in self.names
        if not has_module and self.names.isdisjoint(names):
            return
        target_files = (set(listing._resolve(self.package, path, node.level, module, (), self.known))
                        if has_module else set())
        if "*" in names:
            for target in target_files:
                yield target, None
            return
        for name in names:
            children = (set(listing._resolve(self.package, path, node.level, module, (name,),
                                             self.known)) - target_files
                        if name in self.names else set())
            for target in children:
                yield target, None
            for target in target_files:
                yield target, "" if eager or children else name


def _bindings(tree: ast.Module) -> dict[str, list[ast.AST]]:
    bound = defaultdict(list)
    for node in _eager_nodes(tree, enter_classes=False):
        if isinstance(node, _DEFINITIONS):
            bound[node.name].append(node)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound[alias.asname or alias.name.partition(".")[0]].append(node)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound[node.id].append(node)
    return bound

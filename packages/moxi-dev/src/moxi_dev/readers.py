"""Pick dependent test files whose source names what the change touched."""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from . import check, listing, reads
from .kit_names import touches_match

_DIST_WORD = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")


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
    seeds = [package for package in touched if package.dist not in {"moxi", check.CHECK_DIST}]
    if not seeds:
        return ()
    reached = check.dependent_dists(packages, {package.dist for package in seeds})
    running = {package.dist for package in touched}
    others = [package for package in packages if package.dist in reached - running]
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

    found = []
    names = set(members.imports) | set(members.modules) | members.dirs | {reads.TOUCHES}
    names.update(part for dist in dists for part in dist.split("-") if part != "moxi")
    named = re.compile(rb"(?<!\w)(?:" + b"|".join(re.escape(n.encode()) for n in sorted(names))
                       + rb")(?!\w)", re.IGNORECASE)
    for package in others:
        tests_dir = package.path / "tests"
        files = [path for path in listing._python_files(tests_dir) if path.name != "conftest.py"]
        texts = {}
        imports = {}
        reasons: dict[Path, set[Reason]] = {}
        for path in files:
            try:
                data = path.read_bytes()
                texts[path] = data
                if not named.search(data):
                    continue
                tree = ast.parse(data, filename=str(path))
            except (OSError, SyntaxError, ValueError):
                continue
            source = reads._Reader(tree, members, has_file=b"__file__" in data, file=path,
                                   where=path.relative_to(root).as_posix())
            imports[path] = tuple(listing._imports(tree, source.nodes))
            why = _named_reads(source, imports[path], dists)
            for call in source.calls:
                dotted = listing._dotted(call.func) or ""
                head, dot, rest = dotted.partition(".")
                if source.bound.get(head, head) + dot + rest == "pytest.mark.touches":
                    for arg in call.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            why.update(Reason(member, "touches") for member in glob_reads(arg.value))
            if why:
                reasons[path] = why
        reachable = listing._reading_files(package.path, files, set(reasons),
                                           texts=texts, imports=imports)
        for path in files:
            if (path in reachable and listing._is_test_file(path)
                    and not check._BROWSER_MARK.search(texts[path])):
                why = tuple(sorted({reason for site in reachable[path] for reason in reasons[site]}))
                found.append(File(package.dir, path.relative_to(package.path).as_posix(), why))
    return tuple(found)


def _named_reads(source: reads._Reader,
                 imports: Sequence[tuple[int, str, tuple[str, ...]]],
                 dists: Mapping[str, str]) -> set[Reason]:
    """Direct imports, forms found by the read step, and distribution names in strings."""
    found = {Reason(member, "import") for level, name, _ in imports
             if not level and (member := source.members.of_import(name)) is not None}
    found.update(Reason(member, "import") for member, _, mark in source.reads()
                 if member is not None and mark != reads.TOUCHES)
    found.update(Reason(dists[dist], "distribution") for text in source.texts
                 for word in _DIST_WORD.findall(text.value)
                 if (dist := check.normalize(word)) in dists)
    return found

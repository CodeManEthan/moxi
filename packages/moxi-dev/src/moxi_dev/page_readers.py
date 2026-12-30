"""Pick other packages' test files that draw what the change makes a page show.

A member's announcement (`src/<name>/module.py`) declares words that other packages'
pages draw: the `title`, `purpose` and `doc` of its `DAEMONS`, its `SUMMARY`. No
dependency ties such a page to the member, so `moxi_dev.readers` can't see them. Here a
change to a member's announcement, or to a file the announcement takes a value from (a
module it imports, a file it names beside it), is read as the declarations it changes:
each a top-level name and the key whose value changed in it (`DAEMONS` `title`), or no
key when the change can't be put on one. A package draws a declaration when one of its
shipped source files reads the core's declarations (it names `moxi.modules` or
`moxi.units`), names the declaration (`DAEMONS` or `daemons`) and names the key, quoted
or as an attribute. In such a package the test files that name the changed member, or
hold a text the change took out or put in (`TEXT_CHARS` or longer), themselves or
through a helper of their tests folder they import, are picked if they hold a browser
test: a plain test file is the dependents' pick's (`moxi_dev.readers`). A test that
shows another module's words names that module or the words.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from . import check, listing, readers

#: The announcement's file name in a member's import package.
ANNOUNCEMENT = "module.py"
#: The spellings of a read of the core's declarations, in shipped code and in tests.
CORE_READS = re.compile(
    rb"\bmoxi\.(?:modules|units)\b|\bfrom\s+moxi\s+import\s+[^\n]*\b(?:modules|units)\b")


@dataclass(frozen=True)
class Declared:
    """A changed declaration of a member's announcement: its top-level `name`, and the
    `key` whose value changed in it, or None when the change has no one key."""
    member: str
    name: str
    key: str | None
    #: The text the change took out or put in, each long enough to stand for itself.
    texts: tuple[str, ...] = ()

    def said(self) -> str:
        return self.name if self.key is None else f"{self.name} {self.key}"


def pick(root: Path, packages: Sequence[check.Package], touched: Sequence[check.Package],
         changed: Sequence[str], *, base: str | None) -> tuple[readers.File, ...]:
    """The test files outside the touched suites that draw a declaration the changed
    paths change, each with the declarations that picked it (via `words <NAME> <key>`).
    `base` names the revision the branch left (`main` when None)."""
    declared = changed_declarations(root, packages, changed, base=base)
    if not declared:
        return ()
    running = {package.dir for package in touched}
    found: dict[tuple[str, str], set[readers.Reason]] = {}
    for package in packages:
        if package.dir in running or package.dist in {"moxi", check.CHECK_DIST}:
            continue
        drawn = [one for one in declared
                 if one.member != package.dir and draws(package, one)]
        if not drawn:
            continue
        members = {one.member for one in drawn}
        by_name = {package.dir: package for package in packages}
        for file in reading_files(package, [by_name[name] for name in sorted(members)],
                                  drawn):
            reasons = found.setdefault((package.dir, file), set())
            reasons.update(readers.Reason(one.member, f"words {one.said()}") for one in drawn)
    return tuple(readers.File(package, file, tuple(sorted(reasons)))
                 for (package, file), reasons in sorted(found.items()))


def changed_declarations(root: Path, packages: Sequence[check.Package],
                         changed: Sequence[str], *, base: str | None) -> list[Declared]:
    """The declarations the changed paths change, read against the commit the branch
    left `base`; every declaration a file feeds, with no key, where that can't be read."""
    by_dir = {package.dir: package for package in packages}
    fork: list[str | None] = []

    def old_text(path: str) -> str | None:
        if not fork:
            try:
                fork.append(check.fork_point(root, base or "main"))
            except (check.CheckError, check.GitError):
                fork.append(None)
        if fork[0] is None:
            return None
        try:
            return check._git(root, "show", f"{fork[0]}:{path}")
        except (check.CheckError, check.GitError):
            return ""

    found: set[Declared] = set()
    for name in changed:
        path = name.replace("\\", "/")
        parts = path.split("/")
        if len(parts) < 5 or parts[0] != "packages" or parts[2] != "src":
            continue
        package = by_dir.get(parts[1])
        if package is None:
            continue
        announcement = f"packages/{parts[1]}/src/{parts[3]}/{ANNOUNCEMENT}"
        new = _read(root / announcement)
        if new is None:
            continue
        if path == announcement:
            found.update(_changes(package.dir, old_text(path), new))
        else:
            found.update(Declared(package.dir, one, None)
                         for one in _fed(new, parts[3], parts[4:]))
    return sorted(found, key=lambda one: (one.member, one.name, one.key or "", one.texts))


def draws(package: check.Package, declared: Declared) -> bool:
    """Whether a shipped source file of `package` draws `declared`."""
    name = _word(declared.name, ignore_case=True)
    key = None if declared.key is None else _key(declared.key)
    for path in listing._python_files(package.path / "src"):
        if path.name == ANNOUNCEMENT:
            continue
        data = _read_bytes(path)
        if (CORE_READS.search(data) and name.search(data)
                and (key is None or key.search(data))):
            return True
    return False


def reading_files(package: check.Package, members: Sequence[check.Package],
                  declared: Sequence[Declared]) -> list[str]:
    """The browser test files of `package`, as paths under it, that name one of `members`
    or hold a text a `declared` change took out or put in, themselves or through a
    helper of their tests folder they import."""
    tests_dir = package.path / "tests"
    files = listing._python_files(tests_dir)
    texts = {path: _read_bytes(path) for path in files}
    words = [_word(word) for member in members for word in _member_words(member)]
    said = {text.encode() for one in declared for text in one.texts}
    sources = {path for path, data in texts.items()
               if any(word.search(data) for word in words) or any(text in data for text in said)}
    reached = listing._reading_files(package.path, files, sources, texts=texts)
    return [path.relative_to(package.path).as_posix() for path in files
            if listing._is_test_file(path) and check._BROWSER_MARK.search(texts[path])
            and path in reached]


def _word(word: str, *, ignore_case: bool = False) -> re.Pattern[bytes]:
    return re.compile(rb"\b" + re.escape(word.encode()) + rb"\b",
                      re.IGNORECASE if ignore_case else 0)


def _key(key: str) -> re.Pattern[bytes]:
    """A key named quoted or as an attribute."""
    word = re.escape(key.encode())
    return re.compile(rb"['\"]" + word + rb"['\"]|\." + word + rb"\b")


def _member_words(member: check.Package) -> Iterator[str]:
    yield member.dir
    yield member.dist
    for path in sorted((member.path / "src").glob(f"*/{ANNOUNCEMENT}")):
        yield path.parent.name


def _changes(member: str, old: str | None, new: str) -> Iterator[Declared]:
    olds = {} if old is None else _assignments(old)
    news = _assignments(new)
    if old is None or olds is None or news is None:
        for name in sorted((news or {}).keys() | (olds or {}).keys()):
            yield Declared(member, name, None)
        return
    for name in sorted(olds.keys() | news.keys()):
        if name not in olds or name not in news:
            if _has_words(olds.get(name)) or _has_words(news.get(name)):
                yield Declared(member, name, None, _texts(olds.get(name), news.get(name)))
            continue
        for key, texts in _changed_keys(olds[name], news[name], None):
            yield Declared(member, name, key, texts)


def _changed_keys(old: object, new: object, key: str | None
                  ) -> Iterator[tuple[str | None, tuple[str, ...]]]:
    """The keys under which `old` and `new` differ in words: a changed or added value's
    nearest string key, None for a whole table added, removed or changed in shape. A
    change that holds no text (a number, a flag) is no change of words."""
    if old == new:
        return
    if isinstance(old, dict) and isinstance(new, dict):
        for one in sorted(old.keys() | new.keys(), key=repr):
            if one in old and one in new:
                yield from _changed_keys(old[one], new[one],
                                         one if isinstance(one, str) else key)
            else:
                value = old[one] if one in old else new[one]
                if _has_words(value):
                    yield (one if isinstance(one, str) and not isinstance(value, dict)
                           else None), _texts(old.get(one), new.get(one))
        return
    if _has_words(old) or _has_words(new):
        yield key, _texts(old, new)


#: The fewest characters a changed text has to stand for itself in a test.
TEXT_CHARS = 6


def _texts(old: object, new: object) -> tuple[str, ...]:
    """The texts in one of `old` and `new` but not the other, of `TEXT_CHARS` or more."""
    olds, news = set(_strings(old)), set(_strings(new))
    return tuple(sorted(text for text in olds ^ news
                        if len(text) >= TEXT_CHARS and not isinstance(text, _Syntax)))


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for one in (*value.keys(), *value.values()):
            yield from _strings(one)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for one in value:
            yield from _strings(one)


def _has_words(value: object) -> bool:
    """Whether a declared value holds text: a string, in it or as it. A value that isn't
    a literal (held as its syntax) is taken to."""
    if isinstance(value, str):
        return True
    if isinstance(value, dict):
        return any(_has_words(one) for one in (*value.keys(), *value.values()))
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_has_words(one) for one in value)
    return isinstance(value, _Syntax)


class _Syntax(str):
    """A declared value that isn't a literal, held as its syntax."""


def _assignments(text: str) -> dict[str, object] | None:
    """The announcement's top-level names and their values, a value read as a literal
    where it is one and as its syntax where not; None when the text doesn't parse."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    found: dict[str, object] = {}
    for node in tree.body:
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) and node.value
                   else [])
        for target in targets:
            if isinstance(target, ast.Name):
                try:
                    found[target.id] = ast.literal_eval(node.value)
                except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                    found[target.id] = _Syntax(ast.dump(node.value))
    return found


def _fed(text: str, package_name: str, rest: Sequence[str]) -> list[str]:
    """The announcement's top-level names that take their value from the file `rest`
    (its parts under the import package): a module it imports, or a file it names."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    file = "/".join(rest)
    module = ".".join(rest).removesuffix(".py").removesuffix(".__init__")
    imported: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            name = (node.module or "") if node.level else (
                (node.module or "").removeprefix(package_name + "."))
            if (node.level or (node.module or "").startswith(package_name + ".")) and (
                    name == module or any(f"{name}.{alias.name}".lstrip(".") == module
                                          for alias in node.names)):
                imported.update(alias.asname or alias.name for alias in node.names)
    found = []
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)) or node.value is None:
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names = [target.id for target in targets if isinstance(target, ast.Name)]
        used = {one.id for one in ast.walk(node.value) if isinstance(one, ast.Name)}
        strings = {one.value for one in ast.walk(node.value)
                   if isinstance(one, ast.Constant) and isinstance(one.value, str)}
        if used & imported or file in strings:
            found.extend(names)
    return found


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def every(root: Path, packages: Sequence[check.Package], touched: Sequence[check.Package],
          changed: Sequence[str], *, base: str | None) -> tuple[readers.File, ...]:
    """The dependent files `readers.pick` finds and the files that draw a changed
    declaration (`pick`), one entry a file with every read that picked it, in the order of
    the packages, then of the files."""
    found: dict[tuple[str, str], set[readers.Reason]] = {}
    for one in (*readers.pick(root, packages, touched, changed),
                *pick(root, packages, touched, changed, base=base)):
        found.setdefault((one.package, one.file), set()).update(one.reads)
    order = {package.dir: index for index, package in enumerate(packages)}
    return tuple(readers.File(package, file, tuple(sorted(reasons)))
                 for (package, file), reasons in sorted(
                     found.items(), key=lambda item: (order.get(item[0][0], 0), item[0][1])))

"""Pick other packages' browser test files that draw what the change makes a page show.

A member's announcement (`src/<name>/module.py`) declares words that other packages'
pages draw: the `title`, `purpose` and `doc` of its `DAEMONS`, its `SUMMARY`. No
dependency ties such a page to the member, so `moxi_dev.readers` can't see them. Here a
change to a member's announcement, or to a file the announcement takes a value from (a
module it imports, a file it names beside it), is read as the declarations it changes:
each a top-level name and the key whose value changed in it (`DAEMONS` `title`), or no
key when the change can't be put on one. Only text with a space in it is words for a
person: a change of a name, a path, a command, a kind or a number is none. A package
draws a declaration when one of its shipped source files reads the core's declarations
(it names `moxi.modules` or `moxi.units`), names the declaration (`DAEMONS` or
`daemons`) and names the key, quoted or as an attribute. In such a package the test
files that hold a text the change took out or put in (`TEXT_CHARS` or longer), or, for
a change whose words can't be read, that name the changed member, themselves or through
a helper of their tests folder they import, are picked if they hold a browser test: a
plain test file is the dependents' pick's (`moxi_dev.readers`). A test that shows
another module's words holds those words.

A changed page, component or form is read as the names its sources define for others
to find (`page_names`): the custom elements' tags and the events a changed file of a
member's page sources (`web/src`) defines, spelled `moxi-<member>-...`, or, for a file
that defines none (a model, a view), those of the files of the page that import it, as
the tree and the fork commit hold them; and, for a change to the member's page server
(`PAGE_SERVERS`), the routes under `/m/<member>` its changed lines name, or its whole
route, `/m/<member>/`, when they name none. Every other package's browser test file that
names one of them, itself or through a helper of its tests folder it imports, is picked.

The tip of the base can hold such a reader test that this tree lacks, or holds as the
fork commit had it while the tip holds it changed: it came there after the branch left.
`behind` names each such file, read from the tip's commit: no test is run out of another
tree, and the way on is to merge the base and check again. Where the tip or the fork
can't be read here, it says why and names no file.
"""

from __future__ import annotations

import ast
import difflib
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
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
    pages = page_names(root, packages, changed, base=base)
    if not declared and not pages:
        return ()
    running = {package.dir for package in touched}
    by_name = {package.dir: package for package in packages}
    found: dict[tuple[str, str], set[readers.Reason]] = {}
    for package in packages:
        if package.dir in running or package.dist in {"moxi", check.CHECK_DIST}:
            continue
        drawn = [one for one in declared
                 if one.member != package.dir and draws(package, one)]
        if drawn:
            members = {one.member for one in drawn}
            for file in reading_files(package, [by_name[name] for name in sorted(members)],
                                      drawn):
                reasons = found.setdefault((package.dir, file), set())
                reasons.update(readers.Reason(one.member, f"words {one.said()}")
                               for one in drawn)
        names = {member: names for member, names in pages.items() if member != package.dir}
        for file, reasons in opening_files(package, names).items():
            found.setdefault((package.dir, file), set()).update(reasons)
    return tuple(readers.File(package, file, tuple(sorted(reasons)))
                 for (package, file), reasons in sorted(found.items()))


def opening_files(package: check.Package, names: Mapping[str, Iterable[str]]
                  ) -> dict[str, set[readers.Reason]]:
    """The browser test files of `package`, as paths under it, that name one of a
    member's page `names`, themselves or through a helper of their tests folder they
    import, each with the names that picked it (via `page <name>`)."""
    wanted = {name: member for member, some in names.items() for name in some}
    if not wanted:
        return {}
    patterns = {name: _page_name(name) for name in wanted}
    files = listing._python_files(package.path / "tests")
    texts = {path: _read_bytes(path) for path in files}
    named = {path: {name for name, pattern in patterns.items() if pattern.search(data)}
             for path, data in texts.items()}
    reached = listing._reading_files(package.path, files,
                                     {path for path, some in named.items() if some},
                                     texts=texts)
    found: dict[str, set[readers.Reason]] = {}
    for path in files:
        if (path in reached and listing._is_test_file(path)
                and check._BROWSER_MARK.search(texts[path])):
            found[path.relative_to(package.path).as_posix()] = {
                readers.Reason(wanted[name], f"page {name}")
                for source in reached[path] for name in named[source]}
    return found


def changed_declarations(root: Path, packages: Sequence[check.Package],
                         changed: Sequence[str], *, base: str | None) -> list[Declared]:
    """The declarations the changed paths change, read against the commit the branch
    left `base`; every declaration a file feeds, with no key, where that can't be read."""
    by_dir = {package.dir: package for package in packages}
    old = _OldTexts(root, base)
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
            found.update(_changes(package.dir, old.text(path), new))
        elif fed := _fed(new, parts[3], parts[4:]):
            before = old.text(path)
            texts = (() if before is None else
                     _texts(_quoted(before), _quoted(_read(root / path) or "")))
            # A file whose words can't be read is taken to change them; one that holds
            # words changes them only when a text with a space in it changed.
            if before is None or texts or path.endswith(".py"):
                found.update(Declared(package.dir, one, None, texts) for one in fed)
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
    """The browser test files of `package`, as paths under it, that hold a text a
    `declared` change took out or put in, or, for a change that holds no text it could
    read, name its member (one of `members`), themselves or through a helper of their
    tests folder they import."""
    tests_dir = package.path / "tests"
    files = listing._python_files(tests_dir)
    texts = {path: _read_bytes(path) for path in files}
    unread = {one.member for one in declared if not one.texts}
    words = [_word(word) for member in members if member.dir in unread
             for word in _member_words(member)]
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
                        if len(text) >= TEXT_CHARS and _is_prose(text)
                        and not isinstance(text, _Syntax)))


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
    """Whether a declared value holds words for a person: a string with a space in it,
    in it or as it (a name, a path, a command or a kind has none). A value that isn't a
    literal, held as its syntax, holds them when a string of it does."""
    if isinstance(value, _Syntax):
        return _SYNTAX_WORDS.search(value) is not None
    if isinstance(value, str):
        return _is_prose(value)
    if isinstance(value, dict):
        return any(_has_words(one) for one in (*value.keys(), *value.values()))
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_has_words(one) for one in value)
    return False


def _is_prose(text: str) -> bool:
    return len(text.split()) > 1


#: A string constant with a space in it, in an `ast.dump`.
_SYNTAX_WORDS = re.compile(r"""Constant\(value=(['"])[^'"]*\S\s+\S[^'"]*\1""")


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


#: A quoted string on one line.
_QUOTED = re.compile(r"""(['"])((?:(?!\1)[^\\\n]|\\.)*)\1""")


def _quoted(text: str) -> list[str]:
    """The quoted strings of a file the announcement takes a value from."""
    return [match[2] for match in _QUOTED.finditer(text)]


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


# A changed page, component or form.

#: A name a page file defines for others to find: a custom element's tag or an event it
#: sends, both spelled `moxi-<module>-...` by the module that owns them.
_OWN_NAME = re.compile(rb"""["'`](moxi-[a-z0-9]+(?:-[a-z0-9]+)+)["'`]""")
#: An import or re-export of another file of the same page.
_WEB_IMPORT = re.compile(rb"""(?:\bfrom|\bimport)\s*\(?\s*["'](\.{1,2}/[^"']+)["']""")
#: The page server's files: a change to one changes the module's route.
PAGE_SERVERS = ("page.py", "pagehandlers.py")


def page_names(root: Path, packages: Sequence[check.Package], changed: Sequence[str], *,
               base: str | None) -> dict[str, set[str]]:
    """The names each member's changed page files define, by member: the `moxi-<module>-`
    tags and events of a changed page source, or of the page files that import one that
    defines none, before and after the change, and the routes a change to its page
    server names (`_routes`)."""
    by_dir = {package.dir: package for package in packages}
    old = _OldTexts(root, base)
    found: dict[str, set[str]] = {}
    webs: dict[tuple[str, str], dict[Path, set[Path]]] = {}
    for name in changed:
        path = name.replace("\\", "/")
        parts = path.split("/")
        if len(parts) < 4 or parts[0] != "packages" or parts[1] not in by_dir:
            continue
        package = by_dir[parts[1]]
        prefix = f"moxi-{package.dir}-".encode()
        names = found.setdefault(package.dir, set())
        if len(parts) == 5 and parts[2] == "src" and parts[4] in PAGE_SERVERS:
            names.update(_routes(package.dir, old.text(path), _read(root / path) or ""))
            continue
        top = _web_top(parts)
        if top is None:
            continue
        web_dir = package.path / top
        if (package.dir, top) not in webs:
            webs[(package.dir, top)] = _importers(web_dir)
        file = root / path
        own = _own_names([_read_bytes(file), (old.text(path) or "").encode()], prefix)
        if not own:
            # A file that defines no name of its own (a model, a view) is shown by the
            # page files that import it.
            own = _own_names([_read_bytes(one)
                              for one in webs[(package.dir, top)].get(file, ())], prefix)
        names.update(own)
    return {member: names for member, names in found.items() if names}


#: A route a page server serves, quoted: `"/api/launch"`.
_ROUTE = re.compile(r"""["'](/[A-Za-z0-9_{}<>:.-]+(?:/[A-Za-z0-9_{}<>:.-]*)*)["']""")


def _routes(member: str, old: str | None, new: str) -> set[str]:
    """The routes under `/m/<member>` that the changed lines of a page server name; the
    module's whole route, `/m/<member>/`, when they name none or the old text can't be
    read."""
    if old is not None:
        changed = [line for line in difflib.unified_diff(old.splitlines(), new.splitlines(),
                                                          lineterm="", n=0)
                   if line[:1] in "+-" and not line.startswith(("+++", "---"))]
        found = {f"/m/{member}{match}" for line in changed for match in _ROUTE.findall(line)
                 if not match.startswith(f"/m/{member}/")}
        found.update(match for line in changed for match in _ROUTE.findall(line)
                     if match.startswith(f"/m/{member}/"))
        if found:
            return found
    return {f"/m/{member}/"}


def _own_names(texts: Iterable[bytes], prefix: bytes) -> set[str]:
    return {match.decode() for data in texts for match in _OWN_NAME.findall(data)
            if match.startswith(prefix)}


def _page_name(name: str) -> re.Pattern[bytes]:
    """A page name as a whole: `moxi-projects-add` is not in `moxi-projects-added`; a
    route (`/m/projects/`) begins every path under it."""
    after = b"" if name.endswith("/") else rb"(?![a-z0-9-])"
    return re.compile(rb"(?<![a-z0-9-])" + re.escape(name.encode()) + after)


def _web_top(parts: Sequence[str]) -> str | None:
    """The folder under the member that holds a page's sources, `web/src`, for a path's
    parts; None for any other path. The built files under `src/<name>/web` are made from
    them, and a built bundle holds every name of the page."""
    if len(parts) >= 5 and parts[2] == "web" and parts[3] == "src":
        return "web/src"
    return None


def _importers(web_dir: Path) -> dict[Path, set[Path]]:
    """Each file of a page's folder, and the files of the folder that import it."""
    files = sorted(path for path in web_dir.rglob("*")
                   if path.suffix in {".ts", ".js", ".mjs"} and path.is_file())
    imports: dict[Path, set[Path]] = {}
    for path in files:
        targets = set()
        for spec in _WEB_IMPORT.findall(_read_bytes(path)):
            target = (path.parent / spec.decode()).resolve()
            for one in (target, target.with_suffix(".ts"), target.with_suffix(".js")):
                if one in imports or one.is_file():
                    targets.add(one)
        imports[path.resolve()] = targets
    importers: dict[Path, set[Path]] = {path: set() for path in imports}
    for path, targets in imports.items():
        for target in targets:
            importers.setdefault(target, set()).add(path)
    return {path: importers.get(path.resolve(), set()) for path in files}


class _OldTexts:
    """The changed paths' text at the commit the branch left `base`."""

    def __init__(self, root: Path, base: str | None) -> None:
        self.root = root
        self.base = base or "main"
        self.fork: list[str | None] = []

    def text(self, path: str) -> str | None:
        if not self.fork:
            try:
                self.fork.append(check.fork_point(self.root, self.base))
            except check.CheckError:
                self.fork.append(None)
        if self.fork[0] is None:
            return None
        try:
            return check._git(self.root, "show", f"{self.fork[0]}:{path}")
        except check.CheckError:
            return ""


# A reader test that the tip of the branch's base holds and this tree lacks.

@dataclass(frozen=True)
class Behind:
    """A browser test file the tip of the base holds, that reads what the change changed,
    and that this tree lacks (`is_older` False) or holds as the fork commit had it while
    the tip holds it changed (`is_older` True)."""
    package: str
    file: str
    reads: tuple[readers.Reason, ...]
    is_older: bool

    def said(self, base: str) -> str:
        why = ", ".join(f"{reason.package} via {reason.via}" for reason in self.reads)
        how = "holds an older form of it" if self.is_older else "lacks it"
        return (f"moxi-dev check: {base} holds {self.package}/{self.file}, which reads "
                f"{why}, and this tree {how}; merge {base}, then check again")


def behind(root: Path, packages: Sequence[check.Package], touched: Sequence[check.Package],
           changed: Sequence[str], *, base: str | None, target: str | None = None
           ) -> tuple[tuple[Behind, ...], str | None]:
    """The browser test files of untouched packages that the tip of `target` (the tip of
    `base` when None) holds and this tree lacks or holds in an older form, and that name
    a member's changed page names (`page_names`) or show its changed declared words; and,
    when that tip or the fork commit can't be read here, why, with no file."""
    base_name = base or "main"
    tip_name = target or base_name
    declared = changed_declarations(root, packages, changed, base=base)
    pages = page_names(root, packages, changed, base=base)
    if not declared and not pages:
        return (), None
    try:
        tip = check.target_commit(root, tip_name)
        fork = check.fork_point(root, base_name) if tip is not None else None
    except check.CheckError as exc:
        return (), f"{tip_name} can't be read here ({exc})"
    if tip is None or fork is None:
        return (), f"{tip_name} names no commit here"
    running = {package.dir for package in touched} | {
        package.dir for package in packages if package.dist in {"moxi", check.CHECK_DIST}}
    at_tip, at_head, at_fork = (_blobs(root, rev) for rev in (tip, "HEAD", fork))
    by_name = {package.dir: package for package in packages}
    found = []
    for path, blob in sorted(at_tip.items()):
        parts = path.split("/")
        if (len(parts) < 4 or parts[1] in running or parts[1] not in by_name
                or parts[2] != "tests" or not listing._is_test_file(Path(path))
                or at_head.get(path) == blob or at_head.get(path) != at_fork.get(path)):
            continue
        try:
            data = check._git(root, "cat-file", "blob", blob).encode()
        except check.CheckError:
            continue
        if not check._BROWSER_MARK.search(data):
            continue
        package = by_name[parts[1]]
        reasons = {readers.Reason(member, f"page {name}")
                   for member, names in pages.items() if member != package.dir
                   for name in names if _page_name(name).search(data)}
        for one in declared:
            if one.member != package.dir and draws(package, one) and (
                    any(_word(word).search(data) for word in _member_words(by_name[one.member]))
                    or any(text.encode() in data for text in one.texts)):
                reasons.add(readers.Reason(one.member, f"words {one.said()}"))
        if reasons:
            found.append(Behind(package.dir, "/".join(parts[2:]), tuple(sorted(reasons)),
                                is_older=path in at_head))
    return tuple(found), None


def _blobs(root: Path, rev: str) -> dict[str, str]:
    """Each Python file under `packages/` at `rev`, with its blob."""
    text = check._git(root, "ls-tree", "-r", rev, "--", "packages")
    found = {}
    for line in text.splitlines():
        meta, _, path = line.partition("\t")
        fields = meta.split()
        if len(fields) == 3 and fields[1] == "blob" and path.endswith(".py"):
            found[path] = fields[2]
    return found

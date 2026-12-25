"""Join pre-check parts handed to moxi-dev by its caller, and judge the line passes it
hands over.

This module keeps no record.  It parses JSON objects from a stream, selects the newest
object for each part at one commit and base, and answers whether lint and test shards
cover a package.  It also reads the list of line passes rounds hands in
`check.PASSED_ENV` and answers which picked packages stand on one (`standings`): the
one rule both the pre-check and the check's skip follow.  The durable record belongs to
the caller.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from moxi import git
from moxi.names import HARNESS

from . import check, gitcalls, listing


#: A tests part's `files` when it runs only its package's listing test files
#: (`moxi_dev.listing`); a part of the whole suite names none.
LISTING = "listing"


class PartsError(ValueError):
    """A handed part cannot be read; the message says why."""


def read(fh: TextIO) -> list[dict[str, Any]]:
    """Read one JSON object per non-empty line from `fh`."""
    found: list[dict[str, Any]] = []
    for number, line in enumerate(fh, 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PartsError(f"part line {number} is not JSON ({exc.msg})") from exc
        if not isinstance(entry, dict):
            raise PartsError(f"part line {number} is not an object")
        found.append(entry)
    return found


def at(entries: Iterable[Mapping[str, Any]], commit: str, base: str
       ) -> list[dict[str, Any]]:
    """The latest handed entry for each part at `commit` under `base`.

    Later objects supersede earlier ones with the same part key. Objects for another
    commit or base do not describe this pass and are ignored.
    """
    latest: dict[str, dict[str, Any]] = {}
    for raw in entries:
        if raw.get("commit") != commit or raw.get("base") != base:
            continue
        part = raw.get("part")
        entry = raw.get("entry", raw)
        if not isinstance(entry, Mapping):
            raise PartsError("a handed part's entry is not an object")
        if not isinstance(part, str):
            part = part_id(entry)
        if not part:
            raise PartsError("a handed part names no part")
        latest[part] = dict(entry)
    return list(latest.values())


def part_id(entry: Mapping[str, Any]) -> str | None:
    """The stable part id described by `entry`, or None when it describes none."""
    kind = entry.get("kind")
    if kind == "static" and isinstance(entry.get("step"), str):
        return f"static:{entry['step']}"
    if kind == "stamps":
        return "stamps"
    if kind == "lint":
        return "lint"
    if kind == "tests" and isinstance(entry.get("package"), str) \
            and isinstance(entry.get("shard"), str):
        if entry.get("files") == LISTING:
            return f"tests:{entry['package']}:{LISTING}:{entry['shard']}"
        return f"tests:{entry['package']}:{entry['shard']}"
    return None


def passed(entries: Iterable[Mapping[str, Any]], part: str) -> bool:
    """Whether the latest entry for `part` is an uncut pass."""
    latest = None
    for entry in entries:
        if part_id(entry) == part:
            latest = entry
    return bool(latest and latest.get("ok") is True and latest.get("cut") is not True)


def lint_passed(entries: Iterable[Mapping[str, Any]], packages: Sequence[str]) -> bool:
    """Whether one lint entry passed every package in `packages`."""
    latest: Mapping[str, Any] | None = None
    for entry in entries:
        if part_id(entry) == "lint":
            latest = entry
    if latest is None or latest.get("ok") is not True or latest.get("cut") is True:
        return False
    rows = latest.get("packages")
    if not isinstance(rows, list):
        return False
    by_name = {row.get("package"): row for row in rows if isinstance(row, Mapping)}
    return all(name in by_name and by_name[name].get("ok") is True for name in packages)


def tests_passed(entries: Iterable[Mapping[str, Any]], package: str, base: str, *,
                 files: str | None = None) -> bool:
    """Whether passing shards cover every residue for `package` under `base`: of its
    whole suite, or with `files` `LISTING` of its listing test files alone.

    Coverage is judged at the largest denominator seen. A coarser passing shard covers
    each finer residue congruent to it. Every covering shard must name how many tests it
    selected (possibly zero for a shard a split left empty) and must have run the
    package's browser tests, or state that it has none. At least one passing shard must
    have selected a test, unless a passing whole-package shard selected none because
    every test was held. Empty split shards can cover residues left empty by a split,
    but cannot make a package with tests outside those shards pass.
    """
    rows = [entry for entry in entries
            if entry.get("kind") == "tests" and entry.get("package") == package
            and entry.get("base") == base and entry.get("files") == files]
    if not rows:
        return False
    shards: list[tuple[int, int, Mapping[str, Any]]] = []
    for entry in rows:
        parsed = shard(entry.get("shard"))
        if parsed is not None:
            shards.append((*parsed, entry))
    if not shards:
        return False
    largest = max(n for _, n, _ in shards)
    for residue in range(largest):
        covering = [entry for k, n, entry in shards if residue % n == k - 1]
        if not any(_test_passed(entry) for entry in covering):
            return False
    return any(_test_passed(entry)
               and (entry["selected"] > 0 or (k, n) == (1, 1))
               for k, n, entry in shards)


def shard(value: object) -> tuple[int, int] | None:
    """A valid one-based power-of-two `k/n`, or None."""
    if not isinstance(value, str):
        return None
    try:
        k_text, n_text = value.split("/", 1)
        k, n = int(k_text), int(n_text)
    except ValueError:
        return None
    return (k, n) if n >= 1 and not n & (n - 1) and 1 <= k <= n else None


def _test_passed(entry: Mapping[str, Any]) -> bool:
    selected = entry.get("selected")
    return (entry.get("ok") is True and entry.get("cut") is not True
            and isinstance(selected, int) and not isinstance(selected, bool)
            and selected >= 0 and entry.get("browser") in ("ran", "none"))


# --- the line passes rounds hands over ---------------------------------------------------

#: What joins the list's entries.
LIST_SEP = ","
#: How rounds read the merges between a pass and the tip: `clean` when each is a merge of
#: the target git remakes with the same tree (or there is none), `hand` otherwise.
MERGES = ("clean", "hand")
#: How a package stands: on a pass at the tip itself, on one at an earlier commit with
#: nothing in its set changed since, or carried across clean merges of the target.
HOW = ("tip", "paths", "carried")

_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


class ListError(ValueError):
    """The list of line passes can't be read; the message says why."""


@dataclass(frozen=True)
class Passed:
    """One line pass rounds recorded: its commit, the merge-base its check ran under, and
    how rounds read the merges since."""

    commit: str
    base: str
    merges: str

    def text(self) -> str:
        return f"{self.commit}:{self.base}:{self.merges}"


@dataclass(frozen=True)
class Standing:
    """A package standing on a line pass: the pass, how it stands (`HOW`), the members
    of its set, and for a carried pass what the target's merged change reached."""

    package: str
    commit: str
    base: str
    how: str
    members: tuple[str, ...]
    main: tuple[str, ...] = ()

    def reason(self, tip: str) -> str:
        """Why the package stands, as the check and the pre-check print it."""
        at = self.commit[:12]
        if self.how == "tip":
            return (f"{self.package} stands: the check rounds recorded at this tip, "
                    f"{tip[:12]}, under the same settings passed it")
        count = len(self.members)
        if self.how == "paths":
            return (f"{self.package} stands: the check rounds recorded at {at} covered it, "  # noqa: MX7 -- a commit id
                    f"and neither {self.package}, its declared moxi dependencies ({count} "
                    f"package{'' if count == 1 else 's'}) nor any root file changed since")
        reached = ", ".join(self.main) or "nothing"
        return (f"{self.package} stands: the check rounds recorded at {at} covered it; the "  # noqa: MX7 -- a commit id
                f"build's own commits since changed nothing in its set, and main's merged "
                f"change reaches none of it ({reached})")


def parse_list(text: str) -> tuple[Passed, ...]:
    """The entries of a list as rounds writes it: `<commit>:<merge-base>:<merges>`
    joined by `LIST_SEP`, newest first; an empty text is no entry."""
    if not text.strip():
        return ()
    found = []
    for number, raw in enumerate(text.split(LIST_SEP), 1):
        raw = raw.strip()
        parts = raw.split(":")
        if (len(parts) != 3 or not all(_COMMIT.fullmatch(one) for one in parts[:2])
                or parts[2] not in MERGES):
            raise ListError(f"entry {number} of the list of line passes, {raw!r}, is not "
                            f"<commit>:<merge-base>:{'|'.join(MERGES)} with full commit "
                            f"ids")
        found.append(Passed(*parts))
    return tuple(found)


def list_text(entries: Sequence[Passed]) -> str:
    """The list as `parse_list` reads it."""
    return LIST_SEP.join(entry.text() for entry in entries)


def _pyproject(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads((path / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise check.CheckError(f"{path / 'pyproject.toml'} can't be read ({exc})") from exc


def _names(strings: Iterable[object], members: Iterable[str]) -> set[str]:
    known = set(members)
    return {name for name in (check.requirement_name(one) for one in strings
                              if isinstance(one, str)) if name in known}


def group_owners(packages: Sequence[check.Package]) -> dict[str, frozenset[str]]:
    """Each entry-point group a member registers into, with the members that own it, by
    folder: a group named `moxi.<x>` or `moxi.<x>.<rest>` is owned by the member whose
    `moxi.modules` entry is named `<x>`; any other group, and one named for no
    registered module, is owned by none. Read from the `pyproject.toml` files alone."""
    data = {package.dir: _pyproject(package.path) for package in packages}
    return _owners({name: one.get("project", {}).get("entry-points", {})
                    for name, one in data.items()})


def _owners(entry_points: Mapping[str, Mapping[str, Any]]) -> dict[str, frozenset[str]]:
    modules: dict[str, set[str]] = {}
    for name, groups in entry_points.items():
        for module in groups.get(f"{HARNESS}.modules", {}):
            modules.setdefault(module, set()).add(name)
    found = {}
    for groups in entry_points.values():
        for group in groups:
            parts = group.split(".")
            owners = (modules.get(parts[1], set())
                      if parts[0] == HARNESS and len(parts) >= 2 else set())
            found[group] = frozenset(owners)
    return found


def member_sets(packages: Sequence[check.Package]) -> dict[str, frozenset[str]]:
    """Each member's set, by folder under `packages/`, read from the members'
    `pyproject.toml` files alone (nothing is imported or scanned).

    Its first edges are what its own file declares (dependencies, every extra, its own
    dependency groups), the check's own distribution, and every other member that
    registers an entry point into a group it owns: a group named `moxi.<x>` or
    `moxi.<x>.<rest>` is owned by the member whose `moxi.modules` entry is named `<x>`.
    From the first edges the set follows dependencies and extras, never another member's
    groups or registrants. The member itself is not in its set."""
    data = {package.dist: _pyproject(package.path) for package in packages}
    by_dist = {package.dist: package for package in packages}
    deps: dict[str, set[str]] = {}
    groups: dict[str, set[str]] = {}
    entry_points: dict[str, Mapping[str, Any]] = {}
    for dist, one in data.items():
        project = one.get("project", {})
        strings = list(project.get("dependencies", []))
        for extra in project.get("optional-dependencies", {}).values():
            strings += extra
        deps[dist] = _names(strings, by_dist) - {dist}
        groups[dist] = _names([entry for group in one.get("dependency-groups", {}).values()
                               for entry in group], by_dist) - {dist}
        entry_points[dist] = project.get("entry-points", {})
    owners = _owners(entry_points)
    reverse: dict[str, set[str]] = {dist: set() for dist in data}
    for dist, names in entry_points.items():
        for group in names:
            for owner in owners[group] - {dist}:
                reverse[owner].add(dist)
    sets = {}
    for dist in data:
        found = deps[dist] | groups[dist] | reverse[dist]
        if check.CHECK_DIST in data:
            found.add(check.CHECK_DIST)
        queue = list(found)
        while queue:
            for one in deps[queue.pop()] - found:
                found.add(one)
                queue.append(one)
        sets[by_dist[dist].dir] = frozenset(by_dist[one].dir for one in found - {dist})
    return sets


def dirty(root: Path) -> bool:
    """Whether the worktree has changes, untracked files included, outside the check's
    own `.moxi-dev` folder."""
    rows = check._git(root, "status", "--porcelain", "--untracked-files=all", "-z"
                      ).split("\0")
    return any(row and not row[3:].replace("\\", "/").startswith(".moxi-dev/")
               for row in rows)


class _Reader:
    """The git reads `standings` makes, each made once, whatever git answered: a git that
    gave no answer isn't waited for again. One that failed is a `check.GitError`."""

    def __init__(self, root: Path, packages: Sequence[check.Package]) -> None:
        self.root = root
        self.packages = packages
        self.member_dirs = {package.dir: package.path.relative_to(root).as_posix()
                        for package in packages}
        self._answers: dict[tuple[str, ...], git.Answer] = {}

    def _read(self, *args: str, no: int = 0) -> git.Answer:
        """git's answer when it exited 0 or with `no`, the code it says no with."""
        if args not in self._answers:
            self._answers[args] = gitcalls.ask(self.root, *args)
        answer = self._answers[args]
        if answer.code not in (0, no):
            raise check.git_refusal(*args)(answer)
        return answer

    def diff(self, *revisions: str) -> list[str]:
        out = self._read("diff", "--name-only", "--no-renames", "-z", *revisions).text
        return [name for name in out.split("\0") if name]

    def ancestor(self, one: str, of: str) -> bool:
        return self._read("merge-base", "--is-ancestor", one, of, no=1).ok

    def own_commits(self, tip: str, since: str, base: str) -> list[str]:
        """The paths the build's own commits since `since` change, each non-merge commit
        read against its parent."""
        commits = self._read("rev-list", "--no-merges", tip, f"^{since}",  # noqa: MX7 -- since is a commit id
                             f"^{base}").text.split()
        paths: list[str] = []
        for commit in commits:
            paths += self.diff(f"{commit}^", commit)
        return paths

    def member_of(self, path: str) -> str | None:
        """The member `path` is under, by folder; None for a root file."""
        for name, member_dir in self.member_dirs.items():
            if path == member_dir or path.startswith(member_dir + "/"):
                return name
        return None


def _reaches(reader: _Reader, paths: Iterable[str], names: frozenset[str]) -> bool:
    """Whether any of `paths` is under a member in `names` or is a root file."""
    return any((member := reader.member_of(path)) is None or member in names
               for path in paths)


def _to_stderr(text: str) -> None:
    print(f"moxi-dev: {text}", file=sys.stderr, flush=True)


def standings(root: Path, tip: str, base: str, entries: Sequence[Passed],
              chosen: Sequence[check.Package], packages: Sequence[check.Package], *,
              src_listers: Iterable[str], say: Callable[[str], None] = _to_stderr
              ) -> dict[str, Standing]:
    """Which packages of `chosen` stand at `tip` (whose merge-base with the target is
    `base`), each on the first entry of `entries` that meets every rule, by folder.

    Nothing stands without a list or on a worktree with changes. A package stands on an
    entry `P:M:K` when the check at P, scoped under M, picked it, and either P is the tip
    and M its base (`tip`: it stands whole), or its src lists no installed modules
    (`src_listers`, `moxi_dev.listing`), P is an earlier commit of the build (an ancestor
    of the tip, not of its base), and since P nothing under the package, under a member of
    its set (`member_sets`) or at a root file changed (`paths`), or K is `clean`, M is an
    ancestor of the base, the build's own commits since P change none of those, and the
    dependents' pick of what the target's merge brought (`check.pick`) names neither the
    package nor a member of its set (`carried`).

    An entry that names a commit git can't read is passed over. Nothing stands on one git
    gave no answer about either, and `say` gets a line for the package with git's words."""
    if not entries or not chosen or dirty(root):
        return {}
    reader = _Reader(root, packages)
    sets = member_sets(packages)
    listers = set(src_listers)
    stood: dict[str, Standing] = {}
    for package in chosen:
        members = sets.get(package.dir, frozenset())
        unread: dict[str, check.GitError] = {}
        for entry in entries:
            try:
                found = _stands(reader, entry, package.dir, members, tip, base,
                                packages, listed=package.dir in listers)
            except check.CheckError as exc:
                # A commit git can't read, as after a rebase, is passed over.
                if isinstance(exc, check.GitError) and not exc.answer.answered:
                    unread[entry.commit[:12]] = exc
                continue
            if found is not None:
                stood[package.dir] = found
                break
        if unread:
            why = "; ".join(dict.fromkeys(str(exc) for exc in unread.values()))
            say(f"{package.dir}: git did not say whether it stands on the check rounds "
                f"recorded at {', '.join(unread)} ({why}), so "
                + ("it stands on another" if package.dir in stood else "its suite runs"))
    return stood


def _stands(reader: _Reader, entry: Passed, name: str, members: frozenset[str], tip: str,
            base: str, packages: Sequence[check.Package], *, listed: bool
            ) -> Standing | None:
    """How package `name` stands on `entry` at `tip`, or None (see `standings`)."""
    picked = {one.dir for one in check.pick(
        packages, reader.diff(entry.base, entry.commit), with_dependents=False)}
    if name not in picked:
        return None
    ordered = tuple(sorted(members))
    if entry.commit == tip and entry.base == base:
        return Standing(name, entry.commit, entry.base, "tip", ordered)
    if listed or entry.commit == tip:
        return None
    if not reader.ancestor(entry.commit, tip) or reader.ancestor(entry.commit, base):
        return None
    whole = members | {name}
    if not _reaches(reader, reader.diff(entry.commit, tip), whole):
        return Standing(name, entry.commit, entry.base, "paths", ordered)
    carried = _carried(reader, entry, tip, base, packages, whole)
    if carried is not None:
        return Standing(name, entry.commit, entry.base, "carried", ordered, carried)
    return None


def _carried(reader: _Reader, entry: Passed, tip: str, base: str,
             packages: Sequence[check.Package], whole: frozenset[str]
             ) -> tuple[str, ...] | None:
    """What the target's merged change reached, when the pass carries across it; None
    when it doesn't."""
    if entry.merges != "clean" or not reader.ancestor(entry.base, base):
        return None
    if _reaches(reader, reader.own_commits(tip, entry.commit, base), whole):
        return None
    merged = reader.diff(entry.base, base)
    reach = {one.dir for one in check.pick(packages, merged, with_dependents=True)}
    if reach & whole:
        return None
    roots = {path.split("/", 1)[0] for path in merged if reader.member_of(path) is None}
    return tuple(sorted(reach)) + tuple(sorted(roots))


def judge(root: Path, tip: str, base: str, given: Sequence[Passed],
          chosen: Sequence[check.Package], packages: Sequence[check.Package], *,
          say: Callable[[str], None] = _to_stderr
          ) -> tuple[dict[str, Standing], dict[str, tuple[str, ...]]]:
    """With a list, which picked packages stand (`standings`), the listing finder run
    over every package of the pick, and the listing test files each that stands on a
    pass at an earlier commit still runs; with none, neither. The check's skip and the
    pre-check both read it, so they owe the same."""
    if not given or not chosen:
        return {}, {}
    found = {package.dir: listing.read(package.path) for package in chosen}
    stands = standings(root, tip, base, given, chosen, packages,
                       src_listers=[name for name, one in found.items() if one.src],
                       say=say)
    files = {name: found[name].files for name, one in stands.items()
             if one.how != "tip" and found[name].files}
    return stands, files


__all__ = [
    "HOW",
    "LISTING",
    "LIST_SEP",
    "ListError",
    "MERGES",
    "Passed",
    "PartsError",
    "Standing",
    "at",
    "dirty",
    "group_owners",
    "judge",
    "lint_passed",
    "list_text",
    "member_sets",
    "parse_list",
    "part_id",
    "passed",
    "read",
    "shard",
    "standings",
    "tests_passed",
]

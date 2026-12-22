"""Release tags, the not-ready list and the tag gate.

A release tag is `<distribution>-v<version>`, such as `moxi-v0.1.7` or
`moxi-comms-v0.3.1`. It is read against the workspace members at the commit it names: the
distribution is the member whose name, plus `-v`, is the tag's longest matching prefix,
and the rest must be a version in its normalised spelling (`0.1.7`, never `0.1.07`). A tag
that names no member or no version is not a release tag.

A version is *published* when the package index has a file of it that isn't yanked, and
*released* when it is published and the repo has its release tag.

The release step and `moxi-dev check` read a release's files through the readers here,
so each reading has one owner: `read_changelog` (the `## Unreleased` headings, the
section under the first, the version headings above the newest dated one, and that
dated heading), `requirement_floor` (a requirement's floor, and whether it has a clause
other than `>=` and `<`), `release_commit` (the commit of a member's release tag at a
version among the repo's local tags; without one the version is not released here),
`why_not_ready` (check 4's reading, which check 4 calls) and `release_siblings` (the
siblings the release test installs, and which of them it builds from the tagged tree,
which check 5's notes and `moxi publishing ci notes` read too).

The repo's release settings sit in its root `pyproject.toml`, so the workflow reads the
same values the local gate does:

    [tool.moxi-publishing]
    not-ready = ["moxi", "moxi-cache"]   # never released from a commit that lists them
    ready = ["moxi-comms"]               # confirmed; optional, see below
    check-workflow = "ci.yml"            # the workflow file of the check job
    check-job = "linux"                  # the job that must pass on main at the commit
    full-jobs = ["other (windows-latest)", "secrets-windows"]   # and these, in that run
    excusable-systems = ["windows"]      # the systems a tag may excuse a failed job on

When the table holds `ready`, every member must be on exactly one of the two lists, so a
member added later is never ready by default: one on neither or on both counts as not
ready, and `moxi-dev check` refuses it. Without `ready`, only `not-ready` counts.

`excusable-systems` names the systems, from `linux`, `macos` and `windows`, on which a tag
may excuse a `full-jobs` job that did not pass. It defaults to none, so every `full-jobs`
job must pass. Check 3 reads it, and a value that is not a list of those names refuses.
`check-job` is never excusable, whatever the setting says.

`gate` decides whether a tag may release. `moxi publishing tag`, the push piece and
`moxi publishing ci gate` all call it; only where the main ref comes from differs. Its
seven checks, for a tag on commit C naming distribution D and version V:

1. shape: the tag is annotated and peels, through tag objects only, to C; its name is
   `D-vV` with V normalised; D is a member at C, and V is D's `project.version` at C;
2. CHANGELOG: D's CHANGELOG at C has `## V (YYYY-MM-DD)` as its first version heading,
   and no other heading names V;
3. main and green: C is on the first-parent line of the main ref, and GitHub has a run
   of `check-workflow`, from a push to the main branch, at C, in which `check-job`
   concluded `success` and so did every job named exactly as a `full-jobs` name. A
   `full-jobs` name with no such job, a job concluded any other way unless it is
   excused (below), a missing or empty `full-jobs`, or an `excusable-systems` that is not
   a list of systems refuses; a job still running refuses with "wait for it". A
   `full-jobs` job is excused when the tag's message ends with an `Excused: JOB (REASON)`
   line naming it exactly, it is not `check-job`, and its runner labels in the jobs list
   name exactly one system, one that `excusable-systems` names. A name with no job in
   the run and a job still running are never excused. The jobs read are the run's latest
   attempt (the jobs list's default), and each `full-jobs` job's conclusion goes in the
   verdict's notes, with the reason of each job excused;
4. ready: D is not on the not-ready list at C, and, where the table keeps a ready list,
   D is on that list;
5. siblings: each required dependency of D on another member admits at least one
   published version of it (an extra's are reported, not checked);
6. new: the package index has no file of D at V; or, given the build's files, every file
   it holds at V is one of them, byte for byte (a release that stopped halfway goes on,
   and publishing skips what the index has);
7. catalogue, for the core only: every entry of the core's catalogue at C has a released
   version or says `unreleased = true`.

Checks 3, 5, 6 and 7 read GitHub's API and the package index, each read bounded at ten
seconds; a read that fails refuses, naming it. GitHub is read with the token `gh auth
token` gives, where there is one, and only at api.github.com.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

#: The core's distribution name; its package holds the catalogue.
CORE = "moxi"
#: The catalogue's place in the core's directory.
CATALOGUE = "src/moxi/catalogue.toml"
CHANGELOG = "CHANGELOG.md"
#: What joins a distribution and a version in a release tag.
SEPARATOR = "-v"
#: The root `pyproject.toml`'s table of release settings, and its keys.
TABLE = "moxi-publishing"
NOT_READY = "not-ready"
READY = "ready"
CHECK_WORKFLOW = "check-workflow"
CHECK_JOB = "check-job"
FULL_JOBS = "full-jobs"
EXCUSABLE_SYSTEMS = "excusable-systems"
#: The systems `excusable-systems` may name, as a job's runner labels tell them.
SYSTEMS = ("linux", "macos", "windows")
#: A hosted runner's label prefix, and a self-hosted runner's label, for each system. A
#: label is read without regard to case.
HOSTED_LABELS = {"ubuntu-": "linux", "macos-": "macos", "windows-": "windows"}
SELF_HOSTED_LABELS = {"linux": "linux", "macos": "macos", "windows": "windows"}
#: What starts a line of a release tag's message that excuses a job: `Excused: JOB (REASON)`.
EXCUSED = "Excused: "
#: Where GitHub's API and the package index are read; tests point these at a fake.
GITHUB_API_ENV = "MOXI_PUBLISHING_GITHUB_API_URL"
PYPI_ENV = "MOXI_PUBLISHING_PYPI_URL"
GITHUB_API = "https://api.github.com"
PYPI = "https://pypi.org"
#: Each read's bound, and the most one answer may hold.
READ_TIMEOUT_S = 10.0
READ_CAP_BYTES = 16 * 1024 * 1024
#: The most runs or jobs asked for in one GitHub API answer.
GITHUB_PAGE_ITEMS = 50
#: The most pages read from one GitHub runs or jobs list.
GITHUB_PAGE_CAP_PAGES = 20
#: The gate's checks, by number.
CHECKS = {1: "shape", 2: "changelog", 3: "main and green", 4: "ready", 5: "siblings",
          6: "new", 7: "catalogue"}


class ReleaseError(Exception):
    """A release file or setting that can't be read, or a read of GitHub or the index that
    failed. Its text says which."""


# -- the scheme -----------------------------------------------------------------------------

def normalised(text: str) -> str | None:
    """`text` when it is a version in its normalised spelling, else None."""
    from packaging.version import InvalidVersion, Version

    try:
        return text if str(Version(text)) == text else None
    except InvalidVersion:
        return None


def tag_name(dist: str, version: str) -> str:
    """The release tag of `dist` at `version`."""
    return f"{dist}{SEPARATOR}{version}"


def parse_tag(name: str, dists) -> tuple[str, str] | None:
    """(distribution, version) that tag `name` (without `refs/tags/`) releases, read
    against the distribution names `dists`; None when it is no release tag."""
    best = None
    for dist in dists:
        if name.startswith(dist + SEPARATOR) and (best is None or len(dist) > len(best)):
            best = dist
    if best is None:
        return None
    version = normalised(name[len(best) + len(SEPARATOR):])
    return None if version is None else (best, version)


# -- CHANGELOG headings ---------------------------------------------------------------------

#: A heading whose text starts with a version, such as `## 0.1.4 (2026-11-08)` or
#: `## [0.1.4]`.
_VERSION_HEADING = re.compile(r"^(#{1,6})[ \t]+\[?v?(\d+(?:\.\d+)*[^\s\]()]*)")
_FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
_DATED = re.compile(r"^## (\S+) \((\d{4}-\d{2}-\d{2})\)[ \t]*$")
_HEADING = re.compile(r"^(#{1,6})[ \t]")


@dataclass(frozen=True)
class Heading:
    """A CHANGELOG heading that starts with a version."""

    version: str    # as the heading spells it
    line: str       # the whole line
    number: int     # its line number, from 1
    level: int      # how many `#` it has

    @property
    def date(self) -> str | None:
        """The date when the heading is `## V (YYYY-MM-DD)`, else None."""
        match = _DATED.match(self.line)
        return match.group(2) if match and match.group(1) == self.version else None


def version_headings(text: str):
    """Each heading of Markdown `text` that starts with a version, outside fenced code."""
    fence = False
    for number, line in enumerate(text.splitlines(), 1):
        if _FENCE.match(line):
            fence = not fence
            continue
        match = None if fence else _VERSION_HEADING.match(line)
        if match:
            yield Heading(match.group(2), line, number, len(match.group(1)))


def first_version_heading(text: str) -> Heading | None:
    """The first heading of `text` that starts with a version, or None."""
    return next(version_headings(text), None)


def same_version(a: str, b: str) -> bool:
    from packaging.version import InvalidVersion, Version

    try:
        return Version(a) == Version(b)
    except InvalidVersion:
        return False


def _body(lines: list[str], number: int, level: int) -> str:
    """The lines after line `number` (from 1) up to the next heading of `level` or
    above, outside fenced code, without blank lines at either end."""
    body = []
    fence = False
    for line in lines[number:]:
        if _FENCE.match(line):
            fence = not fence
        match = None if fence else _HEADING.match(line)
        if match and len(match.group(1)) <= level:
            break
        body.append(line)
    return "\n".join(body).strip("\n")


def changelog_section(text: str, version: str) -> str | None:
    """The body of the CHANGELOG section headed with `version`, up to the next heading of
    its level or above, without blank lines at either end; None when no heading names
    `version`."""
    for heading in version_headings(text):
        if same_version(heading.version, version):
            return _body(text.splitlines(), heading.number, heading.level)
    return None


@dataclass(frozen=True)
class Changelog:
    """What a CHANGELOG says of its unreleased lines and its versions, as
    `read_changelog` reads it."""

    unreleased: tuple[int, ...]     # the line number, from 1, of each `## Unreleased`
    section: str | None             # the body under the first, or None when there is none
    undated: tuple[Heading, ...]    # the version headings above the newest dated one
    newest: Heading | None          # the newest dated heading: the first `## V (date)`
    headings: tuple[Heading, ...]   # every version heading, in the file's order

    def dated(self, version: str) -> Heading | None:
        """The heading that dates `version`, anywhere in the file, or None."""
        return next((h for h in self.headings
                     if h.date is not None and same_version(h.version, version)), None)


def read_changelog(text: str) -> Changelog:
    """The CHANGELOG reader: from `text`, the line of each `## Unreleased` heading
    (spelled that way, outside fenced code), the body of the section under the first,
    the version headings above the newest dated heading (all of them when none is
    dated), and that newest dated heading. Headings below it are history."""
    from moxi_publishing.release import UNRELEASED

    lines = text.splitlines()
    unreleased = []
    fence = False
    for number, line in enumerate(lines, 1):
        if _FENCE.match(line):
            fence = not fence
        elif not fence and line.rstrip() == UNRELEASED:
            unreleased.append(number)
    headings = tuple(version_headings(text))
    newest = next((h for h in headings if h.date is not None), None)
    undated = tuple(h for h in headings if newest is None or h.number < newest.number)
    section = _body(lines, unreleased[0], 2) if unreleased else None
    return Changelog(tuple(unreleased), section, undated, newest, headings)


# -- a requirement's floor ------------------------------------------------------------------

#: The clauses whose version is a floor.
_FLOOR_OPERATORS = (">=", ">", "==", "~=")
#: The clauses a floor and a ceiling are plainly written with.
_PLAIN_OPERATORS = (">=", "<")


@dataclass(frozen=True)
class Floor:
    """A requirement's floor, as `requirement_floor` reads it."""

    version: str | None         # the highest version among the floor clauses, or None
    has_other_clause: bool      # whether a clause is other than `>=` and `<`

    def raises(self, earlier: Floor) -> bool:
        """Whether this floor is above `earlier`; no floor counts as the lowest."""
        from packaging.version import Version

        if self.version is None:
            return False
        return earlier.version is None or Version(self.version) > Version(earlier.version)


def requirement_floor(requirement) -> Floor:
    """The floor reader: the floor of `requirement`, a `packaging` requirement or its
    text. The floor is the highest version among its `>=`, `>`, `==` and `~=` clauses
    (`==0.2.*` gives 0.2), or None when it has none. Raises `ReleaseError` when the text
    can't be read."""
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.version import InvalidVersion, Version

    if not isinstance(requirement, Requirement):
        try:
            requirement = Requirement(requirement)
        except (InvalidRequirement, TypeError):
            raise ReleaseError(f"requirement {requirement!r} can't be read") from None
    best = None
    other = False
    for clause in requirement.specifier:
        other = other or clause.operator not in _PLAIN_OPERATORS
        if clause.operator not in _FLOOR_OPERATORS:
            continue
        text = clause.version.removesuffix(".*")
        try:
            if best is None or Version(text) > Version(best):
                best = text
        except InvalidVersion:
            raise ReleaseError(f"requirement {str(requirement)!r} can't be read") from None
    return Floor(best, has_other_clause=other)


# -- the workspace at a commit --------------------------------------------------------------

@dataclass(frozen=True)
class Member:
    path: str               # from the root, `.` for a repo whose root is its one package
    dist: str               # its project name, canonical
    version: str | None     # its `project.version`, as written
    project: dict           # its [project] table

    def file(self, name: str) -> str:
        import posixpath

        return posixpath.normpath(posixpath.join(self.path, name))


@dataclass
class Workspace:
    """The members and release settings of the repo at one commit."""

    commit: str
    members: dict[str, Member]          # by distribution
    table: dict = field(default_factory=dict)

    def _listed(self, key: str) -> set[str] | None:
        from packaging.utils import canonicalize_name

        if key not in self.table:
            return None
        listed = self.table[key]
        if not isinstance(listed, list) or not all(isinstance(x, str) for x in listed):
            raise ReleaseError(f"[tool.{TABLE}] {key} is not a list of names")
        return {canonicalize_name(x) for x in listed}

    def not_ready(self) -> set[str]:
        """The distributions on the not-ready list. Raises `ReleaseError`."""
        return self._listed(NOT_READY) or set()

    def unlisted(self) -> dict[str, str]:
        """{distribution: what is wrong} for each member on neither or both of the
        not-ready and ready lists. A repo that keeps no ready list names none, so there
        only the not-ready list counts. Raises `ReleaseError`."""
        ready = self._listed(READY)
        if ready is None:
            return {}
        not_ready = self.not_ready()
        found = {}
        for dist in sorted(self.members):
            if dist in ready and dist in not_ready:
                found[dist] = f"on both [tool.{TABLE}] {NOT_READY} and {READY}"
            elif dist not in ready and dist not in not_ready:
                found[dist] = f"on neither [tool.{TABLE}] {NOT_READY} nor {READY}"
        return found

    def full_jobs(self) -> list[str]:
        """The `full-jobs` names, in their order; empty when the key is missing or empty.
        Raises `ReleaseError` when it is not a list of names."""
        listed = self.table.get(FULL_JOBS, [])
        if not isinstance(listed, list) or not all(
                isinstance(x, str) and x.strip() for x in listed):
            raise ReleaseError(f"[tool.{TABLE}] {FULL_JOBS} is not a list of job names")
        return listed

    def excusable_systems(self) -> frozenset[str]:
        """The systems `excusable-systems` names; empty when the key is missing or empty.
        Raises `ReleaseError` when it is not a list of names from `SYSTEMS`."""
        listed = self.table.get(EXCUSABLE_SYSTEMS, [])
        if not isinstance(listed, list) or not all(
                isinstance(x, str) and x in SYSTEMS for x in listed):
            raise ReleaseError(f"[tool.{TABLE}] {EXCUSABLE_SYSTEMS} is not a list of "
                               f"systems from {', '.join(SYSTEMS)}: {listed!r}")
        return frozenset(listed)

    def setting(self, key: str) -> str | None:
        value = self.table.get(key)
        return value if isinstance(value, str) and value.strip() else None


def repo_git(root: str):
    """A git runner for the repo at `root`, as `content.read_objects` takes one. It reads
    with replace refs off, as the pieces do."""
    from moxi_repo.api import git

    from moxi_publishing.content import NO_REPLACE

    def run(*args, stdin_data=None, timeout_s=None):
        extra = {} if timeout_s is None else {"timeout_s": timeout_s}
        return git(root, NO_REPLACE, *args, stdin_data=stdin_data, binary=True, **extra)

    return run


def _toml(data: bytes | None, where: str) -> dict:
    import tomllib

    if data is None:
        raise ReleaseError(f"{where} is missing")
    try:
        return tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ReleaseError(f"{where} can't be read: {exc}") from None


def _table(data: dict, *keys: str) -> dict:
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else {}


def read_file(git, commit: str, path: str) -> bytes | None:
    """The file at `path` in `commit`, or None. Raises `ReleaseError`."""
    from moxi_publishing.content import ScanError, read_blobs

    spec = f"{commit}:{path}"
    try:
        return read_blobs(git, [spec])[spec]
    except ScanError as exc:
        raise ReleaseError(str(exc)) from None


def release_table(git, commit: str) -> dict:
    """The root `pyproject.toml`'s `[tool.moxi-publishing]` at `commit`, empty when the file
    has no such table. Raises `ReleaseError` when the file is missing or can't be read."""
    return _table(_toml(read_file(git, commit, "pyproject.toml"),
                        f"{commit[:12]}:pyproject.toml"), "tool", TABLE)


def workspace(git, commit: str) -> Workspace:
    """The workspace members and the release settings at `commit`. A root with no
    `[tool.uv.workspace]` is its own one member. Raises `ReleaseError`."""
    from moxi_publishing.content import ScanError, read_blobs

    def read(paths):
        specs = {p: f"{commit}:{p}" for p in paths}
        try:
            blobs = read_blobs(git, specs.values())
        except ScanError as exc:
            raise ReleaseError(str(exc)) from None
        return {p: blobs[spec] for p, spec in specs.items()}

    def dirs():
        done = git("ls-tree", "-r", "-d", "-z", "--name-only", commit)
        return [d.decode("utf-8", "surrogateescape") for d in done.stdout.split(b"\0") if d]

    return _workspace(read, dirs, commit, f"{commit[:12]}:")


def work_tree_workspace(root: str) -> Workspace:
    """The workspace members and release settings as the files in the work tree at
    `root` have them. Raises `ReleaseError`."""
    def read(paths):
        out = {}
        for path in paths:
            try:
                with open(os.path.join(root, path), "rb") as fh:
                    out[path] = fh.read()
            except FileNotFoundError:
                out[path] = None
            except OSError as exc:
                raise ReleaseError(f"{path} can't be read: {exc}") from None
        return out

    def dirs():
        found = []
        for top, subdirs, _files in os.walk(root):
            subdirs[:] = [d for d in subdirs if not d.startswith(".")]
            rel = os.path.relpath(top, root)
            if rel != ".":
                found.append(rel.replace(os.sep, "/"))
        return found

    return _workspace(read, dirs, "", "")


def _workspace(read, dirs, commit: str, label: str) -> Workspace:
    from fnmatch import fnmatchcase

    from packaging.utils import canonicalize_name

    root = _toml(read(["pyproject.toml"])["pyproject.toml"], f"{label}pyproject.toml")
    table = _table(root, "tool", TABLE)
    names = _table(root, "tool", "uv", "workspace").get("members")
    globbed = False
    if names is None:
        paths = ["."]
    elif not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ReleaseError("tool.uv.workspace.members is not a list of paths")
    else:
        paths = [n.strip("/") for n in names]
        globbed = any(ch in n for n in paths for ch in "*?[")
    if globbed:
        found = dirs()
        paths = [d for p in paths for d in (sorted(d for d in found if fnmatchcase(d, p))
                                            if any(ch in p for ch in "*?[") else [p])]
    files = {p: "pyproject.toml" if p == "." else p + "/pyproject.toml" for p in paths}
    blobs = read(files.values())
    members: dict[str, Member] = {}
    for path, file in files.items():
        if blobs[file] is None and globbed:
            continue  # a glob may match a directory that is no package
        project = _table(_toml(blobs[file], label + file), "project")
        dist = project.get("name")
        if not isinstance(dist, str):
            raise ReleaseError(f"{label}{file} names no project")
        version = project.get("version")
        members[canonicalize_name(dist)] = Member(
            path, canonicalize_name(dist), version if isinstance(version, str) else None,
            project)
    return Workspace(commit, members, table)


# -- GitHub and the package index -----------------------------------------------------------

def index_from_env() -> str | None:
    """The package index the environment names in place of pypi.org, or None."""
    return os.environ.get(PYPI_ENV) or None


class Web:
    """Reads JSON from GitHub's API and the package index's JSON API."""

    def __init__(self, *, github_api: str | None = None, pypi: str | None = None,
                 token: str | None = None, timeout_s: float = READ_TIMEOUT_S):
        self.github_api = (github_api or os.environ.get(GITHUB_API_ENV) or GITHUB_API
                           ).rstrip("/")
        self.pypi_url = (pypi or os.environ.get(PYPI_ENV) or PYPI).rstrip("/")
        self.token = token
        self.timeout_s = timeout_s

    def fetch(self, url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        """(status, body) of a GET. Raises `OSError` when nothing came back."""
        import urllib.error
        import urllib.request

        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as answer:
                return answer.status, answer.read(READ_CAP_BYTES + 1)
        except urllib.error.HTTPError as exc:
            return exc.code, b""

    def _json(self, url: str, headers: dict[str, str], what: str):
        import json

        try:
            status, body = self.fetch(url, headers)
        except (OSError, ValueError) as exc:
            raise ReleaseError(f"{what} can't be read: {exc}") from None
        if status == 404:
            return None
        if status != 200:
            raise ReleaseError(f"{what} can't be read: HTTP {status}")
        if len(body) > READ_CAP_BYTES:
            raise ReleaseError(f"{what} is larger than {READ_CAP_BYTES} bytes")
        try:
            return json.loads(body)
        except ValueError as exc:
            raise ReleaseError(f"{what} is not JSON: {exc}") from None

    def github(self, path: str, what: str):
        """GitHub's answer at `path` (from `/repos/...`), or None for a 404."""
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "moxi-publishing"}
        if self.token and self.github_api == GITHUB_API:
            headers["Authorization"] = f"Bearer {self.token}"
        return self._json(self.github_api + path, headers, what)

    def github_pages(self, path: str, field: str, what: str) -> list:
        """Every item under `field` in GitHub's paged answer at `path`.

        A short page or the first answer's `total_count` ends the read. A list beyond
        the fixed page cap, or any page that cannot be read, fails the whole read.
        """
        items = []
        separator = "&" if "?" in path else "?"
        page = 1
        page_cap = None
        total_count = None
        while page_cap is None or page <= page_cap:
            page_what = f"{what} page {page}"
            data = self.github(
                f"{path}{separator}per_page={GITHUB_PAGE_ITEMS}&page={page}", page_what)
            if data is None:
                raise ReleaseError(f"{page_what} can't be read: HTTP 404")
            if not isinstance(data, dict):
                raise ReleaseError(f"{page_what} is not an object")
            found = data.get(field)
            if not isinstance(found, list):
                raise ReleaseError(f"{page_what} has no {field} list")
            if total_count is None:
                total_count = data.get("total_count")
                if type(total_count) is not int or total_count < 0:
                    raise ReleaseError(f"{page_what} has no nonnegative total_count")
                page_cap = max(1, (total_count + GITHUB_PAGE_ITEMS - 1) // GITHUB_PAGE_ITEMS)
                if page_cap > GITHUB_PAGE_CAP_PAGES:
                    raise ReleaseError(
                        f"{page_what} reports more than "
                        f"{GITHUB_PAGE_CAP_PAGES * GITHUB_PAGE_ITEMS:,} items")
            items.extend(found)
            if len(found) < GITHUB_PAGE_ITEMS or len(items) >= total_count:
                break
            page += 1
        return items

    def pypi(self, path: str, what: str):
        """The index's JSON answer at `path` (from `/pypi/...`), or None for a 404."""
        return self._json(self.pypi_url + path, {"Accept": "application/json",
                                                 "User-Agent": "moxi-publishing"}, what)

    def published(self, dist: str) -> list[str]:
        """The versions of `dist` the index has a file of that isn't yanked."""
        data = self.pypi(f"/pypi/{dist}/json", f"the index's page of {dist}")
        if data is None:
            return []
        releases = data.get("releases") if isinstance(data, dict) else None
        if not isinstance(releases, dict):
            raise ReleaseError(f"the index's page of {dist} lists no releases")
        return [v for v, files in releases.items() if isinstance(files, list) and any(
            isinstance(f, dict) and not f.get("yanked") for f in files)]

    def tags(self, github: str, prefix: str) -> list[str]:
        """The repo's tag names that start with `prefix`."""
        data = self.github(f"/repos/{github}/git/matching-refs/tags/{prefix}",
                           f"{github}'s tags starting {prefix}")
        if data is None:
            return []
        if not isinstance(data, list):
            raise ReleaseError(f"{github}'s tags starting {prefix} are not a list")
        return [r["ref"].removeprefix("refs/tags/") for r in data
                if isinstance(r, dict) and isinstance(r.get("ref"), str)]


def gh_token() -> str | None:
    """The token `gh auth token` prints, or None when there is no `gh` or no sign-in."""
    import shutil
    import subprocess

    from moxi import proc

    if shutil.which("gh") is None:
        return None
    try:
        done = proc.run(["gh", "auth", "token"], timeout_s=READ_TIMEOUT_S)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    token = (done.stdout or b"").decode("utf-8", "replace").strip()
    return token if done.returncode == 0 and token else None


def default_web() -> Web:
    """GitHub and the index where the environment says, with `gh`'s token for GitHub."""
    github_api = os.environ.get(GITHUB_API_ENV) or GITHUB_API
    return Web(github_api=github_api,
               token=gh_token() if github_api.rstrip("/") == GITHUB_API else None)


# -- the gate -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Check:
    number: int
    passed: bool
    said: str

    def __str__(self) -> str:
        return (f"check {self.number} ({CHECKS[self.number]}): "
                f"{'ok' if self.passed else 'refused'}: {self.said}")


@dataclass
class Verdict:
    """What the gate found for one tag."""

    tag: str
    commit: str | None = None
    dist: str | None = None
    version: str | None = None
    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    excused: dict[str, str] = field(default_factory=dict)   # {job: reason} check 3 took

    @property
    def passed(self) -> bool:
        return len(self.checks) == len(CHECKS) and all(c.passed for c in self.checks)

    def refusals(self) -> list[str]:
        return [str(c) for c in self.checks if not c.passed]

    def lines(self) -> list[str]:
        return [str(c) for c in self.checks] + [f"note: {n}" for n in self.notes]


@dataclass
class Where:
    """Where the gate reads the main line and GitHub, which differs by caller."""

    main_ref: str               # the local ref whose first-parent line C must be on
    main_branch: str            # the branch GitHub's check run must come from
    github: str | None          # OWNER/REPO


def peel(git, obj: str) -> tuple[str | None, str]:
    """(the commit `obj` peels to through tag objects only, or None; why not)."""
    from moxi_publishing.content import ScanError, read_objects

    seen = set()
    first = True
    while obj not in seen:
        seen.add(obj)
        try:
            found = read_objects(git, [obj])[obj]
        except ScanError as exc:
            return None, str(exc)
        if found is None:
            return None, f"{obj[:12]} is not here"
        kind, data = found
        if kind == "commit":
            return (None, "it is a lightweight tag; a release tag is annotated") if first \
                else (obj, "")
        if kind != "tag":
            return None, f"it peels to a {kind}, not a commit"
        first = False
        head = data.split(b"\n\n", 1)[0].decode("utf-8", "surrogateescape")
        obj = next((line[7:].strip() for line in head.split("\n")
                    if line.startswith("object ")), "")
    return None, "its tag chain loops"


def resolve(git, rev: str) -> str | None:
    """The commit `rev` names, or None."""
    done = git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}")
    return done.stdout.decode("ascii").strip() if done.returncode == 0 else None


def release_commit(git, dist: str, version: str) -> str | None:
    """The release reader: the commit `dist`'s release tag at `version` names, when the
    repo's local tags hold that tag, annotated as `moxi publishing tag` makes it; else
    None, and `dist` is not released at `version` here, whatever its CHANGELOG dates.
    It reads git only, never the package index."""
    from packaging.utils import canonicalize_name
    from packaging.version import InvalidVersion, Version

    try:
        spelled = str(Version(version))
    except InvalidVersion:
        return None
    ref = f"refs/tags/{tag_name(canonicalize_name(dist), spelled)}"
    done = git("rev-parse", "--verify", "--quiet", "--end-of-options", ref)
    if done.returncode != 0:
        return None
    commit, _why = peel(git, done.stdout.decode("ascii").strip())
    return commit


#: The starts of the lines git takes to begin a signature appended to a tag's message.
_SIGNATURES = (b"-----BEGIN PGP SIGNATURE-----", b"-----BEGIN PGP MESSAGE-----",
               b"-----BEGIN SSH SIGNATURE-----", b"-----BEGIN SIGNED MESSAGE-----")


def without_signature(message: bytes) -> bytes:
    """Tag `message` up to the signature appended to it, cut where git cuts it: at the
    last line that starts as a signature does. Whole when no line does."""
    cut = len(message)
    at = 0
    while at < len(message):
        if message.startswith(_SIGNATURES, at):
            cut = at
        end = message.find(b"\n", at)
        at = len(message) if end < 0 else end + 1
    return message[:cut]


def tag_object_message(git, obj: str) -> str:
    """The message of tag object `obj`, without a signature appended to it; empty when
    `obj` is no tag object. Raises `ReleaseError` when it can't be read."""
    from moxi_publishing.content import ScanError, read_objects

    try:
        found = read_objects(git, [obj])[obj]
    except ScanError as exc:
        raise ReleaseError(str(exc)) from None
    if found is None or found[0] != "tag":
        return ""
    return without_signature(found[1].partition(b"\n\n")[2]).decode("utf-8", "replace")


def excused_line(job: str, reason: str) -> str:
    """The line of a release tag's message that excuses `job` for `reason`."""
    return f"{EXCUSED}{job} ({reason})"


def read_excuses(message: str, names) -> tuple[dict[str, str], list[str]]:
    """({job: reason} of the `Excused: JOB (REASON)` lines that end tag `message`, read
    against the job names `names`; the lines of that block that name none of them). The
    block is the run of such lines at the message's end, after any blank lines there; a
    line names the longest of `names` it starts with, followed by its reason in
    parentheses. A job excused twice keeps its first reason."""
    lines = message.split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    block = []
    while lines and lines[-1].startswith(EXCUSED):
        block.append(lines.pop().rstrip("\r"))
    found: dict[str, str] = {}
    stray = []
    for line in reversed(block):
        rest = line[len(EXCUSED):]
        job = max((n for n in names if rest.startswith(n + " (") and rest.endswith(")")
                   and len(rest) > len(n) + 3), key=len, default=None)
        if job is None:
            stray.append(line)
        else:
            found.setdefault(job, rest[len(job) + 2:-1])
    return found, stray


def runner_systems(job: dict) -> set[str]:
    """The systems a job's runner labels in GitHub's jobs list name: `linux`, `macos` or
    `windows` for a label that starts with a hosted runner's prefix (`ubuntu-`, `macos-`,
    `windows-`) or is a self-hosted runner's system label (`Linux`, `macOS`, `Windows`),
    each read without regard to case. Empty when the labels name none."""
    labels = job.get("labels")
    found = set()
    for label in labels if isinstance(labels, list) else []:
        if not isinstance(label, str):
            continue
        label = label.lower()
        found.update(system for prefix, system in HOSTED_LABELS.items()
                     if label.startswith(prefix))
        if label in SELF_HOSTED_LABELS:
            found.add(SELF_HOSTED_LABELS[label])
    return found


def gate(git, tag: str, *, where: Where, tag_object: str | None = None,
         commit: str | None = None, web: Web | None = None,
         artifact: str | None = None, files_checked_later: bool = False,
         excuses: dict[str, str] | None = None) -> Verdict:
    """The gate for release tag `tag`. With `tag_object` the tag exists and check 1 reads
    it, and check 3 the excuses its message ends with; without, the tag is about to be
    made at `commit`, with `excuses` ({job: reason}) in its message. `artifact` is a
    directory of the build's files, which check 6 compares with what the index holds;
    `files_checked_later` lets check 6 pass a version the index already holds files of,
    for a caller that runs the gate again with the files before publishing. A read that
    fails refuses its check."""
    verdict = Verdict(tag)
    message = None
    if tag_object is not None:
        commit, why = peel(git, tag_object)
        if commit is None:
            verdict.checks.append(Check(1, passed=False, said=f"{tag}: {why}"))
            return verdict
        try:
            message = tag_object_message(git, tag_object)
        except ReleaseError as exc:
            verdict.checks.append(Check(1, passed=False, said=f"{tag}'s message can't be "
                                                              f"read: {exc}"))
            return verdict
    verdict.commit = commit
    try:
        ws = workspace(git, commit)
    except ReleaseError as exc:
        verdict.checks.append(Check(1, passed=False, said=f"the workspace at {commit[:12]} can't be "
                                              f"read: {exc}"))
        return verdict
    parsed = parse_tag(tag, ws.members)
    if parsed is None:
        verdict.checks.append(Check(1, passed=False, said=f"{tag} names no member and version at "
                                              f"{commit[:12]}"))
        return verdict
    dist, version = verdict.dist, verdict.version = parsed
    member = ws.members[dist]
    if member.version is None or not same_version(member.version, version):
        verdict.checks.append(Check(1, passed=False, said=f"{dist}'s project.version at {commit[:12]} "
                                              f"is {member.version}, not {version}"))
    else:
        verdict.checks.append(Check(1, passed=True, said=f"{tag} releases {dist} {version} from "
                                             f"{commit[:12]}"))
    web = web if web is not None else default_web()
    for number, run in ((2, _changelog), (3, _main), (4, _ready), (5, _siblings),
                        (6, _new), (7, _catalogue)):
        try:
            passed, said = run(git=git, ws=ws, member=member, version=version, where=where,
                               web=web, verdict=verdict, artifact=artifact,
                               later=files_checked_later, message=message,
                               excuses=excuses)
        except ReleaseError as exc:
            passed, said = False, str(exc)
        verdict.checks.append(Check(number, passed, said))
    return verdict


def excuses_taken(git, ws: Workspace, *, where: Where, web: Web,
                  message: str) -> dict[str, str]:
    """{job: reason} of the excuses tag `message` ends with that check 3 takes at
    `ws.commit` now: those of jobs whose latest attempt did not pass. An excuse of a job
    that passed is left out. Raises `ReleaseError` with check 3's refusal."""
    verdict = Verdict("")
    passed, said = _main(git=git, ws=ws, where=where, web=web, verdict=verdict,
                         message=message, excuses=None)
    if not passed:
        raise ReleaseError(said)
    return verdict.excused


def _changelog(*, git, ws, member, version, **_):
    path = member.file(CHANGELOG)
    data = read_file(git, ws.commit, path)
    if data is None:
        return False, f"{path} is missing"
    from moxi_publishing.release import UNRELEASED

    text = data.decode("utf-8", "replace")
    heading = first_version_heading(text)
    want = f"## {version} (YYYY-MM-DD)"
    if heading is None:
        return False, f"{path} has no version heading; head the release {want}"
    if not same_version(heading.version, version) or heading.date is None:
        # bump dates only a `## Unreleased` heading, so another shape is dated by hand.
        how = ("moxi publishing bump writes it" if any(
            line.rstrip() == UNRELEASED for line in text.splitlines())
            else f"date it by hand: {path} has no {UNRELEASED} heading for "
                 "moxi publishing bump to date")
        return False, (f"{path}'s first version heading is {heading.line.strip()!r}; it "
                       f"must be {want}, dated ({how})")
    # A merge can leave a version's heading twice; the notes would carry only the first.
    twice = [h.number for h in version_headings(text) if same_version(h.version, version)]
    if len(twice) > 1:
        return False, (f"{path} heads {version} on lines {', '.join(map(str, twice))}; "
                       "join them into one section, or the release notes carry only the "
                       "first")
    return True, f"{path} is headed {heading.line.strip()}"


def _main(*, git, ws, where, web, verdict, message, excuses, **_):
    done = git("rev-list", "--first-parent", where.main_ref, "--")
    if done.returncode != 0:
        return False, f"{where.main_ref} can't be read; fetch first"
    if ws.commit not in done.stdout.decode("ascii").split():
        return False, (f"{ws.commit[:12]} is not on {where.main_ref}'s first-parent line; "
                       "a release tag goes on a commit of main itself")
    workflow, job = ws.setting(CHECK_WORKFLOW), ws.setting(CHECK_JOB)
    for key, value in ((CHECK_WORKFLOW, workflow), (CHECK_JOB, job)):
        if value is None:
            return False, f"[tool.{TABLE}] has no {key}, so nothing says which check to wait for"
    full = ws.full_jobs()
    if not full:
        return False, (f"[tool.{TABLE}] has no {FULL_JOBS}, so nothing says which jobs "
                       f"beside {job} to wait for")
    excusable = ws.excusable_systems()  # a bad value refuses before GitHub is read
    if excuses is None:
        excuses, stray = read_excuses(message or "", full)
        verdict.notes.extend(f"{line!r} names no {FULL_JOBS} job, so it excuses nothing"
                             for line in stray)
    if not where.github:
        return False, "no GitHub repo is set (moxi-publishing.github); enable with --github"
    from urllib.parse import quote

    short = ws.commit[:12]
    runs = web.github_pages(
        f"/repos/{where.github}/actions/workflows/{quote(workflow)}/runs"
        f"?head_sha={ws.commit}&event=push&branch={quote(where.main_branch)}",
        "workflow_runs", f"{workflow}'s runs at {short}")
    first_refusal = None
    for run in runs:
        if not isinstance(run, dict) or run.get("head_sha") != ws.commit or run.get(
                "event") != "push" or run.get("head_branch") != where.main_branch:
            continue
        # The jobs list's default filter is `latest`: the jobs of the run's latest
        # attempt, so a re-run reads as its last attempt went.
        jobs = web.github_pages(f"/repos/{where.github}/actions/runs/{run.get('id')}/jobs",
                                "jobs", f"the jobs of run {run.get('id')}")
        jobs = [one for one in jobs if isinstance(one, dict)]
        if not any(isinstance(name := one.get("name"), str) and (
                name == job or name.startswith(job + " (")) and one.get(
                "conclusion") == "success" for one in jobs):
            continue
        notes, wrong, pending, taken = _full_jobs(
            jobs, full, workflow=workflow, short=short, check_job=job, excuses=excuses,
            excusable=excusable)
        if not wrong and not pending:
            verdict.notes.extend(notes)
            verdict.excused = taken
            how = f"passed, or {len(taken)} of them were excused," if taken else "passed"
            return True, (f"{short} is on {where.main_ref}, and {workflow}'s {job} and "
                          f"the {len(full)} jobs {FULL_JOBS} names {how} there on a push "
                          f"to {where.main_branch}")
        if first_refusal is None:
            said = f"{workflow}'s {job} passed on a push to {where.main_branch} at {short}, but "
            said += "; ".join(wrong + pending)
            if not wrong:
                said += "; wait for it"
            first_refusal = notes, said
    if first_refusal is not None:
        verdict.notes.extend(first_refusal[0])
        return False, first_refusal[1]
    return False, (f"{workflow}'s {job} has no successful run from a push to "
                   f"{where.main_branch} at {short}; wait for it, or push main")


def _full_jobs(jobs, full, *, workflow, short, check_job, excuses, excusable):
    """(a note per job matching a `full-jobs` name, what refuses, what is still running,
    {job: reason} of each excuse taken) for one run's `jobs`. A name matches a job of
    exactly that name; every match must have concluded `success`, or be excused: the tag
    names it in `excuses`, it is not `check_job`, and its runner labels name exactly one
    system, which `excusable` holds. A name with no job and a job still running are never
    excused."""
    notes, wrong, pending, taken = [], [], [], {}
    for name in full:
        matched = [one for one in jobs if one.get("name") == name]
        excused = name in excuses
        if not matched:
            wrong.append(f"no job is named {name!r}" + (
                "; a job missing from the run can't be excused, only a rerun runs it"
                if excused else ""))
            notes.append(f"{workflow}'s {name} at {short}: no such job")
        for one in matched:
            if one.get("status", "completed") != "completed":
                pending.append(f"{name} is {one.get('status')}")
                notes.append(f"{workflow}'s {name} at {short}: {one.get('status')}")
                continue
            conclusion = one.get("conclusion")
            note = f"{workflow}'s {name} at {short}: {conclusion}"
            why = "" if conclusion == "success" or not excused else _not_excusable(
                one, name, check_job=check_job, excusable=excusable)
            if conclusion == "success":
                pass
            elif not excused:
                wrong.append(f"{name} concluded {conclusion}")
            elif why:
                wrong.append(f"{name} concluded {conclusion}, and its excuse is refused: {why}")
            else:
                taken[name] = excuses[name]
                note += f", excused: {excuses[name]}"
            notes.append(note)
    return notes, wrong, pending, taken


def _not_excusable(job: dict, name: str, *, check_job: str, excusable) -> str:
    """Why job `job`, named `name`, can't be excused; empty when it can."""
    if name == check_job or name.startswith(check_job + " ("):
        return f"{CHECK_JOB} is never excusable"
    systems = runner_systems(job)
    labels = job.get("labels")
    shown = ", ".join(map(str, labels)) if isinstance(labels, list) and labels else "none"
    if not systems:
        return f"its runner labels ({shown}) name no system"
    if len(systems) > 1:
        return (f"its runner labels ({shown}) name more than one system "
                f"({', '.join(sorted(systems))})")
    system = next(iter(systems))
    if system not in excusable:
        named = ", ".join(sorted(excusable)) if excusable else "none"
        return f"it ran on {system}, and {EXCUSABLE_SYSTEMS} names {named}"
    return ""


def why_not_ready(ws: Workspace, dist: str) -> str | None:
    """The ready reader: check 4's refusal of `dist` in `ws`, in check 4's words, or None
    when check 4 passes it. `dist` is not ready when it is on the not-ready list, or,
    where the table keeps a ready list, on neither list or both. A workspace read from
    the work tree is named as such. Raises `ReleaseError` when a list can't be read."""
    from packaging.utils import canonicalize_name

    dist = canonicalize_name(dist)
    place = f"at {ws.commit[:12]}" if ws.commit else "in the work tree"
    wrong = ws.unlisted().get(dist)
    if wrong is not None:
        return (f"{dist} is {wrong} {place}, so it counts as not ready; put it on "
                f"{NOT_READY} until it is confirmed")
    if dist in ws.not_ready():
        return (f"{dist} is on [tool.{TABLE}] {NOT_READY} {place}; it leaves the list once "
                "confirmed")
    return None


def _ready(*, ws, member, **_):
    why = why_not_ready(ws, member.dist)
    if why is not None:
        return False, why
    return True, f"{member.dist} is not on the not-ready list"


def _member_requirements(ws, requirements):
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name

    out = []
    for text in requirements if isinstance(requirements, list) else []:
        try:
            req = Requirement(text)
        except (InvalidRequirement, TypeError):
            raise ReleaseError(f"requirement {text!r} can't be read") from None
        if canonicalize_name(req.name) in ws.members:
            out.append(req)
    return out


def admitted(req, published) -> list[str]:
    """The published versions `req`'s specifier admits, pre-releases included."""
    return list(req.specifier.filter(published, prereleases=True))


@dataclass
class FromTree:
    """A sibling the release test builds from the tagged tree, since the index has no
    version of it that the requirement admits."""

    dist: str
    version: str
    extras: set[str] = field(default_factory=set)   # the extras requirements name on it


@dataclass
class ReleaseSiblings:
    """What the release test of one member installs besides its wheel, as
    `release_siblings` reads it."""

    required: list = field(default_factory=list)    # `dependencies` on members, admitted
    missing: list[str] = field(default_factory=list)    # those no published version admits
    extras: list[str] = field(default_factory=list)     # the extras installed, sorted
    indexed: list = field(default_factory=list)     # their requirements the index serves
    own: set[str] = field(default_factory=set)      # the member's own extras they name
    tree: dict[str, FromTree] = field(default_factory=dict)  # built from the tagged tree
    taken: dict[str, list[str]] = field(default_factory=dict)  # extra: `name version`s
    left_out: dict[str, list[str]] = field(default_factory=dict)  # extra: what it lacks

    def lines(self) -> list[str]:
        """A line per extra, in name order: installed, with the siblings it takes from the
        tagged tree, or left out, with what no published version serves."""
        out = []
        for extra in sorted([*self.extras, *self.left_out]):
            if extra in self.left_out:
                out.append(f"extra {extra}: left out, no published "
                           + ", ".join(self.left_out[extra]))
            elif self.taken.get(extra):
                out.append(f"extra {extra}: installed, with {', '.join(self.taken[extra])} "
                           "from the tagged tree")
            else:
                out.append(f"extra {extra}: installed")
        return out


def _buildable(ws: Workspace, req, published: list[str]) -> bool:
    """Whether the release test builds `req`'s member from the tagged tree: the member
    is ready there, at a `project.version` that `req` admits and the index (`published`)
    lacks."""
    from packaging.version import InvalidVersion, Version

    member = ws.members[_canonical(req.name)]
    if why_not_ready(ws, member.dist) is not None:
        return False
    try:
        version = Version(member.version or "")
    except InvalidVersion:
        return False
    return (not any(same_version(v, str(version)) for v in published)
            and req.specifier.contains(version, prereleases=True))


def _canonical(name: str) -> str:
    from packaging.utils import canonicalize_name

    return canonicalize_name(name)


def _optional(member: Member) -> dict:
    groups = member.project.get("optional-dependencies", {})
    return groups if isinstance(groups, dict) else {}


def release_siblings(ws: Workspace, member: Member, version: str, web: Web
                     ) -> ReleaseSiblings:
    """The siblings the release test of `member` at `version` installs. A requirement in
    `dependencies` comes from the index; one no published version admits is `missing`.
    An extra is installed when each requirement it places on a member is served:

    - by the index, when a published version of the member admits it;
    - by `member`'s own wheel, when it names `member` at a version it admits; the extras
      it names on `member` are then served the same way;
    - from the tagged tree, when the member is ready there, at a `project.version` the
      index lacks and the requirement admits (`FromTree`). Each requirement that
      member places on another, in its `dependencies` and in the extras named on it, is
      then served the same way.

    Otherwise the extra is left out, and each requirement not served is named. The index
    is read once per member. Raises `ReleaseError` when it can't be read."""
    from packaging.version import Version

    published: dict[str, list[str]] = {}

    def index(name: str) -> list[str]:
        if name not in published:
            published[name] = web.published(name)
        return published[name]

    found = ReleaseSiblings()
    for req in _member_requirements(ws, member.project.get("dependencies", [])):
        name = _canonical(req.name)
        if admitted(req, index(name)):
            found.required.append(req)
        else:
            found.missing.append(f"{name}{req.specifier}")
    groups = _optional(member)
    for extra in sorted(groups):
        indexed, own, tree, lacking = [], set(), {}, []
        todo = [(req, "") for req in _member_requirements(ws, groups[extra])]
        while todo:
            req, via = todo.pop(0)
            name = _canonical(req.name)
            if name == member.dist:
                if not req.specifier.contains(Version(version), prereleases=True):
                    lacking.append(f"{name}{req.specifier}{via}")
                    continue
                new = sorted(set(req.extras) - own)
                own.update(new)
                todo += [(r, "") for r in _member_requirements(
                    ws, [text for e in new for text in groups.get(e, [])])]
            elif name in tree and not req.specifier.contains(Version(tree[name].version),
                                                              prereleases=True):
                lacking.append(f"{name}{req.specifier}{via}")
            elif name not in tree and admitted(req, index(name)):
                if not via:
                    indexed.append(req)
            elif name not in tree and not _buildable(ws, req, index(name)):
                lacking.append(f"{name}{req.specifier}{via}")
            else:  # its wheel built from the tree serves every requirement on it
                sibling = ws.members[name]
                first = name not in tree
                taken = tree.setdefault(name, FromTree(name, sibling.version or ""))
                new = sorted(set(req.extras) - taken.extras)
                taken.extras.update(new)
                theirs = _optional(sibling)
                texts = list(sibling.project.get("dependencies", [])) if first else []
                texts += [text for e in new for text in theirs.get(e, [])]
                todo += [(r, f", which {name} from the tagged tree requires")
                         for r in _member_requirements(ws, texts)]
        if lacking:
            found.left_out[extra] = lacking
            continue
        found.extras.append(extra)
        found.indexed += indexed
        found.own |= own
        found.taken[extra] = [f"{n} {tree[n].version}" for n in sorted(tree)]
        for name, taken in tree.items():
            found.tree.setdefault(name, FromTree(name, taken.version)).extras |= taken.extras
    found.tree = dict(sorted(found.tree.items()))
    return found


def _siblings(*, ws, member, version, web, verdict, **_):
    found = release_siblings(ws, member, version, web)
    for extra, lacking in sorted(found.left_out.items()):
        verdict.notes.append(f"extra {extra}: no published {', '.join(lacking)}; it is "
                             "left out of the release tests")
    for extra, taken in sorted(found.taken.items()):
        if taken:
            verdict.notes.append(f"extra {extra}: the release tests build "
                                 f"{', '.join(taken)} from the tagged tree")
    if found.missing:
        return False, ("no published version admits " + ", ".join(found.missing)
                       + "; release those first")
    seen = [_canonical(req.name) for req in found.required]
    return True, (f"every sibling {member.dist} requires has a published version it admits"
                  + (f" ({', '.join(seen)})" if seen else " (it requires none)"))


def file_hashes(artifact_dir: str) -> dict[str, str]:
    """{sha256: file name} of every file in `artifact_dir`."""
    import hashlib

    out = {}
    for name in sorted(os.listdir(artifact_dir)):
        path = os.path.join(artifact_dir, name)
        if os.path.isfile(path):
            digest = hashlib.sha256()
            with open(path, "rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    digest.update(block)
            out[digest.hexdigest()] = name
    return out


def _new(*, member, version, web, artifact, later, **_):
    data = web.pypi(f"/pypi/{member.dist}/{version}/json",
                    f"the index's page of {member.dist} {version}")
    if data is None:
        return True, f"the index has no file of {member.dist} {version}"
    files = data.get("urls") if isinstance(data, dict) else None
    if not isinstance(files, list):
        raise ReleaseError(f"the index's page of {member.dist} {version} lists no files")
    held = {(f.get("filename"), (f.get("digests") or {}).get("sha256"))
            for f in files if isinstance(f, dict)}
    if artifact is not None:
        ours = file_hashes(artifact)
        foreign = sorted(str(name) for name, digest in held if digest not in ours)
        if foreign:
            return False, (f"the index holds {', '.join(foreign)} of {member.dist} "
                           f"{version}, which this build didn't make; the version is used "
                           "up, so release the next one")
        return True, (f"the index holds {len(held)} of this build's {len(ours)} file(s) of "
                      f"{member.dist} {version}; publishing skips those")
    if later:
        return True, (f"the index holds {len(held)} file(s) of {member.dist} {version}; "
                      "they are compared with the build's files before publishing")
    return False, (f"the index already has {member.dist} {version}; the version is used "
                   "up, so release the next one")


def released(web: Web, github: str, dist: str, dists) -> list[str]:
    """The released versions of `dist`: published, with a release tag on GitHub."""
    tagged = set()
    for name in web.tags(github, tag_name(dist, "")):
        parsed = parse_tag(name, dists)
        if parsed is not None and parsed[0] == dist:
            tagged.add(parsed[1])
    return [v for v in web.published(dist) if normalised(v) in tagged or v in tagged]


def _catalogue(*, git, ws, member, where, web, **_):
    import tomllib

    if member.dist != CORE:
        return True, f"{member.dist} is not the core, which alone holds the catalogue"
    path = member.file(CATALOGUE)
    data = read_file(git, ws.commit, path)
    if data is None:
        return False, f"{path} is missing"
    try:
        rows = tomllib.loads(data.decode("utf-8")).get("module", [])
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ReleaseError(f"{path} can't be read: {exc}") from None
    if not where.github:
        return False, "no GitHub repo is set (moxi-publishing.github); enable with --github"
    unreleased = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("unreleased") is True:
            continue
        dist = str(row.get("distribution"))
        if not released(web, where.github, dist, ws.members):
            unreleased.append(dist)
    if unreleased:
        return False, (f"{path} lists {', '.join(unreleased)} with no released version; "
                       "mark each unreleased = true, or release it first")
    return True, f"every entry of {path} has a released version or is marked unreleased"


__all__ = [
    "CATALOGUE",
    "CHANGELOG",
    "CHECKS",
    "CHECK_JOB",
    "CHECK_WORKFLOW",
    "CORE",
    "Changelog",
    "Check",
    "EXCUSABLE_SYSTEMS",
    "EXCUSED",
    "Floor",
    "FromTree",
    "GITHUB_API_ENV",
    "HOSTED_LABELS",
    "Heading",
    "Member",
    "NOT_READY",
    "PYPI_ENV",
    "READY",
    "READ_TIMEOUT_S",
    "ReleaseError",
    "ReleaseSiblings",
    "SELF_HOSTED_LABELS",
    "SEPARATOR",
    "SYSTEMS",
    "TABLE",
    "Verdict",
    "Web",
    "Where",
    "Workspace",
    "admitted",
    "changelog_section",
    "default_web",
    "excused_line",
    "excuses_taken",
    "file_hashes",
    "first_version_heading",
    "gate",
    "gh_token",
    "index_from_env",
    "normalised",
    "parse_tag",
    "peel",
    "read_changelog",
    "read_excuses",
    "read_file",
    "release_commit",
    "release_siblings",
    "release_table",
    "released",
    "repo_git",
    "requirement_floor",
    "resolve",
    "runner_systems",
    "same_version",
    "tag_name",
    "tag_object_message",
    "version_headings",
    "why_not_ready",
    "without_signature",
    "work_tree_workspace",
    "workspace",
]

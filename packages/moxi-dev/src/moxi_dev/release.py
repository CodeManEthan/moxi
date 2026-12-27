"""The release step of `moxi-dev check`: what every package must hold before it is published.

It reads the root `pyproject.toml`'s workspace members and each member's own
`pyproject.toml`, whatever the change touched, and checks four things:

1. The catalogue, `catalogue.toml` in the core's package (the member named `moxi`),
   lists exactly the members that declare a `moxi.modules` entry point: one line for
   each, whose `name` is the entry point's name and whose `distribution` is the member's
   project name. A workspace without the core has no catalogue, so no member of it may
   declare a module.
2. Every requirement a member places on another member, in `dependencies` or in any
   extra, admits that member's `version`, so the packages as they stand in the tree can
   be installed together.
3. Each member declares `readme`, `license`, `requires-python`, `keywords`,
   `classifiers` that name the three systems the full CI run covers, and
   `[project.urls]`. A package that does not support all three may instead declare
   `[tool.moxi-dev.operating-system-classifier-exception]` with a one-line `reason` and
   a `pointer` to the work that will end the exception; the check prints every such
   package. Each member also has a `CHANGELOG.md` in the shape below, which its sdist's
   `only-include`, when it sets one, names; and its
   README links to nothing by a relative path, `](LICENSE)` included. PyPI shows
   the README as the project's page, where a relative link leads nowhere. A link to a
   heading of the same page (`#...`) is let through. A link to a file in the repository
   (`<Repository URL>/blob/<ref>/<path>`) names the member's own release tag at its
   current version as the ref, `<distribution>-v<version>`, so the page PyPI shows for a
   version links to the files of that version. moxi-publishing owns the tag scheme and
   the CHANGELOG heading reader, and this step takes both from it.
4. When the root's `[tool.moxi-publishing]` keeps a `ready` list, every member is on
   exactly one of it and `not-ready`, so a member added to the workspace is never ready
   until a commit says so. The reading is moxi-publishing's, the one its tag gate uses.

A CHANGELOG has one `## Unreleased` heading, above every version heading, where a build
writes its lines; the first version heading after it is dated, `## V (YYYY-MM-DD)`, and
the headings below that newest dated one are history, not read. `project.version` is the
newest dated version, or an undated one above it, which the next release takes.
moxi-publishing's CHANGELOG reader reads it.

Given the fork point of a change (`audit(root, fork=...)`, as `moxi-dev check` passes it
when it reads changed paths), the step also compares each member's `pyproject.toml` at
the fork with the work tree: outside a release no change alters a member's
`project.version` or raises its floor on another member, in `dependencies` or an extra
(moxi-publishing's workspace and floor readers). A member's release commit, the one that
dates its version in its CHANGELOG, is exempt, and so is a member new since the fork.
The release sets both (`moxi publishing bump`).

Given the target as well (`audit(root, fork=..., target=...)`, the commit at the tip the
change lands on: `moxi-dev check`'s `--target`, else its base), the step merges each
member's CHANGELOG as the landing will: the work tree's file into the target's, from the
fork's, by git's own merge with the driver the file's attributes name (`union` here). A
line the change adds that stands under a version heading the target's CHANGELOG dates is
refused: a release cut on the target since the fork would take it, and the union merge
leaves no conflict to say so. A line it corrects or removes there passes, and so does one
that could be either (`_added`). A release commit dates a heading the target hasn't, and a
member new on the target has nothing released there, so neither is refused. Where the
target or the fork can't be read, the merge has a conflict or the driver is not one of
git's own, the step says nothing of where lines land.

Each problem names the member, the field and the fix. `scan` returns them all.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from moxi_publishing import tags
from moxi_publishing.content import ScanError, read_blobs

from .prose import prose_lines

#: The core's distribution name; its package holds the catalogue.
CORE = "moxi"
#: The catalogue's place in the core's directory.
CATALOGUE = Path("src") / "moxi" / "catalogue.toml"
#: The entry point group a module announces itself in.
GROUP = "moxi.modules"
CHANGELOG = "CHANGELOG.md"
CLASSIFIER_EXCEPTION = "operating-system-classifier-exception"
CLASSIFIER_EXCEPTION_FIELD = f"tool.moxi-dev.{CLASSIFIER_EXCEPTION}"
#: The operating-system classifiers every package carries, matching the full CI run.
OPERATING_SYSTEM_CLASSIFIERS = (
    "Operating System :: POSIX :: Linux",
    "Operating System :: MacOS",
    "Operating System :: Microsoft :: Windows",
)


@dataclass(frozen=True)
class Problem:
    member: str     # the member's path from the root, as the root's `members` names it
    field: str      # the field or file at fault
    said: str       # what is wrong
    fix: str        # what to do about it

    def __str__(self) -> str:
        return f"{self.member}: {self.field}: {self.said}; {self.fix}"


@dataclass(frozen=True)
class ClassifierException:
    member: str
    reason: str
    pointer: str


@dataclass(frozen=True)
class _Member:
    name: str                 # as the root's `members` names it
    path: Path
    project: dict             # its [project] table, or {} when it has none
    dist: str | None          # its project name, canonical
    version: Version | None
    sdist_only: object        # its sdist's `only-include`, or None when it sets none
    classifier_exception: object


def scan(root: Path) -> list[Problem]:
    """Every problem the release step finds in the workspace at `root`."""
    problems, _ = audit(root)
    return problems


def audit(root: Path, *, fork: str | None = None, target: str | None = None,
          target_fork: str | None = None) -> tuple[list[Problem], list[ClassifierException]]:
    """Release problems and the valid operating-system classifier exceptions. Given
    `fork`, the commit a change left its base at, also each version changed and floor
    raised since then (`raise_problems`); given `target` too, the commit at the tip the
    change lands on, each CHANGELOG line that would land under a version the target
    released (`placement_problems`). `target_fork` is where the change left the target,
    when that isn't `fork`."""
    try:
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        names = data["tool"]["uv"]["workspace"]["members"]
    except (OSError, UnicodeDecodeError, KeyError, TypeError, tomllib.TOMLDecodeError) as exc:
        return ([Problem("pyproject.toml", "tool.uv.workspace.members",
                         f"the workspace's members can't be read ({exc})",
                         "name each package under [tool.uv.workspace] members")], [])
    problems: list[Problem] = []
    members = []
    for name in names:
        member = _read_member(root, name, problems)
        if member is not None:
            members.append(member)
    problems += catalogue_problems(root, members)
    problems += requirement_problems(members)
    exceptions = []
    for member in members:
        metadata, exception = _metadata(member)
        problems += metadata
        if exception is not None:
            exceptions.append(exception)
    problems += readiness_problems(root)
    if fork is not None:
        problems += raise_problems(root, fork)
        if target is not None:
            problems += placement_problems(root, target_fork or fork, target)
    return problems, exceptions


def readiness_problems(root: Path) -> list[Problem]:
    """Each member on neither or both of the not-ready and ready lists, where the root
    keeps a ready list."""
    where = f"[tool.{tags.TABLE}]"
    try:
        wrong = tags.work_tree_workspace(str(root)).unlisted()
    except tags.ReleaseError as exc:
        return [Problem("pyproject.toml", where, f"can't be read ({exc})",
                        f"make {tags.NOT_READY} and {tags.READY} lists of distribution names")]
    return [Problem("pyproject.toml", where, f"{dist} is {said}",
                    f"put {dist} on {tags.NOT_READY}, or on {tags.READY} once it is confirmed")
            for dist, said in wrong.items()]


def _read_member(root: Path, name: str, problems: list[Problem]) -> _Member | None:
    path = root / name
    try:
        data = tomllib.loads((path / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        problems.append(Problem(name, "pyproject.toml", f"can't be read ({exc})",
                                "give the member a readable pyproject.toml"))
        return None
    project = data.get("project")
    project = project if isinstance(project, dict) else {}
    sdist = _table(data, "tool", "hatch", "build", "targets", "sdist")
    sdist_only = sdist.get("only-include")
    classifier_exception = _table(data, "tool", "moxi-dev").get(CLASSIFIER_EXCEPTION)
    dist = project.get("name")
    if not isinstance(dist, str):
        problems.append(Problem(name, "project.name", "missing",
                                "name the project in its [project] table"))
    version = None
    raw = project.get("version")
    if not isinstance(raw, str):
        problems.append(Problem(name, "project.version", "missing",
                                "give the project a static version, as every package "
                                "here has"))
    else:
        try:
            version = Version(raw)
        except InvalidVersion:
            problems.append(Problem(name, "project.version", f"{raw!r} is not a version",
                                    "write a version such as 0.1.0"))
    return _Member(name, path, project,
                   canonicalize_name(dist) if isinstance(dist, str) else None, version,
                   sdist_only, classifier_exception)


def _table(data: dict, *keys: str) -> dict:
    """The table at `keys` in `data`, or {} when any step of the way isn't one."""
    for key in keys:
        data = data.get(key)
        if not isinstance(data, dict):
            return {}
    return data


# --- 1. the catalogue ---------------------------------------------------------------------

def _modules(member: _Member) -> list[str]:
    """The `moxi.modules` entry points the member declares, by name."""
    points = member.project.get("entry-points", {})
    group = points.get(GROUP, {}) if isinstance(points, dict) else {}
    return list(group) if isinstance(group, dict) else []


def _requires_line(project: dict) -> str:
    """The catalogue's `requires` for a package: the Moxi modules its `[project]
    dependencies` name, sorted, as a TOML list; the core and moxi-dev left out."""
    found = set()
    for text in project.get("dependencies", []):
        try:
            name = canonicalize_name(Requirement(text).name)
        except (InvalidRequirement, TypeError):
            continue
        if name.startswith(f"{CORE}-") and name != f"{CORE}-dev":
            found.add(name.removeprefix(f"{CORE}-"))
    return "[" + ", ".join(f'"{n}"' for n in sorted(found)) + "]"


def catalogue_problems(root: Path, members: list[_Member]) -> list[Problem]:
    """The catalogue against the members that declare a `moxi.modules` entry point."""
    declared = {name: member for member in members for name in _modules(member)}
    core = next((m for m in members if m.dist == CORE), None)
    if core is None:
        return [Problem(member.name, f'project.entry-points."{GROUP}"',
                        f"declares the module {name}, but the workspace has no core "
                        f"({CORE}) whose catalogue could list it",
                        "add the core to the workspace's members")
                for name, member in declared.items()]
    where = f"{core.name}/{CATALOGUE.as_posix()}"
    try:
        data = tomllib.loads((core.path / CATALOGUE).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        return [Problem(core.name, CATALOGUE.as_posix(), f"can't be read ({exc})",
                        "restore the catalogue: an integer version and one [[module]] "
                        "line for each module package")]
    lines = data.get("module", [])
    lines = [line for line in lines if isinstance(line, dict)] if isinstance(lines, list) else []
    listed: dict[str, str | None] = {}
    for line in lines:
        name, dist = line.get("name"), line.get("distribution")
        if isinstance(name, str):
            listed[name] = canonicalize_name(dist) if isinstance(dist, str) else None
    problems = []
    for name, member in declared.items():
        if name not in listed:
            problems.append(Problem(
                member.name, f'project.entry-points."{GROUP}"',
                f"declares the module {name}, which the catalogue doesn't list",
                f'add a [[module]] line to {where} with name = "{name}", distribution = '
                f'"{member.project.get("name")}", a one-line summary and requires = '
                f"{_requires_line(member.project)}, and raise the catalogue's version"))
        elif listed[name] != member.dist:
            problems.append(Problem(
                core.name, CATALOGUE.as_posix(),
                f"lists {name} with distribution {listed[name]}, but {member.name} "
                f"declares it and is named {member.project.get('name')}",
                f'write distribution = "{member.project.get("name")}" on that line, and '
                f"raise the catalogue's version"))
    for name in listed:
        if name not in declared:
            problems.append(Problem(
                core.name, CATALOGUE.as_posix(),
                f"lists {name}, which no workspace member declares as a {GROUP} entry "
                f"point",
                f"remove the line and raise the catalogue's version, or add the module's "
                f"package to the workspace"))
    return problems


# --- 2. requirements between members --------------------------------------------------------

def _requirements(project: dict) -> list[tuple[str, str]]:
    """(field, requirement) for every requirement in `dependencies` and the extras."""
    out = [("project.dependencies", text) for text in project.get("dependencies", [])
           if isinstance(text, str)]
    extras = project.get("optional-dependencies", {})
    if isinstance(extras, dict):
        for extra, texts in extras.items():
            if isinstance(texts, list):
                out += [(f"project.optional-dependencies.{extra}", text) for text in texts
                        if isinstance(text, str)]
    return out


def requirement_problems(members: list[_Member]) -> list[Problem]:
    """Each requirement on a member that the member's own version doesn't satisfy."""
    versions = {m.dist: m for m in members if m.dist is not None}
    problems = []
    for member in members:
        for field, text in _requirements(member.project):
            try:
                requirement = Requirement(text)
            except InvalidRequirement as exc:
                problems.append(Problem(member.name, field, f"{text!r} can't be read ({exc})",
                                        "write it as a PEP 508 requirement"))
                continue
            other = versions.get(canonicalize_name(requirement.name))
            if other is None or other.version is None:
                continue
            if not requirement.specifier.contains(other.version, prereleases=True):
                problems.append(Problem(
                    member.name, field,
                    f"requires {text}, which {other.project.get('name')} {other.version} "
                    f"in this tree doesn't satisfy",
                    f"widen the range to admit {other.version}"))
    return problems


# --- 3. the metadata PyPI shows ---------------------------------------------------------------

_CODE_SPAN = re.compile(r"(`+).*?\1")
_LINKS = (
    re.compile(r"\]\(\s*<?([^)\s>]*)"),                          # [text](target), images too
    re.compile(r"^[ \t]{0,3}\[[^\]]+\]:[ \t]*<?([^\s>]+)"),      # [label]: target
    re.compile(r"""\b(?:href|src)[ \t]*=[ \t]*["']([^"']*)"""),  # <a href>, <img src>
)
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def links(text: str) -> list[tuple[int, str]]:
    """(line number, target) for each link in Markdown `text`, outside code."""
    found = []
    for number, line in prose_lines(text):
        line = _CODE_SPAN.sub("", line)
        for pattern in _LINKS:
            for match in pattern.finditer(line):
                if match.group(1):
                    found.append((number, match.group(1)))
    return found


def relative_links(text: str) -> list[tuple[int, str]]:
    """(line number, target) for each link in Markdown `text` that names its target by a
    relative path. Absolute URLs, `mailto:` and the like, and links to a heading of the
    same page (`#...`) are left out, as is anything in code."""
    return [(number, target) for number, target in links(text)
            if not _SCHEME.match(target) and not target.startswith("#")]


def _repository(member: _Member) -> str | None:
    urls = member.project.get("urls", {})
    repository = urls.get("Repository") if isinstance(urls, dict) else None
    return repository.rstrip("/") if isinstance(repository, str) else None


def _release_tag(member: _Member) -> str:
    """The member's release tag at its current version, or a description of one."""
    if member.dist is None or member.version is None:
        return "<distribution>-v<version>"
    return tags.tag_name(member.dist, str(member.version))


def _absolute(member: _Member, target: str) -> str:
    """The absolute URL a relative link to `target` should be, read from the member's
    Repository URL, or a description of one when it has none."""
    repository = _repository(member)
    if repository is None:
        return "an absolute URL"
    path = (Path(member.name) / target.split("#")[0]).as_posix()
    return f"{repository}/blob/{_release_tag(member)}/{path}"


def _blob_refs(member: _Member, readme_file: str, text: str) -> list[Problem]:
    """A link to a file in the repository whose ref is not the member's release tag."""
    repository = _repository(member)
    if repository is None:
        return []
    prefix, want = f"{repository}/blob/", _release_tag(member)
    problems = []
    for number, target in links(text):
        if not target.startswith(prefix):
            continue
        ref, _, rest = target[len(prefix):].partition("/")
        if ref != want:
            problems.append(Problem(
                member.name, f"{readme_file}:{number}",
                f"links to {target}, at {ref} rather than this version's release tag",
                f"link to {prefix}{want}/{rest} instead"))
    return problems


#: The site of the sdist's file list in a member's pyproject.toml.
SDIST_ONLY = "tool.hatch.build.targets.sdist.only-include"


def _read_classifier_exception(
        member: _Member) -> tuple[ClassifierException | None, list[Problem], bool]:
    """A member's valid exception, its problems, and whether it declared one."""
    raw = member.classifier_exception
    if raw is None:
        return None, [], False
    dist = member.project.get("name", member.name)
    if not isinstance(raw, dict):
        return None, [Problem(
            member.name, CLASSIFIER_EXCEPTION_FIELD, "is not a table",
            f"make it a table with a one-line reason and a pointer to the work that "
            f"ends {dist}'s exception")], True
    problems = []
    reason = raw.get("reason")
    if not isinstance(reason, str) or not reason.strip() or "\n" in reason:
        problems.append(Problem(
            member.name, f"{CLASSIFIER_EXCEPTION_FIELD}.reason",
            "missing or not a one-line string",
            f"write a one-line reason for {dist}'s operating-system classifier exception"))
    pointer = raw.get("pointer")
    if not isinstance(pointer, str) or not pointer.strip() or "\n" in pointer:
        problems.append(Problem(
            member.name, f"{CLASSIFIER_EXCEPTION_FIELD}.pointer",
            "missing or not a one-line string",
            f"write the URL, round or issue name for work that ends {dist}'s "
            "operating-system classifier exception"))
    if problems:
        return None, problems, True
    return ClassifierException(member.name, reason.strip(), pointer.strip()), [], True


def _metadata(member: _Member) -> tuple[list[Problem], ClassifierException | None]:
    """The member's readme, licence, Python floor, keywords, classifiers, URLs,
    classifier exception, CHANGELOG and README links."""
    project, name = member.project, member.name
    problems = []
    exception, exception_problems, exception_declared = _read_classifier_exception(member)
    problems += exception_problems
    readme = project.get("readme")
    if readme is None:
        problems.append(Problem(name, "project.readme", "missing",
                                'add readme = "README.md", which PyPI shows as the '
                                "project's page"))
    if not project.get("license"):
        problems.append(Problem(name, "project.license", "missing",
                                'add license = "MIT", the licence every package here '
                                "carries"))
    if not project.get("requires-python"):
        problems.append(Problem(name, "project.requires-python", "missing",
                                'add requires-python = ">=3.12", the oldest Python CI '
                                "runs"))
    if not project.get("keywords"):
        problems.append(Problem(name, "project.keywords", "missing",
                                "add keywords: the words someone would search PyPI for "
                                "to find the package"))
    classifiers = project.get("classifiers")
    if not classifiers:
        problems.append(Problem(name, "project.classifiers", "missing",
                                "add the base set the core declares (Development Status, "
                                "Intended Audience, the Python versions CI runs, the "
                                "three operating systems the full CI run covers) and "
                                "one Topic"))
    else:
        declared = {item for item in classifiers if isinstance(item, str)} \
            if isinstance(classifiers, list) else set()
        missing = [item for item in OPERATING_SYSTEM_CLASSIFIERS if item not in declared]
        if missing and not exception_declared:
            problems.append(Problem(
                name, "project.classifiers",
                "does not name every operating system the full CI run covers "
                f"(missing {' and '.join(missing)})",
                "add " + ", ".join(OPERATING_SYSTEM_CLASSIFIERS[:-1]) + " and "
                + OPERATING_SYSTEM_CLASSIFIERS[-1]))
    if not project.get("urls"):
        problems.append(Problem(name, "project.urls", "missing",
                                "add [project.urls] with Homepage, Repository and Issues"))
    problems += _changelog(member)
    problems += _sdist_changelog(member)
    readme_file = readme if isinstance(readme, str) else (
        readme.get("file") if isinstance(readme, dict) else None)
    if isinstance(readme_file, str):
        try:
            text = (member.path / readme_file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(Problem(name, "project.readme",
                                    f"names {readme_file}, which can't be read ({exc})",
                                    "write the README, or name the file that is"))
        else:
            for number, target in relative_links(text):
                problems.append(Problem(
                    name, f"{readme_file}:{number}",
                    f"links to {target} by a relative path, which leads nowhere on PyPI",
                    f"link to {_absolute(member, target)} instead"))
            problems += _blob_refs(member, readme_file, text)
    return problems, exception


def metadata_problems(member: _Member) -> list[Problem]:
    """The metadata problems for one member."""
    problems, _ = _metadata(member)
    return problems


def _sdist_changelog(member: _Member) -> list[Problem]:
    """An sdist that lists its paths must list the CHANGELOG, or it ships without one."""
    listed = member.sdist_only
    if not isinstance(listed, list):
        return []
    paths = {item.strip().lstrip("/").removeprefix("./")
             for item in listed if isinstance(item, str)}
    if CHANGELOG in paths:
        return []
    return [Problem(member.name, SDIST_ONLY, f"leaves out {CHANGELOG}",
                    f"add {CHANGELOG}, so the source distribution carries it")]


#: What a refusal says the release does, so a build leaves it alone.
_RELEASE_SETS = "the release names the version"


def _changelog(member: _Member) -> list[Problem]:
    """The member's CHANGELOG: its shape, and its version against the newest dated one."""
    from moxi_publishing.release import UNRELEASED

    version = member.version
    if version is None:
        return []
    try:
        text = (member.path / CHANGELOG).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return [Problem(member.name, CHANGELOG, "missing",
                        f"add one that opens with {UNRELEASED} and a line on what the "
                        f"package does")]
    log = tags.read_changelog(text)
    return _changelog_shape(member, log) + _version_against(member, version, log)


def _changelog_shape(member: _Member, log: tags.Changelog) -> list[Problem]:
    """One `## Unreleased` above every version heading, and no version heading between
    it and the newest dated one."""
    from moxi_publishing.release import UNRELEASED

    if not log.unreleased:
        return [Problem(
            member.name, CHANGELOG, f"has no {UNRELEASED} heading",
            f"add {UNRELEASED} above the first version heading, move under it the lines of "
            f"every version heading above the newest dated one, and remove those headings; "
            f"{_RELEASE_SETS}")]
    problems = []
    if len(log.unreleased) > 1:
        lines = ", ".join(str(number) for number in log.unreleased)
        problems.append(Problem(
            member.name, CHANGELOG, f"has {len(log.unreleased)} {UNRELEASED} headings "
            f"(lines {lines})",
            f"join them: move the lines under each later {UNRELEASED} up under the "
            f"first, and remove the later headings"))
    first = log.unreleased[0]
    above = [h for h in log.headings if h.number < first]
    if above:
        problems.append(Problem(
            member.name, CHANGELOG,
            f"its {UNRELEASED} (line {first}) is below the version heading {above[0].line}",
            f"move {UNRELEASED}, with its lines, above every version heading; then move "
            f"the lines of each undated version heading above the newest dated one under "
            f"it, and remove those headings"))
        return problems
    for heading in log.undated:
        dated = "the newest dated heading" if log.newest is not None else "any dated heading"
        problems.append(Problem(
            member.name, f"{CHANGELOG}:{heading.number}",
            f"{heading.line.strip()} is a version heading between {UNRELEASED} and "
            f"{dated}",
            f"move its lines under {UNRELEASED} and remove the heading; {_RELEASE_SETS}"))
    return problems


def _version_against(member: _Member, version: Version,
                     log: tags.Changelog) -> list[Problem]:
    """`version` is the newest dated version or an undated one above it."""
    if log.newest is None:
        return []
    try:
        newest = Version(log.newest.version)
    except InvalidVersion:
        return []
    if version >= newest:
        return []
    return [Problem(member.name, "project.version",
                    f"{version} is below the newest dated heading, {log.newest.version}",
                    "set it back to the version main has, and leave it to the release")]


# --- 5. no raise outside a release ------------------------------------------------------------

#: What a raise refusal says the release does.
_RELEASE_RAISES = "the release sets it (moxi publishing bump)"


def raise_problems(root: Path, fork: str) -> list[Problem]:
    """Each member whose `project.version` differs from `fork`'s, and each floor a
    member places on another member, in `dependencies` or an extra, that rose since
    `fork`. A member whose CHANGELOG dates its tree version, where the fork's didn't,
    is its release and is exempt; a member new since the fork is skipped. A work tree
    that can't be read is left to the rest of the step, which reports it."""
    git = tags.repo_git(str(root))
    try:
        here = tags.work_tree_workspace(str(root))
    except tags.ReleaseError:
        return []
    try:
        before = tags.workspace(git, fork)
    except tags.ReleaseError as exc:
        return [Problem("pyproject.toml", "tool.uv.workspace.members",
                        f"the workspace at the fork point {fork[:12]} can't be read ({exc})",
                        "check against a base whose workspace reads, with --base REV")]
    problems = []
    for dist, member in here.members.items():
        was = before.members.get(dist)
        if was is None or _releases(root, git, fork, member, was):
            continue
        if (isinstance(member.version, str) and isinstance(was.version, str)
                and member.version != was.version
                and not tags.same_version(member.version, was.version)):
            problems.append(Problem(
                member.path, "project.version",
                f"{was.version} at the fork, {member.version} here",
                f"a build leaves the version alone and {_RELEASE_RAISES}; set it back to "
                f"{was.version}"))
        problems += _floor_raises(member, was, here)
    return problems


def _releases(root: Path, git, fork: str, member: tags.Member, was: tags.Member) -> bool:
    """Whether the change is `member`'s release: its CHANGELOG here dates its version,
    and its CHANGELOG at `fork` doesn't."""
    if not isinstance(member.version, str):
        return False
    try:
        text = (root / member.file(CHANGELOG)).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    if tags.read_changelog(text).dated(member.version) is None:
        return False
    try:
        data = tags.read_file(git, fork, was.file(CHANGELOG))
        earlier = data.decode("utf-8") if data is not None else ""
    except (tags.ReleaseError, UnicodeDecodeError):
        earlier = ""
    return tags.read_changelog(earlier).dated(member.version) is None


def _floors(project: dict, members) -> dict[tuple[str, str, str], list[tuple[str, tags.Floor]]]:
    """{(field, member, marker): [(requirement, floor)]} for each readable requirement
    `project` places on a member of `members` other than itself."""
    own = project.get("name")
    own = canonicalize_name(own) if isinstance(own, str) else None
    found: dict[tuple[str, str, str], list[tuple[str, tags.Floor]]] = {}
    for field, text in _requirements(project):
        try:
            requirement = Requirement(text)
            floor = tags.requirement_floor(requirement)
        except (InvalidRequirement, tags.ReleaseError):
            continue
        name = canonicalize_name(requirement.name)
        if name == own or name not in members:
            continue
        key = (field, name, str(requirement.marker or ""))
        found.setdefault(key, []).append((text, floor))
    return found


def _floor_raises(member: tags.Member, was: tags.Member,
                  here: tags.Workspace) -> list[Problem]:
    earlier = _floors(was.project, here.members)
    problems = []
    for key, now in _floors(member.project, here.members).items():
        if key not in earlier:
            continue  # a new requirement is no raise
        field = key[0]
        before_text, before = max(earlier[key], key=lambda pair: _floor_order(pair[1]))
        for text, floor in now:
            if not floor.raises(before):
                continue
            problems.append(Problem(
                member.path, field,
                f"{before_text} at the fork, {text} here, which raises its floor from "
                f"{before.version or 'none'} to {floor.version}",
                f"a build leaves floors on other packages alone and {_RELEASE_RAISES}; "
                + (f"set the floor back to {before.version}" if before.version
                   else "remove the floor")))
    return problems


def _floor_order(floor: tags.Floor) -> tuple[int, Version]:
    """A sort key for floors, none the lowest."""
    if floor.version is None:
        return (0, Version("0"))
    return (1, Version(floor.version))


# --- 6. where a CHANGELOG's lines land ----------------------------------------------------------

#: The merge drivers built into git that `placement_problems` runs itself, by the
#: `git merge-file` option each takes.
_DRIVERS = {"text": (), "union": ("--union",)}
_HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_BULLET = re.compile(r"\s*(?:[-*+]|\d{1,9}[.)])\s")


def placement_problems(root: Path, fork: str, target: str) -> list[Problem]:
    """Each line a build adds to a member's CHANGELOG that stands under a version the
    target has released once the build is merged with it. The merge is git's, of the
    work-tree file into the target's (`target` as the current side, `fork` as the base),
    with the merge driver the file's attributes name; the build's lines are those the
    merged file has and the target's hasn't, of the ones it adds to the fork's file and
    not the ones it corrects there (`_added`). A released version is one the target's
    CHANGELOG dates. Says nothing where the target or the
    fork can't be read, the target has no CHANGELOG there, the merge has a conflict, or
    the driver is not one of git's own `text` and `union`."""
    git = tags.repo_git(str(root))
    for rev in (fork, target):
        if git("cat-file", "-e", f"{rev}^{{commit}}").returncode != 0:
            return []
    try:
        here = tags.work_tree_workspace(str(root))
    except tags.ReleaseError:
        return []
    files = {member.path: member.file(CHANGELOG) for member in here.members.values()}
    specs = [f"{rev}:{path}" for path in files.values() for rev in (fork, target)]
    try:
        blobs = read_blobs(git, specs)
    except (ScanError, tags.ReleaseError):
        return []
    drivers = _merge_drivers(git, list(files.values()))
    problems = []
    for member_path, path in sorted(files.items()):
        try:
            tree = _lf((root / path).read_bytes())
            at_fork = _lf(blobs[f"{fork}:{path}"] or b"")
            at_target = blobs[f"{target}:{path}"]
            at_target = None if at_target is None else _lf(at_target)
        except (OSError, UnicodeDecodeError):
            continue
        if at_target is None or tree == at_fork:
            continue
        driver = drivers.get(path)
        if driver is None:
            continue
        merged = _merge(git, driver, at_target, at_fork, tree)
        if merged is None:
            continue
        problems += _landed(member_path, target, at_target, merged,
                            _added(git, at_fork, tree), git)
    return problems


def _lf(data: bytes) -> str:
    """A CHANGELOG's text with LF line endings and a final newline, so that the merge and
    the diff see the same lines whatever endings each copy was written with."""
    text = data.decode("utf-8").replace("\r\n", "\n")
    return text if not text or text.endswith("\n") else text + "\n"


def _merge_drivers(git, paths: list[str]) -> dict[str, tuple[str, ...]]:
    """{path: the `git merge-file` options of its merge driver} for each of `paths` whose
    driver is git's `text` or `union`, as its `merge` attribute (or `merge.default`, where
    the attribute is unspecified) names it and no `merge.<name>.driver` replaces it."""
    done = git("check-attr", "-z", "merge", "--", *paths)
    if done.returncode != 0:
        return {}
    fields = done.stdout.decode("utf-8", "surrogateescape").split("\0")
    default = git("config", "--get", "merge.default").stdout.decode().strip() or "text"
    own = {name for name in _DRIVERS
           if git("config", "--get", f"merge.{name}.driver").returncode == 0}
    found = {}
    for path, _attr, value in zip(fields[0::3], fields[1::3], fields[2::3], strict=False):
        name = {"set": "text", "unspecified": default}.get(value, value)
        if name in _DRIVERS and name not in own:
            found[path] = _DRIVERS[name]
    return found


def _merge(git, driver: tuple[str, ...], target: str, fork: str, tree: str) -> str | None:
    """The text git's merge makes of the work tree's `tree` into the target's `target`
    from the fork's `fork`, or None when it has a conflict or fails."""
    import tempfile

    with tempfile.TemporaryDirectory() as merge_dir:
        names = []
        for name, text in (("target", target), ("fork", fork), ("tree", tree)):
            path = Path(merge_dir) / name
            path.write_bytes(text.encode("utf-8"))
            names.append(str(path))
        done = git("merge-file", "-p", *driver, *names)
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8")


def _hunks(git, before: str, after: str) -> list[tuple[range, range]]:
    """The line numbers, from 1, each change from `before` to `after` takes out of
    `before` and puts into `after`."""
    import tempfile

    with tempfile.TemporaryDirectory() as diff_dir:
        old, new = Path(diff_dir) / "before", Path(diff_dir) / "after"
        old.write_bytes(before.encode("utf-8"))
        new.write_bytes(after.encode("utf-8"))
        done = git("diff", "--no-index", "--no-color", "--no-ext-diff", "--no-textconv",
                   "-U0", str(old), str(new))
    found = []
    for line in done.stdout.splitlines():
        match = _HUNK.match(line)
        if match:
            first, count, new_first, new_count = (
                1 if group is None else int(group) for group in match.groups())
            found.append((range(first, first + count),
                          range(new_first, new_first + new_count)))
    return found


def _added(git, fork: str, tree: str) -> set[str]:
    """The lines a build adds to a CHANGELOG, `fork` its text at the fork and `tree` the
    build's, without those it may only correct. A change that takes a line of text out
    where it puts some in corrects it, as does one that starts no entry (a bullet, or a
    paragraph after a blank line or a heading) and so goes on with one already there. A
    line it takes out elsewhere is moved. A line that is both added in one place and
    corrected or moved in another counts as corrected."""
    old, new = fork.splitlines(), tree.splitlines()
    added: set[str] = set()
    corrected: set[str] = set()
    for gone, put in _hunks(git, fork, tree):
        taken = {old[number - 1] for number in gone if old[number - 1].strip()}
        corrected |= taken
        lines = {new[number - 1] for number in put}
        if taken or not any(_starts_entry(new, number) for number in put):
            corrected |= lines
        else:
            added |= lines
    return added - corrected


def _starts_entry(lines: list[str], number: int) -> bool:
    """Whether line `number`, from 1, of a CHANGELOG starts an entry: a bullet, or text at
    the margin after a blank line, a heading or nothing."""
    line = lines[number - 1]
    if not line.strip():
        return False
    before = lines[number - 2].strip() if number > 1 else ""
    return bool(_BULLET.match(line)) or (
        not line[0].isspace() and (not before or before.startswith("#")))


def _landed(member: str, target: str, at_target: str, merged: str, added: set[str],
            git) -> list[Problem]:
    """Each line of `added` that `merged` puts into the target's CHANGELOG under a version
    the target's CHANGELOG dates."""
    from moxi_publishing.release import UNRELEASED

    released = tags.read_changelog(at_target)
    log = tags.read_changelog(merged)
    starts = sorted([(h.number, h) for h in log.headings]
                    + [(number, None) for number in log.unreleased], key=lambda pair: pair[0])
    lines = merged.splitlines()
    problems = []
    for number in (one for _, put in _hunks(git, at_target, merged) for one in put):
        if lines[number - 1] not in added:
            continue
        text = lines[number - 1].strip()
        above = [heading for start, heading in starts if start <= number]
        if not text or not above or above[-1] is None:
            continue
        heading = above[-1]
        if heading.number == number or released.dated(heading.version) is None:
            continue
        problems.append(Problem(
            member, CHANGELOG,
            f"the line {text!r} lands under {heading.line.strip()} once merged with the "
            f"target {target[:12]}, which released that version",
            f"the line belongs under {UNRELEASED} of the target: merge the target in and "
            f"move the line up under its {UNRELEASED}"))
    return problems

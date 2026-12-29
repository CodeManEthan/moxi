"""Releasing a package: `moxi publishing bump`, `tag` and the `ci` steps.

`bump` releases each package named, in edits it leaves unstaged for one commit: its
`[project] version`; its floors on the other members it requires; its CHANGELOG, whose
`## Unreleased` heading becomes the version's dated heading under a new empty
`## Unreleased`; each README link into the repository from the old release tag to the new
one; then `uv lock`. The version comes from the CHANGELOG: a version its newest dated
heading names is raised by `--part`, and an undated one (above that heading, or with
none) is released as it stands unless the raise is higher. Each floor in `dependencies`
rises to the sibling's version as the run leaves the tree; one in an extra does so only
when the sibling is in the run or released at that version. It refuses, writing nothing,
a run that leaves out a member its packages' `dependencies` need, directly or through
others, that has unreleased changes, naming the run that takes them along; a version
below the newest dated one; a package the tag gate's check 4 would refuse; a CHANGELOG
with no `## Unreleased`, more than one, or an empty one; a floor it would set on a
requirement written with a clause other than `>=` and `<`; a requirement whose ceiling
the new version would break; and a cycle in the `dependencies` of the packages named. It
prints the order to tag them in.

`tag` runs the tag gate (`moxi_publishing.tags.gate`) at a commit of main and makes the
package's annotated release tag only when every check passes; it pushes nothing. Each
`--excuse JOB=REASON` goes in the tag's message as an `Excused: JOB (REASON)` line after
the CHANGELOG section, and `tag` makes no tag when its gate run would not take every
excuse given. The `ci` steps are the release workflow's: `ci gate` runs the gate on a
pushed tag, and in GitHub Actions lists each job it excused in the step's summary; `ci
notes` prints the release's CHANGELOG section, then the jobs the tag's message excuses
that the gate takes, then the siblings the release test builds from the tagged tree,
cutting the section at an entry's end when the whole would be too long for a GitHub
Release; and
`ci siblings` tests the built package, from fresh venvs, against the sibling versions the
package index has, and against each ready sibling an extra names at a version the index
lacks, built from the tagged tree.
`workflows write` writes the two workflow files the release and the public scan run on.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from moxi_publishing.flag import Failure

#: The remote whose tracking refs hold main, unless `--remote` names another.
REMOTE = "origin"
#: The parts of a version `bump --part` may raise.
PARTS = ("patch", "minor", "major")
#: The CHANGELOG heading a build writes its lines under.
UNRELEASED = "## Unreleased"
#: How long `uv lock` may take.
LOCK_TIMEOUT_S = 300.0
#: The file GitHub Actions shows as a step's summary, which `ci gate` adds its excuses to.
STEP_SUMMARY_ENV = "GITHUB_STEP_SUMMARY"
#: The heading the excused jobs go under, in the step summary and the release notes.
EXCUSED_HEADING = "### Excused jobs"
#: The heading the siblings the release test builds from the tagged tree go under, in the
#: step summary and the release notes.
TREE_HEADING = "### Siblings tested from the tagged tree"
#: The longest text GitHub takes as a release's notes, in its characters.
NOTES_LIMIT_CHARS = 125_000
#: The room `ci notes` leaves below `NOTES_LIMIT_CHARS`, in the same measure.
NOTES_ROOM_CHARS = 5_000
#: The push piece's setting that names the main branch.
MAIN_KEY = "moxi-repo.piece.publishing/push.main"
GITHUB_KEY = "moxi-publishing.github"


@dataclass
class Result:
    """What a release command did: lines for stdout, and its exit code."""

    lines: list[str] = field(default_factory=list)
    code: int = 0


def main_branch(root: str) -> str:
    """The repo's main branch: the push piece's `main` setting, else publishing's
    `defaults.main`."""
    from moxi_publishing import flag, settings

    values = flag._git(root, "config", "--get-all", MAIN_KEY).stdout.split("\n")
    values = [v.strip() for v in values if v.strip()]
    return values[-1] if values else settings.load()[settings.MAIN]


def _github(root: str, given: str | None) -> str | None:
    from moxi_publishing import flag

    return given or flag.config_get(root, GITHUB_KEY)


# -- bump -----------------------------------------------------------------------------------

def next_version(version: str, part: str) -> str:
    """The version after `version` when `part` is raised; lower parts start again at 0."""
    from packaging.version import Version

    major, minor, micro = (list(Version(version).release) + [0, 0])[:3]
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{micro + 1}"


def _set_version(text: str, old: str, new: str) -> str | None:
    """`text` (a pyproject.toml) with `[project] version` set to `new`, or None when no
    such line holds `old`."""
    import re

    lines = text.split("\n")
    table = None
    for i, line in enumerate(lines):
        header = re.match(r"^\s*\[([^\[\]]+)\]\s*(#.*)?$", line)
        if header:
            table = header.group(1).strip()
            continue
        if table == "project":
            match = re.match(r'^(\s*version\s*=\s*)(["\'])([^"\']*)\2(.*)$', line)
            if match and match.group(3) == old:
                lines[i] = f"{match.group(1)}{match.group(2)}{new}{match.group(2)}{match.group(4)}"
                return "\n".join(lines)
    return None


def _date_changelog(text: str, number: int, version: str, date: str) -> str:
    """`text` with its `## Unreleased` heading on line `number` (from 1) become
    `## <version> (<date>)` under a new empty `## Unreleased`, line endings kept."""
    lines = text.splitlines(keepends=True)
    line = lines[number - 1]
    eol = line[len(line.rstrip("\r\n")):] or "\n"
    lines[number - 1] = f"{UNRELEASED}{eol}{eol}## {version} ({date})" + (
        eol if line.endswith(("\r", "\n")) else "")
    return "".join(lines)


def _release_version(version: str, newest: str | None,
                     part: str) -> tuple[str, bool] | None:
    """The version a release of a member at `version` takes, and whether `version` is
    dated: the newest dated version `newest` raised by `part` when `version` is it;
    otherwise (undated) the higher of `version` and `newest` raised, or `version` when
    nothing is dated. None when `version` is below `newest`. Raises `InvalidVersion`
    when `newest` is no version."""
    from packaging.version import Version

    if newest is None:
        return version, False
    raised = next_version(newest, part)
    if Version(version) == Version(newest):
        return raised, True
    if Version(version) < Version(newest):
        return None
    return (version if Version(version) >= Version(raised) else raised), False


def _place(member) -> str:
    """How a refusal names a member: its folder, or its name for a root member."""
    return member.dist if member.path == "." else member.path


def _tag_order(ws, plan: dict[str, str]) -> tuple[list[str], list[str]]:
    """The lines saying the order to tag the run `plan` ({dist: new version}) in, read
    over `dependencies` only, and the refusal of a cycle among them, if any."""
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name

    from moxi_publishing import tags

    needs: dict[str, list[str]] = {}
    for dist in plan:
        needs[dist] = []
        for text in ws.members[dist].project.get("dependencies") or []:
            try:
                name = canonicalize_name(Requirement(text).name)
            except (InvalidRequirement, TypeError):
                continue
            if name in plan and name != dist and name not in needs[dist]:
                needs[dist].append(name)
    cycle = _cycle(needs)
    if cycle:
        return [], [f"{' -> '.join(cycle)}: a cycle in dependencies; the tag gate's check 5 "
                    "holds each tag until the members it requires are on the index, so no "
                    "order can tag them"]
    order: list[str] = []
    while len(order) < len(plan):
        order.append(next(d for d in plan if d not in order
                          and all(n in order for n in needs[d])))
    lines = ["once this commit is on main, tag the run in this order:"]
    for dist in order:
        name = tags.tag_name(dist, _spelled(plan[dist]))
        if not needs[dist]:
            lines.append(f"  tag {name} and push it")
            continue
        waits = [f"{n} {_spelled(plan[n])}" for n in needs[dist]]
        said = waits[0] if len(waits) == 1 else f"{', '.join(waits[:-1])} and {waits[-1]}"
        lines.append(f"  when {said} {'is' if len(waits) == 1 else 'are'} on the index, "
                     f"tag {name} and push it")
    return lines, []


def _cycle(needs: dict[str, list[str]]) -> list[str]:
    """A cycle in the graph `needs`, as its members with the first repeated at the end;
    empty when there is none."""
    done: set[str] = set()
    for start in needs:
        if start in done:
            continue
        path = [start]
        stack = [(start, iter(needs[start]))]
        while stack:
            node, rest = stack[-1]
            nxt = next(rest, None)
            if nxt is None:
                stack.pop()
                path.pop()
                done.add(node)
            elif nxt in path:
                return path[path.index(nxt):] + [nxt]
            elif nxt not in done:
                stack.append((nxt, iter(needs[nxt])))
                path.append(nxt)
    return []


def _spelled(version: str) -> str:
    """`version` in its normalised spelling, as a release tag writes it."""
    from packaging.version import Version

    return str(Version(version))


def _sibling_requirements(ws, member, requirements) -> list:
    """The readable requirements among `requirements` that `member` places on another
    workspace member, as (its canonical name, the requirement, its text). One on
    `member` itself, or on a package that is no member, is left out."""
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name

    out = []
    for text in requirements if isinstance(requirements, list) else []:
        try:
            req = Requirement(text)
        except (InvalidRequirement, TypeError):
            continue
        name = canonicalize_name(req.name)
        if name in ws.members and name != member.dist:
            out.append((name, req, text))
    return out


def _member_paths(ws, member) -> list[str]:
    """The git pathspecs of `member`'s folder: its path in the workspace (the whole repo
    for a root member, less the workspace's `uv.lock`), less its top-level `tests` folder
    and every other member's folder inside it."""
    import posixpath

    base = posixpath.normpath(member.path)
    base = "" if base == "." else base
    specs = [f":(top,literal){base}" if base else ":(top)",
             f":(top,literal,exclude){posixpath.join(base, 'tests')}"]
    if not base:
        specs.append(":(top,literal,exclude)uv.lock")
    for other in ws.members.values():
        path = posixpath.normpath(other.path)
        if other.dist != member.dist and path != "." and (
                not base or path.startswith(base + "/")):
            specs.append(f":(top,literal,exclude){path}")
    return specs


def _unreleased_change(git, root: str, ws, dist: str) -> str | None:
    """Why the member `dist` has changes no release of it holds, or None when it is
    released and unchanged: the repo has its release tag at its `project.version`, its
    `## Unreleased` section has no line, and no file in its folder differs between the
    tag's commit and the work tree. Raises `Failure` when git can't compare them."""
    from moxi_publishing import tags

    member = ws.members[dist]
    version = member.version or ""
    commit = tags.release_commit(git, dist, version)
    text = _read(root, member.file(tags.CHANGELOG)) or ""
    read = tags.read_changelog(text)
    if commit is None:
        if read.dated(version) is not None:
            return f"its version {version} is dated but has no release tag here"
        return f"its version {version} is not released yet"
    if read.section:
        return f"its {UNRELEASED} section has lines"
    specs = _member_paths(ws, member)
    found: list[str] = []
    for args in (("diff", "--name-only", "-z", commit, "--"),
                 ("ls-files", "--others", "--exclude-standard", "-z", "--")):
        done = git(*args, *specs)
        if done.returncode != 0:
            err = (done.stderr or b"").decode("utf-8", "replace").strip()
            raise Failure(f"git {args[0]} can't compare {_place(member)} with its release "
                          f"tag: {err}", 1)
        found += [p.decode("utf-8", "surrogateescape")
                  for p in done.stdout.split(b"\0") if p]
    if not found:
        return None
    more = f" and {len(found) - 1} more" if len(found) > 1 else ""
    return (f"{found[0]}{more} changed since "
            f"{tags.tag_name(dist, _spelled(version))}")


def _closure_problems(git, root: str, ws, named: list[str], part: str) -> list[str]:
    """The refusal of a run that leaves out a member it needs: each member its members'
    `dependencies` name, directly or through others, that has unreleased changes, with
    the command naming them all; and each needed member the tag gate's check 4 would
    refuse. Empty when the run needs nothing more."""
    from moxi_publishing import tags

    needed: dict[str, tuple[str, str]] = {}   # {dist: (the member requiring it, why)}
    queue = list(named)
    while queue:
        member = ws.members[queue.pop(0)]
        for name, _req, _text in _sibling_requirements(
                ws, member, member.project.get("dependencies")):
            if name in named or name in needed:
                continue
            why = _unreleased_change(git, root, ws, name)
            if why is not None:
                needed[name] = (member.dist, why)
                queue.append(name)
    if not needed:
        return []
    lines = [f"{by} requires {dist}, which has unreleased changes: {why}"
             for dist, (by, why) in needed.items()]
    flag = "" if part == "patch" else f" --part {part}"
    lines.append(f"release them in one run: moxi publishing bump "
                 f"{' '.join(named + list(needed))}{flag}")
    for dist, (by, _why) in needed.items():
        member = ws.members[dist]
        text = _read(root, member.file(tags.CHANGELOG)) or ""
        if tags.release_commit(git, dist, member.version or "") is None and \
                tags.read_changelog(text).dated(member.version or "") is not None:
            lines.append(f"if {dist} {member.version} was released, fetch its tag (git fetch "
                         "--tags); if its release commit waits for its tag, tag it first")
        try:
            why = tags.why_not_ready(ws, dist)
        except tags.ReleaseError as exc:
            raise Failure(f"the release lists can't be read: {exc}", 1) from None
        if why is not None:
            lines.append(f"{why}; the tag gate's check 4 would refuse its tag, and {by} "
                         "requires it")
    return lines


@dataclass
class _Floors:
    """What setting one released member's floors comes to."""

    rewrites: dict[str, str] = field(default_factory=dict)  # {requirement as written: new}
    lines: list[str] = field(default_factory=list)          # each floor set
    notes: list[str] = field(default_factory=list)          # each extra floor that stays
    problems: list[str] = field(default_factory=list)


def _floors(git, ws, member, plan: dict[str, str], named: set[str]) -> _Floors:
    """The floors of the released `member` on the other members it requires, as the run
    `plan` ({dist: new version}) leaves the tree: in `dependencies`, each sibling's new
    version when it is in the run, else its `project.version`; in an extra, the same only
    when the sibling is in the run or released at that version, else the floor stays and
    a note says so. A ceiling is kept, and a requirement with no floor gains one. A
    requirement written with a clause other than `>=` and `<`, or as a URL, is refused,
    as is one whose ceiling the new floor breaks."""
    from packaging.requirements import Requirement
    from packaging.version import InvalidVersion, Version

    from moxi_publishing import tags

    out = _Floors()
    pyproject = member.file("pyproject.toml")
    groups = [("dependencies", member.project.get("dependencies"))]
    extras = member.project.get("optional-dependencies")
    groups += sorted((f"extra {k}", v) for k, v in extras.items()) \
        if isinstance(extras, dict) else []
    for where, reqs in groups:
        for name, req, text in _sibling_requirements(ws, member, reqs):
            if name in named and name not in plan:
                continue  # named, and refused on its own account
            sibling = ws.members[name]
            if name in plan:
                target = plan[name]
            elif where == "dependencies" or tags.release_commit(
                    git, name, sibling.version or "") is not None:
                target = sibling.version or ""
            else:
                target = None
            try:
                Version(target if target is not None else sibling.version or "")
            except InvalidVersion:
                out.problems.append(f"{sibling.file('pyproject.toml')}: project.version "
                                    f"{sibling.version!r} is no version to set "
                                    f"{member.dist}'s floor on {name} to")
                continue
            floor = tags.requirement_floor(req)
            if floor.version is not None and target is not None and \
                    Version(floor.version) == Version(target):
                continue
            if target is None:
                if floor.version is not None and Version(floor.version) == Version(
                        sibling.version or ""):
                    continue
                kept = next((str(c) for c in req.specifier
                             if c.operator in (">=", ">", "==", "~=")
                             and c.version.removesuffix(".*") == floor.version), None)
                stays = f"{name}'s floor stays {kept}" if kept else f"{name} keeps no floor"
                out.notes.append(f"{member.dist} {where}: {stays}; its version in the tree, "
                                 f"{sibling.version}, is neither released nor in this run "
                                 f"(add {name} to the run to raise it)")
                continue
            if req.url or floor.has_other_clause:
                how = "as a URL" if req.url else "with " + ", ".join(
                    sorted(c.operator for c in req.specifier
                           if c.operator not in (">=", "<")))
                out.problems.append(f"{pyproject}: {text!r} ({where}) is written {how}; bump "
                                    "sets the floor of a requirement written with >= and < "
                                    f"only: write it so, or set its floor to {target} by hand")
                continue
            new = _with_floor(req, text, target)
            if not Requirement(new).specifier.contains(target, prereleases=True):
                out.problems.append(f"{pyproject}: {text!r} would not admit {name} {target}; "
                                    "change it in the same commit")
                continue
            out.rewrites[text] = new
            out.lines.append(f"{member.dist} {where}: {text} -> {new}")
    return out


def _with_floor(req, text: str, floor: str) -> str:
    """`req`, written as `text` with `>=` and `<` only, with the floor `>=floor` first and
    then its ceilings, its extras kept and its marker kept as written."""
    import re

    extras = f"[{','.join(sorted(req.extras))}]" if req.extras else ""
    kept = sorted(str(c) for c in req.specifier if c.operator == "<")
    written = re.search(r"\s*;.*\Z", text, re.S) if req.marker else None
    marker = written.group(0) if written else ""
    return f"{req.name}{extras}{','.join([f'>={floor}'] + kept)}{marker}"


def _set_requirements(text: str, rewrites: dict[str, str]) -> str | None:
    """`text` (a pyproject.toml) with each requirement string `rewrites` names, in the
    `[project]` and `[project.optional-dependencies]` tables, replaced by its new text in
    the same quote style; None when the result doesn't read back as those requirements."""
    import json
    import re
    import tomllib

    strings = re.compile(
        r'''"(?:\\(?:["\\btnfr]|u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8})|[^"\\\r\n])*"'''
        r"|'[^'\r\n]*'"
    )

    def replace(match: re.Match) -> str:
        written = match.group(0)
        try:
            old = tomllib.loads(f"value = {written}")["value"]
        except tomllib.TOMLDecodeError:
            return written
        new = rewrites.get(old)
        if new is None:
            return written
        if written.startswith("'"):
            return f"'{new}'" if "'" not in new else written
        return json.dumps(new, ensure_ascii=False)

    lines = text.split("\n")
    table = None
    for i, line in enumerate(lines):
        header = re.match(r"^\s*\[([^\[\]]+)\]\s*(#.*)?$", line)
        if header:
            table = header.group(1).strip()
            continue
        if table not in ("project", "project.optional-dependencies"):
            continue
        lines[i] = strings.sub(replace, line)
    out = "\n".join(lines)
    try:
        project = tomllib.loads(out).get("project", {})
    except tomllib.TOMLDecodeError:
        return None
    reqs = list(project.get("dependencies") or [])
    for group in (project.get("optional-dependencies") or {}).values():
        reqs += group if isinstance(group, list) else []
    if any(old in reqs for old in rewrites) or not all(
            new in reqs for new in rewrites.values()):
        return None
    return out


def bump(path: str, packages, *, part: str = "patch", today: str | None = None,
         lock: bool = True) -> Result:
    """`moxi publishing bump PACKAGE... [--part patch|minor|major]` in the work tree at
    `path`. Raises `Failure`."""
    import datetime
    import os
    import shutil

    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name
    from packaging.version import InvalidVersion, Version

    from moxi import files
    from moxi_publishing import flag, tags

    if part not in PARTS:
        raise Failure(f"--part is one of {', '.join(PARTS)}", 2)
    root = flag.work_tree(path)
    try:
        ws = tags.work_tree_workspace(root)
    except tags.ReleaseError as exc:
        raise Failure(f"the workspace can't be read: {exc}", 1) from None
    git = tags.repo_git(root)
    date = today or datetime.date.today().isoformat()  # noqa: MX7 -- a date written to a file
    plan: dict[str, str] = {}
    seen: set[str] = set()
    named: list[str] = []
    notes: list[str] = []
    problems: list[str] = []
    edits: dict[str, bytes] = {}
    for package in packages:
        dist = canonicalize_name(package)
        member = ws.members.get(dist)
        if member is None:
            raise Failure(f"{package} is no workspace member", 2)
        if member.version is None:
            raise Failure(f"{member.file('pyproject.toml')} has no static version", 1)
        try:
            Version(member.version)
        except InvalidVersion:
            raise Failure(f"{member.file('pyproject.toml')}: project.version "
                          f"{member.version!r} is no version", 1) from None
        if dist in seen:
            continue
        seen.add(dist)
        named.append(dist)
        old = member.version
        changelog = member.file(tags.CHANGELOG)
        text = _read(root, changelog)
        read = tags.read_changelog(text or "")
        newest = read.newest.version if read.newest is not None else None
        try:
            released = _release_version(old, newest, part)
        except InvalidVersion:
            problems.append(f"{changelog}: the newest dated heading, "
                            f"{read.newest.line.strip()!r}, names no version")
            continue
        if released is None:
            problems.append(f"{_place(member)}: project.version {old} is below the newest "
                            f"dated heading, {newest}; set it back to the version main has, "
                            "and leave it to the release")
            continue
        new, dated = released
        plan[dist] = new
        try:
            why = tags.why_not_ready(ws, dist)
        except tags.ReleaseError as exc:
            raise Failure(f"the release lists can't be read: {exc}", 1) from None
        if why is not None:
            problems.append(f"{why}; the tag gate's check 4 would refuse its tag")
        if dated and tags.release_commit(git, dist, old) is None:
            notes.append(f"{dist}: {old} is dated but has no release tag here, so this run "
                         f"releases {new} and {old} stays untagged; if {old}'s release "
                         "commit is waiting for its tag, discard these edits and tag it "
                         f"first (moxi publishing tag {dist})")
        if len(read.unreleased) > 1:
            problems.append(f"{changelog} has {UNRELEASED} on lines "
                            f"{', '.join(map(str, read.unreleased))}; join them into one "
                            "section, or the lines under the others stay out of the release")
        elif not read.unreleased:
            problems.append(f"{changelog} has no {UNRELEASED} heading to release")
        elif not read.section:
            problems.append(f"{changelog}'s {UNRELEASED} section is empty; write what this "
                            "release changes")
        elif read.dated(new) is not None:
            problems.append(f"{changelog} already dates {new}; a dated version is never "
                            "dated again")
        else:
            edits[changelog] = _date_changelog(text, read.unreleased[0], new,
                                               date).encode("utf-8")
        if new != old:
            pyproject = member.file("pyproject.toml")
            versioned = _set_version(_read(root, pyproject) or "", old, new)
            if versioned is None:
                problems.append(f"{pyproject}: no [project] version = \"{old}\" line to set")
            else:
                edits[pyproject] = versioned.encode("utf-8")
        readme = member.project.get("readme")
        readme = readme if isinstance(readme, str) else "README.md"
        readme_path = member.file(readme)
        text = _read(root, readme_path)
        if text is not None:
            new_tag = tags.tag_name(dist, _spelled(new))
            moved = text
            for was in dict.fromkeys(v for v in (old, newest) if v is not None):
                old_tag = tags.tag_name(dist, _spelled(was))
                if old_tag != new_tag:
                    moved = moved.replace(f"/blob/{old_tag}/", f"/blob/{new_tag}/").replace(
                        f"/tree/{old_tag}/", f"/tree/{new_tag}/")
            if moved != text:
                edits[readme_path] = moved.encode("utf-8")
    for other in ws.members.values():
        if other.dist in plan:
            continue  # its floors are set below, each against its sibling's new version
        reqs = list(other.project.get("dependencies") or [])
        extras = other.project.get("optional-dependencies") or {}
        reqs += [r for group in extras.values() if isinstance(group, list) for r in group]
        for text in reqs:
            try:
                req = Requirement(text)
            except (InvalidRequirement, TypeError):
                continue
            name = canonicalize_name(req.name)
            if name not in plan:
                continue
            was = ws.members[name].version
            if req.specifier.contains(was, prereleases=True) and not req.specifier.contains(
                    plan[name], prereleases=True):
                problems.append(f"{other.file('pyproject.toml')}: {text!r} would not admit "
                                f"{name} {plan[name]}; change it in the same commit")
    problems += _closure_problems(git, root, ws, named, part)
    changed: list[str] = []
    for dist in plan:
        member = ws.members[dist]
        pyproject = member.file("pyproject.toml")
        floors = _floors(git, ws, member, plan, seen)
        changed += floors.lines
        notes += floors.notes
        problems += floors.problems
        if floors.rewrites and not floors.problems:
            text = edits[pyproject].decode("utf-8") if pyproject in edits else _read(
                root, pyproject) or ""
            floored = _set_requirements(text, floors.rewrites)
            if floored is None:
                problems.append(f"{pyproject}: its requirements can't be rewritten in place; "
                                "set the floors by hand: "
                                + ", ".join(floors.rewrites.values()))
            else:
                edits[pyproject] = floored.encode("utf-8")
    order, cycle = _tag_order(ws, plan)
    problems += cycle
    if problems:
        return Result(problems + ["nothing was changed"], 3)
    for rel, data in edits.items():
        target = os.path.join(root, rel)
        files.atomic_write(target, data, mode=os.stat(target).st_mode & 0o777)
    result = Result([f"{dist}: {ws.members[dist].version} -> {new}"
                     for dist, new in plan.items()] + changed + notes)
    if lock:
        from moxi import proc

        uv = shutil.which("uv")
        if uv is None:
            raise Failure("the versions are set, but uv is not on PATH to run uv lock", 1)
        done = proc.run([uv, "lock"], cwd=root, timeout_s=LOCK_TIMEOUT_S)
        if done.returncode != 0:
            err = (done.stderr or b"").decode("utf-8", "replace").strip()
            raise Failure(f"the versions are set, but uv lock failed: {err}", 1)
        result.lines.append("uv.lock updated")
    result.lines.append("the edits are left unstaged for one commit")
    result.lines += order
    return result


def _read(root: str, rel: str) -> str | None:
    """The text of the file `rel` under `root`, its line endings as written; None when
    it is missing."""
    import os

    try:
        with open(os.path.join(root, rel), encoding="utf-8", newline="") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


# -- tag ------------------------------------------------------------------------------------

def _excuses(given, ws) -> dict[str, str]:
    """{job: reason} of each `--excuse JOB=REASON` in `given`, in their order. Raises
    `Failure` for one with no `=`, an empty or many-line reason, a job named twice, a job
    `full-jobs` doesn't name, or `check-job`."""
    from moxi_publishing import tags

    if not given:
        return {}
    try:
        full = ws.full_jobs()
    except tags.ReleaseError as exc:
        raise Failure(f"--excuse needs [tool.{tags.TABLE}] {tags.FULL_JOBS}: {exc}", 1) \
            from None
    check_job = ws.setting(tags.CHECK_JOB)
    found: dict[str, str] = {}
    for text in given:
        job, eq, reason = text.partition("=")
        if not eq:
            raise Failure(f"--excuse {text!r} is not JOB=REASON", 2)
        if not reason.strip() or "\n" in reason or "\r" in reason:
            raise Failure(f"--excuse {text!r}: the reason must be one line of text", 2)
        if job in found:
            raise Failure(f"--excuse names {job!r} twice", 2)
        if check_job is not None and (job == check_job or job.startswith(check_job + " (")):
            raise Failure(f"--excuse {job!r}: {tags.CHECK_JOB} is never excusable", 3)
        if job not in full:
            raise Failure(f"--excuse {job!r}: no job of that exact name is in "
                          f"[tool.{tags.TABLE}] {tags.FULL_JOBS}", 3)
        found[job] = reason
    return found


def tag(path: str, package: str, *, rev: str | None = None, remote: str = REMOTE,
        excuses=(), web=None) -> Result:
    """`moxi publishing tag PACKAGE [--rev REV] [--remote NAME] [--excuse JOB=REASON]...`
    in the repo at `path`. `excuses` holds each `--excuse`'s text. Raises `Failure` for a
    usage or read problem."""
    from packaging.utils import canonicalize_name
    from packaging.version import InvalidVersion, Version

    from moxi_publishing import flag, tags

    root = flag.resolve(path)
    git = tags.repo_git(root)
    branch = main_branch(root)
    main_ref = f"refs/remotes/{remote}/{branch}"
    wanted = rev or main_ref
    commit = tags.resolve(git, wanted)
    if commit is None:
        raise Failure(f"{wanted} names no commit here" + ("" if rev else "; fetch first"), 2)
    try:
        ws = tags.workspace(git, commit)
    except tags.ReleaseError as exc:
        raise Failure(f"the workspace at {commit[:12]} can't be read: {exc}", 1) from None
    dist = canonicalize_name(package)
    member = ws.members.get(dist)
    if member is None:
        raise Failure(f"{package} is no workspace member at {commit[:12]}", 2)
    try:
        version = str(Version(member.version or ""))
    except InvalidVersion:
        raise Failure(f"{dist}'s project.version at {commit[:12]} is "
                      f"{member.version!r}, which is no version", 1) from None
    name = tags.tag_name(dist, version)
    if tags.resolve(git, f"refs/tags/{name}") is not None:
        raise Failure(f"the tag {name} exists already; a release tag never moves", 3)
    excused = _excuses(excuses, ws)
    where = tags.Where(main_ref, branch, _github(root, None))
    verdict = tags.gate(git, name, where=where, commit=commit, web=web, excuses=excused)
    result = Result(verdict.lines())
    unneeded = [job for job in excused if job not in verdict.excused]
    if verdict.passed and unneeded:
        result.lines += [f"--excuse {job!r}: it passed, so it needs no excuse"
                         for job in unneeded]
    if not verdict.passed or unneeded:
        result.lines.append(f"{name} was not made")
        result.code = 3
        return result
    message = tag_message(git, ws, dist, version, excused=excused)
    # Read back as the gate reads the tag: a line of the CHANGELOG section that starts
    # as a signature does would have git and the gate cut the excuses off there.
    read_back = tags.without_signature(message.encode("utf-8")).decode("utf-8")
    if tags.read_excuses(read_back, ws.full_jobs())[0] != excused:
        raise Failure(f"the excuses can't be read back from {name}'s message as given; "
                      "reword their reasons, or the CHANGELOG line that starts as a "
                      "signature does", 3)
    done = git("tag", "-a", "--cleanup=verbatim", "-F", "-", name, commit,
               stdin_data=message.encode("utf-8"))
    if done.returncode != 0:
        raise Failure(f"git tag failed: {done.stderr.strip()}", 1)
    result.lines.append(f"made {name} at {commit[:12]}; push it with: git push {remote} "
                        f"{name}")
    return result


def tag_message(git, ws, dist: str, version: str, *,
                excused: dict[str, str] | None = None) -> str:
    """The release tag's message: a title line, then the CHANGELOG section, then an
    `Excused: JOB (REASON)` line for each of `excused` ({job: reason}), each part after a
    blank line."""
    from moxi_publishing import tags

    member = ws.members[dist]
    data = tags.read_file(git, ws.commit, member.file(tags.CHANGELOG)) or b""
    section = tags.changelog_section(data.decode("utf-8", "replace"), version) or ""
    parts = [f"{dist} {version}"] + ([section] if section else []) + (
        ["\n".join(tags.excused_line(job, why) for job, why in excused.items())]
        if excused else [])
    return "\n\n".join(parts) + "\n"


# -- the ci steps ---------------------------------------------------------------------------

def _pushed_tag(root: str, name: str):
    from moxi_publishing import tags

    git = tags.repo_git(root)
    done = git("rev-parse", "--verify", "--quiet", "--end-of-options", f"refs/tags/{name}")
    if done.returncode != 0:
        raise Failure(f"no tag {name} here; the release workflow runs on a tag", 2)
    return git, done.stdout.decode("ascii").strip()


def _ci_github(root: str, given: str | None) -> str:
    """The GitHub repo a release workflow step reads: `given`, else the repo's setting."""
    github = _github(root, given)
    if not github:
        raise Failure("no GitHub repo: pass --github OWNER/REPO", 2)
    return github


def _ci_where(github: str, remote: str, web):
    """Where a release workflow step reads main: `<remote>/<the repository's default
    branch>` of GitHub repo `github`; or why it can't be read."""
    from moxi_publishing import tags

    try:
        repo = web.github(f"/repos/{github}", f"{github}'s settings")
    except tags.ReleaseError as exc:
        return str(exc)
    branch = repo.get("default_branch") if isinstance(repo, dict) else None
    if not isinstance(branch, str):
        return f"{github} has no default branch GitHub reports"
    return tags.Where(f"refs/remotes/{remote}/{branch}", branch, github)


def ci_gate(path: str, name: str, *, github: str | None = None,
            artifact: str | None = None, remote: str = REMOTE, web=None) -> Result:
    """`moxi publishing ci gate TAG`: the gate on a pushed tag, with main read from
    `<remote>/<the repository's default branch>`. Without `artifact`, check 6 lets a
    version the index holds files of pass, since the verify job runs the gate again with
    the build's files."""
    from moxi_publishing import flag, tags

    root = flag.work_tree(path)
    git, obj = _pushed_tag(root, name)
    github = _ci_github(root, github)
    web = web if web is not None else tags.default_web()
    where = _ci_where(github, remote, web)
    if isinstance(where, str):
        return Result([f"check 3 (main and green): refused: {where}"], 3)
    verdict = tags.gate(git, name, where=where, tag_object=obj, web=web, artifact=artifact,
                        files_checked_later=artifact is None)
    result = Result(verdict.lines(), 0 if verdict.passed else 3)
    if verdict.passed and verdict.excused:
        result.lines += _step_summary(name, verdict.excused)
    return result


def _excused_markdown(excused: dict[str, str]) -> list[str]:
    """The lines that list `excused` ({job: reason}) under `EXCUSED_HEADING`."""
    return [EXCUSED_HEADING, ""] + [f"- `{job}`: {why}" for job, why in excused.items()]


def _tree_markdown(tree) -> list[str]:
    """The lines that list the siblings in `tree` (`tags.FromTree`) under
    `TREE_HEADING`."""
    return [TREE_HEADING, ""] + [f"- `{s.dist}` {s.version}" for s in tree]


# -- release notes that fit GitHub's limit --------------------------------------------------

def _notes_size(lines: list[str]) -> int:
    """What `lines`, printed one to a line, count toward GitHub's limit on a release's
    notes, at the most: their UTF-8 bytes, which are never fewer than their characters
    or UTF-16 units, and two for each line's end, in case GitHub keeps it as CRLF."""
    return sum(len(line.encode("utf-8", "surrogatepass")) + 2 for line in lines)


def _open_fences(lines: list[str]) -> list[str | None]:
    """For each of Markdown `lines`, the line that closes the code fence open after it, or
    None when none is."""
    import re

    fence = None
    after = []
    for line in lines:
        match = re.match(r"(\s*)(`{3,}|~{3,})(.*)$", line)
        if fence is None:
            if match and not (match.group(2)[0] == "`" and "`" in match.group(3)):
                fence = match.group(1) + match.group(2)
        elif (match and match.group(2)[0] == fence.lstrip()[0]
              and len(match.group(2)) >= len(fence.lstrip()) and not match.group(3).strip()):
            fence = None
        after.append(fence)
    return after


def _cut_markdown(lines: list[str], budget: int) -> list[str]:
    """The longest head of Markdown `lines` that ends at an entry's end and measures at
    most `budget` (`_notes_size`), with no subheading left with nothing under it. An entry
    is a top-level bullet with its continuation lines and nested bullets. When no entry
    fits whole, the head goes on into the first one that doesn't, to a line's end, a code
    fence open there closed after it; and when no line of it fits, into its first line,
    which then ends with an ellipsis. A line that opens a code fence is never cut."""
    import re

    if budget < 0:
        return []
    after = _open_fences(lines)
    before = [None, *after]
    total = [0]
    for line in lines:
        total.append(total[-1] + _notes_size([line]))

    def outside(i: int, pattern: str) -> bool:
        return before[i] is None and re.match(pattern, lines[i]) is not None

    def is_entry(i: int) -> bool:
        return outside(i, r"(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)")

    def is_heading(i: int) -> bool:
        return outside(i, r" {0,3}#{1,6}(?:[ \t]|$)")

    def kept(end: int) -> int:
        """Where the head of `lines[:end]` stops, without the blank lines and subheadings
        at its end."""
        while end and (not lines[end - 1].strip() or is_heading(end - 1)):
            end -= 1
        return end

    def size(end: int) -> int:
        """What the head cut at `end` measures: kept, or closing the fence open there."""
        if before[end]:
            return total[end] + _notes_size([before[end]])
        return total[kept(end)]

    ends = [i for i in range(len(lines) + 1)
            if i in (0, len(lines)) or is_entry(i) or is_heading(i)]
    whole = max(i for i in ends if size(i) <= budget)
    if whole == len(lines):
        return [*lines, before[whole]] if before[whole] else lines[:kept(whole)]
    if any(is_entry(i) for i in range(kept(whole))):
        return lines[:kept(whole)]
    end = max(i for i in range(whole, len(lines) + 1) if size(i) <= budget)
    if before[end] and before[end - 1]:
        return [*lines[:end], before[end]]
    if not before[end] and (kept(end) > kept(whole) or after[end] is not None):
        return lines[:kept(end)]
    closer = [before[end]] if before[end] else []
    room = budget - total[end] - _notes_size([*closer, "…"])
    cut = 0
    for char in lines[end]:
        room -= len(char.encode("utf-8", "surrogatepass"))
        if room < 0:
            break
        cut += 1
    if not cut:
        return [*lines[:end], *closer] if closer else lines[:kept(end)]
    return [*lines[:end], lines[end][:cut] + "…", *closer]


def _cut_note(github: str | None, path: str, name: str) -> str:
    """The line that closes release notes `ci notes` cut: it names the CHANGELOG at
    `path` at tag `name`, linked on GitHub repo `github` when that is OWNER/REPO."""
    import re
    from urllib.parse import quote

    where = f"`{path}` at `{name}`"
    if github and re.fullmatch(r"[\w.-]+/[\w.-]+", github):
        url = (f"https://github.com/{github}/blob/{quote(name, safe='')}/"
               f"{quote(path, safe='/')}")
        where = f"[{where}]({url})"
    return (f"*These notes are cut to fit GitHub's limit on a release's text; the "
            f"version's whole CHANGELOG section is in {where}.*")


def _fitted_notes(section: list[str], after: list[str], closing: str,
                  budget: int) -> list[str]:
    """The release notes `section` then `after` make, measuring at most `budget`
    (`_notes_size`): `section` cut at an entry's end (`_cut_markdown`) and closed by the
    line `closing`, then `after` whole. When `after` doesn't fit by itself, the section is
    left out and `after` is cut the same way, the closing line after it."""
    close = ["", closing]
    room = budget - _notes_size(after) - _notes_size(close)
    head = _cut_markdown(section, room) if room >= 0 else []
    if head:
        return [*head, *close, *after]
    if _notes_size([closing, *after]) <= budget:
        return [closing, *after]
    head = _cut_markdown(after[1:], budget - _notes_size(close))
    return [*head, *close] if head else [closing]


def _step_summary(name: str, excused: dict[str, str]) -> list[str]:
    """Add `excused` to the end of the step summary GitHub Actions names; the lines to
    print, which say so only when the summary can't be written."""
    return _add_to_summary([f"{name}: {len(excused)} job(s) excused", ""]
                           + _excused_markdown(excused))


def _add_to_summary(lines: list[str]) -> list[str]:
    """Add `lines` to the end of the step summary GitHub Actions names; the lines to
    print, which say so only when the summary can't be written."""
    import os
    from pathlib import Path

    from moxi import files

    summary = os.environ.get(STEP_SUMMARY_ENV)
    if not summary:
        return []
    text = "\n".join(lines) + "\n"
    try:
        try:
            before = Path(summary).read_bytes()
        except FileNotFoundError:
            before = b""
        files.atomic_write(summary, before + text.encode("utf-8"), mode=0o644)
    except OSError as exc:
        return [f"note: the step summary can't be written: {exc}"]
    return []


def ci_notes(path: str, name: str, *, github: str | None = None, remote: str = REMOTE,
             web=None) -> Result:
    """`moxi publishing ci notes TAG`: the CHANGELOG section of the tag's version; then
    each job the tag's message excuses that the gate takes, with its reason: one whose
    latest attempt in main's run did not pass; then each sibling the release test builds
    from the tagged tree (`tags.release_siblings`). GitHub is read only when the message
    excuses a job, and the index only for the package's requirements on members. Notes
    that would measure over `NOTES_LIMIT_CHARS` less `NOTES_ROOM_CHARS` (`_notes_size`)
    are cut by `_fitted_notes`."""
    from moxi_publishing import flag, tags

    root = flag.work_tree(path)
    git, obj, ws, member, version = _tagged(root, name)
    data = tags.read_file(git, ws.commit, member.file(tags.CHANGELOG)) or b""
    section = tags.changelog_section(data.decode("utf-8", "replace"), version)
    if section is None:
        raise Failure(f"{member.dist}'s CHANGELOG at {ws.commit[:12]} has no section for "
                      f"{version}", 3)
    try:
        message = tags.tag_object_message(git, obj)
        excused = tags.read_excuses(message, ws.full_jobs())[0]
    except tags.ReleaseError as exc:
        raise Failure(f"{name}'s excuses can't be read: {exc}", 1) from None
    web = web if web is not None else tags.default_web()
    if excused:
        github = _ci_github(root, github)
        where = _ci_where(github, remote, web)
        try:
            if isinstance(where, str):
                raise tags.ReleaseError(where)
            excused = tags.excuses_taken(git, ws, where=where, web=web, message=message)
        except tags.ReleaseError as exc:
            raise Failure(f"{name}'s excuses can't be checked: {exc}", 3) from None
    try:
        tree = list(tags.release_siblings(ws, member, version, web).tree.values())
    except tags.ReleaseError as exc:
        raise Failure(f"{name}'s siblings can't be read from the index: {exc}", 1) from None
    after = []
    if excused:
        after += ["", *_excused_markdown(excused)]
    if tree:
        after += ["", *_tree_markdown(tree)]
    lines = [*section.split("\n"), *after]
    budget = NOTES_LIMIT_CHARS - NOTES_ROOM_CHARS
    if _notes_size(lines) > budget:
        closing = _cut_note(_github(root, github), member.file(tags.CHANGELOG), name)
        lines = _fitted_notes(section.split("\n"), after, closing, budget)
    return Result(lines)



# -- ci siblings: the release test and the published-siblings check -------------------------

#: The resolutions the release test installs at: the newest published siblings the package
#: admits, then the lowest set that resolves.
RESOLUTIONS = ("highest", "lowest-direct")
#: How long installing into a fresh venv may take.
INSTALL_TIMEOUT_S = 900.0
#: The file, from a repo's root, of the build tools' versions and hashes the release
#: workflow's build takes when the repo has it, and so do the siblings built here.
BUILD_CONSTRAINTS = ".github/build-constraints.txt"
#: How long the suite's run may take: within the 120 minutes the release workflow gives
#: each job that runs it, with room left for the job's sync and the install.
SUITE_TIMEOUT_S = 6000.0
#: The name the site-packages check is loaded under in the release test's pytest run.
SITE_CHECK = "moxi_publishing_site_check"
#: The lockfile the test tools' versions are read from, at the repo's root.
LOCK = "uv.lock"
#: The workspace member whose pytest plugin is the test fence every package's conftest
#: loads. A package whose dev group names it gets it from the checkout with `--no-deps`,
#: so the fence loads without its own requirements moving any sibling's resolution.
FENCE = "moxi-dev"
#: The test tools the fence runs beside, installed at uv.lock's versions with it, since
#: `--no-deps` leaves out the ones its own requirements would bring.
FENCE_TOOLS = ("pytest", "pytest-xdist", "pytest-timeout")
#: The fence's variable for timed tests. The suite runs with it at `hold`, as `moxi-dev
#: check` runs its suites: every `timed` test is deselected after the package's own `-m`
#: and `-k`, so a timing bound never runs on a release runner, and timed tests run only in
#: `moxi-dev timed`.
TIMED_ENV = "MOXI_TEST_TIMED"  # noqa: MX2 -- the fence is a dev tool publishing never imports
TIMED_HOLD = "hold"

_INSTALLED = ("import json, importlib.metadata as m\n"
              "print(json.dumps({d.metadata['Name']: [d.version, d.requires or []]\n"
              "                  for d in m.distributions()}))\n")


@dataclass
class ReleaseTest:
    """What the release test of one tag installs."""

    dist: str
    version: str
    root: str                   # the work tree
    member_path: str            # the package's directory, from the root
    wheel: str                  # the wheel's path
    imports: list[str]          # the wheel's top-level import names
    siblings: list              # the requirements on members it installs, as Requirement
    extras: list[str]           # the extras installed
    tools: list[str]            # the test tools, pinned
    lines: list[str] = field(default_factory=list)
    fence: str | None = None    # the test fence member's directory, from the root
    tree: list = field(default_factory=list)    # the siblings built from the tagged tree,
                                                # as `tags.FromTree`
    built: dict[str, str] = field(default_factory=dict)     # their wheels, by distribution


def wheel_imports(wheel: str) -> list[str]:
    """The top-level packages and modules a wheel installs."""
    import zipfile

    found = set()
    with zipfile.ZipFile(wheel) as archive:
        for name in archive.namelist():
            first, _, rest = name.partition("/")
            if first.endswith((".dist-info", ".data")):
                continue
            if rest:
                found.add(first)
            elif first.endswith(".py"):
                found.add(first[:-3])
    return sorted(found)


def _wheel(artifact: str, dist: str, version: str) -> str:
    import os

    from packaging.utils import InvalidWheelFilename, parse_wheel_filename
    from packaging.version import Version

    try:
        names = sorted(os.listdir(artifact))
    except OSError as exc:
        raise Failure(f"{artifact} can't be read: {exc}", 2) from None
    found = []
    for name in names:
        if not name.endswith(".whl"):
            continue
        try:
            wdist, wversion, _build, _tags = parse_wheel_filename(name)
        except InvalidWheelFilename:
            continue
        if wdist == dist and wversion == Version(version):
            found.append(name)
    if len(found) != 1:
        raise Failure(f"{artifact} holds {len(found)} wheel(s) of {dist} {version}; the "
                      "release test wants one", 2)
    return os.path.join(artifact, found[0])


def locked_versions(data: bytes | None) -> dict[str, str]:
    """{canonical name: version} of every package a `uv.lock` pins."""
    import tomllib

    from packaging.utils import canonicalize_name

    if data is None:
        return {}
    try:
        lock = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise Failure(f"{LOCK} can't be read: {exc}", 1) from None
    out: dict[str, str] = {}
    for package in lock.get("package", []):
        if isinstance(package, dict) and isinstance(package.get("name"), str) \
                and isinstance(package.get("version"), str):
            out.setdefault(canonicalize_name(package["name"]), package["version"])
    return out


def _test_tools(git, ws, member) -> tuple[list[str], str | None]:
    """The package's own dev group less workspace members, each pinned to uv.lock, and the
    test fence member's directory when the dev group names it; the fence's tools are then
    among the tools."""
    import tomllib

    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name

    from moxi_publishing import tags

    data = tags.read_file(git, ws.commit, member.file("pyproject.toml")) or b""
    try:
        groups = tomllib.loads(data.decode("utf-8")).get("dependency-groups", {})
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        groups = {}
    entries = groups.get("dev", []) if isinstance(groups, dict) else []
    locked = locked_versions(tags.read_file(git, ws.commit, LOCK))
    tools, unpinned, named, fence = [], [], set(), None
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, str):
            continue  # an include-group table
        try:
            req = Requirement(entry)
        except InvalidRequirement:
            raise Failure(f"{member.file('pyproject.toml')}: dev requirement {entry!r} "
                          "can't be read", 1) from None
        name = canonicalize_name(req.name)
        if name in ws.members:
            if name == FENCE:
                fence = ws.members[name].path
            continue
        named.add(name)
        version = locked.get(name)
        if version is None:
            unpinned.append(name)
            continue
        extras = f"[{','.join(sorted(req.extras))}]" if req.extras else ""
        marker = f"; {req.marker}" if req.marker else ""
        tools.append(f"{req.name}{extras}=={version}{marker}")
    if unpinned:
        raise Failure(f"{', '.join(unpinned)}, in {member.file('pyproject.toml')}'s dev "
                      f"group, {'is' if len(unpinned) == 1 else 'are'} not in {LOCK}", 1)
    if fence is not None:
        for name in FENCE_TOOLS:
            if name in named:
                continue
            if name not in locked:
                unpinned.append(name)
            else:
                tools.append(f"{name}=={locked[name]}")
        if unpinned:
            raise Failure(f"{', '.join(unpinned)}, which the test fence ({FENCE}) runs "
                          f"beside, {'is' if len(unpinned) == 1 else 'are'} not in {LOCK}",
                          1)
    return tools, fence


def release_test(path: str, name: str, *, artifact: str, web=None) -> ReleaseTest | Result:
    """What the release test of the pushed tag `name` installs, or a refusal: a required
    sibling no published version admits. Raises `Failure`."""
    from moxi_publishing import flag, tags

    root = flag.work_tree(path)
    git, _obj, ws, member, version = _tagged(root, name)
    wheel = _wheel(artifact, member.dist, version)
    web = web if web is not None else tags.default_web()
    try:
        found = tags.release_siblings(ws, member, version, web)
    except tags.ReleaseError as exc:
        return Result([f"the index can't be read: {exc}"], 1)
    lines = found.lines()
    if found.missing:
        return Result(lines + [f"no published version admits {', '.join(found.missing)}, "
                               f"which {member.dist} requires; release those first"], 3)
    tools, fence = _test_tools(git, ws, member)
    return ReleaseTest(member.dist, version, root, member.path, wheel, wheel_imports(wheel),
                       found.required + found.indexed, sorted({*found.extras, *found.own}),
                       tools, lines, fence, list(found.tree.values()))


def _tagged(root: str, name: str):
    """The pushed tag `name`'s git runner and object, and the workspace, member and
    version it names. Raises `Failure`."""
    from moxi_publishing import tags

    git, obj = _pushed_tag(root, name)
    commit, why = tags.peel(git, obj)
    if commit is None:
        raise Failure(f"{name}: {why}", 3)
    try:
        ws = tags.workspace(git, commit)
    except tags.ReleaseError as exc:
        raise Failure(f"the workspace at {commit[:12]} can't be read: {exc}", 1) from None
    parsed = tags.parse_tag(name, ws.members)
    if parsed is None:
        raise Failure(f"{name} names no member and version at {commit[:12]}", 3)
    dist, version = parsed
    return git, obj, ws, ws.members[dist], version


def _build_tree(plan: ReleaseTest, tree_dir: str, *, uv: str, run) -> tuple[bool, list[str]]:
    """Build each sibling `plan` takes from the tagged tree into `tree_dir`, as the
    release workflow builds a package from the checkout (`uv build --package`, with the
    tree's `BUILD_CONSTRAINTS` and `--require-hashes` when it has that file), and keep its
    wheel in `plan.built`. Whether every build passed, and the lines to print."""
    import os
    import subprocess

    pins = os.path.join(plan.root, *BUILD_CONSTRAINTS.split("/"))
    pinned = ["--build-constraints", pins, "--require-hashes"] if os.path.isfile(pins) else []
    for sibling in plan.tree:
        try:
            done = run([uv, "build", "--quiet", "--package", sibling.dist,
                        "--out-dir", tree_dir, *pinned], cwd=plan.root,
                       timeout_s=INSTALL_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            why = f"the build ran past {INSTALL_TIMEOUT_S:.0f} s"
        else:
            why = _err(done) if done.returncode != 0 else None
        if why is None:
            try:
                plan.built[sibling.dist] = _wheel(tree_dir, sibling.dist, sibling.version)
            except Failure as exc:
                why = exc.text
        if why is not None:
            return False, [f"{sibling.dist} {sibling.version} can't be built from the tagged "
                           f"tree: {why}"]
    return True, ["built from the tagged tree: "
                  + ", ".join(f"{s.dist} {s.version}" for s in plan.tree)]


def _default_run(argv, *, cwd=None, env=None, capture=True, timeout_s):
    from moxi import proc

    return proc.run(argv, cwd=cwd, env=env, capture=capture, timeout_s=timeout_s)


def floors_raised(siblings, published: dict, installed: dict) -> list[str]:
    """A line for each sibling installed above the lowest published version its
    requirement admits, naming the installed requirements that raised it.
    `published` maps a sibling to its published versions, `installed` a distribution's
    canonical name to (version, its requirements)."""
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    from moxi_publishing import tags

    lines = []
    for req in siblings:
        name = canonicalize_name(req.name)
        admitted = tags.admitted(req, published.get(name, []))
        got = installed.get(name)
        if not admitted or got is None:
            continue
        lowest = min(admitted, key=Version)
        if Version(got[0]) <= Version(lowest):
            continue
        raisers = []
        for other, (other_version, requires) in sorted(installed.items()):
            for text in requires:
                try:
                    need = Requirement(text)
                except InvalidRequirement:
                    continue
                if canonicalize_name(need.name) == name and not need.specifier.contains(
                        lowest, prereleases=True):
                    raisers.append(f"{other} {other_version} ({need.name}{need.specifier})")
        lines.append(f"floor raised: {name} {lowest} is the lowest published version "
                     f"{req.specifier or 'any'} admits; {got[0]} was installed, raised by "
                     + (", ".join(raisers) if raisers else "the resolver"))
    return lines


def _run_once(plan: ReleaseTest, resolution: str, *, uv: str, run, web) -> tuple[bool, list[str]]:
    """Install the wheel into a fresh venv at `resolution` and run the suite there."""
    import json
    import os
    import shutil
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    from packaging.utils import canonicalize_name

    from moxi_publishing import site_check, tags

    lines = []
    where = tempfile.mkdtemp(prefix="moxi-release-")
    try:
        venv = os.path.join(where, "venv")
        python = os.path.join(venv, "Scripts", "python.exe") if os.name == "nt" \
            else os.path.join(venv, "bin", "python")
        done = run([uv, "venv", "--quiet", "--python", sys.executable, venv],
                   timeout_s=INSTALL_TIMEOUT_S)
        if done.returncode != 0:
            return False, [f"{resolution}: the venv can't be made: {_err(done)}"]
        index = tags.index_from_env()
        wanted = [f"{plan.dist}[{','.join(plan.extras)}] @ {Path(plan.wheel).resolve().as_uri()}"
                  if plan.extras else f"{plan.dist} @ {Path(plan.wheel).resolve().as_uri()}"]
        # A sibling built from the tagged tree is named by its wheel, the one version of
        # it that the requirement admits, so the index serves it at neither resolution.
        for sibling in plan.tree:
            extras = f"[{','.join(sorted(sibling.extras))}]" if sibling.extras else ""
            wanted.append(f"{sibling.dist}{extras} @ "
                          f"{Path(plan.built[sibling.dist]).resolve().as_uri()}")
        # The siblings are named as well, so the lowest resolution reaches them: it lowers
        # direct requirements only.
        wanted += [str(req) for req in plan.siblings] + plan.tools
        argv = [uv, "pip", "install", "--quiet", "--python", python]
        if index:
            argv += ["--default-index", index.rstrip("/") + "/simple"]
        done = run(argv + ["--resolution", resolution] + wanted, cwd=where,
                   timeout_s=INSTALL_TIMEOUT_S)
        if done.returncode != 0:
            return False, [f"{resolution}: the install failed: {_err(done)}"]
        done = run([python, "-I", "-c", _INSTALLED], cwd=where, timeout_s=INSTALL_TIMEOUT_S)
        try:
            installed = {canonicalize_name(k): (v[0], v[1]) for k, v in
                         json.loads(done.stdout).items()}
        except (ValueError, TypeError, AttributeError, IndexError):
            return False, [f"{resolution}: the venv's packages can't be read: {_err(done)}"]
        names = sorted({canonicalize_name(r.name) for r in plan.siblings})
        lines.append(f"{resolution}: installed " + ", ".join(
            f"{n} {installed[n][0]}" for n in names if n in installed)
            if names else f"{resolution}: installed {plan.dist} {plan.version}, which "
                          "requires no sibling")
        if plan.tree:
            lines.append(f"{resolution}: installed from the tagged tree: " + ", ".join(
                f"{s.dist} {installed[s.dist][0]}" for s in plan.tree if s.dist in installed))
        if resolution == "lowest-direct":
            published = {n: web.published(n) for n in names}
            lines += floors_raised(plan.siblings, published, installed)
        if plan.fence is not None:
            # After the resolution and its reading, alone and without its requirements:
            # the fence's own requirements never take part in the siblings' resolution.
            source = os.path.join(plan.root, plan.fence)
            done = run(argv + ["--no-deps", source], cwd=where, timeout_s=INSTALL_TIMEOUT_S)
            if done.returncode != 0:
                return False, lines + [f"{resolution}: the test fence ({FENCE}) can't be "
                                       f"installed: {_err(done)}"]
        plugin = os.path.join(where, "plugin")
        os.mkdir(plugin)
        shutil.copyfile(site_check.__file__, os.path.join(plugin, SITE_CHECK + ".py"))
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV")}
        env.update({site_check.NAMES_ENV: ",".join(plan.imports), "PYTHONPATH": plugin,
                    "PYTHONSAFEPATH": "1", TIMED_ENV: TIMED_HOLD})
        try:
            done = run([python, "-m", "pytest", "-p", SITE_CHECK, "-p", "no:cacheprovider"],
                       cwd=os.path.join(plan.root, plan.member_path), env=env,
                       capture=False, timeout_s=SUITE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return False, lines + [f"{resolution}: the suite ran past {SUITE_TIMEOUT_S:.0f} s"]
        if done.returncode != 0:
            return False, lines + [f"{resolution}: the suite failed (exit {done.returncode})"]
        return True, lines + [f"{resolution}: the suite passed"]
    except subprocess.TimeoutExpired:
        return False, lines + [f"{resolution}: the install ran past {INSTALL_TIMEOUT_S:.0f} s"]
    except tags.ReleaseError as exc:
        return False, lines + [f"{resolution}: the index can't be read: {exc}"]
    finally:
        shutil.rmtree(where, ignore_errors=True)


def _err(done) -> str:
    text = done.stderr or b""
    text = text.decode("utf-8", "replace") if isinstance(text, bytes) else text
    return text.strip().split("\n")[-1] if text.strip() else f"exit {done.returncode}"


def ci_siblings(path: str, name: str, *, artifact: str, resolution: str | None = None,
                web=None, run=None) -> Result:
    """`moxi publishing ci siblings TAG --artifact DIR`: the package's whole suite from a
    fresh venv holding only its wheel, its published siblings, its extras, and its test
    tools at uv.lock's versions, and the test fence from the checkout without its
    requirements when its dev group names it; once at the newest published siblings it
    admits and once at the lowest set that resolves, or only at `resolution`. An extra is
    installed when the index serves each sibling it names, or the tagged tree does
    (`tags.release_siblings`): such a sibling is built from the checkout into a temporary
    folder of its own, never `artifact`, and named by its wheel, and the siblings so built
    are added to GitHub Actions' step summary. The suite runs with `MOXI_TEST_TIMED=hold`,
    over any value the job had, so its timed tests are held as the land check holds them
    and run only in `moxi-dev timed`. Raises `Failure`."""
    import shutil
    import tempfile

    from moxi_publishing import tags

    if resolution is not None and resolution not in RESOLUTIONS:
        raise Failure(f"--resolution is one of {', '.join(RESOLUTIONS)}", 2)
    web = web if web is not None else tags.default_web()
    plan = release_test(path, name, artifact=artifact, web=web)
    if isinstance(plan, Result):
        return plan
    uv = shutil.which("uv")
    if uv is None:
        raise Failure("uv is not on PATH; the release test installs with it", 1)
    run = run or _default_run
    result = Result(list(plan.lines))
    tree_dir = tempfile.mkdtemp(prefix="moxi-release-tree-") if plan.tree else None
    try:
        if tree_dir is not None:
            built, lines = _build_tree(plan, tree_dir, uv=uv, run=run)
            result.lines += lines
            if not built:
                result.code = 1
                return result
            result.lines += _add_to_summary(
                [f"{name}: {len(plan.tree)} sibling(s) built from the tagged tree", ""]
                + _tree_markdown(plan.tree))
        for each in (resolution,) if resolution else RESOLUTIONS:
            passed, lines = _run_once(plan, each, uv=uv, run=run, web=web)
            result.lines += lines
            if not passed:
                result.code = 1
    finally:
        if tree_dir is not None:
            shutil.rmtree(tree_dir, ignore_errors=True)
    return result


# -- the workflow files ---------------------------------------------------------------------

#: The workflow files `workflows write` writes, from the package's templates.
#: The public scan's workflow: GitHub's check of every push, a release or not.
SCAN_WORKFLOW = "publishing.yml"
WORKFLOWS = (SCAN_WORKFLOW, "release.yml")
WORKFLOW_DIR = ".github/workflows"


def template(name: str) -> bytes:
    """The template of the workflow file `name`."""
    from importlib.resources import files

    return files("moxi_publishing").joinpath("templates", name).read_bytes()


def is_template(data: bytes, name: str) -> bool:
    """Whether `data`, a workflow file's bytes, is the template of `name`. A file whose
    lines end CRLF counts as the template (a Windows checkout with `core.autocrlf`
    writes them so, and commits LF)."""
    return data.replace(b"\r\n", b"\n") == template(name)


def workflows_write(path: str) -> Result:
    """`moxi publishing workflows write PATH`: the two workflow files into the repo's
    `.github/workflows/`, each replaced by its template. Raises `Failure`."""
    import os

    from moxi import files
    from moxi_publishing import flag

    root = flag.work_tree(path)
    result = Result()
    for name in WORKFLOWS:
        target = os.path.join(root, *WORKFLOW_DIR.split("/"), name)
        data = template(name)
        try:
            with open(target, "rb") as fh:
                same = is_template(fh.read(), name)
        except FileNotFoundError:
            same = None
        except OSError as exc:
            raise Failure(f"{target} can't be read: {exc}", 1) from None
        if same:
            result.lines.append(f"{WORKFLOW_DIR}/{name}: unchanged")
            continue
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            files.atomic_write(target, data, mode=0o644)
        except OSError as exc:
            raise Failure(f"{target} can't be written: {exc}", 1) from None
        result.lines.append(f"{WORKFLOW_DIR}/{name}: " + ("written" if same is None
                                                         else "replaced"))
    result.lines.append("commit them; the release workflow needs the pypi environment and "
                        "a trusted publisher per package")
    return result

__all__ = ["REMOTE", "PARTS", "UNRELEASED", "RESOLUTIONS", "WORKFLOWS", "BUILD_CONSTRAINTS",
           "Result", "ReleaseTest", "next_version", "bump", "main_branch", "tag", "tag_message",
           "ci_gate", "ci_notes", "ci_siblings", "release_test", "floors_raised",
           "wheel_imports", "locked_versions", "template", "is_template", "workflows_write"]

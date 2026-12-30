"""What stands in a harness folder loadout places into that no placement holds, and the
two ways to clear one.

**The folders.** The core harness table's and Grok's skills and agents folders. Each
resolved project uses its root and the harness's `project_folders` entry. A folder that
isn't there has nothing in it.

**A stray** is an entry of such a folder that no placement holds: no want of the plan
names it as a target, loadout's ledger has no record of it, and no owner's placement in
the core placer's ledger holds it (`moxi.place.placed_targets`), the module installed
now or not. An entry whose name starts with a dot is the harness's or the tools' own
(loadout's ignore file, the placer's temporary names, a harness's hidden folders) and is
never one, and nor is an entry git tracks: that is its repo's (a project's own skills),
and moving it would leave a deletion there. A folder in a work tree whose git doesn't
answer gives none. `find(plan, git)` gives them, each a `Stray` with its `path`, `harness`, `kind`
(`skill` in a skills folder, `agent` in an agents folder) and `section`, the section whose
folder it is in. Reads only.

**Taking one** (`take`): the stray is copied into the loadout folder as a source of its
kind under its name (a skill's folder as `skills/<name>/`, an agent's file as
`agents/<name>.md`, or a Codex agent's as `agents/<name>.toml`), listed in the section's
list (the stray's own section unless one is named), and installed with that path named
for `--replace`, so loadout's placement stands where the stray stood and the stray's
bytes are kept under the core's `displaced/` folder first, as every loadout write over
bytes it didn't write is. It
refuses a path that is no stray, a name the folder (in either agent form) or the section
already holds, a skill that isn't a folder holding `SKILL.md`, an agent file that is
neither `.md` nor `.toml`, and one that stands in another harness's folder than the one
whose form it has (`not_taken`): a `.md` is taken from Claude's agents folders alone and a
`.toml` from Codex's. Each stays a stray, which can be moved aside.

**Moving one aside** (`move_aside`): the stray moves under `displaced/` by the core's one
move (`moxi.place.move_aside`), and the outcome names the command that puts it back, as
`moxi_loadout.displaced.back` gives it for the platform.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from moxi_loadout import convert, harness, takes
from moxi_loadout.manifest import USER, ManifestError

#: The folder each kind's sources live in, under the loadout folder, and the folder name a
#: harness row gives it.
KIND_DIRS = {"skill": "skills", "agent": "agents"}
#: What an agent source's file name ends in: Markdown, or a Codex agent's `.toml`.
AGENT_SUFFIXES = convert.SOURCE_FORMS
#: The harness whose agents folders a `.toml` agent may be taken from, the only one that
#: reads it, so loadout places it there alone.
TOML_HARNESS = takes.TOML_HARNESS


@dataclass(frozen=True)
class Stray:
    """One entry of a harness folder that no placement holds."""

    path: str
    harness: str
    kind: str
    section: str

    def as_json(self) -> dict:
        return {"path": self.path, "harness": self.harness, "kind": self.kind}


class Refused(Exception):
    """A `take` or `move_aside` that can't go ahead; its text says why."""


def place_dirs(plan) -> list[tuple[str, str, str, Path]]:
    """The user and project folders to check for strays, in that order."""
    table = plan.table
    adapters = [row.name for row in takes.ROWS.values() if row.scan_strays]
    names = dict.fromkeys((*table, *adapters))
    out: list[tuple[str, str, str, Path]] = []
    for name in names:
        row = table.get(name)
        for kind in KIND_DIRS:
            kind_dir = row.harness_dir(kind) if row is not None else None
            if kind_dir is None and name in adapters:
                kind_dir = harness.place_dir(name, kind, table)
            if kind_dir is not None:
                out.append((USER, name, kind, Path(kind_dir)))
    for section, root in plan.roots.items():
        for name in names:
            for kind, dir_key in KIND_DIRS.items():
                rel = plan.project_dirs.get(name, {}).get(dir_key)
                if rel:
                    out.append((section, name, kind, Path(root) / rel))
    return out


def find(plan, git=None) -> list[Stray]:
    """Every stray, in the order of `place_dirs` and then by name; `git` an
    `ignores.Git` (a fresh one when None). See the module's docs."""
    from moxi import place

    from moxi_loadout import ignores

    git = ignores.Git() if git is None else git

    held = set(place.placed_targets())
    held |= {place.target_key(k) for k in plan.ledger.get("placed", {})}
    held |= {place.target_key(w.step.target) for w in plan.wants
             if w.step is not None and w.step.target is not None}
    held |= {place.target_key(w.item.dest) for w in plan.wants
             if w.item is not None and getattr(w.item, "dest", None) is not None}
    held |= {place.target_key(w.item.source) for w in plan.wants
             if w.harness == "muse" and w.kind == "skill" and w.item is not None and w.item.held}
    seen: set[str] = set()
    out: list[Stray] = []
    for section, harness, kind, place_dir in place_dirs(plan):
        key = place.target_key(place_dir)
        if key in seen:
            continue
        seen.add(key)
        try:
            names = sorted(n for n in os.listdir(place_dir) if not n.startswith("."))
        except OSError:
            continue
        tracked = _tracked(key, git) if names else set()
        if tracked is None:
            continue
        for name in names:
            if name in tracked:
                continue
            path = os.path.join(key, name)
            if place.target_key(path) in held:
                continue
            out.append(Stray(path, harness, kind, section))
    return out


def _tracked(place_dir: str, git) -> set[str] | None:
    """The names of `place_dir`'s entries git tracks (an entry holding a tracked file
    counts), empty outside a work tree, None when git doesn't answer."""
    from moxi_loadout import ignores, repo_link

    if not repo_link.in_work_tree(place_dir):
        return set()
    try:
        answer = git.run(place_dir, "ls-files", "-z", "--", ".")
    except ignores.GitError:
        return None
    if not answer.ok:
        return None
    return {f.split("/", 1)[0] for f in answer.text.split("\0") if f}


def stray_at(plan, path: str | os.PathLike) -> Stray:
    """The stray at `path`, or `Refused` when what is there is no stray."""
    from moxi import place

    key = place.target_key(os.path.abspath(os.path.expanduser(os.fspath(path))))
    for stray in find(plan):
        if place.target_key(stray.path) == key:
            return stray
    if not os.path.lexists(key):
        raise Refused(f"{key} is not there")
    raise Refused(f"{key} is no stray: it is not in a harness folder loadout places "
                  "into, or a placement holds it (moxi loadout status lists the strays)")


def source_name(stray: Stray) -> str:
    """The name the stray is taken under: a skill folder's name, an agent file's name
    less `.md` or `.toml`. `Refused` for what can't be a source of its kind."""
    from moxi_loadout.manifest import name_problem

    base = os.path.basename(stray.path)
    if stray.kind == "skill":
        if os.path.islink(stray.path) or not os.path.isfile(os.path.join(stray.path,
                                                                         "SKILL.md")):
            raise Refused(f"{stray.path} is not a skill folder holding SKILL.md")
        name = base
    else:
        stem, suffix = os.path.splitext(base)
        if os.path.islink(stray.path) or not os.path.isfile(stray.path) \
                or suffix not in AGENT_SUFFIXES:
            raise Refused(f"{stray.path} is not an agent file ending in "
                          + " or ".join(AGENT_SUFFIXES))
        name = stem
    if problem := name_problem(stray.kind, name):
        raise Refused(f"{stray.path}: {problem}")
    return name


def not_taken(stray: Stray) -> str | None:
    """Why `take` refuses an agent file for the folder it stands in; None when it doesn't.
    A Markdown source is read by Claude's names, so another harness's file would lose its
    limits."""
    suffix = os.path.splitext(stray.path)[1]
    row = takes.ROWS.get(stray.harness)
    if stray.kind != "agent" or suffix not in AGENT_SUFFIXES \
            or (row is not None and row.source_suffixes.get("agent") == suffix):
        return None
    if suffix == convert.TOML_SUFFIX:
        return (f"it is a {suffix} agent, which only {TOML_HARNESS} reads, in "
                f"{stray.harness}'s agents folder; move it aside, or put it in "
                f"{TOML_HARNESS}'s agents folder and take it from there")
    return (f"it is an agent of {stray.harness}'s, whose names for tools mean nothing to "
            "Claude, so its limits would be lost; move it aside, or, if it was written for "
            "Claude, put it in claude's agents folder and take it from there")


def copy_in(stray: Stray, name: str, loadout_dir: str | os.PathLike) -> Path:
    """Copy the stray into the loadout folder as a source of its kind under `name`;
    `Refused` when the folder already holds that name. Returns the source's path."""
    import shutil

    kind_dir = Path(loadout_dir) / KIND_DIRS[stray.kind]
    if stray.kind == "skill":
        dest, held = kind_dir / name, [kind_dir / name]
    else:
        dest = kind_dir / (name + os.path.splitext(stray.path)[1])
        held = [kind_dir / (name + suffix) for suffix in AGENT_SUFFIXES]
    for there in held:
        if os.path.lexists(there):
            raise Refused(f"the loadout folder holds {stray.kind} {name} already ({there}); "
                          "move the stray aside, or remove that one first")
    kind_dir.mkdir(parents=True, exist_ok=True)
    if stray.kind == "skill":
        shutil.copytree(stray.path, dest, symlinks=True)
    else:
        shutil.copy2(stray.path, dest)
    return dest


def take(path: str | os.PathLike, *, project: str | None = None, user: bool = False,
         loadout_dir=None, resolver=None, ask=None, say=None):
    """Take the stray at `path` into the loadout folder, list it, and install it; returns
    the install's `Outcome`, the lines naming what was copied and listed leading it.
    `project` (a section's name, root or key) or `user` names the section to list it in;
    neither means the stray's own. Raises `Refused` (see the module's docs) or
    `ManifestError`."""
    from moxi_loadout import install, planner, writes

    status = install.status_plan(loadout_dir=loadout_dir,
                                 resolver=resolver or planner.resolve_key)
    plan = status.plan
    from moxi.exit import REFUSED

    from moxi_loadout import ledger

    gone = ledger.missing_manifest(plan.manifest.path, plan.ledger)
    if gone:
        raise ManifestError(None, gone, exit_code=REFUSED)
    stray = stray_at(plan, path)
    name = source_name(stray)
    if why := not_taken(stray):
        raise Refused(f"{stray.path}: {why}")
    found = plan.manifest
    if user:
        section = found.user
    elif project is not None:
        section = found.section(project)
        if section is None or section.is_user:
            raise ManifestError(found.path, [f"no section [project.{project}]"])
    else:
        section = found.user if stray.section == USER else found.section(stray.section)
    if section is None:
        raise Refused(f"{stray.path} is in section {stray.section}'s folders, which the "
                      "manifest no longer has")
    if name in section.names(stray.kind):
        raise Refused(f"{section.name} lists {stray.kind} {name} already; a stray of that "
                      "name is in the way of its placement: moxi loadout install --replace "
                      f"{stray.path}")
    source = copy_in(stray, name, plan.loadout_dir)
    lines = [f"copied {stray.path} to {source}"]
    try:
        writes.add(stray.kind, name, project=None if section.is_user else section.name,
                   loadout_dir=plan.loadout_dir)
    except BaseException:
        _remove(source)
        raise
    lines.append(f"listed {stray.kind} {name} in "
                 + ("user" if section.is_user else f"project {section.name}"))
    scope = planner.Scope(item=(stray.kind, name))
    kw = {} if resolver is None else {"resolver": resolver}
    outcome = install.install(scope, replace=[stray.path], accept_diff=True, ask=ask,
                              loadout_dir=loadout_dir, say=say, **kw)
    outcome.lines[:0] = lines
    return outcome


def move_aside(path: str | os.PathLike, *, loadout_dir=None, resolver=None) -> dict:
    """Move the stray at `path` under the core's `displaced/` folder; returns `{target,
    copy, how, id, back}` as a run's `kept` names a copy (`how` `moved`). Raises `Refused`
    for a path that is no stray, `moxi.place.PartlyMoved` when a move across volumes
    copied it whole but removed it only partly, and `OSError` when the move fails
    otherwise (the stray where it was)."""
    from moxi import place

    from moxi_loadout import displaced, install, planner

    plan = install.status_plan(loadout_dir=loadout_dir,
                               resolver=resolver or planner.resolve_key).plan
    stray = stray_at(plan, path)
    kept = place.move_aside(stray.path, harness=stray.harness)
    return {"target": stray.path, "copy": os.fspath(kept), "how": "moved", "id": None,
            "back": displaced.back("moved", kept, stray.path)}


def _remove(path: Path) -> None:
    import shutil

    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        try:
            path.unlink()
        except OSError:
            pass


__all__ = ["KIND_DIRS", "AGENT_SUFFIXES", "TOML_HARNESS", "Stray", "Refused", "place_dirs",
           "find", "stray_at", "source_name", "not_taken", "copy_in", "take", "move_aside"]

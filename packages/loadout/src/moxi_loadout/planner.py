"""The planner: the manifest turned into `moxi.place.Item`s, planned through the core placer.

Rule: loadout always plans the whole manifest; what it applies may be less.

- The wanted set passed to `moxi.place.plan("loadout", ...)` is every skill and agent file
  the manifest lists and doesn't disable, in every section, whatever the verb. A scope
  (`--user`, `--project P`, one item's verb) chooses which planned steps are applied, never
  what is planned.
- An item that can't be resolved this run is **carried as it stands**: its project section
  is refused, its source is bad, its module doesn't load, or its harness has no project
  folder. The planner passes the `Item` loadout's ledger recorded at its last apply (or,
  with no record, one naming the target it would have), so the placer names the placement
  and keeps it; none of its steps is applied. An item never placed has nothing to carry.
- Only an item the manifest drops (from its section, or a harness from its list) or
  disables plans a `remove` (from a harness that isn't present only as
  `moxi_loadout.presence` says), and a module skill whose module is not installed: it reads
  `off`, and a placement of it loadout still holds (the module's uninstall failed to
  remove it) is removed.

Sources: an item's own `source` key wins; else `<folder>/skills/<n>/`, or
`<folder>/agents/<n>.md` or `<folder>/agents/<n>.toml`; else, in a project section, the
project's own copy in Claude's project folder for the kind, or for an agent its own
`<n>.toml` in Codex's project folder, or its own skill in `.agents/skills` (held:
placed from where it is, and nothing is placed onto it). A copy loadout placed
there itself (under a copy form) is not the
project's own. An item found both in the folder and held, or an agent found in both
forms (in the folder, or the project's own), is a clash, not an order. A missing or
symlinked source, a frontmatter (or `.toml`) `name` that differs, or a clash is
`bad-source`.

Targets: user scope takes the harness row's folder for the kind; project scope takes
`<root>/<project_folders[harness][kind]>/<name>`. A Markdown agent file goes to Claude (and
to a harness row the core's table adds) as it is and to Codex, OpenCode and Grok as a generated
file (`moxi_loadout.convert`) under `STATE/loadout/generated/<harness>/` (a project's under
a folder named for its root). A Codex `.toml` agent goes to Codex as it is, and to no
other harness: for each other one its want reads `off`, saying that harness doesn't read
a `.toml` agent, so a placement of the item made there before is removed. When the
manifest gives it extra Codex keys (`[agent.<n>.codex]`), Codex gets a generated copy
with those keys laid over the file's top-level keys (`convert.codex_overlay`); the
source is never written. A project's own `.toml` agent is read where it is, so its
extra keys are not used, and a note says so.

A module skill, `<module>/<skill>` in `[user] skills`, is planned with the rest. When
nobody has placed it, install places it as the module and takes it over
(`moxi_loadout.adoption`), so the module's own skills step finds it handed over.

States: `ok`, `partly`, `missing`, `stale`, `modified`, `blocked`, `would-commit`,
`bad-source`, `off`. `partly` is placed, and not holding in full in that harness: the
reason names the part, and the row says whether the person can mend it. An install can't,
so it leaves without fault.
A step the placer refused for a path in the way reads `blocked`, one whose path git tracks
`would-commit`, both by the step's cause, never its reason. A target git would commit
because nothing ignores it reads `would-commit` too (`moxi_loadout.ignores`). A placement
of loadout's edited where it stands (its copy edited, or a file saved over its link) that
holds what its source holds now, as it does once `copy-back` copied the edit into the
folder (`moxi_loadout.copyback`), reads `stale`: install moves it aside under
`displaced/`, as `--replace` would, and places the item again.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi.exit import ERROR, REFUSED, TEMPFAIL

from moxi_loadout import borrowed, convert, ledger, muse_agents, takes
from moxi_loadout.manifest import USER, Manifest, Section, is_module_skill

OWNER = "loadout"
#: The kinds the core placer places.
PLACED_KINDS = ("skill", "agent")
STATES = ("ok", "partly", "missing", "stale", "modified", "blocked", "would-commit",
          "bad-source", "off")
#: The states a run leaves without fault.
FINE = ("ok", "partly", "off")
#: The exit code each state gives an install when it is left after the write.
STATE_CODES = {"bad-source": ERROR, "missing": ERROR, "stale": ERROR, "blocked": REFUSED,
               "modified": REFUSED, "would-commit": REFUSED}
_KIND_DIRS = {"skill": "skills", "agent": "agents"}
_SHARED_SKILLS = Path(takes.PROJECT_SHARED_SKILLS)
_MUSE_SKILL_DIRS = tuple(Path(path) for path in takes.MUSE_PROJECT_SKILL_DIRS.values())
#: The kind and name a want of the global file carries, in `if-absent` mode.
GLOBAL_KIND = "global"


@dataclass(frozen=True)
class Resolution:
    """A project section's root, or why it can't be used this run: `line` and the exit
    code (`code`) the refusal gives. `every` marks a refusal that holds for every key
    section (projects unreadable or busy), so no other key is asked this run. `cause`
    names the refusal for the page (`CAUSES`), None with a root."""

    root: str | None
    line: str = ""
    code: int = REFUSED
    every: bool = False
    cause: str | None = None


#: Why a key section can't be used: projects isn't installed, has no such project,
#: can't be read, is busy, has no root for it, or can't be loaded.
CAUSES = ("no-projects", "not-found", "unreadable", "busy", "no-root", "unloadable")


def resolve_key(key: str) -> Resolution:
    """A key section's root, through projects (`moxi_loadout.projects_link`). Without
    projects every key section is refused."""
    from moxi_loadout import projects_link

    return projects_link.resolve(key)


@dataclass
class Want:
    """One manifest item for one harness in one section, and what the plan says of it.

    `item` is the `Item` passed for it, or None when it is carried or not wanted.
    `carried` holds the items passed in its place. `state` is set when the planner
    decides it without the placer (`bad-source`, `off`, a refused section), with `reason`
    and `code`; a global file's generated file edited by hand keeps its `reason` without a
    `state`. `generated` is the converted file to write first, when it needs writing
    (its bytes None when nothing would be written there).
    """

    section: Section
    kind: str
    name: str
    harness: str
    item: object = None
    carried: tuple = ()
    state: str | None = None
    reason: str = ""
    code: int = 0
    module: str | None = None
    generated: tuple | None = None   # (path, bytes, file state now)
    source: Path | None = None
    description: str | None = None
    notes: tuple[str, ...] = ()
    step: object = None
    adoptable: bool = False
    commit: str | None = None   # why git would commit its target, when it would
    ignores: bool = False   # git would commit it, and install covers it with its ignore file
    #: loadout's placement here was edited where it stands, and holds what the source holds
    #: (copy-back copied the edit into the source, or both were edited alike): `stale`,
    #: and install places it again.
    same_as_source: bool = False
    #: The harness takes no item of this kind or form (`Row.unsupported`).
    unsupported: bool = False
    #: What of it doesn't hold in its harness once placed, and whether the person can mend
    #: that.
    partly: str = ""
    mendable: bool = False
    inactive: str = ""
    #: The Claude file that supplies Grok's shared text in if-absent mode.
    borrowed_global: Path | None = None
    #: A project skill served by a shared or another harness's copy.
    borrowed_skill: Path | None = None
    #: The placer still records Grok's global file, which was edited at its target.
    edited_placement: bool = False

    @property
    def scope(self) -> str:
        return USER if self.section.is_user else self.section.name

    def label(self) -> str:
        if self.kind == GLOBAL_KIND:
            return f"the global file for {self.harness}"
        where = "" if self.section.is_user else f" in {self.section.label()}"
        return f"{self.kind} {self.name} for {self.harness}{where}"


@dataclass(frozen=True)
class Row:
    """One line of the run's report: an item for one harness, or a placement no longer
    wanted (`kind` and `name` from its record, when it has one). `replaceable` says that
    `install --replace` places over what stands in its way: an occupant (one git tracks
    among them) or a file edited by hand. `mendable` says that the person can mend
    some of what a `partly` row doesn't hold, or bring calls to a hook that is `off` for the
    way its matcher is written; it is false in every other state. `unsupported` marks an
    `off` row whose harness takes no item of that kind or form, and no other `off` row: not
    one switched off, or one whose module isn't installed or is broken. The page's view
    has it (`moxi_loadout.view`), `status --json` doesn't."""

    scope: str | None
    kind: str
    name: str
    harness: str
    state: str
    reason: str = ""
    target: str | None = None
    code: int = 0
    replaceable: bool = False
    mendable: bool = False
    unsupported: bool = False
    #: An independent read of a copy of this off item, shown as information in the doctor.
    borrowed: bool = False

    @property
    def needs_you(self) -> bool:
        """The person has something to do about it: any state not in `FINE`, or a `partly`
        or `off` row they can mend."""
        return self.state not in FINE or self.mendable

    def line(self) -> str:
        where = "" if self.scope in (None, USER) else f" in project {self.scope}"
        text = f"{self.state:<12} {self.kind} {self.name} for {self.harness}{where}"
        return text + (f": {self.reason}" if self.reason else "")

    def as_json(self) -> dict:
        return {"scope": self.scope, "kind": self.kind, "name": self.name,
                "harness": self.harness, "state": self.state, "reason": self.reason,
                "target": self.target, "replaceable": self.replaceable,
                "mendable": self.mendable}


@dataclass
class Plan:
    """The whole manifest's plan: `wants`, the `removals` the placer planned, the core
    harness table's lines, the items the manifest lists where they can't be written and
    the section refusals (`lines`), and the conversion notes."""

    manifest: Manifest
    loadout_dir: Path
    ledger: dict
    wants: list[Want] = field(default_factory=list)
    removals: list = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    refused: dict[str, Resolution] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    #: The targets of loadout's own copied files, read once.
    copies: set[str] | None = None
    #: The harness table's names, in its order: the harnesses every item is planned for.
    harnesses: list[str] = field(default_factory=list)
    #: The core's harness table, by name, whose folders win over loadout's own.
    table: dict = field(default_factory=dict)
    #: Each project section's root, by the section's name, for those that resolved.
    roots: dict[str, str] = field(default_factory=dict)
    #: The `project_folders` setting as `settings` reads it: per harness, `{skills,
    #: agents}`, each relative to a project's root.
    project_dirs: dict[str, dict[str, str]] = field(default_factory=dict)
    #: Harnesses with a project skill folder set by the user.
    explicit_skill_dirs: frozenset[str] = frozenset()
    #: Project skill wants grouped by their physical project root and item name.
    project_skills: dict[tuple[Path, str], list[Want]] = field(default_factory=dict)
    #: The harnesses that aren't present, which get only the items that name them
    #: (`moxi_loadout.presence`), and the scope of the run the plan is for.
    absent: frozenset[str] = frozenset()
    scope: Scope = field(default_factory=lambda: Scope())
    #: The bytes the run leaves in a harness file, by path, for those it hasn't written yet,
    #: and what OpenCode then finds for each project's agents (`opencode_agents.added`), by
    #: root, None for every project's.
    planned: dict[str, bytes] = field(default_factory=dict)
    opencode: dict = field(default_factory=dict)

    @property
    def resolved_all(self) -> bool:
        """Whether every section resolved, so a remove with no record may be applied."""
        return not self.refused

    def record(self, step) -> dict | None:
        return self.ledger["placed"].get(str(step.target))

    def skill_project(self, step) -> tuple[Path, str] | None:
        """The project of a removal, also when only the core placer records it."""
        from moxi.place import target_key

        if step.item.kind != "skill" or step.item.dest is None:
            return None
        name = step.item.name
        record = self.record(step)
        if record is not None:
            root = self.roots.get(record.get("section"))
            return (Path(root).resolve(), name) if root is not None else None
        native = self.project_dirs.get(step.item.harness, {}).get("skills")
        skill_dirs = [_SHARED_SKILLS, *_MUSE_SKILL_DIRS]
        if native is not None:
            skill_dirs.append(Path(native))
        for root in self.roots.values():
            real = Path(root).resolve()
            if str(step.target) in {target_key(real / d / name) for d in skill_dirs}:
                return real, name
        return None

    def stands(self, step) -> bool:
        """Whether the placement the placer would take out in `step` is left as it is,
        since its harness isn't present (`presence.stands`)."""
        from moxi_loadout import presence

        if step.item.harness not in self.absent:
            return False
        if self.skill_project(step) is not None \
                and self.manifest.harnesses("skill", step.item.name) is not None:
            return False
        r = self.record(step)
        if r is None:
            project = self.skill_project(step)
            if project is None:
                return True
            root, name = project
            return any(Path(path).resolve() == root and presence.stands(
                self.manifest, self.scope, section, "skill", name, step.item.harness)
                for section, path in self.roots.items())
        return presence.stands(self.manifest, self.scope, r.get("section"),
                               str(r.get("kind")), str(r.get("item")), step.item.harness)

    def waits_for_skill(self, step) -> bool:
        """A project skill's old path can go once every replacement already stands."""
        from moxi.place import target_key

        key = self.skill_project(step)
        if key is None:
            return False
        root, name = key
        shared = str(step.target) == target_key(root / _SHARED_SKILLS / name)
        if shared:
            readers = takes.PROJECT_SHARED_SKILL_READERS
        else:
            readers = {step.item.harness}
            if str(step.target) in {target_key(root / d / name) for d in _MUSE_SKILL_DIRS}:
                readers.add("muse")
        return any(w.harness in readers and w.state != "off"
                   and (w.step is None or w.step.action != "keep" or w.inactive)
                   for w in self.project_skills.get(key, ()))


@dataclass(frozen=True)
class Scope:
    """Which planned steps a run applies: every one (no field set), the user section's,
    named project sections', or one item's (`item`, `(kind, name)`, in `sections` when
    given)."""

    user: bool = False
    projects: tuple[str, ...] = ()
    item: tuple[str, str] | None = None

    @property
    def whole(self) -> bool:
        return not (self.user or self.projects or self.item)

    def sections(self) -> set[str] | None:
        if not (self.user or self.projects):
            return None
        return ({USER} if self.user else set()) | set(self.projects)

    def covers(self, scope: str | None, kind: str | None, name: str | None) -> bool:
        if kind == GLOBAL_KIND:
            # The global file is touched only by a whole run and by the global verbs.
            return self.whole or self.item == (GLOBAL_KIND, GLOBAL_KIND)
        named = self.sections()
        if named is not None and scope not in named:
            return False
        return self.item is None or self.item == (kind, name)


# -- building the plan ---------------------------------------------------------------------

def build(manifest: Manifest, machine, data: dict, *,
          resolver: Callable[[str], Resolution] = resolve_key,
          absent: frozenset[str] = frozenset(), scope: Scope = Scope(),
          planned: dict[str, bytes] | None = None) -> Plan:
    """Every want of the manifest, resolved, with its generated file and its carried items.
    Plans nothing yet (see `run`): a caller may write the generated files first. A harness
    in `absent` gets only the items that name it. `planned` gives the bytes the run will
    leave in a harness file that an agent's file depends on."""
    from moxi import config, place

    from moxi_loadout.settings import PROJECT_DIRS

    rows, skipped = place.harnesses()
    # A harness the core's table has no folder for is loadout's own adapter row, and
    # its placements get an explicit destination (`harness.place_dir`).
    every = takes.names(rows)
    given = [h for h in every if h not in absent]
    explicit = (machine.settings[PROJECT_DIRS]
                if machine.settings.source(PROJECT_DIRS) != config.DEFAULT else {})
    plan = Plan(manifest, Path(machine.source), data, lines=list(skipped),
                harnesses=every, table=rows, project_dirs=dict(machine.project_dirs),
                explicit_skill_dirs=frozenset(h for h, dirs in explicit.items() if "skills" in dirs),
                absent=absent,
                scope=scope, planned=planned or {})
    plan.lines += [r.line for r in manifest.refused]
    user_skills = set(manifest.user.names("skill"))
    sticky = None
    for section in manifest.sections():
        root = None
        if section.where == "key":
            res = sticky if sticky is not None else resolver(section.name)
            if res.every:
                sticky = res
            if res.root is None:
                plan.refused[section.name] = res
                if res.line not in plan.lines:
                    plan.lines.append(res.line)
            root = res.root
        elif section.where == "path":
            root = section.root
        if root is not None:
            plan.roots[section.name] = os.fspath(root)
        for kind in PLACED_KINDS:
            for name in section.names(kind):
                harnesses = manifest.harnesses(kind, name)
                for harness in (given if harnesses is None else harnesses):
                    want = _want(plan, machine, section, root, kind, name, harness, user_skills)
                    plan.wants.append(want)
                    if kind == "skill" and root is not None and not want.module:
                        key = Path(root).resolve(), name
                        plan.project_skills.setdefault(key, []).append(want)
    _route_project_skills(plan)
    _share_project_agents(plan)
    for (agents_dir, user), wants in muse_agent_dirs(plan).items():
        reason = _muse_agent_link(agents_dir, user=user, replace_own=True)
        if not reason:
            continue
        for want in wants:
            filename = want.item.dest.name
            want.generated = want.item = None
            _carry(plan, want, "blocked", reason, REFUSED, filename=filename,
                   root=plan.roots.get(want.scope), machine=machine)
    plan.wants += _global_wants(plan, manifest, given)
    return plan


def _global_wants(plan: Plan, manifest: Manifest, every) -> list[Want]:
    """In `if-absent` mode, each harness's global file placed where the harness has none:
    the shared file while the harness has no part in use, else its generated file
    (`moxi_loadout.globalfile`); an existing file is left alone. In the other modes, a
    placement of a generated file edited by hand is carried as it stands. A user's file
    that reaches another harness's global file, part or generated file through links
    reads `blocked`, and that other harness's placement is not placed or re-pointed."""
    from moxi import place
    from moxi.place import Item

    from moxi_loadout import globalfile
    from moxi_loadout import harness as hz

    source = Path(manifest.global_file)
    names = [h for h in every if h in takes.ROWS and takes.ROWS[h].global_form]
    states = placed_states()
    mine = {path for path, state in states.items() if state != "modified"}
    dests = {h: hz.global_file(h) for h in names}
    occupied = {h for h in names if os.path.lexists(dests[h])
                and not _placed_here(dests[h], mine, source, globalfile.generated_path(h))}
    in_use = globalfile.parts(source)
    blocked = _crossed_links(source, dests, occupied, in_use)
    out = []
    for h in names:
        dest, gen = dests[h], globalfile.generated_path(h)
        want = Want(manifest.user, GLOBAL_KIND, GLOBAL_KIND, h)
        out.append(want)
        kept = os.path.realpath(dest) == os.path.realpath(gen) and h not in occupied \
            and globalfile.generated_state(gen) == "modified"
        if kept:
            # Edited by hand: the placement stands as it is, whatever the mode or the parts.
            want.item = Item(gen, h, dest.name, "agent", dest=dest)
            want.generated = (gen, None, "modified")
            want.reason = _edited_reason(gen, source, h)
            if manifest.global_mode != "if-absent":
                want.item = None
                want.state, want.code = "modified", REFUSED
                want.reason = _edited_reason(gen, source, h)
                want.carried = _global_items(plan, h, gen, dest)
            continue
        if manifest.global_mode != "if-absent":
            out.pop()
            continue
        if h == "grok":
            want.edited_placement = edited(place.target_key(dest), "copy", states)
        if h in blocked:
            want.state, want.reason, want.code = "blocked", blocked[h], REFUSED
            want.carried = () if h in occupied else _global_items(plan, h, None, dest)
            continue
        if not source.is_file() or source.is_symlink():
            want.state, want.reason, want.code = ("bad-source", f"no global text at "
                                                  f"{source}", ERROR)
            want.carried = _global_items(plan, h, None, dest)
            continue
        part = in_use.get(h)
        if (h in occupied and not want.edited_placement) or (part is None and h != "muse"):
            want.item = Item(source, h, dest.name, "agent", dest=dest)
            continue
        try:
            files = [source, part] if part is not None else [source]
            text = globalfile.assemble(globalfile.read(file) for file in files)
        except (OSError, UnicodeDecodeError) as exc:
            want.state, want.code = "bad-source", ERROR
            want.reason = f"{globalfile.named(files)} can't be read ({exc})"
            want.carried = _global_items(plan, h, None, dest)
            continue
        if h == "muse" and not text:
            out.pop()
            continue
        if part is None:
            want.item = Item(source, h, dest.name, "agent", dest=dest)
            continue
        data = globalfile.generated_bytes(files, text)
        try:
            now = gen.read_bytes()
        except OSError:
            now = None
        current = None if now is None else (
            "same" if now == data else globalfile.generated_state(gen))
        want.item = Item(gen, h, dest.name, "agent", dest=dest)
        want.generated = (gen, data, current)
        if current == "modified":
            want.reason = _edited_reason(gen, source, h)
    return out


def _crossed_links(source: Path, dests: dict, occupied: set, in_use: dict) -> dict[str, str]:
    """`if-absent`'s real-path rule: each user's harness file whose links reach another
    harness's global file while that harness has a part (so loadout would place or keep
    its generated file there), or whose real path is another harness's part or generated
    file. Both harnesses read `blocked`; the reason is the same line."""
    from moxi_loadout import globalfile

    out: dict[str, str] = {}
    for h in occupied:
        chain = _chain(dests[h])
        real = os.path.realpath(dests[h])
        for g, dest in dests.items():
            if g == h:
                continue
            theirs = {os.path.realpath(globalfile.part_path(source, g)),
                      os.path.realpath(globalfile.generated_path(g))}
            if real in theirs or (os.path.abspath(dest) in chain and g in in_use):
                line = (f"{dests[h]} reaches {g}'s global file or part through links "
                        f"({real}), so {h} would read {g}'s part; loadout leaves both: "
                        "make it a file of its own")
                out[h] = line
                out.setdefault(g, line)
    return out


def _placed_here(dest: Path, mine: set, source: Path, gen: Path) -> bool:
    """Whether `dest` is loadout's placement of a global file: the placer records it, and
    it is a copy or a link straight to the shared file or the harness's generated file (a
    user's link to another file that reaches the same place is not)."""
    from moxi import place

    if place.target_key(dest) not in mine:
        return False
    if not os.path.islink(dest):
        return True
    chain = _chain(dest)
    return bool(chain) and chain[0] in (os.path.abspath(source), os.path.abspath(gen))


def _chain(path) -> list[str]:
    """The paths a link passes through on its way to a file, `path` itself excluded, each
    spelled as the system spells a path (`moxi.paths.link_target`)."""
    from moxi.paths import link_target

    out, seen = [], set()
    here = os.path.abspath(path)
    while os.path.islink(here) and here not in seen and len(out) < 40:
        seen.add(here)
        here = os.path.normpath(os.path.join(os.path.dirname(here), link_target(here)))
        out.append(here)
    return out


def _global_items(plan: Plan, harness: str, gen, dest) -> tuple:
    """The placement of `harness`'s global file loadout's ledger records, else one naming
    `gen` (or nowhere) at `dest`, so the placer keeps whatever is there."""
    from moxi.place import Item

    from moxi_loadout import stores

    items = [ledger.item_of(r) for r in plan.ledger["placed"].values()
             if (r.get("kind"), r.get("harness")) == (GLOBAL_KIND, harness)]
    items = [i for i in items if i is not None]
    if items:
        return tuple(items)
    where = gen if gen is not None else stores.state_dir() / ".carried" / Path(dest).name
    return (Item(where, harness, Path(dest).name, "agent", dest=dest),)


def _edited_reason(gen, source, harness: str) -> str:
    from moxi_loadout import globalfile

    part = globalfile.part_path(source, harness)
    return (f"{gen} was edited by hand, and {harness} reads it; to keep the edit copy it "
            f"into {source} or {part.name}, then run moxi loadout install --replace "
            f"global:global@{harness}")


def _want(plan: Plan, machine, section: Section, root, kind, name, harness,
          user_skills) -> Want:
    want = Want(section, kind, name, harness)
    if section.is_disabled(kind, name, harness):
        want.state, want.reason = "off", "disabled"
        return want
    if kind == "agent" and harness in takes.ROWS and takes.ROWS[harness].agent.form is None:
        want.state, want.reason = "off", takes.ROWS[harness].agent.off
        want.unsupported = True
        return want
    refusal = plan.refused.get(section.name) if section.where == "key" else None
    if refusal is not None:
        return _carry(plan, want, "blocked", refusal.line, refusal.code)
    if kind == "skill" and is_module_skill(name):
        return _module_want(plan, want, user_skills)
    try:
        source, held, fields, body = _source(plan, machine, section, root, kind, name)
    except _BadSource as exc:
        return _carry(plan, want, "bad-source", str(exc), ERROR,
                      filename=_filename(kind, name, harness), root=root, machine=machine)
    want.source = source
    description = fields.get("description")
    want.description = description if isinstance(description, str) else None
    filename = name + (convert.SOURCE_SUFFIX if kind == "agent" else "")
    if kind == "agent" and convert.is_toml(source):
        if harness != takes.TOML_HARNESS:
            want.state, want.unsupported = "off", True
            want.reason = (f"{source.name} is a Codex agent; {harness} doesn't read a "
                           f"{convert.TOML_SUFFIX} agent")
            return want
        filename = name + convert.TOML_SUFFIX
        extra = plan.manifest.item("agent", name).get(harness)
        if extra and held:
            want.notes = (f"{harness} agent {name}: its [agent.{name}.{harness}] keys are "
                          f"not used; the project's own {source} is read where it is",)
        elif extra:
            try:
                text = convert.codex_overlay(source.read_bytes(), extra)
            except (OSError, convert.FrontmatterError) as exc:
                return _carry(plan, want, "bad-source", f"{source} {_why(exc)}", ERROR,
                              filename=filename, root=root, machine=machine)
            source = _generated(plan, want, root, name, source, text)
    elif kind == "agent" and convert.converter(harness) is not None:
        source, filename = _generate(plan, want, root, name, source, fields, body)
        if want.state == "blocked":
            return _carry(plan, want, want.state, want.reason, want.code,
                          filename=_filename(kind, name, harness), root=root, machine=machine)
        if want.state is not None:
            return want
        held = False
    if root is None:
        dest = _own_dest(plan, harness, kind, filename)
    else:
        project_dir = machine.project_dirs.get(harness, {}).get(_KIND_DIRS[kind])
        if project_dir is None:
            return _carry(plan, want, "blocked",
                          f"harness {harness} has no project folder for {_KIND_DIRS[kind]} "
                          "(the setting project_folders)", REFUSED, filename=filename)
        dest = Path(root) / project_dir / filename
    if harness == "muse" and kind == "skill":
        if problem := _muse_skill(want, fields, dest if root is None else None):
            return _carry(plan, want, "blocked", problem, REFUSED,
                          filename=filename, root=root, machine=machine)
    if harness == "antigravity" and kind == "skill" and root is None:
        _antigravity_skill(want, name)
    from moxi.place import Item

    shared = root is not None and dest is not None \
        and dest.relative_to(root).parts[0] == ".agents"
    form = "copy" if kind == "agent" and (shared or harness == "muse") else None
    want.item = Item(Path(source), harness, filename, kind, dest=dest, held=held, form=form,
                     root=Path(root) if held else None)
    if harness == "muse" and kind == "agent" and shared and _antigravity_present():
        warning = "Antigravity can read this project agent and may hang on Muse's tools."
        want.partly = " ".join(filter(None, (want.partly, warning)))
    return want


def _antigravity_present() -> bool:
    from moxi_loadout import presence

    return presence.is_present("antigravity")


def muse_agent_dirs(plan: Plan) -> dict[tuple[Path, bool], list[Want]]:
    """Directories with a Muse agent want, with user scope distinguished from projects."""
    out: dict[tuple[Path, bool], list[Want]] = {}
    for want in plan.wants:
        if want.harness == "muse" and want.kind == "agent" and want.item is not None:
            out.setdefault((want.item.dest.parent, want.section.is_user), []).append(want)
    return out


def _muse_agent_link(agents_dir: Path, *, user: bool, replace_own: bool = False) -> str:
    """Why Muse drops the agents directory. A proven Loadout link can be replaced."""
    from moxi import place

    from moxi_loadout import harness

    home = harness.home("muse") if user else None
    ours = None
    try:
        for link in muse_agents.links(agents_dir, home=home):
            if replace_own and link.parent == agents_dir:
                if ours is None:
                    ours = {place.target_key(p.path) for p in place.status(OWNER)
                            if p.harness == "muse" and p.kind == "agent"
                            and p.form == "link" and p.state in ("ok", "stale")}
                if place.target_key(link) in ours:
                    continue
            return (f"Muse skips every agent in {agents_dir} while {link} is a link. "
                    "Move the link aside or replace it with a regular file or directory")
    except OSError as exc:
        return f"Can't check {agents_dir} for links: {_why(exc)}"
    return ""


#: Why Muse gets no agent file of its own where Antigravity's stands in its place.
MUSE_AGENT_SHARED = ("Antigravity's agent file stands in .agents/agents in its place; Muse "
                     "drops that file, whose mainAgent key it doesn't know, so Muse gets none "
                     "here while the agent goes to Antigravity")


def _share_project_agents(plan: Plan) -> None:
    """A project agent wanted for Muse and Antigravity in one place: Antigravity's file is
    placed there, and Muse's want reads `off` (`MUSE_AGENT_SHARED`). Once Antigravity no
    longer wants it, Muse gets its own again."""
    from moxi import place

    taken = {place.target_key(w.item.dest) for w in plan.wants
             if w.harness == "antigravity" and w.kind == "agent" and w.item is not None
             and w.item.dest is not None and w.scope != USER}
    for want in plan.wants:
        if want.harness == "muse" and want.kind == "agent" and want.item is not None \
                and want.item.dest is not None and place.target_key(want.item.dest) in taken:
            want.item = want.generated = None
            want.partly, want.mendable = "", False
            want.state, want.reason, want.unsupported = "off", MUSE_AGENT_SHARED, True


def muse_agent_blocks(plan: Plan) -> dict[tuple[str, str], str]:
    """The reason for each Muse agent that is unreadable where it stands."""
    return {(want.scope, want.name): reason
            for (agents_dir, user), wants in muse_agent_dirs(plan).items()
            if (reason := _muse_agent_link(agents_dir, user=user))
            for want in wants}


def _module_want(plan: Plan, want: Want, user_skills) -> Want:
    import importlib.resources

    from moxi import modules

    module, _, skill = want.name.partition("/")
    want.module = module
    if not want.section.is_user:
        return _carry(plan, want, "blocked", "a module's skill is placed at user scope "
                      "only; list it in [user]", REFUSED, filename=skill)
    if skill in user_skills:
        want.state = "blocked"
        want.reason = f"your own skill {skill} has that name, and it wins"
        want.code = REFUSED
        return want
    found = modules.load(module)
    if found.state == "absent":
        # Not carried: a placement of it loadout still holds (one the module's uninstall
        # couldn't remove) plans its `remove`, so nothing is left dangling.
        want.state, want.reason = "off", f"{module} is not installed"
        return want
    if not found.ok:
        return _carry(plan, want, "off", f"{module} is broken", 0, filename=skill)
    try:
        skills_dir = importlib.resources.files(found.package).joinpath(found.skills or "")
        ok = found.skills is not None and isinstance(skills_dir, Path) \
            and (skills_dir / skill).is_dir()
    except (ImportError, TypeError, ValueError, OSError):
        ok = False
    if not ok:
        return _carry(plan, want, "bad-source", f"{module} ships no skill {skill}", ERROR,
                      filename=skill)
    from moxi.place import Item

    want.source = Path(skills_dir) / skill
    try:
        fields, _ = convert.read(want.source / "SKILL.md")
    except (OSError, convert.FrontmatterError):
        fields = {}
    description = fields.get("description")
    want.description = description if isinstance(description, str) else None
    dest = _own_dest(plan, want.harness, "skill", skill)
    if want.harness == "muse" and (problem := _muse_skill(want, fields, dest)):
        return _carry(plan, want, "blocked", problem, REFUSED, filename=skill)
    if want.harness == "antigravity":
        if not fields:
            return _carry(plan, want, "blocked",
                          f"Antigravity lists no skill without frontmatter. Add a name and "
                          f"a description to {want.source / 'SKILL.md'}.", REFUSED,
                          filename=skill)
        _antigravity_skill(want, skill)
    want.item = Item(want.source, want.harness, skill, dest=dest)
    return want


def _antigravity_skill(want: Want, name: str) -> None:
    """Mark `want`, a user skill, `partly` when Antigravity reads a skill of the same
    name from a folder it reads first (`takes.ANTIGRAVITY_FIRST_SKILLS`)."""
    if found := borrowed.antigravity_first_skill(name):
        want.partly = " ".join(filter(None, (
            want.partly, f"Antigravity reads the skill of this name at {found} first, so "
                         "this one isn't used; remove that copy to use this one.")))
        want.mendable = True


def _muse_skill(want: Want, fields: Mapping, dest: Path | None) -> str:
    if not borrowed.skill_has_description(fields):
        return f"Muse needs a description. Add one to {want.source / 'SKILL.md'}."
    if dest is not None:
        want.inactive = borrowed.muse_skill_off(dest / "SKILL.md")
    return ""


def _route_project_skills(plan: Plan) -> None:
    """Choose one shared copy, or Muse's first readable native project copy."""
    from moxi import place

    for (root, name), wants in plan.project_skills.items():
        shared = root / _SHARED_SKILLS / name
        viable = [w for w in wants if w.item is not None]
        if not viable:
            continue
        shared_key = place.target_key(shared)
        named_shared = {w.harness for w in viable if w.harness in plan.explicit_skill_dirs
                        and place.target_key(w.item.dest) == shared_key}
        later_copy = None
        native = {place.target_key(w.item.dest): w.item for w in viable
                  if w.harness in takes.MUSE_PROJECT_SKILL_DIRS}
        for skill_dir in _MUSE_SKILL_DIRS:
            path = root / skill_dir / name
            source = _project_copy(plan, path, name, description=True)
            if source or place.target_key(path) in native:
                later_copy = path, source
                break
        personal = _project_copy(plan, shared, name)
        has_native = later_copy is not None or bool(
            named_shared.intersection(takes.MUSE_PROJECT_SKILL_DIRS))
        copy_shared = any(w.harness == "antigravity" for w in viable) or (
            not has_native and any(w.harness == "muse" for w in viable))
        share = personal or bool(named_shared) or copy_shared
        carried = not share and _carried_shared_skill(plan, wants, shared)
        for want in viable:
            item = want.item
            automatic = want.harness not in plan.explicit_skill_dirs
            alias = automatic and want.harness in takes.PROJECT_SHARED_SKILL_ALIASES
            if carried and alias:
                want.borrowed_skill = shared
                want.carried = (replace(item, dest=shared),)
                want.item = None
                if want.harness == "muse":
                    want.inactive = borrowed.muse_skill_off(shared / "SKILL.md", root=root)
                want.state, want.reason, want.code = _standing(want)
                continue
            use_shared = (alias and share) or want.harness in named_shared
            if use_shared:
                item = replace(item, dest=shared, form="copy" if copy_shared else None)
                if personal:
                    # A source kept in place needs no symlink probe in its parent folder.
                    item = replace(item, source=shared, held=True, root=root, form="copy")
            elif automatic and want.harness == "muse":
                dest, held = later_copy
                item = replace(item, dest=dest, form=None)
                if held:
                    item = replace(item, source=dest, held=True, root=root, form="copy")
                else:
                    item = replace(native[place.target_key(dest)], harness=want.harness)
            if want.harness == "muse":
                if personal and use_shared and not _project_copy(
                        plan, shared, name, description=True):
                    want.state, want.code = "blocked", REFUSED
                    want.reason = f"Muse needs a description. Add one to {shared / 'SKILL.md'}."
                    want.borrowed_skill = shared
                    want.item = None
                    continue
                want.inactive = borrowed.muse_skill_off(item.dest / "SKILL.md", root=root)
            reads_shared = use_shared and (personal or (alias and (
                named_shared or want.harness == "codex")))
            if reads_shared or (want.harness == "muse" and automatic and not use_shared):
                want.borrowed_skill = item.dest
            want.item = item


def _carried_shared_skill(plan: Plan, wants: list[Want], shared: Path) -> bool:
    """A refused or absent harness still keeps its managed shared copy."""
    from moxi.place import target_key

    from moxi_loadout import presence

    fields = _skill_fields(shared)
    if fields.get("name") != shared.name or not borrowed.skill_has_description(fields):
        return False
    key = target_key(shared)
    if any(item.dest is not None and target_key(item.dest) == key
           for want in wants for item in want.carried):
        return True
    record = plan.ledger["placed"].get(key, {})
    harness = record.get("harness")
    return harness in plan.absent and presence.stands(
        plan.manifest, plan.scope, record.get("section"), "skill", shared.name, harness)


def _skill_fields(skill_dir: Path) -> Mapping:
    try:
        fields, _ = convert.read(skill_dir / "SKILL.md")
    except (OSError, ValueError, RecursionError):
        return {}
    return fields


def _project_copy(plan: Plan, path: Path, name: str, *, description: bool = False) -> bool:
    """A skill held by the project, outside the placer's ownership."""
    from moxi import place

    if not path.is_dir() or path.is_symlink() or path.is_junction() \
            or _copied_by_loadout(plan, path):
        return False
    key = place.target_key(path)
    record = plan.ledger["placed"].get(key)
    if record is not None:
        item = ledger.item_of(record)
        if item is None or not item.held or place.target_key(item.source) != key:
            return False
    fields = _skill_fields(path)
    return fields.get("name") == name and (
        not description or borrowed.skill_has_description(fields))


def read_project_skill(plan: Plan, row: Row) -> Row:
    """During a move back to native folders, the shared copy still gets read; and Muse
    reads a project's own copy while another harness's copy it would read first is
    missing."""
    if row.kind == "skill" and row.harness == "muse" and row.state == "missing":
        return _muse_reads_held(plan, row)
    if row.kind != "skill" or row.harness not in takes.PROJECT_SHARED_SKILL_ALIASES \
            or row.target is None \
            or row.state not in ("ok", "off"):
        return row
    root = plan.roots.get(row.scope)
    if root is None:
        return row
    if row.harness in plan.explicit_skill_dirs:
        return row
    root = Path(root).resolve()
    shared = root / _SHARED_SKILLS / row.name
    if Path(row.target) == shared:
        return row
    fields = _skill_fields(shared)
    if fields.get("name") != row.name or not borrowed.skill_has_description(fields):
        return row
    inactive = (borrowed.muse_skill_off(shared / "SKILL.md", root=root)
                if row.harness == "muse" else "")
    return replace(row, target=str(shared), state="off" if inactive else "ok",
                   reason=inactive or f"{row.harness} reads this project skill at {shared}")


def _muse_reads_held(plan: Plan, row: Row) -> Row:
    """A missing Muse row, as Muse reads the skill now: from the project's own copy in a
    folder Muse goes through, when there is one."""
    from moxi import place

    root = plan.roots.get(row.scope)
    if root is None or row.target is None:
        return row
    root = Path(root).resolve()
    for skill_dir in _MUSE_SKILL_DIRS:
        path = root / skill_dir / row.name
        if place.target_key(path) == place.target_key(row.target) \
                or not _project_copy(plan, path, row.name, description=True):
            continue
        inactive = borrowed.muse_skill_off(path / "SKILL.md", root=root)
        return replace(row, target=str(path), state="off" if inactive else "ok", code=0,
                       reason=inactive or f"muse reads this project skill at {path}")
    return row


def _own_dest(plan: Plan, harness: str, kind: str, filename: str) -> Path | None:
    """Where `filename` goes at user scope for a harness loadout places for by itself;
    None where the core's harness table gives the folder."""
    from moxi_loadout import harness as hz

    place_dir = hz.place_dir(harness, kind, plan.table)
    return None if place_dir is None else place_dir / filename


class _BadSource(Exception):
    pass


def _source(plan: Plan, machine, section: Section, root, kind, name):
    """The item's source, whether it is held, and an agent's frontmatter and body (a
    `.toml` agent's keys, and no body)."""
    from moxi import place

    filename = name + (convert.SOURCE_SUFFIX if kind == "agent" else "")
    own = plan.manifest.source_of(kind, name)
    held = False
    if own is not None:
        source = own
    else:
        mine = plan.loadout_dir / _KIND_DIRS[kind] / filename
        if kind == "agent":
            forms = [plan.loadout_dir / "agents" / (name + suffix)
                     for suffix in convert.SOURCE_FORMS]
            found = [p for p in forms if os.path.lexists(p)]
            if len(found) > 1:
                raise _BadSource(f"clash: {found[0]} and {found[1]}")
            mine = found[0] if found else mine
        theirs = _theirs(machine, root, kind, name)
        shared = Path(root) / _SHARED_SKILLS / name if root is not None and kind == "skill" else None
        real = [t for t in theirs if t.exists() and not t.is_symlink()
                and not (t.is_junction() and (t == shared
                                             or place.target_key(t) in plan.ledger["placed"]))
                and not _copied_by_loadout(plan, t)]
        if os.path.lexists(mine) and real:
            raise _BadSource(f"clash: {mine} and the project's own {real[0]}")
        if len(real) > 1:
            raise _BadSource(f"clash: the project's own {real[0]} and {real[1]}")
        if os.path.lexists(mine):
            source = mine
        elif real:
            source, held = real[0], True
        else:
            where = "".join(f" or at {t}" for t in theirs)
            raise _BadSource(f"no source at {mine}{where}")
    if os.path.islink(source):
        raise _BadSource(f"{source} is a symlink")
    if not os.path.exists(source):
        raise _BadSource(f"no source at {source}")
    md = Path(source) / "SKILL.md" if kind == "skill" else Path(source)
    try:
        if kind == "agent" and convert.is_toml(md):
            fields, body = convert.read_codex(md), None
        else:
            fields, body = convert.read(md)
    except (OSError, convert.FrontmatterError) as exc:
        raise _BadSource(f"{md} {_why(exc)}") from None
    if fields.get("name") != name:
        raise _BadSource(f"{md}: its name {fields.get('name')!r} is not {name!r}")
    return Path(source), held, fields, body


def _theirs(machine, root, kind, name) -> list[Path]:
    """Where a project's own copy of item `name` would be: in Claude's project folder for
    the kind, and for an agent also its `.toml` form in Codex's. Empty outside a project."""
    if root is None:
        return []
    out = []
    if kind == "skill":
        shared = Path(root) / _SHARED_SKILLS / name
        if (shared / "SKILL.md").is_file():
            out.append(shared)
    for row in takes.ROWS.values():
        suffix = row.source_suffixes.get(kind)
        project_dir = machine.project_dirs.get(row.name, {}).get(_KIND_DIRS[kind])
        if suffix is not None and project_dir is not None:
            out.append(Path(root) / project_dir / (name + suffix))
    return list(dict.fromkeys(out))


def _copied_by_loadout(plan: Plan, path: Path) -> bool:
    """Whether `path` is a copy loadout placed there (its own placement under a copy
    form), which is never the project's own copy: a copied folder whose mark names
    loadout, or a file the core's ledger records as loadout's copy."""
    import json

    from moxi import place

    if path.is_dir():
        try:
            with open(path / place.MARK, encoding="utf-8") as fh:
                mark = json.load(fh)
        except (OSError, ValueError):
            return False
        return isinstance(mark, dict) and mark.get("owner") == OWNER
    if plan.copies is None:
        plan.copies = {place.target_key(p.path) for p in place.status(OWNER)
                       if p.form == "copy"}
    return place.target_key(path) in plan.copies


def _why(exc) -> str:
    if isinstance(exc, OSError):
        return f"can't be read ({exc.strerror or exc})"
    return str(exc)


def _generate(plan: Plan, want: Want, root, name, source, fields, body):
    """The generated file of Markdown agent `name` for `want.harness` (`_generated`).
    Returns its path and the placed file name. Where nothing is left for the agent to do
    there, `want` reads `off` and has no file, and where its source lacks what the harness
    requires, `blocked`."""
    harness = want.harness
    extra = plan.manifest.item("agent", name).get(harness)
    there = () if harness != "opencode" else (_added(plan, root),)
    made = convert.converter(harness)(name, fields, body, extra, *there)
    if made.notes:
        want.notes = (f"{harness} agent {name}: " + "; ".join(made.notes),)
    if made.off:
        want.state, want.reason = "off", made.off
        return source, ""
    if made.blocked:
        want.state, want.reason, want.code = "blocked", made.blocked, REFUSED
        return source, ""
    path = _generated(plan, want, root, name, source, made.text)
    want.partly, want.mendable = made.partly, made.mendable
    return path, path.name


def _added(plan: Plan, root):
    """What a person or a project added to OpenCode, for the agents of the project at
    `root`; read once per plan."""
    from moxi_loadout import opencode_agents

    if root not in plan.opencode:
        plan.opencode[root] = opencode_agents.added(root, plan.planned)
    return plan.opencode[root]


def _generated(plan: Plan, want: Want, root, name, source, text: str) -> Path:
    """Agent `name`'s generated file for `want.harness`, holding `text` under a header
    naming `source`, recorded on `want`: its path, bytes and present state."""
    from moxi_loadout import stores

    harness = want.harness
    generated_dir = stores.generated_dir() / harness
    if root is not None:
        digest = hashlib.sha256(os.fspath(root).encode("utf-8", "surrogatepass"))
        generated_dir = generated_dir / f"project-{digest.hexdigest()[:16]}"
    path = generated_dir / (name + convert.suffix(harness))
    data = convert.with_header(os.fspath(source), text)
    try:
        now = path.read_bytes()
    except FileNotFoundError:
        now = None
    except OSError:
        now = b""   # unreadable: not a file loadout can show it wrote
    current = None if now is None else ("same" if now == data else convert.state_of(now))
    want.generated = (path, data, current)
    return path


def _filename(kind: str, name: str, harness: str) -> str:
    if kind == "skill":
        return name
    return name + convert.suffix(harness)


def _carry(plan: Plan, want: Want, state: str, reason: str, code: int, *,
           filename: str | None = None, root=None, machine=None) -> Want:
    """`want` carried as it stands: the items its records name, else none."""
    want.state, want.reason, want.code = state, reason, code
    items = []
    for record in plan.ledger["placed"].values():
        if (record.get("section"), record.get("kind"), record.get("item"),
                record.get("harness")) == (want.scope, want.kind, want.name, want.harness):
            item = ledger.item_of(record)
            if item is not None:
                items.append(item)
    dest = None
    if root is not None and machine is not None:
        project_dir = machine.project_dirs.get(want.harness, {}).get(_KIND_DIRS[want.kind])
        dest = None if project_dir is None else Path(root) / project_dir / (filename or "")
    if not items and filename is not None and (want.section.is_user or dest is not None):
        # No record (a lost ledger): name the target it would have, so nothing removes it.
        from moxi.place import Item

        from moxi_loadout import stores

        nowhere = stores.state_dir() / ".carried" / filename
        items.append(Item(nowhere, want.harness, filename, want.kind, dest=dest))
    want.carried = tuple(items)
    return want


# -- planning ------------------------------------------------------------------------------

def run(plan: Plan, *, git_seconds: float | None = None) -> Plan:
    """Plan every want with the core placer, as owner loadout, and set each want's step.
    `git_seconds` goes to `moxi.place.plan`."""
    from moxi import place

    items, owners = [], []
    shared: dict[str, list[Want]] = {}
    for want in plan.wants:
        if want.item is not None:
            if not want.section.is_user and want.kind == "skill" and want.item.dest is not None:
                shared.setdefault(place.target_key(want.item.dest), []).append(want)
            else:
                items.append(want.item)
                owners.append([want])
    for wants in shared.values():
        first = min(wants, key=lambda w: (
            w.borrowed_skill is not None, not plan.scope.covers(w.scope, w.kind, w.name)))
        items.append(first.item)
        owners.append(wants)
    named = set(shared)
    for want in plan.wants:
        for item in want.carried:
            if item.kind == "skill" and item.dest is not None and not want.section.is_user:
                key = place.target_key(item.dest)
                if key in named:
                    continue
                named.add(key)
            items.append(item)
            owners.append([])
    steps = place.plan(OWNER, items, git_s=git_seconds)
    for wants, step in zip(owners, steps[:len(items)]):
        for want in wants:
            want.step = step
    plan.removals = [s for s in steps[len(items):]
                     if s.action == "remove" and not plan.stands(s) and not plan.waits_for_skill(s)]
    adoptable = _adoptable(plan)
    states: dict[str, str] | None = None
    for want in plan.wants:
        step = want.step
        if step is not None and step.action == "refuse" \
                and step.cause == "owner" and str(step.target) in adoptable:
            want.adoptable = True
        if step is not None and step.action == "refuse" and step.cause == "occupant" \
                and want.item is not None and not want.module and want.kind != GLOBAL_KIND:
            if states is None:
                states = placed_states()
            want.same_as_source = edited(str(step.target), step.form, states) \
                and _holds_source(step.target, want.item.source)
        plan.notes.extend(want.notes)
    return plan


def placed_states() -> dict[str, str]:
    """The core placer's state of each placement of loadout's, by target."""
    from moxi import place

    return {str(p.path): p.state for p in place.status(OWNER)}


def edited(target: str | None, form: str | None, states: dict[str, str]) -> bool:
    """Whether loadout's placement at `target`, made as `form`, was edited where it
    stands, as the placer reads it (`modified` in `states`, `placed_states`' answer): its
    own copy edited, or a file or folder saved over its link. A link or junction standing
    there points elsewhere and is someone else's, whatever form loadout placed (a link
    over its copy too)."""
    from moxi.place import FORMS

    if target is None or form not in FORMS or states.get(target) != "modified":
        return False
    return not (os.path.islink(target) or os.path.isjunction(target))


def _holds_source(target, source) -> bool:
    """Whether what stands at `target` holds what `source` holds, by `copyback.same`; a
    tree that can't be read doesn't."""
    from moxi_loadout import copyback

    try:
        return copyback.same(target, source)
    except OSError:
        return False


def _adoptable(plan: Plan) -> set[str]:
    """The targets a module placed itself at its harness folders, which install takes
    over before it plans. One the module placed with `dest` stays the module's."""
    from moxi import place

    from moxi_loadout.adoption import at_harness_dir

    table, _ = place.harnesses()
    out = set()
    for module in {w.module for w in plan.wants if w.module}:
        out |= {str(p.path) for p in place.status(module) if at_harness_dir(p, table)}
    return out


# -- states --------------------------------------------------------------------------------

def state_of(want: Want) -> tuple[str, str, int]:
    """The state a want reads before anything is applied, its reason, and the exit code
    the state gives if it is left so."""
    if want.state is not None:
        return want.state, want.reason, want.code
    if want.borrowed_global is not None:
        return "ok", f"reads the shared text in {want.borrowed_global}", 0
    step = want.step
    if step is None:
        return "off", "", 0
    if want.adoptable:
        return "ok", f"{want.module} placed it; install takes it over", 0
    if want.commit is not None:
        return "would-commit", want.commit, REFUSED
    if want.edited_placement and step.action == "refuse":
        return ("modified", f"{step.target} was edited by hand; run moxi loadout install "
                "--replace global:global@grok to replace it", REFUSED)
    if want.kind == GLOBAL_KIND and step.action == "refuse" \
            and step.cause in ("occupant", "tracked"):
        return "ok", f"{step.target} is there already; if-absent leaves it", 0
    if want.kind == GLOBAL_KIND and want.generated is not None \
            and want.generated[2] == "modified":
        return "modified", want.reason, REFUSED
    if want.generated is not None and want.generated[2] == "modified":
        return ("modified", f"{want.generated[0]} was edited by hand; edit the source, "
                f"or install --replace {want.kind}:{want.name}@{want.harness}", REFUSED)
    if want.same_as_source:
        return ("stale", f"{step.target} was edited, and holds what its source holds; "
                "install places it again", ERROR)
    pending = want.generated is not None and want.generated[2] != "same"
    if pending and step.action == "refuse" and step.cause == "source":
        return "missing", "", ERROR
    if step.action in ("keep", "skip"):
        return ("stale", "its generated file is out of date", ERROR) if pending \
            else _standing(want)
    if step.action == "add":
        return "missing", "", ERROR
    if step.action == "update":
        return "stale", step.reason, ERROR
    if step.action == "refuse":
        if step.cause == "tracked":
            return "would-commit", step.reason, REFUSED
        if step.cause in ("source", "io"):
            return "bad-source", step.reason, ERROR
        return "blocked", step.reason, REFUSED
    return _standing(want)


def _standing(want: Want) -> tuple[str, str, int]:
    """The state of a want that is placed as it should be: `ok`, or `partly` with what
    doesn't hold."""
    if want.inactive:
        return "off", want.inactive, 0
    if want.borrowed_skill is not None:
        return "ok", f"{want.harness} reads this project skill at {want.borrowed_skill}", 0
    return ("partly", want.partly, 0) if want.partly else ("ok", "", 0)


def placed_row(want: Want) -> Row:
    """The row of a want this run placed or kept."""
    return row(want, *_standing(want))


def holds_project_skill(step) -> bool:
    """Whether a keep step reads a project skill in place for Muse or from the shared folder."""
    from moxi.place import HELD_IN_PLACE

    item = step.item
    return (item.kind == "skill" and step.reason == HELD_IN_PLACE and item.root is not None
            and (item.harness == "muse" or item.dest == item.root / _SHARED_SKILLS / item.name))


def places(want: Want, *, forced: bool = False) -> bool:
    """Whether applying `want`'s step places (or keeps) a placement of loadout's at its
    target: an `add`, an `update`, a `keep` (but never a target held in place), and with
    `forced` a refusal that `--replace` places over: an occupant git doesn't track. The
    would-commit check covers these."""
    from moxi.place import HELD_IN_PLACE

    step = want.step
    if step is None or want.state is not None or want.adoptable or step.target is None:
        return False
    if step.action in ("add", "update"):
        return True
    if step.action == "keep":
        return step.reason != HELD_IN_PLACE
    return (forced or want.same_as_source) and step.action == "refuse" \
        and step.cause == "occupant"


def replaceable(want: Want) -> bool:
    """Whether `install --replace` places over what stands at `want`'s target as the plan
    reads it: an occupant in the way that git doesn't track, or a generated file edited by
    hand. An occupant git tracks is never one (untracking it is a commit in its repo), and
    nor is a target git would commit for want of an ignore rule."""
    step = want.step
    if step is None or want.state is not None or want.adoptable or want.commit is not None:
        return False
    if want.generated is not None and want.generated[2] == "modified":
        return True
    if want.edited_placement:
        return step.action == "refuse" and step.cause == "occupant"
    return want.kind != GLOBAL_KIND and step.action == "refuse" and step.cause == "occupant"


def target_of(want: Want) -> str | None:
    if want.borrowed_global is not None:
        return str(want.borrowed_global)
    if want.borrowed_skill is not None:
        return str(want.borrowed_skill)
    return None if want.step is None or want.step.target is None else str(want.step.target)


def row(want: Want, state: str | None = None, reason: str | None = None,
        code: int | None = None) -> Row:
    s, r, c = state_of(want)
    return Row(want.scope, want.kind, want.name, want.harness, state or s,
               r if reason is None else reason, target_of(want), c if code is None else code,
               state is None and replaceable(want),
               mendable=(state or s) == "partly" and want.mendable,
               unsupported=want.unsupported)


def removal_row(plan: Plan, step) -> Row:
    record = plan.record(step) or {}
    return Row(record.get("section"), record.get("kind", step.item.kind),
               record.get("item", step.item.name), step.item.harness, "stale",
               _removal_reason(record), str(step.target), ERROR)


def _removal_reason(record: dict) -> str:
    """Why a placement is going: its module is gone, else it is no longer wanted. A module
    that is installed but broken keeps its skills, so it is never the reason."""
    module, slash, _ = str(record.get("item") or "").partition("/")
    if slash and record.get("kind") == "skill":
        from moxi import modules

        if modules.load(module).state == "absent":
            return f"{module} is not installed; install removes the placement"
    return "no longer wanted; install removes it"


def rows(plan: Plan) -> list[Row]:
    """Every want's row, then one per placement no longer wanted."""
    return [r for r, _ in sourced_rows(plan)]


def sourced_rows(plan: Plan) -> list[tuple[Row, Want | object]]:
    """`rows`, each with what it was read from: its want, or the placer's removal step."""
    return [(row(w), w) for w in plan.wants] + [(removal_row(plan, s), s)
                                                for s in plan.removals]


def exit_code(codes: Iterable[int]) -> int:
    """An error wins over a refusal, a refusal over a busy lock."""
    codes = set(codes)
    for code in (ERROR, REFUSED, TEMPFAIL):
        if code in codes:
            return code
    return 0


__all__ = ["OWNER", "STATES", "FINE", "CAUSES", "Resolution", "resolve_key", "Want", "Row", "Plan",
           "Scope", "build", "run", "state_of", "row", "placed_row", "removal_row", "rows", "sourced_rows",
           "exit_code",
           "holds_project_skill", "places", "replaceable", "target_of", "placed_states", "edited"]

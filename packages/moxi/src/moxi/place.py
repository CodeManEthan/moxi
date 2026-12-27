"""The skill placer: a module's skills and agent files, placed where a harness reads them.

One placer serves `moxi install` and anything that places on a user's behalf (a project
manager placing a project's own skills, say). The caller names what it wants placed, as
`Item`s, and the placer plans, applies, reads back and removes those placements, keeping
a ledger of what each owner placed.

    plan(owner, items, form=None, git_s=None)
                                         what placing `items` would do (`Step` per item)
    apply(steps, replace=False, accept_diff=False, ask=None, on_moved=None)
                                         carry a plan out (`Placed` per placement left)
    status(owner)                        each placement of `owner` read against the disk
    targets()                            every owner's placed targets, and where each
                                         target's directory came from
    remove(owner)                        remove every placement of `owner`
    adopt(from_owner, to_owner, placed, seeded=False)
                                         hand placements from one owner to another
    harnesses(settings=None, env=None)   the harness table, and a line per row skipped
    folders(env=None)                    each row's folders by label, resolved from `env`
    chosen()                             `skills.harnesses`, and a line per name skipped
    from_package(found, source)          whether a source lies in a module's own package

`plan` and `status` only read and take no lock. `apply`, `remove` and `adopt` take the
core lock with `nested=True`: under an install (its own process, or a settle or teardown
child that adopted the install's claim) they yield at once, and any other caller takes the
lock and waits for it. To plan and apply as one step outside an install, hold
`moxi.files.lock(moxi.paths.core_lock(), nested=True)` around both.

Where an item goes
------------------

An item names its `source` (a skill's folder, or one file), a `harness` and a `name`. With
no `dest` it goes to `<the harness row's folder for its kind>/<name>`: a `skill` to the
row's skills folder, an `agent` to its agents folder. With `dest`, an absolute path, it
goes exactly there, and `harness` only labels the placement. The harness table is the core
setting `harnesses` (`moxi config moxi`): one row per harness, `{name, skills, agents}`. An
empty folder is the built-in one, which only `claude` (`$CLAUDE_CONFIG_DIR/skills` and
`/agents`, else `~/.claude/...`) and `codex` (`$CODEX_HOME/skills` and `/agents`, else
`~/.codex/...`) have; another row with an empty folder has no folder of that kind.
Codex also reads `~/.agents/skills`, but other harnesses read that folder too, so nothing
is placed there by default. Where the core setting `accounts` (`moxi.accounts`) lists
other accounts of `claude` or `codex`, an item that goes to a built-in folder goes to the
same folder in each listed account's home too, one step each after the items' own steps.
A folder that is, by real path, one already placed into (an account's `skills` linked to
another's, say) is placed into once, and the link stays. A listed home that is not a
folder is skipped, never made. While the setting is refused, nothing is placed into
another account's folder, and no placement of an item without `dest` outside its
harness's own folder is removed. `~` is expanded. A row whose name is not a lower-case
word (letters, digits, `-`, `_`), that repeats an earlier row's name, or whose folder is not a string or not absolute
once `~` is expanded, is skipped with one line (`harnesses()`), and the first row of a
name wins.

A placement is known by its owner and its target, the path it sits at: made absolute, `~`
expanded, and its parent folder resolved (the target itself is not followed, since it may
be the link). So one owner may place one name into two project roots as two placements,
and two items of one owner naming one target are one placement: the second is refused.

The form
--------

The core setting `skills.form` (or `plan`'s `form=`) is `auto`, `link` or `copy`. `auto`
links on Linux and macOS. On Windows a folder links as a directory junction under `link`;
under `auto` it is copied, until Claude Code and Codex are seen reading a skill through a
junction (`_AUTO_JUNCTION`). A single file on Windows links when a test symlink in the
target's folder succeeds, and is otherwise copied with one note. A link is made directly
at the target, so an existing path makes it fail. An item whose `form` is `"copy"` is
copied on every system, a folder or a file, whatever the setting or `form=` says, for a
harness that doesn't follow links. A copy is made beside the target as
`.<name>.moxi-tmp` and renamed into place. A copied folder's folders and files are made
writable by their owner, so a copy of a read-only install can be written into and removed.

Ownership is by mark. A link or junction is the owner's when the ledger names the owner
for it and it points at the source (or at the source the ledger recorded, a source that
moved with an upgrade). A copied folder holds `.moxi-placed`, `{"owner", "source",
"source_hash", "hash"}` (and `"volatile"` when the item names any), `hash` taken over the
copy without the mark. A copied file has no room for a mark, so its ledger entry is its
mark. Hashes are SHA-256 over sorted relative paths and file bytes. The ledger is
`STATE/moxi/placed.json`: `{owner: {"placed": {target: placement}, "handed": {target:
handed}}}`.

A copied folder that its owner writes into after placing (a file of settings set up
beside the copied code, say), or that a harness writes into when it loads it, names those
paths in the item's `volatile`: paths relative to the folder, each leaving out itself and
everything under it. Both hashes leave them out, the copy's and the source's, so a write
there never reads as `modified`, never refuses the next plan as an occupant, and never
makes the copy `stale`. The mark records them, so `status` and `remove` read the copy as
it was placed. An `update` replaces the whole copy, volatile paths included, so whoever
writes them writes them again; an item whose `volatile` differs from the mark's is an
`update`. A link has nothing to leave out, and a copied file ignores `volatile`.

What `plan` decides (`Step.action`, with `cause` for a `refuse`):

    add      nothing at the target
    keep     the owner's placement, current, in the form resolved now; a held item's
             target that is its source ("held in place"); or a path taken over
             ("Taken over")
    update   the owner's placement with a changed source and an unmodified copy, a
             link to an older source, in another form than the one resolved now, or a
             copy whose mark names other volatile paths than the item; or a path taken
             over in another form ("Taken over")
    remove   an entry of the owner's ledger that no item's target names
    skip     a target the owner handed to another (`adopt`), while any other owner's
             ledger places it (the taker, or one it handed the target on to); once no
             owner does, the item plans as any other, and `apply` drops the lapsed
             hand-over when it places the target
    refuse   source (missing), io (an OSError reading this item), held, duplicate,
             harness (no such row, or no folder of the item's kind), name (not a
             single path part), occupant (a path in the way: a link the placer did
             not make, a folder it did not mark or marked for another owner, a file
             it did not place, or a placed copy since modified), tracked (such an
             occupant that git tracks, or a marked folder this ledger lacks that git
             tracks), owner (another owner's placement)

`tracked` differs from `occupant` only in its name, so a caller can tell that the path in
the way is in git without reading the reason; its reason reads as an occupant's, with
", and git tracks it" added. Whatever reads cause `occupant` reads `tracked` alike.

The tracked check asks git once per folder that holds an occupant. Each git call gets 10
seconds, or, with `plan`'s `git_s=`, the plan's git calls get that many seconds in
all. When git doesn't answer in time, or is ended before it answers, the occupant stays
cause `occupant`, never `tracked`, and its reason says git did not answer: a slow git can
only leave `tracked` out, never put it in. A marked folder this ledger lacks is then read
as git not tracking it, as it is without git.

`plan` never raises for a cause that belongs to one item: each item yields exactly one
step of its own, among the first `len(items)`, and one more per other listed account's
folder. Only a wrong call raises: an element of `items` that is not an `Item` (`TypeError`),
an unknown kind, an unknown form (the plan's or an item's), a relative `dest`, or a
`volatile` path that is absolute, empty or climbs out with `..` (`ValueError`). An item
whose source is missing leaves its placement exactly as it is, even a link that now dangles, and its target still
counts as named, so nothing removes it. `apply(..., replace=True)` moves a refused
occupant (cause `occupant` or `tracked`) to
`DATA/moxi/displaced/<UTC stamp>/<harness>/<name>` and places the item; it never takes
another owner's placement.

Replacing
---------

Before it moves an occupant aside, `apply` compares it with what it would place there:
a file by its bytes, a folder by its files' names and bytes (a link inside by its text,
the placer's mark and the item's volatile paths left out), and a link or junction by what
it points to. Equal, it replaces with no question. Different, it replaces only when
`accept_diff=True`, or when `ask` (a callback given a yes-or-no question, for a run with
someone at a terminal) answers yes to a question that names the differences: files only
in one side, and files in both that differ. With neither, it refuses that occupant, naming the
flag `--accept-diff`; `ask` answering no skips it.

The move is one rename. Where a rename can't cross from one volume or filesystem to
another (`EXDEV`, or Windows' not-same-device error), the occupant is copied whole, the
copy checked against it by hash, and then the original removed. Any other failure (a file
Windows holds locked, say) fails the move, and nothing is placed. When placing the item
after the move fails, whatever was written at the target is removed and the occupant is
moved back the same way before the error goes on; a move back that fails says where the
occupant is kept. A caller that lists the copies `displaced/` holds passes `apply` a
`on_moved` function, and never reads them out of the lines.

Taken over
----------

A path at the target that no owner's ledger names and git doesn't track, and that is
already what the item would place, is taken over, not refused: a link or junction
pointing at the item's source is `keep`, which `apply` records in the ledger as the
owner's, or `update` when its form or text is not the one resolved now (replacing a link
loses nothing). A copied folder is the owner's by its mark, with or without a ledger
entry, as before. So a placement moved by hand into its new folder (`~/.agents/skills` to
Codex's own, say) is taken over at the next plan, and its old entry, gone from the disk,
is a `remove` that only drops it from the ledger. Anything else in the way stays an
occupant: a link elsewhere, a file, an unmarked folder even with the source's files
(`replace=True` moves those aside, an equal one with no question, below).

Held items
----------

`held=True` says the source sits inside a project tree and is the project's own copy;
`root` names the project's root (an absolute folder). A held item with no `root`, or whose
source does not lie inside it, is refused. A target that resolves to the source itself is
`keep`, "held in place": never read as an occupant, never removed (dropping the item
drops only its ledger entry). Every other target of a held item must lie inside the same
root. It takes the form resolved as for any item, so `copy` wins over held: such a copy
carries `"held": true` in its mark. A link of a held item is relative, so it still
resolves when the project tree moves; on Windows that is a relative symlink when the test
symlink succeeds, else a copy marked held. A held source is never touched.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

_WINDOWS = sys.platform == "win32"

#: How a placement is made.
FORMS = ("link", "junction", "copy")
#: What `skills.form` and `plan`'s `form=` may say.
SETTINGS = ("auto", "link", "copy")
#: What an item is: a skill (a folder) or an agent (one file).
KINDS = ("skill", "agent")
#: What `plan` may decide for one item, or for one ledger entry no item names.
ACTIONS = ("add", "keep", "update", "remove", "refuse", "skip")
#: The causes a `refuse` carries.
CAUSES = ("source", "io", "held", "duplicate", "harness", "name", "occupant", "tracked",
          "owner")
#: The causes of a `refuse` for a path in the way, which `apply(..., replace=True)` moves
#: aside.
_OCCUPANTS = ("occupant", "tracked")
#: What `status` may read for one placement.
STATES = ("ok", "modified", "stale", "missing")

#: The mark a copied folder holds.
MARK = ".moxi-placed"
#: The ledger's file name, in the core's state directory.
LEDGER = "placed.json"
#: The form a placement held in place records: the target is the source itself.
IN_PLACE = "in place"
#: The reason of a held item's `keep` whose target resolves to its source.
HELD_IN_PLACE = "held in place"
#: The one note for a file copied on Windows because this account can't make symlinks.
FILE_NOTE = ("agent files are copied, since this account can't make symlinks; "
             "turn on Developer Mode to link them")
#: The same note for a held item's folder, which can't be a junction (a junction is
#: always absolute, so it would break when the project tree moves).
DIR_NOTE = ("a project's own skills are copied, since this account can't make "
               "symlinks; turn on Developer Mode to link them")

#: Whether `auto` links a folder as a junction on Windows. Off until Claude Code and Codex
#: are seen reading a skill through a junction; till then `auto` copies folders there.
_AUTO_JUNCTION = False

#: The built-in folders of the two harnesses that have them: (skills, agents).
_BUILT_IN = ("claude", "codex")
_NAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-_")
_GIT_SECONDS = 10.0
#: What `_git_files` gives for a folder when git did not answer: out of time, or ended.
_NO_ANSWER = object()
_BLOCK = 64 * 1024


# -- records ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Item:
    """One thing an owner wants placed.

    `source` is a skill's folder or one file. `harness` names a row of the harness table;
    `name` is the placement's name in that harness's folder. `kind` is `skill` or `agent`.
    `dest`, an absolute path, places the item exactly there instead, and `harness` then
    only labels the placement. `held=True` says the source is a project's own copy inside
    `root`, the project's root (see the module's docs). `volatile` names paths inside a
    copied folder, relative to it, that may change after placing: the hashes leave each
    out, with everything under it (see the module's docs). Any iterable of strings or
    paths is kept as a tuple of `/`-separated strings. `form="copy"` copies this item
    whatever `skills.form` or `plan`'s `form=` says; None takes the plan's form.
    """

    source: Path
    harness: str
    name: str
    kind: str = "skill"
    dest: Path | None = None
    held: bool = False
    root: Path | None = None
    volatile: tuple[str, ...] = ()
    form: str | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        volatile = self.volatile
        if isinstance(volatile, (str, os.PathLike)):
            volatile = (volatile,)
        try:
            kept = tuple(_volatile_path(path) for path in volatile)
        except TypeError:
            raise TypeError(f"an item's volatile is a sequence of relative paths, not "
                            f"{self.volatile!r}") from None
        object.__setattr__(self, "volatile", kept)


@dataclass(frozen=True)
class Step:
    """What `plan` decided for one item, or for one ledger entry no item names.

    `target` is the placement's path (None only when the item has no folder to go to).
    `form` is how the placement is or will be made (`FORMS`). `action` is one of
    `ACTIONS`, and `cause` says why for a `refuse` (`CAUSES`), else None. `reason` is one
    line for a person. `occupant` is the path in the way of a `refuse` with cause
    `occupant` or `tracked`, which `apply(..., replace=True)` moves aside.

    `owner` is the plan's owner, which `apply` records the placement under. `note` is a
    line `apply` says once for the whole plan (the Windows copy note), or None.
    """

    item: Item
    target: Path | None
    form: str
    action: str
    cause: str | None
    reason: str
    occupant: Path | None = None
    owner: str = ""
    note: str | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class Placed:
    """One placement, as the ledger and the disk say: `path` is its target, `form` how it
    was made (`FORMS`, or `"in place"` for a held item's own source), `state` one of
    `STATES`."""

    owner: str
    kind: str
    harness: str
    name: str
    path: Path
    form: str
    state: str


@dataclass(frozen=True)
class Target:
    """One placed target of any owner, as `targets` lists it: `path` is its target,
    `target_dir` the directory it lies in, `source` where that directory came from
    (`"built-in"` for the built-in default, `"setting"` for a directory a setting
    names), and `key` the setting's key when `source` is `"setting"` and the core's
    table names it, else None."""

    owner: str
    kind: str
    harness: str
    name: str
    path: Path
    target_dir: Path
    source: str
    key: str | None


@dataclass(frozen=True)
class Harness:
    """One row of the harness table: its folders, absolute, or None for none.
    `more_skills` and `more_agents` are the same folders in each other listed account's
    home (`moxi.accounts`), for a kind whose folder is the built-in one: absolute, and
    none of them the same real folder as another or as the row's own. `unread` holds
    each such kind ("skill", "agent") whose other accounts are not known because the
    setting `accounts` is refused: what is placed outside the row's own folder of that
    kind then stands as it is."""

    name: str
    skills: Path | None
    agents: Path | None
    more_skills: tuple[Path, ...] = field(default=(), kw_only=True)
    more_agents: tuple[Path, ...] = field(default=(), kw_only=True)
    unread: frozenset[str] = field(default=frozenset(), kw_only=True)

    def harness_dir(self, kind: str) -> Path | None:
        return self.skills if kind == "skill" else self.agents

    def account_dirs(self, kind: str) -> tuple[Path, ...]:
        """The folders of `kind` in the harness's other listed accounts' homes."""
        return self.more_skills if kind == "skill" else self.more_agents


# -- the harness table --------------------------------------------------------------------

def _core_settings(env=None):
    from . import config

    return config.load("moxi", config._core_schema(), env=env)


def harnesses(settings=None, env=None) -> tuple[dict[str, Harness], list[str]]:
    """The harness table: each valid row by name, and one line per row skipped.

    The folders are `folders(env)`'s, made absolute: the placer and a page's check
    resolve them with the one resolver. `env` is the environment they are resolved from,
    `os.environ` without one; `settings` the core settings, read from `env` without them.
    """
    from . import harnesses as harness_facts

    if settings is None:
        settings = _core_settings(env)
    rows, lines = _table(settings, env)
    homes = _account_homes(settings, env)
    shipped = harness_facts.built_in()
    built = {row["name"]: row for row in settings["harnesses"]
             if isinstance(row, dict) and isinstance(row.get("name"), str)}
    found: dict[str, Harness] = {}
    for name, row in rows.items():
        own = [None if path is None else Path(os.path.abspath(path))
               for path in (row.skills, row.agents)]
        more = [(), ()]
        unread = set()
        for position, kind in enumerate(("skills", "agents")):
            raw = built.get(name, {}).get(kind, "")
            if own[position] is None or raw:
                continue
            if homes is None:
                if name in shipped and shipped[name].accounts:
                    unread.add(kind[:-1])
            elif name in homes:
                more[position] = _more_dirs(own[position], homes[name], kind)
        found[name] = Harness(name, *own, more_skills=more[0], more_agents=more[1],
                              unread=frozenset(unread))
    return found, lines


def _account_homes(settings, env) -> dict[str, list[Path]] | None:
    """Each harness's listed account homes (`moxi.accounts.listed`), by harness; None
    when the setting `accounts` is refused (the doctor names why)."""
    from . import accounts, config

    try:
        listed = accounts.listed(None, env, settings=settings)
    except (config.ConfigError, LookupError, OSError):
        return None
    homes: dict[str, list[Path]] = {}
    for account in listed:
        if account.home_dir is not None:
            homes.setdefault(account.harness, []).append(account.home_dir)
    return homes


def _more_dirs(own_dir: Path, homes: list[Path], kind: str) -> tuple[Path, ...]:
    """The `kind` folder in each of `homes` that is a folder and is not, by real path,
    `own_dir` or an earlier one: a folder linked to another is written once, through the
    other, and a home that is gone is skipped, never made (the doctor names it)."""
    from . import accounts

    seen = {accounts.path_key(own_dir)}
    more: list[Path] = []
    for home in homes:
        if not os.path.isdir(home):
            continue
        kind_dir = Path(os.path.abspath(home / kind))
        key = accounts.path_key(kind_dir)
        if key not in seen:
            seen.add(key)
            more.append(kind_dir)
    return tuple(more)


def harness_dirs(env=None, *, settings=None) -> dict[str, Path]:
    """Each harness row's skills and agents folders as the placer resolves them, by a
    label a person reads ("claude's skills folder"), resolved from `env` alone.

    `env` is a mapping (`os.environ` without one) and is read only by name: a row's folder
    or the built-in one over `CLAUDE_CONFIG_DIR` and `CODEX_HOME`, `~` expanded from the
    mapping's home (`moxi.paths.home`), and the core settings read from
    `moxi.paths.core().config_file(env)` unless `settings` are given. A folder is as the
    variables give it, not yet made absolute, so a check can tell a relative value from
    a full path; `harnesses()` makes them absolute. A row the placer skips, and a kind a
    row has no folder for, give no entry. Raises `moxi.config.ConfigError` when the core
    settings can't be read.
    """
    if settings is None:
        settings = _core_settings(env)
    rows, _ = _table(settings, env)
    found: dict[str, Path] = {}
    for name, row in rows.items():
        for kind in ("skills", "agents"):
            if (path := getattr(row, kind)) is not None:
                found[f"{name}'s {kind} folder"] = path
    return found


def _table(settings, env) -> tuple[dict[str, Harness], list[str]]:
    """The harness rows as `harness_dirs` resolves them (not made absolute), and one line per
    row skipped."""
    effective_env = os.environ if env is None else env
    rows: dict[str, Harness] = {}
    lines: list[str] = []
    for number, row in enumerate(settings["harnesses"], 1):
        problem = _row_problem(row, rows, effective_env)
        if problem:
            lines.append(f"harnesses row {number} is skipped: {problem}")
            continue
        name = row["name"]
        rows[name] = Harness(name, _harness_dir(name, "skills", row.get("skills", ""), effective_env),
                             _harness_dir(name, "agents", row.get("agents", ""), effective_env))
    return rows, lines


def chosen(settings=None) -> tuple[list[str], list[str]]:
    """The names in `skills.harnesses` that have a row, in order, and one line per name
    that has none (or names a row that is skipped)."""
    if settings is None:
        settings = _core_settings()
    rows, _ = harnesses(settings)
    names: list[str] = []
    lines: list[str] = []
    for name in settings["skills.harnesses"]:
        if name in rows:
            if name not in names:
                names.append(name)
        else:
            lines.append(f"skills.harnesses names {name}, which has no row in harnesses")
    return names, lines


def _row_problem(row, seen: dict, env=None) -> str | None:
    from .paths import _expanduser

    env = os.environ if env is None else env
    if not isinstance(row, dict):
        return "it is not a table"
    name = row.get("name")
    if not isinstance(name, str) or not name or not set(name) <= _NAME_CHARS:
        return f"its name {name!r} is not a lower-case word"
    if name in seen:
        return f"{name} repeats an earlier row's name"
    for kind in ("skills", "agents"):
        value = row.get(kind, "")
        if not isinstance(value, str):
            return f"{name}'s {kind} folder is not a string"
        if value and not os.path.isabs(_expanduser(value, env)):
            return f"{name}'s {kind} folder {value!r} is not an absolute path"
    return None


def _harness_dir(name: str, kind: str, value: str, env=None) -> Path | None:
    """A row's folder of `kind`, or the built-in one, from `env` alone; not made absolute
    (`harness_dirs`). The built-in ones are under the harness's own folder
    (`moxi.harnesses.own_dir`)."""
    from .paths import _expanduser

    env = os.environ if env is None else env
    if value:
        return Path(_expanduser(value, env))
    if name not in _BUILT_IN:
        return None
    from . import harnesses

    try:
        found = harnesses.own_dir(name, env)
    except LookupError:
        # Nothing places the home: the `~` stays as written, as it always has here.
        facts = harnesses.built_in()[name]
        found = Path(_expanduser(env.get(facts.own_dir_env) or facts.own_dir, env))
    return None if found is None else found / kind


# -- plan ---------------------------------------------------------------------------------

def plan(owner: str, items: list[Item], *, form: str | None = None,
         git_s: float | None = None) -> list[Step]:
    """What placing `items` for `owner` would do: one `Step` per item, in order, then one
    per item and other listed account's folder of its harness (the module's docs), then
    one `remove` per ledger entry of `owner` that no item's target names.

    `items` is the owner's whole wanted set. `form` overrides `skills.form` for this
    plan. `git_s` is how long the tracked check's git calls may take in all, for a
    caller with a time budget (a doctor check); None gives each call 10 seconds. Takes no
    lock and changes nothing (on Windows it may make and remove a test symlink,
    `.moxi-probe-<hex>`). Raises only for a wrong call (see the module's docs).
    """
    if not isinstance(owner, str) or not owner:
        raise TypeError(f"owner must be a non-empty string, not {owner!r}")
    items = list(items)
    for item in items:
        _check_item(item)
    if form is not None and form not in SETTINGS:
        raise ValueError(f"form must be one of {', '.join(SETTINGS)}, not {form!r}")
    if git_s is not None and (isinstance(git_s, bool)
                              or not isinstance(git_s, (int, float))
                              or not git_s >= 0):
        raise ValueError(f"git_s must be a number of seconds, not {git_s!r}")
    settings = _core_settings()
    setting = form if form is not None else settings["skills.form"]
    rows, skipped = harnesses(settings)
    planner = _Planner(owner, setting, rows, skipped, _read_ledger(), git_s)
    steps = [planner.step(item) for item in items]
    steps.extend(planner.account_steps(items))
    steps.extend(planner.removals())
    return steps


def _check_item(item) -> None:
    if not isinstance(item, Item):
        raise TypeError(f"plan takes Item objects, not {type(item).__name__}")
    if item.kind not in KINDS:
        raise ValueError(f"an item's kind is skill or agent, not {item.kind!r}")
    if item.form not in (None, "copy"):
        raise ValueError(f"an item's form is None or copy, not {item.form!r}")
    if item.dest is not None and not os.path.isabs(os.path.expanduser(str(item.dest))):
        raise ValueError(f"an item's dest must be an absolute path, not {item.dest}")
    for path in item.volatile:
        parts = PurePosixPath(path).parts
        if path in ("", ".") or os.path.isabs(path) or PureWindowsPath(path).drive \
                or path.startswith("/") or ".." in parts:
            raise ValueError(f"an item's volatile paths are relative paths inside it, "
                             f"not {path!r}")


def _volatile_path(path) -> str:
    """One `volatile` path as a `/`-separated string; `TypeError` for a non-path."""
    if not isinstance(path, (str, os.PathLike)):
        raise TypeError(path)
    text = os.fspath(path)
    if not isinstance(text, str):
        raise TypeError(path)
    return PurePath(text).as_posix() if text else text


def _mark_volatile(mark: dict) -> tuple[str, ...]:
    """The volatile paths a copied folder's mark records, or none for a mark without
    them (one an earlier placer wrote) or with something else there."""
    volatile = mark.get("volatile")
    if isinstance(volatile, list) and all(isinstance(path, str) for path in volatile):
        return tuple(volatile)
    return ()


def target_key(path: str | os.PathLike) -> str:
    """The ledger's key for a target: absolute, `~` expanded, its parent folder resolved
    with `os.path.realpath` and the last part left as it is (it may be the link)."""
    path = os.path.abspath(os.path.expanduser(os.fspath(path)))
    parent, base = os.path.split(path)
    return os.path.join(os.path.realpath(parent), base)


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _good_name(name: object) -> bool:
    return (isinstance(name, str) and name not in ("", ".", "..")
            and "/" not in name and os.sep not in name
            and not (os.altsep and os.altsep in name))


class _Planner:
    def __init__(self, owner: str, setting: str, rows: dict, skipped: list[str],
                 ledger: dict, git_seconds: float | None = None):
        self.owner = owner
        self.setting = setting
        self.rows = rows
        self.skipped = skipped
        self.ledger = ledger
        mine = ledger.get(owner, {})
        self.placed: dict = mine.get("placed", {})
        self.handed: dict = mine.get("handed", {})
        self.named: set[str] = set()
        # (harness, kind, name) of items refused for want of a harness folder: their
        # old placements stay, since a broken row is no reason to remove them.
        self.unrouted: set[tuple] = set()
        self.git: dict[str, frozenset | None | object] = {}
        # What is left of the plan's git time, or None for 10 seconds a call.
        self.git_left = git_seconds
        self.source_hash: str | None = None

    def _step(self, item, target, action, cause, reason, *, form="link", occupant=None,
              note=None) -> Step:
        return Step(item, Path(target) if target is not None else None, form, action, cause,
                    reason, occupant=Path(occupant) if occupant is not None else None,
                    owner=self.owner, note=note)

    def target(self, item: Item) -> tuple[str | None, str | None, str]:
        """The item's target key, or None with the cause and the line that say why it
        has none."""
        if item.dest is not None:
            return target_key(item.dest), None, ""
        if not _good_name(item.name):
            return None, "name", f"{item.name!r} is not a name a folder can hold"
        row = self.rows.get(item.harness)
        if row is None:
            why = f"harness {item.harness} has no row in harnesses"
            if self.skipped:
                why += " (some rows are skipped: moxi config moxi shows the table)"
            return None, "harness", why
        target_dir = row.harness_dir(item.kind)
        if target_dir is None:
            return None, "harness", f"harness {item.harness} has no {item.kind}s folder"
        return target_key(target_dir / item.name), None, ""

    def account_steps(self, items: list[Item]) -> list[Step]:
        """One step per item without `dest` per other listed account's folder of its
        harness (`Harness.account_dirs`), item by item."""
        steps = []
        for item in items:
            row = self.rows.get(item.harness)
            if item.dest is not None or row is None or not _good_name(item.name):
                continue
            for kind_dir in row.account_dirs(item.kind):
                steps.append(self.step(item, target_key(kind_dir / item.name)))
        return steps

    def step(self, item: Item, account_key: str | None = None) -> Step:
        """The step for `item`, at its own target, or at `account_key` for its place in
        another listed account's folder."""
        if account_key is None:
            key, cause, why = self.target(item)
        else:
            key, cause, why = account_key, None, ""
        if key is None:
            self.unrouted.add((item.harness, item.kind, item.name))
            return self._step(item, None, "refuse", cause, why)
        duplicate = key in self.named
        self.named.add(key)
        if duplicate:
            return self._step(item, key, "refuse", "duplicate", f"two items place {key}")
        handed = self.handed.get(key)
        if handed is not None and _held_by_another(self.ledger, self.owner, key):
            to = handed.get("to", "another owner")
            return self._step(item, key, "skip", None,
                              f"{item.name} was handed to {to}; skipped")
        other = self._other_owner(key)
        if other is not None:
            return self._step(item, key, "refuse", "owner", f"{key} is {other}'s placement")
        try:
            return self._decide(item, key)
        except OSError as exc:
            return self._step(item, key, "refuse", "io", f"{key}: {exc}")

    def _decide(self, item: Item, key: str) -> Step:
        source = os.path.abspath(os.fspath(item.source))
        if not os.path.exists(source):
            return self._step(item, key, "refuse", "source", f"source missing: {source}")
        # Read the whole source now, so an unreadable file is this item's refusal
        # (cause io) whatever the form, and a copy is compared against this hash.
        self.source_hash = _hash(source, volatile=item.volatile)
        real_source = os.path.realpath(source)
        entry = self.placed.get(key)
        if item.held:
            root = None if item.root is None else os.fspath(item.root)
            if root is None or not os.path.isabs(root) \
                    or not _inside(real_source, os.path.realpath(root)):
                return self._step(item, key, "refuse", "held", "held source is in no project")
            if self._in_place(key, real_source, entry):
                return self._step(item, key, "keep", None, HELD_IN_PLACE,
                                  form=self._form(item, source, key)[0])
            if not _inside(key, os.path.realpath(root)):
                return self._step(item, key, "refuse", "held",
                                  f"{key} is outside the project of a held source")
        form, note = self._form(item, source, key)
        if not os.path.lexists(key):
            return self._step(item, key, "add", None, f"place {item.name} at {key}",
                              form=form, note=note)
        if _is_link(key):
            return self._link(item, key, source, entry, form, note)
        if os.path.isdir(key):
            return self._dir_copy(item, key, source, entry, form, note)
        return self._file_copy(item, key, source, entry, form, note)

    @staticmethod
    def _in_place(key: str, real_source: str, entry: dict | None) -> bool:
        """Whether a held item's target resolves to its source and is not a link this
        owner placed (a link the ledger names is managed as one: kept, updated or
        removed). The source itself, or a link a clone or a moved tree brought along,
        is held in place."""
        if not os.path.lexists(key) or os.path.realpath(key) != real_source:
            return False
        placed_link = entry is not None and entry.get("form") in ("link", "junction")
        return not (placed_link and _is_link(key))

    def _form(self, item: Item, source: str, key: str) -> tuple[str, str | None]:
        """The form the item takes now, and the note to say for it, if any."""
        if "copy" in (self.setting, item.form):
            return "copy", None
        if not _WINDOWS:
            return "link", None
        is_dir = os.path.isdir(source)
        if item.held:
            if _symlink_allowed(os.path.dirname(key)):
                return "link", None
            return "copy", (DIR_NOTE if is_dir else FILE_NOTE)
        if is_dir:
            if self.setting == "link" or _AUTO_JUNCTION:
                return "junction", None
            return "copy", None
        if _symlink_allowed(os.path.dirname(key)):
            return "link", None
        return "copy", FILE_NOTE

    def _other_owner(self, key: str) -> str | None:
        for name, record in self.ledger.items():
            if name != self.owner and key in record.get("placed", {}):
                return name
        return None

    def _occupant(self, item, key, form, what: str) -> Step:
        cause = "occupant"
        tracked = self._tracked(key)
        if tracked is None:
            what = f"{what}; git did not answer in time, so whether it tracks it is unknown"
        elif tracked:
            cause, what = "tracked", f"{what}, and git tracks it"
        return self._step(item, key, "refuse", cause, f"{key} is {what}", form=form,
                          occupant=key)

    def _link(self, item, key, source, entry, form, note) -> Step:
        pointed = _link_points(key)
        recorded = entry.get("source") if entry else None
        ours = entry is not None and (_same(pointed, source)
                                      or (recorded is not None and _same(pointed, recorded)))
        if not ours and not (entry is None and _same(pointed, source)
                             and self._tracked(key) is False):
            return self._occupant(item, key, form, "a link the placer did not make")
        made = "junction" if _is_junction(key) else "link"
        if made != form:
            return self._step(item, key, "update", None, f"{item.name}: now a {form}",
                              form=form, note=note)
        if _link_said(key) != _link_text(item, source, key) and made == "link":
            return self._step(item, key, "update", None, f"{item.name}: the source moved",
                              form=form, note=note)
        if not _same(pointed, source):
            return self._step(item, key, "update", None, f"{item.name}: the source moved",
                              form=form, note=note)
        return self._step(item, key, "keep", None, f"{item.name} is current", form=form)

    def _dir_copy(self, item, key, source, entry, form, note) -> Step:
        mark = _read_mark(key)
        if mark is None or mark.get("owner") != self.owner:
            return self._occupant(item, key, form, "a folder the placer did not mark")
        if entry is None and self._tracked(key):
            # A mark with no ledger entry here came from elsewhere (a commit): not ours.
            return self._occupant(item, key, form, "a marked folder this ledger lacks")
        if _hash(key, skip_mark=True, volatile=_mark_volatile(mark)) != mark.get("hash"):
            return self._occupant(item, key, form, "a placed copy that has been modified")
        if form == "copy" and _mark_volatile(mark) != item.volatile:
            return self._step(item, key, "update", None, f"{item.name}: volatile changed",
                              form=form, note=note)
        return self._current_copy(item, key, source, mark, form, note)

    def _file_copy(self, item, key, source, entry, form, note) -> Step:
        if entry is None or entry.get("form") != "copy":
            return self._occupant(item, key, form, "a file the placer did not place")
        if _hash(key) != entry.get("hash"):
            return self._occupant(item, key, form, "a placed copy that has been modified")
        return self._current_copy(item, key, source, entry, form, note)

    def _current_copy(self, item, key, source, mark, form, note) -> Step:
        if form != "copy":
            return self._step(item, key, "update", None, f"{item.name}: now a {form}",
                              form=form, note=note)
        if bool(mark.get("held")) != bool(item.held):
            return self._step(item, key, "update", None, f"{item.name}: held changed",
                              form=form, note=note)
        if mark.get("source") != source or self.source_hash != mark.get("source_hash"):
            return self._step(item, key, "update", None, f"{item.name}: the source changed",
                              form=form, note=note)
        return self._step(item, key, "keep", None, f"{item.name} is current", form=form)

    def _tracked(self, key: str) -> bool | None:
        """Whether git tracks `key` or anything under it: one `git ls-files` per folder.
        None when git did not answer."""
        import time

        parent_dir, base = os.path.split(key)
        if parent_dir not in self.git:
            if self.git_left is None:
                self.git[parent_dir] = _git_files(parent_dir)
            else:
                start = time.monotonic()
                self.git[parent_dir] = _git_files(parent_dir, self.git_left)
                self.git_left = max(0.0, self.git_left - (time.monotonic() - start))
        files = self.git[parent_dir]
        if files is _NO_ANSWER:
            return None
        if not files:
            return False
        return base in files or any(path.startswith(base + "/") for path in files)

    def removals(self) -> list[Step]:
        steps = []
        for key, entry in self.placed.items():
            if key in self.named:
                continue
            label = (entry.get("harness"), entry.get("kind"), entry.get("name"))
            if label in self.unrouted or self._unread(key, entry):
                continue
            item = _entry_item(key, entry)
            steps.append(self._step(item, key, "remove", None,
                                    f"{item.name} is no longer wanted at {key}",
                                    form=entry.get("form", "link")))
        return steps

    def _unread(self, key: str, entry: dict) -> bool:
        """Whether `key` is a harness placement outside its row's own folder while the
        setting `accounts` is refused: it may be in another account's folder, which
        nothing knows now, so it stands as it is."""
        row = self.rows.get(entry.get("harness"))
        kind = entry.get("kind", "skill")
        if row is None or entry.get("dest") or kind not in row.unread:
            return False
        own = row.harness_dir(kind)
        return own is None or os.path.dirname(key) != os.path.realpath(own)


def _held_by_another(ledger: dict, owner: str, key: str) -> bool:
    """Whether an owner other than `owner` places `key` now: while one does, a hand-over
    of `key` by `owner` stands, even when it was handed on again since."""
    return any(name != owner and isinstance(record, dict)
               and key in record.get("placed", {}) for name, record in ledger.items())


def _entry_item(key: str, entry: dict) -> Item:
    return Item(Path(entry.get("source", key)), entry.get("harness", ""),
                entry.get("name", os.path.basename(key)), entry.get("kind", "skill"),
                dest=Path(key), held=bool(entry.get("held")))


def _git_files(repo_dir: str, seconds: float | None = None) -> frozenset | None | object:
    """The paths git tracks under `repo_dir`, relative to it, or None outside a work tree
    or without git, or `_NO_ANSWER` when git ran out of time or was ended before it
    answered. `seconds` is how long both git calls may take together; None gives each 10
    seconds."""
    import time

    from . import git

    if not os.path.isdir(repo_dir):
        return None
    end = None if seconds is None else time.monotonic() + seconds

    def ask(*argv):
        left_s = _GIT_SECONDS if end is None else min(_GIT_SECONDS, end - time.monotonic())
        return git.run(repo_dir, *argv, timeout_s=left_s)

    answer = ask("rev-parse", "--is-inside-work-tree")
    if answer.ok:
        if answer.line != "true":
            return None
        answer = ask("ls-files", "-z")
    if not answer.answered and answer.state != git.NOT_RUN:
        return _NO_ANSWER
    if not answer.ok:
        return None
    return frozenset(path for path in answer.text.split("\0") if path)


# -- the disk -----------------------------------------------------------------------------

def _is_junction(path: str) -> bool:
    return os.path.isjunction(path)


def _is_link(path: str) -> bool:
    return os.path.islink(path) or _is_junction(path)


def _link_said(path: str) -> str:
    """The target the link or junction at `path` holds, as this system spells a path."""
    from .paths import link_target

    return link_target(path)


def _link_points(path: str) -> str:
    """Where the link or junction at `path` points, as an absolute path."""
    return os.path.normpath(os.path.join(os.path.dirname(path), _link_said(path)))


def _same(a: str, b: str) -> bool:
    return os.path.normpath(a) == os.path.normpath(b) \
        or os.path.realpath(a) == os.path.realpath(b)


def _link_text(item: Item, source: str, key: str) -> str:
    """What a link of `item` at `key` says: relative for a held item, so it survives the
    project tree moving; else the absolute source. On Windows a `/` in it is spelled `\\`,
    as `moxi.paths.link_target` reads a link back."""
    if item.held:
        return os.path.relpath(os.path.realpath(source), os.path.dirname(key))
    return source.replace("/", "\\") if _WINDOWS else source


def _symlink_allowed(link_dir: str) -> bool:
    """Whether this account can make a symlink in `harness_dir` (or its nearest existing
    parent): makes `.moxi-probe-<hex>` and removes it."""
    import secrets

    while link_dir and not os.path.isdir(link_dir):
        parent = os.path.dirname(link_dir)
        if parent == link_dir:
            return False
        link_dir = parent
    probe = os.path.join(link_dir, f".moxi-probe-{secrets.token_hex(4)}")
    try:
        os.symlink(probe + "-target", probe)
    except OSError:
        return False
    try:
        os.unlink(probe)
    except OSError:
        pass
    return True


def _read_mark(marked_dir: str) -> dict | None:
    try:
        with open(os.path.join(marked_dir, MARK), "rb") as fh:
            mark = json.loads(fh.read())
    except FileNotFoundError:
        return None
    except (ValueError, IsADirectoryError, NotADirectoryError):
        return None
    return mark if isinstance(mark, dict) else None


def _hash(path: str, *, skip_mark: bool = False, volatile: Sequence[str] = ()) -> str:
    """SHA-256 over a file's bytes, or over a folder's sorted relative paths and file
    bytes (a symlink inside counts by its text). `skip_mark` leaves out a copy's mark;
    `volatile` leaves out each of a folder's relative paths it names, with everything
    under it."""
    import hashlib

    digest = hashlib.sha256()
    if not os.path.isdir(path) or os.path.islink(path):
        digest.update(b"F\0")
        _feed(digest, path)
        return digest.hexdigest()
    for rel, kind, full in sorted(_entries(path)):
        if skip_mark and rel == MARK:
            continue
        if any(rel == path or rel.startswith(path + "/") for path in volatile):
            continue
        digest.update(kind.encode() + b"\0" + rel.encode("utf-8", "surrogateescape") + b"\0")
        if kind == "F":
            _feed(digest, full)
        elif kind == "L":
            digest.update(os.readlink(full).encode("utf-8", "surrogateescape") + b"\0")
    return digest.hexdigest()


def _feed(digest, path: str) -> None:
    with open(path, "rb") as fh:
        size = 0
        while chunk := fh.read(_BLOCK):
            digest.update(chunk)
            size += len(chunk)
    digest.update(b"\0" + str(size).encode() + b"\0")


def _entries(root: str) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []

    def walk(current_dir: str, prefix: str) -> None:
        with os.scandir(current_dir) as found:
            for entry in found:
                rel = prefix + entry.name
                if entry.is_symlink() or _is_junction(entry.path):
                    out.append((rel, "L", entry.path))
                elif entry.is_dir():
                    out.append((rel, "D", entry.path))
                    walk(entry.path, rel + "/")
                else:
                    out.append((rel, "F", entry.path))

    walk(root, "")
    return out


# -- the ledger ---------------------------------------------------------------------------

def _ledger_path() -> Path:
    from . import paths

    return paths.core().state_dir() / LEDGER


def _read_ledger() -> dict:
    """The ledger, {} when it is missing. On Windows an open that meets another process
    renaming a new ledger into place raises `PermissionError`, so the read is then tried
    again for as long as `files.replace` tries; elsewhere every error is raised at once.
    `files` is imported only then."""
    path = _ledger_path()

    def read() -> bytes:
        return path.read_bytes()

    try:
        try:
            raw = read()
        except PermissionError:
            if not _WINDOWS:
                raise
            from . import files

            raw = files._windows_retry(read)
        data = json.loads(raw)
    except FileNotFoundError:
        return {}
    except ValueError as exc:
        raise ValueError(f"{path} does not read as JSON ({exc}); move it aside, and the "
                         "placer starts a new ledger") from None
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object; move it aside, and the placer "
                         "starts a new ledger")
    for record in data.values():
        if isinstance(record, dict):
            record.setdefault("placed", {})
            record.setdefault("handed", {})
    return {k: v for k, v in data.items() if isinstance(v, dict)}


def _write_ledger(ledger: dict) -> None:
    from . import files

    kept = {owner: record for owner, record in sorted(ledger.items())
            if record.get("placed") or record.get("handed")}
    files.atomic_write(_ledger_path(), json.dumps(kept, indent=1, sort_keys=True) + "\n")


def _record(ledger: dict, owner: str) -> dict:
    return ledger.setdefault(owner, {"placed": {}, "handed": {}})


#: The folders an installer puts packages in, which an older install of a package lay in.
_PACKAGE_HOMES = ("site-packages", "dist-packages")


def from_package(found, source: str | os.PathLike) -> bool:
    """Whether `source`, a placement's recorded source, lies in module `found`'s own
    installed package: the placements `moxi install` makes for its `SKILLS`.

    It does when the source is under the folder the module's top-level package is
    installed in now (the link's own path, or that path resolved), or under a folder of
    the same name directly inside a `site-packages` or `dist-packages` folder, where an
    older install of the package lay before an upgrade moved it. A project folder that
    happens to carry the package's name is neither, so a project's own skills and
    placements handed over from another module never count."""
    package = getattr(found, "package", None) if found is not None else None
    if not package or not source:
        return False
    top = package.split(".")[0]
    source = os.path.abspath(os.fspath(source))
    here = _package_dir(top)
    if here is not None:
        for path in {source, os.path.realpath(source)}:
            if _inside(path, here) or _inside(path, os.path.realpath(here)):
                return True
    parts = Path(source).parts
    return any(parts[i] == top and parts[i - 1] in _PACKAGE_HOMES and i + 1 < len(parts)
               for i in range(1, len(parts)))


def _package_dir(top: str) -> str | None:
    """The folder top-level package `top` is installed in, or None (not importable, or not
    a folder on disk)."""
    import importlib.resources

    try:
        package_dir = importlib.resources.files(top)
    except (ImportError, TypeError, ValueError):
        return None
    return os.path.abspath(package_dir) if isinstance(package_dir, Path) else None


def _core_lock():
    from . import files, paths

    return files.lock(paths.core_lock(), nested=True)


# -- apply --------------------------------------------------------------------------------

def apply(steps: Sequence[Step], *, replace: bool = False, accept_diff: bool = False,
          ask: Callable[[str], bool] | None = None,
          say: Callable[[str], object] = print,
          on_moved: Callable[[Step, Path], object] | None = None) -> list[Placed]:
    """Carry a plan out, in order, under the core lock. Returns the placements the plan
    leaves in place (each `add`, `update` and `keep`, and each refusal `replace` placed
    over), read back after.

    A `remove` step removes the placement as `remove` does and drops its ledger entry. A
    step that places a target the owner handed over is skipped while any other owner
    places it, and otherwise drops that lapsed hand-over. A `refuse` and a
    `skip` say their line and change nothing, except that `replace=True` moves the
    occupant of a `refuse` with cause `occupant` or `tracked` to
    `DATA/moxi/displaced/<UTC stamp>/<harness>/<name>` and places the item, once the
    occupant is found equal to what would be placed, `accept_diff` is True, or `ask`
    answers yes (module doc, "Replacing"). An `OSError` on one step says one line and
    leaves that step's placement as it was; the rest go on.

    `on_moved(step, copy)` is told of each path of the user's that a step moved aside: the
    occupant a replace placed over (`step.occupant`), or the edited copy a `remove` step
    took away (`step.target`). `copy` is where it is under `displaced/`. It is called only
    when the path was moved there whole and has not gone back whole by the step's end, so
    `copy` is the one to bring back: not when moving it aside failed, also partway (the
    step's line names both places), and not when a failed place put it back. It is called
    after the step's ledger entry is written, under the core lock, also when the step ends
    in an exception or an interrupt, so it should only take note.
    """
    import time

    steps = list(steps)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())  # noqa: MX7 -- a backup file name
    done: list[Placed] = []
    notes: list[str] = []
    with _core_lock():
        ledger = _read_ledger()
        written = json.dumps(ledger, sort_keys=True)
        for step in steps:
            places = step.action in ("add", "update") or (
                step.action == "refuse" and replace and step.cause in _OCCUPANTS)
            if places and step.note and step.note not in notes:
                notes.append(step.note)
                say(step.note)
            aside: list[Path] = []
            try:
                placed = _apply_one(step, ledger, replace=replace, stamp=stamp, say=say,
                                    aside=aside, accept_diff=accept_diff, ask=ask)
            except OSError as exc:
                say(f"{step.item.name} for {step.item.harness}: could not "
                    f"{step.action} {step.target}: {exc}")
                continue
            finally:
                now = json.dumps(ledger, sort_keys=True)
                if now != written:
                    _write_ledger(ledger)
                    written = now
                if on_moved is not None:
                    for copy in aside:
                        on_moved(step, copy)
            if placed is not None:
                done.append(placed)
    return done


def _apply_one(step: Step, ledger: dict, *, replace: bool, stamp: str, say,
               aside: list[Path], accept_diff: bool = False, ask=None) -> Placed | None:
    """One step. A step that places a target this owner handed over first checks the
    hand-over: while any other owner places the target the step is skipped, and once
    the target is placed the lapsed `handed` entry is dropped. `aside` is left holding
    the copy of a path the step moved aside, unless that path went back whole."""
    if step.action == "skip":
        say(step.reason)
        return None
    key = str(step.target)
    handed = ledger.get(step.owner, {}).get("handed", {})
    if step.target is not None and key in handed and step.action != "remove":
        if _held_by_another(ledger, step.owner, key):
            to = handed[key].get("to", "another owner")
            say(f"{step.item.name} was handed to {to}; skipped")
            return None
    placed = _apply_step(step, ledger, replace=replace, stamp=stamp, say=say,
                         aside=aside, accept_diff=accept_diff, ask=ask)
    if placed is not None:
        ledger.get(step.owner, {}).get("handed", {}).pop(key, None)
    return placed


def _apply_step(step: Step, ledger: dict, *, replace: bool, stamp: str, say,
                aside: list[Path], accept_diff: bool = False, ask=None) -> Placed | None:
    item, key, owner = step.item, step.target, step.owner
    if step.action == "refuse":
        if not (replace and step.cause in _OCCUPANTS and step.occupant is not None):
            say(f"{item.name} for {item.harness} not placed: {step.reason}")
            return None
        occupant = str(step.occupant)
        if not accept_diff and not _may_replace(step, occupant, ask, say):
            return None
        moved = _displace(occupant, stamp, item.harness, item.name)
        aside.append(moved)   # before the line: `say` may raise, or be interrupted
        say(f"moved {occupant} to {moved}")
        _record(ledger, owner)["placed"].pop(str(key), None)
        try:
            return _place(step, ledger)
        except BaseException:
            _put_back(str(key), occupant, moved, say, aside)
            raise
    key = str(key)
    if step.action == "remove":
        entry = _record(ledger, owner)["placed"].get(key)
        if entry is not None:
            _unplace(owner, key, entry, stamp, say, aside)
            _record(ledger, owner)["placed"].pop(key, None)
        return None
    if step.action == "keep":
        mine = _record(ledger, owner)["placed"]
        if key not in mine:
            mine[key] = _entry(step, in_place=step.reason == HELD_IN_PLACE)
        return _placed(owner, key, mine[key])
    if step.action == "update":
        # Only a placement plan found to be this owner's, and unmodified, is updated.
        _remove_path(key)
        _record(ledger, owner)["placed"].pop(key, None)
    return _place(step, ledger)


def _may_replace(step: Step, occupant: str, ask, say) -> bool:
    """Whether a replace may move `occupant` aside: it is equal to what `step` would
    place, or `ask` (a terminal's yes-or-no question) answers yes to a question that
    names the differences. With no `ask` a different occupant is refused, naming
    `--accept-diff`."""
    item = step.item
    differs = _differences(occupant, item)
    if not differs:
        return True
    if ask is None:
        say(f"{item.name} for {item.harness} not replaced: {occupant} differs from what "
            f"would be placed ({'; '.join(differs)}); pass --accept-diff to replace it")
        return False
    question = "\n".join([f"{occupant} differs from what would be placed for {item.name}:",
                          *(f"  {line}" for line in differs),
                          f"Move {occupant} aside and place {item.name} there? [y/N] "])
    if ask(question):
        return True
    say(f"{item.name} for {item.harness} not replaced: {occupant} was kept")
    return False


#: The most paths one line of `_differences` names before it counts the rest.
_DIFF_NAMES = 8


def _differences(occupant: str | os.PathLike, item: Item) -> list[str]:
    """What differs between the path at `occupant` and what placing `item` puts there, a
    line each; [] when they are equal (module doc, "Replacing")."""
    occupant, source = os.fspath(occupant), os.path.abspath(os.fspath(item.source))
    if _is_link(occupant):
        pointed = _link_points(occupant)
        return [] if _same(pointed, source) else [f"it is a link to {pointed}"]
    is_dir, wants_dir = os.path.isdir(occupant), os.path.isdir(source)
    if is_dir != wants_dir:
        return [f"it is a {'folder' if is_dir else 'file'}, and what would be placed "
                f"is a {'folder' if wants_dir else 'file'}"]
    if not is_dir:
        return [] if _hash(occupant) == _hash(source) else ["the file's bytes differ"]

    def tree(root: str) -> dict[str, tuple[str, str]]:
        return {rel: (kind, full) for rel, kind, full in _entries(root)
                if kind != "D" and rel != MARK and not any(rel == v or rel.startswith(v + "/")
                                           for v in item.volatile)}

    theirs, ours = tree(occupant), tree(source)
    changed = []
    for rel in sorted(set(theirs) & set(ours)):
        (kind, full), (want, wanted) = theirs[rel], ours[rel]
        if kind != want or (kind == "F" and _hash(full) != _hash(wanted)) or (
                kind == "L" and os.readlink(full) != os.readlink(wanted)):
            changed.append(rel)
    lines = []
    for label, names in (("only there", sorted(set(theirs) - set(ours))),
                         ("only in what would be placed", sorted(set(ours) - set(theirs))),
                         ("different", changed)):
        if names:
            shown = ", ".join(names[:_DIFF_NAMES])
            more = len(names) - _DIFF_NAMES
            lines.append(f"{label}: {shown}" + (f" and {more} more" if more > 0 else ""))
    return lines


def _entry(step: Step, *, in_place: bool = False) -> dict:
    item = step.item
    entry = {"kind": item.kind, "harness": item.harness, "name": item.name,
             "form": IN_PLACE if in_place else step.form,
             "source": os.path.abspath(os.fspath(item.source))}
    if item.dest is not None:
        entry["dest"] = True
    if item.held:
        entry["held"] = True
    key = str(step.target)
    if not in_place and step.form == "copy" and os.path.lexists(key) and not os.path.isdir(key):
        entry["source_hash"] = _hash(entry["source"])
        entry["hash"] = _hash(key)
    return entry


def _place(step: Step, ledger: dict) -> Placed:
    """Make the placement of an `add` (or the second half of an `update`) and record it."""
    item, key = step.item, str(step.target)
    source = os.path.abspath(os.fspath(item.source))
    parent = os.path.dirname(key)
    os.makedirs(parent, exist_ok=True)
    if os.path.lexists(key):
        raise FileExistsError(f"{key} appeared after the plan")
    is_dir = os.path.isdir(source)
    if step.form == "link":
        os.symlink(_link_text(item, source, key), key, target_is_directory=is_dir)
        entry = _entry(step)
    elif step.form == "junction":
        import _winapi

        _winapi.CreateJunction(source, key)
        entry = _entry(step)
    else:
        _copy(item, source, key, step.owner)
        entry = _entry(step)
    _record(ledger, step.owner)["placed"][key] = entry
    return _placed(step.owner, key, entry)


def _copy(item: Item, source: str, key: str, owner: str) -> None:
    import shutil

    tmp = os.path.join(os.path.dirname(key), f".{os.path.basename(key)}.moxi-tmp")
    if os.path.lexists(tmp):
        _remove_path(tmp)
    try:
        if os.path.isdir(source):
            source_hash = _hash(source, volatile=item.volatile)
            shutil.copytree(source, tmp, symlinks=True)
            _own_writable(tmp)
            mark = {"owner": owner, "source": source, "source_hash": source_hash,
                    "hash": _hash(tmp, skip_mark=True, volatile=item.volatile)}
            if item.held:
                mark["held"] = True
            if item.volatile:
                mark["volatile"] = list(item.volatile)
            with open(os.path.join(tmp, MARK), "x", encoding="utf-8") as fh:
                fh.write(json.dumps(mark, indent=1, sort_keys=True) + "\n")
        else:
            shutil.copy2(source, tmp)
        if os.path.lexists(key):
            raise FileExistsError(f"{key} appeared while it was copied")
        os.rename(tmp, key)
    except BaseException:
        if os.path.lexists(tmp):
            _remove_path(tmp)
        raise


def _own_writable(root: str) -> None:
    """Give the owner write access to each folder and file of a fresh copy. A source in a
    read-only install copies read-only, and its owner could then neither write a volatile
    path into the copy nor remove it; the copy's hash reads no mode, so nothing else
    changes. Links are left as they are."""
    import stat

    for current_dir, dirs, files in os.walk(root):
        for name in [None, *files]:
            path = current_dir if name is None else os.path.join(current_dir, name)
            if os.path.islink(path):
                continue
            mode = os.stat(path).st_mode
            want = mode | (stat.S_IRWXU if name is None else stat.S_IRUSR | stat.S_IWUSR)
            if want != mode:
                os.chmod(path, stat.S_IMODE(want))


def _remove_path(path: str) -> None:
    """Remove a link, junction, folder or file. A link or junction is removed itself and
    never followed: `shutil.rmtree` is only called on a real folder."""
    import shutil

    if _is_junction(path):
        os.rmdir(path)
    elif os.path.islink(path):
        try:
            os.unlink(path)
        except OSError:
            if not _WINDOWS:
                raise
            os.rmdir(path)   # a directory symlink on Windows
    elif os.path.isdir(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.unlink(path)


def _displace(path: str, stamp: str, harness: str, name: str) -> Path:
    """Move `path` to `DATA/moxi/displaced/<stamp>/<harness>/<name>` (a free name), by
    `_move`."""
    from . import paths

    base = paths.core().data_dir() / "displaced" / stamp / (harness or "dest") / name
    dest, n = base, 1
    while os.path.lexists(dest):
        n += 1
        dest = base.with_name(f"{name}-{n}")
    os.makedirs(dest.parent, exist_ok=True)
    _move(path, str(dest))
    return dest


def targets() -> list[Target]:
    """Every owner's placed targets, by owner then target, each with the source of the
    directory setting it lies under: `"built-in"` when the harness row's directory
    is the built-in default, `"setting"` with key `"harnesses"` when the person's
    own row names the directory, and `"setting"` with no key for a placement at an
    explicit `dest`, whose directory a caller chose outside the harness table. Reads the ledger
    and the core settings only: it writes nothing and moves nothing."""
    ledger = _read_ledger()
    settings = _core_settings()
    raw: dict[str, dict] = {}
    for row in settings["harnesses"]:
        if isinstance(row, dict) and isinstance(row.get("name"), str) \
                and row["name"] not in raw:
            raw[row["name"]] = row
    found: list[Target] = []
    for owner in sorted(ledger):
        placed = ledger[owner].get("placed", {})
        for key in sorted(placed):
            entry = placed[key]
            if not isinstance(entry, dict):
                continue
            kind = entry.get("kind", "skill")
            dir_key = "skills" if kind == "skill" else "agents"
            if entry.get("dest"):
                source, setting_key = "setting", None
            else:
                row = raw.get(entry.get("harness", ""))
                value = row.get(dir_key, "") if row is not None else ""
                if isinstance(value, str) and value:
                    source, setting_key = "setting", "harnesses"
                elif row is not None:
                    source, setting_key = "built-in", None
                else:
                    source, setting_key = "setting", None
            path = Path(key)
            found.append(Target(owner, kind, entry.get("harness", ""),
                                entry.get("name", path.name), path, path.parent,
                                source, setting_key))
    return found


def placed_targets() -> frozenset[str]:
    """Every target a placement of any owner's holds, as the ledger keys it
    (`target_key`), the owner installed now or not. Reads only."""
    return frozenset(key for record in _read_ledger().values()
                     for key in record.get("placed", {}))


def move_aside(path: str | os.PathLike, *, harness: str) -> Path:
    """Move `path` (a file, a folder or a link) to the core's
    `DATA/moxi/displaced/<UTC stamp>/<harness>/<its name>` (a free name), as a replace
    moves an occupant aside: one rename, or across volumes a whole copy checked by hash
    and then the original removed. Returns where it went. It reads and writes no ledger,
    so it is for a path no placement holds. Raises `PartlyMoved` when the copy is whole
    but the original was only partly removed, else `OSError` with `path` where it
    was."""
    import time

    key = os.path.normpath(os.path.abspath(os.fspath(path)))
    if not os.path.lexists(key):
        raise FileNotFoundError(f"{key} is not there")
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())  # noqa: MX7 -- a backup file name
    return _displace(key, stamp, harness, os.path.basename(key))


#: Windows' error for a rename from one volume to another (`ERROR_NOT_SAME_DEVICE`).
_NOT_SAME_DEVICE = 17


def _cross_device(exc: OSError) -> bool:
    import errno

    return exc.errno == errno.EXDEV or getattr(exc, "winerror", None) == _NOT_SAME_DEVICE


class PartlyMoved(OSError):
    """A move across volumes copied `path` whole to `copy`, then failed partway through
    removing `path`: what is left at `path` may be part of it, and `copy` is all of it."""

    def __init__(self, path: str, copy: str, why: OSError):
        super().__init__(f"{path} was copied whole to {copy}, then removing it failed "
                         f"partway ({why}): what is left at {path} may be only part of "
                         f"it; the whole of it is at {copy}")
        self.path, self.copy = path, copy


def _move(path: str, dest: str, on_whole: Callable[[], object] | None = None) -> None:
    """Move `path` to `dest`, which must not exist: one rename, or, where a rename can't
    cross volumes or filesystems, a whole copy checked by hash and then the original
    removed. A removal that fails raises `PartlyMoved`; any other failure raises with
    `path` where it was. `on_whole()` is called once `dest` holds all of it, before
    anything of a copied `path` is removed."""
    try:
        os.rename(path, dest)
        renamed = True
    except OSError as exc:
        if not _cross_device(exc):
            raise
        renamed = False
    if not renamed:
        _copy_whole(path, dest)
    if on_whole is not None:
        on_whole()
    if renamed:
        return
    try:
        _remove_path(path)
    except OSError as exc:
        raise PartlyMoved(path, dest, exc) from exc


def _copy_whole(path: str, dest: str) -> None:
    """Copy a link, folder or file to `dest`, links as links, and check the copy's hash
    against the original's; a copy that fails or differs is removed and raises."""
    import shutil

    try:
        if _is_link(path):
            os.symlink(os.readlink(path), dest, target_is_directory=os.path.isdir(path))
        elif os.path.isdir(path):
            shutil.copytree(path, dest, symlinks=True)
        else:
            shutil.copy2(path, dest)
        if not _is_link(path) and _hash(dest) != _hash(path):
            raise OSError(f"the copy of {path} at {dest} does not match it")
    except BaseException:
        if os.path.lexists(dest):
            _remove_path(dest)
        raise


def _put_back(key: str, occupant: str, moved: Path, say, aside: list[Path]) -> None:
    """After a place over a displaced occupant failed: remove what was written at `key`
    and move the occupant back from `moved`. A failure says where the occupant is kept.
    `aside` is emptied as soon as the occupant is back whole: what is left at `moved` from
    then on may be a part of it."""
    try:
        if os.path.lexists(key):
            _remove_path(key)
        _move(str(moved), occupant, aside.clear)
    except PartlyMoved as exc:
        say(f"could not move {occupant} back whole after the place failed: {exc}")
    except OSError as exc:
        say(f"could not move {occupant} back after the place failed: {exc}; "
            f"it is kept at {moved}")
    else:
        say(f"moved {moved} back to {occupant}: the place failed")


def _unplace(owner: str, key: str, entry: dict, stamp: str, say, aside: list[Path]) -> str:
    """Take one placement off the disk as `remove` does; return its state before. The copy
    of one that was modified is added to `aside`."""
    state = _state(owner, key, entry)
    if entry.get("form") == IN_PLACE or state == "missing":
        return state
    if not _ours(owner, key, entry):
        say(f"left {key}: it is no longer what the placer put there")
        return state
    if state == "modified" and not _is_link(key):
        moved = _displace(key, stamp, entry.get("harness", ""),
                          entry.get("name", os.path.basename(key)))
        aside.append(moved)
        say(f"{key} was modified; moved it to {moved}")
        return state
    _remove_path(key)
    return state


def _ours(owner: str, key: str, entry: dict) -> bool:
    """Whether the path at `key` is still the placement `entry` records for `owner`."""
    if _is_link(key):
        return entry.get("form") in ("link", "junction") \
            and _same(_link_points(key), entry.get("source", ""))
    if os.path.isdir(key):
        mark = _read_mark(key)
        return mark is not None and mark.get("owner") == owner
    return entry.get("form") == "copy" and "hash" in entry


# -- status, remove, adopt ----------------------------------------------------------------

def _state(owner: str, key: str, entry: dict) -> str:
    source = entry.get("source", "")
    try:
        if entry.get("form") == IN_PLACE:
            if not os.path.lexists(key):
                return "missing"
            return "ok" if os.path.realpath(key) == os.path.realpath(source) else "stale"
        if not os.path.lexists(key):
            return "missing"
        if _is_link(key):
            pointed = _link_points(key)
            if not _same(pointed, source):
                return "modified"
            return "ok" if os.path.exists(pointed) else "stale"
        volatile: tuple[str, ...] = ()
        if os.path.isdir(key):
            mark = _read_mark(key)
            if mark is None or mark.get("owner") != owner:
                return "modified"
            volatile = _mark_volatile(mark)
            if _hash(key, skip_mark=True, volatile=volatile) != mark.get("hash"):
                return "modified"
            known = mark.get("source_hash")
        else:
            if entry.get("form") != "copy" or _hash(key) != entry.get("hash"):
                return "modified"
            known = entry.get("source_hash")
        if not os.path.exists(source) or _hash(source, volatile=volatile) != known:
            return "stale"
        return "ok"
    except OSError:
        return "stale"


def _placed(owner: str, key: str, entry: dict, state: str | None = None) -> Placed:
    return Placed(owner, entry.get("kind", "skill"), entry.get("harness", ""),
                  entry.get("name", os.path.basename(key)), Path(key),
                  entry.get("form", "link"),
                  _state(owner, key, entry) if state is None else state)


def status(owner: str) -> list[Placed]:
    """Each placement of `owner` read against the disk, by target: `missing` (gone),
    `stale` (a link's target gone, or the source missing or changed), `modified` (a
    copy changed, or a link pointed elsewhere), else `ok`. Takes no lock."""
    placed = _read_ledger().get(owner, {}).get("placed", {})
    return [_placed(owner, key, placed[key]) for key in sorted(placed)]


def remove(owner: str, *, say: Callable[[str], object] = print) -> list[Placed]:
    """Remove every placement of `owner`, under the core lock, and drop its entries.

    Links and junctions are unlinked and unmodified copies deleted; a modified copy is
    moved to `DATA/moxi/displaced/` with a line, so a user's edits are never lost. A
    target held in place, or a path that is no longer what the placer put there, is
    left with its entry dropped. What the owner handed over (`adopt`) is left. Returns
    the placements removed, each with the state it had.
    """
    import time

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())  # noqa: MX7 -- a backup file name
    gone: list[Placed] = []
    with _core_lock():
        ledger = _read_ledger()
        placed = _record(ledger, owner)["placed"]
        try:
            for key in sorted(placed):
                entry = placed[key]
                try:
                    state = _unplace(owner, key, entry, stamp, say, [])
                except OSError as exc:
                    say(f"could not remove {key}: {exc}")
                    continue
                del placed[key]
                gone.append(_placed(owner, key, entry, state))
        finally:
            _write_ledger(ledger)
    return gone


def adopt(from_owner: str, to_owner: str, placements: Iterable[Placed], *,
          seeded: bool = False, say: Callable[[str], object] = print) -> list[Placed]:
    """Hand placements from `from_owner` to `to_owner`, by target, under the core lock.

    Each placement's ledger entry moves to `to_owner`, a copied folder's mark is
    rewritten to name `to_owner`, and `from_owner`'s `handed` map gains `{target: {kind,
    harness, name, "to": to_owner}}`, so its later plans skip the target while another
    owner's ledger places it (`to_owner`, or an owner it handed the target on to), and
    its `remove` leaves it. Once no owner places the target (it was removed, or handed
    back and then removed), the entry has lapsed: `from_owner`'s plan treats the item as
    any other, and `apply` drops the entry when it places the target. `to_owner`'s
    `handed` map drops the target, so handing an item back gives it back whole. Nothing
    on disk moves. A placement that is not `from_owner`'s is refused with a line and the
    rest go on. Returns the placements now `to_owner`'s.

    `seeded=True` marks each new `handed` entry `"seeded": true`: the placement was made
    as `from_owner` only so that `to_owner` could take it, not by `from_owner`'s own
    install. A seeded entry skips and lapses as any other, but `moxi install` does not
    count it as the module's own placement when it decides whether the module's skills
    wait for `--skills`. An existing `handed` entry for the target is replaced, seeded or not as
    this call says. A seeded hand-over is never handed back: a target `to_owner` handed
    over seeded is refused with a line, "<name> was seeded; <its taker> removes it", and
    the rest go on: its taker removes it instead, so a placement made that way never
    becomes the module's own.
    """
    from . import files

    if from_owner == to_owner:
        raise ValueError("adopt hands placements between two owners, not to the same one")
    moved: list[Placed] = []
    with _core_lock():
        ledger = _read_ledger()
        giver, taker = _record(ledger, from_owner), _record(ledger, to_owner)
        try:
            for placement in placements:
                key = target_key(placement.path)
                entry = giver["placed"].get(key)
                if entry is None:
                    say(f"{placement.name} at {key} is not {from_owner}'s; not handed to "
                        f"{to_owner}")
                    continue
                back = taker["handed"].get(key)
                if isinstance(back, dict) and back.get("seeded"):
                    say(f"{placement.name} was seeded; {back.get('to', from_owner)} "
                        f"removes it")
                    continue
                if entry.get("form") != IN_PLACE and os.path.isdir(key) \
                        and not _is_link(key):
                    mark = _read_mark(key)
                    if mark is not None and mark.get("owner") == from_owner:
                        mark["owner"] = to_owner
                        files.atomic_write(os.path.join(key, MARK),
                                           json.dumps(mark, indent=1, sort_keys=True) + "\n",
                                           mode=0o644)
                del giver["placed"][key]
                taker["placed"][key] = entry
                taker["handed"].pop(key, None)
                handed = {"kind": entry.get("kind", "skill"),
                          "harness": entry.get("harness", ""),
                          "name": entry.get("name", os.path.basename(key)),
                          "to": to_owner}
                if seeded:
                    handed["seeded"] = True
                giver["handed"][key] = handed
                moved.append(_placed(to_owner, key, entry))
        finally:
            _write_ledger(ledger)
    return moved


__all__ = ["FORMS", "SETTINGS", "KINDS", "ACTIONS", "CAUSES", "STATES", "MARK", "LEDGER",
           "IN_PLACE", "HELD_IN_PLACE", "FILE_NOTE", "DIR_NOTE", "Item", "Step", "Placed", "Harness",
           "harnesses", "chosen", "target_key", "from_package", "plan", "apply", "status",
           "remove", "adopt", "placed_targets", "move_aside", "PartlyMoved"]

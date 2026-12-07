"""The launcher's own doctor checks, `rows()`, which the announcement's `DOCTOR` names.

The core already checks the launcher's settings and its declared stores. The launcher adds
one row per harness, `catalog.<harness>`: the installed harness's `--help` against the
shipped flag catalog (`moxi_launcher.catalog.diff`). A person-only harness's row also
warns when the core placer still holds a target under a folder that harness reads.

* `fail`: a flag a catalog row spells is no longer listed, so a launch that sets the row
  would be refused by the harness. This holds when another `--help` could not be read.
* `warn`: the help lists flags the catalog does not know, or no longer lists one the
  catalog recorded as there; or the help could not be read. Nothing a launch composes
  breaks; the new flags pass on after `--`, or are refused for a harness that passes
  nothing on.
* `off`: the harness's command is not on PATH.
* `ok`: every flag matches.

`queue` says whether the run queue is on and whether anyone is told when it stops: `off`
with `queue.enabled` off; `ok` with it on and the watch on (`watch.enabled`); `warn`, "on;
nobody is told if it stops (watch.enabled is off)", with the queue on and the watch off;
`warn` when the launcher's config can't be read, since then the queue's timer runs nothing.

`queue.path` compares each harness in rotation on the terminal record's PATH with the
PATH the queue's timer starts with. It is `off` when the timer is not written or there is
no record, `warn` when that PATH cannot be told or would miss a harness or start another
file, and `ok` when they agree. Its fix is the system's from `moxi.units.search_path`.

`usage.store` compares usage's canonical state directory with the one the queue last
observed. It is `off` without usage or before the first queue tick, `warn` when they
differ, and `ok` when they agree.

With cache installed it adds `keep-warm.timer`: whether cache's watcher asks about the
launched sessions, without which a session launched with keep-warm is not kept warm. The
keep-warm subscription asks about every session cache times and needs nothing of a
session's environment, so the row is the same on every system. It reads cache's API
(`asking` and `clock_records`) and the launch log, and takes the first of these that
holds:

* `warn`: the installed cache has no `asking`, so it is too old to say what its timer
  asks. A restart cures nothing; cache is upgraded first.
* `warn`: `asking` answers null, which only a cache older than the one that asks on every
  system does where it can't read a process's environment. cache is upgraded first.
* `warn`: cache refuses the keep-warm subscription; `moxi cache timers` says why.
* `warn`: a fresh clock record has no `asks`, so the running watcher is older than the
  installed cache. The fix is the restart.
* `warn`: a launched session's fresh record has `asks` without the subscription, which a
  watcher started now would ask. The fix is the restart.
* `ok`: none of these.

A record is fresh when its `seen_at` is no older than its own `stale_after`.
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from moxi import harnesses as harness_table
from moxi.doctor import Row
from moxi.store import StoreError

# keep-sorted start
from . import cachetimers
from . import catalog
from . import firing
from . import joiner
from . import presets
from . import rotation
from . import store
from . import usage_client
# keep-sorted end

MODULE = "launcher"
#: How many flags a row's detail names before it says how many more.
SHOWN = 8
#: The keep-warm row's name.
KEEP_WARM = "keep-warm.timer"
#: The queue's switch row name, and its timer's PATH row name.
QUEUE = "queue"
QUEUE_PATH = "queue.path"
#: The restart of cache's watcher: by services where it runs the watcher, else by hand.
RESTART = ("moxi services restart cache/watch, or without services stop moxi cache watch "
           "and start it again")


def rows(read: catalog.Reader | None = None) -> Iterator[Row]:
    """Every row the launcher adds to `moxi doctor`. `read` stands in for running the
    harness in tests."""
    for harness in catalog.HARNESSES:
        yield from catalog_rows(catalog.diff(harness, read=read))
    yield queue_row()
    yield queue_path_row()
    yield usage_store_row()
    cache = joiner.cache_api()
    if cache is not None:
        yield keep_warm_row(cache)
    yield from child_rows()


def usage_store_row() -> Row:
    """Whether this launcher's last queue tick saw usage's canonical store."""
    api = usage_client.api()
    if api is None or not hasattr(api, "state_home"):
        return Row(MODULE, "usage.store", "off", "usage interface 12 is not installed")
    current = str(api.state_home())
    recorded = usage_client.recorded_state_home()
    if recorded is None:
        return Row(MODULE, "usage.store", "off",
                   f"usage resolves {current}; no queue tick has recorded it yet")
    if recorded != current:
        return Row(MODULE, "usage.store", "warn",
                   f"usage resolves {current}, but the queue last observed {recorded}",
                   "remove MOXI_USAGE_STATE_HOME from launcher service and relaunch env")
    return Row(MODULE, "usage.store", "ok", f"usage and the queue resolve {current}")


def child_rows() -> Iterator[Row]:
    """Repairs doctor can offer for live children whose parent endpoint is gone."""
    try:
        with store.reading() as conn:
            if conn is None:
                return
            children = firing.orphaned_children(conn)
    except (StoreError, sqlite3.Error, OSError):
        return
    for child in children:
        yield Row(MODULE, f"child.{child.request_id}", "warn",
                  f"child launch {child.request_id} still runs after its parent session "
                  f"{child.child_of} ended",
                  f"moxi launcher end-child {child.request_id}")


def catalog_rows(diff: catalog.Diff) -> Iterator[Row]:
    """The catalog verdict and any table warning for one harness."""
    yield catalog_row(diff)
    facts = harness_table.known().get(diff.harness)
    if facts is None or not (facts.programs or facts.tool_marks):
        detail = (f"catalog {diff.harness} has no harnesses row naming its programs, so "
                  "the agent test can't tell its shells from yours; add one: moxi config "
                  f"set moxi harnesses --add '{{name = \"{diff.harness}\", programs = "
                  "[...]}'")
        yield Row(MODULE, f"catalog.{diff.harness}.table", "warn", detail)


def catalog_row(diff: catalog.Diff) -> Row:
    """The doctor row of one harness's `--help` diff."""
    name = f"catalog.{diff.harness}"
    if diff.missing:
        command = catalog.load(diff.harness).command or diff.harness
        return Row(MODULE, name, "off", f"{command} is not on PATH")
    row = _catalog_diff_row(diff)
    return _reads_row(diff.harness, row)


def _catalog_diff_row(diff: catalog.Diff) -> Row:
    """One installed harness's catalog/help result, before its reads-folder check."""
    name = f"catalog.{diff.harness}"
    # A help that could not be read doesn't hide a flag removed from one that could.
    errors = [h.error for h in diff.helps if h.error]
    removed = [f"{h.command} no longer lists {_flags(h.removed)}"
               for h in diff.helps if h.removed and not h.error]
    if removed:
        return Row(MODULE, name, "fail", "; ".join(removed + errors) + _version(diff),
                   "update moxi-launcher, or install the harness version its catalog "
                   "was checked against")
    if errors:
        return Row(MODULE, name, "warn", "; ".join(errors))
    said = []
    for h in diff.helps:
        if h.added:
            said.append(f"{h.command} lists flags the catalog does not know: "
                        f"{_flags(h.added)}")
        if h.gone:
            said.append(f"{h.command} no longer lists {_flags(h.gone)}")
    if said:
        return Row(MODULE, name, "warn", "; ".join(said) + _version(diff),
                   "nothing to do now: an unknown flag "
                   + ("passes on after --" if catalog.passes_on(diff.harness)
                      else "is refused"))
    helps = " and ".join(h.command for h in diff.helps)
    return Row(MODULE, name, "ok", f"the catalog matches {helps}{_version(diff)}")


def _reads_row(harness: str, row: Row) -> Row:
    """Add the placed-target warning to a person-only catalog row."""
    own = catalog.load(harness)
    if own.launched_by != "person" or not own.reads:
        return row
    from moxi import place

    found = [(target, read) for target in place.targets()
             if (read := _read_location(target.path, own.reads)) is not None]
    if not found:
        return row
    command = own.command or harness
    count = len(found)
    kinds = {target.kind for target, _read in found}
    if kinds == {"skill"}:
        things = "skill" if count == 1 else "skills"
    elif kinds == {"agent"}:
        things = "agent file" if count == 1 else "agent files"
    else:
        things = "target" if count == 1 else "targets"
    paths = ", ".join(_shown_path(target.path) for target, _read in found)
    warning = f"Moxi placed {count} {things} where {command} reads them: {paths}"
    fixes: list[str] = []
    sources = [(target, *_target_source(target, read)) for target, read in found]
    if any(source == "built-in" for _target, source, _key in sources):
        fixes.append("run moxi install to move them")
    keys = []
    for _target, source, key in sources:
        if source != "setting":
            continue
        if key is not None and key not in keys:
            keys.append(key)
    fixes.extend(f"your setting {key} points there; point it at another folder and run "
                 "moxi install" for key in keys)
    detail = warning if row.state == "ok" else f"{row.detail}; {warning}"
    fix = "; ".join(filter(None, (row.fix, *fixes))) or None
    return Row(row.module, row.name, "warn" if row.state == "ok" else row.state,
               detail, fix, needs=row.needs)


def _target_source(target: Any, read: str) -> tuple[str | None, str | None]:
    """Where a matched target's directory came from, including loadout's project row."""
    if target.owner != "loadout" or read.startswith(("~", "/")):
        return target.source, target.key
    from moxi import config, modules

    found = modules.load("loadout")
    if not found.ok:
        return None, None
    try:
        settings = config.load("loadout", config.schema_for(found))
    except config.ConfigError:
        return None, None
    key = "project_folders"
    if settings.source(key) != config.FILE:
        return "built-in", None
    row = settings[key].get(target.harness)
    kind = "skills" if target.kind == "skill" else "agents"
    if (isinstance(row, Mapping) and kind in row
            and _project_setting_points_to_target(target, read, row[kind])):
        return "setting", key
    return "built-in", None


def _project_setting_points_to_target(target: Any, read: str, value: object) -> bool:
    """Whether a project-relative setting still names the matched placement directory."""
    if not isinstance(value, str) or not value:
        return False
    target_dir = os.path.normpath(os.path.abspath(os.fspath(target.target_dir)))
    read_dir = os.path.normpath(read).strip(os.sep)
    target_with_separator = os.path.normcase(target_dir + os.sep)
    marker = os.path.normcase(os.sep + read_dir + os.sep)
    position = target_with_separator.rfind(marker)
    if position < 0:
        return False
    project_dir = target_dir[:position] or os.sep
    configured = value if os.path.isabs(value) else os.path.join(project_dir, value)
    configured_dir = os.path.normcase(os.path.normpath(os.path.abspath(configured)))
    return configured_dir == os.path.normcase(target_dir)


def _read_location(target: os.PathLike[str], reads: Sequence[str]) -> str | None:
    """The first catalog reads folder containing ``target``, including a relative part."""
    from moxi import paths

    path = os.path.normcase(os.path.normpath(os.path.abspath(os.fspath(target))))
    for read in reads:
        if read.startswith("~"):
            root = paths.home() / read[2:] if read.startswith(("~/", "~\\")) \
                else paths.home()
            if _inside(path, root):
                return read
        elif os.path.isabs(read):
            if _inside(path, read):
                return read
        else:
            wanted = tuple(os.path.normcase(part) for part in os.path.normpath(read).split(os.sep)
                           if part not in ("", "."))
            parts = tuple(os.path.normcase(part) for part in os.path.normpath(path).split(os.sep)
                          if part)
            if wanted and any(parts[index:index + len(wanted)] == wanted
                              for index in range(len(parts) - len(wanted) + 1)):
                return read
    return None


def _inside(path: str, root: os.PathLike[str] | str) -> bool:
    root_path = os.path.normcase(os.path.normpath(os.path.abspath(os.fspath(root))))
    try:
        return os.path.commonpath((path, root_path)) == root_path
    except ValueError:
        return False


def _shown_path(path: os.PathLike[str]) -> str:
    from moxi import paths

    absolute = os.path.abspath(os.fspath(path))
    try:
        relative = os.path.relpath(absolute, paths.home())
    except (LookupError, ValueError):
        return absolute
    if relative == os.pardir or relative.startswith(os.pardir + os.sep):
        return absolute
    return "~" if relative == "." else "~/" + relative.replace(os.sep, "/")


def _rotation_commands() -> list[str]:
    """Each in-rotation harness command once, in rotation order."""
    found = presets.read()
    harnesses: list[str] = []
    for item in rotation.entries(found):
        if (not item.in_rotation or item.harness not in catalog.HARNESSES
                or item.harness in harnesses):
            continue
        harnesses.append(item.harness)
    return [catalog.load(harness).command or harness for harness in harnesses]


def queue_row() -> Row:
    """Whether the run queue is on, and whether the watch tells anyone when it stops."""
    from moxi.config import ConfigError

    from . import settings, watch

    try:
        current = settings.current()
    except (ConfigError, OSError) as exc:
        return Row(MODULE, QUEUE, "warn", f"the launcher's config can't be read, so the "
                   f"queue's timer runs nothing: {exc}")
    if current["queue.enabled"] is not True:
        return Row(MODULE, QUEUE, "off", "the run queue is off (queue.enabled)")
    if not watch.settings_of(current).enabled:
        return Row(MODULE, QUEUE, "warn",
                   "on; nobody is told if it stops (watch.enabled is off)",
                   "moxi config set launcher watch.enabled true")
    return Row(MODULE, QUEUE, "ok", "on; the watch tells the queue owner if it stops")


def queue_path_row() -> Row:
    """Whether the queue timer finds rotation's harnesses where the terminal does."""
    from moxi import paths, terminal, units

    search = units.search_path("launcher", "queue", "timer")
    if search.problem in (units.NOT_INSTALLED, units.NO_SUPERVISOR):
        return Row(MODULE, QUEUE_PATH, "off", "the queue's timer isn't written")
    try:
        record = terminal.read()
    except paths.NoAnchor:
        record = None
    if (not isinstance(record, terminal.Record) or not record.env.get("PATH")):
        return Row(MODULE, QUEUE_PATH, "off",
                   "no terminal record to compare with; the core's units PATH row says why")
    if search.value is None:
        return Row(MODULE, QUEUE_PATH, "warn",
                   f"the PATH the queue's timer runs with can't be told: {search.problem}")
    try:
        commands = _rotation_commands()
    except Exception as exc:  # noqa: BLE001 - a broken presets file is this row's answer
        return Row(MODULE, QUEUE_PATH, "off", f"presets.toml can't be read: {exc}")
    if not commands:
        return Row(MODULE, QUEUE_PATH, "ok", "no harness is in rotation")

    pathext = record.env.get("PATHEXT")
    record_env = {"PATH": record.env["PATH"]}
    timer_env = {"PATH": search.value}
    if pathext is not None:
        record_env["PATHEXT"] = timer_env["PATHEXT"] = pathext
    found: list[str] = []
    problems: list[str] = []
    fixes: list[str] = []
    taken = units.recorded_path() if units.path_source() is None else None
    for command in commands:
        there = paths.which(command, record_env)
        timer = paths.which(command, timer_env)
        if there is None:
            continue
        found.append(command)
        if timer is None:
            problems.append(f"{command} is on your terminal's PATH ({os.path.dirname(there)}) "
                            "but not on the PATH the queue's timer runs with "
                            f"({search.source})")
        elif os.path.normcase(os.path.abspath(there)) != os.path.normcase(
                os.path.abspath(timer)):
            problems.append(f"{command} on your terminal's PATH is {there}, but the queue's "
                            f"timer would start {timer}")
        else:
            continue
        command_dir = os.path.dirname(there)
        left_out = next((word for entry, word in (taken.left_out if taken else ())
                         if entry == command_dir), None)
        fix = (f"{command_dir} is left out of units' PATH ({left_out}); put {command} in a "
               "folder that is a full path, exists and isn't a virtual environment's, "
               "then type moxi modules in your own terminal and moxi install launcher"
               if left_out is not None else search.fix)
        if fix is not None and fix not in fixes:
            fixes.append(fix)
    if not problems:
        return Row(MODULE, QUEUE_PATH, "ok",
                   f"the queue's timer finds {', '.join(found)} where your terminal does")
    return Row(MODULE, QUEUE_PATH, "warn", "; ".join(problems), "; ".join(fixes) or None)


def keep_warm_row(cache: Any, *, now: float | None = None) -> Row:
    """The `keep-warm.timer` row, from cache's API `cache` and the launch log."""
    asking = getattr(cache, "asking", None)
    if asking is None:
        return Row(MODULE, KEEP_WARM, "warn",
                   "the installed moxi-cache is older than 0.1.6 and does not say what its "
                   "timer asks, so whether a session launched with keep-warm is kept warm "
                   "is not known; upgrade moxi-cache, then restart its watcher")
    expected = asking({})
    if expected is None:
        return Row(MODULE, KEEP_WARM, "warn",
                   "the installed moxi-cache is older than the launcher's subscriptions "
                   "and does not ask about sessions on this system, so no session launched "
                   "with keep-warm is kept warm; upgrade moxi-cache, then restart its "
                   "watcher")
    if cachetimers.KEEP_WARM not in expected:
        return Row(MODULE, KEEP_WARM, "warn",
                   "cache does not take the launcher's keep-warm subscription, so no "
                   "launched session is kept warm; moxi cache timers lists it under "
                   "refused with the reason", "moxi cache timers")
    now = time.time() if now is None else now
    fresh = [record for record in cache.clock_records() if _fresh(record, now)]
    if any("asks" not in record for record in fresh):
        return Row(MODULE, KEEP_WARM, "warn",
                   "cache's watcher was started before cache was upgraded, so a session "
                   "launched with keep-warm is not kept warm; restart the watcher", RESTART)
    try:
        launched = _launched(fresh)
    except (StoreError, sqlite3.Error, OSError) as exc:
        return Row(MODULE, KEEP_WARM, "warn",
                   f"the launch log could not be read ({exc}), so whether cache's "
                   "watcher asks about the launched sessions is not known")
    behind = [record for record in launched
              if cachetimers.KEEP_WARM not in (record["asks"] or ())]
    if behind:
        count = len(behind)
        sessions = "session" if count == 1 else "sessions"
        return Row(MODULE, KEEP_WARM, "warn",
                   f"cache's watcher does not ask about {count} launched {sessions} that "
                   "a watcher started now would ask about, so none of them is kept warm "
                   "if it was launched with keep-warm; restart the watcher", RESTART)
    if launched:
        return Row(MODULE, KEEP_WARM, "ok",
                   "cache's timer asks about every launched session it times")
    return Row(MODULE, KEEP_WARM, "ok",
               "cache takes the keep-warm subscription; no launched session is being timed")


def _fresh(record: Mapping[str, Any], now: float) -> bool:
    seen, stale = record.get("seen_at"), record.get("stale_after")
    return (isinstance(seen, (int, float)) and isinstance(stale, (int, float))
            and now - seen <= stale)


def _launched(records: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The records of sessions a launch holds; `[]` with no launch log."""
    with store.reading() as conn:
        if conn is None:
            return []
        return [record for record in records
                if store.resolve(conn, str(record.get("session"))) is not None]


def _flags(flags) -> str:
    shown = ", ".join(flags[:SHOWN])
    more = len(flags) - SHOWN
    return shown + (f" and {more} more" if more > 0 else "")


def _version(diff: catalog.Diff) -> str:
    version = next((h.version for h in diff.helps if h.version), None)
    return "" if version is None else f" ({diff.harness} {version})"

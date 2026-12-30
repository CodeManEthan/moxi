"""The launcher's own doctor checks, `rows()`, which the announcement's `DOCTOR` names.

The core already checks the launcher's settings and its declared stores. The launcher adds
one row per harness, `catalog.<harness>`: the installed harness's `--help` against the
shipped flag catalog (`moxi_launcher.catalog.diff`).

* `fail`: a flag a catalog row spells is no longer listed, so a launch that sets the row
  would be refused by the harness. This holds when another `--help` could not be read.
* `warn`: the help lists flags the catalog does not know, or no longer lists one the
  catalog recorded as there; or the help could not be read. Nothing a launch composes
  breaks; the new flags pass on after `--`, or are refused for a harness that passes
  nothing on.
* `off`: the harness's command is not on PATH.
* `ok`: every flag matches.

`asking.<harness>`, for Claude Code, Codex, Grok, Muse and OpenCode, takes the harness's
saved asking settings from `saved_asking.saved_asking`, with no project and this
process's environment, and says whether an effective saved value of the keys `SAVED`
names lets calls run that the harness would otherwise ask about. It opens no file itself.
A value in Claude Code's managed settings counts before the user's, and its row names the
managed file only when it holds `permissions.defaultMode` or can't be read:

* `warn`: the key holds a value that was tried and let such a call run. The row names the
  file, the key and the value, says when your launch defaults (`[defaults]`) do the same,
  and how to put it back, which in a managed file is the administrator's to change. A
  file that can't be read is a `warn` too.
* `off`: the key holds a value nobody has tried, or the file wasn't looked at, since where
  the harness keeps it on this system isn't confirmed (Muse on macOS).
* `ok`: the file or the key isn't there, so the harness keeps its own default, or the
  value was tried and let no such call run.

It writes nothing, and takes no project's settings, no list of single calls you allowed
and no sign-in file. Copilot has no row: its saved settings aren't read.

`queue` says whether the run queue is on, whether its newest ticks fail, and who the watch
tells when it stops: `off` with `queue.enabled` off; `warn` when the launcher's config
can't be read, since then the queue's timer runs nothing; `warn` from the first failed
tick, by the run lines or the tick's stamp, with how many failed in a row, since when, the
step and its words, and how many jobs they still launched; `warn` with `watch.queue_stop`
off ("nobody is told if it stops"), and with nobody named to hear (no `policy.queue_owner`
in comms, no `watch.queue_stop_to` and no job that waits or runs with a notify name), when
it names the settings that name one; `ok` otherwise, naming who is told. Without comms it
is `ok` and says a stop shows only here and in the run lines.

`memory.warning` reports whether the enabled memory warning can use comms. Without
comms it warns that nobody will hear. The last reading is in `moxi launcher memory`.

Every `warn` and `fail` row says what is wrong in one plain sentence (`problem`) and gives
its remedy in parts: the words, and a command only where one command runs as it stands.
A fix that another object writes (cache's for an uncovered session, the system's for the
queue timer's PATH) stays whole, as `fix`.

`queue.put-aside` is there only while the tick has put a job aside (a `held` job whose
reason starts `put aside: `), and is a `warn` that lists each one's id and words; its
command releases the first, `moxi launcher queue release` and that job's id. A launch log
that can't be read is a `warn` too.

`queue.path` compares each harness in rotation on the terminal record's PATH with the
PATH the queue's timer starts with. It is `off` when the timer is not written or there is
no record, `warn` when that PATH cannot be told or would miss a harness or start another
file, and `ok` when they agree. Its fix is the system's from `moxi.units.search_path`.

`usage.store` compares usage's canonical state directory with the one the queue last
observed. It is `off` without usage or before the first queue tick, `warn` when they
differ, and `ok` when they agree.

`scratch` inspects the launcher's owned scratch root: `warn` when any removable folder
has waited more than a day, when any `owner gone` folder or unfinished trash entry is
present, or when folders cannot be checked because the store is unreadable; `off` when
`scratch.enabled` is off with nothing waiting, owner gone or unfinished; and `ok` otherwise.

`scratch.codex-policy` is there only while the user's Codex `config.toml` sets an
include-only `shell_environment_policy` (a non-empty `include_only`, or an include in
`filters`), which keeps `MOXI_LAUNCHER_SCRATCH` out of every Codex tool shell (`warn`). A
file that is missing or doesn't parse gives no row.

`muse.api-key` is there only while `muse.use_api_key` is on (`ok`: which runs bill the
person's Meta API key) or `META_API_KEY` is set with the setting off (`warn`: Muse launches
don't get it).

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
* `ok`: none of these. When a launched session it times is Codex's, the row adds
  `CODEX_SUBAGENT_LIMIT`: on `gpt-5.6-sol` and `gpt-5.6-terra`, once such a session has
  started a subagent, keep-warm stops nudging it for that subagent and recycle on expiry
  stops acting on it.

A record is fresh when its `seen_at` is no older than its own `stale_after`.

With cache installed it also adds `session.clock`, after `keep-warm.timer`: whether a live
launch has a setting that acts only through cache's clock while cache's watcher doesn't
cover its session. The settings are `keep_warm` on (`keepwarm.launch_on`),
`recycle_on_expiry` at `clear` or `compact` (`recycle.EXPIRY`), and `handoff_before_expiry`
on. Each counts only where its row is offered for the launch's harness here. It reads
cache's interface 2 (`uncovered` and `clock_records`) and the launch log, starts nothing
and writes nothing. An uncovered entry
is a launch's when its session id is one the launch holds (`store.session_ids`), or its
process is the launch's own by pid and start time (`store.is_launch_parent`); two live
launches holding one id are both named. The first of these that holds:

* `warn`: the launch log can't be read.
* no row: no live launch has any of these settings, and cache doesn't say what it covers.
* `ok`: no live launch has any of these settings.
* `warn`: the installed cache has no `uncovered` (it offers no interface 2), so whether
  its watcher covers these launches isn't known. cache is upgraded first.
* `warn`: `uncovered` answers None, since the watcher isn't reading; cache's own row says
  why.
* `fail`: a live launch with one of these settings has an uncovered session: each launch
  by name or session id, its settings and its folder, `NAMED_MAX` at most. The fix is cache's.
* `ok`: none of these.

`old-code.<session id>` (`old_code_rows`), a `warn`, names a live session the launcher
started that runs Moxi code older than the installed copy and isn't asked to restart only
because its launch doesn't relaunch itself: turns' `session` answer says `code` `old`
with `asks` false, the launch's `recycle_at_limit` isn't `relaunch`, and the launcher's
own test (`selfrecycle.missing`) finds nothing else missing as if it were. It names the
setting, says a fresh launch takes it, and gives the way to restart this one by hand:
exit it, then `moxi launcher resume SESSION_ID`, which keeps the conversation. It reads
turns' live sessions and the launch log, takes no turn and writes nothing. Without turns,
or with a launch log or an endpoint that can't be read, there is no row.
"""

from __future__ import annotations

import json
import os
import plistlib
import queue
import shlex
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Hashable, Iterator, Mapping, Sequence
from concurrent.futures import Future, wait
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from moxi import harnesses as harness_table, modules, proc, units
from moxi import times
from moxi.config import ConfigError
from moxi.doctor import Row
from moxi.store import StoreError

# keep-sorted start
from . import accounts
from . import cachetimers
from . import catalog
from . import firing
from . import handoff_prompt
from . import jobcap
from . import joiner
from . import keepwarm
from . import live
from . import notices
from . import own_key
from . import presets
from . import recycle
from . import rotation
from . import saved_asking
from . import scratch
from . import settings
from . import store
from . import usage_client
# keep-sorted end

MODULE = "launcher"
#: How many flags a row's detail names before it says how many more.
SHOWN = 8
#: How many harness `--help` commands run side by side, at most.
HELPS_AT_ONCE = 8
#: The keep-warm row's name.
KEEP_WARM = "keep-warm.timer"
#: What the keep-warm row adds while it times a launched Codex session.
CODEX_SUBAGENT_LIMIT = ("on Codex's gpt-5.6-sol and gpt-5.6-terra, once a session has "
                        "started a subagent, keep-warm no longer nudges it for its own "
                        "subagent and recycle on expiry no longer clears or compacts it, "
                        "because turns can't list that subagent; open holds and directed "
                        "agents still keep it warm")
#: The clock row's name.
SESSION_CLOCK = "session.clock"
#: How many launches the clock row names before it says how many more.
NAMED_MAX = 5
#: The queue's switch row name, its jobs-put-aside row name and its timer's PATH row name.
QUEUE = "queue"
QUEUE_ASIDE = "queue.put-aside"
QUEUE_PATH = "queue.path"
RELAUNCH_FALLBACK = "relaunch.fallback"
SCRATCH = "scratch"
#: When to stop waiting for the scratch scan, from the start of the rows.
SCRATCH_DEADLINE_S = 8.5
SCRATCH_CODEX_POLICY = "scratch.codex-policy"
#: The restart of cache's watcher, in a row's words: by services where it runs the
#: watcher, which is the command beside them (`RESTART_COMMAND`), else by hand.
RESTART = ("Restart cache's watcher, or without services stop moxi cache watch and start "
           "it again")
RESTART_COMMAND = ("moxi", "services", "restart", "cache/watch")
#: What a row whose fault is the launcher's unreadable settings says to do, beside the
#: command that checks them.
CHECK_SETTINGS = "Check the launcher's settings"
#: What the account rows say to do: the list is a table to write, so there is no command.
ACCOUNTS_LIST = "Add this harness's accounts to the core's accounts list, moxi.accounts"
#: The variable that pins Claude Code's folder, which the account rows name.
PROFILE_ENV = "CLAUDE_CONFIG_DIR"


@dataclass(frozen=True)
class SavedSetting:
    """One saved setting. Settings in the same `group` are fallbacks in their listed
    order; a setting in another group has an independent effect on asking. A value in
    `reads_on` leaves its group open, so the next fallback is read beside it: whether
    that value wins over the fallback isn't confirmed. `harness` names the other harness
    whose file holds the key (`saved_asking.SavedFile.harness`), None for the row's own;
    with `each_file` the key in each of the row's files is a group of its own."""

    key: tuple[str, ...]
    unasked: tuple[object, ...]
    asks: tuple[object, ...]
    put_back: object | None
    group: str = "mode"
    harness: str | None = None
    still_asks: Mapping[str, tuple[object, ...]] | None = None
    effects: Mapping[object, str] | None = None
    reads_on: tuple[object, ...] = ()
    each_file: bool = False


@dataclass(frozen=True)
class SavedAsking:
    """What a harness's saved asking settings were seen to do. `unasked` values let a
    shell command or file write run with no request; `asks` values let none. Settings in
    `before` take precedence over the primary `key`; settings in `after` are fallbacks in
    that key's group or independent groups. `still_asks` are `unasked` primary values
    that let none run on a system (`sys.platform`). `unconfirmed` are systems where the
    primary file's place isn't known."""

    harness: str
    key: tuple[str, ...]
    unasked: tuple[str, ...]
    asks: tuple[str, ...]
    #: The value that has the harness ask again, or None where taking the key out does.
    put_back: str | None
    #: The `[defaults]` rows that do the same to a launch, each with its values.
    launch_rows: Mapping[str, tuple[object, ...]]
    still_asks: Mapping[str, tuple[str, ...]]
    unconfirmed: tuple[str, ...] = ()
    effects: Mapping[object, str] | None = None
    before: tuple[SavedSetting, ...] = ()
    after: tuple[SavedSetting, ...] = ()
    #: The primary key in each of the harness's own files is a group of its own, so a
    #: value that warns in any of them is said.
    each_file: bool = False
    #: Sources (`saved_asking.SOURCES`) whose files the administrator keeps: such a file
    #: is named only when it holds the key or can't be read, and its value is the
    #: administrator's to change.
    administered: tuple[str, ...] = ()


#: The harnesses whose saved setting the doctor reads, in the order of their rows.
SAVED = (
    SavedAsking("claude", ("permissions", "defaultMode"),
                unasked=("acceptEdits", "auto", "bypassPermissions"),
                asks=("default", "dontAsk", "manual", "plan"), put_back="default",
                launch_rows={"permission_mode": ("acceptEdits", "auto",
                                                 "bypassPermissions")},
                still_asks={}, administered=("managed",)),
    SavedAsking("codex", ("sandbox_mode",),
                unasked=("danger-full-access", "workspace-write"), asks=("read-only",),
                put_back=None,
                launch_rows={"sandbox": ("danger-full-access", "workspace-write")},
                still_asks={"win32": ("workspace-write",)},
                before=(SavedSetting(("default_permissions",),
                                     (":danger-full-access", ":workspace"),
                                     (":read-only",), None),),
                after=(SavedSetting(("approvals_reviewer",), ("auto_review",), ("user",),
                                    None, group="reviewer"),)),
    SavedAsking("grok", ("ui", "permission_mode"),
                unasked=("always-approve", "auto", "bypassPermissions"),
                asks=("ask", "default"), put_back="ask",
                launch_rows={"permission_mode": ("auto", "bypassPermissions")},
                still_asks={},
                effects={"auto": "which lets calls run unasked in grok -p and grok "
                                  "agent; auto is already Grok Build's default in a "
                                  "terminal window"},
                after=(SavedSetting(("ui", "yolo"), (True,), (False,), put_back=False,
                                    reads_on=(False,)),
                       SavedSetting(("ui", "approval_mode"), ("always-approve",),
                                    ("ask",), "ask"),
                       SavedSetting(("permissions", "defaultMode"),
                                    ("bypassPermissions",),
                                    (), "default", group="claude", harness="claude",
                                    effects={"bypassPermissions":
                                             "which Grok also reads from Claude Code and "
                                             "which lets a file write run without asking"}))),
    SavedAsking("muse", ("permissions", "default_profile"),
                unasked=(":unrestricted",), asks=(":ask-me", ":auto-review", ":read-only"),
                put_back=":ask-me",
                launch_rows={"disable_approval": (True,),
                             "permission_profile": (":unrestricted",),
                             "session_mode": ("allow-all",)},
                still_asks={}, unconfirmed=("darwin",)),
    # OpenCode 1.19.5 reads the word "ask" as the table {"*": "ask"}: every tool asks.
    SavedAsking("opencode", ("permission",),
                unasked=("allow", {"*": "allow"}, {"external_directory": "allow"}),
                asks=("ask",), put_back="ask", launch_rows={}, still_asks={},
                each_file=True),
)


def _saved_settings(saved: SavedAsking) -> tuple[SavedSetting, ...]:
    primary = SavedSetting(saved.key, saved.unasked, saved.asks, saved.put_back,
                           still_asks=saved.still_asks, effects=saved.effects,
                           each_file=saved.each_file)
    return (*saved.before, primary, *saved.after)


def asking_row(saved: SavedAsking, *, env: Mapping[str, str] | None = None,
               system: str = sys.platform) -> Row:
    """Whether a harness's own saved settings let calls run that it would ask about, as
    `saved_asking.saved_asking` reads them with no project."""
    effective_env = os.environ if env is None else env
    row, name = f"asking.{saved.harness}", harness_table.display_name(saved.harness, env)
    if system in saved.unconfirmed:
        return _unlooked(row, name)
    reading = saved_asking.saved_asking(saved.harness, None, effective_env)
    if not reading.known:
        return _unlooked(row, name)
    settings = _saved_settings(saved)
    claimed: set[str] = set()
    # Each value read: its state, the detail, and for a warning its sentence and words.
    outcomes: list[tuple[str, str, str | None, str | None]] = []
    for setting in settings:
        files = [found for found in reading.files
                 if found.harness == (setting.harness or saved.harness)
                 and not found.rules_only]
        for index, found in enumerate(files):
            group = (f"{setting.group}.{index}" if setting.each_file and index
                     else setting.group)
            if group in claimed or not found.is_there:
                continue
            file = found.file
            if (unread := _unread_in(reading, file, setting.key)) is not None:
                return _unread(row, name, unread.said,
                               problem=unread.problem.format(name=name),
                               fix_words=unread.fix_words)
            key = ".".join(setting.key)
            value = next((held.value for held in reading.values
                          if held.file == file and held.key == key), _ABSENT)
            if value is _ABSENT:
                continue
            if value not in setting.reads_on:
                claimed.add(group)
            holds = f"{file} sets {key} = {json.dumps(value, default=str)}"
            still_asks = () if setting.still_asks is None else setting.still_asks.get(system, ())
            if value in setting.asks or value in still_asks:
                outcomes.append(("ok", holds, None, None))
            elif value in setting.unasked:
                effect = f"which lets calls run that {name} would otherwise ask about"
                if isinstance(value, Hashable):    # a table is matched whole, never a key
                    effect = (setting.effects or {}).get(value, effect)
                put_back = setting.put_back
                # In a table only the rules that allow are named, so the others stay.
                rules = (", ".join(f"{key}.{rule}" for rule in value)
                         if isinstance(value, Mapping) else key)
                change = (f"take {key} out of {file}" if put_back is None
                          else f"set {rules} to {json.dumps(put_back)} in {file}")
                if found.source in saved.administered:
                    problem = (f"A setting your administrator keeps lets {name} run calls "
                               "it would otherwise ask you about")
                    words = f"Ask your administrator to {change}"
                elif setting.harness is not None:
                    other = harness_table.display_name(setting.harness, env)
                    problem = (f"A {other} setting that {name} also reads lets calls run "
                               "that it would otherwise ask you about")
                    words = change[0].upper() + change[1:]
                else:
                    problem = (f"{name}'s saved settings let calls run that it would "
                               "otherwise ask you about")
                    words = change[0].upper() + change[1:]
                outcomes.append(("warn", f"{holds}, {effect}{_launches_too(saved, env)}",
                                 problem, words))
            else:
                outcomes.append(("off", holds, None, None))

    for state in ("warn", "off", "ok"):
        for outcome, detail, problem, words in outcomes:
            if outcome != state:
                continue
            if state == "warn":
                return Row(MODULE, row, "warn", detail, problem=problem, fix_words=words)
            if state == "off":
                return Row(MODULE, row, "off", f"{detail}, a value Moxi has not tried, so "
                                               f"whether {name} still asks is not known")
            return Row(MODULE, row, "ok",
                       f"{detail}, which lets no call run that {name} would otherwise ask about")
    own = [found for found in reading.files if found.harness == saved.harness
           and found.source not in saved.administered and not found.rules_only]
    own_files = list(dict.fromkeys(found.file for found in own))
    found_files = list(dict.fromkeys(found.file for found in own if found.is_there))
    if not own_files:
        return _unread(row, name, "have no place: nothing places the home folder",
                       problem=f"Where {name} keeps its saved settings can't be told, so "
                               "whether it still asks is not known",
                       fix_words=None)
    if not found_files:
        nor = "".join(f", nor {file}" for file in own_files[1:])
        return Row(MODULE, row, "ok",
                   f"{own_files[0]} is not there{nor}, so {name} keeps its own default")
    keys = ", ".join(dict.fromkeys(".".join(setting.key) for setting in settings
                                   if setting.harness is None))
    nor = "".join(f", nor does {file}" for file in found_files[1:])
    return Row(MODULE, row, "ok",
               f"{found_files[0]} sets none of {keys}{nor}, so {name} keeps its own default")


#: No value at a key.
_ABSENT = object()


@dataclass(frozen=True)
class _Unread:
    """Why a saved setting couldn't be read: `said` in the detail's words, the row's
    sentence with `{name}` for the harness, and what to do about it."""

    said: str
    problem: str
    fix_words: str


def _unread_in(reading: saved_asking.SavedReading, file: str,
               key: tuple[str, ...]) -> _Unread | None:
    """Why `key` in `file` couldn't be read, else None: the whole file, or a part of the
    way to the key that isn't a table."""
    for entry in reading.unread:
        if entry.file == file and entry.key is None:
            reason = entry.reason
            if reason.startswith(saved_asking.UNPARSED):
                reason = "do not parse" + reason[len(saved_asking.UNPARSED):]
                return _Unread(f"in {file} {reason}",
                               "A file of {name}'s saved settings does not parse, so "
                               "whether it still asks is not known",
                               f"Correct {file} so that it parses")
            return _Unread(f"in {file} {reason}",
                           "A file of {name}'s saved settings could not be read, so "
                           "whether it still asks is not known",
                           f"See that {file} is a file you can read")
    for entry in reading.unread:
        if entry.file != file or entry.key is None:
            continue
        at = tuple(entry.key.split(".")) if entry.key else ()
        if len(at) < len(key) and key[:len(at)] == at:
            return _Unread(f"in {file} hold something else where the table with "
                           f"{key[len(at)]} belongs",
                           "{name}'s saved settings hold something else where a table "
                           "belongs, so whether it asks is not known",
                           f"Correct {file} so that {key[len(at)]} sits in a table")
    return None


def _unlooked(row: str, name: str) -> Row:
    return Row(MODULE, row, "off", f"{name}'s saved settings were not looked at: where "
                                   "it keeps them on this system is not confirmed")


def _unread(row: str, name: str, said: str, *, problem: str,
            fix_words: str | None) -> Row:
    return Row(MODULE, row, "warn", f"{name}'s saved settings {said}, so whether it "
                                    "still asks is not known",
               problem=problem, fix_words=fix_words)


def _launches_too(saved: SavedAsking, env: Mapping[str, str] | None) -> str:
    """What a warning adds when your launch defaults let calls run unasked too."""
    from moxi.config import ConfigError

    try:
        defaults = presets.read(env=env).defaults
    except (ConfigError, LookupError, OSError):
        return "; your launch defaults could not be read"
    same = [f"{name} = {json.dumps(defaults[name])}"
            for name, values in saved.launch_rows.items()
            if name in defaults and defaults[name] in values]
    return f"; your launch defaults do the same ({', '.join(same)})" if same else ""


def memory_cap_row() -> Row:
    name = "memory cap"
    try:
        reserve_mib = proc.cap_policy().reserve_mib
        suggestion = proc.suggested_cap()
        figures = jobcap.figures(jobcap.SESSION)
    except (ConfigError, OSError, ValueError) as exc:
        return Row(MODULE, name, "warn", f"Session memory limits could not be checked. {exc}",
                   problem="Session memory limits could not be checked")
    gate = (" With the queue's memory gate on, each session also holds the part of its "
            "limit it doesn't use, and queue jobs may wait for it." if reserve_mib > 0 else "")
    if suggestion.max_mib is None:
        return Row(MODULE, name, "off",
                   f"No session memory limit can be made here ({suggestion.why}).{gate}")
    suggested_words = (f"For this computer: {suggestion.max_mib} MiB, "
                       f"and {suggestion.swap_max_mib} MiB of swap.{gate}")
    if figures.on and figures.max_mib:
        return Row(MODULE, name, "ok",
                   f"Sessions have a configured memory limit of {figures.max_mib} MiB and "
                   f"{figures.swap_mib} MiB of swap. {suggested_words}")
    return Row(MODULE, name, "off", f"Sessions have no memory limit. {suggested_words}",
               fix_words=f"Turn it on with `moxi config set {MODULE} {figures.max_key} "
                         f"{suggestion.max_mib}`, then `moxi config set {MODULE} "
                         f"{figures.swap_key} {suggestion.swap_max_mib}`")


def rows(read: catalog.Reader | None = None) -> Iterator[Row]:
    """Every row the launcher adds to `moxi doctor`. The scratch scan runs beside the
    harnesses' help reads. `read` stands in for running the harness in tests."""
    deadline = time.monotonic() + SCRATCH_DEADLINE_S
    scan = Future()

    def read_scratch() -> None:
        try:
            scan.set_result(scratch_row())
        except BaseException as exc:  # the row reader raises the worker's error
            scan.set_exception(exc)

    threading.Thread(target=read_scratch, daemon=True, name="launcher-doctor scratch").start()
    helps = _helps_ahead(catalog.HARNESSES, read=read)
    for harness in catalog.HARNESSES:
        yield from catalog_rows(catalog.diff(harness, read=helps[harness]))
    for saved in SAVED:
        yield asking_row(saved)
    yield queue_row()
    if (aside_row := queue_aside_row()) is not None:
        yield aside_row
    yield queue_path_row()
    if (memory_row := memory_warning_row()) is not None:
        yield memory_row
    yield relaunch_fallback_row()
    yield memory_cap_row()
    scratch_ready = scan.done()
    if scratch_ready:
        yield scan.result()
    if (policy_row := scratch_policy_row()) is not None:
        yield policy_row
    yield usage_store_row()
    yield from account_conflict_rows()
    if (service_row := account_service_row()) is not None:
        yield service_row
    if (pass_env_row := account_pass_env_row()) is not None:
        yield pass_env_row
    if (key_row := own_key_row()) is not None:
        yield key_row
    cache = joiner.cache_api()
    if cache is not None:
        yield keep_warm_row(cache)
        if (clock_row := session_clock_row(cache_api_2())) is not None:
            yield clock_row
    yield from child_rows()
    yield from old_code_rows()
    if not scratch_ready:
        done, _ = wait([scan], timeout=max(0.0, deadline - time.monotonic()))
        if done:
            yield scan.result()
        else:
            yield Row(
                MODULE, SCRATCH, "warn", "the scratch scan had not finished when the "
                "doctor stopped waiting",
                problem="The scratch scan had not finished when the doctor stopped waiting",
                fix_words="Try the launcher checks again",
                fix_command=["moxi", "doctor", MODULE])


def _helps_ahead(harnesses: Sequence[str], *,
                 read: catalog.Reader | None = None) -> dict[str, catalog.Reader]:
    """A reader for `catalog.diff` for each of `harnesses`, over commands already running:
    every `--help` and `--version` the diffs ask for, started now, no more than
    `HELPS_AT_ONCE` or the machine's processors at once. A reader waits for its command
    and gives its output or raises what it raised, as `read` does (`diff`'s own by
    default). The threads are daemons: a harness that hangs holds back nobody who has
    stopped waiting."""
    wanted: queue.SimpleQueue = queue.SimpleQueue()
    readers: dict[str, catalog.Reader] = {}
    count = 0
    for harness in harnesses:
        found = catalog.load(harness)
        run = read or partial(catalog._run_help, remove=found.env_remove)
        answers: dict[tuple[str, ...], Future] = {}
        for help_ in found.helps:
            for argv in (tuple(help_.command), (help_.command[0], "--version")):
                if argv not in answers:
                    answers[argv] = Future()
                    wanted.put((run, argv, answers[argv]))
                    count += 1
        readers[harness] = partial(_answered, answers)

    def work() -> None:
        while True:
            try:
                run, argv, answer = wanted.get_nowait()
            except queue.Empty:
                return
            try:
                answer.set_result(run(list(argv)))
            except BaseException as exc:  # noqa: BLE001 -- raised again where it is read
                answer.set_exception(exc)

    for number in range(min(count, HELPS_AT_ONCE, os.cpu_count() or 1)):
        threading.Thread(target=work, daemon=True,
                         name=f"launcher-doctor-help-{number}").start()
    return readers


def _answered(answers: Mapping[tuple[str, ...], Future], argv: Sequence[str]) -> str | None:
    return answers[tuple(argv)].result()


def old_code_rows(*, turns: Any | None = None) -> Iterator[Row]:
    """A `warn` row for each live session the launcher started that runs old Moxi code and
    isn't asked to restart only because its launch doesn't relaunch itself. `turns` stands
    in for turns' API (`first.turns_api`); nothing without it, and nothing when turns or
    the launch log can't be read."""
    from . import first

    api = turns if turns is not None else first.turns_api(quiet=True)
    if api is None:
        return
    try:
        found = api.sessions()
    except Exception:  # noqa: BLE001  (endpoints that can't be read: no row)
        return
    named: list[Row] = []
    try:
        with store.reading() as conn:
            if conn is not None:
                for session in found:
                    if (row := _old_code_row(conn, session)) is not None:
                        named.append(row)
    except (StoreError, sqlite3.Error, OSError):
        return
    finally:
        for session in found:
            try:
                session.close()
            except Exception:  # noqa: BLE001  (a session that won't close is left)
                pass
    yield from named


def _old_code_row(conn: sqlite3.Connection, session: Any) -> Row | None:
    """The `old-code` row of one live turns session, or None."""
    from . import queue_store, selfrecycle

    try:
        info = session.info
    except Exception:  # noqa: BLE001  (an endpoint that can't be read: no row)
        return None
    code = info.get("code") if isinstance(info, Mapping) else None
    sid = info.get("session_id") if isinstance(info, Mapping) else None
    if (not isinstance(code, Mapping) or code.get("state") != "old"
            or code.get("asks") is True or not isinstance(sid, str) or not sid):
        return None
    row = store.resolve(conn, sid)
    if row is None or row.values.get(selfrecycle.RECYCLE_AT_LIMIT) == selfrecycle.RELAUNCH:
        return None
    values = {**row.values, selfrecycle.RECYCLE_AT_LIMIT: selfrecycle.RELAUNCH}
    if selfrecycle.missing(harness=row.harness, target=row.target,
                           in_slot=row.target == "slot" and bool(row.slot), cwd=row.cwd,
                           values=values, source=None) is not None:
        return None
    since = code.get("since")
    when = (times.moment(since) if isinstance(since, (int, float))
            and not isinstance(since, bool) else "an unknown time")
    packages = code.get("packages")
    names = [name for name in packages if isinstance(name, str)] \
        if isinstance(packages, list) else []
    changed = f" ({' and '.join(names)} changed)" if names else ""
    who = f"{row.identity} (session {sid})" if row.identity else f"session {sid}"
    # A queue run or a child session leaves a default relaunch out, so the row names
    # that session's own preset. Any other session can take the default.
    own = (bool(row.child_of or row.child)
           or queue_store.of_request(conn, row.request_id) is not None)
    where = "in its preset" if own else "in its preset or in [defaults]"
    return Row(MODULE, f"old-code.{sid}", "warn",
               f"{who} runs Moxi from before the update at {when}{changed}, and isn't "
               "asked to restart because its launch doesn't relaunch itself: set "
               f'recycle_at_limit = "relaunch" {where}, which a '
               "fresh launch takes",
               problem="A session runs Moxi code from before an update, and nothing "
                       "restarts it",
               fix_words=f"Exit the session, then run moxi launcher resume {sid}, which "
                         "keeps the conversation")


def scratch_row(*, env: Mapping[str, str] | None = None,
                now: float | None = None) -> Row:
    """Whether any removable scratch folder has waited over a day or any owner-gone
    folder sits under the scratch root."""
    from moxi.config import ConfigError

    try:
        found = scratch.inspect(env=env, now=now)
    except ConfigError as exc:
        return Row(MODULE, SCRATCH, "warn",
                   f"the launcher's config can't be read, so the scratch sweep can't "
                   f"read its settings: {exc}",
                   problem="The launcher's settings can't be read, so the scratch sweep "
                           "can't tell what to remove",
                   fix_words=CHECK_SETTINGS,
                   fix_command=["moxi", "config", MODULE, "check"])
    except scratch.ScratchError as exc:
        return Row(MODULE, SCRATCH, "warn", exc.problem,
                   problem="The scratch folders could not be looked at, so what waits to "
                           "be removed isn't known",
                   fix_words="Check the launcher's cache and state files, then run the "
                             "launcher checks again")
    if found.store_error:
        if found.entries:
            count = len(found.entries)
            word = "folder" if count == 1 else "folders"
            detail = f"{count} scratch {word} could not be checked: {found.store_error}"
        else:
            detail = f"scratch folders could not be checked: {found.store_error}"
        return Row(MODULE, SCRATCH, "warn", detail,
                   problem="Scratch folders could not be checked, so what waits to be "
                           "removed isn't known")
    overdue = found.overdue
    gone = found.owner_gone_entries
    unfinished = found.unfinished_trash
    if overdue or gone or unfinished:
        parts = []
        if overdue:
            names = ", ".join(e.name for e in overdue[:SHOWN])
            more = len(overdue) - SHOWN
            if more > 0:
                names += f" and {more} more"
            word = "folder" if len(overdue) == 1 else "folders"
            parts.append(f"{len(overdue)} removable scratch {word} waiting over a day: "
                         f"{names}")
        if gone:
            names = ", ".join(e.name for e in gone)
            word = "folder" if len(gone) == 1 else "folders"
            parts.append(f"{len(gone)} owner gone scratch {word}: {names}")
        if unfinished:
            names = ", ".join(e.name for e in unfinished[:SHOWN])
            more = len(unfinished) - SHOWN
            if more > 0:
                names += f" and {more} more"
            word = "folder" if len(unfinished) == 1 else "folders"
            parts.append(f"{len(unfinished)} unfinished trash {word}: {names}")
        if not found.enabled:
            parts.append("scratch.enabled is off")
        faults = []
        if overdue:
            faults.append("a scratch folder that could be removed has waited over a day"
                          if len(overdue) == 1 else
                          "scratch folders that could be removed have waited over a day")
        if gone:
            faults.append("a scratch folder is left whose owner is gone"
                          if len(gone) == 1 else
                          "scratch folders are left whose owner is gone")
        if unfinished:
            faults.append("a scratch folder is only half removed" if len(unfinished) == 1
                          else "scratch folders are only half removed")
        problem = (faults[0] if len(faults) == 1 else
                   "scratch folders wait to be removed, for more than one reason")
        problem = problem[0].upper() + problem[1:]
        if gone:
            return Row(MODULE, SCRATCH, "warn", "; ".join(parts), problem=problem,
                       fix_words="Remove what is due and the folders whose owner is gone, "
                                 "and finish what is half removed",
                       fix_command=["moxi", MODULE, "scratch", "remove", "--owner-gone"])
        return Row(MODULE, SCRATCH, "warn", "; ".join(parts), problem=problem,
                   fix_words="Remove what is due and finish what is half removed",
                   fix_command=["moxi", MODULE, "scratch", "remove"])
    if not found.enabled:
        return Row(MODULE, SCRATCH, "off",
                   "the scratch sweep timer is off (scratch.enabled); no folders waiting")
    return Row(MODULE, SCRATCH, "ok", "no scratch folder waiting over a day or owner gone")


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
                   problem="The run queue last found usage's store in another folder "
                           "than usage uses here",
                   fix_words="Remove MOXI_USAGE_STATE_HOME from the launcher's service "
                             "environment and from the relaunch pass lists")
    return Row(MODULE, "usage.store", "ok", f"usage and the queue resolve {current}")


def account_conflict_rows(*, env: Mapping[str, str] | None = None) -> Iterator[Row]:
    """Pins that still use pre-list resolution, especially disagreeing pairs."""
    try:
        found = presets.read(env=env)
    except Exception:  # noqa: BLE001 -- the presets doctor/check names the unreadable file
        return
    base = str(found.defaults.get("harness") or catalog.launcher()["harness"].default)
    defaults_harness = base
    if not accounts.configured(defaults_harness, env):
        default_pair = accounts.raw_conflict(found.defaults, defaults_harness, env)
        if default_pair is not None:
            yield Row(
                MODULE, "account.defaults", "warn",
                f"defaults: {default_pair[0]}; account keeps this resolution until the "
                "core accounts list is configured",
                problem="The launch defaults pin an account and a profile folder that "
                        "name different accounts",
                fix_words=f"{ACCOUNTS_LIST}, then make the two pins name the same account")
        elif found.defaults.get(accounts.ACCOUNT):
            yield Row(
                MODULE, "account.defaults", "warn",
                f"defaults: account {found.defaults[accounts.ACCOUNT]} still resolves "
                "through usage until the core accounts list is configured",
                problem="The launch defaults name an account still looked up through "
                        "usage, not the core's accounts list",
                fix_words=ACCOUNTS_LIST)
        elif found.defaults.get("profile_dir"):
            pin = accounts.pin_id(found.defaults, defaults_harness, env)
            yield Row(
                MODULE, "account.defaults", "warn",
                f"defaults: profile_dir resolves to account {pin}; it keeps today's "
                "profile selection until the core accounts list is configured",
                problem="The launch defaults pick an account by profile folder, and "
                        "the core's accounts list isn't set up yet",
                fix_words=ACCOUNTS_LIST)
    for preset in found.all():
        harness = str(preset.harness or base)
        if accounts.configured(harness, env):
            continue
        effective = {**found.defaults, **preset.values}
        pair = accounts.raw_conflict(effective, harness, env)
        pin = accounts.pin_id(effective, harness, env)
        names_account = accounts.ACCOUNT in preset.values
        names_profile = "profile_dir" in preset.values
        if not (names_account or names_profile):
            continue
        words = ACCOUNTS_LIST
        if pair is not None:
            detail = (f"{preset.where}: {pair[0]}; account keeps this resolution until "
                      "the core accounts list is configured")
            problem = ("A preset pins an account and a profile folder that name "
                       "different accounts")
            words = f"{ACCOUNTS_LIST}, then make the two pins name the same account"
        elif names_account:
            detail = (f"{preset.where}: account {pin} still resolves through usage until "
                      "the core accounts list is configured")
            problem = ("A preset names an account still looked up through usage, not "
                       "the core's accounts list")
        else:
            detail = (f"{preset.where}: profile_dir resolves to account {pin}; it keeps "
                      "today's profile selection until the core accounts list is "
                      "configured")
            problem = ("A preset picks an account by profile folder, and the core's "
                       "accounts list isn't set up yet")
        yield Row(MODULE, f"account.{preset.where}", "warn", detail, problem=problem,
                  fix_words=words)
    for item in rotation.entries(found):
        if not item.usage_account or accounts.configured(item.harness, env):
            continue
        held = None
        if item.preset:
            kind, _, name = item.preset.partition(".")
            held = found.table(kind).get(name) if kind in presets.KINDS else None
        pin = (accounts.pin_id({**found.defaults, **held.values}, item.harness, env)
               if held is not None else None)
        fix_words = ACCOUNTS_LIST
        if pin is not None and pin != item.usage_account:
            words = (f"rotation.{item.name} usage_account names {item.usage_account}, but "
                     f"preset {item.preset} pins {pin}; the preset keeps today's launch "
                     "resolution until the core accounts list is configured")
            problem = ("A queue rotation entry names one account and its preset pins "
                       "another")
            fix_words = f"{ACCOUNTS_LIST}, then make the entry and its preset agree"
        elif pin is not None:
            words = (f"rotation.{item.name} usage_account and preset {item.preset} both "
                     f"name {pin}; it still resolves through usage until the core "
                     "accounts list is configured")
            problem = ("A queue rotation entry's account is still looked up through "
                       "usage, not the core's accounts list")
        else:
            words = (f"rotation.{item.name} usage_account {item.usage_account} still "
                     "resolves through usage until the core accounts list is configured")
            problem = ("A queue rotation entry's account is still looked up through "
                       "usage, not the core's accounts list")
        yield Row(MODULE, f"account.rotation.{item.name}", "warn", words, problem=problem,
                  fix_words=fix_words)


def _service_profile_dirs() -> list[tuple[str, str]]:
    """Launcher or queue services whose own environment pins Claude's folder.

    systemd reads the service's effective environment from the user manager;
    launchd reads the `EnvironmentVariables` of the unit's plist, the file
    `moxi.units` writes for it. Task Scheduler tasks carry no service
    environment at all: a task's XML holds only its action's command,
    arguments and working directory, and its writer passes a unit's
    variables only as the gate's `--home` argument, so this says nothing
    on that backend.
    """
    backend = units.backend()
    if backend == "systemd":
        return _systemd_profile_dirs()
    if backend == "launchd":
        return _launchd_profile_dirs()
    return []


def _systemd_profile_dirs() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for unit in units.ids(MODULE, "queue", "timer"):
        if not unit.endswith(".service"):
            continue
        try:
            ran = subprocess.run(
                ["systemctl", "--user", "show", unit, "--property=Environment", "--value"],
                capture_output=True, text=True, timeout=5, check=False)
        except (OSError, subprocess.SubprocessError):
            continue
        if ran.returncode != 0:
            continue
        for word in shlex.split(ran.stdout):
            name, equal, value = word.partition("=")
            if equal and name == "CLAUDE_CONFIG_DIR" and value:
                found.append((unit, value))
    return found


def _launchd_profile_dirs() -> list[tuple[str, str]]:
    # launchd's unit files are the plists in ~/Library/LaunchAgents, one per
    # label `moxi.units` gives in `units.ids`.
    agents = Path(os.path.expanduser("~")) / "Library" / "LaunchAgents"
    found: list[tuple[str, str]] = []
    for label in units.ids(MODULE, "queue", "timer"):
        try:
            body = plistlib.loads((agents / f"{label}.plist").read_bytes())
        except (OSError, ValueError):
            continue
        if not isinstance(body, dict):
            continue
        variables = body.get("EnvironmentVariables")
        if not isinstance(variables, dict):
            continue
        value = variables.get("CLAUDE_CONFIG_DIR")
        if isinstance(value, str) and value:
            found.append((str(body.get("Label") or label), value))
    return found


def account_pass_env_row() -> Row | None:
    """Warn when a relaunch pass list names a harness home variable, which the
    recorded account's environment is applied after, so it is removable."""
    from moxi.config import ConfigError

    try:
        current = settings.current()
    except (ConfigError, OSError):
        return None
    found = [key for key in ("relaunch.pass_env", "relaunch.director_pass_env")
             if PROFILE_ENV in current[key]]
    if not found:
        return None
    detail = (f"{', '.join(found)} lists CLAUDE_CONFIG_DIR; a relaunch, repair or "
              "resume applies its row's recorded account after the pass list, so "
              "the entry does not change the account")
    also = (f", then from {found[1]} the same way" if len(found) > 1 else "")
    return Row(MODULE, "account.relaunch-pass-env", "warn", detail,
               problem="A relaunch pass list names Claude Code's folder variable, which "
                       "does not change a relaunch's account",
               fix_words=f"Take {PROFILE_ENV} out of {found[0]}{also}",
               fix_command=["moxi", "config", "set", MODULE, found[0], "--remove",
                            PROFILE_ENV])


def account_service_row() -> Row | None:
    """Warn when a launcher service would hand every launch one inherited profile."""
    found = _service_profile_dirs()
    if not found:
        return None
    detail = "; ".join(f"{name} carries CLAUDE_CONFIG_DIR={value}" for name, value in found)
    return Row(MODULE, "account.service-env", "warn", detail,
               problem="A launcher service sets Claude Code's folder, so every launch it "
                       "starts would use one profile",
               fix_words=f"Remove {PROFILE_ENV} from that service's environment, then "
                         "install the launcher again or restart the service")


def scratch_policy_row(env: Mapping[str, str] | None = None) -> Row | None:
    """Warn while Codex's settings set an include-only shell environment policy, which
    drops `MOXI_LAUNCHER_SCRATCH` from every Codex tool shell: the user's `config.toml`,
    and each profile in the Codex home layered on it as `--profile` does; or while one of
    those files can't be read, so it can't be told. None when none sets one. A project's
    own `.codex/config.toml` is read per launch, and its launch warns of it."""
    from .compose import codex as codex_compose

    env = os.environ if env is None else env
    found: list[str] = []
    problems: dict[str, None] = {}
    base_from: tuple[str, ...] = ()
    for profile in (None, *codex_compose.profiles(env)):
        read = codex_compose.user_config(env, profile=profile)
        problems.update(dict.fromkeys((read.problem or "").split("; ")))
        if read.include_only is None or (profile is not None
                                         and read.include_from == base_from):
            continue
        where = ", ".join(read.include_from) or read.path
        if profile is None:
            base_from = read.include_from
            found.append(f"{where} sets {read.include_only}")
        else:
            found.append(f"profile {profile} ({where}) sets {read.include_only}")
    problems.pop("", None)
    if not found and not problems:
        return None
    said = [f"{'; '.join(found)} in Codex's {codex_compose.SHELL_POLICY}, so a Codex "
            f"session's tool shells don't get {scratch.SCRATCH_ENV}, its scratch folder; "
            "the launcher leaves the policy as it is"] if found else []
    if problems:
        said.append(f"whether Codex's {codex_compose.SHELL_POLICY} lets "
                    f"{scratch.SCRATCH_ENV} into its tool shells can't be told: "
                    f"{'; '.join(problems)}")
    include = f"include {scratch.SCRATCH_ENV} in that policy"
    if found and problems:
        return Row(MODULE, SCRATCH_CODEX_POLICY, "warn", "; ".join(said),
                   problem="Codex's tool shells don't get their scratch folder, and a "
                           "Codex settings file can't be read",
                   fix_words=f"To let them have it, {include}, and correct the file "
                             "that can't be read")
    if found:
        return Row(MODULE, SCRATCH_CODEX_POLICY, "warn", "; ".join(said),
                   problem="Codex's shell environment policy keeps a session's scratch "
                           "folder from its tool shells",
                   fix_words=f"To let them have it, {include}")
    return Row(MODULE, SCRATCH_CODEX_POLICY, "warn", "; ".join(said),
               problem="A Codex settings file can't be read, so whether its tool shells "
                       "get their scratch folder isn't known",
               fix_words="Correct the file that can't be read")


def own_key_row(env: Mapping[str, str] | None = None) -> Row | None:
    """Who pays for Muse runs, while `muse.use_api_key` is on or a Meta API key is set
    here; None with neither. It never shows the key."""
    from moxi.config import ConfigError

    try:
        is_on = bool(settings.current()[own_key.SETTING])
    except (ConfigError, OSError):
        return None
    is_set = own_key.has_key(os.environ if env is None else env)
    if is_on:
        where = "is set here" if is_set else "is not set here"
        return Row(MODULE, "muse.api-key", "ok",
                   f"{own_key.SETTING} is on: a Muse run bills your Meta API key when "
                   f"{own_key.KEY_NAME} is set where it is launched, even with Muse signed "
                   f"in to an account, and the account otherwise; {own_key.KEY_NAME} {where}")
    if is_set:
        return Row(MODULE, "muse.api-key", "warn",
                   f"{own_key.KEY_NAME} is set, but the launcher takes it out of every Muse "
                   "launch, so Muse must be signed in to an account",
                   problem="A Meta API key is set here, but Muse launches don't get it "
                           "and use the signed-in account",
                   fix_words="Only if Muse runs should bill the key, turn that on",
                   fix_command=["moxi", "config", "set", MODULE, own_key.SETTING, "true"])
    return None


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
                  problem="A child session still runs though the session that started it "
                          "has ended",
                  fix_words="End the child session",
                  fix_command=["moxi", MODULE, "end-child", child.request_id])


def catalog_rows(diff: catalog.Diff) -> Iterator[Row]:
    """The catalog verdict and any table warning for one harness."""
    yield catalog_row(diff)
    facts = harness_table.known().get(diff.harness)
    if facts is None or not (facts.programs or facts.tool_marks):
        detail = (f"catalog {diff.harness} has no harnesses row naming its programs, so "
                  "the agent test can't tell its shells from yours; add one: moxi config "
                  f"set moxi harnesses --add '{{name = \"{diff.harness}\", programs = "
                  "[...]}'")
        yield Row(MODULE, f"catalog.{diff.harness}.table", "warn", detail,
                  problem="No harnesses row names this harness's programs, so its "
                          "shells can't be told from yours",
                  fix_words="Add a row that names its programs: moxi config set moxi "
                            f"harnesses --add '{{name = \"{diff.harness}\", programs = "
                            "[...]}'")


def catalog_row(diff: catalog.Diff) -> Row:
    """The doctor row of one harness's `--help` diff."""
    name = f"catalog.{diff.harness}"
    if diff.missing:
        command = catalog.load(diff.harness).command or diff.harness
        return Row(MODULE, name, "off", f"{command} is not on PATH")
    return _catalog_diff_row(diff)


def _catalog_diff_row(diff: catalog.Diff) -> Row:
    """One installed harness's catalog/help result."""
    name = f"catalog.{diff.harness}"
    # A help that could not be read doesn't hide a flag removed from one that could.
    errors = [h.error for h in diff.helps if h.error]
    removed = [f"{h.command} no longer lists {_flags(h.removed)}"
               for h in diff.helps if h.removed and not h.error]
    who = harness_table.display_name(diff.harness)
    if removed:
        return Row(MODULE, name, "fail", "; ".join(removed + errors) + _version(diff),
                   problem=f"{who} no longer has a flag the launcher sets, so a launch "
                           "that sets it would be refused",
                   fix_words="Update moxi-launcher, or install the harness version its "
                             "catalog was checked against")
    if errors:
        return Row(MODULE, name, "warn", "; ".join(errors),
                   problem=f"{who}'s help could not be read, so its flags were not "
                           "checked against the launcher's catalog")
    said = []
    faults: dict[str, None] = {}
    for h in diff.helps:
        if h.added:
            said.append(f"{h.command} lists flags the catalog does not know: "
                        f"{_flags(h.added)}")
            faults[f"{who} has flags the launcher's catalog does not know yet"] = None
        if h.gone:
            said.append(f"{h.command} no longer lists {_flags(h.gone)}")
            faults[f"{who} no longer has a flag the launcher's catalog lists, one no "
                   "launch sets"] = None
        if h.mismatched:
            said.append(f"{h.command} shows another value shape for "
                        f"{_flags(h.mismatched)} than the catalog holds")
            faults[f"{who} takes another kind of value for a flag than the launcher's "
                   "catalog holds"] = None
    if said:
        problem = (next(iter(faults)) if len(faults) == 1 else
                   f"{who}'s flags differ from the launcher's catalog in more than one "
                   "way")
        if any(h.added for h in diff.helps):
            fix_words = ("Nothing to do now: an unknown flag "
                         + ("needs --off-posture" if catalog.passes_on(diff.harness)
                            else "is refused"))
        else:
            fix_words = "Nothing to do now"
        return Row(MODULE, name, "warn", "; ".join(said) + _version(diff),
                   problem=problem,
                   fix_words=fix_words)
    helps = " and ".join(h.command for h in diff.helps)
    return Row(MODULE, name, "ok", f"the catalog matches {helps}{_version(diff)}")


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


def memory_warning_row() -> Row | None:
    """Check delivery for the enabled memory warning."""
    from moxi.config import ConfigError

    from . import watch

    try:
        current = settings.unchecked()
    except (ConfigError, OSError) as exc:
        return Row(MODULE, "memory.warning", "warn", f"can't read memory warning settings: {exc}",
                   problem="The launcher can't read the memory warning settings",
                   fix_words="Check the launcher configuration",
                   fix_command=["moxi", "config", "launcher", "check"])
    if not current["memory_warning.enabled"]:
        return None
    if watch.comms_of() is None:
        return Row(MODULE, "memory.warning", "warn",
                   "comms is unavailable. The timer saves its readings and shortage updates for "
                   "moxi launcher memory, and nobody will hear a warning.",
                   problem="Nobody will hear memory warnings because comms is unavailable",
                   fix_words="Install or update comms", fix_command=["moxi", "install", "comms"])
    return Row(MODULE, "memory.warning", "ok", "memory warnings are enabled and comms is available")


def queue_row() -> Row:
    """Whether the run queue is on, whether its newest ticks fail, and who the watch tells
    when it stops."""
    from moxi.config import ConfigError

    from . import settings, watch

    try:
        current = settings.current()
    except (ConfigError, OSError) as exc:
        return Row(MODULE, QUEUE, "warn", f"the launcher's config can't be read, so the "
                   f"queue's timer runs nothing: {exc}",
                   problem="The launcher's settings can't be read, so the run queue's "
                           "timer runs nothing",
                   fix_words=CHECK_SETTINGS,
                   fix_command=["moxi", "config", MODULE, "check"])
    if current["queue.enabled"] is not True:
        return Row(MODULE, QUEUE, "off", "the run queue is off (queue.enabled)")
    heard = _queue_hears(watch.settings_of(current))
    hears = heard.said
    failed = _failed_ticks()
    if failed is not None:
        count, failed_words = failed
        problem = ("The run queue's last tick failed" if count == 1 else
                   "The run queue's newest ticks failed, one after another")
        if heard.problem is not None:
            problem += ", and nobody is told if the queue stops"
        return Row(MODULE, QUEUE, "warn", f"on; {failed_words}; {hears}", problem=problem,
                   fix_words=heard.fix_words, fix_command=heard.fix_command)
    if heard.problem is not None:
        return Row(MODULE, QUEUE, "warn", f"on; {hears}", problem=heard.problem,
                   fix_words=heard.fix_words, fix_command=heard.fix_command)
    return Row(MODULE, QUEUE, "ok", f"on; {hears}")


def _failed_ticks() -> tuple[int, str] | None:
    """How many of the queue's newest ticks fail in a row and the words for them, from the
    first, by the run lines or the tick's stamp; None when the newest got through or
    neither can be read."""
    from . import tick_stamp, watch

    try:
        lines = units.last_runs(MODULE, "queue", watch.RUN_LINES)
    except Exception:  # noqa: BLE001 -- unread lines leave the stamp
        lines = []
    try:
        stamp = tick_stamp.read_stamp()
    except Exception:  # noqa: BLE001 -- an unread stamp leaves the lines
        stamp = None
    found = watch.failed_ticks(lines, stamp)
    if found is None:
        return None
    count = found["count"]
    ticks = "tick" if count == 1 else f"{count} ticks in a row"
    began = watch.epoch(found["since"])
    began_words = f" since {times.near(began)}" if began is not None else ""
    if found["step"] is None:
        return count, f"the last {ticks} failed ({found['words']}){began_words}"
    words = f": {found['words']}" if found["words"] else ""
    launched = (f"; they still launched {found['launched']} job(s)"
                if found["launched"] > 0 else "")
    return (count,
            f"the last {ticks} failed at {found['step']}{words}{began_words}{launched}")


@dataclass(frozen=True)
class _Hears:
    """Who the watch tells when the queue stops, in the detail's words (`said`), and when
    that is nobody the row's sentence and its fix in parts (each None otherwise)."""

    said: str
    problem: str | None = None
    fix_words: str | None = None
    fix_command: list[str] | None = None


def _queue_hears(current: Any) -> _Hears:
    from . import watch

    if not current.queue_stop:
        return _Hears("nobody is told if it stops (watch.queue_stop is off)",
                      "Nobody is told if the run queue stops, because that notice is "
                      "switched off",
                      "Turn the notice of a stopped queue back on",
                      ["moxi", "config", "set", MODULE, "watch.queue_stop", "true"])
    comms = watch.comms_of()
    if comms is None:
        return _Hears("comms isn't installed, so a stop shows only here and in the "
                      "queue's run lines")
    owner = watch.owner_named(comms) is not False
    names = [*(["the queue owner"] if owner else []), *current.queue_stop_to]
    if names:
        return _Hears(f"the watch tells {', '.join(names)} if it stops")
    leads = watch.stop_leads()
    if leads:
        return _Hears("no queue owner is named, so the watch tells the leads of the jobs "
                      f"that wait or run ({', '.join(leads)}) if it stops")
    return _Hears("nobody is named to hear if it stops: set policy.queue_owner (comms) or "
                  "watch.queue_stop_to",
                  "Nobody is named to hear if the run queue stops",
                  "Name the queue's owner with moxi config set comms policy.queue_owner "
                  "NAME, or add a name to the launcher's watch.queue_stop_to")


def queue_aside_row(env: Mapping[str, str] | None = None) -> Row | None:
    """A `warn` while the tick has put a job aside, with each job's id, its words and the
    command that brings it back; None while none is."""
    from . import queue_store

    try:
        with store.reading(env=env) as conn:
            held = [] if conn is None else queue_store.jobs(conn, ("held",))
    except (StoreError, sqlite3.Error, OSError) as exc:
        return Row(MODULE, QUEUE_ASIDE, "warn",
                   f"the launch log can't be read, so jobs put aside can't be listed: {exc}",
                   problem="The launch log can't be read, so jobs the queue put aside "
                           "can't be listed")
    prefix = f"{queue_store.PUT_ASIDE}: "
    aside = [job for job in held if (job.reason or "").startswith(prefix)]
    if not aside:
        return None
    each = "; ".join(f"{job.job_id} ({(job.reason or '')[len(prefix):]})" for job in aside)
    jobs = "a job is" if len(aside) == 1 else f"{len(aside)} jobs are"
    release = ["moxi", MODULE, "queue", "release", aside[0].job_id]
    if len(aside) == 1:
        return Row(MODULE, QUEUE_ASIDE, "warn",
                   f"{jobs} put aside after faulting three ticks in a row: {each}",
                   problem="The queue put a job aside after it faulted three ticks in a "
                           "row, and it won't run until released",
                   fix_words="Release the job so the queue tries it again",
                   fix_command=release)
    return Row(MODULE, QUEUE_ASIDE, "warn",
               f"{jobs} put aside after faulting three ticks in a row: {each}",
               problem="The queue put jobs aside after each faulted three ticks in a row, "
                       "and they won't run until released",
               fix_words="Release the first job so the queue tries it again, then each "
                         "other one the same way with its own id",
               fix_command=release)


def relaunch_fallback_row() -> Row:
    """Whether a failed live launch has an awake agent recipient besides itself."""
    from moxi.config import ConfigError

    from . import settings

    try:
        current = settings.current()
    except (ConfigError, OSError) as exc:
        return Row(MODULE, RELAUNCH_FALLBACK, "warn",
                   f"the launcher's config can't be read: {exc}",
                   problem="The launcher's settings can't be read, so who hears of a "
                           "failed relaunch isn't known",
                   fix_words=CHECK_SETTINGS,
                   fix_command=["moxi", "config", MODULE, "check"])
    fallback = str(current[RELAUNCH_FALLBACK] or "").strip()
    if fallback:
        return Row(MODULE, RELAUNCH_FALLBACK, "ok",
                   f"failed relaunch notices can fall back to {fallback}")
    comms = None
    if modules.available("comms"):
        found = modules.load("comms", interface=4)
        comms = found.api if found.ok else None
    try:
        with store.reading() as conn:
            rows = [] if conn is None else live.live(conn)
    except (StoreError, sqlite3.Error, OSError):
        rows = []
    for launch in rows:
        if not launch.identity:
            continue
        names = notices.directors(launch)
        if comms is not None:
            names = notices.recipients(
                comms, names, notices.policy_directors(launch, comms))
            names = notices.without_identity(
                comms, names, launch.identity or "", launch.scope)
        else:
            own = f"{launch.identity}@{launch.scope}" if launch.scope else launch.identity
            names = [name for name in names if name not in (launch.identity, own)]
        if not names:
            return Row(MODULE, RELAUNCH_FALLBACK, "warn",
                       f"a failed relaunch of {launch.identity} reaches only the operator's mail; "
                       "set relaunch.fallback",
                       problem="A failed relaunch of a live session would reach no "
                               "awake agent, only the operator's mail",
                       fix_words="Name an agent to tell instead: moxi config set launcher "
                                 "relaunch.fallback NAME")
    return Row(MODULE, RELAUNCH_FALLBACK, "ok",
               "every live launch has an awake agent recipient besides itself")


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
                   f"the PATH the queue's timer runs with can't be told: {search.problem}",
                   problem="Where the queue's timer looks for programs can't be told, so "
                           "it may not find your harnesses")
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
    # A fix the row writes itself, for a folder units left out, and the system's own.
    own_fixes: list[str] = []
    ready_fixes: list[str] = []
    absent = other = 0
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
            absent += 1
        elif os.path.normcase(os.path.abspath(there)) != os.path.normcase(
                os.path.abspath(timer)):
            problems.append(f"{command} on your terminal's PATH is {there}, but the queue's "
                            f"timer would start {timer}")
            other += 1
        else:
            continue
        command_dir = os.path.dirname(there)
        left_out = next((word for entry, word in (taken.left_out if taken else ())
                         if entry == command_dir), None)
        if left_out is not None:
            fix = (f"Put {command} in a folder that is a full path, exists and isn't a "
                   f"virtual environment's, since {command_dir} is left out of units' "
                   f"PATH ({left_out}), then type moxi modules in your own terminal and "
                   "run moxi install launcher")
            if fix not in own_fixes:
                own_fixes.append(fix)
        elif search.fix is not None and search.fix not in ready_fixes:
            ready_fixes.append(search.fix)
    if not problems:
        return Row(MODULE, QUEUE_PATH, "ok",
                   f"the queue's timer finds {', '.join(found)} where your terminal does")
    if absent and other:
        problem = ("The queue's timer would miss one harness and start another copy of "
                   "one than your terminal does")
    elif absent:
        problem = "The queue's timer would not find a harness that your terminal finds"
    else:
        problem = ("The queue's timer would start another copy of a harness than your "
                   "terminal does")
    # The system's fix is ready-made and stays whole, under the row's own words if any.
    return Row(MODULE, QUEUE_PATH, "warn", "; ".join(problems),
               "; ".join(ready_fixes) or None, problem=problem,
               fix_words="; ".join(own_fixes) or None)


def keep_warm_row(cache: Any, *, now: float | None = None) -> Row:
    """The `keep-warm.timer` row, from cache's API `cache` and the launch log."""
    asking = getattr(cache, "asking", None)
    if asking is None:
        return Row(MODULE, KEEP_WARM, "warn",
                   "the installed moxi-cache is older than 0.1.6 and does not say what its "
                   "timer asks, so whether a session launched with keep-warm is kept warm "
                   "is not known; upgrade moxi-cache, then restart its watcher",
                   problem="The installed cache is too old to say whether launched "
                           "sessions are kept warm",
                   fix_words="Upgrade moxi-cache, then restart its watcher")
    expected = asking({})
    if expected is None:
        return Row(MODULE, KEEP_WARM, "warn",
                   "the installed moxi-cache is older than the launcher's subscriptions "
                   "and does not ask about sessions on this system, so no session launched "
                   "with keep-warm is kept warm; upgrade moxi-cache, then restart its "
                   "watcher",
                   problem="The installed cache is too old to keep launched sessions "
                           "warm on this system",
                   fix_words="Upgrade moxi-cache, then restart its watcher")
    if cachetimers.KEEP_WARM not in expected:
        return Row(MODULE, KEEP_WARM, "warn",
                   "cache does not take the launcher's keep-warm subscription, so no "
                   "launched session is kept warm; moxi cache timers lists it under "
                   "refused with the reason",
                   problem="Cache refuses the launcher's keep-warm request, so no "
                           "launched session is kept warm",
                   fix_words="See the reason, listed under refused",
                   fix_command=["moxi", "cache", "timers"])
    now = time.time() if now is None else now
    fresh = [record for record in cache.clock_records() if _fresh(record, now)]
    if any("asks" not in record for record in fresh):
        return Row(MODULE, KEEP_WARM, "warn",
                   "cache's watcher was started before cache was upgraded, so a session "
                   "launched with keep-warm is not kept warm; restart the watcher",
                   problem="Cache's watcher was started before cache was upgraded, so "
                           "launched sessions are not kept warm",
                   fix_words=RESTART, fix_command=list(RESTART_COMMAND))
    try:
        launched = _launched(fresh)
    except (StoreError, sqlite3.Error, OSError) as exc:
        return Row(MODULE, KEEP_WARM, "warn",
                   f"the launch log could not be read ({exc}), so whether cache's "
                   "watcher asks about the launched sessions is not known",
                   problem="The launch log could not be read, so whether launched "
                           "sessions are kept warm is not known")
    behind = [record for record in launched
              if cachetimers.KEEP_WARM not in (record["asks"] or ())]
    if behind:
        count = len(behind)
        sessions = "session" if count == 1 else "sessions"
        problem = ("Cache's watcher does not ask about a launched session, so keep-warm "
                   "does nothing for it" if count == 1 else
                   "Cache's watcher does not ask about some launched sessions, so "
                   "keep-warm does nothing for them")
        return Row(MODULE, KEEP_WARM, "warn",
                   f"cache's watcher does not ask about {count} launched {sessions} that "
                   "a watcher started now would ask about, so none of them is kept warm "
                   "if it was launched with keep-warm; restart the watcher",
                   problem=problem, fix_words=RESTART,
                   fix_command=list(RESTART_COMMAND))
    if launched:
        detail = "cache's timer asks about every launched session it times"
        if any(record.get("harness") == "codex" for record in launched):
            detail += f"; {CODEX_SUBAGENT_LIMIT}"
        return Row(MODULE, KEEP_WARM, "ok", detail)
    return Row(MODULE, KEEP_WARM, "ok",
               "cache takes the keep-warm subscription; no launched session is being timed")


def cache_api_2() -> Any | None:
    """cache's interface 2, or None when the installed cache doesn't offer it."""
    found = modules.load("cache", interface=2)
    return found.api if found.ok else None


def session_clock_row(cache: Any | None) -> Row | None:
    """The `session.clock` row, from cache's interface 2 `cache` (None when the installed
    cache doesn't offer it) and the launch log; None where it adds no row."""
    try:
        waiting = _waiting()
    except (StoreError, sqlite3.Error, OSError) as exc:
        return Row(MODULE, SESSION_CLOCK, "warn",
                   f"the launch log could not be read ({exc}), so whether a live launch's "
                   "keep-warm, clear or compact at expiry, or handoff before expiry waits "
                   "on a session cache's watcher doesn't cover is not known",
                   problem="The launch log could not be read, so whether cache's watcher "
                           "covers the live launches is not known")
    uncovered = getattr(cache, "uncovered", None)
    entries = uncovered() if uncovered is not None else None
    if not waiting:
        if entries is None:
            return None
        return Row(MODULE, SESSION_CLOCK, "ok",
                   "no live launch has keep-warm on, a clear or compact at expiry set, "
                   "or handoff before expiry on")
    count = len(waiting)
    launches = "launch has" if count == 1 else "launches have"
    if uncovered is None:
        return Row(MODULE, SESSION_CLOCK, "warn",
                   f"{count} live {launches} keep-warm on, a clear or compact at expiry "
                   "set, or handoff before expiry on, and the installed moxi-cache is "
                   "too old to say which sessions its watcher doesn't cover",
                   problem="The installed cache is too old to say whether keep-warm, "
                           "expiry or handoff settings act on live launches",
                   fix_words="Upgrade moxi-cache")
    if entries is None:
        return Row(MODULE, SESSION_CLOCK, "warn",
                   f"{count} live {launches} keep-warm on, a clear or compact at expiry "
                   "set, or handoff before expiry on, and cache's watcher isn't reading, "
                   "so whether it covers their sessions is not known. Cache's own row "
                   "says why",
                   problem="Cache's watcher isn't reading, so whether it covers the live "
                           "launches' sessions is not known",
                   fix_words="See cache's own checks, which say why",
                   fix_command=["moxi", "cache", "doctor"])
    named = [(launch, own) for launch in waiting
             if (own := _own_entries(launch, entries, cache))]
    if not named:
        return Row(MODULE, SESSION_CLOCK, "ok",
                   "cache's watcher covers the session of every live launch with keep-warm "
                   "on, a clear or compact at expiry set, or handoff before expiry on")
    return Row(MODULE, SESSION_CLOCK, "fail", _uncovered_words(named, cache),
               cache.uncovered_fix([entry for _, own in named for entry in own]),
               problem="Cache's watcher doesn't cover a live launch's session, so its "
                       "keep-warm or expiry setting can't act")


def _waiting() -> list[tuple[store.LaunchRow, list[str], set[str]]]:
    """Each live launch with a setting that acts only through cache's clock, newest
    first: its row, the settings, and every session id it holds; `[]` with no launch log.
    Raises what reading the launch log raises."""
    found = []
    with store.reading() as conn:
        if conn is None:
            return []
        for row in live.live(conn):
            settings = _clock_settings(row)
            if settings:
                ids = {sid for sid, _ in store.session_ids(conn, row.request_id)}
                ids.update(sid for sid in (row.session_id, row.newest_session_id) if sid)
                found.append((row, settings, ids))
    return found


def _clock_settings(row: store.LaunchRow) -> list[str]:
    """The settings of the launch `row` that act only through cache's clock, as words."""
    settings = []
    if keepwarm.launch_on(row) and keepwarm.can_act(row):
        settings.append("keep-warm")
    expiry = row.values.get("recycle_on_expiry")
    if (expiry in recycle.EXPIRY
            and catalog.launcher()["recycle_on_expiry"].offered(harness=row.harness)):
        settings.append(f"{expiry} at expiry")
    if (row.values.get(handoff_prompt.ROW) == "on"
            and catalog.launcher()[handoff_prompt.ROW].offered(harness=row.harness)):
        settings.append("handoff before expiry")
    return settings


def _own_entries(launch: tuple[store.LaunchRow, list[str], set[str]],
                 entries: Sequence[Mapping[str, Any]], cache: Any) -> list[Mapping[str, Any]]:
    """The entries of cache's `uncovered` that are the launch's: by a session id it holds,
    or by its own process, the pid and start time it recorded."""
    row, _, ids = launch
    own = []
    for entry in entries:
        if entry["session"] in ids:
            own.append(entry)
        elif row.pid is not None and entry["pid"] == row.pid:
            started = _process_started(cache, entry)
            if store.is_launch_parent(row, started):
                own.append(entry)
    return own


def _process_started(cache: Any, entry: Mapping[str, Any]) -> proc.ProcId | None:
    """The process an uncovered entry names: its pid with the start time its clock record
    keeps, or the start time of the process with that pid now when no record keeps one."""
    for record in cache.clock_records():
        started = record.get("process_started")
        if (record.get("session") == entry["session"] and record.get("pid") == entry["pid"]
                and isinstance(started, (int, float)) and not isinstance(started, bool)):
            return proc.ProcId(entry["pid"], float(started))
    return proc.identity(entry["pid"])


def _uncovered_words(named, cache: Any) -> str:
    count = len(named)
    launches = "launch has" if count == 1 else "launches have"
    shown = [f"{_launch_name(row, own)} ({' and '.join(settings)}; "
             + cache.claude_dir_words(own[0]["folder"]) + ")"
             for (row, settings, _), own in named[:NAMED_MAX]]
    if count > NAMED_MAX:
        shown.append(f"and {count - NAMED_MAX} more")
    return (f"{count} live {launches} a setting that acts only on a session with a clock, "
            "and cache's watcher doesn't cover the session: " + ", ".join(shown)
            + ". Until the watcher covers the folder, no keep-warm nudge or handoff "
            "prompt is sent and no clear or compact happens by itself at expiry "
            "(a hand-run moxi launcher clear-expired still works)")


def _launch_name(row: store.LaunchRow, own: Sequence[Mapping[str, Any]]) -> str:
    if row.identity:
        return f"{row.identity}@{row.scope}" if row.scope else row.identity
    return str(own[0]["session"])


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

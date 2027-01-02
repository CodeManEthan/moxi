"""The launcher's Python API: what the CLI calls, and what any other caller may.

    launch(request) -> LaunchResult     # resolve, check, compose, log, start
    check(request) -> list[Refusal]     # the live-state checks; writes nothing
    preview(request) -> Composition     # resolve and compose; starts nothing
    prepare(request, composition) -> str        # the command its target would run
    child_env(request, composition) -> dict     # the environment its harness would get
    start_count(request, composition) -> Asked  # what it would cost at its start
    settable_rows(harness) -> tuple[str, ...]   # every row a request may type or leave out
    open_hold(request_id, name)         # a keep-warm hold on a launch (`keepwarm`)
    release_hold(request_id, name)
    launch_kind(session_id) -> str | None   # interface 1: how a session was launched
    launch_kinds(session_ids) -> dict       # the same for many ids, in one read
    running() -> tuple[Running, ...]        # interface 2: the launches running now
    fork(session_id) -> LaunchResult        # interface 3: fork a session, live or not
    exit_session(session_id) -> Result      # interface 3: exit a quiet launched session
    slots_here() -> bool                    # interface 3: whether slots run here
    reuse_mismatch(request, parent_request_id)    # interface 5: compared row names
    launch_env(row) -> dict                 # interface 5: one row's recorded environment
    session_roots(row) -> dict              # interface 5: one row's transcript roots
    launch_child(name, parent=None, text=None) -> LaunchResult  # interface 5: a caller's
                                            # child, its invocation minted
    wait_report(request_id, timeout_s) -> Report    # interface 5: that child's report
    alive(session_id) -> bool | None        # interface 5: whether a session still runs
    usage_state_home() -> str | None        # interface 5: queue-observed usage store
    fork_points(session_ids) -> dict        # interface 6: each fork's parent and start
    stage_jobs(ended_since) -> tuple[dict, ...]  # interface 7: open and recent queue jobs,
                                            # each with the level the walk uses, and
                                            # from 19 its agent run ids
    leave_count(request_id, ...) -> CountAnswer  # interface 8: a queued run waits
    rejoin_count(request_id, ...) -> CountAnswer  # interface 8: it can start its work
    end_count_wait(request_id, ...) -> CountAnswer  # interface 8: its wait ended
    own_sessions(env) -> frozenset          # interface 9: the caller's launch's session ids
    seat_name(name, scope, request_id) -> SeatName | None  # interface 10: a seat's name
    seat_handoff(key) -> dict | None        # interface 15: a seat's newest handoff file
    start_skipped(env) -> bool              # interface 15: a start that shows a seat nothing
    saved_asking(harness, cwd, env) -> SavedReading  # interface 18: what a harness has
                                            # saved about asking, a project's files too
    ask_approval, read_approval, use_approval, free_approval  # interface 11: a module's
                                            # request for one act of the user's (`approvals`)
    ask_approval(..., no_agent=True)        # interface 14: a request no agent asks
    stuck(session_id) -> bool               # whether the session's stuck mark still holds
    launch_on(machine, words) -> LaunchedOn # a launch on another machine (`remote`)
    machine_launches() -> list[dict]        # every recorded machine's launches, here too

**A launch on another machine** (`launch_on`, `moxi launcher run --machine NAME`) is handed
to the launcher installed there over ssh (`remote`), whose `moxi launcher serve` launches
it with a `Remote` mark: there `launch` refuses a launch whose place nothing set
(`remote-place`) or whose target is `terminal` (`remote-terminal`), finds the harness on
`PATH` and then in its catalog's search folders (a `harness` event names where), reads its
sign-in after the target's `prepare` and before the row is written (refusing
`not-installed-there`, `signed-out-there`, and for a harness whose sign-in sits in the
login keychain `keychain-locked-there` in a slot or `no-desktop-there` with no desktop
session; a headless one runs in the desktop session), and records `from_machine` in the
row's values. Nothing is written here.

A request is a `LaunchRequest` (presets and flags, resolved here) or a `ReplayRequest`
(a stored launch made again: a relaunch, a resume or a fork, its values the stored
row's).

`launch` runs one launch in this order: resolve its values (`presets.resolve`), for a slot
launch run crash discovery (`parks.discover_before_launch`, which may reserve crashed
slots and settle others, or refuse `park or restore is running`), check the
live state (`check`), compose it (`compose.build`, the call `preview` makes), run a
Claude or Codex command found as npm's Windows cmd-shim as the program the shim runs
(`targets.runnable`, as `preview` shows it), find the command its target runs, copy
the cut session a seat's `memory_snapshot_session` names into the home its harness
starts with and compose the resume of the copy, write its row to
the launch log (state `spawning`), make a memory snapshot seat's run
(`memory_seat.start_run`) for a launch on one, then start it in its target (`targets`),
which records the process and moves the row on. The session's readiness and its first
turn come after, from the ready recorder and the first-turn sender.

**A launch's scratch folder** (`scratch.make`) is made last, after every step that can
refuse or fail the launch and just before its target starts: its queue job's
(`LaunchRequest.scratch_job`), shared by the job's runs, else `launch-<request id>`,
under the root the launcher's own environment names. Its path is stamped as
`MOXI_LAUNCHER_SCRATCH` (`scratch.SCRATCH_ENV`) when the launch is composed, never kept
in its values. A folder that can't be made ends the row `failed` with `no-scratch`, and
something else at its place with `scratch-taken`, exit 3, nothing started. `preview`,
`check`, `prepare` and `child_env` make none.

**A declared launch** (`LaunchRequest.declaration`, `run --declaration ID`) checks its
declaration after the live checks and again in the transaction that writes its row,
which marks it used by this launch: one declaration, one launch. It is refused, exit 3
and nothing written, when no declaration has the id (`DeclarationUnknown`), when a
launch already used it (`DeclarationUsed`), or when it is for another name than the one
this launch takes (`DeclarationOtherName`): the launch's identity as `identity.shown`
writes it, else its seat's name. A launch with neither matches no declaration, except
one that sets `LaunchRequest.declaration_nameless_ok`, which uses it. A replay
(a relaunch, a resume, a fork) makes an existing launch again and takes none. A
declaration of kind `change` (a request to change the allow list) or `request` (a
module's request, `approvals`) is no launch's: it reads `DeclarationUnknown`. While the allow list is on (`allow.enabled`), an agent's launch
whose declaration's request is not answered yes is refused too, in the same two places
and on another machine's launch before the hand-on (`allow.held_state`): still waiting
(`DeclarationHeld`, exit 75), refused by the user (`DeclarationRefused`), not answered in
time (`DeclarationExpired`), or with no request that reached the user
(`DeclarationUntold`), each exit 3 but the first.

**A refusal before the row is written writes no row** (crash discovery's entries, holds
and settles stand): `launch` raises it, a
`catalog.Refused` (or one of the launch log's own, `store.TooLarge`, `store.SessionTaken`,
`store.Busy`), each with the `exit_code` the command exits with (`exit_code` reads it).
**After the row is written the row says what happened**: `launch` returns a
`LaunchResult` whose `state`, `reason` and `exit_code` are the row's.

**Every fresh launch has a name.** A launch whose `name` row nothing set is named from
the name template (`names`): the entry of `name.templates` for its project, else
`name.template`, filled with its project or folder, seat or agent role, model, comms
identity and scope, and the local time. `preview` names it the same way, so within one
minute it shows the launch's own name. The name is written to the launch's values, and
Claude Code shows it as the session's display name unless `native_name` is set. A
replay keeps its row's name.

**A fresh launch records what its request gave.** Beside the rows, its values hold
`sources`, where each row's value came from as the resolver says it (`shipped`,
`defaults`, `preset`, `typed`, `left-out`, and `last` for a typed row the request
names in `filled`: a value the caller filled in from an earlier launch), and `filled`,
those rows' names. A row the request leaves out that the launch's harness doesn't offer
is there as `left-out` too. When any source is `left-out`, the values also keep
`requested_left_out`, the names of the left-out rows the request named. From these
fields the request can be told from what its
preset, the defaults and the resolver gave. A launch that drew its comms name from its
preset's name sequence also records the sequence's key (`NAME_SEQUENCE`). A replay
takes and records none of these fields.

**A launch's lead** (`lead.find`) is found once for each launch or `preview` with a comms
name, after its rows are resolved: the agent that counts as its lead where it declares no
director, which comms' wrapper takes on `--lead` for `steered_by = director`. It is for
steering only and is no director. A fresh launch's and a fork's row records it under
`lead` in its values (no key without one), and a resume or a relaunch takes it from its
row (`Replayed.lead`) and records it again; `lead.py` gives the cases.

**A request id is a launch's idempotency key.** A request whose id is already in the
launch log starts nothing: `launch` returns the stored row's outcome, `duplicate` set. It
looks the id up before it resolves or checks anything, so a retry is never refused by
what its own first run holds, such as its comms name or its named slot; the insert's own
uniqueness still catches two first runs that race.

`preview` composes through the same `compose.build`, with the request's ids, so for one
request it shows the argv the launch hands its target. Composing a Claude launch without
comms asks turns for its launch additions, which write nothing. One limit: for a Codex
launch under turns' host it shows the host's command, not the `codex` command the host
builds.

**A replay** takes its values from the stored row's `values_json` as they are, with no
preset read, and its own request id (and, but for a resume, its own Claude session id). It
keeps the row's directory, a scratch one too. An option row (keep-warm, recycling) the
install no longer offers, or whose value's needs it no longer meets, goes back to its
default with a warning, as a comms name does without comms; so does a scratch row's
`recycle_at_limit = relaunch`, recorded before a scratch launch was refused it. A replay
or a fork drops a stored value of a retired catalog row (`limit_at`), and replays a value
a live row has retired (`recycle_at_limit = compact`) as the row's unset value, with one
warning (`catalog.drop_retired`). A replay of a launch recorded with a `warn_at` that
names no mark the usage here warns at (`catalog.refuse_warn_mark`) comes back with it
unset, with one warning, so the session still comes back and warns at nothing, as
before. A
relaunch's model pin (`pin.choose`) is its model only when the stored values name none;
the new row records the stored model and a `model-pin` event, never the pin as a value.
It never sends the row's
brief: a relaunch's first turn is its handoff alone, under the header `Handoff from
launcher, relaunched by <actor>: <path>` (a director's run recorded with no handoff sends
none), and a resume
sends the brief it was given, if any, as a launch sends its own. A replay keeps the
`steered_by` its row records, as every row's value, and the lead its row records (`lead`),
whoever makes it again.

**A replay's environment is built from the row and the settings only**: the row's recorded
base (`base_env_json`: the short list slots' server keeps, the core's locators, the
keep-lists' and provider names classed recorded, on Windows the names a process needs
to start; `common.base_env`), then each name the user lists, read from the replaying
process: `relaunch.pass_env`, or `relaunch.director_pass_env` in a director's relaunch,
since there that process is the director's. A credential (a token, key, secret,
password, or proxy, endpoint or base URL) is never recorded, so it reaches a replay only
that way; when the base shows a provider switch on or a credential set at launch and
nothing was passed, `LaunchResult.base` says `no-credentials`. A row made before the base
was recorded takes the short list alone from the replaying process, and
`LaunchResult.base` says `job`. A resume into the caller's own terminal adds the
caller's terminal names (`TERM`, `COLORTERM`, `TERM_PROGRAM`, `TERM_PROGRAM_VERSION`).
A launch into a slot, a first launch and each replay alike, then takes the desktop's
names (`desktop_names.NAMES`) as the user manager holds them at that moment, over the
row's and the caller's (`desktop_names`). Then the scrub and the stamps. No other variable
of the replaying process reaches the child.

**A fork** is a replay of the launch row of the session it forks, made by `moxi launcher
fork` (`fork.fork`): a new session that starts from a copy of that session's
conversation, which may be live. Its values are the row's, each by its catalog row's
`fork` class (`catalog.forked`): the rows that shape the request the harness sends as the
parent ran them, so the fork reads the parent's prompt cache; the rows about who the
session is, its first turn and how it lives and ends unset; and its target and slot its
own. Its model is the session's: the row's, else the model pin a relaunch takes, which,
as a relaunch's, is a `model-pin` event and never a value in its row. It has no preset,
no comms name, no start posture and no brief, and its row records `fork_of`, the session
id it copies, which makes its launch kind `fork`. It keeps neither the parent's directors,
its `steered_by` nor its lead: its lead is found as a fresh launch's is, so it is the
agent that asked for the fork, where comms proves one. Its environment
is built as any replay's, so nothing of the asking process's session reaches it, and
then gets the request's `stamps`.

**A launch's stamps** (interface 4): a `LaunchRequest`'s `stamps` are variables set on
its environment after the scrub, under a fork's rule: each one a present module lists in
its `SESSION_ENV` under its own prefix, never the launcher's or turns' and never the
operator's own stamp (`MOXI_COMMS_OPERATOR`). Its values keep
them (`STAMPS`), and a replay given stamps keeps its own the same way.

**Fresh headless reuse** (interface 5): `LaunchRequest.reuse` takes only a recorded
Claude conversation by fork or resume. The request is otherwise resolved fresh. Every
catalog row except the job-owned and per-launch rows must match the parent, or the
launcher refuses it as `reuse-mismatch` before writing a row. A comms name drawn from a
name sequence matches as that sequence (`compared_value`): two launches that drew from
one sequence match whatever names they drew, a drawn name never matches a fixed one, and
a parent whose filled name recorded no sequence is compared by the name. Both launches must be
headless Claude launches. `launch_env` and `session_roots` let callers read that launch
under its recorded usage and transcript roots.

**A caller's child** (interface 5): `launch_child` launches a child preset by name for a
caller with no session of its own, or with `parent` the session it is a child of, `text`
its context; its report goes back to that caller, read with `wait_report` through turns'
kept end of its invocation (`caller`).

**A run's wall-clock bound**: a `LaunchRequest`'s `wall_clock_s` (seconds; the run
queue sets it on each launch it makes) goes in the row's values (`waiter.BOUND`), where the
headless or slot waiter reads it and ends the run's tree once the harness has run that
long. No catalog composes it into a flag, and a replay of the row (a relaunch, resume or
fork) does not carry it: a launch the queue did not make is bounded by nothing.

**The queue's mark**: every launch's row says in its values whether the run queue made it
(`waiter.QUEUED`, true or false), from the request's `queued`. A relaunch, a resume and a
fork, by hand or by a child, keep what the row they come from says (`waiter.is_queued`),
which for a row from before the mark is whether it held a wall-clock bound, so a launch the
queue made stays the queue's when it is made again.

**A session's launch kind** (interface 1) is read from the launch log: `fork`, `scratch`,
`seat`, `project` or `one-off` for the launch a session id belongs to, by the order in
`store.LaunchRow.kind`, and None for a session the launcher didn't start (`store.kinds`).
A launch learns some ids after its session starts (a Codex launch's id, the new id after a
`/clear`), so an id that answers None now may answer a kind later. The read writes
nothing but an older log's schema update, as any opening does; a launch log held too long
raises `Busy`, and the caller asks again.

**A fork's fork point** (interface 6): `fork_points(session_ids)` gives, for each id whose
launch is a fork (`fork_of` set), the session id it copied and the `created_at` of the
fork's first launch, in one opening of the launch log. A resume of a fork records the
fork's `fork_of` again but a later `created_at`, so the read follows `resume_of` back to
the launch that made the fork, and a resumed fork keeps its first point. A fork of a fork
has a launch of its own, so its point is its own. An id no launch holds, a launch that is
no fork, and a resume whose earlier launch the log no longer holds answer None: the
caller can't tell where the fork's own turns begin.

**A queued run's wait** (interface 8): a queued command job's run carries its request id
in `QUEUE_RUN_ENV`. A process of that run (its root or one descending from it) may tell
the queue, about its own job only, that it waits on something before its work
(`leave_count`), that it can start that work (`rejoin_count`, `holding` when it holds the
place it runs in) and that its wait ended, whether or not the work ran
(`end_count_wait`). Each is one write transaction of the launch log and answers a
`CountAnswer`: its `outcome`, the `words` to print (empty when there is nothing to say)
and the counts read. With `queue.run_waits_max` at 0 and no mark standing, none of them
writes anything or gives words. `counting` holds the rules.

**A seat's name** (interface 10): `seat_name(name, scope, request_id)` says whether a comms
name is a seat's, and which name the launch with that request id took (`seat_names`).
None when no seat preset takes the name; else a `SeatName`: `seats`, the seat presets
that take it, sorted; `launched_as`, `same` when the launch log's row for the id took this
name, `other` when it took another or none, `unlaunched` when no id was given and
`unknown` when the log has no such id or there is no log; and `launched_name`, the name
the row took. Names are compared qualified, the global scope bare. It raises `Busy`
(the log held past `timeout_s`), `moxi.store.StoreTooNew` or `moxi.config.ConfigError`
(the presets file) when it can't read, and writes nothing but an older log's schema
update.

**A seat's newest handoff** (interface 15): `seat_handoff(key)` gives the newest handoff
file of the seat `key`, picked or not, in the seat's own handoff folder (the folder of its
newest launch, else that of `cwd`), as `{"path", "written_at"}`, `written_at` the file's
last write as the launch log stamps times; None with no such folder or file
(`handoffs.seat_written`). `start_skipped(env)` says whether a session's start shows its
seat no lines of its own: a headless launch, a fork, or a session started from inside a
launch another endpoint holds (`listen_handoff.start_skipped`). Both read only: neither
marks a handoff picked nor claims a launch, and each writes nothing but an older log's
schema update.

**What a harness has saved about asking** (interface 18): `saved_asking(harness, cwd,
env)` reads the settings files of Claude Code, Codex, Grok, Muse or OpenCode that decide
whether the harness asks before a shell command or a file write and whether its sandbox
lets a command reach out: the administrator's and the person's files `env` places, and
with a `cwd` that project's files too. A `SavedReading` holds each value found
(`SavedValue`), the weightiest first, each permission rule (`SavedRule`), each file that
couldn't be read with its reason, and every file looked for. It says what the files hold
and judges nothing; a launch's own flags are not part of it. It never raises for anything
on disk or in `env`, and writes nothing (`saved_asking`).

**A seat's name typed by an agent**: a launch an agent makes itself that types a seat's
name, without going through that seat, is refused (`seat-name`, exit 3) before comms is
asked about the name and before anything is written; the hint gives the seat's command.
A launch asked on Home (`from_page`), a replay, a child, a name a preset, `[defaults]` or
a project preset's sequence gives, and a launch through `--seat` are not refused, nor any
launch a person makes (`seat_names`).

**The launches running now** (interface 2): `running()` gives each launch not `failed`
that records a process or an endpoint, newest first, with whether its process runs now
(`live.alive`); by default only those whose process runs. It reads the launch log and the
process table and nothing else: it asks no other module, starts no process and writes
nothing but an older log's schema update. It reads whole only the rows of the launches it
gives, and looks at a process only for a pid the system lists, so its cost follows what
runs, not how many launches the log holds. So a caller with a short bound can call it.

A launch in this terminal does not return on Linux and macOS: the process becomes the
harness. On Windows it returns when the harness exits, with the harness's exit code; if
the first turn's deliverer could not start, the row ended `failed` while the harness ran,
and the result says that failure, with its exit code.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import logging
import os
import re
import shlex
import sqlite3
import sys
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import TYPE_CHECKING, Any, NamedTuple

from moxi import exit as exits
from moxi import files
from moxi import harnesses as harness_table
from moxi import modules as moxi_modules
from moxi import store as core_store

# keep-sorted start
from . import accounts
from . import caller
from . import catalog
from . import compose
from . import first
from . import handoffs
from . import identity
from . import key_helper
from . import launch_resolution
from . import lead as lead_mod
from . import live
from . import memory_seat
from . import names
from . import own_key
from . import parks
from . import presets
from . import queue_store
from . import recycle
from . import scratch
from . import seat_names
from . import signin as signin_mod
from . import skills
from . import slots
from . import start_count as start_count_mod
from . import store
from . import targets
from . import usage_client
from . import waiter
from .approvals import Approval
from .approvals import TypedYes
from .approvals import ask_approval
from .approvals import end_approval
from .approvals import free_approval
from .approvals import read_approval
from .approvals import typed_yes
from .approvals import use_approval
from .approvals import words_limit
from .compose import Composition
from .compose import common
from .compose.common import KEEP_WARM_ENV
from .compose.common import RECYCLE_ON_EXPIRY_ENV
from .counting import CountAnswer
from .counting import QUEUE_RUN_ENV
from .counting import end_count_wait
from .counting import leave_count
from .counting import rejoin_count
from .first import TURNS_ENV
from .listeners import RELAUNCH_ENV
from .listeners import REQUEST_ENV
from .slots import SLOTS_ENV
# keep-sorted end

if TYPE_CHECKING:
    # keep-sorted start
    from . import keepwarm
    from .saved_asking import SavedReading
    from .saved_asking import SavedRule
    from .saved_asking import SavedValue
    # keep-sorted end

log = logging.getLogger("moxi.launcher.api")


def usage_state_home(*, env: Mapping[str, str] | None = None) -> str | None:
    """The usage store last observed by a queue tick, under interface 5."""
    from .usage_client import recorded_state_home

    return recorded_state_home(env)


#: A refusal: what `check` lists and `launch` raises, with `code`, `problem`, `hint` and
#: `exit_code`.
Refusal = catalog.Refused
#: The comms identity states a launch is refused in (`identity`).
TAKEN = identity.TAKEN
IdentityTaken = identity.IdentityTaken
IdentityRefused = identity.IdentityRefused
CommsUnanswered = identity.CommsUnanswered
CommsOffline = identity.CommsOffline


class NoDirectory(Refusal):
    """The directory a launch starts in does not exist."""

    code = "no-cwd"


class ScratchRoot(Refusal):
    """The folder this user's scratch launches go under is one they can't trust: a link,
    not a folder, another user's, or open to other users."""

    code = "scratch-root"


#: A scratch launch set to recycle itself, refused where its values are checked.
ScratchRecycle = catalog.ScratchRecycle


class DeclarationUnknown(Refusal):
    """No declaration has the id a launch gives."""

    code = "declaration-unknown"

    def __init__(self, declaration: str):
        super().__init__("declaration", f"no declaration has the id {declaration}",
                         "run moxi launcher declare, and launch with the id it prints")


class DeclarationUsed(Refusal):
    """The declaration a launch gives was used by an earlier launch."""

    code = "declaration-used"

    def __init__(self, declaration: str, request_id: str | None):
        by = f"launch {request_id}" if request_id else "another launch"
        super().__init__("declaration", f"declaration {declaration} was used by {by}",
                         "run moxi launcher declare again")


class DeclarationOtherName(Refusal):
    """The declaration a launch gives is for another name than the launch takes."""

    code = "declaration-other-name"

    def __init__(self, declaration: str, declared: str, name: str | None):
        if name is None:
            problem = (f"declaration {declaration} is for {declared}, and this launch "
                       "takes no name: it has no comms identity and no seat")
            hint = f"launch {declared}"
        else:
            problem = (f"declaration {declaration} is for {declared}, and this launch "
                       f"takes {name}")
            hint = f"declare {name}, or launch {declared}"
        super().__init__("declaration", problem, hint)


class DeclarationHeld(Refusal):
    """The declaration's request waits for the user's answer."""

    code = "declaration-held"
    exit_code = exits.TEMPFAIL

    def __init__(self, found: store.Declaration):
        from . import allow

        super().__init__("declaration", f"declaration {found.declaration_id} waits for the "
                                        f"user's answer: {allow.where_words(found)}",
                         "launch with this mark again once the answer is yes")


class DeclarationRefused(Refusal):
    """The user refused the declaration's request."""

    code = "declaration-refused"

    def __init__(self, found: store.Declaration):
        from . import allow

        super().__init__("declaration", f"{allow.refuser(found)} refused the launch of "
                                        f"{found.name} (declaration "
                                        f"{found.declaration_id}), "
                                        f"{allow.words_known(found)}",
                         f"do not launch {found.name}")


class DeclarationExpired(Refusal):
    """The declaration's request was not answered in time."""

    code = "declaration-expired"

    def __init__(self, found: store.Declaration):
        super().__init__("declaration", f"declaration {found.declaration_id}'s request was "
                                        "not answered within allow.wait_hours",
                         "run moxi launcher declare again; a reply older than a day can't "
                         "be read")


class DeclarationUntold(Refusal):
    """No request for the declaration reached the user."""

    code = "declaration-untold"

    def __init__(self, found: store.Declaration):
        why = found.allow_why or "no request or notice is on record"
        super().__init__("declaration", f"no request for declaration "
                                        f"{found.declaration_id} reached the user: {why}",
                         "if the user is in this session, ask them here, and on a yes run "
                         f"moxi launcher run --declaration {found.declaration_id} --said "
                         '"THEIR WORDS"; or declare again once comms answers')


#: The refusal each held state of a declaration's request gives (`allow.held_state`).
_HELD = {"asked": DeclarationHeld, "refused": DeclarationRefused,
         "expired": DeclarationExpired, "untold": DeclarationUntold}


def _allow_refusal(found: store.Declaration) -> Refusal | None:
    """The refusal the allow list gives a launch of `found`, or None (`allow.held_state`).
    A row with no request reads nothing more."""
    if found.allow is None:
        return None
    from . import allow

    state = allow.held_state(found)
    return None if state is None else _HELD[state](found)


class ReuseRefused(Refusal):
    """A reuse request that cannot use the parent conversation."""

    code = "headless-fork-claude-only"


class ReuseMismatch(Refusal):
    """A reuse request whose fresh settings differ from its parent."""

    code = "reuse-mismatch"

    def __init__(self, rows: Sequence[str]):
        self.rows = tuple(rows)
        names = ", ".join(self.rows)
        super().__init__(None, f"reuse differs from its parent on {names}",
                         "start this request fresh")


@dataclass(frozen=True)
class Reuse:
    """A fresh request that takes one Claude conversation by fork or resume."""

    session_id: str
    kind: str


@dataclass(frozen=True)
class Remote:
    """The mark of a launch asked from another machine (`moxi launcher serve`):
    `from_machine`, the host name of the machine it was asked from."""

    from_machine: str


class RemotePlace(Refusal):
    """A launch from another machine whose place nothing set."""

    code = "remote-place"

    def __init__(self, where: str):
        super().__init__("cwd", f"a launch on {where} needs its folder there",
                         f"give --cwd PATH (a path on {where}), --project KEY, "
                         "--scratch, or a preset with a place")


class RemoteTerminal(Refusal):
    """A launch from another machine whose target resolved to `terminal`."""

    code = "remote-terminal"

    def __init__(self, where: str, source: str):
        super().__init__("target", f"a launch on {where} runs headless or in a slot there "
                         f"(the target came from {source})",
                         "add --target headless (with a brief) or --target slot")


class NotInstalledThere(Refusal):
    """A launch from another machine whose harness this machine doesn't have."""

    code = "not-installed-there"

    def __init__(self, harness: str, where: str, search_dirs: Sequence[str]):
        looked = f", nor in {', '.join(search_dirs)}" if search_dirs else ""
        super().__init__("harness", f"{harness} is not installed on {where}: not on the "
                         f"PATH an ssh session gets there{looked}",
                         "install it there, or add its folder to that PATH")


class SignedOutThere(Refusal):
    """A launch from another machine whose harness reads signed out."""

    code = "signed-out-there"

    def __init__(self, harness: str, where: str, reading):
        super().__init__("harness", f"{harness} is not signed in on {where}: "
                         f"{reading.why}", reading.fix)


class NoDesktopThere(Refusal):
    """A keychain harness launched from another machine with no desktop session here."""

    code = "no-desktop-there"

    def __init__(self, harness: str, where: str):
        super().__init__("harness", f"{harness} on {where} keeps its sign-in in the login "
                         "keychain, which only the desktop session opens, and no one is "
                         f"logged in at {where}'s desktop",
                         f"user required: log in at {where}'s desktop as the user ssh "
                         "reaches there, then launch again; or give ssh sessions there a "
                         "sign-in of their own (for Claude Code, claude setup-token at the "
                         "desktop, and CLAUDE_CODE_OAUTH_TOKEN in the environment ssh "
                         "sessions get there)")


class KeychainLocked(Refusal):
    """A keychain harness launched from another machine into a slot."""

    code = "keychain-locked-there"

    def __init__(self, harness: str, where: str):
        super().__init__("target", f"{harness} on {where} keeps its sign-in in the login "
                         "keychain, which a slot's tmux server started from ssh can't "
                         "open", f"launch with --target headless, which runs in {where}'s "
                         "desktop session")


#: The values key a launch from another machine records the machine it came from under.
FROM_MACHINE = "from_machine"
#: The event a launch from another machine records where its harness was found with.
HARNESS_EVENT = "harness"


@dataclass(frozen=True)
class LaunchRequest:
    """One launch asked for: at most one preset (`seat` or `project_preset`), the flags
    typed (`typed`, as `catalog.parse(...).values` gives them) and passed on (`extra`),
    the words typed after `--` on the command line (`tail`, also in `extra`; the page
    sends none), `--off-posture`, the catalog rows left out (`left_out`, each holding its shipped
    default whatever `[defaults]` or the preset sets), the typed rows whose value the
    caller filled in from an earlier launch (`filled`; a name that is no typed row counts
    for nothing), the caller's directory, and the request id, Claude session id and
    actor, each minted or read from the environment when left None. `declaration` is the
    id `moxi launcher declare` gave for this launch, checked and used at its insert;
    `declaration_nameless_ok` lets a launch that takes no name use it, while a launch
    that takes a name still takes only the declared one. `sequence_identity` is the
    identity a queued run already drew from its project preset's name sequence; every
    other launch leaves it None."""

    seat: str | None = None
    project_preset: str | None = None
    typed: Mapping[str, object] = field(default_factory=dict)
    extra: Sequence[str] = ()
    tail: Sequence[str] = ()
    off_posture: bool = False
    #: Whether the person launches it from the launcher page: set only on the page's
    #: request-file path (`job.launch_request` and the page's own `launch_request`). Such a
    #: launch never runs with prompts off by the grant (`presets.prompts_off_refusal`); its
    #: checkbox, `off_posture`, stays the consent. A launch asked on Home (its preview and a
    #: recent launch included) is a person's, so it is never refused for its name
    #: (`seat_names`), and over ACP it takes a saved `[defaults]` mode where nothing asks
    #: (`seat_names.is_persons_launch`).
    from_page: bool = False
    #: Whether `moxi launcher`'s own command line asks for it (`run` and `preview`): set
    #: only there. Such a launch is a person's where the core's person test holds and no
    #: queue stamps its environment (`seat_names.is_persons_launch`).
    from_cli: bool = False
    cwd: str | None = None
    request_id: str | None = None
    session_id: str | None = None
    actor: str | None = None
    left_out: Sequence[str] = ()
    filled: Sequence[str] = ()
    stamps: Mapping[str, str] = field(default_factory=dict)
    declaration: str | None = None
    declaration_nameless_ok: bool = False
    sequence_identity: str | None = None
    #: The child presets turned on by name for this launch (`--child`).
    children: Sequence[str] = ()
    wall_clock_s: int | None = None
    reuse: Reuse | None = None
    #: Harness flags a product path adds after a preset's pass-through flags.
    append_flags: Sequence[str] = ()
    #: Keep launch-varying facts out of Claude's appended system prompt. None leaves the
    #: launch row unmarked; a queued Claude launch records whether its install supports
    #: the layout.
    stable_prefix: bool | None = None
    #: Extra queue-owned words after the hand-off destination instruction.
    context_handoff: str | None = None
    #: Whether the first turn gives the `handoff` row's file by its path alone
    #: (`first.HANDOFF_BY_PATH`) in place of its text, set only by the queue on a run
    #: whose launch with the text is past a size limit (`common.check_sizes`). False for
    #: every other launch.
    handoff_by_path: bool = False
    #: A queued run's exact hand-off file, set only by the queue: the run's `stop_at` is
    #: then the queue's stop, whose way out is the queue's next run, so it needs no slot
    #: and no `recycle_at_limit = relaunch`. None for every other launch.
    queue_stop: str | None = None
    #: A headless queued run's job id, set only by the queue on every such run, marked or
    #: not: its session is stamped with it (`queue_foreground.QUEUE_JOB_ENV`). None for
    #: every other launch.
    queue_job: str | None = None
    #: The queue job a queued agent run runs for, set only by the queue on every run:
    #: the launch's scratch folder is then the job's (`scratch.JobOwner`). None for every
    #: other launch, whose folder is its own.
    scratch_job: scratch.JobOwner | None = None
    #: Whether the run queue made this launch, set only by the queue, on every agent run it
    #: launches: the slot target then refuses or ends it at a startup screen instead of
    #: leaving its session there for a person.
    queued: bool = False
    #: The name a queued run's job notifies (`queue_store.Job.notify`), set only by the
    #: queue: the run's lead where it declares no director (`lead.find`). None for every
    #: other launch.
    notify: str | None = field(default=None, kw_only=True)
    #: A fresh child launch's mark (`ChildMark`): its row records it, its stamps go on
    #: the launch, and its kind reads `child`. None for a launch no child firing made.
    child: ChildMark | None = None
    #: The mark of a launch asked from another machine (`Remote`); None for one typed or
    #: asked on this machine.
    remote: Remote | None = None
    #: A launch for a round's step: `{round, stage, step, role}`, recorded on its row as
    #: `round_step`; None for every other launch.
    round_step: Mapping[str, object] | None = None
    #: A queue rotation entry's legacy account pin. Preset resolution remains below the
    #: command and above this pin; it is not a public request row.
    rotation_account: str | None = None
    #: The legacy usage selection already read for ``rotation_account``.
    selected_account: usage_client.Selected | None = None
    #: The queue's resolved account. Once present, launch composition uses this exact
    #: choice instead of reading a changed preset, list default or rotation pin again.
    account_choice: accounts.Choice | None = None
    #: The queue process environment before its account choice was applied, used only to
    #: name an inherited harness folder that lost.
    account_caller_env: Mapping[str, str] | None = None
    #: A queued round job's scratch folders, set only by the queue: a plain composer
    #: adds them to its catalog's `reach` row after the hand-off folder. Empty for
    #: every other launch.
    queue_dirs: Sequence[str] = ()
    #: Why no scratch folder was passed, set only by the queue beside `queue_dirs`:
    #: a plain composer records it as the launch's `reach` line when it adds none.
    #: None when a folder was passed or no round job was read.
    queue_dirs_line: str | None = None
    #: Where `extra` came from, for a refusal that must name it.
    extra_source: str = "the API"
    #: The version Home showed, checked against the resolution that actually starts.
    resolution: str | None = field(default=None, kw_only=True)


@dataclass(frozen=True)
class ChildMark:
    """What makes a launch a child session, one another session's prompt fired or a
    caller launched (`caller.launch_child`): `of`, the parent's session id, empty for a
    caller's child with no parent; `name`, the child's name; `lifetime`, when it ends; the session
    name it runs under (`session_name`); `rows`, the catalog rows its child preset sets,
    over the rows the fork copies; `stamps`, variables the launcher sets on it itself
    (turns' report duty among them), which a caller's `stamps` may not set; and
    `children`, the children its own child preset turns on (`Child.as_json` each), which
    its row records under `children`. The new row records `of`, `name` and `lifetime` as
    `child_of`, `child` and `lifetime`."""

    of: str
    name: str
    lifetime: str
    session_name: str = ""
    rows: Mapping[str, object] = field(default_factory=dict)
    stamps: Mapping[str, str] = field(default_factory=dict)
    children: Sequence[Mapping[str, object]] = ()


@dataclass(frozen=True)
class ReplayRequest:
    """A stored launch made again: `row` is its launch log row.

    `relaunch_of` or `resume_of` names the launch it makes again (the row's request id),
    and goes on the new row. `fork_of`, in their place, makes it a fork of the session
    with that id, whose launch `row` is: the fork's values are the row's by each row's
    `fork` class, it runs in `target` (default `terminal`), and `stamps` are set on its
    environment after the scrub. A resume of a fork is a fork too: its row keeps the
    `fork_of` of the row it resumes. A resume's session id is `session_id`, else the row's newest
    (`row.newest_session_id`, which `store.resolve` sets), else the row's; it is passed
    with `--resume`, never minted. `request_id` and `actor` are as `LaunchRequest`'s.

    `posture` is the start posture the launch lines show in place of the row's
    (`common.RELAUNCHED` for a relaunch with a handoff, `with:<director>` for a director's
    run recorded with none); it goes
    in the new row's `posture` and never in its `values_json`. A resume, which gives none,
    shows the posture the launch was configured with, from the row's values, so a resume of
    a relaunch's row shows that one, not the relaunch's. `handoff` is the handoff a
    relaunch carries as its first turn, `run` the relaunch's run id, stamped as
    `MOXI_LAUNCHER_RELAUNCH` when there is a handoff. `director` marks a director's
    relaunch, whose credentials come from `relaunch.director_pass_env`. `brief` and
    `brief_file` are the brief a resume was given (at most one of them), sent as its first
    turn; the row's own brief is never sent again.

    For a slot launch: `slot` is the slot it goes to, else the row's own when `respawn`,
    else the one the row's values name; `hold` is the slot hold the caller has, which
    lets the launch into the slot it holds and ends with the start; `respawn` starts it
    in the slot's ended run pane, keeping the pane (a relaunch); `chain` is the first
    request id of the chain of relaunches, which the slot's `meta` keeps (default: the
    first launch reached through `relaunch_of`, for a relaunch; else the new launch's
    own id).

    `model_pin` is the model a relaunch comes back on, or a fork runs (`pin.choose`): it
    is the launch's model only when the stored values name none, it never reaches the new
    row's `values_json` (so a resume of the new launch runs the row's own model), and the
    new launch records it as a `model-pin` event.

    `child` makes a fork a child session (`ChildMark`): its rows, session name and
    stamps go on the fork, `brief` is its first turn, and its row records the mark.

    `replacing` is the session id of the session the replay takes over, for `check`
    before a relaunch exits it: comms' name held by that session, and the slot whose run
    pane is the row's own, are not refused. A holder that has reported no session id
    can't be told apart from another session, so its name is still refused.

    `from_page` and `from_cli` mark a replay the launcher page or `moxi launcher`'s own
    command line asks for, as `LaunchRequest`'s do (`resume.resume` sets them); a replay
    the launcher makes itself carries neither. They decide whether a row's
    `mode_from_defaults` mark gives the host its mode again
    (`seat_names.is_persons_launch`)."""

    row: store.LaunchRow
    relaunch_of: str | None = None
    resume_of: str | None = None
    request_id: str | None = None
    session_id: str | None = None
    actor: str | None = None
    posture: str | None = None
    handoff: str | None = None
    run: str | None = None
    slot: int | str | None = None
    hold: str | None = None
    respawn: bool = False
    chain: str | None = None
    director: bool = False
    brief: str | None = None
    brief_file: str | None = None
    model_pin: str | None = None
    replacing: str | None = None
    fork_of: str | None = None
    target: str | None = None
    stamps: Mapping[str, str] = field(default_factory=dict)
    child: ChildMark | None = None
    wall_clock_s: int | None = None
    handoff_to: str | None = None
    warn_at: str | None = None
    from_page: bool = False
    from_cli: bool = False

    #: Marks a request whose values are a stored row's, not resolved from presets.
    replay = True


@dataclass(frozen=True)
class Replayed(presets.Resolved):
    """A replay's values, as `presets.resolve` gives a fresh launch's, with the slot hold
    the replay comes with, the model pin it applied (None when it applied none), the
    session it takes over with that session's run pane (`ReplayRequest.replacing`), and
    the lead its row records."""

    hold: str | None = None
    model_pin: str | None = None
    replacing: str | None = None
    replacing_pane: str | None = None
    passed_words_left_out: int = 0
    passed_words_kept: tuple = ()
    #: The lead the stored row records (`lead.LEAD`), which a resume or a relaunch keeps;
    #: None for a fork, and for a row that records none.
    lead: str | None = None


@dataclass(frozen=True)
class LaunchResult:
    """What one launch did, as its row in the launch log says.

    `state` and `reason` are the row's; `exit_code` is what the command exits with. `pid`
    is the process started, and `slot` the slot it runs in for a slot launch.
    `duplicate` is set when the request id was already in the
    launch log, so nothing was started and this is the stored row's outcome. `warnings`
    are one line each, `line` one line for the caller. `outcome` is the first turn's, when
    the launch sent it itself. `finding` is the code of what flagged a relaunch, whose
    session runs on, held on a screen (`screen-not-answered`, `screen-mismatch`) or not
    ready (`no-ready`); None when nothing did. `slot_made` is true when slots made a new
    slot for this launch because none was free (false for a duplicate: nothing was made
    by it). `invocation` is the id a caller's child launch minted (`launch_child`), and
    `end` its end when it ended at once (`declined`, `launch-failed`)."""

    request_id: str
    harness: str
    target: str
    state: str
    exit_code: int
    session_id: str | None = None
    mode: str | None = None
    reason: str | None = None
    pid: int | None = None
    duplicate: bool = False
    argv: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    line: str = ""
    outcome: first.Outcome | None = None
    slot: str | None = None
    base: str | None = None
    finding: str | None = None
    slot_made: bool = False
    signin: Mapping[str, object] | None = None
    invocation: str | None = None
    end: str | None = None


def launch(request, *, env: Mapping[str, str] | None = None,
           warn: Callable[[str], None] | None = None) -> LaunchResult:
    """Launch what `request` asks for. Raises a refusal, with nothing written, before the
    row; returns the row's outcome after it. See the module's text for the order.

    `warn` is called with each warning line just before the session starts, the last
    moment a launch in this terminal can show one; the result carries them too."""
    caller = dict(os.environ if env is None else env)
    bad_id = (_request_id_refusal(getattr(request, "request_id", None))
              or _stamps_refusal(request))
    if bad_id is not None:
        raise bad_id
    known = _known(getattr(request, "request_id", None), env)
    if known is not None:
        return _stored(known)
    resolved = _resolve(request, env)
    remote = getattr(request, "remote", None)
    if remote is not None:
        _refuse_remote(resolved)
    reuse_parent = _reuse_parent(request, resolved, env)
    if resolved.target == "slot":
        # Crashed slots become park entries with reservations before any slot is chosen,
        # so the target's check and slots' choice both see them held.
        parks.discover_before_launch(by=_actor(request, caller), env=env)
    refusals = _check(resolved, caller, request=request, env=env,
                      filled_identity=_is_filled_identity(request, resolved))
    if refusals:
        raise refusals[0]
    declaration = getattr(request, "declaration", None)
    declared_check = None
    if declaration is not None:
        declared_check = _declaration_check(
            declaration, launch_name(resolved),
            nameless_ok=bool(getattr(request, "declaration_nameless_ok", False)))
        _check_declaration(declaration, declared_check, env)
    unnamed = resolved
    resolved = _named(request, resolved, env)
    found_lead = lead_mod.find(request, resolved, env=caller)

    ids = _with_ids(request, resolved.harness, _target_of(resolved))
    desktop_lines: list[str] = []
    child, base = _child_base(request, caller, target=_target_of(resolved),
                              warn=desktop_lines.append)

    def composed(seat: memory_seat.Seat | None = None):
        made = compose.build(ids, resolved, env=env, child_env=child, create=True,
                             fork_of_name=_parent_name(reuse_parent), seat=seat,
                             lead=found_lead)
        made_env = common.child_env(child, made, moxi_modules.session_env())
        located = None
        if remote is not None:
            made_env, located = _remote_harness(made, made_env)
        # What the record, the result and the target hold is the argv that runs.
        return targets.runnable(made, made_env), made_env, located

    composition, launch_env, located = composed()
    expected = getattr(request, "resolution", None)
    if expected is not None and launch_resolution.version(unnamed, composition) != expected:
        raise launch_resolution.Changed()
    target = targets.get(composition.target)
    reading = None
    key_refusal = key_helper.refusal(composition, launch_env)
    if key_refusal is not None:
        raise key_refusal
    command = target.prepare(composition, launch_env)
    if remote is not None:
        reading = _remote_signin(composition, launch_env)
    if composition.seat is not None and composition.seat.copy_of:
        # Every refusal is behind, and the harness's home is the one it starts with.
        composition, launch_env, located = composed(
            memory_seat.copy_session(composition.seat, env=launch_env))
        command = target.prepare(composition, launch_env)
    values = composition.values
    resume = bool(getattr(request, "resume_of", None))
    session_id = (ids.session_id if composition.harness in store.MINTED or resume
                  else None)
    session_id = getattr(composition.seat, "copy_id", None) or session_id

    handoff_key = handoffs.key_of_row(SimpleNamespace(
        identity=resolved.identity, preset_kind=resolved.preset_kind,
        preset_name=resolved.preset_name, project_key=resolved.project_key))
    recorded = _recorded(request, resolved, values, lead=found_lead)
    if remote is None and REQUEST_ENV not in caller and not getattr(request, "replay", False):
        if (unit := _asking_run_unit(caller)) is not None:
            recorded = {**recorded, store.RUN_UNIT: unit}
    conn = store.connect(env=env)
    try:
        inserted = store.insert(
            conn, request_id=ids.request_id, by=_actor(ids, caller),
            harness=composition.harness, target=composition.target,
            cwd=str(values["cwd"]), values=_with_remote(recorded, remote),
            argv=composition.argv,
            env=composition.env, posture=str(resolved.posture or ""),
            session_id=session_id, slot=_slot_named(values),
            preset_kind=resolved.preset_kind, preset_name=resolved.preset_name,
            project_key=resolved.project_key,
            identity=resolved.identity, scope=resolved.scope, brief=composition.brief,
            handoff_path=str(values.get("handoff") or "") or None,
            handoff_key=handoff_key, base_env=common.base_env(launch_env),
            relaunch_of=getattr(request, "relaunch_of", None),
            resume_of=_resume_of(request, reuse_parent), fork_of=_fork_of(request),
            declaration=declaration, declaration_check=declared_check,
            **_child_columns(request))
        if not inserted.new:
            return _stored(inserted.row)

        rid = ids.request_id
        if located is not None:
            store.add_event(conn, HARNESS_EVENT, {"command": located.path,
                                                  "found": located.where()},
                            request_id=rid)
        model_pin = getattr(resolved, "model_pin", None)
        if model_pin is not None:
            store.add_event(conn, MODEL_PIN, {"model": model_pin, "how": "pinned"},
                            request_id=rid)
        passed_words_left_out = int(getattr(resolved, "passed_words_left_out", 0) or 0)
        if passed_words_left_out:
            store.add_event(conn, PASSED_WORDS_LEFT_OUT,
                            {"count": passed_words_left_out}, request_id=rid)
        unjudged_pairs = _unjudged_pairs(resolved)
        kept_words = list(getattr(resolved, "passed_words_kept", ()) or ())
        if unjudged_pairs or kept_words:
            store.add_event(conn, PASSED_WORDS_UNJUDGED,
                            {"words": [word for word, _ in
                                       (*kept_words, *unjudged_pairs)],
                             "kept": [word for word, _ in kept_words]},
                            request_id=rid)
        warnings = _warnings(resolved, composition)
        if base == "no-credentials":
            warnings += (NO_CREDENTIALS,)
        warnings += tuple(desktop_lines)
        if reading is not None and reading.state == signin_mod.UNKNOWN:
            warnings += (_unknown_signin(reading),)
        try:
            _make_files(composition, env, handoff_key)
        except OSError as exc:
            failed = targets.fail(conn, rid, targets.SPAWN_FAILED,
                                   f"the launch's files could not be made: {exc}")
            return _result(composition, rid, session_id, failed, warnings)
        try:
            targets.sweep(conn, env=env)
        except Exception as exc:  # noqa: BLE001  (the sweep never stops a launch)
            log.warning("the run-file sweep stopped: %s", exc)
        seat_run, failed = memory_seat.start_run(composition, conn, rid, env=caller,
                                                  launch_env=launch_env)
        if failed is not None:
            return _result(composition, rid, session_id, failed, warnings)
        for line in warnings if warn is not None else ():
            warn(line)
        try:
            scratch.make(rid, getattr(request, "scratch_job", None), env=env)
        except scratch.NotMade as exc:
            if seat_run is not None:
                seat_run.release()  # nothing started, so nothing uses the seat's run
            failed = targets.fail(conn, rid, exc.code, exc.problem)
            return _result(composition, rid, session_id, failed, warnings)
        started = target.start(targets.Launch(
            conn=conn, request_id=rid, composition=composition, argv=composition.argv,
            command=command, env=launch_env,
            cwd=memory_seat.cwd_of(composition, str(values["cwd"])), deliverer_env=caller,
            hold=getattr(request, "hold", None),
            respawn=bool(getattr(request, "respawn", False)),
            chain=_chain(conn, request, rid),
            desktop=reading is not None
            and reading.state == signin_mod.SIGNED_IN_KEYCHAIN,
            queued=bool(getattr(request, "queued", False)),
            before_exec=None if seat_run is None else seat_run.before_exec))
        if seat_run is not None:
            # This terminal returns from its start only once the harness has ended.
            started = seat_run.settle(started, ended=target.name == "terminal")
        result = _result(composition, rid, session_id, started, warnings, base)
        if reading is not None:
            result = dataclasses.replace(result, signin=reading.as_dict())
        return result
    finally:
        conn.close()


def check(request, *, env: Mapping[str, str] | None = None) -> list[Refusal]:
    """The refusals `launch` would meet in the live state, without composing or writing
    anything: the resolver's own (an unknown preset or project, projects unreadable or
    busy, a posture off its default, a scratch launch set to recycle itself:
    `recycle_at_limit = relaunch`), a directory that does
    not exist, a scratch folder's parent this user can't trust (a link, another user's,
    or open to others), a slot
    named for a launch whose target is not `slot` (exit 2, like a flag misused), a comms
    name that is held, reserved or retired (or that comms refuses, or can't answer on),
    a seat's name an agent types for itself (`seat-name`, given in place of comms' word),
    and the target's (for a slot launch: slots not installed or not supported here, or a
    named slot that is held, occupied or missing).

    The composer's refusals are not among them, since this composes nothing: `preview` and
    `launch` give those, such as a scratch folder notes would give a notes home
    (`presets.ScratchNotes` from `compose.build`), a headless launch with no brief, or a
    brief or handoff file that can't be read."""
    caller = dict(os.environ if env is None else env)
    bad_id = (_request_id_refusal(getattr(request, "request_id", None))
              or _stamps_refusal(request))
    if bad_id is not None:
        return [bad_id]
    try:
        resolved = _resolve(request, env)
        _reuse_parent(request, resolved, env)
    except Refusal as exc:
        return [exc]
    return _check(resolved, caller, request=request, env=env,
                  filled_identity=_is_filled_identity(request, resolved))


def preview(request, *, env: Mapping[str, str] | None = None,
            read_only_log: bool = False) -> Composition:
    """The composition `request` would launch: argv, the stamped environment, target and
    mode. Its argv is the one `launch` records and runs: a Claude or Codex command the
    child's `PATH` finds as npm's Windows cmd-shim is what the shim itself runs
    (`targets.runnable`). Starts nothing and writes nothing of the launcher's. Its
    `warnings` are the ones `launch` gives, the resolver's then the composer's, and then,
    when the children it turns on set `parent_instructions`, the start context's: those
    that pass the harness's start total or take more than half of it, or the line that
    turns is too old to keep them whole. Its `start_plan` is then turns' start plan for
    the session, the instructions taken off first as kept text and the texts its
    `start_text_off` names left out. Its `launch_start` is what the launcher's start
    preview reads of it (`start_preview.LaunchStart`). With `read_only_log`, name
    lookups read the launch log without migrating it. It counts nothing: `start_count`
    does."""
    return preview_resolution(request, env=env, read_only_log=read_only_log)[0]


def preview_resolution(request, *, env: Mapping[str, str] | None = None,
                       preset_book: presets.Presets | None = None,
                       read_only_log: bool = False) -> tuple[Composition, str | None]:
    """The preview and, with a supplied preset reading, the version of its resolution."""
    from . import children, start_preview, start_text

    bad_id = (_request_id_refusal(getattr(request, "request_id", None))
              or _stamps_refusal(request))
    if bad_id is not None:
        raise bad_id
    resolved = _resolve(request, env, rewritten_allowed=False, preset_book=preset_book,
                        read_only_log=read_only_log)
    unnamed = resolved
    reuse_parent = _reuse_parent(request, resolved, env)
    resolved = _named(request, resolved, env, read_only_log=read_only_log)
    caller = dict(os.environ if env is None else env)
    found_lead = lead_mod.find(request, resolved, env=caller)
    desktop_lines: list[str] = []
    child, _ = _child_base(request, caller, target=_target_of(resolved),
                           warn=desktop_lines.append)
    if getattr(request, "replay", False):
        ids = _with_ids(request, resolved.harness, _target_of(resolved))
        composition = compose.build(ids, resolved, env=env, child_env=child,
                                    lead=found_lead)
    else:
        composition = compose.build(request, resolved, env=env,
                                    fork_of_name=_parent_name(reuse_parent),
                                    lead=found_lead)
    composition = targets.runnable(
        composition, common.child_env(child, composition, moxi_modules.session_env()))
    kids = tuple(getattr(resolved, "children", ()) or ())
    start, lines = children.seat_start(composition.harness, kids, env=env,
                                       off=start_text.names(composition.values))
    seat = tuple(f"start context: {line}" for line in lines)
    begun = start_preview.launch_start(composition, resolved,
                                       is_fork=bool(_fork_of(request)))
    composed = dataclasses.replace(
        composition, start_plan=composition.start_plan or start, launch_start=begun,
        warnings=_warnings(resolved, composition) + tuple(desktop_lines) + seat)
    version = launch_resolution.version(unnamed, composed) if preset_book is not None else None
    return composed, version


def start_count(request, composition: Composition, *,
                env: Mapping[str, str] | None = None) -> start_count_mod.Asked:
    """What `request`'s launch (`preview`'s `composition`) would cost at its start, asked
    of every installed package's start preview through turns (`start_count.Asked`): its
    parts, the start texts it goes without, whether start text reaches it, or why there is
    no count. Count it with `Asked.cost`. Starts, writes, claims and logs nothing; never
    raises."""
    return start_count_mod.ask(request, composition, env=env)


def prepare(request, composition: Composition,
            env: Mapping[str, str] | None = None) -> str:
    """The command `request`'s launch would run, as its target finds it in the child's
    environment (`preview`'s `composition`). Raises what `launch` refuses there: a
    credential that takes precedence over the settings' `apiKeyHelper`, then the target's
    refusal (a harness that is not on the child's `PATH`). Starts and writes nothing."""
    launch_env = child_env(request, composition, env)
    key_refusal = key_helper.refusal(composition, launch_env)
    if key_refusal is not None:
        raise key_refusal
    return targets.get(composition.target).prepare(composition, launch_env)


def child_env(request, composition: Composition,
              env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The whole environment `request`'s launch would give its harness (`preview`'s
    `composition`): the caller's environment (`env`, else this process's) scrubbed of
    every session's stamps, then the launch's own, as `launch` builds it. Starts and
    writes nothing."""
    caller = dict(os.environ if env is None else env)
    child, _ = _child_base(request, caller, target=composition.target)
    return common.child_env(child, composition, moxi_modules.session_env())


def settable_rows(harness: str) -> tuple[str, ...]:
    """The name of every row a `harness` launch request may type or leave out: the
    launcher's own settable rows, then the harness's, from the shipped catalogs. A
    caller that leaves out each row it doesn't type holds every other row at its shipped
    default, a row added to a catalog later included."""
    names_ = [row.name for row in catalog.launcher() if row.settable]
    return tuple(dict.fromkeys(
        names_ + [row.name for row in catalog.load(harness) if row.settable]))


def launch_env(row: store.LaunchRow) -> dict[str, str]:
    """A launch row's stamped environment with its recorded base over it."""
    out = {str(k): str(v) for k, v in row.env.items()}
    out.update({str(k): str(v) for k, v in (row.base_env or {}).items()
                if v is not None})
    return out


def session_roots(row: store.LaunchRow) -> dict[str, str]:
    """Transcript roots derived from a launch row's own environment."""
    if row.harness != "claude":
        return {}
    own_dir = harness_table.own_dir("claude", launch_env(row))
    return {} if own_dir is None else {"claude": str(own_dir / "projects")}


def exit_code(error: BaseException) -> int:
    """The code a command exits with for an error `launch`, `check` or `preview` raised:
    its own `exit_code`, else 1."""
    return int(getattr(error, "exit_code", exits.ERROR))


# -- a launch from another machine --------------------------------------------------------


#: The name the asking machine's record gives this one, while a request from it is served.
_CALLED = contextvars.ContextVar("moxi_launcher_called", default=None)


def here_name() -> str:
    """This machine as a launch from another machine's lines name it: the name the asking
    machine's record gives it while its request is served (`called`), else its host
    name."""
    import platform

    return _CALLED.get() or platform.node() or "this machine"


@contextlib.contextmanager
def called(name: str | None):
    """Inside, `here_name` is `name`, the name the asking machine's record gives this one;
    a None or empty `name` leaves it the host name."""
    token = _CALLED.set(name or None)
    try:
        yield
    finally:
        _CALLED.reset(token)


def _refuse_remote(resolved) -> None:
    """A launch from another machine's own refusals of its resolved values: no place
    (`RemotePlace`), and a target of `terminal` (`RemoteTerminal`, naming where it came
    from)."""
    sources = resolved.sources
    if all(sources.get(name, presets.SHIPPED) in (presets.SHIPPED, presets.LEFT_OUT)
           for name in presets.PLACE_ROWS):
        raise RemotePlace(here_name())
    if resolved.target == "terminal":
        source = sources.get("target", presets.SHIPPED)
        came = {presets.TYPED: "the words typed", presets.DEFAULTS: "[defaults] there",
                presets.PRESET: "a preset there"}.get(source,
                                                      "the launcher's shipped default")
        raise RemoteTerminal(here_name(), came)


def _remote_harness(composition: Composition, launch_env: dict[str, str]):
    """The launch's environment and where its harness was found, for a launch from
    another machine: `PATH` first, then the catalog's search folders; one found in a
    folder runs with that folder first on `PATH`. Raises `NotInstalledThere`."""
    search_dirs = targets.search_dirs(composition.harness, launch_env)
    found = targets.locate(signin_mod.program(composition.harness), launch_env,
                           search_dirs=search_dirs)
    if found.path is None:
        raise NotInstalledThere(composition.harness, here_name(), search_dirs)
    if found.search_dir is not None:
        launch_env = targets.with_search_dir(launch_env, found.search_dir)
    return launch_env, found


def _remote_signin(composition: Composition, launch_env: Mapping[str, str]):
    """The harness's sign-in for a launch from another machine, read in its launch
    environment; raises the refusal its state calls for (see `signin`)."""
    where = here_name()
    model = composition.values.get("model")
    reading = signin_mod.read(composition.harness, launch_env, remote=True, where=where,
                              model=str(model) if model else None)
    if reading.state == signin_mod.NOT_INSTALLED:
        raise NotInstalledThere(composition.harness, where, reading.found.tried
                                if reading.found else ())
    if reading.state == signin_mod.SIGNED_OUT:
        raise SignedOutThere(composition.harness, where, reading)
    if reading.state == signin_mod.SIGNED_IN_KEYCHAIN:
        if composition.target != "headless":
            raise KeychainLocked(composition.harness, where)
        from moxi import units

        if not units.has_session():
            raise NoDesktopThere(composition.harness, where)
    return reading


def _unknown_signin(reading) -> str:
    where = here_name()
    return (f"can't tell whether {reading.harness} is signed in on {where}: "
            f"{reading.why}; a launch that isn't fails in the harness, and moxi launcher "
            f"log --machine {where} shows it")


def _with_remote(values: Mapping[str, object], remote: Remote | None
                 ) -> Mapping[str, object]:
    if remote is None:
        return values
    return {**values, FROM_MACHINE: remote.from_machine}


# -- the parts ----------------------------------------------------------------------------


def _asking_run_unit(caller: Mapping[str, str]) -> str | None:
    """The caller's live unit run, if the core can read it."""
    try:
        from moxi import units

        return units.run_unit(caller)
    except Exception:  # noqa: BLE001 -- attribution is optional, even on an older core
        return None


def _extra_source(request, resolved) -> str:
    """Where the resolved pass-through words came from, in refusal wording."""
    source = resolved.sources.get(catalog.EXTRA)
    if source == presets.DEFAULTS:
        return "[defaults]"
    if source == presets.PRESET and resolved.preset_kind and resolved.preset_name:
        return f"preset {resolved.preset_kind}.{resolved.preset_name}"
    if source == presets.TYPED:
        return str(getattr(request, "extra_source", None) or "the API")
    return "the API"


def _typed_command_words(request, harness: str) -> list[str] | None:
    """A fresh request's typed rows as canonical launcher words, or None when a typed
    empty value has no command-line spelling."""
    words: list[str] = []
    for name, value in dict(getattr(request, "typed", {}) or {}).items():
        if name in (catalog.EXTRA, "brief", "brief_file", "handoff"):
            continue
        row = catalog.row(harness, name)
        if row is None:
            return None
        option = row.option
        if isinstance(value, list):
            if not value:
                return None
            words += [f"{option}={item}" for item in value]
        elif row.type == "bool":
            words.append(option if bool(value) else f"--no-{option[2:]}")
        elif row.optional_value:
            if value is True:
                words.append(option)
            elif value is False:
                return None
            else:
                words.append(f"{option}={value}")
        else:
            words.append(f"{option}={value}")
    return words


_WINDOWS_BARE_COMMAND = re.compile(r"[A-Za-z0-9_.\-+\\/]+(?::[A-Za-z0-9_.\-+\\/]*)?")


def _shell_command(argv: Sequence[str], *, windows: bool | None = None) -> str:
    """`argv` quoted for this system's interactive shell family."""
    windows = sys.platform == "win32" if windows is None else windows
    if windows:
        words = [str(word) for word in argv]
        if not words:
            return ""
        quoted = ["'" + word.replace("'", "''") + "'" for word in words]
        # PowerShell runs a bare command name, never a quoted one: a quoted first
        # word is a string, not a command, so it needs the call operator.
        first = words[0]
        head = first if _WINDOWS_BARE_COMMAND.fullmatch(first) else "& " + quoted[0]
        return " ".join([head, *quoted[1:]])
    return shlex.join(list(argv))


def _rewritten_command(request, resolved,
                       issues: Sequence[catalog.PassthroughIssue]) -> str | None:
    """A command-line request with bare prompt words moved to its brief, or None when
    the same request cannot be represented safely."""
    if _extra_source(request, resolved) != "the command line":
        return None
    values = resolved.values
    if (values.get("brief") or values.get("brief_file") or values.get("handoff")
            or str(resolved.posture).startswith(presets.WITH)
            or getattr(request, "round_step", None)):
        return None
    if not issues or any(issue.reason != "prompt" or issue.flag is not None
                         for issue in issues):
        return None
    extra = [str(word) for word in values.get(catalog.EXTRA) or ()]
    omitted = {position for issue in issues for position in range(issue.start, issue.stop)}
    prompt = " ".join(extra[position] for position in sorted(omitted))
    if not prompt:
        return None
    typed = _typed_command_words(request, resolved.harness)
    if typed is None:
        return None
    argv = ["moxi", "launcher", "run"]
    if request.seat:
        argv += ["--seat", request.seat]
    if request.project_preset:
        argv += ["--project-preset", request.project_preset]
    if request.off_posture:
        argv.append("--off-posture")
    for name in request.left_out:
        argv += ["--leave-out", str(name)]
    for child in request.children:
        argv += ["--child", str(child)]
    if request.declaration:
        argv += ["--declaration", request.declaration]
    argv += [*typed, "--brief", prompt]
    passed = [word for position, word in enumerate(extra) if position not in omitted]
    if passed:
        argv += ["--", *passed]
    if sys.platform == "win32" and '"' in prompt:
        return None
    return _shell_command(argv)


def _refuse_passed_words(request, resolved, *, rewritten_allowed: bool = True) -> None:
    """Apply the catalog's pass-through check with this request's source and rewrite."""
    extra = [str(word) for word in resolved.values.get(catalog.EXTRA) or ()]
    issues = catalog.passthrough_issues(resolved.harness, extra, resolved.mode)
    rewritten = (_rewritten_command(request, resolved, issues)
                 if rewritten_allowed else None)
    if rewritten is not None and sys.platform == "win32":
        rewritten = f"# PowerShell\n{rewritten}"
    catalog.refuse_passthrough(
        resolved.harness, extra, resolved.mode,
        source=_extra_source(request, resolved),
        rewritten=rewritten,
        off_posture=bool(getattr(resolved, "off_posture", False)
                         or getattr(request, "off_posture", False)),
        settings=getattr(resolved, "settings", None),
    )


def _resolve(request, env: Mapping[str, str] | None = None, *,
             draw_name: bool = True, rewritten_allowed: bool = True,
             preset_book: presets.Presets | None = None,
             read_only_log: bool = False):
    if getattr(request, "replay", False):
        return _replayed(request, env)
    resolved = accounts.apply(
        presets.resolve(request, env=env, draw_name=draw_name,
                        read_only_log=read_only_log, presets=preset_book), env,
        choice=getattr(request, "account_choice", None),
        caller_env=getattr(request, "account_caller_env", None),
        rotation_account=getattr(request, "rotation_account", None),
        selected=getattr(request, "selected_account", None))
    appended = tuple(getattr(request, "append_flags", ()) or ())
    if appended:
        values = dict(resolved.values)
        values[catalog.EXTRA] = [*values.get(catalog.EXTRA, ()), *appended]
        sources = {**resolved.sources, catalog.EXTRA: presets.TYPED}
        resolved = dataclasses.replace(
            resolved, values=MappingProxyType(values), sources=MappingProxyType(sources),
            chosen=frozenset((*resolved.chosen, catalog.EXTRA)))
    _refuse_passed_words(request, resolved, rewritten_allowed=rewritten_allowed)
    if hint := seat_names.typed_lead_hint(request, resolved, env=env):
        resolved = dataclasses.replace(resolved, warnings=(*resolved.warnings, hint))
    return resolved


_REUSE_JOB_ROWS = frozenset({
    "brief", "brief_file", "handoff", "handoff_to", "posture", "cwd", "warn_at",
    "stop_at", "max_budget_usd", "name", "hand_in_root", "stop_at_commit",
})
_REUSE_OWN_ROWS = frozenset({
    "target", "slot", "session_id", "resume", "append_system_prompt_file", "plugin_dir",
})
#: The stored names of the left-out rows the launch request named.
REQUESTED_LEFT_OUT = "requested_left_out"
STABLE_PREFIX = "stable_prefix"
#: The key a launch's values keep the stamps its request gave under.
STAMPS = "stamps"
#: The key a launch's values keep the name sequence its `identity` was drawn from under
#: (`presets.Resolved.name_sequence`), set only when the launch drew its name.
NAME_SEQUENCE = "name_sequence"


def compared_value(name: str, value: object, *, sequence: str | None = None) -> object:
    """Row `name`'s `value` as reuse compares it (`compared_rows`, `reuse_mismatch`): an
    `identity` drawn from a name sequence (`sequence`, its key) as that sequence, so two
    launches that drew from one sequence compare equal whatever names they drew, and a
    drawn one never equals a fixed one; every other row, and an identity drawn from no
    recorded sequence, as its value."""
    if name == "identity" and sequence:
        return {NAME_SEQUENCE: sequence}
    return value


def _parent_sequences(resolved, parent_values: Mapping[str, object]
                      ) -> tuple[str | None, str | None]:
    """The name sequences `reuse_mismatch` compares the fresh launch's and its parent's
    identities under: each launch's recorded key, or neither when the parent's identity
    was filled and recorded no key (a launch recorded before keys were, or a name filled
    in by the caller), which then compares by value."""
    fresh = getattr(resolved, "name_sequence", None) or None
    old = str(parent_values.get(NAME_SEQUENCE) or "") or None
    sources = parent_values.get("sources")
    filled = isinstance(sources, Mapping) and sources.get("identity") == presets.FILLED
    if old is None and filled:
        return None, None
    return fresh, old


def reuse_mismatch(request: LaunchRequest, parent_request_id: str, *,
                   env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """Compared rows on which `request` differs from its reuse parent."""
    return _mismatches(request, _resolve(request, env), parent_request_id, env=env)


def _mismatches(request: LaunchRequest, resolved, parent_request_id: str, *,
                env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """`reuse_mismatch` for a request already `resolved`, so a launch that compares
    itself resolves, and reads its settings, once."""
    with store.reading(env=env) as conn:
        parent = store.get(conn, parent_request_id) if conn is not None else None
    if parent is None:
        raise Refusal("reuse", f"launch {parent_request_id} is not recorded",
                      "start this request fresh")
    if resolved.harness != "claude" or parent.harness != "claude":
        raise ReuseRefused("reuse", "headless reuse is available only for Claude Code",
                           "start this request fresh")
    mismatches: list[str] = []
    if resolved.target != "headless" or parent.target != "headless":
        mismatches.append("target")
    if (getattr(request, "stable_prefix", None) is not True
            or parent.values.get(STABLE_PREFIX) is not True):
        mismatches.append(STABLE_PREFIX)
    parent_values = catalog.drop_retired(parent.harness, parent.values)[0]
    fresh_sequence, old_sequence = _parent_sequences(resolved, parent_values)
    rows = {**catalog.launcher().rows, **catalog.load(parent.harness).rows}
    for name, row in rows.items():
        if name in _REUSE_JOB_ROWS or name in _REUSE_OWN_ROWS:
            continue
        fresh = compared_value(name, resolved.values.get(name, catalog.unset(row)),
                               sequence=fresh_sequence)
        old = compared_value(name, parent_values.get(name, catalog.unset(row)),
                             sequence=old_sequence)
        if fresh != old:
            mismatches.append(name)
    return tuple(dict.fromkeys(mismatches))


def compared_rows(request: LaunchRequest, *,
                  env: Mapping[str, str] | None = None,
                  draw_name: bool = True) -> dict[str, object]:
    """The rows `reuse_mismatch` compares, as `request` resolves fresh: every row of the
    launcher's and its harness's catalogs but the job-owned and per-launch ones, an absent
    row as its unset value, each as `compared_value` gives it (a drawn identity as its
    sequence), and `target` and `stable_prefix` beside them. Two requests with equal
    answers pass the comparison against each other's launch. With `draw_name` False the
    resolution draws no name: a probe's rows still compare a sequence identity as its
    sequence."""
    resolved = _resolve(request, env, draw_name=draw_name)
    rows = {**catalog.launcher().rows, **catalog.load(resolved.harness).rows}
    out: dict[str, object] = {
        "harness": resolved.harness, "target": resolved.target,
        STABLE_PREFIX: getattr(request, "stable_prefix", None) is True}
    for name, row in rows.items():
        if name in _REUSE_JOB_ROWS or name in _REUSE_OWN_ROWS:
            continue
        out[name] = compared_value(name, resolved.values.get(name, catalog.unset(row)),
                                   sequence=getattr(resolved, "name_sequence", None))
    return out


def _reuse_parent(request: Any, resolved: Any,
                  env: Mapping[str, str] | None) -> store.LaunchRow | None:
    reuse = getattr(request, "reuse", None)
    if reuse is None:
        return None
    if reuse.kind not in ("fork", "resume"):
        raise catalog.BadValue("reuse", f"reuse kind cannot be {reuse.kind!r}",
                               "set it to 'fork' or 'resume'")
    with store.reading(env=env) as conn:
        parent = store.resolve(conn, reuse.session_id) if conn is not None else None
    if parent is None:
        raise Refusal("reuse", f"no launch holds session {reuse.session_id}",
                      "start this request fresh")
    if resolved.harness != "claude" or parent.harness != "claude":
        raise ReuseRefused("reuse", "headless reuse is available only for Claude Code",
                           "start this request fresh")
    mismatches = _mismatches(request, resolved, parent.request_id, env=env)
    if mismatches:
        raise ReuseMismatch(mismatches)
    return parent


def _parent_name(parent: store.LaunchRow | None) -> str | None:
    """The comms name a reuse parent's launch ran as, as `identity.shown` writes it."""
    if parent is None or not parent.identity:
        return None
    return identity.shown(parent.identity, parent.scope or None)


def _named(request, resolved, env: Mapping[str, str] | None = None, *,
           read_only_log: bool = False):
    """`resolved` with the launch's name: as it is for a replay, which keeps its row's
    name, and for a launch whose `name` row is set; else with the name its template
    gives it (`names.chosen`), and the warning of a template the settings hold that was
    refused. The launch log is read, and never made, only for a template that holds
    `<instance>`."""
    values = resolved.values
    if getattr(request, "replay", False) or values.get("name"):
        return resolved
    from . import settings

    seat = resolved.preset_name if resolved.preset_kind == "seat" else None
    cwd = str(values.get("cwd") or "") or None
    pieces = names.Pieces(
        project=resolved.project_key or names.dir_name(cwd),
        agent=str(seat or values.get("agent") or ""), model=str(values.get("model") or ""),
        identity=str(values.get("identity") or ""), scope=str(values.get("scope") or ""))
    picked = names.chosen(settings.current(), resolved.project_key)
    taken = (_live_names(env, read_only_log=read_only_log)
             if "<instance>" in picked.template else frozenset())
    name = names.render(picked.template, pieces, now=names.now(), taken=taken)
    named = dataclasses.replace(resolved, values=MappingProxyType({**values, "name": name}))
    if picked.warning is None:
        return named
    return dataclasses.replace(named, warnings=(*resolved.warnings, picked.warning))


def _live_names(env: Mapping[str, str] | None, *, read_only_log: bool = False) -> frozenset[str]:
    """The names of the live launches; none when the launch log was never made."""
    if not store.path(env).exists():
        return frozenset()
    try:
        conn = store.connect(env=env, create=False, read_only=read_only_log)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        return frozenset()  # removed since, or holds no launch log yet
    try:
        return names.taken(conn)
    finally:
        conn.close()


#: The source recorded for a typed row whose value the caller filled in from an earlier
#: launch.
LAST = "last"
#: The event a relaunch's launch records when it runs on a model pin: `model`, `how`.
MODEL_PIN = "model-pin"
#: The event a replay records when unsafe words from the old row were omitted: `count`.
PASSED_WORDS_LEFT_OUT = "passed-words-left-out"
#: The event a launch records for each passed-on word it let through as one the
#: launcher cannot judge: `words`, each with its reason.
PASSED_WORDS_UNJUDGED = "passed-words-unjudged"
#: What a replay does not take from the stored values as values: the composer's own
#: record of the mode and the rows it left out, `--off-posture`, the prompts-off
#: grant's `needs_guards` mark and the saved mode's `mode_from_defaults` mark, which each
#: go back on their own field, a fresh launch's record of what its request gave, a new inbox
#: one-off's slug, whose folder the row's directory already is, a round step's mark,
#: which belongs to the launch made for the step, the name sequence of a drawn name,
#: which a replay keeps or replaces but never draws, the record that a run billed the
#: person's API key, which each launch works out from its own environment, and the
#: launch's lead (`lead.LEAD`), which goes back on its own field (`Replayed.lead`) and a
#: fork never takes. The unit belongs to the original launch alone.
_NOT_REPLAYED = ("mode", "not_applied", "off_posture", "needs_guards",
                 presets.MODE_FROM_DEFAULTS, "sources", "filled", REQUESTED_LEFT_OUT,
                 "stamps", presets.INBOX, "round_step", NAME_SEQUENCE, own_key.RECORD,
                 lead_mod.LEAD, store.RUN_UNIT, skills.WRITING_GIVEN)
#: What a child's fork does not take from the stored values besides: the children the
#: session's launch turned on, so a child never fires its parent's children; it takes
#: the ones its own child preset turns on (`ChildMark.children`) in their place. A fork
#: made by hand keeps them.
FORK_DROPS = ("children",)


def _recorded(request, resolved, values: Mapping[str, object], *,
              lead: str | None = None) -> Mapping[str, object]:
    """The values a launch's row records: `values` as they are for a replay, the stored
    model put back over a model pin it applied; for a fresh launch, with `sources` and
    `filled` and `requested_left_out`. Each records the launch's `lead` (`lead.find`)
    under `lead.LEAD`, and no such key without one, and whether the queue made it
    (`waiter.QUEUED`): a fresh launch's request says, a replay keeps its row's word."""
    stamps = dict(getattr(request, "stamps", None) or {})
    if lead:
        values = {**values, lead_mod.LEAD: lead}
    if getattr(request, "replay", False):
        values = {k: v for k, v in values.items() if k != waiter.BOUND}
        values[waiter.QUEUED] = waiter.is_queued(
            getattr(getattr(request, "row", None), "values", None))
        bound = getattr(request, "wall_clock_s", None)
        if bound is not None:
            values[waiter.BOUND] = int(bound)
        if stamps and not request.fork_of:
            # A replay's stamps, kept for the next one.
            values = {**values, STAMPS: stamps}
        if getattr(resolved, "model_pin", None) is None:
            return values
        # The pin is the relaunch's alone: the row keeps the stored model.
        kept = dict(values)
        stored = request.row.values
        if "model" in stored:
            kept["model"] = stored["model"]
        else:
            kept.pop("model", None)
        return kept
    if resolved.children:
        values = {**values, "children": [child.as_json() for child in resolved.children]}
    elif getattr(getattr(request, "child", None), "children", None):
        values = {**values, "children": [dict(c) for c in request.child.children]}
    sources = dict(resolved.sources)
    requested_left_out = dict.fromkeys(
        str(name) for name in getattr(request, "left_out", None) or ()
        if not str(name).startswith(presets.CHILD_PREFIX))
    for name in requested_left_out:
        sources.setdefault(name, presets.LEFT_OUT)
    filled = [str(name) for name in dict.fromkeys(getattr(request, "filled", None) or ())
              if sources.get(str(name)) == presets.TYPED]
    for name in filled:
        if name == "identity" and getattr(request, "project_preset", None):
            sources[name] = presets.FILLED
        else:
            sources[name] = LAST
    if sources.get("identity") == presets.FILLED and "identity" not in filled:
        filled.append("identity")
    kept: dict[str, object] = {STAMPS: stamps} if stamps else {}
    kept[waiter.QUEUED] = bool(getattr(request, "queued", False))
    stable_prefix = getattr(request, "stable_prefix", None)
    if stable_prefix is not None:
        kept[STABLE_PREFIX] = bool(stable_prefix)
    bound = getattr(request, "wall_clock_s", None)
    if bound is not None:
        kept[waiter.BOUND] = int(bound)
    round_step = getattr(request, "round_step", None)
    if round_step:
        kept["round_step"] = dict(round_step)
    name_sequence = getattr(resolved, "name_sequence", None)
    if name_sequence:
        kept[NAME_SEQUENCE] = str(name_sequence)
    if presets.LEFT_OUT in sources.values():
        kept[REQUESTED_LEFT_OUT] = [name for name in requested_left_out
                                    if sources[name] == presets.LEFT_OUT]
    return {**values, "sources": sources, "filled": filled, **kept}


def _stamps_refusal(request) -> Refusal | None:
    """The refusal a fresh request's `stamps` meet (a fork's rule), or None."""
    stamps = getattr(request, "stamps", None)
    if not stamps or getattr(request, "replay", False):
        return None
    from . import fork

    return fork.stamp_refusal(stamps)


#: The option rows a replay sets back to their default, with a warning, when the
#: install no longer offers them or no longer meets their value's needs: stamped, they
#: would promise a timer or a crossing that never comes.
_OPTION_ROWS = ("keep_warm", "recycle_on_expiry", "handoff_before_expiry",
                "recycle_at_limit")


def _unoffered_option(harness: str, target: str, values: dict, name: str) -> str | None:
    """Set the option row `name` in `values` back to its default when it is set and this
    install doesn't offer it on the replayed launch's `target`, or doesn't meet what its
    value needs, or, on the `acp` target, when it is a cache-timer row that no ACP launch
    takes (`compose.acp.cache_row_problem`); return the warning, or None."""
    from .compose import acp, common

    row_ = catalog.row(harness, name)
    value = values.get(name)
    if row_ is None or value in (None, "", row_.default):
        return None
    why = row_.unoffered(slots.links, harness, target)
    need = row_.when.get(value) if isinstance(value, str) else None
    if why is None and need is not None:
        try:
            catalog.refuse_values(harness, {"target": target, name: value})
        except catalog.Refused as exc:
            why = (exc.problem, "")
    if why is None and target == acp.TARGET and common.cache_rows_set({name: value}):
        why = acp.cache_row_problem(name, harness)
    if why is None:
        return None
    values[name] = row_.default
    return f"{name} {value} is not applied: {why[0]}"


def _unmarked(values: dict) -> str | None:
    """Set a replay's recorded `warn_at` in `values` to unset when it names no mark the
    usage here warns at (`catalog.refuse_warn_mark`), and return the warning; None for a
    good mark, `off` or none. Unset, not the shipped default: the value warned at nothing
    before, and a replay adds no mark."""
    try:
        catalog.refuse_warn_mark(values)
    except catalog.WarnMark as exc:
        value = values.get("warn_at")
        values["warn_at"] = ""
        return (f"warn_at {value} is not applied: it names no mark the usage here warns "
                f"at; {exc.hint}")
    return None


def _fork_of(request) -> str | None:
    """The session id the launch `request` asks for forks: a fork's own `fork_of`, or,
    for a resume, the `fork_of` of the row it resumes; None for any other launch."""
    reuse = getattr(request, "reuse", None)
    if reuse is not None and reuse.kind == "fork":
        return reuse.session_id
    if not getattr(request, "replay", False):
        return None
    if request.fork_of:
        return request.fork_of
    return request.row.fork_of if request.resume_of else None


def _resume_of(request, parent: store.LaunchRow | None) -> str | None:
    """The launch request id whose session this request resumes."""
    reuse = getattr(request, "reuse", None)
    if reuse is not None and reuse.kind == "resume":
        assert parent is not None
        return parent.request_id
    return getattr(request, "resume_of", None)


def _child_columns(request) -> dict[str, str]:
    """The launch row's child mark for a child launch's `request`, else nothing."""
    mark = getattr(request, "child", None)
    if mark is None:
        return {}
    return {"child_of": mark.of or None, "child": mark.name, "lifetime": mark.lifetime}


#: The word between a session's comms name and the tag of a fork made by hand of it.
FORK_WORD = "fork"


def _fork_name(request: ReplayRequest) -> tuple[str | None, str | None]:
    """The comms name and scope a fork made by hand takes: its session's name with
    `-fork-` and a tag from the fork's request id (`builder@acme` forked as request
    `3f2a1b9c-...` is `builder-fork-3f2a1b9c@acme`), so each fork of one session has a
    name of its own; (None, None) for a session with no comms name, or where comms is
    not installed. A child fork takes one only when a child of its own reports to it
    (`child_comms_name`)."""
    if request.child is not None and not reports_to_it(request.child.children):
        return None, None
    return child_comms_name(request.row, request.request_id)


def reports_to_it(kids: Sequence[Mapping[str, object]]) -> bool:
    """Whether any of a child's own children (`ChildMark.children`) reports to it through
    comms, so it needs a comms name to receive the report."""
    return any((dict(kid.get("report") or {})).get("to") == "parent"
               and str(kid.get("route") or "session") == "session" for kid in kids)


def child_comms_name(row: store.LaunchRow,
                     request_id: str | None) -> tuple[str | None, str | None]:
    """The comms name and scope a fork of `row`, or a child launched from it, takes:
    `row`'s name with `-fork-` and a tag from `request_id`. Never a child's own granted
    sender name, `<local>-<child>`: a child's name holds no hyphen. (None, None) for a
    row with no comms name, or where comms is not installed."""
    if not row.identity or not slots.links("comms"):
        return None, None
    local, at, domain = str(row.identity).partition("@")
    tag = "".join(c for c in str(request_id or "").lower()
                  if c.isascii() and c.isalnum())[:8] or uuid.uuid4().hex[:8]
    return f"{local}-{FORK_WORD}-{tag}{at}{domain}", row.scope or None  # noqa: MX7 -- at is the identity's @ separator


def _forked(request: ReplayRequest, env: Mapping[str, str] | None = None) -> Replayed:
    """A fork's resolved values: the row's by each row's `fork` class, in the request's
    target and slot, its model the request's `model_pin` when the row names none, with no
    preset or start posture. A fork made by hand takes its warning and relaunch settings
    from `[defaults]`. Its own comms name (`_fork_name`) is checked as any launch's is, so
    the children it keeps start as in any session. A fork comms' wrapper can't run here
    takes no comms name and gives a warning.
    A child fork (`request.child`) takes no comms name unless a child of its own reports
    to it, its child preset's rows over those, its session name, and the request's
    `brief` as its first turn, and takes none of the row's children, which a fork made
    by hand keeps: it takes the children its own preset turns on in their place. A
    `warn_at` the request gives meets `catalog.refuse_warn_mark` before anything is
    started or recorded; the parent's own mark is dropped already (its row's `fork`
    class)."""
    row = request.row
    if request.relaunch_of or request.resume_of:
        raise ValueError("a fork is not a relaunch or a resume")
    if request.warn_at is not None:
        catalog.refuse_warn_mark({"warn_at": request.warn_at})
    from . import fork

    bad = fork.stamp_refusal(request.stamps)
    if bad is not None:
        raise bad
    target = request.target or "terminal"
    if target not in ("terminal", "slot", "headless"):
        raise catalog.BadValue("target", f"a fork cannot run in {target}",
                               "fork it with --target terminal, slot or headless")
    if target == "headless" and row.harness != "claude":
        raise ReuseRefused("target", "a headless fork is available only for Claude Code",
                           "fork it into a terminal or slot, or start fresh")
    bad = fork.host_refusal(row.harness)
    if bad is not None:
        raise bad
    drops = (*_NOT_REPLAYED, *(FORK_DROPS if request.child is not None else ()))
    values = {**catalog.forked(row.harness, {k: v for k, v in row.values.items()
                                             if k not in drops}),
              "target": target}
    values.update(brief=request.brief or "", brief_file=request.brief_file or "",
                  handoff_to=request.handoff_to or "")
    if request.warn_at is not None:
        values["warn_at"] = request.warn_at
    if request.child is not None:
        values.update({str(k): v for k, v in dict(request.child.rows).items()})
        values.update(name=request.child.session_name, brief=request.brief or "")
        if request.child.children:
            values["children"] = [dict(kid) for kid in request.child.children]
    if request.slot is not None:
        values["slot"] = str(request.slot)
    model_pin = request.model_pin if request.model_pin and not values.get("model") else None
    if model_pin is not None:
        values["model"] = model_pin
    identity_, scope = _fork_name(request)
    warnings: list[str] = []
    if request.child is None:
        warnings += presets.apply_fork_defaults(
            row.harness, values, cwd=row.cwd, target=target, warn_at=request.warn_at, env=env)
    try:
        mode, turns, more = presets.mode_of(row.harness, target, identity=identity_)
    except presets.NotYet as exc:
        warnings.append(f"comms name {identity_} is not taken: {exc.problem}")
        identity_ = scope = None
        mode, turns, more = presets.mode_of(row.harness, target, identity=None)
    warnings += more
    if identity_ is not None and _comms_tools_unrecorded(row, env):
        values.setdefault(catalog.COMMS_TOOLS, True)
    own_settings = request.child is not None and "settings" in dict(request.child.rows)
    passed_words_left_out, passed_words_kept, given, said = _drop_passed_words(
        row.harness, mode, values, row.cwd, recorded_settings=not own_settings)
    warnings += said
    warnings += [f"the passed-on word {word} from the earlier launch is kept as "
                 f"one Moxi does not know ({reason})"
                 for word, reason in passed_words_kept]
    if identity_ is not None:
        values.update(identity=identity_, scope=scope or "")
    links = {name for name, on in (
        ("turns", turns), ("projects", bool(row.project_key)),
        ("slots", target == "slot"), ("comms", identity_ is not None)) if on}
    return Replayed(
        harness=row.harness, mode=mode, values=MappingProxyType(values),
        sources=MappingProxyType({}), chosen=frozenset(), preset_kind=None,
        preset_name=None, cwd=row.cwd, scratch=bool(values.get("scratch")),
        project_key=row.project_key, agents=(), identity=identity_, scope=scope, posture="",
        target=target, off_posture=bool(row.values.get("off_posture", False))
        or bool(passed_words_kept),
        needs_guards=row.values.get("needs_guards") is True,
        links=frozenset(links), warnings=tuple(warnings), hold=request.hold,
        model_pin=model_pin, passed_words_left_out=passed_words_left_out,
        passed_words_kept=passed_words_kept, settings=given)


def _replayed(request: ReplayRequest, env: Mapping[str, str] | None = None) -> Replayed:
    """A replay's resolved values: the stored row's `values_json` as they are, its brief
    the replay's (none but a resume's), its handoff the replay's, its slot the replay's,
    its model the replay's `model_pin` when the stored values name none, with the mode
    worked out
    again for the modules installed now. A comms identity is dropped, with a warning, when
    comms is no longer installed, as a fresh launch's is. A recorded `warn_at` that names
    no mark the usage here warns at is set to unset, with one warning (`_unmarked`). A
    row's `mode_from_defaults` mark is kept, and asks again whether a person makes the
    replay (`_saved_mode_again`). A fork's are `_forked`'s."""
    if request.fork_of:
        return _forked(request, env)
    row = request.row
    if request.relaunch_of and request.resume_of:
        raise ValueError("a replay is a relaunch or a resume, not both")
    if request.respawn and row.target != "slot":
        raise catalog.BadValue("target", f"launch {row.request_id} ran in its {row.target}"
                                         ", and only a slot launch is respawned",
                               "replay it without respawn")
    stored = row.values
    values, warnings = catalog.drop_retired(
        row.harness, {k: v for k, v in stored.items() if k not in _NOT_REPLAYED})
    values.update(brief=request.brief or "", brief_file=request.brief_file or "",
                  handoff=request.handoff or "")
    model_pin = request.model_pin if request.model_pin and not values.get("model") else None
    if model_pin is not None:
        values["model"] = model_pin
    slot = request.slot if request.slot is not None else (
        row.slot if request.respawn else None)
    if slot is not None:
        values["slot"] = str(slot)
    harness, target = row.harness, row.target
    identity, scope = row.identity or None, row.scope or None
    if identity and not slots.links("comms"):
        warnings.append(f"identity {identity} is ignored: comms is not installed")
        identity = scope = None
        values["identity"], values["scope"] = "", ""
    if identity and _comms_tools_unrecorded(row, env):
        values[catalog.COMMS_TOOLS] = True
    for name in _OPTION_ROWS:
        dropped = _unoffered_option(harness, target, values, name)
        if dropped is not None:
            warnings.append(dropped)
    unmarked = _unmarked(values)
    if unmarked is not None:
        warnings.append(unmarked)
    if recycle.is_scratch_relaunch(values):
        values["recycle_at_limit"] = "off"
        warnings.append(f"recycle_at_limit relaunch is not applied: "
                        f"{recycle.SCRATCH_RECYCLE[0]}")
    mode, turns, more = presets.mode_of(harness, target, identity=identity)
    warnings += more
    marked = stored.get(presets.MODE_FROM_DEFAULTS) is True
    persons, said = _saved_mode_again(request, values, marked=marked, env=env)
    warnings += said
    passed_words_left_out, passed_words_kept, given, said = _drop_passed_words(
        harness, mode, values, row.cwd)
    warnings += said
    warnings += [f"the passed-on word {word} from the earlier launch is kept as "
                 f"one Moxi does not know ({reason})"
                 for word, reason in passed_words_kept]
    if request.posture is not None:
        posture = request.posture
    elif request.resume_of:
        # The posture the launch was configured with, which its values keep: a relaunch's
        # row shows its own start posture in the column.
        posture = str(stored.get("posture") or "")
    else:
        posture = row.posture
    links = {name for name, on in (
        ("turns", turns), ("comms", identity is not None),
        ("projects", bool(row.project_key)), ("slots", target == "slot"),
        ("notes", catalog.is_set(values.get("notes_dir"))),
        ("usage", catalog.is_set(values.get("warn_at")))) if on}
    return Replayed(
        harness=harness, mode=mode, values=MappingProxyType(values),
        sources=MappingProxyType({}), chosen=frozenset(),
        preset_kind=row.preset_kind, preset_name=row.preset_name, cwd=row.cwd,
        scratch=bool(values.get("scratch")), project_key=row.project_key, agents=(),
        identity=identity, scope=scope, posture=str(posture or ""), target=target,
        off_posture=bool(stored.get("off_posture", False)) or bool(passed_words_kept),
        needs_guards=stored.get("needs_guards") is True,
        mode_from_defaults=marked, persons_launch=persons,
        links=frozenset(links), lead=lead_mod.recorded(stored),
        warnings=tuple(warnings), hold=request.hold, model_pin=model_pin,
        replacing=request.replacing,
        replacing_pane=row.pane_id if request.replacing else None,
        passed_words_left_out=passed_words_left_out,
        passed_words_kept=passed_words_kept, settings=given)


def _comms_tools_unrecorded(row: store.LaunchRow,
                            env: Mapping[str, str] | None) -> bool:
    """Whether a replay of `row` turns `comms_tools` on though the row doesn't hold it. A
    launch with a comms name records it on or off, so one without was made before it was there:
    its replay takes what a new launch of its preset would (`presets.comms_tools_now`)."""
    return (catalog.COMMS_TOOLS not in row.values
            and presets.comms_tools_now(row.preset_kind, row.preset_name, env=env))


def _saved_mode_again(request: ReplayRequest, values: Mapping[str, object], *,
                      marked: bool, env: Mapping[str, str] | None = None
                      ) -> tuple[bool, list[str]]:
    """Whether a person makes the replay of a row whose ACP mode carries the
    `mode_from_defaults` mark (`seat_names.is_persons_launch`), with its line: the
    recorded mode goes to the host again for a person, and is left out for anyone else,
    the row keeping both. A row whose launch carried `--off-posture` replays its mode as
    it did, whoever asks, so it asks nothing; so does a row without the mark."""
    from .compose import acp

    row = request.row
    if (not marked or row.target != acp.TARGET or row.harness not in acp.ACP_MODE_VALUES
            or row.values.get("off_posture")):
        return False, []
    from . import seat_names

    persons = seat_names.is_persons_launch(request, env=env)
    value = values.get(acp.ACP_MODE_VALUES[row.harness][0])
    line = acp.saved_mode_line(row.harness, value,
                               acp.SAVED_APPLIED if persons else acp.SAVED_UNWATCHED)
    return persons, [line] if line else []


def _drop_passed_words(
        harness: str, mode: str, values: dict[str, object], cwd: str, *,
        recorded_settings: bool = True,
) -> tuple[int, tuple, catalog.Settings | None, list[str]]:
    """Remove every complete unsafe span from a replay's pass-through words, and its
    settings when they now hold a key that sets what a posture row sets.

    Return the number of original words removed, each word kept as one the
    launcher cannot judge, with its reason, the settings the replay runs on, read once
    from the launch's folder `cwd` (`catalog.read_settings`), and the warning lines. A
    word known to set what a posture row sets is removed with its value, whole; a word
    the launcher cannot judge is kept. The cleaned value is what the new row records, so
    another replay has nothing to remove. `recorded_settings` is False when the replay
    gives a `settings` row of its own, which is refused like any launch's.
    """
    given = (catalog.read_settings(harness, values, cwd=cwd)
             if harness in catalog.POSTURE_SETTINGS else None)
    said: list[str] = []
    off = given if given is not None and given.posture else None
    in_row = off is not None and off.row == "settings" and recorded_settings
    if off is not None and in_row:
        values["settings"], given = "", None
        said.append("the earlier launch's settings are left out of this replay: "
                    + ", ".join(f"{key} is set with the launcher's own {row_name} row"
                                for key, row_name in off.posture))
    extra = [str(word) for word in values.get(catalog.EXTRA) or ()]
    issues = catalog.passthrough_issues(harness, extra, mode)
    omitted = {position for issue in issues
               for position in range(issue.start, issue.stop)}
    rows = [row_ for row_ in catalog.load(harness) if row_.owned or row_.posture]
    posture_flags = catalog.POSTURE_FLAGS.get(harness, {})
    i = 0
    while i < len(extra):
        if i in omitted:
            i += 1
            continue
        flag, attached = catalog._split_passed_flag(harness, extra[i])
        if flag is None:
            i += 1
            continue
        value = attached if attached is not None else (
            extra[i + 1] if i + 1 < len(extra) else None)
        known_off = flag in posture_flags or (
            flag not in catalog.UNJUDGED_FLAGS.get(harness, ())
            and any(catalog._spells(harness, row_, flag, value) for row_ in rows))
        if flag == catalog.SETTINGS_FLAG and harness in catalog.POSTURE_SETTINGS:
            # `settings` is a posture row judged by what it holds, not by its flag.
            known_off = off is not None
        if known_off:
            omitted.add(i)
            if attached is None and value is not None and i + 1 < len(extra):
                omitted.add(i + 1)
                i += 2
                continue
        i += 1
    kept_words = [word for position, word in enumerate(extra)
                  if position not in omitted]
    if off is not None and off.row == catalog.EXTRA:
        given = None
    kept = catalog.unjudged_passed_words(harness, kept_words, settings=given)
    if given is not None and given.row == "settings":
        kept += given.pairs
    if omitted:
        values[catalog.EXTRA] = kept_words
        said.append(_passed_words_warning(len(omitted)))
    return len(omitted) + int(in_row), kept, given, said


def _passed_words_warning(count: int) -> str:
    word = "word" if count == 1 else "words"
    return f"{count} passed-on {word} from the earlier launch left out of this replay"


def _child_base(request, caller: Mapping[str, str], *, target: str = "",
                warn: Callable[[str], None] | None = None,
                ) -> tuple[dict[str, str], str | None]:
    """The environment the child's is built from, and where its base came from: the
    caller's whole environment for a fresh launch (None); for a replay
    (`common.replay_env`), the row's recorded base (`row`, or `no-credentials` when it
    shows a sign-in that nothing passed), or the caller's short list for a row that has
    none (`job`). A launch into a slot (`target`) then takes the desktop's names as the
    user manager holds them now (`desktop_names.read`, `desktop_names.apply`), over the
    caller's and the row's; `warn` is called with their warning line, if any."""
    if not getattr(request, "replay", False):
        return _with_desktop(caller, target, None, warn)
    names = _pass_env(director=bool(getattr(request, "director", False)))
    if request.fork_of:
        terminal = (request.target or "terminal") == "terminal"
    else:
        terminal = bool(request.resume_of) and request.row.target == "terminal"
    stored = request.row.base_env
    if stored is None:
        return _with_desktop(common.replay_env(common.short_env(caller), caller, names,
                                               terminal=terminal), target, "job", warn)
    passed = [name for name in names if name in caller]
    where = "no-credentials" if common.no_credentials(stored, passed) else "row"
    return _with_desktop(common.replay_env(stored, caller, names, terminal=terminal),
                         target, where, warn)


def _with_desktop(env: dict[str, str], target: str, where: str | None,
                  warn: Callable[[str], None] | None) -> tuple[dict[str, str], str | None]:
    """`env` and `where` for a launch that isn't into a slot; for one that is, `env` with
    the desktop's names read fresh, `warn` called with their warning line, if any."""
    if target != "slot":
        return env, where
    from . import desktop_names

    fresh, line = desktop_names.apply(env, desktop_names.read())
    if line is not None and warn is not None:
        warn(line)
    return fresh, where


#: The warning of a replay that may start signed out.
NO_CREDENTIALS = ("the launch signed in through its environment or another provider, and "
                  "no sign-in variable was passed to this one: list the names in "
                  "relaunch.pass_env (relaunch.director_pass_env for a director's "
                  "relaunch) if it starts signed out")


def _pass_env(*, director: bool = False) -> list[str]:
    """The names `relaunch.pass_env` lists, or `relaunch.director_pass_env` for a
    director's relaunch."""
    from . import settings

    key = "relaunch.director_pass_env" if director else "relaunch.pass_env"
    return [str(name) for name in settings.current()[key]]


def _chain(conn, request, request_id: str) -> str:
    """The first request id of the launch's chain of relaunches: the request's `chain`,
    else, for a relaunch, the first launch reached through `relaunch_of`, else the
    launch's own id."""
    given = getattr(request, "chain", None)
    if given:
        return str(given)
    first_id = getattr(request, "relaunch_of", None)
    seen = {request_id}
    while first_id and first_id not in seen:
        seen.add(first_id)
        row = store.get(conn, first_id)
        if row is None or not row.relaunch_of:
            break
        first_id = row.relaunch_of
    return first_id or request_id


def _request_id_refusal(request_id: str | None) -> Refusal | None:
    """A refusal for a request id a caller gives that is not one plain file name, or None.
    The id names the launch's run log, so one holding a separator or `..` would put it
    outside the launcher's own folders."""
    if not request_id or common.plain_name(request_id):
        return None
    return catalog.BadValue("request_id", f"request id {request_id!r} is not a plain name",
                            "give letters, digits, '.', '_' or '-' only, or leave it out "
                            "and the launcher makes one")


def _known(request_id: str | None,
           env: Mapping[str, str] | None) -> store.LaunchRow | None:
    """The row of a request id already in the launch log, read before anything else, so a
    retried request gets its stored outcome and is not refused by what its own first run
    holds (its comms name, its named slot). Reads only: a launch log not made yet is
    left unmade."""
    if not request_id or not store.path(env).exists():
        return None
    try:
        conn = store.connect(env=env, create=False)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        return None  # removed since, or holds no launch log yet
    try:
        return store.get(conn, request_id)
    finally:
        conn.close()


#: The hint when a project preset's sequence-filled comms name was taken since preview.
PREVIEW_AGAIN_HINT = "preview again for the next free name"


def _is_filled_identity(request, resolved) -> bool:
    """Whether `resolved.identity` came from a project preset's name sequence (filled by
    `presets.resolve` now, or signed back by the page in `request.filled`)."""
    if getattr(request, "replay", False):
        return False
    if resolved.sources.get("identity") == presets.FILLED:
        return True
    return bool(getattr(request, "project_preset", None)
                and "identity" in (getattr(request, "filled", None) or ()))


def _check(resolved, caller: Mapping[str, str], *, request: Any = None,
           env: Mapping[str, str] | None = None,
           filled_identity: bool = False) -> list[Refusal]:
    found: list[Refusal] = []
    values = getattr(resolved, "values", {}) or {}
    # A new inbox one-off's folder is made at launch, so it need not exist yet.
    if (not resolved.scratch and not values.get(presets.INBOX) and resolved.cwd
            and not os.path.isdir(resolved.cwd)):
        found.append(NoDirectory("cwd", f"the directory {resolved.cwd} does not exist",
                                 "make it, or launch from another directory"))
    if resolved.scratch:
        problem = common.scratch_root_problem()
        if problem is not None:
            found.append(ScratchRoot(
                "scratch", f"a scratch launch can't use its folder: {problem}",
                "move that folder away, or launch in a directory of your own"))
        try:
            catalog.refuse_scratch_recycle(getattr(resolved, "values", {}) or {})
        except ScratchRecycle as exc:
            found.append(exc)
    named = targets.named_slot(getattr(resolved, "values", {}) or {})
    if named is not None and resolved.target != "slot":
        found.append(catalog.BadValue(
            "slot", f"slot {named} is named, but the launch's target is {resolved.target} "
                    "and only a slot launch takes a slot",
            "launch with --target slot, or name no slot"))
    seat_taken = (None if request is None
                  else seat_names.refusal(request, resolved, caller, env=env))
    if seat_taken is not None:
        found.append(seat_taken)
    elif resolved.identity:
        taken = _identity_taken(resolved.identity, resolved.scope,
                                replacing=getattr(resolved, "replacing", None))
        if taken is not None:
            if filled_identity and isinstance(taken, IdentityTaken):
                taken.hint = PREVIEW_AGAIN_HINT
            found.append(taken)
    found += targets.get(resolved.target).check(resolved)
    return found


def launch_name(resolved) -> str | None:
    """The name a launch takes, as a declaration names it: its comms identity as
    `identity.shown` writes it, else its seat's name; None when it has neither."""
    if resolved.identity:
        return identity.shown(resolved.identity, resolved.scope)
    if resolved.preset_kind == "seat":
        return resolved.preset_name
    return None


def _declaration_check(declaration: str, name: str | None, *, nameless_ok: bool = False
                       ) -> Callable[[store.Declaration | None], Refusal | None]:
    """The check a launch taking `name` gives its declaration: None when the declaration
    is there, a launch's, unused and for `name` (or `name` is None and `nameless_ok`) and
    the allow list holds it not (`_allow_refusal`), else the refusal."""
    def check_one(found: store.Declaration | None) -> Refusal | None:
        if found is None or found.kind not in store.DECLARE_KINDS:
            return DeclarationUnknown(declaration)
        if found.request_id is not None:
            return DeclarationUsed(declaration, found.request_id)
        if name is not None or not nameless_ok:
            if name is None or found.name != name:
                return DeclarationOtherName(declaration, found.name, name)
        return _allow_refusal(found)

    return check_one


def _check_declaration(declaration: str,
                       check_one: Callable[[store.Declaration | None], Refusal | None],
                       env: Mapping[str, str] | None) -> store.Declaration:
    """Raise the refusal the launch's declaration meets now, before anything is composed,
    else return it; the insert's transaction checks it again. A launch log not made yet
    holds none."""
    try:
        conn = store.connect(env=env, create=False)
    except core_store.StoreError as exc:
        if isinstance(exc, core_store.StoreTooNew):
            raise
        raise DeclarationUnknown(declaration) from exc
    try:
        found = store.get_declaration(conn, declaration)
    finally:
        conn.close()
    refused = check_one(found)
    if refused is not None:
        raise refused
    assert found is not None
    return found


def _identity_taken(name: str, scope: str | None, *,
                    replacing: str | None = None) -> Refusal | None:
    """comms' word on whether `name` is free for this launch (`identity.check`)."""
    return identity.check(name, scope, _comms_api(), replacing=replacing)


def _comms_api():
    return presets.comms_api()


def _target_of(resolved) -> str:
    return str(resolved.values.get("target") or getattr(resolved, "target", "") or "")


def _with_ids(request, harness: str, target: str = ""):
    """`request` with its request id, and the session id of a launch whose harness the
    launcher mints it for (`store.MINTED`), minted when it gives none. A launch on the
    `acp` target is never minted one: the ACP adapter mints it. A resume's session
    id is the one it resumes, never minted; a replay that has none to resume is
    refused."""
    if getattr(request, "replay", False):
        session_id = request.session_id
        if request.resume_of:
            session_id = session_id or request.row.newest_session_id or request.row.session_id
            if not session_id:
                raise Refusal("resume", f"launch {request.row.request_id} has no session id "
                                        "to resume", "a Codex launch made without turns' "
                                                     "host has none: use codex resume")
        elif harness in store.MINTED and not session_id and target != "acp":
            session_id = str(uuid.uuid4())
        return dataclasses.replace(request,
                                   request_id=request.request_id or str(uuid.uuid4()),
                                   session_id=session_id)
    names = ("seat", "project_preset", "typed", "extra", "off_posture", "from_page",
             "from_cli", "left_out", "filled", "cwd", "actor", "stamps", "children", "reuse",
             "append_flags", "stable_prefix", "context_handoff", "handoff_by_path", "queue_stop",
             "queue_job", "queued", "child", "queue_dirs", "queue_dirs_line")
    names += ("scratch_job",)
    given = {name: getattr(request, name, None) for name in names}
    request_id = getattr(request, "request_id", None) or str(uuid.uuid4())
    session_id = getattr(request, "session_id", None)
    reuse = getattr(request, "reuse", None)
    if reuse is not None and reuse.kind == "resume":
        session_id = reuse.session_id
    if harness in store.MINTED and not session_id and target != "acp":
        session_id = str(uuid.uuid4())
    return SimpleNamespace(**given, request_id=request_id, session_id=session_id)


def _unjudged_pairs(resolved) -> tuple[tuple[str, str], ...]:
    """Each passed-on word this launch lets through as one the launcher cannot
    judge, with its reason, or none where it allows none."""
    if not getattr(resolved, "off_posture", False):
        return ()
    given = getattr(resolved, "settings", None)
    extra = [str(word) for word in resolved.values.get(catalog.EXTRA) or ()]
    pairs = catalog.unjudged_passed_words(resolved.harness, extra, settings=given)
    if given is not None and given.row == "settings":
        pairs += given.pairs
    return tuple(dict.fromkeys(pairs))


def _unjudged_lines(resolved) -> tuple[str, ...]:
    """The lines naming each word of `_unjudged_pairs`, with its reason."""
    return tuple(
        f"the passed-on word {word} is passed as one Moxi does not know ({reason})"
        for word, reason in _unjudged_pairs(resolved))


def _warnings(resolved, composition: Composition) -> tuple[str, ...]:
    """A launch's warning lines: the resolver's, then the composer's not already given."""
    given = tuple(getattr(resolved, "warnings", ()) or ())
    lines = given + _unjudged_lines(resolved)
    return lines + tuple(w for w in composition.warnings if w not in lines)


def _slot_named(values: Mapping[str, object]) -> str | None:
    """The slot a launch names, as the row records it before the start, or None."""
    named = targets.named_slot(values)
    return None if named is None else str(named)


def _actor(request, caller: Mapping[str, str]) -> str:
    return getattr(request, "actor", None) or first.actor(caller)


def _make_files(composition: Composition, env: Mapping[str, str] | None = None,
                handoff_key: str | None = None) -> None:
    """What a launch makes before its start: Claude's system prompt file and settings run
    file, a plain or Pi launch's first-turn run file, a scratch
    launch's directory (0700, never removed by the launcher), a new inbox one-off's
    folder (made by notes, `make_inbox`), and the handoff folder its
    identity block names when it has a handoff key. The scratch folder's parent is made
    private first, which refuses one that is a link or another user's, in case one turned
    up since the check. The launcher's own handoff folder and an inbox folder are made
    only here, after the row, so a refusal leaves them unmade."""
    values = composition.values
    if values.get("scratch"):
        where = Path(str(values["cwd"]))
        files.private_dir(common.scratch_root())
        files.private_dir(where)
    if values.get(presets.INBOX):
        presets.make_inbox(str(values[presets.INBOX]))
    if handoff_key and values.get("cwd"):
        with contextlib.suppress(handoffs.NoNotesDir):
            handoffs.handoff_dir(str(values["cwd"]), notes_dir=values.get("notes_dir") or None,
                                 env=env)
    if composition.prompt_file is not None:
        common.write_prompt(composition.prompt_file)
    if composition.settings_file is not None:
        common.write_settings(composition.settings_file)
    if composition.brief_file is not None:
        common.write_prompt(composition.brief_file)
    if composition.options_file is not None:
        common.write_prompt(composition.options_file)
    if composition.instructions_file is not None:
        common.write_prompt(composition.instructions_file)


def open_hold(request_id: str, name: str, *,
              conn: sqlite3.Connection | None = None) -> keepwarm.Held:
    """Open the keep-warm hold `name` on the launch `request_id` (a no-op when the name is
    open anywhere in the launch's chain), for a caller that knows the launch. Raises a
    refusal when the launch is unknown, does not keep warm, or the name is bad."""
    from . import keepwarm

    return keepwarm.open_hold(request_id, name, conn=conn)


def release_hold(request_id: str, name: str, *,
                 conn: sqlite3.Connection | None = None) -> list[store.Hold]:
    """Release the keep-warm hold `name` wherever it is open in the chain of the launch
    `request_id`, and return the holds released (none when it was not open)."""
    from . import keepwarm

    return keepwarm.release_hold(request_id, name, conn=conn)


#: The launch kinds `launch_kind` answers, in the order it decides them.
KINDS = store.KINDS
#: The launch log held past a read's wait. Trying again may work.
Busy = store.Busy


def launch_kind(session_id: str, *, timeout_s: float = 1.0) -> str | None:
    """The launch kind of the session `session_id`: `scratch` when its launch works in a
    scratch folder, whatever its preset; else `seat` for a seat preset; else `project`
    when the launch names a project (a project preset or a project key); else `one-off`.
    None for a session the launcher didn't start (by hand, by a script, or from inside a
    launched session), and for a launch whose session id it never learned (a Codex launch
    without turns or in `exec` mode). Raises `Busy` when the launch log is held past
    `timeout_s` seconds, and `moxi.store.StoreTooNew` when a newer launcher wrote it."""
    return store.kinds((session_id,), timeout=timeout_s)[session_id]


def launch_kinds(session_ids: Iterable[str], *,
                 timeout_s: float = 1.0) -> dict[str, str | None]:
    """`launch_kind` for each of `session_ids`, read in one opening of the launch log."""
    return store.kinds(session_ids, timeout=timeout_s)


def stuck(session_id: str, *, timeout_s: float = 1.0) -> bool:
    """Whether ``session_id`` has a stuck mark with no model request since it.

    False when no launch holds the id, no launch log exists, the request history cannot
    be read, the unanswered-input threshold has not been reached, or no ``stuck`` event
    marks the current request-free stretch. Raises ``Busy`` when the launch log is held
    past ``timeout_s`` seconds, and ``moxi.store.StoreTooNew`` when a newer launcher
    wrote it.
    """
    from . import stuck as stuck_read

    with store.reading(timeout=timeout_s) as conn:
        if conn is None or (row := store.resolve(conn, session_id)) is None:
            return False
        if not stuck_read._marked(conn, row, session_id, None):
            return False
        found = stuck_read.read(conn, row, session_id)
        return found.stuck and stuck_read._marked(
            conn, row, session_id, found.newest_request_at)


#: What `seat_name` answers (`seat_names.SeatName`).
SeatName = seat_names.SeatName


def seat_handoff(key: str, *, cwd: str | Path | None = None, timeout_s: float = 1.0,
                 env: Mapping[str, str] | None = None) -> dict[str, str] | None:
    """Interface 15: the newest handoff file of the seat `key`, picked or not, as
    `{"path", "written_at"}`, or None (`handoffs.seat_written`). `cwd` is the folder whose
    handoff folder a key with no launch is read in, this directory by default;
    `timeout_s` bounds the wait for the launch log. Marks nothing picked. Raises
    `moxi.store.StoreTooNew` when a newer launcher wrote the launch log."""
    return handoffs.seat_written(key, cwd=cwd, env=env, timeout_s=timeout_s)


def start_skipped(env: Mapping[str, str] | None = None) -> bool:
    """Interface 15: whether the start of the session whose environment is given (this
    process's by default) shows its seat no lines of its own: its launch is headless, a
    fork, or held by another endpoint that still runs (`listen_handoff.start_skipped`).
    Claims nothing. Raises `moxi.store.StoreTooNew` when a newer launcher wrote the
    launch log."""
    from . import listen_handoff

    return listen_handoff.start_skipped(os.environ if env is None else env)


def saved_asking(harness: str, cwd: str | os.PathLike[str] | None,
                 env: Mapping[str, str]) -> SavedReading:
    """Interface 18: what `harness`'s saved settings hold about asking, for an agent
    working in `cwd` (None: the person's own and the administrator's files alone) with
    the environment `env` the harness would get, as a `SavedReading`
    (`saved_asking.saved_asking`). The launch's own flags and inline settings are not part
    of it. Never raises for anything on disk or in `env`; writes nothing."""
    from . import saved_asking as reading

    return reading.saved_asking(harness, cwd, env)


#: The names `saved_asking` answers with, read from it when first asked for, so
#: importing this module doesn't load it.
_SAVED_NAMES = frozenset({"SavedReading", "SavedRule", "SavedValue"})


def __getattr__(name: str) -> Any:
    if name in _SAVED_NAMES:
        from . import saved_asking as reading

        return getattr(reading, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def seat_name(name: str, scope: str | None = None, request_id: str | None = None, *,
              timeout_s: float = 1.0) -> SeatName | None:
    """Interface 10: whether the comms name `name` in `scope` is a seat's, and which name
    the launch `request_id` took (`seat_names.seat_name`). `name` may come qualified
    (`name@scope`) when `scope` is None. None when no seat preset takes it. Raises `Busy`
    when the launch log is held past `timeout_s` seconds, `moxi.store.StoreTooNew` when a
    newer launcher wrote it, and `moxi.config.ConfigError` when the presets file can't be
    read."""
    return seat_names.seat_name(name, scope, request_id, timeout_s=timeout_s)


class ForkPoint(NamedTuple):
    """Where a fork began (interface 6): `parent`, the session id the fork copied, and
    `created_at`, when the launcher wrote the fork's first launch row, UTC ISO 8601 text
    as the launch log stores it (`store.stamp`)."""

    parent: str
    created_at: str


def fork_points(session_ids: Iterable[str], *,
                timeout_s: float = 1.0) -> dict[str, ForkPoint | None]:
    """Interface 6: each of `session_ids`' fork point, read in one opening of the launch
    log; None for an id whose launch is no fork, that no launch holds, or whose first fork
    launch the log no longer holds. With no launch log every id answers None. Raises
    `Busy` when the log is held past `timeout_s` seconds, and `moxi.store.StoreTooNew`
    when a newer launcher wrote it."""
    ids = list(dict.fromkeys(session_ids))
    if not ids:
        return {}
    with store.reading(timeout=timeout_s) as conn:
        if conn is None:
            return dict.fromkeys(ids)
        return {sid: _fork_point(conn, sid) for sid in ids}


def _fork_point(conn: sqlite3.Connection, session_id: str) -> ForkPoint | None:
    """The fork point of the launch `session_id` belongs to: its `resume_of` chain
    followed back to the launch that made the fork."""
    row = store.resolve(conn, session_id)
    seen: set[str] = set()
    while row is not None and row.fork_of and row.resume_of:
        seen.add(row.request_id)
        if row.resume_of in seen:
            return None
        row = store.get(conn, row.resume_of)
    if row is None or not row.fork_of:
        return None
    return ForkPoint(row.fork_of, row.created_at)


def stage_jobs(ended_since: str, *, timeout_s: float = 1.0,
               env: Mapping[str, str] | None = None) -> tuple[dict[str, Any], ...]:
    """Interface 7: every queue job that is open or ended after `ended_since`.

    `ended_since` is ISO 8601 text with `Z` or a numeric UTC offset; fractional seconds
    are optional. A time without an offset is refused.

    Each dictionary holds `job_id`, `state`, `work_dir`, `round`, `stage`, `step`,
    `ended_at` and `level`, from interface 16 `reason` and `requeues`, from interface
    17 `requeued` and `requeue_at`, and from interface 19 `run_ids`, `brief_round` and
    `brief_stage`. `round`, `stage`, `step` and `ended_at` are None where
    the job records no round step or has not ended. `run_ids` are the request ids of the
    job's agent runs, oldest first, the ids usage keeps their records by: each run that
    began an agent session, or may have, also one usage holds no record of. A run that
    ended at its launch before its harness started began none and is left out, and a
    command job, which starts no agent session, has none. `brief_round` and `brief_stage` tie a job
    with no round step to its build by rounds' fixed line in its brief, and are None for
    a job with a round step or with no such line: a job tied by that line alone has None
    for `round`, `stage` and `step` and its round and stage there. `reason` is the job's reason, None for
    none: a re-queued job's reads `requeued <cause>` until the tick holds it
    `requeued-until <time>`. `requeues` is how many times the queue re-queued the job for
    a reason not its work's fault. `requeued` is True while the job waits because the
    queue re-queued it, for any cause, a quota card's (not counted) included;
    `requeue_at` is the earliest time such a job may run again, None for a job that
    doesn't wait re-queued, for a quota card's re-queue, and once `queue release` let it
    go. Both go once the job launches or ends. `level` is the name of the urgency level
    the queue's walk takes the job at: its build's, the plain level's for a build with
    none, or for a job with no build the level `queue add --level` gave it; None for an
    ended job, a job with no build and no level of its own, and where the levels can't be
    read or rounds offers none. The levels are read from rounds once the launch log is
    closed, one call per round; a failure to read them fails nothing. Times are UTC ISO
    8601 text as the queue stores them. Jobs stay in added order.

    This opens an existing launch log read-only, without migrating it or taking a lock
    a queue writer waits for. It returns an empty tuple when there is no launch log or
    its schema predates the queue. Raises `Busy` when the store is held past `timeout_s`,
    `moxi.store.StoreTooNew` when a newer launcher wrote it, and other read errors as
    they come.
    """
    ended_since = _utc_stamp(ended_since, "ended_since")
    read = _queue_read(env, timeout_s, lambda conn: (
        tuple(queue_store.stage_jobs(conn, ended_since)),
        queue_store.jobs(conn, ("waiting", "held", "launching", "running", "continuing"))))
    return _with_levels(*read) if read is not None else ()


#: The `needs` that `queue_notices` filters by.
NOTICE_NEEDS = ("lead", "nothing", "tender")


def queue_notices(since: str, *, needs: str | None = None, timeout_s: float = 1.0,
                  env: Mapping[str, str] | None = None) -> tuple[dict[str, Any], ...]:
    """Interface 13: every queue notice written after `since`, oldest first.

    `since` is ISO 8601 text with `Z` or a numeric UTC offset, as for `stage_jobs`.
    `needs` keeps only the notices that need that: `"lead"`, `"tender"` or `"nothing"`
    (`NOTICE_NEEDS`); None keeps every one, those written before notices were classed
    included, which read `"unclassed"`. Any other value raises `ValueError`.

    Each dictionary holds `id`, `at`, `job_id`, `round`, `stage`, `step`, `needs`, `to`,
    `text` and `told`. `round`, `stage` and `step` are the round step the notice's job
    records, None where it records none or the notice has no job. `needs` is `"lead"`,
    `"tender"`, `"nothing"` or `"unclassed"`; a notice once told to the queue owner alone
    reads `"tender"`. `told` is the notice's told record (`state`, and `why`, `owner` and
    `copies` where written), None while it is untold. A notice still held for the drive
    of its round is left out until the tick releases it with its settled class.

    Read-only, as `stage_jobs`: an empty tuple with no launch log or a schema before the
    queue; `Busy`, `moxi.store.StoreTooNew` and other read errors as there.
    """
    if needs is not None and needs not in NOTICE_NEEDS:
        raise ValueError(f"needs must be one of {', '.join(NOTICE_NEEDS)}, or None")
    since = _utc_stamp(since, "since")
    found = _queue_read(env, timeout_s, lambda conn: queue_store.notices_since(conn, since))
    return tuple(one for one in found or () if needs is None or one["needs"] == needs)


def _utc_stamp(text: str, name: str) -> str:
    """`text`, an ISO 8601 time with an offset, as the queue stamps times."""
    wanted = f"{name} must be an ISO 8601 time with Z or a numeric UTC offset"
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError) as exc:
        raise ValueError(wanted) from exc
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError(wanted)
    return store.stamp(moment)


def _queue_read(env: Mapping[str, str] | None, timeout_s: float,
                read: Callable[[sqlite3.Connection], Any]) -> Any:
    """`read` of the launch log opened read-only, without migrating it or taking a lock a
    queue writer waits for; None with no launch log or a schema before the queue."""
    db = store.path(env)
    if not db.exists():
        return None
    try:
        conn = core_store.connect_read_only(db, timeout_s=timeout_s)
    except core_store.StoreError:
        if not db.exists():
            return None
        raise
    try:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version > len(store.STEPS):
            raise core_store.StoreTooNew(str(db), version, len(store.STEPS))
        has_queue = conn.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'queue_jobs'"
        ).fetchone()
        if has_queue is None:
            return None
        return read(conn)
    except sqlite3.OperationalError as exc:
        if store._busy(exc):
            raise Busy(f"the launch log is busy: {exc}") from exc
        raise
    finally:
        conn.close()


def _with_levels(rows: tuple[dict[str, Any], ...],
                 open_jobs: Sequence[queue_store.Job]) -> tuple[dict[str, Any], ...]:
    """`rows` with each one's `level` (`stage_jobs`), read from the installed rounds;
    None for every row where that read fails."""
    from moxi.paths import UnfencedTest

    from . import levels_read

    try:
        placed = levels_read.Reader().place(open_jobs)
        by_id = {job.job_id: placed[job.seq].level for job in open_jobs}
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a level unread fails nothing
        by_id = {}
    return tuple({**row, "level": None if row["ended_at"] is not None
                  or row["state"] in queue_store.ENDED else by_id.get(row["job_id"])}
                 for row in rows)


def fork(session_id: str, *, target: str = "terminal", slot: int | str | None = None,
         stamps: Mapping[str, str] | None = None, request_id: str | None = None,
         brief: str | None = None, brief_file: str | None = None,
         handoff_to: str | None = None, warn_at: str | None = None,
         wall_clock_s: int | None = None,
         env: Mapping[str, str] | None = None,
         warn: Callable[[str], None] | None = None) -> LaunchResult:
    """Interface 3, extended by interface 5: fork the session `session_id` (`moxi
    launcher fork`), which may be live, into this terminal, a slot, or a headless run
    (`target`; `slot` names one, else the lowest free one). A headless fork is Claude
    only and may take its own brief, hand-off destination, warning and wall-clock bound.
    Returns the launch's result, whose `session_id` is the fork's: at once for
    Claude Code, and for a Codex fork once its host is ready (a slot launch waits for
    that). Raises a refusal with nothing written: `not-launched`, `no-session-id`,
    `not-catalogued`, `not-yet`, or `bad-value` for a target, slot or stamp it can't take.

    `stamps` are variables set on the fork's environment after the scrub. Each must be
    one a present module lists in its `SESSION_ENV` under its own prefix
    (`MOXI_<MODULE>_`): the prefix says which module owns it. The launcher's and turns'
    are refused, since the launch stamps those itself, and so is `MOXI_COMMS_OPERATOR`,
    which no session may hold. On Linux and macOS a fork into this terminal does not
    return: the process becomes the harness."""
    from . import fork as forks

    result, _ = forks.start(
        session_id, target=target, slot=slot, stamps=stamps, request_id=request_id,
        caller_env=env, warn=warn, brief=brief, brief_file=brief_file,
        handoff_to=handoff_to, warn_at=warn_at, wall_clock_s=wall_clock_s)
    return result


def exit_session(session_id: str, *, dry_run: bool = False,
                 env: Mapping[str, str] | None = None):
    """Interface 3: exit the launch named by session id or request id (`moxi launcher
    exit-session`). A plain harness's launch is ended at once by its process tree;
    Claude Code exits through turns once quiet, and Codex under turns' Codex host exits
    by stopping its host. Returns the verdict (`relaunch.Result`, its
    `data["outcome"]` `exited`, `held`, `at-dialog` or `not-exited`, its `exit_code` the
    verb's); raises a refusal (`catalog.Refused`, `target.NotLaunched` for a session no
    launch holds). A dry run takes the checks and the quiet read and writes nothing."""
    from .exits import exit_session as exit_one

    return exit_one(session_id, dry_run=dry_run, caller_env=env)


def slots_here() -> bool:
    """Interface 3: whether slots run here, as the launcher reads it for a slot
    launch and for a launch row's `when.slot` condition: slots is installed and its
    `supported()` says so. Never
    raises."""
    from .catalog import slots_here as here

    return here()


@dataclass(frozen=True)
class Running:
    """A launch that may be running, as `running` gives it: plain values only.

    `session_id` is the id the launch was last known by (it learns a new one after a
    `/clear` or a compact), else the one it was started with, and None when it never
    learned one. `name` is what the launch is called wherever it is listed
    (`names.shown`), `has_recorded_name` whether the row records a launch name,
    `identity` its comms name or None, `created_at` when its row was written, and `live`
    whether its process runs now. `model` and `effort` are the values
    its row records for those rows, as the command line spells them, None where the
    launch set none. `seat` is the name of the seat preset the launch was made from, None
    for one made from a project preset or none. `round_step` is the round's step the
    launch was made for, `{round, stage, step}` as its row records them (`stage` None for a
    round's own step), None for a launch made for none; `warn_at` is its row's warning
    mark as text (`1x`, `1.5x`, `2x`, `30%`, `off`), None where it records none; `title`
    is the title the user gave its session (`moxi_launcher.names.title`), None for none."""

    request_id: str
    harness: str
    session_id: str | None
    target: str
    slot: str | None
    project_key: str | None
    cwd: str
    name: str
    identity: str | None
    created_at: str
    live: bool
    model: str | None = None
    effort: str | None = None
    seat: str | None = None
    round_step: dict[str, str | None] | None = None
    warn_at: str | None = None
    has_recorded_name: bool = False
    title: str | None = None


def _round_step(value: object) -> dict[str, str | None] | None:
    """A recorded `round_step` as `{round, stage, step}`, each text, `stage` None where it
    is not text; None for a value that is not a table with a text `round` and `step`. Its
    `role` is left out."""
    if not isinstance(value, dict):
        return None
    round_name, stage, step = value.get("round"), value.get("stage"), value.get("step")
    if not isinstance(round_name, str) or not isinstance(step, str):
        return None
    return {"round": round_name, "stage": stage if isinstance(stage, str) else None, "step": step}


def _spelled(value: object) -> str | None:
    """A recorded value as the command line spells it; None for one that sets nothing."""
    return None if value is None or value == "" else str(value)


#: How many launches `running` gives at most when its caller names no `limit`.
_RUNNING_LIMIT = 200


def running(*, live_only: bool = True, limit: int = _RUNNING_LIMIT,
            timeout_s: float = 1.0) -> tuple[Running, ...]:
    """The launches not `failed` that record a process or an endpoint, newest first, at
    most `limit` of them. With `live_only` (the default) only those whose process runs
    now, the look stopping at the `limit`-th; without it the newest `limit`, ended ones
    too, with `live` false.

    Reads the launch log and the process table and nothing else (`live.looked`): the few
    columns of each launch that may run, the system's pids once, a process only for a pid
    that list holds, and the whole rows of the launches it gives alone, whose values give
    each its `round_step` and `warn_at`. `()` when there is no launch log. Raises `Busy`
    when the log is held past `timeout_s` seconds, and `moxi.store.StoreTooNew` when a
    newer launcher wrote it."""
    with store.reading(timeout=timeout_s) as conn:
        if conn is None:
            return ()
        return _running_of(live.looked(conn, live_only=live_only, limit=limit))


def _running_of(found: Iterable[tuple[store.LaunchRow, bool]]) -> tuple[Running, ...]:
    """The `Running` value of each launch of `found`, in its order: each a row with its
    `newest_session_id` (`live.looked`) and whether its process runs."""
    made: list[Running] = []
    for row, is_live in found:
        values = row.values
        made.append(Running(
            request_id=row.request_id, harness=row.harness,
            session_id=row.newest_session_id, target=row.target,
            slot=row.slot, project_key=row.project_key, cwd=row.cwd,
            name=names.shown(row), identity=row.identity, created_at=row.created_at,
            live=is_live, model=_spelled(values.get("model")),
            effort=_spelled(values.get("effort")),
            seat=row.preset_name if row.preset_kind == "seat" else None,
            round_step=_round_step(values.get("round_step")),
            warn_at=_spelled(values.get("warn_at")),
            has_recorded_name=bool(values.get("name")), title=row.title))
    return tuple(made)


def alive(session_id: str, *, timeout_s: float = 1.0) -> bool | None:
    """Interface 5: whether the session `session_id` still runs: the launch that holds the
    id (`store.resolve`, the newest that resumed it) is looked at in the process table as
    `running` looks (`live.alive`). None when no launch holds the id, or there is no launch
    log.

    Reads the launch log and the process table and nothing else. Raises `Busy` when the
    log is held past `timeout_s` seconds, and `moxi.store.StoreTooNew` when a newer
    launcher wrote it."""
    with store.reading(timeout=timeout_s) as conn:
        if conn is None:
            return None
        row = store.resolve(conn, session_id)
    return None if row is None else live.alive(row)


def own_sessions(env: Mapping[str, str] | None = None, *,
                 timeout_s: float = 1.0) -> frozenset[str]:
    """Interface 9: every session id of the launch a process runs in, named by the
    `REQUEST_ENV` stamp in the mapping given (this process's environment when none is):
    each id the launch log holds for that launch (`store.session_ids`: the id minted at
    launch, a resume's, and each learned later), and, when the launch is a run of a
    queued job (`queue_store.of_request`), each id of every run of that job. Empty when
    the stamp is absent or blank, there is no launch log, or no launch holds the request
    id.

    Reads the launch log, at this process's launcher state, and nothing else. Raises
    `Busy` when the log is held past `timeout_s` seconds, and `moxi.store.StoreTooNew`
    when a newer launcher wrote it."""
    rid = ((os.environ if env is None else env).get(REQUEST_ENV) or "").strip()
    if not rid:
        return frozenset()
    with store.reading(timeout=timeout_s) as conn:
        if conn is None:
            return frozenset()
        requests = {rid}
        job = queue_store.of_request(conn, rid)
        if job is not None:
            requests.update(str(run["request_id"]) for run in job.runs
                            if isinstance(run, Mapping) and run.get("request_id"))
            if job.request_id:
                requests.add(job.request_id)
        return frozenset(sid for request in sorted(requests)
                         for sid, _source in store.session_ids(conn, request))


def _result(composition: Composition, request_id: str, session_id: str | None,
            started: targets.Started, warnings: tuple[str, ...],
            base: str | None = None) -> LaunchResult:
    return LaunchResult(
        request_id=request_id, harness=composition.harness, target=composition.target,
        state=started.state, exit_code=started.exit_code, session_id=session_id,
        mode=composition.mode, reason=started.reason, pid=started.pid,
        argv=composition.argv, warnings=warnings,
        line=(started.line or f"launch {request_id} {started.state}")
             + _account_note(composition.values, composition.harness),
        outcome=started.outcome, slot=started.slot, base=base, finding=started.finding,
        slot_made=started.slot_made)


def _stored(row: store.LaunchRow) -> LaunchResult:
    reason = f" ({row.reason})" if row.reason else ""
    return LaunchResult(
        request_id=row.request_id, harness=row.harness, target=row.target,
        state=row.state, exit_code=targets.exit_of(row), session_id=row.session_id,
        mode=row.values.get("mode"), reason=row.reason, pid=row.pid, duplicate=True,
        argv=tuple(row.argv), slot=row.slot,
        line=f"launch {row.request_id} was already made; it is {row.state}{reason}, and "
             "nothing was started again" + _account_note(row.values, row.harness))


def _account_note(values: Mapping[str, object], harness: str) -> str:
    """The printed note when an inherited harness folder lost to account resolution."""
    inherited = values.get(accounts.INHERITED_PROFILE_DIR)
    if not inherited:
        return ""
    account = values.get(accounts.ACCOUNT) or accounts.UNLISTED
    source = values.get(accounts.ACCOUNT_SOURCE) or "account resolution"
    facts = harness_table.built_in().get(harness) or harness_table.known().get(harness)
    variable = facts.own_dir_env if facts is not None and facts.own_dir_env \
        else "CLAUDE_CONFIG_DIR"
    return (f"; inherited {variable} {inherited} not used; account {account} "
            f"from {source}")


__all__ = [
    # keep-sorted start
    "Approval",
    "Busy",
    "ChildMark",
    "CommsOffline",
    "CommsUnanswered",
    "CountAnswer",
    "DeclarationExpired",
    "DeclarationHeld",
    "DeclarationOtherName",
    "DeclarationRefused",
    "DeclarationUnknown",
    "DeclarationUntold",
    "DeclarationUsed",
    "ForkPoint",
    "IdentityRefused",
    "IdentityTaken",
    "KEEP_WARM_ENV",
    "KINDS",
    "LAST",
    "LaunchRequest",
    "LaunchResult",
    "MODEL_PIN",
    "NOTICE_NEEDS",
    "NoDirectory",
    "NotACallerChild",
    "PASSED_WORDS_LEFT_OUT",
    "PASSED_WORDS_UNJUDGED",
    "QUEUE_RUN_ENV",
    "RECYCLE_ON_EXPIRY_ENV",
    "RELAUNCH_ENV",
    "REQUEST_ENV",
    "Refusal",
    "ReplayRequest",
    "Replayed",
    "Report",
    "Reuse",
    "ReuseMismatch",
    "ReuseRefused",
    "Running",
    "SLOTS_ENV",
    "STAMPS",
    "SavedReading",
    "SavedRule",
    "SavedValue",
    "ScratchRecycle",
    "ScratchRoot",
    "SeatName",
    "TAKEN",
    "TURNS_ENV",
    "TypedYes",
    "alive",
    "ask_approval",
    "check",
    "child_comms_name",
    "child_env",
    "end_approval",
    "end_count_wait",
    "exit_code",
    "exit_session",
    "fork",
    "fork_points",
    "free_approval",
    "launch",
    "launch_child",
    "launch_env",
    "launch_kind",
    "launch_kinds",
    "launch_name",
    "leave_count",
    "open_hold",
    "own_sessions",
    "prepare",
    "preview",
    "queue_notices",
    "read_approval",
    "rejoin_count",
    "release_hold",
    "reports_to_it",
    "reuse_mismatch",
    "running",
    "saved_asking",
    "seat_handoff",
    "seat_name",
    "session_roots",
    "settable_rows",
    "slots_here",
    "stage_jobs",
    "start_count",
    "start_skipped",
    "stuck",
    "turn_result_path",
    "typed_yes",
    "usage_state_home",
    "use_approval",
    "wait_report",
    "words_limit",
    # keep-sorted end
]


#: What `wait_report` read (`caller.Report`), and its refusal for a launch no caller's
#: child.
Report = caller.Report
NotACallerChild = caller.NotACallerChild


def launch_child(name: str, *, parent: str | None = None, text: str | None = None,
                 cwd: str | None = None,
                 env: Mapping[str, str] | None = None) -> LaunchResult:
    """Interface 5: launch the child preset `name` for a caller, with `parent` the
    session it is a child of (None: none) and `text` its context, in `cwd` (else the
    parent's folder, else this process's). Mints the child's invocation, set on the
    result; a declined brief, a refused launch or a failed one is the result at once,
    with `end` `declined` or `launch-failed`. Raises `children.ChildRefused` for a child
    that can't run for a caller (`child-no-parent` for a fork or a parent target with no
    parent), with nothing launched (`caller.launch_child`)."""
    return caller.launch_child(name, parent=parent, text=text, cwd=cwd, env=env)


def wait_report(request_id: str, *, timeout_s: float,
                env: Mapping[str, str] | None = None) -> Report:
    """Interface 5: the report of the caller's child launch `request_id`, waited for up to
    `timeout_s`: outcome `passed` with its text, `unchecked` with its text headed by
    turns' unchecked line, `nothing-found`, `failed`, `child-gone` or `pending`. A kept
    end read is acked, so it is read once. Raises
    `NotACallerChild` for a launch `launch_child` did not make (`caller.wait_report`)."""
    return caller.wait_report(request_id, timeout_s=timeout_s, env=env)


@dataclass(frozen=True)
class LaunchedOn:
    """What a launch on another machine did, as `run --machine` prints it: `out`, the lines
    it prints on stdout, `err` those on stderr (the warnings of the words here, then the far
    launcher's own lines), `exit_code`, and `result`, the far launch's (`serve.run_result`),
    None when it was refused there."""

    machine: str
    request_id: str
    exit_code: int
    out: tuple[str, ...] = ()
    err: tuple[str, ...] = ()
    result: Mapping[str, object] | None = None


def launch_on(machine: str, words: Sequence[str], *, brief: str | None = None,
              request_id: str | None = None) -> LaunchedOn:
    """Launch on the recorded machine `machine` with `words` as typed there (`remote`):
    `brief`, when given, is sent as the brief's text, else a `--brief-file` the words name
    is read here; `request_id` resends a launch under its first id. A `--declaration` the
    words give is checked here and marked used by the launch's request id before the
    session, and marked unused again when the far side made nothing (a refusal, or no
    answer before it took the request); it is not sent. Raises the declaration's
    refusals and those of `remote` before and around the session; the far launcher's own
    come back in `err`."""
    from . import remote

    found = remote.machine(machine)
    prepared = remote.run_words(words, found.name)
    declaration, marked = prepared.declaration, False
    if declaration is not None:
        request_id = request_id or uuid.uuid4().hex
        marked = _use_declaration(declaration, request_id)
    try:
        answer = remote.exchange(found, "run", prepared.words,
                                 brief=brief if brief is not None else prepared.brief,
                                 request_id=request_id)
    except remote.AnswerLost:
        raise
    except catalog.Refused:
        if marked:
            _release_declaration(declaration, request_id)
        raise
    warned = tuple(f"warning: {line}" for line in prepared.warnings)
    result = answer.result if isinstance(answer.result, Mapping) else None
    if marked and result is None:
        _release_declaration(declaration, request_id)
    if answer.exit_code != exits.OK or result is None:
        return LaunchedOn(found.name, answer.request_id, answer.exit_code,
                          answer.out, warned + answer.err, result)
    where = str(result.get("target") or "")
    if result.get("slot"):
        where += f" {result['slot']}"
    line = (f"launched on {found.name}: {where}, {result.get('harness')}, request "
            f"{result.get('request_id')}"
            + (f", pid {result['pid']}" if result.get("pid") else ""))
    if result.get("duplicate"):
        line += "; it was launched before under this id, so nothing started again"
    return LaunchedOn(found.name, answer.request_id, answer.exit_code,
                      (line, f"follow it: moxi launcher log --machine {found.name}"),
                      warned + answer.err, result)


def _use_declaration(declaration: str, request_id: str) -> bool:
    """Check `declaration` here for a launch on another machine under `request_id`, and
    mark it used by that launch: True when this marked it, False when that launch had it
    already (a resend). Raises `DeclarationUnknown`, or `DeclarationUsed` when another
    launch used it. The name it is for is not checked: the launch's name is resolved
    there."""
    try:
        conn = store.connect(create=False)
    except core_store.StoreError as exc:
        if isinstance(exc, core_store.StoreTooNew):
            raise
        raise DeclarationUnknown(declaration) from exc
    try:
        found = store.get_declaration(conn, declaration)
        if found is None or found.kind not in store.DECLARE_KINDS:
            raise DeclarationUnknown(declaration)
        if found.request_id == request_id:
            return False
        refused = _allow_refusal(found)
        if refused is not None:
            raise refused
        if found.request_id is None and store.use_declaration(conn, declaration, request_id):
            return True
        now = store.get_declaration(conn, declaration) or found
        raise DeclarationUsed(declaration, now.request_id)
    finally:
        conn.close()


def _release_declaration(declaration: str, request_id: str) -> None:
    """Mark `declaration` unused again: the launch under `request_id` made nothing there."""
    conn = store.connect(create=False)
    try:
        store.release_declaration(conn, declaration, request_id)
    finally:
        conn.close()


def machine_launches(*, limit: int | None = None, before: str | None = None,
                     machine: str | None = None) -> list[dict]:
    """The launches of this machine and of every recorded machine reached by ssh, newest
    first, cut to `limit`, each a row of `listing.FIELDS` naming its machine (None for
    this one); then one item per machine that didn't answer (`answered` false, with its
    `code`, `reason` and `fix`) or isn't reached from here. With `machine`, only that
    machine's launches, and a refusal when it doesn't answer. Raises machines' absence
    and the record's errors."""
    from . import listing, remote

    words = [*(["--limit", str(limit)] if limit is not None else []),
             *(["--before", before] if before is not None else [])]
    if machine is not None:
        found = remote.machine(machine)
        return _rows_of(remote.exchange(found, "log", words), found.name)
    api = remote.machines_api()
    try:
        every = api.machines()
    except api.RecordError as exc:
        raise remote.BadRecord(exc) from None
    here = listing.rows(limit=limit, before=before)

    def ask(found):
        if not found.by_ssh:
            return {"machine": found.name, "answered": False, "code": "not-reached",
                    "reason": "not reached from here (reach none); not asked", "fix": None}
        try:
            return _rows_of(remote.exchange(remote.reachable(api, found), "log", words,
                                            api=api), found.name)
        except catalog.Refused as exc:
            return remote.not_answering(found.name, exc)

    asked = remote.ask_many(every, ask)
    lists = [here, *(item for item in asked if isinstance(item, list))]
    missing = [item for item in asked if isinstance(item, dict)]
    return [*listing.merge(lists, limit=limit), *missing]


def _rows_of(answer, name: str) -> list[dict]:
    """The rows a `log` answer holds, each named `name`; a failed answer raises."""
    from . import remote

    result = answer.result if isinstance(answer.result, Mapping) else {}
    if answer.exit_code != exits.OK or not isinstance(result.get("rows"), list):
        raise remote.NoAnswerThere(name, "; ".join(answer.err))
    return [{**row, "machine": name} for row in result["rows"] if isinstance(row, Mapping)]


def turn_result_path(request_id: str | None = None,
                     env: Mapping[str, str] | None = None) -> Path | None:
    """Interface 4: the latest harness-turn result for `request_id`, or for the launch
    in the current environment when omitted. None when that environment names none."""
    from . import brief

    source = os.environ if env is None else env
    found = request_id or source.get(REQUEST_ENV)
    return brief.result_path(found, env) if found else None

"""The handlers of the launcher's page server.

The reads answer from the launcher's own calls: the catalog (`catalog.offered`'s rows, as
the UI shell's form reads them), the presets file checked (`presets.check`), the launch
form's values (`presets.layered`), the launch
log (`store.log`), the runs with their events (`store.runs`, `store.run_events`), the
past-sessions list (`resume.sessions`, or one entry of it by session or request id), a session's
state (`state.state`, or `state.of_launch` for every live launch), the places the page
server's own actor last
launched in (`store.places`), where a launch may run now (slots' `list_slots`, joined
with the launch log, its park entries and read-only crash discovery) and the session name a launch would take (`names`). Each holds `busy("read")` for its own length only.

**A live launch** is one not `failed` whose process runs now: `moxi.proc.alive` on the pid
and start time its row recorded, or, with no pid, on the endpoint that claimed it
(`live.alive` and `live.live`, which this module imports and offers under its own name). That
read costs what runs, not what ever ran: a few columns of each launch that may run, the
system's pids once, a look at a process only for a pid listed there, and the whole rows of
the live launches alone; it asks turns nothing, so the `sessions` topic can gather it
every few seconds; the past-sessions list, which asks turns
about each entry, is read only when the page asks for it. A live launch whose state can't
be read (a keep-warm launch's cache read failing, say) is marked `unreadable` in its own
entry, naming only the exception's class, and the other entries still stand.

**The stream** carries three topics, `sessions` (every live launch's state), `launches`
(the newest page of the launch log) and `running` (the launches running now, as Home's
Sessions row reads them), each built by a `Snapshot` of its own, which publishes only
when its value changed. One poller feeds all three: an asyncio task started by the first
call of the stream route or of `/api/running`, living for the rest of the process. Every
`TICK` seconds it reads the launch log's data version, and asks each topic for a rebuild
when it moved, or when `REGATHER` seconds have passed without one: a session's process
ending writes nothing to the log, nor does a spawning row turning stale. The topics
`sessions` and `running` of one rebuild share one read of the live launches
(`_LiveRows`). The poller is not a request, a stream or a busy hold, so it never delays
the server's idle exit. It survives every exception: a failure is logged once per class
and the next tick reads again.

**The launches running now** (`/api/running` and the topic `running`) are `api.running`'s,
each with where it runs, its folder sent as the last segment of its directory and never
as a path. Over each the feed lays the facts its joiner kept for that request id and
session (`joiner`): its cache, what it waits on, whether keep-warm covers it, when
keep-warm's next nudge is due (`next_keep_alive_at`, set only while covered), and its
session's latest message. A launch with none kept has `cache`, `waits`, `activity` and
`next_keep_alive_at` null and `covered` false. The read costs one look at the launch log
and at the processes, as the `sessions` topic's does, and asks no other module:
the joiner reads the other modules on a task of its own, started with the poller, which
the poller never awaits, and its pass asks the topic for a rebuild when it ends. The
first call of `/api/running` waits for the first pass, for at most `FIRST_JOIN_WAIT_S`
seconds, so a page server that has just started answers with the joined facts when that
pass is quick.

**The launch form** is filled from `/api/form`: the value each row offered for a harness
takes from the shipped defaults, `[defaults]` and at most one preset, as `presets.layered`
lays them for `resolve`, so the form and the launch can't disagree. Beside the rows it names the command a
launch of that harness composes in each place it may run (`presets.mode_of`), which is
what a row's `modes` are matched with. A brief or standing
instructions that `[defaults]` or the preset writes inline is named `withheld`, and its
text is not sent. A preset that can't be laid for the harness is answered with no rows and
the resolver's refusal. For a harness with several listed accounts (`moxi.accounts`) it
names each by name, and the one a launch that sends no `account` resolves to, as the
launch order lays it (`accounts.pin_id`, else the list's default): the form picks another
by sending its id, and a form that leaves the pick alone sends none.

**The session name** is read from `/api/name`, which renders the name template for the
project, seat, model and comms name the form holds now, as a launch that sets no `name`
is named. With `template` it renders that text, unsaved, and answers the save check's
refusal, or what saving it writes: a launcher setting's key and value, `name.template`,
or with `keep=project` the whole `name.templates` table with the project's entry set.
No route here writes it: the page saves through the UI shell's own settings route, the
one place a setting locked for a run of the shell is refused.

**What an earlier launch was asked for** is read from the sources a launch records
(`request_of`): the values its own request gave, apart from what its preset and the
defaults gave, in the shape a launch request has. `/api/last` hands the newest launch's
back for the form to start filled with, without the rows a launch never takes from an
earlier one (the place, the first turn, where it runs, the name). `/api/recents` lists
the newest three launches that asked for different requests, and `/api/recent` resolves
one's request with where the page would run it now, as `/api/preview` does but with no
ticket, so what the page shows of a recent is what running it again runs. The launches
are those of the seat the query names, else of its project, else of its folder, and a
project's or a folder's never include a seat's.

**The comms identity `/api/last` hands back is not the newest launch's own.** It is
answered apart from the values, once for each harness (`identities`), so the form fills
the one for the harness it is drawn for, whatever harness the newest launch ran. For a
harness it is the name of the newest launch of that harness that bound one, skipping one
still spawning, where a project's launches include those made through its seats, even
when comms reports that name retired, and its scope is always the empty one, which comms
reads as global: a project scope is never carried. Each carries comms' refusal of a
launch under it, if any (a retired name's among them), so the page shows the name with
why it can't launch, and a note when a live session holds the same name in a project
scope. With no such name, and for any
harness but Codex, it is the default (`default_identity`): on a seat named for one of
its project's agents that sets no identity, the seat's own name; else a project of kind
`agent`'s own key; else the project's `lead`; else `<key>-lead`, only when comms lists
that name. With no launch at all the answer has no `at` and no values, only the
identities.

**Presets from the page** are read with child origins, sparse customization seeds and
attachments. `/api/child-preset` writes a user definition, `/api/child-preset-remove`
removes it, and `/api/child-attachment` saves or detaches one nested table. The generated
catalog data includes child and report specs, disabled not-yet choices and the catalog
rows each start mode accepts. `/api/preset` writes a seat or project and may carry its
attachment changes in the same locked edit; `/api/preset-remove` takes one out. A save sends the rows set and the rows
cleared; a row it names in neither keeps what the file holds, an inline brief or
instructions byte for byte, since the page is never sent that text. It sends the table
as the page read it (`was`), and a table that differs on disk now is refused
`preset-changed` with the rows that differ; with no `was` the preset is new, and a name
its kind holds is refused `preset-exists`. A save the check refuses answers every
problem the complete candidate file meets and writes nothing; one it takes answers the warnings and the
preset as the file now holds it, spelled as `/api/presets` spells it.

**A launch from the page** goes in two steps. The request carries the whole form: each
field showing a value in `values`, each shown empty in `leave_out`. Each value is read as
typed, as the command line reads it: it becomes its row's option and goes through
`catalog.parse` for the launch's harness. Then each row is compared, by value, with what the
layers give it (`presets.layered`): a value equal to it is dropped, so the row keeps its
layer as its source, and a leave-out of a row the layers leave at its shipped default is
dropped, since nothing is there to remove. What is left is typed, or left out, as on the
command line with `--leave-out`. A row typed in a group of rows that exclude each other
(the place rows, a text's two spellings) makes the group's other values typed too, so two
of them are refused. A launch writes nothing to the presets file. `/api/preview` answers
`api.preview`'s composition and the rows left out beside every
refusal `api.check` finds, and, for a launch not in a terminal, whether this server's
environment, which the launch job would start it with, holds a credential that takes
precedence over the settings' `apiKeyHelper` (a refusal on the row `settings`), and
whether the command is on that environment's PATH (a refusal `not-found` naming that
PATH). A launch that names no directory, project or scratch is
refused `no-cwd`: the server's own directory means nothing to the user. When nothing
refuses it and its target isn't `terminal`, the preview issues a ticket: `<request
id>.<expiry>.<hmac>`, an HMAC-SHA256 over the request as sent, its request id and its
expiry, with a 32-byte key kept in `STATE/page.key` (0600, made at first use), living
`page.launch_wait_s` seconds. A preset opened by address sends its form version, and
Run again on an address sends the resolution shown in its card. The preview refuses a
changed answer and binds the accepted resolution to its ticket. A terminal launch gets
the `moxi launcher run` command to copy instead, with `--leave-out ROW` for each row left out: the page never runs one, since
it would take the server's place.

`/api/launch` takes the request and its ticket. A ticket not issued for exactly this
request, its `filled` included, is refused `bad-ticket`, an old one `expired`. It compares the rows with the layers
again, as the presets file is now, and writes the request file
(`STATE/runs/<request id>.request.json`, 0600, made only if it is not there) and spawns
`moxi-launcher-job launch <request id>` detached, then answers 202 with the status path
`/api/launches?request=<request id>`, which shows the launch's row once it is written
(with `slot_made` true when slots made a new slot for it), or the refusal the job recorded
before it. When the ticket binds a resolution, both the page server and the job check
it against the values they resolve. A ticket used a second time is a 409, whether its
request file is still there or the launch log already knows its id.

`/api/resume` takes a session id, a slot in place of the launch's own, a brief or a brief
file (an absolute path), sent as the resumed session's first turn, and `plain`, which Home's
`Continue the last session` sends with an empty box: a resume with no first turn, which a
`go` launch takes too. It answers the
refusals a resume meets before anything runs, as `moxi launcher resume` words them: no
launch holds the id, the launch ran headless (nothing to resume it into), it has no session
id, its harness is no longer launched, its session is live now (liveness read at the call),
its liveness can't be read, the brief doesn't fit (both given, none for a `go` launch that
is not `plain`, one under `with:<identity>`), or a relaunch, exit or recycle under way owns it (an open run
whose job still runs). A launch that ran in a terminal is not resumed here: the
answer is the `moxi launcher resume <id>` command to copy, with its `--brief` or
`--brief-file`, or `--plain` for a `plain` resume with neither, since run here it would
take the server's place. A slot launch is resumed by the same detached job as a launch: a request
file whose act is `resume`, under a new request id that becomes the new launch's, and a 202
with the status path holding that id. What the resume meets later (a run opened since, a
slot slots won't give, another resume of the session starting first) the job records as it
records a launch's refusal.

`/api/cloud-start` starts a session in the cloud through cloud's start API, the one way the
launcher reaches cloud: `moxi.modules.load("cloud", interface=1)`, asked only when
`modules.available` says cloud is installed, never an import. `/api/targets` says
`cloud_offered` exactly when that load succeeds. The body names one place, a project's key
or a folder (`~` expanded, a relative path refused); scratch, two places and none are
refused before cloud is asked. The text in the box goes as the task, and an empty box as
none. cloud is always asked for a link (`how="link"`), so the route never waits on a
session it starts itself. The answer is every line cloud gave, in its order, then the link
when it started, or cloud's refusal as `cloud-refused`. `Started` and its lines are read by
attribute, each missing one as empty, so a field cloud adds later changes nothing here. A
cloud start is no launch: nothing goes in the launch log.

Where cloud loads at interface 2, `/api/targets` says `cloud_notes_offered`, and
`/api/cloud-notes` passes on what cloud's `notes_choices` answers for the line's place (read
by `cloud_place`, refused as the start refuses it), in cloud's order, each field read by
attribute. It is not the gateway's, since it names other projects. A start's `notes` and
`own_notes` go to cloud's `start` only where cloud loads at interface 2, and are refused as
`no-cloud-notes` before `start` is called where it doesn't; a body with neither is the
interface 1 start. cloud checks each name and refuses one it can't give.

A handler cuts each answer to its route's declared keys, and turns any failure it did not
expect into `state` `error` with a fixed `detail` naming only the exception's class, so no
message text, which may hold a path, reaches the browser. The class and its traceback are
logged once. A query the read can't take (a `before` that is not a time, a `limit` under
1, `request` with paging, `session` with anything else) is refused (422) with what to
send instead.

Like `page`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager, suppress
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from moxi import accounts as core_accounts
from moxi import aio, files, modules, paths, proc
from moxi import store as core_store
from moxi.config import ConfigError
from moxi.paths import Layout

# keep-sorted start
from . import accounts
from . import agent_names
from . import api
from . import catalog
from . import children
from . import counting
from . import first
from . import identity
from . import job
from . import joiner
from . import key_helper
from . import launch_resolution
from . import listing
from . import names
from . import parks
from . import presets
from . import queue
from . import queue_store
from . import relaunch
from . import resume as resuming
from . import settings
from . import slots
from . import state
from . import store
from . import target
from . import targets
from . import tick
from . import waiter
from .compose import common
from .live import ENDED
from .live import alive
from .live import live
from .page import LAUNCH
from .page import LIMIT
from .page import RUN
from .resume import sessions as past_sessions
# keep-sorted end

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"the launcher's page server needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: The detail of a read that failed in a way it did not expect.
UNEXPECTED = "the launcher's page server hit an unexpected error ({}); its log has the details"
#: What a live launch's entry says when its state could not be read.
UNREADABLE = ("the launcher could not read this session's state ({}); the page server's log "
              "has the details")
#: The catalog rows whose text a preset's values never send: a brief or standing
#: instructions written inline.
WITHHELD = presets.INLINE_TEXT
#: The run event detail keys never sent: a notice's whole text, which the run's other
#: events already describe; a pane's id, which a run is never sent with; and the path of a
#: saved screen, which the detail's text can't mark as a path.
EVENT_CUT = ("text", "pane_id", "capture")
#: The stream's topics.
TOPICS = ("sessions", "launches", "running", "queue")
#: The facts of a running launch that are read beyond the launch log, each as it is when
#: none was read.
UNJOINED = {"cache": None, "waits": None, "covered": False,
            "activity": None, "next_keep_alive_at": None}
#: Seconds between the poller's reads of the launch log's data version, which moves at
#: every write to the log.
TICK = 1.0
#: Seconds after which the poller gathers both topics again though the log has not moved:
#: a session's process ending, or a run's job going, writes nothing to it.
REGATHER = 5.0
#: Seconds the first call of `/api/running` waits for the feed's first join pass to end.
FIRST_JOIN_WAIT_S = 3.0
#: Seconds the list of the harnesses whose program is found is kept before it is looked
#: up again: the `running` topic is gathered every few seconds.
INSTALLED_KEEP_S = 60.0

log = logging.getLogger("moxi.launcher.page")

_logged: set[tuple[type, str | None]] = set()
_logged_lock = threading.Lock()


def _log_once(err: BaseException, what: str, *, with_traceback: bool = True) -> None:
    """Log one traceback per exception type, or one type-only line per operation and type."""
    kind = type(err)
    key = (kind, None if with_traceback else what)
    with _logged_lock:
        first = key not in _logged
        _logged.add(key)
    if first:
        log.error("%s (%s)", what, kind.__name__, exc_info=err if with_traceback else None)


def _failed(err: BaseException, what: str, **empty: Any) -> dict[str, Any]:
    _log_once(err, what)
    return {"state": "error", "detail": UNEXPECTED.format(type(err).__name__), **empty}


def _up(**answer: Any) -> dict[str, Any]:
    return {"state": "up", "detail": None, **answer}


# -- spelling values as the command line does ---------------------------------------------


def spelled(value: object) -> str | None:
    """A scalar value as the command line spells it: `true`/`false`, a number's digits,
    a string as it is; None for a value that sets nothing (None or "")."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _value_of(row: catalog.Row | None, value: object) -> tuple[str | None, list[str] | None]:
    """`(value, items)` for one value of `row`: a list row's items, any other's spelling
    (`presets.spelling`). A switch with an optional value that is off spells nothing."""
    return presets.spelling(row, value)


# -- /api/catalog ---------------------------------------------------------------------------


def _available() -> Callable[[str], bool]:
    # Looked up at each call, so it answers for the modules installed now.
    return slots.links


def _offered_values(row: catalog.Row, available: Callable[[str], bool],
                    harness: str) -> tuple[list[str] | None, list[str]]:
    """The words of `row` this install offers, and a note for each it doesn't: an `enum`
    value whose own modules are absent, or whose condition does not hold here. A value
    that needs only another row's value (a target) stays; the launch's check refuses it
    with its own words."""
    if not row.values:
        return None, []
    words, notes = [], []
    for word in row.values:
        need = row.when.get(word)
        missing = need is not None and (
            not all(available(module) for module in need.requires)
            or (need.condition is not None
                and catalog.CONDITIONS[need.condition](harness) is not None))
        if missing:
            notes.append(f"{word} is not offered here: {need.refused}")
        else:
            words.append(str(word))
    return words, notes


def _answer(row: catalog.Row, available: Callable[[str], bool], harness: str,
            target: str | None, notes: list[str]) -> dict[str, Any]:
    """Whether `row` is offered for a `harness` launch on `target` (None: the file's
    `links`, `catalog.not_offered`), as the form reads it: `needs_absent`, `shown`, and
    `note`, the reason it isn't offered, else `notes` on its values."""
    why = catalog.not_offered(row, available, harness, target)
    return {"needs_absent": why is not None,
            "shown": why is None and all(available(module) for module in row.shown_with),
            "note": why[0] if why is not None else ("; ".join(notes) or None)}


def field(row: catalog.Row, available: Callable[[str], bool], harness: str) -> dict[str, Any]:
    """One catalog row as the UI shell's form reads it, for a `harness` launch. A row
    whose catalog entry has no `label` is called by its name, the underscores as spaces.
    A row this install doesn't offer for the harness, or one a plain harness's launch
    can't carry, is marked `needs_absent` with the reason in `note`: the answer for a
    target no mode names its own `links` for. `targets` holds, by launch target of the
    harness (`catalog.launch_targets`), each target's answer that differs from it."""
    values, notes = _offered_values(row, available, harness)
    answer = _answer(row, available, harness, None, notes)
    by_target = {}
    for target in catalog.launch_targets(harness):
        there = _answer(row, available, harness, target, notes)
        if there != answer:
            by_target[target] = there
    default, items = _value_of(row, row.default)
    return {
        "name": row.name, "type": row.type, "doc": row.doc,
        "default": default, "value_items": items,
        "values": values, "items": row.items,
        "flag": row.option, "since": row.since,
        "repeatable": row.repeatable, "optional_value": row.optional_value,
        "hidden": row.hidden, "posture": row.posture,
        # The form reads one module's name; a row needing several says so in `note`.
        "requires": row.requires if isinstance(row.requires, str) else None,
        "needs_absent": answer["needs_absent"],
        "note": answer["note"],
        "group": row.group, "sub": row.sub,
        "label": row.label or row.name.replace("_", " ").capitalize(),
        "danger": list(row.danger),
        "asks_less": list(catalog.marks(row)) if row.settable else None,
        "carry": row.carry, "modes": list(row.modes),
        "shown": answer["shown"],
        "typed": row.typed_with is None or available(row.typed_with),
        "not_yet": [],
        "targets": by_target,
    }


def child_field(name: str, spec: children.KeySpec) -> dict[str, Any]:
    """One child `KeySpec` in the catalog field shape used by the page form."""
    default, items = presets.spelling(None, spec.default)
    return {
        "name": name, "type": spec.kind, "doc": spec.doc,
        "default": default, "value_items": items,
        "values": list(spec.values) or None, "items": spec.items,
        "flag": None, "since": None, "repeatable": False,
        "optional_value": False, "hidden": False, "posture": False,
        "requires": None, "needs_absent": False, "note": None,
        "group": spec.group, "sub": None,
        "label": spec.label or name.replace("_", " ").capitalize(),
        "danger": [], "asks_less": [catalog.ANY_VALUE], "carry": True, "modes": [],
        "shown": True, "typed": True,
        "not_yet": sorted(children.NOT_YET.get(name, ())), "targets": {},
    }


def child_keys() -> dict[str, Any]:
    """The fields of every key a child preset takes, of its report, of the tables it holds
    (`children.TABLES`) and of the rows it takes in a form of its own
    (`children.ROW_FORMS`), the same for every harness."""
    return {"definition_fields": [child_field(name, spec) for name, spec in children.KEYS.items()],
            "report_fields": [child_field(name, spec)
                              for name, spec in children.REPORT_KEYS.items()],
            "table_fields": [child_field(name, spec)
                             for name, spec in children.TABLES.items()],
            "list_forms": [child_field(name, spec)
                           for name, spec in children.ROW_FORMS.items()]}


#: The note a child key a fork leaves unused carries on the page.
_UNUSED_FOR_FORK = "unused for a fork"


def child_fields(harness: str, available: Callable[[str], bool]) -> dict[str, Any]:
    """The generated definition, attachment, report, table, list-form and catalog fields
    for children.

    A start's list holds the catalog rows that start takes, none named as a child key, and
    for a fork each key it leaves unused (`children.FORK_UNUSED`), shown off with the note
    `unused for a fork`: the form draws that descriptor in the key's place."""
    keys = child_keys()
    definition, report = keys["definition_fields"], keys["report_fields"]
    attachment = [entry for entry in definition if entry["name"] != "from"]
    rows = [row for row in (*catalog.launcher(), *catalog.load(harness))
            if row.settable and row.name not in children.KEYS]
    fresh = [field(row, available, harness) for row in rows]
    fork = [field(row, available, harness) for row in rows
            if row.fork == "own" or row.name in children.FORK_ROWS]
    fork += [{**entry, "needs_absent": True, "note": _UNUSED_FOR_FORK}
             for entry in definition if entry["name"] in children.FORK_UNUSED]
    return {"definition_fields": definition, "attachment_fields": attachment,
            "report_fields": report, "table_fields": keys["table_fields"],
            "list_forms": keys["list_forms"],
            "rows_by_start": {"fork": fork, "fresh": fresh}}


def fields(harness: str, available: Callable[[str], bool]) -> list[dict[str, Any]]:
    """Every row a user may set for a `harness` launch, the launcher's then the harness's,
    in catalog order, with those this install doesn't offer marked so."""
    rows = [*catalog.launcher(), *catalog.load(harness)]
    return [field(row, available, harness) for row in rows if row.settable]


def _usage_signins(harness: str | None) -> Mapping[str, Any]:
    """Stored sign-in states from usage's interface 15, or empty when unavailable."""
    if not _available()("usage"):
        return {}
    found = modules.load("usage", interface=15)
    if not found.ok or found.api is None:
        return {}
    try:
        return found.api.signin_states(harness=harness)
    except Exception as exc:  # noqa: BLE001 -- unread sign-in leaves the field null
        _log_once(exc, "reading account sign-in states from usage failed")
        return {}


def read_accounts(call: Any) -> dict[str, Any]:
    """`GET /api/accounts`: each listed account (configured or implicit), with its
    stored sign-in state from usage when usage offers interface 15 and a read exists."""
    harness = call.query.get("harness")
    with call.busy("read"):
        try:
            listed = [row for row in core_accounts.listed(harness)
                      if row.harness in catalog.HARNESSES]
            signins = _usage_signins(harness)
            rows = []
            for row in listed:
                status = signins.get(row.id)
                rows.append({
                    "id": row.id,
                    "harness": row.harness,
                    "name": row.name,
                    "default": bool(row.default),
                    "configured": bool(row.configured),
                    "signin_state": None if status is None else str(status.state),
                    "signin_reason": (None if status is None or status.reason is None
                                      else str(status.reason)),
                })
        except Exception as exc:  # noqa: BLE001 -- page route never raises on unexpected errors
            return _failed(exc, "reading accounts failed", accounts=[])
        return _up(accounts=rows)


def read_catalog(call: Any) -> dict[str, Any]:
    """`GET /api/catalog`: per harness, the rows a launch may set; and the keys a child
    preset takes, which Home's preset sheet types a child's table by whatever harness it
    runs on."""
    with call.busy("read"):
        try:
            from moxi.harnesses import display_name

            available = _available()
            harnesses = [{"name": harness,
                          "fields": fields(harness, available),
                          "child": child_fields(harness, available)
                          if children.runs_children(harness) else None}
                         for harness in catalog.HARNESSES]
            harness_names = {name: display_name(name)
                             for name in catalog.HARNESSES}
        except Exception as exc:
            return _failed(exc, "reading the catalog failed", harnesses=[], harness_names={},
                           child_keys=None)
        return _up(harnesses=harnesses, harness_names=harness_names, child_keys=child_keys())


# -- /api/presets ---------------------------------------------------------------------------


def _child_values(values: Mapping[str, object]) -> list[dict[str, Any]]:
    out = []
    for name, value in values.items():
        if name == "report" and isinstance(value, Mapping):
            for report_name, report_value in value.items():
                shown, items = presets.spelling(None, report_value)
                out.append({"name": f"report.{report_name}", "value": shown,
                            "items": items})
        else:
            shown, items = presets.spelling(None, value)
            out.append({"name": name, "value": shown, "items": items})
    return out


def _attachment(name: str, values: Mapping[str, object]) -> dict[str, Any]:
    return {"name": name, "values": _child_values(values)}


def _preset(preset: presets.Preset, *, listed: bool) -> dict[str, Any]:
    harness = preset.harness if isinstance(preset.harness, str) else None
    rows = []
    for name, value in preset.values.items():
        found = catalog.row(harness, name) if harness in catalog.HARNESSES else (
            catalog.launcher().rows.get(name))
        if name in WITHHELD:
            shown, items = None, None
        else:
            shown, items = _value_of(found, value)
        rows.append({"name": name, "value": shown, "items": items})
    return {"kind": preset.kind, "name": preset.name, "harness": harness, "values": rows,
            "children": [_attachment(name, values)
                         for name, values in preset.children.items()],
            "listed": listed}


def _child_summary(cat: children.Catalogue, found: presets.Presets,
                   name: str) -> dict[str, Any]:
    attached = int(name in found.default_children) + sum(
        int(name in preset.children) for preset in found.all())
    if name in cat.conflicts:
        return {"name": name, "origin": "conflict: " + ", ".join(cat.conflicts[name]),
                "user": False, "shadows": None, "from": None, "attachments": attached,
                "values": [], "copy": [], "edit": []}
    saved = cat.saved(name)
    user = name in cat.user
    shadows = cat.modules[name].origin if user and name in cat.modules else None
    seeds = children.customization(cat, name) if not user else {"copy": {}, "edit": {}}
    return {"name": name, "origin": saved.origin, "user": user, "shadows": shadows,
            "from": saved.values.get("from"), "attachments": attached,
            "values": _child_values(saved.values),
            "copy": _child_values(seeds["copy"]), "edit": _child_values(seeds["edit"])}


def _file_problem(err: ConfigError) -> dict[str, Any]:
    return {"where": "file", "key": err.key if isinstance(err.key, str) else None,
            "problem": str(err.problem), "hint": str(err.fix), "code": "bad-file",
            "level": presets.ERROR}


def read_presets(call: Any) -> dict[str, Any]:
    """`GET /api/presets`: every seat and project preset, and what is wrong with each. A
    presets file that can't be read is one problem, `where` `file`."""
    with call.busy("read"):
        try:
            try:
                found = presets.read()
            except ConfigError as exc:
                return _up(presets=[], children=[], default_children=[],
                           problems=[_file_problem(exc)])
            problems = presets.check(available=_available(), presets=found)
            cat = children.Catalogue.of(found.children)
            return _up(presets=[_preset(p, listed=found.is_listed(p.kind, p.name))
                                for p in found.all()],
                       children=[_child_summary(cat, found, name) for name in cat.names()],
                       default_children=[_attachment(name, values)
                                         for name, values in found.default_children.items()],
                       problems=[p.as_json() for p in problems])
        except Exception as exc:
            return _failed(exc, "reading the presets failed", presets=[], children=[],
                           default_children=[], problems=[])


def read_agent_names(call: Any) -> dict[str, Any]:
    """`GET /api/agent-names`: each project preset's comms name sequence in order through
    one free name past `next` (`running`, `taken`, `next`, `then`) and each seat preset's
    held state (`running`, `taken`, `free`), from one comms read bounded at
    `agent_names.COMMS_TIMEOUT_S`. Falls back to this launcher's own live launches with
    `checked` false when comms does not answer; answers no names without comms.

    With `project` or `name` in the query, it answers only `asked`: the names of a project
    preset as the side sheet has it, saved or not (`agent_names.listed`), with `projects`
    and `seats` empty. `asked` is null without that query, without comms, and for a preset
    with no sequence."""
    query = call.query
    project, name = query.get("project"), query.get("name")
    with call.busy("read"):
        try:
            avail = _available()
            if not avail("comms"):
                return _up(comms=False, checked=False, projects=[], seats=[], asked=None)
            try:
                found = presets.read()
            except ConfigError:
                found = None
            if project is not None or name is not None:
                listed = agent_names.listed(found, project=project, name=name,
                                            available=avail)
                return _up(comms=True,
                           checked=listed is not None and listed.sequence.checked,
                           projects=[], seats=[],
                           asked=None if listed is None else listed.as_json())
            if found is None:
                return _up(comms=True, checked=False, projects=[], seats=[], asked=None)
            snap = agent_names.snapshot(found, available=avail)
            return _up(
                comms=snap.comms,
                checked=snap.checked,
                projects=[seq.as_json(name) for name, seq in snap.projects],
                seats=[seat.as_json() for seat in snap.seats],
                asked=None,
            )
        except Exception as exc:
            return _failed(exc, "reading the agent names failed",
                           comms=False, checked=False, projects=[], seats=[], asked=None)


# -- /api/preset and /api/preset-remove ---------------------------------------------------


def _was(body: Mapping[str, Any]) -> dict[str, Any] | None:
    """The table the page read, from a save's or a removal's `body`: `was`, with each row
    `was_rows` names that `was` doesn't carry as `presets.UNSPELLED`; None with no
    `was`."""
    if "was" not in body:
        return None
    was: dict[str, Any] = dict(body.get("was") or {})
    for name in body.get("was_rows") or ():
        was.setdefault(name, presets.UNSPELLED)
    return was


def _child_map(body: Mapping[str, Any], key: str) -> dict[str, Mapping[str, object]]:
    """`body[key]`, a JSON object of child name to table sent as text, with each table
    typed; empty when `body` has no `key`. Text that is not such an object is the
    request's fault, so it is the server's 400 naming `key`, not a refusal."""
    text = body.get(key)
    if text is None:
        return {}
    try:
        parsed = json.loads(text)
    except ValueError:
        raise lb.BadRequest(key, "not JSON") from None
    if not isinstance(parsed, dict):
        raise lb.BadRequest(key, "not a JSON object")
    for name, values in parsed.items():
        if not isinstance(values, dict):
            raise lb.BadRequest(f"{key}.{name}", "not a table")
    return {str(name): _structured_child_values(values) for name, values in parsed.items()}


def _structured_child_values(values: Mapping[str, object]) -> dict[str, object]:
    """A page child table with catalog spellings parsed to the library's typed form."""
    own = {key: value for key, value in values.items()
           if key in children.KEYS or key == "report"}
    raw = {key: value for key, value in values.items()
           if key not in children.KEYS and key != "report" and isinstance(value, str)}
    typed = presets.typed_child_values(raw) if raw else {}
    for key, value in values.items():
        if key not in children.KEYS and key != "report" and not isinstance(value, str):
            typed[key] = value
    return {**own, **typed}


def _saved(**answer: Any) -> dict[str, Any]:
    return {"refused": None, "rows": [], "changed": False, "preset": None, "problems": [],
            **answer}


def saved_preset(body: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/preset`'s answer for the page's `body`: the preset saved (`presets.save`),
    new when `body` has no `was`, or the refusal, with the rows that differ for
    `preset-changed` and every problem for a refusal of the check."""
    was = _was(body)
    try:
        saved = presets.save(str(body["kind"]), str(body["name"]),
                             body.get("values") or {}, body.get("cleared") or [], was,
                             create=was is None, old_name=body.get("old_name") or None,
                             start_from=body.get("start_from") or None,
                             child_values=_child_map(body, "children"),
                             detached_children=body.get("detached_children") or (),
                             was_children=(_child_map(body, "was_children")
                                           if "was_children" in body else None),
                             available=_available())
    except presets.Unsaved as exc:
        return _saved(refused=_refusal(exc), problems=[p.as_json() for p in exc.problems])
    except presets.PresetChanged as exc:
        return _saved(refused=_refusal(exc), rows=list(exc.rows))
    except REFUSALS as exc:
        return _saved(refused=_refusal(exc))
    try:
        listed = presets.read().is_listed(saved.preset.kind, saved.preset.name)
    except ConfigError:
        listed = saved.preset.values.get(presets.LISTED) is not False
    return _saved(changed=saved.changed, preset=_preset(saved.preset, listed=listed),
                  problems=[p.as_json() for p in saved.warnings])


def save_preset(call: Any) -> dict[str, Any]:
    """`POST /api/preset`: one seat or project preset written to the presets file."""
    with call.busy("preset"):
        try:
            return saved_preset(call.body)
        except lb.BadRequest:
            raise
        except Exception as exc:
            return _saved(refused=_unexpected(exc, "a preset save from the page failed"))


def removed_preset(body: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/preset-remove`'s answer for the page's `body`: the preset taken out
    (`presets.remove`), or the refusal, with the rows that differ for
    `preset-changed`."""
    try:
        presets.remove(str(body["kind"]), str(body["name"]), was=_was(body))
    except presets.PresetChanged as exc:
        return {"refused": _refusal(exc), "rows": list(exc.rows)}
    except REFUSALS as exc:
        return {"refused": _refusal(exc), "rows": []}
    return {"refused": None, "rows": []}


def remove_preset(call: Any) -> dict[str, Any]:
    """`POST /api/preset-remove`: one seat or project preset taken out of the presets
    file."""
    with call.busy("preset"):
        try:
            return removed_preset(call.body)
        except Exception as exc:
            return {"refused": _unexpected(exc, "a preset removal from the page failed"),
                    "rows": []}


def _child_saved(**answer: Any) -> dict[str, Any]:
    saved = _saved(**answer)
    saved.pop("preset")
    saved.setdefault("child", None)
    return saved


def saved_child_preset(body: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/child-preset`'s answer for one structured child-definition save.

    As for a seat or project save, a body without `was` creates a new table and refuses
    a name already present instead of merging into it without an optimistic token.
    """
    name = str(body["name"])
    was = (_structured_child_values(body.get("was") or {})
           if "was" in body else None)
    try:
        saved = presets.save_child(
            presets.ChildTable.definition(name),
            _structured_child_values(body.get("values") or {}),
            body.get("cleared") or (), was,
            create=was is None, available=_available())
    except presets.Unsaved as exc:
        return _child_saved(refused=_refusal(exc),
                            problems=[problem.as_json() for problem in exc.problems])
    except presets.PresetChanged as exc:
        return _child_saved(refused=_refusal(exc), rows=list(exc.rows))
    except REFUSALS as exc:
        return _child_saved(refused=_refusal(exc))
    found = presets.read()
    cat = children.Catalogue.of(found.children)
    return _child_saved(changed=saved.changed, child=_child_summary(cat, found, name),
                        problems=[problem.as_json() for problem in saved.warnings])


def save_child_preset(call: Any) -> dict[str, Any]:
    """`POST /api/child-preset`: one top-level child definition written."""
    with call.busy("preset"):
        try:
            return saved_child_preset(call.body)
        except Exception as exc:
            return _child_saved(refused=_unexpected(exc, "a child preset save failed"))


def removed_child_preset(body: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/child-preset-remove`'s answer for one user child definition removal."""
    try:
        presets.remove_child(presets.ChildTable.definition(str(body["name"])),
                             was=(_structured_child_values(body.get("was") or {})
                                  if "was" in body else None),
                             available=_available())
    except presets.Unsaved as exc:
        return {"refused": _refusal(exc), "rows": [],
                "problems": [problem.as_json() for problem in exc.problems]}
    except presets.PresetChanged as exc:
        return {"refused": _refusal(exc), "rows": list(exc.rows), "problems": []}
    except REFUSALS as exc:
        return {"refused": _refusal(exc), "rows": [], "problems": []}
    return {"refused": None, "rows": [], "problems": []}


def remove_child_preset(call: Any) -> dict[str, Any]:
    """`POST /api/child-preset-remove`: one user child definition removed."""
    with call.busy("preset"):
        try:
            return removed_child_preset(call.body)
        except Exception as exc:
            return {"refused": _unexpected(exc, "a child preset removal failed"),
                    "rows": [], "problems": []}


def saved_child_attachment(body: Mapping[str, Any]) -> dict[str, Any]:
    """Save or detach one defaults, seat or project child attachment.

    A save without `was` creates the attachment and refuses one already present. A
    detach keeps the removal contract, where `was` is optional.
    """
    parent = str(body["parent"])
    table = presets.ChildTable.attachment(parent, str(body["name"]),
                                          body.get("preset") or None)
    was = (_structured_child_values(body.get("was") or {})
           if "was" in body else None)
    try:
        if body.get("detach", False):
            presets.remove_child(table, was=was, available=_available())
            return _child_saved(changed=True)
        saved = presets.save_child(table,
                                   _structured_child_values(body.get("values") or {}),
                                   body.get("cleared") or (), was,
                                   create=was is None,
                                   available=_available())
    except presets.Unsaved as exc:
        return _child_saved(refused=_refusal(exc),
                            problems=[problem.as_json() for problem in exc.problems])
    except presets.PresetChanged as exc:
        return _child_saved(refused=_refusal(exc), rows=list(exc.rows))
    except REFUSALS as exc:
        return _child_saved(refused=_refusal(exc))
    return _child_saved(changed=saved.changed,
                        problems=[problem.as_json() for problem in saved.warnings])


def save_child_attachment(call: Any) -> dict[str, Any]:
    """`POST /api/child-attachment`: one nested attachment saved or detached."""
    with call.busy("preset"):
        try:
            return saved_child_attachment(call.body)
        except Exception as exc:
            return _child_saved(refused=_unexpected(exc, "a child attachment save failed"))


# -- /api/form ------------------------------------------------------------------------------


def form_rows(laid: presets.Layered) -> list[dict[str, Any]]:
    """Each row offered for the harness `laid` was laid for, the launcher's then the
    harness's, in catalog order, at its layered value spelled as a preset's value is, with
    its source. A brief or standing instructions that `[defaults]` or the preset writes
    inline is withheld: no text."""
    out = []
    for row in (*catalog.launcher(), *catalog.load(laid.harness)):
        if not row.settable or row.name not in laid.values:
            continue
        value, source = laid.values[row.name], laid.sources[row.name]
        withheld = (row.name in WITHHELD and source in (presets.DEFAULTS, presets.PRESET)
                    and catalog.is_set(value))
        shown, items = (None, None) if withheld else _value_of(row, value)
        out.append({"name": row.name, "value": shown, "items": items, "source": source,
                    "withheld": withheld})
    return out


#: The marks of an account the launch form offers, by where the launch's pin came from.
_PIN_MARKS = {presets.DEFAULTS: "from [defaults]", presets.PRESET: "from preset"}


def form_accounts(laid: presets.Layered) -> list[dict[str, Any]]:
    """The accounts the launch form offers for the harness `laid` was laid for: none when
    the harness has fewer than two listed accounts, else each by name, in the list's order,
    marked `default` and with where a pin came from. The one `chosen` is the account the
    launch resolves to when the form sends none (`accounts.pin_id` of the layers, else the
    list's default): an unlisted folder a pin names is offered first, under an empty id,
    and an id it names that the list doesn't hold, marked `not listed`. A list that can't
    be read offers none, so the form keeps its rows; a launch is still refused by the
    list's own check."""
    try:
        listed = core_accounts.listed(laid.harness)
    except ConfigError:
        return []
    if len(listed) < 2:
        return []
    pinned = accounts.pin_id(laid.values, laid.harness)
    pin_row = accounts.ACCOUNT if laid.values.get(accounts.ACCOUNT) else "profile_dir"
    pin_mark = _PIN_MARKS.get(laid.sources.get(pin_row, ""), "from preset")
    out: list[dict[str, Any]] = []
    for row in listed:
        marks = (["default"] if row.default else []) + ([pin_mark] if row.id == pinned else [])
        out.append({"id": row.id, "name": row.name, "marks": marks,
                    "chosen": row.id == pinned if pinned is not None else row.default,
                    "folder": None})
    if pinned == accounts.UNLISTED:
        profile_dir = str(laid.values.get("profile_dir") or "")
        out.insert(0, {"id": "", "name": "", "marks": [f"unlisted, {pin_mark}"],
                       "chosen": True, "folder": profile_dir})
    elif pinned is not None and all(row.id != pinned for row in listed):
        out.insert(0, {"id": pinned, "name": pinned, "marks": [f"not listed, {pin_mark}"],
                       "chosen": True, "folder": None})
    return out


def _form_harness(request: presets.Request, asked: str | None) -> str:
    """The harness a refused form is drawn for: the one asked, else the layers', else the
    shipped default when even that can't be read."""
    if asked is not None:
        return asked
    try:
        return presets.harness_of(request)
    except REFUSALS:
        return _shipped_harness()


def _fixed_values(harness: str, mode: str | None, target: str) -> list[dict[str, Any]]:
    """The row values `harness`'s `mode` fixes for `target`, spelled as a preset's values
    are; empty when `mode` is None or fixes none."""
    if mode is None:
        return []
    cat = catalog.load(harness)
    table = cat.modes.get(mode)
    if table is None:
        return []
    rows = []
    for name, value in table.target_values.get(target, {}).items():
        shown, items = _value_of(cat.rows.get(name), value)
        rows.append({"name": name, "value": shown, "items": items})
    return rows


def modes(harness: str, identity: str | None,
          available: Callable[[str], bool]) -> list[dict[str, Any]]:
    """The command a `harness` launch composes in each place the `target` row names, in
    the row's order, as the resolver decides it (`presets.mode_of`), and the row values
    that mode fixes for that target; `mode` is null where the resolver refuses such a
    launch. `identity` counts only with comms installed, since the resolver drops it
    without."""
    name = identity if identity and available("comms") else None
    out = []
    for where in catalog.launcher()["target"].values or ():
        target = str(where)
        try:
            mode: str | None = presets.mode_of(harness, target, identity=name,
                                               available=available)[0]
        except catalog.Refused:
            mode = None
        out.append({"target": target, "mode": mode,
                    "fixed": _fixed_values(harness, mode, target)})
    return out


def form_laid(request: presets.Request, harness: str | None,
              available: Callable[[str], bool], *,
              found: presets.Presets | None = None) -> presets.Layered:
    """The layers `/api/form` fills its rows from, for `harness` when one is asked: the
    rows some launch target of the harness takes (`presets.layered`'s `some_target`), since
    the page picks the target after it reads the form, the preset checked as `check`
    checks it. A request that check refuses is laid as a launch on the layers' target lays
    it, whose refusal, if it refuses too, is the form's."""
    if found is None:
        found = presets.read()
    try:
        return presets.layered(request, harness=harness, presets=found, available=available,
                               some_target=True)
    except REFUSALS:
        return presets.layered(request, harness=harness, presets=found, available=available)


def form(seat: str | None = None, project_preset: str | None = None,
         harness: str | None = None, identity: str | None = None) -> dict[str, Any]:
    """`/api/form`'s answer: the harness the form is drawn for (`harness`, else the one the
    layers give) and each of its rows as the shipped defaults, `[defaults]` and the one
    preset named lay them. A request the resolver refuses (both presets named, a preset
    unknown or not laid for `harness`, a presets file that can't be read) is answered
    with no rows and its refusal. The `harness` row holds the layers' harness, which is
    `harness` only when none is asked or the layers name the one asked. `modes` is for
    the harness the form is drawn for, under the comms name `identity`; `accounts` is
    `form_accounts`'s. The rows are those some launch target takes (`form_laid`), since
    the page picks the target after it reads the form."""
    request = presets.Request(seat=seat or None, project_preset=project_preset or None)
    available = _available()
    try:
        found = presets.read()
        laid = form_laid(request, harness, available, found=found)
    except REFUSALS as exc:
        drawn = _form_harness(request, harness)
        return _up(harness=drawn, rows=[], modes=modes(drawn, identity, available),
                   accounts=[], form_version=None, refused=_refusal(exc))
    return _up(harness=laid.harness, rows=form_rows(laid),
               modes=modes(laid.harness, identity, available), accounts=form_accounts(laid),
               form_version=launch_resolution.form(found, _named_preset(found, seat, project_preset)),
               refused=None)


def read_form(call: Any) -> dict[str, Any]:
    """`GET /api/form`: the launch form's values for at most one preset and one harness."""
    query = call.query
    with call.busy("read"):
        try:
            return form(query.get("seat"), query.get("project_preset"), query.get("harness"),
                        query.get("identity"))
        except Exception as exc:
            return _failed(exc, "reading the launch form failed",
                           harness=_shipped_harness(), rows=[], modes=[], accounts=[],
                           form_version=None, refused=None)


# -- the launch log -------------------------------------------------------------------------


@contextmanager
def _store() -> Iterator[sqlite3.Connection | None]:
    """The launch log, or None when it was never made; nothing is made to say so."""
    try:
        conn = store.connect(create=False)
    except core_store.StoreError as exc:
        if isinstance(exc, core_store.StoreTooNew):
            raise
        yield None
        return
    try:
        yield conn
    finally:
        conn.close()


def _cut(data: Mapping[str, Any], shape: Any) -> dict[str, Any]:
    """`data` cut to the keys `shape` declares; a key it lacks is null."""
    return {key: data.get(key) for key in shape.items}


def _paging(query: Mapping[str, Any]) -> tuple[int, str | None]:
    limit = query.get("limit", LIMIT)
    if limit < 1:
        raise lb.Refused("limit is 1 or more")
    before = query.get("before")
    if before is not None:
        try:
            store.parse_time(before)
        except ValueError:
            raise lb.Refused("before is a time as the launch log writes it, such as a row's "
                             "created_at") from None
    return limit, before


def _alone(query: Mapping[str, Any], key: str) -> None:
    if key in query and len(query) > 1:
        raise lb.Refused(f"{key} is asked alone, without {', '.join(sorted(set(query) - {key}))}")


def harness_name(harness: str, known: dict[str, str] | None = None) -> str:
    """The name a person knows `harness` by (`moxi.harnesses.display_name`), else
    `harness` itself. `known` keeps each name worked out, so one read of a list asks for
    each harness once. Never raises."""
    if known is not None and harness in known:
        return known[harness]
    try:
        from moxi.harnesses import display_name

        shown = display_name(harness)
    except Exception:
        shown = harness
    if known is not None:
        known[harness] = shown
    return shown


def run_of(conn: sqlite3.Connection, row: store.LaunchRow) -> str | None:
    """The run of launch `row` as `moxi launcher log` reads it (`listing.run_state`):
    `running`, `ended`, `gone` or `-`; None when it can't be read. Never raises."""
    try:
        return listing.run_state(conn, row)[0]
    except Exception as exc:
        _log_once(exc, f"reading the run of launch {row.request_id} failed")
        return None


def launch_row(conn: sqlite3.Connection, row: store.LaunchRow, stale_after: float,
               now: datetime, known: dict[str, str] | None = None, *,
               by: str) -> dict[str, Any]:
    """One launch log row as the page shows it, with its run (`run_of`) and whether `by`,
    the reader, may run it again (`made_again`); `known` as
    `harness_name` takes it."""
    data = {key: getattr(row, key, None) for key in LAUNCH.items}
    return {**data, "harness_name": harness_name(row.harness, known),
            "stale": row.stale(stale_after, now), "name": names.shown(row),
            "run": run_of(conn, row),
            "again": made_again(row, by),
            "model": api._spelled(row.values.get("model")),
            "effort": api._spelled(row.values.get("effort"))}


def refusal(detail: Mapping[str, Any]) -> dict[str, Any]:
    """A refusal recorded in an event's detail, as the page sends it."""
    def text(key: str) -> str | None:
        value = detail.get(key)
        return value if isinstance(value, str) else None

    return {"code": text("code") or "refused", "row": text("row"),
            "problem": text("problem") or "", "hint": text("hint") or ""}


def _requested(conn: sqlite3.Connection, request_id: str
               ) -> tuple[list[store.LaunchRow], dict[str, Any] | None, str | None, bool]:
    """One launch's row, or the refusal met before it was written; for a failed row the
    newest sentence its events recorded for the failure; and whether slots made a new
    slot for it (its `slot-made` event)."""
    row = store.get(conn, request_id)
    events = store.events(conn, request_id)
    if row is not None:
        said = [e.detail.get("why") for e in events] if row.state == "failed" else []
        why = [text for text in said if isinstance(text, str) and text]
        made = any(e.kind == targets.SLOT_MADE for e in events)
        return [row], None, why[-1] if why else None, made
    refused = [e for e in events if e.kind == store.LAUNCH_REFUSED]
    return [], refusal(refused[-1].detail) if refused else None, None, False


def launches(*, limit: int = LIMIT, before: str | None = None,
             request: str | None = None) -> dict[str, Any]:
    """The launch log page the route and the `launches` topic send: newest first, or the
    one launch `request` names, with the refusal of a page launch refused before its row
    was written, or the sentence recorded for why it failed, and whether slots made a new
    slot for it. Each row says whether the reader may run it again (`made_again`), from
    the row as read, with no query of its own."""
    rows: list[store.LaunchRow] = []
    shown: list[dict[str, Any]] = []
    refused = why = None
    made = False
    after, now = store.stale_after_s(), datetime.now(timezone.utc)
    known: dict[str, str] = {}
    by = first.actor()
    with _store() as conn:
        if conn is not None and request is not None:
            rows, refused, why, made = _requested(conn, request)
        elif conn is not None:
            rows = store.log(conn, limit=limit, before=before)
        if conn is not None:
            shown = [launch_row(conn, row, after, now, known, by=by) for row in rows]
    return _up(launches=shown, refused=refused, why=why, slot_made=made)


def read_ended(call: Any) -> dict[str, Any]:
    """`GET /api/ended`: the count and newest session ends since an ISO time."""
    try:
        since = store.parse_time(call.query["since"]).astimezone(timezone.utc)
    except (OverflowError, ValueError):
        raise lb.Refused("since must be an ISO time, such as 2026-01-01T00:00:00Z") from None
    with call.busy("read"):
        try:
            with closing(store.connect(read_only=True)) as conn:
                count, rows = store.ended_sessions(conn, since=since)
        except store.NoLaunchLog:
            count, rows = 0, []
    return {"count": count, "items": [
        {"at": at, "harness": row.harness, "name": row.title or names.shown(row),
         "request_id": row.request_id, "session_id": row.session_id}
        for row, at in rows
    ]}


def read_launches(call: Any) -> dict[str, Any]:
    """`GET /api/launches`: the launch log, paged; with `request`, one launch."""
    query = call.query
    _alone(query, "request")
    limit, before = _paging(query)
    with call.busy("read"):
        try:
            return launches(limit=limit, before=before, request=query.get("request"))
        except Exception as exc:
            return _failed(exc, "reading the launch log failed", launches=[], refused=None,
                           why=None, slot_made=False)


# -- /api/runs ------------------------------------------------------------------------------


def _event(event: store.RunEvent) -> dict[str, Any]:
    detail = {k: v for k, v in event.detail.items() if k not in EVENT_CUT}
    return {"at": event.at, "kind": event.kind,
            "detail": json.dumps(detail, sort_keys=True, ensure_ascii=False, default=str)}


def run_entry(conn: sqlite3.Connection, run: store.Run) -> dict[str, Any]:
    """One run as the page shows it, with its events, oldest first."""
    return {**_cut(run.as_json(), RUN),
            "events": [_event(e) for e in store.run_events(conn, run.run_id)]}


def read_runs(call: Any) -> dict[str, Any]:
    """`GET /api/runs`: one run (`run`), one launch's runs (`request`, paged), or the
    newest runs (paged), each with its events."""
    query = call.query
    _alone(query, "run")
    limit, before = _paging(query)
    with call.busy("read"):
        try:
            with _store() as conn:
                if conn is None:
                    found: list[store.Run] = []
                elif "run" in query:
                    one = store.get_run(conn, query["run"])
                    found = [] if one is None else [one]
                else:
                    found = store.runs(conn, request_id=query.get("request"), limit=limit,
                                       before=before)
                return _up(runs=[run_entry(conn, run) for run in found])
        except Exception as exc:
            return _failed(exc, "reading the runs failed", runs=[])


# -- /api/places ----------------------------------------------------------------------------

#: The optional module whose keys a launch names with its `project` row.
PROJECTS = "projects"


def _home() -> str:
    """The user's home folder as the page server sees it, which is what `~` in a launch's
    folder stands for."""
    return os.path.expanduser("~")


#: The optional module whose inbox one-offs the line's menu lists.
NOTES = "notes"


def _why(exc: BaseException) -> str:
    """What a module's read failure says: its own reason where it gives one, else its
    class and text."""
    reason = getattr(exc, "reason", None) or getattr(exc, "problem", None)
    return str(reason) if reason else f"{type(exc).__name__}: {exc}"


def _listed() -> tuple[list[dict[str, str]] | None, str | None]:
    """Every projects row as `{key, kind, root}`, by key, read through projects' API as a
    launch's place reads it, and why it could not be read; None without projects, and an
    empty list with the reason when projects can't be read."""
    avail = _available()
    if not avail(PROJECTS):
        return None, None
    try:
        api_ = presets.projects_api("the place menu", avail)
        rows = api_.list_projects()
    except Exception as exc:  # noqa: BLE001 - a broken projects costs the list, not the read
        return [], f"projects can't be read: {_why(exc)}"
    return [{"key": row.key, "kind": row.kind, "root": str(row.root)} for row in rows], None


def _inbox() -> tuple[list[dict[str, str]] | None, str | None]:
    """notes' inbox one-offs as `{slug, path, modified}`, and why they could not be read;
    None without notes, and an empty list with the reason when notes can't be read."""
    if not _available()(NOTES):
        return None, None
    found = modules.load(NOTES, interface=1)
    inbox_list = getattr(found.api, "inbox_list", None) if found.ok else None
    if inbox_list is None:
        return [], f"notes can't be read: {found.reason or 'it has no inbox_list'}"
    try:
        return [one.as_dict() for one in inbox_list()], None
    except Exception as exc:  # noqa: BLE001 - a broken notes costs the list, not the read
        return [], f"notes' inbox can't be read: {_why(exc)}"


def places() -> dict[str, Any]:
    """`/api/places`' answer: who the page server launches as, the places that actor last
    launched in, newest first, whether a launch here may name a project, and the home
    folder, so the page can write a place under it with `~`. With projects, `listed` is
    every projects row with its kind and root; with notes, `inbox` is every inbox
    one-off; `unread` says why either could not be read, null when both were."""
    actor = first.actor()
    with _store() as conn:
        found = [] if conn is None else store.places(conn, actor)
    listed, listed_why = _listed()
    inbox, inbox_why = _inbox()
    more: dict[str, Any] = {}
    if listed is not None:
        more["listed"] = listed
    if inbox is not None:
        more["inbox"] = inbox
    unread = "; ".join(why for why in (listed_why, inbox_why) if why) or None
    return _up(projects=_available()(PROJECTS), actor=actor, home=_home(),
               places=[place._asdict() for place in found], unread=unread, **more)


def read_places(call: Any) -> dict[str, Any]:
    """`GET /api/places`: where this user last launched."""
    with call.busy("read"):
        try:
            return places()
        except Exception as exc:
            return _failed(exc, "reading the places failed", projects=False,
                           actor=first.actor(), home=_home(), places=[])


# -- /api/targets ---------------------------------------------------------------------------

#: The choice a launch starts with where no slot can be used: the command to copy.
NO_SLOTS = {"target": "terminal", "slot": None}


def _taken_by(conn: sqlite3.Connection | None, slot: Any) -> dict[str, Any] | None:
    """The launch that occupies `slot`: the request id slots keeps for its last start,
    when the launch log holds that launch."""
    meta = slot.last.meta if slot.state == "occupied" and slot.last is not None else None
    request_id = meta.get("request_id") if isinstance(meta, Mapping) else None
    if conn is None or not isinstance(request_id, str):
        return None
    row = store.get(conn, request_id)
    return None if row is None else {"request_id": request_id, "label": names.shown(row)}


def _usable_slots() -> Any:
    """slots' API where slots is installed, loads and can run here, else None."""
    api = slots.api() if _available()(slots.MODULE) else None
    return api if api is not None and api.supported().ok else None


def _slots_there() -> bool:
    """Whether slots can be used here, asked after a read of where a launch may run
    raised; false when that can't be told either."""
    try:
        return _usable_slots() is not None
    except Exception:
        return False


def _parked(conn: sqlite3.Connection | None, slot: Any) -> dict[str, Any] | None:
    """The session a park reservation keeps `slot` for: its open park entry's, when the
    slot's hold is that entry's."""
    holder = slot.hold.holder if slot.hold else None
    if conn is None or holder is None or not holder.startswith(store.HOLDER_PREFIX):
        return None
    entry = store.open_entry(conn, slot.number)
    if entry is None or entry.holder != holder:
        return None
    row = store.get(conn, entry.request_id)
    return {"session_id": entry.session_id,
            "label": entry.session_id if row is None else names.shown(row)}


def _crash_reserved(conn: sqlite3.Connection | None, api: Any, listing: Any) -> set[int]:
    """The slots the next launch's crash discovery would reserve, read without writing."""
    if conn is None:
        return set()
    found = parks.discover(conn, api, by=first.actor(), write=False, listing=listing)
    return {seen.slot for seen in found if seen.action == "reserve"}


def targets_now() -> dict[str, Any]:
    """`/api/targets`' answer: where slots puts a launch now (`slot_targets`), whether a
    session may be started in the cloud, and whether its notes may be picked at the start."""
    return {**slot_targets(), "cloud_offered": cloud_offered(),
            "cloud_notes_offered": cloud_notes_offered()}


def slot_targets() -> dict[str, Any]:
    """Where a launch may run now, apart from the cloud. Where slots is installed, loads and can run, each
    registered slot in number order, and a default that names the slot a launch naming
    none would take, or none when it would take a new slot. A slot is `choosable` when a
    launch may name it: launchable, or missing with no hold (made again at launch), and
    not one the next launch's crash discovery reserves (`crashed`). A park reservation's
    slot names its `parked` session. Where slots is not there, or the slots can't be
    read, no slot and the terminal as the default, with `unread` true only for slots that
    are there and could not be read. Headless is never the default."""
    none = _up(slots=[], new_slot=False, unread=False, default=dict(NO_SLOTS))
    api = _usable_slots()
    if api is None:
        return none
    listing = api.list_slots()
    if not listing.ok:
        return {**none, "unread": True}
    listed = sorted(listing.slots, key=lambda slot: slot.number)
    with _store() as conn:
        crashed = _crash_reserved(conn, api, listing)
        rows = [{"number": slot.number, "state": slot.state, "launchable": slot.launchable,
                 "choosable": slot.number not in crashed and (
                     slot.launchable or (slot.state == "missing" and slot.hold is None)),
                 "crashed": slot.number in crashed,
                 "holder": slot.hold.holder if slot.hold else None,
                 "until": slot.hold.until if slot.hold else None,
                 "taken_by": _taken_by(conn, slot), "parked": _parked(conn, slot)}
                for slot in listed]
    free = next((row["number"] for row in rows if row["choosable"]), None)
    return _up(slots=rows, new_slot=True, unread=False,
               default={"target": "slot", "slot": free})


def read_targets(call: Any) -> dict[str, Any]:
    """`GET /api/targets`: where a launch may run now."""
    with call.busy("read"):
        try:
            return targets_now()
        except Exception as exc:
            return _failed(exc, "reading where a launch may run failed", slots=[],
                           new_slot=False, unread=_slots_there(), default=dict(NO_SLOTS),
                           cloud_offered=False, cloud_notes_offered=False)


# -- /api/name ------------------------------------------------------------------------------

_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


def _toml_text(text: str) -> str:
    # A JSON string's escapes are all TOML basic-string escapes.
    return json.dumps(text, ensure_ascii=False)


def spelled_table(table: Mapping[str, str]) -> str:
    """A table of strings as the command line takes one: one TOML inline table."""
    parts = [f"{key if _BARE_KEY.fullmatch(key) else _toml_text(key)} = {_toml_text(value)}"
             for key, value in table.items()]
    return "{" + ", ".join(parts) + "}"


def _unnamed(**answer: Any) -> dict[str, Any]:
    return {"name": None, "template": names.DEFAULT, "from": names.GLOBAL, "project": None,
            "refused": None, "save": None, **answer}


def _keep_checked(query: Mapping[str, Any]) -> None:
    if "keep" in query and "template" not in query:
        raise lb.Refused("keep is asked with template, the text to keep")
    if query.get("keep") == names.PROJECT and not query.get("project"):
        raise lb.Refused("keep=project is asked with project, the key the template is kept "
                         "for")


def name_now(query: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/name`'s answer: the name a launch would take now, from the template of its
    project, else the one for every launch. Its project is `project`, else the one a
    launch in the folder `cwd` finds (`presets.dir_place`, which also expands `~`).
    `seat`, else `agent`, fills `<agent>`; the project's key, else the name of that
    folder, fills `<project>`; `identity` and `scope` fill nothing without comms. The
    answer's `project` is the key of the project whose template it rendered, null for
    the one for every launch. With `template`, that text is rendered in the stored
    template's place and checked: refused, the answer holds the refusal and no name;
    else `save` holds what saving it writes, for `project` when `keep` is `project`.
    Settings or projects that can't be read are answered as a refusal. A `keep` with no
    `template`, or for a project with no `project`, is refused (422)."""
    _keep_checked(query)
    project = query.get("project") or None
    keep, editing = query.get("keep"), "template" in query
    available = _available()
    comms = available("comms")
    key, dir_name = project, ""
    try:
        current = settings.current()
        if project is None and query.get("cwd"):
            cwd, key = presets.dir_place(query["cwd"], available=available)
            dir_name = names.dir_name(cwd)
    except REFUSALS as exc:
        return _up(**_unnamed(refused=_refusal(exc)))
    pieces = names.Pieces(
        project=key or dir_name,
        agent=query.get("seat") or query.get("agent") or "",
        model=query.get("model") or "",
        identity=(query.get("identity") or "") if comms else "",
        scope=(query.get("scope") or "") if comms else "")
    refused = save = None
    if editing:
        template = query["template"]
        source = names.PROJECT if keep == names.PROJECT else names.GLOBAL
        refused = names.refusal(template)
        if refused is not None:
            return _up(**_unnamed(template=template, refused=_refusal(refused),
                                  project=key if source == names.PROJECT else None,
                                  **{"from": source}))
        save = {"key": names.TEMPLATE, "value": template}
        if source == names.PROJECT:
            table = {**(current[names.TEMPLATES] or {}), str(project): template}
            save = {"key": names.TEMPLATES, "value": spelled_table(table)}
    else:
        picked = names.chosen(current, key)
        template, source = picked.template, picked.source
    owner = key if source == names.PROJECT else None
    taken: frozenset[str] = frozenset()
    if "<instance>" in template:
        with _store() as conn:
            taken = frozenset() if conn is None else names.taken(conn)
    name = names.render(template, pieces, now=names.now(), taken=taken)
    return _up(name=name, template=template, project=owner, refused=None, save=save,
               **{"from": source})


def read_name(call: Any) -> dict[str, Any]:
    """`GET /api/name`: the session name a launch would take, or a template being edited
    would give it."""
    _keep_checked(call.query)
    with call.busy("read"):
        try:
            return name_now(call.query)
        except Exception as exc:
            return _failed(exc, "reading the session name failed", **_unnamed())


# -- live launches and their state ------------------------------------------------------------


def _readable(found: state.SessionState) -> dict[str, Any]:
    return {**found.as_json(), "unreadable": None}


def unreadable(row: store.LaunchRow, err: BaseException) -> dict[str, Any]:
    """The entry of a live launch whose state could not be read: the launch, and why,
    naming only the exception's class."""
    _log_once(err, f"reading the state of launch {row.request_id} failed")
    return {"session_id": row.newest_session_id or row.session_id or "",
            "request_id": row.request_id, "relaunch": None, "recycle": None,
            "keep_warm": None, "handoff_before_expiry": None, "red": False, "operators": [], "since": None, "why": None,
            "word": None,
            "run_id": None, "unreadable": UNREADABLE.format(type(err).__name__)}


def live_states(conn: sqlite3.Connection,
                rows: Sequence[store.LaunchRow] | None = None) -> list[dict[str, Any]]:
    """The state of every live launch, newest first: of each of `rows` when they are
    given (`live`'s, read already), else of those `live` reads now. A launch whose state
    can't be read is marked `unreadable` in its own entry, and the others still stand."""
    api = slots.api()
    found = []
    for row in (live(conn) if rows is None else rows):
        try:
            found.append(_readable(state.of_launch(conn, row, slots_api=api)))
        except Exception as exc:
            found.append(unreadable(row, exc))
    return found


def _refused(err: catalog.Refused) -> dict[str, Any]:
    return {"code": err.code, "row": err.row, "problem": err.problem, "hint": err.hint}


def session_state(session: str | None) -> dict[str, Any]:
    """`/api/state`'s answer: the state of the launched session `session`, or `refused`
    when no launch holds it; with no session, the state of every live launch."""
    with _store() as conn:
        if session is None:
            return _up(sessions=[] if conn is None else live_states(conn), refused=None)
        try:
            if conn is None:
                raise target.NotLaunched()
            got = state.state(session, conn=conn, slots_api=slots.api())
        except target.NotLaunched as exc:
            return _up(sessions=[], refused=_refused(exc))
        return _up(sessions=[_readable(got)], refused=None)


def read_state(call: Any) -> dict[str, Any]:
    """`GET /api/state`: one session's state (`session`), or every live launch's. A
    session no launch holds is answered `refused` (`not-launched`), not an error."""
    with call.busy("read"):
        try:
            return session_state(call.query.get("session"))
        except Exception as exc:
            return _failed(exc, "reading the state failed", sessions=[], refused=None)


def _one_past_session(conn: sqlite3.Connection,
                      row: store.LaunchRow | None) -> list[dict[str, Any]]:
    """`row`'s one past-sessions entry, with its liveness read now, or none."""
    if row is None:
        return []
    return [resuming.entry(conn, row, first.turns_api(quiet=True)).as_json()]


def _with_last_at(conn: sqlite3.Connection,
                  entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add the last turn's facts to each entry the list returns."""
    sessions = joiner.sessions_api()
    env = dict(os.environ)
    out = []
    for entry in entries:
        row = None if sessions is None or not entry.get("session_id") else store.get(
            conn, entry["request_id"])
        facts = (joiner.TranscriptFacts() if row is None
                 else joiner.transcript_facts(sessions, row, entry["session_id"], env))
        out.append({**entry, **facts._asdict()})
    return out


#: The number of sessions Home shows, and the most transcript lookups to rank them.
RECENT_SHOWN = 10
RECENT_SCAN = 50


def _excluded_sessions(query: Mapping[str, Any]) -> set[str]:
    """The pinned session keys the Recent list leaves out."""
    if "exclude" not in query:
        return set()
    try:
        value = json.loads(query["exclude"])
    except ValueError:
        value = None
    if not isinstance(value, list) or any(not isinstance(key, str) for key in value):
        raise lb.Refused("exclude must be a JSON list of session keys")
    return set(value)


def _recent_sessions(conn: sqlite3.Connection, *, by: str | None, excluded: set[str]
                     ) -> list[dict[str, Any]]:
    """Rank live launches and ended candidates by activity, up to the scan budget."""
    sessions = joiner.sessions_api()
    env = dict(os.environ)
    ranked = []
    with store.read_together(conn):
        candidates = [candidate for candidate in store.activity_candidates(conn, by=by,
                                                                          end_kind=ENDED)
                      if f"{candidate.harness}/{candidate.session_id}" not in excluded]
        running = {row.request_id for row in live(conn)} if candidates and sessions else set()
        bounds = [(datetime.max.replace(tzinfo=timezone.utc) if row.request_id in running
                   else store.parse_time(row.through if sessions else row.created_at), row)
                  for row in candidates]
        for bound, candidate in sorted(bounds, key=lambda item: item[0], reverse=True)[:RECENT_SCAN]:
            if len(ranked) == RECENT_SHOWN and bound < ranked[-1][0]:
                break
            row = store.get(conn, candidate.request_id)
            if row is None:
                continue
            facts = joiner.transcript_facts(sessions, row, candidate.session_id, env)
            at = store.parse_time(facts.last_at or row.created_at)
            ranked.append((at, store.parse_time(row.created_at), row, facts))
            ranked.sort(key=lambda item: item[:2], reverse=True)
            del ranked[RECENT_SHOWN:]
        turns = first.turns_api(quiet=True)
        return [{**resuming.entry(conn, row, turns).as_json(), **facts._asdict()}
                for _, _, row, facts in ranked]


def read_sessions(call: Any) -> dict[str, Any]:
    """`GET /api/sessions`: the past-sessions list, newest first, paged, each entry's
    liveness and last activity read now. `actor` keeps that actor's launches alone, and
    `with_session` those known by a session id. With `session` or `request`, each asked
    alone, the one entry that session id or launch belongs to, or none when no launch
    holds it. With `recent`, select Home's rows by activity across history, omitting
    `exclude`'s pin keys. A read of one entry that fails marks only that entry."""
    query = call.query
    _alone(query, "session")
    _alone(query, "request")
    recent = query.get("recent") is True
    if not recent and "exclude" in query:
        raise lb.Refused("exclude is asked with recent")
    excluded = _excluded_sessions(query)
    limit, before = _paging(query)
    by = query.get("actor")
    with_session = query.get("with_session") is True
    with call.busy("read"):
        try:
            with _store() as conn:
                if conn is None:
                    found = []
                elif recent:
                    return _up(sessions=_recent_sessions(conn, by=by, excluded=excluded))
                elif "session" in query:
                    raw = query.get("session")
                    session_id = raw.strip() if isinstance(raw, str) else ""
                    found = ([] if session_id == ""
                             else _one_past_session(conn, store.resolve(conn, session_id)))
                elif "request" in query:
                    raw = query.get("request")
                    request_id = raw.strip() if isinstance(raw, str) else ""
                    found = ([] if request_id == ""
                             else _one_past_session(conn, store.get(conn, request_id)))
                else:
                    found = past_sessions(limit=limit, before=before, conn=conn, by=by,
                                          with_session=with_session).data["sessions"]
                found = _with_last_at(conn, found) if conn is not None else found
            return _up(sessions=found)
        except Exception as exc:
            return _failed(exc, "reading the past sessions failed", sessions=[])


# -- /api/events and its poller -------------------------------------------------------------


def gather_sessions(
        live_rows: Callable[[], Sequence[store.LaunchRow]] | None = None) -> dict[str, Any]:
    """The `sessions` topic's value: every live launch's state, of the rows `live_rows`
    gives when it is given (the feed's `_LiveRows.rows`), else of those read now. Never
    raises."""
    try:
        rows = None if live_rows is None else live_rows()
        with _store() as conn:
            found = [] if conn is None else live_states(conn, rows)
    except Exception as exc:
        return _failed(exc, "gathering the live launches' state failed", sessions=[])
    return _up(sessions=found)


def gather_launches() -> dict[str, Any]:
    """The `launches` topic's value: the newest page of the launch log. Never raises."""
    try:
        found = launches(limit=LIMIT)
    except Exception as exc:
        return _failed(exc, "gathering the launch log failed", launches=[])
    return {key: found[key] for key in ("state", "detail", "launches")}


def _queue_answer(answer: Any, room_expected: str | None) -> dict[str, Any] | None:
    if not isinstance(answer, Mapping):
        return None
    used = answer.get("used_percent")
    used_percent = (float(used) if isinstance(used, (int, float))
                    and not isinstance(used, bool) else None)
    room_at = answer.get("room_at")
    return {
        "has_room": bool(answer.get("has_room", False)),
        "wrap": bool(answer.get("wrap", False)),
        "reason": str(answer.get("reason") or ""),
        "why": str(answer.get("why") or ""),
        "window": str(answer["window"]) if answer.get("window") is not None else None,
        "used_percent": used_percent,
        "room_at": str(room_at) if room_at is not None else None,
        "room_expected": room_expected,
        "at": str(answer["at"]) if answer.get("at") is not None else None,
    }


def _queue_rotation(item: Mapping[str, Any]) -> dict[str, Any]:
    accepts = item.get("accepts")
    return {
        "name": str(item["name"]),
        "harness": str(item["harness"]),
        "in_rotation": bool(item.get("in_rotation", True)),
        "preset": str(item["preset"]) if item.get("preset") is not None else None,
        "max_running": int(item.get("max_running", 1)),
        "running": int(item.get("running", 0)),
        "wall_clock_s": int(item.get("wall_clock_s", 14400)),
        "target": str(item.get("target") or "headless"),
        "accepts": [str(w) for w in accepts] if isinstance(accepts, list) else None,
        "has_rule": bool(item.get("has_rule", False)),
        "pulled": bool(item.get("pulled", False)),
        "answer": _queue_answer(item.get("answer"), item.get("room_expected")),
        "refused": [str(p) for p in (item.get("refused") or ())],
        "warnings": [str(p) for p in (item.get("warnings") or ())],
        "wrap_marks_note": (str(item["wrap_marks_note"])
                            if item.get("wrap_marks_note") is not None else None),
    }


def _queue_harnesses(raw: Mapping[str, Any]) -> list[str] | None:
    if raw.get("harness") == "command":
        return None
    settings_map = raw.get("settings") if isinstance(raw.get("settings"), Mapping) else {}
    held = settings_map.get("harness")
    if isinstance(held, list):
        return [str(h) for h in held] or None
    text = held if isinstance(held, str) and held else str(raw.get("harness") or "")
    names_list = [n.strip() for n in text.split(",") if n.strip()]
    return None if names_list in ([], ["any"]) else names_list


def _queue_summary(raw: Mapping[str, Any]) -> str | None:
    if raw.get("harness") != "command":
        return None
    settings_map = raw.get("settings") if isinstance(raw.get("settings"), Mapping) else {}
    argv = settings_map.get("argv")
    if not isinstance(argv, list) or not all(isinstance(w, str) for w in argv):
        return None
    return queue.command_line(argv[:3])


def _queue_notices(notices: Sequence[queue_store.QueueEvent]) -> list[dict[str, Any]]:
    """Each terminal and hold notice of one queued job: its kind, told state, whether it
    is resolved, and its owner and copy outcomes."""
    return [{"kind": str(event.detail.get("kind") or "notice"),
             "state": str((event.told or {}).get("state") or "not-yet-told"),
             "resolved": queue_store.notice_resolved(event),
             "owner": dict((event.told or {}).get("owner")
                           or {"name": None, "state": None}),
             "copies": [dict(one) for one in (event.told or {}).get("copies") or ()]}
            for event in notices]


def _queue_job_row(raw: Mapping[str, Any], group: str,
                   notices: Sequence[queue_store.QueueEvent] = (),
                   known: dict[str, str] | None = None) -> dict[str, Any]:
    """One queued job from `tick.listing()`'s data, shaped for `/api/queue` and the
    `queue` topic. Keeps `queue list`'s order without sorting; `known` as
    `harness_name` takes it. `count` is the words `queue list` prints of a running job's
    place in the command count, null where it prints none; `watcher` is true for a job
    added with `--watcher`."""
    pos = raw.get("position")
    settings_map = raw.get("settings") if isinstance(raw.get("settings"), Mapping) else {}
    words = raw.get("count") if group == "running" else None
    bound_s = raw.get("bound_s")
    is_command = raw.get("harness") == "command"
    harness = "command" if is_command else str(raw["harness"])
    return {
        "seq": int(raw["seq"]),
        "job_id": str(raw["job_id"]),
        "group": group,
        "state": str(raw["state"]),
        "reason": str(raw["reason"]) if raw.get("reason") is not None else None,
        "work": str(raw["work"]),
        "harness": harness,
        "harness_name": harness_name(harness, known),
        "harnesses": _queue_harnesses(raw),
        "summary": _queue_summary(raw),
        "cwd": str(raw["cwd"]),
        "entry": str(raw["entry"]) if raw.get("entry") is not None else None,
        "position": pos if isinstance(pos, int) and not isinstance(pos, bool) else None,
        "moved_first": bool(raw.get("moved_first", False)),
        "model": str(raw["model"]) if raw.get("model") is not None else None,
        "run_harness": str(raw["run_harness"]) if raw.get("run_harness") is not None else None,
        "since": str(raw["since"]) if raw.get("since") is not None else None,
        "ends_by": str(raw["ends_by"]) if raw.get("ends_by") is not None else None,
        "bound_s": bound_s if isinstance(bound_s, int) and not isinstance(bound_s, bool) else None,
        "bound_from": str(raw["bound_from"]) if raw.get("bound_from") is not None else None,
        "request_id": str(raw["request_id"]) if raw.get("request_id") is not None else None,
        "session_id": str(raw["session_id"]) if raw.get("session_id") is not None else None,
        "ended_by_hand": bool(raw.get("ended_by_hand", False)),
        "created_at": str(raw["created_at"]),
        "updated_at": str(raw["updated_at"]),
        "ended_at": str(raw["ended_at"]) if raw.get("ended_at") is not None else None,
        "notices": _queue_notices(notices),
        "count": words if isinstance(words, str) and words != counting.IN_COUNT else None,
        "watcher": settings_map.get(counting.WATCHER) is True,
    }


def gather_queue() -> dict[str, Any]:
    """The `queue` topic and `/api/queue`: rotation entries in rotation order, then
    running, waiting (in pick order from `tick.listing()`) and last ended jobs, and the
    command count's numbers (`counts`, null when the read failed)."""
    try:
        listed = tick.listing().data
        entries = [_queue_rotation(item) for item in listed.get("entries") or ()]
        grouped = [(group, item) for group in ("running", "waiting", "ended")
                   for item in listed.get(group) or ()]
        with _store() as conn:
            notice_rows = ({} if conn is None else {
                int(item["seq"]): [event for event in queue_store.events(conn, int(item["seq"]))
                                   if event.kind == "notice"] for _, item in grouped})
        known: dict[str, str] = {}
        jobs = [_queue_job_row(item, group, notice_rows.get(int(item["seq"]), ()), known)
                for group, item in grouped]
        return _up(entries=entries, presets_error=listed.get("presets_error"),
                   walked=int(listed.get("walked") or 0), jobs=jobs,
                   counts=dict(listed["counts"]))
    except Exception as exc:
        return _failed(exc, "reading the run queue failed", entries=[], presets_error=None,
                       walked=0, jobs=[], counts=None)


def read_queue(call: Any) -> dict[str, Any]:
    """`GET /api/queue`: rotation entries and queued jobs from `queue list`'s data."""
    with call.busy("read"):
        return gather_queue()


def queue_job_detail(job_id: str | None = None, *, seq: int | None = None) -> dict[str, Any]:
    """One queued job's detail: settings, brief text, runs, hand-offs and
    events, from `queue.show`'s data."""
    try:
        shown = queue.show(job_id, seq=seq).data
    except queue.QueueRefused as exc:
        return _up(item=None, refused={"code": exc.code, "row": None,
                                       "problem": exc.problem, "hint": exc.hint})
    except Exception as exc:
        return _failed(exc, "reading the queued job failed", item=None, refused=None)
    raw = shown["job"]
    is_command = raw.get("harness") == "command"
    settings_map = raw.get("settings") if isinstance(raw.get("settings"), Mapping) else {}
    raw_argv = settings_map.get("argv") if is_command else None
    argv = ([str(w) for w in raw_argv] if isinstance(raw_argv, list) else None)
    rank = settings_map.get(queue_store.FIRST_RANK)
    first_rank = rank if isinstance(rank, int) and not isinstance(rank, bool) else None
    pos = shown.get("position")
    runs = []
    for run in shown.get("run_details") or ():
        n_val = run.get("n")
        bound_s = run.get("bound_s")
        runs.append({
            "n": n_val if isinstance(n_val, int) and not isinstance(n_val, bool) else None,
            "request_id": run.get("request_id"),
            "session_id": run.get("session_id"),
            "entry": run.get("entry"),
            "harness": run.get("harness"),
            "model": run.get("model"),
            "target": run.get("target"),
            "bound_s": bound_s if isinstance(bound_s, int) and not isinstance(bound_s, bool) else None,
            "bound_from": run.get("bound_from"),
            "ends_by": run.get("ends_by"),
            "bound_words": run.get("bound_words"),
            "outcome": run.get("outcome"),
            "end_reason": run.get("end_reason"),
            "exit_status": run.get("exit_status"),
            "ended_by_hand": bool(run.get("ended_by_hand", False)),
            "run_log": run.get("run_log"),
            "handoff_path": run.get("handoff_path"),
            "handoff_first_line": run.get("handoff_first_line"),
            "handoff_note": run.get("handoff_note"),
        })
    events = [{
        "id": int(event["id"]),
        "at": str(event["at"]),
        "kind": str(event["kind"]),
        "line": str(event.get("line") or ""),
        "detail": json.dumps(event.get("detail") or {}, sort_keys=True),
    } for event in shown.get("events") or ()]
    item = {
        "seq": int(raw["seq"]),
        "job_id": str(raw["job_id"]),
        "state": str(raw["state"]),
        "reason": shown.get("reason"),
        "work": str(raw["work"]),
        "harness": "command" if is_command else str(raw["harness"]),
        "harnesses": _queue_harnesses(raw),
        "chain": str(raw["chain"]),
        "notify": str(raw["notify"]) if raw.get("notify") is not None else None,
        "cwd": str(raw["cwd"]),
        "actor": str(raw["actor"]),
        "entry": str(raw["entry"]) if raw.get("entry") is not None else None,
        "created_at": str(raw["created_at"]),
        "updated_at": str(raw["updated_at"]),
        "ended_at": str(raw["ended_at"]) if raw.get("ended_at") is not None else None,
        "position": pos if isinstance(pos, int) and not isinstance(pos, bool) else None,
        "walked": int(shown.get("walked") or 0),
        "moved_first": bool(shown.get("moved_first", False)),
        "first_rank": first_rank,
        "wall_clock_note": str(shown.get("wall_clock_note") or ""),
        "argv": argv,
        "settings": [{"name": str(s["name"]), "value": str(s["value"])}
                     for s in shown.get("shown_settings") or ()],
        "brief": None if is_command else str(raw.get("brief") or ""),
        "runs": runs,
        "events": events,
    }
    return _up(item=item, refused=None)


def read_queue_job(call: Any) -> dict[str, Any]:
    """`GET /api/queue-job`: one queued job's settings, brief, runs, hand-offs and events."""
    with call.busy("read"):
        return queue_job_detail(call.query.get("job_id"), seq=call.query.get("seq"))


async def _notify_changed() -> None:
    """Refresh active stream topics on the current event loop after a queue mutation."""
    if _current is not None and _current.loop is asyncio.get_running_loop():
        await _current.on_changed()


def _queue_refusal(exc: queue.QueueRefused) -> dict[str, Any]:
    return {"code": exc.code, "row": None, "problem": exc.problem, "hint": exc.hint}


async def hold_queue_job(call: Any) -> dict[str, Any]:
    """`POST /api/queue-hold`: hold a waiting or continuing job by hand."""
    job_id = str(call.body["job_id"])
    reason = call.body.get("reason")
    with call.busy("queue-hold"):
        try:
            said = await aio.offload(
                lambda: queue.hold(job_id, reason=reason if reason else None))
        except queue.QueueRefused as exc:
            return {"refused": _queue_refusal(exc), "lines": []}
        except Exception as exc:
            return {"refused": _unexpected(exc, "holding a queued job failed"), "lines": []}
    await _notify_changed()
    return {"refused": None, "lines": list(said.lines)}


async def release_queue_job(call: Any) -> dict[str, Any]:
    """`POST /api/queue-release`: let a held job return to its waiting group."""
    job_id = str(call.body["job_id"])
    with call.busy("queue-release"):
        try:
            said = await aio.offload(lambda: queue.release(job_id))
        except queue.QueueRefused as exc:
            return {"refused": _queue_refusal(exc), "lines": []}
        except Exception as exc:
            return {"refused": _unexpected(exc, "releasing a queued job failed"), "lines": []}
    await _notify_changed()
    return {"refused": None, "lines": list(said.lines)}


async def remove_queue_job(call: Any) -> dict[str, Any]:
    """`POST /api/queue-remove`: take a waiting, continuing or held job out."""
    job_id = str(call.body["job_id"])
    with call.busy("queue-remove"):
        try:
            said = await aio.offload(lambda: queue.remove(job_id, end=False))
        except queue.QueueRefused as exc:
            return {"refused": _queue_refusal(exc), "lines": []}
        except Exception as exc:
            return {"refused": _unexpected(exc, "removing a queued job failed"), "lines": []}
    await _notify_changed()
    return {"refused": None, "lines": list(said.lines)}


async def tick_queue(call: Any) -> dict[str, Any]:
    """`POST /api/queue-tick`: run one queue tick now, asking every eligible entry afresh."""
    with call.busy("queue-tick"):
        try:
            done = await aio.offload(tick.tick)
        except Exception as exc:
            return {"refused": _unexpected(exc, "running a queue tick failed"),
                    "outcome": "error", "enabled": None, "lines": []}
    await _notify_changed()
    enabled = done.data.get("enabled")
    return {"refused": None, "outcome": str(done.data.get("outcome") or "ticked"),
            "enabled": enabled if isinstance(enabled, bool) else None,
            "lines": list(done.lines)}


async def set_title(call: Any) -> dict[str, Any]:
    """`POST /api/title`: keep the title of a launch's session, shown over its name, or
    clear it with an empty title. Refused for a title `names.title` refuses and for a
    launch the log doesn't hold; the title is kept on the launch's row alone."""
    request_id = str(call.body["request"])
    try:
        title = names.title(str(call.body["title"]))
    except ValueError as exc:
        return {"refused": {"code": "bad-title", "row": None, "problem": str(exc),
                            "hint": "edit the title and try again"}, "title": None}
    with call.busy("title"):
        try:
            row = await aio.offload(lambda: _keep_title(request_id, title))
        except Exception as exc:
            return {"refused": _unexpected(exc, "keeping a title failed"), "title": None}
    if row is None:
        return {"refused": {"code": "unknown-launch", "row": None,
                            "problem": "This session is not in the launch log.",
                            "hint": "reload the page to see the sessions running now"},
                "title": None}
    await _notify_changed()
    return {"refused": None, "title": row.title}


def _keep_title(request_id: str, title: str | None) -> store.LaunchRow | None:
    with _store() as conn:
        return None if conn is None else store.set_title(conn, request_id, title)


def running_entry(found: api.Running, known: dict[str, str] | None = None) -> dict[str, Any]:
    """A launch running now as `/api/running` sends it, with nothing joined: its folder
    is the last segment of its directory, and the directory itself is not sent; `known`
    as `harness_name` takes it. `round_step` (`{round, stage, step}`, its `role` left out),
    `warn_at` and `title` are the values its launch row records, each null where it
    records none."""
    return {"request_id": found.request_id, "harness": found.harness,
            "harness_name": harness_name(found.harness, known),
            "session_id": found.session_id, "name": found.name,
            "has_recorded_name": found.has_recorded_name, "identity": found.identity,
            "seat": found.seat, "where": {"target": found.target, "slot": found.slot,
                      "project_key": found.project_key,
                      "folder": os.path.basename(os.path.normpath(found.cwd))},
            "started_at": found.created_at, "model": found.model, "effort": found.effort,
            **UNJOINED,
            "round_step": None if found.round_step is None else dict(found.round_step),
            "warn_at": found.warn_at, "title": found.title}


_installed_lock = threading.Lock()
#: The harnesses last found installed, and when (`time.monotonic`); None before the first.
_installed: tuple[float, list[dict[str, str]]] | None = None


def _found(harness: str) -> bool:
    """Whether `moxi.harnesses.binary` finds `harness`'s program; a look-up that raises
    counts as not found."""
    try:
        from moxi.harnesses import binary

        return binary(harness) is not None
    except Exception:
        return False


def installed_harnesses() -> list[dict[str, str]]:
    """Each harness of `catalog.HARNESSES` whose program `moxi.harnesses.binary` finds, in
    that order, as `{harness, harness_name}`. The list is kept for `INSTALLED_KEEP_S`
    seconds before the programs are looked up again. Runs off the event loop, where
    `gather_running` runs. Never raises."""
    global _installed
    with _installed_lock:
        now = time.monotonic()
        if _installed is not None and now - _installed[0] < INSTALLED_KEEP_S:
            return [dict(one) for one in _installed[1]]
        known: dict[str, str] = {}
        found = [{"harness": harness, "harness_name": harness_name(harness, known)}
                 for harness in catalog.HARNESSES if _found(harness)]
        _installed = (now, found)
        return [dict(one) for one in found]


def gather_running(joined: Mapping[str, Mapping[str, Any]] | None = None,
                   live_rows: Callable[[], Sequence[store.LaunchRow]] | None = None,
                   ) -> dict[str, Any]:
    """The `running` topic's value, which `/api/running` answers too: every launch running
    now, newest first, with the facts `joined` holds for its request id laid over it,
    unless they hold a `session_id` other than the launch's, and `installed_harnesses`,
    the harnesses whose program is found (`installed_harnesses`), empty on an `error`.
    The launches are `api.running`'s, read now, or made from the live rows `live_rows`
    gives when it is given (the feed's `_LiveRows.rows`), as `api.running` makes them.
    Never raises."""
    try:
        found = api.running() if live_rows is None else api._running_of(
            (row, True) for row in live_rows()[:api._RUNNING_LIMIT])
    except Exception as exc:
        return _failed(exc, "gathering the running launches failed", count=0, sessions=[],
                       installed_harnesses=[])
    kept = joined or {}
    known: dict[str, str] = {}
    entries = []
    for launch in found:
        facts = kept.get(launch.request_id) or {}
        if facts.get("session_id", launch.session_id) != launch.session_id:
            facts = {}
        entries.append({**running_entry(launch, known),
                        **{key: facts[key] for key in UNJOINED if key in facts}})
    return _up(count=len(entries), sessions=entries,
               installed_harnesses=installed_harnesses())


class _Version:
    """The store's data version, read on one connection kept open: SQLite moves it each
    time another connection commits, plus `tick.queue_stamps()` for the queue's room
    answers and rotation presets. Read from the poller's worker thread, one read at a
    time."""

    def __init__(self) -> None:
        self.conn: sqlite3.Connection | None = None
        self.opened = 0

    def read(self) -> tuple[tuple[int, int] | None, tuple[int, int] | None,
                            tuple[int, int] | None]:
        """`(db version, queue-room stamp, presets stamp)`, each None while its file
        doesn't exist or can't be read. A connection opened again counts as a move, since
        the version is a count kept per connection."""
        db_part: tuple[int, int] | None = None
        try:
            if self.conn is None:
                self.conn = core_store.connect(store.path(), create=False, timeout_s=1.0,
                                               check_same_thread=False)
                self.opened += 1
            db_part = (self.opened, self.conn.execute("PRAGMA data_version").fetchone()[0])
        except Exception as exc:
            if not isinstance(exc, core_store.StoreError) or isinstance(
                    exc, core_store.StoreTooNew):
                _log_once(exc, "reading the launch log's data version failed")
            self.close()
        room_part, presets_part = tick.queue_stamps()
        return db_part, room_part, presets_part

    def close(self) -> None:
        if self.conn is not None:
            with suppress(Exception):
                self.conn.close()
            self.conn = None


class _LiveRows:
    """The live launches' rows (`live`), read once for each rebuild the feed asks for, and
    shared by the topics `sessions` and `running`, whose gathers run in threads of their
    own.

    `advance` raises its number; the first `rows` asked at a number reads the rows, under
    the lock, and a `rows` asked meanwhile waits for that read and takes the same answer:
    the rows, or the exception the read raised. Rows are kept until the read at a later
    number replaces them; an exception is given only at the number it was raised at, and
    `drop_failed` forgets it, so the next `rows` reads anew."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.number = 0
        self._read_at: int | None = None
        self._found: list[store.LaunchRow] | Exception = []

    def advance(self) -> None:
        """Make the next `rows` read the live launches anew."""
        with self._lock:
            self.number += 1

    def drop_failed(self) -> None:
        """Forget a read that raised, so that the next `rows` reads anew; rows read are
        kept."""
        with self._lock:
            if isinstance(self._found, Exception):
                self._read_at = None

    def rows(self) -> list[store.LaunchRow]:
        """The live launches' rows read at the current number, read now when none were,
        newest first. Raises what that read raised."""
        with self._lock:
            if self._read_at != self.number:
                try:
                    self._found = _read_live()
                except Exception as exc:
                    self._found = exc
                self._read_at = self.number
            found = self._found
        if isinstance(found, Exception):
            raise found
        return found


def _read_live() -> list[store.LaunchRow]:
    """The live launches' rows (`live`), `[]` with no launch log."""
    with store.reading() as conn:
        return [] if conn is None else live(conn)


class _Feed:
    """The topics, a Snapshot for each, the poller and the joiner, on one event loop.

    Each rebuild the feed asks for (`on_changed`) reads the live launches once for both
    topics that show them, `sessions` and `running` (`_LiveRows`); a join pass's rebuild of
    `running` takes the rows read last. `/api/running` reads anew at each call.

    The joiner (`joiner.Joiner`) keeps, by request id, the facts of a running launch read
    beyond the launch log (the keys of `UNJOINED`), which `gather_running` lays over that
    launch's entry. Its task runs one pass at a time, off the poller, which never awaits
    it: a pass when the set of running launches and their session ids changed, else
    `joiner.JOIN_EVERY` seconds after the last pass ended. Each pass asks the `running`
    topic for a rebuild once its facts are kept; `joined_once` is set at the first."""

    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.topics = lb.Topics(*TOPICS)
        self.joiner = joiner.Joiner()
        self.live_rows = _LiveRows()
        self.snapshots = (lb.Snapshot(self.sessions, self.topics, "sessions"),
                          lb.Snapshot(gather_launches, self.topics, "launches"),
                          lb.Snapshot(self.running_topic, self.topics, "running"),
                          lb.Snapshot(gather_queue, self.topics, "queue"))
        self.version = _Version()
        self.joined_once = asyncio.Event()
        self._wake = asyncio.Event()
        self._keys: frozenset[tuple[str, str | None]] | None = None
        self._first_wait: asyncio.Task[Any] | None = None
        self.task = loop.create_task(self._poll(), name="launcher state poller")
        self.join_task = loop.create_task(self._join(), name="launcher joiner")

    async def _poll(self) -> None:
        seen: object = _NEVER
        due = 0.0
        while True:
            try:
                version = await aio.offload(self.version.read)
                now = time.monotonic()
                if version != seen or now >= due:
                    seen, due = version, now + REGATHER
                    await self.on_changed()
            except Exception as exc:
                _log_once(exc, "the state poller failed")
            await asyncio.sleep(TICK)

    async def _join(self) -> None:
        while True:
            try:
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), joiner.JOIN_EVERY)
                self._wake.clear()
                await self.joiner.run(self._published)
            except Exception as exc:
                _log_once(exc, "a join pass failed")

    async def _published(self) -> None:
        self.live_rows.drop_failed()
        await self.snapshots[2].on_changed()
        self.joined_once.set()

    async def first_join(self) -> None:
        """At the first call, wait for the first join pass to be published, for at most
        `FIRST_JOIN_WAIT_S` seconds; calls made while that wait runs share it, and later
        calls return at once."""
        if self._first_wait is None:
            self._first_wait = self.loop.create_task(self._wait_first())
        await asyncio.shield(self._first_wait)

    async def _wait_first(self) -> None:
        with suppress(TimeoutError):
            await asyncio.wait_for(self.joined_once.wait(), FIRST_JOIN_WAIT_S)

    def sessions(self) -> dict[str, Any]:
        """The `sessions` topic's value, of the live rows `live_rows` keeps."""
        return gather_sessions(self.live_rows.rows)

    def running_topic(self) -> dict[str, Any]:
        """The `running` topic's value, of the live rows `live_rows` keeps (`running`)."""
        return self._running(self.live_rows.rows)

    def running(self) -> dict[str, Any]:
        """`/api/running`'s value: the launches running now, read anew, with the facts
        the joiner keeps laid over them. A change in the set of running launches and their
        session ids wakes the joiner."""
        return self._running(None)

    def _running(self, live_rows: Callable[[], Sequence[store.LaunchRow]] | None,
                 ) -> dict[str, Any]:
        value = gather_running(self.joiner.joined(), live_rows)
        keys = frozenset((entry["request_id"], entry["session_id"])
                         for entry in value["sessions"])
        if keys != self._keys:
            self._keys = keys
            self.wake()
        return value

    def wake(self) -> None:
        """Ask the joiner for a pass now, from any thread. A pass running goes on to its end,
        and the next starts after it, so one pass runs at a time."""
        with suppress(RuntimeError):    # the loop has closed
            self.loop.call_soon_threadsafe(self._wake.set)

    async def on_changed(self) -> None:
        """Ask each topic for one rebuild, the live launches read once for them all
        (`live_rows`); a gather that raises is logged and the others still run."""
        self.live_rows.advance()
        done = await asyncio.gather(*(s.on_changed() for s in self.snapshots),
                                    return_exceptions=True)
        for result in done:
            if isinstance(result, Exception):
                _log_once(result, "a topic's gather failed")


_NEVER = object()
_current: _Feed | None = None


def _feed() -> _Feed:
    # A page server runs one loop for its life; a loop of its own per in-process test
    # gets a fresh feed, since a task and its Snapshots belong to one loop.
    global _current
    loop = asyncio.get_running_loop()
    if _current is None or _current.loop is not loop:
        _current = _Feed(loop)
    return _current


async def events(call: Any) -> Any:
    """`GET /api/events`: the stream over the `sessions`, `launches` and `running` topics.
    Its first call, or the first of `/api/running`, starts the poller."""
    return call.stream(_feed().topics)


async def read_running(call: Any) -> dict[str, Any]:
    """`GET /api/running`: the launches running now, with the facts the feed keeps. It
    starts the feed as the stream route does, so a reader that never opens the stream,
    the phone, keeps it running. The feed's first call waits for its first join pass, for
    at most `FIRST_JOIN_WAIT_S` seconds; no later call waits."""
    feed = _feed()
    with call.busy("read"):
        await feed.first_join()
        return await aio.offload(feed.running)


# -- the ticket -----------------------------------------------------------------------------

#: The ticket key's file under the launcher's state root, and its length in bytes.
KEY_FILE = "page.key"
KEY_BYTES = 32
_key_lock = threading.Lock()


def page_key(env: Mapping[str, str] | None = None) -> bytes:
    """The key tickets are signed with: 32 random bytes in `STATE/page.key` (0600), made
    at first use. A file of any other length is replaced, which voids the tickets out."""
    path = Layout(store.MODULE).state_dir(env) / KEY_FILE
    with _key_lock:
        try:
            key = path.read_bytes()
        except FileNotFoundError:
            key = b""
        if len(key) != KEY_BYTES:
            key = secrets.token_bytes(KEY_BYTES)
            files.private_dir(path.parent)
            files.atomic_write(path, key, mode=0o600)
        return key


def canonical(body: Mapping[str, Any], request_id: str, expires: int) -> bytes:
    """The request a ticket is issued for, as the bytes it signs: the preset, the values,
    the rows left out and the rows filled in (each sorted) and `off_posture` as the page
    sent them, the request id, the expiry and the resolution when the preview bound one."""
    asked = {"seat": body.get("seat"), "project_preset": body.get("project_preset"),
             "values": body.get("values") or {},
             "leave_out": sorted(body.get("leave_out") or []),
             "off_posture": bool(body.get("off_posture", False)),
             "filled": sorted(body.get("filled") or []),
             "request_id": request_id, "expires": expires}
    if body.get("resolution") is not None:
        asked["resolution"] = body["resolution"]
    return json.dumps(asked, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode()


def _signed(body: Mapping[str, Any], request_id: str, expires: int) -> str:
    return hmac.new(page_key(), canonical(body, request_id, expires),
                    hashlib.sha256).hexdigest()


def ticket(body: Mapping[str, Any], request_id: str,
           now: float | None = None) -> tuple[str, str]:
    """A ticket to launch `body` as `request_id`, and when it expires: it lives
    `page.launch_wait_s` seconds. It is `<request id>.<expiry>.<hmac>`."""
    wait = int(settings.current()["page.launch_wait_s"])
    expires = int(time.time() if now is None else now) + wait
    at = store.stamp(datetime.fromtimestamp(expires, timezone.utc))
    return f"{request_id}.{expires}.{_signed(body, request_id, expires)}", at  # noqa: MX7 -- a signed token


def verify(body: Mapping[str, Any],
           now: float | None = None) -> tuple[str | None, dict[str, Any] | None]:
    """`(request id, None)` when `body`'s ticket was issued for exactly this request and
    has not expired, else `(None, refusal)`."""
    parts = str(body.get("ticket", "")).rsplit(".", 2)
    if len(parts) == 3 and common.plain_name(parts[0]) and parts[1].isdigit():
        request_id, expires = parts[0], int(parts[1])
        # Bytes, since a text comparison raises on a character outside ASCII.
        signed = _signed(body, request_id, expires).encode()
        if hmac.compare_digest(parts[2].encode("utf-8", "replace"), signed):
            if (time.time() if now is None else now) <= expires:
                return request_id, None
            return None, {"code": "expired", "row": None,
                          "problem": "the ticket for this launch has expired",
                          "hint": "preview the launch again"}
    return None, {"code": "bad-ticket", "row": None,
                  "problem": "the ticket was not issued for this launch as it is now",
                  "hint": "preview the launch again, and launch what it shows"}


# -- the form's values as a launch request ------------------------------------------------------


def _refusal(error: BaseException) -> dict[str, Any]:
    return job.refused_detail(error)


def _is_path(row: catalog.Row) -> bool:
    return row.type == "path" or (row.type == "list" and row.items == "path")


def tokens(values: Mapping[str, Any], harness: str,
           available: Callable[[str], bool],
           target: object = None) -> tuple[list[str], dict[str, object]]:
    """The form's values as the words a `harness` launch's command line would type,
    each with its row's option, and the values the command line can't type (an optional
    switch set off, a list emptied), already typed. A value spelled as the command line
    spells it; a path must be absolute (or start with `~`), since the page server's own
    directory means nothing to the user. Raises a refusal for a row the harness doesn't
    have or this install doesn't offer on `target`, and for a bad spelling."""
    words: list[str] = []
    typed: dict[str, object] = {}
    extra: list[str] = []
    for name, value in values.items():
        row = catalog.row(harness, name)
        if row is None:
            raise catalog.BadValue(name, f"{name} is not a {harness} row or a launcher row",
                                   f"leave {name} out of a {harness} launch")
        if name == catalog.EXTRA:
            extra = [str(word) for word in value]
            continue
        items = value if isinstance(value, list) else [value]
        if _is_path(row):
            for item in items:
                if item and not Path(item).expanduser().is_absolute():
                    raise catalog.BadValue(name, f"{name} is the relative path {item!r}",
                                           "give an absolute path, or one starting with ~")
        option = row.option
        if isinstance(value, list):
            if value:
                words += [f"{option}={item}" for item in value]
                continue
            direct: object = []
        elif row.type == "bool":
            if value not in ("true", "false"):
                raise catalog.BadValue(name, f"{name} is {value!r}, not true or false",
                                       f"set {name} to true or false")
            words.append(option if value == "true" else f"--no-{option[2:]}")
            continue
        elif row.optional_value and value in ("true", "false"):
            if value == "true":
                words.append(option)
                continue
            direct = False
        else:
            words.append(f"{option}={value}")
            continue
        why = row.unoffered(available, harness, target)
        if why is not None:
            raise catalog.NeedsModule(row, *why)
        typed[name] = row.check(direct)
    return words + (["--", *extra] if extra else []), typed


#: The rows that exclude each other: the place rows, and each text's two spellings. The
#: resolver takes one place, and one spelling of a text, from the latest layer that names
#: one.
_GROUPS = (presets.PLACE_ROWS, *presets.TWO_SPELLINGS)


def _both(name: str) -> catalog.BadValue:
    return catalog.BadValue(name, f"{name} is both given and left out",
                            f"give {name} or leave it out, not both")


def _shipped_harness() -> str:
    return str(catalog.launcher()["harness"].default)


def _named_preset(found: presets.Presets, seat: str | None,
                  project_preset: str | None) -> presets.Preset | None:
    if seat:
        return found.get("seat", seat)
    if project_preset:
        return found.get("project", project_preset)
    return None


def launch_request(body: Mapping[str, Any], request_id: str, *,
                   preset_book: presets.Presets | None = None):
    """The `api.LaunchRequest` the page's `body` asks for, under `request_id`, marked
    `from_page`, and the words of its `moxi launcher run` command, which carry no such
    mark.

    `body` carries the whole form: `values`, each field showing a value, and `leave_out`,
    each field shown empty. A row in both, and `harness` left out, are refused
    `bad-value`. An emptied list, and a switch with an optional value set off, read as
    left out. Each value is read as typed, as the command line reads it: its words go
    through `catalog.parse` for the launch's harness (`values["harness"]`, else the
    layers'), and a row its target (`values["target"]`, else the layers',
    `presets.target_of`) doesn't take is refused, but for a value equal to the row's
    default, such as a switch whose default is on sent on, which is dropped. Then each row is compared with what
    `presets.layered` gives it for the same preset, harness and target: a value equal to
    it is dropped, and the rest are typed. A
    leave-out is kept when `[defaults]` or the preset names the row itself, the place and
    one-spelling rules kept that layer's value, and the value is set; else it is dropped,
    since no layer's choice is there to remove. Who set the row counts, not its value: a
    preset's `recycle_at_limit = "off"` is the shipped word and still chosen, so leaving it out
    removes it. A row the harness doesn't offer that `body` leaves out is
    taken out of the layers before the preset is laid, and stays left out when a layer
    names it. A typed row of a group (`_GROUPS`) makes every other value of that group in
    `body` typed too, so the resolver refuses two. The harness is typed only when it is
    not the layers'. Of the rows `body` names in `filled`, those that are typed are the
    request's `filled`. Raises a refusal."""
    seat = body.get("seat") or None
    project_preset = body.get("project_preset") or None
    values = dict(body.get("values") or {})
    asked_out = list(dict.fromkeys(body.get("leave_out") or ()))
    for name in asked_out:
        if name == "harness":
            raise catalog.BadValue(name, "harness can't be left out: a launch needs one",
                                   "give the harness to launch, or leave it to the preset")
        if name in values:
            raise _both(name)
    available = _available()
    found = presets.read() if preset_book is None else preset_book
    form_version = body.get("form_version")
    if form_version is not None and form_version != launch_resolution.form(
            found, _named_preset(found, seat, project_preset)):
        raise launch_resolution.Changed()
    asked = presets.Request(seat=seat, project_preset=project_preset)
    harness = values.get("harness") or presets.harness_of(
        replace(asked, left_out=tuple(asked_out)), presets=found)
    if harness not in catalog.HARNESSES:
        raise catalog.BadValue("harness", f"harness cannot be {harness!r}",
                               f"set it to one of {', '.join(catalog.HARNESSES)}")
    # A row's empty state is a leave-out, however the form spells it.
    for name, value in list(values.items()):
        row = catalog.row(harness, name)
        if value == [] or (row is not None and row.optional_value and value == "false"):
            del values[name]
            asked_out.append(name)

    target = values.get("target") or presets.target_of(
        replace(asked, left_out=tuple(asked_out)), presets=found)
    words, direct = tokens(values, harness, available, target)
    parsed = catalog.parse(words, harness, available=available,
                           off_posture=bool(body.get("off_posture", False)),
                           source="the page")
    sent: dict[str, object] = {**parsed.values, **direct}
    if parsed.extra:
        sent[catalog.EXTRA] = list(parsed.extra)

    offered = catalog.offered(harness, available, target)
    for name in list(sent):
        row = catalog.row(harness, name)
        if name not in offered and row is not None and row.settable:
            if sent[name] == row.default:
                # The form's default for a row only other targets take, such as a box
                # ticked by default: the same as not sent.
                del sent[name]
                continue
            raise catalog.NeedsModule(
                row, *(row.unoffered(available, harness, target) or ()))
    unoffered = tuple(name for name in asked_out if name not in offered)
    laid = presets.layered(replace(asked, left_out=unoffered), harness=harness,
                           target=target, presets=found, available=available)
    layered = laid.values

    typed = {name: value for name, value in sent.items() if value != layered[name]}
    for group in _GROUPS:
        if any(name in typed for name in group):
            typed.update({name: sent[name] for name in group if name in sent})
    preset = _named_preset(found, seat, project_preset)
    # A row this harness doesn't offer has no layered value: its leave-out stays while a
    # layer names it, since the preset is laid for this harness only without it.
    named = {*found.defaults, *(preset.values if preset is not None else ())}
    left_out = tuple(
        name for name in asked_out
        if name.startswith(children.LEAVE_OUT_PREFIX)
        or (name in named if name not in offered
            else laid.sources[name] in (presets.DEFAULTS, presets.PRESET)
            and catalog.is_set(layered[name])))

    extra = typed.pop(catalog.EXTRA, ())
    off_posture = bool(body.get("off_posture", False))
    filled = tuple(name for name in dict.fromkeys(body.get("filled") or ())
                   if name in typed or (name == catalog.EXTRA and extra))
    request = api.LaunchRequest(seat=seat, project_preset=project_preset, typed=typed,
                                extra=tuple(extra), off_posture=off_posture,
                                from_page=True, extra_source="the page",
                                left_out=left_out, filled=filled, request_id=request_id)
    command = ["moxi", "launcher", "run"]
    if seat:
        command += ["--seat", seat]
    if project_preset:
        command += ["--project-preset", project_preset]
    if off_posture:
        command.append("--off-posture")
    kept, _ = tokens({name: values[name] for name in values
                      if name in typed and name != catalog.EXTRA}, harness, available,
                     target)
    command += kept
    for name in left_out:
        command += ["--leave-out", name]
    return request, command + (["--", *extra] if extra else [])


# -- what an earlier launch was asked for ---------------------------------------------------

#: The sources of a value the launch's own request gave: typed, or filled in from an
#: earlier launch.
GIVEN = (presets.TYPED, api.LAST)
#: The rows that say where a launch runs, which a launch made again never takes from the
#: earlier one.
_WHERE_IT_RAN = ("target", "slot")
_PLACE_ROWS = presets.PLACE_ROWS
_BRIEF_ROWS = ("brief", "brief_file")


def _a_row(name: str) -> bool:
    return name in catalog.launcher() or any(name in catalog.load(h)
                                             for h in catalog.HARNESSES)


def request_of(row: store.LaunchRow, available: Callable[[str], bool]) -> dict[str, Any]:
    """The request the launch `row` was made with, read from the sources it recorded:
    `seat`, `project_preset`, `values`, `leave_out` and `off_posture` as a body of
    `/api/preview` holds them, and `not_offered`. It holds only what that launch's own
    request gave, never a value the launch got from its preset, `[defaults]` or a
    shipped default.

    `values` has each row whose source is typed or filled in, spelled as the form
    spells it, but: `target` and `slot` are never there; the place is `cwd` alone, the
    folder the launch ran in, when the request named the place or no layer did (the
    launch then started in its caller's directory), and absent when the preset or
    `[defaults]` named it; the brief is `brief` alone, the text the launch read,
    whichever spelling gave it. A row this install no longer offers for the launch's
    harness on any of its targets (`catalog.offered_somewhere`, since the request
    hands on no target) is named in `not_offered` instead. `leave_out` has each row the request
    left out, and each one it set to nothing (a list emptied, a switch with an optional
    value set off, a text emptied). A brief row is there only when `brief` is not in
    `values`, and both are there when the request left one out and the launch read no
    brief, so a preset's brief is not given again to a launch that read none. `row` must be a
    launch that recorded its sources. An older row without `requested_left_out` hands
    on each row with source `left-out`."""
    stored = row.values
    sources: Mapping[str, str] = stored["sources"]
    requested_left_out = stored.get(api.REQUESTED_LEFT_OUT, sources)
    left_out_by_request = {name for name in requested_left_out
                           if sources.get(name) == presets.LEFT_OUT}
    offered = catalog.offered_somewhere(row.harness, available)
    values: dict[str, Any] = {}
    leave_out: list[str] = []
    not_offered: list[str] = []
    for name, source in sources.items():
        if name in (*_WHERE_IT_RAN, *_PLACE_ROWS, *_BRIEF_ROWS):
            continue
        if source == presets.LEFT_OUT:
            if name in left_out_by_request and _a_row(name):
                leave_out.append(name)
            continue
        if source not in GIVEN:
            continue
        if name not in offered:
            not_offered.append(name)
            continue
        value, items = _value_of(offered[name], stored.get(name))
        if items is not None:
            values[name] = items
        elif value is not None:
            values[name] = value
        else:
            leave_out.append(name)
    if sources.get("cwd") in (*GIVEN, presets.SHIPPED, presets.LEFT_OUT):
        values["cwd"] = row.cwd
    if any(sources.get(name) in GIVEN for name in _BRIEF_ROWS) and row.brief:
        values["brief"] = row.brief
    left = [name for name in _BRIEF_ROWS if name in left_out_by_request
            or (sources.get(name) in GIVEN and not row.brief)]
    if left and not row.brief:
        # The launch read no first turn: neither spelling may give one again.
        left = list(_BRIEF_ROWS)
    leave_out += [name for name in left if name not in values and _a_row(name)]
    seat = row.preset_name if row.preset_kind == "seat" else None
    project_preset = row.preset_name if row.preset_kind == "project" else None
    return {"seat": seat, "project_preset": project_preset, "values": values,
            "leave_out": leave_out, "off_posture": bool(stored.get("off_posture", False)),
            "not_offered": not_offered}


def body_of(handed: Mapping[str, Any]) -> dict[str, Any]:
    """What `request_of` handed back as a body of `/api/preview`: a preset only when the
    launch named one, and no `not_offered`."""
    body = {key: handed[key] for key in ("values", "leave_out", "off_posture")}
    for key in ("seat", "project_preset"):
        if handed[key]:
            body[key] = handed[key]
    return body


def handed_rows(values: Mapping[str, Any]) -> list[dict[str, Any]]:
    """A request's `values` as rows: a list in `items`, any other value in `value`."""
    return [{"name": name, "value": None if isinstance(value, list) else value,
             "items": value if isinstance(value, list) else None}
            for name, value in values.items()]


# -- whose launch -----------------------------------------------------------------------------

#: The keys a read of earlier launches is asked by; the first given decides.
WHOSE = ("seat", "project", "cwd")


def whose(query: Mapping[str, Any]) -> tuple[str, str] | None:
    """Which launches `query` asks about: `(key, value)` for the first of `seat`,
    `project` and `cwd` it gives, a folder made absolute; None when it gives none."""
    for key in WHOSE:
        value = query.get(key)
        if value:
            return key, _norm_dir(value) if key == "cwd" else value
    return None


def _norm_dir(text: str) -> str:
    return os.path.normpath(os.path.expanduser(text))


def _is_of(row: store.LaunchRow, key: str, value: str, *, seats: bool = False) -> bool:
    seat = row.preset_kind == "seat"
    if key == "seat":
        return seat and row.preset_name == value
    if key == "project":
        return (seats or not seat) and row.project_key == value
    return not seat and _norm_dir(row.cwd) == value


def made_again(row: store.LaunchRow, by: str) -> bool:
    """Whether `row` is a launch the page offers to make again: one `by` made
    (`store.launched_by`: not failed, no relaunch or resume, not in a scratch folder)
    that recorded where its values came from. A launch made by an older launcher did
    not, so what its request gave can't be told from what its preset gave."""
    return store.launched_by(row, by) and isinstance(row.values.get("sources"), dict)


def launches_of(conn: sqlite3.Connection | None, key: str, value: str, *,
                seats: bool = False) -> list[store.LaunchRow]:
    """The launches of a seat (`key` `seat`: its preset, wherever it ran), a project
    (`project`: its key, and no seat named, unless `seats`) or a folder (`cwd`: it ran
    there, and no seat named) that `made_again` counts and the run queue did not make
    (`waiter.is_queued`), newest first, among the newest `store.PLACES_SCAN` rows of the
    log."""
    if conn is None:
        return []
    actor = first.actor()
    return [row for row in store.log(conn, limit=store.PLACES_SCAN)
            if made_again(row, actor) and not waiter.is_queued(row.values)
            and _is_of(row, key, value, seats=seats)]


# -- /api/last ------------------------------------------------------------------------------


#: The rows of a launch's comms identity, which `/api/last` hands back in `identities`,
#: never as the newest launch's request gave them.
IDENTITY_ROWS = ("identity", "scope")
def default_harnesses() -> tuple[str, ...]:
    """The harnesses a default identity is offered for: those whose `catalog.traits`
    say the harness binds its own identity, rather than none or a wrapper."""
    return tuple(h for h in catalog.HARNESSES if catalog.traits(h).identity == "own")
#: The launch states of a launch that has not yet started, whose identity is not yet
#: bound.
NOT_STARTED = ("spawning", "failed")
#: The project kind of an agent's home, whose default identity is its own key.
AGENT_KIND = "agent"


def last(query: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/last`'s answer: for the newest launch of the seat, project or folder asked
    for, when it was made, its harness, and each value its own request gave
    (`request_of`) for a row that may be filled from an earlier launch (`carry`) but the
    identity and scope; and the comms identity each harness fills with (`identities_of`),
    which for a project reads its seats' launches too. With no such launch, no `at`, no
    harness and no values; with no key asked, nothing."""
    none = _up(at=None, harness=None, values=[], identities=[])
    key = whose(query)
    if key is None:
        return none
    with _store() as conn:
        found = launches_of(conn, *key)
        binding = launches_of(conn, *key, seats=True) if key[0] == "project" else found
    named = identities_of(binding, query, key)
    if not found:
        return {**none, "identities": named}
    row = found[0]
    values = request_of(row, _available())["values"]
    kept = {name: value for name, value in values.items() if name not in IDENTITY_ROWS
            and getattr(catalog.row(row.harness, name), "carry", False)}
    return _up(at=row.created_at, harness=row.harness, values=handed_rows(kept),
               identities=named)


def identities_of(found: list[store.LaunchRow], query: Mapping[str, Any],
                  key: tuple[str, str]) -> list[dict[str, Any]]:
    """The comms identity a form drawn for each harness fills with, for the launches
    `found` (newest first) of what `query` asks for (`key`): the name the newest launch of
    that harness bound (`binding_launch`) and when that launch was made, whatever comms
    says of it now; else, for a harness in `default_harnesses()`, `default_identity` with no
    time. Each carries comms' refusal of a launch under that name (`comms_refusal`), a
    retired name's among them, null when comms lets it through, and the note a live
    namesake in a project scope gives (`namesake_note`), null with none. A harness whose
    identity row is not carried, or that has neither, is left out; the scope is the empty
    one, which comms reads as global."""
    out: list[dict[str, Any]] = []
    unbound: list[str] = []
    said: dict[str, catalog.Refused | None] = {}
    live: list[tuple] = []

    def refusal_of(name: str) -> catalog.Refused | None:
        if name not in said:
            said[name] = comms_refusal(name)
        return said[name]

    def identity_entry(harness: str, name: str, at: str | None) -> dict[str, Any]:
        if not live:
            live.append(live_bindings())
        return _identity(harness, name, at, refusal_of(name), namesake_note(name, live[0]))

    for harness in catalog.HARNESSES:
        if not getattr(catalog.row(harness, "identity"), "carry", False):
            continue
        row = binding_launch(found, harness)
        name = _bare(row.identity) if row is not None else ""
        if row is not None and name:
            out.append(identity_entry(harness, name, row.created_at))
        elif harness in default_harnesses():
            unbound.append(harness)
    default = default_identity(query, *key) if unbound else None
    if default is not None:
        out += [identity_entry(harness, default, None) for harness in unbound]
    return out


def _identity(harness: str, name: str, at: str | None, refused: catalog.Refused | None,
              note: str | None) -> dict[str, Any]:
    return {"harness": harness, "identity": name, "at": at,
            "refused": None if refused is None else _refused(refused), "note": note}


def live_bindings() -> tuple:
    """The names live sessions hold now, as comms' roster lists them (each with its
    `name` and `qualified`); empty when comms is not installed or can't be read."""
    roster = getattr(joiner.comms_api(), "roster", None)
    if roster is None:
        return ()
    try:
        return tuple(roster().bound)
    except Exception:  # noqa: BLE001  (comms down: nothing to note)
        return ()


def namesake_note(name: str, bound: tuple) -> str | None:
    """The note beside an identity filled at the global scope when a live session holds the
    same name in a project scope, so a launch meant for that binding picks its scope;
    None with no such session."""
    for agent in bound:
        qualified = str(getattr(agent, "qualified", "") or "")
        if getattr(agent, "name", None) == name and "@" in qualified:
            return (f"{qualified} is live in its project scope; the global name is the one "
                    "filled. Pick that scope only if you mean that binding")
    return None


def _bare(identity: str | None) -> str:
    """A comms identity without its scope."""
    return (identity or "").split("@", 1)[0]


def comms_refusal(name: str) -> catalog.Refused | None:
    """comms' refusal of a launch under `name` at the global scope (`identity.check`), as
    a launch meets it: held, reserved, retired, not a name a launch can claim, or comms
    not answering; None when comms lets it through, is not installed, or can't be
    asked at all."""
    try:
        return identity.check(name, None, joiner.comms_api())
    except Exception:  # noqa: BLE001  (comms can't say: nothing to show)
        return None


def binding_launch(found: list[store.LaunchRow], harness: str) -> store.LaunchRow | None:
    """The newest launch in `found` (newest first) of `harness` that bound a comms name;
    None when none did. A launch not yet started, or failed, binds none."""
    for row in found:
        if row.harness != harness or row.state in NOT_STARTED:
            continue
        if _bare(row.identity):
            return row
    return None


def default_identity(query: Mapping[str, Any], key: str, value: str) -> str | None:
    """The comms name a launch of the seat or project asked for defaults to when no launch
    of it bound one; None for a folder, or when there is none.

    On a seat that sets no identity, of the project the query names (else the one the
    seat names as its `project` or `home`): the seat's own name when the project has an
    agent of that name. Else, with a project: its own key when its kind is `agent`, else
    its `lead` when set, else `<key>-lead` when comms lists that name, bound or standing,
    in any scope."""
    if key == "cwd":
        return None
    project_key = value
    if key == "seat":
        try:
            seat = presets.read().get("seat", value)
        except REFUSALS:
            return None
        if seat.values.get("identity"):
            return None
        project_key = (query.get("project") or seat.values.get("project")
                       or seat.values.get(presets.HOME) or "")
        project = _project(project_key)
        if project is not None and value in (getattr(project, "agents", None) or ()):
            return value
    else:
        project = _project(project_key)
    if project is None:
        return None
    if getattr(project, "kind", None) == AGENT_KIND:
        return str(project.key)
    if getattr(project, "lead", None):
        return str(project.lead)
    guess = f"{project.key}-lead"
    return guess if _comms_lists(guess) else None


def _project(key: str) -> Any | None:
    """The project `key` names, by projects; None without projects or for no project."""
    if not key or not _available()("projects"):
        return None
    try:
        return presets.projects_api("this", _available()).get(key)
    except Exception:  # noqa: BLE001  (no project there: no default)
        return None


def _comms_lists(name: str) -> bool:
    """Whether comms' roster lists `name`, bound or standing, in any scope; False when
    comms is not installed or can't be read."""
    api_ = joiner.comms_api()
    roster = getattr(api_, "roster", None)
    if roster is None:
        return False
    try:
        got = roster()
    except Exception:  # noqa: BLE001  (comms down: no guess)
        return False
    return any(getattr(entry, "name", None) == name
               for entry in (*got.bound, *got.standing))


def read_last(call: Any) -> dict[str, Any]:
    """`GET /api/last`: what the newest launch of a seat, a project or a folder was
    asked for, to fill a new launch there."""
    with call.busy("read"):
        try:
            return last(call.query)
        except Exception as exc:
            return _failed(exc, "reading the last launch failed", at=None, harness=None,
                           values=[], identities=[])


def _command(words: list[str]) -> str:
    from .cli import command_line

    return command_line(words)


# -- /api/preview ---------------------------------------------------------------------------

#: The refusals a launch request meets in the launcher's own words.
REFUSALS = (catalog.Refused, ConfigError, core_store.StoreError)
#: What the page shows when the harness is not found where the launch would look.
NOT_ON_PATH = "{command} is not found on the PATH the launcher's page server searched: {path}"
NOT_ON_PATH_HINT = ("install it in a folder on that PATH, or give the UI shell a PATH that "
                    "holds it")


def _previewed(**answer: Any) -> dict[str, Any]:
    empty = {"refused": [], "harness": None, "mode": None, "target": None,
             "identity": None, "scope": None, "identity_filled": False, "argv": [],
             "stamps": [], "first_turn": None, "not_applied": [], "warnings": [],
             "left_out": [], "removes": [], "children": [], "command": None,
             "request_id": None, "ticket": None, "expires_at": None, "resolution": None}
    return {**empty, **answer}


def _with_filled_identity(body: Mapping[str, Any], name: str) -> dict[str, Any]:
    """`body` with a project preset's sequence-filled comms identity added to `values` and
    `filled` and removed from `leave_out`, which the ticket signs."""
    values = {**(body.get("values") or {}), "identity": name}
    leave_out = [row for row in (body.get("leave_out") or ()) if row != "identity"]
    filled = list(dict.fromkeys([*(body.get("filled") or ()), "identity"]))
    return {**body, "values": values, "leave_out": leave_out, "filled": filled}


def _with_identity_flag(words: list[str], name: str) -> list[str]:
    """`words` (`moxi launcher run ...`) carrying `--identity <name>` before any `--`."""
    flag = ["--identity", name]
    if "--" in words:
        at = words.index("--")
        return [*words[:at], *flag, *words[at:]]
    return [*words, *flag]


def on_path(composition: Any) -> dict[str, Any] | None:
    """The refusal of a launch whose command is not found on the PATH the launch job
    would start it with, the page server's, naming that PATH; None when it is found. The
    check is the target's own, as `launch` makes it."""
    env = common.child_env(os.environ, composition, modules.session_env())
    try:
        targets.get(composition.target).prepare(composition, env)
    except targets.NoCommand as exc:
        return {"code": exc.code, "row": None,
                "problem": NOT_ON_PATH.format(command=exc.command,
                                              path=env.get("PATH", os.defpath)),
                "hint": NOT_ON_PATH_HINT}
    return None


def key_overridden(composition: Any) -> dict[str, Any] | None:
    """The refusal of a launch whose settings name an `apiKeyHelper` while the environment
    the launch job would start it with, the page server's, holds a credential that takes
    precedence over it; None otherwise. The check is the one `launch` makes."""
    env = common.child_env(os.environ, composition, modules.session_env())
    found = key_helper.refusal(composition, env)
    return None if found is None else _refusal(found)


def _previewing(body: Mapping[str, Any], request_id: str, *, compare: bool = False):
    """The page's `body` as a launch under `request_id`: the request and its command's
    words, its resolved values, its composition, the refusals `api.check` finds, and
    whether a project preset's name sequence filled its identity. When it did, that same
    identity is pinned onto the preview and check requests and added as `--identity <name>`
    to the copied command. With `compare`, the result includes a version of the
    composed resolution. Raises a refusal the request, the resolver or the composer meets."""
    found = presets.read() if compare else None
    request, words = launch_request(body, request_id, preset_book=found)
    resolved = job.placed(request, preset_book=found)
    identity_filled = bool(resolved.identity
                           and resolved.sources.get("identity") == presets.FILLED)
    pinned = request
    if identity_filled and resolved.identity:
        pinned = replace(
            request,
            typed={**request.typed, "identity": resolved.identity},
            filled=tuple(dict.fromkeys([*request.filled, "identity"])),
        )
        words = _with_identity_flag(words, resolved.identity)
    if compare:
        composition, version = api.preview_resolution(pinned, preset_book=found)
    else:
        composition, version = api.preview(pinned), None
    checked = [_refusal(found) for found in api.check(pinned)]
    return request, words, resolved, composition, checked, identity_filled, version


def _preview_child(child: children.Child) -> dict[str, Any]:
    """One resolved child in the fixed response shape the page renders."""
    settings = child.settings
    report = settings.get("report") if isinstance(settings.get("report"), Mapping) else {}
    rows = settings.get("rows") if isinstance(settings.get("rows"), Mapping) else {}
    overrides = [{"name": name, "value": catalog.toml_literal(value)}
                 for name, value in rows.items()]
    return {"preset": child.preset, "origin": child.origin, "name": child.name,
            "start": str(settings["start"]), "route": str(settings["route"]),
            "target": [str(value) for value in settings["target"]],
            "lifetime": str(settings["lifetime"]),
            "report_to": str(report.get("to") or "none"), "overrides": overrides}


def _refusals(checked: list[dict[str, Any]], composition: Any) -> list[dict[str, Any]]:
    """`checked`, then, for a launch that is not in a terminal, the refusals the page
    server's environment gives it (`key_overridden`, `on_path`), each once. A terminal
    launch runs in the terminal's environment, which this server can't read."""
    here = ([] if composition.target == "terminal"
            else [key_overridden(composition), on_path(composition)])
    refused: list[dict[str, Any]] = []
    for found in [*checked, *here]:
        if found is not None and found not in refused:
            refused.append(found)
    return refused


def previewed(body: Mapping[str, Any]) -> dict[str, Any]:
    """What `/api/preview` answers for the page's `body`: what the launch would start,
    the rows it leaves out, every refusal `check` finds, and, when there is none and the
    target isn't `terminal`, a ticket to launch it. A terminal launch is answered with the command to
    copy instead."""
    request_id = str(uuid.uuid4())
    expected = body.get("resolution")
    compare = expected is not None or body.get("form_version") is not None
    try:
        request, words, resolved, composition, checked, identity_filled, version = _previewing(
            body, request_id, compare=compare)
        if expected is not None and version != expected:
            raise launch_resolution.Changed()
    except REFUSALS as exc:
        return _previewed(refused=[_refusal(exc)])
    terminal = composition.target == "terminal"
    refused = _refusals(checked, composition)
    bound = resolved.identity or None
    scope = (resolved.scope if bound and resolved.scope not in (None, "", "global")
             else None)
    signed = (_with_filled_identity(body, resolved.identity)
              if identity_filled and resolved.identity else body)
    if compare:
        signed = {**signed, "resolution": version}
    issued, expires_at = (None, None) if refused or terminal else ticket(signed, request_id)
    return _previewed(
        refused=refused, harness=composition.harness, mode=composition.mode,
        target=composition.target, identity=bound, scope=scope,
        identity_filled=identity_filled, argv=list(composition.argv),
        stamps=[{"name": str(k), "value": str(v)} for k, v in composition.env.items()],
        children=[_preview_child(child) for child in resolved.children],
        first_turn=composition.first, not_applied=list(composition.not_applied),
        warnings=list(composition.warnings), left_out=list(request.left_out),
        removes=list(composition.unset_env),
        command=_command(words) if terminal else None,
        request_id=None if issued is None else request_id, ticket=issued,
        expires_at=expires_at, resolution=version)


def _unexpected(err: BaseException, what: str) -> dict[str, Any]:
    _log_once(err, what)
    return {"code": "error", "row": None, "problem": UNEXPECTED.format(type(err).__name__),
            "hint": "try again; if it fails the same way, read the page server's log"}


def preview(call: Any) -> dict[str, Any]:
    """`POST /api/preview`: what the launch the form describes would start, its
    refusals, and a ticket to launch it."""
    with call.busy("preview"):
        try:
            return previewed(call.body)
        except Exception as exc:
            return _previewed(refused=[_unexpected(exc, "previewing a launch failed")])


# -- /api/recents and /api/recent ---------------------------------------------------------

#: How many earlier launches `/api/recents` lists.
RECENTS_MAX = 3
#: The longest `head` of a recent, in characters.
HEAD_MAX = 26
#: Why `/api/recent` can't run a launch again that is no recent.
NO_RECENT = ("launch {} is not one of your launches that can be run again: it failed, was "
             "a relaunch, a resume or a scratch launch, or was made by an older launcher")
NO_RECENT_HINT = "run again one of the launches the page lists"


def head(row: store.LaunchRow) -> str:
    """What a recent is called: the first whole words of its brief within `HEAD_MAX`
    characters (a longer first word cut there), else its model and effort, else its
    harness."""
    words = (row.brief or "").split()
    if words:
        said = words[0][:HEAD_MAX]
        for word in words[1:]:
            if len(said) + 1 + len(word) > HEAD_MAX:
                break
            said += " " + word
        return said
    named = (spelled(row.values.get(name)) for name in ("model", "effort"))
    return " · ".join(name for name in named if name) or row.harness


def recents(query: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/recents`' answer: the launches of the seat, project or folder asked for that
    can be run again, newest first, a launch whose `request_of` equals a newer one's left
    out, at most `RECENTS_MAX`; none when no key is asked."""
    key = whose(query)
    if key is None:
        return _up(recents=[])
    with _store() as conn:
        found = launches_of(conn, *key)
    available = _available()
    listed: list[dict[str, Any]] = []
    asked: list[dict[str, Any]] = []
    for row in found:
        handed = request_of(row, available)
        if handed in asked:
            continue
        asked.append(handed)
        listed.append({"request_id": row.request_id, "at": row.created_at, "head": head(row),
                       "target": row.target, "slot": row.slot})
        if len(listed) == RECENTS_MAX:
            break
    return _up(recents=listed)


def read_recents(call: Any) -> dict[str, Any]:
    """`GET /api/recents`: the launches of a seat, a project or a folder that can be run
    again."""
    with call.busy("read"):
        try:
            return recents(call.query)
        except Exception as exc:
            return _failed(exc, "reading the recent launches failed", recents=[])


def _not_again(refused: dict[str, Any]) -> dict[str, Any]:
    return _up(request=None, shows=None, refused=refused, resolution=None)


def danger(harness: str, values: Mapping[str, object]) -> list[str]:
    """The rows of a `harness` launch whose value is one of the row's `danger` values."""
    named = []
    for name, value in values.items():
        row = catalog.row(harness, name)
        if row is not None and spelled(value) in row.danger:
            named.append(name)
    return named


def recent(query: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/recent`'s answer for the launch `request`: its `request_of` with the
    query's `target`, and its `slot` (left out when none is given), resolved as
    `/api/preview` resolves a body, with no ticket. `shows` is what that resolution
    runs; `request.off_posture` is true exactly when a posture row of it is off its
    default, each named in `shows.off_posture`. A launch that is no recent of this user
    (`made_again`), and a request the launcher refuses now, is answered `refused`. A launch
    that ran on the `acp` target and is refused on the query's is resolved on `acp`, where
    it ran, since the page's default never names that target; its request's `target` then
    says so."""
    request_id = query["request"]
    with _store() as conn:
        row = None if conn is None else store.get(conn, request_id)
    if row is None or not made_again(row, first.actor()):
        return _not_again({"code": "no-recent", "row": None,
                           "problem": NO_RECENT.format(request_id), "hint": NO_RECENT_HINT})
    available = _available()
    handed = request_of(row, available)
    found = _again_on(handed, query["target"], query.get("slot"), available)
    if isinstance(found, dict) and row.target == "acp" and query["target"] != "acp":
        # The page's default never places a launch on the Sessions page, and a launch
        # there may hold what no other target takes, such as a plain harness's name.
        again = _again_on(handed, "acp", None, available)
        if not isinstance(again, dict):
            found = again
    if isinstance(found, dict):
        return _not_again(found)
    values, leave_out, resolved, composition, defaults, version = found
    off = presets.off_posture_rows(resolved.harness, resolved.values, resolved.sources,
                                   defaults, given=resolved.settings,
                                   persons=resolved.persons_launch)
    return _up(
        request={"seat": handed["seat"], "project_preset": handed["project_preset"],
                 "values": handed_rows(values), "leave_out": leave_out,
                 "off_posture": bool(off)},
        shows={"harness": resolved.harness, "model": spelled(resolved.values.get("model")),
               "effort": spelled(resolved.values.get("effort")),
               "prompt": composition.brief or None, "cwd": resolved.cwd,
               "project_key": resolved.project_key, "off_posture": off,
               "danger": danger(resolved.harness, resolved.values),
               "not_offered": handed["not_offered"]},
        refused=None, resolution=version)


def _again_on(handed: Mapping[str, Any], target: str, slot: object,
              available: Callable[[str], bool]) -> dict[str, Any] | tuple:
    """`handed` (`request_of`) resolved as a launch on `target`, in `slot` when one is
    given, as `/api/preview` resolves it, with the posture allowed so as to name the rows
    off it: its values, its leave_out, the resolution, the composition and the
    `[defaults]`; or the refusal, as `_refusal` words it."""
    values = {**handed["values"], "target": target}
    leave_out = list(handed["leave_out"])
    if slot:
        values["slot"] = slot
    else:
        leave_out.append("slot")
    asked = {**handed, "values": values, "leave_out": leave_out}
    try:
        request, _, resolved, composition, checked, _, version = _previewing(
            body_of({**asked, "off_posture": True}), str(uuid.uuid4()), compare=True)
        defaults = presets.layered(request, available=available).defaults
    except REFUSALS as exc:
        return _refusal(exc)
    refused = _refusals(checked, composition)
    if refused:
        return refused[0]
    return values, leave_out, resolved, composition, defaults, version


def read_recent(call: Any) -> dict[str, Any]:
    """`GET /api/recent`: an earlier launch's request, resolved as running it again now
    would resolve it, or why it can't run again."""
    with call.busy("read"):
        try:
            return recent(call.query)
        except Exception as exc:
            return _failed(exc, "reading a recent launch failed", request=None, shows=None,
                           refused=None, resolution=None)


# -- /api/launch ----------------------------------------------------------------------------

#: The 409 of a ticket used a second time.
USED = "the ticket for launch {} was used already; preview the launch again to launch it again"
#: The 409 of a resume's request id used a second time.
RESUME_USED = ("the request for launch {} was used already; resume the session from the page "
               "again")
#: The status path a page launch's 202 points to.
STATUS = "/api/launches?request={}"

# The call the launch job is started through, named here so a test can stand in for it.
_spawn = proc.spawn


def _new_request_id() -> str:
    return str(uuid.uuid4())


def _known(request_id: str) -> bool:
    """Whether the launch log has `request_id`'s row, or its refusal."""
    with _store() as conn:
        if conn is None:
            return False
        rows, refused, _, _ = _requested(conn, request_id)
        return bool(rows) or refused is not None


def _start_job(request_id: str) -> None:
    env = common.scrub(os.environ, modules.session_env())
    argv = [str(paths.script("moxi-launcher-job")), job.PAGE, request_id]
    _spawn(argv, detached=True, env=env, cwd=str(Layout(store.MODULE).state_dir()),
           output=targets.run_log(request_id))


def launched(body: Mapping[str, Any]) -> Any:
    """What `/api/launch` answers for the page's `body`: 202 with the status path once the
    launch job is started, a refusal before that, or a 409 for a ticket used already."""
    request_id, refused = verify(body)
    if refused is not None:
        return {"refused": refused, "command": None}
    try:
        if body.get("resolution") is None:
            request, words = launch_request(body, request_id)
            resolved = job.placed(request)
        else:
            request, words, resolved, _, _, _, version = _previewing(body, request_id, compare=True)
            if version != body["resolution"]:
                raise launch_resolution.Changed()
    except REFUSALS as exc:
        return {"refused": _refusal(exc), "command": None}
    if resolved.target == "terminal":
        return {"refused": {"code": "terminal", "row": "target",
                            "problem": "a launch in a terminal is not run by the page",
                            "hint": "run its command in a terminal of your own"},
                "command": _command(words)}
    return _run_job(request_id, {
        "act": "launch", "request_id": request_id, "seat": request.seat,
        "project_preset": request.project_preset, "typed": dict(request.typed),
        "extra": list(request.extra), "left_out": list(request.left_out),
        "filled": list(request.filled), "off_posture": request.off_posture,
        **({"resolution": body["resolution"]} if body.get("resolution") is not None else {}),
    })


def _run_job(request_id: str, data: Mapping[str, Any], used: str = USED) -> Any:
    """Write `data` as `request_id`'s request file and start the launch job on it: 202
    with the status path, a refusal when the job did not start, or a 409 when the request
    id was used already (its file is there, or the launch log knows it)."""
    try:
        path = job.write_request(request_id, data)
    except FileExistsError:
        raise lb.Conflict(used.format(request_id)) from None
    if _known(request_id):
        path.unlink(missing_ok=True)
        raise lb.Conflict(used.format(request_id))
    try:
        _start_job(request_id)
    except Exception as exc:
        path.unlink(missing_ok=True)
        _log_once(exc, "the launch job did not start")
        return {"refused": {"code": targets.SPAWN_FAILED, "row": None,
                            "problem": f"the launch job did not start ({type(exc).__name__})",
                            "hint": "try again; the page server's log has the details"},
                "command": None}
    return lb.Accepted(STATUS.format(request_id))


def launch(call: Any) -> Any:
    """`POST /api/launch`: the launch a ticket was issued for, written as a request file
    and run by a detached launch job (202). Never run here, and never for a terminal."""
    with call.busy("launch"):
        try:
            return launched(call.body)
        except (lb.Conflict, lb.Refused):
            raise
        except Exception as exc:
            return {"refused": _unexpected(exc, "a launch from the page failed"),
                    "command": None}


# -- /api/resume ----------------------------------------------------------------------------


def resumable(session: str) -> store.LaunchRow:
    """The launch the session id `session` belongs to, when a resume of it may go ahead.
    Raises the refusal it meets before anything runs, in the order the command line's
    resume meets them: `not-launched`, or `resume`'s own, whatever the session's state
    (`headless` among them) and then its liveness, read now; then `run-open` while a
    relaunch, exit or recycle under way owns the session and its job still runs."""
    with _store() as conn:
        row = None if conn is None else store.resolve(conn, session)
        if row is None:
            raise target.NotLaunched()
        newest = row.newest_session_id or row.session_id
        refused = resuming.static_refusal(row, newest)
        if refused is None:
            live, unread = resuming.liveness(row, newest, first.turns_api(quiet=True))
            refused = resuming.live_refusal(row, newest, live=live, unread=unread)
        if refused is not None:
            raise refused
        relaunch._no_open_run(conn, row, slots.api())
    return row


def resumed(body: Mapping[str, Any]) -> Any:
    """What `/api/resume` answers for the page's `body`: a refusal, the command to copy
    for a launch that ran in a terminal, or, for a slot launch, 202 with the status path
    once the job that resumes it is started. `plain` in `body` goes to the job's request
    as it goes to the brief's check, and to the command as `--plain` when no brief goes."""
    session = str(body.get("session") or "").strip()
    slot = str(body.get("slot") or "").strip() or None
    plain = body.get("plain") is True
    try:
        row = resumable(session)
        brief, brief_file = resuming.checked_brief(row, str(body.get("brief") or ""),
                                                   str(body.get("brief_file") or ""),
                                                   plain=plain)
    except REFUSALS as exc:
        return {"refused": _refusal(exc), "command": None}
    if row.target != "slot":
        if slot is not None:
            return {"refused": {"code": "bad-value", "row": "slot",
                                "problem": f"launch {row.request_id} ran in its {row.target}, "
                                           "and only a slot launch resumes in a slot",
                                "hint": "resume it without a slot"},
                    "command": None}
        words = ["moxi", "launcher", "resume", session]
        if brief is not None:
            words += ["--brief", brief]
        if brief_file is not None:
            words += ["--brief-file", brief_file]
        if plain and brief is None and brief_file is None:
            words.append("--plain")
        return {"refused": None, "command": _command(words)}
    request_id = _new_request_id()
    given = {"brief": brief, "brief_file": brief_file, "plain": True if plain else None}
    return _run_job(request_id, {"act": "resume", "request_id": request_id,
                                 "session": session, "slot": slot,
                                 **{k: v for k, v in given.items() if v is not None}},
                    used=RESUME_USED)


def resume(call: Any) -> Any:
    """`POST /api/resume`: a past session resumed. A slot launch's resume runs in a
    detached launch job (202); a terminal launch's is answered with the command to copy."""
    with call.busy("resume"):
        try:
            return resumed(call.body)
        except (lb.Conflict, lb.Refused):
            raise
        except Exception as exc:
            return {"refused": _unexpected(exc, "a resume from the page failed"),
                    "command": None}


# -- /api/cloud-start -----------------------------------------------------------------------

#: The module that starts a session in the cloud, and the interface the launcher reads.
CLOUD = "cloud"
CLOUD_INTERFACE = 1
#: The interface whose `start` takes `notes` and `own_notes` and which offers `notes_choices`.
CLOUD_NOTES_INTERFACE = 2
#: The refusal of a notes pick where cloud does not load at `CLOUD_NOTES_INTERFACE`.
NO_CLOUD_NOTES = ("no-cloud-notes", "this cloud can't take a notes pick",
                  "update cloud to pick notes at launch")
#: The refusal where cloud is not installed.
NO_CLOUD = ("no-cloud", "cloud is not installed", "moxi install cloud")
#: The refusal where cloud is installed and does not load: the load's own reason follows.
CLOUD_UNLOADED = ("cloud-unloaded", "cloud is installed but does not load: {}",
                  "run moxi doctor cloud to see what is wrong")
#: The problem of a cloud refusal that gave no line of its own.
CLOUD_NO_LINE = "cloud did not start the session and gave no reason"
#: Why a cloud start takes no scratch folder, two places or none.
NO_SCRATCH = "a cloud session needs a project or a folder in a git checkout; Scratch is neither"
ONE_PLACE = "a cloud session starts in one place: a project or a folder"
PICK_PLACE = "pick a project or a folder"


def _load_cloud() -> tuple[Any | None, str | None]:
    """cloud's API and None where cloud is installed and loads at `CLOUD_INTERFACE`; None
    and None where it is not installed; None and the load's reason where it does not load."""
    if not _available()(CLOUD):
        return None, None
    found = modules.load(CLOUD, interface=CLOUD_INTERFACE)
    if found.ok:
        return found.api, None
    return None, found.reason or "no reason given"


# The call cloud's API is read through, named here so a test can stand in for it.
_cloud_api = _load_cloud


def cloud_offered() -> bool:
    """Whether a session may be started in the cloud: cloud is installed and loads."""
    return _cloud_api()[0] is not None


def _load_cloud_notes() -> Any | None:
    """cloud's API where cloud is installed and loads at `CLOUD_NOTES_INTERFACE`, else None."""
    if not _available()(CLOUD):
        return None
    found = modules.load(CLOUD, interface=CLOUD_NOTES_INTERFACE)
    return found.api if found.ok else None


# The call cloud's API for a notes pick is read through, named here so a test can stand in
# for it.
_cloud_notes_api = _load_cloud_notes


def cloud_notes_offered() -> bool:
    """Whether a cloud start may pick its notes: cloud is installed and loads at
    `CLOUD_NOTES_INTERFACE`."""
    return _cloud_notes_api() is not None


def _cloud_no(code: str, problem: str, hint: str = "", row: str | None = None,
              lines: list[dict[str, str]] | None = None,
              project: str | None = None) -> dict[str, Any]:
    return {"refused": {"code": code, "row": row, "problem": problem, "hint": hint},
            "lines": lines or [], "link": None, "project": project}


def _text_of(value: object) -> str | None:
    return value if isinstance(value, str) and value != "" else None


def cloud_place(body: Mapping[str, Any]) -> dict[str, str]:
    """The one place a cloud start names, as `start`'s keyword: `key` for a project,
    `root` for a folder, `~` expanded. Raises `catalog.BadValue` for scratch, two places,
    none, and a relative folder."""
    if body.get("scratch") is True:
        raise catalog.BadValue("scratch", NO_SCRATCH, PICK_PLACE)
    key, cwd = _text_of(body.get("project")), _text_of(body.get("cwd"))
    if key is not None and cwd is not None:
        raise catalog.BadValue(None, ONE_PLACE, "send a project or a folder, not both")
    if key is None and cwd is None:
        raise catalog.BadValue(None, ONE_PLACE, PICK_PLACE)
    if key is not None:
        return {"key": key}
    root = Path(cwd).expanduser()
    if not root.is_absolute():
        raise catalog.BadValue("cwd", f"cwd is the relative path {cwd!r}",
                               "give an absolute path, or one starting with ~")
    return {"root": str(root)}


def cloud_line(line: object) -> dict[str, str]:
    """One of `Started.lines`, read by attribute: a missing or non-text field is empty."""
    return {name: value if isinstance(value := getattr(line, name, ""), str) else ""
            for name in ("piece", "state", "text")}


def cloud_answer(started: object) -> dict[str, Any]:
    """`/api/cloud-start`'s answer for cloud's `Started`: its lines, then the link when it
    started, else its refusal as `cloud-refused`."""
    lines = [cloud_line(line) for line in (getattr(started, "lines", None) or ())]
    project = _text_of(getattr(started, "project", None))
    if getattr(started, "ok", False) is True:
        return {"refused": None, "lines": lines,
                "link": _text_of(getattr(started, "link", None)), "project": project}
    problem = _text_of(getattr(started, "refused", None)) or CLOUD_NO_LINE
    return _cloud_no("cloud-refused", problem, lines=lines, project=project)


def cloud_notes_asked(body: Mapping[str, Any]) -> dict[str, Any]:
    """The notes keywords a start's `body` asks `start` for: `notes`, its names in order
    and each once, when it names any, and `own_notes=False` only when the body says
    false; empty for a start at cloud's default."""
    names = list(dict.fromkeys(name for name in body.get("notes") or ()
                               if isinstance(name, str) and name != ""))
    asked: dict[str, Any] = {"notes": names} if names else {}
    if body.get("own_notes") is False:
        asked["own_notes"] = False
    return asked


def cloud_started(body: Mapping[str, Any]) -> dict[str, Any]:
    """What `/api/cloud-start` answers for the page's `body`: the launcher's refusal where
    cloud is absent or does not load, where the body picks notes and cloud does not load at
    `CLOUD_NOTES_INTERFACE`, or where the body names no single place it can take; else
    cloud's answer to `start(key=... or root=..., task=..., how="link")`, with the notes
    picked."""
    cloud, reason = _cloud_api()
    if cloud is None:
        if reason is None:
            return _cloud_no(*NO_CLOUD)
        code, problem, hint = CLOUD_UNLOADED
        return _cloud_no(code, problem.format(reason), hint)
    asked = cloud_notes_asked(body)
    if asked:
        cloud = _cloud_notes_api()
        if cloud is None:
            return _cloud_no(*NO_CLOUD_NOTES)
    try:
        place = cloud_place(body)
    except catalog.Refused as exc:
        found = _refusal(exc)
        return _cloud_no(found["code"], found["problem"], found["hint"], row=found["row"])
    task = _text_of(body.get("task"))
    return cloud_answer(cloud.start(**place, task=task, how="link", **asked))


# -- /api/cloud-notes -----------------------------------------------------------------------

def _flag(value: object) -> bool:
    return value if isinstance(value, bool) else False


def _notes_choice(choice: object) -> dict[str, Any]:
    """One of `NotesChoices.choices`, read by attribute: a missing text is empty and a
    missing flag false."""
    return {"name": _text_of(getattr(choice, "name", None)) or "",
            "label": _text_of(getattr(choice, "label", None)) or "",
            "own": _flag(getattr(choice, "own", False)),
            "pickable": _flag(getattr(choice, "pickable", False)),
            "reason": _text_of(getattr(choice, "reason", None)) or ""}


def _notes_answer(*, offered: bool, available: bool = False, reason: str = "",
                  place_refused: str | None = None, choices: list[dict[str, Any]] | None = None,
                  refused: dict[str, Any] | None = None, state: str = "up",
                  detail: str | None = None) -> dict[str, Any]:
    return {"state": state, "detail": detail, "offered": offered, "available": available,
            "reason": reason, "place_refused": place_refused, "choices": choices or [],
            "refused": refused}


def cloud_notes(query: Mapping[str, Any]) -> dict[str, Any]:
    """What `/api/cloud-notes` answers for the line's place in `query`: not offered where
    cloud does not load at `CLOUD_NOTES_INTERFACE`, the place's refusal where `cloud_place`
    refuses it, else what cloud's `notes_choices` answers for it, in cloud's order."""
    cloud = _cloud_notes_api()
    if cloud is None:
        return _notes_answer(offered=False)
    try:
        place = cloud_place(query)
    except catalog.Refused as exc:
        return _notes_answer(offered=True, refused=_refusal(exc))
    said = cloud.notes_choices(**place)
    return _notes_answer(
        offered=True, available=_flag(getattr(said, "available", False)),
        reason=_text_of(getattr(said, "reason", None)) or "",
        place_refused=_text_of(getattr(said, "place_refused", None)),
        choices=[_notes_choice(choice) for choice in (getattr(said, "choices", None) or ())])


def read_cloud_notes(call: Any) -> dict[str, Any]:
    """`GET /api/cloud-notes`: the notes a cloud start at the line's place may pick. Not
    the gateway's."""
    with call.busy("read"):
        try:
            return cloud_notes(call.query)
        except Exception as exc:
            refused = _unexpected(exc, "reading a cloud start's notes choices failed")
            return _notes_answer(offered=True, refused=refused, state="failed",
                                 detail=refused["problem"])


def cloud_start(call: Any) -> dict[str, Any]:
    """`POST /api/cloud-start`: a session started in the cloud for a link the user opens.
    Holds the page server busy while cloud works. Not the gateway's."""
    with call.busy("launch"):
        try:
            return cloud_started(call.body)
        except Exception as exc:
            return _cloud_no(**_unexpected(exc, "a cloud start from the page failed"))


__all__ = [
    # keep-sorted start
    "CLOUD",
    "CLOUD_INTERFACE",
    "CLOUD_NOTES_INTERFACE",
    "CLOUD_NO_LINE",
    "CLOUD_UNLOADED",
    "EVENT_CUT",
    "FIRST_JOIN_WAIT_S",
    "GIVEN",
    "HEAD_MAX",
    "KEY_BYTES",
    "KEY_FILE",
    "NOT_ON_PATH",
    "NO_CLOUD",
    "NO_CLOUD_NOTES",
    "NO_RECENT",
    "NO_RECENT_HINT",
    "NO_SCRATCH",
    "NO_SLOTS",
    "ONE_PLACE",
    "PICK_PLACE",
    "PROJECTS",
    "RECENTS_MAX",
    "REFUSALS",
    "REGATHER",
    "RESUME_USED",
    "STATUS",
    "TICK",
    "TOPICS",
    "UNEXPECTED",
    "UNJOINED",
    "UNREADABLE",
    "USED",
    "WHOSE",
    "WITHHELD",
    "alive",
    "body_of",
    "canonical",
    "cloud_answer",
    "cloud_line",
    "cloud_notes",
    "cloud_notes_asked",
    "cloud_notes_offered",
    "cloud_offered",
    "cloud_place",
    "cloud_start",
    "cloud_started",
    "danger",
    "events",
    "field",
    "fields",
    "form",
    "form_accounts",
    "form_laid",
    "form_rows",
    "gather_launches",
    "gather_queue",
    "gather_running",
    "gather_sessions",
    "handed_rows",
    "harness_name",
    "head",
    "hold_queue_job",
    "installed_harnesses",
    "last",
    "launch",
    "launch_request",
    "launch_row",
    "launched",
    "launches",
    "launches_of",
    "live",
    "live_states",
    "made_again",
    "modes",
    "name_now",
    "on_path",
    "page_key",
    "places",
    "preview",
    "previewed",
    "queue_job_detail",
    "read_accounts",
    "read_catalog",
    "read_cloud_notes",
    "read_ended",
    "read_form",
    "read_last",
    "read_launches",
    "read_name",
    "read_places",
    "read_presets",
    "read_queue",
    "read_queue_job",
    "read_recent",
    "read_recents",
    "read_running",
    "read_runs",
    "read_sessions",
    "read_state",
    "read_targets",
    "recent",
    "recents",
    "refusal",
    "release_queue_job",
    "remove_child_preset",
    "remove_preset",
    "remove_queue_job",
    "removed_child_preset",
    "removed_preset",
    "request_of",
    "resumable",
    "resume",
    "resumed",
    "run_entry",
    "run_of",
    "running_entry",
    "save_child_attachment",
    "save_child_preset",
    "save_preset",
    "saved_child_attachment",
    "saved_child_preset",
    "saved_preset",
    "session_state",
    "slot_targets",
    "spelled",
    "spelled_table",
    "targets_now",
    "tick_queue",
    "ticket",
    "tokens",
    "unreadable",
    "verify",
    "whose",
    # keep-sorted end
]

"""services' page: the routes its page server answers, declared as data.

    GET  /api/rows      every row, each with its verdict, its state and the last health
                        result, and the modules whose run-time declarations failed
    GET  /api/row       one row, by `id`, with a timer's newest runs and today's count,
                        the units the supervisor knows it by, the log hint and its
                        switch's label and an adopted timer's schedule
    GET  /api/log       the last five or 200 lines of a row's log, by `id`; desk only
    GET  /api/unit      what the supervisor says of a unit not yet adopted, by `ref`
                        and the `kind` it is read as, with a timer's schedule; desk only
    GET  /api/projects  every project, by key, for the add form's picker
    GET  /api/status    what the act `job` came to: running, done, failed, refused, or
                        unknown for a job this server holds no record of
    GET  /api/events    the stream; its one topic, `rows`, is what `/api/rows` answers
    POST /api/start     `moxi services start ID`, a daemon; confirmed (202)
    GET  /api/ends      what a stop or restart of slots' server would end now: the
                        sessions, open slots and jobs in its slots
    POST /api/stop      `moxi services stop ID`; confirmed (202); slots' server's only
                        when `ends` covers what runs in its slots, or `ends_unread`
                        confirms they couldn't be read
    POST /api/restart   `moxi services restart ID`, a daemon; confirmed (202); slots'
                        server's as stop
    POST /api/run       a timer's run now (`start`), or with `restart` its run ended and
                        run once; confirmed (202)
    POST /api/enable    `moxi services enable ID`; confirmed (202); a Moxi row's refused
    POST /api/disable   `moxi services disable ID`; confirmed (202); a Moxi row's refused
    POST /api/approve   the operator's approval of the request and digest the page drew;
                        confirmed (202); only from a page with the person mark
    POST /api/decline   the operator's decline, as approve's
    POST /api/put-back  the operator's whole put-back of a module daemon's switch, at the
                        digest the page drew; confirmed (202); only from a page with the
                        person mark
    POST /api/act       the desk's one plain act: start, stop, restart, run, enable,
                        disable, remove, approve, decline or put_back, by `act`, queued as the
                        page's `job`; no confirm (202 with the same status link)
    POST /api/add       `moxi services add`, a command to write or a unit to adopt; one
                        step, no confirm (202 with the same status link)

**No act runs inside its request.** An act may wait 30 seconds for the core lock and then
up to 30 seconds on each supervisor call, and the browser shell answers 504 when a page
server gives no first byte inside 30 seconds. So every act's handler checks the body and
the row, records a job as `running`, hands the act to services' one job thread and
answers 202 with `/api/status?job=<id>` at once (`moxi_services.pagehandlers`).

**The phone reaches the reads, the stream, the status route, the read of what a stop of
slots' server ends, and the nine confirmed acts on a row that exists** (start, stop,
restart, run, enable, disable, approve, decline and put-back), and never add, remove, the unit read, the log
read or the project list: from the phone a service is acted on, never added, edited or
removed, since a command sent from there would run on the desktop at every login and the
phone could not add back what it removed. The gateway acts on these only while the shell
mounts its acts; elsewhere the phone's sheet points to the desk.

**Marks.** Every string that is not a name, an id, a time or a word of a fixed set is
marked: a command line and a health command `redact` (either may carry a token), a
working directory `path`, and `redact` on every text that passes the supervisor's or the
core's words through (a verdict's reason and fix, the supervisor's detail, a timer's last
run, a health check's line, an act's lines and fix, the log hint, lines and problem, the
system's schedule text) and on a row's doc, title, purpose, what needs it and its switch's
label. The
gateway acts on the marks; the desk gets every value. The one exception is the block a
press approves (`APPROVE`), which goes out unmarked, whole, so a paired phone shows the
whole command line it approves; it is filled only in `/api/row`'s answer to a request
with the person mark, for a row that can be approved now, and is in no row, no event and
no log.

The browser UI shell starts the page server on the first request for services' page, and
loopback stops it when it has been idle. Only that server and loopback's export command
import this module, each in a process of its own: nothing in services' announcement, CLI,
doctor or projects link does. services' distribution doesn't require ui, which comes with
the `ui` extra, so this module reaches loopback, ui's page-server base, only through
`moxi.modules.load("ui", ...)` and raises `ImportError` when that fails. slots, which
says what its server's stop ends, is read the same way, and only for that.
"""

from __future__ import annotations

from moxi import modules

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"services' page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: Where an act's job is read.
STATUS_ROUTE = "/api/status"
#: The stream's one topic.
TOPIC = "rows"
#: The longest row id, name, unit or project key a request takes.
NAME_MAX = 256
#: The longest path a request takes.
PATH_MAX = 4096
#: The longest command line or health command a request takes.
COMMAND_MAX = 8192
#: The longest doc a request takes.
DOC_MAX = 1024
#: A job id's length, which a status read's `job` never passes.
JOB_MAX = 64
#: The kinds and days a request may name, as services' rows spell them.
KINDS = ("daemon", "timer", "triggered")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

_TEXT = lb.Out("string")
_MAYBE = lb.Out("string", nullable=True)
_FLAG = lb.Out("bool")
_MAYBE_FLAG = lb.Out("bool", nullable=True)
_MAYBE_INT = lb.Out("int", nullable=True)
_MAYBE_PATH = lb.Out("string", mark="path", nullable=True)
#: Text that can carry the supervisor's or the core's words: a path, a log file, a
#: command.
_SAYS = lb.Out("string", mark="redact")
_MAYBE_SAYS = lb.Out("string", mark="redact", nullable=True)
#: A command line, which may carry a token.
_COMMAND = lb.Out("list", items=_SAYS, mark="redact", nullable=True)

_LOG = {
    "lines": lb.Out("list", items=lb.Out("table", items={"at": _MAYBE, "text": _SAYS})),
    "problem": _MAYBE_SAYS,
}

#: A row's verdict: `state` is `ok`, `warn`, `fail` or `off`; `unknown` is True when it
#: is `warn` because a value could not be read; `cause` the word of `verdict.CAUSES` for
#: the case that gave it.
VERDICT = lb.Out("table", items={
    "state": _TEXT,
    "reason": _SAYS,
    "fix": _MAYBE_SAYS,
    "unknown": _FLAG,
    "cause": _MAYBE,
})

#: A timer's last run: `failed`, a few words (`ok`, `exit 1`, ...), when, and the exit
#: code its gate line gives (null when the supervisor gave the result).
LAST_RUN = lb.Out("table", nullable=True, items={
    "failed": _FLAG,
    "text": _SAYS,
    "at": _MAYBE,
    "exit": _MAYBE_INT,
})

#: A running daemon's last health check: `state` `ok` or `fail` (a module daemon's own
#: check may also give `warn` or `off`), the check's first line, and `at`, when the
#: health pass that ran it began (UTC, ISO 8601 with `Z`; null when not known).
CHECKED = lb.Out("table", nullable=True, items={
    "state": _TEXT,
    "line": _SAYS,
    "at": _MAYBE,
})

_MAYBE_WORDS = lb.Out("list", items=_TEXT, nullable=True)

#: A timer whose last run failed: how many of its newest runs failed in a row (counting
#: back through at most 50 run lines), when the oldest of them ran, and whether they all
#: exited with one code.
STREAK = lb.Out("table", nullable=True, items={
    "count": lb.Out("int"),
    "since": _MAYBE,
    "same_exit": _FLAG,
})

#: A timer's schedule as declared: `every` (`5m`, `1h`), or `at` (`HH:MM` times) limited
#: to `days` (`mon` ... `sun`); each null when not declared.
_TIMING_FIELDS = {
    "every": _MAYBE,
    "at": _MAYBE_WORDS,
    "days": _MAYBE_WORDS,
}
TIMING = lb.Out("table", nullable=True, items=_TIMING_FIELDS)

#: An adopted timer's schedule, either in the declaration's form or in the supervisor's
#: own words. Null when there is no schedule to show.
ADOPTED_SCHEDULE = lb.Out("table", nullable=True, items={
    **_TIMING_FIELDS,
    "text": _MAYBE_SAYS,
})

#: A row's approval: `state` one of `approvals.STATES`, `reason` the reason for an end or
#: a change, `request` its waiting request's id and `digest` that request's digest, each
#: null when none waits. Null for a row with no on and off of its own.
APPROVAL = lb.Out("table", nullable=True, items={
    "state": _TEXT,
    "reason": _MAYBE,
    "request": _MAYBE,
    "digest": _MAYBE,
})

#: What a press approves, in `/api/row`: the `block` the operator is asked, whole and
#: unmarked, line by line, with the request's `code`, its id `request` (null when none
#: waits) and the `digest` a press sends back. All four are null, with `why`, when the
#: request carries no person mark (`mark`), there is nothing to approve (`approved`), the
#: block can't be read (`unread`) or is too long to show whole (`long`). Null for a row
#: with no on and off of its own.
APPROVE = lb.Out("table", nullable=True, items={
    "block": lb.Out("list", items=_TEXT, nullable=True),
    "code": _MAYBE,
    "request": _MAYBE,
    "digest": _MAYBE,
    "why": _MAYBE,
})

#: What a press of Put it back on a module daemon's row puts back, in `/api/row`: the
#: `digest` the press sends back, and each line of its files that goes (`goes` true) or
#: comes back as Moxi wrote it, by file, each line that stands in the approved block too
#: marked `approved`; `notes` what else the row says of it (files set outside the unit,
#: the Windows task that goes whole, a launchd job that may still run the change, a
#: reading that failed). `lines` is null, with `why`, when the request carries no person
#: mark (`mark`) or nothing can be put back (`none`). Null for a row with no button.
PUT_BACK_LINE = lb.Out("table", items={
    "file": lb.Out("string", mark="path"),
    "text": _SAYS,
    "goes": _FLAG,
    "approved": _FLAG,
})
PUT_BACK = lb.Out("table", nullable=True, items={
    "digest": _MAYBE,
    "lines": lb.Out("list", items=PUT_BACK_LINE, nullable=True),
    "notes": lb.Out("list", items=_SAYS),
    "why": _MAYBE,
})

#: How the last detached restart of a launchd module daemon went in this login, in
#: `/api/row`: `ok` whether it loaded the plist again, `line` what the row says of it
#: (`daemons.restart_lines`). Null for any other row, and for one with no such restart.
RESTARTED = lb.Out("table", nullable=True, items={
    "ok": _FLAG,
    "line": _SAYS,
})

#: One row as the page shows it.
#:
#: - `id` is `<module>/<name>`; `form` is `module`, `written` or `adopted`; `kind`
#:   `daemon`, `timer` or `triggered` (a service another unit's run starts).
#: - `flag` is its on/off (null when it can't be read); `switch` the settings key that is
#:   its on/off, null for the store's flag; `has_switch` False for a module unit that
#:   declares none, which can be stopped but not turned off.
#: - `state` is the supervisor's word (`active`, `inactive`, `failed`, `missing`,
#:   `nobackend`, `off`, `unknown`), `enabled` whether it starts at login or its schedule
#:   is armed, `pid`, `since` (UTC, ISO 8601 with `Z`) and `detail` as the supervisor
#:   gives them, null when it was not read.
#: - `ended` when a daemon that is not running last stopped (UTC, ISO 8601 with `Z`), and
#:   `exit` the code its last process exited with (128 + the signal for one a signal
#:   ended); `next_run` when a timer that will fire fires next (UTC). Each is null where
#:   the supervisor doesn't say it, and on a state read from a core that gives none.
#: - `last_run` a timer's last run, `checked` a running daemon's last health result.
#: - `streak` a timer's run of failed runs, on a timer whose verdict is its last run
#:   failed; else null.
#: - `timing` a written or module timer's schedule as declared; null for a daemon and
#:   for an adopted timer, whose schedule is the supervisor's and not read.
#: - `ends_slots` True on slots' server only: its stop and restart end what runs in the
#:   slots.
#: - `has_settings` True for a module row whose module has settings.
#: - A user row's `argv` (written), `cwd`, `unit` (adopted), `schedule` (`every 5m`, `at
#:   9:00 AM, 5:30 PM on mon, fri`, its times in the clock setting and `machine time` after
#:   them when `in_machine_zone` is False), `health` (its health command), `project`, `removing` and
#:   `platform` (the system it was added on); null or False for a module row.
#: - `stopped`: a daemon's recorded stop by hand, UTC, a user's or a module's; else null.
#: - `launches_session` True for a row whose runs launch an agent session, so its runs
#:   spend usage.
#: - `wrapped` True for an adopted Linux timer, which has services' small file (its
#:   drop-in) beside its service; Remove takes that file away.
#: - `approval` its approval (`APPROVAL`).
ROW = lb.Out("table", items={
    "id": _TEXT,
    "module": _TEXT,
    "name": _TEXT,
    "needed_by": _MAYBE_SAYS,
    "form": _TEXT,
    "kind": _TEXT,
    "doc": _SAYS,
    "project": _MAYBE,
    "purpose": _MAYBE_SAYS,
    "launches_session": _FLAG,
    "flag": _MAYBE_FLAG,
    "switch": _MAYBE,
    "has_switch": _FLAG,
    "verdict": VERDICT,
    "state": _MAYBE,
    "enabled": _MAYBE_FLAG,
    "pid": _MAYBE_INT,
    "since": _MAYBE,
    "ended": _MAYBE,
    "exit": _MAYBE_INT,
    "next_run": _MAYBE,
    "detail": _MAYBE_SAYS,
    "last_run": LAST_RUN,
    "checked": CHECKED,
    "streak": STREAK,
    "timing": TIMING,
    "title": _MAYBE_SAYS,
    "ends_slots": _FLAG,
    "has_settings": _FLAG,
    "argv": _COMMAND,
    "cwd": _MAYBE_PATH,
    "unit": _MAYBE,
    "schedule": _MAYBE,
    "health": _COMMAND,
    "stopped": _MAYBE,
    "removing": _FLAG,
    "platform": _MAYBE,
    "wrapped": _FLAG,
    "approval": APPROVAL,
})

#: A module whose run-time declarations failed: its static daemons and timers are listed.
PROBLEM = lb.Out("table", items={"module": _TEXT, "reason": _SAYS})

#: Every row and how the list stands: `state` is `up` or `error`, `detail` null when up
#: and the reason (with its fix) when the store can't be read. `at` is when this read
#: asked the supervisor (UTC, ISO 8601 with `Z`), null on an error. The stream publishes
#: when anything but `at` changed, and at least once a minute. `rows` is the user's rows,
#: then every installed module's daemons and timers; `problems` the modules whose
#: run-time declarations failed. `in_machine_zone` is False when times are shown in a zone
#: other than the machine's own, which every timer's schedule runs in, so a schedule's
#: times say `machine time`. `/api/rows` answers it, and each `rows` event carries it.
ROWS = {
    "state": _TEXT,
    "detail": _MAYBE_SAYS,
    "at": _MAYBE,
    "rows": lb.Out("list", items=ROW),
    "problems": lb.Out("list", items=PROBLEM),
    "in_machine_zone": _FLAG,
}

#: One run line from the gate: when, `ran`, `off`, `not-started` or `unreadable`, the
#: exit code and how long it took.
RUN = lb.Out("table", items={
    "at": _MAYBE,
    "result": _MAYBE,
    "exit": _MAYBE_INT,
    "seconds": lb.Out("float", nullable=True),
})

#: A timer's runs on today's date in the shown zone, of the newest 500 run lines read:
#: how many, how many failed, and `more` when all 500 are today's, so there may be more.
TODAY = lb.Out("table", nullable=True, items={
    "runs": lb.Out("int"),
    "failed": lb.Out("int"),
    "more": _FLAG,
})

#: One row with what only its own read gives: a timer's newest runs, oldest first, the
#: hint for reading its output (a `journalctl` command or a log file), `unit` the one
#: unit that runs it (a daemon's service, a timer's own unit, an adopted row's unit;
#: null with no supervisor), `units` every id the supervisor knows it by, and `today`,
#: a timer's runs today (null for a daemon and for a timer whose runs no run line
#: records), `approve`, what a press approves (`APPROVE`), `put_back`, what a press
#: of Put it back puts back (`PUT_BACK`), `restarted`, how a launchd daemon's last
#: detached restart went (`RESTARTED`), and `switch_label`, the plain words its switch's
#: setting carries as its page `label` (`moxi.config`), null for a row with no switch and
#: for a setting with no label; marked `redact`, so the phone gets null and its `Switch`
#: line shows the key alone.
ONE = {"adopted_schedule": ADOPTED_SCHEDULE,
       "row": ROW, "switch_label": _MAYBE_SAYS, "runs": lb.Out("list", items=RUN),
       "log": _MAYBE_SAYS,
       "unit": _MAYBE, "units": lb.Out("list", items=_TEXT), "today": TODAY,
       "approve": APPROVE, "put_back": PUT_BACK, "restarted": RESTARTED}

#: One session a stop of slots' server ends: its slot's number and the label slots gives
#: its launch while the run pane is there.
SESSION = lb.Out("table", items={"slot": lb.Out("int"), "label": _MAYBE_SAYS})

#: What a stop or restart of slots' server would end now: the sessions in its slots,
#: how many other slots are open, and how many jobs run. `read` is False, with `why`,
#: when slots couldn't be read; the counts are then null, never 0: a count Moxi couldn't
#: read is not a number, and the stop may end sessions in them.
ENDS = {
    "read": _FLAG,
    "why": _MAYBE_SAYS,
    "sessions": lb.Out("list", items=SESSION, nullable=True),
    "open": _MAYBE_INT,
    "jobs": _MAYBE_INT,
}

#: What the supervisor says of a unit not yet adopted. `found` is False for a missing
#: unit and null when the supervisor did not answer or was not read; `kind` the kind it
#: was read as; `asks_kind` True where the supervisor can't tell a unit's kind, so the
#: person says; `enabled` and `active` as the supervisor gives them, null when unread;
#: `wraps` True for a systemd timer, which adopting wraps behind a switch; `refused` why
#: it can't be adopted, or null.
UNIT = {
    "adopted_schedule": ADOPTED_SCHEDULE,
    "found": _MAYBE_FLAG,
    "kind": _MAYBE,
    "asks_kind": _FLAG,
    "enabled": _MAYBE_FLAG,
    "active": _MAYBE_FLAG,
    "wraps": _FLAG,
    "refused": _MAYBE_SAYS,
}

#: A project for the add form's picker. `reason` says why there is no list: projects not
#: installed, busy or unreadable.
PROJECT = lb.Out("table", items={"key": _TEXT, "root": lb.Out("string", mark="path")})
PROJECTS = {"projects": lb.Out("list", items=PROJECT), "reason": _MAYBE_SAYS}

#: An act's job. `state` is `running`, `done`, `failed`, `refused` or `unknown` (no
#: record of this job here: the row's state shows the outcome). `act` is `start`,
#: `stop`, `restart`, `run`, `enable`, `disable`, `remove`, `approve`, `decline`,
#: `put_back` or `add`, and `id` the row's
#: id; both null when unknown. Once it ends, `code` is the exit code the verb exits with,
#: `lines` what it printed and `fix` the one step that fixes a failure.
STATUS = {
    "job": _TEXT,
    "act": _MAYBE,
    "id": _MAYBE,
    "state": _TEXT,
    "code": _MAYBE_INT,
    "lines": lb.Out("list", items=_SAYS),
    "fix": _MAYBE_SAYS,
}

_ID = lb.Field("string", max=NAME_MAX)
_MAYBE_TEXT = lb.Field("string", required=False, max=NAME_MAX)
_MAYBE_BOOL = lb.Field("bool", required=False)

#: The largest `ends` a request takes.
ENDS_MAX = 9999

#: An act on one row: its id, `<module>/<name>` or a user row's bare name.
ROW_BODY = {"id": _ID}
#: A stop or restart. `ends` is what the warning on slots' server showed in use;
#: `ends_unread` true when the warning said the slots couldn't be read. A press sends at
#: most one of them, and neither for a plain press.
STOP_BODY = {"id": _ID, "ends": lb.Field("int", required=False, max=ENDS_MAX),
             "ends_unread": _MAYBE_BOOL}
#: A timer's run now; with `restart` a run in progress is ended first.
RUN_BODY = {"id": _ID, "restart": _MAYBE_BOOL}
#: The acts `/api/act` takes.
ACTS = (
    "approve",
    "decline",
    "disable",
    "enable",
    "put_back",
    "remove",
    "restart",
    "run",
    "start",
    "stop",
)
#: A digest's length at most, as a press sends it back.
DIGEST_MAX = 128
_DIGEST = lb.Field("string", max=DIGEST_MAX)
_MAYBE_REQUEST = lb.Field("string", required=False, max=NAME_MAX)
#: An approve or decline: the row, the waiting request's id the page drew (absent when
#: none waited) and the digest it drew.
APPROVAL_BODY = {"id": _ID, "request": _MAYBE_REQUEST, "digest": _DIGEST}
#: A put-back: the row and the digest the page drew.
PUT_BACK_BODY = {"id": _ID, "digest": _DIGEST}
#: A job id's length on `/api/act`: 32 hex characters the page mints per press.
ACT_JOB_LENGTH = 32

#: The desk's plain act: `act` on the row `id`, queued as `job`. `restart` is a run's
#: (its run in progress ended first); `ends` and `ends_unread` a stop's or restart's, as
#: `STOP_BODY`'s; `request` and `digest` an approve's or decline's, as `APPROVAL_BODY`'s;
#: `digest` a put-back's, as `PUT_BACK_BODY`'s.
ACT_BODY = {
    "act": lb.Field("enum", values=ACTS),
    "digest": lb.Field("string", required=False, max=DIGEST_MAX),
    "id": _ID,
    "job": lb.Field("string", max=ACT_JOB_LENGTH),
    "request": _MAYBE_REQUEST,
    "restart": _MAYBE_BOOL,
    "ends": lb.Field("int", required=False, max=ENDS_MAX),
    "ends_unread": _MAYBE_BOOL,
}
#: An add. `command` is the command line of a written row, split as this system's shell
#: splits it, its first word a full path; `unit` the unit an adopted row takes on, with
#: `enable` saying whether it is on now. `every`, or `at` with `days`, is a written
#: timer's schedule, each time of `at` in either clock (`5:30 PM`, `17:30`). `health` is a
#: health command line.
ADD_BODY = {
    "name": _ID,
    "kind": lb.Field("enum", values=KINDS),
    "command": lb.Field("string", required=False, max=COMMAND_MAX),
    "unit": _MAYBE_TEXT,
    "enable": _MAYBE_BOOL,
    "every": lb.Field("string", required=False, max=16),
    "at": lb.Field("list", required=False, max=48,
                   items=lb.Field("string", max=16)),
    "days": lb.Field("list", required=False, max=7,
                     items=lb.Field("enum", values=DAYS)),
    "cwd": lb.Field("string", required=False, max=PATH_MAX),
    "health": lb.Field("string", required=False, max=COMMAND_MAX),
    "project": _MAYBE_TEXT,
    "launches_session": _MAYBE_BOOL,
    "doc": lb.Field("string", required=False, max=DOC_MAX),
}


def _target(name: str) -> str:
    return f"moxi_services.pagehandlers:{name}"


def _confirmed(path: str, name: str, body: dict, *, gateway: bool) -> lb.Route:
    return lb.Route(path, "act", _target(name), body=body, returns={}, confirmed=True,
                    status=STATUS_ROUTE, gateway=gateway)


#: What the page server may hold before ui's doctor warns. Measured in a test shell on
#: Linux (Python 3.14) over a fake supervisor, with 5 and with 50 running rows, each with
#: a health command that sleeps 2 s: the page open for 40 s (its stream held, the poller
#: reading every 5 s, two health passes), sampled every 20 ms. RSS 52-54 MB at both sizes.
#: Open fds: 9 between passes; at the peak of a pass, 21 with 5 checks and 30 with 50.
#: Each running check holds its pipes, so the poller runs at most `HEALTH_AT_ONCE` (8)
#: checks at a time, and the peak stays about 30 however many rows have one; without
#: the bound, 50 checks at once peaked at 111. A real supervisor read adds a child's
#: pipes while it runs. `fds` is about one and a half times the peak; `rss` about twice.
BUDGET = {"rss": "110M", "fds": 48}

PAGE = lb.Page(
    assets="web",
    budget=BUDGET,
    routes=(
        lb.Route("/api/rows", "read", _target("listing"), returns=ROWS, gateway=True),
        lb.Route("/api/row", "read", _target("row"), query={"id": _ID}, returns=ONE,
                 gateway=True),
        lb.Route("/api/unit", "read", _target("unit"),
                 query={"ref": _ID, "kind": lb.Field("enum", values=KINDS,
                                                     required=False)},
                 returns=UNIT),
        lb.Route("/api/ends", "read", _target("ends"), query={"id": _ID}, returns=ENDS,
                 gateway=True),
        lb.Route("/api/log", "read", _target("log_tail"), returns=_LOG,
                 query={"id": _ID, "lines": lb.Field("enum", values=("5", "200"))}),
        lb.Route("/api/projects", "read", _target("projects"), returns=PROJECTS),
        lb.Route(STATUS_ROUTE, "read", _target("status"),
                 query={"job": lb.Field("string", max=JOB_MAX)}, returns=STATUS,
                 gateway=True),
        lb.Route("/api/events", "read", _target("events"), stream=True,
                 topics={TOPIC: lb.Out("table", items=ROWS)}, gateway=True),
        _confirmed("/api/start", "start", ROW_BODY, gateway=True),
        _confirmed("/api/stop", "stop", STOP_BODY, gateway=True),
        _confirmed("/api/restart", "restart", STOP_BODY, gateway=True),
        _confirmed("/api/run", "run", RUN_BODY, gateway=True),
        _confirmed("/api/enable", "enable", ROW_BODY, gateway=True),
        _confirmed("/api/disable", "disable", ROW_BODY, gateway=True),
        _confirmed("/api/approve", "approve", APPROVAL_BODY, gateway=True),
        _confirmed("/api/decline", "decline", APPROVAL_BODY, gateway=True),
        _confirmed("/api/put-back", "put_back", PUT_BACK_BODY, gateway=True),
        lb.Route("/api/act", "act", _target("act"), body=ACT_BODY, returns={}),
        lb.Route("/api/add", "act", _target("add"), body=ADD_BODY, returns={}),
    ),
)

__all__ = [
    "ACTS",
    "ACT_BODY",
    "ACT_JOB_LENGTH",
    "ADD_BODY",
    "APPROVAL",
    "APPROVAL_BODY",
    "APPROVE",
    "BUDGET",
    "CHECKED",
    "DAYS",
    "DIGEST_MAX",
    "ENDS",
    "ENDS_MAX",
    "KINDS",
    "LAST_RUN",
    "ONE",
    "PAGE",
    "PROBLEM",
    "PROJECT",
    "PROJECTS",
    "PUT_BACK",
    "PUT_BACK_BODY",
    "PUT_BACK_LINE",
    "RESTARTED",
    "ROW",
    "ROWS",
    "ROW_BODY",
    "RUN",
    "RUN_BODY",
    "SESSION",
    "STATUS",
    "STATUS_ROUTE",
    "STOP_BODY",
    "STREAK",
    "TIMING",
    "TODAY",
    "TOPIC",
    "UNIT",
    "VERDICT",
]

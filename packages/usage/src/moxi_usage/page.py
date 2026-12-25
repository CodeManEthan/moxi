"""usage's page: the routes its page server answers, declared as data.

    GET  /api/limits    each plan window now (`limits()`, with no pull), with the
                        server's `now`
    GET  /api/window    one plan window opened (`harness=&limit_id=&minutes=`): when it
                        started, its period's readings, and the sessions it was used by
    GET  /api/readings  one plan window's current period (`harness=&limit_id=&minutes=`):
                        its readings and its recent, day and window paces
    GET  /api/per-percent  what a point of a plan window cost on this machine
                        (`harness=&limit_id=&minutes=`): the typical rate, the range its
                        climbs ran at, and what the points left buy
    GET  /api/periods   the last `count` periods of a plan window (`harness=&limit_id=&
                        minutes=&count=`), each harness's spend in each, whole and up to
                        the current period's elapsed point
    GET  /api/daily     tokens and cost by day or month and model (`by=day|month`)
    GET  /api/sessions  tokens and cost by session, dearest first or by `sort` and
                        `order`, those `q` finds when it is given: the `top` after
                        `skip`, how many there are and how many come after, each with its
                        context, its restart-point marks and what names it
    GET  /api/session   one session by agent and model (`session=ID`), with its context,
                        its restart-point marks and what names it
    GET  /api/projects  tokens and cost by project, or by `cwd` where there is none; by
                        `cwd` alone with `by=folder`; with the account's `home` folder
    GET  /api/models    tokens and cost by model, with where each price came from
    GET  /api/terms     every term of each cost, by model, day, month or a session's agent,
                        and what caching saved over the answer
    GET  /api/requests  one row per request of a session's agent (`session=ID&agent=ID`)
    GET  /api/prices    the model table's rates: some models (`models=`) or a search (`q=`)
    GET  /api/status    the index: its lanes, held rows and last pass
    GET  /api/skill-loads  each skill's loads in the last 30 days (`tz=ZONE`), and what
                        the count did not read
    GET  /api/restart-point  one session's restart point, or one of its agents'
                        (`harness=&session=`, `agent=`): its 1x, 1.5x and 2x marks,
                        worked out live from its own calls in the index
    GET  /api/cost      today and the six days before it, by day and model
    GET  /api/summary   Home's Usage row: each harness's main plan windows, the one read
                        last named, and today's cost; the one route the gateway reaches
    POST /api/pass      start a pass over the index, unless one is running
    POST /api/model-price  add one model's prices to usage's config
    GET  /api/events    the stream: topics `limits` and `index`

Each read answers from `moxi_usage.api` and reads the index as it is: no read runs a
pass, so none waits on the index's lock, and `/api/prices` reads no index at all.
`/api/limits` makes no Codex pull, so no read waits on another module: the stream's
poller pulls and publishes the `limits` topic. `/api/window` reads the readings store
only when it exists, and creates, prunes and pulls nothing. `/api/restart-point` reads
the index and the model table and writes nothing. One act starts a pass; the other adds
one row to usage's config.

A report route takes the filters `since` and `until`, each a date (`YYYY-MM-DD`, both days
included) or a time (ISO 8601 with its offset, `since` included and `until` excluded, so
`since=<opened>&until=<resets_at>` is one window's period), `harness`, `project`, `folder` (a folder's whole path: the files
whose `cwd` it is, whatever project key they carry), `model` and `utc`; `project` and
`folder` each take one key or several, one to a line, and keep the files any of them
matches. Days are cut in
the zone the page server shows times in, or in UTC with `utc`. Each route declares exactly the query
keys it reads.

Every report's answer, `/api/status`, `/api/window` and `/api/limits` with its topic
carry `today`, the page server's date in the shown zone (`YYYY-MM-DD`), so the page words a time's
day against the server's day and not the browser's.

Where the API's answer holds a map with open keys, the route carries it as a list of
`{name, value}` rows or leaves it out, so every shape here is fixed. Every value that can
hold a path carries the mark `path` (a `cwd`, a session's `folder`, the `home` folder),
and a session's name or title the mark `redact`; only the gateway acts on a mark.
`/api/summary` is the one route the gateway reaches: it holds numbers, times and a
harness's name, and no value that can hold a path or text, so it carries no mark.

Wherever an answer names a session it carries `SESSION_REF`: the name typed for the
session, its folder and its start, asked of the sessions module once per answer for the
sessions that answer sends, and `known`, whether the session's record was found.

The page's assets are the built files in `web/` beside this module: the `page`, `limits`,
`cost` and `row` components' scripts and the build's stamp.

The browser UI shell starts the page server on the first request for usage's page, and
loopback stops it when it has been idle. Only that server and loopback's export command
import this module, each in a process of its own: nothing in usage's announcement, API,
CLI, listeners or guard does. usage's distribution doesn't require ui, which comes with the
`ui` extra, so this module reaches loopback, ui's page-server base, only through
`moxi.modules.load("ui", ...)` and raises `ImportError` when that fails.
"""

from __future__ import annotations

from moxi import modules

from . import harnesses

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"usage's page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: The harnesses a report can be cut to.
HARNESSES = harnesses.SESSIONS
#: The harnesses that have plan windows.
LIMIT_HARNESSES = harnesses.LIMITS
#: The most periods `/api/periods` answers; it answers 13 unless asked.
PERIODS_MAX = 53
#: The most sessions `/api/window` lists under a window's total.
USED_MAX = 10
#: The most rows `/api/sessions` sends, and how many it sends unless asked.
TOP_MAX = 500
TOP_DEFAULT = 200
#: What `/api/sessions` sorts by: a sum of the row, `started` (its first request), `active`
#: (its first request to its last), `turns`, `subagent_share`, `project` (its project
#: key, else its `cwd`) or `context` (the whole prompt of its newest request).
SESSION_SORTS = ("cost", "tokens", "requests", "fresh_input", "cache_write", "cache_read",
                 "output", "started", "active", "turns", "subagent_share", "project",
                 "context")
#: The shortest and the longest text `/api/sessions` finds sessions by (`q`).
FIND_MIN_CHARS = 2
FIND_MAX_CHARS = 200

_TEXT = lb.Out("string")
_MAYBE = lb.Out("string", nullable=True)
_MAYBE_PATH = lb.Out("string", mark="path", nullable=True)
_SAYS = lb.Out("string", mark="redact")
_MAYBE_SAYS = lb.Out("string", mark="redact", nullable=True)
_INT = lb.Out("int")
_MAYBE_INT = lb.Out("int", nullable=True)
_FLOAT = lb.Out("float")
_WHEN = lb.Out("float", nullable=True)
_MAYBE_FLOAT = lb.Out("float", nullable=True)
_BOOL = lb.Out("bool")
_MAYBE_BOOL = lb.Out("bool", nullable=True)
_WORDS = lb.Out("list", items=_TEXT)


def _named(value: lb.Out) -> lb.Out:
    return lb.Out("list", items=lb.Out("table", items={"name": _TEXT, "value": value}))


# --- query keys --------------------------------------------------------------------------

#: A date (`YYYY-MM-DD`) or a time (ISO 8601 with its offset).
_BOUND = lb.Field("string", required=False, max=40)
_ANY = lb.Field("string", required=False, max=4096)
#: Several project keys or folders, one to a line.
_PLACES = lb.Field("string", required=False, max=16384)
#: The filters of every report route but `status` and `cost`.
FILTERS = {
    "since": _BOUND,
    "until": _BOUND,
    "harness": lb.Field("enum", required=False, values=HARNESSES),
    "project": _PLACES,
    "folder": _PLACES,
    "model": _ANY,
    "utc": lb.Field("bool", required=False),
}

# --- shapes ------------------------------------------------------------------------------

#: The sums every report row and total carries. `cost` is null when nothing in the row
#: could be priced; `unknown` names each value the API could not say.
SUMS = {
    "requests": _INT,
    "input": _INT,
    "fresh_input": _INT,
    "cache_read": _INT,
    "cache_write": _INT,
    "cache_write_1h": _INT,
    "output": _INT,
    "tokens": _INT,
    "cost": _WHEN,
    "unpriced_tokens": _INT,
    "unknown_rows": _INT,
    "complete": _BOOL,
    "harness_cost": _WHEN,
    "unknown": _WORDS,
}
#: A row's sums and its own flags.
ROW_SUMS = {**SUMS, "unpriced_models": _WORDS, "rules": _WORDS}

#: What a report says of the index it read: `passed` is always false here, since no read
#: runs a pass; `note` says the read took the index as it is, or why there is none.
INDEX = lb.Out("table", items={"passed": _BOOL, "last_pass": _WHEN, "note": _MAYBE_SAYS})


def _report(row: dict[str, lb.Out], *, total: dict[str, lb.Out] | None = None,
            **extra: lb.Out) -> dict[str, lb.Out]:
    """A report's whole answer: the page server's date in the shown zone, its range (epoch seconds,
    null for an open end), zone, filters as given, rows, total (`SUMS` unless the report
    adds to it), unpriced models and rules, and the index note."""
    return {
        "today": _TEXT,
        "since": _WHEN,
        "until": _WHEN,
        "tz": _TEXT,
        "filters": _named(_SAYS),
        "rows": lb.Out("list", items=lb.Out("table", items=row)),
        "total": lb.Out("table", items=SUMS if total is None else total),
        "unpriced_models": _WORDS,
        "rules": _WORDS,
        "index": INDEX,
        **extra,
    }


#: One row of `/api/daily` and `/api/cost`: `period` is the day (`YYYY-MM-DD`) or the
#: month (`YYYY-MM`), null for requests with no time.
PERIOD_ROW = {"period": _MAYBE, "model": _MAYBE, **ROW_SUMS}
DAILY = _report(PERIOD_ROW, by=_TEXT)
COST = _report(PERIOD_ROW)

#: What a cold resume of a session would pay to write its context to the cache again:
#: `dollars` is the context's tokens at the cache-write price of `model`, the model of the
#: session's newest request, at that request's time; `write` is `1h` when the 1-hour part
#: of the main file's cache writes is more than half of them, else `5m`, and names the
#: price used. `dollars` is null when that price is unknown, and `reason` says why.
RESUME = lb.Out("table", items={"dollars": _MAYBE_FLOAT, "write": _TEXT, "model": _MAYBE,
                                "reason": _MAYBE})
#: How full a session's context was at its newest request: `tokens` is the whole prompt
#: of the newest claimed request of the session's main file, `window` the one it ran
#: against (the harness's own, else the model table's, else null), and `resume` what
#: resuming it cold would pay. The whole value is null when the session has no such
#: request or its prompt size is unknown.
CONTEXT = lb.Out("table", nullable=True, items={"tokens": _INT, "window": _MAYBE_INT,
                                                "resume": RESUME})

#: A session's own restart-point marks, worked out live from its main reader's calls in
#: the index as `/api/restart-point` works them out: each mark it gives, `mark` (`1x`,
#: `1.5x`, `2x`, in that order) and `tokens`, the context size it sits at. The list is
#: empty when the session's calls or the model table give none, and `marks_reason` beside
#: it says why; `marks_reason` is null when the marks are given, and for a row with no
#: session id, which has none.
MARKS = lb.Out("list", items=lb.Out("table", items={"mark": _TEXT, "tokens": _INT}))

#: What names one session, wherever an answer names one. `harness` and `session_id` are
#: the index's, for the page's addresses and requests; a session is shown by `name`,
#: `folder` and `started`, never by its id.
#:
#: * `known`: true when the sessions module holds the session's record; false when it
#:   was looked for under every root of its harness and none holds it (the record is
#:   gone); null when it was not looked for: its harness's root was not listed whole,
#:   the row has no session id, or the sessions module could not be asked.
#: * `name`: the name typed for the session in its harness; null when it has none, for
#:   a Codex or an OpenCode session, and unless `known` is true.
#: * `folder`: the folder the session's record gives, else the `cwd` the index stored.
#: * `started`: when the session's record says it started. With `known` false it is the
#:   time of the earliest request the index holds for the session, and with `known`
#:   null it is null: the first request's time stands in only for a record that is gone.
SESSION_REF = {
    "harness": _TEXT,
    "session_id": _MAYBE,
    "name": _MAYBE_SAYS,
    "folder": _MAYBE_PATH,
    "started": _WHEN,
    "known": _MAYBE_BOOL,
}

#: One session: what names it, its main file's `cwd` and project, its models, its first
#: and last request in range, its context and its marks. `session_id` is null for a file
#: with no session id: no route reads such a row by id, so it has no session view, a null
#: `context`, no marks and a null `known`. `turns` is how many distinct turns its main file's
#: requests carry, whatever the range, 0 when none carries a turn id;
#: `subagent_share` the part of its cost in range its subagents ran up, 0 to 1, 0 when
#: its cost is 0 and null when its cost or its subagents' is not known.
SESSION_ROW = {
    **SESSION_REF,
    "cwd": _MAYBE_PATH,
    "project": _MAYBE,
    "models": _WORDS,
    "first_ts": _WHEN,
    "last_ts": _WHEN,
    "turns": _INT,
    "subagent_share": _MAYBE_FLOAT,
    "context": CONTEXT,
    "marks": MARKS,
    "marks_reason": _MAYBE_SAYS,
    **ROW_SUMS,
}
#: `rows` is `[skip, skip + top)` of the sessions in order; `count` is all of them (all
#: `q` finds, when it is given) and `more` those after the rows sent.
SESSIONS = _report(SESSION_ROW, top=_INT, skip=_INT, count=_INT, more=_INT)

#: One agent and model of a session: `agent` is `main` for the main file, else the
#: agent's id; `kind` its file's kind.
AGENT_ROW = {
    "agent": _TEXT,
    "kind": _TEXT,
    "title": _MAYBE_SAYS,
    "model": _MAYBE,
    "first_ts": _WHEN,
    "last_ts": _WHEN,
    **ROW_SUMS,
}
#: `ref` is what names the session, null when no `harness` was asked for and the index
#: holds no one harness's session of that id; then `marks` is empty and `marks_reason`
#: null too. `lower_bound` holds what sessions says the stored cloud copy the answer
#: counts lacks, a line each, so its figures are a lower bound; empty for a session that
#: is no copy.
SESSION = _report(AGENT_ROW, context=CONTEXT, marks=MARKS, marks_reason=_MAYBE_SAYS,
                  ref=lb.Out("table", nullable=True, items=SESSION_REF),
                  lower_bound=lb.Out("list", items=_SAYS))

#: One project key, or for files with none, one `cwd`; by folder, one `cwd` and no key.
PROJECT_ROW = {"project": _MAYBE, "cwd": _MAYBE_PATH, "models": _WORDS, **ROW_SUMS}
#: `by` is the grouping asked for; `home` the account's home folder, null when the page
#: server cannot say it, so the page can write a folder under it from `~`.
PROJECTS = _report(PROJECT_ROW, by=_TEXT, home=_MAYBE_PATH)

#: Where one model's price came from (the API's provenance without its `source`).
PROVENANCE = lb.Out("table", items={
    "layer": _MAYBE,
    "step": _INT,
    "rule": _TEXT,
    "row": _MAYBE,
    "snapshot": _MAYBE,
    "overridden": _WORDS,
    "period": lb.Out("table", nullable=True, items={"from": _MAYBE, "to": _MAYBE}),
    "note": _MAYBE_SAYS,
    "filled": _WORDS,
    "variant": _MAYBE,
})
MODEL_ROW = {"model": _MAYBE, "provenance": lb.Out("list", items=PROVENANCE), **ROW_SUMS}
MODELS = _report(MODEL_ROW)

#: Dollars per million tokens, null where the table doesn't know the price.
_PRICE = lb.Out("float", nullable=True)
_PRICES = lb.Out("table", items={name: _PRICE for name in (
    "input", "output", "cache_read", "cache_write_5m", "cache_write_1h")})

#: A cost's split by token class and price tier: `tier` null for the row's own prices.
SPLIT = lb.Out("list", items=lb.Out("table", items={
    "class": _TEXT, "tier": _MAYBE, "tokens": _INT, "cost": _FLOAT}))
#: One term of a price group's cost: its class's tokens, the price they paid (null when
#: unknown), the dollars (null in a group that can't be priced) and where the price came
#: from (`row`, `tier` or `tier-input`; null for a model the table doesn't know).
TERM = lb.Out("table", items={
    "class": _TEXT, "tokens": _INT, "price": _PRICE, "cost": _WHEN, "price_from": _MAYBE,
    "unknown": _WORDS})
#: One price group of a cost-terms row, a line of the Reconcile table: `provider` is the
#: requests' own (null where the harness gives none), `above` the tier's prompt-size bound
#: (0 for none), `period` the dated `[[model]]` row in force.
GROUP = lb.Out("table", items={
    "model": _MAYBE,
    "provider": _MAYBE,
    "tier": _MAYBE,
    "above": _INT,
    "period": lb.Out("table", nullable=True, items={"from": _MAYBE, "to": _MAYBE}),
    "provenance": PROVENANCE,
    "requests": _INT,
    "terms": lb.Out("list", items=TERM),
    "cost": _WHEN,
    "unpriced_tokens": _INT,
    "unknown_rows": _INT,
    "rule": _MAYBE,
    "why": _MAYBE,
    "unknown": _WORDS,
})
#: One row of `/api/terms`: its key is `model`, `period` (a day or a month) or `agent`
#: and `kind`, as `by` says; the others are null.
TERMS_ROW = {"model": _MAYBE, "period": _MAYBE, "agent": _MAYBE, "kind": _MAYBE,
             **ROW_SUMS, "groups": lb.Out("list", items=GROUP), "split": SPLIT}
#: What caching saved over a terms answer, an estimate: the same tokens with no cache,
#: at the same prices. `read_tokens` of `input_tokens` (the whole prompts) were read
#: from cache; `reads_at_input` is those reads at each price group's own input price,
#: `reads_cost` what they did cost, `write_extra` what the cache writes cost over the
#: input price, and `saved` the first less the other two, 0 or less where caching cost
#: more than it saved. Null when the answer holds no cache read, and when a group that
#: holds cache reads or writes is unpriced or lacks a price the sums need.
SAVING = lb.Out("table", nullable=True, items={
    "input_tokens": _INT, "read_tokens": _INT, "reads_at_input": _FLOAT,
    "reads_cost": _FLOAT, "write_extra": _FLOAT, "saved": _FLOAT})
TERMS = _report(TERMS_ROW, total={**SUMS, "split": SPLIT, "saving": SAVING}, by=_TEXT)

#: One request of `/api/requests`: `n` is its place on the request axis, `context` its
#: whole prompt (null when unknown), `window` the one it ran against (null when unknown).
REQUEST_ROW = {
    "n": _INT,
    "ts": _WHEN,
    "model": _MAYBE,
    "tier": _MAYBE,
    "turn": _MAYBE_INT,
    "turn_start": _BOOL,
    "context": _MAYBE_INT,
    "window": _MAYBE_INT,
    "fresh_input": _INT,
    "cache_read": _INT,
    "cache_write_5m": _INT,
    "cache_write_1h": _INT,
    "output": _INT,
    "unknown": _WORDS,
    "synthetic": _BOOL,
    "cost": _WHEN,
    "split": lb.Out("list", items=lb.Out("table", items={"class": _TEXT, "cost": _WHEN})),
}
#: The requests' total: their sums, the compactions between them (`after` rows come
#: before each), how many turns, and what the report can't show.
REQUESTS = _report(REQUEST_ROW, total={
    **SUMS,
    "marks": lb.Out("list", items=lb.Out("table", items={
        "after": _INT, "ts": _WHEN, "trigger": _MAYBE, "pre_tokens": _MAYBE_INT})),
    "turns": _MAYBE_INT,
    "claimed_elsewhere": _INT,
    "copied_marks": _INT,
    "marks_known": _BOOL,
})

_CONDITIONS = lb.Out("table", items={"above_tokens": _MAYBE_INT, "service_tier": _MAYBE,
                                     "speed": _MAYBE})
#: One model's rates now: `asked_provider` is the provider it was looked up under (null
#: for none); each tier carries the prices a request under it pays and which of them came
#: from the tier's input price or the model's own row; an unknown fact is null and named
#: in `unknown`.
RATE = lb.Out("table", items={
    "model": _MAYBE,
    "asked_provider": _MAYBE,
    "input": _PRICE,
    "output": _PRICE,
    "cache_read": _PRICE,
    "cache_write_5m": _PRICE,
    "cache_write_1h": _PRICE,
    "window": _MAYBE_INT,
    "max_output": _MAYBE_INT,
    "provider": _MAYBE,
    "tiers": lb.Out("list", items=lb.Out("table", items={
        "name": _TEXT, "conditions": _CONDITIONS, "prices": _PRICES,
        "from_tier_input": _WORDS, "from_row": _WORDS})),
    "provenance": PROVENANCE,
    "unknown": _WORDS,
})
#: One `[[model]]` row of usage's config, with its dated period and note.
OVERRIDE = lb.Out("table", items={
    "id": _TEXT,
    "match": _TEXT,
    "prices": _PRICES,
    "window": _MAYBE_INT,
    "max_output": _MAYBE_INT,
    "tiers": lb.Out("list", items=lb.Out("table", items={
        "name": _TEXT, "conditions": _CONDITIONS, "prices": _PRICES})),
    "provider": _MAYBE,
    "from": _MAYBE,
    "to": _MAYBE,
    "note": _MAYBE,
})
PRICES = {
    "effective_date": _MAYBE,
    "rows": _INT,
    "layers": lb.Out("list", items=lb.Out("table", items={
        "layer": _TEXT, "date": _MAYBE, "rows": _INT})),
    "overrides": lb.Out("list", items=OVERRIDE),
    "problems": _WORDS,
    "models": lb.Out("list", items=RATE),
    "matched": _INT,
}

#: One lane of the index: what the last pass learnt of it and what the index holds for it.
LANE = lb.Out("table", items={
    "lane": _TEXT,
    "harness": _MAYBE,
    "state": _MAYBE,
    "reason": _MAYBE_SAYS,
    "root": _MAYBE_PATH,
    "listed": _MAYBE_INT,
    "compressed": _MAYBE_INT,
    "other_root": _MAYBE_INT,
    "checked_at": _WHEN,
    "unreadable": lb.Out("list", items=lb.Out("table", items={
        "path": lb.Out("string", mark="path"), "reason": _SAYS})),
    "imports_path": _MAYBE_PATH,
    "imports_reason": _MAYBE_SAYS,
    "imported": _MAYBE_INT,
    "originator_only": _MAYBE_INT,
    "files": _INT,
    "excluded": _INT,
    "held": _INT,
    "held_reasons": _named(_INT),
    "requests": _INT,
    "duplicates": _INT,
})
_FILE = {"lane": _TEXT, "path": lb.Out("string", mark="path"), "part": _TEXT}
STATUS = {
    "today": _TEXT,
    "harness_names": lb.Out("table", items={name: _TEXT for name in HARNESSES}),
    "lanes": lb.Out("list", items=LANE),
    "total": lb.Out("table", items={
        "files": _INT,
        "excluded": _INT,
        "held": _INT,
        "requests": _INT,
        "duplicates": _INT,
        "lanes": _INT,
        "held_rows": lb.Out("list", items=lb.Out("table", items={**_FILE, "reason": _SAYS})),
        "duplicate_files": _INT,
        "duplicate_rows": lb.Out("list", items=lb.Out("table", items={
            **_FILE,
            "session_id": _MAYBE,
            "requests": _INT,
            "of_lane": _TEXT,
            "of_path": lb.Out("string", mark="path"),
            "of_part": _TEXT,
        })),
        "last_pass": _WHEN,
        "index_version": _INT,
    }),
    "index": INDEX,
}

#: One plan window. Times are ISO 8601 UTC; `dollars` holds the dollar figures the
#: reading gave beside the window. The age of a reading is `now` minus `seen_at`, the
#: last report of those figures, or `observed_at` when the reading was not reported
#: again. `opened` is when the window started, null when the readings cannot say.
#: `usage_account_id` and `usage_account_name` name the usage account the reading
#: belongs to, null when the reading names none; two accounts of one harness give
#: rows of the same harness and limit, told apart by the account id. `signin_state`
#: is the account's latest stored sign-in state (`signed-in`, `signed-out`, `unknown`),
#: null when none is stored. `unscheduled_reset` is the reset ahead of schedule of the
#: row's period, null when there was none: when it was seen and at what percent, the
#: reading before it and the reset it came ahead of.
WINDOW = lb.Out("table", items={
    "harness": _TEXT,
    "usage_account_id": _MAYBE,
    "usage_account_name": _MAYBE_SAYS,
    "signin_state": _MAYBE,
    "limit_id": _TEXT,
    "window_minutes": _MAYBE_INT,
    "label": _TEXT,
    "state": _TEXT,
    "reason": _MAYBE_SAYS,
    "slot": _MAYBE,
    "used_percent": _WHEN,
    "resets_at": _MAYBE,
    "observed_at": _MAYBE,
    "seen_at": _MAYBE,
    "source": _MAYBE,
    "session_id": _MAYBE,
    "plan_type": _MAYBE,
    "full_at": _MAYBE,
    "projection": _MAYBE,
    "fit": _INT,
    "opened": _MAYBE,
    "note": _MAYBE_SAYS,
    "dollars": _named(_FLOAT),
    "unknown": _WORDS,
    "unscheduled_reset": lb.Out("table", nullable=True, items={
        "observed_at": _TEXT, "used_percent": _FLOAT, "before_observed_at": _TEXT,
        "before_percent": _FLOAT, "scheduled_reset_at": _TEXT}),
})
#: The windows, the page server's date in the shown zone, and what the last Codex pull did when one
#: was wanted: always null on `/api/limits`, which makes none.
LIMITS = {
    "today": _TEXT,
    "rows": lb.Out("list", items=WINDOW),
    "pull": lb.Out("table", nullable=True, items={
        "tried": _BOOL, "ok": _BOOL, "reason": _MAYBE_SAYS, "via": _MAYBE, "added": _INT}),
    "notes": lb.Out("list", items=_SAYS),
}

#: One reading of a window's period: when it was read (ISO 8601 UTC) and its percent,
#: null when the reading gave none.
_READING = {"at": _TEXT, "used_percent": _WHEN}
#: One window opened: the row `/api/limits` shows for it, when it started, the readings
#: of its period and the sessions it was used by. Times are ISO 8601 UTC, as a limits
#: row's are, but `now`. `readings.last` is the reading the row is from and `first` the
#: period's earliest, null when that is the same one; `last.session` is what names the
#: session the reading came from, null when the reading names none. `used` is this
#: machine's sessions of the harness with requests since the window opened: how many
#: (`count`), their requests and cost since then, and the ten dearest, each with what
#: names it; null for a limit that is not the harness's main one, with a null `opened`,
#: and when there is no index to read.
OPENED_WINDOW = {
    "now": _FLOAT,
    "today": _TEXT,
    "harness": _TEXT,
    "limit_id": _TEXT,
    "window_minutes": _INT,
    "resets_at": _TEXT,
    "used_percent": _FLOAT,
    "opened": _MAYBE,
    "readings": lb.Out("table", nullable=True, items={
        "count": _INT,
        "first": lb.Out("table", nullable=True, items=_READING),
        "last": lb.Out("table", items={
            **_READING,
            "session": lb.Out("table", nullable=True, items=SESSION_REF)})}),
    "used": lb.Out("table", nullable=True, items={
        "since": _TEXT,
        "count": _INT,
        "requests": _INT,
        "cost": _WHEN,
        "complete": _BOOL,
        "rows": lb.Out("list", items=lb.Out("table", items={
            **SESSION_REF, "requests": _INT, "cost": _WHEN}))}),
}

#: One basis of a window's pace: `basis` is `recent`, `day` or `window`; `from` says
#: where its projection runs from, `now` (recent) or `newest` (the newest reading);
#: `since` is where its line starts, `per_hour` its rate in percent an hour, `at_reset`
#: the percent it lands on at the reset (at most 100), `full_at` when it reaches 100 if
#: before the reset, `readings` how many readings it rests on, and `reason` why a figure
#: is null.
PACE = lb.Out("table", items={
    "basis": _TEXT,
    "from": _TEXT,
    "since": _MAYBE,
    "per_hour": _MAYBE_FLOAT,
    "at_reset": _MAYBE_FLOAT,
    "full_at": _MAYBE,
    "readings": _INT,
    "reason": _MAYBE,
})
#: One window's current period, `moxi_usage.api.readings`'s answer: the newest reading's
#: percent and time (`at`), the period's readings, the oldest first, when the window
#: reached the newest percent (`level_since`), the setting the recent pace fits over
#: (`recent_minutes`), the recent, day and window paces, and the percent an hour that
#: would use what is left by the reset, from the newest reading (`needed_per_hour`).
#: Times are ISO 8601 UTC, as a limits row's are, but `now`.
READINGS = {
    "now": _FLOAT,
    "harness": _TEXT,
    "limit_id": _TEXT,
    "window_minutes": _INT,
    "opened": _MAYBE,
    "resets_at": _TEXT,
    "used_percent": _FLOAT,
    "at": _TEXT,
    "readings": lb.Out("list", items=lb.Out("table", items=_READING)),
    "level_since": _TEXT,
    "recent_minutes": _INT,
    "paces": lb.Out("list", items=PACE),
    "needed_per_hour": _MAYBE_FLOAT,
}

#: What spent: output tokens, dollars (null when none of it could be priced), and
#: `complete`, false when any of it was unpriced or a count unreported.
_SPENT = {"output": _INT, "cost": _WHEN, "complete": _BOOL}
#: A rate a point, or what the points left buy at it: output tokens and dollars, each
#: null where it cannot be said, and `complete`, false when a sum it rests on is.
_RATE = lb.Out("table", items={"output": _MAYBE_FLOAT, "cost": _MAYBE_FLOAT,
                               "complete": _BOOL})
#: What a point of one window cost on this machine, `moxi_usage.api.per_percent`'s
#: answer. `spent` is the harness's requests from the window's start to the newest
#: reading, null when spend is not summed against this window (a limit that is not the
#: harness's main one) or there is no index; `typical` is that over the newest percent,
#: with `typical_reason` when it is null. A climb runs from a reading to the next at least
#: 3 points higher; `low` and `high` are the rates a point of the climbs that ran at the
#: lowest and the highest output a point, each one climb's output and cost, null with
#: `range_reason` under two climbs, and `climb_count` how many there were. `buys` is
#: what the points `left` buy at each rate. `note` says what the figures measure. Times
#: are ISO 8601 UTC but `now`.
PER_PERCENT = {
    "now": _FLOAT,
    "harness": _TEXT,
    "limit_id": _TEXT,
    "window_minutes": _INT,
    "opened": _MAYBE,
    "used_percent": _FLOAT,
    "at": _TEXT,
    "spent": lb.Out("table", nullable=True, items=_SPENT),
    "typical": _RATE,
    "typical_reason": _MAYBE,
    "low": _RATE,
    "high": _RATE,
    "range_reason": _MAYBE,
    "climb_count": _INT,
    "climbs": lb.Out("list", items=lb.Out("table", items={
        "from": _TEXT, "to": _TEXT, "points": _FLOAT, **_SPENT})),
    "left": _FLOAT,
    "buys": lb.Out("table", items={"typical": _RATE, "low": _RATE, "high": _RATE}),
    "note": _TEXT,
}

#: One harness's sums over a span: dollars (null when none of it could be priced),
#: output tokens, requests, and `complete`.
_HARNESS_SUMS = lb.Out("list", nullable=True, items=lb.Out("table", items={
    "harness": _TEXT, "cost": _WHEN, "output": _INT, "requests": _INT, "complete": _BOOL}))
#: The last periods of one window, `moxi_usage.api.periods`'s answer, the current one
#: first, cut at its start and stepped back by the window's duration. Each period carries
#: every harness's sums over all of it (`by_harness`) and up to the same elapsed point as
#: the current one (`to_elapsed`, `elapsed_s` into it), both null where spend is not
#: summed (`reason` says why), and the last percent the store holds of it, null for one
#: the store no longer keeps. `usual` is each harness's median over the closed periods,
#: null with fewer than three; `projected` is true when a period ended before the
#: window's oldest stored reading. Times are ISO 8601 UTC but `now`.
PERIODS = {
    "now": _FLOAT,
    "harness": _TEXT,
    "limit_id": _TEXT,
    "window_minutes": _INT,
    "elapsed_s": _FLOAT,
    "periods": lb.Out("list", items=lb.Out("table", items={
        "opened": _TEXT, "resets_at": _TEXT, "open": _BOOL, "by_harness": _HARNESS_SUMS,
        "to_elapsed": _HARNESS_SUMS, "used_percent": _MAYBE_FLOAT})),
    "usual": lb.Out("list", nullable=True, items=lb.Out("table", items={
        "harness": _TEXT, "cost": _MAYBE_FLOAT, "output": _MAYBE_FLOAT,
        "cost_to_elapsed": _MAYBE_FLOAT, "output_to_elapsed": _MAYBE_FLOAT})),
    "reason": _MAYBE,
    "history_days": _FLOAT,
    "projected": _BOOL,
}

#: One harness's main 5-hour and 7-day windows, as Home's Usage row reads them: `seen_at`
#: is when its newest window's figures were last reported and `observed_at` when they
#: were first read; each window is `fresh`, `window` is `5h` or `7d` from its duration,
#: and `opened` is when it started, null when the readings cannot say.
SUMMARY_PLAN = {
    "harness": _TEXT,
    "observed_at": _TEXT,
    "seen_at": _TEXT,
    "windows": lb.Out("list", items=lb.Out("table", items={
        "window": _TEXT, "used_percent": _FLOAT, "resets_at": _TEXT,
        "full_at": _MAYBE, "opened": _MAYBE}))}

#: Home's Usage row. `limits` is the plan of the harness reported last, null when no
#: harness has a main window read; `plans` is every harness's plan, in the order the
#: limits list harnesses.
#: `cost` is today's dollars summed over its models, `complete` false when one of them
#: is unpriced; null when there is no request today or no index. Times are ISO 8601 UTC,
#: as a limits row's are, but `now`.
SUMMARY = {
    "now": _FLOAT,
    "limits": lb.Out("table", nullable=True, items=SUMMARY_PLAN),
    "plans": lb.Out("list", items=lb.Out("table", items=SUMMARY_PLAN)),
    "cost": lb.Out("table", nullable=True, items={
        "day": _TEXT, "dollars": _FLOAT, "complete": _BOOL}),
}

#: One reader's restart point, worked out live from its own calls: the `harness` and
#: `session` asked for, `model` the reader's newest named model as it is priced (a bracket
#: or date suffix taken off; null when none is known), `marks` its 1x, 1.5x and 2x marks
#: in that order, and `reason` why there is no point (no index, no such reader, or its
#: calls or the model table give none), else null. A mark is `{mark, tokens, reason}`:
#: `tokens` the context size it sits at, or `reason` why there is none; exactly one of
#: the two is null.
RESTART_POINT = {"harness": _TEXT, "session": _TEXT, "model": _MAYBE,
                 "marks": lb.Out("list", items=lb.Out("table", items={
                     "mark": _TEXT, "tokens": _MAYBE_INT, "reason": _MAYBE_SAYS})),
                 "reason": _MAYBE_SAYS}

#: The skill loads of the last 30 days (`reports.skills_answer`), and `running`, whether
#: a pass this server started runs now. `harnesses` are those whose skill loads it counts,
#: which a lane in `/api/status` doesn't say. `dir` is the folder the harness loaded the skill
#: from, `\` as `/`, no trailing `/`, lower-cased after a drive letter, and carries the
#: mark `path`; names, harnesses, counts, times, session ids and the `missing` codes carry none.
SKILL_LOAD_ROW = lb.Out("table", items={
    "harness": _TEXT,
    "name": _MAYBE,
    "dir": _MAYBE_PATH,
    "via": _TEXT,
    "counts": lb.Out("list", items=_INT),
    "loads": _INT,
    "last_at": _WHEN,
    "in": lb.Out("list", items=_INT),
})
SKILL_LOADS = {
    "tz": _TEXT,
    "days": _WORDS,
    "rows": lb.Out("list", items=SKILL_LOAD_ROW),
    "sessions": lb.Out("list", items=lb.Out("table", items={
        "harness": _TEXT, "session": _TEXT})),
    "harnesses": _WORDS,
    "complete": _BOOL,
    "missing": lb.Out("list", items=lb.Out("table", items={
        "code": _TEXT,
        "harness": _MAYBE,
        "count": _MAYBE_INT,
        "date": _MAYBE,
        "note": _MAYBE,
        "name": _MAYBE,
        "dir": _MAYBE_PATH,
    })),
    "last_pass": _WHEN,
    "running": _BOOL,
}

#: The index topic: whether a pass started here runs now, the last pass, and its note.
INDEX_TOPIC = {"running": _BOOL, "last_pass": _WHEN, "note": _MAYBE_SAYS}

#: The keys that name one plan window.
_WINDOW_QUERY = {"harness": lb.Field("enum", values=LIMIT_HARNESSES),
                 "limit_id": lb.Field("string", max=512),
                 "minutes": lb.Field("int")}

#: One exact model row's prices, as the shared form sends them. Input and output are
#: required because a row that sets any price replaces every lower-layer price.
MODEL_PRICE_BODY = {
    "id": lb.Field("string", max=512),
    "input": lb.Field("string", max=100),
    "output": lb.Field("string", max=100),
    "cache_read": lb.Field("string", required=False, max=100),
    "cache_write_5m": lb.Field("string", required=False, max=100),
    "cache_write_1h": lb.Field("string", required=False, max=100),
}

PAGE = lb.Page(
    routes=(
        lb.Route("/api/limits", "read", "moxi_usage.pagehandlers:limits",
                 returns={"now": _FLOAT, **LIMITS}),
        lb.Route("/api/window", "read", "moxi_usage.pagehandlers:window",
                 query=_WINDOW_QUERY, returns=OPENED_WINDOW),
        lb.Route("/api/readings", "read", "moxi_usage.pagehandlers:readings",
                 query=_WINDOW_QUERY, returns=READINGS),
        lb.Route("/api/per-percent", "read", "moxi_usage.pagehandlers:per_percent",
                 query=_WINDOW_QUERY, returns=PER_PERCENT),
        lb.Route("/api/periods", "read", "moxi_usage.pagehandlers:periods",
                 query={**_WINDOW_QUERY,
                        "count": lb.Field("int", required=False, max=PERIODS_MAX)},
                 returns=PERIODS),
        lb.Route("/api/daily", "read", "moxi_usage.pagehandlers:daily",
                 query={"by": lb.Field("enum", required=False, values=("day", "month")),
                        **FILTERS},
                 returns=DAILY),
        lb.Route("/api/sessions", "read", "moxi_usage.pagehandlers:sessions",
                 query={"top": lb.Field("int", required=False, max=TOP_MAX),
                        "skip": lb.Field("int", required=False),
                        "sort": lb.Field("enum", required=False, values=SESSION_SORTS),
                        "order": lb.Field("enum", required=False, values=("asc", "desc")),
                        "q": lb.Field("string", required=False, max=FIND_MAX_CHARS),
                        **FILTERS},
                 returns=SESSIONS),
        lb.Route("/api/session", "read", "moxi_usage.pagehandlers:session",
                 query={"session": lb.Field("string", max=512), **FILTERS},
                 returns=SESSION),
        lb.Route("/api/projects", "read", "moxi_usage.pagehandlers:projects",
                 query={"by": lb.Field("enum", required=False,
                                       values=("project", "folder")), **FILTERS},
                 returns=PROJECTS),
        lb.Route("/api/models", "read", "moxi_usage.pagehandlers:models",
                 query=FILTERS, returns=MODELS),
        lb.Route("/api/terms", "read", "moxi_usage.pagehandlers:terms",
                 query={"by": lb.Field("enum", required=False,
                                       values=("model", "day", "month", "agent")),
                        "session": lb.Field("string", required=False, max=512), **FILTERS},
                 returns=TERMS),
        lb.Route("/api/requests", "read", "moxi_usage.pagehandlers:requests",
                 query={"session": lb.Field("string", max=512),
                        "agent": lb.Field("string", required=False, max=512), **FILTERS},
                 returns=REQUESTS),
        lb.Route("/api/prices", "read", "moxi_usage.pagehandlers:prices",
                 query={"models": lb.Field("string", required=False, max=16384),
                        "providers": lb.Field("string", required=False, max=4096),
                        "q": lb.Field("string", required=False, max=200)},
                 returns=PRICES),
        lb.Route("/api/status", "read", "moxi_usage.pagehandlers:status", returns=STATUS),
        lb.Route("/api/skill-loads", "read", "moxi_usage.pagehandlers:skill_loads",
                 query={"tz": lb.Field("string", required=False, max=64)},
                 returns=SKILL_LOADS),
        lb.Route("/api/restart-point", "read", "moxi_usage.pagehandlers:restart_point",
                 query={"harness": lb.Field("enum", values=HARNESSES),
                        "session": lb.Field("string", max=512),
                        "agent": lb.Field("string", required=False, max=512)},
                 returns=RESTART_POINT),
        lb.Route("/api/cost", "read", "moxi_usage.pagehandlers:cost", returns=COST),
        lb.Route("/api/summary", "read", "moxi_usage.pagehandlers:summary",
                 returns=SUMMARY, gateway=True),
        lb.Route("/api/pass", "act", "moxi_usage.pagehandlers:start_pass",
                 returns={"started": _BOOL, "running": _BOOL}),
        lb.Route("/api/model-price", "act", "moxi_usage.pagehandlers:model_price",
                 body=MODEL_PRICE_BODY, returns={"model": _TEXT, "saved": _BOOL}),
        lb.Route("/api/events", "read", "moxi_usage.pagehandlers:events", stream=True,
                 topics={"limits": lb.Out("table", items=LIMITS),
                         "index": lb.Out("table", items=INDEX_TOPIC)}),
    ),
    assets="web",
)

__all__ = ["AGENT_ROW", "CONTEXT", "COST", "DAILY", "FILTERS", "FIND_MAX_CHARS",
           "FIND_MIN_CHARS", "GROUP", "HARNESSES", "INDEX",
           "INDEX_TOPIC", "LANE", "LIMITS", "LIMIT_HARNESSES", "MARKS", "MODELS", "MODEL_ROW",
           "MODEL_PRICE_BODY",
           "OPENED_WINDOW", "OVERRIDE", "PACE", "PAGE", "PERIODS", "PERIODS_MAX",
           "PER_PERCENT", "READINGS",
           "PERIOD_ROW", "PRICES", "PROJECTS", "PROJECT_ROW", "PROVENANCE", "RATE",
           "REQUESTS", "REQUEST_ROW", "RESTART_POINT", "RESUME", "ROW_SUMS", "SAVING", "SESSION", "SESSIONS",
           "SESSION_REF", "SESSION_ROW", "SESSION_SORTS", "SKILL_LOADS", "SKILL_LOAD_ROW",
           "SPLIT", "SUMMARY", "SUMMARY_PLAN", "STATUS", "SUMS", "TERM", "TERMS", "TERMS_ROW", "TOP_DEFAULT", "TOP_MAX",
           "USED_MAX", "WINDOW"]

"""sessions' page: the routes its page server answers, declared as data.

    GET  /api/phone      nothing private (`shape` only); the one gateway read, so the
                         gateway mounts this page's assets for a paired phone, whose
                         page draws only turns' waiting list and live chat
    GET  /api/window     one session's last turns, read backward (`window()`), with its
                         header; `before` pages back to the turns before an earlier answer;
                         `at` reads the records around a moment instead
                         (`view.records_around`)
    GET  /api/subagents  a session's subagents (`subagents()`): `listed`, `none`,
                         `unreadable` or `unsupported`, with the reason

    GET  /api/list       every harness's sessions, counted and cut into groups
    GET  /api/archived   older sessions from the local index, when asked with archived=1
    GET  /api/more       the next rows of one group of that list
    GET  /api/session    one session of the list, opened
    GET  /api/folders    the folders the listed sessions ran in
    GET  /api/projects   the sessions folded into projects, and this week's folders that
                        no project holds
    GET  /api/names      the names typed for the newest Claude Code sessions, by claim
    GET  /api/shells     one session's background shells, including its subagents' or
                        spawned threads' shells

    GET  /api/uploads/formats  the upload formats installed, by name and line, and the
                               largest file the upload route takes
    POST /api/uploads/open     an act: opens an upload run (`moxi_sessions.uploadruns`)
    POST /api/uploads/file     an upload: one file of an open run, by `run`, its position
                               `n` from 1 and its `name` in the set dropped or picked
    POST /api/uploads/start    an act: starts the child of run `run` (in the body), which
                               reads its files as one upload
    GET  /api/uploads/runs     every run the upload record keeps, its state and its
                               counts by file position

The uploads routes are the desk's only: no act here is confirmed, and an upload route
never reaches the gateway. The upload route takes a file up to `uploads.max_file_mib`, as
the setting stood when the page server started. `/api/uploads/formats`, the panel's first
request, sweeps stale runs (`uploadruns.sweep`) the first time it is asked in the page
server's life, and `/api/uploads/open` sweeps each time.

The other routes are reads; only `/api/shells` writes, appending an ended Claude Code shell's tail
to `shell-tails.jsonl` the first time it can be read. A session is named by `harness` and
`session`, the harness's own id, which `find()` resolves under the harness's root as the
page server's environment and sessions' config give it. `agent` names a Claude Code
subagent, which shares its parent's session id. An OpenCode child session and a Codex
subagent thread are sessions of their own, so each is named by its own id and takes no
`agent`.

`before` is a string because a position differs by harness: a byte offset in a Claude
Code transcript or a Codex rollout, a message id in OpenCode's database. One that does
not parse for its harness (a whole-number offset, or a non-empty OpenCode message id) is
refused with the reason. A well-formed one is not checked against the session: an offset
past the end reads from the end, and one inside a line answers that line as undecodable.
The page sends back only the `before` an answer gave it. A session `find()` cannot find or
read, and a source a read cannot open, are refused too: each answer says why, never a bare
server error.

**Every shape is fixed.** A record goes out as one view row whose keys are those its kind
carries (`RECORD`), never as the record's JSON: no `extra`, no `raw`, no tool call's
input and no tool output, since a declared shape has no union and no map with open keys.
A tool result is its size and error flag. A message's text is sent whole up to
`TEXT_MAX` bytes, cut there with `truncated` set, so the page can show the first part and
expand the rest without asking again. A value the harness did not say is left out of the
row and named in its `unknown` list, as the shape's own JSON does; so is a value of a type
the row does not carry. `"shape"` at the top is the shape version.

Message text, tool call summaries, titles, subagent descriptions and every reason are
marked `redact`; the cwd and every source path are marked `path`. Only the gateway acts on
a mark, and no route here but `/api/phone` is the gateway's; it returns only `shape`, so
nothing private reaches a phone through sessions. A refusal's reason is not marked: it can name
a root or a file, which is useful at the desk, so a route opened to the gateway would need
its reasons kept free of paths first.

**The list.** The four list routes read through one catalog the page server keeps for
its life (`moxi_sessions.catalog.shared()`), so what one request read the next reuses.
They (and `/api/projects`) list main sessions only: a subagent is counted on its
session's row. Their answers are stated here, once. `null` stands for a fact that was
not read, never for zero or an
empty text; a time is epoch seconds; each answer starts with `shape`.

The filters, each optional, are the same on `/api/list` and `/api/more`: `harness`;
`since` (changed at or after it) and `until` (changed before it), epoch seconds as a
number; `folder`, an absolute path a session's own record names (compared as written,
but for the slashes at its end); `find`, text of 2 characters or more that a session's
id starts with, or that the last segment of its folder or the row's `name` (the name
typed for it in the harness) contains, without regard to case, and, with `typed=1`, a
session in which a person typed a prompt that holds every word of it (below); without
`typed=1`, not what was said in it; `project`, a project's key, for the sessions whose folder that project holds, as
`/api/projects` folds them (one `for_paths` call to projects over the distinct folders).
`/api/folders` takes them all but `folder`. `project` is refused with the reason when
projects is not installed or offers no interface 2 (the sentence `/api/projects` gives
for `off`), and when projects can't answer (its `error` sentence). `folder`,
`find`, `project` and `/api/folders` read the head of every session not read yet, once for the
server's life; so does `/api/projects`, and no other request. `find` also reads the last
turn of each Claude Code session it has not matched by id or folder, for its name, and
again only once the file has changed.

*`typed=1`*, an optional key of `/api/list`, `/api/more` and `/api/folders` whose one
value is `1`, asks for the prompts a person typed as well. The search is memory's (the
entry point of `moxi.sessions.typed`, when memory is installed), asked through
`moxi_sessions.typedfind`: one ask per text at a time, shared by the requests that want
it, which wait 0.5 s at most and get the answer kept for the same text when theirs is
late. The text asked is `find` without the blanks at its ends, in the case it was typed;
`/api/list` without `find` asks the empty text, for `finds_typed`, and `/api/more` and
`/api/folders` without `find` ask nothing. A `find` refused for its length is refused
before anything is asked. Every other filter works on a prompt match as on any session,
and so do the counts. Without `typed=1` none of the three carries a key named here for
it, and nothing is asked. Where memory isn't installed, or can't search
now, a read with `typed=1` finds no prompt.

*A row* (`LIST_ROW`): `harness`, `session`, `path`, `held_in` (the kind of root that holds
it, `source.HELD_IN`), `is_cloud` (true for a stored copy of a cloud Claude Code session,
held in the cloud store), `link` (such a copy's claude.ai/code link; null on every other
row and for a copy the cloud list doesn't name), `gaps` (the turns such a copy misses, each
`{since, until, found_at}`), `changed` (the last change, null for
an OpenCode row without one; for a stored copy its newest line's time), `size` (bytes, null for OpenCode), `subagents` (how many;
null where the session's subagents folder could not be listed),
`folder`, `started`, `by_program` (true where the record says a program started the
session, false where it says a person did, null where it says neither: every Codex and
OpenCode session, and a Claude Code session whose head was not read), `name` (one typed for the session in the harness, else null),
`model`, `activity` (`{at, who, text}`: the newest thing said in the last turn, whoever
said it, `who` being `you`, `agent` or null, `text` cut at 300 bytes; or null), `prompt`
(`{at, text, truncated}`: the newest message of the whole session that its record marks
as typed by a person, `text` cut at `TEXT_MAX` bytes; null where the session holds no
such message, and for every Codex and OpenCode session, whose records carry no mark
sessions reads; a reply, an injected message or one with no mark is never in it),
`recent` (true for a
session not started by a program that changed within the setting `list.recent_s` of
`now`) and `project` (the key of the project that holds the row's folder, as
`/api/projects` folds it, from one `for_paths` call per answer; null where the folder
was not read or no project holds it, and on every row when projects is not installed,
offers no interface 2 or can't answer, which does not refuse the read). With `typed=1`, a
row of `/api/list` and `/api/more` also carries `typed`: `{at, text}`, the time of the
session's newest prompt that holds the words of `find` and about 160 characters of it
around the first word found, as plain text (runs of blanks read as one space, `…` at an
end that was cut); null when no prompt of the session matched.

*`/api/list`*: `now` (the time the answer was cut at), `today` (the server's local date,
`YYYY-MM-DD`), `home` (the home folder of the account the page server runs as, so the
page can word a folder under it with `~`; null when the account has none), `all` (the sessions before the filters) and `total` (after them), both of
both kinds; `unreadable` (compressed Codex rollouts left out, null when Codex's root was
not listed); `roots` (`{harness, root, reason, parts}` per harness whose root was not
read whole, below); `harnesses` (`{harness, count}` for each harness whose root was
listed, under every filter but `harness`); and `groups`, in order. With `typed=1` it also
answers `finds_typed`, true when the search of the typed prompts that returned last
answered (false until one has, and while memory can't search), and `typed_late`, true when
this read's answer didn't come in time and none was kept for its text.

An item of `roots` is one of two. For a root that could not be listed, `reason` says why
and `parts` is null; `root` is null when the config naming it could not be read. For a
root that was listed but holds folders or files that could not be, `reason` is null and
`parts` is how many: their sessions are in no count, so `all`, `total` and that harness's
count are short by them, and the item is how the answer says its counts are not of every
session.

A harness that is not on the machine is told apart from one that could not be read. A
harness whose root is its default one (no key of sessions' config names it) and does not
exist is in neither `roots` nor `harnesses`. A root the config names that does not exist,
and any root that exists and cannot be listed, is in `roots` with the reason, and that
harness has no item in `harnesses`: no count is given for what was not read. With no
harness on the machine and nothing failing, `all` is 0 and `roots` is empty.

The groups, without `find`:

* `{key: "recent", count, rows, before}`: the sessions with `recent` true, the first 30 as
  rows. Always there, with `count` 0 when it is empty. These are sessions started in a
  terminal: one a program started is in its day, however lately it changed.
* `{key: "YYYY-MM-DD", count, rows, before, program: {count}}` for each of the newest
  seven local calendar days that hold a session not in `recent`: `count` and `rows` (the
  first 8) are the sessions started in a terminal, `program.count` the ones a program
  started. A session whose record does not say how it started is listed with the ones
  started in a terminal.
* `{key: "earlier", count, oldest, before}`, only when a session is left: `count` of both
  kinds, `oldest` the oldest change among them (null when none has a change time), no
  rows.

With `find`, the one group is `{key: "found", count, rows, before}`: the matches of both
kinds, the first 30 as rows. With `typed=1` too, there are two groups, in this order:
`found`, the sessions whose id, folder or name matches, then `{key: "typed", count, rows,
before}`, those that matched by a prompt alone, each newest change first, the first 30
as rows; a session stands in one of them only, and `typed` is there with `count` 0 too. A `before` is the place to ask `/api/more` from, null when
the rows hold the whole group; `earlier`'s is where its first day starts. `total` is the
sum of every `count` and every `program.count`.

*`/api/more`* takes `group` (`recent`, `found`, `typed` with `typed=1` and `find`, a day's
key, `undated` or `earlier`),
`kind` (`main`, the default, or `program`, which only a day has), `before` (a place an
answer gave; left out, the group's start), `now`, and the filters. `now` is the `now` of
the list answer the page is paging from, so the groups are cut where that list cut them;
left out, the server's clock is used. It answers one of:

* `recent`, a day, `found`, `typed`: `{group, kind, rows, before}`, the next 30 rows;
  `kind` is `main` for the sessions started in a terminal, `program` for the ones a
  program started, and null for `found` and `typed`, whose rows are of both.
* `earlier`: `{groups, before, left}`: the next older days, as many as hold 30 sessions
  between them, each in the list's day shape; `left` is how many sessions remain after
  them. Sessions with no change time come last, as the day `undated`.

With `typed=1` it also answers `typed_late`, as the list's, so a page can tell a late
answer from an empty one.

A session that does not change between two calls is answered once and never skipped; one
that changes moves to the front and is in the next `/api/list`.

*`/api/session`* takes `harness` and `session` and answers the row's keys plus `reply`
(`{at, text, truncated}`: the model's newest message when no user message of any kind
follows it, `text` cut at `TEXT_MAX` bytes; else null), `subagents` (the 8 that changed
last, newest first, each `{description, agent_type, started, last_at, last}`, `last`
being its newest message cut at 300 bytes; null when they could not be listed), `more`
(how many were not listed; null with `subagents`, and when some of them could not be
listed), `resume` (`{command, folder}`: the harness's command for picking the session
up again and the folder to run it in, null where it runs anywhere; `resume` itself is
null for a harness with no command, and for one whose command must be run in the
session's folder when that folder was not read), `prompts` (how many messages of the
whole session have `writer` `person`, as a window's rows give it; null wherever the
row's `prompt` is not read, so for every Codex and OpenCode session and a session a
program started), `start_hooks` (the opening `hook` records, in Codex's first turn
through its first model response, oldest first, each `{time, event, label, outcome, text, text_bytes, truncated,
unknown}` as a window's hook row; `text` is marked `redact` and cut at `TEXT_MAX`; null
for OpenCode, whose record does not mark hook results, and when the session record could
not be read), and `today` and `home`, as the list's. The count and the start hooks are
kept with the length of the session record they were read to, so a read of an unchanged
record reads none of it again, and a grown one is read on from that length. It says nothing of whether the session
is working. An id that is not a main session's (a subagent's, a spawned Codex thread's,
an unknown one) is refused.

*`/api/folders`*: `folders` (`{folder, count, changed}`, newest change first, at most 200,
`count` of both kinds) and `more`, how many folders were left off; `projects`
(`{key, count, changed}` for every project that holds one of those folders, as
`/api/projects` folds them, `count` and `changed` over its folders, newest change first)
and `projects_detail`. `projects` is null when projects is not installed or offers no
interface 2, and when it can't answer; `projects_detail` is then the sentence
`/api/projects` gives for `off` or for `error`, else null. Neither refuses the read. With
`typed=1` and `find`, the folders and the projects count the prompt matches in, from one
ask for both, and the answer carries `typed_late`, as the list's.

*`/api/projects`* takes nothing and answers `now`, `today` and `home` as the list does,
`recently_s` (the setting `list.recent_s` it was cut with), `state` and `detail`,
`projects`, `folders` and `more`. `state` is `up`; `off` when projects is not installed or
is older than its read API's interface 2, the one with `for_paths`; or `error` when
projects' store can't be read, or when a session can't be read, since it would be in no
count: a harness's root (as a list's `roots` names one with a `reason`) can't be listed,
a folder or a file under a root that may hold a session can't be listed, or a session's
first lines can't be read. A session's subagents folder that can't be listed holds no
session and is no error, nor is a harness that is not on the machine, which has no
sessions. `detail` is a fixed sentence for `off` and `error` that names no file, else
null; with either, the three lists are empty and `more` is 0. The folding is projects'
own: one `for_paths` call over the distinct folders the sessions ran in says which
project holds each. A session is named by a claim,
`<harness>/<session id>`, the id being the one the harness writes (a Codex thread id).

* `projects`: `{key, at, all, week, recent}` for each project that holds a session, by
  key: `at` the newest change among its sessions, `all` how many it holds, `week` the
  claims of those changed in the last seven days and `recent` of those changed within
  `recently_s`, newest first. A session a program started counts in `at` and `all`, and
  is in neither `week` nor `recent`, as it is never in the list's `recent`.
* `folders`: `{folder, at, week}` for each folder that no project holds and where a
  session not started by a program changed in the last seven days, `week` how many
  such sessions, `at` as a project's; newest `at` first, at most 20, `more` how many
  were left off.

It reads the head of every session not read yet, once for the server's life, as
`/api/folders` does.

*`/api/names`* takes nothing and answers `now` and `names`: `{claim, name}` for each of
the 100 Claude Code sessions in their live root that changed most recently and has a name
typed in Claude Code, newest first (`lists.named_sessions`), the name read as a list's
row reads it. It reads the head and the last turn of each of those sessions, and keeps
the name while the file stands. Nothing is refused: a session that cannot be read has no
name.

A filter, group, kind or `before` that is not one, and a config that cannot be read, are
refused with the reason. Text a person or model wrote (a row's `typed.text` included), a
typed name, a subagent's description and a root's reason are marked `redact`; folders, paths, roots and `home` are
marked `path`; a claim and a project's key are ids, and carry no mark.

The page's assets are what the repository's web build writes from `packages/sessions/web/`
into this package's `web/`: `page.js`, the page, and `window.js`, the block other pages
may place.

The browser UI shell starts the page server on the first request for sessions' page, and
loopback stops it when it has been idle. Only that server and loopback's export command
import this module, each in a process of its own: nothing in sessions' announcement, API
or CLI does. sessions' distribution doesn't require ui, which comes with the `ui` extra, so
this module reaches loopback, ui's page-server base, only through `moxi.modules.load("ui",
...)` and raises `ImportError` when that fails.
"""

from __future__ import annotations

from moxi import modules

from .lists import MAIN, PROGRAM
from .shells import SHELLS_MAX
from .shape import HARNESSES
from .uploads import MAX_MEMBERS, MAX_NAME_CHARS
from .view import AROUND_MAX, MOMENT_KINDS
from .view import TEXT_MAX  # the most of one message's text an answer carries, in bytes

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"sessions' page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: The longest session id, agent id or `before` a request takes.
ID_MAX = 256
#: The most turns one answer holds, and how many it holds unless asked.
TURNS_MAX = 50
TURNS_DEFAULT = 5
#: The longest `since`, `until` or `now`, `find`, `folder`, group key and list place a
#: request takes. A place is a change time, a harness and a session id.
SECONDS_MAX = 32
FIND_MAX = 256
WORK_DIR_MAX = 4096
GROUP_MAX = 32
PLACE_MAX = ID_MAX + 64
#: The value of `archived` that requests older sessions.
ARCHIVED_ASKED = "1"
#: The one value of the query key `typed`.
TYPED_ASKED = "1"
#: `with_state`'s one value: the window answers a transcript it can't show with its state.
WITH_STATE_ASKED = "1"

_TEXT = lb.Out("string")
_MAYBE = lb.Out("string", nullable=True)
_PATH = lb.Out("string", mark="path")
_MAYBE_PATH = lb.Out("string", mark="path", nullable=True)
#: Content: what a session's user or model wrote, or a sentence that can name a path.
_SAYS = lb.Out("string", mark="redact")
_MAYBE_SAYS = lb.Out("string", mark="redact", nullable=True)
_INT = lb.Out("int")
_MAYBE_INT = lb.Out("int", nullable=True)
_MAYBE_FLOAT = lb.Out("float", nullable=True)
_BOOL = lb.Out("bool")
_MAYBE_BOOL = lb.Out("bool", nullable=True)
_WORDS = lb.Out("list", items=_TEXT)

#: Where a record came from: `line` and `offset` in a file, `table` and `id` in
#: OpenCode's database. `line` is null in a window, which reads a file backward and does
#: not count its lines.
AT = lb.Out("table", items={"line": _MAYBE_INT, "offset": _INT, "table": _TEXT,
                            "id": _TEXT})

#: One window of a limits reading.
LIMIT_WINDOW = lb.Out("table", items={
    "name": _TEXT,
    "used_percent": _MAYBE_FLOAT,
    "window_minutes": _MAYBE_INT,
    "resets_at": _MAYBE_FLOAT,
    "unknown": _WORDS,
})

#: One record of a window. Every row has `kind`, `raw_kind`, `at`, `writer` and `unknown`;
#: the other keys are those of its kind, and a key the record has no value for is absent.
#:
#: * every kind: `time` (epoch seconds), `turn_id`, `agent_id`, and `writer`, who the
#:   harness says wrote a message or a tool call (`moxi_sessions.writer`: `person`,
#:   `model`, `peer`, `coordinator`, `unknown`, `channel`, `hook`, `task`, `harness` or
#:   `summary`), null for a record that is neither.
#: * `message`: `role`, `text` (cut at `TEXT_MAX` bytes), `text_bytes` (the whole text's
#:   size), `truncated`, `reasoning`, `flags` (the names of the harness's own flags that
#:   are true, such as `isMeta`), `model`, `synthetic`.
#: * `tool_call`: `call_id`, `name`, `summary`, `server`.
#: * `tool_result`: `call_id`, `is_error`, `size_bytes`.
#: * `marker`: `marker`, and its fields: `trigger` and `pre_tokens` (compaction),
#:   `duration_ms` (turn_end), `title` and `title_source` (title), `model`, `provider` and
#:   `service_tier` (settings), `parent` (fork: the parent session's id).
#: * `request`: `request_id`, `model`, `response_model`, `provider`, `service_tier`, the
#:   token counts, `cost_usd`, `context_window`, `sidechain`, `synthetic`, `final`.
#: * `limits`: `limit_id`, `limit_name`, `plan_type`, `windows`.
#: * `hook`: `event` (the hook event), `label` (the harness's name for
#:   the hook run: the event, the event and its matcher such as `PostToolUse:Bash`, or a
#:   plugin's label; null where it wrote none), `outcome` (`added` or `refused`), `text`
#:   (what the hook added, or the refusal; cut at `TEXT_MAX` bytes), `text_bytes`,
#:   `truncated`.
#: * `malformed`: `why`, `unterminated`.
#: * `other`: `recognised`.
RECORD = lb.Out("table", items={
    "kind": _TEXT,
    "raw_kind": _TEXT,
    "at": AT,
    "time": _MAYBE_FLOAT,
    "turn_id": _MAYBE,
    "agent_id": _MAYBE,
    "writer": _MAYBE,
    # message
    "role": _MAYBE,
    "text": _SAYS,
    "text_bytes": _INT,
    "truncated": _BOOL,
    "reasoning": _BOOL,
    "flags": _WORDS,
    "synthetic": _MAYBE_BOOL,
    # tool_call and tool_result
    "call_id": _MAYBE,
    "name": _MAYBE,
    "summary": _SAYS,
    "server": _MAYBE,
    "is_error": _MAYBE_BOOL,
    "size_bytes": _INT,
    # marker
    "marker": _TEXT,
    "trigger": _MAYBE,
    "pre_tokens": _MAYBE_INT,
    "duration_ms": _MAYBE_INT,
    "title": _MAYBE_SAYS,
    "title_source": _MAYBE,
    "parent": _MAYBE,
    # request (and a marker's settings, and a user message's model)
    "request_id": _TEXT,
    "model": _MAYBE,
    "response_model": _MAYBE,
    "provider": _MAYBE,
    "service_tier": _MAYBE,
    "input_tokens": _MAYBE_INT,
    "cache_read_input_tokens": _MAYBE_INT,
    "cache_creation_input_tokens": _MAYBE_INT,
    "output_tokens": _MAYBE_INT,
    "reasoning_output_tokens": _MAYBE_INT,
    "cost_usd": _MAYBE_FLOAT,
    "context_window": _MAYBE_INT,
    "sidechain": _MAYBE_BOOL,
    "final": _BOOL,
    # limits
    "limit_id": _MAYBE,
    "limit_name": _MAYBE,
    "plan_type": _MAYBE,
    "windows": lb.Out("list", items=LIMIT_WINDOW),
    # hook
    "event": _MAYBE,
    "label": _MAYBE,
    "outcome": _TEXT,
    # malformed and other
    "why": _TEXT,
    "unterminated": _BOOL,
    "recognised": _BOOL,
    "unknown": _WORDS,
})

#: The session facts the read found beside its records. `title` is the header's, else the
#: newest title the window's records set.
HEADER = lb.Out("table", items={
    "cwd": _MAYBE_PATH,
    "title": _MAYBE_SAYS,
    "version": _MAYBE,
    "parent": _MAYBE,
    "entrypoint": _MAYBE,
    "unknown": _WORDS,
})

#: `/api/window`: the session as asked (`agent` null for a main session), the source read
#: (`path`), the header, `last_activity` (the newest record time in the window, null when
#: none is known), the turns asked for, `has_earlier` with `before` (the position to send
#: back for the turns before these, null when there are none), `ended` (how the backward
#: read ended: `start`, `limit` or null), what a stored cloud copy lacks, in words
#: (`lacks`, empty for any other session), and the records, oldest first.
#:
#: Asked with `at`, the records are those around the moment, counted as records: `here`
#: is the place in `records` of the one nearest it, `has_earlier` and `has_later` say
#: whether the session has more on that side, and `turns`, `before` and `ended` are left
#: out. A session with no record time answers as without `at`.
#:
#: Asked with `with_state=1`, the answer carries `state`: `shown` with the records, or,
#: with only the session as asked, its `line` and no records, `missing` (no folder sessions
#: reads has the session, or its listing has no such subagent), `offline` (a folder that
#: has it, or may have it, doesn't answer, or the lookup is slow) or `unreadable` (it is
#: there and can't be read). Without it each of those is a 422, its text the line.
WINDOW = {
    "archive_root": _PATH,
    "shape": _INT,
    "harness_names": lb.Out("table", items={name: _TEXT for name in HARNESSES}),
    "harness": _TEXT,
    "session": _TEXT,
    "agent": _MAYBE,
    "path": _PATH,
    "header": HEADER,
    "last_activity": _MAYBE_FLOAT,
    "turns": _INT,
    "has_earlier": _BOOL,
    "has_later": _BOOL,
    "here": _INT,
    "before": _MAYBE,
    "ended": _MAYBE,
    "lacks": _WORDS,
    "records": lb.Out("list", items=RECORD),
    "state": _TEXT,
    "line": lb.Out("string", mark="scrub"),
}

#: One subagent. `session` and `agent` are what to ask `/api/window` for (and the
#: `window` block's attributes), and `route` the page's route for it:
#: `claude/<session>/<agent>` for a Claude Code subagent, `<harness>/<its own id>` for an
#: OpenCode child session or a Codex subagent thread. A label the harness did not say is
#: absent and named in `unknown`. `started` is the time the subagent's record starts
#: at, `last_at` the time of the newest record of its last turn, each null where it was
#: not read. `ended` is `{at, status}`, where the harness says the subagent stopped, else
#: null: for Claude Code the newest task notification naming its starting call, or its
#: agent id as the task id, whichever line carries it (null when it says the agent stopped
#: with background work of its own still running, or its status is `running`), a stop
#: of it (status `killed`), null again once a message resumes the agent until a newer
#: notification or stop, or, with none, the call's tool result, never a background
#: launch's acknowledgement; where that leaves it running and no resume came last, its
#: sidecar's `finished` ends it at `last_at` with a null status; for
#: Codex the parent rollout's newest spawn item naming the child, when it is `completed`
#: or `interrupted`; OpenCode records no end. Each is read for every subagent, kept per
#: file, and a spawning transcript that grew is read on from where it was read to.
SUBAGENT = lb.Out("table", items={
    "agent_id": _TEXT,
    "session": _TEXT,
    "agent": _MAYBE,
    "route": _TEXT,
    "path": _PATH,
    "size": _MAYBE_INT,
    "agent_type": _MAYBE,
    "description": _MAYBE_SAYS,
    "tool_use_id": _MAYBE,
    "spawn_depth": _MAYBE_INT,
    "parent_agent_id": _MAYBE,
    "workflow_id": _MAYBE,
    "started": _MAYBE_FLOAT,
    "last_at": _MAYBE_FLOAT,
    "ended": lb.Out("table", nullable=True,
                    items={"at": _MAYBE_FLOAT, "status": _MAYBE}),
    "unknown": _WORDS,
})

#: A part of the place that could not be read while the rest was: a directory, or a
#: Codex child thread named but not found (its thread id in place of a path).
UNREADABLE_PART = lb.Out("table", items={"where": _PATH, "reason": _SAYS})

#: `/api/subagents`: the listing's `state` (`listed`, `none`, `unreadable` or
#: `unsupported`), its `reason` (null for `listed` and `none`), its entries and the parts
#: it could not read.
SUBAGENTS = {
    "archive_root": _PATH,
    "shape": _INT,
    "harness": _TEXT,
    "session": _TEXT,
    "state": _TEXT,
    "reason": _MAYBE_SAYS,
    "entries": lb.Out("list", items=SUBAGENT),
    "unreadable_parts": lb.Out("list", items=UNREADABLE_PART),
}

#: One background shell, from the harness's own records. Agent-written command,
#: description and output text are redacted on a marked route; a working directory is a
#: path. An absent fact is null.
SHELL = lb.Out("table", items={
    "id": _TEXT,
    "agent": _MAYBE,
    "command": _MAYBE_SAYS,
    "description": _MAYBE_SAYS,
    "cwd": _MAYBE_PATH,
    "started_at": _MAYBE_FLOAT,
    "noted_at": _MAYBE_FLOAT,
    "status": _TEXT,
    "ended_at": _MAYBE_FLOAT,
    "exit_code": _MAYBE_INT,
    "tail": _MAYBE_SAYS,
    "tail_cut": _BOOL,
    "tail_at": _MAYBE_FLOAT,
})

#: `/api/shells`: at most `SHELLS_MAX` entries, and whether every source and entry was
#: read.
SHELLS = {"archive_root": _PATH, "entries": lb.Out("list", items=SHELL),
          "complete": _BOOL}

#: `{at, who, text}`: the newest thing said in a session, or null.
SAID = lb.Out("table", nullable=True,
              items={"at": _MAYBE_FLOAT, "who": _MAYBE, "text": _SAYS})

#: `{at, text, truncated}`: one message, its text cut at `TEXT_MAX` bytes, or null.
MESSAGE = lb.Out("table", nullable=True,
                 items={"at": _MAYBE_FLOAT, "text": _SAYS, "truncated": _BOOL})

#: `{at, text}`: the time of a session's newest prompt that holds the words of `find`,
#: and about 160 characters of it around the first word found, or null.
TYPED = lb.Out("table", nullable=True, items={"at": _MAYBE_FLOAT, "text": _SAYS})

#: `{since, until, found_at}`: turns a stored cloud copy misses, as the cloud list has them.
GAP = lb.Out("table", items={"since": _MAYBE, "until": _MAYBE, "found_at": _MAYBE})

_ROW = {
    "harness": _TEXT,
    "session": _TEXT,
    "path": _PATH,
    "held_in": _TEXT,
    "is_cloud": _BOOL,
    "link": _MAYBE,
    "gaps": lb.Out("list", items=GAP),
    "changed": _MAYBE_FLOAT,
    "size": _MAYBE_INT,
    "subagents": _MAYBE_INT,
    "folder": _MAYBE_PATH,
    "started": _MAYBE_FLOAT,
    "by_program": _MAYBE_BOOL,
    "name": _MAYBE_SAYS,
    "title": _MAYBE_SAYS,
    "app": _MAYBE,
    "model": _MAYBE,
    "activity": SAID,
    "prompt": MESSAGE,
    "recent": _BOOL,
    "project": _MAYBE,
}

#: One session of a list (see the module's "A row"); `typed` only with `typed=1`.
LIST_ROW = lb.Out("table", items={**_ROW, "typed": TYPED})
_ROWS = lb.Out("list", items=LIST_ROW)

#: The indexed older sessions for one request. Folder progress belongs to the local index;
#: a folder's `count` is the main sessions of both kinds it gives under the request's filters.
ARCHIVED = {
    "count": _INT,
    "oldest": _MAYBE_FLOAT,
    "rows": lb.Out("list", items=lb.Out("table", items={
        **_ROW, "not_downloaded": _BOOL, "typed": TYPED,
    })),
    "before": _MAYBE,
    "compressed": _INT,
    "program": lb.Out("table", items={"count": _INT}),
    "folders": lb.Out("list", items=lb.Out("table", items={
        "root": _PATH, "harness": _TEXT, "state": _TEXT, "reason": _MAYBE_SAYS,
        "read": _INT, "at": _MAYBE_FLOAT, "unreadable": _INT, "count": _INT,
    })),
    "typed_late": _BOOL,
}

#: One group of a list. Every group has `key`, `count` and `before`; `recent`, a day,
#: `found` and `typed` have `rows`; a day has `program`; `earlier` has `oldest`.
GROUP = lb.Out("table", items={
    "key": _TEXT,
    "count": _INT,
    "rows": _ROWS,
    "before": _MAYBE,
    "program": lb.Out("table", items={"count": _INT}),
    "oldest": _MAYBE_FLOAT,
})
_GROUPS = lb.Out("list", items=GROUP)

#: `/api/list` (see the module); `finds_typed` and `typed_late` only with `typed=1`.
LIST = {
    "shape": _INT,
    "harness_names": lb.Out("table", items={name: _TEXT for name in HARNESSES}),
    "now": lb.Out("float"),
    "today": _TEXT,
    "home": _MAYBE_PATH,
    "all": _INT,
    "total": _INT,
    "unreadable": _MAYBE_INT,
    "roots": lb.Out("list", items=lb.Out("table", items={
        "harness": _TEXT, "root": _MAYBE_PATH, "reason": _MAYBE_SAYS,
        "parts": _MAYBE_INT})),
    "harnesses": lb.Out("list", items=lb.Out("table", items={
        "harness": _TEXT, "count": _INT})),
    "finds_typed": _BOOL,
    "typed_late": _BOOL,
    "groups": _GROUPS,
}

#: `/api/more`: `group`, `kind`, `rows` and `before` for `recent`, a day, `found` and
#: `typed`; `groups`, `before` and `left` for `earlier`; `typed_late` only with `typed=1`.
MORE = {
    "shape": _INT,
    "group": _TEXT,
    "kind": _MAYBE,
    "rows": _ROWS,
    "groups": _GROUPS,
    "before": _MAYBE,
    "left": _INT,
    "typed_late": _BOOL,
}

#: One subagent of an opened session.
SESSION_SUBAGENT = lb.Out("table", items={
    "description": _MAYBE_SAYS,
    "agent_type": _MAYBE,
    "started": _MAYBE_FLOAT,
    "last_at": _MAYBE_FLOAT,
    "last": _MAYBE_SAYS,
})

#: A hook record before an opened session's first turn, as a window's hook row has it.
START_HOOK = lb.Out("table", items={
    "time": _MAYBE_FLOAT,
    "event": _MAYBE,
    "label": _MAYBE,
    "outcome": _TEXT,
    "text": _SAYS,
    "text_bytes": _INT,
    "truncated": _BOOL,
    "unknown": _WORDS,
})

#: `/api/session`: a row, and what an opened session shows under it.
SESSION = {
    "archive_root": _PATH,
    "shape": _INT,
    **_ROW,
    "prompts": _MAYBE_INT,
    "start_hooks": lb.Out("list", items=START_HOOK, nullable=True),
    "reply": MESSAGE,
    "subagents": lb.Out("list", items=SESSION_SUBAGENT, nullable=True),
    "more": _MAYBE_INT,
    "resume": lb.Out("table", nullable=True,
                     items={"command": _TEXT, "folder": _MAYBE_PATH}),
    "today": _TEXT,
    "home": _MAYBE_PATH,
}

#: `/api/folders`; `typed_late` only with `typed=1`.
WORK_DIRS = {
    "shape": _INT,
    "folders": lb.Out("list", items=lb.Out("table", items={
        "folder": _PATH, "count": _INT, "changed": _MAYBE_FLOAT})),
    "more": _INT,
    "projects": lb.Out("list", nullable=True, items=lb.Out("table", items={
        "key": _TEXT, "count": _INT, "changed": _MAYBE_FLOAT})),
    "projects_detail": _MAYBE,
    "typed_late": _BOOL,
}

#: `/api/projects` (see the module).
PROJECT_FACTS = {
    "shape": _INT,
    "now": lb.Out("float"),
    "today": _TEXT,
    "home": _MAYBE_PATH,
    "recently_s": _INT,
    "state": _TEXT,
    "detail": _MAYBE,
    "projects": lb.Out("list", items=lb.Out("table", items={
        "key": _TEXT, "at": _MAYBE_FLOAT, "all": _INT, "week": _WORDS,
        "recent": _WORDS})),
    "folders": lb.Out("list", items=lb.Out("table", items={
        "folder": _PATH, "at": _MAYBE_FLOAT, "week": _INT})),
    "more": _INT,
}

#: `/api/names`: by claim, the name typed for each of the newest Claude Code sessions that
#: has one (`lists.named_sessions`).
NAMES = {
    "shape": _INT,
    "now": lb.Out("float"),
    "names": lb.Out("list", items=lb.Out("table", items={"claim": _TEXT, "name": _SAYS})),
}

_HARNESS = lb.Field("enum", values=HARNESSES)
_ID = lb.Field("string", max=ID_MAX)
_MAYBE_ID = lb.Field("string", required=False, max=ID_MAX)

_ARCHIVE_QUERY = lb.Field("enum", required=False, values=(ARCHIVED_ASKED,))

WINDOW_QUERY = {
    "archived": _ARCHIVE_QUERY,
    "harness": _HARNESS,
    "session": _ID,
    "agent": _MAYBE_ID,
    "turns": lb.Field("int", required=False, max=TURNS_MAX),
    "before": _MAYBE_ID,
    "at": lb.Field("string", required=False, max=SECONDS_MAX),
    "kind": lb.Field("enum", required=False, values=MOMENT_KINDS),
    "earlier": lb.Field("int", required=False, max=AROUND_MAX),
    "later": lb.Field("int", required=False, max=AROUND_MAX),
    "with_state": lb.Field("enum", required=False, values=(WITH_STATE_ASKED,)),
}
SUBAGENTS_QUERY = {"archived": _ARCHIVE_QUERY, "harness": _HARNESS, "session": _ID}

#: A time in a query: epoch seconds, written as a number. A query has no float, so it is
#: a string the handler reads.
_SECONDS = lb.Field("string", required=False, max=SECONDS_MAX)
#: The list's filters but `folder`, and `typed`, which asks for the prompt matches.
_FILTERS = {
    "harness": lb.Field("enum", required=False, values=HARNESSES),
    "since": _SECONDS,
    "until": _SECONDS,
    "find": lb.Field("string", required=False, max=FIND_MAX),
    "project": lb.Field("string", required=False, max=ID_MAX),
    "typed": lb.Field("enum", required=False, values=(TYPED_ASKED,)),
}
LIST_QUERY = {**_FILTERS, "folder": lb.Field("string", required=False, max=WORK_DIR_MAX)}
ARCHIVED_QUERY = {
    **LIST_QUERY,
    "archived": lb.Field("enum", values=(ARCHIVED_ASKED,)),
    "before": lb.Field("string", required=False, max=PLACE_MAX),
    "kind": lb.Field("enum", required=False, values=(MAIN, PROGRAM)),
}
MORE_QUERY = {
    "group": lb.Field("string", max=GROUP_MAX),
    "kind": lb.Field("enum", required=False, values=(MAIN, PROGRAM)),
    "before": lb.Field("string", required=False, max=PLACE_MAX),
    "now": _SECONDS,
    **LIST_QUERY,
}
SESSION_QUERY = dict(SUBAGENTS_QUERY)
WORK_DIRS_QUERY = dict(_FILTERS)
SHELLS_QUERY = {**SESSION_QUERY, "since": _SECONDS, "until": _SECONDS}


def _target(name: str) -> str:
    return f"moxi_sessions.pagehandlers:{name}"


def _uploads_target(name: str) -> str:
    return f"moxi_sessions.uploadhandlers:{name}"


def _max_file_bytes() -> int:
    """`uploads.max_file_mib` in bytes, as the settings stand now; its default when they
    can't be read."""
    from moxi.config import ConfigError

    from . import settings

    try:
        mib = int(settings.current()["uploads.max_file_mib"])
    except (ConfigError, KeyError, TypeError, ValueError):
        mib = int(settings.schema().keys["uploads.max_file_mib"].default)
    return max(1, mib) * 1024 * 1024


#: The upload route's cap: `uploads.max_file_mib` when the page server started.
UPLOAD_CAP_BYTES = _max_file_bytes()

_COUNTS = lb.Out("table", items={key: _INT for key in (
    "added", "updated", "unchanged", "kept", "here", "skipped", "refused")})
#: `/api/uploads/formats`.
UPLOAD_FORMATS = {
    "shape": _INT,
    "formats": lb.Out("list", items=lb.Out("table", items={"name": _TEXT, "line": _TEXT})),
    "max_file_bytes": _INT,
}
#: `/api/uploads/open`.
UPLOAD_OPENED = {"shape": _INT, "run": _TEXT}
#: `/api/uploads/file`.
UPLOAD_SENT = {"shape": _INT, "run": _TEXT, "n": _INT, "size_bytes": _INT}
#: `/api/uploads/start`.
UPLOAD_STARTED = {"shape": _INT, "run": _TEXT, "state": _TEXT}
#: `/api/uploads/runs`: each run, oldest first. `counts` is null until it is done; a
#: file's line is by its position, with no name.
UPLOAD_RUNS = {
    "shape": _INT,
    "runs": lb.Out("list", items=lb.Out("table", items={
        "run": _TEXT, "state": _TEXT, "opened": _MAYBE_FLOAT, "at": _MAYBE_FLOAT,
        "why": _MAYBE, "counts": lb.Out("table", nullable=True, items=_COUNTS.items),
        "files": lb.Out("list", items=lb.Out("table", items={
            "n": _INT, "formats": _WORDS, "counts": _COUNTS, "members": _INT,
            "skipped": _INT, "refused": _INT, "reasons": _WORDS})),
    })),
}
_RUN = lb.Field("string", max=32)
UPLOAD_RUN_BODY = {"run": _RUN}
UPLOAD_FILE_QUERY = {"run": _RUN, "n": lb.Field("int", max=MAX_MEMBERS),
                     "name": lb.Field("string", max=MAX_NAME_CHARS)}


#: What the page server may hold before ui's doctor warns. Measured on Linux (Python
#: 3.14) with the routes served in process and the server's modules loaded: RSS 28 MB
#: before the first read. Then, in one process: a 54 MB Claude Code transcript with 20
#: subagents, a 500-turn Codex rollout and a 500-turn OpenCode session, each window read
#: at 5 and 50 turns and each subagent listing taken five times (at most 43 MB); a list,
#: a list by folder and the folders over a root of 5,000 small Claude Code sessions, 300
#: of them changed in the last seven days, and twenty of those sessions opened (47 MB);
#: every earlier day of that list paged to its end, so the last turn of each of the 5,000
#: sessions is kept (52 MB). 7 open fds throughout. The budget is about twice that, with
#: room for the listener's own sockets. A kept last turn holds at most `TEXT_MAX` bytes
#: of the session's newest typed prompt; the seeded prompts were a few bytes each, so a
#: root of long prompts holds more than this one did.
BUDGET = {"rss": "104M", "fds": 32}

PAGE = lb.Page(
    assets="web",
    budget=BUDGET,
    routes=(
        lb.Route("/api/archived", "read", _target("archived_listing"), query=ARCHIVED_QUERY,
                 returns=ARCHIVED),
        lb.Route("/api/phone", "read", _target("phone"), returns={"shape": _INT},
                 gateway=True),
        lb.Route("/api/window", "read", _target("window_route"), query=WINDOW_QUERY,
                 returns=WINDOW),
        lb.Route("/api/subagents", "read", _target("subagents_route"), query=SUBAGENTS_QUERY,
                 returns=SUBAGENTS),
        lb.Route("/api/list", "read", _target("listing"), query=LIST_QUERY,
                 returns=LIST),
        lb.Route("/api/more", "read", _target("more"), query=MORE_QUERY, returns=MORE),
        lb.Route("/api/session", "read", _target("session_route"), query=SESSION_QUERY,
                 returns=SESSION),
        lb.Route("/api/folders", "read", _target("work_dirs"), query=WORK_DIRS_QUERY,
                 returns=WORK_DIRS),
        lb.Route("/api/projects", "read", _target("projects"), returns=PROJECT_FACTS),
        lb.Route("/api/names", "read", _target("names"), returns=NAMES),
        lb.Route("/api/shells", "read", _target("shells_route"), query=SHELLS_QUERY,
                 returns=SHELLS),
        lb.Route("/api/uploads/formats", "read", _uploads_target("formats"),
                 returns=UPLOAD_FORMATS),
        lb.Route("/api/uploads/open", "act", _uploads_target("open_run"),
                 returns=UPLOAD_OPENED),
        lb.Route("/api/uploads/file", "upload", _uploads_target("add_file"),
                 query=UPLOAD_FILE_QUERY, returns=UPLOAD_SENT,
                 upload_cap_bytes=UPLOAD_CAP_BYTES, upload_dir="incoming"),
        lb.Route("/api/uploads/start", "act", _uploads_target("start_run"),
                 body=UPLOAD_RUN_BODY, returns=UPLOAD_STARTED),
        lb.Route("/api/uploads/runs", "read", _uploads_target("runs"),
                 returns=UPLOAD_RUNS),
    ),
)

__all__ = ["AT", "BUDGET", "FIND_MAX", "WORK_DIRS", "WORK_DIRS_QUERY", "WORK_DIR_MAX", "GROUP",
           "GROUP_MAX", "HEADER", "ID_MAX", "LIMIT_WINDOW", "LIST", "LIST_QUERY",
           "LIST_ROW", "MESSAGE", "MORE", "MORE_QUERY", "NAMES", "PAGE", "PLACE_MAX",
           "PROJECT_FACTS", "RECORD",
           "SAID", "SECONDS_MAX", "SESSION", "SESSION_QUERY", "SESSION_SUBAGENT", "SHELL",
           "SHELLS", "SHELLS_MAX", "SHELLS_QUERY", "START_HOOK",
           "SUBAGENT", "SUBAGENTS", "SUBAGENTS_QUERY", "TEXT_MAX", "TURNS_DEFAULT",
           "TURNS_MAX",
           "TYPED",
           "TYPED_ASKED",
           "UNREADABLE_PART",
           "UPLOAD_CAP_BYTES", "UPLOAD_FILE_QUERY", "UPLOAD_FORMATS", "UPLOAD_OPENED",
           "UPLOAD_RUNS", "UPLOAD_RUN_BODY", "UPLOAD_SENT", "UPLOAD_STARTED",
           "WINDOW", "WINDOW_QUERY"]

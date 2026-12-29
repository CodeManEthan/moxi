"""The listener group: modules registered with turns for session events, and the start list.

A module registers by declaring an entry point in the group `moxi.turns.listeners`,
named by the module, whose target is a stdlib-only module holding `LISTENERS`:

    [project.entry-points."moxi.turns.listeners"]
    comms = "moxi_comms.listeners"

    # moxi_comms/listeners.py
    LISTENERS = (
        (("start", "prompt"), "moxi_comms.context:answer"),
    )

Each row is `(events, target)` or `(events, target, options)`: the events it wants, a
function, `"package.module:function"`, called with one `SessionEvent`, and a table of
named options. The events:

- `start` adds start context, at each session start, resume, clear and compaction. It is
  asked for every installed module, on the start list (below) or not, unless the row
  carries the option `listed_only`, and returns text, a `results.KeptText` the start
  keeps whole, a `results.Line` for the module's line in the block of package lines
  (below), a list of them, or None.
  A Claude Code fork's start (source `fork`, `FORK_SOURCE`) asks no start entry at all:
  the fork carries its parent's conversation, start context included. Its `ready` rows
  are still told.
- `ready` is the same moment, observe only: every row naming it is called, on the list or
  not, and its answer is ignored. A module that only wants to know a session started
  needs no place on the list.
- `load`: a Claude Code endpoint learned its session's id for the first time, once per
  endpoint process. That is normally the runner's `session` line at the endpoint's own
  start, so a module hears of an endpoint that replaced another before the session's
  next start, resume, clear or compaction. When that line carries no id, `load` comes
  just before the first `ready`. Observe only, like `ready`.
- `prompt` adds context at each prompt: the texts, joined in module-name order. A row
  that fires a child answers `results.Fired` in place of text (or a list holding text
  and `Fired`s): turns registers its invocation and holds the prompt as it asks.
- `stop` is each main-loop Stop, after a reporting child's check and before the session's
  stop handler. A text answer holds the Stop once with that text as its reason. On the
  second try (`stop_hook_active`) turns still tells the rows but ignores their answers,
  so a listener cannot loop the Stop; the stop handler is asked as at any Stop.
- `turn` (a main-loop turn ended) and `gone` (the endpoint is ending); answers ignored.
- `after-tool`: a tool call ran; the text answer is added to what the model reads after
  it. A row whose `tools` option names the call's tool also gets the call's input and
  the tool's result (below).
- `usage`: a usage reading from the harness, as given; answers ignored.
- `codex_limits`: a Codex rate-limits reading, as given; answers ignored.
- `interaction`: an ACP session's permission prompt or question, its record on the event
  as `interaction`; answers ignored. It is told once policy has judged the request and
  left it open, so an open record (`closed_at` None) is one that waits for an answer, and
  again when any request closes. A request policy answers is told closed only, and so is
  one answered or withdrawn before policy is done.
- `invocation`: an invocation of the session (a child it fired) ended, with the id, the
  child, the end and its reason; answers ignored.

The name `tool` is kept for a later turns: a registration naming it is refused whole, so
no module ships one early.

The options, each but `tools` and `listed_only` naming a function
`"package.module:function"`:

- `floor`: called with a `SessionEvent`, it returns a token count below which the main
  loop's events skip the row (an `after-tool` row's).
- `wait_ms`: called once at the session's start with the session's environment, it
  returns the row's own bound on `prompt` for that session, in milliseconds, or None for
  none. The session's prompt bound is the longest of `listen.wait_ms` and these
  (`prompt_wait_ms`); a function that raises or returns something other than a whole
  number of at least 0 adds nothing, logged.
- `recent_turns`: called with the session's environment, it returns how many of the
  session's recent turns the row wants on each prompt's event (0 for none); turns reads
  them live from the harness and puts them on the event as `recent_turns`.
- `reply_text`: on an `after-tool` or `turn` row, called with the session's environment,
  it returns true when the row wants the main loop's visible assistant text in the
  current turn so far on main-loop `after-tool` and `turn` events; turns reads it live
  from the harness and puts it on the event as `reply_text` for the rows that asked. On
  a row naming neither `after-tool` nor `turn`, `reply_text` is ignored and named in the
  doctor.
- `tools`: on an `after-tool` row, tool names (a list of strings, or one string). For a
  call of a named tool on Claude Code, the row's event carries the call's input as
  `tool_input` and the tool's result as `tool_response`, the result as the harness held
  it before Claude Code made the model's preview of it. A call whose input and result
  would not fit the 4 MiB the runner's leg and `moxi.ipc` carry in a message is still
  asked about, with neither, and `tool_io_dropped` true; turns logs that once per row per
  endpoint and counts it for the doctor (`AfterTool.dropped`). Every other row, and every
  call of a tool no row names, gets the event without them, and the harness forwards
  neither for such a call. Codex and OpenCode forward neither for any call. A name
  holding `"`, `$`, a backquote, `%`, `!`, a backslash or a control character refuses the
  row: Claude Code's hook command can't carry it. On a row
  that does not name `after-tool`, `tools` is ignored and named in the doctor.
- `listed_only`: on a `start` row, a bool. turns asks a row that sets it true only while
  the row's module is on the start list; a row without it is asked at every start. A
  value that is not a bool refuses the row. On a row that does not name `start`,
  `listed_only` is ignored and named in the doctor.

An option this turns doesn't know is ignored and named in the doctor. A row grows
only by optional trailing items; this turns reads a longer row as its first three items
and says so in the doctor.

The start list is turns' config key `start.order`: module names, file paths and run
entries, in order. A module entry adds the answers of its `start` rows, joined in the order
its `LISTENERS` declares them; a module that is not installed, or has no `start` row, is
skipped. A module with a `start` row that the list does not name is asked too: its rows
without `listed_only` answer after the list's entries, the modules in name order. A file
or a run entry is on only while the list names it. A file entry (one holding a path separator or starting with `~`) adds the file's
text, read at each start; a missing or unreadable file adds nothing and is logged once
per endpoint.

A run entry starts with `run:`, and the rest is a program's absolute path (`~` expanded);
the `run:` test comes first, so `run:~/x` is a run entry, not a file. At each start, turns
runs the program with argv the path and then the start's source (`startup`, `resume`,
`clear`, `compact`), on stdin one JSON object with `harness`, `session_id`, `source` and
`cwd`, in the session's environment and its launch directory, in a process group of its
own. Its stdout, on exit 0, is the entry's text; empty output adds nothing. A non-zero
exit, a missing or non-executable path, or output that is not UTF-8 adds nothing and is
logged once per endpoint. It runs inside the same `listen.wait_ms` bound as the other
entries: when the bound passes first, turns stops waiting and kills the program's process
group. A program with work past the bound starts that work in a session of its own and
exits, and gives it other output than its own stdout: turns reads stdout until it closes,
so a program that exits while a process it started holds stdout open adds nothing, and the
log says so. The total is `start.limit_chars`, at most the harness's ceiling. An entry with
nothing to say takes no room: the total is shared equally over the entries that answered,
as if a silent entry weren't on the list. In list order, an answer shorter than what it
holds passes the rest on to the answers after it, and one longer is cut on a line
boundary, with a last line `[turns: <entry> cut at <n> characters]`. A `start` row may
answer kept text (`results.KeptText`) in place of text, or a list of both: kept text is
accounted first, each whole in list order with the separator before it, and the rest of
the total is shared over the plain texts as above; in the output an entry's kept text
goes ahead of its plain text, and the separator between them comes out of the plain
text's share. Kept text is cut, in list order and as above, only when the kept texts
together pass the total. That sharing is the list's: what is on `start.order` has the first claim on the room,
and what comes by itself takes what is left, in four steps (`_share_start`). First kept
text, whole, from any package: an unlisted package's stands ahead of everything, after
the listed entries' kept text has its room. Second the listed entries, each with all the
plain text its rows give, shared by `share_pieces` as above with nothing of the third
step counted, so a listed entry gets what it would get if no package came by itself and
no line existed. Third what comes by itself, from what the second step left: the own
entries of the unlisted packages, which share it among themselves the same way, in name
order; then the lines, each whole in the block's order, left out from the last one back
where they don't all fit; then the facts under the lines that are in, which share the
rest the same way, and the facts of a line that is out are out with it. Fourth one line,
last in the start, names every package of the third step that got no room at all or
whose line is out: `[turns: no room for <names>; moxi help NAME shows each]`. It is
there only when there is such a package; its room then comes off the third step's before
that step shares, and where the second step left less than it needs it is left out too
and the third step shares all that is left. `start_plan` reads everything a start asks
(`asked`): the list's entries with their shares as a session of a harness would get
them, and after them what is asked besides the list, running nothing: no listener and
no run entry. The kept lengths it accounts, and the entries it leaves out as off for a
launch, are its caller's; the names of `start.left_out` it reads itself.

`share_pieces` works the sharing of one step out and logs nothing; `share_out` joins
its pieces and logs their cuts. `share_start_pieces` works the four steps out and logs
nothing (`StartShared`); the start joins its texts and logs what it said. The start count
(`startcost`) shares through it too, over the texts each package's preview says it would
give and the lines the packages announce, so its texts joined are the start's text for
the same texts. At the end of each start that asks the list, turns records each answering
entry's sizes, never its text, on a thread of its own (`start_sizes`); the count reads
them for an entry with no preview.

The block of package lines is one entry turns writes: the header `BLOCK_HEADER`, then
`- <name>: <line>` for each package with a line, single line breaks. A package's line is
the `Line` its `start` row answers, the first where it gives several, read as one line;
or, for a package no row of which answers one, the constant its `moxi.modules`
announcement names as `START_LINE`, which turns reads without the package's other code.
An announced `row` (`ROW_LINE`) says the row gives the line, so no constant stands in
when the row gives none. In the block a listed package keeps the list's order and the
others follow by name. The block stands at the place of the first listed package with a
line, ahead of that package's own text, and last, after the unlisted packages' entries,
where the list names none. Plain text a listed package gives stays its own entry at its
place, also beside a `Line`. Plain text an unlisted package gives beside a `Line` is its
facts: each of its lines that holds something stands indented under the package's line.
Plain text with no `Line` is an entry of the package's own, listed or not.

An entry whose text is off is asked, run and waited for like the others, so what it does
at a start still happens. Its answer, kept text, line and facts included, is dropped
before the total is shared. `start_text_off` reads the names at each start: the ones the session's launch
stamped (`START_TEXT_OFF_ENV`) and the ones turns' setting `start.left_out` names for
every session on the computer, together.

Asking: every function that names the event runs in its own thread; all start together
and are bounded together by one `listen.wait_ms`, or for `prompt` by the session's prompt
bound. An exception or a late answer is logged
once and counts as None, so a broken listener costs its own context and never the
session's turn. A function is imported in its thread at its first ask, so a slow import
costs that ask and not the endpoint's start.

After-tool rows (`AfterTool`) are asked another way, since a tool call is frequent and
calls run in parallel: each row runs on a lane of its own with at most `AFTER_WORKERS`
threads, and the rows asked for one call are bounded together by `after_tool.wait_ms`
from the ask's arrival. The event each row gets carries that bound's end as `deadline`
(`time.monotonic()` time), so a listener can tell whether its answer will still count.
A call waits for a free thread inside that bound; a row is skipped for the call when the
bound passes first, or at once when every busy thread of the row has passed its own
call's bound (hung), since then none can free in time. A row that overruns, raises or
answers something other than text adds nothing, and each kind of fault is logged once
per endpoint. Texts are joined in module-name order.

Floors (`Floors`): each after-tool row's floor function is read at each `ready` and after
each call of its row's listener, on whatever event, bounded by `after_tool.wait_ms`. A
floor that raises, overruns or answers something other than an int reads 0, logged once
per endpoint. While one read of a row is still running inside its bound a second one
shares it; one running past its bound reads 0 and starts no other thread. A `ready` whose
source is `compact` or `clear` (`CYCLE_READY_SOURCES`) is the exception: it always begins
a read of its own, carrying that event, even while another read runs, so the floor
function sees it, and the row reads 0 until that read answers. A row keeps the value of
the newest read begun for it: an older read that finishes later never overwrites it. A
row with no floor reads 0, which means "always call". A harness that gates the main
loop's calls by the floors is told each time a value changes.
"""

from __future__ import annotations

import builtins
import concurrent.futures
import importlib
import itertools
import json
import logging
import os
import queue
import re
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType

from moxi import names

from . import start_sizes
from .codex_hooks import UNSAFE_CHARS
from .results import Fired, KeptText, Line, SessionEvent

log = logging.getLogger("moxi.turns.listeners")

#: The entry-point group.
GROUP = "moxi.turns.listeners"
#: The events a listener may name.
EVENTS = (
    "after-tool",
    "codex_limits",
    "gone",
    "interaction",
    "invocation",
    "load",
    "prompt",
    "ready",
    "start",
    "stop",
    "turn",
    "usage",
)
#: Event names kept for a later turns; a registration naming one is refused.
RESERVED = ("tool",)
#: The options a row's third item may name.
OPTIONS = ("floor", "wait_ms", "recent_turns", "reply_text", "tools", "listed_only")
#: The options that name a function.
_FUNCTION_OPTIONS = ("floor", "wait_ms", "recent_turns", "reply_text")
#: The events whose answers turns passes back.
CONTEXT_EVENTS = (
    "prompt",
    "start",
    "stop",
)
#: How listener texts are joined into one added context.
JOIN = "\n\n"
#: A Claude Code start's source when the session is a fork of another.
FORK_SOURCE = "fork"
#: The most threads one after-tool row runs on.
AFTER_WORKERS = 4
#: The after-tool event's name.
AFTER_TOOL = "after-tool"
#: The most start context each harness takes, in characters: Claude's under Claude
#: Code's 10,000-character preview, Codex's about its 2,500-token spill, and Pi's as
#: Claude's, since Pi's extension puts it in as one custom message the model reads whole.
START_CEILINGS = {"claude": 9500, "codex": 9000, "opencode": 9500, "pi": 9500}
#: The ceiling for any other harness.
DEFAULT_CEILING = min(START_CEILINGS.values())
#: The smallest start total turns gives any harness, in characters: start context this
#: long fits whole in every harness's start at its ceiling.
SMALLEST_START_CHARS = DEFAULT_CEILING

_TARGET = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*:[A-Za-z_]\w*")


@dataclass
class Listener:
    """One row of one module's `LISTENERS`."""

    module: str
    events: frozenset[str]
    target: str
    #: The row's floor function, `"package.module:function"`, or None for no floor.
    floor: str | None = None
    #: The row's prompt-wait function, `"package.module:function"`, or None for none.
    wait_ms: str | None = None
    #: The row's recent-turns function, `"package.module:function"`, or None: called
    #: with the session's environment, it returns how many recent turns the row wants
    #: on each prompt's event (0 for none).
    recent_turns: str | None = None
    #: On an `after-tool` row, the tools whose calls carry their input and result to it.
    tools: frozenset[str] = frozenset()
    #: The row's reply-text function, `"package.module:function"`, or None: called with
    #: the session's environment, it returns true when the row wants `reply_text` on
    #: main-loop `after-tool` and `turn` events.
    reply_text: str | None = None
    #: On a `start` row, whether turns asks it only while its module is on the start list.
    listed_only: bool = False
    _fn: Callable[[SessionEvent], object] | None = field(default=None, repr=False)
    _floor_fn: Callable[[SessionEvent], object] | None = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def function(self) -> Callable[[SessionEvent], object]:
        with self._lock:
            if self._fn is None:
                self._fn = _import(self.target)
            return self._fn

    def floor_function(self) -> Callable[[SessionEvent], object]:
        """The row's floor function; raises when the row has none or it does not
        import."""
        if self.floor is None:
            raise LookupError(f"the row {self.target!r} has no floor")
        with self._lock:
            if self._floor_fn is None:
                self._floor_fn = _import(self.floor)
            return self._floor_fn


def _import(target: str) -> Callable[[SessionEvent], object]:
    module_name, _, attr = target.partition(":")
    return getattr(importlib.import_module(module_name), attr)


@dataclass(frozen=True)
class Broken:
    """A registration that could not be read, and why (for the doctor)."""

    module: str
    reason: str


@dataclass(frozen=True)
class Notice:
    """A registration that loaded with something turns ignored, and what (for the
    doctor)."""

    module: str
    reason: str


@dataclass(frozen=True)
class Registry:
    """What the group held when it was loaded, and the start list it is asked with.

    `order` None is the start list's default, `start.order`'s in the schema; `limit` 0
    is the harness's ceiling. `lines` maps a package to the constant line it announces
    (`START_LINE`); None stands for the announcements of this environment, which
    `constant_lines` reads at the first start that asks.
    """

    listeners: tuple[Listener, ...] = ()
    broken: tuple[Broken, ...] = ()
    notices: tuple[Notice, ...] = ()
    order: tuple[str, ...] | None = None
    limit: int = 0
    lines: Mapping[str, str] | None = MappingProxyType({})
    #: The file entries already logged as unreadable: each is logged once per endpoint.
    _logged: set = field(default_factory=set, repr=False, compare=False)
    #: The announced lines once read, under the key `lines`.
    _read: dict = field(default_factory=dict, repr=False, compare=False)

    def naming(self, event: str) -> list[Listener]:
        return [ls for ls in self.listeners if event in ls.events]

    def start_order(self) -> tuple[str, ...]:
        return default_order() if self.order is None else self.order

    def start_rows(self, module: str) -> list[Listener]:
        """`module`'s `start` rows, in the order its `LISTENERS` declares them."""
        return [ls for ls in self.listeners if ls.module == module and "start" in ls.events]

    def constant_lines(self) -> Mapping[str, str]:
        """Each package's constant line, by the package's name: `lines`, or what this
        environment's packages announce, read once per registry."""
        if self.lines is not None:
            return self.lines
        if "lines" not in self._read:
            self._read["lines"] = announced_lines()
        return self._read["lines"]


#: What a package announces as its `START_LINE` when its `start` row gives its line.
ROW_LINE = "row"


def announced_lines() -> dict[str, str]:
    """The constant line of each installed package that announces one (`START_LINE`
    other than `ROW_LINE`), by the package's name, read from the announcements with no
    other code of the package run. A package whose announcement does not read, or a core
    with no such name, gives none. Never raises."""
    out: dict[str, str] = {}
    try:
        from moxi import modules

        for entry in modules.installed():
            found = modules.announced(entry.name)
            line = _one_line(getattr(found, "start_line", "")) if found.ok else ""
            if line and line != ROW_LINE:
                out[entry.name] = line
    except Exception as exc:  # noqa: BLE001 - a start goes on without the lines
        log.warning("the packages' start lines could not be read: %s: %s",
                    type(exc).__name__, exc)
    return out


def _one_line(text: object) -> str:
    """`text` as one line, its runs of white space each one space; "" for no text."""
    return " ".join(text.split()) if isinstance(text, str) else ""


def default_order() -> tuple[str, ...]:
    """The start list's default: the schema's default of `start.order`."""
    from . import config

    return tuple(config.schema().keys["start.order"].default)


def start_ceiling(harness: str) -> int:
    return START_CEILINGS.get(harness, DEFAULT_CEILING)


def load(entries: Iterable | None = None, *, order: Iterable[str] | None = None,
         limit: int | None = None, env=None, quiet: bool = False,
         lines: Mapping[str, str] | None = None) -> Registry:
    """Read the group from this environment (or from `entries`, each with `.name` and
    `.load()`: the group as a caller read it, or a test's), with the start list from turns' config unless `order` and
    `limit` are given. `lines` gives each package's constant line; without it a registry
    of this environment's group reads the announcements at its first start, and one of
    `entries` has none. `quiet` logs no broken registration (the start count logs
    nothing). Never raises."""
    if lines is not None:
        lines = MappingProxyType({name: line for name, text in lines.items()
                                  if (line := _one_line(text)) and line != ROW_LINE})
    elif entries is not None:
        lines = MappingProxyType({})
    if entries is None:
        from moxi import modules

        entries = modules.extensions(GROUP)
    if order is None or limit is None:
        cfg_order, cfg_limit = _start_settings(env)
        order = cfg_order if order is None else order
        limit = cfg_limit if limit is None else limit
    by_name: dict[str, list] = {}
    for ep in entries:
        by_name.setdefault(ep.name, []).append(ep)
    listeners: list[Listener] = []
    broken: list[Broken] = []
    notices: list[Notice] = []
    for name in sorted(by_name):
        claims = by_name[name]
        if len(claims) > 1:
            broken.append(Broken(name, f"{len(claims)} distributions register listeners "
                                       f"named {name!r}; uninstall all but one"))
            continue
        if not names.is_module_name(name):
            broken.append(Broken(name, f"{name!r} is not a Moxi module name"))
            continue
        try:
            rows, said = _rows(claims[0].load())
        except Exception as exc:  # noqa: BLE001
            broken.append(Broken(name, f"its registration does not load: "
                                       f"{type(exc).__name__}: {exc}"))
            continue
        listeners.extend(Listener(name, events, target, floor, wait_ms, recent, tools,
                                  reply_text, listed_only=listed_only)
                         for events, target, floor, wait_ms, recent, reply_text, tools,
                         listed_only in rows)
        notices.extend(Notice(name, reason) for reason in said)
    for b in () if quiet else broken:
        log.warning("listeners of %s are off: %s", b.module, b.reason)
    return Registry(tuple(listeners), tuple(broken), tuple(notices),
                    None if order is None else tuple(order), int(limit or 0), lines)


def _start_settings(env) -> tuple[tuple[str, ...] | None, int]:
    from moxi.config import ConfigError

    from . import config

    try:
        settings = config.load(env)
    except ConfigError as exc:
        log.warning("turns' config does not read (%s); the start list is the default", exc)
        return None, 0
    return tuple(settings["start.order"]), int(settings["start.limit_chars"])


def _rows(module) -> tuple[list[tuple[frozenset[str], str, str | None, str | None,
                                      str | None, str | None, frozenset[str], bool]],
                          list[str]]:
    """The rows of a `LISTENERS` as `(events, target, floor, wait_ms, recent_turns,
    reply_text, tools, listed_only)`, and what the doctor should say of what was ignored:
    options this turns doesn't know, `tools` on a row not naming `after-tool`,
    `reply_text` on a row naming neither `after-tool` nor `turn`, `listed_only` on a row
    not naming `start`, and rows longer than three items."""
    rows = getattr(module, "LISTENERS", None)
    if not isinstance(rows, (tuple, list)):
        raise ValueError("it defines no LISTENERS tuple")
    out = []
    said: list[str] = []
    longer = 0
    for row in rows:
        if not (isinstance(row, (tuple, list)) and len(row) >= 2):
            raise ValueError(f"the row {row!r} is not (events, target)")
        if len(row) > 3:
            longer += 1
        events, target = row[0], row[1]
        floor, wait_ms, recent, reply_text, tools, listed_only, unknown_options = \
            _options(row, row[2] if len(row) > 2 else None)
        said.extend(f"this turns doesn't know option {k!r} (row {target!r}); it is "
                    "ignored" for k in unknown_options)
        if isinstance(events, str):
            events = (events,)
        events = frozenset(events)
        reserved = sorted(e for e in events if e in RESERVED)
        if reserved:
            raise ValueError(f"the row {row!r} names {', '.join(reserved)}, kept for a "
                             "later turns; this one takes " + ", ".join(EVENTS))
        unknown = sorted(str(e) for e in events if e not in EVENTS)
        if not events or unknown:
            raise ValueError(f"the row {row!r} names events {unknown or '(none)'}; "
                             f"use {', '.join(EVENTS)}")
        if not isinstance(target, str) or not _TARGET.fullmatch(target):
            raise ValueError(f"the row {row!r} has target {target!r}; use "
                             '"package.module:function"')
        if tools and AFTER_TOOL not in events:
            said.append(f"option 'tools' is for a row naming {AFTER_TOOL} (row "
                        f"{target!r}); it is ignored")
            tools = frozenset()
        if reply_text and not (events & {AFTER_TOOL, "turn"}):
            said.append(f"option 'reply_text' is for a row naming {AFTER_TOOL} or turn "
                        f"(row {target!r}); it is ignored")
            reply_text = None
        if listed_only and "start" not in events:
            said.append("option 'listed_only' is for a row naming start (row "
                        f"{target!r}); it is ignored")
            listed_only = False
        out.append((events, target, floor, wait_ms, recent, reply_text, tools,
                    listed_only))
    if longer:
        said.append(f"{longer} of its rows carry more than (events, target, options); "
                    "this turns is older than the row and reads only its first three "
                    "items")
    return out, said


def _options(row, options) -> tuple[str | None, str | None, str | None, str | None,
                                    frozenset[str], bool, list[str]]:
    """A row's floor, prompt-wait, recent-turns and reply-text functions, its tools and
    its `listed_only` from its options table, and the option names this turns doesn't
    know. A table that isn't one, a function option that isn't a target, `tools` that
    isn't tool names or a `listed_only` that isn't a bool refuses the row, as does a tool
    name holding a character the host's PostToolUse command can't carry (one of
    `codex_hooks.UNSAFE_CHARS` or a control character)."""
    if options is None:
        return None, None, None, None, frozenset(), False, []
    if not isinstance(options, Mapping):
        raise ValueError(f"the row {row!r} has a third item that is not a table of "
                         "options; use {\"floor\": \"package.module:function\"}")
    named = []
    for key in _FUNCTION_OPTIONS:
        value = options.get(key)
        if value is not None and (not isinstance(value, str)
                                  or not _TARGET.fullmatch(value)):
            raise ValueError(f"the row {row!r} has {key} {value!r}; use "
                             '"package.module:function"')
        named.append(value)
    floor, wait_ms, recent, reply_text = named
    tools = options.get("tools")
    if isinstance(tools, str):
        tools = (tools,)
    if tools is None:
        tools = ()
    if not isinstance(tools, (tuple, list, frozenset, set)) \
            or not all(isinstance(t, str) and t for t in tools):
        raise ValueError(f"the row {row!r} has tools {options.get('tools')!r}; use a "
                         'list of tool names, ["RemoteTrigger"]')
    for tool in tools:
        bad = next((c for c in tool if c in UNSAFE_CHARS or ord(c) < 32), None)
        if bad is not None:
            raise ValueError(f"the row {row!r} names the tool {tool!r}, holding {bad!r}, "
                             "which Claude Code's hook command can't carry; a tool name "
                             f"holds none of {''.join(sorted(UNSAFE_CHARS))} and no "
                             "control character")
    listed_only = options.get("listed_only", False)
    if not isinstance(listed_only, bool):
        raise ValueError(f"the row {row!r} has listed_only {listed_only!r}; use true or "
                         "false")
    return (floor, wait_ms, recent, reply_text, frozenset(tools), listed_only,
            sorted(str(k) for k in options if k not in OPTIONS))


def wants_reply_text(listener: Listener, env: Mapping[str, str]) -> bool:
    """Whether `listener`'s `reply_text` function (called with `env`) returns True. False
    when the row has none, or when it does not import, raises, or answers something other
    than a bool (logged). Never raises."""
    if listener.reply_text is None:
        return False
    try:
        value = _import(listener.reply_text)(env)
    except Exception as exc:  # noqa: BLE001 - one row's fault costs its own reply text
        log.warning("the reply_text %s of row %s failed: %s: %s; it adds nothing",
                    listener.reply_text, listener.target, type(exc).__name__, exc)
        return False
    if value is None:
        return False
    if not isinstance(value, bool):
        log.warning("the reply_text %s of row %s answered %r, not a bool; it adds nothing",
                    listener.reply_text, listener.target, value)
        return False
    return value


def reply_text_wanted(registry: Registry, event: str, env: Mapping[str, str]) -> bool:
    """Whether any row naming `event` wants `reply_text` for this session."""
    return builtins.any(wants_reply_text(ls, env) for ls in registry.naming(event))


def recent_turns_wanted(registry: Registry, env: Mapping[str, str]) -> int:
    """How many recent turns the `prompt` rows want for this session: the most any
    row's `recent_turns` function (called with `env`) asks for; 0 when none asks. A
    function that does not import, raises, or answers something other than a whole
    number of at least 0 adds nothing, logged. Never raises."""
    wanted = 0
    for ls in registry.naming("prompt"):
        if ls.recent_turns is None:
            continue
        try:
            value = _import(ls.recent_turns)(env)
        except Exception as exc:  # noqa: BLE001 - one row's fault costs its own turns
            log.warning("the recent_turns %s of row %s failed: %s: %s; it adds nothing",
                        ls.recent_turns, ls.target, type(exc).__name__, exc)
            continue
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            log.warning("the recent_turns %s of row %s answered %r, not a whole number; "
                        "it adds nothing", ls.recent_turns, ls.target, value)
            continue
        wanted = max(wanted, value)
    return wanted


def prompt_wait_ms(registry: Registry, env: Mapping[str, str], listen_wait_ms: int) -> int:
    """The session's prompt bound, in milliseconds: the longest of `listen_wait_ms` and
    each `prompt` row's own (its `wait_ms` function called with `env`). Decided once, at
    the session's start. A function that does not import, raises, or answers something
    other than an int of at least 0 adds nothing, logged; None adds nothing. Never
    raises."""
    longest = listen_wait_ms
    for ls in registry.naming("prompt"):
        if ls.wait_ms is None:
            continue
        try:
            value = _import(ls.wait_ms)(env)
        except Exception as exc:  # noqa: BLE001 - one row's fault costs its own wait
            log.warning("the prompt wait %s of row %s failed: %s: %s; it adds nothing",
                        ls.wait_ms, ls.target, type(exc).__name__, exc)
            continue
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            log.warning("the prompt wait %s of row %s answered %r, not a whole number of "
                        "ms; it adds nothing", ls.wait_ms, ls.target, value)
            continue
        longest = max(longest, value)
    return longest


# -- the start list ----------------------------------------------------------------------

#: What a run entry on the start list starts with.
RUN = "run:"

#: The variable a launcher stamps with the start-list entries whose text one launch goes
#: without: a JSON list of names, each written as the start list writes it.
START_TEXT_OFF_ENV = "MOXI_TURNS_START_TEXT_OFF"
#: Why a start plan skips an entry its caller names as off (`start_plan`'s `off`).
OFF_FOR_LAUNCH = "off for this launch"
#: turns' setting with the names whose start text no session on this computer gets.
LEFT_OUT_KEY = "start.left_out"
#: Why a start plan skips an entry that `start.left_out` names.
SKIPPED_LEFT_OUT = "named in start.left_out"
#: Why a start plan skips a module off the start list whose `start` rows all carry
#: `listed_only`.
SKIPPED_LISTED_ONLY = "its start row is asked only while it is on start.order"
#: A start plan entry's kind for a package that gives a start its constant line alone.
LINE_KIND = "line"
#: The stamps already logged as unreadable, so each is logged once per process.
_unreadable_stamps: set[str] = set()
#: The config faults already logged by `_left_out`, so each is logged once per process.
_unreadable_configs: set[str] = set()


def start_text_off(env: Mapping[str, str]) -> frozenset[str]:
    """The names whose start text the session of `env` goes without: the ones its launch
    stamped (`START_TEXT_OFF_ENV`) and the ones turns' setting `start.left_out` names for
    every session on the computer, together. The stamp adds nothing when it is absent or
    is not a JSON list of strings, which is logged once; the setting adds nothing when
    turns' config does not read, logged once."""
    return _stamped_off(env) | _left_out(env)


def _stamped_off(env: Mapping[str, str]) -> frozenset[str]:
    """The names the launch of `env`'s session stamped (`START_TEXT_OFF_ENV`)."""
    stamp = (env.get(START_TEXT_OFF_ENV) or "").strip()
    if not stamp:
        return frozenset()
    try:
        found = json.loads(stamp)
    except (ValueError, RecursionError):
        found = None
    if isinstance(found, list) and all(isinstance(name, str) for name in found):
        return frozenset(found)
    if stamp not in _unreadable_stamps:
        _unreadable_stamps.add(stamp)
        log.warning("%s is not a JSON list of names, so every start text stays",
                    START_TEXT_OFF_ENV)
    return frozenset()


def _left_out(env: Mapping[str, str]) -> frozenset[str]:
    """The names turns' setting `start.left_out` holds in the config `env` places."""
    from moxi.config import ConfigError

    from . import config

    try:
        return frozenset(config.load(env)[LEFT_OUT_KEY])
    except ConfigError as exc:
        said = str(exc)
        if said not in _unreadable_configs:
            _unreadable_configs.add(said)
            log.warning("turns' config does not read (%s), so %s names nothing", exc,
                        LEFT_OUT_KEY)
        return frozenset()


def is_run_entry(entry: str) -> bool:
    """A start-list entry naming a program to run: it starts with `run:`."""
    return entry.startswith(RUN)


def is_file_entry(entry: str) -> bool:
    """A start-list entry naming a file: not a run entry, and it holds a path separator or
    starts with `~`."""
    if is_run_entry(entry):
        return False
    return entry.startswith("~") or "/" in entry or os.sep in entry \
        or bool(os.altsep and os.altsep in entry)


@dataclass(frozen=True)
class Entry:
    """One entry of the effective start list: a module with `start` rows, a file, or a
    program to run."""

    entry: str
    rows: tuple[Listener, ...] = ()
    path: Path | None = None
    program: Path | None = None


@dataclass(frozen=True)
class Plan:
    """The start list as it stands: the entries asked, and those skipped with why."""

    entries: tuple[Entry, ...]
    skipped: tuple[tuple[str, str], ...]
    #: Modules with a `start` row that are not on the list.
    off_list: tuple[str, ...]
    #: The modules of `off_list` a start asks all the same, in name order: each with its
    #: `start` rows that carry no `listed_only`. One whose rows all carry it is not here.
    unlisted: tuple[Entry, ...] = ()


def plan(registry: Registry, *, present: Callable[[str], bool] | None = None) -> Plan:
    """The effective start list. A module entry is skipped when it has no `start` row
    (`present`, when given, tells "not installed" from "installed, with no start row");
    a file entry when it is not an absolute path to a readable file; a run entry when it is
    not an absolute path to an executable file. `unlisted` holds what a start asks
    besides the list's entries."""
    entries: list[Entry] = []
    skipped: list[tuple[str, str]] = []
    seen: set[str] = set()
    broken = {b.module for b in registry.broken}
    for entry in registry.start_order():
        if entry in seen:
            skipped.append((entry, "listed twice; the first counts"))
            continue
        seen.add(entry)
        if is_run_entry(entry):
            program, why = _program(entry)
            if why is None:
                entries.append(Entry(entry, program=program))
            else:
                skipped.append((entry, why))
            continue
        if is_file_entry(entry):
            path, why = _file(entry)
            if why is None:
                entries.append(Entry(entry, path=path))
            else:
                skipped.append((entry, why))
            continue
        rows = registry.start_rows(entry)
        if rows:
            entries.append(Entry(entry, rows=tuple(rows)))
        elif not names.is_module_name(entry):
            skipped.append((entry, "neither a module name nor a file path"))
        elif entry in broken:
            skipped.append((entry, "its listener registration does not load"))
        elif present is not None and not present(entry):
            skipped.append((entry, "not installed"))
        else:
            skipped.append((entry, "registers no start row"))
    listed = set(registry.start_order())
    off = sorted({ls.module for ls in registry.listeners if "start" in ls.events} - listed)
    unlisted = [Entry(module, rows=tuple(rows)) for module in off
                if (rows := [ls for ls in registry.start_rows(module) if not ls.listed_only])]
    return Plan(tuple(entries), tuple(skipped), tuple(off), tuple(unlisted))


@dataclass(frozen=True)
class Asked:
    """One entry a start asks: an entry of the start list, a module the list does not
    name whose `start` rows are asked all the same, or a package that only announces a
    constant line. `kind` is `"file"`, `"run"`, `"listener"` or `LINE_KIND`; `listed` is
    whether the start list names it."""

    name: str
    kind: str
    listed: bool


def asked(registry: Registry, the_plan: Plan) -> tuple[tuple[Asked, ...],
                                                       tuple[tuple[str, str], ...]]:
    """Everything a start of `the_plan` (`plan` of `registry`) asks, and what it skips
    with why. First the list's entries in its order, among them at its place a listed
    package that has no `start` row and announces a constant line; then, by name, the
    modules the list does not name whose rows are asked, and the unlisted packages that
    only announce a line. The skipped are the plan's own, less a package whose line is
    asked, and each module off the list whose `start` rows all carry `listed_only`, with
    `SKIPPED_LISTED_ONLY`. Runs nothing but the read of the announcements."""
    constants = registry.constant_lines()
    order = registry.start_order()
    place = {name: i for i, name in reversed(list(enumerate(order)))}
    with_rows = {e.entry for e in the_plan.entries + the_plan.unlisted}
    lines = sorted(name for name in constants if name not in with_rows)
    listed = [Asked(e.entry, "run" if e.program is not None
                    else "file" if e.path is not None else "listener", listed=True)
              for e in the_plan.entries]
    listed += [Asked(name, LINE_KIND, listed=True) for name in lines if name in place]
    # Stable, and every name here is on the list once.
    listed.sort(key=lambda one: place[one.name])
    unlisted = [Asked(e.entry, "listener", listed=False) for e in the_plan.unlisted]
    unlisted += [Asked(name, LINE_KIND, listed=False) for name in lines
                 if name not in place]
    unlisted.sort(key=lambda one: one.name)
    names_asked = {one.name for one in listed + unlisted}
    seen: set[str] = set()
    skipped: list[tuple[str, str]] = []
    for entry, why in the_plan.skipped:
        # The first skip of a name is the entry's own; a later one says it is listed twice.
        if entry in lines and entry not in seen:
            seen.add(entry)
            continue
        seen.add(entry)
        skipped.append((entry, why))
    skipped += [(module, SKIPPED_LISTED_ONLY) for module in the_plan.off_list
                if module not in names_asked]
    return tuple(listed + unlisted), tuple(skipped)


def start_total(registry: Registry, harness: str) -> int:
    """The start context's effective total for `harness`: `start.limit_chars`, at most the
    harness's ceiling, 0 meaning the ceiling."""
    total = start_ceiling(harness)
    return registry.limit if 0 < registry.limit < total else total


@dataclass(frozen=True)
class StartEntry:
    """One entry of a start plan.

    `kind` is `"file"`, `"run"`, `"listener"` (a module's `start` rows) or `"line"`
    (`LINE_KIND`: a package that gives the start its constant line alone, which goes into
    the block of package lines). `kept_chars` is
    the kept text (`KeptText`) a listener entry holds whole, from the length the plan's
    caller gave, at most what is left when the kept texts together pass the total; 0 for
    none. `share` is what its plain text holds when every entry before it fills its own:
    the total less every entry's kept text and the separator before it, split equally as
    the start does it, the first entry taking the remainder and each later one, or one
    with kept text, giving up the two-character separator before its plain text. It is
    a floor, not a promise: an earlier entry that answers short passes its room on, and
    an entry with nothing to say takes no room, so the entries that answer split the
    total among fewer. `size` is a file's present length in characters, read up to the
    total (a longer file reads as the total; one that cannot be read now as 0), and None
    for a listener, run or line entry, whose length is known only by running it. The start count
    (`startcost`) takes such a length from the package's preview instead, or from the
    size of the last start (`start_sizes`).

    `is_unlisted` is true for an entry the start list does not name: a module whose
    `start` rows are asked all the same, or a package that only announces a line. The
    list's entries have the first claim on the room, so its `share` is what their
    nominal shares leave, which is 0 wherever the list has an entry that shares: with
    none, the unlisted listener entries split the total as listed ones would. A line
    entry, listed or not, has the room left after every listener entry's nominal share.
    These are nominal too: a start gives what comes by itself the room the listed
    answers leave, and only the start count, which has each text's length, says how
    much that is and which package gets none.
    """

    name: str
    kind: str
    share: int
    size: int | None = None
    kept_chars: int = 0
    is_unlisted: bool = False


@dataclass(frozen=True)
class StartPlan:
    """The start list as an endpoint of `harness` would order and limit it now.

    `total` is the effective total (`limit`, the configured `start.limit_chars` with 0 meaning
    the ceiling, at most `ceiling`, the harness's). `entries` are asked in order: the
    start list's, then by name what a start asks besides (`StartEntry.is_unlisted`).
    `skipped` names each entry left out, with why: a fault of the list's entry, a module
    off the list whose `start` rows are asked only while listed (`SKIPPED_LISTED_ONLY`), a name
    `start.left_out` holds (`SKIPPED_LEFT_OUT`) and one its caller names as off
    (`OFF_FOR_LAUNCH`).
    """

    harness: str
    total: int
    limit: int
    ceiling: int
    entries: tuple[StartEntry, ...]
    skipped: tuple[tuple[str, str], ...]


def start_plan(harness: str, env=None, *,
               kept_chars: Mapping[str, int] | None = None,
               off: Iterable[str] = ()) -> StartPlan:
    """The start plan of a session of `harness` in the environment `env` (this process's
    when None): the start list from turns' config there and the listener group installed
    here, every entry a start asks, each entry's nominal share of the total (what it holds
    when every entry answers), and a file entry's present size. After the list's entries
    come, by name, the modules the list does not name whose `start` rows are asked all the
    same and the packages that only announce a constant line, each marked `is_unlisted`
    unless the list names it. The listed entries' shares are worked out with nothing
    that comes by itself counted, as the start shares; what an unlisted entry's share
    says is in `StartEntry`. `kept_chars` maps a listener entry to the length of
    the kept text its `start` rows would answer, which the plan accounts first, as the
    start does: an unlisted entry's takes its room after the listed entries' kept text
    has its own, and the listed entries share what it leaves; a file, run or line entry,
    or a name that is no entry, is ignored. `off` names the
    entries whose text the session goes without, as its launch lists them: each takes no
    share and stands in `skipped` with `OFF_FOR_LAUNCH`. Only the caller gives them; a
    stamp in `env` (`START_TEXT_OFF_ENV`) is not read, so a plan asked for inside a
    session that goes without some still shows the computer's list. A name turns'
    setting `start.left_out` holds in the config `env` places is read here: its entry
    takes no share and stands in `skipped` with `SKIPPED_LEFT_OUT`, whatever `off` says of it. A
    module off the list whose `start` rows all carry `listed_only` is no entry and stands
    in `skipped` with `SKIPPED_LISTED_ONLY`. A read only: it runs
    no listener and opens no endpoint. Raises `ValueError` for a harness turns does not know."""
    from moxi import modules

    if harness not in START_CEILINGS:
        raise ValueError(f"harness {harness!r} is not one of {', '.join(START_CEILINGS)}")
    registry = load(env=env)
    the_plan = plan(registry, present=modules.present)
    every, skipped = asked(registry, the_plan)
    left_out = _left_out(env)
    text_off = frozenset(off) | left_out
    # The list's own faults, then the entries that are off, then the modules whose rows
    # are asked only while listed.
    skipped = (tuple(pair for pair in skipped if pair[1] != SKIPPED_LISTED_ONLY)
               + tuple((one.name, SKIPPED_LEFT_OUT if one.name in left_out
                        else OFF_FOR_LAUNCH) for one in every if one.name in text_off)
               + tuple(pair for pair in skipped if pair[1] == SKIPPED_LISTED_ONLY))
    every = tuple(one for one in every if one.name not in text_off)
    by_entry = {e.entry: e for e in the_plan.entries}
    sharing = [one for one in every if one.listed and one.kind != LINE_KIND]
    by_itself = [one for one in every if not one.listed and one.kind != LINE_KIND]
    total = start_total(registry, harness)
    wanted = {one.name: (kept_chars or {}).get(one.name, 0) for one in sharing + by_itself
              if one.kind == "listener"}
    listed_kept = _kept_shares([one.name for one in sharing], wanted, total)
    # An unlisted entry's kept text goes ahead of everything, in the room the listed
    # entries' kept text leaves; the listed entries then share the total less it.
    ahead = _kept_shares(
        [one.name for one in by_itself], wanted,
        total - sum(listed_kept.values()) - len(JOIN) * len(listed_kept))
    taken = sum(ahead.values()) + len(JOIN) * len(ahead)
    kept = (_kept_shares([one.name for one in sharing], wanted, total - taken)
            if taken else listed_kept)
    left = total - taken - sum(kept.values()) - len(JOIN) * sum(
        1 for i, one in enumerate(sharing) if i and kept.get(one.name))
    shares = _nominal_shares(len(sharing), left,
                             [bool(kept.get(one.name)) for one in sharing],
                             has_text_before=False)
    # What the listed entries' nominal shares leave: nothing where one of them shares.
    left = 0 if sharing else max(0, left)
    own = dict(zip((one.name for one in by_itself),
                   _nominal_shares(len(by_itself), left, [False] * len(by_itself),
                                   has_text_before=bool(taken)), strict=True))
    block = 0 if by_itself else max(0, left - (len(JOIN) if taken else 0))
    held = dict(zip((one.name for one in sharing), shares, strict=True))
    entries: list[StartEntry] = []
    for one in every:
        if one.kind == LINE_KIND:
            entries.append(StartEntry(one.name, LINE_KIND, block,
                                      is_unlisted=not one.listed))
        elif not one.listed:
            entries.append(StartEntry(one.name, "listener", own[one.name],
                                      kept_chars=ahead.get(one.name, 0), is_unlisted=True))
        elif one.kind in ("run", "listener"):
            entries.append(StartEntry(one.name, one.kind, held[one.name],
                                      kept_chars=kept.get(one.name, 0)))
        else:
            try:
                size = min(len(_read_file(by_entry[one.name].path, total)), total)
            except (OSError, UnicodeError):
                size = 0
            entries.append(StartEntry(one.name, "file", held[one.name], size))
    return StartPlan(harness, total, registry.limit, start_ceiling(harness), tuple(entries),
                     skipped)


def _nominal_shares(count: int, left: int, has_kept: list[bool], *,
                    has_text_before: bool) -> list[int]:
    """`left` characters split equally over `count` entries' plain texts as the start
    splits them: the first takes the remainder, and each later one, one with kept text
    (`has_kept`, by entry) and the first too when `has_text_before`, gives up the
    separator before its plain text."""
    share = max(0, left) // count if count else 0
    out: list[int] = []
    for i in range(count):
        held = share + (max(0, left) - share * count) if i == 0 else share
        if i or has_kept[i] or has_text_before:
            held = max(0, held - len(JOIN))
        out.append(held)
    return out


def _kept_shares(entries: list[str], kept_chars: Mapping[str, int],
                 total: int) -> dict[str, int]:
    """Each listed entry's kept characters as `share_out` would hold them: in list order,
    whole while they fit with the separator before each but the first entry's; one that
    passes holds at most what is left (the start cuts it on a line boundary, with its cut
    line, so a little less), and an entry with no room left holds none."""
    out: dict[str, int] = {}
    left = total
    for i, entry in enumerate(entries):
        want = max(0, int(kept_chars.get(entry) or 0))
        if not want:
            continue
        joined = len(JOIN) if i else 0
        held = min(want, max(0, left - joined))
        if held < want and not _cut_has_room(entry, held):
            held = 0
        if held:
            out[entry] = held
            left -= joined + held
    return out


def _file(entry: str) -> tuple[Path | None, str | None]:
    path = Path(entry).expanduser()
    if not path.is_absolute():
        return None, "not an absolute path; write it from / or ~"
    try:
        if not path.is_file():
            return None, "does not exist" if not path.exists() else "is not a file"
        if not os.access(path, os.R_OK):
            return None, "cannot be read"
    except OSError as exc:
        return None, f"cannot be read: {exc}"
    return path, None


def _program(entry: str) -> tuple[Path | None, str | None]:
    path = Path(entry[len(RUN):]).expanduser()
    if not path.is_absolute():
        return None, "not an absolute path; write it from / or ~"
    try:
        if not path.is_file():
            return None, "does not exist" if not path.exists() else "is not a file"
        if not os.access(path, os.X_OK):
            return None, "is not executable"
    except OSError as exc:
        return None, f"cannot be read: {exc}"
    return path, None


def _read_file(path: Path, most: int) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read(max(0, most) + 1)


#: The last line of a cut start text.
_CUT_LINE = "[turns: {entry} cut at {n} characters]"


def _cut_has_room(entry: str, holds: int) -> bool:
    """Whether `holds` characters leave room for any text beside `entry`'s cut line."""
    return holds - 1 - len(_CUT_LINE.format(entry=entry, n=holds)) > 0


def cut(text: str, holds: int, entry: str) -> str:
    """`text` as it fits in `holds` characters: whole, or cut on a line boundary where one
    exists, with the last line `[turns: <entry> cut at <n> characters]` (counted in)."""
    fitted, said = _fit(text, holds, entry)
    if said is not None:
        log.warning(*said)
    return fitted


def _fit(text: str, holds: int, entry: str) -> tuple[str, tuple | None]:
    """`cut`'s text, and the log line it says when it cuts or drops (format and
    arguments), or None when the text fits. Logs nothing."""
    if len(text) <= holds:
        return text, None
    if not _cut_has_room(entry, holds):
        return "", ("start context of %s dropped: its %d characters left no room for "
                    "the cut line", entry, holds)
    kept = text[:holds - 1 - len(_CUT_LINE.format(entry=entry, n=holds))]
    newline = kept.rfind("\n")
    if newline > 0:
        kept = kept[:newline]
    return (f"{kept}\n{_CUT_LINE.format(entry=entry, n=len(kept))}",
            ("start context of %s cut at %d characters (it had %d, it held %d)",
             entry, len(kept), len(text), holds))


@dataclass(frozen=True)
class SharePiece:
    """One answering entry's part of the start context, as `share_out` puts it in: its
    kept text and its plain text as they go in (either may be empty, cut or dropped), and
    the lengths they had before. The texts stay out of the `repr`."""

    entry: str
    kept: str = field(repr=False)
    plain: str = field(repr=False)
    kept_chars: int
    plain_chars: int
    #: The log lines `share_out` says for the kept text and for the plain text.
    kept_said: tuple | None = field(default=None, repr=False)
    plain_said: tuple | None = field(default=None, repr=False)


def share_pieces(answers: list[tuple[str, str | None]], total: int, *,
                 kept: Mapping[str, str] | None = None) -> list[SharePiece]:
    """What `share_out` works out, logging nothing: for each entry that answered, in list
    order, its piece. `share_out` joins the pieces' texts with `JOIN`."""
    kept = {entry: text for entry, text in (kept or {}).items() if text}
    answered = [(entry, text or None) for entry, text in answers
                if text or kept.get(entry)]
    if not answered:
        return []
    left = total
    kept_out: dict[str, str] = {}
    kept_said: dict[str, tuple | None] = {}
    for i, (entry, _) in enumerate(answered):
        if entry not in kept:
            continue
        joined = len(JOIN) if i else 0
        whole, kept_said[entry] = _fit(kept[entry], max(0, left - joined), entry)
        if whole:
            kept_out[entry] = whole
            left -= joined + len(whole)
    plain = sum(1 for _, text in answered if text)
    share = max(0, left) // plain if plain else 0
    carry = max(0, left) - share * plain
    pieces: list[SharePiece] = []
    placed = False
    for entry, text in answered:
        whole = kept_out.get(entry, "")
        placed = placed or bool(whole)
        fitted, said = "", None
        if text:
            holds = share + carry
            if placed:
                holds -= len(JOIN)
            fitted, said = _fit(text, max(0, holds), entry)
            carry = max(0, holds - len(fitted))
            placed = placed or bool(fitted)
        pieces.append(SharePiece(entry, whole, fitted, len(kept.get(entry, "")),
                                 len(text or ""), kept_said.get(entry), said))
    return pieces


def share_out(answers: list[tuple[str, str | None]], total: int, *,
              kept: Mapping[str, str] | None = None) -> str | None:
    """Join the entries' answers, in list order, within `total` characters.

    `kept` maps an entry to its kept text (`KeptText`), which goes in the entry's place
    ahead of its plain text. Kept texts are accounted first: in list order, each takes
    its whole length off the total, with the separator before it when its entry is not
    the first that answered, and is cut only when the kept texts together pass the
    total. What is left is shared over the entries' plain texts: a silent entry (None or
    empty) takes no room, each entry with plain text holds an equal share of it plus
    what the plain answers before it left, and the separator before a plain text (from
    the entry before, or from the entry's own kept text) comes out of its share."""
    pieces = share_pieces(answers, total, kept=kept)
    for piece in pieces:
        if piece.kept_said is not None:
            log.warning(*piece.kept_said)
    for piece in pieces:
        if piece.plain_said is not None:
            log.warning(*piece.plain_said)
    parts = [text for piece in pieces for text in (piece.kept, piece.plain) if text]
    return JOIN.join(parts) if parts else None


# -- asking ------------------------------------------------------------------------------

#: Called after each listener call, in its thread: `(listener, event) -> None`.
After = Callable[[Listener, SessionEvent], None]


def ask(registry: Registry, event: SessionEvent, wait_s: float, *,
        wait: bool = False, after: After | None = None,
        reply_text_listeners: Iterable[int] | None = None) -> str | None:
    """Ask every listener that names `event.event`, bounded together by `wait_s`.

    A `ready` or `start` event is the start moment: every `ready` row is told, and the
    start list's entries are asked; the result is the start context, or None. For
    `prompt` or `stop`, the texts joined in module-name order, or None. For `load`,
    `turn` and `gone` the answers are ignored and this returns None at once, the calls
    running on, unless `wait` asks it to wait for them up to `wait_s` too (the endpoint's
    own end, so a `gone` call is not cut off by the process exiting). `after`, when given,
    is called in each listener's thread once its call returned (the endpoint reads floors
    there). When `reply_text_listeners` is given (the `id()`s of rows that asked for
    `reply_text`), every other row gets `reply_text` None.
    """
    if event.event in ("ready", "start"):
        return _start(registry, event, wait_s, after)
    chosen = registry.naming(event.event)
    if not chosen:
        return None
    if reply_text_listeners is None:
        answers, done, threads = _launch(chosen, event, after)
    else:
        answers, done, threads = _launch(chosen, event, after,
                                         reply_text_listeners=reply_text_listeners)
    context = event.event in CONTEXT_EVENTS
    if not (context or wait):
        return None
    _join(threads, wait_s)
    if not context:
        return None
    texts = [t for t in (_text(ls, event, answers[i], done=done[i], wait_s=wait_s)
                         for i, ls in enumerate(chosen)) if t]
    return JOIN.join(texts) if texts else None


def ask_prompt(registry: Registry, event: SessionEvent, wait_s: float, *,
               after: After | None = None) -> tuple[str | None, list[Fired]]:
    """Ask the `prompt` rows, as `ask` does, and also read the children they fired: a row
    may answer text, a `Fired`, or a list of both. Returns the texts joined in
    module-name order, or None, and every `Fired` in that order."""
    chosen = registry.naming(event.event)
    if not chosen:
        return None, []
    answers, done, threads = _launch(chosen, event, after)
    _join(threads, wait_s)
    texts: list[str] = []
    fired: list[Fired] = []
    for i, ls in enumerate(chosen):
        items = answers[i] if done[i] and isinstance(answers[i], (list, tuple)) \
            else [answers[i]]
        for item in items:
            if done[i] and isinstance(item, Fired):
                fired.append(item)
                continue
            text = _text(ls, event, item, done=done[i], wait_s=wait_s)
            if text:
                texts.append(text)
    return (JOIN.join(texts) if texts else None), fired


def _start(registry: Registry, event: SessionEvent, wait_s: float,
           after: After | None = None) -> str | None:
    ready = registry.naming("ready")
    if ready:
        _launch(ready, replace(event, event="ready"), after)
    if is_claude_fork(event):
        return None
    the_plan = plan(registry)
    for entry, why in the_plan.skipped:
        if is_file_entry(entry) or is_run_entry(entry):
            _log_once(registry, entry, why)
    # The list's entries in its order, then the modules it does not name, by name.
    asked = the_plan.entries + the_plan.unlisted
    if not asked and not registry.constant_lines():
        return None
    start = replace(event, event="start")
    rows = [ls for e in asked for ls in e.rows]
    raised = [False] * len(rows)
    answers, done, threads = (_launch(rows, start, after, raised=raised) if rows
                              else ([], [], []))
    ran: dict[str, str | None] = {}
    threads += [_run_thread(registry, e, start, wait_s, ran) for e in the_plan.entries
                if e.program is not None]
    total = start_total(registry, event.harness)
    files: dict[str, str | None] = {}
    for e in the_plan.entries:
        if e.path is not None:
            try:
                files[e.entry] = _read_file(e.path, total)
            except (OSError, UnicodeError) as exc:
                files[e.entry] = None
                _log_once(registry, e.entry, f"it cannot be read: {exc}")
    constants = registry.constant_lines()
    _join(threads, wait_s)
    said = {id(ls): _start_answer(ls, start, answers[i], done=done[i], wait_s=wait_s)
            for i, ls in enumerate(rows)}
    at_row = {id(ls): i for i, ls in enumerate(rows)}
    # Each entry of the list that answered, as (its characters before any cut, its kept
    # ones), for the record of this start's sizes; one that failed or was late is left out.
    sizes: dict[str, tuple[int, int]] = {}
    # An entry that is off was asked and waited for like the rest; only its text is dropped.
    text_off = start_text_off(event.env)
    on_list = len(the_plan.entries)
    parts: list[StartSaid] = []
    for at_entry, e in enumerate(asked):
        kept_joined = line = ""
        if e.path is not None:
            text = files.get(e.entry)
            answered = text is not None
        elif e.program is not None:
            text = ran.get(e.entry)
            answered = e.entry in ran
        else:
            kept_joined = JOIN.join(t for ls in e.rows for t in said[id(ls)][0])
            text = JOIN.join(t for ls in e.rows for t in said[id(ls)][1]) or None
            line = next((t for ls in e.rows for t in said[id(ls)][2]), "")
            answered = all(done[at_row[id(ls)]] and not raised[at_row[id(ls)]]
                           for ls in e.rows)
        if answered and at_entry < on_list:
            sizes[e.entry] = (len(kept_joined) + len(text or ""), len(kept_joined))
        if e.entry in text_off:
            continue
        parts.append(StartSaid(e.entry, listed=at_entry < on_list, kept=kept_joined,
                               plain=text or "", line=line or constants.get(e.entry, "")))
    parts = _with_constants(parts, constants, registry.start_order(), text_off)
    context = _share_start(parts, total)
    listed = [e.entry for e in the_plan.entries] + [entry for entry, _ in the_plan.skipped]
    start_sizes.record_later(event.harness, event.cwd, sizes, listed)
    return context


#: The first line of the block of package lines.
BLOCK_HEADER = "Moxi packages here (moxi help NAME lists a package's commands):"
#: One package's line in the block.
_BLOCK_LINE = "- {name}: {line}"
#: What each line of a package's facts starts with under its line.
_FACT_INDENT = "  "


@dataclass(frozen=True)
class StartSaid:
    """What one entry gives a start, once the names that are off are dropped: a listed
    entry (a package, a file or a program) or a package the list does not name. `kept` is
    its kept text, `plain` its plain text and `line` its line in the block, the one its
    row answered (`Line`) or else the constant it announces; "" for none of a kind."""

    name: str
    listed: bool
    kept: str = field(default="", repr=False)
    plain: str = field(default="", repr=False)
    line: str = field(default="", repr=False)


def _with_constants(parts: list[StartSaid], constants: Mapping[str, str],
                    order: tuple[str, ...], text_off: frozenset[str]) -> list[StartSaid]:
    """`parts` with one more for each package that announces a constant line and has no
    `start` row that was asked: a listed one at its place among the list's entries, the
    others among the unlisted ones, by name. A name in `text_off` gives none."""
    have = {part.name for part in parts}
    more = [name for name in constants if name not in have and name not in text_off]
    if not more:
        return parts
    place = {name: i for i, name in reversed(list(enumerate(order)))}
    listed = [part for part in parts if part.listed]
    listed += [StartSaid(name, listed=True, line=constants[name])
               for name in more if name in place]
    # Stable, so entries the list names twice or skips keep their order.
    listed.sort(key=lambda part: place.get(part.name, len(order)))
    unlisted = [part for part in parts if not part.listed]
    unlisted += [StartSaid(name, listed=False, line=constants[name])
                 for name in more if name not in place]
    return listed + sorted(unlisted, key=lambda part: part.name)


def _facts(text: str) -> str:
    """A package's plain text as the facts under its line: each line that holds
    something, indented, with single line breaks."""
    return "\n".join(_FACT_INDENT + line.rstrip() for line in text.splitlines()
                     if line.strip())


def _block(lines: list[tuple[str, str]], facts: Mapping[str, str]) -> str:
    """The block of package lines: the header, then each package's line in the order
    given, its facts (as `_facts` wrote them) under it. "" with no line."""
    if not lines:
        return ""
    out = [BLOCK_HEADER]
    for name, line in lines:
        out.append(block_line(name, line))
        if facts.get(name):
            out.append(facts[name])
    return "\n".join(out)


#: The line that names the packages a start had no room for.
_NO_ROOM_LINE = "[turns: no room for {names}; moxi help NAME shows each]"


@dataclass(frozen=True)
class _ByItself:
    """What comes by itself as it fits in a room: the unlisted packages' own entries as
    shared, the lines that are in, their facts as shared, and the packages that got no
    room at all or whose line is out."""

    own: tuple[SharePiece, ...] = ()
    lines: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    facts: tuple[SharePiece, ...] = ()
    lost: tuple[str, ...] = ()


def _by_itself(own: list[tuple[str, str]], lines: list[tuple[str, str]],
               facts: Mapping[str, str], room: int, *,
               has_text_before: bool) -> _ByItself:
    """Share `room` characters over what comes by itself. First the own entries, which
    share it among themselves as `share_pieces` shares a start. Then the lines with the
    block's header, each whole in the order given: where they don't all fit, lines are
    left out from the last one back, and with no line in there is no block. Then the
    facts of the lines that are in, which share the rest as `share_pieces` does. The
    separator before the first part comes out of the room when `has_text_before`."""
    pieces = share_pieces(own, room - (len(JOIN) if has_text_before else 0)) if own else []
    texts = [piece.plain for piece in pieces if piece.plain]
    lost = [piece.entry for piece in pieces if not piece.plain]
    left = room - len(JOIN.join(texts)) - (len(JOIN) if has_text_before and texts else 0)
    if has_text_before or texts:
        left -= len(JOIN)
    held = len(BLOCK_HEADER)
    into: list[tuple[str, str]] = []
    for name, line in lines:
        more = 1 + len(block_line(name, line))
        if held + more > left:
            break
        held += more
        into.append((name, line))
    lost += [name for name, _ in lines[len(into):]]
    under = [(name, facts[name]) for name, _ in into if facts.get(name)]
    # A fact's line break before it is one character; `share_pieces` counts a separator
    # of two between entries, so the facts never take more than is left.
    shared = share_pieces(under, left - held - 1) if under else []
    return _ByItself(tuple(pieces), tuple(into), tuple(shared), tuple(lost))


def _no_room_line(names: Iterable[str]) -> str:
    return _NO_ROOM_LINE.format(names=", ".join(sorted(names)))


def block_line(name: str, line: str) -> str:
    """A package's line as it stands in the block of package lines."""
    return _BLOCK_LINE.format(name=name, line=line)


@dataclass(frozen=True)
class StartShared:
    """A start's parts as `share_start_pieces` fits them in the room: `ahead` the
    unlisted packages' kept text that is in, `pieces` the listed entries' pieces, `rest`
    what comes by itself, `no_room` the line that names the packages with no room ("" for
    none, or where it does not fit) and `lost` those packages, whether the line is in or
    not. `listed` names the listed parts in order and `block_at` the listed entry the
    block of lines stands ahead of, None for last. `said` holds the log lines of the cuts
    and of what was left out, each a format and its arguments, or None."""

    ahead: tuple[SharePiece, ...] = ()
    pieces: tuple[SharePiece, ...] = ()
    rest: _ByItself = _ByItself()
    no_room: str = field(default="", repr=False)
    lost: tuple[str, ...] = ()
    listed: tuple[str, ...] = ()
    block_at: str | None = None
    said: tuple[tuple | None, ...] = field(default=(), repr=False)

    def texts(self) -> list[str]:
        """The start's texts in their order; joined with `JOIN` they are the start
        context."""
        block = _block(list(self.rest.lines),
                       {piece.entry: piece.plain for piece in self.rest.facts if piece.plain})
        by_entry = {piece.entry: piece for piece in self.pieces}
        out = [piece.kept for piece in self.ahead]
        for name in self.listed:
            if block and name == self.block_at:
                out.append(block)
            piece = by_entry.get(name)
            if piece is not None:
                out += [text for text in (piece.kept, piece.plain) if text]
        out += [piece.plain for piece in self.rest.own if piece.plain]
        if block and self.block_at is None:
            out.append(block)
        if self.no_room:
            out.append(self.no_room)
        return out

    def chars(self) -> int:
        """The start context's length, separators included; 0 for none."""
        return len(JOIN.join(self.texts()))

    def chars_of(self, name: str) -> int:
        """What the entry or package `name` has in the start, in characters: its kept
        and plain text, with the separator between the two where a listed entry has
        both, its line as the block writes it and its facts as they stand under it. The
        block's header, its line breaks and the separators between entries are no
        one's."""
        held = 0
        for piece in self.pieces:
            if piece.entry == name:
                held += len(piece.kept) + len(piece.plain) + (
                    len(JOIN) if piece.kept and piece.plain else 0)
        held += sum(len(piece.kept) for piece in self.ahead if piece.entry == name)
        held += sum(len(piece.plain) for piece in self.rest.own + self.rest.facts
                    if piece.entry == name)
        held += sum(len(block_line(name, line)) for package, line in self.rest.lines
                    if package == name)
        return held


def share_start_pieces(parts: list[StartSaid], total: int) -> StartShared:
    """What `_share_start` works out for `parts`, in list order and then by name, within
    `total` characters, logging nothing. A package's line goes into the block of lines.
    A listed package's plain text stays its own entry at its place; plain text an
    unlisted package gives beside a line stands under the line as its facts, and without
    a line is an entry of its own. The block stands at the place of the first listed
    package with a line, and last where the list names none.

    The room goes in four steps. Kept text first and whole: an unlisted package's stands
    ahead of everything, and takes its room off the total after the listed entries' kept
    text has its own. Then the listed entries, shared by `share_pieces` over what the
    unlisted kept text left, with nothing that comes by itself counted: with no unlisted
    kept text that is the whole total, as on a start with no unlisted package and no
    line. Then what comes by itself, from what the listed entries left (`_by_itself`).
    Last the line that names each package of the third step with no room at all or with
    its line out: it is there only when there is such a package, and its room comes off
    the third step's before that step shares. Where the listed entries left less than
    the line needs, it is left out, and the third step shares all that is left."""
    listed = [part for part in parts if part.listed]
    unlisted = [part for part in parts if not part.listed]
    answers: list[tuple[str, str | None]] = [(part.name, part.plain or None)
                                             for part in listed]
    kept = {part.name: part.kept for part in listed if part.kept}
    lines = [(part.name, part.line) for part in parts if part.line]
    facts = {part.name: _facts(part.plain) for part in unlisted if part.line and part.plain}
    own = [(part.name, part.plain) for part in unlisted if part.plain and not part.line]
    said: list[tuple | None] = []
    # Step 1, for the unlisted packages: their kept text, whole while it fits beside the
    # listed entries' kept text.
    ahead: list[SharePiece] = []
    unlisted_kept = {part.name: part.kept for part in unlisted if part.kept}
    if unlisted_kept:
        holds = [piece.kept for piece in share_pieces(answers, total, kept=kept)
                 if piece.kept]
        room = total - len(JOIN.join(holds)) - (len(JOIN) if holds else 0)
        for piece in share_pieces([(name, None) for name in unlisted_kept], room,
                                  kept=unlisted_kept):
            said.append(piece.kept_said)
            if piece.kept:
                ahead.append(piece)
    taken = len(JOIN.join(piece.kept for piece in ahead)) + len(JOIN) if ahead else 0
    # Steps 1 and 2 for the list's entries.
    pieces = share_pieces(answers, total - taken, kept=kept)
    said += [piece.kept_said for piece in pieces] + [piece.plain_said for piece in pieces]
    out = [piece.kept for piece in ahead] + [text for piece in pieces
                                             for text in (piece.kept, piece.plain) if text]
    left = total - len(JOIN.join(out))
    # Steps 3 and 4.
    rest = _by_itself(own, lines, facts, left, has_text_before=bool(out))
    no_room = ""
    names = set(rest.lost)
    while names:
        line = _no_room_line(names)
        if len(line) + (len(JOIN) if out else 0) > left:
            break
        tried = _by_itself(own, lines, facts, left - len(line) - len(JOIN),
                           has_text_before=bool(out))
        if set(tried.lost) <= names:
            rest = tried
            no_room = _no_room_line(tried.lost) if tried.lost else ""
            break
        names |= set(tried.lost)
    if rest.lost:
        said.append(("start context has no room for %s%s", ", ".join(sorted(rest.lost)),
                     "" if no_room else ", nor for the line that names them"))
    said += [piece.plain_said for piece in rest.own + rest.facts]
    return StartShared(tuple(ahead), tuple(pieces), rest, no_room,
                       tuple(sorted(rest.lost)), tuple(part.name for part in listed),
                       next((part.name for part in listed if part.line), None), tuple(said))


def _share_start(parts: list[StartSaid], total: int) -> str | None:
    """The start context of `parts` within `total` characters, as `share_start_pieces`
    fits them, with its cuts and what it left out logged."""
    shared = share_start_pieces(parts, total)
    for line in shared.said:
        if line is not None:
            log.warning(*line)
    out = shared.texts()
    return JOIN.join(out) if out else None


def _start_answer(listener: Listener, event: SessionEvent, answer: object, *, done: bool,
                  wait_s: float) -> tuple[list[str], list[str], list[str]]:
    """A `start` row's answer as its kept texts, its plain texts and its lines: text, a
    `KeptText`, a `Line`, or a list of them. Anything else in it counts as no answer, as
    `_text` says. A `Line` is read as one line, and one with no text gives none."""
    if not done or not isinstance(answer, (list, tuple)):
        items: list[object] = [answer]
    else:
        items = list(answer)
    kept: list[str] = []
    plain: list[str] = []
    lines: list[str] = []
    for item in items:
        if done and isinstance(item, KeptText):
            if isinstance(item.text, str) and item.text:
                kept.append(item.text)
            continue
        if done and isinstance(item, Line):
            if _one_line(item.text):
                lines.append(_one_line(item.text))
            continue
        text = _text(listener, event, item, done=done, wait_s=wait_s)
        if text:
            plain.append(text)
    return kept, plain, lines


def is_claude_fork(event: SessionEvent) -> bool:
    """Whether `event` is a Claude Code fork's start: the session carries its parent's
    conversation, so no start entry is asked."""
    return event.harness == "claude" and event.source == FORK_SOURCE


def _log_once(registry: Registry, entry: str, why: str) -> None:
    if entry not in registry._logged:
        registry._logged.add(entry)
        log.warning("start list entry %s adds nothing: %s", entry, why)


def _run_thread(registry: Registry, e: Entry, event: SessionEvent, wait_s: float,
                ran: dict[str, str | None]) -> threading.Thread:
    t = threading.Thread(target=_run, args=(registry, e, event, wait_s, ran),
                         name=f"turns-run-{e.program.name}", daemon=True)
    t.start()
    return t


def _run(registry: Registry, e: Entry, event: SessionEvent, wait_s: float,
         ran: dict[str, str | None]) -> None:
    """Run a run entry's program within `wait_s`; its text goes in `ran` on exit 0."""
    stdin = json.dumps({"harness": event.harness, "session_id": event.session_id,
                        "source": event.source, "cwd": event.cwd}).encode()
    group = ({"process_group": 0} if os.name == "posix"
             else {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)})
    cwd = event.cwd if event.cwd and os.path.isdir(event.cwd) else None
    try:
        proc = subprocess.Popen([str(e.program), event.source or ""], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env=dict(event.env) or dict(os.environ), cwd=cwd, **group)
    except OSError as exc:
        _log_once(registry, e.entry, f"it cannot start: {exc}")
        return
    try:
        out, _ = proc.communicate(stdin, timeout=max(0.0, wait_s))
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        _log_once(registry, e.entry, _past_bound(proc.returncode, wait_s))
        return
    if proc.returncode != 0:
        _log_once(registry, e.entry, f"it exited with {proc.returncode}")
        return
    try:
        text = out.decode("utf-8")
    except UnicodeDecodeError:
        _log_once(registry, e.entry, "its output is not UTF-8")
        return
    ran[e.entry] = text or None


def _past_bound(code: int | None, wait_s: float) -> str:
    """Why a run entry still read at the bound adds nothing, from its exit code after the
    kill. A program can exit while a process it started still holds its stdout open: turns
    never sees the output close, and the entry's text is dropped."""
    ms = int(wait_s * 1000)
    if code == 0:
        return (f"it exited, but its output stayed open past {ms} ms "
                "(a process it started still holds it)")
    if os.name == "posix" and code is not None and code > 0:
        return (f"it exited with {code}, and its output stayed open past {ms} ms "
                "(a process it started still holds it)")
    return f"it ran past {ms} ms and was stopped"


def _kill_group(proc: subprocess.Popen) -> None:
    """Kill `proc`'s process group, and stop reading it: a child that left the group may
    still hold its output open. On Windows `communicate` reads stdout in a thread of its
    own, which holds the pipe's lock until a read returns, so closing it here would wait
    for the last process holding it; that thread closes it itself when the pipe ends."""
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except OSError:
        pass
    proc.wait()
    for pipe in (proc.stdin, proc.stdout) if os.name == "posix" else (proc.stdin,):
        try:
            if pipe is not None:
                pipe.close()
        except OSError:
            pass


def _launch(chosen: list[Listener], event: SessionEvent, after: After | None = None, *,
            reply_text_listeners: Iterable[int] | None = None,
            raised: list[bool] | None = None):
    """Start one thread per row of `chosen`. `raised`, when given, is marked true at a
    row's index when its call raises."""
    answers: list[object] = [None] * len(chosen)
    done = [False] * len(chosen)
    allowed = None if reply_text_listeners is None else frozenset(reply_text_listeners)
    # Each call gets its own copy of the environment, so no listener changes another's.
    threads = [threading.Thread(
        target=_call,
        args=(ls,
              replace(event, env=dict(event.env),
                      reply_text=event.reply_text
                      if allowed is None or id(ls) in allowed else None),
              answers, done, i, after, raised),
        name=f"turns-listener-{ls.module}", daemon=True)
               for i, ls in enumerate(chosen)]
    for t in threads:
        t.start()
    return answers, done, threads


def _join(threads: list[threading.Thread], wait_s: float) -> None:
    deadline = time.monotonic() + max(0.0, wait_s)
    for t in threads:
        t.join(max(0.0, deadline - time.monotonic()))


def _text(listener: Listener, event: SessionEvent, answer: object, *, done: bool,
          wait_s: float) -> str | None:
    if not done:
        log.warning("listener %s (%s) did not answer %s within %d ms; it counts as "
                    "no answer", listener.module, listener.target, event.event,
                    int(wait_s * 1000))
        return None
    if answer is None:
        return None
    if not isinstance(answer, str):
        log.warning("listener %s (%s) answered %s with a %s, not text; it counts as "
                    "no answer", listener.module, listener.target, event.event,
                    type(answer).__name__)
        return None
    return answer or None


def _call(listener: Listener, event: SessionEvent, answers: list, done: list,
          i: int, after: After | None = None, raised: list[bool] | None = None) -> None:
    try:
        answers[i] = listener.function()(event)
    except Exception as exc:  # noqa: BLE001 - a broken listener costs its own answer
        log.warning("listener %s (%s) raised at %s: %s: %s; it counts as no answer",
                    listener.module, listener.target, event.event, type(exc).__name__, exc)
        answers[i] = None
        if raised is not None:
            raised[i] = True
    done[i] = True
    _after(after, listener, event)


def _after(after: After | None, listener: Listener, event: SessionEvent) -> None:
    if after is None:
        return
    try:
        after(listener, event)
    except Exception:  # noqa: BLE001 - the hook's fault is never the listener's
        log.exception("after the call of listener %s (%s)", listener.module, listener.target)


# -- after-tool rows ----------------------------------------------------------------------

def after_rows(registry: Registry) -> dict[str, Listener]:
    """The rows naming `after-tool`, by id, in module-name order then each module's own.
    A row's id is its target; a second row with the same target gets `#2`, and so on."""
    rows: dict[str, Listener] = {}
    for ls in registry.naming(AFTER_TOOL):
        rid, n = ls.target, 1
        while rid in rows:
            n += 1
            rid = f"{ls.target}#{n}"
        rows[rid] = ls
    return rows


class _Lane:
    """One after-tool row's threads: at most `AFTER_WORKERS`, each a daemon pulling
    jobs. `running` holds each admitted job's bound until its call (and the row's floor
    read after it) returns. Every field is guarded by the asker's condition."""

    def __init__(self, row_id: str):
        self.id = row_id
        self.running: dict[int, float] = {}
        self.threads = 0
        self.idle = 0
        self.jobs: queue.SimpleQueue = queue.SimpleQueue()

    def free(self) -> bool:
        return len(self.running) < AFTER_WORKERS

    def hung(self, now: float) -> bool:
        return not self.free() and all(d <= now for d in self.running.values())

    def next_hang(self, now: float) -> float | None:
        later = [d for d in self.running.values() if d > now]
        return min(later) if later else None


class AfterTool:
    """One endpoint's after-tool rows, each on a lane of its own (the rule above).

    An asked event's `tool_input`, `tool_response` and `tool_io_dropped` reach only the
    rows whose `tools` name its tool; every other row's event has all three None. A
    dropped pair a row names is logged once per row and counted in `dropped`.

    `after` is called in the row's thread once its listener returned, before the thread
    is free again; `clock` stands in for `time.monotonic` (tests)."""

    def __init__(self, rows: Mapping[str, Listener], wait_s: float, *,
                 after: After | None = None, clock: Callable[[], float] = time.monotonic):
        self.rows = dict(rows)
        self.wait_s = max(0.0, wait_s)
        self._after = after
        self._clock = clock
        self._cond = threading.Condition()
        self._lanes = {rid: _Lane(rid) for rid in self.rows}
        self._jobs = itertools.count(1)
        self._said: set[tuple[str, str]] = set()
        self._dropped: dict[str, int] = {}
        self._closed = False

    @property
    def io_tools(self) -> tuple[str, ...]:
        """The tools some row names, sorted: the calls whose input and result the
        harness forwards."""
        return tuple(sorted(set().union(*(ls.tools for ls in self.rows.values()))))

    def dropped(self) -> dict[str, int]:
        """For each row that has had one, how many calls of a tool it names came without
        their input and result because they would not fit a message."""
        with self._cond:
            return dict(self._dropped)

    def ask(self, event: SessionEvent, ids: Iterable[str] | None = None, *,
            reply_text_rows: Iterable[str] | None = None) -> str | None:
        """Ask the rows `ids` names (every row when None) about one tool call, bounded
        together by `wait_s` from now. Returns their texts joined, or None. An id that
        names no row is skipped. When `reply_text_rows` is given, only the row ids it
        names keep `event.reply_text`; every other row gets None. Never raises."""
        t0 = self._clock()
        deadline = t0 + self.wait_s
        wanted = None if ids is None else set(i for i in ids if isinstance(i, str))
        chosen = [rid for rid in self.rows if wanted is None or rid in wanted]
        if not chosen:
            return None
        reply_allowed = None if reply_text_rows is None else frozenset(reply_text_rows)
        futures: dict[str, concurrent.futures.Future] = {}
        with self._cond:
            if self._closed:
                return None
            pending = list(chosen)
            while pending:
                now = self._clock()
                for rid in list(pending):
                    lane = self._lanes[rid]
                    if lane.free():
                        futures[rid] = self._start(
                            lane, self.rows[rid], event, deadline,
                            keep_reply_text=reply_allowed is None or rid in reply_allowed)
                        pending.remove(rid)
                    elif deadline <= now or lane.hung(now):
                        self._say(rid, "busy", f"every thread of after-tool row {rid} was "
                                  "still busy with earlier calls; it was skipped for a call")
                        pending.remove(rid)
                if not pending:
                    break
                wake = [deadline]
                for rid in pending:
                    nxt = self._lanes[rid].next_hang(now)
                    if nxt is not None:
                        wake.append(nxt)
                self._cond.wait(max(0.0, min(wake) - now) + 0.001)
        texts: list[str] = []
        for rid in chosen:
            future = futures.get(rid)
            if future is None:
                continue
            try:
                text = future.result(timeout=max(0.0, deadline - self._clock()))
            except concurrent.futures.TimeoutError:
                self._say(rid, "late", f"after-tool row {rid} did not answer within "
                          f"{int(self.wait_s * 1000)} ms; it adds nothing")
                continue
            if text:
                texts.append(text)
        return JOIN.join(texts) if texts else None

    def _start(self, lane: _Lane, listener: Listener, event: SessionEvent,
               deadline: float, *, keep_reply_text: bool = True) -> concurrent.futures.Future:
        """Under the condition: admit one job on `lane` and hand it to a thread."""
        job = next(self._jobs)
        lane.running[job] = deadline
        future: concurrent.futures.Future = concurrent.futures.Future()
        reply_text = event.reply_text if keep_reply_text else None
        if event.tool is not None and event.tool in listener.tools:
            if event.tool_io_dropped:
                self._dropped[lane.id] = self._dropped.get(lane.id, 0) + 1
                if (lane.id, "dropped") not in self._said:
                    self._said.add((lane.id, "dropped"))
                    log.warning("after-tool row %s got a call of %s without its input and "
                                "result: they would not fit a message", lane.id, event.tool)
            row_event = replace(event, env=dict(event.env), deadline=deadline,
                                reply_text=reply_text)
        else:
            row_event = replace(event, env=dict(event.env), deadline=deadline,
                                tool_input=None, tool_response=None, tool_io_dropped=None,
                                reply_text=reply_text)
        lane.jobs.put((job, listener, row_event, future))
        if lane.idle == 0 and lane.threads < AFTER_WORKERS:
            lane.threads += 1
            lane.idle += 1
            threading.Thread(target=self._work, args=(lane,), daemon=True,
                             name=f"turns-after-tool-{listener.module}").start()
        lane.idle -= 1
        return future

    def _work(self, lane: _Lane) -> None:
        while True:
            item = lane.jobs.get()
            if item is None:
                return
            job, listener, event, future = item
            try:
                answer = listener.function()(event)
            except BaseException as exc:  # noqa: BLE001 - a row's fault adds nothing
                self._say(lane.id, "raise", f"after-tool row {lane.id} raised "
                          f"{type(exc).__name__}: {exc}; it adds nothing")
                answer = None
            if answer is not None and not isinstance(answer, str):
                self._say(lane.id, "type", f"after-tool row {lane.id} answered a "
                          f"{type(answer).__name__}, not text; it adds nothing")
                answer = None
            if not future.done():
                future.set_result(answer or None)
            _after(self._after, listener, event)
            with self._cond:
                lane.running.pop(job, None)
                lane.idle += 1
                self._cond.notify_all()

    def _say(self, rid: str, kind: str, text: str) -> None:
        with self._cond:
            if (rid, kind) in self._said:
                return
            self._said.add((rid, kind))
        log.warning("%s", text)

    def close(self) -> None:
        """Take no more asks; let idle threads go. A hung row's thread is a daemon."""
        with self._cond:
            if self._closed:
                return
            self._closed = True
            for lane in self._lanes.values():
                for _ in range(lane.threads):
                    lane.jobs.put(None)
            self._cond.notify_all()


#: The sources of a `ready` that always begin a floor read of their own: a compaction or a
#: clear can change what a floor function answers, and a read already running for an
#: earlier call began before it.
CYCLE_READY_SOURCES = ("compact", "clear")


class _Read:
    """One floor read in flight: its thread, its bound and, once done, its value."""

    def __init__(self, deadline: float):
        self.deadline = deadline
        self.done = threading.Event()
        self.value = 0


class Floors:
    """Each after-tool row's current floor, read as the rule above says. `send(values)`
    is told the whole map, `{row id: tokens}`, each time a value changes, in the order
    the changes were made."""

    def __init__(self, rows: Mapping[str, Listener], wait_s: float, *,
                 send: Callable[[dict[str, int]], None] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.rows = dict(rows)
        self.wait_s = max(0.0, wait_s)
        self._send = send
        self._clock = clock
        self._lock = threading.Lock()
        self._values = {rid: 0 for rid in self.rows}
        self._by_listener = {id(ls): rid for rid, ls in self.rows.items() if ls.floor}
        self._reads: dict[str, _Read] = {}
        self._said: set[tuple[str, str]] = set()

    @property
    def has_floor(self) -> bool:
        """Some row has a floor function."""
        return bool(self._by_listener)

    def values(self) -> dict[str, int]:
        with self._lock:
            return dict(self._values)

    def after_call(self, listener: Listener, event: SessionEvent) -> None:
        """A row's listener was called: read its floor again."""
        rid = self._by_listener.get(id(listener))
        if rid is None:
            return
        read, late = self._begin(rid, event)
        self._set({rid: (read, self._finish(rid, read, late=late))})

    def refresh(self, event: SessionEvent) -> None:
        """Read every floor again (a `ready`), together, under one bound."""
        reads = {rid: self._begin(rid, event) for rid in self._by_listener.values()}
        if reads:
            self._set({rid: (read, self._finish(rid, read, late=late))
                       for rid, (read, late) in reads.items()})

    def _begin(self, rid: str, event: SessionEvent) -> tuple[_Read, bool]:
        """The read of `rid` to wait for, and whether it already runs past its bound (it
        then reads 0): the one already running inside its bound, else a new one. A
        `compact` or `clear` `ready` always begins a new one, and the row reads 0 until
        it answers."""
        now = self._clock()
        own = (event.event == "ready"
               and getattr(event, "source", None) in CYCLE_READY_SOURCES)
        with self._lock:
            running = self._reads.get(rid)
            if not own and running is not None and not running.done.is_set():
                return running, running.deadline <= now
            read = self._reads[rid] = _Read(now + self.wait_s)
        if own:
            self._set({rid: (read, 0)})
        listener = self.rows[rid]
        threading.Thread(target=self._read, args=(rid, listener, replace(
            event, env=dict(event.env)), read), daemon=True,
            name=f"turns-floor-{listener.module}").start()
        return read, False

    def _read(self, rid: str, listener: Listener, event: SessionEvent, read: _Read) -> None:
        try:
            value = listener.floor_function()(event)
            if isinstance(value, bool) or not isinstance(value, int):
                self._say(rid, "type", f"answered a {type(value).__name__}, not a token count")
                value = 0
        except BaseException as exc:  # noqa: BLE001 - a floor's fault reads 0
            self._say(rid, "raise", f"raised {type(exc).__name__}: {exc}")
            value = 0
        read.value = max(0, value)
        read.done.set()

    def _finish(self, rid: str, read: _Read, *, late: bool) -> int:
        if late:
            self._say(rid, "late", "is still running from an earlier read")
            return 0
        if not read.done.wait(max(0.0, read.deadline - self._clock())):
            self._say(rid, "late", f"took longer than {int(self.wait_s * 1000)} ms")
            return 0
        return read.value

    def _set(self, new: dict[str, tuple[_Read, int]]) -> None:
        """Take each row's value from its read, unless a newer read has begun for the row
        since. A change is handed to `send` after this lock is released."""
        snapshot: dict[str, int] | None = None
        with self._lock:
            new = {rid: value for rid, (read, value) in new.items()
                   if self._reads.get(rid) is read}
            changed = builtins.any(self._values.get(rid) != v for rid, v in new.items())
            self._values.update(new)
            if changed and self._send is not None:
                snapshot = dict(self._values)
        if snapshot is not None:
            try:
                self._send(snapshot)
            except Exception:  # noqa: BLE001 - a send's fault costs the line
                log.exception("the floors could not be sent")

    def _say(self, rid: str, kind: str, what: str) -> None:
        with self._lock:
            if (rid, kind) in self._said:
                return
            self._said.add((rid, kind))
        log.warning("the floor of after-tool row %s %s; it reads 0", rid, what)


__all__ = ["GROUP", "EVENTS", "RESERVED", "OPTIONS", "CONTEXT_EVENTS", "JOIN",
           "Asked", "asked", "LINE_KIND", "SKIPPED_LEFT_OUT", "SKIPPED_LISTED_ONLY",
           "StartSaid", "StartShared", "block_line", "share_pieces", "share_start_pieces",
           "AFTER_WORKERS", "AFTER_TOOL", "START_CEILINGS", "DEFAULT_CEILING", "SMALLEST_START_CHARS",
           "START_TEXT_OFF_ENV", "start_text_off",
           "Listener",
           "Broken", "Notice", "Registry", "Entry", "Plan", "SessionEvent", "After",
           "default_order", "start_ceiling", "load", "plan", "is_file_entry", "cut",
           "share_out", "ask", "after_rows", "AfterTool", "Floors", "CYCLE_READY_SOURCES",
           "FORK_SOURCE", "is_claude_fork", "prompt_wait_ms", "recent_turns_wanted",
           "reply_text_wanted", "wants_reply_text"]

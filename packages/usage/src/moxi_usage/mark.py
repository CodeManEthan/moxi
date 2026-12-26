"""The warn-at mark: turns' after-tool listener that says when a context passes its mark.

turns calls `on_tool(event)` after each tool call it lets reach usage's row, in the
session's endpoint, and `floor(event)` at each `ready` and after each call of the row, for
the context below which the main loop's calls skip the row. `on_prompt(event)`, its prompt
listener, gives the main session what still waits for it when a prompt comes before the
next tool call, and reads a task's end from the prompt (see "Reminders"). `on_turn(event)`
notes that a main-loop turn ended. `gone(event)` is called when
the endpoint is ending. turns may call `on_tool` on several threads at once.

**Readers and purposes.** A reader is the main session or one of its agents; each has
its own context and its own marks. A reader carries up to four purposes, each with a mark
(`1x`, `1.5x`, `2x`, a multiple of the restart point, `moxi_usage.thresholds`; or for the
notice and the crossing a percent mark `<n>%`, n% of the context window, n from 1 to 90):

* the **notice**, one line to the model. Its mark is the launch's `MOXI_USAGE_WARN_AT`.
  With nothing stamped, a stamp of `off`, or one that names no mark, it is off: a session
  its launch warned at no mark, and one no launcher started, get no notice. A percent mark
  holds for the main session alone: an agent's notice is then at `AGENT_PERCENT_MARK`,
  while the session's file keeps the launch's own mark as the one in force.
* the **crossing**, for the main session only: handlers other modules register on the
  group `moxi.usage.crossings` are called with a `Crossing`. Its mark is
  `MOXI_USAGE_CROSSING_AT`, which the launcher stamps when its recycle at limit is on;
  there is no config default.
* the **safety**, for the main session only: one line to the model past this machine's
  safety limit, a percent mark `<n>%` the launcher stamps as `MOXI_USAGE_SAFETY_AT` on
  every launch from usage's `marks.safety_limit_percent` (`moxi_usage.safety`). Its line
  says what the session is past and how it hands off, by the launch's own stamps. With
  the notice it follows one rule (see "The safety and the notice").
* the **stop**, for the main session only. Its mark is `MOXI_USAGE_STOP_AT`, a multiple
  `<k>x` (`thresholds.cost_multiple`), which the launcher stamps from its `stop_at`.
  Firing writes the session's latch and adds the stop text as one line
  (`moxi_usage.stop`). A fired stop never re-arms: the latch is on disk, outlives a
  compaction and `gone`, and only the doctor's sweep removes it.

With all four off the listener returns at once, having imported nothing beyond this
module and read no config; a stamp that names no mark (`3x`) costs the same, and only a
stamp that ends in `%` imports `moxi_usage.thresholds` to be read.

**Reading.** Each reader keeps a cursor in memory and reads the requests written since
it with sessions' `records_since`, at most `READ_MAX_MIB` a call (OpenCode's database
whole), and folds each request on its own chain into its restart point
(`moxi_usage.thresholds.Fold`): the main session's file without sidechain requests, an
agent's own file, synthetic requests left out. A request is folded once: at its first
sighting whose context is above 0 and whose cache read is known, or, when the harness
states no read for it, at its first final sighting. One folded while not final is
remembered until a batch closes it or hands it on final, and later sightings are
ignored; on OpenCode, which hands a changed message back whole, every folded request is
remembered. A cursor read as `reset` starts the reader again from nothing. The reader's
context is its newest folded request's, and its thresholds are the live ones its fold
gives (`thresholds.point`).

turns hands the file the harness writes (`record_path`); the main session's source is
built from it, or found by session id where a harness names no file. A harness usage
has no reader for (`moxi_usage.harnesses.SESSIONS`) is one it knows nothing about: the
listener answers None for it and its floor is `NEVER`. An agent's source is its own
file: on Codex the event's `record_path` already is; elsewhere it is the session's
`subagents()` entry for the agent. Each source is held per reader, with no size bound,
so each later read sees the file as it has grown.

**One step per reader.** A reader's read, fold and firing are one step under the
reader's own lock, which a call takes without waiting: a call that finds it held skips
the read and answers only the lines waiting for the main session. The holder reads to
the end of what is written when its read starts, so nothing is lost; a request written
later is read by the reader's next call. So each request is folded once, in file order,
and a mark fires once, whatever the interleaving. The step publishes what the floor
needs under the session's lock as its last act; no reader's lock is taken while the
session's lock is held.

**Catching up.** A read that leaves bytes unread, or a reader's first read (or one after
a reset) that folds more than one call, is a catch-up: it fires nothing and holds the
floor at 0, and the next call fires what the folded state calls for.

**Firing.** A purpose fires the first time its reader's context is at or above its
live threshold while it is armed, and is then fired, keeping the threshold it fired at.
A percent mark's threshold is the smallest whole token count at or above n% of the
reader's window (`bound_thresholds`): the window the harness reported, else the model
table's row for the model id the newest call names, else the previous version's, else
the assumed one, and in those last two it is an estimate. It needs no price and no
restart point, and no 90% cap applies to it.
For a model the table can't price the live threshold of another mark is an estimate
(`moxi_usage.estimates`, through `bound_thresholds`): the notice and the crossing fire at
it, capped by an assumed window when no window is known, and the stop at it, never capped
by the assumed one.
The notice and the crossing are armed again by a later reading of the same reader below
the threshold they fired at (after a compaction, or a clear that keeps the session id),
not below the live threshold, which can climb past the context after a run of big reads.
So those marks fire once per rise past their threshold, not once per session: a session
that compacts and climbs past the mark again is warned again. The stop fires once per
session and stays latched.

**Delivery.** The notice is one line, `context 412k: past the 1x mark for <model>` (the
context in thousands, halves up); at an estimated mark the estimate's words follow in
brackets, `(estimated from <row>; for the real numbers run moxi usage prices update)`;
at a percent mark on a borrowed or assumed window, the words for that window
(`estimate_words` with the mark), such as `(estimated from an assumed 200,000-token
window; ...)`.
The lines crossing handlers return on the same call are appended to it, each after `. `,
so the model sees one line; a crossing on a call with no notice gives its handlers' lines
on their own. The stop text follows on its own line, and at an estimated stop mark the
sentence that says so (`moxi_usage.stop.estimate_sentence`). A notice for an agent is the
agent's own line, and leaves one line for its parent, `subagent agent-<id> <line>`; the
main session's next call adds the waiting lines after its own.

**The estimate's line.** The first step of a reader whose read is no catch-up and whose
restart-point marks are estimated (`estimate_words`) tells the main session so, once per
model by its
base id, whichever reader found it: `moxi_usage.estimates.line_of`, `context marks for
<model> are estimated from <row>; for the real numbers run moxi usage prices update. They
are capped at 90% of its 1,000,000-token window.` It joins the session's waiting lines, so
the main session's call sends it in the same answer, after the notice that fired on it;
an agent's call leaves it for the main session's next call or prompt. A model counts as
told once its line waits, under the session's lock, so two readers can't both say it, and
the cap on waiting lines may drop it like any other. A model whose marks are exact is
never told, and a session whose model the table prices pays nothing for it. A reader
whose marks are all percents gets no such line: the notice's own words say it.

**Sent only in time.** turns drops an after-tool answer that comes back after the event's
`deadline` (a `time.monotonic()` time). So the reader's step works out what fires, and
`observe` runs the crossing handlers and only then, with at least `COMMIT_MARGIN_S` left
before the deadline, marks the notice fired, leaves an agent's line for its parent and clears the
waiting lines it sends. With less left it marks nothing, clears nothing and answers None:
the notice stays armed and the lines keep waiting for the next call. An event with no
`deadline` counts as in time. Two acts happen at once whatever the time, since doing
them twice would be wrong: a crossing is fired once its handlers have run, and the
stop's latch is written when it fires. Their lines (the handlers' and the stop text)
join the waiting lines when the answer can't go out in time.

**A crossing's line comes once, whatever went wrong the first time.** A handler still at
work when its wait is over is not asked again: its thread adds the late line to the
waiting lines, as that crossing's own. A handler that raised is asked again with the same
crossing on the next call, `HANDLER_TRIES` times in all, and then one log line says its
line is lost and why. One that answers None has nothing to say and is settled. All of it
ends when the crossing re-arms: its waiting lines are dropped, a later answer is dropped
too, both logged, and the next rise asks the handlers again. While no reading tells
whether the crossing still stands (the main reader is catching up, or no request was read
since a compaction or a clear) its lines stay waiting and no handler is asked again. One
way to lose a line is left: turns lets go of the call in the instant between the last
look at the deadline and the answer's return, and nothing here can see that.

**Reminders.** While the crossing stands, each end of one of the main session's
subagents asks the handlers again, with a `Crossing` that keeps the fired crossing's own
fields and has `is_reminder` true, unless a line of the crossing already went out and
nothing since shows that the main session made a new request. A line goes out when the
listener returns it, handed on the call or taken from the waiting lines. What shows a new
request: a main-loop tool call (noted before its call's lines go out, whatever its
reading did), a turn's end (`on_turn`, whatever its outcome), a prompt that opens a turn,
and a request in the record stamped after the line. When the listener can't tell, it asks.
An end is told by a prompt that opens with Claude Code's task notifications (sessions'
`ended_tasks`), each id looked up among the main session's subagents (sessions'
`subagents`): an id the listing doesn't hold is a background shell and doesn't count,
unless the listing, or a part of it, could not be read; an entry a plugin started (marked
`plugin_steered`, its own starting call a `toolu_plugin_` one) doesn't count either. Or it
is told by a main-loop call of `AGENT_TOOLS`, whose result turns hands the row (its
`tools` option): a result that names an ended agent (sessions' `ended_subagent`), a call
that failed, or one whose result was too big to be handed in. A prompt that tells an end
first takes the main reader's step for the crossing mark alone, so a crossing the turn's
last request passed fires there and its first line is asked there; the listing is read
only once the crossing is fired. The end of the call that fired the crossing, and one
while the crossing's account is still open, add nothing: that line serves them too. An
end under the mark is not remembered. A reminder is asked as a later try is, once a
reading says the crossing still stands; a replaced endpoint's first read, made at a prompt
that tells an end and complete, counts for a crossing already fired when it shows the
context still past the mark. From there it is the crossing's account: tries, late answers,
the cap, the save, and its end when the crossing re-arms. When the last line went out and
what was noted since are kept in memory only, so a replaced endpoint asks at the next end.
A fault in reading an end costs the reminder alone.

**State.** In memory per session, in the endpoint's process, and in the session's file
`STATE/usage/marks/<harness>-<session_id>.json` (written with `moxi.files.update`): the
fired notice and crossing (on a firing and on a re-arm), the waiting lines (when one is
added and when they are sent), what the fired crossing still owes (`owed`) and the
models told (`TOLD_KEY`: `moxi_usage.estimates.record` of each and the time, written only
once one was told), so an endpoint that starts again neither fires twice, tells a model
twice nor loses a line. At most `WAITING_CHARS` characters of waiting lines are kept, the
newest; older ones are dropped, and the answer that sends the rest starts with one line
saying how many were dropped. `gone` deletes the files of the sessions the endpoint held, so a
session resumed after it is told of its models once more; the doctor's `marks` row sweeps
any older than `marks.max_age_days`.

**The floor.** For an event with an `agent_id` it is 0: turns gates only the main loop by
it, and after an agent's call the parent's next call must come, to take its line. For
the main session it is the lowest, over its armed purposes (the stop counts until it has
latched), of each mark's threshold worked out at a quarter of the reader's growth:
halfway from S to the mark (`thresholds.floor_of`); for a percent mark, which can sit
below S, the lower of halfway and its threshold. A live threshold moves while calls
are skipped, and halfway keeps the mark from slipping under the floor unless the skipped
calls grew far slower than the reader has. It is 0 while a line waits or a main purpose
is fired (so the reading that re-arms it is seen), while the main reader has no folded
call or is catching up, until the fourth call of its cycle is folded, and from a `ready`
whose source is `compact` or `clear` until a step whose read began after that `ready`
(a compaction or clear seen only by the `ready` may start a cycle whose marks sit under
the old floor). A step at a prompt publishes the crossing mark's floor alone, so until the
next tool call another mark reads 0 for it. With no threshold known it is 0; with every
purpose off, the stop latched or off, it is `NEVER`, since the listener has nothing to do.
turns reads the floor again at each `ready` and after each call.

**The safety and the notice.** The two are near when their thresholds are less than
`NEAR_POINTS` points of the safety's window apart (a percent mark's points are its n,
another mark's its threshold as a share of that window; a notice with no threshold is
never near), measured once, on the reading on which the first of them fires while both
are armed. When near, one line speaks for both, whichever is reached first, and it
carries the safety's hand-off sentence; the other is marked fired with it, and both count
as fired at the lower of the two thresholds, so they arm again together. When not near,
each speaks at its own mark and counts as fired at its own threshold. Both reached on one
reading give one line, the safety's, whatever the distance; near or not still decides
the thresholds they count as fired at. The crossing is untouched.

**The rise.** A stamped main session's file holds `ARMED_AT_KEY`, the UTC time its safety
was last armed: written by the first write of the file, which the main session's first
after-tool step makes when nothing else does, and again each time the safety arms again.
The session is told once per rise, and the launcher's watch keys its own tell on the same
time (`moxi_usage.safety.session_safety`). A session with no safety stamp writes nothing
more than it would without one.

**Fail open.** Every error is logged once per kind and the listener answers None. A
crossing handler's error, or one that runs past `marks.handler_wait_ms`, holds up only its
own line.
"""

from __future__ import annotations

import _thread
import os

#: The launcher's stamps: the notice's mark, the crossing's, the safety's (a percent mark
#: `<n>%`), the stop's (a multiple `<k>x`), and the stop mode's hand-off destination.
WARN_AT_ENV = "MOXI_USAGE_WARN_AT"
CROSSING_AT_ENV = "MOXI_USAGE_CROSSING_AT"
SAFETY_AT_ENV = "MOXI_USAGE_SAFETY_AT"
STOP_AT_ENV = "MOXI_USAGE_STOP_AT"
STOP_HANDOFF_ENV = "MOXI_USAGE_STOP_HANDOFF"
STOP_HANDOFFS_ENV = "MOXI_USAGE_STOP_HANDOFFS"
STOP_WAY_OUT_ENV = "MOXI_USAGE_STOP_WAY_OUT"
#: The public `STOP_WAY_OUT_ENV` value for a stop whose next run belongs to the queue.
QUEUE_STOP_WAY_OUT = "queue"
#: The named marks (`moxi_usage.thresholds.MARKS`, repeated so the off path imports
#: nothing), and the absence of one. A notice or crossing stamp may also be a percent mark
#: `<n>%` (`moxi_usage.thresholds.window_percent`), read only for a stamp that ends in `%`.
MARKS = ("1x", "1.5x", "2x")
OFF = "off"
#: The mark an agent's notice takes when the launch stamped a percent mark: a percent of
#: the window holds for the main session alone, and an agent, whose window and work are
#: its own, is warned at its own restart point's 2x instead.
AGENT_PERCENT_MARK = "2x"
#: The purposes a reader can carry. `PURPOSES` are the ones the file of fired purposes
#: keeps; the stop keeps its own latch (`moxi_usage.stop`).
NOTICE = "notice"
CROSSING = "crossing"
STOP = "stop"
SAFETY = "safety"
PURPOSES = (NOTICE, CROSSING, SAFETY)
#: The file's key for the UTC time the safety was last armed: the rise.
ARMED_AT_KEY = "safety_armed_at"
#: Thresholds less than this many points of the safety's window apart are near.
NEAR_POINTS = 10
#: The group crossing handlers register on.
GROUP = "moxi.usage.crossings"
#: The fired purposes' directory under usage's state directory, and the file's schema.
STATE_DIR = "marks"
SCHEMA = 1
#: The file's key for the models the session was told have estimated marks.
TOLD_KEY = "told"
#: The floor when the listener has nothing to do for the main loop: the largest integer
#: a JSON reader with doubles keeps exact.
NEVER = 2 ** 53 - 1
#: The reader key of the main session.
MAIN_READER = "main"
#: How a line left for a parent names its agent: this many characters of the id.
AGENT_SHOWN = 8
#: The most one call reads of a reader's file, in MiB; a reader with more left is
#: catching up.
READ_MAX_MIB = 8
#: The sources of a `ready` that may start a new cycle unseen: the floor reads 0 from one
#: until a step whose read began after it.
CYCLE_READY_SOURCES = ("compact", "clear")
#: The least time left before turns' deadline for an answer to count as sent, in seconds.
COMMIT_MARGIN_S = 0.05
#: The most characters of waiting lines a session keeps (each line's own, and one for
#: each line break between them); the oldest are dropped first.
WAITING_CHARS = 4000
#: How many times one crossing handler is asked about one crossing, the first ask included,
#: before its line is given up as lost.
HANDLER_TRIES = 3
#: The share of a session's context window no mark may pass.
WINDOW_SHARE = 0.9
#: Claude Code's tool that runs a subagent, and its older name.
AGENT_TOOLS = ("Agent", "Task")
#: The logger a problem goes to.
LOGGER = "moxi.usage"


# --- selection --------------------------------------------------------------------------

def _stamped(value) -> str | None:
    """A stamp's mark: one of `MARKS`, or a percent mark (`thresholds.is_mark`, imported
    only for a text that ends in `%`); None for off, for no stamp, and for a value that
    names no mark."""
    if value in MARKS:
        return value
    if isinstance(value, str) and value.endswith("%"):
        from .thresholds import is_mark

        return value if is_mark(value) else None
    return None


def _env(event) -> dict:
    env = getattr(event, "env", None)
    return env if isinstance(env, dict) else os.environ


def selected(env) -> tuple[str | None, str | None]:
    """The notice's mark and the crossing's, each a named mark or a percent mark `<n>%`
    and None for off, from a session's environment alone: an unstamped purpose is off."""
    return _stamped(env.get(WARN_AT_ENV)), _stamped(env.get(CROSSING_AT_ENV))


def safety_selected(env) -> str | None:
    """The safety's mark from a session's environment, a percent mark `<n>%`; None for no
    stamp and for one that is not a percent mark. With no stamp nothing is imported."""
    value = env.get(SAFETY_AT_ENV)
    if not isinstance(value, str) or not value.endswith("%"):
        return None
    return _stamped(value)


def _marks_of(notice: str | None, crossing: str | None, safety: str | None) -> dict:
    """The marks a session's file records: the notice's and the crossing's, `off` for
    none, and the safety's only when it is stamped."""
    out = {NOTICE: notice or OFF, CROSSING: crossing or OFF}
    if safety is not None:
        out[SAFETY] = safety
    return out


def stop_selected(env) -> str | None:
    """The stop's mark from a session's environment, a multiple `<k>x`; None for no
    stamp and for one that is not a multiple. With no stamp nothing is imported."""
    value = env.get(STOP_AT_ENV)
    if not value:
        return None
    from .thresholds import cost_multiple

    return value if cost_multiple(value) is not None else None


# --- the crossing -----------------------------------------------------------------------

class Crossing:
    """One rise of the main session's context past its crossing mark.

    `mark` is the crossing's mark, `tokens` the context that crossed, `threshold` the
    mark's threshold in tokens for `model`, and `at` the time of the reading that crossed
    (epoch seconds). `is_reminder` is true when the handlers are asked again about a
    crossing that still stands because one of the main session's subagents ended: every
    other field is the crossing's own, as on the first ask. `as_dict` holds it only when
    it is true."""

    __slots__ = ("harness", "session_id", "mark", "tokens", "threshold", "model", "at",
                 "is_reminder")

    def __init__(self, harness: str, session_id: str, mark: str, tokens: int,
                 threshold: int, model: str | None, at: float, *,
                 is_reminder: bool = False):
        self.harness = harness
        self.session_id = session_id
        self.mark = mark
        self.tokens = tokens
        self.threshold = threshold
        self.model = model
        self.at = at
        self.is_reminder = is_reminder

    def as_dict(self) -> dict:
        out = {name: getattr(self, name) for name in self.__slots__
               if name != "is_reminder"}
        if self.is_reminder:
            out["is_reminder"] = True
        return out

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Crossing):
            return NotImplemented
        return self.as_dict() == other.as_dict()

    def __repr__(self) -> str:
        return "Crossing(" + ", ".join(f"{k}={v!r}" for k, v in self.as_dict().items()) + ")"


# --- state ------------------------------------------------------------------------------

class _Purpose:
    """One purpose of one reader: armed (`fired_at` None) or fired."""

    __slots__ = ("mark", "fired_at", "tokens", "threshold", "model", "window")

    def __init__(self, mark: str):
        self.mark = mark
        self.fired_at: float | None = None
        self.tokens: int | None = None
        self.threshold: int | None = None
        self.model: str | None = None
        self.window: int | None = None           # the safety's window, when it fired

    def as_record(self) -> dict:
        out = {"mark": self.mark, "fired_at": self.fired_at, "tokens": self.tokens,
               "threshold": self.threshold, "model": self.model}
        if self.window is not None:
            out["window"] = self.window
        return out

    def rearm(self) -> None:
        self.fired_at = self.tokens = self.threshold = self.model = self.window = None


class _Reader:
    """One reader's state. `lock` is its step's; `cursor`, `fold`, `open_ids` and `at`
    change only inside the step. `caught_up`, `settled` and `floors` are what the step
    publishes for the floor, under the session's lock. `whole` says whether its newest
    read reached the end of what was written."""

    __slots__ = ("agent_id", "source", "purposes", "lock", "cursor", "fold", "open_ids",
                 "at", "context_window", "provider", "caught_up", "settled", "floors",
                 "whole")

    def __init__(self, agent_id: str | None):
        from .thresholds import Fold

        self.agent_id = agent_id
        self.source = None
        self.purposes: dict[str, _Purpose] = {}
        self.lock = _thread.allocate_lock()
        self.cursor: str | None = None
        self.fold = Fold()
        self.open_ids: set[str] = set()
        self.at: float | None = None
        self.context_window: int | None = None
        self.provider: str | None = None
        self.caught_up = False
        self.settled = False
        self.floors: dict[str, int | None] = {}
        self.whole = False

    def purpose(self, name: str, mark: str) -> _Purpose:
        held = self.purposes.get(name)
        if held is None or held.mark != mark:
            held = self.purposes[name] = _Purpose(mark)
        return held

    def fired(self) -> dict[str, dict]:
        return {name: p.as_record() for name, p in self.purposes.items()
                if p.fired_at is not None}


class _Owed:
    """What one crossing still owes its session, kept until the crossing re-arms. `tries`
    counts the asks of each handler that has not answered yet, `asking` names those being
    asked now (one that ran past its wait among them), and `lines` are the crossing's own
    among the session's waiting lines."""

    __slots__ = ("crossing", "tries", "asking", "lines")

    def __init__(self, crossing: Crossing):
        self.crossing = crossing
        self.tries: dict[str, int] = {}
        self.asking: set[str] = set()
        self.lines: list[str] = []

    def is_open(self) -> bool:
        return bool(self.tries or self.lines)

    def as_record(self) -> dict:
        return {"crossing": self.crossing.as_dict(), "tries": dict(self.tries),
                "lines": list(self.lines)}


class _Session:
    """One session's readers. `readies` counts the `ready` events that may start a cycle
    unseen; `unsettled` is the count at the newest one still waiting for a step whose read
    began after it, else None, and `cycle_at` that one's time. `owed` is the fired
    crossing's account, None while the crossing is armed. `told_at` is when the fired
    crossing's last line went out, None while none has in this process, and `signs`
    whether something has shown a new request of the main session since; both are kept
    in memory only. `models_told` holds, by base model id and oldest first, each model the
    session was told has estimated marks (`told_record`'s shape). `rise` is the UTC time
    the safety was last armed, as the file keeps it (`ARMED_AT_KEY`), None until the file
    of a stamped session is first written."""

    __slots__ = ("harness", "session_id", "lock", "source", "readers", "pending", "dropped",
                 "readies", "unsettled", "cycle_at", "owed", "told_at", "signs",
                 "models_told", "rise")

    def __init__(self, harness: str, session_id: str):
        self.harness = harness
        self.session_id = session_id
        self.lock = _thread.allocate_lock()
        self.source = None
        self.readers: dict[str | None, _Reader] = {}
        self.pending: list[str] = []         # the waiting lines, oldest first
        self.dropped = 0                     # how many older lines the cap has dropped
        self.readies = 0
        self.unsettled: int | None = None
        self.cycle_at: float | None = None
        self.owed: _Owed | None = None
        self.told_at: float | None = None
        self.signs = False
        self.models_told: dict[str, dict] = {}
        self.rise: str | None = None

    def reader(self, agent_id: str | None) -> _Reader:
        found = self.readers.get(agent_id)
        if found is None:
            found = self.readers[agent_id] = _Reader(agent_id)
        return found

    def wait(self, lines: list[str], owed: _Owed | None = None) -> None:
        """Add `lines` to the waiting lines, cut to `WAITING_CHARS`; with `owed`, as that
        crossing's own. Hold `lock`."""
        self.pending, dropped = waiting_cut(self.pending + lines)
        self.dropped += dropped
        if owed is not None:
            owed.lines += lines
        if self.owed is not None:
            for line in [line for line in self.owed.lines if line not in self.pending]:
                self.owed.lines.remove(line)
                _warn(f"a crossing's line of {len(line)} characters is lost past the waiting "
                      "lines' cap")

    def is_current(self, *, fresh: bool = False) -> bool:
        """Whether the main reader's newest reading tells if the fired crossing still
        stands: it has caught up, and no compaction or clear came after the request it
        read last. With `fresh`, the reader's first read, made by this call and complete,
        counts too when it shows the context still at or above the fired crossing's
        threshold, though it fires nothing. Hold `lock`."""
        main = self.readers.get(None)
        if main is None or self.unsettled is not None:
            return False
        if not main.caught_up and not (fresh and main.whole and _stands(main)):
            return False
        return self.cycle_at is None or main.at is None or main.at >= self.cycle_at

    def _held(self, *, fresh: bool = False) -> list[str]:
        """The waiting lines that can't go out yet: the crossing's own, while no reading
        says whether it still stands (`is_current`, with `fresh`). Hold `lock`."""
        if self.owed is None or not self.owed.lines or self.is_current(fresh=fresh):
            return []
        return list(self.owed.lines)

    def sendable(self, *, fresh: bool = False) -> bool:
        """True while a line waits that can go out now. Hold `lock`."""
        return bool(self.dropped) or len(self.pending) > len(self._held(fresh=fresh))

    def take(self, now: float | None = None, *, fresh: bool = False) -> list[str]:
        """The waiting lines to send, the cut line first when lines were dropped; only
        those that can't go out yet are left waiting. A crossing's own line among them is
        told as gone out at `now` (`told`). Hold `lock`."""
        held = self._held(fresh=fresh)
        out = ([cut_line(self.dropped)] if self.dropped else [])
        out += [line for line in self.pending if line not in held]
        self.pending, self.dropped = held, 0
        if self.owed is not None:
            if len(self.owed.lines) > len(held):
                self.told(now)
            self.owed.lines = list(held)
        return out

    def told(self, now: float | None = None) -> None:
        """A line of the fired crossing went out at `now` (the wall clock when None): no
        sign of a new request is noted since. Hold `lock`."""
        if now is None:
            import time

            now = time.time()
        self.told_at, self.signs = now, False

    def shows_new_request(self) -> bool:
        """Whether a later line of the fired crossing may go out: none has in this
        process, or a sign came since the last one, or the main reader read a request
        stamped after it. Hold `lock`."""
        if self.told_at is None or self.signs:
            return True
        main = self.readers.get(None)
        return main is not None and main.at is not None and main.at > self.told_at

    def waiting(self) -> bool:
        """True while a line waits. Hold `lock`."""
        return bool(self.pending or self.dropped)

    def forget_crossing(self) -> None:
        """The crossing is over (its context fell below the mark): end its account, drop
        its waiting lines and forget when its last line went out. Hold `lock`."""
        owed, self.owed = self.owed, None
        self.told_at, self.signs = None, False
        if owed is None or not owed.is_open():
            return
        for line in owed.lines:
            if line in self.pending:
                self.pending.remove(line)
        _warn("the context fell below the crossing mark before its line went out; the next "
              "rise past the mark asks the handlers again")


def waiting_cut(lines: list[str]) -> tuple[list[str], int]:
    """The newest of `lines` (oldest first) that fit `WAITING_CHARS`, and how many older
    ones were dropped. The newest line alone is kept even past the cap, cut to it."""
    kept: list[str] = []
    used = 0
    for line in reversed(lines):
        size = len(line) + (1 if kept else 0)
        if used + size > WAITING_CHARS:
            if not kept:
                kept.append(line[:WAITING_CHARS - 1] + "…")
                used = WAITING_CHARS
                continue
            break
        kept.append(line)
        used += size
    kept.reverse()
    return kept, len(lines) - len(kept)


def cut_line(dropped: int) -> str:
    """The line that says `dropped` older waiting lines were dropped."""
    lines = "line" if dropped == 1 else "lines"
    return (f"usage dropped {dropped} older waiting {lines} past its "
            f"{WAITING_CHARS:,}-character cap")


_sessions: dict[tuple[str, str], _Session] = {}
_sessions_lock = _thread.allocate_lock()


def _session(harness: str, session_id: str) -> _Session:
    key = (harness, session_id)
    with _sessions_lock:
        found = _sessions.get(key)
        if found is not None:
            return found
        found = _Session(harness, session_id)
        _load(found)                     # before any other thread can see the session
        _sessions[key] = found
    return found


def reset() -> None:
    """Forget every session this process holds (tests, and `gone`)."""
    with _sessions_lock:
        _sessions.clear()
    _said.clear()
    _handlers_cache[:] = [None]
    from . import stop

    stop.reset()


# --- the file of fired purposes ---------------------------------------------------------

def safe_id(session_id: object) -> bool:
    """True when `session_id` can name a file: letters, digits, `.`, `_`, `-`, not
    starting with a dot."""
    return (isinstance(session_id, str) and 0 < len(session_id) <= 200
            and session_id[0] != "." and all(c.isalnum() or c in "._-" for c in session_id))


def state_dir(env=None):
    """`STATE/usage/marks`."""
    from moxi.paths import Layout

    return Layout("usage").state_dir(env) / STATE_DIR


def state_file(harness: str, session_id: str, env=None):
    """The file of one session's fired purposes, or None when the id can't name a file."""
    from .harnesses import SESSIONS

    if harness not in SESSIONS or not safe_id(session_id):
        return None
    return state_dir(env) / f"{harness}-{session_id}.json"


def read_record(path) -> dict | None:
    """A fired-purposes file as a dict, or None when it is missing or not one."""
    import json

    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return None
    return doc


def told_record(rec) -> dict | None:
    """One entry of a marks file's `TOLD_KEY` list, `{model, from, provider, at}` with
    `provider` only when known (`moxi_usage.estimates.record` and the time); None for an
    entry that is not one."""
    if not isinstance(rec, dict):
        return None
    model, row, provider, at = (rec.get("model"), rec.get("from"), rec.get("provider"),
                                rec.get("at"))
    if (not isinstance(model, str) or not model or not (row is None or isinstance(row, str))
            or not _number(at) or not (provider is None or isinstance(provider, str))):
        return None
    out = {"model": model, "from": row, "at": float(at)}
    if provider:
        out["provider"] = provider
    return out


def rise_text(now: float, after: str | None = None) -> str:
    """The UTC time `now` as the file keeps a rise, `2026-12-22T21:40:01.123456Z`; one
    microsecond on from `after` when it would not come after it, so a rise never
    repeats."""
    import datetime

    at = datetime.datetime.fromtimestamp(now, datetime.UTC)
    if after is not None:
        try:
            held = datetime.datetime.strptime(after, RISE_FORMAT).replace(
                tzinfo=datetime.UTC)
        except ValueError:
            held = None
        if held is not None and at <= held:
            at = held + datetime.timedelta(microseconds=1)
    return at.strftime(RISE_FORMAT)


#: How a rise is written: UTC, to the microsecond.
RISE_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"


def _load(session: _Session) -> None:
    """Take the models told, the fired purposes (at a named or a percent mark) and the
    waiting lines an earlier endpoint of this session left on disk."""
    try:
        path = state_file(session.harness, session.session_id)
        doc = read_record(path) if path is not None else None
        if doc is None:
            return
        rise = doc.get(ARMED_AT_KEY)
        if isinstance(rise, str) and rise:
            with session.lock:
                session.rise = rise
        told = doc.get(TOLD_KEY)
        if isinstance(told, list):
            with session.lock:
                for rec in told:
                    kept = told_record(rec)
                    if kept is not None:
                        session.models_told.setdefault(kept["model"], kept)
        waiting = doc.get("waiting")
        if isinstance(waiting, dict):
            lines = waiting.get("lines")
            dropped = waiting.get("dropped")
            with session.lock:
                if isinstance(lines, list):
                    session.wait([line for line in lines if isinstance(line, str) and line])
                if isinstance(dropped, int) and not isinstance(dropped, bool) and dropped > 0:
                    session.dropped += dropped
        readers = doc.get("readers")
        if not isinstance(readers, dict):
            return
        with session.lock:
            for key, purposes in readers.items():
                if not isinstance(purposes, dict):
                    continue
                reader = session.reader(None if key == MAIN_READER else key)
                for name, rec in purposes.items():
                    if name not in PURPOSES or not isinstance(rec, dict):
                        continue
                    if _stamped(rec.get("mark")) is None or not _number(rec.get("fired_at")):
                        continue
                    held = reader.purpose(name, rec["mark"])
                    held.fired_at = float(rec["fired_at"])
                    held.tokens, held.threshold = rec.get("tokens"), rec.get("threshold")
                    held.model = rec.get("model")
                    window = rec.get("window")
                    held.window = int(window) if _number(window) and window > 0 else None
            session.owed = _owed_of(session, doc.get("owed"))
    except Exception:  # noqa: BLE001 - fail open: the file is a guard, not the state
        _fail("load", "the fired marks on disk could not be read; this session starts "
                      "with none, or with the waiting lines alone")


def _owed_of(session: _Session, rec) -> _Owed | None:
    """The fired crossing's account from its record `rec`; None unless it is the account of
    the crossing the main reader holds fired."""
    main = session.readers.get(None)
    held = main.purposes.get(CROSSING) if main is not None else None
    if held is None or held.fired_at is None or not isinstance(rec, dict):
        return None
    crossing = Crossing(**rec["crossing"])
    if (crossing.mark, crossing.at) != (held.mark, held.fired_at):
        return None
    owed = _Owed(crossing)
    owed.tries = {str(name): int(tries) for name, tries in rec["tries"].items()}
    owed.lines = [line for line in rec["lines"] if line in session.pending]
    return owed


def _persist(session: _Session, reader: _Reader, marks: dict, now: float) -> None:
    """Write `reader`'s fired purposes, the session's waiting lines and the models it
    was told of into the session's file, as they are in memory when the file's lock is
    held. With the safety among `marks`, the rise too, first set to `now` when the
    session has none yet."""
    path = state_file(session.harness, session.session_id)
    if path is None:
        return
    import json

    from moxi.files import update

    key = MAIN_READER if reader.agent_id is None else reader.agent_id

    def change(old: bytes | None) -> bytes:
        with session.lock:
            fired = reader.fired()
            lines, dropped = list(session.pending), session.dropped
            owed = session.owed
            owing = owed.as_record() if owed is not None and owed.is_open() else None
            told = [dict(rec) for rec in session.models_told.values()]
            if SAFETY in marks and session.rise is None:
                session.rise = rise_text(now)
            rise = session.rise if SAFETY in marks else None
        doc = None
        if old is not None:
            try:
                doc = json.loads(old)
            except ValueError:
                doc = None
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
            doc = {}
        readers = doc.get("readers") if isinstance(doc.get("readers"), dict) else {}
        if fired:
            readers[key] = fired
        else:
            readers.pop(key, None)
        if lines or dropped:
            doc["waiting"] = {"lines": lines, "dropped": dropped}
        else:
            doc.pop("waiting", None)
        if owing is not None:
            doc["owed"] = owing
        else:
            doc.pop("owed", None)
        if told:
            doc[TOLD_KEY] = told
        else:
            doc.pop(TOLD_KEY, None)
        if rise is not None:
            doc[ARMED_AT_KEY] = rise
        doc.update({"schema": SCHEMA, "harness": session.harness,
                    "session_id": session.session_id, "marks": marks,
                    "updated_at": now, "readers": readers})
        return (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8")

    update(path, change)


def _save(session: _Session, reader: _Reader, marks: dict, now: float) -> None:
    """`_persist`, logged once on a fault: what is in memory still counts."""
    try:
        _persist(session, reader, marks, now)
    except Exception:  # noqa: BLE001 - the memory still holds it
        _fail("persist", "the fired marks or waiting lines could not be written; a "
                         "restarted endpoint may say a mark again or lose a line")


def in_time(event) -> bool:
    """True when at least `COMMIT_MARGIN_S` are left before the event's `deadline`, or
    the event has none."""
    deadline = getattr(event, "deadline", None)
    if not _number(deadline):
        return True
    import time

    return deadline - time.monotonic() >= COMMIT_MARGIN_S


# --- reading a reader's context ---------------------------------------------------------

def _text(value) -> str | None:
    return value if isinstance(value, str) and value else None


def _reads(harness: str) -> bool:
    """Whether usage reads `harness`'s session records. turns may name a harness usage
    has no reader for; its sessions have no context to read and no mark to fire."""
    from .harnesses import SESSIONS

    return harness in SESSIONS


def _main_source(session: _Session, event):
    """The main session's source: built from the event's `record_path`, else found by
    session id. Held once found."""
    if session.source is not None:
        return session.source
    from moxi_sessions.api import Source

    path = _text(getattr(event, "record_path", None))
    if path is not None and getattr(event, "agent_id", None) is None:
        session.source = Source(session.harness, path, session.session_id)
        return session.source
    from moxi_sessions import api as sessions

    from .context import _source

    found, _held_by, _why = _source(sessions, session.session_id, session.harness)
    if found is not None:
        session.source = found
    return session.source


def _agent_source(session: _Session, reader: _Reader, event):
    """The agent's own source, held once found: on Codex the event's `record_path` is
    the agent's own rollout; elsewhere the session's `subagents()` entry for it."""
    if reader.source is not None:
        return reader.source
    from moxi_sessions.api import Source

    agent_id = reader.agent_id
    path = _text(getattr(event, "record_path", None))
    if session.harness == "codex" and path is not None:
        reader.source = Source("codex", path, agent_id, agent_id)
        return reader.source
    main = _main_source(session, event)
    if main is None and path is not None:
        main = Source(session.harness, path, session.session_id)
    if main is None:
        return None
    from moxi_sessions import api as sessions

    from .context import _agent

    entry, _why = _agent(sessions, main, agent_id)
    if entry is not None:
        reader.source = entry.source         # the tuple: no size bound
    return reader.source


def _read(reader: _Reader, source, *, opencode: bool) -> bool:
    """Read and fold the requests written since the reader's cursor. True when the read
    is a catch-up."""
    from moxi_sessions import api as sessions

    from .thresholds import Fold, call_of

    batch = sessions.records_since(source, reader.cursor, kinds=("request",),
                                   max_bytes=int(READ_MAX_MIB * 1024 * 1024))
    first = reader.cursor is None or batch.reset
    if batch.reset:
        reader.fold, reader.open_ids, reader.at = Fold(), set(), None
        reader.context_window = reader.provider = None
    own_chain_only = reader.agent_id is None
    folded = 0
    for record in batch.records:
        if own_chain_only and record.sidechain is True:
            continue
        if record.synthetic is True:
            continue
        if carried_request(record):
            continue
        key = record.request_id
        final = record.final is not False
        if key in reader.open_ids:
            if final and not opencode:
                reader.open_ids.discard(key)
            continue
        call = call_of(record)
        if call is None or (call.cache_read is None and not final):
            continue
        reader.fold.add(call)
        context_window = getattr(record, "context_window", None)
        if (_number(context_window) and not isinstance(context_window, bool)
                and context_window > 0):
            reader.context_window = int(context_window)
        provider = getattr(record, "provider", None)
        if isinstance(provider, str) and provider:
            reader.provider = provider
        folded += 1
        if _number(record.time):
            reader.at = float(record.time)
        if opencode or not final:
            reader.open_ids.add(key)
    for key in batch.closed:
        reader.open_ids.discard(key)
    reader.cursor = batch.cursor
    reader.whole = bool(batch.complete)
    return not batch.complete or (first and folded > 1)


def carried_request(record) -> bool:
    """Whether sessions mapped `record` from copied parent history in a Claude or Pi fork:
    a Claude record's `forkedFrom` object, or the carried fact sessions' Pi reader sets on
    every record a Pi fork copied (`moxi_sessions.api.pi.is_carried`), which a read that
    starts past the copy carries too."""
    from collections.abc import Mapping

    harness = getattr(record, "harness", None)
    extra = getattr(record, "extra", None)
    if harness == "claude":
        return isinstance(extra, Mapping) and isinstance(extra.get("forkedFrom"), Mapping)
    if harness == "pi":
        from moxi_sessions.api import pi

        return pi.is_carried(record)
    return False


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def bound_thresholds(point, *, hard_mark: str | None, reported_window: int | None,
                     provider: str | None = None, env=None, table=None) -> int | None:
    """Work out `point`'s percent marks, then cap its other marks at 90% of its context
    window and return that bound.

    A percent mark `<n>%` comes first, whatever the point's restart point: its threshold
    is the smallest whole token count at or above n% of the window (`_percent_window`),
    with no cap, and when that window is borrowed or assumed the mark's `words` say so. A
    point with no call keeps it unavailable. When the point asks for percents alone,
    nothing more is done and the answer is None.

    The harness-reported window wins over the model table. For a model the table can't
    price (`point.estimate` set), the other marks are first estimated and capped by
    `moxi_usage.estimates.apply`, which returns None; a model the table prices goes
    straight on here, with no search. If the point still has no restart point, only
    `hard_mark` takes the bound; the other marks stay unavailable. `table` is the model
    table; left out, the table in effect.
    """
    from .thresholds import window_percent

    shares = {name: n for name in point.marks
              if (n := window_percent(name)) is not None}
    if shares:
        _bound_percents(point, shares, reported_window, provider, env, table)
        if len(shares) == len(point.marks):
            return None
    if point.estimate is not None:
        from . import estimates

        if estimates.apply(point, hard_mark=hard_mark, reported_window=reported_window,
                           provider=provider, env=env):
            return None
    from moxi_sessions.api import UNKNOWN

    from .models import context_window

    window = context_window(point.model, reported_window, provider=provider, env=env,
                            table=table)
    if (window is UNKNOWN or isinstance(window, bool)
            or not isinstance(window, (int, float)) or window <= 0):
        return None
    bound = int(window * WINDOW_SHARE)
    for mark_name, found in point.marks.items():
        if mark_name in shares:
            continue
        if found.tokens is None:
            if mark_name == hard_mark:
                found.tokens = bound
                found.exact = float(bound)
                found.reason = None
            continue
        if found.tokens > bound:
            found.tokens = bound
            found.exact = float(bound)
    return bound


def _window_size(value) -> int | None:
    """A window in tokens, or None for a value that is no positive number."""
    if _number(value) and value > 0:
        return int(value)
    return None


def _percent_window(point, reported_window, provider, env, table=None
                    ) -> tuple[int, str | None]:
    """The window `point`'s percent marks are measured against, as `moxi usage context`
    measures it, and None; or a borrowed or assumed one and the words that say so.

    The harness-reported window, else the table's row for the model id as the newest call
    names it (`point.model_id`, else `point.model`), looked up with the request's
    provider: in the point's own table when it has an `estimate`, else by
    `models.context_window`. With neither, `moxi_usage.estimates.percent_window`."""
    from moxi_sessions.api import UNKNOWN

    model_id = point.model_id or point.model
    held = point.estimate
    found = _window_size(reported_window)
    if found is None:
        if held is not None:
            found = _window_size(held.table.lookup(model_id or UNKNOWN,
                                                   provider=provider).window)
        else:
            from .models import context_window

            found = _window_size(context_window(model_id or UNKNOWN, None,
                                                provider=provider, env=env, table=table))
    if found is not None:
        return found, None
    from . import estimates

    if held is not None:
        table = held.table
    elif table is None:
        from .models import table as current

        table = current(env)
    return estimates.percent_window(model_id, table=table, provider=provider, env=env)


def _bound_percents(point, shares: dict[str, int], reported_window, provider, env,
                    table=None) -> None:
    """Set each percent mark of `shares` (mark to n) on `point` to n% of its window;
    nothing for a point with no call."""
    if not point.calls:
        return
    window, words = _percent_window(point, reported_window, provider, env, table)
    for name, n in shares.items():
        found = point.marks[name]
        found.tokens = -(-window * n // 100)         # whole numbers: floats run one high
        found.exact = window * n / 100
        found.reason = None
        found.words = words


# --- the listener -----------------------------------------------------------------------

def thousands(tokens: int) -> int:
    """The nearest thousand, halves up: 412,330 is 412 and 412,500 is 413."""
    return (int(tokens) + 500) // 1000


def notice_line(tokens: int, mark: str, model: str | None, *, words: str | None = None
                ) -> str:
    """`context 412k: past the 1x mark for claude-opus-5-5`, and `words` in brackets after
    it when the mark is an estimate (`estimate_words`)."""
    line = f"context {thousands(tokens)}k: past the {mark} mark for {model or 'an unnamed model'}"
    return f"{line} ({words})" if words else line


def estimate_words(point, mark: str | None = None) -> str | None:
    """The words of an estimated mark, None when it is no estimate. For a percent mark
    `mark`, the words its own window calls for (`bound_thresholds`), None for a window the
    harness or the model's own row gave; for another mark, or with no `mark`, those of
    `point`'s restart-point marks (`moxi_usage.estimates.words`)."""
    if point is None:
        return None
    if mark is not None and mark.endswith("%"):
        found = point.marks.get(mark)
        return found.words if found is not None else None
    held = point.estimate
    return held.words if held is not None else None


def agent_label(agent_id: str) -> str:
    short = agent_id[:AGENT_SHOWN] + "…" if len(agent_id) > AGENT_SHOWN + 1 else agent_id
    return f"agent-{short}"


def on_tool(event) -> str | None:
    """turns' after-tool listener: the notice or the safety's line when one fired, the
    crossing handlers' lines, the stop text when the stop fired, and for the main session
    the waiting lines; else None, and None too when too little is left before the
    event's `deadline` for the answer to count."""
    try:
        env = _env(event)
        notice, crossing = selected(env)
        stop = stop_selected(env)
        safety = safety_selected(env)
        if notice is None and crossing is None and stop is None and safety is None:
            return None
        if getattr(event, "agent_id", None) is not None and notice is None:
            return None                  # an agent has no crossing, no safety and no stop
        return observe(event, notice=notice, crossing=crossing, stop=stop, safety=safety)
    except Exception:  # noqa: BLE001 - the listener fails open
        _fail("listener", "the warn-at mark failed on a tool call; it adds nothing")
        return None


def observe(event, *, notice: str | None, crossing: str | None, stop: str | None = None,
            safety: str | None = None, now: float | None = None) -> str | None:
    """One after-tool event with the marks in force (`on_tool` without the selection
    and the fail-open wrap). `now` stands in for the wall clock; the time left before
    the event's `deadline` is read on `time.monotonic()`. The main session's first step
    with a safety stamped writes the session's file, so it holds the rise from then on."""
    harness = _text(getattr(event, "harness", None))
    session_id = _text(getattr(event, "session_id", None))
    if harness is None or session_id is None or not _reads(harness):
        return None
    if now is None:
        import time

        now = time.time()
    agent_id = _text(getattr(event, "agent_id", None))
    session = _session(harness, session_id)
    with session.lock:
        reader = session.reader(agent_id)
        if agent_id is None and crossing is not None:
            session.signs = True                 # the main session made a request
    if agent_id is not None:                     # a percent is the main session's alone
        wanted = {NOTICE: notice if notice is None or notice in MARKS
                  else AGENT_PERCENT_MARK}
    else:
        wanted = {NOTICE: notice, CROSSING: crossing, SAFETY: safety}
    wanted = {name: mark for name, mark in wanted.items() if mark is not None}
    stop = stop if agent_id is None else None
    marks = _marks_of(notice, crossing, safety)
    due: _Due | None = None                      # the line to send and what it fires
    crossed: Crossing | None = None
    stopped: str | None = None
    changed = stepped = False
    if reader.lock.acquire(blocking=False):  # held: this call answers the waiting lines
        stepped = True
        try:
            due, crossed, stopped, changed = _step(session, reader, event, wanted, stop,
                                                   now)
        finally:
            reader.lock.release()
    if safety is not None and agent_id is None:
        with session.lock:
            changed = changed or session.rise is None     # the file's first write
    reminded = (agent_id is None and crossing is not None and crossed is None
                and _remind_at_tool(session, event, crossing))
    owed, entries = (_due(session, crossed) if (stepped or reminded) and CROSSING in wanted
                     else (None, []))
    if changed or entries or reminded:
        _save(session, reader, marks, now)
    handed = _ask(session, reader, owed, entries, marks, now)
    if not in_time(event):                       # turns would drop the answer
        with session.lock:
            handed = _standing(session, owed, handed)
            if handed:
                session.wait(handed, owed)
            if stopped:
                session.wait([stopped])
        if entries or stopped:
            _save(session, reader, marks, now)
        return None
    own: str | None = None
    with session.lock:
        handed = _standing(session, owed, handed)
        if handed:
            session.told(now)
        if due is not None and due.fire(reader):  # no other call has sent it meanwhile
            own = due.line
            if agent_id is not None:
                session.wait([f"subagent {agent_label(agent_id)} {own}"])
        if own is not None and agent_id is None and handed:
            # one line: the notice or the safety's, then each handler's
            own = (own + " " if own.endswith(".") else own + ". ") + ". ".join(handed)
            handed = []
        lines = ([own] if own else []) + handed + ([stopped] if stopped else [])
        sent = agent_id is None and session.sendable()
        if sent:
            lines.extend(session.take(now))
    if own is not None or sent or entries:
        _save(session, reader, marks, now)
    return "\n".join(lines) if lines else None


def on_prompt(event) -> str | None:
    """turns' prompt listener: what the fired crossing still owes and the lines that wait
    for the main session, when a prompt comes before the next tool call; else None.

    A prompt that tells the end of a task (sessions' `ended_tasks`) takes the main
    reader's step for the crossing mark alone, so a crossing the turn's last request
    passed fires here and its handlers are asked here; no notice and no stop is fired.
    When the crossing was fired already and the task is one of the main session's own
    subagents, the handlers are asked again (`_remind`). Any other prompt reads no record
    and fires nothing."""
    try:
        env = _env(event)
        notice, crossing = selected(env)
        safety = safety_selected(env)
        if (notice is None and crossing is None and safety is None
                and stop_selected(env) is None):
            return None
        harness = _text(getattr(event, "harness", None))
        session_id = _text(getattr(event, "session_id", None))
        if (getattr(event, "agent_id", None) is not None or harness is None
                or session_id is None or not _reads(harness)):
            return None
        import time

        now = time.time()
        marks = _marks_of(notice, crossing, safety)
        session = _session(harness, session_id)
        with session.lock:
            reader = session.reader(None)
            if crossing is not None and getattr(event, "opens", None) is True:
                session.signs = True             # the turn before this one has ended
        crossed, changed, reminded, fresh = (
            _prompt_end(session, reader, event, crossing, now) if crossing is not None
            else (None, False, False, False))
        owed, entries = (_due(session, crossed, fresh=fresh) if crossing is not None
                         else (None, []))
        if entries or changed or reminded:
            _save(session, reader, marks, now)
        handed = _ask(session, reader, owed, entries, marks, now)
        with session.lock:
            lines = _standing(session, owed, handed)
            if lines:
                session.told(now)
            sent = session.sendable(fresh=fresh)
            if sent:
                lines = lines + session.take(now, fresh=fresh)
        if entries or sent:
            _save(session, reader, marks, now)
        return "\n".join(lines) if lines else None
    except Exception:  # noqa: BLE001 - the listener fails open
        _fail("prompt", "the lines waiting for the session could not be given at a prompt")
        return None


def on_turn(event) -> None:
    """turns' `turn` listener: a main-loop turn ended, whatever its outcome, which shows
    that the main session made a new request since the fired crossing's last line. It
    looks the session up and never makes one or reads its file; with no crossing mark,
    or a session this process doesn't hold, it does nothing. Answers None."""
    try:
        if getattr(event, "agent_id", None) is not None:
            return None
        if selected(_env(event))[1] is None:
            return None
        key = (_text(getattr(event, "harness", None)),
               _text(getattr(event, "session_id", None)))
        with _sessions_lock:
            session = _sessions.get(key)
        if session is not None:
            with session.lock:
                session.signs = True
    except Exception:  # noqa: BLE001 - the listener fails open
        _fail("turn", "a turn's end could not be noted for the crossing's reminder")
    return None


def _prompt_end(session: _Session, reader: _Reader, event, crossing: str,
                now: float) -> tuple:
    """What a main-session prompt that may tell a task's end does for the crossing: the
    crossing that fired at its step, whether a fired purpose changed, whether a reminder
    was opened, and whether the step was the main reader's first read and complete
    (`_Session.is_current`). A fault costs the reminder alone, logged once."""
    crossed: Crossing | None = None
    changed = reminded = fresh = False
    try:
        from moxi_sessions import api as sessions

        ended = sessions.ended_tasks(getattr(event, "text", None))
        if not ended:
            return crossed, changed, reminded, fresh
        if reader.lock.acquire(blocking=False):  # held: the holder reads the record
            try:
                first = reader.cursor is None
                _due_notice, crossed, _stopped, changed = _step(
                    session, reader, event, {CROSSING: crossing}, None, now)
                fresh = first
            finally:
                reader.lock.release()
        if crossed is None and _fired(session, crossing) and _counts(session, event, ended):
            reminded = _remind(session, crossing)
    except Exception:  # noqa: BLE001 - only the reminder is lost; waiting lines still go
        _fail("reminder", "a subagent's end could not be read for the crossing's reminder")
    return crossed, changed, reminded, fresh


def _remind_at_tool(session: _Session, event, crossing: str) -> bool:
    """Open a reminder for the end of a foreground subagent that a main-session `Agent`
    (or `Task`) call tells: its result names an ended agent (sessions'
    `ended_subagent`), or the call failed, or its result was too big to be handed in.
    True when one was opened. A fault costs the reminder alone, logged once."""
    try:
        if getattr(event, "tool", None) not in AGENT_TOOLS:
            return False
        if getattr(event, "is_error", None) is not True and getattr(
                event, "tool_io_dropped", None) is not True:
            response = getattr(event, "tool_response", None)
            if response is None:
                return False
            from moxi_sessions import api as sessions

            if sessions.ended_subagent(response) is None:
                return False
        return _fired(session, crossing) and _remind(session, crossing)
    except Exception:  # noqa: BLE001 - only the reminder is lost
        _fail("reminder", "a subagent's end could not be read for the crossing's reminder")
        return False


def _fired(session: _Session, crossing: str) -> bool:
    """Whether the main reader holds the crossing of mark `crossing` fired."""
    with session.lock:
        main = session.readers.get(None)
        held = main.purposes.get(CROSSING) if main is not None else None
        return held is not None and held.mark == crossing and held.fired_at is not None


def _stands(main: _Reader) -> bool:
    """Whether `main`'s newest reading is at or above its fired crossing's threshold (true
    when that threshold is not known)."""
    held = main.purposes.get(CROSSING)
    if held is None or held.fired_at is None or not main.fold.calls:
        return False
    return held.threshold is None or main.fold.last_context >= held.threshold


def _counts(session: _Session, event, ended: tuple) -> bool:
    """Whether one of the task ids `ended` is a subagent of the main session that a plugin
    did not start, by sessions' `subagents` of the main session's source. An id the
    listing doesn't hold is a background shell or the like, unless the listing, or a part
    of it, could not be read: then it counts. An entry is a plugin's only when it is
    marked `plugin_steered` and its own starting call is a plugin's (`toolu_plugin_`);
    the notice's own call is never read."""
    try:
        source = _main_source(session, event)
        if source is None:
            return True
        from moxi_sessions import api as sessions

        listing = sessions.subagents(source)
    except Exception:  # noqa: BLE001 - a listing that can't be read can't tell
        _fail("listing", "the main session's subagents could not be listed; every ended "
                         "task counts as one of them")
        return True
    entries = {entry.agent_id: entry for entry in listing.entries}
    whole = listing.state in ("listed", "none") and not listing.unreadable_parts
    for task_id in ended:
        entry = entries.get(task_id)
        if entry is None:
            if not whole:
                return True
            continue
        if not _plugins(entry):
            return True
    return False


def _plugins(entry) -> bool:
    """Whether a subagent's listed entry is a helper a plugin started: marked
    `plugin_steered` and started by a call of a plugin's, an id `toolu_plugin_` that
    does not go on with `toolu_`."""
    call = entry.tool_use_id
    prefix = "toolu_plugin_"
    return (entry.plugin_steered is True and isinstance(call, str)
            and call.startswith(prefix) and not call[len(prefix):].startswith("toolu_"))


def _remind(session: _Session, crossing: str) -> bool:
    """Open a reminder: a new account for the fired crossing, its `Crossing` marked as a
    reminder, every handler owed, to be asked as a later try is (`_due`). Nothing is
    opened while the crossing's account is still open (its line is on its way), nor when
    a line went out and nothing since shows a new request (`_Session.shows_new_request`).
    True when one was opened."""
    names = {_name(entry) for entry in handlers()}
    if not names:
        return False
    with session.lock:
        main = session.readers.get(None)
        held = main.purposes.get(CROSSING) if main is not None else None
        if held is None or held.mark != crossing or held.fired_at is None:
            return False
        if session.owed is not None and session.owed.is_open():
            return False
        if not session.shows_new_request():
            return False
        owed = _Owed(Crossing(session.harness, session.session_id, held.mark, held.tokens,
                              held.threshold, held.model, held.fired_at, is_reminder=True))
        owed.tries = {name: 0 for name in names}
        session.owed = owed
    return True


class _Due:
    """The line a reading calls for, of the notice, the safety or one for both, which
    `observe` sends only when its answer goes out in time. `fires` holds what the line
    fires, the speaking purpose first: `(purpose, mark, threshold, window)` each, all at
    the reading's `tokens`, `model` and time `when`."""

    __slots__ = ("line", "fires", "tokens", "model", "when")

    def __init__(self, line: str, fires: list, tokens: int, model: str | None,
                 when: float):
        self.line, self.fires = line, fires
        self.tokens, self.model, self.when = tokens, model, when

    def fire(self, reader: _Reader) -> bool:
        """Mark what the line fires, unless another call fired its speaking purpose
        meanwhile; True when it did. Hold the session's lock."""
        name, mark = self.fires[0][:2]
        if reader.purpose(name, mark).fired_at is not None:
            return False
        for name, mark, limit, window in self.fires:
            held = reader.purpose(name, mark)
            if held.fired_at is None:
                held.fired_at, held.tokens, held.threshold = self.when, self.tokens, limit
                held.model, held.window = self.model, window
        return True


def _due_line(found, reader: _Reader, reached: set, armed: dict, tokens: int,
              shown: str | None, when: float, env) -> _Due | None:
    """The line the notice and the safety call for on one reading, by the rule of "The
    safety and the notice": `armed` maps each of the two still armed to `(mark,
    threshold)`, and `reached` those of them the reading is at or past."""
    if not reached:
        return None
    notice, safety = armed.get(NOTICE), armed.get(SAFETY)
    if safety is None:                           # the notice alone, in its own words
        mark, limit = notice
        line = notice_line(tokens, mark, shown, words=estimate_words(found, mark))
        return _Due(line, [(NOTICE, mark, limit, None)], tokens, shown, when)
    from . import safety as safe
    from .thresholds import window_percent

    window, words = _percent_window(found, reader.context_window, reader.provider, env)
    n = window_percent(safety[0])
    near = False
    if notice is not None and notice[1] is not None:
        points = window_percent(notice[0])
        points = notice[1] * 100 / window if points is None else points
        near = abs(points - n) < NEAR_POINTS
    lower = min(safety[1], notice[1]) if near else None
    if SAFETY in reached:
        fires = [(SAFETY, safety[0], lower or safety[1], window)]
        if notice is not None and (near or NOTICE in reached):
            fires.append((NOTICE, notice[0], lower or notice[1], None))
        line = safe.line(tokens, window, n, words=words, env=env)
        return _Due(line, fires, tokens, shown, when)
    mark, limit = notice
    said = notice_line(tokens, mark, shown, words=estimate_words(found, mark))
    if not near:
        return _Due(said, [(NOTICE, mark, limit, None)], tokens, shown, when)
    return _Due(safe.near_line(said, n, env=env),
                [(NOTICE, mark, lower, None), (SAFETY, safety[0], lower, window)],
                tokens, shown, when)


def _step(session: _Session, reader: _Reader, event, wanted: dict[str, str],
          stop: str | None, now: float) -> tuple:
    """The reader's one step, under its lock: read and fold, fire and re-arm, and publish
    the floor's facts. Returns the line that is due (`_Due`, of the notice, the safety or
    both, which `observe` fires only when its answer goes out in time), the crossing,
    the stop text and whether a fired purpose changed. The safety arming again starts a
    new rise."""
    from . import thresholds

    with session.lock:
        began = session.readies
    due: _Due | None = None
    crossed: Crossing | None = None
    stopped: str | None = None
    changed = False
    try:
        source = (_main_source(session, event) if reader.agent_id is None
                  else _agent_source(session, reader, event))
        catching = (_read(reader, source, opencode=session.harness == "opencode")
                    if source is not None else False)
    except Exception:  # noqa: BLE001 - no reading; waiting lines still go out
        _fail("read", "a session's records could not be read for the warn-at mark")
        return due, crossed, stopped, changed
    state = reader.fold
    marks = sorted({*wanted.values(), *([stop] if stop else [])})
    found = thresholds.point(state, marks=marks) if state.calls else None
    if found is not None:
        bound_thresholds(found, hard_mark=stop, reported_window=reader.context_window,
                         provider=reader.provider, env=_env(event))
    live = dict(found.marks) if found is not None else {}
    if stop in wanted.values() and estimate_words(found) is not None:
        # One mark is the stop and the notice or crossing: an assumed window caps the
        # latter two and never the stop, so they have a threshold of their own.
        apart = thresholds.point(state, marks=[stop])
        bound_thresholds(apart, hard_mark=None, reported_window=reader.context_window,
                         provider=reader.provider, env=_env(event))
        live[stop] = apart.marks[stop]
    if found is not None and not catching:
        tokens = state.last_context
        shown = found.model or thresholds.base_model(state.model) or state.model
        when = now if reader.at is None else reader.at
        armed: dict[str, tuple] = {}             # the notice and the safety, still armed
        reached: set[str] = set()
        with session.lock:
            for name, mark in wanted.items():
                held = reader.purpose(name, mark)
                limit = live[mark].tokens
                if held.fired_at is not None:
                    fired_at = held.threshold if held.threshold is not None else limit
                    if fired_at is not None and tokens < fired_at:
                        held.rearm()
                        changed = True
                        if name == CROSSING:
                            session.forget_crossing()
                        if name == SAFETY:
                            session.rise = rise_text(now, session.rise)
                    continue
                if name in (NOTICE, SAFETY):     # fired by `observe`, once it is in time
                    armed[name] = (mark, limit)
                    if limit is not None and tokens >= limit:
                        reached.add(name)
                    continue
                if limit is None or tokens < limit:
                    continue
                held.fired_at, held.tokens, held.threshold = when, tokens, limit
                held.model = shown
                changed = True
                crossed = Crossing(session.harness, session.session_id, mark, tokens,
                                   limit, shown, when)
                session.forget_crossing()        # one of another mark, if any
                session.owed = _Owed(crossed)
        due = _due_line(found, reader, reached, armed, tokens, shown, when, _env(event))
        if stop is not None:
            stopped = _stop(session, stop, tokens, shown, when, _env(event),
                            found.marks[stop].tokens,
                            found if found.estimate is not None else None,
                            reader.provider)
        if estimate_words(found) is not None and _tell(session, found, reader.provider,
                                                       now):
            changed = True
    # `live` holds the lower of a shared mark's two thresholds, so no firing is skipped.
    floors = {mark: thresholds.floor_of(each, state) for mark, each in live.items()}
    with session.lock:
        reader.caught_up = state.calls > 0 and not catching
        reader.settled = state.is_settled
        reader.floors = floors
        if (reader.agent_id is None and session.unsettled is not None
                and began >= session.unsettled):
            session.unsettled = None
    return due, crossed, stopped, changed


def _tell(session: _Session, point, provider: str | None, now: float) -> bool:
    """Tell the main session, once per model, that `point`'s marks are estimates: add
    `moxi_usage.estimates.line_of` to its waiting lines and record the model as told,
    in one hold of the session's lock. True when it did; False for a model already told,
    which costs a lookup in memory."""
    model = point.model
    with session.lock:
        if model in session.models_told:
            return False
    from . import estimates

    said = estimates.line_of(point)
    kept = estimates.record(point, provider)
    if said is None or kept is None:
        return False
    with session.lock:
        if model in session.models_told:            # another reader told it meanwhile
            return False
        session.models_told[model] = {**kept, "at": now}
        session.wait([said])
    return True


def _stop(session: _Session, mark: str, tokens: int, model: str | None, when: float,
          env, limit: int | None, point=None, provider: str | None = None) -> str | None:
    """Fire the main session's stop when `tokens` is at or above the stop mark's threshold
    `limit` and it has not latched: write the latch and give the stop text. None
    otherwise, and when the latch can't be written (logged once). `point` is the reader's
    point when its marks may be an estimate: the latch then keeps what the mark rested on,
    and the text says it."""
    from . import stop

    if limit is None or tokens < limit:
        return None
    if stop.latched(session.harness, session.session_id) is not None:
        return None
    kept = None
    if estimate_words(point) is not None:
        from .estimates import record

        kept = record(point, provider)
    try:
        made = stop.latch(session.harness, session.session_id, mark=mark, tokens=tokens,
                          threshold=limit, model=model, at=when,
                          purpose=stop.way_out(env), estimate=kept)
    except Exception:  # noqa: BLE001 - no latch: the next reading past the mark tries again
        _fail("stop", "the stop latch could not be written; the stop has not fired")
        return None
    if not made:
        return None
    held = stop.latched(session.harness, session.session_id)
    return stop.stop_text(env) + stop.estimate_sentence(held)


def floor(event) -> int:
    """turns' floor for the after-tool row: the context below which the main loop's
    calls have nothing for the listener to do. Never raises: a fault reads 0."""
    try:
        if getattr(event, "agent_id", None) is not None:
            return 0
        env = _env(event)
        notice, crossing = selected(env)
        stop = stop_selected(env)
        safety = safety_selected(env)
        if notice is None and crossing is None and stop is None and safety is None:
            return NEVER
        harness = _text(getattr(event, "harness", None))
        session_id = _text(getattr(event, "session_id", None))
        if harness is None or session_id is None:
            return 0
        if not _reads(harness):
            return NEVER                         # no records to read, nothing to fire
        if stop is not None:
            from . import stop as stopping

            if stopping.latched(harness, session_id) is not None:
                stop = None                      # a latched stop never fires again
        if notice is None and crossing is None and stop is None and safety is None:
            return NEVER
        session = _session(harness, session_id)
        if (getattr(event, "event", None) == "ready"
                and getattr(event, "source", None) in CYCLE_READY_SOURCES):
            import time

            with session.lock:
                session.readies += 1
                session.unsettled = session.readies
                session.cycle_at = time.time()
            return 0
        wanted = [(name, mark) for name, mark in ((NOTICE, notice), (CROSSING, crossing),
                                                  (SAFETY, safety))
                  if mark is not None]
        lowest = [mark for _name, mark in wanted] + ([stop] if stop is not None else [])
        with session.lock:
            if session.waiting() or session.unsettled is not None:
                return 0
            main = session.readers.get(None)
            if main is None or not main.caught_up or not main.settled:
                return 0
            if any((p := main.purposes.get(name)) is not None and p.mark == mark
                   and p.fired_at is not None for name, mark in wanted):
                return 0
            if any(mark not in main.floors for mark in lowest):
                return 0
            known = [main.floors[mark] for mark in lowest if main.floors[mark] is not None]
        return min(known) if known else 0
    except Exception:  # noqa: BLE001 - a floor's fault is "always call"
        _fail("floor", "the warn-at mark's floor could not be worked out; it reads 0")
        return 0


def gone(event) -> None:
    """The endpoint is ending: delete the fired-purposes files of every session it held,
    and forget them."""
    try:
        held = set()
        with _sessions_lock:
            held.update(_sessions)
            _sessions.clear()
        harness = _text(getattr(event, "harness", None))
        session_id = _text(getattr(event, "session_id", None))
        if harness is not None and session_id is not None:
            held.add((harness, session_id))
        for h, sid in held:
            _delete(h, sid)
    except Exception:  # noqa: BLE001 - fail open
        _fail("gone", "the fired marks could not be deleted; the doctor sweeps them")
    return None


def _delete(harness: str, session_id: str) -> None:
    """Delete one session's file and its lock file, where they are there."""
    path = state_file(harness, session_id)
    if path is None:
        return
    for target in (path, path.with_name(path.name + ".lock")):
        try:
            os.remove(target)
        except FileNotFoundError:
            pass


# --- crossing handlers ------------------------------------------------------------------

_handlers_cache: list = [None]


def handlers() -> list:
    """The `moxi.usage.crossings` entries, read once per process, in name order."""
    if _handlers_cache[0] is None:
        import moxi.modules

        _handlers_cache[0] = list(moxi.modules.extensions(GROUP))
    return _handlers_cache[0]


def handler_wait() -> float:
    """`marks.handler_wait_ms` in seconds; the default when the config can't be read."""
    try:
        from .settings import current

        return max(0, int(current()["marks.handler_wait_ms"])) / 1000.0
    except Exception:  # noqa: BLE001 - fail open to the default
        _fail("wait", "usage's config could not be read; crossing handlers get 200 ms")
        return 0.2


def _due(session: _Session, crossed: Crossing | None, *, fresh: bool = False
         ) -> tuple[_Owed | None, list]:
    """The fired crossing's account and the handlers to ask now, each counted as asked:
    every handler for `crossed`, the crossing that fired on this call, else those still
    owed (they raised on an earlier ask, or a reminder owes them all), once a reading says
    the crossing still stands; `fresh` as `_Session.is_current` takes it."""
    with session.lock:
        owed = session.owed
        if owed is None or (crossed is None and not owed.tries):
            return owed, []
    try:
        entries = handlers()
    except Exception as exc:  # noqa: BLE001 - no handlers is no lines
        _warn(f"the crossing handlers could not be listed, {_described(exc)}; a crossing at "
              f"{owed.crossing.tokens} tokens is told to none")
        return owed, []
    with session.lock:
        if session.owed is not owed or (crossed is not None and owed.crossing is not crossed):
            return owed, []
        if crossed is not None:
            owed.tries = {_name(entry): 0 for entry in entries}
        elif not session.is_current(fresh=fresh):
            return owed, []
        due = [entry for entry in entries
               if _name(entry) in owed.tries and _name(entry) not in owed.asking]
        for name in {_name(entry) for entry in due}:
            owed.tries[name] += 1
            owed.asking.add(name)
    return owed, due


def _ask(session: _Session, reader: _Reader, owed: _Owed | None, entries: list,
         marks: dict, now: float) -> list[str]:
    """Ask the handlers `entries` about `owed`'s crossing and return the lines they gave in
    time. One that answers later has its line added to the session's waiting lines from its
    own thread, and one that raises is left owed until its tries are used up."""
    if owed is None or not entries:
        return []

    def heard(name: str, line: str | None, fault: BaseException | None, *,
              late: bool) -> None:
        with session.lock:
            owed.asking.discard(name)
            tries = owed.tries.get(name, 0)
            lost = fault is not None and tries >= HANDLER_TRIES
            if fault is None or lost:
                owed.tries.pop(name, None)
            stands = session.owed is owed
            if late and line and stands:
                session.wait([line], owed)
        if not stands:
            if late and line:
                _warn(f"crossing handler {name} answered after the context fell below the "
                      "mark; its line is dropped")
        elif lost:
            _warn(f"crossing handler {name} raised on each of {tries} tries; its line for "
                  f"the crossing at {owed.crossing.tokens} tokens is lost: "
                  f"{_described(fault)}")
        elif fault is not None:
            _info(f"crossing handler {name} raised {_described(fault)}; it is asked again "
                  "on the next call")
        if late and stands and _is_live(session):
            _save(session, reader, marks, now)
            with _sessions_lock:
                forgotten = (session.harness, session.session_id) not in _sessions
            if forgotten:                        # `gone` came meanwhile: leave no file
                _delete(session.harness, session.session_id)

    return run_handlers(owed.crossing, entries=entries, heard=heard)


def _standing(session: _Session, owed: _Owed | None, handed: list[str]) -> list[str]:
    """`handed`, the lines just given for `owed`'s crossing, or none when that crossing
    re-armed while its handlers ran. Hold `session.lock`."""
    if not handed or session.owed is owed:
        return handed
    _warn("the context fell below the crossing mark while its handlers ran; their lines "
          "are dropped")
    return []


def _is_live(session: _Session) -> bool:
    """Whether this process still holds `session` (`gone` forgets it)."""
    with _sessions_lock:
        return _sessions.get((session.harness, session.session_id)) is session


def _name(entry) -> str:
    return getattr(entry, "name", "?")


def _described(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def run_handlers(crossing: Crossing, *, wait: float | None = None,
                 entries: list | None = None, heard=None) -> list[str]:
    """Call each crossing handler (or each of `entries`) with `crossing`, one after
    another, each on a thread of its own waited on for at most `wait` seconds
    (`marks.handler_wait_ms`). Returns the lines given in that time, in order. A handler
    that raises, overruns or answers something other than text costs only its own line, and
    is logged.

    `heard(name, line, fault, late=...)` is told of every answer: its line or None, and what
    the handler raised or None, which is then not logged here. An answer that comes after
    the wait is told with `late` true, on the handler's own thread; without `heard` it is
    lost.

    The bound is per handler, not over them all, and turns keeps its own bound over the
    whole listener call (`after_tool.wait_ms`, 300 ms by default). So two handlers that
    each run near their bound can outlast turns' bound; the listener then answers
    nothing, keeps the notice armed and their lines waiting, and the next call sends
    them, while the crossing stays fired. A handler is meant to return at once and start
    slow work detached."""
    import threading

    if entries is None:
        try:
            entries = handlers()
        except Exception:  # noqa: BLE001 - no handlers is no lines
            _fail("handlers", "the crossing handlers could not be listed")
            return []
    if not entries:
        return []
    bound = handler_wait() if wait is None else wait
    lines: list[str] = []
    for entry in entries:
        name = _name(entry)
        gate = _thread.allocate_lock()           # over `box` and `left`
        box: list = []
        left: list = []                          # filled once the wait is over

        def call(entry=entry, name=name, gate=gate, box=box, left=left) -> None:
            try:
                found = (_line_of(name, entry.load()(crossing)), None)
            except BaseException as exc:  # noqa: BLE001 - a handler's fault is its own
                found = (None, exc)
            with gate:
                box.append(found)
                late = bool(left)
            if late and heard is not None:
                heard(name, *found, late=True)

        worker = threading.Thread(target=call, daemon=True,
                                  name=f"usage-crossing-{name}")
        try:
            worker.start()
        except RuntimeError as exc:              # no thread to be had
            box.append((None, exc))
        else:
            worker.join(bound)
        with gate:
            if not box:
                left.append(True)
        if left:
            _warn(f"crossing handler {name} did not answer within {int(bound * 1000)} ms; "
                  "usage answers this call without its line")
            continue
        line, fault = box[0]
        if heard is not None:
            heard(name, line, fault, late=False)
        elif fault is not None:
            _warn(f"crossing handler {name} raised {_described(fault)}; "
                  "its line is left out")
        if line:
            lines.append(line)
    return lines


def _line_of(name: str, value) -> str | None:
    """A handler's answer as its line, None when it has none to give."""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    _warn(f"crossing handler {name} answered a {type(value).__name__}, not text; "
          "its line is left out")
    return None


# --- logging ----------------------------------------------------------------------------

_said: set[str] = set()


def _fail(kind: str, message: str) -> None:
    """Log `message` with the exception being handled, once per kind per process."""
    if kind in _said:
        return
    _said.add(kind)
    import logging

    logging.getLogger(LOGGER).warning(message, exc_info=True)


def _warn(message: str) -> None:
    import logging

    logging.getLogger(LOGGER).warning(message)


def _info(message: str) -> None:
    import logging

    logging.getLogger(LOGGER).info(message)


__all__ = [
    "AGENT_PERCENT_MARK",
    "ARMED_AT_KEY",
    "COMMIT_MARGIN_S",
    "CROSSING",
    "CROSSING_AT_ENV",
    "CYCLE_READY_SOURCES",
    "Crossing",
    "GROUP",
    "MAIN_READER",
    "MARKS",
    "NEAR_POINTS",
    "NEVER",
    "NOTICE",
    "OFF",
    "PURPOSES",
    "QUEUE_STOP_WAY_OUT",
    "READ_MAX_MIB",
    "RISE_FORMAT",
    "SAFETY",
    "SAFETY_AT_ENV",
    "SCHEMA",
    "STATE_DIR",
    "STOP",
    "STOP_AT_ENV",
    "STOP_HANDOFF_ENV",
    "STOP_HANDOFFS_ENV",
    "STOP_WAY_OUT_ENV",
    "TOLD_KEY",
    "WAITING_CHARS",
    "WARN_AT_ENV",
    "agent_label",
    "cut_line",
    "estimate_words",
    "floor",
    "gone",
    "handler_wait",
    "handlers",
    "in_time",
    "notice_line",
    "observe",
    "on_prompt",
    "on_tool",
    "on_turn",
    "read_record",
    "reset",
    "rise_text",
    "run_handlers",
    "safe_id",
    "safety_selected",
    "selected",
    "state_dir",
    "state_file",
    "stop_selected",
    "thousands",
    "told_record",
    "waiting_cut",
]

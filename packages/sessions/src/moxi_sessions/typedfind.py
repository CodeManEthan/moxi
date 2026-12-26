"""The search of the prompts a person typed, for the page's `find`: asked of the entry
point of `GROUP` (memory's `find_typed`, when memory is installed), never imported.

**The entry.** `find_typed(text, *, timeout_s)` answers a dict from `(harness, session
id)` to the time and text of that session's newest matching prompt, read by position;
`{}` for no match, and `{}` for an empty `text` whenever it can answer; None when it can't
answer now; and raises `TimeoutError` when `timeout_s` runs out. The entries are read
with `moxi.modules.extensions` on the first ask's own thread, before it loads the entry,
once for an `Asker`'s life (a read that raises is an error of that ask, and the next ask
reads again). Once the read found none, nothing is asked and no thread starts. With
several, the first that loads is called. sessions never imports memory.

**The rule.** `Asker.find` keeps it:

1. An ask is one call of the entry for one text, on a daemon thread of its own, with
   `timeout_s` `ASK_TIMEOUT_S`. A request whose text is being asked already joins that
   ask; another text starts its own, side by side.
2. A request waits `WAIT_S` at most from its own start (`started`), the read of the
   entries, the entry's first load and memory's own wait included: none of them runs on
   the request's thread.
3. An answer is kept for its text when it lands, also after every request stopped
   waiting. The newest `KEPT_TEXTS` texts are kept.
4. A request gets, the first that applies: its ask's answer, when that landed by the
   request's deadline (`started` plus `wait_s`, by the asker's clock, noted as the
   answer is published); the kept answer for the same text; nothing, and `is_late` says
   so. An ask that found no entry gives `NOTHING` in the same way, and changes and logs
   nothing else.
5. None, or an error other than `TimeoutError`, says memory can't search now: it drops
   every kept answer, and the request gets no matches (`matches` None) and isn't late.
   An entry that won't load is such an error. Each kind of error is logged once.
   `TimeoutError` is late: it drops nothing and changes nothing.
6. `finds_typed` is what the ask that returned last said, whatever its text: true for an
   answer, false for None or an error, unchanged by `TimeoutError`. It is false until an
   ask has returned.
7. At most `ASKS_MAX` asks run at once, those past their time included; with that many
   out, a new text starts none and is late. An ask that hasn't returned `ASK_TIMEOUT_S`
   after its start is logged once per entry name. No timer runs: that is looked at by the
   next request that asks, and when the ask itself returns.

**What is kept.** When an answer lands, each prompt is cut at once to its line
(`typed_line`), and only the line and its time are kept.

**The log.** A line names the entry point and the kind of failure: an exception's type,
never its message or traceback, and never the words looked for or a prompt. Each line is
written once per key. What to write is settled under the asker's lock and written after it
is let go: a request's thread writes none, and hands its lines to a thread of their own
(with no thread to be had, they are not written); an ask's thread writes its own after it
let its waiters go.

`shared()` is the process's one asker, which the page's handlers ask; `reset()` makes it
anew, with other times for a test.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from moxi import modules

#: The extension group whose entry searches the typed prompts.
GROUP = "moxi.sessions.typed"

#: How long a request waits for its ask, from its own start, in seconds.
WAIT_S = 0.5
#: The `timeout_s` an ask hands the entry, and the age past which an ask is logged.
ASK_TIMEOUT_S = 10.0
#: How many texts' answers are kept.
KEPT_TEXTS = 8
#: The most asks out at once.
ASKS_MAX = 4
#: About how many characters a row's line holds, and how many of them stand before the
#: first word found.
LINE_CHARS = 160
LINE_LEAD_CHARS = 50

#: What stands at an end of a line that was cut.
CUT = "…"

log = logging.getLogger("moxi.sessions.page")


class Line(NamedTuple):
    """A session's newest matching prompt as a row shows it: its time (epoch seconds, or
    None) and its line."""

    at: float | None
    text: str


@dataclass(frozen=True)
class Found:
    """What a request gets: `matches` by `(harness, session)`, None when memory can't
    search now or nothing was asked; `is_late` when the answer didn't come in time and
    no answer was kept for the text; and `finds_typed` (rule 6)."""

    matches: Mapping[tuple[str, str], Line] | None
    is_late: bool
    finds_typed: bool


#: The answer when nothing is asked.
NOTHING = Found(None, is_late=False, finds_typed=False)


@dataclass(eq=False)
class _Ask:
    text: str
    started: float
    name: str
    done: threading.Event = field(default_factory=threading.Event)
    #: `answer`, `none` (None or an error), `late` (`TimeoutError`) or `nothing` (no
    #: entry in the group), once done.
    outcome: str | None = None
    lines: dict[tuple[str, str], Line] | None = None
    #: When it landed, by the asker's clock: set with `outcome`, under the lock.
    landed: float = math.inf
    is_past: bool = False


#: What `_join_or_start` gives when the group's entries were read and there is none.
_NO_ENTRY = object()

#: A log line to write once the lock is let go: its message and its arguments.
_Said = tuple[str, tuple[Any, ...]]


# -- the line -----------------------------------------------------------------------------------

def _folded_place(text: str, words: Sequence[str]) -> int | None:
    """The earliest index in `text` at which one of `words` stands, case folded, or None.
    Where case folding changes a character's length, the place is mapped back to the
    character it came from."""
    needles = [w.casefold() for w in words if w]
    needles = [n for n in needles if n]
    if not needles:
        return None
    folded = text.casefold()
    owner: list[int] | None = None
    if len(folded) != len(text):
        parts = [c.casefold() for c in text]
        folded = "".join(parts)
        owner = [i for i, part in enumerate(parts) for _ in part]
    places = [p for p in (folded.find(n) for n in needles) if p >= 0]
    if not places:
        return None
    first = min(places)
    return first if owner is None else owner[first]


def typed_line(prompt: str, words: Sequence[str]) -> str:
    """About `LINE_CHARS` characters of `prompt` around the earliest place one of `words`
    stands, upper and lower case alike; the prompt's start when none can be placed. Runs
    of blanks and line breaks read as one space, and `CUT` stands at an end that was cut.
    Plain text: nothing in it is escaped or marked."""
    text = " ".join(prompt.split())
    place = _folded_place(text, words)
    start = 0 if place is None else max(0, min(place - LINE_LEAD_CHARS,
                                               len(text) - LINE_CHARS))
    end = min(len(text), start + LINE_CHARS)
    return (CUT if start > 0 else "") + text[start:end] + (CUT if end < len(text) else "")


def _at(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _lines(answer: Mapping[Any, Any], words: Sequence[str]) -> dict[tuple[str, str], Line]:
    """An entry's answer as lines; an item that isn't a pair of texts to a time and a
    text is passed over."""
    out: dict[tuple[str, str], Line] = {}
    for key, value in answer.items():
        if not (isinstance(key, tuple) and len(key) == 2
                and all(isinstance(part, str) for part in key)):
            continue
        try:
            at, prompt = value[0], value[1]
        except (TypeError, IndexError, KeyError):
            continue
        if isinstance(prompt, str):
            out[key] = Line(_at(at), typed_line(prompt, words))
    return out


# -- the asker ----------------------------------------------------------------------------------

class Asker:
    """The rule of the module's text, over the entries of `GROUP`, with its times.

    `_lock` is held for reads and writes of the asker's own fields alone, never over the
    read of the entries, a load, a call of the entry, a log line or the start of a
    thread. `_load_lock` is held by an ask's thread alone, over the read of the entries
    and the load, so two asks don't read them twice; a request never takes it."""

    def __init__(self, *, wait_s: float = WAIT_S, ask_timeout_s: float = ASK_TIMEOUT_S,
                 kept_texts: int = KEPT_TEXTS, asks_max: int = ASKS_MAX,
                 clock: Callable[[], float] = time.monotonic):
        self.wait_s = wait_s
        self.ask_timeout_s = ask_timeout_s
        self.kept_texts = kept_texts
        self.asks_max = asks_max
        self.clock = clock
        self._lock = threading.Lock()
        self._load_lock = threading.Lock()
        #: The group's entries, once a read of them ended without raising.
        self._entries: list[Any] | None = None
        #: The name a log line gives before an ask has its own entry's.
        self._name = GROUP
        self._loaded: Callable[..., Any] | None = None
        self._loaded_name = ""
        self._asks: dict[str, _Ask] = {}
        self._kept: OrderedDict[str, dict[tuple[str, str], Line]] = OrderedDict()
        self._finds = False
        self._logged: set[tuple[str, ...]] = set()

    # what a request asks

    def find(self, text: str, *, started: float) -> Found:
        """The prompts that match `text` for a request that started at `started` (this
        asker's clock), by its deadline, `started` plus `wait_s`: see the module's rule."""
        deadline = started + self.wait_s
        ask = self._join_or_start(text)
        if ask is _NO_ENTRY:
            return NOTHING
        if ask is not None:
            ask.done.wait(max(0.0, deadline - self.clock()))
        with self._lock:
            if ask is not None and ask.landed <= deadline:
                if ask.outcome == "answer":
                    return Found(ask.lines, is_late=False, finds_typed=self._finds)
                if ask.outcome == "none":
                    return Found(None, is_late=False, finds_typed=self._finds)
                if ask.outcome == "nothing":
                    return NOTHING
            kept = self._kept.get(text)
            return Found(kept, is_late=kept is None, finds_typed=self._finds)

    @property
    def finds_typed(self) -> bool:
        with self._lock:
            return self._finds

    def asks_out(self) -> int:
        """How many asks have not returned."""
        with self._lock:
            return len(self._asks)

    def kept(self, text: str) -> dict[tuple[str, str], Line] | None:
        """The answer kept for `text`, or None."""
        with self._lock:
            return self._kept.get(text)

    def _join_or_start(self, text: str) -> Any:
        """The ask for `text` out now, or a new one on a thread of its own; None when
        `asks_max` are out or no thread could start; `_NO_ENTRY` when the group was read
        and holds none. What it logs is handed to a thread of its own."""
        now = self.clock()
        said: list[_Said] = []
        ask: _Ask | None = None
        is_new = False
        with self._lock:
            if self._entries is not None and not self._entries:
                return _NO_ENTRY
            for out in self._asks.values():
                said += self._look_past(out, now)
            ask = self._asks.get(text)
            if ask is None:
                if len(self._asks) >= self.asks_max:
                    said += self._once(("full", self._name), "%s: %d searches of typed "
                                       "prompts are out, so no other text is asked",
                                       self._name, len(self._asks))
                else:
                    ask = self._asks[text] = _Ask(text, now, self._name)
                    is_new = True
        if is_new:
            try:
                threading.Thread(target=self._run, args=(ask,),
                                 name="moxi-sessions-typed", daemon=True).start()
            except RuntimeError as exc:
                # No thread could start: the ask is not out, and the request is late.
                with self._lock:
                    del self._asks[text]
                said += self._error(self._name, exc, what="couldn't start")
                ask = None
        self._hand_over(said)
        return ask

    # the ask's thread

    def _run(self, ask: _Ask) -> None:
        said: list[_Said] = []
        try:
            outcome, lines = self._call(ask, said)
        except Exception as exc:  # noqa: BLE001 - a failure of ours is the ask's error
            said += self._error(ask.name, exc)
            outcome, lines = "none", None
        with self._lock:
            ask.outcome, ask.lines, ask.landed = outcome, lines, self.clock()
            if outcome == "answer":
                self._kept[ask.text] = lines or {}
                self._kept.move_to_end(ask.text)
                while len(self._kept) > self.kept_texts:
                    self._kept.popitem(last=False)
                self._finds = True
            elif outcome == "none":
                self._kept.clear()
                self._finds = False
            said += self._look_past(ask, ask.landed)
            del self._asks[ask.text]
            ask.done.set()
        self._write(said)

    def _call(self, ask: _Ask,
              said: list[_Said]) -> tuple[str, dict[tuple[str, str], Line] | None]:
        find_typed = self._load(ask, said)
        if find_typed is _NO_ENTRY:
            return "nothing", None
        if find_typed is None:
            return "none", None
        try:
            answer = find_typed(ask.text, timeout_s=self.ask_timeout_s)
        except TimeoutError:
            return "late", None
        except Exception as exc:  # noqa: BLE001 - an optional module's failure
            said += self._error(ask.name, exc)
            return "none", None
        if answer is None:
            return "none", None
        if not isinstance(answer, Mapping):
            said += self._error(ask.name, TypeError())
            return "none", None
        return "answer", _lines(answer, ask.text.split())

    def _load(self, ask: _Ask, said: list[_Said]) -> Any:
        """The entry to call: the first of the group that loads, kept once loaded; the
        group is read first, once it has been read without raising. `_NO_ENTRY` when it
        holds none; None, each failure logged once, when the read raises or none loads."""
        with self._load_lock:
            if self._loaded is not None:
                with self._lock:
                    ask.name = self._loaded_name
                return self._loaded
            with self._lock:
                entries = self._entries
            if entries is None:
                try:
                    entries = list(modules.extensions(GROUP))
                except Exception as exc:  # noqa: BLE001 - a read of the group that fails
                    said += self._error(GROUP, exc, what="couldn't be found")
                    return None
                with self._lock:
                    self._entries = entries
                    if entries:
                        self._name = entries[0].name
            if not entries:
                return _NO_ENTRY
            for entry in entries:
                with self._lock:
                    ask.name = entry.name
                try:
                    loaded = entry.load()
                except Exception as exc:  # noqa: BLE001 - an entry that won't load
                    said += self._error(entry.name, exc, what="won't load")
                    continue
                if callable(loaded):
                    self._loaded, self._loaded_name = loaded, entry.name
                    with self._lock:
                        self._name = entry.name
                    return loaded
                said += self._error(entry.name, TypeError(), what="won't load")
            return None

    # the log: what to write is settled under the lock, and written after it

    def _look_past(self, ask: _Ask, now: float) -> list[_Said]:
        """The line, once per entry name, for an ask out `ask_timeout_s` or more. Under
        the lock."""
        if ask.is_past or now - ask.started < self.ask_timeout_s:
            return []
        ask.is_past = True
        return self._once(("past", ask.name), "%s: a search of typed prompts didn't "
                          "answer within %g s", ask.name, self.ask_timeout_s)

    def _error(self, name: str, exc: BaseException, *,
               what: str = "failed") -> list[_Said]:
        """The line, once per entry, kind of failure and type, that `name` failed. Not
        under the lock."""
        kind = type(exc).__name__
        with self._lock:
            return self._once(("error", name, what, kind),
                              "%s: the search of typed prompts %s (%s)", name, what, kind)

    def _once(self, key: tuple[str, ...], message: str, *args: Any) -> list[_Said]:
        """The line for `key` the first time it is asked for, else none. Under `_lock`."""
        if key in self._logged:
            return []
        self._logged.add(key)
        return [(message, args)]

    @staticmethod
    def _write(said: list[_Said]) -> None:
        """Writes the lines: on an ask's thread after its waiters were let go, or on a
        thread of their own. Not under the lock."""
        for message, args in said:
            log.warning(message, *args)

    def _hand_over(self, said: list[_Said]) -> None:
        """Writes a request's lines on a thread of their own, as a log handler may be
        slow; with none to be had, nothing is written. Each line comes once per key, so
        these threads are few."""
        if not said:
            return
        try:
            threading.Thread(target=self._write, args=(said,),
                             name="moxi-sessions-typed-log", daemon=True).start()
        except RuntimeError:
            pass


_shared: Asker | None = None
_shared_lock = threading.Lock()


def shared() -> Asker:
    """The process's one asker."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = Asker()
        return _shared


def reset(**times: Any) -> Asker:
    """Makes the process's asker anew, with nothing read, asked or kept; `times` are
    `Asker`'s keywords, for a test that waits less. An ask still out on the old one
    lands there."""
    global _shared
    with _shared_lock:
        _shared = Asker(**times)
        return _shared


__all__ = [
    "ASKS_MAX",
    "ASK_TIMEOUT_S",
    "Asker",
    "CUT",
    "Found",
    "GROUP",
    "KEPT_TEXTS",
    "LINE_CHARS",
    "LINE_LEAD_CHARS",
    "Line",
    "NOTHING",
    "WAIT_S",
    "reset",
    "shared",
    "typed_line",
]

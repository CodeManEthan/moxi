"""The asking of the typed-prompt search (`moxi_sessions.typedfind`): one ask per text at
a time, shared by whoever wants it, a short wait, the answers kept whenever they land,
and the line a row shows.

memory is never imported: the entry-point group is read through a stand-in for
`moxi.modules.extensions`, whose entry hands back a stand-in `find_typed`. Each asker
here gets short times; a test that waits for an ask waits on a condition with a limit.
Where a test must know what a request saw by its deadline, the asker's clock is a
stand-in that the test moves, and the steps that may be slow (the read of the group, a
load, a call, a log handler) wait for events the test sets.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import NamedTuple

import pytest

from moxi import modules
from moxi_sessions import typedfind
from moxi_sessions.typedfind import CUT, LINE_CHARS, Asker, Line, typed_line

#: How long a test waits for a condition before it fails.
LIMIT_S = 10.0
#: A request's wait, short so a late answer is quick to see.
SHORT_S = 0.05


class Typed(NamedTuple):
    time: float | None
    text: str


def until(condition, limit_s: float = LIMIT_S) -> None:
    """Waits for `condition()` to hold, failing after `limit_s`."""
    ends = time.monotonic() + limit_s
    while not condition():
        assert time.monotonic() < ends, "the condition didn't come about in time"
        time.sleep(0.002)


class Memory:
    """A stand-in `find_typed`. `answer(text)` says what each call gives: a value, or an
    exception it raises. With `gated` true, or a set that holds the text, a call waits
    for `release` first, one call per release; `stop` lets every call go as late."""

    def __init__(self, answer=None, *, gated: bool | set[str] = False):
        self.answer = answer or (lambda text: {})
        self.gated = gated
        self.gate = threading.Semaphore(0)
        self.stop = threading.Event()
        self.calls: list[tuple[str, float]] = []
        self._lock = threading.Lock()

    def __call__(self, text: str, *, timeout_s: float):
        with self._lock:
            self.calls.append((text, timeout_s))
        held = self.gated if isinstance(self.gated, bool) else text in self.gated
        if held:
            while not self.gate.acquire(timeout=0.01):
                if self.stop.is_set():
                    raise TimeoutError("stopped")
        given = self.answer(text)
        if isinstance(given, BaseException):
            raise given
        return given

    def release(self, n: int = 1) -> None:
        for _ in range(n):
            self.gate.release()

    def texts(self) -> list[str]:
        with self._lock:
            return [text for text, _ in self.calls]


class Entry:
    """A stand-in entry of the group: `load` hands back `target`, or raises; with `gate`,
    it waits for the event first."""

    def __init__(self, target=None, *, name: str = "memory", fails: bool = False,
                 gate: threading.Event | None = None):
        self.target, self.name, self.fails, self.gate = target, name, fails, gate
        self.loads = 0

    def load(self):
        self.loads += 1
        if self.gate is not None:
            self.gate.wait(LIMIT_S)
        if self.fails:
            raise modules.ExtensionError(self.name, "loading the target failed")
        return self.target


class Group:
    """The stand-in read of the group: calling it puts the entries it lists. `hold()`
    makes a read wait until `let_go()`; `fails` are raised by the next reads, one each;
    `reads` counts them."""

    def __init__(self):
        self.listed: list = []
        self.reads = 0
        self.held = False
        self.gate = threading.Event()
        self.fails: list[BaseException] = []

    def __call__(self, *found):
        self.listed[:] = found
        return found

    def hold(self) -> None:
        self.held, self.gate = True, threading.Event()

    def let_go(self) -> None:
        self.held = False
        self.gate.set()

    def read(self) -> list:
        self.reads += 1
        if self.held:
            self.gate.wait(LIMIT_S)
        if self.fails:
            raise self.fails.pop(0)
        return list(self.listed)


@pytest.fixture
def entries(monkeypatch):
    """Puts the entries the group lists; none until a test puts some."""
    group = Group()
    real = modules.extensions

    def extensions(name, **kwargs):
        if name == typedfind.GROUP:
            return group.read()
        return real(name, **kwargs)

    monkeypatch.setattr(modules, "extensions", extensions)
    yield group
    group.let_go()


@pytest.fixture
def stopped():
    """Memories whose calls are let go at the test's end, and events set then, so no
    thread outlives it."""
    held: list = []
    yield held.append
    for one in held:
        (one.stop if isinstance(one, Memory) else one).set()


@pytest.fixture
def settled():
    """Waits until at most `but` of the asker's threads that this test started (its asks
    and the threads that write a request's log lines) are still running."""
    before = set(threading.enumerate())

    def wait(but: int = 0) -> None:
        def ours():
            return [t for t in threading.enumerate() if t not in before
                    and t.name.startswith("moxi-sessions-typed") and t.is_alive()]
        until(lambda: len(ours()) <= but)
    return wait


@pytest.fixture
def starts(monkeypatch):
    """The names of the asker's threads started during the test, in order."""
    names: list[str] = []
    real = threading.Thread.start

    def start(self):
        if self.name.startswith("moxi-sessions-typed"):
            names.append(self.name)
        return real(self)

    monkeypatch.setattr(threading.Thread, "start", start)
    return names


class Holding(logging.Handler):
    """A log handler that holds each record until `go` is set (or a long limit ends),
    so a test sees whether a thread that writes a line holds anything up."""

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.entered, self.go = threading.Event(), threading.Event()
        self.holding = False
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)
        self.holding = True
        self.entered.set()
        self.go.wait(2 * LIMIT_S)
        self.holding = False


@pytest.fixture
def holding():
    """A `Holding` handler on the asker's logger; let go and taken off at the end."""
    handler = Holding()
    logger = logging.getLogger("moxi.sessions.page")
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    yield handler
    handler.go.set()
    logger.removeHandler(handler)
    logger.setLevel(level)


def asker(**times) -> Asker:
    return Asker(**{"wait_s": SHORT_S, **times})


def ask(a: Asker, text: str):
    return a.find(text, started=a.clock())


def landed(a: Asker):
    return lambda: a.asks_out() == 0


def in_thread(fn, name: str = "request") -> tuple[threading.Thread, list]:
    """Runs `fn` on a thread of its own, as a request of the page's server; what it gives
    comes in the list."""
    got: list = []
    thread = threading.Thread(target=lambda: got.append(fn()), name=name, daemon=True)
    thread.start()
    return thread, got


def lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "moxi.sessions.page"]


def hit(session: str, text: str = "the typed words", at: float = 1.0) -> dict:
    return {("claude", session): Typed(at, text)}


# -- the entry ------------------------------------------------------------------------------

def test_with_no_entry_nothing_is_asked_and_nothing_is_late(entries):
    entries()
    a = asker(wait_s=LIMIT_S)

    found = ask(a, "words")

    assert found == typedfind.NOTHING
    assert (found.matches, found.is_late, found.finds_typed) == (None, False, False)
    assert a.asks_out() == 0


def test_an_answer_in_time_is_the_requests_and_the_entry_gets_ten_seconds(entries):
    memory = Memory(lambda text: hit("s1", f"you typed {text} here"))
    entries(Entry(memory))
    a = asker(wait_s=LIMIT_S)

    found = ask(a, "words")

    assert found.is_late is False and found.finds_typed is True
    assert dict(found.matches) == {("claude", "s1"): (1.0, "you typed words here")}
    assert memory.calls == [("words", 10.0)]


def test_none_drops_every_kept_answer_and_says_prompts_cant_be_searched(entries):
    memory = Memory(lambda text: hit("s1") if text == "aa" else None)
    entries(Entry(memory))
    a = asker(wait_s=LIMIT_S)
    assert ask(a, "aa").finds_typed is True and a.kept("aa") is not None

    found = ask(a, "bb")

    assert (found.matches, found.is_late, found.finds_typed) == (None, False, False)
    assert a.kept("aa") is None and a.finds_typed is False


def test_an_error_is_as_none_and_is_logged_once_for_two_asks(entries, caplog, settled):
    memory = Memory(lambda text: hit("s1") if text == "aa" else RuntimeError("broken"))
    entries(Entry(memory))
    a = asker(wait_s=LIMIT_S)
    ask(a, "aa")
    caplog.set_level(logging.DEBUG)

    first, second = ask(a, "bb"), ask(a, "cc")

    for found in (first, second):
        assert (found.matches, found.is_late, found.finds_typed) == (None, False, False)
    assert a.kept("aa") is None
    settled()
    lines = [r for r in caplog.records if r.name == "moxi.sessions.page"]
    assert len(lines) == 1 and "memory" in lines[0].getMessage()
    assert "RuntimeError" in lines[0].getMessage()
    assert lines[0].exc_info is None


def test_an_entry_that_wont_load_is_an_error(entries, caplog, settled):
    entries(Entry(fails=True))
    a = asker(wait_s=LIMIT_S)
    caplog.set_level(logging.DEBUG)

    found = ask(a, "aa")

    assert (found.matches, found.is_late, found.finds_typed) == (None, False, False)
    ask(a, "bb")
    settled()
    lines = [r for r in caplog.records if r.name == "moxi.sessions.page"]
    assert len(lines) == 1 and "won't load" in lines[0].getMessage()


def test_the_first_entry_that_loads_is_asked(entries):
    memory = Memory(lambda text: hit("s1"))
    broken, good = Entry(fails=True, name="aaa"), Entry(memory, name="memory")
    entries(broken, good)
    a = asker(wait_s=LIMIT_S)

    assert dict(ask(a, "aa").matches) == {("claude", "s1"): (1.0, "the typed words")}
    ask(a, "bb")

    assert memory.texts() == ["aa", "bb"] and good.loads == 1


def test_timeout_error_is_late_and_keeps_the_answers_and_what_finds_typed_says(entries):
    memory = Memory(lambda text: hit("s1") if text == "aa" else TimeoutError("late"))
    entries(Entry(memory))
    a = asker(wait_s=LIMIT_S)
    ask(a, "aa")

    found = ask(a, "bb")

    assert (found.matches, found.is_late, found.finds_typed) == (None, True, True)
    assert a.kept("aa") is not None and a.finds_typed is True


# -- one ask per text -----------------------------------------------------------------------

def test_two_requests_for_one_text_side_by_side_share_one_ask(entries, stopped):
    memory = Memory(lambda text: hit("s1"), gated=True)
    stopped(memory)
    entries(Entry(memory))
    a = asker()
    got: list = []
    requests = [threading.Thread(target=lambda: got.append(ask(a, "words")))
                for _ in range(2)]

    for request in requests:
        request.start()
    for request in requests:
        request.join(LIMIT_S)

    assert len(got) == 2 and all(found.is_late for found in got)
    assert memory.texts() == ["words"] and a.asks_out() == 1
    memory.release()
    until(landed(a))
    assert a.kept("words") is not None


def test_two_texts_side_by_side_each_get_their_own_answer(entries):
    memory = Memory(lambda text: hit(f"s-{text}", f"{text} typed"))
    entries(Entry(memory))
    a = asker(wait_s=LIMIT_S)
    got: dict = {}

    def request(text):
        got[text] = ask(a, text)

    requests = [threading.Thread(target=request, args=(text,)) for text in ("aa", "bb")]
    for r in requests:
        r.start()
    for r in requests:
        r.join(LIMIT_S)

    assert dict(got["aa"].matches) == {("claude", "s-aa"): (1.0, "aa typed")}
    assert dict(got["bb"].matches) == {("claude", "s-bb"): (1.0, "bb typed")}
    assert sorted(memory.texts()) == ["aa", "bb"]


# -- kept answers ---------------------------------------------------------------------------

def test_an_answer_that_lands_after_the_wait_is_there_at_the_next_read(entries, stopped):
    memory = Memory(lambda text: hit("s1"), gated=True)
    stopped(memory)
    entries(Entry(memory))
    a = asker()

    first = ask(a, "words")
    assert (first.matches, first.is_late) == (None, True)
    memory.release()
    until(landed(a))

    memory.gated = False
    second = ask(a, "words")
    assert dict(second.matches) == {("claude", "s1"): (1.0, "the typed words")}
    assert second.is_late is False


def test_a_memory_slow_every_time_has_its_answer_at_the_next_read(entries, stopped):
    """Each call takes longer than a request waits, and less than an ask may take: each
    is let go only once the request that started it stopped waiting."""
    answers = iter(range(1, 100))
    memory = Memory(lambda text: hit("s1", at=float(next(answers))), gated=True)
    stopped(memory)
    entries(Entry(memory))
    a = asker()

    assert ask(a, "words").is_late is True
    memory.release()
    until(landed(a))
    for n in (1, 2):
        found = ask(a, "words")
        assert found.is_late is False
        assert dict(found.matches) == {("claude", "s1"): (float(n), "the typed words")}
        memory.release()
        until(landed(a))
    assert len(memory.calls) == 3


def test_a_kept_answer_serves_while_a_new_ask_for_its_text_is_late(entries, stopped):
    memory = Memory(lambda text: hit("s1"))
    stopped(memory)
    entries(Entry(memory))
    a = asker(wait_s=LIMIT_S)
    ask(a, "words")
    memory.gated = True
    a.wait_s = SHORT_S

    found = ask(a, "words")

    assert found.is_late is False and found.finds_typed is True
    assert dict(found.matches) == {("claude", "s1"): (1.0, "the typed words")}
    assert a.asks_out() == 1


def test_the_ninth_text_drops_the_oldest_kept_one(entries):
    entries(Entry(Memory(lambda text: hit(f"s-{text}"))))
    a = asker(wait_s=LIMIT_S)

    for n in range(9):
        ask(a, f"text-{n}")

    assert a.kept("text-0") is None
    assert all(a.kept(f"text-{n}") is not None for n in range(1, 9))


def test_finds_typed_follows_the_ask_that_returned_last_whatever_its_text(entries):
    says = {"aa": hit("s1"), "bb": None, "cc": TimeoutError("late"), "dd": {}}
    entries(Entry(Memory(lambda text: says[text])))
    a = asker(wait_s=LIMIT_S)
    assert a.finds_typed is False

    assert ask(a, "aa").finds_typed is True
    assert ask(a, "bb").finds_typed is False
    assert ask(a, "cc").finds_typed is False          # a late read changes nothing
    assert ask(a, "dd").finds_typed is True
    assert ask(a, "cc").finds_typed is True


# -- an entry that never returns ------------------------------------------------------------

class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_an_entry_that_never_returns_costs_four_asks_and_two_log_lines(
        entries, stopped, caplog, settled):
    memory = Memory(gated=True)
    stopped(memory)
    entries(Entry(memory))
    clock = Clock()
    a = asker(clock=clock)
    caplog.set_level(logging.DEBUG)

    for n in range(4):
        assert ask(a, f"text-{n}").is_late is True
    until(lambda: len(memory.calls) == 4)
    fifth = ask(a, "text-4")
    assert fifth.is_late is True and fifth.matches is None
    assert a.asks_out() == 4

    clock.now += 11
    for n in range(6):
        assert ask(a, f"text-{n}").is_late is True

    assert len(memory.calls) == 4 and a.asks_out() == 4
    settled(but=4)
    lines = [r.getMessage() for r in caplog.records if r.name == "moxi.sessions.page"]
    assert len(lines) == 2
    assert sum("didn't answer within" in line for line in lines) == 1
    assert all(line.startswith("memory: ") for line in lines)


# -- what the log holds ---------------------------------------------------------------------

def test_no_log_record_holds_the_words_or_a_prompt(entries, stopped, caplog, settled):
    words, prompt = "hunter2-secret", "my hunter2-secret prompt"
    caplog.set_level(logging.DEBUG)
    clock = Clock()
    gated = Memory(gated=True)
    stopped(gated)
    for memory in (Memory(lambda text: RuntimeError(f"no {text} in {prompt}")),
                   Memory(lambda text: {("claude", "s1"): Typed(1.0, prompt)}),
                   Memory(lambda text: None),
                   Memory(lambda text: TimeoutError(f"{text} ran out")),
                   Memory(lambda text: ValueError(prompt)), gated):
        entries(Entry(memory))
        a = asker(clock=clock, asks_max=1)
        ask(a, words)
        ask(a, words + "-2")
    clock.now += 60
    ask(a, words)
    entries(Entry(fails=True))
    ask(asker(), words)
    settled(but=1)

    assert caplog.records
    for record in caplog.records:
        seen = record.getMessage() + repr(record.args) + str(record.exc_info)
        assert words not in seen and prompt not in seen and "hunter2" not in seen


# -- the read of the group, off the request's thread ----------------------------------------

def test_a_read_of_the_group_that_blocks_holds_up_no_request_and_runs_once(entries):
    memory = Memory(lambda text: hit(f"s-{text}"))
    entries(Entry(memory))
    entries.hold()
    a = asker(clock=Clock())

    first = ask(a, "aa")
    assert (first.matches, first.is_late) == (None, True)
    second = ask(a, "bb")                         # a second text, while the read waits
    assert (second.matches, second.is_late) == (None, True)
    assert a.asks_out() == 2 and memory.calls == []

    entries.let_go()
    until(landed(a))

    for text in ("aa", "bb"):
        found = ask(a, text)
        assert found.is_late is False
        assert dict(found.matches) == {("claude", f"s-{text}"): (1.0, "the typed words")}
    assert entries.reads == 1


def test_with_no_entry_the_group_is_read_once_and_then_no_thread_starts(entries, starts):
    entries()
    a = asker(wait_s=LIMIT_S)

    assert ask(a, "aa") == typedfind.NOTHING
    until(landed(a))
    started = list(starts)
    assert ask(a, "bb") == typedfind.NOTHING and ask(a, "aa") == typedfind.NOTHING

    assert starts == started == ["moxi-sessions-typed"]
    assert entries.reads == 1 and a.finds_typed is False


def test_with_no_entry_and_a_slow_read_the_first_request_is_late_and_the_next_gets_nothing(
        entries, starts, caplog):
    entries()
    entries.hold()
    a = asker(clock=Clock())
    caplog.set_level(logging.DEBUG)

    first = ask(a, "aa")
    assert (first.matches, first.is_late, first.finds_typed) == (None, True, False)
    entries.let_go()
    until(landed(a))
    started = list(starts)

    assert ask(a, "aa") == typedfind.NOTHING and ask(a, "bb") == typedfind.NOTHING
    assert starts == started and entries.reads == 1
    assert lines(caplog) == []


def test_a_read_of_the_group_that_raises_is_logged_once_and_read_again(
        entries, caplog, settled):
    memory = Memory(lambda text: hit("s1"))
    entries(Entry(memory))
    entries.fails.append(RuntimeError("no aa here"))
    a = asker(wait_s=LIMIT_S)
    caplog.set_level(logging.DEBUG)

    first = ask(a, "aa")
    assert (first.matches, first.is_late, first.finds_typed) == (None, False, False)
    second = ask(a, "aa")
    assert dict(second.matches) == {("claude", "s1"): (1.0, "the typed words")}
    assert second.finds_typed is True and entries.reads == 2
    settled()

    said = lines(caplog)
    assert len(said) == 1 and said[0].startswith(typedfind.GROUP + ": ")
    assert "RuntimeError" in said[0] and "no aa here" not in said[0]


# -- no request waits on a log handler or the state lock ------------------------------------

def test_with_four_asks_out_a_handler_that_blocks_holds_up_no_request(
        entries, stopped, holding, settled):
    memory = Memory(lambda text: hit(f"s-{text}"))
    stopped(memory)
    entries(Entry(memory))
    a = asker(wait_s=LIMIT_S)
    ask(a, "kept")
    memory.gated, a.wait_s = True, SHORT_S
    for n in range(4):
        assert ask(a, f"text-{n}").is_late is True
    until(lambda: len(memory.calls) == 5)

    kept, got = in_thread(lambda: ask(a, "kept"))
    until(holding.entered.is_set)                 # the line of four asks out is held
    kept.join(LIMIT_S)
    assert not kept.is_alive() and holding.holding
    assert got[0].is_late is False
    assert dict(got[0].matches) == {("claude", "s-kept"): (1.0, "the typed words")}

    other, late = in_thread(lambda: ask(a, "other"))
    other.join(LIMIT_S)
    assert not other.is_alive() and holding.holding
    assert (late[0].matches, late[0].is_late) == (None, True)

    holding.go.set()
    settled(but=4)
    said = [r.getMessage() for r in holding.records]
    assert len(said) == 1 and "searches of typed prompts are out" in said[0]


def test_a_handler_that_blocks_while_an_ask_lands_holds_up_no_waiter(
        entries, holding, settled):
    entries(Entry(Memory(lambda text: RuntimeError("broken"))))
    a = asker(wait_s=LIMIT_S)

    request, got = in_thread(lambda: ask(a, "aa"))
    until(holding.entered.is_set)                 # the ask's error line is held
    request.join(LIMIT_S)

    assert not request.is_alive() and holding.holding
    assert (got[0].matches, got[0].is_late, got[0].finds_typed) == (None, False, False)
    holding.go.set()
    settled()
    assert len(holding.records) == 1


KEPT = {("claude", "s-kept"): Line(1.0, "the kept line")}


def keep(a: Asker, text: str) -> None:
    """Puts `KEPT` as the answer kept for `text`, as an earlier ask would have."""
    with a._lock:
        a._kept[text] = dict(KEPT)


def reads_kept_while_held(a: Asker) -> None:
    """A request for the kept text gets the kept answer by its deadline, and the state
    lock is free, while every other thread of the asker waits."""
    request, got = in_thread(lambda: ask(a, "kept"))
    request.join(LIMIT_S)
    assert not request.is_alive()
    assert (dict(got[0].matches), got[0].is_late) == (KEPT, False)
    assert a._lock.acquire(blocking=False)
    a._lock.release()


def test_the_state_lock_is_free_while_a_read_a_load_a_call_or_a_handler_blocks(
        entries, stopped, holding, settled):
    # The read of the group blocks.
    memory = Memory(lambda text: hit("s1"), gated=True)
    stopped(memory)
    entries(Entry(memory))
    entries.hold()
    a = asker(clock=Clock())
    keep(a, "kept")
    assert ask(a, "x").is_late is True
    reads_kept_while_held(a)
    entries.let_go()
    memory.stop.set()
    settled()

    # The load blocks.
    gate = threading.Event()
    stopped(gate)
    memory = Memory(lambda text: hit("s1"), gated=True)
    stopped(memory)
    entry = entries(Entry(memory, gate=gate))[0]
    a = asker(clock=Clock())
    keep(a, "kept")
    assert ask(a, "x").is_late is True
    until(lambda: entry.loads == 1)
    reads_kept_while_held(a)
    gate.set()
    memory.stop.set()
    settled()

    # The call blocks.
    memory = Memory(lambda text: hit("s1"), gated=True)
    stopped(memory)
    entries(Entry(memory))
    a = asker(clock=Clock())
    keep(a, "kept")
    assert ask(a, "x").is_late is True
    until(lambda: memory.texts() == ["x"])
    reads_kept_while_held(a)
    memory.stop.set()
    settled()

    # A handler blocks: the line of an ask past its time, written as it lands.
    memory = Memory(lambda text: hit("s1"), gated=True)
    stopped(memory)
    entries(Entry(memory))
    clock = Clock()
    a = asker(clock=clock)
    keep(a, "kept")
    assert ask(a, "x").is_late is True
    until(lambda: memory.texts() == ["x"])
    clock.now += 11
    memory.release()
    until(holding.entered.is_set)
    reads_kept_while_held(a)
    assert holding.holding
    holding.go.set()
    memory.stop.set()
    settled()
    assert [r.getMessage() for r in holding.records] == [
        "memory: a search of typed prompts didn't answer within 10 s"]


# -- an answer counts only when it landed by the request's deadline -------------------------

class HeldClock(Clock):
    """A stand-in clock that holds the thread named `name` at its `at`-th read until `go`
    is set. `find` reads the clock as its ask starts and again for its wait, so its second
    read holds a request after its ask started and before it waits."""

    def __init__(self, name: str, at: int = 2):
        super().__init__()
        self.name, self.at, self.reads = name, at, 0
        self.reached, self.go = threading.Event(), threading.Event()

    def __call__(self) -> float:
        if threading.current_thread().name == self.name:
            self.reads += 1
            if self.reads == self.at:
                self.reached.set()
                self.go.wait(LIMIT_S)
        return self.now


def held_request(a: Asker, clock: HeldClock, text: str):
    """A request for `text` that started at the clock's now, held as `HeldClock` says."""
    request, got = in_thread(lambda: a.find(text, started=clock.now), name=clock.name)
    until(clock.reached.is_set)
    return request, got


def test_an_answer_that_lands_past_the_deadline_is_late_when_another_text_dropped_it(
        entries, stopped):
    memory = Memory(lambda text: hit("s1") if text == "aa" else None, gated={"aa"})
    stopped(memory)
    entries(Entry(memory))
    clock = HeldClock("request-aa")
    a = asker(clock=clock, wait_s=1.0)
    request, got = held_request(a, clock, "aa")
    until(lambda: memory.texts() == ["aa"])

    clock.now += 2.0                               # the request's deadline is past
    memory.release()                               # then aa's answer lands
    until(lambda: a.kept("aa") is not None)
    other = a.find("bb", started=clock.now)        # then bb's None drops every kept one
    assert (other.matches, other.is_late, other.finds_typed) == (None, False, False)
    assert a.kept("aa") is None
    clock.go.set()                                 # then the request goes on
    request.join(LIMIT_S)

    assert (got[0].matches, got[0].is_late, got[0].finds_typed) == (None, True, False)


def test_an_answer_that_lands_by_the_deadline_is_the_requests_whatever_another_text_did(
        entries, stopped):
    memory = Memory(lambda text: hit("s1") if text == "aa" else None, gated={"aa"})
    stopped(memory)
    entries(Entry(memory))
    clock = HeldClock("request-aa")
    a = asker(clock=clock, wait_s=1.0)
    request, got = held_request(a, clock, "aa")
    until(lambda: memory.texts() == ["aa"])

    memory.release()                               # aa's answer lands by the deadline
    until(lambda: a.kept("aa") is not None)
    other = a.find("bb", started=clock.now)        # then bb's None drops every kept one
    assert (other.matches, other.finds_typed) == (None, False)
    clock.now += 2.0
    clock.go.set()                                 # then the request goes on
    request.join(LIMIT_S)

    assert got[0].is_late is False and got[0].finds_typed is False
    assert dict(got[0].matches) == {("claude", "s1"): (1.0, "the typed words")}


def test_a_none_that_lands_past_the_deadline_is_late(entries, stopped):
    memory = Memory(lambda text: None, gated={"aa"})
    stopped(memory)
    entries(Entry(memory))
    clock = HeldClock("request-aa")
    a = asker(clock=clock, wait_s=1.0)
    request, got = held_request(a, clock, "aa")
    until(lambda: memory.texts() == ["aa"])

    clock.now += 2.0
    memory.release()
    until(landed(a))
    clock.go.set()
    request.join(LIMIT_S)

    assert (got[0].matches, got[0].is_late, got[0].finds_typed) == (None, True, False)
    memory.gated = set()
    assert ask(a, "aa") == typedfind.Found(None, is_late=False, finds_typed=False)


# -- the line -------------------------------------------------------------------------------

FILL = "lorem ipsum " * 40


def test_the_line_of_a_word_at_the_start_in_the_middle_and_at_the_end():
    start = typed_line("needle " + FILL, ["needle"])
    assert start.startswith("needle ") and start.endswith(CUT)
    assert len(start) <= LINE_CHARS + 1

    middle = typed_line(FILL + "needle " + FILL, ["needle"])
    assert middle.startswith(CUT) and middle.endswith(CUT) and "needle" in middle
    assert len(middle) <= LINE_CHARS + 2
    assert middle.index("needle") < LINE_CHARS // 2

    end = typed_line(FILL + "needle", ["needle"])
    assert end.startswith(CUT) and end.endswith("needle")

    short = typed_line("just the needle", ["NEEDLE"])
    assert short == "just the needle"


def test_runs_of_blanks_and_line_breaks_read_as_one_space():
    assert typed_line("  fix\n\n the \t tests\r\nnow  ", ["tests"]) == "fix the tests now"


def test_of_several_words_the_earliest_place_counts():
    prompt = FILL + "zebra " + FILL + "apple " + FILL
    line = typed_line(prompt, ["apple", "ZEBRA"])
    assert "zebra" in line and "apple" not in line


def test_a_word_is_placed_in_any_case_with_accents_and_folds_that_change_length():
    accented = typed_line(FILL + "Élan vital " + FILL, ["élan"])
    assert "Élan vital" in accented and accented.startswith(CUT)

    # "ß" folds to two letters: the place is mapped back to the prompt's own letters.
    longer = typed_line("ß" * 300 + " the STRASSE " + FILL, ["straße"])
    assert "STRASSE" in longer and longer.startswith(CUT)
    assert typed_line("Straße " + FILL, ["STRASSE"]).startswith("Straße ")

    # A word that can't be placed gives the prompt's start.
    assert typed_line(FILL + "x", ["absent"]).startswith("lorem ipsum")


def test_text_that_looks_like_markup_goes_through_unchanged():
    prompt = '<b onclick="x">bold</b> &amp; <script>alert(1)</script>'
    assert typed_line(prompt, ["bold"]) == prompt


def test_a_prompt_of_a_megabyte_keeps_no_more_than_its_line(entries):
    prompt = "x" * 500_000 + " needle " + "y" * 500_000
    entries(Entry(Memory(lambda text: {("claude", "s1"): Typed(5.0, prompt)})))
    a = asker(wait_s=LIMIT_S)

    found = ask(a, "needle")

    at, line = found.matches[("claude", "s1")]
    assert at == 5.0 and "needle" in line and len(line) <= LINE_CHARS + 2
    kept = a.kept("needle")[("claude", "s1")]
    assert kept.text == line and len(kept) == 2


def test_an_item_of_an_answer_that_isnt_a_session_and_a_prompt_is_passed_over(entries):
    answer = {("claude", "s1"): Typed(None, "good"), "s2": Typed(1.0, "no harness"),
              ("claude", "s3"): ("only one",), ("claude", "s4"): Typed(1.0, 5),
              ("claude", "s5"): (True, "a bool is no time")}
    entries(Entry(Memory(lambda text: answer)))

    found = ask(asker(wait_s=LIMIT_S), "good")

    assert dict(found.matches) == {("claude", "s1"): (None, "good"),
                                   ("claude", "s5"): (None, "a bool is no time")}

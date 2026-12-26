"""The asking of the typed-prompt search (`moxi_sessions.typedfind`): one ask per text at
a time, shared by whoever wants it, a short wait, the answers kept whenever they land,
and the line a row shows.

memory is never imported: the entry-point group is read through a stand-in for
`moxi.modules.extensions`, whose entry hands back a stand-in `find_typed`. Each asker
here gets short times; a test that waits for an ask waits on a condition with a limit.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import NamedTuple

import pytest

from moxi import modules
from moxi_sessions import typedfind
from moxi_sessions.typedfind import CUT, LINE_CHARS, Asker, typed_line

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
    exception it raises. With `gated`, a call waits for `release` first, one call per
    release; `never` makes every call wait until the test ends."""

    def __init__(self, answer=None, *, gated: bool = False):
        self.answer = answer or (lambda text: {})
        self.gated = gated
        self.gate = threading.Semaphore(0)
        self.stop = threading.Event()
        self.calls: list[tuple[str, float]] = []
        self._lock = threading.Lock()

    def __call__(self, text: str, *, timeout_s: float):
        with self._lock:
            self.calls.append((text, timeout_s))
        if self.gated:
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
    """A stand-in entry of the group: `load` hands back `target`, or raises."""

    def __init__(self, target=None, *, name: str = "memory", fails: bool = False):
        self.target, self.name, self.fails = target, name, fails
        self.loads = 0

    def load(self):
        self.loads += 1
        if self.fails:
            raise modules.ExtensionError(self.name, "loading the target failed")
        return self.target


@pytest.fixture
def entries(monkeypatch):
    """Puts the entries the group lists; none until a test puts some."""
    listed: list = []
    real = modules.extensions

    def extensions(group, **kwargs):
        if group == typedfind.GROUP:
            return list(listed)
        return real(group, **kwargs)

    monkeypatch.setattr(modules, "extensions", extensions)

    def put(*found):
        listed[:] = found
        return found
    return put


@pytest.fixture
def stopped():
    """Memories whose calls are let go at the test's end, so no thread outlives it."""
    held: list[Memory] = []
    yield held.append
    for memory in held:
        memory.stop.set()


def asker(**times) -> Asker:
    return Asker(**{"wait_s": SHORT_S, **times})


def ask(a: Asker, text: str):
    return a.find(text, started=a.clock())


def landed(a: Asker):
    return lambda: a.asks_out() == 0


def hit(session: str, text: str = "the typed words", at: float = 1.0) -> dict:
    return {("claude", session): Typed(at, text)}


# -- the entry ------------------------------------------------------------------------------

def test_with_no_entry_nothing_is_asked_and_nothing_is_late(entries):
    entries()
    a = asker()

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


def test_an_error_is_as_none_and_is_logged_once_for_two_asks(entries, caplog):
    memory = Memory(lambda text: hit("s1") if text == "aa" else RuntimeError("broken"))
    entries(Entry(memory))
    a = asker(wait_s=LIMIT_S)
    ask(a, "aa")
    caplog.set_level(logging.DEBUG)

    first, second = ask(a, "bb"), ask(a, "cc")

    for found in (first, second):
        assert (found.matches, found.is_late, found.finds_typed) == (None, False, False)
    assert a.kept("aa") is None
    lines = [r for r in caplog.records if r.name == "moxi.sessions.page"]
    assert len(lines) == 1 and "memory" in lines[0].getMessage()
    assert "RuntimeError" in lines[0].getMessage()
    assert lines[0].exc_info is None


def test_an_entry_that_wont_load_is_an_error(entries, caplog):
    entries(Entry(fails=True))
    a = asker(wait_s=LIMIT_S)
    caplog.set_level(logging.DEBUG)

    found = ask(a, "aa")

    assert (found.matches, found.is_late, found.finds_typed) == (None, False, False)
    ask(a, "bb")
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
        entries, stopped, caplog):
    memory = Memory(gated=True)
    stopped(memory)
    entries(Entry(memory))
    clock = Clock()
    a = asker(clock=clock)
    caplog.set_level(logging.DEBUG)

    for n in range(4):
        assert ask(a, f"text-{n}").is_late is True
    fifth = ask(a, "text-4")
    assert fifth.is_late is True and fifth.matches is None
    until(lambda: len(memory.calls) == 4)
    assert a.asks_out() == 4

    clock.now += 11
    for n in range(6):
        assert ask(a, f"text-{n}").is_late is True

    assert len(memory.calls) == 4 and a.asks_out() == 4
    lines = [r.getMessage() for r in caplog.records if r.name == "moxi.sessions.page"]
    assert len(lines) == 2
    assert sum("didn't answer within" in line for line in lines) == 1
    assert all(line.startswith("memory: ") for line in lines)


# -- what the log holds ---------------------------------------------------------------------

def test_no_log_record_holds_the_words_or_a_prompt(entries, stopped, caplog):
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

    assert caplog.records
    for record in caplog.records:
        seen = record.getMessage() + repr(record.args) + str(record.exc_info)
        assert words not in seen and prompt not in seen and "hunter2" not in seen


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

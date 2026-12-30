"""The room of a start: kept text, then the start list's entries, then what comes by
itself, and the line that names what got no room."""

from __future__ import annotations

import dataclasses
import itertools
import json
import types

import pytest

import moxi_turns as turns
import start_targets
from moxi_turns import listeners
from moxi_turns.listeners import JOIN, StartSaid
from moxi_turns.results import KeptText, Line

HEADER = listeners.BLOCK_HEADER


def no_room(*names):
    return f"[turns: no room for {', '.join(names)}; moxi help NAME shows each]"


def text_of(name, chars, *, lines=10):
    """`chars` characters of `name`'s own, in lines."""
    row = (name + " ") * 40
    body = "\n".join(row[:(chars // lines) - 1] for _ in range(lines))
    return (body + "\n" + "." * chars)[:chars]


def block(*lines):
    return "\n".join([HEADER, *lines])


#: Listed entries: a list that names no package, one like the shipped list, and one with a
#: line package in the middle.
LISTS = {
    "none": [],
    "shipped": [StartSaid("launcher", listed=True, kept="K" * 120, plain=text_of("launcher", 400)),
                StartSaid("comms", listed=True, plain=text_of("comms", 900)),
                StartSaid("notes", listed=True, plain=text_of("notes", 150)),
                StartSaid("memory", listed=True, plain=text_of("memory", 500))],
    "line-in-the-middle": [
        StartSaid("launcher", listed=True, plain=text_of("launcher", 300)),
        StartSaid("rounds", listed=True, plain=text_of("rounds", 200),
                  line="tracks a piece of work until it lands."),
        StartSaid("comms", listed=True, plain=text_of("comms", 700))],
}
#: What comes by itself: nothing, one package, several.
UNLISTED = {
    "no-unlisted": [],
    "one": [StartSaid("directories", listed=False, plain=text_of("directories", 180))],
    "several": [StartSaid("browsers", listed=False, line="profiles: moxi browsers list."),
                StartSaid("directories", listed=False, plain=text_of("directories", 180)),
                StartSaid("machines", listed=False, plain=text_of("machines", 260)),
                StartSaid("services", listed=False, line="keeps a program running.",
                          plain="Registered for robot: robot-voice\nand: robot-eyes"),
                StartSaid("tunnel", listed=False, line="an address others can reach.")],
}


def _listed_alone(listed, total):
    return listeners.share_pieces([(part.name, part.plain or None) for part in listed],
                                  total, kept={part.name: part.kept for part in listed
                                               if part.kept})


@pytest.mark.parametrize("which", LISTS)
@pytest.mark.parametrize("more", UNLISTED)
def test_every_listed_entry_arrives_as_without_what_comes_by_itself(which, more):
    listed, unlisted = LISTS[which], UNLISTED[more]
    whole = len(listeners._share_start(listed + unlisted, 100_000) or "")
    for total in itertools.chain(range(0, 400, 7), range(400, whole + 40, 13),
                                 range(whole - 3, whole + 3)):
        if total < 0:
            continue
        text = listeners._share_start(listed + unlisted, total) or ""
        assert len(text) <= total, (total, len(text))
        at = 0
        for piece in _listed_alone(listed, total):
            for part in (piece.kept, piece.plain):
                found = text.find(part, at)
                assert found >= 0, (total, piece.entry)
                at = found + len(part)
        without_lines = [StartSaid(p.name, listed=True, kept=p.kept, plain=p.plain)
                         for p in listed]
        alone = listeners._share_start(without_lines, total) or ""
        assert alone == (listeners.share_out(
            [(p.name, p.plain or None) for p in listed], total,
            kept={p.name: p.kept for p in listed if p.kept}) or "")
        if not any(p.line for p in listed):
            assert text.startswith(alone)


@pytest.mark.parametrize("total", [150, 260, 700, 1200, 5000])
def test_the_lists_entries_alone_share_as_share_out_shares_them(total):
    listed = LISTS["shipped"]
    assert listeners._share_start(listed, total) == listeners.share_out(
        [(p.name, p.plain) for p in listed], total, kept={"launcher": "K" * 120})


def test_a_listed_rounds_after_the_launcher_keeps_a_leads_lines_in_its_entry():
    lead = "You lead: start-lines\nNext: moxi rounds next"
    listed = [StartSaid("launcher", listed=True, kept="K" * 60, plain=text_of("launcher", 300)),
              StartSaid("rounds", listed=True, plain=lead, line="tracks work until it lands.")]
    for total in (10_000, 600, 500, 430, 380):
        alone = listeners.share_out([("launcher", listed[0].plain), ("rounds", lead)], total,
                                    kept={"launcher": "K" * 60})
        text = listeners._share_start(listed + UNLISTED["several"], total)
        launcher, rounds = alone.rsplit(JOIN, 1)
        assert text.startswith(launcher) and rounds in text
        assert len(text) <= total
    whole = listeners._share_start(listed + UNLISTED["several"], 10_000)
    assert f"{HEADER}\n- rounds: tracks work until it lands.\n- browsers:" in whole
    assert whole.index(HEADER) < whole.index(lead)


def test_kept_text_of_an_unlisted_launcher_arrives_whole_and_first():
    kept = "\n".join(f"instructions of helper {i}" for i in range(12))
    listed = [StartSaid("comms", listed=True, plain=text_of("comms", 900)),
              StartSaid("memory", listed=True, plain=text_of("memory", 500))]
    launcher = StartSaid("launcher", listed=False, kept=kept, plain=text_of("launcher", 300))
    for total in (10_000, 1500, 900, len(kept) + 2, len(kept)):
        text = listeners._share_start([*listed, launcher], total)
        assert text.startswith(kept) and len(text) <= total
        # The listed entries share what the kept text left, as today's sharing does it.
        pieces = _listed_alone(listed, total - len(kept) - len(JOIN))
        rest = JOIN.join(p.plain for p in pieces if p.plain)
        assert text[len(kept):].startswith(JOIN + rest if rest else "")
    roomy = listeners._share_start([*listed, launcher], 10_000)
    assert roomy == JOIN.join([kept, listed[0].plain, listed[1].plain, launcher.plain])


def test_listed_kept_text_has_its_room_before_an_unlisted_packages():
    listed = [StartSaid("launcher", listed=True, kept="L" * 300)]
    other = StartSaid("alpha", listed=False, kept="line one\n" * 40)
    text = listeners._share_start([*listed, other], 500)
    assert "L" * 300 in text and len(text) <= 500
    assert "[turns: alpha cut at" in text.split("L" * 300)[0]


def test_a_start_with_room_for_all_has_everything_and_no_line_of_no_room():
    text = listeners._share_start(LISTS["shipped"] + UNLISTED["several"], 9500)
    assert "no room for" not in text and "cut at" not in text
    assert text.endswith(JOIN.join([
        text_of("directories", 180), text_of("machines", 260),
        block("- browsers: profiles: moxi browsers list.",
              "- services: keeps a program running.",
              "  Registered for robot: robot-voice", "  and: robot-eyes",
              "- tunnel: an address others can reach.")]))


def _own_and_lines():
    listed = [StartSaid("comms", listed=True, plain="c" * 100)]
    own = StartSaid("directories", listed=False, plain="d" * 50)
    lines = [StartSaid("browsers", listed=False, line="b" * 30),
             StartSaid("tunnel", listed=False, line="t" * 30)]
    full = JOIN.join(["c" * 100, "d" * 50,
                      block("- browsers: " + "b" * 30, "- tunnel: " + "t" * 30)])
    return [*listed, lines[0], own, lines[1]], full


def test_a_start_that_is_exactly_full_has_everything_and_one_short_loses_the_last_line():
    parts, full = _own_and_lines()
    assert listeners._share_start(parts, len(full)) == full
    assert listeners._share_start(parts, len(full) + 1) == full
    short = listeners._share_start(parts, len(full) - 1)
    # One character short, the last line is out, and the line of no room is held back
    # first: it and the first line don't both fit, so that line is out too.
    assert short == JOIN.join(["c" * 100, "d" * 50, no_room("browsers", "tunnel")])
    assert len(short) <= len(full) - 1


def test_lines_are_whole_or_left_out_from_the_last_one_back():
    listed = [StartSaid("comms", listed=True, plain="c" * 40)]
    lines = [StartSaid(name, listed=False, line=name[0] * 60)
             for name in ("alpha", "beta", "gamma", "delta")]
    parts = listed + sorted(lines, key=lambda part: part.name)
    names = ["alpha", "beta", "delta", "gamma"]
    seen = set()
    for total in range(0, 500):
        text = listeners._share_start(parts, total) or ""
        assert len(text) <= total
        into = [name for name in names if f"- {name}: " in text]
        assert into == names[:len(into)]
        for name in into:
            assert f"- {name}: {name[0] * 60}" in text
        out = names[len(into):]
        if out and "no room for" in text:
            assert text.endswith(no_room(*sorted(out)))
        if not out:
            assert "no room for" not in text
        seen.add(len(into))
    assert seen == {0, 1, 2, 3, 4}


def test_unlisted_packages_entries_get_room_before_the_lines():
    listed = [StartSaid("comms", listed=True, plain="c" * 100)]
    own = [StartSaid("directories", listed=False, plain=text_of("directories", 200)),
           StartSaid("machines", listed=False, plain=text_of("machines", 200))]
    lines = [StartSaid("browsers", listed=False, line="b" * 80),
             StartSaid("tunnel", listed=False, line="t" * 80)]
    parts = [*listed, lines[0], *own, lines[1]]
    text = listeners._share_start(parts, 100 + 2 + 200 + 2 + 200 + 2 + 70)
    assert text == JOIN.join(["c" * 100, own[0].plain, own[1].plain,
                              no_room("browsers", "tunnel")])
    # With less, the own entries are cut from their end at a line break, as entries are.
    less = listeners._share_start(parts, 100 + 2 + 300 + 2 + 70)
    assert "[turns: directories cut at" in less and "[turns: machines cut at" in less
    assert less.endswith(no_room("browsers", "tunnel"))


def test_the_line_of_no_room_names_each_package_with_nothing_and_each_lost_line():
    listed = [StartSaid("comms", listed=True, plain="c" * 100)]
    parts = [*listed,
             StartSaid("directories", listed=False, plain="d" * 400),
             StartSaid("services", listed=False, line="s" * 90, plain="a fact"),
             StartSaid("tunnel", listed=False, line="t" * 90)]
    mark = no_room("directories", "services", "tunnel")
    assert mark == ("[turns: no room for directories, services, tunnel; moxi help NAME "
                    "shows each]")
    text = listeners._share_start(parts, 100 + 2 + len(mark) + 2 + 10)
    assert text == JOIN.join(["c" * 100, mark])
    # A package whose text is cut still has room, so the line does not name it.
    cut = listeners._share_start(parts, 100 + 2 + len(mark) + 2 + 100)
    assert "[turns: directories cut at" in cut and cut.endswith(no_room("services", "tunnel"))
    assert "a fact" not in cut


def test_with_less_room_than_its_line_needs_no_line_of_no_room_is_there():
    listed = [StartSaid("comms", listed=True, plain="c" * 100)]
    parts = [*listed, StartSaid("tunnel", listed=False, line="t" * 200)]
    mark = no_room("tunnel")
    exactly = listeners._share_start(parts, 100 + 2 + len(mark))
    assert exactly == JOIN.join(["c" * 100, mark])
    assert listeners._share_start(parts, 100 + 2 + len(mark) - 1) == "c" * 100
    assert listeners._share_start(parts, 100) == "c" * 100
    assert listeners._share_start(parts, 90).startswith("c") and "no room" not in (
        listeners._share_start(parts, 90))


def test_a_full_start_gives_the_listed_texts_and_the_line_of_no_room_alone():
    # The listed entries fill the total but for a little; what comes by itself has less
    # than it needs, and more than the line of no room.
    listed = [StartSaid("machines", listed=True, plain=text_of("machines", 955)),
              StartSaid("memory", listed=True, plain=text_of("memory", 1171)),
              StartSaid("comms", listed=True, plain=text_of("comms", 3588))]
    more = [StartSaid("browsers", listed=False, line="b" * 150),
            StartSaid("directories", listed=False, plain="d" * 40),
            StartSaid("tunnel", listed=False, line="t" * 150)]
    total = 3588 + 1171 + 955 + 4 + 120
    text = listeners._share_start(listed + more, total)
    assert text == JOIN.join([listed[0].plain, listed[1].plain, listed[2].plain, "d" * 40,
                              no_room("browsers", "tunnel")])


def test_facts_go_with_their_line_and_share_what_the_lines_left():
    listed = [StartSaid("comms", listed=True, plain="c" * 50)]
    facts = "\n".join(f"fact {i} of the package" for i in range(30))
    parts = [*listed,
             StartSaid("rounds", listed=False, line="r" * 40, plain=facts),
             StartSaid("services", listed=False, line="s" * 40, plain=facts)]
    roomy = listeners._share_start(parts, 5000)
    assert roomy.count("\n  fact 29 of the package") == 2 and "\n\n  " not in roomy
    lines_only = len(JOIN.join(["c" * 50, block("- rounds: " + "r" * 40,
                                                "- services: " + "s" * 40)]))
    tight = listeners._share_start(parts, lines_only + 300)
    assert len(tight) <= lines_only + 300
    assert "- rounds: " in tight and "- services: " in tight and "no room for" not in tight
    assert "[turns: rounds cut at" in tight and "[turns: services cut at" in tight
    assert "  fact 0 of the package" in tight and "fact 29" not in tight
    # A line that is out takes its facts with it.
    long = [*listed,
            StartSaid("rounds", listed=False, line="r" * 40, plain=facts),
            StartSaid("services", listed=False, line="s" * 200, plain="only of services")]
    one_line = len(JOIN.join(["c" * 50, block("- rounds: " + "r" * 40)]))
    gone = listeners._share_start(long, one_line + 2 + len(no_room("services")) + 100)
    assert gone.endswith(no_room("services")) and "- services" not in gone
    assert "- rounds: " in gone and "fact 0 of the package" in gone
    assert "only of services" not in gone


def test_a_listed_line_packages_line_is_what_comes_by_itself_and_its_text_is_not():
    listed = [StartSaid("rounds", listed=True, plain="the lead's lines", line="r" * 300)]
    text = listeners._share_start(listed, 16 + 2 + len(no_room("rounds")))
    assert text == JOIN.join(["the lead's lines", no_room("rounds")])


def test_nothing_at_all_is_no_start_text():
    assert listeners._share_start([], 9500) is None
    assert listeners._share_start([StartSaid("alpha", listed=True)], 9500) is None


class Package:
    def __init__(self, name):
        self.name = name

    def load(self):
        return types.SimpleNamespace(
            LISTENERS=[("start", f"start_targets:answer_{self.name}")])


def test_a_real_start_shares_the_room_in_these_steps_and_logs_what_got_none(caplog):
    start_targets.ANSWERS.clear()
    start_targets.ANSWERS.update(
        alpha="a" * 300, beta=[Line("b" * 100), "a fact of beta"], gamma="g" * 60,
        delta=[KeptText("kept of delta"), "d" * 20])
    registry = listeners.load([Package(name) for name in ("alpha", "beta", "gamma", "delta")],
                              order=("alpha",), limit=13 + 2 + 300 + 2 + 20 + 2 + 60 + 2 + 70,
                              lines={"tunnel": "t" * 100})
    event = turns.SessionEvent(event="start", harness="claude", session_id="s-1",
                               env={"HOME": "/h"}, source="startup")
    assert listeners.ask(registry, event, 5.0) == JOIN.join([
        "kept of delta", "a" * 300, "d" * 20, "g" * 60, no_room("beta", "tunnel")])
    assert "start context has no room for beta, tunnel" in caplog.text
    off = turns.SessionEvent(event="start", harness="claude", session_id="s-1",
                             env={"HOME": "/h", listeners.START_TEXT_OFF_ENV: json.dumps(
                                 ["tunnel", "gamma", "delta"])}, source="startup")
    assert listeners.ask(dataclasses.replace(registry, limit=600), off, 5.0) == JOIN.join([
        "a" * 300, block("- beta: " + "b" * 100, "  a fact of beta")])

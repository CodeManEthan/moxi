"""A Claude Code fork's start: no start entry, one turns note, and a one-word close."""

from __future__ import annotations

import os
import sys
import threading

import pytest

from fake_harness import FakeHarness
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import endpoint as turns_endpoint
from moxi_turns import listeners
from moxi_turns import report as rp
from moxi_turns import tool_list as tl
from moxi_turns.client import Session
from moxi_turns.fork_context import FORK_OF_ENV
from moxi_turns.listeners import Listener, Registry

_POSIX = pytest.mark.skipif(sys.platform == "win32",
                            reason="moxi.ipc's named pipe client comes later")

FORMS = "read (cat, head, tail, wc, cut); moxi turns report"
LISTED = tl.stamp(["read", "edit", "command:moxi turns report"], "/work")
DUTY = rp.Duty(child="sub", parent="p-1", invocation="i1", grant="g1",
               fields=("Found",), references=("path",), nothing_found="nothing here")


class Route:
    def claim(self, grant):
        return f"cred-{grant}"

    def deliver(self, claim, invocation, text):
        return None


@pytest.fixture
def start(make_endpoint, monkeypatch):
    """An endpoint of a harness named `harness` with a start row, a ready row and `env`
    on top of this process's environment."""
    monkeypatch.setattr(rp, "route", lambda name="session", entries=None: Route())
    calls = []
    told = threading.Event()

    def at_start(event):
        calls.append(("start", event.source))
        return "comms start block"

    def at_ready(event):
        calls.append(("ready", event.source))
        told.set()

    registry = Registry((Listener("comms", frozenset({"start"}), "comms:start",
                                  _fn=at_start),
                         Listener("watcher", frozenset({"ready"}), "watcher:ready",
                                  _fn=at_ready)),
                        order=("comms",))

    def make(harness="claude", session_id="f-1", **env):
        h = FakeHarness()
        h.name = harness
        ep, _ = make_endpoint(h, registry=registry, session_id=session_id,
                              env={**os.environ, **env})
        return ep

    make.told = told
    yield make, calls


def note(head, forms=FORMS, duty=None):
    body = (f"{head}This fork is session f-1; use f-1, not an earlier session id or "
            "identity in the inherited conversation. Run moxi by its bare name. Allowed "
            f"shell forms: {forms}.")
    return f"[turns: {body}{' ' + rp.duty_text(duty) if duty else ''}]"


def test_a_stamped_claude_fork_gets_one_note_naming_parent_and_own_id(start):
    make, calls = start
    ep = make(**{FORK_OF_ENV: "p-1", tl.TOOLS_ENV: LISTED})
    assert ep.ready("fork", "f-1") == note("fork of session p-1. ")
    assert make.told.wait(PROC_WAIT_S)
    assert calls == [("ready", "fork")]


def test_an_unstamped_fork_gets_the_note_without_a_parent(start, monkeypatch):
    monkeypatch.delenv(FORK_OF_ENV, raising=False)
    monkeypatch.delenv(tl.TOOLS_ENV, raising=False)
    make, _ = start
    ep = make()
    assert ep.ready("fork", "f-1") == note("", forms="not narrowed by a Moxi tool list")


def test_the_note_lists_no_forms_for_a_list_without_shell_or_a_stamp_that_does_not_read():
    for stamp in (tl.stamp(["edit"], None), "{"):
        assert turns_endpoint.fork_note("f-1", {tl.TOOLS_ENV: stamp}, None) == \
            note("", forms="none")
    assert turns_endpoint.fork_note(None, {}, None) == (
        "[turns: This is a fork; use no earlier session id or identity in the inherited "
        "conversation. Run moxi by its bare name. Allowed shell forms: not narrowed by a "
        "Moxi tool list.]")


def test_a_reporting_fork_carries_the_whole_duty_inside_the_one_note(start):
    make, _ = start
    ep = make(**{FORK_OF_ENV: "p-1", tl.TOOLS_ENV: LISTED, rp.REPORT_ENV: DUTY.stamp()})
    context = ep.ready("fork", "f-1")
    assert context == note("fork of session p-1. ", duty=DUTY)
    assert context.count("[turns:") == 1 and context.count("moxi turns report \"") == 1
    assert "admitted even if another shell call was refused" in context
    assert "`Found:`" in context and "path" in context and "'nothing here'" in context


def test_a_late_fork_start_gives_its_note_whole_with_the_first_prompt(start):
    make, _ = start
    ep = make(**{FORK_OF_ENV: "p-1", tl.TOOLS_ENV: LISTED, rp.REPORT_ENV: DUTY.stamp()})
    assert ep.ready("fork", "f-1", late=True) is None
    assert ep.prompt("go", "composer") == note("fork of session p-1. ", duty=DUTY)
    assert ep.prompt("again", "composer") is None


def test_a_claude_forks_held_report_is_told_to_end_with_one_word(start):
    make, _ = start
    ep = make(**{rp.REPORT_ENV: DUTY.stamp()})
    ep.ready("fork", "f-1")
    assert ep.reporter.hold("Found: it") == rp.HELD_ONE_WORD


def test_every_other_start_keeps_its_start_list_duty_line_and_held_answer(start):
    make, calls = start
    stamped = {FORK_OF_ENV: "p-1", tl.TOOLS_ENV: LISTED, rp.REPORT_ENV: DUTY.stamp()}
    for harness, source in (("claude", "startup"), ("claude", "resume"),
                            ("codex", "startup"), ("codex", "resume"), ("codex", "fork")):
        calls.clear()
        ep = make(harness=harness, **stamped)
        assert ep.ready(source, "f-1") == \
            f"{rp.duty_line(DUTY)}{listeners.JOIN}comms start block", (harness, source)
        assert calls.count(("start", source)) == 1
        assert ep.reporter.hold("Found: it") == rp.HELD, (harness, source)


@_POSIX
def test_the_report_command_answers_a_fork_with_the_one_word_close(start):
    make, _ = start
    ep = make(**{rp.REPORT_ENV: DUTY.stamp()})
    ep.ready("fork", "f-1")
    session = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
    try:
        assert session.report("Found: it") == {"held": True, "reason": rp.HELD_ONE_WORD,
                                               "invocation": "i1"}
    finally:
        session.close()

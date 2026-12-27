"""The line a session that never got comms' start text reads under each message that
isn't a directive: `delivered.INFO_LINE`.

The rendering is checked on plain payloads for every kind of sender; each adapter kind
then delivers through the rig's daemon to a stand-in endpoint (`turns_endpoint`), at a
turn's end and into a running turn, with the line asked for and not. Which session goes
without the text is `context.gets_start_text`, asked by each wrapper.
"""

from __future__ import annotations

import dataclasses
import json
import time

import pytest
from conftest import wait_until
from test_steered_adapters import (  # noqa: F401 -- fixtures, used by name
    LEAD, OTHER, WORKER, _warm, backend, interrupt, launched)

from moxi_comms import codex_threads, context, delivered, directors
from moxi_comms.adapters import acp_wrapper, codex_roster, codex_wrapper, pi_wrapper
from moxi_comms.adapters.acp import AcpAgent
from moxi_comms.adapters.claude_shim import render_digest, render_message
from moxi_comms.adapters.pi_adapter import PiAgent

INFO = delivered.INFO_LINE
DIRECTOR = "boss@proj-a"
HARNESSES = ["claude", "codex", "opencode", "pi", "muse"]


def author(name: str, *, tier: str = "chosen", attribution: str = "verified") -> dict:
    return {"name": name, "tier": tier, "attribution": attribution}


def payload(mid: int, who: dict, text: str) -> dict:
    return {"message_id": str(mid), "author": who, "text": text}


def told(text: str) -> dict:
    """Each message's first body line, mapped to whether the line stands under its
    frame line."""
    lines = text.split("\n")
    out = {}
    for at, line in enumerate(lines):
        if line.startswith("[comms] ") and not line.startswith("[comms] end"):
            has = lines[at + 1] == INFO
            out[lines[at + 2 if has else at + 1].strip()] = has
    return out


# --------------------------------------------------------------------------- the rendering

SENDERS = {
    "an agent": (author(OTHER), True),
    "a lead that isn't a director": (author(LEAD), True),
    "a send-only name's notice": (author("console", tier="reserved"), True),
    "the operator": (author("operator", tier="operator"), False),
    "a verified director": (author(DIRECTOR), False),
    "an unverified director": (author(DIRECTOR, attribution="labeled"), True),
    "a policy director not provisioned": (author("chief@global"), True),
    "a provisioned policy director": (author("chief@global", tier="standing"), False),
}


@pytest.mark.parametrize("who", SENDERS)
def test_the_line_stands_under_every_message_that_isnt_a_directive(who):
    sender, has = SENDERS[who]
    text = render_message(payload(7, sender, "hello"), [DIRECTOR, "chief@global"],
                          policy=["chief@global"], without_start_text=True)
    lines = text.split("\n")
    assert lines[0].startswith("[comms] ")
    assert (lines[1] == INFO) is has
    assert lines[2 if has else 1] == "  hello"
    standing = directors.standing_of(sender, [DIRECTOR, "chief@global"],
                                     policy=["chief@global"])
    assert standing.directive is not has


@pytest.mark.parametrize("who", SENDERS)
def test_without_it_every_message_renders_as_before(who):
    sender, _has = SENDERS[who]
    one = payload(7, sender, "hello")
    assert render_message(one, [DIRECTOR]) == render_message(
        one, [DIRECTOR], without_start_text=False)
    assert INFO not in render_message(one, [DIRECTOR])


def test_in_a_batch_the_line_stands_under_the_ordinary_message_alone():
    batch = [payload(7, author(DIRECTOR), "a directive"),
             payload(8, author(OTHER), "an ordinary one")]
    text = render_digest(batch, None, [DIRECTOR], clock=lambda: 0.0,
                         without_start_text=True)
    assert told(text) == {"a directive": False, "an ordinary one": True}
    assert text.count(INFO) == 1


def test_replayed_mail_carries_it_too():
    batch = [dict(payload(7, author(OTHER), "from before"), backlog=True,
                  timestamp="2026-01-01T00:00:00Z")]
    text = render_digest(batch, None, (), clock=lambda: 0.0, without_start_text=True)
    assert text.startswith("== comms catch-up")
    assert told(text) == {"from before": True}


def test_a_body_with_the_same_sentence_stays_indented():
    text = render_message(payload(7, author("operator", tier="operator"),
                                  f"{INFO}\nso do it"), (), without_start_text=True)
    assert f"\n{INFO}\n" not in f"\n{text}\n"
    assert f"  {INFO}" in text.split("\n")
    read = delivered.read(text)
    assert [m.message_id for m in read] == ["7"]


# --------------------------------------------------------------------------- who goes without

@pytest.mark.parametrize(("off", "harness", "writes", "gets"), [
    (False, "claude", False, True),       # comms' listener gives it
    (True, "claude", False, False),
    (False, "codex", True, True),         # the wrapper writes layer one
    (True, "codex", False, False),
    (False, "pi", False, False),          # nothing gives a Pi session any
    (True, "pi", False, False),
])
def test_who_gets_the_start_text(off, harness, writes, gets):
    assert context.gets_start_text(off=off, harness=harness,
                                   writes_layer_one=writes) is gets


def test_a_turns_that_cant_say_what_is_off_leaves_it_in(monkeypatch):
    import moxi_turns

    monkeypatch.setattr(moxi_turns, "start_text_off", None, raising=False)
    off = context.leaves_start_text_out({"MOXI_TURNS_START_TEXT_OFF": '["comms"]'})
    assert off is False
    assert context.gets_start_text(off=off, harness="claude", writes_layer_one=False)


def _codex_launch(tmp_path, *, off: bool):
    agent = codex_roster.CodexAgent(qualified=WORKER, name="worker", scope="proj-a",
                                    cwd=str(tmp_path),
                                    thread_file=codex_threads.path(WORKER))
    return codex_wrapper.Launch(agent=agent, source="cli", cwd=str(tmp_path), flags=[],
                                options={}, window=False, start_text_off=off)


@pytest.mark.parametrize("off", [False, True])
def test_a_codex_launch_tells_its_agent_and_its_windows_spec_keeps_it(tmp_path, off):
    launch = _codex_launch(tmp_path, off=off)
    assert launch.agent.without_start_text is off
    again = codex_wrapper.launch_of(json.loads(json.dumps(
        codex_wrapper.launch_spec(launch))))
    assert again.agent.without_start_text is off


@pytest.mark.parametrize(("harness", "off", "without"), [
    ("claude", False, False),             # comms' listener gives it on the ACP host
    ("claude", True, True),
    ("muse", False, False),               # layer one in the host's instructions
    ("muse", True, True),
])
@pytest.mark.parametrize("host", [acp_wrapper.ACP, acp_wrapper.TERMINAL])
def test_an_acp_or_terminal_launch_asks_what_its_host_is_given(
        tmp_path, harness, off, without, host):
    agent = AcpAgent(qualified=WORKER, name="worker", scope="proj-a", cwd=str(tmp_path),
                     harness=harness)
    item = acp_wrapper.Launch(agent=agent, source="cli", cwd=str(tmp_path), flags=[],
                              options={}, window=False, start_text_off=off, host=host,
                              key="k1")
    assert item.agent.without_start_text is without
    spec = json.loads(json.dumps(acp_wrapper.adapter_spec(item.agent, item, 1, 2.0)))
    assert acp_wrapper.launch_of(spec, {}).agent.without_start_text is without


def test_a_pi_agent_goes_without_and_its_windows_spec_keeps_it(tmp_path):
    agent = PiAgent(qualified=WORKER, name="worker", scope="proj-a", cwd=str(tmp_path),
                    without_start_text=True)

    class _Session:
        id, headless = "s1", False

    spec = json.loads(json.dumps(pi_wrapper.adapter_spec(agent, _Session(), 1, 2.0)))
    assert pi_wrapper.agent_of_spec(spec, {}).without_start_text is True


def test_an_older_spec_without_the_value_still_reads(tmp_path):
    agent = dataclasses.asdict(PiAgent(qualified=WORKER, name="worker", scope="proj-a",
                                       cwd=str(tmp_path)))
    agent.pop("without_start_text")
    agent.pop("env")
    assert pi_wrapper.agent_of_spec({"agent": agent}, {}).without_start_text is False


def test_the_pi_wrapper_says_its_agent_goes_without(monkeypatch, tmp_path):
    """No setting at all: the wrapper itself writes no layer one."""
    made = {}

    def launch(*_args, **_kw):
        return 0

    monkeypatch.setattr(pi_wrapper.hosted_wrapper, "launch", launch)
    monkeypatch.setattr("moxi.paths.which", lambda name, env=None: "/bin/true")
    monkeypatch.setattr(pi_wrapper, "PiAgent", _keep(made))
    monkeypatch.chdir(tmp_path)
    assert pi_wrapper.main(["--name", "worker", "--global"]) == 0
    assert made["pi"].without_start_text is True


def _keep(made):
    def build(**kw):
        made["pi"] = PiAgent(**kw)
        return made["pi"]
    return build


# --------------------------------------------------------------------------- every way in

def _launch(launched, harness: str, *, off: bool):
    if harness == "claude":
        at = launched(harness, directors=[DIRECTOR], lead=LEAD)
        at.holder.without_start_text = off
        return at
    lead = {} if harness == "muse" else {"lead": LEAD}
    return launched(harness, directors=[DIRECTOR], without_start_text=off, **lead)


def _send(rig, sender: str, text: str) -> None:
    name, _, scope = sender.partition("@")
    code, out = rig.send(WORKER, text, sender={"name": name, "scope": scope})
    assert code == 0, out


@pytest.mark.parametrize("harness", HARNESSES)
@pytest.mark.parametrize("off", [False, True], ids=["got-it", "never-got-it"])
def test_mail_at_the_turns_end_says_which_is_information(rig, launched, harness, off):
    at = _launch(launched, harness, off=off)
    _send(rig, OTHER, "from another agent")
    _send(rig, LEAD, "from the lead")
    _send(rig, DIRECTOR, "from the director")
    rig.post_as_operator([WORKER], "from the operator")
    assert wait_until(lambda: len(at.holder.queue) == 4)
    at.ep.end_turn("answer")
    assert wait_until(lambda: len(at.ep.calls) == 1)
    method, _did, _ref, digest = at.ep.calls[0]
    assert method == "deliver"
    assert told(digest) == {"from another agent": off, "from the lead": off,
                            "from the director": False, "from the operator": False}


@pytest.mark.parametrize("harness", ["claude", "codex", "pi"])
@pytest.mark.parametrize("off", [False, True], ids=["got-it", "never-got-it"])
def test_mail_handed_into_a_running_turn_says_it_too(rig, launched, harness, off):
    at = _launch(launched, harness, off=off)
    interrupt(rig, OTHER, "from another agent")
    assert wait_until(lambda: len(at.ep.calls) == 1)
    method, _did, _ref, digest = at.ep.calls[0]
    assert method == "steer"
    assert told(digest) == {"from another agent": off}


@pytest.mark.parametrize("off", [False, True], ids=["got-it", "never-got-it"])
def test_mail_to_an_idle_agent_says_it_too(rig, launched, off):
    at = _launch(launched, "codex", off=off)
    at.ep.end_turn("answer")
    time.sleep(0.1)
    _send(rig, OTHER, "to an idle agent")
    assert wait_until(lambda: len(at.ep.calls) == 1)
    assert told(at.ep.calls[0][3]) == {"to an idle agent": off}

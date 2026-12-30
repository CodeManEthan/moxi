"""`--steered-by` and `--lead` on `moxi comms acp` and `moxi comms terminal`: what the
launch hands its adapter, its session's environment and its Windows spec, who leads a
launch that names nobody, what the plan prints, and, through the wrapper's own `plan`,
which message goes into a running turn.

An ACP launch's agent goes to a real `AcpAdapter` on the rig with a turn running
(`test_steered_adapters.launched`), its harness's host played by `FakeEndpoint`. A
terminal launch's agent goes to a real `TerminalAdapter` behind a played terminal host
(`test_terminal_session.Played`).
"""

from __future__ import annotations

import itertools
import json
import os
from types import SimpleNamespace

import pytest
from conftest import wait_until
from fake_turns import fake_find
from test_api_operator_words import APP, held, stand
from test_steered_adapters import (  # noqa: F401 -- `_warm` and `launched` are fixtures
    LEAD,
    OTHER,
    STEERED,
    WORKER,
    _warm,
    after_the_turn,
    helper_reports,
    interrupt,
    interrupt_as_app,
    is_waiting,
    launched,
    steered,
)
from test_steered_launch import (  # noqa: F401 -- `_outside_any_session`, `asked` and `wrapped` are fixtures
    _outside_any_session,
    asked,
    interrupt_as_operator,
    wrapped,
)
from test_terminal_session import Played, Ticks, hand_of, told  # noqa: F401 -- `told`
from turns_endpoint import CODEX, OPENCODE

import moxi_turns
import test_steered_adapters
from moxi_comms import api, attribution, claimhold, directors, machine_line, reserved, secrets
from moxi_comms.adapters import acp_wrapper, respawn
from moxi_comms.adapters.acp import AcpAdapter
from moxi_comms.adapters.terminal_session import TerminalAdapter
from moxi_comms.sender import SenderIdentity

STAMPS = (api.STEERED_BY_ENV, api.LEAD_ENV)
CLAIM = ("--name", "worker", "--scope", "proj-a")
#: The harness whose ACP profile takes a message mid-turn (`steer`), and one whose
#: profile takes none.
STEERS, WAITS = "grok", "muse"
#: A sender comms can't verify.
STRANGER = "stranger@proj-a"
#: What the terminal host is handed after `--`: the tool's own command line.
TOOL = ("tool", "--steered-by", "anyone", "--lead", "x")


@pytest.fixture
def backend():
    return "local"


def planned(*flags, terminal: bool = False, harness: str = STEERS, tail=TOOL,
            check_profile=acp_wrapper._check_profile):
    """One launch through the wrapper's own parser and `plan`: its agent, the host's
    environment, the host's line and the plan's lines."""
    if terminal:
        args = acp_wrapper.terminal_args(["--harness", harness, *CLAIM, *flags, "--",
                                          *tail])
        item = acp_wrapper.plan(args, host=acp_wrapper.TERMINAL,
                                check_profile=lambda *_: None)
    else:
        args = acp_wrapper.build_parser().parse_args(["--harness", harness, *CLAIM,
                                                      *flags])
        item = acp_wrapper.plan(args, check_profile=check_profile)
    lines: list = []
    argv = item.host_argv("host")
    acp_wrapper.print_plan(item, argv, say=lines.append)
    return SimpleNamespace(item=item, agent=item.agent, env=item.env({}), argv=argv,
                           lines=lines)


def stamps(env) -> tuple:
    return tuple(env.get(var) for var in STAMPS)


def steering(at) -> list[str]:
    return [line for line in at.lines if "steered by" in line]


@pytest.fixture
def acp_launched(launched, monkeypatch):  # noqa: F811
    """`acp_launched(harness, agent, offers)`: `launched` for an ACP agent of any
    harness, its host offering `offers`."""
    def make(agent, *, offers=CODEX, mail_first=None):
        monkeypatch.setitem(test_steered_adapters.OFFERS, agent.harness, offers)
        monkeypatch.setitem(test_steered_adapters.HOSTED, agent.harness, AcpAdapter)
        return launched(agent.harness, of=agent, mail_first=mail_first)

    return make


@pytest.fixture
def unverified(monkeypatch):
    """STRANGER's messages read as comms can't verify them: labeled, as a row whose
    author the record can't prove."""
    real = attribution.from_record

    def read(db, msg):
        author = real(db, msg)
        if author.qualified == STRANGER:
            return attribution.Author(author.name, author.scope, author.qualified,
                                      author.tier, attribution.LABELED)
        return author

    monkeypatch.setattr(attribution, "from_record", read)


# --------------------------------------------------------------------------- the flags

@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
@pytest.mark.parametrize("given, qualified", [
    ("planner", "planner"), ("planner@proj-b", "planner@proj-b"),
    ("planner@global", "planner")])
def test_both_values_reach_the_agent_the_env_and_no_host_word(terminal, given, qualified):
    at = planned(f"--lead={given}", terminal=terminal)
    assert (at.agent.steered_by, at.agent.lead) == ("director", qualified)
    assert stamps(at.env) == ("director", qualified)
    head = at.argv[:at.argv.index("--")] if terminal else at.argv
    assert "--steered-by" not in head and "--lead" not in head
    assert "--steered-by" not in acp_wrapper.ACP_WRAPPER_FLAGS
    assert "--lead" not in acp_wrapper.ACP_WRAPPER_FLAGS


@pytest.mark.parametrize("main", [acp_wrapper.main, acp_wrapper.terminal_main],
                         ids=["acp", "terminal"])
@pytest.mark.parametrize("name", ["bad name!", "planner@bad scope!"])
def test_a_lead_that_cant_be_a_name_is_refused_with_nothing_started(
        main, name, capsys, monkeypatch):
    started = []
    monkeypatch.setattr(acp_wrapper, "_run", lambda *a: started.append(a) or 0)
    argv = ["--harness", STEERS, *CLAIM, "--lead", name]
    assert main([*argv, "--", "tool"] if main is acp_wrapper.terminal_main else argv) == 2
    assert "lead '" in capsys.readouterr().err
    assert started == []


@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
def test_a_value_that_isnt_one_is_refused(terminal, capsys):
    with pytest.raises(SystemExit) as ended:
        planned("--steered-by", "everyone", terminal=terminal)
    assert ended.value.code == 2
    assert "--steered-by: invalid choice: 'everyone'" in capsys.readouterr().err


def test_after_the_dashes_they_are_the_tools_own_words_and_set_nothing():
    at = planned(terminal=True)
    assert at.argv[at.argv.index("--") + 1:] == list(TOOL)
    assert (at.agent.steered_by, at.agent.lead) == ("director", None)
    assert stamps(at.env) == ("director", None)


def test_before_the_dashes_they_are_comms_and_the_tools_words_stay_whole():
    at = planned("--steered-by", "nobody", "--lead", "planner", terminal=True)
    assert at.argv[at.argv.index("--") + 1:] == list(TOOL)
    assert (at.agent.steered_by, at.agent.lead) == ("nobody", "planner")


def test_a_resume_keeps_what_its_own_line_names():
    at = planned("--steered-by", "director", "--lead", LEAD, "--resume", "ses-1")
    assert at.item.resume == "ses-1"
    assert (at.agent.steered_by, at.agent.lead) == ("director", LEAD)
    resumed = planned("--resume", "ses-1", "--lead=")
    assert stamps(resumed.env) == ("director", None)


# --------------------------------------------------------------------------- the lead

@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
@pytest.mark.parametrize("scope, qualified", [("global", "planner"),
                                              ("proj-a", "planner@proj-a")])
def test_typed_in_an_agents_shell_that_agent_leads(rig, monkeypatch, terminal, scope,
                                                   qualified):
    with rig.session_holding(SenderIdentity.for_agent("planner", scope)) as path:
        monkeypatch.setenv(claimhold.CLAIM_SOCKET_ENV, str(path))
        at = planned(terminal=terminal)
    assert at.agent.lead == qualified and stamps(at.env) == ("director", qualified)


@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
def test_from_a_persons_terminal_nobody_leads(terminal):
    at = planned(terminal=terminal)
    assert at.agent.lead is None and stamps(at.env) == ("director", None)


@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
def test_an_answer_that_doesnt_come_gives_no_lead_and_the_launch_goes_on(
        rig, monkeypatch, terminal):
    held = rig.shim(name="planner").claims
    held.listen()                       # a live session this process isn't in
    monkeypatch.setenv(claimhold.CLAIM_SOCKET_ENV, str(held.socket_path))
    at = planned("--steered-by", "director", terminal=terminal)
    assert at.agent.lead is None and at.agent.steered_by == "director"


@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
@pytest.mark.parametrize("flags, lead", [
    (("--lead=",), None),
    (("--lead=herald",), "herald"),
    (("--director", "main"), None)], ids=["an-empty-lead", "a-lead", "a-director"])
def test_nobody_is_asked_who_runs_it(asked, terminal, flags, lead):  # noqa: F811
    assert planned(*flags, terminal=terminal).agent.lead == lead
    assert asked == []


@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
def test_only_machine_wide_directors_ask_once_before_anything_starts(
        asked, monkeypatch, terminal):  # noqa: F811
    started = []
    monkeypatch.setattr(acp_wrapper, "_run", lambda item, *_: started.append(len(asked)))
    argv = ["--harness", STEERS, *CLAIM]
    main = acp_wrapper.terminal_main if terminal else acp_wrapper.main
    if terminal:
        monkeypatch.setattr(acp_wrapper, "_check_terminal", lambda *_: None)
    main([*argv, "--", "tool"] if terminal else argv)
    assert started == [1]


@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
def test_a_declared_director_leaves_no_lead(terminal):
    at = planned("--steered-by", "director", "--lead", "planner", "--director", "main",
                 terminal=terminal)
    assert at.agent.lead is None and stamps(at.env) == ("director", None)


@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
def test_a_machine_wide_director_and_the_lead_both_steer(terminal):
    at = planned("--steered-by", "director", "--lead", "planner", terminal=terminal)
    agent = at.agent
    assert (agent.directors, agent.policy_directors) == (["fleet-lead"], ["fleet-lead"])

    def steers(name: str) -> bool:
        author = {"name": name, "tier": "standing", "attribution": "verified"}
        return directors.may_steer(author, agent.steered_by, directors=agent.directors,
                                   policy=agent.policy_directors, lead=agent.lead)

    assert steers("planner") and steers("fleet-lead") and not steers("herald")


# --------------------------------------------------------------------------- the spec

@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
def test_the_windows_spec_carries_both(terminal):
    at = planned("--steered-by", "nobody", "--lead", LEAD, terminal=terminal)
    spec = json.loads(json.dumps(acp_wrapper.adapter_spec(at.agent, at.item, 1, 2.0)))
    back = acp_wrapper.launch_of(spec, at.env)
    assert (back.agent.steered_by, back.agent.lead) == ("nobody", LEAD)
    assert back.host is (acp_wrapper.TERMINAL if terminal else acp_wrapper.ACP)


@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
def test_an_old_spec_without_them_keeps_no_setting(terminal):
    at = planned(terminal=terminal)
    spec = json.loads(json.dumps(acp_wrapper.adapter_spec(at.agent, at.item, 1, 2.0)))
    assert spec["agent"].pop("steered_by") == "director"
    assert "lead" not in spec["agent"]
    back = acp_wrapper.agent_of_spec(spec, at.env)
    assert (back.steered_by, back.lead) == (None, None)


# --------------------------------------------------------------------------- the printout

#: What each launch prints after `  steered by `.
PRINTED = [
    (("--steered-by", "anyone"), "anyone; verified messages only"),
    (("--steered-by", "nobody", "--lead", "planner"), "nobody but the operator"),
    (("--steered-by", "director", "--lead", "planner", "--no-policy-directors"),
     "director: planner (lead)"),
    (("--steered-by", "director", "--lead", "planner"),
     "director: planner (lead), fleet-lead (policy, not provisioned)"),
]
MID_TURN = "; takes no message mid-turn"


@pytest.mark.parametrize("flags, says", PRINTED,
                         ids=["anyone", "nobody", "the-lead", "the-machines-too"])
@pytest.mark.parametrize("harness, terminal, adds", [
    (STEERS, False, ""), (WAITS, False, MID_TURN), (STEERS, True, MID_TURN)],
    ids=["acp-steer", "acp-no-steer", "terminal"])
def test_the_launch_says_who_may_steer_after_the_directors(flags, says, harness,
                                                           terminal, adds):
    at = planned(*flags, harness=harness, terminal=terminal)
    assert at.agent.steered_by == at.env[api.STEERED_BY_ENV] == flags[1]
    assert steering(at) == [f"  steered by {says}{adds}"]
    above = at.lines[at.lines.index(steering(at)[0]) - 1]
    assert above.startswith(("  directors", "  acp", "  terminal")), at.lines


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_claude_and_codex_on_acp_print_what_their_acp_profile_says(harness, monkeypatch):
    """Not what their own host's capabilities say: a profile with neither field set takes
    nothing mid-turn, one with `steer_prompt` takes it."""
    assert "steer" in moxi_turns.adapter_capabilities(harness)
    plain = moxi_turns.acp_profile(harness) or moxi_turns.acp_profile(WAITS)
    for profile, adds in ((plain, MID_TURN),
                          (SimpleNamespace(steer=None, steer_prompt=True), "")):
        monkeypatch.setattr(moxi_turns, "acp_profile", lambda name, p=profile: p)
        at = planned("--steered-by", "anyone", harness=harness)
        assert steering(at) == [f"  steered by anyone; verified messages only{adds}"]


def test_a_turns_whose_profiles_lack_both_fields_adds_nothing(monkeypatch):
    monkeypatch.setattr(moxi_turns, "acp_profile", lambda name: SimpleNamespace(modes=()))
    at = planned("--steered-by", "anyone", harness=WAITS)
    assert steering(at) == ["  steered by anyone; verified messages only"]


# --------------------------------------------------------------------------- neither flag

@pytest.mark.parametrize("terminal", [False, True], ids=["acp", "terminal"])
def test_a_launch_with_neither_flag_stamps_and_prints_the_default(terminal):
    at = planned("--no-policy-directors", terminal=terminal)
    assert (at.agent.steered_by, at.agent.lead) == ("director", None)
    assert stamps(at.env) == ("director", None)
    adds = MID_TURN if terminal else ""
    assert steering(at) == [f"  steered by director: nobody but the operator{adds}"]


# --------------------------------------------------------------------------- to a running turn

def director_led(acp_launched, **kw):
    return acp_launched(planned(f"--lead={LEAD}").agent, **kw)


def test_with_director_the_lead_steers_and_another_agent_waits_once(rig, acp_launched):
    at = director_led(acp_launched)
    interrupt(rig, OTHER, "from another agent")
    assert is_waiting(at)
    interrupt(rig, LEAD, "from the lead")
    steered(at, "from the lead")
    assert "from another agent" not in at.ep.calls[0][3]
    after_the_turn(at, "from another agent", before=1)


def test_with_director_the_operator_steers(rig, acp_launched):
    at = director_led(acp_launched)
    interrupt_as_operator(rig, "from the operator")
    steered(at, "from the operator")


def test_with_director_the_agents_own_helper_steers(rig, acp_launched):
    at = director_led(acp_launched)
    helper_reports("what the helper found")
    steered(at, "what the helper found")


def test_with_director_the_app_with_the_operators_words_steers(rig, acp_launched):
    stand(APP)
    held(rig, APP)
    at = director_led(acp_launched)
    interrupt_as_app(rig)
    steered(at, "The operator answered.")


def test_with_nobody_the_lead_waits(rig, acp_launched):
    at = acp_launched(planned("--steered-by", "nobody", "--lead", LEAD).agent)
    interrupt(rig, LEAD, "from the lead")
    assert is_waiting(at)
    after_the_turn(at, "from the lead")


def test_with_anyone_another_agent_steers(rig, acp_launched):
    at = acp_launched(planned("--steered-by", "anyone").agent)
    interrupt(rig, OTHER, "from another agent")
    steered(at, "from another agent")


def test_with_anyone_a_message_comms_cant_verify_waits(rig, acp_launched, unverified):
    at = acp_launched(planned("--steered-by", "anyone").agent)
    interrupt(rig, STRANGER, "from a stranger")
    assert is_waiting(at)
    interrupt(rig, OTHER, "from another agent")
    steered(at, "from another agent")
    after_the_turn(at, "from a stranger", before=1)


@pytest.mark.parametrize("harness", [*STEERED, "acp"])
def test_with_the_default_unverified_and_send_only_messages_wait(
        rig, launched, wrapped, acp_launched, unverified, harness):  # noqa: F811
    reserved.register("ticker", chain=secrets.from_config())
    if harness == "acp":
        at = director_led(acp_launched)
    else:
        at = launched(harness, of=wrapped(harness, f"--lead={LEAD}").of)
    interrupt(rig, STRANGER, "from a stranger")
    assert is_waiting(at)
    body = machine_line.compose([WORKER], "a notice", posture=machine_line.POSTURE_NONE,
                                interrupt=True)
    rig.record.post_as_reserved("ticker", rig.names_channel, body)
    assert is_waiting(at, 2)
    after_the_turn(at, "from a stranger", "a notice")


def test_a_session_without_steer_takes_each_at_the_turns_end(rig, acp_launched):
    at = planned(f"--lead={LEAD}", harness=WAITS)
    assert steering(at)[0].endswith(MID_TURN)
    at = acp_launched(at.agent, offers=OPENCODE)
    interrupt(rig, LEAD, "from the lead")
    interrupt_as_operator(rig, "from the operator")
    assert wait_until(lambda: len(at.holder.queue) == 2)
    after_the_turn(at, "from the lead", "from the operator")


def test_a_replaced_adapter_keeps_both_from_the_stamps():
    """An ACP Claude Code session binds as `claude-shim`, whose adapter the daemon
    replaces from the session's stamps (`respawn.session_of`)."""
    at = planned("--steered-by", "director", "--lead", LEAD, harness="claude",
                 check_profile=lambda *_: None)
    again = respawn.session_of(at.item.key, at.env)
    assert (again.steered_by, again.lead) == ("director", LEAD)


# --------------------------------------------------------------------------- the terminal

@pytest.fixture
def terminal_adapter(rig, tmp_path):
    """`terminal_adapter(agent)`: a started `TerminalAdapter` for `agent` behind a played
    host (`adapter.host`), its loop on `adapter.ticks`."""
    made: list = []

    def start(agent):
        host, ticks = Played(), Ticks()
        adapter = TerminalAdapter(
            agent, find=fake_find(host), harness_pid=os.getpid(), autoreconnect=True,
            backoff=itertools.repeat(0.05), clock=rig.clock, ask_clock=ticks,
            find_step_s=0.05)
        adapter.host, adapter.ticks = host, ticks
        made.append(adapter)
        adapter.start()
        assert wait_until(lambda: adapter.session is not None
                          and rig.daemon.bindings.get(agent.qualified) is not None)
        return adapter

    yield start
    for adapter in made:
        adapter.stop()
        adapter.host.gone("the test ended")


@pytest.mark.parametrize("steered_by", ["nobody", None])
def test_a_terminal_takes_a_message_sent_to_steer_as_any_other(
        rig, terminal_adapter, steered_by):
    flags = ("--steered-by", steered_by) if steered_by else ()
    at = planned(*flags, f"--lead={LEAD}", terminal=True)
    effective = steered_by or "director"
    assert stamps(at.env) == (effective, LEAD)
    assert steering(at)[0].endswith(MID_TURN)
    adapter = terminal_adapter(at.agent)
    assert (adapter.agent.steered_by, adapter.agent.lead) == (effective, LEAD)
    interrupt(rig, OTHER, "from another agent")
    hand_of(adapter)
    put = adapter.host.put[0]
    assert "from another agent" in put.text and put.sender == OTHER

"""`--steered-by` and `--lead` on comms' wrappers for Claude Code, Codex, OpenCode and Pi:
what a launch hands its adapter and its session's environment, who leads a launch that
names nobody, what the launch prints, and how a launch with neither flag defaults.

`wrapped(harness, *flags)` runs a wrapper up to the point where it would start its
adapter. What it would hand over then goes to a real adapter on the rig, with a turn
running (`test_steered_adapters.launched`).
"""

from __future__ import annotations

import io
import json
import os
from types import SimpleNamespace

import pytest
from test_api_operator_words import APP, held, stand
from test_steered_adapters import (  # noqa: F401 -- `_warm` and `launched` are fixtures
    LEAD,
    OTHER,
    SESSION,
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

import moxi_turns
from moxi_comms import api, claimhold, directors, machine_line, session_names
from moxi_comms.adapters import (acp_wrapper, codex_wrapper, hosted_wrapper,
                                 opencode_wrapper, pi_wrapper, respawn, session)
from moxi_comms.paths import runtime_root
from moxi_comms.sender import SenderIdentity
from moxi_dev.testing import console_script

HARNESSES = ["claude", "codex", "opencode", "pi"]
STAMPS = (api.STEERED_BY_ENV, api.LEAD_ENV)
#: The wrappers a plan is read from, and what turns a launch into its Windows adapter's.
HOSTED = {"codex": codex_wrapper, "opencode": opencode_wrapper}
CLAIM = ("--name", "worker", "--scope", "proj-a")


@pytest.fixture
def backend():
    return "local"


@pytest.fixture(autouse=True)
def _outside_any_session(monkeypatch):
    """A person's own terminal, whatever runs the suite."""
    for var in (claimhold.CLAIM_SOCKET_ENV, "MOXI_COMMS_NAME", "MOXI_COMMS_SCOPE", *STAMPS):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def wrapped(monkeypatch, tmp_path, capsys):
    """`wrapped(harness, *flags, passthrough=())`: what the wrapper would hand its adapter
    (`of`, `steered_by`, `lead`), the environment the harness would get, and the lines it
    prints."""
    seen = {}
    monkeypatch.setattr(session, "launch", lambda s, _binary, _cmd, env, **_:
                        seen.update(of=s, env=env) or 0)
    monkeypatch.setattr(pi_wrapper, "_adapter_process",
                        lambda s, agent, env, *_: seen.update(of=agent, env=env) or 0)
    monkeypatch.setattr(hosted_wrapper, "launch", lambda *_, adapter_process, **__:
                        adapter_process(os.getpid(), None, -1))
    programs = {name: str(console_script(tmp_path, name)) for name in ("claude", "pi")}

    def run(harness: str, *flags, passthrough=()):
        seen.clear()
        capsys.readouterr()
        if harness in HOSTED:
            wrapper, out = HOSTED[harness], io.StringIO()
            launch = wrapper.plan(wrapper.build_parser().parse_args([*CLAIM, *flags]),
                                  cwd=str(tmp_path))
            wrapper.print_plan(launch, [], out)
            seen.update(of=launch.agent, env=launch.env(), launch=launch)
            said = out.getvalue()
        else:
            main = session.main if harness == "claude" else pi_wrapper.main
            argv = [*CLAIM, "--session-id", SESSION, f"--{harness}", programs[harness],
                    *flags, "--", *passthrough]
            assert main(argv) == 0, capsys.readouterr().err
            said = capsys.readouterr().out
        return SimpleNamespace(**seen, steered_by=seen["of"].steered_by,
                               lead=seen["of"].lead, lines=said.splitlines())

    return run


def stamps(env) -> tuple:
    return tuple(env.get(var) for var in STAMPS)


def steering(at) -> list[str]:
    return [line for line in at.lines if "steered by" in line]


def interrupt_as_operator(rig, text: str) -> None:
    body = machine_line.compose([WORKER], text, posture=machine_line.POSTURE_NONE,
                                interrupt=True)
    rig.record.post_as_user(rig.prov.operator_user_id, rig.names_channel, body,
                            token=rig.operator_token)


# --------------------------------------------------------------------------- the flags

def test_the_sign_names_the_wrappers_that_take_the_flags():
    assert api.STEERED_BY_WRAPPERS == {*HARNESSES, "acp", "terminal"}


@pytest.mark.parametrize("harness", HARNESSES)
@pytest.mark.parametrize("given, qualified", [
    ("planner", "planner"), ("planner@proj-b", "planner@proj-b"),
    ("planner@global", "planner")])
def test_both_values_reach_the_adapter_and_the_session_env(
        wrapped, harness, given, qualified):
    at = wrapped(harness, f"--lead={given}")
    assert (at.steered_by, at.lead) == ("director", qualified)
    assert stamps(at.env) == ("director", qualified)


def test_the_claude_adapter_gets_what_its_session_holds(wrapped):
    at = wrapped("claude", "--steered-by", "nobody", "--lead", "planner")
    shim = session.adapter_shim(at.of, os.getpid())
    try:
        assert (shim.steered_by, shim.lead) == ("nobody", "planner")
    finally:
        shim.stop()


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_declared_director_leaves_no_lead(wrapped, harness):
    at = wrapped(harness, "--steered-by", "director", "--lead", "planner",
                 "--director", "main")
    assert at.lead is None and stamps(at.env) == ("director", None)
    assert at.of.directors[0] == "main"


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_machine_wide_director_leaves_the_lead_and_directs_beside_it(wrapped, harness):
    at = wrapped(harness, "--steered-by", "director", "--lead", "planner")
    assert (at.of.directors, at.of.policy_directors) == (["fleet-lead"], ["fleet-lead"])
    assert at.lead == "planner"

    def steers(name: str) -> bool:
        author = {"name": name, "tier": "standing", "attribution": "verified"}
        return directors.may_steer(author, at.steered_by, directors=at.of.directors,
                                   policy=at.of.policy_directors, lead=at.lead)

    assert steers("planner") and steers("fleet-lead") and not steers("herald")


@pytest.mark.parametrize("harness", HARNESSES)
@pytest.mark.parametrize("name", ["bad name!", "planner@bad scope!"])
def test_a_lead_that_cant_be_a_name_is_refused(wrapped, harness, name, capsys):
    if harness in HOSTED:
        with pytest.raises(HOSTED[harness].Refused, match="lead '"):
            wrapped(harness, "--lead", name)
        return
    main = session.main if harness == "claude" else pi_wrapper.main
    assert main([*CLAIM, "--lead", name]) == 2
    assert "lead '" in capsys.readouterr().err


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_value_that_isnt_one_is_refused(wrapped, harness):
    with pytest.raises(SystemExit):
        wrapped(harness, "--steered-by", "everyone")


@pytest.mark.parametrize("harness", sorted(HOSTED))
@pytest.mark.parametrize("flags", [("--steered-by", "anyone"), ("--lead", "planner"),
                                   ("--lead", "")])
def test_a_roster_launch_refuses_both(harness, flags):
    wrapper = HOSTED[harness]
    with pytest.raises(wrapper.Refused, match=f"{flags[0]}: a roster launch takes"):
        wrapper.plan(wrapper.build_parser().parse_args(["coder@proj-a", *flags]))


@pytest.mark.parametrize("parse, tail", [
    (acp_wrapper.build_parser().parse_args, ()), (acp_wrapper.terminal_args, ("--", "tool"))],
    ids=["acp", "terminal"])
@pytest.mark.parametrize("flags, values", [(("--steered-by", "anyone"), ("anyone", None)),
                                           (("--lead", "planner"), (None, "planner"))])
def test_acp_and_terminal_take_both(parse, tail, flags, values):
    args = parse(["--harness", "muse", *CLAIM, *flags, *tail])
    assert (args.steered_by, args.lead) == values


# --------------------------------------------------------------------------- the lead nobody named

@pytest.fixture
def asked(monkeypatch):
    calls = []
    monkeypatch.setattr(session_names, "caller_identity",
                        lambda env=None: calls.append(env) or "planner")
    return calls


@pytest.mark.parametrize("harness", HARNESSES)
@pytest.mark.parametrize("scope, qualified", [("global", "planner"),
                                              ("proj-a", "planner@proj-a")])
def test_a_wrapper_run_in_an_agents_shell_names_that_agent(
        rig, wrapped, monkeypatch, harness, scope, qualified):
    with rig.session_holding(SenderIdentity.for_agent("planner", scope)) as path:
        monkeypatch.setenv(claimhold.CLAIM_SOCKET_ENV, str(path))
        at = wrapped(harness)
    assert at.lead == qualified and stamps(at.env) == ("director", qualified)
    assert at.env.get(claimhold.CLAIM_SOCKET_ENV) != str(path)


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_persons_own_terminal_names_nobody(wrapped, harness):
    at = wrapped(harness)
    assert at.lead is None and stamps(at.env) == ("director", None)


@pytest.mark.parametrize("harness", HARNESSES)
def test_an_env_that_only_claims_a_name_names_nobody(
        rig, wrapped, monkeypatch, harness):
    """The name's stamp with no socket, with the socket of a live session this process
    isn't in, and with one where nothing answers."""
    monkeypatch.setenv("MOXI_COMMS_NAME", "planner")
    assert wrapped(harness, "--steered-by", "director").lead is None
    held = rig.shim(name="planner").claims
    held.listen()
    for path in (held.socket_path, runtime_root() / "claim-gone.sock"):
        monkeypatch.setenv(claimhold.CLAIM_SOCKET_ENV, str(path))
        assert wrapped(harness, "--steered-by", "director").lead is None


@pytest.mark.parametrize("harness", HARNESSES)
@pytest.mark.parametrize("flags, lead", [
    (("--lead=",), None),
    (("--lead=herald",), "herald"),
    (("--director", "main"), None)], ids=["an-empty-lead", "a-lead", "a-director"])
def test_nobody_is_asked_who_runs_it(wrapped, asked, harness, flags, lead):
    assert wrapped(harness, *flags).lead == lead
    assert asked == []


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_launch_with_only_machine_wide_directors_asks(wrapped, asked, harness):
    at = wrapped(harness)
    assert at.of.directors == ["fleet-lead"] and at.lead == "planner"
    assert len(asked) == 1


# --------------------------------------------------------------------------- to a running turn

@pytest.mark.parametrize("harness", STEERED)
@pytest.mark.parametrize("flag", ["--lead", "--director"])
def test_through_the_default_the_lead_or_director_steers_and_another_agent_waits(
        rig, wrapped, launched, harness, flag):  # noqa: F811
    at = launched(harness, of=wrapped(harness, f"{flag}={LEAD}").of)
    interrupt(rig, OTHER, "from another agent")
    assert is_waiting(at)
    interrupt(rig, LEAD, "from the lead")
    steered(at, "from the lead")
    after_the_turn(at, "from another agent", before=1)


@pytest.mark.parametrize("harness", STEERED)
def test_through_the_launch_the_operator_steers_whoever_leads(
        rig, wrapped, launched, harness):  # noqa: F811
    at = launched(harness, of=wrapped(harness, "--steered-by", "nobody",
                                      "--lead", LEAD).of)
    interrupt(rig, LEAD, "from the lead")
    assert is_waiting(at)
    interrupt_as_operator(rig, "from the operator")
    steered(at, "from the operator")
    after_the_turn(at, "from the lead", before=1)


@pytest.mark.parametrize("harness", STEERED)
@pytest.mark.parametrize("sender", ["operator", "app", "helper"])
def test_through_the_default_operator_words_and_the_agents_own_helper_can_steer(
        rig, wrapped, launched, harness, sender):  # noqa: F811
    if sender == "app":
        stand(APP)
        held(rig, APP)
    at = launched(harness, of=wrapped(harness, f"--lead={LEAD}").of)
    if sender == "operator":
        interrupt_as_operator(rig, "from the operator")
        steered(at, "from the operator")
    elif sender == "app":
        interrupt_as_app(rig)
        steered(at, "The operator answered.")
    else:
        helper_reports("what the helper found")
        steered(at, "what the helper found")


def test_through_the_launch_opencode_takes_each_at_the_turns_end(
        rig, wrapped, launched):  # noqa: F811
    at = launched("opencode", of=wrapped("opencode", f"--lead={LEAD}").of)
    interrupt(rig, LEAD, "from the lead")
    interrupt(rig, OTHER, "from another agent")
    after_the_turn(at, "from the lead", "from another agent")


# --------------------------------------------------------------------------- kept, and not kept

def test_a_replaced_claude_adapter_keeps_both(rig, wrapped, launched):  # noqa: F811
    env = wrapped("claude", f"--lead={LEAD}").env
    again = respawn.session_of(SESSION, env)
    assert (again.steered_by, again.lead) == ("director", LEAD)
    assert stamps(again.env({})) == ("director", LEAD)
    at = launched("claude", of=again)
    interrupt(rig, OTHER, "from another agent")
    assert is_waiting(at)
    interrupt(rig, LEAD, "from the lead")
    steered(at, "from the lead")


@pytest.mark.parametrize("harness", ["codex", "opencode", "pi"])
def test_an_adapter_started_from_its_spec_keeps_both(wrapped, harness):
    """Windows starts these adapters from a spec, never from the wrapper's own objects."""
    at = wrapped(harness, "--steered-by", "director", "--lead", LEAD)
    if harness == "pi":
        held = session.Session(SESSION, name="worker", harness="pi")
        spec = json.loads(json.dumps(pi_wrapper.adapter_spec(at.of, held, 1, 2.0)))
        back = pi_wrapper.agent_of_spec(spec, at.env)
    else:
        spec = json.loads(json.dumps(HOSTED[harness].launch_spec(at.launch)))
        back = HOSTED[harness].launch_of(spec).agent
    assert (back.steered_by, back.lead) == ("director", LEAD)


#: The words that continue a session, per harness: (the wrapper's, the harness's own).
RESUMES = {"claude": ((), ("--resume", SESSION)), "codex": (("--resume", "t-1"), ()),
           "opencode": (("--resume", "s-1"), ()), "pi": ((), ("--session", SESSION))}
FORKS = {"claude": ((), ("--resume", SESSION, "--fork-session")),
         "opencode": (("--fork", "s-1"), ()), "pi": ((), ("--fork", SESSION))}


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_resume_that_names_them_has_them(wrapped, harness):
    own, passthrough = RESUMES[harness]
    at = wrapped(harness, "--steered-by", "director", "--lead", LEAD, *own,
                 passthrough=passthrough)
    assert (at.steered_by, at.lead) == ("director", LEAD)
    assert stamps(at.env) == ("director", LEAD)


@pytest.mark.parametrize("harness, words", [
    *((harness, ((), ())) for harness in HARNESSES), *FORKS.items()],
    ids=[*(f"{harness}-new" for harness in HARNESSES),
         *(f"{harness}-fork" for harness in FORKS)])
def test_a_session_started_inside_the_agent_takes_neither_over(
        wrapped, monkeypatch, harness, words):
    monkeypatch.setenv(api.STEERED_BY_ENV, "nobody")
    monkeypatch.setenv(api.LEAD_ENV, LEAD)
    own, passthrough = words
    at = wrapped(harness, *own, passthrough=passthrough)
    assert (at.steered_by, at.lead) == ("director", None)
    assert stamps(at.env) == ("director", None)


# --------------------------------------------------------------------------- the printout

#: What each launch prints after `  steered by `, before what the harness adds.
PRINTED = [
    (("--steered-by", "anyone"), "anyone; verified messages only"),
    (("--steered-by", "nobody", "--lead", "planner"), "nobody but the operator"),
    (("--steered-by", "director", "--no-policy-directors"),
     "director: nobody but the operator"),
    (("--steered-by", "director", "--lead", "planner", "--no-policy-directors"),
     "director: planner (lead)"),
    (("--steered-by", "director", "--lead", "planner"),
     "director: planner (lead), fleet-lead (policy, not provisioned)"),
    (("--steered-by", "director", "--lead", "fleet-lead"), "director: fleet-lead (lead)"),
    (("--steered-by", "director", "--lead", "planner", "--director", "main"),
     "director: main, fleet-lead (policy, not provisioned)"),
]
ADDS = {"opencode": "; takes no message mid-turn"}


@pytest.mark.parametrize("harness", HARNESSES)
@pytest.mark.parametrize("flags, says", PRINTED, ids=[
    "anyone", "nobody", "director-of-none", "the-lead", "the-machines-too",
    "a-lead-the-machine-names", "a-director"])
def test_the_launch_says_who_may_steer(wrapped, harness, flags, says):
    at = wrapped(harness, *flags)
    assert at.steered_by == at.env[api.STEERED_BY_ENV] == flags[1]
    assert steering(at) == [f"  steered by {says}{ADDS.get(harness, '')}"]


HEADLESS = ("--headless", "--brief", "go", "--exit", "idle=5m")


def test_a_headless_claude_reads_it_at_the_next_turn(capsys):
    assert session.main([*CLAIM, "--session-id", SESSION, "--steered-by", "director",
                         "--lead", "planner", "--no-policy-directors", *HEADLESS,
                         "--dry-run"]) == 0
    assert ("  steered by director: planner (lead); read at the next turn"
            in capsys.readouterr().out.splitlines())


def test_a_turns_that_cant_say_what_a_harness_takes_adds_nothing(wrapped, monkeypatch):
    assert "steer" not in moxi_turns.adapter_capabilities("opencode")
    monkeypatch.setitem(vars(moxi_turns), "adapter_capabilities", None)
    assert steering(wrapped("opencode", "--steered-by", "anyone")) == [
        "  steered by anyone; verified messages only"]


# --------------------------------------------------------------------------- neither flag

@pytest.mark.parametrize("harness", HARNESSES)
def test_a_launch_with_neither_flag_stamps_and_prints_the_default(wrapped, harness):
    at = wrapped(harness, "--no-policy-directors")
    assert (at.steered_by, at.lead) == ("director", None)
    assert stamps(at.env) == ("director", None)
    assert steering(at) == [
        f"  steered by director: nobody but the operator{ADDS.get(harness, '')}"]

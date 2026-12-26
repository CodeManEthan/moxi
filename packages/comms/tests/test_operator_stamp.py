"""The operator's stamp (`MOXI_COMMS_OPERATOR`) and the sessions it must not reach.

  * No wrapper passes it to its agent, and a launcher scrubs it with comms' other
    per-session variables (`SESSION_ENV`).
  * A shell that holds it inside an agent's session is that agent when its claim holder
    answers for it with an identity: `send`, `reply` and `remove` go out as the agent and
    say so in one line. Where that can't be proven, they are refused and nothing goes.
  * `moxi comms whoami` gives the verdict and the exit code a send gives, over one table
    of cases, by the same check (`claimhold.sender_verdict`).
"""

from __future__ import annotations

import os

import pytest

from claim_kit import World, wait_for
from conftest import clock_reads_warm

from moxi_comms import claimhold, sending
from moxi_comms.adapters import acp_wrapper, codex_wrapper, opencode_wrapper, session
from moxi_comms.sender import SendFailed

PLANNER = "planner@proj-a"
OPERATOR_ENV = "MOXI_COMMS_OPERATOR"
IGNORED = (f"as {PLANNER}: this shell is inside {PLANNER}'s session, so the operator's "
           "stamp in it doesn't count.")


# --------------------------------------------------------------------------- the wrappers

def _claude(tmp_path):
    return session.Session("op-claude", name="worker", project="proj-a").env()


def _pi(tmp_path):
    return session.Session("op-pi", name="worker", project="proj-a", harness="pi").env()


def _codex(tmp_path):
    args = codex_wrapper.build_parser().parse_args(["--name", "worker"])
    return codex_wrapper.plan(args, cwd=str(tmp_path),
                              endpoint=lambda: (None, "")).agent.env(None)


def _opencode(tmp_path):
    args = opencode_wrapper.build_parser().parse_args(["--name", "worker"])
    launch = opencode_wrapper.plan(args, cwd=str(tmp_path), endpoint=lambda: (None, ""))
    return launch.env()


def _acp(tmp_path):
    args = acp_wrapper.build_parser().parse_args(
        ["--harness", "opencode", "--name", "worker", "--cwd", str(tmp_path)])
    return acp_wrapper.plan(args, check_profile=lambda *_: None,
                            endpoint=lambda: (None, "")).env()


def _terminal(tmp_path):
    args = acp_wrapper.terminal_args(["--harness", "grok", "--name", "worker",
                                      "--cwd", str(tmp_path), "--", "grok"])
    return acp_wrapper.plan(args, check_profile=lambda *_: None,
                            endpoint=lambda: (None, ""), host=acp_wrapper.TERMINAL).env()


@pytest.mark.parametrize("agent_env", [_claude, _codex, _opencode, _pi, _acp, _terminal],
                         ids=["claude", "codex", "opencode", "pi", "acp", "terminal"])
def test_no_wrapper_passes_the_operators_stamp_to_its_agent(agent_env, tmp_path,
                                                            monkeypatch):
    monkeypatch.setenv(OPERATOR_ENV, "900001")
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))
    env = agent_env(tmp_path)
    assert OPERATOR_ENV not in env
    assert env.get("MOXI_COMMS_NAME") == "worker", "the agent's own stamp is there"


def test_the_wrappers_scrub_and_the_launchers_hold_the_stamp():
    from moxi import modules

    assert OPERATOR_ENV in session.INHERITED_COMMS_ENV
    assert OPERATOR_ENV in modules.session_env(), "a launcher scrubs it before a launch"
    stamped = session.stamped_env({OPERATOR_ENV: "900001", "PATH": "/bin"}, name="worker")
    assert OPERATOR_ENV not in stamped and stamped["PATH"] == "/bin"


# --------------------------------------------------------------------------- both stamps

@pytest.fixture
def world(rig, monkeypatch):
    clock_reads_warm(monkeypatch, "codex")
    w = World()
    yield w
    w.stop()


def both(rig, s) -> dict:
    return {"MOXI_COMMS_CLAIM_SOCKET": s.socket, OPERATOR_ENV: rig.prov.operator_user_id}


def history(rig) -> list:
    return rig.record.history(rig.names_channel)


def sent_id(out: str) -> str:
    return [line for line in out.splitlines() if line.startswith("sent ")][0].split()[1]


def adapter_dies(s):
    """`s`'s adapter ends while its session runs; its claim file stays."""
    s.client.close()
    assert wait_for(lambda: (s.record() or {}).get("state") == "offline")
    s.holder.close(remove_file=False)


def test_inside_a_session_whose_holder_answers_send_reply_and_remove_go_as_the_agent(
        rig, world):
    s = world.real("planner")
    code, out = rig.cli(["send", "--posture", "once", "--new-name", "nobody", "first"],
                        env=both(rig, s))
    assert code == 0, out
    assert f"Sent {IGNORED}" in out.splitlines()
    mine = sent_id(out)
    assert history(rig)[-1].author_id == PLANNER
    other = rig.post_as("bob@proj-a", ["planner"], "a question")
    code, out = rig.cli(["reply", str(other.id), "an answer"], env=both(rig, s))
    assert code == 0, out
    assert f"Sent {IGNORED}" in out.splitlines()
    assert history(rig)[-1].author_id == PLANNER
    code, out = rig.cli(["remove", mine], env=both(rig, s))
    assert code == 0, out
    assert out.splitlines() == ["withdrawn from nobody", f"Withdrawn {IGNORED}"]


def test_without_the_stamp_the_same_sends_say_nothing_more(rig, world):
    s = world.real("planner")
    code, out = rig.cli(["send", "--posture", "none", "--new-name", "nobody", "x"],
                        env={"MOXI_COMMS_CLAIM_SOCKET": s.socket})
    assert code == 0 and out.splitlines()[0] == f"sent {sent_id(out)} to nobody in #names"
    assert "Sent as" not in out and "stamp" not in out, out
    code, out = rig.cli(["remove", sent_id(out)], env={"MOXI_COMMS_CLAIM_SOCKET": s.socket})
    assert (code, out) == (0, "withdrawn from nobody\n")


def _not_inside(rig, world):
    return both(rig, world.session("planner"))


def _gone_with_its_file(rig, world):
    s = world.real("planner")
    adapter_dies(s)
    assert claimhold.dead_adapter_answer(s.socket) is not None, "no proof beside the stamp"
    return both(rig, s)


def _gone(rig, world):
    s = world.real("planner")
    s.holder.close()
    return both(rig, s)


def _name_beside_the_stamp(rig, world):
    world.real("planner")
    return {"MOXI_COMMS_NAME": "planner", "MOXI_COMMS_SCOPE": "proj-a",
            OPERATOR_ENV: rig.prov.operator_user_id}


def _no_claim_socket(rig, world):
    world.real("planner")
    return {OPERATOR_ENV: rig.prov.operator_user_id}


UNPROVEN = {
    "the holder says this process is not inside": (_not_inside, "operator-in-session"),
    "the adapter is gone and its claim file stays": (_gone_with_its_file,
                                                     "operator-in-session"),
    "the adapter is gone": (_gone, "operator-in-session"),
    "a name variable beside the stamp": (_name_beside_the_stamp, "operator-and-claim"),
    "no claim socket": (_no_claim_socket, "operator-in-session"),
}


@pytest.mark.parametrize("case", list(UNPROVEN), ids=list(UNPROVEN))
def test_where_it_cant_be_proven_both_stamps_are_refused_and_nothing_goes(rig, world,
                                                                          case):
    make, code_word = UNPROVEN[case]
    mine = rig.post_as(PLANNER, ["nobody"], "to withdraw")
    other = rig.post_as("bob@proj-a", ["planner"], "a question")
    env = make(rig, world)
    before = len(history(rig))
    verdict = claimhold.sender_verdict(dict(os.environ, **env))
    assert verdict.lane == claimhold.LANE_NONE and verdict.refused.code == code_word
    for argv in (["send", "--posture", "none", "--new-name", "nobody", "x"],
                 ["reply", str(other.id), "y"]):
        code, out = rig.cli(argv, env=env, stamp_only=True)
        assert code == 3 and "comms cannot tell who this process is" in out, out
        assert "Sent as" not in out
    code, out = rig.cli(["remove", str(mine.id)], env=env, stamp_only=True)
    assert code == 3 and "Nothing was withdrawn" in out and "withdrawn from" not in out
    assert len(history(rig)) == before


# --------------------------------------------------------------------------- whoami

def _bound(rig, world, mp):
    return {"MOXI_COMMS_CLAIM_SOCKET": world.real("planner").socket}


def _reconnecting(rig, world, mp):
    s = world.real("planner")
    s.holder.went_offline()
    return {"MOXI_COMMS_CLAIM_SOCKET": s.socket}


def _adapter_gone_file_stays(rig, world, mp):
    s = world.real("planner")
    adapter_dies(s)
    return {"MOXI_COMMS_CLAIM_SOCKET": s.socket}


def _adapter_gone(rig, world, mp):
    s = world.real("planner")
    s.holder.close()
    return {"MOXI_COMMS_CLAIM_SOCKET": s.socket}


def _claim_refused(rig, world, mp):
    return {"MOXI_COMMS_CLAIM_SOCKET": world.session("planner").socket}


def _stamp_alone(rig, world, mp):
    return {"MOXI_COMMS_NAME": "planner", "MOXI_COMMS_SCOPE": "proj-a"}


def _nothing(rig, world, mp):
    return {}


def _stamp_and_claim(rig, world, mp):
    return both(rig, world.real("planner"))


def _operators_terminal(rig, world, mp):
    return {OPERATOR_ENV: rig.prov.operator_user_id}


def _no_agent_credential(rig, world, mp):
    s = world.real("planner")
    real = s.holder.claim_answer

    def tokenless():
        answer = real()
        answer.pop("token", None)
        return answer

    mp.setattr(s.holder, "claim_answer", tokenless)
    return {"MOXI_COMMS_CLAIM_SOCKET": s.socket}


def _no_operator_credential(rig, world, mp):
    def missing(*_a, **_k):
        raise SendFailed("#names is not provisioned")

    mp.setattr(sending, "operator_credential", missing)
    return {OPERATOR_ENV: rig.prov.operator_user_id}


#: case -> (its setup, the exit code both give, whoami's first line).
TABLE = {
    "bound": (_bound, 0, f"{PLANNER} (bound)"),
    "reconnecting": (_reconnecting, 75, f"{PLANNER} (offline)"),
    "adapter gone, file stays": (_adapter_gone_file_stays, 75, f"{PLANNER} (offline)"),
    "adapter gone": (_adapter_gone, 3, None),
    "claim refused": (_claim_refused, 3, None),
    "no claim socket, a stamp": (_stamp_alone, 3, None),
    "no claim socket, no stamp": (_nothing, 3, None),
    "stamp and claim": (_stamp_and_claim, 0, f"{PLANNER} (bound)"),
    "the operator's terminal": (_operators_terminal, 0, "operator"),
    "no credential": (_no_agent_credential, 3, f"{PLANNER} (bound)"),
    "no operator credential": (_no_operator_credential, 1, "operator"),
}


@pytest.mark.parametrize("backend", ["local"], indirect=True)
@pytest.mark.parametrize("case", list(TABLE), ids=list(TABLE))
def test_whoami_gives_a_sends_verdict_and_exit_code(rig, world, monkeypatch, case):
    make, expected, first = TABLE[case]
    env = make(rig, world, monkeypatch)
    before = len(history(rig))
    who, said = rig.cli(["whoami"], env=env)
    code, out = rig.cli(["send", "--posture", "none", "--new-name", "nobody", "x"],
                        env=env, stamp_only=True)
    assert (who, code) == (expected, expected), (said, out)
    lines = said.splitlines()
    if first is not None:
        assert lines[0] == first, said
    assert "nothing was sent" not in said.lower(), said
    assert "token" not in said and not [w for w in said.split() if len(w) >= 40]
    if expected == 0:
        assert len(history(rig)) == before + 1
        if case == "stamp and claim":
            assert lines[-1] == (f"this shell is inside {PLANNER}'s session, so the "
                                 "operator's stamp in it doesn't count."), said
            assert f"Sent {IGNORED}" in out.splitlines()
        return
    assert len(history(rig)) == before
    assert lines[-1] == claimhold.unsent(out.splitlines()[-1]), (said, out)


def test_whoami_and_a_send_share_one_check():
    import inspect

    from moxi_comms import cli

    assert "sender_verdict" in inspect.getsource(claimhold.whoami)
    assert "sender_verdict" in inspect.getsource(sending._send)
    assert "sender_verdict" in inspect.getsource(sending._delete)
    assert "claimhold.whoami" in inspect.getsource(cli.cmd_whoami)


def test_a_claim_records_its_session_on_whoami_when_bound(rig, world):
    s = world.real("planner")
    s.holder.launch_session = "0a1b2c3d-sess"
    code, out = rig.cli(["whoami"], env={"MOXI_COMMS_CLAIM_SOCKET": s.socket})
    assert (code, out.splitlines()) == (0, [f"{PLANNER} (bound)", "session 0a1b2c3d-sess"])
    s.holder.went_offline()
    code, out = rig.cli(["whoami"], env={"MOXI_COMMS_CLAIM_SOCKET": s.socket})
    assert code == 75
    assert out.splitlines()[:2] == [f"{PLANNER} (offline)", "session 0a1b2c3d-sess"]
    assert out.splitlines()[2].startswith(f"{PLANNER} is offline: ")

"""Who may steer a session: the rule (`directors.may_steer`), its two stamps, and what
says that this comms knows them."""

from __future__ import annotations

import pytest

from moxi_comms import api, directors, module
from moxi_comms.adapters import session
from moxi_comms.adapters.claude_shim import frame_line

LEAD, POLICY, STARTER = "lead@proj-a", "fleet-lead", "starter@proj-a"
#: A launch that declared a director, on a box with a policy director.
DECLARED = {"directors": (LEAD, POLICY), "policy": (POLICY,)}
#: A launch that declared none, made by another agent, on the same box.
STARTED = {"directors": (POLICY,), "policy": (POLICY,), "lead": STARTER}


def author(name="herald", tier="chosen", attribution="verified") -> dict:
    return {"name": name, "tier": tier, "attribution": attribution}


#: Each sender, the launch it writes to, and whether it steers under `anyone`,
#: `director` and `nobody`.
TABLE = {
    "the operator": (author("sam", "operator"), DECLARED, (True, True, True)),
    "the app with the operator's words": (
        author("claude-app", "standing"), {**DECLARED, "has_operator_words": True},
        (True, True, True)),
    "the app without them": (
        author("claude-app", "standing"), DECLARED, (True, False, False)),
    "a declared director": (author(LEAD), DECLARED, (True, True, False)),
    "a provisioned policy director": (
        author(POLICY, "standing"), DECLARED, (True, True, False)),
    "a policy director nobody provisioned": (
        author(POLICY), DECLARED, (True, False, False)),
    "the agent that started it": (author(STARTER), STARTED, (True, True, False)),
    "a policy director beside that agent": (
        author(POLICY, "standing"), STARTED, (True, True, False)),
    "the agent that started it, beside a declared director": (
        author(STARTER), {**DECLARED, "lead": STARTER}, (True, False, False)),
    "the starter's name in another scope": (
        author("starter@proj-b"), STARTED, (True, False, False)),
    "its own helper": (
        author("worker-helper", "send-only"), {**DECLARED, "from_helper": True},
        (True, True, True)),
    "another agent": (author(), DECLARED, (True, False, False)),
    "another agent, no lead at all": (author(), {}, (True, False, False)),
    "a send-only name": (author("rounds", "send-only"), DECLARED, (True, False, False)),
    "a sender comms can't verify": (
        author(attribution="labeled"), DECLARED, (False, False, False)),
    "a director comms can't verify": (
        author(LEAD, attribution="labeled"), DECLARED, (False, False, False)),
    "the starter, unverified": (
        author(STARTER, attribution="labeled"), STARTED, (False, False, False)),
    "a helper's name comms can't verify": (
        author("worker-helper", attribution="labeled"),
        {**DECLARED, "from_helper": True}, (False, False, False)),
    "words comms can't verify": (
        author("claude-app", "standing", "labeled"),
        {**DECLARED, "has_operator_words": True}, (False, False, False)),
}


@pytest.mark.parametrize("who", TABLE)
def test_the_table(who):
    sender, launch, answers = TABLE[who]
    got = tuple(directors.may_steer(sender, value, **launch)
                for value in directors.STEERED_BY)
    assert got == answers


@pytest.mark.parametrize("who", TABLE)
def test_a_session_with_no_setting_is_steered_by_anyone(who):
    sender, launch, _ = TABLE[who]
    assert directors.may_steer(sender, None, **launch) is True


@pytest.mark.parametrize("who", TABLE)
def test_what_reads_as_a_directive_steers_under_director(who):
    sender, launch, _ = TABLE[who]
    reads = directors.standing_of(sender, launch.get("directors", ()),
                                  policy=launch.get("policy", ()))
    if reads.directive:
        assert directors.may_steer(sender, directors.DIRECTOR, **launch)


def test_a_missing_author_does_not_steer():
    assert not any(directors.may_steer({}, value) for value in directors.STEERED_BY)
    assert not directors.may_steer(None, directors.ANYONE)


def test_the_leads_message_stays_information():
    line = frame_line({"author": author(STARTER), "message_id": "7"}, STARTED["directors"],
                      policy=STARTED["policy"])
    assert line.startswith(f"[comms] from {STARTER} ") and "director" not in line


# --------------------------------------------------------------------------- the stamps

@pytest.mark.parametrize("value", directors.STEERED_BY)
def test_the_stamps_read_back(value):
    env = directors.steer_stamp(value, STARTER)
    assert env == {"MOXI_COMMS_STEERED_BY": value, "MOXI_COMMS_LEAD": STARTER}
    assert directors.steered_by_from_env(env) == value
    assert directors.lead_from_env(env) == STARTER


def test_nothing_given_stamps_nothing_and_reads_as_none():
    assert directors.steer_stamp(None) == {}
    assert directors.steered_by_from_env({}) is None
    assert directors.lead_from_env({"MOXI_COMMS_LEAD": " "}) is None


def test_a_value_this_comms_does_not_know_reads_as_director():
    assert directors.steered_by_from_env({"MOXI_COMMS_STEERED_BY": "team"}) == "director"


def test_an_agent_started_inside_another_takes_neither():
    outer = {**directors.steer_stamp("nobody", STARTER), "PATH": "/bin"}
    env = session.stamped_env(outer, name="inner", global_=True)
    assert not {"MOXI_COMMS_STEERED_BY", "MOXI_COMMS_LEAD"} & set(env)
    own = session.stamped_env(outer, name="inner", global_=True, steered_by="anyone")
    assert own["MOXI_COMMS_STEERED_BY"] == "anyone" and "MOXI_COMMS_LEAD" not in own


def test_a_launcher_scrubs_both_stamps():
    assert {"MOXI_COMMS_STEERED_BY", "MOXI_COMMS_LEAD"} <= set(module.SESSION_ENV)
    assert set(module.SESSION_ENV) <= set(module.INTERNAL_ENV)


# --------------------------------------------------------------------- what says it knows

def test_the_api_says_which_wrappers_take_the_flags():
    assert api.STEERED_BY == ("anyone", "director", "nobody")
    assert api.STEERED_BY_WRAPPERS == {"acp", "claude", "codex", "opencode", "pi",
                                       "terminal"}
    assert (api.STEERED_BY_ENV, api.LEAD_ENV) == ("MOXI_COMMS_STEERED_BY",
                                                  "MOXI_COMMS_LEAD")

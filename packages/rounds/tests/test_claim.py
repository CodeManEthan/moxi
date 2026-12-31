"""`claim`: a worker records itself on a build in a role its round's flow gives; the
session it ran in, from turns; the act's id printed last; and the commission's own
`started_in`, recorded the same way."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from moxi_rounds import acts, claiming, commissioning, dropping, log, opening
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused

ROUND = "proj-a/a-round"
SESSION = "5f0c7b2e-0000-4000-8000-00000000c1a1"
IN_SESSION = acts.Caller("claude", SESSION, sole=True)
ACT = "0123456789abcdef"


@pytest.fixture(autouse=True)
def settlers(monkeypatch):
    """Each settler an act would start, as `(verb, act, caller)`; none is started."""
    started = []
    monkeypatch.setattr(acts, "start_settler", lambda **given: started.append(
        (given["verb"], given["act"], given["caller_"])))
    return started


@pytest.fixture
def project(git_repo, tmp_path, capsys):
    """`proj-a` rooted at the test's git repo with its rounds under a notes folder of
    its own. Returns the round folder the round `ROUND` will have."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-round"


def opened(round_dir, flow="fix", steps=None):
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow=flow)
    if steps is not None:
        log.append(log.round_log(round_dir), "flow.changed",
                   {"was": flow, "flow": "own", "steps": steps, "by": "planner"},
                   by="planner")
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")


@pytest.fixture
def built(project, capsys):
    """The round in the `fix` flow with B1 commissioned from a session. Returns `(round
    folder, the commission)`."""
    opened(project)
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner",
                                    caller_=IN_SESSION)
    capsys.readouterr()
    return project, made


def of(round_dir, kind: str) -> list[dict]:
    return [one for one in log.read(log.round_log(round_dir)) if one["type"] == kind]


# -- the roles a flow gives --------------------------------------------------------------

@pytest.mark.parametrize("flow", ["fix", "small", "full"])
def test_the_shipped_flows_give_a_builder_a_judge_and_a_checker(flow):
    from moxi_rounds import flows

    assert claiming.roles(flows.BUILT_IN[flow]) == ("builder", "judge", "checker")


def test_a_flow_of_the_user_s_own_gives_each_role_its_own_steps_name():
    entries = [{"step": "design", "by": "lead"},
               {"step": "build", "by": "maker"},
               {"step": "audit", "does": "report", "by": "auditor"},
               {"step": "verify-build", "by": "checker"},
               {"step": "finish", "by": "maker"},
               {"step": "retro", "by": "worker"}]

    # The check is rounds' own builder's and the render step its judge's; the round's
    # own steps give no role.
    assert claiming.roles(entries) == ("maker", "builder", "judge", "auditor", "checker")


def test_a_claim_s_roles_use_the_same_override_as_the_board():
    entries = [{"step": "build", "by": "maker"},
               {"step": "check", "by": "tester"},
               {"step": "finish", "by": "maker"}]

    assert claiming.roles(entries) == ("maker", "builder", "judge")


# -- the claim ---------------------------------------------------------------------------

def test_a_claim_records_the_build_role_session_and_act_and_prints_the_act_last(
        built, monkeypatch, capsys, settlers):
    round_dir, made = built
    monkeypatch.setattr(acts, "caller", lambda: IN_SESSION)
    monkeypatch.setattr(acts, "new_act", lambda: ACT)

    assert main(["claim", ROUND, "B1", "--as", "coder"]) == 0

    [claimed] = of(round_dir, "build.claimed")
    assert {key: claimed[key] for key in ("stage", "build", "role", "harness", "session",
                                          "act", "sole", "actor")} == {
        "stage": "B1", "build": made.build, "role": "builder", "harness": "claude",
        "session": SESSION, "act": ACT, "sole": True, "actor": "coder"}
    printed = capsys.readouterr().out.splitlines()
    assert printed[-1] == f"claimed B1 of {ROUND} as builder; act {ACT}"
    assert acts.ends_with_act("\n".join(printed) + "\n\n", ACT)
    # The commission's settler, then the claim's.
    assert settlers[-1] == ("claim", ACT, IN_SESSION)
    assert settlers[0][0] == "commission"


def test_a_claim_with_no_session_is_recorded_and_says_none_will_show(
        built, monkeypatch, capsys):
    round_dir, _made = built
    monkeypatch.setattr(acts, "caller", lambda: acts.NO_SESSION)

    assert main(["claim", ROUND, "B1", "--role", "checker"]) == 0

    [claimed] = of(round_dir, "build.claimed")
    assert (claimed["role"], claimed["harness"], claimed["session"], claimed["sole"]) == (
        "checker", None, None, False)
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == acts.no_session_line("claim")
    assert printed[-1] == f"claimed B1 of {ROUND} as checker; act {claimed['act']}"


def test_a_claim_in_the_build_s_worktree_names_its_round_and_stage(
        built, monkeypatch, capsys):
    round_dir, made = built
    monkeypatch.setattr(acts, "caller", lambda: IN_SESSION)
    monkeypatch.chdir(made.worktree)

    assert main(["claim"]) == 0

    [claimed] = of(round_dir, "build.claimed")
    assert (claimed["stage"], claimed["build"]) == ("B1", made.build)


def test_a_role_the_flow_gives_no_step_from_build_on_is_refused_naming_its_roles(built):
    with pytest.raises(Refused) as caught:
        claiming.claim(ROUND, "B1", by="coder", role="lead", caller_=IN_SESSION)

    [unmet] = caught.value.unmet
    assert "its roles are builder, judge, checker" in unmet.reason
    assert unmet.fix == (f"moxi rounds claim {ROUND} B1 --role ROLE, ROLE one of builder, "
                         "judge, checker")


def test_a_role_of_the_user_s_own_flow_is_taken(project, capsys):
    opened(project, steps=[{"step": "build", "by": "maker"},
                           {"step": "audit", "does": "report", "by": "auditor"},
                           {"step": "finish", "by": "maker"}])
    commissioning.commission(ROUND, "B1", builder="coder", by="planner",
                             caller_=acts.NO_SESSION)

    made = claiming.claim(ROUND, "B1", by="someone", role="auditor", caller_=IN_SESSION)

    assert made.event["role"] == "auditor"


def test_a_stage_with_no_open_build_is_refused_with_the_fix(project):
    opened(project)

    with pytest.raises(Refused) as caught:
        claiming.claim(ROUND, "B1", by="coder", caller_=IN_SESSION)

    [unmet] = caught.value.unmet
    assert unmet.reason == f"B1 of {ROUND} has no open build to claim"
    assert unmet.fix.startswith(f"moxi rounds next {ROUND}")
    assert not of(project, "build.claimed")


def test_a_dropped_build_takes_no_claim(built):
    round_dir, _made = built
    dropping.drop_build(ROUND, "B1", by="lead", record="comms:1234567", run_by="planner")

    with pytest.raises(Refused):
        claiming.claim(ROUND, "B1", by="coder", caller_=IN_SESSION)


# -- the commission's own act ------------------------------------------------------------

def test_a_commission_in_a_session_records_where_it_started_and_prints_the_act_last(
        project, monkeypatch, capsys):
    opened(project)
    monkeypatch.setattr(acts, "caller", lambda: acts.Caller("codex", "thread-1",
                                                            sole=False))
    monkeypatch.setattr(acts, "new_act", lambda: ACT)

    assert main(["commission", "--finished-line", "quiet", ROUND, "B1", "--builder", "coder", "--kind", "work", "--as", "planner"]) == 0

    [event] = of(project, "build.commissioned")
    assert event["started_in"] == {"harness": "codex", "session": "thread-1", "act": ACT,
                                   "sole": False}
    printed = capsys.readouterr().out.splitlines()
    assert printed[-1] == f"commissioned B1 of {ROUND}; act {ACT}"
    assert "moxi rounds claim (first)" in next(line for line in printed
                                               if line.startswith("you run "))


def test_a_commission_with_no_session_records_no_start_and_prints_no_act(
        project, monkeypatch, capsys):
    opened(project)
    monkeypatch.setattr(acts, "caller", lambda: acts.NO_SESSION)

    assert main(["commission", "--finished-line", "quiet", ROUND, "B1", "--builder", "coder", "--kind", "work"]) == 0

    [event] = of(project, "build.commissioned")
    assert "started_in" not in event
    assert "; act " not in capsys.readouterr().out


# -- the session and the agents gate -----------------------------------------------------

def agent(state, *, kind="subagent", final=False):
    return SimpleNamespace(state=state, kind=kind, final=final,
                           busy=final is not True and state in ("pending", "running",
                                                                "waiting"))


class FakeTurns:
    def __init__(self, found=None, raises=None):
        self.found, self.raises, self.asked = found, raises, []

    def find(self, *, pid):
        self.asked.append(pid)
        if self.raises is not None:
            raise self.raises
        return self.found


class FakeSession:
    def __init__(self, agents=None, raises=None, harness="opencode", session_id="ses_1"):
        self.harness, self.session_id = harness, session_id
        self._agents, self._raises, self.was_closed = agents, raises, False

    def agents(self):
        if self._raises is not None:
            raise self._raises
        return self._agents

    def close(self):
        self.was_closed = True


@pytest.mark.parametrize(("entries", "complete", "sole"), [
    ((), True, True),
    ((agent("running", kind="shell"), agent("done", final=True)), True, True),
    ((agent("running"),), True, False),
    ((agent("waiting", kind="teammate"),), True, False),
    ((agent("idle"),), False, False),
])
def test_the_gate_is_sole_only_when_a_complete_list_has_nothing_but_shells_busy(
        entries, complete, sole):
    assert acts.is_sole(SimpleNamespace(entries=entries, complete=complete)) is sole


def test_the_session_comes_from_turns_walk_up_from_this_process():
    found = FakeSession(SimpleNamespace(entries=(), complete=True))
    turns = FakeTurns(found)

    assert acts.caller(turns=turns) == acts.Caller("opencode", "ses_1", sole=True)
    assert turns.asked == [os.getpid()]
    assert found.was_closed


@pytest.mark.parametrize("turns", [None, FakeTurns(None), FakeTurns(raises=OSError("x")),
                                   FakeTurns(FakeSession(session_id=None))])
def test_no_session_turns_can_give_is_no_session_never_a_refusal(turns, monkeypatch):
    monkeypatch.setattr(acts, "_turns", lambda: None)

    assert acts.caller(turns=turns) == acts.NO_SESSION


def test_an_agents_list_that_can_t_be_read_is_not_sole():
    found = FakeSession(raises=RuntimeError("no answer"))

    assert acts.caller(turns=FakeTurns(found)) == acts.Caller("opencode", "ses_1",
                                                              sole=False)


def test_an_act_line_is_the_last_line_with_text_on_it():
    assert acts.ends_with_act(f"one\nclaimed B1 of r as builder; act {ACT}\n  \n", ACT)
    assert not acts.ends_with_act(f"claimed B1; act {ACT}\nwarning: later\n", ACT)
    assert not acts.ends_with_act("", ACT)


# -- show --------------------------------------------------------------------------------

OTHER = acts.Caller("claude", "5f0c7b2e-0000-4000-8000-00000000c1a2", sole=False)


def settle(round_dir, act: str, agent: str | None) -> None:
    log.append(log.round_log(round_dir), "act.agent", {"act": act, "agent": agent},
               by="rounds")


def test_show_lists_an_open_build_s_start_and_workers_with_no_act_id(built, capsys):
    round_dir, made = built
    claiming.claim(ROUND, "B1", by="coder", caller_=OTHER, act=ACT)
    claiming.claim(ROUND, "B1", by="coder", role="checker", caller_=OTHER, act="f" * 16)
    settle(round_dir, ACT, "a7a181e6307d81f55")
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    out = capsys.readouterr().out
    assert f"    started in: claude {SESSION}, agent not known, at " in out
    assert (f"    worker checker: claude {OTHER.session}, agent not known, claimed at "
            in out)
    assert (f"    worker builder: claude {OTHER.session}, agent a7a181e6307d81f55, "
            "claimed at " in out)
    assert ACT not in out and "f" * 16 not in out and made.act not in out

    assert main(["show", ROUND, "--json"]) == 0
    import json

    shown = json.loads(capsys.readouterr().out)
    [build] = shown["builds"]
    assert [(one["role"], one["agent"], one["known"], one["ended"])
            for one in build["workers"]] == [("checker", None, False, None),
                                             ("builder", "a7a181e6307d81f55", True, None)]
    assert build["started_in"]["session"] == SESSION
    output = json.dumps(shown)
    assert ACT not in output and "f" * 16 not in output and made.act not in output


def test_show_says_why_a_worker_s_record_ended_and_reads_another_round_s_move(
        built, git_repo, capsys):
    round_dir, _made = built
    claiming.claim(ROUND, "B1", by="coder", caller_=OTHER, act=ACT)
    settle(round_dir, ACT, "sub-1")
    second = "proj-a/b-round"
    second_dir = round_dir.parent / "b-round"
    opening.open_round(second, description="another round", by="planner", flow="fix")
    log.append(log.round_log(second_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work-b", "after": []},
               by="planner")
    commissioning.commission(second, "B1", builder="coder", by="planner",
                             caller_=IN_SESSION)
    claiming.claim(second, "B1", by="coder", caller_=OTHER, act="e" * 16)
    settle(second_dir, "e" * 16, "sub-1")
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    out = capsys.readouterr().out
    assert "    worker builder: " in out and "; ended: moved at " in out


# -- launch stamp and round's own step claims -------------------------------------------

def test_build_claim_records_launch_from_launcher_stamp_for_any_role(
        built, monkeypatch, capsys):
    round_dir, _made = built
    monkeypatch.setattr(acts, "caller", lambda: IN_SESSION)
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "req-build-1")

    assert main(["claim", ROUND, "B1", "--role", "builder"]) == 0
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "req-check-2")
    assert main(["claim", ROUND, "B1", "--role", "checker"]) == 0
    capsys.readouterr()

    claimed = of(round_dir, "build.claimed")
    assert [(one["role"], one.get("launch")) for one in claimed] == [
        ("builder", "req-build-1"), ("checker", "req-check-2")]

    assert main(["show", ROUND]) == 0
    out = capsys.readouterr().out
    assert ", launch req-build-1" in out and ", launch req-check-2" in out

    # Without the stamp, no launch field is recorded.
    monkeypatch.delenv("MOXI_LAUNCHER_REQUEST", raising=False)
    assert main(["claim", ROUND, "B1", "--role", "builder"]) == 0
    assert "launch" not in of(round_dir, "build.claimed")[-1]


def test_launch_id_is_none_when_launcher_is_absent(monkeypatch):
    from moxi import modules

    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "req-absent")
    monkeypatch.setattr(modules, "available", lambda name: False)
    assert acts.launch_id() is None


def test_step_claim_records_step_claimed_with_launch_settles_and_replaces_active(
        project, monkeypatch, capsys, settlers):
    import json

    from moxi import times
    from moxi_rounds import rendering, workers

    opened(project, flow="full")
    monkeypatch.setattr(acts, "caller", lambda: IN_SESSION)
    monkeypatch.setattr(acts, "new_act", lambda: ACT)
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "req-vd-1")

    # Default role from flow (`checker` for `verify-design`).
    assert main(["claim", ROUND, "--step", "verify-design", "--as", "checker-1"]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[-1] == f"claimed verify-design of {ROUND} as checker; act {ACT}"
    assert settlers[-1] == ("claim", ACT, IN_SESSION)

    [first] = of(project, "step.claimed")
    assert {key: first[key] for key in ("step", "role", "harness", "session", "act",
                                        "sole", "launch", "actor")} == {
        "step": "verify-design", "role": "checker", "harness": "claude",
        "session": SESSION, "act": ACT, "sole": True, "launch": "req-vd-1",
        "actor": "checker-1"}

    # Settle the first claim's agent.
    settle(project, ACT, "sub-vd-1")
    [active] = workers.step_claims(log.read(log.round_log(project)))
    assert active == {
        "step": "verify-design", "role": "checker", "harness": "claude",
        "session": SESSION, "agent": "sub-vd-1", "known": True,
        "at": first["at"], "launch": "req-vd-1"}

    # A second claim for the same step (e.g. a re-check) replaces the active claim
    # while keeping both claims in the round's log.
    act2 = "fedcba9876543210"
    monkeypatch.setattr(acts, "caller", lambda: OTHER)
    monkeypatch.setattr(acts, "new_act", lambda: act2)
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "req-vd-2")
    assert main(["claim", ROUND, "--step", "verify-design", "--role", "checker"]) == 0
    capsys.readouterr()

    assert len(of(project, "step.claimed")) == 2
    assert main(["show", ROUND, "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert len(shown["step_claims"]) == 1
    assert shown["step_claims"][0]["session"] == OTHER.session
    assert shown["step_claims"][0]["launch"] == "req-vd-2"
    assert ACT not in json.dumps(shown) and act2 not in json.dumps(shown)

    assert main(["show", ROUND]) == 0
    text = capsys.readouterr().out
    assert "step claim verify-design (checker):" in text
    assert ", launch req-vd-2" in text
    [second] = of(project, "step.claimed")[1:]
    assert f"claimed at {times.moment(second['at'])}, launch req-vd-2" in text
    assert second["at"] not in text
    note = (project / rendering.NOTE_FILE).read_text(encoding="utf-8")
    assert "- step claim verify-design (checker):" in note
    assert f"claimed at {second['at']}, launch req-vd-2" in note
    assert ", launch req-vd-2" in note


def test_step_claim_refuses_stage_steps_unknown_steps_wrong_role_and_stage_arg(
        project, capsys):
    opened(project, flow="full")
    before = of(project, "step.claimed")

    with pytest.raises(Refused, match="stage's step"):
        claiming.claim_step(ROUND, "build", by="coder", caller_=IN_SESSION)
    with pytest.raises(Refused, match="not a step"):
        claiming.claim_step(ROUND, "bogus-step", by="coder", caller_=IN_SESSION)
    with pytest.raises(Refused, match="gives verify-design to 'checker'"):
        claiming.claim_step(ROUND, "verify-design", by="coder", role="lead",
                            caller_=IN_SESSION)

    # CLI refuses --step combined with a stage positional or without a round.
    assert main(["claim", ROUND, "B1", "--step", "verify-design"]) == 2
    assert main(["claim", "--step", "verify-design"]) == 2
    assert of(project, "step.claimed") == before


def test_step_claim_is_settled_by_settler_like_a_build_claim(project, monkeypatch):
    from moxi_rounds import settler

    opened(project, flow="full")
    claimed = claiming.claim_step(ROUND, "design", by="lead-a", caller_=IN_SESSION,
                                  act=ACT, launch="req-d-1")
    source = SimpleNamespace(harness="claude", session_id=SESSION)
    records = [
        SimpleNamespace(kind="tool_call", call_id="c1", agent_id=None,
                        input={"command": f"moxi rounds claim {ROUND} --step design"}),
        SimpleNamespace(kind="tool_result", call_id="c1", output=f"{claimed.line}\n"),
    ]
    fake_api = SimpleNamespace(
        find=lambda h, s: SimpleNamespace(hits=[SimpleNamespace(source=source)]),
        subagents=lambda src: SimpleNamespace(state="none", unreadable_parts=(),
                                              entries=()),
        records_since=lambda src, cur, kinds=(): SimpleNamespace(
            reset=False, cursor="end", records=records if cur is None else ()),
    )

    settled = settler.settle(
        {"name": ROUND, "stage": None, "build": None, "step": "design", "act": ACT,
         "verb": "claim", "harness": "claude", "session": SESSION, "sole": True,
         "deadline_s": 100.0},
        api=fake_api, clock=lambda: 0.0, sleep=lambda _s: None)

    assert settled == settler.Settled(None)
    assert of(project, "act.agent")[-1]["act"] == ACT
    assert of(project, "act.agent")[-1]["agent"] is None


def test_step_claim_records_with_no_session_and_refuses_dropped_round(
        project, monkeypatch, capsys):
    opened(project, flow="full")
    monkeypatch.setattr(acts, "caller", lambda: acts.NO_SESSION)
    monkeypatch.delenv("MOXI_LAUNCHER_REQUEST", raising=False)

    assert main(["claim", ROUND, "--step", "retro"]) == 0
    out = capsys.readouterr().out
    assert "so the step will show no session for this claim" in out
    [claimed] = of(project, "step.claimed")
    assert claimed["step"] == "retro" and claimed["role"] == "worker"
    assert claimed["session"] is None and "launch" not in claimed

    dropping.drop(ROUND, by="lead", record="comms:42", run_by="planner")
    with pytest.raises(Refused, match="was dropped"):
        claiming.claim_step(ROUND, "design", by="planner", caller_=IN_SESSION)


def test_step_claim_is_settled_to_a_subagent_by_settler(project):
    from moxi_rounds import settler

    opened(project, flow="full")
    claimed = claiming.claim_step(ROUND, "verify-design", by="checker-1",
                                  caller_=acts.Caller("claude", SESSION, sole=False),
                                  act=ACT, launch="req-vd-sub")
    own_src = SimpleNamespace(harness="claude", session_id=SESSION)
    sub_src = SimpleNamespace(harness="claude", session_id=SESSION, agent="sub-99")
    sub_records = [
        SimpleNamespace(kind="tool_call", call_id="c1", agent_id="sub-99",
                        input={"command": f"moxi rounds claim {ROUND} --step verify-design"}),
        SimpleNamespace(kind="tool_result", call_id="c1", output=f"{claimed.line}\n"),
    ]
    fake_api = SimpleNamespace(
        find=lambda h, s: SimpleNamespace(hits=[SimpleNamespace(source=own_src)]),
        subagents=lambda src: SimpleNamespace(
            state="listed", unreadable_parts=(),
            entries=[SimpleNamespace(agent_id="sub-99", source=sub_src)]),
        records_since=lambda src, cur, kinds=(): SimpleNamespace(
            reset=False, cursor="end",
            records=sub_records if src is sub_src and cur is None else ()),
    )

    settled = settler.settle(
        {"name": ROUND, "stage": None, "build": None, "step": "verify-design", "act": ACT,
         "verb": "claim", "harness": "claude", "session": SESSION, "sole": False,
         "deadline_s": 100.0},
        api=fake_api, clock=lambda: 0.0, sleep=lambda _s: None)

    assert settled == settler.Settled("sub-99")
    assert of(project, "act.agent")[-1]["agent"] == "sub-99"


# -- a claim for a builder elsewhere -----------------------------------------------------

def _unasked(*_args, **_kwargs):
    raise AssertionError("a claim with no session asks for no session or launch id")


def test_a_claim_with_no_session_records_none_of_the_session_and_starts_no_settler(
        built, monkeypatch, capsys, settlers):
    round_dir, made = built
    monkeypatch.setattr(acts, "caller", _unasked)
    monkeypatch.setattr(acts, "launch_id", _unasked)
    monkeypatch.setattr(acts, "new_act", lambda: ACT)
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "req-build-1")

    assert main(["claim", ROUND, "B1", "--no-session", "--as", "starter"]) == 0

    [claimed] = of(round_dir, "build.claimed")
    assert {key: claimed[key] for key in ("stage", "build", "role", "harness", "session",
                                          "act", "sole", "actor")} == {
        "stage": "B1", "build": made.build, "role": "builder", "harness": None,
        "session": None, "act": ACT, "sole": False, "actor": "starter"}
    assert "launch" not in claimed
    assert capsys.readouterr().out == (
        f"claimed B1 of {ROUND} as builder, with no session; act {ACT}\n")
    # Only the commission's settler.
    assert [one[0] for one in settlers] == ["commission"]


def test_a_claim_with_no_session_takes_the_build_step_s_role_of_the_flow(project, capsys):
    opened(project, steps=[{"step": "build", "by": "maker"},
                           {"step": "finish", "by": "maker"}])
    commissioning.commission(ROUND, "B1", builder="coder", by="planner",
                             caller_=acts.NO_SESSION)
    capsys.readouterr()

    assert main(["claim", ROUND, "B1", "--no-session"]) == 0
    assert main(["claim", ROUND, "B1", "--no-session", "--role", "maker"]) == 0

    assert [one["role"] for one in of(project, "build.claimed")] == ["maker", "maker"]
    assert capsys.readouterr().out.splitlines()[0].startswith(
        f"claimed B1 of {ROUND} as maker, with no session; act ")


def test_a_claim_with_no_session_in_the_build_s_worktree_names_its_round_and_stage(
        built, monkeypatch, capsys):
    round_dir, made = built
    monkeypatch.chdir(made.worktree)

    assert main(["claim", "--no-session"]) == 0

    [claimed] = of(round_dir, "build.claimed")
    assert (claimed["stage"], claimed["build"], claimed["session"]) == (
        "B1", made.build, None)


def test_a_claim_with_no_session_and_a_step_is_refused_as_usage(built, capsys):
    round_dir, _made = built

    assert main(["claim", ROUND, "--step", "retro", "--no-session"]) == 2

    err = capsys.readouterr().err
    assert "--no-session claims a build for its builder, not a round's own step" in err
    assert not of(round_dir, "build.claimed") and not of(round_dir, "step.claimed")


def test_a_claim_with_no_session_in_another_role_is_refused_naming_the_builder_s(
        built, capsys):
    round_dir, _made = built

    assert main(["claim", ROUND, "B1", "--no-session", "--role", "checker"]) == 3

    err = capsys.readouterr().err
    assert ("a claim with no session is the builder's, and "
            f"{ROUND}'s flow gives its build step to 'builder', not 'checker'") in err
    assert f"moxi rounds claim {ROUND} B1 --no-session --role builder" in err
    assert not of(round_dir, "build.claimed")


def test_a_claim_with_no_session_of_a_stage_with_no_open_build_is_refused(project):
    opened(project)

    with pytest.raises(Refused) as caught:
        claiming.claim(ROUND, "B1", by="starter", no_session=True)

    [unmet] = caught.value.unmet
    assert unmet.reason == f"B1 of {ROUND} has no open build to claim"
    assert not of(project, "build.claimed")


def test_a_build_claimed_with_no_session_gets_a_start_its_builder_s_claim_keeps(
        built, monkeypatch):
    from moxi_rounds import state, usual_time, workers

    round_dir, made = built
    claiming.claim(ROUND, "B1", by="starter", no_session=True,
                   at="2026-11-27T10:01:00Z")
    monkeypatch.setattr(acts, "caller", lambda: IN_SESSION)
    claiming.claim(ROUND, "B1", by="coder", at="2026-11-27T10:20:00Z")

    folded = state.fold(log.read(log.round_log(round_dir)))
    [span] = usual_time.spans(folded)
    assert (span.started_at, span.handed_over_at) == ("2026-11-27T10:01:00Z", None)
    started, later = workers.read({ROUND: folded.history}).of(ROUND, made.build)[::-1]
    assert (started["session"], started["ended"]) == (
        None, {"why": workers.SUPERSEDED, "at": "2026-11-27T10:20:00Z"})
    assert later["ended"] is None


def test_a_claim_with_no_session_is_never_moved_or_yielded(built, capsys):
    from moxi_rounds import state, workers

    round_dir, made = built
    # Another agent's builder record is open: a claim of the build's starter would
    # yield to it, but this one is no known agent's.
    claiming.claim(ROUND, "B1", by="coder", caller_=OTHER, act=ACT)
    settle(round_dir, ACT, "sub-1")
    claiming.claim(ROUND, "B1", by="planner", no_session=True)
    # Its starter claims a build of another round, and the build it started.
    second = "proj-a/b-round"
    second_dir = round_dir.parent / "b-round"
    opening.open_round(second, description="another round", by="planner", flow="fix")
    log.append(log.round_log(second_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work-b", "after": []},
               by="planner")
    commissioning.commission(second, "B1", builder="coder", by="planner",
                             caller_=IN_SESSION)
    claiming.claim(second, "B1", by="planner", caller_=IN_SESSION, act="e" * 16)
    settle(second_dir, "e" * 16, None)
    claiming.claim(ROUND, "B1", by="planner", role="checker", caller_=IN_SESSION,
                   act="d" * 16)
    settle(round_dir, "d" * 16, None)
    capsys.readouterr()

    known = workers.read({
        ROUND: state.fold(log.read(log.round_log(round_dir))).history,
        second: state.fold(log.read(log.round_log(second_dir))).history})
    builders = [one for one in known.of(ROUND, made.build) if one["role"] == "builder"]
    assert [(one["session"], one["known"], (one["ended"] or {}).get("why"))
            for one in builders] == [(None, False, None),
                                     (OTHER.session, True, workers.SUPERSEDED)]

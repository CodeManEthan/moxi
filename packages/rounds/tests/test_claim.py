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
def test_the_shipped_flows_give_a_builder_and_a_checker(flow):
    from moxi_rounds import flows

    assert claiming.roles(flows.BUILT_IN[flow]) == ("builder", "checker")


def test_a_flow_of_the_user_s_own_gives_each_role_its_own_steps_name():
    entries = [{"step": "design", "by": "lead"},
               {"step": "build", "by": "maker"},
               {"step": "audit", "does": "report", "by": "auditor"},
               {"step": "verify-build", "by": "checker"},
               {"step": "finish", "by": "maker"},
               {"step": "retro", "by": "worker"}]

    # The check is rounds' own builder's; the round's own steps give no role.
    assert claiming.roles(entries) == ("maker", "builder", "auditor", "checker")


def test_a_claim_s_roles_use_the_same_override_as_the_board():
    entries = [{"step": "build", "by": "maker"},
               {"step": "check", "by": "tester"},
               {"step": "finish", "by": "maker"}]

    assert claiming.roles(entries) == ("maker", "builder")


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
    assert "its roles are builder, checker" in unmet.reason
    assert unmet.fix == f"moxi rounds claim {ROUND} B1 --role ROLE, ROLE one of builder, checker"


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

    assert main(["commission", ROUND, "B1", "--builder", "coder", "--as", "planner"]) == 0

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

    assert main(["commission", ROUND, "B1", "--builder", "coder"]) == 0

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

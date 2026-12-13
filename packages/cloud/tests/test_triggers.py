"""The trigger gate's judge on its own: the body reader, the declaration, the brief's hash,
the allow list and each reason the judge refuses for, with a stand-in stage reader."""

from __future__ import annotations

import hashlib

import pytest

from moxi_cloud import triggers
from moxi_cloud.triggers import Facts

LINE = "round acme/gate   stage B2   flow full"
ENV = "env_0123"
LOADOUT = "acme/loadout"
MEMORY = "acme/api-memory"


def body(brief=None, urls=None, env=ENV, **top):
    """A trigger body: the brief as one event, the sources, the environment."""
    ccr = {}
    if env is not None:
        ccr["environment_id"] = env
    if brief is not None:
        ccr["events"] = [{"data": {"uuid": "u-1", "session_id": "", "type": "user",
                                   "parent_tool_use_id": None,
                                   "message": {"content": brief, "role": "user"}}}]
    if urls is not None:
        ccr["session_context"] = {
            "model": "a-model", "allowed_tools": ["Bash", "Read"],
            "sources": [{"git_repository": {"url": url}} for url in urls]}
    return {"name": "a task", **top, "job_config": {"ccr": ccr}}


def gh(repo):
    return f"https://github.com/{repo}"


class Stages:
    """A stand-in for rounds' stage_build: one answer per `(round, stage)`."""

    def __init__(self, **answers):
        self.answers = answers
        self.read = []

    def __call__(self, round_name, stage):
        self.read.append((round_name, stage))
        found = self.answers.get(stage)
        if isinstance(found, Exception):
            raise found
        return found or {"state": "no such stage", "why": None, "repo": None,
                         "origin": None, "origin_why": "the stage names no repo",
                         "lead": "gate-lead"}


def open_stage(state="empty", origin="git@github.com:acme/api.git"):
    return {"state": state, "why": "why it is so", "repo": "api", "origin": origin,
            "origin_why": None, "lead": "gate-lead"}


def facts(stages=None, *, round_on=True, setup_on=True, **more):
    found = dict(round_on=round_on, setup_on=setup_on,
                 data_repos=frozenset({LOADOUT, MEMORY}), loadout_repos=(LOADOUT,),
                 environments=(ENV,), read_stage=stages or Stages(B2=open_stage()))
    found.update(more)
    return Facts(**found)


# -- the body, the brief and the declaration -----------------------------------------

def test_the_body_reader_reads_brief_sources_and_env():
    read = triggers.read_body(body("do it", [gh("acme/api"), gh(LOADOUT)]))
    assert (read.brief, read.urls, read.environment) == (
        "do it", (gh("acme/api"), gh(LOADOUT)), ENV)
    assert read.keys == {"name", "job_config"}
    assert read.session_keys == {"model", "allowed_tools", "sources"}
    assert (read.unknown, read.problems) == ((), ())


def test_the_body_reader_names_keys_it_doesn_t_know_at_each_level():
    found = body("x", [gh("acme/api")], persist=True)
    found["job_config"]["other"] = 1
    found["job_config"]["ccr"]["repos"] = []
    assert triggers.read_body(found).unknown == (
        "persist", "job_config.other", "job_config.ccr.repos")


def test_the_brief_s_text_joins_events_and_text_blocks_with_newlines_as_lf():
    events = [{"data": {"message": {"content": "one\r\ntwo"}}},
              {"data": {"message": {"content": [
                  {"type": "text", "text": "three"}, {"type": "image"},
                  {"type": "text", "text": "four\rfive"}]}}}]
    text = triggers.brief_text(events)
    assert text == "one\ntwo\nthree\nfour\nfive"
    assert triggers.brief_hash(text) == hashlib.sha256(text.encode()).hexdigest()
    assert triggers.brief_text([{"data": {}}]) is None
    assert triggers.brief_text("text") is None


def test_the_declaration_reads_the_commission_line_and_not_a_build():
    said = triggers.declaration(f"# Brief\n\n  {LINE}  \nworktree /x\nmore text")
    assert [(c.round, c.stage, c.flow) for c in said.commissions] == [
        ("acme/gate", "B2", "full")]
    assert said.line == LINE
    other = triggers.declaration("Not a build: a weekly report\nround trip stage ok")
    assert other.not_builds == ("a weekly report",)
    assert other.unparsed == ("round trip stage ok",)
    assert triggers.declaration("round of golf\nnothing").line is None


# -- the allow list ------------------------------------------------------------------

@pytest.mark.parametrize("action, sent", [
    ("list", None), ("get", None), ("list_runs", None), ("get_run_log", None),
    ("create_webhook_trigger", {"event": "push"}), ("run", None), ("run", {}),
    ("update", {"enabled": False}), ("update", {"clear_mcp_connections": True}),
    ("update", {"name": "n", "cron_expression": "0 9 * * *", "run_once_at": "t",
                "mcp_connections": []}),
])
def test_the_allow_list_passes_reads_fires_and_field_only_updates(action, sent):
    assert triggers.passes(action, sent)
    assert triggers.judge_call(action, sent, facts()).kind == triggers.PASSED


def test_an_unknown_action_is_refused():
    found = triggers.judge_call("delete", None, facts())
    assert found.refused
    assert "doesn't know the RemoteTrigger action 'delete'" in found.text()
    assert found.text().startswith("refused (cloud.triggers): ")


def test_an_unknown_body_key_is_refused():
    found = triggers.judge_call("update", {"enabled": True, "owner": "x"}, facts())
    assert found.refused and "body key owner" in found.text()


@pytest.mark.parametrize("sent, sets", [
    (body("Not a build: a report", None, env=None), "brief without its sources"),
    (body(None, [gh("acme/api")], env=None), "session without its brief"),
    ({"job_config": {"ccr": {"session_context": {"model": "m"}}}},
     "session without its brief"),
])
def test_an_update_or_run_that_sets_brief_or_sources_must_carry_both(sent, sets):
    for action in ("update", "run"):
        found = triggers.judge_call(action, sent, facts())
        assert found.refused
        assert sets in found.text() and "together" in found.text()
        assert "job_config.ccr.environment_id" in found.text()


# -- the round half ------------------------------------------------------------------

def test_fleet_helpers_recipe_is_admitted_call_by_call():
    stages = Stages(B2=open_stage("empty"))
    created = body(f"{LINE}\nworktree /far/away\n\nBuild the thing.",
                   [gh("acme/api"), gh(LOADOUT)], run_once_at="2026-12-08T22:00:00Z")
    found = triggers.judge_call("create", created, facts(stages))
    assert found.kind == triggers.ADMITTED, found.reasons
    admission = found.admission
    assert (admission.round, admission.stage, admission.state, admission.github,
            admission.lead, admission.repo) == ("acme/gate", "B2", "empty", "acme/api",
                                                "gate-lead", "api")
    assert admission.repos == ("acme/api", LOADOUT)
    assert admission.brief_hash == triggers.brief_hash(
        triggers.read_body(created).brief)
    assert stages.read == [("acme/gate", "B2")]
    for action, sent in (("update", {"clear_mcp_connections": True}), ("run", None),
                         ("update", {"enabled": False})):
        assert triggers.judge_call(action, sent, facts(stages)).kind == triggers.PASSED
    assert stages.read == [("acme/gate", "B2")]


def test_a_building_stage_is_admitted_and_an_update_with_both_is_judged_whole():
    stages = Stages(B2=open_stage("building"))
    sent = body(LINE, [gh("acme/api"), gh(LOADOUT)])
    assert triggers.judge_call("update", sent, facts(stages)).kind == triggers.ADMITTED


def test_a_build_with_no_line_is_refused_with_the_fix():
    found = triggers.judge_call("create", body("Fix the bug.", [gh("acme/api"),
                                                                gh(LOADOUT)]), facts())
    assert found.refused
    text = found.text()
    assert "attaches acme/api and its brief names no commissioned build" in text
    assert f"`{triggers.COMMISSION_FORM}`" in text
    assert "Not a build: <what it does>" in text
    assert found.brief_hash == triggers.brief_hash("Fix the bug.")


def test_a_not_a_build_line_passes_a_task_with_a_repo():
    found = triggers.judge_call("create", body("Not a build: read the logs",
                                               [gh("acme/api"), gh(LOADOUT)]), facts())
    assert found.kind == triggers.NO_BUILD
    assert found.declared == "Not a build: read the logs"


def test_a_memory_repo_source_is_not_a_build_repo():
    sent = body("Summarize the sessions.", [gh(MEMORY), gh(LOADOUT)])
    assert triggers.judge_call("create", sent, facts()).kind == triggers.NO_BUILD


@pytest.mark.parametrize("brief, says", [
    (f"{LINE}\nNot a build: a report", "both a commission line and"),
    (f"{LINE}\nround acme/gate   stage B3   flow full", "2 commission lines"),
    ("round acme/gate   stage two   flow full", "doesn't parse"),
    ("Not a build:", "says nothing"),
])
def test_a_brief_that_declares_wrongly_is_refused(brief, says):
    found = triggers.judge_call("create", body(brief, [gh("acme/api"), gh(LOADOUT)]),
                                facts())
    assert found.refused and says in found.text()


@pytest.mark.parametrize("state", ["finished", "dropped", "not commissioned",
                                   "no such stage", "gone", "merged", "unclear"])
def test_a_stage_with_no_open_build_is_refused_naming_its_state(state):
    stages = Stages(B2=open_stage(state))
    found = triggers.judge_call("create", body(LINE, [gh("acme/api"), gh(LOADOUT)]),
                                facts(stages))
    assert found.refused and f"acme/gate B2 is {state}" in found.text()


def test_a_task_attaching_another_repo_than_the_stage_s_is_refused():
    found = triggers.judge_call("create", body(LINE, [gh("acme/web"), gh(LOADOUT)]),
                                facts())
    assert found.refused
    assert "builds in acme/api, and this task attaches acme/web" in found.text()
    both = triggers.judge_call("create", body(LINE, [gh("acme/api"), gh("acme/web"),
                                                     gh(LOADOUT)]), facts())
    assert both.refused


def test_the_repo_match_ignores_case_and_the_git_suffix():
    found = triggers.judge_call("create", body(LINE, ["https://github.com/ACME/Api.git",
                                                      gh(LOADOUT)]), facts())
    assert found.kind == triggers.ADMITTED


def test_a_stage_whose_origin_is_no_github_repo_is_refused():
    stages = Stages(B2=open_stage(origin="alias-host:acme/api.git"))
    found = triggers.judge_call("create", body(LINE, [gh("acme/api"), gh(LOADOUT)]),
                                facts(stages))
    assert found.refused and "names no GitHub repo" in found.text()


def test_a_stage_read_that_fails_is_refused_with_its_reason():
    error = RuntimeError("boom")
    error.reason = "the round acme/gate was never opened"
    found = triggers.judge_call("create", body(LINE, [gh("acme/api"), gh(LOADOUT)]),
                                facts(Stages(B2=error)))
    assert found.refused and "never opened" in found.text()


def test_with_rounds_absent_builds_are_refused_and_non_builds_pass():
    absent = facts(read_stage=None, rounds_why="rounds is not installed")
    build = triggers.judge_call("create", body(LINE, [gh("acme/api"), gh(LOADOUT)]),
                                absent)
    assert build.refused and "rounds is not installed" in build.text()
    assert "triggers_guard.round false" in build.text()
    other = triggers.judge_call("create", body("Not a build: a report",
                                               [gh("acme/api"), gh(LOADOUT)]), absent)
    assert other.kind == triggers.NO_BUILD
    assert triggers.judge_call("create", body("x", [gh(LOADOUT)]),
                               absent).kind == triggers.NO_BUILD


def test_with_the_round_half_off_a_build_with_no_line_passes():
    found = triggers.judge_call("create", body("Fix it.", [gh("acme/api"), gh(LOADOUT)]),
                                facts(round_on=False))
    assert not found.refused


def test_a_start_is_judged_on_the_round_half_alone():
    assert triggers.judge_start("Fix it.", ["acme/api"], facts()).refused
    assert triggers.judge_start(LINE, ["acme/api"], facts()).kind == triggers.ADMITTED
    assert triggers.judge_start("Fix it.", ["acme/api"],
                                facts(round_on=False)).kind == triggers.PASSED


# -- the setup half ------------------------------------------------------------------

def test_the_setup_half_refuses_an_unnamed_env_and_names_the_one_to_use():
    found = triggers.judge_call("create", body("Not a build: x", [gh(LOADOUT)],
                                               env="env_other"), facts())
    assert found.refused
    assert "environment is env_other" in found.text() and ENV in found.text()
    unset = triggers.judge_call("create", body("Not a build: x", [gh(LOADOUT)],
                                               env=None), facts())
    assert unset.refused and "is not set" in unset.text()


def test_the_setup_half_refuses_sources_without_the_loadout_repo_naming_the_entry():
    found = triggers.judge_call("create", body("Not a build: x", [gh("acme/api")]),
                                facts())
    assert found.refused
    assert '{"git_repository": {"url": "https://github.com/acme/loadout"}}' in found.text()


def test_the_setup_half_judges_an_env_only_update_on_its_env():
    good = body(None, None, env=ENV)
    assert triggers.judge_call("update", good, facts()).kind == triggers.PASSED
    bad = body(None, None, env="env_x")
    assert triggers.judge_call("update", bad, facts()).refused
    assert triggers.judge_call("run", bad, facts()).refused


def test_the_setup_half_alone_lets_a_brief_only_update_pass():
    setup_only = facts(round_on=False)
    for action in ("update", "run"):
        found = triggers.judge_call(action, body("Fix it.", None, env=None), setup_only)
        assert not found.refused, found.text()
    sources_only = body(None, [gh("acme/api")], env=None)
    found = triggers.judge_call("update", sources_only, setup_only)
    assert found.refused
    assert "lack the loadout repo" in found.text() and "together" not in found.text()


def test_each_setup_check_is_off_while_its_setting_is_empty():
    off = facts(environments=(), loadout_repos=())
    sent = body("Not a build: x", [gh("acme/api")], env="env_any")
    assert not triggers.judge_call("create", sent, off).refused


def test_the_setup_half_off_lets_a_trigger_without_loadout_pass():
    sent = body("Not a build: x", [gh("acme/api")], env="env_any")
    assert not triggers.judge_call("create", sent, facts(setup_on=False)).refused


def test_both_halves_give_their_reasons_together():
    found = triggers.judge_call("create", body("Fix it.", [gh("acme/api")]), facts())
    assert len(found.reasons) == 2

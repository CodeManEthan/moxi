"""A launch's lead (`lead.find`): found from comms' proof or the queue, never claimed;
recorded with the launch and kept over a resume and a relaunch; a fork's its own; none
from the page or another machine; for steering only, so no director's right or notice."""

from __future__ import annotations

import json
import os
import re
from inspect import Parameter, signature
from pathlib import Path
from types import SimpleNamespace

import pytest

import launcher_fake_turns as fake_turns
import launcher_starts as starts
from launcher_fake_harness import Harness
from moxi import modules as moxi_modules
from moxi_launcher import api, fork, keepwarm, lead, notices, presets, relaunch, store, watch
from moxi_launcher.api import LaunchRequest, ReplayRequest

from test_steered_by import _parsed

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
#: comms' wrappers that take the steering flags, as this repository's comms lists them.
EVERY = frozenset({"acp", "claude", "codex", "opencode", "pi", "terminal"})
NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def no_exec(monkeypatch):
    """The terminal's start stood in for: records what it was handed."""
    seen = []
    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: seen.append(argv))
    here = os.getcwd()
    yield seen
    os.chdir(here)


class Comms:
    """comms' API as installed, but its claim holder proves `proven` (the agent in whose
    session the asking process runs) or raises, its identity check calls every name free,
    and its wrappers that take the steering flags are `wrappers`. `asked` holds the
    environment of each proof asked for."""

    def __init__(self, real, *, proven=None, raises=False, wrappers=EVERY):
        self._real = real
        self.proven, self.raises = proven, raises
        self.asked: list[dict] = []
        self.STEERED_BY_WRAPPERS = wrappers

    def caller_identity(self, env=None):
        self.asked.append(dict(env or {}))
        if self.raises:
            raise RuntimeError("the claim holder went away")
        return self.proven

    def identity_state(self, name, scope=None):
        return SimpleNamespace(qualified=name, state="free", holder=None, module=None,
                               reason=None)

    def __getattr__(self, name):
        return getattr(self._real, name)


@pytest.fixture
def comms(monkeypatch):
    """comms stood in for as `Comms` wherever the launcher reads its API; comms itself
    must be installed, since a launch with a comms name composes its wrapper."""
    if not moxi_modules.available("comms"):
        pytest.skip("comms is not installed")
    fake = Comms(presets.comms_api())
    monkeypatch.setattr(presets, "comms_api", lambda: fake)
    monkeypatch.setattr(api, "_comms_api", lambda: fake)
    return fake


def row(rid: str) -> store.LaunchRow:
    conn = store.connect(create=False)
    try:
        found = store.get(conn, rid)
    finally:
        conn.close()
    assert found is not None
    return found


def argv(rid: str) -> list[str]:
    return json.loads(row(rid).argv_json)


def after_name(words) -> list[str]:
    words = list(words)
    return words[words.index("--name") + 2:]


def launch(work: Path, rid: str, *, env=None, session_id=None, **given) -> api.LaunchResult:
    typed = {"identity": "builder", "scope": "acme", "brief": "Start the build.",
             **given.pop("typed", {})}
    request = LaunchRequest(typed=typed, cwd=str(work), request_id=rid,
                            session_id=session_id, actor="ann", **given)
    return api.launch(request, env=env)


def asking(**more) -> dict[str, str]:
    """The environment of a process that asks, the test's own with `more` over it."""
    return {**os.environ, **more}


# -- a launch typed in a shell ------------------------------------------------------------


def test_launch_request_keeps_its_positional_fields():
    parameters = signature(LaunchRequest).parameters
    assert tuple(name for name, param in parameters.items()
                 if param.kind == Parameter.POSITIONAL_OR_KEYWORD) == (
        "seat", "project_preset", "typed", "extra", "tail", "off_posture", "from_page",
        "from_cli", "cwd", "request_id", "session_id", "actor", "left_out", "filled",
        "stamps", "declaration", "declaration_nameless_ok", "sequence_identity",
        "children", "wall_clock_s", "reuse", "append_flags", "stable_prefix",
        "context_handoff", "handoff_by_path", "queue_stop", "queue_job", "scratch_job",
        "queued", "child", "remote", "round_step", "rotation_account", "selected_account",
        "account_choice", "account_caller_env", "queue_dirs", "queue_dirs_line",
        "extra_source",
    )
    assert parameters["notify"].kind == Parameter.KEYWORD_ONLY


@pytest.mark.parametrize("who", ["boss@acme", "-boss@acme"], ids=["letter", "hyphen"])
def test_a_launch_typed_in_an_agents_session_names_that_agent_with_its_scope(
        work, harness, no_exec, comms, who):
    comms.proven = who
    env = asking(MARK="the asker's own")
    launch(work, "r1", env=env, typed={"steered_by": "director"})
    assert _parsed("claude", argv("r1")).lead == who
    words = after_name(argv("r1"))
    assert words[:5] == ["--scope", "acme", "--steered-by", "director", f"--lead={who}"]
    assert row("r1").values[lead.LEAD] == who
    # Asked once, with the asking process's environment as it was.
    assert len(comms.asked) == 1 and comms.asked[0]["MARK"] == "the asker's own"


def test_a_launch_in_a_persons_terminal_has_no_lead(work, harness, no_exec, comms):
    launch(work, "r1")
    assert after_name(argv("r1"))[2] == "--lead="
    assert "--steered-by" not in argv("r1")
    assert lead.LEAD not in row("r1").values


def test_an_env_that_only_claims_a_name_proves_none(work, harness, no_exec):
    # comms' own proof, as installed: no claim holder answers for a name in a variable.
    real = presets.comms_api()
    if real is None:
        pytest.skip("comms is not installed")
    env = asking(MOXI_COMMS_NAME="boss", MOXI_COMMS_SCOPE="acme",
                 MOXI_COMMS_LEAD="boss@acme", MOXI_COMMS_DIRECTORS="boss@acme")
    env.pop("MOXI_COMMS_CLAIM_SOCKET", None)
    assert lead.proven(real, env) is None
    resolved = SimpleNamespace(identity="builder", scope="acme", values={})
    assert lead.find(LaunchRequest(), resolved, env=env, comms=real) is None
    assert lead.find(LaunchRequest(actor="boss"), resolved, env=env, comms=real) is None


def test_a_proof_that_raises_gives_none_and_the_launch_goes_on(work, harness, no_exec,
                                                             comms):
    comms.raises = True
    result = launch(work, "r1", typed={"steered_by": "anyone"})
    assert result.exit_code == 0 and len(comms.asked) == 1
    assert after_name(argv("r1"))[2:5] == ["--steered-by", "anyone", "--lead="]


def test_a_comms_without_the_proof_gives_none():
    resolved = SimpleNamespace(identity="builder", scope=None, values={})
    assert lead.find(LaunchRequest(), resolved, env={}, comms=SimpleNamespace()) is None
    assert lead.find(LaunchRequest(), resolved, env={}, comms=None) is None
    odd = SimpleNamespace(caller_identity=lambda env: 7)
    assert lead.find(LaunchRequest(), resolved, env={}, comms=odd) is None


def test_a_launch_with_no_comms_name_asks_nothing(work, harness, no_exec, comms):
    comms.proven = "boss@acme"
    api.launch(LaunchRequest(typed={"brief": "b", "steered_by": "nobody"}, cwd=str(work),
                             request_id="r1", actor="ann"))
    assert comms.asked == [] and lead.LEAD not in row("r1").values
    assert "comms" not in argv("r1")


# -- a declared director, and a machine-wide one ---------------------------------------------


def test_a_declared_director_gives_no_lead_asks_nothing_and_records_nothing(
        work, harness, no_exec, comms):
    comms.proven = "boss@acme"
    launch(work, "r1", typed={"director": ["chief"], "steered_by": "director"})
    words = after_name(argv("r1"))
    assert words[2:6] == ["--director", "chief", "--steered-by", "director"]
    assert not any(word.partition("=")[0] == "--lead" for word in words)
    assert comms.asked == [] and lead.LEAD not in row("r1").values


@pytest.mark.parametrize("takes", [True, False])
def test_a_machine_wide_director_alone_leaves_the_lead_there(work, harness, no_exec, comms,
                                                            monkeypatch, takes):
    monkeypatch.setattr(comms, "policy_directors", lambda: ("ops",), raising=False)
    comms.proven = "boss@acme"
    launch(work, "r1", typed={"takes_policy_directors": takes})
    assert "--lead=boss@acme" in argv("r1") and row("r1").values[lead.LEAD] == "boss@acme"


# -- a queued run ---------------------------------------------------------------------------


QUEUED = SimpleNamespace(identity="builder", scope="acme", values={})


@pytest.mark.parametrize("notify, want", [
    ("site-lead", "site-lead"), ("  ops@acme ", "ops@acme"), (None, None), ("", None),
    ("builder@acme", None), ("not a name!", None)],
    ids=["notified", "stripped", "none", "empty", "its-own", "no-comms-name"])
def test_a_queued_run_is_led_by_the_name_its_job_notifies(notify, want):
    proven = []
    stand_in = SimpleNamespace(
        caller_identity=lambda env: proven.append(env) or "agent@acme",
        split_tag=lambda name: tuple(name.partition("@")[::2]) if "@" in name
        else (name, None),
        qualify=lambda bare, scope: f"{bare}@{scope}", GLOBAL="global", NAME_RE=NAME_RE)
    request = LaunchRequest(queued=True, notify=notify)
    assert lead.find(request, QUEUED, env={"ANY": "1"}, comms=stand_in) == want
    # The process that runs the queue, an agent's session or not, is never asked.
    assert proven == []


def test_the_queue_and_the_watch_judge_a_notified_name_alike(work, harness, no_exec, comms):
    launch(work, "r1")
    said: list[str] = []
    settings = {"relaunch.fallback": ""}
    job = SimpleNamespace(notify="site-lead", job_id="j1")
    assert watch.safety_recipients(row("r1"), job, comms, settings, said.append) == (
        "site-lead",)
    assert lead.notified(comms, "site-lead", "builder", "acme") == ("site-lead", None)
    own = SimpleNamespace(notify="builder@acme", job_id="j1")
    watch.safety_recipients(row("r1"), own, comms, settings, said.append)
    assert lead.notified(comms, "builder@acme", "builder", "acme") == (None, lead.ITSELF)
    odd = SimpleNamespace(notify="Not A Name!", job_id="j1")
    watch.safety_recipients(row("r1"), odd, comms, settings, said.append)
    assert lead.notified(comms, "Not A Name!", "builder", "acme") == (None, lead.NOT_A_NAME)
    assert said == [
        "launcher watch: launch r1's job j1 notifies the run itself; its directors are "
        "told of its context",
        "launcher watch: launch r1's job j1 notifies 'Not A Name!', which is no comms "
        "name; its directors are told of its context"]


@pytest.mark.parametrize("who", ["site-lead", "-site-lead"], ids=["letter", "hyphen"])
def test_a_queued_launch_records_its_notified_lead(work, harness, no_exec, comms, who):
    comms.proven = "agent@acme"
    launch(work, "r1", queued=True, notify=who)
    assert _parsed("claude", argv("r1")).lead == who
    assert row("r1").values[lead.LEAD] == who and comms.asked == []
    assert after_name(argv("r1"))[2] == f"--lead={who}"


# -- the page, and another machine ----------------------------------------------------------


def test_a_launch_from_the_page_has_none_and_asks_nothing(work, harness, no_exec, comms):
    comms.proven = "boss@acme"
    launch(work, "r1", from_page=True, typed={"steered_by": "director"})
    assert after_name(argv("r1"))[2:5] == ["--steered-by", "director", "--lead="]
    assert comms.asked == [] and lead.LEAD not in row("r1").values


def test_a_launch_asked_from_another_machine_has_none_and_asks_nothing(work, harness,
                                                                     comms):
    comms.proven = "boss@acme"
    request = LaunchRequest(typed={"identity": "builder", "brief": "b"}, cwd=str(work),
                            request_id="r1", actor="ann",
                            remote=api.Remote(from_machine="far"))
    got = api.preview(request)
    assert after_name(got.argv)[0] == "--lead=" and comms.asked == []


# -- a resume and a relaunch -------------------------------------------------------------------


@pytest.mark.parametrize("who", ["boss@acme", "-boss@acme"], ids=["letter", "hyphen"])
def test_a_relaunch_and_a_resume_by_another_agent_keep_the_recorded_lead(
        work, harness, no_exec, comms, who):
    comms.proven = who
    launch(work, "r1", session_id=SID, typed={"steered_by": "nobody"})
    comms.proven, comms.asked = "other@acme", []
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="other"))
    api.launch(ReplayRequest(row("r2"), relaunch_of="r2", request_id="r3", actor="other"))
    resumed = api.preview(ReplayRequest(row("r3"), resume_of="r3", request_id="r4",
                                        actor="other"))
    for words in (argv("r2"), argv("r3"), list(resumed.argv)):
        assert _parsed("claude", words).lead == who
        assert after_name(words)[2:5] == ["--steered-by", "nobody", f"--lead={who}"]
    assert row("r2").values[lead.LEAD] == row("r3").values[lead.LEAD] == who
    assert row("r3").values["steered_by"] == "nobody"
    assert comms.asked == []


def test_a_relaunch_of_a_launch_recorded_before_the_lead_has_none(work, harness, no_exec,
                                                                  comms):
    comms.proven = "other@acme"
    conn = store.connect()
    try:
        store.insert(conn, request_id="r1", by="ann", harness="claude", target="terminal",
                     cwd=str(work), values={"harness": "claude", "target": "terminal",
                                            "cwd": str(work), "identity": "builder",
                                            "scope": "acme"},
                     argv=["claude"], env={}, posture="", session_id=SID,
                     identity="builder", scope="acme")
    finally:
        conn.close()
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="other"))
    api.launch(ReplayRequest(row("r2"), relaunch_of="r2", request_id="r3", actor="other"))
    for rid in ("r2", "r3"):
        words = after_name(argv(rid))
        assert words[2] == "--lead=" and "--steered-by" not in words
        assert lead.LEAD not in row(rid).values
    assert comms.asked == []


def test_an_older_comms_records_the_lead_for_a_relaunch_after_an_update(
        work, harness, no_exec, comms):
    comms.proven, comms.STEERED_BY_WRAPPERS = "boss@acme", None
    launch(work, "r1", session_id=SID)
    assert not any(word.partition("=")[0] == "--lead" for word in argv("r1"))
    assert row("r1").values[lead.LEAD] == "boss@acme"
    comms.STEERED_BY_WRAPPERS = EVERY
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="other"))
    assert after_name(argv("r2"))[2] == "--lead=boss@acme"


def test_an_older_comms_refuses_a_replay_of_nobody_with_nothing_started(
        work, harness, no_exec, comms):
    launch(work, "r1", session_id=SID, typed={"steered_by": "nobody"})
    comms.STEERED_BY_WRAPPERS = frozenset()
    started = len(no_exec)
    with pytest.raises(api.common.NotYet, match="steered_by"):
        api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                 actor="other"))
    conn = store.connect()
    try:
        assert store.get(conn, "r2") is None
    finally:
        conn.close()
    assert len(no_exec) == started


# -- a fork and a child --------------------------------------------------------------------------


def test_a_fork_made_by_another_agent_is_led_by_it_and_takes_no_steered_by(
        work, harness, no_exec, comms):
    comms.proven = "boss@acme"
    launch(work, "r1", session_id=SID, typed={"steered_by": "nobody"})
    comms.proven = "other@acme"
    fork.fork(SID, request_id="r2", caller_env=asking())
    words = after_name(argv("r2"))
    assert "--steered-by" not in words
    assert "--lead=other@acme" in words
    assert row("r2").values[lead.LEAD] == "other@acme"
    assert row("r2").values["steered_by"] == ""


def test_a_fork_from_a_persons_terminal_has_no_lead(work, harness, no_exec, comms):
    comms.proven = "boss@acme"
    launch(work, "r1", session_id=SID)
    comms.proven = None
    fork.fork(SID, request_id="r2", caller_env=asking())
    assert "--lead=" in argv("r2") and lead.LEAD not in row("r2").values


@pytest.mark.parametrize("proven", ["boss@acme", None])
def test_a_child_with_a_comms_name_is_led_where_it_can_be_proven(work, harness, no_exec,
                                                                comms, proven):
    comms.proven = proven
    mark = api.ChildMark(of="", name="sub", lifetime="until-report", session_name="sub")
    launch(work, "r1", child=mark)
    assert row("r1").values.get(lead.LEAD) == proven
    words = after_name(argv("r1"))
    assert f"--lead={proven or ''}" in words


# -- preview and launch ----------------------------------------------------------------------


def test_preview_and_launch_compose_the_same_flags(work, harness, no_exec, comms):
    comms.proven = "boss@acme"
    request = LaunchRequest(typed={"identity": "builder", "brief": "b",
                                   "steered_by": "director"}, cwd=str(work),
                            request_id="r1", session_id=SID, actor="ann")
    shown = api.preview(request)
    api.launch(request)
    assert after_name(shown.argv)[:3] == after_name(argv("r1"))[:3] == [
        "--steered-by", "director", "--lead=boss@acme"]
    assert len(comms.asked) == 2


def test_the_base_reuse_comparison_takes_steered_by_and_not_the_lead(work, comms):
    comms.proven = "boss@acme"
    request = LaunchRequest(typed={"identity": "builder", "steered_by": "nobody"},
                            cwd=str(work))
    rows = api.compared_rows(request)
    assert rows["steered_by"] == "nobody" and lead.LEAD not in rows


# -- rights and notices ------------------------------------------------------------------------


def test_the_lead_has_no_directors_right_or_notice(work, harness, no_exec, comms):
    comms.proven = "boss@acme"
    launch(work, "r1", typed={"steered_by": "director"})
    found = row("r1")
    assert found.values[lead.LEAD] == "boss@acme"
    assert notices.directors(found) == []
    with pytest.raises(relaunch.Refused) as refused:
        relaunch._check_director(comms, "boss@acme", found)
    assert refused.value.code == "not-director"
    settings = {"relaunch.fallback": ""}
    assert "boss@acme" not in keepwarm.unread_recipients(found, comms, settings)
    assert "boss@acme" not in watch.safety_recipients(found, None, comms, settings,
                                                      lambda line: None)

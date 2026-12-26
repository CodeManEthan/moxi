"""A fork (`moxi launcher fork`): its values by each row's fork class, the harness flags
that fork, its row's `fork_of` and launch kind, its environment, its refusals, and a
resume of a fork."""

from __future__ import annotations

import json
import os
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

import launcher_starts as starts
import launcher_fake_turns as fake_turns
from moxi import modules as moxi_modules
from launcher_fake_harness import Harness
from moxi_launcher import api, catalog, cli, fork, store, targets
from moxi_launcher.api import LaunchRequest, ReplayRequest
from moxi_launcher.compose import Context, claude, codex
from moxi_launcher.target import NotLaunched

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
NEW = "0b1c2d3e-4f50-4617-8899-aabbccddeeff"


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
    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: seen.append(
        {"command": command, "argv": argv, "env": env}))
    here = os.getcwd()
    yield seen
    os.chdir(here)


def row(rid: str) -> store.LaunchRow:
    conn = store.connect(create=False)
    try:
        found = store.get(conn, rid)
    finally:
        conn.close()
    assert found is not None
    return found


def parent(work: Path, *, stable_prefix: bool | None = None,
           append_flags: tuple[str, ...] = (), wall_clock_s: int | None = None,
           **typed) -> api.LaunchResult:
    """A launch to fork: a named session with a model, a brief, a posture and options."""
    typed = {"model": "opus", "effort": "high", "name": "lead", "posture": "go",
             "brief": "Start the build.", "add_dir": [str(work)], **typed}
    return api.launch(LaunchRequest(
        typed=typed, cwd=str(work), request_id="r1", session_id=SID, actor="ann",
        stable_prefix=stable_prefix, append_flags=append_flags,
        wall_clock_s=wall_clock_s))


# -- the values -----------------------------------------------------------------------


def test_a_fork_copies_the_request_rows_unsets_the_dropped_and_leaves_its_own_out():
    values = {"harness": "claude", "cwd": "/work", "model": "opus", "effort": "high",
              "permission_mode": "plan", "extra_flags": ["--verbose"], "name": "lead",
              "posture": "go", "brief": "b", "identity": "planner", "director": ["lead"],
              "warn_at": "2x", "keep_warm": "on", "remote_control": "x",
              "native_name": "lead", "target": "slot", "slot": "3", "trust": {"case": "x"},
              "profile_dir": "/profiles/second", "usage_state_home": "/usage/second"}
    got = catalog.forked("claude", values)
    assert {k: got[k] for k in ("harness", "cwd", "model", "effort", "permission_mode",
                                "extra_flags", "trust", "profile_dir",
                                "usage_state_home")} == \
        {k: values[k] for k in ("harness", "cwd", "model", "effort", "permission_mode",
                                "extra_flags", "trust", "profile_dir",
                                "usage_state_home")}
    assert (got["name"], got["posture"], got["brief"], got["identity"], got["director"],
            got["warn_at"], got["keep_warm"], got["remote_control"], got["native_name"]) == \
        ("", "", "", "", [], "", "off", False, "")
    assert "target" not in got and "slot" not in got


def test_a_fork_drops_retired_rows_and_values():
    got = catalog.forked("claude", {"harness": "claude", "recycle_at_limit": "compact",
                                    "limit_at": "1x", "model": "opus"})
    assert "limit_at" not in got and got["recycle_at_limit"] == "off"
    assert got["model"] == "opus"


# -- the composers --------------------------------------------------------------------


def ctx(**fields) -> Context:
    base = {"request_id": "r2", "session_id": NEW, "actor": "ann",
            "runs_dir": "/state/runs", "moxi": "moxi"}
    return Context(**{**base, **fields})


def test_a_claude_fork_mints_its_id_and_resumes_the_parent_as_a_fork():
    got = claude.compose({"harness": "claude", "cwd": "/work", "model": "opus"},
                         ctx(fork_of=SID))
    argv = list(got.argv)
    assert argv[1:6] == ["--session-id", NEW, "--resume", SID, "--fork-session"]


def test_a_codex_fork_under_the_host_passes_the_parent_thread():
    got = codex.compose({"harness": "codex", "cwd": "/work"},
                        ctx(session_id=None, fork_of="thread-7", mode="host",
                            host="/bin/moxi-turns-codex-host",
                            modules=frozenset({"turns"})))
    assert got.argv[-2:] == ("--fork", "thread-7")


def test_a_codex_fork_outside_the_host_is_refused():
    with pytest.raises(catalog.Refused, match="only turns' Codex host forks"):
        codex.compose({"harness": "codex", "cwd": "/work"},
                      ctx(session_id=None, fork_of="thread-7", mode="interactive"))


def test_a_codex_launch_never_passes_the_hosts_fork_on():
    with pytest.raises(catalog.Owned, match="moxi launcher fork"):
        catalog.refuse_passthrough("codex", ["--fork", "thread-7"], "host")


# -- a fork, end to end ------------------------------------------------------------------


def test_a_fork_of_a_live_session_records_fork_of_and_reads_as_a_fork(work, harness,
                                                                     no_exec):
    parent(work)
    with closing(store.connect(create=False)) as conn:
        store.set_title(conn, "r1", "Fix the login page")
    got = fork.fork(SID, request_id="r2")
    assert got.exit_code == 0 and got.data["outcome"] == "forked"
    new_id = got.data["session_id"]
    assert new_id not in (None, SID) and got.data["fork_of"] == SID
    assert got.lines[-1] == f"session {new_id}, a fork of session {SID}"
    argv = no_exec[-1]["argv"]
    at = argv.index("--resume")
    assert argv[at:at + 3] == ["--resume", SID, "--fork-session"]
    assert argv[argv.index("--session-id") + 1] == new_id
    assert argv[argv.index("--model") + 1] == "opus"
    assert "-n" not in argv and "Start the build." not in " ".join(argv)
    new = row("r2")
    assert (new.fork_of, new.resume_of, new.relaunch_of, new.kind) == (SID, None, None,
                                                                      "fork")
    assert new.title is None
    assert (new.target, new.posture, new.brief, new.preset_kind) == ("terminal", "", None,
                                                                      None)
    assert (new.values["name"], new.values["model"], new.values["add_dir"]) == (
        "", "opus", [str(work)])
    assert api.launch_kind(new_id) == "fork" and api.launch_kind(SID) == "one-off"


def test_a_child_fork_takes_its_mark_rows_name_stamps_and_brief(work, harness, no_exec):
    parent(work)
    conn = store.connect()
    try:
        stored = {**row("r1").values, "children": [{"preset": "sub", "trigger": "x"}]}
        conn.execute("UPDATE launches SET values_json = ? WHERE request_id = 'r1'",
                     (json.dumps(stored),))
        conn.commit()
    finally:
        conn.close()
    mark = api.ChildMark(of=SID, name="sub", lifetime="until-report",
                         session_name="sub-lead", rows={"effort": "low"},
                         stamps={"MOXI_TURNS_REPORT": '{"child":"sub"}'})
    result, forked = fork.start(SID, request_id="r2", child=mark, brief="Find it.")
    assert result.exit_code == 0 and forked == SID
    argv, env = no_exec[-1]["argv"], no_exec[-1]["env"]
    assert "Find it." in " ".join(argv) and "Start the build." not in " ".join(argv)
    assert argv[argv.index("--effort") + 1] == "low"
    assert env["MOXI_TURNS_REPORT"] == '{"child":"sub"}'
    new = row("r2")
    assert (new.child_of, new.child, new.lifetime, new.fork_of) == (
        SID, "sub", "until-report", SID)
    assert new.values["name"] == "sub-lead" and "children" not in new.values
    assert new.env["MOXI_TURNS_REPORT"] == '{"child":"sub"}'
    assert fork.child_launch(new) and not fork.child_launch(row("r1"))


def test_a_child_fork_keeps_the_children_its_own_preset_turns_on(work, harness, no_exec):
    parent(work)
    conn = store.connect()
    try:
        stored = {**row("r1").values, "children": [{"preset": "sub", "trigger": "x"}]}
        conn.execute("UPDATE launches SET values_json = ? WHERE request_id = 'r1'",
                     (json.dumps(stored),))
        conn.commit()
    finally:
        conn.close()
    own = [{"preset": "part", "trigger": "none", "report": {"to": "none"}}]
    mark = api.ChildMark(of=SID, name="sub", lifetime="until-report",
                         session_name="sub-lead", children=own)
    result, _ = fork.start(SID, request_id="r2", child=mark, brief="Split it.")
    assert result.exit_code == 0
    assert row("r2").values["children"] == own


def _with_children(children):
    conn = store.connect()
    try:
        stored = {**row("r1").values, "children": children}
        conn.execute("UPDATE launches SET values_json = ? WHERE request_id = 'r1'",
                     (json.dumps(stored),))
        conn.commit()
    finally:
        conn.close()


def test_a_fork_made_by_hand_keeps_the_sessions_children(work, harness, no_exec):
    parent(work)
    _with_children([{"preset": "sub"}])
    fork.fork(SID, request_id="r2")
    new = row("r2")
    assert new.values["children"] == [{"preset": "sub"}] and new.child_of is None


@pytest.fixture
def comms_free(monkeypatch):
    """comms' identity check calls every name free; the names it was asked about. A launch
    with a comms name composes comms' wrapper, so comms must be installed."""
    if not moxi_modules.available("comms"):
        pytest.skip("comms is not installed")
    asked = []

    def identity_state(name, scope=None):
        asked.append((name, scope))
        return SimpleNamespace(qualified=name, state="free", holder=None, module=None,
                               reason=None)

    monkeypatch.setattr(api, "_comms_api",
                        lambda: SimpleNamespace(identity_state=identity_state))
    return asked


def test_a_fork_made_by_hand_takes_a_comms_name_of_its_own_so_its_helpers_start(
        work, harness, no_exec, comms_free):
    from moxi_launcher import listen_children

    parent(work, identity="builder", scope="acme")
    _with_children([{"preset": "sub"}])
    fork.fork(SID, request_id="r2")
    fork.fork(SID, request_id="r3")
    first, second = row("r2"), row("r3")
    assert first.identity.startswith("builder-fork-") and first.scope == "acme"
    assert second.identity.startswith("builder-fork-")
    assert len({row("r1").identity, first.identity, second.identity}) == 3
    assert (first.identity, "acme") in comms_free
    helper = {"preset": "sub", "route": "session", "target": ["headless"],
              "report": {"to": "parent"}}
    assert listen_children.trigger_problem(helper, row("r1")) is None
    assert listen_children.trigger_problem(helper, first) is None
    assert listen_children.granted_names(first, ["sub"]) \
        != listen_children.granted_names(row("r1"), ["sub"])


def test_a_child_fork_takes_no_comms_name_of_its_own(work, harness, no_exec, comms_free):
    parent(work, identity="builder", scope="acme")
    mark = api.ChildMark(of=SID, name="sub", lifetime="until-report",
                         session_name="sub-lead", rows={}, stamps={})
    fork.start(SID, request_id="r2", child=mark, brief="Find it.")
    assert not row("r2").identity


def test_a_fork_comms_wrapper_cant_run_takes_no_name_with_a_warning(
        work, harness, no_exec, comms_free, monkeypatch):
    from moxi_launcher import presets

    monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: 999999)
    monkeypatch.setattr(presets, "comms_headless", lambda comms: ())
    parent(work, identity="builder", scope="acme")
    warned = []
    result = fork.fork(SID, target="headless", request_id="r2", brief="Check it.",
                       warn=warned.append)
    assert result.exit_code == 0 and not row("r2").identity
    assert any("comms name builder-fork-r2 is not taken" in line for line in warned)


def test_a_fork_of_a_session_with_no_comms_name_takes_none(work, harness, no_exec,
                                                           comms_free):
    parent(work)
    fork.fork(SID, request_id="r2")
    assert not row("r2").identity


def test_a_fork_of_a_row_recorded_with_compact_and_limit_at_composes(work, harness,
                                                                      no_exec):
    parent(work)
    conn = store.connect()
    try:
        stored = {**row("r1").values, "recycle_at_limit": "compact", "limit_at": "1x"}
        conn.execute("UPDATE launches SET values_json = ? WHERE request_id = 'r1'",
                     (json.dumps(stored),))
        conn.commit()
    finally:
        conn.close()
    got = fork.fork(SID, request_id="r2")
    assert got.exit_code == 0 and got.data["outcome"] == "forked"
    new = row("r2")
    assert new.values["recycle_at_limit"] == "off" and "limit_at" not in new.values


def test_a_forks_env_holds_nothing_of_the_asking_session(work, harness, no_exec,
                                                         monkeypatch):
    parent(work)
    monkeypatch.setenv("MOXI_COMMS_NAME", "asker")
    monkeypatch.setenv("ASKERS_OWN", "1")
    fork.fork(SID, request_id="r2")
    env = no_exec[-1]["env"]
    assert "MOXI_COMMS_NAME" not in env and "ASKERS_OWN" not in env
    assert env["MOXI_LAUNCHER_REQUEST"] == "r2"


def test_a_resume_of_a_fork_is_a_fork(work, harness, no_exec):
    parent(work)
    forked = fork.fork(SID, request_id="r2").data["session_id"]
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET pid_started = 1.0 WHERE request_id = 'r2'")
        found = store.resolve(conn, forked)
    finally:
        conn.close()
    api.launch(ReplayRequest(found, resume_of="r2", request_id="r3", actor="ann"))
    assert (row("r3").fork_of, row("r3").kind) == (SID, "fork")


@pytest.mark.parametrize("given, code", [
    ({"target": "terminal", "slot": "2"}, "bad-value"),
])
def test_a_fork_in_a_target_it_cant_take_is_refused(work, harness, no_exec, given, code):
    parent(work)
    with pytest.raises(catalog.Refused) as raised:
        fork.fork(SID, request_id="r2", **given)
    assert raised.value.code == code
    conn = store.connect()
    try:
        assert store.get(conn, "r2") is None
    finally:
        conn.close()


def test_a_headless_claude_fork_takes_its_own_prompt_files_warning_and_bound(
        work, harness, monkeypatch):
    spawned = []

    def spawn(argv, **kw):
        spawned.append({"argv": list(argv), **kw})
        return 999999

    monkeypatch.setattr(targets, "_spawn", spawn)
    parent(work, target="headless", wall_clock_s=30)
    handoff = work / "handoff.md"
    result = fork.fork(
        SID, target="headless", request_id="r2", brief="Check it.",
        handoff_to=str(handoff), warn_at="2x", wall_clock_s=90)
    assert result.exit_code == 0
    launched = row("r2")
    assert launched.target == "headless" and launched.fork_of == SID
    assert launched.values["wall_clock_s"] == 90
    assert launched.values["handoff_to"] == str(handoff)
    assert launched.values["warn_at"] == "2x"
    assert "Check it." in " ".join(spawned[-1]["argv"])


@pytest.mark.parametrize("supported", [True, False])
def test_a_public_headless_fork_matches_its_parents_prompt_layout(
        work, harness, monkeypatch, supported):
    spawned = []

    def spawn(argv, **kwargs):
        spawned.append(list(argv))
        return 999999

    monkeypatch.setattr(targets, "_spawn", spawn)
    flag = "--exclude-dynamic-system-prompt-sections"
    parent(work, target="headless", stable_prefix=supported,
           append_flags=(flag,) if supported else ())
    fork.fork(SID, target="headless", request_id="r2", brief="Check it.")
    launched = row("r2")
    argv = spawned[-1]
    prompt_path = Path(argv[argv.index("--append-system-prompt-file") + 1])
    system_prompt = prompt_path.read_text()
    assert launched.values[api.STABLE_PREFIX] is supported
    assert (flag in argv) is supported
    assert ("project cwd:" not in system_prompt) is supported
    assert ("project cwd:" in " ".join(argv)) is supported


def test_a_session_no_launch_holds_is_refused(work, harness, no_exec):
    parent(work)
    with pytest.raises(NotLaunched):
        fork.fork(NEW)


def test_a_codex_launch_with_no_thread_id_is_refused():
    found = fork.refusal(store.LaunchRow(**{**dict.fromkeys(store.COLUMNS),
                                            "request_id": "r1", "harness": "codex"}), None)
    assert found is not None and found.code == "no-session-id"


def test_the_verb_prints_the_new_session_as_json(work, harness, no_exec, capsys):
    parent(work)
    assert cli.main(["fork", SID, "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["outcome"] == "forked" and said["fork_of"] == SID
    assert said["session_id"] not in (None, SID) and said["target"] == "terminal"



def test_a_fork_is_pointed_to_no_handoff_and_marks_none_picked(work, harness, no_exec,
                                                               monkeypatch):
    from moxi_launcher import handoffs, listen_handoff, listeners

    parent(work, project="")
    fork.fork(SID, request_id="r2")
    monkeypatch.setattr(listeners, "claim", lambda event, conn: row("r2"))
    monkeypatch.setattr(handoffs, "waiting", lambda *a, **k: pytest.fail("looked"))
    assert listen_handoff._launched(object(), None) == []


# -- the model --------------------------------------------------------------------------

PINNED = "claude-fable-5-2-20261101"


class Transcripts:
    """Stands in for sessions' API over one transcript whose newest request names `model`;
    `asked` keeps each session id looked up."""

    def __init__(self, model: str):
        from types import SimpleNamespace

        self.request = SimpleNamespace(model=model, response_model=None, time=1.0,
                                       synthetic=None, sidechain=None)
        self.hit = SimpleNamespace(source="s0", compressed=False)
        self.asked: list[str] = []

    def find(self, harness, session_id, *, root=None):
        from types import SimpleNamespace

        self.asked.append(session_id)
        return SimpleNamespace(hits=(self.hit,))

    def records_back(self, source, *, kinds=None):
        return iter([self.request])


def model_pins(rid: str) -> list[dict]:
    conn = store.connect(create=False)
    try:
        return [e.detail for e in store.events(conn, rid) if e.kind == api.MODEL_PIN]
    finally:
        conn.close()


def test_a_fork_of_a_row_naming_no_model_runs_the_model_the_session_ran(work, harness,
                                                                        no_exec):
    parent(work, model="")
    assert not row("r1").values.get("model")
    seen = Transcripts(PINNED)
    fork.fork(SID, request_id="r2", sessions=seen)
    argv = no_exec[-1]["argv"]
    assert argv[argv.index("--model") + 1] == PINNED and seen.asked == [SID]
    assert not row("r2").values.get("model")
    assert model_pins("r2") == [{"model": PINNED, "how": "pinned"}]


def test_a_fork_reads_the_session_its_launch_was_last_known_by(work, harness, no_exec):
    parent(work, model="")
    conn = store.connect()
    try:
        store.learn_session(conn, "r1", NEW, "clear")
    finally:
        conn.close()
    seen = Transcripts(PINNED)
    fork.fork(SID, request_id="r2", sessions=seen)
    assert seen.asked == [NEW]
    assert model_pins("r2") == [{"model": PINNED, "how": "pinned"}]


def test_a_fork_of_a_row_naming_a_model_takes_it_and_reads_nothing(work, harness,
                                                                    no_exec):
    parent(work)
    seen = Transcripts(PINNED)
    fork.fork(SID, request_id="r2", sessions=seen)
    argv = no_exec[-1]["argv"]
    assert argv[argv.index("--model") + 1] == "opus" and PINNED not in argv
    assert seen.asked == [] and model_pins("r2") == []


@pytest.mark.parametrize("sessions", [None, Transcripts("not a model id")])
def test_a_fork_whose_model_cant_be_read_runs_the_default(work, harness, no_exec,
                                                          sessions):
    parent(work, model="")
    fork.fork(SID, request_id="r2", sessions=sessions)
    assert "--model" not in no_exec[-1]["argv"]
    assert model_pins("r2") == []


def test_a_resume_of_a_pinned_fork_runs_its_rows_own_model(work, harness, no_exec):
    parent(work, model="")
    forked = fork.fork(SID, request_id="r2",
                       sessions=Transcripts(PINNED)).data["session_id"]
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET pid_started = 1.0 WHERE request_id = 'r2'")
        found = store.resolve(conn, forked)
    finally:
        conn.close()
    resumed = api.launch(ReplayRequest(found, resume_of="r2", request_id="r3", actor="ann"))
    assert "--model" not in resumed.argv and PINNED not in resumed.argv


# -- stamps and interface 3 ----------------------------------------------------------------

FORK_ENV = "MOXI_MEMORY_EXAMPLE"


@pytest.fixture
def memory_lists(monkeypatch):
    """A present memory module whose `SESSION_ENV` lists `FORK_ENV`, beside what is
    installed here."""
    from types import SimpleNamespace

    from moxi import modules

    real_installed, real_load = modules.installed, modules.load
    fake = SimpleNamespace(ok=True, state=modules.PRESENT,
                           session_env={FORK_ENV: "an example stamp"})
    monkeypatch.setattr(modules, "installed", lambda: [
        *(e for e in real_installed() if e.name != "memory"),
        SimpleNamespace(name="memory")])
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        fake if name == "memory" else real_load(name, **kw)))


def test_a_forks_stamps_land_after_the_scrub(work, harness, no_exec, memory_lists,
                                             monkeypatch):
    parent(work)
    monkeypatch.setenv(FORK_ENV, "the asker's")
    fork.fork(SID, request_id="r2", stamps={FORK_ENV: "recall-1"})
    assert no_exec[-1]["env"][FORK_ENV] == "recall-1"


def test_the_api_forks_with_stamps(work, harness, no_exec, memory_lists):
    parent(work)
    got = api.fork(SID, stamps={FORK_ENV: "recall-1"}, request_id="r2")
    assert got.session_id not in (None, SID)
    assert no_exec[-1]["env"][FORK_ENV] == "recall-1"
    assert (row("r2").fork_of, row("r2").kind) == (SID, "fork")
    assert row("r2").env[FORK_ENV] == "recall-1"


@pytest.mark.parametrize("name, said", [
    ("MOXI_LAUNCHER_REQUEST", "the launch stamps itself"),
    ("MOXI_TURNS_COMMANDS", "the launch stamps itself"),
    ("OTHER_NAME", "no module's variable"),
    ("MOXI_MEMORY_SOMETHING_ELSE", "not in memory's SESSION_ENV"),
    ("MOXI_COMMS_OPERATOR", "the operator's own stamp"),
])
def test_a_stamp_no_module_lists_is_refused_with_nothing_written(
        work, harness, no_exec, memory_lists, name, said):
    parent(work)
    with pytest.raises(catalog.BadValue, match=said) as raised:
        api.fork(SID, stamps={name: "1"}, request_id="r2")
    assert raised.value.row == "stamps"
    conn = store.connect()
    try:
        assert store.get(conn, "r2") is None
    finally:
        conn.close()


def test_the_api_exits_a_session_through_the_exit_verb(monkeypatch):
    from moxi_launcher import exits

    calls = []
    monkeypatch.setattr(exits, "exit_session",
                        lambda *args, **kw: calls.append((args, kw)) or "done")
    assert api.exit_session(SID, dry_run=True, env={"A": "1"}) == "done"
    assert calls == [((SID,), {"dry_run": True, "caller_env": {"A": "1"}})]


@pytest.mark.parametrize("harness, version, refused", [
    ("codex", "0.2.4", True),
    ("codex", "0.2.5", True),
    ("codex", "0.2.6", False),
    ("codex", "0.3.0.dev1", False),
    ("claude", "0.2.4", False),
])
def test_a_codex_fork_needs_a_turns_whose_host_forks(monkeypatch, harness, version, refused):
    from types import SimpleNamespace

    from moxi import modules

    monkeypatch.setattr(modules, "load",
                        lambda name, **kw: SimpleNamespace(ok=True, version=version))
    got = fork.host_refusal(harness)
    assert (got is not None) == refused
    if refused:
        assert got.code == "not-yet" and "moxi-turns 0.2.6 or newer" in str(got)


def test_a_codex_fork_with_an_older_turns_is_refused_with_nothing_written(
        work, harness, no_exec, monkeypatch):
    from types import SimpleNamespace

    from moxi import modules

    conn = store.connect()
    try:
        store.insert(conn, request_id="r1", by="ann", harness="codex", target="terminal",
                     cwd=str(work), values={"harness": "codex", "cwd": str(work),
                                            "mode": "host"},
                     argv=["host"], env={}, posture="", session_id=None)
        store.learn_session(conn, "r1", "thread-7", "startup")
    finally:
        conn.close()
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=True, version="0.2.5") if name == "turns" else real(name, **kw)))
    with pytest.raises(catalog.Refused, match="needs moxi-turns 0.2.6") as raised:
        fork.fork("thread-7", request_id="r2")
    assert raised.value.code == "not-yet" and row_absent("r2")


def test_a_headless_codex_fork_is_refused_before_writing(work, harness, no_exec):
    conn = store.connect()
    try:
        store.insert(conn, request_id="r1", by="ann", harness="codex", target="terminal",
                     cwd=str(work), values={"harness": "codex", "cwd": str(work),
                                            "mode": "host"},
                     argv=["host"], env={}, posture="", session_id=None)
        store.learn_session(conn, "r1", "thread-7", "startup")
    finally:
        conn.close()
    with pytest.raises(api.ReuseRefused) as raised:
        fork.fork("thread-7", request_id="r2", target="headless", brief="Check it.")
    assert raised.value.code == "headless-fork-claude-only" and row_absent("r2")


def row_absent(rid: str) -> bool:
    conn = store.connect()
    try:
        return store.get(conn, rid) is None
    finally:
        conn.close()


def test_the_api_says_whether_slots_run_here_as_the_launcher_reads_it(monkeypatch):
    from moxi_launcher import catalog

    for here in (True, False):
        monkeypatch.setattr(catalog, "slots_here", lambda here=here: here)
        assert api.slots_here() is here
    assert "slots_here" in api.__all__


def test_an_opencode_session_is_forkable_and_one_with_no_id_is_refused():
    from moxi_launcher import catalog as _catalog, fork as _fork, store as _store

    row = _store.LaunchRow(
        **{**dict.fromkeys(_store.COLUMNS), "request_id": "r1",
           "harness": "opencode", "target": "slot", "session_id": SID,
           "values_json": "{}"})
    assert _fork.refusal(row, SID) is None
    assert _fork.refusal(row, None).code == "no-session-id"
    assert _catalog.traits("opencode").fork is True


# -- the warn-at mark ----------------------------------------------------------------------

#: Texts that name no warning mark.
BAD_MARKS = ("0%", "91%", "30", "3x", "95%")


def test_a_fork_warned_at_a_percent_records_and_stamps_it(work, harness, no_exec):
    parent(work)
    result = fork.fork(SID, request_id="r2", warn_at="30%")
    assert result.exit_code == 0
    assert row("r2").values["warn_at"] == "30%"
    assert no_exec[-1]["env"]["MOXI_USAGE_WARN_AT"] == "30%"


@pytest.mark.parametrize("mark", BAD_MARKS)
def test_a_fork_warned_at_no_mark_is_refused_before_anything_starts(work, harness, no_exec,
                                                                      mark):
    parent(work)
    started = len(no_exec)
    with pytest.raises(catalog.WarnMark) as raised:
        fork.fork(SID, request_id="r2", warn_at=mark)
    assert raised.value.code == "warn-mark" and raised.value.row == "warn_at"
    assert raised.value.problem == f"warn_at cannot be {mark!r}"
    assert row_absent("r2") and len(no_exec) == started


def test_a_fork_of_a_launch_recorded_at_no_mark_drops_it_and_says_nothing(work, harness,
                                                                          no_exec):
    parent(work)
    conn = store.connect()
    try:
        stored = {**row("r1").values, "warn_at": "95%"}
        conn.execute("UPDATE launches SET values_json = ? WHERE request_id = 'r1'",
                     (json.dumps(stored),))
        conn.commit()
    finally:
        conn.close()
    result = fork.fork(SID, request_id="r2")
    assert result.exit_code == 0
    assert row("r2").values["warn_at"] == ""
    assert "MOXI_USAGE_WARN_AT" not in no_exec[-1]["env"]
    assert not [line for line in result.lines if "warn_at" in line]

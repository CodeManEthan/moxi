"""Fresh headless Claude requests that reuse only a parent's conversation."""

from pathlib import Path

import pytest

from launcher_fake_harness import Harness
from moxi_launcher import api, store, targets

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def spawned(monkeypatch):
    seen = []

    def spawn(argv, **kw):
        seen.append({"argv": list(argv), **kw})
        return 999999

    monkeypatch.setattr(targets, "_spawn", spawn)
    return seen


def row(request_id: str):
    conn = store.connect(create=False)
    try:
        return store.get(conn, request_id)
    finally:
        conn.close()


def request(work: Path, request_id: str, brief: str, **kw) -> api.LaunchRequest:
    typed = {"target": "headless", "brief": brief, "model": "sonnet",
             "tools": ["Read"], **kw.pop("typed", {})}
    stable_prefix = kw.pop("stable_prefix", True)
    append_flags = kw.pop(
        "append_flags", ("--exclude-dynamic-system-prompt-sections",)
        if stable_prefix else ())
    return api.LaunchRequest(
        typed=typed, cwd=str(work), request_id=request_id, actor="queue",
        append_flags=append_flags, stable_prefix=stable_prefix, **kw)


def test_a_fresh_request_forks_the_conversation_and_keeps_its_own_rows(
        tmp_path, harness, spawned):
    parent_dir = tmp_path / "parent"
    child_dir = tmp_path / "child"
    parent_dir.mkdir()
    child_dir.mkdir()
    api.launch(request(parent_dir, "r1", "Build the base.", session_id=SID,
                       wall_clock_s=30))
    child = request(
        child_dir, "r2", "Check the work.", wall_clock_s=90,
        reuse=api.Reuse(SID, "fork"))
    result = api.launch(child)
    launched = row("r2")
    assert result.session_id != SID
    assert launched.fork_of == SID and launched.resume_of is None
    assert spawned[-1]["env"]["MOXI_TURNS_FORK_OF"] == SID
    assert launched.env["MOXI_TURNS_FORK_OF"] == SID
    assert launched.cwd == str(child_dir) and launched.values["wall_clock_s"] == 90
    assert "--exclude-dynamic-system-prompt-sections" in spawned[-1]["argv"]
    assert "Check the work." in " ".join(spawned[-1]["argv"])
    assert "Build the base." not in " ".join(spawned[-1]["argv"])


def test_a_compared_row_mismatch_refuses_before_writing(tmp_path, harness, spawned):
    work = tmp_path / "work"
    work.mkdir()
    api.launch(request(work, "r1", "Build the base.", session_id=SID))
    child = request(work, "r2", "Check it.", reuse=api.Reuse(SID, "fork"),
                    typed={"model": "opus"})
    assert "model" in api.reuse_mismatch(child, "r1")
    with pytest.raises(api.ReuseMismatch) as raised:
        api.launch(child)
    assert "model" in raised.value.rows and row("r2") is None


def test_an_unsupported_layout_is_recorded_and_cannot_be_reused(
        tmp_path, harness, spawned):
    work = tmp_path / "work"
    work.mkdir()
    api.launch(request(work, "r1", "Run fresh.", session_id=SID,
                       stable_prefix=False))
    assert row("r1").values[api.STABLE_PREFIX] is False
    for stable_prefix in (False, True):
        child = request(
            work, f"r-{stable_prefix}", "Check it.",
            reuse=api.Reuse(SID, "fork"), stable_prefix=stable_prefix)
        assert api.STABLE_PREFIX in api.reuse_mismatch(child, "r1")
        with pytest.raises(api.ReuseMismatch):
            api.launch(child)


@pytest.mark.parametrize(("typed", "name"), [
    ({"effort": "high"}, "effort"),
    ({"add_dir": ["/a/second/worktree"]}, "add_dir"),
    ({"disallowed_tools": ["Bash"], "permission_mode": "plan"},
     "disallowed_tools"),
    ({"disallowed_tools": ["Bash"], "permission_mode": "plan"},
     "permission_mode"),
    ({"instructions": "Use the repository conventions."}, "instructions"),
    ({"profile_dir": "/profiles/second"}, "profile_dir"),
    ({"start_text_off": ["memory"]}, "start_text_off"),
])
def test_each_compared_catalog_class_names_its_mismatch(
        tmp_path, harness, spawned, typed, name):
    work = tmp_path / "work"
    work.mkdir()
    api.launch(request(work, "r1", "Build the base.", session_id=SID))
    child = request(work, "r2", "Check it.", reuse=api.Reuse(SID, "fork"),
                    typed=typed, off_posture=True)
    assert name in api.reuse_mismatch(child, "r1")


def test_job_owned_rows_may_differ_and_still_reuse(tmp_path, harness, spawned):
    parent_dir = tmp_path / "parent"
    child_dir = tmp_path / "child"
    parent_dir.mkdir()
    child_dir.mkdir()
    api.launch(request(parent_dir, "r1", "Build the base.", session_id=SID,
                       wall_clock_s=30,
                       typed={"warn_at": "1x", "max_budget_usd": 1.0,
                              "name": "base"}))
    child = request(
        child_dir, "r2", "Check it.", reuse=api.Reuse(SID, "fork"),
        wall_clock_s=90,
        typed={"warn_at": "2x", "max_budget_usd": 2.0, "name": "check"})
    assert api.reuse_mismatch(child, "r1") == ()
    assert api.launch(child).exit_code == 0


def test_a_resume_reuses_the_parent_id_without_forking(tmp_path, harness, spawned):
    work = tmp_path / "work"
    work.mkdir()
    api.launch(request(work, "r1", "Build the base.", session_id=SID))
    result = api.launch(request(
        work, "r2", "Continue.", reuse=api.Reuse(SID, "resume")))
    launched = row("r2")
    assert result.session_id == SID
    assert launched.resume_of == "r1" and launched.fork_of is None
    argv = spawned[-1]["argv"]
    assert argv[argv.index("--resume"):argv.index("--resume") + 2] == ["--resume", SID]
    assert "--fork-session" not in argv


def test_reuse_refuses_a_codex_parent_before_writing(tmp_path, harness, spawned):
    work = tmp_path / "work"
    work.mkdir()
    conn = store.connect()
    try:
        store.insert(
            conn, request_id="codex-parent", by="queue", harness="codex",
            target="headless", cwd=str(work),
            values={"harness": "codex", "target": "headless", "cwd": str(work)},
            argv=["codex"], env={}, posture="", session_id=None)
        store.learn_session(conn, "codex-parent", "thread-7", "startup")
    finally:
        conn.close()
    child = request(work, "r2", "Check it.", reuse=api.Reuse("thread-7", "fork"))
    with pytest.raises(api.ReuseRefused) as raised:
        api.launch(child)
    assert raised.value.code == "headless-fork-claude-only" and row("r2") is None


def test_launch_roots_come_from_the_rows_recorded_env(
        tmp_path, harness, spawned):
    work = tmp_path / "work"
    profile = tmp_path / "claude-profile"
    usage_home = tmp_path / "usage-state"
    work.mkdir()
    profile.mkdir()
    api.launch(request(
        work, "r1", "Build the base.", session_id=SID,
        typed={"profile_dir": str(profile), "usage_state_home": str(usage_home)}))
    launched = row("r1")
    env = api.launch_env(launched)
    assert env["CLAUDE_CONFIG_DIR"] == str(profile)
    assert env["MOXI_USAGE_STATE_HOME"] == str(usage_home)
    assert api.session_roots(launched) == {"claude": str(profile / "projects")}

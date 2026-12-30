"""The launch check a relaunch runs before it touches its session (`job.launch_check`):
the launch's live checks, its composition, no credential over its settings'
`apiKeyHelper` and its harness on the child's PATH, with the
session's own comms name and slot not counted against it."""

from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import launcher_fake_slots as fake
import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi.paths import Layout
from moxi_launcher import api, identity, job, slots, store
from moxi_launcher.compose import common

TESTS = Path(__file__).resolve().parent
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
OTHER = "0b1c2d3e-4f50-4617-8899-aabbccddeeff"
HELPER = {"settings": '{"apiKeyHelper": "helper-command"}'}


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", *common.PROVIDER_SWITCHES):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def rig(tmp_path, monkeypatch):
    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv(slots.SLOTS_ENV, "launcher_fake_slots")
    monkeypatch.setenv(fake.DIR, str(slots_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    fake.reset()

    def plan(**keys):
        (slots_dir / "script.json").write_text(json.dumps(keys))

    return SimpleNamespace(plan=plan)


def comms_holding(monkeypatch, holder_sid, state="held"):
    def identity_state(name, scope=None):
        return SimpleNamespace(state=state, qualified=name,
                               holder=SimpleNamespace(adapter="claude",
                                                      session_id=holder_sid))

    monkeypatch.setattr(api, "_comms_api", lambda: SimpleNamespace(
        identity_state=identity_state))


def occupied(pane="%9", hold=None):
    return {"3": {"state": "occupied", "launchable": False, "pane_id": pane, "hold": hold,
                  "last": {"at": 1.0, "label": "planner", "meta": {"request_id": "r1"}}}}


def launched(work: Path, *, values=None, base_env=None) -> store.LaunchRow:
    conn = store.connect()
    try:
        store.insert(conn, request_id="r1", by="ann", harness="claude", target="slot",
                     cwd=str(work), values={"cwd": str(work), "target": "slot",
                                            "slot": "3", **(values or {})},
                     argv=["claude"], env={}, posture="operator", session_id=SID, slot="3",
                     identity="planner", base_env=base_env)
        store.set_facts(conn, "r1", pane_id="%9")
        return store.get(conn, "r1")
    finally:
        conn.close()


def check_request(row, *, replacing=SID, hold=None, model_pin=None):
    request = job.replay_request(row, "run1", mode="director", handoff=None, by="boss",
                                 slot="3", hold=hold, respawn=True, director=True,
                                 model_pin=model_pin)
    return dataclasses.replace(request, replacing=replacing)


@pytest.mark.slot_target
def test_the_sessions_own_name_and_slot_pass(work, harness, rig, monkeypatch):
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, SID)
    assert job.launch_check(check_request(launched(work))) is None


@pytest.mark.slot_target
def test_the_sessions_own_slot_under_the_runs_own_hold_passes(work, harness, rig,
                                                              monkeypatch):
    rig.plan(slots=occupied(hold={"holder": "run1", "until": 9e9}))
    comms_holding(monkeypatch, SID)
    assert job.launch_check(check_request(launched(work), hold="run1")) is None


@pytest.mark.slot_target
def test_without_replacing_the_sessions_own_name_and_slot_are_refused(work, harness, rig,
                                                                     monkeypatch):
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, SID)
    refused = job.launch_check(check_request(launched(work), replacing=None))
    assert refused is not None and refused.code == "identity-taken"
    comms_holding(monkeypatch, None, state="free")
    refused = job.launch_check(check_request(launched(work), replacing=None))
    assert refused is not None and refused.code == "slot-taken"


def test_a_name_held_by_another_session_is_refused(work, harness, rig, monkeypatch):
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, OTHER)
    refused = job.launch_check(check_request(launched(work)))
    assert refused.code == "identity-taken" and OTHER in refused.problem


def test_a_holder_that_reported_no_session_is_refused_in_words_that_say_so(
        work, harness, rig, monkeypatch):
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, None)
    refused = job.launch_check(check_request(launched(work)))
    assert refused.code == "identity-taken"
    assert identity.NO_SESSION_YET in refused.problem
    assert "reported its session" in refused.hint


@pytest.mark.slot_target
@pytest.mark.parametrize("slot", [occupied(pane="%4"),
                                  occupied(hold={"holder": "someone", "until": 9e9})])
def test_a_slot_another_pane_or_hold_has_is_refused(work, harness, rig, monkeypatch, slot):
    rig.plan(slots=slot)
    comms_holding(monkeypatch, SID)
    refused = job.launch_check(check_request(launched(work)))
    assert refused is not None and refused.code == "slot-taken"


def test_a_cwd_gone_is_refused(work, harness, rig, monkeypatch):
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, SID)
    row = launched(work)
    work.rmdir()
    refused = job.launch_check(check_request(row))
    assert refused is not None and refused.code == "no-cwd"


@pytest.mark.slot_target
def test_a_harness_not_on_the_path_is_refused(work, rig, monkeypatch, tmp_path):
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, SID)
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    refused = job.launch_check(check_request(launched(work)))
    assert refused is not None and refused.code == "not-found"


@pytest.mark.slot_target
def test_a_provider_switch_the_first_launch_recorded_is_refused_beside_a_key_helper(
        work, harness, rig, monkeypatch):
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, SID)
    base = common.base_env({**os.environ, "CLAUDE_CODE_USE_BEDROCK": "1"})
    refused = job.launch_check(check_request(launched(work, values=HELPER, base_env=base)))
    assert refused is not None and refused.row == "settings"
    assert "CLAUDE_CODE_USE_BEDROCK" in refused.problem


@pytest.mark.slot_target
def test_a_key_the_relaunch_passes_on_is_refused_beside_a_key_helper(
        work, harness, rig, monkeypatch):
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, SID)
    request = check_request(launched(work, values=HELPER,
                                     base_env=common.base_env(os.environ)))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "credential")
    assert job.launch_check(request) is None  # no pass list names it, so it stays behind
    config = Layout("launcher").config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text('[relaunch]\ndirector_pass_env = ["ANTHROPIC_API_KEY"]\n',
                      encoding="utf-8")
    refused = job.launch_check(request)
    assert refused is not None and refused.row == "settings"
    assert "ANTHROPIC_API_KEY" in refused.problem


@pytest.mark.slot_target
def test_the_check_composes_the_launch_on_its_pin(work, harness, rig, monkeypatch):
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, SID)
    request = check_request(launched(work), model_pin="claude-fable-5-2")
    assert job.launch_check(request) is None
    argv = api.preview(request).argv
    assert argv[argv.index("--model") + 1] == "claude-fable-5-2"


@pytest.mark.slot_target
def test_a_check_that_breaks_refuses(work, harness, rig, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(api, "preview", broken)
    rig.plan(slots=occupied())
    comms_holding(monkeypatch, SID)
    refused = job.launch_check(check_request(launched(work)))
    assert refused.code == "launch-check" and "boom" in refused.problem

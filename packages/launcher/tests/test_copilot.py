"""Copilot's launcher surface: the harness lists, its catalog and posture rows, and how a
launch on the `acp` target carries them."""

from __future__ import annotations

import pytest

from moxi_launcher import catalog, compose, presets, store
from moxi_launcher.compose.acp import NotCarried
from moxi_launcher.compose.common import Context


def test_copilot_is_in_the_three_harness_lists():
    assert "copilot" in catalog.HARNESSES
    assert "copilot" in store.HARNESSES
    assert "copilot" in catalog.launcher()["harness"].values
    assert catalog.HARNESSES == store.HARNESSES
    assert catalog.HARNESSES == tuple(catalog.launcher()["harness"].values)


def test_copilot_has_an_acp_only_catalog():
    cat = catalog.load("copilot")
    assert not catalog.plain("copilot")
    assert cat.command is None
    assert tuple(cat.modes) == ("acp",)
    assert catalog.traits("copilot").turns == "host"


def test_the_store_takes_a_copilot_acp_launch(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    try:
        made = store.insert(conn, request_id="r1", by="ann", harness="copilot",
                            target="acp", cwd="/work", values={"mode": "acp"},
                            argv=["moxi-turns-acp-host"], env={}, posture="go")
        assert made.row.harness == "copilot"
    finally:
        conn.close()


def test_copilot_is_refused_with_no_composer_off_the_acp_target():
    with pytest.raises(presets.NotYet) as caught:
        presets.mode_of("copilot", "terminal", available=lambda _name: True)
    assert "ACP only" in caught.value.problem


def over_acp(work, *, chosen=(), harness="copilot", **typed):
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief="hi",
                  chosen=frozenset(chosen), acp_host="/bin/moxi-turns-acp-host",
                  modules=frozenset({"turns"}))
    return compose.compose({"harness": harness, "cwd": str(work), "target": "acp", **typed},
                           ctx)


def test_a_launch_sets_the_mode_and_model_on_the_host_and_passes_the_effort_on(tmp_path):
    plain = list(over_acp(tmp_path).argv)
    assert plain[-3:] == ["--mode", "agent", "--keep-stricter"]
    got = list(over_acp(tmp_path, chosen=("session_mode", "model", "effort"), model="m2",
                        effort="high", session_mode="plan").argv)
    assert got[got.index("--model") + 1] == "m2" and got[got.index("--mode") + 1] == "plan"
    assert "--keep-stricter" not in got
    assert got[got.index("--agent-arg=--reasoning-effort") + 1] == "--agent-arg=high"


def test_a_harness_whose_acp_mode_takes_no_model_still_refuses_one(tmp_path):
    with pytest.raises(NotCarried):
        over_acp(tmp_path, harness="claude", chosen=("model",), model="opus")


def test_a_mode_that_asks_nobody_needs_off_posture():
    values = {"session_mode": "allow-all"}
    typed = {"session_mode": presets.TYPED}
    assert presets.off_posture_rows("copilot", values, typed, {}) == ["session_mode"]
    assert presets.off_posture_rows("copilot", {"session_mode": "agent"}, typed, {}) == []


def test_a_variable_that_turns_asking_off_refuses_the_launch(monkeypatch):
    pytest.importorskip("moxi_turns")
    monkeypatch.setenv("COPILOT_ALLOW_ALL", "true")
    asking = {"target": "acp", "session_mode": "agent"}
    with pytest.raises(presets.LaunchRule, match="COPILOT_ALLOW_ALL is set"):
        presets._check_launch_rule("copilot", asking)  # noqa: SLF001
    presets._check_launch_rule("copilot", {**asking, "session_mode": "allow-all"})  # noqa: SLF001

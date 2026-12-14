"""A package-shaped test file with no conftest, copied by the fence regression."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from moxi import config
from moxi.paths import Layout
from moxi_launcher import store, targets
from moxi_memory import recall_chat


SESSION_ID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"


def _inside_fence(path: Path) -> bool:
    roots = (Path(os.environ["HOME"]), Path(os.environ["MOXI_TEST_FENCED"]))
    return any(path.resolve().is_relative_to(root.resolve()) for root in roots)


def test_the_incident_s_writes_land_inside_the_fence():
    config.set_value("launcher", "ready.wait_s", 5, by="fixture")
    config.change_table("launcher", "defaults.effort", "set", "high", by="fixture")
    config_path = Layout("launcher").config_file()
    presets = Layout("launcher").config_dir() / "presets.toml"
    with store.connect() as conn:
        store.insert(
            conn,
            request_id="incident-run",
            by="fixture",
            harness="claude",
            target="slot",
            cwd=str(Path.cwd()),
            values={"model": "opus"},
            argv=["claude"],
            env={},
            posture="operator",
            session_id=SESSION_ID,
            slot="3",
        )
        store.insert_run(
            conn,
            kind="keep-warm",
            mode="ask",
            request_id="incident-run",
            session_id=SESSION_ID,
            by="fixture",
            state="acting",
        )
    run_log = targets.run_log("incident-run")
    run_log.parent.mkdir(parents=True, exist_ok=True)
    run_log.write_text("started\n", encoding="utf-8")
    collected = recall_chat.collect("incident-chat", has_words=True, drop_after_s=60)
    assert collected.held and collected.call == 1
    for path in (config_path, presets, store.path(), run_log, recall_chat.chat_dir()):
        assert _inside_fence(path), path


@pytest.fixture(scope="session")
def session_write():
    config.set_value("launcher", "ready.wait_s", 5, by="fixture")
    path = Layout("launcher").config_file()
    roots = (Path(os.environ["HOME"]), Path(os.environ["MOXI_TEST_FENCED"]))
    assert any(path.resolve().is_relative_to(root.resolve()) for root in roots)
    return path


def test_a_session_fixture_writes_only_in_the_runs_home(session_write):
    assert session_write.read_text(encoding="utf-8")

"""Copilot's base launcher surface: the three harness lists and the harness row,
before its detailed catalog and posture rows."""

from __future__ import annotations

import pytest

from moxi_launcher import catalog, presets, store


def test_copilot_is_in_the_three_harness_lists():
    assert "copilot" in catalog.HARNESSES
    assert "copilot" in store.HARNESSES
    assert "copilot" in catalog.launcher()["harness"].values
    assert catalog.HARNESSES == store.HARNESSES
    assert catalog.HARNESSES == tuple(catalog.launcher()["harness"].values)


def test_copilot_has_a_minimal_acp_only_catalog():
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

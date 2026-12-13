"""The hook-results store's harnesses: OpenCode's, whose plugin writes records, and Pi's,
whose directory the placed extension's settings name."""

from __future__ import annotations

import pytest

from moxi.paths import Layout
from moxi_turns import hookresults


def test_pi_has_its_own_dir_under_the_store():
    assert "pi" in hookresults.HARNESSES
    assert hookresults.harness_dir("pi") == \
        Layout("turns").state_dir() / hookresults.STORE / "pi"
    assert hookresults.harness_dir("pi") != hookresults.harness_dir("opencode")


def test_a_read_of_pi_is_empty_while_nothing_writes_there():
    assert hookresults.read("pi", "session-1") == []
    assert not hookresults.harness_dir("pi").exists()


def test_a_harness_it_keeps_nothing_for_is_refused_and_reads_empty():
    with pytest.raises(ValueError, match="no hook results for codex"):
        hookresults.harness_dir("codex")
    assert hookresults.read("codex", "session-1") == []

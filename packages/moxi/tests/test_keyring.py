"""The desktop keyring probe reads a collection without requesting a prompt."""

import importlib
import subprocess
import sys
from types import SimpleNamespace

import pytest

from moxi import terminal


@pytest.mark.parametrize(("code", "state"), [(10, True), (11, False), (12, None), (None, None)])
def test_probe_turns_its_bounded_child_result_into_a_lock_state(monkeypatch, code, state):
    def run(words, **kwargs):
        assert words[1:3] == ["-P", "-c"]
        assert "_probe_desktop_keyring" in words[-1]
        assert kwargs["timeout"] == 0.5
        if code is None:
            raise subprocess.TimeoutExpired(words, kwargs["timeout"])
        return subprocess.CompletedProcess(words, code)

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", run)
    assert terminal.desktop_keyring_locked(timeout_s=0.5) is state


@pytest.mark.parametrize(("locked", "code"), [(True, 10), (False, 11)])
def test_child_reads_the_existing_collection_and_closes_the_bus(monkeypatch, locked, code):
    seen = []
    conn = SimpleNamespace(close=lambda: seen.append("closed"))
    collection = SimpleNamespace(is_locked=lambda: locked)
    storage = SimpleNamespace(dbus_init=lambda: conn, Collection=lambda _conn: collection)
    monkeypatch.setattr(importlib, "import_module", lambda _name: storage)
    assert terminal._probe_desktop_keyring() == code
    assert seen == ["closed"]

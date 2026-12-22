from __future__ import annotations

import io
import os
import signal
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from fake_harness import FakeHarness
from moxi import code as core_code
from moxi.config import ConfigError
from moxi_turns import claude_endpoint
from moxi_turns import code as turns_code
from moxi_turns import doctor
from moxi_turns import endpoint as turns_endpoint
from moxi_turns import listeners
from moxi_turns import pi_endpoint

#: A plugin copy's file name with a space and a letter outside ASCII in it.
ODD_NAME = "plugin copé.ts"


class Reading:
    def __init__(self, harness, env, *, plugin_file=None):
        self.harness = harness
        self.plugin_file = plugin_file
        self.was_closed = False

    def look(self):
        return {"state": "current", "packages": [], "since": None, "why": None}

    def close(self):
        self.was_closed = True


@pytest.mark.parametrize("route", [
    "claude endpoint",
    "claude host",
    "codex host",
    "opencode host",
    "pi endpoint",
    "ACP host",
])
def test_each_long_lived_process_reports_its_code(route, make_endpoint, monkeypatch):
    made = []

    def reading(*args, **kwargs):
        found = Reading(*args, **kwargs)
        made.append(found)
        return found

    monkeypatch.setattr(turns_code, "Held", reading)
    harness = FakeHarness()
    harness.name = route.split()[0].lower() if route != "ACP host" else "sample"
    endpoint, _ = make_endpoint(harness)

    assert endpoint.session()["code"] == {
        "state": "current", "packages": [], "since": None, "why": None,
        "asked": []}
    endpoint.stop("test")
    assert made[0].was_closed


def test_with_no_plugin_file_named_the_placed_copy_is_part_of_the_reading(
        tmp_path, monkeypatch):
    monkeypatch.setattr(core_code, "SETTLE_S", 0.0)
    monkeypatch.setattr(turns_code, "LOOK_EVERY_S", 0.0)
    # Only the placed copy is read. The installed packages stay out: a RECORD the test
    # run's own sync wrote moments before this process started reads as an update.
    monkeypatch.setattr(core_code, "_all_distributions", lambda: [])
    config = tmp_path / "config home"
    env = {"XDG_CONFIG_HOME": str(config)}
    plugin = turns_code._plugin_file("opencode", env)
    assert plugin.is_relative_to(config)
    plugin.parent.mkdir(parents=True)
    plugin.write_text("first\n")
    held = turns_code.Held("opencode", env)
    try:
        assert held.look()["state"] == "current"
        plugin.write_text("second\n")
        held.look()
        comparison = held.core._comparison
        if comparison is not None:
            comparison.join(10)
            assert not comparison.is_alive()
        answer = held.look()
        assert (answer["state"], answer["packages"], answer["why"]) == (
            "old", ["turns"], None)
    finally:
        held.close()


def _wait_compared(held):
    """Look once, then wait for the comparison that look started, if any."""
    held.look()
    comparison = held.core._comparison
    if comparison is not None:
        comparison.join(10)
        assert not comparison.is_alive()


@pytest.fixture
def placed_only(monkeypatch):
    """Readings that see only the plugin copies, at once: a RECORD the test run's own sync
    wrote moments before this process started would read as an update."""
    monkeypatch.setattr(core_code, "SETTLE_S", 0.0)
    monkeypatch.setattr(turns_code, "LOOK_EVERY_S", 0.0)
    monkeypatch.setattr(core_code, "_all_distributions", lambda: [])


def test_a_named_plugin_file_is_part_of_the_reading(tmp_path, placed_only):
    plugin = tmp_path / "a dir é" / ODD_NAME
    plugin.parent.mkdir()
    plugin.write_text("first\n", "utf-8")
    held = turns_code.Held("pi", {"XDG_CONFIG_HOME": str(tmp_path / "config")},
                           plugin_file=str(plugin))
    try:
        assert held.look()["state"] == "current"
        plugin.write_text("second\n", "utf-8")
        _wait_compared(held)
        answer = held.look()
        assert (answer["state"], answer["packages"], answer["why"]) == (
            "old", ["turns"], None)
    finally:
        held.close()


def test_a_named_plugin_file_wins_over_the_placed_copy(tmp_path, placed_only):
    env = {"XDG_CONFIG_HOME": str(tmp_path / "config home")}
    placed = turns_code._plugin_file("opencode", env)
    placed.parent.mkdir(parents=True)
    placed.write_text("first\n")
    named = tmp_path / ODD_NAME
    named.write_text("first\n", "utf-8")
    held = turns_code.Held("opencode", env, plugin_file=named)
    try:
        assert held.look()["state"] == "current"
        placed.write_text("second\n")
        _wait_compared(held)
        assert held.look()["state"] == "current"
    finally:
        held.close()


@pytest.mark.parametrize("kind", ["missing", "a folder"])
def test_a_named_plugin_file_that_cannot_be_read_stops_nothing(tmp_path, placed_only, kind):
    named = tmp_path / ODD_NAME
    if kind == "a folder":
        named.mkdir()
    held = turns_code.Held("claude", {}, plugin_file=named)
    try:
        assert held.look()["state"] in ("current", "unknown")
    finally:
        held.close()


@pytest.mark.parametrize("named", [True, False])
def test_an_endpoint_hands_its_plugin_file_to_its_reading(tmp_path, turns_env, monkeypatch,
                                                          named):
    made = []

    def reading(*args, **kwargs):
        made.append(Reading(*args, **kwargs))
        return made[-1]

    monkeypatch.setattr(turns_code, "Held", reading)
    plugin = tmp_path / ODD_NAME if named else None
    ep = turns_endpoint.Endpoint(FakeHarness(), registry=listeners.Registry(),
                                 session_id="s-1", plugin_file=plugin).open()
    try:
        assert [(r.harness, r.plugin_file) for r in made] == [("fake", plugin)]
    finally:
        ep.stop("test")
        assert ep.wait_closed(10)
    assert made[0].was_closed


@pytest.fixture
def made_endpoints(monkeypatch):
    """Each `Endpoint` an entry point makes, by its arguments; it refuses to start, so the
    entry point ends there. The process's own streams and signals stay as they were."""
    made = []

    def endpoint(harness, **kwargs):
        made.append((harness.name, kwargs))
        raise ConfigError(None, "test", "this test stops here", "none")

    monkeypatch.setattr(turns_endpoint, "Endpoint", endpoint)
    monkeypatch.setattr(os, "dup", lambda fd: fd)
    monkeypatch.setattr(os, "dup2", lambda fd, fd2: None)
    monkeypatch.setattr(os, "fdopen", lambda *a, **kw: io.BytesIO())
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(signal, "signal", lambda *a: None)
    monkeypatch.setattr("logging.basicConfig", lambda **kw: None)
    return made


@pytest.mark.parametrize("named", [True, False])
def test_the_endpoint_command_passes_its_plugin_file_on(tmp_path, made_endpoints, named):
    plugin = str(tmp_path / ODD_NAME)
    extra = ["--plugin-file", plugin] if named else []
    assert claude_endpoint.main(extra) == 2
    assert made_endpoints == [("claude", {"plugin_file": plugin if named else None})]


@pytest.mark.parametrize("named", [True, False])
def test_the_pi_endpoint_passes_its_plugin_file_on(tmp_path, made_endpoints, monkeypatch,
                                                    named):
    plugin = str(tmp_path / ODD_NAME)
    extra = ["--plugin-file", plugin] if named else []
    ran = []
    real_run = pi_endpoint.run

    def run(**kwargs):
        ran.append(kwargs)
        return real_run(**kwargs)

    monkeypatch.setattr(pi_endpoint, "run", run)
    assert claude_endpoint.main(["--harness", "pi", *extra, "--headless"]) == 2
    expected = plugin if named else None
    assert ran == [{"headless": True, "plugin_file": expected}]
    assert made_endpoints == [("pi", {"plugin_file": expected})]


@pytest.mark.parametrize(("harness", "fix"), [
    ("claude", "resume it in Claude Code"),
    ("codex", "start or resume it"),
    ("opencode", "start or resume it"),
    ("pi", "start or resume it"),
    ("sample", "where it was started"),
])
def test_doctor_words_an_old_endpoint_and_how_to_restart_it(monkeypatch, harness, fix):
    monkeypatch.setattr(doctor.times, "moment", lambda at: "2:57 PM")
    value = {"state": "old", "packages": ["launcher", "usage"],
             "since": 100.0, "why": None}
    words = doctor._code_warning(value, {}, None)
    assert words == ("runs Moxi from before the update at 2:57 PM "
                     "(launcher and usage changed)")
    value["asked"] = []
    assert doctor._code_warning(value, {}, None) == words
    assert fix in doctor._restart_words(harness)


def test_doctor_words_an_unknown_reading_and_an_endpoint_from_before_the_feature(
        monkeypatch):
    unknown = {"state": "unknown", "packages": [], "since": None,
               "why": "the RECORD cannot be read"}
    assert doctor._code_warning(unknown, {}, None) is None
    assert doctor._code_detail(unknown) == (
        "whether its held Moxi code is current is not known: the RECORD cannot be read")
    monkeypatch.setattr(doctor.times, "moment", lambda at: "3:00 PM")
    assert doctor._code_warning(None, {"started": 100.0}, 200.0) == (
        "started before the last update at 3:00 PM; which parts changed is not known")
    assert doctor._code_warning(None, {"started": 300.0}, 200.0) is None


def test_the_old_code_warning_makes_the_endpoint_row_warn(monkeypatch):
    info = {"endpoint_version": "0.2.12", "mod_version": "0.1.0",
            "started": 100.0, "code": {
                "state": "old", "packages": ["turns"], "since": 200.0, "why": None}}
    session = SimpleNamespace(info=info, session_id="s-1", capabilities=frozenset(),
                              harness="claude", pid=41, dir=Path("/made/up/claude"))
    monkeypatch.setattr(doctor.client, "sessions", lambda: [session])
    monkeypatch.setattr(doctor.client, "runtime_dir", lambda: Path("/made/up"))
    monkeypatch.setattr(doctor, "_acp_agent_records", lambda: [])
    monkeypatch.setattr(doctor, "_acp_rows", lambda settings, records: ())
    monkeypatch.setattr(doctor, "_orphaned_acp_rows", lambda records, live: ())
    monkeypatch.setattr(doctor.protocol, "v1_endpoint_dirs", lambda root: ())
    monkeypatch.setattr(turns_code, "newest_record_mtime", lambda: 200.0)
    monkeypatch.setattr(doctor.times, "moment", lambda at: "2:57 PM")

    rows = list(doctor._endpoint_rows())
    row = next(row for row in rows if row.name == "endpoint claude pid 41")
    assert row.state == "warn"
    assert "runs Moxi from before the update" in row.detail
    assert "resume it in Claude Code" in row.fix


def test_an_unknown_code_reading_keeps_the_endpoint_row_healthy(monkeypatch):
    info = {"endpoint_version": "0.2.12", "mod_version": "0.1.0",
            "started": 100.0, "code": {
                "state": "unknown", "packages": [], "since": None,
                "why": "this Moxi core has no held-code reader", "asked": []}}
    session = SimpleNamespace(info=info, session_id="s-1", capabilities=frozenset(),
                              harness="claude", pid=41, dir=Path("/made/up/claude"))
    monkeypatch.setattr(doctor.client, "sessions", lambda: [session])
    monkeypatch.setattr(doctor.client, "runtime_dir", lambda: Path("/made/up"))
    monkeypatch.setattr(doctor, "_acp_agent_records", lambda: [])
    monkeypatch.setattr(doctor, "_acp_rows", lambda settings, records: ())
    monkeypatch.setattr(doctor, "_orphaned_acp_rows", lambda records, live: ())
    monkeypatch.setattr(doctor.protocol, "v1_endpoint_dirs", lambda root: ())
    monkeypatch.setattr(turns_code, "newest_record_mtime", lambda: 200.0)

    row = next(row for row in doctor._endpoint_rows()
               if row.name == "endpoint claude pid 41")
    assert row.state == "ok" and "not known" in row.detail and row.fix is None

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from fake_harness import FakeHarness
from moxi import code as core_code
from moxi_turns import code as turns_code
from moxi_turns import doctor


class Reading:
    def __init__(self, harness, env):
        self.harness = harness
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

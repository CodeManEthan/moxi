"""The announcement, as the core reads it: the launcher loads present, with the names it
declares."""

from __future__ import annotations

import sys
from importlib import metadata

import pytest

from moxi import modules
from moxi.paths import Layout

from moxi_launcher import api, module, skills


@pytest.fixture
def found():
    modules.reset()
    yield modules.load("launcher")
    modules.reset()


def test_the_launcher_loads_present(found):
    assert found.state == modules.PRESENT, found.reason
    assert found.cli == "moxi_launcher.cli:main"
    assert found.settings == "settings.toml"
    assert found.announces == 6
    assert found.short_summary == module.SHORT_SUMMARY == "launches sessions from presets"


def test_each_timer_has_its_words_and_no_unit_changes_by_them(found):
    from moxi import units

    from moxi_launcher import watch

    assert module.ANNOUNCES == 6
    declared = units.declarations("launcher")
    assert not declared.rejected
    words = {
        "memory": ("Memory shortage check",
                   "Checks every minute whether this computer is running short of memory, "
                   "and warns when it is."),
        "queue": ("Run queue", "Starts the next queued jobs that have room, once a minute."),
        "scratch": ("Scratch folder sweep",
                    "Removes the scratch folders of ended launches and queue jobs once "
                    "their keep and quiet time have passed."),
        "watch": ("Launcher watch",
                  "Tells someone when the run queue stops, a round's lead goes cold with "
                  "work out, keep-warm can't read a session, or a launch's model can't be "
                  "priced."),
    }
    written = {**module.TIMERS, **watch.declared()["timers"]}
    assert sorted(declared.timers) == sorted(written) == sorted(words)
    for name, (title, purpose) in words.items():
        timer = dict(declared.timers[name])
        assert (timer["title"], timer["purpose"]) == (title, purpose)
        assert timer == written[name]
        assert modules.words_schema_problem(f"TIMERS[{name!r}]", "timer", timer, 6) is None
        # The words ride along: what the unit file is written from and the digest that
        # holds an approval stay as they were without them.
        bare = {key: value for key, value in timer.items()
                if key not in ("title", "purpose")}
        assert units.digest(timer) == units.digest(bare)
        assert set(bare) <= {"command", "every", "switch", "stop", "doc"}
    assert units.digest(dict(declared.timers["queue"])) == units.digest({
        "command": "moxi-launcher-queue", "every": "1m", "switch": "queue.enabled",
        "stop": "process", "doc": "run the next queued jobs that have room"})


def test_the_launcher_offers_its_stage_jobs_on_interface_7(found):
    assert module.INTERFACES == {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18,
                                 19}
    assert modules.load("launcher", interface=7).api is api
    assert callable(api.stage_jobs)
    assert "stage_jobs" in api.__all__
    assert callable(api.usage_state_home)
    assert "usage_state_home" in api.__all__


def test_the_launcher_offers_a_queued_runs_wait_on_interface_8(found):
    assert modules.load("launcher", interface=8).api is api
    for name in ("CountAnswer", "QUEUE_RUN_ENV", "end_count_wait", "leave_count",
                 "rejoin_count"):
        assert name in api.__all__
    assert api.QUEUE_RUN_ENV == "MOXI_LAUNCHER_QUEUE_RUN"


def test_the_launcher_offers_a_seats_name_on_interface_10_and_not_11(found):
    assert modules.load("launcher", interface=10).api is api
    for name in ("SeatName", "seat_name"):
        assert name in api.__all__
    assert callable(api.seat_name)


def test_the_launcher_offers_a_module_s_request_on_interface_11(found):
    assert modules.load("launcher", interface=11).api is api
    for name in ("Approval", "ask_approval", "free_approval", "read_approval",
                 "use_approval"):
        assert name in api.__all__ and callable(getattr(api, name))


def test_the_launcher_offers_who_may_answer_on_interface_12(found):
    assert modules.load("launcher", interface=12).api is api
    for name in ("TypedYes", "end_approval", "typed_yes", "words_limit"):
        assert name in api.__all__ and callable(getattr(api, name))
    assert api.words_limit() == 140000


def test_the_launcher_offers_queue_notices_on_interface_13_and_not_20(found):
    assert modules.load("launcher", interface=13).api is api
    assert not modules.load("launcher", interface=20).ok
    for name in ("NOTICE_NEEDS", "queue_notices"):
        assert name in api.__all__ and hasattr(api, name)


def test_the_launcher_offers_a_seats_handoff_on_interface_15_and_not_20(found):
    assert modules.load("launcher", interface=15).api is api
    assert not modules.load("launcher", interface=20).ok
    for name in ("seat_handoff", "start_skipped"):
        assert name in api.__all__ and callable(getattr(api, name))


def test_it_declares_its_optional_links_as_extras(found):
    assert set(found.optional) == {"turns", "comms", "slots", "projects", "ui", "notes",
                                   "memory", "cache", "usage", "sessions", "cloud", "connector",
                                   "secrets", "fleet", "rounds", "machines"}
    extras = set(metadata.distribution("moxi-launcher").metadata.get_all("Provides-Extra"))
    assert set(found.optional) == extras


def test_it_reserves_the_console_name(found):
    assert found.reserved_names == ("console",)


def test_it_ships_its_skills_dir(found):
    assert found.skills == "skills"


def test_its_doctor_target_answers_with_rows(found, monkeypatch):
    from moxi_launcher import doctor, joiner

    assert found.doctor == "moxi_launcher.doctor:rows"
    monkeypatch.setattr(joiner, "cache_api", lambda: None)
    rows = list(doctor.rows(read=lambda argv: None))
    # On macOS the doctor doesn't look at Muse's saved settings.
    muse_asking = "off" if sys.platform == "darwin" else "ok"
    assert [(row.name, row.state) for row in rows] == [("catalog.antigravity", "off"),
                                                       ("catalog.claude", "off"),
                                                       ("catalog.codex", "off"),
                                                       ("catalog.copilot", "off"),
                                                       ("catalog.grok", "off"),
                                                       ("catalog.muse", "off"),
                                                       ("catalog.opencode", "off"),
                                                       ("catalog.pi", "off"),
                                                       ("asking.claude", "ok"),
                                                       ("asking.codex", "ok"),
                                                       ("asking.grok", "ok"),
                                                       ("asking.muse", muse_asking),
                                                       ("asking.opencode", "ok"),
                                                       ("queue", "off"),
                                                       ("queue.path", "off"),
                                                       ("relaunch.fallback", "ok"),
                                                       ("memory cap", "off"),
                                                       ("scratch", "ok"),
                                                       ("usage.store", "off")]


def test_session_env_names_the_exact_stamps_not_the_prefix(found):
    assert set(found.session_env) == {"MOXI_LAUNCHER_REQUEST", "MOXI_LAUNCHER_RELAUNCH",
                                     "MOXI_LAUNCHER_QUEUE_JOB",
                                     "MOXI_LAUNCHER_KEEP_WARM",
                                     "MOXI_LAUNCHER_RECYCLE_ON_EXPIRY",
                                     "MOXI_LAUNCHER_SCRATCH",
                                     "MOXI_LAUNCHER_WRITING_SKILL",
                                     "MOXI_TRACKER_ACCESS",
                                     "MOXI_USAGE_ACCOUNT", "MOXI_USAGE_CLI",
                                     "MOXI_USAGE_CROSSING_AT", "MOXI_USAGE_WARN_AT",
                                     "MOXI_USAGE_SAFETY_AT",
                                     "MOXI_USAGE_STOP_AT", "MOXI_USAGE_STOP_AT_COMMIT",
                                     "MOXI_USAGE_STOP_HANDOFF",
                                     "MOXI_USAGE_STOP_HANDOFFS", "MOXI_USAGE_STOP_ROOT",
                                     "MOXI_USAGE_STOP_WAY_OUT"}
    assert not any(name.endswith("_") for name in found.session_env)
    assert {"MOXI_LAUNCHER_REQUEST", "MOXI_LAUNCHER_RELAUNCH"} <= modules.session_env()


def test_the_stamps_it_reads_are_declared_internal(found):
    own = {name for name in found.session_env if name.startswith("MOXI_LAUNCHER_")}
    assert own <= set(found.internal_env)


def test_its_stores_are_the_launch_log_runs_and_handoffs(found):
    stores = found.stores
    assert set(stores) == {
        "handoffs",
        "launches",
        "memory-warning",
        "queue-tick",
        "runs",
        "scratch-sweep",
        "skills",
        "usage-store",
        "watch",
    }
    assert (stores["launches"]["root"], stores["launches"]["path"],
            stores["launches"]["kind"]) == ("state", "launcher.db", "sqlite")
    assert (stores["runs"]["root"], stores["runs"]["path"],
            stores["runs"]["kind"]) == ("state", "runs", "dir")
    assert (stores["handoffs"]["root"], stores["handoffs"]["path"],
            stores["handoffs"]["kind"]) == ("data", "handoffs", "dir")
    assert all(entry["private"] for entry in stores.values())
    assert stores["runs"]["rebuildable"] is True
    assert (stores["skills"]["root"], stores["skills"]["path"],
            stores["skills"]["kind"]) == ("state", skills.SETTINGS_DIR, "dir")
    assert stores["skills"]["rebuildable"] is True
    assert stores["launches"]["rebuildable"] is stores["handoffs"]["rebuildable"] is False
    assert (stores["scratch-sweep"]["root"], stores["scratch-sweep"]["path"],
            stores["scratch-sweep"]["kind"]) == ("state", "scratch-sweep.jsonl", "jsonl")
    assert stores["scratch-sweep"]["rebuildable"] is False
    assert (stores["queue-tick"]["root"], stores["queue-tick"]["path"],
            stores["queue-tick"]["kind"]) == ("state", "queue-tick.json", "file")
    assert (stores["watch"]["root"], stores["watch"]["path"],
            stores["watch"]["kind"]) == ("state", "watch.json", "file")
    assert stores["queue-tick"]["rebuildable"] is stores["watch"]["rebuildable"] is True


def test_the_store_roots_sit_under_the_launchers_own_layout():
    layout = Layout("launcher")
    roots = {"state": layout.state_dir(), "data": layout.data_dir()}
    for entry in module.STORES.values():
        assert roots[entry["root"]].name == "launcher"


def test_the_run_files_declared_age_is_the_keep_days_default():
    import tomllib
    from importlib import resources

    shipped = tomllib.loads(resources.files("moxi_launcher").joinpath(
        "settings.toml").read_text(encoding="utf-8"))
    days = shipped["runs"]["keep_days"]["default"]
    assert module.STORES["runs"]["retention"] == f"{days}d"
    assert module.STORES["skills"]["retention"] == f"{days}d"


def test_the_launcher_offers_stage_jobs_reason_and_requeues_on_interface_16(found):
    assert 16 in module.INTERFACES
    assert modules.load("launcher", interface=16).api is api


def test_the_launcher_offers_stage_jobs_requeued_and_requeue_at_on_interface_17(found):
    assert 17 in module.INTERFACES
    assert modules.load("launcher", interface=17).api is api

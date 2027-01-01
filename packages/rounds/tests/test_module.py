"""The announcement, as `moxi.modules` reads it, and the `moxi rounds` command."""

from __future__ import annotations

import importlib.resources
import sys
import tomllib
from pathlib import Path

import pytest
from moxi import cli, config, modules, paths as core_paths, units
from moxi.units import switch_problem

import moxi_rounds.api
from moxi_rounds import (app_holds, ci_times, cloud_send, module, notices, pass_record,
                         paths, render_step, sweeping, trial)


def test_the_module_loads_at_interface_one_with_its_read_api():
    for iface in range(1, 15):
        found = modules.load("rounds", interface=iface)
        assert found.state == modules.PRESENT, found.reason
        assert found.api is moxi_rounds.api
    assert modules.load("rounds", interface=15).state != modules.PRESENT


def test_the_announcement_names_the_command_the_settings_and_their_check():
    found = modules.load("rounds")
    assert found.cli == "moxi_rounds.cli:main"
    assert found.settings == "settings.toml"
    assert found.config_check == "moxi_rounds.settings:check_text"
    assert found.config_fence == "moxi_rounds.small_fixes:rule_taken_off"
    assert found.summary and "\n" not in found.summary
    assert found.short_summary == "work tracked from design to landing"


def test_the_optional_modules_are_the_ones_rounds_links_to():
    found = modules.load("rounds")
    assert sorted(dict(found.optional)) == ["cloud", "comms", "connector", "launcher",
                                            "machines", "notes", "repo", "secrets",
                                            "sessions", "turns", "ui", "usage"]
    assert "refuses before it pushes" in dict(found.optional)["cloud"]
    assert "--lane is refused" in dict(found.optional)["machines"]
    assert dict(found.optional)["ui"] == (
        "The rounds page in the browser UI shell: every open round as a line of its "
        "steps.")
    assert "request-id stamp" in dict(found.optional)["launcher"]
    assert dict(found.optional)["notes"] == (
        "Gives the default notes folder of a project that names none, for a relative "
        "rounds folder, and the notes root the chat's open_questions gives a question's "
        "file references from, so read_note opens them.")
    assert dict(found.optional)["turns"] == (
        "Runs the leftover sweep at a session's start too, beside the hourly timer, "
        "unless sweep.at_start or sweep.armed is set to false, and the watched-paths "
        "guard, when watched_paths_guard.enabled is on.")
    assert "send-only name rounds" in dict(found.optional)["comms"]
    assert "startup tool" in dict(found.optional)["connector"]
    assert dict(found.gated) == {}


def test_the_announcement_declares_the_variables_rounds_reads_of_itself():
    found = modules.load("rounds")
    assert dict(found.internal_env) == {
        "MOXI_LAUNCHER_QUEUE_RUN":
            "launcher stamp: the request id of the queued command run this process "
            "belongs to, read by a waiting check to tell the queue when it leaves and "
            "rejoins the command count",
        "MOXI_ROUNDS_CHECK_BEGAN":
            "check stamp: the round, the stage and the round's last event as a check "
            "began, given to the fresh process that takes its place after an update of "
            "the install, so a result recorded meanwhile still ends it",
        "MOXI_ROUNDS_QUIET_TICKET":
            "quiet gate stamp: the live ticket file of the gated rounds process that "
            "started this one, so a gated verb it runs writes no ticket of its own",
    }
    assert dict(found.session_env) == {}


def test_the_stores_are_the_eleven_rounds_keeps():
    found = modules.load("rounds")
    assert set(found.stores) == {"app_holds", "app_holds_cache", "ci_times",
                                 "cloud_sessions", "index", "passes", "shots", "stalls",
                                 "sweeps", "notices", "trials"}
    holds = found.stores["app_holds"]
    assert (holds["root"], holds["path"], holds["kind"]) == (
        "state", app_holds.JOURNAL, "jsonl")
    assert holds["rebuildable"] is False and holds["retention"] == "keep"
    cached = found.stores["app_holds_cache"]
    assert (cached["root"], cached["path"], cached["kind"]) == (
        "cache", app_holds.CACHE, "file")
    assert cached["rebuildable"] is True
    passes = found.stores["passes"]
    assert (passes["root"], passes["path"], passes["kind"]) == (
        "state", pass_record.RECORDS_DIR, "dir")
    assert passes["rebuildable"] is True
    sessions = found.stores["cloud_sessions"]
    assert (sessions["root"], sessions["path"], sessions["kind"]) == (
        "state", cloud_send.SESSIONS_DIR, "dir")
    times = found.stores["ci_times"]
    assert (times["root"], times["path"], times["kind"]) == ("cache", ci_times.CACHE_DIR,
                                                             "dir")
    assert times["rebuildable"] is True and times["lazy"] is True
    index = found.stores["index"]
    assert (index["root"], index["path"], index["kind"]) == ("data", "index.db", "sqlite")
    assert index["rebuildable"] is True and index["lazy"] is True
    assert index["path"] == paths.INDEX_FILE
    shots = found.stores["shots"]
    assert (shots["root"], shots["path"], shots["kind"]) == ("data", render_step.SHOTS, "dir")
    assert shots["private"] is True and shots["rebuildable"] is True
    # Nothing sweeps the shots by age: a build's finish or drop removes them.
    assert "retention" not in shots
    sweeps = found.stores["sweeps"]
    assert (sweeps["root"], sweeps["path"], sweeps["kind"]) == ("state", "sweep.jsonl",
                                                                "jsonl")
    assert sweeps["rebuildable"] is False and sweeps["retention"] != "keep"
    assert sweeps["path"] == sweeping.LOG_FILE
    stalled = found.stores["notices"]
    assert (stalled["root"], stalled["path"], stalled["kind"]) == (
        "state", notices.RECORD, "jsonl")
    assert stalled["rebuildable"] is False and stalled["retention"] == "keep"
    stalls = found.stores["stalls"]
    assert (stalls["root"], stalls["path"], stalls["kind"]) == (
        "state", notices.STALLS, "jsonl")
    assert stalls["rebuildable"] is False and stalls["retention"] == "keep"
    trials = found.stores["trials"]
    assert (trials["root"], trials["path"], trials["kind"]) == ("cache", "trial.jsonl",
                                                                "jsonl")
    assert trials["rebuildable"] is True and trials["retention"] != "keep"
    assert trials["path"] == trial.TRIAL_FILE


def test_the_notice_timer_runs_every_fifteen_minutes_behind_its_shipped_switch():
    found = modules.load("rounds")
    assert found.timers["notices"] == {
        "command": "moxi-rounds-notices", "args": (), "every": "15m",
        "switch": "notices.timer",
        "doc": "retry queue notices and tell the owner about stalled rounds",
        "title": "Rounds notices",
        "purpose": "Advances rounds when their next step is due, retries queue notices and reports stalls."}


def test_the_notice_timer_words_do_not_change_its_digest():
    entry = units.declarations("rounds").timers["notices"]
    before = {key: value for key, value in entry.items() if key not in ("title", "purpose")}
    assert units.digest(entry) == units.digest(before)


@pytest.mark.skipif(sys.platform == "win32", reason="planning reads Task Scheduler on Windows")
def test_the_notice_timer_words_do_not_change_its_planned_unit_files(tmp_path, monkeypatch):
    runtime_dir = tmp_path / "run"
    (runtime_dir / "systemd").mkdir(parents=True)
    (runtime_dir / "systemd" / "private").touch()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime_dir))
    if units.backend() is None:
        pytest.skip("this machine has no unit renderer available")
    for name in core_paths.Layout("rounds").locators():
        if name != core_paths.HOME_ENV:
            monkeypatch.delenv(name, raising=False)
    found = modules.load("rounds")
    entry = found.timers["notices"]
    before = {key: value for key, value in entry.items() if key not in ("title", "purpose")}

    load = modules.load

    def planned(timer):
        installed = found._replace(distribution=None, timers={"notices": timer},
                                   units_from=None)
        monkeypatch.setattr(modules, "load", lambda name, **kw:
                            installed if name == "rounds" else load(name, **kw))
        [change] = units.plan("rounds")
        assert change.action == "add", change.reason
        assert change.texts
        return change.paths, change.texts, change.digest

    assert planned(entry) == planned(before)


def test_the_sweep_timer_is_declared_at_run_time_every_hour_with_no_switch():
    from moxi_rounds import sweep_timer

    found = units.declarations("rounds")
    assert not found.rejected
    assert "sweep" not in module.TIMERS and module.UNITS_FROM == "moxi_rounds.sweep_timer:declared"
    timer = dict(found.timers["sweep"])
    assert (timer["command"], timer["every"]) == ("moxi-rounds-sweep", "1h")
    assert "switch" not in timer
    assert timer["title"] == "Rounds sweep" and "sweep.at_start" in timer["purpose"]
    assert {key: timer[key] for key in sweep_timer.declared()["timers"]["sweep"]} == (
        sweep_timer.declared()["timers"]["sweep"])
    assert dict(found.timers["notices"])["switch"] == "notices.timer"
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["moxi-rounds-sweep"] == "moxi_rounds.sweep_timer:main"


@pytest.mark.skipif(sys.platform == "win32", reason="planning reads Task Scheduler on Windows")
def test_an_install_plans_the_sweep_timer_s_unit_with_its_command(tmp_path, monkeypatch):
    runtime_dir = tmp_path / "run"
    (runtime_dir / "systemd").mkdir(parents=True)
    (runtime_dir / "systemd" / "private").touch()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime_dir))
    if units.backend() is None:
        pytest.skip("this machine has no unit renderer available")
    for name in core_paths.Layout("rounds").locators():
        if name != core_paths.HOME_ENV:
            monkeypatch.delenv(name, raising=False)
    installed = modules.load("rounds")._replace(distribution=None)
    load = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw:
                        installed if name == "rounds" else load(name, **kw))

    [sweep] = [change for change in units.plan("rounds") if change.name == "sweep"]

    assert (sweep.kind, sweep.action, sweep.switch) == ("timer", "add", None), sweep.reason
    assert any("moxi-rounds-sweep" in text for text in sweep.texts)


@pytest.mark.parametrize("key", ["sweep.armed", "sweep.at_start"])
def test_no_install_sets_the_sweep_timer_off_since_neither_key_is_its_switch(key):
    # An install writes a switched timer's switch off; this timer has none, so a full
    # install writes it on and the units alone ask for it, as for every such timer.
    assert units.switched_timers("rounds", key) == []
    assert units.switched_timers("rounds", "notices.timer") == ["notices"]


def test_every_timer_switch_passes_the_core_switch_check():
    # A switch the core refuses reads off and fails doctor, so each one is held here.
    found = modules.load("rounds")
    schema = config.schema_for(found)
    assert found.timers
    for name, timer in found.timers.items():
        assert switch_problem(schema, timer["switch"]) is None, name


def test_the_package_declares_psutil_itself():
    project = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml")
                            .read_text(encoding="utf-8"))["project"]
    assert any(one.startswith("psutil>=") for one in project["dependencies"])


def test_the_announcement_defines_only_names_the_core_knows():
    defined = {name for name in vars(module) if name.isupper()}
    assert defined <= set(modules.KNOWN)


def test_moxi_rounds_runs_the_module_command(capsys):
    assert cli.main(["rounds", "--help"]) == 0
    out, err = capsys.readouterr()
    assert out.startswith("usage: moxi rounds") and err == ""


def test_the_command_with_no_verb_is_a_usage_error(capsys):
    from moxi_rounds.cli import main

    assert main([]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "moxi rounds: name a verb" in err


@pytest.mark.parametrize("argv", [["no-such-verb"], ["--no-such-flag"]])
def test_the_command_refuses_what_it_does_not_know(capsys, argv):
    from moxi_rounds.cli import main

    assert main(argv, prog="rounds") == 2
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("usage: rounds")


def test_the_page_is_announced_in_the_daily_group_between_comms_and_cache():
    assert module.PAGE == "moxi_rounds.page:PAGE"
    page = module.COMPONENTS["page"]
    assert (page["script"], page["place"], page["group"], page["order"]) == (
        "page.js", "page", "daily", 45)


def test_the_questions_row_is_a_home_row_between_the_launchers_and_comms():
    snapshot = pytest.importorskip("moxi_ui.snapshot", reason="ui is not installed")
    questions = module.COMPONENTS["questions"]
    assert (questions["script"], questions["place"], questions["home"], questions["home_as"],
            questions["order"]) == ("questions.js", "block", True, "row", 150)
    web = importlib.resources.files("moxi_rounds") / "web"
    assets = sorted(one.name for one in web.iterdir() if one.name.endswith(".js"))
    placed, refused = snapshot.check_components("rounds", module.COMPONENTS, has_page=True,
                                                assets=assets)
    assert refused == []
    [row] = [one for one in placed if one["name"] == "questions"]
    assert (row["element"], row["home_as"], row["order"]) == ("moxi-rounds-questions", "row", 150)


def test_the_session_facts_are_a_home_facts_component_about_sessions():
    snapshot = pytest.importorskip("moxi_ui.snapshot", reason="ui is not installed")
    facts = module.COMPONENTS["session-facts"]
    assert {key: facts[key] for key in ("script", "title", "contract", "place", "home", "home_as",
                                        "about", "order")} == {
        "script": "session-facts.js", "title": "Rounds", "contract": 1, "place": "block",
        "home": True, "home_as": "facts", "about": "session", "order": 40}
    web = importlib.resources.files("moxi_rounds") / "web"
    assets = sorted(one.name for one in web.iterdir() if one.name.endswith(".js"))
    assert "session-facts.js" in assets
    placed, refused = snapshot.check_components("rounds", module.COMPONENTS, has_page=True,
                                                assets=assets)
    assert refused == []
    [found] = [one for one in placed if one["name"] == "session-facts"]
    assert (found["element"], found["home_as"], found["about"], found["order"]) == (
        "moxi-rounds-session-facts", "facts", ["session"], 40)


def test_the_panel_feed_fills_home_s_right_side():
    snapshot = pytest.importorskip("moxi_ui.snapshot", reason="ui is not installed")
    feed = module.COMPONENTS["panel-feed"]
    assert {key: feed[key] for key in ("script", "title", "contract", "place", "panel",
                                       "order", "icon")} == {
        "script": "panel-feed.js", "title": "Rounds", "contract": 1, "place": "block",
        "panel": "right", "order": 100, "icon": "round"}
    web = importlib.resources.files("moxi_rounds") / "web"
    assets = sorted(one.name for one in web.iterdir() if one.name.endswith(".js"))
    assert "panel-feed.js" in assets
    placed, refused = snapshot.check_components("rounds", module.COMPONENTS, has_page=True,
                                                assets=assets)
    assert refused == []
    [found] = [one for one in placed if one["name"] == "panel-feed"]
    assert found["element"] == "moxi-rounds-panel-feed"


def test_the_round_pin_announces_the_kind_round_with_key_and_find():
    snapshot = pytest.importorskip("moxi_ui.snapshot", reason="ui is not installed")
    pin = module.COMPONENTS["round-pin"]
    assert {key: pin[key] for key in ("script", "title", "contract", "place", "pin_kind",
                                      "icon")} == {
        "script": "round-pin.js", "title": "Rounds", "contract": 1, "place": "block",
        "pin_kind": "round", "icon": "round"}
    assert not {"home", "home_as", "panel"} & set(pin)
    assert {name: one["type"] for name, one in pin["attributes"].items()} == {
        "key": "string", "find": "string"}
    web = importlib.resources.files("moxi_rounds") / "web"
    assets = sorted(one.name for one in web.iterdir() if one.name.endswith(".js"))
    assert "round-pin.js" in assets
    assert '"moxi-rounds-round-pin"' in (web / "round-pin.js").read_text(encoding="utf-8")
    placed, refused = snapshot.check_components("rounds", module.COMPONENTS, has_page=True,
                                                assets=assets)
    assert refused == []
    [found] = [one for one in placed if one["name"] == "round-pin"]
    assert (found["element"], found["pin_kind"], found["icon"]) == (
        "moxi-rounds-round-pin", "round", "round")

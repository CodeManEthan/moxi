"""Rotation entries (`rotation`) and the room question (`room`): the entry's keys and
checks, writing one entry through `presets set|remove rotation` with every other byte
kept, `presets list|check|show` showing entries, and usage asked with the rule unchanged,
missing, raising or overrunning."""

from __future__ import annotations

import json
import time

import pytest
from moxi import config

from moxi_launcher import cli, presets, room, rotation

FILE = """\
# Mine.
[defaults]
model = "opus"

[project.codex-queue]
harness = "codex"
sandbox = "danger-full-access"
"""


def write(text: str) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def codes_of(problems):
    return [(p.where, p.key, p.code, p.level) for p in problems]


class Usage:
    """A stand-in for usage's room interface."""

    def __init__(self, answer=None, problems=(), windows=("5h", "7d"), raises=None,
                 sleep_s=0.0):
        self.answer = answer or {"has_room": True, "wrap": False, "reason": "under",
                                 "why": "5h at 20%", "window": "5h", "used_percent": 20,
                                 "room_at": None}
        self.problems, self.names, self.raises, self.sleep_s = problems, windows, raises, sleep_s
        self.asked = []

    def room(self, harness, rule, *, usage_account=None):
        self.asked.append((harness, rule))
        if self.sleep_s:
            time.sleep(self.sleep_s)
        if self.raises:
            raise self.raises
        return self.answer

    def check_rule(self, harness, rule):
        return list(self.problems)

    def windows(self, harness):
        return self.names


def test_an_entry_fills_each_keys_default_and_keeps_the_files_order():
    write(FILE + "\n[rotation.codex]\nmax_running = 2\n\n[rotation.claude]\n"
          "accepts = [\"check\"]\n")
    found = presets.read()
    first, second = rotation.entries(found)
    assert (first.name, first.harness, first.in_rotation, first.max_running,
            first.accepts, first.target, first.has_rule) == (
        "codex", "codex", True, 2, None, "headless", False)
    assert second.takes("check") and not second.takes("build")
    assert rotation.check(found) == []


@pytest.mark.parametrize("values, code", [
    ({"harness": "nope"}, "unknown-harness"),
    ({"colour": "red"}, "unknown-key"),
    ({"max_running": 0}, "bad-value"),
    ({"max_running": 21}, "bad-value"),
    ({"target": "terminal"}, "bad-value"),
    ({"accepts": []}, "bad-value"),
    ({"preset": "project.missing"}, "no-preset"),
    ({"preset": "codex-queue"}, "bad-value"),
    ({"limit": {"marks": [], "colour": 1}}, "unknown-key"),
    ({"wall_clock_s": 59}, "bad-value"),
    ({"wall_clock_s": 86401}, "bad-value"),
    ({"wall_clock_s": "4h"}, "bad-value"),
    ({"wall_clock_s": True}, "bad-value"),
])
def test_each_bad_entry_is_refused_by_its_code(values, code):
    write(FILE)
    found = presets.read()
    problems = rotation.check_entry(rotation.entry("codex", values), found)
    assert code in [p.code for p in problems]


def test_an_entrys_wall_clock_defaults_to_four_hours_and_takes_its_range():
    assert rotation.entry("codex", {}).wall_clock_s == 14400
    assert rotation.entry("codex", {"wall_clock_s": 60}).wall_clock_s == 60
    assert rotation.entry("codex", {"wall_clock_s": 86400}).as_json()["wall_clock_s"] == 86400
    assert rotation.parse_value("wall_clock_s", "900") == 900
    with pytest.raises(rotation.BadValue):
        rotation.parse_value("wall_clock_s", "4h")
    write(FILE)
    assert rotation.check_entry(rotation.entry("codex", {"wall_clock_s": 60}),
                                presets.read()) == []


def test_a_wall_clock_at_or_under_the_presets_run_limit_is_warned_not_refused(monkeypatch):
    # The pair alone: a Codex run limit turns would judge (run-limit-unreachable aside).
    from moxi_launcher import run_limit

    monkeypatch.setattr(run_limit, "unreachable", lambda harness, settings: None)
    write(FILE + "run_limit_s = 600\n")
    found = presets.read()
    for bound, codes in ((600, [("wall-clock-under-run-limit", "warning")]), (601, [])):
        item = rotation.entry("codex", {"preset": "project.codex-queue", "off_posture": True,
                                        "wall_clock_s": bound})
        assert [(p.code, p.level) for p in rotation.check_entry(item, found)] == codes
    assert rotation.run_limit_of(rotation.entry("codex", {}), found) is None


def test_a_preset_of_another_harness_or_off_posture_without_leave_is_refused():
    write(FILE)
    found = presets.read()
    other = rotation.check_entry(rotation.entry("claude", {"preset": "project.codex-queue"}),
                                 found)
    assert [p.code for p in other] == ["preset-harness"]
    off = rotation.check_entry(rotation.entry("codex", {"preset": "project.codex-queue"}),
                               found)
    assert [p.code for p in off] == ["off-posture-preset"]
    assert rotation.check_entry(rotation.entry(
        "codex", {"preset": "project.codex-queue", "off_posture": True}), found) == []


def test_an_entry_takes_a_preset_with_known_settings_content(tmp_path):
    given = tmp_path / "settings.json"
    given.write_text('{"apiKeyHelper": "helper"}', encoding="utf-8")
    write(f'[project.helper]\nharness = "claude"\nsettings = {json.dumps(str(given))}\n'
          f'\n[project.unknown]\nharness = "claude"\ncwd = {json.dumps(str(tmp_path))}\n'
          'settings = "missing.json"\n'
          '\n[rotation.claude]\npreset = "project.helper"\n')
    found = presets.read()
    [item] = rotation.entries(found)
    assert rotation.check_entry(item, found) == []
    assert rotation.off_posture_rows(found.projects["helper"], found.defaults,
                                     "claude") == []
    assert rotation.off_posture_rows(found.projects["unknown"], found.defaults,
                                     "claude") == []  # judged at the launch


def test_usage_checks_the_rule_and_its_absence_is_a_warning():
    write(FILE)
    found = presets.read()
    ruled = rotation.entry("codex", {"limit": {"marks": [{"window": "5h", "percent": 90}]}})
    bad = Usage(problems=["window '9h' is no window codex has"])
    [problem] = rotation.check_entry(ruled, found, check_rule=room.rule_checker(bad))
    assert (problem.code, problem.problem) == ("bad-rule", "window '9h' is no window codex has")
    [missing] = rotation.check_entry(ruled, found, check_rule=room.rule_checker(None))
    assert (missing.code, missing.level) == ("usage-missing", "warning")
    wrap_only = rotation.entry("codex", {"limit": {"wrap_marks": [{"window": "5h",
                                                                   "percent": 92}]}})
    assert wrap_only.has_rule


def test_a_cross_harness_plan_is_accepted_with_an_account_warning():
    write(FILE)
    found = presets.read()
    item = rotation.entry("opencode", {
        "limit": {"plan": "codex", "marks": [{"window": "5h", "percent": 90}]},
    })
    [problem] = rotation.check_entry(item, found, check_rule=lambda harness, rule: [])
    assert (problem.key, problem.code, problem.level) == (
        "limit.plan", "plan-account-unchecked", "warning")
    assert "same account's plan" in problem.problem
    assert "Moxi cannot inspect OpenCode's sign-in" in problem.problem
    assert "another account, an API key or another provider" in problem.hint


def test_usage_checks_an_entrys_account_even_without_a_limit_rule():
    write(FILE)
    found = presets.read()
    item = rotation.entry("claude", {"usage_account": "max"})
    assert item.as_json()["usage_account"] == "max"
    [problem] = rotation.check_entry(
        item, found, check_account=lambda harness, account: [
            f"{account} belongs to codex, not {harness}"])
    assert (problem.code, problem.key) == ("usage-account", "usage_account")
    [missing] = rotation.check_entry(
        item, found, check_account=lambda harness, account: (_ for _ in ()).throw(
            LookupError("usage missing")))
    assert (missing.code, missing.level) == ("usage-missing", "error")


def test_core_rows_refuse_unknown_and_conflicting_rotation_accounts(tmp_path):
    main = tmp_path / "accounts" / "main"
    backup = tmp_path / "accounts" / "backup"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main)},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(backup), "default": True},
    ], by="test")
    write('[seat.main]\nharness = "claude"\naccount = "main"\n')
    found = presets.read()
    unknown = rotation.check_entry(
        rotation.entry("claude", {"usage_account": "missing"}), found)
    assert [(problem.key, problem.code) for problem in unknown] == [
        ("usage_account", "usage-account")]
    conflict = rotation.check_entry(rotation.entry(
        "claude", {"usage_account": "backup", "preset": "seat.main"}), found)
    assert ("usage_account", "account-conflict") in [
        (problem.key, problem.code) for problem in conflict]
    same = rotation.check_entry(rotation.entry(
        "claude", {"usage_account": "main", "preset": "seat.main"}), found)
    assert not [problem for problem in same if problem.code in
                ("usage-account", "account-conflict")]


def test_an_unlisted_account_applies_when_unknown_over_no_readings():
    waiting = room.no_readings("claude", {"marks": [{"window": "5h", "percent": 90}]},
                               account="unlisted")
    going = room.no_readings(
        "claude", {"marks": [{"window": "5h", "percent": 90}],
                   "when_unknown": "go"}, account="unlisted")
    assert (waiting.has_room, waiting.wrap, waiting.reason) == (
        False, False, "unavailable")
    assert (going.has_room, going.wrap, going.reason) == (True, False, "unavailable")


def test_presets_set_and_remove_rotation_keep_every_other_byte(capsys):
    write(FILE)
    assert cli.main(["presets", "set", "rotation", "codex", "preset=project.codex-queue",
                     "off_posture=true", "max_running=2", "accepts=check,trial",
                     "limit.plan=codex",
                     "limit.marks=[{ window = \"5h\", percent = 90 }]",
                     "limit.when_unknown=go"]) == 0
    assert "rotation.codex: made" in capsys.readouterr().out
    text = presets.path().read_text()
    assert text.startswith(FILE)
    assert ('limit = {plan = "codex", marks = [{window = "5h", percent = 90}], '
            'when_unknown = "go"}') in text or "limit = { plan" in text, text
    [item] = rotation.entries(presets.read())
    assert (item.preset, item.off_posture, item.max_running, item.accepts) == (
        "project.codex-queue", True, 2, ("check", "trial"))
    assert dict(item.limit) == {"plan": "codex",
                                "marks": [{"window": "5h", "percent": 90}],
                                "when_unknown": "go"}
    assert cli.main(["presets", "set", "rotation", "codex", "target=slot", "--unset",
                     "limit.when_unknown"]) == 0
    [item] = rotation.entries(presets.read())
    assert dict(item.limit) == {"plan": "codex",
                                "marks": [{"window": "5h", "percent": 90}]}
    assert item.target == "slot"
    capsys.readouterr()
    assert cli.main(["presets", "list"]) == 0
    assert "rotation.codex" in capsys.readouterr().out
    assert cli.main(["presets", "show", "rotation.codex", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["max_running"] == 2
    assert cli.main(["presets", "remove", "rotation", "codex"]) == 0
    assert presets.path().read_text().rstrip() == FILE.rstrip()


# -- what a lane takes off the lists -----------------------------------------------------------

#: Two project presets and a seat of one harness, none of them named by a lane yet.
LANES = """\
[project.codex-queue]
harness = "codex"

[project.other]
harness = "codex"

[seat.runner]
harness = "codex"
"""
GONE = ("project.codex-queue is no longer listed on Home, in the launch box or in All agents: "
        "a lane uses it. To keep it there: moxi launcher presets set project codex-queue "
        "listed=true")
BACK = ("project.codex-queue is listed again on Home, in the launch box and in All agents: no "
        "lane uses it now")


def said(argv, capsys) -> tuple[int, list[str]]:
    code = cli.main(argv)
    return code, capsys.readouterr().out.splitlines()


def test_setting_a_lane_says_which_setup_left_the_lists_and_how_to_keep_it(capsys):
    write(LANES)
    code, lines = said(["presets", "set", "rotation", "codex", "preset=project.codex-queue"],
                       capsys)
    assert code == 0
    assert lines == ["rotation.codex: made", GONE]
    assert not presets.read().is_listed("project", "codex-queue")


def test_repointing_a_lane_says_what_left_and_what_came_back(capsys):
    write(LANES)
    said(["presets", "set", "rotation", "codex", "preset=project.codex-queue"], capsys)
    code, lines = said(["presets", "set", "rotation", "codex", "preset=project.other"], capsys)
    assert code == 0
    assert lines == [
        "rotation.codex: changed",
        "project.other is no longer listed on Home, in the launch box or in All agents: a "
        "lane uses it. To keep it there: moxi launcher presets set project other listed=true",
        BACK]
    code, lines = said(["presets", "set", "rotation", "codex", "preset=seat.runner"], capsys)
    assert lines[1].startswith("seat.runner is no longer listed") and lines[1].endswith(
        "moxi launcher presets set seat runner listed=true")
    assert lines[2].startswith("project.other is listed again")


def test_removing_a_lane_says_which_setup_is_listed_again(capsys):
    write(LANES)
    said(["presets", "set", "rotation", "codex", "preset=project.codex-queue"], capsys)
    code, lines = said(["presets", "remove", "rotation", "codex"], capsys)
    assert code == 0 and lines == ["rotation.codex: removed", BACK]
    assert presets.read().is_listed("project", "codex-queue")


@pytest.mark.parametrize("change", [
    ["max_running=2"], ["in_rotation=false"], ["accepts=check"],
], ids=["max-running", "out-of-rotation", "accepts"])
def test_a_change_of_a_lane_that_moves_no_list_prints_neither(capsys, change):
    write(LANES)
    said(["presets", "set", "rotation", "codex", "preset=project.codex-queue"], capsys)
    code, lines = said(["presets", "set", "rotation", "codex", *change], capsys)
    assert code == 0 and lines == ["rotation.codex: changed"]


@pytest.mark.parametrize("listed", ["true", "false"])
def test_a_lane_on_a_setup_with_its_own_listed_moves_no_list(capsys, listed):
    write(LANES.replace('[project.other]\nharness = "codex"\n',
                        f'[project.other]\nharness = "codex"\nlisted = {listed}\n'))
    code, lines = said(["presets", "set", "rotation", "codex", "preset=project.other"], capsys)
    assert code == 0 and lines == ["rotation.codex: made"]
    code, lines = said(["presets", "remove", "rotation", "codex"], capsys)
    assert code == 0 and lines == ["rotation.codex: removed"]


def test_the_json_of_setting_and_removing_a_lane_names_both_lists(capsys):
    write(LANES)
    code, lines = said(["presets", "set", "rotation", "codex", "preset=project.codex-queue",
                        "--json"], capsys)
    made = json.loads("\n".join(lines))
    assert (made["unlisted"], made["listed_again"]) == (["project.codex-queue"], [])
    code, lines = said(["presets", "set", "rotation", "codex", "preset=project.other",
                        "--json"], capsys)
    moved = json.loads("\n".join(lines))
    assert (moved["unlisted"], moved["listed_again"]) == (["project.other"],
                                                          ["project.codex-queue"])
    code, lines = said(["presets", "set", "rotation", "codex", "max_running=3", "--json"],
                       capsys)
    kept = json.loads("\n".join(lines))
    assert (kept["unlisted"], kept["listed_again"]) == ([], [])
    code, lines = said(["presets", "remove", "rotation", "codex", "--json"], capsys)
    gone = json.loads("\n".join(lines))
    assert gone["name"] == "codex" and gone["preset"] == "project.other"
    assert (gone["unlisted"], gone["listed_again"]) == ([], ["project.other"])


def test_a_save_that_changes_nothing_moves_no_list(capsys):
    write(LANES)
    said(["presets", "set", "rotation", "codex", "preset=project.codex-queue"], capsys)
    saved = rotation.save("codex", {"preset": "project.codex-queue"})
    assert not saved.changed and saved.listing == rotation.Listing()


def test_presets_set_rotation_refuses_an_error_and_writes_nothing(capsys):
    write(FILE)
    assert cli.main(["presets", "set", "rotation", "codex", "max_running=40"]) != 0
    assert presets.path().read_text() == FILE


def test_presets_check_lists_an_entrys_problems(capsys):
    write(FILE + "\n[rotation.nope]\n")
    assert cli.main(["presets", "check"]) != 0
    assert "[unknown-harness]" in capsys.readouterr().out


# -- the room question --------------------------------------------------------------------

RULE = {"marks": [{"window": "5h", "percent": 90}], "wrap_marks": [{"window": "5h",
                                                                     "percent": 92}]}


def test_no_rule_asks_usage_and_holds_only_on_signed_out():
    usage = Usage()
    assert room.ask("codex", {}, api=usage) == room.NO_RULE
    assert room.ask("codex", {"when_unknown": "go"}, api=usage) == room.NO_RULE
    assert usage.asked == [("codex", {}), ("codex", {})]

    # A usage-percentage hold does not hold an entry with no marks.
    at_mark = Usage(answer={"has_room": False, "wrap": True, "reason": "at-mark",
                            "why": "5h at 93%"})
    assert room.ask("claude", None, api=at_mark) == room.NO_RULE
    assert room.ask("claude", None, api=None) == room.NO_RULE
    assert room.ask("claude", None, api=Usage(raises=ValueError("boom"))) == room.NO_RULE

    signed_out = Usage(answer={"has_room": False, "wrap": False, "reason": "signed-out",
                               "why": "Main (main) is signed out, so there is no room."})
    answer = room.ask("claude", None, usage_account="main", api=signed_out)
    assert (answer.has_room, answer.wrap, answer.reason) == (False, False, "signed-out")
    assert "signed out" in answer.why


def test_a_rule_is_passed_unchanged_and_the_answer_read():
    usage = Usage(answer={"has_room": False, "wrap": True, "reason": "at-mark",
                          "why": "5h at 93%", "window": "5h", "used_percent": 93,
                          "room_at": "2026-11-29T12:00:00Z"})
    answer = room.ask("codex", RULE, api=usage)
    assert usage.asked == [("codex", RULE)]
    assert (answer.has_room, answer.wrap, answer.reason, answer.room_at) == (
        False, True, "at-mark", "2026-11-29T12:00:00Z")


def test_usage_missing_raising_or_slow_is_no_room_and_no_wrap():
    missing = room.ask("codex", RULE, api=None)
    assert (missing.has_room, missing.wrap, missing.reason) == (False, False,
                                                                 "usage-missing")
    raised = room.ask("codex", RULE, api=Usage(raises=ValueError("bad rule")))
    assert (raised.has_room, raised.wrap, raised.reason) == (False, False, "usage-error")
    slow = room.ask("codex", RULE, api=Usage(sleep_s=2), timeout_s=0.2)
    assert (slow.has_room, slow.reason) == (False, "usage-error")


def test_with_no_interface_named_usage_reads_missing(monkeypatch):
    monkeypatch.setattr(room, "USAGE_INTERFACE", None)
    assert room.usage_api() is None
    assert room.ask("codex", RULE).reason == "usage-missing"


def test_at_limit_asks_a_full_rule_over_usages_windows():
    usage = Usage(answer={"has_room": False, "reason": "at-mark"})
    assert room.at_limit("codex", api=usage)
    assert usage.asked == [("codex", {"marks": [{"window": "5h", "percent": 100},
                                                {"window": "7d", "percent": 100}],
                                      "when_unknown": "wait"})]
    assert not room.at_limit("codex", api=Usage(answer={"reason": "under"}))
    assert not room.at_limit("codex", api=None)


def test_wrap_marks_no_steer_can_reach_are_warned_of(monkeypatch):
    rule = ("\n[rotation.{name}.limit]\nwrap_marks = [{{ window = \"5h\", percent = 92 }}]\n")
    write("\n[rotation.codex]\n" + rule.format(name="codex")
          + "\n[rotation.grok]\n" + rule.format(name="grok"))
    found = presets.read()
    monkeypatch.setattr(presets, "_host_installed", lambda: False)

    def codes_of(name, links):
        item = next(e for e in rotation.entries(found) if e.name == name)
        return [p.code for p in rotation.check_entry(item, found,
                                                     available=lambda m: m in links)]

    assert "wrap-unreachable" in codes_of("codex", {"turns"})
    assert "wrap-unreachable" in codes_of("grok", {"turns"})
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    # Beside a turns that gives no reason, whatever Python's Unix sockets.
    monkeypatch.setattr(presets, "unix_sockets", lambda: False)
    assert "wrap-unreachable" not in codes_of("codex", {"turns"})
    assert "wrap-unreachable" in codes_of("codex", set())
    # Beside an older turns where Python has none, the headless host can't run.
    monkeypatch.setattr(presets, "headless_without_sockets", lambda: True)
    assert "wrap-unreachable" in codes_of("codex", {"turns"})


TOO_OLD = "it needs Codex 0.172.0 or later on Windows, and this one is 0.150.0"


def test_a_codex_run_turns_host_cant_start_here_is_unreachable_with_the_reason(
        monkeypatch):
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "codex_host_refusal", lambda: TOO_OLD)
    assert rotation.steer_unreachable("codex", "headless", available=lambda m: True) == (
        f"turns' Codex host can't start here ({TOO_OLD}), so a headless Codex run is "
        "codex exec")
    assert "not under turns" in rotation.steer_unreachable("codex", "slot",
                                                           available=lambda m: True)
    assert rotation.steer_unreachable("claude", "headless", available=lambda m: True) \
        is None


def test_a_headless_codex_run_beside_an_older_turns_without_unix_sockets_is_unreachable(
        monkeypatch):
    """A turns with no `codex_host_refusal` can't run a headless host where Python has no
    Unix sockets, so the run is codex exec, which no steer reaches."""
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "headless_without_sockets", lambda: True)
    assert rotation.steer_unreachable("codex", "headless", available=lambda m: True) == (
        "turns' Codex host can't run a headless launch here (this system has no Unix "
        "sockets for it), so a headless Codex run is codex exec")
    assert rotation.steer_unreachable("codex", "slot", available=lambda m: True) is None


def test_a_codex_run_is_reached_beside_a_turns_with_no_reason_without_unix_sockets(
        monkeypatch):
    """Python with no Unix sockets, as on Windows: a steer reaches a queued headless or
    slot run, and the queue's note says nothing against its `wrap_marks`."""
    from types import SimpleNamespace

    from moxi_launcher import tick

    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "unix_sockets", lambda: False)
    for target in ("headless", "slot"):
        assert rotation.steer_unreachable("codex", target, available=lambda m: True) is None
    entry = SimpleNamespace(harness="codex", target="headless", preset=None,
                            limit={"wrap_marks": [{"window": "5h", "percent": 92}]})
    assert tick.wrap_marks_note(entry, links=frozenset({"turns"}),
                                host="/env/bin/moxi-turns-codex-host") is None

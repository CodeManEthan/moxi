"""`declare.names`: the name patterns `moxi launcher declare` holds a name to. A name no
pattern matches is refused, a name that opens a lane no seat has needs a pointer, the
patterns are checked when set, and an empty setting checks no name."""

from __future__ import annotations

import json

import pytest
from moxi import config
from moxi import exit as codes
from moxi.paths import Layout

from moxi_launcher import cli, declare, name_patterns, presets, settings, store

#: A four-rule naming shape, written as config: a lead is a standing seat (with one
#: catch-all lead), a new lane needs a pointer, a second agent is the lane's helper then
#: numbered workers, and a one-off with no lane is the catch-all helper.
FOUR_RULES = ["<lane:new>-lead", "moxi-lead", "<lane>-helper", "<lane>-worker-<n>",
              "moxi-helper"]
#: The seats a made-up fleet stands up.
SEATS = ("ops-lead", "web-ui-lead", "infra-lead")


def rows():
    conn = store.connect()
    try:
        return store.declarations_log(conn)
    finally:
        conn.close()


def declared(name, *, names, seats=SEATS, new_name="note", **kwargs):
    return declare.declare(name, owner="none", kind="one-off", comms=False, rules=(),
                           new_name=new_name, names=names,
                           seats=lambda: {s: object() for s in seats}, **kwargs)


# -- the patterns --------------------------------------------------------------------------


@pytest.mark.parametrize("pattern", ["ops-lead", "<lane>-helper", "<lane:new>-lead",
                                     "<lane>-worker-<n>", "build-<n>", "<n>-<lane>@team"])
def test_a_pattern_of_the_shape_reads(pattern):
    assert name_patterns.problem(pattern) is None


@pytest.mark.parametrize(("pattern", "says"), [
    ("", "empty"),
    ("ops lead", "space"),
    ("<team>-lead", "holds <team>"),
    ("<lane>-<lane>", "more than once"),
    ("<lane>-worker-<n>-<n>", "more than once"),
    ("<lane:new>-<lane>", "both"),
    ("<lane-lead", "opens no placeholder"),
    ("lane>-lead", "opens no placeholder"),
])
def test_a_pattern_of_another_shape_is_named(pattern, says):
    assert says in name_patterns.problem(pattern)


def test_the_lanes_are_what_the_lane_opening_patterns_match_in_the_seats():
    assert name_patterns.lanes(FOUR_RULES, ("ops-lead", "web-ui-lead", "notes", "x-helper")) \
        == {"ops", "web-ui"}
    assert name_patterns.lanes(["<lane>-lead", "<lane>-helper"], ("ops-lead",)) == set()


def test_n_is_a_positive_whole_number_with_no_leading_zero():
    for name, admitted in (("ops-worker-1", True), ("ops-worker-12", True),
                           ("ops-worker-0", False), ("ops-worker-01", False),
                           ("ops-worker-", False), ("ops-worker-x", False)):
        assert name_patterns.match(name, ["<lane:new>-lead", "<lane>-worker-<n>"],
                                   ("ops-lead",)).admitted is admitted, name
    # With no seat there is no lane.
    assert not name_patterns.match("ops-worker-1", ["<lane:new>-lead", "<lane>-worker-<n>"],
                                   ()).admitted


def test_a_literal_pattern_is_matched_whole_and_by_case():
    for name in ("moxi-lead", "moxi-leads", "xmoxi-lead", "Moxi-lead"):
        assert name_patterns.match(name, ["moxi-lead"], ()).admitted is (name == "moxi-lead")


def test_a_name_with_a_scope_is_matched_whole():
    patterns = ["<lane:new>-lead", "<lane>-helper"]
    assert name_patterns.match("ops-helper", patterns, ("ops-lead",)).admitted
    assert not name_patterns.match("ops-helper@a", patterns, ("ops-lead",)).admitted
    assert name_patterns.match("ops-helper@a", [*patterns, "<lane>-helper@a"],
                               ("ops-lead",)).admitted


def test_a_seated_lane_wins_over_a_new_lane_and_the_first_admitting_pattern_is_named():
    found = name_patterns.match("ops-lead", FOUR_RULES, SEATS)
    assert found.pattern == "<lane:new>-lead" and found.new_lane is None
    found = name_patterns.match("docs-lead", FOUR_RULES, SEATS)
    assert found.pattern is None and found.new_lane == ("<lane:new>-lead", "docs")
    assert found.tried == tuple(FOUR_RULES)


# -- declare ------------------------------------------------------------------------------


def test_with_no_patterns_no_name_is_checked():
    done = declared("helper-anything", names=[])
    assert done.pattern is None and not any(line.startswith("  pattern:")
                                            for line in done.lines)
    assert done.data["pattern"] is None and rows() == [done.row]


def test_a_name_no_pattern_matches_is_refused_naming_each_pattern_and_nothing_recorded():
    with pytest.raises(declare.NoNamePattern) as caught:
        declared("planner", names=["<lane>-helper", "solo-<n>"])
    refusal = caught.value
    assert refusal.exit_code == codes.REFUSED and refusal.code == "no-name-pattern"
    assert refusal.tried == ("<lane>-helper", "solo-<n>")
    assert str(refusal) == ("planner matches none of the names declare.names admits: "
                            "<lane>-helper, solo-<n>; declare a name one of those patterns "
                            "admits")
    assert rows() == []


def test_the_admitting_pattern_is_printed_and_kept_in_the_json():
    done = declared("ops-worker-3", names=FOUR_RULES)
    assert "  pattern: <lane>-worker-<n>" in done.lines
    assert done.lines.index("  pattern: <lane>-worker-<n>") < done.lines.index(
        "  kind: one-off")
    assert done.data["pattern"] == "<lane>-worker-<n>" and done.data["new_lane"] is None


@pytest.mark.parametrize("new_name", ["note", "approval"])
def test_a_new_lane_needs_a_pointer_whatever_the_new_name_rule_says(new_name):
    with pytest.raises(declare.NewLane) as caught:
        declared("docs-lead", names=FOUR_RULES, new_name=new_name)
    refusal = caught.value
    assert refusal.exit_code == codes.REFUSED and refusal.code == "new-lane"
    assert (refusal.pattern, refusal.lane) == ("<lane:new>-lead", "docs")
    assert str(refusal) == (
        "docs-lead opens the lane docs (<lane:new>-lead), and no seat in presets.toml "
        "has that lane yet; a new lane needs --approved POINTER (comms:<id> or "
        "<session>@<UTC time>) naming where it was agreed")
    assert rows() == []


def test_a_new_lane_with_a_pointer_gets_the_mark_and_a_line_naming_the_lane():
    done = declared("docs-lead", names=FOUR_RULES, approved="comms:77")
    assert "  pattern: <lane:new>-lead, opening the new lane docs" in done.lines
    assert done.data["new_lane"] == "docs" and done.row.approved == "comms:77"


def test_a_lane_a_seat_has_needs_no_pointer_for_its_lead():
    done = declared("infra-lead", names=FOUR_RULES)
    assert done.new_lane is None and done.row.approved is None


def test_a_pattern_without_the_new_lane_placeholder_never_opens_a_lane():
    with pytest.raises(declare.NoNamePattern):
        declared("docs-helper", names=FOUR_RULES, approved="comms:77")


def test_the_pattern_check_comes_before_comms_is_asked():
    asked = []

    def identity_state(name, scope=None):
        asked.append(name)
        raise AssertionError("comms asked")

    with pytest.raises(declare.NoNamePattern):
        declare.declare("planner", owner="none", kind="lead", rules=(), new_name="note",
                        names=["<lane>-helper"], seats=lambda: {},
                        comms=type("Api", (), {"identity_state": staticmethod(
                            identity_state), "DaemonError": OSError})())
    assert asked == []


def test_the_patterns_come_from_the_setting_and_the_seats_from_the_presets_file():
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[seat.ops-lead]\nharness = "claude"\n')
    config.set_value("launcher", "declare.names", ["<lane:new>-lead", "<lane>-helper"],
                     by="test")
    assert settings.current()["declare.names"] == ["<lane:new>-lead", "<lane>-helper"]
    done = declare.declare("ops-helper", owner="none", kind="one-off", comms=False)
    assert done.pattern == "<lane>-helper"
    with pytest.raises(declare.NoNamePattern):
        declare.declare("infra-helper", owner="none", kind="one-off", comms=False)


def test_the_setting_ships_empty():
    assert settings.schema().keys["declare.names"].default == []


# -- the setting's check -----------------------------------------------------------------


def test_setting_a_pattern_of_another_shape_is_refused_and_the_file_kept():
    with pytest.raises(config.ConfigError) as caught:
        config.set_value("launcher", "declare.names", ["<team>-lead"], by="test")
    assert caught.value.key == "declare.names" and "<team>" in caught.value.problem
    assert settings.current()["declare.names"] == []
    config.set_value("launcher", "declare.names", ["<lane>-helper"], by="test")
    with pytest.raises(config.ConfigError):
        config.add_item("launcher", "declare.names", "<lane> helper", by="test")
    assert settings.current()["declare.names"] == ["<lane>-helper"]


def test_a_hand_edited_pattern_of_another_shape_is_a_bad_config_refusal(monkeypatch,
                                                                         capsys):
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[declare]\nnames = ["<team>-lead"]\n')
    assert cli.main(["declare", "ops-lead", "--owner", "none", "--kind", "lead"]) == 2
    seen = capsys.readouterr()
    assert seen.out == "" and "[bad-config]" in seen.err and "declare.names" in seen.err
    assert rows() == []


# -- the command, under a four-rule shape --------------------------------------------------


@pytest.fixture
def four_rules(monkeypatch):
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("".join(f'[seat.{seat}]\nharness = "claude"\n\n' for seat in SEATS))
    config.set_value("launcher", "declare.names", FOUR_RULES, by="test")


def run(capsys, *argv):
    code = cli.main(["declare", *argv, "--owner", "none", "--kind", "one-off", "--json"])
    seen = capsys.readouterr()
    return code, seen.out, seen.err


@pytest.mark.parametrize("name", ["ops-lead", "web-ui-lead", "moxi-lead", "ops-helper",
                                  "web-ui-helper", "infra-worker-1", "ops-worker-12",
                                  "moxi-helper"])
def test_the_four_rule_shape_admits_fleet_style_names(four_rules, capsys, name):
    code, out, _ = run(capsys, name)
    assert code == codes.OK and json.loads(out)["pattern"] in FOUR_RULES


@pytest.mark.parametrize(("name", "code"), [
    ("time-format-lead", "new-lane"),
    ("helper-moxi", "no-name-pattern"),
    ("x-worker-0", "no-name-pattern"),
    ("ops-worker-0", "no-name-pattern"),
    ("time-format-helper", "no-name-pattern"),
    ("ops-builder", "no-name-pattern"),
])
def test_the_four_rule_shape_refuses_names_off_the_rule(four_rules, capsys, name, code):
    exit_code, out, err = run(capsys, name)
    assert exit_code == codes.REFUSED and out == "" and f"[{code}]" in err
    assert rows() == []


def test_under_the_four_rule_shape_a_new_lane_takes_a_pointer(four_rules, capsys):
    code, out, _ = run(capsys, "time-format-lead", "--approved", "planner@2026-11-26T14:05Z")
    data = json.loads(out)
    assert code == codes.OK and data["new_lane"] == "time-format"
    assert data["approved"] == "planner@2026-11-26T14:05Z"

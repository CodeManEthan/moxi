"""Child presets: where one comes from (the user's file, a module's shipped file, two
modules shipping one name), `from`, the key checks and every refusal, the layers a launch
resolves them over, what the launch row records, and `presets` listing and showing them."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as codes

from moxi_launcher import catalog, children, cli, presets
from moxi_launcher.presets import Request


def write(text: str) -> Path:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def every(_name: str) -> bool:
    return True


#: A reporting child runs as a fork in a slot, held until its report.
RUNS = {"target": ["slot"], "trigger": "prompt-submit", "hold": "until-report",
        "delivery": "with-prompt", "lifetime": "until-report",
        "report": {"to": "parent"}}


def check(values, *, harness="claude", available=every, conditions=every, briefs=every,
          **kw):
    return children.check_child("probe", values, harness, available=available,
                                conditions=conditions, briefs=briefs, **kw)


def refused(values, **kw) -> children.ChildRefused:
    with pytest.raises(children.ChildRefused) as caught:
        check(values, **kw)
    return caught.value


@pytest.fixture
def shipping(tmp_path, monkeypatch):
    """Make modules that ship child presets: `ship(module, text)` writes a package holding
    `presets.toml` and returns its entry; `group(*entries)` stands them in for the
    installed modules' group."""
    root = tmp_path / "shipped"
    root.mkdir()
    monkeypatch.syspath_prepend(str(root))

    def ship(module: str, text: str):
        package = f"fake_ship_{module}"
        (root / package).mkdir()
        (root / package / "__init__.py").write_text("", encoding="utf-8")
        (root / package / "presets.toml").write_text(text, encoding="utf-8")
        sys.modules.pop(package, None)
        return SimpleNamespace(module=module, name=module, target=f"{package}:presets.toml")

    def group(*entries):
        monkeypatch.setattr(children, "_module_entries",
                            lambda given: list(given) if given is not None else list(entries))

    return SimpleNamespace(ship=ship, group=group)


# -- where one comes from ------------------------------------------------------------------

def test_a_module_ships_a_child_preset_and_it_is_named_by_its_module(shipping):
    shipping.group(shipping.ship("memory", '[child.recall]\nstart = "fork"\n'))
    cat = children.Catalogue.of({})
    assert cat.names() == ["recall"]
    assert cat.saved("recall").origin == "memory"
    assert dict(cat.saved("recall").values) == {"start": "fork"}


def test_shipped_returns_active_presets_and_conflicts(shipping):
    active = shipping.ship("memory", '[child.recall]\nstart = "fork"\n')
    retired = shipping.ship("notes", '[child.old]\nretired = "Make your own."\n')
    by_name, conflicts = children.shipped([active, retired])
    assert set(by_name) == {"recall"}
    assert conflicts == {}


def test_a_module_retired_marker_is_hidden_and_refused_with_its_text(shipping):
    migration = "Copy the old keys into a child preset of your own."
    shipping.group(shipping.ship("memory", f'[child.recall]\nretired = "{migration}"\n'))
    cat = children.Catalogue.of({})
    assert cat.names() == []
    with pytest.raises(children.ChildRefused) as caught:
        cat.saved("recall")
    assert caught.value.code == "retired-child"
    assert caught.value.child == "recall"
    assert caught.value.problem == "child preset 'recall' was retired by memory"
    assert caught.value.hint == migration


def test_the_users_table_of_a_retired_name_replaces_the_marker(shipping):
    shipping.group(shipping.ship("memory", '[child.recall]\nretired = "Make your own."\n'))
    cat = children.Catalogue.of({"recall": {"brief": "Look."}})
    assert cat.names() == ["recall"]
    saved = cat.saved("recall")
    assert saved.origin == children.USER and dict(saved.values) == {"brief": "Look."}


def test_a_name_two_modules_ship_is_refused_for_both(shipping):
    shipping.group(shipping.ship("memory", "[child.recall]\n"),
                   shipping.ship("notes", "[child.recall]\n"))
    cat = children.Catalogue.of({})
    with pytest.raises(children.ChildRefused) as caught:
        cat.saved("recall")
    assert caught.value.code == "child-conflict"
    assert "memory and notes" in caught.value.problem


def test_an_active_and_retired_claim_of_one_name_is_a_conflict(shipping):
    shipping.group(shipping.ship("memory", '[child.recall]\nretired = "Make your own."\n'),
                   shipping.ship("notes", "[child.recall]\n"))
    cat = children.Catalogue.of({})
    assert cat.names() == ["recall"]
    with pytest.raises(children.ChildRefused) as caught:
        cat.saved("recall")
    assert caught.value.code == "child-conflict"
    assert "memory and notes" in caught.value.problem


def test_the_users_table_of_a_shipped_name_replaces_it_whole(shipping):
    shipping.group(shipping.ship("memory", '[child.recall]\nstart = "fork"\nbrief = "x"\n'))
    cat = children.Catalogue.of({"recall": {"trigger": "none"}})
    saved = cat.saved("recall")
    assert saved.origin == children.USER and dict(saved.values) == {"trigger": "none"}


def test_the_users_table_settles_a_name_two_modules_ship(shipping):
    shipping.group(shipping.ship("memory", "[child.recall]\n"),
                   shipping.ship("notes", "[child.recall]\n"))
    assert children.Catalogue.of({"recall": {}}).saved("recall").origin == children.USER


def test_a_shipped_file_that_does_not_read_is_skipped(shipping, caplog):
    shipping.group(shipping.ship("memory", "not toml ["),
                   SimpleNamespace(module="gone", name="gone", target="no_such_pkg:x.toml"),
                   shipping.ship("notes", '[child.keep]\n'))
    assert children.Catalogue.of({}).names() == ["keep"]
    assert "memory" in caplog.text and "gone" in caplog.text


def test_an_unknown_name_is_refused():
    with pytest.raises(children.ChildRefused) as caught:
        children.Catalogue.of({}, entries=()).saved("nobody")
    assert caught.value.code == "unknown-child"


# -- from ----------------------------------------------------------------------------------

def test_from_takes_the_named_presets_keys_under_its_own_report_key_by_key():
    cat = children.Catalogue.of({
        "base": {"start": "fork", "brief": "b", "report": {"to": "parent", "tries": 5}},
        "kid": {"from": "base", "brief": "k", "report": {"to": "none"}}}, entries=())
    got = dict(cat.resolved("kid").values)
    assert got == {"start": "fork", "brief": "k", "report": {"to": "none", "tries": 5}}


@pytest.mark.parametrize("tables, problem", [
    ({"a": {"from": "a"}}, "starts from itself"),
    ({"a": {"from": "b"}, "b": {"from": "c"}, "c": {}}, "one preset only"),
    ({"a": {"from": 3}}, "is not a name"),
])
def test_a_bad_from_is_refused(tables, problem):
    with pytest.raises(children.ChildRefused) as caught:
        children.Catalogue.of(tables, entries=()).resolved("a")
    assert caught.value.code == "child-key" and problem in caught.value.problem


def test_from_a_name_nobody_ships_is_refused_unknown():
    with pytest.raises(children.ChildRefused) as caught:
        children.Catalogue.of({"a": {"from": "nobody"}}, entries=()).resolved("a")
    assert caught.value.code == "unknown-child"
    assert caught.value.child == "a" and "nobody" in caught.value.problem


def test_from_a_retired_marker_has_the_modules_text_and_copy_remedy(shipping):
    migration = "Make a child preset of your own."
    shipping.group(shipping.ship("memory", f'[child.old]\nretired = "{migration}"\n'))
    write('[child.mine]\nfrom = "old"\n')
    with pytest.raises(children.ChildRefused) as caught:
        children.Catalogue.of(presets.read().children).resolved("mine")
    assert caught.value.code == "retired-child" and caught.value.child == "mine"
    assert caught.value.problem == "child preset 'old' was retired by memory"
    assert caught.value.hint.startswith(migration)
    assert "copy the keys child.mine took from child.old" in caught.value.hint
    assert "then remove from" in caught.value.hint

    problems = [problem for problem in presets.check(available=every)
                if problem.code == "retired-child"]
    assert len(problems) == 1
    assert problems[0].where == "child.mine" and problems[0].child == "mine"
    assert problems[0].hint == caught.value.hint


# -- the key checks ------------------------------------------------------------------------

def test_a_child_that_runs_resolves_every_key():
    got = check(RUNS)
    assert got.settings["start"] == "fork" and got.settings["hold_cap_s"] == 120
    assert got.settings["report"]["tries"] == 3 and got.settings["report"]["to"] == "parent"
    assert got.settings["rows"] == {} and got.name == "probe"


def test_a_child_with_no_report_need_not_set_its_delivery():
    got = check({"target": ["slot"], "lifetime": "until-report"})
    assert got.settings["delivery"] == "while-running"


@pytest.mark.parametrize("values, problem", [
    ({"colour": "red"}, "no key a child takes"),
    ({"report": {"colour": 1}}, "report.colour is no key"),
    ({"report": "parent"}, "report must be a table"),
    ({"hold_s": 0}, "hold_s must be 1 to 600"),
    ({"hold_cap_s": "60"}, "must be a whole number"),
    ({"hold_s": True}, "must be a whole number"),
    ({"start": "spawn"}, "start must be one of fork, fresh"),
    ({"target": []}, "must be a list of slot, headless"),
    ({"target": ["slot", "moon"]}, "must be a list of slot, headless"),
    ({"requires": "comms"}, "must be a list of text"),
    ({"report": {"deliver_nothing_found": "no"}}, "must be true or false"),
    ({"report": {"tries": 11}}, "must be 1 to 10"),
    ({"brief": "a", "brief_from": "memory.recall"}, "set two ways"),
    ({"brief_from": "recall"}, "must be <module>.<name>"),
    ({"context": "none"}, "a fork takes no context:"),
    ({"context_turns": 3}, "a fork takes no context_turns:"),
    ({**RUNS, "report": {"to": "none"}}, "a hold until the report needs a report"),
    ({**RUNS, "name": "Sub-1"}, "can't be a comms sender's word"),
])
def test_a_bad_key_is_refused(values, problem):
    got = refused({**RUNS, **values})
    assert got.code == "child-key" and problem in got.problem, got.problem
    assert got.row == "child.probe"


def test_a_fork_refuses_each_context_key_it_sets_and_not_one_it_leaves_unset():
    problems = children.check_child_problems(
        "probe", {**RUNS, "context": "prompt", "context_turns": 4}, "claude",
        available=every, conditions=every)
    assert [(p.code, p.hint) for p in problems] == [
        ("child-key", 'drop context, or set start = "fresh"'),
        ("child-key", 'drop context_turns, or set start = "fresh"')]
    assert all("carries the session's own conversation" in p.problem for p in problems)
    assert check(RUNS).settings["context_turns"] == 3
    fresh = check({**RUNS, "start": "fresh", "context_turns": 4})
    assert fresh.settings["context_turns"] == 4


def test_show_lists_the_keys_a_fork_leaves_unused_and_none_for_a_fresh_child(shipping):
    shipping.group()
    write('[child.fork]\nbrief = "look"\n\n[child.fresh]\nstart = "fresh"\n')
    cat = children.Catalogue.of(presets.read().children)
    assert children.show(cat, "fork")["unused"] == sorted(children.FORK_UNUSED) \
        == ["context", "context_turns"]
    assert children.show(cat, "fresh")["unused"] == []


def test_a_catalog_row_a_fork_owns_is_taken():
    assert catalog.row("claude", "slot").fork == "own"
    assert check({**RUNS, "slot": "side"}).settings["rows"] == {"slot": "side"}


def test_a_fork_setting_a_copied_row_is_refused():
    copied = catalog.row("claude", "model")
    assert copied is not None and copied.fork != "own"
    got = refused({**RUNS, "model": "opus"})
    assert got.code == "child-fork-row" and "model" in got.problem


def test_a_fresh_child_takes_a_copied_row():
    child = check({**RUNS, "start": "fresh", "model": "opus"})
    assert child.settings["rows"]


def test_a_bad_catalog_row_value_is_refused_naming_the_row():
    got = refused({**RUNS, "start": "fresh", "model": 3})
    assert got.code == "child-key" and got.problem.startswith("model")


def test_a_child_that_lives_with_its_parent_is_taken():
    child = check({**RUNS, "lifetime": "with-parent"})
    assert child.settings["lifetime"] == "with-parent"
    assert check({k: v for k, v in RUNS.items() if k != "lifetime"}).settings["lifetime"] \
        == "with-parent"


def test_a_value_not_built_yet_is_refused_not_yet(monkeypatch):
    monkeypatch.setattr(children, "NOT_YET", {"lifetime": frozenset({"with-parent"})})
    got = refused({**RUNS, "lifetime": "with-parent"})
    assert got.code == "not-yet" and "lifetime" in got.problem, got.problem
    assert "--leave-out child.probe" in got.hint


def test_a_parent_report_with_no_parent_is_refused():
    got = refused(RUNS, parent=False)
    assert got.code == "child-no-parent"


def test_a_caller_report_outside_a_callers_launch_is_refused():
    got = refused({**RUNS, "report": {"to": "caller"}})
    assert got.code == "child-no-caller"


def test_an_uninstalled_report_reference_kind_is_refused_at_check():
    got = refused({**RUNS, "report": {"to": "parent", "references": ["missing"]}},
                  has_reference_kind=lambda name: name == "path")
    assert got.code == "child-key"
    assert "no installed module provides that reference kind" in got.problem
    assert "remove it from report.references" in got.hint


def test_an_installed_report_reference_kind_passes_the_check():
    got = check({**RUNS, "report": {"to": "parent", "references": ["session"]}},
                has_reference_kind=lambda name: name in {"path", "session"})
    assert got.settings["report"]["references"] == ["session"]


def test_needs_derived_from_the_keys_and_declared():
    settings = check({**RUNS, "tool_limit": "read-only", "brief_from": "memory.recall",
                      "requires": ["notes"]}).settings
    assert list(dict.fromkeys(m for m, _ in children.needs(settings))) == [
        "comms", "turns", "slots", "memory", "notes"]


@pytest.mark.parametrize("missing", ["comms", "turns", "slots", "memory", "notes"])
def test_an_unmet_need_is_refused_naming_the_module(missing):
    values = {**RUNS, "brief_from": "memory.recall", "requires": ["notes"]}
    got = refused(values, available=lambda m: m != missing)
    assert got.code == "child-needs" and f"needs {missing}" in got.problem
    assert "--leave-out child.probe" in got.hint


def test_a_slot_target_where_slots_dont_run_is_refused():
    got = refused(RUNS, conditions=lambda name: name != "slots-here")
    assert got.code == "child-needs" and "slots don't run here" in got.problem


@pytest.mark.parametrize("target", [["headless"], ["headless", "slot"], ["slot", "headless"]])
def test_a_headless_target_runs_where_slots_dont(target):
    child = check({**RUNS, "target": target}, conditions=lambda name: name != "slots-here",
                  available=lambda module: module != "slots")
    assert child.settings["target"] == target
    assert "slots" not in [module for module, _ in children.needs(child.settings)]


@pytest.mark.parametrize("target, slots_run, place", [
    (["slot", "headless"], True, "slot"),
    (["slot", "headless"], False, "headless"),
    (["headless", "slot"], True, "headless"),
    (["slot"], False, None),
])
def test_the_first_place_of_the_target_list_that_runs_here_is_taken(target, slots_run,
                                                                      place):
    got = children.target_here({"target": target}, available=every,
                               conditions=lambda name: slots_run)
    assert got == place


def test_a_slot_needs_slots_installed_to_be_taken():
    assert children.target_here({"target": ["slot", "headless"]},
                                available=lambda module: module != "slots",
                                conditions=every) == "headless"


def test_a_child_the_launch_has_off_is_never_checked(shipping):
    shipping.group()
    write('[child.broken]\ncolour = "red"\n\n[seat.planner]\nharness = "claude"\n')
    got = presets.resolve(Request(seat="planner", cwd="/work"),
                          presets=presets.read(), available=every)
    assert got.children == () and "children" not in got.values_json()


# -- a launch's children -------------------------------------------------------------------

LAYERS = """
[child.probe]
target = ["slot"]
trigger = "prompt-submit"
hold = "until-report"
delivery = "with-prompt"
lifetime = "until-report"
hold_cap_s = 30
hold_s = 7

[child.probe.report]
to = "parent"

[child.other]
target = ["slot"]
lifetime = "until-report"

[defaults.child.probe]
hold_cap_s = 60
late_report = "log"

[seat.planner]
harness = "claude"
identity = "planner"

[seat.planner.child.probe]
hold_cap_s = 90

[seat.plain]
harness = "claude"
identity = "plain"

[seat.nameless]
harness = "claude"
"""


def launch(text=LAYERS, monkeypatch=None, **request):
    write(text)
    request.setdefault("cwd", "/work")
    return presets.resolve(Request(**request), presets=presets.read(), available=every)


@pytest.fixture
def slots_run(monkeypatch, shipping):
    shipping.group()
    monkeypatch.setattr(catalog, "slots_here", lambda: True)


def test_layers_resolve_saved_then_defaults_then_the_preset(slots_run):
    got = launch(seat="planner")
    (probe,) = got.children
    assert probe.settings["hold_cap_s"] == 90
    assert probe.settings["late_report"] == "log" and probe.settings["hold_s"] == 7
    assert probe.origin == children.USER


def test_defaults_turn_a_child_on_for_every_launch(slots_run):
    got = launch(seat="plain")
    assert [c.preset for c in got.children] == ["probe"]
    assert got.children[0].settings["hold_cap_s"] == 60


#: A child only a caller launches, changed in `[defaults]`.
CALLERS = """
[child.recall]
start = "fresh"
context = "prompt"
target = ["headless"]
brief = "Find it."
lifetime = "until-report"

[child.recall.report]
to = "caller"

[defaults.child.recall]
model = "haiku"

[seat.plain]
harness = "claude"
identity = "plain"
"""


def test_defaults_turn_on_no_child_that_reports_to_its_caller(slots_run):
    assert launch(CALLERS, seat="plain").children == ()
    assert launch(CALLERS).children == ()


@pytest.mark.parametrize("text, typed", [
    (CALLERS, ("recall",)), (CALLERS + "\n[seat.plain.child.recall]\n", ())])
def test_a_callers_child_a_preset_or_the_command_line_names_is_refused(slots_run, text,
                                                                         typed):
    with pytest.raises(children.ChildRefused) as caught:
        launch(text, seat="plain", children=typed)
    assert caught.value.code == "child-no-caller"


def test_check_reads_a_callers_child_in_defaults_as_its_callers_layer(slots_run):
    write(CALLERS)
    assert [p for p in presets.check(available=every) if p.code] == []
    write(CALLERS.replace('model = "haiku"', 'hold_s = 0'))
    assert [p.code for p in presets.check(available=every) if p.code] == ["child-key"]


def test_the_command_line_turns_one_on_by_name_with_its_saved_settings(slots_run):
    got = launch(seat="plain", children=("other",))
    assert [c.preset for c in got.children] == ["other", "probe"]


def test_leave_out_takes_a_child_out_and_leaves_rows_alone(slots_run):
    got = launch(seat="planner", left_out=("child.probe",))
    assert got.children == ()
    assert "children" not in got.values_json()


def test_a_reporting_child_needs_its_parent_launch_to_have_a_comms_name(slots_run):
    with pytest.raises(children.ChildRefused) as caught:
        launch(seat="nameless", children=("probe",))
    assert caught.value.code == "child-no-parent-name"
    assert "child.probe" in caught.value.problem
    assert "--identity NAME" in caught.value.hint
    assert "--leave-out child.probe" in caught.value.hint


def test_a_typed_comms_name_lets_a_reporting_child_pass(slots_run):
    got = launch(seat="nameless", children=("probe",), typed={"identity": "parent"})
    assert got.identity == "parent" and [child.preset for child in got.children] == ["probe"]


def test_a_preset_comms_name_lets_a_reporting_child_pass(slots_run):
    got = launch(seat="plain", children=("probe",))
    assert got.identity == "plain" and [child.preset for child in got.children] == ["probe"]


def test_an_unknown_typed_child_is_refused(slots_run):
    with pytest.raises(children.ChildRefused) as caught:
        launch(seat="plain", children=("nobody",))
    assert caught.value.code == "unknown-child"


def test_a_seat_that_turns_on_a_retired_child_refuses_the_whole_launch(shipping):
    migration = "Make a child preset of your own."
    shipping.group(shipping.ship("memory", f'[child.old]\nretired = "{migration}"\n'))
    text = '[seat.planner]\nharness = "claude"\n\n[seat.planner.child.old]\n'
    with pytest.raises(children.ChildRefused) as caught:
        launch(text, seat="planner")
    assert caught.value.code == "retired-child" and caught.value.child == "old"
    assert caught.value.hint == migration


def test_two_children_running_under_one_name_are_refused(slots_run):
    text = LAYERS + '\n[child.again]\ntarget = ["slot"]\nlifetime = "until-report"\n' \
        'name = "other"\n'
    with pytest.raises(children.ChildRefused) as caught:
        launch(text, seat="plain", children=("again", "other"))
    assert "both run as 'other'" in caught.value.problem


def test_the_launch_row_records_its_children(slots_run):
    got = launch(seat="planner").values_json()
    (recorded,) = got["children"]
    assert recorded["preset"] == "probe" and recorded["origin"] == "user"
    assert recorded["hold_cap_s"] == 90 and recorded["report"]["to"] == "parent"
    json.dumps(got)


def test_a_preset_s_nested_tables_are_no_rows():
    write(LAYERS)
    found = presets.read()
    assert "child" not in found.get("seat", "planner").values
    assert "child" not in found.defaults
    assert set(found.get("seat", "planner").children) == {"probe"}
    assert set(found.default_children) == {"probe"}
    assert set(found.children) == {"probe", "other"}


@pytest.mark.parametrize("text", ['[seat.a]\nchild = 3\n', '[seat.a.child]\nprobe = 3\n',
                                  '[child]\nprobe = 3\n'])
def test_a_child_that_is_not_a_table_is_refused_at_read(text):
    from moxi.config import ConfigError

    write(text)
    with pytest.raises(ConfigError):
        presets.read()


def test_presets_check_tells_a_bad_child_once(slots_run):
    write(LAYERS + '\n[defaults.child.other]\ncolour = "red"\n')
    found = [p for p in presets.check(available=every) if p.code == "child-key"]
    assert len(found) == 1 and found[0].where == "defaults"


def test_presets_check_tells_a_saved_child_turned_on_nowhere(slots_run):
    write('[child.lone]\nstart = "spawn"\n')
    found = presets.check(available=every)
    assert any(problem.where == "child.lone" and problem.code == "child-key"
               and "start" in problem.problem for problem in found)


LOST = "Your recall was lost; ask again for the point you need."


def test_presets_check_keeps_a_lost_notice_and_refuses_one_that_is_not_text(slots_run):
    write(f'[child.lone]\ntarget = ["slot"]\nbrief = "dig"\nlost_notice = "{LOST}"\n')
    assert not [p for p in presets.check(available=every)
                if p.code and "lost_notice" in p.problem]
    assert check({**RUNS, "brief": "dig", "lost_notice": LOST}).settings[
        "lost_notice"] == LOST
    assert children.KEYS["lost_notice"].default == ""
    write('[child.lone]\ntarget = ["slot"]\nbrief = "dig"\nlost_notice = 5\n')
    found = [p for p in presets.check(available=every) if p.code == "child-key"]
    assert [p.where for p in found] == ["child.lone"]
    assert found[0].problem == "lost_notice must be text"


NESTED = """
[child.split]
start = "fork"
target = ["slot"]
slot = [18]
brief = "split it"

[child.split.child.part]
slot = [19]

[child.part]
start = "fork"
target = ["slot"]
trigger = "none"
lifetime = "until-report"
brief = "dig"

[child.part.report]
to = "parent"
"""


def test_presets_check_checks_a_childs_own_children(slots_run):
    write(NESTED)
    assert [p for p in presets.check(available=every) if p.code] == []
    write(NESTED.replace("slot = [19]\n", "slot = [19]\nbogus_key = 1\n"))
    found = [p for p in presets.check(available=every) if p.code]
    assert [(p.where, p.code, p.child) for p in found] == [
        ("child.split", "child-key", "part")]
    assert "bogus_key" in found[0].problem


def test_presets_check_refuses_a_child_of_a_child_naming_children(slots_run):
    write(NESTED + '\n[child.part.child.deeper]\n\n[child.deeper]\nstart = "fork"\n'
          'target = ["slot"]\nbrief = "d"\n')
    found = [p for p in presets.check(available=every) if p.code == "child-key"]
    assert any(p.where == "child.split" and "two levels" in p.problem for p in found)


# -- the command line ----------------------------------------------------------------------

def run(argv, capsys):
    code = cli.main(argv)
    seen = capsys.readouterr()
    return code, seen.out, seen.err


def test_presets_lists_child_presets_with_where_they_came_from(shipping, capsys):
    shipping.group(shipping.ship("memory", "[child.recall]\n"))
    write('[child.mine]\n\n[seat.planner]\nharness = "claude"\n')
    code, out, _ = run(["presets"], capsys)
    assert code == codes.OK
    lines = out.splitlines()
    assert any(line.startswith("child.mine") and line.endswith("user") for line in lines)
    assert any(line.startswith("child.recall") and line.endswith("memory")
               for line in lines)
    shown = json.loads(run(["presets", "--json"], capsys)[1])
    assert shown["children"] == [{"name": "mine", "origin": "user"},
                                 {"name": "recall", "origin": "memory"}]


def test_presets_show_child_shows_one_resolved(shipping, capsys):
    shipping.group(shipping.ship("memory", '[child.recall]\nbrief = "look"\n'
                                           '[child.recall.report]\ntries = 4\n'))
    write('[child.mine]\nfrom = "recall"\nhold_s = 5\n')
    code, out, _ = run(["presets", "show", "child.mine", "--json"], capsys)
    assert code == codes.OK
    shown = json.loads(out)
    assert shown["origin"] == "user" and shown["values"]["brief"] == "look"
    assert shown["values"]["hold_s"] == 5 and shown["values"]["report"]["tries"] == 4
    assert "from" not in shown["values"]
    code, out, _ = run(["presets", "show", "child.recall"], capsys)
    assert out.startswith("[child.recall]   # from memory")
    assert "[child.recall.report]" in out and "tries = 4" in out


def test_presets_show_an_unknown_child_is_refused(shipping, capsys):
    shipping.group()
    write("")
    code, _, err = run(["presets", "show", "child.nobody"], capsys)
    assert code == codes.REFUSED and "[unknown-child]" in err


def test_the_child_flag_reaches_the_request():
    args = cli.parse(["run", "--child", "a", "--child", "b"])
    assert cli._request(args).children == ("a", "b")


# -- the brief -----------------------------------------------------------------------------

FACTS = children.BriefFacts(prompt="fix the build", session="s-1", harness="claude",
                            cwd="/work", child="probe")


HEADING = children.FIRE_HEADING


def builder(name, fn):
    return SimpleNamespace(name=name, module=name.split(".")[0], target="x:y",
                           load=lambda: fn)


def built(values, *entries, bound_s=None):
    return children.build_brief(check({**RUNS, **values}), FACTS, entries=entries,
                                bound_s=bound_s)


def test_a_brief_from_no_registered_builder_is_refused():
    got = refused({**RUNS, "brief_from": "memory.recall"}, briefs=lambda name: False)
    assert got.code == "child-key" and "no brief builder" in got.problem


def test_builders_are_the_groups_entries_by_full_name():
    found = children.builders([builder("memory.recall", str), builder("odd", str)])
    assert list(found) == ["memory.recall"]


def test_a_builder_is_called_with_the_facts_and_its_text_is_the_brief():
    seen = []
    got = built({"brief_from": "memory.recall"},
                builder("memory.recall", lambda facts: seen.append(facts) or "go look"))
    assert got == children.Brief(children.BUILT, f"go look\n\n{HEADING}\nfix the build")
    assert seen == [FACTS]


def test_a_builder_returning_none_declines():
    got = built({"brief_from": "memory.recall"}, builder("memory.recall", lambda f: None))
    assert got.outcome == children.DECLINED


@pytest.mark.parametrize("fn, words", [
    (lambda f: 1 / 0, "failed"),
    (lambda f: "  ", "gave no text"),
    (lambda f: __import__("time").sleep(2), "ran past"),
])
def test_a_builder_that_fails_fails_the_launch(fn, words, caplog):
    got = built({"brief_from": "memory.recall"}, builder("memory.recall", fn), bound_s=0.2)
    assert got.outcome == children.LAUNCH_FAILED and words in got.reason
    assert "memory.recall" in caplog.text


def test_an_inline_brief_and_a_brief_file(tmp_path):
    assert built({"brief": "read it"}).text == f"read it\n\n{HEADING}\nfix the build"
    file = tmp_path / "b.md"
    file.write_text("from a file", encoding="utf-8")
    assert built({"brief_file": str(file)}).text == \
        f"from a file\n\n{HEADING}\nfix the build"
    assert built({"brief_file": str(tmp_path / "gone.md")}).outcome == children.LAUNCH_FAILED


def test_the_brief_is_bounded_by_the_hold_cap_or_thirty_seconds():
    assert children.brief_bound_s({"hold": "until-report", "hold_cap_s": 45}) == 45
    assert children.brief_bound_s({"hold": "none"}) == children.BRIEF_BOUND_S


def test_a_session_child_is_named_after_itself_and_its_parent():
    assert children.session_name("probe", "20261129-0900-moxi-planner") == \
        "probe-20261129-0900-moxi-planner"
    assert len(children.session_name("probe", "x" * 200)) <= 63
    assert children.session_name("probe", "") == "probe"


def test_the_built_child_values_are_accepted():
    fresh = check({**RUNS, "start": "fresh", "context": "recent-turns", "context_turns": 5})
    assert fresh.settings["context"] == "recent-turns"
    timed = check({**RUNS, "hold": "timed", "hold_s": 5})
    assert timed.settings["hold"] == "timed"
    none_hold = check({**RUNS, "hold": "none", "delivery": "while-running"})
    assert none_hold.settings["hold"] == "none"
    late = check({**RUNS, "delivery": "with-prompt", "late_report": "next-prompt"})
    assert late.settings["late_report"] == "next-prompt"
    delivered = check({**RUNS, "report": {"to": "parent", "deliver_nothing_found": True}})
    assert delivered.settings["report"]["deliver_nothing_found"] is True
    subagent = check({**RUNS, "route": "subagent"})
    assert subagent.settings["route"] == "subagent"


def test_a_reply_feed_defaults_the_report_checklist_and_an_empty_list_turns_it_off(
        monkeypatch):
    monkeypatch.setattr(children, "_adapter_capabilities",
                        lambda _harness: frozenset({"reply-text", "steer"}))
    values = {**RUNS, "refire": "feed", "parent_replies": "feed",
              "report": {"to": "parent"}}
    assert check(values).settings["report"]["checklist"] == ["assumptions", "claims"]
    off = check({**values, "report": {"to": "parent", "checklist": []}})
    assert off.settings["report"]["checklist"] == []
    assert check(RUNS).settings["report"]["checklist"] == []

    cat = children.Catalogue.of({
        "base": values,
        "inherited": {"from": "base"},
        "off": {"from": "base", "report": {"checklist": []}},
    }, entries=())
    inherited = check(cat.resolved("inherited").values)
    disabled = check(cat.resolved("off").values)
    assert inherited.settings["report"]["checklist"] == ["assumptions", "claims"]
    assert disabled.settings["report"]["checklist"] == []


def test_a_checklist_entry_turns_refuses_is_refused_at_preset_check():
    for entry in ("assumption", "Claims each claim", ""):
        got = refused({**RUNS, "report": {"to": "parent", "checklist": [entry]}})
        assert got.code == "child-key", got
        assert repr(entry) in got.problem and "assumptions, claims" in got.problem
        assert "Heading: what to check" in got.problem
    ok = check({**RUNS, "report": {"to": "parent",
                                   "checklist": ["assumptions",
                                                 "Claims: check each claim"]}})
    assert ok.settings["report"]["checklist"] == ["assumptions",
                                                  "Claims: check each claim"]


def test_a_checklist_without_turns_is_refused_naming_turns(monkeypatch):
    monkeypatch.setattr(children.modules, "load",
                        lambda _name, **_kwargs: SimpleNamespace(ok=False, api=None))
    got = refused({**RUNS, "report": {"to": "parent", "checklist": ["claims"]}})
    assert got.code == "child-needs" and "turns" in got.problem


def test_a_fork_inherits_its_parents_run_limit_for_the_report_life_bound():
    got = check(RUNS)
    assert children.report_life_s(got.settings) is None
    assert children.report_life_s(got.settings, {"run_limit_s": 180}) == 240
    assert children.report_life_s(got.settings,
                                  {"values": {"run_limit_s": 180}}) == 240
    fresh = check({**RUNS, "start": "fresh", "context": "none"})
    assert children.report_life_s(fresh.settings, {"run_limit_s": 180}) is None
    own = check({**RUNS, "run_limit_s": 30})
    assert children.report_life_s(own.settings, {"run_limit_s": 180}) == 90
    zero = check({**RUNS, "run_limit_s": 0})
    assert children.report_life_s(zero.settings, {"run_limit_s": 180}) is None


def test_the_new_report_and_lifetime_values_are_accepted(monkeypatch):
    monkeypatch.setattr(children, "_adapter_capabilities",
                        lambda _harness: frozenset({"after-tool"}))
    got = check({**RUNS, "run_limit_s": 180, "report_grace_s": 60,
                 "late_report": "wake",
                 "report": {"to": "parent", "checklist": ["Claims: check each claim"],
                            "stream_findings": True, "at_limit": "as-is"}})
    assert got.settings["report_grace_s"] == 60
    assert got.settings["late_report"] == "wake"
    assert got.settings["report"]["checklist"] == ["Claims: check each claim"]
    assert got.settings["report"]["stream_findings"] is True
    assert got.settings["report"]["at_limit"] == "as-is"
    assert children.report_life_s(got.settings) == 240
    assert children.report_life_s(check(RUNS).settings) is None
    no_report = {**got.settings, "report": {**got.settings["report"], "to": "none"}}
    assert children.report_life_s(no_report) is None


def test_wake_reports_follow_the_parent_adapters_declared_capabilities(monkeypatch):
    asked = []

    class Turns:
        @staticmethod
        def adapter_capabilities(harness):
            asked.append(harness)
            return frozenset({"after-tool"}) if harness == "claude" else frozenset()

    loaded = SimpleNamespace(ok=True, api=Turns())
    monkeypatch.setattr(children.modules, "load", lambda _name, **_kwargs: loaded)
    problems = children.check_child_problems(
        "probe", {**RUNS, "late_report": "wake"}, "opencode",
        available=lambda _name: True, conditions=lambda _name: True,
        briefs=lambda _name: True)
    assert any(problem.code == "not-yet" and "tool result" in problem.problem
               for problem in problems)
    assert not [problem for problem in children.check_child_problems(
        "probe", {**RUNS, "late_report": "wake"}, "claude",
        available=lambda _name: True, conditions=lambda _name: True,
        briefs=lambda _name: True) if problem.code == "not-yet"]
    assert asked == ["opencode", "claude"]


def test_a_subagent_that_would_live_with_its_parent_is_refused_not_yet():
    no_lifetime = {k: v for k, v in RUNS.items() if k != "lifetime"}
    for values in ({**RUNS, "route": "subagent", "lifetime": "with-parent"},
                   {**no_lifetime, "route": "subagent"}):
        got = refused(values)
        assert got.code == "not-yet" and "subagent route" in got.problem, got.problem
        assert "until-report" in got.hint
    assert check({**no_lifetime, "route": "session"}).settings["lifetime"] == "with-parent"


def test_a_subagent_on_a_harness_with_no_fork_request_is_refused():
    got = refused({**RUNS, "route": "subagent"}, harness="codex")
    assert got.code == "child-needs" and "codex" in got.problem.lower()


@pytest.mark.parametrize("values", [
    {**RUNS, "start": "fresh"},
    {**RUNS, "start": "fresh", "harness": "codex"},
])
def test_no_child_route_accepts_codex(values):
    got = refused(values, harness="codex" if "harness" not in values else "claude")
    assert got.code == "child-needs" and "Codex" in got.problem


def test_pi_runs_children_with_the_measured_and_refused_fork_apis_pinned():
    assert children.runs_children("pi")
    assert children.FORK_CACHE_MEASURED == frozenset({"anthropic-messages"})
    assert children.FORK_REFUSED_APIS == frozenset({
        "openai-codex-responses", "openai-responses"})


@pytest.mark.parametrize("values", [
    {**RUNS, "route": "subagent", "start": "fresh", "effort": "low"},
    {**RUNS, "route": "subagent", "run_limit_s": 60},
    {**RUNS, "route": "subagent", "run_limit_calls": 5},
    {**RUNS, "route": "subagent", "start": "fresh", "run_limit_s": 60},
    {**RUNS, "route": "subagent", "start": "fresh", "run_limit_calls": 5},
])
def test_a_subagent_refuses_child_rows_it_cannot_enforce(values):
    got = refused(values)
    assert got.code == "child-needs" and "subagent" in got.problem


def test_a_fresh_subagent_accepts_its_model():
    got = check({**RUNS, "route": "subagent", "start": "fresh", "model": "sonnet"})
    assert got.settings["rows"]["model"] == "sonnet"


def test_a_fork_subagent_refuses_its_model():
    got = refused({**RUNS, "route": "subagent", "model": "sonnet"})
    assert got.code == "child-fork-row" and "model" in got.problem


def test_a_subagent_accepts_its_tool_limit():
    got = check({**RUNS, "route": "subagent", "tool_limit": "listed",
                 "tool_limit_list": ["read", "search"]})
    assert got.settings["rows"]["tool_limit"] == "listed"


# -- the fire text in the first turn -------------------------------------------------------

@pytest.mark.parametrize("quoted", [
    "Recall what bears on:\n<<<\n{}\n>>>",
    "{}\nis what to recall.",
    "Recall what bears on:\n  {}\t\n",
    "Recall what bears on:\r\n{}\r\n"])
def test_a_builder_that_quotes_the_fire_text_on_lines_of_its_own_gets_it_once(quoted):
    got = built({"brief_from": "memory.recall"},
                builder("memory.recall", lambda f: quoted.format(f.prompt)))
    assert got.text == quoted.format("fix the build")


def test_a_builder_that_quotes_it_with_changed_spacing_gets_it_a_second_time():
    # The whitespace case: only the text word for word counts as quoted.
    got = built({"brief_from": "memory.recall"},
                builder("memory.recall", lambda f: "Recall: fix  the\nbuild"))
    assert got.text == f"Recall: fix  the\nbuild\n\n{HEADING}\nfix the build"


def test_a_builder_whose_brief_holds_the_text_inside_a_line_gets_it_below():
    # The substring case: met inside a line, the text is not quoted.
    got = built({"brief_from": "memory.recall"},
                builder("memory.recall", lambda f: f"Recall what bears on: {f.prompt}"))
    assert got.text == (f"Recall what bears on: fix the build\n\n{HEADING}\n"
                        "fix the build")


def fired(values, text):
    facts = children.BriefFacts(prompt=text, session="s-1", harness="claude", cwd="/work",
                                child="probe")
    return children.build_brief(check({**RUNS, **values}), facts).text


@pytest.mark.parametrize("brief", [
    "Recall what you can about the topic below.", "topic", "Read it.\ntopic\n"])
def test_a_fixed_brief_that_holds_the_text_still_gets_it_below(brief):
    assert fired({"brief": brief}, "topic") == f"{brief.rstrip()}\n\n{HEADING}\ntopic"


def test_a_brief_file_that_holds_the_text_still_gets_it_below(tmp_path):
    file = tmp_path / "brief.md"
    file.write_text("Dig into the topic below.\n", encoding="utf-8")
    assert fired({"brief_file": str(file)}, "topic") == (
        f"Dig into the topic below.\n\n{HEADING}\ntopic")


@pytest.mark.parametrize("context", ["prompt", "recent-turns"])
def test_a_fresh_child_whose_context_copies_the_text_gets_no_second_copy(context):
    got = built({"start": "fresh", "context": context, "brief": "read it"})
    assert got.text == "read it"


def test_a_fresh_child_with_no_context_gets_the_text_below():
    got = built({"start": "fresh", "context": "none", "brief": "read it"})
    assert got.text == f"read it\n\n{HEADING}\nfix the build"


def test_an_empty_fire_text_adds_nothing():
    child = check({**RUNS, "brief": "read it"})
    facts = children.BriefFacts(prompt="", session="s-1", harness="claude", cwd="/work",
                                child="probe")
    assert children.build_brief(child, facts).text == "read it"



def two_parts(seen):
    def build(facts):
        seen.append(facts.later_ok)
        if facts.later_ok:
            return f"Recall: {facts.prompt}", lambda: "the hits"
        return f"Recall: {facts.prompt}\nthe hits"
    return builder("memory.recall", build)


def test_a_builder_called_with_later_ok_gives_its_first_text_and_the_rest():
    from dataclasses import replace

    seen = []
    got = children.build_brief(check({**RUNS, "brief_from": "memory.recall"}),
                               replace(FACTS, later_ok=True), entries=[two_parts(seen)])
    assert seen == [True]
    assert got.outcome == children.BUILT
    assert got.text == f"Recall: fix the build\n\n{HEADING}\nfix the build"
    assert got.later() == "the hits"


def test_a_builder_called_without_later_ok_gives_the_whole_brief():
    seen = []
    got = built({"brief_from": "memory.recall"}, two_parts(seen))
    assert seen == [False] and got.later is None
    assert got.text.startswith("Recall: fix the build\nthe hits")


def test_a_pair_given_to_a_firing_without_later_ok_fails_its_launch():
    got = built({"brief_from": "memory.recall"},
                builder("memory.recall", lambda f: ("first", lambda: "rest")))
    assert got.outcome == children.LAUNCH_FAILED
    assert "later part" in got.reason


def test_a_pair_with_no_first_text_fails_its_launch():
    from dataclasses import replace

    got = children.build_brief(
        check({**RUNS, "brief_from": "memory.recall"}), replace(FACTS, later_ok=True),
        entries=[builder("memory.recall", lambda f: ("  ", lambda: "rest"))])
    assert got.outcome == children.LAUNCH_FAILED and "gave no text" in got.reason


def test_the_rest_of_a_brief_is_its_text_or_the_nothing_line():
    import queue

    assert children.later_text("probe", lambda: "the hits", 5.0) == "the hits"
    assert children.later_text("probe", lambda: None, 5.0) == children.LATER_NOTHING
    assert children.later_text("probe", lambda: " \n", 5.0) == children.LATER_NOTHING

    def broken():
        raise RuntimeError("index locked")

    assert children.later_text("probe", broken, 5.0) == children.LATER_NOTHING
    gate: queue.Queue = queue.Queue()
    try:
        assert children.later_text("probe", lambda: gate.get(timeout=5.0),
                                   0.05) == children.LATER_NOTHING
    finally:
        gate.put("late")


ADDED = "Check each claim against the record."


def test_brief_add_goes_below_each_brief_way_and_ahead_of_the_fire_text(tmp_path):
    file = tmp_path / "b.md"
    file.write_text("from a file\n", encoding="utf-8")
    ways = [({"brief": "read it"}, ()), ({"brief_file": str(file)}, ()),
            ({"brief_from": "memory.recall"},
             (builder("memory.recall", lambda f: "go look"),))]
    for values, entries in ways:
        got = built({**values, "brief_add": ADDED}, *entries)
        first = got.text.split("\n\n")[0]
        assert got.text == f"{first}\n\n{ADDED}\n\n{HEADING}\nfix the build", values


def test_brief_add_is_not_a_brief_way_of_its_own():
    assert check({**RUNS, "brief": "read it", "brief_add": ADDED}).settings[
        "brief_add"] == ADDED
    got = refused({**RUNS, "brief": "a", "brief_from": "memory.recall", "brief_add": ADDED})
    assert got.code == "child-key" and "(brief, brief_from)" in got.problem


def test_brief_add_with_no_brief_is_refused():
    got = refused({**RUNS, "brief_add": ADDED})
    assert got.code == "child-key" and "brief_add has no brief" in got.problem
    assert "brief_from" in got.hint


def test_brief_add_with_a_brief_way_that_refused_is_not_refused_a_second_time():
    problems = children.check_child_problems(
        "probe", {**RUNS, "brief_from": 5, "brief_add": ADDED}, "claude",
        available=every, conditions=every)
    assert [p.code for p in problems] == ["child-key"]
    assert "brief_from" in problems[0].problem


@pytest.mark.parametrize("added", ["", "  \n "])
def test_an_empty_brief_add_adds_nothing(added):
    assert built({"brief": "read it", "brief_add": added}).text == \
        f"read it\n\n{HEADING}\nfix the build"


def test_brief_add_is_kept_where_the_fire_text_is_left_out():
    quoted = "Recall:\n{}\nDone."
    got = built({"brief_from": "memory.recall", "brief_add": ADDED},
                builder("memory.recall", lambda f: quoted.format(f.prompt)))
    assert got.text == f"{quoted.format('fix the build')}\n\n{ADDED}"
    fresh = built({"start": "fresh", "context": "prompt", "brief": "read it",
                   "brief_add": ADDED})
    assert fresh.text == f"read it\n\n{ADDED}"
    child = check({**RUNS, "brief": "read it", "brief_add": ADDED})
    facts = children.BriefFacts(prompt="", session="s-1", harness="claude", cwd="/work",
                                child="probe")
    assert children.build_brief(child, facts).text == f"read it\n\n{ADDED}"


def test_a_brief_add_that_quotes_the_fire_text_still_gets_it_below():
    got = built({"brief_from": "memory.recall", "brief_add": "fix the build"},
                builder("memory.recall", lambda f: "go look"))
    assert got.text == f"go look\n\nfix the build\n\n{HEADING}\nfix the build"


def test_brief_add_goes_in_the_first_text_of_a_brief_in_two_parts():
    from dataclasses import replace

    got = children.build_brief(
        check({**RUNS, "brief_from": "memory.recall", "brief_add": ADDED}),
        replace(FACTS, later_ok=True), entries=[two_parts([])])
    assert got.text == f"Recall: fix the build\n\n{ADDED}\n\n{HEADING}\nfix the build"
    assert got.later() == "the hits"


# -- a child's own children and the slot list ----------------------------------------------

PART = {"start": "fork", "target": ["slot"], "trigger": "none", "lifetime": "until-report",
        "brief": "dig", "report": {"to": "parent"}}


def resolve(user, preset, **kw):
    return children.resolve_on(children.Catalogue.of(user), harness="claude",
                               preset=preset, available=every, conditions=every,
                               briefs=every, has_parent_name=True, **kw)


def test_a_child_turns_on_children_of_its_own_and_records_them():
    user = {"split": {"start": "fork", "brief": "split it", "child": {"part": {"slot": "19"}}},
            "part": PART}
    [split] = resolve(user, {"split": {}})
    [part] = split.settings["children"]
    assert part["preset"] == "part" and part["rows"] == {"slot": "19"}
    assert part["report"]["to"] == "parent"
    assert split.as_json()["children"] == [part]


def test_a_child_of_a_child_naming_children_is_refused():
    user = {"split": {"start": "fork", "brief": "s", "child": {"part": {}}},
            "part": {**PART, "child": {"deeper": {}}}, "deeper": PART}
    with pytest.raises(children.ChildRefused) as caught:
        resolve(user, {"split": {}})
    assert caught.value.code == "child-key" and caught.value.child == "part"
    assert "two levels" in caught.value.problem


def test_a_childs_own_child_that_reports_needs_the_parent_launchs_name():
    user = {"split": {"start": "fork", "brief": "s", "child": {"part": {}}}, "part": PART}
    with pytest.raises(children.ChildRefused) as caught:
        children.resolve_on(children.Catalogue.of(user), harness="claude",
                            preset={"split": {}}, available=every, conditions=every,
                            briefs=every, has_parent_name=False)
    assert caught.value.code == "child-no-parent-name"


@pytest.mark.parametrize("bad", ["x", {"part": "x"}, {"Bad Name": {}}])
def test_a_child_table_that_is_not_a_table_of_child_tables_is_refused(bad):
    got = refused({**RUNS, "child": bad})
    assert got.code == "child-key" and "table of child tables" in got.problem


def test_a_slot_list_is_kept_as_slot_numbers():
    assert check({**RUNS, "slot": [18, "19"]}).settings["rows"]["slot"] == ["18", "19"]
    assert check({**RUNS, "slot": "18"}).settings["rows"]["slot"] == "18"


@pytest.mark.parametrize("bad", [[], [True], [0], ["a"], [1000], [1.5]])
def test_a_slot_list_of_anything_but_slot_numbers_is_refused(bad):
    got = refused({**RUNS, "slot": bad})
    assert got.code == "child-key" and "slot numbers" in got.problem


@pytest.mark.parametrize(("key", "value", "problem"), [
    ("status", "always", "status must be 'parent-tools'"),
    ("status", 1, "status must be 'parent-tools'"),
    ("status_label", "seven words is far too many words", "status_label must be at most "
     "six words of letters, digits, - and _"),
    ("status_label", 3, "status_label must be at most six words of letters, digits, - "
     "and _"),
    ("status_tags", ["two words"], "status_tags must be a list of single words of "
     "letters, digits, - and _"),
    ("status_tags", "word", "status_tags must be a list of single words of letters, "
     "digits, - and _"),
    ("slot", [0], "slot as a list must hold slot numbers (1-999)"),
    ("slot", [], "slot as a list must hold slot numbers (1-999)"),
])
def test_the_status_keys_and_a_slot_list_are_refused_with_their_own_words(key, value,
                                                                          problem):
    got = refused({**RUNS, key: value})
    assert (got.code, got.problem) == ("child-key", problem)
    hint = "write it as slot = [18, 19] in child.probe" if key == "slot" else \
        f"fix {key} in child.probe"
    assert got.hint == hint


def test_the_status_keys_are_child_keys_each_with_a_check_of_its_own():
    for key in (children.STATUS, children.STATUS_LABEL, children.STATUS_TAGS):
        assert children.KEYS[key].check is not None
    taken = check({**RUNS, "status": "parent-tools", "status_label": "the reviewer",
                   "status_tags": ["done", "found-2"], "slot": [18, "19"]})
    assert taken.settings["status"] == "parent-tools"
    assert taken.settings["status_label"] == "the reviewer"
    assert taken.settings["status_tags"] == ["done", "found-2"]
    assert taken.settings["rows"]["slot"] == ["18", "19"]
    plain = check(RUNS)
    assert (plain.settings["status"], plain.settings["status_label"],
            plain.settings["status_tags"]) == ("", "", [])

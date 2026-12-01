"""Writing child definitions and attachments through the shared candidate-file check."""

from __future__ import annotations

import json
from types import MappingProxyType

import pytest
from moxi import exit as codes
from moxi import modules

from moxi_launcher import catalog, children, cli, pagehandlers, presets
from moxi_launcher.presets import Request


def every(_name: str) -> bool:
    return True


VALID = {"target": ["slot"], "delivery": "with-prompt", "lifetime": "until-report"}


def write(text: str) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def text() -> str:
    return presets.path().read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def child_install(monkeypatch):
    monkeypatch.setattr(children, "_module_entries", lambda entries: list(entries or ()))
    monkeypatch.setattr(catalog, "slots_here", lambda: True)


def test_a_structured_child_save_keeps_the_table_sparse_and_every_other_byte():
    original = "# kept\n[seat.planner]\nharness = \"claude\"  # kept too\n"
    write(original)
    saved = presets.save_child(presets.ChildTable.definition("reviewer"), VALID,
                               available=every)
    assert saved.changed and saved.is_new and dict(saved.values) == VALID
    assert text().startswith(original)
    assert "[child.reviewer]" in text() and "context" not in text()


def test_dotted_report_int_bool_and_list_text_use_the_child_specs():
    typed = presets.typed_child_values({
        "context_turns": "4", "requires": '["memory", "turns"]',
        "report.tries": "2", "report.deliver_nothing_found": "false",
    })
    assert typed == {"context_turns": 4, "requires": ["memory", "turns"],
                     "report": {"tries": 2, "deliver_nothing_found": False}}


def test_a_refused_candidate_and_a_stale_token_change_no_bytes():
    write("[child.reviewer]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\n")
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.definition("reviewer"),
                           {"context": "prompt"}, available=every)
    assert text() == original
    with pytest.raises(presets.PresetChanged) as caught:
        presets.save_child(presets.ChildTable.definition("reviewer"), {"name": "new"},
                           was={"name": "old"}, available=every)
    assert caught.value.rows == ("target", "delivery", "lifetime", "name")
    assert text() == original


def test_preexisting_errors_do_not_block_unrelated_preset_writes_or_removals():
    write('[seat.a]\ninstructions_file = "/missing-a"\n\n'
          '[seat.b]\ninstructions_file = "/missing-b"\n')
    saved = presets.save("seat", "c", {"harness": "claude"}, available=every)
    assert saved.preset.name == "c"
    presets.remove("seat", "a", available=every)
    found = presets.read()
    assert set(found.seats) == {"b", "c"}


def test_preexisting_child_errors_do_not_block_unrelated_child_writes_or_removals():
    write('[child.a]\nfrom = "missing"\n\n[child.b]\n'
          'target = ["slot"]\ndelivery = "with-prompt"\n'
          'lifetime = "until-report"\n')
    saved = presets.save_child(presets.ChildTable.definition("x"), VALID,
                               available=every)
    assert dict(saved.values) == VALID
    presets.remove_child(presets.ChildTable.definition("b"), available=every)
    assert set(presets.read().children) == {"a", "x"}


def test_attaching_an_already_broken_definition_is_refused_wherever_it_lands():
    write('[child.broken]\nfrom = "missing"\n\n[seat.planner]\nharness = "claude"\n'
          '\n[project.work]\nharness = "claude"\n')
    original = text()
    for table in (presets.ChildTable.attachment("seat", "broken", "planner"),
                  presets.ChildTable.attachment("project", "broken", "work"),
                  presets.ChildTable.attachment("defaults", "broken")):
        with pytest.raises(presets.Unsaved):
            presets.save_child(table, {}, available=every)
        assert text() == original
    with pytest.raises(presets.Unsaved):
        presets.save("seat", "planner", {}, child_values={"broken": {}},
                     available=every)
    assert text() == original


def test_adding_a_second_error_to_a_broken_definition_is_refused():
    write('[child.a]\nfrom = "missing"\n')
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.definition("a"), {"bogus": 1},
                           available=every)
    assert text() == original
    write("[child.a]\nbogus = 1\n")
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.definition("a"),
                           {"context_turns": "four"}, available=every)
    assert text() == original


def test_attaching_a_second_broken_child_under_the_same_context_is_refused():
    write("[child.a]\nbogus = 1\n\n[child.b]\nbogus = 1\n\n"
          '[seat.planner]\nharness = "claude"\n\n[seat.planner.child.a]\n\n'
          '[project.work]\nharness = "claude"\n\n[project.work.child.a]\n')
    original = text()
    for table in (presets.ChildTable.attachment("seat", "b", "planner"),
                  presets.ChildTable.attachment("project", "b", "work")):
        with pytest.raises(presets.Unsaved):
            presets.save_child(table, {}, available=every)
        assert text() == original
    with pytest.raises(presets.Unsaved):
        presets.save("seat", "planner", {}, child_values={"a": {}, "b": {}},
                     available=every)
    assert text() == original
    write("[child.a]\nbogus = 1\n\n[child.b]\nbogus = 1\n\n"
          "[defaults.child.a]\n")
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.attachment("defaults", "b"), {},
                           available=every)
    assert text() == original


def test_adding_the_same_error_to_another_attached_child_is_refused():
    write('[child.a]\ntarget = ["slot"]\ndelivery = "with-prompt"\n'
          'lifetime = "until-report"\n\n[child.b]\ntarget = ["slot"]\n'
          'delivery = "with-prompt"\nlifetime = "until-report"\n\n'
          '[seat.planner]\nharness = "claude"\n\n[seat.planner.child.a]\n'
          "bogus = 1\n\n[seat.planner.child.b]\n")
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.attachment("seat", "b", "planner"),
                           {"bogus": 1}, available=every)
    assert text() == original


def test_adding_a_rule_error_beside_a_bad_key_is_refused():
    runs = ('target = ["slot"]\ndelivery = "with-prompt"\n'
            'lifetime = "until-report"\nhold = "until-report"\n')
    write(f"[child.a]\nbogus = 1\n{runs}\n[child.a.report]\nto = \"parent\"\n")
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.definition("a"),
                           {"brief": "x", "brief_file": "/x.md"}, available=every)
    assert text() == original
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.definition("a"),
                           {"lifetime": "with-parent"},
                           available=every)
    assert text() == original


def test_adding_a_rule_error_beside_a_missing_from_is_refused():
    runs = ('delivery = "with-prompt"\nlifetime = "until-report"\n'
            'hold = "until-report"\n')
    write(f'[child.a]\nfrom = "missing"\n{runs}\n[child.a.report]\nto = "parent"\n')
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.definition("a"),
                           {"brief": "x", "brief_file": "/x.md"}, available=every)
    assert text() == original
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.definition("a"),
                           {"lifetime": "with-parent"},
                           available=every)
    assert text() == original


def test_a_rule_runs_beside_a_refused_key_it_does_not_read():
    problems = children.check_child_problems(
        "probe", {**VALID, "hold": "until-report",
                  "report": {"to": "parent"}, "context_turns": "four",
                  "brief": "x", "brief_file": "/x.md"},
        "claude", available=every, conditions=every)
    assert [p.problem for p in problems if "brief is set two ways" in p.problem]
    assert any("context_turns" in p.problem for p in problems)
    skipped = children.check_child_problems(
        "probe", {**VALID, "start": "spawn", "context": "none"},
        "claude", available=every, conditions=every)
    assert any("start must be" in p.problem for p in skipped)
    assert not any("a fork takes no context" in p.problem for p in skipped)


def test_attaching_a_second_child_with_the_same_missing_from_is_refused():
    write('[child.a]\nfrom = "missing"\n\n[child.b]\nfrom = "missing"\n\n'
          '[seat.planner]\nharness = "claude"\n\n[seat.planner.child.a]\n\n'
          '[project.work]\nharness = "claude"\n\n[project.work.child.a]\n')
    original = text()
    for table in (presets.ChildTable.attachment("seat", "b", "planner"),
                  presets.ChildTable.attachment("project", "b", "work")):
        with pytest.raises(presets.Unsaved):
            presets.save_child(table, {}, available=every)
        assert text() == original
    with pytest.raises(presets.Unsaved):
        presets.save("seat", "planner", {}, child_values={"a": {}, "b": {}},
                     available=every)
    assert text() == original
    write('[child.a]\nfrom = "missing"\n\n[child.b]\nfrom = "missing"\n\n'
          "[defaults.child.a]\n")
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.attachment("defaults", "b"), {},
                           available=every)
    assert text() == original


def test_changing_a_seats_non_codex_harness_beside_a_broken_child_is_accepted():
    write('[child.a]\nbogus = 1\n\n[defaults.child.a]\n\n'
          '[seat.planner]\nharness = "claude"\n')
    saved = presets.save("seat", "planner", {"harness": "grok"}, available=every)
    assert saved.preset.values["harness"] == "grok"
    assert 'harness = "grok"' in text()


def test_new_errors_counts_a_duplicate_error_as_new():
    problem = presets.Problem("seat.planner", None, "no child preset is named "
                              "'missing'", "moxi launcher presets list shows them",
                              code="unknown-child", child="a")
    assert presets._new_errors([problem], [problem]) == []
    assert presets._new_errors([problem], [problem, problem]) == [problem]
    assert presets._new_errors([problem, problem], [problem]) == []


def test_adding_a_brief_set_two_ways_beside_a_refused_brief_from_is_refused():
    problems = children.check_child_problems(
        "probe", {**VALID, "brief_from": 5, "brief": "x", "brief_file": "/x.md"},
        "claude", available=every, conditions=every)
    assert any("brief is set two ways" in p.problem for p in problems)
    assert any("brief_from" in p.problem for p in problems)
    write('[child.a]\nbrief_from = 5\ntarget = ["slot"]\n'
          'delivery = "with-prompt"\nlifetime = "until-report"\n')
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.definition("a"),
                           {"brief": "x", "brief_file": "/x.md"}, available=every)
    assert text() == original


def test_adding_a_rule_error_in_an_attachment_whose_from_does_not_resolve_is_refused():
    write('[child.a]\nfrom = "missing"\ntarget = ["slot"]\n'
          'delivery = "with-prompt"\nlifetime = "until-report"\n\n'
          '[seat.planner]\nharness = "claude"\n\n[seat.planner.child.a]\n')
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save_child(presets.ChildTable.attachment("seat", "a", "planner"),
                           {"brief": "x", "brief_file": "/x.md"}, available=every)
    assert text() == original


def test_removing_a_broken_table_passes():
    write('[child.broken]\nfrom = "missing"\n\n[seat.planner]\nharness = "claude"\n'
          '\n[seat.planner.child.broken]\n')
    presets.remove_child(presets.ChildTable.attachment("seat", "broken", "planner"),
                         available=every)
    assert presets.read().get("seat", "planner").children == {}
    presets.remove_child(presets.ChildTable.definition("broken"), available=every)
    assert presets.read().children == {}


def test_removing_a_definition_still_referenced_is_refused_without_a_write():
    write("[child.reviewer]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\n\n[seat.planner]\nharness = \"claude\"\n"
          "\n[seat.planner.child.reviewer]\n")
    original = text()
    with pytest.raises(presets.Unsaved) as caught:
        presets.remove_child(presets.ChildTable.definition("reviewer"), available=every)
    assert caught.value.code == "unknown-child" and text() == original


def test_an_attachment_save_is_atomic_with_flat_rows_and_detach_is_explicit():
    write("[child.reviewer]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\n\n[seat.planner]\nharness = \"claude\"\n")
    saved = presets.save("seat", "planner", {"identity": "planner"},
                         child_values={"reviewer": {"name": "review"}}, available=every)
    assert saved.preset.values["identity"] == "planner"
    assert dict(saved.preset.children["reviewer"]) == {"name": "review"}
    presets.save("seat", "planner", {}, detached_children=["reviewer"], available=every)
    assert presets.read().get("seat", "planner").children == {}


def test_a_stale_attachment_map_refuses_an_atomic_seat_save():
    write('[child.reviewer]\ntarget = ["slot"]\ndelivery = "with-prompt"\n'
          'lifetime = "until-report"\n\n[seat.planner]\nharness = "claude"\n\n'
          '[seat.planner.child.reviewer]\nname = "current"\n')
    original = text()
    with pytest.raises(presets.PresetChanged) as caught:
        presets.save("seat", "planner", {"identity": "planner"},
                     was_children={"reviewer": {"name": "stale"}}, available=every)
    assert caught.value.rows == ("child.reviewer.name",)
    assert text() == original


def test_new_nested_tables_keep_the_following_preset_separate_after_a_detach():
    write('[child.a]\ntarget = ["slot"]\ndelivery = "with-prompt"\n'
          'lifetime = "until-report"\n\n[child.b]\ntarget = ["slot"]\n'
          'delivery = "with-prompt"\nlifetime = "until-report"\n\n'
          '[seat.one]\nharness = "claude"\n\n[seat.two]\nharness = "claude"\n')
    for name in ("a", "b"):
        presets.save_child(presets.ChildTable.attachment("seat", name, "one"),
                           {"name": "a"} if name == "a" else {}, available=every)
    presets.remove_child(presets.ChildTable.attachment("seat", "a", "one"),
                         available=every)
    assert '[seat.one.child.b]\n\n[seat.two]' in text()


def test_an_attachment_from_is_refused_even_when_it_was_written_by_hand():
    write("[child.base]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\n\n[seat.planner]\nharness = \"claude\"\n"
          "\n[seat.planner.child.base]\nfrom = \"other\"\n")
    problems = presets.check(available=every)
    assert any(problem.where == "seat.planner" and problem.code == "child-key"
               and "cannot set from" in problem.problem for problem in problems)
    original = text()
    with pytest.raises(children.ChildRefused):
        presets.save_child(presets.ChildTable.attachment("seat", "base", "planner"),
                           {"from": "other"}, available=every)
    assert text() == original


def test_a_definition_uses_its_attachment_harness_not_the_defaults_harness(monkeypatch):
    write("[defaults]\nharness = \"claude\"\n\n[child.reviewer]\n"
          "target = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\n\n[seat.planner]\nharness = \"grok\"\n"
          "\n[seat.planner.child.reviewer]\n")
    seen = []
    original = children.check_child

    def checked(name, values, harness, **kw):
        seen.append((name, harness))
        return original(name, values, harness, **kw)

    monkeypatch.setattr(children, "check_child", checked)
    assert presets.check(available=every) == []
    assert seen and {harness for name, harness in seen if name == "reviewer"} == {
        "grok"}


def test_a_defaults_harness_change_rechecks_its_attached_child(monkeypatch):
    write('[defaults]\nharness = "grok"\n\n[child.reviewer]\n'
          'target = ["slot"]\ndelivery = "with-prompt"\n'
          'lifetime = "until-report"\n\n[defaults.child.reviewer]\n')
    seen = []
    original_check = children.check_child

    def checked(name, values, harness, **kw):
        seen.append((name, harness))
        if harness == "claude":
            raise children.ChildRefused("child-key", name, "not on claude",
                                        "use grok")
        return original_check(name, values, harness, **kw)

    monkeypatch.setattr(children, "check_child", checked)
    assert presets.check(available=every) == []
    write(text().replace('harness = "grok"', 'harness = "claude"'))
    problems = presets.check(available=every)
    assert ("reviewer", "grok") in seen and ("reviewer", "claude") in seen
    assert any(problem.code == "child-key" and problem.problem == "not on claude"
               for problem in problems)


def test_root_copy_derived_snapshot_and_shadow_seeds_stay_one_level():
    root = children.Saved("root", MappingProxyType(dict(VALID)), "memory")
    derived_values = {"from": "root", "name": "derived"}
    derived = children.Saved("derived", MappingProxyType(derived_values), "memory")
    cat = children.Catalogue(modules={"root": root, "derived": derived})
    assert children.customization(cat, "root")["copy"] == {"from": "root"}
    derived_seeds = children.customization(cat, "derived")
    assert "from" not in derived_seeds["copy"] and derived_seeds["copy"] == {
        **VALID, "name": "derived"}
    assert children.customization(cat, "root")["edit"] == VALID


def test_a_sparse_user_child_can_start_from_memorys_shipped_child_and_reveal_it(
        monkeypatch):
    memory = next(entry for entry in modules.extensions(children.GROUP)
                  if entry.module == "memory")
    monkeypatch.setattr(children, "_module_entries",
                        lambda entries: list(entries) if entries is not None else [memory])
    shipped = children.Catalogue.of({}).saved("subconscious")
    assert shipped.origin == "memory" and shipped.values["brief_from"] == "memory.recall"
    saved = presets.save_child(presets.ChildTable.definition("mine"),
                               {"from": "subconscious", "name": "mine"},
                               available=every)
    assert dict(saved.values) == {"from": "subconscious", "name": "mine"}
    resolved = children.Catalogue.of(presets.read().children).resolved("mine")
    assert resolved.origin == "user" and resolved.values["brief_from"] == "memory.recall"

    seed = children.customization(children.Catalogue.of({}), "subconscious")["edit"]
    presets.save_child(presets.ChildTable.definition("subconscious"), seed,
                       available=every)
    assert children.Catalogue.of(presets.read().children).saved("subconscious").origin == "user"
    presets.save("seat", "planner", {"harness": "claude", "identity": "planner"},
                 child_values={"subconscious": {}}, available=every)
    presets.remove_child(presets.ChildTable.definition("subconscious"), available=every)
    found = presets.read()
    cat = children.Catalogue.of(found.children)
    assert cat.saved("subconscious").origin == "memory"
    assert presets.resolve(Request(seat="planner", cwd="/work"), presets=found,
                           available=every).children[0].preset == "subconscious"


def test_wrong_types_multi_level_bases_and_report_errors_leave_the_file_unchanged(monkeypatch):
    root = children.Saved("root", MappingProxyType(dict(VALID)), "memory")
    derived = children.Saved("derived", MappingProxyType({"from": "root"}), "memory")
    monkeypatch.setattr(children, "shipped",
                        lambda entries=None: ({"root": root, "derived": derived}, {}))
    write("# stays\n")
    original = text()
    refused = [
        {**VALID, "context_turns": "four"},
        {"from": "derived"},
        {**VALID, "report": {"tries": "two"}},
    ]
    for number, values in enumerate(refused):
        with pytest.raises(presets.Unsaved):
            presets.save_child(presets.ChildTable.definition(f"bad{number}"), values,
                               available=every)
        assert text() == original


def test_cyclic_from_and_an_unknown_key_through_save_child_leave_bytes_unchanged():
    write('[child.a]\ntarget = ["slot"]\ndelivery = "with-prompt"\n'
          'lifetime = "until-report"\n\n[child.b]\nfrom = "a"\n')
    original = text()
    with pytest.raises(presets.Unsaved) as cyclic:
        presets.save_child(presets.ChildTable.definition("a"), {"from": "b"},
                           available=every)
    assert cyclic.value.code == "child-key" and text() == original
    with pytest.raises(presets.Unsaved) as unknown:
        presets.save_child(presets.ChildTable.definition("x"), {**VALID, "bogus": 1},
                           available=every)
    assert unknown.value.code == "child-key" and "bogus" in unknown.value.problem
    assert text() == original


def test_default_seat_and_project_attachments_resolve_in_order_and_empty_is_attached():
    write("[child.reviewer]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\nname = \"saved\"\n"
          "\n[seat.planner]\nharness = \"claude\"\n"
          "\n[project.work]\nharness = \"claude\"\n")
    presets.save_child(presets.ChildTable.attachment("defaults", "reviewer"),
                       {"name": "default"}, available=every)
    presets.save_child(presets.ChildTable.attachment("seat", "reviewer", "planner"),
                       {"name": "seat"}, available=every)
    presets.save_child(presets.ChildTable.attachment("project", "reviewer", "work"),
                       {}, available=every)
    found = presets.read()
    assert dict(found.projects["work"].children["reviewer"]) == {}
    seat = presets.resolve(Request(seat="planner", cwd="/work"), presets=found,
                           available=every)
    project = presets.resolve(Request(project_preset="work", cwd="/work"), presets=found,
                              available=every)
    assert [child.name for child in seat.children] == ["seat"]
    assert [child.name for child in project.children] == ["default"]
    left = presets.resolve(Request(seat="planner", cwd="/work",
                                   left_out=("child.reviewer",)),
                             presets=found, available=every)
    assert left.children == ()


def test_a_parent_harness_change_rechecks_the_attached_child_and_its_base(monkeypatch):
    write("[child.base]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\n\n[child.derived]\nfrom = \"base\"\n"
          "\n[seat.planner]\nharness = \"grok\"\n"
          "\n[seat.planner.child.derived]\n")
    seen = []
    original_check = children.check_child

    def checked(name, values, harness, **kw):
        seen.append((name, harness))
        if harness == "claude":
            raise children.ChildRefused("child-key", name, "not on claude",
                                        "use grok")
        return original_check(name, values, harness, **kw)

    monkeypatch.setattr(children, "check_child", checked)
    assert presets.check(available=every) == []
    assert {name for name, harness in seen if harness == "grok"} >= {
        "base", "derived"}
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save("seat", "planner", {"harness": "claude"}, available=every)
    assert text() == original


def test_generated_child_fields_mark_not_yet_values_and_hide_from_on_attachments():
    fields = pagehandlers.child_fields("claude", every)
    context = next(field for field in fields["definition_fields"]
                   if field["name"] == "context")
    lifetime = next(field for field in fields["definition_fields"]
                    if field["name"] == "lifetime")
    assert context["not_yet"] == []
    assert lifetime["not_yet"] == ["with-parent"]
    assert "from" not in {field["name"] for field in fields["attachment_fields"]}
    assert {field["name"] for field in fields["report_fields"]} >= {"to", "references"}


def test_cli_sets_lists_and_removes_a_child_with_origin_and_shadow(capsys):
    code = cli.main(["presets", "set", "child", "reviewer", "target=['slot']",
                     "delivery=with-prompt", "lifetime=until-report",
                     "report.tries=2"])
    assert code == codes.OK
    capsys.readouterr()
    code = cli.main(["presets", "list", "child", "--json"])
    listed = json.loads(capsys.readouterr().out)
    assert code == codes.OK and listed["children"] == [{
        "name": "reviewer", "origin": "user", "user": True, "from": None,
        "shadows": None, "attachments": 0}]
    assert cli.main(["presets", "remove", "child", "reviewer"]) == codes.OK
    assert not presets.read().children

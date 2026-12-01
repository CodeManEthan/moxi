"""Writing child definitions and attachments through the shared candidate-file check."""

from __future__ import annotations

import json
from types import MappingProxyType

import pytest
from moxi import exit as codes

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
          "lifetime = \"until-report\"\n\n[seat.planner]\nharness = \"codex\"\n"
          "\n[seat.planner.child.reviewer]\n")
    seen = []
    original = children.check_child

    def checked(name, values, harness, **kw):
        seen.append((name, harness))
        return original(name, values, harness, **kw)

    monkeypatch.setattr(children, "check_child", checked)
    assert presets.check(available=every) == []
    assert seen and {harness for name, harness in seen if name == "reviewer"} == {"codex"}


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


def test_a_sparse_user_child_can_start_from_a_shipped_child_and_a_shadow_can_reveal_it(
        monkeypatch):
    shipped = children.Saved("subconscious", MappingProxyType(dict(VALID)), "memory")
    monkeypatch.setattr(children, "shipped",
                        lambda entries=None: ({"subconscious": shipped}, {}))
    saved = presets.save_child(presets.ChildTable.definition("mine"),
                               {"from": "subconscious", "name": "mine"},
                               available=every)
    assert dict(saved.values) == {"from": "subconscious", "name": "mine"}
    resolved = children.Catalogue.of(presets.read().children).resolved("mine")
    assert resolved.origin == "user" and resolved.values["target"] == ["slot"]

    seed = children.customization(children.Catalogue.of({}), "subconscious")["edit"]
    presets.save_child(presets.ChildTable.definition("subconscious"), seed,
                       available=every)
    assert children.Catalogue.of(presets.read().children).saved("subconscious").origin == "user"
    presets.remove_child(presets.ChildTable.definition("subconscious"), available=every)
    assert children.Catalogue.of(presets.read().children).saved("subconscious").origin == "memory"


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
          "\n[seat.planner]\nharness = \"codex\"\n"
          "\n[seat.planner.child.derived]\n")
    seen = []
    original_check = children.check_child

    def checked(name, values, harness, **kw):
        seen.append((name, harness))
        if harness == "claude":
            raise children.ChildRefused("child-key", name, "not on claude", "use codex")
        return original_check(name, values, harness, **kw)

    monkeypatch.setattr(children, "check_child", checked)
    assert presets.check(available=every) == []
    assert {name for name, harness in seen if harness == "codex"} >= {"base", "derived"}
    original = text()
    with pytest.raises(presets.Unsaved):
        presets.save("seat", "planner", {"harness": "claude"}, available=every)
    assert text() == original


def test_generated_child_fields_mark_not_yet_values_and_hide_from_on_attachments():
    fields = pagehandlers.child_fields("claude", every)
    context = next(field for field in fields["definition_fields"]
                   if field["name"] == "context")
    assert context["not_yet"] == ["prompt", "recent-turns"]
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

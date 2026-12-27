"""Writing a preset (`presets.save`, `presets.remove`): a preset holds only the rows set in
it, a cleared row's key goes with its line, an inline brief is kept byte for byte, a new
preset starts from another's own keys, the check refuses before anything is written, a
table changed on disk refuses `preset-changed`, a rename is one edit, and every other byte
of the file stays."""

from __future__ import annotations

import json

import pytest
from moxi import exit as codes
from moxi import files
from moxi.config import ConfigError

from launcher_rooted import rooted
from moxi_dev.testing import toml_string
from moxi_launcher import catalog, presets


def only(*names):
    """An `available` answering yes for `names` only."""
    return lambda name: name in names


NONE = only()


def write(text: str) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode("utf-8"))


def text() -> str:
    return presets.path().read_bytes().decode("utf-8")


def save(kind, name, values=None, cleared=(), was=None, **kw):
    kw.setdefault("available", NONE)
    return presets.save(kind, name, values or {}, cleared, was, **kw)


FILE = f"""\
# My presets.
[defaults]
model = "opus"  # every launch

[seat.planner]
harness = "claude"  # the planner runs on claude
model = "sonnet"
brief = '''
plan the "next" step,
  then stop
'''
effort = "high"

# The project presets.
[project.moxi]
harness = "codex"
cwd = {toml_string(rooted("/work/moxi"))}
search = true
"""


# -- what a save writes ---------------------------------------------------------------------

def test_a_new_preset_goes_at_the_files_end_and_holds_only_the_rows_set():
    write(FILE)
    saved = save("seat", "coder", {"harness": "claude", "effort": "low"})
    assert saved.changed and dict(saved.preset.values) == {"harness": "claude",
                                                           "effort": "low"}
    assert text() == FILE + '\n[seat.coder]\nharness = "claude"\neffort = "low"\n'
    # The layers under it are not copied in: [defaults]' model stays there alone.
    assert dict(presets.read().get("seat", "coder").values) == {"harness": "claude",
                                                                "effort": "low"}


def test_a_value_the_same_as_the_layers_under_it_is_written():
    write(FILE)
    save("seat", "coder", {"model": "opus"})
    assert dict(presets.read().get("seat", "coder").values) == {"model": "opus"}


def test_a_value_the_same_as_the_layers_under_it_is_written_into_a_preset_held():
    write(FILE)
    save("seat", "planner", {"model": "opus"})
    assert text() == FILE.replace('model = "sonnet"', 'model = "opus"')
    save("project", "moxi", {"model": "opus"})
    assert text().endswith('search = true\nmodel = "opus"\n')
    assert presets.read().get("project", "moxi").values["model"] == "opus"


def test_a_missing_file_is_made_with_the_one_table():
    saved = save("project", "web", {"cwd": rooted("/work/web")})
    assert saved.changed
    assert text() == f'[project.web]\ncwd = {toml_string(rooted("/work/web"))}\n'


def test_a_changed_key_keeps_its_place_and_comment_and_a_new_key_goes_after_the_last():
    write(FILE)
    save("seat", "planner", {"harness": "codex", "model": "o3", "sandbox": "read-only"},
         cleared=["effort"])
    want = FILE.replace('harness = "claude"  # the planner', 'harness = "codex"  # the planner')
    want = want.replace('model = "sonnet"', 'model = "o3"')
    want = want.replace('effort = "high"\n', 'sandbox = "read-only"\n')
    assert text() == want


def test_a_cleared_row_goes_with_its_line_and_nothing_else_moves():
    write(FILE)
    saved = save("seat", "planner", cleared=["model", "effort"])
    assert text() == FILE.replace('model = "sonnet"\n', "").replace('effort = "high"\n', "")
    assert "model" not in saved.preset.values


def test_an_inline_brief_neither_set_nor_cleared_is_kept_byte_for_byte():
    write(FILE)
    save("seat", "planner", {"effort": "low"})
    assert text() == FILE.replace('effort = "high"', 'effort = "low"')
    assert presets.read().get("seat", "planner").values["brief"] == (
        'plan the "next" step,\n  then stop\n')


def test_an_inline_brief_is_replaced_or_cleared_only_when_named():
    write(FILE)
    save("seat", "planner", {"brief": "a new brief"})
    assert presets.read().get("seat", "planner").values["brief"] == "a new brief"
    save("seat", "planner", cleared=["brief"])
    assert "brief" not in presets.read().get("seat", "planner").values
    assert "a new brief" not in text()


def test_text_is_read_as_each_rows_type():
    write(FILE)
    save("project", "moxi", {"search": "false",
                              "add_dir": json.dumps([rooted("/a"), rooted("/b")])})
    values = presets.read().get("project", "moxi").values
    assert values["search"] is False
    assert values["add_dir"] == [rooted("/a"), rooted("/b")]
    save("project", "moxi", {"add_dir": [rooted("/c")]})
    assert presets.read().get("project", "moxi").values["add_dir"] == [rooted("/c")]


def test_a_save_that_changes_nothing_writes_nothing(monkeypatch):
    write(FILE)
    wrote = []
    monkeypatch.setattr(files, "atomic_write", lambda *a, **kw: wrote.append(a))
    saved = save("seat", "planner", {"model": "sonnet", "effort": "high"})
    assert not saved.changed and wrote == []
    assert dict(saved.preset.values)["model"] == "sonnet"


# -- start from -----------------------------------------------------------------------------

def test_start_from_copies_the_other_tables_own_keys_and_not_its_layers():
    write(FILE)
    saved = save("seat", "helper", {"effort": "low"}, cleared=["model"], create=True,
                 start_from="seat.planner")
    values = dict(saved.preset.values)
    assert values == {"harness": "claude", "brief": 'plan the "next" step,\n  then stop\n',
                      "effort": "low"}
    # Copied as the table writes them: the brief's literal string, its comment too.
    assert text().startswith(FILE)
    added = text()[len(FILE):]
    assert "brief = '''\nplan the \"next\" step,\n  then stop\n'''" in added
    assert "# the planner runs on claude" in added
    assert 'model = "opus"' not in added


def test_start_from_copies_no_row_of_defaults_the_source_lacks():
    lean = FILE.replace('model = "sonnet"\n', "")
    write(lean)
    saved = save("seat", "helper", {"effort": "low"}, create=True,
                 start_from="seat.planner")
    assert "model" not in saved.preset.values
    added = text()[len(lean):]
    assert added.startswith("\n[seat.helper]\n") and "model" not in added
    assert "model" not in presets.read().get("seat", "helper").values


def test_a_new_preset_without_start_from_starts_with_no_rows():
    write(FILE)
    saved = save("seat", "blank", create=True)
    assert dict(saved.preset.values) == {}
    assert text() == FILE + "\n[seat.blank]\n"


def test_a_new_preset_is_refused_a_taken_name_and_writes_nothing():
    write(FILE)
    with pytest.raises(presets.PresetExists) as caught:
        save("seat", "planner", {"effort": "low"}, create=True)
    assert caught.value.code == "preset-exists" and "planner" in caught.value.problem
    assert text() == FILE


def test_start_from_goes_with_a_new_preset_only():
    write(FILE)
    with pytest.raises(catalog.BadValue):
        save("seat", "planner", start_from="seat.planner")
    with pytest.raises(presets.UnknownPreset):
        save("seat", "x", create=True, start_from="seat.nobody")
    assert text() == FILE


# -- checked before written -----------------------------------------------------------------

def test_an_error_refuses_the_save_with_its_row_and_writes_nothing():
    write(FILE)
    with pytest.raises(presets.Unsaved) as caught:
        save("seat", "planner", {"effort": "loudest"})
    refused = caught.value
    assert refused.row == "effort" and refused.code == "bad-value"
    assert refused.exit_code == codes.USAGE
    assert [(p.key, p.level) for p in refused.problems] == [("effort", "error")]
    assert text() == FILE


def test_two_places_are_refused():
    write(FILE)
    with pytest.raises(presets.Unsaved) as caught:
        save("project", "moxi", {"project": "moxi"})
    assert caught.value.code == "two-places"
    assert text() == FILE


def test_a_refused_new_preset_makes_no_file():
    with pytest.raises(presets.Unsaved):
        save("seat", "x", {"harness": "nope"})
    assert not presets.path().exists()


def test_warnings_come_back_with_the_saved_preset():
    write(FILE)
    saved = save("seat", "planner", {"identity": "planner"})
    assert saved.changed
    assert [(p.key, p.code, p.level) for p in saved.warnings] == [
        ("identity", "needs-module", "warning")]


def test_an_empty_value_or_a_row_both_set_and_cleared_is_refused():
    write(FILE)
    for values in ({"model": ""}, {"model": None}, {"add_dir": []}):
        with pytest.raises(catalog.BadValue) as caught:
            save("seat", "planner", values)
        assert "empty" in caught.value.problem
    with pytest.raises(catalog.BadValue):
        save("seat", "planner", {"model": "x"}, cleared=["model"])
    with pytest.raises(catalog.BadValue):
        save("bench", "planner", {"model": "x"})
    with pytest.raises(catalog.BadValue) as caught:
        save("project", "moxi", {"search": "maybe"})
    assert caught.value.row == "search"
    assert text() == FILE


def test_start_text_off_alone_may_be_saved_as_an_empty_list():
    from moxi_launcher import start_text

    write('[defaults]\nstart_text_off = ["memory"]\n')
    saved = save("seat", "scout", {"identity": "scout", "start_text_off": []})
    assert saved.changed and saved.preset.values["start_text_off"] == []
    assert 'start_text_off = []' in text()
    assert presets.read().get("seat", "scout").values["start_text_off"] == []
    # A launch of the seat gets every start text; one without it goes without memory's.
    seat = presets.layered(presets.Request(seat="scout"), some_target=True)
    assert start_text.names(seat.values) == () and start_text.stamp_value(seat.values) is None
    alone = presets.layered(presets.Request(), some_target=True)
    assert start_text.names(alone.values) == ("memory",)
    before = text()
    for values in ({"start_text_off": ""}, {"start_text_off": None}, {"skills": []},
                   {"add_dir": []}):
        with pytest.raises(catalog.BadValue) as caught:
            save("seat", "scout", values)
        assert "empty" in caught.value.problem
    assert text() == before
    assert presets.EMPTY_LIST_ROW == start_text.ROW


# -- changed on disk ------------------------------------------------------------------------

#: `[seat.planner]` as the page reads it: spelled, the inline brief named with no text.
PLANNER_READ = {"harness": "claude", "model": "sonnet", "brief": "", "effort": "high"}


def test_a_save_over_the_table_as_read_goes_ahead():
    write(FILE)
    saved = save("seat", "planner", {"effort": "low"}, was=PLANNER_READ)
    assert saved.changed
    moxi_read = {"harness": "codex", "cwd": rooted("/work/moxi"), "search": "true"}
    assert save("project", "moxi", {"search": "false"}, was=moxi_read).changed


def test_a_table_changed_since_it_was_read_refuses_naming_the_rows():
    write(FILE)
    hand_edited = FILE.replace('model = "sonnet"', 'model = "haiku"').replace(
        'effort = "high"\n', 'effort = "high"\nagent = "planner"\n')
    write(hand_edited)
    with pytest.raises(presets.PresetChanged) as caught:
        save("seat", "planner", {"effort": "low"}, was=PLANNER_READ)
    refused = caught.value
    assert refused.code == "preset-changed" and refused.rows == ("model", "agent")
    assert "model, agent differ" in refused.problem and "reopen" in refused.hint
    assert text() == hand_edited


def test_a_brief_compares_by_being_there():
    write(FILE.replace("plan the", "replan the"))
    assert save("seat", "planner", {"effort": "low"}, was=PLANNER_READ).changed
    write(FILE)
    without = {k: v for k, v in PLANNER_READ.items() if k != "brief"}
    with pytest.raises(presets.PresetChanged) as caught:
        save("seat", "planner", {"effort": "low"}, was=without)
    assert caught.value.rows == ("brief",)


def test_a_table_gone_since_it_was_read_refuses():
    write(FILE)
    with pytest.raises(presets.PresetChanged) as caught:
        save("seat", "gone", {"effort": "low"}, was={"effort": "high"})
    assert "no longer" in caught.value.problem
    assert text() == FILE


# -- a rename -------------------------------------------------------------------------------

def test_a_rename_is_one_edit_in_the_tables_place():
    write(FILE)
    saved = save("seat", "architect", {"effort": "max"}, old_name="planner",
                 was=PLANNER_READ)
    assert saved.changed and saved.preset.name == "architect"
    assert text() == FILE.replace("[seat.planner]", "[seat.architect]").replace(
        'effort = "high"', 'effort = "max"')
    found = presets.read()
    assert "planner" not in found.seats and "architect" in found.seats


def test_a_rename_to_a_taken_name_or_from_a_missing_one_is_refused():
    write(FILE + '\n[seat.coder]\nharness = "codex"\n')
    before = text()
    with pytest.raises(presets.PresetExists):
        save("seat", "coder", old_name="planner")
    with pytest.raises(presets.UnknownPreset):
        save("seat", "new", old_name="nobody")
    assert text() == before


# -- remove ---------------------------------------------------------------------------------

def test_remove_takes_the_table_out_whole_and_keeps_the_next_tables_comment():
    write(FILE)
    removed = presets.remove("seat", "planner")
    assert removed.name == "planner" and removed.values["effort"] == "high"
    start = FILE.index("[seat.planner]")
    end = FILE.index("# The project presets.")
    assert text() == FILE[:start] + FILE[end:]


def test_remove_of_the_last_table_keeps_the_rest_byte_for_byte():
    write(FILE)
    presets.remove("project", "moxi")
    assert text() == FILE[:FILE.index("[project.moxi]")]


def test_remove_of_a_missing_preset_or_one_changed_on_disk_is_refused():
    write(FILE)
    with pytest.raises(presets.UnknownPreset):
        presets.remove("seat", "nobody")
    with pytest.raises(presets.PresetChanged):
        presets.remove("seat", "planner", was={**PLANNER_READ, "model": "opus"})
    assert text() == FILE
    presets.remove("seat", "planner", was=PLANNER_READ)
    assert "planner" not in presets.read().seats


# -- the file -------------------------------------------------------------------------------

def test_a_file_that_is_not_toml_or_a_held_lock_refuses_and_writes_nothing(monkeypatch):
    write("[seat.a\n")
    with pytest.raises(ConfigError):
        save("seat", "a", {"model": "x"})
    with pytest.raises(ConfigError):
        presets.remove("seat", "a")
    assert text() == "[seat.a\n"

    def held(*args, **kw):
        raise files.LockTimeout(presets.path(), 4321)

    monkeypatch.setattr(files, "edit_toml", held)
    with pytest.raises(presets.PresetsBusy) as caught:
        save("seat", "a", {"model": "x"})
    assert caught.value.code == "busy" and caught.value.exit_code == codes.TEMPFAIL
    assert "pid 4321" in caught.value.problem


def test_a_table_spread_over_an_explicit_kind_header_is_written_in_its_place():
    explicit = '[seat]\n\n[seat.a]\nmodel = "x"\n\n[project.p]\ncwd = "/p"\n'
    write(explicit)
    save("seat", "a", {"effort": "low"})
    save("seat", "b", {"effort": "low"})
    assert text() == ('[seat]\n\n[seat.a]\nmodel = "x"\neffort = "low"\n\n[project.p]\n'
                      'cwd = "/p"\n\n[seat.b]\neffort = "low"\n')
    assert set(presets.read().seats) == {"a", "b"}


def test_remove_among_tables_of_both_kinds_keeps_each_comment_in_its_place():
    spread = (FILE + '\n[seat.coder]\nharness = "codex"\n# the reviewer, next\n'
              '[seat.reviewer]\neffort = "low"\n')
    write(spread)
    presets.remove("seat", "coder")
    assert text() == spread.replace('\n[seat.coder]\nharness = "codex"\n', "\n")
    write(spread)
    presets.remove("seat", "planner")
    start = spread.index("[seat.planner]")
    assert text() == spread[:start] + spread[spread.index("# The project presets."):]
    found = presets.read()
    assert set(found.seats) == {"coder", "reviewer"} and set(found.projects) == {"moxi"}


def test_remove_of_a_last_table_keeps_the_comments_under_it():
    spread = FILE + '\n[seat.coder]\nharness = "codex"\n\n[seat.reviewer]\neffort = "low"\n# end\n'
    write(spread)
    presets.remove("seat", "reviewer")
    assert text() == spread.replace('[seat.reviewer]\neffort = "low"\n', "")
    assert set(presets.read().seats) == {"planner", "coder"}


# -- a preset written as dotted keys --------------------------------------------------------

DOTTED = """\
# Seats written as dotted keys.
seat.coder.harness = "claude"
# between the coder's keys
seat.coder.effort = "high"  # the coder's effort
seat.reviewer.model = "sonnet"

[defaults]
model = "opus"
"""


def test_a_preset_written_as_dotted_keys_is_saved_in_its_place():
    write(DOTTED)
    saved = save("seat", "coder", {"model": "haiku"}, cleared=["effort"])
    assert saved.changed
    assert text() == DOTTED.replace(
        'seat.coder.harness = "claude"\n',
        'seat.coder.harness = "claude"\nseat.coder.model = "haiku"\n').replace(
        'seat.coder.effort = "high"  # the coder\'s effort\n', "")
    assert dict(presets.read().get("seat", "coder").values) == {"harness": "claude",
                                                                "model": "haiku"}
    save("seat", "helper", {"model": "haiku"}, create=True, start_from="seat.reviewer")
    assert dict(presets.read().get("seat", "helper").values) == {"model": "haiku"}


def test_a_dotted_preset_renamed_or_left_with_no_rows_is_refused_and_writes_nothing():
    write(DOTTED)
    for kw in ({"old_name": "coder"}, {"cleared": ["harness", "effort"]}):
        name = "builder" if "old_name" in kw else "coder"
        with pytest.raises(presets.DottedPreset) as caught:
            save("seat", name, **kw)
        assert caught.value.code == "dotted-preset"
        assert "seat.coder is written with dotted keys" in caught.value.problem
        assert caught.value.hint == "write it as a [seat.coder] table, then save again"
        assert text() == DOTTED


def test_remove_of_a_preset_written_as_dotted_keys_takes_its_lines_and_keeps_the_rest():
    write(DOTTED)
    removed = presets.remove("seat", "coder")
    assert dict(removed.values) == {"harness": "claude", "effort": "high"}
    assert text() == DOTTED.replace('seat.coder.harness = "claude"\n', "").replace(
        'seat.coder.effort = "high"  # the coder\'s effort\n', "")
    assert set(presets.read().seats) == {"reviewer"}

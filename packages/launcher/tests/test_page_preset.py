"""A preset written through the launcher's page server: `/api/preset` saves a seat or project preset
as the preset sheet sends it (the rows set, the rows cleared, the table as it read it), answers the
preset as `/api/presets` spells it, and refuses as the sheet shows a refusal: the check's
error with every problem, `preset-changed` with the rows that differ, `preset-exists`;
`/api/preset-remove` takes one out. An inline brief is never sent back."""

from __future__ import annotations

import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from moxi import files
from test_page import get, post

from launcher_rooted import rooted
from moxi_dev.testing import toml_string
from moxi_launcher import pagehandlers, presets, slots

ADD_DIR = [rooted("/a"), rooted("/b")]
ADD_DIR_TEXT = f"[{toml_string(ADD_DIR[0])}, {toml_string(ADD_DIR[1])}]"

FILE = f"""\
[defaults]
model = "opus"

[seat.planner]
harness = "claude"  # on claude
model = "sonnet"
brief = "the planner's brief, kept off the page"
add_dir = {ADD_DIR_TEXT}

# The project presets.
[project.moxi]
harness = "codex"
cwd = {toml_string(rooted("/work/moxi"))}
search = true
"""


@pytest.fixture(autouse=True)
def nothing_installed(monkeypatch):
    """Each test logs each failure class anew, and reads no module as installed."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: False)


def write(text: str) -> None:
    where = presets.path()
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_bytes(text.encode("utf-8"))


def text() -> str:
    return presets.path().read_bytes().decode("utf-8")


def read_back(kind: str, name: str) -> tuple[dict, list[str]]:
    """The preset as `/api/presets` sends it: `was` and `was_rows` for a save of it."""
    status, said, _ = get("/api/presets")
    assert status == 200
    [found] = [p for p in said["presets"] if (p["kind"], p["name"]) == (kind, name)]
    was = {v["name"]: v["items"] if v["items"] is not None else (v["value"] or "")
           for v in found["values"]}
    return was, [v["name"] for v in found["values"]]


def save(body: dict) -> dict:
    status, said = post("/api/preset", body)
    assert status == 200, said
    return said


def test_a_save_of_the_table_as_read_writes_only_what_it_names():
    write(FILE)
    was, rows = read_back("seat", "planner")
    assert was["brief"] == ""
    said = save({"kind": "seat", "name": "planner", "values": {"effort": "high"},
                 "cleared": ["model"], "was": was, "was_rows": rows})
    assert said["refused"] is None and said["changed"] is True and said["rows"] == []
    assert said["problems"] == []
    preset = said["preset"]
    assert (preset["kind"], preset["name"], preset["harness"]) == ("seat", "planner", "claude")
    values = {v["name"]: (v["value"], v["items"]) for v in preset["values"]}
    assert values == {"harness": ("claude", None), "brief": (None, None),
                      "add_dir": (None, ADD_DIR), "effort": ("high", None)}
    assert text() == FILE.replace('model = "sonnet"\n', "").replace(
        f"add_dir = {ADD_DIR_TEXT}\n", f"add_dir = {ADD_DIR_TEXT}\neffort = \"high\"\n")


def test_the_answer_never_carries_the_inline_brief():
    write(FILE)
    was, rows = read_back("seat", "planner")
    status, said = post("/api/preset", {"kind": "seat", "name": "planner",
                                        "values": {"model": "haiku"}, "was": was,
                                        "was_rows": rows})
    assert status == 200 and said["refused"] is None
    assert "kept off the page" not in repr(said)
    assert "the planner's brief, kept off the page" in text()


def test_a_new_preset_is_made_at_the_files_end_and_a_taken_name_refused():
    write(FILE)
    said = save({"kind": "project", "name": "web",
                 "values": {"harness": "codex", "cwd": rooted("/work/web"),
                            "search": "true"}})
    assert said["refused"] is None and said["changed"] is True
    assert text() == (FILE + '\n[project.web]\nharness = "codex"\n'
                      f'cwd = {toml_string(rooted("/work/web"))}\nsearch = true\n')
    said = save({"kind": "project", "name": "web",
                 "values": {"cwd": rooted("/x")}})
    assert said["refused"]["code"] == "preset-exists" and said["preset"] is None


def test_start_from_copies_the_other_presets_own_rows_its_brief_among_them():
    write(FILE)
    said = save({"kind": "seat", "name": "helper", "values": {"model": "haiku"},
                 "start_from": "seat.planner"})
    assert said["refused"] is None
    values = presets.read().get("seat", "helper").values
    assert values["brief"] == "the planner's brief, kept off the page"
    assert values["model"] == "haiku" and "effort" not in values


def test_a_rename_is_answered_under_the_new_name():
    write(FILE)
    was, rows = read_back("seat", "planner")
    said = save({"kind": "seat", "name": "architect", "old_name": "planner", "was": was,
                 "was_rows": rows})
    assert said["refused"] is None and said["preset"]["name"] == "architect"
    assert set(presets.read().seats) == {"architect"}


def test_the_checks_error_refuses_with_its_row_and_every_problem():
    write(FILE)
    was, rows = read_back("seat", "planner")
    said = save({"kind": "seat", "name": "planner", "values": {"effort": "loudest"},
                 "was": was, "was_rows": rows})
    assert said["refused"]["code"] == "bad-value" and said["refused"]["row"] == "effort"
    assert said["refused"]["problem"].startswith("seat.planner: ")
    assert [(p["key"], p["level"]) for p in said["problems"]] == [("effort", "error")]
    assert said["changed"] is False and said["preset"] is None
    assert text() == FILE


def test_a_row_both_set_and_cleared_or_empty_is_refused_in_the_pages_words():
    write(FILE)
    said = save({"kind": "seat", "name": "planner", "values": {"model": "haiku"},
                 "cleared": ["model"]})
    assert said["refused"]["code"] == "bad-value"
    assert said["refused"]["problem"] == "model is both set and cleared"
    said = save({"kind": "seat", "name": "planner", "values": {"model": ""}})
    assert said["refused"]["hint"] == "clear model to leave it to the layers under the preset"
    assert "--unset" not in repr(said) and text() == FILE


def test_a_preset_written_as_dotted_keys_is_saved_and_a_rename_of_it_refused():
    dotted = 'seat.coder.harness = "claude"\n\n[defaults]\nmodel = "opus"\n'
    write(dotted)
    was, rows = read_back("seat", "coder")
    said = save({"kind": "seat", "name": "coder", "values": {"effort": "low"}, "was": was,
                 "was_rows": rows})
    assert said["refused"] is None and said["changed"] is True
    assert text() == dotted.replace('"claude"\n', '"claude"\nseat.coder.effort = "low"\n')
    was, rows = read_back("seat", "coder")
    said = save({"kind": "seat", "name": "builder", "old_name": "coder", "was": was,
                 "was_rows": rows})
    assert said["refused"]["code"] == "dotted-preset"
    assert presets.read().get("seat", "coder").values["effort"] == "low"


def test_warnings_come_back_with_the_saved_preset():
    write(FILE)
    said = save({"kind": "seat", "name": "coder", "values": {"identity": "coder"}})
    assert said["refused"] is None
    assert [(p["key"], p["code"], p["level"]) for p in said["problems"]] == [
        ("identity", "needs-module", "warning")]


def test_a_table_changed_on_disk_refuses_naming_the_rows():
    write(FILE)
    was, rows = read_back("seat", "planner")
    write(FILE.replace('model = "sonnet"', 'model = "haiku"'))
    said = save({"kind": "seat", "name": "planner", "values": {"effort": "high"},
                 "was": was, "was_rows": rows})
    assert said["refused"]["code"] == "preset-changed" and said["rows"] == ["model"]
    assert "reopen" in said["refused"]["hint"]
    assert 'model = "haiku"' in text() and "effort" not in text()


def test_a_row_the_page_reads_but_cant_send_is_compared_by_being_there():
    write(FILE.replace(f"add_dir = {ADD_DIR_TEXT}\n",
                       f"add_dir = {ADD_DIR_TEXT}\nbogus = 1\n"))
    was, rows = read_back("seat", "planner")
    assert "bogus" in rows
    was.pop("bogus")
    said = save({"kind": "seat", "name": "planner", "cleared": ["bogus"], "was": was,
                 "was_rows": rows})
    assert said["refused"] is None and "bogus" not in text()


def test_a_body_key_no_row_has_is_refused_before_the_handler():
    status, said = post("/api/preset", {"kind": "seat", "name": "x",
                                        "values": {"nope": "1"}})
    assert (status, said) == (400, {"error": "unknown key: values.nope"})
    status, _ = post("/api/preset", {"kind": "bench", "name": "x"})
    assert status == 400


def test_a_file_that_is_not_toml_or_a_held_lock_is_a_refusal(monkeypatch):
    write("[seat.a\n")
    said = save({"kind": "seat", "name": "a", "values": {"model": "x"}})
    assert said["refused"]["code"] == "bad-config"
    assert str(presets.path()) not in repr(said)

    def held(*args, **kw):
        raise files.LockTimeout(presets.path(), None)

    monkeypatch.setattr(files, "edit_toml", held)
    said = save({"kind": "seat", "name": "a", "values": {"model": "x"}})
    assert said["refused"]["code"] == "busy"
    status, said = post("/api/preset-remove", {"kind": "seat", "name": "a"})
    assert status == 200 and said["refused"]["code"] == "busy"


def test_an_unexpected_error_is_named_by_its_class_only(monkeypatch):
    def broken(*args, **kw):
        raise RuntimeError("a private detail")

    monkeypatch.setattr(presets, "save", broken)
    said = save({"kind": "seat", "name": "a", "values": {"model": "x"}})
    assert said["refused"]["code"] == "error" and "RuntimeError" in said["refused"]["problem"]
    assert "private detail" not in repr(said)


# -- /api/preset-remove ---------------------------------------------------------------------

def test_remove_takes_the_preset_out_and_keeps_the_next_tables_comment():
    write(FILE)
    was, rows = read_back("seat", "planner")
    status, said = post("/api/preset-remove", {"kind": "seat", "name": "planner",
                                               "was": was, "was_rows": rows})
    assert (status, said) == (200, {"refused": None, "rows": []})
    assert text() == FILE[:FILE.index("[seat.planner]")] + FILE[
        FILE.index("# The project presets."):]


def test_remove_refuses_a_missing_preset_and_one_changed_on_disk():
    write(FILE)
    status, said = post("/api/preset-remove", {"kind": "seat", "name": "nobody"})
    assert status == 200 and said["refused"]["code"] == "no-preset"
    was, rows = read_back("project", "moxi")
    write(FILE.replace("search = true", "search = false"))
    status, said = post("/api/preset-remove", {"kind": "project", "name": "moxi",
                                               "was": was, "was_rows": rows})
    assert said["refused"]["code"] == "preset-changed" and said["rows"] == ["search"]
    assert "[project.moxi]" in text()


# -- the side sheet's own bodies ------------------------------------------------------------

WEB = Path(__file__).resolve().parents[1] / "web"
REPO = Path(__file__).resolve().parents[3]

#: Reads the page's answers and one change on stdin and prints the body the side sheet
#: sends for it, through the sheet's own `openSheet`, `adoptForms`, `editField`,
#: `editName`, `presetSave` and `presetRemove`, as the piece reads a sheet.
SHEET_BODY = """
import { pathToFileURL } from "node:url";
const panel = await import(pathToFileURL(process.argv[1]).href);
const model = await import(pathToFileURL(process.argv[2]).href);
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const { catalog, presets, form, base, kind, name, edit, rename, remove } = JSON.parse(raw);
const held = panel.parsePresets(presets).presets.find((one) => one.kind === kind && one.name === name);
const shown = panel.parseForm(form);
const fields = model.presentFields(panel.fieldsFor(panel.parseCatalog(catalog), shown.harness), shown,
  { kind, name });
let sheet = model.adoptForms(model.openSheet(held), fields, shown, panel.parseForm(base), false);
if (edit) sheet = model.editField(sheet, sheet.fields.find((one) => one.name === edit.name), edit);
if (rename) sheet = model.editName(sheet, rename);
process.stdout.write(JSON.stringify(remove ? model.presetRemove(sheet) : model.presetSave(sheet)));
"""


def sheet_body(name: str, *, edit: dict | None = None, rename: str | None = None,
               remove: bool = False) -> dict:
    """The body the side sheet sends for the seat `name`, read as the page reads it."""
    answers = {key: get(path, query)[1] for key, path, query in (
        ("catalog", "/api/catalog", ""), ("presets", "/api/presets", ""),
        ("form", "/api/form", f"seat={name}"), ("base", "/api/form", "harness=claude"))}
    done = subprocess.run(
        [shutil.which("node"), "--input-type=module", "-e", SHEET_BODY, "--",
         str(WEB / "src" / "panel.ts"), str(WEB / "src" / "sheet-model.ts")],
        input=json.dumps({**answers, "kind": "seat", "name": name, "edit": edit,
                          "rename": rename, "remove": remove}),
        capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def seats() -> dict:
    return tomllib.loads(presets.path().read_text()).get("seat", {})


@pytest.mark.skipif(shutil.which("node") is None or not (REPO / "node_modules").is_dir(),
                    reason="needs node and the root npm ci")
def test_a_seat_saved_with_an_empty_start_text_off_is_changed_renamed_and_removed():
    write('[defaults]\nstart_text_off = ["memory"]\n\n'
          '[seat.scout]\nharness = "claude"\nmodel = "opus"\nstart_text_off = []\n')
    body = sheet_body("scout", edit={"name": "model", "value": "sonnet"})
    assert body["was"]["start_text_off"] == []
    status, said = post("/api/preset", body)
    assert status == 200 and said["refused"] is None, said
    assert seats()["scout"] == {"harness": "claude", "model": "sonnet", "start_text_off": []}
    status, said = post("/api/preset", sheet_body("scout", rename="lookout"))
    assert status == 200 and said["refused"] is None, said
    assert seats() == {"lookout": {"harness": "claude", "model": "sonnet",
                                   "start_text_off": []}}
    status, said = post("/api/preset-remove", sheet_body("lookout", remove=True))
    assert status == 200 and said["refused"] is None, said
    assert seats() == {}


@pytest.mark.skipif(shutil.which("node") is None or not (REPO / "node_modules").is_dir(),
                    reason="needs node and the root npm ci")
@pytest.mark.parametrize("defaults, saved", [('start_text_off = ["memory"]\n', []),
                                             ("", None)])
def test_emptying_start_text_off_saves_it_empty_over_the_defaults_and_clears_it_without(
        defaults, saved):
    write(f'[defaults]\n{defaults}\n[seat.scout]\nharness = "claude"\n'
          f'start_text_off = ["notes"]\nadd_dir = [{toml_string(ADD_DIR[0])}]\n')
    body = sheet_body("scout", edit={"name": "start_text_off", "remove": "notes"})
    status, said = post("/api/preset", body)
    assert status == 200 and said["refused"] is None, said
    expected = {"harness": "claude", "add_dir": [ADD_DIR[0]]}
    if saved is not None:
        expected["start_text_off"] = saved
    assert seats()["scout"] == expected
    status, said = post("/api/preset", sheet_body("scout", edit={"name": "add_dir",
                                                                 "remove": ADD_DIR[0]}))
    assert status == 200 and said["refused"] is None, said
    assert "add_dir" not in seats()["scout"]

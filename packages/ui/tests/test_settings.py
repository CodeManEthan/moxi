"""The settings view: descriptors from `moxi config show --json`, switch tables as one
toggle per entry, and writes through `moxi config set` and `unset` in a child, both
through the functions and through a real shell."""

from __future__ import annotations

import json
import ntpath
import os
import posixpath
import socket
import subprocess
import time
from pathlib import PurePosixPath, PureWindowsPath

import pytest
from moxi_ui.loopback.api import Conflict, Refused
from moxi.paths import Layout, python
from moxi_dev.testing import WINDOWS, timed_slack
from moxi_ui import api as ui_api
from moxi_ui import settings
from moxi_ui.page import PAGE
from moxi_ui.settings import MARK_NEXT_START, MARK_NOW, MARK_SWITCH
from test_snapshot import site  # noqa: F401 - the fixture


def _key(name, type_, value, default=None, *, read="use", source="default", **extra):
    return {"name": name, "type": type_, "default": default, "doc": f"the {name}",
            "values": None, "read": read, "env": None, "needs": None, "items": None,
            "value": value, "source": source, **extra}


#: A recorded `show --json` with a key of each of the eight types.
EIGHT = [
    _key("on", "bool", value=True, default=False, source="file"),
    _key("count", "int", 3, 1, read="start"),
    _key("ratio", "float", 0.5, 1.0),
    _key("name", "string", "-x y", "", env="MOXI_DEMO_NAME", source="env"),
    _key("dir", "path", "/a/b", None),
    _key("mode", "enum", "fast", "slow", values=["slow", "fast"]),
    _key("tags", "list", ["a", "b c"], [], items="str"),
    _key("extra", "table", {"a": 1, "b c": [True, "x"]}, {}),
]


def _by_name(keys):
    return {key["name"]: key for key in keys}


def test_each_of_the_eight_types_gives_a_descriptor_spelled_as_set_takes_it():
    keys = _by_name(settings.descriptor("demo", item, present=["demo"]) for item in EIGHT)
    assert {name: key["value"] for name, key in keys.items()} == {
        "on": "true", "count": "3", "ratio": "0.5", "name": "-x y", "dir": "/a/b",
        "mode": "fast", "tags": '["a", "b c"]', "extra": '{a = 1, "b c" = [true, "x"]}'}
    assert keys["tags"]["value_items"] == ["a", "b c"] and keys["on"]["value_items"] is None
    assert keys["dir"]["default"] is None and keys["count"]["default"] == "1"
    assert keys["mode"]["values"] == ["slow", "fast"]
    assert keys["count"]["mark"] == MARK_NEXT_START and keys["on"]["mark"] == MARK_NOW
    assert "MOXI_DEMO_NAME" in keys["name"]["note"] and keys["on"]["note"] is None
    assert not any(key["switch_table"] or key["entries"] for key in keys.values())
    # A table that is not a switch table is a TOML text box: no entries.
    assert keys["extra"]["type"] == "table" and keys["extra"]["entries"] is None
    # Every descriptor holds exactly the keys the route declares.
    assert all(set(key) == set(settings.KEY_SHAPE.items) for key in keys.values())


def test_the_marks_a_daemon_switch_the_shell_port_and_an_absent_module():
    switch = _key("enabled", "bool", value=False, default=False)
    port = _key("port", "int", 8460, 8460, read="start")
    needs = _key("hook", "bool", value=False, default=False, needs="turns")
    assert settings.descriptor("demo", switch, switches={"enabled"})["mark"] == MARK_SWITCH
    assert settings.descriptor("ui", port, platform="linux")["mark"] == \
        "applies after `moxi install ui`"
    assert settings.descriptor("ui", port, platform="win32")["mark"] == \
        "applies when the shell next starts"
    off = settings.descriptor("demo", needs, present=["demo"])
    assert off["needs_absent"] and "turns" in off["note"]
    assert not settings.descriptor("demo", needs, present=["demo", "turns"])["needs_absent"]
    assert settings.switches_of({"daemons": {"d": {"switch": "enabled"}, "e": {}}}) == {"enabled"}


def _switch_table(**extra):
    return _key("jobs", "table", {"a": True, "b": False}, {}, source="file", items="bool",
                switch_table=True, **extra)


def test_a_switch_table_is_one_toggle_per_entry_the_union_of_file_and_names():
    item = _switch_table(entries=[
        {"name": "a", "value": True, "source": "file", "named_by": ["timer:sweep"]},
        {"name": "b", "value": False, "source": "file", "named_by": []},
        {"name": "c", "value": False, "source": "default", "named_by": ["daemon:watch"]},
    ])
    key = settings.descriptor("demo", item)
    assert key["switch_table"] and key["declarations"] is None
    toggles = {entry["name"]: entry for entry in key["entries"]}
    assert [(e["key"], e["value"], e["source"]) for e in key["entries"]] == [
        ("jobs.a", True, "file"), ("jobs.b", False, "file"), ("jobs.c", False, "default")]
    assert toggles["c"]["mark"] == MARK_SWITCH
    assert toggles["a"]["mark"] == MARK_NOW and toggles["b"]["mark"] == MARK_NOW
    # A toggle writes its entry; reset unsets that entry.
    assert settings.change_argv("demo", "jobs.c", value="true")[5:] == [
        "set", "--by", "ui", "--", "demo", "jobs.c", "true"]
    assert settings.change_argv("demo", "jobs.c", unset=True)[5:] == [
        "unset", "--by", "ui", "--", "demo", "jobs.c"]


def test_a_switch_table_whose_declarations_are_unavailable_shows_the_file_and_why():
    item = _switch_table(entries=[
        {"name": "a", "value": True, "source": "file", "named_by": []},
        {"name": "b", "value": False, "source": "file", "named_by": []}],
        declarations="unavailable", reason="UNITS_FROM failed: boom")
    key = settings.descriptor("demo", item)
    assert [entry["key"] for entry in key["entries"]] == ["jobs.a", "jobs.b"]
    assert key["declarations"] == "unavailable"
    assert "UNITS_FROM failed: boom" in key["reason"] and "can't be listed" in key["reason"]


# --- what the page reads beside each key --------------------------------------------------


PAGE_FIELDS = {"label": "Port", "line": "Where it listens.", "common": True, "group": "Waits",
               "unit": "seconds", "pick": True, "elsewhere": None,
               "choices": [{"value": "slow", "words": "Slow"}],
               "hurts": {"when": "off", "says": "turns it off", "confirm": "It goes.",
                         "stays": False},
               "terminal": {"on": "moxi demo enable", "off": "moxi demo disable"}}


def test_a_key_carries_its_page_fields_and_an_older_core_without_them_reads_as_none():
    key = settings.descriptor("demo", _key("count", "int", 3, 1, **PAGE_FIELDS))
    assert {field: key[field] for field in PAGE_FIELDS} == PAGE_FIELDS
    bare = settings.descriptor("demo", _key("count", "int", 3, 1))
    assert {field: bare[field] for field in PAGE_FIELDS} == {
        "label": None, "line": None, "common": False, "group": None, "unit": None,
        "pick": False, "elsewhere": None, "choices": None, "hurts": None, "terminal": None}
    # A field of the wrong shape reads as absent, so the answer keeps its declared shape.
    odd = settings.descriptor("demo", _key("count", "int", 3, 1, label=4, common="yes",
                                           hurts={"when": "off"}, terminal={"on": "x"},
                                           choices=[{"value": "a"}, "b"]))
    assert odd["label"] is None and odd["common"] is False and odd["hurts"] is None
    assert odd["terminal"] is None and odd["choices"] == []
    from moxi_ui.loopback.routes import project
    project(key, settings.KEY_SHAPE, strict=True)
    project(bare, settings.KEY_SHAPE, strict=True)


def test_each_key_carries_its_value_as_json_and_whether_it_is_not_the_default():
    keys = _by_name(settings.descriptor("demo", item) for item in EIGHT)
    assert {name: json.loads(key["json"]) for name, key in keys.items()} == {
        item["name"]: item["value"] for item in EIGHT}
    assert {name: json.loads(key["default_json"]) for name, key in keys.items()} == {
        item["name"]: item["default"] for item in EIGHT}
    assert {name for name, key in keys.items() if key["changed"]} == {
        "on", "count", "ratio", "name", "dir", "mode", "tags", "extra"}
    same = [_key("on", "bool", value=False, default=False), _key("count", "int", 1, 1),
            _key("ratio", "float", 1.0, 1), _key("tags", "list", ["a"], ["a"]),
            _key("extra", "table", {"a": [1]}, {"a": [1]}),
            # A path whose default is empty reads none.
            _key("dir", "path", None, ""),
            _key("mode", "enum", "slow", "slow", values=["slow", "fast"])]
    assert not any(settings.descriptor("demo", item)["changed"] for item in same)
    assert settings.descriptor("demo", _key("dir", "path", "/a", ""))["json"] == '"/a"'
    assert settings.descriptor("demo", _key("dir", "path", None, ""))["json"] == "null"
    # A path default under the home folder reads as the value the home gives it.
    env = {"HOME": "/h", "USERPROFILE": "/h"}
    assert not settings.descriptor("demo", _key("dir", "path", "/h/x", "~/x"), env=env)["changed"]
    assert settings.descriptor("demo", _key("dir", "path", "/h/y", "~/x"), env=env)["changed"]
    # A list of tables travels whole, so the page never parses TOML.
    rows = [{"name": "claude", "skills": ""}, {"name": "codex", "skills": "/s"}]
    assert json.loads(settings.descriptor("moxi", _key("harnesses", "list", rows, []))["json"]) \
        == rows
    assert json.loads(settings.descriptor("moxi", _key("harnesses", "list", [], rows))[
        "default_json"]) == rows
    # A value JSON can't hold reads null.
    assert settings.descriptor("demo", _key("ratio", "float", float("nan"), 1.0))["json"] == "null"


def test_a_path_default_compares_as_a_path_with_windows_separators_and_case(monkeypatch):
    # The value `config show` prints on Windows, against a default under the home folder.
    monkeypatch.setattr(settings, "_paths", ntpath)
    monkeypatch.setattr(settings, "home", lambda env: PureWindowsPath(r"C:\Users\u\ui-shell16"))

    def changed(value, default):
        return settings.is_changed({"type": "path", "value": value, "default": default})

    assert not changed(r"C:\Users\u\ui-shell16\notes", "~/notes")
    assert not changed(r"C:\Users\u\ui-shell16\notes\a", "~/notes/a")
    assert not changed("c:\\users\\U\\ui-shell16\\Notes\\", "~/notes")
    assert not changed(r"C:\Users\u\ui-shell16", "~")
    assert not changed("C:/Users/u/ui-shell16/notes", "~/notes")
    assert changed(r"C:\Users\u\ui-shell16\notes2", "~/notes")
    assert changed(r"D:\Users\u\ui-shell16\notes", "~/notes")
    assert not changed(None, "")
    assert changed(r"C:\x", "")


def test_a_path_default_compares_as_a_path_on_posix(monkeypatch):
    monkeypatch.setattr(settings, "_paths", posixpath)
    # A POSIX home on any system (a `Path` on Windows spells `/h` as `\h`).
    monkeypatch.setattr(settings, "home", lambda env=None: PurePosixPath("/h"))
    env = {"HOME": "/h"}

    def changed(value, default):
        return settings.is_changed({"type": "path", "value": value, "default": default}, env=env)

    assert not changed("/h/x", "~/x") and not changed("/h/x/", "~/x") and not changed("/h", "~")
    # A POSIX path's case is its own.
    assert changed("/h/X", "~/x")


def test_a_switch_table_is_changed_when_any_entry_is_on():
    def changed(*values):
        return settings.descriptor("demo", _switch_table(entries=[
            {"name": n, "value": v, "source": "file", "named_by": []}
            for n, v in zip("abc", values, strict=False)]))["changed"]

    on, off = True, False
    assert changed(on, off) and changed(off, off, on)
    assert not changed(off, off) and not changed()


def test_a_sections_count_leaves_out_what_the_page_does_not_draw_among_its_rows():
    items = [_key("a", "bool", value=False, default=False), _key("b", "int", 1, 1),
             _key("hook", "bool", value=False, default=False, needs="turns"),
             _key("name.template", "string", "x", "x", elsewhere="Edited in Home."),
             _key("gateway.port", "int", 1, 1), _key("gateway.enabled", "bool", value=False,
                                                       default=False)]
    listing = {"demo": {"state": "present"}, "ui": {"state": "present"}}
    run = Run(stdout=json.dumps(items).encode(), schema=None)
    demo = settings.read_section("demo", cwd="/rt", env=None, listing=listing, run=run)
    # Another module's gateway keys are its own rows.
    assert demo["count"] == 4 and len(demo["keys"]) == 6
    ui = settings.read_section("ui", cwd="/rt", env=None, listing=listing, run=run)
    assert ui["count"] == 2
    # A key needing a present module is drawn.
    listing["turns"] = {"state": "present"}
    assert settings.read_section("demo", cwd="/rt", env=None, listing=listing,
                                 run=run)["count"] == 5
    assert not settings.is_drawn("demo", {"name": "a", "needs_absent": True})
    assert settings.is_drawn("demo", {"name": "a", "needs_absent": False, "elsewhere": None})


#: Where the config root sits in the home (`XDG_CONFIG_HOME`'s default, or the roaming
#: folder on Windows), and where a module's config folder sits in that root.
ROOT_IN_HOME = ("AppData", "Roaming") if WINDOWS else (".config",)
CONFIG_IN_ROOT = ("moxi", "config") if WINDOWS else ("moxi",)


def _placed(home, config_root):
    """An environment placing the home and the config root, as this system reads them."""
    if WINDOWS:
        return {"USERPROFILE": str(home), "WIN_PD_OVERRIDE_APPDATA": str(config_root),
                "WIN_PD_OVERRIDE_LOCAL_APPDATA": str(home / "AppData" / "Local")}
    return {"HOME": str(home), "XDG_CONFIG_HOME": str(config_root)}


def test_a_sections_file_writes_the_home_as_a_tilde(tmp_path):
    env = _placed(tmp_path, tmp_path.joinpath(*ROOT_IN_HOME))

    def tilde(module):
        return os.path.join("~", *ROOT_IN_HOME, *CONFIG_IN_ROOT, module, "config.toml")

    assert settings.file_of("demo", env) == tilde("demo")
    assert settings.file_of("moxi", env) == tilde("moxi")
    elsewhere = _placed(tmp_path / "h", tmp_path / "conf")
    assert settings.file_of("demo", elsewhere) == str(
        tmp_path.joinpath("conf", *CONFIG_IN_ROOT, "demo", "config.toml"))
    # A home that is only a prefix of the path's folder is not the home folder.
    near = _placed(tmp_path / "c", tmp_path / "conf")
    assert not settings.file_of("demo", near).startswith("~")
    assert settings.file_of("Not A Module", env) is None
    run = Run(stdout=b"[]", schema=None)
    assert settings.read_section("demo", cwd="/rt", env=env, run=run)["file"] == tilde("demo")


# --- the commands, recorded --------------------------------------------------------------


#: The schema read a recorded write is checked against: every key the recorded writes
#: name, and two switch tables.
SCHEMA = [*EIGHT, *(_key(name, "int", 1, 1) for name in (
    "idle_s", "port", "gateway.port", "adopt", "adopted_too", "gateway")),
    _key("gateway.enabled", "bool", value=False, default=False,
         terminal={"on": "moxi ui gateway enable", "off": "moxi ui gateway disable"}),
    _key("jobs", "table", {}, {}, items="bool", switch_table=True, entries=[
        {"name": "c", "value": False, "source": "default", "named_by": ["daemon:watch"]}]),
    _key("adopted", "table", {}, {}, items="bool", switch_table=True, entries=[])]


class Run:
    """A recorded `moxi config`: a `show` answers `schema` (when it is not None), and
    every other run answers `code`, `stdout` and `stderr`, or raises `raises`."""

    def __init__(self, code=0, stdout=b"", stderr=b"", raises=None, schema=SCHEMA):
        self.code, self.stdout, self.stderr, self.raises = code, stdout, stderr, raises
        self.schema = schema
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.schema is not None and "show" in argv:
            return subprocess.CompletedProcess(argv, 0, json.dumps(self.schema).encode(), b"")
        if self.raises is not None:
            raise self.raises
        return subprocess.CompletedProcess(argv, self.code, self.stdout, self.stderr)

    @property
    def writes(self):
        """The runs that were not a schema read."""
        return [(argv, kwargs) for argv, kwargs in self.calls if "show" not in argv]


def test_every_command_is_python_dash_p_dash_m_moxi_from_the_runtime_dir():
    run = Run(stdout=json.dumps(EIGHT).encode(), schema=None)
    section = settings.read_section("demo", cwd="/rt", env={"A": "1"}, run=run)
    assert section["error"] is None and len(section["keys"]) == 8
    argv, kwargs = run.calls[0]
    assert argv[:4] == [str(python()), "-P", "-m", "moxi"]
    assert argv[4:] == ["config", "demo", "show", "--json"]
    assert kwargs == {"timeout_s": settings.CONFIG_TIMEOUT, "cwd": "/rt", "env": {"A": "1"}}
    settings.change("demo", "count", value="-4", cwd="/rt", env=None, run=run)
    assert run.calls[-1][0][:4] == [str(python()), "-P", "-m", "moxi"]
    assert run.calls[-1][0][-3:] == ["demo", "count", "-4"]
    settings.change("demo", "tags", add="-z", cwd="/rt", env=None, run=run)
    assert "--add=-z" in run.calls[-1][0]


@pytest.mark.parametrize("marked", [False, True], ids=["unmarked", "marked"])
def test_set_unset_and_answer_put_only_the_requests_person_mark_on_the_write_child(marked):
    base = {"A": "1", ui_api.PERSON_ENV: "forged"}
    writes = []
    for write in ({"value": "4"}, {"unset": True}):
        run = Run()
        settings.change("demo", "count", cwd="/rt", env=base, person=marked, run=run,
                        **write)
        assert run.calls[0][1]["env"] == base
        writes.append(run.writes[0][1]["env"])
    run = Run(stdout=b"answered\n", schema=ASKED)
    settings.answer("demo", "guard.push", on=True, cwd="/rt", env=base, person=marked,
                    run=run)
    assert run.calls[0][1]["env"] == base
    writes.append(run.writes[0][1]["env"])
    assert base[ui_api.PERSON_ENV] == "forged"
    assert [env.get(ui_api.PERSON_ENV) for env in writes] == (["1"] * 3 if marked else
                                                               [None] * 3)
    assert all(env["A"] == "1" for env in writes)


def test_a_file_that_wont_parse_makes_the_section_read_only_with_its_text():
    run = Run(code=1, stdout=json.dumps({"error": "bad TOML at line 2", "fix": "fix it"}).encode(),
              schema=None)
    section = settings.read_section("demo", cwd="/rt", env=None, run=run)
    assert section == {"module": "demo", "keys": [], "error": "bad TOML at line 2",
                       "fix": "fix it", "readonly": True,
                       "file": settings.file_of("demo"), "count": 0}
    gone = settings.read_section("demo", cwd="/rt", env=None, run=Run(
        code=2, stderr=b"moxi: demo is not installed\n", schema=None))
    assert gone["readonly"] and gone["error"] == "demo is not installed"
    slow = settings.read_section("demo", cwd="/rt", env=None, run=Run(
        raises=subprocess.TimeoutExpired("x", 10), schema=None))
    assert slow["readonly"] and "ran past" in slow["error"]


def test_the_exit_codes_of_a_write():
    ok = settings.change("demo", "on", value="true", cwd="/rt", env=None,
                         run=Run(stdout=b"demo: on set (by ui)\nwatch: started\n"))
    assert ok == {"ok": True, "lines": ["demo: on set (by ui)", "watch: started"],
                  "warning": None, "fix": None}
    with pytest.raises(Refused) as refused:
        settings.change("demo", "count", value="x", cwd="/rt", env=None,
                        run=Run(code=2, stderr=b"moxi: key 'count': not an int; fix: give an int\n"))
    assert refused.value.text == "key 'count': not an int; fix: give an int"
    with pytest.raises(Conflict) as busy:
        settings.change("demo", "count", value="2", cwd="/rt", env=None,
                        run=Run(code=75, stderr=b"moxi: locked\n"))
    assert busy.value.text.startswith("settings file busy")
    applied = settings.change("demo", "on", value="false", cwd="/rt", env=None,
                              run=Run(code=1, stdout=b"demo: on set (by ui)\nwatch: stop failed\n"))
    assert applied["ok"] and applied["warning"] and applied["fix"] == "moxi install demo"
    assert applied["lines"][-1] == "watch: stop failed"
    with pytest.raises(Refused):
        settings.change("Not A Module", "on", value="x", cwd="/rt", env=None, run=Run())
    with pytest.raises(Refused):
        settings.change("demo", "on", cwd="/rt", env=None, run=Run())


# --- install choices ----------------------------------------------------------------------


def _asked(name, *, answered, suggested=False, value=False, source="default", **extra):
    return _key(name, "bool", value=value, default=False, source=source,
                install={"question": f"the {name} question", "answered": answered,
                         "suggested": suggested}, **extra)


#: A recorded `show --json` with three install questions: one unanswered and suggested on,
#: one unanswered, and one the file sets, which counts as answered.
ASKED = [_asked("guard.push", answered=False, suggested=True),
         _asked("guard.ask", answered=False),
         _asked("guard.force", answered=True, value=True, source="file"),
         _key("count", "int", 3, 1)]


def _settled_choice():
    item = _asked("guard.settled", answered=False, value=True)
    item["install"]["settled"] = True
    return item


def test_an_install_question_carries_its_mark_and_every_other_key_none():
    keys = _by_name(settings.descriptor("demo", item) for item in [*ASKED, _settled_choice()])
    assert keys["guard.push"]["install"] == {"question": "the guard.push question",
                                             "answered": False, "settled": False, "suggested": True}
    assert keys["guard.settled"]["install"] == {"question": "the guard.settled question",
                                               "answered": False, "settled": True, "suggested": False}
    assert keys["guard.force"]["install"]["answered"] is True
    assert keys["count"]["install"] is None
    # An older core prints no mark; a mark of the wrong shape reads as none.
    plain = _key("x", "bool", value=False, default=False)
    assert settings.descriptor("demo", plain)["install"] is None
    assert settings.descriptor("demo", {**plain, "install": {"answered": False}})["install"] is None
    assert all(set(key) == set(settings.KEY_SHAPE.items) for key in keys.values())


def test_an_answer_runs_moxi_config_answer_by_ui_after_the_schema_read():
    run = Run(stdout=b"demo: guard.push answered on (by ui)\n", schema=ASKED)
    done = settings.answer("demo", "guard.push", on=True, cwd="/rt", env=None, run=run)
    assert done == {"ok": True, "lines": ["demo: guard.push answered on (by ui)"],
                    "warning": None, "fix": None}
    argv, kwargs = run.writes[0]
    assert argv == [str(python()), "-P", "-m", "moxi", "config", "answer", "--by", "ui", "--",
                    "demo", "guard.push", "on"]
    assert kwargs == {"timeout_s": settings.WRITE_TIMEOUT_S, "cwd": "/rt", "env": None}
    settings.answer("demo", "guard.ask", on=False, cwd="/rt", env=None, run=run)
    assert run.writes[1][0][-1] == "off"


def test_an_answer_is_refused_for_a_key_no_question_names_and_a_locked_key():
    run = Run(schema=ASKED)
    for key in ("count", "nosuch"):
        with pytest.raises(Refused) as refused:
            settings.answer("demo", key, on=True, cwd="/rt", env=None, run=run)
        assert refused.value.text == f"{key} is not one of demo's install choices"
    with pytest.raises(Refused) as refused:
        settings.answer("demo", "guard.push", on=True, cwd="/rt", env=None,
                        locked={"demo.guard"}, run=run)
    assert "locked for this run" in refused.value.text
    terminal = [_asked("gate", answered=False, terminal={"on": "moxi demo gate enable",
                                                         "off": "moxi demo gate disable"})]
    with pytest.raises(Refused) as refused:
        settings.answer("demo", "gate", on=True, cwd="/rt", env=None,
                        run=Run(schema=terminal))
    assert refused.value.text == "demo gate is changed at the terminal: moxi demo gate enable"
    assert run.writes == []


def test_an_answer_to_a_question_answered_since_the_read_is_a_conflict_and_writes_nothing():
    run = Run(schema=ASKED)
    with pytest.raises(Conflict) as moved:
        settings.answer("demo", "guard.force", on=False, cwd="/rt", env=None, run=run)
    assert "answered since the page read it" in moved.value.text
    assert run.writes == []


def test_the_review_counts_drawn_open_choices_and_names_the_first_module():
    listing = [{"name": "zeta", "state": "present", "settings": "s.toml",
                "questions": {"a": "A?"}},
               {"name": "beta", "state": "present", "settings": "s.toml", "questions": {}},
               {"name": "alpha", "state": "present", "settings": "s.toml",
                "questions": {"b": "B?"}},
               {"name": "gone", "state": "broken", "settings": "s.toml",
                "questions": {"c": "C?"}}]
    assert settings.review_modules(listing) == ["alpha", "zeta"]

    def section(module, keys):
        return {"module": module, "keys": [settings.descriptor(module, k) for k in keys]}
    elsewhere = _asked("hidden", answered=False, elsewhere="Set on another page.")
    sections = [section("alpha", [_asked("x", answered=True), _settled_choice(), elsewhere]),
                section("zeta", ASKED)]
    assert settings.review_of(sections) == {"count": 2, "module": "zeta"}
    assert settings.review_of(sections[:1]) == {"count": 0, "module": None}


def _printed(*entries, tail=""):
    """`_SHOWS`'s stdout holding `entries` as it prints them, one JSON line each, then
    `tail`."""
    return ("".join("\n" + json.dumps(entry) + "\n" for entry in entries) + tail).encode()


def _answer(module, code=0, out=None, err=""):
    return {"module": module, "returncode": code,
            "stdout": json.dumps(ASKED) if out is None else out, "stderr": err}


def _alone(module, run):
    return settings.read_section(module, cwd="/rt", env=None, run=run)


def test_the_review_reads_every_modules_show_in_one_process_and_each_reads_as_its_own_run():
    beta = _answer("beta", 2, "", "moxi: beta is not installed\n")
    calls = []

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, _printed(
            _answer("alpha"), beta, {**_answer("gamma"), "returncode": "0"}, "stray",
            tail=json.dumps(_answer("delta"))[:9]), b"")

    done = settings.read_shows(["alpha", "beta", "gamma", "delta", "Not A Module"],
                               cwd="/rt", env={"A": "1"}, run=run)
    [(argv, kwargs)] = calls
    assert argv[:4] == [str(python()), "-P", "-c", settings._SHOWS]
    assert argv[4:] == ["alpha", "beta", "gamma", "delta"]
    assert kwargs == {"timeout_s": settings.CONFIG_TIMEOUT, "cwd": "/rt", "env": {"A": "1"}}
    assert sorted(done) == ["alpha", "beta", "delta", "gamma"]
    # An answer reads as the module's own run would.
    alone = _alone("alpha", Run(stdout=json.dumps(ASKED).encode(), schema=None))
    assert _alone("alpha", settings._given(done["alpha"])) == alone
    gone = _alone("beta", settings._given(done["beta"]))
    assert gone["readonly"] and gone["error"] == "beta is not installed"
    # One of the wrong shape, or a line not ended, is no answer: the process's end is.
    for name in ("gamma", "delta"):
        assert _alone(name, settings._given(done[name]))["error"] == \
            f"moxi config {name} show exited 0 with no answer"

    # What the process printed before it ran past its limit is kept; the rest ran past.
    def past(argv, **_kwargs):
        raise subprocess.TimeoutExpired(argv, 10, output=_printed(_answer("alpha")))

    done = settings.read_shows(["alpha", "beta"], cwd="/rt", env=None, run=past)
    assert _alone("alpha", settings._given(done["alpha"])) == alone
    assert _alone("beta", settings._given(done["beta"]))["error"] == \
        "moxi config beta show ran past 10 s"

    def silent(argv, **_kwargs):
        raise subprocess.TimeoutExpired(argv, 10, output=None)

    done = settings.read_shows(["alpha"], cwd="/rt", env=None, run=silent)
    assert _alone("alpha", settings._given(done["alpha"]))["error"] == \
        "moxi config alpha show ran past 10 s"
    # A process that could not run, or died, gives each module that end.
    done = settings.read_shows(["alpha"], cwd="/rt", env=None,
                               run=Run(raises=OSError("no python"), schema=None))
    assert _alone("alpha", settings._given(done["alpha"]))["error"] == \
        "moxi config could not run: no python"
    done = settings.read_shows(["alpha"], cwd="/rt", env=None,
                               run=Run(code=-11, stderr=b"Segmentation fault", schema=None))
    assert _alone("alpha", settings._given(done["alpha"]))["error"] == "Segmentation fault"
    assert settings.read_shows(["Not A Module"], cwd="/rt", env=None, run=run) == {}
    assert len(calls) == 1


class Shows:
    """The review's one process, faked: each module answers `ASKED`, one in `fail` exits
    2, and one in `hang` gives no answer, so the process runs past its limit with what the
    others printed. It records each run, so a second one shows."""

    def __init__(self, *, hang=(), fail=()):
        self.hang, self.fail = set(hang), set(fail)
        self.runs = []

    def __call__(self, argv, *, timeout_s, cwd, env):
        self.runs.append((argv, timeout_s))
        modules = argv[4:]
        printed = _printed(*(
            _answer(module, 2, "", f"moxi: {module} failed\n") if module in self.fail
            else _answer(module) for module in modules if module not in self.hang))
        if self.hang & set(modules):
            raise subprocess.TimeoutExpired(argv, timeout_s, output=printed)
        return subprocess.CompletedProcess(argv, 0, printed, b"")

    @property
    def one(self):
        """Whether the review ran the one process alone, with the one read limit."""
        return [(argv[3], argv[4:], timeout_s) for argv, timeout_s in self.runs] == [
            (settings._SHOWS, NAMES, settings.CONFIG_TIMEOUT)]


NAMES = ["alpha", "beta", "gamma", "delta", "epsilon"]


def _review(shows):
    return settings.review_sections(NAMES, cwd="/rt", env=None, listing={}, locked=(),
                                    run=shows)


def _each():
    """The choices one module's `ASKED` leaves to review."""
    return settings.review_of([_alone("alpha", Run(stdout=json.dumps(ASKED).encode(),
                                                   schema=None))])["count"]


def test_the_review_reads_every_module_in_one_process_and_nothing_else():
    shows = Shows()
    sections = _review(shows)
    assert [section["module"] for section in sections] == NAMES
    assert settings.review_of(sections) == {"count": 5 * _each(), "module": "alpha"}
    assert shows.one


def test_one_hanging_module_costs_the_review_only_its_own_choices():
    shows = Shows(hang={"beta"})
    sections = _review(shows)
    # Every other module's choices are counted, and beta's read counts as ran past.
    assert [section["module"] for section in sections] == NAMES
    assert settings.review_of(sections) == {"count": 4 * _each(), "module": "alpha"}
    assert sections[1]["readonly"] and \
        sections[1]["error"] == "moxi config beta show ran past 10 s"
    # The one process and its one limit, so the review ends with it; nothing read again.
    assert shows.one


def test_every_module_hanging_ends_the_review_with_its_one_process():
    shows = Shows(hang=set(NAMES))
    sections = _review(shows)
    assert all(section["readonly"] and section["error"] ==
               f"moxi config {section['module']} show ran past 10 s" for section in sections)
    assert settings.review_of(sections) == {"count": 0, "module": None}
    assert shows.one


def test_one_module_failing_fast_costs_only_its_own_choices():
    shows = Shows(fail={"beta"})
    sections = _review(shows)
    assert settings.review_of(sections) == {"count": 4 * _each(), "module": "alpha"}
    assert sections[1]["readonly"] and sections[1]["error"] == "beta failed"
    assert shows.one


# --- a real `moxi config` ----------------------------------------------------------------


def test_a_write_runs_moxi_config_in_a_child_and_a_refused_value_carries_its_text():
    cwd = str(Layout("ui").runtime_dir(create=True))
    done = settings.change("ui", "idle_s", value="1200", cwd=cwd, env=None)
    assert done["ok"] and done["lines"] == ["ui: idle_s set (by ui)"]
    assert "idle_s = 1200" in Layout("ui").config_file().read_text()
    with pytest.raises(Refused) as refused:
        settings.change("ui", "idle_s", value="many", cwd=cwd, env=None)
    assert "not an int" in refused.value.text and "fix" in refused.value.text
    section = settings.read_section("ui", cwd=cwd, env=None)
    keys = _by_name(section["keys"])
    assert keys["idle_s"]["value"] == "1200" and keys["idle_s"]["source"] == "file"
    assert keys["port"]["mark"] in ("applies after `moxi install ui`",
                                    "applies when the shell next starts")
    assert keys["idle_s"]["changed"] and keys["idle_s"]["json"] == "1200"
    assert keys["port"]["label"] == "Port" and not keys["port"]["changed"]
    assert keys["theme.palette"]["choices"][1] == {"value": "midnight-neon",
                                                   "words": "Midnight neon"}
    assert keys["gateway.enabled"]["terminal"]["off"] == "moxi ui gateway disable"
    # Every key but the two gateway keys is drawn among ui's rows.
    assert section["count"] == 5 and section["file"] == settings.file_of("ui")
    settings.change("ui", "idle_s", unset=True, cwd=cwd, env=None)
    keys = _by_name(settings.read_section("ui", cwd=cwd, env=None)["keys"])
    assert keys["idle_s"]["source"] == "default"


def test_one_process_reads_each_question_modules_section_as_its_own_run_does():
    from moxi import proc

    cwd = str(Layout("ui").runtime_dir(create=True))
    done = proc.run([str(python()), "-P", "-m", "moxi", "modules", "--json"], timeout_s=60,
                    cwd=cwd)
    listed = json.loads(done.stdout)["modules"]
    by_name = {item["name"]: item for item in listed}
    asked = settings.review_modules(listed)
    # The core and ui are read as well, and a name no module has, so the row holds a key
    # with no question and a read that fails, whatever is installed.
    names = [*asked, *(name for name in ("moxi", "ui") if name not in asked), "nosuch"]
    runs = []

    def run(argv, **kwargs):
        runs.append(argv[4:])
        return proc.run(argv, **kwargs)

    joined = settings.review_sections(names, cwd=cwd, env=None, listing=by_name, locked=(),
                                      run=run)
    # One process for them all, and nothing else.
    assert runs == [names]
    # Each section equal, error text included, so the review's count and first module are
    # the separate runs'.
    alone = [settings.read_section(name, cwd=cwd, env=None, listing=by_name)
             for name in names]
    for name, section, own in zip(names, joined, alone, strict=True):
        assert section == own, name
    assert settings.review_of(joined) == settings.review_of(alone)
    sections = dict(zip(names, joined, strict=True))
    assert sections["nosuch"]["readonly"] and sections["ui"]["keys"]


#: What one hanging module's show may cost the review past the read's limit: the
#: process's end and the kill.
HUNG_PAST_S = 2.0


@pytest.mark.timed
def test_a_hanging_modules_show_holds_up_no_other_in_the_one_process(timed_reading):
    from moxi import proc

    cwd = str(Layout("ui").runtime_dir(create=True))
    done = proc.run([str(python()), "-P", "-m", "moxi", "modules", "--json"], timeout_s=60,
                    cwd=cwd)
    by_name = {item["name"]: item for item in json.loads(done.stdout)["modules"]}
    # ui first: its show hangs, so a process that read the modules one after another
    # would answer none of them.
    names = ["ui", "moxi", "nosuch"]
    hang = ("import moxi.cli, time\n"
            "shown = moxi.cli._VERBS['config']\n"
            "def hung(argv):\n"
            "    if argv[:1] == ['ui']:\n"
            "        time.sleep(3600)\n"
            "    return shown(argv)\n"
            "moxi.cli._VERBS['config'] = hung\n")
    runs = []

    def run(argv, **kwargs):
        runs.append(argv[4:])
        return proc.run([*argv[:3], hang + argv[3], *argv[4:]], **kwargs)

    started = time.monotonic()
    sections = settings.review_sections(names, cwd=cwd, env=None, listing=by_name,
                                        locked=(), run=run)
    took = time.monotonic() - started
    assert runs == [names]
    assert sections[0]["error"] == "moxi config ui show ran past 10 s"
    for name, section in zip(names[1:], sections[1:], strict=True):
        assert section == settings.read_section(name, cwd=cwd, env=None,
                                                listing=by_name), name
    assert sections[1]["keys"] and not sections[1]["readonly"]
    budget = settings.CONFIG_TIMEOUT + HUNG_PAST_S
    timed_reading(took, budget, "s")
    assert settings.CONFIG_TIMEOUT <= took < budget * timed_slack(), took


def test_the_settings_routes_are_on_the_shells_page():
    paths = {route.path: route for route in PAGE.routes}
    assert paths["/api/settings"].kind == "read"
    assert paths["/api/settings/set"].kind == "act"
    assert paths["/api/settings/unset"].kind == "act"
    assert paths["/api/settings/answer"].kind == "act"
    assert paths["/api/settings/review"].kind == "read"


# --- through a real shell ----------------------------------------------------------------


def _request(port, method, path, browser, body=None):
    data = b"" if body is None else json.dumps(body).encode()
    lines = [f"{method} {path} HTTP/1.1", f"Host: 127.0.0.1:{port}", *browser,
             f"Origin: http://127.0.0.1:{port}"]
    if body is not None:
        lines += ["Content-Type: application/json", f"Content-Length: {len(data)}"]
    head = "\r\n".join([*lines, "Connection: close", "", ""]).encode()
    with socket.create_connection(("127.0.0.1", port), timeout=30) as sock:
        sock.sendall(head + data)
        answer = b""
        while chunk := sock.recv(65536):
            answer += chunk
    status = int(answer.split(b" ", 2)[1])
    return status, json.loads(answer.split(b"\r\n\r\n", 1)[1] or b"null")


def test_the_shell_reads_and_writes_settings_and_a_refused_value_is_a_422(site, monkeypatch):
    from moxi_ui.snapshot import ModuleSnapshot
    from test_snapshot import _serve

    batches = []
    read_shows = settings.read_shows

    def read_batch(names, **kwargs):
        batches.append(list(names))
        return read_shows(names, **kwargs)

    monkeypatch.setattr(settings, "read_shows", read_batch)
    shell, thread = _serve(snapshot=ModuleSnapshot(cwd=Layout("ui").runtime_dir(),
                                                   dirs=[str(site)]))
    try:
        session_id, key = shell.sessions.store.mint()
        browser = [f"Cookie: moxi-ui={session_id}", f"X-Moxi-Key: {key}",
                   "Sec-Fetch-Site: same-origin", "Sec-Fetch-Mode: cors", "Sec-Fetch-Dest: empty"]
        port = shell.listeners.port
        status, data = _request(port, "GET", "/m/ui/api/settings", browser)
        assert status == 200 and data["error"] is None
        sections = {section["module"]: section for section in data["sections"]}
        assert list(sections)[0] == "moxi" and "ui" in sections
        assert data["listed"] == list(sections)
        assert batches == [data["listed"]]
        assert {k["name"] for k in sections["ui"]["keys"]} == {
            "port", "idle_s", "theme.mode", "theme.palette", "panels.keys", "gateway.enabled", "gateway.port"}
        status, data = _request(port, "POST", "/m/ui/api/settings/set", browser,
                                {"module": "ui", "key": "idle_s", "value": "nope"})
        assert status == 422 and "not an int" in data["refused"]
        status, data = _request(port, "POST", "/m/ui/api/settings/set", browser,
                                {"module": "ui", "key": "idle_s", "value": "60"})
        assert status == 200 and data["ok"] and data["warning"] is None
        status, data = _request(port, "GET", "/m/ui/api/settings?module=ui", browser)
        assert [s["module"] for s in data["sections"]] == ["ui"]
        assert batches == [list(sections)]
        assert data["listed"][0] == "moxi" and "ui" in data["listed"]
        assert _by_name(data["sections"][0]["keys"])["idle_s"]["value"] == "60"
        status, data = _request(port, "POST", "/m/ui/api/settings/unset", browser,
                                {"module": "ui", "key": "idle_s"})
        assert status == 200 and data["ok"]
        # Without the key, the routes are refused.
        assert _request(port, "GET", "/m/ui/api/settings", browser[:1] + browser[2:])[0] == 403
    finally:
        shell.stop()
        thread.join(15)
        shell.close()


def test_the_times_route_answers_the_zone_and_clock_the_document_carries(site):
    from moxi_dev.testing import time_settings
    from moxi_ui.snapshot import ModuleSnapshot
    from test_snapshot import _serve

    assert {route.path: route for route in PAGE.routes}["/api/times"].kind == "read"
    shell, thread = _serve(snapshot=ModuleSnapshot(cwd=Layout("ui").runtime_dir(),
                                                   dirs=[str(site)]))
    try:
        session_id, key = shell.sessions.store.mint()
        browser = [f"Cookie: moxi-ui={session_id}", f"X-Moxi-Key: {key}",
                   "Sec-Fetch-Site: same-origin", "Sec-Fetch-Mode: cors", "Sec-Fetch-Dest: empty"]
        port = shell.listeners.port
        time_settings("Asia/Kolkata", "12-hour")
        assert _request(port, "GET", "/m/ui/api/times", browser) == (
            200, {"zone": "Asia/Kolkata", "clock": "12-hour"})
        time_settings("America/Chicago", "24-hour")
        assert _request(port, "GET", "/m/ui/api/times", browser) == (
            200, {"zone": "America/Chicago", "clock": "24-hour"})
        assert _request(port, "GET", "/m/ui/api/times", browser[:1] + browser[2:])[0] == 403
    finally:
        shell.stop()
        thread.join(15)
        shell.close()


# --- locked settings ---------------------------------------------------------------------

LOCKED_TEXT = "{} {} is locked for this run of the shell, so it can't be changed from a page"


@pytest.mark.parametrize("text, entries", [
    (None, set()),
    ("", set()),
    (" ", set()),
    (",", set()),
    ("ui.port", {"ui.port"}),
    ("ui.port,turns.guards.run", {"ui.port", "turns.guards.run"}),
    ("ui.port turns.guards.run\tmoxi.log", {"ui.port", "turns.guards.run", "moxi.log"}),
    (" ui.port ,\n turns ", {"ui.port", "turns"}),
    ("a,,b,", {"a", "b"}),
])
def test_the_locked_list_is_split_at_commas_and_spaces_and_an_empty_piece_is_no_entry(
        text, entries):
    assert settings.locked_entries(text) == entries


def test_a_doubled_and_a_trailing_comma_lock_no_other_key():
    locked = settings.locked_entries("a,,b,")
    assert settings.is_locked("a", "x", locked) and settings.is_locked("b", "x.y", locked)
    for module, key in (("c", "x"), ("ab", "x"), ("moxi", "a"), ("ui", "port"), ("c", "")):
        assert not settings.is_locked(module, key, locked)


def test_an_entry_locks_its_key_and_the_keys_under_it_and_no_key_that_starts_alike():
    assert settings.is_locked("ui", "gateway.port", {"ui.gateway.port"})
    assert not settings.is_locked("ui", "gateway.enabled", {"ui.gateway.port"})
    for key in ("gateway.port", "gateway.enabled"):
        assert settings.is_locked("ui", key, {"ui.gateway"})
    assert not settings.is_locked("ui", "port", {"ui.gateway"})
    # Only a whole name, or a whole name and a dot, matches.
    for entry in ("ui.gateway.p", "ui.gate", "u", "UI.gateway.port", "ui.gateway.",
                  "ui.gateway.portal.x"):
        assert not settings.is_locked("ui", "gateway.port", {entry})
    # A module's name alone locks all of its settings, and no other module's.
    assert settings.is_locked("turns", "guards.run", {"turns"})
    assert not settings.is_locked("turnstile", "guards.run", {"turns"})
    # An entry that names no setting locks nothing.
    assert not settings.is_locked("ui", "port", {"ui.nosuch", "nosuch.port"})
    assert not settings.is_locked("ui", "port", ())


@pytest.mark.parametrize("write", [{"value": "60"}, {"add": "x"}, {"remove": "x"},
                                   {"unset": True}], ids=["value", "add", "remove", "unset"])
def test_each_form_of_write_to_a_locked_key_is_refused_before_any_command_runs(write):
    for locked, key in (({"ui.idle_s"}, "idle_s"), ({"ui.gateway"}, "gateway.port"),
                        ({"ui.gateway"}, "gateway.enabled"), ({"ui.jobs"}, "jobs.c"),
                        ({"ui"}, "port")):
        run = Run()
        with pytest.raises(Refused) as refused:
            settings.change("ui", key, cwd="/rt", env=None, locked=locked, run=run, **write)
        assert refused.value.text == LOCKED_TEXT.format("ui", key)
        assert run.calls == []


def test_an_entry_locks_the_keys_above_it_and_no_key_beside_it():
    locked = {"services.adopted.zz"}
    assert settings.is_locked("services", "adopted", locked)
    assert settings.is_locked("services", "adopted.zz", locked)
    # A key beside the locked one, and one that shares letters without a dot.
    for key in ("adopted.yy", "adopted.z", "adopt", "adopted_too", "adopte", "other"):
        assert not settings.is_locked("services", key, locked)
    assert not settings.is_locked("service", "adopted", locked)
    # Every key above it, however deep the entry sits.
    assert settings.is_locked("ui", "gateway", {"ui.gateway.port.extra"})
    assert settings.is_locked("ui", "gateway.port", {"ui.gateway.port.extra"})
    assert not settings.is_locked("ui", "gateway.enabled", {"ui.gateway.port.extra"})


@pytest.mark.parametrize("write", [{"value": "{zz = true}"}, {"add": "x"}, {"remove": "x"},
                                   {"unset": True}], ids=["value", "add", "remove", "unset"])
def test_each_form_of_write_to_a_key_that_holds_a_locked_entry_is_refused(write):
    locked = {"services.adopted.zz"}
    run = Run()
    with pytest.raises(Refused) as refused:
        settings.change("services", "adopted", cwd="/rt", env=None, locked=locked, run=run,
                        **write)
    # The refusal names the key the write named.
    assert refused.value.text == LOCKED_TEXT.format("services", "adopted")
    assert run.calls == []
    for key in ("adopted.yy", "adopt", "adopted_too"):
        assert settings.change("services", key, cwd="/rt", env=None, locked=locked, run=run,
                               **write)["ok"]
    assert len(run.writes) == 3


@pytest.mark.parametrize("locked", [(), settings.locked_entries(""), {"ui.gateway.p"},
                                    {"ui.idle"}, {"ui.idle_sx.x"}, {"demo.idle_s"}],
                         ids=["unset", "empty", "a-longer-name", "a-shorter-name",
                              "a-key-under-a-longer-name", "another-module"])
def test_a_key_no_entry_names_is_written_in_each_form(locked):
    for write in ({"value": "60"}, {"add": "x"}, {"remove": "x"}, {"unset": True}):
        run = Run()
        for key in ("idle_s", "gateway.port"):
            assert settings.change("ui", key, cwd="/rt", env=None, locked=locked, run=run,
                                   **write)["ok"]
        assert [[key for key in ("idle_s", "gateway.port") if key in argv]
                for argv, _ in run.writes] == [["idle_s"], ["gateway.port"]]


def test_the_read_marks_exactly_the_locked_keys_and_entries():
    table = _switch_table(entries=[
        {"name": "a", "value": True, "source": "file", "named_by": []},
        {"name": "b", "value": False, "source": "file", "named_by": []}])
    run = Run(stdout=json.dumps([*EIGHT, table]).encode(), schema=None)

    def marked(locked):
        keys = settings.read_section("demo", cwd="/rt", env=None, locked=locked,
                                     run=run)["keys"]
        return ({key["name"] for key in keys if key["locked"]},
                {entry["key"] for key in keys for entry in key["entries"] or ()
                 if entry["locked"]})

    assert marked(()) == (set(), set())
    assert marked(settings.locked_entries("")) == (set(), set())
    assert marked({"demo.count", "demo.nosuch", "other.on"}) == ({"count"}, set())
    # An entry of a switch table locked alone: its table is marked too, for the controls
    # that write the whole table, and the entry beside it is not.
    assert marked({"demo.jobs.a"}) == ({"jobs"}, {"jobs.a"})
    assert marked({"demo.extra.a"}) == ({"extra"}, set())
    assert marked({"demo.jobs"}) == ({"jobs"}, {"jobs.a", "jobs.b"})
    assert marked({"demo"}) == ({key["name"] for key in [*EIGHT, table]}, {"jobs.a", "jobs.b"})
    assert marked({"demo.job", "demo.jobsx.a", "demo.co"}) == (set(), set())
    # The mark is part of the declared shapes.
    assert settings.KEY_SHAPE.items["locked"].type == "bool"
    assert settings.KEY_SHAPE.items["entries"].items.items["locked"].type == "bool"


def test_the_variable_is_one_constant_that_the_module_declares():
    from moxi_ui import module

    assert settings.LOCKED_ENV == "MOXI_UI_LOCKED_SETTINGS"
    assert list(module.INTERNAL_ENV) == [settings.LOCKED_ENV, ui_api.PERSON_ENV]


class _Shell:
    """A real shell over the `site` fixture, with a signed-in session's requests."""

    def __init__(self, site, *, person=False):
        from moxi_ui.snapshot import ModuleSnapshot
        from test_snapshot import _serve

        self.shell, self.thread = _serve(snapshot=ModuleSnapshot(
            cwd=Layout("ui").runtime_dir(), dirs=[str(site)]))
        session_id, key = self.shell.sessions.store.mint(person=person)
        self.browser = [f"Cookie: moxi-ui={session_id}", f"X-Moxi-Key: {key}",
                        "Sec-Fetch-Site: same-origin", "Sec-Fetch-Mode: cors",
                        "Sec-Fetch-Dest: empty"]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.shell.stop()
        self.thread.join(15)
        self.shell.close()

    def post(self, what, **body):
        return _request(self.shell.listeners.port, "POST", f"/m/ui/api/settings/{what}",
                        self.browser, {"module": "ui", **body})

    def keys(self):
        status, data = _request(self.shell.listeners.port, "GET",
                                "/m/ui/api/settings?module=ui", self.browser)
        assert status == 200
        return _by_name(data["sections"][0]["keys"])


@pytest.mark.parametrize("marked", [False, True], ids=["unmarked", "marked"])
def test_set_unset_and_answer_routes_pass_the_sessions_person_mark(site, monkeypatch, marked):
    seen = []

    def change(module, key, **kwargs):
        seen.append(("unset" if kwargs["unset"] else "write", kwargs["person"]))
        return {"ok": True, "lines": [], "warning": None, "fix": None}

    def answer(module, key, **kwargs):
        seen.append(("answer", kwargs["person"]))
        return {"ok": True, "lines": [], "warning": None, "fix": None}

    monkeypatch.setattr(settings, "change", change)
    monkeypatch.setattr(settings, "answer", answer)
    with _Shell(site, person=marked) as shell:
        set_verb = settings.set_key.__name__.removesuffix("_key")
        assert shell.post(set_verb, key="idle_s", value="60")[0] == 200
        assert shell.post("unset", key="idle_s")[0] == 200
        assert shell.post("answer", key="choice", answer="on")[0] == 200
    assert seen == [("write", marked), ("unset", marked), ("answer", marked)]


def _history():
    from moxi.config import HISTORY
    from moxi.paths import core

    path = core().state_dir() / HISTORY
    return path.read_bytes() if path.exists() else None


def test_both_routes_refuse_a_locked_key_and_leave_the_file_and_the_history_alone(
        site, monkeypatch):
    monkeypatch.setenv(settings.LOCKED_ENV, "ui.idle_s,ui.gateway")
    config = Layout("ui").config_file()
    with _Shell(site) as shell:
        # A neighbour of the locked keys saves, before and after the refusals.
        status, data = shell.post("set", key="port", value="8499")
        assert status == 200 and data["ok"]
        file, history = config.read_bytes(), _history()
        assert b"8499" in file and history
        for what, body in (("set", {"key": "idle_s", "value": "60"}),
                           ("set", {"key": "idle_s", "add": "60"}),
                           ("set", {"key": "idle_s", "remove": "60"}),
                           ("unset", {"key": "idle_s"}),
                           ("set", {"key": "gateway.port", "value": "8498"}),
                           ("set", {"key": "gateway.enabled", "value": "true"}),
                           ("unset", {"key": "gateway.port"})):
            status, data = shell.post(what, **body)
            assert status == 422, (what, body, data)
            assert data == {"refused": LOCKED_TEXT.format("ui", body["key"])}
            assert config.read_bytes() == file and _history() == history
        keys = shell.keys()
        assert {name for name, key in keys.items() if key["locked"]} == {
            "idle_s", "gateway.enabled", "gateway.port"}
        assert keys["idle_s"]["source"] == "default" and keys["port"]["value"] == "8499"
        status, data = shell.post("unset", key="port")
        assert status == 200 and data["ok"]
        assert config.read_bytes() != file and _history() != history


def test_both_routes_refuse_a_write_to_a_key_that_holds_a_locked_entry(site, monkeypatch):
    monkeypatch.delenv(settings.LOCKED_ENV, raising=False)
    config = Layout("ui").config_file()
    with _Shell(site) as shell:
        status, data = shell.post("set", key="gateway.port", value="8498")
        assert status == 200 and data["ok"]
        monkeypatch.setenv(settings.LOCKED_ENV, "ui.gateway.port")
        file, history = config.read_bytes(), _history()
        for what, body in (("set", {"key": "gateway", "value": "{port = 8497}"}),
                           ("set", {"key": "gateway", "add": "x"}),
                           ("set", {"key": "gateway", "remove": "x"}),
                           ("unset", {"key": "gateway"})):
            status, data = shell.post(what, **body)
            assert status == 422, (what, body, data)
            assert data == {"refused": LOCKED_TEXT.format("ui", "gateway")}
            assert config.read_bytes() == file and _history() == history
        # The locked entry keeps its value. The key beside it is not locked, and is
        # changed at the terminal.
        status, data = shell.post("set", key="gateway.enabled", value="true")
        assert status == 422 and data["refused"].endswith("moxi ui gateway enable")
        keys = shell.keys()
        assert keys["gateway.port"]["value"] == "8498" and keys["gateway.port"]["locked"]
        assert keys["gateway.enabled"]["value"] == "false"
        assert not keys["gateway.enabled"]["locked"]
        # A key that only shares letters with the locked one is not locked.
        monkeypatch.setenv(settings.LOCKED_ENV, "ui.idle_sx.x,ui.por.t")
        for key, text in (("idle_s", "60"), ("port", "8499")):
            status, data = shell.post("set", key=key, value=text)
            assert status == 200 and data["ok"]
        assert not any(key["locked"] for key in shell.keys().values())


@pytest.mark.parametrize("value", [None, "", " , "], ids=["unset", "empty", "separators"])
def test_with_no_entry_in_the_variable_nothing_is_marked_and_every_write_is_saved(
        site, monkeypatch, value):
    if value is None:
        monkeypatch.delenv(settings.LOCKED_ENV, raising=False)
    else:
        monkeypatch.setenv(settings.LOCKED_ENV, value)
    config = Layout("ui").config_file()
    with _Shell(site) as shell:
        assert not any(key["locked"] for key in shell.keys().values())
        for key, text in (("idle_s", "60"), ("gateway.port", "8498")):
            status, data = shell.post("set", key=key, value=text)
            assert status == 200 and data["ok"]
            assert shell.keys()[key]["value"] == text
            assert text in config.read_text()
            status, data = shell.post("unset", key=key)
            assert status == 200 and data["ok"]
            assert shell.keys()[key]["source"] == "default"


def test_the_shipped_schema_passes_the_cores_check_and_carries_the_page_fields():
    from importlib import resources

    from moxi.config import Schema

    text = resources.files("moxi_ui").joinpath("settings.toml").read_text()
    keys = Schema.parse(text, source="moxi_ui/settings.toml").keys
    assert {name: key.label for name, key in keys.items()} == {
        "port": "Port", "idle_s": "Idle shutdown", "theme.mode": "Light or dark",
        "theme.palette": "Look", "panels.keys": "Panel keys", "gateway.enabled": "Phone access",
        "gateway.port": "Phone port"}
    assert [name for name, key in keys.items() if key.common] == [
        "theme.palette", "theme.mode", "port"]
    assert keys["theme.palette"].pick and not keys["theme.mode"].pick
    assert keys["theme.palette"].choices == {"plain": "Plain", "midnight-neon": "Midnight neon"}
    assert keys["theme.mode"].choices["system"] == "follow the browser"
    assert keys["idle_s"].unit == "seconds"
    assert keys["port"].line == "Where this page is served, on this computer only."
    assert keys["gateway.enabled"].terminal == {"on": "moxi ui gateway enable",
                                                "off": "moxi ui gateway disable"}
    assert keys["panels.keys"].type == "bool" and keys["panels.keys"].default is True
    assert keys["panels.keys"].read == "use" and not keys["panels.keys"].common


def test_the_panel_keys_setting_reads_on_unless_the_file_turns_it_off():
    from moxi_ui import config

    assert config.panel_keys() is True
    path = Layout("ui").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[panels]\nkeys = false\n")
    assert config.panel_keys() is False
    path.write_text("[panels]\nkeys = true\n")
    assert config.panel_keys() is True
    # A file that can't be read keeps the keys, as it keeps the theme.
    path.write_text("this is not toml = = =\n")
    assert config.panel_keys() is True
    assert config.panel_keys({"panels.keys": False}) is False
    assert config.panel_keys({"panels.keys": "no"}) is True


@pytest.mark.parametrize("module", ["nosuch", "Not A Module", "changed"])
def test_a_module_the_listing_does_not_hold_gets_no_section_and_runs_nothing(
        site, monkeypatch, module):
    from urllib.parse import quote

    read = []
    real = settings.read_section
    monkeypatch.setattr(settings, "read_section",
                        lambda name, **kwargs: read.append(name) or real(name, **kwargs))
    with _Shell(site) as shell:
        status, data = _request(shell.shell.listeners.port, "GET",
                                f"/m/ui/api/settings?module={quote(module)}", shell.browser)
        assert status == 200 and data["sections"] == [] and read == []
        assert data["listed"][0] == "moxi" and "ui" in data["listed"]
        assert module not in data["listed"]
        status, data = _request(shell.shell.listeners.port, "GET",
                                "/m/ui/api/settings?module=moxi", shell.browser)
        assert [s["module"] for s in data["sections"]] == ["moxi"] and read == ["moxi"]


# --- a table a module keeps in a file of its own ---------------------------------------------

APPLIES = "Applies to sessions launched after this. Running sessions keep their own."


def _table_env(tmp_path):
    return _placed(tmp_path, tmp_path.joinpath(*ROOT_IN_HOME))


def _row(name, type_, value, default=None, *, env=None, **extra):
    """A table key as `show --json` prints it, its file where `env` places the module's
    config folder."""
    file = Layout("demo").config_dir(env) / "rows.toml"
    fields = {"table_title": "Launch defaults", "table_line": "Every launch starts from these.",
              "table_file": str(file), "applies": APPLIES, "warning": None, "refused": None,
              "clear_only": False}
    return _key(f"defaults.{name}", type_, value, default, source="file", **{**fields, **extra})


def _table_error(env=None):
    return {"name": "defaults", "table_title": "Launch defaults",
            "table_line": "Every launch starts from these.",
            "table_file": str(Layout("demo").config_dir(env) / "rows.toml"),
            "table_error": "is not valid TOML", "table_fix": "correct the file"}


def test_a_table_key_carries_its_table_fields_its_file_as_a_tilde_and_applies_as_its_mark(
        tmp_path):
    from moxi_ui.loopback.routes import project

    env = _table_env(tmp_path)
    item = _row("mode", "enum", "relaunch", "off", env=env, values=["off"],
                warning="A launch with no preset is refused.")
    key = settings.descriptor("demo", item, env=env)
    file = str(Layout("demo").config_dir(env) / "rows.toml")
    assert key["table_file"] == "~" + file[len(str(tmp_path)):]
    assert (key["table_title"], key["table_line"]) == ("Launch defaults",
                                                       "Every launch starts from these.")
    assert key["mark"] == APPLIES
    assert (key["warning"], key["refused"], key["clear_only"]) == (
        "A launch with no preset is refused.", None, False)
    assert key["value"] == "relaunch" and key["values"] == ["off"]
    assert key["table_error"] is None and key["changed"]
    project(key, settings.KEY_SHAPE, strict=True)
    typo = settings.descriptor("demo", _row("typo", "int", 3, env=env, clear_only=True,
                                            refused="typo is not a row."), env=env)
    assert (typo["clear_only"], typo["refused"], typo["changed"]) == (True, "typo is not a row.",
                                                                      True)
    # A key that is no table's carries none of it.
    plain = settings.descriptor("demo", _key("count", "int", 3, 1))
    assert [plain[f] for f in ("table_title", "table_file", "warning", "refused",
                               "clear_only")] == [None, None, None, None, False]


def test_a_table_that_cant_be_read_is_no_key_drawn_or_counted(tmp_path):
    from moxi_ui.loopback.routes import project

    env = _table_env(tmp_path)
    run = Run(code=1, stdout=json.dumps([_key("count", "int", 3, 1), _table_error(env)]).encode(),
              schema=None)
    section = settings.read_section("demo", cwd="/rt", env=env, run=run)
    assert section["error"] is None and section["count"] == 1
    item = section["keys"][1]
    assert (item["table_error"], item["table_fix"]) == ("is not valid TOML", "correct the file")
    assert item["table_file"].startswith("~") and not item["changed"]
    assert not settings.is_drawn("demo", item)
    project(item, settings.KEY_SHAPE, strict=True)
    assert settings.find_key(section["keys"], "defaults") is None


def test_an_unreadable_config_file_keeps_its_tables_keys_read_and_written():
    rows = [_row("mode", "enum", "a", "b", values=["a", "b"])]
    broken = {"error": "bad TOML at line 2", "fix": "fix it", "keys": rows}
    run = Run(code=1, stdout=json.dumps(broken).encode(), schema=None)
    section = settings.read_section("demo", cwd="/rt", env=None, run=run)
    assert (section["error"], section["fix"], section["readonly"]) == ("bad TOML at line 2",
                                                                       "fix it", True)
    assert [key["name"] for key in section["keys"]] == ["defaults.mode"]
    assert section["count"] == 1
    # The set and unset routes write a table key, and refuse the module's own with why.
    write = Run(code=1, stdout=json.dumps(broken).encode(), schema=None)
    settings.change("demo", "defaults.mode", value="b", cwd="/rt", env=None, run=write)
    assert write.calls[-1][0][-3:] == ["demo", "defaults.mode", "b"]
    with pytest.raises(Refused) as refused:
        settings.change("demo", "count", value="1", cwd="/rt", env=None, run=write)
    assert refused.value.text == "bad TOML at line 2; fix: fix it"
    # An error object with no keys reads as before.
    bare = Run(code=1, stdout=json.dumps({"error": "bad", "fix": None}).encode(), schema=None)
    assert settings.read_schema("demo", cwd="/rt", env=None, run=bare).keys is None


def test_an_empty_path_value_reads_as_none_like_an_empty_default():
    assert not settings.is_changed(_key("dir", "path", "", ""))
    assert not settings.is_changed(_key("dir", "path", None, ""))
    assert settings.is_changed(_key("dir", "path", "/a", ""))

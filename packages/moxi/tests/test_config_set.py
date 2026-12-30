"""Changing settings: `moxi.config.set`, `unset`, `add_item`, `remove_item`, `history`, the
`moxi config set` and `unset` verbs, item types, switch tables, `needs` and `path=`."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from moxi import cli, config
from moxi.config import ConfigError, Schema, SchemaError

#: An absolute path on this system (on Windows a root path names no drive).
ROOTED = os.path.abspath("/var/r")

SCHEMA = """
[backend]
type = "enum"
values = ["local", "remote"]
default = "local"
doc = "Where messages are recorded."
read = "start"
env = "MOXI_DEMO_BACKEND"

[block]
type = "bool"
default = false
doc = "Refuse every send while true."
read = "use"

[local.retain_days]
type = "int"
default = 30
doc = "How many days a message is kept."
read = "start"

[local.root]
type = "path"
default = ""
doc = "Where the record lives."
read = "start"

[watch.tick]
type = "float"
default = 10.0
doc = "Seconds between two looks."
read = "start"

[name]
type = "string"
default = "demo"
doc = "A display name."
read = "use"

[private_names]
type = "list"
items = "str"
default = []
doc = "Names never shown."
read = "use"

[ports]
type = "list"
items = "int"
default = [1]
doc = "Ports to try."
read = "start"

[tags]
type = "list"
default = []
doc = "Anything at all."
read = "use"

[rows]
type = "table"
items = "bool"
default = {}
doc = "A switch per row."
read = "use"

[limits]
type = "table"
items = "int"
default = {}
doc = "A limit per thing."
read = "start"

[codex.defaults]
type = "table"
default = {}
doc = "Defaults for a Codex session."
read = "start"

[old]
retired = "use backend instead"

[gone]
retired = "nothing reads it now; remove gone"
left_out = true
"""

COMMENTED = textwrap.dedent("""\
    # my settings
    block = false  # keep sending

    [local]
    # a month
    retain_days = 30
""")


@pytest.fixture
def demo(site, tmp_path, monkeypatch):
    """Module `demo` with SCHEMA, its config root and the core's state in the test's tmp.
    Returns the config file's path."""
    site.write("moxi_demo/settings.toml", SCHEMA)
    site.module("demo", SETTINGS="'settings.toml'")
    site.module("bare")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MOXI_DEMO_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "core"))
    monkeypatch.delenv("MOXI_DEMO_BACKEND", raising=False)
    return tmp_path / "config" / "demo" / "config.toml"


def read(path: Path) -> dict:
    import tomllib

    return tomllib.loads(path.read_text())


def settings() -> config.Settings:
    return config.load("demo", Schema.parse(SCHEMA))


def refused(call, *args, **kwargs) -> ConfigError:
    with pytest.raises(ConfigError) as caught:
        call(*args, **kwargs)
    return caught.value


# -- set: the value by the key's type ---------------------------------------------------

@pytest.mark.parametrize("given, stored", [("yes", True), ("on", True), ("1", True),
                                           ("true", True), ("No", False), ("off", False),
                                           ("0", False), (True, True), (False, False)])
def test_a_bool_is_read_from_its_words(demo, given, stored):
    config.set_value("demo", "block", given, by="cli")
    assert read(demo)["block"] is stored


@pytest.mark.parametrize("key, given, stored", [
    ("local.retain_days", "7", 7), ("local.retain_days", 7, 7),
    ("watch.tick", "2.5", 2.5), ("watch.tick", 3, 3.0),
    ("name", "a name", "a name"), ("name", 12, "12"),
    ("backend", "remote", "remote"),
    ("local.root", "~/record", "~/record"), ("local.root", ROOTED, ROOTED),
    ("local.root", "", ""),
])
def test_each_scalar_type_is_coerced(demo, key, given, stored):
    config.set_value("demo", key, given, by="cli")
    group, _, leaf = key.rpartition(".")
    table = read(demo)[group] if group else read(demo)
    assert table[leaf] == stored and type(table[leaf]) is type(stored)


@pytest.mark.parametrize("key, given, words", [
    ("block", "maybe", "true or false"), ("block", 1, "true or false"),
    ("local.retain_days", "seven", "an int"), ("local.retain_days", 2.5, "an int"),
    ("local.retain_days", True, "an int"), ("watch.tick", "fast", "a float"),
    ("name", True, "a string"), ("backend", "cloud", "'local', 'remote'"),
    ("local.root", "relative/path", "absolute path"),
])
def test_a_bad_value_is_refused_with_its_fix_and_writes_nothing(demo, key, given, words):
    exc = refused(config.set_value, "demo", key, given, by="cli")
    assert exc.key == key and words in exc.fix and exc.exit_code == 2
    assert not demo.exists()


def test_a_list_and_a_table_are_set_whole(demo):
    config.set_value("demo", "tags", ["a", 2, {"x": 1}], by="cli")
    config.set_value("demo", "codex.defaults", {"sandbox": "read-only"}, by="cli")
    assert read(demo)["tags"] == ["a", 2, {"x": 1}]
    assert read(demo)["codex"]["defaults"] == {"sandbox": "read-only"}
    assert refused(config.set_value, "demo", "tags", "a", by="cli").exit_code == 2
    assert refused(config.set_value, "demo", "codex.defaults", [1], by="cli").exit_code == 2


def test_a_typed_list_checks_every_item(demo):
    config.set_value("demo", "private_names", ["a", 2024], by="cli")
    assert read(demo)["private_names"] == ["a", "2024"]
    config.set_value("demo", "ports", ["80", 443], by="cli")
    assert read(demo)["ports"] == [80, 443]
    exc = refused(config.set_value, "demo", "ports", [80, "http"], by="cli")
    assert "'http'" in exc.problem and "an int" in exc.fix
    assert read(demo)["ports"] == [80, 443]


def test_a_typed_table_coerces_each_entry(demo):
    config.set_value("demo", "limits", {"cpu": "2", "fds": 64}, by="cli")
    assert read(demo)["limits"] == {"cpu": 2, "fds": 64}
    assert refused(config.set_value, "demo", "limits", {"cpu": "lots"}, by="cli").exit_code == 2


# -- add_item and remove_item -------------------------------------------------------------

def test_add_to_a_str_list_stores_the_string(demo):
    config.add_item("demo", "private_names", 2024, by="cli")
    assert read(demo)["private_names"] == ["2024"]
    assert refused(config.add_item, "demo", "ports", "http", by="cli").exit_code == 2


def test_add_starts_from_the_keys_value_now(demo):
    config.add_item("demo", "ports", 8080, by="cli")
    assert read(demo)["ports"] == [1, 8080]
    config.add_item("demo", "ports", 9090, by="cli")
    assert read(demo)["ports"] == [1, 8080, 9090]


def test_an_item_already_held_is_not_added_again(demo):
    config.add_item("demo", "ports", 8080, by="cli")
    before = demo.read_text()
    config.add_item("demo", "ports", 8080, by="cli")
    assert demo.read_text() == before
    assert [r["op"] for r in config.history("demo")] == ["add"]


def test_remove_takes_every_equal_item_and_refuses_one_not_held(demo):
    config.set_value("demo", "tags", ["a", "b", "a"], by="cli")
    config.remove_item("demo", "tags", "a", by="cli")
    assert read(demo)["tags"] == ["b"]
    exc = refused(config.remove_item, "demo", "tags", "zzz", by="cli")
    assert "holds no item" in exc.problem and exc.exit_code == 2


def test_remove_from_a_list_at_its_default_writes_the_rest(demo):
    config.remove_item("demo", "ports", 1, by="cli")
    assert read(demo)["ports"] == []


def test_add_and_remove_take_only_a_list(demo):
    assert "not a list" in refused(config.add_item, "demo", "name", "x", by="cli").problem
    assert "not a list" in refused(config.remove_item, "demo", "rows.a", item=True,
                                   by="cli").problem


def test_add_keeps_the_lists_comments(demo):
    demo.parent.mkdir(parents=True)
    demo.write_text('ports = [\n    1,  # the first\n]\n')
    config.add_item("demo", "ports", 2, by="cli")
    assert "# the first" in demo.read_text()
    assert read(demo)["ports"] == [1, 2]


# -- unset ---------------------------------------------------------------------------------

def test_unset_removes_the_key_so_it_reads_its_default(demo):
    config.set_value("demo", "local.retain_days", 7, by="cli")
    assert settings()["local.retain_days"] == 7
    assert config.unset("demo", "local.retain_days", by="cli") == []
    assert "retain_days" not in demo.read_text()
    assert settings()["local.retain_days"] == 30
    assert settings().source("local.retain_days") == "default"


def test_unset_of_a_key_the_file_lacks_changes_nothing(demo, capsys):
    assert config.unset("demo", "block", by="cli") == []
    assert not demo.parent.exists()
    config.set_value("demo", "name", "x", by="cli")
    before, stamp = demo.read_text(), os.stat(demo).st_mtime_ns
    assert config.unset("demo", "block", by="cli") == []
    assert config.unset("demo", "local.retain_days", by="cli") == []
    assert (demo.read_text(), os.stat(demo).st_mtime_ns) == (before, stamp)
    assert [r["op"] for r in config.history("demo")] == ["set"]
    code, out, err = run(capsys, "config", "unset", "demo", "block")
    assert (code, out, err) == (0, "demo: block is not set in the file; nothing changed\n",
                                "")
    assert [r["op"] for r in config.history("demo")] == ["set"]


# -- the key, the module, the file ---------------------------------------------------------

def test_an_unknown_key_is_refused_with_the_nearest_one(demo):
    exc = refused(config.set_value, "demo", "local.retain_dayz", 1, by="cli")
    assert exc.exit_code == 2 and "not a setting of demo" in exc.problem
    assert "local.retain_days" in exc.fix
    exc = refused(config.set_value, "demo", "qqqqqqqq", 1, by="cli")
    assert "moxi config demo" in exc.fix


def test_a_retired_key_says_what_to_do_now(demo):
    exc = refused(config.set_value, "demo", "old", 1, by="cli")
    assert exc.problem == "is retired" and exc.fix == "use backend instead"


def test_a_left_out_key_is_still_refused_set_and_left_in_the_file_on_another_set(demo):
    exc = refused(config.set_value, "demo", "gone", 1, by="cli")
    assert exc.problem == "is retired" and exc.fix == "nothing reads it now; remove gone"
    demo.parent.mkdir(parents=True, exist_ok=True)
    demo.write_text("gone = 1\n")
    config.set_value("demo", "block", value=True, by="cli")
    assert read(demo) == {"gone": 1, "block": True}
    assert dict(settings().left_out) == {"gone": "nothing reads it now; remove gone"}


def test_unset_removes_a_left_out_key_and_still_refuses_any_other_retired_key(demo,
                                                                            capsys):
    demo.parent.mkdir(parents=True, exist_ok=True)
    demo.write_text("block = true\ngone = 1\n")
    assert config.unset("demo", "gone", by="cli") == []
    assert read(demo) == {"block": True}
    assert dict(settings().left_out) == {}
    assert [(r["key"], r["op"]) for r in config.history("demo")] == [("gone", "unset")]
    demo.write_text("gone = 1\n")
    code, out, err = run(capsys, "config", "unset", "demo", "gone")
    assert (code, out, err) == (0, "demo: gone unset (by cli)\n", "")
    assert read(demo) == {}
    assert config.unset("demo", "gone", by="cli") == []
    exc = refused(config.unset, "demo", "old", by="cli")
    assert exc.problem == "is retired" and exc.fix == "use backend instead"


@pytest.mark.parametrize("module, words", [("nothere", "moxi install nothere"),
                                           ("bare", "nothing to set")])
def test_an_absent_module_or_one_without_settings_refuses_with_exit_3(demo, module, words):
    exc = refused(config.set_value, module, "x", 1, by="cli")
    assert exc.exit_code == 3 and words in exc.fix


@pytest.mark.parametrize("argv", [("set", "demo", "block", "true"),
                                  ("unset", "demo", "block")])
def test_a_schema_whose_override_is_misspelled_refuses_with_exit_3(demo, site, capsys,
                                                                    argv):
    site.write("moxi_demo/settings.toml",
               SCHEMA.replace('env = "MOXI_DEMO_BACKEND"', 'env = "OTHER_BACKEND"'))
    exc = refused(config.set_value, "demo", "block", value=True, by="cli")
    assert exc.exit_code == 3 and "OTHER_BACKEND" in exc.problem
    code, _, err = run(capsys, "config", *argv)
    assert code == 3 and "OTHER_BACKEND" in err
    assert not demo.exists()


def test_set_returns_no_applied_units_and_needs_a_by(demo):
    assert config.set_value("demo", "block", value=True, by="ui") == []
    assert refused(config.set_value, "demo", "block", value=True, by="").exit_code == 2


def test_set_keeps_comments_and_order(demo):
    demo.parent.mkdir(parents=True)
    demo.write_text(COMMENTED)
    config.set_value("demo", "local.retain_days", 7, by="cli")
    config.set_value("demo", "name", "x", by="cli")
    assert demo.read_text() == COMMENTED.replace("retain_days = 30", "retain_days = 7") \
        .replace("# keep sending\n", '# keep sending\nname = "x"\n')


def test_a_change_never_writes_a_file_the_reader_refuses(demo):
    demo.parent.mkdir(parents=True)
    demo.write_text("block = true\nstray = 1\n")
    exc = refused(config.set_value, "demo", "block", value=False, by="cli")
    assert exc.key == "stray"
    assert demo.read_text() == "block = true\nstray = 1\n"
    demo.write_text("block = \n")
    exc = refused(config.set_value, "demo", "block", value=False, by="cli")
    assert "not valid TOML" in exc.problem
    assert config.history("demo") == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_a_new_file_is_0600_and_an_existing_files_mode_is_kept(demo):
    config.set_value("demo", "block", value=True, by="cli")
    assert stat.S_IMODE(os.stat(demo).st_mode) == 0o600
    os.chmod(demo, 0o644)
    config.set_value("demo", "block", value=False, by="cli")
    assert stat.S_IMODE(os.stat(demo).st_mode) == 0o644


#: A holder prints its own pid: on Windows a venv's python.exe starts the interpreter as its
#: child, so `Popen.pid` is not the pid the lock records.
HOLDER = textwrap.dedent("""
    import os, sys, time
    from moxi import files
    with files.lock(sys.argv[1]):
        print("held", os.getpid(), flush=True)
        time.sleep(30)
""")


def test_a_lock_held_past_the_wait_refuses_with_exit_75(demo, monkeypatch):
    monkeypatch.setattr(config, "LOCK_TIMEOUT", 0.2)
    lock = demo.with_name("config.toml.lock")
    proc = subprocess.Popen([sys.executable, "-c", HOLDER, str(lock)],
                            stdout=subprocess.PIPE, text=True)
    try:
        said, _, own_pid = proc.stdout.readline().strip().partition(" ")
        assert said == "held"
        exc = refused(config.set_value, "demo", "block", value=True, by="cli")
    finally:
        proc.kill()
        proc.wait()
    assert exc.exit_code == 75 and own_pid in exc.problem
    assert not demo.exists()


# -- the history ---------------------------------------------------------------------------

def test_every_change_is_recorded_without_its_value(demo, tmp_path):
    config.set_value("demo", "private_names", ["secret-name"], by="ui")
    config.add_item("demo", "private_names", "other-secret", by="moxi install")
    config.remove_item("demo", "private_names", "secret-name", by="cli")
    config.unset("demo", "private_names", by="cli")
    records = config.history("demo")
    assert [(r["module"], r["key"], r["op"], r["by"]) for r in records] == [
        ("demo", "private_names", "set", "ui"),
        ("demo", "private_names", "add", "moxi install"),
        ("demo", "private_names", "remove", "cli"),
        ("demo", "private_names", "unset", "cli")]
    assert all(set(r) == {"module", "key", "op", "by", "at"} for r in records)
    assert all(len(r["at"]) == 20 and r["at"].endswith("Z") for r in records)
    files = list((tmp_path / "core").rglob(config.HISTORY))
    assert len(files) == 1
    assert "secret" not in files[0].read_text()


def test_history_filters_by_key_and_keeps_the_tail(demo):
    for n in range(5):
        config.set_value("demo", "local.retain_days", n, by="cli")
    config.set_value("demo", "block", value=True, by="cli")
    assert len(config.history("demo", "local.retain_days")) == 5
    assert [r["key"] for r in config.history("demo", tail=2)] == ["local.retain_days",
                                                                  "block"]
    assert config.history("other") == []


# -- switch tables -------------------------------------------------------------------------

def test_every_unset_state_of_a_switch_reads_false(demo):
    assert settings()["rows.backup"] is False             # no file
    demo.parent.mkdir(parents=True)
    demo.write_text("block = true\n")
    assert settings()["rows.backup"] is False             # no table
    demo.write_text("[rows]\nother = true\n")
    assert settings()["rows.backup"] is False             # no entry
    assert settings()["rows.other"] is True
    config.set_value("demo", "rows.backup", "yes", by="cli")
    assert read(demo)["rows"]["backup"] is True           # stored as a bool
    assert settings()["rows.backup"] is True
    assert settings().source("rows.backup") == "file"
    config.unset("demo", "rows.backup", by="cli")
    assert read(demo)["rows"] == {"other": True}
    assert settings()["rows.backup"] is False             # unset entry
    assert settings().source("rows.backup") == "default"
    assert "rows.backup" in settings() and "rows.Bad" not in settings()


def test_a_switch_takes_only_a_bool(demo):
    assert "true or false" in refused(config.set_value, "demo", "rows.backup", "3",
                                      by="cli").fix
    exc = refused(config.set_value, "demo", "rows", {"a": True, "b": "yes please"}, by="cli")
    assert exc.exit_code == 2
    assert refused(config.set_value, "demo", "rows", {"Bad": True}, by="cli").exit_code == 2
    config.set_value("demo", "rows", {"a": True, "b": "no"}, by="cli")
    assert read(demo)["rows"] == {"a": True, "b": False}


@pytest.mark.parametrize("text", ['[rows]\nbackup = "yes"\n', "rows = 3\n"])
def test_a_hand_written_non_bool_entry_or_non_table_fails_the_check(demo, text):
    demo.parent.mkdir(parents=True)
    demo.write_text(text)
    with pytest.raises(ConfigError) as caught:
        settings()
    assert caught.value.key == "rows"


def test_only_a_switch_tables_entries_are_keys(demo):
    assert refused(config.set_value, "demo", "limits.cpu", 1, by="cli").exit_code == 2
    assert refused(config.set_value, "demo", "rows.Backup", value=True, by="cli").exit_code == 2
    assert refused(config.set_value, "demo", "rows.a.b", value=True, by="cli").exit_code == 2
    with pytest.raises(KeyError):
        settings()["limits.cpu"]


def test_a_schema_declaring_a_key_under_a_switch_table_is_refused():
    text = SCHEMA + '\n[rows.backup]\ntype = "bool"\ndefault = false\ndoc = "d"\nread = "use"\n'
    with pytest.raises(SchemaError) as caught:
        Schema.parse(text)
    assert caught.value.key == "rows" and "rows.backup" in caught.value.problem
    assert "switch table" in caught.value.problem


@pytest.mark.parametrize("change, switch", [
    ({}, True), ({"read": "start"}, False), ({"default": {"a": True}}, False),
    ({"items": "int"}, False), ({"type": "list", "default": []}, False)])
def test_what_makes_a_switch_table(change, switch):
    spec = {"type": "table", "items": "bool", "default": {}, "doc": "d", "read": "use",
            **change}
    key = config.Key(name="rows", value_type=spec["type"], default=spec["default"], doc="d",
                     read=spec["read"], items=spec["items"])
    assert config.is_switch_table(key) is switch


# -- the schema's new fields ---------------------------------------------------------------

def test_needs_and_items_are_read():
    schema = Schema.parse('[a]\ntype = "list"\nitems = "float"\ndefault = [1]\ndoc = "d"\n'
                          'read = "use"\nneeds = "turns"\n')
    key = schema.keys["a"]
    assert (key.items, key.needs, key.default) == ("float", "turns", [1])
    assert config.load("demo", schema, path="/nonexistent")["a"] == [1.0]


@pytest.mark.parametrize("extra, words", [
    ('type = "bool"\ndefault = false\nitems = "str"', "has items but is a bool"),
    ('type = "list"\ndefault = []\nitems = "string"', "has items 'string'"),
    ('type = "list"\ndefault = ["a"]\nitems = "int"', "has a default that"),
    ('type = "bool"\ndefault = false\nneeds = "Not A Module"', "has needs"),
])
def test_bad_items_or_needs_are_refused(extra, words):
    with pytest.raises(SchemaError, match=words):
        Schema.parse(f'[a]\n{extra}\ndoc = "d"\nread = "use"\n')


def test_a_key_is_a_plain_read_only_record():
    key = config.Key(name="a", value_type="int", default=1, doc="d", read="use")
    assert key == config.Key("a", "int", 1, "d", "use")
    assert hash(key) == hash(config.Key("a", "int", 1, "d", "use"))
    assert (key.values, key.env, key.retired, key.needs, key.items) == (None,) * 5
    with pytest.raises(AttributeError):
        key.default = 2
    assert "Key(name='a'" in repr(key)
    import copy
    import pickle

    assert copy.deepcopy(key) == key == pickle.loads(pickle.dumps(key))


# -- path= ---------------------------------------------------------------------------------

def test_load_and_config_read_a_named_file_in_place(tmp_path):
    schema = Schema.parse(SCHEMA)
    named = tmp_path / "elsewhere.toml"
    named.write_text("block = true\n")
    s = config.load("demo", schema, path=named, env={"HOME": str(tmp_path)})
    assert s["block"] is True and s.file == named
    reader = config.Config("demo", schema, path=str(named), env={"HOME": str(tmp_path)})
    assert reader.start()["block"] is True
    named.write_text("block = 3\n")
    with pytest.raises(ConfigError) as caught:
        config.load("demo", schema, path=named)
    assert caught.value.file == str(named)


# -- the core's own settings ---------------------------------------------------------------

def test_the_cores_schema_and_its_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("MOXI_HOME", str(tmp_path))
    schema = config._core_schema()
    assert list(schema.keys) == ["skills.form", "skills.harnesses", "harnesses",
                                 "accounts", "dependents",
                                 "memory_cap.checks", "memory_cap.dev_scopes",
                                 "memory_cap.required", "memory_cap.static_max_mib",
                                 "memory_cap.tests", "memory_cap.tests_max_mib",
                                 "memory_gate.job_need_mib",
                                 "memory_gate.psi_some_avg60_max", "memory_gate.reserve_mib",
                                 "disk.min_free_gib", "time.zone", "time.clock"]
    s = config.load("moxi", schema)
    assert s["skills.form"] == "auto"
    assert s["skills.harnesses"] == ["claude", "codex"]
    assert s["harnesses"] == [{"name": "claude", "skills": "", "agents": ""},
                              {"name": "codex", "skills": "", "agents": ""}]
    assert s["accounts"] == []
    assert (s["time.zone"], s["time.clock"]) == ("machine", "machine")
    assert [s[key] for key in ("memory_cap.checks", "memory_cap.dev_scopes",
                               "memory_cap.required", "memory_cap.static_max_mib",
                               "memory_cap.tests", "memory_cap.tests_max_mib",
                               "memory_gate.job_need_mib", "memory_gate.psi_some_avg60_max",
                               "memory_gate.reserve_mib")] == [
        False, False, False, 0, False, 0, 0, 0.0, 0]


def test_a_harness_row_is_added_to_the_cores_table(tmp_path, monkeypatch):
    monkeypatch.setenv("MOXI_HOME", str(tmp_path))
    config.add_item("moxi", "harnesses", {"name": "opencode", "skills": "~/s",
                                          "agents": ""}, by="cli")
    s = config.load("moxi", config._core_schema())
    assert [row["name"] for row in s["harnesses"]] == ["claude", "codex", "opencode"]
    text = config._config_file("moxi").read_text()
    assert text.count("[[harnesses]]") == 3 and 'name = "opencode"' in text


def test_the_cores_settings_and_history_follow_only_moxi_home(tmp_path, monkeypatch,
                                                              capsys):
    """The core's file and history are where `paths.core()` puts them: the core's own
    layout reads no `MOXI_MOXI_*` variable."""
    from moxi import paths

    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "home"))
    for name in ("MOXI_MOXI_HOME", "MOXI_MOXI_CONFIG_HOME", "MOXI_MOXI_STATE_HOME"):
        monkeypatch.setenv(name, str(tmp_path / "elsewhere"))
    assert config._config_file("moxi") == paths.core().config_file()
    assert run(capsys, "config", "set", "moxi", "skills.form", "copy")[0] == 0
    assert (paths.core().state_dir() / config.HISTORY).is_file()
    assert config.load("moxi", config._core_schema())["skills.form"] == "copy"
    assert run(capsys, "config", "moxi", "path")[1].strip() == str(
        paths.core().config_file())
    assert not (tmp_path / "elsewhere").exists()


# -- the light import ----------------------------------------------------------------------

def test_importing_moxi_config_loads_nothing_heavy(tmp_path):
    small = tmp_path / "c.toml"
    small.write_text("block = true\n")
    code = textwrap.dedent(f"""
        import sys
        import moxi.config
        at_import = [m for m in ("dataclasses", "typing", "re", "tomllib", "pathlib",
                                 "threading", "copy", "moxi.paths", "moxi.names")
                     if m in sys.modules]
        import pathlib, tomllib  # what the reader needs, and what they load themselves
        before = set(sys.modules)
        schema = moxi.config.Schema.parse('[block]\\ntype = "bool"\\ndefault = false\\n'
                                          'doc = "d"\\nread = "use"\\n')
        moxi.config.load("demo", schema, path={str(small)!r})
        at_load = [m for m in ("dataclasses", "typing", "difflib", "json", "tomlkit",
                               "moxi._vendor.tomlkit", "moxi.files", "moxi.modules")
                   if m in sys.modules and m not in before]
        print(at_import, at_load)
    """)
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, check=True)
    assert done.stdout.strip() == "[] []"


# -- the verbs -----------------------------------------------------------------------------

def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_config_set_prints_the_key_without_its_value(demo, capsys):
    code, out, err = run(capsys, "config", "set", "demo", "private_names",
                         '["hidden-one"]')
    assert (code, out, err) == (0, "demo: private_names set (by cli)\n", "")
    code, out, _ = run(capsys, "config", "set", "demo", "private_names", "--add", "2024",
                       "--by", "ui")
    assert (code, out) == (0, "demo: private_names: one item added (by ui)\n")
    assert read(demo)["private_names"] == ["hidden-one", "2024"]
    code, out, _ = run(capsys, "config", "set", "demo", "private_names", "--remove",
                       "hidden-one")
    assert (code, out) == (0, "demo: private_names: one item removed (by cli)\n")
    code, out, _ = run(capsys, "config", "unset", "demo", "private_names")
    assert (code, out) == (0, "demo: private_names unset (by cli)\n")


def test_config_set_reads_a_list_item_as_toml_when_it_parses(demo, capsys):
    run(capsys, "config", "set", "demo", "tags", "--add", "2024")
    run(capsys, "config", "set", "demo", "tags", "--add", "plain words")
    run(capsys, "config", "set", "demo", "tags", "--add", '{name = "x"}')
    assert read(demo)["tags"] == [2024, "plain words", {"name": "x"}]
    run(capsys, "config", "set", "demo", "codex.defaults", '{sandbox = "read-only"}')
    assert read(demo)["codex"]["defaults"] == {"sandbox": "read-only"}


@pytest.mark.parametrize("argv, code, words", [
    (("demo", "nope", "1"), 2, "not a setting of demo"),
    (("demo", "block", "maybe"), 2, "true or false"),
    (("demo", "tags", "[unclosed"), 2, "one TOML value"),
    (("nothere", "x", "1"), 3, "moxi install nothere"),
    (("demo", "block"), 2, "exactly one of"),
    (("demo", "block", "true", "--add", "x"), 2, "exactly one of"),
])
def test_config_set_refusals_and_their_exits(demo, capsys, argv, code, words):
    got, out, err = run(capsys, "config", "set", *argv)
    assert got == code and words in err and out == ""


def change_json(capsys, *argv):
    """`moxi config <argv> --json`: its exit and the one object stdout holds."""
    code, out, _ = run(capsys, "config", *argv, "--json")
    assert out.endswith("\n") and out.count("\n") == 1
    return code, json.loads(out)


def test_config_set_json_prints_one_object_for_a_saved_value(demo, capsys):
    assert change_json(capsys, "set", "demo", "local.retain_days", "7", "--by", "ui") == (
        0, {"changed": True, "problem": None, "fix": None, "units": []})
    assert read(demo)["local"]["retain_days"] == 7
    assert change_json(capsys, "set", "demo", "tags", "--add", "x") == (
        0, {"changed": True, "problem": None, "fix": None, "units": []})
    assert change_json(capsys, "unset", "demo", "local.retain_days") == (
        0, {"changed": True, "problem": None, "fix": None, "units": []})


def test_config_unset_json_of_a_key_the_file_lacks_is_unchanged(demo, capsys):
    assert change_json(capsys, "unset", "demo", "block") == (
        0, {"changed": False, "problem": None, "fix": None, "units": []})
    assert change_json(capsys, "set", "demo", "tags", "--add", "x")[1]["changed"] is True
    assert change_json(capsys, "set", "demo", "tags", "--add", "x")[1]["changed"] is False


@pytest.mark.parametrize("argv, code, problem, fix", [
    (("set", "demo", "block", "maybe"), 2, "cannot be 'maybe', which is not a bool",
     "give true or false (yes/no, on/off and 1/0 also do)"),
    (("set", "demo", "local.retain_dayz", "1"), 2, "is not a setting of demo",
     "did you mean 'local.retain_days'?"),
    (("unset", "nothere", "x"), 3, "nothere: no distribution in this environment declares "
     "the Moxi module 'nothere' (moxi-nothere is not installed)",
     "install it: moxi install nothere"),
])
def test_config_set_json_gives_a_refusals_problem_and_fix_apart(demo, capsys, argv, code,
                                                                problem, fix):
    got, out = change_json(capsys, *argv)
    assert got == code
    assert out["changed"] is False and out["fix"] == fix and out["units"] == []
    assert out["problem"] == problem


def test_config_set_json_gives_the_modules_own_refusal(checked, capsys):
    code, out = change_json(capsys, "set", "demo", "name", "kept")
    assert (code, out) == (2, {"changed": False, "problem": "is a name kept back",
                               "fix": "pick another name", "units": []})
    code, out = change_json(capsys, "set", "demo", "name", "boom")
    assert (code, out["problem"]) == (2, "demo refuses the file: boom in the file")
    assert not checked.exists()


def test_config_set_json_on_a_locked_file_exits_75(demo, monkeypatch, capsys):
    monkeypatch.setattr(config, "LOCK_TIMEOUT", 0.2)
    lock = demo.with_name("config.toml.lock")
    proc = subprocess.Popen([sys.executable, "-c", HOLDER, str(lock)],
                            stdout=subprocess.PIPE, text=True)
    try:
        said, _, own_pid = proc.stdout.readline().strip().partition(" ")
        assert said == "held"
        code, out = change_json(capsys, "set", "demo", "block", "true")
    finally:
        proc.kill()
        proc.wait()
    assert code == 75 and out["changed"] is False
    assert out["problem"] == f"{demo}: key 'block': is locked by pid {own_pid}"
    assert out["fix"] == "try again once it is free"


def test_config_set_json_names_a_config_file_that_is_not_toml(demo, capsys):
    demo.parent.mkdir(parents=True)
    demo.write_text("block = \n")
    for argv in (("set", "demo", "block", "true"), ("unset", "demo", "block")):
        code, out = change_json(capsys, *argv)
        assert code == 2 and out["changed"] is False
        assert out["problem"].startswith(f"{demo}: is not valid TOML (")
        assert out["fix"] == "correct the file's TOML syntax"
    assert demo.read_text() == "block = \n"


def test_config_set_json_names_the_schema_when_another_key_is_malformed(demo, site, capsys):
    site.write("moxi_demo/settings.toml", SCHEMA.replace(
        'doc = "A display name."', 'doc = "A display name."\nunit = "words"'))
    code, out = change_json(capsys, "set", "demo", "block", "true")
    assert (code, out) == (3, {
        "changed": False,
        "problem": "demo's settings schema cannot be read: moxi_demo/settings.toml: "
                   "key 'name': has unit but is a string",
        "fix": "remove unit; only an int or a float has a unit", "units": []})
    assert not demo.exists()


def test_config_set_json_keeps_a_bad_value_of_the_key_itself_bare(demo, capsys):
    demo.parent.mkdir(parents=True)
    demo.write_text("block = true\n")
    code, out = change_json(capsys, "set", "demo", "local.retain_days", "seven")
    assert (code, out["problem"]) == (2, "cannot be 'seven', which is not an int")


def test_config_show_says_who_last_set_each_key(demo, capsys):
    run(capsys, "config", "set", "demo", "block", "true", "--by", "ui")
    run(capsys, "config", "set", "demo", "rows.backup", "on")
    out = run(capsys, "config", "demo")[1]
    lines = out.splitlines()
    block = lines.index("block = true    [file]")
    assert lines[block + 2].startswith("    last set by ui at ")
    rows = next(i for i, line in enumerate(lines) if line.startswith("rows = "))
    assert lines[rows + 2].startswith("    last set by cli at ")
    name = next(i for i, line in enumerate(lines) if line.startswith("name = "))
    assert not lines[name + 2].startswith("    last")


def test_config_moxi_reads_the_cores_own_settings(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MOXI_HOME", str(tmp_path))
    code, out, _ = run(capsys, "config", "moxi", "path")
    assert code == 0 and out.strip().endswith(os.path.join("moxi", "config.toml"))
    assert run(capsys, "config", "set", "moxi", "skills.form", "copy")[0] == 0
    code, out, _ = run(capsys, "config", "moxi")
    assert code == 0 and 'skills.form = "copy"    [file]' in out


def test_config_help_names_set_and_unset(capsys):
    code, out, _ = run(capsys, "config", "--help")
    assert code == 0 and "moxi config set" in out and "moxi config unset" in out


def test_the_history_file_holds_json_lines(demo, tmp_path):
    config.set_value("demo", "block", value=True, by="cli")
    path = next((tmp_path / "core").rglob(config.HISTORY))
    assert json.loads(path.read_text().splitlines()[0])["key"] == "block"


def test_an_untyped_list_tells_one_from_true(demo):
    config.set_value("demo", "tags", [True], by="cli")
    config.add_item("demo", "tags", 1, by="cli")
    assert read(demo)["tags"] == [True, 1]
    config.remove_item("demo", "tags", item=True, by="cli")
    assert read(demo)["tags"] == [1]


# -- the module's own check: CONFIG_CHECK ---------------------------------------------------

CHECK = '''
from moxi.config import ConfigError

#: Each call: the text given, and the config file's text on disk at that moment.
CALLS = []
WATCH = []


def check(text):
    on_disk = WATCH[0].read_text() if WATCH and WATCH[0].exists() else None
    CALLS.append((text, on_disk))
    if "boom" in text:
        raise ValueError("boom in the file\\nand a second line")
    if "quiet" in text:
        raise RuntimeError()
    if "kept" in text:
        raise ConfigError(None, "name", "is a name kept back", "pick another name")
    if "elsewhere" in text:
        raise ConfigError("/elsewhere/tmp-copy.toml", "name", "is elsewhere", "move it")
    return "ignored"
'''


@pytest.fixture
def checked(demo, site):
    """Module `demo`, now declaring `CONFIG_CHECK` as `moxi_demo.check:check`. Returns the
    config file's path; the check's module records each call."""
    site.write("moxi_demo/check.py", CHECK)
    site.module("demo", SETTINGS="'settings.toml'", CONFIG_CHECK="'moxi_demo.check:check'")
    check = _check_module()
    check.WATCH[:] = [demo]
    check.CALLS.clear()
    return demo


def _check_module():
    """The fake module's check, the module `moxi.config` imports to run it."""
    import importlib

    return importlib.import_module("moxi_demo.check")


def calls() -> list:
    return _check_module().CALLS


def test_a_module_with_no_check_sets_as_before(demo):
    from moxi import modules

    assert modules.load("demo").config_check is None
    config.set_value("demo", "name", "boom", by="cli")
    assert read(demo)["name"] == "boom"


def test_the_check_is_given_the_whole_new_text_before_it_is_written(checked):
    checked.parent.mkdir(parents=True)
    checked.write_text(COMMENTED)
    assert config.set_value("demo", "name", "fine", by="cli") == []
    (text, on_disk), = calls()
    assert on_disk == COMMENTED
    assert text == checked.read_text() and 'name = "fine"' in text


@pytest.mark.parametrize("change", [
    lambda: config.set_value("demo", "name", "boom", by="cli"),
    lambda: config.add_item("demo", "tags", "boom", by="cli"),
])
def test_a_refusing_check_leaves_the_file_unchanged(checked, change):
    checked.parent.mkdir(parents=True)
    checked.write_text(COMMENTED)
    exc = refused(change)
    assert checked.read_text() == COMMENTED
    assert config.history("demo") == []
    assert exc.file == str(checked)


def test_a_new_file_the_check_refuses_is_never_made(checked):
    refused(config.set_value, "demo", "name", "boom", by="cli")
    assert not checked.exists()


@pytest.mark.parametrize("op, key, args", [
    ("set_value", "block", (True,)),
    ("unset", "block", ()),
    ("add_item", "tags", ("y",)),
    ("remove_item", "tags", ("x",)),
])
def test_another_exception_names_the_key_changed_and_its_first_line(checked, op, key,
                                                                     args):
    checked.parent.mkdir(parents=True)
    before = 'name = "boom"\nblock = false\ntags = ["x"]\n'
    checked.write_text(before)
    exc = refused(getattr(config, op), "demo", key, *args, by="cli")
    assert type(exc) is ConfigError and exc.exit_code == 2
    assert (exc.file, exc.key) == (str(checked), key)
    assert exc.problem == "demo refuses the file: boom in the file"
    assert str(exc).startswith(f"{checked}: key {key!r}: demo refuses the file: ")
    assert checked.read_text() == before


def test_an_exception_with_no_text_is_named_by_its_type(checked):
    exc = refused(config.set_value, "demo", "name", "quiet", by="cli")
    assert exc.problem == "demo refuses the file: RuntimeError"


def test_a_config_error_from_the_check_keeps_its_key_and_reason(checked):
    exc = refused(config.set_value, "demo", "name", "kept", by="cli")
    assert (exc.key, exc.problem, exc.fix) == ("name", "is a name kept back",
                                               "pick another name")
    assert exc.file == str(checked)


def test_a_check_s_error_names_the_config_file_never_another_path(checked):
    exc = refused(config.set_value, "demo", "name", "elsewhere", by="cli")
    assert (exc.file, exc.key, exc.problem) == (str(checked), "name", "is elsewhere")
    assert "/elsewhere" not in str(exc)


def test_the_check_runs_after_the_readers_check(checked):
    checked.parent.mkdir(parents=True)
    checked.write_text("stray = 1\n")
    exc = refused(config.set_value, "demo", "name", "boom", by="cli")
    assert exc.key == "stray"
    assert calls() == []


def test_a_check_that_cannot_be_imported_refuses_with_exit_3(demo, site):
    site.module("demo", SETTINGS="'settings.toml'", CONFIG_CHECK="'moxi_demo.gone:check'")
    exc = refused(config.set_value, "demo", "name", "x", by="cli")
    assert exc.exit_code == 3 and "moxi_demo.gone:check" in exc.problem
    assert not demo.exists()


@pytest.mark.parametrize("argv", [("set", "demo", "name", "x"),
                                  ("unset", "demo", "name"),
                                  ("demo", "check")])
def test_a_bad_env_variable_never_refuses_a_change_or_the_check(checked, capsys,
                                                                         monkeypatch, argv):
    checked.parent.mkdir(parents=True)
    checked.write_text('backend = "local"\nname = "y"\n')
    monkeypatch.setenv("MOXI_DEMO_BACKEND", "bogus")
    with pytest.raises(ConfigError):
        settings()
    code, _, err = run(capsys, "config", *argv)
    assert (code, err) == (0, "")
    assert calls()


def test_config_set_and_unset_print_the_refusal_with_the_config_file(checked, capsys):
    code, out, err = run(capsys, "config", "set", "demo", "name", "boom")
    assert (code, out) == (2, "")
    assert f"{checked}: key 'name': demo refuses the file: boom in the file" in err
    checked.parent.mkdir(parents=True, exist_ok=True)
    checked.write_text('name = "boom"\ntags = ["x"]\n')
    code, out, err = run(capsys, "config", "unset", "demo", "block")
    assert code == 2 and f"{checked}: key 'block': demo refuses the file" in err
    for flag, item in (("--add", "y"), ("--remove", "x")):
        code, out, err = run(capsys, "config", "set", "demo", "tags", flag, item)
        assert code == 2 and f"{checked}: key 'tags': demo refuses the file" in err
    assert checked.read_text() == 'name = "boom"\ntags = ["x"]\n'


def test_config_check_runs_both_checks_over_the_file(checked, capsys):
    code, out, _ = run(capsys, "config", "demo", "check")
    assert code == 0 and out == f"ok: {checked} (no file: every key at its default)\n"
    assert calls()[-1][0] == ""
    checked.parent.mkdir(parents=True)
    checked.write_text('name = "boom"\n')
    code, out, err = run(capsys, "config", "demo", "check")
    assert (code, out) == (1, "")
    assert f"{checked}: demo refuses the file: boom in the file" in err
    checked.write_text('name = "kept"\n')
    code, _, err = run(capsys, "config", "demo", "check")
    assert code == 1 and f"{checked}: key 'name': is a name kept back" in err
    checked.write_text('stray = 1\n')
    code, _, err = run(capsys, "config", "demo", "check")
    assert code == 1 and "key 'stray'" in err
    checked.write_text('name = "fine"\n')
    assert run(capsys, "config", "demo", "check")[0] == 0
    assert calls()[-1][0] == 'name = "fine"\n'


# -- check_text: the reader over a text alone ------------------------------------------------

def test_check_text_reads_the_text_alone(monkeypatch):
    schema = Schema.parse(SCHEMA)
    monkeypatch.setenv("MOXI_DEMO_BACKEND", "bogus")
    before = dict(config._cache)
    got = config.check_text("demo", schema, 'backend = "remote"\n[local]\nretain_days = 3\n'
                            'root = "~/rec"\n')
    assert (got["backend"], got.source("backend"), got.file) == ("remote", "file", None)
    empty = config.check_text("demo", schema, "")
    assert (empty["backend"], empty.source("backend")) == ("local", "default")
    assert config._cache == before


def test_check_text_gives_the_values_load_gives_from_the_same_text(demo):
    text = ('private_names = ["a"]\n[local]\nretain_days = 3\nroot = "~/rec"\n'
            '[watch]\ntick = 2\n')
    demo.parent.mkdir(parents=True)
    demo.write_text(text)
    given, loaded = config.check_text("demo", Schema.parse(SCHEMA), text), settings()
    assert dict(given.values) == dict(loaded.values)
    assert dict(given.sources) == dict(loaded.sources)
    assert isinstance(given["local.root"], Path) and given["watch.tick"] == 2.0


@pytest.mark.parametrize("text, key, words", [
    ("stray = 1\n", "stray", "not a setting of this module"),
    ("old = 1\n", "old", "retired"),
    ("block = 3\n", "block", "not a bool"),
    ('backend = "far"\n', "backend", "cannot be"),
    ('[local]\nroot = "rel/path"\n', "local.root", "relative path"),
    ("block = \n", None, "not valid TOML"),
])
def test_check_text_refuses_as_the_reader_does_naming_no_file(text, key, words):
    with pytest.raises(ConfigError) as caught:
        config.check_text("demo", Schema.parse(SCHEMA), text)
    assert (caught.value.file, caught.value.key) == (None, key)
    assert words in caught.value.problem


# -- the timer fence -----------------------------------------------------------------------

@pytest.fixture
def timed(site, tmp_path, monkeypatch):
    """`demo` with two timers, one behind `block`, one behind the switch-table entry
    `rows.nightly`, and a daemon behind `rows.relay`; and fake reads under the person test
    and the page's mark, which pass as a person's own terminal until told otherwise:
    `terminal` (both streams), `harness` (the agent test), `found` (the walk), `first`
    (the first Moxi program or unit above the run) and `env` (the start environment)."""
    from moxi import _mark, terminal
    from moxi.terminal import _person, _walk

    site.write("moxi_demo/settings.toml", SCHEMA)
    site.module("demo", SETTINGS="'settings.toml'", TIMERS=(
        "{'sweep': {'command': 'moxi-demo-sweep', 'switch': 'block', 'every': '5m'}, "
        "'nightly': {'command': 'moxi-demo-nightly', 'switch': 'rows.nightly', "
        "'at': ['03:00']}}"),
        DAEMONS="{'relay': {'command': 'moxi-demo-relay', 'switch': 'rows.relay'}}")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MOXI_DEMO_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "core"))
    state = {"terminal": True, "harness": None, "found": None, "first": None, "env": {}}
    monkeypatch.setattr(_person, "_stream_terminal", lambda *a, **k: state["terminal"])
    monkeypatch.setattr(terminal, "agent", lambda *a, **k: state["harness"])
    monkeypatch.setattr(_walk, "agent", lambda *a, **k: state["harness"])
    monkeypatch.setattr(_walk, "walk", lambda *a, **k: state["found"])
    monkeypatch.setattr(_walk, "first_module", lambda *a, **k: state["first"])
    monkeypatch.setattr(_mark, "start_env", state["env"])
    monkeypatch.setattr(config, "apply_units", lambda *a, **k: [])
    return state, tmp_path / "config" / "demo" / "config.toml"


def with_services(site):
    from moxi import modules

    site.module("services")
    modules.reset()


#: The refusal without services installed.
REFUSAL = "Turning a timer on is for the operator, at their own terminal."
#: Anything Moxi started above the run: the walk's finding, of any kind.
MOXI_WINDOW = object()


def refuse_as(state, who: str) -> None:
    """Make the fake reads say `who`: an agent's session (its tool holding a terminal),
    a run with no terminal, or a window Moxi started."""
    if who == "agent":
        state["harness"] = "claude"
    elif who == "no terminal":
        state["terminal"] = False
    else:
        state["found"] = MOXI_WINDOW


@pytest.mark.parametrize("who", ["agent", "no terminal", "window"])
@pytest.mark.parametrize("argv", [("block", "true"), ("rows.nightly", "yes"),
                                  ("rows", '{nightly = true}')],
                         ids=["switch", "entry", "table"])
def test_a_timer_turned_on_by_anyone_but_the_person_is_refused_and_writes_nothing(
        timed, capsys, argv, who):
    state, path = timed
    refuse_as(state, who)
    code, out, err = run(capsys, "config", "set", "demo", *argv)
    assert code == 3 and not path.exists()
    assert err.strip() == f"moxi: config set demo {argv[0]}: {REFUSAL}"
    code, out, err = run(capsys, "config", "set", "demo", *argv, "--json")
    assert code == 3 and json.loads(out) == {"changed": False, "problem": REFUSAL,
                                             "fix": None, "units": []}
    assert not path.exists()


@pytest.mark.parametrize("argv, text", [
    (("block", "true"), "Turning a timer on from here goes through `moxi services enable "
                        "demo/sweep`, which asks the operator's approval."),
    (("rows.relay", "true"), "Turning a daemon on from here goes through `moxi services "
                             "enable demo/relay`, which asks the operator's approval."),
    (("rows", "{nightly = true, relay = true}"),
     "Turning a timer and a daemon on from here goes through `moxi services enable "
     "demo/nightly demo/relay`, which asks the operator's approval."),
], ids=["timer", "daemon", "both"])
def test_with_services_the_refusal_names_its_enable(timed, site, capsys, argv, text):
    state, path = timed
    with_services(site)
    state["harness"] = "codex"
    code, out, err = run(capsys, "config", "set", "demo", *argv)
    assert code == 3 and not path.exists()
    assert err.strip() == f"moxi: config set demo {argv[0]}: {text}"


@pytest.mark.parametrize("who", ["agent", "no terminal", "window", "person"])
def test_a_daemon_switch_takes_the_person_test(timed, capsys, who):
    state, path = timed
    if who != "person":
        refuse_as(state, who)
    code, out, err = run(capsys, "config", "set", "demo", "rows.relay", "true")
    if who == "person":
        assert code == 0, err
        assert read(path)["rows"] == {"relay": True}
    else:
        assert code == 3 and not path.exists()
        assert err.strip() == ("moxi: config set demo rows.relay: Turning a daemon on is "
                               "for the operator, at their own terminal.")


@pytest.mark.parametrize("who", ["agent", "no terminal", "window", "person"])
def test_a_wrapped_foreign_timer_s_switch_takes_the_person_test(
        timed, site, capsys, monkeypatch, who):
    from moxi.units import _types, _wrap

    state, path = timed
    with_services(site)
    monkeypatch.setattr(_wrap, "wraps", lambda module: {
        "backup.timer": _types.Wrapped("demo", "rows.backup", "backup")}
        if module == "demo" else {})
    if who != "person":
        refuse_as(state, who)
    code, out, err = run(capsys, "config", "set", "demo", "rows.backup", "true")
    if who == "person":
        assert code == 0, err
        assert read(path)["rows"] == {"backup": True}
    else:
        # services turns on only the foreign timers it wrapped itself.
        assert code == 3 and not path.exists()
        assert err.strip() == f"moxi: config set demo rows.backup: {REFUSAL}"


def test_a_timer_services_wrapped_is_named_by_its_row(timed, site, monkeypatch):
    from moxi import modules
    from moxi.units import _turn_on, _types, _wrap

    site.write("moxi_services/settings.toml",
               '[adopted]\ntype = "table"\nitems = "bool"\ndefault = {}\ndoc = "d"\n'
               'read = "use"\n')
    site.module("services", SETTINGS="'settings.toml'")
    modules.reset()
    monkeypatch.setattr(_wrap, "wraps", lambda module: {
        "backup.timer": _types.Wrapped("services", "adopted.backup", "backup")}
        if module == "services" else {})
    units = _turn_on.turned_on("services", "adopted.backup", "set", "true")
    assert units == [("timer", "backup", True)]
    assert _turn_on.refused_text("services", units) == (
        "Turning a timer on from here goes through `moxi services enable "
        "services/backup`, which asks the operator's approval.")


DAEMON_REFUSAL = "Turning a daemon on is for the operator, at their own terminal."
SWITCH_DOOR = "'switch': 'rows.door', "
SWITCH_SAME = "'switch': 'rows.same', "


def with_login_switches(site):
    """`demo` with a timer behind `rows.nightly`, a daemon with a login switch alone
    (`rows.shell`), one with a `switch` and another login switch (`rows.door`,
    `rows.early`), and one whose `switch` and login switch are one key (`rows.same`)."""
    from moxi import modules

    def daemon(login, switch=""):
        return (f"{{'command': 'moxi-demo-d', {switch}'socket': {{"
                "'setting': 'local.retain_days', 'addresses': ['127.0.0.1'], "
                f"'start': {{'login': '{login}'}}}}}}")

    site.module("demo", ANNOUNCES="2", SETTINGS="'settings.toml'",
                TIMERS="{'nightly': {'command': 'moxi-demo-nightly', "
                       "'switch': 'rows.nightly', 'at': ['03:00']}}",
                DAEMONS=(f"{{'shell': {daemon('rows.shell')}, "
                         f"'door': {daemon('rows.early', SWITCH_DOOR)}, "
                         f"'same': {daemon('rows.same', SWITCH_SAME)}}}"))
    modules.reset()


def through(ids, what):
    return (f"Turning {what} on from here goes through `moxi services enable {ids}`, "
            "which asks the operator's approval.")


@pytest.mark.parametrize("argv, text", [
    (("rows.shell", "true"), DAEMON_REFUSAL),
    (("rows.early", "true"), DAEMON_REFUSAL),
    (("rows.door", "true"), through("demo/door", "a daemon")),
    (("rows.same", "true"), through("demo/same", "a daemon")),
    (("rows", "{nightly = true, shell = true}"),
     through("demo/nightly", "a timer")
     + " Turning demo/shell on is for the operator, at their own terminal."),
    (("rows", "{door = true, early = true}"), through("demo/door", "a daemon")),
], ids=["login", "login-beside-a-switch", "switch-beside-a-login", "one-key", "both-kinds",
        "one-daemon-by-both"])
def test_the_refusal_names_services_only_for_what_services_can_turn_on(
        timed, site, capsys, argv, text):
    state, path = timed
    with_login_switches(site)
    with_services(site)
    state["harness"] = "claude"
    code, out, err = run(capsys, "config", "set", "demo", *argv)
    assert code == 3 and not path.exists()
    assert err.strip() == f"moxi: config set demo {argv[0]}: {text}"


@pytest.mark.parametrize("argv, text", [
    (("rows.shell", "true"), DAEMON_REFUSAL),
    (("rows", "{nightly = true, shell = true}"),
     "Turning a timer and a daemon on is for the operator, at their own terminal."),
], ids=["login", "both-kinds"])
def test_without_services_a_login_switch_reads_as_any_other(timed, site, capsys, argv, text):
    state, path = timed
    with_login_switches(site)
    state["harness"] = "claude"
    code, out, err = run(capsys, "config", "set", "demo", *argv)
    assert code == 3 and not path.exists()
    assert err.strip() == f"moxi: config set demo {argv[0]}: {text}"


def test_a_wraps_read_that_fails_counts_no_wrapped_timer(timed, capsys, monkeypatch):
    from moxi.units import _wrap

    state, path = timed
    state["harness"] = "claude"

    def broken(module):
        raise OSError("unreadable drop-in")

    monkeypatch.setattr(_wrap, "wraps", broken)
    assert run(capsys, "config", "set", "demo", "rows.backup", "true")[0] == 0


def test_answer_takes_the_person_test_as_set_does(timed, site, capsys):
    state, path = timed
    site.module("demo", SETTINGS="'settings.toml'", QUESTIONS="{'block': 'Block sends'}",
                TIMERS="{'sweep': {'command': 'moxi-demo-sweep', 'switch': 'block', "
                       "'every': '5m'}}")
    from moxi import modules

    modules.reset()
    state["terminal"] = False
    code, out, err = run(capsys, "config", "answer", "demo", "block", "on")
    assert code == 3 and not path.exists()
    assert err.strip() == f"moxi: config answer demo block: {REFUSAL}"
    state["terminal"] = True
    assert run(capsys, "config", "answer", "demo", "block", "on")[0] == 0
    assert read(path)["block"] is True


@pytest.mark.parametrize("harness, first, env, passes", [
    (None, "ui", {"MOXI_UI_PERSON": "1"}, True),
    ("claude", "ui", {"MOXI_UI_PERSON": "1"}, False),
    (None, None, {"MOXI_UI_PERSON": "1"}, False),
    (None, "slots", {"MOXI_UI_PERSON": "1"}, False),
    (None, "ui", {"MOXI_UI_PERSON": "yes"}, False),
    (None, "ui", {}, False),
], ids=["page", "agent-sets-it", "bash-parent", "other-module", "not-1", "no-mark"])
def test_the_page_s_mark_counts_only_from_ui_with_no_agent(timed, capsys, harness, first,
                                                           env, passes):
    state, path = timed
    state.update(terminal=False, found=MOXI_WINDOW, harness=harness, first=first)
    state["env"].update(env)
    code, out, err = run(capsys, "config", "set", "demo", "block", "true", "--by", "ui")
    if passes:
        assert code == 0, err
        assert read(path)["block"] is True
    else:
        assert code == 3 and not path.exists()
        assert err.strip() == f"moxi: config set demo block: {REFUSAL}"


def test_turning_a_timer_off_or_a_key_no_timer_reads_is_never_refused(timed, capsys):
    state, path = timed
    state["harness"] = "codex"
    for argv in (("block", "false"), ("rows.nightly", "false"), ("name", "x"),
                 ("local.retain_days", "3")):
        code, out, err = run(capsys, "config", "set", "demo", *argv)
        assert code == 0, err
    # Setting an on switch on again turns nothing on.
    state["harness"] = None
    assert run(capsys, "config", "set", "demo", "block", "true")[0] == 0
    state["harness"] = "codex"
    assert run(capsys, "config", "set", "demo", "block", "true")[0] == 0
    # Unset of a switch whose default is off turns nothing on.
    assert run(capsys, "config", "unset", "demo", "block")[0] == 0


def test_the_person_turns_a_timer_on_as_before(timed, capsys):
    state, path = timed
    code, out, err = run(capsys, "config", "set", "demo", "block", "true")
    assert code == 0, err
    assert read(path)["block"] is True


def test_turned_on_reads_set_and_unset(timed):
    from moxi import units
    from moxi.units._turn_on import turned_on

    assert units.switched_timers("demo", "block") == ["sweep"]
    assert units.switched_timers("demo", "rows") == ["nightly"]
    assert units.switched_timers("demo", "name") == []
    assert turned_on("demo", "block", "set", "true") == [("timer", "sweep", True)]
    assert turned_on("demo", "block", "set", "false") == []
    assert turned_on("demo", "block", "unset") == []
    assert turned_on("demo", "name", "set", "x") == []


def test_the_refusal_a_released_services_reads_is_still_a_sentence():
    """moxi-services up to 0.1.3 fills `{harness}` in and shows the text as its refusal."""
    from moxi import units

    text = units.TIMER_ON_REFUSED.format(harness="Claude")
    assert "agent session (Claude)" in text and text.endswith(".")


# -- a module's own fence ------------------------------------------------------------------

@pytest.fixture
def fenced(site, timed):
    """`timed`, its module keeping `name = "kept"` for the person: a `CONFIG_FENCE`."""
    site.write("moxi_demo/fence.py", (
        "def fence(now, after):\n"
        "    if now['name'] == 'kept' and after['name'] != 'kept':\n"
        "        return 'Letting {the} name go'\n"))
    site.module("demo", SETTINGS="'settings.toml'", CONFIG_FENCE="'moxi_demo.fence:fence'",
                TIMERS="{'sweep': {'command': 'moxi-demo-sweep', 'switch': 'block', "
                       "'every': '5m'}}")
    return timed


#: The refusal where no launcher is installed to ask the operator, before the command.
FENCED = ("Letting {the} name go is for the operator, and nothing can ask them from here "
          "(no distribution in this environment declares the Moxi module 'launcher' "
          "(moxi-launcher is not installed)). Ask them to run, at their own terminal:\n")


@pytest.mark.parametrize("argv", [("set", "demo", "name", "x"), ("unset", "demo", "name")],
                         ids=["set", "unset"])
def test_an_agent_is_refused_what_the_modules_fence_names_and_the_person_is_not(
        fenced, capsys, argv):
    agent, path = fenced
    agent["harness"] = "claude"
    assert run(capsys, "config", "set", "demo", "name", "kept")[0] == 0
    before = path.read_bytes()

    from moxi.terminal import pasted_line

    shown = pasted_line(["moxi", "config", *argv])
    code, out, err = run(capsys, "config", *argv)
    assert code == 3 and err.strip() == f"moxi: config {argv[0]} demo name: {FENCED}{shown}"
    code, out, err = run(capsys, "config", *argv, "--json")
    assert code == 3 and json.loads(out) == {"changed": False, "problem": FENCED + shown,
                                             "fix": shown, "units": []}
    assert path.read_bytes() == before
    # Another key, and a timer turned on, read as before.
    assert run(capsys, "config", "set", "demo", "local.retain_days", "3")[0] == 0
    code, out, err = run(capsys, "config", "set", "demo", "block", "true")
    assert code == 3 and REFUSAL in err

    agent["harness"] = None
    assert run(capsys, "config", *argv)[0] == 0


def test_person_only_reads_and_writes_nothing(fenced):
    _agent, path = fenced
    assert config.person_only("demo", "name", "set", "x") is None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('name = "kept"\n', encoding="utf-8")
    assert config.person_only("demo", "name", "set", "x") == "Letting {the} name go"
    assert config.person_only("demo", "name", "unset") == "Letting {the} name go"
    with pytest.raises(config.ConfigError, match="not a list"):
        config.person_only("demo", "name", "add", "x")
    assert path.read_text(encoding="utf-8") == 'name = "kept"\n'


# -- a timer turned on whose unit is not written ------------------------------------------

UNWRITTEN = "demo/sweep is not written yet; moxi install demo --units-only writes it"
SHARED = ("demo/nightly is not written yet; to write it: moxi config set demo rows.nightly "
          "false, then: moxi install demo --units-only, then: moxi config set demo "
          "rows.nightly true")


@pytest.fixture
def unwritten(timed, site, tmp_path, monkeypatch):
    """`timed`'s `demo` with nothing written, its commands on the PATH and the fake backend:
    `sweep` behind `block`, `nightly` behind `rows.nightly`, which the daemon `relay` also
    switches. `block` is an install choice."""
    import moxi.paths
    from moxi import modules
    from moxi.units import _backend
    from moxi_dev.testing import console_script

    from fake_backend import FakeBackend

    # A module's own config home gives its units no name of their own, so plan refuses it.
    monkeypatch.delenv("MOXI_DEMO_CONFIG_HOME")
    for name in ("CONFIG", "STATE", "DATA", "CACHE"):
        monkeypatch.setenv(f"XDG_{name}_HOME", str(tmp_path / name.lower()))
    scripts = tmp_path / "bin"
    scripts.mkdir()
    monkeypatch.setattr(moxi.paths, "_scripts", lambda: scripts)
    for name in ("sweep", "nightly", "relay"):
        console_script(scripts, f"moxi-demo-{name}")
    site.module("demo", SETTINGS="'settings.toml'", QUESTIONS="{'block': 'Block sends'}",
                DAEMONS="{'relay': {'command': 'moxi-demo-relay', 'switch': 'rows.nightly'}}",
                TIMERS=(
        "{'sweep': {'command': 'moxi-demo-sweep', 'switch': 'block', 'every': '5m'}, "
        "'nightly': {'command': 'moxi-demo-nightly', 'switch': 'rows.nightly', "
        "'at': ['03:00']}}"))
    modules.reset()
    with _backend.use(FakeBackend(tmp_path / "units")):
        yield moxi.paths.Layout("demo").config_file()


def test_turning_a_timer_on_whose_unit_is_not_written_names_the_verb(unwritten, capsys):
    code, out, err = run(capsys, "config", "set", "demo", "block", "true")
    assert code == 0, err
    assert out.splitlines() == ["demo: block set (by cli)", UNWRITTEN]
    assert read(unwritten)["block"] is True
    # Set on again, it still reads on with no unit, so the line is said again.
    code, out, err = run(capsys, "config", "set", "demo", "block", "true", "--json")
    assert code == 0, err
    assert json.loads(out)["units"] == [UNWRITTEN]


def test_the_unwritten_timers_lines_are_the_cores_for_any_caller(unwritten):
    from moxi import units

    assert units.unwritten_timers("demo", "block") == []
    config.set_value("demo", "block", value=True, by="cli")
    assert units.unwritten_timers("demo", "block") == [UNWRITTEN]
    assert units.unwritten_timers("demo", "name") == []
    assert units.unwritten_timers("moxi", "time.zone") == []


def test_the_json_units_list_stays_present_and_empty_with_nothing_to_say(unwritten,
                                                                        capsys):
    for argv in (("set", "demo", "block", "false"), ("set", "demo", "name", "x"),
                 ("unset", "demo", "block")):
        code, out, err = run(capsys, "config", *argv, "--json")
        assert code == 0, err
        assert json.loads(out)["units"] == [], argv
    code, out, err = run(capsys, "config", "set", "demo", "block", "false")
    assert code == 0 and UNWRITTEN not in out


def test_a_written_timer_turned_on_says_nothing_more(unwritten, capsys):
    from moxi import units
    from moxi.units import _state

    for change in units.plan("demo", only=["sweep"]):
        _state.record("demo", change.name, change.digest)
    assert all(a.ok for a in units.apply(units.plan("demo", only=["sweep"]),
                                         say=lambda line: None))
    code, out, err = run(capsys, "config", "set", "demo", "block", "true")
    assert code == 0, err
    assert out.splitlines() == ["demo: block set (by cli)"]


@pytest.mark.parametrize("argv", [("rows.nightly", "true"), ("rows", "{nightly = true}")],
                         ids=["entry", "table"])
def test_a_timer_on_a_shared_switch_names_the_shared_form(unwritten, capsys, argv):
    code, out, err = run(capsys, "config", "set", "demo", *argv, "--json")
    assert code == 0, err
    assert json.loads(out)["units"] == [SHARED]


def test_answering_a_timer_s_switch_on_names_the_verb_too(unwritten, capsys):
    code, out, err = run(capsys, "config", "answer", "demo", "block", "on")
    assert code == 0, err
    assert out.splitlines() == ["demo: block answered on (by cli)", UNWRITTEN]
    code, out, err = run(capsys, "config", "answer", "demo", "block", "on", "--json")
    assert code == 0, err
    assert json.loads(out)["units"] == [UNWRITTEN]


def test_an_agent_is_refused_before_any_line(unwritten, timed, capsys):
    timed[0]["harness"] = "claude"
    code, out, err = run(capsys, "config", "set", "demo", "block", "true", "--json")
    assert code == 3 and json.loads(out)["units"] == []

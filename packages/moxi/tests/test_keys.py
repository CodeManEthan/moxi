"""The record of keys each installed copy declares (`moxi._keys`), and the
reader's rule for a key its copy does not know."""

from __future__ import annotations

import json
import os
import sys
import types
from pathlib import Path

import pytest

from moxi import _keys, config
from moxi.config import ConfigError, Schema

SCHEMA = """
[backend]
type = "string"
default = "local"
doc = "Where messages are recorded."
read = "start"

[local.retain_days]
type = "int"
default = 30
doc = "How many days the record keeps a message."
read = "start"

[policy.other]
type = "string"
default = ""
doc = "Another policy setting."
read = "start"
"""

NEWER_NAMES = ["archive", "archive.record", "backend", "local",
               "local.retain_days", "policy", "policy.other",
               "policy.queue_owner"]


@pytest.fixture
def schema():
    return Schema.parse(SCHEMA)


def record_file() -> Path:
    path = _keys.record_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def dist_info(tmp_path: Path, *, editable: bool = False) -> Path:
    info = tmp_path / "other" / "moxi_demo-9.9.dist-info"
    info.mkdir(parents=True, exist_ok=True)
    (info / "RECORD").write_text("moxi_demo/__init__.py,sha256=x,1\n")
    if editable:
        (info / "direct_url.json").write_text(json.dumps(
            {"url": "file:///src", "dir_info": {"editable": True}}))
    return info


def entry(info: Path, names, version: str = "9.9") -> dict:
    return {"dist_info": str(info),
            "stamp": (info / "RECORD").stat().st_mtime_ns,
            "version": version, "names": list(names)}


def write_record(data) -> Path:
    path = record_file()
    path.write_text(json.dumps(data))
    return path


def other_record(tmp_path: Path, names=NEWER_NAMES, module: str = "demo",
                 **kwargs) -> Path:
    info = dist_info(tmp_path, **kwargs)
    return write_record({"format": 1,
                         module: {"/other/env": entry(info, names)}})


def load(schema, text: str):
    return config.check_text("demo", schema, text)


# -- the reader ---------------------------------------------------------------------


def test_an_unknown_group_a_live_entry_lists_is_left_out_whole(schema, tmp_path):
    other_record(tmp_path)
    settings = load(schema, 'backend = "remote"\n[archive]\nrecord = "/x"\n')
    assert settings["backend"] == "remote"
    assert list(settings.left_out) == ["archive"]
    assert settings.left_out["archive"].startswith(
        "declared by demo 9.9 in /other/env; this copy (")


def test_an_unknown_key_in_a_known_group_is_left_out(schema, tmp_path):
    other_record(tmp_path)
    settings = load(schema, '[policy]\nqueue_owner = "a"\nother = "b"\n')
    assert settings["policy.other"] == "b"
    assert list(settings.left_out) == ["policy.queue_owner"]


def test_a_name_only_this_copy_lists_raises(schema, tmp_path):
    info = dist_info(tmp_path)
    write_record({"format": 1, "demo": {
        os.path.abspath(sys.prefix): entry(info, NEWER_NAMES)}})
    with pytest.raises(ConfigError, match="is not a setting"):
        load(schema, "[archive]\nrecord = 1\n")


def test_a_name_whose_record_is_gone_or_newer_raises(schema, tmp_path):
    info = dist_info(tmp_path)
    write_record({"format": 1, "demo": {"/other/env": entry(info, NEWER_NAMES)}})
    record = info / "RECORD"
    stamp = record.stat()
    os.utime(record, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1_000_000))
    with pytest.raises(ConfigError, match="is not a setting"):
        load(schema, "[archive]\nrecord = 1\n")
    record.unlink()
    with pytest.raises(ConfigError, match="is not a setting"):
        load(schema, "[archive]\nrecord = 1\n")


def test_an_unlisted_name_and_no_record_raise(schema, tmp_path):
    other_record(tmp_path)
    with pytest.raises(ConfigError, match="is not a setting"):
        load(schema, "typo = 1\n")
    record_file().unlink()
    with pytest.raises(ConfigError, match="is not a setting"):
        load(schema, "[archive]\nrecord = 1\n")


@pytest.mark.parametrize("data", [
    "not json",
    json.dumps({"format": 2, "demo": {"/other/env": {}}}),
    json.dumps({"demo": {"/other/env": {}}}),
    json.dumps({"format": 1, "demo": {"/other/env": {
        "dist_info": 1, "stamp": "x", "version": 2, "names": "archive"}}}),
    json.dumps({"format": 1, "demo": ["/other/env"]}),
])
def test_a_record_that_cannot_be_used_is_no_entry(schema, tmp_path, data):
    record_file().write_text(data)
    with pytest.raises(ConfigError, match="is not a setting"):
        load(schema, "[archive]\nrecord = 1\n")


def test_an_editable_copy_does_not_count(schema, tmp_path):
    other_record(tmp_path, editable=True)
    with pytest.raises(ConfigError, match="is not a setting"):
        load(schema, "[archive]\nrecord = 1\n")


def test_a_clean_file_never_opens_the_record(schema, monkeypatch):
    def refused(module):
        raise AssertionError("the record was read")

    monkeypatch.setattr(_keys, "declared_names", refused)
    assert load(schema, 'backend = "remote"\n')["backend"] == "remote"


def test_check_text_and_load_read_the_record_under_a_moved_home(
        schema, tmp_path, monkeypatch):
    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "moved"))
    other_record(tmp_path)
    text = "[archive]\nrecord = 1\n"
    assert list(load(schema, text).left_out) == ["archive"]
    path = tmp_path / "config.toml"
    path.write_text(text)
    settings = config.load("demo", schema, env={}, path=path)
    assert list(settings.left_out) == ["archive"]


# -- recording ----------------------------------------------------------------------


def fake_dist(info: Path, version: str = "1.2"):
    return types.SimpleNamespace(_path=str(info), version=version)


@pytest.fixture
def own(tmp_path, monkeypatch):
    info = tmp_path / "own" / "moxi_demo-1.2.dist-info"
    info.mkdir(parents=True)
    (info / "RECORD").write_text("moxi_demo/__init__.py,sha256=x,1\n")
    monkeypatch.setattr(_keys, "_distribution", lambda module: fake_dist(info))
    return info


def test_record_keys_writes_its_own_entry_only_when_changed(schema, own):
    _keys.record_keys("demo", schema)
    path = record_file()
    data = json.loads(path.read_text())
    held = data["demo"][os.path.abspath(sys.prefix)]
    assert data["format"] == 1 and held["version"] == "1.2"
    assert held["names"] == ["backend", "local", "local.retain_days",
                             "policy", "policy.other"]
    stamp = path.stat().st_mtime_ns
    _keys.record_keys("demo", schema)
    assert path.stat().st_mtime_ns == stamp
    wider = Schema.parse(SCHEMA + '\n[fresh]\ntype = "int"\ndefault = 1\n'
                           'doc = "New."\nread = "use"\n')
    _keys.record_keys("demo", wider)
    held = json.loads(path.read_text())["demo"][os.path.abspath(sys.prefix)]
    assert "fresh" in held["names"]


def test_record_keys_prunes_entries_whose_record_is_gone(schema, own, tmp_path):
    gone = dist_info(tmp_path / "gone")
    stale = entry(gone, NEWER_NAMES)
    (gone / "RECORD").unlink()
    write_record({"format": 1, "other": {"/gone/env": stale}})
    _keys.record_keys("demo", schema)
    assert "other" not in json.loads(record_file().read_text())


def test_record_keys_survives_a_corrupt_or_unwritable_file(schema, own, monkeypatch):
    record_file().write_text("not json")
    _keys.record_keys("demo", schema)
    assert json.loads(record_file().read_text())["format"] == 1
    monkeypatch.setattr(_keys, "record_path", lambda: record_file().parent)
    _keys.record_keys("demo", schema)


def test_record_keys_keeps_a_newer_format(schema, own):
    write_record({"format": 2, "demo": {}})
    before = record_file().read_bytes()
    _keys.record_keys("demo", schema)
    assert record_file().read_bytes() == before
    assert _keys.declared_names("demo") == {}


def test_an_editable_writer_records_nothing(schema, own, monkeypatch):
    (own / "direct_url.json").write_text(json.dumps(
        {"url": "file:///src", "dir_info": {"editable": True}}))
    _keys.record_keys("demo", schema)
    assert not record_file().exists() or "demo" not in json.loads(
        record_file().read_text())


# -- the writers and where it shows ---------------------------------------------------


def test_config_show_records_and_check_does_not(site, tmp_path, monkeypatch):
    from moxi import cli

    site.write("moxi_alpha/settings.toml", SCHEMA.replace("demo", "alpha"))
    site.module("alpha", SETTINGS="'settings.toml'")
    monkeypatch.setenv("MOXI_ALPHA_CONFIG_HOME", str(tmp_path / "config"))
    seen = []
    monkeypatch.setattr(_keys, "record_keys",
                        lambda module, schema: seen.append(module))
    assert cli.main(["config", "alpha", "show"]) == 0
    assert cli.main(["config", "alpha", "check"]) == 0
    assert seen == ["alpha"]


def test_the_settle_step_records(site, tmp_path, monkeypatch):
    from moxi import _settle

    site.write("moxi_demo/settings.toml", SCHEMA)
    site.module("demo", SETTINGS="'settings.toml'")
    seen = []
    monkeypatch.setattr(_keys, "record_keys",
                        lambda module, schema: seen.append(module))
    assert _settle.setup_only("demo") == 0
    assert seen == ["demo"]


def test_the_doctors_settings_check_records_and_warns(
        site, tmp_path, monkeypatch, capsys):
    from moxi.doctor import _run

    site.write("moxi_alpha/settings.toml", SCHEMA.replace("demo", "alpha"))
    site.module("alpha", SETTINGS="'settings.toml'")
    home = tmp_path / "config"
    monkeypatch.setenv("MOXI_ALPHA_CONFIG_HOME", str(home))
    seen = []
    monkeypatch.setattr(_keys, "record_keys",
                        lambda module, schema: seen.append(module))
    ctx = _run._Context(["alpha"], None)
    rows = _run._check_settings(ctx)
    assert seen == ["alpha"]
    assert [row.state for row in rows if row.name == "settings"] == ["ok"]

    path = home / "alpha" / "config.toml"
    path.parent.mkdir(parents=True)
    path.write_text("[archive]\nrecord = 1\n")
    other_record(tmp_path, module="alpha")
    rows = _run._check_settings(ctx)
    warned = [row for row in rows if row.name == "settings"]
    assert [row.state for row in warned] == ["warn"]
    assert "archive" in warned[0].detail


def test_a_second_read_during_a_drift_does_not_load_the_record_again(
        schema, tmp_path, monkeypatch):
    info = dist_info(tmp_path)
    keys_path = other_record(tmp_path)
    loads = {"n": 0}
    real_read = _keys._read

    def counting():
        loads["n"] += 1
        return real_read()

    monkeypatch.setattr(_keys, "_read", counting)
    path = tmp_path / "demo.toml"
    path.write_text("[archive]\nrecord = 1\n")
    reader = config.Config("demo", schema, env={}, path=path)
    started = reader.start()
    assert list(started.left_out) == ["archive"]
    assert loads["n"] == 1
    assert reader.use("backend") == "local"
    assert list(reader.current().left_out) == ["archive"]
    assert loads["n"] == 1

    def later(file: Path) -> None:
        stamp = file.stat()
        os.utime(file, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1_000_000))

    later(keys_path)
    again = config.load("demo", schema, env={}, path=path)
    assert list(again.left_out) == ["archive"]
    assert loads["n"] == 2
    later(info / "RECORD")
    with pytest.raises(ConfigError, match="is not a setting"):
        config.load("demo", schema, env={}, path=path)
    assert loads["n"] == 3


def test_a_second_config_use_does_not_look_up_own_version_again(
        schema, tmp_path, monkeypatch):
    module = "versioncache"
    other_record(tmp_path, module=module)
    calls = {"n": 0}

    def distribution(loaded_module):
        assert loaded_module == module
        calls["n"] += 1
        return types.SimpleNamespace(version="1.2")

    monkeypatch.setattr(_keys, "_distribution", distribution)
    path = tmp_path / "demo.toml"
    path.write_text("[archive]\nrecord = 1\n")
    reader = config.Config(module, schema, env={}, path=path)
    assert list(reader.start().left_out) == ["archive"]
    assert reader.use("backend") == "local"
    assert reader.use("backend") == "local"
    assert calls["n"] == 1


def test_config_set_unset_and_answer_record_on_both_branches(
        site, tmp_path, monkeypatch):
    from moxi import cli

    site.write("moxi_alpha/settings.toml", SCHEMA + """
[block]
type = "bool"
default = false
doc = "Block sends."
read = "use"
""")
    site.module("alpha", SETTINGS="'settings.toml'",
                QUESTIONS="{'block': 'Block sends'}")
    monkeypatch.setenv("MOXI_ALPHA_CONFIG_HOME", str(tmp_path / "config"))
    seen = []
    monkeypatch.setattr(_keys, "record_keys",
                        lambda module, schema: seen.append(module))
    assert cli.main(["config", "set", "alpha", "backend", "remote"]) == 0
    assert cli.main(["config", "unset", "alpha", "backend"]) == 0
    assert cli.main(["config", "answer", "alpha", "block", "on"]) == 0
    assert cli.main(["config", "set", "moxi", "skills.form", "copy"]) == 0
    assert cli.main(["config", "unset", "moxi", "skills.form"]) == 0
    assert seen == ["alpha", "alpha", "alpha", "moxi", "moxi"]


def test_settle_records(site, tmp_path, monkeypatch):
    from moxi import _settle
    from moxi.units import _backend

    from fake_backend import FakeBackend

    site.write("moxi_demo/settings.toml", SCHEMA)
    site.module("demo", SETTINGS="'settings.toml'")
    monkeypatch.setattr(_settle, "_state", _settle._Signals())
    seen = []
    monkeypatch.setattr(_keys, "record_keys",
                        lambda module, schema: seen.append(module))
    with _backend.use(FakeBackend(tmp_path / "units")):
        assert _settle.settle("demo") == 0
    assert seen == ["demo"]


def test_config_set_still_refuses_a_key_another_copy_declares(
        site, tmp_path, monkeypatch, capsys):
    from moxi import cli

    site.write("moxi_alpha/settings.toml", SCHEMA.replace("demo", "alpha"))
    site.module("alpha", SETTINGS="'settings.toml'")
    monkeypatch.setenv("MOXI_ALPHA_CONFIG_HOME", str(tmp_path / "config"))
    other_record(tmp_path, module="alpha")
    assert cli.main(["config", "set", "alpha", "archive", "1"]) != 0
    assert "is not a setting" in capsys.readouterr().err

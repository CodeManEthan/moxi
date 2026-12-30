"""What the cloud setup script carries (`cloud_guards`) and the seal the check compares at
each call. A seal that holds lets calls run with nobody asked, so each part of it is made
wrong in turn here, and must stop every allow."""

from __future__ import annotations

import hashlib
import json
import os
import types
from pathlib import Path

import pytest
from moxi import config as moxi_config
from moxi_dev.testing import short_dir

import moxi_turns as turns
from moxi_turns import claude_cloud, guards
from moxi_turns.claude_cloud import CloudGuardsError, Expectations, cloud_guards
from moxi_turns.guards import Guard
from moxi_turns.guards.run import GuardRunner

OWN = '''
from moxi_turns.guards import Guard
def judge(call): return None
GUARDS = (Guard(name="own", calls={"claude": ("Bash",)}, judge=":judge"),)
'''
ASKS = OWN.replace(', judge=":judge"', ', judge=":judge", step="ask"').replace("own", "asks")


class Home:
    """One home with turns' config in it: the user's machine's, or the session's."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.env = {"HOME": str(root), "USERPROFILE": str(root),
                    "MOXI_HOME": str(root / "moxi"), "PATH": os.environ["PATH"]}

    def config(self, text: str, module: str = "turns") -> None:
        path = self.root / "moxi" / "config" / module / "config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def file(self, name: str, text: str) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return path

    def runner(self, env=None) -> GuardRunner:
        runner = GuardRunner("claude", env=env or self.env, watched=False,
                             in_endpoint=False)
        runner.reload()
        return runner

    def why(self, env=None) -> str:
        """Why the seal doesn't hold here; empty while it does."""
        got = claude_cloud.sealed(self.runner(env), env=self.env)
        assert got.ok is (got.why == "")
        return got.why


def listing(*entries) -> str:
    return "run = [" + ", ".join(json.dumps(str(e)) for e in entries) + "]\n"


@pytest.fixture
def machine():
    with short_dir("ch-") as root:
        yield Home(root / "user")


def carry(home: Home, carried, root: Path, *, more: str = "") -> Home:
    """A session holding what `carried` names, set as `moxi config set` would, and sealed."""
    there = Home(root)
    paths = []
    for f in carried.files:
        paths.append(there.file(f"moxi/config/turns/{f.path}", f.text))
    there.config("[guards]\n" + listing(*carried.guards, *paths) + more)
    with pytest.MonkeyPatch.context() as patch:
        for name in list(os.environ):
            if claude_cloud.names_location(name):
                patch.delenv(name)
        for name, value in there.env.items():
            patch.setenv(name, value)
        for s in carried.settings:
            moxi_config._change(s.module, s.key, "set", s.text, by="test", text=True)
    seal = claude_cloud.seal_path(there.env)
    seal.parent.mkdir(parents=True, exist_ok=True)
    seal.write_text(carried.expectations)
    return there


@pytest.fixture
def vm(machine):
    """A session sealed with the removal guard, question mode and one guard file."""
    path = machine.file("own guard.py", OWN)
    machine.config("[guards]\nremoval = true\nquestion_mode = true\nmax_wait_ms = 2500\n"
                   + listing(path) + '[prompt]\nown_origins = ["composer", "é\\"x"]\n')
    there = carry(machine, cloud_guards(env=machine.env), machine.root.parent / "vm")
    assert there.why() == ""
    return there


# -- what is carried ------------------------------------------------------------------------

def test_the_guards_that_are_on_are_carried_with_settings_files_and_expectations(machine):
    first = machine.file("a/own.py", OWN)
    second = machine.file("b/own.py", OWN.replace('"own"', '"other"').replace("\n", "\r\n"))
    machine.config("[guards]\nremoval = true\n" + listing(first, second))
    got = turns.cloud_guards(env=machine.env, made="2026-01-02T03:04:05Z")
    assert got.guards == ("turns.removal",) and got.modules == ("turns",)
    assert [(s.module, s.key, s.text) for s in got.settings] == [
        ("turns", "guards.max_wait_ms", "3000"), ("turns", "guards.removal", "true")]
    assert [(f.source, f.path) for f in got.files] == [
        (str(second), "guards/1/own.py"), (str(first), "guards/2/own.py")]
    assert all("\r" not in f.text for f in got.files)
    said = json.loads(got.expectations)
    assert said["format"] == 1 and said["made"] == "2026-01-02T03:04:05Z"
    assert said["max_wait_ms"] == hashlib.sha256(b"3000").hexdigest()
    assert said["guards"] == [{"id": "turns.removal", "settings": {
        "guards.removal": hashlib.sha256(b"true").hexdigest()}}]
    assert {i for f in said["files"] for i in f["guards"]} == {"file:own.own",
                                                              "file:own.other"}
    for f, row in zip(got.files, said["files"]):
        assert row["sha256"] == hashlib.sha256(f.text.encode()).hexdigest()
        assert row["path"] == f.path


def add_homeonly(monkeypatch):
    """A module `homeonly` whose only guard says it is not carried into a cloud session."""
    from moxi import modules

    target = types.SimpleNamespace(
        GUARDS=(Guard(name="stays-home", calls={"claude": ("Bash",)},
                      judge="moxi_turns.guards.removal:judge", cloud_carried=False),),
        SETTING_KEYS={"stays-home": ()})
    real = modules.extensions
    monkeypatch.setattr(modules, "extensions", lambda group: [
        *real(group), *([types.SimpleNamespace(name="homeonly", load=lambda: target)]
                        if group == guards.GROUP else [])])
    return target


def test_a_guard_that_is_not_carried_is_absent_from_every_part(machine, peer):
    peer.GUARDS = (*peer.GUARDS, Guard(
        name="stays-home", calls={"claude": ("Bash",)},
        judge="moxi_turns.guards.removal:judge", cloud_carried=False))
    peer.SETTING_KEYS = {"watch": ("watch.enabled",), "stays-home": ("watch.level",)}
    machine.config('[watch]\nenabled = true\nlevel = 2\n', "peer")
    got = cloud_guards(env=machine.env)
    assert got.guards == ("peer.watch",)
    # Its module is still there, because the carried `watch` guard needs it.
    assert got.modules == ("peer", "turns")
    assert ("peer", "watch.level") not in {(s.module, s.key) for s in got.settings}
    assert "stays-home" not in got.expectations
    said = json.loads(got.expectations)
    assert [row["id"] for row in said["guards"]] == ["peer.watch"]
    assert Guard(name="x", calls={"claude": ("Bash",)}, deny="no",
                 cloud_carried="no").problems()


def test_a_module_needed_only_by_a_not_carried_guard_is_not_among_the_modules(
        machine, monkeypatch):
    add_homeonly(monkeypatch)
    machine.config("[guards]\nremoval = true\n" + listing("homeonly.stays-home"))
    got = cloud_guards(env=machine.env)
    assert got.guards == ("turns.removal",) and got.modules == ("turns",)
    assert "stays-home" not in got.expectations
    assert all(s.module != "homeonly" for s in got.settings)


def test_inside_a_cloud_session_a_not_carried_guard_does_not_run_and_the_seal_holds(
        vm, monkeypatch):
    assert vm.why() == ""                       # without its module installed there
    add_homeonly(monkeypatch)
    edit(turns_config(vm), "run = [", 'run = ["homeonly.stays-home", ')
    runner = vm.runner()
    try:
        assert "homeonly.stays-home" not in {e.id for e in runner.entries}
        assert "homeonly.stays-home" not in {e.id for e in runner.left_out}
    finally:
        runner.close()
    assert vm.why() == ""                       # with its module installed there


def test_launch_stamps_play_no_part_and_a_guard_without_a_claude_pattern_stays_out(machine):
    from moxi_turns import tool_list

    codex = machine.file("codex.py", OWN.replace('"claude"', '"codex"'))
    machine.config("[guards]\nremoval = true\n" + listing(codex))
    got = cloud_guards(env={**machine.env, tool_list.TOOLS_ENV: "nonsense"})
    assert got.guards == ("turns.removal",) and got.files == ()


@pytest.mark.parametrize("config", ["", "[guards]\nquestion_mode = true\n", None])
def test_with_no_guard_that_judges_calls_nothing_is_carried(machine, config):
    if config is None:
        config = "[guards]\n" + listing(machine.file("asks.py", ASKS))
    machine.config(config)
    with pytest.raises(CloudGuardsError, match="would run without asking you"):
        cloud_guards(env=machine.env)


def test_a_guard_that_does_not_load_or_shares_an_id_is_refused(machine):
    bad = machine.file("bad.py", "import nothing_of_this_name\n")
    machine.config("[guards]\nremoval = true\n" + listing(bad))
    with pytest.raises(CloudGuardsError, match="bad.py.*does not load"):
        cloud_guards(env=machine.env)
    machine.config("[guards]\n" + listing(machine.file("a/own.py", OWN),
                                          machine.file("b/own.py", OWN)))
    with pytest.raises(CloudGuardsError, match="its id is taken"):
        cloud_guards(env=machine.env)
    machine.config("[guards\n")
    with pytest.raises(CloudGuardsError, match="config doesn't read"):
        cloud_guards(env=machine.env)


def test_a_file_that_is_not_utf8_text_is_refused_by_name(machine):
    path = machine.file("own.py", "# -*- coding: latin-1 -*-\n# x\n" + OWN)
    path.write_bytes(path.read_bytes().replace(b"# x", b"# \xe9"))
    machine.config("[guards]\n" + listing(path))
    with pytest.raises(CloudGuardsError, match="own.py: the file isn't UTF-8"):
        cloud_guards(env=machine.env)


# -- another module's guard -----------------------------------------------------------------

SCHEMA = '''
[watch.enabled]
type = "bool"
default = false
doc = "On."
read = "use"

[watch.level]
type = "float"
default = 1.5
doc = "A level."
read = "use"

[watch.place]
type = "path"
default = ""
doc = "A place."
read = "use"

[watch.moved]
type = "string"
default = ""
doc = "Moved by a variable."
read = "use"
env = "MOXI_PEER_MOVED"

[watch.marks]
type = "table"
default = {}
doc = "Marks by name."
read = "use"
'''


@pytest.fixture
def peer(monkeypatch):
    """A module `peer` with one guard; its file's `SETTING_KEYS` can be changed."""
    from moxi import modules

    target = types.SimpleNamespace(
        GUARDS=(Guard(name="watch", calls={"claude": ("*",)}, switch="watch.enabled",
                      judge="moxi_turns.guards.removal:judge"),),
        SETTING_KEYS={"watch": ("watch.enabled", "watch.level", "watch.place",
                                "watch.marks")})
    real, real_schema = modules.extensions, guards._schema_of
    schema = moxi_config.Schema.parse(SCHEMA)
    monkeypatch.setattr(modules, "extensions", lambda group: [
        *real(group), *([types.SimpleNamespace(name="peer", load=lambda: target)]
                        if group == guards.GROUP else [])])
    monkeypatch.setattr(guards, "_schema_of",
                        lambda module: schema if module == "peer" else real_schema(module))
    real_change = moxi_config._schema_of
    monkeypatch.setattr(moxi_config, "_schema_of", lambda module: (
        (schema, None) if module == "peer" else real_change(module)))
    return target


def test_a_setting_reads_the_same_in_the_session_whatever_its_type(machine, peer):
    machine.config('[watch]\nenabled = true\nlevel = 2\nplace = "~/a/../b c"\n'
                   'marks = {one = [1, 2.5, "x\\"y"], two = {deep = false}}\n', "peer")
    got = cloud_guards(env=machine.env)
    assert got.modules == ("peer", "turns")
    texts = {s.key: s.text for s in got.settings if s.module == "peer"}
    assert texts["watch.place"] == "~/b c" and texts["watch.level"] == "2.0"
    there = carry(machine, got, machine.root.parent / "elsewhere" / "vm")
    assert there.why() == ""
    # The same place written whole, and the same value spelled another way.
    path = there.root / "moxi" / "config" / "peer" / "config.toml"
    path.write_text(path.read_text().replace('"~/b c"', json.dumps(str(there.root / "b c"))))
    assert there.why() == ""


def test_a_setting_of_none_is_not_set_and_a_new_default_for_it_is_seen(machine, peer):
    machine.config("[watch]\nenabled = true\n", "peer")
    got = cloud_guards(env=machine.env)
    assert "watch.place" not in {s.key for s in got.settings}
    there = carry(machine, got, machine.root.parent / "vm")
    assert there.why() == ""
    there.config('[watch]\nenabled = true\nplace = "~/x"\n', "peer")
    assert there.why() == "peer.watch: watch.place isn't what the script set"


def test_a_path_outside_the_home_is_refused_by_name(machine, peer):
    for place in (machine.root.parent / "other", machine.root / ".." / "x"):
        machine.config("[watch]\nenabled = true\nplace = " + json.dumps(str(place)), "peer")
        with pytest.raises(CloudGuardsError, match="watch.place.*isn't under your home"):
            cloud_guards(env=machine.env)


@pytest.mark.parametrize("keys, why", [
    (None, "hasn't said"), ({}, "hasn't said"), ({"watch": "watch.enabled"}, "hasn't said"),
    ({"watch": (1,)}, "hasn't said"), ({"watch": ("watch.gone",)}, "no setting watch.gone"),
    ({"watch": ("watch.moved",)}, "environment can override watch.moved")])
def test_a_guard_whose_settings_cannot_be_told_is_refused(machine, peer, keys, why):
    machine.config("[watch]\nenabled = true\n", "peer")
    there = carry(machine, cloud_guards(env=machine.env), machine.root.parent / "vm")
    peer.SETTING_KEYS = keys
    with pytest.raises(CloudGuardsError, match=why) as got:
        cloud_guards(env=machine.env)
    assert "peer.watch" in str(got.value)
    # A newer Moxi in the session whose guard says that no longer matches.
    assert there.why().startswith("peer.watch: ")


@pytest.mark.parametrize("name", ["watch.gone", "watch.moved"])
def test_a_named_setting_the_seal_cannot_read_does_not_match(machine, peer, name):
    machine.config("[watch]\nenabled = true\n", "peer")
    there = carry(machine, cloud_guards(env=machine.env), machine.root.parent / "vm")
    peer.SETTING_KEYS = {"watch": (name,)}
    seal = claude_cloud.seal_path(there.env)
    said = json.loads(seal.read_text())
    row = next(r for r in said["guards"] if r["id"] == "peer.watch")
    row["settings"] = {name: hashlib.sha256(b'""').hexdigest()}
    seal.write_text(json.dumps(said))
    assert name in there.why()


# -- the seal, each part wrong in turn ------------------------------------------------------

def turns_config(vm) -> Path:
    return vm.root / "moxi" / "config" / "turns" / "config.toml"


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def reseal(vm, change) -> None:
    """The seal with `change` made to its table."""
    path = claude_cloud.seal_path(vm.env)
    said = json.loads(path.read_text())
    change(said)
    path.write_text(json.dumps(said))


def test_a_changed_setting_stops_the_seal_and_the_old_value_brings_it_back(vm):
    edit(turns_config(vm), "max_wait_ms = 2500", "max_wait_ms = 2501")
    assert vm.why() == "turns: guards.max_wait_ms isn't what the script set"
    edit(turns_config(vm), "max_wait_ms = 2501", "max_wait_ms = 2500")
    assert vm.why() == ""
    edit(turns_config(vm), '"composer"', '"page"')
    assert vm.why() == "turns.question-mode: prompt.own_origins isn't what the script set"


def test_a_switch_turned_off_stops_the_seal_though_the_list_keeps_the_guard(vm):
    edit(turns_config(vm), "removal = true", "removal = false")
    assert vm.why() == "turns.removal: guards.removal isn't what the script set"


def test_a_guard_or_a_file_gone_from_the_list_stops_the_seal(vm):
    text = turns_config(vm).read_text()
    edit(turns_config(vm), '"turns.removal", ', "")
    edit(turns_config(vm), "removal = true", "removal = false")
    assert "turns.removal: it isn't on" in vm.why()
    turns_config(vm).write_text(text)
    path = str(vm.root / "moxi" / "config" / "turns" / "guards" / "1" / "own guard.py")
    edit(turns_config(vm), ", " + json.dumps(path), "")
    assert "guards/1/own guard.py: it isn't on guards.run" in vm.why()


def test_a_guard_file_changed_gone_or_unreadable_stops_the_seal(vm):
    path = vm.root / "moxi" / "config" / "turns" / "guards" / "1" / "own guard.py"
    text = path.read_bytes()
    path.write_bytes(text + b" ")
    assert vm.why() == "guards/1/own guard.py: its text isn't what the script wrote"
    # Another line end is the same text.
    path.write_bytes(text.replace(b"\n", b"\r\n"))
    assert vm.why() == ""
    path.write_bytes(b"GUARDS = ()\n")
    assert "guards/1/own guard.py" in vm.why()
    path.unlink()
    assert "own guard.py" in vm.why()


def test_the_seal_compares_the_text_that_was_loaded_not_what_the_file_holds_now(vm):
    path = vm.root / "moxi" / "config" / "turns" / "guards" / "1" / "own guard.py"
    text = path.read_bytes()
    sealed = vm.runner()
    path.write_bytes(text + b"# other\n")
    other = vm.runner()
    assert claude_cloud.sealed(sealed, env=vm.env).ok
    path.write_bytes(text)
    assert not claude_cloud.sealed(other, env=vm.env).ok
    # A runner that lives with the session keeps no text, so nothing vouches for its files.
    runner = GuardRunner("claude", env=vm.env, watched=False)
    runner.reload()
    assert "wasn't kept" in claude_cloud.sealed(runner, env=vm.env).why


def test_a_file_loads_from_its_source_as_python_loads_it(machine):
    """A byte-order mark, a coding line, Windows line ends and the module's own names."""
    more = "HERE = __file__\nSELF = __name__\nWORD = 'é'\n"
    for n, raw in enumerate((
            b"\xef\xbb\xbf" + (OWN + more).encode(),
            ("# -*- coding: utf-8 -*-" + OWN + more).replace("\n", "\r\n").encode(),
            ("# -*- coding: latin-1 -*-" + OWN + more).encode("latin-1"))):
        path = machine.file(f"own{n}.py", "")
        path.write_bytes(raw)
        plain, = (o for o in guards.load([str(path)]).on if o.found.source == "py")
        read, = (o for o in guards.load([str(path)], from_source=True).on
                 if o.found.source == "py")
        assert plain.found.raw is None and read.found.raw == raw
        for name in ("HERE", "SELF", "WORD"):
            assert getattr(read.found.space, name) == getattr(plain.found.space, name)
    toml = machine.file("own.toml", '[[guard]]\nname = "no"\ndeny = "é"\n'
                                    'calls = { claude = ["Bash"] }\n')
    plain, = (o for o in guards.load([str(toml)]).on if o.found.source == "toml")
    read, = (o for o in guards.load([str(toml)], from_source=True).on
             if o.found.source == "toml")
    assert read == plain and read.found.raw == toml.read_bytes()


def test_a_config_that_does_not_read_or_a_problem_anywhere_stops_the_seal(vm):
    text = turns_config(vm).read_text()
    edit(turns_config(vm), "run = [", 'run = ["gone.guard", ')
    assert "gone.guard" in vm.why()
    turns_config(vm).write_text("[guards\n" + text)
    assert vm.why() == "turns' config doesn't read"


@pytest.mark.parametrize("change", [
    lambda s: s.update(format=2), lambda s: s.update(format=True), lambda s: s.pop("format"),
    lambda s: s.update(more=1), lambda s: s.pop("max_wait_ms"),
    lambda s: s.update(max_wait_ms=""), lambda s: s.update(max_wait_ms=None),
    lambda s: s.update(guards={}), lambda s: s.update(files=None),
    lambda s: s.update(guards=[], files=[]),
    lambda s: s["guards"].append(s["guards"][0]),
    lambda s: s["guards"][0].update(settings=[]), lambda s: s["guards"][0].pop("settings"),
    lambda s: s["guards"][0].update(id="turns.gone"),
    lambda s: s["guards"][0].update(settings={}),
    lambda s: s["guards"][0]["settings"].update({"guards.run": "0" * 64}),
    lambda s: s["guards"][0].update(settings=dict.fromkeys(s["guards"][0]["settings"], "x")),
    lambda s: s["guards"][0].update(
        settings=dict.fromkeys(s["guards"][0]["settings"], "0" * 64)),
    lambda s: s["files"][0].update(sha256="0" * 64),
    lambda s: s["files"][0].update(path="guards/2/own guard.py"),
    lambda s: s["files"][0].update(path="../own guard.py"),
    lambda s: s["files"][0].update(path="/own guard.py"),
    lambda s: s["files"][0].update(guards=[]),
    lambda s: s["files"][0].update(guards=["file:own guard.more"]),
    lambda s: s["files"][0]["guards"].append("file:own guard.more")])
def test_a_seal_with_one_part_wrong_does_not_hold(vm, change):
    reseal(vm, change)
    assert vm.why()


@pytest.mark.parametrize("text", ["", "{", "null", "[]", "{}",
                                  pytest.param("[" * 100_000, id="nested-too-deep"),
                                  "\udcff"])
def test_a_seal_that_does_not_read_or_is_gone_does_not_hold(vm, text):
    path = claude_cloud.seal_path(vm.env)
    path.write_bytes(text.encode("utf-8", "surrogateescape"))
    assert vm.why().startswith("the seal doesn't read")
    path.unlink()
    assert vm.why() == "there is no seal"
    path.mkdir()
    assert vm.why().startswith("the seal doesn't read")


def test_a_seal_cut_short_anywhere_does_not_hold(vm):
    path = claude_cloud.seal_path(vm.env)
    whole = path.read_text()
    for size in range(0, len(whole), 37):
        with pytest.raises(ValueError):
            Expectations.parse(whole[:size])
    assert Expectations.parse(whole).to_text() == whole


def test_a_seal_that_names_only_guards_that_judge_no_call_does_not_hold(vm):
    reseal(vm, lambda s: s.update(files=[], guards=[
        r for r in s["guards"] if r["id"] == "turns.question-mode"]))
    assert vm.why() == "no guard the script names judges a call before it runs here"


def test_a_guard_on_beyond_the_expected_ones_keeps_the_seal(vm):
    from moxi_turns import run_limit, tool_list

    edit(turns_config(vm), "run = [", 'run = ["turns.no-nested-agents", ')
    assert vm.why() == ""
    assert vm.why({**vm.env, tool_list.TOOLS_ENV: tool_list.stamp(["read"], None),
                   run_limit.RUN_LIMIT_ENV: run_limit.run_limit_stamp(5, 1)}) == ""


def test_a_fresh_home_has_no_seal(vm, machine):
    other = Home(machine.root.parent / "fresh")
    other.config(turns_config(vm).read_text())
    assert other.why() == "there is no seal"


def test_the_named_settings_are_read_beside_the_guards_alone():
    """A guard file's own `SETTING_KEYS` is not read, and turns' own names each guard."""
    found = guards.Found("file:x.y", guards.GUARDS[0], "py", path="/x.py",
                         space=types.SimpleNamespace(SETTING_KEYS={"removal": ()}))
    assert guards.setting_keys(found) is None
    assert guards.SETTING_KEYS.keys() == {
        g.name for g in guards.GUARDS}

"""Settings a module keeps for the operator: `moxi config set` (`--add` and `--remove`
included), `unset` and `answer` of a key a module's `CONFIG_FENCE` names, or of a table's row
its hook's `person_only` names, go through at once for the person and the marked Settings
page, and are asked of the operator through the launcher's shared approval for anyone
else, then written once with `--request` (`moxi._operator_change`). A stand-in takes the
launcher's place."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest
from conftest import WINDOWS
from moxi_dev.testing import PROC_WAIT_S

from moxi import _operator_change, cli, config, modules

#: The core's own way to the launcher, before the stand-in takes its place.
REAL_LOAD = _operator_change.modules_load

SCHEMA = """
[block]
type = "bool"
default = false
doc = "Refuse every send while true."
read = "use"

[name]
type = "string"
default = "demo"
doc = "A program to start."
read = "use"

[other]
type = "string"
default = ""
doc = "Kept for nobody."
read = "use"

[local.retain_days]
type = "int"
default = 30
doc = "How many days."
read = "use"

[programs]
type = "list"
items = "str"
default = []
doc = "Programs to start."
read = "use"
"""

#: The fence: `name`, `programs`, `block` and `local.retain_days` are the operator's; a
#: `name` of `boom` makes the fence raise.
FENCE = '''
def fence(now, after):
    if after["name"] == "boom":
        raise RuntimeError("the fence broke")
    for key in ("name", "programs", "block", "local.retain_days"):
        if now[key] != after[key]:
            return f"Changing `{key}`, which starts programs on a schedule,"
    return None
'''

#: The module's own check: a name of `refused` is refused.
CHECK = '''
from moxi.config import ConfigError


def check(text):
    if "refused" in text:
        raise ConfigError(None, "name", "is refused by demo's check", "pick another")
'''

#: A table hook keeping `rows.backup` for the operator: rows as one JSON object in the file
#: `DEMO_ROWS_FILE` names, with `preview`, `person_only` and a `change` that takes `base`.
HOOK = '''
import hashlib
import json
from pathlib import Path

from moxi.config import ConfigChanged, ConfigError


def _stamp(path):
    return hashlib.sha256(path.read_bytes() if path.exists() else b"").hexdigest()


class _Rows:
    title = "Demo rows"
    line = "Rows."
    applies = "At once."

    def file(self, env):
        return Path(env["DEMO_ROWS_FILE"])

    def _read(self, env):
        path = self.file(env)
        return json.loads(path.read_text()) if path.exists() else {}

    def keys(self, env):
        return [{"name": name, "doc": "A row.", "value": value, "source": "file"}
                for name, value in self._read(env).items()]

    def preview(self, row, op, value, env):
        if value == "bad":
            raise ConfigError(self.file(env), row, f"cannot be {value!r}", "give another")
        if value == "invalid":
            raise ValueError("the rows file is not valid")
        if value == "locked":
            from moxi.files import LockTimeout

            raise LockTimeout(Path(str(self.file(env)) + ".lock"), 4242)
        if value == "crash":
            raise RuntimeError("the preview broke")
        data = self._read(env)
        return (data.get(row), None if op == "unset" else value, row in data,
                op != "unset", _stamp(self.file(env)))

    def person_only(self, row, before, after):
        if row == "backup" and before != after:
            return "Changing `rows.backup`, which starts programs on a schedule,"
        return None

    def change(self, row, op, value, *, by, env, base=None):
        path = self.file(env)
        if base is not None and _stamp(path) != base:
            raise ConfigChanged(path, row, "has changed since it was read", "read it again")
        data = self._read(env)
        if op == "unset":
            if row not in data:
                return False, []
            del data[row]
        else:
            data[row] = value
        path.write_text(json.dumps(data))
        return True, []


TABLE = _Rows()


class _NoPreview(_Rows):
    preview = None


class _NoBase(_Rows):
    def change(self, row, op, value, *, by, env):
        return super().change(row, op, value, by=by, env=env)


class _Plain(_Rows):
    person_only = None
    preview = None


class _FileRaises(_Rows):
    def file(self, env):
        how = env.get("DEMO_FILE_RAISES")
        if how == "bad":
            raise ConfigError(None, "backup", "has no file to name", "set DEMO_ROWS_FILE")
        if how == "invalid":
            raise ValueError("the rows file is not valid")
        if how == "locked":
            from moxi.files import LockTimeout

            raise LockTimeout(Path(env["DEMO_ROWS_FILE"] + ".lock"), 4242)
        if how == "crash":
            raise RuntimeError("the file broke")
        return super().file(env)


class _KeysAlone(_FileRaises):
    def keys(self, env):
        return [{"name": "backup", "doc": "A row.", "value": "tar", "source": "file"}]


NO_PREVIEW = _NoPreview()
NO_BASE = _NoBase()
PLAIN = _Plain()
FILE_RAISES = _FileRaises()
KEYS_ALONE = _KeysAlone()
'''


class Launcher:
    """The launcher's shared approval, as the core calls it: requests by id, each with its
    module, digest and state; `answer` stands in for the operator."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.asked: list[tuple] = []
        self.limit = 14000
        self.door = True
        self.replies = True
        self.typed = SimpleNamespace(found=False, window=False)
        self.on_use = lambda: None

    def words_limit(self):
        return self.limit

    def typed_yes(self):
        return self.typed

    def ask_approval(self, module, words, digest, command):
        self.asked.append((module, words, digest, list(command)))
        rid = f"R{len(self.rows) + 1}"
        self.rows[rid] = {"module": module, "digest": digest,
                          "state": "asked" if self.door else "untold"}
        if not self.door:
            return SimpleNamespace(id=rid, outcome="no-door", replies=False,
                                   lines=("no-door: nobody is linked to ask", "link one"))
        return SimpleNamespace(id=rid, outcome="asked", replies=self.replies,
                               lines=(f"request {rid}: sent to the operator's chat",))

    def answer(self, rid, state="allowed"):
        self.rows[rid]["state"] = state

    def use_approval(self, module, rid, digest):
        row = self.rows.get(rid)
        if row is None or row["module"] != module:
            return SimpleNamespace(outcome="refused", stopped="unknown")
        if row["state"] != "allowed":
            return SimpleNamespace(outcome="refused", stopped=row["state"])
        if row["digest"] != digest:
            return SimpleNamespace(outcome="refused", stopped="other-digest")
        row["state"] = "used"
        self.on_use()
        return SimpleNamespace(outcome="used")

    def free_approval(self, module, rid):
        row = self.rows.get(rid)
        if row is None or row["module"] != module or row["state"] != "used":
            return SimpleNamespace(outcome="refused", stopped="unused")
        row["state"] = "allowed"
        return SimpleNamespace(outcome="freed")


@pytest.fixture
def demo(site, tmp_path, monkeypatch):
    """Module `demo` with the fence, the check and the table `rows`, its config and rows
    in the test's tmp, the launcher's stand-in, and fake reads under the person test and
    the page's mark, which start as an agent's run: `harness`, `terminal`, `first` (the
    first Moxi program above the run) and `env` (the start environment). `loads` counts
    each time the core loaded the launcher."""
    from moxi import _mark, terminal
    from moxi.terminal import _person, _walk

    site.write("moxi_demo/settings.toml", SCHEMA)
    site.write("moxi_demo/fence.py", FENCE)
    site.write("moxi_demo/check.py", CHECK)
    site.write("moxi_demo/rows.py", HOOK)
    site.module("demo", SETTINGS="'settings.toml'", CONFIG_FENCE="'moxi_demo.fence:fence'",
                CONFIG_CHECK="'moxi_demo.check:check'",
                QUESTIONS="{'block': 'Block sends'}",
                CONFIG_TABLES="{'rows': 'moxi_demo.rows:TABLE'}")
    modules.reset()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MOXI_DEMO_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "core"))
    rows = tmp_path / "rows.json"
    monkeypatch.setenv("DEMO_ROWS_FILE", str(rows))
    state = {"terminal": True, "harness": "claude", "first": None, "env": {}, "loads": 0}
    monkeypatch.setattr(_person, "_stream_terminal", lambda *a, **k: state["terminal"])
    monkeypatch.setattr(terminal, "agent", lambda *a, **k: state["harness"])
    monkeypatch.setattr(_walk, "agent", lambda *a, **k: state["harness"])
    monkeypatch.setattr(_walk, "walk", lambda *a, **k: None)
    monkeypatch.setattr(_walk, "first_module", lambda *a, **k: state["first"])
    monkeypatch.setattr(_mark, "start_env", state["env"])
    monkeypatch.setattr(config, "apply_units", lambda *a, **k: [])
    launcher = Launcher()

    def loaded():
        state["loads"] += 1
        return SimpleNamespace(state="present", api=launcher, reason=None)

    monkeypatch.setattr(_operator_change, "modules_load", loaded)
    return SimpleNamespace(state=state, launcher=launcher, rows=rows,
                           path=tmp_path / "config" / "demo" / "config.toml")


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def snapshot(d) -> tuple:
    """The bytes of the config file and the rows' file, None where missing."""
    return tuple(p.read_bytes() if p.exists() else None for p in (d.path, d.rows))


def as_person(d):
    d.state["harness"] = None


def seed(d, capsys, *argv):
    """Make a change as the person, then hand the run back to the agent."""
    harness = d.state["harness"]
    as_person(d)
    assert run(capsys, "config", *argv)[0] == 0
    d.state["harness"] = harness


def shown(*words: str) -> str:
    return _operator_change.shown(list(words))


#: Each way of writing that is judged: the command, and the key's words.
WAYS = {
    "set": (("set", "demo", "name", "x"), "name"),
    "unset": (("unset", "demo", "name"), "name"),
    "add": (("set", "demo", "programs", "--add", "x"), "programs"),
    "remove": (("set", "demo", "programs", "--remove", "y"), "programs"),
    "answer": (("answer", "demo", "block", "on"), "block"),
    "row-set": (("set", "demo", "rows.backup", "tar"), "rows.backup"),
    "row-unset": (("unset", "demo", "rows.backup"), "rows.backup"),
}


def shown_of(argv: tuple) -> list[str]:
    """The command a request holds for `argv`: an item as `--add=VALUE`."""
    words = ["moxi", "config", *argv]
    if "--add" in words or "--remove" in words:
        at = max(words.index(f) for f in ("--add", "--remove") if f in words)
        words[at:at + 2] = [f"{words[at]}={words[at + 1]}"]
    return words


def prime(d, capsys):
    """Give each judged way something to change: a name, a list item and a row."""
    seed(d, capsys, "set", "demo", "name", "first")
    seed(d, capsys, "set", "demo", "programs", "--add", "y")
    seed(d, capsys, "set", "demo", "rows.backup", "old")


# -- an agent is asked, and nothing is written -----------------------------------------------

@pytest.mark.parametrize("way", WAYS)
def test_each_judged_way_by_an_agent_is_asked_and_writes_nothing(demo, capsys, way):
    argv, key = WAYS[way]
    prime(demo, capsys)
    before = snapshot(demo)
    code, out, err = run(capsys, "config", *argv)
    assert code == 75, err
    assert snapshot(demo) == before
    command = shown_of(argv)
    (module, words, digest, asked), = demo.launcher.asked
    assert (module, asked) == ("moxi", command)
    assert words.startswith(f"Changing `{key}`, which starts programs on a schedule.\n")
    assert "\nbefore: " in words and "\nafter: " in words
    assert digest.startswith("moxi-config:")
    verb = argv[0]
    assert err == (
        f"moxi: config {verb} demo {argv[2]}: Changing `{key}`, which starts programs on "
        "a schedule, needs the operator's approval. Nothing has changed. request R1: sent "
        "to the operator's chat\n"
        "They can answer there with a plain yes.\n"
        f"Or they run it at their own terminal: {shown(*command)}\n"
        f"After a yes, run: {shown(*command, '--request', 'R1')}\n")


def test_the_words_hold_both_whole_values_and_whether_each_was_set(demo, capsys):
    run(capsys, "config", "set", "demo", "name", "a b")
    words = demo.launcher.asked[0][1]
    assert words == ("Changing `name`, which starts programs on a schedule.\n"
                     "setting: demo name\nbefore: not set (the default)\nafter: \"a b\"")


def test_json_answers_the_ask_with_its_command_and_the_same_exit(demo, capsys):
    code, out, _ = run(capsys, "config", "set", "demo", "name", "x", "--json")
    answer = json.loads(out)
    assert code == 75 and answer["changed"] is False and answer["units"] == []
    assert answer["fix"] == shown("moxi", "config", "set", "demo", "name", "x",
                                  "--request", "R1")
    assert "needs the operator's approval" in answer["problem"]
    assert not demo.path.exists()


def test_a_run_with_no_terminal_is_asked(demo, capsys):
    demo.state.update(harness=None, terminal=False)
    assert run(capsys, "config", "set", "demo", "name", "x")[0] == 75
    assert not demo.path.exists() and len(demo.launcher.asked) == 1


def test_the_lines_go_by_the_launchers_reads(demo, capsys):
    demo.launcher.replies = False
    demo.launcher.typed = SimpleNamespace(found=True, window=True)
    _, _, err = run(capsys, "config", "set", "demo", "name", "x")
    assert "plain yes" not in err
    assert ("They can say yes to you here. Then run: moxi launcher answer R1 yes "
            '--said "THEIR WORDS"') in err
    demo.launcher.typed = SimpleNamespace(found=True, window=False)
    _, _, err = run(capsys, "config", "set", "demo", "name", "y")
    assert "say yes to you here" not in err


# -- the person and the page -------------------------------------------------------------

@pytest.mark.parametrize("way", WAYS)
def test_the_person_changes_each_way_at_once_and_loads_no_launcher(demo, capsys, way):
    argv, _ = WAYS[way]
    prime(demo, capsys)
    as_person(demo)
    before = snapshot(demo)
    assert run(capsys, "config", *argv)[0] == 0
    assert snapshot(demo) != before
    assert demo.state["loads"] == 0 and not demo.launcher.asked


def test_the_marked_page_writes_and_the_unmarked_page_is_refused_unasked(demo, capsys):
    from moxi.units import _turn_on

    demo.state.update(harness=None, terminal=False, first="ui")
    code, _, err = run(capsys, "config", "set", "demo", "name", "x", "--by", "ui")
    assert code == 3 and not demo.path.exists()
    assert "the Settings page was signed in from a run that isn't the operator's own" in err
    assert shown("moxi", "config", "set", "demo", "name", "x", "--by=ui") in err
    assert demo.state["loads"] == 0
    demo.state["env"][_turn_on.UI_PERSON_ENV] = "1"
    assert run(capsys, "config", "set", "demo", "name", "x", "--by", "ui")[0] == 0
    assert 'name = "x"' in demo.path.read_text()


# -- what isn't judged -------------------------------------------------------------------

def test_a_change_no_fence_names_loads_no_launcher(demo, capsys, monkeypatch):
    named = []
    load = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **k: (named.append(name),
                                                            load(name, **k))[1])
    assert run(capsys, "config", "set", "demo", "other", "x")[0] == 0
    assert run(capsys, "config", "unset", "demo", "other")[0] == 0
    assert run(capsys, "config", "set", "demo", "rows.mode", "a")[0] == 0
    assert "launcher" not in named and demo.state["loads"] == 0


def test_code_and_init_are_not_judged(demo, capsys):
    config.set_value("demo", "name", "x", by="test")
    assert 'name = "x"' in demo.path.read_text()
    demo.path.unlink()
    assert run(capsys, "config", "demo", "init")[0] == 0
    assert not demo.launcher.asked


def test_request_with_a_change_no_fence_names_is_a_mistake(demo, capsys):
    code, _, err = run(capsys, "config", "set", "demo", "other", "x", "--request", "R9")
    assert code == 2 and "takes no request" in err and not demo.path.exists()


def test_a_value_the_schema_refuses_is_the_changes_refusal(demo, capsys):
    code, _, err = run(capsys, "config", "set", "demo", "local.retain_days", "many")
    assert code == 2 and "local.retain_days" in err
    assert not demo.path.exists() and demo.state["loads"] == 0


def test_a_tables_row_without_the_new_function_passes_as_before(demo, site, capsys):
    site.module("demo", SETTINGS="'settings.toml'", CONFIG_FENCE="'moxi_demo.fence:fence'",
                CONFIG_TABLES="{'rows': 'moxi_demo.rows:PLAIN'}")
    modules.reset()
    assert run(capsys, "config", "set", "demo", "rows.backup", "tar")[0] == 0
    assert json.loads(demo.rows.read_text()) == {"backup": "tar"}
    assert demo.state["loads"] == 0


def test_a_row_the_hook_keeps_for_nobody_passes(demo, capsys):
    assert run(capsys, "config", "set", "demo", "rows.mode", "a")[0] == 0
    assert json.loads(demo.rows.read_text()) == {"mode": "a"}


# -- a yes, used once ---------------------------------------------------------------------

@pytest.mark.parametrize("way", WAYS)
def test_a_yes_makes_that_change_once(demo, capsys, way):
    argv, _ = WAYS[way]
    prime(demo, capsys)
    assert run(capsys, "config", *argv)[0] == 75
    before = snapshot(demo)
    demo.launcher.answer("R1")
    code, out, err = run(capsys, "config", *argv, "--request", "R1")
    assert code == 0, err
    after = snapshot(demo)
    assert after != before
    # Done once, the same command again changes nothing the fence names (or, for an
    # item removed, nothing at all): a mistake, and nothing is written.
    code, _, err = run(capsys, "config", *argv, "--request", "R1")
    assert code == 2 and snapshot(demo) == after


def test_a_used_yes_does_not_cover_it_again(demo, capsys):
    run(capsys, "config", "set", "demo", "name", "x")
    demo.launcher.answer("R1")
    assert run(capsys, "config", "set", "demo", "name", "x", "--request", "R1")[0] == 0
    seed(demo, capsys, "set", "demo", "name", "back")
    before = snapshot(demo)
    code, _, err = run(capsys, "config", "set", "demo", "name", "x", "--request", "R1")
    assert code == 3 and snapshot(demo) == before
    assert "doesn't cover this change" in err


@pytest.mark.parametrize("change, said", [
    (("set", "demo", "name", "y"), "it was for another change"),
    (("set", "demo", "programs", "--add", "x"), "it was for another change"),
], ids=["another-value", "another-key"])
def test_a_yes_covers_no_other_change(demo, capsys, change, said):
    run(capsys, "config", "set", "demo", "name", "x")
    demo.launcher.answer("R1")
    before = snapshot(demo)
    code, _, err = run(capsys, "config", *change, "--request", "R1")
    assert code == 3 and said in err and snapshot(demo) == before
    assert demo.launcher.rows["R1"]["state"] == "allowed"


def test_a_yes_covers_nothing_once_the_value_before_has_moved(demo, capsys):
    run(capsys, "config", "set", "demo", "name", "x")
    demo.launcher.answer("R1")
    seed(demo, capsys, "set", "demo", "name", "moved")
    before = snapshot(demo)
    code, _, err = run(capsys, "config", "set", "demo", "name", "x", "--request", "R1")
    assert code == 3 and "the value before it has moved" in err
    assert snapshot(demo) == before


def test_a_file_changed_between_the_look_and_the_write_is_refused_and_freed(demo, capsys):
    run(capsys, "config", "set", "demo", "name", "x")
    demo.launcher.answer("R1")
    moved = 'other = "moved"\n'

    def elsewhere():
        demo.path.parent.mkdir(parents=True, exist_ok=True)
        demo.path.write_text(moved)

    demo.launcher.on_use = elsewhere
    code, _, err = run(capsys, "config", "set", "demo", "name", "x", "--request", "R1")
    assert code == 75 and "has changed since it was read" in err
    assert demo.path.read_text() == moved
    assert "request R1 is unused again" in err
    assert demo.launcher.rows["R1"]["state"] == "allowed"


def test_a_tables_file_changed_between_the_look_and_the_write_is_refused(demo, capsys):
    run(capsys, "config", "set", "demo", "rows.backup", "tar")
    demo.launcher.answer("R1")
    moved = json.dumps({"mode": "b"})
    demo.launcher.on_use = lambda: demo.rows.write_text(moved)
    code, _, err = run(capsys, "config", "set", "demo", "rows.backup", "tar",
                       "--request", "R1")
    assert code == 75 and demo.rows.read_text() == moved
    assert demo.launcher.rows["R1"]["state"] == "allowed"


def test_another_modules_request_covers_nothing(demo, capsys):
    demo.launcher.rows["R7"] = {"module": "services", "digest": "x", "state": "allowed"}
    code, _, err = run(capsys, "config", "set", "demo", "name", "x", "--request", "R7")
    assert code == 3 and "it is no request of moxi's" in err and not demo.path.exists()


@pytest.mark.parametrize("state, said", [
    ("refused", "the operator said no"),
    ("asked", "it waits for the operator's answer"),
    ("expired", "it is no longer in time"),
])
def test_a_no_no_answer_and_an_expired_request_write_nothing(demo, capsys, state, said):
    run(capsys, "config", "set", "demo", "name", "x")
    demo.launcher.answer("R1", state)
    code, _, err = run(capsys, "config", "set", "demo", "name", "x", "--request", "R1")
    assert code == 3 and said in err and not demo.path.exists()


def test_a_value_the_modules_check_refuses_gives_the_yes_back(demo, capsys):
    run(capsys, "config", "set", "demo", "name", "refused")
    demo.launcher.answer("R1")
    code, _, err = run(capsys, "config", "set", "demo", "name", "refused",
                       "--request", "R1")
    assert code == 2 and "is refused by demo's check" in err
    assert "request R1 is unused again" in err
    assert demo.launcher.rows["R1"]["state"] == "allowed" and not demo.path.exists()


def test_the_person_with_a_request_writes_without_using_it(demo, capsys):
    run(capsys, "config", "set", "demo", "name", "x")
    demo.launcher.answer("R1")
    as_person(demo)
    assert run(capsys, "config", "set", "demo", "name", "x", "--request", "R1")[0] == 0
    assert demo.launcher.rows["R1"]["state"] == "allowed"


# -- nothing asked, only refused ---------------------------------------------------------

def _not_asked(err: str, *command: str) -> None:
    assert "is for the operator, and nothing can ask them from here" in err
    assert err.rstrip().endswith(shown(*command))


def test_without_the_launcher_nothing_is_asked(demo, capsys, monkeypatch):
    monkeypatch.setattr(_operator_change, "modules_load", REAL_LOAD)
    code, _, err = run(capsys, "config", "set", "demo", "name", "x")
    assert code == 3 and "'launcher'" in err and not demo.path.exists()
    _not_asked(err, "moxi", "config", "set", "demo", "name", "x")


def test_a_launcher_too_old_asks_nothing(demo, site, capsys, monkeypatch):
    site.module("launcher", INTERFACES="frozenset({11})")
    modules.reset()
    monkeypatch.setattr(_operator_change, "modules_load", REAL_LOAD)
    code, _, err = run(capsys, "config", "set", "demo", "name", "x")
    assert code == 3 and "12" in err and not demo.path.exists()
    _not_asked(err, "moxi", "config", "set", "demo", "name", "x")


def test_no_door_says_why_and_exits_3(demo, capsys):
    demo.launcher.door = False
    code, _, err = run(capsys, "config", "set", "demo", "name", "x")
    assert code == 3 and "(nobody is linked to ask)" in err and not demo.path.exists()
    _not_asked(err, "moxi", "config", "set", "demo", "name", "x")


def test_words_longer_than_the_launcher_takes_ask_nothing(demo, capsys):
    demo.launcher.limit = 40
    code, _, err = run(capsys, "config", "set", "demo", "name", "x")
    assert code == 3 and "the launcher takes 40" in err
    assert not demo.launcher.asked and not demo.path.exists()


def test_a_value_beginning_with_a_dash_asks_nothing_but_an_item_may(demo, capsys):
    code, _, err = run(capsys, "config", "set", "demo", "name", "--", "-x")
    assert code == 3 and "the value begins with -" in err and not demo.launcher.asked
    assert run(capsys, "config", "set", "demo", "programs", "--add=-x")[0] == 75
    assert demo.launcher.asked[0][3][-1] == "--add=-x"


def test_a_fence_that_raises_refuses_anyone_but_the_person_and_asks_nothing(demo, capsys):
    code, _, err = run(capsys, "config", "set", "demo", "name", "boom")
    assert code == 3 and "the fence broke" in err and "nothing was asked" in err
    assert not demo.path.exists() and demo.state["loads"] == 0
    as_person(demo)
    assert run(capsys, "config", "set", "demo", "name", "boom")[0] == 0


@pytest.mark.parametrize("hook, lacks", [("NO_PREVIEW", "has no preview"),
                                         ("NO_BASE", "has no change that takes base")])
def test_a_table_hook_that_keeps_rows_without_preview_or_base_is_a_broken_fence(
        demo, site, capsys, hook, lacks):
    site.module("demo", SETTINGS="'settings.toml'", CONFIG_FENCE="'moxi_demo.fence:fence'",
                CONFIG_TABLES=f"{{'rows': 'moxi_demo.rows:{hook}'}}")
    modules.reset()
    code, _, err = run(capsys, "config", "set", "demo", "rows.backup", "tar")
    assert code == 3 and lacks in err and not demo.rows.exists()
    assert demo.state["loads"] == 0


@pytest.mark.parametrize(("value", "code", "said"), [
    ("locked", 75, "is locked by pid 4242"),
    ("crash", 3, "gave no preview (the preview broke)"),
])
def test_a_preview_that_raises_ends_as_a_refusal_not_a_traceback(demo, capsys, value,
                                                                 code, said):
    before = snapshot(demo)
    got, out, err = run(capsys, "config", "set", "demo", "rows.backup", value)
    assert got == code and said in err and "Traceback" not in out + err
    assert snapshot(demo) == before and demo.launcher.asked == []


@pytest.mark.parametrize(("value", "said"), [
    ("invalid", "cannot be written as TOML (the rows file is not valid)"),
    ("locked", "is locked by pid 4242"),
])
def test_judged_answers_a_previews_lock_or_bad_file_as_the_files_refusal(demo, value,
                                                                        said):
    with pytest.raises(config.ConfigError) as caught:
        config.judged("demo", "rows.backup", "set", value)
    assert said in str(caught.value) and not isinstance(caught.value, config.FenceBroken)


@pytest.fixture(params=["FILE_RAISES"])
def file_raises(demo, site, monkeypatch, request):
    """`demo` with the table `rows` kept by a hook whose `file` raises as
    `DEMO_FILE_RAISES` says: `FILE_RAISES`, whose rows are read through `file`, or, as the
    param, `KEYS_ALONE`, which lists its rows without it."""
    site.module("demo", SETTINGS="'settings.toml'", CONFIG_FENCE="'moxi_demo.fence:fence'",
                CONFIG_TABLES=f"{{'rows': 'moxi_demo.rows:{request.param}'}}")
    modules.reset()
    demo.raising = lambda how: monkeypatch.setenv("DEMO_FILE_RAISES", how)
    return demo


#: What `moxi config set demo rows.backup tar` says and exits when the hook's `file` raises
#: a ConfigError, a ValueError or a held lock, for the person and for an agent alike.
FILE_REFUSALS = [
    ("bad", 2, "key 'rows.backup': has no file to name"),
    ("invalid", 2, "cannot be written as TOML (the rows file is not valid)"),
    ("locked", 75, "is locked by pid 4242"),
]


@pytest.mark.parametrize(("person", "how", "code", "said"), [
    *((person, *refusal) for person in (False, True) for refusal in FILE_REFUSALS),
    # The agent's change stops at the fence; the person's goes on to the hook's crash.
    (False, "crash", 3, "can't name its file (the file broke)"),
])
def test_a_table_hooks_file_that_raises_ends_as_a_refusal_not_a_traceback(
        file_raises, capsys, person, how, code, said):
    if person:
        as_person(file_raises)
    before = snapshot(file_raises)
    file_raises.raising(how)
    got, out, err = run(capsys, "config", "set", "demo", "rows.backup", "tar")
    assert got == code and said in err and "Traceback" not in out + err
    assert snapshot(file_raises) == before and file_raises.launcher.asked == []


@pytest.mark.parametrize("how", [refusal[0] for refusal in FILE_REFUSALS])
def test_a_table_hooks_file_that_raises_refuses_the_change_itself(file_raises, how):
    file_raises.raising(how)
    code, said = next((code, said) for name, code, said in FILE_REFUSALS if name == how)
    with pytest.raises(config.ConfigError) as caught:
        config.change_table("demo", "rows.backup", "set", "tar", by="cli")
    assert caught.value.exit_code == code and said in str(caught.value)
    assert not isinstance(caught.value, config.FenceBroken)


@pytest.mark.parametrize("file_raises", ["FILE_RAISES", "KEYS_ALONE"], indirect=True)
@pytest.mark.parametrize(("how", "said"), [
    ("bad", "has no file to name"),
    ("invalid", "cannot be written as TOML (the rows file is not valid)"),
    ("locked", "is locked by pid 4242"),
])
def test_show_says_a_table_hooks_file_that_raises_as_the_tables_error(
        file_raises, capsys, how, said):
    file_raises.raising(how)
    code, out, err = run(capsys, "config", "demo")
    assert code == 1 and "Traceback" not in out + err
    assert f"# Demo rows: (no file)\n    error: {said}" in out
    code, out, err = run(capsys, "config", "demo", "show", "--json")
    assert code == 1 and "Traceback" not in out + err
    rows = json.loads(out)[-1]
    assert rows["name"] == "rows" and said in rows["table_error"]
    assert rows["table_file"] is None


@pytest.mark.parametrize(("how", "said", "broken"), [
    ("bad", "key 'rows.backup': has no file to name", False),
    ("crash", "can't name its file (the file broke)", True),
    ("invalid", "cannot be written as TOML (the rows file is not valid)", False),
    ("locked", "is locked by pid 4242", False),
])
def test_judged_answers_a_table_hooks_file_that_raises(file_raises, how, said, broken):
    file_raises.raising(how)
    with pytest.raises(config.ConfigError) as caught:
        config.judged("demo", "rows.backup", "set", "tar")
    assert said in str(caught.value)
    assert isinstance(caught.value, config.FenceBroken) is broken


def test_a_held_lock_lets_the_persons_change_go_on_to_the_change(demo, capsys):
    as_person(demo)
    code, _, err = run(capsys, "config", "set", "demo", "rows.backup", "locked")
    assert code == 0, err
    assert json.loads(demo.rows.read_text()) == {"backup": "locked"}


def test_judged_gives_the_file_stamp_the_change_takes_as_base(demo, capsys):
    seed(demo, capsys, "set", "demo", "name", "first")
    found = config.judged("demo", "name", "set", "x")
    assert found.base == hashlib.sha256(demo.path.read_bytes()).hexdigest()
    assert (found.before, found.after, found.was_set, found.is_set) == ("first", "x",
                                                                         True, True)
    assert config.judged("demo", "other", "set", "x").words is None
    row = config.judged("demo", "rows.backup", "set", "tar")
    assert row.table and row.words.startswith("Changing `rows.backup`")


# -- the command, quoted for the shell ----------------------------------------------------

def test_shown_quotes_for_sh():
    argv = ["moxi", "config", "set", "demo", "name", "it's \"q\" $HOME"]
    assert _operator_change.shown(argv, windows=False) == (
        "moxi config set demo name 'it'\"'\"'s \"q\" $HOME'")


def test_shown_quotes_for_powershell_7_and_5_1_where_a_word_holds_a_double_quote():
    plain = ["moxi", "config", "set", "demo", "name", "it's $HOME", "--add=a b"]
    assert _operator_change.shown(plain, windows=True) == (
        "moxi config set demo name 'it''s $HOME' '--add=a b'")
    quoted = ["moxi", "config", "set", "demo", "name", 'say "hi" \\']
    assert _operator_change.shown_lines(quoted, windows=True) == [
        "in PowerShell 7: moxi config set demo name 'say \"hi\" \\'",
        "in Windows PowerShell 5.1: moxi config set demo name '\"say \"\"hi\"\" \\\\\"'"]


@pytest.mark.parametrize(("word", "seven", "legacy"), [
    ('"b c"', "'\"b c\"'", "'\"\"\"b c\"\"\"'"),
    ('x"y z', "'x\"y z'", "'\"x\"\"y z\"'"),
    ('x"y\tz', "'x\"y\tz'", "'\"x\"\"y\tz\"'"),
    ('x\\"y z', "'x\\\"y z'", "'\"x\\\\\"\"y z\"'"),
    ('a\\\\" b\\', "'a\\\\\" b\\'", "'\"a\\\\\\\\\"\" b\\\\\"'"),
    ('"', "'\"'", "'\"\"\"\"'"),
    ("it's \"q\"", "'it''s \"q\"'", "'\"it''s \"\"q\"\"\"'"),
    # No double quote, and 5.1 changes it all the same.
    ("a b\\", "'a b\\'", "'\"a b\\\\\"'"),
    ("", "''", "'\"\"'"),
])
def test_shown_for_powershell_5_1_holds_a_word_together(word, seven, legacy):
    assert _operator_change.shown_lines(["moxi", "demo", word], windows=True) == [
        f"in PowerShell 7: moxi demo {seven}",
        f"in Windows PowerShell 5.1: moxi demo {legacy}"]


#: Words a PowerShell line has to pass on whole.
WORDS = ['"b c"', 'x"y z', 'x"y\tz', 'x\\"y z', 'a "b c" d "e f"', '"', '" ', ' "', '"a" "b"',
         '\\"', 'a\\\\" b\\', 'say "hi" \\', '{"a": {"b c": [1, "d e"]}}', "it's \"q r\"",
         "$HOME `\"b c\"`; x", "a b\\", "", "caf\u00e9\u2019s \"b c\"", "plain", "two words"]


@pytest.mark.skipif(not WINDOWS, reason="PowerShell's own passing of words on Windows")
@pytest.mark.parametrize(("program", "name"), [
    ("powershell", "in Windows PowerShell 5.1: "), ("pwsh", "in PowerShell 7: ")])
def test_a_shown_line_passes_each_word_whole(tmp_path, program, name):
    shell = shutil.which(program)
    if shell is None:
        pytest.skip(f"no {program} on PATH")
    echo = tmp_path / "echo.py"
    echo.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    lines = []
    for word in WORDS:
        argv = [sys.executable, "-I", str(echo), word, f"--add={word}", 'the "end"']
        line, = (line for line in _operator_change.shown_lines(argv, windows=True)
                 if line.startswith(name))
        lines.append(line.removeprefix(name))
    script = tmp_path / "lines.ps1"
    script.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    done = subprocess.run([shell, "-NoLogo", "-NoProfile", "-NonInteractive",
                           "-ExecutionPolicy", "Bypass", "-File", str(script)],
                          capture_output=True, text=True, encoding="utf-8",
                          timeout=PROC_WAIT_S, cwd=tmp_path, check=False)
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert [json.loads(line) for line in done.stdout.splitlines()] == [
        [word, f"--add={word}", 'the "end"'] for word in WORDS]


def test_a_refusal_shows_the_command_whole(demo, capsys):
    path = demo.path
    demo.launcher.door = False
    code, _, err = run(capsys, "config", "set", "demo", "name", "a 'b'", "--by", "me")
    assert code == 3 and not path.exists()
    assert err.rstrip().endswith(shown("moxi", "config", "set", "demo", "name", "a 'b'",
                                       "--by=me"))

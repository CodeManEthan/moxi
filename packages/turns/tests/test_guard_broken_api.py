"""A module's guard whose switch is on while the module's `API` doesn't import: the switch
is read from the announcement alone, so the guard stays on, and the guard judges, or breaks
by its own `on_error` when its judge doesn't load, on every harness turns guards. An absent
module, a broken announcement and a module with no settings read off as before, and
`moxi doctor` still names the module whose `API` is broken.

The module is `fakeguard`, a distribution `moxi-fakeguard` written into a site of the
test's own that is put first on `sys.path`."""

from __future__ import annotations

import importlib
import logging
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi.paths import Layout

from moxi_turns import guards
from moxi_turns.guards import HARNESSES, Guard, ToolCall
from moxi_turns.guards.run import GuardRunner, break_line

MODULE = "fakeguard"
PACKAGE = "moxi_fakeguard"
SWITCH = "guard.enabled"
#: The one tool each harness's shell call goes by, as the guard names it.
TOOL = {"acp": "execute", "antigravity": "run_command", "claude": "Bash", "codex": "Bash",
        "copilot": "Bash", "grok": "run_terminal_command", "muse": "bash",
        "opencode": "bash", "pi": "bash"}

SETTINGS = """\
    [guard.enabled]
    type = "bool"
    default = false
    doc = "Run the fake guard."
    read = "use"
    """

JUDGES = """\
    from moxi_turns.guards import Deny


    def judge(call):
        return Deny("the fake guard refuses danger") if "danger" in call.input["command"] \\
            else None
    """


def announcement(**names: str) -> str:
    fields = {"INTERFACES": "frozenset({1})", "API": f"'{PACKAGE}.api'", "CLI": "None",
              "SUMMARY": "'A module made for a test.'", "OPTIONAL": "{}", "GATED": "{}",
              "INTERNAL_ENV": "{}", "SETTINGS": "'settings.toml'", "SETUP": "None",
              "SEGMENT": "None", **names}
    return "".join(f"{k} = {v}\n" for k, v in fields.items())


class Site:
    """The fake module's distribution and package, in a directory first on `sys.path`."""

    def __init__(self, root: Path, monkeypatch):
        self.root = root
        root.mkdir()
        info = root / "moxi_fakeguard-0.1.0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi-fakeguard\n"
                                       "Version: 0.1.0\n")
        (info / "entry_points.txt").write_text(
            f"[moxi.modules]\n{MODULE} = {PACKAGE}.module\n")
        self.write("__init__.py", "")
        self.write("module.py", announcement())
        self.write("settings.toml", SETTINGS)
        self.write("api.py", "raise ImportError('the API is broken on purpose')\n")
        self.write("judges.py", JUDGES)
        monkeypatch.syspath_prepend(str(root))
        self.forget()

    def write(self, name: str, text: str) -> None:
        (self.root / PACKAGE / name).parent.mkdir(exist_ok=True)
        (self.root / PACKAGE / name).write_text(textwrap.dedent(text))
        self.forget()

    def forget(self) -> None:
        """Drop what this process read of the module, so the next read sees the files."""
        for name in [m for m in sys.modules if m == PACKAGE or m.startswith(PACKAGE + ".")]:
            del sys.modules[name]
        importlib.invalidate_caches()
        modules.reset()


@pytest.fixture
def site(tmp_path, monkeypatch):
    found = Site(tmp_path / "site", monkeypatch)
    yield found
    found.forget()


def switched_on() -> None:
    path = Layout(MODULE).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[guard]\nenabled = true\n")


class Entry:
    """The fake module's entry of turns' guard group, holding `rows`."""

    name = MODULE

    def __init__(self, rows):
        self.rows = rows

    def load(self):
        return SimpleNamespace(GUARDS=tuple(self.rows))


def guard(name: str, harness: str, command: str, judge: str, on_error: str) -> Guard:
    return Guard(name=name, calls={harness: (TOOL[harness],)},
                 match={"command": command}, judge=judge, on_error=on_error, switch=SWITCH)


def runner_for(harness: str) -> GuardRunner:
    """turns' runner for `harness` over the fake module's three guards, read with the
    switch as turns reads it: one whose judge loads, and two whose judge's module is
    missing, one failing closed and one open."""
    rows = [guard("judged", harness, "danger|safe", f"{PACKAGE}.judges:judge", "deny"),
            guard("shut", harness, "doomed", f"{PACKAGE}.missing:judge", "deny"),
            guard("open", harness, "loose", f"{PACKAGE}.missing:judge", "allow")]
    loaded = guards.load(on=[], entries=[Entry(rows)])
    assert loaded.problems == ()
    assert [(o.id, o.by) for o in loaded.on] == [
        (f"{MODULE}.{name}", ("switch",)) for name in ("judged", "shut", "open")]
    return GuardRunner(harness, env={}, settings=lambda: ([], 1000),
                       load=lambda on: loaded, record=lambda *a: None,
                       clear=lambda key: None)


def ask(runner: GuardRunner, harness: str, command: str, *, tool: str | None = None):
    """The answer to a shell call of `command`, asked of the guards whose matchers select
    it, as a harness's hook asks; None when none does."""
    from moxi_turns.guards.run import decide

    runner.reload()
    given = {"command": command}
    found = decide(runner.entries, tool or TOOL[harness], None, given)
    if not found.ask:
        return None
    call = ToolCall(harness, "s-1", None, tool or TOOL[harness], "t-1", given, "/work")
    return runner.ask(call, found.ask)


# -- the switch ----------------------------------------------------------------------------

@pytest.mark.parametrize("api", ["raises", "sound"])
def test_a_guards_switch_is_read_without_importing_the_modules_api(site, api):
    if api == "sound":
        site.write("api.py", "")
    switched_on()
    assert guards.read_switch(MODULE, SWITCH) == (True, None)
    assert f"{PACKAGE}.api" not in sys.modules
    # Its config file, when the switch is off, reads off with no problem.
    Layout(MODULE).config_file().write_text("[guard]\nenabled = false\n")
    assert guards.read_switch(MODULE, SWITCH) == (False, None)


@pytest.mark.parametrize("case, problem", [
    ("absent", "its settings do not read: module nosuchmodule is absent"),
    ("broken announcement", "its settings do not read: module fakeguard is broken"),
    ("no settings", "switch guard.enabled names no setting: the module declares no SETTINGS"),
])
def test_an_absent_module_a_broken_announcement_and_no_settings_read_off(site, case,
                                                                         problem):
    site.write("api.py", "")
    switched_on()
    module = MODULE
    if case == "absent":
        module = "nosuchmodule"
    elif case == "broken announcement":
        site.write("module.py", "raise RuntimeError('the announcement is broken')\n")
    else:
        site.write("module.py", announcement(SETTINGS="None"))
    value, why = guards.read_switch(module, SWITCH)
    assert value is False and why.startswith(problem), why


# -- the guards on every harness -----------------------------------------------------------

@pytest.mark.parametrize("harness", HARNESSES)
def test_a_guard_whose_judge_loads_judges_as_always(site, harness):
    switched_on()
    runner = runner_for(harness)
    try:
        got = ask(runner, harness, "danger now")
        assert got.deny == "the fake guard refuses danger" and got.breaks == ()
        got = ask(runner, harness, "safe now")
        assert got.deny is None and got.breaks == () and got.broken == ()
    finally:
        runner.close()
    assert f"{PACKAGE}.api" not in sys.modules


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_guard_that_fails_closed_refuses_only_its_own_calls_and_says_how_to_go_on(
        site, harness):
    switched_on()
    runner = runner_for(harness)
    try:
        got = ask(runner, harness, "doomed now")
        assert got.deny is not None and [(b.id, b.denied) for b in got.breaks] == [
            (f"{MODULE}.shut", True)]
        for words in (f"guard {MODULE}.shut", "its module did not load",
                      f"No module named '{PACKAGE}.missing'", "Its judge could not load",
                      f"repair or reinstall module {MODULE}",
                      f"turn the guard off: moxi config set {MODULE} {SWITCH} false"):
            assert words in got.deny, (words, got.deny)
        # A call its matcher doesn't select, by its tool or its text, is never refused.
        assert ask(runner, harness, "ls -la") is None
        assert ask(runner, harness, "doomed now", tool="NotTheShell") is None
        got = ask(runner, harness, "safe now")
        assert got.deny is None and got.breaks == ()
    finally:
        runner.close()


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_guard_that_fails_open_lets_the_call_run_and_the_log_says_unchecked(
        site, harness, caplog):
    switched_on()
    runner = runner_for(harness)
    try:
        with caplog.at_level(logging.WARNING):
            got = ask(runner, harness, "loose now")
        assert got.deny is None
        (broke,) = got.breaks
        assert (broke.id, broke.denied) == (f"{MODULE}.open", False)
        assert got.broken == (break_line(f"{MODULE}.open", broke.why),)
        assert "its module did not load" in broke.why
        assert any(f"{MODULE}.open could not check" in r.getMessage()
                   and r.getMessage().endswith("it ran unchecked") for r in caplog.records)
    finally:
        runner.close()


# -- where a person looks ------------------------------------------------------------------

def test_moxi_doctor_still_names_the_module_whose_api_is_broken(site, capsys):
    from moxi import cli

    switched_on()
    cli.main(["doctor", MODULE])
    out = capsys.readouterr().out
    assert any(line.split()[:3] == ["fail", MODULE, "module"]
               and f"importing its API module {PACKAGE}.api failed" in line
               for line in out.splitlines()), out

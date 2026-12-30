"""The list of what an install chose (`moxi.choices`, `moxi modules --choices`), and the
one way a setup asks."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys

import pytest

from moxi import (_choice_list, _questions, _settle, catalogue, choices, cli, config, install,
                  modules, uninstall)
from moxi.choices import OFF, ON, Choice
from moxi.units import _state

YES = {"guards.removal"}
#: Each module's switches: key, label, and the line said of it while it is on.
SWITCHES = {
    "memory": [("ingest.timer.enabled", "Hourly catch-up read", "Reads each hour.")],
    "sessions": [
        ("cloud.enabled", "Cloud session transcripts", "Pull them. Off by default."),
        ("cowork.enabled", "Claude Desktop Cowork sessions", "Read them."),
        ("guard.transcript_read", "Transcript-read guard", "Agents may not read them.")],
    "turns": [
        ("guards.no_nested_agents", "No nested agents", "Stops subagents."),
        ("guards.question_mode", "Question mode", "Agents may ask only then."),
        ("guards.removal", "Removal guard",
         "Refuses removals Claude Code would stop for approval. While on, more."),
        ("kill_guard.enabled", "Kill guard", "Stops agents.")],
}
OFFERS = {
    "connector": "Searching your past sessions in the Claude apps, through the connector.",
    "launcher": "Chat recall: the preset memory ships runs through the launcher.",
    "notes": "Your notes beside past sessions in a recall. Without it none.",
    "projects": "A project's own sessions in the Claude apps",
    "repo": "Committing and pushing a project's memory export, through repo",
    "re2": "The fast engine, which is no package of Moxi's.",
}


def settings(rows) -> str:
    return "".join(f'[{key}]\ntype = "bool"\nread = "use"\ndefault = false\ndoc = "{label}."\n'
                   f'label = "{label}"\nline = "{line}"\n\n' for key, label, line in rows)


class Machine:
    """Modules in the test's site, and what an install would have settled of them."""

    def __init__(self, site):
        self.site = site

    def module(self, name, *, own="", requires=(), version="0.1.0", rows=None, **names):
        rows = SWITCHES.get(name, []) if rows is None else rows
        if rows:
            self.site.write(f"moxi_{name}/settings.toml", settings(rows))
            names.setdefault("SETTINGS", "'settings.toml'")
            names.setdefault("QUESTIONS", repr({key: label for key, label, _ in rows}))
        if own:
            self.site.write(f"moxi_{name}/own.py",
                            "from moxi.choices import Choice\n\n\ndef lines(env):\n"
                            f"    return {own}\n")
            names["CHOICES"] = f"'moxi_{name}.own:lines'"
        self.site.module(name, version=version,
                         requires=tuple(f"moxi-{other}" for other in requires), **names)
        for imported in [m for m in sys.modules if m.split(".")[0] == f"moxi_{name}"]:
            del sys.modules[imported]
        modules.reset()

    def settle(self, name):
        found = modules.load(name)
        assert found.state == modules.PRESENT, found.reason
        step = _settle.Settle(name, found)
        _settle.settle_choices(step)
        assert step.chosen
        for timer, entry in found.timers.items():
            _state.record(name, timer, "digest")
        _settle.record_setup(name, found.version)


@pytest.fixture
def machine(site):
    return Machine(site)


@pytest.fixture
def released(monkeypatch):
    """The catalogue the design of the list was drawn with: `gone` isn't released."""
    names = [*SWITCHES, *(name for name in OFFERS if name != "re2"), "secrets", "ui", "gone"]
    monkeypatch.setattr(catalogue, "load", lambda env=None: catalogue.Catalogue(1, tuple(
        catalogue.Entry(name, f"moxi-{name}", f"About {name}", unreleased=name == "gone")
        for name in sorted(names)), "test"))


def memory(machine, *, auto="on", settled=True):
    """Memory with what it requires, as an install leaves them."""
    machine.module("secrets", version="0.1.1")
    machine.module("sessions", version="0.2.12", requires=("secrets",))
    machine.module("turns", version="0.2.11", QUESTIONS_YES=repr(tuple(YES)),
                   own="[Choice('turns', 'on', 'Hooks in Claude Code and Codex', None)]")
    extras = {name: [f"moxi-{name}"] for name in OFFERS}
    yours = {"on": ("Claude Code's auto memory is on", "moxi memory auto-memory disable",
                    "turn it off"),
             "off": ("Claude Code's auto memory is off now",
                     "moxi memory auto-memory enable", "turn it back on")}[auto]
    machine.module(
        "memory", version="0.1.2", requires=("secrets", "sessions", "turns"),
        OPTIONAL=repr({**OFFERS, "gone": "What nobody can install."}), extras=extras,
        own="[Choice('memory', 'on', 'Reading your past sessions', "
            "'moxi memory old-sessions disable'), "
            f"Choice('memory', 'yours', {yours[0]!r}, {yours[1]!r}, label={yours[2]!r})]")
    if settled:
        for name in ("secrets", "sessions", "turns", "memory"):
            machine.settle(name)


def child(monkeypatch, capsys, **request) -> dict:
    """What the install's fresh process answers to `request`."""
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(request)))
    capsys.readouterr()
    assert _choice_list.child() == 0
    return json.loads(capsys.readouterr().out)


WHOLE = """\
Installed memory 0.1.2, with secrets 0.1.1, sessions 0.2.12 and turns 0.2.11.

On
  memory    Reading your past sessions
            off: moxi memory old-sessions disable
  turns     Hooks in Claude Code and Codex
            needed by memory; to remove both: moxi uninstall memory, then
            moxi uninstall turns
  turns     Removal guard: refuses removals Claude Code would stop for approval
            off: moxi config set turns guards.removal false
{yours}
Off. Turn one on: moxi config set MODULE KEY true
  memory    ingest.timer.enabled      Hourly catch-up read
  sessions  cloud.enabled             Cloud session transcripts
  sessions  cowork.enabled            Claude Desktop Cowork sessions
  sessions  guard.transcript_read     Transcript-read guard
  turns     guards.no_nested_agents   No nested agents
  turns     guards.question_mode      Question mode
  turns     kill_guard.enabled        Kill guard
Not installed. Add one: moxi install NAME
  connector  Searching your past sessions in the Claude apps
  launcher   Chat recall
  notes      Your notes beside past sessions in a recall
  projects   A project's own sessions in the Claude apps
  repo       Committing and pushing a project's memory export
  Also: ui

This list again: moxi modules --choices     What each package adds: moxi modules"""

STILL_ON = """\
  memory    Claude Code's auto memory is on
            turn it off: moxi memory auto-memory disable"""


@pytest.mark.parametrize("answer, auto, yours", [
    ("no", "on", f"Yours, left as it was\n{STILL_ON}"),
    ("nobody", "on", "Yours. Nobody was there to ask, so it was left as it was\n" + STILL_ON),
    ("yes", "off", "Yours, changed as you said\n"
                   "  memory    Claude Code's auto memory is off now\n"
                   "            turn it back on: moxi memory auto-memory enable")],
    ids=["no", "nobody", "yes"])
def test_a_new_install_prints_the_whole_list(machine, released, monkeypatch, capsys,
                                             answer, auto, yours):
    memory(machine, auto=auto, settled=False)
    before = child(monkeypatch, capsys, do="begin")
    for name in ("secrets", "sessions", "turns", "memory"):
        machine.settle(name)
    _choice_list.note("own", "memory", answer)
    said = child(monkeypatch, capsys, do="end", module="memory", whole=True,
                 before=before["lines"],
                 installed=["memory", "secrets", "sessions", "turns"])
    assert said["text"] == WHOLE.format(yours=yours)
    assert max(map(len, said["text"].splitlines())) <= 80
    # What was read once the packages were in, before their setups, is new all the same.
    assert ["turns", "on", "Hooks in Claude Code and Codex"] in before["lines"]
    assert cli.main(["modules", "--choices", "--json"]) == 0
    assert all(row["new"] for row in json.loads(capsys.readouterr().out)["choices"])


def test_a_failed_setup_does_not_say_it_changed_your_setting(
        machine, released, monkeypatch, capsys):
    memory(machine, auto="on")
    before = child(monkeypatch, capsys, do="begin")
    _choice_list.note("own", "memory", "yes")
    said = child(monkeypatch, capsys, do="end", module="memory", whole=True,
                 before=before["lines"],
                 failed=[{"module": "memory", "command": "moxi install memory"}])
    assert f"Yours. See the setup result above\n{STILL_ON}" in said["text"]
    assert "changed as you said" not in said["text"]


def test_an_update_leaves_out_a_module_whose_setup_never_finished(machine, released, site,
                                                                  monkeypatch, capsys):
    memory(machine)
    site.write("moxi_guide/skills/moxi-guide/SKILL.md", "---\nname: moxi-guide\n---\n")
    machine.module("guide", SKILLS="'skills'",
                   own="[Choice('guide', 'yours', 'Your own page', 'moxi guide page')]")
    for _ in range(2):
        before = child(monkeypatch, capsys, do="begin")["lines"]
        said = child(monkeypatch, capsys, do="end", module="memory", before=before)
        assert said["text"] == "Nothing changed. All of it: moxi modules --choices memory"


def test_an_update_prints_only_what_is_new(machine, released, monkeypatch, capsys):
    memory(machine)
    before = child(monkeypatch, capsys, do="begin")["lines"]
    said = child(monkeypatch, capsys, do="end", module="memory", before=before)
    assert said["text"] == ("Nothing changed. All of it: moxi modules --choices memory")

    before = child(monkeypatch, capsys, do="begin")["lines"]
    machine.module("memory", version="0.1.3", rows=[
        *SWITCHES["memory"], ("example.enabled", "Example switch", "Does it.")])
    step = _settle.Settle("memory", modules.load("memory"), before="0.1.2")
    _settle.settle_choices(step)
    assert step.chosen
    said = child(monkeypatch, capsys, do="end", module="memory", before=before)
    assert said["text"] == """\
memory was already installed; its setup ran again. New:
Off. Turn one on: moxi config set MODULE KEY true
  memory    example.enabled           Example switch
Nothing else changed. All of it: moxi modules --choices memory"""
    assert cli.main(["modules", "--choices", "memory", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert {row["key"]: row["new"] for row in listed["choices"]} == {
        "example.enabled": True, "ingest.timer.enabled": False}


def test_a_failure_stands_on_top_and_a_timer_set_off_is_marked(machine, released,
                                                              monkeypatch, capsys):
    memory(machine)
    config.set_value("sessions", "cloud.enabled", value=True, by="test")
    before = child(monkeypatch, capsys, do="begin")["lines"]
    config.set_value("sessions", "cloud.enabled", value=False, by="test")
    _choice_list.note("set_off", "sessions", "cloud.enabled")
    _choice_list.note("failed", "sessions", "a skill was not placed")
    said = child(monkeypatch, capsys, do="end", module="sessions", before=before, failed=[
        {"module": "sessions", "words": None, "command": "moxi install sessions"}])
    assert said["text"] == """\
sessions was already installed; its setup ran again.
Needs a look
  sessions  a skill was not placed; see above
            run again: moxi install sessions
Off. Turn one on: moxi config set MODULE KEY true
  sessions  cloud.enabled             Cloud session transcripts (changed, so off
                                      again)
Nothing else changed. All of it: moxi modules --choices sessions"""


def test_notes_wait_for_an_install(machine, monkeypatch, capsys):
    _choice_list.note("own", "memory", "yes")
    assert not _choice_list.path().exists()
    child(monkeypatch, capsys, do="begin")
    _choice_list.note("own", "memory", "yes")
    child(monkeypatch, capsys, do="end", module="memory")
    assert json.loads(_choice_list.path().read_text()) == {"new": []}
    _choice_list.note("own", "memory", "yes")
    assert json.loads(_choice_list.path().read_text()) == {"new": []}


def test_each_switch_has_one_line_once_it_is_settled(machine):
    timer = "{'cloud': {'command': 'moxi-sessions-cloud', 'every': '15m', " \
            "'doc': 'pull them', 'switch': 'cloud.enabled'}}"
    alerts = "{'alerts': {'command': 'moxi-ring-alerts', 'every': '15m', " \
             "'doc': 'tell the owner (each time), then rest', 'switch': 'alerts.enabled'}}"
    machine.module("sessions", TIMERS=timer,
                   QUESTIONS=repr({key: label for key, label, _ in SWITCHES["sessions"]}))
    machine.module("ring", TIMERS=alerts, QUESTIONS="{}",
                   rows=[("alerts.enabled", "Alerts", "Tells you.")])
    assert choices.listed() == []
    machine.settle("sessions")
    machine.settle("ring")
    assert {line.state for line in choices.listed()} == {OFF}
    assert sorted((line.module, line.key) for line in choices.listed()) == [
        ("ring", "alerts.enabled"), ("sessions", "cloud.enabled"),
        ("sessions", "cowork.enabled"), ("sessions", "guard.transcript_read")]
    config.set_value("ring", "alerts.enabled", value=True, by="test")
    assert choices.listed(["ring"]) == [
        Choice("ring", ON, "Alerts: tells you", "moxi config set ring alerts.enabled false",
               "alerts.enabled")]


def test_a_service_goes_by_its_switch_or_its_unit(machine, monkeypatch):
    from moxi import units

    machine.module(
        "door", rows=[("enabled", "The public door", "Answers the apps.")], QUESTIONS="{}",
        DAEMONS="{'server': {'command': 'moxi-door-server', 'doc': 'the door', "
                "'switch': 'enabled'}, "
                "'relay': {'command': 'moxi-door-relay', 'doc': 'the relay, which waits'}, "
                "'sweep': {'command': 'moxi-door-sweep', 'doc': 'the sweep'}, "
                "'old': {'command': 'moxi-door-old', 'doc': 'old'}}")
    machine.settle("door")
    assert [(line.state, line.words) for line in choices.listed()] == [
        (OFF, "The public door")]
    monkeypatch.setattr(units, "written", lambda module, name: None if name == "old" else name)
    config.set_value("door", "enabled", value=True, by="test")
    assert choices.listed() == [
        Choice("door", ON, "The public door: answers the apps",
               "moxi config set door enabled false", "enabled"),
        Choice("door", ON, "The relay and the sweep", "moxi uninstall door")]


UNITS = """\
def declared():
    return {"timers": {
        "watch": {"command": "moxi-door-watch", "every": "5m",
                  "doc": "tell when the queue stops, or a lead goes cold"},
        "mine": {"argv": ["/usr/bin/mine"], "every": "5m", "doc": "my own job"},
        "resting": {"command": "moxi-door-resting", "every": "5m", "doc": "rest",
                    "enabled": False},
        "unwritten": {"command": "moxi-door-unwritten", "every": "5m", "doc": "wait"}},
        "daemons": {"theirs": {"argv": ["/usr/bin/theirs"], "doc": "their server"},
                    "lamp": {"command": "moxi-door-lamp", "doc": "the lamp",
                             "switch": "enabled"}}}
"""


def test_a_unit_declared_at_run_time_is_listed_where_the_module_runs_its_own_program(
        machine, monkeypatch, capsys):
    from moxi import units

    machine.site.write("moxi_door/units.py", UNITS)
    machine.module("door", rows=[("enabled", "The lamp", "Lights the door.")], QUESTIONS="{}",
                   DAEMONS="{'relay': {'command': 'moxi-door-relay', 'doc': 'the relay'}}",
                   UNITS_FROM="'moxi_door.units:declared'")
    monkeypatch.setattr(units, "written",
                        lambda module, name: None if name == "unwritten" else name)
    assert choices.listed() == [
        Choice("door", OFF, "The lamp", "moxi config set door enabled true", "enabled"),
        Choice("door", ON, "The relay and tell when the queue stops", "moxi uninstall door")]

    machine.site.write("moxi_door/units.py", "def declared():\n    raise OSError('bent')\n")
    del sys.modules["moxi_door.units"]
    lines, problems = choices.read()
    assert [line.words for line in lines] == ["The relay"]
    assert len(problems) == 1 and problems[0].startswith(
        "door: what it declares at run time can't be read: ")
    assert "bent" in problems[0]


def test_skills_are_off_until_they_are_placed(machine, site):
    from moxi import place

    site.write("moxi_guide/skills/moxi-guide/SKILL.md", "---\nname: moxi-guide\n---\n")
    machine.module("guide", SKILLS="'skills'")
    assert choices.listed() == [Choice("guide", OFF, "Its skills for your agents",
                                       "moxi install guide --skills")]
    source = site.root / "moxi_guide" / "skills" / "moxi-guide"
    place.apply(place.plan("guide", [place.Item(source, "claude", "moxi-guide")]),
                say=lambda line: None)
    assert choices.listed() == [Choice("guide", ON, "Skills in Claude Code",
                                       "moxi uninstall guide")]


def test_a_module_whose_entries_fail_costs_no_other_line(machine, released, capsys):
    machine.module("turns", own="1 / 0")
    machine.module("sessions", own="['not a line']")
    machine.settle("turns")
    assert cli.main(["modules", "--choices"]) == 1
    out = capsys.readouterr()
    assert "Kill guard" in out.out
    assert out.err == (
        "sessions: its own entries can't be read: TypeError: 'not a line' is not a line of "
        "the list\nturns: its own entries can't be read: ZeroDivisionError: division by "
        "zero\n")


#: A module's entries whose code prints every way it can: at its import, by `print`, by a
#: stream it holds from before, to the descriptor, and from a program it starts.
LOUD = """\
import os
import subprocess
import sys

from moxi.choices import Choice

print("at import")
held = sys.__stdout__


def lines(env):
    print("by print")
    held.write("by a stream it holds\\n")
    os.write(1, b"to the descriptor\\n")
    subprocess.run([sys.executable, "-c", "print('by a program')"], check=True)
    return [Choice("loud", "yours", "Your own page", "moxi loud page")]
"""
SAID = {"at import", "by print", "by a stream it holds", "to the descriptor", "by a program"}


@pytest.fixture
def loud(machine, monkeypatch):
    """That module, where a fresh process finds it too."""
    machine.module("loud", CHOICES="'moxi_loud.own:lines'")
    machine.site.write("moxi_loud/own.py", LOUD)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(machine.site.root), *sys.path]))


@pytest.mark.parametrize("words", [["--json"], []], ids=["json", "text"])
def test_what_a_module_prints_stays_out_of_the_plain_command(loud, words):
    code = "import sys; from moxi.cli import main; sys.exit(main(sys.argv[1:]))"
    done = subprocess.run([sys.executable, "-c", code, "modules", "--choices", "loud", *words],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    if words:
        assert [row["words"] for row in json.loads(done.stdout)["choices"]] == ["Your own page"]
    else:
        assert done.stdout == ("Yours\n  loud      Your own page\n"
                               "            change it: moxi loud page\n")
    assert SAID <= set(done.stderr.splitlines())


def test_what_a_module_prints_costs_an_install_no_list(loud):
    before = install.choice_list(sys.executable, {"do": "begin"})["lines"]
    assert ["loud", "yours", "Your own page"] in before
    end = {"do": "end", "module": "loud", "installed": [], "before": []}
    assert "Your own page" in install.choice_list(sys.executable, end)["text"]


def test_a_list_is_read_without_standard_output_or_standard_error(loud):
    code = ("import os, sys\nfrom moxi import _choice_list\n"
            "for fd in map(int, sys.argv[1]):\n    os.close(fd)\n"
            "with _choice_list._only_the_answer():\n    os.write(1, b'lost')\n"
            "for fd in map(int, sys.argv[1]):\n"
            "    try:\n        os.fstat(fd)\n"
            "    except OSError:\n        continue\n"
            "    os._exit(3)\n"
            "os._exit(0)\n")
    for closed in ("1", "2", "12"):
        done = subprocess.run([sys.executable, "-c", code, closed], capture_output=True,
                              text=True, check=False)
        assert (done.returncode, done.stdout) == (0, ""), (closed, done.stderr)


def test_a_modules_own_line_takes_the_place_of_the_cores(machine):
    machine.module("turns", own="[Choice('turns', 'off', 'My words', 'moxi turns on', "
                                "'guards.removal')]")
    machine.settle("turns")
    lines = [line for line in choices.listed() if line.key == "guards.removal"]
    assert [line.words for line in lines] == ["My words"]


def test_every_uninstall_in_the_list_would_go_through(machine, site):
    on = "[Choice({0!r}, 'on', 'Runs', None)]"
    for name, requires in (("base", ()), ("mid", ("base",)), ("side", ("base",)),
                           ("top", ("mid", "side")), ("left", ("right",)),
                           ("right", ("left",))):
        machine.module(name, own=on.format(name), requires=requires)
    lines = {line.module: line for line in choices.listed()}
    assert lines["base"].label == "needed by mid, side and top; to remove all"
    assert lines["base"].change == ("moxi uninstall top, moxi uninstall mid, "
                                    "moxi uninstall side, then moxi uninstall base")
    assert (lines["mid"].label, lines["mid"].change) == (
        "needed by top; to remove both", "moxi uninstall top, then moxi uninstall mid")
    assert (lines["left"].label, lines["left"].change) == ("needed by right", "")
    target = uninstall.Uninstaller._target
    for word in lines["base"].change.replace(", then", ",").split(", "):
        name = word.split()[-1]
        assert target(None, name).name == name
        for info in site.root.glob(f"moxi_{name}-*.dist-info"):
            for path in info.iterdir():
                path.unlink()
            info.rmdir()
        modules.reset()


def test_offers_name_the_packages_of_the_module_typed_alone(machine, released, capsys):
    memory(machine)
    assert cli.main(["modules", "--choices", "memory", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)["not_installed"]
    assert [row["name"] for row in rows] == [
        "connector", "launcher", "notes", "projects", "repo"]
    assert rows[1] == {"name": "launcher", "words": "Chat recall",
                       "add": "moxi install launcher"}
    assert cli.main(["modules", "--choices", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)["not_installed"]
    assert rows[1] == {"name": "launcher", "words": "About launcher",
                       "add": "moxi install launcher"}


def test_a_long_list_gives_each_other_module_one_row():
    lines = [Choice(f"m{index:02}", OFF, f"Switch {key}",
                    f"moxi config set m{index:02} {key} true", key)
             for index in range(12) for key in ("a.enabled", "b.enabled", "c.enabled")]
    lines.append(Choice("m03", OFF, "Old sessions", "moxi m03 old enable"))
    said = _choice_list.rows(lines, typed="m01", capped=True, set_off={"m02": ["b.enabled"]},
                             rest=[f"package{index}" for index in range(30)])
    assert said[1] == "  m00       3 off: moxi modules --choices m00"
    assert [row.split()[1] for row in said if row.startswith("  m01")] == [
        "a.enabled", "b.enabled", "c.enabled"]
    assert "  m02       3 off: moxi modules --choices m02" in said
    assert any("b.enabled" in row and "(changed, so off again)" in row for row in said)
    assert "  m03       4 off: moxi modules --choices m03" in said
    names = said[said.index("Not installed. Add one: moxi install NAME") + 1:]
    assert len(names) == 2 and names[1].endswith("more: moxi modules --available")
    assert max(map(len, said)) <= 80
    whole = _choice_list.rows(lines, typed="m01")
    assert len(whole) == 1 + len(lines) + 1  # the line with its own command has two rows


def test_the_plain_command_shows_the_list_and_refuses_what_it_cant(machine, released, capsys):
    assert cli.main(["modules", "--choices"]) == 0
    assert "Not installed" in capsys.readouterr().out
    memory(machine)
    assert cli.main(["modules", "--choices", "turns"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("On\n  turns     Hooks") and "memory    " not in out
    assert "Not installed" not in out
    assert cli.main(["modules", "--choices", "notes"]) == 3
    assert "notes is not installed here" in capsys.readouterr().err
    for argv in (["turns"], ["--choices", "--available"]):
        assert cli.main(["modules", *argv]) == 2


def test_the_openings_of_sentences():
    assert choices.opening("Promote: `moxi x` does it") == "Promote"
    assert choices.opening("Reads ~/.claude and notify.to, then more") == (
        "Reads ~/.claude and notify.to")
    assert choices.opening("All of it") == "All of it"
    assert choices.first_sentence("Stops it, at once. Off by default.") == "Stops it, at once"


# -- the question ---------------------------------------------------------------------------

@pytest.fixture
def asked(monkeypatch):
    """Answer `ask_own` from a list, as a person at the terminal; what it showed."""
    shown: list[str] = []

    def person(answers, *, there=True):
        left = list(answers)

        def ask(prompt=""):
            shown.append(prompt)
            if not left:
                raise EOFError
            return left.pop(0)
        monkeypatch.setattr("builtins.input", ask)
        monkeypatch.setattr("moxi._install_person.person", lambda: there)
        return shown
    return person


@pytest.mark.parametrize("answers, suggest, expected", [
    (["y"], False, True), (["YES "], False, True), (["n"], True, False),
    ([""], True, True), ([""], False, False), (["maybe", "no"], True, False),
    (["a", "b", "c", "y"], True, None), ([], True, None), (["what"], True, None)])
def test_ask_own_takes_yes_no_or_enter_three_times(asked, answers, suggest, expected):
    shown = asked(answers)
    assert choices.ask_own("demo", "It is yours.\nChange it?", suggest=suggest) is expected
    mark = "[Y/n]" if suggest else "[y/N]"
    assert shown[0] == f"It is yours.\nChange it? {mark} "
    assert all(prompt.endswith(f"is neither yes nor no. Change it? {mark} ")
               for prompt in shown[1:])
    assert len(shown) <= choices.TRIES


def test_ask_own_asks_nobody_and_never_twice(asked, monkeypatch, capsys):
    _choice_list._begin()
    shown = asked(["y"], there=False)
    assert choices.ask_own("demo", "Change it?", suggest=True) is None
    assert _choice_list._notes()["own"] == {"demo": "nobody"}
    shown = asked(["y", "y"])
    assert choices.ask_own("demo", "Change it?", suggest=False) is True
    assert _choice_list._notes()["own"] == {"demo": "yes"} and len(shown) == 1
    _settle.record_setup("demo", "0.1.0")
    assert choices.ask_own("demo", "Change it?", suggest=True) is None
    assert len(shown) == 1 and capsys.readouterr().out == ""


@pytest.mark.parametrize("answers", [[], ["a", "b", "c"]])
def test_an_unanswered_question_does_not_inherit_a_yes(asked, answers):
    _choice_list._begin()
    asked(["y", *answers])
    assert choices.ask_own("demo", "Run it once?", suggest=True) is True
    assert choices.ask_own("demo", "Replace it?", suggest=False) is None
    assert _choice_list._notes()["own"] == {}


def test_a_person_changes_what_an_install_settled(machine):
    machine.module("turns", QUESTIONS_YES=repr(tuple(YES)))
    machine.settle("turns")
    assert cli.main(["config", "set", "turns", "guards.removal", "false"]) == 0
    line = next(line for line in choices.listed() if line.key == "guards.removal")
    assert (line.state, line.words) == (OFF, "Removal guard")
    assert _questions.settled_value(_questions.entries("turns")["guards.removal"]) is None

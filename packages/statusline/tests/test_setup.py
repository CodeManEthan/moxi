"""Setup, the verb `use`, and teardown, at a fake terminal and with nobody at it.

Claude's folder is the test's own (the fence points `CLAUDE_CONFIG_DIR` into its tmp).
"""

from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys

import pytest

from moxi import choices, config, modules, paths
from moxi import exit as codes
from moxi_statusline import install_choices, settings, setup, switch
from moxi_statusline.cli import main

OWN = {"type": "command", "command": "/home/u/.claude/line.sh"}
OLD_RENDER = (r"C:\old\env\Scripts\moxi-statusline-render.exe" if os.name == "nt"
              else "/old/env/bin/moxi-statusline-render")


def settings_file():
    return paths.claude_home() / "settings.json"


def write_settings(data) -> bytes:
    path = settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = data if isinstance(data, bytes) else (json.dumps(data, indent=2) + "\n").encode()
    path.write_bytes(raw)
    return raw


def line():
    return json.loads(settings_file().read_bytes()).get("statusLine")


def test_the_list_has_no_status_line_entry_without_claude_code():
    assert not settings_file().parent.exists()
    assert install_choices.lines(os.environ) == []
    assert not settings_file().parent.exists()


def test_the_list_explains_unreadable_claude_code_settings():
    raw = write_settings(b"[")
    listed, problems = choices.read(["statusline"])
    assert listed == []
    assert len(problems) == 1
    assert "statusline: its own entries can't be read" in problems[0]
    assert "settings.json is not plain JSON" in problems[0]
    assert settings_file().read_bytes() == raw


@pytest.mark.parametrize("previous", [None, OWN])
def test_the_list_names_the_commands_to_set_and_restore_the_line(previous, monkeypatch):
    raw = write_settings({"theme": "dark"} if previous is None else {"statusLine": previous})
    [entry] = install_choices.lines(os.environ)
    assert entry.state == ("off" if previous is None else "yours")
    assert entry.change == "moxi statusline use"
    assert settings_file().read_bytes() == raw

    monkeypatch.setattr(setup, "keyboard", lambda ask: True)
    answers = iter(("",) if previous is None else ("n", "1"))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert main(entry.change.split()[2:]) == codes.OK
    assert switch.is_moxis(line())

    [entry] = install_choices.lines(os.environ)
    assert entry.state == "on"
    assert entry.change == "moxi statusline restore"
    assert main(entry.change.split()[2:]) == codes.OK
    assert line() == previous


@pytest.mark.parametrize("saved", [None, "{"])
def test_the_list_offers_uninstall_when_a_moxi_line_cannot_be_restored(saved):
    write_settings({"statusLine": {"type": "command", "command": OLD_RENDER}})
    if saved is not None:
        path = switch.previous_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(saved, encoding="utf-8")
    [entry] = install_choices.lines(os.environ)
    assert entry.state == "on"
    assert entry.change is None
    assert setup.teardown() == codes.OK
    assert line() is None


class Terminal:
    """A fake terminal: answers in turn, the questions it was asked, the lines said."""

    def __init__(self, *answers: str):
        self.answers = list(answers)
        self.asked: list[str] = []
        self.said: list[str] = []

    def ask(self, question: str) -> str:
        self.asked.append(question)
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)

    def say(self, text: str) -> None:
        self.said.append(text)


def never(question: str) -> str:
    raise AssertionError(f"asked {question!r}")


@pytest.fixture
def nobody(monkeypatch):
    """Nobody at the keyboard: stdin is no terminal."""
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))


# -- setup ------------------------------------------------------------------------------

@pytest.fixture
def person(monkeypatch):
    """Answers from a person who typed the install."""
    monkeypatch.setattr("moxi._install_person.person", lambda: True)

    def terminal(*answers):
        term = Terminal(*answers)
        monkeypatch.setattr("builtins.input", term.ask)
        return term

    return terminal


@pytest.mark.parametrize("there", [True, False])
@pytest.mark.parametrize("has_settings", [True, False])
def test_first_install_without_a_line_sets_moxis_without_asking(monkeypatch, there, has_settings):
    if has_settings:
        write_settings({"theme": "dark"})
    else:
        settings_file().parent.mkdir(exist_ok=True, parents=True)
    monkeypatch.setattr("moxi._install_person.person", lambda: there)
    monkeypatch.setattr("builtins.input", never)
    said = []
    assert setup.setup(say=said.append) == 0
    assert said == [switch.SWITCHED]
    assert switch.is_moxis(line())
    assert setup.recorded() is None
    assert settings.load()["show"] == setup.default_show()


def test_first_install_with_no_claude_code_leaves_claude_dir_absent(monkeypatch):
    claude_dir = settings_file().parent
    assert not claude_dir.exists()
    monkeypatch.setattr("builtins.input", never)
    said = []
    assert setup.setup(say=said.append) == 0
    assert said == []
    assert not claude_dir.exists()


@pytest.mark.parametrize("current", [None, OWN])
def test_a_finished_setup_leaves_an_empty_setting_or_own_line_alone(person, current, monkeypatch):
    raw = write_settings({} if current is None else {"statusLine": current})
    monkeypatch.setattr(modules, "setup_ran", lambda module: module == "statusline")
    term = person()
    assert setup.setup(say=term.say) == 0
    assert term.asked == []
    assert term.said == [setup.NOT_NOW if current is None else setup.KEPT]
    assert settings_file().read_bytes() == raw
    assert setup.recorded() is None


@pytest.mark.parametrize(("current", "answer"), [(None, "no"), (OWN, "keep")])
def test_a_recorded_answer_still_leaves_the_line_as_it_was(person, current, answer):
    raw = write_settings({} if current is None else {"statusLine": current})
    setup.record(answer)
    term = person()
    assert setup.setup(say=term.say) == 0
    assert term.asked == []
    assert term.said == [setup.KEPT]
    assert settings_file().read_bytes() == raw


def test_nobody_leaves_your_line_and_names_the_use_command(monkeypatch):
    raw = write_settings({"statusLine": OWN})
    monkeypatch.setattr("moxi._install_person.person", lambda: False)
    monkeypatch.setattr("builtins.input", never)
    said = []
    assert setup.setup(say=said.append) == 0
    assert said[-1] == setup.KEPT
    assert setup.recorded() is None
    assert settings_file().read_bytes() == raw


def test_a_real_unattended_install_setup_adds_moxis_line():
    write_settings({})
    done = subprocess.run([sys.executable, "-P", "-m", "moxi", "install", "statusline",
                           "--setup-only"], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=30)
    assert done.returncode == 0, done.stdout + done.stderr
    assert switch.SWITCHED in done.stdout
    assert switch.is_moxis(line())


def test_an_unfinished_setup_asks_again_then_recognizes_its_own_line(person, monkeypatch):
    monkeypatch.setattr(setup, "_segments", lambda: [])
    write_settings({"statusLine": OWN})
    term = person()
    assert setup.setup(say=term.say) == 0
    assert term.asked == [f"{setup.PREVIEW_QUESTION} [Y/n] "]
    assert setup.recorded() is None
    term = person("no", "yes")
    assert setup.setup(say=term.say) == 0
    assert len(term.asked) == 2
    assert "No installed module adds a piece to the status line." in term.asked[1]
    assert switch.is_moxis(line())
    term = person()
    assert setup.setup(say=term.say) == 0
    assert term.asked == []
    assert "already uses Moxi's status line" in term.said[0]


def test_a_line_appearing_after_setup_reads_settings_is_left_alone(monkeypatch):
    write_settings({})
    real = switch.render_command

    def render():
        write_settings({"statusLine": OWN})
        return real()

    monkeypatch.setattr(switch, "render_command", render)
    said = []
    assert setup.setup(say=said.append) == 1
    assert line() == OWN
    assert "changed since it was read" in said[0]
    assert setup.recorded() is None


def test_moxis_line_at_another_path_is_pointed_here_without_a_question():
    write_settings({"statusLine": {"type": "command", "command": OLD_RENDER,
                                   "refreshInterval": 2}})
    setup.record("no")
    term = Terminal()
    assert setup.setup(say=term.say) == 0
    assert line() == {"type": "command", "command": switch.render_command(),
                      "refreshInterval": 2}
    assert term.said == [f"Claude Code's status line now runs {switch.render_command()}"]
    term = Terminal()
    assert setup.setup(say=term.say) == 0
    assert term.said[0].startswith("Claude Code already uses Moxi's status line")


def test_unreadable_settings_exit_1_and_change_nothing():
    raw = write_settings(b"{not json")
    term = Terminal()
    assert setup.setup(say=term.say) == 1
    assert "is not plain JSON" in term.said[0]
    assert term.said[1] == f"{switch.LEFT}."
    assert settings_file().read_bytes() == raw
    assert setup.recorded() is None


def test_the_record_is_private_and_names_the_answer_and_time():
    setup.record("keep")
    path = setup.asked_path()
    if os.name == "posix":  # Windows has no mode bits
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    data = json.loads(open(path).read())
    assert data["answer"] == "keep" and data["at"].endswith("Z")
    with pytest.raises(ValueError):
        setup.record("maybe")


# -- use --------------------------------------------------------------------------------

def test_use_asks_again_after_no_was_recorded():
    write_settings({})
    setup.record("no")
    term = Terminal("y")
    assert setup.use(ask=term.ask, say=term.say) == 0
    assert term.asked == [setup.QUESTION]
    assert switch.is_moxis(line())
    assert setup.recorded()["answer"] == "switch"


def test_an_answer_neither_yes_nor_no_is_asked_again():
    write_settings({})
    term = Terminal("maybe", "yes")
    assert setup.use(ask=term.ask, say=term.say) == 0
    assert term.asked == [
        setup.QUESTION,
        "'maybe' is neither yes nor no; Use Moxi's status line in Claude Code? [Y/n] ",
    ]
    assert switch.is_moxis(line())
    assert setup.recorded()["answer"] == "switch"


def test_use_answered_no_leaves_the_line_and_records_it():
    raw = write_settings({})
    term = Terminal("no")
    assert setup.use(ask=term.ask, say=term.say) == 0
    assert term.said == [f"{switch.LEFT}."]
    assert setup.recorded()["answer"] == "no"
    assert settings_file().read_bytes() == raw


def test_use_with_nobody_at_the_keyboard_switches(nobody):
    write_settings({})
    said = []
    assert setup.use(say=said.append) == 0
    assert said == [switch.SWITCHED]
    assert switch.is_moxis(line())


SAVED = ["model", "row", "session"]


@pytest.mark.parametrize("who", ["use at the keyboard", "use with nobody", "setup"])
def test_a_switch_over_no_line_keeps_the_saved_items(who, monkeypatch):
    # Items saved the way the page saves them, then the line put back to none.
    write_settings({})
    config.set_many("statusline", [("show", SAVED)], by="ui")
    if who == "use with nobody":
        monkeypatch.setattr(sys, "stdin", io.StringIO(""))
        assert setup.use(say=print) == 0
    elif who == "setup":
        assert setup.setup(say=print) == 0
    else:
        assert setup.use(ask=Terminal("y").ask, say=print) == 0
    assert switch.is_moxis(line())
    assert settings.load()["show"] == SAVED


def test_use_over_moxis_line_points_it_here():
    write_settings({"statusLine": {"type": "command", "command": OLD_RENDER}})
    term = Terminal()
    assert setup.use(ask=never, say=term.say) == 0
    assert line()["command"] == switch.render_command()


def test_use_over_another_command_calls_the_offer():
    raw = write_settings({"statusLine": OWN})
    term = Terminal()
    assert setup.use(ask=term.ask, say=term.say) == 0
    assert term.asked == [setup.DETECT_QUESTION]
    assert "is your own" in term.said[0]
    assert settings_file().read_bytes() == raw


def test_use_over_unreadable_settings_is_refused():
    write_settings(b"[]")
    term = Terminal()
    assert setup.use(ask=never, say=term.say) == codes.REFUSED
    assert term.said[0].endswith("is not a JSON object")


# -- teardown ---------------------------------------------------------------------------

def test_teardown_restores_when_moxis_with_a_saved_line():
    write_settings({"statusLine": OWN, "theme": "dark"})
    assert switch.switch(None, by="test").ok
    said = []
    assert setup.teardown(say=said.append) == 0
    assert line() == OWN
    assert said == ["Claude Code's status line is your old one again: "
                    "/home/u/.claude/line.sh"]


def test_teardown_removes_moxis_line_with_none_saved():
    write_settings({"statusLine": {"type": "command", "command": OLD_RENDER},
                    "theme": "dark"})
    said = []
    assert setup.teardown(say=said.append) == 0
    assert json.loads(settings_file().read_bytes()) == {"theme": "dark"}
    assert "the setting is removed" in said[0]


def test_teardown_restores_none_by_removing_the_setting():
    write_settings({"theme": "dark"})
    assert switch.switch(None, by="test").ok
    assert setup.teardown(say=lambda text: None) == 0
    assert json.loads(settings_file().read_bytes()) == {"theme": "dark"}


def test_teardown_leaves_another_line_alone_and_says_its_pieces_stop():
    raw = write_settings({"statusLine": OWN})
    said = []
    assert setup.teardown(say=said.append) == 0
    assert settings_file().read_bytes() == raw
    assert said == ["Claude Code's status line is your own (/home/u/.claude/line.sh), "
                    "left as it is; any moxi-statusline-render --only pieces it calls "
                    "stop working once statusline is uninstalled"]


def test_teardown_with_no_line_says_so():
    said = []
    assert setup.teardown(say=said.append) == 0
    assert said == ["Claude Code has no status line, so there is nothing to put back"]
    assert not settings_file().exists()


def test_teardown_over_unreadable_settings_stops_the_uninstall():
    raw = write_settings(b"{bad")
    said = []
    assert setup.teardown(say=said.append) == 1
    assert "--skip-teardown" in said[1]
    assert settings_file().read_bytes() == raw


def test_the_announcement_names_setup_and_teardown():
    from moxi import modules

    found = modules.load("statusline")
    assert found.setup == "moxi_statusline.setup:setup"
    assert found.teardown == "moxi_statusline.setup:teardown"

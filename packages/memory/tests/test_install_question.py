"""The one question of `moxi install memory`, through a real install: it is put to the
person who typed the install, at memory's first setup alone, and Claude Code's settings
file changes only on their yes. `memory_install_env.py` holds the environment, the home
and the terminal; `test_setup.py` holds the rest of the rule with a stand-in person, on
every system.

The run under this suite may itself be inside an agent's session or a unit, which no
process can leave. There nobody can be made a person, so the cases with a person skip and
the ones with nobody still run.
"""

from __future__ import annotations

import json
import re
import shlex
import sys

import pytest

if sys.platform == "win32":
    pytest.skip("a window its parent has left needs POSIX processes and terminals",
                allow_module_level=True)

from memory_install_env import Desk, make_env  # noqa: E402

QUESTION = (
    "memory: Claude Code keeps its own memory as well, and Moxi isn't meant to run\n"
    "beside a second one. A yes sets autoMemoryEnabled to false in its settings file.\n"
    "Turn Claude Code's auto memory off? [y/N] ")
ASKED = "Turn Claude Code's auto memory off?"
FIRST_READ = "memory: Memory started a background read of your past sessions"
TEXT = '{"theme": "dark",   "cleanupPeriodDays": 90}\n'
#: memory's rows of the list a new install ends with.
READING = ("On\n"
           "  memory    Reading your past sessions\n"
           "            off: moxi memory old-sessions disable\n")
AUTO_ON = ("  memory    Claude Code's auto memory is on\n"
           "            turn it off: moxi memory auto-memory disable\n")
AUTO_OFF = ("  memory    Claude Code's auto memory is off\n"
            "            turn it back on: moxi memory auto-memory enable\n")
TIMER = "  memory    ingest.timer.enabled      Hourly catch-up read\n"
EXTRAS = ("Not installed. Add one: moxi install NAME\n"
          "  comms      Each agent's own recent sessions at its start\n"
          "  connector  Searching your past sessions in the Claude apps\n"
          "  launcher   Chat recall\n"
          "  notes      Your notes beside past sessions in a recall\n"
          "  projects   A project's own sessions in the Claude apps\n"
          "  repo       Committing and pushing a project's memory export\n")


@pytest.fixture(scope="module")
def env_python(tmp_path_factory):
    return make_env(tmp_path_factory.mktemp("memory-env"))


@pytest.fixture
def desk(tmp_path, env_python) -> Desk:
    """A desk where Claude Code keeps a settings file with auto memory on."""
    work = tmp_path / "work"
    work.mkdir()
    made = Desk(work, env_python)
    made.settings.parent.mkdir()
    made.settings.write_text(TEXT, encoding="utf-8")
    return made


@pytest.fixture
def typed(desk) -> Desk:
    """The desk, where a window's command counts as typed by a person."""
    above = desk.free()
    if above is not None:
        pytest.skip(f"no process can start free of this run here: {above}")
    return desk


def test_the_terminal_uses_only_the_desks_home_and_harness_paths(desk):
    script = """
import os
import sys
from pathlib import Path

from moxi import harnesses, paths

desk = Path(sys.argv[1]).resolve()
assert "MOXI_ANCHOR_HOME" in os.environ
assert os.environ["PYTHON_KEYRING_BACKEND"] == "keyring.backends.null.Keyring"
for name in (
    "CLAUDE_CONFIG_DIR", "CODEX_HOME", "COPILOT_HOME", "GROK_HOME", "HOME",
    "MEMORY_TEST_UNITS", "MOXI_ANCHOR_HOME", "MOXI_HOME", "MUSE_SESSIONS_DIR",
    "OPENCODE_CONFIG_DIR", "PI_CODING_AGENT_DIR", "TEMP", "TMP", "TMPDIR", "XDG_CACHE_HOME",
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "XDG_STATE_HOME",
):
    assert Path(os.environ[name]).resolve().is_relative_to(desk), name
assert paths.anchor_dir().resolve().is_relative_to(desk)
for name in harnesses.built_in():
    for path in (harnesses.own_dir(name), harnesses.config_dir(name)):
        assert path is None or path.resolve().is_relative_to(desk), name
assert "MOXI_USAGE_STATE_HOME" not in os.environ
"""
    done = desk.run("-c", script, str(desk.tmp), terminal=False)
    assert done.code == 0, done.shown


def test_enter_leaves_claude_codes_settings_and_an_update_asks_nothing(typed):
    done = typed.install(answers=("",))
    assert done.code == 0 and done.typed == 1, done.shown
    assert QUESTION in done.shown and FIRST_READ in done.shown
    assert typed.settings.read_text(encoding="utf-8") == TEXT
    assert "Yours, left as it was\n" + AUTO_ON in done.shown, done.shown
    assert READING in done.shown and TIMER in done.shown and EXTRAS in done.shown
    # Finished once, memory's setup never asks again, with the same person there.
    again = typed.install(answers=("y",))
    assert again.code == 0 and again.typed == 0, again.shown
    assert ASKED not in again.shown and "auto memory" not in again.shown.lower()
    assert typed.settings.read_text(encoding="utf-8") == TEXT


def test_a_yes_sets_the_one_key(typed):
    done = typed.install(answers=("y",))
    assert done.code == 0 and done.typed == 1, done.shown
    assert QUESTION in done.shown and FIRST_READ in done.shown
    assert json.loads(typed.settings.read_text(encoding="utf-8")) == {
        "theme": "dark", "cleanupPeriodDays": 90, "autoMemoryEnabled": False}
    assert "memory: auto memory is off: autoMemoryEnabled is false in " in done.shown
    assert "Yours, changed as you said\n" + AUTO_OFF in done.shown, done.shown


@pytest.mark.parametrize("there", [{"terminal": False}, {"CLAUDECODE": "1"}],
                         ids=["no terminal", "a harness's mark"])
def test_with_nobody_there_nothing_is_asked_and_the_file_stays(desk, there):
    before = desk.settings.read_bytes()
    done = desk.install(**there)
    assert done.code == 0, done.shown
    assert ASKED not in done.shown and FIRST_READ in done.shown
    assert desk.settings.read_bytes() == before
    assert ("Yours. Nobody was there to ask, so it was left as it was\n" + AUTO_ON
            in done.shown), done.shown
    assert READING in done.shown and TIMER in done.shown and EXTRAS in done.shown
    again = desk.install(**there)
    assert again.code == 0 and ASKED not in again.shown, again.shown
    # An update lists only what is new, and nothing of memory's is.
    assert "auto memory" not in again.shown.lower() and "Nothing changed." in again.shown
    assert desk.settings.read_bytes() == before


def test_the_typed_command_is_the_yes(desk):
    assert desk.install(terminal=False).code == 0
    done = desk.memory("auto-memory", "disable", terminal=False)
    assert done.code == 0 and "auto memory is off" in done.shown, done.shown
    assert json.loads(desk.settings.read_text(encoding="utf-8"))["autoMemoryEnabled"] is False
    done = desk.memory("auto-memory", "enable", terminal=False)
    assert done.code == 0 and "auto memory is on" in done.shown, done.shown
    assert json.loads(desk.settings.read_text(encoding="utf-8"))["autoMemoryEnabled"] is True


def typed_line(desk, line):
    """Run a command as the line that printed it gives it, in a window of the desk."""
    argv = shlex.split(line)
    assert argv[0] == "moxi", line
    return desk.run("-m", "moxi", *argv[1:], terminal=False)


def test_each_command_of_memorys_rows_does_what_its_row_says(desk):
    done = desk.install(terminal=False)
    assert done.code == 0 and READING in done.shown and AUTO_ON in done.shown, done.shown
    again = re.search(r"^This list again: (moxi modules --choices)\b", done.shown,
                      re.M).group(1)
    for line in ("moxi memory old-sessions disable", "moxi memory auto-memory disable"):
        assert typed_line(desk, line).code == 0
    assert json.loads(desk.settings.read_text(encoding="utf-8"))["autoMemoryEnabled"] is False
    listed = typed_line(desk, again).shown
    assert READING not in listed and AUTO_ON not in listed and AUTO_OFF in listed, listed
    back = re.search(r"^  memory +Reading sessions from before memory was installed\n"
                     r" +on: (moxi memory old-sessions enable)$", listed, re.M)
    assert back, listed
    for line in (back.group(1), "moxi memory auto-memory enable"):
        assert typed_line(desk, line).code == 0
    assert json.loads(desk.settings.read_text(encoding="utf-8"))["autoMemoryEnabled"] is True
    listed = typed_line(desk, again).shown
    assert READING in listed and AUTO_ON in listed and AUTO_OFF not in listed, listed


def test_the_setup_line_runs_memorys_setup_again_and_asks_nothing(desk):
    from moxi_memory import setup

    assert desk.install(terminal=False).code == 0
    before = desk.settings.read_bytes()
    done = typed_line(desk, setup.SETUP_LINE)
    assert done.code == 0 and ASKED not in done.shown, done.shown
    assert "setup memory: done" in done.shown and FIRST_READ in done.shown
    assert desk.settings.read_bytes() == before


def test_sessions_setup_says_nothing_of_cowork_and_the_list_has_its_switch(desk):
    done = desk.install(terminal=False)
    assert done.code == 0 and "setup sessions: done" in done.shown, done.shown
    assert "Cowork pickup" not in done.shown
    assert re.search(r"^Off\. Turn one on: moxi config set MODULE KEY true\n(?:  .+\n)*?"
                     r"  sessions +cowork\.enabled +Claude Desktop Cowork sessions$",
                     done.shown, re.M), done.shown


def test_the_timer_row_turns_on_with_the_command_its_heading_gives(typed):
    done = typed.install(answers=("",))
    assert done.code == 0 and TIMER in done.shown, done.shown
    heading = re.search(r"^Off\. Turn one on: (moxi config set) MODULE KEY (true)$",
                        done.shown, re.M)
    assert heading, done.shown
    module, key = TIMER.split()[:2]
    on = typed.run("-m", "moxi", *heading.group(1).split()[1:], module, key,
                   heading.group(2))
    assert on.code == 0, on.shown
    again = ("-m", "moxi", "modules", "--choices", "memory")
    listed = typed.run(*again).shown
    row = re.search(r"^On\n(?:  .+\n)*?  memory +Hourly catch-up read: .+\n(?:   .+\n)*?"
                    r" +off: (moxi config set memory ingest\.timer\.enabled false)$",
                    listed, re.M)
    assert row and TIMER not in listed, listed
    # The timer the switch gates: the walk, every hour.
    units = {path.name.split("-", 2)[2]: path.read_text(encoding="utf-8")
             for path in (typed.tmp / "units").iterdir()}
    assert "every = 60m" in units["memory-ingest.timer"]
    assert ("--if memory.ingest.timer.enabled" in units["memory-ingest.service"]
            and units["memory-ingest.service"].rstrip().endswith("moxi-memory-ingest --walk"))
    assert typed_line(typed, row.group(1)).code == 0
    assert TIMER in typed.run(*again).shown

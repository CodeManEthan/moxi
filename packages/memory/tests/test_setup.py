"""Setup and teardown: the roots and their sessions, the timer line, what memory says of
retention, the one question about Claude Code's auto memory and its write rules, the
first full ingest, and a fresh environment with no harness roots. Every Claude Code
settings file here is in the test's own home, and the person is a stand-in:
`test_install_question.py` puts the question through a real install."""

import codecs
import contextlib
import io
import json
import os
import re
import shlex
import stat
import subprocess
import sys

import pytest
from moxi import cli as umbrella
from moxi import config, files
from moxi.paths import core_lock, link_target
from moxi_sessions import api

from moxi_memory import index, old_sessions, settings, setup, start, state

T = api.testing


@pytest.fixture(autouse=True)
def nobody(monkeypatch):
    """Nobody typed the install, and a question fails the test, until `person` says
    otherwise."""
    monkeypatch.setattr("moxi._install_person.person", lambda: False)
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail(f"setup asked: {a}"))


@pytest.fixture
def person(monkeypatch):
    """A person who typed the install answers in turn, then leaves; what they were
    shown."""
    def there(*answers):
        left, shown = list(answers), []

        def ask(prompt=""):
            shown.append(prompt)
            if not left:
                raise EOFError
            return left.pop(0)

        monkeypatch.setattr("builtins.input", ask)
        monkeypatch.setattr("moxi._install_person.person", lambda: True)
        return shown
    return there


def bytes_of(path):
    with open(path, "rb") as fh:
        return fh.read()


@pytest.fixture
def spawned(monkeypatch):
    calls = []
    monkeypatch.setattr(start, "spawn", lambda args: calls.append(args) or 4242)
    return calls


@pytest.fixture
def settings_file():
    return os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "settings.json")


def write_settings(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(data if isinstance(data, str) else json.dumps(data))
    os.chmod(path, mode)


def write_config(text):
    from moxi.paths import Layout

    path = Layout("memory").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def run(env=None):
    out = io.StringIO()
    code = setup.setup(out=out, env=env)
    return code, out.getvalue()


def follow(capsys, line):
    """Run a command as the line that printed it gives it, through the `moxi` a person
    types; its exit code, what it printed and what it said of an error."""
    argv = shlex.split(line)
    assert argv[0] == "moxi", line
    capsys.readouterr()
    code = umbrella.main(argv[1:])
    out, err = capsys.readouterr()
    return code, out, err


@pytest.fixture
def at_a_terminal(monkeypatch):
    """A command that follows is typed by a person at their own terminal, the only one
    the core lets turn a timer on."""
    monkeypatch.setattr("moxi.terminal.person", lambda: True)


# -- a fresh environment ------------------------------------------------------------------

def test_setup_and_teardown_on_a_fresh_env_with_no_harness_roots(spawned,
                                                                       settings_file):
    code, said = run()
    assert code == 0
    for name in ("Claude Code", "Codex", "OpenCode", "Pi"):
        assert f"memory: {name}: no sessions found" in said
    assert not any(name in said.lower() for name in ("grok", "muse", "antigravity", "copilot"))
    assert "not started through turns" not in said
    assert "auto memory" not in said            # no Claude Code here: nothing to turn off
    assert "Memory started a background read of your past sessions" in said
    assert spawned == [["--walk", "--asked"]]
    assert not os.path.lexists(settings_file)
    out = io.StringIO()
    assert setup.teardown(out=out) == 0
    assert "auto memory off, it stays off" in out.getvalue()
    assert not os.path.lexists(settings_file)


# -- the roots ------------------------------------------------------------------------------

def test_the_roots_and_their_sessions_and_the_codex_sessions_turns_never_saw(spawned):
    for i in range(2):
        t = T.ClaudeTranscript(api.root("claude"), session_id=f"0190b000-0000-7000-8000-00000000c1a{i}")
        t.user("hello")
        t.write()
    threads = [("019a0000-0000-7000-8000-000000000001", "moxi-turns", False),
               ("019a0000-0000-7000-8000-000000000002", "codex_exec", False),
               ("019a0000-0000-7000-8000-000000000003", "codex-tui", False),
               ("019a0000-0000-7000-8000-000000000004", "codex_exec", True)]
    for thread, originator, imported in threads:
        r = T.CodexRollout(api.root("codex"), thread_id=thread, originator=originator,
                           imported=imported)
        r.turn()
        r.user("typed", kinds=["user.text"])
        r.write()
    code, said = run()
    assert code == 0
    assert "memory: Claude Code: 2 sessions in " in said
    assert "memory: Codex: 3 sessions in " in said
    assert "2 Codex sessions here were not started through turns" in said
    assert f"Turn it on with: {setup.TIMER_LINE}" in said and "install asks" not in said

    write_config("[ingest.timer]\nenabled = true\n")
    code, said = run()
    assert "2 Codex sessions here were not started through turns" in said
    assert setup.TIMER_LINE not in said


def test_the_timer_line_turns_on_the_timer_that_walks_every_hour(spawned, capsys,
                                                                 settings_file,
                                                                 at_a_terminal):
    from moxi import units

    from moxi_memory import module

    write_settings(settings_file, {"autoMemoryEnabled": False})
    r = T.CodexRollout(api.root("codex"), thread_id="019a0000-0000-7000-8000-000000000002",
                       originator="codex_exec")
    r.turn()
    r.user("typed", kinds=["user.text"])
    r.write()
    _, said = run()
    assert "the ingest timer runs that walk every hour." in said
    line = re.search(r"Turn it on with: (moxi .+)$", said, re.M).group(1)
    assert settings.read()["ingest.timer.enabled"] is False
    code, _, err = follow(capsys, line)
    assert code == 0 and not err
    assert settings.read()["ingest.timer.enabled"] is True
    # The key is the switch of the one timer the sentence is about: a walk, every hour.
    assert units.switched_timers("memory", "ingest.timer.enabled") == ["ingest"]
    timer = module.TIMERS["ingest"]
    assert timer["every"] == "1h" and timer["args"] == ["--walk"]
    _, said = run()
    assert "1 Codex session here was not started through turns" in said
    assert "Turn it on with" not in said


def test_root_lines_name_harnesses_from_the_core_table():
    from moxi import config

    config.add_item("moxi", "harnesses", {"name": "copilot",
                                            "display_name": "Copilot CLI"}, by="test")
    assert setup._harness_name("claude") == "Claude Code"
    assert setup._harness_name("codex") == "Codex"
    assert setup._harness_name("opencode") == "OpenCode"
    assert setup._harness_name("pi") == "Pi"
    assert setup._harness_name("grok") == "Grok Build"
    assert setup._harness_name("copilot") == "Copilot CLI"
    assert setup._harness_name("unlisted") == "unlisted"


# -- retention ------------------------------------------------------------------------------

def test_setup_says_what_memory_keeps_and_leaves_each_harnesss_lines_to_sessions(
        spawned, settings_file):
    write_settings(settings_file, {"cleanupPeriodDays": 90, "autoMemoryEnabled": False})
    code, said = run()
    assert code == 0
    assert "nothing outlives a harness's own cleanup" in said
    assert "A session copied into an archive folder stays in memory" in said
    assert "Setup changes no retention setting" in said
    assert f"How long each harness keeps its files: {setup.RETENTION_LINE}" in said
    theirs = [line for item in api.retention() for line in item.lines]
    assert theirs and not any(line in said for line in theirs)
    assert "cleanupPeriodDays" not in said


def test_the_doctor_setup_names_says_how_long_each_harness_keeps_its_files(
        spawned, capsys, settings_file):
    write_settings(settings_file, {"cleanupPeriodDays": 90, "autoMemoryEnabled": False})
    _, said = run()
    line = re.search(r"How long each harness keeps its files: (moxi .+)$", said,
                     re.M).group(1)
    _, out, _ = follow(capsys, line)
    rows = [row for row in out.splitlines() if re.match(r"\w+\s+sessions\s+retention\s", row)]
    assert len(rows) == 1 and "90" in rows[0]
    named = settings.read()["harnesses"]
    briefs = [item.brief for item in api.retention() if item.harness in named]
    assert briefs and all(brief in rows[0] for brief in briefs)


def test_the_archive_keys_setup_names_are_sessions_and_hold_a_copy(
        spawned, capsys, settings_file, tmp_path):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    _, said = run()
    sentence = next(line for line in said.splitlines()
                    if "copied into an archive folder" in line)
    keys = re.findall(r"`(\w+\.archives)`", sentence)
    assert keys == ["claude.archives", "codex.archives"]
    code, out, _ = follow(capsys, re.search(r"\(`(moxi [^`]+)`\)", sentence).group(1))
    assert code == 0
    assert all(re.search(rf"^{re.escape(key)} = ", out, re.M) for key in keys)
    # A folder added to the key is read as an archive folder, and stays as it was.
    kept = tmp_path / "kept"
    chat = T.ClaudeTranscript(str(kept))
    chat.user("hello")
    chat.write()
    before = {str(path): path.read_bytes() for path in kept.rglob("*") if path.is_file()}
    config.add_item("sessions", keys[0], str(kept), by="test")
    _, said = run()
    assert f"memory: Claude Code: 1 session in archive folder {kept}" in said
    assert before and before == {str(path): path.read_bytes()
                                 for path in kept.rglob("*") if path.is_file()}


def test_setup_changes_no_retention_setting_and_no_archive_key(spawned, settings_file,
                                                               tmp_path, person):
    from moxi.paths import Layout

    write_settings(settings_file, {"cleanupPeriodDays": 90, "autoMemoryEnabled": True})
    config.add_item("sessions", "claude.archives", str(tmp_path / "kept"), by="test")
    sessions_config = Layout("sessions").config_file()
    before = sessions_config.read_bytes()
    kept = [(item.harness, item.key, item.value) for item in api.retention()]
    person("y")         # the one write setup makes
    code, said = run()
    assert code == 0 and "Setup changes no retention setting and no archive key." in said
    assert json.load(open(settings_file)) == {"cleanupPeriodDays": 90,
                                              "autoMemoryEnabled": False}
    assert [(item.harness, item.key, item.value) for item in api.retention()] == kept
    assert sessions_config.read_bytes() == before


def test_a_harness_is_named_once_it_has_a_store_here(spawned, settings_file):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    _, said = run()
    assert not any(name in said for name in ("Grok Build", "Muse Code", "Antigravity"))
    made = T.GrokSession(api.root("grok"))
    made.user("hello")
    made.write()
    _, said = run()
    assert "memory: Grok Build: 1 session in " in said and "Muse Code" not in said


# -- Claude Code's auto memory ----------------------------------------------------------------

QUESTION = """\
memory: Claude Code keeps its own memory as well, and Moxi isn't meant to run
beside a second one. A yes sets autoMemoryEnabled to false in its settings file.
Turn Claude Code's auto memory off? [y/N] """


def test_the_question_is_asked_only_when_auto_memory_is_on(spawned, settings_file, person):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    shown = person("y")
    code, said = run()
    assert code == 0 and shown == [] and "auto memory" not in said.lower()

    write_settings(settings_file, {"autoMemoryEnabled": True})
    code, said = run(env=dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1"))
    assert code == 0 and shown == [] and "auto memory" not in said.lower()

    shown = person("n")
    code, said = run()
    assert code == 0 and shown == [QUESTION]


def test_no_settings_file_beside_claude_is_not_asked(spawned, settings_file, person):
    """No settings file is nothing of the person's to change, even when the place that
    would hold it is already there. An install that places a skill makes that place,
    and a yes would create the file."""
    os.makedirs(os.path.dirname(settings_file), exist_ok=True)
    shown = person("y")
    code, said = run()
    assert code == 0 and shown == [] and "auto memory" not in said.lower()
    assert not os.path.lexists(settings_file)
    assert spawned == [["--walk", "--asked"]]


@pytest.mark.parametrize("command", [
    "/opt/venv/bin/moxi-statusline-render",
    r"C:\Users\ada\AppData\Roaming\moxi\venv\Scripts\moxi-statusline-render.exe",
])
def test_a_settings_file_that_holds_only_moxis_status_line_is_not_asked(
        spawned, settings_file, person, command):
    """Statusline writes that file, and no other key, when the folder was there and the
    file was not."""
    write_settings(settings_file, {"statusLine": {"type": "command", "command": command}})
    before = bytes_of(settings_file)
    shown = person("y")
    code, said = run()
    assert code == 0 and shown == [] and "auto memory" not in said.lower()
    assert bytes_of(settings_file) == before
    assert spawned == [["--walk", "--asked"]]


def test_a_settings_file_that_holds_only_their_own_status_line_is_asked(
        spawned, settings_file, person):
    write_settings(settings_file, {"statusLine": {"type": "command", "command": "exit 0"}})
    before = bytes_of(settings_file)
    shown = person("n")
    code, said = run()
    assert code == 0 and shown == [QUESTION]
    assert bytes_of(settings_file) == before
    assert spawned == [["--walk", "--asked"]]


def _claude_dir(settings_file):
    return os.path.dirname(settings_file)


def _plant_use(settings_file):
    """One file of the person's under Claude Code, which is what `projects/` holds."""
    used = os.path.join(_claude_dir(settings_file), "projects")
    os.makedirs(used)
    with open(os.path.join(used, "one.json"), "w") as fh:
        fh.write("{}\n")


def _record_skill(settings_file, name):
    """A skill Moxi placed: the directory, and a ledger entry keyed the way the placer keys it."""
    from moxi import paths
    from moxi.place import LEDGER, target_key

    skill = os.path.join(_claude_dir(settings_file), "skills", name)
    os.makedirs(skill)
    with open(os.path.join(skill, "SKILL.md"), "w") as fh:
        fh.write("placed\n")
    ledger = paths.core().state_dir() / LEDGER
    ledger.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(ledger.read_text()) if ledger.exists() else {}
    record = data.setdefault("memory", {"placed": {}, "handed": {}})
    record.setdefault("placed", {})[target_key(skill)] = {
        "kind": "skill", "harness": "claude", "name": name}
    ledger.write_text(json.dumps(data))
    return skill


@pytest.mark.parametrize("answer", ["n", ""])
def test_projects_and_no_settings_file_is_asked_and_a_no_writes_nothing(
        spawned, settings_file, person, answer):
    """Claude Code in use, with no settings file yet. Enter and a no write nothing."""
    _plant_use(settings_file)
    shown = person(answer)
    code, said = run()
    assert code == 0 and shown == [QUESTION]
    assert not os.path.lexists(settings_file)
    assert "auto memory" not in said.lower() and "autoMemoryEnabled" not in said
    assert spawned == [["--walk", "--asked"]]


def test_a_yes_with_no_settings_file_creates_the_one_key(spawned, settings_file, person):
    _plant_use(settings_file)
    shown = person("y")
    code, said = run()
    assert code == 0 and shown == [QUESTION]
    assert json.load(open(settings_file)) == {setup.AUTO_MEMORY_KEY: False}
    assert f"memory: auto memory is off: {setup.AUTO_MEMORY_KEY} is false in " in said
    assert spawned == [["--walk", "--asked"]]


def test_with_nobody_there_projects_and_no_settings_file_stays_absent(spawned, settings_file):
    _plant_use(settings_file)
    code, said = run()
    assert code == 0
    assert not os.path.lexists(settings_file)
    assert "auto memory" not in said.lower() and "autoMemoryEnabled" not in said
    assert spawned == [["--walk", "--asked"]]


def test_an_empty_projects_dir_is_not_asked(spawned, settings_file, person):
    """An empty directory holds nothing else, so it is not a sign that Claude Code is in use."""
    os.makedirs(os.path.join(_claude_dir(settings_file), "projects"))
    shown = person("y")
    code, said = run()
    assert code == 0 and shown == [] and "auto memory" not in said.lower()
    assert not os.path.lexists(settings_file)
    assert spawned == [["--walk", "--asked"]]


def test_a_yes_keeps_moxis_line_when_claude_is_in_use(
        spawned, settings_file, person):
    command = "/opt/venv/bin/moxi-statusline-render"
    write_settings(settings_file, {"statusLine": {"type": "command", "command": command}})
    _plant_use(settings_file)
    shown = person("y")
    code, said = run()
    assert code == 0 and shown == [QUESTION]
    written = json.load(open(settings_file))
    assert written[setup.AUTO_MEMORY_KEY] is False
    assert written["statusLine"] == {"type": "command", "command": command}
    assert spawned == [["--walk", "--asked"]]


@pytest.mark.parametrize("line", [False, True])
def test_only_a_placed_skill_is_not_asked(spawned, settings_file, person, line):
    _record_skill(settings_file, "moxi-handoff")
    command = "/opt/venv/bin/moxi-statusline-render"
    if line:
        write_settings(settings_file, {"statusLine": {"type": "command", "command": command}})
        before = bytes_of(settings_file)
    shown = person("y")
    code, said = run()
    assert code == 0 and shown == [] and "auto memory" not in said.lower()
    if line:
        assert bytes_of(settings_file) == before
    else:
        assert not os.path.lexists(settings_file)
    assert spawned == [["--walk", "--asked"]]


def test_a_placed_skill_beside_the_persons_own_is_asked(spawned, settings_file, person):
    _record_skill(settings_file, "moxi-handoff")
    own = os.path.join(_claude_dir(settings_file), "skills", "mine")
    os.makedirs(own)
    with open(os.path.join(own, "SKILL.md"), "w") as fh:
        fh.write("mine\n")
    shown = person("n")
    code, said = run()
    assert code == 0 and shown == [QUESTION]
    assert not os.path.lexists(settings_file)
    assert spawned == [["--walk", "--asked"]]


@pytest.mark.skipif(sys.platform == "win32", reason="a directory mode does not hide the entries")
def test_an_entry_that_cant_be_read_is_asked(spawned, settings_file, person):
    hidden = os.path.join(_claude_dir(settings_file), "projects")
    os.makedirs(hidden)
    os.chmod(hidden, 0)
    try:
        shown = person("n")
        code, said = run()
        assert code == 0 and shown == [QUESTION]
        assert not os.path.lexists(settings_file)
        assert "auto memory" not in said.lower()
        assert spawned == [["--walk", "--asked"]]
    finally:
        os.chmod(hidden, 0o700)


def test_no_question_where_harnesses_leaves_out_claude(spawned, settings_file, person):
    write_settings(settings_file, {"autoMemoryEnabled": True})
    before = bytes_of(settings_file)
    config.set_value("memory", "harnesses", ["codex"], by="test")
    shown = person("y")
    code, said = run()
    assert code == 0 and shown == [] and "auto memory" not in said.lower()
    assert bytes_of(settings_file) == before


@pytest.mark.parametrize("answers", [("n",), ("",), ("maybe", "no"), ("a", "b", "c"), ()],
                         ids=["no", "enter", "no at last", "no answer", "gone"])
def test_without_a_yes_nothing_is_written_and_nothing_said(spawned, settings_file, person,
                                                           answers):
    write_settings(settings_file, {"autoMemoryEnabled": True, "theme": "dark"})
    before = bytes_of(settings_file)
    shown = person(*answers)
    code, said = run()
    assert code == 0 and shown[0] == QUESTION
    assert bytes_of(settings_file) == before
    assert "auto memory" not in said.lower() and "autoMemoryEnabled" not in said


@pytest.mark.parametrize("data", [{"theme": "dark"}, {"autoMemoryEnabled": True}, None])
def test_with_nobody_there_the_settings_file_stays_byte_for_byte(spawned, settings_file,
                                                                 data):
    if data is None:
        os.makedirs(os.path.dirname(settings_file))
    else:
        write_settings(settings_file, data)
    before = bytes_of(settings_file) if data is not None else None
    code, said = run()      # `nobody` fails the test on a question
    assert code == 0
    if data is None:
        assert not os.path.lexists(settings_file)
    else:
        assert bytes_of(settings_file) == before
    assert "auto memory" not in said.lower() and "autoMemoryEnabled" not in said


def test_a_settings_file_that_does_not_parse_is_not_asked_about(spawned, settings_file,
                                                                person):
    write_settings(settings_file, '{"theme": "dark",')
    before = bytes_of(settings_file)
    shown = person("y", "y")
    code, said = run()
    assert code == 0 and shown == []
    assert bytes_of(settings_file) == before
    assert "auto memory" not in said.lower()


def test_an_update_asks_nothing_and_changes_nothing(spawned, settings_file, person,
                                                    monkeypatch):
    write_settings(settings_file, {"autoMemoryEnabled": True, "theme": "dark"})
    before = bytes_of(settings_file)
    shown = person("n")
    assert run()[0] == 0 and shown == [QUESTION]
    # The install records a setup that returned 0; `test_install_question.py` goes through
    # a real one.
    monkeypatch.setattr("moxi.modules.setup_ran", lambda module: module == "memory")
    shown = person("y")
    code, said = run()
    assert code == 0 and shown == []
    assert bytes_of(settings_file) == before and "auto memory" not in said.lower()


def test_a_yes_changes_only_auto_memory_and_keeps_the_mode(spawned, settings_file, person):
    data = {"theme": "dark", "cleanupPeriodDays": 90, "nested": {"a": [1, 2.5, None]},
            "autoMemoryEnabled": True, "zeta": "z"}
    write_settings(settings_file, data, mode=0o644)
    shown = person("y", "n")
    code, said = run()
    assert code == 0 and shown == [QUESTION]
    written = json.load(open(settings_file))
    assert written == dict(data, autoMemoryEnabled=False)
    if sys.platform != "win32":  # Windows keeps no POSIX mode bits
        assert stat.S_IMODE(os.stat(settings_file).st_mode) == 0o644
    assert "memory: auto memory is off: autoMemoryEnabled is false in " in said


def test_settings_with_a_utf8_bom_can_be_listed_and_changed_on_a_yes(
        spawned, settings_file, person):
    os.makedirs(os.path.dirname(settings_file), exist_ok=True)
    with open(settings_file, "wb") as fh:
        fh.write(codecs.BOM_UTF8 + b'{"theme":"dark"}')

    assert own() == [READING, AUTO_ON]
    shown = person("y")
    assert run()[0] == 0 and shown == [QUESTION]
    written = bytes_of(settings_file)
    assert written.startswith(codecs.BOM_UTF8)
    assert json.loads(written.decode("utf-8-sig")) == {
        "theme": "dark", "autoMemoryEnabled": False,
    }
    assert own() == [READING, AUTO_OFF]


def test_broken_json_after_a_utf8_bom_is_still_refused(spawned, settings_file, person, capsys):
    os.makedirs(os.path.dirname(settings_file), exist_ok=True)
    broken = codecs.BOM_UTF8 + b'{"theme":"dark",'
    with open(settings_file, "wb") as fh:
        fh.write(broken)

    shown = person("y")
    assert run()[0] == 0 and shown == []
    reading, row = own()
    reason = "can't be parsed: Expecting property name enclosed in double quotes"
    assert reading == READING and reason in row[2] and row[3:] == ("", None, None)
    for verb in ("disable", "enable"):
        code, _, err = follow(capsys, f"moxi memory auto-memory {verb}")
        assert code == 1 and reason in err
    assert bytes_of(settings_file) == broken


@pytest.mark.usefixtures("needs_symlinks")
def test_a_settings_file_that_is_a_link_stays_a_link_and_its_target_is_written(
        spawned, settings_file, tmp_path, person):
    target = tmp_path / "dotfiles" / "claude-settings.json"
    write_settings(str(target), {"theme": "dark"}, mode=0o640)
    os.makedirs(os.path.dirname(settings_file), exist_ok=True)
    os.symlink(target, settings_file)
    person("y", "n")
    code, said = run()
    assert os.path.islink(settings_file)
    assert link_target(settings_file) == str(target)
    assert json.load(open(target)) == {"theme": "dark", "autoMemoryEnabled": False}
    if sys.platform != "win32":  # Windows keeps no POSIX mode bits
        assert stat.S_IMODE(os.stat(target).st_mode) == 0o640


def test_a_yes_that_cant_be_written_says_why_and_fails_the_setup(spawned, settings_file,
                                                                  monkeypatch):
    write_settings(settings_file, {"theme": "dark"})
    before = bytes_of(settings_file)

    def refused(*args, **kw):
        raise PermissionError(13, "Permission denied")

    def ask(prompt=""):
        assert prompt == QUESTION
        monkeypatch.setattr(files, "atomic_write", refused)
        return "y"

    monkeypatch.setattr("builtins.input", ask)
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    code, said = run()
    assert code == 1 and bytes_of(settings_file) == before
    assert f"memory: {settings_file} was not written (Permission denied)" in said
    assert "Memory started a background read" in said      # the rest of setup still ran


@pytest.mark.usefixtures("needs_symlinks")
def test_the_file_setup_names_after_a_yes_is_the_one_that_holds_the_key(
        spawned, settings_file, tmp_path, person):
    target = tmp_path / "dotfiles" / "claude-settings.json"
    write_settings(str(target), {"theme": "dark"})
    os.makedirs(os.path.dirname(settings_file), exist_ok=True)
    os.symlink(target, settings_file)
    person("y")
    code, said = run()
    named = re.search(r"^memory: auto memory is off: autoMemoryEnabled is false in (.+)$",
                      said, re.M).group(1)
    assert code == 0 and os.path.samefile(named, target)
    assert json.load(open(named)) == {"theme": "dark", "autoMemoryEnabled": False}
    assert setup.auto_memory_on(os.environ, json.load(open(settings_file))) is False
    assert own()[1] == AUTO_OFF


def test_a_yes_to_a_file_that_no_longer_parses_changes_nothing_and_fails_the_setup(
        spawned, settings_file, monkeypatch):
    write_settings(settings_file, {"theme": "dark"})
    broken = '{"theme": "dark",'

    def ask(prompt=""):
        write_settings(settings_file, broken)       # it changed while the question stood
        return "y"

    monkeypatch.setattr("builtins.input", ask)
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    code, said = run()
    assert code == 1 and bytes_of(settings_file) == broken.encode()
    assert f"memory: {settings_file} can't be parsed: " in said
    assert "so setup didn't turn auto memory off" in said
    assert "Memory started a background read" in said      # the rest of setup still ran


@pytest.mark.usefixtures("needs_symlinks")
@pytest.mark.parametrize("link_to_dir", [False, True], ids=["file", "parent"])
def test_a_yes_after_the_settings_path_changes_leaves_both_files(
        spawned, tmp_path, monkeypatch, link_to_dir):
    first = tmp_path / "first" / "settings.json"
    second = tmp_path / "second" / "settings.json"
    write_settings(str(first), {"theme": "dark"})
    write_settings(str(second), {"theme": "light"})
    before = first.read_bytes(), second.read_bytes()
    claude_dir = tmp_path / "claude"
    if link_to_dir:
        link, original, replacement = claude_dir, first.parent, second.parent
    else:
        claude_dir.mkdir()
        link, original, replacement = claude_dir / "settings.json", first, second
    link.symlink_to(original, target_is_directory=link_to_dir)
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(claude_dir))

    def ask(prompt=""):
        assert prompt == QUESTION
        if link_to_dir and sys.platform == "win32":
            link.rmdir()
        else:
            link.unlink()
        link.symlink_to(replacement, target_is_directory=link_to_dir)
        return "y"

    monkeypatch.setattr("builtins.input", ask)
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    code, said = run(env)
    assert code == 1
    assert (first.read_bytes(), second.read_bytes()) == before
    assert "is now a different settings file, so setup didn't turn auto memory off" in said


def test_a_yes_keeps_other_settings_changed_while_waiting(spawned, settings_file, monkeypatch):
    write_settings(settings_file, {"theme": "dark"})

    def ask(prompt=""):
        assert prompt == QUESTION
        write_settings(settings_file, {"theme": "light", "cleanupPeriodDays": 90})
        return "y"

    monkeypatch.setattr("builtins.input", ask)
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    assert run()[0] == 0
    assert json.loads(bytes_of(settings_file)) == {
        "theme": "light", "cleanupPeriodDays": 90, "autoMemoryEnabled": False,
    }


# -- the list of choices ----------------------------------------------------------------------

READING = ("memory", "on", "Reading your past sessions", "moxi memory old-sessions disable",
           "ingest.old_sessions", None)
AUTO_ON = ("memory", "yours", "Claude Code's auto memory is on",
           "moxi memory auto-memory disable", None, "turn it off")
AUTO_OFF = ("memory", "yours", "Claude Code's auto memory is off",
            "moxi memory auto-memory enable", None, "turn it back on")


def own(env=None):
    import dataclasses

    return [dataclasses.astuple(line)
            for line in setup.own_lines(os.environ if env is None else env)]


def test_the_list_names_the_read_of_past_sessions_and_auto_memory(settings_file):
    write_settings(settings_file, {"theme": "dark"})
    assert own() == [READING, AUTO_ON]
    write_settings(settings_file, {"autoMemoryEnabled": False})
    assert own() == [READING, AUTO_OFF]
    config.set_value("memory", old_sessions.KEY, value=False, by="test")
    assert own() == [("memory", "off", "Reading sessions from before memory was installed",
                      "moxi memory old-sessions enable", "ingest.old_sessions", None),
                     AUTO_OFF]


def test_the_list_names_auto_memory_where_claude_codes_dir_has_no_settings(settings_file):
    os.makedirs(os.path.dirname(settings_file))
    assert own() == [READING, AUTO_ON]


def test_the_list_has_no_line_for_auto_memory_without_claude_code(settings_file):
    assert own() == [READING]
    assert own(dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1")) == [READING]
    write_settings(settings_file, {"theme": "dark"})
    config.set_value("memory", "harnesses", ["codex"], by="test")
    assert own() == [READING]


@pytest.mark.parametrize("data", [{"autoMemoryEnabled": False}, {"theme": "dark"},
                                  '{"theme": "dark",'])
def test_the_list_gives_no_command_while_the_variable_keeps_auto_memory_off(settings_file,
                                                                            data):
    write_settings(settings_file, data)
    lines = own(dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1"))
    # Neither verb would turn it on, so no command is printed.
    assert lines == [READING, (
        "memory", "yours",
        "Claude Code's auto memory is off while CLAUDE_CODE_DISABLE_AUTO_MEMORY is set",
        "", None, None)]


def test_the_list_names_a_settings_file_it_cant_parse_and_gives_no_command(settings_file):
    write_settings(settings_file, '{"theme": "dark",')
    reading, auto = own()
    assert reading == READING and auto[:2] == ("memory", "yours") and auto[3:] == ("", None, None)
    assert auto[2].startswith(f"Claude Code's auto memory can't be told: {settings_file} "
                              "can't be parsed: ")


@pytest.mark.skipif(sys.platform == "win32", reason="folder modes are POSIX")
@pytest.mark.parametrize("on", [True, False], ids=["on", "off"])
def test_readable_settings_without_write_access_to_the_settings_dir(
        spawned, settings_file, person, on):
    if os.geteuid() == 0:
        pytest.skip("root can write in the folder")
    write_settings(settings_file, {"autoMemoryEnabled": on, "theme": "dark"})
    before = bytes_of(settings_file)
    settings_dir = os.path.dirname(settings_file)
    os.chmod(settings_dir, 0o500)
    try:
        mtime = os.stat(settings_dir).st_mtime_ns
        shown = person("y")
        assert run()[0] == 0
        assert shown == []
        reading, row = own()
        assert reading == READING
        assert row[:3] == (
            "memory", "yours",
            f"Claude Code's auto memory is {'on' if on else 'off'}. "
            f"The folder {os.path.realpath(settings_dir)} can't be written. "
            "Restore write access to the folder to change auto memory.",
        )
        assert row[3:] == ("", None, None)
        assert bytes_of(settings_file) == before
        assert os.stat(settings_dir).st_mtime_ns == mtime
        assert stat.S_IMODE(os.stat(settings_dir).st_mode) == 0o500
    finally:
        os.chmod(settings_dir, 0o700)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows rejects replacing a read-only file")
@pytest.mark.parametrize("on", [True, False], ids=["on", "off"])
def test_read_only_settings_on_windows(spawned, settings_file, person, on):
    write_settings(settings_file, {"autoMemoryEnabled": on, "theme": "dark"}, mode=0o444)
    before = bytes_of(settings_file)
    try:
        shown = person("y")
        assert run()[0] == 0
        assert shown == []
        reading, row = own()
        assert reading == READING
        assert row[:3] == (
            "memory", "yours",
            f"Claude Code's auto memory is {'on' if on else 'off'}. "
            f"The file {os.path.realpath(settings_file)} is read-only. "
            "Clear its read-only attribute to change auto memory.",
        )
        assert row[3:] == ("", None, None)
        assert bytes_of(settings_file) == before
    finally:
        os.chmod(settings_file, 0o644)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows rejects replacing a read-only file")
def test_a_read_only_file_in_a_writable_settings_dir_can_be_replaced(spawned, settings_file, person):
    write_settings(settings_file, {"theme": "dark"}, mode=0o444)
    assert own() == [READING, AUTO_ON]
    shown = person("y")
    assert run()[0] == 0
    assert shown == [QUESTION]
    assert own() == [READING, AUTO_OFF]
    assert stat.S_IMODE(os.stat(settings_file).st_mode) == 0o444


def test_a_config_that_cant_be_read_is_a_reason_and_no_line(settings_file):
    write_settings(settings_file, {"theme": "dark"})
    write_config("nothing = 1\n")
    with pytest.raises(config.ConfigError):
        setup.own_lines(os.environ)
    from moxi import choices

    lines, problems = choices.read(["memory"])
    assert not [line for line in lines if "auto memory" in line.words]
    assert len(problems) == 1
    assert problems[0].startswith("memory: its own entries can't be read: ")


def test_auto_memory_settings_lookup_leaves_codex_archives_alone(
        settings_file, tmp_path, monkeypatch):
    write_settings(settings_file, {"theme": "dark"})
    codex_home = tmp_path / "codex-account"
    archive = codex_home / "archived_sessions"
    archive.mkdir(parents=True)
    env = dict(os.environ, CODEX_HOME=str(codex_home))
    walk = os.walk

    def check_walk(top, *args, **kw):
        assert not os.path.samefile(top, archive), "settings lookup walked the Codex archive"
        return walk(top, *args, **kw)

    monkeypatch.setattr(os, "walk", check_walk)
    assert own(env) == [READING, AUTO_ON]
    assert setup.set_auto_memory(env, on=False) == (os.path.realpath(settings_file), True)
    out = io.StringIO()
    assert setup.teardown(out=out, env=env) == 0
    assert settings_file in out.getvalue()


def test_auto_memory_uses_the_claude_profile_from_the_given_env(settings_file, tmp_path):
    write_settings(settings_file, {"theme": "dark"})
    before = bytes_of(settings_file)
    second = tmp_path / "second-profile" / "settings.json"
    write_settings(str(second), {"autoMemoryEnabled": False})
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(second.parent))
    assert own(env) == [READING, AUTO_OFF]
    assert setup.set_auto_memory(env, on=True) == (os.path.realpath(second), True)
    assert json.loads(second.read_bytes()) == {"autoMemoryEnabled": True}
    out = io.StringIO()
    assert setup.teardown(out=out, env=env) == 0
    assert str(second) in out.getvalue()
    assert bytes_of(settings_file) == before


def test_auto_memory_explains_when_the_claude_home_cant_be_found(monkeypatch, capsys, person):
    from moxi import harnesses

    own_dir = harnesses.own_dir
    reason = "nothing places the home folder"

    def find_home(name, env):
        if name == "claude":
            raise LookupError(reason)
        return own_dir(name, env)

    monkeypatch.setattr(harnesses, "own_dir", find_home)
    shown = person("y")
    out = io.StringIO()
    assert setup.auto_memory(out, os.environ)
    assert shown == [] and reason in out.getvalue()
    reading, row = own()
    assert reading == READING and reason in row[2] and row[3:] == ("", None, None)
    code, _, err = follow(capsys, "moxi memory auto-memory disable")
    assert code == 1 and reason in err
    out = io.StringIO()
    assert setup.teardown(out=out) == 0 and reason in out.getvalue()


def test_reading_the_list_starts_nothing_and_opens_neither_index_nor_transcript(
        spawned, settings_file, monkeypatch, tmp_path):
    write_settings(settings_file, {"theme": "dark"})
    chat = T.ClaudeTranscript(api.root("claude"))
    chat.user("hello")
    chat.write()

    def opened(*args, **kw):
        pytest.fail("the list opened what it only names")

    for name in ("open_read", "writer", "current"):
        monkeypatch.setattr(index, name, opened)
    for name in ("corpus", "records", "sessions_list", "find"):
        monkeypatch.setattr(api, name, opened)
    monkeypatch.setattr(state, "connect", opened)
    before = sorted(str(path) for path in tmp_path.rglob("*"))
    assert own() == [READING, AUTO_ON]
    assert spawned == [] and sorted(str(path) for path in tmp_path.rglob("*")) == before


def test_the_core_lists_memorys_lines_through_the_announcement(settings_file):
    from moxi import choices

    from moxi_memory import module

    assert module.CHOICES == "moxi_memory.setup:own_lines"
    write_settings(settings_file, {"theme": "dark"})
    lines = [line for line in choices.listed(["memory"])
             if line.key == old_sessions.KEY or "auto memory" in line.words]
    assert [(line.state, line.words, line.change, line.label) for line in lines] == [
        ("on", "Reading your past sessions", "moxi memory old-sessions disable", None),
        ("yours", "Claude Code's auto memory is on", "moxi memory auto-memory disable",
         "turn it off")]


def memorys_rows():
    from moxi import choices

    return [(line.state, line.words, line.change) for line in choices.listed(["memory"])
            if line.key == old_sessions.KEY or "auto memory" in line.words]


def test_each_command_of_the_list_does_what_its_row_says(spawned, capsys, settings_file):
    write_settings(settings_file, {"theme": "dark"})
    first = [("on", "Reading your past sessions", "moxi memory old-sessions disable"),
             ("yours", "Claude Code's auto memory is on", "moxi memory auto-memory disable")]
    assert memorys_rows() == first
    for _, _, change in first:
        assert follow(capsys, change)[0] == 0
    assert settings.read()[old_sessions.KEY] is False
    assert json.load(open(settings_file)) == {"theme": "dark", "autoMemoryEnabled": False}
    second = [("off", "Reading sessions from before memory was installed",
               "moxi memory old-sessions enable"),
              ("yours", "Claude Code's auto memory is off", "moxi memory auto-memory enable")]
    assert memorys_rows() == second
    for _, _, change in second:
        assert follow(capsys, change)[0] == 0
    assert settings.read()[old_sessions.KEY] is True
    assert json.load(open(settings_file)) == {"theme": "dark", "autoMemoryEnabled": True}
    assert memorys_rows() == first


def test_neither_verb_turns_auto_memory_on_while_the_variable_is_set(capsys, settings_file,
                                                                     monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "1")
    write_settings(settings_file, {"autoMemoryEnabled": False})
    row = own()[1]
    assert row[2].startswith("Claude Code's auto memory is off while ") and row[3] == ""
    for verb in ("enable", "disable", "enable"):
        assert follow(capsys, f"moxi memory auto-memory {verb}")[0] == 0
        assert setup.auto_memory_on(os.environ, json.load(open(settings_file))) is False
        assert own()[1] == row


def test_the_timers_switch_is_named_for_a_person():
    spec = settings.schema().keys["ingest.timer.enabled"]
    assert spec.label == "Hourly catch-up read" and spec.line


def test_each_extra_opens_with_what_a_person_gets():
    from moxi import choices

    from moxi_memory import module

    assert {name: choices.opening(text) for name, text in module.OPTIONAL.items()} == {
        "comms": "Each agent's own recent sessions at its start",
        "connector": "Searching your past sessions in the Claude apps",
        "launcher": "Chat recall",
        "notes": "Your notes beside past sessions in a recall",
        "projects": "A project's own sessions in the Claude apps",
        "repo": "Committing and pushing a project's memory export",
        "secrets": "Redacting personal data by name",
    }


def test_teardown_leaves_the_settings_file(spawned, settings_file):
    write_settings(settings_file, {"autoMemoryEnabled": False, "theme": "dark"})
    before = open(settings_file, "rb").read()
    out = io.StringIO()
    assert setup.teardown(out=out) == 0
    assert open(settings_file, "rb").read() == before
    assert "left as they are" in out.getvalue()
    assert "set autoMemoryEnabled to true there to turn it back on" in out.getvalue()


def test_the_key_teardown_names_turns_auto_memory_back_on_in_the_file_it_names(
        spawned, settings_file, person):
    write_settings(settings_file, {"theme": "dark"})
    person("y")
    assert run()[0] == 0
    off = bytes_of(settings_file)
    out = io.StringIO()
    assert setup.teardown(out=out) == 0
    assert bytes_of(settings_file) == off       # "it stays off"
    where, key = re.search(r"Claude Code's settings \((.+)\) are left as they are\. .* set "
                           r"(\w+) to true there to turn it back on\.",
                           out.getvalue()).groups()
    data = json.load(open(where))
    assert setup.auto_memory_on(os.environ, data) is False
    write_settings(where, dict(data, **{key: True}))
    assert setup.auto_memory_on(os.environ, json.load(open(settings_file))) is True
    assert own()[1] == AUTO_ON


# -- the first full ingest ------------------------------------------------------------------

@pytest.mark.parametrize("is_there", [True, False])
def test_the_first_read_starts_without_asking(is_there, spawned, settings_file, person):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    shown = person() if is_there else []
    code, said = run()
    assert code == 0 and not shown and spawned == [["--walk", "--asked"]]
    assert "Memory started a background read of your past sessions" in said
    assert "The read sends nothing anywhere" in said and "a search may miss" in said
    assert setup.STATUS_LINE in said and old_sessions.DISABLE_LINE in said


def test_setup_starts_a_read_of_only_newer_sessions_when_set_off(spawned, settings_file,
                                                                 person):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    config.set_value("memory", old_sessions.KEY, value=False, by="test")
    shown = person()
    code, said = run()
    assert code == 0 and not shown and spawned == [["--walk", "--asked"]]
    assert "Old sessions are off: memory doesn't read sessions from before" in said
    assert "this install doesn't change that" in said and old_sessions.ENABLE_LINE in said
    assert "Memory started a background read of your newer sessions" in said
    assert old_sessions.DISABLE_LINE not in said


def test_a_child_reads_while_setup_holds_the_core_lock(monkeypatch, settings_file):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    chat = T.ClaudeTranscript(api.root("claude"))
    chat.user("look up this session")
    chat.write()

    def child(args):
        # Suppress the follow-up child. This child must see the settled time and
        # store the transcript while setup is still running under the core lock.
        program = (
            "import sys\n"
            "from moxi_memory import ingest, start\n"
            "start.spawn = lambda args: None\n"
            "raise SystemExit(ingest.main(sys.argv[1:]))\n"
        )
        assert args == ["--walk", "--asked"]
        done = subprocess.run([sys.executable, "-P", "-c", program, *args],
                              timeout=30, capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr
        return 4242

    monkeypatch.setattr(start, "spawn", child)
    with files.lock(core_lock()):
        code, said = run()
        with index.open_read() as reader:
            assert index.meta_get(reader.conn, "first_read") == "1"
            assert reader.conn.execute(
                "SELECT 1 FROM rows WHERE session_id = ?", (chat.session_id,)
            ).fetchone() is not None
    assert code == 0 and "Memory started a background read" in said


def test_a_child_that_cant_start_is_said(spawned, monkeypatch):
    def refused(*args, **kw):
        raise OSError("can't start its process")

    monkeypatch.setattr(start, "spawn", refused)
    code, said = run()
    assert code == 0 and "The first read didn't start" in said and setup.INGEST_LINE in said
    assert "Memory started" not in said


def test_the_ingest_line_starts_the_read_that_didnt_start(monkeypatch, capsys,
                                                          settings_file):
    write_settings(settings_file, {"autoMemoryEnabled": False})

    def refused(*args, **kw):
        raise OSError("can't start its process")

    monkeypatch.setattr(start, "spawn", refused)
    _, said = run()
    line = re.search(r"To start it, run (moxi .+)\.$", said, re.M).group(1)
    calls = []
    monkeypatch.setattr(start, "spawn", lambda args: calls.append(args) or 4242)
    code, out, _ = follow(capsys, line)
    assert code == 0 and len(calls) == 1 and "--walk" in calls[0]
    assert "(process 4242)" in out


def test_the_lines_that_turn_old_sessions_off_and_on_do(spawned, capsys, settings_file):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    _, said = run()
    line = re.search(r"To keep old sessions out, run (moxi .+)\.$", said, re.M).group(1)
    assert follow(capsys, line)[0] == 0 and settings.read()[old_sessions.KEY] is False
    _, said = run()
    assert "Old sessions are off: memory doesn't read sessions from before" in said
    assert "this install doesn't change that" in said
    assert settings.read()[old_sessions.KEY] is False
    assert "To keep old sessions out" not in said
    line = re.search(r"To read the old ones too: (moxi .+)$", said, re.M).group(1)
    assert follow(capsys, line)[0] == 0 and settings.read()[old_sessions.KEY] is True
    _, said = run()
    assert "Old sessions are off" not in said and "your past sessions" in said


def test_the_status_line_shows_the_read_setup_started(monkeypatch, capsys, settings_file):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    chat = T.ClaudeTranscript(api.root("claude"))
    chat.user("look up this session")
    chat.write()

    def child(args):
        # The read itself, to its end, and no child after it.
        program = (
            "import sys\n"
            "from moxi_memory import ingest, start\n"
            "start.spawn = lambda args: None\n"
            "raise SystemExit(ingest.main(sys.argv[1:]))\n"
        )
        done = subprocess.run([sys.executable, "-P", "-c", program, *args],
                              timeout=30, capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr
        return 4242

    monkeypatch.setattr(start, "spawn", child)
    code, said = run()
    assert code == 0
    line = re.search(r"To check its progress, run (moxi .+)\.$", said, re.M).group(1)
    code, out, err = follow(capsys, line)
    assert code == 0 and not err, out
    assert "nothing to search" not in out and "index: none" not in out
    assert re.search(r"^sessions: 1 ", out, re.M), out


def test_a_config_in_error_starts_no_first_ingest(spawned):
    write_config("nothing = 1\n")
    code, said = run()
    assert code == 1 and spawned == [] and "setup starts no read" in said


def listed_once():
    with index.writer() as w, contextlib.closing(w.connect()) as conn:
        index.meta_set(conn, "listed.claude", 3)


def asked_for():
    with contextlib.closing(state.connect()) as sc:
        state.ask(sc, "all")


@pytest.mark.parametrize("begin", [listed_once, asked_for])
def test_setup_resumes_a_read_that_is_no_longer_running(begin, spawned, settings_file,
                                                        person):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    begin()
    shown = person("")
    code, said = run()
    assert code == 0 and shown == [] and spawned == [["--walk", "--asked"]]
    assert "Memory started a background read of your past sessions" in said
    assert settings.read()[old_sessions.KEY] is True


def test_a_second_setup_during_a_read_does_not_start_another(spawned):
    assert run()[0] == 0
    with index.writer():
        code, said = run()
    assert code == 0 and spawned == [["--walk", "--asked"]]
    assert "A read is already running" in said


@pytest.mark.parametrize("marked", [True, False])
def test_setup_starts_the_first_read_if_a_finished_index_left_old_sessions_out(marked,
                                                                              spawned):
    with index.writer() as w, contextlib.closing(w.connect()) as conn:
        index.meta_set(conn, "first_read", 1)
        if marked:
            old_sessions.mark(conn, 1.0)
    code, said = run()
    assert code == 0
    if marked:
        assert spawned == [["--walk", "--asked"]]
        assert "Memory started a background read of your past sessions" in said
    else:
        assert spawned == []
        assert "Memory has already finished its first read of your past sessions" in said


def test_setup_asks_nothing_where_the_person_turned_old_sessions_on(spawned, settings_file,
                                                                    person):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    config.set_value("memory", old_sessions.KEY, value=True, by="test")
    shown = person("")
    code, said = run()
    assert code == 0 and shown == [] and spawned == [["--walk", "--asked"]]
    assert "Memory started a background read" in said and settings.read()[old_sessions.KEY]


def test_setup_asks_nothing_while_the_index_cant_be_read(spawned, settings_file, person):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    listed_once()
    shown = person("")
    with files.lock(index.lock_path(index.current())):
        code, said = run()
    assert code == 0 and shown == [] and spawned == []
    assert "can't tell whether the first read is done" in said
    assert settings.read()[old_sessions.KEY] is True


@pytest.mark.parametrize("is_on", [True, False])
def test_setup_asks_nothing_while_the_index_comes_from_an_export(is_on, spawned, tmp_path,
                                                                 settings_file, person):
    write_settings(settings_file, {"autoMemoryEnabled": False})
    config.set_value("memory", "import.from", str(tmp_path), by="test")
    config.set_value("memory", old_sessions.KEY, value=is_on, by="test")
    shown = person("")
    code, said = run()
    assert code == 0 and shown == [] and spawned == []
    assert f"came from the export in {tmp_path}" in said and setup.UNSET_IMPORT_LINE in said
    assert (old_sessions.ENABLE_LINE in said) is not is_on


def test_the_unset_line_lets_memory_read_transcripts_again(spawned, capsys, tmp_path,
                                                           settings_file):
    from moxi_memory import importer

    write_settings(settings_file, {"autoMemoryEnabled": False})
    config.set_value("memory", "import.from", str(tmp_path), by="test")
    _, said = run()
    assert spawned == []
    line = re.search(r"unset config import\.from \((moxi [^)]+)\)", said).group(1)
    assert follow(capsys, line)[0] == 0
    assert importer.imported_from(settings.read()) is None
    _, said = run()
    assert "came from the export" not in said and spawned == [["--walk", "--asked"]]


def test_setup_never_offers_the_fast_engine(spawned, monkeypatch):
    # Its install builds from source where no ready wheel fits; secrets' doctor offers it.
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec",
                        lambda name, *a: None if name == "re2" else real(name, *a))
    code, said = run()
    assert code == 0 and "--with re2" not in said and "fallback" not in said


def test_the_codex_client_name_is_the_one_turns_gives_codex():
    # Read from the source: importing the module needs turns' optional Codex extra.
    import ast
    import importlib.util

    spec = importlib.util.find_spec("moxi_turns.codex_ws")
    tree = ast.parse(open(spec.origin).read())
    names = [node.value.value for node in tree.body if isinstance(node, ast.Assign)
             and any(getattr(t, "id", None) == "CLIENT_NAME" for t in node.targets)]
    assert names == [setup.TURNS_CODEX_CLIENT]

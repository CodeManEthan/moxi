"""Setup and teardown: the roots and their sessions, the timer line, what memory says of
retention, the one question about Claude Code's auto memory and its write rules, the
first full ingest, and a fresh environment with no harness roots. Every Claude Code
settings file here is in the test's own home, and the person is a stand-in:
`test_install_question.py` puts the question through a real install."""

import contextlib
import io
import json
import os
import stat
import subprocess
import sys

import pytest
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


def test_the_question_is_asked_where_claude_codes_dir_exists_without_settings(
        spawned, settings_file, person):
    os.makedirs(os.path.dirname(settings_file), exist_ok=True)
    shown = person("n")
    code, said = run()
    assert code == 0 and shown == [QUESTION]
    assert not os.path.lexists(settings_file)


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
                                                                  person, monkeypatch):
    write_settings(settings_file, {"theme": "dark"})
    before = bytes_of(settings_file)

    def refused(*args, **kw):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(files, "atomic_write", refused)
    person("y")
    code, said = run()
    assert code == 1 and bytes_of(settings_file) == before
    assert f"memory: {settings_file} was not written (Permission denied)" in said
    assert "Memory started a background read" in said      # the rest of setup still ran


def test_teardown_leaves_the_settings_file(spawned, settings_file):
    write_settings(settings_file, {"autoMemoryEnabled": False, "theme": "dark"})
    before = open(settings_file, "rb").read()
    out = io.StringIO()
    assert setup.teardown(out=out) == 0
    assert open(settings_file, "rb").read() == before
    assert "left as they are" in out.getvalue()
    assert "set autoMemoryEnabled to true there to turn it back on" in out.getvalue()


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

"""Where turns places its Pi extension: setup puts the extension and its settings file in
turns' folder of Pi's global extensions folder where Pi is installed, removal takes them
out, and the doctor's row reads what is there."""

from __future__ import annotations

import json
import os
import sys

import pytest
from moxi_dev.testing import console_script

from moxi import harnesses, paths
from moxi_turns import (claude_setup, doctor, harness_setup, hookresults, pi_endpoint,
                        pi_setup)
from moxi_turns.guards import seen

SOURCE = pi_endpoint.extension_path().read_bytes()


def agent_dir():
    return harnesses.own_dir("pi")


def ext_dir():
    return pi_setup.extension_dir()


def settings_file():
    return ext_dir() / pi_endpoint.SETTINGS_FILE


@pytest.fixture
def fake_pi(tmp_path, monkeypatch):
    """A `pi` program on PATH that does nothing."""
    bin_dir = tmp_path / "pi-bin"
    bin_dir.mkdir()
    console_script(bin_dir, "pi")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return bin_dir


@pytest.fixture
def no_pi(monkeypatch):
    monkeypatch.setattr(pi_setup, "installed", lambda env=None: False)


@pytest.fixture
def some_pi(monkeypatch):
    monkeypatch.setattr(pi_setup, "installed", lambda env=None: True)


# -- installed and where -------------------------------------------------------------------


def test_installed_follows_pi_on_the_given_path(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert not pi_setup.installed({"PATH": str(empty)})
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    console_script(bin_dir, "pi")
    env = {"PATH": str(bin_dir)}
    if sys.platform == "win32":
        env["PATHEXT"] = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD")
    assert pi_setup.installed(env)


def test_installed_reads_this_process_path_without_an_env(fake_pi):
    assert pi_setup.installed()


def test_the_extension_dir_is_under_pi_coding_agent_dir_else_dot_pi_agent(tmp_path):
    env = dict(os.environ)
    assert pi_setup.extension_dir({**env, "PI_CODING_AGENT_DIR": str(tmp_path / "a")}) == \
        tmp_path / "a" / "extensions" / "moxi-turns"
    env.pop("PI_CODING_AGENT_DIR", None)
    for unset in ({}, {"PI_CODING_AGENT_DIR": ""}):
        assert pi_setup.extension_dir({**env, **unset}) == \
            paths.home(env) / ".pi" / "agent" / "extensions" / "moxi-turns"


def test_place_puts_it_where_pi_reads_a_file_url_variable(tmp_path, monkeypatch):
    agent = tmp_path / "pi agent"
    monkeypatch.setenv("PI_CODING_AGENT_DIR", agent.as_uri())
    assert pi_setup.place() == \
        f"placed the Pi extension in {agent / 'extensions' / 'moxi-turns'}"
    assert (agent / "extensions" / "moxi-turns" / "index.ts").read_bytes() == SOURCE
    assert pi_setup.is_placed()
    assert pi_setup.remove() == \
        [f"removed the Pi extension from {agent / 'extensions' / 'moxi-turns'}"]


def test_a_file_url_pi_cannot_read_places_nothing_and_fails_the_row(some_pi, monkeypatch,
                                                                    tmp_path):
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", "file:///pi/%zz")
    with pytest.raises(LookupError, match="Pi can't read PI_CODING_AGENT_DIR="):
        pi_setup.place()
    assert not pi_setup.is_placed()
    assert pi_setup.remove() == []
    found = pi_setup.row()
    assert (found.state, found.detail.startswith("Pi's agent folder can't be found")) == \
        ("fail", True)
    assert list(cwd.iterdir()) == []


# -- place and remove ------------------------------------------------------------------------


def test_place_writes_the_extension_and_its_settings_under_pi_coding_agent_dir():
    assert os.environ.get("PI_CODING_AGENT_DIR")
    said = pi_setup.place()
    assert said == f"placed the Pi extension in {ext_dir()}"
    assert ext_dir() == agent_dir() / "extensions" / "moxi-turns"
    assert (ext_dir() / "index.ts").read_bytes() == SOURCE
    data = json.loads(settings_file().read_text("utf-8"))
    assert data == {"endpoint": [str(claude_setup.endpoint_command())],
                    "guards_seen": str(seen.record_path()),
                    "hook_results": str(hookresults.harness_dir("pi"))}
    assert len(data["endpoint"]) == 1 and os.path.isabs(data["endpoint"][0])
    assert hookresults.harness_dir("pi").name == "pi"


def test_place_uses_dot_pi_agent_under_the_home_without_the_variable(monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_DIR")
    pi_setup.place()
    placed_dir = paths.home() / ".pi" / "agent" / "extensions" / "moxi-turns"
    assert (placed_dir / "index.ts").read_bytes() == SOURCE
    assert (placed_dir / pi_endpoint.SETTINGS_FILE).is_file()


def test_a_second_place_writes_nothing_and_a_changed_file_is_written_again():
    pi_setup.place()
    stamps = {name: (ext_dir() / name).stat().st_mtime_ns
              for name in ("index.ts", pi_endpoint.SETTINGS_FILE)}
    assert pi_setup.place() == f"the Pi extension is in place in {ext_dir()}"
    assert stamps == {name: (ext_dir() / name).stat().st_mtime_ns for name in stamps}
    with open(ext_dir() / "index.ts", "a") as fh:
        fh.write("// edited\n")
    assert pi_setup.place().startswith("placed")
    assert (ext_dir() / "index.ts").read_bytes() == SOURCE
    settings_file().write_text(json.dumps({"endpoint": ["/elsewhere/moxi-turns-endpoint"]}))
    assert pi_setup.place().startswith("placed")
    assert json.loads(settings_file().read_text())["endpoint"] == \
        [str(claude_setup.endpoint_command())]


def test_place_with_no_endpoint_command_raises_a_clear_error(monkeypatch):
    def missing(env=None):
        raise claude_setup.SetupError("no moxi-turns-endpoint in this environment")

    monkeypatch.setattr(claude_setup, "endpoint_command", missing)
    with pytest.raises(claude_setup.SetupError, match="moxi-turns-endpoint"):
        pi_setup.place()
    assert not ext_dir().exists()


def test_remove_takes_both_files_and_the_empty_dir_and_leaves_the_rest():
    other = agent_dir() / "extensions" / "theirs"
    other.mkdir(parents=True)
    (other / "index.ts").write_text("export default () => {}\n")
    pi_setup.place()
    assert pi_setup.remove() == [f"removed the Pi extension from {ext_dir()}"]
    assert not ext_dir().exists()
    assert sorted(p.name for p in (agent_dir() / "extensions").iterdir()) == ["theirs"]
    assert (other / "index.ts").is_file()


def test_remove_keeps_the_dir_while_a_persons_file_is_in_it():
    pi_setup.place()
    (ext_dir() / "notes.md").write_text("mine\n")
    assert pi_setup.remove() == [f"removed the Pi extension from {ext_dir()}"]
    assert sorted(p.name for p in ext_dir().iterdir()) == ["notes.md"]


def test_remove_with_nothing_placed_does_nothing():
    assert pi_setup.remove() == []
    assert not agent_dir().exists()


def test_remove_works_with_pi_not_installed(no_pi):
    pi_setup.place()
    assert pi_setup.remove() != []
    assert not pi_setup.is_placed()


# -- setup and teardown ----------------------------------------------------------------------


def test_setup_without_pi_skips_its_step_and_makes_no_pi_dir(no_pi, capsys):
    assert not agent_dir().exists()
    assert harness_setup.setup() == 0
    assert f"turns: {pi_setup.SKIPPED}" in capsys.readouterr().out
    assert "moxi install turns again once Pi is installed" in pi_setup.SKIPPED
    assert not agent_dir().exists()


def test_setup_places_it_where_pi_is_and_teardown_takes_it_out(fake_pi, capsys):
    assert pi_setup.installed()
    assert harness_setup.setup() == 0, capsys.readouterr()
    assert f"turns: placed the Pi extension in {ext_dir()}" in capsys.readouterr().out
    assert (ext_dir() / "index.ts").read_bytes() == SOURCE
    assert harness_setup.teardown() == 0, capsys.readouterr()
    assert f"turns: removed the Pi extension from {ext_dir()}" in capsys.readouterr().out
    assert not ext_dir().exists()


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="needs POSIX modes that bind a non-root user")
def test_setup_that_cannot_place_the_extension_says_why_and_fails(some_pi, monkeypatch,
                                                                    capsys):
    from moxi_turns import codex_user, opencode, opencode_plugin

    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: None)
    agent_dir().mkdir(parents=True)
    agent_dir().chmod(0o500)
    try:
        assert harness_setup.setup() == 1
    finally:
        agent_dir().chmod(0o700)
    out, err = capsys.readouterr()
    assert "cannot place the Pi extension" in err
    assert ("Until it is placed, a Pi run you start by hand runs unguarded (a Moxi launch "
            "still loads the extension with -e)") in err
    # The steps before it ran.
    assert f"turns: {codex_user.SKIPPED}" in out
    assert f"turns: {opencode_plugin.SKIPPED}" in out
    assert not ext_dir().exists()


def test_setup_with_no_endpoint_command_fails_the_step(some_pi, monkeypatch, capsys):
    def missing(env=None):
        raise claude_setup.SetupError("no moxi-turns-endpoint in this environment")

    monkeypatch.setattr(claude_setup, "endpoint_command", missing)
    monkeypatch.setattr(claude_setup, "setup", lambda: 0)
    assert harness_setup.setup() == 1
    assert "cannot place the Pi extension: no moxi-turns-endpoint" in capsys.readouterr().err


def test_teardown_that_cannot_remove_it_stops_the_uninstall(monkeypatch, capsys):
    def refuse(env=None):
        raise PermissionError("not allowed")

    monkeypatch.setattr(pi_setup, "remove", refuse)
    called = []
    monkeypatch.setattr(claude_setup, "teardown", lambda: called.append(1) or 0)
    assert harness_setup.teardown() == 1
    assert "moxi uninstall turns --skip-teardown" in capsys.readouterr().err
    assert called == []


# -- the doctor --------------------------------------------------------------------------------


def _remedy(row, problem, words, command="moxi install turns"):
    """The row's sentence, and the command when one repairs it."""
    whole = words if command is None else f"{words}. Run: {command}"
    assert (row.problem, row.fix_words, row.fix_command, row.fix) == (
        problem, words, command, whole), row


def test_the_row_is_off_with_no_extension_and_no_pi(no_pi):
    row = pi_setup.row()
    assert (row.name, row.state, row.fix) == (pi_setup.ROW, "off", None)
    assert row.detail.startswith(pi_setup.NOT_INSTALLED)
    assert pi_setup.ROW not in ("Pi extension", "Pi")


def test_an_extension_left_from_before_reads_off_while_pi_is_not_installed(no_pi):
    pi_setup.place()
    row = pi_setup.row()
    assert (row.state, row.fix) == ("off", None), row
    assert row.detail.startswith(pi_setup.NOT_INSTALLED)
    assert "from before" in row.detail and str(ext_dir()) in row.detail


def test_the_row_fails_on_a_missing_extension_where_pi_is(some_pi):
    row = pi_setup.row()
    assert row.state == "fail", row
    _remedy(row, "Turns' Pi extension is missing or cannot be read, so a hand-typed Pi run has no guards",
            "Install turns again so it places the Pi extension")
    assert str(ext_dir()) in row.detail
    assert "Pi runs hand-typed sessions without turns' guards" in row.detail
    assert "-e" in row.detail


def test_the_row_fails_on_a_placed_file_that_differs(some_pi):
    pi_setup.place()
    with open(ext_dir() / "index.ts", "a") as fh:
        fh.write("// edited\n")
    row = pi_setup.row()
    assert row.state == "fail", row
    _remedy(row, "The placed Pi extension is not the copy this turns ships",
            "Install turns again so it replaces the Pi extension")
    assert "differs" in row.detail


@pytest.mark.parametrize("settings", [None, "not json", {"endpoint": []},
                                      {"endpoint": ["moxi-turns-endpoint"]},
                                      {"endpoint": [os.path.abspath("/no/such/endpoint")]}],
                         ids=["none", "garbled", "no command", "relative", "gone"])
def test_the_row_fails_when_the_settings_name_no_endpoint_it_can_start(settings, some_pi):
    pi_setup.place()
    if settings is None:
        settings_file().unlink()
    else:
        settings_file().write_text(settings if isinstance(settings, str)
                                   else json.dumps(settings))
    row = pi_setup.row()
    assert row.state == "fail", row
    assert "only the guards' stand-in holds" in row.detail
    if settings is not None and isinstance(settings, dict) and settings["endpoint"] \
            and os.path.isabs(settings["endpoint"][0]):
        assert "isn't there" in row.detail
        _remedy(row, "The program turns' Pi extension starts is not there, so a "
                "hand-typed Pi run goes without turns",
                "Install turns again so its Pi extension starts the right program; "
                "if claude.endpoint is set, correct it first")
    else:
        assert "doesn't name an absolute endpoint command" in row.detail
        _remedy(row, "Turns' Pi extension has no program to start, so a hand-typed "
                "Pi run goes without turns",
                "Install turns again so its Pi extension starts the right program")


def test_the_row_warns_on_another_environments_command_or_record(some_pi, tmp_path):
    pi_setup.place()
    data = json.loads(settings_file().read_text())
    other = tmp_path / "other-endpoint"
    other.write_text("")
    settings_file().write_text(json.dumps({**data, "endpoint": [str(other)]}))
    row = pi_setup.row()
    assert row.state == "warn", row
    assert f"another environment's endpoint command ({other})" in row.detail
    _remedy(row, "Turns' Pi extension starts a different command than this install of turns would",
            "Install turns again so it rewrites the Pi extension settings")
    settings_file().write_text(json.dumps({**data, "endpoint": [str(other)], "guards_seen": None}))
    row = pi_setup.row()
    assert row.state == "warn", row
    _remedy(row, "The settings of turns' Pi extension do not match this install of turns",
            "Install turns again so it rewrites the Pi extension settings")
    settings_file().write_text(json.dumps({**data, "guards_seen": str(tmp_path / "x.json")}))
    row = pi_setup.row()
    assert row.state == "warn", row
    assert row.detail == "its settings name another record of the last guard table"
    _remedy(row, "Turns' Pi extension does not name the file where turns notes which guards are on",
            "Install turns again so it rewrites the Pi extension settings")


def test_the_row_passes_on_what_setup_placed(some_pi):
    pi_setup.place()
    row = pi_setup.row()
    assert row.state == "ok", row
    assert row.problem is None and row.fix is None
    assert row.detail == (f"in {ext_dir()}; every Pi run loads it but one started with "
                          "--no-extensions")


def test_the_doctor_shows_the_row_after_pi_endpoints(some_pi):
    assert doctor.ADAPTER_ROWS.index("moxi_turns.pi_setup:rows") == \
        doctor.ADAPTER_ROWS.index("moxi_turns.pi_endpoint:rows") + 1
    assert [row.name for row in pi_setup.rows()] == [pi_setup.ROW]

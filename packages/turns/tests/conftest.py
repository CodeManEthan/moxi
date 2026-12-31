"""Shared fixtures: a short runtime root (AF_UNIX paths stop at 108 bytes), a config home
a test can write to, an endpoint driven by the fake harness, and a stand-in `claude`.

Every test runs inside the kit's fence (the package's root `conftest.py`), which empties
the environment (`MOXI_TURNS_COMMANDS` and the rest) and points every home into tmp. On top
of it, every test finds the stand-in `claude` first on PATH and turns' data and config
homes in its own tmp, so a test that reads Claude Code's state through turns' code (the
page server's reach among them) reaches only the stand-in and finds no placed copy but one
the test made."""

from __future__ import annotations

import dataclasses
import itertools
import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest
from moxi.paths import windows_dirs
from moxi_dev.testing import console_script, short_dir, short_root, started_env

from fake_harness import FakeHarness
from moxi_turns import listeners
from moxi_turns.endpoint import Endpoint


@pytest.fixture(autouse=True)
def no_installed_listeners(monkeypatch):
    """The listener group reads empty, so no installed module's listener runs in a test.

    The workspace installs modules (usage, comms and the rest) whose listeners keep their
    own stores, and an endpoint built without a registry would load them. A listener call
    can outlive the test that started it, and it finds its store from the environment of
    the moment: past the test's end that is the real one. A test that wants rows passes a
    registry, or sets `moxi.modules.extensions` itself."""
    from moxi import modules
    from moxi_turns import listeners

    real = modules.extensions
    monkeypatch.setattr(modules, "extensions",
                        lambda group: [] if group == listeners.GROUP else real(group))
    # No installed module's announced start line joins a test's start either.
    monkeypatch.setattr(listeners, "announced_lines", dict)


@pytest.fixture(autouse=True)
def only_turns_guards(monkeypatch, no_installed_listeners):
    """The guard group reads turns' own entry alone, so no installed module's guard joins
    a test's table. The workspace installs modules whose guards are on by default where
    another module is installed (the launcher's wake guard, with cache), and a test reads
    the table it builds. A test that wants another module's guard passes `entries`, or
    sets `moxi.modules.extensions` itself."""
    from moxi import modules
    from moxi_turns import guards

    real = modules.extensions
    monkeypatch.setattr(modules, "extensions", lambda group: (
        [e for e in real(group) if e.name == "turns"] if group == guards.GROUP
        else real(group)))


@pytest.fixture(autouse=True)
def codex_not_asked(monkeypatch):
    """The doctor's Codex hook row finds no Codex program, so no test starts the `codex`
    the machine has on PATH. A test that wants one sets `codex_user.find_program`."""
    from moxi_turns import codex_user

    monkeypatch.setattr(codex_user, "find_program", lambda env=None: None)


@pytest.fixture(autouse=True)
def codex_version_not_read(monkeypatch):
    """Where a test stands Windows in, the Codex host's refusal reads no version: no test
    starts the `codex` the machine has, and none starts with a read or Winsock's answer
    kept from another. A test that wants a read sets `codex_host._version_output`."""
    from moxi_turns import codex_host

    monkeypatch.setattr(codex_host, "_version_output", lambda argv, env: None)
    monkeypatch.setattr(codex_host, "_VERSIONS", {})
    codex_host._has_unix_sockets.cache_clear()
    yield
    codex_host._has_unix_sockets.cache_clear()


@pytest.fixture(autouse=True)
def grok_not_found(monkeypatch):
    """turns finds no Grok program, so no test starts the `grok` the machine has on PATH
    or in its Grok folder. A test that wants one sets `grok_user.find_program`."""
    from moxi_turns import grok_user

    monkeypatch.setattr(grok_user, "find_program", lambda env=None: None)


@pytest.fixture(autouse=True)
def no_launcher_stamp(monkeypatch):
    """No test runs as a session the launcher stamped, though the suite may itself be run
    by one, so a Codex table has its plain-shell check only where a test sets the
    stamp."""
    monkeypatch.delenv("MOXI_LAUNCHER_REQUEST", raising=False)


@pytest.fixture(autouse=True)
def state_home(monkeypatch, tmp_path_factory):
    """Every test keeps turns' state (the hook times among it) in a folder of its own."""
    root = tmp_path_factory.mktemp("state")
    monkeypatch.setenv("MOXI_TURNS_STATE_HOME", str(root))
    return root


#: The stand-in `claude`: it logs each call's arguments and answers the calls turns makes
#: from files in `$FAKE_CLAUDE_DIR`.
FAKE_CLAUDE = """\
import os, sys
said = " ".join(sys.argv[1:])
state = os.environ["FAKE_CLAUDE_DIR"]
with open(os.path.join(state, "log"), "a", encoding="utf-8") as log:
    log.write(said + "\\n")
answers = {"plugin marketplace list --json": "markets.json",
           "plugin list --json": "plugins.json"}
if said == "--version":
    print(os.environ["FAKE_CLAUDE_VERSION"] + " (Claude Code)")
elif said in answers:
    with open(os.path.join(state, answers[said]), encoding="utf-8") as answer:
        sys.stdout.write(answer.read())
"""


@pytest.fixture(autouse=True)
def stub_claude(monkeypatch, tmp_path_factory):
    """The stand-in `claude` first on PATH, its files and log in the test's own folder,
    and turns' data and config homes in tmp. Returns the folder of its files."""
    root = tmp_path_factory.mktemp("claude-stub")
    bin_dir = root / "bin"
    bin_dir.mkdir()
    console_script(bin_dir, "claude", FAKE_CLAUDE)
    state = root / "state"
    state.mkdir()
    (state / "markets.json").write_text("[]")
    (state / "plugins.json").write_text("[]")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CLAUDE_DIR", str(state))
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", "2.1.296")
    monkeypatch.setenv("MOXI_TURNS_DATA_HOME", str(root / "data"))
    monkeypatch.setenv("MOXI_TURNS_CONFIG_HOME", str(root / "config"))
    return state


#: The names of the runtime roots made in `long_temp_root`, each used once: a process a
#: test left running can hold its root's files open past the test on Windows.
_ROOT_NUMBERS = itertools.count()

#: A Codex app-server's socket under a runtime root, its nonce made up.
_CODEX_SOCKET = os.path.join("turns", "v2", "codex-" + "x" * 12, "codex-app.sock")


@pytest.fixture(scope="session")
def long_temp_root():
    """None where Codex's socket fits under `turns_env`'s root in the run's own short
    directory: always off Windows, and on Windows with the account's usual temp directory.
    Else a short directory in the account's local temp directory, for the runtime roots of
    a run whose `TEMP` is too long for the 107 bytes that socket's path may take. It is
    made here, outside every test's fence, and removed when the session ends."""
    from moxi_turns import unix_link

    usual = os.path.realpath(short_root())
    # The test's own short directory and `turns_env`'s, one character each.
    if unix_link.refusal(os.path.join(usual, "x", "t", _CODEX_SOCKET)) is None:
        yield None
        return
    local_temp_dir = Path(windows_dirs(started_env())[1]) / "Temp"
    with short_dir("m", root=local_temp_dir) as where:
        yield where


@pytest.fixture
def turns_env(monkeypatch, long_temp_root):
    """The test's runtime root, a new folder in the test's short directory, and its config
    home in it, so every socket under it keeps one short length whatever pytest's temp
    root or a run's counter make of their own paths. On Windows the short directory is in
    the user's profile, and Codex's socket path may take 107 bytes: with this folder's
    one-character name, and nothing between it and turns' own folders, a user name of 20
    characters fits, the longest Windows gives a local account. Where the run's `TEMP` is
    too long for that, the root is in `long_temp_root`."""
    if long_temp_root is None:
        root = Path(short_root()) / "t"
    else:
        root = long_temp_root / str(next(_ROOT_NUMBERS))
    root.mkdir(mode=0o700)
    (root / "cfg").mkdir()
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(root))
    monkeypatch.setenv("MOXI_TURNS_CONFIG_HOME", str(root / "cfg"))
    yield root
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def short_runtime(turns_env, monkeypatch):
    """A runtime root short enough that every internal socket fits in its endpoint's
    directory. pytest's own root can be long enough under many workers to push the
    longest of them past the core's limit, so a test that needs them in place uses this."""
    root = Path(tempfile.mkdtemp(prefix="mt"))
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(root / "rt"))
    yield root / "rt"
    shutil.rmtree(root, ignore_errors=True)


#: How long a test's cleanup waits for an endpoint to finish ending.
END_WAIT = 30.0


def end_endpoint(ep) -> None:
    """Stop `ep` and wait until it has ended. An endpoint that ended on its own thread
    (its server or session went) may still be telling its listeners `gone` when the test
    is done with it, and a second `stop` returns at once, so the cleanup waits for the
    first to finish: a listener left running past the test runs in the next test's
    environment, or in the real one between tests."""
    ep.stop("the test ended")
    assert ep.wait_closed(END_WAIT), "the endpoint did not finish ending"


def bare(value):
    """A delivery's value without the delivery id and the ref it echoes."""
    return dataclasses.replace(value, delivery=None, ref=None)


def opener(event):
    """The id of the delivery that opened a `TurnStarted` or `TurnEnded`'s turn, or None
    for the person's own turn (and for any other event)."""
    for entry in getattr(event, "deliveries", ()):
        if entry.how == "opened":
            return entry.id
    return None


#: A guard file of a person's own that covers Codex's shell tool.
SHELL_GUARD = ('[[guard]]\nname = "shell"\ndeny = "not this one"\n'
               '[guard.calls]\ncodex = ["Bash"]\n')


def write_config(root: Path, text: str) -> None:
    (root / "cfg" / "turns").mkdir(parents=True, exist_ok=True)
    (root / "cfg" / "turns" / "config.toml").write_text(text)


@pytest.fixture
def make_endpoint(turns_env):
    made = []

    def make(harness=None, *, registry=None, session_id="s-1", env=None):
        harness = harness or FakeHarness()
        ep = Endpoint(harness, registry=registry or listeners.Registry(),
                      session_id=session_id, env=env)
        made.append(ep.open())
        return ep, harness

    yield make
    for ep in made:
        end_endpoint(ep)


@pytest.fixture(autouse=True)
def claude_root(monkeypatch, tmp_path_factory):
    """Every test sees a folder marketplace of its own, never the package's: a test run in
    an environment whose sessions load the plugin must not rewrite that environment's
    `endpoint.json`."""
    from moxi_turns import claude_setup

    root = tmp_path_factory.mktemp("claude")
    (root / ".claude-plugin").mkdir()
    (root / ".claude-plugin" / "marketplace.json").write_text(json.dumps({
        "name": "moxi-turns",
        "plugins": [{"name": "moxi-turns", "source": "./moxi-turns"},
                    {"name": "moxi-turns-gate", "source": "./moxi-turns-gate"},
                    {"name": "moxi-turns-previous", "source": "./moxi-turns-previous"}]}))
    for name in ("moxi-turns", "moxi-turns-gate", "moxi-turns-previous"):
        (root / name / ".claude-plugin").mkdir(parents=True)
        (root / name / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": name, "version": "0.1.0"}))
    monkeypatch.setattr(claude_setup, "claude_root", lambda: root)
    return root

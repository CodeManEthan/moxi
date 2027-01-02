"""Test rig: everything runs in tmp dirs via comms' root overrides.

Nothing here touches a real HOME directory, and nothing touches a real record: the
record is the in-process mock, which is also the record.

The rig runs on TWO backends. The
`backend` fixture answers `mock` everywhere by default, and the suites named in
`BOTH_BACKENDS` below run every rig-using test twice, once against the mock and once
against a real `comms.db` under the tmp STATE root. The mock stays the default and the
in-memory double; `local` is there so the seam's second real implementation is
exercised by the same tests, not by a parallel set of its own.

Every test runs inside the kit's fence (the package's root `conftest.py`): an emptied
environment with HOME, the XDG homes, the harness homes and every module's home in tmp,
no write outside tmp and no connect off the machine or to a socket outside tmp. On top of
that, the `env` fixture points `MOXI_COMMS_HOME` at a tmp home of comms' own, so the
config file, the record, the store and every path read stay inside tmp. A test that
needs settings writes its own config file with `write_config(env, text)`.

The names in fixtures (`planner`, `reviewer`, `lead`, `proj-a`, `console@acme`) are
placeholders.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
import types
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from moxi_comms import cli, config, machine_line, reserved, tokens as tokens_mod
from moxi_comms import scoped as scoped_mod
from moxi_comms.adapters.claude_shim import ACTIVITY_METHODS, ClaudeShim
from moxi_comms.claimfile import HOLDS
from moxi_comms.claimhold import CLAIM_SOCKET_ENV, ClaimServer
from moxi_comms.client import DaemonError
from moxi_comms.daemon import Daemon
from moxi_comms.local_record import LocalRecord
from moxi_comms.membership import SELF, root_of
from moxi_comms.mock_record import MockRecord
from moxi_comms.paths import daemon_socket, comms_db, tokens_dir
from moxi_comms.provision import NAMES, provision
from moxi_comms.scoping import is_auto_name, project_key
from moxi_comms.sender import MalformedStamp, SenderIdentity, sender_from_env
from moxi_comms.tokens import TokenStore
from moxi_dev.testing import PROC_WAIT_S


class FakeClock:
    """Injectable clock. Starts at wall time so record timestamps stay comparable."""

    def __init__(self, t: float | None = None):
        self.t = time.time() if t is None else t

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


def write_config(env, text: str) -> Path:
    """Write `text` as comms' config file under the roots `env` names, and return its path.

    `env` is the mapping the code under test reads (None: the process environment, which
    the `env` fixture has pointed at the test's tmp home). The file is replaced whole, a
    new inode each time, so moxi.config's cache sees every write.
    """
    path = config.config_path(env if env is not None else os.environ)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".config-", suffix=".toml")
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return path


def same_history_lines(text: str, out: str) -> bool:
    """The MCP text and verb lines agree apart from their different time forms."""
    def drop(line: str) -> str:
        fields = line.split("  ", 2)
        return (f"{fields[0]}  <stamp>  {fields[2]}"
                if len(fields) == 3 and fields[0].isdigit() else line)

    return [drop(line) for line in text.splitlines()] == [
        drop(line) for line in out.splitlines()]


#: The mark of a test of the token store's POSIX modes (0600 files in 0700 directories).
POSIX_MODES = pytest.mark.skipif(
    sys.platform == "win32",
    reason="file mode bits mean nothing on Windows, where the token store's rule is the "
           "owner and the access list, which have tests of their own")

#: Whether a test checks a file's POSIX mode bits. On Windows they mean nothing (`os.chmod`
#: sets only the read-only flag), so a test that also checks other things skips only its
#: mode-bit assertion there and runs the rest.
CHECKS_MODE_BITS = sys.platform != "win32"

#: The mark of a Windows twin of a POSIX-mode test: it widens a path's access list with
#: `widen_to_everyone`, which only Windows has.
WINDOWS_ACL = pytest.mark.skipif(
    sys.platform != "win32",
    reason="an access list widened with icacls is Windows's; Linux and macOS widen a "
           "mode in the POSIX-mode test this one twins")


def widen_to_everyone(path: Path) -> None:
    """Grant Everyone read on `path` (Windows, through icacls), passed on to what a folder
    holds: the access list's form of a mode wider than 0600 or 0700."""
    import subprocess

    grant = "*S-1-1-0:(OI)(CI)R" if Path(path).is_dir() else "*S-1-1-0:R"
    subprocess.run(["icacls", str(path), "/grant", grant], check=True, capture_output=True)

#: The mark of a test that runs a wrapper's launch or an adapter's watch of its harness.
#: The Claude and Codex wrappers fork their adapter (`os.fork`), so neither launches
#: that way on Windows.
LAUNCHES = pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows: the wrappers fork their adapter (os.fork), which Windows lacks, so "
           "no forked launch runs there")

class WrapperHandle:
    """A stand-in for an adapter's `moxi.proc.Handle` on its wrapper: it reads ended once
    `gone` is set (`WrapperHandle(ended=True)` starts ended)."""

    def __init__(self, *, ended: bool = False):
        self.gone = threading.Event()
        if ended:
            self.gone.set()

    def wait(self, timeout_s=None) -> bool:
        return self.gone.wait(timeout_s)

    def ended(self) -> bool:
        return self.gone.is_set()

    def close(self) -> None:
        pass


class StartFails:
    """A stand-in for an adapter whose start raises `cause`, for a wrapper's `serve`: it
    has what `serve` sets and reads before the start, and `HARNESS`."""

    def __init__(self, cause: BaseException, *, harness: str = "", qualified="planner@proj-a"):
        self.cause, self.HARNESS = cause, harness
        self.agent = types.SimpleNamespace(qualified=qualified)
        self.tool_token = object()
        self.exit_requested = threading.Event()
        self.stopped = False

    def start(self) -> None:
        raise self.cause

    def stop(self) -> None:
        self.stopped = True


def startup_failure_logged(caplog, adapter: StartFails) -> list[str]:
    """The lines `serve` logged for `adapter`'s failed start, after checking they came
    from the wrappers' shared logger, which names no harness."""
    lines = [r for r in caplog.records if "failed during startup" in r.getMessage()]
    assert [r.name for r in lines] == ["comms.wrapper"], caplog.text
    assert adapter.stopped
    return [r.getMessage() for r in lines]


#: The mark of a test that makes a Unix socket of its own (a 0.2 daemon or holder, a
#: stale socket file). Python has no `AF_UNIX` on Windows, where comms' sockets are
#: named pipes.
UNIX_SOCKETS = pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows: Python has no AF_UNIX there, and comms' sockets there are named "
           "pipes, which leave no file")


@pytest.fixture
def profile(fence) -> Path:
    """A directory of the test's own inside its profile (the fence's home, `USERPROFILE`
    on Windows). A test whose store is read back makes it here."""
    return fence.profile_dir("profile")


@pytest.fixture(autouse=True)
def env(monkeypatch, profile, fence):
    """All five roots under tmp. RUNTIME gets a SHORT path (unix socket name limit).

    The fence has already emptied the environment, so no variable of the session running
    the suite reaches a test: not its comms sockets or launch stamps, which would let a
    test that pointed at nothing find the real daemon, not its token store or operator
    lane, and not a variable that overrides a config key. `MOXI_COMMS_HOME` collapses the
    roots under a tmp home of comms' own, in the test's profile (`profile`), so a test can
    see that comms wrote nothing there and the token store under it is inside the profile;
    the device and the runtime directory are set beside it.
    Both temp directories below are in the fence's short directory, which goes with it.
    The runtime directory is one character under the short directory. The Codex
    host's app-server socket adds ``turns/v2/codex-<12>/codex-app.sock`` (43
    bytes) after that name. On Windows the short directory is
    ``C:\\Users\\<name>\\AppData\\Local\\Temp\\mx-<6>\\<run>\\<test>``, 62 bytes
    for a name of 20 letters, so the socket is 62 + 2 + 43 = 107 and stays
    under the 108 the host refuses.
    """
    runtime = fence.short / "r"
    runtime.mkdir(mode=0o700)
    home = profile / "comms-home"
    monkeypatch.setenv("MOXI_COMMS_HOME", str(home))
    monkeypatch.setenv("MOXI_COMMS_DEVICE", "testbox")
    monkeypatch.setenv("MOXI_COMMS_RUNTIME_DIR", str(runtime))
    # A socket path too long for its directory falls back to the core's short path:
    # this test's own, never the machine's shared one.
    from moxi import paths as moxi_paths
    monkeypatch.setattr(moxi_paths, "_SHORT_ROOT", str(runtime))
    # Sends write no expiry unless a test asks for one, so line zero reads as the
    # tests that pin it expect; the expiry tests set it back.
    monkeypatch.setenv("MOXI_COMMS_DELIVERY_EXPIRY", "never")
    # RUNTIME/comms exists, as a login's runtime directory does: a rig's fake daemon
    # binds in it directly.
    (runtime / "comms").mkdir()
    # turns' roots too: a Claude adapter looks for endpoints under RUNTIME/turns, and
    # turns' library sweeps dead endpoints there, so neither may reach the box's own.
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("MOXI_TURNS_CONFIG_HOME", str(home / "config"))
    # The credential chain's keychain step: never the user's own keychain. keyring's null
    # backend is "no usable keychain", so every chain falls to the store under tmp; a
    # test that wants a keychain hands the chain a fake backend of its own. The variable
    # covers a child process, the setting this one.
    import keyring
    import keyring.backends.null
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    monkeypatch.setattr(keyring.core, "_keyring_backend", keyring.backends.null.Keyring())
    # The cache clock (cold-sends). Every reader's root and every shim's reported root
    # are under tmp: `CLAUDE_CONFIG_DIR` is what a shim reports its session's transcripts
    # under and where the reader finds them (`projects/` in it). Outside `tmp_path`,
    # which some suites assert holds nothing they did not write. cache's and sessions'
    # homes, which comms' seam reads through, are the fence's.
    claude_home = Path(tempfile.mkdtemp(prefix="cmx-claude", dir=fence.short))
    (claude_home / "projects").mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))


@pytest.fixture
def turns_plugins(tmp_path) -> Path:
    """turns' Claude plugins' folder, as its launch additions name it through its API:
    the folder that holds the runner's and the gate's. A launch reads it and writes
    nothing there."""
    plugin_dirs = [Path(word) for word in turns_plugin_words(tmp_path).split()[1::2]]
    # The runner and the gate, and /previous's plugin where this Claude Code has panes.
    assert len(plugin_dirs) in (2, 3), plugin_dirs
    assert len({plugin_dir.parent for plugin_dir in plugin_dirs}) == 1, plugin_dirs
    return plugin_dirs[0].parent


def turns_plugin_words(cwd) -> str:
    """The `--plugin-dir` words turns' launch additions give a Claude launch from `cwd`
    with this process's environment, joined as a launch line prints them."""
    import moxi_turns

    words = moxi_turns.launch_additions("claude", cwd=cwd, env=dict(os.environ)).argv
    return " ".join(f"--plugin-dir {words[i + 1]}" for i, word in enumerate(words)
                    if word == "--plugin-dir")


def files_under(root_dir: Path) -> dict:
    """Every file under `folder`, with its size and modification time."""
    return {path: (path.stat().st_size, path.stat().st_mtime_ns)
            for path in sorted(root_dir.rglob("*"))}


#: The reserve step's own read of the modules installed, before `installs` scopes it.
_DECLARED_NAMES = reserved.declared_names
#: comms' own read of the words modules declare for scoped senders, kept before any
#: test scopes it.
_SCOPED_LOAD = scoped_mod.load


@pytest.fixture(autouse=True)
def unit_read(monkeypatch):
    """comms' socket unit as a failed bind reads it: `unknown`, never the real user
    manager. A test that wants another state sets `unit_read.state`, or hands `take` its
    own `unit_state`. `unit_read.asked` counts the reads."""
    from moxi_comms.mcp import listen

    class Read:
        state = "unknown"
        asked = 0

        def __call__(self, *args, **kwargs) -> str:
            self.asked += 1
            return self.state

    read = Read()
    monkeypatch.setattr(listen, "socket_unit_state", read)
    return read


@pytest.fixture(autouse=True)
def installs(monkeypatch) -> set:
    """The modules whose declared names comms' reserve step sees in this test: none,
    unless the test adds one.

    The workspace installs every module together, so the reserve step would otherwise
    find each one's `RESERVED_NAMES` (the launcher's `console`, say) in every test, and a
    test that inserts its own row for such a name, or counts the standing names, would
    meet it. A test that installs a module says so by adding its name to the set; a test
    that fakes the core's scan adds the fakes' names. The `whole_workspace` fixture lets
    the reserve step see every module installed. A daemon run in a child process takes
    the same view from `RESERVED_NONE_PATCH`. The words modules declare for scoped
    senders are scoped the same way: memory's `subconscious`, say, is seen only where the
    test adds memory."""
    seen: set = set()

    def scoped(gone=None):
        return {m: n for m, n in _DECLARED_NAMES(gone).items() if m in seen}

    def words(gone=None, **kwargs):
        found = _SCOPED_LOAD(gone, **kwargs)
        if kwargs.get("entries") is not None or kwargs.get("found") is not None:
            return found
        found.words = {m: w for m, w in found.words.items() if m in seen}
        found.broken = [b for b in found.broken if b.module in seen]
        found.kept &= {b.word for b in found.broken}
        return found

    monkeypatch.setattr(reserved, "declared_names", scoped)
    monkeypatch.setattr(scoped_mod, "load", words)
    return seen


@pytest.fixture
def whole_workspace(installs, monkeypatch) -> None:
    """The reserve step sees every module this environment installs, as a real install
    has it."""
    monkeypatch.setattr(reserved, "declared_names", _DECLARED_NAMES)
    monkeypatch.setattr(scoped_mod, "load", _SCOPED_LOAD)


#: The entry-point group turns reads launch additions from.
ADDITIONS_GROUP = "moxi.turns.additions"


@pytest.fixture(autouse=True)
def only_comms_additions(monkeypatch) -> None:
    """turns' launch additions in this test come from comms alone.

    The workspace installs every module together, so a launch would otherwise also carry
    what any other installed module contributes (memory's tool permissions, say), and a
    test that reads a launch line word by word would meet them."""
    from moxi import modules

    real = modules.extensions

    def extensions(group, *args, **kwargs):
        found = real(group, *args, **kwargs)
        if group != ADDITIONS_GROUP:
            return found
        return [e for e in found if e.name == "comms"]

    monkeypatch.setattr(modules, "extensions", extensions)


@pytest.fixture(autouse=True)
def no_asks_provider(monkeypatch) -> None:
    """No module answers `moxi.comms.asks` in this test unless it plugs one in.

    The workspace installs every module together, so a module that keeps questions would
    otherwise gate every message to a person that wants an answer, and teach its line in
    every context block. A test that wants a provider patches `asks._entries` itself."""
    from moxi_comms import asks

    monkeypatch.setattr(asks, "_entries", list)
    monkeypatch.setattr(asks, "_found", [])


@pytest.fixture(autouse=True)
def no_hold_lines(monkeypatch) -> None:
    """A send in this test asks no `moxi.comms.hold_lines` entry, unless the test gives
    its own.

    The workspace installs every module together, so a cold send would otherwise ask the
    launcher's entry, which reads the launch log of whatever home the send's env names
    (the real one, for a test that hands the verb an env of its own)."""
    from moxi import modules

    real = modules.extensions
    monkeypatch.setattr(modules, "extensions",
                        lambda group, *a, **k: [] if group == "moxi.comms.hold_lines"
                        else real(group, *a, **k))


#: Python a child process runs first, so turns' launch additions in it come from comms
#: alone, as `only_comms_additions` gives a test.
ADDITIONS_COMMS_ONLY_PATCH = (
    "from moxi import modules as _mo; _ex = _mo.extensions; "
    "_mo.extensions = lambda group, *a, **k: [e for e in _ex(group, *a, **k) "
    f"if group != {ADDITIONS_GROUP!r} or e.name == 'comms']; ")


#: Python a child process runs first, so the reserve step in it sees no module's names,
#: as `installs` gives a test that adds none.
RESERVED_NONE_PATCH = ("import moxi_comms.reserved as _rs; "
                       "_rs.declared_names = lambda gone=None: {}; "
                       "import moxi_comms.scoped as _sc; "
                       "_sc.load = lambda gone=None, **k: _sc.Declared(); ")


#: Suites that run on both backends. A module here has every one of its rig-using tests
#: parametrised; a test in it that does not take `rig` (and so has no `backend` in its
#: fixture closure) is left alone.
BOTH_BACKENDS = (
    "test_cli.py",                  # the CLI verbs, and the sender through them
    "test_delivery.py",             # the daemon's routing, delivery and replay
    "test_digests.py",              # the delivery books' methods on the daemon socket
    "test_claims.py",               # claim / release, through the daemon
    "test_directory_provision.py",  # provision against the seam
    "test_local_record.py",        # its rig tests state the no-op half on the mock too
    "test_audience.py",             # the audience mark, verb to frame
    "test_cold_sends.py",           # the cold-cache hold, `moxi comms cache`, --held
    "test_cold_every_sender.py",    # THE RULE: the clock, the hold, the daemon's gate
    "test_cold_hold.py",            # a cold claude-shim recipient is posted and held
    "test_cache_clock.py",          # the codex and opencode clocks, drift, the free rows
    "test_posture.py",              # the reply posture and the single-reply refusal
    "test_posture_intent.py",       # posture on every new send, replies, open threads
    "test_old_marks.py",            # records with an older mark still parse
    "test_reply_enforcement.py",    # reply enforcement, mark to reminder (its)
    "test_claim_ops.py",            # the claim socket's op classes and ops
    "test_claim_server.py",         # a binding held by a module's own process
    "test_claim_send.py",           # sending as the claim; ordinary sends unchanged
    "test_claim_adapters.py",       # the shim and codex as claim holders
    "test_console_identity.py",     # reserved send-only names: console
    "test_owner.py",                # the owner read: a session's binding and awaiting
    "test_send_rule.py",            # no env path: every kind sends through its claim
    "test_attributed_read.py",      # the attributed_message read: author and recipients
    "test_send_check.py",           # send --check: send's refusals, nothing posted
    "test_unread.py",               # binding-owned unread mail on both records
    "test_names.py",                # one rule for names; retired identities
    "test_record_reads.py",         # the seam's reads back from an id or a time
)


def pytest_generate_tests(metafunc):
    if "backend" not in metafunc.fixturenames:
        return
    module = getattr(metafunc, "module", None)
    if module is not None and Path(module.__file__).name in BOTH_BACKENDS:
        metafunc.parametrize("backend", ["mock", "local"], indirect=True)


@pytest.fixture
def backend(request):
    """Which record `rig` builds. `mock` unless a BOTH_BACKENDS suite parametrised it."""
    return getattr(request, "param", "mock")


def build_record(backend: str, clock):
    """One record, chosen by name. The record and the daemon always share one clock.

    The local one is given no tokens: provision is the writer of every minted
    token, so the rig lays the files down the way `moxi-comms-provision` does and the record
    reads them back through its own resolver chain.
    """
    if backend == "local":
        return LocalRecord(clock=clock, poll_interval=0.02)
    return MockRecord(clock=clock)


def build_store(backend: str):
    """The rig's token store, or None on a backend that mints its tokens elsewhere.

    Rooted EXPLICITLY at `tokens_dir()` rather than resolved from the environment: the
    env fixture puts every root under tmp, and an explicit root means no `MOXI_COMMS_TOKEN_STORE`
    in the shell running the suite can point a test at the operator's real store.
    """
    return TokenStore(tokens_dir()) if backend == "local" else None


#: The verbs that post under the sender's identity.
SEND_VERBS = ("send", "reply", "remove")


def _stamp_of(env) -> SenderIdentity | None:
    """The identity a launch stamp names, read as the send verb read it before the env
    path closed; None for no stamp or a malformed one (which stays a stamp alone)."""
    try:
        return sender_from_env(env, project_key(env=env))
    except MalformedStamp:
        return None


#: `Rig.shim`'s default: a new session id with a warm transcript.
WARM_SESSION = object()


@dataclass
class Rig:
    backend: str
    record: object
    daemon: Daemon
    clock: FakeClock
    prov: object
    store: object = None          # the token store on `local`, None on the mock
    shims: list = field(default_factory=list)
    #: qualified -> a `ClaimServer` holding that binding for a module's own process
    #: (the pattern a module's own loop uses), which `session_holding` sends through.
    holders: dict = field(default_factory=dict)

    @property
    def operator_token(self) -> str | None:
        """The operator holder's own credential, read back the way the send verb reads it.
        None on the mock, which provisions no such holder and guards
        nothing."""
        if self.store is None:
            return None
        return self.store.read_secret(
            tokens_mod.owner_for_role(tokens_mod.ROLE_OPERATOR),
            tokens_mod.OPERATOR_SECRET_ID)

    # -- the record ---------------------------------------------------------
    @property
    def names_channel(self) -> str:
        return self.prov.rooms[NAMES]

    def age_message(self, message_id, timestamp: str) -> None:
        """Backdate one row of the record, whichever backend is holding it.

        Aging mail in place is how the tests reach mail more than a day old without a
        day going by, and the two records keep it in different places: the
        mock's is a list in memory, the local one is a table.
        """
        record = self.record
        txn = getattr(record, "_txn", None)
        if txn is not None:
            with txn(write=True) as st:
                for m in st.messages:
                    if m["id"] == str(message_id):
                        m["timestamp"] = timestamp
            return
        with record._write() as conn:
            conn.execute("UPDATE messages SET timestamp = ? WHERE id = ?",
                         (timestamp, int(message_id)))

    # -- senders ------------------------------------------------------------
    def post_as(self, name: str, recipients, text=None, *, reply_to=None, audience=None,
                next_turn=False, cold_at=None, channel=None, raw=False):
        """Seed a stamped identity row for test setup, without exercising a send."""
        body = recipients if raw else machine_line.compose(
            recipients, text, reply_to=reply_to, audience=audience,
            next_turn=next_turn, cold_at=cold_at)
        return self.record.post_as_identity(name, channel or self.names_channel, body)

    def post_as_operator(self, recipients, text, *, reply_to=None, audience=None):
        """The operator's lane, holding the operator's own credential. On `local` a
        stored hash makes the token REQUIRED, so the rig presents it exactly as the send
        verb does; the mock takes the keyword and ignores it."""
        body = machine_line.compose(recipients, text, reply_to=reply_to,
                                    audience=audience)
        return self.record.post_as_user(self.prov.operator_user_id, self.names_channel,
                                         body, token=self.operator_token)

    # -- adapters -----------------------------------------------------------
    def shim(self, *, name=None, scope=None, global_=False,
             project="proj-a", autoreconnect=False, backoff=None, start=True,
             directors=(), session_id=WARM_SESSION, **extra) -> ClaudeShim:
        """A claude-shim on the rig. By default its session is a new id with a WARM
        transcript (one assistant line, written now), so the daemon's cold-cache gate
        delivers to it as it would to a working agent for the next hour. A test of the
        gate itself passes `session_id=` and lays down what it needs; None leaves the
        shim to its environment (`CLAUDE_CODE_SESSION_ID`, which the rig clears), so it
        reports no session at all, as a shim built before cold-sends did."""
        injected: list = []
        status: list = []
        if session_id is WARM_SESSION:
            session_id = str(uuid.uuid4())
            write_transcript(session_id, age=0)
        s = ClaudeShim(name=name, scope=scope, global_=global_, project=project,
                       injector=injected.append, status_sink=status.append,
                       autoreconnect=autoreconnect, backoff=backoff, directors=directors,
                       clock=self.clock,   # the record and the catch-up age agree
                       session_id=session_id, **extra)
        s.digests = injected      # test visibility
        s.statuses = status
        if start:
            s.start()
        self.shims.append(s)
        return s

    # -- the CLI ------------------------------------------------------------
    def cli(self, argv, *, name=None, scope=None, project="proj-a", env=None,
            record=None, stamp_only=False, clock=None):
        """Run one CLI verb in this process.

        `name` and `scope` stamp the environment as a wrapper does. A send verb
        (`send`, `reply`) with a stamp runs INSIDE a live session holding the stamped
        identity, because only such a session sends under it: the
        rig shim bound as that name, through its own claim socket, or, when no rig shim
        holds it, a slotless stand-in that binds for this call only. Either way this
        process is a `self` root of that session for the one call. `stamp_only=True`
        sends from the stamp alone, which is refused. An `env` that brings its own claim
        socket or the operator's stamp is left as it is. `clock` is the verb's clock
        (`Context.clock`); None leaves it the wall clock."""
        cli_env = {"MOXI_COMMS_PROJECT": project}
        if name is not None:
            cli_env["MOXI_COMMS_NAME"] = name
        if scope is not None:
            cli_env["MOXI_COMMS_SCOPE"] = scope
        cli_env.update(env or {})
        if (not stamp_only and argv and argv[0] in SEND_VERBS
                and not cli_env.get(CLAIM_SOCKET_ENV) and not cli_env.get("MOXI_COMMS_OPERATOR")):
            stamped = _stamp_of(cli_env)
            if stamped is not None:
                with self.session_holding(stamped) as socket_path:
                    cli_env[CLAIM_SOCKET_ENV] = socket_path
                    return self._run_cli(argv, cli_env, record, clock)
        return self._run_cli(argv, cli_env, record, clock)

    def send(self, to, text, *flags, sender=None, posture="none", **kw):
        """`moxi comms send` to `to` from `sender` (the `cli` stamp: `name`, `scope`),
        stating `posture` (None states none). `kw` goes to `cli` as it is.
        Returns `cli`'s (code, output)."""
        argv = ["send"] if posture is None else ["send", "--posture", posture]
        return self.cli([*argv, to, text, *flags], **(sender or {}), **kw)

    @contextlib.contextmanager
    def session_holding(self, sender: SenderIdentity):
        """This process inside a live session holding `sender`, for one call: yields its
        claim socket. A started rig shim whose claim holds the name (bound or offline)
        is that session; otherwise a slotless `ClaimServer` binds for the call, stops at
        its end, and the rig waits a bounded time for the daemon to show it unbound. A
        binding this process holds itself (`holders`) is sent through as it is."""
        held = self.holders.get(sender.qualified)
        if held is not None:
            yield str(held.socket_path)       # this process is its `self` root
            return
        me = root_of(os.getpid(), SELF)
        for s in reversed(self.shims):
            holder = s.claims
            claim = holder.claim or {}
            if claim.get("qualified") != sender.qualified or holder.state not in HOLDS:
                continue
            if holder._host is None:
                holder.listen()       # serves claim ops for the rest of the test
            with holder.lock:
                holder.roots.append(me)
                holder.save()
            try:
                yield str(holder.socket_path)
            finally:
                with holder.lock:
                    holder.roots = [r for r in holder.roots if r is not me]
                    holder.save()
            return
        if is_auto_name(sender.name):
            shim = self.shim(name="auto", scope=None, session_id=None)
            try:
                yield str(shim.claims.socket_path)
            finally:
                shim.stop(remove_claim_file=True)
            return
        server = ClaimServer(sender.name, sender.scope, kind="claude-shim",
                             global_=sender.scope == "global", arm=True,
                             daemon_socket=daemon_socket()).start()
        try:
            yield str(server.socket_path)
        finally:
            bound_here = server.holder.ever_held
            server.stop()
            if bound_here:
                deadline = time.monotonic() + PROC_WAIT_S
                while (sender.qualified in self.daemon.bindings
                       and time.monotonic() < deadline):
                    time.sleep(0.01)
                if sender.qualified in self.daemon.bindings:
                    pytest.fail(f"stand-in session for {sender.qualified} stayed bound")

    def _run_cli(self, argv, env, record, clock=None):
        # The verb's env is this process's (the env fixture's tmp roots) plus the stamps:
        # config reads the file under the roots ctx.env names, so stamps alone would
        # resolve the real home's config file.
        out = io.StringIO()
        ctx = cli.Context(record=record if record is not None else self.record,
                          db_path=comms_db(), socket_path=daemon_socket(),
                          env=dict(os.environ, **env), out=out, clock=clock)
        code = cli.main(argv, ctx=ctx)
        return code, out.getvalue()


def _others(before: set) -> list:
    """The threads alive now that were not alive in `before`, this one aside."""
    me = threading.current_thread()
    return [t for t in threading.enumerate() if t not in before and t is not me]


def join_threads(before: set, timeout: float | None = None) -> None:
    """Wait, `timeout` in all, for every thread started since `before` was taken to end,
    and fail the test naming each one that has not.

    A thread that outlives its test runs on into the next one on its worker: it reads
    that test's environment, or none at all once the fixtures have put the real one
    back, and writes there (a shim's reader marking its claim file offline after the
    test's tmp is gone, or under the real runtime directory). So whatever a test
    started ends inside it, while its roots still point into its tmp. `timeout` None
    is `LIVE_S`: the threads must end, and how fast is not the claim."""
    timeout = LIVE_S if timeout is None else timeout
    deadline = time.monotonic() + timeout
    while True:
        left = [t for t in _others(before) if t.is_alive()]
        if not left or time.monotonic() >= deadline:
            break
        for t in left:
            t.join(max(0.0, deadline - time.monotonic()))
    if left:
        pytest.fail("threads this test started are still running after its teardown "
                    f"({timeout:.0f} s): " + ", ".join(sorted(t.name for t in left)),
                    pytrace=False)


@pytest.fixture(autouse=True)
def threads_end():
    """Every thread a test starts has ended when the test comes down (`join_threads`).

    It is up around every test in the suite, inside the `env` roots and outside the
    rig and each test's own fixtures: by the time it waits, the rig's shims, claim
    servers, daemon and record, and whatever a test stopped itself, have been told to
    stop, and their threads get the time to finish. A stop that leaves a thread running
    (a connection nothing closes, a wait nothing settles) fails the test it belongs to,
    by the thread's name, instead of a later test on the same worker."""
    before = set(threading.enumerate())
    yield
    join_threads(before)


@pytest.fixture(autouse=True)
def stop_secrets_worker(threads_end):
    """secrets' fallback worker, if a test started it, is stopped when the test comes
    down, before `threads_end` looks.

    Where google-re2 is not installed (its `re2` extra installs it only below Python
    3.15), secrets scans in a child process with a thread kept for the life of the
    process. secrets is an optional module, reached at call time: a test run where it is
    absent, or never loaded, imports nothing of it here."""
    yield
    fallback = sys.modules.get("moxi_secrets.fallback")
    if fallback is not None:
        fallback.shutdown()


@pytest.fixture(autouse=True)
def no_daemon_outlives_its_test(env):
    """No comms daemon still serves the test's own address when the test comes down.

    It is up around every test, inside the `env` roots and outside the rig, as
    `threads_end` is: a daemon the test started, in this process or a child, has been
    told to stop by then. One that still holds its address fails the test it belongs to,
    so a leak shows where it is made, not as a collision in a later test. The address is
    read before the test, from the roots `env` gives it, and judged under those roots:
    on Windows the sweep finds a pipe's lock in the runtime directory the process names
    now, and reads a pipe of any other as live, so a test that moved the runtime
    (`roster_kit.point_at`) would fail here with nothing serving."""
    from moxi import ipc

    address = str(daemon_socket())
    # Unset where a test's own `env` parameter stands in for the fixture.
    runtime = os.environ.get("MOXI_COMMS_RUNTIME_DIR")
    yield
    with pytest.MonkeyPatch.context() as roots:
        if runtime is None:
            roots.delenv("MOXI_COMMS_RUNTIME_DIR", raising=False)
        else:
            roots.setenv("MOXI_COMMS_RUNTIME_DIR", runtime)
        swept = ipc.sweep(address)
    assert swept != "live", (
        f"a comms daemon still serves {address} after the test; stop it in the test's "
        "teardown")


@pytest.fixture
def operator_name(request):
    return getattr(request, "param", "operator")


@pytest.fixture
def rig(backend, threads_end, operator_name):
    clock = FakeClock()
    record = build_record(backend, clock)
    store = build_store(backend)
    # On `local`, provision writes the operator's token to its 0600 holder file. On the
    # mock, `store` is None and the mock's record holds it.
    prov = provision(
        record, comms_db(),
        standing=[("main", "proj-a"), ("main", "proj-b"), ("herald", "global")],
        operator=("900001", operator_name), store=store,
    )
    daemon = Daemon(record, clock=clock, start_trim_thread=False).start()
    rig = Rig(backend=backend, record=record, daemon=daemon, clock=clock, prov=prov,
              store=store)
    yield rig
    for s in rig.shims:
        s.stop()
    daemon.stop()
    if rig.daemon is not daemon:
        # A test that stopped this daemon and put a fresh one in the rig
        # (`test_guards.test_shim_surfaces_comms_offline_and_reconnects`) used to leave
        # the replacement running: `_stop` never set, its event loop spinning on a closed
        # subscription for the rest of the session. Two threads is nothing to look at and
        # everything to feel -- the next CPU-bound test in the run measures the spin
        # instead of itself.
        rig.daemon.stop()
    record.close()


# --------------------------------------------------------------------------- helpers


def projects_root() -> Path:
    """The rig's Claude projects root (tmp): what rig shims report, and the reader's."""
    return Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects"


def assistant_line(age: float, *, now: float | None = None, **extra) -> dict:
    """One transcript line that meets the cache clock's rule, `age` seconds old."""
    now = time.time() if now is None else now
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - age)) + ".000Z"
    line = {"type": "assistant", "timestamp": stamp, "sessionId": "rig",
            "message": {"model": "claude-opus-5-5", "role": "assistant",
                        "usage": {"input_tokens": 1, "output_tokens": 1}}}
    line.update(extra)
    return line


def warm_session() -> str:
    """A new session id with a warm transcript under the rig's root: a working agent,
    for a binding a test makes by hand (a bare register, a `ClaudeShim` of its own)."""
    sid = str(uuid.uuid4())
    write_transcript(sid, age=0)
    return sid


def clock_reads_warm(monkeypatch, *kinds):
    """Make the cache clock read `warm` for bindings of these adapter kinds, for a suite
    that tests an adapter's own mechanics past the daemon's cold-cache gate.

    The fakes write no rollout and no `opencode.db` for cache's codex and opencode
    clocks to read, so under THE RULE (cold-sends) the gate refuses live messages to
    them. The gate still runs on every delivery here; this only stands in for a clock
    that would have read warm. What the gate does with each kind is tested in
    `test_cold_every_sender.py`.
    """
    from moxi_comms import cache
    real = cache.clock_state

    def reads(adapter, session_id, **kw):
        if adapter in kinds:
            return cache.Clock(cache.WARM, age_s=0.0)
        return real(adapter, session_id, **kw)

    monkeypatch.setattr(cache, "clock_state", reads)


def cache_api():
    """cache's interface 1, as comms' seam loads it (`moxi.modules.load`), for a test that
    lays down what cache reads or reads what it decided. Skips when cache is not
    installed in the environment running the suite."""
    from moxi import modules

    found = modules.load("cache", interface=1)
    if found.state != "present":
        pytest.skip(f"the cache module is not present: {found.reason}")
    return found.api


def cache_absent(monkeypatch, state="absent"):
    """Make comms' seam find cache `absent` (or `broken`), as a box without it does."""
    from moxi import modules
    from moxi_comms import cache

    gone = modules.Found(name="cache", state=state,
                         reason="no distribution in this environment declares the Moxi "
                                "module 'cache'" if state == "absent" else "the rig broke it")
    monkeypatch.setattr(cache, "module", lambda: gone)


#: The send's `[cold-at:…]` token on line zero.
COLD_AT_RE = re.compile(r" \[cold-at:[0-9,-]+\]")


def no_cold_at(text: str) -> str:
    """`text` with line zero's `[cold-at:…]` token taken out. The verb writes it on every
    send without `[held]`, with times read off the clock, so a test that pins line zero's
    other bytes compares this; `tests/test_verb_held.py` pins the token itself."""
    head, sep, rest = text.partition("\n")
    return COLD_AT_RE.sub("", head, count=1) + sep + rest


#: What `unreadable` holds until the test ends: (path, mode) on POSIX, the locking handle on
#: Windows.
_UNREADABLE: list = []


def unreadable(path: Path) -> None:
    """Make the file `path` one this process can't read, until the test ends: mode 0 on
    POSIX; on Windows, where a mode never refuses its owner a read, a lock over the whole
    file that another handle holds, so every read through any other handle fails."""
    if sys.platform != "win32":
        _UNREADABLE.append((path, path.stat().st_mode))
        path.chmod(0)
        return
    import msvcrt

    fh = open(path, "r+b")  # noqa: SIM115 -- held open until the test ends
    _UNREADABLE.append(fh)
    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, max(path.stat().st_size, 1))


@pytest.fixture(autouse=True)
def _readable_again():
    """Let go of what `unreadable` made unreadable."""
    yield
    while _UNREADABLE:
        held = _UNREADABLE.pop()
        if isinstance(held, tuple):
            held[0].chmod(held[1])
        else:
            held.close()  # closing the handle drops its lock


def write_transcript(session_id: str, age: float | None = 0, *, root: Path | None = None,
                     lines: list | None = None, project: str = "rig") -> Path:
    """`<root>/<project>/<session_id>.jsonl`. With `lines`, exactly those (dicts are
    dumped, strings written as they are); otherwise one user line and, unless `age` is
    None, one assistant line `age` seconds old."""
    root = projects_root() if root is None else Path(root)
    path = root / project / f"{session_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    if lines is None:
        lines = [{"type": "user", "timestamp": "2026-01-01T00:00:00.000Z",
                  "message": {"role": "user", "content": "hello"}}]
        if age is not None:
            lines.append(assistant_line(age))
    path.write_text("".join((ln if isinstance(ln, str) else json.dumps(ln)) + "\n"
                            for ln in lines))
    return path


#: How long a wait gives something that must happen: a bind after a reconnect, a post,
#: a frame. The test proves that it happens, not how fast, so the bound is long; it
#: costs time only when a test is failing.
LIVE_S = 30.0


def wait_until(predicate, timeout: float = PROC_WAIT_S, interval: float = 0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return predicate()


def reply_wait_s(helper_waits: int) -> int:
    """A tool wait long enough for every bounded wait before a helper's reply."""
    from moxi_comms.connector.tools import RECORD_EVERY

    wait_s = math.ceil(helper_waits * PROC_WAIT_S + RECORD_EVERY)
    assert wait_s <= config.CONNECTOR_WAIT_CEILING
    return wait_s


def wait_for_queue(shim, count: int, timeout: float = PROC_WAIT_S):
    wait_until(lambda: len(shim.queue) >= count, timeout)
    return shim.queue


def wait_for_payload(shim, message_id: str, timeout: float = PROC_WAIT_S) -> dict:
    """The payload of `message_id` in the shim's queue, once it is there. Other mail
    (a replay, an earlier send) can reach the queue first, so a count says nothing
    about which payload has arrived."""
    def found():
        return next((p for p in list(shim.queue) if p["message_id"] == message_id), None)

    payload = wait_until(found, timeout)
    assert payload is not None, (message_id, [p["message_id"] for p in shim.queue])
    return payload


@contextlib.contextmanager
def raw_connection(path=None):
    """A bare connection to the daemon socket, past the hello and holding no binding:
    `moxi.ipc`'s own client, so a test sends methods and notifications as it likes."""
    from moxi import ipc

    from moxi_comms import wire
    client = ipc.connect(str(path or daemon_socket()), timeout_s=5.0)
    try:
        client.hello(wire.VERSIONS)
        yield client
    finally:
        client.close()


def settle(client) -> None:
    """A round trip on `client`: the daemon handles one connection's messages in order,
    so its answer says every message sent before it has been handled."""
    client.call("max_id", {}, timeout_s=5.0)


def cursor_of(qualified: str):
    """The name's cursor in comms.db's books, read from outside the daemon."""
    from moxi_comms.store import books
    row = books.read_cursor(qualified) if qualified else None
    return None if row is None else row["cursor"]


def put_cursor(qualified: str, message_id) -> None:
    """Put a name's cursor in comms.db's books by hand, as an earlier ack would have."""
    from moxi_comms.store import books
    held = books.Books()
    held.open()
    try:
        with held._lock, held._write() as conn:
            conn.execute("INSERT INTO cursors(name, message_id, updated_at) VALUES "
                         "(?, ?, ?) ON CONFLICT(name) DO UPDATE SET "
                         "message_id = excluded.message_id", (qualified, int(message_id),
                                                             "2026-01-01T00:00:00Z"))
    finally:
        held.close()


@pytest.fixture
def bind_answered():
    """Bindings held by bare DaemonClients: `bind_answered(**register_fields)` registers
    one and returns the client and the daemon's register answer. Closed at the end of
    the test."""
    from moxi_comms.client import DaemonClient
    made = []

    def _bind(**kwargs):
        c = DaemonClient(daemon_socket()).connect()
        answer = c.bind(**kwargs)
        made.append(c)
        return c, answer

    yield _bind
    for c in made:
        c.close()


@pytest.fixture
def bind(bind_answered):
    """Bindings held by bare DaemonClients (the operator's own binding, a worker):
    `bind(**register_fields)` returns the client."""
    def _bind(**kwargs):
        return bind_answered(**kwargs)[0]

    return _bind


def synced(client, timeout: float = 5.0) -> None:
    """Wait until the daemon has handled everything `client` sent before now, and
    `client`'s `on_push` has been handed everything the daemon pushed before that.

    The first half is a read answered on the same connection: the daemon serves one
    connection's messages in order. The second half has no public `moxi.ipc` call: the
    answer proves the pushes before it were read off the socket, not that the reader
    thread has handed them on. So this test kit puts a marker behind them on the
    connection's own notification queue and waits for `on_push` to reach it. Test code
    only; it reads `moxi.ipc.Client`'s private queue."""
    client.call("max_id")
    marker = f"test.synced-{uuid.uuid4()}"
    reached = threading.Event()
    handler = client.on_push

    def on_push(method, params):
        if method == marker:
            reached.set()
        elif handler is not None:
            handler(method, params)

    client.on_push = on_push
    try:
        client._client._notes.put((marker, {}))
        assert reached.wait(timeout), "the client's reader never reached the marker"
    finally:
        client.on_push = handler


def as_frames(frames: list):
    """An `on_push` handler that keeps each push in `frames` as one dict: its method as
    `op`, with its params."""
    return lambda method, params: frames.append({"op": method, **params})


@pytest.fixture
def frames(monkeypatch):
    """Every `activity` frame a harness adapter sends. A kind sent as its own method
    (`ready`, `look`) is recorded as an `activity` frame with that `kind`, and a
    `turn_ended` as one of kind `turn`, with its digests (`handled`, `unhandled`), the
    message ids they held (`handled_ids`, `unhandled_ids`, read from the books as the
    request went out), and the daemon's answer (`answer`)."""
    from moxi_comms.client import DaemonClient
    seen: list = []
    real, real_call = DaemonClient.notify, DaemonClient.call
    kinds = {method: kind for kind, method in ACTIVITY_METHODS.items()}

    def notify(self, method, params=None):
        if method == "activity" or method in kinds:
            frame = dict(params or {})
            if method in kinds:
                frame["kind"] = kinds[method]
            seen.append(frame)
        return real(self, method, params)

    def call(self, method, params=None, **kw):
        if method != "turn_ended":
            return real_call(self, method, params, **kw)
        frame = dict(params or {}, kind="turn")
        for key in ("handled", "unhandled"):
            frame[f"{key}_ids"] = digest_ids(frame.get(key) or ())
        seen.append(frame)
        frame["answer"] = answer = real_call(self, method, params, **kw)
        return answer

    monkeypatch.setattr(DaemonClient, "notify", notify)
    monkeypatch.setattr(DaemonClient, "call", call)
    return seen


def digest_ids(digests) -> list:
    """The message ids the digests held, by id, read from comms.db's books."""
    from moxi_comms.store import open_read
    conn = open_read()
    try:
        out = []
        for d in digests:
            row = conn.execute("SELECT ids FROM digests WHERE id = ?", (int(d),)).fetchone()
            out.extend(json.loads(row[0]) if row else [])
    finally:
        conn.close()
    return sorted(out, key=int)


def frame_kinds(frames, kind):
    """The frames of one `kind` (None: the no-kind activity)."""
    return [f for f in frames if f.get("kind") == kind]
# ---------------------------------------------------------------- release-point frames
# The queue's release points ride `activity` frames from the
# binding's own connection. These send them raw through an adapter's own daemon client,
# so a test of the daemon does not depend on which adapter code sends them.

def reregister(adapter) -> None:
    """Replace a harness adapter's live registration: close its connection and register
    again, trying until the daemon has dropped the old binding.

    It holds `claims.register_lock` throughout, as `start` does, so the adapter's
    supervisor skips its turn while the claim is offline here. The old connection's close
    says nothing, since the adapter is marked offline before it."""
    with adapter.claims.register_lock:
        with adapter._lock:
            old, adapter._daemon = adapter._daemon, None
            adapter.offline = True
        if old is not None:
            old.close()
        deadline = time.monotonic() + PROC_WAIT_S
        while True:
            try:
                adapter.connect_daemon()
                return
            except DaemonError as exc:
                if "already bound" not in str(exc) or time.monotonic() > deadline:
                    raise
                time.sleep(0.05)


def own_activity(adapter, **fields) -> None:
    """One `activity` frame on `adapter`'s own daemon connection, with its session
    report (session id, `projects_root`, `turned`) and `fields`. `adapter` is a
    ClaudeShim or a harness adapter."""
    client = getattr(adapter, "_client", None) or getattr(adapter, "_daemon", None)
    assert client is not None and client.connected, "the adapter is not connected"
    identity = adapter.identity
    if hasattr(adapter, "session_report"):
        report = adapter.session_report(register=False)
    else:
        report = {"turned": adapter.turned}
        if adapter.session_id:
            report["session_id"] = adapter.session_id
        if adapter.projects_root:
            report["projects_root"] = adapter.projects_root
    kind = fields.pop("kind", None)
    client.notify(ACTIVITY_METHODS.get(kind, "activity"),
                  {"identity": identity, **{**report, **fields}})


def send_turn(adapter, handled=(), unhandled=()) -> dict:
    """A turn end on `adapter`'s own connection, named in message ids: one digest is
    opened for the `handled` ids and one for the `unhandled` ones (as the adapter would
    have opened them), then `turn_ended` names the two. Returns the daemon's answer."""
    client = getattr(adapter, "_client", None) or getattr(adapter, "_daemon", None)
    assert client is not None and client.connected, "the adapter is not connected"

    def opened(ids) -> list:
        ids = [str(i) for i in ids]
        if not ids:
            return []
        return [client.call("open_digest", {"ids": ids}, timeout=5.0)["digest"]]

    handled_d, unhandled_d = opened(handled), opened(unhandled)
    return client.call("turn_ended", {"identity": adapter.identity, "turned": True,
                                      "handled": handled_d, "unhandled": unhandled_d},
                       timeout=5.0)


def send_ready(adapter, source: str | None) -> None:
    """`activity kind=ready`, with `source` unless it is None (an older adapter)."""
    extra = {"source": source} if source is not None else {}
    own_activity(adapter, kind="ready", **extra)


def queued(daemon, qualified: str) -> set:
    """The ids with a row for `qualified` in the daemon's memory."""
    with daemon._lock:
        return set(daemon.queue.get(qualified, {}))


def store_rows(qualified: str | None = None) -> list:
    """The delivery books' rows in comms.db, read from outside the daemon."""
    from moxi_comms.store import open_read
    conn = open_read()
    try:
        sql = "SELECT message_id, name, state FROM queue"
        got = conn.execute(sql).fetchall()
    finally:
        conn.close()
    return [(str(m), n, st) for m, n, st in got if qualified is None or n == qualified]


def record_rows(record, qualified: str | None = None) -> set:
    """The queue rows in comms.db, any state: ids for `qualified`, or every (id, name).
    `record` is not read: the rows are the daemon's, whatever the backend."""
    rows = {(mid, q) for mid, q, _ in store_rows()}
    if qualified is None:
        return rows
    return {mid for mid, q in rows if q == qualified}


@pytest.fixture(autouse=True)
def _saved_settings_in_tmp(tmp_path, monkeypatch):
    """The launcher's reading of a harness's saved settings (`saved_asking`, which comms'
    wrappers ask whether an agent's shell sends) looks for the administrator's files in
    tmp, so no test reads the machine's. Nothing without the launcher."""
    try:
        saved_asking = importlib.import_module("moxi_launcher.saved_asking")
        claude_sandbox = importlib.import_module("moxi_launcher.compose.claude_sandbox")
    except ImportError:
        return
    managed = tmp_path / "administrator"
    monkeypatch.setattr(claude_sandbox, "MANAGED_DIRS",
                        {system: str(managed / "claude")
                         for system in claude_sandbox.MANAGED_DIRS})
    monkeypatch.setattr(claude_sandbox, "MANAGED_PREFERENCES",
                        str(managed / "claude-preferences"))
    dirs = saved_asking._opencode_dirs
    monkeypatch.setattr(saved_asking, "_opencode_dirs",
                        lambda env: {**dirs(env), "managed": managed / "opencode"})
    monkeypatch.setattr(saved_asking, "_codex_managed", lambda env: managed / "codex")

    def no_registry_value(place: str) -> str:
        raise FileNotFoundError(place)

    monkeypatch.setattr(saved_asking, "_registry_text", no_registry_value)


@pytest.fixture
def codex_pipe_reachable(monkeypatch):
    """Answer a Codex launch as off Windows, where its sandbox lets the shell reach
    comms (`shell_send.codex_shell_kept_from_pipe`), on every system."""
    from moxi_comms.adapters import shell_send

    monkeypatch.setattr(shell_send, "codex_shell_kept_from_pipe", lambda *_: False)


@pytest.fixture
def pi_shell_available(monkeypatch):
    """Treat Pi's default shell as installed in tests of its other settings."""
    from moxi_comms.adapters import shell_send

    monkeypatch.setattr(shell_send, "_pi_default_shell", lambda *_: True)

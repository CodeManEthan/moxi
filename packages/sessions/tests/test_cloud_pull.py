"""A pull of a cloud Claude Code session, with a fake `claude`.

The fake is a small Python program in a folder of its own that only the terminal record's
`PATH` names (a `/bin/sh` script, or a `.cmd` shim on Windows, starts it). It answers
`purge <folder> -y` by removing the copies whose head names that folder under
`$CLAUDE_CONFIG_DIR/projects`, and `-p --teleport <id> ...` by writing a copy there built
from the line shapes a real pull's copy holds (`build_copy`), all text made up. What it
does is driven by `scenario.json` beside it; each call it saw (its argv, environment,
working folder and whether its stdin was closed) is appended to `calls.jsonl`. No test
teleports and no test runs a model.
"""

from __future__ import annotations

import inspect
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from conftest import write_config
from moxi import modules, terminal
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_sessions import cli, cloud, cloudmerge, cloudpull

WINDOWS = sys.platform == "win32"
#: `cloud.pull_wait_s` for a test: small, and the fakes end well within it.
WAIT_S = 5
#: A bound a test means to reach.
SHORT_WAIT_S = 2
#: The calling Claude Code session a copy's `derived-from` record names.
CALLER = "0b8f0e7e-1111-4222-8333-444455556666"
KEY = "session_01AbCdEfGhIjKlMnOpQr"
KEY_B = "session_01ZyXwVuTsRqPoNmLkJi"
#: The pull's answer as Claude Code prints it with `--output-format json`.
ANSWER = {"total_cost_usd": 0.0012, "is_error": False, "result": "ok"}


# --- the copy's lines -------------------------------------------------------------------

def cloud_line(uid: str, parent: str | None, *, kind: str = "user", minute: int = 0,
               text: str = "made-up text") -> dict:
    """One line the cloud session wrote, as the copy holds it before its `sessionId` and
    `cwd` are added."""
    line = {"parentUuid": parent, "isSidechain": False, "type": kind, "uuid": uid,
            "timestamp": f"2026-12-01T10:{minute:02d}:00.000Z", "remoteSourced": True,
            "entrypoint": "sdk-cli", "version": "9.9.9"}
    if kind == "assistant":
        line["message"] = {"role": "assistant", "model": "claude-model-x",
                           "content": [{"type": "text", "text": text}]}
    elif kind == "attachment":
        line["attachment"] = {"type": "date", "content": text}
    else:
        line["message"] = {"role": "user", "content": text}
    return line


def cloud_session(prefix: str = "c", count: int = 4, *, start: int = 0,
                  parent: str | None = None, summary: bool = True) -> list[dict]:
    """`count` cloud lines, user and assistant in turn, uuids `<prefix>-<n>`, and, with
    `summary`, the cloud's own `stop_hook_summary` after them (no `remoteSourced`, its
    parent the last cloud line)."""
    lines = []
    for n in range(start, start + count):
        uid = f"{prefix}-{n:03d}"
        lines.append(cloud_line(uid, parent, kind="user" if n % 2 == 0 else "assistant",
                                minute=n, text=f"cloud text {prefix} {n}"))
        parent = uid
    if summary:
        lines.append({"parentUuid": parent, "isSidechain": False, "type": "system",
                      "subtype": "stop_hook_summary", "uuid": f"{prefix}-stop-{start}",
                      "timestamp": f"2026-12-01T10:{start + count:02d}:30.000Z",
                      "hookCount": 0, "hookInfos": []})
    return lines


def compact_boundary(uid: str, logical_parent: str | None, *, minute: int = 30) -> dict:
    """A cloud `compact_boundary` line whose `logicalParentUuid` is `logical_parent`."""
    return {"parentUuid": None, "logicalParentUuid": logical_parent, "isSidechain": False,
            "type": "system", "subtype": "compact_boundary", "uuid": uid,
            "timestamp": f"2026-12-01T10:{minute:02d}:00.000Z", "remoteSourced": True,
            "compactMetadata": {"trigger": "auto", "preTokens": 1000}}


def build_copy(cloud_lines: list, *, cwd: str, local_id: str, caller: str,
               own: bool = True, cut_last: bool = False) -> list:
    """A pull's copy, line by line, in the shapes a real one holds: bookkeeping with no
    uuid (`derived-from` naming `caller` among it), the cloud's lines with the copy's
    `sessionId` and `cwd`, then, with `own`, the copy's own session's lines (an `isMeta`
    user line, "Session resumed", the prompt, attachments, the turn's answer, its own
    `stop_hook_summary`, more bookkeeping). With `cut_last` the copy ends in a cloud line
    cut short. The fake runs this function's source too."""
    import json

    def dump(line):
        return json.dumps(line, separators=(",", ":"))

    def stamp(second):
        return f"2026-12-08T12:00:{second:02d}.000Z"

    head = [
        {"type": "data-flow-incomplete", "sessionId": local_id},
        {"type": "session-owner", "sessionId": local_id, "owner": "made-up"},
        {"type": "tools-used", "sessionId": local_id, "tools": []},
        {"type": "derived-from", "sessionId": local_id,
         "derivedFrom": [{"type": "claude_code_session", "via": "subprocess",
                          "sessionId": caller}]},
        {"type": "api-request-route", "sessionId": local_id, "route": "made-up"},
        {"type": "queue-operation", "operation": "enqueue", "sessionId": local_id},
        {"type": "queue-operation", "operation": "dequeue", "sessionId": local_id},
    ]
    lines = [dump(line) for line in head]
    lines += [dump({**line, "sessionId": local_id, "cwd": cwd}) for line in cloud_lines]
    last = cloud_lines[-1]["uuid"] if cloud_lines else None
    if own:
        mine = [
            {"type": "user", "isMeta": True, "uuid": f"{local_id}-meta", "parentUuid": last,
             "message": {"role": "user", "content": "made-up: continued from elsewhere"}},
            {"type": "system", "subtype": "informational", "content": "Session resumed",
             "uuid": f"{local_id}-resumed", "parentUuid": last},
            {"type": "user", "uuid": f"{local_id}-prompt", "parentUuid": f"{local_id}-resumed",
             "message": {"role": "user", "content": "Reply with the single word ok."}},
            {"type": "attachment", "uuid": f"{local_id}-env", "parentUuid": f"{local_id}-prompt",
             "attachment": {"type": "environment"}},
            {"type": "attachment", "uuid": f"{local_id}-model", "parentUuid": f"{local_id}-env",
             "attachment": {"type": "model"}},
            {"type": "attachment", "uuid": f"{local_id}-tokens", "parentUuid": f"{local_id}-model",
             "attachment": {"type": "total_tokens_reminder"}},
            {"type": "assistant", "uuid": f"{local_id}-thinking",
             "parentUuid": f"{local_id}-tokens",
             "message": {"role": "assistant", "content": [{"type": "thinking",
                                                           "thinking": "made-up"}]}},
            {"type": "assistant", "uuid": f"{local_id}-text", "parentUuid": f"{local_id}-thinking",
             "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}},
            {"type": "attachment", "uuid": f"{local_id}-change", "parentUuid": f"{local_id}-text",
             "attachment": {"type": "remote_session_change", "url": "made-up"}},
            {"type": "system", "subtype": "stop_hook_summary", "uuid": f"{local_id}-stop",
             "parentUuid": f"{local_id}-text"},
        ]
        for second, line in enumerate(mine):
            line.update({"sessionId": local_id, "cwd": cwd, "timestamp": stamp(second)})
            lines.append(dump(line))
        for kind in ("data-flow-records", "api-request-blob", "last-prompt", "cost-state"):
            lines.append(dump({"type": kind, "sessionId": local_id, "content": "made-up"}))
    if cut_last:
        cut = {"parentUuid": last, "type": "assistant", "uuid": "cut-line",
               "remoteSourced": True, "sessionId": local_id, "cwd": cwd,
               "message": {"role": "assistant", "content": "made-up and cut"}}
        lines.append(dump(cut)[:60])
    return lines


def project_name(cwd: str) -> str:
    """The name of the project folder Claude Code writes a session run in `cwd` into: the
    path with each character but a letter or a digit turned to `-`."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


FAKE_MAIN = r'''
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent


def log(event, **fields):
    try:
        stdin_closed = os.path.samestat(os.fstat(0), os.stat(os.devnull))
    except OSError:
        stdin_closed = None
    row = {"event": event, "argv": sys.argv[1:], "env": dict(os.environ),
           "cwd": os.getcwd(), "stdin_closed": stdin_closed, "pid": os.getpid(),
           "at": time.time(), **fields}
    with open(HERE / "calls.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def scenario(key=None):
    path = HERE / "scenario.json"
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {**doc, **doc.get("sessions", {}).get(key or "", {})}


def config_dir():
    given = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(given) if given else Path.home() / ".claude"


def head_cwd(path):
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if isinstance(line, dict) and isinstance(line.get("cwd"), str):
                return line["cwd"]
    return None


def same(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def purges_before():
    path = HERE / "calls.jsonl"
    if not path.exists():
        return 0
    return sum(1 for raw in path.read_text(encoding="utf-8").splitlines()
               if json.loads(raw)["event"] == "purge")


def purge(folder):
    keeps = scenario().get("purge_keeps", False)
    if keeps is not True:
        keeps = purges_before() < keeps
    log("purge")
    removed = []
    if not keeps:
        for path in sorted((config_dir() / "projects").glob("*/*.jsonl")):
            cwd = head_cwd(path)
            if cwd is not None and same(cwd, folder):
                path.unlink()
                removed.append(str(path))
    if not removed:
        sys.stderr.write(f"No Claude Code project data found for {folder} under "
                         f"{config_dir()}.\n")
        return 1
    print(f"Removed {len(removed)} transcripts.")
    return 0


def teleport(argv):
    key = argv[argv.index("--teleport") + 1]
    sc = scenario(key)
    log("start", session=key)
    if sc.get("child"):
        pid_file = HERE / "child.pid"
        subprocess.Popen([sys.executable, "-c",
                          "import os, sys, time\n"
                          "open(sys.argv[1], 'w').write(str(os.getpid()))\n"
                          "time.sleep(120)\n", str(pid_file)])
        deadline = time.monotonic() + 30
        while not pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
    time.sleep(sc.get("sleep_before_s", 0))
    written = []
    for _ in range(sc.get("copies", 1)):
        local_id = str(uuid.uuid4())
        folder = config_dir() / "projects" / sc.get("project", project_name(os.getcwd()))
        folder.mkdir(parents=True, exist_ok=True)
        lines = build_copy(sc.get("cloud", []), cwd=os.getcwd(), local_id=local_id,
                           caller=sc.get("caller", ""), own=sc.get("own", True),
                           cut_last=sc.get("cut_last", False))
        path = folder / f"{local_id}.jsonl"
        end = "" if sc.get("cut_last") else "\n"
        path.write_text("\n".join(lines) + end, encoding="utf-8")
        written.append(str(path))
    log("wrote", session=key, copies=written)
    time.sleep(sc.get("sleep_after_s", 0))
    if sc.get("stderr"):
        sys.stderr.write(sc["stderr"])
    answer = sc.get("answer", ANSWER)
    if answer is not None:
        print(json.dumps(answer))
    log("end", session=key)
    return sc.get("exit", 0)


def main():
    argv = sys.argv[1:]
    if argv[:1] == ["purge"]:
        return purge(argv[1])
    if "--teleport" in argv:
        return teleport(argv)
    log("other")
    return 2


sys.exit(main())
'''


def fake_source() -> str:
    """The fake's program: `ANSWER`, `build_copy`, `project_name` and its own main."""
    return (f"ANSWER = {ANSWER!r}\n\n" + inspect.getsource(build_copy)
            + inspect.getsource(project_name) + FAKE_MAIN)


class Fake:
    """The fake `claude` of one test, on the terminal record's `PATH` alone."""

    def __init__(self, tmp_path: Path, write_record):
        self.bin_dir = tmp_path / "terminal-bin"
        self.bin_dir.mkdir()
        #: The terminal record's `CLAUDE_CONFIG_DIR`, where the fake writes its copies.
        self.config_dir = tmp_path / "terminal-claude"
        self.program = self.bin_dir / "fake_claude.py"
        self.program.write_text(fake_source(), encoding="utf-8")
        if WINDOWS:
            (self.bin_dir / "claude.cmd").write_text(
                f'@"{sys.executable}" "%~dp0fake_claude.py" %*\r\n', encoding="utf-8")
        else:
            shim = self.bin_dir / "claude"
            shim.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} "
                            f"{shlex.quote(str(self.program))} \"$@\"\n", encoding="utf-8")
            shim.chmod(0o755)
        self._write_record = write_record

    @property
    def projects(self) -> Path:
        return self.config_dir / "projects"

    def record(self, **changes: str | None) -> dict:
        """Write the terminal record: this environment with `PATH` the fake's folder and
        `CLAUDE_CONFIG_DIR` the fake's config folder, then `changes` (None: unset)."""
        env = dict(os.environ)
        env["PATH"] = str(self.bin_dir)
        env["CLAUDE_CONFIG_DIR"] = str(self.config_dir)
        for name, value in changes.items():
            if value is None:
                env.pop(name, None)
            else:
                env[name] = value
        self._write_record(env)
        return terminal.of(env)

    def scenario(self, **doc) -> None:
        doc.setdefault("cloud", cloud_session())
        doc.setdefault("caller", CALLER)
        (self.bin_dir / "scenario.json").write_text(json.dumps(doc), encoding="utf-8")

    def calls(self, event: str | None = None) -> list[dict]:
        path = self.bin_dir / "calls.jsonl"
        if not path.exists():
            return []
        rows = [json.loads(raw) for raw in path.read_text(encoding="utf-8").splitlines()]
        return [row for row in rows if event is None or row["event"] == event]

    def child_pid(self) -> int:
        return int((self.bin_dir / "child.pid").read_text())


def _no_claude_path(value: str) -> str:
    """`value`, a `PATH`, without any folder holding a `claude`: no test may start the
    real one."""
    return os.pathsep.join(part for part in value.split(os.pathsep)
                           if part and not shutil.which("claude", path=part))


@pytest.fixture
def fake(tmp_path, terminal_record, monkeypatch) -> Fake:
    """A fake `claude` on the terminal record's `PATH`, never this process's; the record
    written and a one-copy scenario of `cloud_session()`."""
    monkeypatch.setenv("PATH", _no_claude_path(os.environ.get("PATH", "")))
    made = Fake(tmp_path, terminal_record)
    made.record()
    made.scenario()
    return made


@pytest.fixture
def enabled(own_config) -> Path:
    """`cloud.enabled` on, with a short `cloud.pull_wait_s`."""
    return write_config(own_config, f"[cloud]\nenabled = true\npull_wait_s = {WAIT_S}\n")


@pytest.fixture(autouse=True)
def _sessions_logger():
    """Leave the `moxi.sessions` logger as the test found it (the timer's run sets it up)."""
    logger = logging.getLogger("moxi.sessions")
    kept = (list(logger.handlers), logger.level, logger.propagate)
    yield
    logger.handlers[:] = kept[0]
    logger.setLevel(kept[1])
    logger.propagate = kept[2]


@pytest.fixture
def logged() -> list[str]:
    """Every line `moxi.sessions` logs during the test, at any level."""
    lines: list[str] = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())

    logger = logging.getLogger("moxi.sessions")
    handler = Keep(logging.DEBUG)
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    yield lines
    logger.removeHandler(handler)


def stored_lines(key: str = KEY) -> list[dict]:
    return cloudmerge.read_stored(cloud.store_path(cloud.store_id(key)))


def uuids(lines) -> list[str]:
    return [line["uuid"] for line in lines]


def pull(key: str = KEY, *, wait_s: float = WAIT_S, add: bool = True) -> cloudpull.Pulled:
    if add:
        cloud.cloud_add(key, source="hand")
    return cloudpull.pull(key, wait_s=wait_s)


def alive(pid: int) -> bool:
    """True while `pid` runs (a zombie counts as ended)."""
    if WINDOWS:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                             capture_output=True, text=True, check=False).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return True
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


# --- the command ------------------------------------------------------------------------

def test_a_pull_runs_the_fixed_command_in_the_pull_dir_with_stdin_closed(fake):
    first = pull(KEY)
    fake.scenario(cloud=cloud_session("d"))
    second = pull(KEY_B)
    assert first.answer == second.answer == cloud.OK
    starts = fake.calls("start")
    assert len(starts) == 2
    for call, key in zip(starts, (KEY, KEY_B), strict=True):
        assert call["argv"] == ["-p", "--teleport", key, "--safe-mode",
                                "--strict-mcp-config", "--tools", "", "--model", "haiku",
                                "--output-format", "json", "Reply with the single word ok."]
        assert cloud._same_place(call["cwd"], cloud.pull_dir())
        if not WINDOWS:
            assert call["stdin_closed"] is True
    assert starts[0]["argv"][-1] == starts[1]["argv"][-1] == cloudpull.PROMPT


def test_purge_runs_the_same_way_before_and_after_and_its_exit_1_is_nothing_to_remove(fake):
    pulled = pull()
    assert pulled.answer == cloud.OK and pulled.leftover is None
    calls = [call for call in fake.calls() if call["event"] in ("purge", "start")]
    assert [call["event"] for call in calls] == ["purge", "start", "purge"]
    for call in (calls[0], calls[2]):
        assert call["argv"][0] == "purge" and call["argv"][2] == "-y"
        assert cloud._same_place(call["argv"][1], cloud.pull_dir())
        assert cloud._same_place(call["cwd"], cloud.pull_dir())
        assert call["env"] == calls[1]["env"]
    assert list(fake.projects.glob("*/*.jsonl")) == []
    assert cloud.read_list()["leftover"] is None


def test_the_store_keeps_the_clouds_lines_with_the_store_id_and_no_cwd(fake):
    lines = cloud_session("c", 4)
    fake.scenario(cloud=lines)
    pulled = pull()
    assert (pulled.answer, pulled.new_lines, pulled.lines_stored) == (cloud.OK, 5, 5)
    sid = cloud.store_id(KEY)
    assert stored_lines() == [{**line, "sessionId": sid} for line in lines]
    entry = cloud.entry_for(KEY)
    assert entry["state"] == cloud.LIVE and entry["lines_stored"] == 5
    assert entry["newest_line_at"] == "2026-12-01T10:04:30.000Z"
    assert cloud.store_dir().is_dir()


# --- the environment --------------------------------------------------------------------

def test_the_fake_lies_only_on_the_records_path_and_the_copy_is_looked_for_there(
        fake, monkeypatch, tmp_path):
    unit_path = "C:\\Windows\\System32" if WINDOWS else "/usr/bin:/bin"
    monkeypatch.setenv("PATH", _no_claude_path(unit_path))
    own_config = tmp_path / "own-claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(own_config))
    pulled = pull()
    assert pulled.answer == cloud.OK
    call = fake.calls("start")[0]
    assert call["env"]["PATH"] == str(fake.bin_dir)
    assert call["env"]["CLAUDE_CONFIG_DIR"] == str(fake.config_dir)
    assert all(Path(path).parent.parent == fake.projects
               for path in fake.calls("wrote")[0]["copies"])
    assert not own_config.exists()


def test_with_no_claude_on_the_records_path_the_pull_fails_and_runs_nothing(fake, tmp_path):
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    fake.record(PATH=str(empty))
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, cloudpull.NO_CLAUDE)
    assert fake.calls() == []
    assert cloud.entry_for(KEY)["last_answer_line"] == cloudpull.NO_CLAUDE


def test_the_pull_env_drops_moxi_and_session_names_and_takes_the_record(
        fake, monkeypatch):
    for name, value in {"MOXI_COMMS_AGENT": "agent-x", "MOXI_LAUNCH_ID": "l-1",
                        "MOXI_SUBCONSCIOUS_TURN": "t", "CLAUDECODE": "1",
                        "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_CODE_SSE_PORT": "1234",
                        "CLAUDE_CODE_OAUTH_TOKEN": "made-up-token",
                        "AI_AGENT": "claude-code", "CODEX_HOME": "/made/up/codex",
                        "UNRELATED_NAME": "kept"}.items():
        monkeypatch.setenv(name, value)
    record = fake.record(CODEX_HOME=None, XDG_CACHE_HOME=None)
    assert pull().answer == cloud.OK
    env = fake.calls("start")[0]["env"]
    assert {name for name in env if name.upper().startswith("MOXI_")} == {"MOXI_STARTED_BY"}
    assert {name for name in env if name.upper().startswith("CLAUDE")} == {
        "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN"}
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "made-up-token"
    assert "AI_AGENT" not in env
    assert "CODEX_HOME" not in env and "XDG_CACHE_HOME" not in env
    assert env["UNRELATED_NAME"] == "kept"
    for name, value in record.items():
        if not name.startswith("MOXI_"):
            assert env[name] == value


def test_pull_env_removes_every_moxi_name_and_sets_the_records_names(tmp_path):
    base = {"MOXI_HOME": "/m", "MOXI_SESSIONS_HOME": "/s", "MOXI_STARTED_BY": "x",
            "MOXI_ANYTHING_AT_ALL": "y", "CLAUDECODE": "1", "CLAUDE_CONFIG_DIR": "/mine",
            "AI_AGENT": "a", "PATH": "/unit/bin", "HOME": "/home/you", "KEEP": "k",
            "XDG_STATE_HOME": "/home/you/.state"}
    record = terminal.Record(tmp_path / "terminal.json",
                             {"PATH": "/term/bin", "HOME": "/home/you",
                              "MOXI_SESSIONS_HOME": "/record/s"}, "0.0.0")
    env = cloudpull.pull_env(base, record=record, is_windows=False)
    assert env == {"PATH": "/term/bin", "HOME": "/home/you", "KEEP": "k"}


def test_pull_env_folds_case_on_windows(tmp_path):
    base = {"Path": "C:\\unit", "moxi_comms_agent": "a", "Claude_Code_Entrypoint": "cli",
            "claude_config_dir": "C:\\mine", "ai_agent": "x", "Codex_Home": "C:\\codex",
            "SystemRoot": "C:\\Windows"}
    record = terminal.Record(tmp_path / "terminal.json",
                             {"PATH": "C:\\term", "CLAUDE_CONFIG_DIR": "C:\\term-claude"},
                             "0.0.0")
    env = cloudpull.pull_env(base, record=record, is_windows=True)
    assert env == {"PATH": "C:\\term", "CLAUDE_CONFIG_DIR": "C:\\term-claude",
                   "SystemRoot": "C:\\Windows"}


def test_pull_env_with_no_record_keeps_the_processs_own_values(tmp_path):
    base = {"PATH": "/own/bin", "CLAUDE_CONFIG_DIR": "/own/claude", "MOXI_HOME": "/m",
            "CLAUDECODE": "1", "XDG_DATA_HOME": "/own/data"}
    assert isinstance(terminal.read(), terminal.NoRecord)
    expected = {"PATH": "/own/bin", "CLAUDE_CONFIG_DIR": "/own/claude",
                "XDG_DATA_HOME": "/own/data"}
    assert cloudpull.pull_env(base, is_windows=False) == expected
    assert cloudpull.pull_env(base, record=None, use_record=False,
                              is_windows=False) == expected


def test_with_no_record_a_pull_uses_its_own_path_and_config_dir(
        fake, monkeypatch, tmp_path):
    terminal.read().path.unlink()
    monkeypatch.setenv("PATH", str(fake.bin_dir) + os.pathsep + os.environ["PATH"])
    own_config = tmp_path / "own-claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(own_config))
    assert pull().answer == cloud.OK
    call = fake.calls("start")[0]
    assert call["env"]["CLAUDE_CONFIG_DIR"] == str(own_config)
    assert Path(fake.calls("wrote")[0]["copies"][0]).parent.parent == own_config / "projects"


# --- finding the copy -------------------------------------------------------------------

def test_two_copies_or_none_fail_the_pull_and_store_nothing(fake):
    fake.scenario(copies=2)
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, cloudpull.MANY_COPIES)
    fake.scenario(copies=0)
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, cloudpull.NO_COPY)
    assert not cloud.store_path(cloud.store_id(KEY)).exists()
    assert cloud.entry_for(KEY)["failures"] == 2
    assert list(fake.projects.glob("*/*.jsonl")) == []


def test_a_copy_with_no_cloud_line_fails_the_pull(fake):
    fake.scenario(cloud=[])
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, cloudpull.NO_CLOUD_LINE)


def test_a_copy_whose_turn_answered_an_error_is_still_merged(fake, logged):
    fake.scenario(answer={"total_cost_usd": 0.0007, "is_error": True,
                          "result": "made-up usage limit text"}, exit=1,
                  stderr="made-up: the turn failed\n")
    pulled = pull()
    assert (pulled.answer, pulled.new_lines, pulled.cost_usd) == (cloud.OK, 5, 0.0007)
    assert any("answered an error" in line for line in logged)
    assert not any("made-up usage limit text" in line for line in logged)


def test_the_turns_cost_is_kept_and_summed(fake):
    pull()
    pull(add=False)
    entry = cloud.entry_for(KEY)
    assert entry["last_cost_usd"] == 0.0012
    assert entry["cost_usd_total"] == pytest.approx(0.0024)


def test_the_answers_result_text_is_never_logged_or_kept(fake, enabled, logged, capsys):
    secret = "RESULT-TEXT-made-up-41"
    fake.scenario(answer={"total_cost_usd": 0.001, "is_error": True, "result": secret})
    assert cli.main(["cloud", "pull", KEY]) == 0
    assert cli.main(["cloud", "pull", KEY, "--json"]) == 0
    assert cli.main(["cloud", "list", "--json"]) == 0
    fake.scenario(answer={"total_cost_usd": 0.001, "is_error": True, "result": secret},
                  copies=0, stderr="made-up failure\n")
    assert cli.main(["cloud", "pull", KEY]) == 1
    out = capsys.readouterr()
    assert secret not in out.out and secret not in out.err
    assert not any(secret in line for line in logged)
    kept = [cloud.list_path(), cloud.store_path(cloud.store_id(KEY))]
    for path in kept:
        assert secret not in path.read_text(encoding="utf-8")
    state = Path(cloud.state_dir())
    for path in state.rglob("*"):
        if path.is_file():
            assert secret.encode() not in path.read_bytes()


@pytest.mark.parametrize(("stderr", "answer"), [
    ("Error: Session not found\n", cloud.NOT_FOUND),
    ("Couldn't load the history of cloud session session_x: made up\n", cloud.NO_HISTORY),
    ("Error: invalid session ID\n", cloud.REFUSED),
])
def test_claude_codes_errors_are_kept_as_their_answers(fake, stderr, answer):
    fake.scenario(copies=0, stderr=stderr, exit=1, answer=None)
    pulled = pull()
    assert (pulled.answer, pulled.line) == (answer, stderr.strip())
    assert cloud.entry_for(KEY)["last_answer"] == answer


def test_any_other_error_is_failed_with_its_first_line_cut_at_200_characters(fake):
    long_line = "made-up failure " + "x" * 300
    fake.scenario(copies=0, stderr=f"\n{long_line}\nsecond line\n", exit=1, answer=None)
    pulled = pull()
    assert pulled.answer == cloud.FAILED
    assert pulled.line == long_line[:200]


def test_a_pull_is_stopped_at_the_bound_with_its_whole_process_tree(fake):
    fake.scenario(copies=0, child=True, sleep_before_s=120)
    began = time.monotonic()
    pulled = pull(wait_s=SHORT_WAIT_S)
    assert time.monotonic() - began < 60
    assert pulled.answer == cloud.FAILED
    assert pulled.line == f"no exit within {SHORT_WAIT_S} s"
    child = fake.child_pid()
    wait_for(lambda: not alive(child), PROC_WAIT_S, what="the fake's own child to end")
    assert not alive(fake.calls("start")[0]["pid"])


def test_a_killed_pulls_copy_is_merged_append_only_and_its_cut_line_skipped(fake):
    first = cloud_session("c", 4, summary=False)
    placeholder = cloud_line("c-held", "c-003", minute=4, text="in-flight placeholder")
    fake.scenario(cloud=[*first, placeholder])
    assert pull().answer == cloud.OK
    path = cloud.store_path(cloud.store_id(KEY))
    before = path.read_bytes()
    changed = [dict(line) for line in first[:3]]
    changed[2]["message"] = {"role": "user", "content": "made-up rewritten text"}
    newer = cloud_session("c", 2, start=10, parent="c-002", summary=False)
    fake.scenario(cloud=[*changed, *newer], own=False, cut_last=True, sleep_after_s=120)
    pulled = pull(wait_s=SHORT_WAIT_S, add=False)
    assert (pulled.answer, pulled.written, pulled.new_lines) == (cloud.OK, "append", 2)
    after = path.read_bytes()
    assert after.startswith(before)
    assert uuids(stored_lines()) == ["c-000", "c-001", "c-002", "c-003", "c-held",
                                     "c-010", "c-011"]
    assert "cut-line" not in after.decode()


# --- leftovers --------------------------------------------------------------------------

def leftover_copy(fake: Fake, lines: list[dict]) -> Path:
    """A copy a killed pull left in the record's projects root."""
    left_dir = fake.projects / project_name(str(cloud.pull_dir()))
    left_dir.mkdir(parents=True)
    path = left_dir / "1f0e0000-0000-4000-8000-00000000dead.jsonl"
    path.write_text("\n".join(build_copy(lines, cwd=str(cloud.pull_dir()),
                                         local_id="1f0e0000-dead", caller=CALLER))
                    + "\n", encoding="utf-8")
    old = time.time() - 3600
    os.utime(path, (old, old))
    return path


def test_a_killed_pulls_data_is_purged_first(fake):
    cloud.pull_dir().mkdir(parents=True, exist_ok=True)
    left = leftover_copy(fake, cloud_session("old", 2))
    pulled = pull()
    assert pulled.answer == cloud.OK and pulled.leftover is None
    assert not left.exists()
    assert uuids(stored_lines()) == uuids(cloud_session())
    assert fake.calls()[0]["event"] == "purge"


def test_a_leftover_copy_is_warned_of_and_the_pull_goes_on(fake, logged):
    cloud.pull_dir().mkdir(parents=True, exist_ok=True)
    left = leftover_copy(fake, cloud_session("old", 2))
    fake.scenario(purge_keeps=True)
    pulled = pull()
    assert pulled.answer == cloud.OK
    assert uuids(stored_lines()) == uuids(cloud_session())
    assert left.exists()
    assert cloud.read_list()["leftover"] is not None
    assert any("left at" in line for line in logged)
    fake.scenario()
    pulled = pull(add=False)
    assert pulled.leftover is None and cloud.read_list()["leftover"] is None
    assert not left.exists()


def test_only_project_dirs_that_may_hold_a_copy_are_read(fake, monkeypatch):
    """A folder named from another path is never opened; one named from the pull folder,
    or long enough for Claude Code to have shortened it, is."""
    other = fake.projects / project_name("/home/you/work")
    shortened = fake.projects / ("-made-up" * 26)
    for project_dir in (other, shortened):
        project_dir.mkdir(parents=True)
        transcript = project_dir / f"{CALLER}.jsonl"
        transcript.write_text(json.dumps({"cwd": "/home/you/work"}) + "\n", encoding="utf-8")
    read: list[str] = []
    head_cwd = cloud.head_cwd
    monkeypatch.setattr(cloud, "head_cwd",
                        lambda path: read.append(Path(path).parent.name) or head_cwd(path))
    pulled = pull()
    assert pulled.answer == cloud.OK
    assert uuids(stored_lines()) == uuids(cloud_session())
    assert other.name not in read
    assert shortened.name in read
    assert any(cloud.PULL_DIR_NAME in name for name in read)


# --- the list's side and the timer ------------------------------------------------------

def test_a_pull_that_wrote_tells_the_hearers_its_store_id(fake, enabled, monkeypatch):
    told: list[tuple] = []

    class Hearer:
        name = "made-up"

        def load(self):
            return lambda harness, sessions: told.append((harness, sessions))

    monkeypatch.setattr(modules, "extensions",
                        lambda group: [Hearer()] if group == "moxi.sessions.stored" else [])
    cloudpull.cloud_pull(KEY)
    cloudpull.cloud_pull(KEY)
    assert told == [("claude", (cloud.store_id(KEY),))]


def test_a_hand_pull_records_an_unlisted_session_with_the_form_given(fake, enabled):
    given = "cse_" + KEY.removeprefix("session_")
    [pulled] = cloudpull.cloud_pull(given)
    assert pulled.answer == cloud.OK
    entry = cloud.entry_for(KEY)
    assert (entry["form"], entry["sources"]) == ("cse", ["hand"])


@pytest.mark.parametrize("state", [cloud.UNPULLABLE, cloud.FAILING, cloud.SETTLED])
def test_a_hand_pull_brings_a_session_back_to_live(fake, enabled, state):
    cloud.cloud_add(KEY, source="startup")

    def mark(doc):
        entry = doc["sessions"][cloud.HARNESS][KEY]
        entry.update(state=state, misses=3 if state == cloud.UNPULLABLE else 0,
                     failures=3 if state == cloud.FAILING else 0,
                     interval_s=cloud.INTERVAL_MAX_S)

    cloud.change(mark)
    [pulled] = cloudpull.cloud_pull(KEY)
    assert pulled.answer == cloud.OK
    entry = cloud.entry_for(KEY)
    assert (entry["state"], entry["misses"], entry["failures"]) == (cloud.LIVE, 0, 0)
    assert entry["interval_s"] == cloud.INTERVAL_MIN_S


def test_the_timers_run_pulls_every_due_session(fake, enabled):
    cloud.cloud_add(KEY, source="startup")
    cloud.cloud_add(KEY_B, source="startup")
    assert cli.main(["cloud", "pull"]) == 0
    assert sorted(call["session"] for call in fake.calls("start")) == sorted([KEY, KEY_B])
    assert cli.main(["cloud", "pull"]) == 0
    assert len(fake.calls("start")) == 2


def test_a_failed_pull_exits_1(fake, enabled, capsys):
    fake.scenario(copies=0, stderr="made-up failure\n", exit=1, answer=None)
    assert cli.main(["cloud", "pull", KEY]) == 1
    assert "failed" in capsys.readouterr().out
    fake.scenario(copies=0, stderr="Session not found\n", exit=1, answer=None)
    assert cli.main(["cloud", "pull", KEY]) == 0


def test_the_timers_script_exits_1_when_a_pull_failed(fake, enabled):
    from moxi_sessions import cloudcli

    cloud.cloud_add(KEY, source="startup")
    fake.scenario(copies=0, stderr="made-up failure\n", exit=1, answer=None)
    assert cloudcli.timer_main(["--due"]) == 1


# --- the locks --------------------------------------------------------------------------

def _pull_child(key: str) -> subprocess.Popen:
    """`moxi sessions cloud pull KEY` in a process of its own."""
    code = "import sys\nfrom moxi_sessions import cli\nsys.exit(cli.main(sys.argv[1:]))\n"
    return subprocess.Popen([sys.executable, "-c", code, "cloud", "pull", key],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_one_pull_runs_at_a_time(fake, enabled):
    fake.scenario(sleep_after_s=1.0)
    children = [_pull_child(KEY), _pull_child(KEY_B)]
    try:
        for child in children:
            out, err = child.communicate(timeout=60)
            assert child.returncode == 0, err
    finally:
        for child in children:
            child.kill()
    spans = {}
    for call in fake.calls():
        if call["event"] in ("start", "end"):
            spans.setdefault(call["session"], {})[call["event"]] = call["at"]
    (a_start, a_end), (b_start, b_end) = sorted(
        (span["start"], span["end"]) for span in spans.values())
    assert a_end <= b_start


def test_a_list_write_completes_while_a_pull_holds_the_pull_lock(fake):
    cloud.cloud_add(KEY, source="startup")
    fake.scenario(sleep_after_s=3.0)
    done: list[cloudpull.Pulled] = []
    puller = threading.Thread(target=lambda: done.append(cloudpull.pull(KEY, wait_s=WAIT_S)))
    puller.start()
    try:
        wait_for(lambda: fake.calls("wrote"), PROC_WAIT_S, what="the fake to write its copy")
        began = time.monotonic()
        cloud.cloud_add(KEY_B, source="hand")
        cloud.cloud_add(KEY, source="hand")
        assert time.monotonic() - began < 2.0
        assert not done
    finally:
        puller.join(60)
    assert done[0].answer == cloud.OK
    assert cloud.entry_for(KEY)["sources"] == ["startup", "hand"]
    assert cloud.entry_for(KEY_B) is not None


def test_remove_waits_for_a_merge_of_the_same_session(fake, enabled):
    cloud.cloud_add(KEY, source="hand")
    fake.scenario(sleep_after_s=2.0)
    child = _pull_child(KEY)
    try:
        wait_for(lambda: fake.calls("wrote"), PROC_WAIT_S, what="the fake to write its copy")
        entry = cloudpull.remove(KEY)
        assert entry is not None and entry["key"] == KEY
        assert child.wait(60) == 0
    finally:
        child.kill()
        child.communicate()
    assert not cloud.store_path(cloud.store_id(KEY)).exists()
    assert cloud.entry_for(KEY) is None


def test_a_leftover_the_last_purge_removes_is_no_leftover(fake):
    cloud.pull_dir().mkdir(parents=True, exist_ok=True)
    left = leftover_copy(fake, cloud_session("old", 2))
    fake.scenario(purge_keeps=1)
    pulled = pull()
    assert pulled.answer == cloud.OK
    assert uuids(stored_lines()) == uuids(cloud_session())
    assert not left.exists()
    assert pulled.leftover is None and cloud.read_list()["leftover"] is None


def test_a_copy_is_found_by_the_systems_clock_whatever_clock_keeps_the_list(fake):
    cloud.cloud_add(KEY, source="hand")
    later = time.time() + 86400
    pulled = cloudpull.pull(KEY, wait_s=WAIT_S, now=lambda: later)
    assert pulled.answer == cloud.OK
    assert cloud.entry_for(KEY)["last_pull_at"] == cloud.now_stamp(later)


def test_a_refused_pull_exits_1(fake, enabled):
    fake.scenario(copies=0, stderr="Error: invalid session ID\n", exit=1, answer=None)
    assert cli.main(["cloud", "pull", KEY]) == 1


# --- the store --------------------------------------------------------------------------

def test_both_forms_and_every_pull_reach_one_stored_copy(fake, enabled):
    suffix = KEY.removeprefix("session_")
    assert cloudpull.cloud_pull(f"cse_{suffix}")[0].answer == cloud.OK
    fake.scenario(cloud=cloud_session("c", 6))
    [second] = cloudpull.cloud_pull(f"https://claude.ai/code/{KEY}?from=made-up")
    assert (second.answer, second.written, second.new_lines) == (cloud.OK, "rewrite", 2)
    [third] = cloudpull.cloud_pull(KEY)
    assert (third.answer, third.written, third.new_lines) == (cloud.OK, "same", 0)
    assert [call["session"] for call in fake.calls("start")] == [KEY, KEY, KEY]
    local_ids = {Path(call["copies"][0]).stem for call in fake.calls("wrote")}
    assert len(local_ids) == 3
    assert cloud.parse(f"cse_{suffix}") == (KEY, "cse")
    assert list(cloud.store_dir().glob("*.jsonl")) == [cloud.store_path(cloud.store_id(KEY))]
    assert uuids(stored_lines()) == uuids(cloud_session("c", 6))
    assert {line["sessionId"] for line in stored_lines()} == {cloud.store_id(KEY)}
    assert [(entry["key"], entry["form"]) for entry in cloud.entries()] == [(KEY, "cse")]


def test_a_store_that_cant_be_replaced_fails_the_pull_and_stays_as_it_was(fake, monkeypatch):
    from moxi import files

    fake.scenario(cloud=[*cloud_session("c", 2, summary=False),
                         cloud_line("c-wait", "c-001", minute=2)])
    assert pull().answer == cloud.OK
    path = cloud.store_path(cloud.store_id(KEY))
    before = path.read_bytes()
    fake.scenario(cloud=[*cloud_session("c", 2, summary=False),
                         cloud_line("c-real", "c-001", minute=2)])

    replace = files.replace

    def refuse(src, dst):
        if Path(dst) == path:
            raise PermissionError(13, "made-up: a reader holds the file", str(dst))
        replace(src, dst)

    monkeypatch.setattr(files, "replace", refuse)
    pulled = pull(add=False)
    assert pulled.answer == cloud.FAILED
    assert pulled.line.startswith("the store couldn't be written")
    assert path.read_bytes() == before
    assert list(fake.projects.glob("*/*.jsonl")) == []


def test_a_session_removed_before_its_pull_is_not_pulled_or_stored(fake, enabled,
                                                                    monkeypatch):
    cloud.cloud_add(KEY, source="startup")
    cloud.cloud_add(KEY_B, source="startup")
    settle_due = cloudpull.settle_due

    def then_remove(**kwargs):
        due = settle_due(**kwargs)
        cloudpull.remove(KEY)
        return due

    monkeypatch.setattr(cloudpull, "settle_due", then_remove)
    pulled = cloudpull.cloud_pull()
    assert [p.key for p in pulled] == [KEY_B]
    assert [call["session"] for call in fake.calls("start")] == [KEY_B]
    assert not cloud.store_path(cloud.store_id(KEY)).exists()
    assert cloud.entry_for(KEY) is None
    gone = cloudpull.pull(KEY, wait_s=WAIT_S)
    assert (gone.answer, gone.line) == (cloud.FAILED, cloudpull.NOT_LISTED)

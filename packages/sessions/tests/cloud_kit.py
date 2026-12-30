"""A fake `claude` for the tests that pull a cloud Claude Code session.

The fake is a small Python program in a folder of its own that only the terminal record's
`PATH` names (a `/bin/sh` script, or a `.cmd` shim on Windows, starts it), beside a `git`
that starts the machine's own. It answers `purge <folder> -y` by removing the copies whose
head names that folder under `$CLAUDE_CONFIG_DIR/projects`, and `-p --teleport <id> ...` by
writing a copy there built from the line shapes a real pull's copy holds (`build_copy`),
all text made up, and printing the JSON answer with the three numbers a pull is judged by
(`ANSWER`, all zero). What it does is driven by `scenario.json` beside it:

- `cloud`, the cloud's lines, and `copies`, how many copies it writes;
- `answer`, what it prints: a dict as JSON, a str as it is, None nothing;
- `stderr` and `exit`; `refuse(text)` gives a refusal: that text, exit 1, no answer, no copy;
- `wants`, the repository it wants a checkout of: it refuses in Claude Code's words unless
  the folder it runs in is a git repository whose `origin` names it;
- `made_up`, the two lines Claude Code makes up at the end of a copy while a call runs;
- `no_cwd`, a transcript whose lines name no folder; `is_killed`, an end by a signal;
- `sleep_before_s`, `sleep_after_s` and `child`, a hang and a process of its own.

`sessions` holds changes for one session's key, and `homes` changes for the runs whose
`CLAUDE_CONFIG_DIR` is a folder of that name, an account's. Each call it saw (its argv, environment,
working folder, that folder's names and `origin`, and whether its stdin was closed) is
appended to `calls.jsonl`. No test teleports and no test runs a model.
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
import time
from pathlib import Path

import pytest
from moxi import terminal

from moxi_sessions import cli, cloud, cloudcli, cloudmerge, cloudpull, cloudstop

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
ANSWER = {"type": "result", "is_error": False, "num_turns": 0, "total_cost_usd": 0,
          "modelUsage": {}, "result": "made-up: the model in use"}
#: The same from a run that used a model.
SPENT = {**ANSWER, "num_turns": 1, "total_cost_usd": 0.0034,
         "modelUsage": {"claude-model-x": {"costUSD": 0.0034}}}


# --- the copy's lines -------------------------------------------------------------------

def cloud_line(uid: str, parent: str | None, *, kind: str = "user", minute: int = 0,
               text: str = "made-up text") -> dict:
    """One line the cloud session wrote, as the copy holds it before its `sessionId` and
    `cwd` are added."""
    line = {"parentUuid": parent, "isSidechain": False, "type": kind, "uuid": uid,
            "timestamp": f"2026-12-01T10:{minute:02d}:00.000Z", "remoteSourced": True,
            "entrypoint": "sdk-cli"}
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
             "message": {"role": "user", "content": "<command-name>/model</command-name>"}},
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
import datetime
import json
import os
import re
import signal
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
           "names": sorted(os.listdir()), "origin": origin(),
           "at": time.time(), **fields}
    with open(HERE / "calls.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def origin():
    """The `origin` of the repository in this folder, "" for one with none, None for no
    repository."""
    config = Path(".git", "config")
    if not config.is_file():
        return None
    for raw in config.read_text(encoding="utf-8").splitlines():
        name, _, value = raw.strip().partition(" = ")
        if name == "url":
            return value
    return ""


def made_up():
    now = datetime.datetime.now(datetime.UTC).isoformat().replace("+00:00", "Z")
    return [{"parentUuid": "made-up", "type": kind, "uuid": str(uuid.uuid4()),
             "timestamp": now, "remoteSourced": True, "version": "9.9.9",
             "message": {"role": kind, "content": text}}
            for kind, text in (("user", "[Tool call result not in this copy]"),
                               ("assistant", "No response requested."))]


def scenario(key=None):
    path = HERE / "scenario.json"
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {**doc, **doc.get("sessions", {}).get(key or "", {}),
            **doc.get("homes", {}).get(config_dir().name, {})}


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
    wants = sc.get("wants")
    if wants and not (origin() or "").endswith("/" + wants):
        sys.stderr.write(f"Run claude --teleport {key} from a checkout of {wants}.\n")
        log("end", session=key)
        return 1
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
        lines = build_copy(sc.get("cloud", []) + (made_up() if sc.get("made_up") else []), cwd=os.getcwd(), local_id=local_id,
                           caller=sc.get("caller", ""), own=sc.get("own", True),
                           cut_last=sc.get("cut_last", False))
        if sc.get("no_cwd"):
            lines = [json.dumps({"type": "queue-operation", "sessionId": local_id})]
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
        print(answer if isinstance(answer, str) else json.dumps(answer))
    log("end", session=key)
    if sc.get("is_killed"):
        sys.stdout.flush()
        os.kill(os.getpid(), signal.SIGTERM)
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

    def __init__(self, tmp_path: Path, short_base_dir: Path, write_record):
        self.bin_dir = tmp_path / "terminal-bin"
        self.bin_dir.mkdir()
        #: The terminal record's `CLAUDE_CONFIG_DIR`, where the fake writes its copies: in
        #: the short folder, for their paths' length (see `short_base_dir`).
        self.config_dir = short_base_dir / "c"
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
        self._add_git()
        self._write_record = write_record

    def _add_git(self) -> None:
        """Put a `git` that starts the machine's own beside the fake."""
        git = shutil.which("git")
        assert git is not None, "these tests need git"
        if WINDOWS:
            (self.bin_dir / "git.cmd").write_text(f'@"{git}" %*\r\n', encoding="utf-8")
        else:
            shim = self.bin_dir / "git"
            shim.write_text(f"#!/bin/sh\nexec {shlex.quote(git)} \"$@\"\n", encoding="utf-8")
            shim.chmod(0o755)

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

    def refuse(self, text: str, **doc) -> None:
        """Refuse as Claude Code does before a session begins."""
        self.scenario(copies=0, stderr=text, exit=1, answer=None, **doc)

    def calls(self, event: str | None = None) -> list[dict]:
        path = self.bin_dir / "calls.jsonl"
        if not path.exists():
            return []
        rows = [json.loads(raw) for raw in path.read_text(encoding="utf-8").splitlines()]
        return [row for row in rows if event is None or row["event"] == event]

    def child_pid(self) -> int:
        return int((self.bin_dir / "child.pid").read_text())


def no_claude_path(value: str) -> str:
    """`value`, a `PATH`, without any folder holding a `claude`: no test may start the
    real one."""
    return os.pathsep.join(part for part in value.split(os.pathsep)
                           if part and not shutil.which("claude", path=part))


@pytest.fixture
def fake(tmp_path, short_base_dir, terminal_record, monkeypatch, _sessions_logger) -> Fake:
    """A fake `claude` on the terminal record's `PATH`, never this process's; the record
    written and a one-copy scenario of `cloud_session()`."""
    made = Fake(tmp_path, short_base_dir, terminal_record)
    monkeypatch.setenv("PATH", no_claude_path(os.environ.get("PATH", "")))
    made.record()
    made.scenario()
    return made


@pytest.fixture
def enabled(own_config) -> Path:
    """`cloud.enabled` on, with a short `cloud.pull_wait_s`."""
    from conftest import write_config

    return write_config(own_config, f"[cloud]\nenabled = true\npull_wait_s = {WAIT_S}\n")


@pytest.fixture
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


def assert_nothing_starts(fake) -> dict:
    """Every way to a pull starts no `claude`, not even a purge; returns the stop."""
    before = len(fake.calls())
    with pytest.raises(cloudstop.Stopped):
        cloudpull.cloud_pull(KEY_B)
    with pytest.raises(cloudstop.Stopped):
        cloudpull.cloud_pull()
    with pytest.raises(cloudstop.Stopped):
        cloudpull.pull(KEY_B, wait_s=SHORT_WAIT_S)
    assert cli.main(["cloud", "pull", KEY_B]) == 3
    assert cloudcli.timer_main(["--due"]) == 0
    assert len(fake.calls()) == before
    stop = cloudstop.stopped()
    assert stop is not None
    return stop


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

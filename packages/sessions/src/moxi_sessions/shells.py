"""Background shells from Claude Code transcripts and Codex rollouts.

`ShellCatalog.read_session` reads a session's own file and the files of its subagents or
spawned threads. Each file is read forward once, then only from its kept byte offset when
the harness appends complete lines, with the keeping `moxi_sessions.catalog` already has
(its window, digest and still-bytes check); at most `catalog.OPENED_MAX` sources are kept,
least recently read dropped. Claude Code keeps output in a separate temporary file,
so the catalog copies an ended shell's tail into `shell-tails.jsonl` on the first read that
can see it. Codex writes an ended shell's output into the rollout and needs no copy.

A Cowork `audit.jsonl` reads as a transcript does, as the sessions reader maps it: a
result's `tool_use_result` is its `toolUseResult`, a line with no `timestamp` takes its
`_audit_timestamp`, and each subagent read from the log (by its `parent_tool_use_id`) is
read and kept apart from the main session under `<path>#<agent id>`.
"""

from __future__ import annotations

import copy
import json
import os
import re
import stat
import threading
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import unquote, urlparse

from moxi import files
from moxi.paths import Layout

from . import catalog, claude, cowork, find as finding
from .shape import CLAUDE, CODEX, OPENCODE
from .source import Source

TAIL_MAX_BYTES = 4096
COMMAND_MAX_CHARS = 1000
DESCRIPTION_MAX_CHARS = 200
SHELLS_MAX = 200
STORE_MAX_BYTES = 4_000_000
STORE_NAME = "shell-tails.jsonl"

_NOTIFICATION = re.compile(r"<task-notification>.*?(?:</task-notification>|\Z)", re.S)
_TAG = re.compile(r"<(task-id|tool-use-id|output-file|status|summary)>(.*?)</\1>", re.S)
_EXIT = re.compile(
    r'(?:completed \(exit code|failed with exit code)\s+(-?\d+)(?=[^\d]|\Z)')
_TEXT_PROCESS = re.compile(
    r"^(?:process|command) (?:is )?(?:still )?running (?:with |as )?"
    r"(?:session|process) ID[: ]+([A-Za-z0-9_-]+)\b", re.I | re.M)


def cut_tail(data: bytes) -> tuple[str, bool]:
    """The last output bytes, beginning at a line, decoded as UTF-8 with replacement."""
    if len(data) <= TAIL_MAX_BYTES:
        return data.decode("utf-8", "replace"), False
    held = data[-TAIL_MAX_BYTES:]
    line = held.find(b"\n")
    held = b"" if line < 0 else held[line + 1:]
    return held.decode("utf-8", "replace"), True


def _tail_path(env: Mapping[str, str] | None = None) -> Path:
    return Layout("sessions").state_dir(env) / STORE_NAME


def _store_key(harness: Any, session: Any, agent: Any, shell_id: Any,
               ended_at: Any) -> tuple[Any, ...]:
    return harness, session, agent, str(shell_id), ended_at


class ShellTailStore:
    """The bounded kept tails, indexed from the current and one older generation."""

    def __init__(self, path: str | os.PathLike | None = None, *,
                 max_bytes: int = STORE_MAX_BYTES):
        self.path = Path(path) if path is not None else _tail_path()
        self.max_bytes = max_bytes
        self._stamp: tuple[Any, ...] | None = None
        self._records: dict[tuple[Any, ...], dict[str, Any]] = {}
        self._lock = threading.RLock()

    def _file_stamp(self) -> tuple[Any, ...]:
        out: list[Any] = []
        for path in (self.path.with_name(self.path.name + ".1"), self.path):
            try:
                st = os.stat(path)
                out.append((st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns))
            except FileNotFoundError:
                out.append(None)
            except OSError as exc:
                out.append((type(exc).__name__, str(exc)))
        return tuple(out)

    def _load(self) -> None:
        stamp = self._file_stamp()
        if stamp == self._stamp:
            return
        records: dict[tuple[Any, ...], dict[str, Any]] = {}
        for record in files.read_records(self.path):
            if not all(name in record for name in
                       ("harness", "session", "agent", "id", "ended_at", "tail",
                        "tail_cut", "tail_at")):
                continue
            records[_store_key(record["harness"], record["session"], record["agent"],
                               record["id"], record["ended_at"])] = record
        self._records = records
        self._stamp = stamp

    def find(self, harness: str, session: str, agent: str | None, shell_id: str,
             ended_at: float | None) -> dict[str, Any] | None:
        with self._lock:
            self._load()
            record = self._records.get(_store_key(harness, session, agent, shell_id,
                                                  ended_at))
            return None if record is None else dict(record)

    def keep(self, record: dict[str, Any]) -> None:
        with self._lock:
            files.private_dir(self.path.parent)
            files.append_record(self.path, record, max_bytes=self.max_bytes)
            self._stamp = None
            self._load()


@dataclass
class _Call:
    name: str | None
    command: str | None
    cwd: str | None
    at: float | None
    position: int = 0


@dataclass
class _End:
    at: float | None
    status: str | None
    summary: str | None
    output_path: str | None
    position: int


@dataclass
class _ClaudeShell:
    shell_id: str
    command: str | None
    description: str | None
    started_at: float | None
    output_path: str | None
    queued: _End | None = None
    delivered: _End | None = None


@dataclass
class _CodexShell:
    shell_id: str
    command: str | None
    cwd: str | None
    started_at: float | None
    answer_tail: str | None
    answer_at: float | None
    status: str = "open"
    ended_at: float | None = None
    exit_code: int | None = None
    end_tail: str | None = None


def _content_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(filter(None, (_content_text(item) for item in value)))
    if isinstance(value, Mapping):
        for key in ("text", "output", "content"):
            if key in value:
                text = _content_text(value[key])
                if text:
                    return text
    return ""


def _output_path(text: str, shell_id: str) -> str | None:
    escaped = re.escape(f"{shell_id}.output")
    match = re.search(
        rf"(?:^|[\s\"'=<>])((?:[A-Za-z]:[\\/]|/)[^\r\n<>\"']*?{escaped})"
        rf"(?=$|[\s<>\"'.])", text)
    return match.group(1).strip() if match else None


def _notices(text: Any) -> list[dict[str, str]]:
    if not isinstance(text, str):
        return []
    out = []
    for found in _NOTIFICATION.finditer(text):
        tags: dict[str, str] = {}
        for name, value in _TAG.findall(found.group()):
            tags.setdefault(name, value.strip())
        out.append(tags)
    return out


class _ClaudeScan:
    def __init__(self) -> None:
        self.calls: dict[str, tuple[str | None, str | None, float | None]] = {}
        self.shells: list[_ClaudeShell] = []
        self.by_id: dict[str, _ClaudeShell] = {}
        self.position = 0

    def _clone(self) -> _ClaudeScan:
        clone = _ClaudeScan()
        clone.calls = dict(self.calls)
        clone.shells = [copy.copy(shell) for shell in self.shells]
        twins = {id(old): new for old, new in zip(self.shells, clone.shells)}
        clone.by_id = {pid: twins[id(shell)] for pid, shell in self.by_id.items()}
        clone.position = self.position
        return clone

    def feed(self, entry: dict[str, Any]) -> None:
        self.position += 1
        kind = entry.get("type")
        at = claude.parse_timestamp(entry.get("timestamp"))
        if kind == "assistant":
            message = entry.get("message")
            content = message.get("content") if isinstance(message, Mapping) else None
            for block in content if isinstance(content, list) else ():
                if (isinstance(block, Mapping) and block.get("type") == "tool_use"
                        and block.get("name") == "Bash" and isinstance(block.get("id"), str)):
                    tool_input = block.get("input")
                    tool_input = tool_input if isinstance(tool_input, Mapping) else {}
                    command = tool_input.get("command")
                    description = tool_input.get("description")
                    self.calls[block["id"]] = (
                        command if isinstance(command, str) else None,
                        description if isinstance(description, str) else None, at)
            return
        if kind == "user":
            self._result(entry)
            origin = entry.get("origin")
            if isinstance(origin, Mapping) and origin.get("kind") == "task-notification":
                message = entry.get("message")
                text = _content_text(message.get("content")) if isinstance(
                    message, Mapping) else ""
                self._ends(_notices(text), at, queued=False)
            return
        if kind == "queue-operation" and entry.get("operation") == "enqueue":
            self._ends(_notices(entry.get("content")), at, queued=True)

    def _result(self, entry: dict[str, Any]) -> None:
        result = entry.get("toolUseResult")
        if not isinstance(result, Mapping):
            return
        task = result.get("backgroundTaskId")
        if not isinstance(task, (str, int)) or isinstance(task, bool):
            return
        call_id = entry.get("sourceToolUseID")
        if not isinstance(call_id, str):
            message = entry.get("message")
            content = message.get("content") if isinstance(message, Mapping) else None
            call_id = next((block.get("tool_use_id") for block in content or ()
                            if isinstance(block, Mapping)
                            and isinstance(block.get("tool_use_id"), str)), None)
        call = self.calls.get(call_id, (None, None, None))
        shell_id = str(task)
        text = _content_text(entry.get("message"))
        shell = _ClaudeShell(shell_id, call[0], call[1], call[2],
                             _output_path(text, shell_id))
        self.shells.append(shell)
        self.by_id[shell_id] = shell

    def _ends(self, notices: list[dict[str, str]], at: float | None, *, queued: bool) -> None:
        for tags in notices:
            shell_id = tags.get("task-id")
            shell = self.by_id.get(shell_id or "")
            if shell is None:
                continue
            ended = _End(at, tags.get("status"), tags.get("summary"),
                         tags.get("output-file"), self.position)
            if ended.output_path:
                shell.output_path = ended.output_path
            if queued:
                shell.queued = ended
            elif shell.queued is None:
                shell.delivered = ended


def _decode_tool_input(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except ValueError:
            return {}
        return decoded if isinstance(decoded, Mapping) else {}
    return {}


def _answer_blocks(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        if "session_id" in value or "exit_code" in value:
            return [json.dumps(value)]
        text = _content_text(value)
        return [text] if text else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            out.extend(_answer_blocks(item))
        return out
    return []


class _Answer(NamedTuple):
    process: str | None
    exited: bool
    exit_code: Any
    output: str | None


def _exec_result(obj: Any, *, script: bool) -> _Answer | None:
    if not isinstance(obj, Mapping):
        return None
    output = obj.get("output")
    output = output if isinstance(output, str) else None
    if not script:
        wall = obj.get("wall_time_seconds")
        if output is None or not isinstance(wall, (int, float)) or isinstance(wall, bool):
            return None
    process = obj.get("session_id")
    named = (str(process) if isinstance(process, int) and not isinstance(process, bool)
             else None)
    if "exit_code" in obj:
        return _Answer(named, exited=True, exit_code=obj.get("exit_code"), output=output)
    if named is not None:
        return _Answer(named, exited=False, exit_code=None, output=output)
    return None


def _background_answer(value: Any, call_name: str | None) -> _Answer | None:
    """The exec answer in a tool's output: an exit when it has `exit_code`, else a
    running process when it names an integer `session_id`. A script prints its own JSON
    with fields it picks, so a script block is read by those two fields alone."""
    kind = call_name.rsplit(".", 1)[-1] if call_name else None
    if kind not in ("exec_command", "exec", "write_stdin", "wait"):
        return None
    script = kind == "exec"
    for block in _answer_blocks(value):
        text = block.strip()
        if not text.startswith("{"):
            continue
        try:
            obj = json.loads(text)
        except ValueError:
            continue
        result = _exec_result(obj, script=script)
        if result is not None:
            return result
    if script:
        return None
    text = _content_text(value)
    header, marker, body = text.partition("\nOutput:")
    match = _TEXT_PROCESS.search(header if marker else text)
    if match:
        tail = body.strip() if marker else None
        return _Answer(match.group(1), exited=False, exit_code=None, output=tail or None)
    return None


def _file_uri(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    if parsed.scheme != "file":
        return value
    path = unquote(parsed.path)
    if os.name == "nt" and re.match(r"^/[A-Za-z]:", path):
        path = path[1:]
    if parsed.netloc:
        path = f"//{parsed.netloc}{path}"
    return str(Path(path))


def _duration_s(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, Mapping):
        seconds = value.get("secs", value.get("seconds"))
        nanos = value.get("nanos", value.get("nanoseconds", 0))
        if isinstance(seconds, (int, float)) and isinstance(nanos, (int, float)):
            return float(seconds) + float(nanos) / 1_000_000_000
    if isinstance(value, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?s", value):
        return float(value[:-1])
    return None


class _CodexScan:
    """Codex shells from one rollout, fed line by line.

    A start answer naming a process opens its shell; a poll answer only updates it; an
    answer with `exit_code` is an exit and closes the shell it names. An `item_completed`
    end closes the open shell for its process. An end written while the call that will
    name its process is still waiting for its answer is held until that answer comes;
    once every call written before it has its answer, no answer can claim it, and it is
    dropped. A poll cell's answer that names a process whose end came after the cell was
    called names that ended shell and opens nothing.
    """

    def __init__(self) -> None:
        self.calls: dict[str, _Call] = {}
        self.shells: list[_CodexShell] = []
        self.open: dict[str, _CodexShell] = {}
        self.exited: dict[str, _CodexShell] = {}
        self.closed: dict[str, int] = {}
        self.waiting: dict[str, int] = {}
        self.pending: dict[str, list[dict[str, Any]]] = {}
        self.position = 0

    def _clone(self) -> _CodexScan:
        clone = _CodexScan()
        clone.calls = dict(self.calls)
        clone.shells = [copy.copy(shell) for shell in self.shells]
        twins = {id(old): new for old, new in zip(self.shells, clone.shells)}
        clone.open = {pid: twins[id(shell)] for pid, shell in self.open.items()}
        clone.exited = {pid: twins[id(shell)] for pid, shell in self.exited.items()}
        clone.closed = dict(self.closed)
        clone.waiting = dict(self.waiting)
        clone.pending = {pid: list(ends) for pid, ends in self.pending.items()}
        clone.position = self.position
        return clone

    def feed(self, entry: dict[str, Any]) -> None:
        self.position += 1
        payload = entry.get("payload")
        if not isinstance(payload, Mapping):
            return
        kind = entry.get("type")
        sub = payload.get("type")
        at = claude.parse_timestamp(entry.get("timestamp"))
        if kind == "response_item" and sub in ("function_call", "custom_tool_call"):
            self._call(payload, at)
        elif kind == "response_item" and sub in (
                "function_call_output", "custom_tool_call_output"):
            self._output(payload, at)
        elif kind == "event_msg" and sub == "item_completed":
            self._end(payload.get("item"), at)

    def _call(self, payload: Mapping[str, Any], at: float | None) -> None:
        call_id = payload.get("call_id")
        if not isinstance(call_id, str):
            return
        name = payload.get("name") if isinstance(payload.get("name"), str) else None
        tool_input = _decode_tool_input(payload.get("arguments", payload.get("input")))
        kind = name.rsplit(".", 1)[-1] if name is not None else None
        direct = kind == "exec_command"
        command = tool_input.get("cmd") if direct else None
        cwd = tool_input.get("workdir") if direct else None
        self.calls[call_id] = _Call(name,
                                    command if isinstance(command, str) else None,
                                    cwd if isinstance(cwd, str) else None, at,
                                    self.position)
        if kind in ("exec_command", "exec"):
            self.waiting[call_id] = self.position

    def _output(self, payload: Mapping[str, Any], at: float | None) -> None:
        call_id = payload.get("call_id")
        call = self.calls.get(call_id) if isinstance(call_id, str) else None
        if isinstance(call_id, str):
            self.waiting.pop(call_id, None)
        answer = _background_answer(payload.get("output"), call.name if call else None)
        if call is not None and answer is not None and answer.process is not None:
            if answer.exited:
                self._exit(answer, at)
            else:
                self._running(answer, call, at)
        self._drop_unclaimed()

    def _running(self, answer: _Answer, call: _Call, at: float | None) -> None:
        process = answer.process
        active = self.open.get(process)
        if active is not None:
            active.answer_tail = answer.output
            active.answer_at = at
            return
        kind = call.name.rsplit(".", 1)[-1] if call.name is not None else None
        if kind in ("write_stdin", "wait"):
            return
        if kind == "exec" and self.closed.get(process, -1) > call.position:
            return
        shell = _CodexShell(process, call.command, call.cwd, call.at, answer.output, at)
        self.shells.append(shell)
        self.exited.pop(process, None)
        record = self._claim(process, call.position)
        if record is None:
            self.open[process] = shell
            return
        self._apply_end(shell, record)
        self.closed[process] = record["position"]

    def _exit(self, answer: _Answer, at: float | None) -> None:
        process = answer.process
        shell = self.open.pop(process, None)
        if shell is None:
            return
        exit_code = answer.exit_code
        if isinstance(exit_code, int) and not isinstance(exit_code, bool):
            shell.status = "completed" if exit_code == 0 else "failed"
            shell.exit_code = exit_code
        else:
            shell.status = "ended"
        shell.ended_at = at
        shell.end_tail = answer.output
        self.exited[process] = shell
        self.closed[process] = self.position

    def _claim(self, process: str, after: int) -> dict[str, Any] | None:
        ends = self.pending.get(process)
        if not ends:
            return None
        for index, record in enumerate(ends):
            if record["position"] > after:
                del ends[index]
                if not ends:
                    del self.pending[process]
                return record
        return None

    def _drop_unclaimed(self) -> None:
        if not self.pending:
            return
        floor = min(self.waiting.values(), default=None)
        if floor is None:
            self.pending.clear()
            return
        for process in list(self.pending):
            ends = [record for record in self.pending[process]
                    if record["position"] > floor]
            if ends:
                self.pending[process] = ends
            else:
                del self.pending[process]

    def _end(self, value: Any, at: float | None) -> None:
        if not isinstance(value, Mapping) or value.get("type") != "CommandExecution":
            return
        process = value.get("process_id")
        if not isinstance(process, (str, int)) or isinstance(process, bool):
            return
        process = str(process)
        record = {"at": at, "status": value.get("status"),
                  "exit_code": value.get("exit_code"),
                  "command": value.get("command"), "cwd": value.get("cwd"),
                  "aggregated_output": value.get("aggregated_output"),
                  "duration": value.get("duration"), "position": self.position}
        shell = self.open.pop(process, None) or self.exited.pop(process, None)
        if shell is not None:
            self._apply_end(shell, record)
            self.closed[process] = self.position
        elif self.waiting:
            self.pending.setdefault(process, []).append(record)

    @staticmethod
    def _apply_end(shell: _CodexShell, record: Mapping[str, Any]) -> None:
        at = record.get("at")
        status = record.get("status")
        shell.status = status if status in ("completed", "failed") else "ended"
        shell.ended_at = at if isinstance(at, (int, float)) else None
        exit_code = record.get("exit_code")
        shell.exit_code = (exit_code if isinstance(exit_code, int)
                           and not isinstance(exit_code, bool) else None)
        command = record.get("command")
        if isinstance(command, list):
            words = [word for word in command if isinstance(word, str)]
            shell.command = " ".join(words) if words else shell.command
        shell.cwd = _file_uri(record.get("cwd")) or shell.cwd
        output = record.get("aggregated_output")
        shell.end_tail = output if isinstance(output, str) else None
        if shell.started_at is None and shell.ended_at is not None:
            duration_s = _duration_s(record.get("duration"))
            if duration_s is not None:
                shell.started_at = shell.ended_at - duration_s


@dataclass
class _Kept:
    dev: int
    ino: int
    size: int
    mtime_ns: int
    offset: int
    digest: bytes | None
    scan: Any

    @property
    def stamp(self) -> tuple[int, int, int, int]:
        return self.dev, self.ino, self.size, self.mtime_ns


@dataclass(frozen=True)
class ShellRead:
    entries: tuple[dict[str, Any], ...]
    complete: bool


def _command(value: str | None) -> str | None:
    return value[:COMMAND_MAX_CHARS] if value is not None else None


def _description(value: str | None) -> str | None:
    return value[:DESCRIPTION_MAX_CHARS] if value is not None else None


def _read_output(path_text: str | None, shell_id: str) -> tuple[str, bool, float] | None:
    if not path_text:
        return None
    path = Path(path_text)
    if not path.is_absolute() or path.name != f"{shell_id}.output":
        return None
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    try:
        if not nofollow and stat.S_ISLNK(os.lstat(path).st_mode):
            return None
        fd = os.open(path, flags | nofollow)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                return None
            start = max(st.st_size - TAIL_MAX_BYTES, 0)
            os.lseek(fd, start, os.SEEK_SET)
            data = b""
            while len(data) < st.st_size - start:
                part = os.read(fd, st.st_size - start - len(data))
                if not part:
                    break
                data += part
        finally:
            os.close(fd)
    except OSError:
        return None
    text, cut = cut_tail(data if start == 0 else b"x\n" + data)
    return text, cut or start > 0, st.st_mtime_ns / 1_000_000_000


def _key(source: Source) -> str:
    """Where a source's read is kept: its path, or `<path>#<agent id>` for a subagent
    read from a Cowork audit log, which shares the log's path."""
    if source.agent_id is not None and cowork.is_audit_source(source):
        return f"{source.path}#{source.agent_id}"
    return source.path


def _audit_entry(entry: dict[str, Any], agent_id: str | None) -> dict[str, Any] | None:
    """An audit log line as its transcript line, or None when it belongs to another
    agent: the main session takes lines with no `parent_tool_use_id`, a subagent those
    naming its id."""
    parent = entry.get("parent_tool_use_id")
    if (parent if isinstance(parent, str) and parent else None) != agent_id:
        return None
    if "tool_use_result" in entry:
        entry["toolUseResult"] = entry["tool_use_result"]
    if claude.parse_timestamp(entry.get("timestamp")) is None:
        entry["timestamp"] = entry.get("_audit_timestamp")
    return entry


class ShellCatalog:
    """Incremental shell reads and the kept Claude Code tails for one page process."""

    def __init__(self, *, store: ShellTailStore | None = None):
        self.store = store or ShellTailStore()
        self._kept: OrderedDict[str, _Kept] = OrderedDict()
        self._lock = threading.RLock()
        self.source_reads = 0
        self.source_bytes = 0

    def _scan(self, source: Source) -> Any:
        if source.harness == CODEX and source.path.endswith(".zst"):
            raise ValueError("compressed rollout")
        path = source.path
        audit = cowork.is_audit_source(source)
        key = _key(source)
        with open(path, "rb") as fh:
            st = os.fstat(fh.fileno())
            end = st.st_size
            stamp = (st.st_dev, st.st_ino, end, st.st_mtime_ns)
            kept = self._kept.get(key)
            if kept is not None and kept.stamp == stamp:
                self._kept.move_to_end(key)
                return kept.scan
            scan = None
            offset = 0
            before = b""
            if (kept is not None
                    and (kept.dev, kept.ino) == (st.st_dev, st.st_ino)
                    and kept.offset <= end):
                held = catalog._still(fh, kept.offset, kept.digest)
                if held is not None:
                    scan, offset, before = kept.scan._clone(), kept.offset, held
            if scan is None:
                scan = _ClaudeScan() if source.harness == CLAUDE else _CodexScan()
            fh.seek(offset)
            start = offset
            while offset < end:
                line = fh.readline(end - offset)
                if not line.endswith(b"\n"):
                    break
                offset += len(line)
                before = catalog._behind(before, line)
                entry = claude.parse_line(line)
                if entry is not None and audit:
                    entry = _audit_entry(entry, source.agent_id)
                if entry is not None:
                    scan.feed(entry)
            digest = catalog._digest(before)
        self.source_reads += 1
        self.source_bytes += offset - start
        self._kept[key] = _Kept(st.st_dev, st.st_ino, end, st.st_mtime_ns, offset,
                                digest, scan)
        self._kept.move_to_end(key)
        while len(self._kept) > catalog.OPENED_MAX:
            self._kept.popitem(last=False)
        return scan

    def _claude_entries(self, scan: _ClaudeScan, source: Source, *, record_only: bool) -> list[dict[str, Any]]:
        out = []
        for shell in scan.shells:
            ended = shell.queued or shell.delivered
            ended_at = ended.at if ended is not None else None
            status = ended.status if ended is not None else None
            read_status = ({"completed": "completed", "failed": "failed",
                            "killed": "stopped"}.get(status, "ended")
                           if ended is not None else "open")
            exit_code = None
            if ended is not None and ended.summary:
                matches = _EXIT.findall(ended.summary)
                exit_code = int(matches[-1]) if matches else None
            tail = None
            if ended is not None:
                tail = self.store.find(CLAUDE, source.session_id or "", source.agent_id,
                                       shell.shell_id, ended_at)
            if tail is None and not record_only:
                read = _read_output(shell.output_path, shell.shell_id)
                if read is not None:
                    tail = {"tail": read[0], "tail_cut": read[1], "tail_at": read[2]}
                    if ended is not None:
                        record = {"harness": CLAUDE, "session": source.session_id or "",
                                  "agent": source.agent_id, "id": shell.shell_id,
                                  "ended_at": ended_at, **tail}
                        self.store.keep(record)
            out.append({
                "id": shell.shell_id, "agent": source.agent_id,
                "command": _command(shell.command),
                "description": _description(shell.description), "cwd": None,
                "started_at": shell.started_at,
                "noted_at": shell.started_at if shell.started_at is not None else ended_at,
                "status": read_status, "ended_at": ended_at, "exit_code": exit_code,
                "tail": tail.get("tail") if tail is not None else None,
                "tail_cut": tail.get("tail_cut", False) if tail is not None else False,
                "tail_at": tail.get("tail_at") if tail is not None else None,
            })
        return out

    @staticmethod
    def _codex_entries(scan: _CodexScan, source: Source) -> list[dict[str, Any]]:
        out = []
        for shell in scan.shells:
            text = shell.end_tail if shell.ended_at is not None else shell.answer_tail
            if text is None:
                tail, tail_cut = None, False
            else:
                tail, tail_cut = cut_tail(text.encode("utf-8", "surrogatepass"))
                if shell.ended_at is None:
                    tail_cut = True
            out.append({
                "id": shell.shell_id, "agent": source.agent_id,
                "command": _command(shell.command), "description": None,
                "cwd": shell.cwd, "started_at": shell.started_at,
                "noted_at": (shell.started_at if shell.started_at is not None
                               else shell.ended_at),
                "status": shell.status, "ended_at": shell.ended_at,
                "exit_code": shell.exit_code, "tail": tail, "tail_cut": tail_cut,
                "tail_at": shell.ended_at if shell.ended_at is not None else shell.answer_at,
            })
        return out

    def read_session(self, source: Source, *, record_only: bool = False) -> ShellRead:
        """The shells below `source`. With `record_only`, use only transcripts and kept tails."""
        if source.harness == OPENCODE:
            return ShellRead((), complete=True)
        with self._lock:
            entries: list[dict[str, Any]] = []
            complete = True
            queue = [source]
            seen: set[str] = set()
            while queue:
                item = queue.pop(0)
                if _key(item) in seen:
                    continue
                seen.add(_key(item))
                try:
                    scan = self._scan(item)
                except (OSError, ValueError):
                    complete = False
                    continue
                if item.harness == CLAUDE:
                    entries.extend(self._claude_entries(scan, item, record_only=record_only))
                else:
                    entries.extend(self._codex_entries(scan, item))
                listing = finding.subagents(item)
                if item.harness not in (CLAUDE, CODEX):
                    complete = False     # no shell of another harness is read
                if listing.state in (finding.UNREADABLE, finding.UNSUPPORTED) \
                        or listing.unreadable_parts:
                    complete = False
                queue.extend(entry.source for entry in listing.entries)
                if item.harness == CLAUDE:
                    # Claude Code's root listing already holds every nested agent.
                    queue = [queued for queued in queue if _key(queued) not in seen]
            return ShellRead(tuple(entries), complete=complete)


_shared: ShellCatalog | None = None
_shared_path: Path | None = None
_shared_lock = threading.Lock()


def shared() -> ShellCatalog:
    """The page process's shell catalog, remade if its state root changed."""
    global _shared, _shared_path
    path = _tail_path()
    with _shared_lock:
        if _shared is None or _shared_path != path:
            _shared = ShellCatalog(store=ShellTailStore(path))
            _shared_path = path
        return _shared


def reset() -> None:
    """Forget the process's shell reads and kept-tail index."""
    global _shared, _shared_path
    with _shared_lock:
        _shared = None
        _shared_path = None


__all__ = ["COMMAND_MAX_CHARS", "DESCRIPTION_MAX_CHARS", "SHELLS_MAX",
           "STORE_MAX_BYTES", "STORE_NAME", "TAIL_MAX_BYTES", "ShellCatalog",
           "ShellRead", "ShellTailStore", "cut_tail", "reset", "shared"]

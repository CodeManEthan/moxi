"""This side of a launch, or a read, on another machine of the machines record.

`moxi launcher run --machine NAME` (and `show`, `log` and `signins` with `--machine`) asks
the launcher installed on that machine, over one ssh session that machines builds
(`ssh_argv`), and reads its answer. machines is an optional extra: without it, a
`--machine` is refused naming `moxi install machines`.

**The record.** `machine(name)` finds the machine, ignoring case, and refuses before any
session: machines not installed (`no-machines`), the record unreadable (`bad-config`), no
such machine (`no-machine`), one with `reach = "none"` (`not-reached`), and its ssh client
not here (`no-ssh-client`).

**The words** (`run_words`): every word typed but `--machine NAME` and `--request-id ID`,
in order, parsed against no catalog here. `--brief-file FILE` is read here and its text
sent as the brief, a bare `--brief` left in its place; `--declaration ID` is taken out,
since a declaration is made and checked on this machine (`api.launch_on`); a `--cwd` or
`--add-dir` value under this machine's home folder gets one warning; a typed `--target
terminal` is refused (`remote-terminal`, exit 2).

**The exchange** (`exchange`): the request goes on the session's stdin as UTF-8 and stdin
closes; standard output is read line by line, each line with its end stripped, and a line
that is not a JSON object with a `v` is skipped (a login banner, a profile's words). Once
the far side has acknowledged the request, any end of the session without an answer, or
the bound, is `answer-lost`; before it, ssh's own failure or the bound is
`not-answering`. The acknowledgement is waited for up to the machine's
`connect_timeout_s` plus `END_AFTER_S`, the answer up to the acknowledgement's
`answer_within_s` plus `END_AFTER_S`; at a bound the ssh client is ended. For `run` both
lines name the request id and how to ask again with it. A session that ends with no
acknowledgement and not by ssh's failure goes to one more session, `<moxi> modules
--json`, which tells no Moxi there, no launcher there and a launcher too old there apart;
with none of them, the far command's last stderr line (`no-answer-there`).

No credential or environment value of this machine goes in a request: it holds the
typed words, a brief, ids, this machine's host name and the asked machine's recorded
name, which the far side's lines call it by.
"""

from __future__ import annotations

import contextlib
import json
import os
import platform
import queue
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from moxi import exit as codes
from moxi import modules as moxi_modules

from . import catalog

#: The keepalive options every session passes, as rounds' lanes do.
KEEPALIVE = ("ServerAliveInterval=15", "ServerAliveCountMax=4")
#: How long past the other side's own bound this side waits, in seconds.
END_AFTER_S = 15
#: The request version this side sends.
VERSION = 1
#: The first launcher version with `serve`.
SERVE_SINCE = (0, 1, 5)
#: The most machines `log --all-machines` asks at once.
PARALLEL = 8
#: What ssh exits with when ssh itself failed.
SSH_FAILED = 255
INSTALL_MACHINES = "moxi install machines"


# -- refusals -----------------------------------------------------------------------------


class MachinesAbsent(catalog.Refused):
    code = "no-machines"

    def __init__(self):
        super().__init__(None, "--machine needs the machines module, which is not "
                         "installed", INSTALL_MACHINES)


class BadRecord(catalog.Refused):
    code = "bad-config"

    def __init__(self, error):
        where = error.file or "machines' config"
        if error.key:
            where += f": key {error.key!r}"
        super().__init__(None, f"{where}: {error.problem}", error.fix)


class NoMachine(catalog.Refused):
    code = "no-machine"

    def __init__(self, name: str, known: Sequence[str]):
        have = f" (its machines: {', '.join(known)})" if known else " (it has none)"
        super().__init__(None, f"the machines record has no machine {name}{have}",
                         f"moxi machines add {name} --host HOST")


class NotReached(catalog.Refused):
    code = "not-reached"

    def __init__(self, name: str):
        super().__init__(None, f"{name} is not reached from here (reach none)",
                         f"moxi machines set {name} --reach ssh --host HOST")


class NoSshClient(catalog.Refused):
    code = "no-ssh-client"

    def __init__(self, found):
        super().__init__(None, found.reason, found.fix)


class TerminalTyped(catalog.Refused):
    code = "remote-terminal"
    exit_code = codes.USAGE

    def __init__(self, name: str):
        super().__init__("target", f"a launch on {name} runs headless or in a slot there "
                         "(the target came from the words typed)",
                         "add --target headless (with a brief) or --target slot")


class NotAnswering(catalog.Refused):
    code = "not-answering"
    exit_code = codes.TEMPFAIL

    def __init__(self, name: str, found, request_id: str | None = None):
        problem = f"{name}: {found.reason}"
        hint = found.fix
        if request_id is not None:
            problem += f"; request {request_id}"
            hint += (f"; if it reached {name}, moxi launcher log --machine {name} shows "
                     f"it; to try again with the same id: add --request-id {request_id}")
        super().__init__(None, problem, hint)


class AnswerLost(catalog.Refused):
    code = "answer-lost"
    exit_code = codes.TEMPFAIL

    def __init__(self, name: str, request_id: str | None = None):
        if request_id is None:
            problem = (f"{name}: the session ended after {name} took the request and "
                       "before it answered")
            hint = "ask again"
        else:
            problem = (f"{name}: the session ended after {name} took request "
                       f"{request_id} and before it answered; the launch may have "
                       "started there")
            hint = (f"moxi launcher log --machine {name} shows it; to ask again: add "
                    f"--request-id {request_id}")
        super().__init__(None, problem, hint)


class NoMoxiThere(catalog.Refused):
    code = "no-moxi-there"

    def __init__(self, machine, said: str):
        super().__init__(None, f"{machine.name} runs no Moxi at {machine.moxi}"
                         + (f": {said}" if said else ""),
                         f"install Moxi there, or moxi machines set {machine.name} "
                         "--moxi <the command that runs it there>")


class NoLauncherThere(catalog.Refused):
    code = "no-launcher-there"

    def __init__(self, name: str):
        super().__init__(None, f"Moxi on {name} has no launcher",
                         f"on {name}: moxi install launcher")


class LauncherTooOldThere(catalog.Refused):
    code = "launcher-too-old-there"

    def __init__(self, name: str, problem: str):
        super().__init__(None, problem, f"on {name}: moxi install launcher, which "
                         "upgrades it")


class LauncherTooNewThere(catalog.Refused):
    code = "launcher-too-new-there"

    def __init__(self, problem: str):
        super().__init__(None, problem, "upgrade the launcher here: moxi install launcher")


class NoAnswerThere(catalog.Refused):
    code = "no-answer-there"
    exit_code = codes.ERROR

    def __init__(self, name: str, said: str):
        super().__init__(None, f"{name}: the launcher there gave no answer: "
                         f"{said or 'it said nothing'}",
                         f"on {name}: moxi doctor launcher")


# -- the record ---------------------------------------------------------------------------


def machines_api():
    """machines' interface 1, or `MachinesAbsent`."""
    found = moxi_modules.load("machines", interface=1)
    if found.state != moxi_modules.PRESENT or found.api is None:
        raise MachinesAbsent()
    return found.api


def machine(name: str):
    """The machine `name` names, checked as a place to reach (see the module's text)."""
    api = machines_api()
    try:
        found = api.machine(name)
        known = [m.name for m in api.machines()] if found is None else []
    except api.RecordError as exc:
        raise BadRecord(exc) from None
    if found is None:
        raise NoMachine(name, known)
    return reachable(api, found)


def reachable(api, found):
    """`found` when this side can open a session to it; else its refusal."""
    if not found.by_ssh:
        raise NotReached(found.name)
    if not api.client_found(found):
        raise NoSshClient(api.unreached(found, error=FileNotFoundError(
            2, "not found on PATH", found.ssh[0])))
    return found


# -- the words ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Words:
    """A launch's words as they go there, the brief read here (None when the words carry
    none of a file), the warning lines to print, and the declaration the words gave
    (None when they gave none)."""

    words: tuple[str, ...]
    brief: str | None = None
    warnings: tuple[str, ...] = ()
    declaration: str | None = None


def run_words(words: Sequence[str], name: str, *, home: str | None = None) -> Words:
    """The words of `run --machine NAME`, less those two, made ready to send (see the
    module's text). Raises `TerminalTyped`, or `catalog.BadValue` for a brief file that
    can't be read."""
    home = home if home is not None else os.path.expanduser("~")
    out: list[str] = []
    brief = declaration = None
    warnings: list[str] = []
    end = words.index("--") if "--" in words else len(words)
    at = 0
    while at < end:
        word = words[at]
        flag, eq, inline = word.partition("=")
        value = inline if eq else (words[at + 1] if at + 1 < end else None)
        step = 1 if eq else 2
        if flag == "--brief-file" and value is not None:
            brief = _brief_file(value)
            out.append("--brief")
            at += step
            continue
        if flag == "--declaration" and value:
            declaration = value
            at += step
            continue
        if flag == "--target" and value == "terminal":
            raise TerminalTyped(name)
        if flag in ("--cwd", "--add-dir") and value is not None and _under(value, home):
            warnings.append(f"{value} is a path under this machine's home folder; if you "
                            f"meant {name}'s home, quote the ~ (--cwd '~/work')")
        out.append(word)
        at += 1
    return Words((*out, *words[end:]), brief, tuple(warnings), declaration)


def _brief_file(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise catalog.BadValue("brief_file", f"the brief file {path} can't be read here: "
                               f"{exc}", "give a UTF-8 file that exists on this machine"
                               ) from None


def _under(value: str, home: str) -> bool:
    if not home or not os.path.isabs(value):
        return False
    try:
        return os.path.commonpath([os.path.abspath(value), home]) == home
    except ValueError:
        return False


def split_machine(argv: Sequence[str]) -> tuple[str | None, str | None, list[str]]:
    """`--machine NAME` and `--request-id ID` taken out of `argv` (before any `--`), and
    the words left, in order. A flag given with no value is left in."""
    found: dict[str, str] = {}
    rest: list[str] = []
    end = argv.index("--") if "--" in argv else len(argv)
    at = 0
    while at < end:
        word = argv[at]
        flag, eq, inline = word.partition("=")
        if flag in ("--machine", "--request-id") and (eq or at + 1 < end):
            found[flag] = inline if eq else argv[at + 1]
            at += 1 if eq else 2
            continue
        rest.append(word)
        at += 1
    return found.get("--machine"), found.get("--request-id"), [*rest, *argv[end:]]


# -- the exchange -------------------------------------------------------------------------


@dataclass(frozen=True)
class Answer:
    """What the far side answered: its exit code, its lines, its result, and the request
    id the request carried."""

    machine: str
    request_id: str
    exit_code: int
    out: tuple[str, ...] = ()
    err: tuple[str, ...] = ()
    result: Mapping | None = None


def request(verb: str, words: Sequence[str], *, brief: str | None = None,
            request_id: str | None = None, to: str | None = None) -> dict:
    """The request object `exchange` sends; `to` is the asked machine's recorded name,
    which its lines use for it."""
    sent = {"v": VERSION, "verb": verb, "words": list(words), "brief": brief,
            "request_id": request_id or uuid.uuid4().hex,
            "from": platform.node() or "unknown"}
    if to:
        sent["to"] = to
    return sent


def exchange(found, verb: str, words: Sequence[str], *, brief: str | None = None,
             request_id: str | None = None, api=None) -> Answer:
    """Ask machine `found` one request and read its answer (see the module's text).
    Raises `NotAnswering`, `AnswerLost`, a diagnosis' refusal, or a version refusal."""
    api = api or machines_api()
    sent = request(verb, words, brief=brief, request_id=request_id, to=found.name)
    rid = sent["request_id"]
    named = rid if verb == "run" else None
    argv = api.ssh_argv(found, f"{found.moxi} launcher serve", options=KEEPALIVE)
    try:
        session = _Session(argv, json.dumps(sent).encode("utf-8"))
    except OSError as exc:
        raise NoSshClient(api.unreached(found, error=exc)) from None
    with session:
        ack_bound = float(found.connect_timeout_s) + END_AFTER_S
        first = session.next_object(ack_bound)
        if first is _Session.TIMEOUT:
            session.end()
            raise NotAnswering(found.name, api.Unreached(
                f"no answer in {ack_bound:g} s", api.unreached(found).fix), named)
        if first is None:
            code = session.wait()
            if code == SSH_FAILED:
                raise NotAnswering(found.name, api.unreached(found, stderr=session.stderr()),
                                   named)
            raise diagnosis(found, session.stderr(), api=api)
        if "refused" in first and "ack" not in first:
            raise _refusal(found, first, rid)
        try:
            bound = float(first.get("answer_within_s") or 0) + END_AFTER_S
            answer = session.next_object(bound, want="exit_code")
        except KeyboardInterrupt:
            session.end()
            raise AnswerLost(found.name, named) from None
        if answer is None or answer is _Session.TIMEOUT:
            session.end()
            raise AnswerLost(found.name, named)
    return Answer(found.name, rid, int(answer.get("exit_code", codes.ERROR)),
                  tuple(answer.get("out") or ()), tuple(answer.get("err") or ()),
                  answer.get("result"))


def _refusal(found, answer: Mapping, rid: str) -> catalog.Refused:
    """The refusal for a far side's answer given in place of an acknowledgement."""
    if answer.get("refused") == "version":
        speaks, sent = answer.get("speaks"), VERSION
        problem = (f"the launcher on {found.name} speaks request {speaks}; this one sends "
                   f"{sent}")
        if isinstance(speaks, int) and speaks > sent:
            return LauncherTooNewThere(problem)
        return LauncherTooOldThere(found.name, problem)
    said = "; ".join(answer.get("err") or ()) or str(answer.get("refused"))
    return NoAnswerThere(found.name, said)


class _Session:
    """One ssh session: the request written on stdin, which then closes; stdout read a
    line at a time on a thread of its own, stderr kept."""

    TIMEOUT = object()

    def __init__(self, argv: Sequence[str], data: bytes):
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        self.proc = subprocess.Popen(list(argv), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=dict(os.environ), **kwargs)
        self.lines: queue.Queue = queue.Queue()
        self.err: list[bytes] = []
        self.readers = [threading.Thread(target=self._read_out, daemon=True),
                        threading.Thread(target=self._read_err, daemon=True)]
        for reader in self.readers:
            reader.start()
        with contextlib.suppress(OSError):
            self.proc.stdin.write(data)
        with contextlib.suppress(OSError):
            self.proc.stdin.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.end()

    def _read_out(self) -> None:
        for raw in iter(self.proc.stdout.readline, b""):
            self.lines.put(raw)
        self.lines.put(None)

    def _read_err(self) -> None:
        for raw in iter(self.proc.stderr.readline, b""):
            self.err.append(raw)

    def next_object(self, bound_s: float, *, want: str | None = None):
        """The next line that is a JSON object with a `v` (and `want`, when given), read
        within `bound_s`; None when stdout ended first, `TIMEOUT` at the bound."""
        deadline = time.monotonic() + bound_s
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return self.TIMEOUT
            try:
                raw = self.lines.get(timeout=left)
            except queue.Empty:
                return self.TIMEOUT
            if raw is None:
                self.lines.put(None)
                return None
            found = read_line(raw)
            if found is not None and (want is None or want in found
                                      or "refused" in found):
                return found

    def wait(self) -> int | None:
        try:
            return self.proc.wait(timeout=END_AFTER_S)
        except subprocess.TimeoutExpired:
            self.end()
            return None

    def stderr(self) -> str:
        for reader in self.readers[1:]:
            reader.join(timeout=1)
        return b"".join(self.err).decode("utf-8", errors="replace")

    def end(self) -> None:
        if self.proc.poll() is None:
            with contextlib.suppress(OSError):
                self.proc.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.proc.wait(timeout=END_AFTER_S)


def read_line(raw: bytes | str) -> dict | None:
    """One line of the far side's output as its JSON object, its line end stripped; None
    for a line that is not a JSON object with a `v`."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    text = text.strip()
    if not text.startswith("{"):
        return None
    try:
        found = json.loads(text)
    except ValueError:
        return None
    return found if isinstance(found, dict) and "v" in found else None


# -- the diagnosis ------------------------------------------------------------------------


def diagnosis(found, said: str, *, api=None) -> catalog.Refused:
    """Why a session that ended with no acknowledgement, and not by ssh's failure, gave
    none: one session of `<moxi> modules --json` there, bounded as the acknowledgement
    is."""
    from moxi import proc

    api = api or machines_api()
    last = _last_line(said)
    if "invalid choice: 'serve'" in said:
        return LauncherTooOldThere(found.name, f"the launcher on {found.name} has no "
                                   f"serve; this needs {_version(SERVE_SINCE)} or later")
    bound = float(found.connect_timeout_s) + END_AFTER_S
    try:
        done = proc.run(api.ssh_argv(found, f"{found.moxi} modules --json",
                                     options=KEEPALIVE), timeout_s=bound)
    except subprocess.TimeoutExpired:
        return NotAnswering(found.name, api.Unreached(f"no answer in {bound:g} s",
                                                      api.unreached(found).fix))
    except OSError as exc:
        return NoSshClient(api.unreached(found, error=exc))
    out = _text(done.stdout)
    err = _text(done.stderr)
    if done.returncode == SSH_FAILED:
        return NotAnswering(found.name, api.unreached(found, stderr=err))
    listed = _modules(out)
    if listed is None:
        return NoMoxiThere(found, _last_line(err) or last)
    launcher = next((m for m in listed if isinstance(m, dict)
                     and m.get("name") == "launcher"), None)
    if launcher is None or launcher.get("state") not in (None, "present"):
        return NoLauncherThere(found.name)
    version = _parse_version(str(launcher.get("version") or ""))
    if version is not None and version < SERVE_SINCE:
        return LauncherTooOldThere(found.name, f"the launcher on {found.name} is "
                                   f"{launcher.get('version')}; this needs "
                                   f"{_version(SERVE_SINCE)} or later")
    return NoAnswerThere(found.name, last)


def _modules(out: str) -> list | None:
    """The `modules` list `moxi modules --json` printed, read from its first `{` (a
    banner before it is skipped), or None when it printed none."""
    start = out.find("{")
    if start < 0:
        return None
    try:
        data = json.loads(out[start:])
    except ValueError:
        return None
    listed = data.get("modules") if isinstance(data, dict) else None
    return listed if isinstance(listed, list) else None


def _parse_version(text: str) -> tuple[int, ...] | None:
    parts = text.split(".")
    try:
        return tuple(int(p) for p in parts[:3])
    except ValueError:
        return None


def _version(parts: Sequence[int]) -> str:
    return ".".join(str(p) for p in parts)


def _last_line(text: str) -> str:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _text(data) -> str:
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data or ""


# -- every machine ------------------------------------------------------------------------


def not_answering(name: str, error: catalog.Refused) -> dict:
    """A machine that didn't answer, as one item of the list."""
    reason = str(error.problem)
    return {"machine": name, "answered": False, "code": error.code,
            "reason": reason.removeprefix(f"{name}: "), "fix": error.hint}


def ask_many(found: Sequence, ask: Callable) -> list:
    """`ask(machine)` for each machine, at most `PARALLEL` at once, in the order given."""
    if not found:
        return []
    with ThreadPoolExecutor(max_workers=min(PARALLEL, len(found))) as pool:
        return list(pool.map(ask, found))


__all__ = ["END_AFTER_S", "KEEPALIVE", "PARALLEL", "SERVE_SINCE", "VERSION", "Answer",
           "AnswerLost", "BadRecord", "LauncherTooNewThere", "LauncherTooOldThere",
           "MachinesAbsent", "NoAnswerThere", "NoLauncherThere", "NoMachine",
           "NoMoxiThere", "NoSshClient", "NotAnswering", "NotReached", "TerminalTyped",
           "Words", "ask_many", "diagnosis", "exchange", "machine", "machines_api",
           "not_answering", "read_line", "reachable", "request", "run_words",
           "split_machine"]


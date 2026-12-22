"""`moxi-turns-ping --guards-only`: one tool call judged in this process, for a run
nobody watches.

It reads one hook payload on stdin, loads the guards that are on for `--harness` (`codex`
or `opencode`) with a `GuardRunner` made with `watched` false, so the removal,
no-nested-agents and ask-step entries refuse when their judge doesn't answer
(`on_error = "deny"`) and question mode is left out. It matches the call against that
table (`guards.run.decide`), runs the judges it names, and prints the answer in the
harness's hook form. The table holds the stand-ins of the guards that are on but didn't
load (`guards.seen.stand_ins`), and on Codex, in a session the launcher stamped, ends with
the plain-shell check (`guards.plain_shell`); with a turns config that doesn't read, only
those, the stand-ins by the record of the last table.

The payload, on both harnesses, has Codex's `PreToolUse` field names: `tool_name`,
`tool_input` (an object), `agent_id` (a subagent's id; absent or empty on the main loop),
`session_id`, `tool_use_id`, `cwd` and `transcript_path`. The OpenCode plugin writes its
call in that form.

The answer:

- Codex: a refusal as `PreToolUse` output with `permissionDecision: "deny"`; the judges'
  allow lines and the break lines as `additionalContext`; nothing when the call runs.
- OpenCode: one JSON line, `{"deny": reason}` or `{}`. A ping that prints no line has
  not answered.

The wall. Everything (the read, the load, the judging) runs on a thread of its own, and
the ping waits for it at most `--wait-s` seconds from its start, which is held under the
hook's timeout. Each judge's bound is clamped to that wall less `MARGIN_S`, so a judge
that hangs breaks, and its guard's `on_error` decides, before the wall. When the wall
comes first, the ping refuses the call with `CANNOT_CHECK` when an entry that refuses on
error covers it (the table's, or the stand-ins by the record when no table loaded yet), or
when the payload didn't read; else it passes the call. A Codex hook that exits with no
output lets the call run, so every refusal is printed here.

It writes the record of the last table when turns' config read and the facts differ from
the record's (`guards.seen`).

A Codex call under turns' host. Codex runs the hook turns places in the user's config
(`codex_user`) beside the host's own. So on Codex the ping first asks the host its
environment names (`codex_hooks.host_answers`, within a second) whether it holds the
call's thread and its matcher names the call's tool; on a yes it passes the call at once,
since the host's hook judges it, and on anything else it judges the call itself.

An OpenCode call under turns' host. Turns' OpenCode plugin runs this ping without
`--guards-only` when its environment names the host's hook server
(`opencode_plugin.HOST_ENV`), with `--point pre` before the call and `--point after`
after it. The ping first asks that server (`codex_hooks.IpcHookServer`), within its wall
less `MARGIN_S`, and prints its answer: `{"deny": reason}` or `{}` before the call,
`{"context": text}` or `{}` after it. When the host answers that the call's session is
not in its tree (`foreign`), can't be reached, or fails, the ping answers as the
guards-only ping does: it judges a `pre` call itself and passes an `after` call with
`{}`. So a session the host doesn't host (an `opencode` run started inside a hosted
session's shell, which inherits the variable) is judged as if no host ran. Without the
variable it is the guards-only ping.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

log = logging.getLogger("moxi.turns.guards.ping")

#: The harnesses the guards-only ping answers for.
HARNESSES = ("codex", "opencode")
#: The ping's wall by default, in seconds: under the OpenCode plugin's 10 s wall.
WAIT_S = 8.0
#: How much of the wall a judge's bound leaves for the load and the answer, in seconds.
MARGIN_S = 1.0
#: How long the ping waits, after its answer, for the record to be written, in seconds.
RECORD_WAIT_S = 1.0
#: The refusal of a covered call the ping couldn't judge within its wall; it names no
#: guard, since the ping can't tell which one would have refused.
CANNOT_CHECK = "turns could not check this call"
#: Where an OpenCode call is asked about: before it runs, or after.
POINTS = ("pre", "after")
#: The hook event a point is asked as, on the host's hook server.
POINT_EVENTS = {"after": "PostToolUse", "pre": "PreToolUse"}
#: The hook event Codex's output names.
CODEX_EVENT = "PreToolUse"


def _text(value) -> str | None:
    return value if isinstance(value, str) and value else None


def codex_deny(reason: str) -> str:
    """A Codex `PreToolUse` refusal; the model reads `reason`."""
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": CODEX_EVENT, "permissionDecision": "deny",
        "permissionDecisionReason": reason}}, separators=(",", ":"))


def render(harness: str, *, deny: str | None = None, lines=()) -> str | None:
    """The answer's line in `harness`'s hook form, or None for no output (Codex's pass)."""
    if harness == "opencode":
        return json.dumps({"deny": deny} if deny is not None else {}, separators=(",", ":"))
    if deny is not None:
        return codex_deny(deny)
    if lines:
        from .hooks.wire import envelope

        return envelope(CODEX_EVENT, "\n".join(lines))
    return None


class Ping:
    """One guards-only ping: the call, the table once loaded, and the one answer.

    `guards` stands in for the runner (tests); else one is made for `harness` with
    `watched` false, its judges' bounds clamped to `judge_cap_ms`. `seen_path` is the
    record's path, None for its default."""

    def __init__(self, harness: str, *, env: Mapping[str, str] | None = None,
                 guards=None, seen_path=None, judge_cap_ms: int | None = None,
                 out=None, point: str = "pre", host: bool = False,
                 host_deadline: float | None = None):
        from .guards import seen

        self.harness = harness
        #: `pre` or `after` (`POINTS`); an `after` call is never judged here.
        self.point = point
        #: Whether OpenCode's host is asked first (`HOST_ENV`, when set).
        self.host = host
        #: The monotonic time the host's answer must come by; None for no bound.
        self.host_deadline = host_deadline
        self.env = dict(os.environ if env is None else env)
        self.seen_path = Path(seen_path) if seen_path is not None \
            else seen.record_path(self.env)
        self.judge_cap_ms = judge_cap_ms
        self.guards = guards
        #: The hook payload, once read; None before.
        self.data: dict | None = None
        #: The table once loaded; None before.
        self.entries: tuple | None = None
        self._out = out
        self._lock = threading.Lock()
        self._said = False

    @property
    def answered(self) -> bool:
        with self._lock:
            return self._said

    def say(self, line: str | None) -> bool:
        """Print the answer, once: a later answer is dropped. Returns whether this one
        was the answer. None is Codex's pass, which prints nothing."""
        with self._lock:
            if self._said:
                return False
            self._said = True
            if line is not None:
                out = self._out if self._out is not None else sys.stdout
                try:
                    out.write(line + "\n")
                    out.flush()
                except (OSError, ValueError) as exc:
                    log.warning("the guards-only ping could not print its answer: %s", exc)
            return True

    def _settings(self) -> tuple[list[str], int]:
        from . import config as turns_config
        from .guards import MAX_WAIT_KEY, ON_KEY

        settings = turns_config.load(self.env)
        wait = int(settings[MAX_WAIT_KEY])
        if self.judge_cap_ms is not None:
            wait = min(wait, self.judge_cap_ms)
        return list(settings[ON_KEY]), wait

    def _runner(self):
        if self.guards is None:
            from .guards.run import GuardRunner

            self.guards = GuardRunner(self.harness, env=self.env, settings=self._settings,
                                      watched=False, seen_path=self.seen_path)
        return self.guards

    def read(self, stream) -> dict:
        from .hooks.wire import read_event

        data = read_event(stream, on_error=lambda exc, where: log.warning(
            "the guards-only ping could not read its payload (%s): %s", where, exc))
        given = data.get("tool_input") if isinstance(data, dict) else None
        if self.harness == "opencode" and isinstance(given, Mapping):
            from .guards import opencode_input

            data["tool_input"] = opencode_input(data.get("tool_name"), given)
        self.data = data
        return data

    def judge(self, data: Mapping[str, Any]) -> str | None:
        """Load the table, decide the call and run its judges; the answer's line."""
        from .guards import ToolCall
        from .guards.run import decide

        tool = _text(data.get("tool_name"))
        if tool is None:
            return render(self.harness, deny=CANNOT_CHECK)
        runner = self._runner()
        runner.reload()
        self.entries = runner.entries
        agent_id = _text(data.get("agent_id"))
        given = data.get("tool_input")
        given = dict(given) if isinstance(given, Mapping) else {}
        decision = decide(self.entries, tool, agent_id, given)
        if decision.deny is not None:
            from . import run_limit

            if decision.deny == run_limit.NO_GUARD:
                run_limit.mark_refused(self.harness, _text(data.get("session_id")),
                                       env=self.env)
            return render(self.harness, deny=decision.deny)
        if not decision.ask:
            return render(self.harness)
        cwd = data.get("cwd")
        cwd = cwd if isinstance(cwd, str) and os.path.isabs(cwd) else os.getcwd()
        call = ToolCall(self.harness, _text(data.get("session_id")), agent_id, tool,
                        _text(data.get("tool_use_id")), given, cwd,
                        _text(data.get("transcript_path")), self.env)
        answer = runner.ask(call, decision.ask)
        if answer.deny is not None:
            return render(self.harness, deny=answer.deny)
        return render(self.harness, lines=[*answer.lines, *answer.broken])

    def record(self, last: Mapping[str, Any] | None) -> bool:
        """Write the record when turns' config read and its facts differ from `last`'s
        (the record before the load). Returns whether it wrote."""
        from .guards.seen import FACTS

        runner = self.guards
        if runner is None or not runner.config_ok:
            return False
        if isinstance(last, Mapping) and all(last.get(f) == runner.facts.get(f)
                                             for f in FACTS):
            return False
        return runner.record_facts()

    def work(self, stream) -> None:
        """The whole ping on its own thread: read, judge, answer, record. Never raises;
        a failure leaves the answer to `unanswered`."""
        from .guards import seen

        try:
            data = self.read(stream)
            if self.harness == "codex" and self._hosted(data):
                # A host that holds the call's thread and names its tool judges it.
                self.say(None)
                return
            if self.harness == "opencode" and self.host:
                line = self._host_line(data)
                if line is not None:
                    # The host holds the call's session and answered for it.
                    self.say(line)
                    return
            if self.point == "after":
                self.say(render(self.harness))
                return
            last = seen.read_record(self.seen_path)
            line = self.judge(data)
        except Exception:  # noqa: BLE001 - a failure is no answer; the wall's rule decides
            log.exception("the guards-only ping failed")
            return
        self.say(line)
        try:
            self.record(last)
        except Exception:  # noqa: BLE001 - the record is best effort past the answer
            log.exception("the guards-only ping could not write the record")

    def _hosted(self, data: Mapping[str, Any]) -> bool:
        """Whether a Codex host answers for this call (`codex_hooks.host_answers`), asked
        through the socket the call's environment names."""
        from .codex_hooks import host_answers

        return host_answers(dict(data), self.env)

    def _host_line(self, data: Mapping[str, Any]) -> str | None:
        """The line OpenCode's host answers for this call, or None when the environment
        names no host, the host says the session isn't its own, or it doesn't answer by
        `host_deadline`."""
        from .opencode_plugin import HOST_ENV

        name = self.env.get(HOST_ENV)
        if not name or not _text(data.get("session_id")):
            return None
        from moxi import ipc

        from .codex_hooks import HOOK_METHOD, HOOKS_VERSIONS, PING_TIMEOUT, hook_fields

        left = (self.host_deadline - time.monotonic()) if self.host_deadline is not None \
            else PING_TIMEOUT
        if left <= 0:
            return None
        event = POINT_EVENTS[self.point]
        client = None
        try:
            client = ipc.connect(ipc.address("turns", name),
                                 timeout_s=min(PING_TIMEOUT, left))
            client.hello(HOOKS_VERSIONS)
            reply = client.call(HOOK_METHOD, {"event": event,
                                              "input": hook_fields(dict(data), event=event)},
                                timeout_s=max(0.01, self.host_deadline - time.monotonic())
                                if self.host_deadline is not None else left)
        except Exception as exc:  # noqa: BLE001 - no answer: the ping judges the call
            log.info("turns' OpenCode host %s did not answer: %s", name, exc)
            return None
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:  # noqa: BLE001 - the answer is read already
                    pass
        if not isinstance(reply, dict) or not reply.get("ok") or reply.get("foreign"):
            return None
        line = reply.get("line")
        return line if isinstance(line, str) and line else render(self.harness)

    def unanswered(self) -> str | None:
        """The answer when the ping didn't answer in time: a refusal when the payload
        didn't read, or when an entry that refuses on error covers the call (the table's,
        or with no table the stand-ins by the record); else the pass."""
        from .guards import seen

        if self.point == "after":
            return render(self.harness)
        data = self.data
        tool = _text(data.get("tool_name")) if isinstance(data, dict) else None
        if tool is None:
            return render(self.harness, deny=CANNOT_CHECK)
        entries = self.entries
        if entries is None:
            facts = seen.facts(None, seen.read_record(self.seen_path), config_ok=False)
            entries = seen.stand_ins(facts, None, self.harness, config_ok=False)
        agent_id = _text(data.get("agent_id"))
        given = data.get("tool_input")
        given = given if isinstance(given, Mapping) else {}
        if any(e.on_error == "deny" and e.covers(tool, agent_id, given) for e in entries):
            return render(self.harness, deny=CANNOT_CHECK)
        return render(self.harness)

    def close(self) -> None:
        if self.guards is not None:
            self.guards.close()


def run(harness: str, *, wait_s: float = WAIT_S, stream=None, out=None,
        env: Mapping[str, str] | None = None, guards=None, seen_path=None,
        started: float | None = None, point: str = "pre", host: bool = False) -> int:
    """One ping: answer the payload on `stream` (default stdin) on `out` (default stdout)
    within `wait_s` of `started` (default now), at `point`; with `host`, OpenCode's host
    is asked first. Returns 0."""
    started = time.monotonic() if started is None else started
    # What the wall's refusal needs is imported here, not on the thread that may hang.
    from .guards import run as _guards_run, seen as _seen  # noqa: F401 -- loaded early

    cap_ms = max(1, int((wait_s - MARGIN_S) * 1000))
    ping = Ping(harness, env=env, guards=guards, seen_path=seen_path,
                judge_cap_ms=cap_ms, out=out, point=point, host=host,
                host_deadline=started + wait_s - MARGIN_S)
    worker = threading.Thread(target=ping.work, args=(sys.stdin if stream is None
                                                      else stream,),
                              name="turns-guards-ping", daemon=True)
    worker.start()
    worker.join(max(0.0, started + wait_s - time.monotonic()))
    if worker.is_alive() and not ping.answered:
        if ping.say(ping.unanswered()):
            log.warning("the guards-only ping did not answer within %g s", wait_s)
    if worker.is_alive():
        # Answered: give the record its moment.
        worker.join(RECORD_WAIT_S)
    elif not ping.answered:
        # The thread failed before answering.
        ping.say(ping.unanswered())
    ping.close()
    return 0


def main(argv=None) -> int:
    started = time.monotonic()
    parser = argparse.ArgumentParser(
        prog="moxi-turns-ping --guards-only", allow_abbrev=False,
        description="Judge one tool call by the guards that are on, in this process, "
                    "and print the answer in the harness's hook form.")
    parser.add_argument("--guards-only", action="store_true",
                        help="judge here only; without it, OpenCode's plugin's ping asks "
                             "turns' OpenCode host first")
    parser.add_argument("--harness", choices=HARNESSES, required=True)
    parser.add_argument("--point", choices=POINTS, default="pre",
                        help="before the call (default) or after it")
    parser.add_argument("--wait-s", type=float, default=WAIT_S,
                        help=f"the most the ping takes, in seconds (default {WAIT_S:g})")
    args = parser.parse_args(argv)
    if args.wait_s <= MARGIN_S:
        parser.error(f"--wait-s must be more than {MARGIN_S:g}")
    if not args.guards_only and args.harness != "opencode":
        parser.error("only --harness opencode asks a host; use --guards-only")
    if args.point == "after" and args.harness != "opencode":
        parser.error("--point after is OpenCode's")
    return run(args.harness, wait_s=args.wait_s, started=started, point=args.point,
               host=not args.guards_only)


__all__ = ["CANNOT_CHECK", "HARNESSES", "MARGIN_S", "POINTS", "POINT_EVENTS", "Ping", "RECORD_WAIT_S", "WAIT_S",
           "codex_deny", "main", "render", "run"]

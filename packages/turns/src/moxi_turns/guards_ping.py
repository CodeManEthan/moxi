"""`moxi-turns-ping --guards-only`: one tool call judged in this process, for a run
nobody watches.

It reads one hook payload on stdin, loads the guards that are on for `--harness` (`claude`,
`codex`, `grok` or `opencode`) with a `GuardRunner` made with `watched` false, so the removal,
no-nested-agents and ask-step entries refuse when their judge doesn't answer
(`on_error = "deny"`) and question mode is left out. It matches the call against that
table (`guards.run.decide`), runs the judges it names, and prints the answer in the
harness's hook form. The table holds the stand-ins of the guards that are on but didn't
load (`guards.seen.stand_ins`), and on Codex, in a session the launcher stamped, ends with
the plain-shell check (`guards.plain_shell`); with a turns config that doesn't read, only
those, the stand-ins by the record of the last table.

The payload, on Codex and OpenCode, has Codex's `PreToolUse` field names: `tool_name`,
`tool_input` (an object), `agent_id` (a subagent's id; absent or empty on the main loop),
`session_id`, `tool_use_id`, `cwd` and `transcript_path`. The OpenCode plugin writes its
call in that form.

The answer:

- Codex: a refusal as `PreToolUse` output with `permissionDecision: "deny"`; the judges'
  allow lines and the break lines as `additionalContext`; nothing when the call runs.
- OpenCode: one JSON line, `{"deny": reason}` or `{}`. A ping that prints no line has
  not answered.
- Grok: Codex's form, which Grok reads at exit 0.

A Grok call (`GrokPing`, `grok_user`). Grok's payload carries each field in camel case
too, and a subagent's call carries `subagentType` (or `agent_type`) and the child's own
`session_id`, which is then the call's agent id; there is never an `agent_id`. The ping
drops an inherited `MOXI_TURNS_RUN_LIMIT`, `MOXI_TURNS_TOOLS` and `MOXI_TURNS_REFUSE`
before any guard reads them: they belong to the session whose shell started this Grok. A
payload with no tool name ends the ping with a non-zero code and no answer, so the hook's
script decides. A refusal made because turns itself is broken (a stand-in's, a broken
guard's `on_error = "deny"`, the wall's) names the one way out first, the hook file to
delete, and then its reason (`grok_user.way_out`). With `grok_user.HOST_ENV` set (turns'
ACP host) the ping still judges, but passes every call no judge refused: no stand-in, no
`on_error` refusal and no `CANNOT_CHECK`, whether the guard is turns' or the person's own.

The wall. Everything (the read, the load, the judging) runs on a thread of its own, and
the ping waits for it at most `--wait-s` seconds from its start, which is held under the
hook's timeout. Each judge's bound is clamped to that wall less `MARGIN_S`, so a judge
that hangs breaks, and its guard's `on_error` decides, before the wall. When the wall
comes first, the ping refuses the call with `CANNOT_CHECK` when an entry that refuses on
error covers it (the table's, or the stand-ins by the record when no table loaded yet), or
when the payload didn't read; else it passes the call. A Codex hook that exits with no
output lets the call run, so every refusal is printed here.

The judges' time. The ping loads only the guards that could cover its call, and imports
the judges the call needs, with what they import as they judge, before it asks them
(`GuardRunner.load_judges`): a judge's bound covers its judging, and the wall the rest.
The answer is due `ANSWER_S` before the wall. A guard whose imports aren't done by its own
bound before that is asked all the same: it breaks at its bound where they hang, its
`on_error` decides, and the guards beside it judge the call.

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

A Claude Code call in a cloud session (`ClaudePing`). The hook `moxi turns cloud-hook`
places runs this check before each call (`--point pre`) and when Claude Code would ask the
person (`--point ask`). It answers with a refusal, an allow, or nothing, and nothing
leaves the call to Claude Code. It differs from the other harnesses' ping:

- A refusal is printed wherever the check runs. An allow is printed only with
  `CLAUDE_CODE_REMOTE` set to `true`, the guards loaded with no problem, the seal holding
  (`claude_cloud.sealed`), and every guard that covers the call having judged it and let
  it through. A guard that broke, ran past its bound or is left out of this check
  (question mode, the run limit) leaves its calls with no answer.
- A guard's refusal is kept the moment its judge returns, and is the answer whatever the
  other guards do after it: one that holds the interpreter past the wall doesn't lose it.
- At the ask step it refuses or gives no answer, never an approval. The guards are told
  the session's mode as `bypassPermissions` while the seal holds in a cloud session,
  except in plan mode, which stays `plan`.
- A payload without the expected shape gets no answer.
- With no table there are no stand-ins and no refusal: Claude Code's own ask stands
  behind this check.
- The process keeps only the `--env` variables until its config is read, and then takes
  the session's own back, its folders as `--env` gives them, before any guard loads.
- What a guard prints goes to stderr, so the answer is alone on stdout.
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

from .codex_env import HOST_ENV as CODEX_HOST_ENV
from .codex_env import IPC_HOST_ENV as CODEX_IPC_HOST_ENV
from .run_limit import RUN_LIMIT_ENV
from .tool_list import REFUSE_ENV, TOOLS_ENV

log = logging.getLogger("moxi.turns.guards.ping")

#: The harnesses the guards-only ping answers for.
HARNESSES = ("claude", "codex", "grok", "opencode")
#: The ping's wall by default, in seconds: under the OpenCode plugin's 10 s wall.
WAIT_S = 8.0
#: How much of the wall a judge's bound leaves for the load and the answer, in seconds.
MARGIN_S = 1.0
#: How long the ping waits, after its answer, for the record to be written, in seconds.
RECORD_WAIT_S = 1.0
#: How much of the wall a Claude judge's bound leaves for the answer, in seconds.
JUDGE_MARGIN_S = 0.5
#: How long before the wall the judges' answer is due, in seconds: the time to print it.
ANSWER_S = 0.2
#: The refusal of a covered call the ping couldn't judge within its wall; it names no
#: guard, since the ping can't tell which one would have refused.
CANNOT_CHECK = "turns could not check this call"
#: Where a call is asked about: before it runs; after it, on OpenCode; or when Claude Code
#: would ask the person about it.
POINTS = ("pre", "after", "ask")
#: The hook event a point is asked as, on the host's hook server.
POINT_EVENTS = {"after": "PostToolUse", "pre": "PreToolUse"}
#: The hook event Codex's output names.
CODEX_EVENT = "PreToolUse"
#: The exit code of a Grok ping that didn't answer: its hook's script decides.
NO_ANSWER = 1
#: The hook event Claude Code gives at each point.
CLAUDE_EVENTS = {"ask": "PermissionRequest", "pre": "PreToolUse"}
#: The permission modes a guard at the ask step is told in place of the session's own.
BYPASS_MODE = "bypassPermissions"
PLAN_MODE = "plan"


def _text(value) -> str | None:
    return value if isinstance(value, str) and value else None


def grok_dropped() -> tuple[str, ...]:
    """The stamps a Grok ping drops from what it inherits: a run limit, a tool list and a
    parent's reserved calls, which belong to the session whose shell started that Grok."""
    return (REFUSE_ENV, RUN_LIMIT_ENV, TOOLS_ENV)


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
                 host_deadline: float | None = None, due: float | None = None):
        from .guards import seen

        self.harness = harness
        #: `pre` or `after` (`POINTS`); an `after` call is never judged here.
        self.point = point
        #: Whether OpenCode's host is asked first (`HOST_ENV`, when set).
        self.host = host
        #: The monotonic time the host's answer must come by; None for no bound.
        self.host_deadline = host_deadline
        #: The monotonic time the judges' answer is due; None for no such time.
        self.due = due
        self.env = dict(os.environ if env is None else env)
        #: The exit code: `NO_ANSWER` for a Grok payload with no tool name.
        self.code = 0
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
                                      watched=False, seen_path=self.seen_path,
                                      warms=False)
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
        agent_id = _text(data.get("agent_id"))
        given = data.get("tool_input")
        given = dict(given) if isinstance(given, Mapping) else {}
        runner = self._runner()
        runner.reload((tool, agent_id, given))
        self.entries = runner.entries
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
        runner.load_judges(call, decision.ask)
        answer = runner.ask(call, decision.ask, end=self.due)
        if answer.deny is not None:
            return render(self.harness, deny=answer.deny)
        return render(self.harness, lines=[*answer.lines, *answer.broken])

    def record(self, last: Mapping[str, Any] | None) -> bool:
        """Write the record when turns' config read and its facts differ from `last`'s
        (the record before the load). A table loaded for one call says less than the whole
        one, so facts that differ are read again from the whole table first. Returns
        whether it wrote."""
        from .guards.seen import FACTS

        runner = self.guards
        if runner is None or not runner.config_ok:
            return False
        def same() -> bool:
            return isinstance(last, Mapping) and all(last.get(f) == runner.facts.get(f)
                                                     for f in FACTS)

        if same():
            return False
        if runner.loaded is not None and runner.loaded.skipped:
            runner.reload()
            if same():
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
        through the socket the call's environment names; no when it names none."""
        if not self.env.get(CODEX_HOST_ENV) and not self.env.get(CODEX_IPC_HOST_ENV):
            return False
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


class GrokPing(Ping):
    """One check of a Grok call (the module's docstring). A refusal made because turns is
    broken gets the way out (`way_out`); with turns' ACP host's mark, only a judge's own
    refusal stops the call."""

    def __init__(self, harness: str = "grok", *, env: Mapping[str, str] | None = None,
                 **rest):
        from .grok_user import HOST_ENV

        dropped = grok_dropped()
        super().__init__(harness, env={
            name: value for name, value in (os.environ if env is None else env).items()
            if name not in dropped}, **rest)
        #: Whether turns' ACP host marked this Grok (`grok_user.HOST_ENV`).
        self.marked = bool(self.env.get(HOST_ENV))

    def read(self, stream) -> dict:
        self.data = self.fields(super().read(stream))
        return self.data

    def fields(self, data: Mapping[str, Any]) -> dict:
        """The payload with Codex's field names, read in either case, a subagent's
        `session_id` as the agent id."""
        out = {}
        for snake, camel in (("tool_name", "toolName"), ("tool_input", "toolInput"),
                             ("session_id", "sessionId"), ("tool_use_id", "toolUseId"),
                             ("cwd", "cwd"), ("transcript_path", "transcriptPath")):
            value = data.get(snake)
            out[snake] = value if value is not None else data.get(camel)
        child = _text(data.get("subagentType")) or _text(data.get("agent_type")) \
            or _text(data.get("agentType"))
        out["agent_id"] = _text(out.get("session_id")) if child else None
        return out

    def way_out(self, reason: str) -> str:
        """A refusal made because turns is broken: the hook file to delete, then `reason`
        (`grok_user.way_out`)."""
        from . import grok_user

        return grok_user.way_out(reason, self.env)

    def judge(self, data: Mapping[str, Any]) -> str | None:
        from .guards import ToolCall
        from .guards.run import break_deny, break_line, decide
        from .guards.seen import STAND_IN_PREFIX

        tool = _text(data.get("tool_name"))
        if tool is None:
            self.code = NO_ANSWER
            return None
        agent_id = _text(data.get("agent_id"))
        given = data.get("tool_input")
        given = dict(given) if isinstance(given, Mapping) else {}
        runner = self._runner()
        runner.reload((tool, agent_id, given))
        self.entries = runner.entries
        entries = self.entries
        if self.marked:
            entries = tuple(e for e in entries if not e.id.startswith(STAND_IN_PREFIX))
        decision = decide(entries, tool, agent_id, given)
        if decision.deny is not None:
            stand_in = next((e for e in entries if e.id in decision.covering
                             and not e.judge), None)
            if stand_in is not None and stand_in.id.startswith(STAND_IN_PREFIX):
                return render(self.harness, deny=self.way_out(decision.deny))
            return render(self.harness, deny=decision.deny)
        if not decision.ask:
            return render(self.harness)
        cwd = data.get("cwd")
        cwd = cwd if isinstance(cwd, str) and os.path.isabs(cwd) else os.getcwd()
        call = ToolCall(self.harness, _text(data.get("session_id")), agent_id, tool,
                        _text(data.get("tool_use_id")), given, cwd,
                        _text(data.get("transcript_path")), self.env)
        runner.load_judges(call, decision.ask)
        if not self.marked:
            answer = runner.ask(call, decision.ask, end=self.due)
            if answer.deny is None:
                return render(self.harness, lines=[*answer.lines, *answer.broken])
            if answer.deny in {break_deny(b.id, b.why, fix=b.fix) for b in answer.breaks
                               if b.denied}:
                return render(self.harness, deny=self.way_out(answer.deny))
            return render(self.harness, deny=answer.deny)
        # Marked: each judge asked alone, so a break's refusal never hides a judge's own.
        lines: list[str] = []
        broken: list[str] = []
        keep_ms = sum(e.deadline_ms for e in entries if e.id in decision.ask)
        for gid in decision.ask:
            keep_ms -= next(e.deadline_ms for e in entries if e.id == gid)
            answer = runner.ask(call, [gid], end=self.due, keep_ms=keep_ms)
            denied = [b for b in answer.breaks if b.denied]
            if answer.deny is not None and not denied:
                return render(self.harness, deny=answer.deny)
            lines += answer.lines
            broken += [*answer.broken, *(break_line(b.id, b.why) for b in denied)]
        return render(self.harness, lines=[*lines, *broken])

    def unanswered(self) -> str | None:
        """The answer when the ping didn't answer in time: none, with `NO_ANSWER`, when
        the payload didn't read; the pass with the mark; else the refusal with the way
        out when an entry that refuses on error covers the call, or the pass."""
        if _text((self.data or {}).get("tool_name")) is None:
            self.code = NO_ANSWER
            return None
        if self.marked or super().unanswered() is None:
            return render(self.harness)
        return render(self.harness, deny=self.way_out(CANNOT_CHECK))


def claude_line(point: str, *, deny: str | None = None, allow: bool = False,
                lines=()) -> str | None:
    """The answer in Claude Code's hook form at `point`: a refusal, an allow with the
    guards' `lines`, the lines alone, or None for no answer. The ask step has only the
    refusal."""
    out: dict[str, Any] = {"hookEventName": CLAUDE_EVENTS[point]}
    if point == "ask":
        if deny is None:
            return None
        out["decision"] = {"behavior": "deny", "message": deny}
    elif deny is not None:
        out.update(permissionDecision="deny", permissionDecisionReason=deny)
    else:
        if allow:
            out["permissionDecision"] = "allow"
        if lines:
            out["additionalContext"] = "\n".join(lines)
        if len(out) == 1:
            return None
    return json.dumps({"hookSpecificOutput": out}, separators=(",", ":"))


def claude_shaped(data: Mapping[str, Any], point: str) -> bool:
    """Whether a Claude Code payload has the shape a call is judged by at `point`."""
    cwd = data.get("cwd")
    return (data.get("hook_event_name") == CLAUDE_EVENTS[point]
            and _text(data.get("tool_name")) is not None
            and _text(data.get("session_id")) is not None
            and isinstance(data.get("tool_input"), dict)
            and isinstance(cwd, str) and os.path.isabs(cwd)
            and all(data.get(name) is None or isinstance(data[name], str) for name in
                    ("agent_id", "permission_mode", "tool_use_id", "transcript_path")))


class ClaudePing(Ping):
    """One check of a Claude Code cloud session's call (the module's docstring).

    `env` is the session's environment and `placed` the hook's `--env` variables. With
    `own_process` the process's environment becomes the guards' before they load.
    `deadline` is the monotonic time of the wall, and `sealed` stands in for
    `claude_cloud.sealed` (tests)."""

    def __init__(self, *, env: Mapping[str, str], placed: Mapping[str, str],
                 deadline: float, own_process: bool = False, sealed=None, guards=None,
                 seen_path=None, out=None, point: str = "pre"):
        from . import claude_cloud

        super().__init__("claude", env=claude_cloud.judge_env(env, placed), guards=guards,
                         seen_path=seen_path, out=out, point=point,
                         due=deadline - JUDGE_MARGIN_S)
        self.placed = dict(placed)
        self.own_process = own_process
        self._sealed = sealed if sealed is not None else claude_cloud.sealed
        self._remote = claude_cloud.is_remote(env)
        self._step = "ask" if point == "ask" else "call"
        #: The first refusal a judge gave, kept as the judge returned.
        self._kept: str | None = None
        #: The guards' refusal, or None, once every covering guard was asked.
        self._refusal: str | None = None
        self._asked = False

    def _settings(self) -> tuple[list[str], int]:
        from . import config as turns_config
        from .guards import MAX_WAIT_KEY, ON_KEY

        settings = turns_config.load(self.placed)
        return list(settings[ON_KEY]), int(settings[MAX_WAIT_KEY])

    def _runner(self):
        if self.guards is None:
            from .guards.run import GuardRunner

            # Read while the process holds nothing of the session's.
            try:
                kept = self._settings()
            except Exception as exc:  # noqa: BLE001 - `reload` says it, as for any config
                failed = exc

                def settings():
                    raise failed
            else:
                def settings():
                    return kept
            self.guards = GuardRunner("claude", env=self.env, settings=settings,
                                      watched=False, seen_path=self.seen_path,
                                      in_endpoint=False, warms=False)
        return self.guards

    def read(self, stream) -> dict:
        try:
            data = json.loads(stream.read())
        except (OSError, ValueError) as exc:
            log.warning("the check could not read its payload: %s", exc)
            data = None
        self.data = data if isinstance(data, dict) else {}
        return self.data

    def work(self, stream) -> None:
        from .guards import seen

        try:
            if not claude_shaped(self.read(stream), self.point):
                self.say(None)
                return
            last = seen.read_record(self.seen_path)
            line = self.judge(self.data)
        except Exception:  # noqa: BLE001 - a failure is no answer; `unanswered` decides
            log.exception("the check failed")
            return
        self.say(line)
        try:
            self.record(last)
        except Exception:  # noqa: BLE001 - the record is best effort past the answer
            log.exception("the check could not write the record")

    def judge(self, data: Mapping[str, Any]) -> str | None:
        from .guards import ToolCall
        from .guards.run import decide

        runner = self._runner()
        if self.own_process:
            # A guard file may read the environment as it loads.
            os.environ.clear()
            os.environ.update(self.env)
        runner.reload()
        self.entries = runner.entries
        tool, agent_id, given = self._call(data)
        decision = decide(self.entries, tool, agent_id, given, self._step)
        if decision.deny is not None:
            return claude_line(self.point, deny=decision.deny)
        mode = None
        if self.point == "ask":
            if not decision.ask:
                return None
            mode = _text(data.get("permission_mode"))
            if mode != PLAN_MODE and self._remote and self._holds(runner):
                mode = BYPASS_MODE
        answer = None
        if decision.ask:
            call = ToolCall("claude", data["session_id"], agent_id, tool,
                            _text(data.get("tool_use_id")), given, data["cwd"],
                            _text(data.get("transcript_path")), self.env,
                            permission_mode=mode)
            runner.load_judges(call, decision.ask)
            answer = runner.ask(call, decision.ask, self._step, end=self.due,
                                on_refused=self._keep)
            self._refusal = answer.deny
        self._asked = True
        if self.point == "ask" or self._refused() is not None:
            return claude_line(self.point, deny=self._refused())
        lines = () if answer is None else (
            *answer.lines, *(f"[turns] guard {b.id} could not check this call ({b.why}), so "
                             "turns left it to Claude Code." for b in answer.breaks
                             if not b.log_only))
        judged = set() if answer is None else set(answer.judged)
        allow = (self._remote and set(decision.covering) <= judged
                 and not (answer is not None and answer.breaks)
                 and not any(e.step == self._step and e.covers(tool, agent_id, given)
                             for e in runner.left_out)
                 and self._holds(runner))
        # A refusal that came meanwhile stands before any allow.
        return claude_line(self.point, deny=self._refused(), allow=allow, lines=lines)

    def _keep(self, reason: str) -> None:
        if self._kept is None:
            self._kept = reason

    def _refused(self) -> str | None:
        """The guards' refusal, or the first one a judge gave though the asking lost it."""
        return self._refusal if self._refusal is not None else self._kept

    def _call(self, data: Mapping[str, Any]) -> tuple[str, str | None, dict]:
        return data["tool_name"], _text(data.get("agent_id")), dict(data["tool_input"])

    def _holds(self, runner) -> bool:
        """Whether the guards loaded with nothing wrong and the seal holds."""
        from .claude_cloud import table_problems

        try:
            return (not table_problems(runner)
                    and self._sealed(runner, env=self.placed).ok is True)
        except Exception:  # noqa: BLE001 - a seal that can't be read doesn't hold
            log.exception("the check could not read the seal")
            return False

    def unanswered(self) -> str | None:
        """The answer when the check failed or ran to its wall: the refusal a guard gave,
        or one where the table loaded and a guard that refuses on error covers the call;
        else none."""
        if self._asked or self._kept is not None:
            return claude_line(self.point, deny=self._refused())
        data, entries = self.data, self.entries
        if not data or entries is None or not claude_shaped(data, self.point):
            return None
        tool, agent_id, given = self._call(data)
        covering = [e for e in entries if e.step == self._step
                    and e.covers(tool, agent_id, given)]
        deny = next((e.deny for e in covering if not e.judge), None)
        if deny is None and any(e.on_error == "deny" for e in covering):
            deny = CANNOT_CHECK
        return claude_line(self.point, deny=deny)


def run(harness: str, *, wait_s: float = WAIT_S, stream=None, out=None,
        env: Mapping[str, str] | None = None, guards=None, seen_path=None,
        started: float | None = None, point: str = "pre", host: bool = False,
        placed: Mapping[str, str] | None = None, own_process: bool = False,
        sealed=None) -> int:
    """One ping: answer the payload on `stream` (default stdin) on `out` (default stdout)
    within `wait_s` of `started` (default now), at `point`; with `host`, OpenCode's host
    is asked first. `placed`, `own_process` and `sealed` are `ClaudePing`'s. Returns 0,
    or `NO_ANSWER` for a Grok payload with no tool name."""
    started = time.monotonic() if started is None else started
    # What the wall's refusal needs is imported here, not on the thread that may hang.
    from .guards import run as _guards_run, seen as _seen  # noqa: F401 -- loaded early

    cap_ms = max(1, int((wait_s - MARGIN_S) * 1000))
    ping: Ping
    if harness == "claude":
        ping = ClaudePing(env=os.environ if env is None else env, placed=placed or {},
                          deadline=started + wait_s, own_process=own_process,
                          sealed=sealed, guards=guards, seen_path=seen_path, out=out,
                          point=point)
    else:
        ping_class = GrokPing if harness == "grok" else Ping
        ping = ping_class(harness, env=env, guards=guards, seen_path=seen_path,
                          judge_cap_ms=cap_ms, out=out, point=point, host=host,
                          host_deadline=started + wait_s - MARGIN_S,
                          due=started + wait_s - ANSWER_S)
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
    return ping.code


class _Stdout:
    """The process's own stdout, kept by a descriptor no guard and no child of one has."""

    def __init__(self, fd: int):
        self._fd = fd

    def write(self, text: str) -> None:
        left = text.encode("utf-8")
        while left:
            left = left[os.write(self._fd, left):]

    def flush(self) -> None:
        """Nothing waits: `write` hands every byte over."""


def _run_claude(args, started: float) -> int:
    """`main` for Claude Code: the process's environment becomes `--env`'s, stdout is kept
    for the answer alone, and the process ends without waiting for a guard's threads."""
    session = dict(os.environ)
    placed = dict(pair.partition("=")[::2] for pair in args.env)
    os.environ.clear()
    os.environ.update(placed)
    out = _Stdout(os.dup(1))
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    run("claude", wait_s=args.wait_s, started=started, point=args.point, env=session,
        placed=placed, own_process=True, stream=sys.stdin.buffer, out=out)
    os._exit(0)


def main(argv=None) -> int:
    """The check's command. A wrong command line exits 2, but 1 where it is Claude Code's,
    which reads a hook's exit 2 as a refusal."""
    words = sys.argv[1:] if argv is None else list(argv)
    try:
        return _main(words)
    except SystemExit as exc:
        if exc.code and {"claude", "--harness=claude"} & set(words):
            return 1
        raise


def _main(argv: list[str]) -> int:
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
                        help="before the call (default), after it (OpenCode), or when "
                             "Claude Code would ask the person")
    parser.add_argument("--env", action="append", default=[], metavar="NAME=VALUE",
                        help="a variable the check reads its own config by; Claude Code's "
                             "hook only")
    parser.add_argument("--wait-s", type=float, default=WAIT_S,
                        help=f"the most the ping takes, in seconds (default {WAIT_S:g})")
    args = parser.parse_args(argv)
    if args.wait_s <= MARGIN_S:
        parser.error(f"--wait-s must be more than {MARGIN_S:g}")
    if not args.guards_only and args.harness != "opencode":
        parser.error("only --harness opencode asks a host; use --guards-only")
    if args.point == "after" and args.harness != "opencode":
        parser.error("--point after is OpenCode's")
    if args.point == "ask" and args.harness != "claude":
        parser.error("--point ask is Claude Code's")
    if any(not pair.partition("=")[0] or "=" not in pair for pair in args.env):
        parser.error("--env takes NAME=VALUE")
    if args.env and args.harness != "claude":
        parser.error("--env is Claude Code's")
    if args.harness == "claude":
        return _run_claude(args, started)
    if args.harness == "grok":
        # A Grok started in a stamped session's shell inherits that session's stamps.
        os.environ.pop(REFUSE_ENV, None)
        os.environ.pop(RUN_LIMIT_ENV, None)
        os.environ.pop(TOOLS_ENV, None)
    return run(args.harness, wait_s=args.wait_s, started=started, point=args.point,
               host=not args.guards_only)


__all__ = [
    "ANSWER_S",
    "BYPASS_MODE",
    "CANNOT_CHECK",
    "CLAUDE_EVENTS",
    "ClaudePing",
    "GrokPing",
    "HARNESSES",
    "JUDGE_MARGIN_S",
    "MARGIN_S",
    "NO_ANSWER",
    "PLAN_MODE",
    "POINTS",
    "POINT_EVENTS",
    "Ping",
    "RECORD_WAIT_S",
    "WAIT_S",
    "claude_line",
    "claude_shaped",
    "codex_deny",
    "grok_dropped",
    "main",
    "render",
    "run",
]

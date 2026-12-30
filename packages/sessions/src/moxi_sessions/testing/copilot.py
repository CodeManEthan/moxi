"""Synthetic GitHub Copilot CLI session records for tests.

`CopilotSession` writes `<root>/<session id>/events.jsonl` and `workspace.yaml` in the
shapes Copilot 1.0.129 writes, where `root` stands for Copilot's `session-state` folder.
Every agent's lines go into the one file; a helper's carry its `agentId`. As Copilot
does, a person's prompt opens an interaction and every agent's lines while it runs carry
its `interactionId`, a helper's own prompt included. `helper_run`
writes a run of the shape a scripted model gave: a main agent that starts a helper,
which starts a helper of its own, each model call with its usage record.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from moxi.files import atomic_write

SESSION = "0190d000-0000-7000-8000-00000000c0c1"
START = 1793354400.0
VERSION = "1.0.129"


def _stamp(when: float) -> str:
    moment = datetime.fromtimestamp(when, timezone.utc)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class CopilotSession:
    """One Copilot session's file, built line by line. `agent` on a method names the
    helper whose line it is; None is the main agent."""

    def __init__(self, root: str | Path, *, session_id: str = SESSION,
                 cwd: str = "/work/project", start: float = START,
                 model: str = "gpt-model-x"):
        self.root = Path(root)
        self.session_id = session_id
        self.cwd = cwd
        self.model = model
        self.clock = start
        self.start_time = start
        self.path = self.root / session_id / "events.jsonl"
        self.lines: list[str] = []
        self._ids = 0
        self._last: str | None = None
        self._turns: dict[str | None, int] = {}
        self._interaction = ""
        self._written = 0

    def _id(self, prefix: str) -> str:
        self._ids += 1
        return f"{prefix}-{self._ids:04d}"

    def add_raw(self, text: str) -> int:
        self.lines.append(text)
        return len(self.lines)

    def event(self, kind: str, data: dict[str, Any], *, agent: str | None = None,
              **top: Any) -> int:
        """Append one event line; `top` adds top-level keys."""
        entry: dict[str, Any] = {"type": kind, "data": data, "id": self._id("ev"),
                                 "timestamp": _stamp(self.clock), "parentId": self._last}
        if agent is not None:
            entry["agentId"] = agent
        entry.update(top)
        self._last = entry["id"]
        self.clock += 0.01
        self.lines.append(json.dumps(entry, separators=(",", ":")))
        return len(self.lines)

    def start(self) -> int:
        return self.event("session.start", {
            "sessionId": self.session_id, "version": 1, "producer": "copilot-agent",
            "copilotVersion": VERSION, "startTime": _stamp(self.start_time),
            "context": {"cwd": self.cwd, "gitRoot": self.cwd, "branch": "main"},
            "remoteSteerable": False, "alreadyInUse": False})

    def model_change(self, model: str | None = None, *, agent: str | None = None) -> int:
        return self.event("session.model_change", {
            "newModel": model or self.model, "reasoningEffort": None,
            "source": "agent" if agent else "startup"}, agent=agent)

    def user(self, text: str = "Hello.", *, agent: str | None = None,
             source: str | None = None) -> str:
        """A prompt; returns its interaction id. The main agent's opens a new interaction;
        a helper's carries the one in force, as every agent's lines do."""
        if agent is None or not self._interaction:
            self._interaction = self._id("ia")
        interaction = self._interaction
        self._turns[agent] = 0
        data: dict[str, Any] = {"content": text, "transformedContent": text,
                                "messageId": self._id("msg"), "delivery": "idle",
                                "interactionId": interaction, "turnId": "0"}
        if source is not None:
            data["source"] = source
        self.event("user.message", data, agent=agent)
        return interaction

    def turn_start(self, *, agent: str | None = None) -> int:
        return self.event("assistant.turn_start", {
            "turnId": str(self._turns.get(agent, 0)),
            "interactionId": self._interaction, "agentMode": "interactive"}, agent=agent)

    def turn_end(self, *, agent: str | None = None) -> int:
        turn = self._turns.get(agent, 0)
        self._turns[agent] = turn + 1
        return self.event("assistant.turn_end", {"turnId": str(turn)}, agent=agent)

    def usage(self, *, agent: str | None = None, input_tokens: int = 2000,
              cache_read: int = 0, cache_write: int = 0, output: int = 7,
              usage_id: str | None = None) -> str:
        """One model call's usage record; returns its usage id."""
        usage_id = usage_id or self._id("use")
        self.event("session.usage_record", {"apiCallIdFromUsageId": True, "usage": {
            "accounting": {"sourceSessionId": self.session_id, "sequence": self._ids,
                           "usageId": usage_id},
            "model": self.model, "modelDisplayName": self.model,
            "initiator": "sub-agent" if agent else "user", "cost": 0.0,
            "inputTokens": input_tokens, "outputTokens": output,
            "cacheReadTokens": cache_read, "cacheWriteTokens": cache_write,
            "apiEndpoint": "/chat/completions", "finishReason": "stop"}}, agent=agent)
        return usage_id

    def assistant(self, text: str = "Done.", *, agent: str | None = None,
                  calls: list[dict[str, Any]] | None = None) -> int:
        data: dict[str, Any] = {"messageId": self._id("msg"), "model": self.model,
                                "content": text, "toolRequests": calls or [],
                                "interactionId": self._interaction,
                                "turnId": str(self._turns.get(agent, 0)),
                                "outputTokens": 7}
        return self.event("assistant.message", data, agent=agent)

    def tool_call(self, name: str, arguments: Any, *, agent: str | None = None) -> str:
        """The model asks for a tool and it starts; returns the call id."""
        call_id = self._id("call")
        self.assistant("", agent=agent, calls=[{"toolCallId": call_id, "name": name,
                                                 "arguments": arguments,
                                                 "type": "function"}])
        self.event("tool.execution_start", {
            "toolCallId": call_id, "toolName": name, "arguments": arguments,
            "turnId": str(self._turns.get(agent, 0)), "model": self.model}, agent=agent)
        return call_id

    def tool_result(self, call_id: str, text: str = "ok", *, agent: str | None = None,
                    failed: bool = False) -> int:
        data: dict[str, Any] = {"toolCallId": call_id, "model": self.model,
                                "interactionId": self._interaction,
                                "turnId": str(self._turns.get(agent, 0)),
                                "success": not failed}
        if failed:
            data["error"] = {"message": text}
        else:
            data["result"] = {"content": text}
        return self.event("tool.execution_complete", data, agent=agent)

    def subagent(self, call_id: str, name: str, *, parent: str | None = None) -> str:
        """The helper a `task` call `call_id` started; returns its agent id."""
        agent = self._id("agent")
        data: dict[str, Any] = {"toolCallId": call_id, "agentName": "general-purpose",
                                "agentDisplayName": name, "agentDescription": name,
                                "model": self.model, "agentType": "general-purpose",
                                "executionMode": "background",
                                "interactionId": self._interaction}
        if parent is not None:
            data["parentId"] = parent
        self.event("subagent.started", data, agent=agent)
        return agent

    def subagent_done(self, agent: str, call_id: str, *, total_tokens: int) -> int:
        return self.event("subagent.completed", {
            "toolCallId": call_id, "agentName": "general-purpose",
            "model": self.model, "totalTokens": total_tokens,
            "interactionId": self._interaction}, agent=agent)

    def compaction(self, *, pre_tokens: int, agent: str | None = None) -> int:
        return self.event("session.compaction_complete", {
            "success": True, "preCompactionTokens": pre_tokens,
            "postCompactionTokens": pre_tokens // 4, "trigger": "threshold"}, agent=agent)

    def abort(self, reason: str = "user_initiated", *, agent: str | None = None) -> int:
        return self.event("abort", {"reason": reason}, agent=agent)

    def shutdown(self, *, input_tokens: int, requests: int) -> int:
        """The session's end, with its sums: never requests of their own."""
        return self.event("session.shutdown", {"accountingSnapshot": {
            "totalUserRequests": 1, "modelMetrics": {self.model: {
                "requests": {"count": requests, "cost": 0.0},
                "usage": {"inputTokens": input_tokens, "outputTokens": 7 * requests,
                          "cacheReadTokens": 0, "cacheWriteTokens": 0}}}}})

    def model_call(self, *, agent: str | None = None, input_tokens: int,
                   tool: tuple[str, Any] | None = None, text: str = "Done.") -> str:
        """One model round: its turn start, its usage record, then a tool call (whose
        id is returned) or a text answer, and for a text answer the turn's end."""
        self.turn_start(agent=agent)
        self.usage(agent=agent, input_tokens=input_tokens,
                   cache_read=0 if input_tokens <= 2000 else input_tokens - 700)
        if tool is None:
            self.assistant(text, agent=agent)
            self.turn_end(agent=agent)
            return ""
        return self.tool_call(tool[0], tool[1], agent=agent)

    def write(self, *, name: str | None = "Synthetic session",
              workspace: str | None = None) -> Path:
        """Write the file whole and `workspace.yaml` beside it: `workspace` as given,
        else one with `name` as its plain `name:` line (none when `name` is None)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.path, "".join(line + "\n" for line in self.lines), mode=0o644)
        if workspace is None:
            rows = [f"id: {self.session_id}", f"cwd: {self.cwd}"]
            if name is not None:
                rows.append(f"name: {name}")
            rows += ["user_named: false", f"created_at: {_stamp(self.start_time)}"]
            workspace = "".join(row + "\n" for row in rows)
        atomic_write(self.path.with_name("workspace.yaml"), workspace, mode=0o644)
        self._written = len(self.lines)
        return self.path

    def flush(self) -> Path:
        """Append the lines added since the last write."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            for line in self.lines[self._written:]:
                fh.write(line + "\n")
        self._written = len(self.lines)
        return self.path

    def offset(self, line: int) -> int:
        return sum(len(text.encode()) + 1 for text in self.lines[:line - 1])


def helper_run(root: str | Path, **kwargs: Any) -> tuple[CopilotSession, dict[str, Any]]:
    """A written session of the shape a scripted model gave Copilot 1.0.129: the main
    agent starts helper `kid`, which runs a command and starts helper `grand`; `grand`
    runs two commands and answers; then `kid` runs one more and answers, and the main
    agent answers. Ten model calls: three of the main agent, four of `kid`, three of
    `grand`, input tokens 2000, 4000, ... per agent. Returns the session and what it
    wrote: `agents` ({"kid": id, "grand": id}), `requests` (agent id or None to its
    calls' input tokens) and `usage_ids` (each agent's, in order)."""
    session = CopilotSession(root, **kwargs)
    requests: dict[str | None, list[int]] = {None: []}
    usage_ids: dict[str | None, list[str]] = {}

    def call(agent: str | None, tool: tuple[str, Any] | None = None,
             text: str = "Done.") -> str:
        size = 2000 * (len(requests.setdefault(agent, [])) + 1)
        requests[agent].append(size)
        call_id = session.model_call(agent=agent, input_tokens=size, tool=tool, text=text)
        usage_ids.setdefault(agent, []).append(json.loads(
            next(line for line in reversed(session.lines)
                 if '"session.usage_record"' in line))["data"]["usage"]["accounting"]
            ["usageId"])
        return call_id

    def bash(step: str) -> tuple[str, Any]:
        return ("bash", {"command": f"echo {step}", "description": step})

    def task(name: str) -> tuple[str, Any]:
        return ("task", {"description": name, "prompt": f"do {name}",
                         "agent_type": "general-purpose", "name": name})

    session.start()
    session.model_change()
    session.user("Start the helpers.")
    kid_call = call(None, task("kid"))
    kid = session.subagent(kid_call, "kid")
    session.tool_result(kid_call, f"Agent started in background with agent_id: {kid}.")
    session.turn_end()
    main_bash = call(None, bash("main"))
    session.model_change(agent=kid)
    session.user("do kid", agent=kid, source=f"agent-{session.session_id}")
    kid_bash = call(kid, bash("step1"))
    session.tool_result(kid_bash, "step1", agent=kid)
    session.turn_end(agent=kid)
    grand_call = call(kid, task("grand"))
    grand = session.subagent(grand_call, "grand", parent=kid)
    session.model_change(agent=grand)
    session.user("do grand", agent=grand, source=f"agent-{kid}")
    for step in ("g1", "g2"):
        grand_bash = call(grand, bash(step))
        session.tool_result(grand_bash, step, agent=grand)
        session.turn_end(agent=grand)
    call(grand, text="grand done")
    session.subagent_done(grand, grand_call, total_tokens=12021)
    session.tool_result(grand_call, "grand done", agent=kid)
    session.turn_end(agent=kid)
    kid_last = call(kid, bash("step2"))
    session.tool_result(kid_last, "step2", agent=kid)
    session.turn_end(agent=kid)
    call(kid, text="kid done")
    session.subagent_done(kid, kid_call, total_tokens=20028)
    session.tool_result(main_bash, "main")
    session.turn_end()
    call(None, text="started")
    total = sum(sum(sizes) for sizes in requests.values())
    session.shutdown(input_tokens=total, requests=sum(map(len, requests.values())))
    session.write(name="Start the helpers.")
    return session, {"agents": {"kid": kid, "grand": grand}, "requests": requests,
                     "usage_ids": usage_ids}


__all__ = ["CopilotSession", "SESSION", "START", "VERSION", "helper_run"]

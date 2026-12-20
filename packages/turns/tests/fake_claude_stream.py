"""A stub `claude` for the Claude host's tests: `claude -p --input-format stream-json`.

It reads stream-json messages from stdin, writes the stream lines Claude Code 2.1.332
writes for them (`command_lifecycle`, `system/init`, `rate_limit_event`, `assistant`,
`result`, `background_tasks_changed`, `control_response`), and runs the hook commands
of its `--settings` file through the shell as Claude Code does, with the hook's input on
the command's stdin. No model runs. `claude --version` prints `$FAKE_CLAUDE_VERSION`.

What Claude Code does with a message, as the stub does it: between turns every waiting
message starts at once, all of them in one turn; during a turn a `next` (or unnamed)
message joins it at the turn's next step and a `later` one waits for its end; a
background task's report starts a turn of its own between turns and joins a running one.
`stop_task` stops a background task: on Linux Claude Code answers it with a turn of
its own, and on macOS it starts no turn for it, so the stopped task's notice is held
and joins the next turn that starts for any reason, as a replayed user message ahead
of that turn's prompt, whose `result` names only that turn's own messages.
`cancel_async_message` withdraws a message still waiting.

A message's text may hold steps, each `[[word args]]`, run in order in its turn:

    [[sleep S]]          foreground work for S seconds
    [[tail S]]           S seconds after the turn's last step, before its Stop
    [[bg KIND ID S]]     a background task (shell, monitor or subagent) that reports
                         after S seconds; 0 never reports
    [[child]]            a real process tree: a child in a session of its own whose own
                         child sits in a group of its own (pids in children.json);
                         that group of its own is the Linux tree, while on macOS a
                         background shell's command stays in its `zsh`'s process
                         group, and the watch ends it either way
    [[tool NAME [N]]]    a main-loop tool call: PostToolUse, with `tool_input`
                         `{"name": NAME}` and `tool_response` `{"status": 200, "json":
                         <N characters, default 2>, "summary": "ok"}`
    [[subtool NAME]]     a subagent's tool call: PostToolUse with its agent id
    [[subprompt]]        a subagent's UserPromptSubmit
    [[compact]]          a compaction: SessionStart `compact`
    [[error]]            the turn's result is an error
    [[noresult]]         the turn writes no result
    [[resultlate S]]     the result comes S seconds after the Stop
    [[exit N]]           the process exits N at once
    [[hang]]             the turn never ends

Driven by its environment:

    FAKE_STREAM_DIR           its records: runs.jsonl (each run's argv, pid, parent's
                              pid and MOXI_TURNS_CLAUDE_HOST),
                              stdin.jsonl, hooks.jsonl (each hook's input and output),
                              children.json
    FAKE_STREAM_NO_HOOKS      set: no SessionStart before the first init (hooks off)
    FAKE_STREAM_NO_LIFECYCLE  set: no command_lifecycle lines (an older Claude Code)
    FAKE_STREAM_STOP_NOTICE   how a stopped task's notice arrives: `turn` (the
                              Linux shape, the default) or `join` (the macOS shape)
    FAKE_CLAUDE_VERSION       what `--version` prints
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEP = re.compile(r"\[\[(\w+)([^\]]*)\]\]")
# A child in a session of its own whose own child sits in a group of its own.
CHILD = (
    "import json, os, subprocess, sys, time\n"
    "grand = subprocess.Popen([sys.executable, '-c', "
    "'import os, time; os.setpgid(0, 0); time.sleep(600)'])\n"
    "with open(sys.argv[1], 'w') as fh:\n"
    "    json.dump({'child': os.getpid(), 'grandchild': grand.pid}, fh)\n"
    "time.sleep(600)\n"
)


def install(bin_dir: Path) -> Path:
    """Write an executable `claude` into `bin_dir` that runs this stub."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    path = bin_dir / "claude"
    path.write_text(f"#!{sys.executable}\n"
                    "import sys\n"
                    f"sys.path.insert(0, {str(HERE)!r})\n"
                    "import fake_claude_stream\n"
                    "sys.exit(fake_claude_stream.main(sys.argv[1:]))\n")
    path.chmod(0o755)
    return path


def _value(argv, flag):
    if flag in argv:
        at = argv.index(flag)
        return argv[at + 1] if at + 1 < len(argv) else None
    return None


class Stub:
    def __init__(self, argv):
        self.argv = argv
        self.dir = Path(os.environ["FAKE_STREAM_DIR"])
        self.settings = json.loads(Path(_value(argv, "--settings")).read_text())
        resume = _value(argv, "--resume")
        self.session_id = _value(argv, "--session-id") or resume
        self.source = "resume" if resume else "startup"
        self.out_lock = threading.Lock()
        self.cond = threading.Condition()
        self.waiting: list[dict] = []
        self.tasks: dict[str, dict] = {}
        self.turn_open = False
        self.lifecycle = not os.environ.get("FAKE_STREAM_NO_LIFECYCLE")
        self.stop_notice = os.environ.get("FAKE_STREAM_STOP_NOTICE", "turn")
        self.held: list[str] = []

    # -- records and output ----------------------------------------------------------

    def record(self, name, obj):
        with self.out_lock, open(self.dir / name, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(obj) + "\n")

    def emit(self, obj):
        obj.setdefault("session_id", self.session_id)
        with self.out_lock:
            sys.stdout.write(json.dumps(obj) + "\n")
            sys.stdout.flush()

    def life(self, msg, state):
        if self.lifecycle:
            self.emit({"type": "command_lifecycle", "command_uuid": msg["uuid"],
                       "state": state, "uuid": str(uuid.uuid4())})

    def tasks_changed(self):
        listed = [{"task_id": tid, "task_type": "local_agent"
                   if task["type"] == "subagent" else "local_bash"}
                  for tid, task in self.tasks.items()]
        self.emit({"type": "system", "subtype": "background_tasks_changed",
                   "tasks": listed})

    # -- hooks -----------------------------------------------------------------------

    def hook(self, event, **fields):
        data = {"session_id": self.session_id, "cwd": os.getcwd(),
                "transcript_path": str(self.dir / f"{self.session_id}.jsonl"),
                "hook_event_name": event, **fields}
        outputs = []
        for group in self.settings.get("hooks", {}).get(event, []):
            for one in group.get("hooks", []):
                try:
                    done = subprocess.run(one["command"], shell=True, input=json.dumps(data),
                                          capture_output=True, text=True,
                                          timeout=one.get("timeout", 60))
                    out, code = done.stdout, done.returncode
                except subprocess.TimeoutExpired:
                    out, code = "", None
                self.record("hooks.jsonl", {"event": event, "input": data,
                                            "stdout": out, "code": code,
                                            "command": one["command"]})
                try:
                    outputs.append(json.loads(out) if out.strip() else {})
                except ValueError:
                    outputs.append({})
        return outputs

    # -- stdin -----------------------------------------------------------------------

    def read(self):
        for raw in sys.stdin:
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            self.record("stdin.jsonl", line)
            if line.get("type") == "user":
                msg = {"uuid": line.get("uuid") or str(uuid.uuid4()),
                       "text": line["message"]["content"],
                       "priority": line.get("priority", "next")}
                self.life(msg, "queued")
                with self.cond:
                    self.waiting.append(msg)
                    self.cond.notify_all()
            elif line.get("type") == "control_request":
                self.control(line["request_id"], line["request"])

    def control(self, request_id, request):
        answer = {}
        with self.cond:
            if request.get("subtype") == "stop_task":
                task = self.tasks.pop(request.get("task_id"), None)
                if task is not None and self.stop_notice == "join":
                    # macOS: no turn for the stop; the notice joins the next turn.
                    self.held.append(
                        f"<task-notification><task-id>{request['task_id']}"
                        "</task-id></task-notification>")
                    self.tasks_changed()
                elif task is not None:
                    # Linux: Claude Code answers a stopped task with a turn of its own.
                    task["due"] = time.monotonic()
                    task["stopped"] = True
                    self.tasks[f"{request['task_id']}-stopped"] = {**task,
                                                                   "type": "report"}
                    self.tasks_changed()
            elif request.get("subtype") == "cancel_async_message":
                msg = next((m for m in self.waiting
                            if m["uuid"] == request.get("message_uuid")), None)
                if msg is not None:
                    self.waiting.remove(msg)
                    self.life(msg, "cancelled")
                answer = {"cancelled": msg is not None,
                          "message_uuid": request.get("message_uuid")}
            self.cond.notify_all()
        self.emit({"type": "control_response", "response": {
            "subtype": "success", "request_id": request_id, "response": answer}})

    # -- turns -----------------------------------------------------------------------

    def due_report(self):
        now = time.monotonic()
        for tid, task in self.tasks.items():
            if task["due"] is not None and task["due"] <= now:
                return tid
        return None

    def take_report(self, tid):
        task = self.tasks.pop(tid)
        if task["type"] != "report":
            self.tasks_changed()
        return f"<task-notification><task-id>{tid}</task-id></task-notification>"

    def checkpoint(self, prompt_id, uuids, steps):
        """A model request: `next` messages and due reports join the turn."""
        with self.cond:
            joining = [m for m in self.waiting if m["priority"] != "later"]
            for msg in joining:
                self.waiting.remove(msg)
            reports = []
            while (tid := self.due_report()) is not None:
                reports.append(self.take_report(tid))
        for msg in joining:
            self.life(msg, "started")
            uuids.append(msg["uuid"])
            self.hook("UserPromptSubmit", prompt_id=prompt_id, prompt=msg["text"])
            steps.extend(STEP.findall(msg["text"]))
        for text in reports:
            self.hook("UserPromptSubmit", prompt_id=prompt_id, prompt=text)

    def turn(self, msgs, report):
        for msg in msgs:
            self.life(msg, "started")
        self.emit({"type": "system", "subtype": "init", "cwd": os.getcwd()})
        with self.cond:
            held, self.held = self.held, []
        for notice in held:
            self.emit({"type": "user", "uuid": str(uuid.uuid4()),
                       "message": {"role": "user", "content": notice},
                       "parent_tool_use_id": None, "isReplay": True,
                       "origin": {"kind": "task-notification"}})
        self.emit({"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {
            "seven_day": {"utilization": 0.5, "resetsAt": 1795842000}}}})
        prompt_id = str(uuid.uuid4())
        uuids = [m["uuid"] for m in msgs]
        for notice in held:
            self.hook("UserPromptSubmit", prompt_id=prompt_id, prompt=notice)
        text = "\n\n".join(m["text"] for m in msgs) if msgs else report
        self.hook("UserPromptSubmit", prompt_id=prompt_id, prompt=text)
        steps = [step for m in msgs for step in STEP.findall(m["text"])]
        result, late, error = True, 0.0, False
        while True:
            self.checkpoint(prompt_id, uuids, steps)
            if not steps:
                break
            word, args = steps.pop(0)
            args = args.split()
            if word == "sleep":
                time.sleep(float(args[0]))
            elif word == "tail":
                time.sleep(float(args[0]))
                break
            elif word == "bg":
                kind, tid, after = args[0], args[1], float(args[2])
                with self.cond:
                    self.tasks[tid] = {"type": kind,
                                       "due": time.monotonic() + after if after else None}
                    self.tasks_changed()
            elif word == "child":
                subprocess.Popen([sys.executable, "-c", CHILD,
                                  str(self.dir / "children.json")],
                                 start_new_session=True)
            elif word == "tool":
                size = int(args[1]) if len(args) > 1 else 2
                self.hook("PostToolUse", tool_name=args[0], tool_use_id="toolu-1",
                          tool_input={"name": args[0]},
                          tool_response={"status": 200, "json": "x" * size,
                                         "summary": "ok"})
            elif word == "subtool":
                self.hook("PostToolUse", tool_name=args[0], tool_use_id="toolu-2",
                          agent_id="agent-1", agent_type="general-purpose")
            elif word == "subprompt":
                self.hook("UserPromptSubmit", prompt="a subagent's task",
                          agent_id="agent-1", agent_type="general-purpose")
            elif word == "compact":
                self.hook("SessionStart", source="compact")
            elif word == "error":
                error = True
            elif word == "noresult":
                result = False
            elif word == "resultlate":
                late = float(args[0])
            elif word == "exit":
                sys.stdout.flush()
                os._exit(int(args[0]))
            elif word == "hang":
                time.sleep(3600)
        self.emit({"type": "assistant", "parent_tool_use_id": None, "message": {
            "role": "assistant", "content": [{"type": "text", "text": "done"}],
            "usage": {"input_tokens": 10, "cache_read_input_tokens": 1000}}})
        active = False
        for _ in range(5):
            with self.cond:
                listed = [{"id": tid, "type": task["type"], "status": "running"}
                          for tid, task in self.tasks.items() if task["type"] != "report"]
            outputs = self.hook("Stop", prompt_id=prompt_id, stop_hook_active=active,
                                background_tasks=listed)
            if not any(o.get("decision") == "block" for o in outputs):
                break
            active = True
            self.checkpoint(prompt_id, uuids, steps)
        if result:
            if late:
                time.sleep(late)
            line = {"type": "result", "subtype": "error_during_execution" if error
                    else "success", "is_error": error,
                    "result": "" if error else f"answered {len(uuids)}",
                    "usage": {"input_tokens": 10, "output_tokens": 5},
                    "modelUsage": {"claude-stub": {"inputTokens": 10}}}
            if uuids:
                line["user_message_uuid"] = uuids[0]
                line["user_message_uuids"] = uuids
            else:
                line["origin"] = {"kind": "task-notification", "producer": "session-task"}
            self.emit(line)
        for one in uuids:
            self.life({"uuid": one}, "completed")

    def run(self):
        self.record("runs.jsonl", {"pid": os.getpid(), "argv": self.argv,
                                   "cwd": os.getcwd(), "ppid": os.getppid(),
                                   "host": os.environ.get("MOXI_TURNS_CLAUDE_HOST")})
        if not os.environ.get("FAKE_STREAM_NO_HOOKS"):
            self.hook("SessionStart", source=self.source)
        threading.Thread(target=self.read, daemon=True).start()
        while True:
            with self.cond:
                while not self.waiting and self.due_report() is None:
                    dues = [t["due"] for t in self.tasks.values() if t["due"] is not None]
                    self.cond.wait(max(0.01, min(dues) - time.monotonic()) if dues
                                   else 0.5)
                if self.waiting:
                    msgs, self.waiting = self.waiting, []
                    report = None
                else:
                    msgs, report = [], self.take_report(self.due_report())
            self.turn(msgs, report)


def main(argv):
    if argv == ["--version"]:
        print(f"{os.environ.get('FAKE_CLAUDE_VERSION', '2.1.332')} (Claude Code)")
        return 0
    Stub(argv).run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

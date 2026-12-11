"""A stub of Pi's extension API under Node, and a fake endpoint for it to spawn.

`DRIVER` is a Node module that plays Pi 1.9.0 as its type declarations describe it: it
loads the extension file by its URL (as many copies as a scenario asks), keeps the
handlers each copy registers, and runs Pi's flows through them, every handler awaited:

- a prompt: `input`, `before_agent_start`, `agent_start`, then the run's starting
  messages (the user message, then queued `nextTurn` messages, then the messages
  `before_agent_start` returned), each with its `message_start` and `message_end`. The
  session's file is written once the user message's own `message_end` handlers have run,
  and each later message is appended to it. Then the loop: one queued steer taken before
  each model request (Pi's one-at-a-time steering), the request recorded with the
  messages it carries, the model's step played (`tool` calls with their `tool_call` and
  `tool_result`, a refused call with none, nested calls carrying `parentToolCallId`; or
  `text`), `turn_end`, then
  `agent_end` and `agent_before_settle`. A `continue` there writes its entries, emits
  `agent_start` again and runs another request, as Pi 1.9.0's `agent.continue()` does;
  `agent_settled` comes once, after the last run. An abort stops the loop before its
  next request (or after the boundary), clears the steering queue and settles `aborted`.
- `sendUserMessage`: rejected while streaming; a `/name` with `expandPromptTemplates`
  runs the registered command with a command context (`newSession`, `waitForIdle`);
  anything else starts a prompt of source `extension`. As in Pi 1.9.0, a command name
  two copies register is known only by occurrence (`name:1`, `name:2`), so `/name`
  finds neither and goes in as a prompt.
- `sendMessage`: a steer is queued while streaming or starts a run when idle with
  `triggerTurn`; with no option an idle session stores it with its message events.
- `newSession` and `reload`: `session_shutdown` to the loaded copies, the file loaded
  again as a fresh module, `session_start` to the new copies.
- `registerMcpServer`: recorded with the load and copy that called it (`mcp`). As in Pi
  1.9.0, each load starts with no server registered, and it throws for a name another copy
  of the load registered, for a name a scenario lists in `mcpRefuse` (its message), and
  for a server name with characters other than letters, digits, `_` and `-`.
- A nested call marked `late` gets its `tool_result` after its root's, as a call Pi
  cancelled when its script ended would.

A scenario is a JavaScript module whose default export gets the stub (`pi`) and returns
what the test reads; the driver prints `{result, trace, requests, status, notices,
handlers, commands, shutdown, compacts, mcp}` as its last line.

`endpoint_main` is the fake endpoint: a Python process on the leg's own `LegServer` that
writes the hello a plan names, records every request (with whether the session's file
exists as it arrives) to a log, answers by the plan, and writes a line to the extension
when a control request asks for one. A plan's own `first` line is written with no server,
so a case whose first line the extension refuses runs where the leg isn't served
(Windows). `real_endpoint_main` runs turns' own Pi endpoint with a test's prompt row, or,
with the plan's `no_leg`, on a Python with no Unix socket server, as on Windows."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

#: The folder of this file, put on the path of the endpoint scripts.
TESTS_DIR = Path(__file__).resolve().parent

#: The Node that runs the extension, with the flag type stripping needs on its version,
#: or None with the reason it can't.
_NODE: tuple[list[str] | None, str] | None = None


def node_argv() -> tuple[list[str] | None, str]:
    """`([node, flags...], "")` for a Node that runs a `.ts` file by type stripping (on by
    default from 22.18 and 23.6, behind `--experimental-strip-types` from 22.6), else
    `(None, why)`."""
    global _NODE
    if _NODE is not None:
        return _NODE
    node = shutil.which("node")
    if node is None:
        _NODE = (None, "needs node")
        return _NODE
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True,
                             timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        _NODE = (None, f"node does not run: {exc}")
        return _NODE
    found = re.match(r"v(\d+)\.(\d+)", out)
    if found is None:
        _NODE = (None, f"node names no version: {out!r}")
        return _NODE
    version = (int(found.group(1)), int(found.group(2)))
    if version >= (23, 6) or (22, 18) <= version < (23, 0):
        _NODE = ([node], "")
    elif version >= (22, 6):
        _NODE = ([node, "--experimental-strip-types", "--no-warnings"], "")
    else:
        _NODE = (None, f"node {out} cannot strip TypeScript types (needs 22.6 or later)")
    return _NODE


DRIVER = r"""
import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs'
import { request } from 'node:http'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const [extPath, scenarioPath, workDir, copiesArg] = process.argv.slice(2)
const copies = Number(copiesArg || '1')
const sleep = (ms) => new Promise(r => setTimeout(r, ms))

class FakePi {
  constructor() {
    this.handlers = []          // [{copy, event, fn}]
    this.commands = []          // [{copy, name, opts}]
    this.mcp = []               // [{load, copy, name, config}]
    this.mcpRefuse = {}         // name -> the message its registration throws
    this.loads = 0
    this.trace = []
    this.requests = []
    this.status = []
    this.notices = []
    this.shutdowns = 0
    this.compacts = 0
    this.results = {}           // event -> [result, ...]
    this.mode = 'tui'
    this.editor = ''
    this.model = [{ text: 'done' }]
    this.steerQueue = []
    this.nextTurnQueue = []
    this.streaming = false
    this.controller = null
    this.runs = []
    this.sessions = 0
    this.newSessionState()
  }
  newSessionState() {
    this.sessions += 1
    this.sessionId = `pi-s-${this.sessions}`
    this.sessionFile = join(workDir, `session-${this.sessions}.jsonl`)
    this.entries = []
    this.fileWritten = false
  }
  log(what) { this.trace.push(what) }
  api(copy) {
    const self = this
    return {
      on(event, fn) { self.handlers.push({ copy, event, fn }) },
      registerCommand(name, opts) {
        self.commands = self.commands.filter(c => !(c.copy === copy && c.name === name))
        self.commands.push({ copy, name, opts })
      },
      sendMessage(msg, opts) { return self.sendMessage(msg, opts ?? {}) },
      sendUserMessage(content, opts) { return self.sendUserMessage(content, opts ?? {}) },
      appendEntry(customType, data) { self.entries.push({ type: 'custom', customType, data }) },
      registerMcpServer(name, config) { self.registerMcpServer(copy, name, config) },
    }
  }
  registerMcpServer(copy, name, config) {
    const load = Number(copy.split('.')[0])
    if (!/^[A-Za-z0-9_-]+$/.test(name)) throw new Error(`Invalid MCP server registered by extension "${extPath}": bad name`)
    if (name in this.mcpRefuse) throw new Error(this.mcpRefuse[name])
    const owner = this.mcp.find(m => m.load === load && m.name === name && m.copy !== copy)
    if (owner) throw new Error(`MCP server "${name}" is already registered by extension "${extPath}"`)
    this.mcp = this.mcp.filter(m => !(m.load === load && m.name === name))
    this.mcp.push({ load, copy, name, config: structuredClone(config) })
  }
  ctx() {
    const self = this
    return {
      ui: {
        setStatus(key, text) { self.status.push([key, text ?? null]); self.log(`status:${text ?? ''}`) },
        getEditorText() { return self.editor },
        notify(message, type) { self.notices.push([message, type ?? null]) },
      },
      mode: self.mode,
      hasUI: self.mode === 'tui',
      cwd: workDir,
      sessionManager: {
        getSessionId() { return self.sessionId },
        getSessionFile() { return self.sessionFile },
        getEntries() { return self.entries },
        getHeader() { return { id: self.sessionId } },
      },
      model: { api: 'anthropic-messages', provider: 'anthropic', id: 'stub-model' },
      isIdle() { return !self.streaming },
      signal: self.controller?.signal,
      abort() { self.controller?.abort() },
      hasPendingMessages() { return self.steerQueue.length > 0 },
      shutdown() { self.shutdowns += 1 },
      getContextUsage() { return { tokens: 1200, contextWindow: 200000, percent: 0.6 } },
      compact(options) {
        self.compacts += 1
        ;(async () => {
          const r = await self.emit('session_before_compact', { reason: 'manual', willRetry: false })
          if (r.some(x => x && x.cancel)) { options?.onError?.(new Error('cancelled')); return }
          await self.emit('session_compact', { compactionEntry: {}, fromExtension: true })
          options?.onComplete?.({})
        })()
      },
    }
  }
  commandCtx() {
    const self = this
    return { ...this.ctx(),
      async newSession() { await self.replace('new'); return { cancelled: false } },
      async waitForIdle() { while (self.streaming) await sleep(10) },
    }
  }
  async load() {
    this.loads += 1
    for (let i = 0; i < copies; i += 1) {
      const copy = `${this.loads}.${i}`
      const mod = await import(`${pathToFileURL(extPath).href}?load=${copy}`)
      await mod.default(this.api(copy))
    }
  }
  live() {
    // The copies of the last load are the ones Pi runs.
    const last = `${this.loads}.`
    return this.handlers.filter(h => h.copy.startsWith(last))
  }
  /** The last load's commands by the names Pi 1.9.0 invokes them by. */
  invocations() {
    const last = `${this.loads}.`
    const live = this.commands.filter(c => c.copy.startsWith(last))
    const counts = new Map()
    for (const c of live) counts.set(c.name, (counts.get(c.name) ?? 0) + 1)
    const seen = new Map()
    return live.map(c => {
      const n = (seen.get(c.name) ?? 0) + 1
      seen.set(c.name, n)
      return { name: counts.get(c.name) > 1 ? `${c.name}:${n}` : c.name, opts: c.opts }
    })
  }
  async emit(event, payload, ctx) {
    const out = []
    const c = ctx ?? this.ctx()
    for (const h of this.live()) {
      if (h.event !== event) continue
      out.push(await h.fn(payload, c))
    }
    ;(this.results[event] ??= []).push(...out.filter(x => x !== undefined))
    return out
  }
  async start(reason = 'startup') {
    await this.load()
    await this.emit('session_start', { reason })
  }
  async replace(reason) {
    await this.emit('session_shutdown', { reason })
    this.handlers = []
    this.commands = []
    if (reason !== 'reload') this.newSessionState()
    await this.load()
    await this.emit('session_start', { reason })
  }
  async quit() { await this.emit('session_shutdown', { reason: 'quit' }) }
  writeEntry(message) {
    this.entries.push({ type: 'message', message })
    if (this.fileWritten) appendFileSync(this.sessionFile, JSON.stringify(message) + '\n')
  }
  async addMessage(message) {
    this.log(`message_start:${message.role}:begin`)
    await this.emit('message_start', { message })
    this.log(`message_start:${message.role}:end`)
    await this.emit('message_end', { message })
    this.writeEntry(message)
    if (message.role === 'user' && !this.fileWritten) {
      writeFileSync(this.sessionFile, this.entries.map(e => JSON.stringify(e.message ?? e)).join('\n') + '\n')
      this.fileWritten = true
      this.log('file-written')
    }
  }
  sendUserMessage(content, opts) {
    if (opts.expandPromptTemplates && content.startsWith('/')) {
      const name = content.slice(1).split(' ')[0]
      const cmd = this.invocations().find(c => c.name === name)
      if (cmd) return (async () => { await cmd.opts.handler('', this.commandCtx()) })()
    }
    if (this.streaming && !opts.deliverAs) throw new Error('Agent is already processing')
    const run = this.prompt(content, 'extension')
    this.runs.push(run)
    return Promise.resolve()
  }
  sendMessage(msg, opts) {
    const message = { role: 'custom', ...msg }
    if (this.streaming && opts.deliverAs === 'steer') { this.steerQueue.push(message); this.log(`queued-steer`); return }
    if (opts.deliverAs === 'nextTurn') { this.nextTurnQueue.push(message); return }
    if (!this.streaming && opts.triggerTurn) { this.runs.push(this.run(message)); return }
    if (this.streaming) { this.steerQueue.push(message); return }
    this.runs.push(this.addMessage(message))
  }
  async prompt(text, source = 'interactive') {
    if (this.streaming) throw new Error('Agent is already processing')
    this.streaming = true
    await this.emit('input', { text, source })
    return this.run({ role: 'user', content: [{ type: 'text', text }] }, true)
  }
  async run(first, already = false) {
    this.streaming = true
    this.controller = new AbortController()
    const signal = this.controller.signal
    const before = first.role === 'user'
      ? await this.emit('before_agent_start', { messageType: 'user', prompt: first.content[0].text })
      : await this.emit('before_agent_start', { messageType: 'custom', message: first })
    await this.emit('agent_start', {})
    const starting = [first, ...this.nextTurnQueue.splice(0)]
    for (const r of before) if (r && r.message) starting.push({ role: 'custom', ...r.message })
    let aborted = false
    for (const m of starting) {
      await this.addMessage(m)
    }
    let answered = false
    let index = 0
    for (;;) {
      // One low-level run: requests until the model answers with no steer queued.
      for (;;) {
        if (signal.aborted) { aborted = true; break }
        const steer = this.steerQueue.shift()
        if (steer) await this.addMessage(steer)
        if (signal.aborted) { aborted = true; break }
        // A Stop refused for ever would run on without end: fail the scenario instead.
        if (this.requests.length >= 100) throw new Error('fake Pi: a 101st model request; a refused stop never let go?')
        const carried = this.entries.filter(e => e.message).map(e => e.message)
        this.requests.push(carried.map(m => ({ role: m.role, text: typeof m.content === 'string' ? m.content : (m.content ?? []).map(b => b.text ?? '').join(''), details: m.details ?? null })))
        this.log(`request:${this.requests.length}`)
        const step = this.model[Math.min(index, this.model.length - 1)]
        index += 1
        if (step.wait) {
          const until = Date.now() + step.wait
          while (Date.now() < until && !signal.aborted) await sleep(10)
          if (signal.aborted) { aborted = true; break }
        }
        const toolResults = []
        if (step.tools) {
          const assistant = { role: 'assistant', content: [], usage: { input: 10, output: 5 } }
          await this.addMessage(assistant)
          for (const t of step.tools) toolResults.push(...await this.callTool(t, null, index))
          await this.emit('turn_end', { turnIndex: index, message: assistant, toolResults })
          continue
        }
        const assistant = { role: 'assistant', content: [{ type: 'text', text: step.text ?? 'done' }], usage: { input: 10, output: 5 } }
        await this.addMessage(assistant)
        answered = true
        await this.emit('turn_end', { turnIndex: index, message: assistant, toolResults })
        if (this.steerQueue.length > 0) continue
        break
      }
      if (aborted) this.steerQueue = []
      await this.emit('agent_end', { messages: [] })
      this.log('agent_end')
      if (aborted) break
      // Pi 1.9.0 asks the boundary after agent_end; a continue starts the run again with
      // its own agent_start, and agent_settled comes once, after the last run.
      const settle = await this.emit('agent_before_settle', { entries: [], continue: false, context: {}, outcome: 'completed' })
      if (signal.aborted) { aborted = true; break }
      const more = settle.find(r => r && r.continue)
      if (!more) break
      for (const e of more.entries ?? []) if (e.type === 'custom_message') this.writeEntry({ role: 'custom', customType: e.customType, content: e.content, display: e.display })
      this.log('continued')
      await this.emit('agent_start', {})
      this.log('agent_start')
    }
    this.streaming = false
    this.controller = null
    await this.emit('agent_settled', { aborted })
    this.log(`settled:${aborted}`)
    return { aborted, answered }
  }
  async callTool(t, parent, index, late = []) {
    const id = parent ? `${parent}/${t.n ?? 1}` : `call-${index}-${t.name}`
    const event = { toolCallId: id, toolName: t.name, input: t.input ?? {} }
    if (parent) event.parentToolCallId = parent
    const verdicts = await this.emit('tool_call', event)
    const blocked = verdicts.find(v => v && v.block)
    const out = []
    if (!blocked && t.nested) for (const n of t.nested) out.push(...await this.callTool(n, id, index, late))
    const finish = async () => {
      let content = [{ type: 'text', text: blocked ? `blocked: ${blocked.reason}` : `ran ${t.name}` }]
      // As in Pi 1.9.0, a refused call's reason is its result at once, with no tool_result.
      if (!blocked) {
        const resultEvent = { toolCallId: id, input: t.input ?? {}, content, isError: false }
        if (parent) resultEvent.parentToolCallId = parent
        const changes = await this.emit('tool_result', resultEvent)
        for (const c of changes) if (c && c.content) content = c.content
      }
      out.push({ id, parent, blocked: blocked ? blocked.reason : null, content })
      this.writeEntry({ role: 'toolResult', toolCallId: id, content })
    }
    if (parent && t.late) {
      late.push(finish)
      return out
    }
    await finish()
    if (!parent) for (const f of late.splice(0)) await f()
    return out
  }
  /** The bodies of the requests the fake endpoint got on `path` so far. */
  asked(path) {
    const log = join(workDir, 'requests.jsonl')
    if (!existsSync(log)) return []
    return readFileSync(log, 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l))
      .filter(r => r.path === path).map(r => r.body)
  }
  /** Have the fake endpoint write `line` to the extension. */
  emitLine(line) {
    return new Promise((resolve, reject) => {
      const data = JSON.stringify({ line })
      const req = request({ socketPath: join(workDir, 'control.sock'), path: '/report', method: 'POST', agent: false,
        headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) } }, res => {
        res.resume(); res.on('end', resolve)
      })
      req.on('error', reject)
      req.end(data)
    })
  }
  async until(pred, ms = 5000) {
    const end = Date.now() + ms
    while (Date.now() < end) { if (await pred()) return true; await sleep(10) }
    return false
  }
  async idle(ms = 10000) {
    await this.until(() => !this.streaming, ms)
    await Promise.allSettled(this.runs)
  }
}

const pi = new FakePi()
const scenario = (await import(pathToFileURL(scenarioPath).href)).default
let result = null
let error = null
try {
  result = await scenario(pi)
} catch (e) {
  error = String(e && e.stack || e)
}
const handlers = [...new Set(pi.handlers.map(h => h.event))].sort()
console.log(JSON.stringify({ result, error, trace: pi.trace, requests: pi.requests,
  status: pi.status, notices: pi.notices, handlers, commands: pi.invocations().map(c => c.name),
  shutdowns: pi.shutdowns, compacts: pi.compacts, results: pi.results, mcp: pi.mcp }))
process.exit(0)
"""

#: The default hello the fake endpoint writes; a plan's `hello` overrides its fields.
HELLO = {"op": "hello", "leg": 6, "harness": "pi", "stop_wait_ms": 2000,
         "listen_wait_ms": 2000, "prompt_wait_ms": 3000, "endpoint_version": "0.0.0",
         "guards": [], "guards_ok": True, "stand_in": [], "after_tool_wait_ms": 300,
         "floors": {}, "after_tool_io": []}


def endpoint_main(work_dir: str) -> int:
    """The fake endpoint: reads `plan.json` in `work_dir`, writes the hello (or the plan's
    `first` line) on stdout, serves `mod.sock` there, records each request in
    `requests.jsonl` and answers it by the plan. `control.sock` takes `/report` bodies
    `{"line": {...}}`, each written to stdout as one line."""
    from moxi_turns import claude_leg as leg

    work = Path(work_dir)
    plan = json.loads((work / "plan.json").read_text())
    log_path = work / "requests.jsonl"
    with open(work / "starts.txt", "a") as fh:
        fh.write(f"{os.getpid()} {' '.join(sys.argv[1:])}\n")
    out = os.fdopen(os.dup(1), "wb", buffering=0)
    lock = threading.Lock()
    seen: dict = {"session_file": None}
    answers = {path: list(v) if isinstance(v, list) else [v]
               for path, v in plan.get("answers", {}).items()}

    def write(line: dict) -> None:
        with lock:
            out.write((json.dumps(line) + "\n").encode())

    def record(path: str, body: dict) -> None:
        if path == leg.PATH_REPORT and body.get("kind") == "session":
            seen["session_file"] = body.get("session_file")
        if path == leg.PATH_CONTEXT and body.get("session_file"):
            seen["session_file"] = body.get("session_file")
        exists = bool(seen["session_file"]) and os.path.exists(seen["session_file"])
        with lock, open(log_path, "a") as fh:
            fh.write(json.dumps({"path": path, "body": body, "file_exists": exists,
                                 "at": time.monotonic()}) + "\n")

    def handle(path: str, body: dict) -> dict:
        record(path, body)
        key = path
        if path == leg.PATH_CONTEXT:
            key = f"{path}#{body.get('event')}"
        for emit in plan.get("emit_on", {}).get(key, []):
            write(emit)
        delay = plan.get("delay_ms", {}).get(key, 0)
        if delay:
            time.sleep(delay / 1000)
        queue_ = answers.get(key)
        if not queue_:
            return {}
        return queue_.pop(0) if len(queue_) > 1 else dict(queue_[0])

    def control(path: str, body: dict) -> dict:
        write(body["line"])
        return {}

    ended = threading.Event()

    def on_term(*_):
        with open(work / "starts.txt", "a") as fh:
            fh.write(f"{os.getpid()} ended\n")
        ended.set()

    signal.signal(signal.SIGTERM, on_term)
    servers = []
    first = plan.get("first")
    if first is None:
        sock = str(work / "mod.sock")
        servers = [leg.LegServer(sock, handle).start(),
                   leg.LegServer(str(work / "control.sock"), control).start()]
        first = {**HELLO, **plan.get("hello", {}), "mod_sock": sock, "pid": os.getpid()}
    write(first)
    ppid = os.getppid()
    while not ended.wait(0.1):
        if os.getppid() != ppid:
            break
    for server in servers:
        server.close()
    return 0


def real_endpoint_main(work_dir: str) -> int:
    """turns' own Pi endpoint (`pi_endpoint.run`), with one prompt row that fires the
    child `plan.json`'s `fire` names, an `until-report` hold with its cap, and, when the
    plan names `refuse_stop`, a stop and turn row (`stop_row`)."""
    from moxi_turns import listeners, pi_endpoint
    from moxi_turns.listeners import Listener, Registry

    work = Path(work_dir)
    if json.loads((work / "plan.json").read_text()).get("no_leg"):
        from moxi_turns import claude_leg

        claude_leg._Server = None
    with open(work / "starts.txt", "a") as fh:
        fh.write(f"{os.getpid()} {' '.join(sys.argv[1:])}\n")
    os.environ["FAKE_PI_WORK"] = str(work)
    rows = [Listener("rec", frozenset({"prompt"}), "fake_pi:fire_row")]
    if json.loads((work / "plan.json").read_text()).get("refuse_stop"):
        rows.append(Listener("stops", frozenset({"stop", "turn"}), "fake_pi:stop_row"))
    registry = Registry(tuple(rows))
    listeners.load = lambda *a, **kw: registry
    return pi_endpoint.run(headless="--headless" in sys.argv)


def fire_row(event):
    """The real endpoint's prompt row: fires the plan's child with an `until-report` hold
    on the first prompt, and nothing after."""
    from moxi_turns.results import Fired

    work = Path(os.environ["FAKE_PI_WORK"])
    plan = json.loads((work / "plan.json").read_text())
    marker = work / "fired"
    if marker.exists() or "fire" not in plan:
        return None
    marker.write_text("1")
    fire = plan["fire"]
    return [Fired(fire["invocation"], fire["child"], "until-report",
                  wait_s=fire["wait_s"])]


def stop_row(event):
    """The real endpoint's stop and turn row: records each `stop` and each `turn` end
    (with its outcome) in `listened.jsonl`, and refuses every stop with the plan's
    `refuse_stop`. turns holds a Stop on a listener's answer only on its first try, so the
    second (`stop_hook_active`) lets the turn end."""
    work = Path(os.environ["FAKE_PI_WORK"])
    plan = json.loads((work / "plan.json").read_text())
    with open(work / "listened.jsonl", "a") as fh:
        fh.write(json.dumps({"event": event.event, "turn_id": event.turn_id,
                             "outcome": event.outcome}) + "\n")
    return plan["refuse_stop"] if event.event == "stop" else None


def endpoint_script(work: Path, *, real: bool = False) -> Path:
    """An executable script in `work` that runs the fake endpoint (or turns' own Pi
    endpoint, with `real`) on `work`, run by this interpreter."""
    script = work / ("real-endpoint" if real else "fake-endpoint")
    main = "real_endpoint_main" if real else "endpoint_main"
    script.write_text(f"#!{sys.executable}\n"
                      "import sys\n"
                      f"sys.path.insert(0, {str(TESTS_DIR)!r})\n"
                      "import fake_pi\n"
                      f"raise SystemExit(fake_pi.{main}({str(work)!r}))\n")
    script.chmod(0o755)
    return script


class Run:
    """One run of the stub: the driver's output and the endpoint's record."""

    def __init__(self, out: dict, work: Path):
        self.out = out
        self.work = work

    def __getitem__(self, key):
        return self.out[key]

    @property
    def requests(self) -> list[dict]:
        path = self.work / "requests.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line]

    def asked(self, path: str) -> list[dict]:
        return [r["body"] for r in self.requests if r["path"] == path]

    def reports(self, kind: str | None = None) -> list[dict]:
        return [b for b in self.asked("/report") if kind is None or b["kind"] == kind]

    @property
    def listened(self) -> list[dict]:
        """What `stop_row` recorded: each stop and turn end the real endpoint told it."""
        path = self.work / "listened.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line]

    @property
    def starts(self) -> list[str]:
        path = self.work / "starts.txt"
        return path.read_text().splitlines() if path.exists() else []


def run(work: Path, extension: Path, scenario: str, *, plan: dict | None = None,
        env: dict | None = None, copies: int = 1, endpoint: str = "fake",
        settings: dict | None = None, timeout_s: float = 60) -> Run:
    """Place a copy of `extension` in `work`, write `plan` for the endpoint and run
    `scenario` (a module body whose default export takes the stub) under Node. `endpoint`
    is `fake` (the fake endpoint by `MOXI_TURNS_ENDPOINT`), `real` (turns' own Pi
    endpoint), `settings` or `real-settings` (the fake one or turns' own, named only in
    the settings file, as this interpreter and the script, which every system can
    spawn), or `none` (no endpoint command at all)."""
    argv, why = node_argv()
    assert argv is not None, why
    work.mkdir(parents=True, exist_ok=True)
    ext_dir = work / "ext"
    ext_dir.mkdir(exist_ok=True)
    target = ext_dir / extension.name
    target.write_text(extension.read_text("utf-8"), "utf-8")
    (work / "plan.json").write_text(json.dumps(plan or {}))
    scenario_path = work / "scenario.mjs"
    scenario_path.write_text(scenario)
    driver = work / "driver.mjs"
    driver.write_text(DRIVER)
    run_env = {k: v for k, v in os.environ.items()
               if k not in ("MOXI_TURNS_ENDPOINT", "MOXI_TURNS_GUARDS_SEEN",
                            "MOXI_TURNS_PI_COMPACTION", "MOXI_TURNS_PI_MCP")}
    from moxi_turns import pi_endpoint

    if endpoint == "fake":
        run_env["MOXI_TURNS_ENDPOINT"] = str(endpoint_script(work))
    elif endpoint == "real":
        run_env["MOXI_TURNS_ENDPOINT"] = str(endpoint_script(work, real=True))
    elif endpoint in ("settings", "real-settings"):
        script = endpoint_script(work, real=endpoint == "real-settings")
        settings = {"endpoint": [sys.executable, str(script)], **(settings or {})}
    if settings is not None:
        (ext_dir / pi_endpoint.SETTINGS_FILE).write_text(json.dumps(settings))
    run_env.update(env or {})
    done = subprocess.run([*argv, str(driver), str(target), str(scenario_path), str(work),
                           str(copies)], capture_output=True, encoding="utf-8",
                          timeout=timeout_s, env=run_env, cwd=work)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.strip().splitlines()
    assert lines, done.stderr
    out = json.loads(lines[-1])
    assert out["error"] is None, out["error"] + "\n" + done.stderr
    out["stderr"] = done.stderr
    _wait_ended(work)
    return Run(out, work)


def _wait_ended(work: Path, timeout_s: float = 10.0) -> None:
    """Wait until every endpoint the run started has gone, so none outlives the test."""
    path = work / "starts.txt"
    if not path.exists():
        return
    pids = [int(line.split()[0]) for line in path.read_text().splitlines()
            if line and not line.endswith(" ended")]
    deadline = time.monotonic() + timeout_s
    for pid in pids:
        while time.monotonic() < deadline:
            if not _alive(pid):
                break
            time.sleep(0.05)
        else:
            try:
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
            except OSError:
                pass


def _alive(pid: int) -> bool:
    """Whether `pid` runs: a zombie, waiting for a reaper this run does not own, does not."""
    from moxi import proc

    found = proc.identity(pid)
    return found is not None and proc.alive(found)


def control(work: Path) -> str:
    """The fake endpoint's control socket, for a scenario that writes it a line."""
    return str(work / "control.sock")

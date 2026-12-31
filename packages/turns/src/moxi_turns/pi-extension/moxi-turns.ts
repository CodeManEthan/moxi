// moxi-turns for Pi: turns' Pi extension, a runner on the Claude runner's leg.
//
// Pi loads this file as an extension (its default export takes Pi's extension API). It
// spawns the session's endpoint, `moxi-turns-endpoint --harness pi`, reads the endpoint's
// lines on its stdout and posts to its `mod.sock`: the same line ops, routes, reports and
// leg version as Claude's runner (moxi_turns/claude_leg.py states the leg in full, and
// what Pi's runner does differently). It refuses an endpoint whose `hello` names another
// leg, or another harness, and says so once, loudly.
//
// The endpoint command: `MOXI_TURNS_ENDPOINT` in Pi's environment when it is an absolute
// path; set but not absolute is no endpoint, and nothing else is read for the command.
// Else the `endpoint` argv of SETTINGS_FILE beside this file, which turns' setup writes:
// `{"endpoint": [argv...], "guards_seen": path, "hook_results": dir}`. With neither, Pi
// runs on with one notice and the guards' stand-in (below), as it does when the
// endpoint's first line is `failed`, which says why it could not start (on Windows, that
// Node can't open `mod.sock`). The extension adds
// `--harness pi`, and `--headless` when Pi runs in its print or JSON mode, which nobody
// attends; an RPC session is driven by a program that a person may be watching, so it is
// not headless.
//
// One endpoint per process. Pi loads its extensions again when it replaces a session
// (`/new`, `/resume`, `/fork`) and on `/reload`. The endpoint lives in a process-wide
// holder (a key on globalThis) with everything the extension knows of it: its lines, the
// report queue and its `seq`, the guard table, the open submit window and the run's
// steers. A new instance takes it over at its `session_start`; an instance that finds the
// holder owned by one that has not shut down is a second copy of this file in one process
// (loaded with `-e` and from Pi's global folder at once) and does nothing. Only
// `session_shutdown` with reason `quit` ends the endpoint; the endpoint also ends itself
// when Pi's process does.
//
// The second copy registers nothing either. Pi names a command two extensions register
// by occurrence (`moxi-turns-clear:1`, `:2`) and finds it only by that name, so two
// copies would leave no `/moxi-turns-clear` to run, and Pi refuses an MCP server whose
// name another extension registered. The first copy a load runs registers the command
// and the launch's MCP servers (the holder keeps which copy); the owner's
// `session_shutdown` lets the next load's first copy register them again, and a copy
// that takes the holder over with nothing of its load registered registers them then.
//
// A launch's MCP servers. MOXI_TURNS_PI_MCP, which turns' launch additions set, names
// them as compact JSON, `{"<name>": {"url": "<url>", "token_env": "<VAR>" or null}}`.
// Each is registered with `pi.registerMcpServer` as a `direct` server, its tools declared
// to the model like Pi's own (Pi's default would reach them only from codemode scripts),
// with the header `Authorization: Bearer ${VAR}` when it names a variable: Pi expands the
// reference itself, and this extension never reads the token's value. A server whose
// variable is not in Pi's environment, whose entry is malformed, or whose registration
// Pi refuses is left out with one notice, as is every server of a value that is not a
// JSON object. Pi forgets registrations when it loads its extensions again, so each load
// registers them. Nothing is written to Pi's `mcp.json`.
//
// Pi's events and what each asks or reports:
//   session_start      startup, resume, new, fork: the `ready` of source start, resume,
//                      clear, start. Spawns the endpoint once per process, reports
//                      `session` (the id and `session_file`), and asks `/ask/context`
//                      `ready` with `session_file`; the answer goes in as one custom
//                      message, stored in the session without a turn, so the next request
//                      carries it. Reason reload takes the endpoint over and reports none.
//   input              records the source of the prompt that follows; the extension's own
//                      submit is the first input of source `extension` with its text.
//   before_agent_start `/ask/context` `prompt` with the text, its origin (the input's
//                      source as Pi gives it, which the endpoint maps), `opens`, the
//                      open window's `delivery` when this run is the one its submit
//                      started, and `api` (the model's request API). The answer comes at
//                      once and goes back as the run's custom message.
//   message_start      of that message, when its details name a hold: the prompt's hold.
//   message_end        of a steer: `append.done`. Of an assistant message: its text is
//                      the run's answer so far.
//   agent_start        `turn.start`, with a new turn id, tied to the open submit window
//                      (`delivery`) when the window's input came; else the person's turn.
//                      `prompted`: a before_agent_start asked the `prompt` since the
//                      last agent_start.
//                      An agent_start while a turn is open (no agent_settled yet) is Pi
//                      running again inside the same prompt and continues that turn.
//   tool_call          the guards (below).
//   tool_result        after-tool, for a call the model made (no parentToolCallId), by
//                      the floors rule of the leg; its answer and the guards' lines are
//                      appended to the result's content. While hidden wake items wait the
//                      map names `WAKE_FLOOR_ROW` at 0, so the trip is made then. A nested
//                      result asks nothing,
//                      and its lines also go to the root call's result (below).
//   agent_before_settle `/ask/stop`. A reason returns one more entry with it and
//                      `continue: true`; Pi raises the boundary again after the run it
//                      continues, so a refused stop is asked again, in the same turn and
//                      with `stop_hook_active` true. None lets it settle.
//   agent_settled      `turn.complete` with the answer. An aborted run first reports
//                      `append.held` for each of its steers whose message_end never came.
//   turn_end           `/report/usage`: the request's usage and the context's reading.
//   session_compact    `ready` of source `compact`, after a compaction Pi completed.
//   session_before_compact  with MOXI_TURNS_PI_COMPACTION=off in the environment, cancels
//                      a `threshold` or `overflow` compaction and lets a `manual` one run;
//                      unset (or any other value), it cancels nothing.
//   session_shutdown   quit ends the endpoint; reload, new, resume and fork leave it.
//
// Deliveries. A `submit` line is `pi.sendUserMessage(text)` while Pi is idle; with Pi
// streaming it closes `drop` `busy-turn`, and with `refuse_draft` and text in the editor
// `drop` `draft`. A held steer's submit (`steer: true`) first looks for the steer among
// the session's entries (its delivery in a message's details): one there is in the
// session, so a request carried it or the next one will, and the submit closes `carried`
// with nothing sent. An `append` line is `pi.sendMessage` with `deliverAs: "steer"` and
// `triggerTurn: true`: Pi puts it before the running turn's next model request, or starts
// a run with it when idle. It is `append.done` at its message_end; a send that throws is
// `append.failed`. A steer is held only when its run is aborted: Pi drains queued steers
// before a run settles, while an abort settles with them unsent (and an abort in Pi's TUI
// clears its queue).
//
// The prompt's hold. A `prompt` answer that names a hold (`{id, children, cap_s}`) goes
// back as the run's custom message with the hold's id in its details. Pi writes the
// prompt's user message to the session's file after that message's own message_end
// handlers, so the next message's message_start is the first point after the write and
// before the run's first model request. There the extension checks the session's file,
// shows a status ("waiting for NAME, up to N s", labels only, cleared at the end; print
// mode shows none), and asks `/ask/hold`, bounded by the session's prompt bound plus a
// margin. The answer's lines go in as one steer, which the run's first request carries.
// While the hold is open the endpoint's `append` lines are kept back and sent after the
// report's steer, so in Pi's default one-at-a-time steering mode the report is the first
// steer taken. An abort during the hold (Esc, or an abort from code) stops the wait at
// once and posts `/report/hold-release` `aborted`, with no steer. A run with no file at
// that point (one Pi started from a custom message, with no user message to write) posts
// `/report/hold-release` `no-file` at once.
//
// Commands. `compact` runs `ctx.compact()`; `exit` reports its `command.done`, then runs
// `ctx.shutdown()`; `clear` runs this extension's own command, /moxi-turns-clear, sent as
// a user message, whose handler calls `ctx.newSession()` (only a command's context can
// replace the session). Pi has no background shells: a `stop_shells` command reports
// `shells: {stopped: [], left: [], complete: true}`. A `live` line is answered with the
// editor as the prompt box; Pi lists no subagents.
//
// Append, never edit: every text this extension puts into a session is appended at the
// end of the conversation (a custom message, an addition to a tool result, a settle
// entry, a steer). It never returns a system prompt and registers no context handler.
//
// The guards. Every tool call, a nested one included (a codemode script's), is matched as
// the model's against the endpoint's table (the hello's, then each `guards` line's), by
// the Claude runner's rule: a pattern matches the whole tool name (`*` any run), `who`
// takes the main loop, and every `match` regex finds its input field (`*`: any string at
// any depth). A covering data-only entry refuses with its deny; covering judge entries
// are asked on `/ask/guard` within their largest deadline plus a margin, and a deny
// answer refuses (`{block: true, reason}`); the allow lines go after the tool's result.
// A trip that fails breaks its entries as the Claude runner's do, but first, when the
// endpoint did not answer in time or there is none, a call the removal guard covers by
// the record of the last table is refused with the removal stand-in's reason. Before a
// table made from a config that reads, and while a line's `stand_in` names `removal`,
// such a call is refused the same way with no trip. The record is the guards-seen file
// that MOXI_TURNS_GUARDS_SEEN names, else `guards_seen` in SETTINGS_FILE; with none to
// read, the removal guard counts as on. REMOVAL_MATCH, SHELL_TOOLS and REMOVAL_DENY are
// copies of the Python ones, which a test holds equal.
// A call refused here by a covering data-only entry, by an entry broken with `on_error`
// deny, or by the removal stand-in a good table's line names, while a `turns.run-limit`
// judge entry covers it too (the table holds one only in a session stamped with a run
// limit) is one more `/ask/guard` naming that entry alone, with `refused` its reason:
// the endpoint counts it among the turn's refused calls and answers `deny`, the run
// limit's words to finish at their bound, else the reason. A trip that fails leaves the
// call refused with its own reason.
//
// Lines on a nested result. A codemode script's calls raise `tool_call` and `tool_result`
// with `parentToolCallId`; a nested result reaches only the script. So every line the
// guards add to a nested result (a judge's allow lines, the run limit's warning among
// them, and a broken guard's notice) is also kept under the root of its parent chain, the
// call the model made, while that call is open, at any depth, and appended to the root's
// own result after its after-tool answer, each line once. A nested result that comes
// after its root's result (Pi cancels calls still running when a script ends) gets no
// lines, and what was kept for its chain is freed with the root's result (or, for a
// call with no result, when the run settles). A refused
// nested call's reason goes to the script as that call's error, as Pi makes it; the
// model sees it only as the script lets it fail or prints it.
//
// Bounds: a report waits at most 1 s; a ready's context ask listen_wait_ms + 1 s; a
// prompt's prompt_wait_ms + 1 s; the Stop ask stop_wait_ms + 1 s; a hold's ask the prompt
// bound + 1 s; each ask waits at most 2 s for the hello. Reports go through one ordered
// queue, each sent once the one before it landed (5 tries, 100 ms apart, the same `seq`),
// so the endpoint applies them in order. No handler throws: a fault is logged, a guard's
// is refused as "turns could not check this call" when a covering entry declared
// `on_error` deny, and Pi goes on.
//
// It runs under Pi's own TypeScript loader and under Node's type stripping: erasable
// TypeScript only, Pi's types imported as types, and only node: built-ins at run time.

import type { ExtensionAPI, ExtensionContext } from '@earendil-works/pi-coding-agent'
import type { ChildProcess } from 'node:child_process'
import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { request } from 'node:http'
import { dirname, isAbsolute, join } from 'node:path'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'

/** The leg this extension speaks; it refuses an endpoint whose hello names another. */
const LEG = 6
/** This extension's version, sent on the `session` report. */
const MOD_VERSION = '0.1.0'
/** The file beside this one that names the endpoint command and the record's path. */
const SETTINGS_FILE = 'moxi-turns-pi.json'
const ENDPOINT_ENV = 'MOXI_TURNS_ENDPOINT'
const GUARDS_SEEN_ENV = 'MOXI_TURNS_GUARDS_SEEN'
const COMPACTION_ENV = 'MOXI_TURNS_PI_COMPACTION'
/** The launch's MCP servers, a copy of the Python `additions.PI_MCP_ENV`. */
const PI_MCP_ENV = 'MOXI_TURNS_PI_MCP'
/** How a launch's servers reach the model: declared like Pi's own tools. */
const MCP_EXPOSURE = 'direct'
/** A variable name Pi expands in `${NAME}`, as Pi's own rule reads it. */
const VARIABLE_NAME = /^[A-Za-z_][A-Za-z0-9_]*$/
/** The harness name the endpoint's hello must carry, and the flag that asks for it. */
const HARNESS = 'pi'
const HEADLESS = '--headless'
/** Every custom message, steer and status of this extension carries this type or key. */
const CUSTOM_TYPE = 'moxi-turns'
/** The extension's own command that replaces the session for a `clear`. */
const CLEAR_COMMAND = 'moxi-turns-clear'
/** The process-wide holder of the endpoint. */
const HOLDER = Symbol.for('moxi.turns.pi')
/** The margin each ask's own bound adds to the endpoint's, in milliseconds. */
const MARGIN_MS = 1000
const REPORT_WAIT_MS = 1000
const HELLO_WAIT_MS = 2000
/** The bounds used before a hello names the endpoint's own, in milliseconds. */
const LISTEN_WAIT_MS = 2000
const STOP_WAIT_MS = 2000
const AFTER_TOOL_WAIT_MS = 300
const GUARD_DEADLINE_MS = 500
const SEND_TRIES = 5
const SEND_RETRY_MS = 100
const QUEUE_MAX = 1000
const LIVE_WAIT_MS = 500
/** The endpoint's largest request body, less a margin for the rest of an after-tool ask. */
const MAX_BODY_BYTES = 4 * 1024 * 1024
const IO_MARGIN_BYTES = 256
/** How many of the endpoint's last stderr lines a notice of its end quotes. */
const STDERR_KEPT = 5
const CANNOT_CHECK = 'turns could not check this call'
/** What still holds when no endpoint runs: the end of the notice that says so. */
const WITHOUT_TURNS = 'Pi runs without turns, and the removal guard refuses by its stand-in'
/** The removal guard's cover rule on `command`, a copy of the Python `REMOVAL_MATCH`. A
 *  Python test holds the two equal. */
const REMOVAL_MATCH = String.raw`\b(r[\\'"]*m([\\'"]*d[\\'"]*i[\\'"]*r)?)(?![A-Za-z_])`
const REMOVAL_RE = new RegExp(REMOVAL_MATCH, 'i')
/** Pi's shell tools, whose `command` the removal stand-in reads. */
const SHELL_TOOLS = ["bash", "powershell"]
/** The removal stand-in's refusal, a copy of the Python `guards.seen.STAND_IN_REASONS`. */
const REMOVAL_DENY = "turns' guard table, or its removal guard, didn't load, so the removal guard can't check this command; nothing ran. Remove files with literal paths once guards load, or ask the person."

type Json = Record<string, unknown>

type Guard = {
  id: string
  calls: RegExp[]
  who: 'any' | 'main' | 'agents'
  match: [string, RegExp][]
  judge: boolean
  deny: string
  wantsPrompts: boolean
  onError: 'allow' | 'deny'
  deadlineMs: number
  step: 'call' | 'ask'
  bad: string | null
  /** A break of this entry goes to the log only, never to a line the model reads. */
  logOnly: boolean
}

type Decision = { deny: Guard | null; ask: Guard[]; broken: Guard[]; covering: Guard[] }

type Hello = {
  sock: string
  listenWaitMs: number
  promptWaitMs: number
  stopWaitMs: number
  afterToolWaitMs: number
  afterToolIo: Set<string>
}

type Window = { delivery: string; text: string; matched: boolean }

type Hold = { id: string; children: string[]; capS: number }

type Queued = { kind: string; fields: Json; done: () => void }

/** One instance of this file: the owner of the holder, or a second copy doing nothing. */
type Instance = {
  pi: ExtensionAPI
  ctx: ExtensionContext | null
  onLine: (line: Json) => void
}

/** Everything the extension knows of the process's endpoint, kept across instances. */
type State = {
  owner: Instance | null
  released: boolean
  /** The instance whose load registered the clear command and the launch's MCP servers,
   *  until its session ends. */
  command: Instance | null
  /** Notices said before an instance had a context to show them in. */
  notices: string[]
  spawned: boolean
  child: ChildProcess | null
  hello: Hello | null
  ended: boolean
  quitting: boolean
  waiters: (() => void)[]
  early: Json[]
  stderr: string[]
  said: Set<string>
  seq: number
  queue: Queued[]
  pumping: boolean
  table: Guard[]
  tableSeen: boolean
  guardsOk: boolean
  standInRemoval: boolean
  record: { removal: boolean } | null | undefined
  floors: Record<string, number>
  contextTokens: number | null
  sessionId: string | null
  sessionFile: string | null
  window: Window | null
  steers: Map<string, boolean>
  holds: Map<string, Hold>
  holdOpen: boolean
  kept: { delivery: string; text: string }[]
  turnId: string | null
  turns: number
  answer: string | null
  input: { source: string; text: string } | null
  /** A `before_agent_start` asked the `prompt` since the last `agent_start`. */
  prompted: boolean
  stopRefused: boolean
  compactions: number
  guardLines: Map<string, string[]>
  blocked: Set<string>
  toolNames: Map<string, string>
  /** Each open call the model made, with the lines kept from its nested results. */
  roots: Map<string, string[]>
  /** Each open nested call, with the root of its parent chain. */
  chains: Map<string, string>
}

const HERE = dirname(fileURLToPath(import.meta.url))

function newState(): State {
  return {
    owner: null, released: false, command: null, notices: [], spawned: false, child: null, hello: null, ended: false,
    quitting: false, waiters: [], early: [], stderr: [], said: new Set(), seq: 0, queue: [],
    pumping: false, table: [], tableSeen: false, guardsOk: true, standInRemoval: false,
    record: undefined, floors: {}, contextTokens: null, sessionId: null, sessionFile: null,
    window: null, steers: new Map(), holds: new Map(), holdOpen: false, kept: [],
    turnId: null, turns: 0, answer: null, input: null, prompted: false, stopRefused: false, compactions: 0,
    guardLines: new Map(), blocked: new Set(), toolNames: new Map(), roots: new Map(), chains: new Map(),
  }
}

/** The process's holder: one state for every instance of this file. */
function holder(): State {
  const g = globalThis as unknown as Record<symbol, State | undefined>
  let s = g[HOLDER]
  if (s === undefined) {
    s = newState()
    g[HOLDER] = s
  }
  return s
}

const S = holder()

// -- small helpers ----------------------------------------------------------------------

const str = (v: unknown): string | undefined => (typeof v === 'string' ? v : undefined)
const num = (v: unknown, dflt: number): number => (typeof v === 'number' && Number.isFinite(v) ? v : dflt)
const after = (ms: number): Promise<undefined> => new Promise(resolve => setTimeout(() => resolve(undefined), ms))
const escapeRe = (s: string): string => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

function log(text: string): void {
  try {
    process.stderr.write(`moxi-turns: ${text}\n`)
  } catch {}
}

/** Say `text` once per process, loudly: a notice in Pi's UI when there is one, and the log. */
function say(ctx: ExtensionContext | null, text: string): void {
  if (S.said.has(text)) return
  S.said.add(text)
  log(text)
  try {
    if (ctx?.hasUI) ctx.ui.notify(`moxi-turns: ${text}`, 'error')
  } catch {}
}

function readJson(path: unknown): unknown {
  if (typeof path !== 'string' || path === '') return null
  try {
    return JSON.parse(readFileSync(path, 'utf8'))
  } catch {
    return null
  }
}

function settings(): Json {
  const doc = readJson(join(HERE, SETTINGS_FILE))
  return doc !== null && typeof doc === 'object' && !Array.isArray(doc) ? (doc as Json) : {}
}

/** The endpoint's argv, or a reason there is none. */
function endpointArgv(env: Record<string, string | undefined>, doc: Json): string[] | string {
  const named = env[ENDPOINT_ENV]
  if (named !== undefined) {
    if (!isAbsolute(named)) return `${ENDPOINT_ENV} is ${JSON.stringify(named)}, not an absolute command`
    return [named]
  }
  const argv = doc.endpoint
  if (!Array.isArray(argv) || argv.length === 0 || !argv.every(a => typeof a === 'string') || !isAbsolute(argv[0] as string))
    return `neither ${ENDPOINT_ENV} nor ${SETTINGS_FILE} beside the extension names an absolute endpoint command`
  return argv as string[]
}

/** The turns ready source of a Pi `session_start` reason, or null for a reload. */
function readySource(reason: unknown): string | null {
  if (reason === 'resume') return 'resume'
  if (reason === 'new') return 'clear'
  if (reason === 'reload') return null
  return 'start'
}

/** A message's text: a string content, or its text blocks joined. */
function textOf(content: unknown): string {
  if (typeof content === 'string') return content
  if (!Array.isArray(content)) return ''
  return content
    .filter((b): b is Json => b !== null && typeof b === 'object' && (b as Json).type === 'text')
    .map(b => String(b.text ?? ''))
    .join('')
}

// -- a launch's MCP servers -------------------------------------------------------------

const leftOut = (name: string, why: string): string => `the MCP server ${JSON.stringify(name)} is left out: ${why}`

/** The servers MOXI_TURNS_PI_MCP names in `env`, each with the config Pi's registration
 *  takes, and a notice for each server left out. Only whether a token's variable is in
 *  `env` is read, never its value. */
function launchServers(env: Record<string, string | undefined>): { servers: [string, Json][]; left: string[] } {
  const raw = env[PI_MCP_ENV]
  const out: { servers: [string, Json][]; left: string[] } = { servers: [], left: [] }
  if (raw === undefined || raw === '') return out
  let doc: unknown = null
  try {
    doc = JSON.parse(raw)
  } catch {}
  if (doc === null || typeof doc !== 'object' || Array.isArray(doc)) {
    out.left.push(`${PI_MCP_ENV} is not a JSON object of servers, so no server it names is registered`)
    return out
  }
  for (const [name, entry] of Object.entries(doc as Json)) {
    const spec = entry !== null && typeof entry === 'object' && !Array.isArray(entry) ? (entry as Json) : null
    const url = str(spec?.url)
    const token = spec?.token_env ?? null
    if (spec === null || url === undefined || url === '' || (token !== null && (typeof token !== 'string' || !VARIABLE_NAME.test(token)))) {
      out.left.push(leftOut(name, `its entry in ${PI_MCP_ENV} is not {"url": "<url>", "token_env": "<VAR>" or null}`))
      continue
    }
    const config: Json = { url, exposure: MCP_EXPOSURE }
    if (typeof token === 'string') {
      if (!(token in env)) {
        out.left.push(leftOut(name, `its token's variable ${token} is not in Pi's environment`))
        continue
      }
      config.headers = { Authorization: `Bearer \${${token}}` }
    }
    out.servers.push([name, config])
  }
  return out
}

// -- the leg: requests on mod.sock ------------------------------------------------------

/** One POST on `mod.sock`, bounded by `timeoutMs` and cut short by `signal`. Resolves with
 *  the answer, or rejects. */
function post(sock: string, path: string, body: unknown, timeoutMs: number, signal?: AbortSignal): Promise<Json> {
  return new Promise((resolve, reject) => {
    let data: Buffer
    try {
      data = Buffer.from(JSON.stringify(body), 'utf8')
    } catch (err) {
      reject(err)
      return
    }
    const req = request({
      socketPath: sock, path, method: 'POST', agent: false,
      headers: { 'Content-Type': 'application/json', 'Content-Length': data.length },
    }, res => {
      const chunks: Buffer[] = []
      res.on('data', (c: Buffer) => chunks.push(c))
      res.on('error', reject)
      res.on('end', () => {
        let answer: Json
        try {
          answer = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}') as Json
        } catch (err) {
          reject(err)
          return
        }
        if (res.statusCode !== 200) reject(new Error(`${res.statusCode}: ${String(answer.error ?? '')}`))
        else resolve(answer)
      })
    })
    const timer = setTimeout(() => req.destroy(new Error(`no answer within ${timeoutMs} ms`)), timeoutMs)
    const onAbort = (): void => {
      req.destroy(new Error('aborted'))
    }
    req.on('error', reject)
    req.on('close', () => {
      clearTimeout(timer)
      signal?.removeEventListener('abort', onAbort)
    })
    if (signal !== undefined) {
      if (signal.aborted) onAbort()
      else signal.addEventListener('abort', onAbort, { once: true })
    }
    req.end(data)
  })
}

/** Wait for the hello, at most HELLO_WAIT_MS; true once it came and the endpoint lives. */
async function helloReady(): Promise<boolean> {
  if (S.hello !== null || S.ended || !S.spawned) return S.hello !== null && !S.ended
  await Promise.race([new Promise<void>(resolve => S.waiters.push(resolve)), after(HELLO_WAIT_MS)])
  return S.hello !== null && !S.ended
}

/** One ask on `mod.sock`, or undefined when there is no endpoint or no answer in time. */
async function ask(path: string, body: Json, boundMs: number, signal?: AbortSignal): Promise<Json | undefined> {
  if (!(await helloReady()) || S.hello === null) return undefined
  try {
    return await post(S.hello.sock, path, body, boundMs, signal)
  } catch (err) {
    log(`${path}: ${String(err)}`)
    return undefined
  }
}

/** Post outside the report queue and do not wait for the answer. */
function postAside(path: string, body: Json): void {
  if (S.hello === null || S.ended) return
  post(S.hello.sock, path, body, REPORT_WAIT_MS + MARGIN_MS).catch(err => log(`${path}: ${String(err)}`))
}

/** Queue one report; resolves once it was sent or dropped, or after REPORT_WAIT_MS. */
function report(kind: string, fields: Json): Promise<void> {
  if (S.ended) return Promise.resolve()
  if (S.queue.length >= QUEUE_MAX) {
    log(`the report queue is full; ${kind} is dropped`)
    return Promise.resolve()
  }
  const sent = new Promise<void>(resolve => S.queue.push({ kind, fields, done: resolve }))
  void pump()
  return Promise.race([sent, after(REPORT_WAIT_MS)])
}

async function pump(): Promise<void> {
  if (S.pumping) return
  S.pumping = true
  try {
    while (S.queue.length > 0 && S.hello !== null && !S.ended) {
      const q = S.queue[0] as Queued
      S.seq += 1
      const body = { seq: S.seq, kind: q.kind, ...q.fields }
      let sent = false
      for (let i = 0; i < SEND_TRIES && !sent && !S.ended; i += 1) {
        try {
          await post(S.hello.sock, '/report', body, REPORT_WAIT_MS + MARGIN_MS)
          sent = true
        } catch (err) {
          if (i + 1 < SEND_TRIES) await after(SEND_RETRY_MS)
          else log(`report ${q.kind} (seq ${S.seq}) is dropped: ${String(err)}`)
        }
      }
      S.queue.shift()
      q.done()
    }
  } finally {
    S.pumping = false
  }
  if (S.ended) dropQueue()
}

function dropQueue(): void {
  const q = S.queue
  S.queue = []
  for (const r of q) r.done()
}

// -- the endpoint -----------------------------------------------------------------------

function wake(): void {
  const w = S.waiters
  S.waiters = []
  for (const f of w) f()
}

/** The endpoint is gone: drop what waits on it. Said loudly unless Pi asked for the end. */
function endpointEnded(why: string): void {
  if (S.ended) return
  S.ended = true
  const tail = S.stderr.length > 0 ? ` (${S.stderr.join(' | ')})` : ''
  if (S.quitting) log(`the endpoint ended: ${why}`)
  else say(S.owner?.ctx ?? null, `turns' endpoint ended: ${why}${tail}; turns no longer reaches this session`)
  S.window = null
  dropQueue()
  wake()
}

/** Spawn the endpoint once per process. Never throws. */
function spawnEndpoint(ctx: ExtensionContext): void {
  if (S.spawned) return
  S.spawned = true
  const argv = endpointArgv(process.env, settings())
  if (typeof argv === 'string') {
    S.ended = true
    say(ctx, `no endpoint: ${argv}; ${WITHOUT_TURNS}`)
    wake()
    return
  }
  const headless = ctx.mode === 'print' || ctx.mode === 'json'
  // The endpoint compares the extension file Pi loaded, named as its own argument.
  const args = [...argv.slice(1), '--harness', HARNESS, '--plugin-file',
    fileURLToPath(import.meta.url), ...(headless ? [HEADLESS] : [])]
  let child: ChildProcess
  try {
    child = spawn(argv[0] as string, args, { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true })
  } catch (err) {
    endpointEnded(`could not run ${argv[0]}: ${String(err)}`)
    return
  }
  S.child = child
  child.on('error', err => endpointEnded(`could not run ${argv[0]}: ${String(err)}`))
  child.on('exit', (code, signal) => endpointEnded(`it exited (${code ?? signal})`))
  if (child.stdout !== null) {
    createInterface({ input: child.stdout }).on('line', text => {
      if (text.trim() === '') return
      let line: unknown
      try {
        line = JSON.parse(text)
      } catch {
        log(`a line from the endpoint is not JSON: ${text.slice(0, 200)}`)
        return
      }
      if (line !== null && typeof line === 'object' && !Array.isArray(line)) takeLine(line as Json)
    })
  }
  child.stderr?.on('data', (chunk: Buffer) => {
    for (const l of chunk.toString('utf8').split('\n')) {
      if (l.trim() === '') continue
      S.stderr.push(l.trim())
      if (S.stderr.length > STDERR_KEPT) S.stderr.shift()
    }
  })
  child.unref()
  ;(child.stdout as unknown as { unref?: () => void } | null)?.unref?.()
  ;(child.stderr as unknown as { unref?: () => void } | null)?.unref?.()
}

/** End the endpoint: Pi quits. */
function endEndpoint(): void {
  S.quitting = true
  try {
    S.child?.kill('SIGTERM')
  } catch {}
  endpointEnded('Pi quit')
}

/** One line from the endpoint: the first is its hello (or `failed`); the rest go to the
 *  instance that owns the holder, or wait for one. */
function takeLine(line: Json): void {
  if (S.hello === null) {
    firstLine(line)
    return
  }
  const owner = S.owner
  if (owner === null || S.released) {
    S.early.push(line)
    return
  }
  owner.onLine(line)
}

function firstLine(line: Json): void {
  const ctx = S.owner?.ctx ?? null
  if (line.op === 'failed') {
    say(ctx, `turns' endpoint could not start: ${String(line.error ?? 'no reason given')}; ${WITHOUT_TURNS}`)
    endEndpointQuietly()
    return
  }
  if (line.op !== 'hello') {
    say(ctx, `turns' endpoint's first line is not its hello (${String(line.op)}); turns no longer reaches this session`)
    endEndpointQuietly()
    return
  }
  if (line.leg !== LEG || line.harness !== HARNESS) {
    say(ctx, `turns' endpoint speaks leg ${String(line.leg)} for harness ${String(line.harness)}; this extension speaks leg ${LEG} for ${HARNESS}, so it sends the endpoint nothing. Install turns and its Pi extension from one release`)
    endEndpointQuietly()
    return
  }
  const sock = str(line.mod_sock)
  if (sock === undefined || sock === '') {
    say(ctx, "turns' endpoint's hello names no mod_sock; turns no longer reaches this session")
    endEndpointQuietly()
    return
  }
  S.hello = {
    sock,
    listenWaitMs: num(line.listen_wait_ms, LISTEN_WAIT_MS),
    promptWaitMs: num(line.prompt_wait_ms, num(line.listen_wait_ms, LISTEN_WAIT_MS)),
    stopWaitMs: num(line.stop_wait_ms, STOP_WAIT_MS),
    afterToolWaitMs: num(line.after_tool_wait_ms, AFTER_TOOL_WAIT_MS),
    afterToolIo: new Set(Array.isArray(line.after_tool_io) ? line.after_tool_io.filter((t): t is string => typeof t === 'string') : []),
  }
  takeTable(line.guards, line)
  takeFloors(line.floors)
  wake()
  void pump()
}

/** The endpoint said something this extension cannot use: it ends, and the notice said
 *  why already. */
function endEndpointQuietly(): void {
  S.quitting = true
  try {
    S.child?.kill('SIGTERM')
  } catch {}
  S.ended = true
  dropQueue()
  wake()
}

// -- the guards -------------------------------------------------------------------------

function globRegex(pattern: string): RegExp {
  return new RegExp(`^${pattern.split('*').map(escapeRe).join('.*')}$`)
}

const breakLine = (id: string, why: string): string => `[turns] guard ${id} could not check this call (${why}); it ran unchecked.`
const breakDeny = (id: string, why: string): string => `${CANNOT_CHECK} with guard ${id} (${why})`
/** The break lines the model reads for `broken`: a `logOnly` entry's break goes to the log. */
function breakLines(broken: readonly Guard[], why: (g: Guard) => string): string[] {
  const out: string[] = []
  for (const g of broken) {
    if (g.logOnly) log(`guard ${g.id} could not check this call (${why(g)}); it ran unchecked`)
    else out.push(breakLine(g.id, why(g)))
  }
  return out
}

function parseGuard(v: unknown): Guard | null {
  if (v === null || typeof v !== 'object' || Array.isArray(v)) return null
  const d = v as Json
  const id = str(d.id)
  if (id === undefined || id === '' || !Array.isArray(d.calls) || !d.calls.every(p => typeof p === 'string')) return null
  if (d.who !== 'any' && d.who !== 'main' && d.who !== 'agents') return null
  const match: [string, RegExp][] = []
  let bad: string | null = null
  if (d.match !== null && d.match !== undefined) {
    if (typeof d.match !== 'object' || Array.isArray(d.match)) return null
    const flags = d.match_flags === 'i' ? 'i' : ''
    for (const [field, source] of Object.entries(d.match as Json)) {
      if (typeof source !== 'string') return null
      try {
        match.push([field, new RegExp(source, flags)])
      } catch (err) {
        bad ??= `its match on ${field} does not compile here: ${String(err)}`
      }
    }
  }
  return {
    id, calls: (d.calls as string[]).map(globRegex), who: d.who, match,
    judge: d.judge === true, deny: str(d.deny) ?? '',
    wantsPrompts: Array.isArray(d.wants) && d.wants.includes('prompts'),
    onError: d.on_error === 'deny' ? 'deny' : 'allow',
    deadlineMs: num(d.deadline_ms, GUARD_DEADLINE_MS), step: d.step === 'ask' ? 'ask' : 'call', bad,
    logOnly: d.log_only === true,
  }
}

function takeTable(v: unknown, m: Json): void {
  if (!Array.isArray(v)) {
    log('the endpoint sent a guard table that is not a list; the last one stays')
    return
  }
  const table: Guard[] = []
  for (const item of v) {
    const g = parseGuard(item)
    if (g !== null) table.push(g)
  }
  if (table.length !== v.length) log(`${v.length - table.length} guard entries were not entries and are left out`)
  for (const g of table) if (g.bad !== null) log(`guard ${g.id}: ${g.bad}`)
  S.table = table
  S.tableSeen = true
  S.guardsOk = m.guards_ok !== false
  S.standInRemoval = Array.isArray(m.stand_in) && m.stand_in.includes('removal')
  if (!S.guardsOk) log("the endpoint's table was made while turns' config didn't read; the removal guard refuses by the record")
}

function takeFloors(v: unknown): void {
  if (v === null || typeof v !== 'object' || Array.isArray(v)) return
  const out: Record<string, number> = {}
  for (const [id, n] of Object.entries(v as Json)) if (typeof n === 'number' && Number.isFinite(n)) out[id] = Math.max(0, n)
  S.floors = out
}

/** Whether `re` finds a string in `value`, through object values and array items. */
function anyString(value: unknown, re: RegExp): boolean {
  const pending: unknown[] = [value]
  const seen = new Set<object>()
  while (pending.length > 0) {
    const item = pending.pop()
    if (typeof item === 'string') {
      if (re.test(item)) return true
      continue
    }
    if (item === null || typeof item !== 'object' || seen.has(item)) continue
    seen.add(item)
    pending.push(...(Array.isArray(item) ? item : Object.values(item as Json)))
  }
  return false
}

/** What the table says of one call; every Pi call is the main loop's. */
function decide(table: readonly Guard[], tool: string, input: Json): Decision {
  const d: Decision = { deny: null, ask: [], broken: [], covering: [] }
  for (const g of table) {
    if (g.step !== 'call' || g.who === 'agents') continue
    if (!g.calls.some(r => r.test(tool))) continue
    if (g.bad !== null) {
      d.broken.push(g)
      continue
    }
    if (!g.match.every(([field, re]) => field === '*' ? anyString(input, re) : typeof input[field] === 'string' && re.test(input[field] as string))) continue
    d.covering.push(g)
    if (!g.judge) d.deny ??= g
    else d.ask.push(g)
  }
  return d
}

/** The record of the last table: the removal guard's fact, or null when there is none to
 *  use (then the guard counts as on). Read once per process. */
function lastTable(): { removal: boolean } | null {
  if (S.record !== undefined) return S.record
  const named = process.env[GUARDS_SEEN_ENV]
  const path = named !== undefined && named !== '' ? named : str(settings().guards_seen)
  const doc = readJson(path)
  S.record = doc !== null && typeof doc === 'object' && typeof (doc as Json).removal === 'boolean'
    ? { removal: (doc as Json).removal as boolean } : null
  if (S.record === null) log('no record of the last guard table to read; the removal guard counts as on')
  return S.record
}

/** The removal stand-in: a shell call whose `command` matches REMOVAL_MATCH, while the
 *  removal guard is on by `facts`. Its refusal, or null. */
function removalDeny(tool: string, input: Json, facts: { removal: boolean }): string | null {
  if (!facts.removal || !SHELL_TOOLS.includes(tool)) return null
  return typeof input.command === 'string' && REMOVAL_RE.test(input.command) ? REMOVAL_DENY : null
}

/** The run-limit guard's table id. */
const RUN_LIMIT_ID = 'turns.run-limit'

/** A call refused here with `reason`, which the run-limit entry covers: one `/ask/guard`
 *  naming that entry alone, with `refused`, so the endpoint counts it among the turn's
 *  refused calls. The refusal to give: the answer's `deny`, else `reason`. */
async function refusedHere(d: Decision, tool: string, input: Json, callId: string, ctx: ExtensionContext, reason: string): Promise<string> {
  const limit = d.ask.find(g => g.id === RUN_LIMIT_ID)
  if (limit === undefined || S.hello === null || S.ended) return reason
  const call: Json = { tool, tool_use_id: callId, input, agentId: null }
  if (typeof ctx.cwd === 'string' && ctx.cwd !== '') call.cwd = ctx.cwd
  if (S.sessionFile !== null) call.transcript_path = S.sessionFile
  try {
    const answer = await post(S.hello.sock, '/ask/guard', { call, guards: [limit.id], refused: reason }, limit.deadlineMs + MARGIN_MS)
    return typeof answer.deny === 'string' && answer.deny !== '' ? answer.deny : reason
  } catch (err) {
    log(`the refused call was not counted: ${String(err)}`)
    return reason
  }
}

/** What the guards say before the tool runs: a refusal, or the lines for after it. */
async function judge(d: Decision, tool: string, input: Json, callId: string, ctx: ExtensionContext): Promise<{ deny: string } | { lines: string[] }> {
  if (d.deny !== null) return { deny: await refusedHere(d, tool, input, callId, ctx, d.deny.deny !== '' ? d.deny.deny : `guard ${d.deny.id} refused this call`) }
  const badWhy = (g: Guard): string => g.bad ?? 'its match does not compile here'
  const denied = d.broken.find(g => g.onError === 'deny')
  if (denied !== undefined) return { deny: await refusedHere(d, tool, input, callId, ctx, breakDeny(denied.id, badWhy(denied))) }
  const late = breakLines(d.broken, badWhy)
  if (d.ask.length === 0) return { lines: late }
  const boundMs = Math.max(...d.ask.map(g => g.deadlineMs)) + MARGIN_MS
  const call: Json = { tool, tool_use_id: callId, input, agentId: null }
  if (typeof ctx.cwd === 'string' && ctx.cwd !== '') call.cwd = ctx.cwd
  if (S.sessionFile !== null) call.transcript_path = S.sessionFile
  let why: string | null = null
  let answer: Json | undefined
  if (S.hello === null || S.ended) why = "turns' endpoint is not running"
  else {
    try {
      answer = await post(S.hello.sock, '/ask/guard', { call, guards: d.ask.map(g => g.id) }, boundMs)
    } catch (err) {
      why = `the trip failed: ${String(err)}`
    }
  }
  if (answer === undefined) {
    const reason = why ?? 'no answer'
    const byRecord = removalDeny(tool, input, lastTable() ?? { removal: true })
    if (byRecord !== null) return { deny: byRecord }
    const denies = d.ask.find(g => g.onError === 'deny')
    if (denies !== undefined) return { deny: breakDeny(denies.id, reason) }
    return { lines: [...breakLines(d.ask, () => reason), ...late] }
  }
  const deny = answer.deny
  if (typeof deny === 'string' && deny !== '') return { deny }
  const texts = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string' && x !== '') : [])
  return { lines: [...texts(answer.lines), ...texts(answer.broken), ...late] }
}

/** The guards for one tool call: `{block, reason}` to refuse it, else nothing. */
async function guardCall(event: Json, ctx: ExtensionContext): Promise<{ block: true; reason: string } | undefined> {
  const tool = String(event.toolName ?? '')
  const input = event.input !== null && typeof event.input === 'object' && !Array.isArray(event.input) ? (event.input as Json) : {}
  const callId = String(event.toolCallId ?? '')
  // Pi's tool_result names no tool: it is kept by the call's id until then.
  S.toolNames.set(callId, tool)
  try {
    if (!S.tableSeen || !S.guardsOk) {
      const r = removalDeny(tool, input, lastTable() ?? { removal: true })
      if (r !== null) {
        S.blocked.add(callId)
        return { block: true, reason: r }
      }
    } else if (S.standInRemoval) {
      const r = removalDeny(tool, input, { removal: true })
      if (r !== null) {
        S.blocked.add(callId)
        let d: Decision | null = null
        try {
          d = decide(S.table, tool, input)
        } catch (err) {
          log(`the refused call was not counted: ${String(err)}`)
        }
        return { block: true, reason: d === null ? r : await refusedHere(d, tool, input, callId, ctx, r) }
      }
    }
    const verdict = await judge(decide(S.table, tool, input), tool, input, callId, ctx)
    if ('deny' in verdict) {
      S.blocked.add(callId)
      return { block: true, reason: verdict.deny }
    }
    if (verdict.lines.length > 0) S.guardLines.set(callId, verdict.lines)
    return undefined
  } catch (err) {
    log(`tool_call: ${String(err)}`)
    try {
      const d = decide(S.table, tool, input)
      if ([...d.covering, ...d.broken].some(g => g.onError === 'deny')) {
        S.blocked.add(callId)
        return { block: true, reason: CANNOT_CHECK }
      }
    } catch {
      if (S.table.some(g => g.onError === 'deny')) {
        S.blocked.add(callId)
        return { block: true, reason: CANNOT_CHECK }
      }
    }
    return undefined
  }
}

// -- after-tool -------------------------------------------------------------------------

/** The after-tool rows a model's call reaches: the rows whose floor the context has
 *  reached, or every row when the context is not known. */
function afterRows(): string[] {
  const ids = Object.keys(S.floors)
  const tokens = S.contextTokens
  if (tokens === null) return ids
  return ids.filter(id => tokens >= (S.floors[id] ?? 0))
}

async function afterTool(event: Json, tool: string): Promise<string[]> {
  const hello = S.hello
  if (hello === null || S.ended) return []
  const rows = afterRows()
  if (rows.length === 0) return []
  const call: Json = { tool, tool_use_id: event.toolCallId, agentId: null, is_error: event.isError === true }
  let body: Json = { call, rows }
  if (hello.afterToolIo.has(tool)) {
    const full = { call: { ...call, tool_input: event.input ?? {}, tool_response: event.content ?? null }, rows }
    let bytes = Infinity
    try {
      bytes = Buffer.byteLength(JSON.stringify(full), 'utf8')
    } catch {}
    body = bytes <= MAX_BODY_BYTES - IO_MARGIN_BYTES ? full : { call: { ...call, tool_io_dropped: true }, rows }
  }
  const answer = await ask('/ask/after-tool', body, hello.afterToolWaitMs + MARGIN_MS)
  const text = answer?.context
  return typeof text === 'string' && text !== '' ? [text] : []
}

// -- the extension ----------------------------------------------------------------------

/** A handler as this file writes it: Pi's event read as JSON, its context as Pi types it. */
type Handler = (event: Json, ctx: ExtensionContext) => unknown

export default function moxiTurns(pi: ExtensionAPI): void {
  // Pi's own `on` is typed per event; every handler here reads its event as JSON.
  const on = pi.on.bind(pi) as unknown as (event: string, handler: Handler) => void
  const me: Instance = { pi, ctx: null, onLine: line => void onLine(line) }
  /** Whether this instance owns the holder; a second copy in one process never does. */
  const active = (): boolean => S.owner === me && !S.released
  const remember = (ctx: unknown): ExtensionContext => {
    const c = ctx as ExtensionContext
    if (active()) me.ctx = c
    return c
  }

  /** Take the holder over at a session start; false for a second copy. */
  function claim(ctx: ExtensionContext): boolean {
    if (S.owner !== null && S.owner !== me && !S.released) return false
    S.owner = me
    S.released = false
    me.ctx = ctx
    // A registrant other than this claimant is a copy of a load whose session ended
    // without its shutdown reaching here: the first copy of a load claims.
    if (S.command !== me) registerLoad()
    const notices = S.notices
    S.notices = []
    for (const text of notices) say(ctx, text)
    const early = S.early
    S.early = []
    for (const line of early) void onLine(line)
    return true
  }

  // A custom message of this extension, appended at the end of the conversation.
  function message(content: string, details: Json): Json {
    return { customType: CUSTOM_TYPE, content, display: true, details }
  }

  /** Send one steer of the endpoint's into the session. */
  function steer(delivery: string, text: string): void {
    S.steers.set(delivery, false)
    try {
      pi.sendMessage(message(text, { delivery }) as never, { deliverAs: 'steer', triggerTurn: true })
    } catch (err) {
      S.steers.delete(delivery)
      void report('append.failed', { delivery, reason: String(err) })
    }
  }

  function closeWindow(delivery: string, end: string, reason: string | null): void {
    if (S.window?.delivery === delivery) S.window = null
    void report('submit.close', { delivery, end, reason })
  }

  /** A `submit` line: the delivery as a user message, once its checks pass. */
  function submit(line: Json): void {
    const delivery = str(line.delivery)
    const text = str(line.text)
    if (delivery === undefined || text === undefined) return
    const ctx = me.ctx
    S.window = { delivery, text, matched: false }
    if (ctx === null) {
      closeWindow(delivery, 'fail', 'no session context yet')
      return
    }
    try {
      if (line.steer === true && steerInSession(ctx, delivery)) {
        closeWindow(delivery, 'carried', null)
        return
      }
      if (line.refuse_draft === true && editorText(ctx).trim() !== '') {
        closeWindow(delivery, 'drop', 'draft')
        return
      }
      if (!ctx.isIdle()) {
        closeWindow(delivery, 'drop', 'busy-turn')
        return
      }
    } catch (err) {
      closeWindow(delivery, 'fail', String(err))
      return
    }
    const rejected = (err: unknown): void => {
      if (S.window?.delivery !== delivery) return
      let busy = false
      try {
        busy = !ctx.isIdle()
      } catch {}
      if (busy && !S.window.matched) closeWindow(delivery, 'drop', 'busy-turn')
      else if (!S.window.matched) closeWindow(delivery, 'fail', String(err))
    }
    try {
      const sent = pi.sendUserMessage(text) as unknown
      if (sent !== null && typeof sent === 'object' && typeof (sent as Promise<void>).then === 'function')
        (sent as Promise<void>).then(() => {}, rejected)
    } catch (err) {
      rejected(err)
    }
  }

  /** Whether one of the session's entries is the steer of `delivery`. */
  function steerInSession(ctx: ExtensionContext, delivery: string): boolean {
    const entries = ctx.sessionManager.getEntries() as unknown as Json[]
    for (const e of entries) {
      const m = (e?.message ?? e) as Json
      const details = (m?.details ?? e?.details) as Json | undefined
      if ((m?.customType ?? e?.customType) === CUSTOM_TYPE && details?.delivery === delivery) return true
    }
    return false
  }

  function editorText(ctx: ExtensionContext): string {
    if (!ctx.hasUI) return ''
    const t = ctx.ui.getEditorText() as unknown
    return typeof t === 'string' ? t : ''
  }

  /** A `live` line: the editor as the prompt box. */
  function live(line: Json): void {
    const ctx = me.ctx
    let body: Json
    try {
      const text = ctx === null ? '' : editorText(ctx)
      body = { ask: line.ask, draft: text.trim() !== '', box: text.trim() !== '' ? 'draft' : 'empty' }
    } catch (err) {
      body = { ask: line.ask, error: String(err) }
    }
    postAside('/live', body)
  }

  async function commandLine(line: Json): Promise<void> {
    const requestId = str(line.request)
    const name = str(line.name)
    if (requestId === undefined) return
    const stopShells = line.stop_shells === true
    const shells = stopShells ? { shells: { stopped: [], left: [], complete: true } } : {}
    const ctx = me.ctx
    const done = (state: string, reason: string | null, more: Json = {}): Promise<void> =>
      report('command.done', { request: requestId, state, reason, new_session_id: null, ...more })
    if (ctx === null) {
      await done('failed', 'no session context yet')
      return
    }
    try {
      if (name === 'compact') {
        const before = S.compactions
        await compactNow(ctx)
        if (S.compactions === before) await ready(ctx, 'compact')
        await done('ran', null, shells)
      } else if (name === 'exit') {
        await done('ran', null)
        ctx.shutdown()
      } else if (name === 'clear') {
        if (!ctx.isIdle()) {
          await done('refused', 'busy-turn')
          return
        }
        pending.set(CLEAR_COMMAND, { request: requestId, more: shells })
        const sent = pi.sendUserMessage(`/${CLEAR_COMMAND}`, { expandPromptTemplates: true } as never) as unknown
        if (sent !== null && typeof sent === 'object' && typeof (sent as Promise<void>).then === 'function')
          await (sent as Promise<void>)
      } else {
        await done('refused', 'not-allowed')
      }
    } catch (err) {
      pending.delete(CLEAR_COMMAND)
      await done('failed', String(err))
    }
  }

  /** The `clear` waiting for this extension's own command to run. */
  const pending = new Map<string, { request: string; more: Json }>()

  /** Run Pi's compaction; resolves once it completed or failed. */
  function compactNow(ctx: ExtensionContext): Promise<void> {
    return new Promise((resolve, reject) => {
      let settled = false
      const ok = (): void => {
        if (!settled) {
          settled = true
          resolve()
        }
      }
      const fail = (err: unknown): void => {
        if (!settled) {
          settled = true
          reject(err instanceof Error ? err : new Error(String(err)))
        }
      }
      const out = (ctx.compact as unknown as (o: Json) => unknown)({ onComplete: ok, onError: fail })
      if (out !== null && typeof out === 'object' && typeof (out as Promise<unknown>).then === 'function')
        (out as Promise<unknown>).then(ok, fail)
    })
  }

  function onLine(line: Json): void {
    try {
      switch (line.op) {
        case 'submit':
          submit(line)
          break
        case 'append': {
          const delivery = str(line.delivery)
          const text = str(line.text)
          if (delivery === undefined || text === undefined) break
          if (S.holdOpen) S.kept.push({ delivery, text })
          else steer(delivery, text)
          break
        }
        case 'command':
          void commandLine(line)
          break
        case 'live':
          live(line)
          break
        case 'guards':
          takeTable(line.table, line)
          break
        case 'floors':
          takeFloors(line.rows)
          break
        default:
          log(`a line Pi's extension does not take: ${String(line.op)}`)
      }
    } catch (err) {
      log(`line ${String(line.op)}: ${String(err)}`)
    }
  }

  /** Ask the `ready` context and put the answer in as one custom message. */
  async function ready(ctx: ExtensionContext, source: string): Promise<void> {
    const hello = S.hello ?? null
    const answer = await ask('/ask/context', {
      event: 'ready', source, session_id: S.sessionId, session_file: S.sessionFile,
    }, (hello?.listenWaitMs ?? LISTEN_WAIT_MS) + MARGIN_MS)
    const context = answer?.context
    if (typeof context !== 'string' || context === '') return
    try {
      pi.sendMessage(message(context, { event: 'ready', source }) as never)
    } catch (err) {
      log(`ready: the context could not go in: ${String(err)}`)
    }
  }

  /** The session's id and file as Pi names them now. */
  function learnSession(ctx: ExtensionContext): void {
    try {
      S.sessionId = ctx.sessionManager.getSessionId() ?? null
    } catch {
      S.sessionId = null
    }
    try {
      S.sessionFile = ctx.sessionManager.getSessionFile() ?? null
    } catch {
      S.sessionFile = null
    }
  }

  /** The prompt's hold at its context message's message_start. */
  async function hold(h: Hold, ctx: ExtensionContext): Promise<void> {
    S.holds.delete(h.id)
    let file: string | null = null
    try {
      file = ctx.sessionManager.getSessionFile() ?? null
    } catch {}
    if (file === null || !existsSync(file)) {
      postAside('/report/hold-release', { hold: h.id, reason: 'no-file' })
      return
    }
    const signal = ctx.signal
    S.holdOpen = true
    try {
      ctx.ui.setStatus(CUSTOM_TYPE, `waiting for ${h.children.join(', ')}, up to ${h.capS} s`)
    } catch {}
    try {
      const bound = (S.hello?.promptWaitMs ?? LISTEN_WAIT_MS) + MARGIN_MS
      const answer = signal?.aborted === true ? undefined : await ask('/ask/hold', { hold: h.id }, bound, signal)
      if (signal?.aborted === true) {
        postAside('/report/hold-release', { hold: h.id, reason: 'aborted' })
        return
      }
      const lines = Array.isArray(answer?.lines) ? (answer.lines as unknown[]).filter((l): l is string => typeof l === 'string' && l !== '') : []
      if (lines.length > 0) pi.sendMessage(message(lines.join('\n\n'), { holdReport: h.id }) as never, { deliverAs: 'steer' })
    } catch (err) {
      log(`hold ${h.id}: ${String(err)}`)
    } finally {
      try {
        ctx.ui.setStatus(CUSTOM_TYPE, undefined)
      } catch {}
      S.holdOpen = false
      const kept = S.kept
      S.kept = []
      for (const k of kept) steer(k.delivery, k.text)
    }
  }

  /** Register the clear command and the launch's MCP servers as this load's one
   *  registrant. A server left out is said at the next session start. */
  function registerLoad(): void {
    S.command = me
    try {
      pi.registerCommand(CLEAR_COMMAND, clearCommand as never)
    } catch (err) {
      log(`register ${CLEAR_COMMAND}: ${String(err)}`)
    }
    let found: { servers: [string, Json][]; left: string[] }
    try {
      found = launchServers(process.env)
    } catch (err) {
      found = { servers: [], left: [`${PI_MCP_ENV} could not be read (${String(err)}), so no server it names is registered`] }
    }
    S.notices.push(...found.left)
    const register = (pi as unknown as { registerMcpServer?: (name: string, config: Json) => void }).registerMcpServer
    for (const [name, config] of found.servers) {
      try {
        if (typeof register !== 'function') throw new Error('this Pi has no pi.registerMcpServer')
        register.call(pi, name, config)
      } catch (err) {
        S.notices.push(leftOut(name, `Pi refused its registration (${err instanceof Error ? err.message : String(err)})`))
      }
    }
  }

  const clearCommand = {
    description: "turns' clear: start a new session",
    handler: async (_args: string, ctx: ExtensionContext) => {
      const c = ctx as ExtensionContext & { newSession: (o?: unknown) => Promise<{ cancelled?: boolean }> }
      const wanted = pending.get(CLEAR_COMMAND)
      pending.delete(CLEAR_COMMAND)
      try {
        const result = await c.newSession()
        if (wanted === undefined) return
        if (result?.cancelled === true) await report('command.done', { request: wanted.request, state: 'failed', reason: 'cancelled', new_session_id: null })
        else await report('command.done', { request: wanted.request, state: 'ran', reason: null, new_session_id: S.sessionId, ...wanted.more })
      } catch (err) {
        if (wanted !== undefined) await report('command.done', { request: wanted.request, state: 'failed', reason: String(err), new_session_id: null })
      }
    },
  }

  // The first copy a load runs registers; a second copy of the same load registers nothing.
  if (S.command === null) registerLoad()

  on('session_start', async (event: Json, ctx: ExtensionContext) => {
    const c = ctx as ExtensionContext
    try {
      if (!claim(c)) return
      learnSession(c)
      const source = readySource(event.reason)
      if (source === null) return
      spawnEndpoint(c)
      void report('session', { session_id: S.sessionId, mod_version: MOD_VERSION, session_file: S.sessionFile })
      await ready(c, source)
    } catch (err) {
      log(`session_start: ${String(err)}`)
    }
  })

  on('session_shutdown', async (event: Json) => {
    if (!active()) return
    // The next load's first copy registers the clear command and the servers again.
    S.command = null
    try {
      if (event.reason === 'quit') endEndpoint()
      else S.released = true
    } catch (err) {
      log(`session_shutdown: ${String(err)}`)
    }
  })

  on('session_before_compact', async (event: Json) => {
    if (!active()) return undefined
    if (process.env[COMPACTION_ENV] === 'off' && (event.reason === 'threshold' || event.reason === 'overflow')) return { cancel: true }
    return undefined
  })

  on('session_compact', async (_event: Json, ctx: ExtensionContext) => {
    if (!active()) return
    S.compactions += 1
    try {
      await ready(remember(ctx), 'compact')
    } catch (err) {
      log(`session_compact: ${String(err)}`)
    }
  })

  on('input', async (event: Json, ctx: ExtensionContext) => {
    if (!active()) return undefined
    remember(ctx)
    const source = String(event.source ?? '')
    const text = String(event.text ?? '')
    S.input = { source, text }
    const w = S.window
    if (w !== null && !w.matched && source === 'extension' && text === w.text) w.matched = true
    return undefined
  })

  on('before_agent_start', async (event: Json, ctx: ExtensionContext) => {
    if (!active()) return undefined
    const c = remember(ctx)
    try {
      if (S.hello === null && S.ended) return undefined
      const custom = event.messageType === 'custom'
      const m = (event.message ?? {}) as Json
      const text = custom ? textOf(m.content) : String(event.prompt ?? '')
      const origin = custom ? (m.customType === CUSTOM_TYPE ? 'extension' : null) : (S.input?.source ?? null)
      const w = S.window
      const delivery = w !== null && w.matched ? w.delivery : null
      S.prompted = true
      const answer = await ask('/ask/context', {
        event: 'prompt', session_id: S.sessionId, text, origin, opens: true, delivery,
        api: c.model?.api ?? null,
      }, (S.hello?.promptWaitMs ?? LISTEN_WAIT_MS) + MARGIN_MS)
      S.input = null
      const context = answer?.context
      if (typeof context !== 'string' || context === '') return undefined
      const details: Json = { event: 'prompt' }
      const h = answer?.hold as Json | undefined
      if (h !== undefined && h !== null && typeof h.id === 'string') {
        const children = Array.isArray(h.children) ? h.children.filter((x): x is string => typeof x === 'string') : []
        S.holds.set(h.id, { id: h.id, children, capS: num(h.cap_s, 0) })
        details.hold = h.id
      }
      return { message: message(context, details) }
    } catch (err) {
      log(`before_agent_start: ${String(err)}`)
      return undefined
    }
  })

  on('message_start', async (event: Json, ctx: ExtensionContext) => {
    if (!active()) return
    const c = remember(ctx)
    const m = (event.message ?? {}) as Json
    const details = (m.details ?? {}) as Json
    if (m.role !== 'custom' || m.customType !== CUSTOM_TYPE || typeof details.hold !== 'string') return
    const h = S.holds.get(details.hold)
    if (h === undefined) return
    await hold(h, c)
  })

  on('message_end', async (event: Json, ctx: ExtensionContext) => {
    if (!active()) return
    remember(ctx)
    const m = (event.message ?? {}) as Json
    if (m.role === 'assistant') {
      const text = textOf(m.content)
      if (text !== '') S.answer = text
      return
    }
    const details = (m.details ?? {}) as Json
    if (m.role === 'custom' && m.customType === CUSTOM_TYPE && typeof details.delivery === 'string' && S.steers.get(details.delivery) === false) {
      S.steers.set(details.delivery, true)
      void report('append.done', { delivery: details.delivery })
    }
  })

  on('agent_start', async (_event: Json, ctx: ExtensionContext) => {
    if (!active()) return
    remember(ctx)
    // Pi runs again inside one prompt (after a refused stop's `continue`, a retry, a
    // compaction's recovery, messages queued at agent_end), each with its own agent_start
    // and agent_end, and settles once after the last. Such a run continues the open turn:
    // same id, same refusal, no second turn.start.
    const prompted = S.prompted
    S.prompted = false
    if (S.turnId !== null) return
    S.turns += 1
    S.turnId = `pi-${randomUUID()}`
    S.answer = null
    S.stopRefused = false
    const w = S.window
    if (w !== null && w.matched) {
      S.window = null
      void report('turn.start', { turn_id: S.turnId, delivery: w.delivery, prompted })
    } else {
      void report('turn.start', { turn_id: S.turnId, prompted })
    }
  })

  on('tool_call', async (event: Json, ctx: ExtensionContext) => {
    if (!active()) return undefined
    const id = String(event.toolCallId ?? '')
    const parent = str(event.parentToolCallId)
    // A call the model made opens a root; a nested one joins its parent's chain.
    if (parent === undefined || parent === '') S.roots.set(id, [])
    else S.chains.set(id, S.chains.get(parent) ?? parent)
    const verdict = await guardCall(event, remember(ctx))
    if (verdict !== undefined) {
      // Pi gives a refused call no result: nothing is kept for it.
      S.roots.delete(id)
      S.chains.delete(id)
      S.blocked.delete(id)
      S.toolNames.delete(id)
    }
    return verdict
  })

  /** A root's result: free every chain entry still kept for it, a nested call Pi
   *  cancelled with no result included. */
  function closeRoot(root: string): string[] {
    const kept = S.roots.get(root) ?? []
    S.roots.delete(root)
    for (const [call, top] of S.chains) {
      if (top !== root) continue
      S.chains.delete(call)
      S.guardLines.delete(call)
      S.blocked.delete(call)
      S.toolNames.delete(call)
    }
    return kept
  }

  on('tool_result', async (event: Json, ctx: ExtensionContext) => {
    if (!active()) return undefined
    remember(ctx)
    try {
      const id = String(event.toolCallId ?? '')
      const parent = str(event.parentToolCallId)
      const nested = parent !== undefined && parent !== ''
      const extra = S.guardLines.get(id) ?? []
      S.guardLines.delete(id)
      const blocked = S.blocked.delete(id)
      const tool = S.toolNames.get(id) ?? String(event.toolName ?? '')
      S.toolNames.delete(id)
      if (nested) {
        const root = S.chains.get(id) ?? S.chains.get(parent) ?? parent
        S.chains.delete(id)
        const kept = S.roots.get(root)
        // Its root has given its result already: the script has ended, and so have its lines.
        if (kept === undefined) return undefined
        kept.push(...extra)
      } else {
        if (!blocked) extra.push(...(await afterTool(event, tool)))
        for (const line of closeRoot(id)) if (!extra.includes(line)) extra.push(line)
      }
      if (extra.length === 0) return undefined
      const content = Array.isArray(event.content) ? event.content : []
      return { content: [...content, ...extra.map(text => ({ type: 'text', text }))] }
    } catch (err) {
      log(`tool_result: ${String(err)}`)
      return undefined
    }
  })

  on('turn_end', async (event: Json, ctx: ExtensionContext) => {
    if (!active()) return
    const c = remember(ctx)
    try {
      const context = c.getContextUsage() ?? null
      const tokens = (context as Json | null)?.tokens
      if (typeof tokens === 'number' && Number.isFinite(tokens)) S.contextTokens = tokens
      const usage = ((event.message ?? {}) as Json).usage ?? null
      postAside('/report/usage', { usage: { usage, context, model: c.model?.id ?? null, provider: c.model?.provider ?? null } })
    } catch (err) {
      log(`turn_end: ${String(err)}`)
    }
  })

  on('agent_before_settle', async (event: Json, ctx: ExtensionContext) => {
    if (!active()) return undefined
    const c = remember(ctx)
    try {
      if (event.outcome === 'aborted' || c.signal?.aborted === true || S.hello === null || S.ended) return undefined
      const answer = await ask('/ask/stop', {
        turn_id: S.turnId, session_id: S.sessionId, stop_hook_active: S.stopRefused,
        task_types: [], crons: 0,
      }, S.hello.stopWaitMs + MARGIN_MS)
      const reason = answer?.reason
      if (typeof reason !== 'string' || reason === '') return undefined
      S.stopRefused = true
      const entries = Array.isArray(event.entries) ? event.entries : []
      return { entries: [...entries, { type: 'custom_message', customType: CUSTOM_TYPE, content: reason, display: true }], continue: true }
    } catch (err) {
      log(`agent_before_settle: ${String(err)}`)
      return undefined
    }
  })

  on('agent_settled', async (event: Json, ctx: ExtensionContext) => {
    if (!active()) return
    remember(ctx)
    try {
      const aborted = event.aborted === true
      const held: Promise<void>[] = []
      for (const [delivery, done] of S.steers) if (aborted && !done) held.push(report('append.held', { delivery }))
      S.steers.clear()
      // Every call of the run has ended: a root or chain still kept had no result.
      for (const root of [...S.roots.keys()]) closeRoot(root)
      S.chains.clear()
      const turnId = S.turnId
      S.turnId = null
      await Promise.all([...held, report('turn.complete', {
        turn_id: turnId, reason: aborted ? 'aborted' : 'answer', is_aborted: aborted, answer: S.answer,
      })])
    } catch (err) {
      log(`agent_settled: ${String(err)}`)
    }
  })
}

// turns' guards for OpenCode: a plugin that judges each tool call before it runs.
//
// It is one default export, `{id, server, setup}`, that OpenCode 1 and OpenCode 2 both
// load. OpenCode 1 calls `server` and runs the `tool.execute.before` hook it returns,
// with the call's tool, args, session and call id. OpenCode 2 calls `setup`, which
// registers an `execute.before` tool hook that gets the same facts in one event. Both
// judge the call the same way. Each also has its after-tool hook (host mode, below).
//
// Each starts the guards-only ping (`moxi-turns-ping --guards-only --harness opencode`)
// with the call on stdin, in Codex's PreToolUse field names: `tool_name` (the tool's
// name as that OpenCode gives it), `tool_input` (the call's args), `session_id`,
// `tool_use_id`, `cwd`, and `agent_id`, the session's own id when the session has a
// parent (a subagent's child session). The ping answers one JSON line, `{"deny": reason}`
// or `{}`. A refusal is thrown, so the call doesn't run and the model reads the reason;
// the run goes on.
//
// The first full line that reads as an answer is the answer: the ping may go on writing
// the record after it, and the plugin doesn't wait for that.
//
// A session whose parent can't be read (the read throws or returns an error) counts as a
// subagent's, so a guard that covers subagents still judges its calls.
//
// When the ping doesn't answer within WALL_MS, exits without an answer, or can't start,
// the plugin refuses a call the removal or no-nested-agents guard covers, by the record
// of the last table (`guards-seen.json`), with its own copies of their cover rules and
// stand-in reasons, and lets every other call run. With no usable record both are on.
//
// It finds the ping's command (`ping`, an argv), the last table's path (`guards_seen`) and
// the hook-results directory in `moxi-turns-guards.json` beside this file, which turns
// writes. Just before it throws either kind of refusal, it keeps one JSON line for the
// session. A settings file from before that directory was added keeps nothing. Kept text
// is cut at 8,000 code points (its full byte count is kept beside it), a session file
// rolls at 128 KiB keeping one older generation, and at most once a day the plugin
// removes the least recently written sessions until the harness folder is under 64 MiB.
//
// Host mode. When its environment names turns' OpenCode host (MOXI_TURNS_OPENCODE_HOST,
// which the host sets in its server's environment), the plugin runs the ping without
// `--guards-only`, with `--point pre` before the call and `--point after` after it, on
// OpenCode 1's `tool.execute.after` hook. The ping asks the host, which answers for its
// own session tree and leaves any other session to the guards-only judging. Before a
// call the answer is read as above. After it, the answer is `{"context": text}` or `{}`,
// and a text is appended to the tool's output after a blank line, so the model reads it.
// An after ping that doesn't answer adds nothing. OpenCode 2's `setup` registers an
// `execute.after` tool hook too, whose event holds the call's result: the text goes into
// the result's `content`, as one more text item of a list, or after a blank line of a
// string.
//
// It uses only the runtime's own modules, so it runs wherever OpenCode does. The default
// export is its only export.

import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { closeSync, mkdirSync, openSync, readFileSync, renameSync, statSync, writeFileSync, writeSync } from 'node:fs'
import { open, readdir, stat, unlink, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

/** The variable naming turns' OpenCode host, set in the environment of the server it runs. */
const HOST_ENV = 'MOXI_TURNS_OPENCODE_HOST'
/** A per-launch path and random value proving this plugin ran before the first session. */
const CONTACT_ENV = 'MOXI_TURNS_OPENCODE_PLUGIN_CONTACT'
/** The file beside this one that names the ping's command and the record's path. */
const SETTINGS_FILE = 'moxi-turns-guards.json'
/** How long the plugin waits for the ping's answer, in milliseconds. */
const WALL_MS = 10000
/** The longest refusal text kept, in Unicode code points. */
const TEXT_MAX_CHARS = 8000
/** The most bytes in one session-file generation. */
const FILE_MAX_BYTES = 128 * 1024
/** The most bytes kept for one harness before its least recently written sessions go. */
const HARNESS_MAX_BYTES = 64 * 1024 * 1024
/** The shortest time between sweeps of the harness directory, in seconds. */
const SWEEP_INTERVAL_S = 24 * 60 * 60
/** A session id that can be its own file name on Windows, macOS and Linux. */
const SAFE_SESSION = /^[A-Za-z0-9._-]{1,100}$/
/** The shared sweep stamp in the harness directory. */
const SWEEP_FILE = '.sweep'
/** How long a sweep lock may sit before it counts as left behind, in milliseconds. */
const LOCK_STALE_MS = 5 * 60 * 1000
/** The removal guard's cover rule on `command`, a copy of the Python `REMOVAL_MATCH`. A
 *  Python test holds the two equal. */
const REMOVAL_MATCH = String.raw`\b(r[\\'"]*m([\\'"]*d[\\'"]*i[\\'"]*r)?)(?![A-Za-z_])`
const REMOVAL_RE = new RegExp(REMOVAL_MATCH, 'i')
/** The removal guard's OpenCode tools, a copy of its Python `calls`. */
const SHELL_TOOLS = ["bash", "shell"]
/** The no-nested-agents guard's OpenCode tools, a copy of its Python `calls`. */
const SPAWN_TOOLS = ["task", "subagent"]
/** The refusals by the record: copies of the Python `guards.seen.STAND_IN_REASONS`. */
const REMOVAL_DENY = "turns' guard table, or its removal guard, didn't load, so the removal guard can't check this command; nothing ran. Remove files with literal paths once guards load, or ask the person."
const NESTED_DENY = "turns' guard table, or its no-nested-agents guard, didn't load, so the no-nested-agents guard can't check this call; nothing ran. Finish what you can, then report to your parent agent what else needs doing."

const HERE = dirname(fileURLToPath(import.meta.url))

function readJson(path) {
  if (typeof path !== 'string' || !path) return null
  try {
    return JSON.parse(readFileSync(path, 'utf8'))
  } catch {
    return null
  }
}

/** Tell an ACP host this exact plugin loaded. Other OpenCode runs name no contact. */
function contact() {
  const mark = readJsonEnv(CONTACT_ENV)
  if (!mark || typeof mark.path !== 'string' || typeof mark.value !== 'string') return
  try { writeFileSync(mark.path, mark.value, { encoding: 'utf8', mode: 0o600 }) } catch {}
}

function readJsonEnv(name) {
  try { return JSON.parse(process.env[name] ?? '') } catch { return null }
}

/** The portable file-name part for a session id. */
function sessionName(sessionID) {
  return SAFE_SESSION.test(sessionID)
    ? sessionID
    : createHash('sha256').update(sessionID, 'utf8').digest('hex')
}

/** Append one refusal as one write, rolling to one older generation at the byte bound. */
function recordRefusal(resultsDir, call, agentId, reason) {
  if (typeof resultsDir !== 'string' || !resultsDir) return
  const text = [...reason].slice(0, TEXT_MAX_CHARS).join('')
  const record = {
    at: Date.now() / 1000,
    harness: 'opencode',
    session_id: call.session_id,
    agent_id: agentId ?? null,
    event: 'tool.execute.before',
    tool: call.tool_name,
    tool_use_id: call.tool_use_id,
    outcome: 'refused',
    text,
    text_bytes: Buffer.byteLength(reason, 'utf8'),
  }
  const line = Buffer.from(`${JSON.stringify(record)}\n`, 'utf8')
  mkdirSync(resultsDir, { recursive: true, mode: 0o700 })
  const path = join(resultsDir, `${sessionName(call.session_id)}.jsonl`)
  let size = 0
  try { size = statSync(path).size } catch (error) {
    if (error?.code !== 'ENOENT') throw error
  }
  if (size + line.length > FILE_MAX_BYTES) renameSync(path, `${path}.1`)
  const fd = openSync(path, 'a', 0o600)
  try { writeSync(fd, line) } finally { closeSync(fd) }
}

/** Whether `pid` names a process that is still running. */
function isRunning(pid) {
  try {
    process.kill(pid, 0)
    return true
  } catch (error) {
    return error?.code === 'EPERM'
  }
}

/** Take the sweep lock, taking over a lock left behind by a process that is gone or
 *  one older than LOCK_STALE_MS. Returns the lock's handle, or null when a live sweep
 *  holds it. */
async function takeLock(lock) {
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const held = await open(lock, 'wx', 0o600)
      try { await held.writeFile(`${process.pid}\n`) } catch {}
      return held
    } catch {
      let stale = false
      try {
        const info = await stat(lock)
        stale = Date.now() - info.mtimeMs > LOCK_STALE_MS
        if (!stale) {
          const text = readFileSync(lock, 'utf8').trim()
          const pid = Number(text)
          stale = Number.isInteger(pid) && pid > 0 && pid !== process.pid && !isRunning(pid)
        }
      } catch { return null }
      if (!stale) return null
      try { await unlink(lock) } catch { return null }
    }
  }
  return null
}

/** Sweep least recently written sessions when this directory's daily stamp allows it. */
async function sweep(resultsDir) {
  if (typeof resultsDir !== 'string' || !resultsDir) return
  try { mkdirSync(resultsDir, { recursive: true, mode: 0o700 }) } catch { return }
  const stamp = join(resultsDir, SWEEP_FILE)
  const lock = `${stamp}.lock`
  const lockFile = await takeLock(lock)
  if (!lockFile) return
  try {
    let stamped = null
    try { stamped = await stat(stamp) } catch {}
    if (stamped && Date.now() - stamped.mtimeMs < SWEEP_INTERVAL_S * 1000) return
    await writeFile(stamp, `${Date.now()}\n`, { mode: 0o600 })

    const sessions = new Map()
    for (const entry of await readdir(resultsDir, { withFileTypes: true })) {
      if (!entry.isFile()) continue
      const found = /^(.+\.jsonl)(?:\.1)?$/.exec(entry.name)
      if (!found) continue
      const path = join(resultsDir, entry.name)
      let info
      try { info = await stat(path) } catch { continue }
      const key = found[1]
      const held = sessions.get(key) ?? { files: [], size: 0, written: 0 }
      held.files.push({ path, size: info.size })
      held.size += info.size
      held.written = Math.max(held.written, info.mtimeMs)
      sessions.set(key, held)
    }
    let total = [...sessions.values()].reduce((size, held) => size + held.size, 0)
    const oldest = [...sessions.values()].sort((a, b) => a.written - b.written)
    for (const held of oldest) {
      if (total <= HARNESS_MAX_BYTES) break
      for (const file of held.files) {
        try {
          await unlink(file.path)
          total -= file.size
        } catch {}
      }
    }
  } catch {
    // A later load or writer tries again when the stamp allows it.
  } finally {
    try { await lockFile.close() } catch {}
    try { await unlink(lock) } catch {}
  }
}

/** The record's two facts this plugin refuses by; each true unless the record says false. */
function factsOf(record) {
  const ok = record && typeof record === 'object'
  return {
    removal: !(ok && record.removal === false),
    noNestedAgents: !(ok && record.no_nested_agents === false),
  }
}

/** The refusal by the record's facts for a call, or null when neither guard covers it. */
function byRecord(call, facts) {
  const args = call.tool_input
  const command = args && typeof args.command === 'string' ? args.command : null
  if (facts.removal && SHELL_TOOLS.includes(call.tool_name) && command !== null
      && REMOVAL_RE.test(command)) return REMOVAL_DENY
  if (facts.noNestedAgents && SPAWN_TOOLS.includes(call.tool_name) && call.agent_id)
    return NESTED_DENY
  return null
}

/** One output line as the ping's answer, `{answered: true, deny, context}`, or null
 *  when it doesn't read as one. */
function answerOf(line) {
  let answer = null
  try { answer = line ? JSON.parse(line) : null } catch {}
  if (!answer || typeof answer !== 'object' || Array.isArray(answer)) return null
  return { answered: true,
           deny: typeof answer.deny === 'string' && answer.deny ? answer.deny : null,
           context: typeof answer.context === 'string' && answer.context
             ? answer.context : null }
}

/** The ping's argv for `point` (`pre` or `after`): the settings' command as it is when
 *  no host is named, and without `--guards-only`, at that point, when one is; null when
 *  the settings name no command, or for `after` with no host. */
function pingFor(settings, point) {
  const ping = Array.isArray(settings.ping) && settings.ping.length
    && settings.ping.every((w) => typeof w === 'string') ? settings.ping : null
  if (!ping) return null
  if (!process.env[HOST_ENV]) return point === 'pre' ? ping : null
  return [...ping.filter((w) => w !== '--guards-only'), '--point', point]
}

/** Run the ping on `call`: `{answered: true, deny}` from the first full line that reads
 *  as an answer (or, at its exit, its last line), or `{answered: false}` when it can't
 *  start, exits without an answer or passes `wallMs`. */
function askPing(argv, call, wallMs) {
  return new Promise((resolve) => {
    let done = false
    let out = ''
    let child
    const finish = (answer) => {
      if (done) return
      done = true
      clearTimeout(timer)
      resolve(answer)
    }
    const timer = setTimeout(() => {
      try { child?.kill() } catch {}
      finish({ answered: false })
    }, wallMs)
    try {
      child = spawn(argv[0], argv.slice(1), { stdio: ['pipe', 'pipe', 'ignore'],
                                              windowsHide: true })
    } catch {
      finish({ answered: false })
      return
    }
    child.on('error', () => finish({ answered: false }))
    child.stdout.on('data', (chunk) => {
      out += chunk
      if (done) return
      const full = out.split('\n').slice(0, -1)
      for (const line of full) {
        const answer = answerOf(line.trim())
        if (answer) {
          finish(answer)
          return
        }
      }
    })
    child.on('close', () => {
      const line = out.split('\n').map((s) => s.trim()).filter(Boolean).pop()
      finish(answerOf(line) ?? { answered: false })
    })
    child.stdin.on('error', () => {})
    child.stdin.end(JSON.stringify(call))
  })
}

/** Whether a session read says the session has a parent: true when `session` is not a
 *  session (no string `id`) or names a parent. */
function hasParent(session) {
  if (!session || typeof session !== 'object' || typeof session.id !== 'string') return true
  return typeof session.parentID === 'string' && session.parentID !== ''
}

/** The session's own id when it has a parent, else undefined. `read` returns the
 *  session, or null when the read returned an error; a read that throws counts as one
 *  with a parent. */
async function agentOf(sessionID, read) {
  try {
    return hasParent(await read()) ? sessionID : undefined
  } catch {
    return sessionID
  }
}

/** The call in the ping's field names, with `agent_id` when its session has a parent. */
async function callOf(tool, args, sessionID, callID, cwd, read) {
  const call = { tool_name: tool, tool_input: args ?? {}, session_id: sessionID,
                 tool_use_id: callID, cwd }
  const agentId = await agentOf(sessionID, read)
  if (agentId) call.agent_id = agentId
  return call
}

/** Judge one call: by the ping's answer, else by the record. Keeps the refusal, then
 *  throws it, so the call doesn't run. */
async function judge(call) {
  const settings = readJson(join(HERE, SETTINGS_FILE)) ?? {}
  const ping = pingFor(settings, 'pre')
  const answer = ping ? await askPing(ping, call, WALL_MS) : { answered: false }
  const reason = answer.answered
    ? answer.deny
    : byRecord(call, factsOf(readJson(settings.guards_seen)))
  if (!reason) return
  try { recordRefusal(settings.hook_results, call, call.agent_id, reason) } catch {}
  void sweep(settings.hook_results)
  throw new Error(reason)
}

/** Under turns' host, ask it about a call that ran, and hand its text to `add`. Asks
 *  nothing without a host; adds nothing without an answer. */
async function after(call, add) {
  const ping = pingFor(readJson(join(HERE, SETTINGS_FILE)) ?? {}, 'after')
  if (!ping) return
  const answer = await askPing(ping, call, WALL_MS)
  if (!answer.answered || !answer.context) return
  add(answer.context)
}

/** OpenCode 1's tool output: the text after its `output` and a blank line. */
function addToOutput(output) {
  return (text) => {
    if (!output || typeof output !== 'object') return
    const before = typeof output.output === 'string' ? output.output : ''
    output.output = before ? `${before}\n\n${text}` : text
  }
}

/** OpenCode 2's tool result: the text as one more text item of its `content` list, or
 *  after its `content` string and a blank line; a result with no content gets a list of
 *  that one item. A result of another shape takes nothing. */
function addToResult(result) {
  return (text) => {
    if (!result || typeof result !== 'object') return
    const content = result.content
    if (Array.isArray(content)) content.push({ type: 'text', text })
    else if (typeof content === 'string') result.content = content ? `${content}\n\n${text}` : text
    else if (content === undefined || content === null) result.content = [{ type: 'text', text }]
  }
}

export default {
  id: 'moxi.turns.guards',
  /** OpenCode 1: the hooks for one run. */
  async server({ client, directory }) {
    contact()
    const loaded = readJson(join(HERE, SETTINGS_FILE)) ?? {}
    void sweep(loaded.hook_results)
    return {
      'tool.execute.before': async (input, output) => {
        const read = async () => {
          const r = await client.session.get({ path: { id: input.sessionID } })
          return !r || r.error ? null : (r.data ?? r)
        }
        await judge(await callOf(input.tool, output?.args, input.sessionID, input.callID,
                                 directory, read))
      },
      'tool.execute.after': async (input, output) => {
        if (!process.env[HOST_ENV]) return
        const read = async () => {
          const r = await client.session.get({ path: { id: input.sessionID } })
          return !r || r.error ? null : (r.data ?? r)
        }
        await after(await callOf(input.tool, input.args, input.sessionID, input.callID,
                                 directory, read), addToOutput(output))
      },
    }
  },
  /** OpenCode 2: registers the tool hooks for one run. */
  async setup(ctx) {
    contact()
    const loaded = readJson(join(HERE, SETTINGS_FILE)) ?? {}
    void sweep(loaded.hook_results)
    await ctx.tool.hook('execute.before', async (event) => {
      const read = () => ctx.session.get({ sessionID: event.sessionID })
      await judge(await callOf(event.tool, event.input, event.sessionID, event.id,
                               ctx.location?.directory, read))
    })
    await ctx.tool.hook('execute.after', async (event) => {
      if (!process.env[HOST_ENV]) return
      const read = () => ctx.session.get({ sessionID: event.sessionID })
      await after(await callOf(event.tool, event.input, event.sessionID, event.id,
                               ctx.location?.directory, read), addToResult(event.result))
    })
  },
}

// turns' guards for OpenCode: a plugin that judges each tool call before it runs.
//
// In `tool.execute.before` it starts the guards-only ping (`moxi-turns-ping --guards-only
// --harness opencode`) with the call on stdin, in Codex's PreToolUse field names:
// `tool_name`, `tool_input` (the call's args), `session_id`, `tool_use_id`, `cwd`, and
// `agent_id`, the session's own id when the session has a parent (a subagent's child
// session). The ping answers one JSON line, `{"deny": reason}` or `{}`. A refusal is
// thrown, so the call doesn't run and the model reads the reason; the run goes on.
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
// It finds the ping's command (`ping`, an argv) and the record's path (`guards_seen`) in
// `moxi-turns-guards.json` beside this file, which turns writes. With no such file, or no
// ping in it, every call is judged by the record alone.
//
// It uses only the runtime's own modules, so it runs wherever OpenCode does. Its only
// export is the plugin: OpenCode calls every function a plugin module exports.

import { spawn } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

/** The file beside this one that names the ping's command and the record's path. */
const SETTINGS_FILE = 'moxi-turns-guards.json'
/** How long the plugin waits for the ping's answer, in milliseconds. */
const WALL_MS = 10000
/** The removal guard's cover rule on `command`, a copy of the Python `REMOVAL_MATCH`. A
 *  Python test holds the two equal. */
const REMOVAL_MATCH = String.raw`\b(r[\\'"]*m([\\'"]*d[\\'"]*i[\\'"]*r)?)(?![A-Za-z_])`
const REMOVAL_RE = new RegExp(REMOVAL_MATCH, 'i')
/** The removal guard's OpenCode tools, a copy of its Python `calls`. */
const SHELL_TOOLS = ["bash"]
/** The no-nested-agents guard's OpenCode tools, a copy of its Python `calls`. */
const SPAWN_TOOLS = ["task"]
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

/** One output line as the ping's answer, `{answered: true, deny}`, or null when it
 *  doesn't read as one. */
function answerOf(line) {
  let answer = null
  try { answer = line ? JSON.parse(line) : null } catch {}
  if (!answer || typeof answer !== 'object' || Array.isArray(answer)) return null
  return { answered: true,
           deny: typeof answer.deny === 'string' && answer.deny ? answer.deny : null }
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

/** The session's own id when it has a parent, else undefined. A session whose read
 *  throws, returns an error or returns no session counts as having one. */
async function agentOf(client, sessionID) {
  try {
    const r = await client.session.get({ path: { id: sessionID } })
    if (!r || r.error) return sessionID
    const session = r.data ?? r
    if (typeof session !== 'object' || typeof session.id !== 'string') return sessionID
    return typeof session.parentID === 'string' && session.parentID ? sessionID : undefined
  } catch {
    return sessionID
  }
}

export const MoxiTurnsGuards = async ({ client, directory }) => ({
  'tool.execute.before': async (input, output) => {
    const settings = readJson(join(HERE, SETTINGS_FILE)) ?? {}
    const call = { tool_name: input.tool, tool_input: output?.args ?? {},
                   session_id: input.sessionID, tool_use_id: input.callID, cwd: directory }
    const agentId = await agentOf(client, input.sessionID)
    if (agentId) call.agent_id = agentId
    const ping = Array.isArray(settings.ping) && settings.ping.length
      && settings.ping.every((w) => typeof w === 'string') ? settings.ping : null
    const answer = ping ? await askPing(ping, call, WALL_MS) : { answered: false }
    if (answer.answered) {
      if (answer.deny) throw new Error(answer.deny)
      return
    }
    const reason = byRecord(call, factsOf(readJson(settings.guards_seen)))
    if (reason) throw new Error(reason)
  },
})

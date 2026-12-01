// turns' guards for OpenCode: a plugin that judges each tool call before it runs.
//
// It is one default export, `{id, server, setup}`, that OpenCode 1 and OpenCode 2 both
// load. OpenCode 1 calls `server` and runs the `tool.execute.before` hook it returns,
// with the call's tool, args, session and call id. OpenCode 2 calls `setup`, which
// registers an `execute.before` tool hook that gets the same facts in one event. Both
// judge the call the same way.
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
// It finds the ping's command (`ping`, an argv) and the record's path (`guards_seen`) in
// `moxi-turns-guards.json` beside this file, which turns writes. With no such file, or no
// ping in it, every call is judged by the record alone.
//
// It uses only the runtime's own modules, so it runs wherever OpenCode does. The default
// export is its only export.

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

/** Judge one call: by the ping's answer, else by the record. Throws the refusal, so the
 *  call doesn't run. */
async function judge(call) {
  const settings = readJson(join(HERE, SETTINGS_FILE)) ?? {}
  const ping = Array.isArray(settings.ping) && settings.ping.length
    && settings.ping.every((w) => typeof w === 'string') ? settings.ping : null
  const answer = ping ? await askPing(ping, call, WALL_MS) : { answered: false }
  if (answer.answered) {
    if (answer.deny) throw new Error(answer.deny)
    return
  }
  const reason = byRecord(call, factsOf(readJson(settings.guards_seen)))
  if (reason) throw new Error(reason)
}

export default {
  id: 'moxi.turns.guards',
  /** OpenCode 1: the hooks for one run. */
  async server({ client, directory }) {
    return {
      'tool.execute.before': async (input, output) => {
        const read = async () => {
          const r = await client.session.get({ path: { id: input.sessionID } })
          return !r || r.error ? null : (r.data ?? r)
        }
        await judge(await callOf(input.tool, output?.args, input.sessionID, input.callID,
                                 directory, read))
      },
    }
  },
  /** OpenCode 2: registers the tool hook for one run. */
  async setup(ctx) {
    await ctx.tool.hook('execute.before', async (event) => {
      const read = () => ctx.session.get({ sessionID: event.sessionID })
      await judge(await callOf(event.tool, event.input, event.sessionID, event.id,
                               ctx.location?.directory, read))
    })
  },
}

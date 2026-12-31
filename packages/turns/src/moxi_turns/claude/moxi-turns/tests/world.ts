// The world beneath the runner in its tests: the engine's nouns from memory, a child
// process whose stdout the test writes, and an endpoint on mod.sock that records every
// request and answers by path.

import { mock } from 'claude-code/testing'
import type { On } from 'claude-code'

/** The plugin's root as this system writes a path: one on a drive letter takes backslashes. */
function pluginRoot(): string {
  const path = decodeURIComponent(new URL('..', import.meta.url).pathname).replace(/\/$/, '')
  return /^\/[A-Za-z]:/.test(path) ? path.slice(1).replaceAll('/', '\\') : path
}
/** Whether the tests run on Windows, as the runner knows it: by its root's form. */
export const ON_WINDOWS = /^[A-Za-z]:/.test(pluginRoot())
/** An absolute command in this system's form, and one in the other system's. */
export const LAUNCH_COMMAND = ON_WINDOWS ? 'C:\\launch\\Scripts\\moxi-turns-endpoint.exe' : '/opt/launch/bin/moxi-turns-endpoint'
export const OTHER_FORM_COMMAND = ON_WINDOWS ? '/opt/launch/bin/moxi-turns-endpoint' : 'C:\\launch\\Scripts\\moxi-turns-endpoint.exe'
export const ROOT_COMMAND = [ON_WINDOWS ? 'C:\\env\\Scripts\\moxi-turns-endpoint.exe' : '/opt/env/bin/moxi-turns-endpoint']
/** Claude Code's process, as `$.process.hookEnv()` names it. */
export const CLAUDE_PID = '4242'
/** What the runner adds for it: `--claude-pid` on Windows alone. */
export const PID_ARGS = ON_WINDOWS ? ['--claude-pid', CLAUDE_PID] : []
/** How long a ready waits for the first line on this system. */
export const HELLO_MS = ON_WINDOWS ? 12000 : 2000
/** The runner's own file, which it names to the endpoint it spawns: its root, then
 *  `/hooks/register.ts`, as the runner joins it. */
export const PLUGIN_FILE = `${pluginRoot()}/hooks/register.ts`
export const ROOT_ARGV = [...ROOT_COMMAND, '--plugin-file', PLUGIN_FILE, ...PID_ARGS]
export const SOCK = '/run/user/1000/moxi/turns/claude-n1/mod.sock'
/** `path` with `/` between its parts, whichever separator the system wrote: a path on
 *  Windows may take backslashes, so the kit knows a file by its parts, not by its text. */
function slashed(path: string): string {
  return path.replaceAll('\\', '/')
}

type Answer = Record<string, unknown> | 'hang' | 'fail' | ((body: Record<string, unknown>) => Promise<Record<string, unknown>>)

/** A row the engine appends at the door `command`: a slash command's or a `!` command's. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function commandRow($: any, text: string) {
  return $.session.append({
    message: { type: 'user', role: 'user', content: [{ type: 'text', text }] },
    door: 'command',
    origin: { kind: 'unclassified' },
    uuid: `row-${text.length}`,
  })
}

export function world(on: On, options: { surfaces?: string[]; endpointJson?: string | null; files?: Record<string, string>; env?: Record<string, string>; envFails?: boolean; gate?: boolean; spinMs?: number; hookEnv?: Record<string, string> | 'fail' } = {}) {
  const clock = mock.clock(on, { now: 1_000 })
  // The session's environment: only what the test names, never the one the tests run in.
  // With `envFails`, every `$.env.get` throws instead.
  if (options.envFails) {
    on('env.get', async () => {
      throw new Error('the environment cannot be read')
    })
  } else {
    mock.env(on, options.env ?? {})
  }
  const w = {
    clock,
    surfaces: options.surfaces ?? ['terminal'],
    sessionId: 'S-1',
    agents: [] as Record<string, unknown>[],
    /** `$.agent.list()` throws: the list cannot be read. */
    agentsFail: false,
    /** When set, prompt.read fails: the box can't be read. */
    promptFail: false,
    box: '',
    gate: options.gate ?? true,
    spawned: [] as string[][],
    /** Every path the runner read with `$.fs.read`, in order, with `/` between its parts. */
    reads: [] as string[],
    /** Every request the endpoint got, in order: path and body. */
    got: [] as { path: string; body: Record<string, unknown> }[],
    /** The endpoint's answer per path, or a function of the request's body; a default `{}`. */
    answers: {} as Record<string, Answer>,
    submits: [] as string[],
    /** The chunks each `turn.step` streams, in order. */
    steps: [] as Record<string, unknown>[],
    /** How the engine settles each prompt.submit: set before the line arrives. */
    settle: undefined as undefined | ((text: string) => Promise<Record<string, unknown>>),
    commands: [] as string[],
    stateWrites: [] as { key: string; value: unknown }[],
    /** The session record an earlier load of the runner left in $.state (`session`), as
     *  a reload finds it; undefined: the kit's own value. */
    keptSession: undefined as unknown,
    lines: [] as string[],
    /** `$.tool.check`'s verdict per TaskStop task id; a default `allow`. A function may
     *  throw. */
    checks: {} as Record<string, string>,
    /** What a `TaskStop` call does per task id: a result (`{ isError, text }` or
     *  `{ deny }`), `hang`, or a promise the test settles; a default a clean stop. */
    stops: {} as Record<string, Record<string, unknown> | 'hang' | Promise<Record<string, unknown>>>,
    /** Every TaskStop the runner called, in order, and each call's origin. */
    stopCalls: [] as { taskId: string; origin: string }[],
    /** The other tools' calls the test holds open: resolve one to end it. */
    holds: {} as Record<string, () => void>,
    /** A call's `result` by its key (its `command`, else its tool); a default `{}`. */
    results: {} as Record<string, unknown>,
    /** Every `tool.call` that reached the engine, by tool, with its origin. */
    toolCalls: [] as { tool: string; origin: string }[],
    /** How `command.run` answers, when set: the gate's withdrawal line, or a throw. */
    commandAnswer: undefined as undefined | ((name: string) => Promise<Record<string, unknown>>),
    /** The commands run and the tasks stopped, in the order they happened. */
    order: [] as string[],
    wake: () => {},
    childDone: false,
    /** What `$.session.messages({as: 'api'})` answers; a throw when null. */
    messages: [] as unknown[] | null,
    /** How many times the runner read `$.session.messages`. */
    messageReads: 0,
    /** What `$.session.usage()` answers; a throw when null. */
    usage: { startedAt: 500, context: { tokens: 1200, window: 200_000, percent: 1 }, rateLimits: [] } as Record<string, unknown> | null,
    /** When set, a prompt's `next(e)` calls it beneath, as the engine runs the prompt's
     *  classic.UserPromptSubmit there: a test passes its own `$.classic` call. */
    classicInSubmit: undefined as undefined | ((text: string) => Promise<unknown>),
    /** A hook beneath rewrites the prompt before its UserPromptSubmit, when set. */
    rewrite: undefined as undefined | ((text: string) => string),
    /** What `$.session.cwd()` answers: a directory, a value that is no string, a throw
     *  when `fail`, or never when `hang`. A test sets it per call, as each loop's hook reads its own. */
    cwd: '/work' as unknown,
    /** How many times the runner read `$.session.cwd()`. */
    cwdReads: 0,
    /** Every line the runner wrote to the debug log, in order. */
    logs: [] as string[],
    /** When set, classic.SessionStart's `next` waits on it: the hooks beneath still run. */
    beneathSessionStart: null as Promise<void> | null,
    /** Every `$.agent.spawn` the runner made, its input as the engine got it (the Agent
     *  tool's spelling). */
    spawns: [] as Record<string, unknown>[],
    /** How `agent.spawn` answers: a result, or a throw when `throw`. The kit keeps no
     *  `agentId` from a hook's answer (the engine's core sets it), so no spawn here names
     *  an agent. */
    spawnAnswer: { model: 'm', agentId: 'f1' } as Record<string, unknown> | 'throw',
    /** Every `$.session.send` the runner made: whom to and the text. */
    sends: [] as { to: unknown; text: string }[],
    /** How `session.send` answers: a result, or a throw when `throw`; a default delivered. */
    sendAnswer: { isDelivered: true } as Record<string, unknown> | 'throw',
    /** What the hooks beneath a permission request answer, when set: a settings hook that
     *  decides, or one that takes its time; a default `{}`, nothing decided. */
    permissionBeneath: undefined as undefined | (() => Promise<Record<string, unknown>>),
  }
  const endpointJson = options.endpointJson === undefined ? JSON.stringify({ argv: ROOT_COMMAND }) : options.endpointJson
  const files = new Map(Object.entries(options.files ?? {}).map(([path, text]) => [slashed(path), text]))

  on('session.start', async ($, e) => ({ cwd: e.cwd }))
  on('session.surfaces', async () => ({ value: w.surfaces as never }))
  on('session.id', async () => ({ value: w.sessionId }))
  on('session.cwd', async () => {
    w.cwdReads += 1
    if (w.cwd === 'fail') throw new Error('the directory cannot be read')
    if (w.cwd === 'hang') await new Promise(() => {})
    return { value: w.cwd as never }
  })
  on('turn.start', async ($, e) => {
    // The work behind a hook (another plugin's, the engine's): real time, which a hook's
    // own timing leaves out.
    const t0 = performance.now()
    while (performance.now() - t0 < (options.spinMs ?? 0)) { /* spin */ }
    return { turnId: e.turnId }
  })
  on('turn.complete', async ($, e) => ({ text: e.answer }))
  // A model request's stream: the chunks the test sets, then the step's result.
  on('turn.step', async function* ($, e) {
    for (const chunk of w.steps) yield chunk as never
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null } as never
  })
  on('classic.SessionStart', async () => {
    if (w.beneathSessionStart !== null) await w.beneathSessionStart
    return {}
  })
  on('classic.UserPromptSubmit', async () => ({}))
  on('classic.Stop', async () => ({}))
  on('classic.PermissionRequest', async () => (w.permissionBeneath ? await w.permissionBeneath() : {}) as never)
  on('fs.read', async ($, e) => {
    // On Windows Claude Code reads a test's `/state/...` as `C:/state/...`, so there a
    // drive letter is no part of a file's name, and the read is kept by the test's name.
    const asked = slashed(e.path)
    const bare = ON_WINDOWS ? asked.replace(/^[A-Za-z]:/, '') : asked
    const path = files.has(asked) || !files.has(bare) ? asked : bare
    w.reads.push(path)
    if (path.endsWith('/endpoint.json') && endpointJson !== null) return { value: endpointJson }
    // Any other file the test names, by its whole path.
    const named = files.get(path)
    if (named !== undefined) return { value: named }
    throw new Error(`ENOENT: ${e.path}`)
  })
  on('command.list', async () => ({ value: (w.gate ? [{ name: 'moxi-turns-gate' }] : []) as never }))
  on('agent.list', async () => {
    if (w.agentsFail) throw new Error('no list')
    return { value: w.agents as never }
  })
  on('prompt.read', async () => {
    if (w.promptFail) throw new Error('no box')
    return { value: { text: w.box, cursor: w.box.length } }
  })
  on('state.set', async ($, e, next) => {
    w.stateWrites.push({ key: (e as { key: string }).key, value: (e as { value: unknown }).value })
    return next(e)
  })
  on('state.get', async ($, e, next) => {
    if ((e as { key: string }).key === 'session' && w.keptSession !== undefined) {
      // The kit's own version, so a compare-and-set write over the seeded value lands.
      const real = (await next(e)) as { value: { version: number } }
      return { value: { value: w.keptSession, version: real.value.version } as never }
    }
    return next(e)
  })
  on('session.usage', async () => {
    if (w.usage === null) throw new Error('no usage')
    return { value: w.usage as never }
  })
  on('session.messages', async () => {
    w.messageReads += 1
    if (w.messages === null) throw new Error('no messages')
    return { value: w.messages as never }
  })
  on('session.measure', async ($, e) => ({ changed: e.changed }))
  on('session.end', async ($, e) => ({ sessionId: e.sessionId }))
  // The variables a command hook gets: Claude Code's pid among them, unless the test names others.
  on('process.hookEnv', async () => {
    if (options.hookEnv === 'fail') throw new Error('no hook environment')
    return { value: options.hookEnv ?? { CLAUDE_PID } } as never
  })
  on('ui.log', async ($, e) => {
    w.logs.push(e.text)
    return { value: undefined } as never
  })
  on('prompt.submit', async ($, e) => {
    if (w.classicInSubmit) await w.classicInSubmit(w.rewrite ? w.rewrite(e.text) : e.text)
    w.submits.push(e.text)
    if (w.settle) return (await w.settle(e.text)) as never
    return { text: e.text, origin: e.origin }
  })
  on('command.run', async ($, e) => {
    w.commands.push(e.command)
    w.order.push(`run ${e.command}`)
    if (w.commandAnswer) return (await w.commandAnswer(e.command)) as never
    return { text: `ran ${e.command}` }
  })
  on('session.append', async ($, e, next) => next(e))
  on('agent.spawn', async ($, e) => {
    w.spawns.push({ ...(e as Record<string, unknown>) })
    if (w.spawnAnswer === 'throw') throw new Error('no spawn here')
    return w.spawnAnswer as never
  })
  on('session.send', async ($, e) => {
    w.sends.push({ to: e.to, text: e.text })
    if (w.sendAnswer === 'throw') throw new Error('no send here')
    return w.sendAnswer as never
  })
  on('classic.SubagentStop', async () => ({}))
  on('tool.check', async ($, e) => {
    const id = String((e.input as Record<string, unknown>)?.task_id)
    return { decision: (w.checks[id] ?? 'allow') as never }
  })
  on('tool.call', async ($, e, next) => {
    const origin = next.origin.plugin
    w.toolCalls.push({ tool: e.tool, origin })
    if (e.tool === 'TaskStop') {
      const id = String((e as Record<string, unknown>).task_id)
      w.stopCalls.push({ taskId: id, origin })
      w.order.push(`stop ${id}`)
      const how = w.stops[id]
      if (how === 'hang') await new Promise(() => {})
      const r = how === undefined ? { result: { message: 'stopped', task_id: id, task_type: 'local_bash' }, text: `stopped ${id}` } : await how
      return r as never
    }
    // A call the test holds open runs until it lets go: its `command` names it.
    const t0 = performance.now()
    while (performance.now() - t0 < (options.spinMs ?? 0)) { /* spin */ }
    const key = String((e as Record<string, unknown>).command ?? e.tool)
    if (key in w.holds || key.startsWith('hold:')) await new Promise<void>(resolve => { w.holds[key] = resolve })
    // A call refused beneath the runner, or one whose tool reported an error.
    if (key.startsWith('deny:')) return { deny: 'refused beneath' } as never
    if (key.startsWith('error:')) return { isError: true, result: 'boom', text: 'boom' } as never
    return { result: key in w.results ? w.results[key] : {}, text: 'ok' } as never
  })
  on('http.fetch', async ($, e) => {
    const path = new URL(e.url).pathname
    const body = JSON.parse(String(e.init?.body ?? '{}')) as Record<string, unknown>
    w.got.push({ path, body })
    const given = w.answers[path] ?? {}
    if (given === 'fail') throw new Error('ECONNREFUSED')
    if (given === 'hang') await new Promise(() => {})
    const a = typeof given === 'function' ? await given(body) : given
    return { value: { status: 200, ok: true, headers: {}, text: JSON.stringify(a) } }
  })
  on('process.spawn', async function* ($, e) {
    w.spawned.push([...e.argv])
    for (;;) {
      while (w.lines.length > 0) yield { stream: 'stdout' as const, text: w.lines.shift()! + '\n' }
      if (w.childDone) return { value: { code: 0, signal: null } } as never
      await new Promise<void>(resolve => { w.wake = resolve })
    }
  })

  return Object.assign(w, {
    /** The endpoint writes a line on its stdout. */
    async line(obj: Record<string, unknown>) {
      w.lines.push(JSON.stringify(obj))
      w.wake()
      await clock.settle()
    },
    async hello(extra: Record<string, unknown> = {}) {
      await this.line({ op: 'hello', leg: 6, mod_sock: SOCK, stop_wait_ms: 2000, listen_wait_ms: 2000, endpoint_version: '0.1.0', pid: 42, ...extra })
    },
    async end() {
      w.childDone = true
      w.wake()
      await clock.settle()
    },
    reports(): Record<string, unknown>[] {
      return w.got.filter(g => g.path === '/report').map(g => g.body)
    },
    kinds(): string[] {
      return this.reports().map(r => String(r.kind))
    },
  })
}

export type World = ReturnType<typeof world>

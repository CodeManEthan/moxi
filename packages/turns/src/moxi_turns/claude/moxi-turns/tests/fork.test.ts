// The runner's fork: the spawn with its warm-up, the task as the first resumed round and
// its answer, every way a fork is lost, how long the runner holds a fork's id, and how it
// tells a fork's calls from its own.
//
// The test kit answers no spawn with an agent id (only the engine's core sets one), so the
// sequence runs here through `runFork` on a stand-in engine; what needs no id (a refused
// spawn, one with no agent, the calls of agents the runner does not hold) runs through the
// runner's own hooks.

import { describe, expect, test } from 'claude-code/testing'
import { world } from './world'
import type { World } from './world'
import { WARM_UP, cancelFork, catchRefusesFork, checkedForkNotice, checkedForkTurn, forkToolGuard, heldFork, holdCheckedForkNotice, noteForkEnd, ownCall, recentFromMessages, roundWaitMs, runFork, runRound } from '../hooks/register'
import type { Fork, ForkEngine } from '../hooks/register'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type E = any
type Json = Record<string, unknown>

/** A stand-in engine: spawns and sends as the test sets them, a clock the test moves, and
 *  the reports in order. */
function stand(options: { spawn?: Json | 'throw'; send?: Json | 'throw' } = {}) {
  let now = 0
  const timers: { at: number; then: () => void; off: boolean }[] = []
  const s = {
    forks: new Map<string, Fork>(),
    spawns: [] as Json[],
    sends: [] as { to: unknown; text: string }[],
    reports: [] as Json[],
    acceptReports: Promise.resolve() as Promise<void>,
    acknowledge: true,
    decision: 'accepted' as 'accepted' | 'nothing-found' | 'retry' | 'failed' | 'retired',
    spawnAnswer: options.spawn ?? { model: 'm', agentId: 'f1' } as Json | 'throw',
    sendAnswer: options.send ?? { isDelivered: true } as Json | 'throw',
    /** Lets every pending step run. */
    async settle() {
      for (let i = 0; i < 50; i++) await Promise.resolve()
    },
    async advance(ms: number) {
      now += ms
      for (const t of timers) {
        if (!t.off && t.at <= now) {
          t.off = true
          t.then()
        }
      }
      await this.settle()
    },
    /** A turn.complete in the agent's loop. */
    async end(agentId: string, answer: string, reason = 'answer') {
      const gate = noteForkEnd(s.forks, agentId, { reason, isAborted: reason === 'aborted', answer })
      if (gate !== undefined) void checkedForkTurn(gate, async () => undefined)
      await this.settle()
      return gate
    },
    kinds(): string[] {
      return s.reports.map(r => String(r.kind))
    },
  }
  const engine: ForkEngine = {
    async spawn(args) {
      s.spawns.push({ ...args })
      if (s.spawnAnswer === 'throw') throw new Error('no spawn here')
      return s.spawnAnswer as { agentId?: string; deny?: string }
    },
    async send(args) {
      s.sends.push({ to: args.to, text: args.text })
      if (s.sendAnswer === 'throw') throw new Error('no send here')
      return s.sendAnswer as { isDelivered: boolean; reason?: string }
    },
    after(ms, then) {
      const t = { at: now + ms, then, off: false }
      timers.push(t)
      return { cancel: () => { t.off = true } }
    },
    async report(kind, fields) {
      s.reports.push({ kind, ...fields })
      await s.acceptReports
      return kind === 'fork.done' && s.acknowledge
        ? { fork: { delivery: fields.delivery, decision: s.decision } }
        : {}
    },
  }
  return Object.assign(s, {
    /** The endpoint's `fork` line; `roundMs` its bound, when the line carries one. */
    fork(delivery = 'd1', text = 'recall what we said', roundMs?: number): Promise<void> {
      return runFork(engine, s.forks, delivery, text, roundMs)
    },
    forkOpts(delivery: string, text: string, opts: { name?: string; fresh?: boolean; dropNotice?: boolean; tools?: string[]; model?: string }): Promise<void> {
      return runFork(engine, s.forks, delivery, text, undefined, opts)
    },
    /** The endpoint's `fork.continue` line. */
    round(delivery: string, agentId: string, text: string, roundMs?: number): Promise<void> {
      return runRound(engine, s.forks, delivery, agentId, text, roundMs)
    },
  })
}

describe('the fork', () => {
  test('spawned with the warm-up; the task goes as its first resumed round, and only that round is reported', async () => {
    const s = stand()
    const done = s.fork()
    await s.settle()
    expect(s.spawns).toEqual([{ subagentType: 'fork', prompt: WARM_UP, description: 'fork' }])
    expect(s.reports).toEqual([{ kind: 'fork.started', delivery: 'd1', agent_id: 'f1' }])
    expect(s.sends).toEqual([])
    expect(heldFork(s.forks, 'f1')).toBe(true)
    await s.end('f1', 'READY')
    expect(s.sends).toEqual([{ to: { agentId: 'f1' }, text: 'recall what we said' }])
    expect(s.reports.length).toBe(1)
    expect(heldFork(s.forks, 'f1')).toBe(true)
    await s.end('f1', 'two points')
    await done
    expect(s.reports).toEqual([
      { kind: 'fork.started', delivery: 'd1', agent_id: 'f1' },
      { kind: 'fork.done', delivery: 'd1', answer: 'two points', reason: 'answer', is_aborted: false },
    ])
    // Held until the delivery settled, and no longer.
    expect(heldFork(s.forks, 'f1')).toBe(false)
  })

  test('a round that ends in an error is still the delivery\'s end, with its reason', async () => {
    const s = stand()
    const done = s.fork()
    await s.settle()
    await s.end('f1', 'READY')
    await s.end('f1', '', 'error')
    await done
    expect(s.reports.at(-1)).toEqual({ kind: 'fork.done', delivery: 'd1', answer: '', reason: 'error', is_aborted: false })
  })

  test('a refused spawn, one that throws and one that names no agent are lost, denied, and hold nothing', async () => {
    for (const [answer, reason] of [
      [{ deny: 'too many agents' }, 'denied: too many agents'],
      ['throw', 'denied: the spawn failed: Error: no spawn here'],
      [{ model: 'm' }, 'denied: the spawn named no agent'],
    ] as const) {
      const s = stand({ spawn: answer as Json | 'throw' })
      await s.fork()
      expect(s.reports).toEqual([{ kind: 'fork.lost', delivery: 'd1', reason }])
      expect(s.sends).toEqual([])
      expect(s.forks.size).toBe(0)
    }
  })

  test('a warm-up that never completes is lost, gone, at 30 s, never a hang; its late end lets the id go', async () => {
    const s = stand()
    const done = s.fork()
    await s.settle()
    await s.advance(29_999)
    expect(s.kinds()).toEqual(['fork.started'])
    await s.advance(1)
    await done
    expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd1', reason: 'gone: the warm-up did not complete within 30 s' })
    expect(s.sends).toEqual([])
    // The fork may still be running its warm-up: its id stays held.
    expect(heldFork(s.forks, 'f1')).toBe(true)
    // Its late end sends nothing, reports nothing, and lets the id go.
    await s.end('f1', 'READY')
    expect(s.sends).toEqual([])
    expect(s.reports.length).toBe(2)
    expect(heldFork(s.forks, 'f1')).toBe(false)
  })

  test('a warm-up that ends in an error or aborted is lost, gone, and the task is never sent', async () => {
    for (const reason of ['error', 'aborted', 'refusal']) {
      const s = stand()
      const done = s.fork()
      await s.settle()
      await s.end('f1', '', reason)
      await done
      expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd1', reason: `gone: the warm-up ended ${reason}` })
      expect(s.sends).toEqual([])
    }
  })

  test('a task the engine does not deliver, or a send that throws, is lost, gone', async () => {
    for (const [answer, reason] of [
      [{ isDelivered: false, reason: 'the agent is gone' }, 'gone: the task was not delivered: the agent is gone'],
      ['throw', 'gone: the task was not sent: Error: no send here'],
    ] as const) {
      const s = stand({ send: answer as Json | 'throw' })
      const done = s.fork()
      await s.settle()
      await s.end('f1', 'READY')
      await done
      expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd1', reason })
      expect(s.forks.size).toBe(0)
    }
  })

  test('a task round with no end in 120 s is lost, gone', async () => {
    const s = stand()
    const done = s.fork()
    await s.settle()
    await s.end('f1', 'READY')
    await s.advance(119_999)
    expect(s.kinds()).toEqual(['fork.started'])
    await s.advance(1)
    await done
    expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd1', reason: 'gone: the fork did not answer within 120 s' })
  })

  test('a task round with the asker\'s bound is lost, gone, at that bound', async () => {
    for (const ms of [5_000, 1_800_000]) {
      const s = stand()
      const done = s.fork('d1', 'recall', ms)
      await s.settle()
      await s.end('f1', 'READY')
      await s.advance(ms - 1)
      expect(s.kinds()).toEqual(['fork.started'])
      await s.advance(1)
      await done
      expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd1', reason: `gone: the fork did not answer within ${ms / 1000} s` })
    }
  })

  test('a round past 120 s with a longer bound still answers', async () => {
    const s = stand()
    const done = s.fork('d1', 'recall', 3_600_000)
    await s.settle()
    await s.end('f1', 'READY')
    await s.advance(900_000)
    await s.end('f1', 'slow but answered')
    await done
    expect(s.reports.at(-1)).toMatchObject({ kind: 'fork.done', answer: 'slow but answered' })
  })

  test('a line\'s bound is taken when it is a number above 0 within the runtime\'s timers, else 120 s', () => {
    expect(roundWaitMs(5_000)).toBe(5_000)
    expect(roundWaitMs(2 ** 31 - 1)).toBe(2 ** 31 - 1)
    for (const bad of [undefined, null, 0, -1, 2 ** 31, Number.NaN, Number.POSITIVE_INFINITY, '5000', true]) {
      expect(roundWaitMs(bad)).toBe(120_000)
    }
  })

  test('the warm-up bound stops at the warm-up\'s end: the round gets its own', async () => {
    const s = stand()
    const done = s.fork()
    await s.settle()
    await s.advance(29_000)
    await s.end('f1', 'READY')
    await s.advance(5_000)
    expect(s.kinds()).toEqual(['fork.started'])
    await s.end('f1', 'late but answered')
    await done
    expect(s.reports.at(-1)).toMatchObject({ kind: 'fork.done', answer: 'late but answered' })
  })

  test('two forks at once each take their own ends', async () => {
    const s = stand()
    const one = s.fork('d1', 'one')
    await s.settle()
    s.spawnAnswer = { model: 'm', agentId: 'f2' }
    const two = s.fork('d2', 'two')
    await s.settle()
    await s.end('f2', 'READY')
    expect(s.sends).toEqual([{ to: { agentId: 'f2' }, text: 'two' }])
    await s.end('f1', 'READY')
    await s.end('f2', 'answer two')
    await s.end('f1', 'answer one')
    await Promise.all([one, two])
    expect(s.reports.filter(r => r.kind === 'fork.done').map(r => [r.delivery, r.answer])).toEqual([['d2', 'answer two'], ['d1', 'answer one']])
  })

  test('an end of an agent the runner does not hold is nobody\'s', () => {
    const forks = new Map<string, Fork>()
    noteForkEnd(forks, 'a9', { reason: 'answer', isAborted: false, answer: 'x' })
    noteForkEnd(forks, undefined, { reason: 'answer', isAborted: false, answer: 'x' })
    expect(forks.size).toBe(0)
  })
})

describe('a further round', () => {
  /** A fork `f1` whose task round answered. */
  async function answered() {
    const s = stand()
    const done = s.fork()
    await s.settle()
    await s.end('f1', 'READY')
    await s.end('f1', 'first answer')
    await done
    s.reports.length = 0
    s.sends.length = 0
    return s
  }

  test('a fork that answered is resumed with the text; started once delivered, done at its end', async () => {
    const s = await answered()
    const done = s.round('d2', 'f1', 'go on')
    await s.settle()
    expect(s.spawns.length).toBe(1)
    expect(s.sends).toEqual([{ to: { agentId: 'f1' }, text: 'go on' }])
    expect(s.reports).toEqual([{ kind: 'fork.started', delivery: 'd2', agent_id: 'f1' }])
    expect(heldFork(s.forks, 'f1')).toBe(true)
    await s.end('f1', 'second answer')
    await done
    expect(s.reports.at(-1)).toEqual({ kind: 'fork.done', delivery: 'd2', answer: 'second answer', reason: 'answer', is_aborted: false })
    expect(heldFork(s.forks, 'f1')).toBe(false)
  })

  test('a round asked while one is open is lost, denied, and sends nothing; the open one goes on', async () => {
    const s = await answered()
    const open = s.round('d2', 'f1', 'go on')
    await s.settle()
    await s.round('d3', 'f1', 'and on')
    expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd3', reason: 'denied: a round of the fork is still open' })
    expect(s.sends.length).toBe(1)
    await s.end('f1', 'second answer')
    await open
    expect(s.reports.at(-1)).toMatchObject({ kind: 'fork.done', delivery: 'd2' })
  })

  test('a round the engine does not deliver is lost, gone, and never started', async () => {
    const s = await answered()
    s.sendAnswer = { isDelivered: false, reason: 'no such agent' }
    await s.round('d2', 'f1', 'go on')
    expect(s.reports).toEqual([{ kind: 'fork.lost', delivery: 'd2', reason: 'gone: the task was not delivered: no such agent' }])
    expect(heldFork(s.forks, 'f1')).toBe(false)
  })

  test('a round takes its own line\'s bound, not the task\'s', async () => {
    const s = await answered()
    const done = s.round('d2', 'f1', 'go on', 2_000)
    await s.settle()
    await s.advance(2_000)
    await done
    expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd2', reason: 'gone: the fork did not answer within 2 s' })
    expect(heldFork(s.forks, 'f1')).toBe(true)
  })

  test('a round with no end in 120 s is lost, gone', async () => {
    const s = await answered()
    const done = s.round('d2', 'f1', 'go on')
    await s.settle()
    await s.advance(120_000)
    await done
    expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd2', reason: 'gone: the fork did not answer within 120 s' })
    expect(heldFork(s.forks, 'f1')).toBe(true)
  })
})

describe('a round its bound ended', () => {
  /** A fork `f1` whose task round was lost at a 5 s bound. */
  async function lapsed() {
    const s = stand()
    const done = s.fork('d1', 'recall', 5_000)
    await s.settle()
    await s.end('f1', 'READY')
    await s.advance(5_000)
    await done
    expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd1', reason: 'gone: the fork did not answer within 5 s' })
    s.reports.length = 0
    s.sends.length = 0
    return s
  }

  test('the fork\'s id stays held, so its calls are still the fork\'s, until its own turn.complete', async () => {
    const s = await lapsed()
    await s.advance(3_600_000)
    expect(heldFork(s.forks, 'f1')).toBe(true)
    await s.end('f1', 'a late answer')
    expect(heldFork(s.forks, 'f1')).toBe(false)
    // The late end settles nothing further for the lost delivery.
    expect(s.reports).toEqual([])
  })

  test('a further round asked before that turn.complete is lost, denied, and sends nothing', async () => {
    const s = await lapsed()
    await s.round('d2', 'f1', 'go on')
    expect(s.reports).toEqual([{ kind: 'fork.lost', delivery: 'd2', reason: 'denied: a round of the fork is still open' }])
    expect(s.sends).toEqual([])
    expect(heldFork(s.forks, 'f1')).toBe(true)
  })

  test('after its turn.complete the id is free: a further round is sent and answered', async () => {
    const s = await lapsed()
    await s.end('f1', 'a late answer')
    const done = s.round('d2', 'f1', 'go on')
    await s.settle()
    expect(s.sends).toEqual([{ to: { agentId: 'f1' }, text: 'go on' }])
    await s.end('f1', 'second answer')
    await done
    expect(s.reports).toEqual([
      { kind: 'fork.started', delivery: 'd2', agent_id: 'f1' },
      { kind: 'fork.done', delivery: 'd2', answer: 'second answer', reason: 'answer', is_aborted: false },
    ])
    expect(heldFork(s.forks, 'f1')).toBe(false)
  })
})

describe('the fork line through the runner', () => {
  const start = ($: E) => $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })
  const forkReports = (w: World) => w.reports().filter(r => String(r.kind).startsWith('fork.')).map(r => {
    const { seq, ...rest } = r
    void seq
    return rest
  })

  test('the spawn is a background fork with the warm-up; one refused is reported lost, denied', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello()
    w.spawnAnswer = { deny: 'too many agents' }
    await w.line({ op: 'fork', delivery: 'd1', text: 'recall', name: 'recall' })
    expect(w.spawns).toEqual([{ tool: 'Agent', subagent_type: 'fork', prompt: WARM_UP, description: 'recall', run_in_background: true }])
    expect(forkReports(w)).toEqual([{ kind: 'fork.lost', delivery: 'd1', reason: 'denied: too many agents' }])
  })

  test('a spawn that starts no agent is reported lost, denied, and nothing is sent', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello()
    await w.line({ op: 'fork', delivery: 'd1', text: 'recall' })
    expect(forkReports(w)).toEqual([{ kind: 'fork.lost', delivery: 'd1', reason: 'denied: the spawn named no agent' }])
    expect(w.sends).toEqual([])
  })

  test('a /clear while a round is open leaves the fork\'s calls the fork\'s until its turn.complete', async ($: E, on) => {
    // The kit's spawn names no agent and its hooks keep their own module state, so the
    // fork runs on a stand-in engine while the /clear goes through the runner's hooks;
    // the runner has no hook that lets go of a held fork at a session's end.
    const w = world(on)
    await start($)
    await w.hello()
    const s = stand()
    const done = s.fork('d1', 'recall', 5_000)
    await s.settle()
    await s.end('f1', 'READY')
    expect(await $.session.end({ reason: 'clear', sessionId: 's1' })).toEqual({ sessionId: 's1' })
    expect(heldFork(s.forks, 'f1')).toBe(true)
    // Past its bound too, the round lost and the fork still held.
    await s.advance(5_000)
    await done
    expect(s.reports.at(-1)).toEqual({ kind: 'fork.lost', delivery: 'd1', reason: 'gone: the fork did not answer within 5 s' })
    expect(heldFork(s.forks, 'f1')).toBe(true)
    expect(w.kinds().filter(k => k.startsWith('fork.'))).toEqual([])
    await s.end('f1', 'a late answer')
    expect(heldFork(s.forks, 'f1')).toBe(false)
  })

  test('an agent\'s turn.complete is never reported as the main loop\'s', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello()
    await $.turn.complete({ answer: 'READY', durationMs: 1, isAborted: false, turnId: 'f-t', reason: 'answer', agentId: 'f1' })
    expect(w.kinds()).not.toContain('turn.complete')
  })

  test('an agent\'s call the runner does not hold is judged and asked after as before', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello({
      guards: [{ id: 't.judge', calls: ['Bash'], who: 'agents', match: null, match_flags: '', judge: true, deny: '', wants: [], on_error: 'allow', deadline_ms: 500, step: 'call' }],
      floors: { 'usage.rows:after': 0 },
    })
    await $.tool.call({ tool: 'Bash', tool_use_id: 'u1', command: 'ls', agentId: 'a9' })
    expect(w.got.filter(g => g.path === '/ask/guard').map(g => (g.body.call as Json).agentId)).toEqual(['a9'])
    expect(w.got.filter(g => g.path === '/ask/after-tool').map(g => (g.body.call as Json).agentId)).toEqual(['a9'])
  })

  test('a fork agent\'s calls pass through the tool.call hook by its own list', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello({ guards: [] })
    await w.line({ op: 'fork.continue', delivery: 'd11', agent_id: 'hookfork1', text: 'go on', tool_list: ['read', 'search'] })
    w.answers['/ask/guard'] = async (body: Record<string, unknown>) => {
      const call = body.call as Record<string, unknown>
      return call.tool === 'Write'
        ? { ok: true, deny: 'Write is not in this fork\'s tool list', lines: [], broken: [] }
        : { ok: true, lines: [], broken: [] }
    }
    const read = await $.tool.call({ tool: 'Read', tool_use_id: 'u1', file_path: '/x', agentId: 'hookfork1' })
    expect(read.deny).toBeUndefined()
    const write = await $.tool.call({ tool: 'Write', tool_use_id: 'u2', file_path: '/x', agentId: 'hookfork1' })
    expect(write).toEqual({ deny: 'Write is not in this fork\'s tool list' })
    const mainWrite = await $.tool.call({ tool: 'Write', tool_use_id: 'u3', file_path: '/x' })
    expect(mainWrite.deny).toBeUndefined()
    expect(w.got.filter(g => g.path === '/ask/guard').map(g => (g.body as Json).guards)).toEqual([['turns.tool-list'], ['turns.tool-list']])
    expect(w.toolCalls.map(c => c.tool)).toEqual(['Read', 'Write'])
    await $.turn.complete({ answer: 'found: x', durationMs: 1, isAborted: false, turnId: 'f-t', reason: 'answer', agentId: 'hookfork1' })
  })

  test('the engine\'s notice of a finished round passes through as the engine sent it', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello()
    const text = '<task-notification><result>NOTHING</result></task-notification>'
    const r = await $.prompt.submit({ text, origin: { kind: 'task-notification' }, wait: false })
    expect(r.text).toBe(text)
    expect(w.submits).toEqual([text])
  })
})

describe('the runner\'s own calls (fail closed)', () => {
  const none = new Set<string>()
  test('only a call from this plugin with no agentId at all is the runner\'s own', () => {
    expect(ownCall('moxi-turns', undefined, 'TaskStop', 's1', none)).toBe(true)
    expect(ownCall('moxi-turns', null, 'Bash', undefined, none)).toBe(true)
    expect(ownCall('moxi-turns', 'f1', 'Bash', undefined, none)).toBe(false)
    expect(ownCall('moxi-turns', 'someone-else', 'Bash', undefined, none)).toBe(false)
    expect(ownCall('engine', undefined, 'Bash', undefined, none)).toBe(false)
    expect(ownCall('other', undefined, 'Bash', undefined, none)).toBe(false)
  })

  test('a TaskStop of a task the runner is stopping is its own only on the main loop', () => {
    const now = new Set(['s1'])
    expect(ownCall('engine', undefined, 'TaskStop', 's1', now)).toBe(true)
    expect(ownCall('engine', 'f1', 'TaskStop', 's1', now)).toBe(false)
    expect(ownCall('engine', undefined, 'TaskStop', 's2', now)).toBe(false)
  })

  test('a fork is held only by its own id', () => {
    const forks = new Map([['f1', {}]])
    expect(heldFork(forks, 'f1')).toBe(true)
    expect(heldFork(forks, 'f2')).toBe(false)
    expect(heldFork(forks, undefined)).toBe(false)
    expect(heldFork(forks, '')).toBe(false)
  })
})


describe('a child fork', () => {
  test('named by its fork request', async () => {
    const s = stand()
    const done = s.forkOpts('d1', 'recall', { name: 'reviewer' })
    await s.settle()
    expect(s.spawns).toEqual([{ subagentType: 'fork', prompt: WARM_UP, description: 'reviewer' }])
    await s.end('f1', 'READY')
    await s.end('f1', 'two points')
    await done
    expect(s.reports.at(-1)).toMatchObject({ kind: 'fork.done', answer: 'two points' })
  })

  test('a request that names nothing labels the agent with its subagent type', async () => {
    const s = stand()
    const forked = s.forkOpts('d1', 'recall', { name: '' })
    await s.settle()
    expect(s.spawns).toEqual([{ subagentType: 'fork', prompt: WARM_UP, description: 'fork' }])
    await s.end('f1', 'READY')
    await s.end('f1', 'two points')
    await forked
    const t = stand()
    const fresh = t.forkOpts('d2', 'fresh task', { fresh: true })
    await t.settle()
    expect(t.spawns).toEqual([{ subagentType: 'general-purpose', prompt: 'fresh task', description: 'general-purpose' }])
    await t.end('f1', 'fresh answer')
    await fresh
  })

  test('a fresh subagent spawns a general subagent with its task and no warm-up', async () => {
    const s = stand()
    const done = s.forkOpts('d2', 'fresh task', { name: 'freshy', fresh: true })
    await s.settle()
    expect(s.spawns).toEqual([{ subagentType: 'general-purpose', prompt: 'fresh task', description: 'freshy' }])
    expect(s.sends).toEqual([])
    await s.end('f1', 'fresh answer')
    await done
    expect(s.reports.at(-1)).toMatchObject({ kind: 'fork.done', answer: 'fresh answer' })
  })

  test('a fresh subagent spawns on its fork request model', async () => {
    const s = stand()
    const done = s.forkOpts('d3', 'fresh task', { name: 'freshy', fresh: true, model: 'haiku' })
    await s.settle()
    expect(s.spawns).toEqual([{ subagentType: 'general-purpose', prompt: 'fresh task', description: 'freshy', model: 'haiku' }])
    await s.end('f1', 'fresh answer')
    await done
  })

  test('a fork with a tool list keys its guard to its agent id', async () => {
    const s = stand({ spawn: { model: 'm', agentId: 'toolfork1' } })
    const done = s.forkOpts('d9', 'recall', { name: 'sub', tools: ['read', 'search'] })
    await s.settle()
    expect(forkToolGuard('toolfork1')?.id).toBe('turns.tool-list')
    expect(forkToolGuard('toolfork1')?.onError).toBe('deny')
    expect(forkToolGuard('someone-else')).toBeNull()
    await s.end('toolfork1', 'READY')
    await s.end('toolfork1', 'found: x')
    await done
  })

  test('a lapsed fork keeps its tool-list guard until its own turn ends', async () => {
    const s = stand({ spawn: { model: 'm', agentId: 'lapsefork1' } })
    const done = s.forkOpts('d10', 'recall', { name: 'sub', tools: ['read', 'search'] })
    await s.settle()
    await s.end('lapsefork1', 'READY')
    // No answer within the default bound: the round lapses, the agent still runs.
    await s.advance(120_000)
    await done
    expect(forkToolGuard('lapsefork1')?.id).toBe('turns.tool-list')
    expect(catchRefusesFork([], { tool: 'Write', agentId: 'lapsefork1' })).toBe(true)
    expect(catchRefusesFork([], { tool: 'Write', agentId: 'someone-else' })).toBe(false)
    expect(catchRefusesFork([], { tool: 'Write' })).toBe(false)
    await s.end('lapsefork1', 'a late answer')
    expect(forkToolGuard('lapsefork1')).toBeNull()
  })

  test('the recent turns are read from the session messages, oldest first', async () => {
    const messages = [
      { role: 'user', content: [{ type: 'text', text: 'q1' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'a1' }] },
      { role: 'user', content: [{ type: 'text', text: 'q2' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'a2' }] },
    ]
    expect(recentFromMessages(messages, 1)).toEqual([['q2', 'a2']])
    expect(recentFromMessages(messages, 5)).toEqual([['q1', 'a1'], ['q2', 'a2']])
  })

  test('a tool round stays inside its prompt and final answer', async () => {
    const messages = [
      { role: 'user', content: [{ type: 'text', text: 'question' }] },
      { role: 'assistant', content: [{ type: 'tool_use', id: 't1', name: 'Read', input: {} }] },
      { role: 'user', content: [{ type: 'tool_result', tool_use_id: 't1', content: 'result' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'final answer' }] },
    ]
    expect(recentFromMessages(messages, 1)).toEqual([['question', 'final answer']])
  })
})

describe('a checked child fork notice', () => {
  test('its round is marked to drop the engine notice', async () => {
    const s = stand()
    const done = s.forkOpts('d3', 'recall', { name: 'sub', dropNotice: true })
    await s.settle()
    expect(s.forks.get('f1')?.dropNotice).toBe(true)
    await s.end('f1', 'READY')
    await s.end('f1', 'answer')
    await done
  })

  test('the engine notice matches even when the engine marks it meta', () => {
    const text = '<task-notification><task-id>f1</task-id><result>answer</result></task-notification>'
    expect(checkedForkNotice(text, 'task-notification', new Set(['f1']))).toBe(true)
    expect(checkedForkNotice('<task-notification><task-id>f10</task-id><result>f1</result></task-notification>', 'task-notification', new Set(['f1']))).toBe(false)
  })

  test('the runner waits for the endpoint to accept the answer', async () => {
    let accept = () => {}
    const accepted = new Promise<void>(resolve => { accept = resolve })
    const s = stand()
    s.acceptReports = accepted
    const done = s.forkOpts('d4', 'fresh task', { fresh: true, dropNotice: true })
    await s.settle()
    await s.end('f1', 'answer')
    let returned = false
    void done.then(() => { returned = true })
    await s.settle()
    expect(returned).toBe(false)
    expect(s.kinds().at(-1)).toBe('fork.done')
    accept()
    await done
    expect(returned).toBe(true)
    expect(s.kinds().slice(-2)).toEqual(['fork.done', 'fork.released'])
  })

  test('a retry is released only after the rejected completion hook returns', async () => {
    let accept = () => {}
    const accepted = new Promise<void>(resolve => { accept = resolve })
    const s = stand()
    s.acceptReports = accepted
    s.decision = 'retry'
    const done = s.forkOpts('d5', 'fresh task', { fresh: true, dropNotice: true })
    await s.settle()
    await s.end('f1', 'bad answer')
    expect(s.kinds().at(-1)).toBe('fork.done')
    accept()
    await done
    expect(s.kinds().slice(-2)).toEqual(['fork.done', 'fork.released'])
  })

  test('a missing endpoint acknowledgement releases failure, never acceptance', async () => {
    const s = stand()
    s.acknowledge = false
    const done = s.forkOpts('d7', 'fresh task', { fresh: true, dropNotice: true })
    await s.settle()
    const gate = await s.end('f1', 'answer')
    await done
    expect(await gate?.decision).toBe('failed')
    expect(s.kinds().slice(-3)).toEqual(['fork.done', 'fork.released', 'fork.lost'])
  })

  test('a native notice waits for the decision, then it and a late notice are dropped', async () => {
    let accept = () => {}
    const accepted = new Promise<void>(resolve => { accept = resolve })
    const s = stand({ spawn: { model: 'm', agentId: 'notice-1' } })
    s.acceptReports = accepted
    const done = s.forkOpts('d6', 'fresh task', { fresh: true, dropNotice: true })
    await s.settle()
    const gate = await s.end('notice-1', 'answer')
    expect(gate).toBeDefined()
    const text = '<task-notification><task-id>notice-1</task-id><result>answer</result></task-notification>'
    expect(checkedForkNotice(text, 'task-notification')).toBe(true)
    let noticeReturned = false
    const notice = holdCheckedForkNotice(text, 'task-notification')
    void notice.then(() => { noticeReturned = true })
    await s.settle()
    expect(noticeReturned).toBe(false)
    accept()
    expect(await notice).toBe(true)
    await done
    expect(await holdCheckedForkNotice(text, 'task-notification')).toBe(true)
  })

  test('an ended invocation stops its running fork and releases its waiter', async () => {
    const calls: string[] = []
    let woke = false
    const $ = {
      clock: { after: () => ({ cancel() {} }) },
      tool: { call: async (e: Json) => { calls.push(String(e.task_id)); return { isError: false } } },
    } as E
    const fork: Fork = {
      delivery: 'd1', ends: [], wake: () => { woke = true },
      dropNotice: true, checking: true,
    }
    const forks = new Map<string, Fork>([['f1', fork]])
    const gate = noteForkEnd(forks, 'f1', {
      reason: 'answer', isAborted: false, answer: 'answer',
    })
    await cancelFork($, forks, 'f1')
    expect(calls).toEqual(['f1'])
    expect(woke).toBe(true)
    expect(forks.get('f1')?.cancelled).toBe('the invocation ended')
    expect(await gate?.decision).toBe('failed')
  })
})

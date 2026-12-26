// The asks: the set of open permission prompts and questions the runner keeps from the
// permission requests and Claude Code's state, one test per case the rule answers, and
// the `asks` report sent again after a report is dropped.

import { describe, expect, test } from 'claude-code/testing'
import type { TestOptions } from 'claude-code/testing'
import { world as kit } from './world'
import type { World } from './world'
import type { On } from 'claude-code'
import { ASK_TEXT_MAX_CHARS, Asks, WAIT_ALONE_MS, askInputKept, askTitle, register } from '../hooks/register'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type E = any
type Json = Record<string, unknown>

const start = ($: E) => $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })
const turnStart = ($: E, turnId: string) => $.turn.start({ text: '', turnId })
const turnEnd = ($: E, turnId: string, agentId?: string) => $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId, reason: 'answer', ...(agentId === undefined ? {} : { agentId }) })
const state = ($: E, status: string, waitingFor?: string) => $.session.state({ status, ...(waitingFor === undefined ? {} : { waitingFor }) })
const waiting = ($: E, word = 'permission prompt') => state($, 'waiting', word)
const permission = ($: E, command: string, fields: Json = {}) => $.classic.PermissionRequest({
  session_id: 'S-1', transcript_path: '/p/S-1.jsonl', cwd: '/work', permission_mode: 'default',
  tool_name: 'Bash', tool_input: { command }, ...fields,
})
/** A Bash call the test holds open until it lets go of `hold:<name>`. */
const call = ($: E, id: string, name: string, agentId?: string) => $.tool.call({ tool: 'Bash', tool_use_id: id, command: `hold:${name}`, ...(agentId === undefined ? {} : { agentId }) })

/**
 * The kit, with the engine beneath Claude Code's state, which only this file hears. It
 * hears the state as the runner does, through `session.*` under a `status` matcher, since a
 * Claude Code before `session.state` refuses a module that names it.
 */
function world(on: On): World {
  const w = kit(on)
  on('session.*', { status: ['busy', 'waiting', 'idle'] } as never, (async (_$: E, e: Json) => ({ status: e.status })) as never)
  return w
}

/**
 * A case that sends Claude Code's state. A Claude Code before `session.state` sends none,
 * and the runner opens nothing there, so on it the case has nothing to run.
 */
const stated = (name: string, body: ($: E, on: On) => Promise<void>, options: TestOptions = {}) => test(name, options, async ($: E, on: On) => {
  if (typeof $.session.state !== 'function') return
  await body($, on)
})

async function attached($: E, w: World, table: Json[] = []): Promise<void> {
  await start($)
  await w.hello({ guards: table })
}

/** Every `asks` report, as the titles of its set. */
function sets(w: World): string[][] {
  return w.reports().filter(r => r.kind === 'asks').map(r => (r.asks as Json[]).map(a => String(a.title)))
}
/** The titles of the last set sent; none before the first report. */
const last = (w: World): string[] => sets(w).at(-1) ?? []
/** Whether any `asks` report named `title`. */
const ever = (w: World, title: string): boolean => sets(w).some(s => s.includes(title))

describe('what finishes a request', () => {
  stated('allowed, answered, refused or Esc: the ask opens with its wait and closes when the wait ends', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await permission($, 'git push')
    expect(sets(w)).toEqual([])
    await waiting($)
    expect(sets(w)).toEqual([['git push']])
    const [report] = w.reports().filter(r => r.kind === 'asks')
    const [ask] = report!.asks as Json[]
    expect(ask).toEqual({ ask: ask!.ask, kind: 'permission', title: 'git push', detail: { kind: 'Bash', rawInput: { command: 'git push' } }, agent_id: null, opened_at: ask!.opened_at })
    expect(typeof ask!.opened_at).toBe('number')
    await state($, 'busy')
    expect(sets(w)).toEqual([['git push'], []])
  })

  stated('answered while a hook beneath still ran: the wait ends it, and the late answer opens nothing', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    let answer: (v: Json) => void = () => {}
    w.permissionBeneath = () => new Promise(r => { answer = r })
    const pending = permission($, 'git push')
    await w.clock.settle()
    await waiting($)
    await state($, 'busy')
    answer({})
    await pending
    await w.clock.advance(WAIT_ALONE_MS)
    expect(ever(w, 'git push')).toBe(false)
  })

  stated('one of several refused: its own call returns, and the other stays', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    const one = call($, 'c1', 'a')
    const two = call($, 'c2', 'b')
    await w.clock.settle()
    await permission($, 'hold:a')
    await permission($, 'hold:b')
    await waiting($)
    expect(last(w)).toEqual(['hold:a', 'hold:b'])
    w.holds['hold:a']!()
    await one
    expect(last(w)).toEqual(['hold:b'])
    w.holds['hold:b']!()
    await two
    expect(last(w)).toEqual([])
  })

  stated('a request is tied to the call of equal input, not the first of its tool', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    const one = call($, 'c1', 'a')
    const two = call($, 'c2', 'b')
    await w.clock.settle()
    await permission($, 'hold:b')
    await waiting($)
    w.holds['hold:a']!()
    await one
    expect(last(w)).toEqual(['hold:b'])
    w.holds['hold:b']!()
    await two
    expect(last(w)).toEqual([])
  })

  stated('one ask answered and the next there at once: the second waiting ends the first', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await permission($, 'git push')
    await waiting($)
    await permission($, 'git fetch')
    expect(last(w)).toEqual(['git push', 'git fetch'])
    await waiting($)
    expect(last(w)).toEqual(['git fetch'])
    await state($, 'busy')
    expect(last(w)).toEqual([])
  })

  stated('the turn aborted: an ask whose call outlives the abort closes when its call returns', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    const running = call($, 'c1', 'a', 'a1')
    await w.clock.settle()
    await permission($, 'hold:a', { agent_id: 'a1' })
    await waiting($)
    expect(last(w)).toEqual(['hold:a'])
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: true, turnId: 't1', reason: 'aborted' })
    expect(last(w)).toEqual(['hold:a'])
    w.holds['hold:a']!()
    await running
    expect(last(w)).toEqual([])
  })

  stated("the main turn ended: the main loop's own ask closes, and a subagent's outlives it", async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await permission($, 'git push')
    await permission($, 'ls /tmp', { agent_id: 'a1' })
    await waiting($)
    expect(last(w)).toEqual(['git push', 'ls /tmp'])
    await turnEnd($, 't1')
    expect(last(w)).toEqual(['ls /tmp'])
    expect(w.reports().filter(r => r.kind === 'asks').at(-1)!.asks).toEqual([expect.objectContaining({ agent_id: 'a1' })])
  })
})

describe('decided with nobody asked', () => {
  const ASK_JUDGE = { id: 't.ask', calls: ['Bash'], who: 'any', match: null, match_flags: '', judge: true, deny: '', wants: [], on_error: 'allow', deadline_ms: 2000, step: 'ask' }

  stated('a guard that denies late: the request never opens, though Claude Code waited meanwhile', async ($: E, on) => {
    const w = world(on)
    await attached($, w, [ASK_JUDGE])
    let answer: (v: Json) => void = () => {}
    w.answers['/ask/guard'] = () => new Promise(r => { answer = r })
    const pending = permission($, 'rm -rf build')
    await w.clock.settle()
    await waiting($)
    answer({ ok: true, deny: 'not here', lines: [], broken: [] })
    expect((await pending).decision).toEqual({ behavior: 'deny', message: 'not here' })
    await w.clock.advance(WAIT_ALONE_MS)
    expect(sets(w)).toEqual([])
    await state($, 'busy')
    expect(ever(w, 'rm -rf build')).toBe(false)
  })

  stated('a settings hook that allows late: the request never opens', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    let answer: (v: Json) => void = () => {}
    w.permissionBeneath = () => new Promise(r => { answer = r })
    const pending = permission($, 'git push')
    await w.clock.settle()
    await waiting($)
    answer({ decision: { behavior: 'allow' } })
    await pending
    await w.clock.advance(WAIT_ALONE_MS)
    expect(sets(w)).toEqual([])
    await state($, 'busy')
    expect(ever(w, 'git push')).toBe(false)
  })

  stated('the guards judge as before: a covering data-only entry denies, and nothing opens', async ($: E, on) => {
    const w = world(on)
    await attached($, w, [{ ...ASK_JUDGE, judge: false, deny: 'nobody is there to ask' }])
    expect((await permission($, 'git push')).decision).toEqual({ behavior: 'deny', message: 'nobody is there to ask' })
    await waiting($)
    expect(ever(w, 'git push')).toBe(false)
  })

  test('an early denial never reads the ask input with same-tool calls in flight', async () => {
    // Invoke the registered hooks directly so the engine's envelope copy cannot take
    // the getter off the request before it reaches the runner.
    const hooks = new Map<string, (engine: E, event: Json, next: E) => Promise<E>>()
    register(((event: string, ...args: unknown[]) => {
      const hook = args.at(-1)
      if (typeof hook === 'function') hooks.set(event, hook as E)
      return { catch() {} }
    }) as unknown as On)
    const engine = { clock: { after() {} }, ui: { log() {} } }
    let release: () => void = () => {}
    const gate = new Promise<void>(resolve => { release = resolve })
    const toolNext = Object.assign(async () => { await gate; return {} }, { origin: {} })
    const calls = ['a', 'b', 'c'].map(name =>
      hooks.get('tool.call')!(engine, { tool: 'Bash', tool_use_id: name, command: name }, toolNext))
    const command = 'large line\n'.repeat(100_000)
    let reads = 0
    const event = {
      permission_mode: 'bypassPermissions', tool_name: 'Bash',
      get tool_input() { reads += 1; return { command } },
    }
    try {
      const result = await hooks.get('classic.PermissionRequest')!(engine, event, () => {
        throw new Error('the denied ask reached the next hook')
      })
      expect(result.decision.behavior).toBe('deny')
      expect(reads).toBe(0)
    } finally {
      release()
      await Promise.all(calls)
    }
  })
})

describe('what can and can not be known', () => {
  stated('no window (claude -p): the request fires and no wait starts, so nothing opens', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    const running = call($, 'c1', 'a')
    await w.clock.settle()
    await permission($, 'hold:a')
    await state($, 'busy')
    w.holds['hold:a']!()
    await running
    await w.clock.advance(WAIT_ALONE_MS)
    expect(sets(w)).toEqual([])
  })

  test('no state heard at all: nothing opens', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await permission($, 'git push')
    await w.clock.advance(WAIT_ALONE_MS * 2)
    expect(sets(w)).toEqual([])
  })

  stated('waiting with no request (a reload, an MCP question): after 1 s an ask in Claude Code\'s own word', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await waiting($, 'input needed')
    await w.clock.advance(WAIT_ALONE_MS - 1)
    expect(sets(w)).toEqual([])
    await w.clock.advance(1)
    expect(sets(w)).toEqual([['input needed']])
    expect((w.reports().filter(r => r.kind === 'asks')[0]!.asks as Json[])[0]).toEqual(expect.objectContaining({ kind: 'question', detail: { kind: null, rawInput: null } }))
    await state($, 'busy')
    expect(last(w)).toEqual([])
  })

  stated('a wait whose own request is still judged opens no ask in Claude Code\'s word', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    let answer: (v: Json) => void = () => {}
    w.permissionBeneath = () => new Promise(r => { answer = r })
    const pending = permission($, 'git push')
    await w.clock.settle()
    await waiting($)
    await w.clock.advance(WAIT_ALONE_MS * 2)
    expect(sets(w)).toEqual([])
    answer({})
    await pending
    expect(last(w)).toEqual(['git push'])
  })

  stated('a late request takes over a wait that started with a fallback', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await waiting($)
    await w.clock.advance(WAIT_ALONE_MS)
    expect(sets(w)).toEqual([['permission prompt']])
    let answer: (v: Json) => void = () => {}
    w.permissionBeneath = () => new Promise(r => { answer = r })
    const pending = permission($, 'git push')
    await w.clock.settle()
    const whileJudged = last(w)
    answer({})
    await pending
    await w.clock.advance(WAIT_ALONE_MS)
    expect(last(w)).toEqual(['git push'])
    expect(whileJudged).toEqual([])
    expect(sets(w)).toEqual([['permission prompt'], [], ['git push']])
  })

  stated('dialog open is no wait: the request it finished stays finished at the next waiting', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await permission($, 'git push')
    await waiting($)
    expect(last(w)).toEqual(['git push'])
    await state($, 'waiting', 'dialog open')
    expect(last(w)).toEqual([])
    await w.clock.advance(WAIT_ALONE_MS)
    expect(last(w)).toEqual([])
    await waiting($)
    await w.clock.advance(WAIT_ALONE_MS)
    expect(last(w)).toEqual(['permission prompt'])
    expect(sets(w).filter(s => s.includes('git push'))).toHaveLength(1)
  })
})

describe('the rule itself', () => {
  stated('a slow hook that decides nothing, answered early, then a second ask: only the second opens', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    let answer: (v: Json) => void = () => {}
    w.permissionBeneath = () => new Promise(r => { answer = r })
    const pending = permission($, 'git push')
    await w.clock.settle()
    await waiting($)
    await state($, 'busy')
    answer({})
    await pending
    w.permissionBeneath = undefined
    await permission($, 'git fetch')
    await waiting($)
    expect(sets(w)).toEqual([['git fetch']])
  })

  stated('waiting twice with nothing between: the first wait\'s request is finished, and the word stands in', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await permission($, 'git push')
    await waiting($)
    await waiting($)
    expect(last(w)).toEqual([])
    await w.clock.advance(WAIT_ALONE_MS)
    expect(last(w)).toEqual(['permission prompt'])
  })
})

describe('the report sent again', () => {
  stated('a report dropped after its tries while an ask stands: the whole set goes after the next report', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await permission($, 'ls /tmp', { agent_id: 'a1' })
    await waiting($)
    expect(last(w)).toEqual(['ls /tmp'])
    w.answers['/report'] = 'fail'
    void turnStart($, 't1')
    await w.clock.advance(1000)
    w.answers['/report'] = {}
    await turnEnd($, 't1')
    await w.clock.settle()
    const landed = w.reports().filter(r => r.kind !== 'turn.start')
    expect(landed.slice(-2).map(r => r.kind)).toEqual(['turn.complete', 'asks'])
    expect(landed.at(-1)!.seq).toBe(Number(landed.at(-2)!.seq) + 1)
    expect(last(w)).toEqual(['ls /tmp'])
  })

  // A thousand changes pass the worker one by one, past the kit's 5 s on a slower machine.
  stated('a closing asks dropped at a full queue: the whole set goes again once a report lands', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    let release: () => void = () => {}
    const gate = new Promise<void>(r => { release = r })
    w.answers['/report'] = async () => { await gate; return {} }
    // The first set is in flight and held; 998 more changes fill all but one place.
    await permission($, 'p0')
    await waiting($)
    for (let i = 1; i <= 998; i++) {
      if (i % 2 === 1) await state($, 'busy')
      else {
        await permission($, `p${i}`)
        await waiting($)
      }
    }
    void turnStart($, 't1')
    await w.clock.advance(1000)
    // The queue is full: this close is dropped, with no seq.
    await state($, 'busy')
    release()
    await w.clock.settle()
    const reports = w.reports()
    const lastStart = reports.findIndex(r => r.kind === 'turn.start')
    expect(reports.slice(lastStart + 1).map(r => r.kind)).toEqual(['asks'])
    expect(last(w)).toEqual([])
    expect(sets(w).at(-2)).toEqual(['p998'])
  }, { timeoutMs: 30_000 })
})

describe('the record', () => {
  test('its title: the command\'s first line, the first question, a plan to approve, else the tool', () => {
    expect(askTitle('Bash', { command: '\n  git push\nmore' })).toBe('git push')
    expect(askTitle('AskUserQuestion', { questions: [{ question: 'Which one?' }] })).toBe('Which one?')
    expect(askTitle('ExitPlanMode', { plan: 'x' })).toBe('a plan to approve')
    expect(askTitle('Write', { file_path: '/a' })).toBe('Write')
    expect(askTitle('Bash', { command: 'x'.repeat(ASK_TEXT_MAX_CHARS + 5) })).toHaveLength(ASK_TEXT_MAX_CHARS)
  })

  test('its input: whole, or its JSON text cut', () => {
    expect(askInputKept({ a: 1 })).toEqual({ a: 1 })
    const cut = askInputKept({ content: 'x'.repeat(ASK_TEXT_MAX_CHARS) })
    expect(typeof cut).toBe('string')
    expect(String(cut)).toHaveLength(ASK_TEXT_MAX_CHARS)
  })

  test('a large input is cut at the JSON boundary without reading later fields', () => {
    const content = '"\n🦊'.repeat(100_000)
    let reads = 0
    const input = { nested: [null, { content }], get later() { reads += 1; return 'unused' } }
    const expected = JSON.stringify({ nested: input.nested, later: 'unused' }).slice(0, ASK_TEXT_MAX_CHARS)
    expect(askInputKept(input)).toBe(expected)
    expect(reads).toBe(0)
  })

  test('AskUserQuestion is a question; a subagent\'s ask keeps its agent id', () => {
    const a = new Asks('L')
    const { id } = a.came({ agent_id: 'a9' }, 5)
    a.passed(id, 'AskUserQuestion', { questions: [{ question: 'Q?' }] }, null)
    a.heard('waiting', 'input needed')
    expect(a.open()).toEqual([{ ask: 'L-1', kind: 'question', title: 'Q?', detail: { kind: 'AskUserQuestion', rawInput: { questions: [{ question: 'Q?' }] } }, agent_id: 'a9', opened_at: 5 }])
  })
})

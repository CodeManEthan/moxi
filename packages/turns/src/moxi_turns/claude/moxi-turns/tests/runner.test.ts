// The runner: the non-interactive rule (the decision, SessionStart's hold, the ordering
// rule and the late ready), the internal leg's queue and bounds,
// the tie's window with its three ends and the idle-only bound, the context asks, the Stop
// ask, and the session commands.

import { describe, expect, test } from 'claude-code/testing'
import { CLAUDE_PID, HELLO_MS, LAUNCH_COMMAND, ON_WINDOWS, OTHER_FORM_COMMAND, PID_ARGS, PLUGIN_FILE, ROOT_ARGV, ROOT_COMMAND, SOCK, commandRow, world } from './world'
import type { World } from './world'
import { absoluteCommand, helloWaitMs, noteReached, noteStands, replyFromMessages, settlesAtEnd, skipsHold, unsent, windowsForm } from '../hooks/register'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type E = any

/** What the runner names in its session report beyond its leg. */
const RUNNER_CAN = ['cancel', 'reply-stream']

const start = ($: E) => $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })
const turnStart = ($: E, turnId: string) => $.turn.start({ text: '', turnId })
const turnEnd = ($: E, turnId: string, reason = 'answer', answer = '') =>
  $.turn.complete({ answer, durationMs: 1, isAborted: reason === 'aborted', turnId, reason })

async function attached($: E, w: World): Promise<void> {
  await start($)
  await w.hello()
}

const startAs = ($: E, isInteractive: unknown) => $.session.start({ cwd: '/work', surface: 'terminal', isInteractive })
const sessionStart = ($: E) => $.classic.SessionStart({ source: 'startup', session_id: 'S-1', transcript_path: '/p/S-1.jsonl' })
/** The ready ask of a session whose session.start said it is interactive. */
const READY = { event: 'ready', source: 'startup', session_id: 'S-1', transcript_path: '/p/S-1.jsonl', is_interactive: true }
/** The ready ask of a session whose session.start said it is not interactive. */
const READY_NOT_INTERACTIVE = { ...READY, is_interactive: false }
const readies = (w: World) => w.got.filter(g => g.path === '/ask/context' && g.body.event === 'ready').map(g => {
  const body = { ...g.body }
  delete body.wait_ms
  delete body.abandon_ms
  return body
})
const DROPPED = 'moxi-turns: the ready context was dropped: SessionStart ran out its 1 s hold before session.start'
const NOT_INTERACTIVE = 'moxi-turns: session.start says the session is not interactive: a headless endpoint, with no question mode'
/** A headless session's endpoint command. */
const HEADLESS_ARGV = [...ROOT_ARGV, '--headless']
/** The late ready's ask. */
const LATE_READY = { ...READY, late: true }
const LATE_READY_NOT_INTERACTIVE = { ...READY_NOT_INTERACTIVE, late: true }
/** A data-only ask entry: it denies every Bash permission ask. */
const ASK_GUARD = { id: 't.asks', calls: ['Bash'], who: 'any', match: null, match_flags: '', judge: false, deny: 'nobody is there to ask', wants: [], on_error: 'allow', deadline_ms: 500, step: 'ask' }
const permission = ($: E) => $.classic.PermissionRequest({
  session_id: 'S-1', transcript_path: '/p/S-1.jsonl', cwd: '/work', permission_mode: 'bypassPermissions',
  tool_name: 'Bash', tool_input: { command: 'rm -rf build' },
})

const MOXI = ON_WINDOWS ? 'C:\\env\\Scripts\\moxi.exe' : '/opt/env/bin/moxi'
const relaunch = ($: E, kind: string, args = '') => $.command.run({
  command: 'relaunch', args, origin: { kind, ...(kind === 'plugin' ? { name: 'other' } : {}) },
  presentation: { isFullscreen: false, columns: 80 },
})

describe('typed commands', () => {
  const path = '/ask/typed-command'
  const name = 'turns-proof'
  const offer = { name, description: 'Show a result', argument_hint: 'WORD' }
  const run = ($: E, kind = 'composer', args = 'two  words ') => $.command.run({
    command: name, args, origin: { kind, ...(kind === 'plugin' ? { name: 'other' } : {}) },
    presentation: { isFullscreen: false, columns: 80 },
  })
  const shown = (text: string) => ({ text, isTextDisplayOnly: true })

  test('registers immediately and returns display text and separate context after a poll', async ($: E, on) => {
    const w = world(on)
    const registered: unknown[] = []
    on('command.register', ($, e) => {
      if (e.name === 'clear') throw new Error('name in use')
      registered.push(e)
      return { value: { command: e.name } }
    })
    let takeSessionReport: () => void = () => {}
    w.answers['/report'] = () => new Promise(resolve => {
      takeSessionReport = () => resolve({})
    })
    let takeResult: () => void = () => {}
    let polls = 0
    w.answers[path] = async body => {
      if (body.request === undefined) return { request: 7 }
      if (++polls === 1) return { pending: true }
      return new Promise(resolve => {
        takeResult = () => resolve({ text: 'shown', context: ['for the model'] })
      })
    }
    await start($)
    await w.hello({ typed_commands: [{ ...offer, name: 'clear' }, offer] })
    expect(registered).toHaveLength(1)
    expect(registered[0]).toMatchObject({ name, description: offer.description, argumentHint: 'WORD', immediate: true })
    expect(w.logs.some(line => line.includes('/clear could not register'))).toBe(true)
    for (const kind of ['plugin', 'bridge']) {
      expect(await run($, kind)).toMatchObject(shown(`Type /${name} at this session's terminal.`))
    }
    expect(w.got.filter(item => item.path === path)).toEqual([])
    w.classicInSubmit = text => $.classic.UserPromptSubmit({ session_id: 'S-1', prompt: text })
    await $.prompt.submit({ text: '/TURNS-PROOF two  words ', origin: { kind: 'composer' },
      command: { name: 'TURNS-PROOF', args: 'two  words ' } })
    expect(w.got.filter(item => item.path === '/ask/context')).toEqual([])
    expect(w.kinds()).toEqual(['session'])
    const answer = run($)
    await w.clock.settle()
    expect(w.got.filter(item => item.path === path)).toEqual([])
    takeSessionReport()
    expect(await settled(w, answer)).toBe(false)
    expect(polls).toBe(2)
    takeResult()
    expect(await answer).toMatchObject({ ...shown('shown'), context: ['for the model'] })
    expect(w.got.filter(item => item.path === path).map(item => item.body)).toEqual([
      { name, args: 'two  words ', origin: 'composer', session_id: 'S-1', cwd: '/work' },
      { request: 7 },
      { request: 7 },
    ])
    expect(w.kinds()).toEqual(['session'])
    expect(w.commands).toEqual([])
    expect((await $.command.run({ command: 'clear', args: '', origin: { kind: 'composer' } })).text).toBe('ran clear')
  })

  test('one timer bounds a pending run and a late reply starts no more polls', async ($: E, on) => {
    const w = world(on)
    on('command.register', ($, e) => ({ value: { command: e.name } }))
    await start($)
    await w.hello({ typed_commands: [offer] })
    let reply: (answer: Record<string, unknown>) => void = () => {}
    w.answers[path] = async body => body.request === undefined ? { request: 1 } :
      new Promise(resolve => { reply = resolve })
    const answer = run($)
    await w.clock.settle()
    await w.clock.advance(19_999)
    expect(await settled(w, answer)).toBe(false)
    await w.clock.advance(1)
    expect(await answer).toMatchObject(shown(`/${name} did not answer within 20 s.`))
    reply({ pending: true })
    await w.clock.settle()
    expect(w.got.filter(item => item.path === path)).toHaveLength(2)
  })

  test('an error or a lost endpoint gives one display line', async ($: E, on) => {
    const w = world(on)
    on('command.register', ($, e) => ({ value: { command: e.name } }))
    await start($)
    await w.hello({ typed_commands: [offer] })
    w.answers[path] = async body => body.request === undefined ? { request: 1 } : { error: 'command failed' }
    const failed = shown(`/${name} could not get an answer from turns.`)
    expect(await run($)).toMatchObject(failed)
    w.answers[path] = 'fail'
    expect(await run($)).toMatchObject(failed)
    await w.end()
    expect(await run($)).toMatchObject(failed)
    expect(w.got.filter(item => item.path === path)).toHaveLength(3)
  })

  test('an older endpoint leaves command execution and prompt hooks alone', async ($: E, on) => {
    const w = world(on)
    const registered: string[] = []
    on('command.register', ($, e) => {
      registered.push(e.name)
      return { value: { command: e.name } }
    })
    await attached($, w)
    w.classicInSubmit = text => $.classic.UserPromptSubmit({ session_id: 'S-1', prompt: text })
    await $.prompt.submit({ text: `/${name} WORD`, origin: { kind: 'composer' } })
    expect(registered).toEqual([])
    expect(w.got.filter(item => item.path === '/ask/context')).toHaveLength(1)
    expect((await run($)).text).toBe(`ran ${name}`)
    expect(w.got.filter(item => item.path === path)).toEqual([])
  })
})

describe('/relaunch', () => {
  test('only a terminal composer can ask, and it uses the absolute launcher command', async ($: E, on) => {
    const w = world(on)
    let command: unknown
    const calls: string[][] = []
    let runOpen = true
    on('command.register', ($, e) => { command = e; return { value: { command: e.name } } })
    on('process.run', ($, e) => {
      calls.push([...e.argv])
      return { value: { exitCode: 0, stdout: JSON.stringify({ outcome: 'dry-run', run_open: runOpen }),
        stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    })
    w.answers['/report'] = { taken: true }
    await start($)
    await w.hello({ moxi_command: MOXI })
    expect(command).toMatchObject({ name: 'relaunch', immediate: true })
    for (const kind of ['bridge', 'sdk', 'task-notification', 'scheduled-trigger', 'peer',
      'peer-send-message', 'projects-relay', 'channel', 'coordinator', 'observer',
      'observer-activity', 'auto-continuation', 'unclassified', 'slack-ping', 'plugin']) {
      expect((await relaunch($, kind)).text).toContain('terminal')
    }
    expect((await relaunch($, 'composer', 'now')).text).toContain('without arguments')
    expect(calls).toEqual([])
    expect(w.kinds()).toEqual(['session'])
    await turnStart($, 'T1')
    expect((await relaunch($, 'composer')).text).toContain('Sending a line of your own takes back the request')
    expect(calls).toEqual([[MOXI, 'launcher', 'relaunch', '--self', '--dry-run', '--json']])
    expect(w.kinds()).toEqual(['session', 'turn.start', 'relaunch.asked'])
    expect(w.reports()[2]).toMatchObject({
      origin: 'composer', session_id: 'S-1', prompt_agent: false,
    })
    runOpen = false
    expect((await relaunch($, 'composer')).text).toContain('The agent will prepare the handoff')
    expect(w.reports()[3]).toMatchObject({ prompt_agent: true })
    expect(w.submits).toEqual([])
  })

  test("an older launcher and the launcher's refusals post no request", async ($: E, on) => {
    const w = world(on)
    let exitCode = 2
    on('command.register', ($, e) => ({ value: { command: e.name } }))
    on('process.run', () => ({ value: { exitCode, stdout: '', stderr: 'This launch opted out.',
      isStdoutTruncated: false, isStderrTruncated: false } }))
    await start($)
    await w.hello({ moxi_command: MOXI })
    expect((await relaunch($, 'composer')).text).toContain('needs a version')
    exitCode = 3
    expect((await relaunch($, 'composer')).text).toBe('This launch opted out.')
    expect(w.kinds()).toEqual(['session'])
  })

  test('a probe timeout or an unreadable answer posts no request', async ($: E, on) => {
    const w = world(on)
    let timesOut = true
    let stdout = 'not JSON'
    let exitCode = 0
    on('command.register', ($, e) => ({ value: { command: e.name } }))
    on('process.run', () => {
      if (timesOut) throw new Error('process.run timed out')
      return { value: { exitCode, stdout, stderr: '',
        isStdoutTruncated: false, isStderrTruncated: false } }
    })
    await start($)
    await w.hello({ moxi_command: MOXI })
    expect((await relaunch($, 'composer')).text).toBe("Moxi's launcher did not answer in time.")
    timesOut = false
    expect((await relaunch($, 'composer')).text).toBe("Moxi's launcher returned an unreadable answer.")
    stdout = '{"outcome":"dry-run"}'
    expect((await relaunch($, 'composer')).text).toBe("Moxi's launcher returned an unreadable answer.")
    exitCode = 3
    expect((await relaunch($, 'composer')).text).toBe("Moxi's launcher returned an unreadable answer.")
    expect(w.kinds()).toEqual(['session'])
  })

  test('turns passes its command through both prompt hooks without reporting a submission', async ($: E, on) => {
    const w = world(on)
    on('command.register', ($, e) => ({ value: { command: e.name } }))
    await start($)
    await w.hello({ moxi_command: MOXI })
    w.classicInSubmit = text => $.classic.UserPromptSubmit({ prompt: text })
    const text = '/relaunch'
    await $.prompt.submit({ text, origin: { kind: 'composer' }, command: { name: 'relaunch', args: '' } })
    expect(w.submits).toEqual([text])
    expect(w.got.filter(g => g.path === '/ask/context')).toEqual([])
    expect(w.kinds()).toEqual(['session'])
    await $.prompt.submit({ text: 'One ordinary line', origin: { kind: 'composer' } })
    expect(w.got.filter(g => g.path === '/ask/context')).toHaveLength(1)
  })

  test('/previous and /previous earlier open no turn and leave a standing request', async ($: E, on) => {
    const w = world(on)
    on('command.register', ($, e) => ({ value: { command: e.name } }))
    on('process.run', () => ({ value: { exitCode: 0, stdout: JSON.stringify({ outcome: 'dry-run', run_open: true }),
      stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
    w.answers['/report'] = { taken: true }
    await start($)
    await w.hello({ moxi_command: MOXI })
    await turnStart($, 'T1')
    expect((await relaunch($, 'composer')).text).toContain('Sending a line of your own takes back the request')
    await turnEnd($, 'T1')
    const kinds = w.kinds()
    expect(kinds).toContain('relaunch.asked')
    w.classicInSubmit = text => $.classic.UserPromptSubmit({ session_id: 'S-1', prompt: text })
    for (const args of ['', 'earlier']) {
      const text = args === '' ? '/previous' : `/previous ${args}`
      await $.prompt.submit({ text, origin: { kind: 'composer' }, command: { name: 'previous', args } })
    }
    // No prompt ask: no turn's window is opened, and nothing tells the endpoint a line of
    // the person's came, which would end the request.
    expect(w.got.filter(g => g.path === '/ask/context')).toEqual([])
    expect(w.kinds()).toEqual(kinds)
    await $.prompt.submit({ text: 'One ordinary line', origin: { kind: 'composer' } })
    const asks = w.got.filter(g => g.path === '/ask/context')
    expect(asks).toHaveLength(1)
    expect(asks[0]!.body).toMatchObject({ event: 'prompt', opens: true })
    expect(typeof asks[0]!.body.submitted_at).toBe('number')
  })
})

/** Whether `p` has settled, once what can run has run. */
async function settled(w: World, p: Promise<unknown>): Promise<boolean> {
  let done = false
  void p.then(() => { done = true }, () => { done = true })
  await w.clock.settle()
  return done
}

/** After a headless decision and the endpoint's first line: the endpoint was spawned
 *  `--headless`, and a turn's hooks report to it and its Stop is asked, as in any
 *  session. */
async function fullAfter($: E, w: World): Promise<void> {
  await turnStart($, 't1')
  await turnEnd($, 't1')
  w.answers['/ask/stop'] = { reason: 'report first' }
  expect((await $.classic.Stop({ stop_hook_active: false })).block).toBe('report first')
  expect((await permission($)).decision).toBeUndefined()
  expect(w.spawned).toEqual([HEADLESS_ARGV])
  expect(w.kinds().slice(0, 3)).toEqual(['session', 'turn.start', 'turn.complete'])
  expect(w.got.map(g => g.path)).toContain('/ask/stop')
}

describe('the non-interactive rule', () => {
  test('session.start first, interactive: spawned there, and SessionStart holds for nothing and asks', async ($: E, on) => {
    const w = world(on)
    w.answers['/ask/context'] = { context: 'ROSTER' }
    await start($)
    expect(w.spawned).toEqual([ROOT_ARGV])
    const r = sessionStart($)
    await w.clock.settle()
    expect(w.clock.now()).toBe(1_000)
    await w.hello()
    expect((await r).additionalContext).toEqual(['ROSTER'])
    expect(readies(w)).toEqual([READY])
    expect(w.spawned).toEqual([ROOT_ARGV])
  })

  test('session.start first, not interactive: spawned headless, SessionStart asks as on any start, later hooks report', async ($: E, on) => {
    const w = world(on)
    w.answers['/ask/context'] = { context: 'DUTY' }
    await startAs($, false)
    const r = sessionStart($)
    await w.hello({ guards: [] })
    expect((await r).additionalContext).toEqual(['DUTY'])
    expect(readies(w)).toEqual([READY_NOT_INTERACTIVE])
    await fullAfter($, w)
    expect(w.logs).toContain(NOT_INTERACTIVE)
  })

  test('the race: SessionStart first with no surface, session.start interactive inside the hold; one ready, from SessionStart', async ($: E, on) => {
    const w = world(on, { surfaces: [] })
    w.answers['/ask/context'] = { context: 'ROSTER' }
    const r = sessionStart($)
    await w.clock.advance(150)
    expect(w.spawned).toEqual([])
    await start($)
    expect(w.spawned).toEqual([ROOT_ARGV])
    expect(readies(w)).toEqual([])
    await w.hello()
    expect((await r).additionalContext).toEqual(['ROSTER'])
    expect(readies(w)).toEqual([READY])
    expect(w.spawned).toEqual([ROOT_ARGV])
    expect(w.logs).not.toContain(DROPPED)
    expect(w.clock.now()).toBe(1_150)
  })

  test('the -p order: SessionStart holds 1 s and passes with nothing, then session.start not interactive spawns headless and makes the late ready', async ($: E, on) => {
    const w = world(on)
    const r = sessionStart($)
    await w.clock.advance(999)
    expect(await settled(w, r)).toBe(false)
    await w.clock.advance(1)
    expect((await r).additionalContext ?? []).toEqual([])
    expect(w.spawned).toEqual([])
    const s = startAs($, false)
    await w.clock.settle()
    await w.hello({ guards: [] })
    await s
    expect(readies(w)).toEqual([LATE_READY_NOT_INTERACTIVE])
    await fullAfter($, w)
  })

  test('a missed hold: session.start interactive spawns and makes the ready itself, settling only after the ask', async ($: E, on) => {
    const w = world(on)
    let doneAtAsk: boolean | undefined
    let done = false
    w.answers['/ask/context'] = async () => {
      doneAtAsk = done
      return { context: 'ROSTER' }
    }
    const r = sessionStart($)
    await w.clock.advance(1_000)
    expect((await r).additionalContext ?? []).toEqual([])
    const s = start($)
    void s.then(() => { done = true })
    await w.clock.settle()
    expect(w.spawned).toEqual([ROOT_ARGV])
    expect(done).toBe(false)
    await w.hello()
    await s
    expect(readies(w)).toEqual([LATE_READY])
    expect(doneAtAsk).toBe(false)
    expect(w.logs).toContain(DROPPED)
  })

  test('surfaces do not decide: none and interactive is interactive', async ($: E, on) => {
    const w = world(on, { surfaces: [] })
    await start($)
    expect(w.spawned).toEqual([ROOT_ARGV])
  })

  test('surfaces do not decide: a terminal and not interactive is headless', async ($: E, on) => {
    const w = world(on, { surfaces: ['terminal'] })
    await startAs($, false)
    expect(w.spawned).toEqual([HEADLESS_ARGV])
  })

  for (const [name, carried, logged] of [['absent', undefined, 'nothing'], ['a string', 'yes', '"yes"'], ['null', null, 'null'], ['a number', 0, '0']] as const) {
    test(`isInteractive ${name} counts as interactive, and the runner says what session.start carried`, async ($: E, on) => {
      const w = world(on)
      if (carried === undefined) await $.session.start({ cwd: '/work', surface: 'terminal' })
      else await startAs($, carried)
      expect(w.spawned).toEqual([ROOT_ARGV])
      expect(w.logs).toContain(`moxi-turns: session.start carried no boolean isInteractive (${logged}); the session counts as interactive`)
    })
  }

  test('a boolean isInteractive logs no such line', async ($: E, on) => {
    const w = world(on)
    await start($)
    expect(w.logs.filter(l => l.includes('no boolean isInteractive'))).toEqual([])
  })

  // What session.start carried, the endpoint command it spawns, and what each ready adds.
  const CARRIED: [string, unknown, string[]][] = [
    ['true', true, ROOT_ARGV], ['false', false, HEADLESS_ARGV], ['"yes"', 'yes', ROOT_ARGV], ['nothing', undefined, ROOT_ARGV],
  ]
  for (const [name, carried, argv] of CARRIED) {
    const asCame = carried === undefined ? {} : { is_interactive: carried }
    const startWith = ($: E) => carried === undefined ? $.session.start({ cwd: '/work', surface: 'terminal' }) : startAs($, carried)
    const BARE = { event: 'ready', source: 'startup', session_id: 'S-1', transcript_path: '/p/S-1.jsonl' }
    const CLEARED = { ...BARE, source: 'clear', session_id: 'S-2', transcript_path: '/p/S-2.jsonl' }
    const noField = (w: World) => readies(w).every(body => !('is_interactive' in body))

    test(`isInteractive ${name}: the ready and the ready after a /clear carry it as it came, and the endpoint's arguments stay`, async ($: E, on) => {
      const w = world(on)
      await startWith($)
      expect(w.spawned).toEqual([argv])
      const r = sessionStart($)
      await w.hello({ guards: [] })
      await r
      await $.classic.SessionStart({ source: 'clear', session_id: 'S-2', transcript_path: '/p/S-2.jsonl' })
      expect(readies(w)).toEqual([{ ...BARE, ...asCame }, { ...CLEARED, ...asCame }])
      expect(noField(w)).toBe(carried === undefined)
      expect(w.spawned).toEqual([argv])
    })

    test(`isInteractive ${name}: the late ready carries it as it came`, async ($: E, on) => {
      const w = world(on)
      const r = sessionStart($)
      await w.clock.advance(1_000)
      await r
      const s = startWith($)
      await w.clock.settle()
      await w.hello({ guards: [] })
      await s
      expect(w.spawned).toEqual([argv])
      expect(readies(w)).toEqual([{ ...BARE, ...asCame, late: true }])
      expect(noField(w)).toBe(carried === undefined)
    })
  }

  test('the ask step is live after the race', async ($: E, on) => {
    const w = world(on)
    const r = sessionStart($)
    await w.clock.advance(150)
    await start($)
    await w.hello({ guards: [ASK_GUARD] })
    await r
    expect((await permission($)).decision).toEqual({ behavior: 'deny', message: 'nobody is there to ask' })
  })

  test('the ask step is live after a missed hold', async ($: E, on) => {
    const w = world(on)
    const r = sessionStart($)
    await w.clock.advance(1_000)
    await r
    const s = start($)
    await w.clock.settle()
    await w.hello({ guards: [ASK_GUARD] })
    await s
    expect((await permission($)).decision).toEqual({ behavior: 'deny', message: 'nobody is there to ask' })
  })

  test('in the -p order the ask goes to the headless table', async ($: E, on) => {
    const w = world(on)
    const r = sessionStart($)
    await w.clock.advance(1_000)
    await r
    const s = startAs($, false)
    await w.clock.settle()
    await w.hello({ guards: [ASK_GUARD] })
    await s
    expect((await permission($)).decision).toEqual({ behavior: 'deny', message: 'nobody is there to ask' })
    expect(readies(w)).toEqual([LATE_READY_NOT_INTERACTIVE])
  })

  test('a subagent\'s SessionStart never holds, even before the decision, and leaves nothing missed', async ($: E, on) => {
    const w = world(on)
    const r = await $.classic.SessionStart({ source: 'startup', session_id: 'S-1', agent_id: 'a1' })
    expect(w.clock.now()).toBe(1_000)
    expect(r.additionalContext ?? []).toEqual([])
    await start($)
    await w.hello()
    expect(readies(w)).toEqual([])
    expect(w.logs).not.toContain(DROPPED)
  })

  describe('the ordering rule: one ready ask in each interleaving', () => {
    test('the hold runs out, then session.start runs while SessionStart is still in flight: the ask is session.start\'s', async ($: E, on) => {
      const w = world(on)
      w.answers['/ask/context'] = { context: 'ROSTER' }
      let release = () => {}
      w.beneathSessionStart = new Promise<void>(resolve => { release = resolve })
      const r = sessionStart($)
      await w.clock.advance(1_000)
      expect(await settled(w, r)).toBe(false)
      const s = start($)
      await w.clock.settle()
      await w.hello()
      await s
      release()
      expect((await r).additionalContext ?? []).toEqual([])
      expect(readies(w)).toEqual([LATE_READY])
      expect(w.logs).toContain(DROPPED)
    })

    test('the decision and the hold\'s bound in one tick, the decision first: the ask is SessionStart\'s', async ($: E, on) => {
      const w = world(on)
      w.answers['/ask/context'] = { context: 'ROSTER' }
      // Registered before the hold's timer, so it runs first at the same instant.
      const s = w.clock.sleep(1_000).then(() => start($))
      const r = sessionStart($)
      await w.clock.advance(1_000)
      await s
      await w.hello()
      expect((await r).additionalContext).toEqual(['ROSTER'])
      expect(readies(w)).toEqual([READY])
      expect(w.logs).not.toContain(DROPPED)
    })

    test('the decision and the hold\'s bound in one tick, the bound first: the ask is session.start\'s', async ($: E, on) => {
      const w = world(on)
      w.answers['/ask/context'] = { context: 'ROSTER' }
      const r = sessionStart($)
      await w.clock.settle()
      // Registered after the hold's timer, so it runs second at the same instant.
      const s = w.clock.sleep(1_000).then(() => start($))
      await w.clock.advance(1_000)
      expect((await r).additionalContext ?? []).toEqual([])
      await w.clock.settle()
      await w.hello()
      await s
      expect(readies(w)).toEqual([LATE_READY])
      expect(w.logs).toContain(DROPPED)
    })
  })

  test('a not-interactive decision inside the hold: SessionStart resumes and makes the ready', async ($: E, on) => {
    const w = world(on)
    w.answers['/ask/context'] = { context: 'DUTY' }
    const r = sessionStart($)
    await w.clock.advance(150)
    await startAs($, false)
    expect(w.spawned).toEqual([HEADLESS_ARGV])
    await w.hello({ guards: [] })
    expect((await r).additionalContext).toEqual(['DUTY'])
    expect(w.clock.now()).toBe(1_150)
    expect(readies(w)).toEqual([READY_NOT_INTERACTIVE])
    expect(w.logs).not.toContain(DROPPED)
  })

  describe('the switch at the hold\'s entry, as shipped (on)', () => {
    const SDK = { CLAUDE_CODE_ENTRYPOINT: 'sdk-cli' }
    const SKIPPED = 'moxi-turns: SessionStart holds for no decision: CLAUDE_CODE_ENTRYPOINT is "sdk-cli"'

    test('an sdk- entrypoint: SessionStart passes at once with nothing; a not-interactive session.start spawns and posts nothing', async ($: E, on) => {
      const w = world(on, { env: SDK })
      const r = await sessionStart($)
      expect(w.clock.now()).toBe(1_000)
      expect(r.additionalContext ?? []).toEqual([])
      expect(w.logs).toContain(SKIPPED)
      const s = startAs($, false)
      await w.clock.settle()
      await w.hello({ guards: [] })
      await s
      expect(readies(w)).toEqual([LATE_READY_NOT_INTERACTIVE])
      await fullAfter($, w)
    })

    test('an sdk- entrypoint, then session.start interactive: the late ready, as after a missed hold', async ($: E, on) => {
      const w = world(on, { env: SDK })
      w.answers['/ask/context'] = { context: 'ROSTER' }
      expect((await sessionStart($)).additionalContext ?? []).toEqual([])
      expect(w.clock.now()).toBe(1_000)
      const s = start($)
      await w.clock.settle()
      expect(w.spawned).toEqual([ROOT_ARGV])
      await w.hello({ guards: [ASK_GUARD] })
      await s
      expect(readies(w)).toEqual([LATE_READY])
      expect(w.logs).toContain(DROPPED)
      expect((await permission($)).decision).toEqual({ behavior: 'deny', message: 'nobody is there to ask' })
    })

    test('the decision never reads the entrypoint: session.start interactive first, then SessionStart asks as on any start', async ($: E, on) => {
      const w = world(on, { env: SDK })
      w.answers['/ask/context'] = { context: 'ROSTER' }
      await start($)
      expect(w.spawned).toEqual([ROOT_ARGV])
      const r = sessionStart($)
      await w.hello()
      expect((await r).additionalContext).toEqual(['ROSTER'])
      expect(readies(w)).toEqual([READY])
      expect(w.logs).not.toContain(SKIPPED)
    })

    const holds: [string, { env?: Record<string, string>; envFails?: boolean }][] = [
      ['an entrypoint of cli', { env: { CLAUDE_CODE_ENTRYPOINT: 'cli' } }],
      ['no entrypoint', { env: {} }],
      ['an empty entrypoint', { env: { CLAUDE_CODE_ENTRYPOINT: '' } }],
      ['an env read that throws', { envFails: true }],
    ]
    for (const [name, options] of holds) {
      test(`${name}: SessionStart holds the full second`, async ($: E, on) => {
        const w = world(on, options)
        const r = sessionStart($)
        await w.clock.advance(999)
        expect(await settled(w, r)).toBe(false)
        await w.clock.advance(1)
        expect((await r).additionalContext ?? []).toEqual([])
        expect(w.logs.filter(l => l.includes('holds for no decision'))).toEqual([])
      })
    }

    test('skipsHold, switch on: only an entrypoint that starts with sdk-', () => {
      for (const v of ['sdk-cli', 'sdk-ts', 'sdk-py']) expect(skipsHold(v, { switchOn: true })).toBe(true)
      for (const v of ['cli', '', 'claude-sdk-cli', 'SDK-CLI', undefined]) expect(skipsHold(v, { switchOn: true })).toBe(false)
    })

    test('skipsHold, switch off: nothing skips, an sdk- entrypoint included', () => {
      for (const v of ['sdk-cli', 'sdk-ts', 'cli', '', undefined]) expect(skipsHold(v, { switchOn: false })).toBe(false)
    })
  })

  test('a missed hold whose endpoint cannot start: session.start waits for nothing and asks nothing', async ($: E, on) => {
    const w = world(on, { endpointJson: null })
    const r = sessionStart($)
    await w.clock.advance(1_000)
    await r
    await start($)
    expect(w.clock.now()).toBe(2_000)
    expect(w.spawned).toEqual([])
    expect(w.got).toEqual([])
    expect(w.logs).not.toContain(DROPPED)
  })

  test('an interactive start spawns the endpoint named in endpoint.json, at session.start', async ($: E, on) => {
    const w = world(on)
    await start($)
    expect(w.spawned).toEqual([ROOT_ARGV])
  })

  test('with endpoint.json missing nothing is spawned and SessionStart does not wait', async ($: E, on) => {
    const w = world(on, { endpointJson: null })
    await start($)
    await $.classic.SessionStart({ source: 'startup' })
    expect(w.spawned).toEqual([])
    expect(w.clock.now()).toBe(1_000)
  })

  test('endpoint.json naming a relative command spawns nothing', async ($: E, on) => {
    const w = world(on, { endpointJson: JSON.stringify({ argv: ['moxi-turns-endpoint'] }) })
    await start($)
    expect(w.spawned).toEqual([])
  })

  test('MOXI_TURNS_ENDPOINT set and absolute is the command, and a launch never reads endpoint.json', async ($: E, on) => {
    const w = world(on, { env: { MOXI_TURNS_ENDPOINT: LAUNCH_COMMAND, MOXI_TURNS_GUARDS_SEEN: '/state/turns/guards-seen.json' } })
    await start($)
    expect(w.spawned).toEqual([[LAUNCH_COMMAND, '--plugin-file', PLUGIN_FILE, ...PID_ARGS]])
    expect(w.reads.filter(p => p.endsWith('/endpoint.json'))).toEqual([])
  })

  test('MOXI_TURNS_ENDPOINT alone, with no endpoint.json, is enough', async ($: E, on) => {
    const w = world(on, { endpointJson: null, env: { MOXI_TURNS_ENDPOINT: LAUNCH_COMMAND } })
    await start($)
    expect(w.spawned).toEqual([[LAUNCH_COMMAND, '--plugin-file', PLUGIN_FILE, ...PID_ARGS]])
  })

  test('MOXI_TURNS_ENDPOINT set but not absolute spawns nothing, even with a good endpoint.json', async ($: E, on) => {
    const w = world(on, { env: { MOXI_TURNS_ENDPOINT: 'moxi-turns-endpoint', MOXI_TURNS_GUARDS_SEEN: '/state/turns/guards-seen.json' } })
    await start($)
    await $.classic.SessionStart({ source: 'startup' })
    expect(w.spawned).toEqual([])
    expect(w.reads.filter(p => p.endsWith('/endpoint.json'))).toEqual([])
    expect(w.clock.now()).toBe(1_000)
  })

  test('MOXI_TURNS_ENDPOINT set but empty spawns nothing', async ($: E, on) => {
    const w = world(on, { env: { MOXI_TURNS_ENDPOINT: '' } })
    await start($)
    expect(w.spawned).toEqual([])
  })

  test('MOXI_TURNS_ENDPOINT unset falls back to endpoint.json', async ($: E, on) => {
    const w = world(on)
    await start($)
    expect(w.spawned).toEqual([ROOT_ARGV])
    expect(w.reads.filter(p => p.endsWith('/endpoint.json')).length).toBe(1)
  })

  test('an env read that throws counts as unset, and endpoint.json is read', async ($: E, on) => {
    const w = world(on, { envFails: true })
    await start($)
    expect(w.spawned).toEqual([ROOT_ARGV])
    expect(w.reads.filter(p => p.endsWith('/endpoint.json')).length).toBe(1)
  })
})

describe('the report queue', () => {
  test('nothing is sent before the first line; attach goes first, then what waited, in order', async ($: E, on) => {
    const w = world(on)
    await start($)
    await turnStart($, 't1')
    await turnEnd($, 't1', 'answer', 'done.')
    expect(w.got).toEqual([])
    await w.hello()
    expect(w.kinds()).toEqual(['session', 'turn.start', 'turn.complete'])
    expect(w.reports()[0]).toEqual({ seq: 1, kind: 'session', session_id: 'S-1', mod_version: '0.3.26', can: RUNNER_CAN })
    expect(w.reports().map(r => r.seq)).toEqual([1, 2, 3])
    expect(w.reports()[2]).toEqual({ seq: 3, kind: 'turn.complete', turn_id: 't1', reason: 'answer', is_aborted: false, answer: 'done.' })
  })

  test('a turn-start hook waits at most 1 s for its report, and the report still lands after', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.answers['/report'] = 'hang'
    const pending = turnStart($, 't1')
    await w.clock.advance(999)
    let done = false
    void pending.then(() => { done = true })
    await w.clock.settle()
    expect(done).toBe(false)
    await w.clock.advance(1)
    await pending
    expect(done).toBe(true)
  })

  test('a report dropped after 5 tries owes even an empty ask set', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.answers['/report'] = 'fail'
    void turnStart($, 't1')
    await w.clock.advance(1000)
    const tries = w.reports().filter(r => r.kind === 'turn.start')
    expect(tries).toHaveLength(5)
    expect(w.kinds()).not.toContain('asks')
    w.answers['/report'] = {}
    await turnEnd($, 't1')
    await w.clock.settle()
    const [landed, resend] = w.reports().slice(1 + tries.length)
    expect(landed).toEqual(expect.objectContaining({ kind: 'turn.complete', seq: Number(tries[0]!.seq) + 1 }))
    expect(resend).toEqual({ kind: 'asks', seq: Number(landed!.seq) + 1, asks: [] })
  })
})

describe('main-loop turns only', () => {
  test('a subagent starting during an open main turn leaves it open and opens none; the main turn ends normally', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await $.turn.start({ text: 'look around', turnId: 'a-t1', agentId: 'a1' })
    // The main turn is still the open one when its Stop asks.
    await $.classic.Stop({ stop_hook_active: false, background_tasks: [], session_crons: [] })
    expect(w.got.find(g => g.path === '/ask/stop')?.body.turn_id).toBe('t1')
    await turnEnd($, 't1')
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'a-t1', reason: 'answer', agentId: 'a1' })
    expect(w.kinds()).toEqual(['session', 'turn.start', 'turn.complete'])
    expect(w.reports().slice(1)).toEqual([
      { seq: 2, kind: 'turn.start', turn_id: 't1', prompted: false },
      { seq: 3, kind: 'turn.complete', turn_id: 't1', reason: 'answer', is_aborted: false, answer: '' },
    ])
  })

  test('a subagent starting while idle opens no turn and does not stop a pending submit\'s bound', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.settle = () => new Promise(() => {})
    await w.line(submitLine('d1', 'hello'))
    await $.turn.start({ text: '', turnId: 'a-t1', agentId: 'a1' })
    await w.clock.advance(5_000)
    expect(w.kinds()).toEqual(['session', 'submit.bound'])
  })
})

describe('the context asks', () => {
  test('SessionStart waits for the first line, then hands back the listeners\' context', async ($: E, on) => {
    const w = world(on)
    await start($)
    w.answers['/ask/context'] = { context: 'ROSTER' }
    const r = $.classic.SessionStart({ source: 'startup', transcript_path: '/home/u/.claude/projects/p/S-1.jsonl' })
    await w.clock.advance(100)
    await w.hello()
    const out = await r
    expect(out.additionalContext).toEqual(['ROSTER'])
    expect(w.got.find(g => g.path === '/ask/context')?.body).toEqual({ event: 'ready', source: 'startup', session_id: expect.any(String), transcript_path: '/home/u/.claude/projects/p/S-1.jsonl', is_interactive: true, abandon_ms: 3000, wait_ms: 3000 })
  })

  test('SessionStart gives up on the first line after 2 s, 12 s on Windows', async ($: E, on) => {
    const w = world(on)
    await start($)
    const r = $.classic.SessionStart({ source: 'startup' })
    await w.clock.advance(HELLO_MS - 1)
    expect(await settled(w, r)).toBe(false)
    await w.clock.advance(1)
    const out = await r
    expect(out.additionalContext ?? []).toEqual([])
    expect(w.got).toEqual([])
  })

  test('a first line 9 s after SessionStart is taken on Windows, and not elsewhere', async ($: E, on) => {
    const w = world(on)
    await start($)
    w.answers['/ask/context'] = { context: 'ROSTER' }
    const r = $.classic.SessionStart({ source: 'startup' })
    await w.clock.advance(9000)
    await w.hello()
    expect((await r).additionalContext ?? []).toEqual(ON_WINDOWS ? ['ROSTER'] : [])
  })

  test('the first ready waits first_ready_wait_ms + 1 s, a later one listen_wait_ms + 1 s', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello({ first_ready_wait_ms: 6000 })
    w.answers['/ask/context'] = 'hang'
    const first = sessionStart($)
    await w.clock.advance(6999)
    expect(await settled(w, first)).toBe(false)
    await w.clock.advance(1)
    expect(await settled(w, first)).toBe(true)
    const second = sessionStart($)
    await w.clock.advance(2999)
    expect(await settled(w, second)).toBe(false)
    await w.clock.advance(1)
    expect(await settled(w, second)).toBe(true)
    const bounds = w.got.filter(g => g.path === '/ask/context' && g.body.event === 'ready').map(g => g.body.abandon_ms)
    expect(bounds).toEqual([7000, 3000])
  })

  for (const [name, extra, want] of [['with first_ready_wait_ms 6000', { first_ready_wait_ms: 6000 }, ['ROSTER']], ['with no first_ready_wait_ms', {}, []]] as const) {
    test(`the first ready answered at 3 s, ${name}: its context ${want.length ? 'comes' : 'does not come'}`, async ($: E, on) => {
      const w = world(on)
      await start($)
      await w.hello(extra)
      let answer: () => void = () => {}
      const answered = new Promise<void>(resolve => { answer = resolve })
      w.answers['/ask/context'] = async () => {
        await answered
        return { context: 'ROSTER' }
      }
      const r = sessionStart($)
      await w.clock.advance(3000)
      answer()
      await w.clock.settle()
      expect((await r).additionalContext ?? []).toEqual([...want])
    })
  }

  test('a late ready waits listen_wait_ms + 1 s and leaves the first ready\'s wait to the next', async ($: E, on) => {
    const w = world(on)
    const r = sessionStart($)
    await w.clock.advance(1_000)
    expect((await r).additionalContext ?? []).toEqual([])
    w.answers['/ask/context'] = 'hang'
    const s = start($)
    await w.clock.settle()
    await w.hello({ first_ready_wait_ms: 6000 })
    await w.clock.advance(2999)
    expect(await settled(w, s)).toBe(false)
    await w.clock.advance(1)
    expect(await settled(w, s)).toBe(true)
    expect(readies(w)).toEqual([LATE_READY])
    const next = sessionStart($)
    await w.clock.advance(6999)
    expect(await settled(w, next)).toBe(false)
    await w.clock.advance(1)
    expect(await settled(w, next)).toBe(true)
  })

  test('a context ask that misses listen_wait_ms + 1 s adds nothing', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.answers['/ask/context'] = 'hang'
    const r = $.classic.UserPromptSubmit({ prompt: 'hi' })
    await w.clock.advance(2999)
    let done = false
    void r.then(() => { done = true })
    await w.clock.settle()
    expect(done).toBe(false)
    await w.clock.advance(1)
    expect((await r).additionalContext ?? []).toEqual([])
  })

  test('a prompt ask waits the session\'s prompt bound + 1 s, a ready\'s listen_wait_ms + 1 s', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello({ prompt_wait_ms: 9000 })
    w.answers['/ask/context'] = 'hang'
    const r = $.classic.UserPromptSubmit({ prompt: 'hi' })
    let done = false
    void r.then(() => { done = true })
    await w.clock.advance(9999)
    await w.clock.settle()
    expect(done).toBe(false)
    await w.clock.advance(1)
    expect((await r).additionalContext ?? []).toEqual([])
    const ready = sessionStart($)
    let readyDone = false
    void ready.then(() => { readyDone = true })
    await w.clock.advance(2999)
    await w.clock.settle()
    expect(readies(w).length).toBe(1)
    expect(readyDone).toBe(false)
    await w.clock.advance(1)
    await w.clock.settle()
    expect(readyDone).toBe(true)
  })

  test('a prompt ask polls one context operation past the mod HTTP limit', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello({ prompt_wait_ms: 90000 })
    let polls = 0
    w.answers['/ask/context'] = body => {
      polls += 1
      if (polls < 3) return { ask: 7, pending: true }
      return { context: 'HELD' }
    }
    const out = await $.classic.UserPromptSubmit({ prompt: 'hi' })
    expect(out.additionalContext).toEqual(['HELD'])
    expect(w.got.filter(g => g.path === '/ask/context').map(g => g.body)).toEqual([
      { event: 'prompt', source: null, session_id: expect.any(String), text: 'hi', origin: null, opens: true, abandon_ms: 91000, wait_ms: 20000 },
      { ask: 7, wait_ms: 20000 },
      { ask: 7, wait_ms: 20000 },
    ])
  })

  test('a context poll abandoned at the outer bound is cancelled', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    let polls = 0
    w.answers['/ask/context'] = body => {
      if (body.cancel === true) return {}
      polls += 1
      if (polls === 1) return { ask: 7, pending: true }
      return new Promise(() => {})
    }
    const result = $.classic.UserPromptSubmit({ prompt: 'hi' })
    await w.clock.advance(3000)
    expect((await result).additionalContext ?? []).toEqual([])
    await w.clock.settle()
    expect(w.got.filter(g => g.path === '/ask/context').at(-1)?.body).toEqual({ ask: 7, cancel: true })
  })

  test('a prompt ask says whether it opens a turn or joins the running one', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.answers['/ask/context'] = { context: null }
    await $.classic.UserPromptSubmit({ prompt: 'idle' })
    await turnStart($, 't1')
    await $.classic.UserPromptSubmit({ prompt: 'mid-turn' })
    const asked = w.got.filter(g => g.path === '/ask/context' && g.body.event === 'prompt').map(g => [g.body.text, g.body.opens])
    expect(asked).toEqual([['idle', true], ['mid-turn', false]])
  })
})

describe('the Stop ask', () => {
  test('a reason from the endpoint holds the turn open', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    w.answers['/ask/stop'] = { reason: 'reply first' }
    const r = await $.classic.Stop({ stop_hook_active: false, background_tasks: [], session_crons: [] })
    expect(r.block).toBe('reply first')
    expect(w.got.find(g => g.path === '/ask/stop')?.body).toEqual({ turn_id: 't1', session_id: expect.any(String), stop_hook_active: false, task_types: [], crons: 0 })
  })

  test('an endpoint that does not answer within stop_wait_ms + 1 s lets the turn end', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.answers['/ask/stop'] = 'hang'
    const r = $.classic.Stop({ stop_hook_active: false })
    await w.clock.advance(3000)
    expect((await r).block).toBeUndefined()
  })
})

const N1 = 'a'.repeat(32)
const N2 = 'b'.repeat(32)
const submitLine = (delivery: string, text: string, nonce = N1, kind = 'deliver') => ({ op: 'submit', delivery, kind, text, nonce })
const closes = (w: World) => w.reports().filter(r => r.kind === 'submit.close')
const bounds = (w: World) => w.reports().filter(r => r.kind === 'submit.bound')

describe('the tie: one window per submit', () => {
  test('an idle submit: the nonce line, the path, its turn-start, then the close by resolve', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    expect(w.stateWrites).toContainEqual({ key: 'endpoint', value: { sock: SOCK } }) // at the first line
    w.settle = async () => {
      await turnStart($, 't1') // the prompt's own turn.start fires before the resolve
      return { text: 'x' }
    }
    const n = w.stateWrites.length
    await w.line(submitLine('d1', 'hello\nsecond line', N1, 'start'))
    expect(w.submits).toEqual([`moxi-turns-window: ${N1}\nhello\nsecond line`])
    // Again, before the submit; then the prompt's turn.start keeps its id.
    expect(w.stateWrites.slice(n)).toEqual([{ key: 'endpoint', value: { sock: SOCK } }, { key: 'session', value: { session_id: 'S-1', turn_id: 't1' } }])
    expect(w.kinds()).toEqual(['session', 'turn.start', 'submit.close'])
    expect(w.reports()[2]).toMatchObject({ delivery: 'd1', end: 'resolve', reason: null })
  })

  test("a submit the harness resolves while the prompt's turn.start hook still runs closes after its turn-start", async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    let started: Promise<unknown> = Promise.resolve()
    w.settle = async () => {
      started = turnStart($, 't1') // the hook starts, and the resolve comes before it returns
      return { text: 'x' }
    }
    await w.line(submitLine('d1', 'hello', N1, 'start'))
    await started
    expect(w.kinds()).toEqual(['session', 'turn.start', 'submit.close'])
    expect(w.reports()[2]).toMatchObject({ delivery: 'd1', end: 'resolve', reason: null })
  })

  test('a drop by the gate closes with the gate\'s reason; another plugin\'s drop reads dropped', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.settle = async () => ({ drop: 'moxi-turns-gate: the start was refused (stale-turn)' })
    await w.line(submitLine('d1', 'a', N1, 'start'))
    w.settle = async () => ({ drop: 'moxi-turns-gate: a moxi-turns prompt was dropped (gone)' })
    await w.line(submitLine('d2', 'b', N2))
    w.settle = async () => ({ drop: 'someone: no' })
    await w.line(submitLine('d3', 'c', 'c'.repeat(32)))
    expect(closes(w)).toMatchObject([
      { delivery: 'd1', end: 'drop', reason: 'stale-turn' },
      { delivery: 'd2', end: 'drop', reason: 'gone' },
      { delivery: 'd3', end: 'drop', reason: 'dropped' },
    ])
  })

  test('a rejected submit fails its window', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.settle = async () => { throw new Error('nope') }
    await w.line(submitLine('d1', 'a'))
    expect(closes(w)).toMatchObject([{ delivery: 'd1', end: 'fail' }])
  })

  test('with the gate not loaded nothing is submitted, a deliver or a start, and each closes as unsupported', async ($: E, on) => {
    const w = world(on, { gate: false })
    await attached($, w)
    await w.line(submitLine('d1', 'a', N1, 'start'))
    await w.line(submitLine('d2', 'b', N2))
    expect(w.submits).toEqual([])
    expect(closes(w)).toMatchObject([
      { delivery: 'd1', end: 'drop', reason: 'unsupported' },
      { delivery: 'd2', end: 'drop', reason: 'unsupported' },
    ])
  })

  test('a submit line with no nonce submits nothing and fails', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await w.line({ op: 'submit', delivery: 'd1', kind: 'deliver', text: 'a' })
    expect(w.submits).toEqual([])
    expect(closes(w)).toMatchObject([{ delivery: 'd1', end: 'fail' }])
  })

  test('the bound is a report: once at 5 s idle, not before; the settle is still reported after it', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    let resolve: (v: Record<string, unknown>) => void = () => {}
    w.settle = () => new Promise(r => { resolve = r })
    await w.line(submitLine('d1', 'a'))
    await w.clock.advance(4999)
    expect(bounds(w)).toEqual([])
    await w.clock.advance(1)
    expect(bounds(w)).toMatchObject([{ delivery: 'd1', reason: 'unsettled after 5000 ms with no turn open' }])
    expect(closes(w)).toEqual([])
    await w.clock.advance(20_000)
    expect(bounds(w).length).toBe(1)
    resolve({ drop: 'moxi-turns-gate: a late prompt was dropped (late)' }) // the dialog closed
    await w.clock.settle()
    expect(closes(w)).toMatchObject([{ delivery: 'd1', end: 'drop', reason: 'late' }])
  })

  test('the bound counts only idle time: stopped by a turn.start, from zero again at its turn.complete', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't0') // a turn runs: the submit queues behind it
    w.settle = () => new Promise(() => {})
    await w.line(submitLine('d1', 'a'))
    await w.clock.advance(20_000)
    expect(bounds(w)).toEqual([])
    await turnEnd($, 't0')
    await w.clock.advance(4999)
    expect(bounds(w)).toEqual([])
    await w.clock.advance(1)
    expect(bounds(w).length).toBe(1)
  })

  test('the bound is raised while turns\' UserPromptSubmit ask runs', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.answers['/ask/context'] = 'hang'
    w.settle = () => new Promise(() => {})
    await w.line(submitLine('d1', 'a'))
    await w.clock.advance(4000)
    void $.classic.UserPromptSubmit({ prompt: 'a' }) // the prompt is entering; its ask takes 3 s
    await w.clock.advance(2000) // 6 s from the call
    expect(bounds(w)).toEqual([])
    await w.clock.advance(1000) // the ask gave up; the bound starts again from zero
    await w.clock.advance(4999)
    expect(bounds(w)).toEqual([])
    await w.clock.advance(1)
    expect(bounds(w).length).toBe(1)
  })

  test('a new submit line while the last one is pending: the last reports its settle later, its bound no more', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    const pending: ((v: Record<string, unknown>) => void)[] = []
    w.settle = () => new Promise(r => { pending.push(r) })
    await w.line(submitLine('d1', 'same'))
    await w.clock.advance(5000) // d1's bound; the endpoint fails its window and hands d2
    await w.line(submitLine('d2', 'same', N2))
    expect(w.submits).toEqual([`moxi-turns-window: ${N1}\nsame`, `moxi-turns-window: ${N2}\nsame`])
    pending[0]?.({ drop: 'moxi-turns-gate: a late prompt was dropped (late)' })
    await w.clock.settle()
    await turnStart($, 't2')
    pending[1]?.({ text: 'same' })
    await w.clock.settle()
    expect(closes(w)).toMatchObject([
      { delivery: 'd1', end: 'drop', reason: 'late' },
      { delivery: 'd2', end: 'resolve' },
    ])
    expect(bounds(w)).toMatchObject([{ delivery: 'd1' }])
  })

  test('the endpoint\'s end closes the window, and nothing more is sent', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.settle = () => new Promise(() => {})
    await w.line(submitLine('d1', 'a'))
    const before = w.got.length
    await w.end()
    await w.clock.advance(10_000)
    await turnStart($, 't9')
    expect(w.got.length).toBe(before)
    expect(w.stateWrites).toContainEqual({ key: 'endpoint', value: null })
  })
})

describe('the other lines', () => {
  test('live: the entries of the list for the endpoint to judge and count, and the box, answered on /live', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.agents = [
      { id: 'a', type: 'Explore', description: 'look', status: 'running' },
      { id: 'b', type: 'fork', description: 'recall', status: 'waiting', parentId: 'a' },
      { id: 'c', type: 'teammate', description: 'mate', status: 'idle', teammateId: 'ann@crew' },
    ]
    w.box = 'half typed'
    await w.line({ op: 'live', ask: 7 })
    expect(w.got.find(g => g.path === '/live')?.body).toEqual({ ask: 7, agents: [
      { id: 'a', type: 'Explore', status: 'running' },
      { id: 'b', type: 'fork', status: 'waiting', parentId: 'a' },
      { id: 'c', type: 'teammate', status: 'idle', teammateId: 'ann@crew' },
    ], draft: true, box: 'draft' })
  })

  test('live: an unreadable box is sent as a draft with box null, told apart from a draft', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.promptFail = true
    await w.line({ op: 'live', ask: 9 })
    expect(w.got.find(g => g.path === '/live')?.body).toEqual({ ask: 9, agents: [], draft: true, box: null })
  })

  test('live: an unreadable subagent list is sent as null, never 0', async ($: E, on) => {
    const w = world(on)
    w.agentsFail = true
    await attached($, w)
    await w.line({ op: 'live', ask: 8 })
    expect(w.got.find(g => g.path === '/live')?.body).toEqual({ ask: 8, agents: null, draft: false, box: 'empty' })
  })

  test('agents: the list as the engine gives it, answered on /agents', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.agents = [
      { id: 'a', type: 'Explore', description: 'look', status: 'running', spawnedBy: 'p', name: 'n' },
      { id: 'b', type: 'teammate', description: 'mate', status: 'idle', teammateId: 'ann@crew', parentId: 'a' },
      { id: 'c', type: 'x', description: 'done', status: 'completed' },
    ]
    await w.line({ op: 'agents', ask: 3 })
    expect(w.got.find(g => g.path === '/agents')?.body).toEqual({
      ask: 3,
      entries: [
        { id: 'a', type: 'Explore', description: 'look', status: 'running' },
        { id: 'b', type: 'teammate', description: 'mate', status: 'idle', parentId: 'a', teammateId: 'ann@crew' },
        { id: 'c', type: 'x', description: 'done', status: 'completed' },
      ],
    })
  })

  test('agents: an unreadable list is sent as null, never empty', async ($: E, on) => {
    const w = world(on)
    w.agentsFail = true
    await attached($, w)
    await w.line({ op: 'agents', ask: 4 })
    expect(w.got.find(g => g.path === '/agents')?.body).toEqual({ ask: 4, entries: null })
  })

  test('append: a steer is a user row, reported', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await w.line({ op: 'append', delivery: 'd3', text: 'also this' })
    expect(w.kinds()).not.toContain('append.failed')
    expect(w.reports().find(r => r.kind === 'append.done')).toEqual({ seq: 3, kind: 'append.done', delivery: 'd3' })
  })

  test('command: marked for the gate, run, and reported with the session id', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await w.line({ op: 'command', request: 'r1', name: 'clear' })
    expect(w.commands).toEqual(['clear'])
    expect(w.stateWrites).toContainEqual({ key: 'command', value: { request: 'r1', name: 'clear', sock: SOCK } })
    expect(w.reports().find(r => r.kind === 'command.done')).toEqual({ seq: 2, kind: 'command.done', request: 'r1', state: 'ran', reason: null, new_session_id: 'S-1' })
  })

  test('command: with the gate not loaded nothing runs, and it reads unsupported', async ($: E, on) => {
    const w = world(on, { gate: false })
    await attached($, w)
    await w.line({ op: 'command', request: 'r1', name: 'exit' })
    expect(w.commands).toEqual([])
    expect(w.reports().find(r => r.kind === 'command.done')).toMatchObject({ request: 'r1', state: 'refused', reason: 'unsupported' })
  })

  for (const source of ['clear', 'resume', 'compact', 'startup']) {
    test(`a SessionStart (${source}) writes the mod.sock path again`, async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      const n = w.stateWrites.length
      await $.classic.SessionStart({ source })
      expect(w.stateWrites.slice(n)).toContainEqual({ key: 'endpoint', value: { sock: SOCK } })
    })
  }
})

describe('the session record: the transcript path kept across a reload', () => {
  const RECORD = { session_id: 'S-1', transcript_path: '/p/S-1.jsonl' }
  const session = (w: World) => w.reports().find(r => r.kind === 'session')

  test('a ready keeps its transcript path in the session record', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await sessionStart($)
    expect(w.stateWrites).toContainEqual({ key: 'session', value: RECORD })
    // A fresh start has nothing kept yet, so its session report names no path.
    expect(session(w)).toEqual({ seq: 1, kind: 'session', session_id: 'S-1', mod_version: '0.3.26', can: RUNNER_CAN })
  })

  test("a clear's ready keeps the new session's path in place of the old", async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await sessionStart($)
    await $.classic.SessionStart({ source: 'clear', session_id: 'S-2', transcript_path: '/p/S-2.jsonl' })
    const kept = w.stateWrites.filter(s => s.key === 'session').map(s => s.value)
    expect(kept).toEqual([RECORD, { session_id: 'S-2', transcript_path: '/p/S-2.jsonl' }])
  })

  test('a ready with no transcript path keeps nothing', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await $.classic.SessionStart({ source: 'startup', session_id: 'S-1', transcript_path: '' })
    expect(w.stateWrites.filter(s => s.key === 'session')).toEqual([])
  })

  test('loaded again in a running session: the session report carries the kept path, with no SessionStart', async ($: E, on) => {
    const w = world(on)
    w.keptSession = RECORD
    await attached($, w)
    expect(session(w)).toEqual({ seq: 1, kind: 'session', session_id: 'S-1', mod_version: '0.3.26', can: RUNNER_CAN, transcript_path: '/p/S-1.jsonl' })
    expect(readies(w)).toEqual([])
  })

  test("a ready replaces only its own field: the record's other fields stay", async ($: E, on) => {
    const w = world(on)
    w.keptSession = { session_id: 'S-1', carried: 'x', transcript_path: '/p/old.jsonl' }
    await attached($, w)
    await sessionStart($)
    expect(w.stateWrites.filter(s => s.key === 'session').map(s => s.value)).toEqual([
      { session_id: 'S-1', carried: 'x', transcript_path: '/p/S-1.jsonl' }])
  })

  test("a ready of another session starts the record over: nothing of the old one carries", async ($: E, on) => {
    const w = world(on)
    w.keptSession = { session_id: 'S-0', carried: 'x', transcript_path: '/p/S-0.jsonl' }
    await attached($, w)
    await sessionStart($)
    expect(w.stateWrites.filter(s => s.key === 'session').map(s => s.value)).toEqual([RECORD])
  })

  test('a kept record of another session adds no path', async ($: E, on) => {
    const w = world(on)
    w.keptSession = { session_id: 'S-0', transcript_path: '/p/S-0.jsonl' }
    await attached($, w)
    expect(session(w)).not.toHaveProperty('transcript_path')
  })
})

describe('the session record: the open turn carried across a reload', () => {
  const session = (w: World) => w.reports().find(r => r.kind === 'session')
  const kept = (w: World) => w.stateWrites.filter(s => s.key === 'session').map(s => s.value)
  const uncarried = (w: World) => w.reports().filter(r => r.kind === 'turn.uncarried')

  test("a turn.start writes its id and the session id before its hook returns, into a record with no session id too", async ($: E, on) => {
    const w = world(on)
    w.keptSession = { transcript_path: '/p/old.jsonl' }
    await attached($, w)
    await turnStart($, 'T1')
    expect(kept(w)).toEqual([{ session_id: 'S-1', turn_id: 'T1' }])
    expect(w.kinds()).toEqual(['session', 'turn.start'])
  })

  test('a turn.complete clears the id before its report', async ($: E, on) => {
    const w = world(on)
    let atReport: unknown[] = []
    w.answers['/report'] = async body => {
      if (body.kind === 'turn.complete') atReport = kept(w)
      return {}
    }
    await attached($, w)
    await turnStart($, 'T1')
    await turnEnd($, 'T1')
    expect(atReport).toEqual([{ session_id: 'S-1', turn_id: 'T1' }, { session_id: 'S-1', turn_id: null }])
  })

  test('a ready inside a turn keeps its id, even when the record was emptied', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 'T1')
    w.keptSession = null
    await sessionStart($)
    expect(kept(w).at(-1)).toEqual({ session_id: 'S-1', transcript_path: '/p/S-1.jsonl', turn_id: 'T1' })
  })

  test("loaded again mid-turn: the turn is open and the session report carries its id", async ($: E, on) => {
    const w = world(on)
    w.keptSession = { session_id: 'S-1', turn_id: 'T1' }
    await attached($, w)
    expect(session(w)).toEqual({ seq: 1, kind: 'session', session_id: 'S-1', mod_version: '0.3.26', can: RUNNER_CAN, turn_id: 'T1' })
    // The carried turn is the runner's open turn: a typed prompt does not open one.
    await $.classic.UserPromptSubmit({ session_id: 'S-1', prompt: 'hi' })
    expect(w.got.find(g => g.body.event === 'prompt')?.body.opens).toBe(false)
  })

  for (const [what, record] of [["another session's record", { session_id: 'S-0', turn_id: 'T1' }], ['a record whose turn completed', { session_id: 'S-1', turn_id: null }]] as const) {
    test(`${what} carries nothing`, async ($: E, on) => {
      const w = world(on)
      w.keptSession = record
      await attached($, w)
      expect(session(w)).not.toHaveProperty('turn_id')
    })
  }

  test('the re-check reports turn.uncarried when the id was cleared after the read', async ($: E, on) => {
    const w = world(on)
    w.keptSession = { session_id: 'S-1', turn_id: 'T1' }
    await attached($, w)
    w.keptSession = { session_id: 'S-1', turn_id: null }     // an old copy's late clear
    await w.clock.advance(1999)
    expect(uncarried(w)).toEqual([])
    await w.clock.advance(1)
    expect(uncarried(w)).toEqual([{ seq: 2, kind: 'turn.uncarried', turn_id: 'T1' }])
  })

  test('the re-check reports nothing while the record holds the id', async ($: E, on) => {
    const w = world(on)
    w.keptSession = { session_id: 'S-1', turn_id: 'T1' }
    await attached($, w)
    await w.clock.advance(2000)
    expect(uncarried(w)).toEqual([])
  })

  test('the re-check reports nothing once the carried turn completed', async ($: E, on) => {
    const w = world(on)
    w.keptSession = { session_id: 'S-1', turn_id: 'T1' }
    await attached($, w)
    await turnEnd($, 'T1')
    w.keptSession = { session_id: 'S-1', turn_id: null }
    await w.clock.advance(2000)
    expect(uncarried(w)).toEqual([])
  })
})

describe('hook times', () => {
  test('a hook times its own work, not what runs behind next, and the samples go out a minute on', async ($: E, on) => {
    const w = world(on, { spinMs: 80 })
    await attached($, w)
    await turnStart($, 't1')
    await turnEnd($, 't1')
    const sent = () => w.got.filter(g => g.path === '/hook-times')
    expect(sent()).toEqual([])
    await w.clock.advance(60_000)
    expect(sent().length).toBe(1)
    const samples = sent()[0]!.body.samples as { event: string; ms: number }[]
    const events = samples.map(x => x.event)
    expect(events).toContain('session.start')
    expect(events).toContain('turn.start')
    expect(events).toContain('turn.complete')
    expect(samples.find(x => x.event === 'turn.start')!.ms).toBeLessThan(80)
    expect(w.kinds()).toEqual(['session', 'turn.start', 'turn.complete'])
  })

  test('samples are dropped, not sent, once the endpoint has ended', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await w.end()
    await w.clock.advance(60_000)
    expect(w.got.filter(g => g.path === '/hook-times')).toEqual([])
  })
})

describe('compact and the shell stop', () => {
  const shell = (id: string) => ({ id, type: 'shell', status: 'running', description: id, command: 'sleep 600' })
  const monitor = (id: string) => ({ id, type: 'monitor', status: 'running', description: id })
  const subagent = (id: string) => ({ id, type: 'subagent', status: 'running', description: id })
  const stop = ($: E, tasks: unknown[], agent?: string) =>
    $.classic.Stop({ stop_hook_active: false, background_tasks: tasks, ...(agent === undefined ? {} : { agent_id: agent }) })
  const subagentStop = ($: E, tasks: unknown[], agent = 'a1') =>
    $.classic.SubagentStop({ stop_hook_active: false, agent_id: agent, agent_type: 'general', agent_transcript_path: '', last_assistant_message: '', background_tasks: tasks })
  const done = (w: World) => w.reports().filter(r => r.kind === 'command.done')
  type Shells = { stopped: string[], left: unknown[], complete: boolean }
  const shellsOf = (w: World) => done(w).at(-1)?.shells as Shells | undefined
  const UNLISTED = { id: null, why: 'unlisted' }
  async function command(w: World, name: string, stopShells = true, request = 'r1') {
    await w.line({ op: 'command', request, name, stop_shells: stopShells })
  }
  /** A tool call the test holds open; `end()` lets it finish. */
  function hold($: E, w: World, key: string, agentId?: string) {
    const call = $.tool.call({ tool: 'Bash', command: `hold:${key}`, ...(agentId === undefined ? {} : { agentId }) })
    return {
      call,
      async end() {
        w.holds[`hold:${key}`]!()
        await call
        await w.clock.settle()
      },
    }
  }

  test('compact runs as clear does, and without stop_shells reports no shells', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await command(w, 'compact', false)
    expect(w.commands).toEqual(['compact'])
    expect(w.stateWrites).toContainEqual({ key: 'command', value: { request: 'r1', name: 'compact', sock: SOCK } })
    expect(done(w)).toEqual([{ seq: 2, kind: 'command.done', request: 'r1', state: 'ran', reason: null, new_session_id: 'S-1' }])
    expect(w.stopCalls).toEqual([])
  })

  test('a vouched list: each shell and Monitor is checked, then stopped after the command, by the runner itself', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await stop($, [shell('s1'), monitor('m1'), subagent('a1'), { id: 'w1', type: 'workflow', status: 'running', description: '' }])
    await command(w, 'clear')
    expect(w.order).toEqual(['run clear', 'stop s1', 'stop m1'])
    expect(w.stopCalls.map(c => c.origin)).toEqual(['moxi-turns', 'moxi-turns'])
    expect(done(w)).toEqual([{ seq: 2, kind: 'command.done', request: 'r1', state: 'ran', reason: null, new_session_id: 'S-1', shells: { stopped: ['s1', 'm1'], left: [], complete: true } }])
    // The runner's own TaskStop calls set no mark: a second command still vouches.
    await command(w, 'compact', true, 'r2')
    expect(shellsOf(w)).toEqual({ stopped: ['s1', 'm1'], left: [], complete: true })
  })

  test('a vouched empty list stops nothing and reads complete', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await stop($, [subagent('a1')])
    await command(w, 'compact')
    expect(w.commands).toEqual(['compact'])
    expect(shellsOf(w)).toEqual({ stopped: [], left: [], complete: true })
  })

  for (const verdict of ['ask', 'deny']) {
    test(`a TaskStop check answering ${verdict} refuses unsupported and runs nothing`, async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await stop($, [shell('s1'), shell('s2')])
      w.checks.s2 = verdict
      await command(w, 'clear')
      expect(w.commands).toEqual([])
      expect(w.stopCalls).toEqual([])
      expect(done(w)).toEqual([{ seq: 2, kind: 'command.done', request: 'r1', state: 'refused', reason: 'unsupported', new_session_id: null }])
    })
  }

  test('nothing is stopped when the gate withdraws the command or it fails', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await stop($, [shell('s1')])
    w.commandAnswer = async name => ({ text: `moxi-turns-gate: /${name} was refused (busy-turn)` })
    await command(w, 'clear')
    w.commandAnswer = async () => { throw new Error('no compaction') }
    await command(w, 'compact', true, 'r2')
    expect(w.stopCalls).toEqual([])
    expect(done(w).map(d => [d.state, d.reason, 'shells' in d])).toEqual([['refused', 'busy-turn', false], ['failed', expect.any(String), false]])
  })

  test('a stop not back within 10 s is left timeout; a deny, an error and an ended task read as such', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await stop($, [shell('s1'), shell('s2'), shell('s3'), shell('s4'), monitor('m1')])
    w.stops.s1 = 'hang'                                   // a hook's dialog holds it open
    w.stops.s2 = { deny: 'not now' }
    w.stops.s3 = { isError: true, text: 'Task s3 is not running (status: completed)', result: 'x' }
    w.stops.s4 = { isError: true, text: 'No task found with ID: s4', result: 'x' }
    const line = command(w, 'compact')
    await w.clock.advance(9_999)
    expect(done(w)).toEqual([])
    await w.clock.advance(1)
    await line
    expect(shellsOf(w)).toEqual({
      stopped: ['m1'],
      left: [{ id: 's1', why: 'timeout' }, { id: 's2', why: 'denied' }, { id: 's4', why: 'No task found with ID: s4' }],
      complete: true,
    })
  })

  test('with stop_after_clear off a clear stops nothing and names each listed shell', async ($: E, on) => {
    const w = world(on)
    await start($)
    await w.hello({ stop_after_clear: false })
    await stop($, [shell('s1'), monitor('m1')])
    await command(w, 'clear')
    expect(w.stopCalls).toEqual([])
    expect(shellsOf(w)).toEqual({ stopped: [], left: [{ id: 's1', why: 'not-stopped-after-clear' }, { id: 'm1', why: 'not-stopped-after-clear' }], complete: true })
    await command(w, 'compact', true, 'r2')                // a compaction still stops them
    expect(w.stopCalls.map(c => c.taskId)).toEqual(['s1', 'm1'])
  })

  describe('a list turns cannot vouch for is reported, never read as empty', () => {
    test('a fresh runner with no Stop seen', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await command(w, 'clear')
      expect(shellsOf(w)).toEqual({ stopped: [], left: [UNLISTED], complete: false })
    })

    test('a turn with a tool call that ends with no Stop (an interrupt)', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await stop($, [shell('s1')])
      await turnStart($, 't1')
      await $.tool.call({ tool: 'Bash', command: 'ls' })
      await turnEnd($, 't1', 'aborted')
      await command(w, 'clear')
      expect(shellsOf(w)).toEqual({ stopped: ['s1'], left: [UNLISTED], complete: false })
    })

    test('a Stop that blocks, then more tool calls with no second Stop', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await turnStart($, 't1')
      w.answers['/ask/stop'] = { reason: 'reply first' }
      expect((await stop($, [shell('s1')])).block).toBe('reply first')
      await $.tool.call({ tool: 'Bash', command: 'run_in_background' })
      await command(w, 'compact')
      expect(shellsOf(w)).toEqual({ stopped: ['s1'], left: [UNLISTED], complete: false })
    })

    test('a subagent\'s call after the main turn\'s Stop, with no SubagentStop', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await stop($, [shell('s1')])
      await $.tool.call({ tool: 'Bash', command: 'ls', agentId: 'a1' })
      await command(w, 'clear')
      expect(shellsOf(w)?.complete).toBe(false)
      // Its SubagentStop, with nothing in flight, vouches again.
      await subagentStop($, [shell('s1'), shell('s2')])
      await command(w, 'compact', true, 'r2')
      expect(shellsOf(w)).toEqual({ stopped: ['s1', 's2'], left: [], complete: true })
    })

    test('a Stop seen while another loop\'s call is in flight clears nothing; a later one does', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await stop($, [shell('s1')])
      const h = hold($, w, 'sub', 'a1')
      await w.clock.settle()
      await stop($, [shell('s1'), shell('s2')])            // a1's call can still start a shell
      await command(w, 'clear')
      expect(shellsOf(w)).toEqual({ stopped: ['s1'], left: [UNLISTED], complete: false })
      await h.end()
      await stop($, [shell('s3')])
      await command(w, 'compact', true, 'r2')
      expect(shellsOf(w)).toEqual({ stopped: ['s3'], left: [], complete: true })
    })

    test('a ! command moved to the background marks the list; a later Stop with no call in flight clears it', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await stop($, [shell('s1')])
      // Ctrl+B on `! sleep 1600`: no tool call, only its three rows.
      await commandRow($, '<local-command-caveat>The command below was run directly in Claude Code</local-command-caveat>')
      await commandRow($, '<bash-input>sleep 1600</bash-input>')
      await commandRow($, '<bash-stdout>Command was manually backgrounded by user with ID: b1</bash-stdout>')
      await command(w, 'clear')
      expect(shellsOf(w)).toEqual({ stopped: ['s1'], left: [UNLISTED], complete: false })
      await stop($, [shell('b1')])
      await command(w, 'compact', true, 'r2')
      expect(shellsOf(w)).toEqual({ stopped: ['b1'], left: [], complete: true })
    })

    test('any command row marks the list, one of a slash command too', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await stop($, [shell('s1')])
      await commandRow($, '<command-name>/context</command-name>')
      await command(w, 'clear')
      expect(shellsOf(w)?.complete).toBe(false)
    })

    test('the rows of the runner\'s own command mark nothing, but a ! command\'s row among them does', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await stop($, [shell('s1')])
      // The engine appends a slash command's rows as it runs.
      let rows: string[] = ['<command-name>/compact</command-name>', '<local-command-stdout>Compacted</local-command-stdout>']
      w.commandAnswer = async name => {
        for (const text of rows) await commandRow($, text)
        return { text: `ran ${name}` }
      }
      await command(w, 'compact')
      expect(shellsOf(w)).toEqual({ stopped: ['s1'], left: [], complete: true })
      // Once the command is done, a row marks again.
      rows = []
      await commandRow($, '<command-name>/context</command-name>')
      await command(w, 'compact', true, 'r2')
      expect(shellsOf(w)?.complete).toBe(false)
      await stop($, [shell('s1')])
      rows = ['<bash-input>sleep 1600</bash-input>']
      await command(w, 'compact', true, 'r3')
      expect(shellsOf(w)).toEqual({ stopped: ['s1'], left: [UNLISTED], complete: false })
    })

    test('a turn with no tool call keeps the list vouched for', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await stop($, [shell('s1')])
      await turnStart($, 't2')
      await turnEnd($, 't2', 'aborted')
      await command(w, 'clear')
      expect(shellsOf(w)).toEqual({ stopped: ['s1'], left: [], complete: true })
    })

    test('a later Stop with nothing in flight clears the mark, an agent\'s Stop too', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await $.tool.call({ tool: 'Bash', command: 'ls' })
      await stop($, [monitor('m1')], 'a1')
      await command(w, 'compact')
      expect(shellsOf(w)).toEqual({ stopped: ['m1'], left: [], complete: true })
    })

    test('an aborted turn drops the main loop\'s stuck call, never another loop\'s', async ($: E, on) => {
      const w = world(on)
      await attached($, w)
      await turnStart($, 't1')
      const main = hold($, w, 'main')                         // stays held across the abort
      const sub = hold($, w, 'sub', 'a1')
      await w.clock.settle()
      await turnEnd($, 't1', 'aborted')                      // the person's interrupt
      await stop($, [shell('s1')])                           // a1's call is still in flight
      await command(w, 'clear')
      expect(shellsOf(w)?.complete).toBe(false)
      await sub.end()
      await stop($, [shell('s1')])
      await command(w, 'compact', true, 'r2')
      expect(shellsOf(w)).toEqual({ stopped: ['s1'], left: [], complete: true })
      await main.end()
    })
  })

  test('the tool.call hook passes the call on and times only its own work', async ($: E, on) => {
    const w = world(on, { spinMs: 80 })
    await attached($, w)
    const r = await $.tool.call({ tool: 'Bash', command: 'ls' })
    expect(r.text).toBe('ok')
    expect(w.toolCalls).toEqual([{ tool: 'Bash', origin: 'engine' }])
    await w.clock.advance(60_000)
    const samples = w.got.filter(g => g.path === '/hook-times').flatMap(g => g.body.samples as { event: string; ms: number }[])
    const call = samples.find(x => x.event === 'tool.call')
    expect(call).toBeDefined()
    expect(call!.ms).toBeLessThan(80)
  })
})

describe('the held note', () => {
  const note = (text: string) => ({ role: 'user', content: [{ type: 'text', text: `<system-reminder>\nNote from the moxi-turns plugin, not from the user:\n${text}\n</system-reminder>` }] })
  const answer = (text: string) => ({ role: 'assistant', content: [{ type: 'text', text }] })
  const ask = { role: 'user', content: [{ type: 'text', text: 'write an essay' }] }

  test('a steer no request carried is reported held, ahead of the turn.complete', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await w.line({ op: 'append', delivery: 'd1', text: 'the word is KIWI' })
    // The turn's last answer went out before the note: Claude Code holds it after the answer.
    w.messages = [ask, answer('the essay'), note('the word is KIWI')]
    await turnEnd($, 't1')
    expect(w.kinds().slice(1)).toEqual(['turn.start', 'append.done', 'append.held', 'turn.complete'])
    expect(w.reports().find(r => r.kind === 'append.held')).toMatchObject({ delivery: 'd1' })
    expect(w.logs).toContain('moxi-turns: steer d1 was carried by no request of turn t1; it is held')
  })

  test('a steer a request carried is not held: the turn ends as before', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await w.line({ op: 'append', delivery: 'd1', text: 'the word is FIG' })
    // Sent beside a tool result, before the turn's last answer.
    w.messages = [ask, answer('calling a tool'), note('the word is FIG'), answer('done: FIG')]
    await turnEnd($, 't1')
    expect(w.kinds().slice(1)).toEqual(['turn.start', 'append.done', 'turn.complete'])
  })

  test('only the steers left after the last answer are held, each once', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await w.line({ op: 'append', delivery: 'd1', text: 'first note' })
    await w.line({ op: 'append', delivery: 'd2', text: 'second note' })
    w.messages = [ask, note('first note'), answer('done'), note('second note')]
    await turnEnd($, 't1')
    expect(w.reports().filter(r => r.kind === 'append.held').map(r => r.delivery)).toEqual(['d2'])
    // The next turn starts with no steer of its own: nothing more is held at its end.
    await turnStart($, 't2')
    await turnEnd($, 't2')
    expect(w.reports().filter(r => r.kind === 'append.held')).toHaveLength(1)
  })

  test('a turn with no steer reads no messages', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await turnEnd($, 't1')
    expect(w.messageReads).toBe(0)
    expect(w.kinds()).not.toContain('append.held')
  })

  test('messages that cannot be read hold nothing, and the turn still ends', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await w.line({ op: 'append', delivery: 'd1', text: 'a note' })
    w.messages = null
    await turnEnd($, 't1')
    expect(w.kinds().slice(1)).toEqual(['turn.start', 'append.done', 'turn.complete'])
    expect(w.logs.some(l => l.startsWith('moxi-turns: the messages were not read, so no steer reads held'))).toBe(true)
  })

  test('an append that resolves with no turn open is held in place of done', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await turnEnd($, 't1')
    await w.line({ op: 'append', delivery: 'd1', text: 'late note' })
    expect(w.kinds().slice(1)).toEqual(['turn.start', 'turn.complete', 'append.held'])
  })

  test('a subagent\'s turn.complete holds nothing of the main turn', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await w.line({ op: 'append', delivery: 'd1', text: 'a note' })
    w.messages = [ask, answer('the essay'), note('a note')]
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'a1', reason: 'answer', agentId: 'sub-1' })
    expect(w.kinds()).not.toContain('append.held')
    await turnEnd($, 't1')
    expect(w.kinds().slice(1)).toEqual(['turn.start', 'append.done', 'append.held', 'turn.complete'])
  })
})

describe('a held steer\'s submit', () => {
  const note = (text: string) => ({ role: 'user', content: [{ type: 'text', text: `<system-reminder>\nNote from the moxi-turns plugin, not from the user:\n${text}\n</system-reminder>` }] })
  const answer = (text: string) => ({ role: 'assistant', content: [{ type: 'text', text }] })
  const ask = (text: string) => ({ role: 'user', content: [{ type: 'text', text }] })
  const POINTER = 'a note came with this prompt'
  const heldLine = (delivery: string, text: string, nonce = N1) => ({ ...submitLine(delivery, POINTER, nonce), note: text })

  test('a note still held: the pointer is submitted, and the note comes beside it', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.messages = [ask('write an essay'), answer('the essay'), note('the word is KIWI')]
    await w.line(heldLine('d1', 'the word is KIWI'))
    expect(w.submits).toEqual([`moxi-turns-window: ${N1}\n${POINTER}`])
    expect(closes(w)).toMatchObject([{ delivery: 'd1', end: 'resolve' }])
  })

  test('a note another request carried: nothing is submitted, and the window closes carried', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    // The person's prompt went first and carried the note; its answer came after.
    w.messages = [ask('write an essay'), answer('the essay'), note('the word is FIG'), ask('and now?'), answer('FIG, noted')]
    await w.line(heldLine('d1', 'the word is FIG'))
    expect(w.submits).toEqual([])
    expect(closes(w)).toEqual([{ seq: 2, kind: 'submit.close', delivery: 'd1', end: 'carried', reason: null }])
    expect(w.logs).toContain('moxi-turns: held steer d1 needs no turn of its own: another request carried its note')
  })

  test('a note still trailing while a main turn is open: that turn carries it, so nothing is submitted', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't2')
    w.messages = [answer('the essay'), note('the word is PEAR'), ask('typed meanwhile')]
    await w.line(heldLine('d1', 'the word is PEAR'))
    expect(w.submits).toEqual([])
    expect(closes(w)).toMatchObject([{ delivery: 'd1', end: 'carried' }])
  })

  test('a note a /clear or compaction dropped: its text is the prompt, once', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.messages = [ask('a summary of the conversation so far')]
    await w.line(heldLine('d1', 'the word is MANGO'))
    expect(w.submits).toEqual([`moxi-turns-window: ${N1}\nthe word is MANGO`])
    expect(closes(w)).toMatchObject([{ delivery: 'd1', end: 'resolve' }])
    expect(w.logs).toContain('moxi-turns: held steer d1\'s note is gone from the messages; its text is the prompt')
  })

  test('messages that cannot be read: the note\'s text is the prompt, so it is never lost', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.messages = null
    await w.line(heldLine('d1', 'the word is LIME'))
    expect(w.submits).toEqual([`moxi-turns-window: ${N1}\nthe word is LIME`])
  })

  test('a submit with no note reads no messages', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await w.line(submitLine('d1', 'plain'))
    expect(w.messageReads).toBe(0)
  })

  /** The pointer submitted for `d1`, with its note still held, then its turn `t2` started. */
  async function pointedTurn($: E, w: World, text: string): Promise<void> {
    await attached($, w)
    w.messages = [ask('write an essay'), answer('the essay'), note(text)]
    await w.line(heldLine('d1', text))
    expect(w.submits).toEqual([`moxi-turns-window: ${N1}\n${POINTER}`])
    await turnStart($, 't2')
  }
  const heldAgain = (w: World) => w.reports().filter(r => r.kind === 'append.held').map(r => r.delivery)

  test('the pointer\'s turn whose request carried the note: nothing more', async ($: E, on) => {
    const w = world(on)
    await pointedTurn($, w, 'the word is KIWI')
    w.messages = [ask('write an essay'), answer('the essay'), note('the word is KIWI'), ask(POINTER), answer('KIWI')]
    await turnEnd($, 't2')
    expect(heldAgain(w)).toEqual([])
    expect(w.kinds().slice(-1)).toEqual(['turn.complete'])
  })

  test('the pointer\'s turn whose requests never carried the note: held again, ahead of its end', async ($: E, on) => {
    const w = world(on)
    await pointedTurn($, w, 'the word is PLUM')
    // A compaction inside the turn's first request dropped the note.
    w.messages = [ask('a summary of the conversation so far'), ask(POINTER), answer('which note?')]
    await turnEnd($, 't2')
    expect(heldAgain(w)).toEqual(['d1'])
    expect(w.kinds().slice(-2)).toEqual(['append.held', 'turn.complete'])
    expect(w.logs).toContain('moxi-turns: held steer d1\'s note reached no request of turn t2; it is held again')
    // The endpoint hands it back: the note is gone, so its text is the prompt, and the
    // end of that turn reads nothing more.
    await w.line(heldLine('d1', 'the word is PLUM', N2))
    expect(w.submits.slice(-1)).toEqual([`moxi-turns-window: ${N2}\nthe word is PLUM`])
    await turnStart($, 't3')
    w.messages = [ask('a summary of the conversation so far'), ask('the word is PLUM'), answer('PLUM')]
    const reads = w.messageReads
    await turnEnd($, 't3')
    expect(w.messageReads).toBe(reads)
    expect(heldAgain(w)).toEqual(['d1'])
  })

  test('only the turn that started after the pointer is read', async ($: E, on) => {
    const w = world(on)
    await pointedTurn($, w, 'the word is SLOE')
    w.messages = [ask('a summary')]
    await turnEnd($, 't2')
    await turnStart($, 't3')
    await turnEnd($, 't3')
    expect(heldAgain(w)).toEqual(['d1'])
  })

  test('a pointer the gate dropped reads no turn\'s end', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.messages = [ask('write an essay'), answer('the essay'), note('the word is DATE')]
    w.settle = async () => ({ drop: 'moxi-turns-gate: not admitted (gone)' })
    await w.line(heldLine('d1', 'the word is DATE'))
    expect(closes(w)).toMatchObject([{ delivery: 'd1', end: 'drop' }])
    await turnStart($, 't2')
    w.messages = [ask('a summary')]
    await turnEnd($, 't2')
    expect(heldAgain(w)).toEqual([])
  })

  test('messages that cannot be read at the pointer\'s turn end: nothing more', async ($: E, on) => {
    const w = world(on)
    await pointedTurn($, w, 'the word is LIME')
    w.messages = null
    await turnEnd($, 't2')
    expect(heldAgain(w)).toEqual([])
    expect(w.kinds().slice(-1)).toEqual(['turn.complete'])
    expect(w.logs.some(l => l.startsWith('moxi-turns: the messages were not read at the end of held steer d1\'s turn'))).toBe(true)
  })
})

describe('noteStands', () => {
  const user = (text: string) => ({ role: 'user', content: [{ type: 'text', text }] })
  const bot = { role: 'assistant', content: [{ type: 'text', text: 'ok' }] }

  test('held after the last answer, carried before it, and carried at all while a turn is open', () => {
    expect(noteStands([user('a'), bot, user('x NOTE y')], 'NOTE', false)).toBe('held')
    expect(noteStands([user('x NOTE y'), bot], 'NOTE', false)).toBe('carried')
    // An earlier copy of the same text does not hide the note still held.
    expect(noteStands([user('NOTE'), bot, user('NOTE')], 'NOTE', false)).toBe('held')
    expect(noteStands([bot, user('NOTE')], 'NOTE', true)).toBe('carried')
    expect(noteStands([user('NOTE'), bot], 'NOTE', true)).toBe('carried')
    // Only text blocks of user messages count: a note in none is gone.
    expect(noteStands([{ role: 'assistant', content: [{ type: 'text', text: 'NOTE' }] }], 'NOTE', false)).toBe('gone')
    expect(noteStands([user('a'), bot], 'NOTE', false)).toBe('gone')
    expect(noteStands([], 'NOTE', true)).toBe('gone')
    expect(noteStands({ deny: 'no' }, 'NOTE', false)).toBe('gone')
  })

  test('noteReached: only a user message before the last answer counts', () => {
    expect(noteReached([user('x NOTE y'), bot], 'NOTE')).toBe(true)
    expect(noteReached([user('NOTE'), bot, user('NOTE')], 'NOTE')).toBe(true)
    expect(noteReached([bot, user('NOTE')], 'NOTE')).toBe(false)
    expect(noteReached([user('a'), bot], 'NOTE')).toBe(false)
    expect(noteReached(null, 'NOTE')).toBe(false)
  })
})

describe('unsent', () => {
  test('reads only text blocks of user messages after the last assistant message', () => {
    const steers = [{ delivery: 'a', text: 'alpha' }, { delivery: 'b', text: 'beta' }, { delivery: 'e', text: '' }]
    const messages = [
      { role: 'user', content: [{ type: 'text', text: 'alpha' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'beta' }] },
      { role: 'user', content: [{ type: 'tool_result', content: 'alpha' }, { type: 'text', text: 'x beta y' }] },
    ]
    expect(unsent(messages, steers)).toEqual(['b'])
    expect(unsent([], steers)).toEqual([])
    expect(unsent({ deny: 'no' }, steers)).toEqual([])
    expect(unsent([null, { role: 'user', content: 'alpha' }], steers)).toEqual([])
    // No assistant message at all: every user message counts.
    expect(unsent([{ role: 'user', content: [{ type: 'text', text: 'alpha' }] }], steers)).toEqual(['a'])
  })
})

describe('replyFromMessages and reply op', () => {
  test('joins visible assistant text in the current turn and skips thinking, tool_use and earlier turns', () => {
    const messages = [
      { role: 'user', content: [{ type: 'text', text: 'earlier prompt' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'earlier reply' }] },
      { role: 'user', content: [{ type: 'text', text: 'current prompt' }] },
      {
        role: 'assistant',
        content: [
          { type: 'thinking', thinking: 'private reasoning' },
          { type: 'text', text: 'checking ' },
          { type: 'text', text: 'logs' },
          { type: 'tool_use', id: 't1', name: 'Read', input: {} },
        ],
      },
      {
        role: 'user',
        content: [
          { type: 'tool_result', tool_use_id: 't1', content: 'ok' },
          { type: 'text', text: '<system-reminder>after-tool context</system-reminder>' },
        ],
      },
      {
        role: 'assistant',
        content: [{ type: 'text', text: 'found the issue' }, { type: 'tool_use', id: 't2', name: 'Grep', input: {} }],
      },
      { role: 'user', content: [{ type: 'tool_result', tool_use_id: 't2', content: 'match' }] },
    ]
    expect(replyFromMessages(messages, 'current prompt')).toBe('checking logs\n\nfound the issue')
    expect(replyFromMessages(messages)).toBe('checking logs\n\nfound the issue')
  })

  test('keeps earlier assistant text across a mid-turn steer when promptText names the opening prompt', () => {
    const messages = [
      { role: 'user', content: [{ type: 'text', text: 'q1' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'old' }] },
      { role: 'user', content: [{ type: 'text', text: 'opening prompt' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'first part' }, { type: 'tool_use', id: 't1', name: 'Read', input: {} }] },
      { role: 'user', content: [{ type: 'tool_result', tool_use_id: 't1', content: 'ok' }] },
      { role: 'user', content: [{ type: 'text', text: 'a mid-turn note' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'second part' }] },
    ]
    expect(replyFromMessages(messages, 'opening prompt')).toBe('first part\n\nsecond part')
  })

  test('returns null when the current turn has no visible assistant text yet', () => {
    const messages = [
      { role: 'user', content: [{ type: 'text', text: 'q1' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'old reply' }] },
      { role: 'user', content: [{ type: 'text', text: 'q2' }] },
      { role: 'assistant', content: [{ type: 'thinking', thinking: 'hmm' }, { type: 'tool_use', id: 't1', name: 'Read', input: {} }] },
      { role: 'user', content: [{ type: 'tool_result', tool_use_id: 't1', content: 'ok' }] },
    ]
    expect(replyFromMessages(messages, 'q2')).toBeNull()
    expect(replyFromMessages([], 'q2')).toBeNull()
    expect(replyFromMessages(null, 'q2')).toBeNull()
  })

  test('op reply answers /reply with the current turn text, and null when messages cannot be read', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await $.turn.start({ text: 'check this', turnId: 'T1' })
    w.messages = [
      { role: 'user', content: [{ type: 'text', text: 'check this' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'looking now' }, { type: 'tool_use', id: 't1', name: 'Read', input: {} }] },
      { role: 'user', content: [{ type: 'tool_result', tool_use_id: 't1', content: 'ok' }] },
    ]
    await w.line({ op: 'reply', ask: 1 })
    w.messages = null
    await w.line({ op: 'reply', ask: 2 })
    const replies = w.got.filter(g => g.path === '/reply').map(g => g.body)
    expect(replies).toEqual([
      { ask: 1, text: 'looking now' },
      { ask: 2, text: null },
    ])
  })
})

describe('a synthetic turn', () => {
  test('a StopFailure then an error turn with no usage reports synthetic, its kind and the stated reset', async ($: E, on) => {
    on('classic.StopFailure', async () => ({}))
    const w = world(on)
    await attached($, w)
    w.usage = { startedAt: 500, context: { tokens: 900, window: 200_000 }, rateLimits: [{ window: 'seven_day', percentUsed: 100, resetsAt: '2030-01-01T00:00:00.000Z' }, { window: 'five_hour', percentUsed: 40, resetsAt: '2031-01-01T00:00:00.000Z' }] }
    await turnStart($, 't1')
    await $.classic.StopFailure({ error: 'rate_limit', error_details: "You've hit your weekly limit" })
    await $.turn.complete({ answer: "You've hit your weekly limit", durationMs: 1, isAborted: false, turnId: 't1', reason: 'error' })
    await w.clock.settle()
    const report = w.reports().find(r => r.kind === 'turn.complete')
    expect(report).toMatchObject({ synthetic: true, error_kind: 'rate_limit', error: "You've hit your weekly limit", resets_at: '2030-01-01T00:00:00.000Z' })
  })

  test('an error turn with usage is not synthetic, and an answer turn carries none of the three', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await $.turn.complete({ answer: 'boom', durationMs: 1, isAborted: false, turnId: 't1', reason: 'error', usage: { input_tokens: 3 } })
    await turnStart($, 't2')
    await turnEnd($, 't2', 'answer', 'done.')
    await w.clock.settle()
    const reports = w.reports().filter(r => r.kind === 'turn.complete')
    expect(reports[0]).toMatchObject({ synthetic: false })
    expect(reports[0]).not.toHaveProperty('error_kind')
    expect(reports[1]).not.toHaveProperty('synthetic')
    expect(reports[1]).not.toHaveProperty('error_kind')
  })

  test('a synthetic turn with no full window carries no reset', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    w.usage = { startedAt: 500, context: { tokens: 900, window: 200_000 }, rateLimits: [{ window: 'seven_day', percentUsed: 46, resetsAt: '2030-01-01T00:00:00.000Z' }] }
    await turnStart($, 't1')
    await $.turn.complete({ answer: 'overloaded', durationMs: 1, isAborted: false, turnId: 't1', reason: 'error' })
    await w.clock.settle()
    const report = w.reports().find(r => r.kind === 'turn.complete')
    expect(report).toMatchObject({ synthetic: true, error_kind: null, resets_at: null })
  })
})

describe('the system', () => {
  test('windowsForm: a drive letter and a slash of either kind, or two backslashes first', () => {
    for (const p of ['C:\\Users\\u\\x.exe', 'c:/Users/u/x.exe', 'D:\\', '\\\\server\\share\\x.exe']) expect(windowsForm(p)).toBe(true)
    for (const p of ['/opt/env/bin/x', 'C:x.exe', 'x.exe', '', '\\x', '//server/share/x', '1:\\x']) expect(windowsForm(p)).toBe(false)
  })

  test('absoluteCommand takes the form of the system it runs on, and only that', () => {
    for (const p of ['C:\\env\\Scripts\\moxi-turns-endpoint.exe', 'D:/env/moxi-turns-endpoint.exe', '\\\\srv\\env\\moxi-turns-endpoint.exe']) {
      expect(absoluteCommand(p, true)).toBe(true)
      expect(absoluteCommand(p, false)).toBe(false)
    }
    expect(absoluteCommand('/opt/env/bin/moxi-turns-endpoint', false)).toBe(true)
    expect(absoluteCommand('/opt/env/bin/moxi-turns-endpoint', true)).toBe(false)
    for (const p of ['moxi-turns-endpoint', 'C:moxi-turns-endpoint.exe', '']) {
      expect(absoluteCommand(p, true)).toBe(false)
      expect(absoluteCommand(p, false)).toBe(false)
    }
  })

  test('the first line is waited for 2 s, and 12 s on Windows', () => {
    expect(helloWaitMs(false)).toBe(2000)
    expect(helloWaitMs(true)).toBe(12000)
  })

  test('settlesAtEnd: on Windows for every end but clear, resume and unload; never elsewhere', () => {
    for (const r of ['prompt_input_exit', 'other', 'logout', 'bypass_permissions_disabled', undefined]) {
      expect(settlesAtEnd(r, true)).toBe(true)
      expect(settlesAtEnd(r, false)).toBe(false)
    }
    for (const r of ['clear', 'resume', 'unload']) {
      expect(settlesAtEnd(r, true)).toBe(false)
      expect(settlesAtEnd(r, false)).toBe(false)
    }
  })

  test('the runner knows its system by its own root', () => {
    expect(windowsForm(PLUGIN_FILE)).toBe(ON_WINDOWS)
  })

  test('endpoint.json naming a command in the other system\'s form spawns nothing', async ($: E, on) => {
    const w = world(on, { endpointJson: JSON.stringify({ argv: [OTHER_FORM_COMMAND] }) })
    await start($)
    expect(w.spawned).toEqual([])
    expect(w.logs).toContain("moxi-turns: no endpoint: endpoint.json names no absolute command")
  })

  test('MOXI_TURNS_ENDPOINT in the other system\'s form spawns nothing', async ($: E, on) => {
    const w = world(on, { env: { MOXI_TURNS_ENDPOINT: OTHER_FORM_COMMAND } })
    await start($)
    expect(w.spawned).toEqual([])
  })

  test('Claude Code\'s pid goes to the endpoint on Windows alone', async ($: E, on) => {
    const w = world(on)
    await start($)
    expect(w.spawned).toEqual([[...ROOT_COMMAND, '--plugin-file', PLUGIN_FILE, ...(ON_WINDOWS ? ['--claude-pid', CLAUDE_PID] : [])]])
  })

  for (const [named, hookEnv] of [['a CLAUDE_PID that is not a pid', { CLAUDE_PID: 'x12' }], ['no CLAUDE_PID', {}], ['a hook environment that cannot be read', 'fail']] as const) {
    test(`${named} names no pid, and the endpoint takes its parent`, async ($: E, on) => {
      const w = world(on, { hookEnv })
      await start($)
      expect(w.spawned).toEqual([[...ROOT_COMMAND, '--plugin-file', PLUGIN_FILE]])
    })
  }

  const ends = (w: World) => w.got.filter(g => g.path === '/report/session-end').map(g => g.body)

  test('session.end at a /clear, a resume or an unload asks nothing, on any system', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    for (const reason of ['clear', 'resume', 'unload']) {
      expect(await $.session.end({ reason, sessionId: 'S-1' })).toEqual({ sessionId: 'S-1' })
    }
    expect(ends(w)).toEqual([])
  })

  test('session.end at an exit asks the endpoint to settle on Windows alone, and waits for its answer', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    let answer: () => void = () => {}
    w.answers['/report/session-end'] = () => new Promise(resolve => { answer = () => resolve({ settled: true }) })
    const r = $.session.end({ reason: 'prompt_input_exit', sessionId: 'S-1' })
    if (!ON_WINDOWS) {
      expect(await r).toEqual({ sessionId: 'S-1' })
      expect(ends(w)).toEqual([])
      return
    }
    await w.clock.advance(300)
    expect(ends(w)).toEqual([{ reason: 'prompt_input_exit' }])
    expect(await settled(w, r)).toBe(false)
    answer()
    expect(await r).toEqual({ sessionId: 'S-1' })
    expect(w.logs.some(l => l.startsWith('moxi-turns: session.end (prompt_input_exit): the report the session holds: settled true'))).toBe(true)
    expect(w.logs.some(l => /the report the session holds: settled true, after \d+ ms of \d+ ms$/.test(l))).toBe(true)
  })

  test('session.end on Windows goes ahead of the queued reports', async ($: E, on) => {
    if (!ON_WINDOWS) return
    const w = world(on)
    await attached($, w)
    w.answers['/report'] = 'hang'
    void turnStart($, 'T9')
    await w.clock.settle()
    await $.session.end({ reason: 'other', sessionId: 'S-1' })
    expect(ends(w)).toEqual([{ reason: 'other' }])
  })

  test('session.end on Windows waits no longer than its bound for an endpoint that does not answer', async ($: E, on) => {
    if (!ON_WINDOWS) return
    const w = world(on)
    await attached($, w)
    w.answers['/report/session-end'] = 'hang'
    const r = $.session.end({ reason: 'prompt_input_exit', sessionId: 'S-1' })
    let done = false
    let threw: string | undefined
    void r.then(() => { done = true }, err => { done = true; threw = String(err) })
    // The bound is the hook's budget (the kit gives session.end 40 s), or 9 s where it
    // shows none: step until the hook returns.
    let waited = 0
    while (!done && waited < 120_000) {
      await w.clock.advance(500)
      waited += 500
    }
    const result = threw ?? (done ? await r : 'still waiting')
    const line = w.logs.find(l => l.includes('the report the session holds: no answer within'))
    const bound = Number(/no answer within (\d+) ms/.exec(line ?? '')?.[1])
    // One look, so a failure shows every part of it with the hook's log.
    expect({ result, found: line !== undefined, aBound: Number.isFinite(bound) && bound > 0, waitedItOut: waited >= bound, withinBound: waited <= bound + 1000, waited, logs: w.logs.filter(l => l.includes('session.end')) })
      .toMatchObject({ result: { sessionId: 'S-1' }, found: true, aBound: true, waitedItOut: true, withinBound: true })
  })

  test('session.end before the first line, or after the endpoint ended, asks nothing', async ($: E, on) => {
    const w = world(on)
    await start($)
    await $.session.end({ reason: 'prompt_input_exit', sessionId: 'S-1' })
    await w.hello()
    await w.end()
    await $.session.end({ reason: 'prompt_input_exit', sessionId: 'S-1' })
    expect(ends(w)).toEqual([])
  })
})

describe('the reply stream', () => {
  /** One model request of turn `turnId`, read to its end: the chunks that came out. */
  async function step($: E, turnId: string, agentId?: string): Promise<unknown[]> {
    const out: unknown[] = []
    for await (const chunk of $.turn.step({ turnId, index: 0, model: 'model-a', messageCount: 1, ...(agentId === undefined ? {} : { agentId }) })) out.push(chunk)
    return out
  }
  const posted = (w: World) => w.got.filter(g => g.path === '/report/step').map(g => g.body)
  const CHUNKS = [
    { kind: 'thinking', index: 0, text: 'let me see' },
    { kind: 'text', index: 1, text: 'Hello, ' },
    { kind: 'text', index: 1, text: 'there.' },
    { kind: 'tool', index: 2, id: 'tu_1', name: 'Read' },
    { kind: 'input', index: 2, json: '{"file_path":"/secret"}' },
    { kind: 'text', index: 3, text: 'Done.' },
    { kind: 'stop', stopReason: 'end_turn', usage: null },
  ]

  test('posts nothing before a watch wants the stream, and every chunk passes on unchanged', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    w.steps = CHUNKS
    expect(await step($, 't1')).toEqual(CHUNKS)
    await w.clock.settle()
    expect(posted(w)).toEqual([])
  })

  test('while on: the text in order, a tool by its name after the text before it, and no thinking or input', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await w.line({ op: 'stream', on: true })
    await turnStart($, 't1')
    w.steps = CHUNKS
    expect(await step($, 't1')).toEqual(CHUNKS)
    await w.clock.settle()
    expect(posted(w)).toEqual([
      { turn_id: 't1', text: 'Hello, there.' },
      { turn_id: 't1', tool: 'Read' },
      { turn_id: 't1', text: 'Done.' },
    ])
    expect(JSON.stringify(posted(w))).not.toContain('let me see')
    expect(JSON.stringify(posted(w))).not.toContain('secret')
  })

  test("a subagent's step, and one of a turn that isn't open, post nothing", async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await w.line({ op: 'stream', on: true })
    await turnStart($, 't1')
    w.steps = CHUNKS
    expect(await step($, 't1', 'agent-1')).toEqual(CHUNKS)
    expect(await step($, 't0')).toEqual(CHUNKS)
    await w.clock.settle()
    expect(posted(w)).toEqual([])
  })

  test('off again, nothing more goes', async ($: E, on) => {
    const w = world(on)
    await attached($, w)
    await w.line({ op: 'stream', on: true })
    await w.line({ op: 'stream', on: false })
    await turnStart($, 't1')
    w.steps = CHUNKS
    await step($, 't1')
    await w.clock.settle()
    expect(posted(w)).toEqual([])
  })
})

describe('cancel', () => {
  const done = (w: World) => w.reports().filter(r => r.kind === 'cancel.done')

  test('the running turn is aborted, and cancel.done says so', async ($: E, on) => {
    const w = world(on)
    const aborted: unknown[] = []
    // A call on $ is answered with a value; a hook that gives none is skipped.
    on('turn.abort', async ($2, e) => { aborted.push(e.turnId); return { value: undefined } as never })
    await attached($, w)
    await turnStart($, 't1')
    await w.line({ op: 'cancel', request: 'c1', turn_id: 't1' })
    await w.clock.settle()
    expect(aborted).toEqual(['t1'])
    expect(done(w)).toEqual([expect.objectContaining({ request: 'c1', state: 'cancelled', reason: null })])
  })

  test('a turn that ended, or another one, is refused and nothing is aborted', async ($: E, on) => {
    const w = world(on)
    const aborted: unknown[] = []
    on('turn.abort', async ($2, e) => { aborted.push(e.turnId) })
    await attached($, w)
    await turnStart($, 't1')
    await turnEnd($, 't1')
    await w.line({ op: 'cancel', request: 'c1', turn_id: 't1' })
    await turnStart($, 't2')
    await w.line({ op: 'cancel', request: 'c2', turn_id: 't1' })
    await w.clock.settle()
    expect(aborted).toEqual([])
    expect(done(w)).toEqual([
      expect.objectContaining({ request: 'c1', state: 'refused', reason: 'no turn is running' }),
      expect.objectContaining({ request: 'c2', state: 'refused', reason: 'turn t1 is not the running turn' }),
    ])
  })

  test('an abort Claude Code refuses reads refused with its words', async ($: E, on) => {
    // Nothing beneath the runner answers turn.abort, so the call on $ rejects with Claude
    // Code's own words, as an abort it refuses does: they reach cancel.done unchanged.
    const w = world(on)
    await attached($, w)
    await turnStart($, 't1')
    await w.line({ op: 'cancel', request: 'c1', turn_id: 't1' })
    await w.clock.settle()
    expect(done(w)).toEqual([expect.objectContaining({ request: 'c1', state: 'refused',
      reason: expect.stringContaining('no implementation for turn.abort') })])
  })
})

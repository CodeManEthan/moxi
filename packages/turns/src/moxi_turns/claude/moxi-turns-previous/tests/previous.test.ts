// /previous: when it is registered, which session it opens, what the panel draws, and
// that it closes when typed again, says why it is above the prompt on the main screen
// and starts no turn.

import { describe, expect, mock, test } from 'claude-code/testing'
import type { Plugin } from 'claude-code/testing'
import type { On } from 'claude-code'
import { CLOSED, LEARN_EVERY_MS, MAIN_SCREEN, NONE_KNOWN, ORDER_UNKNOWN, PANE, USAGE, page } from '../hooks/register'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type E = any
type Json = Record<string, unknown>
type Answer = { exitCode?: number; stdout?: string; stderr?: string } | 'throw'

const SOCK = '/run/user/1000/moxi/turns/claude-n1/mod.sock'
export const MOXI = '/opt/env/bin/moxi'
export const OLD = '0f3c2a4e-0000-4000-8000-000000000001'
const FULLSCREEN = { isFullscreen: true, columns: 200 }
const MAIN = { isFullscreen: false, columns: 200 }

/** The runner's stand-in: it owns the runner's $.state, so the test sets its mark through it. */
const RUNNER: Plugin = {
  name: 'moxi-turns',
  register(on) {
    on('command.run', { command: 'runner-set' }, async ($, e) => {
      await ($.state as E).set({ plugin: 'moxi-turns', key: 'endpoint' }, JSON.parse(e.args))
      return { text: 'set' }
    })
  },
}
export const PLUGINS = { plugins: [RUNNER] }

/** What `moxi sessions read` prints: its header, a blank line, then the rows. */
export function readOut(rows: string[], position: string | null = null): string {
  return [`Claude Code session ${OLD}: the old one`, 'directory: /work', `read from: /home/you/.claude/projects/w/${OLD}.jsonl`,
    'showing: the last 5 turns', ...(position === null ? [] : [`position: ${position}`]), '', ...rows].join('\n') + '\n'
}

export const ROWS = ['2026-12-30 09:00:01  You', '  look at <b>this</b> [link](x)', '2026-12-30 09:00:05  Claude', '  done', '2026-12-30 09:00:06  Bash: ls']

export const PANE_ASK = {
  plugin: 'moxi-turns-previous',
  component: 'Pane',
  requestId: PANE,
  surface: 'terminal',
  props: { title: 'Previous session', isFocused: false, bodyColumns: 80, placement: 'dock', scroll: { offset: 0, bodyRows: 40 }, view: {} },
} as const

export function world(on: On) {
  const clock = mock.clock(on, { now: 5_000 })
  const w = {
    clock,
    registered: [] as Json[],
    endpoint: { moxi_command: MOXI, launcher: true, memory: true, sessions: true } as Json | 'old',
    runs: [] as string[][],
    answers: {
      'launcher previous': { stdout: JSON.stringify({ outcome: 'found', session_id: OLD, how: 'relaunch', request_id: 'r1', reason: null, current_session_id: 'NEW' }) },
      'sessions read': { stdout: readOut(ROWS) },
      'memory list': { stdout: JSON.stringify({ sessions: [] }) },
    } as Record<string, Answer>,
    panes: [] as Json[],
    opened: [] as Json[],
    closed: [] as string[],
    submits: [] as string[],
    beneath: [] as string[],
  }
  on('session.start', async ($, e) => ({ cwd: e.cwd }))
  on('command.register', async ($, e) => {
    w.registered.push({ ...e })
    return { value: { command: e.name } } as never
  })
  on('http.fetch', async ($, e) => {
    expect(e.init?.socketPath).toBe(SOCK)
    expect(new URL(e.url).pathname).toBe('/ask/previous')
    if (w.endpoint === 'old') return { value: { status: 400, ok: false, headers: {}, text: '{"error": "no such path"}' } } as never
    return { value: { status: 200, ok: true, headers: {}, text: JSON.stringify(w.endpoint) } } as never
  })
  on('process.run', async ($, e) => {
    w.runs.push([...e.argv])
    const a = w.answers[e.argv.slice(1, 3).join(' ')] ?? { exitCode: 2, stderr: 'no such verb' }
    if (a === 'throw') throw new Error(`spawn ${e.argv[0]} ENOENT`)
    return { value: { exitCode: a.exitCode ?? 0, stdout: a.stdout ?? '', stderr: a.stderr ?? '', isStdoutTruncated: false, isStderrTruncated: false } } as never
  })
  on('ui.panes', async () => ({ value: w.panes.map(p => ({ ...p })) }) as never)
  on('ui.open', async ($, e) => {
    w.opened.push({ ...e })
    if (!w.panes.some(p => p.id === e.id)) w.panes.push({ id: e.id, isShown: true, isFocused: false, isPlaced: true })
    return { value: { isPlaced: true } } as never
  })
  on('ui.close', async ($, e) => {
    w.closed.push(e.id)
    w.panes = w.panes.filter(p => p.id !== e.id)
    return { value: {} } as never
  })
  on('prompt.submit', async ($, e) => {
    w.submits.push(e.text)
    return { text: e.text, origin: e.origin }
  })
  on('command.run', async ($, e) => {
    w.beneath.push(e.command)
    return { text: `engine ran ${e.command}` }
  })
  return Object.assign(w, {
    /** A session's start, the runner's mark a moment later, and the plugin's ask. */
    async boot($: E) {
      await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })
      await $.command.run({ command: 'runner-set', args: JSON.stringify({ sock: SOCK }), origin: { kind: 'composer' }, presentation: FULLSCREEN })
      await w.clock.advance(LEARN_EVERY_MS)
      await w.clock.advance(0)
    },
    previous($: E, args = '', presentation: Json = FULLSCREEN) {
      return $.command.run({ command: 'previous', args, origin: { kind: 'composer' }, presentation })
    },
    reads() {
      return w.runs.filter(argv => argv[1] === 'sessions')
    },
  })
}

describe('where /previous is registered', () => {
  test('it is registered, run at once, where the endpoint names a Moxi command with sessions', PLUGINS, async ($: E, on) => {
    const w = world(on)
    await w.boot($)
    expect(w.registered).toEqual([expect.objectContaining({ name: 'previous', immediate: true })])
  })

  for (const [why, endpoint] of [
    ['without the sessions module', { moxi_command: null, launcher: true, memory: true, sessions: false }],
    ['with a command that is not absolute', { moxi_command: 'moxi', launcher: true, memory: true, sessions: true }],
    ['with an endpoint that has no such path', 'old'],
  ] as const) {
    test(`it is not registered ${why}, and the line passes on`, PLUGINS, async ($: E, on) => {
      const w = world(on)
      w.endpoint = endpoint as Json | 'old'
      await w.boot($)
      expect(w.registered).toEqual([])
      expect((await w.previous($)).text).toBe('engine ran previous')
      expect(w.runs).toEqual([])
    })
  }
})

describe('which session it opens', () => {
  test('the launcher\'s session, by the absolute command, read and opened at its end', PLUGINS, async ($: E, on) => {
    const w = world(on)
    await w.boot($)
    const r = await w.previous($)
    expect(r.text).toBe(`Opened session ${OLD} in the panel at its end; type /previous again to close it.`)
    expect(w.runs[0]).toEqual([MOXI, 'launcher', 'previous', '--json'])
    expect(w.reads()).toEqual([[MOXI, 'sessions', 'read', OLD, '--turns', '5']])
    expect(w.runs.some(argv => argv[1] === 'memory')).toBe(false)
    // No placement is asked for: Claude Code chooses the dock or a box above the prompt.
    expect(w.opened).toEqual([{ id: PANE, title: 'Previous session' }])
  })

  test('order-unknown is one line, and nothing is read or opened', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.answers['launcher previous'] = { stdout: JSON.stringify({ outcome: 'none', session_id: null, how: null, request_id: null, reason: 'order-unknown', current_session_id: 'NEW' }) }
    await w.boot($)
    expect((await w.previous($)).text).toBe(ORDER_UNKNOWN)
    expect(w.runs).toEqual([[MOXI, 'launcher', 'previous', '--json']])
    expect(w.opened).toEqual([])
  })

  test('another reason is one line too, and memory is not asked', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.answers['launcher previous'] = { stdout: JSON.stringify({ outcome: 'none', session_id: null, reason: 'gone' }) }
    await w.boot($)
    expect((await w.previous($)).text).toBe('The session this one replaced is not known (gone), so nothing is opened.')
    expect(w.runs.length).toBe(1)
  })

  test('a none with no reason asks memory for the newest other session of this seat', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.answers['launcher previous'] = { stdout: JSON.stringify({ outcome: 'none', session_id: null, how: null, request_id: null, reason: null, current_session_id: 'NEW' }) }
    w.answers['memory list'] = { stdout: JSON.stringify({ sessions: [{ harness: 'codex', session_id: OLD, time: 1 }] }) }
    await w.boot($)
    expect((await w.previous($)).text).toContain(`Opened session ${OLD}`)
    expect(w.runs[1]).toEqual([MOXI, 'memory', 'list', '--limit', '1', '--json'])
    expect(w.reads()).toEqual([[MOXI, 'sessions', 'read', OLD, '--turns', '5', '--harness', 'codex']])
  })

  test('the id is read from session_id, never from the answer being there: a none exits 0 too', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.answers['launcher previous'] = { stdout: JSON.stringify({ outcome: 'none', session_id: null, reason: null }) }
    await w.boot($)
    expect((await w.previous($)).text).toBe(NONE_KNOWN)
    expect(w.opened).toEqual([])
  })

  test('without the launcher, memory is asked; without either, one line', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.endpoint = { moxi_command: MOXI, launcher: false, memory: true, sessions: true }
    w.answers['memory list'] = { exitCode: 1, stdout: JSON.stringify({ error: 'missing', message: 'none yet' }) }
    await w.boot($)
    expect((await w.previous($)).text).toBe(NONE_KNOWN)
    expect(w.runs).toEqual([[MOXI, 'memory', 'list', '--limit', '1', '--json']])
  })

  test('with neither the launcher nor memory, no program runs', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.endpoint = { moxi_command: MOXI, launcher: false, memory: false, sessions: true }
    await w.boot($)
    expect((await w.previous($)).text).toBe(NONE_KNOWN)
    expect(w.runs).toEqual([])
  })

  test('a caller the launcher refuses gets its words, and memory is not asked', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.answers['launcher previous'] = { exitCode: 3, stderr: 'moxi launcher previous: this session was not launched by the launcher [not-launched]\nhint: act only on a session the launcher launched\n' }
    await w.boot($)
    expect((await w.previous($)).text).toBe('moxi launcher previous: this session was not launched by the launcher [not-launched]')
    expect(w.runs.length).toBe(1)
  })

  test('a program that can\'t be run is one line, and nothing opens', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.answers['launcher previous'] = 'throw'
    await w.boot($)
    const text = (await w.previous($)).text as string
    expect(text.startsWith('launcher previous could not be run: ')).toBe(true)
    expect(text.includes('\n')).toBe(false)
    expect(w.opened).toEqual([])
  })

  test('a session the reader gives nothing of gets the reader\'s own words', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.answers['sessions read'] = { exitCode: 1, stderr: `moxi sessions read: no session ${OLD} was found in any harness (probed 3 roots)\n` }
    await w.boot($)
    expect((await w.previous($)).text).toBe(`moxi sessions read: no session ${OLD} was found in any harness (probed 3 roots)`)
    expect(w.opened).toEqual([])
  })
})

describe('the panel', () => {
  test('its rows are the reader\'s lines as plain text under one header row', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.answers['sessions read'] = { stdout: readOut(ROWS), stderr: 'moxi sessions read: not redacted: no secrets module; install the secrets module to redact what this prints\n' }
    await w.boot($)
    await w.previous($)
    const ui = await $.ui.mount(PANE_ASK)
    const texts = (await ui.findAll({ type: 'Text' })).map((t: E) => t.text)
    expect(texts[0]).toBe(`Claude Code session ${OLD}: the old one · last row 2026-12-30 09:00:06`)
    expect(texts[1]).toBe('moxi sessions read: not redacted: no secrets module; install the secrets module to redact what this prints')
    expect(texts.slice(2)).toEqual(ROWS)
    // Markup in the session stays text: nothing is drawn as Markdown, and nothing takes input.
    expect(await ui.findAll({ type: 'Markdown' })).toEqual([])
    expect(await ui.findAll({ type: 'Input' })).toEqual([])
    await ui.unmount()
  })

  test('typed again it closes; closed by its mark, typed again it opens', PLUGINS, async ($: E, on) => {
    const w = world(on)
    await w.boot($)
    await w.previous($)
    expect((await w.previous($)).text).toBe(CLOSED)
    expect(w.closed).toEqual([PANE])
    expect((await w.previous($)).text).toContain('Opened session')
    w.panes = []                          // the person closed it by its mark or ctrl+x x
    expect((await w.previous($)).text).toContain('Opened session')
    expect(w.opened.length).toBe(3)
    expect(w.closed).toEqual([PANE])
  })

  test('on the main screen the answer says in one line why it is above the prompt', PLUGINS, async ($: E, on) => {
    const w = world(on)
    await w.boot($)
    const lines = ((await w.previous($, '', MAIN)).text as string).split('\n')
    expect(lines).toEqual([`Opened session ${OLD} in the panel at its end; type /previous again to close it.`, MAIN_SCREEN])
    expect(MAIN_SCREEN).toContain('"tui": "fullscreen"')
    expect(MAIN_SCREEN).toContain('settings.json')
    expect(MAIN_SCREEN).not.toContain('/tui')
    await w.previous($, '', MAIN)
    expect(((await w.previous($, '', FULLSCREEN)).text as string).includes('\n')).toBe(false)
  })

  test('words after it are refused with how to type it', PLUGINS, async ($: E, on) => {
    const w = world(on)
    await w.boot($)
    expect((await w.previous($, 'now')).text).toBe(USAGE)
    expect(w.runs).toEqual([])
  })

  test('it starts no turn: the engine never runs it and no prompt is submitted', PLUGINS, async ($: E, on) => {
    const w = world(on)
    await w.boot($)
    await w.previous($)
    await w.previous($)
    expect(w.beneath.filter(name => name === 'previous')).toEqual([])
    expect(w.submits).toEqual([])
  })
})

describe('a read as the panel takes it', () => {
  test('the header ends at the first blank line; a read with no rows has no time', () => {
    expect(page(readOut([]), '')).toEqual({ header: `Claude Code session ${OLD}: the old one`, notes: [], lines: [] })
    const stopped = readOut(ROWS).replace('showing: the last 5 turns\n', 'showing: the last 5 turns\nThe read stopped at its size limit, so the oldest turn shown may be cut short.\n')
    expect(page(stopped, '').notes).toEqual(['The read stopped at its size limit, so the oldest turn shown may be cut short.'])
  })
})

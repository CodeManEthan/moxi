// The world beneath /previous's plugin in its tests: the runner's stand-in that holds its
// mod.sock path, the endpoint's /ask/previous, the programs the plugin runs, and the pane.

import { expect, mock } from 'claude-code/testing'
import type { Plugin } from 'claude-code/testing'
import type { On } from 'claude-code'
import { LEARN_EVERY_MS, PANE } from '../hooks/register'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type E = any
type Json = Record<string, unknown>
type Answer = { exitCode?: number; stdout?: string; stderr?: string } | 'throw'
type Answers = Answer | ((argv: string[]) => Answer)

const SOCK = '/run/user/1000/moxi/turns/claude-n1/mod.sock'
export const MOXI = '/opt/env/bin/moxi'
export const OLD = '0f3c2a4e-0000-4000-8000-000000000001'
export const FULLSCREEN = { isFullscreen: true, columns: 200 }
export const MAIN = { isFullscreen: false, columns: 200 }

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
    /** The asks of /ask/previous the endpoint is still to leave unanswered, and how many came. */
    stalls: 0,
    asks: 0,
    runs: [] as string[][],
    answers: {
      'launcher previous': { stdout: JSON.stringify({ outcome: 'found', session_id: OLD, how: 'relaunch', request_id: 'r1', reason: null, current_session_id: 'NEW' }) },
      'sessions read': { stdout: readOut(ROWS) },
      'memory list': { stdout: JSON.stringify({ sessions: [] }) },
    } as Record<string, Answers>,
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
    w.asks += 1
    if (w.stalls > 0) {
      w.stalls -= 1
      return new Promise(() => {}) as never         // an endpoint too busy to answer
    }
    if (w.endpoint === 'old') return { value: { status: 400, ok: false, headers: {}, text: '{"error": "no such path"}' } } as never
    return { value: { status: 200, ok: true, headers: {}, text: JSON.stringify(w.endpoint) } } as never
  })
  on('process.run', async ($, e) => {
    w.runs.push([...e.argv])
    const given = w.answers[e.argv.slice(1, 3).join(' ')] ?? { exitCode: 2, stderr: 'no such verb' }
    const a = typeof given === 'function' ? given([...e.argv]) : given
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
  on('ui.log', async () => ({ value: undefined }) as never)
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


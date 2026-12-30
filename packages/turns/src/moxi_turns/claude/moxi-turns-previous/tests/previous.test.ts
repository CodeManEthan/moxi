// /previous: when it is registered, which session it opens, what the panel draws, and
// that it closes when typed again, says why it is above the prompt on the main screen
// and starts no turn.

import { describe, expect, test } from 'claude-code/testing'
import { ASK_AGAIN_MS, ASK_MS, CLOSED, LEARN_EVERY_MS, MAIN_SCREEN, NONE_KNOWN, ORDER_UNKNOWN, PANE, USAGE, page, plain } from '../hooks/register'
import { FULLSCREEN, MAIN, MOXI, OLD, PANE_ASK, PLUGINS, ROWS, readOut, world } from './world'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type E = any
type Json = Record<string, unknown>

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

  test('an endpoint that misses the bound at the start is asked once more, later in the session', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.stalls = 1
    await w.boot($)
    await w.clock.advance(ASK_MS)
    expect(w.registered).toEqual([])
    expect(w.asks).toBe(1)
    await w.clock.advance(ASK_AGAIN_MS)
    await w.clock.advance(0)
    expect(w.asks).toBe(2)
    expect(w.registered).toEqual([expect.objectContaining({ name: 'previous', immediate: true })])
  })

  test('one that misses it twice is not asked a third time in that session', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.stalls = 2
    await w.boot($)
    await w.clock.advance(ASK_MS)
    await w.clock.advance(ASK_AGAIN_MS)
    await w.clock.advance(ASK_MS)
    for (let i = 0; i < 10; i += 1) await w.clock.advance(ASK_AGAIN_MS + LEARN_EVERY_MS)
    expect(w.asks).toBe(2)
    expect(w.registered).toEqual([])
  })

  test('an older endpoint\'s 400 is an answer: it is not asked again', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.endpoint = 'old'
    await w.boot($)
    for (let i = 0; i < 4; i += 1) await w.clock.advance(ASK_AGAIN_MS)
    expect(w.asks).toBe(1)
  })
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

  test('without the launcher, memory is asked; with no session there, one line', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.endpoint = { moxi_command: MOXI, launcher: false, memory: true, sessions: true }
    await w.boot($)
    expect((await w.previous($)).text).toBe(NONE_KNOWN)
    expect(w.runs).toEqual([[MOXI, 'memory', 'list', '--limit', '1', '--json']])
  })

  test('a memory that refuses, can\'t be run or answers what can\'t be read is one line naming it', PLUGINS, async ($: E, on) => {
    const w = world(on)
    w.endpoint = { moxi_command: MOXI, launcher: false, memory: true, sessions: true }
    await w.boot($)
    w.answers['memory list'] = { exitCode: 1, stdout: JSON.stringify({ error: 'missing', message: 'memory has no session table yet' }),
      stderr: 'moxi memory list: memory has no session table yet\n' }
    expect((await w.previous($)).text).toBe('moxi memory list: memory has no session table yet')
    w.answers['memory list'] = { exitCode: 2 }
    expect((await w.previous($)).text).toBe("Moxi's memory refused (exit 2).")
    w.answers['memory list'] = { stdout: 'not JSON' }
    expect((await w.previous($)).text).toBe("Moxi's memory gave an answer that can't be read.")
    w.answers['memory list'] = { stdout: JSON.stringify({ sessions: 'none' }) }
    expect((await w.previous($)).text).toBe("Moxi's memory gave an answer that can't be read.")
    w.answers['memory list'] = 'throw'
    const text = (await w.previous($)).text as string
    expect(text.startsWith('memory list could not be run: ')).toBe(true)
    expect(text.includes('\n')).toBe(false)
    expect(w.opened).toEqual([])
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

  test('a session\'s own control codes are dropped, escape sequences whole, and a very long line is one row', PLUGINS, async ($: E, on) => {
    const w = world(on)
    const long = '  ' + 'a long line '.repeat(5_000)
    const coded = [
      '2026-12-30 09:00:01  You',
      '  \u001b[31mred\u001b[0m and \u001b[1;4mbold\u001b[m',
      '  \u001b[2J\u001b[H\u001b[?25lcursor\u001b[10;5H here\u001b7\u001b8\u001b(B',
      '  \u001b]0;a title\u0007\u001b]8;;http://x\u001b\\link\u001b]8;;\u001b\\ end',
      '  bell\u0007 back\u0008space\r over \u009b31mC1\u009b0m',
      '\tA tab is kept',
      long,
    ]
    w.answers['sessions read'] = { stdout: readOut(coded), stderr: '\u001b[33mmoxi sessions read: not redacted\u001b[0m\n' }
    await w.boot($)
    await w.previous($)
    const ui = await $.ui.mount(PANE_ASK)
    const texts = (await ui.findAll({ type: 'Text' })).map((t: E) => t.text as string)
    expect(texts[1]).toBe('moxi sessions read: not redacted')
    expect(texts.slice(2)).toEqual([
      '2026-12-30 09:00:01  You', '  red and bold', '  cursor here', '  link end', '  bell backspace over C1',
      '\tA tab is kept', long])
    // eslint-disable-next-line no-control-regex
    expect(texts.filter(text => /[\u0000-\u0008\u000a-\u001f\u007f-\u009f]/.test(text))).toEqual([])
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
  test('control characters go, an escape sequence whole; tab and line break stay', () => {
    expect(plain('a\u001b[38;5;196mb\u001b[0m\tc\r\nd\u001b[')).toBe('ab\tc\nd')
    expect(plain('x\u001b]2;title with no end\ny')).toBe('x\ny')
    expect(plain('\u001bPq#0;2;0;0;0\u001b\\z\u001b')).toBe('z')
  })

  test('the header ends at the first blank line; a read with no rows has no time', () => {
    expect(page(readOut([]), '')).toEqual({ header: `Claude Code session ${OLD}: the old one`, notes: [], lines: [], position: null, cut: null })
    expect(page(readOut(ROWS, '4096'), '').position).toBe('4096')
    const stopped = readOut(ROWS).replace('showing: the last 5 turns\n', 'showing: the last 5 turns\nThe read stopped at its size limit, so the oldest turn shown may be cut short.\n')
    expect(page(stopped, '').notes).toEqual(['The read stopped at its size limit, so the oldest turn shown may be cut short.'])
  })
})

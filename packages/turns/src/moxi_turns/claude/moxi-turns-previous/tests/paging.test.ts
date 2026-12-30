// /previous's pages: the most whole turns that fit in 80,000 characters, back and forward
// one page at a time, a turn longer than a page, and the session fixed while it is open.

import { describe, expect, test } from 'claude-code/testing'
import { FIRST_PAGE, FIT_READS, PAGE_CHARS, PANE, TURNS_MAX, size } from '../hooks/register'
import { MOXI, OLD, PANE_ASK, PLUGINS, world } from './world'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type E = any

/** A made-up session: turn `i` is a head row and one text line, `chars[i]` characters in all. */
function session(chars: number[]): string[][] {
  return chars.map((n, i) => {
    const head = `2026-12-30 10:${String(Math.floor(i / 60) % 60).padStart(2, '0')}:${String(i % 60).padStart(2, '0')}  You (turn ${i})`
    return [head, `  ${'x'.repeat(Math.max(0, n - head.length - 3))}`]
  })
}

/** The reader over that session: `--turns K` before `--before-position P` (the turn index). */
function reader(turns: string[][], asked: { turns: number; before: string | null }[]) {
  return (argv: string[]) => {
    const k = Number(argv[argv.indexOf('--turns') + 1])
    const at = argv.indexOf('--before-position')
    const before = at < 0 ? null : argv[at + 1]
    asked.push({ turns: k, before })
    const end = before === null ? turns.length : Number(before)
    const start = Math.max(0, end - k)
    const head = [`Claude Code session ${OLD}: long`, 'read from: /x', `showing: the last ${k} turns`,
      ...(start > 0 ? [`position: ${start}`] : [])]
    return { stdout: [...head, '', ...turns.slice(start, end).flat()].join('\n') + '\n' }
  }
}

/** The most whole turns before `end` whose lines fit in a page. */
function fitting(turns: string[][], end: number): number {
  let k = 0
  while (k < end && k < TURNS_MAX && size(turns.slice(end - k - 1, end).flat()) <= PAGE_CHARS) k += 1
  return k
}

async function rows($: E): Promise<string[]> {
  const ui = await $.ui.mount(PANE_ASK)
  const texts = (await ui.findAll({ type: 'Text' })).map((t: E) => t.text as string)
  await ui.unmount()
  return texts
}

async function buttons($: E): Promise<string[]> {
  const ui = await $.ui.mount(PANE_ASK)
  const found = (await ui.findAll({ type: 'Button' })).map((b: E) => b.key as string)
  await ui.unmount()
  return found
}

async function press($: E, key: string): Promise<void> {
  const ui = await $.ui.mount(PANE_ASK)
  await ui.press({ key })
  await ui.unmount()
}

describe('a page', () => {
  for (const [name, chars] of [
    ['turns of 9,000 characters', Array(40).fill(9_000)],
    ['turns of mixed sizes', Array.from({ length: 60 }, (_, i) => [300, 2_000, 15_000, 700, 31_000][i % 5])],
    ['many small turns', Array(120).fill(400)],
  ] as const) {
    test(`is the most whole turns that fit in 80,000 characters: ${name}`, PLUGINS, async ($: E, on) => {
      const w = world(on)
      const turns = session([...chars])
      const asked: { turns: number; before: string | null }[] = []
      w.answers['sessions read'] = reader(turns, asked)
      await w.boot($)
      await w.previous($)
      const k = fitting(turns, turns.length)
      const drawn = (await rows($)).slice(1)
      expect(drawn).toEqual(turns.slice(turns.length - k).flat())
      expect(size(drawn)).toBeLessThanOrEqual(PAGE_CHARS)
      expect(asked.length).toBeLessThanOrEqual(FIT_READS + 1)
      expect(asked.every(a => a.turns >= 1 && a.turns <= TURNS_MAX && a.before === null)).toBe(true)
    })
  }

  test('pages back and forward one page at a time, whole turns, no turn twice or left out', PLUGINS, async ($: E, on) => {
    const w = world(on)
    const turns = session(Array.from({ length: 45 }, (_, i) => 3_000 + (i * 1_777) % 20_000))
    w.answers['sessions read'] = reader(turns, [])
    await w.boot($)
    await w.previous($)
    const pages: string[][] = [(await rows($)).slice(1)]
    expect(await buttons($)).toEqual(['earlier'])
    for (;;) {
      if (!(await buttons($)).includes('earlier')) break
      await press($, 'earlier')
      const drawn = (await rows($)).slice(1)
      expect(size(drawn)).toBeLessThanOrEqual(PAGE_CHARS)
      pages.unshift(drawn)
      expect(await buttons($)).toContain('later')
    }
    // The first page has no Earlier row; together the pages are the session, in order.
    expect(pages.flat()).toEqual(turns.flat())
    expect(pages.length).toBeGreaterThan(2)
    await press($, 'later')
    expect((await rows($)).slice(1)).toEqual(pages[1])
    for (let i = 2; i < pages.length; i += 1) await press($, 'later')
    expect((await rows($)).slice(1)).toEqual(pages[pages.length - 1])
    expect(await buttons($)).toEqual(['earlier'])
  })

  test('/previous earlier puts the page before in the panel, and says so at the first page', PLUGINS, async ($: E, on) => {
    const w = world(on)
    const turns = session(Array(20).fill(9_000))
    w.answers['sessions read'] = reader(turns, [])
    await w.boot($)
    await w.previous($)
    const last = (await rows($)).slice(1)
    expect((await w.previous($, 'earlier')).text).toBe('The page before is in the panel.')
    const before = (await rows($)).slice(1)
    expect(before).not.toEqual(last)
    expect([...before, ...last]).toEqual(turns.slice(turns.length - before.length / 2 - last.length / 2).flat())
    while ((await buttons($)).includes('earlier')) await press($, 'earlier')
    expect((await w.previous($, 'earlier')).text).toBe(FIRST_PAGE)
    expect(w.submits).toEqual([])
  })

  test('/previous earlier with the panel closed opens nothing', PLUGINS, async ($: E, on) => {
    const w = world(on)
    await w.boot($)
    expect((await w.previous($, 'earlier')).text).toBe('The panel is not open: type /previous to open it.')
    expect(w.runs).toEqual([])
  })

  test('a turn longer than a page shows its last 80,000 characters under a line naming the whole read', PLUGINS, async ($: E, on) => {
    const w = world(on)
    const turns = session([5_000, 6_000, 200_000])
    const long = turns[2]!
    long.push(...Array.from({ length: 50 }, (_, i) => `  the end, line ${i}`))
    w.answers['sessions read'] = reader(turns, [])
    await w.boot($)
    await w.previous($)
    const texts = await rows($)
    expect(texts[1]).toMatch(/^The start of this turn is cut: it holds [\d,]+ characters, and the last [\d,]+ are shown\. /)
    expect(texts[1]).toContain(`moxi sessions read ${OLD} --turns 1 prints it whole.`)
    const drawn = texts.slice(2)
    expect(size(drawn)).toBeLessThanOrEqual(PAGE_CHARS)
    expect(drawn.slice(-50)).toEqual(long.slice(-50))
    expect(long.join('\n').endsWith(drawn.join('\n'))).toBe(true)
    // The page before it is whole turns again, and its cut line names its own position.
    await press($, 'earlier')
    expect((await rows($)).slice(1)).toEqual([...turns[0]!, ...turns[1]!])
  })

  test('paging stays on the session the panel opened on, after a /clear changed this one', PLUGINS, async ($: E, on) => {
    const w = world(on)
    const turns = session(Array(30).fill(9_000))
    const asked: { turns: number; before: string | null }[] = []
    w.answers['sessions read'] = reader(turns, asked)
    await w.boot($)
    await w.previous($)
    w.answers['launcher previous'] = { stdout: JSON.stringify({ outcome: 'found', session_id: 'S-OTHER', reason: null }) }
    await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true, source: 'clear' })
    await press($, 'earlier')
    await w.previous($, 'earlier')
    expect(w.runs.filter(argv => argv[1] === 'launcher').length).toBe(1)
    expect(w.reads().every(argv => argv[0] === MOXI && argv[3] === OLD)).toBe(true)
    expect(w.closed).toEqual([])
    expect(w.panes.map(p => p.id)).toEqual([PANE])
  })
})

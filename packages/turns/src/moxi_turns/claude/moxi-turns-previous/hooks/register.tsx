// moxi-turns-previous, turns' plugin for /previous.
//
// It is a plugin of its own, beside the runner (moxi-turns) and the gate (moxi-turns-gate),
// because Claude Code refuses a whole hooks module that names an event it does not know,
// and the pane it draws in needs a Claude Code that has panes (2.1.351 or newer). turns
// installs and loads it only on such a Claude Code; on an older one it is never loaded,
// and the runner and the gate are loaded the same either way.
//
// Registered only where the sessions module is installed. At each session start, once the
// runner's mod.sock path is in the runner's $.state (`endpoint`), the plugin asks the
// endpoint (POST /ask/previous) for the absolute Moxi command and which of the launcher,
// memory and sessions are installed, and registers /previous when sessions is. An ask
// the endpoint does not answer within its bound is made once more, `ASK_AGAIN_MS` later.
// Every program it starts, it starts by that path, never a bare `moxi`.
//
// /previous, typed with its panel closed, finds the session this one replaced and opens it
// in the panel at its end; typed with the panel open, it closes it. Which session:
// `moxi launcher previous --json`, read by its `session_id`. A none with reason
// `order-unknown` is one line, the session this one replaced is not known, and nothing
// opens; any other reason is one line too. Only a none with no reason, or no launcher,
// asks memory for the newest other session of this seat (`moxi memory list --limit 1
// --json`); with neither, one line says no earlier session of this seat is known. A
// program that can't be run, refuses or answers what can't be read is one line that
// names the program and the failure, memory as the launcher.
//
// What is shown is what `moxi sessions read` prints for that session, run from this
// session: its rows, as plain text rows, under one header row that names the session and
// the time of its last row shown, and the lines the reader said on stderr (a read not
// redacted says so). Control characters are dropped from all of it before it is drawn,
// an escape sequence whole, so a session's own colour and cursor codes are never sent to
// the terminal; tab and line break are kept.
//
// One page is drawn at a time, never two. A page is the whole turns, counted back from a
// position, whose rows fit in `PAGE_CHARS` characters: the plugin asks the reader for a
// number of turns (`--turns`, at most 50) and asks again with fewer or more until the most
// that fit are found, in at most `FIT_READS` reads, so no read asks for the whole session.
// A single turn longer than a page shows its last `PAGE_CHARS` characters under a line that
// says its start is cut and names the `moxi sessions read` command that prints it whole.
// The panel opens on the session's last page. A row at its top, "Earlier turns", and
// `/previous earlier` put the page before it in its place, scrolled to its end, where it
// meets the page left; a row at its bottom, "Later turns", goes back one page, scrolled to
// its top. Paging reads the session the panel opened on, whatever the current session is
// by then: a /clear meanwhile changes nothing of it. Nothing of it is markup, nothing of it is run, and none of it reaches
// the model: the command answers with its own line and starts no turn. The panel holds no
// input field. Whether it is open is asked of Claude Code ($.ui.panes()) each time, since
// the person can close it by its mark or by ctrl+x x; what it shows is kept here, in the
// module, so a /clear (which empties $.state) leaves the panel and its session as they are.
//
// Where it opens is Claude Code's choice: the plugin asks for no placement. In a session
// Claude Code keeps on its main screen the panel is a box above the prompt; the command's
// answer then says so in one more line and names Claude Code's own setting for it. Moxi
// sets neither that setting nor any variable for it.
//
// Calls: $.state.get (the runner's `endpoint`), $.http.fetch (the endpoint's mod.sock),
// $.clock.after, $.command.register, $.process.run, $.ui.panes, $.ui.open, $.ui.close,
// $.ui.scroll, $.ui.resolve, $.ui.log.

import type { EngineInterface, Register } from 'claude-code'

type Dollar = EngineInterface
type Json = Record<string, unknown>

export const PLUGIN = 'moxi-turns-previous'
export const COMMAND = 'previous'
export const PANE = 'moxi-turns-previous'
const TITLE = 'Previous session'
const ENDPOINT = { plugin: 'moxi-turns', key: 'endpoint' } as const
const PATH_PREVIOUS = '/ask/previous'
/** The bound on one ask of the endpoint. */
export const ASK_MS = 1000
/** How long after an ask the endpoint left unanswered the plugin asks it once more. */
export const ASK_AGAIN_MS = 10_000
/** How long the plugin looks for the runner's mod.sock path after a start, and how often. */
export const LEARN_TRIES = 60
export const LEARN_EVERY_MS = 500
/** The bound on each program the plugin runs, under Claude Code's own cap of 30 s. */
export const RUN_MS = 30_000
/** A page's rows hold at most this many characters. */
export const PAGE_CHARS = 80_000
/** The turns the first read of a page asks for, and the most the reader gives. */
export const FIRST_TURNS = 5
export const TURNS_MAX = 50
/** The most reads one page takes to fit. */
export const FIT_READS = 6
/** The $.state value the pane reads, written at each change of page so it is drawn again. */
const DRAWN = { plugin: 'moxi-turns-previous', key: 'drawn' } as const

export const USAGE = 'Type /previous to open or close the session this one replaced, or /previous earlier for the page before.'
export const ORDER_UNKNOWN = 'The session this one replaced is not known, so nothing is opened.'
export const NONE_KNOWN = 'No earlier session of this seat is known.'
export const CLOSED = 'Closed the previous session.'
export const NOT_OPEN = 'The panel is not open: type /previous to open it.'
export const FIRST_PAGE = 'This is the first page of the session: no turns are earlier.'
export const MAIN_SCREEN =
  'It is a box above the prompt because this session is on Claude Code\'s main screen; ' +
  '"tui": "fullscreen" in your Claude Code settings.json puts it beside the transcript from the next start.'

type Programs = { moxi: string; launcher: boolean; memory: boolean }
type Run = { exitCode: number; stdout: string; stderr: string }

/** The session the panel shows, fixed when it opens, and its one page. */
type Shown = Which & Page & {
  /** The position this page was read before, null for the session's last page. */
  before: string | null
  /** The `before` of each later page this one was reached from, the nearest last. */
  later: (string | null)[]
  /** Bumped at each change of page. */
  seq: number
}

let programs: Programs | undefined
let learning = false
let shown: Shown | null = null

const log = ($: Dollar, text: string): void => {
  try {
    $.ui.log(`${PLUGIN}: ${text}`, { to: 'debug' })
  } catch {
    // nowhere to say it
  }
}

/** An absolute path, in either system's form. */
export const absolute = (path: string): boolean => path.startsWith('/') || /^[A-Za-z]:[\\/]/.test(path)

const after = ($: Dollar, ms: number): Promise<void> =>
  new Promise(resolve => { $.clock.after(ms, () => resolve()) })

/** The endpoint's answer; null when it answered with no use (an older endpoint's 400,
 *  or what can't be read), undefined when it missed the bound or could not be asked. */
async function ask($: Dollar, sock: string, path: string): Promise<Json | null | undefined> {
  const sent = $.http
    .fetch(`http://moxi-turns${path}`, {
      method: 'POST',
      socketPath: sock,
      headers: { 'content-type': 'application/json' },
      body: '{}',
    })
    .then(r => {
      if (!r.ok) return null
      const v = parsed(r.text || '{}')
      return v ?? null
    })
    .catch(() => undefined)
  return Promise.race([sent, after($, ASK_MS).then(() => undefined)])
}

/** The runner's mod.sock path from its mark, or undefined while there is none. */
async function sockOf($: Dollar): Promise<string | undefined> {
  const mark = (await $.state.get(ENDPOINT)).value as { sock?: unknown } | null | undefined
  return mark !== null && mark !== undefined && typeof mark.sock === 'string' ? mark.sock : undefined
}

/** Registers /previous once the endpoint says sessions is installed; tried at each start
 *  until the runner's mod.sock path is there, at most `LEARN_TRIES` times. */
async function learn($: Dollar): Promise<void> {
  if (learning || programs !== undefined) return
  learning = true
  try {
    for (let tries = 0; tries < LEARN_TRIES; tries += 1) {
      const sock = await sockOf($)
      if (sock !== undefined) {
        let answer = await ask($, sock, PATH_PREVIOUS)
        if (answer === undefined) {
          // Once more, later: an endpoint busy at the start answers a moment after.
          log($, `the endpoint gave no answer on /ask/previous within ${ASK_MS} ms; it is asked once more in ${ASK_AGAIN_MS / 1000} s`)
          await after($, ASK_AGAIN_MS)
          answer = await ask($, (await sockOf($)) ?? sock, PATH_PREVIOUS)
          if (answer === undefined) log($, 'the endpoint gave no answer on /ask/previous again; /previous is not registered')
        }
        const moxi = answer?.moxi_command
        if (typeof moxi !== 'string' || !absolute(moxi) || answer?.sessions !== true) return
        await $.command.register({ name: COMMAND, description: 'Show the session this one replaced, read-only, in a panel', immediate: true })
        programs = { moxi, launcher: answer.launcher === true, memory: answer.memory === true }
        return
      }
      await after($, LEARN_EVERY_MS)
    }
    log($, 'no mod.sock path of the runner came; /previous is not registered')
  } catch (err) {
    log($, `/previous could not register: ${String(err)}`)
  } finally {
    learning = false
  }
}

/** A program's run, or the one line that says why it could not be run. */
async function run($: Dollar, argv: string[]): Promise<Run | string> {
  try {
    const done = await $.process.run(argv, { timeoutMs: RUN_MS })
    return { exitCode: done.exitCode, stdout: done.stdout ?? '', stderr: done.stderr ?? '' }
  } catch (err) {
    return `${argv.slice(1, 3).join(' ')} could not be run: ${String(err)}`
  }
}

/** The first line a refusing program said, else its exit code. */
function refused(what: string, done: Run): string {
  const said = done.stderr.split('\n').map(line => line.trim()).find(line => line !== '')
  return said ?? `${what} refused (exit ${done.exitCode}).`
}

function parsed(text: string): Json | undefined {
  try {
    const v = JSON.parse(text)
    return v !== null && typeof v === 'object' ? (v as Json) : undefined
  } catch {
    return undefined
  }
}

type Which = { sessionId: string; harness: string | null }

/** Which session /previous opens, or the one line it answers with instead. */
export async function which($: Dollar, have: Programs): Promise<Which | string> {
  if (have.launcher) {
    const done = await run($, [have.moxi, 'launcher', 'previous', '--json'])
    if (typeof done === 'string') return done
    if (done.exitCode !== 0) return refused("Moxi's launcher", done)
    const answer = parsed(done.stdout)
    if (answer === undefined) return "Moxi's launcher gave an answer that can't be read."
    if (typeof answer.session_id === 'string' && answer.session_id !== '') return { sessionId: answer.session_id, harness: null }
    if (answer.reason === 'order-unknown') return ORDER_UNKNOWN
    if (typeof answer.reason === 'string' && answer.reason !== '') return `The session this one replaced is not known (${answer.reason}), so nothing is opened.`
  }
  if (have.memory) {
    const done = await run($, [have.moxi, 'memory', 'list', '--limit', '1', '--json'])
    if (typeof done === 'string') return done
    if (done.exitCode !== 0) return refused("Moxi's memory", done)
    const answer = parsed(done.stdout)
    const sessions = answer?.sessions
    if (answer === undefined || (sessions !== undefined && !Array.isArray(sessions))) return "Moxi's memory gave an answer that can't be read."
    const first = (sessions as Json[] | undefined)?.[0]
    if (typeof first?.session_id === 'string' && first.session_id !== '') {
      return { sessionId: first.session_id, harness: typeof first.harness === 'string' && first.harness !== '' ? first.harness : null }
    }
  }
  return NONE_KNOWN
}

/** A row's head starts at the line's first column; its time is what comes before its
 *  first two spaces. */
function rowTime(line: string): string | null {
  if (line === '' || line.startsWith(' ')) return null
  const cut = line.indexOf('  ')
  return cut > 0 ? line.slice(0, cut) : null
}

type Page = {
  /** The header row: the session's line from the read, and the time of its last row. */
  header: string
  /** The reader's own lines on stderr, and its size-limit line. */
  notes: string[]
  /** The rows, as the reader printed them, one line each. */
  lines: string[]
  /** Where these rows start, for the page before; null when no turn is earlier. */
  position: string | null
  /** The line over a turn longer than a page, else null. */
  cut: string | null
}

/** An escape sequence, whole: a CSI one (ESC [ or the one-byte CSI), an OSC, DCS, SOS, PM
 *  or APC string up to its end or the line's, or ESC and the one or more bytes after it. */
const ESCAPE =
  // eslint-disable-next-line no-control-regex
  /\u001b\[[\u0030-\u003f]*[\u0020-\u002f]*[\u0040-\u007e]?|\u009b[\u0030-\u003f]*[\u0020-\u002f]*[\u0040-\u007e]?|(?:\u001b[\]PX^_]|[\u0090\u0098\u009d-\u009f])[^\u0007\u001b\u009c\n]*(?:\u0007|\u001b\\|\u009c)?|\u001b[\u0020-\u002f]*[\u0030-\u007e]?/g
/** Every other control character but tab and line break. */
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/g

/** `text` with no control character left but tab and line break: an escape sequence goes
 *  whole, not its ESC alone, so none of its bytes are drawn as text either. */
export const plain = (text: string): string => text.replace(/\r\n/g, '\n').replace(ESCAPE, '').replace(CONTROL, '')

/** What the reader printed, as the panel draws it: the header row, the reader's notes and
 *  the rows. The lines before the first blank one are the read's header. */
export function page(stdout: string, stderr: string): Page {
  const all = plain(stdout).replace(/\n$/, '').split('\n')
  const blank = all.indexOf('')
  const head = blank < 0 ? all : all.slice(0, blank)
  const lines = blank < 0 ? [] : all.slice(blank + 1)
  const notes = plain(stderr).split('\n').map(line => line.trim()).filter(line => line !== '')
  notes.push(...head.filter(line => line.startsWith('The read stopped')))
  const last = [...lines].reverse().map(rowTime).find(time => time !== null)
  const header = (head[0] ?? 'A session') + (last ? ` · last row ${last}` : '')
  const at = head.find(line => line.startsWith('position: '))
  return { header, notes, lines, position: at === undefined ? null : at.slice('position: '.length), cut: null }
}

/** The characters a page's rows hold, a line break between each two. */
export const size = (lines: string[]): number => lines.reduce((sum, line) => sum + line.length, 0) + Math.max(0, lines.length - 1)

/** The command that prints one turn whole, the one before `before` (the last with none). */
export function wholeTurn(at: Which, before: string | null): string {
  return ['moxi sessions read', at.sessionId, '--turns 1', ...(before === null ? [] : [`--before-position ${before}`]),
    ...(at.harness === null ? [] : [`--harness ${at.harness}`])].join(' ')
}

/** A single turn longer than a page: its last `PAGE_CHARS` characters, from a line's start,
 *  under the line that says its start is cut. */
export function cutTurn(got: Page, at: Which, before: string | null): Page {
  const text = got.lines.join('\n')
  const kept = text.slice(text.length - PAGE_CHARS)
  const lines = kept.split('\n')
  if (text.length > PAGE_CHARS && !text.slice(0, text.length - PAGE_CHARS).endsWith('\n')) lines.shift()
  const cut = `The start of this turn is cut: it holds ${text.length.toLocaleString('en-US')} characters, and the last ` +
    `${size(lines).toLocaleString('en-US')} are shown. ${wholeTurn(at, before)} prints it whole.`
  return { ...got, lines, cut }
}

/** One read of `turns` turns before `before`, or the one line the reader answered with. */
async function read($: Dollar, have: Programs, at: Which, turns: number, before: string | null): Promise<Page | string> {
  const argv = [have.moxi, 'sessions', 'read', at.sessionId, '--turns', String(turns)]
  if (before !== null) argv.push('--before-position', before)
  if (at.harness !== null) argv.push('--harness', at.harness)
  const done = await run($, argv)
  if (typeof done === 'string') return done
  if (done.exitCode !== 0) return refused("Moxi's sessions reader", done)
  return page(done.stdout, done.stderr)
}

/** The page before `before`: the most whole turns that fit in `PAGE_CHARS`, found in at
 *  most `FIT_READS` reads, or a single longer turn cut; else the reader's one line. */
export async function fit($: Dollar, have: Programs, at: Which, before: string | null): Promise<Page | string> {
  let turns = FIRST_TURNS
  let best: { turns: number; got: Page } | null = null
  let over = TURNS_MAX + 1                  // the fewest turns known not to fit
  for (let reads = 0; reads < FIT_READS; reads += 1) {
    const got = await read($, have, at, turns, before)
    if (typeof got === 'string') return got
    const chars = size(got.lines)
    if (chars > PAGE_CHARS) {
      if (turns === 1) return best?.got ?? cutTurn(got, at, before)
      over = turns
      turns = Math.max(best === null ? 1 : best.turns + 1, Math.min(turns - 1, Math.floor(turns * PAGE_CHARS / chars)))
      if (best !== null && turns >= over) break
      continue
    }
    best = { turns, got }
    // Every turn there is fits, or one more is known not to.
    if (got.position === null || turns >= TURNS_MAX || turns + 1 >= over) break
    turns = Math.min(over - 1, TURNS_MAX, Math.max(turns + 1, Math.floor(turns * PAGE_CHARS / Math.max(chars, 1))))
  }
  if (best !== null) return best.got
  // Out of reads with nothing that fit: the last turn alone, cut where it is too long.
  const one = await read($, have, at, 1, before)
  if (typeof one === 'string') return one
  return size(one.lines) > PAGE_CHARS ? cutTurn(one, at, before) : one
}

/** The panel's page, put in its place and drawn again. */
async function show($: Dollar, next: Shown): Promise<void> {
  shown = next
  try {
    await $.state.set(DRAWN, next.seq)
  } catch (err) {
    log($, `the panel was not asked to draw again: ${String(err)}`)
  }
}

/** One page earlier or later, on the session the panel opened on, or the line that says
 *  why not. */
async function turn($: Dollar, have: Programs, way: 'earlier' | 'later'): Promise<string | null> {
  const now = shown
  if (now === null) return NOT_OPEN
  if (way === 'earlier' && now.position === null) return FIRST_PAGE
  if (way === 'later' && now.later.length === 0) return 'This is the last page of the session.'
  const before = way === 'earlier' ? now.position : now.later[now.later.length - 1]!
  const got = await fit($, have, now, before)
  if (typeof got === 'string') return got
  const later = way === 'earlier' ? [...now.later, now.before] : now.later.slice(0, -1)
  await show($, { sessionId: now.sessionId, harness: now.harness, ...got, before, later, seq: now.seq + 1 })
  if (way === 'earlier') await toEnd($)
  else await toTop($)
  return null
}

async function isOpen($: Dollar): Promise<boolean> {
  return (await $.ui.panes()).some(pane => pane.id === PANE)
}

/** To the panel's end; a scroll Claude Code refuses leaves the panel where it opened. */
async function toEnd($: Dollar): Promise<void> {
  try {
    await $.ui.scroll({ in: PANE, to: 'end' })
  } catch (err) {
    log($, `the panel was not scrolled to its end: ${String(err)}`)
  }
}

/** To the panel's top row. */
async function toTop($: Dollar): Promise<void> {
  try {
    await $.ui.scroll({ in: PANE, to: { key: 'top' } })
  } catch (err) {
    log($, `the panel was not scrolled to its top: ${String(err)}`)
  }
}

type Presentation = { isFullscreen?: boolean; columns?: number } | undefined

/** /previous's answer, and what it does to the panel. */
async function previous($: Dollar, have: Programs, args: string, presentation: Presentation): Promise<string> {
  const word = args.trim().toLowerCase()
  if (word === 'earlier') {
    if (!(await isOpen($)) || shown === null) return NOT_OPEN
    return (await turn($, have, 'earlier')) ?? 'The page before is in the panel.'
  }
  if (word !== '') return USAGE
  if (await isOpen($)) {
    await $.ui.close({ id: PANE })
    return CLOSED
  }
  const at = await which($, have)
  if (typeof at === 'string') return at
  const got = await fit($, have, at, null)
  if (typeof got === 'string') return got
  await show($, { ...at, ...got, before: null, later: [], seq: (shown?.seq ?? 0) + 1 })
  await $.ui.open({ id: PANE, title: TITLE })
  await toEnd($)
  const opened = `Opened session ${at.sessionId} in the panel at its end; type /previous again to close it.`
  return presentation?.isFullscreen === false ? `${opened}\n${MAIN_SCREEN}` : opened
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const out = await next(e)
    void learn($)
    return out
  })

  on('command.run', { command: COMMAND }, async ($, e, next) => {
    const have = programs
    if (have === undefined) return next(e)
    return { text: await previous($, have, e.args ?? '', e.presentation) }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    await $.state.get(DRAWN)                // read, so a change of page draws it again
    const now = shown
    if (now === null) return <Text dimColor>No session is shown.</Text>
    const go = (way: 'earlier' | 'later') => async () => {
      const have = programs
      const why = have === undefined ? NOT_OPEN : await turn($, have, way)
      if (why !== null) log($, why)
    }
    return (
      <Box flexDirection="column">
        <Box key="top" flexDirection="column">
          <Text bold>{now.header}</Text>
          {now.notes.map(note => <Text dimColor>{note}</Text>)}
          {now.position !== null && <Button key="earlier" label="Earlier turns" onPress={go('earlier')} />}
        </Box>
        {now.cut !== null && <Text dimColor>{now.cut}</Text>}
        {now.lines.map(line => <Text>{line === '' ? ' ' : line}</Text>)}
        {now.later.length > 0 && <Button key="later" label="Later turns" onPress={go('later')} />}
      </Box>
    )
  })
}

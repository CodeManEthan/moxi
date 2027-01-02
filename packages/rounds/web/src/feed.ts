// How rounds' page reads its data: the board's route first, then its topic, and one
// record at a time, with every answer that isn't a readable 200 mapped to a state. No DOM
// and no Lit here, so the Node tests drive it with a stubbed `read` and clock. The types
// are the routes' shapes as `page.py` declares them.

import type { ApiResult } from "/m/ui/client.js";

/** One step's cell; null where the round has no step in the column. */
export interface Cell {
  /** One of the eight: `yours`, `none`, `done`, `failed`, `owed`, `waiting`, `child`,
   * `todo`. */
  state: string;
  word: string | null;
  count: number | null;
  settled: boolean;
  here: boolean;
  /** rounds' own state word for the step; null for the close. */
  step_state: string | null;
  by: string | null;
  who: string | null;
  /** When the step last became due and when it last became settled, ISO; null, or left
   * out, where rounds can't name it. */
  from_at?: string | null;
  done_at?: string | null;
}

/** Where a build was started. `agent` is null for the main loop and while `known` is
 * false. */
export interface StartedIn {
  harness: string | null;
  session: string | null;
  agent: string | null;
  known: boolean;
  at: string | null;
}

/** One claim to work on a build. */
export interface Worker extends StartedIn {
  role: string;
  ended: { why: string; at: string | null } | null;
}

export interface Column {
  id: string;
  label: string;
  /** `round`, `stage` or `end`. */
  part: string;
}

/** A part of a "where it is" phrase. */
export interface PhrasePart {
  /** Its words. */
  text: string;
  /** Its short code, such as `21Q` or `B2 check failed`, which the board shows. */
  code: string;
  /** `yours`, `bad`, `waits`, `moves` or `quiet`. */
  weight: string;
}

export interface Option {
  key: string;
  text: string;
}

/** A question's newest prepared answer: who prepared it, the option it recommends, how
 * sure it is and why, and whether it was prepared for the options the question offers
 * now (`current`). */
export interface Prepared {
  by: string | null;
  model: string | null;
  recommend: string | null;
  sure: string | null;
  why: string | null;
  flips: string | null;
  read: string[];
  options: { key: string; text?: string | null; costs: string | null; forecloses: string | null }[];
  actor: string | null;
  at: string | null;
  current: boolean;
}

/** A round's lead, its own or its project's (`from`: `round` or `project`). */
export interface Lead {
  name: string;
  from: string;
}

/** A question or a decision, as what waits on the operator gives it. */
export interface Entry {
  /** The round (`<project>/<slug>`) or the project that holds it. */
  holder: string;
  id: string;
  text: string | null;
  from?: string | null;
  blocks?: string[];
  blocks_word?: string | null;
  state?: string | null;
  by?: string | null;
  at?: string | null;
  builder?: string | null;
  options?: Option[];
  stage?: string | null;
  weight?: string | null;
  forecloses?: boolean | null;
  alone?: boolean | null;
  /** For a decision not put to the operator, why not. */
  not_put?: string | null;
  /** What a parked question waits for, if anything. */
  until?: string | null;
  /** A question's newest prepared answer; null when it has none. */
  prepared?: Prepared | null;
  /** An open question's rulings made since it was asked: how many, and the newest few. */
  since?: Since | null;
  /** A reply of the operator's that may answer it, not yet paired. */
  replied?: Mark | null;
  /** The operator's answer to it, for an agent to word. */
  answered?: Mark | null;
  /** A question's references: pointers to what bears on it, in the order given. */
  see?: string[];
}

/** The rulings made since a question was asked that might answer it: how many, and the
 * newest few, newest first. */
export interface Since {
  count: number;
  newest: { holder: string; id: string; text: string | null }[];
}

/** A mark on an open question: the pointer to the operator's words, the words when no
 * message carries them, and who was told. */
export interface Mark {
  record: string | null;
  words?: string | null;
  told?: string | null;
  by?: string | null;
  at?: string | null;
}

/** A job for the operator. */
export interface Job {
  round: string;
  id: string;
  stage: string | null;
  text: string | null;
  report: string | null;
  by: string | null;
  at: string | null;
}

/** A switch that waits on the operator: a setting off by default, or a step owed after
 * landing, with what it is, how it is done and the command that records it. */
export interface Switch {
  round: string;
  id: string;
  key: string | null;
  what: string | null;
  how: string | null;
  needs: string | null;
  stage: string | null;
  at: string | null;
  asks: string | null;
  once_done: string | null;
}

export interface Waiting {
  questions: Entry[];
  /** The parked questions: not put to the operator, listed apart. */
  parked_questions?: Entry[];
  decisions: Entry[];
  waits: Job[];
  /** The operator's switches; left out by an older board. */
  switches: Switch[];
  parked: number;
}

/** Where a started build or an unfinished design stands, as the server works it out:
 * `place` is `running`, `parked`, `ask` or `stuck`; `step` the stretch it is in now and
 * `since_at` its start; `last_at` when something last happened to it; `failed` what
 * last sent it back (`check` or `merge`) while it is to be fixed; `held_by` the ids of
 * its round's questions that stop its step. `stage` is null for a design. */
export interface Doing {
  round: string;
  stage: string | null;
  place: string;
  step: string;
  since_at: string | null;
  last_at: string | null;
  failed: string | null;
  held_by: string[];
}

/** One build of the strip. */
export interface Recent {
  round: string;
  project: string;
  stage: string;
  /** The line of the build's commission in its round's log: two builds of one stage differ. */
  build: number;
  closed: boolean;
  act_at: string | null;
  act: string;
  /** The step the build is on, its stage's first step not settled, and that step's
   * state; `landed` or `dropped`, done, once the build has ended. */
  on?: { step: string; state: string } | null;
  builder: string | null;
  branch: string | null;
  /** The workers of this exact build, newest first. */
  workers: Worker[];
  /** The stage's step ids, parallel to `cells`. */
  steps: string[];
  cells: (Cell | null)[];
}

export interface Line {
  /** `round`, `build`, or `stage` for a folded one. */
  kind: string;
  stage: string | null;
  branch: string | null;
  /** `more`, `landed`, `not-started`, or null for a line always shown. */
  fold: string | null;
  phrase: PhrasePart[];
  /** One per column, in the columns' order. */
  cells: (Cell | null)[];
  workers: Worker[];
  started_in: StartedIn | null;
  /** Its stage's repo, as the design writes it; null on a line with no stage. */
  repo?: string | null;
  /** Its stage's open build: when its builder started and when it was handed over, each
   * null where no record shows it; null with no open build. Left out by an older board. */
  building?: Building | null;
  /** Its stage's newest build's stretches of time, oldest first; empty with no build.
   * Left out by an older board. */
  times?: Stretch[];
}

/** One stretch of a build's time: its part, a step (`to-build`, `building`, `to-check`,
 * `checking`, `to-fix`, `fixing`, `merging`) or the server's words for what is known of
 * a stretch whose step the log doesn't name in full, and its two ends, `to_at` null for
 * the one going on. */
export interface Stretch {
  part: string;
  from_at: string;
  to_at: string | null;
}

/** A span of a round's own time: its design's (`part` `design`, `id` null), or an ask's
 * (`question` or `decision`) with the stages it holds up, `["all"]` for every one. */
export interface Span {
  part: string;
  id: string | null;
  from_at: string | null;
  to_at: string | null;
  blocks: string[];
}

/** When an open build's builder started and when it was handed over. */
export interface Building {
  started_at: string | null;
  handed_over_at: string | null;
}

/** How long building usually takes in one repo: the range's ends in seconds, null until
 * `builds` reaches `needed`, unless `guess` holds the guess for a small project. */
export interface Usual {
  low_s: number | null;
  high_s: number | null;
  builds: number;
  needed: number;
  guess: boolean;
}

/** A usual usage range, for people only, as the server words it: in points of each
 * account's week or why there is no figure (`text`), and what it rests on and leaves out
 * (`title`). */
export interface UsageWords {
  text: string;
  title: string;
}

export interface Folds {
  more: number;
  landed: number;
  not_started: { n: number; ready: number; held: number; child: number };
}

export interface Round {
  name: string;
  project: string;
  slug: string;
  description: string | null;
  flow: string | null;
  standing: string | null;
  version: number | null;
  step: { step: string; stage: string | null; state: string } | null;
  counts: { open: number | null; parked: number | null };
  stalls: Stall[];
  /** Its parked stages; left out by an older board. */
  on_hold?: OnHold[];
  lead?: Lead | null;
  /** `yours`, `stuck`, `wrapping` or `moving`. */
  group: string;
  phrase: PhrasePart[];
  mine: number;
  last_at: string | null;
  rev: string;
  lines: Line[];
  folds: Folds;
  /** Where the newest build of the round was started. */
  started_in: StartedIn | null;
  /** When it opened. Left out by an older board. */
  opened_at?: string | null;
  /** The design's span, then each ask's. Left out by an older board. */
  spans?: Span[];
}

/** A parked stage, one that waits on purpose: what parks it (`whose`), `stage` or
 * `project` for a mark and `level` for its open build's level, the pointer to the
 * ruling that says so, and `said`, what parks it and its pointer in the words the list
 * says them in. */
export interface OnHold {
  stage: string;
  whose: string;
  record: string | null;
  by: string | null;
  at: string | null;
  said: string;
}

export interface StallDelivery {
  to: string | null;
  delivery: string;
  owner: boolean;
  why: string | null;
  message_id: string | null;
}

export interface Stall {
  name: string;
  scope: string;
  step: string;
  since: string | null;
  delivery: StallDelivery[];
}

export interface UnresolvedNotice {
  repo: string;
  line: number;
  key: string;
  to: string | null;
  about: string | null;
  delivery: string;
  owner: boolean;
  why: string | null;
  at: string | null;
  text: string | null;
}

export interface Closed {
  name: string;
  project: string;
  flow: string | null;
  ended_at: string | null;
  how: string | null;
  /** Its bar's ends: when it opened, and its last landing or its end where nothing
   * landed. Left out by an older board. */
  from_at?: string | null;
  to_at?: string | null;
}

/** How long a build usually takes, from the newest landed builds: how many it is made
 * from and how many a value needs, the middle of their times and of each part's, with
 * how many builds went through that part. A value is null below `needed`. */
export interface UsualParts {
  builds: number;
  needed: number;
  took_s: number | null;
  parts: { part: string; s: number | null; builds: number }[];
}

/** The usual parts of every project together and of each. */
export interface UsualPartsBoard {
  all: UsualParts;
  by_project: Record<string, UsualParts>;
}

export interface Unreadable {
  name: string;
  reason: string;
  fix: string | null;
}

/** The board, as the route (without `now`) and the topic carry it. */
export interface Board {
  today: string;
  home: string | null;
  read_at: string;
  /** `up`, or `error` when the reads every row needs failed. */
  state: string;
  detail: string | null;
  columns: Column[];
  waiting: Waiting;
  recent: Recent[];
  rounds: Round[];
  closed: Closed[];
  unreadable: Unreadable[];
  notices: UnresolvedNotice[];
  /** Each repo's usual building time, by its key as the projects list writes it. */
  usual: Record<string, Usual>;
  /** Where each started build and unfinished design stands, oldest commission first;
   * null until the server has worked it out (before the first whole board). */
  doing: Doing[] | null;
  /** How long a build and each of its parts usually take; left out until the server
   * has a whole board, and by an older one. */
  usual_parts?: UsualPartsBoard | null;
  /** How much a build usually uses in each repo, as it stands today, by its key; left
   * out by an older server and one with no usage. */
  usual_usage?: Record<string, UsageWords>;
  /** The range saved for each open build at its commission, by its group
   * (`<round>:<stage>`); left out by an older server and one with no usage. */
  build_usage?: Record<string, UsageWords>;
  /** How each landed build among the `recent` ones held against the range saved for it,
   * by `<round>:<stage>:<build>`; left out by an older server and one with no usage. */
  landed_usage?: Record<string, UsageWords>;
}

/** One event of a record. */
export interface Happened {
  n: number | null;
  at: string | null;
  by: string | null;
  type: string | null;
  /** The type in words, as the strip says it. */
  words: string | null;
  of: string | null;
}

export interface Findings {
  blocker: number;
  major: number;
  minor: number;
  note: number;
}

/** A ruling as a record gives it. */
/** What a ruling answers: the question's or decision's id and sentence, the key or
 * `accept` or `reject` it chose (null when it chose none), and that option's line (null
 * for a decision, or a key the question offers no longer). */
export interface Answered {
  id: string;
  text: string | null;
  chose: string | null;
  line: string | null;
}

export interface RulingFields {
  id: string;
  text: string | null;
  record: string | null;
  actor: string | null;
  at: string | null;
  /** The operator's words kept with the ruling, as whoever heard them wrote them. */
  said?: string | null;
  /** The question or decision it answers, with the option it chose. */
  answers?: Answered | null;
}

/** A record: a step's, a card's, a waiting item's or a ruling's. Each holds only its own
 * kind's keys, so every key is optional. */
export interface RecordValue {
  round?: string;
  column?: string;
  stage?: string | null;
  state?: string | null;
  word?: string | null;
  next?: {
    state: string; by: string | null; who: string | null;
    waits: { reason: string; fix: string | null }[];
    then: string[]; reads: string[]; write: string | null; questions: string[];
  } | null;
  facts?: { key: string; value: string }[];
  verdicts?: {
    version: number | null; verdict: string | null; pass: string | null; at: string | null;
    by: string | null; model: string | null; report: string | null; findings: Findings;
    open: number | null;
  }[];
  findings?: {
    open: { id: string; severity: string | null; state: string | null; text: string | null;
            step: string | null; raised: number | null; set_by: number | null }[];
    rest: number;
  } | null;
  ci?: {
    commit: string | null; at: string | null; reading: string | null;
    jobs: { name: string | null; reading: string | null; url: string | null; workflow: string | null }[];
  } | null;
  runs?: {
    step: string | null; exit_code: number | null; duration_s: number | null; commit: string | null;
    at: string | null; output: string | null; lane?: string | null;
  }[];
  drift?: {
    why: string | null; owed: boolean; moved: number | null; meeting: string[]; shared: string[]; ignored: string[];
  } | null;
  gates?: {
    unmet: { number: number | null; reason: string; fix: string | null }[];
    actions: { id: string; kind: string | null; state: string | null; landing: string | null; n: number; at: string | null }[];
  } | null;
  decisions?: { n: number; majors: number; unruled: number } | null;
  items?: string[];
  settled?: { id: string; text: string | null; chose: string | null; ruling: string | null }[];
  close?: string[];
  fixes?: { id: string; since: string | null }[];
  events?: Happened[];
  rev?: string | null;
  // a stage build's workers and where it was started
  workers?: Worker[];
  started_in?: StartedIn | null;
  // a round's card
  name?: string;
  project?: string;
  description?: string | null;
  flow?: string | null;
  opened?: string | null;
  standing?: string | null;
  stages?: { finished: number; building: number; not_started: number };
  /** What the finishes of the round's builds left behind, counted. */
  kept?: number;
  rulings?: number;
  /** The three newest rulings, each with the operator's words kept with it and what it
   * answers. */
  newest_rulings?: { id: string; text: string | null; at: string | null; said?: string | null;
                     answers?: Answered | null }[];
  phrase?: PhrasePart[];
  ended?: { how: string | null; at: string | null } | null;
  ends?: { stage: string; how: string }[];
  // a waiting item's record
  what?: string;
  item?: Entry & Partial<Job> & { project?: string | null; ruling?: string | null; chose?: string | null };
  answer?: string;
  passage?: string | null;
  /** The ruling that put a question where it is: ruled, parked or withdrawn; in a ruling's
   * record, the ruling itself. */
  ruling?: RulingFields | null;
  // a ruling's record
  /** The round or project whose log holds the ruling. */
  holder?: string;
  /** The newest ruling that replaces it; null while none has. */
  replaced_by?: RulingFields | null;
  lead?: Lead | null;
}

/** A request that gave no readable value. */
export interface Failure {
  /** The answer's status: 0 when no answer came, 200 for a body that can't be read. */
  status: number;
  /** One line saying what went wrong. */
  why: string;
}

/** How many times a 503 (the page server's in-flight cap) is read again, 1 s apart. */
export const RETRIES = 3;
export const RETRY_MS = 1000;
/** How long after a `reading` answer the route is read again. */
export const READING_AGAIN_MS = 2000;
/** How long a board marked `behind` waits for the next mark before the route is read
 * again, while the page is shown. */
export const BEHIND_AGAIN_MS = 30000;

/** How far the page server's first reading of the rounds is. */
export interface Reading {
  done: number;
  of: number;
}

/** The route's `reading` or the topic's, or null when it isn't one. */
export function parseReading(data: unknown): Reading | null {
  if (!object(data)) return null;
  const { done, of } = data;
  return typeof done === "number" && typeof of === "number" ? { done, of } : null;
}

/** The route's `so_far` as a board's data: what the first reading has read while no board
 * is whole (what waits, what of it is counted, the closed rounds, the queue notices, and the
 * rows made so far with their columns), with no strip, no unreadable rows and no usual
 * times. Null when it isn't one. */
export function soFarData(data: unknown): Record<string, unknown> | null {
  if (!object(data)) return null;
  return { ...data, home: null, read_at: "", state: "up", detail: null, recent: [], unreadable: [],
           work: [], usual: {}, doing: null };
}

/** A mark's `<start>`, the word of one start of the server; null when there is none. */
function startOf(mark: unknown): string | null {
  return typeof mark === "string" && mark.includes(".") ? mark.slice(0, mark.lastIndexOf(".")) : null;
}

/** A time the server wrote, ISO, in epoch seconds; null when it isn't one. */
function seconds(data: unknown): number | null {
  if (typeof data !== "string") return null;
  const at = Date.parse(data);
  return Number.isFinite(at) ? at / 1000 : null;
}

const object = (data: unknown): data is Record<string, unknown> =>
  typeof data === "object" && data !== null && !Array.isArray(data);

/** The route's or the topic's value, or null when it isn't one. A round with no text
 * `name`, or with no lines, is dropped: it can't be drawn or told apart. */
export function parseBoard(data: unknown): Board | null {
  if (!object(data)) return null;
  const { today, read_at, state, columns, waiting, recent, rounds, closed, unreadable, notices } = data;
  if (typeof today !== "string" || typeof state !== "string" || !Array.isArray(columns)
      || !object(waiting) || !Array.isArray(rounds)) return null;
  const list = <T>(value: unknown, keep: (one: any) => boolean): T[] =>
    Array.isArray(value) ? value.filter((one) => object(one) && keep(one)) as T[] : [];
  const kept = (one: any) => typeof one.id === "string";
  const parts = usualParts(data.usual_parts);
  return {
    today,
    home: typeof data.home === "string" && data.home !== "" ? data.home : null,
    read_at: typeof read_at === "string" ? read_at : "",
    state,
    detail: typeof data.detail === "string" ? data.detail : null,
    columns: list<Column>(columns, (one) => typeof one.id === "string"),
    waiting: {
      questions: list<Entry>(waiting.questions, kept),
      parked_questions: list<Entry>(waiting.parked_questions, kept),
      decisions: list<Entry>(waiting.decisions, kept),
      waits: list<Job>(waiting.waits, kept),
      switches: list<Switch>(waiting.switches, (one) => kept(one) && typeof one.round === "string"),
      parked: typeof waiting.parked === "number" ? waiting.parked : 0,
    },
    recent: list<Recent>(recent, (one) => typeof one.round === "string" && Array.isArray(one.cells)),
    rounds: list<Round>(rounds, (one) => typeof one.name === "string" && Array.isArray(one.lines)
                                         && one.lines.length > 0),
    closed: list<Closed>(closed, (one) => typeof one.name === "string"),
    unreadable: list<Unreadable>(unreadable, (one) => typeof one.name === "string"),
    notices: list<UnresolvedNotice>(notices, (one) => typeof one.repo === "string"
      && typeof one.delivery === "string"),
    usual: object(data.usual) ? Object.fromEntries(Object.entries(data.usual).filter(
      ([, one]) => object(one) && typeof one.builds === "number" && typeof one.needed === "number")) as Record<string, Usual>
      : {},
    doing: Array.isArray(data.doing)
      ? list<Doing>(data.doing, (one) => typeof one.round === "string" && typeof one.place === "string"
                                         && typeof one.step === "string")
        .map((one) => ({ ...one, held_by: Array.isArray(one.held_by) ? one.held_by : [] }))
      : null,
    ...(parts ? { usual_parts: parts } : {}),
    ...(object(data.usual_usage) ? { usual_usage: usageWords(data.usual_usage) } : {}),
    ...(object(data.build_usage) ? { build_usage: usageWords(data.build_usage) } : {}),
    ...(object(data.landed_usage) ? { landed_usage: usageWords(data.landed_usage) } : {}),
  };
}

/** The board's usage words by their key, each kept only where both its words are text. */
function usageWords(data: Record<string, unknown>): Record<string, UsageWords> {
  return Object.fromEntries(Object.entries(data).filter(([, one]) => object(one)
    && typeof one.text === "string" && one.text !== "" && typeof one.title === "string")
    .map(([key, one]) => [key, { text: (one as any).text, title: (one as any).title }]));
}

/** The board's usual parts, each entry kept only where it reads; null when it has none
 * that reads. */
function usualParts(data: unknown): UsualPartsBoard | null {
  const entry = (one: unknown): UsualParts | null => {
    if (!object(one) || typeof one.builds !== "number" || typeof one.needed !== "number") return null;
    const parts = Array.isArray(one.parts) ? one.parts.filter((part) => object(part)
      && typeof part.part === "string" && typeof part.builds === "number")
      .map((part) => ({ part: part.part, s: typeof part.s === "number" ? part.s : null, builds: part.builds })) : [];
    return { builds: one.builds, needed: one.needed, took_s: typeof one.took_s === "number" ? one.took_s : null, parts };
  };
  if (!object(data)) return null;
  const all = entry(data.all);
  if (all === null) return null;
  const by_project: Record<string, UsualParts> = {};
  if (object(data.by_project)) {
    for (const [project, one] of Object.entries(data.by_project)) {
      const found = entry(one);
      if (found) by_project[project] = found;
    }
  }
  return { all, by_project };
}

/** The line a failure shows. */
export function failureWhy(status: number): string {
  if (status === 0) return "no answer from the shell";
  if (status === 200) return "rounds' page server sent an answer that can't be read";
  return `rounds' page server answered ${status}`;
}

type Wait = (ms: number) => Promise<void>;
const sleep: Wait = (ms) => new Promise((done) => setTimeout(done, ms));

/** Reads once, and again after 1 s while it answers 503, up to three times. */
async function readPatiently(read: () => Promise<ApiResult>, wait: Wait,
                             isClosed: () => boolean = () => false): Promise<ApiResult> {
  let answer = await read();
  for (let tries = 0; answer.status === 503 && tries < RETRIES && !isClosed(); tries += 1) {
    await wait(RETRY_MS);
    if (isClosed()) return answer;
    answer = await read();
  }
  return answer;
}

/**
 * The board, kept current. `refresh()` reads the route; `topic()` takes a topic event.
 * `onChange` is called after every change. Its users get a whole board or none.
 *
 * - A 200 with a readable body gives the value, its `mark`, whether it is `behind` a
 *   newer one being made, the time its files were read and the offset of the server's
 *   clock. A board `behind` is read again when the next mark comes, or after
 *   `BEHIND_AGAIN_MS` while the page is shown.
 * - A 200 that is `reading` (no board yet) is no value and no failure: the value stays
 *   what it was, null before the first, `reading` says how far the server is, and the
 *   route is read again after `READING_AGAIN_MS`.
 * - A 503 is read again after 1 s, up to three times; then it is a failure.
 * - A 404 means the module went away while the page was open: `gone`.
 * - Every other answer (any other status, a network failure, a body that isn't JSON or
 *   isn't the route's shape) is a failure. The last value is kept, and the next topic
 *   event or `refresh()` reads the route again.
 * - A topic event says that the board changed: one with another mark reads the route;
 *   one with the mark of the value shown is taken as that board read again at the
 *   event's `read_at`, with no read. Any event reads the route while there is no value,
 *   after a failure, and when it isn't one this feed can read (an older server's whole
 *   board), which also sets the clock's offset. One that comes during the first read
 *   waits for it, and reads the route again only when that read gave another board.
 * - A count of the server's first reading, the route's or the topic's, never goes down
 *   while it is of the same start of the server; another start's is taken as it is.
 */
export class Feed<V> {
  /** The last whole board read, or null before the first. */
  value: V | null = null;
  /** The last request's failure, null once a read succeeds. */
  failure: Failure | null = null;
  /** The route answered 404. */
  gone = false;
  /** No board has been read and no read has failed yet. */
  loading = true;
  /** The server's clock minus this browser's, in seconds; null before the first read. */
  offset: number | null = null;
  /** When the files of the board shown were read, on the server's clock, in epoch
   * seconds. Null before the first board. */
  readAt: number | null = null;
  /** The board's mark (`<start>.<n>`), as the route or the topic last gave it. */
  mark: string | null = null;
  /** Whether the board shown is the last whole one while the server makes a newer one. */
  behind = false;
  /** How far the server's first reading is, while it answers `reading`; else null. */
  reading: Reading | null = null;
  /** What the server's first reading has read so far (`soFarData`), while it answers
   * `reading` with it; else null. Only the page draws it: it is no board. */
  soFar: Record<string, unknown> | null = null;
  /** How many values the feed has taken: a read's, or an event with the mark shown.
   * Each is new, also when the board's `read_at`, which is to the second, is the same
   * as the last one's. */
  taken = 0;

  #read: () => Promise<ApiResult>;
  #parse: (data: unknown) => V | null;
  #onChange: () => void;
  #wait: Wait;
  #clock: () => number;
  #shown: () => boolean;
  #running: Promise<void> | null = null;
  #again = false;
  #closed = false;
  /** The start of the server that `reading` is of. */
  #countedStart: string | null = null;
  /** The last event with a finished board that came while the first read ran. */
  #told: Record<string, unknown> | null = null;
  /** Counts the answers taken, so a later read of its own runs only after the last. */
  #answers = 0;

  constructor(read: () => Promise<ApiResult>, parse: (data: unknown) => V | null,
              onChange: () => void,
              { wait = sleep, clock = () => Date.now() / 1000, shown = isShown }:
                { wait?: Wait; clock?: () => number; shown?: () => boolean } = {}) {
    this.#read = read;
    this.#parse = parse;
    this.#onChange = onChange;
    this.#wait = wait;
    this.#clock = clock;
    this.#shown = shown;
  }

  /** The server's time now, in epoch seconds, or null before the first read. */
  now(): number | null {
    return this.offset === null ? null : this.#clock() + this.offset;
  }

  /** Stops every change: a later answer or event is dropped. */
  close(): void {
    this.#closed = true;
  }

  /** Reads the route; a call while a read runs makes one more read after it. */
  refresh(): Promise<void> {
    if (this.#running) {
      this.#again = true;
      return this.#running;
    }
    this.#running = (async () => {
      try {
        do {
          this.#again = false;
          await this.#once();
          this.#takeTold();
        } while (this.#again && !this.#closed);
      } finally {
        this.#running = null;
      }
    })();
    return this.#running;
  }

  /** One topic event. */
  topic(data: unknown): void {
    if (this.#closed) return;
    const event = object(data) && typeof data.mark === "string" && !("today" in data) ? data : null;
    if (event === null || this.value === null || this.offset === null || this.failure !== null
        || this.gone || event.mark !== this.mark) {
      if (event !== null && this.value === null && this.failure === null) {
        const reading = parseReading(event.reading);
        if (reading !== null) {
          this.#count(event.mark, reading);
          this.#onChange();
          return;
        }
        if (this.#running) {
          this.#told = event;
          return;
        }
      }
      void this.refresh();
      return;
    }
    this.readAt = seconds(event.read_at) ?? this.readAt;
    this.behind = false;
    this.taken += 1;
    this.#onChange();
  }

  /** Takes a count of the server's first reading, unless it is behind the one shown, of
   * the same start: the route's answer and the topic's event can pass each other. */
  #count(mark: unknown, reading: Reading): void {
    const start = startOf(mark);
    const shown = this.reading;
    if (shown !== null && start !== null && start === this.#countedStart
        && (reading.done < shown.done || reading.of < shown.of)) return;
    this.reading = reading;
    this.#countedStart = start;
  }

  /** Takes the event that waited for the first read: nothing more to read when that read
   * gave the event's own board. */
  #takeTold(): void {
    const event = this.#told;
    this.#told = null;
    if (event === null || this.#closed) return;
    if (this.value === null || this.failure !== null || event.mark !== this.mark) this.#again = true;
    else if ((seconds(event.read_at) ?? 0) > (this.readAt ?? 0)) this.topic(event);
  }

  /** Reads the route again after `ms`, unless another answer came first, the feed was
   * closed or, with `whileShown`, the page is hidden. */
  async #later(ms: number, whileShown: boolean): Promise<void> {
    const answers = this.#answers;
    await this.#wait(ms);
    if (this.#closed || answers !== this.#answers || (whileShown && !this.#shown())) return;
    if (!whileShown || this.behind) void this.refresh();
  }

  async #once(): Promise<void> {
    const answer = await readPatiently(this.#read, this.#wait, () => this.#closed);
    if (this.#closed) return;
    const at = this.#clock();
    this.#answers += 1;
    const data = answer.data as Record<string, unknown> | null;
    const value = answer.status === 200 ? this.#parse(data) : null;
    const now = data?.now;
    const reading = answer.status === 200 && value === null && object(data) ? parseReading(data.reading) : null;
    if ((value !== null || reading !== null) && typeof now === "number" && Number.isFinite(now)) {
      this.offset = now - at;
      this.failure = null;
      this.gone = false;
      this.mark = typeof data!.mark === "string" ? data!.mark : null;
      if (reading !== null) this.#count(this.mark, reading);
      else this.reading = null;
      this.soFar = reading !== null ? soFarData(data!.so_far) : null;
      if (value !== null) {
        this.value = value;
        this.loading = false;
        this.taken += 1;
        this.readAt = seconds(data!.read_at) ?? now;
        this.behind = data!.behind === true;
        if (this.behind) void this.#later(BEHIND_AGAIN_MS, true);
      } else {
        void this.#later(READING_AGAIN_MS, false);
      }
    } else if (answer.status === 404) {
      this.loading = false;
      this.gone = true;
      this.failure = null;
    } else {
      this.loading = false;
      this.failure = { status: answer.status, why: failureWhy(answer.status) };
    }
    this.#onChange();
  }
}

/** Whether the page is shown: true where there is no document. */
function isShown(): boolean {
  return typeof document === "undefined" || document.visibilityState !== "hidden";
}

/** What one read of `/api/record` gave: the record, `gone` when what it names is no
 * longer open, `reading` while the server reads its first board (what was asked is
 * kept, and read again once the board is whole), or the failure. */
export type RecordRead =
  | { kind: "record"; record: RecordValue }
  | { kind: "gone" }
  | { kind: "reading" }
  | { kind: "failed"; failure: Failure };

/** Reads one record, with the board's 503 retries. */
export async function readRecord(read: () => Promise<ApiResult>,
                                 { wait = sleep }: { wait?: Wait } = {}): Promise<RecordRead> {
  const answer = await readPatiently(read, wait);
  const data = answer.data as Record<string, unknown> | null;
  if (answer.status === 200 && object(data) && typeof data.gone === "boolean") {
    if (data.reading === true && !object(data.record)) return { kind: "reading" };
    if (data.gone || !object(data.record)) return { kind: "gone" };
    return { kind: "record", record: data.record as RecordValue };
  }
  return { kind: "failed", failure: { status: answer.status, why: failureWhy(answer.status) } };
}

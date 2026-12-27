// Which rounds are rows of boxes, in which order, and what the sentence counts. Read from
// the board only: a box is a planned build, done when it has landed or, for a stage that
// is a round of its own, when that round is done. Nothing here draws.

import type { Board, Column, Round as FeedRound, Stall } from "./feed.ts";
import { count, holdLines, slugOf, switchesOf } from "./model.ts";
import { asksOf } from "./now-model.ts";
import { LANDED, splitRound, type Build, type Round } from "./row-model.ts";

/** One box of a row: the build's stage, and whether that build is done. */
export interface Box {
  stage: string;
  done: boolean;
}

/** One stall line: `key` is its scope and step, so the line can be found. */
export interface StallNote { key: string; text: string }

/** What the open part says only when there is something to say. */
export interface RowNotes {
  /** Parked stages, in the board's words. */
  holds: string[];
  /** What nobody has picked up. */
  stalls: StallNote[];
  /** Switches that have landed and are still off, each in its own words. */
  off: string[];
  /** What an all-done round still waits for before it closes. */
  closeWaits: string[];
}

/** A round drawn as a row: one with a build left, or a name opened out of a shared line. */
export interface PlanRow {
  name: string;
  slug: string;
  project: string;
  showProject: boolean;
  description: string | null;
  boxes: Box[];
  done: number;
  left: number;
  /** The row's accessible name. */
  label: string;
  notes: RowNotes;
}

/** A round named on a shared line, not yet opened. */
export interface SharedName {
  name: string;
  slug: string;
  project: string;
  showProject: boolean;
  /** The name as the line writes it. */
  label: string;
}

/** A round the page can't read, drawn above the shared lines. */
export interface UnreadableRow {
  name: string;
  slug: string;
  project: string;
  showProject: boolean;
  reason: string;
  fix: string | null;
}

/** The rounds section for one board: the sentence, the rows, and the two shared lines. */
export interface BoxesView {
  sentence: string;
  /** Rounds with a build left, fewest left first. */
  rows: PlanRow[];
  unreadable: UnreadableRow[];
  /** Names still on "Still being designed", the opened ones taken out. */
  designing: SharedName[];
  designingRows: PlanRow[];
  /** Names still on "All done, not closed yet", the opened ones taken out. */
  doneNames: SharedName[];
  doneRows: PlanRow[];
  /** Rounds on the all-done line, opened or not, that have an ask. */
  doneWaiting: number;
  /** Rounds on the all-done line, opened or not. */
  doneCount: number;
}

const asRound = (round: FeedRound): Round => round as Round;

/** The board narrowed to one project: its rounds, and the asks and doing that belong to
 * them. The strip's recent builds stay, so a caller that draws the strip passes the
 * whole board. `null` is every project. */
export function boardForProject(board: Board, project: string | null): Board {
  if (project === null) return board;
  const rounds = board.rounds.filter((one) => one.project === project);
  const names = new Set(rounds.map((one) => one.name));
  const holds = (holder: string): boolean => names.has(holder) || holder === project;
  const waiting = board.waiting;
  return {
    ...board,
    rounds,
    unreadable: board.unreadable.filter((one) => one.name === project || one.name.startsWith(`${project}/`)),
    closed: board.closed.filter((one) => one.project === project),
    doing: board.doing === null ? null : board.doing.filter((one) => names.has(one.round)),
    waiting: {
      ...waiting,
      questions: waiting.questions.filter((one) => holds(one.holder)),
      parked_questions: waiting.parked_questions?.filter((one) => holds(one.holder)),
      decisions: waiting.decisions.filter((one) => holds(one.holder)),
      waits: waiting.waits.filter((one) => names.has(one.round)),
      switches: (waiting.switches ?? []).filter((one) => names.has(one.round)),
    },
  };
}

/** Whether the design is settled. Once `doing` is served, a design still under way is an
 * entry with no stage; before that first board, an unsettled design cell says so, and a
 * column the flow doesn't have counts as settled. */
export function designSettled(round: FeedRound, board: Board): boolean {
  if (board.doing !== null && board.doing !== undefined) {
    return !board.doing.some((one) => one.round === round.name && one.stage === null);
  }
  const design = splitRound(asRound(round), board.columns).design;
  for (const id of ["design", "verify-design"]) {
    const cell = design.get(id);
    if (cell && !cell.settled) return false;
  }
  return true;
}

/** Whether a round of its own is done: it closed, or it is open with a settled design, at
 * least one planned build and none left. A round met again while it is already being
 * followed is not done, so two rounds that name each other stop. */
export function roundDone(name: string, board: Board, seen: Set<string> = new Set()): boolean {
  if (seen.has(name)) return false;
  const next = new Set(seen);
  next.add(name);
  if (board.closed.some((one) => one.name === name)) return true;
  if (board.unreadable.some((one) => one.name === name)) return false;
  const round = board.rounds.find((one) => one.name === name);
  if (!round) return false;
  const builds = splitRound(asRound(round), board.columns).builds;
  if (!designSettled(round, board) || builds.length === 0) return false;
  return builds.every((build) => buildDone(build, board, next));
}

function buildDone(build: Build, board: Board, seen: Set<string>): boolean {
  // A stage that is a round of its own is one box, done when that round is done.
  if (build.line.round) return roundDone(build.line.round, board, seen);
  return build.status === LANDED;
}

/** The column a build sits in: 1 when nothing in the plan comes before it, otherwise one
 * past the furthest build it waits for. A line that would close a loop is left out. */
function columnOf(builds: readonly Build[]): Map<string, number> {
  const ids = new Set(builds.map((one) => one.id));
  const byId = new Map(builds.map((one) => [one.id, one]));
  const memo = new Map<string, number>();
  const visiting = new Set<string>();
  const column = (id: string): number => {
    const known = memo.get(id);
    if (known !== undefined) return known;
    visiting.add(id);
    const after = (byId.get(id)?.line.after ?? []).filter((one) => ids.has(one));
    let furthest = 0;
    let any = false;
    for (const earlier of after) {
      // Still walking toward this build: the edge closes a loop, so it adds no column.
      if (visiting.has(earlier) && !memo.has(earlier)) continue;
      any = true;
      furthest = Math.max(furthest, column(earlier));
    }
    visiting.delete(id);
    const made = any ? furthest + 1 : 1;
    memo.set(id, made);
    return made;
  };
  for (const build of builds) column(build.id);
  return memo;
}

/** Done boxes first, then the ones left, each group in path order. Within a column the
 * plan's own order stands; the path's crossing sort is not this row. */
function boxesOfRound(round: FeedRound, board: Board): Box[] {
  const builds = splitRound(asRound(round), board.columns).builds;
  const columns = columnOf(builds);
  const seen = new Set<string>([round.name]);
  const ordered = builds.map((build, at) => ({ build, at, column: columns.get(build.id) ?? 1 }))
    .sort((a, b) => a.column - b.column || a.at - b.at)
    .map((one) => one.build);
  const done = (build: Build): boolean => buildDone(build, board, new Set(seen));
  return [...ordered.filter(done), ...ordered.filter((build) => !done(build))]
    .map((build) => ({ stage: build.id, done: done(build) }));
}

/** What nobody has picked up, in the open part's words. */
export function stallWords(stall: Stall): string {
  const who = stall.scope || stall.name;
  let text = `Nobody has taken the ${stall.step} of ${who}.`;
  const told = stall.delivery.filter((one) => one.delivery);
  if (told.length) {
    const detail = told.map((one) => {
      const name = one.to ?? "owner";
      return one.why ? `${name} ${one.delivery} (${one.why})` : `${name} ${one.delivery}`;
    }).join(", ");
    text += ` Its lead was told: ${detail}.`;
  }
  return text;
}

function closeWaits(round: FeedRound, board: Board, boxes: readonly Box[]): string[] {
  if (boxes.length === 0 || boxes.some((one) => !one.done) || !designSettled(round, board)) return [];
  const made: string[] = [];
  for (const [id, cell] of splitRound(asRound(round), board.columns).close) {
    if (!cell.settled) made.push(board.columns.find((column) => column.id === id)?.label ?? id);
  }
  if (board.waiting.waits.some((one) => one.round === round.name)) made.push("a fix");
  if ((board.waiting.switches ?? []).some((one) => one.round === round.name)) made.push("a switch");
  return made;
}

function notesOf(round: FeedRound, board: Board, boxes: readonly Box[]): RowNotes {
  return {
    holds: holdLines(round.on_hold),
    stalls: (round.stalls ?? []).map((stall) => ({ key: `${stall.scope}:${stall.step}`, text: stallWords(stall) })),
    off: switchesOf(board, round.name).map((one) => one.what),
    closeWaits: closeWaits(round, board, boxes),
  };
}

function hasAsk(board: Board, name: string): boolean {
  const waiting = board.waiting;
  return waiting.questions.some((one) => one.holder === name)
    || waiting.decisions.some((one) => one.holder === name && !one.not_put)
    || waiting.waits.some((one) => one.round === name)
    || (waiting.switches ?? []).some((one) => one.round === name);
}

/** The sentence over the rows. A stage that is a round of its own counts through that
 * round's builds while the round is open and has some planned, and as one build
 * otherwise. Each build counts once. Where those builds are all done but the round is
 * not, one build is left, so a parent's box and this sentence agree. */
export function sentenceOf(board: Board): string {
  const plans = new Map(board.rounds.map((round) => [round.name, splitRound(asRound(round), board.columns).builds]));
  const children = new Set<string>();
  for (const builds of plans.values()) {
    for (const build of builds) {
      if (build.line.round) children.add(build.line.round);
    }
  }
  const counted = new Set<string>();
  let done = 0;
  let left = 0;
  const consider = (name: string, seen: Set<string>): void => {
    if (seen.has(name)) {
      left += 1;
      return;
    }
    if (counted.has(name)) return;
    counted.add(name);
    const builds = plans.get(name);
    if (!builds?.length) {
      if (children.has(name)) {
        if (roundDone(name, board)) done += 1;
        else left += 1;
      }
      return;
    }
    const deeper = new Set(seen);
    deeper.add(name);
    const beforeDone = done;
    const beforeLeft = left;
    for (const build of builds) {
      if (build.line.round) consider(build.line.round, deeper);
      else if (build.status === LANDED) done += 1;
      else left += 1;
    }
    const added = (done - beforeDone) + (left - beforeLeft);
    if (children.has(name) && added > 0 && left === beforeLeft && !roundDone(name, board)) left += 1;
  };
  for (const round of board.rounds) consider(round.name, new Set());
  const total = done + left;
  const leftWords = left === 1 ? "1 is left" : `${left} are left`;
  return `${done} of ${count(total, "build")} ${total === 1 ? "is" : "are"} done. ${leftWords}.`;
}

const byName = (a: { slug: string; name: string }, b: { slug: string; name: string }): number =>
  a.slug.localeCompare(b.slug) || a.name.localeCompare(b.name);

function projectOf(name: string): string {
  const at = name.indexOf("/");
  return at === -1 ? name : name.slice(0, at);
}

/** The rounds section of one board. `open` holds the rounds the page has open, so a name
 * on a shared line that was opened is a row in that line's place. */
export function boxesOf(board: Board, open: ReadonlySet<string>): BoxesView {
  const rows: PlanRow[] = [];
  const designing: FeedRound[] = [];
  const done: FeedRound[] = [];
  for (const round of board.rounds) {
    const boxes = boxesOfRound(round, board);
    const left = boxes.filter((one) => !one.done).length;
    if (boxes.length > 0 && left > 0) rows.push(planRow(round, board, boxes));
    else if (boxes.length === 0 || !designSettled(round, board)) designing.push(round);
    else done.push(round);
  }
  const listed = [
    ...rows.map((one) => one.slug),
    ...board.unreadable.map((one) => slugOf(one.name)),
    ...designing.map((one) => one.slug),
    ...done.map((one) => one.slug),
  ];
  const shared = new Set(listed.filter((slug, at) => listed.indexOf(slug) !== at));
  const show = (slug: string): boolean => shared.has(slug);
  for (const row of rows) {
    row.showProject = show(row.slug);
    row.label = rowLabel(row);
  }
  const nameOf = (round: FeedRound): SharedName => ({
    name: round.name, slug: round.slug, project: round.project, showProject: show(round.slug),
    label: show(round.slug) ? `${round.project}/${round.slug}` : round.slug,
  });
  const opened = (round: FeedRound): PlanRow => {
    const boxes = boxesOfRound(round, board);
    const row = planRow(round, board, boxes);
    row.showProject = show(row.slug);
    row.label = rowLabel(row);
    return row;
  };
  designing.sort(byName);
  done.sort(byName);
  rows.sort((a, b) => a.left - b.left || b.done - a.done || byName(a, b));
  const unreadable: UnreadableRow[] = board.unreadable.map((one) => ({
    name: one.name, slug: slugOf(one.name), project: projectOf(one.name), showProject: show(slugOf(one.name)),
    reason: one.reason, fix: one.fix,
  }));
  return {
    sentence: sentenceOf(board),
    rows, unreadable,
    designing: designing.filter((one) => !open.has(one.name)).map(nameOf),
    designingRows: designing.filter((one) => open.has(one.name)).map(opened),
    doneNames: done.filter((one) => !open.has(one.name)).map(nameOf),
    doneRows: done.filter((one) => open.has(one.name)).map(opened),
    doneWaiting: done.filter((one) => hasAsk(board, one.name)).length,
    doneCount: done.length,
  };
}

function planRow(round: FeedRound, board: Board, boxes: Box[]): PlanRow {
  const done = boxes.filter((one) => one.done).length;
  const row: PlanRow = {
    name: round.name, slug: round.slug, project: round.project, showProject: false,
    description: round.description, boxes, done, left: boxes.length - done, label: "",
    notes: notesOf(round, board, boxes),
  };
  row.label = rowLabel(row);
  return row;
}

function rowLabel(row: Pick<PlanRow, "showProject" | "project" | "slug" | "done" | "boxes" | "left">): string {
  const who = row.showProject ? `${row.project}/${row.slug}` : row.slug;
  return `${who}, ${row.done} of ${count(row.boxes.length, "build")} done, ${row.left} left`;
}

/** The all-done line, without its button. The second count goes when nobody is waiting. */
export function doneLine(countRounds: number, waiting: number): string {
  const head = `All done, not closed yet: ${countRounds}`;
  if (waiting === 0) return `${head}.`;
  const them = waiting === 1 ? "1 of them waits for you" : `${waiting} of them wait for you`;
  return `${head}, ${them}.`;
}

/** Rows in `order`, then any row the order doesn't name yet. `null` keeps `items`. */
export function keepOrder<T extends { name: string }>(items: readonly T[], order: readonly string[] | null): T[] {
  if (order === null) return [...items];
  const by = new Map(items.map((item) => [item.name, item]));
  const seen = new Set(order);
  const kept: T[] = [];
  for (const name of order) {
    const item = by.get(name);
    if (item) kept.push(item);
  }
  for (const item of items) if (!seen.has(item.name)) kept.push(item);
  return kept;
}

/** The walk's items: the asks list, without switches, which have no answer to walk. */
export function walkItems(board: Board) {
  const open = new Set(board.rounds.map((one) => one.name));
  return asksOf(board).filter((ask) => ask.kind !== "switch").map((ask) => ({
    kind: ask.kind as "question" | "decision" | "wait",
    holder: ask.holder,
    id: ask.id,
    text: ask.text,
    round: open.has(ask.holder) ? ask.holder : null,
  }));
}

/** What the foot says when the walk closes. Switches still in the list are not nothing
 * waiting: the walk simply has no further answer. */
export function walkClosedWords(board: Board): string {
  return asksOf(board).length > 0
    ? "The walk is no longer open"
    : "Nothing waits on you; the walk is no longer open";
}

/** The columns a caller passes through; named so a test can build a board the same way. */
export type { Column };

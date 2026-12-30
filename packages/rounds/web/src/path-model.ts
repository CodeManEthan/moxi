// A round's dependency layout and the state of its boxes. Layout reads only the plan.

import type { Board, Column } from "./feed.ts";
import { LANDED, splitRound, waitWords, type Build, type CommissionWait, type Round } from "./row-model.ts";

export const START = "start";

export type Lane = { kind: "build"; key: string } | { kind: "line"; key: string };

export interface PathLine {
  key: string;
  from: string;
  to: string;
  via: string[];
  loops: boolean;
}

interface Layout {
  columns: Lane[][];
  lines: PathLine[];
}

/** Put each stage after its furthest predecessor. A back edge stays in the drawing,
 * but cannot place a column while its destination is still being placed. */
export function layoutPath(builds: readonly Build[]): Layout {
  const byId = new Map(builds.map((build) => [build.id, build]));
  const positions = new Map([[START, 0]]);
  const visiting = new Set<string>();
  const loops = new Set<string>();
  const after = (id: string) => [...new Set(byId.get(id)?.line.after ?? [])].filter((one) => byId.has(one));
  const columnOf = (id: string): number => {
    const known = positions.get(id);
    if (known !== undefined) return known;
    visiting.add(id);
    let furthest = 0;
    for (const from of after(id)) {
      if (visiting.has(from)) loops.add(`${from}:${id}`);
      else furthest = Math.max(furthest, columnOf(from));
    }
    visiting.delete(id);
    const column = furthest + 1;
    positions.set(id, column);
    return column;
  };
  for (const build of builds) columnOf(build.id);

  const columns: Lane[][] = [[{ kind: "build", key: START }]];
  const lines: PathLine[] = [];
  const gaps: [string, string][][] = [];
  for (const build of builds) {
    const column = positions.get(build.id)!;
    (columns[column] ??= []).push({ kind: "build", key: build.id });
  }
  for (const build of builds) {
    const to = build.id;
    const predecessors = after(to);
    for (const from of predecessors.length ? predecessors : [START]) {
      const key = `${from}:${to}`;
      const loopsBack = loops.has(key);
      const via: string[] = [];
      if (!loopsBack) {
        const first = positions.get(from)!;
        const last = positions.get(to)!;
        let previous = from;
        for (let column = first + 1; column < last; column += 1) {
          const lane = `${key}:${column}`;
          columns[column].push({ kind: "line", key: lane });
          via.push(lane);
          (gaps[column - 1] ??= []).push([previous, lane]);
          previous = lane;
        }
        (gaps[last - 1] ??= []).push([previous, to]);
      }
      lines.push({ key, from, to, via, loops: loopsBack });
    }
  }
  const places = (lanes: readonly Lane[]) => new Map(lanes.map((lane, index) => [lane.key, index]));
  const crossings = (): number => gaps.reduce((total, gap, at) => {
    const left = places(columns[at]);
    const right = places(columns[at + 1]);
    const segments = gap.map(([from, to]) => [left.get(from)!, right.get(to)!]);
    for (const [index, [from, to]] of segments.entries()) {
      for (let next = index + 1; next < segments.length; next += 1) {
        const [otherFrom, otherTo] = segments[next];
        if ((from - otherFrom) * (to - otherTo) < 0) total += 1;
      }
    }
    return total;
  }, 0);
  const sortColumn = (at: number, step: 1 | -1): void => {
    const other = places(columns[at - step]);
    const ours = step === 1 ? 1 : 0;
    const gap = gaps[Math.min(at, at - step)] ?? [];
    const neighbours = new Map<string, number[]>();
    for (const edge of gap) {
      const values = neighbours.get(edge[ours]) ?? [];
      values.push(other.get(edge[1 - ours])!);
      neighbours.set(edge[ours], values);
    }
    const average = (lane: Lane, index: number): number => {
      const values = neighbours.get(lane.key);
      return values ? values.reduce((sum, value) => sum + value, 0) / values.length : index;
    };
    columns[at] = columns[at].map((lane, index) => ({ lane, average: average(lane, index) }))
      .sort((a, b) => a.average - b.average).map(({ lane }) => lane);
  };
  let best = columns.map((one) => [...one]);
  let fewest = crossings();
  for (let pass = 0; pass < 4; pass += 1) {
    for (const step of [1, -1] as const) {
      for (let at = step === 1 ? 1 : columns.length - 2; at >= 0 && at < columns.length; at += step) {
        sortColumn(at, step);
      }
      const found = crossings();
      if (found < fewest) {
        best = columns.map((one) => [...one]);
        fewest = found;
      }
    }
  }
  return { columns: best, lines };
}

const dropped = (name: string, board: Board): boolean =>
  board.closed.some((one) => one.name === name && one.how === "dropped");

export function designSettled(round: Round, board: Board): boolean {
  if (board.doing != null) {
    return !board.doing.some((one) => one.round === round.name && one.stage === null);
  }
  const { design } = splitRound(round, board.columns);
  return ["design", "verify-design"].every((id) => design.get(id)?.settled ?? true);
}

export function roundDone(name: string, board: Board, seen: ReadonlySet<string> = new Set()): boolean {
  if (seen.has(name) || dropped(name, board)) return false;
  if (board.closed.some((one) => one.name === name)) return true;
  const round = board.rounds.find((one) => one.name === name);
  if (!round || !designSettled(round, board)) return false;
  const builds = splitRound(round, board.columns).builds;
  const next = new Set([...seen, name]);
  return builds.length > 0 && builds.every((build) => buildDone(build, board, next));
}

export function buildDone(build: Build, board: Board, seen: ReadonlySet<string>): boolean {
  return build.line.round ? roundDone(build.line.round, board, seen) : build.status === LANDED;
}

export type PathState = "done" | "under way" | "started" | "next" | "later";
export type PathMark = "needs you" | "other round" | "parked";

interface BuildState {
  state: PathState;
  stuck: boolean;
  marks: PathMark[];
  details: string[];
}

export const buildName = (build: Build): string => build.line.branch || build.line.round || build.id;

function waitDetail(wait: CommissionWait, build: Build, round: Round, board: Board): string {
  const { subject } = wait;
  if (!subject) return waitWords(wait, build.line, round);
  if (wait.kind === "after" || wait.kind === "repo") {
    const branch = round.lines.find((line) => line.stage === subject)?.branch;
    return waitWords({ ...wait, subject: branch || subject }, build.line, round);
  }
  if (wait.kind === "need" || wait.kind === "need-gone") {
    const split = subject.lastIndexOf(":");
    if (split !== -1) {
      const name = subject.slice(0, split);
      const stage = subject.slice(split + 1);
      const needed = board.rounds.find((one) => one.name === name)?.lines.find((line) => line.stage === stage);
      if (needed?.branch) {
        const who = `${needed.branch} in ${name}`;
        return wait.kind === "need" ? `waits for ${who}` : `needs ${who}, which will not finish`;
      }
    }
  }
  return waitWords(wait, build.line, round);
}

export function pathState(build: Build, round: Round, board: Board,
                          plan: readonly Build[] = splitRound(round, board.columns).builds): BuildState {
  const child = build.line.round;
  const seen = new Set([round.name]);
  const own = child ? board.rounds.find((one) => one.name === child && !seen.has(child)) : null;
  const unreadable = child ? board.unreadable.find((one) => one.name === child) : null;
  const childDropped = child ? dropped(child, board) : false;
  const doing = (board.doing ?? []).filter((one) => child
    ? own && one.round === child
    : one.round === round.name && one.stage === build.id);
  const waits = build.line.waits ?? [];
  const needs = build.line.needs ?? [];
  const waitingAfter = plan.filter((one) => (build.line.after ?? []).includes(one.id)
    && !buildDone(one, board, seen));
  const parked = doing.some((one) => one.place === "parked")
    || (round.on_hold ?? []).some((one) => one.stage === build.id);
  const started = child ? own || unreadable || seen.has(child) : build.cells.get("commission")?.state === "done";
  let state: PathState;
  if (buildDone(build, board, seen)) state = "done";
  else if (doing.some((one) => one.place === "running")) state = "under way";
  else if (started) state = "started";
  else if (waits.length || waitingAfter.length || needs.some((one) => one.state !== "finished") || parked || childDropped) state = "later";
  else state = "next";

  const stuck = state === "started" && doing.some((one) => one.place === "stuck");
  const marks: PathMark[] = [];
  const details: string[] = [];
  if (state === "started" || state === "later") {
    const needsYou = childDropped || doing.some((one) => one.place === "ask")
      || waits.some((one) => one.kind === "question" || one.kind === "need-gone")
      || needs.some((one) => one.state === "gone");
    if (needsYou) marks.push("needs you");
    if (child || needs.some((one) => one.state === "waiting") || waits.some((one) => one.kind === "need")) {
      marks.push("other round");
    }
    if (parked) marks.push("parked");
    details.push(...waits.map((wait) => waitDetail(wait, build, round, board)));
    if (state === "later") {
      for (const before of waitingAfter) {
        if (!waits.some((wait) => wait.kind === "after" && wait.subject === before.id)) {
          details.push(`waits on ${buildName(before)} to land`);
        }
      }
    }
    for (const need of needs) {
      if (need.state === "finished" || waits.some((wait) => wait.subject === need.need)) continue;
      details.push(waitDetail({ kind: need.state === "gone" ? "need-gone" : "need",
        subject: need.need, reason: "", fix: null }, build, round, board));
    }
    for (const one of doing) {
      if (one.place === "ask" && one.held_by.length) details.push(`held by ${one.held_by.join(", ")}`);
    }
  }
  if (child) {
    details.push(`a round of its own, ${child}`);
    if (unreadable) details.push(`can't read ${child}: ${unreadable.reason}`);
    if (childDropped) details.push(`${child} was dropped`);
  }
  return { state, stuck, marks, details };
}

export function buildStep(build: Build): string {
  return build.failed ?? build.here?.column
    ?? [...build.cells].find(([, cell]) => !cell.settled)?.[0]
    ?? [...build.cells.keys()].at(-1) ?? "commission";
}

/** Round-owned record links, in the board's step order. */
export function roundSteps(round: Round, columns: readonly Column[]): Column[] {
  const { design, close } = splitRound(round, columns);
  return columns.filter((column) => design.has(column.id) || close.has(column.id));
}

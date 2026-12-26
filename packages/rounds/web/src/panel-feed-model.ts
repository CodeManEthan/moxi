// What rounds' part of Home's right side sends the shell, worked out with no DOM so the
// Node tests can read it, from what `/api/feed` gives of the board.
//
// The shell draws it: rounds sends `moxi-panel-feed` with `{tiles, items}` (ui's
// `docs/panels.md`).
//
// - Its one tile is Live: how many of the board's lines have an open build (`live`),
//   `builds` under it; a click opens the feed's Live filter.
// - Its items: each counted open question and each decision put to the operator, with
//   the time it was asked or raised, titled by its round and saying its text; and each
//   build event of the last day (`acts`), titled `<round> <stage>` and saying the act in
//   rounds' words, a `build` or, for what the merge queue did, a `landing`.
// - A question's or a decision's item is keyed and linked by its address on the Rounds
//   page; a build event's is keyed by its round and its line in the round's log, so a
//   push that sends it again replaces it, and it links to its round, which the Rounds
//   page opens also once the round has closed.
//
// A round is named by its slug alone while every round and holder the items name is of
// one project, and as `<project>/<slug>` once they are of more than one. A board rounds
// could not read (`state` `error`) sends nothing, so the shell keeps what it last had.

import { addressRoute } from "./model.ts";
import { excerpt, holderName, PAGE, projectOf } from "./questions-model.ts";

/** The tile's key, label and filter. */
export const LIVE_KEY = "live";
export const LIVE_LABEL = "Live";

/** One build event of the last day, as the route gives it. */
export interface Act {
  round: string;
  project: string;
  stage: string;
  n: number;
  at: string;
  /** `build`, or `landing` for what the merge queue did. */
  kind: "build" | "landing";
  act: string;
}

/** A counted open question or decision, as the route gives it. */
export interface FeedEntry {
  holder: string;
  id: string;
  text: string | null;
  at: string | null;
}

/** What the feed route gives of the board. */
export interface FeedBoard {
  state: string;
  acts: Act[];
  questions: FeedEntry[];
  decisions: FeedEntry[];
  live: number;
}

export interface PanelTile {
  key: string;
  label: string;
  count: number;
  words: string;
  opens: "live";
}

export interface PanelItem {
  key: string;
  at: string;
  kind: "question" | "decision" | "build" | "landing";
  title: string;
  words: string;
  href: string;
}

/** The detail of a `moxi-panel-feed` event. */
export interface PanelFeed {
  tiles: PanelTile[];
  items: PanelItem[];
}

const object = (data: unknown): data is Record<string, unknown> =>
  typeof data === "object" && data !== null && !Array.isArray(data);

const text = (value: unknown): string | null => (typeof value === "string" ? value : null);

function readAct(value: unknown): Act | null {
  if (!object(value)) return null;
  const { round, project, stage, n, at, kind, act } = value;
  if (typeof round !== "string" || typeof project !== "string" || typeof stage !== "string"
      || typeof n !== "number" || !Number.isInteger(n) || typeof at !== "string"
      || (kind !== "build" && kind !== "landing") || typeof act !== "string") return null;
  return { round, project, stage, n, at, kind, act };
}

function readEntry(value: unknown): FeedEntry | null {
  if (!object(value) || typeof value.holder !== "string" || typeof value.id !== "string") return null;
  return { holder: value.holder, id: value.id, text: text(value.text), at: text(value.at) };
}

function listOf<T>(value: unknown, read: (one: unknown) => T | null): T[] {
  return Array.isArray(value) ? value.flatMap((one) => read(one) ?? []) : [];
}

/** The route's value, or null when it holds no board (before the first whole board, or
 * not one at all). An act or entry that isn't one is left out. */
export function parseFeedBoard(data: unknown): FeedBoard | null {
  if (!object(data) || typeof data.state !== "string") return null;
  const live = typeof data.live === "number" && Number.isInteger(data.live) && data.live > 0 ? data.live : 0;
  return { state: data.state, acts: listOf(data.acts, readAct), questions: listOf(data.questions, readEntry),
           decisions: listOf(data.decisions, readEntry), live };
}

/** `1 build` reads `build`, any other count `builds`. */
export function liveWords(n: number): string {
  return n === 1 ? "build" : "builds";
}

/** The Live tile. */
export function liveTile(board: FeedBoard): PanelTile {
  return { key: LIVE_KEY, label: LIVE_LABEL, count: board.live, words: liveWords(board.live), opens: "live" };
}

/** Whether the rounds and holders the items name are of more than one project. */
export function isManyFeed(board: FeedBoard): boolean {
  const projects = new Set([...board.acts.map((one) => one.project),
                            ...[...board.questions, ...board.decisions].map((one) => projectOf(one.holder))]);
  return projects.size > 1;
}

/** The item of a counted question or decision; null for one with no time. */
export function entryItem(kind: "question" | "decision", entry: FeedEntry, many: boolean): PanelItem | null {
  if (entry.at === null) return null;
  const route = addressRoute({ kind, holder: entry.holder, id: entry.id });
  const said = (entry.text ?? "").replace(/\s+/g, " ").trim();
  return { key: route, at: entry.at, kind, title: holderName(entry.holder, many),
           words: excerpt(said || entry.id), href: `${PAGE}${route}` };
}

/** The item of a build event. */
export function actItem(act: Act, many: boolean): PanelItem {
  return { key: `act/${act.round}#${act.n}`, at: act.at, kind: act.kind,
           title: `${holderName(act.round, many)} ${act.stage}`, words: act.act,
           href: `${PAGE}${addressRoute({ kind: "round", round: act.round })}` };
}

/** What rounds sends the shell for `board`, the last value read; null with none or a
 * board in `state` `error`. */
export function panelFeed(board: FeedBoard | null): PanelFeed | null {
  if (board === null || board.state !== "up") return null;
  const many = isManyFeed(board);
  const items = [
    ...board.questions.flatMap((one) => entryItem("question", one, many) ?? []),
    ...board.decisions.flatMap((one) => entryItem("decision", one, many) ?? []),
    ...board.acts.map((one) => actItem(one, many)),
  ];
  return { tiles: [liveTile(board)], items };
}

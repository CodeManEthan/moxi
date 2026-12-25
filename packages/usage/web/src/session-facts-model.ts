// What usage's `session-facts` component reports to Home, and how it reads it, with no DOM
// so the Node tests drive it with a stubbed read and timer. ui's `docs/home.md`, "Facts
// about another module's things", is the contract it fills.
//
// Each fact is one session's context, keyed by its claim, `<harness>/<session id>`, the
// harness as usage names it and the id the harness wrote, which is how launcher and turns
// spell the same session. Its first figure is `{label: "context", value, max, tick}`: the
// newest request's whole prompt in tokens over its window, and the session's own 1x
// restart-point mark, in tokens, as its tick. After it come `{label: "context 1.5x", value}`
// and `{label: "context 2x", value}`, the session's 1.5x and 2x marks in tokens, each only
// when that mark is above 0 tokens; the marks are the session's own, never multiples of the
// 1x one. All of it comes from one `/api/sessions` read. A session whose context or window is
// not known gets no fact, never a 0; with no 1x mark the figure has no tick. usage names no
// limit: where a session's limit sits is the launcher's to say.
//
// The read asks for the sessions with a request in the last `RECENT_HOURS` hours, the
// newest started first, at most `TOP` of them: those are the sessions that can be running.

import type { ApiResult } from "/m/ui/client.js";

import { Feed, parseReport } from "./feed.ts";
import type { Report, SessionRow } from "./feed.ts";

/** The event the `session-facts` component reports to Home with. */
export const HOME_FACTS_EVENT = "moxi-home-facts";
/** How often the read is made again while the document shows, in milliseconds. */
export const READ_EVERY_MS = 60_000;
/** How far back the read looks for a session's requests, in hours. */
export const RECENT_HOURS = 24;
/** The most sessions one read asks for. */
export const TOP = 500;
/** The figure's label. */
export const LABEL = "context";
/** The later marks a fact carries after its context, each as a figure labelled `context`
 * and the mark. */
export const LATER_MARKS = ["1.5x", "2x"] as const;

/** One session's context, as a row figure. */
export interface ContextFigure {
  label: string;
  value: number;
  max: number;
  /** The session's 1x mark in tokens; absent when it has none. */
  tick?: number;
}

/** One of the session's later marks, in tokens, as a count figure. */
export interface MarkFigure {
  label: string;
  value: number;
}

/** One fact Home reads: by claim, the session's context and its later marks. */
export interface HomeFact {
  key: string;
  figures: Array<ContextFigure | MarkFigure>;
}

export interface HomeReport {
  facts: HomeFact[];
}

/** Calls `call` every `ms` milliseconds until the function it returns is called. */
export type Repeat = (ms: number, call: () => void) => () => void;

const repeatTimer: Repeat = (ms, call) => {
  const timer = setInterval(call, ms);
  return () => clearInterval(timer);
};

type Rows = Report<SessionRow>;

const isText = (value: unknown): value is string => typeof value === "string" && value !== "";
const isCount = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;

/** `/api/sessions` for the sessions with a request since `RECENT_HOURS` before `now`
 * (epoch seconds), the newest started first. */
export function sessionsPath(now: number): string {
  const since = new Date((now - RECENT_HOURS * 3600) * 1000).toISOString(); // noqa: MX7 -- a query value for usage's route
  return `api/sessions?${new URLSearchParams({ since, sort: "started", top: String(TOP) }).toString()}`;
}

/** The session a row names, `<harness>/<session id>`; null for a row with no session id. */
export function claimOf(row: Pick<SessionRow, "harness" | "session_id">): string | null {
  return isText(row.harness) && isText(row.session_id) ? `${row.harness}/${row.session_id}` : null;
}

/** The row's context as a figure: null when its tokens or its window is not known. */
export function contextFigure(row: Pick<SessionRow, "context" | "marks">): ContextFigure | null {
  const context = row.context;
  if (context === null || typeof context !== "object") return null;
  if (!isCount(context.tokens) || !isCount(context.window) || context.window <= 0) return null;
  const figure: ContextFigure = { label: LABEL, value: context.tokens, max: context.window };
  const once = Array.isArray(row.marks) ? row.marks.find((mark) => mark?.mark === "1x") : undefined;
  if (once !== undefined && isCount(once.tokens) && once.tokens > 0) figure.tick = once.tokens;
  return figure;
}

/** The row's 1.5x and 2x marks as figures, in that order, each only when it is above 0
 * tokens. */
export function markFigures(row: Pick<SessionRow, "marks">): MarkFigure[] {
  const marks = Array.isArray(row.marks) ? row.marks : [];
  const figures: MarkFigure[] = [];
  for (const name of LATER_MARKS) {
    const found = marks.find((mark) => mark?.mark === name);
    if (found !== undefined && isCount(found.tokens) && found.tokens > 0) {
      figures.push({ label: `${LABEL} ${name}`, value: found.tokens });
    }
  }
  return figures;
}

/** What the component reports to Home for a read: null for none, else a fact for each
 * session with a known context, in the read's order. A claim already given is left out. */
export function homeFacts(rows: Rows | null): HomeReport | null {
  if (rows === null) return null;
  const facts: HomeFact[] = [];
  const seen = new Set<string>();
  for (const row of rows.rows) {
    const key = claimOf(row);
    if (key === null || seen.has(key)) continue;
    seen.add(key);
    const figure = contextFigure(row);
    if (figure !== null) facts.push({ key, figures: [figure, ...markFigures(row)] });
  }
  return { facts };
}

/**
 * Reads `/api/sessions` on `start()`, then every minute until `pause()`. Hands `onReport`
 * what `homeFacts` makes of the last read: after the first read since it was made, then
 * only when that changed. A read that fails, is refused or finds usage gone reports null,
 * and the next good read puts the facts back. After `close()` it reads and reports nothing
 * more, and a read still running is dropped.
 */
export class SessionFactsReads {
  #onReport: (detail: HomeReport | null) => void;
  #repeat: Repeat;
  #feed: Feed<Rows>;
  #stop: (() => void) | null = null;
  /** The last report sent, as JSON; undefined until the first read has ended. */
  #last: string | undefined = undefined;
  #closed = false;

  constructor(read: (path: string) => Promise<ApiResult>, onReport: (detail: HomeReport | null) => void,
              { repeat = repeatTimer, wait, clock = () => Date.now() / 1000 }:
              { repeat?: Repeat; wait?: (ms: number) => Promise<void>; clock?: () => number } = {}) {
    this.#onReport = onReport;
    this.#repeat = repeat;
    this.#feed = new Feed<Rows>(() => read(sessionsPath(clock())), parseReport<SessionRow>, () => this.#report(),
                                wait === undefined ? {} : { wait });
  }

  /** Whether the timer runs. */
  get running(): boolean {
    return this.#stop !== null;
  }

  /** Reads now, then every minute until paused. */
  start(): Promise<void> {
    if (this.#closed) return Promise.resolve();
    if (this.#stop === null) this.#stop = this.#repeat(READ_EVERY_MS, () => void this.#feed.refresh());
    return this.#feed.refresh();
  }

  /** Stops the timer; a read already running still reports. */
  pause(): void {
    this.#stop?.();
    this.#stop = null;
  }

  /** Stops the timer and drops every later answer. */
  close(): void {
    this.pause();
    this.#feed.close();
    this.#closed = true;
  }

  #report(): void {
    const feed = this.#feed;
    if (this.#closed || feed.loading) return;
    const good = feed.failure === null && !feed.gone && feed.refused === null ? feed.value : null;
    const detail = homeFacts(good);
    const text = JSON.stringify(detail);
    if (text === this.#last) return;
    this.#last = text;
    this.#onReport(detail);
  }
}

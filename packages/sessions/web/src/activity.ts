// What a session's thread holds, worked out with no DOM, no Lit and no request so the
// Node tests can read it: the session's own records and, by time among them, the
// activity around it in five kinds, each from the module that holds it.
//
// - The transcript (sessions): your messages and the agent's replies, shown at every
//   level; the records between two messages (tool calls and their results, requests,
//   turn marks, thinking) folded as one line, `N tool calls`; a rule such as a
//   compaction, shown as it is.
// - Hooks (sessions): what a hook added to the agent or refused it, a message the
//   harness says a hook wrote (mail delivered between turns), and, once the records reach
//   the session's start, the hooks that ran before its first turn as one item.
// - Agent mail and For you (comms): each message by or to the name comms bound to the
//   session, inside the span it held the name; one from the name to one of the
//   operator's names is For you, one by the operator is yours and shows at every level.
// - Rounds (rounds): each event of a round the name leads or builds in, one item per
//   event, and the operator's open questions asked in the span, which show at every level.
// - Background (sessions): a subagent's start, and its end where the harness says it; a
//   background shell's start, and its end where one is recorded (`shells.ts`).
//
// Every kind covers the span of the records read so far: an item older than the oldest
// record read is left out until `Earlier` reads back to it. Every string here goes into
// the page as text.

import type { Entry, Row } from "./feed.ts";
import { shellKey } from "./shells.ts";
import type { Shell } from "./shells.ts";
import type { Span } from "./thread.ts";
import { fmtBytes } from "./views.ts";
import type { Item } from "./views.ts";

// -- the kinds ------------------------------------------------------------------------------

/** The five kinds of activity, in the Activity line's order. */
export const KINDS = ["mail", "foryou", "round", "hook", "bg"] as const;
export type Kind = (typeof KINDS)[number];

/** How a kind's items are drawn: not at all, as one line, or as a card. */
export type Level = "hidden" | "minimal" | "shown";

/** Each kind's name on its card and on the Activity line. */
export const KIND_NAMES: Record<Kind, string> = {
  mail: "Agent mail",
  foryou: "For you",
  round: "Rounds",
  hook: "Hooks",
  bg: "Background",
};

/** Each kind's word at the start of its one-line form. */
export const KIND_WORDS: Record<Kind, string> = {
  mail: "Mail",
  foryou: "For you",
  round: "Round",
  hook: "Hook",
  bg: "Background",
};

/** Each kind's colour: one of ui's kind tokens. */
export const KIND_COLOURS: Record<Kind, string> = {
  mail: "var(--moxi-kind-1)",
  foryou: "var(--moxi-kind-3)",
  round: "var(--moxi-kind-4)",
  hook: "var(--moxi-kind-2)",
  bg: "var(--moxi-kind-5)",
};

/** The levels each kind starts at: mail, hooks and background as one line, For you and
 * rounds as cards. */
export const DEFAULT_LEVELS: Readonly<Record<Kind, Level>> = {
  mail: "minimal",
  foryou: "shown",
  round: "shown",
  hook: "minimal",
  bg: "minimal",
};

const LEVEL_NAMES: readonly Level[] = ["hidden", "minimal", "shown"];

/** The item of the browser's storage that keeps the levels: one set for every session. */
export const LEVELS_ITEM = "moxi-sessions-levels";

/** The levels a stored text keeps, each kind it doesn't name, or names with no level,
 * at its default; the defaults for no text or one that can't be read. */
export function parseLevels(text: string | null): Record<Kind, Level> {
  const levels = { ...DEFAULT_LEVELS };
  if (text === null) return levels;
  let stored: unknown;
  try {
    stored = JSON.parse(text);
  } catch {
    return levels;
  }
  if (!isRow(stored)) return levels;
  for (const kind of KINDS) {
    const level = stored[kind];
    if (typeof level === "string" && (LEVEL_NAMES as readonly string[]).includes(level)) levels[kind] = level as Level;
  }
  return levels;
}

/** Whether every kind is hidden, so only the chat shows. */
export function chatOnly(levels: Readonly<Record<Kind, Level>>): boolean {
  return KINDS.every((kind) => levels[kind] === "hidden");
}

/** `Just the chat` hides every kind; once all are hidden the same press reads `Show
 * everything` and shows every kind. */
export const JUST_THE_CHAT = "Just the chat";
export const SHOW_EVERYTHING = "Show everything";

/** The levels after that press. */
export function chatPressed(levels: Readonly<Record<Kind, Level>>): Record<Kind, Level> {
  const level: Level = chatOnly(levels) ? "shown" : "hidden";
  return Object.fromEntries(KINDS.map((kind) => [kind, level])) as Record<Kind, Level>;
}

/** The `Levels` row's three choices for a kind, in order, each with its words. */
export const LEVEL_CHOICES: readonly { level: Level; words: string }[] = [
  { level: "hidden", words: "Hidden" },
  { level: "minimal", words: "Minimal" },
  { level: "shown", words: "Shown" },
];

/** The `Levels` button's words, closed and open. */
export const LEVELS = "Levels";
export const HIDE_LEVELS = "Hide levels";
export const SHOW_ONLY = "Show only";
export const HIDE_ONLY = "Hide only";

/** The line under the `Levels` row. */
export const LEVELS_NOTE = "Minimal is one line per event. Your messages, the agent's replies and questions always show.";

/** A level read from the switch, or null for a value that is none of the three. */
export function levelOf(value: string): Level | null {
  return (LEVEL_NAMES as readonly string[]).includes(value) ? value as Level : null;
}

/** The levels after `Show only` on `kind`: that kind at its level, or shown where it was
 * hidden, and every other kind hidden. */
export function showOnly(levels: Readonly<Record<Kind, Level>>, kind: Kind): Record<Kind, Level> {
  return Object.fromEntries(KINDS.map((one) => [one, one !== kind ? "hidden"
    : levels[one] === "hidden" ? "shown" : levels[one]])) as Record<Kind, Level>;
}

/** The levels after `Hide only` on `kind`: that kind hidden, every other hidden kind
 * shown, and the rest at their levels. */
export function hideOnly(levels: Readonly<Record<Kind, Level>>, kind: Kind): Record<Kind, Level> {
  return Object.fromEntries(KINDS.map((one) => [one, one === kind ? "hidden"
    : levels[one] === "hidden" ? "shown" : levels[one]])) as Record<Kind, Level>;
}

/** Whether `item` is a paired shell start omitted at `minimal`, where the end carries the
 * shell's one line. */
export function omittedAtMinimal(item: ThreadItem, levels: Readonly<Record<Kind, Level>>): boolean {
  return levels.bg === "minimal" && item.type === "shell" && !item.ended && item.paired;
}

/** How many of the thread's items are of each kind, drawn or hidden. When `levels` has
 * Background at `minimal`, a shell with both its start and its end in the thread counts
 * once, matching its one line. */
export function countsOf(items: readonly ThreadItem[], levels?: Readonly<Record<Kind, Level>>): Record<Kind, number> {
  const counts = Object.fromEntries(KINDS.map((kind) => [kind, 0])) as Record<Kind, number>;
  for (const item of items) {
    if (levels !== undefined && omittedAtMinimal(item, levels)) continue;
    const kind = kindOf(item);
    if (kind !== null) counts[kind] += 1;
  }
  return counts;
}

// -- comms' mail ---------------------------------------------------------------------------

/** One recipient's row of a message in comms' books. */
export interface Delivery {
  qualified: string;
  state: string;
  held: boolean;
}

/** One message from comms, with any separate quotes and question joined to its text. */
export interface Mail {
  message_id: string;
  at: number;
  author: string;
  author_tier: string;
  to: string[];
  posture: string | null;
  text: string | null;
  withdrawn: boolean;
  rows: Delivery[];
}

/** One page of comms' `/api/thread`: its messages, oldest first, and whether there are
 * more before them. */
export interface MailPage {
  messages: Mail[];
  more: boolean;
}

/** How many messages one read of comms' thread asks for: its most. */
export const MAIL_LIMIT = 100;
/** The most pages of one name's mail one read goes back through. */
export const MAIL_PAGES = 10;

const isRow = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const isText = (value: unknown): value is string => typeof value === "string";
const words = (value: unknown): string[] => (Array.isArray(value) ? value.filter(isText) : []);

/** comms' read of every message by or to `name`, the newest `MAIL_LIMIT` below `before`
 * (a message id; null for the newest), relative to comms' page. */
export function mailPath(name: string, before: string | null = null): string {
  const query = new URLSearchParams({ a: name, limit: String(MAIL_LIMIT) });
  if (before !== null) query.set("before", before);
  return `api/thread?${query}`;
}

/** comms' read of the mail state, which names the operator's addresses. */
export const MAIL_STATE_PATH = "api/mail-state";

/** The wording follows comms' `messageText`. */
function mailText({ text, said, asked, author_tier }: Record<string, unknown>): string | null {
  if (!isText(text)) return null;
  const quotes = words(said);
  if (quotes.length === 0) return text;
  const label = author_tier === "operator" ? "Your words" : "Quotes you";
  const question = isText(asked) ? ` Asked: "${asked}"` : "";
  const line = `${label}: ${quotes.map((quote) => `"${quote}"`).join(" ")}${question}`;
  return text === "" ? line : `${text}\n${line}`;
}

function parseMail(item: unknown): Mail | null {
  if (!isRow(item) || !isText(item.message_id) || !finite(item.at) || !isText(item.author)) return null;
  const rows = Array.isArray(item.rows) ? item.rows.filter(isRow).filter((row) => isText(row.qualified) && isText(row.state)) : [];
  return {
    message_id: item.message_id,
    at: item.at,
    author: item.author,
    author_tier: isText(item.author_tier) ? item.author_tier : "",
    to: words(item.to),
    posture: isText(item.posture) ? item.posture : null,
    text: mailText(item),
    withdrawn: item.withdrawn === true,
    rows: rows.map((row) => ({ qualified: row.qualified as string, state: row.state as string, held: row.held === true })),
  };
}

/** A `/api/thread` answer as a page; null for one that isn't one or whose state is not
 * `up`. */
export function parseMailPage(data: unknown): MailPage | null {
  if (!isRow(data) || data.state !== "up" || !Array.isArray(data.messages)) return null;
  const messages: Mail[] = [];
  for (const item of data.messages) {
    const mail = parseMail(item);
    if (mail === null) return null;
    messages.push(mail);
  }
  messages.sort((a, b) => a.at - b.at);
  return { messages, more: isRow(data.earlier) };
}

/** The operator's addresses a `/api/mail-state` answer names; null for one that isn't
 * one or whose state is not `up`. */
export function parseOperators(data: unknown): string[] | null {
  if (!isRow(data) || data.state !== "up" || !Array.isArray(data.operator_names)) return null;
  return words(data.operator_names);
}

/** What a message is to the session holding `name`: `yours` (the operator wrote it),
 * `foryou` (the name wrote it to one of the operator's addresses), else `mail`. */
export function mailKind(mail: Mail, name: string, operators: ReadonlySet<string>): "yours" | "foryou" | "mail" {
  if (mail.author_tier === "operator" || operators.has(mail.author)) return "yours";
  if (mail.author === name && mail.to.some((tag) => tag === "operator" || operators.has(tag))) return "foryou";
  return "mail";
}

/** How a message of yours reached `name`: comms' row for it, or none once it has had it. */
export function deliveryWords(mail: Mail, name: string): string {
  if (mail.withdrawn) return "taken back";
  const row = mail.rows.find((one) => one.qualified === name);
  if (row === undefined) return "delivered";
  switch (row.state) {
    case "waiting": return row.held ? "waiting, held for its next turn" : "waiting";
    case "handed":
    case "in_digest": return "in its session, read when the turn ends";
    default: return `not delivered: ${row.state}`;
  }
}

/** The span a read of one name's activity covers: from the later of the span's start and
 * the oldest record read, to the span's end (null while it is open); null when the span
 * ended before that oldest record. */
export function spanBounds(span: Span, loadedFrom: number): { since: number; until: number | null } | null {
  if (span.until !== null && span.until < loadedFrom) return null;
  return { since: Math.max(span.from, loadedFrom), until: span.until };
}

// -- rounds' read of a name ----------------------------------------------------------------

/** One event of a round the name is on. */
export interface RoundEvent {
  round: string;
  stage: string | null;
  step: string | null;
  at: number;
  words: string;
}

/** One of the operator's open questions, as rounds holds it: the round or project that
 * holds it, its id, its text, and when it was asked. */
export interface Question {
  holder: string;
  id: string;
  text: string | null;
  at: number;
}

/** A round the name is on, and the step it is at; `step` is null once it has ended or
 * where rounds gives none. */
export interface NamedRound {
  round: string;
  step: { step: string; stage: string | null; state: string | null } | null;
}

/** What rounds says of one name in one span. */
export interface Named {
  rounds: NamedRound[];
  events: RoundEvent[];
  questions: Question[];
}

const isoOf = (at: number): string => new Date(at * 1000).toISOString(); // noqa: MX7 -- a query value for rounds' route
const timeOf = (value: unknown): number | null => {
  if (!isText(value) || value === "") return null;
  const ms = Date.parse(value);
  return Number.isFinite(ms) ? ms / 1000 : null;
};

/** rounds' read of `name` from `since` to `until` (null: to now), relative to rounds' page. */
export function namedPath(name: string, since: number, until: number | null): string {
  const query = new URLSearchParams({ name, since: isoOf(since) });
  if (until !== null) query.set("until", isoOf(until));
  return `api/name?${query}`;
}

/** A `/api/name` answer; null for one that isn't one or whose state is not `up`. An
 * event or question with no readable time is left out. */
export function parseNamed(data: unknown): Named | null {
  if (!isRow(data) || data.state !== "up" || !Array.isArray(data.events) || !Array.isArray(data.questions)) return null;
  const events: RoundEvent[] = [];
  for (const item of data.events) {
    const at = isRow(item) ? timeOf(item.at) : null;
    if (!isRow(item) || at === null || !isText(item.round)) continue;
    events.push({
      round: item.round,
      stage: isText(item.stage) && item.stage !== "" ? item.stage : null,
      step: isText(item.step) && item.step !== "" ? item.step : null,
      at,
      words: isText(item.words) ? item.words : "",
    });
  }
  const questions: Question[] = [];
  for (const item of data.questions) {
    const at = isRow(item) ? timeOf(item.at) : null;
    if (!isRow(item) || at === null || !isText(item.holder) || !isText(item.id)) continue;
    questions.push({ holder: item.holder, id: item.id, text: isText(item.text) ? item.text : null, at });
  }
  const rounds: NamedRound[] = [];
  for (const item of Array.isArray(data.rounds) ? data.rounds : []) {
    if (!isRow(item) || !isText(item.round)) continue;
    const step = isRow(item.step) && isText(item.step.step) && item.step.step !== "" && !isRow(item.ended) ? {
      step: item.step.step,
      stage: isText(item.step.stage) && item.step.stage !== "" ? item.step.stage : null,
      state: isText(item.step.state) && item.step.state !== "" ? item.step.state : null,
    } : null;
    rounds.push({ round: item.round, step });
  }
  return { rounds, events, questions };
}

/** The steps the rounds a name is on are at: `atlas/tooltips B1 · build, waiting`, one
 * per round that has one, joined; null with none. */
export function roundNowWords(rounds: readonly NamedRound[]): string | null {
  const steps = rounds.flatMap(({ round, step }) => {
    if (step === null) return [];
    const where = step.stage !== null ? `${round} ${step.stage}` : round;
    return [`${where} · ${step.state !== null ? `${step.step}, ${step.state}` : step.step}`];
  });
  return steps.length ? steps.join("; ") : null;
}

/** The open questions of every span read, each once. */
export function openQuestions(named: readonly { named: Named }[]): Question[] {
  const seen = new Map<string, Question>();
  for (const { named: one } of named) {
    for (const question of one.questions) seen.set(`${question.holder}/${question.id}`, question);
  }
  return [...seen.values()];
}

// -- turns' kept hook results --------------------------------------------------------------

/** One hook result turns kept for a session whose harness's own record doesn't mark it (an
 * OpenCode refusal), as turns' `/api/hooks` sends it: when, the hook's event, the tool
 * and the harness's id for the call, `refused` or `added`, and the text, cut where turns
 * cut it, with the whole text's size in bytes. */
export interface KeptHook {
  at: number;
  event: string | null;
  tool: string | null;
  tool_use_id: string;
  outcome: string;
  text: string | null;
  text_bytes: number;
}

/** turns' read of the hook results it kept for `session` of `harness` after `since`
 * (epoch seconds; every one kept when null), relative to turns' page. */
export function hooksPath(harness: string, session: string, since: number | null): string {
  const query = new URLSearchParams({ harness, session_id: session });
  if (since !== null) query.set("since", String(since));
  return `api/hooks?${query}`;
}

/** The records of a `/api/hooks` answer, oldest first; null for one that isn't one. A
 * record with no readable time, call or outcome is left out. */
export function parseKept(data: unknown): KeptHook[] | null {
  if (!isRow(data) || !Array.isArray(data.records)) return null;
  return data.records.filter(isRow).flatMap((one) => (
    finite(one.at) && isText(one.tool_use_id) && isText(one.outcome)
      ? [{
        at: one.at,
        event: isText(one.event) && one.event !== "" ? one.event : null,
        tool: isText(one.tool) && one.tool !== "" ? one.tool : null,
        tool_use_id: one.tool_use_id,
        outcome: one.outcome,
        text: isText(one.text) ? one.text : null,
        text_bytes: finite(one.text_bytes) ? one.text_bytes : 0,
      }]
      : []));
}

/** Where a kept text was cut, `cut at 8,000 characters of 12.4 KB`; null for a text kept
 * whole or hidden. */
export function keptCut(hook: KeptHook): string | null {
  if (hook.text === null || new TextEncoder().encode(hook.text).length >= hook.text_bytes) return null;
  return `cut at ${[...hook.text].length.toLocaleString("en-US")} characters of ${fmtBytes(hook.text_bytes)}`;
}

// -- the thread ----------------------------------------------------------------------------

/** A hook record before the session's first turn, as sessions' `/api/session` sends it. */
export interface StartHook {
  time: number | null;
  event: string | null;
  label: string | null;
  outcome: string;
  text: string | null;
  text_bytes: number;
  truncated: boolean;
}

/** The start hooks of an `/api/session` answer; null where it sends none. */
export function startHooksOf(answer: unknown): StartHook[] | null {
  if (!isRow(answer) || !Array.isArray(answer.start_hooks)) return null;
  return answer.start_hooks.filter(isRow).map((hook) => ({
    time: finite(hook.time) ? hook.time : null,
    event: isText(hook.event) ? hook.event : null,
    label: isText(hook.label) ? hook.label : null,
    outcome: isText(hook.outcome) ? hook.outcome : "added",
    text: isText(hook.text) ? hook.text : null,
    text_bytes: finite(hook.text_bytes) ? hook.text_bytes : 0,
    truncated: hook.truncated === true,
  }));
}

/** One item of the thread. `key` is stable for the item while the page is open; `at` is
 * when it happened, epoch seconds (null for a record its harness gave no time). */
export type ThreadItem =
  | { type: "record"; key: string; at: number | null; item: Item; who: "you" | "agent" | null }
  | { type: "tools"; key: string; at: number | null; calls: number; items: Item[] }
  | { type: "hook"; key: string; at: number | null; kind: "hook"; row: Row }
  | { type: "delivered"; key: string; at: number | null; kind: "hook"; item: Item }
  | { type: "start"; key: string; at: number | null; kind: "hook"; hooks: StartHook[] }
  | { type: "kept"; key: string; at: number; kind: "hook"; hook: KeptHook }
  | { type: "mail"; key: string; at: number; kind: "mail" | "foryou"; mail: Mail; name: string }
  | { type: "yours"; key: string; at: number; mail: Mail; name: string }
  | { type: "round"; key: string; at: number; kind: "round"; event: RoundEvent; newest: boolean }
  | { type: "question"; key: string; at: number; question: Question; name: string }
  | { type: "bg"; key: string; at: number; kind: "bg"; agent: Entry; ended: boolean }
  | { type: "shell"; key: string; at: number; kind: "bg"; shell: Shell; ended: boolean; paired: boolean };

/** An item that always has a time: one from another module's read, a subagent's or a
 * shell's. */
type Timed = Extract<ThreadItem, { at: number }>;

/** The kind of an item, or null for one shown at every level. */
export function kindOf(item: ThreadItem): Kind | null {
  return "kind" in item ? item.kind : null;
}

/** What the thread is made of. */
export interface ThreadFacts {
  /** The records read so far, oldest first, as the window and its earlier pages sent them. */
  rows: readonly Row[];
  /** The items `pages` made of those rows, one per row, in the same order. */
  items: readonly Item[];
  /** Whether the records reach the session's start. */
  atStart: boolean;
  /** sessions' start hooks; null where it sent none. */
  startHooks: readonly StartHook[] | null;
  /** turns' kept hook results for the session, oldest first; null when unread. */
  kept: readonly KeptHook[] | null;
  /** comms' mail for each span read, with the operator's addresses; null when unread. */
  mail: { span: Span; messages: readonly Mail[] }[] | null;
  operators: ReadonlySet<string>;
  /** rounds' read of each span; null when unread. */
  named: { span: Span; named: Named }[] | null;
  /** sessions' subagents; null when unlisted. */
  subagents: readonly Entry[] | null;
  /** sessions' shells; null (or left out) when unread. */
  shells?: readonly Shell[] | null;
}

/** The time of the oldest record read that has one; null with none. */
export function loadedFrom(rows: readonly Row[]): number | null {
  for (const row of rows) if (finite(row.time)) return row.time;
  return null;
}

/** Whether a record is one of those folded between two messages. */
const folds = (item: Item): boolean =>
  item.type === "call" || item.type === "result" || item.type === "request" || item.type === "note"
  || (item.type === "rule" && item.marker !== "compaction" && item.marker !== "synthetic"
      && item.marker !== "turn_aborted" && item.marker !== "rollback")
  || (item.type === "message" && item.reasoning);

/** What names one start hook and the hook record it stands for alike. */
function startHookKey(time: number | null, event: string | null,
                      outcome: string, text: string | null, textBytes: number): string {
  return JSON.stringify([time, event, outcome, text, textBytes]);
}

/** Whether a record is a tool call or its result, with the harness's id for the call. */
const isCall = (row: Row): row is Row & { call_id: string } =>
  (row.kind === "tool_call" || row.kind === "tool_result") && isText(row.call_id);

/** A kept hook result's item. */
const keptItem = (hook: KeptHook): Extract<ThreadItem, { type: "kept" }> =>
  ({ type: "kept", key: `kept:${hook.tool_use_id}:${hook.at}`, at: hook.at, kind: "hook", hook }); // noqa: MX7 -- a stable item key

/** Each kept hook result whose call is among the records read, by the index of the record
 * it follows: the call's last record (its result where that is read, else the call). */
function keptOnCalls(rows: readonly Row[], kept: readonly KeptHook[] | null): Map<number, KeptHook[]> {
  const placed = new Map<number, KeptHook[]>();
  if (kept === null || !kept.length) return placed;
  const last = new Map<string, number>();
  rows.forEach((row, index) => {
    if (isCall(row)) last.set(row.call_id, index);
  });
  for (const hook of kept) {
    const index = last.get(hook.tool_use_id);
    if (index !== undefined) placed.set(index, [...(placed.get(index) ?? []), hook]);
  }
  return placed;
}

/** The kept hook results whose call is not among the records read, from `from` on, as items
 * placed by their time, oldest first. */
function keptByTime(rows: readonly Row[], kept: readonly KeptHook[], from: number): Extract<ThreadItem, { type: "kept" }>[] {
  const calls = new Set(rows.flatMap((row) => (isCall(row) ? [row.call_id] : [])));
  return kept.filter((hook) => hook.at >= from && !calls.has(hook.tool_use_id))
    .sort((a, b) => a.at - b.at).map(keptItem);
}

/** The records of a page that draws them as they are rather than as a thread (a session
 * the list doesn't hold, such as an OpenCode child session), with turns' kept hook results
 * among them, placed as the thread places them: each after its call's last record, or by
 * its time inside the records' span where its call isn't read. */
export function keptAmong(rows: readonly Row[], items: readonly Item[], kept: readonly KeptHook[]): ThreadItem[] {
  const onCalls = keptOnCalls(rows, kept);
  const from = loadedFrom(rows);
  const timed = from !== null ? keptByTime(rows, kept, from) : [];
  const out: ThreadItem[] = [];
  let next = 0;
  rows.forEach((row, index) => {
    const at = finite(row.time) ? row.time : null;
    while (at !== null && next < timed.length && timed[next].at < at) out.push(timed[next++]);
    out.push({ type: "record", key: items[index].key, at, item: items[index], who: null });
    out.push(...(onCalls.get(index) ?? []).map(keptItem));
  });
  out.push(...timed.slice(next));
  return out;
}

/** The transcript's part of the thread: its records, the folded runs between messages,
 * and its hook items, turns' kept ones each after its call. */
function transcriptItems(facts: ThreadFacts): ThreadItem[] {
  const out: ThreadItem[] = [];
  const onCalls = keptOnCalls(facts.rows, facts.kept);
  let run: { items: Item[]; at: number | null; key: string } | null = null;
  let last: number | null = null;
  const close = (): void => {
    if (run === null) return;
    const calls = run.items.filter((item) => item.type === "call").length;
    out.push({ type: "tools", key: `tools:${run.key}`, at: run.at, calls, items: run.items });
    run = null;
  };
  // The start hooks stand for the hook records they name, wherever those records
  // sit: a harness that opens a turn before its hooks write them gives those records
  // the first turn's id, so the turn's id cannot tell them apart.
  const stoodFor = new Map<string, number>();
  if (facts.atStart && facts.startHooks !== null) {
    for (const hook of facts.startHooks) {
      const key = startHookKey(hook.time, hook.event, hook.outcome, hook.text, hook.text_bytes);
      stoodFor.set(key, (stoodFor.get(key) ?? 0) + 1);
    }
  }
  const place = (index: number): void => {
    const kept = onCalls.get(index);
    if (kept === undefined) return;
    close();
    out.push(...kept.map(keptItem));
  };
  facts.rows.forEach((row, index) => {
    const item = facts.items[index];
    const at = finite(row.time) ? row.time : last;
    if (finite(row.time)) last = row.time;
    if (row.kind === "hook") {
      const key = startHookKey(finite(row.time) ? row.time : null, row.event ?? null,
                               row.outcome ?? "added", row.text ?? null, row.text_bytes ?? 0);
      const left = stoodFor.get(key) ?? 0;
      if (left > 0) {
        stoodFor.set(key, left - 1);
        return;
      }
      close();
      out.push({ type: "hook", key: item.key, at, kind: "hook", row });
      return;
    }
    if (folds(item)) {
      if (run === null) run = { items: [], at, key: item.key };
      run.items.push(item);
      place(index);
      return;
    }
    close();
    if (item.type === "message" && row.writer === "hook") {
      out.push({ type: "delivered", key: item.key, at, kind: "hook", item });
      return;
    }
    const who = item.type !== "message" ? null : row.writer === "person" ? "you" : row.writer === "model" ? "agent" : null;
    out.push({ type: "record", key: item.key, at, item, who });
  });
  close();
  if (facts.atStart && facts.startHooks !== null && facts.startHooks.length) {
    const at = facts.startHooks.find((hook) => hook.time !== null)?.time ?? loadedFrom(facts.rows);
    out.unshift({ type: "start", key: "start", at, kind: "hook", hooks: [...facts.startHooks] });
  }
  return out;
}

/** The activity around the transcript in the span read, oldest first: turns' kept hook
 * results whose call is not among the records read are placed by their time. */
function activityItems(facts: ThreadFacts, from: number): Timed[] {
  const out: Timed[] = [...keptByTime(facts.rows, facts.kept ?? [], from)];
  const inside = (at: number, span: Span): boolean => at >= from && at >= span.from && (span.until === null || at <= span.until);
  const seenMail = new Set<string>();
  for (const { span, messages } of facts.mail ?? []) {
    for (const mail of messages) {
      if (!inside(mail.at, span) || seenMail.has(mail.message_id)) continue;
      seenMail.add(mail.message_id);
      const kind = mailKind(mail, span.qualified, facts.operators);
      const key = `mail:${mail.message_id}`;
      out.push(kind === "yours" ? { type: "yours", key, at: mail.at, mail, name: span.qualified }
        : { type: "mail", key, at: mail.at, kind, mail, name: span.qualified });
    }
  }
  const seenQuestions = new Set<string>();
  const events: RoundEvent[] = [];
  for (const { span, named } of facts.named ?? []) {
    for (const event of named.events) if (inside(event.at, span)) events.push(event);
    for (const question of named.questions) {
      const key = `${question.holder}/${question.id}`;
      if (!inside(question.at, span) || seenQuestions.has(key)) continue;
      seenQuestions.add(key);
      out.push({ type: "question", key: `question:${key}`, at: question.at, question, name: span.qualified });
    }
  }
  events.sort((a, b) => a.at - b.at);
  // An event's key is what it says, never its place among those read, so reading earlier
  // events keeps each card's key; one said twice is one item.
  const keyed = new Map<string, RoundEvent>();
  for (const event of events) keyed.set(`round:${event.round}:${event.stage ?? ""}:${event.at}:${event.words}`, event); // noqa: MX7 -- a key
  const newest = new Map<string, RoundEvent>();
  for (const event of keyed.values()) newest.set(event.round, event);
  for (const [key, event] of keyed) {
    out.push({ type: "round", key, at: event.at, kind: "round", event, newest: newest.get(event.round) === event });
  }
  for (const agent of facts.subagents ?? []) {
    if (finite(agent.started) && agent.started >= from) {
      out.push({ type: "bg", key: `bg:${agent.agent_id}:start`, at: agent.started, kind: "bg", agent, ended: false });
    }
    const end = agent.ended?.at;
    if (finite(end) && end >= from) {
      out.push({ type: "bg", key: `bg:${agent.agent_id}:end`, at: end, kind: "bg", agent, ended: true });
    }
  }
  // A shell's start, where its start was seen, and its end, where one is recorded. A start
  // whose end is in the thread too is `paired`: its one line is drawn on the end.
  for (const shell of facts.shells ?? []) {
    const key = `shell:${shellKey(shell)}`;
    const ended = shell.status !== "open" && shell.ended_at !== null && shell.ended_at >= from;
    if (shell.started_at !== null && shell.noted_at !== null && shell.noted_at >= from) {
      out.push({ type: "shell", key: `${key}:start`, at: shell.noted_at, kind: "bg", shell, ended: false, paired: ended });
    }
    if (ended) {
      out.push({ type: "shell", key: `${key}:end`, at: shell.ended_at as number, kind: "bg", shell, ended: true, paired: true });
    }
  }
  return out.sort((a, b) => a.at - b.at);
}

/** The thread: the transcript's items in their own order, and the activity of the span
 * they cover set among them by time, each before the first record that came after it. */
export function threadOf(facts: ThreadFacts): ThreadItem[] {
  const own = transcriptItems(facts);
  const from = loadedFrom(facts.rows);
  if (from === null) return own;
  const others = activityItems(facts, from);
  const out: ThreadItem[] = [];
  let next = 0;
  for (const item of own) {
    if (item.at !== null && item.type !== "start") {
      while (next < others.length && others[next].at < item.at) out.push(others[next++]);
    }
    out.push(item);
  }
  while (next < others.length) out.push(others[next++]);
  return out;
}

/** The keys of the items new since the thread was last drawn, which the page tints: a key
 * not drawn before, of an item at or after `from`, the oldest record of the thread's first
 * drawing. An item older than that is one `Earlier` brought in, not a new one. An item of
 * a type in `landing`, whose read is drawn for the first time, was there before the page
 * opened, and is not new either. With nothing drawn before (`seen` null), none is new. */
export function freshKeys(items: readonly ThreadItem[], seen: ReadonlySet<string> | null, from: number | null,
                          landing: ReadonlySet<ThreadItem["type"]> = new Set()): Set<string> {
  if (seen === null) return new Set();
  return new Set(items.filter((item) => !seen.has(item.key) && !landing.has(item.type)
    && (from === null || (item.at !== null && item.at >= from))).map((item) => item.key));
}

// -- the words of an item ------------------------------------------------------------------

/** `N tool calls`, or for a run with none, how many records it holds. */
export function toolsWords(calls: number, records: number): string {
  if (calls > 0) return calls === 1 ? "1 tool call" : `${calls} tool calls`;
  return records === 1 ? "1 record" : `${records} records`;
}

/** What a hook did, as its card and its one line say it: `PostToolUse:Bash added 1.2 KB`,
 * `Stop refused`, `tool.execute.before refused bash` where it names the tool it refused. */
export function hookWords(hook: { event?: string | null; label?: string | null; outcome?: string; text_bytes?: number;
                                  tool?: string | null }): string {
  const who = hook.label ?? hook.event ?? "A hook";
  if (hook.outcome === "refused") return hook.tool ? `${who} refused ${hook.tool}` : `${who} refused`;
  return typeof hook.text_bytes === "number" ? `${who} added ${fmtBytes(hook.text_bytes)}` : `${who} added`;
}

/** The start hooks' line: `Before turn 1, hooks gave the agent 3 injections · 8.2 KB`. */
export function startWords(hooks: readonly StartHook[]): string {
  const bytes = hooks.reduce((sum, hook) => sum + hook.text_bytes, 0);
  const n = hooks.length === 1 ? "1 injection" : `${hooks.length} injections`;
  return `Before turn 1, hooks gave the agent ${n} · ${fmtBytes(bytes)}`;
}

/** A message's recipients as words: the operator's addresses as `you`. */
export function toWords(mail: Mail, operators: ReadonlySet<string>): string {
  const names = mail.to.map((tag) => (tag === "operator" || operators.has(tag) ? "you" : tag));
  return names.length ? names.join(", ") : "no one";
}

/** The first line of a text, cut at `n` characters. */
export function firstLine(text: string | null, n = 160): string {
  if (text === null) return "";
  const line = text.split("\n").find((part) => part.trim() !== "") ?? "";
  return line.length > n ? `${line.slice(0, n - 1)}…` : line;
}

/** A round event's words: `atlas/tooltips B1 · commissioned`. */
export function roundWords(event: RoundEvent): string {
  const where = event.stage !== null ? `${event.round} ${event.stage}` : event.round;
  return event.words !== "" ? `${where} · ${event.words}` : where;
}

/** A background item's words: `Subagent started · Explore · Read the deploy logs`, or
 * `Subagent finished · Explore · completed`. */
export function bgWords(agent: Entry, ended: boolean): string {
  const type = typeof agent.agent_type === "string" && agent.agent_type !== "" ? agent.agent_type : "subagent";
  if (ended) {
    const status = agent.ended?.status;
    return typeof status === "string" && status !== "" ? `Subagent finished · ${type} · ${status}` : `Subagent finished · ${type}`;
  }
  const what = typeof agent.description === "string" && agent.description !== "" ? ` · ${agent.description}` : "";
  return `Subagent started · ${type}${what}`;
}

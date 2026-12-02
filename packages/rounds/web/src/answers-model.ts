// What the `answers` block draws and does, from the board's value and the tray: the open
// questions it holds (one agent's, within a span, or one question), the answer each has
// in the tray, a pick or own words written into the tray as they are made, and the posts
// that send its answers. No DOM and no Lit here, so the Node tests drive it.

import type { Board, Entry } from "./feed.ts";
import { failureWhy } from "./feed.ts";
import { leadOf } from "./model.ts";
import { bodyOf, draftOf, postsOf, sendable } from "./tray.ts";
import type { Draft, Message, Reach, Receipt, Tray } from "./tray.ts";

export const NO_PLACE = "This block names no one: it needs a name, or a question as <round>/<id>.";
export const BAD_SPAN = "This block's span can't be read: since and until are ISO times, UTC when they name no zone.";
export const NONE_OPEN = "No open questions.";
export const OWN_WORDS = "Or answer in your own words";

/** A question as the block's `question` attribute names it, `<holder>/<id>`: the
 * round (`<project>/<slug>`) or the project, then the question's id. Null for text
 * that names none. */
export function questionRef(text: string): { holder: string; id: string } | null {
  const at = text.trim().lastIndexOf("/");
  if (at <= 0 || at === text.trim().length - 1) return null;
  return { holder: text.trim().slice(0, at), id: text.trim().slice(at + 1) };
}

/** A date, then a time to the hour, minute, second or a fraction, then a zone. */
const ISO_TIME = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2})(?::(\d{2})(?::(\d{2})(?:[.,](\d+))?)?)?(Z|[+-]\d{2}(?::?\d{2})?)?)?$/;

/** A time as rounds' server reads one, as an instant in ms: an ISO 8601 date, with or
 * without a time and a zone, and one with no zone is UTC, as rounds writes every time.
 * NaN for text that isn't one, or names a day or an hour that doesn't exist. */
export function instantOf(text: string): number {
  const found = ISO_TIME.exec(text);
  if (!found) return NaN;
  const [year, month, day, hour, minute, second] = found.slice(1, 7).map((part) => Number(part ?? 0));
  const milli = Number((found[7] ?? "").padEnd(3, "0").slice(0, 3));
  const at = new Date(Date.UTC(year, month - 1, day, hour, minute, second, milli));
  // Date.UTC rolls a day or an hour past its end into the next; the server refuses it.
  if (at.getUTCFullYear() !== year || at.getUTCMonth() !== month - 1 || at.getUTCDate() !== day
      || at.getUTCHours() !== hour || at.getUTCMinutes() !== minute || at.getUTCSeconds() !== second) return NaN;
  const zone = found[8];
  if (!zone || zone === "Z") return at.getTime();
  const offset = Number(zone.slice(1, 3)) * 60 + (zone.length > 3 ? Number(zone.slice(-2)) : 0);
  if (offset >= 24 * 60) return NaN;
  return at.getTime() - (zone[0] === "-" ? -1 : 1) * offset * 60_000;
}

/** The span the block reads within, as instants in ms: `since` to `until`, each left
 * out for no bound and read as rounds' server reads them (`instantOf`); null when
 * either can't be read. */
export function spanOf(since: string | null, until: string | null): { since: number | null; until: number | null } | null {
  const read = (text: string | null) => (text ? instantOf(text) : null);
  const from = read(since);
  const to = read(until);
  if (Number.isNaN(from) || Number.isNaN(to)) return null;
  return { since: from, until: to };
}

/** What the block is placed with. */
export interface Placed {
  name: string | null;
  question: { holder: string; id: string } | null;
  span: { since: number | null; until: number | null };
}

/** The open questions the block holds, in the board's order. With a question, that one
 * while it is open. With a name, those asked in the span that the name asked (the
 * question's `by`) or that a round it leads holds, as rounds' name read finds them. */
export function questionsFor(board: Board, placed: Placed): Entry[] {
  const open = board.waiting.questions;
  const ref = placed.question;
  if (ref) return open.filter((one) => one.holder === ref.holder && one.id === ref.id);
  const name = placed.name;
  if (!name) return [];
  const lead = leadOf(board);
  const { since, until } = placed.span;
  return open.filter((one) => {
    const at = one.at ? instantOf(one.at) : NaN;
    if ((since !== null || until !== null) && Number.isNaN(at)) return false;
    if (since !== null && at < since) return false;
    if (until !== null && at > until) return false;
    return one.by === name || (one.holder.includes("/") && lead(one.holder) === name);
  });
}

/** Whether a draft answers one of these questions. */
export function holds(questions: readonly Pick<Entry, "holder" | "id">[], draft: Pick<Draft, "holder" | "item">): boolean {
  return questions.some((one) => one.holder === draft.holder && one.id === draft.item);
}

/** The question's answer waiting in the tray, never sent; null for none. */
export function waitingDraft(tray: Tray, question: Pick<Entry, "holder" | "id">): Draft | null {
  return [...tray.drafts].reverse().find((one) => one.holder === question.holder && one.item === question.id
    && one.receipt === null) ?? null;
}

/** The option the tray's answer picks; null for none. */
export function pickedOf(tray: Tray, question: Pick<Entry, "holder" | "id">): string | null {
  const draft = waitingDraft(tray, question);
  return draft?.kind === "pick" ? draft.chose : null;
}

/** The own words the tray's answer holds; empty for none. */
export function wordsOf(tray: Tray, question: Pick<Entry, "holder" | "id">): string {
  const draft = waitingDraft(tray, question);
  return draft?.kind === "words" ? draft.text ?? "" : "";
}

/** Picks an option into the tray, in place of the question's answer waiting there;
 * picking the option already picked takes it out. */
export function pick(tray: Tray, question: Entry, key: string, mint?: () => string): void {
  const draft = waitingDraft(tray, question);
  if (draft?.kind === "pick" && draft.chose === key) {
    tray.remove(draft.act);
    return;
  }
  tray.add(draftOf(question.holder, question.id, "pick", { chose: key, about: question.text ?? "" }, mint));
}

/** Writes own words into the tray as they are typed: they become the question's answer
 * waiting there, and words wiped out take it out. */
export function write(tray: Tray, question: Entry, text: string, mint?: () => string): void {
  const draft = waitingDraft(tray, question);
  if (!text.trim()) {
    if (draft?.kind === "words") tray.remove(draft.act);
    return;
  }
  if (draft?.kind === "words") tray.edit(draft.act, text);
  else tray.add(draftOf(question.holder, question.id, "words", { text, about: question.text ?? "" }, mint));
}

/** The drafts a Send of the block carries: those of its questions the route would take,
 * never another question's. */
export function toSend(tray: Tray, questions: readonly Entry[], reach: Reach): Draft[] {
  return sendable(tray.drafts.filter((one) => holds(questions, one)), reach);
}

/** The block's Send button: `Send 2 answers`, or `Record 2 answers` with no comms. */
export function sendAnswersWords(n: number, { comms }: { comms: boolean }): string {
  return `${comms ? "Send" : "Record"} ${n} ${n === 1 ? "answer" : "answers"}`;
}

/** Where a name's answers go: to the session that holds the name when they are sent. */
export function goesWords(name: string): string {
  return `Answers go to ${name}, in whichever session holds that name when you send.`;
}

/** What one post to the answers route gave. */
export interface Answered {
  status: number;
  data: { receipts?: Receipt[]; messages?: Message[] } | null;
}

/** Posts drafts to the answers route with `to`, in as many posts as its caps need, and
 * gives each post's receipts to the tray, calling `taken` with each post's drafts. The
 * words for a post with no answer, which leaves its drafts and the later ones as they
 * were (their act ids make a second try safe); null when every post was answered. */
export async function sendDrafts(tray: Tray, drafts: readonly Draft[], to: string,
                                 post: (body: Record<string, string | string[]>) => Promise<Answered>,
                                 taken: (sent: readonly Draft[]) => void = () => {}): Promise<string | null> {
  const going = tray.toSend(drafts.map((one) => one.act));
  for (const one of postsOf(going, to)) {
    const answer = await post(bodyOf(one, to));
    const receipts = answer.data?.receipts;
    if (answer.status !== 200 || !Array.isArray(receipts)) {
      return `Not sent: ${failureWhy(answer.status)}. The answers stay in the tray; Send tries them again.`;
    }
    tray.take(receipts, Array.isArray(answer.data?.messages) ? answer.data.messages : []);
    taken(one);
  }
  return null;
}

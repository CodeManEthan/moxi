// The send box of an opened agent row, worked out with no DOM: what it holds, the check
// that runs before Send, Send and Steer, `Take back`, and what each control and line says.
// The acts go through a `post` the page passes in, so the Node tests drive the box with a
// stub. Every string here goes into the page as text.
//
// - The check runs when the box is made, again when the posture or `Deliver` changes, and on
//   `Check again`. One runs at a time; a check asked for while one is out runs once more
//   after it, and the last answer is kept. It carries the text as it stands, and asks
//   `steer` too unless `Deliver` is set to the next turn, so one check serves both acts.
// - Send takes the accent only while the box has text and the last check answered
//   `would-send`, and is pressed once: it is out until its answer. `sent` empties the box
//   and drops the message it answered; every other answer keeps the text.
// - Steer is there only while the last check would send and says `steers` true for the
//   address, and `Deliver` isn't set to the next turn. It can be pressed when Send can,
//   and sends the message the same way, asking for it to go into the running turn. While
//   either act is out, neither can be pressed.
// - `Take back` is pressed once per message, and its answer's line stays until the next.

import type { ApiResult } from "/m/ui/client.js";

import type { Owed } from "./agents-model.ts";
import { RETRIES, RETRY_MS } from "./feed.ts";
import { parseQueue } from "./messages-model.ts";
import type { Queue } from "./messages-model.ts";
import {
  checkWords, firstPosture, nameOf, POSTURES, sendWords, takeBackWords, transportWords,
} from "./words.ts";
import type { Recipient, Said, SendAnswer, TakeAnswer } from "./words.ts";

export type Posture = (typeof POSTURES)[number]["posture"];

/** The most characters the box takes: the route's cap on `text`. */
export const TEXT_MAX_CHARS = 16_000;
export const FROM = "From";
export const OPERATOR = "operator";
export const REPLY_WANTED = "Reply wanted";
export const DELIVER = "Deliver";
export const NOW = "now";
export const NEXT_TURN = "at its next turn";
export const SEND = "Send";
export const STEER = "Steer";
/** Steer's accessible name: what pressing it does. */
export const STEER_SAYS = "Steer: hand it in during the running turn";
export const CHECK_AGAIN = "Check again";
export const TAKE_BACK = "Take back";
/** The two choices of `Deliver`, in the menu's order. */
export const DELIVERIES = [{ held: false, word: NOW }, { held: true, word: NEXT_TURN }] as const;

/** A request to one of comms' acts, `path` relative to `/m/comms/`. */
export type Post = (path: string, body: object) => Promise<ApiResult>;

/** What `check` and `send` answer, or null when it isn't that. */
export function parseSendAnswer(data: unknown): SendAnswer | null {
  if (typeof data !== "object" || data === null) return null;
  const { outcome, message_id, recipients, refusal, reply_notes } = data as Record<string, unknown>;
  if (typeof outcome !== "string" || !Array.isArray(recipients)) return null;
  if (message_id !== null && (typeof message_id !== "string" || !/^\d+$/.test(message_id))) return null;
  const kept: Recipient[] = [];
  for (const one of recipients) {
    if (typeof one !== "object" || one === null) return null;
    const { qualified, delivery, cold_at, steers } = one as Record<string, unknown>;
    if (typeof qualified !== "string" || typeof delivery !== "string") return null;
    if (cold_at !== null && (typeof cold_at !== "number" || !Number.isFinite(cold_at))) return null;
    // `steers` is read only as true or false; anything else, its absence from an older
    // page server's answer included, is null: comms can't say.
    if (steers === undefined) kept.push({ qualified, delivery, cold_at });
    else kept.push({ qualified, delivery, cold_at, steers: typeof steers === "boolean" ? steers : null });
  }
  const code = parseRefusal(refusal);
  if (code === undefined) return null;
  // `reply_notes` is read only as a list, and only its strings; anything else, its absence
  // from an older page server's answer included, is left out and reads as none.
  if (!Array.isArray(reply_notes)) return { outcome, message_id, recipients: kept, refusal: code };
  const notes = reply_notes.filter((note): note is string => typeof note === "string");
  return { outcome, message_id, recipients: kept, refusal: code, reply_notes: notes };
}

/** A refusal: `{code}`, null, or undefined when it is neither. */
function parseRefusal(data: unknown): { code: string } | null | undefined {
  if (data === null) return null;
  if (typeof data !== "object" || data === undefined) return undefined;
  const { code } = data as Record<string, unknown>;
  return typeof code === "string" ? { code } : undefined;
}

/** What `take-back` answers, or null when it isn't that. */
export function parseTakeAnswer(data: unknown): TakeAnswer | null {
  if (typeof data !== "object" || data === null) return null;
  const { outcome, withdrawn, delivered, expired, refusal } = data as Record<string, unknown>;
  const names = (value: unknown): value is string[] =>
    Array.isArray(value) && value.every((item) => typeof item === "string");
  if (typeof outcome !== "string" || !names(withdrawn) || !names(delivered) || !names(expired)) return null;
  const code = parseRefusal(refusal);
  if (code === undefined) return null;
  return { outcome, withdrawn, delivered, expired, refusal: code };
}

/** One act's answer: the status, the answer read from it (null when the status isn't 200 or
 * the body isn't the act's), and for a send the server's time it came. */
interface Answered<A> {
  status: number;
  answer: A | null;
}

/** Whether the last check held the message for a cold cache. */
const heldCold = (answer: SendAnswer | null): boolean =>
  answer !== null && answer.outcome === "would-send" && answer.recipients.some((one) => one.delivery === "held-cold");

/** The words of a line the box shows, by the act that gave it; `to` is the box's address,
 * and `working` whether an address's session has a turn open now. */
export function checkLine(answered: Answered<SendAnswer>, when: (at: number) => string, to: string | null = null,
                          working: (qualified: string) => boolean = () => false): Said {
  return answered.status === 200 && answered.answer !== null ? checkWords(answered.answer, when, to, working)
    : transportWords("check", answered.status);
}

export function sendLine(answered: Answered<SendAnswer> & { at: number }, when: (at: number) => string,
                         waiting: number | null, to: string | null = null,
                         { offersTakeBack = true }: { offersTakeBack?: boolean } = {}): Said {
  return answered.status === 200 && answered.answer !== null
    ? sendWords(answered.answer, answered.at, when, waiting, to, { offersTakeBack })
    : transportWords("send", answered.status);
}

export function takeLine(answered: Answered<TakeAnswer>): Said {
  return answered.status === 200 && answered.answer !== null ? takeBackWords(answered.answer)
    : transportWords("take-back", answered.status);
}

/** How many of the address's messages now wait for it, from its queue read after a send:
 * the listed rows still waiting and every one past the cap, the newest being there. */
export function waitingIn(queue: Queue | null, to: string): number | null {
  if (queue === null || queue.state !== "up") return null;
  const listed = queue.messages.filter((message) =>
    (message.rows.find((row) => row.qualified === to) ?? message.rows[0])?.state === "waiting").length;
  return listed + queue.more;
}

/** Whether the receipt for `sent` counts the messages waiting for its address: a message
 * sent and held for a recipient, by the receipt's own words (`sendWords`). */
function countsWaiting(sent: SendAnswer): boolean {
  return sent.outcome === "sent" && sendWords(sent, 0, () => "", 1, null, { offersTakeBack: false }).dim !== null;
}

/** Whether `queue`, read after a send that `sent` answered, is a read the receipt can count
 * from: a queue that is `up` and, when the receipt counts what waits (`countsWaiting`), lists
 * the message sent, or has rows past the cap, where it may be. comms answers a send once it
 * has posted the message and queues it a moment later, so a read that comes first lists no
 * row for it. */
export function countable(queue: Queue | null, sent: SendAnswer | null): boolean {
  if (queue === null || queue.state !== "up") return false;
  if (sent === null || !countsWaiting(sent)) return true;
  return queue.more > 0 || queue.messages.some((message) => message.message_id === sent.message_id);
}

type Wait = (ms: number) => Promise<void>;
const sleep: Wait = (ms) => new Promise((done) => setTimeout(done, ms));

/**
 * Reads an address's queue after a send that `sent` answered, with `read` (a GET of
 * `/api/queue`; the send itself is never repeated), and hands each readable queue to
 * `onQueue`, until one is `countable`. Any other read (a refusal, no answer, a queue that
 * can't be read, or one read before comms queued the message) is read again `RETRY_MS`
 * apart, `RETRIES` times at most, as the page's `Feed` reads a 503 again. Once `stopped()`
 * is true (the box was closed or replaced) it takes no answer and reads nothing more.
 */
export async function readQueueAfterSend(read: () => Promise<ApiResult>, sent: SendAnswer | null,
                                         onQueue: (queue: Queue) => void, stopped: () => boolean,
                                         wait: Wait = sleep): Promise<void> {
  for (let tries = 0; ; tries += 1) {
    const result = await read();
    if (stopped()) return;
    const queue = result.status === 200 ? parseQueue(result.data) : null;
    if (queue !== null) onQueue(queue);
    if (countable(queue, sent) || tries >= RETRIES) return;
    await wait(RETRY_MS);
    if (stopped()) return;
  }
}

/** One entry of a menu: what it says, what it sets, and whether it is the one set. */
export interface Choice<V> {
  value: V;
  label: string;
  says: string | null;
  current: boolean;
}

/** What the box shows. */
export interface BoxView {
  /** The text area's placeholder: `Message <address>`. */
  placeholder: string;
  /** `Answering <author>'s <time> message:` and its text, while the box answers one. */
  quote: { lead: string; text: string } | null;
  /** `Reply wanted`: the posture's word and the menu of four. */
  posture: { word: string; menu: Choice<Posture>[] };
  /** `Deliver`, with cache only: its word and its menu, or no menu when the last check held
   * the message for a cold cache. */
  deliver: { word: string; menu: Choice<boolean>[] | null } | null;
  /** Send takes the accent; otherwise it is an outline. */
  ready: boolean;
  /** Steer, left of Send, while the last check says the address can be steered; null
   * draws no button. `ready`: it can be pressed, as Send can. */
  steer: { ready: boolean } | null;
  /** Send or Steer is out, so neither can be pressed. */
  sending: boolean;
  /** The line under the box: the last check's or Send's. */
  line: Said | null;
  /** The line of the last `Take back`. */
  taken: Said | null;
}

export interface BoxOptions {
  post: Post;
  /** Called after every change. */
  onChange: () => void;
  /** Called after Send, Steer or `Take back` has an answer, of any kind, so the page reads
   * the mail and the queue again; Steer is a `send`. */
  onActed: (act: "send" | "take-back") => void;
  /** The server's time now, epoch seconds. */
  now: () => number;
  /** The cache module is installed: `Deliver` is offered and `held` can be set. */
  hasCache: boolean;
  /** The page offers `Take back` on the operator's messages (the Comms page's queue does), so
   * Send's receipt says until when one can be taken back. A placed `send` block offers none. */
  offersTakeBack: boolean;
}

/** The box written to one address, set to answer `reply` or none. */
export class SendBox {
  readonly to: string;
  text = "";
  posture: Posture;
  /** `Deliver at its next turn`: the message is held for the recipient's next turn. */
  held = false;
  reply: Owed | null;
  checking = false;
  sending = false;
  /** The ids of the messages whose `Take back` is out. */
  taking = new Set<string>();
  checked: Answered<SendAnswer> | null = null;
  sent: (Answered<SendAnswer> & { at: number }) | null = null;
  taken: Answered<TakeAnswer> | null = null;
  /** Which act gave the line under the box. */
  lineFrom: "check" | "send" | null = null;
  /** The queue read when Send answered, so the count waits for the read after it. */
  queueAtSend: Queue | null = null;

  #options: BoxOptions;
  #again = false;
  #closed = false;

  constructor(to: string, reply: Owed | null, options: BoxOptions) {
    this.to = to;
    this.reply = reply;
    this.posture = firstPosture(reply !== null);
    this.#options = options;
  }

  /** Drops every later answer. */
  close(): void {
    this.#closed = true;
  }

  get closed(): boolean {
    return this.#closed;
  }

  /** Send can be pressed: the box has text, the last check answered `would-send`, and no
   * Send is out. */
  get ready(): boolean {
    return this.text.trim() !== "" && this.checked?.answer?.outcome === "would-send" && !this.sending;
  }

  /** Deliver is set to the next turn. */
  get #heldNow(): boolean {
    return this.#options.hasCache && this.held;
  }

  /** The last check says the address can be steered: it would send, its `steers` is true,
   * and Deliver isn't set to the next turn. */
  get steers(): boolean {
    const answer = this.checked?.answer ?? null;
    if (this.#heldNow || answer === null || answer.outcome !== "would-send") return false;
    const recipient = answer.recipients.find((one) => one.qualified === this.to) ?? answer.recipients[0];
    return recipient?.steers === true;
  }

  /** What `send` posts; with `steer`, what Steer posts, and what `check` posts while Deliver
   * isn't set to the next turn: the check asks both acts' question at once. */
  body({ steer = false }: { steer?: boolean } = {}): Record<string, unknown> {
    const body: Record<string, unknown> = { to: this.to, text: this.text, posture: this.posture,
                                            held: this.#heldNow };
    if (this.reply !== null) body.reply_to = this.reply.message_id;
    if (steer) body.steer = true;
    return body;
  }

  setText(text: string): void {
    if (this.sending) return;
    this.text = text.slice(0, TEXT_MAX_CHARS);
    this.#options.onChange();
  }

  setPosture(posture: Posture): void {
    if (posture === this.posture) return;
    this.posture = posture;
    void this.check();
  }

  setHeld(held: boolean): void {
    if (held === this.held || !this.#options.hasCache) return;
    this.held = held;
    void this.check();
  }

  /** Sets the box to answer `reply`, or to answer none; the posture starts again from it. */
  answer(reply: Owed | null): void {
    if ((reply?.message_id ?? null) === (this.reply?.message_id ?? null)) return;
    this.reply = reply;
    this.posture = firstPosture(reply !== null);
    void this.check();
  }

  /** Runs the check; a call while one is out runs one more after it. */
  async check(): Promise<void> {
    if (this.checking) {
      this.#again = true;
      return;
    }
    this.checking = true;
    this.#options.onChange();
    try {
      do {
        this.#again = false;
        const result = await this.#options.post("api/check", this.body({ steer: !this.#heldNow }));
        if (this.#closed) return;
        this.checked = { status: result.status, answer: result.status === 200 ? parseSendAnswer(result.data) : null };
        this.lineFrom = "check";
      } while (this.#again);
    } finally {
      this.checking = false;
    }
    if (!this.#closed) this.#options.onChange();
  }

  /** Sends the box's message, once. */
  async send(queue: Queue | null): Promise<void> {
    if (!this.ready) return;
    await this.#send(queue, false);
  }

  /** Sends the box's message once, asking for it to go into the address's running turn. */
  async steer(queue: Queue | null): Promise<void> {
    if (!this.ready || !this.steers) return;
    await this.#send(queue, true);
  }

  async #send(queue: Queue | null, steer: boolean): Promise<void> {
    this.sending = true;
    this.#options.onChange();
    const result = await this.#options.post("api/send", this.body({ steer }));
    if (this.#closed) return;
    this.sending = false;
    const answer = result.status === 200 ? parseSendAnswer(result.data) : null;
    this.sent = { status: result.status, answer, at: this.#options.now() };
    this.lineFrom = "send";
    this.queueAtSend = queue;
    if (answer?.outcome === "sent") {
      this.text = "";
      this.reply = null;
    }
    this.#options.onChange();
    this.#options.onActed("send");
  }

  /** Takes back the message `messageId`, once. */
  async takeBack(messageId: string): Promise<void> {
    if (this.taking.has(messageId)) return;
    this.taking.add(messageId);
    this.#options.onChange();
    const result = await this.#options.post("api/take-back", { message_id: messageId });
    if (this.#closed) return;
    this.taking.delete(messageId);
    this.taken = { status: result.status, answer: result.status === 200 ? parseTakeAnswer(result.data) : null };
    this.#options.onChange();
    this.#options.onActed("take-back");
  }

  /** What the box shows, with `queue` the address's queue as the page holds it now and
   * `working` whether an address's session has a turn open now, as turns read it. */
  view({ when, queue = null, working = () => false }: {
    when: (at: number) => string; queue?: Queue | null; working?: (qualified: string) => boolean;
  }): BoxView {
    const checkAnswer = this.checked?.answer ?? null;
    let deliver: BoxView["deliver"] = null;
    if (this.#options.hasCache) {
      deliver = heldCold(checkAnswer) ? { word: NEXT_TURN, menu: null }
        : { word: this.held ? NEXT_TURN : NOW,
            menu: DELIVERIES.map((one) => ({ value: one.held, label: one.word, says: null, current: one.held === this.held })) };
    }
    let line: Said | null = null;
    if (this.lineFrom === "check" && this.checked !== null) line = checkLine(this.checked, when, this.to, working);
    else if (this.lineFrom === "send" && this.sent !== null) {
      const read = queue !== null && queue !== this.queueAtSend ? waitingIn(queue, this.to) : null;
      line = sendLine(this.sent, when, read, this.to, { offersTakeBack: this.#options.offersTakeBack });
    }
    const word = POSTURES.find((one) => one.posture === this.posture)?.word ?? this.posture;
    return {
      placeholder: `Message ${this.to}`,
      quote: this.reply === null ? null
        : { lead: `Answering ${nameOf(this.reply.author)}'s ${when(this.reply.at)} message:`, text: this.reply.text },
      posture: { word, menu: POSTURES.map((one) => ({ value: one.posture, label: one.label, says: one.says,
                                                      current: one.posture === this.posture })) },
      deliver,
      ready: this.ready,
      steer: this.steers ? { ready: this.ready } : null,
      sending: this.sending,
      line,
      taken: this.taken === null ? null : takeLine(this.taken),
    };
  }
}

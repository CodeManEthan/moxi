// The tray of the operator's answers on rounds' page: each draft with its act id, what
// the row says of who records it, the body `POST /api/answers` takes, what each receipt
// says, and the tray kept in the browser's storage across a reload, one per page
// server's address. No DOM and no Lit here, so the Node tests drive it with a stub
// storage.
//
// On Send the page records an option picked, a decision accepted or rejected, a job
// done, a park, an unpark and a question an earlier ruling answers
// itself; the operator's own words, a
// correction and a request to explain go in the message to the chosen agent, who words
// and records them. A draft whose round has no recipient stays in the tray.

import { pointerWord, rulingWords, timeWord } from "./model.ts";
import type { RecordValue, RulingFields } from "./feed.ts";
import type { Times } from "/m/ui/client.js";

/** The kinds of draft, as the answers route takes them. */
export type Kind = "pick" | "accept" | "reject" | "done" | "park" | "unpark"
  | "answered-by" | "words" | "correct" | "explain";

/** The kinds the page records on Send. */
export const PAGE_KINDS: readonly Kind[] = ["pick", "accept", "reject", "done", "park", "unpark",
                                            "answered-by"];
/** The kinds the chosen agent words and records, or that need no record. */
export const AGENT_KINDS: readonly Kind[] = ["words", "correct", "explain"];

/** The To choice that sends each draft to its own round's lead. */
export const EACH = "each";

/** What the answers route says of one draft, as `page.py`'s `RECEIPT` declares it. */
export interface Receipt {
  act: string;
  tell?: string | null;
  holder: string;
  item: string;
  kind: string;
  /** `recorded`, `recorded-not-told`, `sent`, `refused` or `kept`. */
  state: string;
  reason?: string | null;
  fix?: string | null;
  busy?: boolean;
  to?: string | null;
  record?: string | null;
  at?: string | null;
  ruling?: { id: string | null; text: string | null } | null;
  already?: boolean;
  done?: string | null;
  closed?: boolean;
  dropped?: string | null;
  again?: boolean;
  repeat?: boolean;
  left?: number | null;
  freed?: string[];
  message?: { to: string | null; at: string | null; id: string | null; delivery: string | null } | null;
  not_told?: string | null;
  /** The question words marked answered, and why nobody was told when nobody was. */
  answered?: string | null;
  nobody?: string | null;
  command?: string | null;
  branch?: string | null;
  tip?: string | null;
  removed?: string[];
  /** Each folder the drop kept, and why. */
  kept?: { path: string; why: string | null }[];
  refs?: string[];
  unscanned?: string[];
}

/** One message a send made, or comms' refusal of it. */
export interface Message {
  to: string;
  at: string | null;
  id: string | null;
  delivery: string | null;
  refused: string | null;
}

/** The ruling a question's record holds, or the one that replaces a ruling, as
 * `/api/record` gives it. */
export type RulingOf = RulingFields;

/** One answer in the tray. */
export interface Draft {
  /** The act id, minted when the draft is made. */
  act: string;
  /** The round (`<project>/<slug>`), or the project for a project's item. */
  holder: string;
  /** The item it answers: `Q<n>`, `C<n>`, `B<n>.M<k>`, `B<n>.W<k>`. */
  item: string;
  kind: Kind;
  chose: string | null;
  /** The operator's words: an answer, a correction, a done job's note or what to explain. */
  text: string | null;
  /** The id of a send again, minted at the click that sends it again. */
  tell: string | null;
  /** For `answered-by`, the earlier ruling that answers the question: `C<n>`, `S<n>` or
   * `<project>/<slug>:C<n>`. */
  ruling: string | null;
  /** What the item says, for the row. */
  about: string;
  /** The last answer to this draft; null for one never sent. */
  receipt: Receipt | null;
  /** For a sent own-words answer, the ruling the agent recorded once it appears. */
  found: RulingOf | null;
}

/** The tray's value as it is kept. */
export interface TrayValue {
  drafts: Draft[];
  sent: Draft[];
  messages: Message[];
}

/** What the page knows that a row's words need. */
export interface Reach {
  /** Whether comms is installed. */
  comms: boolean;
  /** The To choice: `EACH` or one agent's name. */
  to: string;
  /** A holder's lead's name; null for none, undefined when the page can't tell. */
  leadOf: (holder: string) => string | null | undefined;
  /** Whether a holder's lead is its project's rather than its own; none: never. */
  fromProject?: (holder: string) => boolean;
}

/** The shape of an act id: 43 characters of `[A-Za-z0-9_-]`. */
export const ACT_ID = /^[A-Za-z0-9_-]{43}$/;

/** A fresh act id: 32 random bytes in base64url, 43 characters. */
export function mintId(random: (bytes: Uint8Array<ArrayBuffer>) => Uint8Array = (bytes) => crypto.getRandomValues(bytes))
  : string {
  const bytes = random(new Uint8Array(32));
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** A new draft. */
export function draftOf(holder: string, item: string, kind: Kind,
                        { chose = null, text = null, ruling = null, about = "" }: {
                          chose?: string | null; text?: string | null; ruling?: string | null; about?: string } = {},
                        mint: () => string = mintId): Draft {
  return { act: mint(), holder, item, kind, chose, text: text?.trim() ? text.trim() : null, tell: null,
           ruling: ruling?.trim() ? ruling.trim() : null, about, receipt: null, found: null };
}

/** Whether the page records this draft's kind. */
export function isPageKind(kind: string): boolean {
  return (PAGE_KINDS as readonly string[]).includes(kind);
}

/** The draft's kind and answer in words, for its row: `Pick b`, `Your words`. */
export function kindWords(draft: Pick<Draft, "kind" | "chose"> & { ruling?: string | null }): string {
  switch (draft.kind) {
    case "pick": return `Pick ${draft.chose ?? ""}`.trim();
    case "accept": return "Accept";
    case "reject": return "Reject";
    case "done": return "I've done it";
    case "park": return "Park";
    case "unpark": return "Unpark";
    case "answered-by": return `Answered by ${draft.ruling ?? ""}`.trim();
    case "words": return "Your words";
    case "correct": return "Not what I said";
    case "explain": return "Ask the lead to explain";
  }
}

/** Who a draft goes to: its round's lead under `EACH`, else the agent picked; null for
 * none, undefined when the page can't tell (the server finds it). */
export function recipientOf(draft: Pick<Draft, "holder">, reach: Reach): string | null | undefined {
  return reach.to === EACH ? reach.leadOf(draft.holder) : reach.to;
}

/** What follows a lead's name when the lead is its project's. */
export const PROJECTS_LEAD = "(the project's)";

/** Who a draft goes to, in words: the recipient's name, with `(the project's)` beside a
 * project's lead under `EACH`; "the lead" when the page can't tell; null for none. */
export function recipientWords(draft: Pick<Draft, "holder">, reach: Reach): string | null {
  const to = recipientOf(draft, reach);
  if (to === null) return null;
  if (to === undefined) return "the lead";
  return reach.to === EACH && reach.fromProject?.(draft.holder) ? `${to} ${PROJECTS_LEAD}` : to;
}

/** The To picker's default: each round's lead, naming the leads the drafts go to. */
export function eachLeadWords(drafts: readonly Draft[], reach: Reach): string {
  const each = { ...reach, to: EACH };
  const named = [...new Set(drafts.filter((one) => recipientOf(one, each)).map((one) => recipientWords(one, each)!))];
  return named.length ? `Each round's lead: ${named.join(", ")}` : "Each round's lead";
}

/** The one line over the drafts that says who records what. */
export const RULE_LINE = "On Send the page records picks, decisions, done jobs, parks, unparks and "
  + "questions an earlier ruling answers at once. "
  + "Your own words and explain requests go to the agent to word and record.";
/** The rule line with no comms installed. */
export const RULE_LINE_ALONE = "The page records picks, decisions, done jobs, parks, unparks, "
  + "questions an earlier ruling answers, and an answer in your own words, with nobody told. "
  + "A correction is recorded with the command shown.";

/** The words for a draft with no recipient. */
export function noLeadWords(holder: string): string {
  return `No lead for ${holder}: pick an agent to send it to`;
}

/** Whether a receipt is the server's answer that a draft's holder has no lead: the
 * route keeps the draft with `noLeadWords` as its reason. */
export function isNoLead(draft: Pick<Draft, "holder" | "receipt">): boolean {
  return draft.receipt?.state === "kept" && draft.receipt.reason === noLeadWords(draft.holder);
}

/** A holder's lead as the board reads it, or null where the board can't tell and the
 * server has kept a draft of that holder for having no lead, so a holder known to have
 * no lead offers no send to one. */
export function leadsKnown(leadOf: Reach["leadOf"], drafts: readonly Draft[]): Reach["leadOf"] {
  const none = new Set(drafts.filter(isNoLead).map((one) => one.holder));
  return (holder) => {
    const lead = leadOf(holder);
    return lead === undefined && none.has(holder) ? null : lead;
  };
}

/** Where the lead's command takes the operator's words: `rule` copies them from a comms
 * message, so `--said SAID` goes in only when `PTR` is none. The server's command at
 * `PTR` says the same. */
export const SAID_UNLESS_MESSAGE = "[--said SAID unless PTR is comms:<digits>]";

/** The command a lead runs to record an own-words answer or a correction, `PTR` its
 * pointer, `TEXT` the lead's wording of the operator's words, which the row shows above
 * it, and `SAID` those words, copied unchanged, unless `PTR` is a comms message. The words
 * are never put in the command, so it reads the same in any shell. */
export function leadCommand(draft: Pick<Draft, "holder" | "item" | "kind">): string | null {
  if (draft.kind === "words") {
    return `moxi rounds rule ${draft.holder} ${draft.item} --text TEXT ${SAID_UNLESS_MESSAGE} --record PTR`;
  }
  if (draft.kind === "correct") {
    return `moxi rounds rule ${draft.holder} --text TEXT ${SAID_UNLESS_MESSAGE} --supersedes ${draft.item} --record PTR`;
  }
  return null;
}

/** What a tray row says under the draft's words of who records it. */
export function chipOf(draft: Draft, reach: Reach): string {
  if (draft.receipt?.state === "recorded-not-told") return "recorded, not told: Send again";
  if (draft.kind === "words") {
    if (!reach.comms) return "page records it";
    const agent = recipientWords(draft, reach);
    return agent === null ? "page records it on Send" : `${agent} words and records it`;
  }
  if (!reach.comms) return isPageKind(draft.kind) ? "page records it" : leadCommand(draft) ?? "nothing to record";
  const agent = recipientWords(draft, reach);
  if (agent === null) return noLeadWords(draft.holder);
  if (isPageKind(draft.kind)) return "page records it on Send";
  if (draft.kind === "explain") return `goes to ${agent}; nothing to record`;
  return `${agent} words and records it`;
}

/** Whether Send carries `draft`. An own-words answer always goes, so the page can record
 * it when nobody can be told. With no comms, the page's kinds go. With comms, a draft
 * goes when it has a recipient. */
export function goesOnSend(draft: Pick<Draft, "kind" | "holder">, reach: Reach): boolean {
  if (draft.kind === "words") return true;
  if (!reach.comms) return isPageKind(draft.kind);
  return recipientOf(draft, reach) !== null;
}

/** The button that sends one draft now: `Record now` when nothing would be told, else
 * `Send now to` the recipient. */
export function sendNowWords(draft: Pick<Draft, "holder">, reach: Reach): string {
  const to = recipientWords(draft, reach);
  if (!reach.comms || to === null) return "Record now";
  return `Send now to ${to}`;
}

/** The drafts a Send carries: `goesOnSend`, and not one the answers route would refuse
 * as too long. */
export function sendable(drafts: readonly Draft[], reach: Reach): Draft[] {
  return drafts.filter((one) => overCap(one) === null && goesOnSend(one, reach));
}

/** The Send button's words. */
export function sendWords(drafts: readonly Draft[], reach: Reach): string {
  const n = sendable(drafts, reach).length;
  if (!reach.comms) return `Record ${n} ${n === 1 ? "answer" : "answers"}`;
  return "Send";
}

/** The most drafts the answers route takes in one post. */
export const DRAFTS_MAX = 200;
/** The longest words one draft may carry, in characters. */
export const DRAFT_TEXT_MAX = 20000;
/** The longest value of any other field of a draft, and of the To choice, in characters. */
export const FIELD_MAX = 200;
/** The largest body the answers route reads, in bytes. */
export const BODY_MAX_BYTES = 1024 * 1024;

/** Why the answers route would refuse a draft as it stands, for its row; null when it
 * takes it. */
export function overCap(draft: Draft): string | null {
  const text = draft.text ?? "";
  if (text.length > DRAFT_TEXT_MAX) {
    return `Too long to send: ${text.length.toLocaleString("en")} characters, `
      + `and the most is ${DRAFT_TEXT_MAX.toLocaleString("en")}. Edit it shorter.`;
  }
  const long = [draft.holder, draft.item, draft.chose ?? "", draft.ruling ?? ""].find((one) => one.length > FIELD_MAX);
  return long === undefined ? null : `Can't be sent: a name in it is over ${FIELD_MAX} characters.`;
}

/** The drafts split into the posts that carry them, each within the answers route's caps
 * (`DRAFTS_MAX` drafts and `BODY_MAX_BYTES` of body), in order; a draft over a cap of
 * its own (`overCap`) goes in none. */
export function postsOf(drafts: readonly Draft[], to: string): Draft[][] {
  const size = (some: readonly Draft[]) => new TextEncoder().encode(JSON.stringify(bodyOf(some, to))).length;
  const posts: Draft[][] = [];
  let post: Draft[] = [];
  for (const one of drafts.filter((draft) => overCap(draft) === null)) {
    if (post.length && (post.length >= DRAFTS_MAX || size([...post, one]) > BODY_MAX_BYTES)) {
      posts.push(post);
      post = [];
    }
    post.push(one);
  }
  if (post.length) posts.push(post);
  return posts;
}

/** The answers route's body: the drafts as lists of one length, an empty string for
 * none, and the To choice. */
export function bodyOf(drafts: readonly Draft[], to: string): Record<string, string | string[]> {
  return {
    act: drafts.map((one) => one.act), holder: drafts.map((one) => one.holder),
    item: drafts.map((one) => one.item), kind: drafts.map((one) => one.kind),
    chose: drafts.map((one) => one.chose ?? ""), text: drafts.map((one) => one.text ?? ""),
    tell: drafts.map((one) => one.tell ?? ""), ruling: drafts.map((one) => one.ruling ?? ""), to,
  };
}

/** A storage the tray keeps itself in: the browser's `localStorage`, or a stub. */
export interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** The storage key of the tray of the page server at `origin`. */
export function trayKey(origin: string): string {
  return `moxi-rounds-tray:${origin}`;
}

/** Where a document keeps its one tray per key, the same for every script that reads it. */
const SHARED = Symbol.for("moxi-rounds-tray");

/** The document's one tray kept under `key`: made at the first call, the same object at
 * every later call from any of rounds' scripts in the document (the page and each
 * `answers` block), so a change made in one shows in the others at once. Another
 * document's change arrives as a `storage` event, read back and told to every listener. */
export function sharedTray(store: Store | null, key: string): Tray {
  const scope = globalThis as unknown as { [SHARED]?: Map<string, Tray> };
  const trays = scope[SHARED] ?? (scope[SHARED] = new Map());
  let tray = trays.get(key);
  if (tray === undefined) {
    const made = new Tray(store, key);
    trays.set(key, made);
    globalThis.addEventListener?.("storage", (event: StorageEvent) => {
      if (event.key !== null && event.key !== key) return;
      made.load();
      made.tell();
    });
    tray = made;
  }
  return tray;
}

const isDraft = (one: unknown): one is Draft => {
  const d = one as Partial<Draft> | null;
  return !!d && typeof d.act === "string" && ACT_ID.test(d.act) && typeof d.holder === "string"
    && typeof d.item === "string" && typeof d.kind === "string"
    && ([...PAGE_KINDS, ...AGENT_KINDS] as string[]).includes(d.kind);
};

/** The drafts the tray holds, kept in `store` under `key` after each change. A store that
 * can't be read or written leaves the tray in memory only. */
export class Tray {
  #store: Store | null;
  #key: string;
  value: TrayValue = { drafts: [], sent: [], messages: [] };

  constructor(store: Store | null, key: string) {
    this.#store = store;
    this.#key = key;
    this.load();
  }

  /** Reads the tray back from its storage. */
  load(): void {
    let kept: Partial<TrayValue> | null = null;
    try {
      const text = this.#store?.getItem(this.#key) ?? null;
      kept = text ? JSON.parse(text) : null;
    } catch {
      kept = null;
    }
    const list = (items: unknown): Draft[] => (Array.isArray(items) ? items.filter(isDraft)
      .map((one) => ({ ...one, chose: one.chose ?? null, text: one.text ?? null, tell: one.tell ?? null,
                       ruling: one.ruling ?? null, about: one.about ?? "", receipt: one.receipt ?? null, found: one.found ?? null })) : []);
    this.value = { drafts: list(kept?.drafts), sent: list(kept?.sent),
                   messages: Array.isArray(kept?.messages) ? kept!.messages : [] };
  }

  #save(): void {
    try {
      this.#store?.setItem(this.#key, JSON.stringify(this.value));
    } catch {
      // A browser that keeps nothing still has the tray until the page is left.
    }
    this.tell();
  }

  #listeners = new Set<() => void>();

  /** Calls `listener` after each change to the tray, and after each `tell`; the call
   * that stops it. */
  listen(listener: () => void): () => void {
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  }

  /** Tells each listener the tray changed. */
  tell(): void {
    for (const one of [...this.#listeners]) one();
  }

  get drafts(): Draft[] {
    return this.value.drafts;
  }

  get sent(): Draft[] {
    return this.value.sent;
  }

  /** Adds a draft in place of the item's draft never sent, if any: one answer per item
   * waits in the tray. */
  add(draft: Draft): void {
    const same = (one: Draft) => one.holder === draft.holder && one.item === draft.item && one.receipt === null;
    this.value.drafts = [...this.value.drafts.filter((one) => !same(one)), draft];
    this.#save();
  }

  remove(act: string): void {
    this.value.drafts = this.value.drafts.filter((one) => one.act !== act);
    this.#save();
  }

  /** Sets a draft's words. */
  edit(act: string, text: string): void {
    this.value.drafts = this.value.drafts.map((one) => (one.act === act ? { ...one, text: text.trim() || null } : one));
    this.#save();
  }

  /** Gives each recorded-not-told draft in `acts` a `tell` id of its own, kept until its
   * message is taken; the drafts as they go now. */
  toSend(acts: readonly string[], mint: () => string = mintId): Draft[] {
    this.value.drafts = this.value.drafts.map((one) => (acts.includes(one.act)
      && one.receipt?.state === "recorded-not-told" && one.tell === null ? { ...one, tell: mint() } : one));
    this.#save();
    return acts.map((act) => this.value.drafts.find((one) => one.act === act)).filter((one): one is Draft => !!one);
  }

  /** Takes a send's answers: a recorded or sent draft moves to Sent; a recorded one not
   * told stays a row with Send again; a refused or kept one stays a draft with its
   * reason. */
  take(receipts: readonly Receipt[], messages: readonly Message[] = []): void {
    const by = new Map(receipts.map((one) => [one.act, one]));
    const stay: Draft[] = [];
    const moved: Draft[] = [];
    for (const one of this.value.drafts) {
      const receipt = by.get(one.act);
      if (!receipt) {
        stay.push(one);
        continue;
      }
      const notTold = one.receipt?.state === "recorded-not-told";
      if (receipt.state === "recorded" || receipt.state === "sent") {
        // A send again answers with the record it read; the first receipt's facts stay.
        moved.push({ ...one, tell: null, receipt: notTold ? { ...one.receipt!, ...receipt } : receipt });
      } else if (receipt.state === "recorded-not-told") {
        stay.push({ ...one, receipt: notTold ? { ...one.receipt!, ...receipt, state: "recorded-not-told" } : receipt });
      } else if (notTold) {
        // A send again refused or kept: the record stands, still not told.
        stay.push({ ...one, tell: null, receipt: { ...one.receipt!, not_told: receipt.reason ?? one.receipt!.not_told } });
      } else {
        stay.push({ ...one, receipt });
      }
    }
    this.value.drafts = stay;
    this.value.sent = [...this.value.sent, ...moved];
    this.value.messages = [...this.value.messages, ...messages];
    this.#save();
  }

  /** Clears Sent. */
  clearSent(): void {
    this.value.sent = [];
    this.value.messages = [];
    this.#save();
  }

  /** Sets the ruling found for a sent draft. */
  setFound(act: string, found: RulingOf | null): void {
    this.value.sent = this.value.sent.map((one) => (one.act === act ? { ...one, found } : one));
    this.#save();
  }

  /** The newest row of an item, a draft before a sent one; null for none. */
  of(holder: string, item: string): Draft | null {
    const match = (one: Draft) => one.holder === holder && one.item === item;
    return [...this.value.drafts].reverse().find(match) ?? [...this.value.sent].reverse().find(match) ?? null;
  }
}

/** A message a send made, for Sent: who it went to, when and its comms id, or comms'
 * refusal. */
export function messageWords(message: Message, { today, clock }: { today: string; clock: Times }): string {
  const at = message.at ? ` at ${timeWord(message.at, today, clock)}` : "";
  if (message.refused) return `Message to ${message.to}${at} not sent: ${message.refused}`;
  return `Message to ${message.to}${at}, comms ${message.id ?? ""}`.trim();
}

/** Whether a sent correction went with no command for the lead: the page it came from
 * wasn't signed in at the operator's own terminal. Its receipt holds neither a command
 * nor a `record`. */
export function isUnmarked(row: Pick<Draft, "kind" | "receipt">): boolean {
  return row.kind === "correct" && row.receipt?.state === "sent" && !row.receipt.command
    && !row.receipt.record;
}

/** Whether an item's popover offers the form that answers it. A question offers it by
 * its record's state, whatever the tray holds for it: an open question its answer form,
 * a parked one `Unpark`. It waits only while its record is older than the last answer
 * the page took for it (`fresh` false), since that record may not show the answer yet.
 * Any other item offers it while no answer of its that did something stands in the tray,
 * and again after a correction sent with no command (`isUnmarked`), so it can be sent
 * again from a page signed in at the operator's own terminal. */
export function isAnswerable(kind: string, state: string, row: Pick<Draft, "kind" | "receipt"> | null,
                             { fresh }: { fresh: boolean }): boolean {
  if (kind === "question") return fresh && (state === "open" || state === "parked");
  if (row !== null && isUnmarked(row)) return true;
  return !(row?.receipt && !["refused", "kept"].includes(row.receipt.state));
}

/** A line of a receipt: its text, in mono for a pointer or a command, and the act it
 * offers, if any. */
export interface ReceiptLine {
  text: string;
  mono?: boolean;
  /** Its text's line breaks are kept, as for the operator's words. */
  keepsBreaks?: boolean;
  tone?: "done" | "failed" | "dim";
  offer?: "send-again" | "correct";
}

/** The receipt's lines, for the popover and the tray's row alike. */
export function receiptLines(draft: Draft, { today, clock }: { today: string; clock: Times }): ReceiptLine[] {
  const receipt = draft.receipt;
  if (receipt === null) return [];
  const time = (at: string | null | undefined) => (at ? timeWord(at, today, clock) : "");
  const lines: ReceiptLine[] = [];
  const state = receipt.state;
  if (state === "kept") return [{ text: receipt.reason ?? "Kept in the tray", tone: "dim" }];
  if (state === "refused") {
    lines.push({ text: receipt.busy ? `The round is busy: ${receipt.reason ?? ""}`.trim() : receipt.reason ?? "Refused",
                 tone: "failed" });
    if (receipt.fix) lines.push({ text: "The lead can run:", tone: "dim" }, { text: receipt.fix, mono: true });
    return lines;
  }
  const message = receipt.message ?? null;
  if (isPageKind(draft.kind)) {
    lines.push({ text: `${kindWords(draft)}${draft.text && draft.kind === "done" ? `: "${draft.text}"` : ""}` });
    lines.push({ text: `Recorded by this page at ${time(receipt.at)}`, tone: "dim" });
    if (receipt.record) lines.push({ text: pointerWord(receipt.record), mono: true });
    if (state === "recorded-not-told") {
      lines.push({ text: `Not told: ${receipt.not_told ?? ""}`.trim(), tone: "failed", offer: "send-again" });
    } else if (message) {
      lines.push({ text: `Told ${message.to} at ${time(message.at)}, comms ${message.id ?? ""}`.trim(), tone: "dim" });
    }
    const ruled = receipt.ruling;
    if (draft.kind === "pick" || draft.kind === "accept" || draft.kind === "reject" || draft.kind === "answered-by") {
      if (ruled?.id) lines.push({ text: `Recorded as ${ruled.id}: ${ruled.text ?? ""}`.trim(), tone: "done",
                                  offer: "correct" });
    } else if (draft.kind === "park") {
      lines.push({ text: `${draft.item} parked`, tone: "done" });
    } else if (draft.kind === "unpark") {
      lines.push({ text: `${draft.item} unparked: open again`, tone: "done" });
    } else if (draft.kind === "done") {
      lines.push({ text: `${receipt.done ?? draft.item} marked done`, tone: "done" });
      if (receipt.closed) lines.push({ text: "The round closed." });
    }
    const freed = receipt.freed ?? [];
    if (freed.length) lines.push({ text: `${freed.join(", ")} can start` });
    else if (typeof receipt.left === "number" && draft.kind !== "unpark") {
      lines.push({ text: `${receipt.left} ${receipt.left === 1 ? "question" : "questions"} left` });
    }
    return lines;
  }
  const to = message?.to ?? receipt.to ?? "the agent";
  if (draft.kind === "explain") {
    lines.push({ text: `Asked ${to} to explain at ${time(message?.at)}, comms ${message?.id ?? ""}. `
                       + "The question stays open; the reply comes by message." });
    return lines;
  }
  if (draft.kind === "words" && receipt.answered) {
    lines.push({ text: `"${draft.text ?? ""}"` });
    lines.push({ text: `${receipt.answered} marked answered at ${time(receipt.at)}`, tone: "done" });
    if (receipt.record) lines.push({ text: pointerWord(receipt.record), mono: true });
    lines.push({ text: receipt.to ? `Sent to ${receipt.to} to word and record` : (receipt.nobody ?? "recorded; nobody to tell"),
                 tone: "dim" });
    return lines;
  }
  lines.push({ text: `"${draft.text ?? ""}"` });
  const sent = `Sent to ${to} at ${time(message?.at)}, comms ${message?.id ?? ""}.`;
  if (receipt.reason && !receipt.command) {
    // Sent with no command: the reason says how it can still count.
    lines.push({ text: sent, tone: "dim" }, { text: receipt.reason });
    return lines;
  }
  // A correction's pointer is the act that brought it; anything else's, its message.
  const own = receipt.record ?? null;
  lines.push(own ? { text: `${sent} The pointer is this act:`, tone: "dim" }
             : { text: `${sent} That message is the pointer.`, tone: "dim" });
  if (own) lines.push({ text: pointerWord(own), mono: true });
  const found = draft.found;
  const pointer = own ?? (message?.id ? `comms:${message.id}` : null);
  if (found && pointer && found.record === pointer) {
    lines.push({ text: `Recorded as ${found.id}: ${found.text ?? ""}`.trim(), tone: "done", offer: "correct" });
    lines.push(...rulingWords(found.said, found.answers).map((text) => ({ text, tone: "dim" as const, keepsBreaks: true })));
    if (found.actor) lines.push({ text: `by ${found.actor}`, tone: "dim" });
  } else if (found) {
    lines.push({ text: `Ruled as ${found.id} from ${found.record
      ? pointerWord(found.record) : "no pointer"}, not from this ${own ? "act" : "message"}`,
                 offer: "correct" });
  } else {
    lines.push({ text: `With ${to}, not recorded yet` });
    if (receipt.command) lines.push({ text: receipt.command, mono: true });
  }
  return lines;
}

/** The ruling a receipt offers to correct: the ruling recorded, or the one the agent
 * recorded; null for none. */
export function correctableRuling(draft: Draft): string | null {
  if (draft.kind === "words" || draft.kind === "correct") return draft.found?.id ?? null;
  return draft.receipt?.ruling?.id ?? null;
}

/** For a sent correction, the ruling that supersedes the one it corrects, as the corrected
 * ruling's record gives it (`replaced_by`): the newest that replaces it, read from its log;
 * null for none yet, or for a draft of another kind. */
export function correctionFound(draft: Draft, record: RecordValue): RulingOf | null {
  if (draft.kind !== "correct") return null;
  return record.replaced_by ?? null;
}

/** Whether two found rulings say the same: each field of the ruling's own, the actor
 * and the operator's words included. */
export function sameRuling(one: RulingOf | null, other: RulingOf | null): boolean {
  if (one === null || other === null) return one === other;
  return one.id === other.id && one.text === other.text && one.record === other.record && one.actor === other.actor
    && one.at === other.at && (one.said ?? null) === (other.said ?? null);
}

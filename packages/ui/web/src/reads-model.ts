// The phone's reads-only line, worked out with no document so the tests can read it: the
// sentence a page sets with `phoneLine`, held only for the element the shell placed last
// or one inside it, and the words the line under the top line shows.

/** The line's own words, on a page where the phone can't act. */
export const READS_ONLY = "This phone reads only here.";

/** The part of a node that leads up to the element placed: its parent, or a shadow
 * root's host. */
interface Upward {
  parentNode: Upward | null;
  host?: Upward;
}

/** Whether `node` is `page`, or inside it at any depth, each shadow root followed up to its
 * host. A node taken out of the page, or never put in it, is not. */
export function within(node: Upward | null, page: Upward): boolean {
  for (let at: Upward | null = node; at !== null; at = at.parentNode ?? at.host ?? null) {
    if (at === page) return true;
  }
  return false;
}

/** A page's sentence for the line: a string with words in it, trimmed; null for anything
 * else. */
export function sentenceOf(text: unknown): string | null {
  return typeof text === "string" && text.trim() !== "" ? text.trim() : null;
}

/**
 * The sentence of the page shown. `hold` names the element the shell has placed now, or
 * none, and takes any sentence away; `take` keeps a sentence only from that element or one
 * inside it, so a call from the page left behind, or from an element of no page, changes
 * nothing. `changed` runs when the sentence kept changes.
 */
export class PageSentence {
  #page: Upward | null = null;
  #text: string | null = null;
  readonly #changed: () => void;

  constructor(changed: () => void) {
    this.#changed = changed;
  }

  /** The sentence kept, or null. */
  get text(): string | null {
    return this.#text;
  }

  hold(page: Upward | null): void {
    this.#page = page;
    this.#set(null);
  }

  take(from: Upward, text: unknown): void {
    if (this.#page === null || !within(from, this.#page)) return;
    this.#set(sentenceOf(text));
  }

  #set(text: string | null): void {
    if (text === this.#text) return;
    this.#text = text;
    this.#changed();
  }
}

/** The parts the line under the top line shows, in order: its own words when `shown`, then
 * the page's sentence when it set one. Empty: nothing is shown. */
export function readsParts(shown: boolean, sentence: string | null): Array<{ line: "reads" | "sentence"; text: string }> {
  return [
    ...(shown ? [{ line: "reads" as const, text: READS_ONLY }] : []),
    ...(sentence !== null ? [{ line: "sentence" as const, text: sentence }] : []),
  ];
}

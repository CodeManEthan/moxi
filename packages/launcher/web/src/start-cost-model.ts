// The launcher routes own the figures and the package notes. This model keeps the
// switch list and row order, words the answers, and sends one count at a time. A count
// is asked with the list the switches show; where that list is null, the defaults' list.

export interface StartLaunch {
  launch: Record<string, unknown>;
  own_folder: boolean;
}

export type OffList = readonly string[] | null;

export interface StartName {
  name: string;
  label: string;
  fixed: string | null;
}

export interface CountRow extends StartName {
  key: string;
  kind: string | null;
  tokens: number | null;
  is_off: boolean;
  is_locked: boolean;
  about: string;
}

export interface StartRow extends StartName {
  key: string;
  cost: CountRow | null;
}

export interface OwnFiles {
  is_known: boolean;
  total_tokens: number | null;
  at_least: boolean;
  every_project_tokens: number | null;
  this_folder_tokens: number | null;
  reasons: string[];
}

export interface Texts {
  state: "up";
  names: StartName[];
  off: string[];
}

export interface Count {
  state: "up";
  count: string | null;
  harness_name: string | null;
  is_home: boolean;
  reached: boolean | null;
  total_tokens: number | null;
  at_least: boolean | null;
  used_tokens: number | null;
  room_tokens: number | null;
  rows: CountRow[];
  unlisted: string[];
  own: OwnFiles | null;
  estimate: string;
  not_counted: string | null;
}

interface Failure {
  state: "error";
  why: "no-turns" | "old-turns" | "refused" | "failed";
  detail: string | null;
}

export type TextsAnswer = Texts | Failure;
export type CountAnswer = Count | Failure;

function fieldTable(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" ? value as Record<string, unknown> : {};
}

function failure(data: Record<string, unknown>): Failure {
  const why = data.why;
  return {
    state: "error",
    why: why === "no-turns" || why === "old-turns" || why === "refused" ? why : "failed",
    detail: typeof data.detail === "string" ? data.detail : null,
  };
}

export function textsAnswer(value: unknown): TextsAnswer {
  const data = fieldTable(value);
  if (data.state === "up" && Array.isArray(data.names) && Array.isArray(data.off)) {
    return { state: "up", names: data.names, off: data.off };
  }
  return failure(data);
}

export function countAnswer(value: unknown): CountAnswer {
  const data = fieldTable(value);
  if (data.state === "up" && Array.isArray(data.rows) && Array.isArray(data.unlisted)) {
    return data as unknown as Count;
  }
  return failure(data);
}

/** The list a count is asked with. Null is the defaults' list, an empty one too. */
export function countOff(own: OffList, defaults: readonly string[]): readonly string[] {
  return own ?? defaults;
}

/** The whole list to save. Null inherits the defaults, while [] overrides them. */
export function pressOff(defaults: readonly string[], own: OffList, name: string): OffList {
  const off = new Set(own ?? defaults);
  if (!off.delete(name)) off.add(name);
  const inherited = new Set(defaults);
  return off.size === inherited.size && [...off].every((one) => inherited.has(one)) ? null : [...off];
}

export function firstRows(names: readonly StartName[]): StartRow[] {
  return names.map((name) => ({ ...name, key: name.name, cost: null }));
}

/** Keep each surviving row in its place and append newly counted rows in server order. */
export function countedRows(previous: readonly StartRow[], rows: readonly CountRow[]): StartRow[] {
  const byKey = new Map(rows.map((row) => [row.key, { ...row, cost: row }]));
  const kept = previous.flatMap(({ key }) => {
    const row = byKey.get(key);
    byKey.delete(key);
    return row === undefined ? [] : [row];
  });
  return [...kept, ...byKey.values()];
}

export const COUNTING = "counting";
export const HOME_WORDS = "It has no set place, so this is counted in your home folder.";

export function problemWords(answer: Failure, route: "texts" | "count") {
  if (answer.why === "no-turns") {
    return { message: "Nothing is counted here: turns isn't installed, and it does the counting.", retry: false };
  }
  if (answer.why === "old-turns") return { message: "Update moxi-turns", retry: false };
  if (route === "texts") {
    return { message: "Moxi couldn't read what is added at its start. The agent takes your defaults.", retry: true };
  }
  return {
    message: "Moxi couldn't count this. The switches still work.",
    cause: answer.why === "refused" ? answer.detail : null,
    retry: true,
  };
}

function numberWords(size: number): string {
  return size.toLocaleString("en-US");
}

export function totalWords(count: Count | null, { newName }: { newName: boolean }): string {
  if (count === null) return COUNTING;
  if (count.total_tokens === null) return "Moxi's total: not known yet";
  const amount = `${count.at_least ? "At least" : "About"} ${numberWords(count.total_tokens)} tokens from Moxi`;
  return newName ? `${amount}, for a new name` : amount;
}

export function roomWords(count: Count) {
  if (count.reached === false) return { lead: "Start text doesn't reach this launch", tail: "" };
  if (count.used_tokens === null || count.room_tokens === null) {
    return { lead: "Start text: not known yet", tail: "" };
  }
  const room = numberWords(count.room_tokens);
  const used = numberWords(count.used_tokens);
  return { lead: `Start text: ${used} of `, wide: "the ", room, tail: " there is room for" };
}

export function unlistedWords(count: Count): string {
  return count.reached === true && count.unlisted.length > 0
    ? `Off for every agent: ${count.unlisted.join(", ")}.` : "";
}

export function rowWords(row: StartRow, { switchOff }: { switchOff?: boolean } = {}) {
  const cost = row.cost;
  const isOff = cost?.is_off === true;
  const isLocked = cost?.is_locked === true;
  const tokens = isOff || isLocked ? null : cost?.tokens ?? null;
  const figure = isLocked ? "" : isOff ? "off" : cost === null ? COUNTING
    : tokens === null ? "not known yet" : `about ${numberWords(tokens)}`;
  const showAbout = switchOff === undefined || switchOff === isOff;
  const about = showAbout ? cost?.about || (isOff && !isLocked ? "it won't get this text" : "") : "";
  return { figure, tokens, note: [about, row.fixed].filter(Boolean).join("; ") };
}

export function ownWords(own: OwnFiles) {
  const amount = (size: number | null) => size === null ? "not known"
    : `${own.at_least ? "at least" : "about"} ${numberWords(size)}`;
  const label = "Your own instruction files: ";
  if (!own.is_known || own.total_tokens === null) return { line: label + "not known", scopes: "" };
  if (own.total_tokens === 0 && !own.at_least) return { line: label + "none", scopes: "" };
  return {
    line: `${label}${amount(own.total_tokens)}, not in Moxi's total`,
    scopes: `for every project ${amount(own.every_project_tokens)}, for this folder ${amount(own.this_folder_tokens)}`,
  };
}

interface CountBody extends StartLaunch {
  off?: readonly string[];
  count?: string;
}

interface PendingCount {
  launch: StartLaunch;
  mark: string;
  off: OffList;
  ready: boolean;
}

const CHANGE_WAIT_MS = 500;
const COUNT_WAIT_MS = 10_000;

/** A change waits for quiet. A press sends when the lane is free. An older answer
 * can supply an id for the same launch, but only the newest answer reaches the page. */
export class CountRequests {
  #latest: PendingCount | null = null;
  #active: PendingCount | null = null;
  #delay: ReturnType<typeof setTimeout> | undefined;
  #kept: { mark: string; count: string } | null = null;
  readonly #read: (body: CountBody) => Promise<CountAnswer>;
  readonly #onAnswer: (answer: CountAnswer) => void;

  constructor(
    read: (body: CountBody) => Promise<CountAnswer>,
    onAnswer: (answer: CountAnswer) => void,
  ) {
    this.#read = read;
    this.#onAnswer = onAnswer;
  }

  ask(launch: StartLaunch, off: OffList, reason: "launch" | "now"): void {
    clearTimeout(this.#delay);
    const request = { launch, off, mark: JSON.stringify(launch), ready: reason === "now" };
    this.#latest = request;
    if (request.ready) this.#send();
    else {
      this.#delay = setTimeout(() => {
        request.ready = true;
        this.#send();
      }, CHANGE_WAIT_MS);
    }
  }

  clear(): void {
    clearTimeout(this.#delay);
    this.#latest = null;
    this.#kept = null;
  }

  #send(): void {
    const request = this.#latest;
    if (this.#active !== null || request === null || !request.ready) return;
    this.#active = request;
    const body: CountBody = { ...request.launch };
    if (request.off !== null) body.off = request.off;
    if (this.#kept?.mark === request.mark) body.count = this.#kept.count;

    const expired = () => failure({});
    const finish = (answer: CountAnswer) => {
      if (this.#active !== request) return;
      clearTimeout(timer);
      this.#active = null;
      const latest = this.#latest;
      if (latest !== null && latest.mark === request.mark && answer.state === "up" && answer.count) {
        this.#kept = { mark: request.mark, count: answer.count };
      }
      if (latest === request) {
        this.#latest = null;
        this.#onAnswer(answer);
      } else this.#send();
    };
    const timer = setTimeout(() => finish(expired()), COUNT_WAIT_MS);
    void this.#read(body).then(finish, () => finish(expired()));
  }
}

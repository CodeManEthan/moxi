// Signed in's model, with no DOM so the Node tests can drive it: `/api/signins`' answer,
// one row per live sign-in or key, the ended ones folded, and `Add a sign-in`'s two ways.

import type { Times } from "/m/ui/client.js";

import { appName, mcpAddress, signinName } from "./words.ts";
import type { Door } from "./words.ts";

/** One sign-in or key, as `/api/signins` gives it. `id` is a key the page keeps and never
 * draws. */
export interface Signin {
  id: string;
  label: string | null;
  app: string | null;
  client_name: string | null;
  kind: "sign-in" | "key";
  identity: string | null;
  made: number | null;
  used: number | null;
  stale: boolean | null;
  facilitate: boolean;
  state: string;
  revoked: number | null;
  revoked_by: string | null;
}

/** `/api/signins`' answer. */
export interface Signins {
  state: "up" | "error";
  detail: string | null;
  today: string | null;
  live: Signin[];
  ended: Signin[];
}

function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

function number(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function signin(value: unknown): Signin | null {
  if (typeof value !== "object" || value === null) return null;
  const row = value as Record<string, unknown>;
  const id = text(row.id);
  if (id === null) return null;
  return {
    id,
    label: text(row.label),
    app: text(row.app),
    client_name: text(row.client_name),
    kind: row.kind === "key" ? "key" : "sign-in",
    identity: text(row.identity),
    made: number(row.made),
    used: number(row.used),
    stale: typeof row.stale === "boolean" ? row.stale : null,
    facilitate: row.facilitate === true,
    state: text(row.state) ?? "live",
    revoked: number(row.revoked),
    revoked_by: text(row.revoked_by),
  };
}

function rows(value: unknown): Signin[] {
  return Array.isArray(value) ? value.map(signin).filter((one): one is Signin => one !== null) : [];
}

/** The answer from `/api/signins`' data; null when the data is no answer at all. */
export function parseSignins(data: unknown): Signins | null {
  if (typeof data !== "object" || data === null || Array.isArray(data)) return null;
  const d = data as Record<string, unknown>;
  if (d.state !== "up" && d.state !== "error") return null;
  return { state: d.state, detail: text(d.detail), today: text(d.today), live: rows(d.live), ended: rows(d.ended) };
}

// -- the rows -----------------------------------------------------------------------------

/** One live sign-in or key as Signed in draws it: its name, the dim phrases after it, the
 * time at the right and the status mark before it (amber for one made under an old
 * address). */
export interface SigninRow {
  id: string;
  name: string;
  phrases: string[];
  fact: string;
  mark: "waiting" | "idle";
}

export const NOT_USED_YET = "not used yet";
export const FACILITATE_ON = "facilitate mode on";
export const OLD_ADDRESS = "made under an old address";

/** The live rows, newest use first; one never used sorts by when it was made. */
export function liveRows(signins: Signins, times: Times): SigninRow[] {
  const when = (row: Signin): number => row.used ?? row.made ?? 0;
  return [...signins.live].sort((a, b) => when(b) - when(a)).map((row) => {
    const phrases = [appName(row.app, row.client_name)];
    const made = row.made === null ? null : times.date(row.made);
    if (row.kind === "key") phrases.push(made === null ? "key" : `key · made ${made}`);
    else if (made !== null) phrases.push(`signed in ${made}`);
    if (row.identity !== null) phrases.push(`acts as ${row.identity}`);
    if (row.facilitate) phrases.push(FACILITATE_ON);
    if (row.stale === true) phrases.push(OLD_ADDRESS);
    return {
      id: row.id,
      name: signinName(row, times),
      phrases,
      fact: row.used === null ? NOT_USED_YET : `last used ${times.near(row.used, { words: true })}`,
      mark: row.stale === true ? "waiting" : "idle",
    };
  });
}

/** By what an ended sign-in was revoked, as its line says it. */
export const REVOKED_BY: Readonly<Record<string, string>> = Object.freeze({
  cli: "at the terminal",
  client: "by the app",
  disable: "when the connector was turned off",
  page: "on this page",
  "refresh-reuse": "because its token was used twice",
  stop: "when the connector was turned off",
});

/** The fold's line: `<n> revoked, <m> expired`, each only when there is one; null with
 * nothing ended. */
export function foldLine(signins: Signins): string | null {
  const revoked = signins.ended.filter((row) => row.state === "revoked").length;
  const expired = signins.ended.filter((row) => row.state === "expired").length;
  const parts = [];
  if (revoked) parts.push(`${revoked} revoked`);
  if (expired) parts.push(`${expired} expired`);
  return parts.length ? parts.join(", ") : null;
}

/** One ended sign-in or key: its name, and when it ended and by what. */
export interface EndedRow {
  id: string;
  name: string;
  ended: string;
}

export function endedRows(signins: Signins, times: Times): EndedRow[] {
  return signins.ended.map((row) => {
    let ended: string;
    if (row.state === "revoked") {
      const when = row.revoked === null ? null : times.near(row.revoked, { words: true });
      const by = row.revoked_by !== null && Object.hasOwn(REVOKED_BY, row.revoked_by) ? REVOKED_BY[row.revoked_by]
        : null;
      ended = ["revoked", when, by].filter((part) => part !== null).join(" ");
    } else if (row.state === "expired") ended = "expired";
    else ended = row.state;
    return { id: row.id, name: signinName(row, times), ended };
  });
}

// -- Add a sign-in ------------------------------------------------------------------------

export const ADD_A_SIGNIN = "Add a sign-in";
export const AN_APP_THAT_SIGNS_IN = "An app that signs in";
export const AN_APP_THAT_TAKES_A_KEY = "An app that takes a key";
export const CODE_COMMAND = "moxi connector code --label NAME";
export const KEY_COMMAND = "moxi connector key --label NAME --identity NAME";
export const SHOWN_ONCE = "A code or a key is shown once, in that terminal. This page makes neither and shows neither.";

/** `Add a sign-in` shows only while the switch is on, an address is read and a gate is
 * loaded. */
export function addOffered(door: Door | null): boolean {
  return door !== null && door.state === "up" && door.elsewhere === null && door.switch === true
    && door.address !== null && door.gates !== null && door.gates.length > 0;
}

/** A step of `Add a sign-in`: words, and a command or an address to copy within them. */
export interface AddStep {
  before: string;
  copy: string | null;
  after: string;
}

/** The two ways, each its steps in order. */
export function addWays(address: string): { title: string; steps: AddStep[] }[] {
  return [
    { title: AN_APP_THAT_SIGNS_IN, steps: [
      { before: "In the app, add a custom connector and paste", copy: mcpAddress(address), after: "." },
      { before: "It opens the sign-in page. At your own terminal:", copy: CODE_COMMAND, after: "" },
      { before: "Type the code into that page.", copy: null, after: "" },
    ] },
    { title: AN_APP_THAT_TAKES_A_KEY, steps: [
      { before: "", copy: KEY_COMMAND, after: ", then give the app the address and the key." },
    ] },
  ];
}

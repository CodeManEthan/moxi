// The Connector page's words, with no DOM and no drawing, so the Node tests hold each line
// to its text: how an app and a sign-in are named, the Door's state line, the proof line
// under it, and each fault as the Door's answer gives it. A time is worded by ui's shared
// formatter, passed in, so the tests read the same words in any zone and clock.
//
// A part of an answer that is missing draws nothing: a fact the page has not read is no
// gap, zero or label.

import type { Times } from "/m/ui/client.js";

/** How the page names an app, by the connector's word for it. */
export const APP_NAMES: Readonly<Record<string, string>> = Object.freeze({
  chatgpt: "ChatGPT",
  claude: "Claude",
  gemini: "Gemini",
  grok: "Grok",
});

/** What an app is called when neither the connector nor its client named it. */
export const AN_APP = "an app";
/** What the page says where no one app is meant. */
export const YOUR_APPS = "your apps";

/** A sign-in or a key, as `/api/signins` and `last_use` give one: what names it. */
export interface Named {
  label?: string | null;
  app?: string | null;
  client_name?: string | null;
  kind?: string | null;
  made?: number | null;
}

function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

function number(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** An app's name: the connector's word for it, else the name its client gave, else `an app`. */
export function appName(app: unknown, clientName: unknown): string {
  const word = text(app);
  if (word !== null && word !== "other" && Object.hasOwn(APP_NAMES, word)) return APP_NAMES[word];
  return text(clientName) ?? AN_APP;
}

/** A sign-in's name: its label; without one, `<app>, <date made>`, or `key, <date made>`. */
export function signinName(row: Named, times: Times): string {
  const label = text(row.label);
  if (label !== null) return label;
  const first = row.kind === "key" ? "key" : appName(row.app, row.client_name);
  const made = number(row.made);
  return made === null ? first : `${first}, ${times.date(made)}`;
}

/** What `last_use` names, after `from`: its label, else its app, else `a key`. */
export function usedBy(row: Named): string {
  const label = text(row.label);
  if (label !== null) return label;
  return row.kind === "key" ? "a key" : appName(row.app, row.client_name);
}

// -- the Door's answer --------------------------------------------------------------------

/** One fault of the Door, as the server words it: what, why, and the command that fixes it
 * (null where the words say what to do by hand). */
export interface Fault {
  kind: string;
  one: string;
  two: string;
  fix: string | null;
}

/** The newest check of the address set now. */
export interface LastCheck {
  at: number;
  passed: boolean;
}

/** The grant used last. */
export interface LastUse extends Named {
  used: number;
}

/** A tool the answering server serves. */
export interface Tool {
  name: string;
  provider: string;
  title: string | null;
}

/** `/api/door`'s answer, each part null when it was not read and `undefined` when the
 * answer has no such part at all. */
export interface Door {
  state: "up" | "error";
  detail: string | null;
  today: string | null;
  elsewhere: string | null;
  switch: boolean | null;
  server: string | null;
  served: string | null;
  address: string | null;
  source: string | null;
  edge: string | null;
  port: number | null;
  reached_ports: number[] | null;
  local_port: number | null;
  tunnel: string | null;
  tunnel_state: string | null;
  last_use: LastUse | null | undefined;
  last_check: LastCheck | null | undefined;
  tools: Tool[] | null;
  withheld: string[] | null;
  gates: string[] | null;
  faults: Fault[];
}

function strings(value: unknown): string[] | null {
  return Array.isArray(value) ? value.filter((one): one is string => typeof one === "string") : null;
}

function fault(value: unknown): Fault | null {
  if (typeof value !== "object" || value === null) return null;
  const row = value as Record<string, unknown>;
  const kind = text(row.kind);
  const one = text(row.one);
  if (kind === null || one === null) return null;
  return { kind, one, two: typeof row.two === "string" ? row.two : "", fix: text(row.fix) };
}

function lastUse(value: unknown): LastUse | null | undefined {
  if (value === undefined) return undefined;
  if (typeof value !== "object" || value === null) return null;
  const row = value as Record<string, unknown>;
  const used = number(row.used);
  if (used === null) return null;
  return { label: text(row.label), app: text(row.app), client_name: text(row.client_name),
           kind: text(row.kind), used };
}

function lastCheck(value: unknown): LastCheck | null | undefined {
  if (value === undefined) return undefined;
  if (typeof value !== "object" || value === null) return null;
  const row = value as Record<string, unknown>;
  const at = number(row.at);
  if (at === null || typeof row.passed !== "boolean") return null;
  return { at, passed: row.passed };
}

function tools(value: unknown): Tool[] | null {
  if (!Array.isArray(value)) return null;
  const out: Tool[] = [];
  for (const one of value) {
    if (typeof one !== "object" || one === null) continue;
    const row = one as Record<string, unknown>;
    const name = text(row.name);
    if (name !== null) out.push({ name, provider: text(row.provider) ?? "", title: text(row.title) });
  }
  return out;
}

/** The Door from `/api/door`'s data; null when the data is no answer at all. */
export function parseDoor(data: unknown): Door | null {
  if (typeof data !== "object" || data === null || Array.isArray(data)) return null;
  const d = data as Record<string, unknown>;
  if (d.state !== "up" && d.state !== "error") return null;
  const ports = Array.isArray(d.reached_ports)
    ? d.reached_ports.filter((port): port is number => number(port) !== null) : null;
  return {
    state: d.state,
    detail: text(d.detail),
    today: text(d.today),
    elsewhere: text(d.elsewhere),
    switch: typeof d.switch === "boolean" ? d.switch : null,
    server: text(d.server),
    served: text(d.served),
    address: text(d.address),
    source: text(d.source),
    edge: text(d.edge),
    port: number(d.port),
    reached_ports: ports,
    local_port: number(d.local_port),
    tunnel: text(d.tunnel),
    tunnel_state: text(d.tunnel_state),
    last_use: lastUse(d.last_use),
    last_check: lastCheck(d.last_check),
    tools: tools(d.tools),
    withheld: strings(d.withheld),
    gates: strings(d.gates),
    faults: Array.isArray(d.faults) ? d.faults.map(fault).filter((one): one is Fault => one !== null) : [],
  };
}

// -- the state line -----------------------------------------------------------------------

/** The Door's state line; `heavy` draws it in heavier words, for a state that needs you. */
export interface StateLine {
  text: string;
  heavy: boolean;
}

export const OFF = "Off. The connector answers nobody.";
export const OFF_STILL_RUNNING = "The switch is off, but the connector is still running";
export const OFF_CANT_TELL = "The switch is off, and Moxi can't tell whether the connector stopped";
export const ON_CANT_TELL = "On, but Moxi can't tell whether the server is running";
export const ON_UNREACHABLE = "On, but your apps can't reach it";
export const ON_UNSIGNED = "On, and a call without a sign-in wasn't refused";
export const ON_OTHER_ADDRESS = "On, but not at the address that is set";
export const ON_CHECK_FAILED = "On, but the last check failed";
export const ON_REACHABLE = "On. Reachable from the internet when last checked.";
export const ON_RUNNING = "On. The server is running at the address that is set.";

function has(door: Door, kind: string): boolean {
  return door.faults.some((one) => one.kind === kind);
}

const plain = (line: string): StateLine => ({ text: line, heavy: false });
const heavy = (line: string): StateLine => ({ text: line, heavy: true });

/** The first state line that holds for `door`; null when the parts it needs weren't read. */
export function stateLine(door: Door): StateLine | null {
  if (door.elsewhere !== null) return plain(door.elsewhere);
  if (door.state !== "up" || door.switch === null || door.server === null) return null;
  if (!door.switch) {
    if (door.server === "nobody") return plain(OFF);
    if (door.server === "answers") return heavy(OFF_STILL_RUNNING);
    return heavy(OFF_CANT_TELL);
  }
  if (door.server === "unknown") return heavy(ON_CANT_TELL);
  if (door.server === "nobody" || door.served === null) return heavy(ON_UNREACHABLE);
  if (has(door, "unsigned")) return heavy(ON_UNSIGNED);
  if (has(door, "other-address")) return heavy(ON_OTHER_ADDRESS);
  if (has(door, "check")) return heavy(ON_CHECK_FAILED);
  if (door.last_check?.passed === true && door.edge === "cloudflare") return plain(ON_REACHABLE);
  return plain(ON_RUNNING);
}

/** The Door is off, with nobody at the control socket: the state that shows the steps to
 * turn it on, and the one state in which the page draws no other group's trouble. */
export function isOff(door: Door): boolean {
  return door.state === "up" && door.elsewhere === null && door.switch === false
    && door.server === "nobody";
}

/** The status mark before the state line: failed with a failure notice, waiting with
 * a warning or a state that needs you, running while on and well, off otherwise. */
export function stateMark(door: Door): "failed" | "waiting" | "running" | "off" {
  const notices = faultViews(door);
  if (notices.some((one) => one.notice === "failure")) return "failed";
  if (notices.length > 0 || stateLine(door)?.heavy) return "waiting";
  return door.switch === true && door.elsewhere === null ? "running" : "off";
}

// -- the proof line -----------------------------------------------------------------------

export const NO_CALL_YET = "no call yet";
export const NOT_CHECKED_YET = "not checked yet";

/** The proof line's parts, while the switch is on: the last call, and the last check; each
 * only with its fact. Empty when the switch isn't on. */
export function proofLine(door: Door, times: Times): string[] {
  if (door.state !== "up" || door.elsewhere !== null || door.switch !== true) return [];
  const parts: string[] = [];
  const use = door.last_use;
  if (use) parts.push(`last call ${times.near(use.used, { words: true })}, from ${usedBy(use)}`);
  else if (use === null && !has(door, "grants")) parts.push(NO_CALL_YET);
  const check = door.last_check;
  if (check) {
    const outside = door.edge === "cloudflare" ? " from outside" : "";
    parts.push(`checked ${times.near(check.at, { words: true })}${outside}`);
  } else if (check === null) parts.push(NOT_CHECKED_YET);
  return parts;
}

// -- the faults ---------------------------------------------------------------------------

/** A notice and its fix. `copy` says the fix is a command to copy. */
export interface FaultView {
  kind: string;
  what: string;
  why: string;
  fix: string | null;
  copy: boolean;
  notice: "failure" | "waiting";
}

/** The answer's notices in order. A checked edge is a note on the Checked line. */
export function faultViews(door: Door): FaultView[] {
  if (door.elsewhere !== null) return [];
  return door.faults.filter((one) => one.kind !== "edge" || door.last_check?.passed !== true)
    .map((one) => ({ kind: one.kind, what: one.one, why: one.two, fix: one.fix,
                     copy: one.fix !== null, notice: one.kind === "edge" ? "waiting" : "failure" }));
}

// -- the steps to turn it on --------------------------------------------------------------

export const TURN_ON_FIRST = "Turning it on is done at your terminal. Read the security notes first: anyone on the "
  + "internet can then call the connector's address.";
export const SET_ADDRESS_BY_HAND = "Set its address in Settings › connector";

/** A step, or a line of the opened Door: a command to copy, or words to read. */
export interface Step {
  command: string | null;
  text: string | null;
}

const command = (line: string): Step => ({ command: line, text: null });
const words = (line: string): Step => ({ command: null, text: line });

/** The steps that turn the door on, in order, shown only in the Off state; with tunnel
 * installed the address is tunnel's to add, without it it is typed in Settings. */
export function turnOnSteps(hasTunnel: boolean): Step[] {
  return [
    command("moxi connector enable"),
    hasTunnel ? command("moxi tunnel add connector/mcp") : words(SET_ADDRESS_BY_HAND),
    command("moxi connector check"),
  ];
}

// -- the Door opened ----------------------------------------------------------------------

/** A line of the opened Door: its label and words; `copy` the text a Copy beside it copies,
 * `note` dim words after it, and `link` a page it names (`services` for Services' row of
 * the connector's server, `settings` for Settings › connector). */
export interface DoorLine {
  key: string;
  label: string;
  value: string;
  copy: string | null;
  note: string | null;
  link: "services" | "settings" | null;
}

export const SERVER_WORDS: Readonly<Record<string, string>> = Object.freeze({
  answers: "running",
  nobody: "not running",
  unknown: "didn't answer in time",
});
export const PASTE_THIS = "this is what you paste into the app";
export const SECURITY_NOTES = "Security notes";
/** The connector's security notes, its page's section first: the published document, so
 * the link leads somewhere on every install. */
export const SECURITY_URL = "https://github.com/CodeManEthan/moxi/blob/main/packages/connector/docs/security.md"
  + "#the-connectors-page";
export const WHERE_EACH_APP = "Where each app takes it";
/** The README's part on each app: where it keeps its connector settings. */
export const APPS_URL = "https://github.com/CodeManEthan/moxi/blob/main/packages/connector/README.md#apps";
export const CODE_HERE = "a sign-in code can be made at your terminal here";
export const NO_CODE_HERE = "no sign-in code can be made on this machine";

/** The address an app is given: the connector's address with its MCP path. */
export function mcpAddress(address: string): string {
  return `${address.replace(/\/+$/, "")}/mcp`;
}

function line(key: string, label: string, value: string, more: Partial<DoorLine> = {}): DoorLine {
  return { key, label, value, copy: null, note: null, link: null, ...more };
}

/** The opened Door, one line each, every line only with its fact: Switch, Server, Address,
 * Port, Checked, Tools and what is kept from every app, Codes, and Settings. */
export function doorLines(door: Door, times: Times, { services }: { services: boolean }): DoorLine[] {
  if (door.state !== "up" || door.elsewhere !== null) return [];
  const out: DoorLine[] = [];
  if (door.switch !== null) out.push(line("switch", "Switch", door.switch ? "on" : "off"));
  if (door.server !== null && Object.hasOwn(SERVER_WORDS, door.server)) {
    out.push(line("server", "Server", SERVER_WORDS[door.server], { link: services ? "services" : null }));
  }
  if (door.address !== null) {
    const full = mcpAddress(door.address);
    out.push(line("address", "Address", full, { copy: full, note: PASTE_THIS }));
  }
  if (door.port !== null) out.push(line("port", "Port", String(door.port)));
  if (door.last_check) {
    const outcome = door.last_check.passed ? "passed" : "failed";
    const edge = door.last_check.passed ? door.faults.find((one) => one.kind === "edge") : undefined;
    out.push(line("checked", "Checked", `${times.near(door.last_check.at, { words: true })}, ${outcome}`,
                  { note: edge?.one ?? null }));
  } else if (door.last_check === null) out.push(line("checked", "Checked", NOT_CHECKED_YET));
  if (door.tools !== null) {
    const modules = [...new Set(door.tools.map((tool) => tool.provider).filter((name) => name !== ""))];
    const n = door.tools.length;
    out.push(line("tools", "Tools", modules.length ? `${n}, from ${modules.join(", ")}` : String(n)));
  }
  if (door.withheld !== null && door.withheld.length > 0) {
    out.push(line("withheld", "Kept from every app", door.withheld.join(", "), { link: "settings" }));
  }
  if (door.gates !== null) out.push(line("codes", "Codes", door.gates.length > 0 ? CODE_HERE : NO_CODE_HERE));
  out.push(line("settings", "Settings", "Settings › connector", { link: "settings" }));
  return out;
}

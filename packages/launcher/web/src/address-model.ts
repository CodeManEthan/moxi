// The address that opens Home's box in one state, worked out with no DOM so the Node tests
// can drive it. prompt.ts reads it when the piece connects.
//
// The address is a path under Home, `/m/ui/box/<state>/<id>`: the shell routes by pathname,
// and a link's search and hash do not travel with an in-document move. One segment after
// the state, so an id that holds a slash survives encoding. `resume` is the box on one
// past session, its text the brief a press of the button sends. `name` fills the box with
// a comms name, or opens the seat whose identity that name is, with its preset. `project`
// puts the box on a project. `seat` and `preset` put that seat or project preset on, and
// `preset/<preset>:<name>` fills the comms name too: a preset's name holds no `:`, so the
// segment is split at its first. Only a seat's name or a preset's address applies a preset.
// `again` is the box on one earlier launch, by its request id, to run it again as it ran.
// `edit-seat`, `edit-preset` and `edit-helper` open that preset's or helper's side sheet,
// and `new/project-preset`, `new/helper` and `new/helper/<helper>` an empty one, the last
// filled from a shipped helper; the one address with two segments after its state.
// The address opens the box. A resume or a run again waits for the button: nothing is
// sent to `/api/resume` or `/api/launch` until then.
//
// On a resume address the box names the session it is on in one line (`pastLine`): its
// harness, where it ran, its comms name, its place and when it last ran, as launcher's
// past-sessions entry gives them; until that entry is read, or when there is none, the
// session's id. The press sends only the session and the box's text, so the place, the
// harness and model chip and Options are shown off there.

import type { TimeAt, Times } from "/m/ui/client.js";

import type { ChildSummary, Preset, PresetProblem, Presets } from "./panel.ts";
import { fileProblems } from "./preset-model.ts";
import { ACP, SESSIONS_PAGE, placeTime, tilde } from "./prompt-model.ts";
import type { Listed, Pick } from "./prompt-model.ts";

/**
 * The box's addressed states, each with one segment after it. `resume` is the box on one
 * past session, `again` on one earlier launch. `new` opens an empty side sheet, its
 * segment the sheet's kind (`NEW_KINDS`).
 */
export type BoxState =
  | "again"
  | "edit-helper"
  | "edit-preset"
  | "edit-seat"
  | "name"
  | "new"
  | "preset"
  | "project"
  | "resume"
  | "seat";

/** The empty sheets `box/new/<kind>` opens. */
export type NewKind = "helper" | "project-preset";

/**
 * One address: which state, and the session id, comms name, project key, preset, helper,
 * launch's request id or new sheet's kind it names, decoded. `name` is the comms name a
 * `preset` address gives after its `:`; `from` the helper a `new/helper` sheet is filled
 * from. Each is there only when the address gives it.
 */
export interface BoxAddress {
  state: BoxState;
  id: string;
  name?: string;
  from?: string;
}

const STATES: readonly BoxState[] = [
  "again",
  "edit-helper",
  "edit-preset",
  "edit-seat",
  "name",
  "new",
  "preset",
  "project",
  "resume",
  "seat",
];

const NEW_KINDS: readonly NewKind[] = ["helper", "project-preset"];

function isState(value: string): value is BoxState {
  return (STATES as readonly string[]).includes(value);
}

function decoded(segment: string): string | null {
  try {
    return decodeURIComponent(segment);
  } catch {
    return null;
  }
}

/**
 * The address `pathname` names, or null when it names none: not this path, a state the
 * box has no name for, a segment too many or too few, or an id that does not decode. A
 * `preset` address's segment is split at its first `:`, since a preset's name holds none
 * and a comms name may. Only `new/helper` takes a second segment, the helper to copy.
 */
export function boxAddress(pathname: string): BoxAddress | null {
  const match = /^\/m\/ui\/box\/([^/]+)\/([^/]+)(?:\/([^/]+))?\/?$/.exec(pathname);
  if (match === null || !isState(match[1])) return null;
  const state = match[1];
  const id = decoded(match[2]);
  if (id === null || id === "") return null;
  if (state === "new") {
    if (!(NEW_KINDS as readonly string[]).includes(id)) return null;
    if (match[3] === undefined) return { state, id };
    const from = decoded(match[3]);
    if (id !== "helper" || from === null || from === "") return null;
    return { state, id, from };
  }
  if (match[3] !== undefined) return null;
  if (state === "preset") {
    const cut = id.indexOf(":");
    if (cut === -1) return { state, id };
    const preset = id.slice(0, cut);
    const name = id.slice(cut + 1);
    if (preset === "" || name === "") return null;
    return { state, id: preset, name };
  }
  return { state, id };
}

/**
 * The route of an address, without `/m/ui/`: its id encoded as one segment. `more` is the
 * comms name a `preset` address gives, after a `:`, or the helper a `new/helper` sheet is
 * filled from, as a second segment; any other state ignores it.
 */
export function boxRoute(state: BoxState, id: string, more: string | null = null): string {
  const head = `box/${state}/${encodeURIComponent(id)}`;
  if (more === null || more === "") return head;
  if (state === "preset") return `${head}:${encodeURIComponent(more)}`;
  if (state === "new" && id === "helper") return `${head}/${encodeURIComponent(more)}`;
  return head;
}

/** The path of an address, as `boxRoute` builds it, under `/m/ui/`. */
export function boxPath(state: BoxState, id: string, more: string | null = null): string {
  return `/m/ui/${boxRoute(state, id, more)}`;
}

/** The read of the one past session a resume address names. `session` is asked alone. */
export function sessionRead(id: string): string {
  return `api/sessions?session=${encodeURIComponent(id)}`;
}

/** The read of the past-sessions entry of the one launch an `again` address names, by its
 * request id. */
export function launchRead(id: string): string {
  return `api/sessions?request=${encodeURIComponent(id)}`;
}

/** Where a past-sessions entry's launch ran, its slot as a number; null for none. */
export function pastRan(past: { target: string; slot: string | null }): { target: string; slot: number | null } {
  const slot = past.slot === null ? NaN : Number(past.slot);
  return { target: past.target, slot: Number.isInteger(slot) ? slot : null };
}

/** The label of the line in the box that names the session a resume address is on. */
export const PAST_LABEL = "Session";

/** What `pastLine` reads of a past-sessions entry. */
export interface PastFacts {
  harness: string;
  target: string;
  slot: string | null;
  identity: string | null;
  project_key: string | null;
  cwd: string;
  created_at: string;
}

/**
 * The words of the line that names the session a resume address is on:
 * `claude · slot 3 · planner · billing-export · ran 07:40`, an `acp` launch's place named
 * `Sessions page`. Each part the entry doesn't give is left out. The place is the session's project when projects is there and it ran
 * in one, else its folder, the home folder written `~`. Without an entry, the id.
 */
export function pastLine(id: string, past: PastFacts | null,
                         { projects, home, times, now }:
                         { projects: boolean; home: string; times: Times; now: TimeAt }): string {
  if (past === null) return id;
  const where = past.target === "slot" && past.slot ? `slot ${past.slot}` : past.target === ACP ? SESSIONS_PAGE : past.target;
  const place = projects && past.project_key ? past.project_key : past.cwd === "" ? "" : tilde(past.cwd, home);
  const time = placeTime(past.created_at, times, now);
  return [past.harness, where, past.identity ?? "", place, time === "" ? "" : `ran ${time}`]
    .filter((part) => part !== "").join(" · ");
}

/** The line under the box when a resume address names no session. */
export const NOTHING_TO_RESUME = "Nothing to resume";

/** The resume button's words: where that session's resume runs. */
export function resumeWords(target: string, slot: string | null): string {
  if (target === "terminal") return "Copy resume";
  if (target === "slot" && slot) return `Resume in slot ${slot}`;
  if (target === "slot") return "Resume in a slot";
  return "Resume";
}

/**
 * The place a resume address puts the line on: the session's project when projects is
 * there and the session ran in one, else its folder. No preset goes with it.
 */
export function resumePlace(past: { project_key: string | null; cwd: string }, projects: boolean): Pick {
  if (projects && past.project_key) return { kind: "project", key: past.project_key };
  return { kind: "folder", path: past.cwd === "" ? "~" : past.cwd };
}

/** What an address names that may not be there: a seat preset, a project preset, a helper. */
export type Named = "helper" | "project" | "seat";

/** The line in the box when the preset or helper an address names is not there. */
export function missingWords(named: Named, name: string): string {
  if (named === "seat") return `No seat preset is named ${name}.`;
  if (named === "project") return `No project preset is named ${name}.`;
  return `No helper is named ${name}.`;
}

/** The line in the box when the presets an address needs could not be read, with why. */
export function unreadWords(why: string): string {
  return `The presets could not be read: ${why.replace(/\.+$/, "")}.`;
}

/**
 * Why a read of `/api/presets` can't say whether the preset an address names is there:
 * the read failed, its answer was none the page can read or says an error, or the presets
 * file itself has a problem (then no preset is listed). Null when the read can say.
 */
export function presetsWhy(status: number, read: Presets | null): string | null {
  if (read === null) return status === 200 ? "the answer could not be read" : `the page server answered ${status}`;
  if (read.state === "error") return read.detail ?? "the launcher could not read them";
  const file: PresetProblem[] = fileProblems(read.problems);
  return file.length === 0 ? null : file[0].problem;
}

/**
 * The place a name address puts the line on when the name is no seat's: the project of
 * kind `agent` whose key is that name, as the place menu lists it. Null for none.
 */
export function agentPlace(listed: readonly Listed[] | null, name: string): Pick | null {
  const row = (listed ?? []).find((item) => item.kind === "agent" && item.key === name);
  return row === undefined ? null : { kind: "project", key: row.key };
}

/** The line in the box when a helper two modules ship is named: it can't be opened. */
export function conflictWords(name: string, origin: string): string {
  return `The helper ${name} can't be opened: ${origin.replace(/\.+$/, "")}.`;
}

/** The line in the box when a copy of the user's own helper is asked for. */
export const COPY_OWN = "Only a helper that comes with a module can be copied.";

/**
 * The side sheet a sheet address opens: a seat or project preset's, an empty one for a new
 * project preset, a helper's (`mode` as `openChild` takes it) or an empty helper's; or the
 * line the box says instead, when what the address names is not there or can't be opened.
 */
export type SheetOpen =
  | { open: "edit"; kind: "project" | "seat"; name: string }
  | { open: "new" }
  | { open: "child"; summary: ChildSummary; mode: "copy" | "edit" | null }
  | { open: "new-child" }
  | { open: "none"; note: string };

/** Whether `address` opens a side sheet. */
export function isSheetAddress(address: BoxAddress | null): boolean {
  return address !== null && ["edit-helper", "edit-preset", "edit-seat", "new"].includes(address.state);
}

/**
 * What a sheet address opens, from the presets and helpers `/api/presets` listed; null for
 * an address that opens no sheet. A helper two modules ship (its `origin` starts with
 * `conflict`) is not opened, nor a copy of the user's own helper.
 */
export function sheetOf(address: BoxAddress, presets: readonly Preset[],
                        children: readonly ChildSummary[]): SheetOpen | null {
  if (address.state === "new") {
    if (address.id === "project-preset") return { open: "new" };
    if (address.from === undefined) return { open: "new-child" };
  }
  if (address.state === "edit-seat" || address.state === "edit-preset") {
    const kind = address.state === "edit-seat" ? "seat" : "project";
    const found = presets.some((preset) => preset.kind === kind && preset.name === address.id);
    return found ? { open: "edit", kind, name: address.id } : { open: "none", note: missingWords(kind, address.id) };
  }
  const copy = address.state === "new";
  if (!copy && address.state !== "edit-helper") return null;
  const name = copy ? address.from ?? "" : address.id;
  const summary = children.find((child) => child.name === name);
  if (summary === undefined) return { open: "none", note: missingWords("helper", name) };
  if (summary.origin.startsWith("conflict")) return { open: "none", note: conflictWords(name, summary.origin) };
  if (copy && summary.user) return { open: "none", note: COPY_OWN };
  return { open: "child", summary, mode: copy ? "copy" : summary.user ? null : "edit" };
}

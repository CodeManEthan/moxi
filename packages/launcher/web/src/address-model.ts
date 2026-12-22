// The address that opens Home's box in one state, worked out with no DOM so the Node tests
// can drive it. prompt.ts reads it when the piece connects.
//
// The address is a path under Home, `/m/ui/box/<state>/<id>`: the shell routes by pathname,
// and a link's search and hash do not travel with an in-document move. One segment after
// the state, so an id that holds a slash survives encoding. `resume` is the box on one
// past session, its text the brief a press of the button sends. `name` fills the box with
// a comms name, or opens the seat whose identity that name is, with its preset. `project`
// puts the box on a project. Only a seat's name applies a preset.
// The address opens the box. A resume waits for the button: nothing is sent to
// `/api/resume` until then.
//
// On a resume address the box names the session it is on in one line (`pastLine`): its
// harness, where it ran, its comms name, its place and when it last ran, as launcher's
// past-sessions entry gives them; until that entry is read, or when there is none, the
// session's id. The press sends only the session and the box's text, so the place, the
// harness and model chip and Options are shown off there.

import type { TimeAt, Times } from "/m/ui/client.js";

import { ACP, SESSIONS_PAGE, placeTime, tilde } from "./prompt-model.ts";
import type { Pick } from "./prompt-model.ts";

/** The box's addressed states. `resume` is the box on one past session. */
export type BoxState = "resume" | "name" | "project";

/** One address: which state, and the session id, comms name or project key it names. */
export interface BoxAddress {
  state: BoxState;
  /** Decoded. A session id, a comms name, or a project key. */
  id: string;
}

const STATES: readonly BoxState[] = ["resume", "name", "project"];

function isState(value: string): value is BoxState {
  return (STATES as readonly string[]).includes(value);
}

/**
 * The address `pathname` names, or null when it names none: not this path, a state the
 * box has no name for, or an id that does not decode.
 */
export function boxAddress(pathname: string): BoxAddress | null {
  const match = /^\/m\/ui\/box\/([^/]+)\/([^/]+)\/?$/.exec(pathname);
  if (match === null || !isState(match[1])) return null;
  let id: string;
  try {
    id = decodeURIComponent(match[2]);
  } catch {
    return null;
  }
  if (id === "") return null;
  return { state: match[1], id };
}

/** The path of an address, its id encoded as one segment. */
export function boxPath(state: BoxState, id: string): string {
  return `/m/ui/box/${state}/${encodeURIComponent(id)}`;
}

/** The route `navigate("ui", route)` takes for an address, without the module. */
export function boxRoute(state: BoxState, id: string): string {
  return `box/${state}/${encodeURIComponent(id)}`;
}

/** The read of the one past session a resume address names. `session` is asked alone. */
export function sessionRead(id: string): string {
  return `api/sessions?session=${encodeURIComponent(id)}`;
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

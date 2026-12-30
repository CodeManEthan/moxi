// What Home's box shows of a launch before it runs, worked out with no DOM so the Node tests
// can drive it. prompt.ts draws it.
//
// `Preview` is the last entry of the button's menu, under the places a launch runs in. A
// click sends the request the button would send to `/api/preview` and draws the whole answer
// under the box with the launcher's panel's own renderer (`preview.ts`), with `Launch` while
// the answer holds a ticket. Each place the menu offers is previewed as the button would
// launch it there; `previewEntry` says, for the place the button names, whether a preview
// can be made and what the entry says.
//
// A brief that the applied preset or the user's `[defaults]` writes inline is withheld by
// `/api/form`, so its text never reaches the page and a launch from the box leaves it out.
// A dim line under the box names it, `Seat planner's brief is not sent`, with `Send it too`.
// Once chosen, a launch with the box empty sends that brief; text in the box, or a brief
// file, is the first turn in its place, since a launch sends one brief. The choice holds
// across launches while the preset it was made under stays applied; applying another preset
// clears it. Standing instructions written inline are always sent, so they get no line.
//
// Every string here goes into the page as text.

import type { FieldDescriptor } from "/m/ui/client.js";

import { choiceKey } from "./panel.ts";
import type { Choice, Form, Preview, PreviewChild } from "./panel.ts";
import type { Run } from "./prompt-model.ts";

export const PREVIEW = "Preview";
/** The entry's dim words. */
export const PREVIEW_SAYS = "shows what it runs, without launching";
export const PREVIEWING = "Previewing…";
/** The line drawn in place of `Launch` once the request differs from the one previewed. */
export const PREVIEW_STALE = "What you would launch has changed since this preview. Preview again to launch it.";

/** The `Preview` entry for the place the button names: its words, and whether a click
 * previews. */
export interface PreviewEntry {
  lead: string;
  words: string;
  able: boolean;
}

/** The entry's dim words while the button is set to Cloud. */
export const CLOUD_NO_PREVIEW = "a cloud start has no preview";

/** The entry for `run`, the place the button names. Every place a launch runs in has a
 * preview; Cloud, which starts no launch, has none, so the entry is dim. */
export function previewEntry(run: Run): PreviewEntry {
  if (run.target === "cloud") return { lead: PREVIEW, words: CLOUD_NO_PREVIEW, able: false };
  return { lead: PREVIEW, words: PREVIEW_SAYS, able: true };
}

/** The comms name `preview` binds as it is shown, `name@scope` outside the global scope, or
 * null when the launch binds none. */
export function previewIdentity(preview: Preview): string | null {
  if (preview.identity === null || preview.identity === "") return null;
  return preview.scope !== null && preview.scope !== "" ? `${preview.identity}@${preview.scope}` : preview.identity;
}

// --- a brief the preset writes inline --------------------------------------------------------

export const SEND_TOO = "Send it too";
export const DONT_SEND = "Don't send it";

/** The line under the box for a withheld brief: its words, and the word that turns the
 * choice. */
export interface InlineBrief {
  text: string;
  act: string;
  sending: boolean;
}

/** Whose brief it is, as the line names it: `seat planner's brief`, `project preset kestrel's
 * brief` or `your [defaults]' brief`. */
export function briefOwner(source: string, choice: Choice): string {
  if (source === "preset" && choice.kind === "seat") return `seat ${choice.name}'s brief`;
  if (source === "preset" && choice.kind === "project") return `project preset ${choice.name}'s brief`;
  return "your [defaults]' brief";
}

function capital(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/**
 * The line for the brief `form` withholds, or null where there is none to name: the form
 * is read for `choice`, the launch form has the `brief` row, and the brief's text comes from
 * the preset or `[defaults]`. `sending` is whether `Send it too` was chosen for `choice`;
 * `box` and `file` are the box's text and the brief file set through the `+`, either of
 * which goes as the brief in its place.
 */
export function inlineBrief(form: Form | null, fields: readonly FieldDescriptor[], choice: Choice,
                            sending: boolean, box: string, file: string): InlineBrief | null {
  const row = form?.rows.find((item) => item.name === "brief" && item.withheld) ?? null;
  if (row === null || !fields.some((field) => field.name === "brief")) return null;
  const owner = briefOwner(row.source, choice);
  if (!sending) return { text: `${capital(owner)} is not sent`, act: SEND_TOO, sending };
  if (file !== "") return { text: `The brief file is sent in place of ${owner}`, act: DONT_SEND, sending };
  if (box !== "") return { text: `The text in the box is sent in place of ${owner}`, act: DONT_SEND, sending };
  return { text: `${capital(owner)} is sent`, act: DONT_SEND, sending };
}

/** The preset `Send it too` holds for, by its key, once `choice` is applied: the same while
 * `choice` is the preset it was chosen under, else null, so another preset clears it. */
export function sendForAt(sendFor: string | null, choice: Choice): string | null {
  return sendFor !== null && sendFor === choiceKey(choice) ? sendFor : null;
}

/** The rows `launchRequest` sends although the form withheld them: the brief, while the line
 * offers it and `Send it too` holds. */
export function sentRows(line: InlineBrief | null): string[] {
  return line !== null && line.sending ? ["brief"] : [];
}

// --- the children a launch records -----------------------------------------------------------

/** The heading over the children a preview lists. */
export const CHILDREN = "Children";

/** One child a preview lists, as words: its name and where it came from, then how it runs
 * and where its report goes, then each catalog row it sets. */
export interface ChildWords {
  name: string;
  from: string;
  runs: string;
  rows: string[];
}

/** `child` as the preview's lines name it. */
export function childWords(child: PreviewChild): ChildWords {
  const from = child.preset === child.name ? child.origin : `${child.preset}, ${child.origin}`;
  const runs = [
    `start ${child.start}`, `route ${child.route}`, `target ${child.target.join(", ") || "none"}`,
    `lifetime ${child.lifetime}`, `report to ${child.report_to}`,
  ].join(" · ");
  return { name: child.name, from, runs, rows: child.overrides.map((row) => `${row.name} = ${row.value}`) };
}

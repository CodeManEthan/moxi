// What the two preset triggers on the line above Home's box offer and apply, worked out
// with no DOM so the Node tests can drive it. prompt.ts draws them.
//
// A launch from Home starts from at most one preset: a seat or a project preset. The
// applied one's values are the form's fill, so they are the baseline the Changed line and
// the count measure from; the permission rows it sets off the user's usual values are named
// on a line of their own under the box.
//
// `Project preset` and `Seat preset` each open a palette of their own kind: a find field,
// the count, `No project preset` (or `No seat preset`) while nothing is typed, then a row
// per preset with where it puts the launch, what it sets and `Launch`. The active row also
// offers `Edit`. The Project palette
// sorts by project, then by preset name, case folded, a preset that names no project after
// those that do; the Seat palette sorts by name. Find keeps that order and matches a
// preset's name, its place and what it sets, case folded. A preset with a problem at level
// `error` says `needs a fix`, and the file's own problems sit at the palette's foot.
//
// A seat runs when a launch running now holds its name: its `identity` is the seat's, or it
// was made from the seat. Its row then says `running` and offers `Open` in place of
// `Launch`, to the newest such launch, and the line under the box names where it runs.
//
// A preset applies only when it is picked from its palette. A place picked on the line
// moves the line and applies none: a project picked takes a project preset off, a seat
// stays, and a folder or Scratch leaves the preset as it was. A preset picked moves the
// line to the place it names, when it names one the line can show, a scratch folder among
// them. Without projects a project preset names no place.
//
// Every string here goes into the page as text.

import type { FormValue } from "/m/ui/client.js";

import { NO_PRESET } from "./panel.ts";
import type { Choice, Preset, PresetProblem } from "./panel.ts";
import { isDanger, rowLabel, valueNow } from "./options-model.ts";
import type { OffRow, PanelField, Word } from "./options-model.ts";
import { SCRATCH_PICK, SCRATCH_SAYS, tilde, typedFolder } from "./prompt-model.ts";
import type { Pick } from "./prompt-model.ts";
import { runsWhere } from "./running-model.ts";
import type { RunningEntry } from "./running-model.ts";

/** The word in front of the line under the box that names what the applied preset sets. */
export const PRESET = "Preset";

/** What a trigger says with no preset of its kind applied, drawn dim. */
export const NONE = "none";

/** The two kinds of preset, each with its own trigger and palette. */
export type Kind = "project" | "seat";

/** The words of one kind's trigger and palette. */
export interface PaletteWords {
  /** The word in front of the trigger on the line above the box. */
  trigger: string;
  title: string;
  sub: string;
  /** The find field's placeholder. */
  find: string;
  /** The first row, which takes a preset of this kind off. */
  none: string;
  /** The column heads, after the tick: the name's, the place's and what it sets. */
  heads: readonly [string, string, string];
  /** The key hints at the foot: each key and what it does. */
  keys: readonly (readonly [string, string])[];
  /** The foot control that opens the sheet for a new preset of this kind. */
  create: string;
}

export const PALETTES: Readonly<Record<Kind, PaletteWords>> = {
  project: {
    trigger: "Project preset", title: "Project presets", sub: "where to work, by project",
    find: "Find a project preset", none: "No project preset", heads: ["Preset", "Project", "Sets"],
    keys: [["↵", "pick"], ["shift ↵", "launch"], ["e", "edit"]],
    create: "+ New project preset",
  },
  seat: {
    trigger: "Seat preset", title: "Seat presets", sub: "named agents, each with its project",
    find: "Find a seat or its project", none: "No seat preset", heads: ["Seat", "Project", "Sets"],
    keys: [["↵", "pick"], ["shift ↵", "launch or open"], ["e", "edit"]],
    create: "+ New seat preset",
  },
};

/** What a row says of a preset with a problem at level `error`. */
export const NEEDS_FIX = "needs a fix";
/** What a seat's row says while a launch running now holds its name. */
export const RUNNING = "running";
/** A row's act for a preset to launch at once, and for a running seat's session. */
export const LAUNCH = "Launch";
export const OPEN = "Open";
/** The word that closes a palette on a phone. */
export const CLOSE = "Close";

/** The rows of a preset's values a row names, in this order. */
export const NAMED_ROWS = ["harness", "model", "effort"] as const;

/** Whether two choices are the same preset, or both none. */
export function sameChoice(a: Choice, b: Choice): boolean {
  return a.kind === b.kind && a.name === b.name;
}

/** A preset as the choice that applies it. */
export function choiceFor(preset: Preset): Choice {
  return preset.kind === "seat" || preset.kind === "project" ? { kind: preset.kind, name: preset.name } : NO_PRESET;
}

/** One value a preset sets, as text; null when it sets none or it is not one word. */
function presetValue(preset: Preset, name: string): string | null {
  const found = preset.values.find((row) => row.name === name);
  return found !== undefined && typeof found.value === "string" && found.value !== "" ? found.value : null;
}

/** Whether a seat's `home` is a path: it holds `/` or `\`, or starts with `~` or `.`; any
 * other is a project's key. */
export function homeIsPath(home: string): boolean {
  return /[/\\]/.test(home) || home.startsWith("~") || home.startsWith(".");
}

/**
 * The place a preset puts the launch, as the line above the box would pick it: a scratch
 * folder when it sets `scratch`, else a seat's `home`, else the preset's `project`, else its
 * `cwd`. A project's key is a place only with projects, and a path only when it is absolute
 * or starts with `~`. Without projects a project preset names no place. Null when there is
 * none the line can show.
 */
export function presetPlace(preset: Preset, projects: boolean): Pick | null {
  if (preset.kind === "project" && !projects) return null;
  if (presetValue(preset, "scratch") === "true") return SCRATCH_PICK;
  const home = preset.kind === "seat" ? presetValue(preset, "home") : null;
  if (home !== null && !homeIsPath(home)) return projects ? { kind: "project", key: home } : null;
  const project = home === null ? presetValue(preset, "project") : null;
  if (project !== null) return projects ? { kind: "project", key: project } : null;
  const path = typedFolder(home ?? presetValue(preset, "cwd") ?? "");
  return path === null ? null : { kind: "folder", path };
}

/** The order of a case-folded text: `a` before `b` is below 0. */
function folded(a: string, b: string): number {
  const x = a.toLowerCase();
  const y = b.toLowerCase();
  return x < y ? -1 : x > y ? 1 : a < b ? -1 : a > b ? 1 : 0;
}

/** The preset applied once `pick` is picked on the line above the box, `applied` being the
 * one applied before. A seat stays. A project takes a project preset off: no preset is
 * applied by picking a place. A folder or Scratch leaves the preset as it was. */
export function afterPick(applied: Choice, pick: Pick): Choice {
  return applied.kind === "project" && pick.kind === "project" ? NO_PRESET : applied;
}

/** A trigger's face: the applied preset's name when it is of the trigger's kind, else
 * `none` dim. */
export function presetFace(applied: Choice, kind: Kind): { name: string; dim: boolean } {
  return applied.kind === kind ? { name: applied.name, dim: false } : { name: NONE, dim: true };
}

/**
 * What a row says the preset sets: its harness, model and effort as its values give
 * them, then each value of it that can do harm, marked. `fields` are the catalog's rows of
 * the preset's harness, which say which values can do harm.
 */
export function presetSets(preset: Preset, fields: readonly PanelField[]): Word[] {
  const named: Word[] = NAMED_ROWS.map((name) => (name === "harness" ? preset.harness : null) ?? presetValue(preset, name))
    .filter((text): text is string => text !== null).map((text) => ({ text, danger: false }));
  const fieldOf = new Map(fields.map((field) => [field.name, field]));
  const danger: Word[] = preset.values.filter((row) => {
    const field = fieldOf.get(row.name);
    return field !== undefined && isDanger(field, row.value);
  }).map((row) => ({ text: row.value as string, danger: true }));
  return [...named, ...danger];
}

/** Where a row says a preset puts the launch: `in <project>`, `in <folder>` or `in a
 * throwaway folder`; "" for none. */
export function placeWords(place: Pick | null, home: string): string {
  if (place === null || place.kind === "choose") return "";
  if (place.kind === "scratch") return `in ${SCRATCH_SAYS}`;
  if (place.kind === "project") return `in ${place.key}`;
  return `in ${tilde(place.path, home)}`;
}

/** The comms name a seat launches under, as its `identity` sets it; null when it sets none. */
export function seatIdentity(seat: Preset): string | null {
  return presetValue(seat, "identity");
}

/** A comms name without its scope: `planner@atlas` is `planner`. */
function bareName(identity: string): string {
  return identity.split("@", 1)[0];
}

/**
 * The seat whose comms name is `name`, which a name address of Home's box opens in place of
 * the bare name: the seat whose `identity` is `name` itself, else, for a name with no
 * scope, the one seat whose identity has that name in any scope. Null when no seat, or
 * more than one, has it.
 */
export function seatOfName(presets: readonly Preset[], name: string): Preset | null {
  const seats = presets.filter((preset) => preset.kind === "seat");
  const exact = seats.find((seat) => seatIdentity(seat) === name);
  if (exact !== undefined) return exact;
  if (name.includes("@")) return null;
  const named = seats.filter((seat) => {
    const identity = seatIdentity(seat);
    return identity !== null && bareName(identity) === name;
  });
  return named.length === 1 ? named[0] : null;
}

/** The launches running now that hold a seat's name, newest first: those whose `identity`,
 * without its scope, is the seat's, and those made from the seat. `running` is newest
 * first, as `/api/running` sends it. */
export function seatHolders(seat: Preset, running: readonly RunningEntry[]): RunningEntry[] {
  const identity = seatIdentity(seat);
  const name = identity === null ? "" : bareName(identity);
  return running.filter((entry) => entry.seat === seat.name
    || (name !== "" && entry.identity !== null && bareName(entry.identity) === name));
}

/** The problems `presets.check` finds in one preset at level `error`. */
export function presetErrors(preset: Preset, problems: readonly PresetProblem[]): PresetProblem[] {
  const where = `${preset.kind}.${preset.name}`;
  return problems.filter((problem) => problem.where === where && problem.level === "error");
}

/** The problems of the presets file itself, which no preset holds: the palettes' foot. */
export function fileProblems(problems: readonly PresetProblem[]): PresetProblem[] {
  return problems.filter((problem) => problem.where === "file");
}

/** One preset in a palette. */
export interface PaletteRow {
  choice: Choice;
  name: string;
  /** Where it puts the launch, `in kestrel`; "" for none. */
  place: string;
  sets: Word[];
  /** The applied preset, which carries the tick. */
  current: boolean;
  /** `presets.check` finds a problem at level `error` in it. */
  broken: boolean;
  /** A seat's newest launch running now that holds its name; null for none, and for a
   * project preset. */
  holder: RunningEntry | null;
}

/** The key a project preset sorts by: the project it names, case folded; null for one that
 * names none, which sorts after. */
function projectKey(preset: Preset, projects: boolean): string | null {
  const place = presetPlace(preset, projects);
  return place?.kind === "project" ? place.key : null;
}

/** The presets of one kind in a palette's order: project presets by project, then by
 * name, case folded, those that name no project after, by name; seats by name. */
export function paletteOrder(presets: readonly Preset[], kind: Kind, projects: boolean): Preset[] {
  const mine = presets.filter((preset) => preset.kind === kind);
  if (kind === "seat") return mine.sort((a, b) => folded(a.name, b.name));
  const keyed = mine.map((preset) => ({ preset, key: projectKey(preset, projects) }));
  return keyed.sort((a, b) => {
    if (a.key !== null && b.key === null) return -1;
    if (a.key === null && b.key !== null) return 1;
    const by = a.key !== null && b.key !== null ? folded(a.key, b.key) : 0;
    return by !== 0 ? by : folded(a.preset.name, b.preset.name);
  }).map((item) => item.preset);
}

/** The facts a palette's rows are worked out from. `fieldsOf` gives the catalog's rows of
 * a harness, null for the harness the form is drawn for now. */
export interface PaletteFacts {
  presets: readonly Preset[];
  problems: readonly PresetProblem[];
  running: readonly RunningEntry[];
  applied: Choice;
  projects: boolean;
  home: string;
  fieldsOf: (harness: string | null) => readonly PanelField[];
}

/** Every preset of `kind` as its palette draws it, in the palette's order. */
export function paletteRows(kind: Kind, facts: PaletteFacts): PaletteRow[] {
  return paletteOrder(facts.presets, kind, facts.projects).map((preset) => {
    const choice = choiceFor(preset);
    return {
      choice, name: preset.name, place: placeWords(presetPlace(preset, facts.projects), facts.home),
      sets: presetSets(preset, facts.fieldsOf(preset.harness)), current: sameChoice(choice, facts.applied),
      broken: presetErrors(preset, facts.problems).length > 0,
      holder: kind === "seat" ? seatHolders(preset, facts.running)[0] ?? null : null,
    };
  });
}

/** Whether a row matches what is typed in its palette's find field: its name, its place or
 * what it sets holds it, case folded. Nothing typed matches every row. */
export function matches(row: PaletteRow, query: string): boolean {
  const typed = query.trim().toLowerCase();
  if (typed === "") return true;
  return [row.name, row.place, ...row.sets.map((word) => word.text)].some((text) => text.toLowerCase().includes(typed));
}

/** The rows find leaves, in the order they came. */
export function found(rows: readonly PaletteRow[], query: string): PaletteRow[] {
  return rows.filter((row) => matches(row, query));
}

/** The count beside the find field: `4 presets`, `21 seats · 5 running`, and `2 of 4`
 * while something is typed. */
export function paletteCount(kind: Kind, rows: readonly PaletteRow[], shown: number, query: string): string {
  if (query.trim() !== "") return `${shown} of ${rows.length}`;
  if (kind === "project") return `${rows.length} ${rows.length === 1 ? "preset" : "presets"}`;
  const running = rows.filter((row) => row.holder !== null).length;
  const seats = `${rows.length} ${rows.length === 1 ? "seat" : "seats"}`;
  return running === 0 ? seats : `${seats} · ${running} ${RUNNING}`;
}

/** The act on a row: `Open` for a seat a launch running now holds, else `Launch`. */
export function rowAct(row: PaletteRow): typeof LAUNCH | typeof OPEN {
  return row.holder === null ? LAUNCH : OPEN;
}

/** The row the keys move to from `at` by `step` among `count` rows, held at the ends; -1
 * with no rows. */
export function moved(at: number, step: number, count: number): number {
  if (count === 0) return -1;
  return Math.min(count - 1, Math.max(0, at + step));
}

/** Where a running launch runs, as the seat line says it: `running in slot 3`,
 * `running in your terminal`, `running headless`. */
export function runningWords(entry: RunningEntry): string {
  const where = entry.where.target;
  if (where === "terminal") return `${RUNNING} in your terminal`;
  if (where === "headless") return `${RUNNING} headless`;
  return `${RUNNING} in ${runsWhere(entry.where)}`;
}

/** The line under the box while a seat is applied. */
export interface SeatLine {
  name: string;
  /** `running in slot 3`, or `not running`. */
  state: string;
  /** What else the line says of the seat; "" for nothing. */
  tail: string;
  /** The newest launch running now that holds the seat's name; null for none. */
  holder: RunningEntry | null;
}

/** The word in front of the seat line under the box. */
export const SEAT = "Seat";

/** What the seat line says of a seat that runs, and of one that does not. */
export const NOT_RUNNING = "not running";
export const STANDING = "starts from its standing instructions";

/** The line under the box for the applied seat `seat`: its name, whether a launch running
 * now holds its name and where it runs, and that it starts from its standing instructions
 * when it sets some. */
export function seatLine(seat: Preset, running: readonly RunningEntry[]): SeatLine {
  const holder = seatHolders(seat, running)[0] ?? null;
  const standing = seat.values.some((row) => row.name === "instructions" || row.name === "instructions_file");
  return { name: seat.name, state: holder === null ? NOT_RUNNING : runningWords(holder), tail: standing ? STANDING : "",
           holder };
}

/** The line under the box for the applied preset's permission rows off the user's usual
 * values: the lead, each row's label with whether its value can do harm, and the close. */
export interface PresetOff {
  lead: string;
  labels: Word[];
  tail: string;
}

/**
 * The line under the box for the rows `rows` names as the preset's (`offRows` with the
 * form read with no preset as its base), from the moment the preset is applied: `Preset
 * planner sets Permission mode, Allowed tools off your defaults`, each label marked when
 * the row's value now can do harm, those first, then the rest in the fields' order. Null
 * with no preset applied or none of its rows off.
 */
export function presetOff(applied: Choice, fields: readonly PanelField[], options: Readonly<Record<string, FormValue>>,
                          rows: readonly OffRow[]): PresetOff | null {
  if (applied.kind === "") return null;
  const fieldOf = new Map(fields.map((field) => [field.name, field]));
  const labels = rows.filter((row) => row.source === "preset").map((row) => {
    const field = fieldOf.get(row.name);
    return { text: field === undefined ? row.label : rowLabel(field),
             danger: field !== undefined && isDanger(field, valueNow(field, options)) };
  });
  if (labels.length === 0) return null;
  return { lead: `${PRESET} ${applied.name} sets`, labels: [...labels.filter((word) => word.danger),
           ...labels.filter((word) => !word.danger)], tail: "off your defaults" };
}

/** The query `/api/last` and `/api/recents` take for what the line above the box names: the
 * seat while one is applied, else the project, else the folder; null while no place is
 * picked, and for a scratch folder, which no launch is filled from or run again in. A seat
 * goes with the project picked, if any, which the default comms identity reads; the seat
 * still keys the launches. */
export function lastQuery(applied: Choice, pick: Pick | null): string | null {
  if (applied.kind === "seat") {
    return new URLSearchParams({ seat: applied.name, ...(pick?.kind === "project" ? { project: pick.key } : {}) })
      .toString();
  }
  if (pick === null || pick.kind === "choose" || pick.kind === "scratch") return null;
  return new URLSearchParams(pick.kind === "project" ? { project: pick.key } : { cwd: pick.path }).toString();
}

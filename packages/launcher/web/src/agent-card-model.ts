// What the card on top of Home's Options panel says of the agent the box has on, worked out
// with no DOM so the Node tests can drive it; agent-card.ts draws it, prompt.ts holds its
// state. The card says no less and no more than the launch does: its rows are read from the
// rows the launch takes in the place the button points to, and the Permissions and Tools rows
// from the chips' own words (perm-words-model.ts).
//
// The card names the agent and whether it runs, in the words of the seat line under the box;
// then a row each for Model (with the effort), Permissions, Tools and Skills, each drawn only
// where the harness has such a row; a project preset's names in order, while its launch takes
// the next one; the permission rows the preset sets off the user's usual; the children a launch
// with it starts; and a preset's own problems, in the presets file's words. While the launch
// form is refused, the four rows are not drawn: what the form holds then is the harness's
// shipped values, not the preset's.
//
// Every string here goes into the page as text.

import type { FormValue } from "/m/ui/client.js";

import { panelFields, runsIn, valueNow } from "./options-model.ts";
import type { Mode, PanelField } from "./options-model.ts";
import type { ChildSummary, Choice, Preset, PresetProblem } from "./panel.ts";
import { limitTakesPermissions, LIMIT, MAIN_ROWS, PERMISSIONS, permWords, TOOLS, toolsWords } from "./perm-words-model.ts";
import { HELD_OUTSIDE, NOT_RUNNING, RUNNING, nameHolders, runningWords, seatLine } from "./preset-model.ts";
import type { HeldPlaces, PresetOff } from "./preset-model.ts";
import type { AgentNameEntry, AgentNames } from "./prompt-model.ts";
import type { Place, RunningEntry } from "./running-model.ts";

/** The card's row names, in the order they are drawn. */
export const MODEL = "Model";
export const SKILLS = "Skills";
export const ALL_SKILLS = "All skills";

/** The acts on the card. */
export const EDIT = "Edit";
export const USE_NO_PRESET = "Use no preset";
export const COPY = "Copy";

/** The heads of the card's lines. */
export const HELPERS = "Helpers";
export const NEEDS_FIX_HEAD = "Needs a fix";

/** The rows the card reads for its Model and Skills rows. */
export const MODEL_ROW = "model";
export const SKILLS_ROW = "skills";
/** The harnesses whose launches take a list of skills, as the row's own doc says: the form
 * offers the launcher's row to every harness, the others pass it over. */
export const SKILLS_HARNESSES: readonly string[] = ["claude", "codex"];

/** One of the card's four rows: what it says, whether a value in force can do harm, and the
 * group and subgroup of Options a press on it opens; "" for the Model row, which the harness
 * and model chip sets. */
export interface CardRow {
  key: "model" | "permissions" | "tools" | "skills";
  label: string;
  text: string;
  danger: boolean;
  group: string;
  sub: string;
}

/** A helper a launch with the preset starts, and what can be done to it: `Edit` on the user's
 * own, `Copy` and `Edit` on a shipped one, nothing on one whose origin is in conflict or that
 * `/api/presets` does not list. */
export interface CardHelper {
  name: string;
  summary: ChildSummary | null;
  acts: ("copy" | "edit")[];
}

/** Whether the agent runs, as the seat line under the box says it. */
export interface CardState {
  /** `running in slot 3`, `running`, or `not running`. */
  state: string;
  /** What else it says: `held by a session this launcher did not start`, `starts from its
   * standing instructions`, or "". */
  tail: string;
  /** The newest launch running now that holds the name, for `Open`; null for none. */
  holder: RunningEntry | null;
  /** Where the session the launcher did not start is, for `Open`; null where none is known. */
  outsidePlace: Place | null;
}

/** What the card says. */
export interface AgentCard {
  name: string;
  /** The preset the agent is applied by; null for an agent with no preset of its own, whose
   * card has no Edit and no Use no preset. */
  preset: Choice | null;
  state: CardState;
  /** The four rows, those the harness has; none while the form is refused. */
  rows: CardRow[];
  /** A project preset's names in order, while the launch takes the next one; null else. */
  names: AgentNameEntry[] | null;
  /** The permission rows the preset sets off the user's usual; null with none. */
  off: PresetOff | null;
  helpers: CardHelper[];
  /** The preset's own problems, the problem then the hint. */
  errors: PresetProblem[];
  /** The launch form is refused for the preset. */
  refused: boolean;
}

/** What the card is read from. */
export interface CardFacts {
  /** The agent's name, as the place button says it. */
  name: string;
  /** The preset applied, its kind and name; null for none. */
  choice: Choice | null;
  /** The applied preset as `/api/presets` lists it; null for none, or one it does not list. */
  preset: Preset | null;
  harness: string;
  /** The form's fields, as the panel draws them. */
  fields: readonly PanelField[];
  /** Each row's value now, as the panel shows it (the fixed ones included). */
  values: Readonly<Record<string, FormValue>>;
  /** The command mode of the place the button launches in. */
  mode: Mode;
  /** The rows that place fixes. */
  fixed?: ReadonlySet<string>;
  /** The launch form is refused. */
  refused: boolean;
  running: readonly RunningEntry[];
  names: AgentNames | null;
  held: HeldPlaces;
  /** The project preset's names in order, as the Names line under the box has them. */
  nameLine: AgentNameEntry[] | null;
  off: PresetOff | null;
  /** The children a launch with the preset starts. */
  children: readonly string[];
  /** Every child preset `/api/presets` lists. */
  childPresets: readonly ChildSummary[];
  problems: readonly PresetProblem[];
}

/** The agent's state: a seat's as the seat line says it; any other name's from the launches
 * running now that hold it or the live session the roster names. */
export function cardState(name: string, seat: Preset | null, running: readonly RunningEntry[],
                          names: AgentNames | null, held: HeldPlaces): CardState {
  if (seat !== null) {
    const line = seatLine(seat, running, names, held);
    return { state: line.state, tail: line.tail, holder: line.holder, outsidePlace: line.outsidePlace };
  }
  const holder = nameHolders(name, running)[0] ?? null;
  if (holder !== null) return { state: runningWords(holder), tail: "", holder, outsidePlace: null };
  const outsidePlace = held.get(name) ?? null;
  return { state: outsidePlace === null ? NOT_RUNNING : RUNNING, tail: outsidePlace === null ? "" : HELD_OUTSIDE,
           holder, outsidePlace };
}

/** `opus · high`: the model the launch takes, then its effort where one is set; `default`
 * for a model left to the harness. */
function modelText(model: PanelField | undefined, effort: PanelField | undefined,
                   values: Readonly<Record<string, FormValue>>): string {
  const word = (field: PanelField | undefined) => {
    if (field === undefined) return "";
    const value = valueNow(field, values);
    return typeof value === "string" ? value : "";
  };
  const said = [word(model) || "default", word(effort)].filter((part) => part !== "");
  return said.join(" · ");
}

/** The Skills row's words: the names kept, in order, or `All skills` for an empty row, which
 * keeps every skill. */
export function skillsText(value: FormValue): string {
  const names = Array.isArray(value) ? value.filter((name) => name !== "")
    : typeof value === "string" && value !== "" ? value.split(",").map((name) => name.trim()).filter(Boolean) : [];
  return names.length === 0 ? ALL_SKILLS : names.join(", ");
}

/** The card's four rows, those the harness has in the place the button launches in: Model
 * where the form has a model row, Permissions and Tools where their chips are drawn, with the
 * chips' words, and Skills where the launch takes a list of skills. */
export function cardRows(harness: string, fields: readonly PanelField[], values: Readonly<Record<string, FormValue>>,
                         mode: Mode, fixed: ReadonlySet<string> = new Set()): CardRow[] {
  const shown = panelFields(fields, mode);
  const of = (name: string) => shown.find((field) => field.name === name);
  const rows: CardRow[] = [];
  // The model and the effort are the chip's, not the panel's: a press on the row opens the
  // chip's menu, so it names no group.
  const effective = (name: string) => fields.find((field) =>
    field.name === name && field.needs_absent !== true && runsIn(field, mode));
  const model = effective(MODEL_ROW);
  if (model !== undefined) {
    const effort = effective(harness === "pi" ? "thinking" : "effort");
    rows.push({ key: "model", label: MODEL, text: modelText(model, effort, values), danger: false, group: "", sub: "" });
  }
  const tools = toolsWords(harness, fields, values, mode);
  const perm = limitTakesPermissions(harness, tools) ? null : permWords(harness, fields, values, mode, fixed);
  if (perm !== null) {
    const main = (MAIN_ROWS[harness] ?? []).map((row) => of(row.name)).find((field) => field !== undefined);
    rows.push({ key: "permissions", label: PERMISSIONS, text: perm.text, danger: perm.danger,
                group: main?.group ?? "access", sub: main?.sub ?? "" });
  }
  if (tools !== null) {
    const limit = of(LIMIT);
    rows.push({ key: "tools", label: TOOLS, text: tools.text, danger: false,
                group: limit?.group ?? "access", sub: limit?.sub ?? "" });
  }
  const skills = SKILLS_HARNESSES.includes(harness) ? of(SKILLS_ROW) : undefined;
  if (skills !== undefined) {
    rows.push({ key: "skills", label: SKILLS, text: skillsText(valueNow(skills, values)), danger: false,
                group: skills.group ?? "", sub: skills.sub ?? "" });
  }
  return rows;
}

/** The helpers a launch with the preset starts, each with what the Child presets list offers
 * for it. */
export function cardHelpers(children: readonly string[], childPresets: readonly ChildSummary[]): CardHelper[] {
  return children.map((name) => {
    const summary = childPresets.find((item) => item.name === name) ?? null;
    const acts: CardHelper["acts"] = summary === null || summary.origin.startsWith("conflict") ? []
      : summary.user ? ["edit"] : ["copy", "edit"];
    return { name, summary, acts };
  });
}

/** The preset's own problems at level `error`, in the file's words; none for no preset. */
function errorsOf(choice: Choice | null, problems: readonly PresetProblem[]): PresetProblem[] {
  if (choice === null || choice.kind === "") return [];
  const where = `${choice.kind}.${choice.name}`;
  return problems.filter((problem) => problem.where === where && problem.level === "error");
}

/** The card for the agent the box has on; null while none is. */
export function agentCard(facts: CardFacts): AgentCard | null {
  if (facts.name === "") return null;
  const choice = facts.choice !== null && facts.choice.kind !== "" ? facts.choice : null;
  const seat = choice?.kind === "seat" ? facts.preset : null;
  const rows = facts.refused ? [] : cardRows(facts.harness, facts.fields, facts.values, facts.mode, facts.fixed);
  return {
    name: facts.name,
    preset: choice,
    state: cardState(facts.name, seat, facts.running, facts.names, facts.held),
    rows,
    names: choice?.kind === "project" ? facts.nameLine : null,
    off: choice === null ? null : facts.off,
    helpers: choice === null ? [] : cardHelpers(facts.children, facts.childPresets),
    errors: errorsOf(choice, facts.problems),
    refused: facts.refused,
  };
}

/** The card's name for a screen reader: `Agent planner`. */
export function cardLabel(name: string): string {
  return `Agent ${name}`;
}

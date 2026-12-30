// What projects' page and components show for each state of their data, worked out with
// no DOM so the Node tests can read it. Every string here goes into the page as text.

import { saidOf } from "./feed.ts";
import { homeForm, kindName } from "./words.ts";
import type { Added, Failure, Kind, Kinds, One, Project, Projects, Question } from "./feed.ts";

/** A component's data as its `Feed` holds it. */
export interface FeedState<V> {
  loading: boolean;
  gone: boolean;
  failure: Failure | null;
  value: V | null;
}

/** The kind a project has when the add form names none, as the verb takes it. */
export const DEFAULT_KIND = "project";

/** What a request's failure shows: the answer's own line when it gave one. */
export function failureLine(failure: Failure): string {
  return failure.said ?? failure.why;
}

// -- the picker -----------------------------------------------------------------------------

/** One project the picker offers: its key, and its root, which is only shown. */
export interface Choice {
  key: string;
  root: string;
}

/** The picker as it is drawn. */
export interface PickerView {
  /** `loading`, `up` (projects to choose from), `empty`, `failed` (the read failed, the
   * last list read is kept), or `gone` (a 404: projects went away; nothing is drawn). */
  state: "loading" | "up" | "empty" | "failed" | "gone";
  choices: Choice[];
  /** With `empty` or `failed`, the line to show. */
  line: string | null;
}

/** The line for a list with no project, of `kind` when the picker is filtered. */
export function emptyLine(kind: string | null): string {
  return kind ? `No project has the kind ${kind}.` : "No project is listed yet.";
}

/** The picker for `kind` (null for every kind). */
export function pickerView(data: FeedState<Projects>, kind: string | null): PickerView {
  const choices = (data.value?.projects ?? []).map(({ key, root }) => ({ key, root }));
  if (data.gone) return { state: "gone", choices: [], line: null };
  if (data.failure !== null) return { state: "failed", choices, line: failureLine(data.failure) };
  if (data.loading || data.value === null) return { state: "loading", choices: [], line: null };
  if (choices.length === 0) return { state: "empty", choices, line: emptyLine(kind) };
  return { state: "up", choices, line: null };
}

/** The picker's query: `api/projects`, with the kind when it is filtered. */
export function pickerPath(kind: string | null): string {
  return kind ? `api/projects?kind=${encodeURIComponent(kind)}` : "api/projects";
}

/** The detail of the event the picker sends its host for a choice: the key, and nothing
 * else. A host that needs the root reads it on its own server. */
export function pickedDetail(key: string): { key: string } {
  return { key };
}

// -- the card -------------------------------------------------------------------------------

/** One line of the card: its label and its value as text. */
export interface Field {
  name: string;
  label: string;
  value: string;
}

/** The card as it is drawn. */
export interface CardView {
  /** `loading`, `up`, `refused` (the page server refused the read: no such key, or a
   * store it can't read; `line` says which), `failed` (the request failed; the last
   * project read is kept), or `gone` (projects went away; nothing is drawn). */
  state: "loading" | "up" | "refused" | "failed" | "gone";
  /** The project's key as stored, else the key the card was given. */
  key: string;
  fields: Field[];
  line: string | null;
}

/** The fields the card shows for `project`. */
export function cardFields(project: Project): Field[] {
  return [
    { name: "kind", label: "Kind", value: project.kind },
    { name: "root", label: "Root", value: project.root },
    { name: "lead", label: "Lead", value: project.lead ?? "none" },
    { name: "agents", label: "Associated agents",
      value: project.associated.length ? project.associated.join(", ") : "none" },
  ];
}

/** The card for `key`. */
export function cardView(data: FeedState<One>, key: string): CardView {
  const project = data.value?.project ?? null;
  const base = { key: project?.key ?? key, fields: project ? cardFields(project) : [], line: null };
  if (data.gone) return { ...base, state: "gone", fields: [] };
  if (data.failure !== null) {
    const line = failureLine(data.failure);
    // A refusal is the server's word on this key now: what was read before no longer holds.
    if (data.failure.status === 422) return { key, state: "refused", fields: [], line };
    return { ...base, state: "failed", line };
  }
  if (data.loading || project === null) return { ...base, state: "loading" };
  return { ...base, state: "up" };
}

/** The card's query. */
export function cardPath(key: string): string {
  return `api/project?key=${encodeURIComponent(key)}`;
}

// -- the add form ---------------------------------------------------------------------------

/** What the add form holds, as typed. `create` picks "A new folder", which goes in
 * `parent` under `name`, over "One I already have", the path in `folder`; `made` is a
 * path of one that exists marked to be made, which counts only while `folder` holds it.
 * `otherName` is the different name in Moxi, empty while the folder's name counts.
 * `leadTyped` becomes true once someone types in the lead box. */
export interface AddForm {
  create: boolean;
  parent: string;
  name: string;
  folder: string;
  made: string;
  otherName: string;
  lead: string;
  leadTyped: boolean;
  kind: string;
  notesRoot: string;
}

/** `form` as it counts for its kind's offer: "A new folder" only while the kind's folder
 * may be made, and as picked while the kinds are unknown. */
export function shownForm(form: AddForm, kinds: Kinds | null): AddForm {
  return kinds !== null && form.create && !createShown(kinds, form.kind) ? { ...form, create: false } : form;
}

/** Whether the add of `form` makes its folder: a new folder, or one marked by Make it, for a
 * kind whose folder may be made. */
export function createOf(form: AddForm, kinds: Kinds | null): boolean {
  if (!createShown(kinds, form.kind)) return false;
  return form.create || (form.made !== "" && form.made === form.folder);
}

/** What the form says of a folder typed under "One I already have" that `/api/folder` read
 * as missing, and whether Make it is offered: none for a kind whose folder Moxi may not
 * make. Null for any other answer, a folder that didn't answer in time among them. */
export function missingLine(form: AddForm, answer: FolderSaid | null, kinds: Kinds | null):
    { line: string; make: boolean; held: boolean } | null {
  if (form.create || answer === null || answer.path === null || answer.exists !== false) return null;
  const mint = kindOf(kinds, form.kind)?.mint;
  if (!createShown(kinds, form.kind)) {
    return { line: "That folder doesn't exist. Make it yourself, then add it.", make: false, held: true };
  }
  if (createOf(form, kinds)) {
    return { line: mint === "git" ? "It will be made, with a Git repo in it." : "It will be made.", make: false,
             held: false };
  }
  return { line: "That folder doesn't exist. Make it?", make: true, held: true };
}

/** Whether `path` ends in a separator of either system. */
function endsInSeparator(path: string): boolean {
  return /[\\/]$/.test(path);
}

/** The folder `form` adds: for a new one, `name` in `parent`, joined by `separator`, none
 * added after a parent that ends in one (`D:\`, `/`), and empty while either is; else
 * the path typed. */
export function rootOf(form: AddForm, separator: string): string {
  if (!form.create) return form.folder;
  const parent = form.parent.trim();
  const name = form.name.trim();
  if (parent === "" || name === "") return "";
  return endsInSeparator(parent) ? `${parent}${name}` : `${parent}${separator}${name}`;
}

/** The last part of `path`, with any separator at its end left off. */
export function lastPart(path: string): string {
  const trimmed = path.trim().replace(/[\\/]+$/, "");
  return trimmed.slice(Math.max(trimmed.lastIndexOf("/"), trimmed.lastIndexOf("\\")) + 1);
}

/** The project's name `form` adds: the different name when one is typed, else the new
 * folder's name, else the last part of the folder typed. */
export function keyOf(form: AddForm): string {
  const other = form.otherName.trim();
  if (other !== "") return other;
  return form.create ? form.name.trim() : lastPart(form.folder);
}

/** `form` with its lead as the rule has it: until someone types in the lead box, the
 * project's name and `-lead`, or empty while there is no name; once typed, as typed,
 * cleared included. The name is the one `form` adds as it counts for `kinds`. */
export function withLead(form: AddForm, kinds: Kinds | null): AddForm {
  if (form.leadTyped) return form;
  const key = keyOf(shownForm(form, kinds));
  return { ...form, lead: key === "" ? "" : `${key}-lead` };
}

/** `form` after the new folder's name was typed as `name`, its lead already following. */
export function nameTyped(form: AddForm, name: string, kinds: Kinds | null): AddForm {
  return withLead({ ...form, name }, kinds);
}

/** `form` after the different name in Moxi was typed as `otherName`, its lead following. */
export function otherNameTyped(form: AddForm, otherName: string, kinds: Kinds | null): AddForm {
  return withLead({ ...form, otherName }, kinds);
}

/** `form` after the path of one that exists became `folder`, by typing, Browse or Use that
 * folder: the mark of Make it comes off, and the lead follows the folder's name. */
export function folderFilled(form: AddForm, folder: string, kinds: Kinds | null): AddForm {
  return withLead({ ...form, folder, made: "" }, kinds);
}

/** `form` after someone typed `lead` in the lead box: kept, whatever the name becomes. */
export function leadTyped(form: AddForm, lead: string): AddForm {
  return { ...form, lead, leadTyped: true };
}

/** The line under the lead box. */
export const LEAD_SAYS = "The agent in charge of it. Clear this for a project with no lead.";

/** The line for a name Moxi can't use. */
export const NAME_RULE = "Use letters, digits, '.', '_' and '-', and start with a letter or digit.";

/** Whether `name` breaks the part of the name rule the page can tell: its letters, its
 * first one, and a `.` at its end. The page server's `key` tells the rest. */
export function nameRefused(name: string): boolean {
  return name !== "" && (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(name) || name.endsWith("."));
}

/** The line under a name a project already has. */
const NAME_TAKEN = "That name is taken.";

/** What `/api/folder` said of the folder an add makes or takes, as the form reads it. */
export interface FolderSaid {
  path: string | null;
  exists: boolean | null;
  is_empty: boolean | null;
  key: string | null;
  taken: boolean | null;
}

/** Whether `name` is a project's already: by `/api/folder`'s `taken`, for the name its
 * `key` gave, else by `projects`, the keys the form read; both ignoring case. */
export function nameIsTaken(name: string, answer: FolderSaid | null, projects: readonly string[]): boolean {
  const wanted = name.trim().toLowerCase();
  if (wanted === "") return false;
  if (answer !== null && answer.key !== null && answer.key.toLowerCase() === wanted && answer.taken !== null) {
    return answer.taken;
  }
  return projects.some((key) => key.toLowerCase() === wanted);
}

/** Whether `path` is a whole one: from the root, a drive or a share, or from `~`. */
export function wholePath(path: string): boolean {
  return /^(\/|~([\\/]|$)|[A-Za-z]:[\\/]|\\\\)/.test(path.trim());
}

/** Whether "Make this my default" shows: while the parent box holds a whole path that
 * isn't the saved one, in either form; so also while nothing is saved. */
export function defaultShown(form: AddForm, saved: string | null, home: string | null): boolean {
  const parent = form.parent.trim();
  if (!form.create || !wholePath(parent)) return false;
  if (saved === null) return true;
  return parent !== saved && parent !== homeForm(saved, home);
}

/** What "Make this my default" says once the setting is saved. */
export const DEFAULT_SAVED = "Saved. New projects start in this folder.";
/** The line under an empty parent box. */
export const PICK_PARENT = "Pick the folder your projects live in.";
/** The line under a parent that isn't there. */
export const PARENT_MISSING = "That folder doesn't exist yet. It will be made too.";
/** The first line under the new folder's name. */
export const NAME_SAYS = "The folder's name, and what Moxi calls the project.";
/** The line under a different name in Moxi. */
export const OTHER_NAME_SAYS = "Only if it shouldn't have its folder's name.";

/** The line under the parent box, for what `/api/folder` said of it (null while unread). */
export function parentLine(form: AddForm, answer: FolderSaid | null): string | null {
  if (form.parent.trim() === "") return PICK_PARENT;
  return answer !== null && answer.exists === false ? PARENT_MISSING : null;
}

/** The second line under the new folder's name: what the add makes, for the kind's mint;
 * null while there is no folder yet or the kind makes none. */
export function makesLine(form: AddForm, kinds: Kinds | null, separator: string): string | null {
  const root = rootOf(form, separator);
  const mint = kindOf(kinds, form.kind)?.mint;
  if (!form.create || root === "") return null;
  if (mint === "git") return `Makes ${root}, with a Git repo in it.`;
  if (mint === "dir") return `Makes ${root}.`;
  return null;
}

/** The line for `root`, the new folder, while it is there already with something in it;
 * else null. */
export function filledLine(form: AddForm, answer: FolderSaid | null, root: string): string | null {
  if (!form.create || answer === null || answer.exists !== true || answer.is_empty !== false) return null;
  return `${root} is there already, with files in it.`;
}

/** The line under the new folder's name about the name itself: one Moxi can't use, or
 * one that is taken; null when neither, or while a different name stands in for it. */
export function newNameLine(form: AddForm, answer: FolderSaid | null, projects: readonly string[]): string | null {
  const name = form.name.trim();
  if (!form.create || name === "") return null;
  if (nameRefused(name) || (answer !== null && answer.path !== null && answer.key === null)) return NAME_RULE;
  if (form.otherName.trim() !== "") return null;
  return nameIsTaken(name, answer, projects) ? NAME_TAKEN : null;
}

/** The line under the folder of one that exists: the name Moxi will call it, or that the
 * name is taken; null while nothing is typed, or the folder's name can't be used. */
export function folderNameLine(form: AddForm, answer: FolderSaid | null, projects: readonly string[]): string | null {
  if (form.create || form.folder.trim() === "" || form.otherName.trim() !== "") return null;
  const name = lastPart(form.folder);
  if (folderNameRefused(form, answer)) return null;
  if (nameIsTaken(name, answer, projects)) return NAME_TAKEN;
  return `Moxi will call it ${name}.`;
}

/** Whether the name of the folder that exists can't be a project's name. */
export function folderNameRefused(form: AddForm, answer: FolderSaid | null): boolean {
  if (form.create || form.folder.trim() === "") return false;
  return nameRefused(lastPart(form.folder)) || (answer !== null && answer.path !== null && answer.key === null);
}

/** The line under the different name in Moxi: that the folder's name can't be used, or
 * that the name typed is taken or can't be used; else null. */
export function otherNameLine(form: AddForm, answer: FolderSaid | null, projects: readonly string[]): string | null {
  const other = form.otherName.trim();
  if (other === "") {
    return folderNameRefused(form, answer) ? `Moxi can't use ${lastPart(form.folder)} as a name. Type one here.` : null;
  }
  if (nameRefused(other)) return NAME_RULE;
  return nameIsTaken(other, null, projects) ? NAME_TAKEN : null;
}

/** Hint under the folder field for kinds whose contributing module may supply a default
 * root; null for built-in kinds (`projects`) and while kinds are unknown. */
export function folderHint(kinds: Kinds | null, name: string): string | null {
  const kind = kindOf(kinds, name);
  if (kind === null || kind.module === "projects") return null;
  return "Leave it empty when the kind's module gives one.";
}

/** The kind the form starts with: `wanted` when it is one of the kinds, else the default
 * kind when listed, else the first. Null while no kind is known. */
export function startKind(kinds: Kinds | null, wanted: string | null): string | null {
  const names = (kinds?.found ?? []).map((kind) => kind.name);
  if (wanted && names.includes(wanted)) return wanted;
  if (names.includes(DEFAULT_KIND)) return DEFAULT_KIND;
  return names[0] ?? null;
}

/** The kind named `name`, if it is listed. */
export function kindOf(kinds: Kinds | null, name: string): Kind | null {
  return kinds?.found.find((kind) => kind.name === name) ?? null;
}

/** Whether the form offers "create" for kind `name`: not for a kind whose mint is
 * `refuse`, and not while the kinds are unknown. */
export function createShown(kinds: Kinds | null, name: string): boolean {
  const kind = kindOf(kinds, name);
  return kind !== null && kind.mint !== "refuse";
}

/** The line under "create": what it makes for kind `name`. */
export function createLine(kinds: Kinds | null, name: string): string | null {
  const mint = kindOf(kinds, name)?.mint;
  if (mint === "git") return "Makes the directory, with any missing parents, and runs git init in it.";
  if (mint === "dir") return "Makes the directory, with any missing parents; no git.";
  return null;
}

/** The kind's line in the kind menu: its name, and the module that adds it when that
 * isn't projects. */
export function kindLabel(kind: Kind): string {
  return kind.module === "projects" ? kind.name : `${kind.name} (${kind.module})`;
}

/** One line for each contribution that won't load or kind that is blocked. Until it is
 * fixed or uninstalled, an add of a blocked kind, or of a kind no module that loads
 * declares, is refused; any other add goes ahead without the module, with a warning. */
export function brokenLines(kinds: Kinds | null): string[] {
  return (kinds?.broken ?? []).map(({ module, reason }) => `${module}: ${reason}`);
}

/** The body of `/api/add` for `form`, its folder joined by `separator`. An empty field is
 * left out, so the verb's default holds (a module may default the root); the notes root
 * goes only while notes is installed, and create only for a new folder, or one marked to
 * be made, of a kind that offers it. Every value is sent as typed but for the names' surrounding spaces. */
export function addBody(form: AddForm, { kinds, notes, separator }:
    { kinds: Kinds | null; notes: boolean; separator: string }): Record<string, string | boolean> {
  const shown = shownForm(form, kinds);
  const body: Record<string, string | boolean> = { key: keyOf(shown) };
  const root = rootOf(shown, separator);
  if (root !== "") body.root = root;
  if (form.kind !== "") body.kind = form.kind;
  if (form.lead.trim() !== "") body.lead = form.lead.trim();
  if (notes && form.notesRoot !== "") body.notes_root = form.notesRoot;
  if (createOf(shown, kinds)) body.create = true;
  return body;
}

/** The line for an act whose answer was lost. */
export const MAY_HAVE_ACTED = "No answer came back, so projects may have acted; the list has been read again.";
/** Its second line for an add with create. */
export const MAY_EXIST = "The directory may exist now. Adding again refuses if the first add finished, "
  + "and makes the project in an empty directory left behind if it did not.";
/** The line for an act the shell never sent. */
export const NOT_SENT = "projects' page server didn't get the request; nothing was done.";

/** What an act's answer came to. */
export type Acted<V> =
  | { outcome: "done"; value: V }
  | { outcome: "refused"; code: number; text: string }
  | { outcome: "unknown"; text: string };

function proxyError(data: unknown): string | null {
  if (typeof data !== "object" || data === null) return null;
  const error = (data as Record<string, unknown>).error;
  return typeof error === "string" ? error : null;
}

/**
 * What a plain act's answer came to: a 200 of the route's shape is done; the module's 4xx
 * is refused with its own line; a 503 and the shell's 502 `start` or `unreachable` are
 * refused, since the act was not run; and anything else (no answer, the shell's 502
 * `upstream` or 504, a 500, a 200 that can't be read) is unknown, since projects may
 * have acted.
 */
export function actedOf<V>(status: number, data: unknown, parse: (data: unknown) => V | null): Acted<V> {
  if (status === 200) {
    const value = parse(data);
    if (value !== null) return { outcome: "done", value };
    return { outcome: "unknown", text: MAY_HAVE_ACTED };
  }
  if (status >= 400 && status < 500) {
    return { outcome: "refused", code: status, text: saidOf(data) ?? `projects' page server refused it (${status})` };
  }
  if (status === 503) {
    if (proxyError(data) === "stopping") return { outcome: "refused", code: status, text: NOT_SENT };
    return { outcome: "refused", code: status, text: "projects' page server was too busy to take it; try again" };
  }
  if (status === 502) {
    const error = proxyError(data);
    if (error === "start" || error === "unreachable") return { outcome: "refused", code: status, text: NOT_SENT };
  }
  return { outcome: "unknown", text: MAY_HAVE_ACTED };
}

/** What the add form says after an act: a tone and its lines, and, for an add that was
 * made past a contribution that won't load, the warning lines shown beside them. */
export interface AddSaid {
  tone: "ok" | "error" | "warn";
  lines: string[];
  warnings?: string[];
}

/** A warning an add's answer carries, as the form shows it. */
export function warningLine(warning: string): string {
  return `Warning: ${warning}`;
}

/** The line for a question an add didn't put. */
export function notAskedLine(line: string): string {
  return `Not asked: ${line}`;
}

/** The add form's lines for `acted`, an add of `form` with create ticked or not. */
export function addSaid(acted: Acted<Added>, created: boolean): AddSaid {
  if (acted.outcome === "done") {
    const { project, notes, warnings, asked } = acted.value;
    const said: AddSaid = { tone: "ok", lines: [`Added ${project.key} at ${project.root}.`, ...notes,
                                                ...asked.map(notAskedLine)] };
    return warnings.length ? { ...said, warnings: warnings.map(warningLine) } : said;
  }
  if (acted.outcome === "refused") return { tone: "error", lines: [acted.text] };
  return { tone: "warn", lines: created ? [acted.text, MAY_EXIST] : [acted.text] };
}

/** `/api/new-folder`: what a new project's folder starts from. */
export interface NewDir {
  parent: string | null;
  home: string | null;
  separator: string;
}

/** `/api/new-folder`'s value, as `/api/projects-dir` gives it too, or null when it isn't one. */
export function parseNewDir(data: unknown): NewDir | null {
  if (typeof data !== "object" || data === null) return null;
  const { parent, home, separator } = data as Record<string, unknown>;
  const maybe = (value: unknown): value is string | null => value === null || typeof value === "string";
  if (!maybe(parent) || !maybe(home) || typeof separator !== "string" || separator === "") return null;
  return { parent, home, separator };
}

/** Whether Home's form draws `question` as a tick box: one answered yes or no, with a
 * suggested answer. */
export function drawnAsTick(question: Question): boolean {
  const choices = [...question.choices].sort();
  return question.suggested !== null && choices.length === 2 && choices[0] === "no" && choices[1] === "yes";
}

/** An empty form, with `kind`, on "A new folder" in `parent`. */
export function emptyForm(kind: string, parent = ""): AddForm {
  return { create: true, parent, name: "", folder: "", made: "", otherName: "", lead: "", leadTyped: false, kind,
           notesRoot: "" };
}

// -- the page -------------------------------------------------------------------------------

/** One choice of a kind menu: the value sent, and the label shown. */
export interface KindChoice {
  value: string;
  label: string;
}

/** A kind a project has that no installed module declares: kept as a label. */
function undeclared(name: string): KindChoice {
  return { value: name, label: `${kindName(name)} (no installed module declares it)` };
}

/** The Projects page's kind menus for a project of kind `current`: each kind listed, in
 * the page's kind words, and the project's own when no module declares it. */
export function kindChoices(kinds: Kinds | null, current: string): KindChoice[] {
  const choices = (kinds?.found ?? []).map((kind) => ({ value: kind.name, label: kindName(kind.name) }));
  if (!choices.some((choice) => choice.value === current)) choices.push(undeclared(current));
  return choices;
}

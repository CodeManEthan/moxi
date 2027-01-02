// <moxi-projects-add kind="...">: the add form, as `moxi projects add` takes it. It opens on
// "A new folder" for a kind whose folder may be made (else only "One I already have" is
// drawn): "Where it goes", the parent folder, filled from `projects_dir` in `~` form and
// changed for this project alone, with "Make this my default" while it holds a whole path
// that isn't the saved one; then "Name", the folder's name and the project's at once. Under
// "One I already have" the path is typed and the project takes its folder's name. "Lead
// agent" comes right under: until someone types in it, it holds the project's name and
// `-lead`, so the lead's questions are read for it as for a typed one; cleared, it stays
// empty. More settings holds the kind (starting at `kind` when it is listed), a different
// name in Moxi and, while notes is installed, the notes folder. `/api/folder` is read for the
// parent and for the folder the add makes or takes: a parent that isn't there will be made
// too; a new folder that is there with files in it holds the add, with `Use that folder`;
// a name Moxi can't use, or one a project has, is said under the box that gave it. A folder
// of one that exists that the read says is missing holds the add: `Make it` marks it to be
// made, with its Git repo, and goes through the same press as Add project, so the
// questions for a made folder show before anything is sent; for a kind whose folder Moxi
// may not make, it says to make it first. A press while the read is out waits for it. While a
// contribution won't load, it says which: an add of a kind that module may declare is
// refused, and any other add goes ahead without it.
//
// More settings also holds the packages list (`PackagesList`): which packages the new
// project's agents are told about, every one ticked at first, leaving out each package that
// puts a question of its own on the form. After an add that was made, the form writes the
// project's list when this page may change it and a box is unticked or rounds' question is
// answered no; a list it can't write leaves the project, and the form says so.
//
// It previews the links' questions for the current fields below More settings, one asked
// yes or no with a suggested answer drawn as a tick box. A press while questions are still
// unseen shows them and owes the first one the focus until that question is drawn, once.
// The wait ends when someone moves the focus, types, closes the form, or the questions
// on screen are for a different ask, so a late draw leaves the focus where it is. The
// next press sends their answers with `/api/add`. The
// form shows the project, notes, warnings and unasked questions, or the refusal with its fix.
// When no answer comes back it can't know whether the add was made, so it says so, and
// that the directory may exist after a create. After every add that was made or may have
// been, it sends `CHANGED` on the document, so every projects component on the page reads
// its route again. On a done add it also sends `ADDED_EVENT`, and once everything the
// press started has ended, `ENDED_EVENT`; when `cancelable` is set, a Cancel button sends
// `CANCEL_EVENT`. With the GitHub box ticked, the repo is asked for after the add
// (`github-model.ts`): meanwhile the form says so, its fields are off, `sending` stays
// true, and Cancel reads Close and still sends `CANCEL_EVENT`.
//
// It reads `/api/kinds`, `/api/new-folder` and `/api/projects` when it connects, and the
// kinds again when its tab is shown again.
//
// `Browse`, beside the parent box (or the path of one that exists), opens a panel inside
// the form (so inside the dialog that holds the form, never a second one) listing the
// folders under the roots the page server allows (`/api/browse`): the roots when there is
// more than one or one can't be listed, the path from the root down, and the folders of
// the folder shown, each opening it, with how many more there are past 200 and any line on
// what can't be read. `Use this folder` puts the folder shown in the box Browse is beside.
// Escape or `Close` shuts the panel alone, and the focus goes back to `Browse`; every part
// of it is reached with the keyboard.

import { css, html, LitElement, nothing } from "lit";
import { live } from "lit/directives/live.js";
import { api, installed, readLater } from "/m/ui/client.js";

import { browseRoute, browseView, parseBrowse } from "./browse-model.ts";
import type { Browse } from "./browse-model.ts";

import { CHANGED, Feed, parseAdded, parseKinds, parseProjects, saidOf } from "./feed.ts";
import {
  askingLine, BOX_SAYS, boxShown, CHECK_MORE, CHECK_SAYS, checkShown, createBody, emptyPick, githubNameRoute, githubSaid,
  NOTHING_UPLOADED, parseCreated, parseGithubAccount, parseGithubName, repoLine, takenLine,
} from "./github-model.ts";
import type { GithubAccount, GithubPick, NameState } from "./github-model.ts";
import type { Kinds, Question } from "./feed.ts";
import { addList, listNotWritten, moreSettingsLine, ownQuestions, parseLeftOut } from "./packages-model.ts";
import { PackagesList, PACKAGES_STYLES } from "./packages.ts";
import { FOLDER_WAIT_MS, folderRoute, parseAtPath, questionId, QuestionPreview, questionsRoute } from "./panel-model.ts";
import type { AtPath } from "./panel-model.ts";
import { BASE } from "./styles.ts";
import {
  actedOf, addBody, kindOf, addSaid, brokenLines, createLine, createOf, createShown, defaultShown, DEFAULT_SAVED, drawnAsTick,
  emptyForm, failureLine, MAY_HAVE_ACTED, filledLine, folderHint, folderNameLine, folderNameRefused, keyOf, kindLabel, makesLine,
  folderFilled, LEAD_SAYS, leadTyped, missingLine, NAME_RULE, NAME_SAYS, nameTyped, newNameLine, OTHER_NAME_SAYS,
  otherNameLine, otherNameTyped, parentLine, parseNewDir, rootOf, shownForm, startKind, withLead,
} from "./views.ts";
import type { AddForm, AddSaid, NewDir } from "./views.ts";
import { homeForm } from "./words.ts";

const TAG = "moxi-projects-add";

/** Sent (bubbling, composed) once an add succeeds: the hand-over alone, which closes
 * nothing. Its `detail.project` is the project added. */
export const ADDED_EVENT = "moxi-projects-added";
/** Sent (bubbling, composed) once per add sent, when all the press started has ended:
 * after a refusal or an answer that never came, right after `ADDED_EVENT` with the GitHub
 * box unticked, else after GitHub's answer. Its `detail`: `hasNotices`, whether there are
 * lines to read, `lines`, those lines, `key`, the project's key (null when none was
 * added), and `github`, whether its GitHub repo was asked for. */
export const ENDED_EVENT = "moxi-projects-add-ended";
/** Sent (bubbling, composed) when the form's Cancel button is pressed. */
export const CANCEL_EVENT = "moxi-projects-add-cancel";

const STYLES = [BASE, PACKAGES_STYLES, css`
  form { display: grid; gap: 14px; min-width: 0; padding: 16px 18px; border: 1px solid var(--moxi-border-strong);
         border-radius: var(--moxi-radius-lg); background: var(--moxi-bg); font-size: 14px; line-height: 1.45; }
  :host([bare]) form { padding: 0; border: 0; border-radius: 0; background: none; }
  h2 { margin: 0; font-size: 18px; font-weight: 600; }
  .fd { display: grid; gap: 6px; min-width: 0; }
  .lb { font-weight: 600; color: var(--moxi-text); }
  label.fld { display: grid; gap: 4px; min-width: 0; }
  label.fld > span { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  @media (max-width: 520px) { .two { grid-template-columns: minmax(0, 1fr); } }
  label.rad { display: grid; grid-template-columns: 16px minmax(0, 1fr); gap: 2px 8px; align-content: start;
              padding: 10px 12px; border: 1px solid var(--moxi-border); border-radius: 8px;
              background: var(--moxi-bg-raised); cursor: pointer; min-width: 0; }
  label.rad.on { border-color: var(--moxi-accent); box-shadow: 0 0 0 1px var(--moxi-accent); }
  label.rad input { margin: 3px 0 0; accent-color: var(--moxi-accent); }
  label.rad b { font-weight: 600; }
  label.rad .sub { grid-column: 2; color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm);
                   overflow-wrap: anywhere; }
  input[type=text], select { width: 100%; min-height: 34px; padding: 6px 10px; }
  button.fold { display: flex; align-items: flex-start; gap: 10px; width: 100%; padding: 10px 0;
                border: 0; border-top: 1px solid var(--moxi-border); border-bottom: 1px solid var(--moxi-border);
                border-radius: 0; background: none; text-align: left; }
  button.fold:hover:not(:disabled) { background: none; }
  button.fold .chev { margin-top: 2px; color: var(--moxi-text-dim); transform: rotate(-90deg); }
  button.fold .chev.open { transform: none; }
  button.fold .ft { display: grid; gap: 2px; min-width: 0; }
  button.fold b { font-weight: 600; }
  .more { display: grid; gap: 10px; min-width: 0; }
  .bar { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 10px; }
  .bar button { min-height: 32px; padding: 4px 14px; font-weight: 600; }
  .bar button.go { color: var(--moxi-on-accent, var(--moxi-bg)); }
  .broken { padding-left: 8px; border-left: 3px solid var(--moxi-error); font-size: var(--moxi-font-size-sm); }
  .said { display: grid; gap: 2px; padding-left: 8px; border-left: 3px solid var(--moxi-border-strong); }
  .said.ok { border-left-color: var(--moxi-ok); color: var(--moxi-text); }
  .said.error { border-left-color: var(--moxi-error); color: var(--moxi-error); }
  .said.warn { border-left-color: var(--moxi-warn); color: var(--moxi-text); }
  .pick { display: flex; gap: 8px; min-width: 0; }
  .pick input { flex: 1 1 auto; min-width: 0; }
  .pick button { flex: none; min-height: 34px; padding: 4px 12px; }
  .browse { display: grid; gap: 8px; min-width: 0; padding: 10px 12px; border: 1px solid var(--moxi-border);
            border-radius: 8px; background: var(--moxi-bg-raised); }
  .browse .roots, .browse .crumbs { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; min-width: 0; }
  .browse .roots button { padding: 2px 8px; font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; text-align: left; }
  .browse .roots button[aria-pressed="true"] { border-color: var(--moxi-selected); }
  .browse .crumbs button { padding: 0 4px; border: 0; background: none; color: var(--moxi-accent);
                           overflow-wrap: anywhere; text-align: left; }
  .browse .crumbs [aria-current] { font-weight: 600; overflow-wrap: anywhere; }
  .browse .crumbs .sep { color: var(--moxi-text-dim); }
  .browse ul { display: grid; gap: 2px; max-height: 240px; margin: 0; padding: 0; overflow-y: auto; list-style: none; }
  .browse li button { width: 100%; padding: 4px 8px; border-color: transparent; background: none; text-align: left;
                      overflow-wrap: anywhere; }
  .browse li button:hover:not(:disabled) { border-color: var(--moxi-border); }
  .browse p { margin: 0; }
  .tick { display: grid; grid-template-columns: 16px minmax(0, 1fr); gap: 8px; align-items: start; min-width: 0; }
  .tick input { margin: 3px 0 0; accent-color: var(--moxi-accent); }
  .row { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; min-width: 0; }
  .row p { margin: 0; overflow-wrap: anywhere; }
  button.link { padding: 0; border: 0; background: none; color: var(--moxi-accent); font-size: var(--moxi-font-size-sm); }
  button.link:hover:not(:disabled) { background: none; text-decoration: underline; }
  p.dim, p.problem { overflow-wrap: anywhere; }
  .flds { display: contents; }
  .gh { display: grid; gap: 6px; min-width: 0; padding-left: 24px; }
  .gh p { margin: 0; }
  .more-line { display: block; font-size: var(--moxi-font-size-sm); }
`];

/** One folder's read of `/api/folder`, for the value a box holds: a read for another
 * value is dropped, and `settled` waits for the one out. */
class FolderLook {
  #typed = "";
  #answer: AtPath | null = null;
  #version = 0;
  #pending: Promise<void> | null = null;
  #cancel = (): void => {};
  #update: () => void;

  constructor(update: () => void) {
    this.#update = update;
  }

  /** Reads what is at `typed` after the debounce wait, unless it is the value read already. */
  look(typed: string): void {
    if (typed === this.#typed) return;
    this.stop();
    this.#typed = typed;
    this.#answer = null;
    if (typed.trim() === "") return;
    const version = this.#version;
    let start = (): void => {};
    this.#pending = new Promise<void>((resolve) => { start = resolve; })
      .then(() => this.#ask(typed, version));
    this.#cancel = readLater(async () => start(), FOLDER_WAIT_MS);
    this.#start = start;
  }

  #start = (): void => {};

  async #ask(typed: string, version: number): Promise<void> {
    let answer;
    try {
      answer = await api("projects", folderRoute(typed));
    } catch {
      answer = { status: 0, data: null };
    }
    if (version !== this.#version) return;
    this.#pending = null;
    this.#answer = answer.status === 200 ? parseAtPath(answer.data) : null;
    this.#update();
  }

  /** The answer for `typed`, or null while it is out, or for another value. */
  answer(typed: string): AtPath | null {
    return typed === this.#typed ? this.#answer : null;
  }

  /** Waits for the read for `typed`, set off at once when it is still waiting to start. */
  async settled(typed: string): Promise<void> {
    if (typed !== this.#typed || this.#pending === null) return;
    this.#cancel();
    this.#start();
    await this.#pending;
  }

  stop(): void {
    this.#cancel();
    this.#cancel = (): void => {};
    this.#version += 1;
    this.#pending = null;
    this.#typed = "";
    this.#answer = null;
  }
}

/** What "Make this my default" said, for the parent it saved or was refused. */
interface DefaultSaid {
  parent: string;
  tone: "ok" | "error" | "warn";
  line: string;
}

export class ProjectsAdd extends LitElement {
  static styles = STYLES;

  static properties = {
    cancelable: { type: Boolean },
    form: { state: true },
    moreOpen: { state: true },
    sending: { state: true },
    said: { state: true },
    defaultSaid: { state: true },
    browseOpen: { state: true },
    browse: { state: true },
    browseSaid: { state: true },
    github: { state: true },
    asking: { state: true },
  };

  cancelable = false;
  form: AddForm = emptyForm("");
  moreOpen = false;
  sending = false;
  said: AddSaid | null = null;
  defaultSaid: DefaultSaid | null = null;
  /** Whether the Browse panel is open, the answer it shows, and the line for a read of it
   * that was refused or failed. */
  browseOpen = false;
  browse: Browse | null = null;
  browseSaid: string | null = null;
  /** The GitHub box, and whether its request is out. */
  github: GithubPick = emptyPick();
  asking = false;
  #account: GithubAccount | null = null;
  #ghName: { name: string; state: NameState | null } = { name: "", state: null };
  #ghNameStop = (): void => {};
  #browsing = 0;
  #wanted: string | null = null;
  #feed: Feed<Kinds> | null = null;
  /** `/api/new-folder`'s answer, null until it is read; and the projects' keys. */
  #newDir: NewDir | null = null;
  #keys: string[] = [];
  /** Enter in a filled new-folder form while the starting folder and project list are read. */
  #earlyEnter: HTMLInputElement | null = null;
  #rootLook = new FolderLook(() => this.requestUpdate());
  #parentLook = new FolderLook(() => this.requestUpdate());
  #savingDefault = false;
  #openedFor = "";
  #packages = new PackagesList((route) => api("projects", route), () => this.requestUpdate());
  #preview = new QuestionPreview((route) => api("projects", route), readLater, () => this.requestUpdate());
  #reviewing = false;
  /** The questions route a press is still waiting to focus, until that question is drawn
   * or the wait ends. */
  #owedRoute: string | null = null;
  /** True while this form moves the focus to the owed question, so that move doesn't end the wait. */
  #givingFocus = false;
  #connected = 0;
  #pointerPress: { done: Promise<void>; end: () => void } | null = null;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    // A move between two controls of this form stays inside the shadow root and never
    // reaches the host, so the host's listener would leave the owed focus in place.
    this.addEventListener("focusin", this.#onFocusIn);
    this.renderRoot.addEventListener("focusin", this.#onFocusIn);
    this.addEventListener("input", this.#onInput);
    this.#connected += 1;
    this.#wanted = this.getAttribute("kind") || null;
    const feed = new Feed<Kinds>(() => api("projects", "api/kinds"), parseKinds, () => {
      if (this.form.kind === "" || !feed.value?.found.some((kind) => kind.name === this.form.kind)) {
        this.form = { ...this.form, kind: startKind(feed.value, this.#wanted) ?? "" };
      }
      this.requestUpdate();
    });
    this.#feed = feed;
    void feed.refresh();
    void this.#readStart(this.#connected);
    void this.#packages.read();
    document.addEventListener("visibilitychange", this.#shown);
  }

  disconnectedCallback(): void {
    this.#earlyEnter = null;
    this.#owedRoute = null;
    this.removeEventListener("focusin", this.#onFocusIn);
    this.renderRoot.removeEventListener("focusin", this.#onFocusIn);
    this.removeEventListener("input", this.#onInput);
    super.disconnectedCallback();
    this.#pointerPress?.end();
    this.#connected += 1;
    this.#browsing += 1;
    this.#rootLook.stop();
    this.#parentLook.stop();
    this.#preview.change(null);
    this.#ghNameStop();
    this.#ghName = { name: "", state: null };
    this.#packages.stop();
    this.#feed?.close();
    this.#feed = null;
    document.removeEventListener("visibilitychange", this.#shown);
  }

  /** Reads where a new folder goes and the projects' keys; fills the parent box from the
   * setting while nothing is typed there. */
  async #readStart(mine: number): Promise<void> {
    void this.#readAccount(mine);
    const [dirs, listed] = await Promise.all([
      api("projects", "api/new-folder").catch(() => ({ status: 0, data: null })),
      api("projects", "api/projects").catch(() => ({ status: 0, data: null })),
    ]);
    if (mine !== this.#connected) return;
    const newDir = dirs.status === 200 ? parseNewDir(dirs.data) : null;
    this.#newDir = newDir ?? { parent: null, home: null, separator: "/" };
    this.#keys = (listed.status === 200 ? parseProjects(listed.data)?.projects ?? [] : []).map((one) => one.key);
    if (this.form.parent === "" && this.#newDir.parent !== null) {
      this.form = { ...this.form, parent: this.#tilde(this.#newDir.parent) };
    }
    this.requestUpdate();
  }

  /** Reads the GitHub account on its own, since `gh` may take its 5 seconds: the box
   * shows once it is in. */
  async #readAccount(mine: number): Promise<void> {
    const account = await api("projects", "api/github-account").catch(() => ({ status: 0, data: null }));
    if (mine !== this.#connected) return;
    this.#account = account.status === 200 ? parseGithubAccount(account.data) : null;
    this.requestUpdate();
  }

  #tilde(path: string): string {
    return homeForm(path, this.#newDir?.home ?? null);
  }

  /** The form as it counts now, for the kinds read. */
  #now(): AddForm {
    return shownForm(this.form, this.#feed?.value ?? null);
  }

  /** The folder the add makes or takes; empty while there is none yet. */
  #root(form: AddForm = this.#now()): string {
    const separator = this.#newDir?.separator ?? null;
    if (form.create && separator === null) return "";
    return rootOf(form, separator ?? "/");
  }

  /** Keep asynchronous updates from moving a control between pointerdown and click. */
  #onPointerDown = (event: PointerEvent): void => {
    if (!event.isPrimary || event.button !== 0 || !(event.target instanceof Element)
        || !event.target.closest("button, input, label") || event.target instanceof HTMLSelectElement) return;
    this.#pointerPress?.end();
    const listeners = new AbortController();
    const options = { capture: true, signal: listeners.signal };
    let end = (): void => {};
    const done = new Promise<void>((resolve) => {
      end = (): void => {
        if (listeners.signal.aborted) return;
        listeners.abort();
        this.#pointerPress = null;
        resolve();
      };
    });
    const release = (next: PointerEvent): void => {
      if (next.pointerId === event.pointerId) requestAnimationFrame(end);
    };
    this.#pointerPress = { done, end };
    // The release can land outside the form. Let the browser finish the click before drawing.
    window.addEventListener("pointerup", release, options);
    window.addEventListener("pointercancel", release, options);
    window.addEventListener("pointerout", (next) => {
      if (next.relatedTarget === null) release(next);
    }, options);
    window.addEventListener("blur", end, { signal: listeners.signal });
  };

  protected override async scheduleUpdate(): Promise<void> {
    while (this.#pointerPress !== null) await this.#pointerPress.done;
    super.scheduleUpdate();
  }

  protected willUpdate(): void {
    const form = this.#now();
    const root = this.#root(form);
    this.#rootLook.look(root);
    this.#parentLook.look(form.create ? form.parent.trim() : "");
    if (!form.create && form.folder !== this.#openedFor) {
      if (folderNameRefused(form, this.#rootLook.answer(root)) && form.otherName.trim() === "") {
        this.#openedFor = form.folder;
        this.moreOpen = true;
      }
    }
    this.#preview.change(this.#questionsRoute());
    this.#lookName(form, root);
  }

  protected updated(): void {
    this.#preview.rendered();
    this.#giveOwed();
    const input = this.#earlyEnter;
    if (input !== null && this.#newDir !== null) {
      this.#earlyEnter = null;
      if ((this.renderRoot as ShadowRoot).activeElement === input) void this.#press();
    }
  }

  /** Someone moved the focus: the press no longer owes it. */
  #onFocusIn = (): void => {
    this.#earlyEnter = null;
    if (this.#owedRoute === null || this.#givingFocus) return;
    this.#owedRoute = null;
  };

  /** Someone typed: the press no longer owes the focus. */
  #onInput = (): void => {
    this.#earlyEnter = null;
    this.#owedRoute = null;
  };

  /** Focuses the first question when it is on screen for the route the press asked, once.
   * A question drawn for a different ask, or no ask at all, ends the wait. */
  #giveOwed(): void {
    const owed = this.#owedRoute;
    if (owed === null || !this.isConnected) return;
    const now = this.#questionsRoute();
    if (now === null) {
      this.#owedRoute = null;
      return;
    }
    const first = this.renderRoot.querySelector<HTMLElement>("[data-question]");
    if (now !== owed) {
      if (first !== null) this.#owedRoute = null;
      return;
    }
    if (first === null || this.#reviewing) return;
    this.#givingFocus = true;
    first.focus();
    this.#givingFocus = false;
    if ((this.renderRoot as ShadowRoot).activeElement === first) this.#owedRoute = null;
  }

  #questionsRoute(): string | null {
    const form = this.#now();
    const canCreate = createShown(this.#feed?.value ?? null, form.kind);
    return questionsRoute({ folder: this.#root(form), name: keyOf(form), kind: form.kind, lead: form.lead,
                            create: createOf(form, this.#feed?.value ?? null) }, { canCreate });
  }

  #ready(): boolean {
    const kinds = this.#feed?.value ?? null;
    if (kinds === null) return false;
    const form = this.#now();
    if (!form.create) return true;
    const root = this.#root(form);
    if (root === "") return false;
    const answer = this.#rootLook.answer(root);
    if (this.#githubTaken(form, root) !== null) return false;
    return newNameLine(form, answer, this.#keys) !== NAME_RULE && filledLine(form, answer, root) === null;
  }

  /** Whether the GitHub box shows for `form`, its folder `root`. */
  #githubShown(form: AddForm, root: string): boolean {
    const kinds = this.#feed?.value ?? null;
    const create = createOf(form, kinds);
    return boxShown(this.#account, { create, mint: kindOf(kinds, form.kind)?.mint ?? null,
                                     hasGit: create ? null : this.#rootLook.answer(root)?.has_git ?? null });
  }

  /** The line for a name the account has already, while the box shows ticked, else null. */
  #githubTaken(form: AddForm, root: string): string | null {
    if (!this.github.ticked || !this.#githubShown(form, root)) return null;
    const name = keyOf(form);
    return takenLine(name, this.#ghName.name === name ? this.#ghName.state : null);
  }

  /** Reads whether the account has a repo of the form's name, while the box shows ticked,
   * after the wait the folder box has. */
  #lookName(form: AddForm, root: string): void {
    const name = this.github.ticked && this.#githubShown(form, root) ? keyOf(form) : "";
    if (name === this.#ghName.name) return;
    this.#ghNameStop();
    this.#ghName = { name, state: null };
    if (name === "") return;
    let stopped = false;
    const cancel = readLater(async () => {
      let answer;
      try {
        answer = await api("projects", githubNameRoute(name));
      } catch {
        answer = { status: 0, data: null };
      }
      if (stopped || this.#ghName.name !== name) return;
      this.#ghName = { name, state: answer.status === 200 ? parseGithubName(answer.data, name) : null };
      this.requestUpdate();
    }, FOLDER_WAIT_MS);
    this.#ghNameStop = (): void => {
      stopped = true;
      cancel();
    };
  }

  /** The GitHub box, its two choices and the check's line, while it shows. */
  #githubBox(form: AddForm, root: string) {
    const account = this.#account?.account ?? null;
    if (account === null || !this.#githubShown(form, root)) return nothing;
    const pick = this.github;
    const set = (change: Partial<GithubPick>): void => {
      this.github = { ...this.github, ...change };
    };
    const taken = this.#githubTaken(form, root);
    return html`<div class="fd" data-part="github">
      <label class="tick"><input type="checkbox" name="github" ?disabled=${this.sending} .checked=${live(pick.ticked)}
        @change=${(event: Event) => set({ ticked: (event.target as HTMLInputElement).checked })}><span>${BOX_SAYS}</span></label>
      ${pick.ticked ? html`<div class="gh" data-part="github-pick">
        <div class="row" role="radiogroup" aria-label="Who can see the GitHub repo">
          <label class="tick"><input type="radio" name="visibility" value="private" ?disabled=${this.sending}
            .checked=${live(pick.visibility === "private")} @change=${() => set({ visibility: "private" })}><span>Private</span></label>
          <label class="tick"><input type="radio" name="visibility" value="public" ?disabled=${this.sending}
            .checked=${live(pick.visibility === "public")} @change=${() => set({ visibility: "public" })}><span>Public</span></label>
        </div>
        ${checkShown(this.#account, pick) ? html`<label class="tick" data-part="github-check"><input type="checkbox"
          name="public_check" ?disabled=${this.sending} .checked=${live(pick.check)}
          @change=${(event: Event) => set({ check: (event.target as HTMLInputElement).checked })}><span>${CHECK_SAYS}
          <span class="dim more-line">${CHECK_MORE}</span></span></label>` : nothing}
        <p class="dim" data-line="github-repo">${repoLine(account, keyOf(form) || "…")}<br>${NOTHING_UPLOADED}</p>
        ${taken !== null ? html`<p class="problem" data-line="github-taken">${taken}</p>` : nothing}
      </div>` : nothing}
    </div>`;
  }

  /** Focuses the form's first box: the parent of a new folder, else the path. */
  override focus(): void {
    this.renderRoot.querySelector<HTMLInputElement>('input[name="parent"], input[name="root"]')?.focus();
  }

  render() {
    const feed = this.#feed;
    if (feed === null || feed.gone) return nothing;
    const kinds = feed.value;
    const form = this.#now();
    const offered = createShown(kinds, form.kind);
    const notes = installed("notes");
    const broken = brokenLines(kinds);
    const state = feed.loading ? "loading" : kinds === null ? "failed" : "up";
    const root = this.#root(form);
    const answer = this.#rootLook.answer(root);
    const otherLine = otherNameLine(form, answer, this.#keys);
    const own = ownQuestions(this.#preview.fields);
    return html`<form data-state=${state} @pointerdown=${this.#onPointerDown} @keydown=${this.#onKeyDown}
      @submit=${this.#submit} aria-busy=${this.sending ? "true" : "false"}>
      <h2>Add a project</h2>
      ${state === "loading" ? html`<div class="placeholder"></div>` : nothing}
      ${feed.failure !== null ? html`<p class="problem" data-line="failed">${failureLine(feed.failure)}</p>` : nothing}
      ${broken.map((line) => html`<p class="broken" data-line="broken">${line}</p>`)}
      <div class="flds" ?inert=${this.asking} aria-disabled=${this.asking ? "true" : "false"}>
      ${offered ? html`<div class="two" role="radiogroup" aria-label="Folder choice" data-part="create">
        <label class=${form.create ? "rad" : "rad on"}>
          <input type="radio" name="mode" value="existing" .checked=${live(!form.create)}
            @change=${() => this.#setCreate(false)}>
          <b>One I already have</b>
          <span class="sub">Type its path.</span>
        </label>
        <label class=${form.create ? "rad on" : "rad"}>
          <input type="radio" name="mode" value="new" .checked=${live(form.create)}
            @change=${() => this.#setCreate(true)}>
          <b>A new folder</b>
          <span class="sub">${createLine(kinds, form.kind)}</span>
        </label>
      </div>` : nothing}
      ${form.create ? this.#newFields(form, kinds, root, answer) : this.#existingFields(form, kinds, answer)}
      <div class="fd" data-part="lead">
        <label class="lb" for="add-lead">Lead agent</label>
        <input id="add-lead" type="text" name="lead" autocomplete="off" spellcheck="false"
          .value=${live(form.lead)} @input=${this.#lead}>
        <p class="dim">${LEAD_SAYS}</p>
      </div>
      ${this.#githubBox(form, root)}
      <button type="button" class="fold" data-action="more" aria-expanded=${this.moreOpen ? "true" : "false"}
        @click=${() => { this.moreOpen = !this.moreOpen; }}>
        <moxi-ui-icon name="chevron" class=${this.moreOpen ? "chev open" : "chev"}></moxi-ui-icon>
        <span class="ft">
          <b>More settings</b>
          <span class="dim">${moreSettingsLine({ notes, list: this.#packages.shown(own) })}</span>
        </span>
      </button>
      ${this.moreOpen ? html`<div class="more" data-part="more">
        <label class="fld"><span>Kind</span>
          <select name="kind" .value=${live(form.kind)} @change=${this.#field("kind")} ?disabled=${kinds === null}>
            ${(kinds?.found ?? []).map((kind) => html`<option value=${kind.name} title=${kind.doc}
              ?selected=${kind.name === form.kind}>${kindLabel(kind)}</option>`)}
          </select></label>
        <div class="fd">
          <label class="fld" for="add-other"><span>A different name in Moxi (optional)</span></label>
          <input id="add-other" type="text" name="other_name" autocomplete="off" spellcheck="false"
            .value=${live(form.otherName)} @input=${this.#otherName}>
          <p class="dim">${OTHER_NAME_SAYS}</p>
          ${otherLine !== null ? html`<p class="problem" data-line="other-name">${otherLine}</p>` : nothing}
        </div>
        ${notes ? html`<label class="fld"><span>Notes folder (optional)</span>
          <input type="text" name="notes_root" autocomplete="off" spellcheck="false"
            .value=${live(form.notesRoot)} @input=${this.#field("notesRoot")}></label>` : nothing}
        ${this.#packages.render({ own, disabled: this.sending })}
      </div>` : nothing}
      ${this.#preview.fields.map((question) => this.#questionField(question))}
      </div>
      <div class="bar">
        ${this.cancelable ? html`<button type="button" data-action="cancel" ?disabled=${this.sending && !this.asking}
          @click=${this.#cancel}>${this.asking ? "Close" : "Cancel"}</button>` : nothing}
        <button type="submit" class="go" ?disabled=${this.sending || !this.#ready()}>Add project</button>
      </div>
      ${this.said ? html`<div class="said ${this.said.tone}" data-line="said" data-tone=${this.said.tone}
        role="status">${this.said.lines.map((line) => html`<p>${line}</p>`)}</div>` : nothing}
      ${this.said?.warnings?.length ? html`<div class="said warn" data-line="warning" role="status">
        ${this.said.warnings.map((line) => html`<p>${line}</p>`)}</div>` : nothing}
    </form>`;
  }

  /** "Where it goes" and "Name", for a new folder. */
  #newFields(form: AddForm, kinds: Kinds | null, root: string, answer: AtPath | null) {
    const parent = form.parent.trim();
    const saved = this.#newDir?.parent ?? null;
    const said = this.defaultSaid !== null && this.defaultSaid.parent === parent ? this.defaultSaid : null;
    const parentSays = this.#newDir === null ? null : parentLine(form, this.#parentLook.answer(parent));
    const makes = makesLine(form, kinds, this.#newDir?.separator ?? "/");
    const nameLine = newNameLine(form, answer, this.#keys);
    const filled = filledLine(form, answer, root);
    return html`<div class="fd" data-part="where">
        <label class="lb" for="add-parent">Where it goes</label>
        <div class="pick">
          <input id="add-parent" type="text" name="parent" autocomplete="off" spellcheck="false"
            .value=${live(form.parent)} @input=${this.#field("parent")}>
          <button type="button" data-action="browse" aria-expanded=${this.browseOpen ? "true" : "false"}
            aria-controls="add-browse" @click=${this.#toggleBrowse}>Browse</button>
        </div>
        ${this.browseOpen ? this.#browsePanel() : nothing}
        ${said !== null ? html`<p class=${said.tone === "ok" ? "dim" : "problem"} data-line="default"
            data-tone=${said.tone} role="status">${said.line}</p>`
          : defaultShown(form, saved, this.#newDir?.home ?? null) ? html`<div class="row">
            <button type="button" class="link" data-action="default" ?disabled=${this.#savingDefault}
              @click=${this.#saveDefault}>Make this my default</button></div>` : nothing}
        ${parentSays !== null ? html`<p class="dim" data-line="parent">${parentSays}</p>` : nothing}
      </div>
      <div class="fd">
        <label class="lb" for="add-name">Name</label>
        <input id="add-name" type="text" name="name" autocomplete="off" spellcheck="false"
          .value=${live(form.name)} @input=${this.#name}>
        <p class="dim">${NAME_SAYS}</p>
        ${makes !== null ? html`<p class="dim" data-line="makes">${makes}</p>` : nothing}
        ${nameLine !== null ? html`<p class="problem" data-line="name">${nameLine}</p>` : nothing}
        ${filled !== null ? html`<div class="row" data-line="filled"><p class="problem">${filled}</p>
          <button type="button" data-action="use-folder" @click=${() => this.#useFolder(root)}>Use that folder</button>
        </div>` : nothing}
      </div>`;
  }

  /** The path of a folder that exists, and the name Moxi will call it. */
  #existingFields(form: AddForm, kinds: Kinds | null, answer: AtPath | null) {
    const nameLine = folderNameLine(form, answer, this.#keys);
    const missing = missingLine(form, answer, kinds);
    const hint = folderHint(kinds, form.kind);
    return html`<div class="fd">
      <label class="lb" for="add-root">Its folder</label>
      <div class="pick">
        <input id="add-root" type="text" name="root" autocomplete="off" spellcheck="false"
          .value=${live(form.folder)} @input=${this.#folder}>
        <button type="button" data-action="browse" aria-expanded=${this.browseOpen ? "true" : "false"}
          aria-controls="add-browse" @click=${this.#toggleBrowse}>Browse</button>
      </div>
      ${this.browseOpen ? this.#browsePanel() : nothing}
      ${missing !== null ? html`<div class="row" data-line="missing" data-held=${missing.held ? "true" : "false"}>
        <p class=${missing.held ? "problem" : "dim"}><span class="path">${form.folder}</span><br>${missing.line}</p>
        ${missing.make ? html`<button type="button" data-action="make-it" ?disabled=${this.sending}
          @click=${this.#makeIt}>Make it</button>` : nothing}
      </div>` : nothing}
      ${nameLine !== null ? html`<p class="dim" data-line="name">${nameLine}</p>` : nothing}
      ${hint !== null ? html`<p class="dim" data-line="folder-hint">${hint}</p>` : nothing}
    </div>`;
  }

  #questionField(question: Question) {
    const id = questionId(question);
    const value = this.#preview.answer(question);
    const pick = (event: Event): void => {
      this.#preview.pick(id, (event.target as HTMLInputElement | HTMLSelectElement).value);
      this.requestUpdate();
    };
    if (drawnAsTick(question)) {
      const tick = (event: Event): void => {
        this.#preview.pick(id, (event.target as HTMLInputElement).checked ? "yes" : "no");
        this.requestUpdate();
      };
      return html`<label class="tick"><input type="checkbox" data-question=${id} name=${id} ?disabled=${this.sending}
        .checked=${live(value === "yes")} @change=${tick}><span>${question.text}</span></label>`;
    }
    return html`<label class="fld"><span>${question.text}</span>${question.choices.length
      ? html`<select data-question=${id} name=${id} ?disabled=${this.sending} .value=${live(value)} @change=${pick}>
          ${value === "" ? html`<option value="" selected></option>` : nothing}
          ${question.choices.map((choice) => html`<option value=${choice}
            ?selected=${choice === value}>${choice}</option>`)}
        </select>`
      : html`<input data-question=${id} name=${id} type="text" autocomplete="off" spellcheck="false"
          ?disabled=${this.sending} .value=${live(value)} @input=${pick}>`}</label>`;
  }

  #browsePanel() {
    const view = this.browse === null ? null : browseView(this.browse);
    const crumbs = view?.crumbs ?? [];
    const last = crumbs.length - 1;
    return html`<div class="browse" id="add-browse" role="group" aria-label="Browse folders" data-part="browse"
      data-state=${view === null ? (this.browseSaid === null ? "loading" : "failed") : "up"}
      @keydown=${this.#browseKeys}>
      ${view === null && this.browseSaid === null ? html`<p class="dim" data-line="reading">Reading…</p>` : nothing}
      ${view !== null && view.roots.length ? html`<div class="roots" data-part="roots" role="group" aria-label="Folders Browse lists">
        ${view.roots.map((root) => html`<button type="button" data-root=${root.path}
          aria-pressed=${root.current ? "true" : "false"} @click=${() => this.#list(root.path)}>${root.path}${
          root.words !== "" ? html` <span class="dim">${root.words}</span>` : nothing}</button>`)}
      </div>` : nothing}
      ${crumbs.length ? html`<nav class="crumbs" aria-label="Folder path" data-part="crumbs">
        ${crumbs.map((crumb, i) => i === last ? html`<span aria-current="location">${crumb.name}</span>`
          : html`<button type="button" data-path=${crumb.path} @click=${() => this.#list(crumb.path)}>${crumb.name}</button>
            <span class="sep" aria-hidden="true">›</span>`)}
      </nav>` : nothing}
      ${view !== null && view.folders.length ? html`<ul aria-label="Folders" data-part="folders">
        ${view.folders.map((folder) => html`<li><button type="button" data-folder=${folder.path}
          @click=${() => this.#list(folder.path)}>${folder.name}</button></li>`)}
      </ul>` : nothing}
      ${view !== null && view.listLine !== "" ? html`<p class="dim" data-line="list">${view.listLine}</p>` : nothing}
      ${view?.problem ? html`<p class="problem" data-line="problem" role="status">${view.problem}</p>` : nothing}
      ${this.browseSaid !== null ? html`<p class="problem" data-line="refused" role="status">${this.browseSaid}</p>` : nothing}
      ${view?.note ? html`<p class="dim" data-line="note">${view.note}</p>` : nothing}
      <div class="bar">
        <button type="button" data-action="browse-close" @click=${() => this.#closeBrowse()}>Close</button>
        ${view?.pick ? html`<button type="button" class="go" data-action="use"
          @click=${(event: Event) => this.#use(event, view.pick as string)}>Use this folder</button>` : nothing}
      </div>
    </div>`;
  }

  #toggleBrowse = (): void => {
    if (this.browseOpen) {
      this.#closeBrowse();
      return;
    }
    this.browseOpen = true;
    this.browse = null;
    this.browseSaid = null;
    void this.#list(null);
  };

  /** Lists `path` (Browse's first root when null), then puts the focus on its first
   * folder, else on the panel's first button. A refused or failed read keeps the
   * folder shown and says why. */
  async #list(path: string | null): Promise<void> {
    const mine = ++this.#browsing;
    let answer;
    try {
      answer = await api("projects", browseRoute(path));
    } catch {
      answer = { status: 0, data: null };
    }
    if (mine !== this.#browsing || !this.browseOpen) return;
    const read = answer.status === 200 ? parseBrowse(answer.data) : null;
    if (read !== null) {
      this.browse = read;
      this.browseSaid = null;
    } else {
      this.browseSaid = answer.status >= 400 && answer.status < 500
        ? (saidOf(answer.data) ?? `projects' page server refused it (${answer.status})`)
        : "Browse couldn't read the folders right now.";
    }
    await this.updateComplete;
    const panel = this.renderRoot.querySelector<HTMLElement>('[data-part="browse"]');
    const first = panel?.querySelector<HTMLElement>('[data-part="folders"] button')
      ?? panel?.querySelector<HTMLElement>('[data-action="use"]')
      ?? panel?.querySelector<HTMLElement>("button");
    first?.focus();
  }

  #closeBrowse(): void {
    this.#browsing += 1;
    this.browseOpen = false;
    void this.updateComplete.then(() => {
      this.renderRoot.querySelector<HTMLElement>('[data-action="browse"]')?.focus();
    });
  }

  #use(event: Event, path: string): void {
    event.preventDefault();
    const kinds = this.#feed?.value ?? null;
    const shown = shownForm(this.form, kinds);
    this.form = shown.create ? { ...this.form, parent: this.#tilde(path) } : folderFilled(shown, path, kinds);
    this.#closeBrowse();
  }

  #browseKeys = (event: KeyboardEvent): void => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    this.#closeBrowse();
  };

  #field(name: "kind" | "notesRoot" | "parent") {
    return (event: Event): void => {
      const value = (event.target as HTMLInputElement | HTMLSelectElement).value;
      this.form = withLead({ ...this.form, [name]: value }, this.#feed?.value ?? null);
    };
  }

  static #typed(event: Event): string {
    return (event.target as HTMLInputElement).value;
  }

  #name = (event: Event): void => {
    this.form = nameTyped(this.form, ProjectsAdd.#typed(event), this.#feed?.value ?? null);
  };

  #otherName = (event: Event): void => {
    this.form = otherNameTyped(this.form, ProjectsAdd.#typed(event), this.#feed?.value ?? null);
  };

  /** A changed path takes the mark of Make it off. */
  #folder = (event: Event): void => {
    this.form = folderFilled(this.form, ProjectsAdd.#typed(event), this.#feed?.value ?? null);
  };

  #lead = (event: Event): void => {
    this.form = leadTyped(this.form, ProjectsAdd.#typed(event));
  };

  #setCreate(create: boolean): void {
    this.form = withLead({ ...this.form, create }, this.#feed?.value ?? null);
  }

  /** Goes over to "One I already have" with `root`, the new folder found with files in it. */
  #useFolder(root: string): void {
    this.form = folderFilled({ ...this.form, create: false }, root, this.#feed?.value ?? null);
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLInputElement>('input[name="root"]')?.focus());
  }

  #saveDefault = async (): Promise<void> => {
    const parent = this.form.parent.trim();
    this.#savingDefault = true;
    this.defaultSaid = null;
    let answer;
    try {
      answer = await api("projects", "api/projects-dir", { path: parent });
    } catch {
      answer = { status: 0, data: null };
    } finally {
      this.#savingDefault = false;
    }
    const acted = actedOf(answer.status, answer.data, parseNewDir);
    if (acted.outcome === "done") {
      this.#newDir = acted.value;
      this.defaultSaid = { parent, tone: "ok", line: DEFAULT_SAVED };
    } else {
      this.defaultSaid = { parent, tone: acted.outcome === "refused" ? "error" : "warn", line: acted.text };
    }
  };

  #cancel = (): void => {
    this.#earlyEnter = null;
    this.#owedRoute = null;
    this.dispatchEvent(new Event(CANCEL_EVENT, { bubbles: true, composed: true }));
  };

  /** Make it: marks the missing folder to be made, then presses Add project. */
  #makeIt = (): void => {
    this.form = { ...this.form, made: this.form.folder };
    void this.#press();
  };

  /** The disabled Add button drops implicit submission while the start reads are out. */
  #onKeyDown = (event: KeyboardEvent): void => {
    const input = event.target;
    if (this.#newDir !== null || event.key !== "Enter" || event.isComposing || event.defaultPrevented
        || !(input instanceof HTMLInputElement) || input.type !== "text") return;
    const kinds = this.#feed?.value ?? null;
    const form = shownForm(this.form, kinds);
    if (kinds === null || !form.create || form.parent.trim() === "" || form.name.trim() === "") return;
    event.preventDefault();
    this.#earlyEnter = input;
  };

  #submit = (event: Event): void => {
    event.preventDefault();
    void this.#press();
  };

  /** Puts the focus on Make it, when the form offers it. */
  async #toMakeIt(): Promise<void> {
    await this.updateComplete;
    if (this.isConnected) this.renderRoot.querySelector<HTMLElement>('[data-action="make-it"]')?.focus();
  }

  /** Whether the folder of one that exists was read as missing, and isn't marked to be made. */
  #held(): boolean {
    const form = this.#now();
    return missingLine(form, this.#rootLook.answer(form.folder), this.#feed?.value ?? null)?.held === true;
  }

  async #press(): Promise<void> {
    if (this.sending || this.#reviewing || !this.#ready()) return;
    if (this.#held()) {
      await this.#toMakeIt();
      return;
    }
    const pressedRoute = this.#questionsRoute();
    this.#preview.change(pressedRoute);
    const atPress = this.#preview.snapshot();
    if (pressedRoute !== null && atPress.answers === null) this.#owedRoute = pressedRoute;
    this.#reviewing = true;
    let press;
    try {
      await this.#rootLook.settled(this.#root());
      if (!this.isConnected || this.#held() || !this.#ready()) {
        this.#owedRoute = null;
        await this.#toMakeIt();
        return;
      }
      const route = this.#questionsRoute();
      press = await this.#preview.press(route, atPress);
      if (press.action === "show" && this.#owedRoute === route) await this.updateComplete;
      if (press.action === "send") this.#owedRoute = null;
      if (press.action !== "send" || !this.isConnected || route !== this.#questionsRoute() || !this.#ready()) return;
    } finally {
      this.#reviewing = false;
      this.#giveOwed();
    }
    const kinds = this.#feed?.value ?? null;
    const body = addBody(this.form, { kinds, notes: installed("notes"), separator: this.#newDir?.separator ?? "/" });
    const created = body.create === true;
    const github = this.#githubShown(this.#now(), this.#root()) ? this.github : emptyPick();
    this.sending = true;
    this.said = null;
    try {
      const answer = await api("projects", "api/add",
        press.answers.length > 0 ? { ...body, answers: press.answers } : body);
      const acted = actedOf(answer.status, answer.data, parseAdded);
      const said = addSaid(acted, created);
      if (acted.outcome === "done") {
        const notWritten = await this.#writeList(acted.value.project.key, press.answers);
        if (notWritten.length) said.warnings = [...(said.warnings ?? []), ...notWritten];
      }
      this.said = said;
      const addHasNotices = acted.outcome !== "done" || acted.value.asked.length > 0
        || (said.warnings?.length ?? 0) > 0;
      if (acted.outcome === "done") {
        this.#rootLook.stop();
        this.#parentLook.stop();
        this.#preview.change(null);
        this.#keys = [...this.#keys, acted.value.project.key];
        this.form = emptyForm(this.form.kind, this.form.parent);
        this.defaultSaid = null;
        this.moreOpen = false;
        this.github = emptyPick();
        void this.#packages.read();
        this.dispatchEvent(new CustomEvent(ADDED_EVENT, {
          bubbles: true,
          composed: true,
          detail: {
            project: acted.value.project,
            hasNotices: addHasNotices,
          },
        }));
      }
      if (acted.outcome !== "refused") document.dispatchEvent(new Event(CHANGED));
      const asked = acted.outcome === "done" && createBody(acted.value.project.key, github, this.#account) !== null;
      const githubHasNotices = asked && await this.#makeRepo(acted.value.project, github, said);
      this.#ended(addHasNotices || githubHasNotices, acted.outcome === "done" ? acted.value.project.key : null, asked);
    } catch {
      this.said = { tone: "warn", lines: [MAY_HAVE_ACTED] };
      document.dispatchEvent(new Event(CHANGED));
      this.#ended(true, null, false);
    } finally {
      this.sending = false;
    }
  }

  /** Sends `ENDED_EVENT` with the lines the form shows now. */
  #ended(hasNotices: boolean, key: string | null, github: boolean): void {
    const lines = [...(this.said?.lines ?? []), ...(this.said?.warnings ?? [])];
    this.dispatchEvent(new CustomEvent(ENDED_EVENT, {
      bubbles: true, composed: true, detail: { hasNotices, lines, key, github },
    }));
  }

  /** Asks for the GitHub repo of `project` after its add, when `pick` is ticked, and puts
   * what came of it before the add's own lines (`addSaid`, whose first line it replaces).
   * Gives back whether that left lines to read. */
  async #makeRepo(project: { key: string; root: string }, pick: GithubPick, said: AddSaid): Promise<boolean> {
    const body = createBody(project.key, pick, this.#account);
    if (body === null) return false;
    this.asking = true;
    this.said = { tone: "ok", lines: [askingLine(project.key)] };
    let answer;
    try {
      answer = await api("projects", "api/github-create", body);
    } catch {
      answer = { status: 0, data: null };
    }
    const ended = githubSaid(actedOf(answer.status, answer.data, parseCreated), project.key, {
      asked: body.public_check === true, account: this.#account?.account ?? null, root: project.root,
      separator: this.#newDir?.separator ?? "/",
    });
    this.asking = false;
    this.said = { ...said, tone: ended.tone === "ok" ? said.tone : ended.tone, lines: [...ended.lines, ...said.lines.slice(1)] };
    return ended.notices;
  }

  /** Writes the list of the project `key` just added, as the boxes and `answers` hold
   * it, where the form writes one; the lines to say when it couldn't be written. */
  async #writeList(key: string, answers: readonly string[]): Promise<string[]> {
    const leftOut = addList(this.#packages.value, this.#packages.ticks,
                            { own: ownQuestions(this.#preview.fields), answers });
    if (leftOut === null || leftOut.length === 0) return [];
    let answer;
    try {
      answer = await api("projects", "api/packages-set", { key, left_out: leftOut });
    } catch {
      answer = { status: 0, data: null };
    }
    const acted = actedOf(answer.status, answer.data, parseLeftOut);
    return acted.outcome === "done" ? [] : listNotWritten(acted.text, key);
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, ProjectsAdd);

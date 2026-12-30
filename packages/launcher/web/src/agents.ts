// <moxi-launcher-agents>: the Agents row of Home's desk, and All agents in place under it.
//
// The row is one line of tiles from `/api/agents`: the pinned agents first, in the pins'
// order, then running agents, newest start first, then the rest by last start, as many as
// fit the row at the column's width (measured), then `All N agents` and New agent. The pins
// are ui's, of the kind `agent` with the name as key and label, heard through `pins` while
// the row is connected; a pin whose agent the answer doesn't hold is passed over. The first
// tiles wait for the pins, at most `PINS_WAIT_MS` after the row's own read; after that a
// change of the pins moves the tiles at once, and the focus stays where it was. A pinned
// name the answer left out while `more` is above 0 makes one more read with a `limit` that
// takes in the rest, as far as the server's most, kept for later reads unless the server
// refuses it, once for each set of pins and one at a time; an answer to a read sent before
// the one shown is dropped. A tile has no pin. `All N agents` always stands, `All agents`
// with no number while there is no agent to count: before the first answer, with none, and
// when the agents could not be read.
// A tile shows its tool's mark, the name, where it works, its state and its acts, each a
// link to an address under Home that opens in a new tab too: Open (a running agent, to its
// newest launch on Home's Launches list), or Start, which opens Home's box with the preset
// the agent's settings come from, a project preset under the agent's own name; a name only
// the launch log knows has Run again, the box on its newest launch that can run again, or
// with none Start, the box with the name alone. Edit opens that preset's side sheet. An
// agent whose folder is gone
// says `folder missing` and offers Edit, not Start. The state of a running agent is worded
// as the tool boxes word its session's line: the words Home's facts hold under its name
// (`@<name>`, such as `waiting on you`) first, then those they give its newest session
// (`about: "session"`) with `yours`, both with ui's amber diamond, then the word they give
// that session otherwise, else `running`.
//
// All agents lists every agent with search, the filters All, Running, Own folder and In a
// project, where each works, its state and when it last started, and the tile's acts. A
// name several presets start has a line under it for each, with that preset's own Start and
// Edit, Edit alone while the name runs; a row with a twin says where its settings come
// from. No name, word or line is cut. Each agent's row has
// `<moxi-ui-pin own>` beside its name, shown while the row is hovered or holds the focus;
// the table keeps its own order. The 200 names only the launch log knows that were last
// started come first, then `Show more`. `New project preset` stands under its heading.
// Helpers (child presets) are at its foot, read from `/api/presets` as it opens and, at
// most once in `READ_MS`, when the pointer or the focus comes into it: each with where it
// comes from and how many presets attach it, Edit on the user's own, Copy and Edit on a
// shipped one, none on a name two modules ship, and `New helper`. It opens in every state
// of the row: with no agent it says so in place of the search, the filters and the list,
// and so it does when the agents could not be read; when the helpers could not be read the
// foot says that, and both New links stand. `#agents` opens it, and
// `#agents?project=<key>` opens it filtered to one project. A press on one of its acts
// puts Home on a box address, which draws the row anew: All agents is then open as it was
// left (`kept`), and stays where the page is. Any other address opens Home with it closed.
//
// New agent asks for a name and where it works, and says in plain words what that means.
// It reads `/api/places` and `/api/agents-dir` as it opens, and offers the choices once both
// have answered, each read waiting at most `READ_LIMIT_MS`: one that doesn't answer by then
// counts as failed, and its later answer is dropped. While projects can make an agent its own folder and the agents folder can
// be used, the choices are `Its own folder`, picked, and one of the user's projects when
// there is one: `Its own folder` makes the folder, its project and the seat preset in one
// press (`POST /api/new-agent`). Otherwise they are no set place and one of the user's
// projects, with, while projects could make one, a line saying why the agents folder can't
// be used and `Open Settings`. Every other choice saves a seat preset under the name
// (`POST /api/preset`). A save has no time limit, since one the page gave up on may still
// be made: while it is out the form says so, and its name and choices can't be changed.
// `Pin it to Home`, ticked as the form opens and fixed while a save is out, pins the agent
// once its save is answered as saved, whatever became of the form; a refused pin adds its
// words to the status line after the save's.
// Cancel always closes the form, and New agent always opens a fresh one; a save under way
// goes on, and when the form that sent it is gone its outcome, with the agent's name,
// comes on the status line, never in a form opened after it.
//
// It reads `/api/agents` on connect, when the document is shown again and on the topic
// `launches`, at most once in `READ_MS`. It reports to Home after the tiles are drawn or
// the read fails. On the phone it reads nothing and reports null.

import { css, html, LitElement, nothing } from "lit";
import type { PropertyValues } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, navigate, pin, pins, setAddress, subscribe, times } from "/m/ui/client.js";
import type { Pin } from "/m/ui/client.js";

import { parseAgentsAddress, worksInProject } from "./agents-address.ts";
import {
  ACT_WORDS, actOf, AGENTS_UNREAD, allLabel, bounded, editOf, FILTERS, filtered, firstWhere, fitting, folderProblem,
  helperActs, HELPERS_UNREAD, helpersOf, helperWords, lateWords, markOf, nameProblem, NEW_HELPER, NEW_PROJECT_PRESET,
  newAgentOutcome, newAgentPost, newAgentStart, NO_AGENTS, NO_HELPERS, ordered, parseAgents, parseAgentsDir, PIN_IT,
  PIN_KIND, pinFailedWords, placeWords, presetOutcome, projectChoices, rowOrder, rowReport, savingWords, stateWord,
  twinLines, WHERE_LABELS, whereChoices, whereLine, widerRead,
} from "./agents-model.ts";
import type { Act, Agent, Agents, AgentsDir, Fact, Filter, Helper, ProjectChoice, Where } from "./agents-model.ts";
import { go } from "./go.ts";
import type { OffList } from "./start-cost-model.ts";
import type { StartTextOffChange } from "./start-cost.ts";
import "./start-cost.ts";

const TAG = "moxi-launcher-agents";
/** The least time between two reads of `/api/agents`. */
const READ_MS = 5_000;
/** How long New agent waits for each of `/api/places` and `/api/agents-dir`. */
const READ_LIMIT_MS = 10_000;
/** A tile's width and the gap between tiles, in px. */
const TILE = 176;
const GAP = 8;
/** How many more names only the launch log knows `Show more` asks for. */
const PAGE = 200;
/** How long after the row's own read its first tiles wait for the pins, at most. */
const PINS_WAIT_MS = 500;

/** All agents as this document's row last had it: open, on one project or on all, or null
 * for closed. A row placed on a box address opens it so again. */
let kept: { project: string | null } | null = null;

/** Home's facts as the row takes them: by claim, a mark, words and `yours`. */
function factsOf(value: unknown): Record<string, Fact> {
  const facts: Record<string, Fact> = Object.create(null) as Record<string, Fact>;
  if (typeof value !== "object" || value === null) return facts;
  for (const [key, raw] of Object.entries(value as Record<string, unknown>)) {
    if (typeof raw !== "object" || raw === null) continue;
    const one = raw as Record<string, unknown>;
    const fact: Fact = {};
    if (one.mark === "working" || one.mark === "idle") fact.mark = one.mark;
    if (typeof one.words === "string") fact.words = one.words;
    if (one.yours === true) fact.yours = true;
    facts[key] = fact;
  }
  return facts;
}

interface NewForm {
  name: string;
  where: Where;
  project: string | null;
  off: OffList;
  /** `Pin it to Home`: the agent is pinned once it is saved. */
  pin: boolean;
  saving: boolean;
  problem: string | null;
}

export class LauncherAgents extends LitElement {
  static styles = css`
    :host { display: block; min-width: 0; font-family: var(--moxi-font-sans); color: var(--moxi-text); }
    * { box-sizing: border-box; }
    h2 { margin: 0 0 8px; font-size: 15px; line-height: 20px; font-weight: 600; }
    h3 { margin: 14px 0 6px; font-size: 13px; font-weight: 600; }
    a { color: var(--moxi-accent); text-decoration: none; }
    a:hover { text-decoration: underline; }
    button { font: inherit; font-size: 13px; }
    .bt { display: inline-flex; align-items: center; justify-content: center; min-height: 30px; padding: 0 12px;
          border: 1px solid var(--moxi-border-strong); border-radius: 6px; background: var(--moxi-bg-raised);
          color: var(--moxi-text); cursor: pointer; }
    .bt:hover:not(:disabled) { background: var(--moxi-bg-hover); }
    .bt:disabled { opacity: .6; cursor: default; }
    .bt.go, .bt.go:hover:not(:disabled) { border-color: var(--moxi-accent); background: var(--moxi-accent);
                                          color: var(--moxi-on-accent); }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
    .row { display: flex; gap: ${GAP}px; align-items: stretch; min-width: 0; }
    .tile { flex: none; width: ${TILE}px; border: 1px solid var(--moxi-border); border-radius: 6px;
            padding: 8px 10px; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
    .top { display: flex; align-items: center; gap: 6px; min-width: 0; }
    .name { font-weight: 600; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .dim { color: var(--moxi-text-dim); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .acts { margin-top: 4px; display: flex; gap: 10px; font-size: 13px; }
    .tail { flex: none; display: flex; flex-direction: column; justify-content: center; gap: 6px; margin-left: auto; }
    .linky { background: none; border: 0; padding: 0; color: var(--moxi-accent); cursor: pointer; text-align: left; }
    .linky:hover { text-decoration: underline; }
    .quiet { margin: 0; color: var(--moxi-text-dim); font-size: 13px; }
    form, .all { margin-top: 12px; border: 1px solid var(--moxi-border); border-radius: 6px; padding: 12px; }
    form h3, .all h3:first-child { margin-top: 0; }
    label { display: flex; align-items: center; gap: 8px; font-size: 13px; margin: 8px 0; }
    label.field { flex-direction: column; align-items: stretch; gap: 4px; max-width: 320px; }
    input[type="radio"], input[type="checkbox"] { flex: none; margin: 0; accent-color: var(--moxi-accent); }
    label.pin-it { margin: 12px 0 0; }
    .bar { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
    input[type="text"], input[type="search"], select { font: inherit; font-size: 13px; padding: 4px 6px;
      border: 1px solid var(--moxi-border); border-radius: 4px; background: var(--moxi-bg); color: var(--moxi-text); }
    .problem { color: var(--moxi-error); font-size: 13px; margin: 6px 0; }
    .problem, [data-where], [data-folder], [role="status"] { overflow-wrap: anywhere; }
    .where { border: 0; margin: 0; padding: 0; min-width: 0; }
    .tools { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; }
    .scope { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 13px; color: var(--moxi-text-dim); }
    .filters { display: inline-flex; flex-wrap: wrap; gap: 6px; }
    .filters .bt[aria-pressed="true"] { border-color: var(--moxi-text-dim); background: var(--moxi-selected-soft);
                                        font-weight: 600; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th { text-align: left; font-weight: 600; color: var(--moxi-text-dim); padding: 4px 8px 4px 0; }
    td { padding: 5px 8px 5px 0; border-top: 1px solid var(--moxi-border); vertical-align: top; }
    td .dim, td.dim { white-space: normal; overflow: visible; text-overflow: clip; }
    /* A long name wraps in its row, breaking inside a word where it must; a tile keeps one line. */
    td .name { white-space: normal; overflow-wrap: anywhere; }
    td .acts { margin: 0; white-space: nowrap; }
    /* A preset's line under a name: its words, which wrap whole, then its own acts. */
    .line { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 10px; min-width: 0; }
    .line .dim { min-width: 0; overflow-wrap: anywhere; }
    .line .acts { flex: none; }
    .news { display: flex; flex-wrap: wrap; gap: 4px 14px; margin: 0 0 8px; font-size: 13px; }
    .helpers td { overflow-wrap: anywhere; }
    .helpers td.do { width: 1%; }
    /* A row's Pin shows while the row is hovered or holds the focus. */
    .agents tr:hover, .agents tr:focus-within { --moxi-pin-shown: 1; }
    /* Room for the pin's focus ring clear of the name. */
    td.who moxi-ui-pin { margin-left: 4px; }
    /* On a phone an agent is a block: its name and settings, then each fact with its column's name. */
    @media (max-width: 720px) {
      .agents thead { display: none; }
      .agents, .agents tbody { display: block; }
      .agents tr { display: flex; flex-wrap: wrap; gap: 2px 14px; padding: 8px 0; border-top: 1px solid var(--moxi-border); }
      .agents td { display: block; min-width: 0; padding: 0; border: 0; }
      .agents td.who, .agents td.do { flex: 1 1 100%; }
      .agents td[data-label]::before { content: attr(data-label) " "; color: var(--moxi-text-dim); }
    }
    .foot { margin-top: 8px; }
  `;

  static properties = {
    facts: { attribute: false },
    value: { state: true },
    failed: { state: true },
    width: { state: true },
    tail: { state: true },
    all: { state: true },
    project: { state: true },
    filter: { state: true },
    query: { state: true },
    form: { state: true },
    choices: { state: true },
    folder: { state: true },
    placesRead: { state: true },
    helpers: { state: true },
    helpersFailed: { state: true },
    said: { state: true },
    pinned: { state: true },
    drawn: { state: true },
  };

  /** Other modules' facts about sessions, as Home hands them. */
  facts: unknown = null;
  value: Agents | null = null;
  failed = false;
  width = 0;
  tail = 0;
  all = false;
  project: string | null = null;
  filter: Filter = "all";
  query = "";
  form: NewForm | null = null;
  choices: ProjectChoice[] | null = null;
  /** What `/api/agents-dir` said as New agent opened, or null until it answers. */
  folder: AgentsDir | null = null;
  /** Whether `/api/places` has answered since New agent opened. */
  placesRead = false;
  /** The helpers `/api/presets` last listed, or null until it has. */
  helpers: Helper[] | null = null;
  /** Whether the last read of `/api/presets` failed. */
  helpersFailed = false;
  said = "";
  /** The agents' pins as the shell last gave them, or null until it has. */
  pinned: Pin[] | null = null;
  /** Whether the row draws its tiles: once the pins are heard, or `PINS_WAIT_MS` after the
   * row's own read, so tiles don't change places as the page opens. */
  drawn = false;
  /** How long New agent waits for each of its two reads, in ms. */
  readLimitMs = READ_LIMIT_MS;
  #limit = PAGE;
  /** How many reads of `/api/agents` were sent, and which of them `value` or `failed` is
   * the answer of: an answer older than that one is dropped. */
  #sent = 0;
  #heard = 0;
  /** The `limit` the read `value` answers was sent with. */
  #heardLimit = PAGE;
  /** The mark of the pins a wider read was asked for, so it is asked for once. */
  #widened: string | null = null;
  /** Which read was the last wider one, and the `limit` it widened from. */
  #wide = 0;
  #wideFrom = PAGE;
  #drawLater: ReturnType<typeof setTimeout> | undefined;
  #stopPins: (() => void) | null = null;
  /** Which opening of New agent the reads under way belong to. */
  #opened = 0;
  #last = 0;
  /** When `/api/presets` was last asked for the helpers. */
  #helpersAt = 0;
  #helpersLater: ReturnType<typeof setTimeout> | undefined;
  #later: ReturnType<typeof setTimeout> | undefined;
  #stop: (() => void) | null = null;
  #sized: ResizeObserver | null = null;
  #shown = (): void => {
    if (document.visibilityState === "visible") this.#soon();
  };
  #addressed = (): void => {
    const address = parseAgentsAddress(location.hash);
    if (address === null) return;
    this.project = address.project;
    this.#openAll();
  };
  /** Opens All agents as it was left when the row is placed on a box address. */
  #reopen(): void {
    if (kept === null || this.all || !/\/box\//.test(location.pathname)) return;
    this.project = kept.project;
    this.#openAll({ scroll: false });
  }

  connectedCallback(): void {
    super.connectedCallback();
    if (gateway()) {
      this.#report();
      return;
    }
    this.#stop = subscribe("launcher", "launches", () => this.#soon());
    this.#stopPins = pins((list) => {
      this.pinned = list.filter((one) => one.kind === PIN_KIND);
      this.#widen();
      this.#mayDraw();
    });
    document.addEventListener("visibilitychange", this.#shown);
    addEventListener("hashchange", this.#addressed);
    this.#sized = new ResizeObserver((entries) => {
      const width = Math.floor(entries[0]?.contentRect.width ?? 0);
      if (width !== this.width) this.width = width;
    });
    this.#sized.observe(this);
    this.#soon();
    this.#addressed();
    this.#reopen();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#stop?.();
    this.#stop = null;
    this.#stopPins?.();
    this.#stopPins = null;
    clearTimeout(this.#later);
    this.#later = undefined;
    clearTimeout(this.#drawLater);
    this.#drawLater = undefined;
    clearTimeout(this.#helpersLater);
    this.#helpersLater = undefined;
    this.#sized?.disconnect();
    this.#sized = null;
    document.removeEventListener("visibilitychange", this.#shown);
    removeEventListener("hashchange", this.#addressed);
  }

  /** Draws, keeping the focus on the element that held it while the tiles move. */
  protected update(changed: PropertyValues<this>): void {
    const root = this.renderRoot as ShadowRoot | undefined;
    const focused = root?.activeElement instanceof HTMLElement ? root.activeElement : null;
    super.update(changed);
    if (focused !== null && focused.isConnected && root?.activeElement !== focused) focused.focus({ preventScroll: true });
  }

  protected updated(changed: PropertyValues<this>): void {
    if (changed.has("drawn") || changed.has("value") || changed.has("failed")) this.#report();
    const tail = (this.renderRoot as ShadowRoot).querySelector<HTMLElement>(".tail");
    const width = tail === null ? 0 : Math.ceil(tail.getBoundingClientRect().width) + GAP;
    if (width !== this.tail) this.tail = width;
  }

  /** Reads now, or once `READ_MS` has passed since the last read. */
  #soon(): void {
    if (this.#later !== undefined) return;
    const wait = Math.max(0, this.#last + READ_MS - Date.now());
    this.#later = setTimeout(() => {
      this.#later = undefined;
      void this.#read();
    }, wait);
  }

  /** Whether the last wider read is out, with no answer to it or to a read after it. */
  get #widening(): boolean {
    return this.#wide > this.#heard;
  }

  async #read(): Promise<void> {
    this.#last = Date.now();
    const sent = ++this.#sent;
    const limit = this.#limit;
    const answer = await api("launcher", `api/agents?limit=${limit}`);
    if (!this.isConnected || sent < this.#heard) return;
    this.#heard = sent;
    const value = answer.status === 200 ? parseAgents(answer.data) : null;
    if (value === null) {
      // A wider read the server refused leaves the reads after it the limit it widened from.
      if (sent === this.#wide && answer.status >= 400 && answer.status < 500 && this.#limit === limit) {
        this.#limit = this.#wideFrom;
      }
      this.failed = true;
      return;
    }
    this.failed = false;
    this.value = value;
    this.#heardLimit = limit;
    this.#widen();
    if (this.#drawLater === undefined && !this.drawn) {
      this.#drawLater = setTimeout(() => {
        this.drawn = true;
      }, PINS_WAIT_MS);
    }
    this.#mayDraw();
  }

  /** Reads once more with a wider limit when a pinned agent isn't in the answer while names
   * were left out, at most once for a set of pins; the limit is kept for later reads. One
   * wider read is out at a time, and it widens only an answer read with today's limit: while
   * a read with a newer limit is out, its answer decides. */
  #widen(): void {
    if (this.value === null || this.pinned === null || this.#widening || this.#heardLimit !== this.#limit) return;
    const wider = widerRead(this.value, this.pinned, this.#limit, this.#widened);
    if (wider === null) return;
    this.#widened = wider.pins;
    this.#wideFrom = this.#limit;
    this.#limit = wider.limit;
    this.#last = 0;
    void this.#read();
    // `#read` counts its read before it waits for the answer.
    this.#wide = this.#sent;
  }

  /** Draws the tiles once both the agents and the pins are heard and no wider read is out. */
  #mayDraw(): void {
    if (!this.drawn && this.value !== null && this.pinned !== null && !this.#widening) this.drawn = true;
  }

  /** Tells Home the row's line once the tiles are drawn or the read fails. Home then shows
   * the sections below it. */
  #report(): void {
    if (!gateway() && !this.drawn && !this.failed) return;
    this.dispatchEvent(new CustomEvent("moxi-home-row", {
      detail: gateway() ? null : rowReport(this.failed ? "failed" : this.value === null ? "pending" : "up", this.value),
      bubbles: true, composed: true,
    }));
  }

  /** Reads the helpers; the last list stays while a later read fails. */
  #readHelpers(): void {
    clearTimeout(this.#helpersLater);
    this.#helpersLater = undefined;
    this.#helpersAt = Date.now();
    void api("launcher", "api/presets").then((answer) => {
      if (!this.isConnected) return;
      const helpers = answer.status === 200 ? helpersOf(answer.data) : null;
      this.helpersFailed = helpers === null;
      if (helpers !== null) this.helpers = helpers;
    });
  }

  /** Reads the agents and the helpers again when the pointer or the focus comes into All
   * agents from outside it, each now or once `READ_MS` has passed since its last read: a
   * preset or a helper saved in the box's side sheet then shows here. */
  #cameIn(event: Event): void {
    const from = (event as FocusEvent).relatedTarget;
    if (from instanceof Node && (event.currentTarget as Node).contains(from)) return;
    this.#soon();
    if (this.#helpersLater !== undefined) return;
    this.#helpersLater = setTimeout(() => {
      this.#helpersLater = undefined;
      this.#readHelpers();
    }, Math.max(0, this.#helpersAt + READ_MS - Date.now()));
  }

  #openAll({ scroll = true }: { scroll?: boolean } = {}): void {
    this.all = true;
    kept = { project: this.project };
    this.#readHelpers();
    if (!scroll) return;
    void this.updateComplete.then(() => {
      (this.renderRoot as ShadowRoot).querySelector(".all")?.scrollIntoView({ block: "start" });
    });
  }

  #toggleAll(): void {
    if (this.all) {
      this.all = false;
      this.project = null;
      kept = null;
    } else {
      this.project = null;
      this.#openAll();
    }
  }

  #more(): void {
    this.#limit += PAGE;
    this.#last = 0;
    void this.#read();
  }

  #openNew(): void {
    this.said = "";
    const opened = ++this.#opened;
    this.choices = null;
    this.folder = null;
    this.placesRead = false;
    this.form = { name: "", where: "none", project: null, off: null, pin: true, saving: false, problem: null };
    const current = (): boolean => this.isConnected && opened === this.#opened;
    void bounded(api("launcher", "api/places"), this.readLimitMs).then((answer) => {
      if (!current()) return;
      this.choices = answer !== null && answer.status === 200 ? projectChoices(answer.data) : null;
      this.placesRead = true;
    });
    void bounded(api("launcher", "api/agents-dir"), this.readLimitMs).then((answer) => {
      if (current()) this.#folderRead(parseAgentsDir(answer !== null && answer.status === 200 ? answer.data : null));
    });
    void this.updateComplete.then(() => {
      (this.renderRoot as ShadowRoot).querySelector<HTMLInputElement>("form input[name=name]")?.focus();
    });
  }

  /** The agents folder's answer, with the choice it makes the first. */
  #folderRead(folder: AgentsDir): void {
    this.folder = folder;
    if (this.form !== null && !this.form.saving) this.form = { ...this.form, where: firstWhere(folder), project: null };
  }

  async #save(event: Event): Promise<void> {
    event.preventDefault();
    const form = this.form;
    if (form === null || form.saving || !this.placesRead || this.folder === null) return;
    const problem = nameProblem(form.name, this.value?.agents ?? []);
    if (problem !== null) {
      this.form = { ...form, problem };
      return;
    }
    const name = form.name.trim();
    const opened = this.#opened;
    const pinIt = form.pin;
    this.form = { ...form, saving: true, problem: null };
    const post = newAgentPost(name, form.where, form.project, form.off);
    const answer = await api("launcher", post.route, post.body);
    if (!this.isConnected) return;
    const outcome = form.where === "own" ? newAgentOutcome(name, answer.status, answer.data)
      : presetOutcome(name, answer.status, answer.data);
    // The form that sent it, still open; else it was closed, or a newer one opened.
    const mine = this.form !== null && opened === this.#opened;
    if (outcome.kind === "saved") {
      if (mine) this.form = null;
      this.said = outcome.words;
    } else if (mine && this.form !== null) {
      this.form = { ...this.form, saving: false, problem: outcome.words };
    } else {
      this.said = lateWords(name, outcome);
    }
    if (outcome.kind === "saved" || outcome.kind === "unknown") {
      this.#last = 0;
      void this.#read();
    }
    if (outcome.kind === "saved" && pinIt) {
      const pinned = await pin(PIN_KIND, name, name);
      if (!pinned.ok && this.isConnected) this.said = pinFailedWords(outcome.words, pinned.text);
    }
  }

  #press(event: MouseEvent, act: Act): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (act.kind === "open") go({ module: "ui", route: act.hash }, { navigate, setAddress });
    else navigate("ui", act.route);
  }

  /** An act as a link, showing its word, or `words` for one that says more. */
  #actLink(act: Act, words: string = ACT_WORDS[act.kind]) {
    const href = act.kind === "open" ? `/m/ui/${act.hash}` : `/m/ui/${act.route}`;
    const title = act.kind === "open" ? null : act.title;
    return html`<a href=${href} data-act=${act.kind} aria-label=${act.label} title=${title ?? nothing}
      @click=${(event: MouseEvent) => this.#press(event, act)}>${words}</a>`;
  }

  #acts(agent: Agent) {
    const act = actOf(agent);
    const edit = act?.kind === "edit" ? null : editOf(agent);
    return html`${act === null ? nothing : this.#actLink(act)}${edit === null ? nothing : this.#actLink(edit)}`;
  }

  #tile(agent: Agent, facts: Record<string, Fact>) {
    const mark = markOf(agent, facts);
    return html`<div class="tile" data-agent=${agent.name}>
      <div class="top">${agent.harness ? html`<moxi-ui-harness name=${agent.harness}
        label=${agent.harness}></moxi-ui-harness>` : nothing}<span class="name" title=${agent.name}>${agent.name}</span></div>
      <span class="dim" title=${agent.cwd ?? ""}>${placeWords(agent)}</span>
      <span class="dim" data-state>${mark === null ? nothing : mark === "yours"
        ? html`<moxi-ui-mark quiet state="yours" label="waiting on you"></moxi-ui-mark> `
        : html`<moxi-ui-mark quiet state=${mark === "working" ? "owed" : "none"} ?moving=${mark === "working"}
          label=${mark}></moxi-ui-mark> `}${stateWord(agent, facts)}</span>
      <div class="acts">${this.#acts(agent)}</div>
    </div>`;
  }

  render() {
    if (gateway()) return nothing;
    const value = this.value;
    const facts = factsOf(this.facts);
    const agents = value === null ? [] : ordered(value.agents);
    const row = value === null || !this.drawn ? [] : rowOrder(value.agents, this.pinned ?? []);
    const shown = row.slice(0, fitting(this.width, TILE, GAP, this.tail || 200));
    return html`
      <h2>Agents</h2>
      ${value === null && this.failed ? html`<p class="quiet">${AGENTS_UNREAD}</p>` : nothing}
      <div class="row">
        ${repeat(shown, (agent) => agent.name, (agent) => this.#tile(agent, facts))}
        ${value !== null && this.drawn && agents.length === 0 ? html`<p class="quiet">${NO_AGENTS}</p>` : nothing}
        <div class="tail">
          <button type="button" class="linky" data-all aria-expanded=${this.all ? "true" : "false"}
            @click=${() => this.#toggleAll()}>${allLabel(value === null ? 0 : value.total)}</button>
          <button type="button" class="linky" data-new @click=${() => this.#openNew()}>New agent</button>
        </div>
      </div>
      ${value !== null && value.unread ? html`<p class="quiet">${value.unread}</p>` : nothing}
      ${this.said ? html`<p class="quiet" data-save-status role="status">${this.said}</p>` : nothing}
      ${this.form === null ? nothing : keyed(this.#opened, this.#newForm(this.form))}
      ${this.all ? this.#allView(value, agents, facts) : nothing}`;
  }

  #openSettings(event: MouseEvent): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate("ui", "settings/projects");
  }

  #newForm(form: NewForm) {
    const choices = this.choices;
    const folder = this.folder;
    const ready = this.placesRead && folder !== null;
    const set = (next: Partial<NewForm>): void => {
      if (this.form !== null && !this.form.saving) this.form = { ...this.form, ...next, problem: null };
    };
    const offered = ready ? whereChoices(folder, choices) : [];
    const pick = (where: Where): void => set({ where, project: where === "project" && choices !== null ? choices[0].key : null });
    const problem = ready ? folderProblem(folder) : null;
    const start = newAgentStart(form.name, form.where, form.project);
    return html`<form aria-label="New agent" @submit=${(event: Event) => void this.#save(event)}>
      <h3>New agent</h3>
      <label class="field">Name <input type="text" name="name" .value=${form.name} autocomplete="off" spellcheck="false"
        ?readonly=${form.saving} @input=${(event: Event) => set({ name: (event.target as HTMLInputElement).value })}></label>
      ${offered.length > 0 ? html`<div class="where" role="radiogroup" aria-label="Where it works">
        ${offered.map((where) => html`<label><input type="radio" name="where" value=${where} .checked=${form.where === where}
          ?disabled=${form.saving} @change=${() => pick(where)}> ${WHERE_LABELS[where]}</label>`)}
        </div>
        ${form.where !== "project" || choices === null ? nothing : html`<label class="field">Project <select name="project"
          ?disabled=${form.saving} @change=${(event: Event) => set({ project: (event.target as HTMLSelectElement).value })}>
          ${choices.map((one) => html`<option value=${one.key} ?selected=${one.key === form.project}>${one.key}</option>`)}
        </select></label>`}` : nothing}
      ${ready ? html`<p class="quiet" data-where>${whereLine(form.where, form.project, folder)}</p>` : nothing}
      ${problem === null ? nothing : html`<p class="quiet" data-folder>${problem} <a href="/m/ui/settings/projects"
        @click=${(event: MouseEvent) => this.#openSettings(event)}>Open Settings</a></p>`}
      ${form.problem === null ? nothing : html`<p class="problem" role="alert">${form.problem}</p>`}
      ${form.saving ? html`<p class="quiet" data-saving>${savingWords(form.name.trim())}</p>` : nothing}
      ${ready ? html`<moxi-launcher-start-cost .launch=${start.launch} .own=${form.off}
        .newName=${start.newName} .disabled=${form.saving}
        @moxi-start-text-off=${(event: CustomEvent<StartTextOffChange>) => set({ off: event.detail.off })}
      ></moxi-launcher-start-cost>` : nothing}
      <label class="pin-it"><input type="checkbox" name="pin" .checked=${form.pin} ?disabled=${form.saving}
        @change=${(event: Event) => set({ pin: (event.target as HTMLInputElement).checked })}> ${PIN_IT}</label>
      <div class="bar"><button type="submit" class="bt go" ?disabled=${form.saving || !ready}>Save agent</button>
        <button type="button" class="bt" @click=${() => { this.form = null; }}>Cancel</button></div>
    </form>`;
  }

  /** All agents' search, filters and list, or what it says in their place: that the agents
   * could not be read, that there are none yet, or nothing while the first read is out. */
  #list(value: Agents | null, agents: Agent[], facts: Record<string, Fact>) {
    if (value === null) return this.failed ? html`<p class="quiet" data-agents-unread>${AGENTS_UNREAD}</p>` : nothing;
    if (agents.length === 0) return html`<p class="quiet" data-no-agents>${NO_AGENTS}</p>`;
    const scoped = this.project === null ? agents
      : agents.filter((agent) => worksInProject(agent, this.project as string));
    const rows = filtered(scoped, this.filter, this.query);
    return html`<div class="tools">
        <input type="search" aria-label="Search agents" placeholder="Search" .value=${this.query}
          @input=${(event: Event) => { this.query = (event.target as HTMLInputElement).value; }}>
        <span class="filters" role="group" aria-label="Show">${FILTERS.map((one) => html`<button type="button" class="bt"
          aria-pressed=${this.filter === one.key ? "true" : "false"}
          @click=${() => { this.filter = one.key; }}>${one.label}</button>`)}</span>
        ${this.project === null ? nothing : html`<span class="scope" data-project-filter=${this.project}>In ${this.project}
          <button type="button" class="linky" data-clear-project
            @click=${() => { this.project = null; kept = { project: null }; }}>Show all</button></span>`}
      </div>
      ${rows.length === 0 ? html`<p class="quiet">No agent matches.</p>` : html`<table class="agents" role="table">
        <thead><tr><th>Name</th><th>Works in</th><th>Now</th><th>Last started</th><th></th></tr></thead>
        <tbody>${repeat(rows, (agent) => agent.name, (agent) => html`<tr role="row" data-agent=${agent.name}>
          <td role="cell" class="who"><span class="name">${agent.name}</span> <moxi-ui-pin own kind=${PIN_KIND}
            key=${agent.name} label=${agent.name}></moxi-ui-pin>${twinLines(agent).map((line) => html`<div class="line"
            data-line><span class="dim" data-twin>${line.words}</span>${line.acts.length === 0 ? nothing
              : html`<span class="acts">${line.acts.map((act) => this.#actLink(act))}</span>`}</div>`)}</td>
          <td role="cell" data-label="Works in" title=${agent.cwd ?? ""}>${placeWords(agent)}</td>
          <td role="cell" data-label="Now">${stateWord(agent, facts)}</td>
          <td role="cell" data-label="Last started">${agent.last_started === null ? "never" : times.moment(agent.last_started)}</td>
          <td role="cell" class="do"><div class="acts">${this.#acts(agent)}</div></td></tr>`)}</tbody></table>`}
      ${value.more > 0 ? html`<div class="foot"><button type="button" class="linky" data-more
        @click=${() => this.#more()}>Show more</button> <span class="dim">${value.more} more started only by name</span></div>`
        : nothing}`;
  }

  /** The foot of All agents: the helpers with their acts, or that they could not be read
   * or that there are none, under a heading that always stands with `New helper`. */
  #helpers() {
    const helpers = this.helpers;
    return html`<h3>Helpers</h3>
      <p class="news">${this.#actLink(NEW_HELPER, NEW_HELPER.label)}</p>
      ${this.helpersFailed ? html`<p class="quiet" data-helpers-unread>${HELPERS_UNREAD}</p>` : nothing}
      ${helpers === null || this.helpersFailed && helpers.length === 0 ? nothing
        : helpers.length === 0 ? html`<p class="quiet" data-no-helpers>${NO_HELPERS}</p>`
        : html`<table class="helpers"><tbody>${helpers.map((one) => html`<tr data-helper=${one.name}>
          <td>${one.name}</td><td class="dim">${helperWords(one).join(" · ")}</td>
          <td class="do"><div class="acts">${helperActs(one).map((act) => this.#actLink(act))}</div></td>
          </tr>`)}</tbody></table>`}`;
  }

  #allView(value: Agents | null, agents: Agent[], facts: Record<string, Fact>) {
    return html`<section class="all" aria-label="All agents" @pointerenter=${(event: Event) => this.#cameIn(event)}
      @focusin=${(event: Event) => this.#cameIn(event)}>
      <h3>All agents</h3>
      <p class="news">${this.#actLink(NEW_PROJECT_PRESET, NEW_PROJECT_PRESET.label)}</p>
      ${this.#list(value, agents, facts)}
      ${this.#helpers()}
    </section>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherAgents);

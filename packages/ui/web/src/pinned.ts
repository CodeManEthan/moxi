// The Pinned section at the top of Home's left side, built with DOM calls and text nodes.
// `pinned-model.ts` works out what it says. The shell builds one, puts its element first in
// the left side while a module announces a kind of pin, and starts it when the left side
// is first drawn: from then on it hears the topic `ui.pins` on the tab's one subscription
// and keeps each drawn pin's row placed, while the side is open, a strip, or waits in the
// shell's hidden holder, so the rows keep reporting.
//
// Each row holds the kind's component, placed once with `key`, which draws the pin's row in
// its own shadow root and sends `moxi-pin-state`; until it has, when it could not be
// placed, and when it reports `gone`, the stored label stands in its place. Beside it is
// `Remove`. The rows move with Alt+Up and Alt+Down or a drag with a mouse or a pen. Unpin
// and those moves are sent one after another, in the order they were pressed. A move is
// worked out when its turn comes, from the order as it stands then. The next waits until
// the rows show the one just sent, and the list takes the order the act answers. `Pin`
// opens the finder: one hidden component of each kind,
// placed with `find`, sends `moxi-pin-options`, and the finder lists what fits the text
// typed. On the phone there is no `Pin`, no `Remove`, no drag and no Alt keys.
// The shell's `P` on a row unpins it as its `Remove` does (`pinKey`).
//
// `strip` gives the left strip's items for the pins: `Pinned`, one per pin that fits the
// strip's height, and `+N` for the rest.

import { arrangeChildren } from "./child-order.ts";
import { pinLabel } from "./pin.ts";
import type { Pin, PinAnswer } from "./pin.ts";
import {
  DRAG_PX, FIND_AFTER_MS, NEW_MS, NO_REPORT, OPTIONS_EVENT, PINNED_STORAGE, READING_AFTER_MS, STATE_EVENT,
  actLanded, drawnPins, dropMove, dueAct, emptyWords, fileLine, findLines, gapAt, moreItem, moreLine, moreWords, nameOf,
  optionStep, pinId, placeWords, readFolded, readOptions, readReport, shownCount, stripFit, stripLabel,
  waitingCount,
} from "./pinned-model.ts";
import type { DueAct, FindAnswer, FindItem, PinReport, QueuedAct } from "./pinned-model.ts";
import type { PinKind } from "./views.ts";

/** The pins with the file's state, as the topic `ui.pins` carries them. */
export interface PinsValue {
  pins: Pin[];
  state: string;
  aside: string | null;
}

/** A clock for a line shown only after a while (`WaitClock` in client.ts). */
export interface Clock {
  start(onDue: () => void): void;
  stop(): void;
  waitedMs(): number;
}

/** What the section takes from the shell. */
export interface PinnedDeps {
  /** The page came through the gateway, on the phone. */
  gateway: boolean;
  /** The kinds of pin the installed modules announce. */
  kinds(): PinKind[];
  /** Hears `{pins, state, aside}` now and at each change; gives the function that ends it. */
  pinsValue(fn: (value: PinsValue) => void): () => void;
  pin(kind: string, key: string, label: string): Promise<PinAnswer>;
  unpin(kind: string, key: string): Promise<PinAnswer>;
  move(kind: string, key: string, before: { kind: string; key: string } | null): Promise<PinAnswer>;
  place(host: Element, module: string, name: string, attrs?: Record<string, string>): Promise<Element | null>;
  toast(text: string, action?: { label: string; run: () => void }): unknown;
  clock(dueMs: number): Clock;
  /** What the strip draws changed. */
  onStrip(): void;
}

/** One item of the left strip, as the shell draws it. */
export interface PinStripItem {
  id: string;
  label: string;
  icon: string;
  count: number;
  waits: boolean;
  filter: null;
  /** The accessible name and the words beside the strip, in place of the label and count. */
  name?: string;
  /** A `<moxi-ui-mark>` state drawn plain at the glyph's foot. */
  mark?: string;
  /** Words drawn in place of a glyph. */
  text?: string;
  /** Whether it is one pin's item. */
  pin?: boolean;
  /** What a press does once the side is open. */
  opens?: () => void;
}

/** One drawn pin's row. */
interface Row {
  id: string;
  pin: Pin;
  kind: PinKind;
  item: HTMLLIElement;
  host: HTMLElement;
  stand: HTMLElement;
  remove: HTMLButtonElement | null;
  fresh: HTMLElement;
  report: PinReport;
  reported: boolean;
  placed: Element | null;
  freshTimer: ReturnType<typeof setTimeout> | undefined;
}

const KEYS = "Alt+ArrowUp Alt+ArrowDown";

/** How long an act waits for the rows to show it before the next one is sent. A push of
 * the act before can arrive during this one and leave its answer unapplied. */
const LAND_MS = 2_000;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, className?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className !== undefined) node.className = className;
  return node;
}

function glyph(name: string): HTMLElement {
  const node = document.createElement("moxi-ui-icon");
  node.setAttribute("name", name);
  return node;
}

function button(className: string, ...children: Array<Node | string>): HTMLButtonElement {
  const node = el("button", undefined, className);
  node.type = "button";
  node.append(...children);
  return node;
}

export class PinnedView {
  readonly element = el("section", undefined, "moxi-pinned");
  #deps: PinnedDeps;
  #head = el("div", undefined, "moxi-pinned-head");
  #title = el("h2");
  #count = el("span", undefined, "moxi-pinned-count");
  #add: HTMLButtonElement | null = null;
  #fold = button("moxi-pinned-fold", glyph("chevron"));
  #body = el("div", undefined, "moxi-pinned-body");
  #file = el("p", undefined, "moxi-pinned-file");
  #reading = el("p", "Reading…", "moxi-pinned-reading");
  #empty = el("p", undefined, "moxi-pinned-empty");
  #list = el("ul", undefined, "moxi-pinned-list");
  #line = el("div", undefined, "moxi-pinned-line");
  #more = button("moxi-pinned-more");
  #live = el("p", undefined, "moxi-pinned-live");
  #rows = new Map<string, Row>();
  /** The rows drawn, in their order. */
  #order: Row[] = [];
  /** Every pin last heard, of any kind. */
  #all: Pin[] = [];
  #value: PinsValue | null = null;
  #stop: (() => void) | null = null;
  #clock: Clock;
  #folded = false;
  #showAll = false;
  #isOpen = false;
  /** Unpin and move acts not sent yet, in the order they were pressed, and the one whose
   * answer is still out. A second unpin of one pin is not added while its first is here. */
  #pending: QueuedAct[] = [];
  #current: QueuedAct | null = null;
  #sending: Promise<void> | null = null;
  /** Set while an act waits for the rows to show it. */
  #landWait: (() => void) | null = null;
  #drag: { row: Row; x: number; y: number; dragging: boolean; cancelled: boolean; gap: number } | null = null;
  #swallowClick = false;
  #finder: Finder | null = null;

  constructor(deps: PinnedDeps) {
    this.#deps = deps;
    this.#clock = deps.clock(READING_AFTER_MS);
    try {
      this.#folded = readFolded(localStorage.getItem(PINNED_STORAGE));
    } catch {
      // A blocked store reads as unfolded.
    }
    this.element.setAttribute("aria-labelledby", "moxi-pinned-title");
    this.#title.id = "moxi-pinned-title";
    this.#title.tabIndex = -1;
    this.#title.append(glyph("pin"), el("span", "Pinned"), this.#count);
    this.#head.append(this.#title);
    if (!deps.gateway) {
      const add = button("moxi-pinned-add", glyph("add"), "Pin");
      add.setAttribute("aria-label", "Pin something");
      add.addEventListener("click", () => this.#openFinder());
      this.#add = add;
      this.#head.append(add);
    }
    this.#body.id = "moxi-pinned-body";
    this.#fold.setAttribute("aria-label", "Show pins");
    this.#fold.setAttribute("aria-controls", this.#body.id);
    this.#fold.addEventListener("click", () => this.#setFolded(!this.#folded));
    this.#head.append(this.#fold);
    this.#list.setAttribute("aria-label", "Pinned");
    this.#line.hidden = true;
    this.#line.setAttribute("aria-hidden", "true");
    this.#more.addEventListener("click", () => {
      this.#showAll = !this.#showAll;
      this.#draw();
    });
    this.#live.setAttribute("role", "status");
    this.#live.setAttribute("aria-live", "polite");
    this.#body.append(this.#file, this.#reading, this.#empty, this.#list, this.#line, this.#more);
    this.element.append(this.#head, this.#body, this.#live);
    this.#list.addEventListener("click", (event) => {
      if (!this.#swallowClick || event.detail === 0) return;
      this.#swallowClick = false;
      event.preventDefault();
      event.stopPropagation();
    }, { capture: true });
    this.#list.addEventListener("pointerdown", () => { this.#swallowClick = false; }, { capture: true });
    this.#list.addEventListener("dragstart", (event) => event.preventDefault(), { capture: true });
    this.#draw();
  }

  /** Whether it has started listening. */
  get started(): boolean {
    return this.#stop !== null;
  }

  /** Whether the Pinned finder is open. */
  get finderOpen(): boolean {
    return this.#finder !== null;
  }

  /** The shell's `P`: unpins the row of the section that `path`, a key event's composed
   * path, passes through, as its `Remove` does. False when it passes through none, and on
   * the phone, where the section changes nothing. */
  pinKey(path: readonly EventTarget[]): boolean {
    if (this.#deps.gateway) return false;
    const row = this.#order.find((item) => path.includes(item.item));
    if (row === undefined) return false;
    this.#enqueue({ kind: "unpin", id: row.id });
    return true;
  }

  /** Starts listening and placing rows; once is enough. */
  start(): void {
    if (this.#stop !== null) return;
    this.#clock.start(() => this.#draw());
    this.#stop = () => {};
    this.#stop = this.#deps.pinsValue((value) => this.#take(value));
  }

  /** Stops listening and takes every row away, as when no module announces a kind.
   * Acts that have not been sent are dropped. */
  stop(): void {
    this.#endDrag();
    this.#pending = [];
    this.#closeFinder(false);
    this.#stop?.();
    this.#stop = null;
    this.#clock.stop();
    this.#value = null;
    this.#all = [];
    for (const row of this.#rows.values()) this.#drop(row);
    this.#rows.clear();
    this.#order = [];
    this.#draw();
    this.#landWait?.();
  }

  /** The kinds the modules announce changed. */
  refresh(): void {
    if (this.#deps.kinds().length === 0) {
      this.stop();
      return;
    }
    if (this.#value !== null) this.#take(this.#value);
    this.#finder?.kindsChanged(this.#deps.kinds());
  }

  /** Whether the left side is open, docked or over the page; a side that closes closes
   * the finder. */
  setOpen(open: boolean): void {
    this.#isOpen = open;
    if (!open) this.#closeFinder(false);
  }

  /** Puts the section's heading, or with `id` that pin's row, in view, the focus on it;
   * a row hidden by the fold or past 12 shows first. */
  reveal(id: string | null): void {
    const row = id === null ? undefined : this.#rows.get(id);
    if (row === undefined) {
      this.#title.scrollIntoView({ block: "nearest" });
      this.#title.focus({ preventScroll: true });
      return;
    }
    if (this.#folded) this.#setFolded(false);
    if (this.#order.indexOf(row) >= shownCount(this.#order.length, this.#showAll)) {
      this.#showAll = true;
      this.#draw();
    }
    row.item.scrollIntoView({ block: "nearest" });
    row.item.focus({ preventScroll: true });
  }

  /** The left strip's items for the pins, in a strip `heightPx` tall that also holds
   * `others` items; none while no kind is announced. */
  strip(heightPx: number, others: number): PinStripItem[] {
    if (this.#deps.kinds().length === 0) return [];
    const waiting = waitingCount(this.#order.map((row) => row.report));
    const head: PinStripItem = { id: "ui:pinned", label: "Pinned", icon: "pin", count: waiting, waits: waiting > 0,
                                 filter: null, opens: () => this.reveal(null) };
    const fit = stripFit(heightPx, others + 1, this.#order.length);
    const items = this.#order.slice(0, fit.shown).map((row): PinStripItem => {
      const name = stripLabel(row.pin.kind, this.#name(row), row.report.words);
      const id = row.id;
      return { id: `ui:pin:${id}`, label: name, name, icon: row.kind.icon, count: row.report.count,
               waits: row.report.waits, mark: row.report.mark, filter: null, pin: true,
               opens: () => this.reveal(id) };
    });
    if (fit.more > 0) {
      const more = moreItem(fit.more);
      items.push({ id: "ui:pins-more", label: more.name, name: more.name, text: more.text, icon: "", count: 0,
                   waits: false, filter: null, opens: () => this.reveal(null) });
    }
    return [head, ...items];
  }

  #name(row: Row): string {
    return nameOf(row.pin, row.report);
  }

  #setFolded(folded: boolean): void {
    this.#folded = folded;
    try {
      if (folded) localStorage.setItem(PINNED_STORAGE, "folded");
      else localStorage.removeItem(PINNED_STORAGE);
    } catch {
      // Kept for this load only.
    }
    this.#draw();
  }

  #take(value: PinsValue): void {
    const first = this.#value === null;
    this.#value = value;
    this.#all = value.pins;
    const active = document.activeElement;
    const position = this.#order.findIndex((row) => row.item.contains(active));
    const focused = this.#order[position];
    const kinds = new Map(this.#deps.kinds().map((kind) => [kind.kind, kind]));
    const drawn = drawnPins(value.pins, [...kinds.keys()]);
    const next: Row[] = [];
    const joined: Row[] = [];
    for (const pin of drawn) {
      const id = pinId(pin.kind, pin.key);
      const kind = kinds.get(pin.kind) as PinKind;
      let row = this.#rows.get(id);
      if (row !== undefined && (row.kind.module !== kind.module || row.kind.name !== kind.name)) {
        this.#drop(row);
        this.#rows.delete(id);
        row = undefined;
      }
      if (row === undefined) {
        row = this.#row(pin, kind);
        this.#rows.set(id, row);
        if (!first) joined.push(row);
      }
      const renamed = row.pin.label !== pin.label;
      row.pin = pin;
      if (renamed) this.#drawRow(row);
      next.push(row);
    }
    const kept = new Set(next);
    for (const [id, row] of this.#rows) {
      if (kept.has(row)) continue;
      this.#drop(row);
      this.#rows.delete(id);
    }
    this.#order = next;
    const nextPosition = next.indexOf(focused);
    if (nextPosition >= shownCount(next.length, this.#showAll)) this.#showAll = true;
    arrangeChildren(this.#list, next.map((row) => row.item));
    for (const row of joined) this.#mark(row);
    this.#draw();
    if (focused !== undefined && nextPosition < 0 && document.activeElement === document.body) {
      this.#focusNeighbour(position, active === focused.remove);
    }
    this.#finder?.draw();
    this.#deps.onStrip();
    this.#landWait?.();
  }

  #focusNeighbour(position: number, remove: boolean): void {
    const shown = shownCount(this.#order.length, this.#showAll);
    const row = this.#order[Math.min(position, shown - 1)];
    const target = row === undefined ? this.#add ?? this.#title : (remove ? row.remove : null) ?? row.item;
    target.focus();
  }

  /** A row that joined after the first value: `New` for a while, in view if the side is
   * open. */
  #mark(row: Row): void {
    row.item.dataset.fresh = "";
    row.fresh.hidden = false;
    clearTimeout(row.freshTimer);
    row.freshTimer = setTimeout(() => {
      delete row.item.dataset.fresh;
      row.fresh.hidden = true;
    }, NEW_MS);
    if (this.#isOpen && !row.item.hidden && !this.#folded) row.item.scrollIntoView({ block: "nearest" });
  }

  #row(pin: Pin, kind: PinKind): Row {
    const id = pinId(pin.kind, pin.key);
    const item = el("li", undefined, "moxi-pinned-row");
    item.tabIndex = -1;
    item.dataset.pin = id;
    const host = el("div", undefined, "moxi-pinned-host");
    host.hidden = true;
    const stand = el("span", undefined, "moxi-pinned-stand");
    const fresh = el("span", "New", "moxi-pinned-new");
    fresh.hidden = true;
    const row: Row = { id, pin, kind, item, host, stand, remove: null, fresh, report: { ...NO_REPORT },
                       reported: false, placed: null, freshTimer: undefined };
    const main = el("div", undefined, "moxi-pinned-main");
    main.append(host, stand);
    item.append(main, fresh);
    if (!this.#deps.gateway) {
      item.setAttribute("aria-keyshortcuts", KEYS);
      const remove = button("moxi-pinned-remove", "Remove");
      remove.addEventListener("click", (event) => {
        event.stopPropagation();
        this.#enqueue({ kind: "unpin", id: row.id });
      });
      row.remove = remove;
      item.append(remove);
      item.addEventListener("keydown", (event) => this.#onKey(row, event));
      item.addEventListener("pointerdown", (event) => this.#onPress(row, event));
    }
    host.addEventListener(STATE_EVENT, (event) => {
      event.stopPropagation();
      row.report = readReport((event as CustomEvent).detail);
      row.reported = true;
      this.#drawRow(row);
      this.#deps.onStrip();
    });
    this.#drawRow(row);
    void this.#deps.place(host, kind.module, kind.name, { key: pin.key }).then((placed) => {
      if (placed === null) return;
      if (!this.#rows.has(id) || this.#rows.get(id) !== row) {
        placed.remove();
        return;
      }
      row.placed = placed;
    }, () => {
      // A component that could not be placed leaves the stored label standing.
    });
    return row;
  }

  #drop(row: Row): void {
    clearTimeout(row.freshTimer);
    row.item.remove();
    row.placed?.remove();
  }

  #drawRow(row: Row): void {
    const standing = !row.reported || row.report.gone;
    row.host.hidden = standing;
    row.stand.hidden = !standing;
    row.item.toggleAttribute("data-gone", row.report.gone);
    const words: Array<Node | string> = [el("span", row.pin.label, "moxi-pinned-label")];
    if (row.report.gone) words.push(" ", el("span", "not found", "moxi-pinned-gone"));
    row.stand.replaceChildren(...words);
    row.remove?.setAttribute("aria-label", `Unpin ${this.#name(row)}`);
  }

  #draw(): void {
    const heard = this.#value !== null;
    const count = this.#order.length;
    this.#count.textContent = heard && count > 0 ? String(count) : "";
    this.#count.hidden = !heard || count === 0;
    this.#fold.setAttribute("aria-expanded", String(!this.#folded));
    this.#body.hidden = this.#folded;
    this.element.toggleAttribute("data-folded", this.#folded);
    const line = heard ? fileLine(this.#value?.state, this.#value?.aside, this.#deps.gateway) : "";
    this.#file.textContent = line;
    this.#file.hidden = line === "";
    this.#reading.hidden = heard || this.#stop === null || this.#clock.waitedMs() < READING_AFTER_MS;
    this.#empty.hidden = !heard || count > 0;
    this.#empty.textContent = emptyWords(this.#deps.kinds().map((kind) => kind.kind));
    this.#list.hidden = count === 0;
    const shown = shownCount(count, this.#showAll);
    this.#order.forEach((row, index) => { row.item.hidden = index >= shown; });
    const more = moreWords(count, this.#showAll);
    this.#more.textContent = more;
    this.#more.hidden = more === "";
  }

  /** Puts `act` behind the ones already pressed. Nothing is added once the section has
   * stopped, and a second unpin of a pin that already has one waiting is left out. */
  #enqueue(act: QueuedAct): void {
    if (!this.started) return;
    if (act.kind === "unpin" && this.#unpinWaiting(act.id)) return;
    this.#pending.push(act);
    this.#sending ??= this.#sendPending();
  }

  #unpinWaiting(id: string): boolean {
    if (this.#current?.kind === "unpin" && this.#current.id === id) return true;
    return this.#pending.some((item) => item.kind === "unpin" && item.id === id);
  }

  /** Sends the pressed acts one at a time. An act still waiting when the section stops
   * is dropped, and one that is refused or gets no answer does not hold the ones after it. */
  async #sendPending(): Promise<void> {
    try {
      while (this.started && this.#pending.length > 0) {
        const act = this.#pending.shift();
        if (act === undefined) break;
        this.#current = act;
        try {
          await this.#perform(act);
        } finally {
          if (this.#current === act) this.#current = null;
        }
      }
    } finally {
      this.#sending = null;
      this.#current = null;
      if (this.started && this.#pending.length > 0) this.#sending = this.#sendPending();
    }
  }

  /** Sends `act` from the order as it stands now. A pin that is gone sends nothing and
   * shows nothing. A refusal shows its message. The next act waits until the rows show
   * this one: a push of the act before can arrive during this one and leave its answer
   * unapplied, and the order would otherwise still be the old one. */
  async #perform(act: QueuedAct): Promise<void> {
    const due = dueAct(this.#order.map((item) => item.id), act);
    if (due === null) return;
    const row = this.#rows.get(act.id);
    if (row === undefined) return;
    let answer: PinAnswer;
    if (due.kind === "unpin") {
      answer = await this.#deps.unpin(row.pin.kind, row.pin.key);
    } else {
      const before = due.before === null ? null : this.#rows.get(due.before)?.pin ?? null;
      if (due.before !== null && before === null) return;
      answer = await this.#deps.move(row.pin.kind, row.pin.key,
                                     before === null ? null : { kind: before.kind, key: before.key });
    }
    if (!this.started) return;
    if (!answer.ok) {
      this.#deps.toast(answer.text);
      return;
    }
    await this.#untilLanded(act.id, due);
    if (!this.started) return;
    if (due.kind !== "move") return;
    const position = this.#order.indexOf(row);
    if (position >= 0) this.#live.textContent = placeWords(this.#name(row), position, this.#order.length);
    if (row.item.contains(document.activeElement)) row.item.scrollIntoView({ block: "nearest" });
  }

  /** Resolves when the rows show `due` for `id`, the section stops, or `LAND_MS` passes. */
  #untilLanded(id: string, due: DueAct): Promise<void> {
    if (!this.started || actLanded(this.#order.map((item) => item.id), id, due)) return Promise.resolve();
    return new Promise((resolve) => {
      let timer: ReturnType<typeof setTimeout>;
      let onTake: () => void;
      const finish = (): void => {
        clearTimeout(timer);
        if (this.#landWait === onTake) this.#landWait = null;
        resolve();
      };
      onTake = (): void => {
        if (!this.started || actLanded(this.#order.map((item) => item.id), id, due)) finish();
      };
      timer = setTimeout(finish, LAND_MS);
      this.#landWait = onTake;
    });
  }

  #onKey(row: Row, event: KeyboardEvent): void {
    if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    event.preventDefault();
    event.stopPropagation();
    this.#enqueue({ kind: "step", id: row.id, by: event.key === "ArrowUp" ? -1 : 1 });
  }

  #onPress(row: Row, event: PointerEvent): void {
    if (event.button !== 0 || (event.pointerType !== "mouse" && event.pointerType !== "pen")) return;
    if (row.remove !== null && event.composedPath().includes(row.remove)) return;
    this.#drag = { row, x: event.clientX, y: event.clientY, dragging: false, cancelled: false, gap: -1 };
    addEventListener("pointermove", this.#onMove, true);
    addEventListener("pointerup", this.#onUp, true);
    addEventListener("pointercancel", this.#onCancel, true);
    addEventListener("keydown", this.#onDragKey, true);
  }

  #onMove = (event: PointerEvent): void => {
    const drag = this.#drag;
    if (drag === null || drag.cancelled) return;
    if (!drag.dragging) {
      if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < DRAG_PX) return;
      drag.dragging = true;
      drag.row.item.dataset.dragged = "";
      this.element.dataset.dragging = "";
      getSelection()?.removeAllRanges();
    }
    event.preventDefault();
    const shown = this.#order.filter((row) => !row.item.hidden);
    const boxes = shown.map((row) => row.item.getBoundingClientRect());
    drag.gap = gapAt(boxes, event.clientY);
    const list = this.#list.getBoundingClientRect();
    const edge = drag.gap < boxes.length ? boxes[drag.gap].top : (boxes[boxes.length - 1]?.bottom ?? list.top);
    this.#line.hidden = false;
    this.#line.style.setProperty("top", `${edge - this.#body.getBoundingClientRect().top - 1}px`);
  };

  #onUp = (event: PointerEvent): void => {
    const drag = this.#drag;
    this.#endDrag();
    if (drag === null || !drag.dragging) return;
    if (event.composedPath().includes(this.#list)) {
      this.#swallowClick = true;
      setTimeout(() => { this.#swallowClick = false; }, 0);
    }
    if (drag.cancelled) return;
    const ids = this.#order.map((row) => row.id);
    const move = dropMove(ids, ids.indexOf(drag.row.id), drag.gap);
    if (move !== null) this.#enqueue({ kind: "drop", id: drag.row.id, before: move.before });
  };

  #onCancel = (): void => this.#endDrag();

  #onDragKey = (event: KeyboardEvent): void => {
    const drag = this.#drag;
    if (event.key !== "Escape" || drag === null || drag.cancelled) return;
    if (!drag.dragging) {
      this.#endDrag();
      return;
    }
    // The drag is the top-most thing: its Escape cancels it and closes nothing under it.
    event.preventDefault();
    event.stopImmediatePropagation();
    drag.cancelled = true;
    this.#clearDragLine();
  };

  #clearDragLine(): void {
    if (this.#drag !== null) delete this.#drag.row.item.dataset.dragged;
    delete this.element.dataset.dragging;
    this.#line.hidden = true;
  }

  #endDrag(): void {
    this.#clearDragLine();
    this.#drag = null;
    removeEventListener("pointermove", this.#onMove, true);
    removeEventListener("pointerup", this.#onUp, true);
    removeEventListener("pointercancel", this.#onCancel, true);
    removeEventListener("keydown", this.#onDragKey, true);
  }

  #openFinder(): void {
    if (this.#finder !== null || this.#add === null) return;
    const add = this.#add;
    this.#finder = new Finder({
      kinds: this.#deps.kinds(),
      anchor: add,
      isPinned: (kind, key) => this.#all.some((item) => item.kind === kind && item.key === key),
      place: this.#deps.place,
      clock: this.#deps.clock(READING_AFTER_MS),
      onPick: (kind, item) => void this.#pinFound(kind, item),
      onClose: (focus) => this.#closeFinder(focus),
    });
    this.element.append(this.#finder.element);
    this.#finder.opened();
  }

  #closeFinder(focus: boolean): void {
    const finder = this.#finder;
    if (finder === null) return;
    this.#finder = null;
    finder.close();
    if (focus) this.#add?.focus();
  }

  async #pinFound(kind: string, item: FindItem): Promise<void> {
    const label = pinLabel(item.label);
    const answer = await this.#deps.pin(kind, item.key, label);
    if (!answer.ok) {
      this.#deps.toast(answer.text);
      return;
    }
    this.#deps.toast(`Pinned ${label}.`, { label: "Undo", run: () => {
      void this.#deps.unpin(kind, item.key).then((undone) => {
        if (!undone.ok) this.#deps.toast(undone.text);
      });
    } });
    this.#closeFinder(true);
  }
}

interface FinderDeps {
  kinds: PinKind[];
  anchor: HTMLElement;
  isPinned(kind: string, key: string): boolean;
  place: PinnedDeps["place"];
  clock: Clock;
  onPick(kind: string, item: FindItem): void;
  onClose(focus: boolean): void;
}

/** One kind in the finder: its hidden component and what it answered. */
interface Asked {
  kind: PinKind;
  host: HTMLElement;
  element: Element | null;
  answer: FindAnswer | null;
}

let finders = 0;

/** The finder `Pin` opens: a field over one group of things per kind. */
class Finder {
  readonly element = document.createElement("moxi-ui-popover") as HTMLElement & { anchor: Element | null };
  #deps: FinderDeps;
  #field = el("input", undefined, "moxi-finder-field");
  #list = el("div", undefined, "moxi-finder-list");
  #holder = el("div");
  #asked: Asked[] = [];
  #typed = "";
  #timer: ReturnType<typeof setTimeout> | undefined;
  /** The options shown, in order, each with its kind and its element's id. */
  #options: Array<{ kind: string; item: FindItem; id: string }> = [];
  #active = -1;
  /** Whether the arrows chose the option since the text last changed; until they do, the
   * first option is the one chosen. */
  #walked = false;
  #prefix: string;

  constructor(deps: FinderDeps) {
    this.#deps = deps;
    finders += 1;
    this.#prefix = `moxi-finder-${finders}`;
    this.element.setAttribute("label", "Pin something");
    this.element.classList.add("moxi-finder");
    this.element.style.setProperty("--moxi-popover-width", "340px");
    this.#field.type = "text";
    this.#field.autocomplete = "off";
    this.#field.spellcheck = false;
    this.#field.setAttribute("role", "combobox");
    this.#field.setAttribute("aria-label", "Find something to pin");
    this.#field.setAttribute("aria-autocomplete", "list");
    this.#field.setAttribute("aria-expanded", "true");
    this.#list.id = `${this.#prefix}-list`;
    this.#list.setAttribute("role", "listbox");
    this.#list.setAttribute("aria-label", "Things to pin");
    this.#field.setAttribute("aria-controls", this.#list.id);
    this.#field.addEventListener("input", () => this.#onInput());
    this.#field.addEventListener("keydown", (event) => this.#onKey(event));
    this.#holder.hidden = true;
    this.#list.addEventListener("mousedown", (event) => event.preventDefault());
    const hint = el("p", "Enter pins, Esc closes.", "moxi-finder-hint");
    this.element.append(this.#field, this.#list, hint, this.#holder);
    this.element.addEventListener("moxi-popover-close", (event) => {
      event.stopPropagation();
      const reason = (event as CustomEvent).detail?.reason;
      deps.onClose(reason === "escape");
    });
  }

  /** In the document now: places each kind's component, hangs from `Pin` and takes the
   * focus. */
  opened(): void {
    this.element.anchor = this.#deps.anchor;
    this.#deps.clock.start(() => this.draw());
    this.kindsChanged(this.#deps.kinds);
    this.#field.focus();
  }

  /** Asks each kind in `kinds` once, and lets go of one no longer announced. */
  kindsChanged(kinds: PinKind[]): void {
    const wanted = new Set(kinds.map((kind) => `${kind.module}.${kind.name}.${kind.kind}`));
    this.#asked = this.#asked.filter((asked) => {
      if (wanted.has(`${asked.kind.module}.${asked.kind.name}.${asked.kind.kind}`)) return true;
      asked.host.remove();
      return false;
    });
    for (const kind of kinds) {
      if (this.#asked.some((asked) => asked.kind.kind === kind.kind)) continue;
      const host = el("div");
      const asked: Asked = { kind, host, element: null, answer: null };
      host.addEventListener(OPTIONS_EVENT, (event) => {
        event.stopPropagation();
        asked.answer = readOptions((event as CustomEvent).detail);
        this.draw();
      });
      this.#holder.append(host);
      this.#asked.push(asked);
      void this.#deps.place(host, kind.module, kind.name, { find: this.#typed }).then((placed) => {
        if (placed === null) return;
        if (!host.isConnected) {
          placed.remove();
          return;
        }
        asked.element = placed;
        if (placed.getAttribute("find") !== this.#typed) placed.setAttribute("find", this.#typed);
      }, () => {
        // A kind whose component could not be placed keeps saying `Reading…`.
      });
    }
    this.#asked.sort((a, b) => kinds.findIndex((kind) => kind.kind === a.kind.kind)
                               - kinds.findIndex((kind) => kind.kind === b.kind.kind));
    this.draw();
  }

  close(): void {
    clearTimeout(this.#timer);
    this.#deps.clock.stop();
    for (const asked of this.#asked) asked.host.remove();
    this.#asked = [];
    this.element.remove();
  }

  #onInput(): void {
    this.#typed = this.#field.value;
    // What is typed chooses the first option anew.
    this.#walked = false;
    this.draw();
    clearTimeout(this.#timer);
    this.#timer = setTimeout(() => {
      for (const asked of this.#asked) asked.element?.setAttribute("find", this.#typed);
    }, FIND_AFTER_MS);
  }

  #onKey(event: KeyboardEvent): void {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const step = optionStep(this.#active, this.#options.length, event.key);
    if (step !== null) {
      event.preventDefault();
      this.#walked = true;
      this.#setActive(step);
      return;
    }
    if (event.key !== "Enter") return;
    event.preventDefault();
    this.#pick(this.#active);
  }

  #pick(at: number): void {
    const option = this.#options[at];
    if (option === undefined || this.#deps.isPinned(option.kind, option.item.key)) return;
    this.#deps.onPick(option.kind, option.item);
  }

  #setActive(at: number): void {
    this.#active = at;
    const id = this.#options[at]?.id ?? "";
    for (const node of this.#list.querySelectorAll<HTMLElement>("[role=option]")) {
      node.setAttribute("aria-selected", String(node.id === id));
    }
    if (id === "") this.#field.removeAttribute("aria-activedescendant");
    else {
      this.#field.setAttribute("aria-activedescendant", id);
      this.#list.querySelector(`#${CSS.escape(id)}`)?.scrollIntoView({ block: "nearest" });
    }
  }

  /** Draws each kind's group for the text typed. */
  draw(): void {
    const was = this.#walked ? this.#options[this.#active] : undefined;
    const waited = this.#deps.clock.waitedMs() >= READING_AFTER_MS;
    this.#options = [];
    const groups = this.#asked.map((asked, at) => {
      const group = el("div", undefined, "moxi-finder-group");
      group.setAttribute("role", "group");
      const head = el("div", undefined, "moxi-finder-head");
      head.id = `${this.#prefix}-g${at}`;
      if (asked.kind.icon !== "") head.append(glyph(asked.kind.icon));
      head.append(el("span", asked.kind.title));
      group.setAttribute("aria-labelledby", head.id);
      group.append(head);
      const answer = asked.answer;
      if (answer === null) {
        if (waited) group.append(el("p", "Reading…", "moxi-finder-note"));
        return group;
      }
      if (answer.error !== "") {
        group.append(el("p", answer.error, "moxi-finder-note"));
        return group;
      }
      const lines = findLines(answer.items, this.#typed);
      if (lines.shown.length === 0) group.append(el("p", "Nothing found.", "moxi-finder-note"));
      for (const item of lines.shown) group.append(this.#option(asked.kind.kind, item));
      if (lines.more > 0) group.append(el("p", moreLine(lines.more), "moxi-finder-note"));
      return group;
    });
    this.#list.replaceChildren(...groups);
    const again = was === undefined ? -1
      : this.#options.findIndex((option) => option.kind === was.kind && option.item.key === was.item.key);
    this.#setActive(again >= 0 ? again : this.#options.length > 0 ? 0 : -1);
  }

  #option(kind: string, item: FindItem): HTMLElement {
    const at = this.#options.length;
    const id = `${this.#prefix}-o${at}`;
    this.#options.push({ kind, item, id });
    const pinned = this.#deps.isPinned(kind, item.key);
    const node = el("div", undefined, "moxi-finder-option");
    node.id = id;
    node.setAttribute("role", "option");
    node.setAttribute("aria-selected", "false");
    if (pinned) node.setAttribute("aria-disabled", "true");
    if (item.mark !== "") {
      const mark = document.createElement("moxi-ui-mark");
      mark.setAttribute("plain", "");
      mark.setAttribute("state", item.mark);
      node.append(mark);
    }
    const words = el("span", undefined, "moxi-finder-words");
    words.append(el("span", item.label, "moxi-finder-label"));
    if (item.words !== "") words.append(" ", el("span", item.words, "moxi-finder-fact"));
    if (item.harness !== "") {
      const chip = document.createElement("moxi-ui-harness");
      chip.setAttribute("name", item.harness);
      words.append(" ", chip);
    }
    node.append(words);
    if (pinned) node.append(el("span", "Pinned", "moxi-finder-pinned"));
    node.addEventListener("click", () => {
      this.#setActive(at);
      this.#pick(at);
    });
    return node;
  }
}

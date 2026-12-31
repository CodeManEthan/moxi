// The push channel's browser side: one stream per browser, however many shell tabs it has.
//
// Every tab asks the Web Lock `moxi-ui-push`; the tab that holds it is the leader and
// holds the one `GET /m/ui/api/push?topics=...` stream. Every tab sends its topic set and
// whether it is visible on the BroadcastChannel `moxi-ui-push`. The leader asks for the
// union, reopens the stream 50 ms after the union last changed, and passes each event to
// every tab. It closes the stream after 10 s with no visible tab and opens it again when
// one is shown. A page that leaves, or goes into the back-forward cache, never leads while
// it is away: a leader closes its stream and gives up the lock, which goes to another tab
// that asks every tab for its topics and opens the stream, and a tab still waiting for the
// lock withdraws its request. A page shown again from the cache asks for the lock again, as
// a new tab does. Every topic carries state (its first event is
// its current value, each later one replaces it), so a reopen or a new leader loses
// nothing.

import { SseParser } from "./sse.ts";

export const CHANNEL = "moxi-ui-push";
export const LOCK = "moxi-ui-push";
/** Each tab holds a lock of this prefix and its id while it lives, so the leader can drop
 * the topics of a tab that went away without saying so. */
export const TAB_LOCK = "moxi-ui-tab-";
export const PUSH_URL = "/m/ui/api/push";
export const REOPEN_MS = 50;
export const HIDDEN_MS = 10_000;
/** The waits before each reconnect after a failure, the last one repeated. */
export const BACKOFF_MS = [1_000, 2_000, 5_000, 10_000, 30_000];
/** The wait after the shell's `busy` when it names none. */
export const BUSY_MS = 5_000;
/** A stream that brings nothing for this long is taken as dead; the shell sends a
 * heartbeat every 20 s. */
export const STALL_MS = 45_000;
/** The event the shell adds for each module's upstream: `{module, state, detail}`. */
export const STATE_EVENT = "moxi.state";
const PRUNE_MS = 5_000;

/** How a stream ended. A status ending's `oldKey` is true when the refusal answered a
 * key that is no longer the stored one: another sign-in stored a new key while the
 * stream was being opened. On the phone its `ended` says whether the refusal ends the
 * session (`endsSession`); at the desk it is absent and every 403 does. */
export type Ending =
  | { kind: "closed" }
  | { kind: "network" }
  | { kind: "stalled" }
  | { kind: "status"; status: number; error: string | null; retryAfter: number | null; oldKey?: boolean;
      ended?: boolean };

export interface StreamHandlers {
  event(name: string, raw: string): void;
  end(ending: Ending): void;
}

/** Opens one stream for `topics`. After `close()` no handler is called. */
export type Opener = (topics: readonly string[], handlers: StreamHandlers) => { close(): void };

export interface Clock {
  set(fn: () => void, ms: number): unknown;
  clear(handle: unknown): void;
}

export const realClock: Clock = {
  set: (fn, ms) => setTimeout(fn, ms),
  clear: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
};

/** One module's upstream state, as the shell reports it. */
export interface UpstreamState {
  module: string;
  state: "up" | "starting" | "down";
  detail: string | null;
}

/** `raw` as an UpstreamState, or null when it is not one. */
export function upstreamState(raw: string): UpstreamState | null {
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null) return null;
  const { module, state, detail } = value as Record<string, unknown>;
  if (typeof module !== "string" || !["up", "starting", "down"].includes(state as string)) return null;
  return { module, state: state as UpstreamState["state"], detail: typeof detail === "string" ? detail : null };
}

// --- the leader -------------------------------------------------------------------------

export interface LeaderHooks {
  open: Opener;
  clock: Clock;
  /** An event for every tab, this one included. */
  deliver(name: string, raw: string): void;
  /** The last values a tab asked for, sent to that tab alone. */
  replay(tab: string, events: Array<[string, string]>): void;
  /** The shell refused the session: no stream until `reset()`. */
  signedOut(): void;
}

interface Tab {
  topics: Set<string>;
  visible: boolean;
}

/** The leader's state: the tabs, the union of their topics, and the one stream. It does
 * no I/O of its own; `hooks` open the stream and reach the tabs. */
export class Leader {
  private tabs = new Map<string, Tab>();
  private stream: { key: string; token: object; handle: { close(): void } | null } | null = null;
  private values = new Map<string, string>();
  private reopenTimer: unknown = null;
  private hiddenTimer: unknown = null;
  private retryTimer: unknown = null;
  private dormant = false;
  private refused: string | null = null;
  private failures = 0;
  private out = false;
  private away = false;
  private stopped = false;

  private hooks: LeaderHooks;

  constructor(hooks: LeaderHooks) {
    this.hooks = hooks;
  }

  /** Whether a stream is open or being opened, and for which topics. */
  get open(): string | null {
    return this.stream?.key ?? null;
  }

  tabIds(): string[] {
    return [...this.tabs.keys()];
  }

  /** A tab's topic set and visibility, sent whenever either changes. The tab gets the
   * last value of each of its topics at once. */
  setTab(id: string, topics: readonly string[], visible: boolean): void {
    const before = this.key();
    const set = new Set(topics);
    this.tabs.set(id, { topics: set, visible });
    const events: Array<[string, string]> = [];
    for (const [name, raw] of this.values) {
      if (set.has(name) || name.startsWith(`${STATE_EVENT} `)) {
        events.push([name.startsWith(`${STATE_EVENT} `) ? STATE_EVENT : name, raw]);
      }
    }
    if (events.length) this.hooks.replay(id, events);
    this.visibility();
    if (this.key() !== before) this.schedule();
  }

  dropTab(id: string): void {
    if (!this.tabs.delete(id)) return;
    this.visibility();
    this.schedule();
  }

  /** Sign-in again, or a new key: open the stream again at once, with the new key. A
   * stream open or being opened was sent with the key before, so it is closed. */
  reset(): void {
    this.out = false;
    this.refused = null;
    this.failures = 0;
    this.clear("retryTimer");
    this.closeStream();
    this.reconcile();
  }

  /** The page is going away, or into the back-forward cache, and this leader holds no
   * lock to give up: close the stream now and open none until `back()`. Firefox can keep a
   * stream open past its page's end when the page opened it after its own navigation
   * began, so the leader closes it itself. */
  leave(): void {
    this.away = true;
    this.reconcile();
  }

  /** The page is shown again from the back-forward cache. */
  back(): void {
    this.away = false;
    this.reconcile();
  }

  /** Close the stream and every timer for good. */
  stop(): void {
    this.stopped = true;
    for (const name of ["reopenTimer", "hiddenTimer", "retryTimer"] as const) this.clear(name);
    this.closeStream();
  }

  /** The union of every tab's topics, sorted and comma-joined. */
  key(): string {
    const all = new Set<string>();
    for (const tab of this.tabs.values()) for (const topic of tab.topics) all.add(topic);
    return [...all].sort().join(",");
  }

  private clear(name: "reopenTimer" | "hiddenTimer" | "retryTimer"): void {
    if (this[name] !== null) this.hooks.clock.clear(this[name]);
    this[name] = null;
  }

  private visibility(): void {
    const shown = [...this.tabs.values()].some((tab) => tab.visible);
    if (shown) {
      this.clear("hiddenTimer");
      if (this.dormant) {
        this.dormant = false;
        this.schedule();
      }
    } else if (this.hiddenTimer === null && !this.dormant) {
      this.hiddenTimer = this.hooks.clock.set(() => {
        this.hiddenTimer = null;
        this.dormant = true;
        this.reconcile();
      }, HIDDEN_MS);
    }
  }

  private schedule(): void {
    this.clear("reopenTimer");
    this.reopenTimer = this.hooks.clock.set(() => {
      this.reopenTimer = null;
      this.reconcile();
    }, REOPEN_MS);
  }

  private closeStream(): void {
    const stream = this.stream;
    this.stream = null;
    stream?.handle?.close();
  }

  private reconcile(): void {
    const key = this.key();
    const want = !this.stopped && !this.out && !this.away && !this.dormant && key !== ""
      && key !== this.refused;
    if (this.stream !== null && (!want || this.stream.key !== key)) this.closeStream();
    if (!want || this.stream !== null || this.retryTimer !== null) return;
    const topics = new Set(key.split(","));
    for (const name of [...this.values.keys()]) {
      if (!name.startsWith(`${STATE_EVENT} `) && !topics.has(name)) this.values.delete(name);
    }
    const token = {};
    const stream: { key: string; token: object; handle: { close(): void } | null } = { key, token, handle: null };
    this.stream = stream;
    const mine = () => this.stream?.token === token;
    const handle = this.hooks.open([...topics], {
      event: (name, raw) => {
        if (!mine()) return;
        this.failures = 0;
        if (name === STATE_EVENT) {
          const state = upstreamState(raw);
          if (state === null) return;
          this.values.set(`${STATE_EVENT} ${state.module}`, raw);
        } else {
          this.values.set(name, raw);
        }
        this.hooks.deliver(name, raw);
      },
      end: (ending) => {
        if (!mine()) return;
        this.stream = null;
        this.ended(key, ending);
      },
    });
    if (mine()) stream.handle = handle;
    else handle.close();
  }

  private ended(key: string, ending: Ending): void {
    let wait: number;
    if (ending.kind === "status" && ending.status === 403 && ending.oldKey === true) {
      // The key it refused was replaced while it was out: open it again with the new one.
      this.reconcile();
      return;
    }
    if (ending.kind === "status" && ending.status === 403 && ending.ended !== false) {
      this.out = true;
      this.hooks.signedOut();
      return;
    }
    if (ending.kind === "status" && ending.status === 400) {
      // A client bug, which a retry would only repeat: wait for the union to change.
      console.error(`moxi: the shell refused the push topics ${key}: ${ending.error ?? "400"}`);
      this.refused = key;
      return;
    }
    if (ending.kind === "status" && ending.status === 503 && ending.error === "busy") {
      wait = (ending.retryAfter ?? BUSY_MS / 1000) * 1000;
    } else {
      wait = BACKOFF_MS[Math.min(this.failures, BACKOFF_MS.length - 1)];
      this.failures += 1;
    }
    this.retryTimer = this.hooks.clock.set(() => {
      this.retryTimer = null;
      this.reconcile();
    }, wait);
  }
}

// --- one tab's subscriptions ------------------------------------------------------------

type Listener = { fn: (data: any) => void };

/** One tab's subscribers, by full topic name, and the last value each topic had. */
export class Hub {
  private subs = new Map<string, Set<Listener>>();
  private last = new Map<string, string>();
  private states = new Map<string, UpstreamState>();
  private stateFns = new Set<(state: UpstreamState) => void>();

  private changed: () => void;

  /** `changed` runs when the set of topics this tab asks for changes. */
  constructor(changed: () => void) {
    this.changed = changed;
  }

  add(name: string, fn: (data: any) => void): () => void {
    let set = this.subs.get(name);
    const fresh = set === undefined;
    if (set === undefined) {
      set = new Set();
      this.subs.set(name, set);
    }
    const listener: Listener = { fn };
    set.add(listener);
    const raw = this.last.get(name);
    if (raw !== undefined) {
      const data = JSON.parse(raw);
      queueMicrotask(() => {
        if (set.has(listener)) call(listener.fn, data);
      });
    }
    if (fresh) this.changed();
    return () => {
      if (!set.delete(listener) || set.size > 0 || this.subs.get(name) !== set) return;
      this.subs.delete(name);
      this.last.delete(name);
      this.changed();
    };
  }

  /** Every topic some subscriber of this tab asks for, sorted. */
  topics(): string[] {
    return [...this.subs.keys()].sort();
  }

  /** An event from the stream: each subscriber of its topic gets the parsed value,
   * unless it is the value they last got. */
  deliver(name: string, raw: string): void {
    if (name === STATE_EVENT) {
      const state = upstreamState(raw);
      if (state === null) return;
      this.states.set(state.module, state);
      for (const fn of [...this.stateFns]) call(fn, state);
      return;
    }
    const set = this.subs.get(name);
    if (set === undefined || this.last.get(name) === raw) return;
    let data: unknown;
    try {
      data = JSON.parse(raw);
    } catch {
      return;
    }
    this.last.set(name, raw);
    for (const listener of [...set]) call(listener.fn, data);
  }

  state(module: string): UpstreamState | null {
    return this.states.get(module) ?? null;
  }

  onState(fn: (state: UpstreamState) => void): () => void {
    this.stateFns.add(fn);
    return () => this.stateFns.delete(fn);
  }
}

function call<T>(fn: (value: T) => void, value: T): void {
  try {
    fn(value);
  } catch (err) {
    console.error(err);
  }
}

// --- the stream -------------------------------------------------------------------------

/** Whether a request sent with key `sent` was sent with an old key: a different key is
 * stored now. A key removed since counts as current, so its refusal still signs out. */
export function isOldKey(sent: string, stored: string | null): boolean {
  return stored !== null && stored !== "" && stored !== sent;
}

/** The header the gateway's refusal of a session carries, `Moxi-Refused: session`; the
 * gateway takes it out of every other answer, so only that refusal has it. */
export const REFUSED_HEADER = "Moxi-Refused";

/** Whether `headers` carry the gateway's mark of a refused session. */
export function refusalMarked(headers: { get(name: string): string | null }): boolean {
  return (headers.get(REFUSED_HEADER) ?? "").trim().toLowerCase() === "session";
}

/** What one refusal says, for `endsSession`. */
export interface Refusal {
  status: number;
  /** The answer had no body. */
  empty: boolean;
  /** It carries the gateway's mark (`refusalMarked`). */
  marked: boolean;
  /** The key the request was sent with; null for none. */
  sent: string | null;
  /** The key stored now. */
  stored: string | null;
}

/**
 * Whether an answer ends the browser's session: the one rule of `api`, `upload` and the
 * push stream. A refusal of a key replaced since it was sent (`isOldKey`) says nothing of
 * the session now. Otherwise, on the `phone`, only a 403 with the gateway's mark does: an
 * unmarked 403 is one refused read, and the page stays. At the desk an empty 403 does.
 * No key in this browser ends it too, before anything is sent; the callers say so
 * themselves.
 */
export function endsSession(phone: boolean, answer: Refusal): boolean {
  if (answer.status !== 403) return false;
  if (answer.sent !== null && isOldKey(answer.sent, answer.stored)) return false;
  return phone ? answer.marked : answer.empty;
}

/** An Opener that reads the push stream with fetch, sending the key `key()` gives. On the
 * `phone` a status ending says whether it ends the session (`ended`). */
export function fetchOpener(key: () => string | null, phone = false): Opener {
  return (topics, handlers) => {
    const abort = new AbortController();
    let closed = false;
    let stall: ReturnType<typeof setTimeout> | undefined;
    const finish = (ending: Ending) => {
      if (closed) return;
      closed = true;
      clearTimeout(stall);
      abort.abort();
      handlers.end(ending);
    };
    const alive = () => {
      clearTimeout(stall);
      stall = setTimeout(() => finish({ kind: "stalled" }), STALL_MS);
    };
    (async () => {
      const value = key();
      if (!value) {
        finish({ kind: "status", status: 403, error: null, retryAfter: null, ...(phone ? { ended: true } : {}) });
        return;
      }
      let answer: Response;
      try {
        alive();
        answer = await fetch(`${PUSH_URL}?topics=${topics.join(",")}`, {
          headers: { "X-Moxi-Key": value, Accept: "text/event-stream" },
          credentials: "same-origin",
          cache: "no-store",
          signal: abort.signal,
        });
      } catch {
        finish({ kind: "network" });
        return;
      }
      if (answer.status !== 200 || answer.body === null) {
        let error: string | null = null;
        try {
          const data = await answer.json();
          if (typeof data?.error === "string") error = data.error;
        } catch {
          // An empty or non-JSON refusal names no reason.
        }
        const after = Number.parseInt(answer.headers.get("Retry-After") ?? "", 10);
        const stored = key();
        const ended = endsSession(true, { status: answer.status, empty: true, marked: refusalMarked(answer.headers),
                                          sent: value, stored });
        finish({ kind: "status", status: answer.status, error,
                 retryAfter: Number.isFinite(after) && after >= 0 ? after : null,
                 oldKey: isOldKey(value, stored), ...(phone ? { ended } : {}) });
        return;
      }
      const parser = new SseParser();
      const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
      try {
        for (;;) {
          const { done, value: chunk } = await reader.read();
          if (closed) return;
          if (done) break;
          alive();
          for (const event of parser.feed(chunk)) {
            if (closed) return;
            handlers.event(event.event, event.data);
          }
        }
      } catch {
        finish({ kind: "network" });
        return;
      }
      finish({ kind: "closed" });
    })();
    return {
      close() {
        if (closed) return;
        closed = true;
        clearTimeout(stall);
        abort.abort();
      },
    };
  };
}

// --- one tab ----------------------------------------------------------------------------

type Message =
  | { t: "tab"; tab: string; topics: string[]; visible: boolean }
  | { t: "bye"; tab: string }
  | { t: "ask" }
  | { t: "event"; name: string; raw: string; to?: string }
  | { t: "signedout" };

function newId(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
  }
}

/** This tab's side of the channel: its subscribers, and the leader while it holds the
 * lock. */
export class TabPush {
  readonly id = newId();
  readonly hub: Hub;
  private leader: Leader | null = null;
  private channel: BroadcastChannel | null = null;
  private opener: Opener;
  private onSignedOut: () => void;
  /** Ends this tab's hold on the leader lock; null while it holds none. */
  private release: (() => void) | null = null;
  private pruneTimer: ReturnType<typeof setInterval> | null = null;
  /** The page has left: it is gone, or kept in the back-forward cache. */
  private away = false;
  /** This tab's request for the leader lock, waiting or granted; aborting it withdraws a
   * request still waiting. Null while it has none. */
  private election: AbortController | null = null;
  /** This tab withdrew from the election as its page left. */
  private resigned = false;

  constructor(opener: Opener, onSignedOut: () => void) {
    this.opener = opener;
    this.onSignedOut = onSignedOut;
    this.hub = new Hub(() => this.announce());
  }

  start(): void {
    if (typeof BroadcastChannel === "function") {
      this.channel = new BroadcastChannel(CHANNEL);
      this.channel.onmessage = (event) => this.receive(event.data);
    }
    document.addEventListener("visibilitychange", () => this.announce());
    // A page that leaves says so, so the leader drops its topics at once, and says nothing
    // more while it is away. It neither holds nor takes the leader lock while it is gone or
    // kept in the back-forward cache: a leader closes its stream and gives up its lock, so
    // another tab leads, and a tab waiting for the lock withdraws its request. One that
    // leads with no lock closes its stream. A page shown again from the cache asks for the
    // lock again, or opens its stream again, and says its topics.
    addEventListener("pagehide", () => {
      this.away = true;
      if (this.leader === null) this.post({ t: "bye", tab: this.id });
      if (this.election !== null) this.resign();
      else this.leader?.leave();
    });
    addEventListener("pageshow", (event) => {
      if (!event.persisted) return;
      this.away = false;
      if (this.resigned) {
        this.resigned = false;
        this.elect();
      } else {
        this.leader?.back();
      }
      this.announce();
    });
    const locks = navigator.locks;
    if (locks === undefined || this.channel === null) {
      // Without both, this tab holds a stream of its own.
      this.lead();
    } else {
      void locks.request(`${TAB_LOCK}${this.id}`, () => new Promise(() => {}));
      this.elect();
    }
    this.announce();
  }

  /** A new key was stored, by a sign-in in this browser: try again. */
  reset(): void {
    this.leader?.reset();
  }

  /** Ask for the leader lock, and lead once this tab holds it. A grant that comes while
   * the page is away, or for a request withdrawn since, gives the lock up at once. */
  private elect(): void {
    const election = new AbortController();
    this.election = election;
    navigator.locks.request(LOCK, { signal: election.signal }, () => {
      if (this.away || this.election !== election) return undefined;
      this.lead();
      return new Promise<void>((resolve) => {
        this.release = resolve;
      });
    }).catch(() => {
      // A withdrawn request ends with an AbortError; the tab asks again when it is back.
    });
  }

  /** Leave the election: withdraw a request still waiting, or give up the lock held,
   * closing the stream and stopping every timer, so another tab leads. */
  private resign(): void {
    this.election?.abort();
    this.election = null;
    this.resigned = true;
    if (this.release === null) return;
    this.leader?.stop();
    this.leader = null;
    if (this.pruneTimer !== null) clearInterval(this.pruneTimer);
    this.pruneTimer = null;
    this.release();
    this.release = null;
  }

  private lead(): void {
    this.leader = new Leader({
      open: this.opener,
      clock: realClock,
      deliver: (name, raw) => {
        this.hub.deliver(name, raw);
        this.post({ t: "event", name, raw });
      },
      replay: (tab, events) => {
        for (const [name, raw] of events) {
          if (tab === this.id) this.hub.deliver(name, raw);
          else this.post({ t: "event", name, raw, to: tab });
        }
      },
      signedOut: () => {
        this.onSignedOut();
        this.post({ t: "signedout" });
      },
    });
    this.post({ t: "ask" });
    this.announce();
    if (navigator.locks !== undefined) this.pruneTimer = setInterval(() => void this.prune(), PRUNE_MS);
  }

  private async prune(): Promise<void> {
    const leader = this.leader;
    if (leader === null) return;
    const seen = await navigator.locks.query();
    const live = new Set([...(seen.held ?? []), ...(seen.pending ?? [])].map((lock) => lock.name));
    for (const tab of leader.tabIds()) {
      if (tab !== this.id && !live.has(`${TAB_LOCK}${tab}`)) leader.dropTab(tab);
    }
  }

  private announce(): void {
    if (this.away) return;
    const topics = this.hub.topics();
    const visible = document.visibilityState === "visible";
    if (this.leader !== null) this.leader.setTab(this.id, topics, visible);
    else this.post({ t: "tab", tab: this.id, topics, visible });
  }

  private post(message: Message): void {
    try {
      this.channel?.postMessage(message);
    } catch {
      // A closing channel drops the message; the leader's prune catches up.
    }
  }

  private receive(message: Message): void {
    if (typeof message !== "object" || message === null) return;
    switch (message.t) {
      case "tab":
        if (typeof message.tab === "string" && Array.isArray(message.topics)) {
          this.leader?.setTab(message.tab, message.topics.filter((t) => typeof t === "string"),
                              message.visible === true);
        }
        break;
      case "bye":
        if (typeof message.tab === "string") this.leader?.dropTab(message.tab);
        break;
      case "ask":
        this.announce();
        break;
      case "event":
        if (typeof message.name === "string" && typeof message.raw === "string"
            && (message.to === undefined || message.to === this.id)) {
          this.hub.deliver(message.name, message.raw);
        }
        break;
      case "signedout":
        this.onSignedOut();
        break;
    }
  }
}

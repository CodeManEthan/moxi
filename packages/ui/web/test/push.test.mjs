import assert from "node:assert/strict";
import test from "node:test";

import { BACKOFF_MS, endsSession, fetchOpener, HIDDEN_MS, Hub, isOldKey, Leader, REFUSED_HEADER, refusalMarked, REOPEN_MS } from "../src/push.ts";

class Clock {
  now = 0;
  timers = new Map();
  next = 1;
  set(fn, ms) {
    const id = this.next++;
    this.timers.set(id, { at: this.now + ms, fn });
    return id;
  }
  clear(id) {
    this.timers.delete(id);
  }
  advance(ms) {
    const end = this.now + ms;
    for (;;) {
      const due = [...this.timers].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      this.timers.delete(due[0]);
      this.now = due[1].at;
      due[1].fn();
    }
    this.now = end;
  }
}

function setup() {
  const clock = new Clock();
  const streams = [];
  const delivered = [];
  const replays = [];
  let out = 0;
  const leader = new Leader({
    clock,
    open: (topics, handlers) => {
      const stream = { topics: [...topics], closed: false, ended: false };
      // A stream that ends is over, as a real one is.
      stream.handlers = { event: handlers.event, end: (ending) => { stream.ended = true; handlers.end(ending); } };
      streams.push(stream);
      return { close: () => { stream.closed = true; } };
    },
    deliver: (name, raw) => delivered.push([name, raw]),
    replay: (tab, events) => replays.push([tab, events]),
    signedOut: () => { out += 1; },
  });
  const live = () => streams.filter((s) => !s.closed && !s.ended);
  return { clock, streams, live, delivered, replays, leader, out: () => out };
}

test("one stream for the union, opened 50 ms after the union last changed", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS - 10);
  t.leader.setTab("b", ["fixture.two", "fixture.one"], true);
  t.clock.advance(REOPEN_MS - 10);
  assert.equal(t.streams.length, 0);
  t.clock.advance(10);
  assert.deepEqual(t.streams.map((s) => s.topics), [["fixture.one", "fixture.two"]]);
  // Visibility alone does not reopen; a new topic does, once.
  t.leader.setTab("b", ["fixture.one", "fixture.two"], false);
  t.clock.advance(1000);
  assert.equal(t.streams.length, 1);
  t.leader.setTab("a", ["fixture.one", "ui.servers"], true);
  t.clock.advance(REOPEN_MS);
  assert.equal(t.live().length, 1);
  assert.deepEqual(t.live()[0].topics, ["fixture.one", "fixture.two", "ui.servers"]);
  assert.ok(t.streams[0].closed);
});

test("events go to every tab, and a joining tab gets the last values it asks for", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one", "fixture.two"], true);
  t.clock.advance(REOPEN_MS);
  const { handlers } = t.live()[0];
  handlers.event("fixture.one", "1");
  handlers.event("fixture.two", "2");
  handlers.event("moxi.state", JSON.stringify({ module: "fixture", state: "up", detail: null }));
  assert.equal(t.delivered.length, 3);
  t.leader.setTab("b", ["fixture.two"], true);
  assert.deepEqual(t.replays, [["b", [["fixture.two", "2"],
    ["moxi.state", JSON.stringify({ module: "fixture", state: "up", detail: null })]]]]);
  // The union did not change, so the stream stays.
  t.clock.advance(REOPEN_MS);
  assert.equal(t.streams.length, 1);
});

test("the stream closes after 10 s with no visible tab, and opens when one is shown", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  t.leader.setTab("a", ["fixture.one"], false);
  t.clock.advance(HIDDEN_MS - 1);
  assert.equal(t.live().length, 1);
  t.clock.advance(1);
  assert.equal(t.live().length, 0);
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  assert.equal(t.live().length, 1);
  assert.equal(t.streams.length, 2);
});

test("a tab shown again within 10 s keeps the stream", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  t.leader.setTab("a", ["fixture.one"], false);
  t.clock.advance(HIDDEN_MS / 2);
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(HIDDEN_MS * 2);
  assert.equal(t.streams.length, 1);
  assert.equal(t.live().length, 1);
});

test("reconnects back off 1, 2, 5, 10, then 30 s, and an event resets the wait", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  for (const wait of [...BACKOFF_MS, 30_000]) {
    t.live()[0].handlers.end({ kind: "network" });
    const count = t.streams.length;
    t.clock.advance(wait - 1);
    assert.equal(t.streams.length, count, `no reopen before ${wait} ms`);
    t.clock.advance(1);
    assert.equal(t.streams.length, count + 1, `a reopen at ${wait} ms`);
  }
  t.live()[0].handlers.event("fixture.one", "1");
  t.live()[0].handlers.end({ kind: "closed" });
  t.clock.advance(BACKOFF_MS[0]);
  assert.equal(t.live().length, 1);
});

test("busy waits its Retry-After; a 400 waits for the union to change; a 403 signs out", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  t.live()[0].handlers.end({ kind: "status", status: 503, error: "busy", retryAfter: 5 });
  t.clock.advance(4999);
  assert.equal(t.live().length, 0);
  t.clock.advance(1);
  assert.equal(t.live().length, 1);

  const logged = [];
  const error = console.error;
  console.error = (...args) => logged.push(args.join(" "));
  try {
    t.live()[0].handlers.end({ kind: "status", status: 400, error: "bad: topics", retryAfter: null });
  } finally {
    console.error = error;
  }
  assert.match(logged[0], /refused the push topics fixture.one/);
  t.clock.advance(120_000);
  assert.equal(t.live().length, 0);
  t.leader.setTab("a", ["fixture.two"], true);
  t.clock.advance(REOPEN_MS);
  assert.deepEqual(t.live()[0].topics, ["fixture.two"]);

  t.live()[0].handlers.end({ kind: "status", status: 403, error: null, retryAfter: null });
  assert.equal(t.out(), 1);
  t.clock.advance(120_000);
  assert.equal(t.live().length, 0);
  t.leader.reset();
  assert.equal(t.live().length, 1);
});

test("a 403 for a key replaced since reopens the stream at once and doesn't sign out", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  t.live()[0].handlers.end({ kind: "status", status: 403, error: null, retryAfter: null, oldKey: true });
  assert.equal(t.out(), 0);
  assert.equal(t.streams.length, 2);
  assert.equal(t.live().length, 1);
  // The new stream's 403 for the key stored now signs out, as any 403 does.
  t.live()[0].handlers.end({ kind: "status", status: 403, error: null, retryAfter: null, oldKey: false });
  assert.equal(t.out(), 1);
  t.clock.advance(120_000);
  assert.equal(t.live().length, 0);
});

test("reset closes a stream sent with the key before and opens one at once", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  const old = t.live()[0];
  t.leader.reset();
  assert.ok(old.closed);
  assert.equal(t.live().length, 1);
  assert.notEqual(t.live()[0], old);
  // The old stream's refusal, landing after the reset, is dropped.
  old.handlers.end({ kind: "status", status: 403, error: null, retryAfter: null });
  assert.equal(t.out(), 0);
  assert.equal(t.live().length, 1);
});

test("a request was sent with an old key only when a different key is stored now", () => {
  assert.equal(isOldKey("bad", "good"), true);
  assert.equal(isOldKey("good", "good"), false);
  // A key removed since counts as current: its refusal still signs out.
  assert.equal(isOldKey("good", null), false);
  assert.equal(isOldKey("good", ""), false);
});

test("the stream's 403 says whether the key it sent was replaced while it was out", async () => {
  const fetchBefore = globalThis.fetch;
  try {
    for (const [replaced, oldKey] of [[true, true], [false, false]]) {
      let stored = "bad";
      globalThis.fetch = async (_url, init) => {
        assert.equal(init.headers["X-Moxi-Key"], "bad");
        if (replaced) stored = "good";
        return new Response("", { status: 403 });
      };
      const ending = await new Promise((resolve) => {
        fetchOpener(() => stored)(["fixture.one"], { event: () => {}, end: resolve });
      });
      assert.deepEqual(ending, { kind: "status", status: 403, error: null, retryAfter: null, oldKey });
    }
  } finally {
    globalThis.fetch = fetchBefore;
  }
});

test("a tab that leaves takes its topics with it; no topics, no stream", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.leader.setTab("b", ["fixture.two"], true);
  t.clock.advance(REOPEN_MS);
  t.leader.dropTab("b");
  t.clock.advance(REOPEN_MS);
  assert.deepEqual(t.live().map((s) => s.topics), [["fixture.one"]]);
  t.leader.setTab("a", [], true);
  t.clock.advance(REOPEN_MS);
  assert.equal(t.live().length, 0);
});

test("a leader whose page leaves closes its stream and opens none until it is back", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  t.leader.setTab("a", ["fixture.one", "fixture.two"], true);
  // The page leaves while a reopen is due: the open stream closes and none opens.
  t.leader.leave();
  assert.equal(t.live().length, 0);
  t.clock.advance(60_000);
  assert.equal(t.streams.length, 1);
  t.leader.back();
  assert.deepEqual(t.live().map((s) => s.topics), [["fixture.one", "fixture.two"]]);
});

test("events from a closed stream are dropped", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  const old = t.live()[0];
  t.leader.setTab("a", ["fixture.two"], true);
  t.clock.advance(REOPEN_MS);
  old.handlers.event("fixture.one", "late");
  old.handlers.end({ kind: "network" });
  assert.deepEqual(t.delivered, []);
  t.clock.advance(60_000);
  assert.equal(t.streams.length, 2);
});

test("the hub: current value to a late subscriber, no repeat of the same value", async () => {
  let changes = 0;
  const hub = new Hub(() => { changes += 1; });
  const got = [];
  const stop = hub.add("fixture.one", (v) => got.push(["first", v]));
  assert.equal(changes, 1);
  hub.deliver("fixture.one", '{"n":1}');
  hub.deliver("fixture.one", '{"n":1}');
  hub.deliver("fixture.two", '{"n":9}');
  const stopLate = hub.add("fixture.one", (v) => got.push(["late", v]));
  assert.equal(changes, 1);
  await Promise.resolve();
  hub.deliver("fixture.one", '{"n":2}');
  assert.deepEqual(got, [["first", { n: 1 }], ["late", { n: 1 }], ["first", { n: 2 }], ["late", { n: 2 }]]);
  stop();
  assert.equal(changes, 1);
  stopLate();
  assert.equal(changes, 2);
  assert.deepEqual(hub.topics(), []);
});

test("the hub passes each module's state to its watchers", () => {
  const hub = new Hub(() => {});
  const seen = [];
  hub.onState((s) => seen.push(s));
  hub.deliver("moxi.state", JSON.stringify({ module: "fixture", state: "down", detail: "not exported: x" }));
  hub.deliver("moxi.state", "not json");
  assert.deepEqual(seen, [{ module: "fixture", state: "down", detail: "not exported: x" }]);
  assert.equal(hub.state("fixture").state, "down");
  assert.equal(hub.state("other"), null);
});

// The one rule api, upload and the push stream share: which answer ends the session.
const ENDS = [
  // [what, answer, on the phone, at the desk]
  ["a marked 403", { status: 403, empty: true, marked: true, sent: "k", stored: "k" }, true, true],
  ["an unmarked empty 403", { status: 403, empty: true, marked: false, sent: "k", stored: "k" }, false, true],
  ["an unmarked 403 with a body", { status: 403, empty: false, marked: false, sent: "k", stored: "k" }, false, false],
  ["a marked 403 of a key replaced since", { status: 403, empty: true, marked: true, sent: "old", stored: "new" }, false, false],
  ["a marked 403 of a key removed since", { status: 403, empty: true, marked: true, sent: "k", stored: null }, true, true],
  ["a 401", { status: 401, empty: true, marked: true, sent: "k", stored: "k" }, false, false],
  ["a 200", { status: 200, empty: true, marked: false, sent: "k", stored: "k" }, false, false],
  ["a 503", { status: 503, empty: true, marked: false, sent: "k", stored: "k" }, false, false],
  ["no answer", { status: 0, empty: true, marked: false, sent: "k", stored: "k" }, false, false],
];

test("on the phone only a marked 403 of the key stored now ends the session; at the desk an empty 403 does", () => {
  for (const [what, answer, phone, desk] of ENDS) {
    assert.equal(endsSession(true, answer), phone, `phone: ${what}`);
    assert.equal(endsSession(false, answer), desk, `desk: ${what}`);
  }
});

test("the mark is the gateway's Moxi-Refused: session, read by its name", () => {
  assert.equal(REFUSED_HEADER, "Moxi-Refused");
  assert.equal(refusalMarked(new Headers({ "Moxi-Refused": "session" })), true);
  assert.equal(refusalMarked(new Headers({ "moxi-refused": "Session" })), true);
  assert.equal(refusalMarked(new Headers({ "Moxi-Refused": "other" })), false);
  assert.equal(refusalMarked(new Headers()), false);
});

test("on the phone the stream's refusal says whether it ends the session, by the shared rule", async () => {
  const fetchBefore = globalThis.fetch;
  try {
    for (const [what, answer, phone] of ENDS.filter(([, a]) => a.status !== 0 && a.status !== 200)) {
      let stored = answer.sent;
      globalThis.fetch = async () => {
        stored = answer.stored;
        return new Response(answer.empty ? "" : "{}", { status: answer.status,
          headers: answer.marked ? { "Moxi-Refused": "session" } : {} });
      };
      const ending = await new Promise((resolve) => {
        fetchOpener(() => stored, true)(["fixture.one"], { event: () => {}, end: resolve });
      });
      assert.equal(ending.ended, phone, what);
    }
    // No key in this browser ends it before anything is sent.
    globalThis.fetch = async () => assert.fail("nothing is sent with no key");
    const none = await new Promise((resolve) => {
      fetchOpener(() => null, true)(["fixture.one"], { event: () => {}, end: resolve });
    });
    assert.equal(none.ended, true);
  } finally {
    globalThis.fetch = fetchBefore;
  }
});

test("a stream refusal that doesn't end the session waits and opens again, and doesn't sign out", () => {
  const t = setup();
  t.leader.setTab("a", ["fixture.one"], true);
  t.clock.advance(REOPEN_MS);
  t.live()[0].handlers.end({ kind: "status", status: 403, error: null, retryAfter: null, oldKey: false, ended: false });
  assert.equal(t.out(), 0);
  assert.equal(t.live().length, 0);
  t.clock.advance(BACKOFF_MS[0]);
  assert.equal(t.live().length, 1);
  t.live()[0].handlers.end({ kind: "status", status: 403, error: null, retryAfter: null, oldKey: false, ended: true });
  assert.equal(t.out(), 1);
});

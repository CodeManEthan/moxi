import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import { addressText, readAddress } from "../src/address.ts";
import { NO_FILTERS, queryOf, refresh } from "../src/list.ts";
import { depthOf, isAct, ListReader, mayWrite, nextRead, SavedScroll, unreadOpened, writeOf } from "../src/restore.ts";

// -- a stand-in for the list's two routes ---------------------------------------------------------

/** The shared formatter in UTC with a 24-hour clock, so the words are the same in any zone. */
const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const TODAY = "2026-11-08";
const DAY = "2026-11-07";
const NOW = Date.parse("2026-11-08T19:10:00Z") / 1000;

const row = (session, changed = NOW - 100) => ({
  harness: "claude", session, path: `/root/${session}.jsonl`, changed, size: 100, subagents: 0, folder: "/work/a",
  started: changed - 600, by_program: null, name: null, model: null, activity: null, prompt: null, recent: false,
});
const rows = (prefix, from, to) => Array.from({ length: Math.max(0, to - from) }, (_, at) => row(`${prefix}-${from + at}`));
const place = (prefix, at, count) => (at < count ? `${prefix}:${at}` : null);

/**
 * The server: `recent` of `sizes.recent` sessions (5 in the list answer, 30 a page), the day
 * `DAY` (8, then 30) with `sizes.program` program sessions (30 a page from their start), and
 * `earlier` of `sizes.earlier` sessions, a day of one session per read. Each `/api/list` has
 * a newer `now`. `hold(path)` may return a promise the test resolves, or a status to fail with.
 */
function server(sizes = {}, hold = () => null) {
  const size = { recent: 40, day: 10, program: 0, earlier: 3, first: "r", older: 0, olderProgram: 0, ...sizes };
  const asked = [];
  let lists = 0;
  const answer = (path) => {
    const url = new URL(path, "http://x/");
    const key = (name) => url.searchParams.get(name);
    if (url.pathname === "/api/list") {
      lists += 1;
      const recentRows = rows(size.first, 0, Math.min(5, size.recent));
      return {
        shape: 1, now: NOW + lists, today: TODAY, all: 99, total: 99, unreadable: 0, roots: [],
        harnesses: [{ harness: "claude", count: 99 }],
        groups: [
          { key: "recent", count: size.recent, rows: recentRows, before: place(size.first, 5, size.recent) },
          { key: DAY, count: size.day, rows: rows("d", 0, Math.min(8, size.day)), before: place("d", 8, size.day),
            program: { count: size.program } },
          ...(size.earlier > 0 ? [{ key: "earlier", count: size.earlier, oldest: NOW - 9e6, before: "e:0" }] : []),
        ],
      };
    }
    const group = key("group");
    const before = key("before");
    const at = before === null ? 0 : Number(before.split(":")[1]);
    if (url.pathname === "/api/archived") {
      // The older sessions: `size.older` started in a terminal and `size.olderProgram` by a
      // program, in one folder; none set up when both are 0.
      const program = key("kind") === "program";
      const [prefix, count] = program ? ["op", size.olderProgram] : ["o", size.older];
      const all = size.older + size.olderProgram;
      return {
        count, oldest: NOW - 9e6, rows: rows(prefix, at, Math.min(at + 30, count)), before: place(prefix, at + 30, count),
        compressed: 0, program: { count: size.olderProgram },
        folders: all > 0 ? [{ root: "/mnt/old", harness: "claude", state: "ready", reason: null, read: 0, at: NOW,
                              unreadable: 0, count: all }] : [],
      };
    }
    if (group === "earlier") {
      const day = `2026-10-${String(30 - at).padStart(2, "0")}`;
      const left = size.earlier - at - 1;
      return { shape: 1, groups: [{ key: day, count: 1, rows: [row(`e-${at}`)], before: null, program: { count: 0 } }],
               before: left > 0 ? `e:${at + 1}` : null, left };
    }
    const [prefix, count] = group === "recent" ? [size.first, size.recent]
      : key("kind") === "program" ? ["p", size.program] : ["d", size.day];
    return { shape: 1, group, kind: key("kind"), rows: rows(prefix, at, Math.min(at + 30, count)),
             before: place(prefix, at + 30, count) };
  };
  const read = (path) => {
    asked.push(path);
    const held = hold(path, asked.length);
    if (typeof held === "number") return Promise.resolve({ status: held, data: { error: "no" } });
    if (held !== null) return held.then(() => ({ status: 200, data: answer(path) }));
    return Promise.resolve({ status: 200, data: answer(path) });
  };
  return { read, asked, size, more: () => asked.filter((path) => path.startsWith("api/more")) };
}

const settle = async () => {
  for (let n = 0; n < 40; n += 1) await new Promise((done) => setImmediate(done));
};

function deferred() {
  let release;
  const promise = new Promise((done) => { release = done; });
  return { promise, release };
}

/** A reader placed on `search` over `fake`, and every address its writer wrote: as the
 * list does, a write that would not change the address is skipped. */
function reader(fake, search = "", opened = []) {
  const written = [];
  const changes = [];
  let at = search;
  const list = new ListReader({
    read: fake.read, times: UTC,
    onChange: (change) => {
      changes.push(change);
      const address = list.address();
      if (address !== null && address !== at) {
        written.push(address);
        at = address;
      }
    },
  });
  const read = readAddress(search);
  list.place(read, opened);
  return { list, written, changes };
}

const groupOf = (list, key) => list.state.groups.find((group) => group.key === key);

test("a late list or page draws its answer and gets exactly one extra list read", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  for (const firstLate of ["list", "more"]) {
    const fake = server();
    const read = async (path) => {
      const answer = await fake.read(path);
      const late = path.startsWith(`api/${firstLate}`) || fake.asked.length > 1;
      return { ...answer, data: { ...answer.data, typed_late: late } };
    };
    const { list } = reader({ read });
    await settle();
    if (firstLate === "more") {
      list.showMore("recent");
      await settle();
      assert.equal(groupOf(list, "recent").rows.length, 35);
    }
    assert.notEqual(list.state, null);
    const before = fake.asked.length;
    t.mock.timers.tick(999);
    await settle();
    assert.equal(fake.asked.length, before);
    // The older sessions' group is asked after each list answer; the list is read once more.
    const lists = () => fake.asked.slice(before).filter((path) => !path.startsWith("api/archived"));
    t.mock.timers.tick(1);
    await settle();
    assert.deepEqual(lists(), ["api/list"]);
    t.mock.timers.tick(5000);
    await settle();
    assert.deepEqual(lists(), ["api/list"]);
    list.close();
  }
});

test("a late find keeps its shared prompt depth until the extra read can restore it", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let lists = 0;
  const more = [];
  const read = async (path) => {
    if (path.startsWith("api/more")) {
      more.push(path);
      return { status: 200, data: { shape: 1, group: "typed", kind: null, rows: [row("p2")], before: null } };
    }
    lists += 1;
    return { status: 200, data: { shape: 1, now: NOW + lists, today: TODAY, all: 2, total: lists === 1 ? 0 : 2,
      roots: [], harnesses: [], finds_typed: true, typed_late: lists === 1,
      groups: [{ key: "found", rows: [], count: 0, before: null },
               lists === 1 ? { key: "typed", rows: [], count: 0, before: null }
                 : { key: "typed", rows: [row("p1")], count: 2, before: "p:1" }] } };
  };
  const query = "?find=checkout&more=typed:1";
  const { list, written } = reader({ read }, query);
  await settle();
  assert.deepEqual(written, []);
  assert.equal(list.address(), null);
  t.mock.timers.tick(1000);
  await settle();
  assert.equal(more.length, 1);
  assert.equal(list.address(), query);
  list.close();
});

// -- the depth a list shows, and the plan -------------------------------------------------------

test("the plan reads one page at a time in list order, and the depth read off the list is the depth reached", async () => {
  const fake = server({ program: 40 });
  const { list, written } = reader(fake, `?more=earlier:2,recent:3,${DAY}:1&program=${DAY}:2`);
  await settle();
  const plan = fake.more().map((path) => new URL(path, "http://x/").searchParams);
  assert.deepEqual(plan.map((keys) => `${keys.get("group")}:${keys.get("kind") ?? ""}:${keys.get("before") ?? ""}`), [
    "recent:main:r:5", "recent:main:r:35", `${DAY}:main:d:8`, `${DAY}:program:`, `${DAY}:program:p:30`,
    "earlier::e:0", "earlier::e:1",
  ]);
  assert.equal(list.restore, null);
  assert.equal(groupOf(list, "recent").pages, 2, "recent:3 stops at its group's end, two pages past the answer");
  assert.deepEqual(depthOf(list.state), {
    more: [{ group: "recent", pages: 2 }, { group: DAY, pages: 1 }, { group: "earlier", pages: 2 }],
    program: [{ group: DAY, pages: 2 }],
  });
  assert.deepEqual(written, [`?more=recent:2,${DAY}:1,earlier:2&program=${DAY}:2`]);
});

test("a day Earlier brings is read once the page that brings it has landed; a group not in the list gets no read", async () => {
  const fake = server({ earlier: 5 });
  const { list, written } = reader(fake, "?more=2026-10-29:1,earlier:2,found:3,undated:1");
  await settle();
  const groups = fake.more().map((path) => new URL(path, "http://x/").searchParams.get("group"));
  assert.deepEqual(groups, ["earlier", "earlier"], "2026-10-29 has one session: no page is past it");
  assert.deepEqual(list.state.groups.map((group) => group.key), ["recent", DAY, "2026-10-30", "2026-10-29", "earlier"]);
  assert.deepEqual(written, ["?more=earlier:2"]);
});

test("nextRead over a list with nothing to read gives none, and depthOf an unpaged list is empty", () => {
  const fake = server({ recent: 3, day: 2, earlier: 0 });
  const state = refresh(null, syncAnswer(fake), queryOf(NO_FILTERS, TODAY, UTC)).state;
  assert.equal(nextRead(state, { more: [{ group: "recent", pages: 4 }, { group: "earlier", pages: 1 }], program: [] }), null);
  assert.deepEqual(depthOf(state), { more: [], program: [] });
});

/** A list answer holding every row of the stand-in's `recent` and day, with nothing past them. */
function syncAnswer(fake) {
  const size = fake.size;
  return {
    shape: 1, now: NOW, today: TODAY, all: 9, total: 9, unreadable: 0, roots: [], harnesses: [],
    groups: [{ key: "recent", count: size.recent, rows: rows("r", 0, size.recent), before: null },
             { key: DAY, count: size.day, rows: rows("d", 0, size.day), before: null, program: { count: 0 } }],
  };
}

// -- the writer --------------------------------------------------------------------------------

test("a query change with depth shown writes the new query with no depth at once, and a Show landing after it changes nothing", async () => {
  const gate = deferred();
  let holding = false;
  const fake = server({}, (path) => (holding && path.startsWith("api/more") ? gate.promise : null));
  const { list, written } = reader(fake, "?more=recent:1");
  await settle();
  assert.deepEqual(written, [], "the address as opened is the depth reached");
  holding = true;
  list.showMore("recent");
  await settle();
  list.setFilters({ ...list.filters, harness: "codex" });
  assert.equal(written[written.length - 1], "?harness=codex");
  holding = false;
  gate.release();
  await settle();
  assert.equal(groupOf(list, "recent").pages, 0, "the new query's list is read from its top");
  assert.ok(fake.asked.some((path) => path.startsWith("api/list?harness=codex")));
  assert.deepEqual(written, ["?harness=codex"]);
});

test("a pick that makes the same query keeps the depth shown and the address", async () => {
  const fake = server();
  const { list, written } = reader(fake, "?harness=claude&more=recent:1");
  await settle();
  const lists = fake.asked.filter((path) => path.startsWith("api/list")).length;
  list.setFilters({ ...list.filters, harness: "claude" });
  list.setFilters({ ...list.filters, find: "a" });
  list.setFilters({ ...list.filters, find: "" });
  await settle();
  assert.equal(fake.asked.filter((path) => path.startsWith("api/list")).length, lists);
  assert.equal(groupOf(list, "recent").pages, 1);
  assert.equal(list.address(), "?harness=claude&more=recent:1");
  assert.deepEqual(written, []);
});

test("the writer writes nothing while a target is held, and the depth last written stands while a read runs", () => {
  const filters = { ...NO_FILTERS, harness: "claude" };
  const standing = { more: [{ group: "recent", pages: 3 }], program: [] };
  const fake = server();
  const state = refresh(null, syncAnswer(fake), queryOf(filters, TODAY, UTC)).state;
  assert.equal(writeOf({ filters, state, current: true, holding: true, reading: false, standing }), null);
  assert.deepEqual(writeOf({ filters, state, current: true, holding: false, reading: true, standing }).depth, standing);
  assert.deepEqual(writeOf({ filters, state, current: false, holding: false, reading: true, standing }).depth,
                   { more: [], program: [] });
  assert.deepEqual(writeOf({ filters, state, current: true, holding: false, reading: false, standing }).depth,
                   { more: [], program: [] });
  assert.equal(addressText(writeOf({ filters, state: null, current: false, holding: false, reading: false, standing })),
               "?harness=claude");
});

test("mid-chain the address keeps the depth it held, and an unchanged address is not written again", async () => {
  const gate = deferred();
  let holding = false;
  const fake = server({ recent: 100 }, (path) => (holding && path.includes("before=r%3A35") ? gate.promise : null));
  const { list, written } = reader(fake, "?more=recent:1");
  await settle();
  holding = true;
  list.showMore("recent");
  await settle();
  assert.equal(list.reading, true);
  assert.equal(list.address(), "?more=recent:1");
  gate.release();
  await settle();
  assert.deepEqual(written, ["?more=recent:2"]);
});

test("the guard: the writer writes only at the list's own path, from a list placed there", () => {
  assert.equal(mayWrite("/m/sessions/", true), true);
  assert.equal(mayWrite("/m/sessions/", false), false);
  assert.equal(mayWrite("/m/sessions/claude/abc", true), false);
  assert.equal(mayWrite("/m/usage/", true), false);
});

// -- the restore's target -----------------------------------------------------------------------

test("a newer list after the first read: refresh's read is made, then the plan goes on and reaches the target", async () => {
  const gate = deferred();
  let first = true;
  const held = server({ recent: 100 }, (path) => {
    if (path.startsWith("api/more") && first) {
      first = false;
      return gate.promise;
    }
    return null;
  });
  const { list, written } = reader(held, "?more=recent:3");
  await settle();
  // A newer list while the first read waits: its `now` is newer, so that read changes nothing.
  held.size.recent = 101;
  held.size.first = "s";
  list.readList();
  await settle();
  gate.release();
  await settle();
  assert.equal(groupOf(list, "recent").pages, 3);
  assert.equal(list.restore, null);
  assert.deepEqual(written, [], "no address before the target was reached, and then the one opened");
  assert.equal(held.more().length, 4, "the held read, then three toward the target over the newer list");
});

test("a kept open program line gets its check read from its start; a changed one is read again from its start", async () => {
  const fake = server({ program: 40 });
  const { list } = reader(fake, `?program=${DAY}:2`);
  await settle();
  assert.equal(groupOf(list, DAY).program.pages, 2);
  const before = fake.more().length;
  list.readList();
  await settle();
  const check = fake.more().slice(before);
  assert.equal(check.length, 1);
  assert.match(check[0], /kind=program/);
  assert.doesNotMatch(check[0], /before=/);
  assert.equal(groupOf(list, DAY).program.pages, 2);

  fake.size.program = 41;
  const again = fake.more().length;
  list.readList();
  await settle();
  const reread = fake.more().slice(again);
  assert.equal(reread.length, 2);
  assert.doesNotMatch(reread[0], /before=/);
  assert.match(reread[1], /before=p%3A30/);
  assert.equal(groupOf(list, DAY).program.pages, 2);
});

test("his Show mid-restore lets the target go: the read in flight changes nothing and he gets one page past what he saw", async () => {
  const gate = deferred();
  const fake = server({ recent: 200 }, (path) => (path.includes("before=r%3A35") ? gate.promise : null));
  const { list, written } = reader(fake, "?more=recent:5");
  await settle();
  assert.equal(groupOf(list, "recent").pages, 1);
  list.showMore("recent");
  assert.equal(list.restore, null);
  gate.release();
  await settle();
  assert.equal(groupOf(list, "recent").pages, 2, "the restore's page in flight was dropped; his own was added");
  const groups = fake.more().map((path) => new URL(path, "http://x/").searchParams.get("before"));
  assert.deepEqual(groups, ["r:5", "r:35", "r:35"]);
  assert.deepEqual(written, ["?more=recent:2"]);
});

test("a failed /api/more lets nothing go; a newer list, then the tick, reads on to the target with no write between", async () => {
  let fail = true;
  const fake = server({ recent: 100 }, (path) => (fail && path.includes("before=r%3A35") ? 500 : null));
  const { list, written } = reader(fake, "?more=recent:3");
  await settle();
  assert.notEqual(list.restore, null);
  assert.equal(list.restore.failed, true);
  assert.equal(list.stopped, true);
  assert.equal(list.address(), null, "the address stays as it was opened");
  assert.notEqual(list.moreStatus, null);
  list.readList();
  await settle();
  assert.equal(list.address(), null);
  fail = false;
  list.readList();
  await settle();
  assert.equal(groupOf(list, "recent").pages, 3);
  assert.deepEqual(written, []);
});

test("a failed first /api/list holds the target, and the next list answer starts the plan", async () => {
  let fail = true;
  const fake = server({}, (path) => (fail && path.startsWith("api/list") ? 500 : null));
  const { list, written } = reader(fake, "?more=recent:1");
  await settle();
  assert.equal(list.state, null);
  assert.notEqual(list.restore, null);
  assert.equal(list.stopped, true);
  assert.deepEqual(written, []);
  fail = false;
  list.readList();
  await settle();
  assert.equal(groupOf(list, "recent").pages, 1);
  assert.deepEqual(written, []);
});

test("an opened row in a group the restore pages in is read once the page that shows it lands; one never shown stays", async () => {
  const fake = server({ recent: 50 });
  const changes = [];
  const shown = [];
  const list = new ListReader({ read: fake.read, times: UTC, onChange: (change) => {
    changes.push(change);
    if (list.state !== null) shown.push(unreadOpened(list.state, new Set()).map((one) => one.session));
  } });
  list.place(readAddress("?more=recent:1"), ["claude/r-20", "claude/gone"]);
  await settle();
  assert.deepEqual(list.state.opened, ["claude/r-20", "claude/gone"]);
  const firstShown = shown.findIndex((sessions) => sessions.includes("r-20"));
  assert.ok(firstShown >= 0);
  assert.ok(changes.includes("more"));
  assert.deepEqual(shown[shown.length - 1], ["r-20"]);
  assert.deepEqual(unreadOpened(list.state, new Set(["claude/r-20"])), []);
});

// -- the cap ------------------------------------------------------------------------------------

test("earlier:9999 asks 40 reads, a retry after a failure counted, then lets the target go with the line", async () => {
  let failOnce = true;
  const fake = server({ earlier: 100000 }, (path) => {
    if (failOnce && path.includes("before=e%3A10")) {
      failOnce = false;
      return 500;
    }
    return null;
  });
  const { list, written } = reader(fake, "?more=earlier:9999");
  await settle();
  assert.equal(fake.more().length, 11, "the eleventh read failed and the restore waits for a list");
  assert.equal(list.capped, false);
  assert.deepEqual(written, []);
  list.readList();
  await settle();
  assert.equal(fake.more().length, 40);
  assert.equal(list.restore, null);
  assert.equal(list.capped, true);
  assert.equal(list.state.earlier.pages, 39, "39 of the 40 reads answered");
  assert.deepEqual(written, ["?more=earlier:39"]);
});

test("a 503 asked again counts toward the 40, and no call is made past the 40th", async () => {
  let calls = 0;
  const fake = server({ earlier: 100000 }, (path) => {
    if (!path.startsWith("api/more")) return null;
    calls += 1;
    return calls === 11 || calls >= 40 ? 503 : null;
  });
  const list = new ListReader({ read: fake.read, times: UTC, wait: () => Promise.resolve(), onChange: () => {} });
  list.place(readAddress("?more=earlier:9999"), []);
  await settle();
  assert.equal(fake.more().length, 40, "the eleventh call's retry and the fortieth's failure are counted; nothing after");
  assert.equal(list.restore, null);
  assert.equal(list.capped, true);
  assert.equal(list.state.earlier.pages, 38, "38 of the 40 calls answered");
});

test("a target reached at the 40th read names no cap", async () => {
  const fake = server({ earlier: 100000 });
  const { list, written } = reader(fake, "?more=earlier:40");
  await settle();
  assert.equal(fake.more().length, 40);
  assert.equal(list.capped, false);
  assert.deepEqual(written, []);
});

test("at the cap, an opened row the 40th read shows has its read started before the target is let go", async () => {
  const fake = server({ earlier: 100000 });
  const started = new Set();
  let landing = null;
  const list = new ListReader({ read: fake.read, times: UTC, onChange: (change) => {
    // As the view does: start the reads of the opened rows a page showed, then, at the
    // first stop, gather the reads the scroll's landing waits for.
    if (change === "more") for (const one of unreadOpened(list.state, started)) started.add(`${one.harness}/${one.session}`);
    if (list.stopped && landing === null) landing = new Set(started);
  } });
  list.place(readAddress("?more=earlier:9999"), ["claude/e-39"]);
  await settle();
  assert.equal(fake.more().length, 40);
  assert.equal(list.capped, true);
  assert.ok(landing.has("claude/e-39"), "the landing waits for the row the 40th read showed");
});

// -- the scroll ---------------------------------------------------------------------------------

test("the five acts drop the scroll; scroll events, a modifier alone, Alt+Left and Meta+[ do not", () => {
  for (const type of ["wheel", "touchstart", "touchmove", "pointerdown"]) assert.equal(isAct({ type }), true, type);
  assert.equal(isAct({ type: "keydown", key: "ArrowDown" }), true);
  assert.equal(isAct({ type: "keydown", key: "a" }), true);
  assert.equal(isAct({ type: "scroll" }), false);
  for (const key of ["Shift", "Control", "Alt", "Meta"]) assert.equal(isAct({ type: "keydown", key }), false, key);
  assert.equal(isAct({ type: "keydown", key: "ArrowLeft", altKey: true }), false);
  assert.equal(isAct({ type: "keydown", key: "[", metaKey: true }), false);
});

test("the saved scroll lands once, cut to the page's height, unless an act came first", () => {
  const kept = new SavedScroll(900);
  assert.equal(kept.take({ type: "scroll" }), false);
  assert.equal(kept.take({ type: "keydown", key: "ArrowLeft", altKey: true }), false);
  assert.equal(kept.settled, false);
  assert.equal(kept.saved, 900);
  assert.equal(kept.land(600), 600);
  assert.equal(kept.settled, true);
  assert.equal(kept.land(600), null, "once only");

  const dropped = new SavedScroll(900);
  assert.equal(dropped.take({ type: "wheel" }), true);
  assert.equal(dropped.settled, true);
  assert.equal(dropped.land(2000), null);

  assert.equal(new SavedScroll(null).land(2000), null);
  assert.equal(new SavedScroll(300).land(2000), 300);
});

// -- the older sessions' group --------------------------------------------------------------------

const older = (fake) => fake.asked.filter((path) => path.startsWith("api/archived"));

test("the group is asked after the list's first answer, a find in the address too; a find set later asks both at once", async () => {
  const gate = deferred();
  const fake = server({ older: 3 }, (path) => (path.startsWith("api/list") && gate !== null ? gate.promise : null));
  const { list } = reader(fake, "?find=chart");
  await settle();
  assert.deepEqual(fake.asked, ["api/list?find=chart"], "no ask of the group before the list's first answer");
  gate.release();
  await settle();
  assert.deepEqual(fake.asked.slice(1), ["api/archived?archived=1&find=chart"]);
  assert.equal(list.older.state.count, 3);
  list.close();

  const next = deferred();
  const typed = server({ older: 3 }, (path) => (path === "api/list?find=atlas" ? next.promise : null));
  const later = reader(typed).list;
  await settle();
  const before = typed.asked.length;
  later.setFilters({ ...NO_FILTERS, find: "atlas" });
  await settle();
  assert.deepEqual(typed.asked.slice(before), ["api/list?find=atlas", "api/archived?archived=1&find=atlas"],
                   "the group is asked while the list's read is held");
  assert.equal(later.older.state.query.find, "atlas");
  next.release();
  await settle();
  assert.deepEqual(older(typed).slice(-1), ["api/archived?archived=1&find=atlas"]);
  later.close();
});

test("more=archived:2 and program=archived:1 open the group, read 30 more and its program line, then write the depth back", async () => {
  const fake = server({ older: 70, olderProgram: 5 });
  const { list, written } = reader(fake, "?more=archived:2&program=archived:1");
  await settle();
  const state = list.older.state;
  assert.equal(state.open, true);
  assert.equal(state.rows.length, 60);
  assert.equal(state.program.open, true);
  assert.equal(state.program.rows.length, 5);
  assert.equal(list.restore, null);
  assert.deepEqual(written, []);
  list.showMoreOlder();
  await settle();
  assert.equal(list.older.state.rows.length, 70);
  assert.deepEqual(written, ["?more=archived:3&program=archived:1"]);
  list.close();
});

test("in a find the group stands open, so more=archived:1 is its first Show; the address holds it last", async () => {
  const fake = server({ older: 70 });
  const { list, written } = reader(fake, "?find=chart&more=recent:1,archived:1");
  await settle();
  assert.equal(list.older.state.rows.length, 60);
  assert.equal(groupOf(list, "recent").pages, 1);
  assert.deepEqual(older(fake), ["api/archived?archived=1&find=chart",
                                 "api/archived?archived=1&before=o%3A30&find=chart"]);
  list.showMoreOlder();
  await settle();
  assert.deepEqual(written, ["?find=chart&more=recent:1,archived:2"]);
  list.close();
});

test("the group's reads count toward the restore's 40", async () => {
  const fake = server({ older: 9000, earlier: 0, recent: 5 });
  const { list } = reader(fake, "?more=archived:9999");
  await settle();
  assert.equal(older(fake).length, 1 + 40);
  assert.equal(list.restore, null);
  assert.equal(list.capped, true);
  list.close();
});

test("a later list answer keeps the opened group and its rows", async () => {
  const fake = server({ older: 70 });
  const { list } = reader(fake);
  await settle();
  list.openOlder();
  list.showMoreOlder();
  await settle();
  assert.equal(list.older.state.rows.length, 60);
  list.readList();
  await settle();
  assert.equal(list.older.state.open, true);
  assert.equal(list.older.state.rows.length, 60);
  list.close();
});

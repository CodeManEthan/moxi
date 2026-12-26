import assert from "node:assert/strict";
import test from "node:test";

import {
  costPath, failedReads, filesByHarness, fillLine, finderItems, finderPath, frameModel, headerSummary, INDEX_COMMAND, leading,
  leftOf, newestDay,
  meterBeside, METER_BESIDE_MIN_PX, passLine, readsWords, shouldPass, stripMeter, stripModel, unpricedPath,
} from "../src/frame-model.ts";
import { spanShort } from "../src/days.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (iso) => Date.parse(iso) / 1000;
const TODAY = "2026-11-08";
const NOW = at("2026-11-08T19:12:00Z");
const PASS = at("2026-11-08T19:10:00Z");

const read = (value, extra = {}) => ({ value, loading: false, failure: null, refused: null, gone: false, ...extra });
const OUT = read(null, { loading: true });

const lane = (name, files, extra = {}) => ({ lane: name, harness: name, state: "online", reason: null, root: null,
  files, held: 0, held_reasons: [], requests: files * 3, ...extra });
const status = (extra = {}, total = {}) => ({
  today: TODAY, lanes: [lane("claude", 72), lane("codex", 8), lane("opencode", 1)],
  total: { files: 81, held: 0, requests: 680, held_rows: [], last_pass: PASS, index_version: 7, ...total },
  index: { passed: false, last_pass: PASS, note: "no pass ran first; this report reads the index as it is" },
  ...extra });

const sums = (extra = {}) => ({ requests: 1, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0,
  cache_write_1h: 0, output: 0, tokens: 0, unpriced_tokens: 0, unknown_rows: 0, cost: 0,
  complete: true, harness_cost: null, unknown: [], unpriced_models: [], rules: [], ...extra });
const daily = (rows = [sums({ period: TODAY, model: "m-a", cost: 19.54, requests: 204 })]) => ({
  today: TODAY, since: null, until: null, tz: "UTC", filters: [], rows, total: sums(), unpriced_models: [],
  rules: [], index: { passed: false, last_pass: PASS, note: null } });

const window = (extra = {}) => ({ harness: "codex", limit_id: "codex", window_minutes: 300, label: "5h",
  state: "fresh", reason: null, used_percent: 34, resets_at: "2026-11-08T21:10:00Z",
  observed_at: "2026-11-08T18:38:00Z", full_at: null, opened: "2026-11-08T16:10:00Z", projection: null,
  note: null, dollars: [], unknown: [], ...extra });
const limits = (rows = [window()], notes = []) => ({ today: TODAY, rows, pull: null, notes });

const facts = (extra = {}) => ({ limits: read(limits()), status: read(status()), daily: read(daily()),
  event: null, pass: null, most: null, listed: null, others: [], unknownAddress: false, now: NOW, tab: "overview",
  folders: false, unpriced: null, recentMinutes: null, sessionTabs: [], ...extra });
const frame = (extra = {}) => frameModel(facts(extra), UTC);
/** The index's troubles, the dim lines and the failed reads' lines, in order: the first
 * trouble rises into the band, the rest stay lines. */
const texts = (found) => [...(found.band?.kind === "index" ? [found.band.source] : []),
                          ...found.lines.map((line) => line.text),
                          ...found.failures.flatMap((one) => one.reads.map((read) => read.text))];

test("Reading… shows until the first read answers, and nothing else does", () => {
  const first = frame({ limits: OUT, status: OUT, daily: OUT });
  assert.equal(first.reading, "Reading…");
  assert.deepEqual([first.limits.groups, first.nothing, first.cost, first.below, first.foot, first.lines],
                   [[], null, null, false, null, []]);
  assert.equal(frame({ status: OUT, daily: OUT }).reading, null);
  assert.equal(frame({ limits: OUT, daily: OUT }).reading, null);
  assert.equal(frame({ limits: OUT, status: OUT }).reading, null);
});

test("until the status answers only the limits are drawn", () => {
  const found = frame({ status: OUT });
  assert.deepEqual(found.limits.groups.map((group) => group.name), ["Codex"]);
  assert.deepEqual([found.cost, found.below, found.foot, found.nothing], [null, false, null, null]);
});

test("an index with requests: the limits, Cost, the place below it and the foot", () => {
  const found = frame({ most: "most to planner $4.21" });
  assert.equal(found.nothing, null);
  assert.equal(found.below, true);
  assert.deepEqual(found.cost.rows.map((row) => row.label), ["Today", "7 days", "30 days"]);
  assert.equal(found.cost.rows[0].figure, "$19.54 over 204 requests");
  assert.deepEqual([found.cost.label, found.cost.most, found.cost.caption, found.cost.prices, found.cost.read],
                   ["Cost", "most to planner $4.21", "Estimated from a local price table. Not billing data.", "Prices",
                    "sessions read 19:10"]);
  assert.deepEqual(found.foot, { line: "Sessions read 19:10 · 81 files: Claude 72, Codex 8, OpenCode 1",
                                 running: false, lastPass: PASS, act: "Read new sessions" });
  assert.deepEqual(found.lines, []);
  assert.equal(found.today, TODAY);
});

test("Cost is absent until its report answers, and the foot stands without it", () => {
  const found = frame({ daily: OUT });
  assert.equal(found.cost, null);
  assert.equal(found.foot.act, "Read new sessions");
  assert.equal(frame().cost.most, null);
});

test("the foot names only the harnesses with files, and counts one file as one", () => {
  const only = frame({ status: read(status({ lanes: [lane("claude", 72), lane("codex", 0), lane("opencode", 1)] })) });
  assert.equal(only.foot.line, "Sessions read 19:10 · 73 files: Claude 72, OpenCode 1");
  const one = frame({ status: read(status({ lanes: [lane("codex", 1)] })) });
  assert.equal(one.foot.line, "Sessions read 19:10 · 1 file: Codex 1");
  const archive = [lane("claude", 2), lane("archive:old", 3, { harness: "claude" }), lane("pilot", 4)];
  assert.deepEqual(filesByHarness(archive), [{ harness: "claude", files: 5 }, { harness: "pilot", files: 4 }]);
  const never = frame({ status: read(status({ lanes: [lane("claude", 0)] }, { last_pass: null })) });
  assert.deepEqual([never.foot.line, never.foot.act], [null, "Read new sessions"]);
});

test("while a pass runs the foot leads with it and the act is absent", () => {
  const found = frame({ event: { running: true, last_pass: PASS, note: null } });
  assert.deepEqual(found.foot, { line: "Reading new sessions… · 81 files: Claude 72, Codex 8, OpenCode 1",
                                 running: true, lastPass: PASS, act: null });
  const ended = frame({ event: { running: false, last_pass: PASS + 240, note: null } });
  assert.equal(ended.foot.line, "Sessions read 19:14 · 81 files: Claude 72, Codex 8, OpenCode 1");
  assert.equal(ended.cost.read, "sessions read 19:14");
  assert.equal(ended.foot.act, "Read new sessions");
});

test("the last pass is worded against the newest day any answer carried", () => {
  const next = frame({ limits: read({ ...limits(), today: "2026-11-09" }) });
  assert.equal(next.today, "2026-11-09");
  assert.equal(next.foot.line, "Sessions read yesterday 19:10 · 81 files: Claude 72, Codex 8, OpenCode 1");
  assert.equal(newestDay(null, undefined, "2026-11-08", "2026-11-07"), "2026-11-08");
  assert.equal(newestDay(null, undefined), null);
  assert.equal(newestDay("", "soon", "2026-11-08T23:00:00Z", "2026-11-07"), "2026-11-07");
  assert.equal(newestDay("", "soon"), null);
  assert.equal(costPath(""), "api/daily?since=&until=");
});

test("an index with no request: the block with when it last looked, and the act", () => {
  const found = frame({ status: read(status({}, { requests: 0 })) });
  assert.deepEqual(found.nothing, {
    state: "empty", title: "Usage hasn't read any sessions yet",
    text: "It reads the sessions Claude, Codex and OpenCode keep on this machine. It found no sessions when "
      + "it last looked, at 19:10.",
    act: "Read sessions now", running: null, command: null });
  assert.deepEqual([found.cost, found.below, found.foot], [null, false, null]);
  assert.deepEqual(found.limits.groups.map((group) => group.name), ["Codex"]);
  const earlier = frame({ status: read(status({}, { requests: 0, last_pass: PASS - 86400 })) });
  assert.match(earlier.nothing.text, /when it last looked, yesterday at 19:10\.$/);
  const never = frame({ status: read(status({}, { requests: 0, last_pass: null })) });
  assert.match(never.nothing.text, /keep on this machine\.$/);
  const running = frame({ status: read(status({}, { requests: 0 })), event: { running: true, last_pass: null, note: null } });
  assert.deepEqual([running.nothing.act, running.nothing.running], [null, "Reading new sessions…"]);
});

test("what an empty index says usage reads names the harnesses its lanes name", () => {
  assert.equal(readsWords([lane("claude", 0)]), "It reads the sessions Claude keeps on this machine.");
  assert.equal(readsWords([lane("pi", 0), lane("codex", 0), { ...lane("claude-two", 0), harness: "claude" }, lane("claude", 0)]),
               "It reads the sessions Claude, Codex and Pi keep on this machine.");
  assert.equal(readsWords([]), "It reads the sessions kept on this machine.");
});

test("no index, or one of another version: the block without its last sentence, and the command", () => {
  const refusedDaily = read(null, { refused: "there is no index; run `moxi usage index` to build it" });
  for (const state of [
    status({ index: { passed: false, last_pass: null, note: "there is no index; run `moxi usage index` to build it" } },
           { index_version: 0, requests: 0, last_pass: null }),
    status({ index: { passed: false, last_pass: PASS, note: "an older usage wrote this index; run `moxi usage index`" } }),
  ]) {
    const found = frame({ status: read(state), daily: refusedDaily, pass: "run `moxi usage index` to build the index" });
    assert.deepEqual(found.nothing, {
      state: "none", title: "Nothing counted yet",
      text: "Usage adds up what your sessions cost from the transcripts on this machine, and shows your plan "
        + "limits once a session has reported them.",
      act: null, running: null, command: INDEX_COMMAND });
    assert.deepEqual([found.cost, found.below, found.foot, found.lines], [null, false, null, []]);
    assert.equal(found.limits.groups.length, 1);
    assert.equal(shouldPass(state, NOW), false);
  }
});

test("a status that cannot be read hides nothing and says so", () => {
  const found = frame({ status: read(null, { failure: { why: "usage's page server answered 500" } }) });
  assert.deepEqual([found.below, found.foot, found.nothing], [true, null, null]);
  assert.equal(found.cost.rows.length, 3);
  assert.equal(found.cost.read, null);
  assert.deepEqual(texts(found), ["The index's status can't be read: usage's page server answered 500."]);
});

test("a lane the last pass did not read has a line; one that was never there has none", () => {
  const lanes = [lane("claude", 72), lane("codex", 8, { state: "offline", reason: "its folder can't be listed" }),
                 lane("opencode", 0, { state: "absent", reason: "the OpenCode database /h/opencode.db is missing" }),
                 lane("archive:old", 2, { harness: "claude", state: "held" }),
                 lane("pilot", 0, { state: null })];
  assert.deepEqual(texts(frame({ status: read(status({ lanes })) })), [
    "Codex not read: offline, its folder can't be listed", "Claude (archive:old) not read: held",
    "Pilot not read yet"]);
});

test("only a folder that was never there has no line", () => {
  const line = (...lanes) => texts(frame({ status: read(status({ lanes: [lane("claude", 72), ...lanes] })) }));
  // Never there: the pass could not list it, the index holds nothing for it, and the
  // reason is that it does not exist.
  assert.deepEqual(line(lane("codex", 0, { state: "absent", reason: "sessions root does not exist (unmounted?)" })), []);
  assert.deepEqual(line(lane("opencode", 0, { state: "absent", reason: "the OpenCode database /h/opencode.db is missing" })), []);
  assert.deepEqual(line(lane("codex", 0, { state: "absent" })), []);
  // There, and it could not be read: the index holds nothing for it, so the pass calls
  // it absent too, and the line still shows.
  assert.deepEqual(line(lane("codex", 0, { state: "absent", reason: "sessions root unreadable: Permission denied" })),
                   ["Codex not read: absent, sessions root unreadable: Permission denied"]);
  assert.deepEqual(line(lane("codex", 0, { state: "absent", reason: "sessions root is not a directory (unmounted?)" })),
                   ["Codex not read: absent, sessions root is not a directory (unmounted?)"]);
  assert.deepEqual(line(lane("opencode", 0, { state: "absent", reason: "the OpenCode database /h/opencode.db cannot be read" })),
                   ["OpenCode not read: absent, the OpenCode database /h/opencode.db cannot be read"]);
  // There, unreadable, with files from an earlier pass.
  assert.deepEqual(line(lane("codex", 8, { state: "offline", reason: "sessions root unreadable: Permission denied", held: 8 })),
                   ["Codex not read: offline, sessions root unreadable: Permission denied"]);
  // Read on an earlier pass and gone now: its files are kept, so it is offline.
  assert.deepEqual(line(lane("codex", 8, { state: "offline", reason: "sessions root does not exist (unmounted?)", held: 8 })),
                   ["Codex not read: offline, sessions root does not exist (unmounted?)"]);
  // Read on an earlier pass, and its folder lists nothing now.
  assert.deepEqual(line(lane("codex", 8, { state: "held", reason: "codex listed no sources at /h/sessions while the index holds rows for it", held: 8 })),
                   ["Codex not read: held, codex listed no sources at /h/sessions while the index holds rows for it"]);
});

test("held files are counted with why", () => {
  const held = (lanes, total) => texts(frame({ status: read(status({ lanes }, total)) }));
  assert.deepEqual(held([lane("claude", 5, { held: 3, held_reasons: [{ name: "written to just now", value: 3 }] })],
                        { held: 3 }), ["3 files held back: written to just now"]);
  assert.deepEqual(held([lane("claude", 5, { held_reasons: [{ name: "too new", value: 1 }, { name: "locked", value: 2 }] })],
                        { held: 3 }), ["3 files held back: locked (2); too new (1)"]);
  assert.deepEqual(held([lane("claude", 5)], { held: 1, held_rows: [{ lane: "claude", path: "x", part: "", reason: "locked" }] }),
                   ["1 file held back: locked"]);
  assert.deepEqual(held([lane("claude", 5)], { held: 2 }), ["2 files held back"]);
});

test("on Sessions a listed total that is not whole says why, and a whole one says nothing", () => {
  const sum = { rows: 1, requests: 8, tokens: 100, cost: 19.54, complete: false, unknown_rows: 0,
                unpriced_tokens: 12300, unpriced_models: ["mystery-9"], harness_cost: null };
  assert.deepEqual(texts(frame({ tab: "sessions", listed: sum })),
                   ["These sessions' total is not whole: 12.3k tokens have no price (mystery-9)"]);
  assert.deepEqual(texts(frame({ tab: "sessions",
                                 listed: { ...sum, complete: true, unpriced_tokens: 0, unpriced_models: [] } })), []);
});

test("the line on a total not whole is drawn on Sessions alone", () => {
  const sum = { rows: 1, requests: 8, tokens: 100, cost: null, complete: false, unknown_rows: 0,
                unpriced_tokens: 0, unpriced_models: [], harness_cost: null };
  for (const tab of ["overview", "windows", "projects", "prices", "session", "compare"]) {
    assert.deepEqual(texts(frame({ tab, listed: sum })), [], tab);
  }
});

test("the limits answer's notes are kept as they came", () => {
  const found = frame({ limits: read(limits([window()], ["the newest rollout could not be read: it is cut short"])) });
  assert.deepEqual(texts(found), ["the newest rollout could not be read: it is cut short"]);
});

test("a window that could not be read has a line only for a harness with files, and never for missing turns", () => {
  const away = (extra) => window({ state: "unavailable", used_percent: null, resets_at: null, observed_at: null,
                                   opened: null, ...extra });
  const rows = [
    away({ reason: "no rollout holds a reading" }),
    away({ window_minutes: 10080, label: "7d", reason: "no rollout holds a reading" }),
    away({ harness: "claude", limit_id: "plan", reason: "turns is not installed" }),
    away({ harness: "pilot", limit_id: "pilot", reason: "nothing to read" }),
  ];
  const found = frame({ limits: read(limits(rows)) });
  assert.deepEqual(found.limits.groups, []);
  assert.deepEqual(texts(found), ["Codex 5-hour limit not read: no rollout holds a reading",
                                  "Codex weekly limit not read: no rollout holds a reading"]);
  const noFiles = frame({ limits: read(limits(rows)), status: read(status({ lanes: [lane("claude", 72)] })) });
  assert.deepEqual(texts(noFiles), []);
  assert.deepEqual(texts(frame({ limits: read(limits(rows)), status: OUT })), []);
});

test("a read that failed, was refused or is gone has a line with its reason; a kept value still draws", () => {
  const found = frame({
    limits: read(limits(), { failure: { why: "no answer from the shell" } }),
    daily: read(null, { refused: "since must be a date." }),
    others: [{ what: "The chart", read: read(null, { gone: true }), report: true },
             { what: "The sessions", read: OUT, report: true }],
  });
  assert.deepEqual(texts(found), [
    "The limits can't be read: no answer from the shell.", "Cost can't be read: since must be a date.",
    "The chart can't be read: usage's page server has no such read."]);
  assert.equal(found.limits.groups.length, 1);
  assert.equal(found.cost, null);
});

test("a pass that ended with a note, a refused pass and an unknown address each have a line", () => {
  const ended = frame({ event: { running: false, last_pass: PASS, note: "the pass failed (OSError); the log says why" } });
  assert.deepEqual(texts(ended), ["the pass failed (OSError); the log says why"]);
  const refused = frame({ pass: "another pass holds the index" });
  assert.deepEqual(texts(refused), ["another pass holds the index"]);
  const same = frame({ event: { running: false, last_pass: PASS, note: "the index is busy" }, pass: "the index is busy" });
  assert.deepEqual(texts(same), ["the index is busy"]);
  assert.deepEqual(texts(frame({ unknownAddress: true })), ["There is no such view here."]);
  assert.equal(passLine({ outcome: "refused", text: "another pass holds the index" }), "another pass holds the index");
  assert.equal(passLine({ outcome: "failed", why: "no answer from the shell" }),
               "The pass could not be started: no answer from the shell.");
  assert.equal(passLine({ outcome: "started" }), null);
  assert.equal(passLine({ outcome: "running" }), null);
});

test("the lines come in one order: the pass, lanes, held files, the listed total, notes, windows, reads, the address", () => {
  const found = frame({
    status: read(status({ lanes: [lane("claude", 72), lane("codex", 8, { state: "offline", reason: "gone" })] }, { held: 1 })),
    limits: read(limits([window({ state: "unavailable", reason: "no reading" })], ["a note"]),
                 { failure: { why: "no answer from the shell" } }),
    listed: { rows: 1, requests: 1, tokens: 1, cost: null, complete: false, unknown_rows: 0, unpriced_tokens: 5,
              unpriced_models: [], harness_cost: null },
    tab: "sessions", pass: "refused", unknownAddress: true,
  });
  assert.equal(found.band.key, "pass");
  assert.deepEqual(found.lines.map((line) => line.key),
                   ["lane:codex", "held", "listed", "note:0", "window:0", "address"]);
  assert.equal(new Set(found.lines.map((line) => line.key)).size, found.lines.length);
  assert.deepEqual(found.failures.map((one) => one.reads.map((read) => read.key)), [["read:0"]]);
});

test("reads that fail for one cause are told once, each cause in the order of its first read", () => {
  const down = { failure: { why: "usage's page server answered 500." } };
  const found = frame({
    limits: read(null, down), daily: read(null, { refused: "no index yet" }),
    others: [{ what: "The models", read: read(null, down), report: false },
             { what: "The Sessions table", read: read(null, down), report: false },
             { what: "The projects", read: read({}), report: false }],
  });
  assert.deepEqual(found.failures, [
    { key: "failed:0", summary: "3 reads failed", cause: "usage's page server answered 500.", more: "Show the 3 reads",
      reads: [{ key: "read:0", what: "The limits", text: "The limits can't be read: usage's page server answered 500." },
              { key: "read:3", what: "The models", text: "The models can't be read: usage's page server answered 500." },
              { key: "read:4", what: "The Sessions table",
                text: "The Sessions table can't be read: usage's page server answered 500." }] },
    { key: "failed:1", summary: "Cost can't be read", cause: "no index yet.", more: null,
      reads: [{ key: "read:2", what: "Cost", text: "Cost can't be read: no index yet." }] },
  ]);
  assert.deepEqual(found.lines, [], "no failed read is a dim line as well");
  assert.deepEqual(frame().failures, []);
  assert.deepEqual(failedReads([]), []);
});

test("the page asks for a pass as it opens only over an index whose last pass is over ten minutes old", () => {
  assert.equal(shouldPass(null, NOW), false);
  assert.equal(shouldPass(status(), NOW), false);
  assert.equal(shouldPass(status({}, { last_pass: NOW - 601 }), NOW), true);
  assert.equal(shouldPass(status({}, { last_pass: null }), NOW), true);
});

test("the Cost rows' report is asked over the 90 days to today", () => {
  assert.equal(costPath("2026-11-08"), "api/daily?since=2026-08-11&until=2026-11-08");
});

const claude = (extra = {}) => window({ harness: "claude", limit_id: "plan", window_minutes: 10080, label: "7d",
  used_percent: 62, resets_at: "2026-11-08T23:00:00Z", opened: "2026-11-01T23:00:00Z",
  observed_at: "2026-11-08T18:06:00Z", ...extra });

test("the harness read most recently leads, with its week when fresh, else its 5-hour", () => {
  const codexWeek = window({ window_minutes: 10080, label: "7d", observed_at: "2026-11-08T18:50:00Z" });
  const codexFive = window({ observed_at: "2026-11-08T18:38:00Z" });
  const claudeFive = claude({ window_minutes: 300, label: "5h", used_percent: 0 });
  const found = leading(limits([claude(), claudeFive, codexFive, codexWeek]));
  assert.equal(found.lead, codexWeek, "Codex's reading is the newest, so Codex leads");
  assert.deepEqual(found.others, [codexFive, claude(), claudeFive]);
  const older = leading(limits([claude(), window({ observed_at: "2026-11-02T10:00:00Z" })]));
  assert.equal(older.lead.harness, "claude", "Claude leads when its reading is the newest");
  assert.equal(leading(limits([claudeFive])).lead, claudeFive, "with no fresh week the 5-hour leads");
  const reported = leading(limits([claude({ seen_at: "2026-11-08T19:00:00Z" }), codexWeek]));
  assert.equal(reported.lead.harness, "claude", "the last report decides, not the first read");
  // A per-model cap, a stale row and a row with no percent lead nothing.
  const none = leading(limits([claude({ limit_id: "opus" }), claude({ state: "reset" }), claude({ used_percent: null })]));
  assert.deepEqual(none, { lead: null, others: [] });
  assert.deepEqual(leading(null), { lead: null, others: [] });
});

test("left and used add to 100, the used part rounded down", () => {
  assert.equal(leftOf(62), 38);
  assert.equal(leftOf(61.7), 39);
  assert.equal(leftOf(0), 100);
  assert.equal(leftOf(104), 0);
});

test("the meter says what is left of the leading window, and its reset unless it fills first", () => {
  const meter = stripMeter(claude(), NOW, TODAY, UTC);
  assert.deepEqual([meter.name, meter.left, meter.value, meter.resets, meter.title],
                   ["Claude", "38% left", 62, "resets 23:00", "3 h 48 m to the reset"]);
  assert.equal(meter.tick, 97);
  assert.match(meter.label, /^Claude 38% left of the week, 97% of the window gone$/);
  const early = stripMeter(claude({ full_at: "2026-11-08T21:00:00Z" }), NOW, TODAY, UTC);
  assert.equal(early.resets, null);
  assert.equal(stripMeter(null, NOW, TODAY, UTC), null);
});

test("the strip's meter takes no tone, also while the window fills before it resets", () => {
  for (const row of [claude(), claude({ full_at: "2026-11-08T21:00:00Z" })]) {
    const meter = stripMeter(row, NOW, TODAY, UTC);
    assert.equal(Object.hasOwn(meter, "tone"), false, JSON.stringify(meter));
  }
});

test("the fill line names the window that fills soonest, the pace and how long before its reset", () => {
  const rows = [claude({ full_at: "2026-11-08T21:00:00Z" }), window({ full_at: "2026-11-08T20:00:00Z" })];
  const line = fillLine(limits(rows), 60, TODAY, UTC);
  assert.equal(line.text, "Codex's 5-hour fills at 20:00 at the last hour's pace, 1 h 10 m before the 21:10 reset");
  assert.equal(fillLine(limits([rows[0]]), 45, TODAY, UTC).text,
               "Claude's week fills at 21:00 at the last 45 minutes' pace, 2 h before the 23:00 reset");
  assert.equal(fillLine(limits([rows[0]]), null, TODAY, UTC).text,
               "Claude's week fills at 21:00, 2 h before the 23:00 reset");
  assert.equal(fillLine(limits([claude()]), 60, TODAY, UTC), null);
});

test("the band holds what went wrong with the index first, then the fill line", () => {
  const filling = read(limits([claude({ full_at: "2026-11-08T21:00:00Z" })]));
  const fill = frame({ limits: filling, recentMinutes: 60 });
  assert.deepEqual([fill.band.kind, fill.band.lead, fill.band.act], ["fill", "Claude's week fills at 21:00", null]);
  assert.equal(frame({ limits: filling, tab: "sessions" }).band.act, "See the pace");
  assert.equal(fill.fill.key, "claude/plan/10080");
  const lanes = [lane("claude", 72), lane("codex", 8, { state: "offline", reason: "its folder can't be listed" })];
  const broken = frame({ limits: filling, status: read(status({ lanes })) });
  assert.deepEqual([broken.band.kind, broken.band.lead, broken.band.rest, broken.band.act],
                   ["index", "Codex not read: offline, its folder can't be listed.", "The plan limits are still current.",
                    "Read again"]);
  assert.equal(broken.fill.lead, "Claude's week fills at 21:00", "Overview still has the fill line");
  assert.equal(frame({}).band, null);
});

test("the strip: Overview alone while nothing is counted, else the fixed tabs, the session tabs and + Open…", () => {
  const tabs = [{ key: "session:claude/s1", label: "planner", title: "planner · atlas" }];
  const full = stripModel({ folders: false, unpriced: ["mystery-9"], counted: true, sessions: tabs });
  assert.deepEqual(full.tabs.map((tab) => tab.label), ["Overview", "Windows", "Sessions", "Projects", "Prices", "planner"]);
  assert.deepEqual([full.tabs[4].mark, full.tabs[4].name], [true, "Prices, one model has no price"]);
  assert.deepEqual([full.tabs[5].closable, full.tabs[0].closable], [true, false]);
  assert.equal(full.open, "+ Open…");
  const small = stripModel({ folders: true, unpriced: [], counted: true, sessions: [] });
  assert.equal(small.tabs[3].label, "Folders");
  assert.equal(small.tabs[4].mark, false);
  assert.deepEqual(stripModel({ folders: false, unpriced: null, counted: false, sessions: tabs }),
                   { tabs: [{ key: "overview", label: "Overview", name: null, mark: false, closable: false, title: null }],
                     open: null });
  assert.equal(stripModel({ folders: false, unpriced: ["a", "b"], counted: true, sessions: [] }).tabs[4].name,
               "Prices, 2 models have no price");
  assert.equal(unpricedPath("2026-11-08"), "api/models?since=2026-10-10&until=2026-11-08");
});

test("the frame's meter is absent on Overview and while nothing is counted", () => {
  const rows = read(limits([claude()]));
  assert.equal(frame({ limits: rows }).meter, null);
  assert.equal(frame({ limits: rows, tab: "sessions" }).meter.left, "38% left");
  assert.equal(frame({ limits: rows, tab: "sessions", status: read(status({}, { requests: 0 })) }).meter, null);
});

test("the status line: when sessions were read, the files, the act, what the costs are and the keys", () => {
  const found = frame({});
  assert.deepEqual(found.status, {
    read: "Sessions read today 19:10, 81 files", files: "81 files: Claude 72, Codex 8, OpenCode 1", running: false,
    lastPass: PASS, act: "Read new sessions", prices: "Costs are API list prices, not a bill",
    keys: "1–5 views, / open a session, w close tab" });
  const running = frame({ event: { running: true, last_pass: PASS, note: null } });
  assert.deepEqual([running.status.read, running.status.act], ["Reading new sessions…", null]);
});

test("+ Open… lists the running sessions first, then the read's, each once, and searches", () => {
  assert.equal(finderPath("2026-11-01T23:00:00Z", TODAY, ""), "api/sessions?since=2026-11-01T23%3A00%3A00Z&top=12");
  assert.equal(finderPath(null, TODAY, " "), "api/sessions?since=2026-11-02&top=12");
  assert.equal(finderPath(null, TODAY, "atl"), "api/sessions?since=2026-08-11&q=atl&top=12");
  const running = [{ harness: "claude", session: "s1", name: "planner" }, { harness: "codex", session: "t1", name: "fixer" }];
  const rows = [{ harness: "claude", session: "s1", name: "planner", cost: "$4.21" },
                { harness: "claude", session: "s2", name: "atlas · started today", cost: "$1.00" }];
  assert.deepEqual(finderItems(running, rows, "").map((item) => [item.session, item.note]),
                   [["s1", "running"], ["t1", "running"], ["s2", "$1.00"]]);
  assert.deepEqual(finderItems(running, rows, "fix").map((item) => item.session), ["t1", "s1", "s2"]);
});

test("a span is said short and never more than it is", () => {
  assert.deepEqual([spanShort(30), spanShort(40 * 60 + 59), spanShort(3600 * 16 + 51 * 60), spanShort(7200),
                    spanShort(86400 * 2 + 3600 * 3), spanShort(86400)],
                   ["under a minute", "40 m", "16 h 51 m", "2 h", "2 d 3 h", "1 d"]);
});

test("the meter sits beside the tabs only on a page wide enough for both", () => {
  assert.equal(meterBeside(1200), true);
  assert.equal(meterBeside(METER_BESIDE_MIN_PX), true);
  assert.equal(meterBeside(METER_BESIDE_MIN_PX - 1), false);
  // A phone: the meter takes a line under the strip.
  assert.equal(meterBeside(358), false);
});

test("the header says which window leads, this window's cost and when the sessions were read", () => {
  const pieces = headerSummary({ lead: claude(), cost: "$412.80", lastPass: at("2026-11-08T15:50:00Z"), today: TODAY }, UTC);
  assert.deepEqual(pieces, [
    { key: "lead", strong: null, text: "Claude's week leads" },
    { key: "cost", strong: "$412.80", text: " this window" },
    { key: "read", strong: null, text: "read 15:50" },
  ]);
  assert.deepEqual(headerSummary({ lead: window(), cost: null, lastPass: null, today: TODAY }, UTC).map((one) => one.text),
                   ["Codex's 5-hour leads"]);
  assert.deepEqual(headerSummary({ lead: null, cost: null, lastPass: null, today: TODAY }, UTC), []);
});

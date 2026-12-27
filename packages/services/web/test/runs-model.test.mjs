import assert from "node:assert/strict";
import test from "node:test";

import {
  closedLaunch, moneyWords, newestRunKey, nextUsageSkip, parseLaunches, parseUsagePage, runLaunch,
  sessionRoute, showsLaunchFacts, usagePath, usageWindow, wantedSessions, WINDOW_DAYS,
} from "../src/runs-model.ts";

const row = (fields = {}) => ({
  id: "services/week", kind: "timer", form: "written", platform: "linux",
  launches_session: true, since: null, last_run: { at: "2026-11-03T10:00:00Z" }, ...fields,
});
const launch = (fields = {}) => ({
  runUnit: "services/week", started: Date.parse("2026-11-03T10:00:05Z") / 1000, name: "Week notes",
  harness: "claude", sessionId: "s-week", ...fields,
});
const sum = (sessionId, cost, complete = true) => ({ harness: "claude", sessionId, cost, complete });
const costs = (...rows) => new Map(rows.map((one) => [`claude/${one.sessionId}`, one]));

test("a marked timer names its newest session and the week's sum", () => {
  const launches = [
    launch({ started: 200, name: "older notes", sessionId: "s-old" }),
    launch({ started: 300, name: "Week notes", sessionId: "s-week" }),
  ];
  const found = closedLaunch(row(), launches, costs(sum("s-week", 0.2), sum("s-old", 0.4)), true);
  assert.equal(found.lead, "last started");
  assert.equal(found.name, "Week notes");
  assert.equal(found.cost, " · $0.60 this week");
  assert.deepEqual(found.link, { text: "Week notes", module: "sessions", route: "claude/s-week" });
});

test("the same session launched twice counts once", () => {
  const launches = [
    launch({ started: 300, sessionId: "s-week" }),
    launch({ started: 200, sessionId: "s-week" }),
  ];
  const found = closedLaunch(row(), launches, costs(sum("s-week", 0.6)), true);
  assert.equal(found.cost, " · $0.60 this week");
});

test("a missing cost, an unfinished cost or a missing session id ends the line after the name", () => {
  const launches = [launch(), launch({ started: 100, name: "other", sessionId: "s-old" })];
  assert.equal(closedLaunch(row(), launches, costs(sum("s-week", 0.6)), true).cost, "");
  assert.equal(closedLaunch(row(), [launch()], costs(sum("s-week", null)), true).cost, "");
  assert.equal(closedLaunch(row(), [launch()], costs(sum("s-week", 0.6, false)), true).cost, "");
  assert.equal(closedLaunch(row(), [launch({ sessionId: null, harness: null })], costs(), true).cost, "");
  const named = closedLaunch(row(), [launch()], null, true);
  assert.equal(named.name, "Week notes");
  assert.equal(named.cost, "");
});

test("without sessions the name is text", () => {
  const found = closedLaunch(row(), [launch()], costs(sum("s-week", 0.6)), false);
  assert.equal(found.link, null);
  assert.equal(found.cost, " · $0.60 this week");
});

test("no launch, an unmarked row and an adopted timer on macOS or Windows show nothing", () => {
  assert.equal(closedLaunch(row(), [], costs(), true), null);
  assert.equal(closedLaunch(row({ launches_session: false }), [launch()], costs(), true), null);
  assert.equal(showsLaunchFacts(row({ form: "adopted", platform: "darwin" })), false);
  assert.equal(showsLaunchFacts(row({ form: "adopted", platform: "win32" })), false);
  assert.equal(closedLaunch(row({ form: "adopted", platform: "darwin" }), [launch()], costs(), true), null);
  assert.equal(showsLaunchFacts(row({ form: "adopted", platform: "linux" })), true);
  assert.equal(closedLaunch(row({ kind: "daemon", launches_session: false }), [launch()], costs(), true), null);
});

test("a marked daemon names the session", () => {
  const daemon = row({ kind: "daemon", last_run: null, since: "2026-11-03T09:00:00Z" });
  const found = closedLaunch(daemon, [launch({ name: "Daemon notes" })], null, false);
  assert.equal(found.name, "Daemon notes");
  assert.equal(found.cost, "");
});

test("a launch with no name, no unit or no start is left out, and a bad body is not a list", () => {
  const body = { sessions: [
    { run_unit: "services/week", started_at: "2026-11-03T10:00:00Z", name: "kept", harness: "claude", session_id: "s1" },
    { run_unit: "services/week", started_at: "2026-11-03T11:00:00Z", name: "  ", harness: "claude", session_id: "s2" },
    { run_unit: "", started_at: "2026-11-03T11:00:00Z", name: "no unit" },
    { run_unit: "services/week", started_at: "Tuesday", name: "bad time" },
    { run_unit: "services/week", started_at: "2026-11-03T09:00:00Z", name: "earlier" },
  ] };
  const parsed = parseLaunches(body);
  assert.deepEqual(parsed.map((one) => one.name), ["kept", "earlier"]);
  assert.equal(parseLaunches({ sessions: [] }).length, 0);
  assert.equal(parseLaunches({}), null);
  assert.equal(parseLaunches(null), null);
});

test("a finished run names the newest launch between its start and its end, both included", () => {
  const run = { at: "2026-11-03T10:00:00Z", seconds: 30 };
  const start = Date.parse(run.at) / 1000;
  const launches = [
    launch({ started: start - 1, name: "before" }),
    launch({ started: start, name: "at the start", sessionId: "s-start" }),
    launch({ started: start + 30, name: "at the end", sessionId: "s-end" }),
    launch({ started: start + 10, name: "middle" }),
    launch({ started: start + 31, name: "after" }),
  ];
  const named = runLaunch(run, launches, true);
  assert.equal(named.name, "at the end");
  assert.equal(named.tail, ", and 2 more");
  assert.equal(named.link.route, "claude/s-end");
  assert.equal(runLaunch(run, [launch({ started: start + 31, name: "after" })], true), null);
});

test("a short run includes a launch late in its final second", () => {
  const run = { at: "2026-11-03T10:00:00Z", seconds: 0.4 };
  const launches = parseLaunches({ sessions: [
    { run_unit: "services/week", started_at: "2026-11-03T10:00:00.900123Z", name: "Week notes" },
  ] });
  assert.equal(runLaunch(run, launches, false)?.name, "Week notes");
});

test("a run that has not ended names its newest launch from the start on", () => {
  const run = { at: "2026-11-03T10:00:00Z", seconds: null };
  const start = Date.parse(run.at) / 1000;
  const named = runLaunch(run, [
    launch({ started: start - 1, name: "before" }),
    launch({ started: start + 5, name: "during" }),
    launch({ started: start + 50, name: "later" }),
  ], false);
  assert.equal(named.name, "later");
  assert.equal(named.tail, ", and 1 more");
  assert.equal(named.link, null);
  assert.equal(runLaunch({ at: null, seconds: null }, [launch()], true), null);
});

test("the newest-run key ignores an unmarked row and changes with the newest run", () => {
  const timer = row();
  const daemon = row({ id: "services/agent", kind: "daemon", last_run: null, since: "2026-11-03T09:00:00Z" });
  const quiet = row({ id: "services/quiet", launches_session: false });
  const first = newestRunKey([quiet, daemon, timer]);
  assert.equal(first, newestRunKey([timer, daemon]));
  assert.notEqual(first, newestRunKey([timer, { ...daemon, since: "2026-11-03T09:05:00Z" }]));
  assert.notEqual(first, newestRunKey([{ ...timer, last_run: { at: "2026-11-03T11:00:00Z" } }]));
  assert.equal(newestRunKey([quiet]), "");
});

test("usage is asked for the same seven days, a page at a time, until the wanted sessions are found", () => {
  const now = Date.parse("2026-11-10T12:00:00Z");
  const window = usageWindow(now);
  assert.equal(window.since, "2026-11-03T12:00:00.000Z");
  assert.equal(window.until, "2026-11-10T12:00:01.000Z");
  assert.equal(WINDOW_DAYS, 7);
  const path = usagePath(window.since, window.until, 0);
  assert.match(path, /^api\/sessions\?/);
  const query = new URLSearchParams(path.slice("api/sessions?".length));
  assert.equal(query.get("top"), "500");
  assert.equal(query.get("skip"), "0");
  assert.equal(query.get("since"), window.since);
  assert.equal(query.get("until"), window.until);
  const launches = [launch(), launch({ runUnit: "services/other", sessionId: "s-other" })];
  assert.deepEqual([...wantedSessions(launches, new Set(["services/week"]))], ["claude/s-week"]);
  const page = parseUsagePage({
    rows: [{ harness: "claude", session_id: "s-week", cost: 0.6, complete: true }, { harness: "claude" }],
    more: 1,
  });
  assert.equal(page.rows.length, 1);
  assert.equal(page.more, 1);
  assert.equal(parseUsagePage({ rows: [] }), null);
  const full = { rows: Array.from({ length: 500 }, () => ({})), more: 1 };
  const wanted = new Set(["claude/s-week"]);
  assert.equal(nextUsageSkip(0, full, wanted, new Set()), 500);
  assert.equal(nextUsageSkip(500, { rows: [{}], more: 0 }, wanted, new Set()), null);
  assert.equal(nextUsageSkip(0, full, wanted, wanted), null);
  assert.equal(sessionRoute("claude", "a/b"), "claude/a%2Fb");
});

test("money reads as usage shows it", () => {
  assert.equal(moneyWords(0), "$0.00");
  assert.equal(moneyWords(0.004), "<$0.01");
  assert.equal(moneyWords(0.6), "$0.60");
  assert.equal(moneyWords(12.3), "$12.30");
  assert.equal(moneyWords(1000), "$1,000");
  assert.equal(moneyWords(1234.4), "$1,234");
});

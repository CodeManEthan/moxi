import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { duration, noRawTimes, times, timesFor } from "../src/times.ts";

// The core's case table, which `moxi.times` is held to as well.
const CASES = JSON.parse(readFileSync(new URL("../../../moxi/tests/time_cases.json", import.meta.url), "utf8"));
const OPTIONS = { show_seconds: "showSeconds", say_today: "sayToday", words: "words" };

function optionsOf(c) {
  const out = {};
  for (const [name, value] of Object.entries(c.options ?? {})) {
    assert.ok(name in OPTIONS, `the table's option ${name} has a name here`);
    out[OPTIONS[name]] = value;
  }
  if ("now" in c) out.now = c.now;
  return out;
}

test("every form case of the table gives its text", () => {
  for (const c of CASES.cases) {
    const shown = timesFor({ zone: c.zone, clock: c.clock });
    const options = optionsOf(c);
    const text = c.form === "day" ? shown.day(c.at) : shown[c.form](c.at, options);
    assert.equal(text, c.text, JSON.stringify(c));
  }
});

test("the table holds words on near and date", () => {
  const worded = CASES.cases.filter((c) => c.options?.words);
  assert.deepEqual([...new Set(worded.map((c) => c.form))].sort(), ["date", "near"]);
  assert.ok(worded.some((c) => c.text.startsWith("yesterday")));
  assert.ok(worded.some((c) => c.text.startsWith("tomorrow")));
});

test("every time of day case of the table gives its text or refuses", () => {
  for (const c of CASES.times_of_day) {
    if (c.form === "time_of_day") {
      assert.equal(timesFor({ zone: "UTC", clock: c.clock }).timeOfDay(c.input), c.text, JSON.stringify(c));
    } else if (c.error) {
      assert.throws(() => times.parseTimeOfDay(c.input), RangeError, JSON.stringify(c));
    } else {
      assert.equal(times.parseTimeOfDay(c.input), c.text, JSON.stringify(c));
    }
  }
});

test("every duration case of the table gives its text", () => {
  for (const c of CASES.durations) {
    const text = "length_s" in c ? duration(c.length_s) : duration(null, { start: c.start, end: c.end });
    assert.equal(text, c.text, JSON.stringify(c));
  }
});

test("a duration that is no finite number is no length", () => {
  for (const length of [NaN, Infinity, -Infinity]) {
    assert.equal(duration(length), "0m");
    assert.equal(duration(null, { start: 0, end: length }), "0m");
  }
});

test("a zone the browser doesn't know shows the time in the browser's own", () => {
  const own = timesFor({ clock: "24-hour" });
  const unknown = timesFor({ zone: "Mars/Base", clock: "24-hour" });
  for (const at of [0, 1_794_172_350, "2026-11-08T19:12:30Z"]) {
    assert.equal(unknown.moment(at, { showSeconds: true }), own.moment(at, { showSeconds: true }));
  }
});

test("no clock, or one that is neither, is the browser's own", () => {
  const cycle = new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hourCycle;
  const own = cycle === "h11" || cycle === "h12" ? "12-hour" : "24-hour";
  const expected = timesFor({ zone: "UTC", clock: own }).clock("2026-11-08T19:12:30Z");
  assert.equal(timesFor({ zone: "UTC" }).clock("2026-11-08T19:12:30Z"), expected);
  assert.equal(timesFor({ zone: "UTC", clock: "13-hour" }).clock("2026-11-08T19:12:30Z"), expected);
});

test("times reads the root's zone and clock at each call", (t) => {
  const dataset = { timeZone: "Asia/Kolkata", clock: "12-hour" };
  globalThis.document = { documentElement: { dataset } };
  t.after(() => { delete globalThis.document; });
  assert.equal(times.clock("2026-11-08T19:12:30Z"), "12:42 AM");
  dataset.timeZone = "America/Chicago";
  dataset.clock = "24-hour";
  assert.equal(times.clock("2026-11-08T19:12:30Z"), "13:12");
  assert.equal(times.near("2026-11-07T21:34:00Z", { now: "2026-11-08T20:00:00Z", words: true }), "yesterday 15:34");
});

test("times with no root, or a root with no settings, uses the browser's own", (t) => {
  const own = timesFor({}).moment(1_794_172_350, { showSeconds: true });
  assert.equal(times.moment(1_794_172_350, { showSeconds: true }), own);
  globalThis.document = { documentElement: { dataset: {} } };
  t.after(() => { delete globalThis.document; });
  assert.equal(times.moment(1_794_172_350, { showSeconds: true }), own);
});

test("a moment given as no time comes back as given", () => {
  const shown = timesFor({ zone: "UTC", clock: "24-hour" });
  for (const at of ["never", "-", "2026-11-08T19:12:30", "2026-02-30T10:00:00Z", NaN]) {
    assert.equal(shown.clock(at), String(at));
    assert.equal(shown.near(at), String(at));
    assert.equal(shown.date(at), String(at));
  }
});

test("noRawTimes refuses a raw stamp, and the other clock's time", () => {
  noRawTimes("cold since yesterday 9:34 PM, until 12:05 AM", "12-hour");
  noRawTimes("cold since yesterday 21:34, until 00:05", "24-hour");
  noRawTimes("3 of 12:45 is fine", "24-hour");
  assert.throws(() => noRawTimes("at 2026-11-08T14:03", "24-hour"), /a raw time/);
  assert.throws(() => noRawTimes("at 14:03Z", "24-hour"), /a raw time/);
  assert.throws(() => noRawTimes("at 14:03 UTC", "24-hour"), /a raw time/);
  assert.throws(() => noRawTimes("at 7:12 PM", "24-hour"), /a 12-hour time/);
  assert.throws(() => noRawTimes("at 19:12", "12-hour"), /a 24-hour time/);
  assert.throws(() => noRawTimes("at 08:52", "12-hour"), /a 24-hour time/);
});

import assert from "node:assert/strict";
import test from "node:test";

import {
  addDays, dateWord, dayPart, dayWord, daysFrom, daysOf, isDay, monthWord, noonIn, seconds, startWord, weekday,
  whenWord,
} from "../src/days.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

/** A clock that reads every moment in UTC, on 24 hours. */
const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (iso) => Date.parse(iso) / 1000;
const TODAY = "2026-11-08";    // a Sunday

test("a time on today's date stands alone", () => {
  assert.equal(whenWord(at("2026-11-08T21:34:00Z"), TODAY, UTC), "21:34");
  assert.equal(whenWord(at("2026-11-08T00:00:00Z"), TODAY, UTC), "00:00");
  assert.equal(whenWord(at("2026-11-08T23:59:59Z"), TODAY, UTC), "23:59");
});

test("each side of midnight is yesterday and tomorrow", () => {
  assert.equal(whenWord(at("2026-11-07T23:59:59Z"), TODAY, UTC), "yesterday 23:59");
  assert.equal(whenWord(at("2026-11-07T00:00:00Z"), TODAY, UTC), "yesterday 00:00");
  assert.equal(whenWord(at("2026-11-09T00:00:00Z"), TODAY, UTC), "tomorrow 00:00");
  assert.equal(whenWord(at("2026-11-09T17:51:00Z"), TODAY, UTC), "tomorrow 17:51");
});

test("within six days either side a day is its weekday, and past that its date", () => {
  assert.equal(whenWord(at("2026-11-10T22:29:00Z"), TODAY, UTC), "Tue 22:29");
  assert.equal(whenWord(at("2026-11-11T23:58:00Z"), TODAY, UTC), "Wed 23:58");
  assert.equal(whenWord(at("2026-11-14T08:00:00Z"), TODAY, UTC), "Sat 08:00");
  assert.equal(whenWord(at("2026-11-15T08:00:00Z"), TODAY, UTC), "Nov 15 08:00");
  assert.equal(whenWord(at("2026-11-06T08:00:00Z"), TODAY, UTC), "Fri 08:00");
  assert.equal(whenWord(at("2026-11-02T08:00:00Z"), TODAY, UTC), "Mon 08:00");
  assert.equal(whenWord(at("2026-11-01T08:52:00Z"), TODAY, UTC), "Nov 1 08:52");
  assert.equal(whenWord(at("2025-11-03T08:52:00Z"), TODAY, UTC), "2025-11-03 08:52");
});

test("the day turns with the server's today, not with the moment", () => {
  const moment = at("2026-11-08T23:30:00Z");
  assert.equal(whenWord(moment, "2026-11-08", UTC), "23:30");
  assert.equal(whenWord(moment, "2026-11-09", UTC), "yesterday 23:30");
  assert.equal(whenWord(moment, "2026-11-07", UTC), "tomorrow 23:30");
});

test("the month and the year turn like any day", () => {
  assert.equal(whenWord(at("2026-10-31T23:00:00Z"), "2026-11-01", UTC), "yesterday 23:00");
  assert.equal(whenWord(at("2027-01-01T01:00:00Z"), "2026-12-31", UTC), "tomorrow 01:00");
  assert.equal(whenWord(at("2026-12-28T01:00:00Z"), "2027-01-02", UTC), "Mon 01:00");
});

test("today is named only when asked, for a line that holds another day", () => {
  assert.equal(whenWord(at("2026-11-08T11:00:00Z"), TODAY, UTC, true), "today 11:00");
  assert.equal(whenWord(at("2026-11-07T11:00:00Z"), TODAY, UTC, true), "yesterday 11:00");
  assert.equal(dayPart(at("2026-11-08T11:00:00Z"), TODAY, UTC), null);
  assert.equal(dayPart(at("2026-11-09T11:00:00Z"), TODAY, UTC), "tomorrow");
});

test("with no today held, a moment is its time and no day is said", () => {
  assert.equal(whenWord(at("2026-11-03T08:52:00Z"), null, UTC), "08:52");
  assert.equal(whenWord(at("2026-11-03T08:52:00Z"), null, UTC, true), "08:52");
  assert.equal(dayPart(at("2026-11-03T08:52:00Z"), null, UTC), null);
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-08T12:00:00Z");

test("a day against today, and a date alone", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  assert.equal(dayWord("2026-11-08", TODAY, UTC), "today");
  assert.equal(dayWord("2026-11-07", TODAY, UTC), "yesterday");
  assert.equal(dayWord("2026-11-09", TODAY, UTC), "tomorrow");
  assert.equal(dayWord("2026-11-04", TODAY, UTC), "Wed");
  assert.equal(dayWord("2026-11-01", TODAY, UTC), "Nov 1");
  assert.equal(dayWord("2026-10-10", TODAY, UTC), "Oct 10");
  assert.equal(dateWord("2026-10-10", UTC), "Oct 10");
  assert.equal(dateWord("2026-01-01", UTC), "Jan 1");
  assert.equal(dateWord("not a day", UTC), "not a day");
  assert.equal(monthWord("2026-10", UTC), "Oct 2026");
  assert.equal(monthWord("2026-13", UTC), "2026-13");
});

test("days are counted and stepped by the calendar", () => {
  assert.equal(addDays("2026-11-01", -1), "2026-10-31");
  assert.equal(addDays("2028-02-28", 1), "2028-02-29");
  assert.equal(daysFrom("2026-10-10", "2026-11-08"), 29);
  assert.equal(daysFrom("2026-11-08", "2026-11-07"), -1);
  assert.deepEqual(daysOf("2026-10-30", "2026-11-01"), ["2026-10-30", "2026-10-31", "2026-11-01"]);
  assert.deepEqual(daysOf("2026-11-02", "2026-11-01"), []);
});

test("an ISO time is epoch seconds, and nothing else is a time", () => {
  assert.equal(seconds("2026-11-08T21:34:00Z"), 1794173640);
  assert.equal(seconds(null), null);
  assert.equal(seconds("soon"), null);
});

test("the words follow the zone and clock handed in, away from this browser's own", () => {
  const kolkata = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
  const moment = at("2026-11-08T21:34:00Z");
  assert.equal(whenWord(moment, "2026-11-09", kolkata), "3:04 AM");
  assert.equal(dayWord("2026-11-09", "2026-11-09", kolkata), "today");
});

test("today is the shown zone's today, in a zone a day ahead of UTC's noon", () => {
  for (const zone of ["Pacific/Auckland", "Pacific/Kiritimati", "Pacific/Tongatapu", "Pacific/Chatham"]) {
    const ahead = timesFor({ zone, clock: "24-hour" });
    const today = "2026-12-01";    // a Tuesday
    const two = noonIn(today, ahead) + 2 * 3600;
    assert.equal(ahead.day(two), today, zone);
    assert.equal(whenWord(two, today, ahead), "14:00", zone);
    assert.equal(startWord(two, today, ahead), "today 14:00", zone);
    assert.equal(weekday(today, ahead), "Tue", zone);
    assert.equal(dayWord("2026-11-30", today, ahead), "yesterday", zone);
    assert.equal(dayWord(today, today, ahead), "today", zone);
  }
});

test("a day's noon is 12:00 in the shown zone, on that day", () => {
  for (const zone of ["UTC", "America/Los_Angeles", "Asia/Dhaka", "Asia/Tokyo", "Australia/Sydney",
                      "Pacific/Auckland", "Pacific/Kiritimati", "Asia/Kathmandu", "Pacific/Pago_Pago"]) {
    for (const clock of ["24-hour", "12-hour"]) {
      const times = timesFor({ zone, clock });
      const noon = noonIn("2026-12-01", times);
      assert.equal(times.day(noon), "2026-12-01", `${zone} ${clock}`);
      assert.equal(times.parseTimeOfDay(times.clock(noon)), "12:00", `${zone} ${clock}`);
    }
  }
  assert.ok(Number.isNaN(noonIn("soon", UTC)));
});

test("a value that is not a day can't be moved: no day is said, and nothing is thrown", () => {
  for (const not of ["", "today", "2026-11", "2026-11-08T00:00:00Z", "2026-13-40"]) {
    assert.equal(isDay(not), false, not);
    assert.equal(addDays(not, -29), null, not);
    assert.deepEqual(daysOf(not, TODAY), [], not);
    assert.deepEqual(daysOf(TODAY, not), [], not);
  }
  assert.equal(isDay(TODAY), true);
  assert.equal(isDay(null), false);
  assert.equal(addDays(TODAY, -29), "2026-10-10");
});

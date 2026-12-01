import assert from "node:assert/strict";
import test from "node:test";

import { noRawTimes, timesFor } from "../../../ui/web/src/times.ts";

import { dayWord, homeForm, kindName, kindPhrase, kindWord, lastActive } from "../src/words.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (iso) => Date.parse(iso) / 1000;

test("a day against today", () => {
  const now = at("2026-11-15T19:30:00Z"); // a Sunday
  const noon = (day) => at(`${day}T12:00:00Z`);
  assert.equal(dayWord(noon("2026-11-15"), now, UTC), "today");
  assert.equal(dayWord(noon("2026-11-14"), now, UTC), "yesterday");
  assert.equal(dayWord(noon("2026-11-16"), now, UTC), "tomorrow");
  assert.equal(dayWord(noon("2026-11-13"), now, UTC), "Fri");
  assert.equal(dayWord(noon("2026-11-09"), now, UTC), "Mon");
  assert.equal(dayWord(noon("2026-11-08"), now, UTC), "Nov 8");
  assert.equal(dayWord(noon("2026-10-10"), now, UTC), "Oct 10");
  assert.equal(dayWord(noon("2026-11-21"), now, UTC), "Sat");
  assert.equal(dayWord(noon("2026-11-22"), now, UTC), "Nov 22");
  assert.equal(dayWord(noon("2025-12-30"), now, UTC), "2025-12-30");
});

test("a moment on today's date is its time alone, any other with its day", () => {
  const now = at("2026-11-15T19:30:00Z");
  assert.equal(lastActive(at("2026-11-15T19:09:00Z"), now, UTC), "last active 19:09");
  assert.equal(lastActive(at("2026-11-14T22:10:00Z"), now, UTC), "last active yesterday 22:10");
  assert.equal(lastActive(at("2026-11-13T22:10:00Z"), now, UTC), "last active Fri 22:10");
  assert.equal(lastActive(at("2026-10-10T08:52:00Z"), now, UTC), "last active Oct 10 08:52");
  assert.equal(lastActive(at("2025-10-10T08:52:00Z"), now, UTC), "last active 2025-10-10 08:52");
});

test("day words each side of midnight", () => {
  const justAfter = at("2026-11-15T00:01:00Z");
  assert.equal(lastActive(at("2026-11-14T23:59:00Z"), justAfter, UTC), "last active yesterday 23:59");
  assert.equal(lastActive(at("2026-11-15T00:00:00Z"), justAfter, UTC), "last active 00:00");
  const justBefore = at("2026-11-14T23:59:00Z");
  assert.equal(lastActive(at("2026-11-14T00:00:00Z"), justBefore, UTC), "last active 00:00");
  assert.equal(lastActive(at("2026-11-13T23:59:00Z"), justBefore, UTC), "last active yesterday 23:59");
  assert.equal(lastActive(at("2026-11-15T00:00:00Z"), justBefore, UTC), "last active tomorrow 00:00",
               "a clock a minute ahead of the browser's");
  assert.equal(dayWord(at("2026-11-14T23:59:00Z"), justAfter, UTC), "yesterday");
});

test("the shown zone decides the day, and the clock the time", () => {
  const kolkata = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
  const now = at("2026-11-14T19:00:00Z"); // 00:30 on the 15th in Kolkata
  const text = lastActive(at("2026-11-14T18:40:00Z"), now, kolkata);
  assert.equal(text, "last active 12:10 AM");
  noRawTimes(text, "12-hour");
  assert.equal(lastActive(at("2026-11-14T18:40:00Z"), now, UTC), "last active 18:40");
  assert.equal(lastActive(at("2026-11-14T12:00:00Z"), now, kolkata), "last active yesterday 5:30 PM");
  assert.equal(dayWord(at("2026-11-14T18:40:00Z"), now, kolkata), "today");
  const later = timesFor({ zone: "Asia/Kolkata", clock: "24-hour" });
  assert.equal(lastActive(at("2026-11-14T12:00:00Z"), now, later), "last active yesterday 17:30");
});

test("a root in ~ form under the home, in full elsewhere", () => {
  const home = "/home/me";
  assert.equal(homeForm("/home/me", home), "~");
  assert.equal(homeForm("/home/me/", home), "~");
  assert.equal(homeForm("/home/me/code/atlas-api", home), "~/code/atlas-api");
  assert.equal(homeForm("/home/me2", home), "/home/me2");
  assert.equal(homeForm("/home/me2/code", home), "/home/me2/code");
  assert.equal(homeForm("/home/ME/code", home), "/home/ME/code", "a POSIX home is compared with case");
  assert.equal(homeForm("/srv/code", home), "/srv/code");
  assert.equal(homeForm("/home", home), "/home");
  assert.equal(homeForm("/home/me/code", "/home/me/"), "~/code", "a home with a trailing separator");
  assert.equal(homeForm("/home/me\\x", home), "/home/me\\x", "a backslash is no separator off Windows");
});

test("no home writes every root in full", () => {
  assert.equal(homeForm("/home/me/code", null), "/home/me/code");
  assert.equal(homeForm("/home/me/code", ""), "/home/me/code");
  assert.equal(homeForm("/x", "/"), "/x");
});

test("a Windows home is compared without case, either separator", () => {
  const home = "C:\\Users\\Me";
  assert.equal(homeForm("C:\\Users\\Me", home), "~");
  assert.equal(homeForm("c:\\users\\me\\code\\atlas", home), "~\\code\\atlas");
  assert.equal(homeForm("C:\\Users\\ME/code", home), "~/code");
  assert.equal(homeForm("C:\\Users\\Me2\\code", home), "C:\\Users\\Me2\\code");
  assert.equal(homeForm("D:\\Users\\Me\\code", home), "D:\\Users\\Me\\code");
  assert.equal(homeForm("\\\\srv\\home\\me\\code", "\\\\SRV\\home\\me"), "~\\code");
});

test("kind words", () => {
  assert.equal(kindWord("project"), null);
  assert.equal(kindWord("agent"), "agent's home");
  assert.equal(kindWord("topic"), "topic");
  assert.equal(kindPhrase("project"), "a code project");
  assert.equal(kindPhrase("agent"), "an agent's home");
  assert.equal(kindPhrase("topic"), "topic");
  assert.equal(kindName("project"), "code project");
  assert.equal(kindName("agent"), "agent's home");
  assert.equal(kindName("topic"), "topic");
});

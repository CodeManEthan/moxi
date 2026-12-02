import assert from "node:assert/strict";
import test from "node:test";

import { bandEntries, isCurrent, isHomeRoute, loadPanel, pageName, settingsShown, topName, where } from "../src/shell.ts";

test("the URL names the module and the route", () => {
  assert.deepEqual(where("/m/ui/"), { module: "ui", route: "", windowed: false });
  assert.deepEqual(where("/m/fixture/a/b"), { module: "fixture", route: "a/b", windowed: false });
  assert.deepEqual(where("/w/fixture/a/b"), { module: "fixture", route: "a/b", windowed: true });
  assert.equal(where("/m/Bad/"), null);
  assert.equal(where("/m/ui"), null);
  assert.equal(where("/elsewhere"), null);
});

const page = (title, group, order) => ({ title, group, order });
const mod = (name, title, group, order) => ({ name, page: page(title, group, order), refused: null });
const names = (entries) => entries.map((e) => `${e.group}:${e.module}/${e.route}:${e.title}`);

test("the band: Home first, each group by order then title, Modules last", () => {
  const entries = bandEntries([
    mod("zeta", "Zeta", "setup", 10),
    mod("beta", "Beta", "daily", 30),
    mod("ui", "Modules", "setup", 500),
    mod("delta", "Delta", "daily", 30),
    mod("alpha", "Alpha", "daily", 40),
    mod("gamma", "Gamma", "daily", 5),
    mod("eta", "Eta", "setup", 5),
    { name: "nopage", page: null, refused: "its script is missing" },
  ]);
  assert.deepEqual(names(entries), [
    "daily:ui/:Home", "daily:gamma/:Gamma", "daily:beta/:Beta", "daily:delta/:Delta", "daily:alpha/:Alpha",
    "setup:eta/:Eta", "setup:zeta/:Zeta", "setup:ui/modules:Modules"]);
});

test("a page with a wrong or absent group is in setup, and one with no order is at 500", () => {
  const entries = bandEntries([
    mod("alpha", "Alpha", "dialy", 10),
    mod("beta", "Beta", null, null),
    mod("gamma", "Gamma", "setup", 499),
    mod("delta", "Delta", "setup", 501),
    { name: "eta", page: { title: "Eta" }, refused: null },
  ]);
  assert.deepEqual(names(entries), [
    "daily:ui/:Home", "setup:alpha/:Alpha", "setup:gamma/:Gamma", "setup:beta/:Beta", "setup:eta/:Eta",
    "setup:delta/:Delta", "setup:ui/modules:Modules"]);
});

test("a page leaves the band while a module its band_unless names is present, and comes back without it", () => {
  const live = { name: "turns", page: { title: "Live sessions", group: "daily", order: 25, band_unless: ["sessions"] },
                 refused: null };
  const sessions = mod("sessions", "Sessions", "daily", 20);
  assert.deepEqual(names(bandEntries([live, sessions])),
                   ["daily:ui/:Home", "daily:sessions/:Sessions", "setup:ui/modules:Modules"]);
  assert.deepEqual(names(bandEntries([live])),
                   ["daily:ui/:Home", "daily:turns/:Live sessions", "setup:ui/modules:Modules"]);
  // A present module counts with no page of its own, or with its page refused.
  const bare = { name: "sessions", page: null, refused: "its script page.js is not an asset of its module's page" };
  assert.deepEqual(names(bandEntries([live, bare])), ["daily:ui/:Home", "setup:ui/modules:Modules"]);
  // A page that names no module, an empty list or one not present keeps its entry.
  for (const band_unless of [null, [], ["memory"]]) {
    const page = { ...live, page: { ...live.page, band_unless } };
    assert.deepEqual(names(bandEntries([page, sessions])).includes("daily:turns/:Live sessions"), true);
  }
  // The top line still names the page its address opens.
  assert.equal(pageName({ module: "turns", route: "" }, [live, sessions]), "Live sessions");
});

test("the band holds the shell's own two pages with no module, and never Settings", () => {
  assert.deepEqual(names(bandEntries([])), ["daily:ui/:Home", "setup:ui/modules:Modules"]);
  const full = bandEntries([mod("ui", "Modules", "setup", 500), mod("alpha", "Settings", "daily", 1)]);
  assert.deepEqual(full.filter((e) => e.module === "ui").map((e) => e.route), ["", "modules"]);
});

test("the current entry: the module's page, and on the shell's own routes Home or Modules only", () => {
  const home = { module: "ui", route: "" };
  const modules = { module: "ui", route: "modules" };
  const alpha = { module: "alpha", route: "" };
  const current = (path) => [home, modules, alpha].filter((entry) => isCurrent(entry, where(path)))
    .map((entry) => `${entry.module}/${entry.route}`);
  assert.deepEqual(current("/m/ui/"), ["ui/"]);
  assert.deepEqual(current("/m/ui/box/resume/sess-1"), ["ui/"]);
  assert.deepEqual(current("/m/ui/box/name/planner/"), ["ui/"]);
  assert.deepEqual(current("/m/ui/box/project/billing-export"), ["ui/"]);
  assert.deepEqual(current("/m/ui/modules"), ["ui/modules"]);
  assert.deepEqual(current("/m/ui/settings"), []);
  assert.deepEqual(current("/m/ui/settings/alpha"), []);
  assert.deepEqual(current("/m/alpha/"), ["alpha/"]);
  assert.deepEqual(current("/m/alpha/deep/route"), ["alpha/"]);
  assert.deepEqual(current("/elsewhere"), []);
});

test("the page's name on every route, and none where the shell shows a message", () => {
  const mods = [mod("ui", "Modules", "setup", 500), mod("alpha", "Alpha", "daily", 1),
                { name: "nopage", page: null, refused: null }];
  const name = (path) => pageName(where(path), mods);
  assert.equal(name("/m/ui/"), "Home");
  assert.equal(name("/m/ui/box/resume/sess-1"), "Home");
  assert.equal(name("/m/ui/box/name/a%2Fb"), "Home");
  assert.equal(name("/m/ui/box/project/billing-export/"), "Home");
  assert.equal(name("/m/ui/modules"), "Modules");
  assert.equal(name("/m/ui/settings"), "Settings");
  assert.equal(name("/m/ui/settings/alpha"), "Settings");
  assert.equal(name("/m/ui/settingsx"), null);
  assert.equal(name("/m/ui/box/resume"), null);
  assert.equal(name("/m/ui/box/other/sess-1"), null);
  assert.equal(name("/m/ui/box/resume/a/b"), null);
  assert.equal(name("/m/ui/elsewhere"), null);
  assert.equal(isHomeRoute(""), true);
  assert.equal(isHomeRoute("box/resume/sess-1"), true);
  assert.equal(isHomeRoute("box/nope/sess-1"), false);
  assert.equal(name("/m/alpha/"), "Alpha");
  assert.equal(name("/m/alpha/a/b"), "Alpha");
  assert.equal(name("/m/nopage/"), null);
  assert.equal(name("/m/missing/"), null);
  assert.equal(name("/elsewhere"), null);
});

test("on the phone the top line names Home on a settings route, and every other page as the desk does", () => {
  const mods = [mod("ui", "Modules", "setup", 500), mod("alpha", "Alpha", "daily", 1)];
  const top = (path, gateway) => topName(gateway, where(path), mods);
  assert.equal(top("/m/ui/settings", true), "Home");
  assert.equal(top("/m/ui/settings/alpha", true), "Home");
  assert.equal(top("/m/ui/settings", false), "Settings");
  for (const path of ["/m/ui/", "/m/ui/box/resume/sess-1", "/m/ui/modules", "/m/alpha/", "/m/ui/settingsx", "/elsewhere"]) {
    assert.equal(top(path, true), pageName(where(path), mods), path);
  }
});

test("the top line's Settings is hidden on the Settings page and on the phone, and shown elsewhere", () => {
  const shown = (path, gateway = false) => settingsShown(gateway, where(path));
  for (const path of ["/m/ui/", "/m/ui/box/name/planner", "/m/ui/modules", "/m/alpha/", "/m/ui/settingsx", "/elsewhere"]) {
    assert.equal(shown(path), true, path);
    assert.equal(shown(path, true), false, path);
  }
  for (const path of ["/m/ui/settings", "/m/ui/settings/", "/m/ui/settings/alpha/more", "/m/ui/settings/changed"]) {
    assert.equal(shown(path), false, path);
  }
});

/** A `place` that gives each answer in turn, counting its calls. */
const placer = (...answers) => {
  const calls = { n: 0 };
  const place = async () => {
    const answer = answers[calls.n++];
    if (answer instanceof Error) throw answer;
    return answer;
  };
  return { place, calls };
};
const panel = () => ({ removed: false, remove() { this.removed = true; } });
const DID_NOT_LOAD = { title: "fixture's panel did not load",
                       lines: ["fixture's panel script could not be loaded. Run moxi doctor fixture to see why."] };

test("a panel placed at once is not checked or tried again", async () => {
  const el = panel();
  const { place, calls } = placer(el);
  let checks = 0;
  const load = await loadPanel("fixture", place, async () => { checks += 1; return null; }, () => true);
  assert.deepEqual(load, { placed: el });
  assert.equal(calls.n, 1);
  assert.equal(checks, 0);
});

test("a panel script found fine after a failed load gets one more try, which places it", async () => {
  const el = panel();
  const { place, calls } = placer(null, el);
  let checks = 0;
  const load = await loadPanel("fixture", place, async () => { checks += 1; return null; }, () => true);
  assert.deepEqual(load, { placed: el });
  assert.equal(calls.n, 2);
  assert.equal(checks, 1);
});

test("one more try that fails too says the panel did not load, with no third", async () => {
  const { place, calls } = placer(null, new Error("dropped again"), panel());
  const quiet = console.error;
  console.error = () => {};
  try {
    const load = await loadPanel("fixture", place, async () => null, () => true);
    assert.deepEqual(load, { error: DID_NOT_LOAD });
  } finally {
    console.error = quiet;
  }
  assert.equal(calls.n, 2);
});

test("a failure the check names is shown, with no second try", async () => {
  const found = { title: "fixture's page server did not start", lines: ["exit 1"] };
  const { place, calls } = placer(null, panel());
  const load = await loadPanel("fixture", place, async () => found, () => true);
  assert.deepEqual(load, { error: found });
  assert.equal(calls.n, 1);
});

test("a load another one replaced during the check gives nothing and no second try", async () => {
  let shown = true;
  const { place, calls } = placer(null, panel());
  const check = async () => { shown = false; return null; };
  assert.equal(await loadPanel("fixture", place, check, () => shown), null);
  assert.equal(calls.n, 1);
});

test("a load another one replaced during the second try gives nothing and removes its panel", async () => {
  let shown = true;
  const el = panel();
  const { place: give, calls } = placer(null, el);
  const place = async () => {
    const got = await give();
    if (calls.n === 2) shown = false;
    return got;
  };
  assert.equal(await loadPanel("fixture", place, async () => null, () => shown), null);
  assert.equal(el.removed, true);
});

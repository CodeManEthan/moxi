import assert from "node:assert/strict";
import test from "node:test";

import { atDeskOnly, bandEntries, bandTab, deskLine, isCurrent, isHomeRoute, loadPanel, pageName, phoneFoot, phoneNameOf, readsLineShown, settingsShown, signInPath, signOutLine, topName, where } from "../src/shell.ts";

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

/** The full install as the phone sees it: each row's `has_phone_page` as the shell reads it. */
const phoneMod = (name, title, group, order, hasPhonePage, extra = {}) => ({
  name, page: { title, group, order, ...extra }, refused: null, hasPhonePage });
const fullInstall = (turns = true) => [
  phoneMod("ui", "Modules", "setup", 500, true),
  phoneMod("sessions", "Sessions", "daily", 20, turns),
  phoneMod("turns", "Live sessions", "daily", 25, false, { band_unless: ["sessions"] }),
  phoneMod("usage", "Usage", "daily", 30, false),
  phoneMod("comms", "Comms", "daily", 40, false),
  phoneMod("services", "Services", "setup", 30, true),
  phoneMod("loadout", "Loadout", "setup", 40, false),
];

test("on the phone the band keeps only the phone's pages, in the desk's groups and order", () => {
  assert.deepEqual(names(bandEntries(fullInstall(), true)), [
    "daily:ui/:Home", "daily:sessions/:Sessions", "setup:services/:Services", "setup:ui/modules:Modules"]);
  // Without turns Sessions is not the phone's, and its band_unless still keeps Live sessions out.
  const noTurns = fullInstall(false).filter((item) => item.name !== "turns");
  assert.deepEqual(names(bandEntries(noTurns, true)), [
    "daily:ui/:Home", "setup:services/:Services", "setup:ui/modules:Modules"]);
  // The desk is unchanged.
  assert.deepEqual(names(bandEntries(fullInstall())), [
    "daily:ui/:Home", "daily:sessions/:Sessions", "daily:usage/:Usage", "daily:comms/:Comms",
    "setup:services/:Services", "setup:loadout/:Loadout", "setup:ui/modules:Modules"]);
  assert.deepEqual(names(bandEntries(fullInstall(), false)), names(bandEntries(fullInstall())));
});

test("on the phone the small install's band is Home and Modules, and an emptied group leaves none", () => {
  const small = [phoneMod("ui", "Modules", "setup", 500, true)];
  assert.deepEqual(names(bandEntries(small, true)), ["daily:ui/:Home", "setup:ui/modules:Modules"]);
  const dailyGone = [phoneMod("ui", "Modules", "setup", 500, true), phoneMod("usage", "Usage", "daily", 30, false),
                     phoneMod("services", "Services", "setup", 30, true)];
  const entries = bandEntries(dailyGone, true);
  assert.deepEqual(names(entries), ["daily:ui/:Home", "setup:services/:Services", "setup:ui/modules:Modules"]);
  // ui's own row carries Home and Modules: a row that says no takes both out.
  const uiOff = [phoneMod("ui", "Modules", "setup", 500, false), phoneMod("services", "Services", "setup", 30, true)];
  assert.deepEqual(names(bandEntries(uiOff, true)), ["setup:services/:Services"]);
  assert.deepEqual(names(bandEntries([], true)), []);
});

test("on the phone a placed page that isn't the phone's gets the desk line, and nothing else does", () => {
  const [ui, sessions, turns, usage] = fullInstall();
  assert.equal(atDeskOnly(true, usage), true);
  assert.equal(atDeskOnly(true, turns), true);
  assert.equal(atDeskOnly(true, sessions), false);
  assert.equal(atDeskOnly(true, ui), false);
  assert.equal(atDeskOnly(true, { ...ui, hasPhonePage: false }), false);
  assert.equal(atDeskOnly(true, { name: "notes", page: null, refused: null, hasPhonePage: false }), false);
  for (const item of fullInstall()) assert.equal(atDeskOnly(false, item), false);
  assert.equal(deskLine("Usage"), "Usage opens at the desk, on the computer's Moxi page.");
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
  assert.deepEqual(current("/m/ui/modules/"), ["ui/modules"]);
  assert.deepEqual(current("/m/ui/modules/cache"), ["ui/modules"]);
  assert.deepEqual(current("/m/ui/modules/cache/components"), ["ui/modules"]);
  assert.deepEqual(current("/m/ui/modulesx"), []);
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
  assert.equal(name("/m/ui/modules/cache"), "Modules");
  assert.equal(name("/m/ui/modules/ui/servers"), "Modules");
  assert.equal(name("/m/ui/modulesx"), null);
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

test("each address of Home's box is Home, with or without a slash at its end, and no other under box", () => {
  const home = ["box/seat/planner", "box/preset/crew", "box/preset/crew:planner:2", "box/again/req-1",
                "box/edit-seat/planner", "box/edit-preset/crew", "box/edit-helper/tidy",
                "box/new/project-preset", "box/new/helper", "box/new/helper/tidy",
                "box/resume/sess-1", "box/name/planner", "box/project/billing-export"];
  for (const route of home) {
    assert.equal(isHomeRoute(route), true, route);
    assert.equal(isHomeRoute(`${route}/`), true, `${route}/`);
  }
  for (const route of ["box/preset/crew~3Ablue:ops~2F2", "box/seat/two~20words", "box/new/helper/caf~C3~A9",
                       "box/name/ops%2F2", "box/project/ops%2F2", "box/resume/ops%2F2"]) {
    assert.equal(isHomeRoute(route), true, route);
  }
  const refused = ["box/nope/x", "box/seat", "box/seat/a/b", "box/new/seat", "box/new/project-preset/x",
                   "box", "box/new", "box/new/helper/a/b", "box//planner", "box/again", "box/edit-helper",
                   "seat/planner", "box/new/helper//x", "box/new/helper//", "box/preset/crew:", "box/preset/:ops",
                   "box/preset?id=crew&name=", "box/preset/crew:~FF", "box/seat/~C3", "box/new/helper/~ED~A0~80"];
  for (const route of refused) {
    assert.equal(isHomeRoute(route), false, route);
    if (!route.includes("?")) assert.equal(isHomeRoute(`${route}/`), false, `${route}/`);
  }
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
  // Tab skips it as where it is hidden on the phone.
  assert.equal(bandTab(3, 4, false, shown("/m/ui/settings")), "close");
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

test("Tab with the band open: from the button to the first name, from the last to Settings, then on", () => {
  const tab = (from, settingsShown = true) => bandTab(from, 4, false, settingsShown);
  assert.equal(tab("button"), "first");
  assert.equal(tab(3), "settings");
  assert.equal(tab("settings"), "close");
  // Between the names, and from anywhere else, the browser's own Tab moves on.
  for (const from of [0, 1, 2, null]) assert.equal(tab(from), null);
});

test("Tab from the band's last name closes it where Settings is hidden", () => {
  assert.equal(bandTab(3, 4, false, false), "close");
  assert.equal(bandTab("button", 4, false, false), "first");
});

test("Shift+Tab with the band open walks back the same way", () => {
  const back = (from, settingsShown = true) => bandTab(from, 4, true, settingsShown);
  assert.equal(back("settings"), "last");
  assert.equal(back(0), "button");
  for (const from of ["button", 1, 2, 3, null]) assert.equal(back(from), null);
  assert.equal(back(0, false), "button");
});

test("a band of one name is its first and its last", () => {
  assert.equal(bandTab("button", 1, false, true), "first");
  assert.equal(bandTab(0, 1, false, true), "settings");
  assert.equal(bandTab(0, 1, false, false), "close");
  assert.equal(bandTab(0, 1, true, true), "button");
  assert.equal(bandTab("settings", 1, true, true), "last");
});

test("a band with no names leaves Tab alone", () => {
  for (const from of ["button", "settings", null]) {
    assert.equal(bandTab(from, 0, false, true), null);
    assert.equal(bandTab(from, 0, true, true), null);
  }
});

test("the phone's foot names the phone when /gw/phone gave a name, and is Sign out alone without one", () => {
  assert.equal(phoneFoot("Pixel"), "This phone is Pixel");
  assert.equal(phoneFoot(null), null);
  assert.equal(phoneNameOf(200, { name: "Pixel" }), "Pixel");
  assert.equal(phoneNameOf(200, { name: "  Pixel 9  " }), "Pixel 9");
  for (const [status, data] of [[403, null], [200, { name: "" }], [200, { name: " " }], [200, { name: 7 }],
                                [200, null], [200, ["Pixel"]], [0, null], [503, { name: "Pixel" }]]) {
    assert.equal(phoneNameOf(status, data), null, JSON.stringify([status, data]));
  }
});

test("on the phone Sign out is the band's last stop, and Tab from it closes the band", () => {
  // Home, Sessions, Services, Modules, then Sign out: five stops, Settings hidden.
  assert.equal(bandTab("button", 5, false, false), "first");
  assert.equal(bandTab(3, 5, false, false), null);
  assert.equal(bandTab(4, 5, false, false), "close");
  assert.equal(bandTab("button", 5, true, false), null);
  // A small install's band: Home, Modules, Sign out.
  assert.equal(bandTab(2, 3, false, false), "close");
});

test("Sign out goes to the sign-in page on 200 or 403, and otherwise says why not", () => {
  assert.equal(signOutLine(200, "box.example.ts.net"), null);
  assert.equal(signOutLine(403, "box.example.ts.net"), null);
  assert.equal(signOutLine(0, "box.example.ts.net"), "Not signed out: no answer from the computer.");
  assert.equal(signOutLine(503, "box.example.ts.net"),
               "Not signed out: Moxi on box.example.ts.net has no address for phones right now.");
  assert.equal(signOutLine(500, "box.example.ts.net"), "Not signed out: the computer answered 500.");
  assert.equal(signOutLine(404, "box.example.ts.net"), "Not signed out: the computer answered 404.");
  assert.equal(signInPath("4d26e0b6e9a6e924"), "/signin?n=4d26e0b6e9a6e924");
});

test("the reads-only line is absent only where the acts are mounted and the page's row says it runs one", () => {
  const row = (name, hasPhoneActs) => ({ name, page: { title: name, group: "daily", order: 1 }, refused: null,
                                         hasPhonePage: true, hasPhoneActs });
  const modules = [row("ui", false), row("services", true), row("sessions", true), row("usage", false)];
  // With the acts mounted, Services and Sessions have no line; Home and Modules (ui) do.
  assert.equal(readsLineShown(true, "services", modules), false);
  assert.equal(readsLineShown(true, "sessions", modules), false);
  assert.equal(readsLineShown(true, "ui", modules), true);
  assert.equal(readsLineShown(true, "usage", modules), true);
  // A desk line, a message or nothing placed keeps it, and so does a module with no row.
  assert.equal(readsLineShown(true, null, modules), true);
  assert.equal(readsLineShown(true, "gone", modules), true);
  // With the acts off every page has it.
  for (const name of ["ui", "services", "sessions", "usage"]) assert.equal(readsLineShown(false, name, modules), true);
});

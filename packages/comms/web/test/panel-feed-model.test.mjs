import assert from "node:assert/strict";
import { test } from "node:test";

import { panelFeed } from "../src/panel-feed-model.ts";

const AT = "2026-11-12T12:30:07.125Z";
const ask = (id, asker = "planner@proj-a", awaited = "operator") => ({
  message_id: String(id), asker, awaited, at: Date.parse(AT) / 1_000, read: null,
});
const mail = (...asks) => ({ state: "up", detail: null, operator_names: ["operator"], asks });

test("the feed is empty with no open ask to the operator", () => {
  assert.deepEqual(panelFeed(mail()), { tiles: [], items: [] });
  assert.deepEqual(panelFeed(mail(ask(7, "planner@proj-a", "reviewer"))), { tiles: [], items: [] });
});

test("an ask has the record's stamp and opens its thread, without message text", () => {
  const { items, tiles } = panelFeed(mail({ ...ask(7), text: "Which release?" }));
  assert.deepEqual(tiles, []);
  assert.deepEqual(items, [{
    key: "ask/7", at: AT, kind: "ask", title: "planner@proj-a", words: "asks you",
    href: "/m/comms/thread/operator/planner%40proj-a",
  }]);
});

test("thirty open asks keep their own keys, even with the same asker and stamp", () => {
  const asks = Array.from({ length: 30 }, (_, index) => ask(index + 1));
  const before = panelFeed(mail(...asks));
  assert.equal(before.items.length, 30);
  assert.equal(new Set(before.items.map((item) => item.key)).size, 30);
  assert.ok(before.items.every((item) => item.at === AT));

  // Mail state no longer reports an answered ask.
  const after = panelFeed(mail(...asks.slice(1)));
  assert.deepEqual(after.items, before.items.slice(1));
});

test("one message to two operator addresses has one feed key", () => {
  const both = mail(ask(7, "planner@proj-a", "desk"), ask(7));
  both.operator_names.push("desk");
  assert.deepEqual(panelFeed(both).items, panelFeed(mail(ask(7))).items);
});

test("a failed mail read supplies no replacement report", () => {
  assert.equal(panelFeed({ ...mail(), state: "error" }), null);
  assert.equal(panelFeed({ state: "up" }), null);
  assert.equal(panelFeed(null), null);
});

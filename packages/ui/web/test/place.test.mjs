import assert from "node:assert/strict";
import test from "node:test";

import { placeOnceMore, scriptFailure } from "../src/place-model.ts";

// A home block's load as the Modules page makes it under Components: `place` for the block, `check` a
// fetch of the block's own script.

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
const block = () => ({ removed: false, remove() { this.removed = true; } });
const fine = async () => null;

test("a block whose script answers fine after a failed load is placed on one more try", async () => {
  const el = block();
  const { place, calls } = placer(null, el);
  assert.deepEqual(await placeOnceMore(place, fine, () => true), { placed: el });
  assert.equal(calls.n, 2);
});

test("a block whose second try fails too comes to the could-not-load state, with no third", async () => {
  const { place, calls } = placer(null, null, block());
  assert.deepEqual(await placeOnceMore(place, fine, () => true), { failure: null });
  assert.equal(calls.n, 2);
});

test("a block whose script fetch names a failure gets it at once, with no second try", async () => {
  const found = { title: "comms's page server did not start", lines: ["It exited with code 1."] };
  const { place, calls } = placer(null, block());
  assert.deepEqual(await placeOnceMore(place, async () => found, () => true), { failure: found });
  assert.equal(calls.n, 1);
});

test("a block placed at once is not checked", async () => {
  const el = block();
  let checks = 0;
  const load = await placeOnceMore(placer(el).place, async () => { checks += 1; return null; }, () => true);
  assert.deepEqual(load, { placed: el });
  assert.equal(checks, 0);
});

test("a block load the view replaced during the retry gives nothing and removes the block", async () => {
  let shown = true;
  const el = block();
  const { place: give, calls } = placer(null, el);
  const place = async () => {
    const got = await give();
    if (calls.n === 2) shown = false;
    return got;
  };
  assert.equal(await placeOnceMore(place, fine, () => shown), null);
  assert.equal(el.removed, true);
});

// The shell's check as it makes it: `scriptFailure` over a `fetch` that gives each answer in
// turn, an Error being a fetch that got no answer at all (it threw).

/** A `check` through `scriptFailure` over a stubbed `fetch`, counting its calls. */
const checker = (t, ...answers) => {
  const calls = { n: 0 };
  t.mock.method(globalThis, "fetch", async () => {
    const answer = answers[calls.n++];
    if (answer instanceof Error) throw answer;
    return answer;
  });
  return { check: () => scriptFailure("comms", "/m/comms/panel.js"), calls };
};
const dropped = () => new TypeError("NetworkError when attempting to fetch resource.");
const unreachable = () => new Response(JSON.stringify({ error: "unreachable", module: "comms" }), { status: 502 });
const NO_ANSWER = { title: "No answer from the shell",
                    lines: ["The shell may have stopped. Run moxi ui open to start it again."] };
const UNREACHABLE = { title: "comms's page server can't be reached",
                      lines: ["The shell started it but could not connect to it."] };

test("a script whose load and check both got no answer is placed on one more try", async (t) => {
  const el = block();
  const { place, calls } = placer(null, el);
  const { check, calls: checks } = checker(t, dropped());
  assert.deepEqual(await placeOnceMore(place, check, () => true), { placed: el });
  assert.equal(calls.n, 2);
  assert.equal(checks.n, 1);
});

test("a script with no answer to either try or check ends on no answer, after two of each", async (t) => {
  const { place, calls } = placer(null, null, block());
  const { check, calls: checks } = checker(t, dropped(), dropped(), unreachable());
  assert.deepEqual(await placeOnceMore(place, check, () => true), { failure: NO_ANSWER });
  assert.equal(calls.n, 2);
  assert.equal(checks.n, 2);
});

test("a second check that names a failure after no answer shows that failure", async (t) => {
  const { place, calls } = placer(null, null);
  const { check, calls: checks } = checker(t, dropped(), unreachable());
  assert.deepEqual(await placeOnceMore(place, check, () => true), { failure: UNREACHABLE });
  assert.equal(calls.n, 2);
  assert.equal(checks.n, 2);
});

test("a second check that names a 404 after no answer shows that failure", async (t) => {
  const missing = { title: "comms's panel script is missing", lines: ["The shell answered 404."] };
  const { check: ask } = checker(t, dropped());
  let checks = 0;
  const check = async () => (checks++ === 0 ? await ask() : missing);
  const { place, calls } = placer(null, null);
  assert.deepEqual(await placeOnceMore(place, check, () => true), { failure: missing });
  assert.equal(calls.n, 2);
  assert.equal(checks, 2);
});

test("a first check that names a failure is shown after one try and one check", async (t) => {
  const { place, calls } = placer(null, block());
  const { check, calls: checks } = checker(t, unreachable(), dropped());
  assert.deepEqual(await placeOnceMore(place, check, () => true), { failure: UNREACHABLE });
  assert.equal(calls.n, 1);
  assert.equal(checks.n, 1);
});

test("a failure like no answer's that no check gave without an answer is shown at once", async () => {
  const { place, calls } = placer(null, block());
  const load = await placeOnceMore(place, async () => ({ ...NO_ANSWER }), () => true);
  assert.deepEqual(load, { failure: NO_ANSWER });
  assert.equal(calls.n, 1);
});

test("a load the view replaced during the check after no answer gives nothing", async (t) => {
  let shown = true;
  const { place, calls } = placer(null, block());
  const { check: ask } = checker(t, dropped());
  const check = async () => {
    const got = await ask();
    shown = false;
    return got;
  };
  assert.equal(await placeOnceMore(place, check, () => shown), null);
  assert.equal(calls.n, 1);
});

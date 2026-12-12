// The shell's hold over a fake service worker container: the fake records its calls in
// order and fires its events when a row says so. No timer: every row awaits the hold's
// promise, which the fake's events settle.

import assert from "node:assert/strict";
import test from "node:test";

import { endOf, hold, holds } from "../src/takeover.ts";

const OWN = "https://gw.example.test/sw.js";
const OLD = "https://gw.example.test/m/ui/old/sw.js";

/** A worker: its script URL, its state, and the `statechange` listeners it fires. */
class Worker {
  listeners = [];

  constructor(scriptURL, state) {
    this.scriptURL = scriptURL;
    this.state = state;
  }

  addEventListener(type, fn) {
    assert.equal(type, "statechange");
    this.listeners.push(fn);
  }

  /** Moves to `state` and fires `statechange`. */
  become(state) {
    this.state = state;
    for (const fn of this.listeners) fn();
  }
}

/** A container whose tab starts under `first`. `calls` records each listener attached and
 * each `register` call, in order. */
class Container {
  calls = [];
  listeners = [];

  constructor(first) {
    this.controller = first;
  }

  addEventListener(type, fn) {
    this.calls.push(`listen ${type}`);
    this.listeners.push(fn);
  }

  /** Makes `worker` the tab's controller and fires `controllerchange`. */
  claim(worker) {
    this.controller = worker;
    for (const fn of this.listeners) fn();
  }
}

/** A registration with the given workers. */
const registration = ({ installing = null, waiting = null, active = null } = {}) => ({ installing, waiting, active });

/** A `register` for `container` that records its call and resolves with `reg`, after
 * `during(container)` runs inside the call. */
const registerWith = (container, reg, during = () => {}) => () => {
  container.calls.push("register");
  during(container);
  return Promise.resolve(reg);
};

/** Whether `promise` has settled once every queued job has run. */
async function settled(promise) {
  let done = false;
  promise.then(() => { done = true; }, () => { done = true; });
  await new Promise((resolve) => setImmediate(resolve));
  return done;
}

test("a start holds only under a worker at another script URL", () => {
  assert.equal(holds(null, OWN), false);
  assert.equal(holds(new Worker(OWN, "activated"), OWN), false);
  assert.equal(holds(new Worker(OLD, "activated"), OWN), true);
});

test("the controllerchange listener is attached before register is called", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const fresh = new Worker(OWN, "installing");
  const held = hold(container, first, OWN, registerWith(container, registration({ installing: fresh })));
  assert.deepEqual(container.calls, ["listen controllerchange", "register"]);
  assert.equal(await settled(held), false);
  container.claim(fresh);
  assert.equal(await held, "controller");
});

test("a takeover inside the register call ends the hold", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const fresh = new Worker(OWN, "activating");
  const during = (it) => it.claim(fresh);
  assert.equal(await hold(container, first, OWN, registerWith(container, registration({ active: fresh }), during)),
               "controller");
});

test("a controller already changed when register resolves ends the hold", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const fresh = new Worker(OWN, "activated");
  // The new controller is set with no `controllerchange` heard: only the read at the
  // resolve sees it.
  const during = (it) => { it.controller = fresh; };
  assert.equal(await hold(container, first, OWN, registerWith(container, registration({ active: fresh }), during)),
               "controller");
});

test("the installed worker going redundant ends the hold", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const fresh = new Worker(OWN, "installing");
  const held = hold(container, first, OWN, registerWith(container, registration({ installing: fresh, active: first })));
  fresh.become("installed");
  assert.equal(await settled(held), false);
  fresh.become("redundant");
  assert.equal(await held, "redundant");
});

test("a waiting worker already redundant when register resolves ends the hold", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const fresh = new Worker(OWN, "redundant");
  assert.equal(await hold(container, first, OWN, registerWith(container, registration({ waiting: fresh }))),
               "redundant");
});

test("register rejecting ends the hold", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const register = () => {
    container.calls.push("register");
    return Promise.reject(new TypeError("refused"));
  };
  assert.equal(await hold(container, first, OWN, register), "refused");
  assert.deepEqual(container.calls, ["listen controllerchange", "register"]);
});

test("register or its policy throwing ends the hold", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const register = () => { throw new TypeError("moxi-worker passes only /sw.js"); };
  assert.equal(await hold(container, first, OWN, register), "refused");
});

test("the gateway's worker activated under the first controller ends the hold", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const active = new Worker(OWN, "activated");
  assert.equal(await hold(container, first, OWN, registerWith(container, registration({ active }))), "narrower");
});

test("the gateway's worker reaching activated under the first controller ends the hold", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const active = new Worker(OWN, "activating");
  const held = hold(container, first, OWN, registerWith(container, registration({ active })));
  assert.equal(await settled(held), false);
  active.become("activated");
  assert.equal(await held, "narrower");
});

test("the installed worker reaching activated under the first controller ends the hold", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const fresh = new Worker(OWN, "installing");
  const reg = registration({ installing: fresh });
  const held = hold(container, first, OWN, registerWith(container, reg));
  fresh.become("installed");
  reg.installing = null;
  reg.active = fresh;
  fresh.become("activating");
  assert.equal(await settled(held), false);
  fresh.become("activated");
  assert.equal(await held, "narrower");
});

test("a register that never settles ends nothing", async () => {
  const first = new Worker(OLD, "activated");
  const container = new Container(first);
  const register = () => {
    container.calls.push("register");
    return new Promise(() => {});
  };
  assert.equal(await settled(hold(container, first, OWN, register)), false);
});

test("the end read from one look", () => {
  const first = new Worker(OLD, "activated");
  const other = new Worker(OWN, "activated");
  const look = (view) => endOf({ controller: first, first, fresh: null, active: null, ...view }, OWN);
  assert.equal(look({}), null);
  assert.equal(look({ controller: other }), "controller");
  assert.equal(look({ controller: null }), "controller");
  assert.equal(look({ controller: other, fresh: { state: "redundant" } }), "controller");
  assert.equal(look({ fresh: { state: "installed" } }), null);
  assert.equal(look({ fresh: { state: "redundant" } }), "redundant");
  assert.equal(look({ active: { scriptURL: OWN, state: "activating" } }), null);
  assert.equal(look({ active: { scriptURL: OWN, state: "activated" } }), "narrower");
  assert.equal(look({ active: { scriptURL: OLD, state: "activated" } }), null);
});

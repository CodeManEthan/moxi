import assert from "node:assert/strict";
import test from "node:test";

import { parseSignins } from "../src/signins.ts";

test("a sign-ins answer is read field by field, and a row without an id is dropped", () => {
  const got = parseSignins({
    state: "up", detail: null, today: "2026-11-10",
    live: [{ id: "g1", label: "laptop", app: "claude", client_name: "Claude", kind: "sign-in", identity: null,
             made: 1, used: 2, stale: false, facilitate: true, state: "live", revoked: null, revoked_by: null },
           { label: "no id" }, null],
    ended: [{ id: "g2", kind: "key", state: "revoked", revoked: 3, revoked_by: "page" }],
  });
  assert.equal(got.live.length, 1);
  assert.equal(got.live[0].facilitate, true);
  assert.deepEqual(got.ended[0], { id: "g2", label: null, app: null, client_name: null, kind: "key", identity: null,
                                   made: null, used: null, stale: null, facilitate: false, state: "revoked",
                                   revoked: 3, revoked_by: "page" });
  assert.equal(parseSignins(null), null);
  assert.equal(parseSignins({ state: "?" }), null);
  assert.deepEqual(parseSignins({ state: "error", detail: "d" }),
                   { state: "error", detail: "d", today: null, live: [], ended: [] });
});

import assert from "node:assert/strict";
import test from "node:test";

import { noRawTimes, timesFor } from "../../../ui/web/src/times.ts";
import { setHarnessNames } from "../src/harness-names.ts";

import {
  askMore, isMomentKind, MOMENT_MAX, momentSides, openRoute, subagentTarget, UNDER_PARENT,
} from "../src/views.ts";
import {
  AGENT_OWN_SESSION, CUT, charCount, cutAt, entryView, ERROR, ERROR_FLAG, FAILED, failureWord, fmtBytes, fmtCount,
  fmtDuration, headerFields, headingOf, HIDDEN, itemOf, keepEarlier, LIMIT_LINE, listingView, markerLine,
  NO_SUBAGENTS, pages, parentOf, parseRoute, requestLine, routeOf, sentLine, START_LINE, subagentsPath,
  stateSaid, textView, UNKNOWN_ROUTE, unknownLine, windowPath, windowView, HARNESS_LABELS, HARNESSES, OlderAsk, withOlder,
} from "../src/views.ts";

setHarnessNames({ claude: "Claude Code", codex: "Codex", opencode: "OpenCode",
                  muse: "Muse Code", grok: "Grok Build", antigravity: "Antigravity", pi: "Pi" });

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });

const state = (over) => ({ loading: false, gone: false, failure: null, refused: null, value: null, ...over });
const at = (offset, line = null) => ({ line, offset });
const message = (text, over = {}) => ({
  kind: "message", raw_kind: "user", at: at(0), unknown: [], role: "user", text,
  text_bytes: Buffer.byteLength(text), truncated: false, reasoning: false, flags: [], ...over,
});
const WINDOW = {
  shape: 1, harness: "claude", session: "s1", agent: null, path: "/p/s1.jsonl",
  header: { cwd: "/work/project", title: "fix the tests", version: "2.1.314", unknown: [] },
  last_activity: 1_700_000_000, turns: 5, has_earlier: true, before: "4096", ended: null,
  records: [message("turn 1", { at: at(4096) }), message("done 1", { role: "assistant", raw_kind: "assistant", at: at(4200) })],
};
const EARLIER = { ...WINDOW, has_earlier: false, before: null, ended: "start",
                  records: [message("turn 0", { at: at(0) })] };

// -- routes -------------------------------------------------------------------------------------

test("the empty route is the list", () => {
  assert.deepEqual(parseRoute(""), { view: "list" });
  assert.deepEqual(parseRoute("/"), { view: "list" });
});

test("a route names a session by harness and id, and a Claude subagent under it", () => {
  assert.deepEqual(parseRoute("claude/s1"), { view: "session", target: { harness: "claude", session: "s1", agent: null } });
  assert.deepEqual(parseRoute("claude/s1/a1"), { view: "session", target: { harness: "claude", session: "s1", agent: "a1" } });
  assert.deepEqual(parseRoute("opencode/ses_1/"), { view: "session", target: { harness: "opencode", session: "ses_1", agent: null } });
  assert.deepEqual(parseRoute("codex/t%201"), { view: "session", target: { harness: "codex", session: "t 1", agent: null } });
  assert.deepEqual(parseRoute("grok/g1"), { view: "session", target: { harness: "grok", session: "g1", agent: null } });
  assert.deepEqual(parseRoute("copilot/s1/a1"), { view: "session", target: { harness: "copilot", session: "s1", agent: "a1" } });
});

test("the added harnesses are named in the page's harness table", () => {
  assert.deepEqual(HARNESSES.slice(3), ["muse", "grok", "antigravity", "pi", "copilot", "chat"]);
  assert.equal(HARNESS_LABELS.muse, "Muse Code");
  assert.equal(HARNESS_LABELS.grok, "Grok Build");
  assert.equal(HARNESS_LABELS.antigravity, "Antigravity");
});

test("an agent under a harness whose subagents are sessions of their own is refused", () => {
  assert.deepEqual(parseRoute("codex/t1/a1"), { view: "unknown", line: AGENT_OWN_SESSION });
  assert.deepEqual(parseRoute("opencode/ses_1/a1"), { view: "unknown", line: AGENT_OWN_SESSION });
  assert.deepEqual(parseRoute("grok/g1/a1"), { view: "unknown", line: AGENT_OWN_SESSION });
});

test("a Muse Code subagent opens under its parent's session", () => {
  const target = { harness: "muse", session: "m1", agent: "sub-1" };
  assert.deepEqual(parseRoute("muse/m1/sub-1"), { view: "session", target });
  assert.equal(routeOf(target), "muse/m1/sub-1");
  assert.equal(windowPath(target), "api/window?harness=muse&session=m1&agent=sub-1");
});

test("a route the page has no view for says so", () => {
  for (const route of ["claude", "gemini/s1", "claude/s1/a1/x", "claude//a1", "claude/%E0%A4%A"]) {
    assert.deepEqual(parseRoute(route), { view: "unknown", line: UNKNOWN_ROUTE }, route);
  }
});

test("a session's route encodes each part, and reads back", () => {
  const target = { harness: "claude", session: "a b", agent: "x/y" };
  assert.equal(routeOf(target), "claude/a%20b/x%2Fy");
  assert.deepEqual(parseRoute(routeOf(target)), { view: "session", target });
  assert.equal(routeOf({ harness: "codex", session: "t1", agent: null }), "codex/t1");
});

// -- queries ------------------------------------------------------------------------------------

test("the window's query names the session, the agent and before only when given", () => {
  assert.equal(windowPath({ harness: "claude", session: "s1", agent: null }), "api/window?harness=claude&session=s1");
  assert.equal(windowPath({ harness: "claude", session: "s1", agent: "a1" }, "4096"),
               "api/window?harness=claude&session=s1&agent=a1&before=4096");
  assert.equal(windowPath({ harness: "opencode", session: "ses 1", agent: null }, "msg_&1"),
               "api/window?harness=opencode&session=ses+1&before=msg_%261");
  assert.equal(subagentsPath({ harness: "codex", session: "t1", agent: null }), "api/subagents?harness=codex&session=t1");
});

test("the window's query asks for its state only when asked", () => {
  const target = { harness: "claude", session: "s1", agent: null };
  assert.equal(windowPath(target, null, {}), "api/window?harness=claude&session=s1");
  assert.equal(windowPath(target, null, { withState: false }), "api/window?harness=claude&session=s1");
  assert.equal(windowPath(target, "4096", { withState: true }),
               "api/window?harness=claude&session=s1&before=4096&with_state=1");
});

test("a window that can't be shown is drawn in its state with sessions' line", () => {
  const line = "This session's transcript isn't in any folder Sessions reads.";
  const missing = { ...WINDOW, records: [], state: "missing", line };
  assert.deepEqual(windowView(state({ value: missing })), { state: "missing", answer: null, line });
  const offline = { ...missing, state: "offline", line: "/older isn't answering." };
  assert.deepEqual(windowView(state({ value: offline })), { state: "offline", answer: null, line: "/older isn't answering." });
  const shown = { ...WINDOW, state: "shown" };
  assert.deepEqual(windowView(state({ value: shown })), { state: "up", answer: shown, line: null });
  const failure = { status: 0, why: "no answer from the shell" };
  assert.deepEqual(windowView(state({ value: missing, failure })), { state: "failed", answer: null, line: failure.why });
});

test("a moment's query names at, its kind and each side only when given", () => {
  const target = { harness: "claude", session: "s1", agent: null };
  assert.equal(windowPath(target, null, { at: 1793354400.5 }), "api/window?harness=claude&session=s1&at=1793354400.5");
  assert.equal(windowPath(target, null, { at: 0, kind: "tool", earlier: 90, later: 30, withState: true }),
               "api/window?harness=claude&session=s1&at=0&kind=tool&earlier=90&later=30&with_state=1");
  // Without at, kind and the sides ask nothing.
  assert.equal(windowPath(target, null, { at: null, kind: "user", earlier: 90 }), "api/window?harness=claude&session=s1");
  assert.ok(isMomentKind("result") && !isMomentKind("thinking") && !isMomentKind(null));
});

test("each side of a moment offers more up to 480, then the rest in Sessions", () => {
  const moment = { ...WINDOW, before: null, here: 1, has_earlier: true, has_later: true };
  assert.deepEqual(momentSides(moment, { at: 1 }), { earlier: "more", later: "more" });
  assert.deepEqual(momentSides({ ...moment, has_earlier: false, has_later: false }, { at: 1 }), { earlier: null, later: null });
  assert.deepEqual(momentSides(moment, { at: 1, earlier: MOMENT_MAX, later: 420 }), { earlier: "rest", later: "more" });
  assert.deepEqual(askMore({ at: 1 }, "earlier"), { at: 1, earlier: 90 });
  assert.deepEqual(askMore({ at: 1, later: 450 }, "later"), { at: 1, later: MOMENT_MAX });
  let ask = { at: 1 };
  const steps = [];
  while (momentSides(moment, ask).earlier === "more") {
    ask = askMore(ask, "earlier");
    steps.push(ask.earlier);
  }
  assert.deepEqual(steps, [90, 150, 210, 270, 330, 390, 450, 480]);
});

test("the record of the moment is the answer's here, and none for other reads", () => {
  const moment = { ...WINDOW, before: null, here: 1, has_earlier: false, has_later: false };
  assert.equal(pages(moment, []).here, 1);
  assert.equal(pages(moment, []).hasEarlier, false);
  assert.equal(pages(moment, []).startLine, START_LINE);
  assert.equal(pages(WINDOW, []).here, null);
  assert.equal(pages({ ...moment, has_earlier: true }, []).hasEarlier, false);
});

test("a subagent opens where its harness keeps it, for every harness", () => {
  const under = [];
  for (const harness of HARNESSES) {
    const target = subagentTarget(harness, "s1", "a1");
    if (UNDER_PARENT.includes(harness)) {
      under.push(harness);
      assert.deepEqual(target, { harness, session: "s1", agent: "a1" });
    } else {
      assert.deepEqual(target, { harness, session: "a1", agent: null });
    }
  }
  assert.deepEqual(under.sort(), ["claude", "copilot", "muse"]);
});

test("archived goes with each read of the window and the subagents when asked", () => {
  const target = { harness: "claude", session: "s1", agent: null };
  assert.equal(windowPath(target, null, { archived: true, withState: true }),
               "api/window?harness=claude&session=s1&archived=1&with_state=1");
  assert.equal(windowPath({ ...target, agent: "a1" }, "4096", { archived: true }),
               "api/window?harness=claude&session=s1&agent=a1&before=4096&archived=1");
  assert.equal(windowPath(target, null, { archived: false }), "api/window?harness=claude&session=s1");
  assert.equal(subagentsPath(target, { archived: true, at: 5 }), "api/subagents?harness=claude&session=s1&archived=1");
  assert.equal(subagentsPath(target, {}), "api/subagents?harness=claude&session=s1");
});

test("Open in Sessions names the session or subagent shown, and the archive it came from", () => {
  const target = { harness: "claude", session: "s1", agent: "a1" };
  assert.equal(openRoute(target, WINDOW), "claude/s1/a1");
  assert.equal(openRoute(target, null), "claude/s1/a1");
  assert.equal(openRoute(target, { ...WINDOW, archive_root: "/older" }), "claude/s1/a1?archived=1");
  assert.equal(openRoute({ harness: "codex", session: "t 2", agent: null }, { ...WINDOW, archive_root: "/older" }),
               "codex/t%202?archived=1");
});

test("the state the block tells its page", () => {
  assert.equal(stateSaid(state({ loading: true })), null);
  assert.equal(stateSaid(state({ gone: true })), null);
  assert.deepEqual(stateSaid(state({ value: WINDOW })), { state: "shown", line: null });
  assert.deepEqual(stateSaid(state({ value: { ...WINDOW, state: "shown" } })), { state: "shown", line: null });
  assert.deepEqual(stateSaid(state({ value: { ...WINDOW, records: [], state: "unreadable", line: "zstd" } })),
                   { state: "unreadable", line: "zstd" });
  assert.deepEqual(stateSaid(state({ refused: "at reads the records around a moment" })),
                   { state: "unreadable", line: "at reads the records around a moment" });
  const failure = { status: 0, why: "no answer from the shell" };
  assert.deepEqual(stateSaid(state({ failure })), { state: "unreadable", line: failure.why });
  assert.deepEqual(stateSaid(state({ value: WINDOW, failure })), { state: "shown", line: null });
});

// -- formats ------------------------------------------------------------------------------------

test("counts, sizes, durations and times", () => {
  assert.equal(fmtCount(1234567), "1,234,567");
  assert.equal(fmtCount(12), "12");
  assert.equal(fmtBytes(512), "512 B");
  assert.equal(fmtBytes(2048), "2.0 KB");
  assert.equal(fmtBytes(3 * 1024 * 1024), "3.0 MB");
  assert.equal(fmtDuration(850), "850 ms");
  assert.equal(fmtDuration(1200), "1.2 s");
  assert.equal(fmtDuration(184_000), "3 min 4 s");
});

test("a Pi session's route opens its view, named by the core row's name for Pi", () => {
  const id = "0198a7c2-1f3e-7a10-9b2d-3c4d5e6f7a8b";
  const target = { harness: "pi", session: id, agent: null };
  assert.equal(HARNESS_LABELS.pi, "Pi");
  assert.deepEqual(parseRoute(`pi/${id}`), { view: "session", target });
  assert.equal(routeOf(target), `pi/${id}`);
  assert.deepEqual(parseRoute(`pi/${id}/a1`), { view: "unknown", line: AGENT_OWN_SESSION });
  assert.equal(windowPath(target), `api/window?harness=pi&session=${id}`);
  const answer = { ...WINDOW, harness: "pi", session: id, header: { cwd: "/work/project", parent: "p1", unknown: [] } };
  assert.equal(headerFields(answer, UTC)[0].value, "Pi");
  assert.equal(headingOf(null, target), `Pi session ${id}`);
  assert.deepEqual(parentOf(answer, target), { harness: "pi", session: "p1", agent: null });
  assert.deepEqual(entryView({ agent_id: "c1", session: "c1", route: "pi/c1" }, "pi").target,
                   { harness: "pi", session: "c1", agent: null });
});

// -- the header ---------------------------------------------------------------------------------

test("the header shows what the harness said, and leaves out what it did not", () => {
  const fields = headerFields(WINDOW, UTC);
  assert.deepEqual(fields.map((f) => f.name), ["harness", "session", "title", "cwd", "last_activity", "version", "path"]);
  assert.equal(fields[0].value, "Claude Code");
  assert.equal(fields.find((f) => f.name === "cwd").code, true);
  assert.equal(fields.find((f) => f.name === "last_activity").value, "2023-11-14 22:13:20");
  const sub = headerFields({ ...WINDOW, agent: "a1", last_activity: null, path: null,
                             header: { parent: "s0", title: null, unknown: ["cwd"] } }, UTC);
  assert.deepEqual(sub.map((f) => f.name), ["harness", "session", "agent", "title", "last_activity", "parent", "path"]);
  assert.equal(sub.find((f) => f.name === "title").value, HIDDEN);
  assert.equal(sub.find((f) => f.name === "last_activity").value, "none in these turns");
  assert.equal(sub.find((f) => f.name === "path").value, HIDDEN);
});

test("the header's last activity is in the shown zone and clock", () => {
  const shown = headerFields(WINDOW, timesFor({ zone: "Asia/Kolkata", clock: "12-hour" }))
    .find((f) => f.name === "last_activity").value;
  assert.equal(shown, "2023-11-15 3:43:20 AM");
  noRawTimes(shown, "12-hour");
});

test("the parent is the session itself for a subagent, else the header's parent", () => {
  const child = { ...WINDOW, harness: "codex", session: "t2", header: { ...WINDOW.header, parent: "t1" } };
  assert.deepEqual(parentOf(child, { harness: "codex", session: "t2", agent: null }),
                   { harness: "codex", session: "t1", agent: null });
  const kid = { ...WINDOW, harness: "opencode", session: "ses_2", header: { ...WINDOW.header, parent: "ses_1" } };
  assert.deepEqual(parentOf(kid, { harness: "opencode", session: "ses_2", agent: null }),
                   { harness: "opencode", session: "ses_1", agent: null });
  assert.deepEqual(parentOf(WINDOW, { harness: "claude", session: "s1", agent: "a1" }),
                   { harness: "claude", session: "s1", agent: null });
  assert.equal(parentOf(WINDOW, { harness: "claude", session: "s1", agent: null }), null);
  assert.equal(parentOf({ ...child, header: { ...child.header, parent: null } },
                        { harness: "codex", session: "t2", agent: null }), null);
  assert.equal(parentOf({ ...child, header: { ...child.header, parent: "" } },
                        { harness: "codex", session: "t2", agent: null }), null);
});

test("the heading is the title, else the harness and id", () => {
  const target = { harness: "claude", session: "s1", agent: null };
  assert.equal(headingOf(WINDOW, target), "fix the tests");
  assert.equal(headingOf(null, target), "Claude Code session s1");
  assert.equal(headingOf(WINDOW, { ...target, agent: "a1" }), "Subagent a1 of Claude Code session s1");
});

// -- text ---------------------------------------------------------------------------------------

test("a message is cut at 2,000 characters and expands to all that was sent", () => {
  const long = "x".repeat(CUT + 500);
  const cut = textView(message(long), false);
  assert.equal(cut.shown.length, CUT);
  assert.equal(cut.long, true);
  assert.equal(cut.rest, 500);
  assert.equal(cut.sentLine, null);
  const open = textView(message(long), true);
  assert.equal(open.shown, long);
  assert.equal(open.rest, 0);
  const short = textView(message("short"), false);
  assert.deepEqual(short, { shown: "short", long: false, rest: 0, sentLine: null });
});

test("a cut counts characters, so no surrogate pair is split", () => {
  const text = "😀".repeat(CUT + 1);
  assert.equal(charCount(text), CUT + 1);
  const view = textView(message(text), false);
  assert.equal(charCount(view.shown), CUT);
  assert.equal(view.rest, 1);
  assert.equal(cutAt("a😀b", 2), "a😀");
});

test("a text the server cut at 64 KiB says how much there was", () => {
  const view = textView(message("é".repeat(100), { truncated: true, text_bytes: 80000 }), true);
  assert.equal(view.sentLine, sentLine(80000));
  assert.match(view.sentLine, /first 64 KiB of this message's 80,000 bytes/);
});

test("a text sent as null shows as hidden", () => {
  assert.equal(textView(message("x", { text: null }), false).shown, null);
});

// -- records ------------------------------------------------------------------------------------

test("a message is its role and text; thinking is labelled so", () => {
  const user = itemOf(message("hi"));
  assert.equal(user.type, "message");
  assert.equal(user.label, "User");
  const thought = itemOf(message("hmm", { role: "assistant", reasoning: true }));
  assert.equal(thought.label, "Thinking");
  assert.equal(thought.reasoning, true);
  const flagged = itemOf(message("x", { flags: ["isMeta"], model: "m1" }));
  assert.deepEqual(flagged.tags, ["isMeta", "m1"]);
});

test("a synthetic message is a labelled rule", () => {
  const item = itemOf(message("No response requested.\nmore", { role: "assistant", synthetic: true }));
  assert.deepEqual([item.type, item.marker, item.line], ["rule", "synthetic", "Synthetic: No response requested."]);
});

test("a tool call is one line, its summary; a result is its size and error flag", () => {
  const call = itemOf({ kind: "tool_call", raw_kind: "assistant", at: at(1), unknown: [], name: "Read",
                        call_id: "c1", summary: "Read /work/notes.md" });
  assert.deepEqual([call.type, call.line], ["call", "Read /work/notes.md"]);
  const result = itemOf({ kind: "tool_result", raw_kind: "user", at: at(2), unknown: [], call_id: "c1",
                          is_error: false, size_bytes: 2048 });
  assert.deepEqual([result.type, result.line, result.error], ["result", "Result: 2.0 KB", false]);
  const failed = itemOf({ kind: "tool_result", raw_kind: "user", at: at(3), unknown: [], is_error: true, size_bytes: 10 });
  assert.deepEqual([failed.line, failed.error], ["Result: error, 10 B", true]);
});

test("a record that failed is called by a word, and no other record is", () => {
  const result = (over) => ({ kind: "tool_result", raw_kind: "user", at: at(3), unknown: [], size_bytes: 10, ...over });
  const marker = (name) => ({ kind: "marker", raw_kind: "system", at: at(4), unknown: [], marker: name });
  const failing = [
    [result({ is_error: true }), FAILED, "result"],
    [message("API Error: 529", { role: "assistant", synthetic: true, flags: [ERROR_FLAG] }), ERROR, "rule"],
    [message("API Error: 529", { role: "assistant", flags: [ERROR_FLAG, "isMeta"] }), ERROR, "message"],
  ];
  for (const [row, word, type] of failing) {
    assert.equal(failureWord(row), word);
    const item = itemOf(row);
    assert.deepEqual([item.type, item.word], [type, word]);
  }
  assert.deepEqual([FAILED, ERROR], ["Failed", "Error"]);
  // The word stands before the record's own line, which is as it was.
  assert.equal(itemOf(failing[0][0]).line, "Result: error, 10 B");
  assert.equal(itemOf(failing[1][0]).line, "Synthetic: API Error: 529");

  const ordinary = [
    result({ is_error: false }), result({ is_error: null }), result({}),
    message("hello"), message("done", { role: "assistant", flags: ["isMeta"] }),
    message("thinking", { role: "assistant", reasoning: true }),
    message("No response requested.", { role: "assistant", synthetic: true }),
    { kind: "message", raw_kind: "user", at: at(0), unknown: [], role: "user", text: "no flags sent" },
    marker("compaction"), marker("turn_aborted"), marker("rollback"), marker("turn_end"),
  ];
  for (const row of ordinary) {
    assert.equal(failureWord(row), null);
    assert.equal(itemOf(row).word, null);
  }
  // A call, a request and a note have no word: none of them says how anything ended.
  for (const row of [
    { kind: "tool_call", raw_kind: "assistant", at: at(1), unknown: [], name: "Read", call_id: "c1", summary: "Read /work/a" },
    { kind: "request", raw_kind: "assistant", at: at(5), unknown: [], request_id: "r1", model: "claude-model-x" },
    { kind: "limits", raw_kind: "event_msg", at: at(6), unknown: [], limit_id: "codex", windows: [] },
    { kind: "malformed", raw_kind: "malformed", at: at(7), unknown: [], why: "not JSON" },
    { kind: "other", raw_kind: "system/api_error", at: at(8), unknown: [], recognised: true },
  ]) {
    assert.equal(failureWord(row), null);
    assert.equal("word" in itemOf(row), false);
  }
});

test("markers are labelled rules", () => {
  const marker = (over) => ({ kind: "marker", raw_kind: "system", at: at(4), unknown: [], ...over });
  assert.equal(markerLine(marker({ marker: "compaction", trigger: "auto", pre_tokens: 150000 })),
               "Compacted (auto, 150,000 tokens before)");
  assert.equal(markerLine(marker({ marker: "compaction" })), "Compacted");
  assert.equal(markerLine(marker({ marker: "turn_end", duration_ms: 1200 })), "Turn ended after 1.2 s");
  assert.equal(markerLine(marker({ marker: "turn_aborted" })), "Turn aborted");
  assert.equal(markerLine(marker({ marker: "rollback" })), "Rolled back");
  assert.equal(markerLine(marker({ marker: "settings", model: "m1", provider: "openai" })), "Settings: model m1, provider openai");
  assert.equal(markerLine(marker({ marker: "title", title: "t", title_source: "ai" })), "Title (ai): t");
  assert.equal(markerLine(marker({ marker: "title", title: null })), `Title: ${HIDDEN}`);
  const item = itemOf(marker({ marker: "rollback" }));
  assert.deepEqual([item.type, item.marker], ["rule", "rollback"]);
});

test("a request is its model and token counts", () => {
  const row = { kind: "request", raw_kind: "assistant", at: at(5), unknown: ["cost_usd"], request_id: "r1",
                model: "claude-model-x", input_tokens: 903, cache_read_input_tokens: 900,
                cache_creation_input_tokens: null, output_tokens: 40, final: true };
  assert.equal(requestLine(row), "claude-model-x · 903 in · 900 cache read · 40 out");
  assert.equal(requestLine({ ...row, model: null, cost_usd: 0.5, synthetic: true }),
               "an unnamed model · 903 in · 900 cache read · 40 out · $0.5000 · synthetic");
  assert.equal(itemOf(row).type, "request");
});

test("limits, malformed and other records are notes", () => {
  const limits = itemOf({ kind: "limits", raw_kind: "event_msg", at: at(6), unknown: [], limit_id: "codex",
                          windows: [{ name: "primary", used_percent: 40, window_minutes: 300, resets_at: null, unknown: [] }] });
  assert.deepEqual([limits.type, limits.line], ["note", "Limits (codex): primary 40%"]);
  const bad = itemOf({ kind: "malformed", raw_kind: "", at: at(7), unknown: [], why: "undecodable", unterminated: true });
  assert.equal(bad.line, "A line that can't be read (undecodable, unterminated)");
  const other = itemOf({ kind: "other", raw_kind: "queue-operation", at: at(8), unknown: [], recognised: false });
  assert.equal(other.line, "Unrecognised record queue-operation");
});

test("what the harness did not say is named", () => {
  assert.equal(unknownLine([]), null);
  assert.equal(unknownLine(["time", "cost_usd"]), "Not said: time, cost_usd");
});

// -- the window and its pages -------------------------------------------------------------------

test("the window: loading, up, refused with its reason, failed keeping the last, gone", () => {
  assert.equal(windowView(state({ loading: true })).state, "loading");
  assert.deepEqual(windowView(state({ value: WINDOW })), { state: "up", answer: WINDOW, line: null });
  assert.deepEqual(windowView(state({ refused: "no claude session s9 was found" })),
                   { state: "refused", answer: null, line: "no claude session s9 was found" });
  const failure = { status: 500, why: "sessions' page server answered 500" };
  assert.deepEqual(windowView(state({ value: WINDOW, failure })), { state: "failed", answer: WINDOW, line: failure.why });
  assert.equal(windowView(state({ gone: true })).state, "gone");
});

test("earlier pages go before the newest window, and Earlier reads from the oldest", () => {
  const first = pages(WINDOW, []);
  assert.deepEqual(first.items.map((item) => item.row.text), ["turn 1", "done 1"]);
  assert.equal(first.hasEarlier, true);
  assert.equal(first.before, "4096");
  assert.equal(first.startLine, null);
  const both = pages(WINDOW, [EARLIER]);
  assert.deepEqual(both.items.map((item) => item.row.text), ["turn 0", "turn 1", "done 1"]);
  assert.equal(both.hasEarlier, false);
  assert.equal(both.before, null);
  assert.equal(both.startLine, START_LINE);
  assert.equal(pages({ ...WINDOW, ended: "limit" }, []).limitLine, LIMIT_LINE);
});

test("two records read from one place get keys of their own", () => {
  const twice = { ...WINDOW, records: [message("a", { at: at(9) }), message("b", { at: at(9) })] };
  const keys = pages(twice, []).items.map((item) => item.key);
  assert.equal(new Set(keys).size, 2);
});

test("a refresh keeps the earlier pages only while the window starts where it did", () => {
  assert.equal(keepEarlier(WINDOW, { ...WINDOW, records: [] }), true);
  assert.equal(keepEarlier(WINDOW, { ...WINDOW, before: "5000" }), false);
  assert.equal(keepEarlier(WINDOW, { ...WINDOW, session: "s2" }), false);
  assert.equal(keepEarlier(null, WINDOW), false);
});

// -- subagents ----------------------------------------------------------------------------------

const ENTRY = { agent_id: "a1", session: "s1", agent: "a1", route: "claude/s1/a1", path: "/p/a1.jsonl",
                size: 2048, agent_type: "general-purpose", description: "Look into the failing test", unknown: [] };
const LISTING = { shape: 1, harness: "claude", session: "s1", state: "listed", reason: null,
                  entries: [ENTRY], unreadable_parts: [] };

test("a listed subagent shows its type and description, and opens by its route", () => {
  const view = listingView(state({ value: LISTING }));
  assert.equal(view.state, "listed");
  assert.deepEqual(view.entries, [{ agentId: "a1", type: "general-purpose", description: "Look into the failing test",
                                    route: "claude/s1/a1", target: { harness: "claude", session: "s1", agent: "a1" },
                                    size: "2.0 KB" }]);
});

test("an OpenCode child and a Codex thread open as sessions of their own", () => {
  const child = entryView({ agent_id: "ses_2", session: "ses_2", agent: null, route: "opencode/ses_2",
                            path: "/d/opencode.db", size: null, unknown: [] }, "opencode");
  assert.deepEqual(child.target, { harness: "opencode", session: "ses_2", agent: null });
  assert.equal(child.type, "subagent");
  assert.equal(child.description, null);
  assert.equal(child.size, null);
  const hidden = entryView({ ...ENTRY, description: null }, "claude");
  assert.equal(hidden.description, HIDDEN);
});

test("a listing with none, an unreadable or unsupported one, and a refusal each say why", () => {
  assert.deepEqual(listingView(state({ value: { ...LISTING, state: "none", entries: [] } })),
                   { state: "none", entries: [], line: NO_SUBAGENTS, parts: [] });
  const unreadable = listingView(state({ value: { ...LISTING, state: "unreadable", entries: [],
    reason: "the subagents directory cannot be listed", unreadable_parts: [{ where: "t9", reason: "not found" }] } }));
  assert.equal(unreadable.state, "unreadable");
  assert.equal(unreadable.line, "the subagents directory cannot be listed");
  assert.deepEqual(unreadable.parts, ["t9: not found"]);
  assert.equal(listingView(state({ value: { ...LISTING, state: "unsupported", entries: [], reason: "not yet" } })).line, "not yet");
  assert.deepEqual(listingView(state({ refused: "no claude session s9 was found" })),
                   { state: "refused", entries: [], line: "no claude session s9 was found", parts: [] });
  assert.equal(listingView(state({ loading: true })).state, "loading");
  assert.equal(listingView(state({ gone: true })).state, "gone");
  const failure = { status: 500, why: "x" };
  assert.equal(listingView(state({ value: LISTING, failure })).entries.length, 1);
});

// -- an older session's reads -------------------------------------------------------------------

test("an older session's reads carry the key, and a read without it is as before", () => {
  const target = { harness: "claude", session: "s1", agent: null };
  assert.equal(windowPath(target, null, { archived: true }), "api/window?harness=claude&session=s1&archived=1");
  assert.equal(windowPath({ ...target, agent: "a1" }, "4096", { archived: true }),
               "api/window?harness=claude&session=s1&agent=a1&before=4096&archived=1");
  assert.equal(subagentsPath(target, { archived: true }), "api/subagents?harness=claude&session=s1&archived=1");
  assert.equal(windowPath(target), "api/window?harness=claude&session=s1");
  assert.equal(subagentsPath(target), "api/subagents?harness=claude&session=s1");
  assert.equal(withOlder("api/x", true), "api/x?archived=1");
  assert.equal(withOlder("api/x?a=1", false), "api/x?a=1");
});

/** A stand-in page server: answers by whether the read's `Ask` carries `archived`, and logs
 * each. */
function server(plain, older) {
  const asked = [];
  const ask = async (one) => {
    const key = one.archived === true;
    asked.push(key);
    return key ? older() : plain();
  };
  return { asked, ask };
}
const ok = (data = { ok: true }) => ({ status: 200, data });
const refused = (detail) => ({ status: 422, data: { detail } });

test("a refused read asks once more with the key; once that answers, every later read carries it", async () => {
  let found = 0;
  const one = new OlderAsk(() => { found += 1; });
  const { asked, ask } = server(() => refused("no claude session s1 was found"), () => ok({ older: true }));
  assert.deepEqual(await one.read({}, ask), ok({ older: true }));
  assert.equal(one.older, true);
  assert.equal(found, 1);
  assert.deepEqual(await one.read({}, ask), ok({ older: true }));
  assert.deepEqual(asked, [false, true, true]);
  assert.equal(found, 1);
});

test("a live session's reads never carry the key", async () => {
  const one = new OlderAsk();
  const { asked, ask } = server(() => ok(), () => ok());
  await one.read({}, ask);
  await one.read({}, ask);
  assert.deepEqual(asked, [false, false]);
  assert.equal(one.older, false);
});

test("the key is asked once per opening, not at later reads; a press on Refresh is an opening", async () => {
  const one = new OlderAsk();
  const { asked, ask } = server(() => refused("not found"), () => refused("/mnt/old isn't answering. The session is kept there; try again when it is back."));
  const first = await one.read({}, ask);
  assert.equal(first.data.detail, "/mnt/old isn't answering. The session is kept there; try again when it is back.");
  // A later read on a timer asks without the key, and the older sentence still stands.
  const later = await one.read({}, ask);
  assert.equal(later.data.detail, first.data.detail);
  assert.deepEqual(asked, [false, true, false]);
  one.again();
  await one.read({}, ask);
  assert.deepEqual(asked, [false, true, false, false, true]);
  assert.equal(one.older, false);
  assert.equal(one.refused, true);
});

test("an older server that knows no such key keeps the first refusal", async () => {
  const one = new OlderAsk();
  const { asked, ask } = server(() => refused("no claude session s1 was found"),
                                () => ({ status: 400, data: { detail: "unknown key: archived" } }));
  const answer = await one.read({}, ask);
  assert.equal(answer.status, 422);
  assert.equal(answer.data.detail, "no claude session s1 was found");
  assert.equal(one.older, false);
  assert.deepEqual(asked, [false, true]);
  assert.equal(one.refused, false);
});

test("a read that fails otherwise, or a session copied back, asks nothing more", async () => {
  const one = new OlderAsk();
  const failing = server(() => ({ status: 500, data: null }), () => ok());
  assert.equal((await one.read({}, failing.ask)).status, 500);
  assert.deepEqual(failing.asked, [false]);
  // After an older refusal, a live answer is taken, and the refusal is forgotten.
  const two = new OlderAsk();
  let live = false;
  const back = server(() => (live ? ok({ live: true }) : refused("not found")), () => refused("slow"));
  await two.read({}, back.ask);
  live = true;
  assert.deepEqual(await two.read({}, back.ask), ok({ live: true }));
  live = false;
  assert.equal((await two.read({}, back.ask)).data.detail, "not found");
});

test("the ask once more is the read's own ask with archived set, the rest of it kept", async () => {
  const one = new OlderAsk();
  const asks = [];
  const send = async (ask) => {
    asks.push(ask);
    return ask.archived === true ? ok() : refused("not found");
  };
  const ask = { withState: true, at: 5, kind: "user" };
  await one.read(ask, send);
  await one.read(ask, send);
  assert.deepEqual(asks, [ask, { ...ask, archived: true }, { ...ask, archived: true }]);
  assert.deepEqual(ask, { withState: true, at: 5, kind: "user" });
});

test("an opening that knows the session is older carries the key from its first read", async () => {
  const one = new OlderAsk(() => assert.fail("not found again"), { kept: true });
  const { asked, ask } = server(() => refused("not found"), () => ok());
  await one.read({}, ask);
  assert.deepEqual(asked, [true]);
  assert.equal(one.older, true);
});

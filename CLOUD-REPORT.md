# B4 build: reply stream and cancel in turns (cloud)

Branch `claude/cloud-build-voi-b4`, base `f621d796121235551e8f5f9aa79fc283b11cc64b`.
The report the brief names `b4-build.md`; here it is this file.

## S1: does every Claude Code version turns supports know `turn.step`?

**Answer: yes. The event goes into `moxi-turns`.** Shown by the published package's code
and changelog, not by running it: no Claude Code was started here.

Which versions turns supports: `claude_setup.PASSED_VERSIONS = ("2.1.296",)`, the
README's line "They have been run against Claude Code 2.1.296; `moxi doctor turns` says
`ok` for that version and warns on any other", and `test_claude_plugins.py`, which pins
no older one. The runner and the gate are loaded on every version (no floor in
`claude_setup`); the only floors in turns are `PANES_CLAUDE = 2.1.351` (`/previous`'s
plugin) and the host's `MIN_CLAUDE = 2.1.332`. So the oldest is 2.1.296.

How it was shown: `npm pack @anthropic-ai/claude-code-linux-x64@2.1.296` (and `@2.1.358`,
npm's `latest`) in the scratch folder, unpacked, the executable bit taken off, and read
with `grep -a`/`dd`. Nothing of it was run.

- 2.1.296's table of hook sites (the object every `on(...)` name is checked against)
  holds `"turn.step":za` beside `"turn.start"`, `"turn.complete"`, `"session.measure"`;
  the list of known events (`..."turn.start":void 0,"turn.step":void 0,"turn.complete":void 0...`)
  holds it as well.
- Its chunk check names the kinds a `turn.step` stream carries: `text {index, text}`,
  `thinking {index, text}`, `tool {index, id, name}`, `input {index, json}`,
  `stop {stopReason, usage}`, `engine {ref}` ("pass engine chunks on unchanged"). The
  event's argument is `{turnId, index, model, effort?, messageCount, agentId?}`; its
  result `{turnId, index, answer, toolUses, serverToolUses?, stopReason, usage}`.
- A plugin bundled in 2.1.296 registers it as an async generator:
  `on('turn.step', async function* ($, e, next) { if (e.agentId !== undefined) return yield* next(e) ... })`.
- The changelog 2.1.296 embeds already speaks of the hook at 2.1.290 ("Added
  `serverToolUses` to the result of a mod's `turn.step` hook"), so it is older than
  every version turns names.
- 2.1.358 holds the same chunk kinds ("known kind (text, thinking, tool, input, stop,
  engine)") and the hook's own messages (`turn.step: a hook answered without the request`).

The repo's own types (`moxi-turns/types/index.d.ts`) declare only the runner's state;
the event types come from Claude Code (`claude-code`), which the repo does not hold.

Owed, as a job on the lead's computer (no harness is started here): a live try, below
under Hand-in.

Not a commit of its own: the answer is in this report, written before any code of S2
(commit `534ccef82`, pushed 12:43Z, before S2's first edit).

## S2: reply stream (commit `19e36764f`)

What it built, all in turns:

- **Runner** (`moxi-turns`, 0.3.25 in `plugin.json` and `MOD_VERSION`; leg stays 6):
  `on('turn.step', async function* ...)` passes every chunk on unchanged (`tapped`). For a
  main-loop step of the turn it holds open, while the endpoint's last `stream` line said
  on, `stepTap` posts `/report/step` outside the report queue, in order: `text` chunks
  gathered for at most `STEP_EVERY_MS` (100 ms), and for each `tool` chunk the text before
  it and then `{tool: name}`. Thinking and `input` chunks, and subagents' steps
  (`agentId`), are never posted. The session report gains `can: ['cancel',
  'reply-stream']` (`RUNNER_CAN`; S3 added `cancel`).
- **Leg** (`claude_leg.py`): line `stream {on}`, path `/report/step`, `RUNNER_CAN`.
- **Claude endpoint** (`claude_endpoint.py`): `ClaudeHarness.runner_can`; the session
  report's `can` adds those capabilities to the instance's `can`, so an older runner's
  session offers neither. `stream_changed()` writes the `stream` line when the wish
  changes. `/report/step` goes to the core. The host run's endpoint answers it `{}`.
- **Core** (`endpoint.py`): `watch(..., stream=)` returns `Watched(facts, streams,
  reply)`; streaming watchers are a list of their own, the first one in and the last one
  out tell the harness (on a thread of its own, since the write may block). `reply_text`
  and `reply_tool` keep the open turn's text so far and send `reply.text`/`reply.tool`
  only to streaming watchers; a step of a turn that is not open is dropped; events of a
  turn still waiting for its tie are held until it is tied. The turn's end clears the
  stream. `turn.ended` and every delivery's end are untouched.
- **RPC** (`rpc.py`): `watch {stream?}` answers `{facts, stream, reply?}`.
- **Results/API** (`results.py`, `__init__.py`): `ReplyText`, `ReplyTool`, capability
  `reply-stream`, both exported and in `NOTIFICATIONS`.
- **Client** (`client.py`): `Session.watch(stream=False)`. With `stream` on a session
  without `reply-stream` it logs one line and goes on as a plain watch; `Watch.streams`
  says whether it streams and `Watch.reply` holds the text so far.
- **Protocol text**: the capability row, the `watch` row and section, the two
  notifications and their rules.

Tests (Python, all run here):
- `test_claude_endpoint.py`: `test_an_older_runner_offers_no_stream_and_a_watch_that_asks_goes_on_as_before`,
  `test_a_runner_that_names_it_offers_the_stream_and_hears_when_a_watch_wants_it`,
  `test_a_streaming_watch_gets_the_text_and_tools_in_order_and_the_end_once`,
  `test_a_late_watch_gets_the_text_so_far_and_then_the_rest`,
  `test_a_watch_that_goes_away_holds_up_neither_the_session_nor_another`,
  `test_a_step_needs_text_or_a_tool`.
- `test_client.py`: `test_a_watch_with_stream_on_a_session_without_it_says_so_and_goes_on`,
  `test_a_watch_with_stream_gets_the_text_as_it_is_written`.
- `test_contract.py`: `test_a_watch_that_asks_for_the_stream_says_whether_it_streams[True|False]`,
  the `reply-stream` row and the two notifications in the tables, `("watch", {"stream": 5})`
  invalid, and the adapter-column test now counts `runner_can`.
- `test_claude_plugins.py`: `test_the_runner_names_turn_step_only_where_every_version_turns_passed_knows_it`,
  and `RUNNER_VERSION_OF_LEG` 0.3.25.

Tests (TypeScript, written, not run here: they run only under `claude plugin test`):
`runner.test.ts` "the reply stream" (4 tests), `world.ts` gains a `turn.step` bottom and
`steps`; the session-report pins gain `can`. They pass esbuild's parse; no type check was
possible (Claude Code's `claude-code` types are not in the repo).

Runs (this cloud machine, Linux, 4 cores, `-n 2`): `test_contract.py`, `test_client.py`,
`test_claude_endpoint.py` 338 passed; with `test_claude_plugins.py`, `test_keep_sorted.py`,
`test_reply_text.py` 23 passed, 4 skipped (Claude Code not on PATH). `moxi-dev check
--only names` and `--only refs` on `packages/turns`, and ruff: pass.

What S3 had to know: the capability gate is the runner's `can`; add `cancel` there and to
`RUNNER_CAN` on both ends.

## S3: cancel (commit `829ce496d`)

- **Runner**: line `cancel {request, turn_id}` → `cancelTurn`: when `turn_id` is the turn
  it holds open, `$.turn.abort({turnId})` (Claude Code 2.1.296 and 2.1.358 both have the
  call: "takes { turnId } (the id turn.start carried)"; it rejects a turn that is not
  running or already ending); else refused with nothing aborted. Reports `cancel.done
  {request, state: cancelled|refused, reason}` through the ordered queue.
- **Leg**: `LINE_CANCEL`, `R_CANCEL_DONE`, `CANCEL_STATES`; `RUNNER_CAN` gains `cancel`.
- **Claude endpoint**: `ClaudeHarness.cancel()`: no open turn → `refused`, no line; else
  the line with the open turn's id, and a wait of `CANCEL_WAIT_S` (1.5 s, under the
  client's 2 s read bound) for `cancel.done`: `refused` → `refused`, `cancelled` or no
  word → `sent`. The turn ends with its own `turn.complete`, `is_aborted`, which reads
  outcome `aborted` and answer None for an empty text: never an empty answer.
- **Core**: `Endpoint.open_turn_id()`.
- **Client/API**: `Session.cancel()`'s docstring, the API line in `__init__.py`.
- **Text**: README (one paragraph near the top), CHANGELOG (Unreleased, three entries),
  protocol text (`cancel` yes for Claude Code, the `cancel` section says both transports).

Tests: `test_claude_endpoint.py` `test_an_older_runner_offers_no_cancel`,
`test_a_cancel_with_no_turn_running_is_refused_and_hands_the_runner_nothing`,
`test_a_cancel_ends_the_running_turn_as_aborted_and_the_next_goes_on`,
`test_a_cancel_the_runner_refuses_reads_refused`,
`test_a_cancel_the_runner_never_answers_reads_sent`; `test_contract.py` `cancel` cell.
`runner.test.ts` "cancel" (3 tests, not run here). Runs: the four touched test files with
`test_keep_sorted.py` and `test_acp_host.py`: 378 passed, 4 skipped.

## The whole package, the checks and the repeats (at `829ce496d`)

- `packages/turns/tests`, whole, `-n 2`: **8273 passed, 45 skipped, 0 failed** in 924 s.
- `packages/turns/tests -m browser`, Chromium (preinstalled 1243 linked as the 1248
  Playwright asks for): **86 passed** in 198 s. No page file was changed, so no render test
  was added.
- The 16 new tests that use sockets and threads (`-k "stream or cancel or older_runner or
  late_watch or goes_away or step_needs"` over the three files), five times at `-n 2`:
  16 passed each time (7.2 s, 42.4 s, 5.3 s, 4.8 s, 5.3 s; the second run was slow
  throughout, nothing failed).
- `moxi-dev check --only lint`: pass (sync pass, lint pass, exit 0). `moxi-dev check
  --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads,
  starts pass). `--only names|refs|pronouns|machine|times|starts` on `packages/turns`:
  pass. ruff on `packages/turns`: pass.
- Nothing was red, so nothing was compared with the base.

## Decisions the design left open

1. **Where the event goes: `moxi-turns`** (settled by S1, shown by the published code).
   Weight: high, as the note says; forecloses nothing, the gate on `PASSED_VERSIONS` in
   `test_claude_plugins.py` keeps it honest if an older version is ever named.
2. **How an older runner is told apart: the runner names `can` in its session report**
   (`reply-stream`, `cancel`), and only then does the session offer them; the leg stays 6.
   A leg bump would have stopped an older runner from working at all. Weight: medium.
   Forecloses nothing; the cost is that a client that connects before the runner's first
   report sees neither capability (said in the protocol text).
3. **Wire names**: capability `reply-stream`, `watch {stream}`, result fields `stream` and
   `reply`, notifications `reply.text {turn_id, session_id, text}` and `reply.tool
   {turn_id, session_id, tool}` (`tool.*` is reserved, so not that). Weight: medium; a
   public surface. Added optional fields only, so the protocol stays version 2.
4. **A tool start carries the tool's name**: the note says "that a tool has started" and
   no input or output; the name is neither. Weight: low; the name could be dropped later.
5. **The stream is on only while a watch wants it** (`stream` line), so a session nobody
   streams posts nothing. Weight: low.
6. **A late watch gets the open turn's text so far** in its answer (`reply`): the endpoint
   keeps that text in memory until the turn ends. Weight: low.
7. **Text is gathered for at most 100 ms** before a post (`STEP_EVERY_MS`), so a watcher
   gets fewer, larger pieces and a slow watcher is less likely to be dropped. Weight: low.
8. **A cancelled turn reads outcome `aborted`**, as ACP's cancelled stop reason already
   does; no new outcome. Weight: low; forecloses a separate `cancelled` outcome only until
   someone adds one.
9. **Cancel waits up to 1.5 s for the runner's word** and reads `sent` when none came:
   the line went out and the outcome is unknown, as ACP's `sent` doesn't wait for the end.
   Weight: low.
10. **Files**: within the 19 of fold-v4 except `tests/claude_runner.py`, untouched; the
    tests call `runner.report(leg.R_SESSION, ..., can=[...])` directly. `endpoint.py`'s
    stream is in the core so any harness's adapter can call `reply_text`/`reply_tool`;
    nothing in turns names voice.

No setting was added and nothing is off by default, so no switch. Deploy step for the
lead: none beyond the usual; a user-scope install picks up runner 0.3.25 at the next
`moxi install turns` and a session started after it.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 833M, 39,583
files (`.git` left out). Its clone was made before this session started; how long it took
can't be told from here. Read in `notes/designs/voice-package/`: `cloud-prompt-b4.md`,
`brief-b4-build-1.md`, `note-b4.md`, `fold-v4.md`, `lead-notes.md`, `base-b4-1.md`, and
of `design.md` sections 8, 12 and 13, its B4 stage block and the `[[exists]]` rows E1 to
E6. Files sent to that were not there: none. (The module-shaping and commit skills the
brief names are not files of the copy; CONTRIBUTING.md stood in, below.) No earlier
`b4-build.md` existed for this branch, and no slice was committed past the base.

**What this session could not do that a builder on the lead's computer does.**
- The rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`): no
  round store here. No switch was needed.
- `mini-2` (Windows) and `mac-1` (macOS) runs: owed, below.
- `claude plugin validate` and `claude plugin test` on the three plugins: no harness may
  be started here, so the runner's TypeScript tests (new and old) were not run.
- The commit skill and `moxi repo rules`: commits carry the repo's style and `[skip ci]`,
  no Commit-Check trailer.
- The module-shaping skill: read CONTRIBUTING.md instead (names with units, one verb per
  act, keyword-only bools, sorted lists); decided the public surface as listed under the
  decisions (`stream`, `reply-stream`, `ReplyText`, `ReplyTool`, `reply.text`,
  `reply.tool`), all additions, none renamed.
- Firefox and WebKit runs, a render set, a look at a render test's picture.

**Installed or worked around**, with the time each cost:
- `/etc/uv/uv.toml` `native-tls = true`, user `checker`, uv and the CA bundle copied,
  `safe.directory`, tini from apt: about 1 minute (run alongside reading).
- `uv sync --locked --all-packages` as `checker`: about 3 minutes in the background.
- Playwright wants chromium 1248; linked `/opt/pw-browsers/chromium-1243` and the headless
  shell under `/home/checker/.cache/ms-playwright`: under a minute.
- Settling S1 without running Claude Code: `npm pack` of `@anthropic-ai/claude-code`
  2.1.296 and 2.1.358 and their `-linux-x64` packages (257 MB and 326 MB), read with
  `grep -a`/`dd`, executable bit removed, never run: about 10 minutes.
- esbuild 0.28.2 installed in the scratch folder to parse the TypeScript: under a minute.
- `moxi-dev check` refuses `--package` with `--only`, and `--base` with `--only`: ran
  `--only lint` repo-wide instead.

**Times (UTC).** First command 12:39:05. Last push: the push of this report, just after
13:40. Test and check runs took about 37 minutes of the 61: the whole suite 15.4 min,
browser 3.3 min, the targeted runs about 5 min, the repeats about 1.1 min, `--static`
5.1 min, `--only lint` and the other checks about 6 min.

**Tokens**, summed once per message id from this session's transcript
(`/root/.claude/projects/-home-user/<session>.jsonl`) at 13:39:08Z: input_tokens 293,
cache_read_input_tokens 29,908,551, cache_creation_input_tokens 277,608, output_tokens
80,001, requests 155.

## Hand-in

state: done
left: none
owed: `claude plugin test packages/turns/src/moxi_turns/claude/moxi-turns` (the runner's TypeScript tests, the new "the reply stream" and "cancel" groups included), and `uv run --locked python -m pytest packages/turns/tests/test_claude_plugins.py -m slow` on a machine with Claude Code 2.1.296 or newer on PATH
owed: `claude plugin validate packages/turns/src/moxi_turns/claude` and each of its three plugins (`uv run --locked python -m pytest packages/turns/tests/test_claude_plugins.py -k validate`)
owed: Windows, on mini-2: `uv run --locked python -m pytest packages/turns/tests -n 2` (in capped parts), and `-m browser`
owed: macOS, on mac-1: `uv run --locked python -m pytest packages/turns/tests -n 2` (in capped parts), and `-m browser`
owed: `uv run --locked python -m pytest packages/turns/tests -m browser --browser firefox` and `--browser webkit`
owed: a live try against a real Claude Code session, as a job of its own (steps below)
owed: `moxi rounds check moxi/voice-package B4 --wait` at the tip, by the lead or the queue

The live try, on the lead's computer, in a scratch home: (1) `moxi install turns` from this
branch, so runner 0.3.25 is placed; start Claude Code 2.1.296 (the oldest supported) and
then the newest, each in a scratch project. (2) In Python, `s = turns.find(pid=<claude
pid>)`; check `"reply-stream"` and `"cancel"` in `s.capabilities`. (3) `w =
s.watch(stream=True)`; type a prompt that makes the model write a few paragraphs and read
one file; iterate `w` and check `ReplyText` pieces arrive before `TurnEnded`, joined equal
the visible answer, a `ReplyTool` names `Read`, nothing holds thinking or the file's text,
and `TurnEnded` comes once with the same final text as a plain watch beside it. (4) Start
another long answer, call `s.cancel()` mid-way: `sent`; the turn ends `aborted`; a second
`s.cancel()` after the end reads `refused`; type a new prompt and see it run as usual.
(5) With a runner older than 0.3.25 still cached (a session started before the install),
check neither capability is offered, `s.watch(stream=True).streams` is False, and turns
otherwise works. (6) Check that on 2.1.296 the plugin loads at all (`/relaunch` and the
guards still there): the proof that naming `turn.step` didn't switch the module off.

Built: S1 settled in this report (`534ccef82`), S2 in `19e36764f`, S3 in `829ce496d`. The
lead queues the check and the finish; this build lands after moxi/pypi-release B11.

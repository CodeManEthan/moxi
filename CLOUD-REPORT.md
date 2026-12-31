# Fix pass (voi-b4-f1)

Branch `claude/cloud-build-voi-b4-f1`, from `c0ad90cb07` (the first builder's tip; the
brief's `1880c0cc18` names the same files). Fix commits `a6cf22acf` (the fix and its tests)
and `0a95b416d` (the changelog line). The new tip is the commit of this report, on top.

**Merge:** none. The lead's note says this fix takes no merge, and the cloud prompt forbids
fetching main. Nothing from main reached the findings' code.

**Citations moved:** none. No file of the round's notes holds a line cite into code this
fix moved. The one change of place is `postUsage` in `register.ts` (L28), which no note cites.

## The findings

- **L25 (major): fixed.** `Endpoint._decide` now releases the reply events held for the
  tie (`_release_stream`), after the `TurnStarted` and steers it raises, and before a
  `TurnEnded` raised with it. `turn_ended` used to clear the stream before the held turn's
  end could go out. It now keeps the stream of a turn that ended while waiting for its tie
  (`_ended_streams`, by turn id) until `_decide` sends it. A late watch during the hold
  gets `reply` None, joins the streamers, and gets every held event at the tie: that is
  what there is. Tests (`test_claude_endpoint.py`):
  `test_a_delivered_turn_whose_tie_comes_after_its_last_step_streams_it_all` (it has a late
  watch during the hold) and `test_a_delivered_turn_whose_tie_comes_with_its_end_streams_it_all`.
  Both fail without the fix.
- **L26 (minor): fixed.** When a `session` report comes in, `ClaudeHarness` sets
  `_stream_told = False` under `_stream_lock`. Then it calls `stream_changed()` on a thread
  of its own, as the endpoint already does, so a runner loaded again is told `stream on`
  while a watch wants it. Test:
  `test_a_runner_loaded_again_is_told_the_stream_is_on_and_the_watch_goes_on`. It fails
  without the fix.
- **L27 (minor): fixed in the words.** I took the simpler true path, the words, and did not
  fill the start from the `reply-text` read. The protocol's `watch` section and its
  notification rule, `Watch` and `Session.watch` docstrings, `Endpoint.watch`'s docstring,
  the README and the CHANGELOG now say the stream starts when the first watch asks for it.
  The text a turn wrote before that comes only with its end, and a first watch mid-turn
  gets no `reply`. To keep the words true, the endpoint also drops its text so far when the
  last streaming watch leaves, because the runner posts nothing more after that.
  Without this, a later watch's `reply` would have a gap in it. Tests: I rewrote
  `test_a_late_watch_gets_the_text_so_far_and_then_the_rest`. Its fake runner now posts
  only while a watch streams: a first watch streams, then the late one gets `reply` and
  the rest. The new `test_a_first_watch_mid_turn_gets_the_stream_from_then_and_no_reply`
  holds the drop and fails without it.
- **L28 (minor): fixed.** `postUsage` is back after `syntheticReset` with its own JSDoc, as
  it was at the base, before the cancel section. `git diff f621d79` no longer touches it.
  This is a comment-only fix, so it has no test.
- **L60 (minor): fixed in the tests. The runner has no fault of its own, so its code is
  unchanged.**
  - `the running turn is aborted, and cancel.done says so`: the test's `turn.abort` hook
    now answers `{ value: undefined }`, the way `world.ts` answers `ui.log`. That makes it
    the answer to a call on `$`, as the engine's hint asks.
  - `an abort Claude Code refuses reads refused with its words`: a hook that throws is
    skipped, so a refusal can't be played that way. The test now sets no hook. Nothing
    under the runner's own `turn.abort` hook answers, so Claude Code rejects
    `$.turn.abort` itself, the way it rejects an abort it refuses. The test expects
    `state: 'refused'` with a reason that contains `no implementation for turn.abort`.
  - **Does a real refusal's words reach `cancel.done`?** Yes, unchanged. `cancelTurn`
    reports `String(err)` of whatever rejection `$.turn.abort` gives. The lead's macOS and
    Windows runs at the base show it: Claude Code's own rejection text,
    `HooksError: no implementation for turn.abort`, came through to `cancel.done`'s
    `reason` word for word. The rewritten test pins the same thing. On the Python side the
    endpoint logs the reason and `Session.cancel()` reads `refused`. The words go no
    further, as with ACP's `cancel`, and that was already so.
  - **Not run here:** both tests run only under `claude plugin test`, and no harness may be
    started here, so that run is owed. esbuild 0.28.2 parses `register.ts` and
    `runner.test.ts`. I could not run a type check here.
- **L29 (note): no action**, as the note says.

## Runs (this cloud machine, Linux, 4 cores, `-n 2`)

- New and changed tests, without the fix (fix files stashed): 4 failed (the L25 pair, L26
  and the L27 drop), 12 passed. With the fix: 16 passed.
- `packages/turns/tests`, whole: **8275 passed, 45 skipped, 2 failed** in 891 s. The two
  reds are both in `test_opencode_host_2.py`:
  - `test_after_new_mail_goes_to_the_new_session_and_the_old_inbox_is_swept_first` (a
    `TimeoutError` waiting for a delivery to start)
  - `test_a_fork_made_in_the_window_is_followed_and_takes_mail`

  Both passed when run alone twice, and the whole file passed at `-n 2` (123 passed).
  They are timing reds under the full suite's load on this slower machine, in the OpenCode
  host and not in any path this fix changed (the held-stream release does nothing without a
  `_Stream`, which only `reply_text` and `reply_tool` make). I did not run them at the base,
  because they did not stay red.
- `packages/turns/tests -m browser`, Chromium (the preinstalled 1243, linked as the 1248
  Playwright asks for): **86 passed** in 192 s.
- The stream, cancel and new tests over `test_claude_endpoint.py`, `test_client.py` and
  `test_contract.py`, five times at `-n 2`: 20 passed each time (7.4 s, 7.0, 7.0, 7.0, 7.0).
- `tests/test_contract.py`: 126 passed.
- `moxi-dev check --only names packages/turns` and `ruff check packages/turns` before
  commit: pass.
- `moxi-dev check --only lint`: pass (sync pass, lint pass, exit 0).
- `moxi-dev check --static`: every part passed except `machine`, which failed on the first
  builder's `CLOUD-REPORT.md`, line 218: a scratch home path. This report replaces that
  file. Nothing in the fix commits failed it.

No setting was added and nothing is off by default, so there is no switch. Deploy step:
none.

## The cloud session

**The notes copy.** It is at `moxi-notes` beside the moxi checkout: 836M and 39,729 files
(`.git` left out). It was cloned before this session started, so I can't tell how long
that took. I read these files from `notes/designs/voice-package/`:
`cloud-prompt-voi-b4-f1-fix.md`, `cloud-brief-voi-b4-f1-fix.md`, `lead-finding-b4-l60.md`,
`verify-b4-voi-b4-vb1.md` and `b4-build.md`. No file I was sent to was missing.

**What this session could not do that a builder on the lead's computer does:**
- The rounds commands (claim, next, check, merge-target, finish, switch): there is no round
  store here, and no switch was needed.
- The test machines (mini-2, mac-1, mini-1, mac1-vm) and `vm-suite.sh`/`vm-static.sh`: I ran
  everything here instead.
- `claude plugin test` and `validate`: no harness may be started here.
- The commit step: `moxi repo rules` isn't here. The commits follow the repo's style and
  end with `[skip ci]`, with no Commit-Check trailer.
- The commit and module-shaping skills: I followed CONTRIBUTING.md and the existing code.
  The fix adds no public name. The new tests are named as sentences, like their
  neighbours.

**Installed or worked around**, with the time each cost:
- `/etc/uv/uv.toml` `native-tls`, the user `checker`, uv and the CA bundle copied,
  `safe.directory`, tini from apt: under 1 minute.
- `uv sync --locked --all-packages` as `checker`: about 3 minutes, alongside reading.
- Playwright's chromium 1248, linked to the preinstalled 1243: under a minute.
- `npm pack` of `@anthropic-ai/claude-code-linux-x64@2.1.358`, read with `grep -a` and
  never run, to look for how a test answers `turn.abort`: about 4 minutes, and it found
  nothing usable. The lead finding's quotes of the engine carried the L60 fix.
- esbuild 0.28.2 in the scratch folder, to parse the TypeScript: under a minute.

**Times (UTC).** First command at 14:37:31. First push at 14:47:53. Last push: this report,
just after 15:17. Test and check runs took about 31 of the 40 minutes: the whole suite
15 min, browser 3.3 min, `--static` 4.5 min, `--only lint` 1.1 min, and the targeted runs,
repeats and names check about 4 min. Some of that ran while I was reading.

**Tokens**, summed once per message id from this session's transcript
(`/root/.claude/projects/-home-user/<session>.jsonl`), taken at 15:16:15Z:
input_tokens 113, cache_read_input_tokens 6,331,736, cache_creation_input_tokens 110,365,
output_tokens 29,078, requests 59.

## Hand-in

state: done
left: none
owed:
owed: `claude plugin test packages/turns/src/moxi_turns/claude/moxi-turns` (runner.test.ts, the "cancel" group above all) on a machine with Claude Code 2.1.296 or newer, with `uv run --locked python -m pytest packages/turns/tests/test_claude_plugins.py -m slow`
owed: Windows, on mini-2: `uv run --locked python -m pytest packages/turns/tests -n 2` (in capped parts), and `-m browser`
owed: macOS, on mac-1: `uv run --locked python -m pytest packages/turns/tests -n 2` (in capped parts), and `-m browser`
owed: `uv run --locked python -m pytest packages/turns/tests -m browser --browser firefox` and `--browser webkit`
owed: the live try against a real Claude Code session, as a job of its own, now with a streamed delivered turn and a cancel while a permission ask is open
owed: `moxi rounds check moxi/voice-package B4 --wait` at the tip, by the lead or the queue

The fix is all in `packages/turns`. Nothing is uncommitted. The two timing reds of
`test_opencode_host_2.py` in the whole run are worth watching on the lead's machines. They
passed alone and as a whole file here.

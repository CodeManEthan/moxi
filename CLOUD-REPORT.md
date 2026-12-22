effort: high

# Turns and cache: nine small faults

Start commit: `87d4d69cde5770602a1775846aa4f6ce2ec0c346` (the tip of origin/ci/main),
branch `claude/cloud-lf-turns-tests`. One build commit, then this report.

All nine items are in. Item 1's cause was not the one given. It was a small fault in
turns' page reader, fixed there, with a CHANGELOG line.

Probes used to make old tests fail lived outside the repo (pytest plugins loaded with
`-p`, a throwaway node script and edits I put back by copying the file back). None is in
the commit.

## 1. The page reader's chat test (turns)

Files: `src/moxi_turns/pagereader.py`, `tests/test_acp_chat.py`, `CHANGELOG.md`.

**The cause given was wrong.** The host publishes chat changes in cursor order, in one
stream. The reader's watch thread handles them in that order. So the reader can't hold
the agent's `interaction:` answer unless it already holds the earlier `delivery:` item.
To check, I slowed every watched `_on_chat` by 0.3 s. The old test still passed (probe
B).

**The proved cause.** A watch carries only changes made after it subscribes
(`Endpoint.watch`). The test opens the chat (one read, empty) and delivers as soon as
the reader lists the session. Its watch can subscribe after that. The delivery's
changes (queued, delivered, its turn id) then fall between the chat's one read and the
watch, and the reader never gets them. The cursor still matches, because the later
changes arrive.

**How the old test failed.** Probe A held `_Held._watching` back until the host's chat
had its interaction item. That gave exactly the CI failure: `'delivery:…-1' in
{'chat-1', 'interaction:…'}` is false. The same probe on the new code passes.

**Fix (product, small).** Once its watch is live, the reader calls
`Reader._catch_up_chat`. If a page has the chat open, this reads the chat's changes
since `chat_cursor` and merges them. It runs on the watch thread, before any watched
event, so newer watched changes still land last. A failed read is logged, and the watch
goes on.

**Tests.**
- The test now waits, in `answered()`, for everything its assertions need: the
  delivery, the interaction, the agent's answer, and the chat cursor at the host's.
- New: `test_an_open_chat_keeps_what_changed_before_the_readers_watch_began`. It holds
  the reader's watch on a `threading.Event` until the agent's ask is open in the host's
  chat, then expects the full chat. It fails without the fix (the delivery never comes)
  and passes with it in 0.3 s.

Owed: nothing specific to an OS. The file is in the five-runs table below.

## 2. Doubled test names (cache, turns)

Files: cache `tests/test_timer.py`, turns `tests/test_acp_interactions.py`.

Renamed tests:
- cache line 451 → `test_a_held_session_is_asked_once_a_window_until_it_leaves_the_list`.
  It proves the session is not asked twice in one window once it is live again, and is
  asked again once it left the list unheld. Line 506 keeps its name: a held session
  keeps its track while another is asked.
- turns line 340 → `test_a_custom_file_guard_with_only_acp_kinds_is_matched_by_kind`.
  Its guard is a custom `.py` file's (`Found(..., "py", path=...)`). Line 390 keeps its
  name: its guard is a module's.

Both first tests pass as written, so I found no code fault.

Counts:
- cache `tests/test_timer.py`: 134 passed, 8 skipped → 135 passed, 8 skipped.
- turns `tests/test_acp_interactions.py`: 33 → 34 passed.

The scan (an `ast` script over top-level functions and classes in every `.py` under
both packages' `tests/`) finds exactly these two pairs on the start tree, and none
after the renames. A grep of the plugin's TypeScript test names and top-level helpers
found no doubles either. I built no check that refuses doubles.

## 3. cache's page kit renames with a bare `os.replace` (cache)

File: `tests/page_kit.py`.

`put_reading` (`watch.json`) and `put` (the clock records, which the page server also
reads at any time) now use `moxi.files.replace`. `import os` is gone: nothing else used
it.

**How the old kit failed.** A throwaway script set `moxi.files._WINDOWS = True` and
made `os.replace` raise `PermissionError` once, as Windows does while a reader holds the
file. The old kit raised `PermissionError`. The new kit wrote the file after one
refusal.

Owed on Windows: the cache files that use `page_kit.py`:
- `test_browser_page.py`
- `test_browser_homes.py`
- `test_browser_questions.py`
- `test_browser_chip.py`
- `test_browser_others.py`
- `test_page_idle.py`

## 4. turns' CHANGELOG lacked the terminal-shells line (turns)

File: `CHANGELOG.md`. The line was not there; only the ACP host's part was, under
0.2.12. I added it at the top of `## Unreleased`.

**Corrected against README.md (from line 802) and `codex_user.py`.** The given text said
`moxi install turns` "takes it out again with the guard off", as if that happened by
itself. Turning the guard off writes nothing: a run of `moxi install turns` with the
guard off takes the line out. Also, it writes only where that Codex lists the feature and
the file doesn't name it. The line now says both. The rest matches README and the code.

## 5. Muse test reads `is_gone` too early (turns)

File: `tests/test_acp_muse.py`.

**Cause, confirmed.** `_end_prompt` calls `endpoint.turn_ended` (the delivery ends,
`ended()` returns), then `endpoint.on_gone`. The test looked in between.

**How the old test failed.** I wrapped `endpoint.on_gone` with a 0.5 s sleep. The old
test failed: `is_gone` was False. With the fix it passes under the same delay.

**Fix.** The test waits for the endpoint's own end with `endpoint.wait_closed(10)`.
`_closed` is set after `_gone`, at the end of `stop`. It also checks that
`gone_reason` names the hook ping.

**Line 111 can't be early.** `host.command` runs in the test thread, and the clear path
calls `on_gone` before it returns. Left as it is.

Owed on Windows and macOS: `tests/test_acp_muse.py`.

## 6. Tool-list tests assume a bash on the path (turns)

Files: `tests/test_tool_list.py`, `tests/test_run_limit.py`.

**Fix.** The tests say where bash is the way a person on Windows tells Claude Code: a
`GIT_BASH` constant, `CLAUDE_CODE_GIT_BASH_PATH` = `Git/bin/bash.exe` (built with
`os.path.join`).
- In `test_tool_list.py`, an autouse fixture sets it in the process environment (for
  maps read with no `env`). It is also added to the `env` of `call()`, `parent_call()`
  and the fork test's runner.
- In `test_run_limit.py`, it is added to the `env` of the four tests that make `Bash`
  calls on Claude. Two of them (lines 59 and 92) passed either way, but only prove the
  same thing on every system with a shell part.
- `tool_list.py` is unchanged.
- `test_a_claude_with_no_shell_refuses_command_entries_unmapped` still takes bash away
  (it passes `env={}` and stubs `which`), and still passes.

**How the old tests failed.** A probe plugin set `tool_list`'s `sys.platform` to
`win32` and made `shutil.which("bash")` answer None. Old: 73 of `test_tool_list.py` and
2 of `test_run_limit.py` failed ("not in this session's tool list: Bash"), exactly the
counts reported. 75 failed and 132 passed in all.

Counts with the fix:

| state | `test_tool_list.py` | `test_run_limit.py` |
|---|---|---|
| as it stands | 171 passed | 36 passed |
| win32, no bash | 171 passed | 36 passed |

Owed on Windows: both files.

## 7. Kill-guard lookup test runs a Linux lookup everywhere (turns)

File: `tests/test_kill_guard_process.py`.

**Fix.** The test stands in for the platform as `kill_process` alone sees it:
`monkeypatch.setattr(kill_process, "sys", SimpleNamespace(platform="linux"))`. This
leaves the global `sys.platform` alone.

**How the old test failed.** A probe plugin set the global `sys.platform`:

| platform | old test | new test |
|---|---|---|
| linux | passed | passed |
| darwin | failed: "DID NOT RAISE ProtectedLookupError" | passed |
| win32 | failed: "DID NOT RAISE ProtectedLookupError" | passed |

The whole file passes 28 of 28 under each platform. The neighbouring tests already
inject a `Table` view and `system=`, so they make no such assumption.

Owed on Windows and macOS: `tests/test_kill_guard_process.py`.

## 8. Codex host tests on Windows (turns)

File: `tests/test_host_life.py`.

**Fix.** A helper, `_lift_codex_refusal`, stands in for `codex_host_refusal` with an
answer of None. Both `test_the_codex_host_repeats_a_signal_lost_during_launch_or_wait`
and `_codex_main` call it. The launch is a stand-in in both. After the refusal,
`codex_host.main` needs nothing Windows lacks (no window, a stubbed `_launch`), and the
OpenCode and ACP cases of the same test already run there. So I added no skip.

**How the old tests failed.** A probe plugin made `codex_host_refusal` answer
`WINDOWS_REFUSAL`. Old: all 5 cases failed. New: 5 passed.

Owed on Windows: `tests/test_host_life.py`.

## 9. The Claude plugin's test kit knows only `/` (turns)

File: `src/moxi_turns/claude/moxi-turns/tests/world.ts`.

**Fix.** A `slashed()` helper turns backslashes into `/`. The `fs.read` stand-in uses
it to:
- match `endpoint.json` by name with either separator;
- look up `options.files` by key with either separator (keys are slashed once);
- record `w.reads` with `/`, so the tests' `endsWith('/endpoint.json')` filters and
  `toContain(RECORD)` hold too.

Other paths in the kit are not filesystem lookups. `PLUGIN_FILE` already follows the
system's separator. `SOCK` is passed through as given. The plugin's own code is
unchanged.

**How the old kit failed.** A throwaway node script fed the old compare
`C:\Users\you\plugins\moxi-turns\endpoint.json` and a backslashed `guards-seen.json`:
both were not found. The new compare found both.

`claude plugin test .` ran here (`claude` 2.1.355, no sign-in asked), before and after:
406 pass, 0 fail, about 9 s each. Windows counts 407 tests: one more than here,
presumably a test only that system runs. Of its 228 failures, 227 were the
`endpoint.json` reads. The last one I couldn't identify from here.

Owed on Windows: `claude plugin test` on the moxi-turns plugin.

## Suites and checks run (umask 022, as an ordinary user, UV_PYTHON=3.12)

| run | result | wall |
|---|---|---|
| turns, whole suite, `-n 4` | 5460 passed, 17 skipped, 0 failed, 4 warnings | 250 s |
| cache, whole suite, `-n 4` | 931 passed, 8 skipped, 0 failed | 21 s |
| cache, `-m browser`, `-n 4` | 80 passed | 142 s |
| `moxi-dev check --static` | exit 0, every step passes | 323 s |
| `moxi-dev check --only lint` | exit 1 | 42 s |
| `claude plugin test` (moxi-turns) | 406 pass, 0 fail | 9 s |

- The turns warnings are `PytestUnhandledThreadExceptionWarning` ("readline of closed
  file" in the ACP reader thread). They come from tests I didn't touch, among them two
  in `test_acp_muse.py`.
- The browser run used a folder of symlinks named for Chromium build 1248, pointing at
  the installed 1243, given as `PLAYWRIGHT_BROWSERS_PATH`.
- Lint's only failure is the known deptry `_wmi` finding in
  `packages/moxi-dev/tests/test_kit.py`. Every other lint part passes, and Ruff is clean
  on my files.

### Five runs each under -n 2

| file | each of 5 runs | wall each |
|---|---|---|
| `tests/test_acp_chat.py` | 47 passed | 5 to 7 s |
| `tests/test_acp_muse.py` | 47 passed, 2 warnings (as above) | 12 to 13 s |
| `tests/test_host_life.py` | 30 passed | 3 to 4 s |

No failures.

## Scan

`moxi publishing scan --ci --rev HEAD --from 87d4d69cde5770602a1775846aa4f6ce2ec0c346 .`
over both commits: exit 0, no output. It was run again after this paragraph was added,
with the same result. My own read of the diff found no home path, machine name, user
name, token or key.

## Decisions

- **Item 1 (minor).** It was fixed in the reader, not in the test alone. The test-only
  fix (wait for the watch) would have left the product gap. It forecloses nothing.
- **Item 3 (minor).** `put` also writes through `moxi.files.replace`, for the same
  reason as `put_reading`.
- **Item 6 (minor).** I chose `CLAUDE_CODE_GIT_BASH_PATH` over a stand-in for
  `shutil.which`. It is how a person names bash, it touches no global, and it survives
  a probe that hides bash.

No deploy step: no config, setting or store change.

## Before the local checks

- Other builds also add bullets at the top of turns' `## Unreleased`. Expect a trivial
  merge there.
- The owed runs, on Windows and on macOS alike:
  - turns: `tests/test_tool_list.py`, `tests/test_run_limit.py`,
    `tests/test_host_life.py`, `tests/test_kill_guard_process.py`,
    `tests/test_acp_muse.py`, `tests/test_acp_chat.py` and
    `tests/test_acp_interactions.py`;
  - cache: `tests/test_timer.py` and the six files named under item 3;
  - `claude plugin test` on the moxi-turns plugin.

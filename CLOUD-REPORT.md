# B1 build: three small fixes of turns

Built in a cloud session on branch `claude/cloud-build-fxt4-b1`, from base
528b4448517233be1ae582cd3d25fff466313f71. There were no commits on the branch past the base
before this build, so no slice was done already. The scope is the text of `small-fixes.md`
in the round folder of the notes copy (see "The cloud session" for the `.bak` file beside it).

## Slice B1: the three fixes of small-fixes.md

| fix | result | commit |
|---|---|---|
| turns-grok-and-muse-refusals-say-run-it-by-itself | made | d74da717c |
| turns-codex-full-path-test-takes-a-short-folder-on-windows | made; the Windows run is owed | 7c2dc3886 |
| turns-runner-waits-two-seconds-for-the-endpoints-first-line | made; its TS tests are not run here and are owed | 5dcb300a3 |

### turns-grok-and-muse-refusals-say-run-it-by-itself — made (d74da717c)

- What changed: in `terminal/grok.py` the texts REFUSE_OLD, REFUSE_NO_VERSION, REFUSE_SANDBOX and REFUSE_SYSTEM end in "To use Grok without agents' messages, run `grok` by itself." In `terminal/muse.py` the texts REFUSE_OLD, REFUSE_NO_VERSION, REFUSE_SYSTEM and REFUSE_WINDOWS end the same way, with Muse and `muse`. That is eight texts in all. The advice before the new sentence stays: "Update Grok." / "Update Muse." / "Leave sandbox_profile out.". The "or" goes, because the sentence after it is now a separate sentence. Nothing in `named_terminal.py` changed. No call or interface was added.
- Tests: `test_terminal_grok.py` now pins the words through the parametrized refusal test, the system refusal and `test_the_exact_words_of_the_refusals`, which now covers all four Grok texts. `test_terminal_muse.py` pins them through the system refusal and the too-old/unread refusal, plus a new `test_the_exact_words_of_the_refusals` for all four Muse texts. Run against the code without the fix, 7 of these tests fail. With the fix, both files pass: 207 passed.
- Files: only the four that the fix names.
- Next slice needs to know: nothing.

### turns-codex-full-path-test-takes-a-short-folder-on-windows — made (7c2dc3886)

- What I found here (Linux): `test_codex_program.py` had its own `bare_path` fixture. That fixture's temp root came from `mkdtemp(prefix="mtp")`, a name 11 characters long. Its twin in `test_codex_limits.py` uses the one-letter `gettempdir()/"l"`. I added a pytest plugin in the scratch folder to print the pull's socket path (`moxi-turns-limits-*/app.sock`). For `test_with_a_full_path_set_the_host_and_the_pull_run_it` it gave 70 bytes at the base and 60 bytes with the fix, exactly 10 bytes shorter. That matches the fix's reading that the path is about 10 bytes over Windows' 108-byte limit. On Linux the test passes both ways, so the fix is confirmed only as far as path length goes. Whether the Windows red goes away is still open.
- What changed: `test_codex_program.py` drops its own `bare_path` and imports the twin's fixture with `from test_codex_limits import bare_path  # noqa: F401 - a fixture`. That puts the fixture in one place, the way `test_report_lost.py` already imports a fixture. Only the named file changed.
- Tests: `test_codex_program.py` and `test_codex_limits.py` together: 59 passed. `test_codex_program.py` five times at `-n 2`: 44 passed each time.
- A wording slip in the commit message: it says the program tests' socket path "is over the 108-byte limit" on Windows. That is the fix's likely cause, not yet proven on Windows. The commit is pushed, so I didn't amend it.
- Next slice needs to know: nothing.

### turns-runner-waits-two-seconds-for-the-endpoints-first-line — made (5dcb300a3); its own tests not run here

- What changed in `register.ts`: `HELLO_WAIT_MS` is 12000 on every system. `HELLO_WAIT_WINDOWS_MS` is gone. `helloWaitMs()` takes no argument, and its two call sites (`ready`, `afterHello`) call it that way. The comments that gave "2 s, 12 s on Windows" now say 12 s: the header's Windows paragraph, the internal-leg paragraph, the late ready, the headless rule, the constant's doc and `ready`'s doc. Only those lines changed. The waits themselves are untouched: a ready, or a headless call, still races the first line against the bound, and an endpoint that ends still resolves `helloP`, so the wait ends at once.
- Tests, in the package's own runner tests:
  - `tests/world.ts`: `HELLO_MS = 12000` on every system.
  - `tests/runner.test.ts`: "gives up after 12 s, on every system". A first line 5 s and 9 s after SessionStart is taken on every system; this replaces "taken on Windows, and not elsewhere". New test: an endpoint that ends during SessionStart's wait, before its first line, ends the wait at once, with no ask sent. `helloWaitMs()` is 12000.
  - `tests/guards.test.ts`: one test title changed from "2 s, 12 s on Windows" to "12 s".
- The 5 s test and the `helloWaitMs` test fail against the old 2 s code on Linux. The test where the endpoint ends passes either way: it guards the "still at once" half of the fix.
- **Not run here:** these TypeScript tests run only under `claude plugin test`, and this session may start no harness. The PATH of the pytest runs leaves `claude` out, so `test_claude_plugin_test_passes` and `test_claude_plugin_validate_passes` skipped. As a stand-in I ran `tsc --noEmit` over `register.ts`, `runner.test.ts`, `guards.test.ts` and `world.ts`, at the base and at the fix. Both runs give the same 21 errors, all about types the sandbox lacks (`claude-code` and the like). The fix adds no error.
- Other files, and why:
  - `packages/turns/README.md` line 1101 said a refused headless call "waits up to 2 s for the endpoint's table". The fix asks for README lines that give the 2 s to be set right.
  - `packages/turns/CHANGELOG.md` got one bullet under `## Unreleased`. CONTRIBUTING asks every behaviour change to say so there.
  - No contract line gives this 2 s. `socket-protocol.md:264` is a different bound.
- The Python tests that read `register.ts` passed: `test_claude_plugins` 7 passed and 3 skipped (no `claude`); `test_run_limit`, `test_tool_list`, `test_claude_setup` and `test_install_choices` 286 passed and 3 skipped.
- Next slice needs to know: nothing (this was the last).

### The whole build

- turns' whole suite, at the tip 5dcb300a3, at `-n 2`: 8013 passed, 44 skipped, 4 warnings, 666 s. No test failed, so no base comparison was needed.
- turns' browser tests (`-m browser`) in Chromium: 86 passed, 151 s.
- `moxi-dev check --static`: exit 0. The tags, refs, names, ruff, release, pronouns, machine, times, reads and starts steps passed.
- `moxi-dev check --only lint`: exit 0, with lint and sync passing for every package.
- `moxi-dev check --only names turns` and `ruff check` on the touched Python files passed before each commit.
- Changed test files, for the runs on Windows and macOS:
  - `packages/turns/tests/test_terminal_grok.py`
  - `packages/turns/tests/test_terminal_muse.py`
  - `packages/turns/tests/test_codex_program.py`
  - `packages/turns/src/moxi_turns/claude/moxi-turns/tests/runner.test.ts`
  - `packages/turns/src/moxi_turns/claude/moxi-turns/tests/guards.test.ts`
  - `packages/turns/src/moxi_turns/claude/moxi-turns/tests/world.ts`

### A flaw in the three code commits

The messages of d74da717c, 7c2dc3886 and 5dcb300a3 have no blank line between the subject and the body. Git reads each first paragraph as one long subject, which is not the repo's style. The commits are pushed, so I didn't amend them. When the build lands, the lead may want to reword them (for example, by squashing or rewording on the merge branch).

## Decisions the fixes left open

1. **The runner's version is not bumped.** Weight: medium. Changing `register.ts` changes the runner on the same leg. `test_claude_plugins.py` says such a change "needs a new version, or an install made before it keeps running the old one". A bump would touch `plugin.json`, `MOD_VERSION` and `RUNNER_VERSION_OF_LEG`, none of which the fix names. Another open build is also changing this file, so I left the version alone. 7785fe2bb, which set the 12 s on Windows, did not bump it either. This forecloses nothing: the lead or the other build can bump it. Until it moves, a Claude Code install that cached runner 0.3.23 keeps the 2 s wait on Linux and macOS. That is a deploy step for the lead.
2. **One shared fixture, by import.** Weight: low. I shared `bare_path` by importing the twin's fixture into `test_codex_program.py`, not by moving it into `conftest.py`. Moving it would have touched two files the fix doesn't name. Forecloses nothing.
3. **"Or" before the new sentence.** Weight: low. The old texts read "Update Grok, or leave the name out." I made them "Update Grok. To use Grok without agents' messages, run `grok` by itself.", which is the fix's own sentence after the advice it says stays. Forecloses nothing.
4. **CHANGELOG for fix 3 only.** Weight: low. Fix 1 changes only the words and fix 2 only a test. Recent small fixes of this kind added no CHANGELOG line. Forecloses nothing.

No switch was added.

## The cloud session

- **The notes copy:**
  - Where: `/home/user/moxi-notes`, beside `/home/user/moxi`. Size 768M (`du -sh`, `.git` included); 36,977 files outside `.git`.
  - Clone time: unknown; it was there before my first command.
  - Read: `notes/designs/fixes-turns-4/cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`, `slices-b1.txt` and `round-note.md`, plus a diff of `small-fixes.md` against `small-fixes.md.bak-20261230`.
  - The `.bak` file names a different third fix, `turns-codex-window-flashes-at-the-first-prompt-on-windows`. I built from `small-fixes.md`, as the brief names it and as its text matches `base-b1-1.md`.
  - Not read: `queue-fxt4-b1-vb1.md`. It is the checker's brief, and nothing sent me to it.
  - Files I was sent to that were missing: the comms messages the fixes cite (`comms:4611686018427473623`, `comms:4611686018427473773`). They are not files, and I went on from the fixes' text. No other missing file; the brief's "frozen design" for a fix flow is `small-fixes.md` itself.
- **What this session could not do that a builder on the lead's computer does:**
  - It ran no `moxi rounds` command (claim, next, check, merge-target, finish, switch).
  - It had no mini-2, no mac-1 and no `moxi remote run`.
  - It made commits without `moxi repo rules` and its Commit-Check trailer: plain messages ending in `[skip ci]`.
  - It had no skills; for the commit and the naming rules I followed CONTRIBUTING.md.
  - It could not run `claude plugin test`, since no harness may start here.
- **What I installed or worked around:**
  - `/etc/uv/uv.toml` with native-tls, the `checker` user, uv and the CA bundle copied: about 1 minute.
  - `tini` from apt: about 1 minute, overlapped with reading.
  - `uv sync --all-packages` in the background: about 1 minute.
  - Every `uv run --locked` rebuilt the workspace's 29 packages, which added 5–20 s to each run. I left it as it was.
  - Playwright asked for chromium revision 1248 and the machine had 1243. I symlinked both chromium folders under `/home/checker/.cache/ms-playwright`: under 1 minute, and the browser tests passed on 1243.
  - My first socket-path probe wrote a file from inside a fenced test. The fence made the pull fail, so the test looked red. I moved the probe's output to stderr: about 2 minutes.
- **Times (UTC, 2026-12-30):**
  - First command 14:11:15. Pushes at 14:17:41 (fix 1), 14:21:02 (fix 2) and 14:25:30 (fix 3). The last push is the push of this report, just after 14:45.
  - Test and check runs took about 25 of the about 34 minutes: the whole suite 11 min, browser tests 2.5 min, `--static` 3 min, lint about 1 min, the per-fix runs about 4 min.
- **Tokens**, taken at 14:44:51 from `/root/.claude/projects/-home-user/370475a6-5dcd-5a9c-89fb-24d81e5da1f1.jsonl`, counted once per message id:
  - input_tokens: 147
  - cache_read_input_tokens: 7,986,862
  - cache_creation_input_tokens: 114,079
  - output_tokens: 29,549
  - requests: 78

## Hand-in

state: done
left: the TypeScript runner tests of fix 3 are not run, on any system: `claude plugin test packages/turns/src/moxi_turns/claude/moxi-turns` (or `uv run --locked python -m pytest -m slow packages/turns/tests/test_claude_plugins.py` with Claude Code on PATH), on Linux, Windows and macOS, and must show " 0 fail"
left: fix 2's Windows proof: on mini-2, `uv run --locked python -m pytest "packages/turns/tests/test_codex_program.py::test_with_a_full_path_set_the_host_and_the_pull_run_it"`; still red there means its logged reason goes back on the list
left: the touched turns test files on Windows and macOS: `uv run --locked python -m pytest -n 2 packages/turns/tests/test_terminal_grok.py packages/turns/tests/test_terminal_muse.py packages/turns/tests/test_codex_program.py packages/turns/tests/test_codex_limits.py`
owed: turns' browser tests in Firefox and WebKit: `uv run --locked python -m pytest -n 2 -m browser packages/turns/tests` with each engine
owed: the render set, and a look at any picture a render test writes (no page changed in this build)
owed: the scoped check at the tip: `moxi rounds check moxi/fixes-turns-4 B1 --wait`
owed: a runner version bump, if the lead wants installed runners to take the 12 s (decision 1)

All three fixes are made, one commit each, in the order of `small-fixes.md`: d74da717c, 7c2dc3886 and 5dcb300a3. Nothing is left uncommitted. The whole turns suite and turns' Chromium browser tests are green at 5dcb300a3, and `moxi-dev check --static` and `--only lint` pass there. The lead queues the finish: I ran no `moxi rounds finish`.

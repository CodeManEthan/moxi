# B1 build report: three small fixes of statusline

Branch `claude/cloud-build-fxst1-b1`, base `838ea22c7fee366de4c830492b9e5a4dda2cfd8b`.
One slice, the whole stage. Built in a cloud sandbox (Linux, Chromium only).

## The fixes, one line each

- **statusline-git-bash-under-ucrt64: left out.** Its first step, to be done before
  anything is built, is to watch Claude Code run a status line on a Windows machine whose
  first git is `Git\ucrt64\bin\git.exe` and see which shell it uses. There is no Windows
  here and no harness may be started here, so the step could not be done, and the fix
  says to widen `shell.find()` only to what was seen. `shell.py` is untouched.
- **statusline-compile-tests-red-on-windows: made, in the tests** (commit `721771591`).
  Not seen failing or passing on Windows from here: see owed.
- **statusline-saved-message-gone-before-its-place-is-read-firefox: made, in the page**
  (commit `7c71c5d0f`), with one file more than the fix names (a Node test, reason below).
  Failed first and passed after in Chromium, with the order forced; not run in Firefox.

## Slice B1

### Commit 721771591: statusline: keep the compile tests' bytecode paths short

Changed test file: `packages/statusline/tests/test_compile.py`. `compile.py` is untouched.

What I found, by reading (nothing was run on Windows). The tests set
`sys.pycache_prefix` to `tmp_path/pycache` and keep the made-up modules in
`tmp_path/site`. Python writes a source's bytecode at the prefix joined with the source's
whole path, so a made-up module's `.pyc` path holds pytest's temp folder twice. With the
temp folder at `T` characters, the longest file (`moxi_alpha\sub\__init__`) is written
through a temporary name of about `2T + 197` characters (pytest's
`pytest-of-NAME\pytest-N\popen-gwN\test_...0` twice, and the 14 or so digits
`importlib` adds to the name while it writes). Windows refuses a path over 259
characters unless long paths are switched on, and `compileall` under `quiet=2` swallows
the refusal. It fits what was reported, point for point:

- alpha's segment sources are exactly 8 files, and the install said 8 files could not
  be compiled; the core's and statusline's own files, whose paths hold the temp folder
  once, compiled;
- the three tests red every run are the three that need a made-up module's bytecode
  current; `test_the_doctor_row_names_a_stale_segment_file`, which expects warn, passes;
- `test_current_follows_the_source` compiles `tmp_path\plain.py`, a shorter name: its
  path lands within a character or two of the limit when the temp folder sits in a
  work folder with a 13-character job name, and the digits `importlib` adds vary by
  one between runs. That is the one run in two;
- a shorter work folder changes nothing because the three tests' paths are over the
  limit at any work folder length (about `257 + 2 x job name`).

So compiling does not fail for a person on Windows: with no prefix set, bytecode goes
beside the source in `__pycache__` and no path is doubled. It fails only under the tests'
setup, so the tests are mended, as the fix's text asks for that case. The prefix and the
made-up modules now each sit in a short directory of the test fence (`short_dir`). The
longest path becomes about `2T + 105`; measured here, 108 characters where the old
layout gives 147 with a short test name (about 187 with the real ones).

No new test: the fix's tests are the file's own, which fail on Windows without it.

Tests: `test_compile.py` 8 passed (`-n 2`). Check: names pass, ruff pass.

### Commit 7c71c5d0f: statusline: keep Saved on the page after a Save

Changed files: `web/src/sync.ts`, `tests/test_browser_page.py`,
`web/test/sync.test.mjs`, the built `src/moxi_statusline/web/page.js` and
`build-stamp.txt` (from `npm run build`), `CHANGELOG.md`.

Which it is: the page puts another message in Saved's place, and it is the page's fault.
A preview asked just before Save (the move's) carries the old base. When the page server
reads it after the save's write it answers 409. If that 409 reaches the page before the
save's 200, `previewNow` starts a read of the state; the save's answer comes, Saved is
shown; then the read ends and `previewNow` sets the warn message "The saved config
changed since the page read it; your changes are kept over it." over Saved. A person who
presses Save right after a move can see that, with nothing having changed but their own
save. The test's order only makes it likely (move, then Save at once).

The mend: after that read, `previewNow` stops when the draft it previewed is no longer
the page's draft. Only a Save that was answered replaces the draft, and Save then
previews the new one itself. The 409 of a file that moved by another hand is handled as
before. No wait was lengthened and nothing is retried.

Tests, each red without the fix and green with it:

- `tests/test_browser_page.py::test_saved_stands_when_the_preview_asked_before_the_save_is_answered_after_it`:
  holds the page's requests and lets them through in the failing order. Without the fix
  it fails at the second look for Saved (the warn message stands there).
- `web/test/sync.test.mjs`, "a preview's 409 that the page's own Save caused leaves
  Saved standing": the same order against `Sync` with a fake server. Without the fix:
  expected 'ok', actual 'warn'. **This file is not one the fix names.** Reason: it is
  where `sync.ts` has its tests, it pins the order exactly with no browser, and it runs
  wherever the Node tests run, whatever the browser lane does.

Runs (Chromium 1243 standing in for the revision Playwright asks, node v22.24.0):

- Node tests of statusline's web: 43 pass, 0 fail (`npm test -w packages/statusline/web`).
- `npm run check`: 13 packages, types and built files match. `moxi-dev stamp`: pass.
- The new browser test with the test the red was seen in, five times at `-n 2`: 2 passed
  each time.
- statusline's browser tests whole, `-m browser -n 2`: 12 passed in 30 s.
- statusline's whole plain suite, `-n 2`: 347 passed, 4 skipped (all four are
  Windows-only tests).
- Check: names pass, ruff pass.

### Before hand-in

- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads, starts all pass).
- `moxi-dev check --only lint`: statusline passes. The run's exit is 1 for moxi-dev alone:
  `tests/test_kit.py:960 DEP001 '_wmi' imported but missing from the dependency
  definitions`. That file is untouched and the same at the base; `_wmi` is a module
  Python has only on Windows.
- One red seen that is not this build's:
  `tests/test_detect.py::test_digits_inside_a_longer_token_find_no_number_when_the_draws_collide`
  failed in the first whole run and in two runs alone a minute later, one of them with
  my second fix stashed, so at the first commit's tree, which does not touch it ("Left
  contains 7 more items, first extra item: (11, 49, 33)"). From 02:23 UTC it passed six
  times alone and in the whole suite. It is a chance red that follows the clock, not
  mended here.

## Decisions

- **The compile fault is put down to the path limit, though the fix's text says a short
  work folder ruled that out.** Weight: major for this fix, since it rests on reading and
  on arithmetic, not on a Windows run. It forecloses nothing: if the Windows run is still
  red, the tests' change is harmless and the trace starts again from that log.
- **The made-up modules' folder moved to a short directory as well as the prefix**, by a
  `site` fixture in `test_compile.py` that stands in for the conftest's. Weight: minor.
  The prefix alone would bring the longest path under the limit on the two layouts I
  could reckon, with less room.
- **A Node test in a file the fix does not name.** Weight: minor; reason above.
- **No changelog line for the tests' mend; one for the page's.** Weight: minor.
- **Without the skills the brief names:** CONTRIBUTING.md was read for naming, comments,
  lists and the changelog. Commit messages follow `git log`'s form (subject, plain body),
  with no trailers and no Commit-Check line, since there is no `moxi repo rules` here.
- No switch was added. No deploy step. No setting, surface or public name was added.
- The brief's rule on a render test: the page has one already
  (`test_items_on_both_rows_and_a_changed_draft_cut_off_no_text_at_any_width`), so none
  was added.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout. 715M, 34125
  files. It was cloned before my first command, so I can't tell how long its clone took.
  Read: `notes/designs/fixes-statusline-1/cloud-prompt-b1.md`, `brief-b1-build-1.md`,
  `base-b1-1.md`, `small-fixes.md`, `round-note.md`, `lead-notes.md`, `slices-b1.txt`.
  Not read: `queue-fxst1-b1-vb1.md` (the checker's brief).
- **Sent to and not there:** the three Windows logs
  (`~/tmp/fleet-helper/wm/dw-b27-mini-2-main.log`, `dw-b27-mini-2.log`,
  `dw-b27-mini-2-short.log`, named in small-fixes.md) and the two comms messages
  (`comms:4611686018427465596`, `comms:4611686018427467400`). I could go on without
  them; the logs would have shown the refused paths and settled the first decision. The
  brief speaks of a frozen design with a builds section: the round's folder holds none,
  and the lead note says small-fixes.md is the scope.
- **The base:** the branch `ci/queue-838ea22c7fee-1087` was not on the remote. The one
  `git fetch --unshallow origin` brought the commit, and the branch was made from it.
- **Could not do here:** the rounds commands (claim, next, check, merge-target, finish,
  switch): no round store. The test machines: no Windows, no macOS, no remote run. The
  commit step: no `moxi repo rules`, so no Commit-Check trailer. Skills: none of the
  brief's is here. Firefox and WebKit: not installed. A render set and a look at the
  render test's picture: not made.
- **Installed or worked around:** the test user, uv's trust setting, tini and the
  Chromium link, about 1 minute together; `uv sync` and `npm ci`, 5 seconds; Chromium
  1243 linked under the name of revision 1248, with ffmpeg 1011 as 1013; node and npm
  taken from `/opt/node22/bin`, which is not on the test user's PATH by default.
- **Times (UTC, 2026-12-29):** first command 02:10:59; last push is this report's, about
  02:32. Of about 21 minutes, about 9 were test and check runs (static check 4 minutes,
  lint 1 minute, pytest and Node about 4).
- **Tokens,** summed once per message id from
  `/root/.claude/projects/-home-user/b8e54e7f-f901-56fa-a981-0cd38c2e3ccf.jsonl` at
  02:28:40 UTC, before this report was written: input_tokens 77,
  cache_read_input_tokens 3754863, cache_creation_input_tokens 98612, output_tokens
  29105, requests 40.

## Hand-in

state: done
left: statusline-git-bash-under-ucrt64 is left out: its first step needs Claude Code running a status line on a Windows machine whose first git is Git\ucrt64\bin\git.exe. It goes back to wait: moxi rounds fix back moxi statusline-git-bash-under-ucrt64 --reason "its first step needs a Windows machine with ucrt64 git and Claude Code; none in the build's sandbox"
left: the compile tests' mend was not seen red and green on Windows. On mini-2, in the work folder, at the base and at the tip: uv run --locked python -m pytest packages/statusline/tests/test_compile.py
left: the Saved fix was not run in Firefox: uv run --locked python -m pytest packages/statusline/tests/test_browser_page.py -m browser --ui-browser firefox -n 2
left: WebKit, the same file: uv run --locked python -m pytest packages/statusline/tests/test_browser_page.py -m browser --ui-browser webkit -n 2
left: the render set and a look at the picture the page's render test writes: uv run --locked python -m pytest packages/statusline/tests/test_browser_page.py -m render
owed: macOS run of the two changed Python test files on mac-1: uv run --locked python -m pytest packages/statusline/tests/test_compile.py packages/statusline/tests/test_browser_page.py
owed: Windows run of statusline's whole suite on mini-2: uv run --locked python -m pytest packages/statusline
owed: the cloud check of the tip (moxi rounds check moxi/fixes-statusline-1 B1 --wait), sent by the lead or the queue
owed: the branch here is claude/cloud-build-fxst1-b1, not fixes-statusline-1: the lead brings its two commits over, without CLOUD-REPORT.md and with the Commit-Check line the commit step adds

Two of the three fixes are built, each in its own commit, and both commits end in
`[skip ci]`. Changed test files for the lead's runs: `packages/statusline/tests/test_compile.py`,
`packages/statusline/tests/test_browser_page.py`, `packages/statusline/web/test/sync.test.mjs`.
Nothing of mine is still running. Nothing is uncommitted but this report's own commit.

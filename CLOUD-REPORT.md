# B1 build: the 5 small fixes (cloud session)

Branch `claude/cloud-build-fxr7-b1`, from the base `cb0340c765781b159cb203a2b050484eb4f98d5f`. The brief is `brief-b1-build-1.md`, with `base-b1-1.md`, of the round's folder. The fixes are in `small-fixes.md`. This report stands in for `b1-build.md`.

## Slice 1: every fix of small-fixes.md

Three fixes are made, each in its own commit. Two are left out, with the reasons below. The commits are in the order they were made. The brief takes the fixes in the file's order only where one fix names another, and none does.

| fix | result | commit |
|---|---|---|
| rounds-row-keyboard-order-differs-from-the-drawn-order | made, as its text asks, with a narrower reach (see below) | `e8d69144a` |
| rounds-asks-texts-say-a-persons-reply | made | `30ce09cf0` |
| rounds-git-range-read-as-a-file-name-in-a-long-folder-on-windows | made; its Windows test is owed | `a44f3bf39` |
| rounds-suite-runs-past-its-1800-second-bound-on-githubs-linux | left out: it is already done at the base | none |
| rounds-suite-near-its-bound-the-lander-tests-lead | left out: no mend in the shared fixture meets the cause | none |

### rounds-row-keyboard-order-differs-from-the-drawn-order (`e8d69144a`)

**What I found.** The fix's text names two mismatches. At the base only one of them is still there.

- **The usual-times link: already right at the base.** `1875dae1c` made the link the first of the heading's acts, through the `usualLink` slot in `boxes.ts`. A probe in Chromium at 1280 px found the link drawn first (x 595), then Expand all (856), Collapse all (953) and the picker (1058). That is also the document's order, and no CSS `order` rule applies to them. Nothing was left to change in `boxes.ts`.
- **The round's bar: still wrong.** Under an open round the door held, in document order: the door head, the path, `.path-usual` (the builder lines), `.tround` (the round's bar), `.teach`. `TIME_STYLES` drew them, by `order`, as: head, path, bar, builder lines, teach. The probe measured the tops: path-usual at 524 px and tround at 472 px.

**What was built.**

- `path.ts`: `roundPath` takes a fourth argument, `PathTime { bar, each }`. It draws `bar` right after the path's frame and before the builder lines, and `each` after them.
- `times.ts`: `roundTimes` now returns a `PathTime`, nothing in both parts when the round has no bar. The three `order` rules and their comment are gone from `TIME_STYLES`.
- `page.ts` passes `roundTimes(...)` into `roundPath`. This file is outside the fix's list: without it the slot would have no caller.
- The bundle `page.js` and `build-stamp.txt` were rebuilt with `npm run build`.

**The test.** `test_browser_rounds.py::test_an_open_round_s_parts_are_met_by_keyboard_and_reader_in_the_drawn_order` runs at 1280×800 and 390×844, each in both time arrangements of the kit. It opens the six-build round and its each-build times, then:

- reads the door's parts in document order against their drawn tops;
- tabs from the row's button through the row and finds the parts met in that same order.

It was red with the base's built `page.js`: at index 2 it met `path-usual` where `tround` was expected, and the tops were not in order. It is green with the fix.

**Tests.**

- `test_browser_rounds.py`: 65 passed, Chromium, -n 2.
- `test_browser_page.py`: 150 passed.
- `test_browser_round.py`: 24 passed.
- `npm run check`: types and built files match.
- The rounds web Node tests: 260 passed.
- `moxi-dev stamp`: pass.

The added test waits on no time, process or socket, only on the page's state, so the rule of five repeats does not apply to it.

### rounds-asks-texts-say-a-persons-reply (`30ce09cf0`)

This fix changes words only. Each place now names both replies that comms hands over: one a person sent, and one that carries a words line, whoever sent it. The places are:

- the comment above the `moxi.comms.asks` entry point in `pyproject.toml` (now line 119);
- the module text of `asks.py` (line 20);
- the `replied` docstring (line 621);
- `tests/test_asks.py` line 3, and its section heading at line 348.

The line numbers the fix gives had shifted since it was written.

Tests: `test_asks.py` 63 passed; names check and ruff pass.

### rounds-git-range-read-as-a-file-name-in-a-long-folder-on-windows (`a44f3bf39`)

**The cause.** git's source shows it. When no `--` follows the revisions, `setup_revisions` calls `verify_non_filename` on each revision argument. That function `lstat`s the argument as a path in the work tree. Any error other than "no such file" makes git die with `failed to stat '<arg>'`. The log's lines match this exactly: a root of about 190 characters plus an 82-character range passes MAX_PATH.

**The fix.** Each rev-list in `gitreads.py` that takes an `A..B` range now ends in `--`. Those are `_oldest_past`, both reads in `_bringing_merge`, `between` (after its `^` commits) and `holds_non_merge`. The module text says why.

**The tests** are in `tests/test_gitreads.py`:

- `test_a_range_is_read_as_commits_beside_a_file_of_the_same_name` runs on every system. It puts a file named like each range in the work tree and runs every range read. Before the fix git refused it with "ambiguous argument … both revision and filename", the same `verify_non_filename` path, so it was red here. It is green now.
- `test_a_range_is_read_where_the_root_and_the_range_pass_the_path_limit` runs on Windows only. It copies the repo to a root of 190 characters and asserts that root plus range passes 260 before it reads. It skips here. It is owed on Windows, where it should be red at the base and green at the tip.

**The same call elsewhere.**

- In rounds:
  - `sending.py:245` already ends its rev-list in `--`.
  - `checking.py:4593` (`rev-list --merges --parents tip ^since ^base`) and `private_files.py:222,224` (`rev-list … tip --not head`) pass only single ids of 40 or 41 characters. Their path check passes the limit only for a root over about 218 characters. They are outside the fix's file, so I left them unchanged; each would take a trailing `--`.
  - `proof_gate.py:35` hands its range to repo's `api.proof`.
- In repo: `proof_read.py:59` already passes `--end-of-options` and `--`.
- In the core, `moxi/git.py` makes no range call. Nothing there needs a change.

**Tests.**

- `test_gitreads.py`: 46 passed, 1 skipped (the Windows test).
- `test_render_step.py`, `test_check_proof.py`, `test_drift.py`: 170 passed. These hold the three reds of the Windows log.
- `test_kept_rows.py`, `test_queue_kept.py`: 37 passed. The kept git answers key on the argv.

### rounds-suite-runs-past-its-1800-second-bound-on-githubs-linux: left out, already done at the base

The red run (52925116829, at `f621d79612`) ran with `MOXI_TEST_SUITE_BOUND_S: 1800`: line 2083 of the linux log in the notes, and its cut at line 4484. The base holds `54b70ba1c`, "ci: room for rounds' whole suite in the linux and rounds-macos jobs", which `f621d79612` does not. That commit made the fix's decision already:

- the linux job's two checks in `ci.yml` give a package 2700 s;
- the job has 150 minutes, against the run's 6881 s with rounds cut at 1800 s;
- `queue.yml`'s rounds-macos leg stops at 5400 s;
- `packages/moxi-dev/tests/test_workflows.py` pins these values.

Neither `check.py` nor `test_contract.py` has anything left to change: the default bound of 900 s stays, and the workflows set their own. So this fix is not made again. Its fix-back command is owed below.

### rounds-suite-near-its-bound-the-lander-tests-lead: left out, the cause is not in a shared fixture

I measured first, as the fix asks, under cProfile on this 4-core machine.

**`test_queue_batch::test_halving_finds_the_one_bad_member_of_eight…`** (7.4 s plain, 12.1 s under cProfile):

- 1,461 git calls through `gitreads.Git.answer`, 1,509 processes in all: about 5.0 s, about 3.3 ms each;
- 108 log writes, each re-rendering the round's note through `rendering.on_append`: 4.4 s;
- setting up the test's repo: 0.27 s of setup;
- making eight ready members (`ready_many`): 4.4 s of the call, mostly those renders;
- real sleeps: none.

**`test_check_cloud_choice::test_a_check_only_the_cloud_fits_waits_out_a_full_cloud`** (16.2 s):

- the clock is already handed in: the `place` fixture patches `_monotonic` in `cloud_place`, `check_driver` and `checking` to the test's `passed`;
- the time goes to about 2,000 fake one-second polls across the 1000 s `WAIT_S`;
- each poll reloads settings: 6,237 `settings.load` calls, 6.3 s, with the check-line and cloud-session files read again on each poll.

`with_only_the_cloud_left_a_check_tries…` took 2.65 s here.

So the time is shipped code's own work, for each test: real git processes, a note render on every write, and the settings read again on every poll. None of it is a wait a fixture could hand in. Each mend I can see is one of two kinds:

- It stubs that work in the fixture: the render, or git. That loses what the tests cover, a restriction the fix did not ask for.
- It changes shipped code: kept answers for git, a batched render, a kept settings read. That is outside the fix's files, which are all tests, and it is a design call.

A larger fake poll step would change what the cloud tests assert ("took nothing for 1000 s"). By the lead note, I left the fix out with these figures. Its fix-back command is owed below.

## Decisions

- **The keyboard-order fix reaches only the bar.** At the base, the link half of the fix is already as drawn, so `boxes.ts` is unchanged. Weight: minor. It forecloses nothing.
- **`page.ts` is changed outside the keyboard-order fix's list.** It is the caller of the new slot, with one call rewritten. Weight: minor. It forecloses nothing.
- **The range fix uses `--` after the range, not `--end-of-options` before it.** `--` is what stops git's path check. The ranges are full ids the code builds, so no argument can start with `-`. Weight: minor. It forecloses nothing.
- **Single-id rev-lists stay as they are.** The ones in `checking.py` and `private_files.py` are outside the fix's file and are named above. Weight: minor. A later fix can add `--` to them.
- **The 1800-second fix is left out as already done at the base.** The bound is now 2700 s and the job has 150 minutes, by `54b70ba1c`. Weight: minor. It forecloses nothing: a split job stays open if the suite grows past 2700 s.
- **The lander-tests fix is left out.** Its cost lies in shipped code's git calls, renders and settings reads, not in a fixture. Weight: moderate, since the suite stays near its bounds. It forecloses nothing. Its mend needs a design call: cache, batch, or split the suite.
- **No switch** was added, and there is no deploy step.

## Whole-suite run and checks

I ran rounds' whole suite once, at the tip `e8d69144a`, in ten parts of about 29 test files each, in the foreground order of a script started detached. Each part ran `-n 2 --dist worksteal` under `timeout 1500`, from 05:04:35 to 05:46:28 UTC.

- **Without browser tests:** 14,100 passed, 8 skipped, 68 failed. The 68 are all in `test_rule.py`, and all 68 are red at the base too: `test_rule.py` alone at `cb0340c` gives 68 failed, 102 passed.
  - The cause is this sandbox's Python, 3.12.3. Each failure is `moxi rounds: error: unrecognized arguments: Q1`.
  - `rule`'s parser has an optional positional `ITEM` (`nargs="?"`), and the tests pass it after the options. argparse in 3.12.3 refuses that. I proved it with a three-line parser that is not moxi's.
  - Later 3.12 releases, which CI's setup-uv installs, accept it.
  - It is not from this build and not mended here.
- **Browser tests, Chromium, -n 2:**
  - `test_browser_rounds.py`: 65 passed. This holds the 4 cases of the new test.
  - `test_browser_page.py`: 150 passed.
  - `test_browser_round.py`: 24 passed.
  - `test_browser_acts.py`, `test_browser_answers.py` and the three `test_browser_home_*.py` files: 47 passed.
- **A baseline:** `test_browser_rounds.py` at the base also passed whole, 63 of 63, in a probe run.
- **Timed tests:** none was red on its bound.

- `moxi-dev check --static`: exit 0. Every step passes: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts.
- `moxi-dev check --only lint`: exit 0. Every package's import rules and deptry pass.
- `moxi-dev check --only names packages/rounds` and ruff on each touched file: pass before each commit.

## Changed test files, for the lead's runs on Windows and macOS

- `packages/rounds/tests/test_browser_rounds.py`
- `packages/rounds/tests/test_gitreads.py`
- `packages/rounds/tests/test_asks.py` (its words only)

## The cloud session

**The notes copy**

- It was at `/home/user/moxi-notes`, beside the checkout: 845 MB, 40,171 files. It was already cloned when the session started, so I can't tell how long the clone took.
- I read these files of it:
  - the round's folder, `notes/designs/fixes-rounds-7/`: `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`, `round-note.md`, `slices-b1.txt`;
  - `notes/designs/rounds-row-design/verify-b6-rrd-b6-vb1.md` (L77 and its decision), and by grep `lead-notes.md` and `recheck-b6-rrd-b6-a1.md` in the same folder;
  - by grep, `notes/reports/2026-12-31-b9-run-52917941735-windows-rounds-third.log.txt` (the "Filename too long" reds) and `notes/reports/2026-12-31-b9-run-52925116829-linux.log.txt` (its bound of 1800 s and the cut).
- Files I was sent to that are not in the copy:
  - the comms messages each fix names (`see: comms:…`). I went on from the fixes' text.
  - the queue files `queue-fxr7-b1-*.md`, which are in the copy but not mine to read.
  - no picture was needed.

**What this session could not do that a builder on the lead's computer does**

- The rounds commands: claim, next, check, merge-target, finish, switch and fix back. The two fix-backs are written as owed.
- The test machines: mini-2 for Windows and mac-1 for macOS. Their runs are owed.
- Firefox, WebKit, the render set, and a look at the pictures.
- The commit skill's step and `moxi repo rules`. Each commit is in the repo's form, with no trailers, ending `[skip ci]`.
- The skills the brief names (commit, module-shaping). I read CONTRIBUTING.md instead. No public surface moved beyond `roundPath`'s new argument and `roundTimes`' return, both inside the page's own sources.

**What I installed or worked around**

- uv's `native-tls`, the checker user, the certificate bundle, and tini: about 1 minute.
- The Chromium symlinks from Playwright's revision 1248 to the preinstalled 1243: under 1 minute.
- `npm ci` at the root for the web build and compare: about 1 minute.
- A probe test file I made in `packages/rounds/tests` and removed. It star-imported the file it probed, so it ran all 63 of that file's tests, about 5 minutes.
- A foreground command here ends at 2 minutes, not 10. Every longer run went detached, and I waited on its log.

**Times (UTC)**

- First command: 2027-01-01 04:27:41.
- Last push: the push of this report, at 05:48 UTC on 2027-01-01.
- Test and check runs took about 70 minutes of the roughly 85 minutes of wall time:
  - the whole suite: 42 minutes;
  - browser runs: 15;
  - static and lint: 5;
  - the profiles, the names checks and the small runs: about 8.

**My token count**, taken at 05:48:08 UTC from this session's transcript under `/root/.claude/projects/-home-user/`, summed once per message id:

| figure | count |
|---|---|
| input_tokens | 254 |
| cache_read_input_tokens | 20,164,605 |
| cache_creation_input_tokens | 186,855 |
| output_tokens | 50,299 |
| requests | 134 |

## Hand-in

state: done
left: the Windows run of the range test, red at the base and green at the tip: on Windows, `uv run --locked python -m pytest packages/rounds/tests/test_gitreads.py -k range_is_read`
left: the Windows run of rounds' third leg that was red, at the tip: `uv run --locked moxi-dev check --full --package rounds --test-file test_render_step.py`
owed:
- Windows: `uv run --locked python -m pytest packages/rounds/tests/test_gitreads.py packages/rounds/tests/test_asks.py -n 2`
- Linux on CI's Python, to see test_rule.py green (red here under Python 3.12.3): `uv run --locked python -m pytest packages/rounds/tests/test_rule.py -n 2`
- macOS: `uv run --locked python -m pytest packages/rounds/tests/test_gitreads.py packages/rounds/tests/test_asks.py -n 2`
- Windows, Chromium: `uv run --locked python -m pytest packages/rounds/tests/test_browser_rounds.py -m browser -n 2`
- macOS, Chromium: `uv run --locked python -m pytest packages/rounds/tests/test_browser_rounds.py -m browser -n 2`
- Firefox and WebKit runs of rounds' browser suite: `uv run --locked moxi-dev check --full --package rounds` on the lead's computer, with its Firefox and WebKit tooling
- the render set at the tip, by `moxi rounds render` as the lead runs it for this stage
- a look at the open round's pictures (`rounds:times/kestrel/time-six`), in which the bar still stands above the builder lines
- fix back, already done at the base: `moxi rounds fix back moxi rounds-suite-runs-past-its-1800-second-bound-on-githubs-linux --reason "already made at the base by 54b70ba1c: the linux job gives a package 2700 s and the job 150 minutes"`
- fix back, the cost is in shipped code: `moxi rounds fix back moxi rounds-suite-near-its-bound-the-lander-tests-lead --reason "measured: the time is shipped code's git calls, a note render per write and a settings read per poll, not a fixture's; the mend needs a design"`

Three fixes are made, each in its own commit, and two are left out for the reasons above. The lead queues the check; this build does not finish. No new test in this build waits on time, a process or a socket.

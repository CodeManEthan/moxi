## Fix pass (rj-b10-f1)

Branch `claude/cloud-build-rj-b10-f1`, from 0bde02b904 (the first builder's tip, the same
files as 24499fd674). The fix is one commit, d418acaecc75f6e494596a1f27be5e63849a836c,
which is the new tip of the code. This report follows it in a commit of its own. An earlier
notes commit, bab1d371a, held only this file.

**Merge.** None. The lead's note says no merge of main, and the cloud prompt says never
to merge or fetch main.

**L1 (minor): fixed.** `page_look.py` gains `page_look.last_reading(state, build)`. It
gives the newer, by log line, of two things:

- the newest render report's verdict that names its set's mark (`set_mark` not None);
- the newest `render.ran` that `render_step.is_read_set` counts as read with no judge,
  while no render finding was open at its line.

`page_look.owed` reads it in place of `render_step.last_verdict`. The rest of `owed` is as
it was: the start moves only when the reading is later on the first-parent line than the
last look and is on the line to the head. A report with no set after one with a set no
longer hides the one with a set (lead's point 1). `render_step.last_verdict`,
`counts_for` and the render step are untouched (point 2). The module docstring and the
README's page-look paragraph now follow the row (point 4). The other "last render
verdict" lines of the README are about the render step and stay. An older report that
carries no mark counts for nothing here, and nothing was built for that (point 5). The
CHANGELOG entry of B10 says nothing about render verdicts, so it is unchanged.

**Tests** (all in `packages/rounds/tests/test_page_look.py`, the one changed test file):

- `judged(path, head, *, mark=...)` now names a set by default. `mark=None` gives a report
  with no set.
- `test_a_render_verdict_later_on_the_line_counts_for_the_paths` is split in two:
  - `test_a_render_verdict_with_a_set_later_on_the_line_counts_for_the_paths` turns red
    when the render clause is dropped (`judged = None` in `owed`);
  - `test_a_render_verdict_with_no_set_leaves_the_look_owed_from_the_base` is red at
    0bde02b904.
- `test_a_render_verdict_before_the_last_look_does_not_move_it` now uses a verdict with a
  set. It turns red when `_on_line(git, since, judged[1])` is dropped from the condition.
- New: `test_a_render_report_with_no_set_after_one_with_a_set_leaves_the_start_there`. It
  is red at 0bde02b904, and red when the render clause is dropped.

Each of these was run in this sandbox: the two no-set tests failed with the source fix
stashed; each mutation failed the test named above; and all 26 pass with the fix.

**Citations moved:** none.

**9.2's table in the code after the fix:**

- *yes / `by_hand.paths` / the last look.* B10 reads "yes" from the recorded
  `command_set` (`pictures_here`). `out_of_scope` gives "a judge reads the pictures of
  its pages" and no look is owed. There is no `by_hand` before B11, as 9.2's "Before B11
  there is no file" says.
- *no / `by_hand.paths` / the last look.* No `by_hand` table can exist before B11, so B10
  never reaches this row on its own. The third row covers every "no".
- *no / `paths` as well / the later of the last look and the last render verdict that read
  a set.* `owed` reads the recorded `render.paths`. `S` starts at `last_look`'s head (else
  the base) and moves to `last_reading` only where that is later on the line. A render
  report that names no set is passed over, and the newest one before it that names a set
  counts.

**Does the command line take a render report on a build with no recorded command?** Yes,
by a reading of the code alone; no run proves it. `verdicts._of_build` takes a step report
for `render` wherever the flow has a `render` report step. For a render report it adds
only `_render_states`, `_before_unmet` and `_set_unmet`, and `_set_unmet` passes a report
with no `set`. Nothing there reads `command_set` or `render_step.out_of_scope`. As the
lead asked, that is unchanged.

**Decisions M1 to M6:** unchanged. Every change is inside `packages/rounds`, in files the
build already touched.

**Runs** (all in this cloud sandbox: Linux, 4 cores, Python 3.12, as user `checker`, under
tini and timeout, at -n 2 or less, one at a time):

- `tests/test_page_look.py` with the fix: 26 passed. With `tests/test_contract.py`: 27
  passed.
- The whole plain rounds suite, `pytest packages/rounds -n 2`, with the fix in the tree:
  13488 passed, 68 failed, 7 skipped, in 2869 s. All 68 failures are in `test_rule.py`
  (`unrecognized arguments: Q1`). They stand at the base, as the brief says, and are no
  part of this fix.
- The rounds browser tests in Chromium (`-m browser`, -n 2), in two parts:
  - acts, answers, home_feed, home_pins: 34 passed, 137 s.
  - home_questions, page, round, rounds: 210 passed, 2 failed, 734 s. The two are
    `test_browser_page.py::test_a_ruling_of_a_round_with_no_docket_opens_from_both_addresses`
    [12-hour] and [24-hour]. They stand at the base, as the brief says.
- `moxi-dev check --only names`: pass.
- `ruff check packages/rounds`: pass. `ruff format --check` reports the two touched files
  at the base too, so this repo doesn't hold to it.
- `moxi-dev check --only lint packages/rounds`: exit 0 (lint pass, sync pass, deptry
  clean).
- `moxi-dev check --static`: every part passes except tags, and tags fails only on this
  report (`CLOUD-REPORT.md: tag 'L1'`), which has to cite the finding by its id. Run with
  the fix in the tree and the notes version of this file at the root, so tags would fail
  on this version the same way. No code file is flagged.
- No test added or changed waits on time, a process or a socket, so no five-repeat run is
  owed.

## The cloud session

- **The notes copy:** at `/home/user/moxi-notes`, beside the checkout: 841M, 39987 files.
  It was cloned before the session started, so I can't tell how long that took.
  - Read: `notes/designs/render-judge/cloud-prompt-rj-b10-f1-fix.md`,
    `cloud-brief-rj-b10-f1-fix.md`, `verify-b10-rj-b10-vb1.md`, `lead-notes.md` (the
    `b10-l1` entry and its neighbours), `design.md` section 9.2, and `b10-build.md` (its
    suite and Hand-in sections).
  - Not there: no file of the notes I was sent to was missing. The helper scripts
    (`vm-suite.sh`, `vm-static.sh`, `mini2-turn.sh`), the gate file and the comms messages
    the brief cites live on the lead's computer. I went on from the brief's text.
- **What this session could not do:**
  - the moxi rounds commands (claim, next, check, merge-target, finish, switch): there is
    no round store here;
  - the test machines (mini-2, mac-1, mini-1, mac1-vm) and `moxi remote run`;
  - the commit skill's step with `moxi repo rules` and its Commit-Check trailer: I
    committed with a plain message ending in `[skip ci]`;
  - the skills the brief names: none are here. From CONTRIBUTING.md I kept a new public
    helper in the package that uses it, in sorted order in `__all__`, with no round tags
    in code or commit text.
- **Installs and workarounds:**
  - `native-tls` for uv, the `checker` user, uv and the CA bundle copied, safe.directory,
    and tini from apt: about 1 minute, in the background;
  - Chromium 1243 linked under the revision 1248 that Playwright asks for: under 1 minute.
- **Times (UTC):** first command 20:06:09, last push about 21:29. About 70 minutes of the
  roughly 83 minutes of wall time went on test and check runs: the suite 48 min, browser
  15 min, static check twice at 5 min each.
- **Tokens,** taken at 21:27:40 UTC from
  `/root/.claude/projects/-home-user/d35b89ff-f1ac-5bec-99ac-e326407ae732.jsonl`, counted
  once per message id:
  - input_tokens 118;
  - cache_read_input_tokens 5736587;
  - cache_creation_input_tokens 88929;
  - output_tokens 20697;
  - requests 63.

## Hand-in

state: done
left: none
owed:
- Windows run of the changed test file: uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_look.py (on mini-2)
- macOS run of the same: uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_look.py (on mac-1)
- rounds' browser tests in Firefox and WebKit: uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --browser firefox --browser webkit
- the scoped check at the tip: moxi rounds check moxi/render-judge B10 --wait

L1 is fixed in d418acaec, with tests that fail without the fix. The fix changes no page
file, so no render set or look is owed for it. The builder does not finish: the lead
queues the finish.

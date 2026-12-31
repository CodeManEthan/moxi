## Fix pass (buu-b4-f1)

Job buu-b4-f1-fix, the fix pass of stage B4 for the findings of verify-b4-buu-b4-vb1.md, made
in a cloud session on branch `claude/cloud-build-buu-b4-f1`, cut from the first builder's
report commit 50638eafd (the tree the brief calls a01dcc65f9). One fix commit:
`3a6490a67` rounds: the page finds an open build's saved range as show does. Only
packages/rounds changes.

**The merge:** none. The brief and the lead's note say no merge of main; none was made and
main was not fetched.

**L46 (minor), fixed.** The page now finds an open build's saved guess the way `moxi rounds
show` does: by the opening of its group made at its commission's time.
- `build_usage.record_at(records, label, opened_at)` is the one lookup: the record of the
  group `label` whose opening was made at `opened_at`, None with no time or none found.
  show's own `_record` now calls it over `group_records`. The page calls it over the
  `repo_records` it already reads, one read per repo as before.
- `page_usage.wanted_of(rounds, builds, columns)` takes each open build's commission time
  from its line's commission cell (`done_at`, which is the commission event's `at`, the same
  time `build_usage.spans` reads as `opened_at`). `Wanted.builds` is now
  `(round, stage, repo, opened_at)`. The gather passes the board's columns.
- `page_usage._opening`, the second rule (newest opening under the repo while it is open), is
  gone. The module doc says the new rule.
- Tests (in `tests/test_page_usage.py`):
  - new `test_a_stage_dropped_with_its_opening_left_open_reads_no_guess_on_the_page_as_in_show`:
    the finding's case on usage's real store. A commission saves a guess, its drop never
    closes it, the stage is commissioned again with no guess. show and the page both read
    "no guess was saved".
  - new case `a-dropped-opening-left-open` of `test_an_open_build_with_no_saved_guess_says_so`
    (the same with a fake usage).
  - new `test_each_open_build_on_the_board_reads_the_guess_of_its_own_commission`: through the
    page's route, each open build of the kit reads the guess of the opening made at its
    commission cell's time, not that of a newer open opening of its group.
  - changed: `test_what_is_wanted_is_the_board_lines_repos_and_its_open_builds` (the time
    from the commission cell, or none); the `only-a-dropped-opening` case now has the
    dropped opening older than the build's commission; the tests' `wanted` gives each build a
    commission time.
  - `tests/test_build_usage_close.py`'s fake openings now carry their group, as usage's
    `GroupOpening` does, since the shared lookup checks it.
- Red before: with the source at the base and these tests, 11 of test_page_usage.py's tests
  fail. Most fail on the new `Wanted` shape. So the finding's own case was also run at the
  base through its old interface, in a throwaway test removed after: show gave
  `usual usage B1: no guess was saved` and the page gave the dropped build's guess,
  `usual usage not known yet` with its title.

**L47 (minor), fixed (docs only, no test needed).** The CHANGELOG's entry now says show
reads a range whose ends read alike as one figure (`usually 0.3`), and the range of a repo
whose landed builds have none counted whole as `usual usage not known yet: builds made
outside the queue are not counted`, beside `usually under 0.1`. The README's paragraph on
show says the same three. The page's paragraph no longer says them twice ("the same words")
and says an open build's range is the one saved at its own commission, found as show finds
it.

**L48, L49 (notes):** nothing, as the note says.

**Decisions:** M10, M12 to M16 stand. M11 changes with L46: an open build reads the opening
made at its own commission. Two small consequences, both minor and foreclosing nothing:
- A build whose line's commission cell carries no time reads "no guess was saved". show
  always has a time from the log, so the two agree wherever a commission is on the board.
- As in show, the matching opening is read whether or not usage has closed it. The old
  page rule refused a closed opening. An open build's own opening is closed only by its end,
  so this changes nothing a person sees.

**Page files:** no page source changed, so the built web files were not rebuilt (the note's
"if a page file changes").

**Citations moved rows:** none.

**New tip:** `3a6490a67`, then this report's commit.

**Runs** (this cloud sandbox, Linux, 4 cores, -n 2, a fresh temp root each run):
- the touched set: test_page_usage, test_page, test_page_name, test_page_gather,
  test_kept_rows, test_build_usage*.py, test_guard, test_unfenced and test_contract: 313
  passed (53 s).
- the whole plain suite of rounds (`pytest packages/rounds`): 13,462 passed, 68 failed, 7
  skipped (32 m 7 s). All 68 are `test_rule.py`'s. They are red at the base too: at 50638eafd in a
  worktree of its own, test_rule.py gives 68 failed, 102 passed. This pass did not touch them.
- test_page_usage.py five times under -n 2 (its tests wait on threads): 28 passed each time (2.3 to 2.5 s).
- browser, Chromium, `-m browser`: test_browser_rounds.py, test_browser_round.py and test_browser_page.py: 229 passed (9 m 32 s); test_browser_acts.py, test_browser_answers.py and the three test_browser_home_*.py: 47 passed (2 m 14 s). They were run again because page_usage and the gather changed.
- `moxi-dev check --only names` on packages/rounds: pass. refs, pronouns, machine, times and
  starts on packages/rounds pass. ruff on the touched files: pass.
- `moxi-dev check --static`: at the fix commit, exit 1 only on the machine step, which flagged the first builder's CLOUD-REPORT.md. With this report in its place, machine passes and the tags step fails only on this report's finding ids (L46 to L49), which the brief asks the report to give. tags passed on the fix commit's own files. Every other step passes (refs, names, ruff, release, pronouns, times, reads, starts).
- `moxi-dev check --only lint`: on packages/rounds: sync pass, lint pass, exit 0.

## The cloud session

**The notes copy** was at /home/user/moxi-notes, beside the moxi checkout: 810M, 38,892 files
(git objects counted in). How long its clone took can't be told: it was in place before the
first command. Read whole: notes/designs/build-usual-usage/cloud-prompt-buu-b4-f1-fix.md,
cloud-brief-buu-b4-f1-fix.md, verify-b4-buu-b4-vb1.md and b4-build.md. Every file the brief
named was there. The brief names no file beyond those. The lead's comms messages and the
logs it cites live on the lead's computer, not in the copy; the work went on from the brief's
text and did not need them.

**What this session could not do that a builder on the lead's computer does:**
- the rounds commands (claim, next, check, merge-target, finish, switch): no round store here.
  No switch was added, so none is owed;
- the test machines (mini-1, mini-2, mac-1, mac1-vm) and `moxi remote run`: no Windows or
  macOS run, and no vm-suite.sh or vm-static.sh. The suite and the static check ran here;
- the commit step: no `moxi repo rules`, so no Commit-Check line. The commit carries
  `[skip ci]` as its last line instead;
- skills: no commit or module-shaping skill, so CONTRIBUTING.md's ways were followed instead.
  Without module-shaping: no new public surface. One function was added to build_usage's
  `__all__` in sorted order, `record_at`, which is the lookup show already used, made
  callable for the page. One argument was added to `page_usage.wanted_of`, the package's own;
- Firefox and WebKit runs, the render set, and a look at the pictures a render test writes.

**Installed or worked around:**
- uv trusting the system certificates (`/etc/uv/uv.toml`, `native-tls`), a `checker` user,
  uv and the CA bundle copied for it, and tini from apt: about 1 minute;
- Playwright wants Chromium revision 1248 under the checker's cache. The preinstalled 1243,
  its headless shell and ffmpeg 1011 were linked under the wanted names: under a minute;
- the static check's machine step flagged the first builder's CLOUD-REPORT.md for naming
  the test user's home folder by its full path. This report replaces it and gives such
  places from the home folder instead;
- `test_rule.py`'s 68 failures, checked again at the base in a worktree of its own that was
  removed after: about 1 minute.

**Times (UTC, 2026-12-31):** first command 06:16:36. The fix was pushed 06:27. The last push
was about 07:25, the push of this report. Test and check runs took about 60 minutes of the
wall time, mostly the whole plain suite (32 minutes) and the browser parts, run detached
while the report was written.

**Token count:** taken 07:23 UTC from this session's transcript, the newest .jsonl under /root/.claude/projects, each assistant message counted once by its id. input_tokens 135, cache_read_input_tokens 8,182,056, cache_creation_input_tokens 125,224, output_tokens 39,043, over 72 requests. The run logs kept under the checker user's home (~/suite.log, ~/browser.log) are lost with the container.

## Hand-in

state: done
left: none
owed: a Windows run of the changed and touched tests: moxi remote run mini-2 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_usage.py packages/rounds/tests/test_build_usage_show.py packages/rounds/tests/test_build_usage_close.py packages/rounds/tests/test_build_usage.py packages/rounds/tests/test_page.py packages/rounds/tests/test_page_gather.py packages/rounds/tests/test_kept_rows.py
owed: a macOS run of the same: moxi remote run mac-1 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_usage.py packages/rounds/tests/test_build_usage_show.py packages/rounds/tests/test_build_usage_close.py packages/rounds/tests/test_build_usage.py packages/rounds/tests/test_page.py packages/rounds/tests/test_page_gather.py packages/rounds/tests/test_kept_rows.py
owed: the browser tests in Firefox and in WebKit: uv run --locked python -m pytest -n 2 -m browser --ui-browser firefox packages/rounds/tests/test_browser_rounds.py packages/rounds/tests/test_browser_round.py packages/rounds/tests/test_browser_page.py (and again with --ui-browser webkit)
owed: the render set and a look at its pictures: moxi rounds render moxi/build-usual-usage B4
owed: the scoped check at the tip: moxi rounds check moxi/build-usual-usage B4 --wait

Both open findings are fixed in one commit on claude/cloud-build-buu-b4-f1, `3a6490a67`, and
this report is the last commit. Nothing is left uncommitted. L48 and L49 needed nothing. No
merge of main was made. No new setting, switch or deploy step. The 68 failures of
`test_rule.py` are red at the base too, and are not this pass's.

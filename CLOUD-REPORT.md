# Build report: moxi/render-judge, stage B10 (the page look), cloud session

Branch `claude/cloud-build-rj-b10`, base f621d796121235551e8f5f9aa79fc283b11cc64b. No slice
was on the branch before this session. All three slices are built, each committed and pushed
with its tests green, plus one follow-up commit of S2's area found while writing this report.
Every run below was made in this cloud sandbox (Linux, 4 cores, Python 3.12, as the user
`checker`, under tini and timeout), never at -n above 2, one run at a time.

## S1: the look's data — commit 121efbe80

What it built:

- `page_look.py` (new): `page_look.owed(state, build, git, head=...)`, the one reading of
  whether the build's reviewer owes a look at `head`, kept in an `Owed` (`owed`, `why`,
  `since`, `head`, `commits`, `paths`, `pages`, `stage`, `repo`). `pictures_here(render)` is
  the one place B10 answers "can pictures be had here now?": the recorded `command_set`, as
  `render_step.out_of_scope` decides whom the judge reads, so the two never disagree; B11
  moves it to the question. `out_of_scope` gives why a build owes none (no render settings,
  `enabled = false` at commission, no `config_keys` recorded, the flow lacks `render` or
  `verify-build`, either skipped for the stage, or a judge reads its pictures).
  `last_look` is the newest build report of the build that lists a `[[look]]`; else the
  base. The commits since `S` are read on the first-parent line; `S` moves to the last
  render verdict (`render_step.last_verdict`) when that is later on the line; a last look
  off the line owes a look. A stage with `render_pages` owes by every commit. `missing`
  gives the page names a report's looks leave without one (`("",)` for no look at all on a
  stage with none named); `said` is the reviewer's sentence (what changed, what to open,
  what to write), the design's wording with the list of names still needing one.
- `report_block.py`: `Look` entry and the `[[look]]` table (`page`, `saw`, one line each)
  for build reports only; `ReportBlock.looks`; docstring and example block.
- `events.py`: `verdict.recorded` gains `looks`; `build.commissioned`'s comment names
  `config_keys`. `state.py`: `Verdict.looks`. `verdicts.lists` writes `looks`.
- `commissioning.py`: `_recorded_render` records `config_keys`, the sorted names of the keys
  the project's own render table sets (`[]` with no table).
- `render_step.py`: the rule's read of one commit is now `render_step.own_change(git,
  commit, target=...)`, so the look reads commits exactly as the render rule does (decision
  M1).

Tests: `test_page_look.py` (new, 17 cases at this commit: a page file changed with no
command owes a look; no page file owes none; a command at commission leaves the pages to the
judge; a build commissioned before `config_keys` owes none; `enabled = false` owes none; a
skipped `verify-build` owes none; a look answers until a later page change; a fold-first
report's look is the last look; a look off the line owes another; a later render verdict
counts for the paths; one before the last look does not; a stage that names pages owes by
every commit and each name; no look leaves one missing; looks read and recorded; an empty
`saw` refused; a step report takes no look; looks fold into the verdict). `test_commission.py`:
`config_keys` in the two recorded-render cases, and a new case with a command and `paths`.
`test_report_block.py`: its `FILL` map gains the two `[[look]]` keys (decision M3).

Runs: test_commission, test_report_block, test_events, test_state, test_verdict,
test_render_rule, test_page_look: 691 passed, 1 failed (test_report_block's FILL, then
fixed: 129 passed). test_render_step, test_render_heads, test_render_owed, test_next,
test_track_flow: 263 passed. ruff, `moxi-dev check --only names|refs|times|machine|pronouns`
on rounds and `--only lint packages/rounds`: pass.

The next slice must know: `Seen.look` did not exist yet; verdicts already record looks.

## S2: what refuses — commit 9b83218b6 (and 4283ac263)

What it built:

- `verdicts.py`: `_look_unmet` refuses a `publishable` build report whose looks leave a look
  owed at its `head` unanswered; the reason is `page_look.said` (with the names still
  missing on a stage that names pages), the fix `add the [[look]] rows to the report and
  record it again: moxi rounds verdict ROUND <your report>`. A `fold-first` report is taken.
  The module docstring has a paragraph for it.
- `checking.py`: `seen_of` fills `Seen.look` from `page_look.owed` at the head it reads.
- `steps.py`: `Seen.look`; the `verify-build` row is not done while `Seen.look.owed`, its
  `owes` carrying the look's sentence beside the reason the verification does not count.
  Gate 1 of `finish` reads the row, so no new gate.
- 4283ac263: `last_look` counts a report on a stage that names pages only where it lists a
  look under each name; before it, a fold-first report with a look at some names let a
  later report at the same head pass with none.

Tests: in `test_page_look.py`: verdict refuses a publishable report of a page change until
it lists a look (the reason, the fix, the row, gate 1 before and after); finish refuses
again after a later commit changes the page (row ready with the look in `owes`, gate 1, the
verdict refused again); a fold-first report is taken without a look; a lead's
`--no-behaviour-change` mark of a fix that changes no page keeps the look; one whose fix
changes a page still owes one (row and gate 1); verdict lists each named page with no look;
a report that misses a named page is no last look. `test_track_flow.py`: a track build that
changes a page owes no page look. `test_render_owed.py`: its build reports gain a look (one
under each stage page where the stage names pages). `test_finish_gates.py`: the build with
no render command that meets the render gate now lists a look (decision M3).

Runs: the eleven files that commission builds touching render paths (test_page_look,
test_finish_gates, test_hand_in, test_next, test_render_owed, test_render_rule,
test_track_flow, test_events, test_commission): 19 failed at first, all reports with no
look; then 73 and 41 passed on the reruns. After 4283ac263: test_page_look, test_verdict,
test_next, test_render_owed: 259 passed. ruff and the five `--only` checks and lint: pass.

The next slice must know: the row's `owes` holds the sentence; next must not print it twice.

## S3: what is said — commit 675cd9932

What it built:

- `next_step.py`: `_page_look` gives the `verify-build` group a `look` while a look is owed
  at the tip, printed as `look:  <sentence>` before `then:`, and takes that sentence out of
  `owes`. The check's brief prints `next_step.stage_lines`, so it carries the same line.
  `_unjudged` and `RENDER_UNJUDGED` are gone, with the warnings paragraph that named them.
- `render_step.py`: the question's clause is `so no pictures were taken of the pages of`,
  its `off` option `so nobody looks at its builds' pages, in pictures or in a browser`; the
  owed item's docstring says the reviewer looks.
- README: the render paragraph no longer quotes the warning; a new paragraph, The page
  look, under Verifying a build, with the `[[look]]` example; the question's `off` option;
  the `render.command` row of the config table. CHANGELOG: one entry.
- Searched the package and README for other sentences that say nobody looks at such a
  build's pages or that it warns: the only others are `settings.render_notes`
  (`its UI builds are not judged`), still true and kept until B12 as the note says.

Tests: `test_next.py`: the three warning cases became look cases (asked for a look after a
page change, with no warning naming render.command and the sentence not repeated in
`owes`; the check's brief carries the `look:` line; no look for a build that changes no
page file; none for one commissioned with a command). `test_track_flow.py`: the warning case
is gone (its look case is in S2). `test_render_owed.py`: the question's text and `off`.

Runs: test_next, test_track_flow, test_render_owed, test_page_look, test_briefing,
test_brief, test_setting_keys, test_project_settings, test_keep_sorted, test_finish_gates:
576 passed. ruff, the five `--only` checks, lint: pass.

## The whole suite of rounds (the one touched package)

In three parts by file, -n 2, at 675cd9932 with the page_look change of 4283ac263 in the
tree for parts 2 and 3:

- part 1: 4365 passed, 1 skipped, 567 s.
- part 2: 3966 passed, 68 failed, 551 s. All 68 are in `test_rule.py` (`moxi rounds:
  error: unrecognized arguments: Q1`); red at the base as well: at f621d79612, test_rule.py
  alone: 68 failed, 102 passed. Not this build's.
- part 3: 5155 passed, 6 skipped, 700 s.

The browser tests of rounds in Chromium (`-m browser`), in two parts by file, -n 2, at
4283ac263: test_browser_acts, _answers, _home_feed, _home_pins: 34 passed, 115 s;
test_browser_home_questions, _page, _round, _rounds: 210 passed, 2 failed, 584 s. The two
are `test_browser_page.py::test_a_ruling_of_a_round_with_no_docket_opens_from_both_addresses`
[12-hour] and [24-hour] (`Locator expected to contain text 'Ruled Jan 2 5:30 AM.'`), red at
the base as well when run alone there; not this build's.

`moxi-dev check --static` at 26c8f0f8e: exit 0 (tags, refs, names, ruff, release,
pronouns, machine, times, reads, starts pass). Its first run, at 4283ac263, failed the tag
check on a finding id written whole in test_page_look.py, fixed in 26c8f0f8e (test_page_look
24 passed), and the machine check on this report's sandbox paths, reworded.
`moxi-dev check --only lint packages/rounds` (import rules, deptry): pass.

No test added or changed here waits on time, a process or a socket, so no five-repeat run
is owed.

## Decisions the design left open

- M1 (minor, forecloses nothing): the render rule's read of one commit moved out of
  `render_step.owed` into `render_step.own_change`, which both rules call, so the look reads
  a merge of the target exactly as the render rule does. That is a change of
  `render_step.py` beyond the design's "one clause and its off option"; `is_base_set`,
  which the base-half build changes, is untouched.
- M2 (minor, forecloses nothing): the looks are recorded in S1, the data slice: the
  verdict's event gains `looks` and `state.Verdict.looks`, so `page_look.owed` can find the
  last look. `events.py` and `state.py` hold the looks; `config_keys` is read, as the other
  recorded render keys are, from the `build.commissioned` event by `render_step.recorded`,
  and only documented in `events.py`.
- M3 (minor, forecloses nothing): two test files beyond the design's five changed:
  `test_report_block.py` (its map of filled values pins every key of the empty block) and
  `test_finish_gates.py` (its no-command `.html` build's publishable report now needs a
  look). The design's count of 17 files reads 19 by name here, `page_look.py` and its test
  included.
- M4 (minor, forecloses nothing): `next` says the look on a `look:` line of the
  verification's group, shown while the round is at that step and in the check's brief;
  the row's `owes` keeps the sentence for `finish`'s gate 1 text, and `next` leaves it out of
  `owes` so it is said once.
- M5 (minor, forecloses nothing): the refusal and the `look:` line end with "where a changed
  file draws no page, page is the file, and saw says so" (9.2's rule for such files), or on a
  stage that names pages with the names still needing a look.
- M6 (minor, forecloses nothing): a report on a stage that names pages counts as the last
  look only where it lists a look under each name (4283ac263), so a fold-first report with
  part of the names can't stand in for the rest.

No question for the operator. No switch: nothing added is off by default, and nothing needs
a step after landing. No deploy step.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the checkout; 839M, 39942 files; its clone
  was made before the session, so its time can't be told. Read: notes/designs/render-judge/
  cloud-prompt-b10.md, brief-b10-build-1.md, base-b10-1.md, note-b10.md, fold-v14.md,
  lead-notes.md (v14-rules, v14-decided, v14-risk), design.md (sections 1, 7's B10 to B12
  entries, 9 whole, the block's B10 to B12 stages, E4 to E7, R1, R13, R37 to R43, trace rows
  C8 to C12). Every file the brief, the note and the design sent me to was there; the
  module-shaping and commit skills are not in the copy, and CONTRIBUTING.md was read in
  their place (below).
- Not done here that a builder on the lead's computer does: the rounds commands (claim,
  next, check, merge-target, finish, switch) — no round store here; no mini-2, mac-1 or
  `moxi remote run`; the commit step's `moxi repo rules` and its Commit-Check trailer — commits
  carry no trailers, the last line `[skip ci]`; the module-shaping and commit skills — the
  new public surface (`page_look`'s `__all__`, `render_step.own_change`, `report_block.Look`
  and `LOOK`) follows CONTRIBUTING.md's naming rules and the sorted-list rule; Firefox and
  WebKit runs; a render set and a look at a render test's picture; `moxi rounds check`.
- Installed or worked around: uv's native-tls in /etc/uv/uv.toml, the `checker` user, uv,
  the CA bundle, tini (apt): about 2 minutes; the first `uv run` built the environment
  (under a minute). Playwright asks for chromium 1248, the sandbox has 1243: linked
  /opt/pw-browsers/chromium-1243 and chromium_headless_shell-1243 under the names 1248 in
  ~/.cache/ms-playwright of the test user (a minute). A foreground command here ends after 2
  minutes, not 10: long runs went to the background with their logs in the test user's home.
  A first whole-suite run in one piece was stopped after 7% (about 5 minutes) by its own
  timeout process's id, as it would have taken over an hour, together with three leftover
  processes of a push test it orphaned, each by its exact id; it was rerun in three parts.
- The first slice's commit message lacks the blank line after its subject, so git reads
  the first paragraph as the subject; it was pushed before I saw it, and pushed commits are
  not amended.
- Times (UTC): first command 18:18:24; last push about 19:53 (this report). Test and check runs took about
  70 of the 95 minutes of wall time (the whole suite 31, browsers 12, the stopped run 5).
- Tokens, from this session's transcript (/root/.claude/projects/, the newest .jsonl),
  summed once per message id at 19:50:41 UTC: input_tokens 348, cache_read_input_tokens
  38389310, cache_creation_input_tokens 260264, output_tokens 83154, 184 requests.

## Hand-in

state: done
owed: Windows run of the touched package's suite: uv run --locked python -m pytest -n 2 packages/rounds/tests (on mini-2, in capped parts)
owed: macOS run of the same: uv run --locked python -m pytest -n 2 packages/rounds/tests (on mac-1, in capped parts)
owed: rounds' browser suite in Firefox and WebKit: uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --browser firefox --browser webkit
owed: the scoped check at the tip: moxi rounds check moxi/render-judge B10 --wait
owed: a render set and a look at its pictures, where the render row reads owed at the tip (it changes no page file, so it should read done): moxi rounds render moxi/render-judge B10

All three slices of B10 are in: S1 121efbe80, S2 9b83218b6 with 4283ac263, S3 675cd9932,
and 26c8f0f8e (the tests' finding id through a constant). The
build changes no page file (`web/`, `page.py`, `pagehandlers.py`), so no render test is owed.
The 68 red tests of `test_rule.py` are red at the base too. The builder does not finish; the
lead queues the finish.

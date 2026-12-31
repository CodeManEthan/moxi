# B4 build: the usual usage on the Rounds page

Stage B4 of the usual-usage design, built in a cloud session on branch
`claude/cloud-build-buu-b4` from base 83b5ef1717ede7e49f2a401d3d3b7d0e6e2d0844. Three slices, in
the brief's order, each committed and pushed with its tests green. The rounds package alone
changed. No round store, rounds commands, test machines or skills were reachable here (see The
cloud session).

## S1: the page's data

Commit `ea478267a` rounds: the page's board carries each repo's usual usage and each open build's
saved range.

What it built:
- `page_usage.py` (new): what the page asks of usage and how. `Wanted` holds the repos of the
  board's stage lines and the open builds `(round, stage, repo)`; `gathered` asks usage and makes
  words for each repo (today's range, `build_usage.range_words` and `build_usage.rests_on`) and for
  each open build (the range saved as its guess, `build_usage.usual_words`, or `no guess was saved`).
  The saved guess of an open build is the newest opening of its group on record under its repo,
  while that is still open. `Asker` keeps the last answer, answers each gather at once from it, and
  asks usage again in a thread of its own ("rounds page usage") when the answer is over
  `REFRESH_S` (60 s) old or was made for less than is wanted, one ask at a time; a newer answer
  that differs marks itself `moved` and calls back, and the board is gathered again.
- `pagehandlers.py`: the Board keeps one `usage_asker`; the gather adds `usual_usage` and
  `build_usage` from `usage_asker.take(...)` (never waits); a newer answer drops the token so the
  next ask gathers (`_usage_moved`, and `_gathered` keeps the token None when the asker is `moved`).
  `_empty` gives both keys empty. Module doc says it.
- `page.py`: `USAGE` (`{text, title}`) and the two BOARD keys, declared; the route doc names them
  as people only, in this route alone.
- `build_usage.py`: the words are made once, here, and shared with `moxi rounds show`:
  `range_words` (split out of `usual_words`), `rests_on` (the longer form: "Usual usage from 40 of
  the last 93 landed builds; 53 left out, as not every run of theirs was counted: builds made
  outside the queue are not counted, nor are runs with no token count. Cloud checks not counted:
  rounds sends them where no run record is kept."), `NOT_STEADY`, `NO_RATE`, `OUTSIDE`. Both ends
  under 0.1 read "usually under 0.1 of ..." (also in `moxi rounds show`), equal ends read one
  figure. A range not known whose landed builds have none complete reads "usual usage not known
  yet: builds made outside the queue are not counted".
- `tests/conftest.py`: an autouse fixture (taking `fenced`) joins any "rounds page usage" thread at
  the test's end, so no ask reads a store after the fence is gone.

What one gather costs (asked in the note): an ask is 1 call for the accounts' weekly rates
(`week_rates`) and 2 per repo on the board (`usual_ranges`, `repo_records`), each one read of
usage's sqlite store; with 200 open builds in 15 repos that is 31 calls, however many builds (a
test pins 200 builds in 5 repos at 1 + 5 + 3 calls). It runs at most once a minute and never in
the gather: between asks the last answer is kept in the asker, cut to what each gather wants. No
lock of rounds is held while usage is asked (the gather lock is not held by the asker's thread; a
test holds usage hung and finds the board whole and its lock free).

People only: the two keys are only in the board, the page's own route. `feed_of` (the feed) and
the name route carry neither (tested); nothing in `listing`, `show --json`, the read API or the
connector reads the board. The words never hold usage's size (tested).

Tests (new file `tests/test_page_usage.py`, 25 tests): the words of a repo and of an open build
(today's vs saved, under 0.1 both ends, not known, outside the queue, rate not steady, no guess:
no opening / opening with no guess / only a closed opening), call counts for 200 builds, a failing
repo left out, the asker (at once, kept, refreshed, more wanted, hanging usage, missing, failing,
rates failing, the fence's refusal), the board's shape through loopback's strict app, the feed
and name route carrying none, a hung usage leaving the board whole and unlocked.

Runs (this sandbox, Linux, 4 cores, -n 2): the S1 set (test_page_usage, test_build_usage,
test_build_usage_show, test_guard, test_unfenced, test_page, test_page_name): 179 passed; then
test_page_usage 24 passed. ruff, and moxi-dev check --only names, refs, pronouns, machine,
times, starts on packages/rounds: all pass.

What the next slice needed: the board keys and their words; the page draws only what the server
words.

## S2: the words on a stage not yet commissioned

Commit `b677f9bf2` rounds: a stage not yet commissioned shows its repo's usual time and usage.

Where it is drawn: such a stage has a line on the board (a folded `not-started` or `more` line,
with its stage's `repo` from `stage_facts`) and a box on the round's path. The words go where the
usual time's words already go: under the line in the round block (`lines.ts`) and in the list
under the path (`path.ts`, `.path-usual`), after the builds with their builder.

What it built:
- `model.ts`: `timeWords` (the usual time's words, split out of `usualWords`, one copy),
  `plannedWords` ("B4 not commissioned yet, usually built in 20m to 2h 45m · <usage words>"; for
  a commission cell in any state but done, skipped or a child round's; null with a build, no
  stage or no repo), `usageOf` (a repo's words in any letter case), `joined` (time, then " · "
  and usage; titles joined).
- `feed.ts`: `UsageWords`, the two optional Board keys, read defensively (kept only where both
  words are text; left out by an older server, so an older board parses as before).
- `lines.ts`, `round.ts`, `path.ts`: draw them. The built page files, made by `npm run build`.
- `build_usage.rests_on`: a repo with no landed build on record says "none is on record yet".

Tests: node (`web/test`): model.test.mjs (+4: planned words with time and usage, time alone
without usage, not known, guess; none for done / skipped / child / build / no repo / no stage /
no commission column; usageOf) and feed.test.mjs (+1: parse keeps only words, older board none):
258 pass. Browser (Chromium): test_browser_rounds.py
`test_a_stage_not_yet_commissioned_shows_its_usual_time_and_usage` (light and dark, 1440 and 390
wide, and 390 at twice the size; words in full, title, nothing out of its row; at twice the size
only the words are held to fit, the page's other parts scroll 51 px sideways there as before),
`test_a_repo_with_too_few_builds_reads_both_as_not_known_yet` (the shell's real server, usage
installed with an empty store, end to end), render case
`test_the_usual_usage_of_a_stage_not_yet_commissioned_cuts_off_no_text`; the existing
`test_an_open_round_shows_its_bar_and_each_builds_time_on_a_click` and
`test_builders_words_follow_the_path_and_fit_at_desk_and_phone` count the new planned line.
The usage words in the browser tests come from the page server's own answer with `usual_usage`
laid over it by a route handler (no usage store is seeded; see decisions).

Runs: test_browser_rounds.py, test_browser_round.py, test_browser_page.py whole, -m browser,
-n 2: 212 passed, 2 failed (the planned line, fixed in the test; then 2 passed); the S2 browser
set 23 passed; test_page_usage 25 passed; node 258 pass; tsc clean; `npm run check` (types and
built files match); `moxi-dev stamp` pass; ruff and the names, refs, pronouns, machine, times
steps pass.

What the next slice needed: `usualWords` takes the saved words as a fifth argument; the board's
`build_usage` key is `<round>:<stage>`.

## S3: the words on a commissioned build

Commit `8461758bc` rounds: an open build shows the range of usage saved for it.

What it built:
- `model.ts`: `usualWords(line, usual, columns, lengths, saved)`: after the time words of an open
  build come the words of the range saved for it, as the server words them ("no guess was saved",
  "usual usage not known yet", "<account>: rate not steady yet" among them). A build not yet
  started now shows its repo's usual building time too ("B2 commissioned 3h ago, no start
  recorded, usually built in 10m to 2h 30m"), as the design's R1 asks. `savedUsage(board, round,
  stage)`.
- `lines.ts` / `round.ts`: the round block passes `build_usage`; `path.ts` lists a build handed
  over too when a range was saved for it.
- README ("What the page says", "A build's usage": "On the Rounds page"), CHANGELOG, and the
  usage extra's line in `module.py`. The built page files.

Tests: node model.test.mjs (+2: a commissioned build started, not started, handed over, with
each of the server's words; savedUsage by round and stage): 260 pass. Browser:
`test_a_commissioned_build_shows_the_range_saved_for_it_started_or_not` (light, dark; 1440, 390,
390 at twice the size), render case `test_the_range_saved_for_a_commissioned_build_cuts_off_no_text`,
test_browser_round.py `test_the_block_shows_the_range_saved_for_each_open_build`; updated
`test_the_block_shows_each_open_build_s_words_under_its_line` and
`test_builders_words_follow_the_path_and_fit_at_desk_and_phone` (the shell's real server gives
"no guess was saved" for builds commissioned with no guess).

Runs: this sandbox, Linux, 4 cores, -n 2. Node: 260 pass; tsc clean; `npm run check` (types and
built files match). Browser, Chromium, the whole rounds browser suite in two parts:
test_browser_rounds.py, test_browser_round.py and test_browser_page.py 229 passed (9 m 24 s);
test_browser_acts.py, test_browser_answers.py and the three test_browser_home_*.py 47 passed
(2 m 15 s). The whole plain suite (`pytest packages/rounds`), first run: 13,439 passed, 88 failed,
7 skipped (28 m 20 s). 68 of the failures are `test_rule.py`'s, red at the base as well (see The
cloud session). The other 20 (17 in test_kept_rows.py, 3 in test_page_gather.py) were S1's: those
tests compare a kept board with a new board's, and the new board's first gather has no usage
answer yet. Fixed in this commit: in tests the asker finds no usage unless a test gives it one
(conftest's `page_usage_asked`); then test_kept_rows, test_page_gather, test_page_usage,
test_page, test_guard and test_page_name: 181 passed. The second whole run, at this commit:
13,459 passed, 68 failed, 7 skipped (27 m 46 s), the 68 being test_rule.py's, red at the base. test_page_usage.py five times under -n 2 (its tests wait on threads): 25 passed each
time; once in 23 such runs the run took 118 s where every other took about 2 s, with no test
failing, and `--durations` over 18 more runs found no slow test, so the cause is not found.
`moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine, times,
reads, starts pass). `moxi-dev check --only lint`: rounds sync and lint pass.

## Decisions the design left open

1. **The words are made on the server, in `build_usage`, and the page draws them as given.**
   The note asks for no second copy of a sentence; the time's words stay in TypeScript, so the
   page joins "time · usage". The board carries `{text, title}` per repo and per open build, never
   a number. Weight: minor. Forecloses nothing: B6 adds its own words beside these.
2. **Which saved guess an open build reads**: the newest opening of its group under its repo,
   while it is open. rounds' board has no commission time to match the opening exactly without
   changing the board's line data; a build whose commission saved no guess while an earlier
   dropped opening of its stage failed to close would read that dropped build's guess. Weight:
   minor (both writes would have to fail). Forecloses nothing.
3. **"builds made outside the queue are not counted"** is said where a repo's range is not known
   and none of its landed builds on record is complete. Weight: minor.
4. **Freshness**: the usage answer is kept up to 60 s (`REFRESH_S`); a newer one gathers the
   board again. Weight: minor.
5. **A handed-over build** keeps its words on the board's lines and, on the path, is listed
   when a range was saved for it (the design says "a commissioned build, started or not").
   Weight: minor.
6. **Browser and render data**: the browser tests lay the usage words over the real server's
   answer with a route handler, since seeding usage's store with 20 complete builds and a steady
   weekly rate in a shell is a usage fixture that does not exist; the server path itself is
   covered end to end by the "not known yet" and "no guess was saved" words the shell's real
   server gives. A render run with `--ui-shots` opens contexts of its own, so its shots show the
   server's words ("not known yet", "no guess was saved") rather than the laid-over figures.
   Weight: minor; a lead may want a usage seeding kit for the render set.
7. **Files**: the stage changes more than 15 files, the built page files (8) counted in, as the
   design's section 9 foresaw.

No new setting. No switch. No deploy step.

## The cloud session

**The notes copy** was at /home/user/moxi-notes, beside the moxi checkout: 806M, 38,508 files (git
objects left out of the count). How long its clone took can't be told from here: it was in place
before the first command. Read: notes/designs/build-usual-usage/cloud-prompt-b4.md,
brief-b4-build-1.md, base-b4-1.md (which holds design.md's text whole, sections 1 to 10 and the
data block), note-b4.md, slices-b4.txt, and lead-notes.md and round-note.md by search for B4. Every
file the brief, the note and the design named was there; design.md itself was not opened apart,
its text being the base brief's. facts-verified.md, verify-v1.md and recheck-v3.md (cited by the
design) were not needed and not read. No file named was missing.

**What this session could not do that a builder on the lead's computer does:**
- the rounds commands (claim, next, check, merge-target, finish, switch): no round store here; no
  switch was added, so none is owed;
- the test machines: no Windows (mini-2) or macOS (mac-1) run, no `moxi remote run`;
- the commit step: no `moxi repo rules`, so no Commit-Check line; commits carry `[skip ci]` as
  their last line instead;
- skills: no commit or module-shaping skill; CONTRIBUTING.md was read instead. Without
  module-shaping: the one new public surface is two keys of the page's board route, declared in
  `page.BOARD` beside the others, and a module of the package's own (`page_usage`), no API, CLI
  or setting; nothing moved;
- Firefox and WebKit runs, the render set with shots, and a look at the pictures a render test
  writes.

**Installed or worked around:**
- uv trusting the system certificates (`/etc/uv/uv.toml`), a `checker` user, uv and the CA
  bundle copied for it, tini from apt: about 2 minutes;
- `npm ci` at the repo's root for the web build, tsc and the node tests: under a minute;
- Playwright wanted Chromium revision 1248 under the checker's cache; the preinstalled 1243
  (and its headless shell and ffmpeg) were linked under that name: about a minute;
- the first baseline run of rounds' tests ran while S1 was being written, so it read part of
  the new tree (2 of its 70 failures were S1's, fixed before S1's commit); the 68 failures of
  `test_rule.py` were checked again at the base in a worktree of its own (/home/checker/base-wt):
  red there too, 68 failed and 102 passed, so they are not this build's: about 3 minutes.

**Times (UTC, 2026-12-31):** first command 03:15:36; last push about 05:40, the push of this report. Test and check runs
took about 125 minutes of the wall time (three whole runs of rounds' suite of about 28
minutes each, the browser parts, the targeted runs and the static steps), much of it while code
was written beside them.

**Token count** (this session's transcript, the newest .jsonl under /root/.claude/projects, each
assistant message counted once by its id), taken 2026-12-31 05:38 UTC: input_tokens 391, cache_read_input_tokens 51,790,105, cache_creation_input_tokens 322,991, output_tokens 112,703, over 206 requests. A local log of this session (the baseline and run logs under /home/checker) is not kept past the container.


## Hand-in

state: done
left: none
owed: a Windows run of the changed and touched tests, from the build's worktree: moxi remote run mini-2 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_usage.py packages/rounds/tests/test_page.py packages/rounds/tests/test_page_name.py packages/rounds/tests/test_page_gather.py packages/rounds/tests/test_kept_rows.py packages/rounds/tests/test_build_usage_show.py packages/rounds/tests/test_guard.py packages/rounds/tests/test_unfenced.py
owed: a macOS run of the same: moxi remote run mac-1 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_usage.py packages/rounds/tests/test_page.py packages/rounds/tests/test_page_name.py packages/rounds/tests/test_page_gather.py packages/rounds/tests/test_kept_rows.py packages/rounds/tests/test_build_usage_show.py packages/rounds/tests/test_guard.py packages/rounds/tests/test_unfenced.py
owed: the browser tests in Firefox and in WebKit: uv run --locked python -m pytest -n 2 -m browser --ui-browser firefox packages/rounds/tests/test_browser_rounds.py packages/rounds/tests/test_browser_round.py packages/rounds/tests/test_browser_page.py (and again with --ui-browser webkit)
owed: the render set and a look at its pictures: moxi rounds render moxi/build-usual-usage B4 (render cases test_the_usual_usage_of_a_stage_not_yet_commissioned_cuts_off_no_text and test_the_range_saved_for_a_commissioned_build_cuts_off_no_text in test_browser_rounds.py; their shots show the server's own words, see decision 6)
owed: the scoped check at the tip: moxi rounds check moxi/build-usual-usage B4 --wait

All three slices are built, committed and pushed on claude/cloud-build-buu-b4: S1 `ea478267a`,
S2 `b677f9bf2`, S3 `8461758bc`, this report the last commit. Nothing of the stage is left
uncommitted. The build's brief has the builder finish; it is handed in all the same, and the lead
queues the finish. The changed test files: test_page_usage.py (new), conftest.py,
test_browser_rounds.py, test_browser_round.py, test_browser_page.py, and web/test's
model.test.mjs and feed.test.mjs. 68 failures of test_rule.py are red at the base too and are
not this build's.

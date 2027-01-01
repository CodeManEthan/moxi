# B6 build: a landed build's usage on the Rounds page

Stage B6 of the usual-usage design, built in a cloud session on branch
`claude/cloud-build-buu-b6` from base cb0340c765781b159cb203a2b050484eb4f98d5f. Two slices, in
the brief's order, each committed and pushed with its tests green. Only the rounds package
changed. No round store, rounds commands, test machines or skills were reachable here (see The
cloud session).

## S1: the landed build's words, on the page's route alone

Commit `da6679a8a` rounds: the page's board says how each landed build held against its range.
(Its message has no blank line after the subject, so git reads the whole first paragraph as
the subject. It was pushed before this was seen, and a pushed commit is not amended.)

What it built:
- `build_usage.landed_words(record, rates, *, usage)`: the words of a landed build and their
  longer form, made here beside `range_words`, one copy. It takes usage's `held(record).state`
  and judges nothing again. Figures come from usage's `week_figures` (result and saved range
  in points of each account's week at today's typical rate), one part per account, never
  added. The words:
  - complete with a guess: `inside its usual range: about 0.3 of the 100 points of Acct A's
    week, if it had all run there (usual: 0.1 to 0.5)`, and the same with `above` or `below`;
  - an account whose rate is not steady: `Acct A: rate not steady yet` in place of its
    figures. With none steady the line keeps `inside`, `above` or `below` and has no figures;
  - incomplete: `above its usual range: at least 0.6 ...` when what was counted is already
    over the high end, else `not known: at least 0.3 ...`. The title says `A lower bound: 2 of
    its 5 runs were not counted, so its figure is at least what is shown.` The runs not
    counted are the result's `uncounted_runs` plus the opening's `missing_runs`;
  - no saved guess: `about 0.3 of ...; no guess was saved`. A guess saved with no range:
    `...; no usual range was known yet` (`NO_RANGE_YET`), with a title saying how many builds
    it needed and had;
  - `; cloud checks not counted` at the end where the result's `cloud_checks` is above 0, and
    nothing about it otherwise. The title says how many checks were sent;
  - no words at all with no result on record, for a dropped opening, or for a build usage
    doesn't know.
- `page_usage`: `Wanted.landed` holds `(round, stage, repo, opened_at, line)` and `within`
  reads it. `Answer.landed` and the board's third key `landed_usage`, keyed by `landed_key`
  (`<round>:<stage>:<line>`, `line` being the strip's `build`, so two builds of one stage
  stand apart). `landed_of(recent, entries)` picks the landed builds among the board's
  `recent`. `gathered` reads `repo_records` once per repo for open and landed builds
  together. It reads `usual_ranges` only for a repo on the board's lines or with an open
  build. The landed words are made after the open builds' words, so a failure on a landed
  build can't drop them. The module doc gives the new count of calls.
- `board.strip_entries`: each entry also holds `landed`, a landed build's repo and commission
  `at` (None for a build not landed). `strip_of` leaves it out through `_STRIP_KEYS`, so the
  strip's shape is unchanged (tested). This is the one small change in a shared file.
- `pagehandlers`: the gather makes the strip once, passes `landed_of(recent, entries)` to
  `wanted_of`, and `_empty` gives `landed_usage: {}`. `page.BOARD` declares `landed_usage`
  with `USAGE`'s shape (words only, never the size). The route doc names it as people only.

What one gather costs (the note asks): 1 call for the accounts' weekly rates; 1
`usual_ranges` for each repo of the board's stage lines and open builds; 1 `repo_records` for
each repo with an open or a landed build, read once for both. With 200 open builds in 15 repos
and the recent builds among them, that is 31 calls, however many builds. A repo that has only
landed builds among the 10 recent ones adds 1 call, so at most 10 more. Each call is one read
of usage's sqlite store. The calls run in the asker's thread, at most once a minute, or at
once when more is wanted. A build that lands is more than was wanted, so it is asked for at
the next gather with no reload (tested). No lock of rounds is held while usage is asked.

People only (tested, in `tests/test_page_usage.py`): `landed_usage` is in the board alone.
The feed (`/api/feed`, `ph.feed_of`) and the name route carry none of it. `moxi rounds show`
and `show --json` for a launched agent, `api.round_data` and `api.builds` carry no usage words.
A source test pins the modules that name `landed_words` or `landed_usage`: `build_usage.py`,
`page.py`, `page_usage.py` and `pagehandlers.py`. So the connector, briefs, start texts,
notices and queue messages can't carry them. No size reaches the words (tested).

Tests (in `tests/test_page_usage.py`, 21 new and 6 updated for the third key):
- test_a_landed_build_says_how_it_held_against_its_saved_range[inside, above, below]
- test_a_landed_build_rounds_sent_a_cloud_check_for_says_it_is_not_counted
- test_a_build_that_ran_on_two_accounts_gives_a_part_for_each_never_added
- test_where_no_rate_is_steady_the_words_keep_how_it_held_and_drop_the_figures
- test_an_incomplete_landed_build_reads_above_or_not_known_with_at_least[above, at-least,
  under-a-tenth, none-counted]
- test_an_incomplete_build_with_one_run_not_counted_says_so_in_the_singular
- test_a_landed_build_with_no_saved_guess_gives_its_figure_and_says_so
- test_a_guess_saved_with_no_range_gives_the_figure_and_no_range_known_yet
- test_a_landed_build_with_no_result_or_unknown_to_usage_has_no_words (this covers no result,
  no opening at its commission time, and a failing read)
- test_no_size_reaches_a_landed_builds_words
- test_two_builds_of_one_stage_each_read_their_own_opening
- test_open_and_landed_builds_of_a_repo_read_its_records_once
- test_the_landed_builds_are_the_recent_ones_that_landed_with_their_commission
- test_the_board_keeps_an_open_builds_words_and_a_landed_ones_apart
- test_a_build_that_lands_is_asked_for_at_once
- test_a_landed_build_among_the_recent_ones_carries_its_words_on_the_board (the page_kit
  round `kestrel/tally` landed, with a fake usage holding its opening at its own commission
  time, through loopback's strict app)
- test_the_feed_and_the_name_read_carry_no_landed_builds_words
- test_the_rounds_own_reads_carry_no_landed_builds_words
- test_only_the_pages_own_gather_makes_a_landed_builds_words

Runs (this sandbox, Linux, 4 cores, -n 2), with S2's files stashed out of the tree:
test_page_usage, test_page, test_page_name, test_page_gather, test_page_gather_work,
test_kept_rows, test_board, test_build_usage, test_build_usage_show, test_build_usage_close,
test_guard, test_unfenced and test_contract gave 565 passed (80 s). ruff passed on the touched
files. `moxi-dev check --only` names, refs, pronouns, machine, times and starts on
packages/rounds: all pass.

What the next slice needed: the board key `landed_usage`, keyed `<round>:<stage>:<build>`,
words only. The page draws them as given.

## S2: the words drawn on a landed build

Commit `995f5ec28` rounds: a landed build on its round's page says how it held against its range.

Every place that draws a landed build:
- the round's own page, in the round block (`lines.ts`, the line of its stage) and in the list
  under its path (`path.ts`, `.path-usual`). These are the places where B4's saved range
  stood while the build was open, and a person reads about that one build there. **Taken.**
  The line reads `B2 landed: <the server's words>`, with their longer form as the title, in
  place of the saved range. It shows only while the stage has no open build (`usualWords`
  comes first), so the two never show together;
- the strip of recent builds on the Rounds page, desktop (`page.ts`, `.strip .card`). **Taken
  as a hover title only.** A card is a small button, five to a row, and the whole card opens
  the build's record. A sentence of up to about 200 characters in its face would grow every
  card in the row, so the words go in the card's `title`;
- the strip on a phone (`#phoneView`, `.recent` rows, five builds). **Left out.** It is one
  line per build with no room and no hover, and the round's page, one tap away, has the words;
- the round's fold of landed builds (`7 builds landed`): a count of marks, not one build.
  **Left out**; its lines, once unfolded, are drawn by `lines.ts` and carry the words;
- the build's record (step) panel and the day's acts list: they tell what happened, not the
  build's usage. **Left out.**

What it built:
- `feed.ts`: `landed_usage?` on `Board`, read defensively through `usageWords`. It is kept only
  where both words are text, and left out by an older server. An older page given a newer board
  reads past the key.
- `model.ts`: `landedUsage(board, entry)` (a strip entry's words, only once it has landed),
  `stageLanded(board, round, stage)` (the words of the newest recent build of a stage, none
  while that build is open) and `landedWords(stage, words)` (`B2 landed: ...`).
- `lines.ts` and `round.ts` draw the words under a landed line, `path.ts` in the path's list,
  and `page.ts` on the strip card's hover.
- README ("On the Rounds page" in the usage section) and CHANGELOG. The built page files were
  made by `npm run build`; `npm run check` says types and built files match.

Tests:
- node (`web/test`): feed.test.mjs +1 (the key kept where it reads, an older board with none,
  a newer key read past) and model.test.mjs +3 (`landedUsage` by key and only once landed;
  `stageLanded` picks the newest and gives none while the stage is open again;
  `landedWords`). 264 pass.
- browser, `test_browser_rounds.py`:
  - `test_a_landed_build_says_how_it_held_against_the_range_saved_for_it`: light and dark;
    1440 and 390 wide, and 390 at twice the size. It checks the three landed builds' words and
    titles in full, that the open builds keep their saved range, that no landed line shows a
    range, and that nothing runs out of its row.
  - `test_a_landed_build_of_an_older_server_or_with_no_usage_says_nothing_of_usage` (the
    shell's real server, which gives no landed words).
  - `test_a_landed_builds_strip_card_gives_its_words_on_hover`.
  - The render case `test_the_words_of_a_landed_build_cut_off_no_text`, in three cases that
    between them draw each state once: inside with a cloud check and an unsteady account;
    not known at least; no guess; above on two accounts; below; above at least with a cloud
    check; no range; no steady rate; inside under 0.1 on two accounts.
  - As in B4, the browser tests lay the words over the real server's board with a route
    handler (see the decisions).

Runs (Chromium, -n 2): the new tests first, 17 passed and 2 failed (the strip test's locator,
fixed in the test; then 2 passed). Then the whole rounds browser suite in two parts:
test_browser_rounds.py, test_browser_round.py and test_browser_page.py gave 254 passed
(10 m 54 s); test_browser_acts.py, test_browser_answers.py and the three
test_browser_home_*.py gave 47 passed (2 m 26 s). tsc passed through `npm run check`, and ruff
passed.

## Whole runs and checks before hand-in

- The whole plain suite of rounds (`pytest packages/rounds`, -n 2) at the S2 tip: 14,123 passed, 68 failed, 7 skipped (33 m 48 s). All 68 failures are
  `test_rule.py`'s. They are red at the base too: at cb0340c, in a worktree of its own removed
  afterwards, test_rule.py gave 68 failed and 102 passed. No other test failed.
- test_page_usage.py five times under -n 2 (its tests wait on threads): 52 passed each time. Four runs took about 4 s and one took 77 s with no test failing; B4's
  report saw the same once and found no cause.
- `moxi-dev check --static` at `995f5ec28`: exit 0. tags, refs, names, ruff, release,
  pronouns, machine, times, reads and starts pass.
- `moxi-dev check --only lint packages/rounds`: sync pass, lint pass, exit 0.
- A baseline run of the plain suite was started before S1 (its workers had imported the base's
  code). It stopped at 96% when this session's worker was restarted, with 69 failures so far
  and no summary. It is not counted.

## Decisions the design left open

1. **Only the landed builds among the recent ones (the strip's 10) are asked for.** The round's
   page shows the words for a stage whose newest build is among them. A landed build older
   than the strip reads no usage words on its round's page. This keeps the board's data and
   the calls bounded: at most 10 landed builds, and at most 10 more calls. Weight: minor. It
   forecloses nothing: a later build can want every landed build of the open rounds at the
   same cost in calls.
2. **Where the words are drawn**: the round's line and path in full, the desktop strip card as
   a hover title, not the phone strip. Reasons are above. Weight: minor.
3. **A lower bound under a tenth** reads `under 0.1 counted` (`not known: under 0.1 counted
   of the 100 points of ...`), since `at least under 0.1` doesn't read. A lower bound rounds
   down to a tenth, and a complete figure rounds to the nearest (`about 0.3`, or `under 0.1`
   with no `about`). Weight: minor.
4. **With no steady rate the reason follows the head** (`inside its usual range; Acct A: rate
   not steady yet`), as B4's words give one part per account. With no account at all the line
   is the head alone. Weight: minor.
5. **The longer form's wording** (titles): `Judged by its size against the usual range saved
   at its commission, from 30 of the last 31 landed builds.`, `What was counted is already
   over the high end of ...`, `Not judged against ...`, the lower-bound sentence, one sentence
   on the points being at today's typical rate with parts never added, and the cloud checks
   sent. It never says that the build used a share of an account. Weight: minor.
6. **The strip entry carries the landed build's repo and commission time under a key that
   `strip_of` drops**, rather than a new field on kept rows and closed rounds. This is the
   smallest change in a shared file. Weight: minor.
7. **Browser and render data**, as in B4: the words are laid over the real server's board by a
   route handler, because there is no kit that seeds usage's store with complete landed
   builds and steady rates. The server path is covered in pytest through the real board
   route and loopback's strict shape check. A render run with `--ui-shots` that opens contexts
   of its own would show the server's own words (none for a landed build). Weight: minor.
8. **A build that lands while the page is open**: pytest covers that the asker asks at once and
   that the board gives the landed key and drops the open one. No browser test drives a live
   landing. Weight: minor.
9. **Files**: the stage changes more than 12 files once the 8 built page files are counted
   in, as the design's section 9 foresaw.

No new setting. No switch. No deploy step.

## The cloud session

**The notes copy** was at /home/user/moxi-notes, beside the moxi checkout: 844M, 40,137 files
(git objects counted in). How long its clone took can't be told: it was in place before the
first command. Read, in notes/designs/build-usual-usage/:
- cloud-prompt-b6.md, brief-b6-build-1.md and note-b6.md, whole;
- design.md sections 5 to 10 and its data block;
- b4-build.md, whole;
- lead-notes.md, the go and its B-stage entries, by search;
- queue-buu-b6-rjudge.md, for what the render judge reads.

base-b6-1.md was not opened apart: the brief names it as the base, and its text is the brief's
and the design's. No file that the brief, the note or the design names was missing.

**What this session could not do that a builder on the lead's computer does:**
- the rounds commands (claim, next, check, merge-target, finish, switch): there is no round
  store here. No switch was added, so none is owed;
- the test machines: no Windows run (mini-2), no macOS run (mac-1), no `moxi remote run`;
- the commit step: there is no `moxi repo rules` here, so the commits have no Commit-Check
  line. Each commit ends with `[skip ci]` instead;
- skills: no commit or module-shaping skill here, so CONTRIBUTING.md was read instead. Without
  module-shaping, the new public surface is one key of the page's board route
  (`landed_usage`), declared in `page.BOARD` beside the others, and names of the package's own
  modules (`build_usage.landed_words`, `NO_RANGE_YET`, `page_usage.landed_key`, `landed_of`),
  added to their `__all__` in sorted order. There is no API, CLI or setting change, and
  nothing moved;
- Firefox and WebKit runs, the render set with shots, and a look at its pictures.

**Installed or worked around:**
- uv set to trust the system certificates, a `checker` user, uv and the CA bundle copied for
  it, and tini from apt: about 1 minute;
- `npm ci` at the repo's root for the web build, tsc and node tests: under a minute;
- Playwright wanted Chromium revision 1248. The preinstalled 1243, its headless shell and
  ffmpeg were linked under the checker's cache: under a minute;
- the session's worker was restarted at about 04:41. That stopped the baseline run at 96%, and
  it was not made again (see above);
- each `uv run` reinstalls the 29 workspace packages in editable form, in milliseconds; it
  cost nothing.

**Times (UTC, 2027-01-01):** first command at 04:09:16; last push about 05:40, the push of this
report. Test and check runs took about 95 minutes of the wall time: the baseline, the S1
set, the browser parts, the whole suite, the repeats and the static steps. Most of them ran
detached while code or this report was written.

**Token count:** taken at 05:37 UTC from this session's transcript (the newest .jsonl under
/root/.claude/projects), counting each assistant message once by its id. input_tokens 301,
cache_read_input_tokens 30,019,711, cache_creation_input_tokens 248,284, output_tokens 81,015,
over 159 requests. The worker restart at about 04:41 may have left turns before it out of this
file's count.

The run logs under the checker user's home (~/full.log, ~/br1.log, ~/br2.log, ~/s1.log and
~/static.log) are lost with the container.

## Hand-in

state: done
left: none
owed: a Windows run of the changed and touched tests: moxi remote run mini-2 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_usage.py packages/rounds/tests/test_page.py packages/rounds/tests/test_page_name.py packages/rounds/tests/test_page_gather.py packages/rounds/tests/test_kept_rows.py packages/rounds/tests/test_board.py packages/rounds/tests/test_build_usage.py packages/rounds/tests/test_build_usage_show.py
owed: a macOS run of the same: moxi remote run mac-1 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_usage.py packages/rounds/tests/test_page.py packages/rounds/tests/test_page_name.py packages/rounds/tests/test_page_gather.py packages/rounds/tests/test_kept_rows.py packages/rounds/tests/test_board.py packages/rounds/tests/test_build_usage.py packages/rounds/tests/test_build_usage_show.py
owed: the browser tests in Firefox: uv run --locked python -m pytest -n 2 -m browser --ui-browser firefox packages/rounds/tests/test_browser_rounds.py packages/rounds/tests/test_browser_round.py packages/rounds/tests/test_browser_page.py
owed: the browser tests in WebKit: uv run --locked python -m pytest -n 2 -m browser --ui-browser webkit packages/rounds/tests/test_browser_rounds.py packages/rounds/tests/test_browser_round.py packages/rounds/tests/test_browser_page.py
owed: the render set and a look at its pictures: moxi rounds render moxi/build-usual-usage B6 (render case test_the_words_of_a_landed_build_cut_off_no_text in test_browser_rounds.py, three cases; see decision 7)
owed: the scoped check at the tip: moxi rounds check moxi/build-usual-usage B6 --wait

Both slices are built, committed and pushed on claude/cloud-build-buu-b6: S1 `da6679a8a` and
S2 `995f5ec28`. This report is the last commit. Nothing of the stage is left uncommitted. The
build's brief has the builder finish; it is handed in all the same, and the lead queues the
finish.

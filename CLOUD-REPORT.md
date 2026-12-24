effort: high

# Cloud report: Home's Questions items and session facts (packages/rounds)

- Start commit: `2fba9a24496970209a5e1cb07e5867509315bf56` (Merge branch 'fixes-acp-chat').
- Branch: `claude/cloud-hd-b11-home-rounds-facts`.
- Build commit: `7f3263356ce0ff8d2889b6e92b353c7da636b592`. This report is the commit after it.
- Cost: a gather after one change measured about 13% slower on average, under the 25% bar. A profile puts the new code at about 0.05 s of a 35 s gather, so most of that 13% is noise between runs (see Cost).

## Build, file by file

There are 14 files that are neither tests nor built output, and 25 counting those.

- `src/moxi_rounds/listing.py`
  - New public `counted_rows(listing)`: the rows of each kind COUNTED names, in COUNTED's order.
  - `summary` loops over it, so the list of kinds is written once.
- `src/moxi_rounds/build_count.py`
  - `_step` is now public `step_of(one, queued, now, quiet_after)`.
  - It has a docstring that says what it takes. It sits in `__all__` at its sorted place.
  - `count` calls it, and the module text on the steps names it.
- `src/moxi_rounds/board.py`
  - `_build_on` is now public `build_on`, with a docstring. It sits in `__all__`.
- `src/moxi_rounds/session_work.py` (new). It works out the board's `work`.
  - `of_part` reads a round's builds once, when its part is made, and keeps them beside Kept. A round `builds_of` can't read gives None.
  - `work` makes the entries:
    - Claims: key `harness/session`, text `slug stage · word`. The word comes from `step_of` with the repo's queued set and QUIET_HOURS. The column comes from `build_on`. The newest claim wins.
    - Leads: key `@name`, text `slug · N build(s)` or the slug alone. A name with several rounds reads `N rounds · M builds` or `N rounds`, with `round` null.
- `src/moxi_rounds/pagehandlers.py`
  - `Kept.work`.
  - `_counted`, which builds the board's `counted`.
  - `_members`: queue members from `queue_file.read(repo).queued()`, only for the repos `lander.queue_repos` names that have an open build, read once per gather.
  - The empty board has both keys. The text on a gather is updated.
- `src/moxi_rounds/page.py`
  - The `counted` and `work` shapes in BOARD.
  - The `/api/rounds` route line.
- `src/moxi_rounds/module.py`: COMPONENTS and its comment only.
  - The questions entry's doc.
  - New `session-facts` entry: script session-facts.js, title Rounds, contract 1, place block, home true, home_as facts, about session, order 40.
- `web/build.json`: the session-facts.js entry.
- `web/src/questions-model.ts`
  - The report on the desk: items, `also`, `unread`.
  - On the rows layout, today's report.
  - `isDesk`, which reads the `ui.modules` value `{modules:[...]}`.
  - Header comment.
- `web/src/questions.ts`
  - Reads `ui.modules`.
  - Keeps the last good read.
  - Reports only a change.
- `web/src/facts-model.ts` (new): `homeFacts`, `workHref`, `parseWork`.
- `web/src/session-facts.ts` (new)
  - Reads /api/rounds through Feed, then the `rounds` topic.
  - Reports moxi-home-facts on a change, and always once after the first read.
  - Nothing on the phone, and no timer.
- `README.md`
  - "The Questions row on Home", rewritten.
  - New "The session facts on Home" section.
  - The /api/rounds route line.
- `CHANGELOG.md`: one bullet at the top of Unreleased. It says that the items, `also`, `unread` and `work` need the moxi-ui released with it.
- Built output:
  - `web/questions.js`, `web/session-facts.js` (new) and `web/build-stamp.txt` changed.
  - `page.js`, `round.js` and `answers.js` are unchanged.
  - `npm ci`, `npm run build` and `npm run check` pass ("13 package(s), types and built files match").

## Tests, what each proves, and where each fails at the start commit

The start column comes from running the new tests against the start commit.

| Test | What it proves | Fails at start |
|---|---|---|
| `tests/test_page.py::test_counted_is_what_the_summary_counts_and_the_board_still_fits_its_shape` | `counted` matches what the summary counts and fits the board's shape | `test_page.py:173` KeyError 'counted' |
| `tests/test_page.py::test_a_board_in_state_error_counts_nothing_has_no_work_and_fits_its_shape` | A board in state error has empty `counted` and `work` and still fits the shape | `test_page.py:202` KeyError 'counted' |
| `web/test/questions-model.test.mjs` (20 tests) | Items, keys, links, order, wordings, `also` alone, decisions alone, holders across decisions, `unread`, today's rows, `isDesk`, the parser | import fails: "does not provide an export named 'DECISION_WORDS'" |
| `web/test/facts-model.test.mjs` (4 tests) | Facts, links (step / round / page), null on failure or error, dedupe | module missing |
| `tests/test_build_count.py::test_step_of_gives_the_step_count_files_each_build_under_and_a_claim_s_fact_says_it` | `step_of` gives the step `count` files each build under, and a claim's fact says that word | `test_build_count.py:20` ImportError (session_work) |
| `tests/test_session_work.py::test_each_session_shows_the_open_build_it_holds_and_each_lead_its_rounds` | Every claim rule (ended, harness, session, agent, newest wins) and every lead rule; a round with unreadable builds stays on the board | `test_session_work.py:116` KeyError 'work' |
| `tests/test_session_work.py::test_a_lead_of_one_round_with_one_build_says_it_in_the_singular` | Singular wording | `test_session_work.py:153` KeyError 'work' |
| `tests/test_session_work.py::test_a_round_s_history_is_gone_over_again_only_when_its_part_is_made_again` | `builds_of` is cached beside Kept | `test_session_work.py:170` AssertionError |
| `tests/test_session_work.py::test_a_build_that_turns_quiet_says_so_at_the_next_gather` | A quiet build's word, and the rule that falls back to all rounds | `test_session_work.py:180` KeyError 'work' |
| `tests/test_module.py::test_the_session_facts_are_a_home_facts_component_about_sessions` | The component entry passes check_components | `test_module.py:189` KeyError 'session-facts' |
| `tests/test_browser_home_questions.py`, 12 tests, 6 of them new or changed | Desk via a small seeded tools module, and the rows shell (details below) | 6 fail at start (below) |

The browser tests:

- `..._an_item_each_and_their_rounds`: today's Home, with its items. Fails at `:372`, KeyError.
- `test_a_board_with_only_a_job_or_only_a_decision_shows_no_questions_row`: on the rows shell, only a job, or only a decision, shows no row. Fails at `:152`, KeyError 'counted'.
- `test_on_the_desk_the_number_is_the_list_of_questions_and_decisions_and_also_ends_it`: the desk list. Fails at `:271`, KeyError.
- `test_on_the_desk_a_route_that_fails_says_it_couldnt_read_questions_until_a_good_read`: `unread`. Fails at `:308`, AssertionError.
- `test_on_the_desk_the_seeded_component_is_handed_rounds_work_facts`: the facts reach the seeded tools component. Fails at `:324`, KeyError.
- `test_on_the_desk_with_only_a_job_there_is_no_button_and_no_list`: `also` alone. Fails at `:342`, the report wait.
- The other 6 browser tests pass at both commits.

## Suites (Linux container, Python 3.12.3, Node 22)

| Run | Result | Wall time |
|---|---|---|
| Node, all rounds web tests | 173 pass, 0 fail | not timed |
| `tests/test_browser_home_questions.py -m browser -n 2`, 5× | 12 passed each time | 35 / 36 / 37 / 39 / 38 s |
| `tests/test_session_work.py tests/test_page.py -n 2`, 5× | 42 passed each time | 17–19 s |
| Whole rounds suite, `-n 4`, once | 11319 passed, 68 failed, 5 skipped | 1259 s |
| `moxi-dev check --static` | exit 0, all steps pass | |
| `moxi-dev check --only lint` | rounds clean; fails only on deptry `_wmi` in `packages/moxi-dev/tests/test_kit.py` (outside rounds; this change does not touch moxi-dev) | |

`tests/test_page.py` and `tests/test_keep_sorted.py`, where they exist, in every package whose pyproject names moxi-ui (`-n 2`, one package at a time):

| Package | Result | Wall time |
|---|---|---|
| cache | 46 passed | 7 s |
| comms | 63 passed | 16 s |
| connector | 32 passed | 6 s |
| launcher | 108 passed | 16 s |
| loadout | 118 passed | 11 s |
| projects | 151 passed | 8 s |
| repo | 32 passed, 1 skipped | 9 s |
| rounds | 41 passed | 16 s |
| services | 103 passed | 6 s |
| sessions | 83 passed | 2 s |
| statusline | 28 passed | 4 s |
| turns | 104 passed | 22 s |
| ui | 6 passed | 10 s |
| usage | 134 passed | 11 s |

## Failures and causes

- All 68 failures in the whole suite are in `tests/test_rule.py`. They fail the same way, 68 failed and 102 passed, at the start commit, so this change didn't cause them.
- The first one is `test_rule.py:420`, where `moxi rounds rule proj-a/a-round ... Q1` exits 2 with "unrecognized arguments: Q1". The test puts the id after the options.
- The likely cause is the container's Python 3.12.3 argparse. I haven't verified this on a newer 3.12 patch release.
- Nothing else failed.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 2fba9a24496970209a5e1cb07e5867509315bf56 .`:

- On the build commit: exit 0, no findings (only uv's build lines).
- Run again after this report's commit, before the push. Its exit is in the final message.
- I also read the diff myself: no home path, machine or user name, token or key. The harness and session names in tests are fixture text.

## Cost (seeded board: 400 rounds, 60 open)

| | start | mine |
|---|---|---|
| First gather | 44.5 s | 33.8 s |
| Gather after one log changed (3 runs) | 34.4 / 38.9 / 32.4 s (mean 35.2) | 43.5 / 38.2 / 37.7 s (mean 39.8, +13%) |
| Git pass, nothing changed (3 runs) | 33.3 / 37.4 / 31.7 s | 36.8 / 37.7 / 33.6 s |
| `/api/rounds` size | 207447 B | 224070 B (+8%, 127 `work` entries) |

- A cProfile of one changed gather at mine gives these times:
  - `session_work.of_part` ×59: 0.044 s.
  - `session_work.work`: 0.001 s.
  - `_members`, with one queue read: 0.001 s.
  - `counted_rows` and `_counted`: under 1 ms.
  - Nearly all of the time is `_strip_closed`, which this change doesn't touch.
- So the spread between runs above is noise in the container, not new work.
- How often a gather runs while Home is open: the poller checks the token every 5 s (PERIOD_S) and gathers when it changes. It runs the git pass every 60 s (GIT_PASS_S). That is at least one gather a minute, and one more on each change.
- Home's two components share that one board. Neither has a timer of its own.

## Owed, with exact steps

1. **Every test file on Windows and macOS.** On each OS, from a checkout of the branch:
   - Run `uv sync --locked`.
   - In `packages/rounds`, run `uv run --locked pytest -q -n 2 tests/test_session_work.py tests/test_page.py tests/test_build_count.py tests/test_module.py`.
   - Then run `uv run --locked pytest -q -n 2 -m browser tests/test_browser_home_questions.py`.
   - From the repo root, run `npm ci` and `node --test packages/rounds/web/test/questions-model.test.mjs packages/rounds/web/test/facts-model.test.mjs`.
2. **Render-judge pictures.**
   - Seed the desk as `tests/test_browser_home_questions.py::seed_desk` does, with the seeded tools module, questions, decisions, a job and a switch.
   - Open Home with the Questions list open at 1440 and at 1280 wide, in light and in dark.
   - Then open today's Home (no tools module) at the same widths.
   - Judge the item lines (title, "waits for your answer" / "waits for your ruling", the round), the `also` link line, and the "couldn't read" state.
3. **The measurement on a real board.**
   - On a machine with a real rounds home, at the start commit and then at this branch, run the gather timing with the same steps as the seeded measure:
     - the first `Board.current()`;
     - one log appended, then `current()` with the git pass due, 3 times;
     - `current()` with nothing changed and the git pass due, 3 times;
     - the bytes of `GET /api/rounds`.
   - Compare the means. Flag it if a gather after one change is more than 25% slower.
4. **test_page / keep_sorted with newest main merged.**
   - Merge the newest `main` into a local copy of the branch.
   - Then, for each package whose `pyproject.toml` names moxi-ui (cache, comms, connector, launcher, loadout, projects, repo, rounds, services, sessions, statusline, turns, ui, usage), in that package run `uv run --locked pytest -q -n 2 tests/test_page.py tests/test_keep_sorted.py`, skipping a file that doesn't exist.
5. **Browser tests that didn't start:** none. All 12 started and passed.
6. **`tests/test_rule.py` on a newer Python 3.12.** Run `uv run --locked pytest -q tests/test_rule.py` in `packages/rounds` with the newest 3.12 patch release. This confirms that the 68 failures are this container's Python and not the code.

## Open decisions

- **Heavy: the moxi-ui pairing.**
  - The items, `also`, `unread` and the work facts are only shown by the moxi-ui released with this.
  - An older ui ignores the extra fields. On today's rows the report is unchanged.
- **Medium: `also` on the rows layout.** The rows report carries `also` too, beside the unchanged line, needs and figure. Drop it there if the rows layout must stay byte-for-byte as today.
- **Medium: an empty desk report.** On the desk, `items`, `needs` and the figure are left out when there are no items, so an `also`-only report is `{parts: [], also}`.
- **Light: a queue read that fails.** It gives no queued members for that repo, is logged once, and the builds still show their other words.
- **Light: claim fields.** A claim counts only when its `harness` and `session` are text, so a non-text value is skipped.
- **Light: lead names.** They are grouped by exact spelling.

## Deploy

1. Release this rounds together with the moxi-ui that shows Home's items, `also`, `unread` and `work` facts.
2. After the upgrade, restart the server that serves `/m/rounds/` and Home, so the new `session-facts` component and built scripts are picked up.
3. No settings or new route are needed.

## Notes for the lead

- Facts carry `href`s from `addressRoute` (`step/...` or `round/...`), else `/m/rounds/`. Items link to `/m/rounds/` plus the item's address key.
- The `ui.modules` topic value is `{modules:[...]}`. The first browser run caught a model that read a bare list.
- One process slip: early on, one `rm -rf` used a variable in its path. It deleted nothing (the folder didn't exist), and every other removal named its folder in full.

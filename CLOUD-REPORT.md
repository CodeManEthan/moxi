## Fix pass (buu-b6-f1)

Fix pass of B6, in a cloud session, on branch `claude/cloud-build-buu-b6-f1` from the first
builder's tip a0728f07f9 (the same files as ee41a2e2ea on the lead's computer). One code
commit, `1cc4ee359` (rounds: a landed build's usage words stay on its round and open by
keyboard and touch). Only packages/rounds changed.

**Merge:** none. The brief says no merge of main, and the cloud prompt forbids fetching it.

**Findings:**

- **L1 (fixed).** `page_usage.landed_of` takes `shown`, the names of the board's open rounds,
  and adds the newest build of each of their stages where it landed, taken from the strip
  entries of every build (`board.strip_entries`), however long ago it was acted on. The
  gather (`pagehandlers`) passes the open rounds. The page's `stageLanded` finds a stage's
  words by their key (`roundLanded`), not in the strip. It gives none where a newer recent
  build of that stage did not land. A closed round off the strip is not asked for: that
  would need a new read of what the person opened (see "Left out"). Tests:
  `test_an_open_rounds_stages_keep_their_newest_landed_build_off_the_strip` (unit) and
  `test_a_landed_build_off_the_strip_keeps_its_words_on_its_open_rounds_page`. The second
  goes through the kit's board: ten newer acts of another round push `kestrel/tally` off the
  strip, and its landed B1 still has its words. Also node `a landed build off the strip
  keeps its words on its open round's line` and browser
  `test_a_landed_build_off_the_strip_says_how_it_held_on_its_round`. All are red without
  the fix.
- **L2 (fixed).** The control is the popover section's fold button (`.foldbtn`), which the
  page already has, and no new kind of control. `model.usageSection` makes a `Usage of B2`
  section with the words as text and the longer form behind `How to read this figure`.
  - It is drawn in the step popover and the phone sheet (`page.#landedSection`). The strip
    card opens it with that card's own build. A build record on the path opens it with the
    stage's newest landed build.
  - It is drawn in the round's own step view (`round.ts`).
  - It is drawn in a round's card, desktop popover and phone sheet, one section per landed
    build the board has words for. That is where a closed round opens.
  - The phone's recent entries draw the words as text (`.recent .usage`).
  - The hover title stays.

  Tests:
  - `test_a_landed_builds_words_and_longer_form_open_by_keyboard_alone`: Tab to a landed
    strip card, Enter, Tab to the fold, Enter, and the longer form shows.
  - `test_a_landed_builds_words_and_longer_form_open_by_touch_on_a_phone`: 390 wide, with
    touch. The recent entry's words show, then a tap on the build record, a tap on the fold,
    and the longer form shows.
  - `test_a_closed_rounds_landed_build_reads_its_words_where_the_round_is_opened`: a
    really closed round, from the closed fold, with each of its three sections' fold.
  - Node: `a landed build's usage section gives its words as text ...`.

  All are red without the fix.
- **L3 (no-action).** This goes on the small-fix list for usage (fleet-lead
  comms:4611686018427478428); nothing was changed for it.
- **L4 (fixed).** In `gathered`, the repo's range words are made in their own try. A failing
  read of the openings then leaves out only the open and landed builds' words. Test:
  `test_a_failing_read_of_the_landed_builds_leaves_the_repos_range_as_it_is` (the range
  read succeeds and `repo_records` fails). It is red without the fix.
- **L5 (fixed).** The three render cases are now one case,
  `test_the_words_of_a_landed_build_cut_off_no_text`. It draws all nine states on the
  twelve-build round's nine landed builds (`EVERY_LANDED`). Its shot name is
  `rounds:round/kestrel/time-twelve`, which no other render test claims. The module's
  `ui_contexts` override gives the words to every context a test opens once it keeps them
  under `LANDED_SEED`, so `ui_render`'s fresh shot contexts get them too. This is the way
  the kit's doc names. `test_every_context_of_a_landed_builds_render_gets_its_words` opens
  a later dark phone context and finds the words there. Both are red without the fix,
  since they need the words off the strip. I did not run a shot run here (see owed).
  Something I found: B4's two render tests on `round/kestrel/time-six`
  (`test_the_range_saved_...` and `test_the_usual_usage_of_a_stage_not_yet_...`) still
  share one shot name with each other. That is outside this slice, and I did not change it.
- **L6 (fixed).** The lower-bound sentence of `_landed_title` now has four forms:
  - figures shown: "so the build's total is at least its counted part, which is what each
    figure shows.";
  - a figure under a tenth: "so the build's total is not known: it is at least its counted
    part, and where a figure says under 0.1 counted, that part is under a tenth of a
    point.";
  - no counted total: "and no total is on record for the rest, so the build's total is not
    known.";
  - no steady rate: "so the build's total is at least its counted part, of which no figure
    is shown."

  The words of the line are unchanged: "under 0.1 counted" stands, since M3 is accepted.
  Test: `test_an_incomplete_builds_longer_form_says_its_total_is_at_least_its_counted_part`
  in four cases. Each asserts that "at least what is shown" never appears. All four are
  red without the fix. The browser fixtures' titles follow the new words.
- **L7 (fixed, test only).**
  `test_each_of_the_rounds_own_outputs_carries_no_landed_builds_words` replaces
  `test_the_rounds_own_reads_carry_no_landed_builds_words`. With `kestrel/tally`'s landed
  words on the board, and `build_usage.usage_api` pointed at the same fake usage, it runs
  each output itself:
  - `show` with and without `--json`, and `list --json`, as a person and as a launched
    agent;
  - `api.round_data` and `api.builds`;
  - the connector's `list_rounds` and `show_round`;
  - a brief's commission block (`briefing.block_lines`, on a round with an open build);
  - the round lead's start text (`start_lines.lines`);
  - the landed notice (`landed.text`);
  - the queue keeper's message (`finished.request_text`).

  The feed and the name route keep their existing test. The source scan stays as a pin,
  but no output rests on it. This test is green at the base as well: no leak existed, and
  the finding was the missing coverage.
- **L8 (fixed, test only).**
  `test_an_open_page_gives_a_builds_landed_words_in_place_of_its_range_with_no_reload`:
  one open page of time-six shows B4's saved range. `finish.done` is written to the
  round's log under the page's own shell. The page then shows `time-six-build-4 landed:
  ...`, the saved range goes, and a window flag proves there was no reload. It is green at
  the base too: the live path already worked, as the check judged likely, and the finding
  was the missing test. I ran it five times: 5 passed.

**Citations moved:** none.

**One gather, with 200 open builds in 15 repos** (the limits of L1 and L2): 1 call for the
weekly rates, 1 `usual_ranges` per repo (15), and 1 `repo_records` per repo with an open or
a landed build (15), read once for both. That is 31 calls. The open rounds' landed stages
add no call, because their repos are already on the board's lines. A repo that holds only
landed builds of closed rounds on the strip adds 1 call, so at most 10 more. Each
`usual_ranges` still reads the openings inside usage too (L3, no action). Closed rounds are
never gathered as a whole. It stays off the board's path, in the asker's thread.

**Left out:** a closed round that is no longer on the strip, when its card is opened, shows
no usage section. Asking for it would need a new read of what the person opened, so I left
that case out, as the brief says.

**Runs** (this sandbox: Linux, 4 cores, -n 2, Chromium 1243 linked as 1248):
- test_page_usage.py: 59 passed with the fix; 7 failed without the source fix. Six runs
  after the last test change: 59 passed each time, about 6 s. One new test had flaked
  three times in the first five runs, on a tie of the second between the kit's own acts and
  the ten newer ones. The test now gives those acts later times.
- The new and changed browser tests: 26 passed; 9 failed without the source and page fix
  (the live-landing test passes at the base; see L8).
- Node (`web/test`): 266 passed. `npm run check`: types and built files match.
- The rounds browser suite, whole, in three parts:
  - test_browser_rounds.py and test_browser_round.py: 111 passed (4 m 24 s);
  - test_browser_page.py: 150 passed (8 m 11 s);
  - test_browser_acts.py, test_browser_answers.py and test_browser_home_*.py: 47 passed
    (2 m 41 s).
- The rounds plain suite, whole (`pytest packages/rounds/tests`): 14,130 passed, 68 failed,
  7 skipped (39 m 12 s). All 68 failures are in test_rule.py. It is red at the base too: at
  a0728f07f9, with the rounds package's changes stashed, test_rule.py gave 68 failed and 102
  passed.
- test_contract.py: 1 passed.
- `moxi-dev check --static`: refs, names, ruff, release, pronouns, machine, times, reads and
  starts pass. tags fails only on CLOUD-REPORT.md's finding ids; nothing in the code or
  tests is flagged.
- `moxi-dev check --only lint packages/rounds`: sync pass, lint pass, exit 0.
- `moxi-dev check --only names packages/rounds` and ruff on the touched files: pass.

## The cloud session

**The notes copy** is at /home/user/moxi-notes, beside the moxi checkout: 849M, 40,295 files
(git objects counted in). I can't tell how long the clone took: it was in place at
06:18:03, before the first command. I read, in notes/designs/build-usual-usage/:
- cloud-prompt-buu-b6-f1-fix.md, cloud-brief-buu-b6-f1-fix.md, verify-b6-buu-b6-vb1.md and
  b6-build.md, whole;
- design.md section 7 and its headings.

No file the prompt, the brief or the check report sends to was missing. The helper scripts,
the gate file and the comms messages the brief names are on the lead's computer. I went on
from the brief's text.

**What this session could not do that a builder on the lead's computer does:**
- the rounds commands (claim, next, check, merge-target, finish, switch): there is no round
  store here. No switch was added;
- the test machines (mini-2, mac-1, mini-1, mac1-vm) and `moxi remote run`;
- the commit step: there is no `moxi repo rules` here. The commits have no Commit-Check
  line, and each ends with `[skip ci]`;
- skills: there is no commit or module-shaping skill here, so I read CONTRIBUTING.md
  instead. The new public names are all in the package:
  - `page_usage.landed_of`'s keyword `shown`;
  - `model.ts`'s `roundLanded`, `usageSection`, `USAGE_HEAD` and `USAGE_MORE`.

  There is no new route, key, API, CLI or setting;
- Firefox and WebKit runs, a render set with shots, and a look at its pictures.

**Installed or worked around:**
- uv set to trust the system certificates, a `checker` user, uv and the CA bundle copied
  for it, and tini from apt: about 1 minute;
- `npm ci` at the repo's root: under a minute;
- Chromium 1243 and its headless shell linked as Playwright's 1248: under a minute;
- the plain suite ran detached: 39 minutes. I waited on its log.

**Times (UTC, 2027-01-01):** first command 06:18:09. Notes push at about 06:23. The code
push was at 07:37. The report push is this commit, about 07:40. Test and check runs took
about 70 minutes of the wall time, most of it the browser parts and the plain suite.

**Token count:** taken at 07:37 UTC from this session's transcript (the newest .jsonl under
/root/.claude/projects), counting each assistant message once by its id: input_tokens 199,
cache_read_input_tokens 17,581,826, cache_creation_input_tokens 214,966, output_tokens
58,056, over 106 requests.

The run logs under /home/checker (all.log, static.log) are lost with the container.

## Hand-in

state: done
left: a closed round off the strip shows no usage words in its card: asking for it would need a new read, left out as the brief says
owed:
- a Windows run of the changed tests: moxi remote run mini-2 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_usage.py packages/rounds/tests/test_contract.py
- a macOS run of the same: moxi remote run mac-1 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_page_usage.py packages/rounds/tests/test_contract.py
- the browser tests in Firefox: uv run --locked python -m pytest -n 2 -m 'browser or render' --ui-browser firefox packages/rounds/tests/test_browser_rounds.py
- the browser tests in WebKit: uv run --locked python -m pytest -n 2 -m 'browser or render' --ui-browser webkit packages/rounds/tests/test_browser_rounds.py
- the render set and a look at its pictures: moxi rounds render moxi/build-usual-usage B6 (render case test_the_words_of_a_landed_build_cut_off_no_text, shot rounds:round/kestrel/time-twelve)
- the scoped check at the tip: moxi rounds check moxi/build-usual-usage B6 --wait

Every finding of the slice is handled: L1, L2 and L4 to L8 fixed, L3 no-action as the lead
said. It is committed and pushed in `1cc4ee359`. This report is the last commit, and nothing
is left uncommitted. The build's brief has the builder finish. It is handed in all the
same, and the lead queues the finish.

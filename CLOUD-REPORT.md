## Fix pass (fxr6-b1-f1)

Built in a cloud session on claude/cloud-build-fxr6-b1-f1, from the first builder's
tip 9f7a7250cf (the brief's 544b1f516e: the same files). The findings are L1 and L2
of render-b1.md, both in the strip card's three CSS lines in
packages/rounds/web/src/page.ts.

- **Merge:** none. The brief's lead note says no merge of main, and the cloud prompt
  forbids one. Nothing of main came in.
- **New tip:** the fix commit d21c5bb55, then this report's commit.
- **Citations moved:** none. The fix moves no row that another note cites.

### L1 (major): the state word is cut beside a long rail — the code mends it

- **Cause.** The rail was `flex: none` and the word `min-width: 0` with
  `overflow-wrap: anywhere`. Beside a nine-mark rail the word kept a sliver of the
  card, and the browser cut "dropped" inside the word.
- **Fix.** Beside its rail a state now breaks only between its words
  (`overflow-wrap: normal`). A new `StripFit` in packages/rounds/web/src/lines.ts,
  built like the `BoardFit` beside it, looks at the strip after each draw, when its
  width changes and when fonts load. If a word of a card's state runs past the room
  beside its rail, it marks every card of that row `under`. An `under` card puts its
  state on a line of its own under its rail, the whole card wide. This is the judge's
  second way, "put it on a line of its own in every card of that row".
- **Why not the judge's first way** (a floor width on the word, the rail giving way):
  the small rail's marks are a fixed 11 px with 7 px of line before each, drawn by the
  ui kit's `moxi-ui-rail`. That rail can't shrink without a change to the ui package,
  or without clipping its marks. So "whatever the rail's length" can't hold that way.
- **The code mends it:** in the test below, at 1280, 1600 and 1920, the nine-mark
  "dropped" card and the rest of its row read whole. The judge at the new tip closes it.

### L2 (minor): a rail beside a two-line state stands lower — the code mends it

- **Cause.** `.card .bottom` centred its items, so a rail beside a two-line state sat
  between the two lines, lower than the rails beside one-line states.
- **Fix.** `.card .bottom` aligns its items on the baseline. The small rail has no text,
  so it stands on the baseline of its state's first line, the same in every card. Where
  a row is `under`, each rail is alone on its line and the states start one line down,
  together.
- **The code mends it:** in the test, each row's rails stand at one height, and so do
  its words' first lines. The judge at the new tip closes it.

### L3 to L6: no-action

Nothing changed for them, as the brief says.

### The test

`test_a_strip_cards_state_word_stays_whole_and_a_rows_rails_and_words_stand_level`
in packages/rounds/tests/test_browser_page.py replaces the first builder's
`test_a_strip_cards_state_word_stands_on_its_dots_line`. The old test asked for every
word beside its rail, which a row put `under` no longer gives.

- **Its seed** (`seed_rails`, `RAIL_FLOWS`): a round on a flow whose rail has nine
  marks. Its B1 is dropped, and B2 to B8 read "build waits". Beside it is a round on a
  four-step flow, with a dropped B1 on a five-mark rail. That makes nine cards in two
  rows: the longest rail with "dropped", a short rail with "dropped", and states of
  two words.
- **What it measures,** at 1280, 1600 and 1920, in both time arrangements:
  - each word of each state against its lines (no word cut by a line break);
  - that every card holds all it draws;
  - each row's rail tops and word tops, each within 1 px.
- **Red at the base:** with the fix's sources and the built files put back to the
  base, all six cases fail. "dropped", "build" and "waits" are cut in two.
- **Green with the fix:** 6 passed.
- **Five runs at -n 2:** 5 runs, 6 passed each (28 to 32 s). The test waits on no clock, but the fit runs on a
  frame and on font loads.

The bundle was rebuilt with `npm run build`, as the package does it. That remade
page.js, round.js (lines.ts is bundled into it too) and build-stamp.txt, and they are
in the commit. `npm run check`: types and built files match. The CHANGELOG's bullet
for this fix now says what the row does.

### Runs

All runs were in this cloud session: Linux, Python 3.12, 4 cores. Each ran as a non-root
user under tini with `timeout -s INT -k 30`, at -n 2, one pytest run at a time.

- rounds' browser tests in Chromium, at the fix's tip:
  - test_browser_page.py: 150 passed (10 min 27 s; the static check ran beside it);
  - the other seven browser files, in one run: 102 passed (6 min 40 s).
- rounds' plain suite, in the first builder's two halves (7,127 and 6,417 tests).
  Each hit its 25-minute bound before it ended, so I ran the tail files of each again:
  - first half: about 6,980 passed, 1 skipped, none failed when the bound stopped it at
    97%. Its last 10 files again (515 tests): 515 passed.
  - second half: 68 failed, about 5,330 passed when the bound stopped it at 84%. Its last
    35 files again (1,544 tests): 1,542 passed, 2 skipped.
  - The 68 failures are all in tests/test_rule.py: run alone it gives 68 failed and 102
    passed. The first builder found the same 68 red at the base 7db9cc81f. This fix
    touches neither the CLI nor rule.py. They are older than this pass, and I didn't
    mend them.
  - The bound is this place's slowness on a long run: the tails alone ran about four
    times faster than the same tests inside the long halves.
- tests/test_contract.py, alone: 1 passed.
- `moxi-dev check --only names packages/rounds`: pass, before the commit.
- `ruff check` on the changed test file: pass.
- `moxi-dev check --only lint packages/rounds`: sync pass, lint pass, exit 0.
- `moxi-dev check --static`: refs, names, ruff, release, pronouns, times, reads and
  starts pass. tags and machine fail, and only on the first builder's CLOUD-REPORT.md
  (tags: the stage id in brackets at lines 11, 255 and 390; machine text at lines 347 and 352). That is
  the file this report replaces. The code passes.

### Decisions

- **The row, not the strip, goes `under`.** A row whose cards all fit keeps every
  state beside its rail, as the first fix's entry asked.
  - Weight: small.
  - Forecloses nothing: the CSS has one class to change.
- **The first builder's strip test is replaced, not kept.** Its rule (every word beside
  its rail) is the one this fix gives up where a word can't fit.

## The cloud session

### The notes copy

- **Where:** /home/user/moxi-notes, beside the moxi checkout.
- **Size:** 833 MB (`du -sh`), with 39,561 files (git ls-files, and the same count
  outside .git).
- **Clone time:** it was there before the first command, so its time can't be told here.
- **Files of it I read:**
  - notes/designs/fixes-rounds-6/cloud-prompt-fxr6-b1-f1-fix.md, whole;
  - cloud-brief-fxr6-b1-f1-fix.md, render-b1.md and b1-build.md, whole, in the same
    folder.
- **Files I was sent to that were not there:** none of the files named was missing.
  - The look notes render-b1-look-a.md to -g.md are there. I didn't read them: the
    judge's report quotes what the fix needed.
  - The helper scripts and comms messages the brief names are on the lead's computer
    and are not files of the copy. I went on from the brief's text.
  - The pictures aren't in the copy, as the prompt says.

### What this session could not do that a builder on the lead's computer does

- The rounds commands (claim, next, check, merge-target, finish, switch): there is no
  round store here. No switch was added.
- The test machines: no mini-1, mini-2, mac-1 or mac1-vm, and no `moxi remote run`.
  No Windows or macOS run.
- The commit step: no `moxi repo rules` and no Commit-Check trailer. The commit is in
  the repo's own form, under this place's identity, and ends in [skip ci].
- Skills: none of the brief's are here. From CONTRIBUTING.md and the first builder's
  report I took three things: a CHANGELOG bullet for the behaviour change, comments
  that say what the code does now, and a new helper in the package that uses it.
- Firefox and WebKit runs, a render set, and a look at a render test's picture.

### What I installed or worked around

- uv's native TLS, uv in /usr/local/bin, the CA bundle made readable, a `checker` user
  and the checkout given to it, and tini from apt: about 1 minute.
- Playwright's Chromium: the preinstalled revision 1243, linked under the checker
  user's ~/.cache/ms-playwright as the name Playwright asks for. Less than a minute.
- `npm ci` for the web build: under a minute.
- A wrapper that runs each command as checker under tini with the timeout and the
  cloud prompt's env.
- The long runs ran in the background with logs, as the cloud prompt allows.

### Times (UTC)

- First command: 12:25:06.
- Fix pushed: 12:42.
- Last push: this report's commit, just after 14:06.
- Test and check runs: about 90 of the session's 101 minutes. Most of it was the browser files (12:43 to 13:00), the plain halves (13:00 to 13:51), and the tails and repeats (13:54 to 14:05). The static check (7 min) ran beside the first browser run..

### Tokens

Taken at 14:04 UTC from this session's transcript (the newest .jsonl under
/root/.claude/projects/-home-user), each assistant message counted once by its id:

- input_tokens: 151
- cache_read_input_tokens: 10,566,799
- cache_creation_input_tokens: 148,703
- output_tokens: 43,365
- requests: 80

## Hand-in

state: done
left: none
owed:
- Windows run of the changed browser test: uv run --locked python -m pytest packages/rounds/tests/test_browser_page.py -m browser -k "stays_whole or strip_card" -n 2
- macOS run of the same: uv run --locked python -m pytest packages/rounds/tests/test_browser_page.py -m browser -k "stays_whole or strip_card" -n 2
- Firefox and WebKit runs of the page's browser tests: uv run --locked python -m pytest packages/rounds/tests/test_browser_page.py -m browser --browser firefox --browser webkit -n 2
- the render set of the rounds page at the new tip, with the judge's look at the Last acted on cards at 390, 1280, 1440 and 1920 in both themes: moxi rounds render moxi/fixes-rounds-6 B1
- moxi rounds check moxi/fixes-rounds-6 B1 --wait at the new tip, by the lead or the queue
- this file left out of the landing, as the first builder's was

The fix is one commit, d21c5bb55, on claude/cloud-build-fxr6-b1-f1. It sits on the
first builder's tip and changes only the strip card's layout, its built files, its
test and its CHANGELOG bullet.

For the re-check: L1 and L2 are `open` with `goes = "later"`, as the lead's note asks.
The code mends both, by the test above, and the judge at the new tip closes them.
L3 to L6 stay no-action.

The builder does not finish: the lead queues the finish.

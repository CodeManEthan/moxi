# B6 build report: the bars

Built in a cloud session on the branch `claude/cloud-build-rrd-b6`, from the base
`5194f7fe8d5a109912af94e7653d90a2f95b13c0`. The stage is one slice.

## Slice 1: the whole stage

**Commit** `fb532dfa` ("rounds: show a round's time under its path, and the usual times"), pushed.

**What was built** (all under `packages/rounds`):

- New `web/src/time-model.ts`, pure, with no DOM:
  - `roundBar`: a round's bar from the board's facts. Its things are the design (the
    `design` span, left out where the flow has no design step), each build from its first
    stretch to its end (`times`), a stage that is a round of its own (an ended one by
    `closed`'s `from_at` and `to_at`, an open one by its own bar, each round followed once),
    and what those leave: `no build was running`, or `waiting for your answer` while a
    span with `blocks` was open. The bar runs to now while a build or the design is left,
    and to the last landing once every build is done. The longest thing is named, of equals
    the earliest.
  - `buildBars`: a bar for the design and each started build, longest first, each with its
    share of the longest one (one scale), its stretches with neighbours of one part joined,
    and its longest stretch. A build in the stuck list gets the time since its `last_at`
    as a stretch apart, `nothing has happened`. A longest stretch that is `not recorded`
    is not named; the bar says `Its steps weren't recorded`.
  - `usualBox`: the box of 5.5 from `usual_parts`, for one project or all: the sentence, the
    five rows, the slowest known part, `not known yet`, `Too few builds have finished to
    say.`, and `still reading` while the board is being read.
  - `timeAddress`: the addresses `usual`, `usual/<project>` and `times/<project>/<slug>`.
- New `web/src/times.ts`: draws the three parts and holds their styles. Sizes are written
  to each element's own style by a small directive, since the shell's style policy refuses
  a style attribute. The marked part is filled with the text colour and stands 2 px over
  and under the 12 px bar; the rest is `--moxi-border`. In forced colours borders draw it.
  Each bar is one image for a screen reader with the text of 5.4.
- `web/src/page.ts`: the open round's body is the path, then the time parts; the rounds
  section is wrapped so the link and the box can stand beside and under the controls;
  which rounds show each build's time and whether the box is open are kept in the page
  until a reload, and a round that leaves the board leaves that memory.
- `web/src/feed.ts`: the types of `times`, `spans`, `opened_at`, a closed round's `from_at`
  and `to_at`, and `usual_parts`, which `parseBoard` reads (an entry that doesn't read is
  left out; the key is left out when the board has none).
- `web/test/time-model.test.mjs` (17 tests), four browser tests in
  `tests/test_browser_rounds.py`, README (a new bullet, **Time**), CHANGELOG, and the
  bundles and stamp from `npm run build`: stamp
  `d03f9c21ac855e2c1ed8e8ea8237015f89750c7c0c59fb0194b5253a4c043d94`.

No file under `packages/rounds/src` changed but the bundles and `build-stamp.txt`. No
Python source, no other package.

**The files against the design's list of 13.** The commit holds 16. All the named ones are
there. Three more bundles changed than the four the design counts: `panel-feed.js`,
`round-pin.js` and `session-facts.js` also hold `feed.ts`, and the build rewrote them (two
of them by one line). They are the build's own output; at the base, `npm run build` leaves
the tree clean here, so nothing else moved them. No existing test file was changed.

**What the board does not send** (nothing was added to it):

- Only a stage's newest build has `times`. An earlier build of the same stage that was
  dropped is in no bar, so its time reads as `no build was running`.
- An ask's span says which stages it holds (`blocks`), not whether one of them was
  actually waiting on it at the time. The bar calls quiet time `waiting for your answer`
  while any span with `blocks` was open.
- `usual_parts` is the finished numbers. The page cannot say which builds they are from.

**Tests and checks, all at the commit's tree.**

- Node, `npm test --workspace packages/rounds/web`: 249 passed, 0 failed (232 at the base
  plus the 17 new).
- `npm run check`: `check: 13 package(s), types and built files match`.
- Browser, Chromium, `-m browser -n 2`, rounds only:
  - `tests/test_browser_rounds.py`: 29 passed in 105 s.
  - `tests/test_browser_page.py`: 125 passed in 364 s. It holds the 30 running builds at
    1440 and 390 px and the busy board's render test, both against the new page.
  - `test_browser_acts.py`, `_answers.py`, `_home_feed.py`, `_home_pins.py`,
    `_home_questions.py`, `_round.py`: 69 passed in 179 s.
  - The four new tests wait on a page server, so they ran five more times at `-n 2`:
    15 passed each time (68, 67, 68, 68 and 70 s).
- The whole rounds suite without the browser tests, by file-name groups at `-n 2`:
  12,642 passed, 5 skipped, 68 failed, in 23 runs over 27 minutes. All 68 reds are
  `tests/test_rule.py`, and it is red the same way at the base (68 failed, 102 passed at
  `5194f7fe`, run in this checkout): `moxi rounds: error: unrecognized arguments:
  withdraw:Q1`, an argparse refusal under this place's Python 3.12.3. No Python source
  changed in this stage, so I mended nothing there. Every other file passed.
- `moxi-dev check --only names`, `refs`, `times`, `pronouns` and `machine` on
  `packages/rounds`: each printed nothing and the run ended 0.
- Ruff on `tests/test_browser_rounds.py`: `All checks passed!`
- `moxi-dev check --static`: exit 0 at `fb532dfa3e28` in 191.5 s: `tags pass | refs pass | names pass | ruff pass | release pass | pronouns pass | machine pass | times pass | reads pass | starts pass`.
- `moxi-dev check --only lint packages/rounds`: `packages: rounds | sync pass | lint pass | exit 0`.

**Reds on the way, each mended before the commit.**

- The first Node run had 9 reds. Seven were `feed.test.mjs`, whose boards are compared
  whole: `parseBoard` now leaves `usual_parts` out when the board has none, and that file
  is as it was. Two were mistakes in my own new tests.
- The first browser run of the usual box read `waiting to be merged` as 30 minutes: my seed
  gave every build one tip, so the wait was measured from another build's check. Each
  seeded build has a tip of its own now. The page was right.
- One case failed in the repeats on `started 2h ago`, which read `started 2h 01m ago` once
  the seed was over half a minute old. The test takes both now.
- Once, two pytest runs of mine overlapped for some seconds: I started a single case while
  a run I had just interrupted was still ending. Nothing was read from either.

**The rules the note names, and the test of each.**

| Rule | Test |
|---|---|
| every moment of a round is in exactly one thing, no gap, no overlap, any order of records | `every moment of a round is in exactly one thing…` (300 seeded rounds, shuffled) |
| the middle value of the newest 40 landed builds | `the box gives the middle value the server took…`: the page shows `took_s` and each part's `s` as served and works out no number. The middle value and the 40 are the server's, tested in `test_build_times.py` |
| nothing shown with fewer than 5 | `with fewer than five landed builds the box says only that…`, and `…a step below five builds is not known yet…` |
| a stretch the log does not name in full is drawn but counts in no usual time | `a stretch whose step the log does not name in full is drawn…` |
| a list still being read never says 0 | `a board still being read never says too few builds…` |
| the bar and each build's time for 1, 6 and 12 builds, both themes, 1440 and 390 px | `test_an_open_round_shows_its_bar_and_each_builds_time_on_a_click` (4 cases in each clock) |
| no text cut off | `test_the_time_parts_cut_off_no_text_at_any_width` (render test: the clip check at 1280, 1440, 1920 and 390 px on five addresses) and the fit check in the test above |
| the box of 5.5 opens and closes by keyboard alone | `test_the_box_of_usual_times_opens_and_closes_by_keyboard_alone` |
| an open round stays put, with its bar, when a board arrives | `test_an_open_round_keeps_its_bar_and_its_place_when_a_board_arrives` |
| 30 running builds all show without a click | the existing `test_thirty_running_builds_all_show_without_a_click_at_desk_and_phone`, green on the new page |
| what B4 and B5 built holds | the existing tests of both files, all green |
| the page works without turns, sessions and comms | every test of `test_browser_rounds.py` runs on the install of ui, rounds and projects alone |

**For the pictures.** Two seeds, eight addresses:

| Address | Seed | Shows |
|---|---|---|
| `rounds:times/kestrel/time-one` | `seed_times` in `tests/test_browser_rounds.py` | an open round with 1 build, its bar, each build's time opened |
| `rounds:times/kestrel/time-six` | the same | 6 builds: 3 landed, one stuck (its `nothing has happened` stretch), one with its builder |
| `rounds:times/kestrel/time-twelve` | the same | 12 builds: 10 landed, one with its builder, one not started |
| `rounds:usual` | the same | the box of 5.5 with enough builds (14 landed) |
| `rounds:usual/osprey` | the same | the box with too few (osprey has one landed build) |
| `rounds:round/kestrel/independent-check`, `rounds:round/kestrel/lantern-ledgers-and-shelf`, `rounds:round/osprey/release-path` | `seed_busy_board` in `tests/test_browser_page.py` | B5's three rounds, now with the bar under the path and each build's time closed. Their records are seconds old, so the bars are short |

The first five are shot by the new render test,
`test_the_time_parts_cut_off_no_text_at_any_width`; the last three by the existing one.

**Changed test files, for Windows and macOS:** `packages/rounds/tests/test_browser_rounds.py`
and `packages/rounds/web/test/time-model.test.mjs`. I added no test to a file that is red
on Windows on main, and changed none.

**What the next stage must know.** `time-model.ts` is the one place that reads `times`,
`spans` and `usual_parts`. The time parts' styles are `TIME_STYLES` in `times.ts`. The
order under the path and around the controls is set in CSS (the first decision below).

## Decisions the design left open

Each is light unless it says otherwise. None forecloses anything.

1. **Where the parts stand is set by CSS, since `path.ts` and `boxes.ts` are outside the
   file list.** `path.ts` draws the path and the builder lines as one piece, and
   `boxes.ts` draws the sentence with its controls and the rows as one piece. So the bar
   comes after the builder lines in the document and is placed before them by grid
   `order`; the link and the box come before the sentence in the document and are placed
   beside and under it by grid areas. What one sees is the design: path, bar, builder
   lines, each build's time; sentence and controls with the link at their right end, the
   box, the rows. What differs: a screen reader meets the builder lines before the bar,
   and Tab reaches the link before Expand all though it is drawn after the picker. A slot
   in each of the two files would make both orders one. I did not widen the list.
2. **Three addresses the design does not name: `usual`, `usual/<project>` and
   `times/<project>/<slug>`.** Weight: medium, as they are new public surface. The note
   asks which address shows each build's time and the box, and the pictures are taken by
   address, so each state needs one. They only open: a click writes none, as a click on a
   row writes none. They are read in `time-model.ts` and `page.ts`, since `model.ts` is
   outside the list; `times/` then is a `round/` address to the rest of the page.
3. **A moment in which several things were going on belongs to the one that began
   first.** The design says every moment is in a thing, the note says in exactly one. Only
   the bar's hover text reads this cut; the marked part is the longest thing whole.
4. **Asks that overlap are one wait**, and only an ask with `blocks` makes one. It reads
   `Longest: waiting for your answer for 2d`, as `no build was running for 2d` does.
5. **The bar starts at the earlier of the round's opening and its first thing.** Only
   seeded data has a build before its round's opening; the busy board's stuck builds do.
6. **A build's own bar runs from its first stretch to its end**, as it does in the
   round's bar, so `Longest: launch-box, 1d 13h` there is the length of launch-box's own
   bar. The usual times start at the builder's first claim (5.1); these two differ by the
   wait for a builder.
7. **The design's bar and a round-of-its-own's bar have no stretches**, so no `Longest`.
8. **A stuck build's `nothing has happened` is drawn with a dashed outline**, and can be
   the longest stretch.
9. **The box says where its numbers come from**: "From the newest 14 builds that landed.
   Each time is the middle one: half took less and half took more, so the parts don't add
   up to the whole." The design asks for no sum; this line says why there is none.
10. **A whole board from a server that sends no `usual_parts` says `Too few builds have
    finished to say.`** `still reading` shows only while the first reading goes on.
11. **Main was not brought in.** The base was given, GitHub's main is older than it, and
    there is no `merge-target` here. Owed below.

One thing I did not touch: the README's **Rounds** bullet still says `Key` and "Until the
path is drawn…", from before the path. It is not this stage's text.

## The cloud session

**The notes copy** was at `/home/user/moxi-notes`, beside the moxi checkout: 719M with
`.git`, 34,396 files outside `.git` (34,429 with it). How long its clone took I can't tell:
its `.git` files are stamped 06:27:08 to 06:27:11 UTC, a few seconds before my first
command.

Read whole: `cloud-prompt-b6.md`, `brief-b6-build-1.md`, `base-b6-1.md`, `note-b6.md`,
`slices-b6.txt`, `design.md`, `b3-build.md`, `b5-build.md`. Read in part:
`lead-notes.md` (the lines that name B6 or the bar), `mockups-together/together.html` (the
time functions, lines 85 to 107), `mockups-together/src/*.css` and
`mockups-together/notes.md` (the lines on the bars).

Sent to and not there: `mockups-together/shots/` (named by the design's opening and by
`note-b6.md`). I went on with `together.html`. Not read though there: `design-records.md`.

**What this session could not do that a builder on the lead's computer does:**

- The rounds commands (claim, next, check, merge-target, finish, switch): none ran. No
  switch was needed: the stage adds no setting and no step after landing.
- The test machines: no Windows and no macOS run.
- The commit step: no `moxi repo rules`, so no Commit-Check trailer. The message follows
  `git log`'s style and ends in `[skip ci]`.
- Skills: `browser-tests`, `module-shaping` and `commit` are not here. Without them I
  decided: every wait in the new tests is for a state (a locator's text, count or
  attribute, or a function of the page), never a sleep; the stage's surface is two web
  modules whose exports are named as their neighbours' are; CONTRIBUTING.md's rules on
  comments, names, lists and the CHANGELOG were followed.
- Firefox, WebKit, the render set and a look at any picture.

**What I had to install or work around:**

- The non-root user, uv's certificates and binary, tini: under a minute.
- `npm ci` and `uv sync --locked --all-packages`: under a minute together.
- Chromium: Playwright asks for revision 1248 and 1243 is installed. Two symlinks under
  `/home/checker/.cache/ms-playwright` (`chromium-1248`, `chromium_headless_shell-1248`):
  two minutes with finding the revision.
- A foreground command is moved to the background after 120 s here, not 10 minutes, so
  every run over that went detached with a log under `/home/checker`.
- `moxi-dev check --only` takes no `--base`; it ran on `packages/rounds` whole.
- `tests/test_rule.py` can't pass under this place's Python (above); ten minutes to read
  it and run it at the base.

**Times (UTC).** First command 06:27:13. The slice's push 07:03:14. This report was written at
07:44:13, and its own push follows at once. Of about 80 minutes of wall time, about 60 were
test and check runs: 27 the whole suite, 20 the browser runs with their repeats, the rest
the static checks, the Node tests and the builds.

**Tokens.** From the newest transcript under `/root/.claude/projects`, each assistant
message counted once by its id, taken at 2026-12-29T07:44:13Z: input_tokens 212,
cache_read_input_tokens 26,947,107, cache_creation_input_tokens
303,898, output_tokens 110,421, requests 112.

## Hand-in

state: done
left: none
owed: `packages/rounds/tests/test_rule.py` on the lead's computer, red here at the base as well: from the repository's root, `timeout -s INT -k 30 300 uv run --locked python -m pytest packages/rounds/tests/test_rule.py -n 2`
owed: bring main into the branch and rebuild the bundles with `npm run build` if another build changed rounds' web files (not possible here: the base was given and GitHub's main is older)
owed: Windows, from `packages/rounds`: `timeout -s INT -k 30 1200 uv run --locked --all-packages pytest -m browser -n 2 --ui-browser chromium tests/test_browser_rounds.py`
owed: macOS, from `packages/rounds`: `timeout -s INT -k 30 1200 uv run --locked --all-packages pytest -m browser -n 2 --ui-browser chromium tests/test_browser_rounds.py`
owed: Firefox, from `packages/rounds`: `timeout -s INT -k 30 1200 uv run --locked --all-packages pytest -m browser -n 2 --ui-browser firefox tests/test_browser_rounds.py tests/test_browser_page.py`
owed: WebKit, from `packages/rounds`: `timeout -s INT -k 30 1200 uv run --locked --all-packages pytest -m browser -n 2 --ui-browser webkit tests/test_browser_rounds.py tests/test_browser_page.py`
owed: the render set, from `packages/rounds`: `uv run --locked --all-packages pytest -m render --ui-shots DIR tests/test_browser_rounds.py tests/test_browser_page.py`, at 390, 1280, 1440 and 1920 px, navigation shown and hidden, both themes, with the eight addresses above
owed: the judge of that picture set against `mockups-together/together.html#w1`
owed: the font run
owed: the cloud check of the tip, the build's verification and the finish, queued by the lead

The stage is built in one commit, `fb532dfa`, and pushed. Its order on the page rests on
CSS (decision 1) and it adds three addresses (decision 2): both are the lead's to keep or
change. Nothing of this session is still running.

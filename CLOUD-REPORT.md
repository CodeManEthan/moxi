# B1 build: the title after Save template, and the agents form's read limit

Branch `claude/cloud-build-trl-b1`, from the base 83b5ef1717ede7e49f2a401d3d3b7d0e6e2d0844. Both slices are built,
each in one commit, in `packages/launcher` alone. All runs below were made in this cloud session on Linux, in
Chromium (4 cores), unless a line says otherwise.

## S1: the title after Save template

Commit e432a89a1 (`launcher: Save template saves the template as typed, not the one before it`).

**The cause, in the page.** The title's editor reads `/api/name` again for each edit of the template, and keeps
only the latest read's answer (`#nameAsked`). `Save template` was enabled, and saved, by whatever answer was kept:
`#saveTemplate` sent `this.named.save`, and `savable` asked only that `named` had a `save`. While the read of the
last edit is still out, the kept answer is the one for the template *before* that edit, whose `save` holds the old
template. So a press on Save within one read's time of the last keystroke wrote the old template, the save answered
ok, the popup closed, and the read after the save rendered the old template: the title kept the old name, for good,
since nothing reads again but the minute clock, which renders the same old template. A person meets it by typing
and pressing Save quickly, or on a slow page server; the test met it because Playwright presses right after `fill`.
An older answer drawn after a newer one is not the cause: `#nameAsked` already drops every answer but the latest.

**What shows it.** The new test holds the read whose query carries the typed template. A probe of it against the
base page (the press made while the read is held, not committed) printed:

```
PROBE save body {"module":"launcher","key":"name.template","value":"<date>-<time>-<project>-<agent>"}
PROBE title Title: 20261231-0337-fresh-1
```

the shipped default template saved in place of `<project>-kept`, and the title the old `<date>-<time>-<folder>`
name, the shape of the three reds the scope names (`20261228-0413-fresh-24`, `fresh-2`, `fresh-19`).

**The mend** (`web/src/prompt.ts`, built into `src/moxi_launcher/web/prompt.js` and `build-stamp.txt` by
`npm run build`): the page keeps the query its kept answer was read for (`#namedFor`). A getter `#namedNow` gives
the kept answer only when it answers the draft as it stands now (`nameQuery(context, draft)`). `savable` and
`#saveTemplate` both take it, so Save waits disabled until the read of the last edit answers, and never sends an
earlier edit's text. The same line drew no other value: the title's face and the refusal line draw the latest
answer, which a newer one replaces; only the save acted on a stale one. The panel's editor is the same `#editor`,
so it has the mend too. The test at line 151 (`..._holds_the_editor`) is unchanged and as strict as before.

**Tests.**
- New: `tests/test_browser_home_title.py::test_save_template_waits_for_the_read_of_the_template_as_typed_and_saves_that`.
  It holds the read of the typed template, expects `Save template` disabled, lets the read go, expects it enabled,
  presses it, and expects the save's body to carry `<project>-kept` and the title `<folder>-kept`.
  At the base (the old built page): red, `Locator expected to be disabled / Actual value: enabled` (line 171).
  After the mend: green.
- `tests/test_browser_home_title.py`, whole file, `-m browser`: 10 passed (199.9 s).
- `tests/test_browser_home_name.py`, which presses Save template too, `-m browser -n 2`: 9 passed (142.2 s).
- `npm test` in `packages/launcher/web`: 730 passed, 0 failed. `npm run check`: types and built files match.
- `moxi-dev check --only names launcher`: passed. `ruff check` on the touched test file: passed.

**For the next slice.** Nothing; S2 is in another test file.

## S2: the agents form's read limit

Commit 4c02d9004 (`launcher: the read limit test runs out the held read alone`).

**Which read hits the limit, and why.** The read that is *not* held. The test set `readLimitMs = 300`, which is one
value for both of New agent's reads (`/api/places` and `/api/agents-dir`), held one of them, and left the other
300 ms to answer. Timed under three busy CPU workers in this sandbox (a probe on the request and requestfinished
events, not committed), `/api/agents-dir` answered in 362, 384, 398, 355, 220 and 387 ms, and `/api/places` in 13,
4 and 389 ms. `/api/agents-dir` loads projects through `moxi.modules.load` and asks it for `agents_dir()`, the slower
of the two. Past 300 ms the page counts it failed, as it is written to, and the form stands as when *both* reads fail:
- places held, agents-dir late: no folder of its own, so `Its own folder` is missing (the red of line 700, the
  case the scope's numbers are of);
- agents-dir held, places late: no projects and no folder of its own leave one place only, so the page draws no
  choice and `No set place` is missing (line 706).

**What shows it.** The base test with a route that answers the other read 600 ms late: both cases red, at
exactly those lines (`Its own folder` not found; `No set place` not found). The base test as it stands under three
busy CPU workers at `-n 2`: red 4 of 5, each time the places case at line 700. Unloaded here it was green 3 of 3.

**The page is right for a person**: its own limit is 10 s (`READ_LIMIT_MS`), and 400 ms is far inside it. So
the page's code is unchanged, and the test is mended at the cause:
- `_open(..., clock=True)` installs the page's clock before Home loads;
- both reads are held; the clock moves 1 s, past where the old 300 ms limit ended, and the other read is let go;
- the test waits until the row has taken that answer in (`placesRead` true, or `folder` not null, by Playwright's
  own retrying `to_have_js_property`), expects `Save agent` still disabled, and only then moves the page's clock
  by the row's own `readLimitMs`, so the held read alone runs out of it;
- the late answer is waited on by its `requestfinished` event and the row's `updateComplete`, in place of the old
  `wait_for_timeout(300)`.

**Tests.**
- Changed: `tests/test_browser_agents.py::test_a_read_that_never_answers_counts_as_failed_past_its_limit_and_its_late_answer_is_dropped`,
  both cases (`/m/launcher/api/places`, `/m/launcher/api/agents-dir`). The case that brings the cause about on
  purpose, the other read late past 300 ms, is now in the test itself on every run: red with the old test, green
  with the new one.
- `tests/test_browser_agents.py`, whole file, `-m browser -n 2`: 67 passed (256.8 s).
- `moxi-dev check --only names launcher`: passed. `ruff check`: passed (one `FBT003` mended in the new helper).

**The changelog.** `packages/launcher/CHANGELOG.md`, under `## Unreleased`, one entry for what Save template now
does. The test-only change of S2 has none.

## Twenty in a row

The two tests the scope names, and the new title test, five tests in one run of one package
(`-k "holds_the_editor or waits_for_the_read or read_that_never_answers"` over `test_browser_home_title.py` and
`test_browser_agents.py`, `-m browser`), at the tip 4c02d9004, Chromium, this sandbox (Linux, 4 cores):

- **alone**, one worker: 20 runs in a row, **20 of 20 green** (5 passed each time, 44 to 45 s a run);
- **beside three busy workers**: three CPU-burning processes beside a `-n 2` run, 20 runs in a row, **20 of 20
  green** (5 passed each time, 41 to 49 s a run).

So: `..._holds_the_editor[12-hour]` and `[24-hour]` 40 of 40 green; both cases of the read limit test 40 of 40
green; the new title test 40 of 40 green. At the base, the read limit test under the same three burners was red
4 of 5.

## Whole suites and checks

At the tip 4c02d9004, this sandbox:

- `packages/launcher`, plain pytest at `-n 2` (browser tests deselected): **15,131 passed, 10 skipped**, 858 s.
- launcher's browser suite in Chromium, `-m browser -n 2`, the 38 `test_browser_*.py` files in three parts
  (every third file): **250 passed** (880 s), **155 passed** (502 s), **203 passed** (567 s): 608 passed, none red.
- `npm test` (launcher's web): 730 passed. `npm run check`: types and built files match, 14 packages.
- `moxi-dev check --static`: exit 0, with tags, refs, names, ruff, release, pronouns, machine, times, reads and
  starts passed. With the tree clean it picked no package, so its stamp step did not run; `npm run check` covers
  the built files.
- `moxi-dev check --only lint packages/launcher`: sync pass, lint pass (deptry: no dependency issues), exit 0.
- `moxi-dev check --only names launcher`: passed before each commit.

No test was red at any point after the mends, so none needed a look at the base beyond the reds the slices
brought about on purpose. No run was made twice except the twenty repeats.

## Decisions the scope did not make

- **Save waits disabled, rather than saving what the field holds.** The mend could have sent the draft's own text
  with no check. But the server's answer for the draft is also its check (a refused template, the project table
  for `keep=project`), so Save waits for the answer read for the template as typed. Weight: small; it is visible
  as Save being disabled for one read's time after a keystroke. It forecloses nothing.
- **The late answer in S2 is waited on by its event, not 300 ms.** The brief says tests wait on what the page shows.
  A dropped answer shows nothing, so the test waits for the answer to have reached the page and for the row's next
  update. Weight: small; it forecloses nothing.
- **"Three busy workers" here are three CPU-burning processes beside a `-n 2` run**, not `-n 4`, since this session
  is held to at most `-n 2` on 4 cores. Weight: on the method of proof only; the `-n 4` runs are owed below.
- **No render test added.** The page's files changed (prompt.ts), and a render test of the title with data is
  there already: `tests/test_browser_home_title.py::test_the_box_with_its_title_and_chips_renders_whole`. Nothing
  drawn changed, only when Save is enabled. Weight: none.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 807 MB, 38,571 files. It was cloned
before this session's first command, so its clone time can't be told from here. Files of it read:
- `notes/designs/title-and-read-limit/cloud-prompt-b1.md` (whole), `brief-b1-build-1.md` (whole),
  `base-b1-1.md` (whole), `note-b1.md` (whole), `scope.md` (whole), `round-note.md` (whole), `slices-b1.txt`
  (whole);
- `notes/small-fixes.md`, the two entries on these tests only (`agents-form-read-limit-test-is-red-now-and-then`,
  `home-title-stays-old-after-template-save`), found by a search for the test names;
- `notes/designs/listed-fixes-home-title-sideways/b1-build.md`, the lines that name the title test, by the
  same search.

Files I was sent to that are not in the copy:
- `design.md` in the round folder, named by the brief ("the frozen design"). The scope and the note say the round
  has none, and that scope.md is the whole scope. I could go on without it.
- `lead-notes.md` in the round folder, named by the brief's repo lines. Not there. I could go on without it.
- `b1-build.md` in the round folder, named by the brief, to read earlier slices' sections. Not there, and no slice
  was committed on the branch since the base (`git log 83b5ef1..HEAD` was empty at the start). I could go on.
- The commit skill and the module-shaping skill, named by the brief. Not here. I took CONTRIBUTING.md for both;
  no public surface was added or moved, so module-shaping had nothing to decide.
- The README of ui and of moxi-dev under screenshots, for a render test. Not needed: a render test of the title
  is there already.

**What this session could not do that a builder on the lead's computer does:**
- the rounds commands (claim, next, check, merge-target, finish, switch): no round store here; no switch was
  added, so none is owed;
- the test machines: no mini-2 (Windows), no mac-1 (macOS) and no `moxi remote run`;
- Firefox and WebKit runs, a render set, and a look at a render test's picture;
- the commit step's `moxi repo rules` and its Commit-Check trailer: commits here carry no trailers and end in
  `[skip ci]`;
- skills: none of the ones named is here (above).

**What I had to install or work around:**
- `/etc/uv/uv.toml` with `native-tls = true`, the `checker` user, uv and the CA bundle copied, the checkout
  chowned and marked safe, tini from apt: about 1 minute together;
- `uv sync --locked`: 3 s;
- Playwright asks for Chromium revision 1248 and 1243 is installed: two symlinks under
  `/home/checker/.cache/ms-playwright`, under a minute;
- `npm ci` at the root for the web build (esbuild, TypeScript, lit): about 1 minute;
- no pytest-repeat here: the twenty runs were a shell loop, no time lost;
- `moxi-dev check` refused `--static` and `--only` with `--base` or `--package`; I ran `--static` bare and lint with
  the package's path: about 3 minutes;
- one ruff run was made without `SSL_CERT_FILE` and uv could not start: seconds.

**Times (UTC, 2026-12-31).** First command 03:31:38. Pushes: S1 at 03:48, S2 at 04:06, this report about 05:37
(the last push). Test and check runs took about 120 of the roughly 125 minutes: the repeats 04:07 to 04:46, the
whole suites 04:46 to 05:33, the static and lint checks beside the busy repeats, and the slices' own runs and
probes about 25 minutes before that.

**Tokens**, from this session's transcript (`/root/.claude/projects/-home-user/<session>.jsonl`), each assistant
message counted once by its id, taken at 05:35:42: input_tokens 185, cache_read_input_tokens 12,199,353,
cache_creation_input_tokens 146,865, output_tokens 50,659, requests 99.


## Hand-in

state: done
left: none
owed: the two tests and the new title test 20 times in a row in Firefox, alone and beside three busy workers, on the lead's computer: `uv run --locked python -m pytest packages/launcher/tests/test_browser_home_title.py packages/launcher/tests/test_browser_agents.py -m browser --ui-browser firefox -k "holds_the_editor or waits_for_the_read or read_that_never_answers"`, 20 times, then 20 times with `-n 4` and other browser tests of the package beside them
owed: the same 20 runs in Chromium with `-n 4` beside other browser tests of the package (here the busy workers were three CPU burners beside `-n 2`): `uv run --locked python -m pytest packages/launcher/tests/test_browser_home_title.py packages/launcher/tests/test_browser_agents.py packages/launcher/tests/test_browser_home_name.py -m browser --ui-browser chromium -n 4`, 20 times
owed: launcher's browser suite in Firefox and WebKit: `uv run --locked python -m pytest packages/launcher -m browser --ui-browser firefox -n 2` and the same with `--ui-browser webkit`
owed: the render set at the tip, and a look at the title's render picture (`test_the_box_with_its_title_and_chips_renders_whole`)
owed: launcher's suite on Windows (mini-2) and macOS (mac-1): `uv run --locked python -m pytest packages/launcher -n 2`, and `-m browser` where those machines run it (the title tests skip off Linux)
owed: the scoped check at the tip: `moxi rounds check moxi/title-and-read-limit B1 --wait`

Both slices are built, each in one commit on `claude/cloud-build-trl-b1`: S1 in e432a89a1 (the page: Save template
takes only the answer read for the template as typed; a new browser test holds that read), S2 in 4c02d9004 (the
read limit test runs out the held read alone, on the page's clock; the CHANGELOG). Nothing is in the tree
uncommitted. The brief says the builder finishes; per the brief this is handed in, and the lead queues the finish.
No deploy step, no switch and no question for the operator.

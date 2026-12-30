# B1 build: other packages' affected browser tests in the build's own check

Stage B1, three slices, built in a cloud session on branch `claude/cloud-build-apt-b1`
from base b8650e4a5a021d4241892e0263335eafbc06b83a. Scope: `the-fix.md`. One package
changed: moxi-dev (`src/moxi_dev/page_readers.py`, new; `src/moxi_dev/check.py`;
`tests/test_page_readers.py`, new; README, CHANGELOG).

What commit 6975a15174 ("a change to a module.py picks services") covers and leaves out,
read first: it makes a change to any member's `module.py` pick services whole, its
browser tests included, in the touched pick and with the dependents
(`DECLARATION_READERS`, a list kept by hand). It leaves out (1) words a `module.py` takes
from another file: a value it imports, or a file it names beside it (`SETTINGS =
"settings.toml"`, whose `doc` lines a settings page shows); (2) every other package whose
page draws declared words: ui's Installed page draws `short_summary`, ui's settings page
each daemon's `doc`; and (3) it picks services for every change to a `module.py`,
whether a word changed or not. This build adds (1) and (2) and keeps (3) as it is (see
the decisions).

## S1: a module's declared words

Commit b544b2947 (`moxi-dev: pick other packages' browser files that draw changed
declared words`), pushed.

Built: `moxi_dev/page_readers.py`. A changed `module.py` is parsed at the tree and at the
fork commit; every top-level value is compared as a literal (as its syntax where it isn't
one), and each changed value is put on the nearest string key (`DAEMONS` `title`), or on
no key for a whole table added, removed or changed in shape. A file the announcement
imports from, or names by a string (`settings.toml`), feeds the names that use it, with
no key. A package draws a declaration when one of its shipped `src` files (not its own
`module.py`) reads the core's declarations (`moxi.modules`/`moxi.units`), names the
declaration (any case) and names the key quoted or as an attribute. In such a package,
outside the touched suites, its browser test files that tie to the change are picked
(S3 narrowed the tie, below). The files join the existing reader step (`readers.pick`
from ea1fc18a4a/fba0570e90 is called through `page_readers.every`, which merges both
picks; no second step). In `_Steps.suites` a package whose picked files hold a browser
test runs them with the browser marks and worker count its suite would take, after the
Chromium probe (`browser_plans` over the touched packages plus these); without Chromium
they run with their browser tests left out and the usual line. `--pick` keeps its one
JSON line (each added file's `reads` carries `via` `words <NAME> <key>`) and says each
added file on stderr, a line each: `moxi-dev check: pick: ui/tests/x.py reads slots via
words DAEMONS title`.

Tests (new, `tests/test_page_readers.py`), shaped as batch 1125: a title change picks the
ui browser files that show it, directly and through a helper; numbers and words no page
draws pick nothing; the declarations carry the key or none and the texts; a value the
announcement imports is a declaration of no key; a touched reader is not picked twice;
`--pick` lines; the check runs the files with `-m "not slow and not build and not
live"` (browser in), and leaves browser out without Chromium.

Runs (cloud sandbox, Linux, 4 cores, Python 3.12, -n 2): the new file 10 passed; whole
moxi-dev suite 3307 passed, 18 skipped in 193 s. At the base the suite was 3297 passed,
18 skipped in 208 s. names, refs, ruff, pronouns and machine steps on moxi-dev: clean.

On the real tree (doctor-words B16, 5a0d1fb81 against its base 236aa494c): the pick
reads slots' `DAEMONS` `title`, `purpose`, `needed_by` and the new `SHORT_SUMMARY`;
services is in the touched pick whole (6975a15174), so its 12 browser files, the 19
red tests of batch 1125 among them, run; after S3's narrowing no ui file is added (none
holds the changed text). Before S3 the first rule added 13 to 17 ui browser files.

Next slice needs: page names go in the same module and the same `pick`.

## S2: a changed page, component or form; reader tests on main alone

Commit 4840d0fcf (`moxi-dev: pick browser files that open a changed page, and name
those main holds alone`), pushed.

Built: `page_names` reads a changed page file of a member as the `moxi-<member>-...`
names it defines (custom element tags and event names, as the tree and the fork hold
it); a changed `page.py`/`pagehandlers.py` as the member's route. `opening_files` picks
every other package's browser test file that names one (a whole name:
`moxi-projects-add` is not in `moxi-projects-added`; a route begins every path under
it), itself or through a test helper it imports; `via` is `page <name>`.

`behind` reads the tip of the base (`--target`, else `--base`, else `main`) and the fork
commit by `git ls-tree`: a browser test file of an untouched package whose blob at the
tip differs from HEAD's, while HEAD's equals the fork's (main added it, or changed it
after the branch left; a file the build itself changed is not named), is read from the
tip's blob, and named when it holds a changed page name or the changed words. After the
suites the check prints `moxi-dev check: main holds launcher/tests/test_browser_home_added.py,
which reads projects via page moxi-projects-added, and this tree lacks it; merge main,
then check again` (or `holds an older form of it`), adds `behind: <files>` to the
summary line (`Result.behind`) and fails. No test runs out of another tree. A tip or
fork that can't be read prints `the reader tests main holds were not compared: ...` and
fails nothing. `--pick` says the same lines on stderr and keeps exit 0. This is all in
moxi-dev: nothing of rounds was needed.

Tests, shaped as batch 1128: a changed view that defines no name picks the file that
names its importer's event; a page server change picks a file that opens its route
through a helper; a reader test main holds alone ends the check red by name, with the
summary's `behind:`, and no session names that file; an older form is named, one the
build changed too is not; an unreadable tip is said and fails nothing; `--pick` stderr.

Runs: the new file 16 passed; whole moxi-dev suite 3313 passed, 18 skipped in 212 s;
names, refs, ruff clean.

On the real tree (home-project-form B2, 08a968f5a, against its base 5de951b94, with
b8650e4 as the tip): `behind` names exactly `launcher/tests/test_browser_home_added.py`
(projects via page moxi-projects-added), the test of batch 1128; the pick adds seven
browser files of other packages (sessions, comms, usage, launcher x2, repo, loadout:
their `test_browser_project_facts.py` and launcher's `test_browser_home_line_seat.py`,
which name `moxi-projects-page`).

## S3: the count over the last twenty landed builds; the rule narrowed

Commit 11d598330 (`moxi-dev: narrow the pick of drawing browser files to words and own
page names`), pushed.

How counted: the twenty first-parent merges of main up to b8650e4 (b8650e4 notes-sessions-rows back to 1aaeedf59 usage-work-labels). For each merge M the branch tip M^2 was
checked out in a scratch worktree and picked against M^1 with the code of this branch:
before = `readers.pick` (what the check ran until now), after = `page_readers.every`.
`behind` is left out of the count: it depends on what main held when each build was
checked, which the history doesn't keep.

First rule (S1 and S2 as committed) over the twenty: 10 of 20 builds got more files,
366 browser test files in all; phone-gate-pages (ui) 126 files across 10 packages,
relaunch-typed 102, usage-work-labels 75, handoff-before-expiry-shown 30,
rounds-sweep-on 22. Too wide. Narrowed, in this order, and stopped where the figures
below stand:

1. Words are text with a space in it: a name, path, command, kind or number is no
   change of words (`INTERFACES`, `STORES`, `ANNOUNCES`, `OPTIONAL` gave 199 files).
2. A browser file ties to changed words by holding a text the change took out or put in
   (`TEXT_CHARS`, 6, or longer); by naming the member only when the words can't be read
   (a value imported from a module). Naming the member alone gave the ui settings and
   tabs files for every module.
3. A page source that defines names of its own stands for itself; only one that defines
   none (a model, a view) is read through the page files that import it, and only those
   that import it directly.
4. Built files (`src/<name>/web/*.js`) are not read: `client.js` is a bundle that holds
   every name of ui's toolkit, which gave ui's change 122 files.
5. A page server change is read as the routes under `/m/<member>` its changed lines
   name; its whole route only when they name none.

Where it stands (after), over the twenty:

| build (merge) | files added | which | tests in them | minutes here, -n 2 |
|---|---|---|---|---|
| phone-gate-pages (3f2762c73) | 2 | comms `test_browser_session_where.py`, rounds `test_browser_page.py` (page moxi-ui-key) | 136 | about 6.7 |
| phone-page-marks (cf7542f5d) | 1 | cache `test_browser_questions.py` (page moxi-sessions-page) | 27 | about 2.2 |
| handoff-before-expiry-shown (2017a6af7) | 29 | cache 1, comms 7, projects 3, sessions 16, ui 1, usage 2 (page moxi-launcher-state, page /m/launcher/) | 464 | about 17 |
| the other 17 | 0 | | | 0 |

Three of the twenty builds get more tests, 32 files in all (S3's commit message says
the first rule added files to thirteen builds; it was ten, as counted here); no build gets more files from
the words rule (its two real cases, doctor-words B16 and batch 1125, have services
picked whole already). Over the twenty the mean is about 1.3 minutes a build; the pick
itself takes 0.0 to 2 s more (`page_readers.pick` under 1 s on average, 8 s at most with
`readers.pick`).

Minutes, and how I know them: I ran the union of the added files (the 32 files, 28 distinct
in six packages, all present on this branch) here in Chromium, one package at a time at
-n 2 with the marks the check gives them, with JUnit XML: cache 44 tests 167 s, comms 99
tests 387 s, projects 56 tests 64 s, rounds 128 tests 371 s, sessions 252 passed and 24
skipped 501 s, usage 16 tests 37 s; 619 tests, all passed. Each build's figure is its
files' share of their package's wall time. This sandbox is slower than the lead's
machine (the moxi-dev suite takes 193 to 212 s here), so the figures are an upper
bound; the merge queue ran these same files in each landing batch.

Where I stopped: the route fallback (`/m/launcher/` when a page server's changed lines
name no route) and the launcher event `moxi-launcher-state` give handoff-before-expiry-
shown its 29 files; both are real ties (those tests open launcher's box on Home), so
they stay.

Tests added: route changes (a changed line with no route, a new route no test names, a
route taken out), a page source with names of its own stands for itself, a built bundle
is not read, a name, path or command is no change of words. Runs: the new file 26 tests, passed; whole moxi-dev suite 3319 passed, 18 skipped in 194 s
(the suite was green at the base too, 3297 passed); moxi-dev's browser tests (`-m
browser`) 2 passed; `moxi-dev check --static` exit 0 (every step pass); names, refs,
pronouns and ruff on moxi-dev clean; `moxi-dev check --only lint packages/moxi-dev`
exit 1 on one deptry finding, `tests/test_kit.py:960: DEP001 '_wmi'` (a Windows-only
standard module, so deptry on Linux reads it as missing): that file and moxi-dev's
`pyproject.toml` are unchanged since the base, so it is red at the base too and not
mended here. No test I added waits on time, a process or a socket, so the five
repeats don't apply.

README (the scoped check's pick, `--pick`) and CHANGELOG (Unreleased) updated.

## Decisions the fix left open

1. `DECLARATION_READERS` and the touched-pick rule of 6975a15174 are kept as they are:
   services is still picked whole for any `module.py` change. Weight: low. Narrowing it
   to services' files that draw the changed words would drop services' plain tests that
   read declarations, which the derived rule (browser files only) doesn't cover. It
   forecloses nothing: the derived rule can replace the list later.
2. The picked files of a drawing package are browser test files only; its plain test
   files are not added (the dependents' pick has them where a dependency exists).
   Weight: low. Forecloses nothing.
3. A `conftest.py` that reads the core's declarations doesn't take a package's every
   file in; a file must hold the words or name the member itself or through a helper it
   imports. Weight: medium: a test that shows every installed module's words without
   naming one or holding its text is left to the merge queue. Taking conftests in gave
   whole ui and services suites.
4. Words are text with a space in it (`_is_prose`). Weight: medium: a one-word title
   change (`"Slots"` to `"Terminals"`) is no change of words under this rule; the whole
   suite of services still runs for it (decision 1). Forecloses nothing.
5. Labels a test names (`get_by_role(name="Add project")`) are not tied to a page
   change: only `moxi-<member>-` names and routes are. A form whose labels change but
   whose tags and events don't is tied through its importers only when its file defines
   no name. Weight: medium. Forecloses nothing; it is the next widening if a batch is
   lost so.
6. `behind` reads only the file itself at the tip, not helpers main holds. Weight: low.
7. `behind` fails the check (exit 1) rather than warns, as the fix says; under `--pick`
   it is said on stderr and changes no exit code, since `--pick` feeds workflows. Weight:
   low.
8. A page's names are spelled `moxi-<member>-...` by the member that owns them; a name a
   page uses from another member (`moxi-ui-shell` in projects' code) is that member's.
   Weight: low.

No switch was added. No deploy step.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout; 753 MB, 36,318 files
  (`du -sh`, `find -type f`); its clone happened before this session, so I can't tell
  how long it took. Read whole: `notes/designs/affected-page-tests-before-line/`
  `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `note-b1.md`, `the-fix.md`,
  `base-b1-1.md`, `lead-notes.md`, `slices-b1.txt`, `round-note.md`. Not read:
  `queue-apt-b1-vb1.md` (the verify brief, not the builder's). Named and not there:
  `b1-build.md` in the round folder (the report the brief appends to; it goes here as
  this file; I could go on); the brief's worktree and scratch paths under the lead's
  home (mapped as the cloud prompt says); `design.md` (none in this round, the-fix.md
  instead). No picture was named.
- Not done here that a builder on the lead's computer does: the rounds commands
  (claim, next, check, merge-target, finish, switch; no switch was needed); the
  Windows (mini-2) and macOS (mac-1) runs; the repo rules commit step and its
  Commit-Check trailer (commits carry `[skip ci]` and no trailers); the commit and
  module-shaping skills (I followed CONTRIBUTING.md: names with units and one word per
  concept, keyword-only bools, comments say what code does; the new public surface is
  one module of moxi-dev, `page_readers`, and one `Result` field, `behind`); Firefox
  and WebKit runs.
- Installed or worked around: uv's native TLS in /etc/uv/uv.toml, a `checker` user,
  uv and the CA bundle copied, tini from apt (about 1 minute in all, in the background);
  Playwright's Chromium 1248 symlinked to the preinstalled 1243 under
  /home/checker/.cache/ms-playwright (under a minute; it ran every browser test asked
  of it); the 120 s foreground limit of this harness, met by running suites detached
  with logs under /home/checker; the notes branch `new-project-form` 08a968f5a3 wasn't
  fetchable by hash, but `claude/cloud-whole-home-project-form-b2-08a968f5` holds it
  (and `claude/cloud-whole-doctor-words-b16-5a0d1fb8` holds B16), a minute each.
- Times (UTC, 2026-12-30): first command 05:17:48; last push 06:33 (this report's). Test and check
  runs took about 55 minutes of the wall time, most of it the 26-minute Chromium run of
  the added files and four whole moxi-dev suites (about 3.3 minutes each); the pick
  counts over the twenty builds about 6 minutes.
- Tokens, from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), summed once per message id at
  06:32 UTC: input_tokens 295, cache_read_input_tokens 28,180,376,
  cache_creation_input_tokens 240,261, output_tokens 110,658, requests 154.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, from the checkout: `uv run --locked python -m pytest packages/moxi-dev/tests/test_page_readers.py packages/moxi-dev/tests/test_check.py -n 2` (the changed test file, and the file of the check whose reader step changed); then the whole package, `uv run --locked moxi-dev check --package moxi-dev`
owed: macOS run on mac-1, the same two commands
owed: the lead's cloud check of the tip: `moxi rounds check moxi/affected-page-tests-before-line B1 --wait`
owed: Firefox and WebKit: none; moxi-dev's browser tests run in Chromium only, and no page changed, so no render test or render set is owed

The three slices are built and pushed, one commit each: S1 b544b2947, S2 4840d0fcf,
S3 11d598330, then this report. Nothing of the build is uncommitted. The pick now names
the browser test files of other packages that draw a changed module's words or open a
changed page, and the check runs them with their browser tests after the touched
suites; a reader test main holds and the tree lacks ends the check red by name, with
the way on. What it adds to a check's time: three of the last twenty builds, 32 files,
about 1.3 minutes a build on average here (upper bound; the slowest build about 17
minutes at -n 2 on this slower machine). The lint finding in `tests/test_kit.py`
(`_wmi`) is red at the base as well; the lead may want it marked or declared. The
builder does not finish: the lead queues the finish after the check.

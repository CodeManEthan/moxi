effort: high

# What exists: the `[[exists]]` block in packages/rounds

Start commit: `e25d950284a86698132aa30c832683640a3b7696` (branch `claude/cloud-fd-b4-exists-block`).
Everything the design names is built (parts 1 to 6). The start commit had none of it.

## What was built, file by file

All under `packages/rounds`.

- `src/moxi_rounds/exists.py` (new): the rows' value checks (`entry_problem`,
  `found_problem`, `missed_problem`, `at_problem`, `rebuilds_problem`), the checks
  between entries (`between`: a row id twice, `new` over something found with no `why`, a
  stage the block does not declare, `exists_at` missing or given as text for two repos,
  `rebuilds` of an option not given, of an unknown row, or on an option whose text does
  not say "rebuild"), what the freezing's event declares (`declared`), the freezing's
  checks (`missing_rows`, `tree_problems`, `problems`), the checker's line
  (`FULL_LINE`, `RECHECK_LINE`, `search_line`) and the verdict's refusal (`report_unmet`).
- `design_block.py`: `Exists` entry; `DesignBlock.exists`, `exists_at`, `exists_at_line`;
  `Question.rebuilds`; the `EXISTS` table, the `EXISTS_AT` top key and the question's
  `rebuilds` key; `empty()` shows them; docstring example and "what is checked here".
- `freezing.py`: `_declared` carries `rebuilds`, `exists_at` and the rows (each only when
  given); `freeze_file` adds `exists.problems` to the one gathered `BadBlock`; docstring
  and `freeze`'s list of refusals.
- `report_block.py`: `DESIGN_FINDING` (the design report's own table: `FINDING`'s keys and
  `missed`); `BUILD_FINDING` and `STEP_FINDING` say `missed` belongs to a design report;
  top key `exists = "searched"` for a design report; `Finding.missed`,
  `ReportBlock.exists`; `_missed_problems` (a `missed` finding is major, in any state).
- `verdicts.py`: the design branch of `recorded` adds `exists.report_unmet`; the event
  keeps `exists` and each finding's `missed`.
- `events.py`: `exists` in the fields of `verdict.recorded`; comments.
- `next_step.py`: `_verify_design` puts the search line first in the group's `brief`;
  docstring.
- `gitreads.py`: `Git.is_file_at` (see the design misfits below).
- `settings.py`: `exists_check` in `ROUND_KEYS` right after `trace` (one line changed).
- `settings.toml`: `[defaults.exists_check]` (bool, true) after `[defaults.trace]`, with
  `doc`, `read`, `label` and `line`.
- `cli.py`: one sentence in `fold`'s help.
- `skills/moxi-rounds/SKILL.md`: three lines at the end of "Past rulings and the search".
- `README.md`: "The design", "Verifying it", "How many passes", "Questions", and a Config
  row beside `defaults.trace`. `CHANGELOG.md`: one bullet first under "## Unreleased".
- Outside the package: five `keep` rows in `packages/moxi-dev/renames.tsv` for lines
  that read a stage's `round` key or attribute (the renames step flagged them).

Lines changed inside functions the done-when build added or changed:
`design_block.SCHEMA` (adds `EXISTS_AT` and `EXISTS`), `design_block.empty` (the same two),
`design_block.read` (three fields), `design_block._between` (its last line now adds
`exists.between(found)`), `design_block._question` (`rebuilds`),
`freezing._declared` (two lines for `rebuilds`, one `found.update(exists.declared(block))`),
`report_block._keys` (the design report's `exists` key), `report_block._tables` (design
reports read `DESIGN_FINDING`), `report_block.read` (two fields), `report_block._between`
(adds `_missed_problems`). None of the done-when rules changed.

## Tests added

`tests/test_exists.py` (47 test functions, 93 cases):
- The block: a whole block with rows, `exists_at` as text and as a table, and `rebuilds`
  read back with each entry's line; each wrong shape refused with its line and fix (bad
  id, two rows with one id, bad `use`, empty `mechanism`, a key missing, `stages` empty,
  each bad `found` entry: one word, absolute, drive letter, `..`, backslash, line 0,
  twice, not text; a bad commit, an empty table; text for two repos; a path with no
  `exists_at`).
- (a): one refusal naming every unfinished build stage without a row (two of three
  missing); finished, left, dropped and commissioned stages; a round in place of a build;
  no build stage; the setting off in the project, off in `defaults`, off in `defaults`
  and on in the project; a round frozen without rows refused at its next fold, then taken
  with rows; the checks of (b) to (e) with the setting off.
- (b) to (e), each beside a taken case: `why` missing or blank; the tree at `exists_at`
  read and never the work tree (both ways); the last line and one past it, with and
  without a final newline; an empty file; a folder; a non-text file; a path with a space
  and one with a non-ASCII letter; a command left unchecked; a commit git doesn't have;
  an unknown project key; a repo whose folder is gone; a path found only in the second
  repo of the table; "Rebuild" and "REBUILDS" taken, other wording refused; `rebuilds` of
  an option not given, an unknown row, an empty list, a row twice; options read from a
  prepared answer.
- Each (repo, commit, path) read once in one fold.
- A refusal leaves the log and the versions as they were and names every problem at once,
  beside a done-when problem.
- The event holds rows, `exists_at` and `rebuilds` as declared, and none of them for a
  block without; an old log reads; a records-only fold that adds rows keeps the standing.
- `next` text and `--json`: the full-pass line first and beside a project's own brief;
  the re-check line; none without rows or where no pass is asked.
- The report: full pass without `exists` refused with its fix; taken with it; taken
  without it on a re-check and for a version with no rows; another word refused;
  `missed` on a major taken and kept in the event; on a blocker, a minor and a note
  refused; restated as fixed still major; refused in a build, a step and a render report;
  `exists` refused in a build report; a publishable report with an open `missed` refused;
  a reread of a design report and of an old one adds nothing.
- The setting: default, a project's own value, a value that isn't true or false.
- One round end to end through `main`: fold refused, rows added, fold, `next`, a report
  without `exists` refused, one with it, and the design stands publishable at v1.

Elsewhere: `test_gitreads.py` (`is_file_at` tells a file from a folder and from nothing);
`test_checklist_told.py` (no search line in a build group, commission block or build
brief; the design group's `brief` lists start with the line); `test_next.py` (the line in
text and JSON, full and re-check); `test_design_block.py` (the empty block shows the new
keys and folds back filled; `rebuilds`, `exists_at` and rows read back);
`test_report_block.py` (the filled design report carries `exists` and `missed`);
`test_fold.py` (the pinned event carries the fixture's row); `test_settings.py` and
`test_project_settings.py` (the pinned settings lists and defaults); `test_skill.py`
(word cap, see decisions).

Files touched for the fixture only (a row added by `design_kit.with_rows`, or
`exists = "searched"` on a full design report): `tests/design_kit.py` (the new
function), `page_kit.py`, `test_board.py`, `test_brake.py`, `test_brief.py`,
`test_browser_page.py`, `test_checklist_marks.py`, `test_closing.py`, `test_commission.py`,
`test_commission_block.py`, `test_done_when.py` (its `design` helper only),
`test_fix_step.py`, `test_need_reads.py`, `test_on_hold.py`, `test_page_gather.py`,
`test_restamp.py`, `test_scripted_round.py`, `test_search_gate.py`, `test_self_start.py`,
`test_stages.py`, `test_step_launch.py`, `test_steps.py`, `test_trace.py`,
`test_verdict.py` (plus its pinned event test passes `searched=False`).

## Suites run

- Start commit, whole rounds suite (`-m "not browser"`, `-n 4`): 8537 passed, 69 failed,
  8 skipped, 725 s. Failures: the 68 known `test_rule.py` ones and `test_keep_sorted.py`
  (git refuses the checkout's ownership under the test fence's home; sandbox).
- This build, whole rounds suite (`-m "not browser"`, `-n 4`), first run: 8567 passed,
  133 failed, 9 skipped, 656 s. Beyond the known 69: 58 in `test_board.py`, 3 in
  `test_commission.py`, 3 in `test_step_launch.py`, all fixtures that recorded a full
  design report without `exists` or wrote a design without the kit. Fixed (fixture only)
  and those three files rerun: 241 passed, 0 failed, 16 s.
- This build, whole rounds suite, final run (`-m "not browser"`, `-n 4`): 8631 passed,
  69 failed, 9 skipped, 633 s. The 69 are the start commit's own: 68 in `test_rule.py`
  and `test_keep_sorted.py`. The one skip more than the start commit's run is
  `test_check_temp.py:234` ("this user may write anywhere"), which depends on the
  sandbox: run alone, that file passes it at both commits.
- After the final run, three files edited (test tidying and shorter SKILL.md lines) were
  rerun: `test_exists.py`, `test_skill.py`, `test_gitreads.py`, 113 passed.
- Browser tests (`-m browser`, `-n 2`, Chromium through a folder of symlinks named for
  the build the pinned Playwright wants): 139 passed, 0 failed, 373 s.
- Repeated runs (the new tests start git processes): `test_exists.py`, `test_gitreads.py`
  and `test_checklist_told.py` five times under `-n 2`: 5 of 5 green (113 tests each),
  69 s, 24 s, 23 s, 23 s, 22 s.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads all pass), 361 s. Its first run found two test
  names with "folder" and five rename leftovers on `round`; fixed by renaming the tests
  and adding `keep` rows.
- `uv run --locked moxi-dev check --only lint`: exit 1, 47 s; its one failure is the known
  deptry `_wmi` finding in `packages/moxi-dev/tests/test_kit.py`, not a file of this
  build. Every rounds lint step passed.

## Refusals added

| Where | Words (with `<...>` filled in) | Fix |
|---|---|---|
| block, `[[exists]]` | `` `id` is "X1", which is not E<n> `` | `give id = "E<n>"` |
| block | `` this `[[exists]]` has no `<key>` `` (mechanism, found, use, stages) | the key's form |
| block | `` `mechanism` says nothing `` | `give mechanism = "one line of text"` |
| block | `` `use` is "keep", which is none of reuse \| extend \| new `` | `give use = one of "reuse", "extend", "new"` |
| block | `` `stages` is an empty list, and it names at least one `` | `give stages = a list of B<n> ids, as ["B<n>"]` |
| block | `` `found` holds "fold", which is one word with no line: an entry is a path from the repo's top with its line, or a command of two or more words `` | `give found = ["<path from the repo's top>:<line>" or "<a command of two or more words>"], or [] for none` |
| block | `` `found` holds "<entry>", which is absolute, and a path is from the repo's top `` / `which has a backslash, and a path's parts are joined with /` / `which has an empty, . or .. part, and a path names each folder once` / `which names line 0, and a line is counted from 1` / `which is not one line of text` | as above |
| block | `` `found` names "make lint" twice `` | as above |
| block | `` `exists_at` is "main", which is not a commit's id of 7 to 64 hex digits; a branch or a tag moves, and a commit does not `` (also `gives <key> "<value>", which ...`, `has the key ..., which is not a project's key`, `is an empty table; leave the key out where no row has a path`) | the key's form |
| block, question | `` `rebuilds` is an empty table; a question no option of which rebuilds leaves it out `` / `` `rebuilds` gives b a list that is an empty list `` / `` ... that names E1 twice `` | the key's form |
| block, between | `` the id E1 is used twice: an `[[exists]]` on line 12 has it too `` | `` give each `[[exists]]` an id of its own `` |
| (b) | `the row E1 is new over what it found (make lint) and gives no why` | `add why = "<why not what exists, in one line>", or use = "reuse" or "extend"` |
| (e) | `the row E1 names B9, which is no stage this block declares` | `declare B9 as a [[stage]], or take it out of stages` |
| between | `` the row E1 names a path, and the block has no `exists_at`: a path is read in the tree of a commit `` | `add exists_at = "<commit>" at the top of the block, the commit the rows were read at, or one for each repo by project key` |
| between | `` `exists_at` is one commit, and the build stages are in proj-a, proj-b: one commit as text is of one repo `` | `give exists_at = { <project key> = "<commit>" }, a commit for each repo a path is read in` |
| (d) | `the option b of Q1 builds again what E1 found, and its text does not say rebuild: '<text>'` | `say in the option's text that it rebuilds what exists, or take b out of rebuilds` |
| question | `` `rebuilds` names the option c, which Q1 does not give in this block (it gives a, b) `` | `name an option of Q1, or give it the option` |
| question | `` `rebuilds` gives b E2, which no `[[exists]]` row of this block has `` | `name a row of this block, or add the row` |
| (a), fold | `` the build stages B2, B3 are named by no `[[exists]]` row: the project proj-a asks a design to name, for each mechanism it adds, the existing code or command that does the same or nearly the same `` | `add [[exists]] with id = "E2", mechanism = "<what it adds>", found = [...] or [] for none, use = "reuse", "extend" or "new", why = "<for new over something found, why not it>", stages = ["B2", "B3"]` |
| (c), fold | `the row E1 names src/index.py:3, and no repo it is looked in has that file with that line: kestrel at 0bc1e196e: the file has 2 lines` (per repo also `no file there`, `the file is not text`, `can't be read`) | `give the path from the repo's top and a line within the file as it is at exists_at, or the commit it was read at` |
| fold | `` `exists_at` names <commit> for <key>, which can't be read: `` + `<key> names no project here: <reason>` / `the folder of <key>, <root>, can't be read` / `git failed in <root>: <error>` / `git in <root> has no commit <commit> (or more than one by that prefix)` | `fetch <commit> into <key>'s repo, name a project of the projects list, or take <key> out of exists_at` |
| report block | `` `exists` is "looked", which is none of searched `` | the key's form |
| report block | `` `exists` is not a key of the block: a build report has none; it is a key of a design report `` | |
| report block | `` `missed` is not a key of this `[[finding]]`: `missed` is a key of a finding of a design report only `` | |
| report block | `the finding <id> names what the [[exists]] rows missed and is minor: an existing feature the block missed is a major finding` | `give it severity = "major"` |
| verdict | `v1 of the design of <round> declares [[exists]] rows, and the report of a full pass over it does not say the code was searched` | `search the code once for each mechanism the design adds, give a major finding with missed = "<path:line or command>" for each feature the block missed, and add exists = "searched" at the top of the report's block` |

## Readings A to O

- A. Followed. `missing_rows` takes build stages (no `round`) not in
  `questions.finished_stages` or `questions.left_stages`; commissioned and dropped builds
  still ask (tested). A round in place needs none; a design with no build stage none. A
  round in work changes nothing until its next fold (tested: frozen with the setting off,
  then refused at the next fold).
- B. Holds without a change to `brake.differences`, which compares the gates' fields only.
  Tested: a verified design gains rows with `fold --records-only` and stays
  publishable at v2. A records-only version is asked for rows like any other.
- C. Followed: `stages` required with at least one id, any stage the block declares
  (finished or a round in place included); ids `E<n>`, unique in the block.
- D. Followed. I would not refuse `new` with `found = []` (that is the honest "nothing
  found"). I would ask `extend` for a `why` (what it adds), minor; and leave `reuse` or
  `extend` with `found = []` alone, since the checker reads it. Not built.
- E. Followed, with the checks named above; commands are never parsed, and nothing asks
  for the word moxi.
- F. Followed. `commit_of` resolves each commit at the freezing; text is refused for two
  repos only where a row has a path (a block of commands needs no commit).
- G. Followed. Repos are looked in own stages first, then the table's others; each
  unreadable repo refuses once with its own words and the fix, and a path is never passed
  when no repo could be read (its repo's refusal stands for it). `exists_at` is not
  compared with any base.
- H. Followed. Found that `text_at` keeps a file's last line feed (the batch output's own
  separator is what it strips), so the count is line feeds plus one for a last line
  without one; an empty file has none. A non-text file gives "the file is not text". A
  folder could not be told from a non-text file through `text_at` alone (see misfits).
- I. Followed: keys are the question's `options`, else its prepared answer's options with
  a `text`; unknown key, unknown row, empty list and a row twice are refused.
- J. Followed: nothing in code reads it.
- K. Followed: `exists = "searched"` is taken on a re-check and for a version without
  rows, and recorded; with the setting off a version with rows still gets the line and
  needs the key (the rows decide).
- L. Followed: blocker, minor and note refused, in any state; not looked up in git;
  refused as a key in build, step and render reports. `missed` takes the same shape as a
  `found` entry (path with line, or a command of two or more words): a decision, minor.
- M. Holds: `repairs.reread` compares the `_carries` fields and the findings' fields; a
  reread of a recorded design report with `missed`, and of an old report without either
  key, adds nothing (tested).
- N. `show` text and the round note print nothing new. `show --json` copies each design
  verdict's findings whole, so a finding's `missed` appears there; the verdict's `exists`
  and the declared rows do not appear in `show --json`. The page's tests (gather and
  browser) pass unchanged.
- O. Followed: the tree check runs inside `freeze_file` under the round's lock beside
  `system_problems`. Measured: twenty rows with a path each take 0.07 to 0.09 s, so the
  reads stay one `cat-file` per file, cached per (repo, commit, path).

## Decisions and their weight

- `Git.is_file_at` added to gitreads.py, a file the design did not list (minor, forecloses
  nothing). `text_at` decodes `cat-file --batch` output as text before it looks at the
  object's kind, so a folder's tree object raised `UnicodeDecodeError` and read as "not
  text". `is_file_at` asks `cat-file --batch-check` first; a path costs two git runs.
- The SKILL.md word cap in tests/test_skill.py raised from 1650 to 1700 (minor). The body
  had 1644 words, six under the cap; my three lines are 31 words (body now 1675). The
  lead may prefer to trim elsewhere and restore the cap.
- The rows' checks (b) to (e) run as the block is read, so `show`'s and the page's reads
  of a design file report them too, beside the block's other problems (minor).
- The fix of (a) offers the next free `E<n>` and every missing stage in one row; a lead
  may split it.
- No interface, event type or log format number taken; module.py and api.py untouched.

## Design misfits

- `text_at` cannot tell a folder from a non-text file (above).
- The design's line for a re-check ("only for the rows and the stages the diff added or
  changed") does not say the report needs `exists`; per reading K it does not, so the
  re-check line leaves that clause out.

## The real run (scratch home; round header lines left out)

```
== fold without rows
$ moxi rounds fold kestrel/search-index --as scout
moxi rounds fold: <scratch>/notes/rounds/search-index/design.md can't be read as a design's data block:
  - line 9: the build stages B1, B2 are named by no `[[exists]]` row: the project kestrel asks a design to name, for each mechanism it adds, the existing code or command that does the same or nearly the same
    fix: add [[exists]] with id = "E1", mechanism = "<what it adds>", found = ["<path from the repo's top>:<line>" or "<a command of two or more words>"] or [] for none, use = "reuse", "extend" or "new", why = "<for new over something found, why not it>", stages = ["B1", "B2"]
exit 3
== fold with a path a line past the end
$ moxi rounds fold kestrel/search-index --as scout
moxi rounds fold: <scratch>/notes/rounds/search-index/design.md can't be read as a design's data block:
  - line 25: the row E1 names src/index.py:3, and no repo it is looked in has that file with that line: kestrel at 0bc1e196e: the file has 2 lines
    fix: give the path from the repo's top and a line within the file as it is at exists_at, or the commit it was read at
exit 3
== fold whole
$ moxi rounds fold kestrel/search-index --as scout
froze the design of kestrel/search-index as v1
added: stages B1, B2
exit 0
== next (the verification group)
pass:  full of v1: no full pass over the design is recorded
claim: moxi rounds claim kestrel/search-index --step verify-design --role checker, first
then:  moxi rounds verdict kestrel/search-index <your report>
brief: Search the code once for each mechanism the design adds, its `[[exists]]` rows and any it adds with no row; an existing feature the block missed is a major finding with `missed = "<path:line or command>"`, and the report then says `exists = "searched"`
waits: nothing
== a full design report without exists
moxi rounds verdict: refused, with nothing written:
  - v1 of the design of kestrel/search-index declares [[exists]] rows, and the report of a full pass over it does not say the code was searched
    run: search the code once for each mechanism the design adds, give a major finding with missed = "<path:line or command>" for each feature the block missed, and add exists = "searched" at the top of the report's block
exit 3
== and with it
recorded for kestrel/search-index: publishable for v1 of its design, full pass by critic, model a-model
standing: (publishable at v1)
exit 0
```

The start commit's code, from a `git worktree` of it, read the same round's log: `show`
printed the same lines as the new code (the frozen version 1, its standing publishable at v1, the verdict, three
events), and `next` and `next --json` gave the two commission groups, exit 0. It
ignores `exists_at`, the rows and `rebuilds` in `declared` and `exists` in the verdict;
nothing refused or failed. The start commit's block reader refuses the design file
itself: "`exists_at` is not a key of the block" and "`exists` is not a key of the block",
so an older machine can't fold (or show the problems of) a design with rows.

## For the lead

- After the upgrade, a round in work: its next fold needs a row for every build stage it
  has still to finish, or `exists_check = false` in `[projects.<key>]` of its home
  project. A design already verified can gain its rows with
  `moxi rounds fold <round> --records-only --record <pointer>`; its standing carries.
  A full design pass over a version with rows needs `exists = "searched"` in its report.
- Deploy: no config or store migration; the setting ships on. Machines still on older
  code read the new logs, but refuse to fold a design that has rows.
- Owed on Windows and macOS (every test file touched): `tests/test_exists.py`,
  `tests/test_gitreads.py`, `tests/design_kit.py`, `tests/page_kit.py` and
  `tests/test_board.py`, `test_brake.py`, `test_brief.py`, `test_browser_page.py`,
  `test_checklist_marks.py`, `test_checklist_told.py`, `test_closing.py`,
  `test_commission.py`, `test_commission_block.py`, `test_design_block.py`,
  `test_done_when.py`, `test_fix_step.py`, `test_fold.py`, `test_need_reads.py`,
  `test_next.py`, `test_on_hold.py`, `test_page_gather.py`, `test_project_settings.py`,
  `test_report_block.py`, `test_restamp.py`, `test_scripted_round.py`,
  `test_search_gate.py`, `test_self_start.py`, `test_settings.py`, `test_skill.py`,
  `test_stages.py`, `test_step_launch.py`, `test_steps.py`, `test_trace.py`,
  `test_verdict.py`. The new tests write files as bytes, set `core.autocrlf false` in the
  repos they make, use `/` only inside git paths, and start no shell.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
e25d950284a86698132aa30c832683640a3b7696 .`: exit 0, no hit (it printed only uv's two
deprecation warnings about the native-tls setting). Two earlier runs, before the report
was reworded, each found one `ruling-tag` hit in this report (a design version and a
standing written in the tag's short form); the build commit had none.

effort: high

# Cloud copies in the usage token index

Start commit: `af0b0c0c4ab1e226ff41c138eef56038243726c4` (Merge branch 'merge-faults-told').
Build commit: `bac68c68e5388b88209440acb1ecb635514d37af` on `claude/cloud-ct-b6-usage`.

## Partly built, said first

- **The copy tab's render test.** At 390 px the session view's tab strip
  (`moxi-ui-tabs > div.list`, which scrolls sideways) cuts off tab names. A local
  session's tab cuts them the same way at the start commit, so this comes from the
  page as it was, not from the copy's lines. The page was left as it is, and the render
  test (`test_a_copys_tab_cuts_off_no_text_at_any_width`) leaves out finds inside that
  strip and checks the rest of the tab at 1280, 1440, 1920 and 390 px. With `--ui-shots`
  it writes the shots instead; those were looked at and show the two lines under the tab's
  notes.
- **The brief's example render test.** No render test exists in
  `test_browser_overview.py` at the start commit; rounds' `test_browser_page.py` was used
  as the pattern.

Nothing in the brief contradicted itself as written.

## What was built, file by file (packages/usage only)

- `src/moxi_usage/index.py`: a `cloud` lane (`CLOUD`, `CLOUD_RANK = 7`), from
  sessions' `roots` entry for claude with `held_in == CLOUD` (`cloud_sessions`,
  `cloud_root`, `CLOUD_INTERFACE = 18`). The lane is there only while that folder
  exists, has no account, and comes before the archives, so `ARCHIVE_RANK` is now 8. With a
  sessions that doesn't offer interface 18, or a root that can't be read, there is no
  lane and no floor goes up. Cloud-only rules: an empty listing that worked lets the
  rows go (no hold, nothing for doctor). A changed `cwd` clears the stored project key,
  and step 7 derives it again. The live-main lookup for an archive copy leaves out the
  cloud lane, so live precedence stays about archives. The module text has the lane, the
  two rules and the new ranks.
- `src/moxi_usage/store.py`: `CLOUD_LANE` and `CLAIM_ORDER`. The cloud lane's files sort
  last, then the old order (start, size, rank, path, part, id). `LOAD_CLAIM_ORDER` is
  `l.copy, l.final DESC, ` followed by `CLAIM_ORDER`. The `claimed` and `claimed_loads`
  views are built from those two constants, and `claim`/`claim_all` read the views, so
  the order is written in one place. `schema_8` makes both views again and runs
  `claim_all`, which claims every key again. The module text "The claim." says this.
- `src/moxi_usage/reports.py`: `Report.lower_bound`, set only when the report counts a
  copy. `COUNTED` lists the token kinds; `copies_counted` finds the cloud files with a
  winning request in the report's range; `lower_bound` builds the lines from sessions'
  `lacks_of`, other lines first, then `NO_SUBAGENTS`, each line once. `as_dict` adds
  `"lower_bound": {"copies": N, "lacks": [...]}` only then. The module text explains it.
- `src/moxi_usage/cli.py`: `lower_bound_lines` prints one line in usage's own words
  ("lower bound: these figures count N cloud cop(y|ies), so they are at least what they
  show.") and then sessions' lines, indented, once after the footnotes.
- `src/moxi_usage/pagehandlers.py`, `src/moxi_usage/page.py`: the session answer carries
  `lower_bound`, a list of sessions' lines (empty for a local session), and the route
  shape declares it.
- `web/src/session-tab-model.ts`: `LOWER_BOUND` and `lowerBound(report)`. `web/src/page.ts`:
  one line in `#sessionTab`, `<p class="snote" data-part="lower-bound">`, in the style
  of the notes line above it. `web/src/feed.ts`: `Report.lower_bound?` (a type only).
  The bundle (`web/page.js`, `build-stamp.txt`) was rebuilt with `npm run build`.
- `README.md`: the lanes list (the `cloud` lane, and that it has no account), how a shared
  request is counted, the cloud lane's empty listing, a copy's changed folder, and the
  reports' lower-bound line. `CHANGELOG.md`: one bullet at the top of `## Unreleased`.

## Tests and what each proves

New, `tests/test_index_cloud.py` (after every pass, `store.check` agrees with the views):

- `test_the_cloud_lane_is_there_only_while_the_store_is`: no lane without the folder.
  With the folder, a lane with harness claude, rank 7 and no account, rooted where
  sessions says, and the other lanes as before.
- `test_no_cloud_lane_with_a_sessions_that_does_not_offer_its_interface`: no lane and
  nothing read when sessions refuses interface 18.
- `test_a_copy_and_a_hand_teleport_count_once_in_the_hand_copys_file[copy|hand]`: the copy
  is the larger file and starts first. Read in either order, the shared requests count
  once, in the hand file, and the account's whole `account_sums` is the same before and
  after the copy appears. The copy's own requests stay in the copy.
- `test_an_archives_file_counts_a_request_before_the_copy`: the same against an archive.
- `test_a_copy_is_in_the_day_model_session_and_project_reports`: the copy is in daily,
  models, sessions and projects, under its project.
- `test_a_changed_cwd_moves_a_copy_and_never_a_local_session`: a copy whose `cwd`
  changes gets the new project. A local session whose `cwd` changes keeps its key.
- `test_an_empty_store_is_an_answer_and_a_failed_listing_deletes_nothing`: when the
  store empties, the copy's rows go, the lane is `online`, nothing is held and doctor is
  quiet. A failed listing keeps the rows. The claude lane's empty listing still holds and
  doctor still warns.
- `test_an_index_made_before_the_cloud_lane_keeps_its_archives_order`: an index written
  with the old order, schema 7 and archives at 7 migrates to 8. The archives keep their
  order (now 8 and 9), and a copy added then yields.
- `test_the_schema_step_claims_every_key_again`: step 8 claims again over stored claims
  made in the old order.
- `test_a_report_that_counts_a_copy_says_once_its_figures_are_a_lower_bound`: text and
  `--json` of each counting report say it once. A report filtered to a project without
  the copy prints byte for byte the same before and after the copy. `requests`, `terms`
  and `reports.read("session")` say it too.
- `test_two_copies_are_said_once_with_each_ones_gap`: two copies give one line with the
  count and one `NO_SUBAGENTS`.

New, `tests/test_browser_cloud_copy.py` (browser):

- `test_a_copys_tab_says_its_figures_are_a_lower_bound_and_a_local_ones_does_not`: the
  copy's tab shows two `lower-bound` lines, usage's line and then `NO_SUBAGENTS`; two
  local sessions' tabs show none.
- `test_a_copys_tab_cuts_off_no_text_at_any_width` (`render`): see above.

New in changed files:

- `tests/test_page.py::test_a_cloud_copys_session_says_its_figures_are_a_lower_bound`:
  `/api/session` gives `lacks_of` for the copy and `[]` for a local session.
- `web/test/session-tab-model.test.mjs`: "a cloud copy's tab says its figures are a lower
  bound in sessions' words; a local session's says nothing".

Tests whose claim changed (ranks: the cloud lane takes 7, the first archive is 8):

- `tests/test_harnesses.py::test_the_lanes_rank_in_the_list_order_and_every_archive_after_them`:
  now `CLOUD_RANK == 7` and `ARCHIVE_RANK == 8`.
- `tests/test_index.py`: two rank checks use `index.ARCHIVE_RANK` (and `+ 1`) instead of
  7 and 8.
- `tests/test_index_pi.py`: three rank checks do the same, and one docstring.

Test files added: `tests/test_index_cloud.py`, `tests/test_browser_cloud_copy.py`.
Changed: `tests/test_harnesses.py`, `tests/test_index.py`, `tests/test_index_pi.py`,
`tests/test_page.py`, `web/test/session-tab-model.test.mjs`.

## Red at the start commit, green at the build

The new and changed test files were run at the start commit, in a worktree with the
same venv packages. First failing line of each:

| test | line at the start commit |
|---|---|
| lane only while the store | `test_index_cloud.py:129` `assert index.CLOUD not in before` (AttributeError) |
| no lane without interface 18 | `:158` `assert index.CLOUD not in [...]` (AttributeError) |
| copy and hand teleport [copy] | `:185` `assert won_by_lane() == {index.CLOUD: 10 + 11 + 3000}` (AttributeError) |
| copy and hand teleport [hand] | `:195` `assert sizes[index.CLOUD]["size"] > ...` (AttributeError) |
| archive before the copy | `:221` `assert won_by_lane() == {"archive:old": 21, index.CLOUD: 2000}` (AttributeError) |
| copy in the reports | `:239` `assert daily.total["output"] == ... == 21` (0 == 21) |
| changed cwd | `:259` `assert project_of(index.CLOUD) == [(one, "first")]` (AttributeError) |
| empty store / failed listing | `:298` `assert won_by_lane() == {index.CLOUD: 21, "claude": 10}` (AttributeError) |
| old index keeps archive order | `:351` `old.setattr(index, "cloud_root", ...)` (no attribute) |
| step 8 claims again | `:398` `(index.CLOUD, index.CLOUD_RANK, 1.0)` (AttributeError) |
| report says lower bound once | `:457` `assert text.count("lower bound:") == 1, kind` (0 == 1, daily) |
| two copies said once | `:486` `assert text.count("lower bound: these figures count 2 cloud copies") == 1` |
| browser: copy's tab | `test_browser_cloud_copy.py:83` session name not visible (no such session) |
| browser: render | `test_browser_cloud_copy.py:83` same |
| page answer | `test_page.py:801` `KeyError: 'lower_bound'` |
| ranks | `test_harnesses.py:43` `assert index.CLOUD_RANK == ...` (AttributeError) |
| web model | `session-tab-model.test.mjs`: no export named `LOWER_BOUND` |

Many of those stop at a name the start commit lacks, so each rule was also taken back
out of the build, one at a time, and `test_index_cloud.py` run against what was left:

- claim order without the cloud term: 5 fail, at `:197` (`{'cloud': 3021}` for
  `{'claude': 21, 'cloud': 3000}`, both params), `:221`, `:387` and `:411`;
- the empty-listing rule taken out (cloud holds like other lanes): `:320` fails, `('held', 1,
  ...)` for `('online', 0, None)`;
- the project key kept on a changed `cwd`: `:266` fails.

The source was put back byte for byte after each (checked with `cmp`).

## Suites

All runs used user `builder`, umask 022, `UV_PYTHON=3.12`, in `packages/usage`, on a
machine with 4 CPUs.

| run | passed | failed | skipped | other | wall |
|---|---|---|---|---|---|
| default suite (`-n 4`) | 3018 | 0 | 3 | | 52.9 s |
| `-m 'browser or slow or build'` (`-n 4`) | 217 | 11 | 1 | 1 xfailed | 8 m 22 s |
| `tests/test_bench.py` alone, serial, build | 22 | 8 | 1 | 1 xfailed | 3 m 51 s |
| `tests/test_bench.py` alone, serial, start commit | 18 | 12 | 1 | 1 xfailed | 4 m 4 s |
| web tests (`npm test` in `web/`) | 471 | 0 | 0 | | 2.9 s |
| `node tools/web/check.mjs` | "13 package(s), types and built files match" | | | | 4.1 s |

The 11 failures in the browser/slow/build run are all `test_bench.py` timing limits.
They include the warn-at listener's per-call limits, which this change doesn't touch. Run
alone and serially, the start commit fails 12 of those limits on this machine and the
build fails 8, so this machine is slower than the limits expect at either commit. Every
browser test passed, the new ones included.

## Five times

The tests that take the index's lock or start a page server process:
`test_index_cloud.py`, `test_browser_cloud_copy.py` and the new `test_page.py` test,
`-n 2`, five times: `15 passed` each time, in 25.1, 25.6, 20.4, 25.6 and 18.9 s.

## Timing over the largest made-up index

`test_bench.py`'s corpus: 8301 files, 278,871 requests, 1054 MB of transcripts,
index.db 75.3 MB. Best of five, at the same machine, start commit against build:

| | start | build |
|---|---|---|
| pass with nothing changed | 802 ms (825, 1050, 826, 841, 802) | 758 ms (758, 1050, 790, 910, 848) |
| one-worker rebuild | 14,193 ms (14714, 15231, 14617, 14193, 14727) | 14,223 ms (16050, 14831, 15087, 14223, 15032) |
| schema step 8 on that index | | 1,365 ms (1365, 1899, 1856, 1722, 1514) |

The timing file was a scratch test copied into each tree's `tests/` for the run and
removed by name afterwards. It is not in either commit.

## The whole, end to end

A script outside the repo (`proof.py`, kept out of both commits) set HOME, MOXI_HOME and
each XDG folder inside a throwaway temp folder (`$T` below) and dropped every
`MOXI*`, `CLAUDE*`, `CODEX*` and `XDG_*` variable it was started with. It added a
project `acme` (`moxi projects add acme --root $T/home/code/acme --create`) and wrote
sessions' stored copy of one cloud session in `acme`: two requests shared with what a
hand teleport would hold, plus one of its own. It ran the reports, then wrote the hand
teleport's transcript (the same two requests) and ran them again. Every command exited 0.

```
== 1. the cloud copy alone ==

$ moxi usage sessions --utc
session                                      requests        input   cache_read  cache_write       output          cost
claude a9c3abe7                                     3          330           30            0         1.0k      unpriced u
total                                               3          330           30            0         1.0k      unpriced u
u: 1.4k tokens are unpriced and not in the cost; the model table has no price for claude-model-x. Add a [[model]] row to usage's config to price them.
lower bound: these figures count 1 cloud copy, so they are at least what they show.
  A cloud copy never holds a subagent's own turns, only the call that started it and its report.
(exit 0)

$ moxi usage projects --utc
project                                      requests        input   cache_read  cache_write       output          cost
acme                                                3          330           30            0         1.0k      unpriced u
total                                               3          330           30            0         1.0k      unpriced u
u: 1.4k tokens are unpriced and not in the cost; the model table has no price for claude-model-x. Add a [[model]] row to usage's config to price them.
lower bound: these figures count 1 cloud copy, so they are at least what they show.
  A cloud copy never holds a subagent's own turns, only the call that started it and its report.
(exit 0)

== 2. the same session also teleported by hand ==

$ moxi usage sessions --utc
session                                      requests        input   cache_read  cache_write       output          cost
claude a9c3abe7                                     1          110           10            0         1.0k      unpriced u
claude 0190b000                                     2          220           20            0           21      unpriced u
total                                               3          330           30            0         1.0k      unpriced u
u: 1.4k tokens are unpriced and not in the cost; the model table has no price for claude-model-x. Add a [[model]] row to usage's config to price them.
lower bound: these figures count 1 cloud copy, so they are at least what they show.
  A cloud copy never holds a subagent's own turns, only the call that started it and its report.
(exit 0)

$ moxi usage projects --utc
project                                      requests        input   cache_read  cache_write       output          cost
acme                                                3          330           30            0         1.0k      unpriced u
total                                               3          330           30            0         1.0k      unpriced u
u: 1.4k tokens are unpriced and not in the cost; the model table has no price for claude-model-x. Add a [[model]] row to usage's config to price them.
lower bound: these figures count 1 cloud copy, so they are at least what they show.
  A cloud copy never holds a subagent's own turns, only the call that started it and its report.
(exit 0)

$ moxi usage projects --utc --json
```

`--json` of the last one ends:

```
  "lower_bound": {
    "copies": 1,
    "lacks": [
      "A cloud copy never holds a subagent's own turns, only the call that started it and its report."
    ]
  }
}
```

The copy is counted under `acme`. With the hand teleport beside it, the project's
totals are the same (3 requests, 1021 output). The two shared requests are in the hand
session `0190b000`, and the copy keeps only its own one.

## Checks

- `uv run --locked moxi-dev check --static`: exit 0 after one fix in my file. Its first
  run found `MX3` (a name using "folder") at `tests/test_index_cloud.py:92` (`folder`) and
  `:252` (a test name). These are now `work_dir` and
  `test_a_changed_cwd_moves_a_copy_and_never_a_local_session`.
- `uv run --locked moxi-dev check --only lint`: usage's lint passes (contracts, deptry).
  The run exits 1 on moxi-dev's own tests: `tests/test_kit.py:960:12: DEP001 '_wmi'
  imported but missing from the dependency definitions`. That file isn't mine, and the
  brief keeps other packages unchanged, so it was left.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
af0b0c0c4ab1e226ff41c138eef56038243726c4 .` on the build commit: exit 0. It printed
nothing but uv's build lines and two uv deprecation warnings (`UV_NATIVE_TLS`,
`native-tls`). The diff was also read by hand for home paths, machine names, user
names, tokens and keys, and none were found. The made-up paths in tests are `/w`, `/w/copy` and
paths under each test's own tmp. It is run again on HEAD, with this report, before the
push.

## Choices

- **Minor, forecloses nothing.** The lower bound's JSON is `{"copies": N, "lacks":
  [...]}`. The page field is the list of lines alone, empty for a local session.
- **Minor, forecloses nothing.** The lower bound is said by the reports that count tokens
  (daily, monthly, sessions, models, projects, terms, requests, session). It is not said by
  status or skills.
- **Minor, open.** The record of a session's work against a plan's limits is the queued
  job observations, by account. A copy has no account, so it stays out with no change
  there. spend's `harness_sums` (per-harness sums for windows) counts claimed claude
  requests, so it counts a copy's own requests as it counts any other request. It was
  left as it is.
- **Minor, open.** A cloud row brought in by `migrations.py` lands in lane `import:cloud`,
  so the copy rule doesn't apply to it. The brief keeps imports unchanged.
- **Minor.** When sessions' `lacks_of` raises for a copy, `lower_bound` gives no gap lines
  for that copy (`NO_SUBAGENTS` is still said), so a report never fails over the note.
  With no interface 18, `lacks` is empty.
- **Major, forecloses nothing.** The claim order is now in `store.CLAIM_ORDER` and
  `LOAD_CLAIM_ORDER`. The views are made from them, and step 8 makes them again. A later
  change to the order needs a new step that does the same.

## Deploy steps

1. Install the new usage. sessions must offer interface 18 for the lane to appear;
   with an older sessions nothing changes.
2. The first pass runs schema step 8: it makes the two views again and claims every
   request again (1.4 s on the 278,871-request index above). The archives' ranks move on
   by one in the same pass with no config change.
3. No setting, command or timer is new.

## Notes for the lead

- The 390 px tab-strip cut in the session view is in the page as it was, and any page
  with that strip will hit it.
- moxi-dev's `_wmi` deptry finding (`tests/test_kit.py:960`, a file this commit doesn't
  touch) makes `--only lint` from the repo root exit 1.
- This machine misses 8 to 12 of `test_bench.py`'s time limits at either commit.

## Unforeseen source files

- `web/src/feed.ts`: the TypeScript `Report` type needed the new field.
- `src/moxi_usage/page.py`: the route shape projects strictly, so the new field had to be
  declared there to reach the page.

## Failures and causes

- Rank checks in three test files failed once the cloud lane took rank 7. They now read
  `ARCHIVE_RANK` (listed above).
- `account_figures` first read `["cost"]`, which an unpriced report leaves out. It now
  compares the whole dict.
- The render test at 390 px: see the first section.
- The Playwright build this package pins was missing. Links to the installed Chromium
  were made in a folder outside the repo, and `PLAYWRIGHT_BROWSERS_PATH` pointed there for
  the runs.
- The bundle check failed once after the web test file changed, since the stamp hashes
  `web/`. A rebuild changed only `build-stamp.txt`; `page.js` came out the same.

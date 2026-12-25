effort: high

# Copilot CLI in usage

Start commit: `418dc17c0114805a85ec326dfb22c8a0cdee8dc4` (Merge branch 'loadout-asks-the-placer').
Branch: `claude/cloud-acp-b44-usage-ceiling`. One build commit, in `packages/usage` only, then this report.

**The ceiling does NOT cover Copilot after this build.** The guard's calls still have no
`copilot` entry; usage counts Copilot's sessions, and the allowlist can read Copilot's calls for
when the entry ships (Owed 2).

## What was built, file by file

- `src/moxi_usage/harnesses.py`: `COPILOT`, last in `SESSIONS`, not in `LIMITS`.
- `web/src/harnesses.ts`: `copilot` last in `SESSION_HARNESSES`; `web/page.js` and
  `web/build-stamp.txt` rebuilt (`npm run build`; `npm run check`: types and built files match).
- `src/moxi_usage/index.py`: `RANKS` gets `copilot: 7` after pi; `ARCHIVE_RANK` 7 → 8.
  `read_source` calls `records_since(..., helpers=True)`, so a session's one file is read once
  for every agent. `_take` drops a Copilot compaction whose record has an `agent_id` (a mark has
  no agent). Module text: the lane list and a paragraph on reading every agent of a file.
- `src/moxi_usage/keys.py`: `COPILOT_LINE`; `is_file_local(request_id, *, harness=None)` takes
  a Copilot `line:<n>` or `<agent>:line:<n>` as file-local; `namespaced` passes the harness.
- `src/moxi_usage/reports.py`: `_HELPER_SQL` (a Copilot row with an agent_id), and the request's
  agent, kind and title from it (`_REQUEST_AGENT_SQL`, `_REQUEST_KIND_SQL`, `_REQUEST_TITLE_SQL`):
  a helper's row is its own agent, kind `subagent`, no title, so it is in `subagent_cost` and
  not the main part. `_AGENT_FILE_SQL` finds a helper in its session's main file;
  `_Query.where`, `_reader_files`, `_file_calls` and `_agent_files` use it and read only that
  agent's rows. The main agent's reads take only rows with no agent: the sessions row's main
  part, `_session_turns`, `_NEWEST_SQL`, `_WRITES_SQL`, and `_compactions` (a Copilot file
  gives no compaction to a helper). Daily, monthly, models, projects and sessions sums are
  unchanged (they sum every row). Docstrings and a module paragraph follow.
- `src/moxi_usage/allowlist.py`: `view` reads Copilot calls: Bash by `command`; Write, Edit and
  Read by `path` as `file_path` (Read keeps `limit` and `offset`); no path gives no `file_path`.
- `src/moxi_usage/guards.py`: module text only; `calls` unchanged, still without copilot. It
  now says why: the size line has been seen only with a stand-in model.
- `src/moxi_usage/ceiling.py`: module text only: once named, a helper is stopped up to one model
  call later (its size line reaches the disk just after the check, and the judge doesn't wait).
- `README.md`: the `copilot` lane (and that a helper whose parent can't be told is counted by
  usage and not indexed by memory), the `--harness` lists, the page's harness sentence, the
  no-rate and points sentences, `context --agent`, and the ceiling paragraphs.
- `CHANGELOG.md`: one entry at the top of Unreleased.

## Tests added and what each proves

`tests/test_copilot.py` (15):
- `a_session_and_its_helpers_count_once_in_every_report`: `sessions --harness copilot` gives one
  row equal to the file's shutdown sums; daily, monthly, models, projects, sessions agree; one
  file row.
- `a_second_pass_and_a_rebuild_count_the_same`.
- `a_file_written_in_pieces_counts_each_helper_once`: cuts between a helper's lines.
- `a_copied_session_counts_each_usage_id_once`.
- `two_files_with_a_helper_of_the_same_id_and_no_usage_ids_both_count`: the file-local key.
- `a_copilot_line_id_is_file_local_and_no_other_harness_key_changes`.
- `archive_rows_from_before_the_copilot_lane_keep_their_claims`: ranks move 7 → 8, 9.
- `the_session_report_has_each_agent_and_the_helpers_cost`: main, kid (subagent), grand;
  `subagent_cost` is the helpers' cost; terms by agent.
- `a_sessions_turns_are_its_main_agents`: a helper's call after the main prompt adds no turn.
- `requests_and_reader_calls_read_each_agents_rows_alone`.
- `the_restart_point_is_the_main_agents_as_without_helpers`.
- `a_helpers_compaction_shows_on_no_agent_and_the_main_agents_does`.
- `the_context_and_a_cold_resume_are_the_main_agents_when_a_helper_is_newest`.
- `a_claude_sessions_subagent_and_agent_lines_read_as_before`: other harnesses unchanged.
- `the_context_of_the_main_agent_and_of_each_helper`: CLI `context` per agent.

`tests/test_ceiling_copilot.py` (7, shape of `test_ceiling_grok_muse.py`; a `covered` fixture
adds `"copilot": ("*",)` to the guard for the test only):
- `a_helper_is_warned_once_refused_and_may_hand_off`: by Copilot's own fields, a Read with
  `path` and `limit`; a Write with no path is refused `no file_path`.
- `the_main_agent_is_never_judged`; `a_helpers_helper_is_judged_by_its_own_size`;
  `a_helper_with_no_model_call_yet_runs`; `a_helper_not_in_the_file_yet_runs`.
- `view_reads_copilots_tools_by_their_own_fields`.
- `without_the_entry_the_call_is_not_asked_about_and_the_host_says_so`: as shipped, not asked
  about, `_not_covering` gives `["usage.ceiling"]`, `entry_for` is None.

## Red without the rule

At the start commit's source (tests kept): 31 failed, 649 passed over the new and pinned files.
Failing lines there:
- the CLI tests: argparse `invalid choice: 'copilot'`;
- `test_copilot.py:106` `assert 0 == 1` (rebuild), `:132` `0 == 1` (pieces), `:142` `0 == 2`
  (copied);
- two-files, session report, requests and compaction tests: `ReportError: 'copilot' is not a
  harness` (reports.py:642);
- `:178` TypeError: `is_file_local` has no `harness`;
- `:209` archive ranks; `:248` `0 == 2` (turns); `:287` NoneType has no `as_dict` (restart);
  `:329` NoneType not subscriptable (context/resume);
- `test_ceiling_copilot.py:152` the Write refused `(no file_path)`; `:204` `view` returns the
  Bash input unchanged.

The other ceiling tests and the Claude-as-before test pass at the start, as they should (the
ceiling's code stands; they hold what must not change).

Each rule taken out alone, with the rest kept: `helpers=True` (10 red), `_take`'s compaction
rule (1), keys (2), sessions' main part (1), the session group's agent (2), terms by agent
(1), `_Query.where`'s rows (2) and files (1), `_reader_files` (1), `_file_calls` (2),
`_NEWEST_SQL` (1), turns (1), `_agent_files` (1), the compaction skip (1) and rows (1),
`_HELPER_SQL` without its harness check (the Claude test). **`_WRITES_SQL`'s rule turns no
test red**: Copilot's usage lines carry no 1-hour cache-write part, so a resume's write reads
5m with or without it. It is kept so a helper's rows never feed the main agent's write.

## Suites run

- Usage, without browser, in 7 parts with `-n 4`: 328 (+3 skipped), 641, 367, 680, 328, 530,
  154 = **3,028 passed, 3 skipped, 0 failed**, about 76 s. The skips are platform ones in
  `test_allowlist` (macOS /var, Windows paths, Git Bash `/c`).
- Usage browser tests (`-m browser`), 4 parts with `-n 4`: 60 + 58 + 36 + 57 = **211 passed**,
  731 s.
- Web node tests: 482 pass.
- Five-times: `test_ceiling_copilot.py` under `-n 2`, 7 passed each of 5 runs, 2.75–3.38 s.
- `moxi-dev check --static`: exit 0, 363.7 s (ruff, names, refs pass).
- `moxi-dev check --only lint`: exit 1 on one finding outside usage: deptry flags `_wmi` in
  moxi-dev's `tests/test_kit.py:960` (a Windows-only module this sandbox lacks). Usage clean.

## Failures and causes

- `test_doctor.py::test_without_turns_the_row_is_off_and_says_what_needs_it` failed once under
  `-n 4` at the start commit's source; it passes alone and with this build. It looks like a
  parallel-order flake and is not from this change.
- Fixed while building: the kit's serial request ids collided for a Claude subagent (explicit
  ids now); `thresholds.Point` has no `__eq__` (compared by `as_dict()`); `test_doctor` pins
  the lane and account counts (updated).

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
418dc17c0114805a85ec326dfb22c8a0cdee8dc4 .` on the build commit: **exit 0**, no output (only
uv's two deprecation warnings about the sandbox's `native-tls` setting). It is run again on
the report commit before the push, and the branch is pushed only on exit 0. My own read of
`git diff 418dc17c0..HEAD` found no home path, machine name, user name, token or key.

## Choices

- Copilot Read carries `limit` and `offset` to the allowlist (light; without it no Read could
  pass a rule that names them). A Read with only `view_range` is refused. Forecloses nothing.
- Bash is read by `command` alone (light; drops Copilot's other Bash fields). Forecloses nothing.
- A helper is recognised per row (`agent_id` on a Copilot row) rather than by file kind
  (medium; a Copilot file stays one `main` row). Forecloses nothing; any later helper-kind
  file row would need these reads to follow.
- One fixture line in a test drops `usageId` to make a file-local key (light).
- The old-rank simulations in `test_index_pi.py` stay at 6, since they stand for an older
  store (light).
- README ceiling text says "once Copilot is covered" (light).

## Deploy

Nothing beyond the usual: release usage with this commit. A store indexed before it moves its
archive lanes from rank 7 to 8 on the next pass and keeps every claim (tested). Nothing to run
by hand. The page's built files are in the commit.

## Notes for the lead

- Warn-at marks (`mark.py`) and the stop latches now include copilot through `SESSIONS`;
  marks read the main agent's requests only. The stop guard's calls exclude copilot.
- There is now an implicit Copilot usage account; doctor shows it as "no usage reader" for
  plans.
- An agent read still finds `requests` by its key; no new index was needed.

## Owed

1. One short prompt with one helper on a signed-in Copilot account, to see whether
   `session.usage_record` lines come with GitHub's own models, and the helper's with its
   agentId, while the session runs.
2. If they do: the commit adding `"copilot": ("*",)` to the ceiling's calls, with the README and
   `guards.py` sentences, a change to `test_ceiling_antigravity.py`'s
   `test_the_ceiling_names_neither_copilot_nor_pi_and_the_stop_is_unchanged`, and a live helper
   warned, refused and handing off over ACP.
3. If they don't: the ceiling can't cover Copilot this way, and the user has to be told.

## Pinned test lines changed

- `test_accounts.py:163` implicit accounts + `"copilot"`; `:505` `observed_account("madeup")`.
- `test_doctor.py:85` `1 of 8 accounts ... 3 have no usage`; `:503` `over 8 lanes`.
- `test_harnesses.py:20` SESSIONS + `"copilot"`; `:41` `== 8`.
- `test_index.py:329` rank 8; `:473-474` `{archive:two: 8, archive:one: 9}`; `:1304`
  `len(asked) > 10`; `:1330` `"copilot": "absent"`; `:1389` and `:1481` lanes + `"copilot"`.
- `test_index_pi.py:202` docstring `move to 8 on`; `:219` `{pi: 6, one: 8, two: 9}`; `:244`
  `(8, 9)`; `:257` `{one: 8, two: 9}`.
- `test_mark.py:787, 793, 794` `"copilot"` → `"madeup"`.
- `test_page.py:419` session readers + `"copilot"`.

## Lines near the cloud-lane work

In `index.py`: the module text's lane list, `RANKS` and `ARCHIVE_RANK`. `configured_lanes`,
`_live_mains` and `_write_read` are untouched.

## Test files added or changed

Added: `tests/test_copilot.py`, `tests/test_ceiling_copilot.py`. Changed: `test_accounts.py`,
`test_doctor.py`, `test_harnesses.py`, `test_index.py`, `test_index_pi.py`, `test_mark.py`,
`test_page.py`.

## Source files the text didn't foresee

None in source. Of tests, `test_doctor.py` (its lane and account counts).

## Tests whose claim changed

- `test_mark.py::test_a_harness_usage_has_no_reader_for_is_never_read_and_never_fired` and
  `test_accounts.py::test_a_harness_usage_reads_no_sessions_of_is_never_observed`: now about a
  made-up harness, as copilot has a reader.
- `test_index.py::test_a_cancelled_pass_keeps_what_it_read`: the cancel point counts one more
  lane.
- `test_doctor.py`'s two rows: one more account without a reader, one more lane.
- The rest only move numbers or lists with the new lane.

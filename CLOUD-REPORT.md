# Cloud report

effort: high

Start commit: `5d61ea2ee8a458b5f65fd688a1324a68879ff1d7` (Merge branch
'start-cost-previews-comms'), branch `claude/cloud-cost-b5-preview`. Build commit:
`e359cc2e0ca181928b6890a53c7ddb69b9e5741e`. Only `packages/launcher` changes.

## What was built, file by file

- `src/moxi_launcher/start_preview.py` (new). The launcher's start preview, entry
  `launcher = "moxi_launcher.start_preview:preview"` in `moxi.turns.start_previews`.
  `LaunchStart` (frozen; `seat_text` left out of the repr) and `launch_start(composition,
  resolved, is_fork=)`, which reads the seat text from the run file's instructions or
  system prompt. `preview(request)` raises `LookupError` without a `LaunchStart` under
  `settings["launch_start"]`, gives None where turns at interface 17 isn't ok, and
  otherwise gives the parts in the table's order: the seat text (route `launch`), the
  Codex host's block and instructions (`start-list`), the ACP launch lines (with the
  session id `00000000-0000-0000-0000-000000000000`), the handoff lines, the helpers'
  `parent_instructions` (`kept=True`), the helpers' lines, and the `moxi-handoff` skill
  (kind `skill`). The launch log is opened read-only (`store.connect_read_only`, 1 s):
  missing, version 0 or without the handoff tables picks nothing; newer raises
  `StoreTooNew`; locked raises `store.Busy`; broken raises. The skill's line is read
  without YAML (`skill_line`) by rounds' placement rules (`_placed`). The module imports
  the standard library alone; launcher modules are imported inside the calls.
- `src/moxi_launcher/start_count.py` (new). `Asked` (`parts`, `off`, `is_reached`,
  `problem`, `cost(off=None)`), `ask` (never raises; the three problems worded as asked),
  `preview_request` (harness, `memory_seat.cwd_of`, the identity or None, every value
  plus `launch_start`, `mode` from `--mode` on target acp only, `api.child_env`),
  `json_fields` and the printed block (`lines`, `cost_lines`).
- `src/moxi_launcher/api.py`. `preview` puts `launch_start` on the composition and no
  longer sets `start_kept`; new `start_count(request, composition, *, env=None)`; module
  text's list of calls and `__all__`.
- `src/moxi_launcher/cli.py`. `preview` prints `start_count.lines` where the old
  `start context` block stood; `--json` adds `start_cost` and `start_cost_problem`;
  `preview_json(composition, asked=None)`; `_start_lines` removed; module text and the
  verb's description.
- `src/moxi_launcher/compose/common.py`. `Composition.start_kept` removed,
  `launch_start` (None, out of the repr) added; docstring.
- `src/moxi_launcher/listen_codex.py`. `held_text(row, *, session_id, ...)`, the text a
  Codex or ACP `start` row answers, used by `answer` and by the preview; `instructions`
  takes `warn`.
- `src/moxi_launcher/listen_children.py`. `children_on(values)` and `start_texts(kids)`,
  used by `start` and by the preview.
- `src/moxi_launcher/handoffs.py`. `check_key`/`key_of_row` take `warn`; `waiting` takes
  `given`, paths counted as picked.
- `src/moxi_launcher/listen_handoff.py`. `_lines` hands `given` on.
- `src/moxi_launcher/module.py`. `OPTIONAL["turns"]` names the count.
- `pyproject.toml`. The entry point (with a comment) and the comment on `turns`. `uv sync
  --locked --all-packages --reinstall-package moxi-launcher` ran clean; `uv.lock` is
  unchanged.
- `README.md`. The `preview` paragraph (now with the block, the estimate and what isn't
  counted), "Start texts left out", the `parent_instructions` paragraph, the Commands
  row, turns' row under "Optional links".
- `CHANGELOG.md`. One entry at the top of Unreleased.

## Tests added and what each proves

`tests/test_start_preview.py` (new, 73 cases). Each launcher text is compared with what
the real start gives for the same launch:

- `test_a_claude_or_pi_seat_text_is_the_run_file_the_launch_writes`: for Claude Code and
  Pi, plain, named, inline, file and posture seats, the seat text is the run file
  `_make_files` writes.
- `test_a_codex_host_seat_text_is_the_start_rows`,
  `test_a_codex_seat_with_a_file_of_instructions_reads_it_as_the_start_does`: the Codex
  host text equals `listen_codex.answer` for the stored row.
- `test_an_acp_seat_is_its_instructions_file_and_its_start_row`: Codex and Copilot over
  ACP: the instructions file, and the launch lines equal the `start` row's answer.
- `test_an_opencode_host_seat_text_is_its_instructions_file`,
  `test_a_tool_behind_comms_terminal_wrapper_reads_its_instructions_file`: the OpenCode
  host and Grok behind comms' wrapper.
- `test_a_first_turn_file_is_no_start_text`: the brief is no start text; the reprs hide
  the seat text.
- Handoffs (each compared with `listen_handoff.answer`): `..._the_pointer_to_a_waiting_
  handoff_is_the_starts`, `test_no_handoff_gives_no_lines`,
  `test_a_taken_handoff_is_not_pointed_to`,
  `test_the_handoff_given_to_this_launch_counts_as_picked`,
  `test_more_handoffs_of_other_seats_than_are_shown`,
  `test_a_launch_with_no_key_sees_every_waiting_handoff_as_another_seats`,
  `test_a_headless_launch_a_fork_and_a_relaunch_get_no_lines`,
  `test_a_bad_key_is_not_logged_again`.
- The launch log: `test_with_no_launch_log_nothing_was_picked_and_none_is_made`,
  `test_an_empty_log_from_before_handoffs_were_recorded_picked_nothing`,
  `test_an_older_log_is_read_as_it_is_and_keeps_its_version_and_bytes`,
  `test_a_log_of_a_newer_launcher_raises`, `test_a_broken_log_raises`,
  `test_a_log_locked_past_a_second_raises_busy` (waits at least 0.9 s, then `Busy`).
- `test_the_helpers_parts_are_the_start_rows`: instructions only, lines only, both,
  neither, against `listen_children.start`.
- The skill: `test_the_skill_placed_for_the_tool_gives_its_line`,
  `test_the_skill_placed_for_another_tool_gives_nothing`,
  `test_the_placed_files_own_words_are_read`,
  `test_the_packages_own_skill_reads_as_one_line_each`,
  `test_opencode_reads_claude_codes_skills_dir_unless_switched_off`,
  `test_the_skills_setting_keeps_the_skill_or_not`, `test_a_broken_skill_file_raises`.
- `test_without_a_launch_start_the_preview_raises_lookup_error`,
  `test_with_no_text_the_preview_gives_none`,
  `test_with_a_turns_too_old_the_preview_gives_none`.
- `test_the_entry_is_installed_and_turns_finds_it`: through turns' `start_parts`; without
  a `LaunchStart` the launcher's row is not known ("its preview raised LookupError") and
  the other rows are unchanged.
- `test_the_module_imports_the_standard_library_alone`: a fresh `-I` interpreter.
- `test_a_launch_starts_with_the_same_parts_after_a_count`: a count leaves the
  composition as it was.

`tests/test_start_count.py` (new, 25 cases):

- The request: `test_the_request_carries_the_launchs_name_cwd_env_and_values`,
  `test_a_launch_without_a_comms_name_asks_with_none`,
  `test_an_acp_launch_gives_its_mode_as_the_host_is_told` (and none without `--mode`),
  `test_a_codex_launch_gives_no_mode`,
  `test_lead_fleet_false_stays_false_with_the_leads_variable_in_the_callers_env`.
- `test_without_turns_or_with_an_older_one_the_preview_says_so_in_one_line` (one line,
  JSON null plus the problem, exit 0);
  `test_a_count_that_raises_is_named_by_its_type_and_stops_nothing`.
- `test_preview_the_page_and_the_relaunch_check_never_count`,
  `test_a_launch_never_counts`.
- `test_a_count_changes_no_file_starts_nothing_and_logs_nothing`: the fence's homes and
  the temp folder are byte-identical (outside `-wal`/`-shm`), `Popen` raises if called,
  no launcher log record at DEBUG, no launch row and no pick.
- `test_the_printed_rows_and_the_json_are_turns_count`: the printed figures and
  `start_cost` equal `turns.start_cost` of the same parts.
- `test_switching_a_name_off_counts_again_without_asking`: `Asked.cost(off=...)` asks no
  package again.
- `test_preview_json_with_one_argument_gives_null_for_both`.
- The block from made `StartCost`s: `test_the_block_of_known_off_and_unknown_rows` (the
  layout and order), `test_a_cut_row_a_whole_one_and_thousands`,
  `test_rows_sized_at_the_last_start_say_so`, `test_a_launch_no_start_text_reaches`,
  `test_no_rows_and_a_tools_name_without_an_s`, `test_the_last_line_names_the_tool`,
  `test_the_persons_own_files_in_the_cwd_the_home_and_elsewhere`,
  `test_more_than_twenty_files_are_counted_past_the_twentieth`,
  `test_no_files_and_not_known`, `test_a_problem_is_one_line`,
  `test_the_json_names_no_text`.

Every test in the two new files imports `start_preview` or `start_count`, which the start
commit doesn't have, so each is red there.

## Tests changed and whose claim changed

- `tests/conftest.py`: autouse `no_start_count` gives every test a stand-in count
  (`Asked(problem="not counted in this test")`); `real_start_count` puts the real one back.
- `tests/test_start_kept.py`: only the lines on the old block and `start_kept`. The
  preview test now claims there is no `start context, ` line and the `at its start` line
  is the stand-in's; the separator test claims no `start context, ` or `  launcher: ` line
  (in place of "3999 to keep, cut to" and "kept whole"); `got.start_kept` is gone from two
  asserts, `launcher.kept_chars` stays.
- `tests/test_cli.py` (not foreseen): `test_preview_names_the_first_turn_owed_and_the_
  rows_not_applied` compares the last five lines of `preview`; it now leaves out the
  `at its start` line, which is new in every preview.

## Source files not foreseen

- `handoffs.py` and `listen_handoff.py`: for the same handoff lines from the same code,
  `waiting` takes the paths given to the launch as picked, and `check_key` takes `warn` so
  the preview logs nothing.
- `listen_codex.py` and `listen_children.py`: `held_text` and `start_texts` factor out
  what `answer` and `start` give, so the preview gives the same words from the same code;
  `answer` and `start` give what they gave, with the same log lines in the same order.

## Suites run

All as an unprivileged user, umask 022, `UV_PYTHON=3.12`, `uv run --locked --all-packages
pytest`, bounded by `timeout`.

| run | passed | failed | skipped | wall |
| --- | --- | --- | --- | --- |
| launcher, whole suite, part 1 of 4 (52 files), `-n 4` | 1568 | 0 | 1 | 50 s |
| launcher, part 2 (62 files) | 4175 | 0 | 7 | 232 s |
| launcher, part 3 (62 files) | 4421 | 0 | 0 | 153 s |
| launcher, part 4 (65 files) | 3705 | 0 | 2 | 146 s |
| **launcher total (241 files)** | **13869** | **0** | **10** | **581 s** |
| comms `tests/test_start_preview.py` | 100 | 0 | 0 | 26 s |
| memory `tests/test_start_preview.py` | 68 | 0 | 0 | 8 s |
| rounds `tests/test_start_preview.py` | 63 | 0 | 0 | 13 s |
| fleet `tests/test_start.py` | 19 | 0 | 0 | 4 s |
| machines `tests/test_start.py` | 32 | 0 | 0 | 1 s |
| remote `tests/test_start.py` | 22 | 0 | 0 | 3 s |
| notes `tests/test_listener.py` | 29 | 1 | 0 | 3 s |
| turns `test_start_cost.py`, `test_start_sizes.py`, `test_contract.py` | 239 | 0 | 0 | 9 s |

Part 3 shows one warning from `test_relaunch.py::test_env` returning a dict, which was
there before. No other package's test needed the launcher's entry kept out.

The failure: notes'
`test_the_start_line_costs_under_its_budget_at_the_95th_percentile` asks notes' start
line to cost under 50 ms at the 95th percentile; here even the fastest of 20 runs took
51 ms (95th: 68 ms). It fails each of 5 runs under `-n 2` too. The path it times imports
no launcher module (`python -X importtime` lists none) and reads no entry point, and no
file outside `packages/launcher` changed, so this is the sandbox's speed: the import
alone takes about 42 ms here.

Repeated runs (5 times, `-n 2`) of the tests that wait on time or a process: the locked
log (waits 1 s), the stdlib-only import (a child interpreter), the installed entry
through turns, and all of `test_start_count.py`: 28 passed each time (5.8 s, 6.5 s,
6.8 s, 6.4 s, 6.9 s).

Static checks from the repo root: `moxi-dev check --static` exit 0 (tags, refs, names,
ruff, release, pronouns, machine, times, reads, starts pass; 318 s). Its first run
failed `names` on eight names in the new files, all renamed. `moxi-dev check --only
lint` exit 1: every launcher step passes (both contracts kept, no dependency issue); the
one failure is moxi-dev's own `tests/test_kit.py:960` importing `_wmi`, which this
Python 3.12.3's `sys.stdlib_module_names` lacks. moxi-dev is unchanged.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
5d61ea2ee8a458b5f65fd688a1324a68879ff1d7 .`, run over the build commit and again after
this report's commit: exit 0, no output. A read of the diff found no home path, machine
name, user name, token or key; a test's comms name that matched this sandbox's user name
was renamed to `worker`, and `/home/you` in a test is a made-up home.

## Choices

- A broken turns (it loads but fails) reads as "update moxi-turns", the same as an old
  one; only an absent turns reads as not installed. Minor; forecloses nothing.
- The skill line reader refuses (raises `ValueError`) on quoted values, flow or block
  indicators, ` #` comments, a `: ` inside a value, a trailing `:` and continuation
  lines, rather than guess what YAML would read; turns then shows the row as not known.
  Minor; a later reader can accept more.
- A relaunch is recognised by a truthy `RELAUNCH_ENV` in the launch's environment, as
  the handoff listener reads it. Minor.
- `start_count.cost_lines(cost, cwd=, env=)` is public beside `lines`, so a made
  `StartCost` can be printed without parts. Minor.
- An empty request env means this process's environment when the preview resolves the
  handoff folder. Minor.
- `lines` takes the launch's `env` (its home shortens own files' paths to `~`); the cwd
  comes from turns' `parts.cwd`. Minor.
- The launcher's helpers' instructions and lines both go to the start list; turns joins
  a package's start-list texts into one row, so the launcher shows two rows (`launch`
  and `start-list`). That is turns' grouping. Minor.
- The handoff given to this launch counts as picked, beside the log's picks, so a
  preview of a launch with `handoff` set doesn't point at it again. Minor.

No interface, version or floor changed.

## Deploy steps and what the lead must know

- After the merge, reinstall the launcher (`uv sync --locked --reinstall-package
  moxi-launcher`) so the new entry point is registered; without it turns shows no
  launcher row.
- The count needs turns' interface 17, which is in turns' Unreleased section; with the
  released turns 0.2.13 the block is the one line "at its start: not counted; update
  moxi-turns".
- Before the launch the session id is unknown, so a text holding it counts the zero UUID,
  of the same length.

## Examples

(a) Claude Code with the comms name `lead@acme` and one helper with
`parent_instructions`:

```text
at its start, about 470 tokens on claude (estimate; start text 380 of 2,380):
  comms         about 270  how it uses its mail
  memory        about 70   past sessions and how to search them; grows to about 300
  launcher      about 60   its name and instructions
  launcher      about 45   its helpers' instructions; the helpers it can start
  comms' tools  about 30   its six message tools, once comms runs; about 1,160 more on first use
off for every agent: remote, rounds, turns
your own instruction files: none
not counted: Claude Code's own prompt and tools, other tools' servers
```

`start_cost` from `--json` (`start_cost_problem` is null):

```json
{
 "start_cost": {
  "harness": "claude",
  "rows": [
   {
    "name": "launcher",
    "kind": "text",
    "route": "start-list",
    "is_known": true,
    "reason": null,
    "is_off": false,
    "chars": 184,
    "tokens": 45,
    "uncut_chars": 184,
    "is_cut": false,
    "whole_by_off": false,
    "later_chars": 0,
    "later_tokens": 0,
    "most_chars": null,
    "most_tokens": null,
    "note": "its helpers' instructions; the helpers it can start",
    "if_off": "it won't get this text",
    "sized_at": null,
    "sized_elsewhere": false
   },
   {
    "name": "comms",
    "kind": "text",
    "route": "start-list",
    "is_known": true,
    "reason": null,
    "is_off": false,
    "chars": 1075,
    "tokens": 270,
    "uncut_chars": 1075,
    "is_cut": false,
    "whole_by_off": false,
    "later_chars": 0,
    "later_tokens": 0,
    "most_chars": null,
    "most_tokens": null,
    "note": "how it uses its mail",
    "if_off": "it won't be told how to use its mail, or who joins and leaves",
    "sized_at": null,
    "sized_elsewhere": false
   },
   {
    "name": "memory",
    "kind": "text",
    "route": "start-list",
    "is_known": true,
    "reason": null,
    "is_off": false,
    "chars": 272,
    "tokens": 70,
    "uncut_chars": 272,
    "is_cut": false,
    "whole_by_off": false,
    "later_chars": 0,
    "later_tokens": 0,
    "most_chars": 1200,
    "most_tokens": 300,
    "note": "past sessions and how to search them",
    "if_off": "it won't be told that it can search past sessions, or which ones were its own",
    "sized_at": null,
    "sized_elsewhere": false
   },
   {
    "name": "launcher",
    "kind": "text",
    "route": "launch",
    "is_known": true,
    "reason": null,
    "is_off": false,
    "chars": 234,
    "tokens": 60,
    "uncut_chars": 234,
    "is_cut": false,
    "whole_by_off": false,
    "later_chars": 0,
    "later_tokens": 0,
    "most_chars": null,
    "most_tokens": null,
    "note": "its name and instructions",
    "if_off": "it won't get this text",
    "sized_at": null,
    "sized_elsewhere": false
   },
   {
    "name": "comms",
    "kind": "tools",
    "route": "launch",
    "is_known": true,
    "reason": null,
    "is_off": false,
    "chars": 111,
    "tokens": 30,
    "uncut_chars": 111,
    "is_cut": false,
    "whole_by_off": false,
    "later_chars": 4656,
    "later_tokens": 1160,
    "most_chars": null,
    "most_tokens": null,
    "note": "its six message tools, once comms runs",
    "if_off": "it won't get this text",
    "sized_at": null,
    "sized_elsewhere": false
   }
  ],
  "total_chars": 1880,
  "total_tokens": 470,
  "at_least": false,
  "room_chars": 9500,
  "used_chars": 1535,
  "later_chars": 4656,
  "later_tokens": 1160,
  "unlisted": [
   "remote",
   "rounds",
   "turns"
  ],
  "reached": true,
  "own_files": {
   "is_known": true,
   "reason": null,
   "files": [],
   "total_chars": 0,
   "total_tokens": 0,
   "at_least": false,
   "gaps": []
  },
  "used_tokens": 380,
  "room_tokens": 2380
 },
 "start_cost_problem": null
}
```

(b) Codex that runs the tool by itself (headless `codex exec`, turns' Codex host not
there):

```text
at its start, about 0 tokens on codex (estimate):
  start text doesn't reach this launch
your own instruction files: none
not counted: Codex's own prompt and tools, other tools' servers
```

`start_cost` from `--json` (`start_cost_problem` is null):

```json
{
 "start_cost": {
  "harness": "codex",
  "rows": [
   {
    "name": "memory",
    "kind": "text",
    "route": "start-list",
    "is_known": true,
    "reason": null,
    "is_off": false,
    "chars": 0,
    "tokens": 0,
    "uncut_chars": 272,
    "is_cut": false,
    "whole_by_off": false,
    "later_chars": 0,
    "later_tokens": 0,
    "most_chars": null,
    "most_tokens": null,
    "note": "past sessions and how to search them",
    "if_off": "it won't be told that it can search past sessions",
    "sized_at": null,
    "sized_elsewhere": false
   }
  ],
  "total_chars": 0,
  "total_tokens": 0,
  "at_least": false,
  "room_chars": 9000,
  "used_chars": 0,
  "later_chars": 0,
  "later_tokens": 0,
  "unlisted": [
   "remote",
   "rounds",
   "turns"
  ],
  "reached": false,
  "own_files": {
   "is_known": true,
   "reason": null,
   "files": [],
   "total_chars": 0,
   "total_tokens": 0,
   "at_least": false,
   "gaps": []
  },
  "used_tokens": 0,
  "room_tokens": 2250
 },
 "start_cost_problem": null
}
```

## Test files added or changed

Added: `packages/launcher/tests/test_start_preview.py`,
`packages/launcher/tests/test_start_count.py`. Changed:
`packages/launcher/tests/conftest.py`, `packages/launcher/tests/test_start_kept.py`,
`packages/launcher/tests/test_cli.py`.

effort: high

# Cloud report: usage's `usage_cli` levels

Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f` (present in the clone after the
`ci/*` and `claude/*` fetch). Branch: `claude/cloud-uca-b2-usage-cli-levels`. One build
commit, then this report.

What was there at the start: the launcher's half (the `usage_cli` row, the stamp in
`option_stamps` at `CLI_USAGE_INTERFACE = 16`, the scrub, `own_sessions` at launcher
interface 9). Nothing of usage's half. Only usage's half and the launcher's tests were
built; no launcher source or doc changed.

## What was built, file by file

packages/usage:

- `src/moxi_usage/access.py` (new): `CLI_ENV = "MOXI_USAGE_CLI"`, `CLI_OFF`, `CLI_OWN`,
  `CLI_ALL`, `LEVELS`; `level(env)` (the value when exactly one of the three, `off` for
  any other value, None without the stamp); `COMMANDS`, every command's words with the
  parsed argument that holds its session at `own` (None for a command own never admits),
  a keep-sorted block; `command(parsed)`; `refusal(prog, words, session, env=)`, the line
  or None; `own_sessions(env)`, the launcher's interface 9 answer, or an empty set and
  why (busy, newer, any other error, all caught: never a traceback, never an admission);
  `print_refusal`; the refusal lines as constants; `is_refused(words, env=None)` and
  `wording(words, run=, person=, env=None)` for texts (level first, then turns'
  `refused_command` where turns is installed; a turns without it, or one that raises,
  refuses nothing).
- `cli.py`: `main` reads the level before anything: `off` refuses before parsing; `prices
  update` is parsed by its own parser, then refused at `own`; the other commands are
  parsed, then `own` asks `access.refusal` on the parsed verb and session. Two lines of
  module docstring. Nothing else in cli.py changed.
- `api.py`: docstring "interfaces 1 to 16", a paragraph on 16 after 15, a bullet on
  `CLI_ENV` beside the launcher's other stamps' names; `_HOMES` gains one line for the
  four names, home `access`.
- `module.py`: the comment's sentence on 16; `16,` in `INTERFACES`; `MOXI_USAGE_CLI` in
  `INTERNAL_ENV` and `SESSION_ENV`; `OPTIONAL["launcher"]` names this use; the comment over
  `INTERNAL_ENV` says the CLI reads one of them.
- `reports.py` (`read`: no index, older index), `points.py` (`_index_conn`), `models.py`
  (`read_snapshot`): each text through `access.wording`, byte for byte as before when
  nothing refuses. Imports are local to the branch that words the text.
- `doctor.py`: `rows()` now hands each row through `_for_reader`, the one place where a
  `fix` of `_INDEX` or `_PRICES_UPDATE`, and the index row's no-index words (now the
  constant `_NO_INDEX`), are worded for the user. The old body of `rows()` is `_rows()`,
  unchanged line for line, so the row functions other builds change are untouched.
- `pyproject.toml`: the comment on the `launcher` extra alone.
- `README.md`: "Who may run it" under Commands; a paragraph in "Stores and the doctor";
  "From Python" example and the line on 16; "1 to 16".
- `CHANGELOG.md`: one bullet, first under "## Unreleased".
- tests: `test_cli_access.py` (new), `test_contract.py` (a test for 16 after the one for
  15), `test_page.py`, `test_room.py` (the sets), `test_doctor.py` (`session_env`).

packages/launcher, tests only: `test_cli.py`, `test_compose.py`, `test_compose_env.py`,
`test_compose_plain.py`, `test_launch.py`, `test_lead_fleet.py`, `test_option_rows.py`,
`test_queue_marks.py`, `test_replay.py` (expectations hold the stamp), and
`test_usage_cli_row.py` (five tests against the real usage).

## Tests added and what they prove (packages/usage/tests/test_cli_access.py, 311 cases)

- the level: each word; empty, unknown, capitals, mixed case, leading and trailing space
  read as `off`; no stamp is no limit; no stamp with `CLAUDECODE=1` runs; an unknown value
  refuses with the off line.
- every command at no stamp and `all` (runs, launcher never loaded); at `off` (refused
  before parsing, launcher never loaded, `requests` with no SESSION too); at `own` with
  its own id, an earlier id and another run's id of its job (runs, launcher loaded at
  interface 9 once, `own_sessions` asked with this process's environment), another
  session's id (refused, second line), and each command own never admits, with an own and
  an empty set (refused, the launch log never read, the launcher never loaded); the id is
  compared as written.
- one test walks the verbs the parser really has (and `prices update`'s own parser) and
  fails when `access.COMMANDS` differs.
- an unknown verb is refused at `own`.
- stand-in launcher: empty set, `Busy`, `StoreTooNew`, `sqlite3.Error`, `OSError`,
  `StoreError`, any other error (each refused, the clause named, one line); no launcher;
  a launcher without interface 9.
- an admitted `requests` / `terms --session` still runs the pass unless `--no-pass`.
- the real launcher: a launch log written with the launcher's own `store.insert` /
  `set_state` in the test's state root; `MOXI_LAUNCHER_REQUEST` naming it; its id
  admitted, another launch's refused, an unknown request id gives the empty-set line.
- each refusal: exit 3, one line on stderr, nothing on stdout, with and without `--json`,
  whole text compared for off, own (four commands), empty, busy, too new.
- `--help` / `-h` at own exit 0 (top level, verbs, `points jobs`, `prices update`), and
  never load the launcher; at off they are refused; argument errors at own exit 2.
- each site of section 4 (7 texts: reports no index, reports older index, points older
  index, snapshot, doctor index row, doctor index fix, doctor prices fix): worded for the
  person at `off`, at `own`, and with no stamp under a stand-in turns whose
  `refused_command` refuses; as today, compared whole, with no stamp, at `all`, with a
  turns that admits, lacks the function, or raises.
- the helper reads the mapping it is given, else this process's; at `own` it reads the
  session a text's words name.
- a subprocess: with no stamp and at `all`, `main` imports neither `moxi_launcher` nor
  `moxi_turns`.
- held together with the real launcher (skipped where it isn't installed):
  `option_stamps({})` gives `off`; each level; `CLI_USAGE_INTERFACE == 16` and that
  interface carries `CLI_ENV`; the row's values are usage's `LEVELS`; the name is in the
  launcher's session env. The launcher is reached through `modules.load("launcher").api`
  (`.store`, `.catalog`, `.compose.common`), because usage's import contract forbids a
  test importing `moxi_launcher`.

packages/launcher/tests/test_usage_cli_row.py, with the real usage (skipped where usage
16 isn't installed): the interface asked for is 16 and carries `CLI_ENV`;
`option_stamps({})` is `off`; each level; the row's values are usage's three words;
`CLI_ENV` is in the launcher's `SESSION_ENV`.

`test_contract.py`: interface 16 loads with the four names, they are in `__all__`, the
name is in `INTERNAL_ENV` and `SESSION_ENV`, 17 doesn't load. `test_page.py`: 1 to 16 and
no other, 17 doesn't load.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12, synced with every package and extra)

- packages/usage, whole default suite: 2466 passed, 3 skipped (Windows and macOS path
  spellings in test_allowlist), 28 s wall (`-n 4`). The default `-m 'not browser and not
  slow and not build and not live'` applies.
- packages/usage browser: test_browser_blocks.py and test_browser_project_facts.py,
  `-m browser`: 8 passed, 21 s (a symlink folder for the pinned Chromium build 1248).
- packages/launcher, whole suite: 10844 passed, 2 skipped (needs node and npm ci; needs
  git 2.48), 4 min 28 s (`-n 4`).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release, pronouns,
  machine, times, reads pass).
- `moxi-dev check --only lint`: exit 1 for moxi-dev alone: deptry's known `_wmi` finding
  in packages/moxi-dev/tests/test_kit.py. usage and launcher pass.

The first full launcher run, before the test changes, failed the 38 tests listed below
and nothing else. A first static run failed the names step on two test names that said
"environment"; they were renamed. A first lint run found the access test importing
`moxi_launcher`; it now reaches the launcher through `modules.load`. A first usage run
failed test_keep_sorted on the order of `COMMANDS`; fixed.

Five runs of test_cli_access.py under `-n 2` (it starts a subprocess): 311 passed each
time, in 8.3, 3.9, 24.8, 3.8 and 3.7 s.

## Launcher tests changed, and why

Every one compared a whole stamp dict or launch environment, which now holds
`MOXI_USAGE_CLI: off` because the real usage beside the launcher offers 16. Only the
expectation changed; no stand-in was added or removed.

- test_compose_env.py: test_the_retired_subconscious_rows_stamp_nothing,
  test_a_launch_stamps_the_grant_only_with_turns, test_the_rows_that_stamp,
  test_the_childs_env_is_the_scrubbed_caller_with_the_stamps,
  test_a_row_recorded_with_the_retired_compact_stamps_no_crossing,
  test_a_relaunch_launch_crosses_at_its_warn_at,
  test_a_relaunch_launch_that_cannot_recycle_itself_is_not_stamped,
  test_a_relaunch_launch_where_slots_do_not_run_is_not_stamped,
  test_a_relaunch_launch_with_no_notes_dir_is_not_stamped,
  test_a_config_naming_a_default_mark_moves_no_launch_mark,
  test_a_stop_stamps_its_mark_and_the_launchs_handoff_dir,
  test_a_stop_where_slots_do_not_run_is_not_stamped,
  test_a_usage_without_the_stop_gets_no_stop_stamps (it takes away interface 3 only, so
  16 still stamps).
- test_lead_fleet.py: test_on_it_stamps_fleets_variable_and_off_it_stamps_nothing,
  test_a_replayed_row_for_a_fleet_removed_since_stamps_nothing.
- test_queue_marks.py: test_the_queue_stop_stamps_its_mark_way_out_and_hand_off_file.
- test_replay.py: test_a_launch_at_the_shipped_off_is_not_told_after_its_relaunch,
  test_a_relaunch_launch_is_told_after_its_relaunch,
  test_a_seat_row_with_no_mark_of_its_own_replays_with_none.
- test_option_rows.py: test_the_option_stamps.
- test_cli.py: test_preview_json_is_one_object_with_argv_and_env (the env's names).
- test_compose.py: test_every_claude_row_composed_at_once_in_its_order.
- test_compose_plain.py: test_compose_picks_the_general_composer_for_a_plain_harness,
  test_compaction_off_composes_a_modes_control_and_drops_the_warning.
- test_launch.py: test_a_terminal_launch_becomes_the_harness.
- Tests that take usage away (e.g. test_a_value_for_a_module_that_cannot_load_is_not_stamped,
  test_a_usage_without_the_queue_stop_gets_no_queue_stamps) still expect no stamp and were
  not touched.

Other packages: grep for `option_stamps`, `MOXI_LAUNCHER_REQUEST` and `MOXI_USAGE_` in
their tests finds cache/tests/test_api.py and rounds/tests/test_claim.py, which set the
request stamp but compose no launch; comms and memory tests that load the launcher
compose no launch either. None changed.

## The refusal lines, as printed (`moxi usage`)

    moxi usage: refused: this agent's launch sets usage_cli = off. Usage numbers are for the user to read at their own terminal; the launcher's queue reads the limits itself and starts or holds work on its own, so no agent needs them.
    moxi usage points jobs: refused: usage_cli = own admits only commands that name this agent's own session (context, restart-point, marks or requests with its id, terms --session with it). Account-wide numbers are for the user to read at their own terminal; the launcher's queue reads the limits itself.
    moxi usage context: refused: usage_cli = own, and the launch log knows no session id of this agent's launch, so no session is its own here.
    moxi usage context: refused: usage_cli = own, and the launch log was busy; try again, so no session is its own here.

(StoreTooNew: `..., and the launch log was written by a newer launcher, so no session is
its own here.`; another error: `..., and the launch log can't be read: <the error's words
on one line>, so no session is its own here.`)

A doctor row at `off`, printed from `doctor.rows()` with no index:

    Row(module='usage', name='index', state='ok', detail='no token index yet: the user builds it with moxi usage index at their own terminal, and each report builds it first', fix=None, needs=None)

and a row whose fix is the index command becomes `fix='the user runs moxi usage index at
their own terminal'`.

## Readings a to h

- a (minor): as given. `off` returns before any parsing; `--help`, `-h` and a bare `moxi
  usage` exit 3.
- b (minor): as given. `accounts` is in `COMMANDS` with no session: refused at own.
- c (minor): as given. `context` with no SESSION at own is refused (3) with the second
  line before `_context` would exit 2.
- d (minor): as given. A command own never admits gets the second line and the launcher
  is not even loaded, whether its set would be empty or not (tested both ways).
- e (minor): as given, and wider by one step: `own_sessions` failures are caught as any
  `Exception`, so no error at all reaches a traceback; Busy and StoreTooNew get their
  own clauses, everything else `the launch log can't be read: <words>`, whitespace folded
  to one line, the type's name where the error has no words.
- f (minor): as given. `is_refused` / `wording` read the `env` given, else `os.environ`;
  `main` reads `os.environ`. `models.read_snapshot` has no env and reads the process's.
- g (minor): estimates.py, mark.py, stop.py and ceiling.py untouched. The words a session
  is told come from `estimates._remedy(table, env, now)` through `estimates.words`, which
  is reached two ways: `estimates.apply(..., env=env)`, called by mark.py's listener
  (`estimates.apply(point, hard_mark=..., reported_window=..., provider=..., env=env)`),
  and `estimates.sentence_of(kept, env=None)`, called with no env by stop.py's
  `estimate_sentence(held)` and ceiling.py's `_estimate_sentence(kept)`. For the helper to
  read the session's own stamp, `_remedy` would ask `access.wording` with that `env`;
  mark.py's call must hand the session's environment (the event's), and stop.py's and
  ceiling.py's `sentence_of` calls would have to gain `env=` with the guarded session's
  environment (stop.py has `session_env` at hand beside `stop_text(session_env, env)`;
  for the ceiling I did not check that its text's builder holds the session's env). Proposed words, still ending with the command:
  run: `for the real numbers run moxi usage prices update` (today's);
  person: `for the real numbers the user runs, at their own terminal, moxi usage prices update`.
- h (minor): the doctor's `the snapshot `moxi usage prices update` wrote` stays.

Other decisions:

- i (minor): the Busy line keeps the empty-set line's frame, so it reads `..., and the
  launch log was busy; try again, so no session is its own here.` The brief says the
  clause after `and` changes; I kept `, so no session is its own here.` for all three.
  If the lead wants the frame dropped for Busy, it is one constant (`NONE_OWN_LINE`).
- j (minor): `COMMANDS` is a keep-sorted block, so a verb another build adds sorts into
  its own gap; `command()` finds a verb's child verb as `<verb>_verb` (how `points
  jobs` is parsed), so a later child of `points` is sorted by the table test.
- k (minor): the launcher extra's floor stays `moxi-launcher>=0.1.5`; with a launcher
  older than interface 9, own admits only `--help` (no floor raised, as the rules say).
- l (minor): the helper for texts also reads, at own, the session a text's words name
  (first non-option word after the verb, `--session`'s value for terms); none of today's
  texts names a session, so this only keeps the helper true to `main`'s decision.
- m (minor): `models.read_snapshot` is also reached by the page server's model table.
  The page server is not stamped and carries no turns refuse stamp, so its words are
  unchanged; were it started from inside a launched session it would inherit the stamp
  and word the snapshot note for the user.

## README table, row by row, against the launcher

- Claude Code, Pi: the launch mints the id (`ctx.session_id`, recorded by `store.insert`),
  a resume learns its id (`learn_session(..., "resume")`), and turns' ready listener
  (`listen_ready._record`) learns each later id, a `/clear`'s included, while its
  endpoint holds the launch. On Windows, a Claude endpoint replaced after a `/clear`
  takes the launch only `by parent` (`store.claim` / `is_launch_parent`), and the row's
  pid there is the launcher's own process or a wrapper (`first.host_where`'s note), so
  the new endpoint can't claim it and the id isn't learned. Holds for Claude Code; for Pi
  I could not find a Windows-specific path in the code and took the row from the brief.
- Codex, OpenCode, Copilot under turns' host: the id is learned by the sender
  (`first.learned_by`, tick.py's `learn_session(..., "sender")`); Codex's host needs Unix
  sockets, which Windows Python lacks (compose/codex.py `cache_row_problem` and its
  notes). Holds.
- Codex in exec mode, a host harness without turns: the launcher README and `api.launch_kind`
  say such a launch never learns an id. Holds.
- the `acp` target: `listen_ready._source` records the ACP host's id as `acp`, and
  `store.claim` moves an acp claim by a known id. Holds where the host runs.
- Grok, Muse in plain mode, Antigravity: a plain harness's launch has no session id
  (`target.py`'s note; the launcher README's plain-harness part). Holds.

## Every line that pins or names the interface number

- packages/usage/src/moxi_usage/module.py:26-29 (the comment: `#: \`SigninResult\`.` then
  `#: Interface 16 is 15 plus \`CLI_ENV\`, ...` and `#: and its three words ... A caller
  that needs a name`), :46 `    16,`.
- packages/usage/src/moxi_usage/api.py:1 (`usage's interfaces 1 to 16`), :44-46 (the
  paragraph on 16), :227-231 (the `CLI_ENV` bullet), :373 (`**dict.fromkeys(("CLI_ALL",
  "CLI_ENV", "CLI_OFF", "CLI_OWN"), "access"),`, after the "signin" line).
- packages/usage/README.md:1784-1786 (the `# interface 16` example), :1789 (`usage offers
  interfaces 1 to 16`), :1818-1819 (`Interface 16 adds ...`, after 15's line).
- packages/usage/CHANGELOG.md:9 (`Interface 16 adds`).
- packages/usage/tests/test_page.py:377 (name `..._1_to_16_...`), :380 (set), :381 (loop),
  :385 (`interface=17` doesn't load), :386-388 (what 16 adds).
- packages/usage/tests/test_room.py:523 (set).
- packages/usage/tests/test_contract.py:65-77 (the test for 16, with `interface=17`).
- packages/usage/tests/test_cli_access.py:675 (`CLI_USAGE_INTERFACE == 16`).
- packages/launcher/tests/test_usage_cli_row.py:243 (`CLI_USAGE_INTERFACE == 16`).

## Scan

The scan's exit code and output are in the final message of this session (this report
is committed before the scan runs over it).

## For the lead

- Deploy: none. No config, setting or store change. Once this usage is installed beside a
  launcher with the row, every new launch is stamped, and an agent whose launch leaves
  `usage_cli` unset is refused `moxi usage` (the CHANGELOG says so).
- Owed on Windows and macOS (not run here): packages/usage/tests/test_cli_access.py,
  test_contract.py, test_page.py, test_room.py, test_doctor.py; packages/launcher/tests/
  test_cli.py, test_compose.py, test_compose_env.py, test_compose_plain.py,
  test_launch.py, test_lead_fleet.py, test_option_rows.py, test_queue_marks.py,
  test_replay.py, test_usage_cli_row.py. Nothing in them is Linux-only: the subprocess
  test uses `sys.executable` and a script in tmp.
- Merges: the interface lines above are where the 17, 18 and 19 builds meet this one.
  The doctor change is in `rows()` and two new functions above `_rows()`; the row
  functions are untouched apart from the index row's no-index words, now `_NO_INDEX`.
- Sandbox only: `uv run --locked` (the static and lint checks) re-syncs the venv; the
  suites were run after `uv sync --locked --all-packages --all-extras --all-groups`.

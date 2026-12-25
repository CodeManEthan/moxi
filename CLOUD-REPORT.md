effort: high

# memory: Copilot sessions and their helpers, Grok helpers under their parent

Start commit: `418dc17c0114805a85ec326dfb22c8a0cdee8dc4` (origin/ci/main, 2026-12-24,
"Merge branch 'loadout-asks-the-placer'"). Branch: `claude/cloud-acp-b47-memory-helpers`.
Nothing of this work was in the start commit: memory had no `copilot` harness, no key
parser for `events.jsonl#<agent>`, and filed a Grok helper by the walk under its own id
as its own agent. Every point of the text is built; no point contradicted the code.

## What was built, file by file

- `packages/memory/src/moxi_memory/ingest.py`
  - `WHOLE_READ["copilot"] = 21`; `AGENT_FILES = {"claude": "audit.jsonl", "copilot": "events.jsonl"}`.
  - `source_key`: a Copilot source with an agent is `<path>#<agent id>`; the main agent's is the path.
  - `split_key(harness, skey)`: the one key parser. Splits at the last `#` only when the part
    before ends in a path part named `AGENT_FILES[harness]` (`/` or `\` end a part, on any
    system) and the part after holds no `/` or `\`; else `(skey, None)` (OpenCode included).
    `_key_path`, `_lookup`, `_gone` (now takes the harness), `_is_audit_subagent_key`,
    `_is_subagent_key` (was `_claude_subagent`; also true for a Copilot helper key) and
    `snapshot_index._source_file` use it.
  - `Tree` (what a subagent read met: named keys, whole, failed); `read_subagents` returns
    it and takes `header` (a stand-in header for every helper, so a Copilot helper costs no
    head read of its own) and `reuse` (the value each helper's read stores).
  - `read_source` / `_read_whole` return whether the read succeeded and take `reuse_known`,
    so a whole read can store no reuse value on purpose.
  - `read_copilot`: the one function that reads a Copilot file, used by the walk (listed
    entries and `_retry`'s sources), `read_session` and `_read_waiting`. Reuse value taken
    once before anything is read; with the setting on every helper first (to any depth,
    via `read_subagents`), then the main agent, each its own transaction with that value;
    the main source stores no value when a helper read failed or a listing was not whole
    (unreadable, a part it couldn't read, `MAX_DEPTH`). After a successful main read with
    every listing whole, `_take_out_helpers` removes rows, tails, secret-path calls and the
    `sources` row of each `<path>#<agent>` of the session no listing named.
  - Grok: `grok_parents` (one `corpus("grok", heads=False)` per run, lazy), `grok_main`
    (topmost parent, climbing at most `MAX_DEPTH`), `grok_role` (asked by `classify` alone:
    listed parent → `Role(top parent, own)`; else the session the index files the source
    under (`sources.session_id`, in a rebuild `prior`) when it isn't its own id; else a
    session), `_filed_under`, and `grok_moved` (the walk's sweep of stored Grok sources,
    called in `_walk_harness` after the folders are listed: setting on → read again whole;
    off → rows, tails, secret calls, `sources` row out; both → `table.remove` of the
    helper's own session-table row).
  - Module text: "Files read whole" names Copilot; new paragraphs "Copilot sessions" and
    "Grok helpers"; "Which sources" says subagents carry their own agent id. Docstrings of
    `key_range`, `rebuild_waiting`, `read_session` and every changed function. `split_key`
    added to `__all__` (next to `source_key`).
- `table.py`: `remove(conn, harness, session_id)`, in the sorted `__all__`, and the module
  text's "Who writes what".
- `snapshot_index.py`: `_source_file` delegates to `ingest.split_key` (lazy import).
- `settings.py`, `settings.toml` (default and doc), `connector/tool.py` (`HARNESSES`, the
  tool's description): `copilot` last.
- `README.md`: the opening list, `--harness`, "What each session gets", the subagents
  paragraph (Grok, Muse, Copilot, Antigravity; what the walk does with a Grok helper's old
  rows with the setting on and off; a Copilot helper whose parent can't be told is not
  indexed), the section now headed "Grok, Muse, Antigravity and Copilot files" (Copilot's
  per-agent read, interface 21, `--add copilot`), the settings row, the connector's
  `harness` values.
- `CHANGELOG.md`: one bullet at the top of Unreleased.

Source files the text didn't foresee: `cli.py`, `doctor.py`, `setup.py` (their module texts
name the harnesses `status.left_out` hides: "Grok, Muse or Antigravity" now includes
Copilot, since `WHOLE_READ` gains it) and `search.py` (the `harness` values in `search`'s
docstring).

## Tests

Added: `packages/memory/tests/test_ingest_helpers.py` (48 tests). Changed:
`test_cli.py`, `test_connector.py`, `test_cowork_memory.py`, `test_doctor.py`,
`test_ingest_whole.py`, `test_settings.py`, `test_setup.py`.

Each new test, what it proves, and its failing line at the start commit:

| test | proves | at the start commit |
|---|---|---|
| `test_every_read_files_each_copilot_agent_under_the_session_on_its_own[walk, rebuild, all, turn, gone]` | each read gives the main agent's, the helper's and its helper's rows, all under the session id, each under its own agent id and `sources` key, each text once; no row for a prompt Copilot wrote for a helper; no tail and no session-table row for a helper | `:92` `assert srcs == {...}` (only the path) |
| `test_with_subagents_off_a_copilot_session_gives_its_main_agents_rows_alone[walk, rebuild, turn]` | setting off: the main agent's rows alone (a guard: passes at the start) | passes |
| `test_a_change_replaces_each_copilot_agents_rows_and_leaves_the_others` | a helper's read leaves the main's rows as they are, and the other way round | `:130` KeyError (no kid rows) |
| `test_a_helper_gone_from_the_copilot_file_leaves_the_index` | a helper no longer in the file leaves rows and `sources` | `:151` |
| `test_a_copilot_helper_whose_read_failed_is_there_after_the_next_walk[walk, turn]` | a failed helper read stores no main reuse value; the next walk, file unchanged, reads it; the main rows stay | `:175` |
| `test_a_child_killed_between_two_copilot_agents_leaves_the_file_to_be_read_again` | helpers first, main last: a kill between agents leaves the main's old value | `:204` DID NOT RAISE |
| `test_a_waiting_copilot_helper_is_read_once_its_root_answers` | waits by its session id while the folder doesn't list; read once it does | `:236` |
| `test_a_waiting_copilot_helper_stops_waiting_when_subagents_go_off` | cleared with the setting off, even with the folder offline | `:252` |
| `test_a_source_key_is_taken_apart_after_its_files_own_name_alone[17 rows]` | the parser table: plain main, helper, both under a `#` folder, a folder named `events.jsonl#x`, Claude's audit form, an OpenCode key, POSIX and Windows paths; `_source_file` gives the same | `:291` no `split_key` |
| `test_every_read_files_a_grok_helper_under_its_parent[walk, rebuild, turn parent, turn helper]` | the helper's rows are under the parent with its own id as agent; no tail, no session-table row | `:336` (filed own/own); `turn` for the parent passes at the start (guard) |
| `test_a_read_of_a_grok_helpers_own_id_reads_nothing_with_subagents_off` | `--turn` of the helper's id with the setting off reads nothing | `:358` |
| `test_a_grok_helpers_rows_from_before_are_put_right[before × walk/rebuild × on/off]` | an index holding the helper as a session (rows, tails, `sources` with the file's own reuse, session-table row) or under its own id as agent, last walk after the file's time: on → each text once under the parent, no tails, no table row; off → nothing of the helper, the parent's rows as they were; a second walk writes nothing | `:336` (on), `:397` (off, walk); the rebuild with the setting off passes at the start (guard) |
| `test_a_grok_helper_under_its_parent_stays_when_subagents_go_off` | its rows stay | `:414` |
| `test_a_grok_helper_stays_under_its_parent_when_the_parents_files_are_gone` | parent's folder removed, setting on: walk, walk after the helper grew, `--all`, rebuild: under the parent each time, each text once, no table row | `:336` |
| `test_a_grok_session_with_no_tie_or_one_that_cant_be_read_stays_a_session` | guard: no tie, and a broken `meta.json`, stay sessions by walk, rebuild and `--all` | passes |

Each rule was also checked red on its own, by disabling it in the built code: no "no reuse
on failure" (2 tests red), no pruning (1), main read before helpers (1), no Grok sweep (4:
the walk cases; rebuild cases are carried by `classify`), no stored-session fallback (1),
copilot left out of `_is_subagent_key` (1), no `/`-in-agent check in `split_key` (1).

Pinned test lines changed (only what this work changes):
- `test_cli.py:507-514`: the backlog dict gains `"copilot": 0`; the comment and the
  names tuple gain Copilot.
- `test_connector.py:182-183`: the `harness` enum gains `"copilot"`.
- `test_cowork_memory.py:148-152, 167`: `_claude_subagent` → `_is_subagent_key`;
  `_gone(key)` → `_gone("claude", key)`.
- `test_doctor.py:306, 308`: the comment, and `"copilot"` joins the set without a store;
  `:317` renamed `test_no_row_names_one_of_the_three_...` → `..._one_of_the_four_...`;
  `:324` the names tuple gains `"copilot"`.
- `test_settings.py:40-41`: the default list gains `"copilot"`.
- `test_setup.py:79` the names tuple, `:140-141` the set and its comment gain Copilot.
- `test_ingest_whole.py`: its module text, `every` and `config()` gain `copilot`, and
  `session()` makes a Copilot session through `T.CopilotSession` (new `copilot_session`),
  so every `@every` test now also proves its claim for Copilot.

Tests whose claim changed: those of `test_ingest_whole.py` under `@every` (now also for
Copilot), and `test_doctor.py`'s renamed test (four harnesses where it said three).
No test was removed, loosened or skipped. No test of mine waits on time, a process or a
socket, so no five-times runs were needed.

## Suites run

`packages/memory`, whole, `uv run --locked --all-packages pytest -n 4`, in 9 parts of up
to 5 files, as an ordinary user with umask 022, on the final code:
220 + 160 + 229 + 126 + 102 + 159 + 171 + 106 + 93 = **1366 passed, 4 skipped, 0 failed**,
about 65 s wall. The 4 skips are `test_snapshot_sandbox_run.py` (bubblewrap is not on this
sandbox's PATH).

At the start commit with these tests: 54 failed, 351 passed over the touched files
(`test_ingest_helpers`, the pinned files, `test_ingest_whole`).

`moxi-dev check --static`: exit 0 (an earlier run named two of my test names for "folder";
renamed). `moxi-dev check --only lint`: exit 1 for the known deptry `_wmi` finding in
`packages/moxi-dev/tests/test_kit.py` alone; memory's lint (contracts, deptry) passes.

## Reads and listings

- A walk over a changed Copilot file with two helpers (a helper and its helper), setting
  on: 1 `corpus` listing (it reads the main's head), 3 `subagents` listings (main, kid,
  grand) and 3 reads (`records_since`, one per agent, each that agent's lines alone). With
  the setting off: the listing and 1 read. An unchanged file: the listing alone.
  `--turn` adds the head read `read_session` makes for every harness.
- A walk over a Grok folder with no change: 2 `corpus` listings (the walk's, and the
  parent map's with no time filter and no heads), 0 reads. With no Grok source in the
  index the map isn't listed unless a source is classified.

## Choices

- `split_key` is public in `ingest.py` (in `__all__`); `snapshot_index` imports it lazily, as
  it imports `COMPRESSED`. Minor.
- A Copilot helper's read takes its session's header in place of a head read of its own
  (rule 2: one read per agent). The main agent keeps the head read the walk's listing or
  `read_session` makes for every harness. Minor.
- A listing's unreadable part (a helper whose parent can't be told) leaves the main source
  with no reuse value but is not recorded as an error in the folder, so the folder still
  answers and nothing waits on it, as `read_subagents` treats parts today. Minor.
- Reaching `MAX_DEPTH`, or a helper whose header is missing, counts as a listing not read
  whole: no reuse value stored, nothing pruned. Minor.
- Helpers are pruned only after the main agent's read succeeded. Minor.
- `read_session` takes a Copilot file's reuse value before its head read. Minor.
- The Grok map lists every folder with `corpus(..., heads=False)`; a folder that isn't
  `ok` gives no entry, so its sources are left alone. The sweep runs only when the index
  holds a Grok source, after the walk's listing of the folders and before its reads, and
  acts only on a source whose folder this walk listed and that isn't offline. Minor.
- The sweep's re-read with the setting on takes no header: its rows' label comes from the
  parent's session row or this run's label for it. Minor.
- With the setting off, a source the sweep takes out counts as found and not read
  (`passed`), so a waiting entry for it clears. Minor.
- The README section heading "Grok, Muse and Antigravity files" now names Copilot; nothing
  in the repo links to its anchor. Minor.
- `CHANGELOG`: one bullet covering both parts. Minor.
- Two test names avoid the word "folder" (the names check refuses it). Minor.
- Antigravity's walk/parent-read difference is left as it is, as the text asks; the README
  says what holds for it.

Nothing is foreclosed. No interface number raised; no change outside packages/memory.

## Deploy steps

None: no schema step, no store migration. A config that doesn't set `harnesses` reads
Copilot from the next walk; one that sets it keeps its list (`moxi config set memory
harnesses --add copilot`). The first walk after the update puts the old Grok helper rows
right (on: moved under the parent; off: taken out).

## Not done here

A run of the real Copilot or Grok, a walk over a real index, and the changed test files on
Windows and macOS.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 418dc17c0114805a85ec326dfb22c8a0cdee8dc4 .`
over both commits and the tree: exit 0, no finding printed (only uv's build lines). My own
read of `git diff 418dc17c0..HEAD`: no home path but the example `/home/you` and
`C:\Users\you`, no machine or user name, no token or key; the commit messages carry no
session link.

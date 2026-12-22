# Cloud report: Codex 0.172.0 rollout lines

Start commit: `b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555` (present after the `ci/` and
`claude/` fetch). Branch: `claude/cloud-crl-b1-codex-rollout-lines`. Build commit: the one
before this report's commit.

Nothing of this was at the start commit: the lists named 0.153.0 alone, `FRESH_KINDS` had
no `additional_tools`, the doctor had no notice and the builder wrote the thread's own id
at `session_id` in every record.

## The source, checked

I reached github.com/openai/codex through the proxy (raw files at tags `rust-v0.153.0` and
`rust-v0.172.0`, read in a scratch folder outside the repo; nothing copied or run). Each
point given holds:

- `SessionMeta` at 0.172.0 adds exactly `account_scoped` (skipped when false),
  `creator_user_id`, `creator_account_id` (skipped when None), `attached_thread` (skipped
  when false) and `runtime_workspace_roots` (skipped when None). The field order matches
  the order seen on line 1. `session_id`'s comment is "equal to the root thread's ID".
  `dynamic_tools`, `selected_capability_roots` and `memory_mode` are in both versions.
- `rollout/src/policy.rs`: `should_persist_response_item` gains `AdditionalTools` (false
  at 0.153.0) and `ConfigurationUpdate`. `persisted_rollout_item` persists
  `RetainedContext` and `DynamicToolsUpdated` always. `persisted_event_msg` keeps the
  same event set as 0.153.0's `should_persist_event_msg`. One new thing:
  `item_completed` now goes through a helper that can cut a long MCP result or command
  output to 64 KiB for persistence. The line kind is the same.
- `history/src/rollout_payload.rs`: the wire enum is snake_case-tagged
  (`retained_context`, `dynamic_tools_updated`). Only the `ResponseItem` variant has the
  optional top-level `metadata`.
- `RetainedContextEvent` is snake_case-tagged with `accepted_file_audio`,
  `verified_answer` and `delivered_assistant_message`. Its comment says "Sparse,
  model-invisible updates. Only the host may produce these records."
- `ResponseItem::ConfigurationUpdate { reasoning }` is "A durable input control
  interpreted by the backend at its position in history."

## The lists' new entries and where each comes from

| entry | list | from |
|---|---|---|
| `0.172.0` | `CHECKED_VERSIONS` | both |
| `additional_tools` | `RESPONSE_KINDS` | seen in a rollout; in the source (checked) |
| `configuration_update` | `RESPONSE_KINDS` | source alone (checked) |
| `retained_context` | `TOP_KINDS` | source alone (checked) |
| `account_scoped` | `META_KEYS` | seen; source (checked) |
| `runtime_workspace_roots` | `META_KEYS` | seen; source (checked) |
| `creator_account_id` | `META_KEYS` | source alone (checked) |
| `creator_user_id` | `META_KEYS` | source alone (checked) |

`EVENT_KINDS` and `HISTORY_MODES` are unchanged. `dynamic_tools_updated`,
`inter_agent_communication`, `security_risk_score` and `realtime_item` stay off
`TOP_KINDS`. The twelve keys that stay off `META_KEYS` are held in one private tuple,
`codex._KNOWN_UNLISTED_KEYS`.

## What was built, file by file

packages/sessions:
- `src/moxi_sessions/codex.py`: the lists above, with comments saying which version and
  which evidence (rollout or source) each entry rests on. `_KNOWN_UNLISTED_KEYS`. A new
  section at the end, "what a later Codex writes": `_newer_unknowns(root)` returns a
  `_Newer(version, kinds, keys)` or None. Helpers: `_newest_rollouts`, `_bounded_lines`,
  `_line_one`, `_later_version`, `_unknowns`. Every name is private, so the API gains no
  public name. Recognition goes through the mapping itself (`line_records`), so the
  notice and the mapping can't disagree.
- `src/moxi_sessions/doctor.py`: `_codex` calls `codex._newer_unknowns` and adds the row's
  words (`_newer_notice`, `_listed`, `_plain`). It also has a docstring paragraph under
  `warn`. The imports warning keeps its words and comes first.
- `src/moxi_sessions/testing/codex.py`:
  - `spawn_meta(..., root_thread=None)` puts the root at `session_id`.
  - `CodexRollout.root_thread` is passed down by `spawn`, and `request` writes it at
    `session_id`.
  - A `cli_version` of 0.172 or later writes 0.172.0's shape: `account_scoped` first and
    `runtime_workspace_roots` after `cwd` on line 1, and `metadata` on every
    `response_item`.
  - New `additional_tools()` method. Docstrings name both versions.
  - The default's output is unchanged, byte for byte.
- Tests: `tests/test_codex_shape.py`, `tests/test_doctor.py`, `tests/test_testing_codex.py`
  and `tests/test_read.py` (the page's part).
- `README.md`: one paragraph after the "Nothing is dropped" paragraph.
- `CHANGELOG.md`: one bullet.

packages/cache:
- `src/moxi_cache/codex.py`: `FRESH_KINDS` gains `response_item/additional_tools`, and
  nothing else changes. The failing test came first: before the change,
  `test_a_new_thread_in_0_172_0s_shape_is_fresh` failed (`unknown` for 0.172.0).
- `tests/test_codex_clock.py`: new tests in one block beside the fresh ones, and
  `test_the_lists_are_pinned` updated.
- `CHANGELOG.md`: one bullet. README unchanged, since no sentence there became wrong.

No other file was needed.

## Tests added and what each proves

cache, `tests/test_codex_clock.py`:
- `test_the_shape_of_0_172_0_is_written_as_seen`: the fixture has the four line-1 keys,
  `additional_tools` as line 3 and `metadata` on response items.
- `test_a_thread_in_0_172_0s_shape_reads_as_in_0_153_0s` [warm|cold × settings|to-line-1]:
  the same verdict, code, age, key and lifetime in both shapes, including when the read
  goes back to line 1 (no settings line, so the scan meets `additional_tools`).
- `test_a_new_thread_in_0_172_0s_shape_is_fresh`: `fresh` in both shapes.
- `test_lines_0_172_0_adds_leave_a_thread_readable` [configuration-update|retained-context]:
  still `warm`.
- `test_a_dynamic_tools_update_is_unrecognised`: `unknown`, `unrecognised`.
- `test_a_spawned_thread_of_0_172_0_is_not_whole` [own-turns|parents-turns]: `unknown`,
  `not-whole`. The parents-turns case copies the parent's `session_meta` as line 2 and
  sets `subagent_history_start_ordinal` 21.
- `test_each_key_off_the_list_alone_on_line_1_is_not_whole`, one case for each of the
  twelve keys.
- `test_the_lists_are_pinned`, updated.

sessions:
- `test_codex_shape.py`:
  - `test_the_new_lines_of_0_172_0_are_recognised_with_their_metadata`: the three new
    kinds are recognised, `metadata` is in `extra`, and the creator keys aren't in
    `unlisted_keys`.
  - `test_a_dynamic_tools_update_stays_unrecognised`.
  - `test_the_new_line_1_keys_are_listed_and_the_ones_off_the_list_are_not`: the twelve
    are named in order, the four new ones aren't, and the creator id stays in `extra`.
  - `test_a_0_153_0_rollout_maps_as_it_always_has`: `every_kind_rollout`'s
    (kind, raw_kind) list is pinned, every `other` is recognised and `unlisted_keys` is
    empty. 0.153.0's spawned/forked keys are still named. It passes against the start
    commit's `codex.py` too (run by swapping the file in and back).
- `test_doctor.py`:
  - unknown kind warns, and so does an unknown key.
  - Both in three sessions across three day folders, plus a malformed line, give one row
    naming both.
  - At most five names, then "and 2 more".
  - A later version whose lines are all known is `ok`.
  - Listed (0.153.0, 0.172.0) and older (0.150.0, 0.145.0) versions are `ok`.
  - A later version's spawned thread (with `attached_thread`, `history_base`,
    `memory_mode` and the rest) is `ok`.
  - The newest of a listed version, over three older unlisted ones, is `ok`.
  - Only the bound and the five files are read: seven files, opens counted through a
    stand-in `open` (exactly 5, the newest among them), each read at most 256 KiB. The
    unknown kind past the bound in the newest isn't seen, and neither is the one in the
    seventh file.
  - A compressed newest file is passed over: the next one is read and warns.
  - A line that doesn't decode, invalid UTF-8 and an empty newest file raise nothing.
  - Odd version, kind and key names aren't printed, and no line content is in detail or
    fix.
  - The imports warning still shows first.
- `test_testing_codex.py`:
  - `session_id` and `thread_id` on the line 1 and records of the root, a child and a
    grandchild.
  - The 0.172.0 shape: key order, `additional_tools` and `metadata` sequence.
  - The default's text for a user's thread has the same sha256 at the start commit and at
    the tip (it hashes `text()`, so line ends on Windows can't change it).
- `test_read.py`, `test_a_rollout_of_codex_0_172_0_shows_every_line_as_recognised`:
  through `view.whole` (the rows the page and `moxi sessions read` send), no row is
  `recognised: false` and no text line says "Unrecognised record". The header's
  `unlisted_keys` is `()`, and the creator account id is in no row.

No test waits on time, a process or a socket, so no five-times run was owed.

## Suites run (Linux sandbox, as a non-root user, umask 022, UV_PYTHON=3.12)

- packages/sessions, whole: 2416 passed, 10 skipped (Windows-only tests), 28 s wall.
- packages/cache, whole: 953 passed, 8 skipped (Windows-only), 12 s.
- Unchanged files that use `CodexRollout`/`spawn_meta`:
  - usage: 13 files, 815 passed.
  - memory: 6 files, 265 passed.
  - launcher: `test_pin.py`, 27 passed.
  - rounds: `test_settler.py`, 21 passed.
  - comms and turns have none.
- `uv run --locked moxi-dev check --static`: exit 0 (refs, names, ruff, renames, pronouns,
  machine, times, reads all pass). An earlier run caught two of mine, both fixed:
  persisted_event_msg cited in backticks (now plain text, no `.refs-allow` row) and a
  nested function's parameter named `folder`.
- `uv run --locked moxi-dev check --only lint`: exit 1 only for the known deptry `_wmi`
  finding in packages/moxi-dev/tests/test_kit.py. sessions and cache lint clean.

No failures caused by this change.

## Which tests relied on the builder's old `session_id`

None. usage `tests/test_mark.py` spawns one child and passes with the child's records now
naming the root. usage reads requests by the source, not the record's `session_id`.
sessions `tests/test_read_session.py` passes unchanged. cache's `_own` requires
`session_id == thread_id` in a record, which a real spawned thread's records don't meet.
That code was already right about real rollouts, and spawned threads read `not-whole`
first anyway.

## The four readers over a 0.172.0 rollout (run, not only read)

This was run in a throwaway home with rollouts the builder wrote: a user thread in each
shape, and a 0.172.0 child spawned with its own turn.
- **cache**: at the start commit, the 0.172.0 user thread read
  `unknown [not-whole]: this rollout is not the thread's whole history`, because the new
  keys landed in `unlisted_keys`. At the tip it reads `warm`, as the 0.153.0 thread does.
  It is the only reader that judges by recognition or `unlisted_keys`. A new 0.172.0
  thread before its first request now reads `fresh` (test).
- **Sessions page and `moxi sessions read`**: at the start commit
  `response_item/additional_tools` was an `other` row with `recognised: false` ("not
  recognised: ['response_item/additional_tools']" in the run below), shown as
  "Unrecognised record". The new keys were in the header facts' `unlisted_keys`. At the
  tip it is a "Record" row and `unlisted_keys` is empty. Nothing else was lost.
  Correction to the brief: the page shows the `session_meta` marker only as "Session
  started", and `unlisted_keys` is in the header's `meta` (`source.codex_header`), which
  `view.header_row` doesn't send. So `unlisted_keys` is not shown on the page, only kept
  in the session's facts.
- **memory** (its own `rows.KINDS` through `records_since`): the same messages, tool calls
  and results at the start commit and the tip. It missed nothing.
- **usage** (its own `index.KINDS`): the same request and limits at both, the spawned
  child's included. It missed nothing.

Commands (`$H` is the throwaway home: HOME, MOXI_HOME, CODEX_HOME and the four XDG folders
under it, PYTHON_KEYRING_BACKEND null; `uv run --locked moxi ...` from the repo root):

At the start commit (sources of sessions and cache stashed, then restored):

```
$ moxi cache read 0190c000-0000-7000-8000-00000000a153 --harness codex --source $CODEX_HOME/sessions
0190c000-0000-7000-8000-00000000a153: warm, last request 6m50s ago, lifetime 30m0s, codex openai/gpt-5.6-terra
$ moxi cache read 0190c000-0000-7000-8000-00000000a172 --harness codex --source $CODEX_HOME/sessions
0190c000-0000-7000-8000-00000000a172: unknown [not-whole]: this rollout is not the thread's whole history
$ moxi cache read 0190c000-0000-7000-8000-00000000c172 --harness codex --source $CODEX_HOME/sessions
0190c000-0000-7000-8000-00000000c172: unknown [not-whole]: this rollout is not the thread's whole history
--- readers (memory's and usage's kinds through sessions' records_since)
a153: memory ['message', 'message', 'message', 'tool_call', 'tool_result']
      usage requests [('resp_0005', '0190c000-0000-7000-8000-00000000a153', 20000)]; limits 1
      not recognised: []
a172: memory ['message', 'message', 'message', 'tool_call', 'tool_call', 'tool_result', 'tool_result']
      usage requests [('resp_0006', '0190c000-0000-7000-8000-00000000a172', 20000)]; limits 1
      not recognised: ['response_item/additional_tools']
c172: memory ['message']
      usage requests [('resp_0003', '0190c000-0000-7000-8000-00000000c172', 5000)]; limits 1
      not recognised: []
```

At the tip:

```
$ moxi cache read 0190c000-0000-7000-8000-00000000a153 --harness codex --source $CODEX_HOME/sessions
0190c000-0000-7000-8000-00000000a153: warm, last request 6m43s ago, lifetime 30m0s, codex openai/gpt-5.6-terra
$ moxi cache read 0190c000-0000-7000-8000-00000000a172 --harness codex --source $CODEX_HOME/sessions
0190c000-0000-7000-8000-00000000a172: warm, last request 6m13s ago, lifetime 30m0s, codex openai/gpt-5.6-terra
$ moxi cache read 0190c000-0000-7000-8000-00000000c172 --harness codex --source $CODEX_HOME/sessions
0190c000-0000-7000-8000-00000000c172: unknown [not-whole]: this rollout is not the thread's whole history
--- readers
a153: memory ['message', 'message', 'message', 'tool_call', 'tool_result']
      usage requests [('resp_0005', '0190c000-0000-7000-8000-00000000a153', 20000)]; limits 1
      not recognised: []
a172: memory ['message', 'message', 'message', 'tool_call', 'tool_call', 'tool_result', 'tool_result']
      usage requests [('resp_0006', '0190c000-0000-7000-8000-00000000a172', 20000)]; limits 1
      not recognised: []
c172: memory ['message']
      usage requests [('resp_0003', '0190c000-0000-7000-8000-00000000c172', 5000)]; limits 1
      not recognised: []
```

The 0.172.0 thread has two tool calls because it also holds the spawn's `spawn_agent`
call.

The doctor, after adding a made-up 0.190.0 thread with `brand_new_kind` and
`brand_new_key` (other rows trimmed, all `off`/`ok`):

```
$ moxi doctor sessions
warn  sessions  codex  $H/codex/sessions is readable (from CODEX_HOME/sessions); its imports file is absent: nothing was imported; the newest rollout was written by Codex 0.190.0, which sessions was not checked against, and holds what sessions doesn't know (line kinds brand_new_kind; line-1 keys brand_new_key): cache reads such sessions as unknown, so keep-warm and recycle on expiry don't act on them  fix: update Moxi to its newest release, which may know what this Codex version writes
exit 0
```

## The notice, word for word

Detail, appended to the row's own detail after "; ":

> the newest rollout was written by Codex {version}, which sessions was not checked
> against, and holds what sessions doesn't know (line kinds {names}; line-1 keys {names}):
> cache reads such sessions as unknown, so keep-warm and recycle on expiry don't act on
> them

Either part in the brackets is left out when empty. A name that isn't
`[A-Za-z0-9_/.-]{1,64}` shows as "one with an unusual name". After five names comes
"and N more". An unusual version reads "a Codex version with an unusual name".

Fix: `update Moxi to its newest release, which may know what this Codex version writes`

## The creator ids stay unshown, and how I checked

Their values sit in the `session_meta` marker's `extra`, where `base_instructions` and any
unnamed key already are. Listing them only removes them from `unlisted_keys`.
- **Page**: `view.view_row` sends no `extra` (its docstring says so), and the
  `test_read.py` test asserts the account id is in no row.
- **CLI**: run `moxi sessions read --all`, `read --all --json`, `list`, `list --json` and
  `find --json` on the 0.172.0 thread. No output line contains the made-up creator ids.
- **Connector**: `connector/*.py` never reads `extra`. Its rows are built from named
  record fields (read in the code, not run).
- **Doctor**: shows key names only, and these keys are listed, so never even their
  names.

## Readings followed (decisions)

1. The newest rollout is found by name, through the year, month and day folders newest
   first. Folders are listed only until five files are found, and `.zst` files are passed
   over. This matches how `find.py` lays the folders out. Minor; it forecloses nothing.
2. At most five files are looked at: the newest, plus those of the same version among the
   five newest. Each is read for its first 256 KiB, whole lines only (the cut last piece
   is dropped). The docstrings of `_newer_unknowns` and the doctor say a late kind can be
   missed. Minor.
3. The version is line 1's `cli_version`. Minor.
4. No warning for a version older than the oldest checked one. A version that doesn't
   parse as dot-separated integers counts as later. Minor.
5. Not known means an `Other` the mapping marks not recognised (found by running
   `line_records` over the lines, carrying state), or a line-1 key off both `META_KEYS`
   and `_KNOWN_UNLISTED_KEYS`. Malformed lines aren't counted. Line-1 keys are read from
   each scanned file's line 1 only. Minor.
6. An unlistable folder, an unreadable newest file or a newest line 1 that isn't a
   `session_meta` naming a version gives None, never a raise. An unreadable older file is
   skipped. Minor.
7. The imports warning comes first and the notice is appended to it. In that case the row
   carries the fix too, where the imports warning alone has none. Minor.
8. Only the live root (`root_origin`) is read. Minor.

Decisions of my own:
- New `META_KEYS` entries are appended in sorted order after the existing ones. The
  tuple keeps Codex's order and isn't a `keep-sorted` list, so CONTRIBUTING's "add to an
  unmarked list as it is written" applies. Same for `RESPONSE_KINDS` and `TOP_KINDS`.
  Minor.
- The builder's 0.172.0 shape applies to any numeric `cli_version` at or above 0.172.
  It adds `account_scoped`, `runtime_workspace_roots` and `metadata` and nothing else:
  line 1 keeps `multi_agent_version: "disabled"` and has no `thread_source`, as at
  0.153.0, which differs from the rollouts seen. Both keys are listed, so no read
  depends on it. A spawned child doesn't inherit the parent's `cli_version`. Minor.
- The builder's testing kit gains the `additional_tools` method, the `root_thread`
  attribute and the `spawn_meta(root_thread=...)` keyword. No interface number is taken,
  and the new constant `_NEWER_SHAPE` is private. Minor.
- `spawn_meta` still writes `forked_from_id` and `subagent_history_start_ordinal` (1) by
  default, as before. A spawn without the parent's turns has neither in real rollouts.
  The cache test drops them by `None`. I left the default alone so no existing test
  shifts. Minor; this may be worth a later change.

## `memory_mode`

Codex writes `memory_mode` on line 1 when it has one (for example `"disabled"`, when
memories are off) in both 0.153.0 and 0.172.0 (source checked: `Option<String>`, skipped
when None). It is off `META_KEYS`, so such a session's `unlisted_keys` names it and cache
reads it `unknown`, `not-whole`, in both versions. The cache test with `memory_mode`
alone on line 1 proves it. Listing it would take only adding `memory_mode` to
`META_KEYS`: cache's whole-history check reads `unlisted_keys` alone, and nothing else
keys off it. That would also change how 0.153.0 rollouts read, and the pinned lists'
tests (`test_codex_clock.py`, the `test_codex_shape.py` 0.153.0 test that names it in
`unlisted_keys`, and the doctor's known-unlisted tuple) would need updating with it.

## Owed to the lead

- Windows and macOS runs of each changed test file: packages/sessions
  `tests/test_codex_shape.py`, `tests/test_doctor.py`, `tests/test_testing_codex.py`,
  `tests/test_read.py`, and packages/cache `tests/test_codex_clock.py`. The tests build
  paths with `pathlib`, compare no file times and hash text, not file bytes.
- No deploy step, config, setting or store migration.
- Before the local checks: the doctor test that counts opens replaces `open` in
  `moxi_sessions.codex` through monkeypatch. Another build changing how that module opens
  files would need the test to follow.

## Scan

`moxi publishing scan --ci --rev HEAD --from b1dcc6de8...`: the result is in the final
message. It runs after this report is committed.

# Cloud report: the watcher times hosted Codex sessions (packages/cache)

Start commit: `b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555`. Branch: `claude/cloud-ckw-b4-codex-watch`.
Build commit: `0127c5621` (its message ends `[skip ci]`); this report is the second commit.

Nothing of this work was in the start commit: `watch.py` passed Codex over, `api.last_requests`
read `unknown-harness` for Codex, and there was no `TIMED_HEADLESS_HARNESSES`. All of it is built
here. Only `packages/cache` changed, and only the files the design named;
`tests/test_codex_clock.py` needed no change (see below).

## What was built, file by file

- `src/moxi_cache/watch.py`
  - `CODEX`, `HOSTED = (OPENCODE, CODEX)` (the harnesses only turns' list names) and
    `HARNESS_WORDS` (for log lines). `hosted_sessions` keeps turns' `codex` sessions with the
    endpoint's pid and `cache_source` (None when none is reported, it's empty, or it isn't text);
    one with no id or pid is passed over, and each session is closed.
  - `Watcher.turns_hosted` (dict by harness, None while turns' list is unread) replaces
    `Watcher.opencode`. `_tick`, `_drop_gone`, `_refresh_hosted` and `_remove_others` work over
    the set `HOSTED`, not a third copy of OpenCode's branch. `_remove_others` now takes
    `read=` (the harnesses whose lists were read) and drops `claude=`/`opencode=`. A record whose
    harness the watcher doesn't know, or that can't be read, is removed with Claude's, as before.
  - `_observe_codex` / `_locate_rollout` / `_drift_store`: the rollout is found through sessions'
    `find(CODEX, id, root=cache_source)` and kept until the file goes or the reported folder
    changes. The clock is read (`read("codex", id, now=, cache_source=, store=)`) when the session
    is new, when (folder, rollout path, rollout size+mtime, drift file size+mtime) changed, or
    when the last read was `unknown`. No every-third-tick read.
  - `read_only_store()` = `api.open_store(learn=False)`; `Watcher(open_store=...)` takes the
    opener so a test can replace it. Opened at the first Codex read; one that raises is logged
    once (topic `store`), reads go on with no store, and the next tick tries again.
  - Log lines: the turns-failure line ends "writes no OpenCode or Codex record"; the bad-id line
    says "a Codex session id". `run`'s line: "watching live Claude and hosted OpenCode and Codex
    sessions". Module docstring, `Live`, `hosted_sessions`, `Seen.root`, `Watcher` docstrings
    updated; the "Codex sessions get no records" sentence is gone. `__all__` gains `HOSTED` and
    `read_only_store` (that list is unsorted and unmarked; appended in its own style).
- `src/moxi_cache/codex.py`: `last_requests(thread, *, cache_source, now)` and its helpers
  (`Unread`, `_rollout`, `_main_at`, `_subagent_at`, `_listed`), plus a docstring part on the
  newest requests. `__all__` rewritten one entry per line, sorted (and added to the sorted-export
  test).
- `src/moxi_cache/api.py`: `TIMED_HEADLESS_HARNESSES = (codex.HARNESS,)`, in `__all__` at its
  sorted place and in the module docstring; `TIMED_HARNESSES` unchanged; no interface number
  added. `last_requests` reads `codex` (docstring in both places updated); the `unknown-harness`
  reason now names claude, codex and opencode.
- `src/moxi_cache/health.py`: `judged` leaves out a `codex` record that reads `unknown`
  (`_HOST_VERDICTS = ("codex", "opencode")`); `NO_CLAUDE_CODE` ends "...for OpenCode and Codex
  launches"; docstring updated (including that the row passes with no Claude Code while a hosted
  session is live).
- `README.md`: the lead sentence; a new short Codex paragraph after the Pi paragraph (which
  sessions are timed, when a clock is read, the read-only drift copy, `unknown` for a rollout the
  reader doesn't know with the `moxi cache read ... --harness codex --source PATH` pointer, what
  a person sees with mixed versions, and the known subagent limit worded as the launcher README
  does); the health paragraph; the `last_requests` paragraph; the Dependencies paragraph on
  turns' list and the two names.
- `CHANGELOG.md`: one bullet at the top of `## Unreleased`.

## Tests added or changed, and what each proves

`tests/test_watch.py`
- `test_hosted_sessions_reads_turns_claude_sessions_and_closes_each` (changed): a `codex`
  session is now listed, `copilot` still passed over.
- `test_hosted_sessions_reads_codex_sessions_with_the_hosts_sessions_dir`: pid and
  `cache_source`; an empty, a non-text and a missing one give None; no id / no pid / bool pid
  passed over; each session closed.
- `test_codex_records_are_written_whatever_claude_agents_says[unreadable|empty]`: records with
  harness `codex`, `account` null, the reported folder and the store passed to the read.
- `test_each_record_leaves_by_its_own_harness_list_alone`: Claude's list read and turns' raising
  keeps the OpenCode and Codex records and holds them (`held == {OC, CX}`); turns' list read
  without the Codex session removes it while Claude's can't be read; Claude's record stands.
- `test_a_restart_removes_records_on_disk_by_their_own_harness_list`: the same with fresh
  `Watcher`s over records already on disk.
- `test_a_codex_clock_is_read_once_and_then_only_on_a_change`: seven ticks read once; a
  changed rollout, a changed drift file, a changed reported folder each read once; an `unknown`
  read is read again each tick.
- `test_a_codex_session_with_no_sessions_dir_has_a_record_with_no_clock`: real `api.read`,
  `unknown`/`no-source`, no `ttl`, no `last_request`.
- `test_a_codex_id_that_cannot_name_a_file_gets_no_record`: no record, no read, one log line over
  two ticks.
- `test_a_measured_codex_model_reads_through_a_read_only_store`: a real `gpt-5.6-sol` rollout
  and the real read-only store: `warm` with the shipped 5400; after a drift entry is written,
  `warm` with 1800; the store is not learning; no drift file is written and no lock file exists.
- `test_a_drift_store_that_will_not_open_is_logged_once_and_tried_again`: `unknown`,
  `no-drift-record`; one log line; the opener is called at each tick; once it opens, `warm`.
- The turns-failure log test's expected words changed to "...no OpenCode or Codex record".

`tests/test_last_requests.py` (subagent records are written with `session_id` = the parent's id
through `Rollout.record(session=...)`; a test asserts the written line holds it)
- one subagent; two plus a nested one (each read once, three entries); no subagents; a forked
  subagent whose rollout carries the parent's earlier lines (its `session_meta` as line 2) gives
  `at` None, then its own request; a subagent with no request and a main with none; a model with
  no row (`api.read` gives `no-row`, the times are still read); `newest_at` with a subagent
  newest; a last line being written skipped on both rollouts.
- `unknown` with its code: `no-session-yet`, `bad-id`, `no-source`, `source-unreadable`,
  `no-record`; `split` and `compressed` for the main and for a subagent; `unreadable` (main;
  subagent: `unreadable` or `subagents-unreadable`, see below); `scan-limit` for the main and for
  a subagent; `no-stamp` and `future-stamp` for each; `unrecognised` for each; `not-whole`,
  `not-own`, `older-harness` for the main; a spawn sessions doesn't read and a child not found
  (`subagents-unreadable`).
- `codex` left the `unknown-harness` list; the test is renamed
  `test_only_claude_codex_and_opencode_sessions_are_read`.

`tests/test_health.py`: `codex` `unknown` records (`no-source`, `not-whole`, `no-drift-record`)
take no part; two `unknown` Codex records beside an old Claude one that does (warns naming the
Claude one); the fix's words (two tests); with no Claude Code (`listed_at` null) a live hosted
Codex record passes the row, and with none it fails not-reading.

`tests/test_api.py`: the new name, its value, `TIMED_HARNESSES` unchanged, both within
`HARNESSES`, no name in both, in `__all__`, interfaces still 1 and 2; `codex` added to the sorted
one-per-line `__all__` test.

`tests/test_codex_clock.py`: unchanged; the change to `codex.py` adds a function and touches no
path `read` takes, and its tests live in `test_last_requests.py`.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- cache, default selection: 970 passed, 8 skipped (Windows-only, owed to Windows), 10-12 s.
- cache, `-m "browser or slow or build"` (Chromium via a symlink folder for the pinned build):
  80 passed, 0 skipped, 131 s. `live` tests not run (they need a real harness).
- launcher, default selection (no browser tests): 10492 passed, 2 failed, 2 skipped, 222 s.
  Skips: `test_agent_names_launch.py:305` (needs node and the root npm ci),
  `test_folder_trust.py:378` (git 2.43 here). The two failures are caused by this change (below).
- Five runs under `-n 2` of the new and touched Codex/hosted tests (`-k "codex or hosted or
  harness_list"` over test_watch, test_last_requests, test_health): 45 passed each time
  (0.84 s, 0.68 s, 0.71 s, 0.74 s, 0.86 s). None waits on real time, a process or a socket; the
  watcher tests use the fake clock.
- `moxi-dev check --static`: exit 0 (names, ruff, renames, pronouns, machine, times, reads all
  pass), 289 s. It first found MX3 (`folder` bindings and test names) and FBT003 in my tests and
  a renames leftover (a backticked `sessions` in watch.py's docstring); all fixed, no `keep` row
  added.
- `moxi-dev check --only lint`: cache clean; the only failure is the known deptry `_wmi` finding
  in packages/moxi-dev/tests/test_kit.py. (It first found the new test importing
  `moxi_sessions.testing.codex`; it now uses `moxi_sessions.api.testing`.)

### The two launcher failures, with their cause (nothing changed in the launcher)

Both pin that cache times only Claude and OpenCode. With `TIMED_HEADLESS_HARNESSES` present, the
launcher's `catalog.cache_timed()` includes `codex`, as the design intends. Run against the start
commit's `api.py`, both pass.

- `tests/test_keepwarm_reading.py::test_a_codex_session_is_not_timed`: expects step 3 for a
  Codex launch; a Codex session is now timed, so the reading goes on (`case='subagents'`).
- `tests/test_option_rows.py::test_presets_check_refuses_a_preset_with_the_rules_words`: expects
  a Codex preset with `keep_warm = "on"` to be refused with "cache times only claude"; it is no
  longer refused (the preset has no window target).

The lead needs to update those two launcher tests with this change (or in the launcher build that
pairs with it).

## By hand, in a throwaway home

HOME, MOXI_HOME, CODEX_HOME and the four XDG folders under a fresh folder outside the repo,
`PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring`, run from that folder with this
checkout's `.venv/bin/moxi`. The comms name flag is `--identity`; a headless launch also needs a
brief. turns' Codex host was not started (`preview` starts nothing).

```
$ moxi launcher preview --harness codex --target headless --identity probe --keep-warm on --brief "say hi"
warning: Codex window not raised: model <default> is not in Codex's models cache
harness codex, mode host, target headless
identity: probe
argv:
  <checkout>/.venv/bin/moxi comms codex --name probe --sandbox workspace-write --option check_for_update_on_startup=false --option model_auto_compact_token_limit=10000000 --option 'projects."<throwaway home>".trust_level="trusted"' --headless --brief 'Brief from launcher, launched by root

say hi'
env:
  MOXI_TURNS_COMMANDS=exit
  MOXI_LAUNCHER_KEEP_WARM=on
  MOXI_LAUNCHER_REQUEST=d12ea93f-1bda-44c3-aecb-9d2e040ff1fb
not applied in this mode: approval, access_mode
folder trust: <throwaway home>/.codex/config.toml does not exist: <throwaway home> runs trusted for this launch only, written nowhere
exit 0
```

Taken (`MOXI_LAUNCHER_KEEP_WARM=on`), not refused. (Without `--brief` it stops at
`[no-brief]`, exit 3, before the row is judged.)

```
$ moxi launcher preview --harness codex --target terminal --identity probe --keep-warm on
moxi launcher preview: a Codex launch with a window can't take keep_warm: Codex's window doesn't show Moxi a half-typed prompt, so Moxi starts no nudge, clear or compact there [not-carried]
hint: launch it headless, or leave keep_warm out
exit 3
```

Refused, `not-carried`, with the half-typed-prompt reason.

## Readings given by the design, and what I found

1. A subagent's request is a `token_usage_record` in its own rollout whose `thread_id` is its id,
   whatever `session_id` says; the scan goes back to the newest; a malformed or unrecognised line
   on the way is `unknown`/`unrecognised` except a last line being written. Built as given;
   tested. Minor.
2. The main thread is held to the clock's rule. Built with the clock's own checks
   (`_whole_history`, unrecognised, a second `session_meta` = `not-whole`, a settings line of
   another thread = `other-thread`, as the clock's scan does); no request at all = `main_at`
   None; requests under another key alone = `not-own`; only `token_count` = `older-harness`.
   Minor; the `other-thread` check is the clock's, kept so that `main_at` is the clock's request.
3. A store that won't open is logged once, reads go on without one, the next tick tries again.
   Built; the opener is tried at most once per tick. Minor.
4. The path found is kept until the file goes; a second rollout beside it is seen by the asks,
   not by the record. Built (the record's read then says `split` only once the kept file
   changes). Minor.
5. The drift record's change is seen by its file's size and modification time (`store.path`).
   Built. Minor.
6. A Codex record that reads `cold` with no lifetime (`changed`, `compressed`) keeps counting in
   the health row's no-clock rule. Built (only `unknown` is left out). Minor.
7. A record of an unknown harness, or unreadable, is removed with Claude's. Built. Minor.

None of these forecloses anything.

## Decisions the design left open

- A subagent whose rollout can't be read: sessions' `subagents` itself opens each child's line 1,
  and a child it can't stat is an `unreadable_parts` entry, so an unreadable subagent file can end
  `subagents-unreadable` rather than `unreadable`; the test accepts either and checks the
  subagent is named. Minor.
- A split or compressed subagent rollout is found again by `find` under the reported folder and
  reads `split` / `compressed`, as the main does. Minor.
- In the forked-subagent fixture, the parent's lines are copied from before the spawn. If Codex
  copies the parent's `spawn_agent` call itself into the fork, sessions' `read_spawns` reads the
  child's rollout as `unreadable` (a spawn spelling with no `SubAgentActivity` item naming a child
  of its own), and `last_requests` gives `unknown`, `subagents-unreadable` for that thread. That
  is the safe side; worth checking against a real 0.172.0 fork. Minor; not fixed here (it would
  be a sessions change).
- `Watcher.opencode` is replaced by `Watcher.turns_hosted`; `_remove_others` takes `read=`. Both
  are private to the watcher and nothing outside cache's own module used them. Minor.

## Anything in the design that didn't fit the code

- The design's `--name probe` for a comms name: the launcher's flag for the comms name is
  `--identity`; `--name` is the session's name. I used `--identity`.
- `watch.__all__` is not sorted or marked; I appended in its own style rather than reordering it.

## Deploy steps

None: no config, setting or store migration. The watcher picks up Codex sessions on its next
start once turns' Codex host reports `cache_source`.

## What a live check needs

A signed-in Codex 0.153.0 (the version sessions' reader was checked against; 0.172.0 rollouts read
`unknown`/`not-whole`, which is the evidence rule working), turns with its Codex host on Linux or
macOS, the watcher running, and comms' daemon as the drift learner. Launch a headless Codex
session with a comms name and `keep_warm`, then check `moxi cache timers` lists it and its record
in `RUNTIME/cache/clock/` has a clock; for a subagent, `api.last_requests("codex", thread,
cache_source=...)` after a spawn.

## Owed by the lead

Windows and macOS runs of each test file I changed: `tests/test_watch.py`,
`tests/test_last_requests.py`, `tests/test_health.py`, `tests/test_api.py`. Nothing in them
depends on Linux paths, file times or sockets (file changes are by size; paths through
`pathlib`/`os.path`).

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555 .`
exit 0, with no finding printed (its output was only uv's build lines). It was run over both
commits, and again after this section was added. My own read of `git diff b1dcc6de8..HEAD`
found no home path, machine name, user name, token or key (`/root/explore` in a test is a Codex
agent path, not a folder).

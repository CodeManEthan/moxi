effort: high

# memory and rounds guards: SETTING_KEYS

Start commit: `0631cfc8842f6bb4fbd247728bda5786cb95a020` (checked out directly; no extra fetch needed).
Branch: `claude/cloud-cg-b5-rounds-memory-guards`. Build commit: `0ea8f812790c263427498bcce515ddaec8b8390c`.

## What was built, file by file

- `packages/memory/src/moxi_memory/guards.py`: `SETTING_KEYS` beside `GUARDS` and in
  `__all__` (both marked keep-sorted). The docstring says what it names and why.
- `packages/memory/tests/test_setting_keys.py` (new): one `check_setting_keys("memory", ...)`
  call, plus a loader test (below).
- `packages/memory/CHANGELOG.md`: one bullet, first under `## Unreleased`.
- `packages/rounds/src/moxi_rounds/guards.py`: `SETTING_KEYS = {NAME: (SWITCH,)}` beside
  `GUARDS` and in `__all__` (marked keep-sorted). The docstring says what is left out and why.
- `packages/rounds/tests/test_setting_keys.py` (new): one `check_setting_keys("rounds", ...)`
  call, plus a loader test.
- `packages/rounds/CHANGELOG.md`: one bullet, first under `## Unreleased`.

No judge, `sessions` function, outcome, README, version, floor, interface number or
setting changed. Neither README lists what `guards.py` declares, so neither was touched.

## Settings each judge's code reads, and where each went

### memory.snapshot-read: the code differs from the table (MAJOR)

The table said `guard.snapshot_read` only. What the code shows:

- The judge (`snapshot_guard.judge`/`decide`) reads **no** memory setting. It reads the
  run's `protected.json`, sessions' API and the stamp `MOXI_MEMORY_SNAPSHOT`.
- `in_seat` reads `guard.snapshot_read` through `settings.read(env)`. That function runs
  memory's own config check, `settings._check`, which reads 18 more keys. A config that
  check refuses makes `in_seat` answer True, because the seat fails closed. So with
  `guard.snapshot_read = false`, a value such as `index.tail_chars = 0` turns the guard
  back on, and a call that would run is refused. Each of those keys can therefore move
  the verdict, through the `sessions` function.
- turns' cloud reader (`claude_cloud._Settings.value`) loads memory's config through the
  schema only (`moxi_config.load`), not through memory's `_check`. If these keys were
  left out, a config that passes the schema but fails `_check` would leave the guard on at
  home and off on a machine that carries only `guard.snapshot_read`.

Where each went:

| key | where | why |
|---|---|---|
| `guard.snapshot_read` | named | `in_seat` reads it |
| `export.sets`, `harnesses`, `index.tail_chars`, `prompt_note.wait_ms`, `recall.chat.drop_after_s`, `recall.chat.running_max`, `recall.max_points`, `recall.prefetch_hits`, `redact.sets`, `snapshot.flag_share`, `snapshot.marker_min_words`, `snapshot.near_hours`, `snapshot.review_days`, `snapshot.review_shown` | named | read by `_check` inside `in_seat`; a value it refuses turns the guard on |
| `export.dirs`, `snapshot.marker_files`, `snapshot.notes_dirs`, `snapshot.repo_dirs` | left out (`left_out`, reason: "a place on this machine, read by memory's config check") | places on the user's machine, which stay out by the rule |
| `MOXI_MEMORY_SNAPSHOT` | not a setting | the launch's stamp |

What I'd change, or what the lead may prefer: this names 15 keys, 14 of them about memory's
other features. Changing any of them on the user's machine changes the digests the cloud
setup carries. The alternative is to name only `guard.snapshot_read` and leave the 14 out
with the reason "read only by memory's config check; a value it refuses turns the guard on,
so it only adds refusals". But that reason is false in the cloud direction (see above).
Since the rule says "the code wins", I named them. A cleaner fix lives in memory or turns:
either `in_seat` reads `guard.snapshot_read` without running the whole `_check`, or the
cloud reader runs a module's own config check (`CONFIG_CHECK`). Either is outside this stage.
It forecloses nothing: shrinking the list later is a one-line change, and the test guards it.

Residual, not closed here: the 4 path keys can also turn the guard on at home through
`_check` (a path that isn't absolute and doesn't start with `~`). They stay out as places,
by the rule.

### rounds.watched-paths: matches the table, with more keys left out

- The switch `watched_paths_guard.enabled` is **named**. The helper counts the switch as read.
- `projects` is **left out**, with the reason "the guard never refuses, so what a project's
  watched_paths match moves no verdict". The judge reads it through `project_table`.
- The judge's `_settings()` calls `settings.load()`, which runs rounds' `check(...)`. That
  reads 39 more keys: `check_lock.*` (15), `defaults.*` (17), `flows`, `kinds`, `lanes`,
  `levels`, `sweep.grace_hours`, `tiers`. Each is **left out**, listed one by one in the
  test, with the reason "read by rounds' config check only; the guard never refuses, so it
  moves no verdict". A config the check refuses makes the judge answer None, and the guard
  never refuses. The table didn't mention these (MINOR: same reason as `projects`).
- `folders.project_root_at` reads the projects module's registry. That module is not rounds,
  so it stays out.

## Readings where the design was silent

1. MINOR: both judges' own fault handling stays as it is. rounds' judge catches every error
   and answers None, never refusing. memory's judge refuses on its own faults (`BROKEN`),
   and `in_seat` answers True when the config doesn't read. Nothing changed.
2. MINOR: memory's samples build the seat by hand. Each writes a run folder whose
   `protected.json` (through `snapshot_seat.write_protected`) names a live notes folder,
   and stamps `MOXI_MEMORY_SNAPSHOT` into the call's environment. I did not cut a real
   snapshot with `make_snapshot_run`, because the judge reads only that file and the stamp,
   and each sample runs in the helper's new empty home. I checked by hand that the two
   refuse samples refuse for the intended reason (a live notes folder; a loopback address)
   and not as "can't judge".
3. MINOR: the floor proof is a stand-in in the suite, plus the real release by hand:
   - In the suite (`test_the_guards_load_with_a_loader_that_knows_only_guards`, both
     packages): turns' `guards.load(on=[id], entries=[stand-in])` loads the file through a
     proxy that records each name read. The guard loads with no problems, and only `GUARDS`
     is read. 0.2.11's loading path is the same `_guards_of` + `_named`. This is a stand-in:
     the loader is the current turns' code, kept blind to `SETTING_KEYS` by what it reads.
   - By hand, with the **real `moxi-turns==0.2.11` wheel from PyPI**, installed to a scratch
     folder ahead of the workspace's turns: its `guards.load(on=["memory.snapshot-read",
     "rounds.watched-paths"], entries=<the installed entry points>)` put both on with
     `problems: []`. Its `moxi_turns.guards` has no `setting_keys` and no `SETTING_KEYS`.
     Its `_named` isinstance check passed against its own `Guard`. This is not in the suite,
     because it needs the wheel.
4. MINOR: in rounds' samples the config also turns the switch on, so the samples look like
   a real run. The helper counts the switch whatever its value.

## Something here that is wrong or didn't fit: a gap in the helper (reported, not changed)

`check_setting_keys` does **not** fail a key that the module declares, that is named, and
that no sample reads. I named `ingest.timer.enabled` (memory) and `sweep.armed` (rounds),
which neither guard reads, and both tests still passed. Its docstring lists what it fails
for, and this case isn't among them, so it behaves as documented. But the rule's "or one
named that can't" is held only for undeclared or env-overridden names, not for a real key
the guard never reads. A fix in moxi-dev would fail a named key, other than the switch,
that no sample reads. It's not mine to change here.

## Tests added and what each proves

- `packages/memory/tests/test_setting_keys.py::test_the_guard_names_the_settings_it_reads`:
  5 samples in a stamped seat: Claude Read of the work folder (pass), Claude Write to the
  live notes folder (refuse), Codex Bash `ls` (pass), Codex Bash `curl http://127.0.0.1:8080/`
  (refuse), and Claude Read with `guard.snapshot_read = false` (pass, `in_seat` answering
  False). The 4 path keys are in `left_out`. No `also=`: the runner calls nothing else
  beside the judge, and the helper runs `in_seat` by itself.
- `...::test_the_guards_load_with_a_loader_that_knows_only_guards`: see reading 3.
- `packages/rounds/tests/test_setting_keys.py::test_the_guard_names_the_settings_it_reads`:
  Claude Write to a watched `packages/core/pyproject.toml` (line), a Codex `apply_patch`
  adding a watched `packages/new/pyproject.toml` (line), a Claude Edit of an unwatched
  `packages/core/README.md` (pass), and a Write to a file outside every project (pass).
  Each sample calls `watching.forget()` first.
- `...::test_the_guards_load_with_a_loader_that_knows_only_guards`: see reading 3.

None of the new tests waits on time, a process or a socket, so there were no five-times runs.
They use `moxi.paths.home(env)` and `pathlib`, nothing specific to Linux.

### Would each test catch a miss? (each edit put back afterwards)

- memory, `guard.snapshot_read` taken out: `snapshot-read: it reads guard.snapshot_read, which its SETTING_KEYS entry doesn't name`
- memory, `guard.made_up` added: `snapshot-read: it names guard.made_up, which memory doesn't declare`
- rounds, `SWITCH` taken out: `watched-paths: it reads watched_paths_guard.enabled, which its SETTING_KEYS entry doesn't name`
- rounds, `watched_paths_guard.made_up` added: `watched-paths: it names watched_paths_guard.made_up, which rounds doesn't declare`
- (the gap above) a declared key the guard never reads, added: passes in both.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12, -n 4)

- memory, whole suite, final tree: **1158 passed**, 0 failed, 0 skipped, 36 s (wall 37 s).
  An earlier run, before a naming fix in the new test, gave the same.
- rounds, whole suite, final tree: **9351 passed, 68 failed, 5 skipped**, 813 s (wall 814 s).
  - All 68 failures are in `tests/test_rule.py`, and they fail the same at the start
    commit with my changes stashed: `68 failed, 99 passed`. The cause is
    `moxi rounds: error: unrecognized arguments: Q1`: `moxi rounds rule` refuses the
    question named after the options. This is **not caused by this build**.
  - Skips: Windows-only (3), `ssh-keygen` missing (2).
  - Browser tests ran with `PLAYWRIGHT_BROWSERS_PATH` set to a folder of symlinks named
    for build 1248, pointing at the installed 1243. None failed or was skipped.
- `uv run --locked moxi-dev check --static`, final tree: **exit 0**. tags, refs, names,
  ruff, renames, release, pronouns, machine, times and reads all pass. The first run caught
  two findings in my memory test (an MX3 `folder` name, and a renames `HOME` lookup), both
  fixed: `<what>_dir` names, and `moxi.paths.home(env)` in both new tests. No `keep` row
  was needed.
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev's known `_wmi`
  DEP001 in `packages/moxi-dev/tests/test_kit.py` only. memory and rounds are clean.

## Owed on Windows and macOS (both)

- `packages/memory/tests/test_setting_keys.py`
- `packages/rounds/tests/test_setting_keys.py`

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 0631cfc8842f6bb4fbd247728bda5786cb95a020 .`
exited **0** with no output but uv's deprecation warnings about `native-tls`. It was run
after both commits, and again after this report was amended. My own read of the diff
found no home path, machine name, user name, token or key.

## Deploy steps

None: no config, setting or store change. When the cloud setup carries memory's guard, it
will carry the 15 keys named above (see the major decision).

## Before the local checks

- The memory decision is major. Decide whether to keep the 15 keys or name only
  `guard.snapshot_read`; the alternatives are above.
- `test_rule.py`'s 68 failures exist at the start commit.

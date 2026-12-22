effort: high

# Report: wake raises on an unread cache; launcher and notes guards name their settings

Start commit: `0631cfc8842f6bb4fbd247728bda5786cb95a020`, checked out with no extra fetch.
Branch: `claude/cloud-cg-b4-launcher-notes-guards`. One build commit, plus this report
in a second commit.

## What I built, file by file

- `packages/launcher/src/moxi_launcher/wake.py`
  - `decide` now looks at every owner session. A cold one refuses the call, as before,
    whatever the other owners' reads did. Otherwise, if any owner's read raised, it
    raises `CacheUnread` (a new `RuntimeError` subclass), chained from the first fault.
    The fault is still logged at info level with the session id.
  - `CacheUnread`'s message is the new constant `UNREAD`. It names no session, because
    turns puts it in the model's line (reading D).
  - `look_session`: where cache is installed, a launched session's read passes
    `strict=True` to `recycle.cache_read`, so an API that doesn't load raises
    `CacheUnloadable`. An unlaunched session's read raises the same error itself where
    cache is installed and doesn't load. Where cache isn't installed at all, both give
    `no-cache`, as before. A harness with no cache read (`catalog.traits(...).cache` is
    false) still gives `no-cache`, because `cache_read` checks that before `strict`. A
    launch log that can't be read is still read as a session the launcher didn't start
    (reading A).
  - The module docstring gains a "What raises" paragraph, says what `no-cache` means and
    that the model reads turns' one line. The docstrings of `judge`, `decide` and
    `look_session` say what raises.
  - `__all__` gains `CacheUnread` and `UNREAD`, in sorted place.
- `packages/launcher/src/moxi_launcher/guards.py`: `SETTING_KEYS` (in a keep-sorted
  block), and `__all__` as a keep-sorted list of one name per line. The docstring says
  what `SETTING_KEYS` names and why the relaunch keys are there.
- `packages/launcher/README.md` ("The wake guard"; it is at line ~2592, not ~3550): what
  passes now says "warm, fresh or unknown, or has no cache read". A new paragraph says
  what the guard does with a cache that can't be read.
- `packages/launcher/CHANGELOG.md`, `packages/notes/CHANGELOG.md`: one bullet, first
  under `## Unreleased`.
- `packages/launcher/tests/test_wake.py`: the new tests (below), and
  `test_an_unread_cache_lets_the_call_run` changed to `test_an_unread_cache_raises`.
- `packages/launcher/tests/test_setting_keys.py` (new): `check_setting_keys` for all four
  guards, and the floor load.
- `packages/notes/src/moxi_notes/guards.py`: `SETTING_KEYS`, `__all__` one per line
  (plain, not keep-sorted, because notes has no `test_keep_sorted.py`, and the
  keep-sorted check refuses a marked list in a package without one), and a docstring
  paragraph.
- `packages/notes/tests/test_setting_keys.py` (new): `check_setting_keys` for home-paths,
  and the floor load.
- `packages/moxi-dev/renames.tsv`: one row changed, the only change outside the two
  packages. The existing `keep` row for wake's `__all__` named the old first line, which
  I changed by adding `CacheUnread`. The renames step refused the new line as a leftover
  `NAME`, so the row's scope now holds the new stripped line. Its sort position is
  unchanged.

10 files, one more than the ~9 the design named. The tenth is the renames row.

## Settings each guard reads, and where each went

Found by reading the code and confirmed by `check_setting_keys`. Mutation check: dropping
`wake_guard.enabled` from wake's entry, or `prefix` from notes', made the check fail and
name the key.

| guard | read by | key | where it went |
|---|---|---|---|
| wake | `on_for` | `wake_guard.enabled` | named |
| wake | `on_for`, through `settings.current()` → `_check_relaunch_env` | `relaunch.pass_env`, `relaunch.director_pass_env` | named (**not in the design's table**) |
| wake | judge | none (decide, look_session, `recycle.cache_read`, `claude_projects`, `codex_sessions`, `host_report`, `drift_store` and `store.reading` read no launcher setting) | — |
| declare | turns, as its switch | `declare_guard.enabled` | named |
| declare | judge | none (`presets.comms_api`, `identity.asks`) | — |
| scope-leave | turns, as its switch | `scope_guard.enabled` | named |
| scope-leave | judge | none (it reads ssh config files, not settings) | — |
| queue-foreground | `on_for` | `foreground_guard.enabled`, and through `settings.current()` both relaunch keys | all named (**relaunch keys not in the table**) |
| queue-foreground | judge | none; the queue-job stamp (`queue_foreground.QUEUE_JOB_ENV`) is stamped into the environment by a launch, not a setting | — |
| home-paths | turns, as its switch | `guard.home_paths` | named |
| home-paths | judge (`settings.read()` → `Places`) | `prefix` | named |
| home-paths | judge | `root` | `left_out`: the folder of the user's notes, a place on their machine |
| home-paths | judge | `exclude` | `left_out` (**not in the design's table**): folders on the user's machine, read because `Places` reads notes' settings as paths |

Settings of other modules stay out: turns' `guards.run`, and cache's own settings.

### Where the code differs from the table

1. **wake and queue-foreground also name `relaunch.pass_env` and
   `relaunch.director_pass_env`.** `on_for` reads `settings.current()`, and that refuses
   a config whose relaunch keys hold `MOXI_USAGE_STATE_HOME`. `on_for` catches the refusal
   and answers True. So with `wake_guard.enabled = false` (or
   `foreground_guard.enabled = false`) and that name in a relaunch key, the guard runs
   anyway: these keys can change whether the guard runs. They are lists of environment
   variable names, not places on a machine, and they fit none of the three kinds that
   stay out, so the rule names them.
2. **notes' judge also reads `exclude`.** `Places.__init__` reads it, and a bad value
   makes the read raise, which the judge swallows into None. Its entries are absolute
   folders on the user's machine, so it goes in `left_out` with `root`.

The declare guard's verb-side check (`refuse_undeclared`) reads `declare_guard.enabled`
too, but that is the CLI, not the judge.

## Tests added or changed, and what each proves

"Fails at start" means it fails with the start commit's `src/` and the new tests; I ran
that with the source changes stashed.

`packages/launcher/tests/test_wake.py`:

- `test_an_unread_cache_raises` (changed from `test_an_unread_cache_lets_the_call_run`):
  an owner whose read raises makes `decide` raise `CacheUnread`, chained from the
  fault. Fails at start.
- `test_the_judge_raises_where_the_cache_raises[unlaunched|launched]`: through the real
  `judge`, `look_session` and `cache_read`, cache installed but its read raising makes
  `judge` raise. Fails at start.
- `test_the_judge_raises_where_cache_is_installed_and_does_not_load[unlaunched|launched]`:
  the same with cache installed and its API not loading (reading B). Fails at start.
- `test_a_cold_owner_refuses_though_another_cant_be_read[kill 211 410|kill 410 211]`:
  one owner cold and one unreadable, in both orders, is refused for the cold one only,
  and both owners were looked at. Passes at start, since the old code refused there too.
- `test_a_warm_owner_and_one_that_cant_be_read_raises[both orders]`: one warm and one
  unreadable raises. Fails at start.
- `test_what_reads_no_cache_never_raises[5]`: with every cache unreadable, none of these
  raise and none reads a cache: a command that ends nothing, the caller's own process,
  the caller's own under an earlier id, a harness process itself, a process under no
  session. Passes at start.
- `test_unknown_from_cache_lets_the_call_run`: through `judge`, cache answering `unknown`
  lets the call run. Passes at start.
- `test_no_cache_installed_lets_the_call_run`: cache not installed gives `no-cache` and
  the call runs. Fails at start, but only because of how the test fakes "not installed":
  it patches `modules.available`, and the old `look_session` asked `modules.load` alone,
  which still loaded cache. With cache really uninstalled, both give `no-cache`.
- `test_a_harness_whose_cache_is_not_read_lets_the_call_run`: a launched `copilot`
  session (no cache read) gives `no-cache` even with cache broken. Passes at start.
- `test_an_unread_cache_through_turns_runs_the_call_with_one_line`: through turns'
  `GuardRunner`, the real judge raising leaves `deny` None, one break for
  `launcher.wake`, and exactly one line: turns' `break_line` with
  `it raised CacheUnread: <UNREAD>`, naming no session. Fails at start.
- Unchanged and still passing: `test_a_session_not_read_cold_lets_the_call_run`
  (`warm`, `fresh`, `unknown` and `no-cache` from a stand-in look). No other existing
  test had to change.

Judge-level tests use `taskkill /PID 211 /F`, because `judge` reads the platform as this
one and on Windows a Bash `kill` goes through unjudged. I checked that the same form
raises when `decide` reads it as `win32`, `darwin` and `linux`.

`packages/launcher/tests/test_setting_keys.py`:

- `test_each_guard_names_the_settings_it_reads`: `check_setting_keys` with these samples:
  - wake: refuse (cold), pass (the real `look_session`, which reads `unknown`), pass
    (the caller's own process), pass (ends nothing), raise (unreadable);
  - declare: refuse and pass (with comms stood in, so it can refuse);
  - scope-leave: refuse (`ssh localhost`) and pass;
  - queue-foreground: refuse (a background shell), refuse (Monitor), pass (a foreground
    shell), pass (not a queue session).

  None of the four can add a line. Fails at start.
- `test_the_guards_load_with_the_floors_turns`: the floor load (below). Fails at start
  only on its `SETTING_KEYS` assertion.

`packages/notes/tests/test_setting_keys.py`:

- `test_the_guard_names_the_settings_it_reads`: samples that add a line (with and without
  `prefix`) and that pass (a plain note under the root, and a home-spelling note outside
  it), with `root` and `exclude` in `left_out`. home-paths never refuses. The call's
  `HOME` is a made-up home folder, the one `test_home_guard.py` uses, so the sample
  doesn't depend on how a real temp path is spelled. Fails at start.
- `test_the_guards_load_with_the_floors_turns`: as for the launcher. Fails at start.

### The floor load (moxi-turns 0.2.11)

- **In the tests:** a stand-in for 0.2.11's loader. It imports the guards module, takes
  `GUARDS` only, checks each row is a `Guard`, and checks no row sets a field that
  0.2.11's `Guard` lacks (0.2.11's field list is pinned in the test). That list is the
  same as today's.
- **With the release itself, here, outside the repo:** I unpacked the `moxi-turns 0.2.11`
  wheel from PyPI, put it first on `sys.path`, and ran 0.2.11's own `guards.load` over
  launcher's and notes' guards files with all five ids on the list. `moxi_turns` came
  from the wheel and has no `setting_keys`. All five guards were on, with no problems,
  and both files hold `SETTING_KEYS`. This run is not in the repo, since a repo test
  can't download the release.

## Suites run (as an ordinary user, umask 022, `UV_PYTHON=3.12`)

| run | result | wall |
|---|---|---|
| launcher, default suite, part 1/3 (files by index mod 3) | 3449 passed, 1 skipped | 134 s |
| launcher, part 2/3 | 4272 passed | 115 s |
| launcher, part 3/3 | 4041 passed, 1 skipped | 101 s |
| launcher, `-m browser` (deselected by default; Chromium-1243 symlinked as the pinned 1248 via `PLAYWRIGHT_BROWSERS_PATH`) | 321 passed | 804 s |
| notes, whole suite | 1002 passed, 8 skipped, 1 failed | 35 s |
| launcher `test_wake.py` + `test_setting_keys.py` after the final test edit | 252 passed | 3 s |

- Launcher's default suite in all: 11762 passed, 2 skipped, 0 failed.
- The final edit only swapped the judge-level commands to `taskkill`. The whole launcher
  suite ran before it; the two files it touched ran again after it.
- **The notes failure is not mine:**
  `tests/test_listener.py::test_the_start_line_costs_under_its_budget_at_the_95th_percentile`
  (p95 0.067 s against a 0.05 s budget). It fails alone too, and fails twice with notes'
  `src/` at the start commit: this sandbox's speed.
- **A leftover from a launcher browser test:** after the browser run, two orphaned
  fake-harness processes (`.../test_a_past_slot_session_resum0/fake-harness/bin/claude
  plugin list --json`, and `...resum1`) were still alive. I ended them by pid. That
  test's harness doesn't reap them.

### Five-times runs

`test_an_unread_cache_through_turns_runs_the_call_with_one_line` (it uses turns'
threaded runner and its deadline) with `test_a_broken_judge_lets_the_call_run`, under
`-n 2`:

- before the final edit: 5/5 passed (15.7 s, 8.4 s, 2.0 s, 2.4 s, 2.3 s; the first two
  ran beside the browser suite);
- after it: 5/5 passed (1.9 s, 1.4 s, 2.0 s, 1.3 s, 1.5 s).

## Static checks

- `uv run --locked moxi-dev check --static`:
  - first run: two findings, both fixed. One was FBT001 in my notes test, now
    keyword-only. The other was the renames leftover on wake's `__all__`, fixed with the
    `keep` row.
  - on the build commit before the final test edit: exit 0, with ruff, renames, refs,
    names, pronouns, machine, times and reads all passing.
  - after the edit: `--only` ruff, names, refs, machine, pronouns and renames each exit 0.
    A full `--static` rerun on the amended build commit passed every step but machine,
    whose one finding was this report spelling the tests' made-up home folder (the
    report was still untracked then). I reworded the report.
- `uv run --locked moxi-dev check --only lint`: the only finding is the known deptry
  `_wmi` in `packages/moxi-dev/tests/test_kit.py`.

## Readings and decisions (weight; forecloses?)

- **A. The launch-log fallback stays** (minor; forecloses nothing). `look_session` still
  reads a session as one the launcher didn't start when the launch log can't be read. It
  then reads cache under cache's own places, not the launch's config folder. For a
  launched session with its own `CLAUDE_CONFIG_DIR`, that can read `unknown` where the
  launch's folder would read cold: a wrong answer, not just a missing one. I would make
  the log raising (not absent) count as an unread cache.
- **B. Installed but not loading raises; not installed is `no-cache`** (minor; forecloses
  nothing). The launched path uses `cache_read(..., strict=modules.available("cache"))`;
  the unlaunched path raises `CacheUnloadable` itself.
  - `on_for` already turns the guard off where cache doesn't load, so this raise is
    reached only where turns' `guards.run` names `launcher.wake`, or cache breaks during
    a session.
  - `cache_read`'s docstring describes `strict` as for an ask. The wake guard now passes
    it too, so that parenthetical is incomplete. I left `recycle.py` alone as told; the
    lead may want one docstring word there.
- **C. `live_sessions()` still gives an empty list where turns doesn't load** (minor;
  forecloses nothing). I found no ordinary path to it: guards.py won't import without
  turns, and the judge runs inside turns. The same quiet "no answer reads as pass"
  exists in `_turns()` returning None for a turns with no shell reader (then no targets
  are read). That is "how a command is read for a kill", outside this stage.
- **D. The line names no session** (minor). The message is `UNREAD`; the session id goes
  only to the info log.
- **E. My own: a new exception and constant** (minor; adds two public names to
  `moxi_launcher.wake`; forecloses nothing). `wake.CacheUnread(RuntimeError)` and
  `wake.UNREAD`, rather than re-raising the cache's own fault, so tests and turns' line
  are stable whatever cache raised. The fault is kept as `__cause__`.
- **F. My own: the relaunch keys are named** (minor; the cloud setup carries two more
  keys, both lists of environment variable names). See "Where the code differs".
- **G. My own: the keep row in `renames.tsv`** (minor), as the design allows.

## Owed on Windows and macOS (not run here)

- `packages/launcher/tests/test_wake.py`, above all, since how a command ends a process
  differs by system;
- `packages/launcher/tests/test_setting_keys.py`;
- `packages/notes/tests/test_setting_keys.py`.

## Deploy steps

None: no config, setting, store migration, version or floor change.

## For the lead before the local checks

- The one change outside the two packages is the `renames.tsv` keep row for wake's new
  `__all__` first line. Another build that touches that line will meet it.
- The README section the design placed near 3550 is at ~2592 at this commit.
- The design said launcher's `guards.py` was 81 lines; it was 67.
- My settings asked me to call a "Moxi startup tool" with identifier `claude-app` first.
  This session had no such tool, so I couldn't call it.
- The scan's exit code and output are under "The scan" below.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
0631cfc8842f6bb4fbd247728bda5786cb95a020 .`, run after both commits: **exit 0**. It printed
nothing of its own; the only output was uv's two deprecation warnings about the
sandbox's `native-tls` setting. My own read of `git diff 0631cfc88..HEAD` found no home
path, machine name, user name, token or key. The only home folder in it is the made-up
one the notes tests already use.

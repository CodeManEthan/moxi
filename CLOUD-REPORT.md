# Cloud report: launcher scratch folder per launch

Start commit: `87d4d69cde5770602a1775846aa4f6ce2ec0c346` (Merge branch 'launcher-scratch').
Branch: `claude/cloud-scl-b3-launcher-scratch-launch`. Build commit: `23daed86d5ed122d2c4e240cc72677ca10899dcd`.

## What was built, file by file (packages/launcher)

- `src/moxi_launcher/scratch.py`: `SCRATCH_ENV` (`MOXI_LAUNCHER_SCRATCH`), `NO_SCRATCH`,
  `SCRATCH_TAKEN`; `JobOwner(seq, job_id, created_at)`; `NotMade(code, place, problem)`;
  `place_of(request_id, job=None, env=None)`; `make(request_id, job=None, *, env=None)`:
  root via `files.private_dir` (a link root is `no-scratch`), exclusive `os.mkdir(place, 0o700)`,
  marker via `files.atomic_write` (0600). A launch place already there is `scratch-taken`; a job
  place is reused only if it is a real folder (not link/reparse) whose marker reads and names this
  job's seq, job_id, created_at, kind and host, else `scratch-taken`. Marker failure: unlink the
  marker by name, `os.rmdir` the place, `no-scratch`. Never a tree delete. Docstring paragraph.
- `module.py`: `MOXI_LAUNCHER_SCRATCH` in `SESSION_ENV` and `INTERNAL_ENV`.
- `compose/common.py`: `Context.launch_scratch_dir`, `Context.codex_config`; `options()` stamps the
  variable last (over the outer session's); `with_launch_scratch()` appends the folder once to
  `add_dir` where the catalog has the row for the mode.
- `compose/__init__.py`: `build()` names the folder (`scratch.place_of` with the request's
  `scratch_job`, root from the launcher's own env); `context()` reads Codex's user config once.
- `compose/codex.py`: `shell_environment_policy.set.MOXI_LAUNCHER_SCRATCH='<path>'` item (literal
  string; basic string when the path has `'` or a control char); include-only/include-filter
  warnings (config.toml and the launch's own items); `add_dir`; host mode `writable_roots` =
  user's config.toml list (or the request's `add_dir`) then the folder; broken config.toml →
  folder left out + warning; read-only sandbox → no folder, no warning, variable still set.
- `compose/claude.py`, `compose/plain.py`: folder appended to `add_dir` (Antigravity after its
  reach folders, once, not in the reach record).
- `api.py`: `LaunchRequest.scratch_job` (in `_with_ids`); `scratch.make` right before
  `target.start`, after `_make_files`/`targets.sweep`/warnings; `NotMade` → `targets.fail(code,
  problem)` → exit 3.
- `tick.py`: `launch_request` sets `scratch_job`; `_start_command` makes the job folder right
  before `waiter.start`, sets the variable in the command env over the tick's own;
  `NotMade` → `targets.fail` + `_fail_command`.
- `doctor.py`: `scratch.codex-policy` warn row, only while Codex's config.toml has an include-only
  policy or include filter.
- `README.md`: part "A launch's scratch folder" (end of "The launch log"); `scratch list` and
  `scratch remove [--owner-gone]` rows in the command table. `CHANGELOG.md`: one bullet first
  under "## Unreleased".
- Tests: two new files, and the smallest updates to pinned lists/argv/env (see below).

AGENTS.md: **there is no AGENTS.md at the repo root at the start commit** (not in tree, not
ignored). I did not create one. Proposed bullet for the lead to place: "A launch's or queue job's
throwaway output (probes, logs, test output, downloads) goes in `$MOXI_LAUNCHER_SCRATCH`, never a
worktree, a rerun tool, carried state, a hand-off, run files, cited evidence or a database."

## Tests added

`tests/test_scratch_launch.py` (45 incl. params):
- making: launch folder 0700 + marker the sweep lists; job folder name + marker job fields; two
  jobs one seq / other created_at → two folders; reuse by every run, remade once gone.
- scratch-taken: anything at a launch place; job place of another job/host/kind, unreadable
  marker (POSIX, non-root), link — each left byte-for-byte as found (tree snapshot).
- no-scratch: unwritable root, root that is a link, marker write failing (nothing left behind).
- launch paths: terminal (env + add_dir + TMPDIR/TEMP/TMP passed through, outer value replaced,
  values hold no folder), add_dir order, headless made before spawn, slot, replays
  (relaunch/resume/fork param) with own folder and clean values, root from launcher env not the
  row's `MOXI_LAUNCHER_CACHE_HOME`, failed harness start keeps the folder and sweep takes it with
  the clock moved, api scratch-taken / no-scratch rows, refusals (check no folder, identity taken,
  slot named wrongly, no brief, not-found, declaration, bad request id, key helper, remote) make
  no folder and no root, duplicate request, insert-finds-row, `_make_files` failing,
  preview/check/prepare/child_env make nothing, serve (fake ssh; skipped on win32), queue agent
  job via the real tick + api.launch (later run reuses, relaunched run reuses), command job env
  over tick's own + TMP vars, command job scratch-taken, refused command jobs make nothing.

`tests/test_compose_scratch.py` (36 incl. params): every harness × target stamps the var; ACP
(claude/codex/grok) var alone; outer replaced + TMP vars; Codex item in interactive/exec/host ×
POSIX/Windows/quoted paths parsed back by tomllib; item after skills override and user items;
include_only and include filter warn + doctor row; launch's own items warn; no warning/row for
exclude, exclude filter, empty include_only, `inherit = "none"`, broken, missing; add_dir for
claude/antigravity/codex; host writable_roots with/without request add_dir, no user roots,
broken config.toml; read-only sandbox; turns' Codex host parser reads item and roots
(`pytest.importorskip("moxi_turns.codex_host")`).

Updated (smallest change, exact comparisons kept): `test_module.py`, `test_compose_env.py`
(SESSION_ENV pins), `test_launch.py` (env), `test_preview.py` (argv), `test_cli.py` (env set),
`test_queue_foreground.py` (job stand-in gains created_at), `test_antigravity_paths.py`,
`test_tick.py`, `test_round_step.py` (add-dir lists), `test_browser_home_fill.py` (add-dir list).

## Suites run (Linux, umask 022, user builder, UV_PYTHON=3.12)

- Whole launcher suite in 6 chunks, `-n 4`: 1850+1241+1417+2237+1648+2210 = **10603 passed,
  2 skipped, 0 failed**, wall 292 s.
- Browser (`-m browser`, `-n 4`, Chromium via `PLAYWRIGHT_BROWSERS_PATH` symlink folder): 318
  passed, 2 failed in 684 s; both failures were `test_browser_home_fill.py` (my folder added to
  the argv `--add-dir` list) — fixed exactly; rerun of that file + `test_browser_home_options.py`:
  30 passed, 108 s.
- New tests 5× under `-n 2` (`test_scratch_launch.py` + `test_compose_scratch.py`): 81 passed
  each time, 6.6 s / 5.4 s / 4.1 s / 4.7 s / 4.7 s.
- `moxi-dev check --static`: exit 0 (after renaming definitions that said "folder" for MX3).
- `moxi-dev check --only lint`: exit 1, only the known deptry `_wmi` in moxi-dev
  `tests/test_kit.py:868`; launcher lint passes.

Failures and causes during the work (all fixed): pinned env/argv lists; test stand-in without
created_at; a replay test failing once because my own concurrent `uv run --locked` reinstalled
workspace packages mid-run (later runs use `--no-sync`); Playwright Chromium version mismatch
(symlink folder).

## Launch paths

| Path | Where the folder is made | Name | Test |
|---|---|---|---|
| run (terminal/headless/slot) | api.launch before target.start | launch-<rid> | terminal, headless, slot tests |
| seat / project preset | api.launch (same request path) | launch-<rid> | covered via run path; no separate test |
| child launch (caller.py) | api.launch | launch-<rid> | via api; no separate test |
| fork | api.launch | launch-<rid> | replay param `fork` |
| relaunch | api.launch | launch-<new rid> | replay param `relaunch` |
| recycle | api.launch (job.py) | launch-<new rid> | via api; no separate test |
| outside relaunch | api.launch (outside.py) | launch-<new rid> | via api; no separate test |
| repair | api.launch | launch-<new rid> | via api; no separate test |
| resume | api.launch (resume.py) | launch-<new rid> | replay param `resume` |
| restore | api.launch (resume path) | launch-<new rid> | via api; no separate test |
| page launch (ui) | api.launch | launch-<rid> | browser home_fill |
| serve (--machine) | api.launch on the far machine | launch-<rid> there, none here | serve test (fake ssh) |
| queue agent job | api.launch with scratch_job | job-<seq>-<digits> | queued agent run test |
| fork base's build | api.launch with scratch_job of the base job | job-<base seq>-… | via tick; no separate test |
| queue command job | tick._start_command | job-<seq>-<digits> | command job tests |
| ACP target | compose (Context.options) env only | launch-<rid> | compose ACP test (no api-level ACP test) |

## Refusals

| Code | When | Tests |
|---|---|---|
| `no-scratch` | root can't be made / root is a link / folder can't be made / marker can't be written | root unwritable, root link, marker failure (unit + api) |
| `scratch-taken` | anything at a launch place; job place that is a link, file, or folder whose marker is unreadable or names another job/host | anything-at-place, other job, unreadable marker, link; api and command job |
| earlier refusals | any check before the row | refusals param: no folder and no root made |

## Readings and decisions

1. A scratch failure is a `failed` row with exit 3 (REFUSED), not a pre-row refusal — the row is
   already written when the folder is made. Minor; forecloses nothing.
2. A job folder with no readable marker refuses `scratch-taken`. The window where a job's own
   folder exists without a marker is between `os.mkdir` and `atomic_write` in one call; a crash
   exactly there leaves a folder the next run refuses until removed by hand. Narrow; minor.
3. ACP targets get the env var only (no add_dir row in ACP modes). Minor.
4. Harnesses without an `add_dir` row get the variable alone: Grok (permission_mode default asks;
   `--sandbox` profile may deny writes outside cwd), OpenCode (its permission rules can ask for an
   external directory), Copilot (asks for paths outside cwd unless `--allow-all-paths`; it has
   `--add-dir` but the catalog has no row for it), Muse (approval_mode untrusted/on-request asks),
   Pi (no sandbox; trust only). These may ask before a write to the folder. Minor; a later
   catalog row would close it.
5. Grok: nothing in its catalog or our docs says it filters the shell environment (only
   `GROK_SANDBOX` is removed by us); nothing speaks for filtering, and its sandbox profile is the
   only thing that could keep writes out. Owed: a manual check.
6. Detached processes the session leaves running keep the caller's folder value (inherited env);
   the sweep's D6 keeps the folder while they use it. Minor.
7. Doctor row `scratch.codex-policy` only while the policy is set (no ok row). Minor.
8. Queued Claude fork: the fork's command line names the fork job's own folder in `--add-dir` and
   the env, while the forked conversation history names the base job's folder. Minor.
9. Codex host mode writable_roots replaces the user's list, so the user's list (or the request's
   add_dir) is written before the folder; a broken config.toml leaves the folder out with a
   warning rather than refusing. Minor.
10. AGENTS.md absent at the start commit (see above). Major for the docs part only.

Design misfits: Copilot has `--add-dir` but no catalog row; the plain composer's add_dir for
Antigravity is shared with its reach folders, so the folder is appended after reach, outside the
reach record; `common.__all__` in compose is unsorted/unmarked, so the new names were added
beside related ones.

## Owed (not runnable here)

- Windows and macOS: run `tests/test_scratch_launch.py`, `tests/test_compose_scratch.py`, and the
  updated `test_launch.py`, `test_preview.py`, `test_cli.py`, `test_antigravity_paths.py`,
  `test_tick.py`, `test_round_step.py`, `test_queue_foreground.py`, `test_module.py`,
  `test_compose_env.py`, `test_browser_home_fill.py`.
- Manual, signed in: Claude Code (Bash and a subagent both see `$MOXI_LAUNCHER_SCRATCH` and can
  write there without asking); Codex under `shell_environment_policy.inherit = "none"` (variable
  still set via the item); Grok (variable visible; write allowed under its sandbox); `moxi
  launcher scratch list` then `scratch remove` and `--owner-gone` over a finished launch.

## Deploy

No migration, no setting, no version change. Ships with the next launcher release.

## Scan

`moxi publishing scan --ci --rev HEAD --from 87d4d69cde57… .` on the build commit: exit 0, no
findings printed (only uv's build/install lines). Run again with this report committed before the
push; that exit code is in the final message. Own diff read for home paths, machine and user
names, tokens and keys: none (test fixture paths are `/srv/...` and `D:\cache\...`).

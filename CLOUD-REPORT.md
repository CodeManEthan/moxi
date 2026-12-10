# Cloud report: Pi's harness row (core and moxi-dev)

## Start commit

`claude/cloud-pi-b16-core-row` fetched; HEAD was `f46760179864dd52a76e5a9a880d0ec06ae207db`
as required (empty start commit on top of `d848e9b006f80a137314589fedfe38fa2d75f94d`,
"core: ship a harness row for Pi").

## Diff check

Row in `packages/moxi/src/moxi/_harness_rows.py`, appended last: name `pi`, display name
`Pi`, programs `("pi",)`, `own_dir_env` `PI_CODING_AGENT_DIR`, `own_dir` `~/.pi/agent`,
tool marks `PI_CODING_AGENT`, `PI_SESSION_ID`, `PI_SESSION_FILE` in that order. Matches
the design.

| File | State |
|---|---|
| moxi `src/moxi/_harness_rows.py` | done (row last, facts and order as designed) |
| moxi `src/moxi/terminal/_record.py` | done (docstring list names `PI_CODING_AGENT_DIR`; `FIXED` is built from the rows) |
| moxi `src/moxi/terminal/_walk.py` | done (docstring program list names `pi`) |
| moxi `README.md` | done (shipped-rows table has Pi's line) |
| moxi `CHANGELOG.md` | done (Unreleased line) |
| moxi `tests/test_harnesses.py` | done (shipped list, facts, own dir from variable, default when unset/empty, Windows) |
| moxi `tests/test_terminal_record.py` | done (exact set of shipped home variables includes `PI_CODING_AGENT_DIR`) |
| moxi-dev `src/moxi_dev/testing.py` | done (`AGENT_ENV_PREFIXES` gains `PI_`; module docstring and comment name Pi) |
| moxi-dev `tests/test_fence.py` | done (both exact fenced-env pins gain `PI_CODING_AGENT_DIR`) |
| moxi-dev `CHANGELOG.md` | done (Unreleased line) |

Lists grepped for completeness (`agy`, `antigravity`, `GROK_HOME`, `MUSE_`, `Grok Build`,
`Muse Code`, `OPENCODE_CONFIG_DIR`):

- `moxi/src/moxi/terminal/_walk.py:15` (programs): names `pi`. OK.
- `moxi/src/moxi/terminal/_walk.py:62` (`claude`, `codex`, `antigravity` for an `agy` process, …): examples, not a complete list. OK.
- `moxi/src/moxi/terminal/_record.py:19`: names `PI_CODING_AGENT_DIR`. OK.
- `moxi/README.md:164-172` table: names Pi. OK.
- `moxi-dev/src/moxi_dev/testing.py:148` and `:652`: name `PI_`. OK.
- `moxi-dev/src/moxi_dev/testing.py:665` `HARNESS_MARKER_ENV` (Grok/Muse markers for generic names): a different set, only for harnesses that set generic names. Pi is correctly not in it.
- **GAP, `packages/moxi/src/moxi/settings.toml:31-32`**: the `[harnesses]` comment says "Moxi ships rows for claude, codex, opencode, grok, muse and antigravity" — a complete list that does not name pi. Suggested: "…for claude, codex, opencode, grok, muse, antigravity and pi". No test or static step catches it, so not fixed here (left for the lead).
- **GAP, `packages/moxi-dev/README.md:581`**: the run-level clear's prefixes, "every name starting `CLAUDE`, `CODEX_`, `OPENCODE`, `GROK_` or `MUSE_`", does not name `PI_`. Suggested: "`CLAUDE`, `CODEX_`, `OPENCODE`, `GROK_`, `MUSE_` or `PI_`". No test or static step catches it, so not fixed here (left for the lead).
- **Stale pin, `packages/moxi/tests/test_doctor_run.py:1529` and `:1535`**: the harness-table ok row's display-name list. This failed in the suite and was fixed (below).

## Fix commits (each ends `[skip ci]`)

1. `7d9cc7013` core: the doctor's harness-table row names Pi — `packages/moxi/tests/test_doctor_run.py`: `test_the_ok_row_lists_the_known_harnesses`'s two exact strings end with `, Pi` (`…Antigravity, Pi` and `…Antigravity, Pi; yours: Copilot CLI`). Cause: the new row; the doctor lists every known row's display name.
2. `b4e130b4c` core: name Pi's default-folder test by its dir — `packages/moxi/tests/test_harnesses.py`: renamed `test_pi_s_own_dir_unset_or_empty_is_its_agent_folder_under_the_home` → `…_agent_dir_under_the_home`. Cause: names step MX3 refuses "folder" in a definition name (stage's own new test).
3. `2ba869117` moxi-dev: the run-level clear test stamps Pi's session — `packages/moxi-dev/tests/test_fence.py`: `SESSION_SOURCE` gains `PI_CODING_AGENT`, `PI_SESSION_ID`, `PI_SESSION_FILE`, `PI_PROVIDER`, `PI_MODEL`, `PI_CODING_AGENT_DIR`; `RUN_SOURCE` gains `PIXEL`. Cause: refs step refused the comment in `testing.py:648-649` citing `PI_PROVIDER` and `PI_MODEL`, which nothing in the repo defined (the existing `GROK_SANDBOX`/`MUSE_*` citations pass the same way, through this dict). It now proves `test_the_clear_takes_the_session_and_keeps_what_the_run_needs` clears every Pi name and keeps a `PI`-starting name without the underscore.

No timing test was added (none of the above waits on time, a process or a socket).

## Suites (as user `builder`, UV_PYTHON=3.12, `-n 4`, default markers, no split needed)

| Run | Result | Wall |
|---|---|---|
| packages/moxi at start commit | 3 failed, 5634 passed, 169 skipped, 0 errors | 76 s |
| packages/moxi after fixes | 2 failed, 5635 passed, 169 skipped, 0 errors | 71 s |
| packages/moxi-dev after fixes | 0 failed, 2589 passed, 16 skipped, 0 errors | 67 s |
| targeted after fixes: moxi test_doctor_run.py + test_harnesses.py | 231 passed | 5 s |
| targeted after fixes: moxi-dev test_fence.py | 92 passed | 6 s |

Failures:
- `tests/test_doctor_run.py::test_the_ok_row_lists_the_known_harnesses` — stage's own, fixed (commit 1).
- `tests/test_units_systemd.py::test_systemd_analyze_verifies_every_generated_file` and `::test_systemd_analyze_reads_the_path_line` — sandbox: `systemd-analyze` prints "Failed to connect to system bus: No such file or directory". Same two fail on `d848e9b00^` in a separate worktree (2 failed, 183 passed for that file); worktree removed.

## Static steps (`moxi-dev check --static`, as root, from repo root)

Root's git refused the builder-owned checkout ("dubious ownership"), so root's own git config got `safe.directory` for the checkout; nothing in the repo changed.

- Start commit: tags pass, **refs fail** (testing.py:648/649 `PI_PROVIDER`, `PI_MODEL`), **names fail** (MX3 on test_harnesses.py:248), ruff, renames, release, pronouns, machine, times, reads pass. Exit 1. 227 s.
- After fixes (same tree as `2ba869117`): tags, refs, names, ruff, renames, release, pronouns, machine, times, reads **all pass**, exit 0, 236 s. ("reads: unread … which fails nothing" lines and the cache/comms/slots OS-classifier lines are informational and existed already.)

## Scan

`moxi publishing scan --ci --rev HEAD --from f46760179… .`: first run exit 3, three `session-link` hits — the fix commits' `Claude-Session:` trailer lines. That trailer was removed from those three unpushed commits (messages only; trees unchanged; `Co-Authored-By` kept), and the scan then exited 0 with no hits. Re-run after this report's final edit: exit 0. Own read of `git diff f46760179..HEAD`: no home path, machine name, user name, token or key (the test values `/real/.pi/agent`, `/real/p.jsonl` are made-up paths like the existing `/real/.claude`).

## Windows agent test (node.exe), for the lead's live proof

From `_walk.py`: the program sign (`harness()` → `owner()`) matches the base name of a process's first argument (on Windows after dropping `.exe`, without case) against the rows' programs, alone or followed by `-`. A Pi started through npm's `pi.cmd` shim runs as `node.exe …\pi\dist\cli.js`, so its argv[0] base is `node`, and the program sign will likely miss unless Pi's process title reaches argv[0] (on Windows it does not change the image name). The tool-mark sign does not depend on that: `Run.here()` records which shipped tool marks are present in the run's own start environment, and `own_env()` returns E2 from the first one before any process is read. So a Moxi command started by Pi's tools with `PI_CODING_AGENT`/`PI_SESSION_ID` set is named Pi on every OS. What may miss on Windows is only a process tree with Pi above it and no Pi mark in the run's environment.

## Other packages' exact pins

None found that the row breaks. `launcher/src/moxi_launcher/compose/common.py:187` `PROFILE_ENVS` now includes `PI_CODING_AGENT_DIR` (classed RECORDED); `launcher/tests/test_replay.py:273` only parametrises members, not the exact set. `launcher/tests/test_harness_homes.py:54` checks each launcher catalog has a row (unaffected). `usage`/`sessions`/`launcher` keep their own harness lists (later stages). Not run here, as instructed.

## Decisions for the lead

- `PI_` clear prefix is broad (minor): any unrelated `PI_*` variable in the environment of a test run is removed from it. Low impact for tests; forecloses nothing.
- Program `pi` with the "`pi` or `pi-…`" helper rule (minor): a process named e.g. `pi-something` above a Moxi run would be named Pi by the agent test. Same rule as other rows; noting only because `pi` is short.
- Pi's folder is not in `_guard_impl.py`'s write-guard resolvers, left out as the design says.

## Left undone

- The two doc gaps above (`settings.toml:31-32`, moxi-dev `README.md:581`): report only, per the instructions (no failing test or step).
- Windows live proof: the lead's.

## Before the local checks

Drop this report commit; re-commit the three fix commits without `[skip ci]`.

# B21 remote and fleet doctor rows

## Slice B21: the whole stage

Commit `84780e6f` on `claude/cloud-build-dw-b21`, from base `236aa494cafedd43f5c8199bbb1876299e8bec41`. No slice was on the branch before it.

What was built:

- remote's `doctor.py`: each `warn` or `fail` state of the sweep timer row passes `problem`. Its remedy is `fix_words`, plus a `fix_command` list where one command can run on its own. `SWEEP` and `SET_UP` are now word tuples written out whole, not split from a string. Nobody outside `doctor.py` reads them (checked with git grep). `detail`, the row's name, its state and its order are all unchanged. The `off` row and the `ok` row are unchanged too.
- The settings refusal (`run.RemoteError` from `sweep.targets`) keeps the error's own `fix` whole, beside its sentence. That fix is ready-made.
- remote's `module.py`: `ANNOUNCES = 6` and `SHORT_SUMMARY = "runs commands on your recorded machines"`. The `sweep` timer gets `title` `Remote work folder sweep` and `purpose` `Removes the work folders that runs left behind on your recorded machines, once they are stale.` `doc` is unchanged.
- fleet's `module.py`: `SHORT_SUMMARY = "a lead session over your other agents"`. Nothing else in fleet changed.
- remote's `tests/rows-pending.txt` is removed, because its only line was `doctor.py`.
- Changelog lines for both packages.
- Tests: `remote/tests/test_doctor.py` asserts `problem`, all of `fix_words`, `fix_command` and the whole `fix` for every warn and fail state. `remote/tests/test_module.py` checks the timer's words, the words' schema under 6, and that the timer's digest is the same with or without the words. `fleet/tests/test_settings.py` checks fleet's short line.

One `git grep` for `Row(` or `record(` across both packages' `src` found nothing outside remote's `doctor.py`.

Remote's sweep timer by its present name: `git grep` found nothing in any other package's tests that names it (`sweep timer`, `moxi-remote-sweep`, or the remote and fleet announcements). No test elsewhere was changed.

No page file changed, so this stage has no render test. No switch, no deploy step and no migration.

### Row ledger

| State | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| fail: sweep targets can't be read (machines or remote settings) | `exc.fix` | The hourly sweep can't tell which machines to reach, since a settings file here can't be read | none: the settings error's `fix` stays as `fix` | none |
| warn: no target, roles named | record a machine with one of those roles, or change sweep.roles | The hourly sweep is on, but no recorded machine it reaches over ssh holds one of its roles | Give a machine reached by ssh one of the roles in sweep.roles, or change sweep.roles | none (both alternatives need a name filled in) |
| warn: no target, `sweep.roles = []` | same | The hourly sweep is on, but no machine role is set for it to reach | Name the roles of the machines to sweep in sweep.roles | none |
| fail: the sweep record can't be read | `moxi install remote` | This machine's record of the last hourly sweep can't be read | Set up the hourly sweep's timer again, and its next pass writes a new record | `moxi install remote` |
| warn: no timed pass has finished yet | `moxi install remote` | The hourly sweep is on, but no pass of it has finished yet | Set up the hourly sweep's timer again if it was turned on over an hour ago | `moxi install remote` |
| warn: pass stopped before any machine, fresh | `moxi remote sweep` | The last hourly sweep stopped here before it reached any machine | Run the sweep by hand to see what stops it | `moxi remote sweep` |
| warn: pass stopped before any machine, over 2h | `moxi install remote` | The last hourly sweep stopped here before it reached any machine, over 2 hours ago | Set up the hourly sweep's timer again, then run the sweep by hand to see what stops it | `moxi install remote` |
| warn: one machine not swept, fresh | `moxi remote sweep` | The last hourly sweep failed on one recorded machine | Run the sweep by hand to see what it runs into on the machine | `moxi remote sweep` |
| warn: N machines not swept, fresh | `moxi remote sweep` | The last hourly sweep failed on N recorded machines | Run the sweep by hand to see what it runs into on each machine | `moxi remote sweep` |
| warn: machine(s) not swept, over 2h | `moxi install remote` | The same sentence + `, over 2 hours ago` | Set up the hourly sweep's timer again, then run the sweep by hand to see what it runs into on the machine (or: on each machine) | `moxi install remote` |
| warn: a complete pass, over 2h | `moxi install remote` | The hourly sweep on this machine has not finished a pass in over 2 hours | Set up the hourly sweep's timer again | `moxi install remote` |

Machine names, roles, the record's error and each machine's line stay in `detail`. No command names a path, so no row needs a test for paths with spaces or backslashes.

### Coverage

A test reaches every state in the table except one: several machines not swept in a pass older than 2h. That is `doctor.py` `_last`, with `many` and `stale` both true. Its sentence comes from the same f-string as the asserted one-machine stale case and the asserted several-machine fresh case. Its words come from the same `_remedy` call.

### Tests and checks

All of these ran on Linux in this sandbox, as user `checker`, from the repository root, with `-n 2` and one run at a time.

- `packages/remote/tests`: 171 passed, 7 skipped, in 110 s. All 7 skips are Windows-only far-PowerShell tests in `test_far.py`.
- `packages/fleet/tests`: 133 passed in 4.8 s.
- The slow tier (`-o addopts= -m 'slow and not browser and not live and not build'`) and the browser tier (`-m browser`): neither package has any such tests. All were deselected (remote 179, fleet 133).
- After the last rename (`_remedy`'s flag became keyword-only, for ruff's FBT001): `test_doctor.py`, `test_module.py` and `test_contract.py` passed, 18 tests.
- `moxi-dev check --only names` passed. `--only ruff` passed after the FBT001 fix. `--only lint` passed for fleet and remote. The "undeclared dependencies" notes are there at the base as well and fail nothing.
- `moxi-dev check --static` exited 0 in 188.1 s: names, ruff, reads, release, refs, pronouns, machine and times all passed.
- No test was added that waits on time, a process or a socket. The doctor tests patch `time.time`, so there were no five repeats to run.

### Native test files

- `packages/remote/tests/test_doctor.py`
- `packages/remote/tests/test_module.py`
- `packages/fleet/tests/test_settings.py`

## Decisions

All of these are minor, and none forecloses anything.

- **No targets, minor.** The sentence and words split on whether `sweep.roles` is empty. With roles named, the words say how to give a machine a role. With none named, they say to name roles. Neither has a command, because each alternative needs a name filled in.
- **Settings refusal, minor.** `exc.fix` (the `ConfigError` fix) stays as `fix`. If that fix is ever None, the row has a sentence but no remedy, as it did before.
- **Failed and stale, minor.** The sentence names both faults by adding `, over 2 hours ago`. The command is the timer set-up, and the words name the sweep by hand that follows it. The set-up alone leaves nothing worse.
- **Which side, minor.** "here" and "this machine" mark this machine's timer, record or settings. "failed on N recorded machines" marks the far side.
- **Timer title, minor.** `Remote work folder sweep`. No other package's test names the timer, so no test elsewhere follows the new title.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, 735M, 35,280 files (excluding `.git`). Its clone was there before my first command, so I can't tell how long it took.
  - Files I read: `notes/designs/doctor-words/cloud-prompt-b21.md`, `brief-b21-build-1.md`, `base-b21-1.md`, `note-b21.md`, `slices-b21.txt`, `design.md` (sections 1 to 4, 8 and 9, plus the stage TOML for B20 to B22 and the trace tables), `facts.md` (the remote and fleet lines), `b25-build.md` (first 120 lines), `lead-notes.md` (grep for B21, B25 and remote), `verify-b28-dw-b28-vb1.md` (first 80 lines), `verify-b12-dw-b12-vb1.md` and `verify-b13-dw-b13-vb1.md` (their finding lines), and `notes/designs/ui-services-facts/design.md` section 7.
  - Missing files: none. Every file I was sent to was in the copy.
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch). There is no round store here. No switch was needed.
  - Runs on mini-2 (Windows) and mac-1 (macOS), and `moxi remote run`.
  - The commit step's `moxi repo rules` and its Commit-Check trailer. I committed with a plain message ending `[skip ci]`.
  - The commit and module-shaping skills. I followed CONTRIBUTING.md's naming instead: a timer's words beside its `doc`, and `SHORT_SUMMARY` after `SUMMARY`.
  - Firefox, WebKit and a render set. Neither package has browser tests, so none were owed.
- **What I installed or worked around:**
  - `/etc/uv/uv.toml` with native-tls, the `checker` user, uv and the CA bundle copied: under 5 s.
  - tini through apt: included in those 5 s.
  - `moxi-dev check --only` refuses `--base`, so I ran it without: under 1 min lost.
  - One `sleep` was moved to the background by the harness. It finished on its own.
- **Times (UTC):**
  - First command: 15:08:39.
  - Commit push: about 15:24.
  - Test and check runs took about 9 minutes of the wall time: the suites 2 min, names 67 s, static 188 s, and the rest short.
- **Tokens,** at 15:25:08 UTC, from `/root/.claude/projects/-home-user/afe24b4b-….jsonl`, summed once per message id: input 96, cache read 5,490,780, cache creation 118,192, output 27,065, over 51 requests.

## Hand-in

state: done
left: none
owed: Windows (mini-2) and macOS (mac-1) runs of the changed test files, from the repository root: `uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/remote/tests/test_doctor.py packages/remote/tests/test_module.py`, and separately `uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/fleet/tests/test_settings.py`, each bounded by `timeout -s INT -k 30 300`, with PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring and MOXI_USAGE_STATE_HOME and CLAUDE_CONFIG_DIR unset
owed: the cloud check, `moxi rounds check moxi/doctor-words B21 --wait`, which the lead or the queue runs; then finish

Stage B21 is built in one commit, `84780e6f`. Remote's row is converted, both short lines are in, the timer has its words, and the waiting list is gone. No page, switch or deploy step.

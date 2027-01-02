# Changelog

## Unreleased

- A check of changed web files runs `npm ci` before comparing built files
  when the worktree has Node and npm but no `node_modules`.

- The scoped GitHub check gives the rounds suite 45 minutes within a 75-minute
  job, leaving time for browser and runner setup.

- Windows landing checks for rounds allow two hours, with 100 minutes of test
  time each for the third and rest legs.

- The root license checks out with LF even when Git uses `core.autocrlf`, so
  the generated package's license matches it byte for byte.

- Under `MOXI_TEST_PART` the test kit cuts the part after `MOXI_TEST_TIMED` holds the
  timed tests back, in one hook, so a part's `collected`, `digest` and `selected` leave
  the held tests out and every part holds back the same ones. The part was cut first,
  so a part that held a timed test counted it as selected and never ran it, and a check
  in two halves read fewer tests run than selected. Under `moxi-dev check --part`, a
  session whose every test is timed collects none in either half, and exit 5 passes it
  (`empty` in the receipt) when the run held one test or more.
- `moxi-dev shots` counts a merge on the build's line as `moxi rounds` does: only the
  paths where the merge differs from the merged side as well. A merge of the target
  brought in every path the target changed, so modules the build never touched were
  shot, and a change of the target's to the shared kit added a sample.
- `moxi-dev check --part K/2 --receipt PATH` runs one of two halves of a check: the
  same plan, the whole-tree steps, stamps and lint included, with every suite and
  every session of dependent files under `MOXI_TEST_PART=K/2`, no line-pass reuse and
  no durations record. The JSON receipt lists every session of the plan before the
  first runs and completes each as it ends, with its collection before the cut, its
  digest, the tests it selected and ran, and its exit; a run cut in the middle leaves
  a receipt that reads incomplete. A part first removes a receipt an earlier run left
  at PATH, so a check that stops before its pick leaves none. Exit 5 passes only for a
  session whose collection proves an empty half.
- Under `MOXI_TEST_PART` the test kit writes a `part` entry into the run's durations:
  the tests collected before the cut, the SHA-256 of their ids in order, the tests
  selected and ran (each once under xdist and across reruns), the tests of a tier left
  out, and whether every xdist worker collected the same. It is written at the cut and
  again at the run's end; a write at the cut the system refuses passes, as xdist's
  workers replace the same file at once.
- `moxi-dev shots --at base` shoots a named page with the test the tip's index names
  for it, where the base holds that test, so a page several packages' render tests
  shoot is taken at the base as at the tip. It was shot by its own package's tests.
- The scoped check adds other packages' browser test files that draw a change, with no
  dependency between the packages, and runs them with their browser tests: those that
  show a module's changed declared words (the text with a space in it of a `module.py`,
  or of a file it takes a value from, where a package's page draws that declaration),
  and those that name a changed page source's `moxi-<package>-` tags or events, or a
  changed page server's routes. `--pick` says each added file and why on stderr.
- The check fails, by name, on a browser test file that reads the change and that
  `main`'s tip holds while the tree lacks it or holds an older form of it, with the way
  on: merge `main`, then check again. A tip that can't be read is said and fails
  nothing.
- `moxi-dev shots` names a package whose changed test file holds a `render` mark, as
  a changed page path does, so a new or changed render test is shot.
- The check's durations records are bounded: each write keeps the newest 50 by their
  last write and removes the rest. They grew by one per checked commit before.
- A change to a package's `module.py` picks services as well, in the check's touched
  pick and with the dependents: services' page and its browser tests draw every
  installed module's timers and daemons.
- A temp tree whose own root refuses its removal gets owner read and write on that root
  alone, no longer on every folder above it.
- The dev group names every workspace package. A change to any package's setup is
  checked with that package installed, and settling an install from this environment
  reaches each package's setup.
- The identifier table's file is gone. Nothing read it.
- The module contract check holds a constant `START_LINE` to one line and at most
  300 characters. The value `row` requires a registered `start` row in turns.
- The reading of the kernel's memory kill records, and the sorting of one into the
  run's own cap, a group's or the machine, moved into the core
  (`moxi.proc.memory_kills`). `moxi-dev check`, `test`, `timed` and `cap` name the cap
  that ended a run from it, in the same words and from the same reads as before.
- `moxi-dev check` also runs dependent test files that read a touched package. It
  follows the names each test imports from its helpers and the code that runs when
  those helpers load. The check prints why each file ran, and `--pick` lists them
  under `readers`. The merge queue's wider check covers the core's dependents,
  tests of the core and moxi-dev, other packages' browser tests, and reads that the
  test source does not show.
- `moxi-dev check` picks moxi-dev for a change to the repository's `files.yml` workflow,
  which runs named test files at one commit on GitHub's Windows or macOS and which
  moxi-dev's tests hold.
- `moxi-dev check` and `moxi-dev contract` know the core's new public module
  `moxi.choices`, so a module may import it.
- The contract check gains check 10, which refuses a failing or warning doctor row in
  `src/` without `problem=` or with its words in a form they don't take, but in the
  files a package's `tests/rows-pending.txt` lists, and check 11, which refuses a
  catalogue row whose `requires` differs from the package's dependencies. Check 7
  holds a `SHORT_SUMMARY` to 48 characters with no full stop. `moxi-dev new` and the
  release step name `requires` in the catalogue line they ask for.
- `moxi-dev settle-changelogs --target REV --tip REV`: in a merge not committed yet, a
  build's new CHANGELOG lines go back under `## Unreleased` where the target has released
  since the build left it, and the released sections stay as the target has them. A merge
  queue runs it through rounds' `settled_files` setting.
- The test fence waits for the writes a module finishes on a thread of its own (turns'
  record of a start's sizes) before it goes up and before it comes down, so such a write
  never lands in another test's fence.

## 0.1.3 (2026-12-24)

- `moxi-dev check`'s skip and shown-time steps, its durations record, `moxi-dev timed`,
  `timed show`, `timed take` and `moxi-dev shots` run git through the core, with a limit of
  ten minutes. A git that gave no answer is said as that, where it could let a package
  stand on a check rounds recorded, or read as a tree outside git, a tree with no changes,
  or a base from before the shown-time step. A package git gave no answer about runs its
  suite, and the output says why. `timed take --record-dir` needs no git.
- `moxi-dev timed`, `timed show`, `timed take` and the durations record say git's words for a
  repository git refuses to read, where they took the folder for one outside git.
- `moxi-dev timed` exits 2 with git's words when git can't list the tree's changes, where
  it kept the run as the commit's.
- `moxi-dev check` has a `starts` step (`MX8`): a helper Python starts with `-P` or `-I`.
  It runs with the static steps and alone as `--only starts`.
- Helper processes start with `-P`, so they run the same from every folder.
- Programs start with the environment the command was given.
- `moxi-dev check`, `contract` and `precheck` run git through the core, with a limit of
  ten minutes where a git that hung held them for good. A git that gave no answer
  (out of time, ended, or not on PATH) is said as that, where it could read as "not in a
  git checkout", "no merge base", a `--target` that names no commit, or a tree that moved
  during a pre-check part. The contract check still walks the folder where there is no git
  to ask.
- The core's `github` is one of the core modules another module may import
  (`CORE_MODULES`).
- The contract check counts `git` among the core modules another module may import, and
  the names check reads its surface.
- The browser jobs' apt retry moves each later try to another of Ubuntu's own archive
  hosts: after a try that reached its limit or whose fetch failed, the next host goes to
  the head of the runner's apt mirror list (its own hosts in order, then
  archive.ubuntu.com and security.ubuntu.com), and the log names the host each try uses.
  The packages are still checked with the sources' Ubuntu keyring; the limits and the
  12-minute window are as before.
- `moxi-dev check` no longer runs the `renames` step, so `--static` and the full check
  no longer read the whole tree against the identifier table; the summary line has no
  `renames` field, and `--only renames` is a usage error. A pre-check record that holds
  a `static:renames` part still reads, and the part is not asked for.
- `moxi-dev`'s `rename` verb is gone, and the package no longer ships the identifier
  table.
- `moxi-dev check`'s release step refuses a line a change adds to a `CHANGELOG.md` that
  would stand under a version already released on the branch it lands on: it merges each
  CHANGELOG as git will (the file's `union` driver, the work tree's uncommitted lines
  included), and the problem names the line, the version and the fix, to move the line
  under that branch's `## Unreleased`. Correcting or removing a line of a released version
  passes, and so does a line that could be either. A release commit, a package new there,
  a merge with a conflict and a check that reads no changed paths (`--full`, `--static`)
  pass as before.
- `moxi-dev check` and `moxi-dev precheck show` and `run` take `--target REV`, the branch
  the change lands on, for a `--base` that names the merge base, where no later release
  shows. Without it the tip of `--base` is the target. A name that can't be read here, or
  is an older copy than the base, is said, and the base is used.
- `--basetemp` refuses the folder of a pytest run still in progress, a numbered
  `pytest-<N>` whose `.lock` names a process that runs, and any path inside it, since
  pytest empties the folder it is given. A test run that a test of that same run starts
  inside the run's own folder is let through.
- `moxi-dev timed show` names the error and the location of the same exception, the
  last of a chain (`raise ... from ...`, or an error raised while handling another),
  where it used to pair the first exception's error with the last one's line.
- `moxi-dev precheck settings` holds the Python the project asks for, `3.12`, where it
  held the version the check's environment had: unknown until lint made that
  environment, and the patch version after, so each part that passed before lint was
  owed again. The settings change once with this update: each branch's pre-check owes
  its parts once more.
- `moxi_dev.setting_keys.check_setting_keys` runs a module's guards on sample calls, each
  in a new empty home, and fails a guard that reads a setting its `SETTING_KEYS` entry
  doesn't name.
- The pytest kit accepts `MOXI_TEST_PART=k/n`, n of 1 or more: it keeps every nth test
  of what the rest of the selection and the run's `-m` and `-k` leave, in collected
  order, from the kth on. `moxi-dev check` clears it from a suite's environment.
- The contract check counts `mentions` among the core modules another module may import.
- `moxi_dev.keep_sorted.check` skips the test that calls it, by raising
  `unittest.SkipTest`, where the package is in no git repository: neither its directory
  nor any above it holds a `.git`. It used to fail there with git's exit 128. Where there
  is a `.git` and git fails, it still fails.
- `moxi-dev shots` screenshots the pages the commits since `--since` change, through each
  package's render tests (`pytest -m render --ui-shots DIR`), with an empty-shell shot of
  a changed module that has none and a capped sample when ui's shared kit changes, and
  writes the `index.json` that `moxi rounds render` reads. The README shows a Moxi
  checkout's render command.
- The contract check counts `code` among the core modules another module may import.
- A tick whose run exits 3 exits 0, so services doesn't read a run with no failures and
  some tests not measured as failed. Its tick file keeps `run_exit` and `not_measured`.
  `TICK_VERSION` is 7: run `schedule` again on each machine.
- Under `moxi-dev timed`, a timed test that passes without calling `timed_reading` fails
  and says so. The timed record keeps a skip's and an xfail's reason, and
  `moxi-dev timed show` prints a row's cause after "no reading".
- `moxi-dev check`'s release step refuses a `CHANGELOG.md` with no `## Unreleased`
  heading, and its fix says how to add one. Such a file used to pass when its first
  version heading was the package's version.
- `moxi-dev check --with-dependents`, and `--pick` with it, no longer carries a change
  past a dependency group. It follows dependencies and optional dependencies from package
  to package as before, then adds each package whose dependency groups name one it
  reached, and nothing that depends on a package added that way. A break that only those
  would show is found by a run of every package. The lock, the root files and the check's
  own code still pick every package, and the pick without the flag is unchanged.

## 0.1.2 (2026-12-18)

- What other packages' tests take from moxi-dev imports without moxi-publishing,
  moxi-secrets or Ruff, as a release test's fence (moxi-dev installed without its
  requirements) has it: `moxi_dev.keep_sorted` reads Markdown's prose lines from the new
  `moxi_dev.prose`, not from the release step, `moxi_dev.check` imports the release and
  tag steps where they run, `moxi_dev.ruff_check` imports Ruff where it runs it, and
  `moxi_dev.machine_text` imports secrets where it reads the private-names list. Without
  moxi-secrets installed there is no list: one file's check (`check_text`) finds no
  private name, and the machine-text step stops with exit 2. The two fence tests that
  need moxi-launcher and moxi-memory, which only the dev group installs, skip without
  them, and the one that imports every workspace plugin skips without moxi-ui too.
- `moxi-dev check`'s web step runs every web workspace's Node tests (`npm test
  --workspaces --if-present`, the merge queue's web job's line) after a passing `npm run
  check`, in a scoped check whose changed paths hold a web input and in a `--full` check.
  A failing test reads `web fail` and stops the check before the sync; a change with no
  web input, and a `--package` check without `--full`, run no Node tests. The pre-check's
  stamps part hands the step its changed paths, so it runs the same tests the check
  would, and, like the check, fails a web change where Node can't run.
- Rounds' Windows and macOS jobs run three legs (`first`, `second`, `rest`): the old
  first leg's files are split between the first two by hosted-scaled time, so each leg
  stays well inside its hour on a hosted runner; `rest` still runs every other file.
- The contract check counts `words` among the core modules another module may import.
- The core's table of modules another module may import (`CORE_MODULES`) holds
  `owned`.
- The contract check counts `accounts` among the core modules another module may import,
  and the names check reads its surface.
- The contract check counts `source` among the core modules another module may import,
  and the names check reads its surface.
- `moxi-dev timed schedule` puts the scheduled timed run on the `moxi services` registry,
  off. Its Linux units are `moxidev-timed.timer` and `.service`, and with `--stamp`
  `moxidev-timed-stamp.timer` and `.service`, outside Moxi's own unit namespace, so
  services can adopt them. Before it writes anything it reads the rows `moxidev-timed`
  and `moxidev-timed-stamp` (`moxi services show --json`); a row that is another unit
  exits 2. After the reload it adopts each missing timer as a row that is off (`moxi
  services add ... --timer --disable`, with the tick's `--at` or the stamp's `--every
  5m`), so services' gate and alerts see each run. It no longer runs `systemctl --user
  enable --now`: a person turns the run on with `moxi services enable moxidev-timed`. On
  Windows the task keeps its name and is registered disabled unless its row reads on;
  with no row it is added off. With no registry here the units stay unarmed (the task
  disabled), and `schedule` prints the add lines and the line that turns the run on by
  hand. An add that fails exits 2 with the units off. `unschedule` removes a row before
  its unit, after confirming the unit belongs to this source.
- The stamp's path unit on main's reflog is a timer every 5 minutes, so the stamp trails
  main by up to 5 minutes; `--stamp` no longer needs main's reflog.
- `schedule` replaces the units an earlier one wrote under the old names
  (`moxi-dev-timed.timer`, `.service`, `moxi-dev-timed-stamp.path`, `.service`) once the
  new ones and their rows are in place: it stops and disables them and deletes those that
  carry a moxi-dev mark, whichever run directory it names. `unschedule` removes the old
  names under its own mark too. A drop-in on the old service
  (`moxi-dev-timed.service.d/`) is left: move it to `moxidev-timed.service.d/`.
- A tick whose tree is not settled exits 0, not 3, so services doesn't read it as a failed
  run; its tick file still records `not_settled`, and the service no longer sets
  `SuccessExitStatus=3`. `TICK_VERSION` is 6: run `schedule` again on each machine.
- The test kit's stacks thread and parent watcher no longer call a test's patched
  `time.sleep`, `time.time` or `moxi.proc.alive`: they use the kit's own, bound when the
  kit is imported. A test that patched `time.sleep` could see its stand-in called in a
  tight loop from the stacks thread.
- The test of a scheduled thread-stack dump now waits for the main thread's frame before
  reading the dump. It could read as soon as the first thread header appeared, while the
  rest of the dump was still being written, and fail on a partial main-thread frame.
- `ci.yml`'s `browser-other` job is named by its package, system and engine alone, so
  a leg's added matrix values stay out of its name. Its ui WebKit leg runs two workers
  and lists its slowest tests; `test_workflows.py` holds both.
- Linux browser jobs restore an Ubuntu archive source when a hosted runner starts with
  none, and share one bounded apt retry that stops immediately for a package the enabled
  archive cannot locate while still retrying an index fetch that failed in passing.
- The test kit knows Pi: the fence points `PI_CODING_AGENT_DIR` at `.pi/agent` under the
  test's home, taken from the core's new Pi row, and the run-level clear removes every
  `PI_` name, as it removes the other harnesses' prefixes.
- The workflows' jobs that turn on line-ending conversion before their checkout first point
  `GIT_CONFIG_GLOBAL` at a file in the job's temp folder, so the setting stays in the job
  and never reaches a self-hosted runner user's own git config. A workflows test row
  refuses a step that writes git's global config in a job without that step before it.
- On macOS the test fence gives every directory by its real path (`/private/tmp/mx-...`,
  not `/tmp/mx-...`), as it gives Windows' long spelling there. The products resolve the
  paths they are given, so a test that built its expectation from the fence's spelling
  failed against a right answer.
- The test fence sets `PYTHON_KEYRING_BACKEND` to keyring's null backend on every system,
  and clears a backend keyring already chose in the test's process, so no test and no
  child it starts reaches the user's keychain. On macOS a write to the login Keychain
  from a test's child waited for a password prompt no one saw, and the test hung.
- `moxi-dev check` gains a static step, `reads`, run in every check after the shown-time
  step and owed as a part by the pre-check. It fails a package whose code or tests name
  another workspace member outside the package's declared set: a dynamic import, a
  module-level `pytest_plugins`, a `moxi.modules` load, a child's `import` line, another
  member's folder pulled by a path, or a `touches` glob. Each read is printed with its
  file, line and mark and the fix, the declaration in the package's
  `[dependency-groups] dev`. A name the step can't read is printed `unread` and fails
  nothing. The summary line gains `reads pass|fail|not run` after `times`.
- A scoped `moxi-dev check` whose changed paths hold a web input (a package's `web/`
  files, `tools/web/`, the root's npm lock) or a built file (under a package's
  `src/moxi_<name>/web/`) fails when it can't compare the built web files with their
  sources (no `node` or `npm` on PATH, or no `node_modules` at the root): its summary
  reads `web fail` and its line names why, the fix and that the change touched web
  inputs or built files. A scoped check with neither changed, `--full` and `--package`
  still print the line and read `web skipped`.
- `moxi-dev check` counts `.github/workflows/check.yml`, the check of a branch's tip
  pushed to a `ci/` branch, among the workflows its own tests read: a change to it picks
  `moxi-dev`, as one to `ci.yml` or `queue.yml` does.
- A check or `moxi-dev cap` run killed for memory names the cap that ended it from
  evidence read for that run alone: the kernel's `oom-kill:` record whose killed task was
  in its scope (its own MemoryMax, a group's cap such as `moxi-tests.slice`'s
  `memory_cap.tests_max_mib`, or the machine running out), else the user manager's
  systemd-oomd line for its unit, else the scope's own `memory.events.local` count. The
  kernel's record is read with `journalctl -k`, which needs read access to the system
  journal (the groups adm, systemd-journal or wheel). Where none can be read, the run says
  which caps could have ended it and why each read failed, where it used to guess "its
  cap" or "the machine ran short" from its peak. The exit code stays 1.
- `moxi-dev check` and `moxi-dev cap`, started through the core's `moxi.proc`, declare
  the line their outer follows on their core cap, so the core's memory gate counts their
  scope up to its MemoryHigh, not its MemoryMax. A `timed` run and the test kit's runs
  follow no line and declare none.
- On Windows `moxi-dev timed unschedule`, and `schedule` over a leftover, remove the run
  directory even while the verb itself has a file of it loaded: `schedule`'s sync and the
  timed verb's own sync use uv's copy link mode there, so the files they install are
  copies, and a path Windows still refuses to delete (a tree synced before with links, or
  a package a tick's own `uv run` linked after a lock change) is renamed into `trash`
  beside the run directories and counts as removed. Every `schedule`, `unschedule` and run a tick starts first empties that trash,
  leaving what is still refused without failing for it.
- `moxi-dev timed schedule` and `unschedule` on Windows are no longer refused by the
  core's test fence outside a test: no moxi-dev module but the test kit imports pytest
  now, and a refusal of the core's task call exits 2 with its text. The run tree is
  synced, and the tick's run and take step run, on the Python 3.12 `schedule` found and
  recorded, so a run tree whose `.venv` was on another Python is rebuilt on 3.12 at the
  next `schedule`; the measured suites still run in their own 3.12 environment. A run
  directory is a finished `schedule`'s only once its `schedule.json` is written, so one a
  failed `schedule` left, a worktree git no longer lists included, is removed by the next
  `schedule` or `unschedule`, with no `git worktree remove --force`; a removal that
  leaves something names it and exits 2. The tick file's summary keeps no trailing CR on
  Windows. `TICK_VERSION` is 5: run `schedule` again on each machine.
- The contract check's step 5 reads an environment key named by a constant imported at a
  module's top from another module of the package, as it reads a module-level constant:
  the key is judged declared or undeclared where it used to be refused as neither a
  literal nor a constant.
- The pytest plugin's capped re-run and `moxi-dev timed` end a runaway at the line, as
  moxi-dev's own scope outer does: when the run's unreclaimable memory sits at or above
  95 % of its MemoryHigh for 5 one-second samples while the `high` count rises, the
  scope is killed, `moxi-dev test: ended for memory` (or `moxi-dev timed:`) says why
  first, and the run exits 1. Before, such a run was only throttled at its MemoryHigh and
  could stall there, a little short of its MemoryMax, until it was stopped by hand. Runs
  with no MemoryHigh, or no systemd unit (a watch, a Windows Job Object), have no line,
  as before.

- A child environment keeps a temp folder it was given even when the test run itself is
  inside a marked remote-work folder; on Windows its case spelling is kept without a
  second copy of the same environment variable.
- On Windows every pytest process of a run refuses `platform`'s WMI query, and
  `moxi-dev timed` reads the host, system and processor through `moxi.paths.uname`.
  xdist's workers
  read `platform.platform()` as they start and the junit report reads `platform.node()`;
  CPython 3.12's query, given up after a fraction of a second where WMI is slow, leaves a
  thread that later closes a handle it reads from a gone stack frame, so a worker died
  with an access violation or "Bad file descriptor" seconds later.
- On Windows, `moxi-dev check --only ruff` names a file with `/`, as its other steps
  do, and a `PATH` given to `--only` selects files whichever separator it is written
  with; before, Ruff's `\` paths matched no selection, so a selected run found nothing.
- The module contract's write-site check reads `getattr(os, "O_NAME", <constant>)` in an
  `os.open` flags value as the flag `O_NAME`, so a read that adds a flag only some
  systems have (`O_NOFOLLOW`, `O_BINARY`) is a read, not an unlisted write.
- `moxi-dev check --package NAME` checks exactly the named packages, with no dependent
  added, and `--leave-out NAME` every package the check would otherwise take but the
  named ones; each is given once per package, by its folder or distribution name. The
  lock and the whole-tree static steps still run, and the summary's `packages:` names
  what was checked. A name that names no workspace package stops the check with exit 2
  before any step. The two refuse each other, `--static`, `--only` and `--pick`, and
  `--package` with `--with-dependents` instead keeps the named package from that wider
  pick and runs only its package steps, as the merge queue does.
- `moxi-dev check --package NAME --test-file FILE` runs only the named test files of
  that one package's suite, and `--leave-out-test-file FILE` every file but those, each
  given once per file by its name in the package's `tests` folder; two runs, one with
  each list, run the whole suite between them. A name that names no test file there
  stops the check with exit 2, the two refuse each other, and each needs exactly one
  `--package`. A run of part of a suite keeps no durations record.
- `console_script` on Windows writes `name.exe`, a copy of the launcher uv writes for a
  console script, in place of a `.cmd` file. Its source gets the arguments exactly as
  the program that started it passed them (cmd.exe cut one at a newline and read `&`,
  `|`, `^`, `%`, `<` and `>`), a start by bare name finds it, and `os.getpid()` in it
  is the pid of the process that was started, not the Python child the launcher runs.
  `__file__` in it is the stand-in's own path, as on POSIX, so it finds files kept
  beside it.
- On Windows the test fence keeps `PROGRAMDATA`, the machine's shared settings folder,
  as it keeps `SYSTEMROOT`: Windows' own OpenSSH (`ssh-keygen`, and git's SSH signing
  through it) exited 255 without it.
- `toml_string(value)` gives a path, or any text, as a TOML basic string that reads back
  as it is. A test writes a path into a TOML file through it, so a Windows path's
  backslashes don't read as escapes.
- The test fence holds every process the tests start, from a fixture of any scope, to
  the run's own folders. When the test loop starts, the kit puts a run's environment in
  place (its homes in the run's temp root, its runtime and temp directory in one
  run-level short directory that holds every short directory of the run), so a
  module- or session-scoped fixture and its children no longer see the real homes. Every
  child gets uv's folders under the run's roots, one uv cache per run that its xdist
  workers share (tests that install third-party packages download into it), the
  suite's own Python with downloads off, and byte code off. A seam over
  `subprocess.Popen` adds what a child's own environment lacks, refuses one that points
  a home, temp directory or uv folder outside the run, and gives an isolated Python child
  a byte-code folder in the run. `uv_env` is now the fenced environment with these keys,
  not uv's real cache, and `started_env()` gives the environment pytest started with.
  The run's environment keeps the `MOXI_` names the run-level clear keeps that are no
  home (the kit's own, the start mark, the run's tag, the core's descriptors and the
  run's inputs); a home the clear keeps is the fence's to point. A pytest run in-process
  inside a run's loop (pytester's) no longer clears the harness homes the outer fence
  points, so the outer run's environment is as it was when the inner run ends.
- `moxi-dev check --pick` takes `--ignore PATH`, which may be given more than once: each
  changed path equal to a PATH is left out before the packages are picked, and the JSON
  line gains `"ignored"`, the changed paths it left out. `--ignore` without `--pick` is a
  usage error. Without it the pick and its line are unchanged.
- `moxi-dev check` exits 75 (EX_TEMPFAIL) when the only failures are packages whose test
  run it ended at their bound, the `ended at its bound` packages of its summary line, so
  a caller can tell the machine's failure from the change's. A check where anything else
  failed too still exits 1, and the modes that run no check keep their codes.
- `moxi-dev check` gains a final static shown-time step. It scans shipped Python and
  TypeScript sources for local-zone reads, platform date formatting, display
  directives, stamp cuts and time-like values put into text. A deliberate exception
  carries `MX7`; packages record existing conversion work as exact multiset rows in
  `times-pending.txt`, whose stale rows and growth a scoped check refuse.
- `moxi-dev check` skips a picked package that stands on a passing line check its caller
  hands it in `MOXI_ROUNDS_PASSED`: at that check's own tip the package is skipped
  whole; at an earlier commit of the branch, when nothing under the package, the members
  its `pyproject.toml` files reach (with the registrants of the plugin groups it owns)
  or any root file changed since, or across clean merges of the target whose reach misses
  them all, only its test files that list the installed modules run. A package whose src
  lists them never stands on an earlier commit. Each skip prints a line, and the summary
  gains a `skipped` field after the packages. With no variable nothing changes.
  `precheck show` and `run` read the same list (or `--passed LIST`) and owe the same:
  nothing for a package standing at the tip, a `tests:<package>:listing:k/n` part for
  one standing at an earlier commit.
- `moxi-dev timed schedule --take NAME=DIR` checks `NAME` against the machines record
  when machines is installed (the new `machines` extra) and its record holds a machine:
  a name the record lacks, or a record that can't be read, exits 2 before anything is
  written, with the `moxi machines add NAME --reach none` fix. With machines absent or
  the record empty nothing is checked, as before.
- The contract check counts `memgate` among the core modules another module may import.
- With `memory_cap.tests` on, the pytest plugin re-runs every top-level test run started
  as pytest (`python -m pytest` or a pytest console script) under the core's memory cap at
  its worker-count figures, with the same interpreter, and `moxi-dev timed` runs under
  the one-worker cap; a `pytest.main` called in-process by another program runs in place
  and says so in its header. `check --static` and `--only` use
  `memory_cap.static_max_mib`. `memory_cap.dev_scopes` moves `check` and `cap` to the
  same cross-platform core cap where their skip rules find a host, bound to their outer
  process and grouped by actual check admission; `cap --workers N` chooses its figures.
  All switches and figures still ship off. With `memory_cap.required`, the old `none`,
  CI and host escapes cannot start work uncapped. A core config that can't be read counts
  as every cap off, and says so.
- Added stateless `moxi-dev precheck show`, `run` and `settings` commands. They expose
  the check's static, stamp, lint and touched-package test work as short memory-capped
  parts, with power-of-two test shards, bounded runs and detached completion for work
  that cannot split, a single test that outlasts its bound included. The commands write
  only worktree-local logs and run state; callers hand parts back on standard input, and
  no pass record or cache is kept by moxi-dev.
- The pytest kit accepts `MOXI_TEST_SHARD=k/n`, partitions collected node ids by a
  stable SHA-256 residue, and records the shard and the count of tests it runs with
  durations, as soon as collection ends, so a run ended early still has it.
  `moxi-dev check` clears it and every other selection variable inherited from its
  caller, so its package suites remain whole.

- The release step reads a CHANGELOG's one `## Unreleased` section: it sits above
  every version heading, the first version heading after it is dated, and the version
  is the newest dated one or an undated one above it. Each other shape fails with its
  fix. A CHANGELOG with no `## Unreleased` is read as before, but its fix no longer
  suggests a new versioned heading. Where the check reads changed paths, a change that
  alters a member's version or raises its floor on another member, in its dependencies
  or an extra, fails, unless it is that member's release (`release.raise_problems`,
  and `release.audit(root, fork=...)`); `check.fork_point` names the commit
  compared. `moxi-dev new` writes a CHANGELOG that opens `## Unreleased`.
- `moxi-dev check --package NAME` (repeatable) keeps only the named packages of the
  pick and runs only their package steps: the sync, their import rules, their tests and
  the durations. The lock, the static steps, the stamps and the web compare read `not
  run`. A name the change doesn't pick exits 2. It is refused with `--static`, `--only`
  and `--pick`.
- `queue.yml`'s scoped job is split into `scoped-tree` (the lock check and
  `moxi-dev check --static`) and a matrix job, `scoped (<package>)`, per picked package.
  The matrix lists the slowest suites first and no scoped job waits for another;
  GitHub may still start them in another order. repo and statusline join the browser
  matrices of `ci.yml` and `queue.yml`. The browser jobs set short apt timeouts, retry an
  apt failure over a 12-minute window, and skip the fallback fonts' apt step when DejaVu
  Sans is there.
- The contract check counts `archives` among the core modules another module may import.
- A test run keeps the Playwright driver and browser's temp in its owned directory only
  while `ui_browser` starts them, without moving the pytest process, another fixture or
  a test. A RAM run uses an owned directory on disk, killed runs leave it for the next
  sweep, and a temp path already inside a marked remote-work folder stays there.
- `MOXI_TEST_SWEEP_KILLED=on` lets the temp sweep remove pytest basetemps whose lock names
  a dead process and whose first two levels have been unchanged for an hour. It keeps
  pytest's newest three, its current target and folders without a lock; unset is off.
- The root `pyproject.toml` adds Ruff's F821 (undefined name) to the rules `moxi-dev
  check`'s Ruff step runs, so a name a merge left without its import fails the static
  steps. The naming step refuses an F821 mark without its ` -- <why>`.
- `moxi-dev check --only lint [PATH...]` runs the packages' import rules
  (import-linter and deptry) alone, through the check's own lint step, after syncing the
  check's environment as the check does: the packages the paths are in, or every package
  with none. It prints each tool's findings and a last line naming the packages, the
  sync and the lint, and exits 1 on a failed sync or lint, 2 on a path in no package.
- `moxi-dev check` runs each package's tests with pytest-xdist's work-stealing
  scheduler (`--dist worksteal`), so a run of slow tests in neighbouring files is spread
  over every worker. A package whose browser tests run takes at most 6 workers.
  moxi-dev requires pytest-xdist 3.2 or later.
- `moxi_dev.keep_sorted` checks lists marked `keep-sorted start` and `keep-sorted end`:
  one entry per line in sorted order, one item to an entry, a trailing comma on all or
  none. It also refuses a numbered heading in the package's README, and names a package
  with a marked list and no `tests/test_keep_sorted.py`. A package runs it from that
  test. `release.prose_lines` yields the lines of Markdown outside code fences; `links`
  reads through it.
- Installing moxi-dev now registers `moxi_dev.testing` as a pytest plugin, so every test
  run is fenced even without a package conftest. Explicit package plugin declarations
  remain for runs with plugin autoload disabled. The private `_moxi_dev_fence` fixture
  arms before other function fixtures and keeps its own environment patcher; the public
  `fence` fixture only returns its value. The fence and run-level clear preserve the
  core's `MOXI_REAL_PLACES` for children.
- The test fence reads which audit events write, and where, through the core's
  `moxi.writes`; its policy is unchanged. The contract check counts `writes` among the
  core modules another module may import.
- On Windows the test kit's idle gate is the `systimes` gauge: `GetSystemTimes`' busy
  rise less the CPU time of the session's own Job Object. `moxi-dev timed` starts each
  pytest session inside its own named Job Object and passes its name in
  `MOXI_TEST_TIMED_JOB`.
- `moxi-dev timed schedule` and `unschedule` work on Windows: one Task Scheduler task
  per account, registered through the core's `moxi.units.register_task` at normal
  priority for 08:00 to 11:00, with the run directory under LocalAppData. The tick
  holds the run lock for the whole tick and the run proves it with a token in
  `MOXI_TEST_TIMED_LOCK_TOKEN`; the tick runs its run inside a Job Object, refuses
  below-normal priority, and writes its lines to `tick.log` when it has no console.
  These use the core's Job Object and task calls first shipped for `moxi>=0.1.11`.

- `moxi-dev timed show` names a machine's newest tick and each result's run in the
  core's time settings (`time.zone`, `time.clock`) through `moxi.times`; the records
  and `--json` keep their UTC stamps.
- The tick's `TICK_VERSION` is 4: run `moxi-dev timed schedule` again on each machine
  to copy the new tick in.
- The test kit derives built-in harness home variables, relative default folders and tool
  marks from the core harness table. `GROK_HOME` now points under each test's fenced home,
  and the run-level clear removes every built-in row's home variable and mark in addition
  to the kit's broader harness prefixes.
- The contract check counts the core's public `harnesses` module among the modules another
  package may import.

- The contract check counts the core's `harnesses` module among the public core modules,
  so modules can read the core's published harness facts, including `own_dir_env`.
- `moxi-dev check` refuses a package whose classifiers omit Linux, macOS or Windows
  unless its own metadata records a one-line reason and a pointer to the work that ends
  the exception. The check prints every exception, and `moxi-dev new` gives new packages
  all three classifiers.
- The test kit's run-level clear also removes every name starting `GROK_` or `MUSE_`.
  When `GROK_AGENT`, `GROK_SESSION_ID`, `MUSE_SESSION_ID` or `MUSE_THREAD_ID` is
  non-empty, it removes Grok's pagers, color switches, git prompt, sequence editor and
  progress settings and Muse's trace context. It leaves those generic names alone
  without a marker. The clear always removes Claude Code's `AI_AGENT`, `GIT_EDITOR`,
  `COREPACK_ENABLE_AUTO_PIN` and `NoDefaultCurrentDirectoryInExePath`. `TERM`, `GPG_TTY`,
  `GRADLE_OPTS` and `MAVEN_OPTS` remain untouched.
- `moxi-dev check`'s touched pick ignores a page's generated `build-stamp.txt`.
  `--with-dependents`, `--full` and the build-stamp check keep their wider coverage.
- The touched pick limits `tools/web/client.d.ts` to `ui` and `moxi-dev`, while
  `--with-dependents` continues to pick every package for it.
- The contract check counts the core's `times` among the core modules another module
  may import, so a module shows its times through `moxi.times`.
- Git merges `renames.tsv` by keeping both sides' lines (`merge=union` in the root
  `.gitattributes`), so two branches that each append rows merge without a conflict.
  `moxi-dev rename` and the check's renames step read the rows in whatever order the
  merge leaves them, and a row that stands twice is read once, at its first line: a
  `use` row read twice could rename its line twice.
- The test kit gains `pin_machine_time(monkeypatch, zone, clock, fell_back=...)`, which
  has the core read a zone and clock as the machine's own for one test, so a module's
  test pins them without reaching the core's private machine readers.
- The renames step looks for a row's leftovers only where a use could reach what it
  renamed: its own package and the files that import its module, directly, by a dotted
  import or through a package `__init__` that re-exports from it. In reach, a keyword is
  a leftover only on a call by the row's function name, a builtin call the file never
  binds is the builtin, and a row whose scope is gone reports nothing.
- `moxi-dev check`, with or without `--base`, runs only the packages the change
  touches. A path under `packages/<p>/` touches `p` (one under `packages/moxi-dev/`
  touches `moxi-dev` alone), and a root path the packages whose tests read it: the root
  `pyproject.toml` `moxi` and `moxi-dev`; `LICENSE`, `.gitignore`, `.gitattributes`,
  `.public-paths`, `.refs-allow` and `.residue-allow` `moxi-dev`; `uv.lock` and
  `SECURITY.md` nothing; `README.md`, the workflows, `docs/` and `CONTRIBUTING.md` as
  before. A root path no table lists picks every package. No dependent is added.
- `--with-dependents` picks as the check did before: the touched packages, every package
  that depends on one, and every package when the lock, the check itself or another root
  file changes. It goes with `--base`, `--finding` and `--pick`; with `--full`, `--static`
  or `--only` it is a usage error. The merge queue's pick and scoped check and `ci.yml`'s
  check of a pushed branch pass it, so CI picks what it picked before. `--pick` prints
  what the check with the same flags runs, and `--finding`'s line for a pick with no test
  carrying the finding names `--with-dependents`.
- Outside `--full`, a failed static step stops the check before the stamps, sync, lint
  and tests, and a failed import rule (import-linter, deptry) stops it before any test
  runs; each stop prints one line, and the steps it skips read `not run` in the summary.
  Every static step still runs, so one check shows each static failure. `--full` runs
  every step as before.
- The test kit clears, when a run starts and before collection, any fixture or xdist
  worker, what an agent's session stamps into the run's environment: every name
  starting `CLAUDE`, `CODEX_` or `OPENCODE`, `AI_AGENT`, `GIT_EDITOR`,
  `COREPACK_ENABLE_AUTO_PIN`, `NoDefaultCurrentDirectoryInExePath`, and every `MOXI_` name
  but the kit's `MOXI_TEST_` names, `MOXI_STARTED_BY`, the locators, what the core sets
  for a child it starts (`MOXI_RUN_TAG`, `MOXI_LIFELINE_FD`, `MOXI_CORE_LOCK_FD`) and the
  run's inputs. The kit now needs `moxi>=0.1.12`.
  A pytest plugin declares the inputs it reads in a module-level `RUN_INPUT_ENV` tuple,
  which the kit keeps, and the contract check (check 5) refuses a `MOXI_` read in a
  module's plugin file that its `RUN_INPUT_ENV` doesn't name.
- The test kit names its run in `MOXI_TEST_RUN_PID` (`RUN_PID_ENV`): the run's
  controlling process sets it to its own pid when the run starts, xdist workers keep it,
  and the fence passes it to each test. The core's agent test names no harness inside
  the run it names, so a run started in an agent's session answers as one in CI. A child
  whose environment a test builds from nothing lacks it and answers as outside a test.
- `moxi-dev check` (any form but `--only`) runs its steps in a memory-capped
  `systemd-run --user --scope` of its own: MemoryHigh 4928 MiB plus 384 MiB per worker,
  MemoryMax 1536 MiB above it, no swap (`MOXI_TEST_MEMORY_HIGH_MIB` and
  `MOXI_TEST_MEMORY_MAX_MIB` replace them; `none` runs uncapped). A check that holds its
  unreclaimable memory at 95 % of MemoryHigh for 5 s at MemoryHigh is ended with exit 1
  and a line saying why; a kernel kill at MemoryMax is named the same way. The summary
  line gains a `memory` field before `total`. No scope is made off Linux, in CI, or
  without a systemd user manager with the memory controller; where one is expected and
  can't be made, the check exits 2. A caller's SIGINT, SIGTERM or SIGHUP prints the
  scope's memory state, stops the scope and ends the check by the same signal.
  Once the scope's unit is gone, however the check in it ended, the outer sweeps what
  test runs left (`moxi_dev.temp.sweep`).
- `moxi-dev cap [--] CMD [ARG...]` runs one command in the same kind of scope. The
  command's tests keep their temp on disk, as a check's do, and the cap says so on one
  line when it changed a memory choice; after the command, and once its unit is gone
  where it made one, the cap sweeps what test runs left, on every system.
- `python -m moxi_dev` runs the `moxi-dev` command.
- The test kit gains `time_settings(zone, clock)`, `far_zone()`, `far_clock()` and
  `assert_no_raw_times(text, clock)`, for a test that checks a shown time under settings
  opposite the machine's. moxi-dev requires `moxi>=0.1.12`.
- The contract check counts the core's `times` among the core modules another module
  may import, so a module shows its times through `moxi.times`.
- The contract check counts the core's `catalogue` among the core modules another module
  may import, so a module can read the catalogue's names (`catalogue.load()`).
- `moxi-dev check` bounds each package's test run at 900 s of wall clock, or the
  seconds `MOXI_TEST_SUITE_BOUND_S` gives. A run past it is ended with every process
  under it (the process group on Linux and macOS, a job on Windows), and the check
  prints a line naming the package and the bound, fails that package and still runs the
  rest; the summary line marks it `ended at its bound`. Ten seconds before the bound,
  each process of the run still going writes its threads' stacks under
  `.moxi-dev/run/<package>.stacks/`, which the line names.
- The test kit writes each process's stacks at a set time when `MOXI_TEST_STACKS` and
  `MOXI_TEST_STACKS_AT` name a directory and a time (`arm_stacks`), a process that
  saw a failed or errored test too. A thread of the kit's own writes them holding the
  GIL: faulthandler's own timer read the frames without it and, on CPython 3.12, could
  crash the run's processes with SIGSEGV at the stacks time.
- The run ends with the check: a check stopped by SIGTERM or SIGHUP (Ctrl-Break on
  Windows) ends the run's tree as Ctrl-C does, and exits 128 plus the signal's number
  (a signal the check was started ignoring, as `nohup` leaves SIGHUP, stays ignored);
  for a check killed outright, the test kit ends the run and every process under it
  once the process `MOXI_TEST_PARENT_PID` names is gone (`watch_parent`).
- moxi-dev requires moxi 0.1.7 or later, and psutil 5.9 or later, which the test kit's
  parent watch uses.
- `MOXI_TEST_TEMP` (`disk` or `ram`, unset meaning `disk`) decides where a test run keeps
  its temp: on Linux `/var/tmp` or `/dev/shm`, elsewhere the system's own, where `ram`
  runs as `disk` and says so. The kit's short directories leave `/tmp` for the same root,
  inside one recorded directory per pytest process, where a test's own has a
  one-character name to keep its socket paths short. A run in memory removes a passed
  test's files when it ends and the whole run's at the run's end, and goes to disk when
  RAM is short. Each top-level run sweeps what killed runs of the kit left, by the owner
  records they hold locked, and touches nothing else. A run nested in a test (the fence's
  new `MOXI_TEST_FENCED` mark, or a fence active in its process) chooses and sweeps
  nothing. `moxi-dev check` and `moxi-dev timed` keep their tests' temp on disk whatever
  is set, and the check's summary gains a `temp` field. `moxi-dev check --static`
  starts no test, so it reads no `MOXI_TEST_TEMP`, sweeps nothing and says `temp not run`.
- `moxi-dev check --pick [--base REV]` prints the packages the change picks as one JSON
  line, `{"packages": [...]}`, and runs no step, so a workflow can run only the picked
  packages' jobs.
- On Windows the test fence places each module's `MOXI_<MODULE>_HOME` at
  `moxi\<module>` under the test's own `LOCALAPPDATA`, inside the test's profile, so a
  file a module keeps only inside the user's profile (comms' token store) is inside the
  test's. It spells every directory it gives in its long form, its real path, so a
  runner whose `TEMP` has an 8.3 short name no longer hands tests a short spelling to
  compare with resolved paths. Elsewhere the module homes stay in the test's short
  directory.
- `Fence.profile_dir(name)` makes a new directory inside the test's own profile (its
  home, `USERPROFILE` on Windows) for a file that must live there.
- The naming check reads a file's path with `/` separators on every platform, so a
  Windows contributor's `# noqa: MX...` marks count there too.
- `moxi-dev check` has a pronoun step, after the release step among the static steps,
  so `--static` runs it too: it refuses he, his, him and himself, as whole words in any case, in each
  package's Python string literals and docstrings, its web sources' strings and comments,
  and its README, docs and bundled skills, and prints each as `path:line: word` with the
  fix. A genuine use stands with `noqa: MX5 -- <why>` on its line. The summary line says
  `pronouns pass`, `fail` or `not run`, and `--only pronouns` runs it alone.
- `moxi-dev check` has a machine-text step, the last of the static steps, so `--static`
  runs it too: it refuses a path into one user's home folder in shipped text, a name
  from the running contributor's own private-names list (secrets') in any file, and a
  package-manager command in any file, and prints each as `path:line: machine text: ...`
  with the fix, never printing a private name. A genuine use of a home folder or a
  command stands with `noqa: MX6 -- <why>` on its line. The summary line says
  `machine pass`, `fail` or `not run`, `--only machine` runs it alone, and a
  private-names list secrets can't read exits 2. moxi-dev now requires moxi-secrets.
- `moxi-dev check` picks fewer packages. Closing over dependents leaves out edges to
  `moxi-dev`, which every package lists in its dev group, so a change to a package
  `moxi-dev` requires no longer picks them all; other dev-group edges still count (a ui
  change picks connector). A change in `moxi-dev` still picks every package, except one
  to its rename table alone, which picks `moxi-dev`. A root path a package's tests read
  picks that package: `README.md` picks memory, `.github/workflows/publishing.yml`
  and `release.yml` pick publishing, and `.github/workflows/ci.yml` and `queue.yml`
  pick `moxi-dev` alone, whose tests read them. The rest of `.github/`, `docs/` and
  `CONTRIBUTING.md` pick no package; the lock, the root `pyproject.toml` and the other
  root files still pick every one.
- `moxi-dev check --static` runs only the whole-tree static steps (tags, comment
  references, naming, Ruff, renames, release), with the same lines, summary line and
  exit codes as a full check gives them, and no lock check, package picking, sync, lint
  or tests. It takes about 80 to 140 s on this repository. It refuses `--only`, `--full`,
  `--base` and `--finding`.
- The test fence keeps `MOXI_TEST_REAL_SUPERVISOR` as pytest started with it, and leaves
  it unset when it was. Before, a fenced test lost it at call time, so every proof row on
  a real supervisor failed with `SupervisorRefused` (or skipped, where the row read it in
  its body) even with the variable set.
- `moxi-dev timed` runs the timed tests on their own: a run lock first, its own
  environment (`.moxi-dev/timed-env-3.12`), one session per package with no workers and
  the idle gate, and a summary line with exit 0, 1, 3 (some test not measured) or 2. It
  keeps each run per machine and commit under `<git common dir>/moxi-dev/timed/` (or
  `--record-dir`), with the slack factor of each result, and `--scheduled` leaves a commit
  whose tests are all settled. `MOXI_TEST_TIMED_LOCK_FD` hands it a lock its parent holds.
- `moxi-dev timed show` reads that record along a first-parent walk, each machine at its
  own set factor, with its own exit codes; `moxi-dev timed take` merges another
  machine's record into this clone's, per commit, never removing anything.
- `moxi-dev timed schedule` (Linux) writes a machine's timer as systemd user units: a
  tick at 08:00, 09:00, 10:00 and 11:00 local time that measures the commit in a run tree
  of its own (a worktree of a clone, or a verified copy of a tree with no git) at the
  machine's set factor (`--slack`), with `--record-dir`, `--idle-line`, `--stamp` and
  `--take`. It checks the source, the tools, linger and the units before the timer
  starts. `moxi-dev timed unschedule` removes the units and the run directory and keeps
  the record. Both take the run lock first when the run tree exists, and never touch a
  drop-in.
- The tick, `tick.py`, uses the standard library alone: it locks, writes the stamp
  (`--stamp`), brings the run tree to one commit, runs `moxi-dev timed --scheduled`,
  takes each host's results, and writes a tick file under `<machine>/ticks/` in the
  record. A host with no git measures the commit its synced tree's stamp names, once every
  path matches, and reads as `tree not settled` (exit 3) until then. A new
  `TICK_VERSION` needs `schedule` run again on each machine.
- `moxi-dev check` has a renames step, after the Ruff check: it fails when the tree is
  not settled under `renames.tsv` (a row still to apply, a leftover or a row the script
  refuses), read in its own process with no `--main`, and prints the first of them with
  their state. The summary line says `renames pass`, `fail`, or `none` for a tree with no
  table. `--only renames` runs it alone. It costs about 45 s on this repository.
- `moxi-dev check` runs no `timed` test, in any form: the serial pass after the parallel
  one is gone, and the summary line says `timed held <n>` (or `timed none`) for the
  tests the suites held back. A `--finding` whose tests are all timed no longer fails
  for want of a test: it prints that they are timed and that `moxi-dev timed` runs them.
  The durations record holds the parallel pass only, so the first delta against a
  record that still holds timed tests reads lower once.
- `moxi-dev rename` reads a row whose file is not in the tree as dead: it applies nothing,
  its old name is no leftover anywhere (a `name` or `kwonly` row there used to list every
  string, attribute, keyword and cite of that spelling across the repository), and it is
  listed on a `dead:` line with its table row, file, kind and names and why the script
  reads no file there. The summary counts dead rows apart from `not here` ones, and the
  comparison with `--main` takes both.
- `MOXI_TEST_TIMED_SLACK=<factor>`, read once when pytest starts, is how much slower than
  the machine that set the budgets this one may be; `timed_slack()` returns it (1.0 when
  unset), inside a fenced test too. Every upper bound on a wall-clock measurement in a
  `timed` test is multiplied by it; lower bounds, ratios and counts are not. A value that
  is not a finite number of at least 1 stops the run.
- The tag check reads its shapes from moxi-publishing's `ruling-tag` and `round-pointer`
  rules, adding only the D-number and finding-id shapes, so it refuses what publishing's
  scan refuses. It now refuses more: among others, `round` and any home and slug joined by
  a slash, plain words included, and a memory key.
- The release step wants a README link to a file in the repository to name the
  package's own release tag at its current version (`.../blob/moxi-comms-v0.3.0/...`),
  not `main`; a relative link's fix gives that form. moxi-dev now requires
  moxi-publishing, whose tag scheme and CHANGELOG heading reader it uses.
- The release step refuses a workspace member on neither or both of the root's
  `[tool.moxi-publishing]` `not-ready` and `ready` lists, when the root keeps a `ready`
  list, so a member added later never starts ready.
- `moxi-dev timed show --package NAME` reads one package's timed tests, by its directory
  or distribution name in the tree it runs in, as a release reads its own: every machine's
  set, failures, exit and strict line count that package's results alone, and a package
  with none collected reads `<name> has no timed test collected by a complete run on the
  walk to <commit>; nothing to read`.

## 0.1.1 (2026-11-08)

- `moxi-dev check` now runs Ruff's N, A and FBT rules over the repository, reports Ruff
  in its summary, and accepts `--only ruff`. moxi-dev depends on Ruff 0.17, and the root
  configuration excludes vendored code, ignores N818 and permits MX exception marks.
- MX2 checks environment-variable constants for the `_ENV` suffix, one constant per
  variable, the owning package and direct literals in source code.
- MX3 checks the house words for environment mappings, caught exceptions, directories,
  database connections, open files, print callbacks and actor parameters.
- Exception marks for N, A and FBT now need ` -- <why>`, as MX marks already did.

- `moxi-dev rename` can apply a real table: it is fast; reads tests, conftest and
  scripts; resolves submodule imports, lazy `__getattr__` re-export tables and imports
  inside functions; renames dataclass field keywords; makes `kwonly` rows work with an
  existing star; rewrites `__all__` only in its list and backticked cites only where
  they mean the renamed definition; refuses to write a file that would not parse. A
  `use` row's old text may be longer than the name and changes every match on its line;
  a `keep` row also guards a cite on its line; a keyword on a later line of a call is
  covered by a row on that line; a keep row on a line a use row changed stays applied.
  A relative import in a package's `__init__` resolves from the package; a parameter row
  leaves `self.<name>` alone and reads its state from the signature; a parameter's cite
  left unrewritten is listed only in its own file.
- `moxi-dev rename` refuses, before writing, a row whose edit would change what a token
  means (its new name already in the scope, a nested scope with its own old name, a
  module-level name that is also a function local), naming the table line and the code
  line. A row may rename a function's local out of a parameter's way.
- `moxi-dev check`'s naming check names the house suffix in each unit hit, reads a mark
  on a decorated function's def line, and reports an API module that does not import;
  the refs check refuses a repeated `.refs-allow` line.
- `renames.tsv` holds this release's renames.

The first public release.

- `moxi-dev check` now runs whole-tree comment-reference and public-name steps, reports
  `refs` and `names` in its summary, and can run either step alone with `--only`.
- Contract check 7 holds daemon and timer console scripts to their announcement keys.
- `moxi-dev rename` applies the tab-separated identifier rename table, preserves
  resolved imports and calls, and reports unresolved or moved old uses.
- The README explains the tag check in plain words: what it refuses, what
  `.residue-allow` is, and what a finding, its `finding` mark and `--finding` are.
- `moxi-dev new` writes a core requirement of `moxi>=0.1.6,<0.2`, the oldest core a
  module has been run against from wheels.
- The contract check's names rule and `moxi-dev new` refuse `test` and say why each kept
  name is refused, reading `moxi.names.reserved_why`.
- The contract check gains check 9: a module reached by `moxi.modules.load` or
  `available` with a literal or constant name must come with the package, a required
  dependency, an extra, or a module an extra requires.
- The contract check counts the core's `render` and `harnessfile` among the core modules
  another module may import.
- The test fence answers the unit plan's listener connect with "nothing listens" in
  every test, so what listens on the machine's ports never decides a test. A test marked
  `honest_ports` (a new marker), or `live`, makes the real connect.
- moxi-dev needs moxi 0.1.6 or later, and its dependency now says so.
- `moxi-dev check` runs a release step over every package: the catalogue lists exactly
  the module packages, every requirement between packages admits the other's version,
  and each package has `readme`, a licence, `requires-python`, keywords, classifiers,
  `[project.urls]`, a CHANGELOG whose first entry is its version and which its sdist
  includes, and a README with no relative link. moxi-dev now depends on `packaging`,
  which reads the requirements.
- `moxi-dev new` writes `readme`, keywords, Linux-only classifiers and a `CHANGELOG.md`,
  so a new package passes the release step once the catalogue lists it.

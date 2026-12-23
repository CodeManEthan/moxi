effort: high

# Report: a time limit on each apt retry try

Start commit: 114ec17c953c16f4d7a7e6d99c3d2110d7472c38 (checked out as given). It had no
limit on a try: `retry` waited for each try to end, and no step that calls the script
had a `timeout-minutes`.

Build commit: `ci: end an apt retry try at 5 minutes with everything it started`.

## What was built, file by file

### tools/ci/apt-archive-source.sh

- `run_try`: runs one try in the background. Its output and errors still go through
  `tee` into the log, the command keeps the script's standard input (`0<&0`), and the
  command's exit code comes back through a status file. The foreground counts the
  limit in ticks of 0.2 s (`MOXI_CI_APT_TRY_S`, default 300), so a try is never cut
  early. A try that reaches the limit is ended (`end_tree`) and its status is 124.
  While a try runs, SIGINT and SIGTERM end the try's tree before the script exits
  (130 or 143). This is needed because a background job of a non-interactive shell
  ignores SIGINT.
- `end_tree`: finds every process under the try from `ps -A -o pid= -o ppid= -o pgid=`:
  children at any depth, plus every process in a process group whose leader is in the
  tree. That catches a child that started its own session or group, and anything left
  in that group after its leader exits. Each new process is sent SIGSTOP as it is
  found, and the search repeats until nothing new shows up (at most 50 rounds). Then
  all of them get SIGKILL (and SIGCONT), and the function waits until none is running.
  A zombie counts as ended, and the wait gives up after 10 s.
- `signal_pids`: sends a signal with plain `kill` to the job user's own processes (or
  to all of them when the script runs as root). Processes of another user, such as
  sudo's root `sh`, `apt-get`, `dpkg` and apt's `_apt` methods, get it through
  `sudo -n kill`.
- `finish_dpkg`: when the ended tree held a process named `apt-get`, `apt` or `dpkg`,
  it runs `dpkg --configure -a` under the same limit before the next try. It runs
  through `sudo -n` unless the script is root. It is skipped when `dpkg` isn't on PATH.
  If it fails or is cut, a line says so and the next try still runs.
- `retry`: a try that was ended counts as a failed try. It skips the checks for exit
  code 100 and "Unable to locate", and the next try starts by the existing pauses and
  window. New lines:
  - `try N reached its 300s limit: ended it and its K processes`
  - `try N hit the 300s limit; try N+1 in Ps, M of 12 minutes left`
  - `try N hit the 300s limit; the 12-minute window is spent` (exit 124)

  A try that ends within the limit follows the existing code path unchanged.
- `retry-packages` (rule 3) goes through the same `run_try`, and so does the
  `apt-get update` that `ensure-source` runs after it restores a source.
- Portability: the helpers use no bash-4 features (no arrays, no `wait -n`, no
  `EPOCHREALTIME`). `ps -p` gets a comma-separated list, and only `ps` keywords that
  Linux procps and macOS both have are used.

### .github/workflows/ci.yml and .github/workflows/queue.yml (identical changes; the browser jobs stay line for line)

- `browser` job, step "install the browser and the system libraries it needs":
  `timeout-minutes: 18`. The comment above it gives the sums: two cut tries and the
  pause between them take 5 + 0.5 + 5 = 10.5 of the 12 minutes. A try that starts at
  the window's end ends by 12 + 5 = 17, inside the step's 18 (the job's limit is 30).
- `browser` job, step "the fallback fonts" (`retry-packages`): `timeout-minutes: 18`,
  and its comment names the limits.
- `browser-other` job, its plain `playwright install --with-deps` step (Windows and
  macOS): `timeout-minutes: 10`, with a one-line comment. It had no limit before.

### packages/moxi-dev/tests/test_workflows.py

New tests, all under `RUNS_APT_SCRIPT` (skipped on Windows, like the file's other
script tests) unless marked Linux-only:

| test | proves |
|---|---|
| `test_each_try_s_limit_and_the_steps_limits_are_pinned` | (e) the script's `MOXI_CI_APT_TRY_S:-300` and `MOXI_CI_APT_WINDOW_S:-720`; that 300+30+300 ≤ 720 < 720+300 < 18·60; that in both files the install and fonts steps carry `timeout-minutes: 18`, browser-other's install carries 10, and each job's limit is above its steps' limits |
| `test_a_try_that_never_ends_is_ended_at_its_limit_and_the_next_try_decides` | (a) a first try that sleeps is cut at 1 s, the second try's success is the result (exit 0, its output last), and the run takes under 5 s |
| `test_an_ended_try_leaves_no_process_it_started_running` | (b) the hung try starts a child in its own session (`os.setsid`), one in its own process group (`os.setpgid`), and one that ignores TERM, INT and HUP. The second try sees all three gone before it starts, and the test sees them gone after the run |
| `test_a_command_that_hangs_every_time_fails_inside_its_window_at_the_limit` | (c) with a 1 s limit and a 3 s window, two or three tries start, each is cut, the exit code is 124, and the last line is `try N hit the 1s limit; the 12-minute window is spent`. The run ends within window + one try |
| `test_a_quick_apt_failure_is_tried_again_as_before_without_the_limit` | (d) a quick exit 100 is retried by the window's rules and ends with exit 100 and the existing "apt fetch failed on try" line. No limit line appears |
| `test_a_quick_other_failure_ends_at_once_with_its_output_and_code` | (d, rule 6) a quick exit 3 runs once, keeps exit 3, its stdout and stderr come out merged on stdout as before, and nothing waits for the limit |
| `test_a_quick_success_runs_once_with_its_input_and_output` | (d, rule 6) a quick success runs once, still reads standard input, and its output is unchanged |
| `test_dpkg_finishes_its_work_after_a_try_that_ended_while_dpkg_ran` (Linux-only) | after a try that hung in a fake `dpkg` (under a fake `sudo`), `dpkg --configure -a` runs before the next try |
| `test_a_package_install_that_hangs_is_ended_at_its_limit_and_tried_again` (Linux-only) | (rule 3) `retry-packages` with a fake `apt-get update` that hangs: the try is cut, configure runs, then update and `install -y fontconfig` run on the next try |

What (b) stands for and what it doesn't: every process in the test belongs to the test
user, so the test covers the tree search, the process-group rule, stop-then-kill, the
wait, and processes that ignore signals. It does not cover the `sudo -n kill` path for
root's processes, and no test runs a real sudo. The fakes put `sudo` and `dpkg` first on
PATH, so no test reaches root or the machine's own dpkg. The two fake-dpkg tests are
Linux-only because the script names processes from Linux's `ps -o comm`. The fakes'
first line names bash's absolute path (not `env`) so their process keeps its name.

One existing test changed:
`test_the_build_check_gives_chromium_to_each_package_whose_check_drives_a_browser`
compares check.yml's apt steps with ci.yml's line for line. It now drops ci.yml's new
`timeout-minutes: 18` line before comparing (see Decisions).

## How rule 2 was checked against sudo (beyond the tests)

This sandbox runs Ubuntu 24.04, the same release as `ubuntu-latest`, with the same sudo
defaults (`env_reset`, `use_pty`). I added a user with `NOPASSWD: ALL`, as on GitHub's
runners, and ran the script as that user:

1. **Real apt-get under sudo, hung on a host that accepts and never answers**
   (`sudo -- sh -c 'apt-get … update'`, so sudo's `use_pty` puts it in a new session).
   With a 4 s limit, try 1 was ended: 7 processes, including root's `sh`, `apt-get` and
   the `_apt` http method. Try 2 ran `apt-get update` with `DPkg::Lock::Timeout=0` and
   got the lists lock at once (exit 0). No apt process was left.
2. **For contrast, the same hang ended by plain `timeout 4`** (it kills only its own
   process group): root's `apt-get` kept running, and the next `apt-get update` failed
   with `E: Could not get lock /var/lib/apt/lists/lock. It is held by process … (apt-get)`,
   exit 100. That is the failure rule 2 describes.
3. **Real dpkg under sudo, with a .deb whose preinst hangs once**
   (`bash -c 'sudo -- sh -c "dpkg -i …"'`). Try 1 was ended (9 processes), the script
   ran `sudo -n dpkg --configure -a`, and try 2 installed the package (exit 0). Nothing
   was left running. Without the configure step, this case also recovered on its own
   (`dpkg -i` redoes the unpack). The step is kept for an interrupted apt transaction,
   and it does nothing when dpkg has no pending work.

This still has to be proven on a real runner, in a merge batch. Nothing on GitHub was
changed or started.

## Suites run (as an unprivileged user, umask 022, UV_PYTHON=3.12, under `tini -s`)

- New and nearby retry tests against the **old** script: the 6 hang tests fail (they
  wait out their 60 s sleep), and the quick-path and source tests pass. This shows the
  tests catch the fault.
- **Five-times runs of (a)–(d)** under `-n 2` (12 selected tests: the new ones plus the
  existing retry rows): 12 passed each time, in 6.6 s, 6.6 s, 6.6 s, 6.4 s and 6.7 s
  (first set). After the last edit, the second set: 6.5 s, 23.4 s, 6.7 s, 6.7 s, 6.3 s.
  An eight-run repeat with `--durations` had one 22.9 s run too, and its slowest test
  was still 3.2 s. So the extra time comes before the tests start (xdist workers
  starting), not from a test. Slowest tests: 3.2 s (hang every time), 2.3 s (strays),
  1.5 s (each fake dpkg/apt), 1.3 s (a).
- `tests/test_workflows.py` whole: 157 passed, 8.9 s.
- **packages/moxi-dev whole suite** (`pytest -q -n 4`, PLAYWRIGHT_BROWSERS_PATH set to a
  folder of symlinks for build 1248): **2797 passed, 17 skipped, 0 failed**, 91 s
  (wall 92 s). The skips are Windows-only rows (14), one that needs node and `npm ci`,
  one that needs a case-insensitive filesystem, and the WMI row.
- `uv run --locked moxi-dev check --static`: exit 0, every step passes. The first run
  refused one needless `noqa: MX6` mark that I added; I removed it.
- `uv run --locked moxi-dev check --only lint`: exit 1. The only finding is the known
  deptry `DEP001 '_wmi'` in packages/moxi-dev/tests/test_kit.py:936, which this change
  didn't touch. Everything else passes.

## Failures and their causes

- No failures in my files. The one lint finding is the known `_wmi` deptry finding.

## Decisions

1. **check.yml left as it is** (minor). Its scoped job runs the same two apt steps, but
   check.yml isn't one of this change's files. The script's per-try limit covers those
   steps anyway; only the 18-minute step limit is missing there. The check.yml-vs-ci.yml
   comparison test now leaves out ci.yml's `timeout-minutes: 18` line. Adding the same
   limit to check.yml later and removing that one `.replace` makes the comparison exact
   again. Nothing is foreclosed.
2. **The last try is not shortened to fit the window** (minor). Each try gets its full
   300 s. A try may start while the window has time left (as before), so the script
   ends by 12 + 5 = 17 minutes, and the step limits are 18 so the script ends first and
   does its own cleanup. Capping a late try at what's left of the window would end
   "inside" the 12 minutes, but it would cut a slow try that succeeds today, so I left
   that out. Test (c) checks window + one try.
3. **The ensure-source step got no step limit** (minor). It reaches `retry` only after
   it restores a source, and the per-try limit covers that. The task named no other step.
4. **browser-other's limit is 10 minutes** (minor). The task asked for a limit but
   didn't give a number. A hung install now costs 10 minutes instead of the job's 45.
5. **An ended try counts as retryable** whatever its output (as rule 1 says), and its
   exit code, when the window runs out, is 124.
6. **No CHANGELOG line.** The earlier CI-only commits to this script and these
   workflows wrote none, and the change touches no package code.

## Deploy steps for the lead

None: no config, settings or store migration. A real runner proves it in a merge batch.

## Before the local checks

- The sandbox's PID 1 does not reap orphans, so I ran the tests under `tini -s`. On a
  normal machine, init reaps them. The tests count a zombie as ended either way.
- The script tests need `bash` and `ps`, and the two fake-dpkg rows need Linux.
- The scan's result is in the final message (this file is committed before the scan
  runs).

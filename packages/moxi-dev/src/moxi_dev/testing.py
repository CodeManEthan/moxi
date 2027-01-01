"""Moxi's test kit: a pytest plugin that fences every test in, and the helpers tests share.

Installing moxi-dev makes pytest load the kit and arm the fence automatically. A package
also names it from its root `conftest.py`, so the fence still loads when plugin autoload
is disabled:

    pytest_plugins = ["moxi_dev.testing"]

The variables the kit reads that moxi-dev's commands set (`MOXI_TEST_TIERS` and the rest
of the selection, the timed and stacks variables) and the clear's rule for the `MOXI_`
names it keeps (`is_kept_moxi_name`) live in `moxi_dev.kit_names`, which imports no
pytest; the kit re-exports each. Only the kit imports pytest, so a moxi-dev command is
never a process the core's units fence takes for a test.

Before configure changes the run environment, a top-level controller whose
`memory_cap.tests` setting is true re-runs its own command under a core run cap at the
figures for its xdist worker count: `sys.orig_argv` with this interpreter
(`sys.executable`) in its first place, so a venv's run stays in the venv. Only a process
started as pytest itself (`python -m pytest` or a pytest console script, read from
`sys.orig_argv`) re-runs; a program that calls `pytest.main` in-process runs it in place,
uncapped, and its header says it was not re-run. A run already under a run cap, an xdist
worker and a nested or fenced run never re-run; a job cap alone is not a run cap. The
child keeps the same directory, environment and terminal, including `MOXI_TEST_TEMP`.
While it runs, the controller watches its scope as moxi-dev's own scope outer does
(`moxi_dev.scope`, The end of a runaway): a runaway held at or above 95 % of its
MemoryHigh is ended at that line, said with `moxi-dev test: ended for memory`, and the
run exits 1. A cap that cannot start returns exit 2 and runs no test. The setting ships false. With
`memory_cap.required`, a top-level run with the test cap off, or with
`MOXI_TEST_MEMORY_MAX_MIB=none`, is refused. A core config that can't be read counts as
every setting off, and says so. Under any run cap, the controller's header names that
cap and its figures (`moxi-dev memory:`), read before configure clears the environment.

The fence, around every test (the autouse fixture `_moxi_dev_fence`; the plain `fence`
fixture returns its value):

- The environment. Emptied to `PATH`, the locale (`LANG`, `LANGUAGE`, `LC_*`), the
  variables pytest and xdist set for themselves (`PYTEST_CURRENT_TEST`, `PYTEST_VERSION`,
  `PYTEST_XDIST_WORKER`, `PYTEST_XDIST_WORKER_COUNT`, `PYTEST_XDIST_TESTRUNUID`),
  `MOXI_TEST_RUN_PID`, the run's name (The run's name, below), `MOXI_REAL_PLACES`, the
  real-place set the core's write guard hands to children, and
  `MOXI_TEST_REAL_SUPERVISOR`, which opts a run into the system's real supervisor: a
  test sees it at call time as pytest started with it, and doesn't when it was unset. Then
  every harness home a package reads is pointed into the test's tmp: `HOME` and the XDG
  homes under `tmp_path / "home"`, and every built-in row with a `~/` default (Claude
  Code, Codex and Grok) inside it, and
  `XDG_RUNTIME_DIR` and each installed module's `MOXI_<MODULE>_HOME` in a short
  per-test directory, made inside the run's short directory (see `short_dir` and The
  run, below), so a socket under them keeps a short path (on Windows the module homes
  are in the test's profile instead; see below). The run's child keys and
  `PLAYWRIGHT_BROWSERS_PATH` are carried over from the run's environment (The run).
  `TMPDIR`, and `tempfile`'s own default with it, point into that short directory too,
  so a temp file the test or a child makes lands in the test's tmp and goes with it.
  `MOXI_TEST_FENCED` holds the same directory: a pytest run that starts with it in its
  environment is nested in this test (Temp files, below).
  OpenCode reads its homes through `XDG_*`; its content variables (`OPENCODE_*`) are
  cleared with the rest. A package that starts reading another home adds it to
  `HARNESS_HOMES`.
  `PYTHON_KEYRING_BACKEND` names keyring's null backend on every system, so neither the
  test nor any child it starts reaches the user's keychain (the macOS Keychain, Windows'
  Credential Manager, a Linux desktop's Secret Service); on macOS a write there waits
  for a password prompt no one sees. If keyring is already loaded in the test's process,
  its chosen backend is cleared for the test, so its next use reads the variable. A test
  that drives a keychain injects its own backend.
  On Windows the fence does the same for the user's own folders, so no test sees or
  writes the real profile: `USERPROFILE` is the test's home, `HOMEDRIVE` and `HOMEPATH`
  are that home split at its drive, `LOCALAPPDATA` and `APPDATA` are under it, and so
  is each per-user folder platformdirs reads through a `WIN_PD_OVERRIDE_*` variable
  (without one it asks Windows for the real folder, whatever `APPDATA` says); see
  `WINDOWS_HOMES`. Each module's `MOXI_<MODULE>_HOME` is `moxi\\<module>` under the
  test's `LOCALAPPDATA`, so whatever a module keeps only inside the user's profile (comms'
  token store) is inside the test's own. Every directory the fence gives is spelled in
  its long form, its real path: the runner's `TEMP` may be spelled with an 8.3 short name
  (`C:\\Users\\RUNNER~1\\...`, noqa: MX6 -- GitHub's Windows runner profile), and a
  test compares the fence's directories with paths Windows hands back resolved. `TEMP`
  and `TMP` point where `TMPDIR` does. The system's own variables a process needs
  (`SYSTEMROOT`, `PATHEXT`, `COMSPEC` and the rest of `WINDOWS_KEPT_ENV`) are kept.
  Off Windows none of these is set or kept. On macOS too every directory the fence gives
  is its real path: `/tmp` is a link to `/private/tmp`, the products resolve the paths
  they are given, and a test builds what it expects from the fence's directories.
  `MOXI_ANCHOR_HOME` stands in for the account's own folder, which the core reads from
  the user database or the shell and no other variable moves: it is the test's home (on
  Windows the test's `LOCALAPPDATA`), so the core's anchor, and the record of the
  terminal's environment kept there, are the test's own and never the real account's.
  The `terminal_record` fixture writes such a record.
- Byte code. `sys.dont_write_bytecode` is set by the first test's fence and stays set to
  the run's end, which gives the run back its own value. So a module first imported
  inside a test is compiled in memory and nothing is written next to its source, and the
  same holds for a module that a thread the test left running imports between tests or
  during a later test (a listener thread outlives the wait it was asked in). The import
  system reads the switch before it writes a module's byte code; turned back on between
  tests, it would let such a thread start that write and finish it after the next
  test's fence is up, a refusal no test made.
- Writes. An audit hook (`sys.addaudithook`) refuses, with `FenceError`, a write whose
  path resolves outside the test's own tmp: the run's pytest temp root (`--basetemp`,
  else the `pytest-of-<user>/pytest-<n>` directory, or under xdist the worker's own
  directory in it), which holds the test's `tmp_path` and whatever `tmp_path_factory`
  makes, and the test's short directory, with every directory `short_dir` has made and
  not yet removed. The rest of the system temp directories (other runs, other
  processes' files) is outside. Besides those it lets through, and only these:
  the null device, `/dev/tty` and `/dev/pts/*` (terminals). The null device is
  `os.devnull`; on Windows it is either spelling a write to `nul` resolves to:
  `\\\\.\\nul`, and a drive or UNC path whose last part is `nul` (a relative `nul`
  resolves to one in the working directory), which Windows opens as the device. A
  `\\\\?\\` or `\\\\.\\` path to a file named `nul` creates a real file, so it is
  refused; so are `nul.txt` and `nul:`, which only some Windows versions open as the
  device. On Windows a long-form path (`\\\\?\\C:\\...`, which pytest uses to remove its
  temp directories) is judged as the plain path it names, so it is let through where
  that path is; one that names no plain path (a `..` past the prefix) is refused.
  A write is every event the core's `moxi.writes` reads as one, at each path
  it names there: `open` for writing or creating, `os.mkdir`, `os.rename`/`os.replace` (both ends), `os.remove`, `os.rmdir`,
  `os.symlink` and `os.link` (the new name), `os.truncate`, `os.chmod`, `os.chown`,
  `os.utime`, `os.setxattr`, `os.removexattr`, `shutil.rmtree`, `shutil.copyfile`,
  `shutil.copytree`, `shutil.move` (the destination), `sqlite3.connect` to a file
  (not `:memory:`, not a `mode=ro` or `mode=memory` URI), `tempfile.mkstemp`,
  `tempfile.mkdtemp`, and `socket.bind` to a filesystem `AF_UNIX` path.
- The network. The same hook refuses `socket.connect`, `socket.sendto` and
  `socket.sendmsg` to an `AF_INET`/`AF_INET6` address that is not loopback (`127.0.0.0/8`,
  `::1`, `::ffff:127.*`, the unspecified address, `localhost` and `*.localhost`; any
  other host name is refused, though Python has looked it up before the hook sees the
  connect, so a lookup alone is not fenced), and a connect to a filesystem `AF_UNIX`
  socket outside the allowed roots (a real daemon's socket, a tmux or X11 socket under
  `/tmp`). A `live` test lifts the network part, both the address check and the
  `AF_UNIX` connect check; its writes, a `bind` included, stay fenced.

A write a module finishes on a thread of its own belongs to the test that asked for it.
So the arming fixture waits, before its fence goes up and again before it comes down, for
the writes still running in each loaded module of `LATE_WRITERS` (`_end_late_writes`).

The hook can't be removed, so it checks a flag the arming fixture raises for the test's setup,
call and teardown and lowers after. The fixture is function-scoped, so a fixture of any
wider scope (class, module, package or session) runs outside every test's fence: it sees
the run's environment (The run, below), and the hook doesn't judge the writes it makes in
process, while the core's write guard still refuses writes into real Moxi places. A
pytest run inside a test, in process
(`pytester.runpytest()`), fences its own tests and puts the outer test's fence back
when it ends. A refusal
raises `FenceError` (a `PermissionError`) where the write or connect was tried and is
also recorded, so a test that catches the error still fails. The arming fixture keeps its
own `pytest.MonkeyPatch`, so a test's undo or environment patch restores the fenced values,
not the operator's. The hook sees this process only: a subprocess gets the fenced
environment, through the seam (The run), but not the hook. Paths are judged after
symlinks resolve (a link inside tmp to a place outside is outside); a name relative to a
`dir_fd` is resolved from the descriptor on Linux, macOS and Windows and let through
where the descriptor can't be read.

The run-level clear. The fence empties each test's environment and the run's (below), but
collection and the processes it starts see the environment the run started with. So at its
configure, before collection, before any fixture and before xdist starts a worker, the
kit removes from its own process's environment what a harness or a Moxi program stamps
into an agent's session, so a run started in one sees what a run in CI sees
(`clear_run_env`). It removes every name starting with a harness's prefix
(`AGENT_ENV_PREFIXES`: `CLAUDE`, `CODEX_`, `OPENCODE`, `GROK_`, `MUSE_`, `PI_`), and Claude
Code's names outside its prefix (`AGENT_ENV_NAMES`). If the environment has a non-empty
Grok or Muse marker (`HARNESS_MARKER_ENV`), it also removes the generic names those
harnesses set (`MARKED_HARNESS_ENV`): Grok's pagers, color switches, git prompt,
sequence editor and progress settings, and Muse's trace context. It removes every
`MOXI_` name too, except those the run needs: the kit's own `MOXI_TEST_` names, the start
mark `MOXI_STARTED_BY`,
the locators (`MOXI_HOME`, a `MOXI_<NAME>_HOME` or `MOXI_<NAME>_RUNTIME_DIR`), and the
run's inputs. A run's input is a
name the command starting the run sets for it and a plugin of the run reads: that plugin
lists it in a module-level tuple, `RUN_INPUT_ENV`, which the kit reads from every plugin
pytest has registered by then (`-p` plugins, `pytest11` entry points, the conftests'
`pytest_plugins`). On Windows names match without case. Nothing else is cleared, and a
variable a test or fixture sets later is left alone. A run inside a run's loop
(pytester's in-process run) leaves the homes the outer fence points
(`CLAUDE_CONFIG_DIR`, `CODEX_HOME`), which no session set. The launcher's scrub is another rule:
it keeps the user's Claude sign-in for the session it starts, and a test needs none.

The run's name. The core's agent test (`moxi.terminal.agent`) also walks up the process
tree for a harness, which no clear removes. So right after the clear, a run's controlling
process (one that isn't an xdist worker) sets `MOXI_TEST_RUN_PID` (`RUN_PID_ENV`) to its
own pid, over any value it inherited (`name_run`); a worker keeps its controller's. The
agent test stops at the pytest run that value names and nowhere else, so every process of
the run that carries it, the controller, its workers and the children that inherit or
copy the environment, answers as in CI, where no harness runs above the suite. A child
whose environment is built from nothing lacks it and answers as it would outside a test;
pass the name on to it. A pytest run that doesn't load the kit is named by nothing, and
neither is a process merely called `pytest`.

The run. When the test loop starts, after collection and before the first fixture of any
scope sets up (a wrapper on `pytest_runtestloop`), the kit puts the run's environment in
its own process, and puts the started one back when the loop ends. So every fixture of any
scope, and every process it starts, sees the run's environment, never the account's. It
is what a test's fence builds, from the environment pytest started with: the homes under
run-home in the run's pytest temp root (under xdist, the worker's), and the runtime
directory, each module's home and the temp directory (`TMPDIR`, `tempfile`'s default,
and on Windows `TEMP` and `TMP`) in the run's short directory, which `MOXI_TEST_FENCED`
names, so a pytest a fixture starts as a child is nested (Temp files). It also carries
the child keys below, `PLAYWRIGHT_BROWSERS_PATH`, the browsers folder the started
environment finds, which Playwright reads and no test writes, and the `MOXI_` names the
run-level clear keeps that are no home: the kit's own `MOXI_TEST_` names, the start mark,
`MOXI_RUN_TAG`, the core's descriptors and the run's inputs. Collection runs before the
loop and sees the started environment; `started_env()` gives it, inside the loop too, to
a test or fixture that reads the account's environment on purpose (an opt-in tier).

The run's roots are its pytest temp root, its short directory and its one uv cache. The
short directory holds every short directory the loop makes: each test's, and each
`short_dir()` a fixture of wider scope makes (`short_root()` names it outside a test). It
is removed when the loop ends. A process that outlives the test that started it still
writes inside the roots, since every place its environment names is in them until then.

The child keys, made once when the loop starts:

- `UV_CACHE_DIR`, the run's one uv cache, and `UV_PYTHON_INSTALL_DIR`,
  `UV_PYTHON_BIN_DIR`, `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR`, folders under run-uv in the
  run's temp root, so uv never falls back to a default (on Windows uv may take one from
  the shell's known folders, whatever `LOCALAPPDATA` says);
- `UV_PYTHON`, the suite's interpreter, and `UV_PYTHON_DOWNLOADS=never`, so every uv a
  test reaches, the product's own included, runs the suite's Python and installs none;
- `PYTHONDONTWRITEBYTECODE=1`, so a Python child writes no byte code, unless the same
  environment sets `PYTHONPYCACHEPREFIX` to a folder under the roots.

The run's uv cache is the run's own, new each run, in the run's temporary folder: uv-cache
in its pytest temp root, or under xdist in the controller's, beside the workers' own temp
roots. The controller makes it and hands its path to each worker, so the workers share it
(uv locks its cache) and a run downloads each package once. It goes when pytest removes
that temp root (pytest keeps the last three runs'). No setting points a run at the
account's uv cache, so a test that installs a third-party package needs the network.

uv in a child: the `uv_env` fixture is the fenced environment, a copy, which holds the
child keys; a test may pass it as its child's environment, or pass none. An environment a
fixture builds itself keeps any uv folder it sets under the roots.

The seam. While the loop runs, `subprocess.Popen` starts every child through the kit, so
every `subprocess` and `asyncio` child passes it. A child given no `env` inherits the
run's environment or the test's, which holds every key, and so does whatever it starts
from its own. To an `env` the caller passes, the seam adds each child key it lacks, a
temp directory and `HOME` it lacks, and on Windows each folder of `WINDOWS_HOMES` it
lacks, laid out under its own home where it names one (`USERPROFILE`, else `HOME`), else
this process's. It refuses, with `FenceError`, an `env` that:

- sets a uv folder of the child keys outside the roots;
- turns byte code on (`PYTHONDONTWRITEBYTECODE` unset or empty) with no
  `PYTHONPYCACHEPREFIX` under the roots;
- sets a variable the fence moves (a home, `XDG_RUNTIME_DIR`, the temp directory,
  `MOXI_HOME`, a module's home) to a path that exists outside the roots. A path that
  names nothing on disk (`/nowhere`) passes. A `live` test, and a run that started with
  `MOXI_TEST_REAL_SUPERVISOR=1`, may name the account's own here; the rest still holds.

A Python child started isolated (`-I` or `-E` among its interpreter options) ignores both
byte-code variables. So to an argument list whose first word is a Python interpreter (the
suite's, or a file whose name starts with `python`) with such an option, the seam adds
`-X pycache_prefix=` naming the pycache folder in the run's temp root after the
interpreter, unless the list gives `-B` or a prefix of its own; a prefix of its own
outside the roots is refused. A shell command string gets no prefix.

For the whole loop, not only a test's span, the audit hook judges an environment passed
to `os.exec*`, `os.spawn*` or `os.posix_spawn` as the seam judges one, and also refuses
one that lacks a child key; it can add nothing there.

The first loop in a process owns the run. A loop that starts while it runs (pytester's
in-process run) borrows it: it makes and removes nothing, and puts the kit's state and
this process's environment back when it ends; `started_env()` inside it is the outer
test's environment when it started the inner run. xdist's controller runs the loop but
no test, so it puts nothing in place.

What the run leaves out: byte code the pytest process writes beside the source it imports
outside a test (chiefly at collection); an isolated Python child started some way the
seam doesn't see (a shell string, `tmux`, `os.exec*`); a process whose parent built its
environment afresh (`env -i`) rather than from the one it was handed; what a fixture of
wider scope writes in process to a path it names itself; processes started outside the
loop (collection, xdist's workers); and a program that asks Windows for a known folder
itself, with no variable that moves it, other than uv, platformdirs and the core.

Temp files. `MOXI_TEST_TEMP` (`disk`, the default, or `ram`) decides where a run keeps
pytest's temp root and its short directories (`moxi_dev.temp` holds the rules: on
Linux `/var/tmp` or `/dev/shm`; macOS and Windows keep the system's own, and `ram` there
runs as `disk` and says so). Only the controlling process of a top-level run chooses,
at its configure, after a sweep of what earlier runs left (`moxi_dev.temp.sweep`). It
puts its root in `PYTEST_DEBUG_TEMPROOT` for pytest and hands the whole choice to each
xdist worker through `workerinput`, so a worker never reads the setting, and the
`--basetemp` xdist gives it never counts as one given to the run. A safe `--basetemp`
given to the controller leaves the run to pytest: no root is set, nothing of pytest's
is removed and nothing is swept. One that could clear a shared temp root stops with a
usage error before pytest uses it. A run is nested when a fence is active in its process
(pytester's in-process run) or its environment carries `MOXI_TEST_FENCED` (a child a
fenced test, or a fixture under the run's environment, started): it chooses nothing,
records nothing, sweeps nothing and puts its short directories in the outer test's short
directory, or the outer run's. pytest's header gets one
`moxi-dev temp:` line saying where the temp is and why, and one more for what a sweep
removed. The durations file gets the choice as its `temp` entry.

Each process of a run that isn't nested makes one short process dir at its configure,
`mx-` and 6 characters under the short root, with its owner record beside it (see
`moxi_dev.temp`), and removes it at its end, the record last. The run's short directory is made inside it
(The run), and every short directory the loop makes inside that; outside the loop
`short_root()` names the process dir. When the root is in memory, a test's `tmp_path` is
removed once its teardown ends unless a phase of the test failed, and the controller
removes the whole basetemp at the run's end, failed tests' files and browser traces
with it; the basetemp and each worker's are recorded so a later sweep can remove them
if the run is killed. On disk pytest's own retention stands.

Only while the session fixture named `ui_browser` sets up, the kit points the driver's
temp variables at that process's owned short directory, then restores them. A `ram` run
uses a second owned short directory on disk for the browser. This keeps Playwright's
profiles, traces and artifacts out of the system temp folder without changing pytest's
process, another fixture or a test. Inside a marked remote run, a regular
`moxi-work.marker` above the run's temp leaves the driver there for the run to remove.

Symlinks: Windows lets an account make one only with the symlink privilege or with
Developer Mode on. `can_symlink()` tries a real one once per process and keeps the
answer; a test that needs one asks for the `needs_symlinks` fixture, or calls
`need_symlinks()` at the point it needs one, and is skipped where the account may not.

Shown times. `time_settings(zone, clock)` sets the core's `time.zone` and `time.clock`
in the test's own Moxi home, so a test checks a shown time under settings of its choice.
It also has the C library read the machine's zone again, since the fence took away a `TZ`
the run may have started with. `far_zone()` names a zone far from this process's own
(Asia/Kolkata, or America/St_Johns on a machine near Kolkata's offset) and `far_clock()`
the clock opposite the machine's, so a time formatted outside `moxi.times` reads wrong
on any machine. `change_time_settings()` temporarily chooses a zone offset different
from both the current one and `far_zone()` and chooses the other clock. `move_wall_clock`
temporarily moves bound wall-clock functions forward by one day and seven hours in the
modules and clock-bearing instances a test gives it; it also moves `moxi.times`, but not
monotonic clocks. It does not move an import made inside a render's own body or a clock
bound in a default argument, so those remain review checks.
`pin_machine_time(monkeypatch, zone, clock, fell_back=...)` has the core
read `zone` and `clock` as the machine's own for one test, the zone as a fallback to a
fixed offset when `fell_back` is set, so `moxi.times.read()` answers the same on any
machine; where the C library has `tzset`, a time shown in the machine's zone still
follows the process's own. Where it has none (Windows), the core decides once per process
whether the library's zone is the machine's; the helper gives that decision back at the
test's end, so a pinned zone can't settle it for later tests. `assert_no_raw_times(text, clock)` refuses an ISO stamp, a
time with `Z` or ` UTC`, and under `12-hour` a 24-hour time (an hour from 13 or with a
leading zero and no AM or PM), under `24-hour` any AM or PM.

The fsync seam: `os.fsync` (and `os.fdatasync`) is a no-op in every test that is not
marked `honest_fsync`; the no-op still refuses a closed descriptor. Code must call
`os.fsync(...)` through the module for the seam to reach it.

The port seam: before the core's unit plan takes a daemon's socket address, it asks
whether anything listens there with a TCP connect (`moxi.units._plan.answers`). In every
test not marked `honest_ports` or `live` that connect is replaced by one that answers
"nothing listens", so what happens to listen on this machine (a daemon on its default
port, another run's server) never decides a test. A test that wants a listener seen
either says so through its own stand-in or is marked `honest_ports` and listens for real.

Markers registered here: `browser`, `live`, `slow`, `build`, `touches`, `finding`,
`timed`, `honest_fsync` and `honest_ports`. A package's `addopts` deselects the four
tiers in `TIERS`; a `live` test also needs `MOXI_TEST_LIVE=1` in the environment pytest
starts with, else it is skipped.

Timed tests. A test that asserts a wall-clock budget (a median under so many
milliseconds, an import under its share of a hook's ceiling) is marked `timed`, whatever
its tier. On a loaded machine such a test measures the machine, so `moxi-dev check`
runs no timed test: it holds every one back, and `moxi-dev timed` runs them on their
own. A test whose bound only tells a
deadline or timeout that fired from one that never did (a 0.3 s timeout that must return
in under 0.9 s) splits in two. The land-check test carries no `timed`, keeps every
behaviour assertion, and holds five times the bound with no factor, so a guard that never
fired fails it and load alone doesn't. Its twin, named `<test>_in_time`, carries `timed`
and holds the bound times `timed_slack()`. A plain `pytest`, with neither of the values
below, runs a timed test where it falls, like any other.

`MOXI_TEST_TIMED_SLACK=<factor>`, read once from the environment pytest starts with, is
how much slower than the machine that set the budgets this one may be: a finite number
of at least 1, else the run stops; unset, 1. `timed_slack()` returns it, inside a fenced
test too. In a `timed` test, every upper bound on a wall-clock measurement of the run
itself (an elapsed time, a per-call cost, a median, a percentile) is multiplied by
`timed_slack()`. Lower bounds (a wait that must have happened), ratios between two
measurements of the same run and counts are left alone: a slower machine slows both
sides of a ratio. A test marked `timed` follows this rule whenever it is marked. A
scheduled run of `moxi-dev timed` measures at its machine's set factor: its tick sets the
variable to the factor `moxi-dev timed schedule --slack` set on that machine, 1 by default.

The idle gate. `MOXI_TEST_IDLE=<line>@<deadline>`, read from the environment pytest
starts with, gates every `timed` test the run runs: `<line>` is how much other work, in
CPUs, may run on the machine while a test measures (a number above 0), and `<deadline>`
is the run's last moment to wait for that, in Unix seconds. `moxi-dev timed` sets it;
unset, nothing is gated. Before a timed test's call phase (its fixtures already built)
the kit samples the gauge for `GATE_SAMPLE_S` (0.5 s). Under the line, the test runs.
Over it, the kit samples again every `GATE_RESAMPLE_S` (10 s) while the next sample would
start by the deadline; if none reads under the line, the test is "not measured" and
doesn't run. The deadline bounds only the waiting: a test past it still takes its one
sample, and never waits for another, so one deadline shared by every session of a run
spends its wait once. A test that starts within `GATE_CHAIN_S` (1 s) of the previous
timed test's end, when that test's window read under the line, takes no sample: its
window begins where that one ended. After the call phase the kit reads the gauge again.
A test's window runs from the start of the gate's last sample to the end of its call
phase, and a test whose window read at or over the line is "not measured" whatever it
read, a pass or a failure alike. Each timed test ends `passed`, `failed`, `not measured`
or `skipped` (its own skip, as pytest says). pytest reports "not measured" as a skip whose
reason starts `not measured:` and names the other work, the line and the wait; a failure
it voided keeps its text in `durations.json`, not among pytest's failures.

The gauge (`Gauge`). On Linux it reads the first line of `/proc/stat`, every CPU's time
in clock ticks (user, nice, system, irq, softirq and steal are busy; idle and iowait are
not), and this process's CPU time with its reaped children's, from `os.times`. Other
work over an interval is the busy ticks' rise less this process's CPU time in ticks,
divided by the interval's ticks per CPU. On Windows (`systimes`) it reads
`GetSystemTimes`, every CPU's idle, kernel and user time in seconds, whose kernel time
includes idle: busy is kernel less idle plus user, and other work over an interval is the
busy rise less the session's own CPU time, divided by the interval's seconds per CPU
(`os.cpu_count`). The session's own CPU time is that of the Job Object named in
`MOXI_TEST_TIMED_JOB`, which `moxi-dev timed` starts each session inside, so every process
of the session counts as its own, those that ended included; the kit reads it when it
finds the gauge, and a job it can't read or this process isn't in stops the run with a
usage error naming the variable. With the variable unset it is this process's CPU time
alone, so a child's work counts as other work. Where neither counter exists (macOS) it
falls back to the one-minute load average, read when the gate samples and after the
call, the higher judged against the line in the load average's own units; it can miss a
burst shorter than about 20 s. Where there is none of the three, there is no gauge, and
every timed test the gate meets is "not measured: no gauge on this system".

A timed test reports what it measured through the `timed_reading` fixture, called once:
`timed_reading(value, budget, unit)`, with `clock="child"` when a child process measured
itself and the test read what it printed. Under the gate, a timed test that passes
without calling it fails and says what call is missing. A test that fails or skips
without a reading records its cause.

Selection. Six variables, read from the environment pytest starts with, change what
runs; `moxi-dev check` sets them for each suite, and a contributor may set them by hand:

- `MOXI_TEST_TIERS=all` puts back every test of the `browser`, `slow` and `build` tiers
  that the package's `-m` deselected. A `live` test is never put back.
- `MOXI_TEST_CHANGED=<file>` names a file of repository paths that changed, separated by
  NUL bytes. A `browser`, `slow` or `build` test (never a `live` one) marked
  `@pytest.mark.touches("packages/<p>/<glob>")` is put back when one of its globs
  matches one of the paths (`touches_match`). A glob that does not start with
  `packages/` is refused when the tests are collected, since it could never match.
- `MOXI_TEST_FINDING=L<n>[,L<n>...]` runs only the tests marked `finding` with one of
  those arguments, a tier test among them put back as above; every other test is
  deselected.
- `MOXI_TEST_TIMED=hold` deselects every `timed` test the run would otherwise run, and
  the run's `durations.json` names them under `held` (under xdist the workers collect,
  and each hands its list to the controller). `MOXI_TEST_TIMED=only` deselects every
  test that is not `timed`. Both apply after the rest of the selection and the run's own
  `-m` and `-k`, so with the same other variables an `only` run runs exactly the tests a
  `hold` run held.
- `MOXI_TEST_LEAVE_OUT=<tier>[,<tier>...]` names tiers (of `browser`, `slow` and
  `build`) whose tests are never put back, whatever the variables above ask; the
  package's `-m` still deselects them. `moxi-dev check` sets `browser` for a package
  whose browser tests can't run because Playwright's Chromium can't start.
- `MOXI_TEST_PART=k/n` (n of 1 or more, k from 1 to n) keeps every nth test of what the
  rest of the selection, the run's own `-m` and `-k` and `MOXI_TEST_TIMED` leave, in
  collected order, from the kth on: the n parts of one collection hold each of its tests
  once, and every xdist worker keeps the same ones. The cut is the last of the
  selection, made in the same hook just after the timed split, so a test that
  `MOXI_TEST_TIMED` held back is in no part and every part holds back the same tests. A
  part left with no test ends the run with pytest's exit code 5; so does every part of
  a run whose tests the timed split held back all. CI's browser jobs run a package's browser tests split
  so, and `moxi-dev check --part K/2` runs every session so; `MOXI_TEST_SHARD`, the
  pre-check's split by node-id hash, is another variable. A run under a part says what
  it collected in its durations file's `part` entry (Durations): `part`, `collected`
  (the tests before the cut, what the rest of the selection left, the held tests not
  among them), `digest`
  (`collection_digest`: the SHA-256 of the UTF-8 JSON array of their ids in collected
  order, the same in every part of one collection), `selected` (the tests the part
  kept), `omitted` (for each tier `MOXI_TEST_LEAVE_OUT` names, the collected tests that
  carry it), `ran` (the tests whose run ended, a teardown reported, each counted once,
  so a rerun counts once and an ordinary skip counts) and `agree`. The entry is written
  as soon as the cut is made, with `ran` null, so a run ended at its bound still says
  what it collected; the run's end writes it whole. A write at the cut that the system
  refuses passes in silence (xdist's workers replace the same file at once, which
  Windows can refuse): another worker's says the same, and the end writes the entry
  whole. Under xdist each worker makes the
  same cut of the same collection and hands its entry to the controller, which counts
  each ended test once and writes `agree` false when two workers' entries differ. A part
  left with no test still writes its entry, which proves the empty half to the check.

A test put back gets the marker `lifted`, and the run's `-m` expression becomes
`(<expression>) or lifted`, so pytest's own deselection keeps it and `-k` still applies.

Durations. Each run writes `durations.json`: every test's seconds by phase (`setup`,
`call`, `teardown`), its outcome and, for a test this run put back, `lifted` with its
tiers, from the reports the main process sees (under xdist, the controller's), and,
under `MOXI_TEST_TIMED=hold`, the `held` tests' ids, and under `MOXI_TEST_PART` the
`part` entry (Selection). Under the idle gate each timed test
has a `timed` entry: `outcome`, `clock` (`wall` or `child`), `gauge` (`stat`, `systimes`,
`loadavg` or `none`), `other` (other work over its window, or at the gate's last sample when it
never ran), `line`, `reading`, `budget` and `unit` (from `timed_reading`, else null),
`failure` (a failure's text, kept when the gate voided it), `reason` (a skip's or
xfail's reason) and `waited_s`; and the file has a `gate` entry: the gauge, the line,
the deadline, the gate's first sample and the seconds it waited in all. It goes to the path in
`MOXI_TEST_DURATIONS`, else to
`moxi-dev/durations.json` in pytest's cache directory; with neither (the cache plugin
off) nothing is written. While the run is live, its controller flushes each phase's
node id, outcome, elapsed seconds and failure text beside that file in a partial JSONL
report of its own, named for its process and run, so overlapping controllers never
share one. A completed run removes only its own report and replaces the durations
file with `durations.json`; a run ended at its bound leaves its partial report for
the check's cutoff summary and CI artifact, which find it beside the durations file.

Stacks. With `MOXI_TEST_STACKS=<dir>` and `MOXI_TEST_STACKS_AT=<time>` (seconds since
the epoch) in the environment pytest starts with, each process of the run (under xdist
the controller and every worker) that is still running at that time writes every
thread's stack (`faulthandler`) to `<dir>/<worker or main>-<pid>.txt`, whatever ran
before in it. A thread of the kit's own waits for the time and writes the stacks holding
the GIL. faulthandler's own timer, dump_traceback_later, is not used: its thread reads
the other threads' frames without the GIL, and on CPython 3.12 that read crashes the
process (SIGSEGV) when a thread is running Python at that moment. pytest's faulthandler
plugin cancels only its own timer, so a failed or errored test earlier in the process
doesn't stop the dump. A process stuck in C code that never lets go of the GIL writes
nothing. Each process opens its file at the start, so one that ended in time leaves it
empty. The thread's clock and sleep are the kit's own, bound when the kit is imported, as
are the parent watcher's sleep and liveness read below, so no test's patch of
`time.sleep`, `time.time` or `moxi.proc.alive` reaches either thread. `moxi-dev check` sets both for each package's run, shortly before
its bound (`arm_stacks`). It also sets `MOXI_TEST_PARENT_PID` to its own pid: the run's
first process watches that process (`watch_parent`) and, once it has ended by any death
(a SIGKILL, a TerminateProcess), ends every process under it, SIGTERM and then SIGKILL,
then on Linux and macOS its own process group, then itself.

WMI. On Windows, each pytest process of a run (under xdist the controller and every
worker) refuses `platform`'s WMI query for its whole life (`_refuse_wmi`), so `platform`
answers from its own fallback. xdist's workers read `platform.platform()` as they start
and the junit report reads `platform.node()`; CPython 3.12 asks WMI there on a thread of
its own, and a query that outlasts its wait leaves that thread to close a handle it reads
from the caller's gone stack frame (`moxi.paths.uname` says more), which killed workers.

A seam with two implementations: `Seam` parametrizes a fixture over every
implementation for the contract suites and gives the rest the default one.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import faulthandler
import functools
import inspect
import io
import ipaddress
import json
import math
import ntpath
import os
import random
import re
import shutil
import socket
import sqlite3
import subprocess
import stat
import sys
import sysconfig
import tempfile
import threading
import time
import uuid
import zipfile
from collections.abc import Callable, Generator, Iterable, Iterator, Mapping, Sequence
from enum import Enum
from pathlib import Path, PurePath
from typing import Any, TypeVar

import pytest
from moxi import _harness_rows, modules, names, proc, writes
from moxi.paths import (ANCHOR_HOME_ENV, HOME_ENV, REAL_PLACES_ENV,
                        publish_real_places, register_fence)

from moxi_dev import scope, temp
from moxi_dev.kit_names import CHANGED_ENV as CHANGED_ENV
from moxi_dev.kit_names import DURATIONS_ENV as DURATIONS_ENV
from moxi_dev.kit_names import FINDING_ENV as FINDING_ENV
from moxi_dev.kit_names import FINDING_NAME as FINDING_NAME
from moxi_dev.kit_names import IDLE_ENV as IDLE_ENV
from moxi_dev.kit_names import KEPT_LOCATOR as KEPT_LOCATOR
from moxi_dev.kit_names import KEPT_MOXI_ENV as KEPT_MOXI_ENV
from moxi_dev.kit_names import LEAVE_OUT_ENV as LEAVE_OUT_ENV
from moxi_dev.kit_names import PARENT_PID_ENV as PARENT_PID_ENV
from moxi_dev.kit_names import PART_ENV as PART_ENV
from moxi_dev.kit_names import RUN_INPUT_ATTR as RUN_INPUT_ATTR
from moxi_dev.kit_names import SELECTION_ENV as SELECTION_ENV
from moxi_dev.kit_names import SHARD_ENV as SHARD_ENV
from moxi_dev.kit_names import STACKS_AT_ENV as STACKS_AT_ENV
from moxi_dev.kit_names import STACKS_ENV as STACKS_ENV
from moxi_dev.kit_names import TEST_PREFIX_ENV as TEST_PREFIX_ENV
from moxi_dev.kit_names import TIERS_ENV as TIERS_ENV
from moxi_dev.kit_names import TIMED_ENV as TIMED_ENV
from moxi_dev.kit_names import TIMED_JOB_ENV as TIMED_JOB_ENV
from moxi_dev.kit_names import TIMED_LOCK_FD_ENV as TIMED_LOCK_FD_ENV
from moxi_dev.kit_names import TIMED_LOCK_TOKEN_ENV as TIMED_LOCK_TOKEN_ENV
from moxi_dev.kit_names import TIMED_SLACK_ENV as TIMED_SLACK_ENV
from moxi_dev.kit_names import durations_journal as durations_journal
from moxi_dev.kit_names import durations_journals as durations_journals
from moxi_dev.kit_names import is_kept_moxi_name as is_kept_moxi_name
from moxi_dev.kit_names import touches_match as touches_match
from moxi_dev.temp import FENCED_ENV as FENCED_ENV
from moxi_dev.temp import TEMP_ENV as TEMP_ENV

#: How often a served server looks for its shutdown request, in seconds.
SHUTDOWN_POLL = 0.05

#: Seconds a test's positive wait on a process may take before it fails: a process starts,
#: a binding appears, a row shows, a stream opens, a server is gone. It bounds a wait for
#: what must happen, so it is long: a passing wait returns as soon as its state holds. A
#: wait that checks something does not happen keeps its own short bound.
PROC_WAIT_S = 20.0

#: The tiers a package's `addopts` deselects, so a plain `pytest` runs units and seams.
TIERS = ("browser", "slow", "build", "live")

#: Every marker the kit registers, with the line `pytest --markers` shows.
MARKERS = {
    "browser": "drives a browser; deselected by a plain pytest run",
    "live": "reaches real services; deselected by a plain pytest run, and runs only "
            "with MOXI_TEST_LIVE=1",
    "slow": "takes long; deselected by a plain pytest run",
    "build": "builds and installs distributions end to end, past what every run can "
             "afford (minutes, uv's warm cache); a quick offline build stays in the "
             "plain run; deselected by a plain pytest run",
    "touches(*globs)": "the repository paths whose change puts this test back in "
                       "moxi-dev check",
    "finding(tag)": "the finding this test holds",
    "timed": "asserts a wall-clock budget; moxi-dev check holds it back, and "
             "moxi-dev timed runs it",
    "honest_fsync": "os.fsync is the real one in this test",
    "honest_ports": "the unit plan's listener check makes its real TCP connect in this "
                    "test",
}

#: The variable a `live` test needs, set to 1.
LIVE_ENV = "MOXI_TEST_LIVE"

TIMED_MODES = ("hold", "only")
#: How often a run watching its parent looks whether it is still running.
PARENT_POLL_S = 1.0
#: How long the run's processes get after SIGTERM when its parent is gone, before SIGKILL.
PARENT_GRACE_S = 2.0
#: The clock, sleep and liveness read of the kit's own threads (module doc, Stacks), bound
#: when the kit is imported: a test that patches `time.sleep`, `time.time` or
#: `moxi.proc.alive` patches them for every thread, and its stand-in must never run on
#: the stacks thread or the parent watcher.
_alive = proc.alive
_sleep = time.sleep
_time = time.time

#: The marker of a test that asserts a wall-clock budget (module doc, Timed tests).
TIMED = "timed"
#: The key under which an xdist worker hands the controller the tests it held.
_HELD_KEY = "moxi_dev_held"

#: Where every `touches` glob starts: the changed paths are the repository's, and each
#: package is under it.
TOUCHES_ROOT = "packages/"

#: The marker the kit sets on a tier test it puts back; not for tests to use.
LIFTED = "lifted"


#: The tiers a selection can put back: every tier but `live`.
LIFTABLE = tuple(tier for tier in TIERS if tier != "live")

#: The harness homes the fence points under the test's home, each relative to it.
HARNESS_HOMES = {
    "HOME": ".",
    "XDG_CONFIG_HOME": ".config",
    "XDG_DATA_HOME": ".local/share",
    "XDG_STATE_HOME": ".local/state",
    "XDG_CACHE_HOME": ".cache",
    **{row["own_dir_env"]: row["own_dir"].removeprefix("~/")
       for row in _harness_rows.ROWS
       if row["own_dir_env"] and row["own_dir"].startswith("~/")},
}

#: `1`: a proof row may drive the system's real supervisor (systemd, launchd, Task
#: Scheduler); the core's units fence refuses a real supervisor call under pytest without it.
REAL_SUPERVISOR_ENV = "MOXI_TEST_REAL_SUPERVISOR"

#: The pid of the pytest run the kit names, which the run's controlling process sets at
#: its configure: the core's agent test stops at that run (module doc, The run's name).
RUN_PID_ENV = "MOXI_TEST_RUN_PID"

#: The keyring variable the fence sets, and the backend it names: keyring's null one,
#: which keeps no secret and reaches no keychain (module doc, The environment).
KEYRING_BACKEND_ENV = "PYTHON_KEYRING_BACKEND"
NULL_KEYRING = "keyring.backends.null.Keyring"

#: Variables carried into the fence unchanged, when set.
KEPT_ENV = ("PATH", "LANG", "LANGUAGE", "PYTEST_CURRENT_TEST", "PYTEST_VERSION",
            "PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT", "PYTEST_XDIST_TESTRUNUID",
            REAL_SUPERVISOR_ENV, RUN_PID_ENV, REAL_PLACES_ENV)

#: Whether this is Windows, where the fence also moves the user's folders and keeps the
#: system's variables, and the run-level clear matches names without case; tests replace
#: it.
WINDOWS = os.name == "nt"

#: Whether this is macOS, where the fence spells its directories by their real paths
#: (`_spelled_long`); tests replace it.
MACOS = sys.platform == "darwin"

#: The prefixes of the variables a harness keeps in an agent's session, which the
#: run-level clear removes (module doc, The run-level clear): Claude Code's (`CLAUDECODE`,
#: `CLAUDE_CODE_*`, `CLAUDE_CONFIG_DIR` and the rest), Codex's, OpenCode's, Grok's
#: (`GROK_AGENT`, `GROK_SESSION_ID` on its shell commands, and its settings such as
#: `GROK_SANDBOX`) and Muse's (`MUSE_SESSION_ID`, `MUSE_THREAD_ID`,
#: `MUSE_HUMAN_CONFIRMATION` on its shell commands, `MUSE_RELEASE_INFO` from its launcher)
#: and Pi's (`PI_CODING_AGENT`, `PI_SESSION_ID`, `PI_SESSION_FILE`, `PI_PROVIDER` and
#: `PI_MODEL` on its shell commands, `PI_CODING_AGENT_DIR` and its other settings):
#: the harnesses whose session variables the kit knows, each one the core's agent
#: test knows. Every tool mark a built-in harness row ships starts with one of them.
AGENT_ENV_PREFIXES = ("CLAUDE", "CODEX_", "OPENCODE", "GROK_", "MUSE_", "PI_")
#: Claude Code's names outside its prefix, which the clear removes on every run. It sets
#: `AI_AGENT`, and on its tool commands `GIT_EDITOR`, `COREPACK_ENABLE_AUTO_PIN` and
#: `NoDefaultCurrentDirectoryInExePath`.
AGENT_ENV_NAMES = ("AI_AGENT", "GIT_EDITOR", "COREPACK_ENABLE_AUTO_PIN",
                   "NoDefaultCurrentDirectoryInExePath")
#: Every built-in harness home variable and tool mark. These come from the core table even
#: when their names do not follow one of the kit's broader harness prefixes.
HARNESS_ENV_NAMES = tuple(dict.fromkeys(
    name for row in _harness_rows.ROWS
    for name in (row["own_dir_env"], *row["tool_marks"]) if name))
#: The non-empty names that mark a run as started inside Grok or Muse. The clear reads
#: them before it removes either harness's prefix.
HARNESS_MARKER_ENV = ("GROK_AGENT", "GROK_SESSION_ID", "MUSE_SESSION_ID", "MUSE_THREAD_ID")
#: Generic names Grok and Muse set outside their prefixes. The clear removes them only
#: when one of `HARNESS_MARKER_ENV` is non-empty. Grok sets the pagers, color switches,
#: git prompt, sequence editor and cargo, npm and pip progress settings. Muse passes its
#: trace context. Grok's `GIT_EDITOR` is already in the always-cleared `AGENT_ENV_NAMES`.
#: Left alone: `TERM` and `GPG_TTY`, which describe the terminal, and the build options
#: `GRADLE_OPTS` and `MAVEN_OPTS`, which may hold a person's settings and credentials.
MARKED_HARNESS_ENV = (
    "PAGER", "GIT_PAGER", "GH_PAGER", "MANPAGER", "SYSTEMD_PAGER", "AWS_PAGER",
    "NO_COLOR", "FORCE_COLOR", "CLICOLOR", "CLICOLOR_FORCE",
    "GIT_TERMINAL_PROMPT", "GIT_SEQUENCE_EDITOR",
    "CARGO_TERM_PROGRESS_WHEN", "CARGO_TERM_PROGRESS_WIDTH",
    "NPM_CONFIG_PROGRESS", "PIP_PROGRESS_BAR", "TRACEPARENT", "TRACESTATE",
)
#: The prefix of every variable a Moxi program or module sets, which the clear removes
#: but for `KEPT_MOXI_ENV`, the locators and the run's inputs.
MOXI_ENV_PREFIX = "MOXI_"

#: On Windows, the user's folders the fence also points under the test's home, each
#: relative to it, laid out as Windows lays out a profile. The `WIN_PD_OVERRIDE_*`
#: variables are platformdirs' per-user folders. `HOMEDRIVE` and `HOMEPATH` are the home
#: split at its drive, and `TEMP` and `TMP` are the test's short directory.
WINDOWS_HOMES = {
    "USERPROFILE": ".",
    "LOCALAPPDATA": "AppData/Local",
    "APPDATA": "AppData/Roaming",
    "WIN_PD_OVERRIDE_LOCAL_APPDATA": "AppData/Local",
    "WIN_PD_OVERRIDE_APPDATA": "AppData/Roaming",
    "WIN_PD_OVERRIDE_USER_PROGRAM_FILES": "AppData/Local/Programs",
    "WIN_PD_OVERRIDE_PROGRAMS": "AppData/Roaming/Microsoft/Windows/Start Menu/Programs",
    "WIN_PD_OVERRIDE_TEMPLATES": "AppData/Roaming/Microsoft/Windows/Templates",
    "WIN_PD_OVERRIDE_PERSONAL": "Documents",
    "WIN_PD_OVERRIDE_DOWNLOADS": "Downloads",
    "WIN_PD_OVERRIDE_DESKTOPDIRECTORY": "Desktop",
    "WIN_PD_OVERRIDE_MYPICTURES": "Pictures",
    "WIN_PD_OVERRIDE_MYVIDEO": "Videos",
    "WIN_PD_OVERRIDE_MYMUSIC": "Music",
}

#: On Windows, the system's variables carried into the fence unchanged, when set: what a
#: process needs to start and load its libraries (`SYSTEMROOT` above all: sockets and
#: OpenSSL need it), `PATHEXT` to find a program by its bare name, `COMSPEC` for a
#: shell, `USERNAME`, the only place `getpass.getuser` finds the user's name there, and
#: `PROGRAMDATA`, the machine's shared settings folder, without which Windows' own
#: OpenSSH exits 255 at once. It is no user's folder, and Windows hands a program that
#: folder whatever the variable says, so clearing it moved nothing.
WINDOWS_KEPT_ENV = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "OS",
                    "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "USERNAME",
                    "PROGRAMDATA")

#: The child keys that name a folder uv writes, each under the run's roots (module doc,
#: The run).
UV_DIRS_ENV = ("UV_CACHE_DIR", "UV_PYTHON_INSTALL_DIR", "UV_PYTHON_BIN_DIR", "UV_TOOL_DIR",
               "UV_TOOL_BIN_DIR")
#: The interpreter uv runs, and whether it may download another.
UV_PYTHON_ENV = "UV_PYTHON"
UV_DOWNLOADS_ENV = "UV_PYTHON_DOWNLOADS"
#: Python's two byte-code variables: set non-empty, the first writes none; the second
#: names the folder byte code goes to instead of beside its source.
NO_BYTE_CODE_ENV = "PYTHONDONTWRITEBYTECODE"
PYCACHE_PREFIX_ENV = "PYTHONPYCACHEPREFIX"
#: Every child key, which the run's environment and each test's carry.
CHILD_ENV = (*UV_DIRS_ENV, UV_PYTHON_ENV, UV_DOWNLOADS_ENV, NO_BYTE_CODE_ENV)
#: Where Playwright finds its browsers, which the run's environment sets to the folder
#: the started environment finds.
BROWSERS_ENV = "PLAYWRIGHT_BROWSERS_PATH"

#: The run's folders in its pytest temp root: its homes, uv's folders but the cache, the
#: cache when the run has no xdist controller, and an isolated child's byte code.
RUN_HOME = "run-home"
RUN_UV = "run-uv"
UV_CACHE = "uv-cache"
PYCACHE = "pycache"

#: A path of either flavour, kept as the caller's.
_P = TypeVar("_P", bound=PurePath)

_KEPT_PREFIXES = ("LC_",)
_REAL_FSYNC = os.fsync
_REAL_FDATASYNC = getattr(os, "fdatasync", None)


class FenceError(PermissionError):
    """A write outside the test's tmp, or a connect off this machine, the fence refused."""


@dataclasses.dataclass(frozen=True)
class Fence:
    """What the fence set up for one test."""

    #: `HOME`, under the test's `tmp_path`.
    home: Path
    #: `XDG_RUNTIME_DIR`, in the test's short directory.
    runtime: Path
    #: The test's short directory, removed after the test.
    short: Path
    #: The environment as the fence left it.
    env: Mapping[str, str]
    #: Where a write may land.
    roots: tuple[Path, ...]
    #: `MOXI_ANCHOR_HOME`: the test's stand-in for the account's own folder.
    anchor_home: Path

    def module_home(self, module: str) -> Path:
        """Where `MOXI_<MODULE>_HOME` points for `module`."""
        return _module_home(self.home, self.short, module)

    def profile_dir(self, name: str) -> Path:
        """A new directory `name` inside the test's own profile, its home (`USERPROFILE`
        on Windows), for a file a module keeps only inside the user's profile there, such
        as comms' token store. The test owns it; it goes with the test's tmp."""
        path = self.home / name
        path.mkdir(parents=True)
        return path


# --- the audit hook --------------------------------------------------------------------

class _Guard:
    """The hook's state, shared by every thread of the process."""

    def __init__(self) -> None:
        self.active = False
        self.network = True
        self.roots: tuple[str, ...] = ()
        self.short: str | None = None          # the current test's short directory
        self.breaches: list[str] = []
        self.reported = 0

    def save(self) -> tuple:
        return (self.active, self.network, self.roots, self.short, list(self.breaches),
                self.reported)

    def restore(self, saved: tuple) -> None:
        (self.active, self.network, self.roots, self.short, breaches,
         self.reported) = saved
        self.breaches[:] = breaches


_GUARD = _Guard()
_LOCAL = threading.local()
_INSTALLED = False
#: The directories `short_dir` has made and not yet removed, by their real paths.
_SHORT_DIRS: set[str] = set()


def _null_device(real: str) -> bool:
    """Whether a resolved path is the null device (module doc, Writes)."""
    if not WINDOWS:
        return real == os.devnull
    path = real.replace("/", "\\").lower()
    if path == "\\\\.\\nul":
        return True
    # Past a \\?\ or \\.\ prefix Windows takes the name as it is: a file named nul.
    if path.startswith(("\\\\?\\", "\\\\.\\")):
        return False
    return ntpath.isabs(path) and ntpath.basename(path) == "nul"


def _under(real: str, roots: Iterable[str]) -> bool:
    """Whether a resolved path is one of `roots` or inside one, each judged as the plain
    path it names (`moxi.writes.plain`)."""
    real = writes.plain(real)
    sep = ntpath.sep if WINDOWS else os.sep
    return any(real == root or real.startswith(root + sep)
               for root in map(writes.plain, roots))


def _allowed(real: str) -> bool:
    if _null_device(real) or real == "/dev/tty" or real.startswith("/dev/pts/"):
        return True
    return _under(real, (*_GUARD.roots, *_SHORT_DIRS))


def _on_write(event: str, args: tuple) -> str | None:
    """The fence's refusal of a write event (`moxi.writes`) that lands outside the
    test's tmp, or None."""
    found = writes.from_event(event, args)
    if found is None:
        return None
    for real in found.paths:
        if not _allowed(real):
            return f"{found.call} {real}: outside the test's tmp"
    return None


def _loopback(host: object) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    host = host.split("%", 1)[0].lower()
    if host in ("", "localhost") or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if ip.is_loopback or ip.is_unspecified:
        return True
    mapped = getattr(ip, "ipv4_mapped", None)
    return bool(mapped and mapped.is_loopback)


def _on_reach(event: str, args: tuple) -> str | None:
    """The fence's refusal of a connect or send: off this machine, or to a filesystem
    `AF_UNIX` socket outside the test's tmp; None while the network part is lifted."""
    if not _GUARD.network:
        return None
    sock, address = (tuple(args) + (None, None))[:2]
    family = getattr(sock, "family", None)
    if family == getattr(socket, "AF_UNIX", object()):
        if not isinstance(address, (str, bytes)) or not address \
                or address[:1] in ("\0", b"\0"):
            return None                         # abstract or unnamed
        real = writes.plain(os.path.realpath(os.fsdecode(address)))
        return None if _allowed(real) else f"{event} {real}: outside the test's tmp"
    if family in (socket.AF_INET, socket.AF_INET6):
        if isinstance(address, tuple) and address and not _loopback(address[0]):
            return f"{event} {address[0]}:{address[1] if len(address) > 1 else ''}: " \
                   "not a loopback address"
    return None


#: The events the fence reads besides `moxi.writes.EVENTS`: those that reach a socket.
_REACH_EVENTS = frozenset({"socket.connect", "socket.sendto", "socket.sendmsg"})


def _on_start(env_at: int) -> Callable[[str, tuple], str | None]:
    """A start by `os.exec*`, `os.spawn*` or `os.posix_spawn*`: its environment, at
    `env_at` in the event's arguments, is judged as the seam judges one (`_refusal`), and
    must also hold every child key. None inherits this process's."""
    def check(event: str, args: tuple) -> str | None:
        env = args[env_at] if len(args) > env_at else None
        if env is None:
            return None
        try:
            given = {os.fsdecode(key): os.fsdecode(value) for key, value in env.items()}
        except (AttributeError, TypeError):
            return None
        lacks = [key for key in _RUN.child if not _holds(given, key)]
        if lacks:
            return f"a start whose environment lacks {', '.join(lacks)}"
        return _refusal(given)
    return check


#: The starts the hook judges for the whole loop, not only a test's span.
_START_HANDLERS: dict[str, Callable[[str, tuple], str | None]] = {
    "os.exec": _on_start(2),
    "os.spawn": _on_start(3),
    "os.posix_spawn": _on_start(2),
}


def _audit(event: str, args: tuple) -> None:
    handler = _START_HANDLERS.get(event) if _RUN.depth else None
    if handler is None:
        if not _GUARD.active:
            return
        if event in writes.EVENTS:
            handler = _on_write
        elif event in _REACH_EVENTS:
            handler = _on_reach
        else:
            return
    if getattr(_LOCAL, "busy", False):
        return
    _LOCAL.busy = True
    try:
        refusal = handler(event, args)
    finally:
        _LOCAL.busy = False
    if refusal:
        _refuse(refusal)


def _refuse(refusal: str) -> None:
    """Record a refusal (while a test is fenced) and raise it."""
    if _GUARD.active:
        _GUARD.breaches.append(refusal)
    raise FenceError(f"the test fence refused {refusal}")


def _install() -> None:
    global _INSTALLED
    if not _INSTALLED:
        sys.addaudithook(_audit)
        register_fence(lambda: _GUARD.active)
        _INSTALLED = True


# --- the fixture -----------------------------------------------------------------------

_SESSION: dict[str, Any] = {}

#: `sys.dont_write_bytecode` as the run had it before its first fence, under `"run"`.
_BYTECODE: dict[str, bool] = {}


def _stop_bytecode() -> None:
    """Turn byte-code writes off for this test and the rest of the run (module doc, Byte
    code)."""
    _BYTECODE.setdefault("run", sys.dont_write_bytecode)
    sys.dont_write_bytecode = True


#: This process's short root outside a fence, under `"root"`: its short process dir, or
#: in a nested run's child process the outer test's short directory.
_SHORT: dict[str, str] = {}


def short_root() -> str:
    """Where short directories go: inside the current test's short directory while a
    test is fenced, else inside the run's short directory while the test loop runs
    (module doc, The run), else this process's short process dir (module doc, Temp
    files), else the system temp directory."""
    if _GUARD.active and _GUARD.short:
        return _GUARD.short
    return _RUN.short or _SHORT.get("root") or tempfile.gettempdir()


#: The characters of a test's short directory's one-character name.
_SHORT_NAME_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"

#: The one-character names this process's fence has still to give, in a shuffled turn.
_SHORT_NAMES: list[str] = []


def _make_test_short_dir(root: str) -> Path:
    """Make a test's short directory, or the run's, private, in `root`: `short_root()`,
    which is the run's short directory for a test's, and the process dir (or in a nested
    run the outer test's short directory) for the run's.

    Its name is one character, so a fenced test's short path is two bytes longer than a
    short dir `mx-` and 8 characters made straight in the root: on macOS
    `/tmp/mx-<6>/<1>/<1>`, 18 bytes, and a module's sockets under it keep within macOS's
    104-byte limit. The
    names are given in shuffled turns of 36: no name repeats within a turn, and each
    turn is a fresh shuffle, so a name may come back as soon as the next turn starts.
    A name that exists is always passed over, so the directory is always new. When every
    one-character name exists, the name is `tempfile`'s own."""
    tried: list[str] = []
    while len(tried) < len(_SHORT_NAME_CHARS):
        if not _SHORT_NAMES:
            _SHORT_NAMES.extend(random.SystemRandom().sample(_SHORT_NAME_CHARS,
                                                             len(_SHORT_NAME_CHARS)))
        name = _SHORT_NAMES.pop()
        if name in tried:
            continue
        tried.append(name)
        path = os.path.join(root, name)
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            continue
        return Path(path)
    return Path(tempfile.mkdtemp(prefix="", dir=root))


def _modules() -> list[str]:
    """The installed Moxi modules, by their `moxi.modules` entry points.

    A declaring distribution whose metadata lacks its name or version still counts, as
    in the raw entry-point read: Python warns (`DeprecationWarning`) on reading a missing
    field, which a run that turns warnings into errors would raise at configure."""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        found = modules.installed()
    return sorted({entry.name for entry in found if names.is_module_name(entry.name)})


def _spelled_long(path: _P) -> _P:
    """On Windows, `path` in its long form: its real path, each part spelled in full
    (`C:\\Users\\RUNNER~1` reads `C:\\Users\\runneradmin`; noqa: MX6 -- GitHub's
    Windows runner profile). On macOS its real path (`/tmp/mx-...` reads
    `/private/tmp/mx-...`), 8 bytes longer, which the socket budget allows for.
    Elsewhere `path` as it is."""
    if WINDOWS:
        return type(path)(ntpath.realpath(path))
    if MACOS:
        return type(path)(os.path.realpath(path))
    return path


def _module_home(home: _P, short: _P, module: str) -> _P:
    """Where the fence points `MOXI_<MODULE>_HOME` for `module`: in the short directory,
    or on Windows under the test's `LOCALAPPDATA`, inside its profile."""
    if WINDOWS:
        return home / WINDOWS_HOMES["LOCALAPPDATA"] / "moxi" / module
    return short / module


def _fenced_env(source: Mapping[str, str], home: Path, runtime: Path, short: Path,
                modules: Iterable[str]) -> dict[str, str]:
    home, runtime, short = (_spelled_long(path) for path in (home, runtime, short))
    env = {key: value for key, value in source.items()
           if key in KEPT_ENV or key.startswith(_KEPT_PREFIXES)
           or (WINDOWS and key.upper() in WINDOWS_KEPT_ENV)}
    for key, rel in HARNESS_HOMES.items():
        env[key] = str(home if rel == "." else home / rel)
    env["XDG_RUNTIME_DIR"] = str(runtime)
    env[KEYRING_BACKEND_ENV] = NULL_KEYRING
    for module in modules:
        env[f"MOXI_{module.upper()}_HOME"] = str(_module_home(home, short, module))
    if WINDOWS:
        for key, rel in WINDOWS_HOMES.items():
            env[key] = str(home if rel == "." else home / rel)
        env["HOMEDRIVE"], env["HOMEPATH"] = ntpath.splitdrive(str(home))
        env["TEMP"] = env["TMP"] = str(short)
    env[ANCHOR_HOME_ENV] = env["LOCALAPPDATA"] if WINDOWS else str(home)
    return env


# --- the run ---------------------------------------------------------------------------

class _Run:
    """The run's state in this process (module doc, The run)."""

    def __init__(self) -> None:
        #: How many test loops run in this process: 1 in the loop that owns the run, more
        #: in a loop that borrows it.
        self.depth = 0
        #: The environment pytest started with; inside a borrowing loop, the outer test's
        #: when that loop started.
        self.started: dict[str, str] | None = None
        #: The child keys and their values.
        self.child: dict[str, str] = {}
        #: What every test's environment carries from the run's: the child keys and
        #: Playwright's browsers folder.
        self.carried: dict[str, str] = {}
        #: The run's roots, by their real paths: its pytest temp root, its short
        #: directory and its uv cache.
        self.roots: tuple[str, ...] = ()
        #: The run's short directory, which holds every short directory the loop makes.
        self.short: str | None = None
        #: Where an isolated Python child puts its byte code.
        self.pycache: str | None = None
        #: Whether the run opted into the real supervisor, where a child's homes and temp
        #: directory may be the account's own.
        self.real_supervisor = False


_RUN = _Run()

#: The key a controller hands its xdist workers the run's uv cache under.
_UV_CACHE_KEY = "moxi_dev_uv_cache"

#: The temp directory's variables a child is given when it lacks them: `tempfile` reads
#: `TMPDIR`, then `TEMP` and `TMP`, on every system.
_TEMP_KEYS = ("TMPDIR", "TEMP", "TMP")

#: A module's home variable, which the fence moves.
_MODULE_HOME = re.compile(r"MOXI_[A-Z0-9]+_HOME")

#: `subprocess.Popen`'s own `__init__`, which the seam calls on.
_POPEN_INIT = subprocess.Popen.__init__
_POPEN_SIGNATURE = inspect.signature(_POPEN_INIT)


def started_env() -> dict[str, str]:
    """The environment pytest started with, before the run's or any test's fence: a
    copy. Inside a pytest run inside a test (pytester's in-process run), the outer
    test's environment when it started that run. Before the test loop (at collection)
    it is this process's environment, which is still the started one."""
    return dict(_RUN.started if _RUN.started is not None else os.environ)


def _name(key: str) -> str:
    """A variable's name as this system compares it: on Windows, in upper case."""
    return key.upper() if WINDOWS else key


def _value(env: Mapping[str, str], key: str) -> str | None:
    """`key`'s value in `env`, on Windows in whatever case `env` spells it; None when
    unset."""
    value = env.get(key)
    if value is not None or not WINDOWS:
        return value
    wanted = key.upper()
    for name, value in env.items():
        if name.upper() == wanted:
            return value
    return None


def _holds(env: Mapping[str, str], key: str) -> bool:
    return _value(env, key) is not None


def _put(env: dict[str, str], key: str, value: str) -> None:
    """Set `key` in `env`, dropping any other spelling of it on Windows."""
    for name in [name for name in env if _name(name) == _name(key)]:
        del env[name]
    env[key] = value


def _moved(key: str) -> bool:
    """Whether the fence moves the variable `key`: a home, the runtime or temp directory,
    `MOXI_HOME` or a module's home."""
    name = _name(key)
    return (name in HARNESS_HOMES or name in _TEMP_KEYS
            or name in ("XDG_RUNTIME_DIR", HOME_ENV) or bool(_MODULE_HOME.fullmatch(name))
            or (WINDOWS and name in WINDOWS_HOMES))


def _in_roots(path: str) -> bool:
    """Whether `path`, resolved, is one of the run's roots or inside one."""
    roots = (*_RUN.roots, *_GUARD.roots, *_SHORT_DIRS)
    real = os.path.realpath(path)
    if WINDOWS:
        return _under(ntpath.normcase(real), [ntpath.normcase(root) for root in roots])
    return _under(real, roots)


def _lax() -> bool:
    """Whether a child's homes and temp directory may name the account's own: a run that
    opted into the real supervisor, or a `live` test."""
    return _RUN.real_supervisor or (_GUARD.active and not _GUARD.network)


def _refusal(env: Mapping[str, str]) -> str | None:
    """Why the fence refuses a child `env`, or None: a uv folder outside the run's roots,
    byte code on with no prefix under them, or, outside the opt-in tiers, a variable the
    fence moves set to a path that exists outside them (one that names nothing on disk,
    such as `/nowhere`, passes)."""
    for key in UV_DIRS_ENV:
        value = _value(env, key)
        if value and not _in_roots(value):
            return f"a child's {key}={value}: outside the run's roots"
    if not _value(env, NO_BYTE_CODE_ENV):
        prefix = _value(env, PYCACHE_PREFIX_ENV)
        if not (prefix and _in_roots(prefix)):
            return (f"a child with byte code on and no {PYCACHE_PREFIX_ENV} under the "
                    "run's roots")
    if not _lax():
        for key, value in env.items():
            if value and _moved(key) and os.path.exists(value) and not _in_roots(value):
                return f"a child's {key}={value}: outside the run's roots"
    return None


def _child_env(given: Mapping[Any, Any]) -> dict[str, str]:
    """The environment the seam hands a child given `given`: each missing child key
    added, a missing temp directory and home added, then judged (`_refusal`)."""
    env = {os.fsdecode(key): os.fsdecode(value) for key, value in given.items()}
    # This process's environment: the run's, or the test's inside a fence.
    current_env = dict(os.environ)
    for key, value in _RUN.child.items():
        current = _value(env, key)
        # An empty uv variable reads as unset to uv; an empty byte-code one turns it on.
        if current is None or (not current and key != NO_BYTE_CODE_ENV):
            _put(env, key, value)
    for key in _TEMP_KEYS if WINDOWS else _TEMP_KEYS[:1]:
        if not _holds(env, key) and current_env.get(key):
            _put(env, key, current_env[key])
    if WINDOWS:
        own = _value(env, "USERPROFILE") or _value(env, "HOME")
        for key, rel in WINDOWS_HOMES.items():
            if not _holds(env, key):
                value = ((own if rel == "." else ntpath.join(own, *rel.split("/")))
                         if own else current_env.get(key))
                if value:
                    env[key] = value
    if not _holds(env, "HOME") and current_env.get("HOME"):
        env["HOME"] = current_env["HOME"]
    refusal = _refusal(env)
    if refusal:
        _refuse(refusal)
    return env


def _is_python(program: str) -> bool:
    """Whether `program` names a Python interpreter: the suite's own, or a file whose name
    starts with `python`."""
    if os.path.basename(program).lower().startswith("python"):
        return True
    suite = _suite_python()
    return bool(suite) and os.path.realpath(program) == suite


@functools.cache
def _suite_python() -> str:
    """The suite's interpreter, resolved once; empty when Python can't tell it."""
    return os.path.realpath(sys.executable) if sys.executable else ""


def _with_prefix(argv: Any) -> list[Any] | None:
    """`argv` with `-X pycache_prefix=<the run's byte-code folder>` after the interpreter,
    when it starts a Python interpreter isolated (`-I` or `-E` among its options) and
    gives neither `-B` nor a prefix of its own; else None. A prefix of its own outside
    the run's roots is refused."""
    if isinstance(argv, (str, bytes)) or not _RUN.pycache:
        return None
    try:
        items = list(argv)
        words = [os.fsdecode(item) for item in items]
    except TypeError:
        return None
    if not words or not _is_python(words[0]):
        return None
    isolated = no_byte_code = False
    prefix = None
    at = 1
    while at < len(words):
        word = words[at]
        if word in ("-X", "-W", "--check-hash-based-pycs"):
            option = words[at + 1] if at + 1 < len(words) else ""
            if word == "-X" and option.startswith("pycache_prefix="):
                prefix = option.partition("=")[2]
            at += 2
            continue
        if word.startswith("-X"):
            if word[2:].startswith("pycache_prefix="):
                prefix = word.partition("=")[2]
            at += 1
            continue
        if word.startswith("-W"):
            at += 1
            continue
        if word in ("-", "--") or not word.startswith("-") or word.startswith("--"):
            break
        flags = word[1:]
        for flag in flags:
            if flag in "cm":
                break
            isolated = isolated or flag in "IE"
            no_byte_code = no_byte_code or flag == "B"
        if "c" in flags or "m" in flags:
            break
        at += 1
    if prefix is not None:
        if prefix and not _in_roots(prefix):
            _refuse(f"a child's -X pycache_prefix={prefix}: outside the run's roots")
        return None
    if not isolated or no_byte_code:
        return None
    return [items[0], "-X", f"pycache_prefix={_RUN.pycache}", *items[1:]]


@functools.wraps(_POPEN_INIT)
def _seam_init(self: subprocess.Popen, *args: Any, **kwargs: Any) -> None:
    """The seam over `subprocess.Popen`, in place for the whole test loop (module doc,
    The run): a child given an environment gets what it lacks and is refused what points
    outside; an isolated Python child gets a byte-code prefix under the run's roots."""
    if _RUN.depth:
        bound = _POPEN_SIGNATURE.bind(self, *args, **kwargs)
        given = bound.arguments
        if given.get("env") is not None:
            given["env"] = _child_env(given["env"])
        if not given.get("shell"):
            argv = _with_prefix(given.get("args"))
            if argv is not None:
                given["args"] = argv
        args, kwargs = bound.args[1:], bound.kwargs
    _POPEN_INIT(self, *args, **kwargs)


def _browsers_dir(env: Mapping[str, str]) -> str:
    """The folder Playwright finds its browsers in under `env`: its own variable, else
    its per-system default under the home."""
    given = env.get(BROWSERS_ENV)
    if given:
        return given
    home = env.get("HOME") or os.path.expanduser("~")
    if WINDOWS:
        base = env.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
    elif sys.platform == "darwin":
        base = os.path.join(home, "Library", "Caches")
    else:
        base = env.get("XDG_CACHE_HOME") or os.path.join(home, ".cache")
    return os.path.join(base, "ms-playwright")


def _uv_cache(basetemp: Path) -> Path:
    """The run's one uv cache in `basetemp`, made."""
    cache = basetemp / UV_CACHE
    cache.mkdir(exist_ok=True)
    return cache


def _run_kept(started: Mapping[str, str], inputs: Iterable[str]) -> dict[str, str]:
    """The `MOXI_` names in `started` that the run-level clear keeps and the fence doesn't
    move: the kit's own, the start mark, the run's tag, the core's descriptors and the
    run's inputs. A home the clear keeps (`MOXI_HOME`, a module's) is the fence's to
    point."""
    cleared = set(cleared_names(started, inputs))
    return {key: value for key, value in started.items()
            if _name(key).startswith(MOXI_ENV_PREFIX) and key not in cleared
            and not _moved(key) and KEPT_LOCATOR.fullmatch(_name(key)) is None}


def _put_env(env: Mapping[str, str]) -> None:
    """Make this process's environment exactly `env`."""
    os.environ.clear()
    os.environ.update(env)


@contextlib.contextmanager
def _owned(config: pytest.Config) -> Iterator[None]:
    """The run, for the loop that owns it: the run's environment in place, the seam on,
    and at the end the started environment back and the run's short directory gone."""
    factory = getattr(config, "_tmp_path_factory", None)
    if factory is None:                 # pytest's tmp_path plugin is off: no run
        yield
        return
    basetemp = _spelled_long(Path(os.path.realpath(factory.getbasetemp())))
    started = dict(os.environ)
    tempdir = tempfile.tempdir
    short = _spelled_long(_make_test_short_dir(short_root()))
    try:
        home = basetemp / RUN_HOME
        home.mkdir(exist_ok=True)
        home = _spelled_long(home)
        runtime = short / "run"
        runtime.mkdir(mode=0o700)
        workerinput = getattr(config, "workerinput", None) or {}
        cache = Path(workerinput.get(_UV_CACHE_KEY) or _uv_cache(basetemp))
        uv_dir, pycache = basetemp / RUN_UV, basetemp / PYCACHE
        pycache.mkdir(exist_ok=True)
        child = {"UV_CACHE_DIR": str(cache),
                 "UV_PYTHON_INSTALL_DIR": str(uv_dir / "python"),
                 "UV_PYTHON_BIN_DIR": str(uv_dir / "python-bin"),
                 "UV_TOOL_DIR": str(uv_dir / "tools"),
                 "UV_TOOL_BIN_DIR": str(uv_dir / "tool-bin"),
                 UV_PYTHON_ENV: sys.executable, UV_DOWNLOADS_ENV: "never",
                 NO_BYTE_CODE_ENV: "1"}
        env = _fenced_env(started, home, runtime, short, _SESSION.get("modules") or _modules())
        env.update(_run_kept(started, run_inputs(config.pluginmanager.get_plugins())))
        run_temp = str(short)
        if _inside_marked_work(started):
            name = "TEMP" if WINDOWS else "TMPDIR"
            run_temp = started.get(name) or (started.get("TMP") if WINDOWS else None) \
                or run_temp
            for key in _TEMP_KEYS if WINDOWS else _TEMP_KEYS[:1]:
                if started.get(key):
                    env[key] = started[key]
        else:
            env["TMPDIR"] = run_temp
        env[FENCED_ENV] = str(short)
        _RUN.carried = {**child, BROWSERS_ENV: _browsers_dir(started)}
        env.update(_RUN.carried)
        _RUN.started, _RUN.child, _RUN.short = started, child, str(short)
        _RUN.roots = tuple(dict.fromkeys(os.path.realpath(path)
                                         for path in (basetemp, short, cache, run_temp)))
        _RUN.pycache = str(pycache)
        _RUN.real_supervisor = started.get(REAL_SUPERVISOR_ENV) == "1"
        _put_env(env)
        tempfile.tempdir = run_temp
        subprocess.Popen.__init__ = _seam_init          # type: ignore[method-assign]
        _RUN.depth = 1
        yield
    finally:
        _RUN.depth = 0
        subprocess.Popen.__init__ = _POPEN_INIT         # type: ignore[method-assign]
        _put_env(started)
        tempfile.tempdir = tempdir
        _RUN.__init__()
        shutil.rmtree(short, ignore_errors=True)


@contextlib.contextmanager
def _borrowed() -> Iterator[None]:
    """The run, for a loop inside the loop that owns it (pytester's in-process run): the
    kit's state saved and put back at the end; nothing made and nothing removed."""
    saved = (_GUARD.save(), _RUN.started, dict(os.environ), tempfile.tempdir)
    _RUN.started = dict(os.environ)
    _RUN.depth += 1
    try:
        yield
    finally:
        _RUN.depth -= 1
        guard, _RUN.started, env, tempfile.tempdir = saved
        _GUARD.restore(guard)
        if dict(os.environ) != env:
            _put_env(env)


@pytest.hookimpl(wrapper=True)
def pytest_runtestloop(session: pytest.Session) -> Iterator[None]:
    """Put the run in place for the test loop (module doc, The run). xdist's controller
    runs no test, so it puts nothing in place."""
    if session.config.pluginmanager.has_plugin("dsession"):
        return (yield)
    with _borrowed() if _RUN.depth else _owned(session.config):
        return (yield)


def _quiet_fsync(fd: Any) -> None:
    """The fsync seam's stand-in: refuses a closed descriptor, syncs nothing."""
    os.fstat(fd if isinstance(fd, int) else fd.fileno())


def _nothing_answers(address: str, port: int, timeout: float = 0.5) -> bool:
    """The port seam's stand-in: no connect, and nothing listens anywhere."""
    return False


def _quiet_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    """Put the port seam's stand-in in place of the unit plan's connect, where the core
    installed has one."""
    try:
        from moxi.units import _plan
    except ImportError:
        return
    if hasattr(_plan, "answers"):
        monkeypatch.setattr(_plan, "answers", _nothing_answers)


def _refuse_wmi() -> None:
    """Have `platform` make no WMI query in this process from now on (module doc, WMI):
    its query refuses, as it does where Python has no `_wmi`. `platform.platform()` and
    `win32_ver()` ask again on every call, so `moxi.paths.uname`'s fill alone can't keep
    them from it."""
    if not WINDOWS:
        return
    import platform

    if getattr(platform, "_wmi_query", None) is None:
        return

    def refused(*_args: object) -> object:
        raise OSError("not supported: the test kit refuses WMI queries")

    platform._wmi_query = refused


def run_inputs(plugins: Iterable[object]) -> frozenset[str]:
    """Every name the `plugins` declare in their `RUN_INPUT_ENV`; a plugin that declares
    none, or something other than names, adds nothing."""
    found: set[str] = set()
    for plugin in plugins:
        try:
            declared = getattr(plugin, RUN_INPUT_ATTR, ())
        except Exception:  # noqa: BLE001 -- a plugin object's own attribute lookup
            continue
        if isinstance(declared, (tuple, list, frozenset, set)):
            found.update(name for name in declared if isinstance(name, str))
    return frozenset(found)


def cleared_names(env: Mapping[str, str], inputs: Iterable[str] = (), *,
                  fold: bool | None = None) -> list[str]:
    """The names in `env` the run-level clear removes: every name under a harness's prefix
    (`AGENT_ENV_PREFIXES`), `AGENT_ENV_NAMES`, the built-in rows' home variables and marks,
    `MARKED_HARNESS_ENV` when a non-empty `HARNESS_MARKER_ENV` is present, and every
    `MOXI_` name the kit doesn't keep (`is_kept_moxi_name`) and no plugin lists among the
    run's `inputs`. With `fold` (None: `WINDOWS`) names match without case, as Windows
    reads them."""
    fold = WINDOWS if fold is None else fold

    def norm(name: str) -> str:
        return name.upper() if fold else name

    markers = {norm(name) for name in HARNESS_MARKER_ENV}
    marked = any(value and norm(name) in markers for name, value in env.items())
    names = {norm(name) for name in (*AGENT_ENV_NAMES, *HARNESS_ENV_NAMES)}
    if marked:
        names.update(norm(name) for name in MARKED_HARNESS_ENV)
    prefixes = tuple(norm(prefix) for prefix in AGENT_ENV_PREFIXES)
    kept = {norm(name) for name in inputs}
    found = []
    for name in env:
        key = norm(name)
        if key.startswith(prefixes) or key in names:
            found.append(name)
        elif (key.startswith(MOXI_ENV_PREFIX) and key not in kept
              and not is_kept_moxi_name(key)):
            found.append(name)
    return found


def clear_run_env(config: pytest.Config) -> list[str]:
    """Remove from this process's environment every name `cleared_names` gives, keeping
    the inputs the plugins pytest has registered declare; the names removed. In a run
    inside a run's loop (pytester's in-process run) a home the outer fence points is
    the fence's, not a session's, and stays."""
    inputs = run_inputs(config.pluginmanager.get_plugins())
    names = [name for name in cleared_names(os.environ, inputs)
             if not (_RUN.depth and _moved(name))]
    for name in names:
        del os.environ[name]
    return names


def name_run() -> str:
    """Name this process's pytest run for the core's agent test: set `RUN_PID_ENV` to
    this process's pid, over any value it inherited, and return it."""
    os.environ[RUN_PID_ENV] = pid = str(os.getpid())
    return pid


def pytest_configure(config: pytest.Config) -> None:
    # First, before anything reads the environment, and before xdist starts a worker:
    # publish the run's real places, so every fixture, worker and child this run
    # starts inherits them through any environment copy. A run whose start already
    # published them keeps that set; a worker retains its controller's.
    publish_real_places()
    # Then every fixture, worker and child this run starts inherits the cleared
    # environment, and the run's name. A worker keeps its controller's.
    clear_run_env(config)
    if not hasattr(config, "workerinput") and not _RUN.depth:
        name_run()
    _refuse_wmi()
    for name, line in MARKERS.items():
        config.addinivalue_line("markers", f"{name}: {line}")
    config.addinivalue_line("markers", f"{LIFTED}: set by the kit on a tier test this "
                                       "run puts back; not for tests to use")
    config.stash[_TEMP_RUN] = run = _TempRun.start(config)
    config.pluginmanager.register(run, "moxi-dev-temp")
    # Per run, from the environment this pytest started with; a pytest run inside a
    # fenced test sees the fenced one, so the outer run's selection never reaches it.
    config.stash[_SELECTION] = selection(os.environ)
    # The last of the selection: the timed split, then the part, in one hook.
    config.pluginmanager.register(_LastSelection(), "moxi-dev-last-selection")
    config.pluginmanager.register(_ShardCount(), "moxi-dev-shard-count")
    asked = idle(os.environ)
    if asked is not None:
        config.stash[_GATE] = gate = _Gate(config, asked)
        config.pluginmanager.register(gate, "moxi-dev-gate")
    if not hasattr(config, "workerinput"):          # an xdist worker reports to the main
        config.pluginmanager.register(_Durations(config), "moxi-dev-durations")
    # Read once, from the environment this process started with: a pytest run inside a
    # test (pytester's in-process run) already sees the fenced one.
    _SESSION.setdefault("live", os.environ.get(LIVE_ENV) == "1")
    _SESSION.setdefault("timed_slack", _timed_slack(os.environ))
    _SESSION.setdefault("modules", _modules())
    arm_stacks(os.environ)
    if not hasattr(config, "workerinput"):
        watch_parent(os.environ)
    _install()


def pytest_unconfigure(config: pytest.Config) -> None:
    # The run ends: it gets back the byte-code switch it had before its first fence. A
    # pytest run inside a fenced test (pytester's in-process run) ends inside the outer
    # test's fence, so the switch stays off for the outer run.
    if not _GUARD.active and "run" in _BYTECODE:
        sys.dont_write_bytecode = _BYTECODE.pop("run")


# This process's armed dump (`arm_stacks`): the thread that writes it.
_STACKS: list[threading.Thread] = []


def arm_stacks(env: Mapping[str, str]) -> Path | None:
    """Have this process write every thread's stack at the time `env` names (module doc,
    Stacks), into a file of its own; the file, or None when `env` names no directory or
    time, the time has passed, the file can't be made, or this process is already armed."""
    where = env.get(STACKS_ENV, "").strip()
    try:
        at = float(env.get(STACKS_AT_ENV, ""))
    except ValueError:
        return None
    if not where or _STACKS or not math.isfinite(at) or at - time.time() <= 0:
        return None
    name = env.get("PYTEST_XDIST_WORKER") or "main"
    path = Path(where) / f"{name}-{os.getpid()}.txt"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Held open, not closed by a `with`: the thread writes to it at the time.
        fh = open(path, "w", encoding="utf-8")
    except OSError:
        return None
    thread = threading.Thread(target=_write_stacks, args=(fh, at), daemon=True,
                              name="moxi-dev-stacks")
    _STACKS.append(thread)
    thread.start()
    return path


def _write_stacks(fh: Any, at: float) -> None:
    """Wait for `at`, then write every thread's stack to `fh`. Called from a Python
    thread, `faulthandler.dump_traceback` holds the GIL while it reads the frames, so no
    other thread changes them under it (module doc, Stacks)."""
    while (left_s := at - _time()) > 0:
        _sleep(min(left_s, 1.0))
    try:
        faulthandler.dump_traceback(file=fh, all_threads=True)
        fh.flush()
    except (OSError, ValueError):                   # the file was closed under us
        pass


# The thread watching this run's parent, once one is (`watch_parent`).
_WATCHER: list[threading.Thread] = []


def watch_parent(env: Mapping[str, str]) -> threading.Thread | None:
    """Have this run end, with every process under it, once the process `env` names in
    `MOXI_TEST_PARENT_PID` has ended (module doc, Stacks): the watching thread, or None
    when `env` names none or this process already watches. A parent already gone ends
    the run at once."""
    from moxi import proc

    try:
        pid = int(env.get(PARENT_PID_ENV, ""))
    except ValueError:
        return None
    if _WATCHER:
        return None
    parent = proc.identity(pid)

    def watch() -> None:
        while parent is not None and _alive(parent):
            _sleep(PARENT_POLL_S)
        _end_this_run(pid)

    thread = threading.Thread(target=watch, name="moxi-dev-parent", daemon=True)
    _WATCHER.append(thread)
    thread.start()
    return thread


def _end_this_run(parent_pid: int) -> None:
    """End every process under this one, SIGTERM (TerminateProcess on Windows) and
    `PARENT_GRACE_S` later SIGKILL; then, on Linux and macOS, this process's group when it
    leads one, which takes the processes that left the tree but not the group; then this
    process."""
    import psutil

    with contextlib.suppress(OSError, ValueError):
        print(f"moxi-dev: the process that started this run ({parent_pid}) is gone, so "
              f"the run ends with every process under it", file=sys.__stderr__, flush=True)
    try:
        under = psutil.Process().children(recursive=True)
    except psutil.Error:
        under = []
    for one in under:
        with contextlib.suppress(psutil.Error):
            one.terminate()
    _, left = psutil.wait_procs(under, timeout=PARENT_GRACE_S)
    for one in left:
        with contextlib.suppress(psutil.Error):
            one.kill()
    if not WINDOWS and os.getpgrp() == os.getpid():
        import signal

        with contextlib.suppress(OSError):
            os.killpg(os.getpid(), signal.SIGKILL)
    os._exit(1)


def _timed_slack(env: Mapping[str, str]) -> float:
    """The factor `env` sets for timed bounds: 1.0 when unset; a value that is not a
    finite number of at least 1 stops the run."""
    raw = env.get(TIMED_SLACK_ENV, "").strip()
    if not raw:
        return 1.0
    try:
        factor = float(raw)
    except ValueError:
        factor = math.nan
    if not math.isfinite(factor) or factor < 1:
        raise pytest.UsageError(f"{TIMED_SLACK_ENV} is a finite number of at least 1, or "
                                f"unset; it is {raw!r}")
    return factor


def timed_slack() -> float:
    """What every upper bound on a wall-clock measurement in a `timed` test is multiplied
    by: `MOXI_TEST_TIMED_SLACK` as this run started with it, 1.0 when unset (module doc,
    Timed tests)."""
    return _SESSION.get("timed_slack", 1.0)


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("live") and not _SESSION.get("live"):
        pytest.skip(f"a live test runs only with {LIVE_ENV}=1")


# --- selection -------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Selection:
    """What a run puts back past the package's `-m`, and what it keeps (module doc)."""

    all_tiers: bool = False
    changed: tuple[str, ...] = ()
    findings: frozenset[str] = frozenset()
    timed: str = ""                     # "", "hold" or "only"
    left_out: frozenset[str] = frozenset()   # tiers never put back
    shard: tuple[int, int] | None = None      # one-based k, power-of-two n
    part: tuple[int, int] | None = None       # one-based k, any n

    def lifts(self, item: pytest.Item) -> bool:
        """Whether this run puts `item` back: a `browser`, `slow` or `build` test, never
        a `live` one or one of a tier left out, that every tier, a changed path or a
        finding asks for."""
        if any(item.get_closest_marker(tier) for tier in ("live", *self.left_out)):
            return False
        if not any(item.get_closest_marker(tier) for tier in LIFTABLE):
            return False
        if self.all_tiers or (self.findings and findings_of(item) & self.findings):
            return True
        return any(touches_match(glob, path)
                   for mark in item.iter_markers("touches") for glob in mark.args
                   if isinstance(glob, str) for path in self.changed)


_SELECTION = pytest.StashKey[Selection]()


def selection(env: Mapping[str, str]) -> Selection:
    """The selection the environment asks for; `pytest.UsageError` for a bad value."""
    tiers = env.get(TIERS_ENV, "").strip()
    if tiers not in ("", "all"):
        raise pytest.UsageError(f"{TIERS_ENV} is 'all' or unset; it is {tiers!r}")
    changed: tuple[str, ...] = ()
    where = env.get(CHANGED_ENV, "")
    if where:
        try:
            text = Path(where).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise pytest.UsageError(f"{CHANGED_ENV}: can't read {where} ({exc})") from exc
        changed = tuple(path for path in text.split("\0") if path)
    names = [name.strip() for name in env.get(FINDING_ENV, "").split(",")]
    names = [name for name in names if name]
    bad = [name for name in names if not FINDING_NAME.fullmatch(name)]
    if bad:
        raise pytest.UsageError(f"{FINDING_ENV} names findings as L<n>, comma-separated; "
                                f"{', '.join(map(repr, bad))} is not one")
    timed = env.get(TIMED_ENV, "").strip()
    if timed not in ("", *TIMED_MODES):
        raise pytest.UsageError(f"{TIMED_ENV} is {' or '.join(map(repr, TIMED_MODES))} or "
                                f"unset; it is {timed!r}")
    left_out = [tier.strip() for tier in env.get(LEAVE_OUT_ENV, "").split(",")]
    left_out = [tier for tier in left_out if tier]
    bad = [tier for tier in left_out if tier not in LIFTABLE]
    if bad:
        raise pytest.UsageError(f"{LEAVE_OUT_ENV} names tiers of {', '.join(LIFTABLE)}, "
                                f"comma-separated; {', '.join(map(repr, bad))} is not one")
    shard = _shard(env.get(SHARD_ENV, "").strip())
    part = _part(env.get(PART_ENV, "").strip())
    return Selection(all_tiers=tiers == "all", changed=changed, findings=frozenset(names),
                     timed=timed, left_out=frozenset(left_out), shard=shard, part=part)


def _shard(raw: str) -> tuple[int, int] | None:
    """The one-based shard in `raw`; a bad value is a pytest usage error."""
    if not raw:
        return None
    try:
        k_text, n_text = raw.split("/", 1)
        k, n = int(k_text), int(n_text)
    except (TypeError, ValueError):
        k = n = 0
    if n < 1 or n & (n - 1) or not 1 <= k <= n:
        raise pytest.UsageError(
            f"{SHARD_ENV} is k/n with n a power of two and k from 1 to n; it is {raw!r}")
    return k, n


def _part(raw: str) -> tuple[int, int] | None:
    """The one-based part in `raw`; a bad value is a pytest usage error."""
    if not raw:
        return None
    found = re.fullmatch(r"([0-9]+)/([0-9]+)", raw)
    k, n = (int(found.group(1)), int(found.group(2))) if found else (0, 0)
    if not 1 <= k <= n:
        raise pytest.UsageError(
            f"{PART_ENV} is k/n with n of 1 or more and k from 1 to n; it is {raw!r}")
    return k, n


def findings_of(item: pytest.Item) -> set[str]:
    """The findings `item`'s `finding` marks name."""
    return {arg for mark in item.iter_markers("finding") for arg in mark.args
            if isinstance(arg, str)}


_ARMING_FIXTURE = "_moxi_dev_fence"


def _fixture_dependencies(item: pytest.Item, name: str) -> set[str]:
    """Every fixture `name` needs, directly or through another fixture."""
    definitions = getattr(item, "_fixtureinfo").name2fixturedefs
    found: set[str] = set()
    pending = [name]
    while pending:
        current = pending.pop()
        fixturedefs = definitions.get(current) or ()
        if not fixturedefs:
            continue
        for dependency in fixturedefs[-1].argnames:
            if dependency not in found:
                found.add(dependency)
                pending.append(dependency)
    return found


def _order_arming_fixture(item: pytest.Item) -> None:
    """Put the arming fixture before each function fixture it does not depend on."""
    names = item.fixturenames
    if _ARMING_FIXTURE not in names:
        return
    dependencies = _fixture_dependencies(item, _ARMING_FIXTURE)
    names.remove(_ARMING_FIXTURE)
    definitions = getattr(item, "_fixtureinfo").name2fixturedefs
    position = len(names)
    for at, name in enumerate(names):
        fixturedefs = definitions.get(name) or ()
        if name not in dependencies and fixturedefs and fixturedefs[-1].scope == "function":
            position = at
            break
    names.insert(position, _ARMING_FIXTURE)


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Keep only a finding's tests when one is asked for, and put back the tier tests the
    run asks for, before pytest's own `-m` deselects (module doc, Selection)."""
    for item in items:
        _order_arming_fixture(item)
    chosen = config.stash.get(_SELECTION, None)
    if chosen is None:
        return
    bad = [f"{item.nodeid}: {glob!r}" for item in items
           for mark in item.iter_markers("touches") for glob in mark.args
           if not (isinstance(glob, str)
                   and glob.strip().strip("/").startswith(TOUCHES_ROOT))]
    if bad:
        # A glob relative to the package would never match a changed path, and its test
        # would quietly run only under every tier.
        raise pytest.UsageError(
            f"a touches glob is a path from the repository's root, under {TOUCHES_ROOT} "
            f"(such as '{TOUCHES_ROOT}<package>/src/**'); these are not: " + "; ".join(bad))
    if chosen.findings:
        keep = [item for item in items if findings_of(item) & chosen.findings]
        dropped = [item for item in items if not findings_of(item) & chosen.findings]
        if dropped:
            config.hook.pytest_deselected(items=dropped)
            items[:] = keep
    if chosen.part is not None:
        # The tests of a tier left out: the receipt's omissions, the same in each part.
        config.stash[_OMITTED] = {tier: sum(1 for item in items
                                            if item.get_closest_marker(tier))
                                  for tier in sorted(chosen.left_out)}
    if chosen.shard is not None:
        k, n = chosen.shard
        keep = [item for item in items
                if int.from_bytes(hashlib.sha256(item.nodeid.encode()).digest(), "big") % n
                == k - 1]
        kept_ids = {id(item) for item in keep}
        dropped = [item for item in items if id(item) not in kept_ids]
        if dropped:
            config.hook.pytest_deselected(items=dropped)
            items[:] = keep
    lifted = False
    for item in items:
        if chosen.lifts(item):
            item.add_marker(getattr(pytest.mark, LIFTED))
            lifted = True
    if lifted and config.option.markexpr:
        config.option.markexpr = f"({config.option.markexpr}) or {LIFTED}"


_HELD = pytest.StashKey[list[str]]()
_SHARD_KEY = "moxi_dev_shard_selected"
_SHARD_SELECTED = pytest.StashKey[int]()
#: The key an xdist worker hands its part's collection to the controller under.
_PART_KEY = "moxi_dev_part_collection"
_PART_FOUND = pytest.StashKey[dict[str, Any]]()
_OMITTED = pytest.StashKey[dict[str, int]]()


def collection_digest(ids: Sequence[str]) -> str:
    """The SHA-256, in hex, of the UTF-8 JSON array of `ids` in their order, with no
    space between its items: a part's digest of its collection before the cut."""
    text = json.dumps(list(ids), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _LastSelection:
    """The last of the selection (module doc, Selection): the timed tests held back or
    kept alone, then the part cut from what that leaves. Both are made in this one hook,
    in that order, so no order of registration or of other plugins can put the cut
    before the hold."""

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config: pytest.Config,
                                      items: list[pytest.Item]) -> None:
        # trylast: after the kit's own selection and after pytest's -m and -k, so what is
        # held is what this run would otherwise have run, and the parts split what it runs.
        _split_timed(config, items)
        _cut_part(config, items)


def _split_timed(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Hold the `timed` tests back, or keep only them, in `items` (module doc,
    Selection)."""
    chosen = config.stash.get(_SELECTION, None)
    if chosen is None or not chosen.timed:
        return
    timed = [item for item in items if item.get_closest_marker(TIMED)]
    rest = [item for item in items if not item.get_closest_marker(TIMED)]
    keep, dropped = (rest, timed) if chosen.timed == "hold" else (timed, rest)
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = keep
    if chosen.timed == "hold":
        held = [item.nodeid for item in timed]
        config.stash[_HELD] = held
        if hasattr(config, "workeroutput"):
            config.workeroutput[_HELD_KEY] = held


def _early_part_write(path: Path, found: Mapping[str, object]) -> None:
    """Write a part's entry into the durations file at `path` before its tests run. A
    write the system refuses passes in silence: xdist's workers replace the same file at
    once, which Windows can refuse, another worker's write says the same, and the run's
    end writes the entry whole."""
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part.write_text(json.dumps({"format": 1, "part": {**found, "ran": None,
                                                         "agree": True}},
                                   sort_keys=True) + "\n", encoding="utf-8")
        os.replace(part, path)
    except OSError:
        with contextlib.suppress(OSError):
            part.unlink()


def _cut_part(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Keep one part of what the rest of the selection, the timed split the last of it,
    left in `items` (module doc, Selection); the part's collection, `collected`,
    `digest` and `selected`, leaves the held tests out, the same in every part."""
    chosen = config.stash.get(_SELECTION, None)
    if chosen is None or chosen.part is None:
        return
    k, n = chosen.part
    keep = items[k - 1::n]
    found = {"part": f"{k}/{n}", "collected": len(items),
             "digest": collection_digest([item.nodeid for item in items]),
             "selected": len(keep), "omitted": dict(config.stash.get(_OMITTED, {}))}
    config.stash[_PART_FOUND] = found
    if hasattr(config, "workeroutput"):
        config.workeroutput[_PART_KEY] = found
    given = os.environ.get(DURATIONS_ENV)
    if given:
        # Written at once, so a run ended at its bound still says what it collected;
        # each xdist worker writes the same, and the run's end writes the whole file.
        _early_part_write(Path(given), found)
    kept_ids = {id(item) for item in keep}
    dropped = [item for item in items if id(item) not in kept_ids]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = keep


class _ShardCount:
    """Counts the tests a shard runs, once every selection (the kit's, `-m`, `-k`, the
    timed hold) is made, and writes the count into the run's durations file at once, so a
    run ended at its bound still says how many tests it held."""

    @pytest.hookimpl(wrapper=True)
    def pytest_collection_modifyitems(self, config: pytest.Config,
                                      items: list[pytest.Item]) -> Any:
        result = yield
        chosen = config.stash.get(_SELECTION, None)
        if chosen is None or chosen.shard is None:
            return result
        config.stash[_SHARD_SELECTED] = len(items)
        if hasattr(config, "workeroutput"):
            config.workeroutput[_SHARD_KEY] = len(items)
        given = os.environ.get(DURATIONS_ENV)
        if given:
            # Each xdist worker writes the same count; the run's end writes the whole file.
            path = Path(given)
            k, n = chosen.shard
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(f"{path.name}.{os.getpid()}.part")
            part.write_text(json.dumps({"format": 1, "selected": len(items),
                                        "shard": f"{k}/{n}"}, sort_keys=True) + "\n",
                            encoding="utf-8")
            os.replace(part, path)
        return result


# --- durations -------------------------------------------------------------------------

class _Durations:
    """Collect phase durations and keep an incremental report until the final file."""

    def __init__(self, config: pytest.Config) -> None:
        self.config = config
        self.tests: dict[str, dict[str, Any]] = {}
        self.held: set[str] = set()
        self.journal: Any = None
        self.journal_path: Path | None = None
        self.selected: int | None = None
        #: Each xdist worker's part collection, as it handed it over.
        self.parts: list[dict[str, Any]] = []
        #: The tests whose run ended (a teardown reported), each once.
        self.ended: set[str] = set()

    def pytest_sessionstart(self, session: pytest.Session) -> None:
        """Start the controller's journal before a test can report."""
        path = self.path()
        if path is None or hasattr(self.config, "workerinput"):
            return
        run = f"{os.getpid()}-{uuid.uuid4().hex[:12]}"
        journal = durations_journal(path, run=run)
        journal.parent.mkdir(parents=True, exist_ok=True)
        self.journal_path = journal
        self.journal = journal.open("w", encoding="utf-8", newline="\n")

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node: Any, error: Any) -> None:
        """An xdist worker is done: keep the tests it held back."""
        output = getattr(node, "workeroutput", None) or {}
        self.held.update(output.get(_HELD_KEY) or ())
        selected = output.get(_SHARD_KEY)
        if isinstance(selected, int):
            self.selected = selected if self.selected is None else max(self.selected, selected)
        found = output.get(_PART_KEY)
        if isinstance(found, dict):
            self.parts.append(found)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "teardown":
            # A rerun reports its phases again: the set counts the test once.
            self.ended.add(report.nodeid)
        entry = self.tests.setdefault(report.nodeid, {})
        entry[report.when] = round(entry.get(report.when, 0.0) + report.duration, 6)
        if LIFTED in report.keywords:
            entry["lifted"] = [tier for tier in LIFTABLE if tier in report.keywords]
        if report.failed:
            entry["outcome"] = "failed"
        elif report.skipped and entry.get("outcome") != "failed":
            entry["outcome"] = "skipped"
        else:
            entry.setdefault("outcome", "passed")
        timed = getattr(report, _TIMED_REPORT, None)
        if timed is not None:
            entry["timed"] = timed
        elif report.when == "teardown" and report.failed and "timed" in entry:
            # A teardown that failed fails the test, whatever its window read.
            entry["timed"] = {**entry["timed"], "outcome": "failed",
                              "failure": entry["timed"]["failure"] or report.longreprtext}
        if self.journal is not None:
            record = {"nodeid": report.nodeid, "phase": report.when,
                      "outcome": report.outcome,
                      "elapsed_s": round(report.duration, 6),
                      "failure": report.longreprtext if report.failed else ""}
            self.journal.write(json.dumps(record, sort_keys=True) + "\n")
            self.journal.flush()

    def part_found(self) -> dict[str, Any] | None:
        """The part's collection (module doc, Selection): this process's own, or under
        xdist every worker's, which must all be the same (`agree`), with `ran`, the tests
        whose run ended, each counted once; None when no process collected."""
        seen = self.parts or ([self.config.stash[_PART_FOUND]]
                              if _PART_FOUND in self.config.stash else [])
        if not seen:
            return None
        agree = all(one == seen[0] for one in seen)
        return {**seen[0], "ran": len(self.ended), "agree": agree}

    def path(self) -> Path | None:
        given = os.environ.get(DURATIONS_ENV)
        if given:
            return Path(given)
        cache = getattr(self.config, "cache", None)
        return cache.mkdir("moxi-dev") / "durations.json" if cache is not None else None

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if hasattr(self.config, "workerinput"):
            return
        path = self.path()
        if path is None:
            return
        if self.journal is not None:
            self.journal.close()
            self.journal = None
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        body: dict[str, Any] = {"format": 1, "tests": self.tests}
        chosen = self.config.stash.get(_SELECTION, None)
        if chosen is not None and chosen.shard is not None:
            k, n = chosen.shard
            body["shard"] = f"{k}/{n}"
            body["selected"] = (self.selected if self.selected is not None
                                else self.config.stash.get(_SHARD_SELECTED, 0))
        if chosen is not None and chosen.timed == "hold":
            body["held"] = sorted(self.held | set(self.config.stash.get(_HELD, [])))
        if chosen is not None and chosen.part is not None:
            found = self.part_found()
            if found is not None:
                body["part"] = found
        gate = self.config.stash.get(_GATE, None)
        if gate is not None:
            body["gate"] = gate.summary()
        run = self.config.stash.get(_TEMP_RUN, None)
        if run is not None:
            body["temp"] = run.choice.as_dict()
        part.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8")
        os.replace(part, path)
        if self.journal_path is not None:
            self.journal_path.unlink(missing_ok=True)
            self.journal_path = None


# --- temp files ------------------------------------------------------------------------

#: The key a controller hands its temp choice to its xdist workers under.
_TEMP_KEY = "moxi_dev_temp"
_TMP_PATH = pytest.StashKey[Path]()
_FAILED = pytest.StashKey[bool]()


def _inside_marked_work(env: Mapping[str, str]) -> bool:
    """Whether the process temp is inside a folder with a regular work marker."""
    name = "TEMP" if WINDOWS else "TMPDIR"
    value = env.get(name) or (env.get("TMP") if WINDOWS else None)
    if not value:
        return False
    current = Path(os.path.realpath(value))
    while True:
        try:
            if stat.S_ISREG(os.lstat(current / "moxi-work.marker").st_mode):
                return True
        except OSError:
            pass
        parent = current.parent
        if parent == current:
            return False
        current = parent


def _workers(config: pytest.Config) -> int:
    """The run's xdist worker count, 1 without workers."""
    count = getattr(config.option, "numprocesses", None)
    if isinstance(count, int) and count > 0:
        return count
    if count in ("auto", "logical"):
        return os.cpu_count() or 1
    return 1


def _memory_header(held: proc.HeldCap | None) -> str | None:
    """The one pytest header line naming the run cap `held`, if it is one. Inside a job
    scope whose figure is the smaller, the line says the job scope bounds the run."""
    if held is None or held.kind != "run":
        return None
    figures = [f"max {held.max_mib} MiB"]
    if held.high_mib is not None:
        figures.append(f"high {held.high_mib} MiB")
    where = held.unit or held.where
    line = f"moxi-dev memory: {held.backend} {where} ({', '.join(figures)})"
    if held.above is not None:
        above = held.above
        line += f", inside {above.unit or above.where} ({above.max_mib} MiB)"
        if above.kind == "job" and above.max_mib < held.max_mib:
            line += ("; the job scope's smaller figure bounds this run, and its kernel "
                     "kill may take the agent")
    return line


#: The names pytest's console scripts are installed under.
PYTEST_SCRIPTS = ("py.test", "pytest")
#: Python's options that take the next word as their value.
_VALUE_OPTIONS = ("W", "X")


def started_as_pytest(orig_argv: Sequence[str]) -> bool:
    """Whether the interpreter's own command line, `orig_argv`, started pytest itself:
    `python [options] -m pytest`, or a pytest console script (its path, with or without
    `.exe`). Anything else, `-c` and a program that calls `pytest.main`, reads False."""
    words = list(orig_argv[1:])
    while words:
        word = words.pop(0)
        if word == "--" or not word.startswith("-") or word == "-":
            if word == "--":
                word = words.pop(0) if words else ""
            name = PurePath(word.replace("\\", "/")).name.lower().removesuffix(".exe")
            return name in PYTEST_SCRIPTS
        if word.startswith("--"):
            if word == "--check-hash-based-pycs" and words:
                words.pop(0)
            continue
        letters = word[1:]
        for position, letter in enumerate(letters):
            rest = letters[position + 1:]
            if letter in _VALUE_OPTIONS:
                if not rest and words:
                    words.pop(0)
                break
            if letter == "c":
                return False
            if letter == "m":
                module = rest or (words[0] if words else "")
                return module == "pytest"
    return False


_MEMORY_LINE = pytest.StashKey[str]()


@pytest.hookimpl(tryfirst=True)
def pytest_cmdline_main(config: pytest.Config) -> int | None:
    """Re-run a top-level controller under its configured run cap before configure."""
    if hasattr(config, "workerinput"):
        return None
    held = proc.capped_here()
    line = _memory_header(held)
    if line is not None:
        config.stash[_MEMORY_LINE] = line
    if not temp.top_level(os.environ):
        return None
    policy = scope.read_policy()
    if held is not None and held.kind == "run":
        return None
    if not policy.tests:
        if policy.required:
            print("moxi-dev memory: this machine requires a memory cap "
                  "(memory_cap.required); set memory_cap.tests = true",
                  file=sys.stderr, flush=True)
            return 2
        return None
    try:
        found = scope.figures(os.environ, _workers(config))
    except scope.ScopeError as exc:
        print(f"moxi-dev memory: {exc}", file=sys.stderr, flush=True)
        return 2
    if found is None:
        if policy.required:
            print("moxi-dev memory: this machine requires a memory cap "
                  f"(memory_cap.required); {scope.MEMORY_MAX_ENV}=none is not allowed",
                  file=sys.stderr, flush=True)
            return 2
        return None
    if not started_as_pytest(sys.orig_argv):
        config.stash[_MEMORY_LINE] = (
            "moxi-dev memory: not capped; pytest was called in-process by another "
            "program, so it was not re-run under its cap")
        return None
    try:
        plan = proc.cap_plan(scope.core_cap(found, name="test", held=held), os.environ)
        child = proc.spawn([sys.executable, *sys.orig_argv[1:]], lifeline="watch",
                           env=os.environ, cwd=Path.cwd(), cap=plan)
    except (OSError, ValueError) as exc:
        print(f"moxi-dev memory: {exc}", file=sys.stderr, flush=True)
        return 2
    if isinstance(child, int):
        print("moxi-dev memory: the capped pytest start returned no child",
              file=sys.stderr, flush=True)
        return 2
    code = scope.follow(child, plan, found, kind="test")
    return 128 - code if code < 0 else code


class _TempRun:
    """Where one pytest process keeps its temp, and its cleanup (module doc, Temp
    files)."""

    def __init__(self, config: pytest.Config, choice: temp.Choice,
                 swept: temp.Swept | None) -> None:
        self.config = config
        self.choice = choice
        self.swept = swept
        self.process_dir: temp.Held | None = None
        self.browser_dir: temp.Held | None = None
        self.basetemp: temp.Held | None = None
        self.started_env: dict[str, str] = {}

    @classmethod
    def start(cls, config: pytest.Config) -> _TempRun:
        """Choose (a top-level controller), take the controller's choice (a worker) or
        leave it all to the outer run (a nested run); then make the process dir."""
        started_env = dict(os.environ)
        workerinput = getattr(config, "workerinput", None)
        swept = None
        if workerinput is not None:
            data = workerinput.get(_TEMP_KEY)
            choice = (temp.Choice.from_dict(data) if data
                      else temp.nested(tempfile.gettempdir()))
        elif not temp.top_level(os.environ):
            outer = _GUARD.short if _GUARD.active and _GUARD.short \
                else temp.outer_short_dir(os.environ)
            choice = temp.nested(outer or tempfile.gettempdir())
        else:
            basetemp = config.option.basetemp
            if not basetemp:
                swept = temp.sweep(own_root=temp.given_root(os.environ))
            try:
                choice = temp.choose(os.environ, basetemp=str(basetemp) if basetemp else None,
                                     workers=_workers(config))
            except temp.TempError as exc:
                raise pytest.UsageError(str(exc)) from exc
            temp.put_root(choice, os.environ)
        run = cls(config, choice, swept)
        run.started_env = started_env
        if not choice.is_nested:
            run.process_dir = temp.make_process_dir(choice.short_root)
            _SHORT["root"] = str(run.process_dir.path)
        elif not _GUARD.active:
            _SHORT["root"] = choice.short_root
        return run

    @pytest.hookimpl(optionalhook=True)
    def pytest_configure_node(self, node: Any) -> None:
        """An xdist worker starts: hand it the whole choice, and the run's one uv cache,
        which this controller makes in its own temp root (module doc, The run)."""
        node.workerinput[_TEMP_KEY] = self.choice.as_dict()
        factory = getattr(self.config, "_tmp_path_factory", None)
        if factory is not None:
            basetemp = _spelled_long(Path(os.path.realpath(factory.getbasetemp())))
            node.workerinput[_UV_CACHE_KEY] = str(_uv_cache(basetemp))

    @pytest.hookimpl(tryfirst=True)
    def pytest_sessionstart(self, session: pytest.Session) -> None:
        """Record the basetemp (a worker's own, under xdist) when it is in memory."""
        factory = getattr(self.config, "_tmp_path_factory", None)
        if not self.choice.is_in_memory or factory is None:
            return
        try:
            self.basetemp = temp.hold(factory.getbasetemp())
        except temp.TempError as exc:
            raise pytest.UsageError(str(exc)) from exc

    def pytest_report_header(self, config: pytest.Config) -> list[str]:
        lines = [f"moxi-dev temp: {self.choice.header()}"]
        memory = config.stash.get(_MEMORY_LINE, None)
        if memory is not None:
            lines.insert(0, memory)
        removed = self.swept.line() if self.swept is not None else None
        if removed:
            lines.append(f"moxi-dev temp: {removed}")
        return lines

    def _browser_temp_dir(self) -> Path:
        """The owned directory Playwright's driver inherits from this process."""
        if self.choice.mode != temp.RAM:
            assert self.process_dir is not None
            path = self.process_dir.path
        else:
            if self.browser_dir is None:
                self.browser_dir = temp.make_process_dir(temp.disk_short_root())
            path = self.browser_dir.path
        browser_root = os.path.realpath(path)
        _RUN.roots = tuple(dict.fromkeys((*_RUN.roots, browser_root)))
        return path

    @pytest.hookimpl(wrapper=True)
    def pytest_fixture_setup(self, fixturedef: Any,
                             request: pytest.FixtureRequest) -> Iterator[Any]:
        """Give only `ui_browser`'s setup an owned temp directory.

        The driver and browser inherit the temporary environment at their spawn. A
        marked remote run keeps the browser temp and removes it with the run.
        """
        if self.choice.is_nested or fixturedef.argname != "ui_browser" \
                or _inside_marked_work(self.started_env):
            return (yield)
        tempfile.gettempdir()          # fill the process's cache before the environment moves
        before_temp = os.environ.get("TEMP") if WINDOWS else None
        before_tmp = os.environ.get("TMP") if WINDOWS else None
        before_tmpdir = os.environ.get("TMPDIR") if not WINDOWS else None
        browser_temp = str(self._browser_temp_dir())
        try:
            if WINDOWS:
                os.environ["TEMP"] = os.environ["TMP"] = browser_temp
            else:
                os.environ["TMPDIR"] = browser_temp
            return (yield)
        finally:
            if WINDOWS:
                if before_temp is None:
                    os.environ.pop("TEMP", None)
                else:
                    os.environ["TEMP"] = before_temp
                if before_tmp is None:
                    os.environ.pop("TMP", None)
                else:
                    os.environ["TMP"] = before_tmp
            elif before_tmpdir is None:
                os.environ.pop("TMPDIR", None)
            else:
                os.environ["TMPDIR"] = before_tmpdir

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> Iterator[None]:
        try:
            return (yield)
        finally:
            path = (getattr(item, "funcargs", None) or {}).get("tmp_path")
            if self.choice.is_in_memory and isinstance(path, Path):
                item.stash[_TMP_PATH] = path

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(self, item: pytest.Item,
                                  call: pytest.CallInfo[None]) -> Iterator[None]:
        """In memory, remove a test's `tmp_path` once its teardown ends, unless a phase
        of it failed."""
        report = yield
        if report.failed:
            item.stash[_FAILED] = True
        if call.when == "teardown" and not item.stash.get(_FAILED, False):
            path = item.stash.get(_TMP_PATH, None)
            if path is not None:
                shutil.rmtree(path, ignore_errors=True)
        return report

    @pytest.hookimpl(trylast=True)
    def pytest_unconfigure(self, config: pytest.Config) -> None:
        """The run ends: the controller removes a basetemp in memory, then its record; a
        worker lets go of its record; each process removes its process dir."""
        if self.basetemp is not None:
            is_controller = not hasattr(config, "workerinput")
            self.basetemp.release(remove=is_controller)
            if is_controller:
                _drop_user_dir(self.basetemp.path)
            self.basetemp = None
        if self.browser_dir is not None:
            self.browser_dir.release()
            self.browser_dir = None
        if self.process_dir is not None:
            self.process_dir.release()
            self.process_dir = None
            _SHORT.pop("root", None)


_TEMP_RUN = pytest.StashKey[_TempRun]()


def _drop_user_dir(basetemp: Path) -> None:
    """After a removed basetemp: pytest's `<prefix>current` link to it, and the
    `pytest-of-<user>` directory it was in once that is empty."""
    user_dir = basetemp.parent
    with contextlib.suppress(OSError):
        for link in user_dir.iterdir():
            if link.is_symlink() and link.name.endswith("current") \
                    and os.path.basename(os.readlink(link)) == basetemp.name:
                link.unlink()
        user_dir.rmdir()


# --- the idle gate ---------------------------------------------------------------------

#: The kernel's count of every CPU's time, in clock ticks, which the Linux gauge reads.
PROC_STAT = "/proc/stat"

#: How long the gate samples the gauge before a timed test, in seconds.
GATE_SAMPLE_S = 0.5
#: How often the gate samples again while other work is over the line, in seconds.
GATE_RESAMPLE_S = 10.0
#: How soon after the previous timed test's end a test must start to carry on its
#: window without a sample of its own, in seconds.
GATE_CHAIN_S = 1.0

#: The gauges, as the record names them: the kernel's CPU counters, Windows' system times,
#: the one-minute load average, or none on this system.
GAUGES = ("stat", "systimes", "loadavg", "none")

#: The clocks `timed_reading` takes: the test's own wall clock, or a child process that
#: measured itself and printed its reading.
TIMED_CLOCKS = ("wall", "child")

#: The outcome of a timed test whose result the gate didn't count.
NOT_MEASURED = "not measured"

#: The attribute a report carries the test's `timed` entry in, which xdist hands on.
_TIMED_REPORT = "moxi_dev_timed"
#: The key under which an xdist worker hands the controller its gate's figures.
_GATE_KEY = "moxi_dev_gate"
#: `/proc/stat`'s busy fields, after the line's `cpu` (guest time is inside user's).
_BUSY_FIELDS = (0, 1, 2, 5, 6, 7)          # user, nice, system, irq, softirq, steal
_IDLE_FIELDS = (3, 4)                      # idle, iowait
_PER_CPU = re.compile(r"cpu[0-9]+")


@dataclasses.dataclass(frozen=True)
class Idle:
    """What `MOXI_TEST_IDLE` asks of the gate."""

    #: Other work, in CPUs (the load average's own units on its gauge), a test's window
    #: must stay under.
    line: float
    #: The run's last moment to wait for the line, in Unix seconds.
    deadline: float


def idle(env: Mapping[str, str]) -> Idle | None:
    """The gate `env` asks for, None when it asks for none; `pytest.UsageError` for a bad
    value."""
    raw = env.get(IDLE_ENV, "").strip()
    if not raw:
        return None
    line_text, sep, deadline_text = raw.partition("@")
    try:
        line, deadline = float(line_text), float(deadline_text)
    except ValueError:
        line = deadline = math.nan
    if not (sep and math.isfinite(line) and line > 0 and math.isfinite(deadline)):
        raise pytest.UsageError(
            f"{IDLE_ENV} is <line>@<deadline>: other work in CPUs, above 0, and the last "
            f"moment to wait, in Unix seconds; it is {raw!r}")
    return Idle(line=line, deadline=deadline)


# The gauge's sources, one function each so a test can put a stand-in machine in their
# place.

def _read_proc_stat() -> str | None:
    """`/proc/stat`'s text, None where it can't be read."""
    try:
        with open(PROC_STAT, encoding="ascii") as fh:
            return fh.read()
    except OSError:
        return None


def _load_average() -> float | None:
    """The one-minute load average, None where the system has none."""
    try:
        return os.getloadavg()[0]
    except (AttributeError, OSError):
        return None


@functools.cache
def _get_system_times() -> Callable[..., int] | None:
    """`GetSystemTimes` bound through ctypes, None where there is no such call."""
    if not WINDOWS:
        return None
    import ctypes
    from ctypes import wintypes
    try:
        call = ctypes.WinDLL("kernel32", use_last_error=True).GetSystemTimes
    except (AttributeError, OSError):
        return None
    call.restype = wintypes.BOOL
    call.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3
    return call


def _system_times() -> tuple[float, float, float] | None:
    """Every CPU's idle, kernel and user time since the system started, in seconds, from
    `GetSystemTimes` (whose kernel time includes idle); None where the call doesn't answer.
    """
    call = _get_system_times()
    if call is None:
        return None
    import ctypes
    from ctypes import wintypes
    idle, kernel, user = (wintypes.FILETIME() for _ in range(3))
    if not call(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return None
    # A FILETIME counts 100 ns units in two 32-bit halves.
    return tuple(((part.dwHighDateTime << 32) | part.dwLowDateTime) / 10_000_000
                 for part in (idle, kernel, user))


def _job_cpu_s(name: str) -> float:
    """The CPU time, in seconds, of every process the Job Object `name` has held, read by
    this process from inside it; `OSError` when it can't be read or this process isn't in
    it."""
    from moxi import _win
    return _win.job_cpu_s(name)


def _own_cpu_s() -> float:
    """This process's CPU time and its reaped children's, in seconds."""
    spent = os.times()
    return spent.user + spent.system + spent.children_user + spent.children_system


def _ticks_per_s() -> int:
    """How many clock ticks `/proc/stat` counts in a second."""
    try:
        return os.sysconf("SC_CLK_TCK")
    except (AttributeError, ValueError, OSError):
        return 100


def _now() -> float:
    """Now, in Unix seconds."""
    return time.time()


def _pause(seconds: float) -> None:
    """Wait `seconds`."""
    time.sleep(seconds)


def stat_counts(text: str) -> tuple[int, int, int]:
    """From `/proc/stat`'s text: the busy ticks and every tick over all CPUs, and how many
    CPUs it lists. Busy is user, nice, system, irq, softirq and steal; idle and iowait
    are not. `ValueError` when it has no `cpu` line."""
    busy = total = cpus = 0
    found = False
    for line in text.splitlines():
        fields = line.split()
        if not fields:
            continue
        if fields[0] == "cpu":
            values = [int(value) for value in fields[1:9]]
            values += [0] * (8 - len(values))
            busy = sum(values[i] for i in _BUSY_FIELDS)
            total = busy + sum(values[i] for i in _IDLE_FIELDS)
            found = True
        elif _PER_CPU.fullmatch(fields[0]):
            cpus += 1
    if not found:
        raise ValueError(f"{PROC_STAT} has no line for all CPUs")
    return busy, total, cpus or os.cpu_count() or 1


@dataclasses.dataclass(frozen=True)
class GaugeReading:
    """One reading of the gauge."""

    #: When it was taken, in Unix seconds.
    at: float
    #: The busy time and every CPU's time over all CPUs, `stat` in clock ticks and
    #: `systimes` in seconds, and the CPU count.
    busy: float = 0
    total: float = 0
    cpus: int = 1
    #: `stat`: this process's CPU time and its reaped children's; `systimes`: the
    #: session's own CPU time (module doc, The gauge); in seconds.
    own_s: float = 0.0
    #: `loadavg`: the one-minute load average.
    load: float = 0.0


@dataclasses.dataclass(frozen=True)
class Gauge:
    """How much other work runs on this machine (module doc, The idle gate)."""

    #: One of `GAUGES`.
    kind: str
    #: `systimes`: the Job Object whose CPU time is the session's own, None for this
    #: process's alone.
    job: str | None = None

    @classmethod
    def find(cls, env: Mapping[str, str] | None = None) -> Gauge:
        """The gauge this system has: `stat`, else `systimes`, else `loadavg`, else
        `none`. On `systimes`, the job `env` (`os.environ` when not given) names in
        `MOXI_TEST_TIMED_JOB` is read once here: `pytest.UsageError` naming the variable
        when it can't be read or this process isn't in it."""
        if _read_proc_stat() is not None:
            return cls("stat")
        if _system_times() is not None:
            job = (os.environ if env is None else env).get(TIMED_JOB_ENV, "").strip() or None
            if job is not None:
                try:
                    _job_cpu_s(job)
                except OSError as exc:
                    raise pytest.UsageError(
                        f"{TIMED_JOB_ENV}={job}: this process can't read that job's CPU "
                        f"time, or isn't in the job ({exc})") from exc
            return cls("systimes", job=job)
        if _load_average() is not None:
            return cls("loadavg")
        return cls("none")

    def read(self) -> GaugeReading:
        """A reading now."""
        at = _now()
        if self.kind == "stat":
            busy, total, cpus = stat_counts(_read_proc_stat() or "")
            return GaugeReading(at=at, busy=busy, total=total, cpus=cpus,
                                own_s=_own_cpu_s())
        if self.kind == "systimes":
            times = _system_times()
            if times is None:
                raise OSError("GetSystemTimes did not answer")
            idle_s, kernel_s, user_s = times
            own_s = _job_cpu_s(self.job) if self.job is not None else _own_cpu_s()
            return GaugeReading(at=at, busy=kernel_s - idle_s + user_s,
                                total=kernel_s + user_s, cpus=os.cpu_count() or 1,
                                own_s=own_s)
        if self.kind == "loadavg":
            return GaugeReading(at=at, load=_load_average() or 0.0)
        return GaugeReading(at=at)

    def other(self, start: GaugeReading, end: GaugeReading) -> float:
        """Other work between two readings. `stat`: the busy ticks' rise less this
        process's CPU time in ticks, divided by the interval's ticks per CPU, in CPUs.
        `systimes`: the same in seconds, less the session's own CPU time. `loadavg`: the
        higher of the two load averages."""
        if self.kind == "loadavg":
            return max(start.load, end.load)
        if self.kind not in ("stat", "systimes"):
            return 0.0
        total = end.total - start.total
        if total <= 0:
            return 0.0
        own = end.own_s - start.own_s
        if self.kind == "stat":
            own *= _ticks_per_s()
        return max(0.0, end.busy - start.busy - own) / (total / end.cpus)

    def sample(self) -> tuple[GaugeReading, float]:
        """One sample before a test: its first reading, and other work over it. On
        `stat` and `systimes` it lasts `GATE_SAMPLE_S`; the load average is read once."""
        start = self.read()
        if self.kind not in ("stat", "systimes"):
            return start, self.other(start, start)
        _pause(GATE_SAMPLE_S)
        return start, self.other(start, self.read())

    def describe(self, other: float) -> str:
        """Other work in words: CPUs, or the load average in its own units."""
        if self.kind == "loadavg":
            return f"load average {other:.2f}"
        return f"other work {other:.2f} CPUs"


@dataclasses.dataclass
class _Window:
    """A timed test's window: where it starts, and what the gate waited for it."""

    start: GaugeReading
    waited_s: float


_WINDOW = pytest.StashKey[_Window]()
#: Why the gate kept a test from running, and other work at its last sample (None with
#: no gauge).
_KEPT_OUT = pytest.StashKey[tuple[str, float | None, float]]()
_READING = pytest.StashKey[dict[str, Any]]()
_GATE = pytest.StashKey["_Gate"]()


class _Gate:
    """The idle gate around every `timed` test (module doc, The idle gate)."""

    def __init__(self, config: pytest.Config, asked: Idle) -> None:
        self.config = config
        self.line = asked.line
        self.deadline = asked.deadline
        self.gauge = Gauge.find(os.environ)
        #: The end of the previous timed test's window, when it read under the line.
        self.last: GaugeReading | None = None
        self.first_sample: float | None = None
        self.waited_s = 0.0

    def summary(self) -> dict[str, Any]:
        """The gate's figures for `durations.json`."""
        return {"gauge": self.gauge.kind, "line": self.line, "deadline": self.deadline,
                "first_sample": _rounded(self.first_sample),
                "waited_s": round(self.waited_s, 3)}

    def _keep_out(self, item: pytest.Item, reason: str, other: float | None,
                  waited_s: float) -> None:
        item.stash[_KEPT_OUT] = (reason, other, waited_s)
        pytest.skip(reason)

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_call(self, item: pytest.Item) -> None:
        """Before the test's call phase: carry on the previous window, or sample until
        other work is under the line, or keep the test out."""
        if not item.get_closest_marker(TIMED):
            return
        if self.gauge.kind == "none":
            self._keep_out(item, f"{NOT_MEASURED}: no gauge on this system", None, 0.0)
        last, self.last = self.last, None
        if last is not None and _now() - last.at <= GATE_CHAIN_S:
            item.stash[_WINDOW] = _Window(start=last, waited_s=0.0)
            return
        start, other = self.gauge.sample()
        sampled = _now()
        if self.first_sample is None:
            self.first_sample = other
        # The deadline bounds the waiting only: a test past it still takes its one
        # sample, and never another.
        while other >= self.line and start.at + GATE_RESAMPLE_S <= self.deadline:
            _pause(max(0.0, start.at + GATE_RESAMPLE_S - _now()))
            start, other = self.gauge.sample()
        waited = max(0.0, _now() - sampled)
        self.waited_s += waited
        if other >= self.line:
            self._keep_out(item, f"{NOT_MEASURED}: machine busy, "
                                 f"{self.gauge.describe(other)} at or over the line "
                                 f"{self.line:g}, waited {waited:.0f} s", other, waited)
        item.stash[_WINDOW] = _Window(start=start, waited_s=waited)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_makereport(self, item: pytest.Item,
                                  call: pytest.CallInfo[None]
                                  ) -> Generator[None, pytest.TestReport, pytest.TestReport]:
        """After the call phase: read the gauge, judge the window, and put the test's
        `timed` entry on its report."""
        if not item.get_closest_marker(TIMED) or call.when == "teardown":
            return (yield)
        window = item.stash.get(_WINDOW, None) if call.when == "call" else None
        end = self.gauge.read() if window is not None else None
        report = yield
        if call.when == "setup" and report.passed:
            return report
        entry: dict[str, Any] = {
            "outcome": report.outcome, "clock": "wall", "gauge": self.gauge.kind,
            "other": None, "line": self.line, "reading": None, "budget": None,
            "unit": None, "failure": report.longreprtext if report.failed else None,
            "reason": None, "waited_s": 0.0}
        entry.update(item.stash.get(_READING, {}))
        kept_out = item.stash.get(_KEPT_OUT, None) if call.when == "call" else None
        if kept_out is not None:
            _, other, waited = kept_out
            entry.update(outcome=NOT_MEASURED, other=_rounded(other),
                         waited_s=round(waited, 3))
        elif window is not None and end is not None:
            other = self.gauge.other(window.start, end)
            under = other < self.line
            entry.update(other=_rounded(other), waited_s=round(window.waited_s, 3))
            self.last = end if under else None
            if not under and (report.passed or report.failed) \
                    and not hasattr(report, "wasxfail"):
                entry["outcome"] = NOT_MEASURED
                where, line = item.reportinfo()[:2]
                reason = (f"{NOT_MEASURED}: machine busy, {self.gauge.describe(other)} "
                          f"over the test's window, at or over the line {self.line:g}, "
                          f"waited {window.waited_s:.0f} s")
                report.outcome = "skipped"
                # The shape pytest gives a skip: where, and the reason after `Skipped: `.
                report.longrepr = (os.fspath(where), (line or 0) + 1, f"Skipped: {reason}")
        if call.when == "call" and report.passed and not hasattr(report, "wasxfail") \
                and _READING not in item.stash:
            failure = (f"{item.nodeid} passed with no reading: a timed test reports what "
                       "it measured with timed_reading(value, budget, unit), or fails or "
                       "skips with its cause")
            report.outcome = "failed"
            report.longrepr = failure
            entry.update(outcome="failed", failure=failure)
        wasxfail = getattr(report, "wasxfail", None)
        if wasxfail is not None:
            entry["reason"] = str(wasxfail)
        elif report.skipped:
            text = (str(report.longrepr[2]) if isinstance(report.longrepr, tuple)
                    else report.longreprtext)
            entry["reason"] = (text.rpartition("Skipped: ")[2] or text).strip()
        setattr(report, _TIMED_REPORT, entry)
        return report

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        output = getattr(self.config, "workeroutput", None)
        if output is not None:                  # an xdist worker hands its figures on
            output[_GATE_KEY] = {"first_sample": self.first_sample,
                                 "waited_s": self.waited_s}

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node: Any, error: Any) -> None:
        """An xdist worker is done: add its waits to the run's."""
        figures = (getattr(node, "workeroutput", None) or {}).get(_GATE_KEY) or {}
        if self.first_sample is None:
            self.first_sample = figures.get("first_sample")
        self.waited_s += figures.get("waited_s") or 0.0


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


@pytest.fixture
def timed_reading(request: pytest.FixtureRequest) -> Callable[..., None]:
    """The reporter a `timed` test calls once with what it measured (module doc, The
    idle gate): `timed_reading(value, budget, unit, *, clock="wall")`.

    `value` and `budget` are finite numbers in `unit` (`"ms"`, `"s"`, `"us"`, a ratio's
    `"x"`); `clock` is `"child"` when a child process measured itself and the test read
    what it printed. Under the gate the kit writes them into the test's `timed` entry in
    `durations.json`. A test not marked `timed` that asks for it fails at setup, and a
    second call raises `ValueError`."""
    item = request.node
    if not item.get_closest_marker(TIMED):
        pytest.fail("timed_reading is for a test marked timed", pytrace=False)

    def report(value: float, budget: float, unit: str, *, clock: str = "wall") -> None:
        if _READING in item.stash:
            raise ValueError("a timed test reports its reading once")
        for name, number in (("value", value), ("budget", budget)):
            if isinstance(number, bool) or not isinstance(number, (int, float)) \
                    or not math.isfinite(number):
                raise ValueError(f"timed_reading's {name} is a finite number; it is "
                                 f"{number!r}")
        if not isinstance(unit, str) or not unit.strip():
            raise ValueError(f"timed_reading's unit names the unit; it is {unit!r}")
        if clock not in TIMED_CLOCKS:
            raise ValueError(f"timed_reading's clock is one of {', '.join(TIMED_CLOCKS)}; "
                             f"it is {clock!r}")
        item.stash[_READING] = {"reading": float(value), "budget": float(budget),
                                "unit": unit, "clock": clock}

    return report


# --- a seam with two implementations -------------------------------------------------------

class Seam:
    """A seam with two or more implementations, behind one fixture.

    The contract suites (`contract`, test file names such as `test_delivery.py`) run
    each of their tests once on every implementation; every other test that asks for
    the fixture gets `default`. In the package's `conftest.py`:

        BACKEND = Seam("backend", ["mock", "local"], default="mock",
                       contract=["test_delivery.py", "test_claims.py"])
        backend = BACKEND.fixture

        def pytest_generate_tests(metafunc):
            BACKEND.parametrize(metafunc)

    The fixture's value is the implementation (a name, usually), which the package's own
    fixtures build from. Test ids are `param_id` of each implementation, the same on
    every run. A test that parametrizes the fixture itself is left as it is."""

    def __init__(self, name: str, implementations: Iterable[Any], *, default: Any,
                 contract: Iterable[str]) -> None:
        values = tuple(implementations)
        if len(values) < 2:
            raise ValueError(f"seam {name!r}: a seam has two implementations or more")
        if len(set(map(param_id, values))) != len(values):
            raise ValueError(f"seam {name!r}: two implementations have the same id")
        if default not in values:
            raise ValueError(f"seam {name!r}: the default {default!r} is not one of "
                             f"its implementations")
        self.name = name
        self.implementations = values
        self.default = default
        self.contract = frozenset(contract)

        @pytest.fixture(name=name)
        def _fixture(request: pytest.FixtureRequest) -> Any:
            return getattr(request, "param", default)

        self.fixture = _fixture

    def is_contract(self, metafunc: pytest.Metafunc) -> bool:
        """Whether `metafunc`'s test is in one of the contract suites."""
        module = getattr(metafunc, "module", None)
        where = getattr(module, "__file__", None)
        return where is not None and Path(where).name in self.contract

    def parametrize(self, metafunc: pytest.Metafunc) -> None:
        """Call from `pytest_generate_tests`: a contract test that asks for the fixture
        runs on each implementation."""
        if self.name not in metafunc.fixturenames or not self.is_contract(metafunc):
            return
        for mark in metafunc.definition.iter_markers("parametrize"):
            names = mark.args[0] if mark.args else mark.kwargs.get("argnames", ())
            if isinstance(names, str):
                names = [part.strip() for part in names.split(",")]
            if self.name in names:
                return
        metafunc.parametrize(self.name, self.implementations, indirect=True, ids=param_id)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Iterator[None]:
    start = len(_GUARD.breaches)
    try:
        result = yield
    except BaseException:
        _GUARD.reported = len(_GUARD.breaches)
        raise
    new = _GUARD.breaches[start:]
    if new:
        _GUARD.reported = len(_GUARD.breaches)
        pytest.fail("the test fence refused, and the test went on:\n  "
                    + "\n  ".join(new), pytrace=False)
    return result


#: The modules that finish a write on a daemon thread after the call that asked for it.
#: Each has `wait_written(timeout_s)`, which waits for the writes its process has started.
LATE_WRITERS = ("moxi_turns.start_sizes",)
#: The most the fence waits for one module's writes, in seconds.
LATE_WRITE_S = 30.0


def _end_late_writes() -> None:
    """Wait for the writes still running in each loaded module of `LATE_WRITERS`, so none
    lands in another test's fence. A module that isn't loaded is left alone."""
    for name in LATE_WRITERS:
        wait = getattr(sys.modules.get(name), "wait_written", None)
        if wait is not None:
            wait(LATE_WRITE_S)


@pytest.fixture(autouse=True)
def _moxi_dev_fence(request: pytest.FixtureRequest, tmp_path: Path,
                    tmp_path_factory: pytest.TempPathFactory) -> Iterator[Fence]:
    """Fence the test in: its environment, its writes and its connects (module doc)."""
    _install()
    _end_late_writes()
    # A fence set up inside a fenced test (pytester's in-process run) puts the outer
    # one back when it ends; the outermost leaves the hook idle.
    outer = _GUARD.save()
    basetemp = tmp_path_factory.getbasetemp()
    short = _spelled_long(_make_test_short_dir(short_root()))
    home = tmp_path / "home"
    runtime = short / "run"
    home.mkdir()
    home = _spelled_long(home)
    runtime.mkdir(mode=0o700)
    env = _fenced_env(os.environ, home, runtime, short,
                      _SESSION.get("modules") or _modules())
    env["TMPDIR"] = env[FENCED_ENV] = str(short)
    env.update(_RUN.carried)
    patcher = pytest.MonkeyPatch()
    roots: list[str] = []
    try:
        for key in [k for k in os.environ if k not in env]:
            patcher.delenv(key)
        for key, value in env.items():
            patcher.setenv(key, value)
        patcher.setattr(tempfile, "tempdir", str(short))
        if (keyring_core := sys.modules.get("keyring.core")) is not None:
            patcher.setattr(keyring_core, "_keyring_backend", None)
        _stop_bytecode()
        if not request.node.get_closest_marker("honest_fsync"):
            patcher.setattr(os, "fsync", _quiet_fsync)
            if _REAL_FDATASYNC is not None:
                patcher.setattr(os, "fdatasync", _quiet_fsync)
        if not (request.node.get_closest_marker("honest_ports")
                or request.node.get_closest_marker("live")):
            _quiet_ports(patcher)
        for root in (basetemp, short):
            real = os.path.realpath(root)
            if real not in roots:
                roots.append(real)
        _GUARD.roots = tuple(roots)
        _GUARD.short = os.path.realpath(short)
        _GUARD.network = not request.node.get_closest_marker("live")
        _GUARD.reported = len(_GUARD.breaches)
        _GUARD.active = True
        yield Fence(home=home, runtime=runtime, short=short, env=dict(env),
                    roots=tuple(Path(r) for r in roots), anchor_home=Path(env[ANCHOR_HOME_ENV]))
    finally:
        _end_late_writes()
        late = _GUARD.breaches[_GUARD.reported:]
        patcher.undo()
        _GUARD.restore(outer)
        shutil.rmtree(short, ignore_errors=True)
    if late:
        pytest.fail("the test fence refused, outside the test's call:\n  "
                    + "\n  ".join(late), pytrace=False)


@pytest.fixture
def fence(_moxi_dev_fence: Fence) -> Fence:
    """What the fence set up for this test."""
    return _moxi_dev_fence


@pytest.fixture
def uv_env(_moxi_dev_fence: Fence) -> dict[str, str]:
    """An environment for a child process that runs uv: the fenced one, a copy, which
    holds the child keys (module doc, The run): uv's folders under the run's roots, the
    run's one uv cache, the suite's Python and no Python downloads."""
    return {**os.environ, **_RUN.child}


# --- the terminal record ---------------------------------------------------------------

#: The record's format the fixture writes: the core's own (`moxi.terminal.FORMAT`).
RECORD_FORMAT = 1


@pytest.fixture
def terminal_record(_moxi_dev_fence: Fence) -> Callable[..., Path]:
    """A writer of the core's record of the terminal's environment, under the test's
    anchor (`MOXI_ANCHOR_HOME`), for a test whose code reads it, such as a page that
    checks before it writes.

    `terminal_record(env=None, *, version=None)` writes the record of `env` (this
    process's environment as the fence left it, without one) through the core's own
    writer (`moxi.terminal.write`): each variable of the core set in it, with its exact
    value, and nothing else. `version` is the writing core's version, this core's
    without one. It returns the record's path.
    """
    def write(env: Mapping[str, str] | None = None, *, version: str | None = None) -> Path:
        from moxi import terminal

        return terminal.write(env, moxi=version)

    return write


# --- helpers ---------------------------------------------------------------------------

def wait_for(predicate: Callable[[], Any], timeout: float = 5.0, *, interval: float = 0.01,
             what: str | Callable[[], str] = "the condition") -> Any:
    """Call `predicate` until it returns something true and return that; fail with
    `AssertionError` naming `what` after `timeout` seconds. A positive wait on a process
    passes `timeout=PROC_WAIT_S`."""
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out after {timeout:g}s waiting for "
                                 f"{what() if callable(what) else what}")
        time.sleep(interval)


@contextlib.contextmanager
def short_dir(prefix: str = "mx-", root: str | Path | None = None) -> Iterator[Path]:
    """A new directory with a short path (under /tmp where it can be), removed after.

    A Unix socket's path is limited to about 100 bytes; pytest's tmp_path is often
    longer than that. In a fenced test it is made inside the test's short directory;
    made elsewhere (by a fixture of wider scope), it is one of the fence's allowed roots
    until it is removed, so a test may reach a server whose socket is in it. Such a
    fixture may name another `root` to make it in, for a run whose own temp directory is
    too long; a fenced test may not, since the fence refuses the write."""
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=short_root() if root is None else root))
    real = os.path.realpath(path)
    _SHORT_DIRS.add(real)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
        _SHORT_DIRS.discard(real)


#: Why a test that needs a symlink skips where `can_symlink()` is false.
NO_SYMLINKS = ("this account may not make symlinks (on Windows: it lacks the symlink "
               "privilege and Developer Mode is off)")

#: Windows' "a required privilege is not held", the error for a symlink made without it.
_ERROR_PRIVILEGE_NOT_HELD = 1314


@functools.cache
def can_symlink() -> bool:
    """Whether this account may make a symlink: tried once, on a real link in a new temp
    directory that is removed after, and the answer kept for the process.

    Only Windows' "a required privilege is not held" reads as no. Any other error is
    raised, `FenceError` among them, so a fence refusal is never taken for no."""
    with tempfile.TemporaryDirectory(prefix="mx-link-") as temp_dir:
        try:
            os.symlink(os.path.join(temp_dir, "target"), os.path.join(temp_dir, "link"))
        except OSError as exc:
            if getattr(exc, "winerror", None) != _ERROR_PRIVILEGE_NOT_HELD:
                raise
            return False
    return True


def need_symlinks() -> None:
    """Skip the test from here on where this account may not make a symlink."""
    if not can_symlink():
        pytest.skip(NO_SYMLINKS)


@pytest.fixture
def needs_symlinks() -> None:
    """For a test that makes a symlink: skipped where this account may not make one."""
    need_symlinks()


@contextlib.contextmanager
def served(make: Callable[[Path], Any], *, timeout: float = 5.0) -> Iterator[Any]:
    """Serve a `socketserver`-style server on a thread for the `with` block.

    `make(socket_path)` builds the server; the path is `sock` in a fresh `short_dir`,
    and a TCP server simply ignores it. The server is served with
    `serve_forever(poll_interval=SHUTDOWN_POLL)`, so leaving the block shuts it down
    within that poll; then `server_close()` runs (when it has one) and the directory
    goes."""
    with short_dir("mxs-") as where:
        server = make(where / "sock")
        started = threading.Event()

        def run() -> None:
            started.set()
            server.serve_forever(poll_interval=SHUTDOWN_POLL)

        thread = threading.Thread(target=run, daemon=True,
                                  name=f"served-{type(server).__name__}")
        thread.start()
        try:
            wait_for(started.is_set, timeout, what=f"{type(server).__name__} to start")
            yield server
        finally:
            if thread.is_alive():
                server.shutdown()
            thread.join(timeout)
            close = getattr(server, "server_close", None)
            if close is not None:
                close()


def param_id(value: object) -> str:
    """A test id for a parameter that is the same on every run: never a memory address.

    Use it as `ids=param_id` in `pytest.mark.parametrize` or `pytest.fixture(params=...)`.
    """
    if value is None or isinstance(value, (bool, int, float)):
        return str(value)
    if isinstance(value, str):
        return value or "empty"
    if isinstance(value, bytes):
        return value.decode("ascii", "backslashreplace") or "empty"
    if isinstance(value, Enum):
        return value.name
    if isinstance(value, PurePath):
        return value.name or str(value)
    if isinstance(value, (tuple, list)):
        return "-".join(param_id(v) for v in value) or "empty"
    name = getattr(value, "__qualname__", None) or getattr(value, "__name__", None)
    if isinstance(name, str):
        return name
    return type(value).__qualname__


def console_script(script_dir: str | os.PathLike[str], name: str,
                   source: str | None = None) -> Path:
    """Write a stand-in for console script `name` into `script_dir` and return its path.

    It has the name this system finds a console script by, so `moxi.paths.script(name)`
    finds it when the scripts directory is `script_dir`, and so does a PATH lookup
    (`shutil.which`, or a start by bare name) when `script_dir` is on PATH; and it runs.
    On POSIX it is `name`, a `/bin/sh` script with mode 0o755. On Windows it is
    `name.exe`, the launcher uv writes for a console script, copied from this
    environment's own scripts folder, with its script and its Python replaced. A test
    that needs the path uses the one returned, never `script_dir / name`.

    With no `source` it does nothing and exits 0. With `source`, Python code, it runs
    that code under this interpreter, with the stand-in's arguments in `sys.argv[1:]`
    exactly as the program that started it passed them, and exits with its status.
    `os.getpid()` in that code is the pid of the process that was started: on Windows
    the launcher runs Python as a child, so the stand-in reads its launcher's pid and
    answers that. `__file__` in that code is the stand-in's own path on every system
    (on Windows Python reads the code from a zip inside the `.exe`), so a stand-in can
    keep its files beside itself. On every system the code runs after a few lines of the
    stand-in's own, so it can't begin with `from __future__ import ...` (a SyntaxError)
    and a string it begins with is no module docstring.
    """
    if WINDOWS:
        path = Path(script_dir, f"{name}.exe")
        script = "" if source is None else _STAND_IN_PID.format(exe=path.name) + source
        _write_launcher(path, sys.executable, script)
        return path
    python = sys.executable
    path = Path(script_dir, name)
    if source is None:
        path.write_text("#!/bin/sh\n")
    else:
        if "'" in python or "\\" in python:
            raise ValueError(f"can't quote {python!r} for both sh and Python")
        # Line 2 runs Python on this file in sh, and is a bare string to Python.
        path.write_text(f"#!/bin/sh\n\"exec\" '{python}' \"$0\" \"$@\"\n{source}")
    path.chmod(0o755)
    return path


# The head of a Windows stand-in's script. Python runs it as `__main__.py` in the zip
# inside the `.exe`, so `__file__` is set to the `.exe` itself. The launcher starts Python
# as its child (and a venv's python.exe starts the base interpreter as one more), so the
# script's own pid is not the one the product started: it walks up its parents to the
# nearest process with the stand-in's file name and makes `os.getpid` answer that pid.
_STAND_IN_PID = """\
__file__ = __import__("os").path.dirname(__file__)
def _stand_in_pid(exe):
    import ctypes, os
    from ctypes import wintypes
    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD),
                    ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                    ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", ctypes.c_long),
                    ("flags", wintypes.DWORD), ("exe", ctypes.c_wchar * 260)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = kernel.CreateToolhelp32Snapshot(2, 0)
    if snap in (None, wintypes.HANDLE(-1).value):
        return None
    seen = {{}}
    try:
        entry = Entry(size=ctypes.sizeof(Entry))
        more = kernel.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            seen[entry.pid] = (entry.parent, entry.exe.lower())
            more = kernel.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snap)
    pid = os.getpid()
    for _ in range(4):
        pid = seen.get(pid, (None, ""))[0]
        if pid is None:
            return None
        if seen.get(pid, (None, ""))[1] == exe:
            return pid
    return None
_pid = _stand_in_pid({exe!r}.lower())
if _pid is not None:
    import os as _os
    _os.getpid = lambda: _pid
del _stand_in_pid
"""

# The resources a uv console-script launcher reads (all RT_RCDATA): its kind (1 runs the
# zip in its own file as a script), the Python it starts, and that zip.
_LAUNCHER_KIND = "UV_TRAMPOLINE_KIND"
_LAUNCHER_PYTHON = "UV_PYTHON_PATH"
_LAUNCHER_SCRIPT = "UV_SCRIPT_DATA"
_RT_RCDATA = 10


def _write_launcher(path: Path, python: str, script: str) -> None:
    """Write a uv launcher to `path` that runs `script` under `python`.

    It starts from a copy of a launcher in this environment's scripts folder and replaces
    the resources it reads. The launcher starts `python` on its own file, which Python
    reads as a zip holding `__main__.py`, and hands it the command line as it got it."""
    import ctypes
    from ctypes import wintypes

    template, language = _launcher_template()
    shutil.copyfile(template, path)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("__main__.py", script)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.BeginUpdateResourceW.restype = wintypes.HANDLE
    kernel.BeginUpdateResourceW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL]
    kernel.UpdateResourceW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.LPCWSTR,
                                       wintypes.WORD, ctypes.c_char_p, wintypes.DWORD]
    kernel.EndUpdateResourceW.argtypes = [wintypes.HANDLE, wintypes.BOOL]
    delete_others = False
    update = kernel.BeginUpdateResourceW(str(path), delete_others)
    if not update:
        raise ctypes.WinError(ctypes.get_last_error())
    ok = True
    for resource, value in ((_LAUNCHER_PYTHON, os.fsencode(python)),
                            (_LAUNCHER_SCRIPT, data.getvalue())):
        ok = ok and bool(kernel.UpdateResourceW(update, _RT_RCDATA, resource, language,
                                                value, len(value)))
    error = ctypes.get_last_error()
    if not kernel.EndUpdateResourceW(update, not ok) or not ok:
        raise ctypes.WinError(error or ctypes.get_last_error())
    # Python finds the script as the last zip in the file; the update leaves the old one
    # in a later section, so the zip goes at the end as well, where the loader reads
    # nothing.
    with open(path, "ab") as exe_fh:
        exe_fh.write(data.getvalue())


@functools.cache
def _launcher_template() -> tuple[Path, int]:
    """A uv console-script launcher in this environment's scripts folder (moxi-dev's own
    first) and the language its script resource is stored under."""
    import ctypes
    from ctypes import wintypes

    scripts = Path(sysconfig.get_path("scripts"))
    found = sorted(scripts.glob("*.exe"), key=lambda p: p.name.lower() != "moxi-dev.exe")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LoadLibraryExW.restype = wintypes.HMODULE
    kernel.LoadLibraryExW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD]
    kernel.FreeLibrary.argtypes = [wintypes.HMODULE]
    kernel.FindResourceW.restype = ctypes.c_void_p
    kernel.FindResourceW.argtypes = [wintypes.HMODULE, wintypes.LPCWSTR, ctypes.c_void_p]
    kernel.LoadResource.restype = ctypes.c_void_p
    kernel.LoadResource.argtypes = [wintypes.HMODULE, ctypes.c_void_p]
    kernel.LockResource.restype = ctypes.c_void_p
    kernel.LockResource.argtypes = [ctypes.c_void_p]
    kernel.SizeofResource.restype = wintypes.DWORD
    kernel.SizeofResource.argtypes = [wintypes.HMODULE, ctypes.c_void_p]
    languages = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p,
                                   ctypes.c_void_p, wintypes.WORD, ctypes.c_void_p)
    kernel.EnumResourceLanguagesW.argtypes = [wintypes.HMODULE, ctypes.c_void_p,
                                              wintypes.LPCWSTR, languages, ctypes.c_void_p]
    for exe in found:
        # As data only: nothing in the file runs.
        module = kernel.LoadLibraryExW(str(exe), None, 0x2 | 0x20)
        if not module:
            continue
        try:
            kind = kernel.FindResourceW(module, _LAUNCHER_KIND, _RT_RCDATA)
            if not kind or kernel.SizeofResource(module, kind) != 1:
                continue
            if ctypes.string_at(kernel.LockResource(kernel.LoadResource(module, kind)),
                                1) != b"\x01":
                continue
            seen: list[int] = []

            def note(_module: int, _type: int, _name: int, language: int,
                     _param: int) -> bool:
                seen.append(language)
                return True

            kernel.EnumResourceLanguagesW(module, _RT_RCDATA, _LAUNCHER_SCRIPT,
                                          languages(note), None)
            if seen:
                return exe, seen[0]
        finally:
            kernel.FreeLibrary(module)
    raise RuntimeError(f"no uv console-script launcher in {scripts} to copy for a "
                       "stand-in; install this environment with uv")


def toml_string(value: str | os.PathLike[str]) -> str:
    """`value`, a path or any text, as a TOML basic string, quotes included, that reads
    back as `value`. A test that writes a path into TOML writes it through this: a path
    put between quotes as it is breaks on Windows, where its backslashes read as escapes
    (C:\\Users holds the escape \\U), so the file doesn't parse or names another path."""
    text = os.fspath(value)
    out = ['"']
    for char in text:
        if char in ('"', "\\"):
            out.append("\\" + char)
        elif char == "\t" or (" " <= char and char != "\x7f"):
            out.append(char)
        else:
            out.append(f"\\u{ord(char):04X}")
    out.append('"')
    return "".join(out)


def write_sqlite(path: str | os.PathLike[str], schema: str = "",
                 rows: Mapping[str, Iterable[Sequence[Any]]] | None = None) -> Path:
    """Write a SQLite database for a test, fast: one transaction, no syncing.

    `schema` is SQL run as a script; `rows` maps a table to the rows inserted into it,
    each a sequence of column values in the table's order. All of it is one transaction
    with `PRAGMA synchronous=OFF` and the journal in memory, so either it all lands or
    nothing does. The file is an ordinary database afterwards."""
    path = Path(path)
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute("PRAGMA journal_mode=MEMORY")
        conn.execute("BEGIN")
        try:
            if schema.strip():
                for statement in _statements(schema):
                    conn.execute(statement)
            for table, values in (rows or {}).items():
                values = [tuple(v) for v in values]
                if not values:
                    continue
                marks = ", ".join("?" * len(values[0]))
                quoted = '"' + table.replace('"', '""') + '"'
                conn.executemany(f"INSERT INTO {quoted} VALUES ({marks})", values)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return path


def _statements(script: str) -> Iterator[str]:
    """Split a SQL script into complete statements, as SQLite reads them."""
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            if pending.strip():
                yield pending
            pending = ""
    if pending.strip():
        yield pending


# --- shown times ------------------------------------------------------------------------

#: A zone far from most machines' own, and the one used on a machine near it.
FAR_ZONES = ("Asia/Kolkata", "America/St_Johns")
_SETTINGS_CONTEXT_ZONES = ("Pacific/Kiritimati", "Pacific/Pago_Pago", "Asia/Kathmandu",
                           "Africa/Nairobi")
_WALL_CLOCK_MOVE_S = 31 * 60 * 60
_ISO_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
_UTC_TIME = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z\b|\s?UTC\b)")
_CLOCK_TIME = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})(?::\d{2})?(?![\d:])(\s*[AaPp][Mm]\b)?")


def time_settings(zone: str, clock: str) -> None:
    """Set the core's `time.zone` to `zone` and `time.clock` to `clock` in the test's
    Moxi home (module doc)."""
    import time

    from moxi import config

    os.environ.pop("TZ", None)
    if hasattr(time, "tzset"):
        time.tzset()
    config.set_value("moxi", "time.zone", zone, by="test")
    config.set_value("moxi", "time.clock", clock, by="test")


def far_zone() -> str:
    """A zone whose offset now is at least three hours from this process's own."""
    import time
    from datetime import datetime
    from zoneinfo import ZoneInfo

    if hasattr(time, "tzset"):
        os.environ.pop("TZ", None)
        time.tzset()
    now = time.time()
    own = time.localtime(now).tm_gmtoff  # noqa: MX7 -- the process's own offset, compared
    for name in FAR_ZONES:
        offset = datetime.fromtimestamp(now, ZoneInfo(name)).utcoffset().total_seconds()
        if abs(offset - own) >= 3 * 3600:
            return name
    return FAR_ZONES[-1]


def far_clock() -> str:
    """The clock opposite the machine's own (`moxi.times`'s reader of it)."""
    from moxi import _machine

    return "24-hour" if _machine.readers()[1].read().value == "12-hour" else "12-hour"


@contextlib.contextmanager
def change_time_settings() -> Iterator[None]:
    """Temporarily change the core's shown zone and clock to different values.

    The chosen zone's current offset differs from both the offset in use and
    `far_zone()`'s. The chosen clock is the other of 12-hour and 24-hour. Earlier file
    values are restored on exit, and keys that were unset are unset again.
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from moxi import config, times

    before = config.load("moxi", config._core_schema())
    shown = times.read()
    now = time.time()
    shown_zone = times.zone()
    shown_offset = (datetime.fromtimestamp(now).astimezone().utcoffset()  # noqa: MX7 -- the machine's offset, compared
                    if shown_zone is None
                    else datetime.fromtimestamp(now, shown_zone).utcoffset())
    distant = far_zone()
    distant_offset = datetime.fromtimestamp(now, ZoneInfo(distant)).utcoffset()
    blocked = {shown_offset, distant_offset}
    zone = next(name for name in _SETTINGS_CONTEXT_ZONES
                if datetime.fromtimestamp(now, ZoneInfo(name)).utcoffset() not in blocked)
    clock = "12-hour" if shown.clock == "24-hour" else "24-hour"
    try:
        time_settings(zone, clock)
        yield
    finally:
        for key in ("time.zone", "time.clock"):
            if before.source(key) == config.FILE:
                config.set_value("moxi", key, before[key], by="test")
            else:
                config.unset("moxi", key, by="test")


@contextlib.contextmanager
def move_wall_clock(modules: Iterable[Any], *, instances: Iterable[Any] = ()) \
        -> Iterator[None]:
    """Temporarily move wall-clock bindings forward by one day and seven hours.

    `modules` holds modules whose bound `time`, `datetime` and `date` functions or
    classes move. `moxi.times` moves too. Each object in `instances` must have a `clock`
    attribute, which is set to the moved `time.time`. Every binding is restored on exit,
    and `time.monotonic` is unchanged. An import made inside the body under test and a
    clock bound in a default argument do not move, so those uses remain review checks.
    """
    import datetime as datetime_module
    import types

    from moxi import times

    real_time = time.time
    real_time_ns = time.time_ns
    real_localtime = time.localtime
    real_gmtime = time.gmtime
    real_strftime = time.strftime
    real_datetime = datetime_module.datetime
    real_date = datetime_module.date
    def moved_time() -> float:
        return real_time() + _WALL_CLOCK_MOVE_S

    def moved_time_ns() -> int:
        return real_time_ns() + _WALL_CLOCK_MOVE_S * 1_000_000_000

    def moved_localtime(*args):
        return real_localtime(*args) if args else real_localtime(moved_time())

    def moved_gmtime(*args):
        return real_gmtime(*args) if args else real_gmtime(moved_time())

    def moved_strftime(pattern, *args):
        return real_strftime(pattern, *args) if args else real_strftime(
            pattern, moved_localtime())

    class MovedDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(moved_time(), tz)

        @classmethod
        def utcnow(cls):
            return cls.fromtimestamp(real_time() + _WALL_CLOCK_MOVE_S,
                                     datetime_module.UTC).replace(tzinfo=None)

    class MovedDate(real_date):
        @classmethod
        def today(cls):
            moved = real_datetime.fromtimestamp(moved_time())  # noqa: MX7 -- the moved clock's day, as date.today
            return cls(moved.year, moved.month, moved.day)

    time_shim = types.ModuleType(time.__name__)
    time_shim.__dict__.update(vars(time))
    time_shim.time = moved_time
    time_shim.time_ns = moved_time_ns
    time_shim.localtime = moved_localtime
    time_shim.gmtime = moved_gmtime
    time_shim.strftime = moved_strftime

    datetime_shim = types.ModuleType(datetime_module.__name__)
    datetime_shim.__dict__.update(vars(datetime_module))
    datetime_shim.datetime = MovedDateTime
    datetime_shim.date = MovedDate

    replacements = (
        (time, time_shim),
        (real_time, moved_time),
        (real_time_ns, moved_time_ns),
        (real_localtime, moved_localtime),
        (real_gmtime, moved_gmtime),
        (real_strftime, moved_strftime),
        (datetime_module, datetime_shim),
        (real_datetime, MovedDateTime),
        (real_date, MovedDate),
    )
    targets, seen = [], set()
    for module in (*modules, times):
        if id(module) not in seen:
            targets.append(module)
            seen.add(id(module))

    with pytest.MonkeyPatch.context() as moved:
        for module in targets:
            for name, value in tuple(vars(module).items()):
                replacement = next((new for old, new in replacements if value is old), None)
                if replacement is not None:
                    moved.setattr(module, name, replacement)
        for instance in instances:
            if not hasattr(instance, "clock"):
                raise AttributeError("a clock-bearing instance has no clock attribute")
            moved.setattr(instance, "clock", moved_time)
        yield


class _PinnedReader:
    """A machine reader of the core's that answers `value` whatever machine runs it."""

    def __init__(self, value: str, *, fell_back: bool):
        self.value, self.fell_back = value, fell_back

    def marker(self) -> tuple:
        return (self.value, self.fell_back)

    def offsets(self) -> None:
        return None

    def read(self):
        from moxi import _machine

        return _machine.Answer(self.value, "the test's", fell_back=self.fell_back)


def pin_machine_time(monkeypatch: pytest.MonkeyPatch, zone: str, clock: str = "24-hour",
                     *, fell_back: bool = False) -> None:
    """Have the core read `zone` and `clock` as the machine's own for one test, through
    pytest's `monkeypatch`; `fell_back` says no source named the zone (module doc)."""
    from moxi import _machine, times

    pinned = (_PinnedReader(zone, fell_back=fell_back),
              _PinnedReader(clock, fell_back=False))
    monkeypatch.setattr(_machine, "readers", lambda: pinned)
    monkeypatch.setattr(times, "_loaded", list(times._loaded))


def assert_no_raw_times(text: str, clock: str) -> None:
    """Refuse a time in `text` that `moxi.times` didn't format under `clock` (module
    doc)."""
    found = _ISO_STAMP.search(text) or _UTC_TIME.search(text)
    if found is not None:
        raise AssertionError(f"a raw time {found.group(0)!r} in {text!r}")
    for found in _CLOCK_TIME.finditer(text):
        hour, half = found.group(1), found.group(3)
        if clock == "24-hour" and half:
            raise AssertionError(f"a 12-hour time {found.group(0)!r} under 24-hour in "
                                 f"{text!r}")
        if clock == "12-hour" and not half and (int(hour) >= 13 or hour.startswith("0")):
            raise AssertionError(f"a 24-hour time {found.group(0)!r} under 12-hour in "
                                 f"{text!r}")


__all__ = ["ANCHOR_HOME_ENV", "BROWSERS_ENV", "CHANGED_ENV", "CHILD_ENV", "DURATIONS_ENV",
           "FAR_ZONES", "FINDING_ENV", "Fence", "FenceError", "GATE_CHAIN_S",
           "GATE_RESAMPLE_S", "GATE_SAMPLE_S", "GAUGES", "Gauge", "GaugeReading",
           "HARNESS_HOMES", "IDLE_ENV", "Idle", "KEPT_ENV", "KEYRING_BACKEND_ENV", "LEAVE_OUT_ENV", "LIFTED",
           "LIVE_ENV", "MARKERS", "NOT_MEASURED", "NO_BYTE_CODE_ENV", "NULL_KEYRING", "PARENT_GRACE_S",
           "PARENT_PID_ENV", "PARENT_POLL_S", "PART_ENV", "PROC_STAT", "PROC_WAIT_S",
           "PYCACHE_PREFIX_ENV", "REAL_SUPERVISOR_ENV", "RECORD_FORMAT", "RUN_PID_ENV",
           "SELECTION_ENV", "SHARD_ENV",
           "SHUTDOWN_POLL", "STACKS_AT_ENV", "STACKS_ENV", "Seam", "Selection", "TIERS",
           "TIERS_ENV", "TIMED", "TIMED_CLOCKS", "TIMED_ENV", "TIMED_LOCK_FD_ENV",
           "TIMED_SLACK_ENV", "UV_DIRS_ENV", "UV_DOWNLOADS_ENV", "UV_PYTHON_ENV",
           "WINDOWS_HOMES", "WINDOWS_KEPT_ENV", "arm_stacks", "assert_no_raw_times",
           "change_time_settings", "collection_digest", "console_script",
           "durations_journal",
           "durations_journals", "far_clock",
           "far_zone", "fence",
           "findings_of", "idle", "move_wall_clock", "param_id", "pin_machine_time",
           "selection", "served", "short_dir", "started_env", "stat_counts",
           "terminal_record", "time_settings", "timed_reading", "timed_slack",
           "toml_string", "touches_match", "uv_env", "wait_for", "watch_parent",
           "write_sqlite"]

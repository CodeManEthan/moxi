# Build report: host stop leaves no lock held, B1

Branch `claude/cloud-build-hsl-b1`, base cb0340c765, one package: packages/turns. This
report stands in for b1-build.md in the round's folder. Every run is on the cloud sandbox:
Linux, 4 cores, CPython 3.12.3, tests as a non-root user, `-n 2` unless said otherwise.

## S1: the endpoint's wait for its end holds no lock that its stop needs

Commit a6df6c495 ("turns: a stop signal in a host's wait for its end leaves no lock held").

### What was built

- `packages/turns/src/moxi_turns/endpoint.py`: a new private `_Closed` takes the place of
  the `threading.Event` behind `Endpoint._closed`. It has a flag and one plain
  `threading.Lock`, taken when it is made. `set()` sets the flag and then lets the lock
  go. It takes no lock and waits for nothing. A `list.pop` makes sure only the first
  call does this, so a second call from any thread does nothing. `wait(timeout)` returns
  the flag. While the flag is not set, it waits on the lock in steps of at most
  `CLOSED_STEP_S` (0.1 s, a new constant) until the time runs out, and after each step
  it lets the lock go again. `wait_closed` keeps its name, its signature and its return
  value (True once ended; no wait at 0 or less; no limit at None). `stop()` is unchanged
  except that it now calls `_Closed.set()`. The class docstring says what a later reader
  must not break: `set` takes no lock, and no wait may depend on another waiter letting
  the lock go.
- The weak place the lead named: a waiter can get the plain lock and be interrupted
  before it lets it go. It then keeps the lock for good. In cause.md's shape, another
  waiter blocked in the same acquire with no time limit would then wait for ever. Here
  every wait, with or without a time limit, checks the flag at least every 0.1 s, so a
  kept lock holds up no one. The lock is only for waking waiters promptly. A wait after
  the end takes no lock at all.
- `packages/turns/tests/test_endpoint_end.py` (new, 19 tests). A `sys.settrace` tracer
  counts every trace event of the wait: call, line, return and exception, and in some
  tests every bytecode. At event *k* it sends a real SIGTERM with `signal.raise_signal`
  to a real `_Life`, for *k* = 0, 1, … up to the wait's last event. After each trial,
  `stop()`, a second `stop()` and a wait with no limit each run on a thread of their own
  with a 10 s bound, so a hang fails the test and never holds the run. The tests cover:
  - the wait before the end at 0, 1 ms and 50 ms, by lines and by opcodes;
  - the wait after the end at None, 0 and 50 ms;
  - a stop from another thread at point *i* of the wait and the signal at every later
    point *j*, at None and at 50 ms, while a second waiter with no limit waits the whole
    time;
  - a real signal from another thread ending a wait of None and of 30 s (skipped on
    Windows, which can't interrupt a lock wait);
  - `_Closed` with its lock kept by an interrupted waiter, while another waiter is blocked
    with no limit;
  - `set()` from 8 threads at once, with 4 waiters;
  - each of the four hosts: a real opened endpoint under `codex_host.main`,
    `opencode_host.main`, `acp.host.main` and `claude_host.main`, with the SIGTERM at
    every opcode of the host's first wait. Each host must return 0, call its stop once
    with its own reason, have that stop finish, and leave the end readable.
- `packages/turns/CHANGELOG.md`: one bullet under Unreleased.

No older assertion changed. No test was changed or removed.

### Red at the base, green at the tip

With endpoint.py at the base and the new tests in place:
`uv run --locked python -m pytest packages/turns/tests/test_endpoint_end.py -n 2` gave
**17 failed, 2 passed, 15 errors in 171.8 s**. The red lines:

- `test_a_signal_anywhere_in_a_wait_before_the_end_leaves_the_stop_free[0-lines]`:
  `E AssertionError: the endpoint's stop hung`. Six tests fail this way, and five fail
  with `a later wait hung`.
- `test_each_host_stopped_anywhere_in_its_wait_ends_whole[_codex_main]`:
  `assert (0, ['the Codex host was stopped (SIGTERM)'], False) == (0, [...], True)`, the
  host's stop hung. OpenCode, ACP and Claude fail the same way.
- The second waiter did not read the end: `False != True`, in four tests.
- The two `_Closed` unit tests: `module 'moxi_turns.endpoint' has no attribute '_Closed'`.
- The 15 errors: the fixture's bounded teardown, `an endpoint did not end`.

The only two tests that passed at the base are the real-signal-from-another-thread ones:
a signal during the blocking acquire ends the wait cleanly.

I also ran a scratch point-by-point probe, a real `_Life` with a SIGTERM at each opcode of
one `wait(0.001)`, not committed:

| Wait | Points | Stop's `set()` hangs | `RuntimeError: release unlocked lock` | Clean `_Stopped` |
|---|---|---|---|---|
| `threading.Event` (base) | 148 | 16 | 20 | 112 |
| `_Closed` (tip) | 72 | 0 | 0 | 72 |

**The Claude host, confirmed.** I ran a scratch test (not committed) of `claude_host.main`
at the base, with a SIGTERM at each opcode of its wait. At 20 of the points (84–92 and
111–121), `RuntimeError: release unlocked lock` left `main`, and the endpoint's stop was
never called. The cause of this is what the reading said: the host catches only
`_Stopped` and `(StartError, CommandFormError, OSError)`, and has no `finally`. Its `_Life`
was also left armed: in the test run, its retry thread went on signalling the main thread
until the test disarmed it. With the repair, no point of the wait raises anything but
`_Stopped` in any host.

### The count of the wait alone

This is probe.md's zz_leak.py rewritten as a scratch script, not committed: 5000 tries, a
real `_Life`, a real SIGTERM from another process at a random moment in 0–4 ms, a 1 ms
poll. After each try, the script calls `set()` with a bound, and then a wait with no
limit.

| Shape | Stop's `set()` hangs | `RuntimeError` | Load |
|---|---|---|---|
| `threading.Event` (as shipped) | 2 of 5000 | 0 of 5000 | 0.10 |
| `_Closed` (the tip) | 0 of 5000 | 0 of 5000 | 0.66 |

The base figure is lower than cause.md's 9 and 3 of 5000 on Linux, on another Python
patch release and on an idle machine. It is still not 0.

### Tests and checks, with counts

| Run | Where | Result |
|---|---|---|
| turns' whole suite at the base (baseline) | here | 1 failed, 8261 passed, 46 skipped, 794.7 s |
| new tests at the tip (first run, one process) | here | 19 passed, 225.3 s |
| test_endpoint_end, test_host_life, test_codex_console, test_codex_host_entry at the tip | here | 198 passed, 1 skipped, 137.3 s |
| test_endpoint_end.py five times at the tip | here | 19 passed each time (87.2–89.5 s) |
| turns' whole suite at the tip | here | **8281 passed, 46 skipped, 0 failed, 802.5 s** |
| `moxi-dev check --only names` / `refs` / `pronouns` / `machine`, packages/turns | here | pass |
| `ruff check` on the touched files | here | pass |
| `moxi-dev check --only lint packages/turns` | here | pass (sync, lint, deptry) |
| `moxi-dev check --static` at a6df6c495 | here | exit 0, every step pass |

- The one red test at the base was
  `test_guards_one_call.py::test_a_guard_whose_modules_do_not_load_leaves_the_others_to_judge[rows1-True]`:
  `assert 'the other guard refuses' in ''`. It was green at the tip and has nothing to do
  with the wait. Note that endpoint.py was edited in the tree about 4 minutes into that
  baseline run. Tests that started subprocesses after that point loaded the new file.
  This one may have been one of them. I did not run it again at the base.
- `--static` compares with `main`. This clone's local `main` is far behind the base, so
  for that run I pointed the local `main` at cb0340c and put it back afterwards. Its pick
  read "packages: none"; the lint of turns ran on its own, above.
- Browser tests: none run. No page was touched.
- The forced-signal tests take time: the stop-then-signal pair test takes about 25 to
  47 s at `-n 2` here, and the file about 90 s in all.

### What the next slice must know

There is no next slice. `_Closed` is private to endpoint.py. If another wait in turns
needs the same property, it should use this class, not another Event (see the launch
phase, below).

## The launch phase

A `_Stopped` can rise anywhere in a launch, because `_Life` is installed before the launch
starts. I looked at the launch path of the four hosts: `Endpoint.prepare` and `open`,
`codex._launch`, `CodexHarness.start`, and the Claude host's `prepare`, `harness.start`
and `open`. I looked for waits whose lock is taken or let go by Python code, which means
`threading.Event`, `Condition`, `queue.Queue` and `concurrent.futures.Future`. A plain
`Lock` or `RLock` used in `with` is C code at both ends and leaves no gap. What I found:

1. **`Endpoint.open`: `ready.result(timeout=OPEN_WAIT_S)`.** This is the `Condition`
   (an RLock) of a `concurrent.futures.Future`. It is in the path of every host.
   - If the signal lands in that Condition's enter or exit, the main thread keeps the
     RLock. The serving thread's `ready.set_result` then blocks for good, and its loop
     never runs.
   - `open`'s own `except BaseException` then calls `_close_server`. That waits its full
     `OPEN_WAIT_S` (10 s) for the loop thread, because the loop can't run the close.
     Then `open` turns the `_Stopped` into `OSError("cannot serve …")`.
   - The host reports a failed launch and exits 1 after about 10 s. It does not hang.
   - Separately, and also at the base: a `_Stopped` that lands in `ready.result`, with no
     lock kept, also becomes that `OSError`. So a stop during `open` reads as a failed
     launch.
   - How likely: only a stop during `open`'s wait for the server, which is a few
     milliseconds long, and only in the few microseconds of the gap. This is far rarer
     than the fault this build fixes.
2. **The Codex host with a window: `CodexHarness.start`'s
   `while not self._accepted.wait(0.05)`.** This is the same shape as the host's wait, but
   polled every 50 ms, so 10 times as often.
   - If the lock is kept, the supervisor thread's `_accepted.set()` (codex.py, in the
     load) blocks for good. The stop still ends: `harness.close()` joins the supervisor
     with a 2 s bound. The cost is a 2 s delay and a stuck daemon thread. There is no
     hang.
   - The twin (`RuntimeError`) makes `_launch` stop the endpoint, and the host print "the
     Codex launch failed: release unlocked lock" and exit 1.
   - How likely: by cause.md's estimate of 6–7 µs of gap per wait, about 1 in 7,000 of the
     stops that land during a windowed launch's wait for its first load.
   - The mend is one line, `self._accepted = _Closed()`, but it makes codex.py use a
     private class of endpoint.py and changes the type of a harness attribute that tests
     read. The stop needs nothing that is kept here, so I left it. It is a call for the
     lead.
3. **`codex._launch`'s `with _HOSTS_LOCK:`** is a plain Lock: no gap.
4. I did not follow every `with self._cond` (a Python-level Condition on the endpoint's
   RLock) that the launch passes through. If the main thread keeps that RLock, its own
   `stop` re-enters it and goes on. A thread that the stop waits for could block on it.
   I found no such case by reading, but I did not prove that none exists.

Nothing of the launch phase was mended.

## Decisions the scope left open

- **The wait checks its flag every 0.1 s instead of relying on the lock alone.** Weight:
  small. This is what makes the weak place the lead named harmless. The cost is one
  wake-up every 0.1 s for a wait with no limit or a long one. No caller in the source
  waits with no limit; the hosts poll at 0.5 s or less. It forecloses nothing.
- **`set()` is made once-only by `list.pop`, not by a lock**, so that the stop takes no
  lock. Weight: small. It forecloses nothing.
- **The Claude host gets no new `except RuntimeError`.** The repair removes the cause, and
  catching more there would change how other failures end. Weight: small. It forecloses
  nothing; a lead may still want the host to stop its endpoint on any exception.
- **The launch phase is described, not mended** (above). Weight: medium for the Codex
  window wait. It forecloses nothing.
- **The forced tests use `sys.settrace` and `signal.raise_signal`.** A trace event is at
  least as fine as the places where CPython runs a handler, so the tests try more places
  than a real signal can land, not fewer. Both work on Windows. Only the test of a signal
  from another thread is skipped there. Weight: small.
- **The commit message has no blank line between its subject and its body.** It was
  pushed before I saw this, and a pushed commit is not amended, so the subject line as git
  reads it is the whole first paragraph. Weight: cosmetic. The lead may reword it at
  merge.
- No switch was added, and there is no deploy step.

## The cloud session

- **The notes copy:** at /home/user/moxi-notes, beside the moxi checkout. 845M, 40164
  files. The clone was already there at my first command, so I can't tell how long it
  took.
  - Files I read, all in notes/designs/host-stop-leaves-no-lock-held: cloud-prompt-b1.md,
    brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md (the same as the copy in the
    base brief), cause.md, probe.md, lead-notes.md, slices-b1.txt, and the head of
    round-note.md.
  - Files I was sent to that were missing: none. The probe's patch and logs under the
    lead's tmp folder are named in cause.md, but probe.md holds the patch, and I needed
    nothing else from them.
- **What this session could not do that a builder on the lead's computer does:**
  - No `moxi rounds` commands: claim, next, check, merge-target, finish and switch. There
    is no round store here.
  - No runs on mini-2 (Windows) or mac-1 (macOS), and no `moxi remote run`.
  - No `moxi repo rules` and no Commit-Check trailer. I committed in the repo's style with
    `[skip ci]` as the last line.
  - No skills. I used CONTRIBUTING.md for the naming, the CHANGELOG and the sorted-list
    rules. Nothing I added goes into a marked list, and the names check passed.
- **What I installed or worked around:**
  - `/etc/uv/uv.toml` native-tls, the `checker` user, copies of uv and of the CA bundle,
    and the chown and safe.directory: under a minute.
  - tini from apt: about a minute.
  - Playwright and Chromium: not needed, since no browser tests were due.
  - The local `main` ref, moved for `--static` and put back: about 4 minutes of run time,
    twice.
- **Times (UTC):** first command 2027-01-01 04:45:23. The last push is this report's
  commit, a few minutes after 05:45. Test and check runs took most of the wall time:
  about 45 minutes of the roughly 60, most of it in the two whole-suite runs (13 min each)
  and the five repeats (7.5 min).
- **Token count**, taken at 05:43:39 UTC from
  /root/.claude/projects/-home-user/9bcfb392-105d-52cb-af59-ebf3976f90f9.jsonl, each
  message id counted once:
  - input_tokens: 174
  - cache_read_input_tokens: 11,830,310
  - cache_creation_input_tokens: 148,222
  - output_tokens: 57,497
  - requests: 91

## Hand-in

state: done
left: none
owed: the macOS run, `moxi remote run mac-1 -- uv run --locked python -m pytest packages/turns/tests/test_host_life.py packages/turns/tests/test_codex_console.py packages/turns/tests/test_codex_host_entry.py packages/turns/tests/test_endpoint_end.py -n 2`
owed: the Windows run, `moxi remote run mini-2 -- uv run --locked python -m pytest packages/turns/tests/test_host_life.py packages/turns/tests/test_codex_console.py packages/turns/tests/test_codex_host_entry.py packages/turns/tests/test_endpoint_end.py -n 2`
owed: five repeats of the new tests on macOS and on Windows, `moxi remote run mac-1 -- sh -c 'for i in 1 2 3 4 5; do uv run --locked python -m pytest packages/turns/tests/test_endpoint_end.py -n 2 || exit 1; done'` and the same on mini-2 in PowerShell
owed: the check at the tip, `moxi rounds check moxi/host-stop-leaves-no-lock-held B1 --wait`, by the lead or the queue
owed: the merge into main, queued by the lead after the check; the builder was to finish, and hands in instead

S1 is built in a6df6c495, on top of base cb0340c765. It was red at the base and is green
here. The launch-phase findings are described, not mended. The Codex window's
`_accepted` wait is the one worth a lead's call. Nothing is left uncommitted in the tree.

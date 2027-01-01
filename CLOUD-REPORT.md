## Fix pass (hsl-b1-f1)

Branch `claude/cloud-build-hsl-b1-f1`, from d95e86454 (the first builder's tip; on the
lead's computer, 8679aa39c8). No merge of main, as the brief's note says. One package:
packages/turns. The changes are to tests only: packages/turns/tests/test_endpoint_end.py.
Every run below is on the cloud sandbox: Linux, 4 cores, CPython 3.12.3, as a non-root
user, at `-n 2` unless said otherwise.

- **L1 (minor): fixed in 296d2e696.** New test
  `test_each_host_signalled_again_anywhere_in_its_stop_ends_whole`, with one case for each
  of `_codex_main`, `_opencode_main`, `_acp_main` and `_claude_main`. It sits beside
  `test_each_host_stopped_anywhere_in_its_wait_ends_whole` and uses that test's kit:
  `_Hosted`, `_installed`, `_each_point`, `_in_thread`, the `endpoints` fixture and the four
  `run` functions.
  - The first SIGTERM is raised at the first trace event of the host's wait.
  - The host's stop then runs the real `Endpoint.stop` in the main thread, as the host
    runs it. A tracer on the frames of `Endpoint.stop` alone raises the second SIGTERM at
    line *k* of the stop. Trials go *k* = 0, 1, … until the stop has fewer lines. That is
    35 lines of the stop in each host. The moment comes from an event in the stop, not
    from a wait for a time.
  - Each trial asserts the same things as the one-signal test:
    - the host returns 0;
    - its stop was called once, with the host's own reason;
    - the stop finished (`wait_closed(0)` is True);
    - a wait with no limit on another thread reads the end within 10 s;
    - the first signal did land in the host's wait.
  - The bound: a hang here would hold the main thread, which a bounded thread join can't
    reach. So the test has its own `pytest.mark.timeout(240, method="thread")`, as turns'
    other timed tests do. A hang ends the worker, and the test fails.
  - **It fails without the fix, proved by mutation.** L1 asks for a test, not code, so
    there is no code fix to take away. To show the test can fail, I changed `_Life._on_signal`
    (in the tree only, then put it back) so that it raises whatever its state. All four
    cases failed with `_Stopped: SIGTERM` out of `main`. The test is green with the code
    as it is.
  - What that mutation also showed: two guards protect the stop. One is `disarm()`. The
    other is `_on_its_way()`, which is true because every host calls its stop inside
    `except _Stopped:`, while the first `_Stopped` is still alive. If I remove only the
    `_ended` check, the test stays green, because the second guard still holds. That is
    the code as it is, not a gap in the test.
- **A second commit, beyond L1: 1dcf6b97c. It is a decision for the lead and can be
  dropped on its own.** The five repeats found that the first builder's
  `test_each_host_stopped_anywhere_in_its_wait_ends_whole[_opencode_main]` **hangs**
  (not my new test):
  - It hung in 1 run of 8 of the pair and in **5 runs of 12** of that test alone at
    `-n 2`. It was green 6 runs of 6 with no xdist. It hung in the same way at
    d95e86454: those 12 runs had the new test deselected, and the old test was
    unchanged.
  - I found the cause with a temporary probe in `_Life._retry`, reverted and not
    committed. The forced SIGTERM landed in a `WeakKeyDictionary` weakref callback that ran
    in the main thread during the traced wait. Python drops a raise there as
    "unraisable". The host's life is built to raise again once nothing carries the
    dropped one. But pytest 9's unraisable-exception plugin keeps that exception in a
    deque until the test ends. So `_on_its_way()` stayed true, nothing raised again, and
    the host looped in `wait_closed` for good.
  - This is a fault of the test environment, not of the code. Python's own hook does not
    keep the exception.
  - The mend is one `monkeypatch.setattr(sys, "unraisablehook", lambda _args: None)` in
    that test, as test_host_life.py already does. Afterwards: **12 of 12 green.**
  - It is a test-only change outside the slice. It is committed apart so that the lead
    can keep it or drop it.
  - The other forced-wait tests of the file could meet the same drop in principle. They
    assert on `stopped` and would fail rather than hang. I saw no such failure, and I left
    them alone.
- Citations moved: none. No code changed. No switch, no deploy step.
- New tip: see the Hand-in section. It is 1dcf6b97c for the code, and this report's
  commit goes on top.

### Runs, with counts (all on the cloud sandbox)

| Run | Result |
|---|---|
| new test, first run | 4 passed, 7.8 s |
| new test with `_on_signal` made to raise always (mutation) | 4 failed |
| new + old host tests, repeats at `-n 2` (296d2e696 tree) | runs 1–2 green, run 3 hung (the old test, by run 4's dump) |
| the same, 8 repeats with full logs | 7 × 8 passed (24–26 s); 1 × 1 failed, 7 passed: the old OpenCode case hung |
| the new test across all those repeats | 10 of 10 runs green, all 4 cases each time |
| old host test alone, 12 repeats, before the mend | 7 green, 5 hung (the OpenCode case each time) |
| old host test alone, 12 repeats, after the mend (1dcf6b97c) | 12 of 12 green |
| turns' whole suite at 1dcf6b97c | **8285 passed, 46 skipped, 0 failed, 921.8 s** (tests/test_contract.py included) |
| turns' browser tests, Chromium, `-m browser -n 2` | **86 passed, 176.5 s** |
| `ruff check` test_endpoint_end.py | pass |
| `moxi-dev check --only names packages/turns` | exit 0 |
| `moxi-dev check --only lint packages/turns` | sync pass, lint pass, deptry pass, exit 0 |
| `moxi-dev check --static` at 1dcf6b97c | exit 1: every step passes except `tags`, which fails only on "CLOUD-REPORT.md:6: tag 'L1'" |

- `--static` notes:
  - Its only red is this report file, which must name the finding by its id. Nothing in
    code, tests or commit prose has a tag.
  - It reads "packages: none" against the local `main`. So, like the first builder, I
    pointed the local `main` at cb0340c for the run and put it back afterwards
    (5aa1c27b2). Lint of turns ran on its own, above.
- `ruff format` is not used here: the base file differs from it just as much.

## The cloud session

- **The notes copy:** at /home/user/moxi-notes, beside the checkout. 849M, 40275 files (not
  counting .git). It was there at my first command, so I can't tell how long its clone
  took.
  - Files I read, in notes/designs/host-stop-leaves-no-lock-held:
    cloud-prompt-hsl-b1-f1-fix.md, cloud-brief-hsl-b1-f1-fix.md,
    verify-b1-hsl-b1-vb1.md and b1-build.md.
  - Files I was sent to that were missing: none. The brief cites comms messages and the
    lead's helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh). None are here, and
    I needed none of them.
- **What this session could not do that a builder on the lead's computer does:**
  - No `moxi rounds` commands (claim, next, check, merge-target, finish, switch).
  - No runs on mini-2, mac-1, mini-1 or mac1-vm, and no `moxi remote run`.
  - No `moxi repo rules` and no Commit-Check trailer: the commits end in `[skip ci]`.
  - No commit skill. I read CONTRIBUTING.md and followed git log for the style. The rule
    on sorted lists has no bearing here: I added no list entries.
- **What I installed or worked around:**
  - uv native-tls, the `checker` user, copies of uv and of the CA bundle, chown and
    safe.directory: under a minute.
  - tini from apt: about half a minute.
  - Chromium: I linked /opt/pw-browsers revision 1243 under the name of revision 1248,
    which Playwright asks for. Under a minute.
  - The local `main` moved for `--static` and put back: about 4 minutes of run time.
  - A foreground run that hung was cut by its bound, and its output was lost. I then ran
    the repeats detached, with full logs. The hang hunt took about 25 minutes.
- **Times (UTC):** first command 2027-01-01 06:28:14. The last push is this report's
  commit, just after 07:28. Test and check runs took about 50 of the roughly 62 minutes.
- **Token count**, taken at 07:27:45 UTC from
  /root/.claude/projects/-home-user/dffb5d72-7901-53f7-89ba-d040aee1c1f8.jsonl, each message
  id counted once:
  - input_tokens: 140
  - cache_read_input_tokens: 7,545,107
  - cache_creation_input_tokens: 102,991
  - output_tokens: 30,208
  - requests: 74

## Hand-in

state: done
left: none
owed: the macOS run, `moxi remote run mac-1 -- uv run --locked python -m pytest packages/turns/tests/test_endpoint_end.py -n 2`
owed: the Windows run, `moxi remote run mini-2 -- uv run --locked python -m pytest packages/turns/tests/test_endpoint_end.py -n 2` (the Claude case skips there)
owed: five repeats of the new and changed tests on macOS, `moxi remote run mac-1 -- sh -c 'for i in 1 2 3 4 5; do uv run --locked python -m pytest packages/turns/tests/test_endpoint_end.py -k "signalled_again or stopped_anywhere" -n 2 || exit 1; done'`
owed: the same five repeats on Windows, on mini-2 in PowerShell
owed: turns' browser tests in Firefox and WebKit, by the lead's browser-suite command for packages/turns with `-m browser`
owed: the check at the tip, `moxi rounds check moxi/host-stop-leaves-no-lock-held B1 --wait`, by the lead or the queue

L1 is fixed in 296d2e696, with tests only. 1dcf6b97c mends a hang of the earlier host test
that this pass's repeats found. It is outside the slice, and the lead may keep it or drop
it. Nothing is left uncommitted and nothing of mine is running.

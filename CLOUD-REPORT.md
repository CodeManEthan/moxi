# Fix pass (gud-b1-f1)

Branch `claude/cloud-build-gud-b1-f1`, from ada07ebcbc (the first builder's cloud tip, the
same files as 919ddbe563 on the lead's computer). Built in a cloud session, Linux, Chromium
only.

## The merge

None. The lead's note says this fix takes no merge, and the cloud prompt forbids merging
or fetching main. `moxi rounds merge-target` was not run (no round store here).

## L20 (minor): fixed

- **What changed:** `packages/ui/tests/test_gateway_access.py`,
  `test_a_missing_file_gives_no_devices_and_one_that_cant_be_read_raises`, its last part
  only. It was `refuse(path, 1)`, then `Unread` expected. Now it is `refuse(path, 10 ** 6)`,
  so the read stays refused for as long as `windows_retry` reads again, on every system.
  It then checks `Unread` with the `PermissionError` as its cause, as before, then
  `refuse(path, 0)` and checks that the next `devices.all()` gives the device. This is the
  same way the file already does it in
  `test_no_pairing_or_sign_in_is_accepted_on_an_unread_device_file` (`refuse(path, 10 ** 6)`,
  then `refuse(path, 0)`). No product code, built file or changelog line changed. No
  assertion is loosened, and no test is skipped on Windows. One added comment line says
  why the refusal lasts.
- **Commit:** 00d5c8f23 (`ui: the unread devices file test holds on Windows too`).
- **Test:** the changed test is the test. On Linux it passed before and passes after,
  because `windows_retry` reads once there. To see the Windows way, a throwaway pytest
  plugin outside the checkout replaced `moxi.files.windows_retry` with the Windows loop it
  runs (the retry for `REPLACE_RETRY` with `POLL` sleeps), and nothing else. It was loaded
  with `-p` and is not committed. Flipping `moxi.files._WINDOWS` as a whole was tried
  first. That can't be used here: it also switches `atomic_write` to its Windows path,
  which calls `ctypes.WinDLL` and fails on Linux.
  - At the base (the old test), with the patch: **red**, `Failed: DID NOT RAISE Unread`.
    This is the failure the Windows run saw.
  - At the fix, with the patch: green, 1 passed. Its call took 1.01 s, which is the retry's
    full second.
  - The whole of test_gateway_access.py with the patch, at the fix: 87 passed. So the other
    tests that call `refuse` hold with the Windows retry too. They hold for the right
    reason: each refuses `LOOK` or more reads of a tick, and asserts what the tick keeps
    or ends, not that one read raised.
  - The changed test, 5 times under -n 2 with the patch: 5 passed (1.56 to 1.68 s). It was
    also run 5 times without the patch: 5 passed.

No Citations moved rows: no line moved that a citation names.

### Runs (this cloud sandbox, Linux, 4 cores, Python 3.12)

- `pytest packages/ui/tests/test_gateway_access.py -n 2`: 87 passed.
- The whole ui plain suite, `pytest packages/ui -n 2`, at the fix: 2334 passed, 16 skipped,
  213.75 s. This includes `tests/test_contract.py`.
- ui's browser tests, `pytest -m browser -n 2`, in Chromium, in three parts by file:
  - part A (test_browser_borders through test_browser_kit): 213 passed, 2 skipped, 216 s;
  - part B (test_browser_meter through test_browser_row): 296 passed, 373 s;
  - part C (test_browser_settings through test_testing_first_load): 234 passed, 7 skipped,
    529 s.
  - Total: 743 passed, 9 skipped, of 752.
- `moxi-dev check --only names packages/ui`: pass. `ruff check` on the changed file: pass.
- `moxi-dev check --static`: names, ruff, tags, refs, release, pronouns, times, reads and
  starts pass. **machine fail**, but only in CLOUD-REPORT.md at the commit checked
  (00d5c8f23): the first builder's report named this sandbox's test user's home folder at
  its lines 252 and 265. That report is replaced by this one, which names no home folder.
  The check said "packages: none" because it compared with this clone's main.
- `moxi-dev check --only lint packages/ui`: sync pass, lint pass (deptry clean), exit 0.

Nothing was red at the base apart from the patched probe above.

## Decisions without a skill

No commit skill and no `moxi repo rules` are here. The commit follows CONTRIBUTING.md and
the repo's log: a `ui:` subject, a plain body, no trailers, and `[skip ci]` as its last
line. It was committed under the sandbox's own git identity.

## The cloud session

- **The notes copy:** at `../moxi-notes` beside the moxi checkout, 829M, 39379 files. The
  clone was there before the first command, so its clone time can't be told.
- **Read:**
  - in full: notes/designs/gateway-unread-devices/cloud-prompt-gud-b1-f1-fix.md,
    cloud-brief-gud-b1-f1-fix.md, lead-finding-b1-win.md and scope.md;
  - in part: b1-build.md (its headings and Hand-in) and, in the moxi checkout, CONTRIBUTING.md
    (its comment rules) and the first builder's CLOUD-REPORT.md.
- **Named but not in the copy:**
  - the Windows far-run log, named in lead-finding-b1-win.md. I went on without it: the
    finding quotes the failure.
  - the helper scripts vm-suite.sh, vm-static.sh and mini2-turn.sh, named in the brief.
    The cloud prompt replaces them.
  - the comms messages the brief cites. I went on from the brief's text.
- **Not possible here:**
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - the test machines mini-2, mac-1, mini-1 and mac1-vm, and `moxi remote run`;
  - the commit step's `moxi repo rules` and its Commit-Check trailer;
  - the commit skill and the other skills;
  - Firefox and WebKit runs, the render set and a look at its pictures.
- **Installed or worked around:**
  - the uv `native-tls` config, a non-root `checker` user, uv and the CA bundle copied for
    it, and tini from apt: about 2 min together;
  - the Playwright link: Playwright asks for chromium-1248 and the sandbox has 1243, so
    `chromium-1248`, `chromium_headless_shell-1248` and ffmpeg were symlinked under checker's
    `.cache/ms-playwright` to `/opt/pw-browsers`: about 1 min;
  - flipping `_WINDOWS` failed on `ctypes.WinDLL`, so the probe patched `windows_retry`
    only: about 1 min.
- **Times (UTC):** first command 10:31:57. The fix was pushed about 10:40. Test and check
  runs took about 28 min of the wall time: the plain suite 4 min, the browser parts 19 min,
  the static check 3.5 min, the probes and lint about 1.5 min. The last push is this
  report's commit, just after 11:06.
- **Tokens,** taken at 11:05:08 UTC from this session's transcript (the newest .jsonl under
  /root/.claude/projects), counted once per message id:
  - input_tokens 64
  - cache_read_input_tokens 2224639
  - cache_creation_input_tokens 52210
  - output_tokens 10780
  - requests 34
- The run logs and the probe plugin were in the sandbox's scratch folder and go with it.

## Hand-in

state: done
left: none
owed: the changed file on Windows: `uv run --locked python -m pytest packages/ui/tests/test_gateway_access.py -n 2`
owed: ui's tests on Windows: `uv run --locked python -m pytest packages/ui -n 2`
owed: ui's tests on macOS: `uv run --locked python -m pytest packages/ui -n 2`
owed: ui's browser tests in Firefox: `uv run --locked python -m pytest packages/ui -m browser -n 2 --browser firefox`
owed: ui's browser tests in WebKit: `uv run --locked python -m pytest packages/ui -m browser -n 2 --browser webkit`
owed: the render step at the tip and the look at its pictures: `moxi rounds render`
owed: the scoped check: `moxi rounds check moxi/gateway-unread-devices B1 --wait`

L20 is fixed in one test-only commit, 00d5c8f23, on claude/cloud-build-gud-b1-f1. It is
red at the base and green at the fix when the Windows retry is played on Linux. The whole
ui suite and its Chromium browser tests are green, and names, ruff and lint pass. Static
passes apart from the old report's home-folder text, which this report replaces. No
switch, no deploy step. The finish is the lead's to queue.

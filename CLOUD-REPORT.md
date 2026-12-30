# B5 build report: connector page acts

Stage B5 of the Connector page, one package, `connector`. Branch `claude/cloud-build-upc-b5`, base
`4deba3e786c73e6bd26651a0b2cd5288feddd501` (the brief's build base `83fac67` is in its history; no
B5 slice was on it). Five slices, each committed and pushed with its tests green, then one fix the
hand-in lint found. All runs were in this cloud sandbox on Linux (4 cores), as a non-root user, in
the tests' own homes under the repo's fence.

## S1: `shut`, with the output of `moxi connector disable` pinned

Commit `212cde6f6` "connector: move disable's two steps into shut".

Built: a new `moxi_connector.shut` with `revoke_every_grant(by=...)`, which returns
`Revoked(count, row_error)`, and `switch_off(by=...)`. `cli._off` now calls both through
`cli.revoke_every_grant` and `cli._set_switch`, which keep the verb's `redirect_stdout` around their
own call. `shut` prints nothing and swaps no stream. The revoke row's failure is returned, not
printed, and the verb prints it to stderr as it did before.

The output was pinned before the move, with three new tests in `test_cli.py` over a real grants
file. They were green at the base and green after the move:
`test_disable_prints_what_it_did` (exact stdout lines, empty stderr, grants revoked by `disable`, one
`revoke` row with count 2), `test_disable_prints_a_revoke_that_failed_and_still_turns_off`, and
`test_disable_prints_a_revoke_row_it_couldnt_write`. New `test_shut.py` has 5 tests.

Runs: the connector suite at the base, 1130 passed. After S1, 1138 passed (-n 2). ruff clean, names
clean.

The next slice needs to know: `shut.switch_off` goes through `moxi.config.set_value`, which prints
the core's unit lines through `apply_units(say=print)`. In a page server those lines go to the
server's stdout, which the runner sends to stderr, its log (decision 3).

## S2: the check before a write, the status route, Revoke and Check again

Commit `c75cb7d7e` "connector: the page's Revoke and Check again, and the status route".

Built:
- A new `moxi_connector.uipageacts` with `JOBS` (ui's `loopback.jobs.Jobs`, interface 5) and these
  routes, declared in `uipage.PAGE` in sorted order:
  - `POST /api/revoke {grant, job}`
  - `POST /api/check {job}` (single)
  - `GET /api/status?job=`
- Every route has `gateway` false and none is confirmed. Acts declare `returns={}`, as services' do.
- A handler checks `job` (32 lower-case hex characters, else 400). Then it calls
  `refuse_elsewhere()`, which is `uipagehandlers.elsewhere()` over the same `places` the Door reads,
  and answers 422 with ui's line. Then it submits the job and answers 202 with the status link.
- A job id reused for another act gives 422 `REUSED`.
- Revoke decides inside one `Store.change`:
  - no file, or no such grant: `unknown`; one revoked already: `already`. Neither writes, since
    the change raises inside the update, so the file's bytes stay as they were.
  - otherwise: revoked with `revoked_by` `page` and a `revoke` row.
  - It fails as `unreadable` (ValueError), `write` (OSError) or `raised`.
- Check again uses the address the answering server gives. It is refused as `off`, `no-answer`,
  `unknown` or `no-address`. Otherwise it runs `probe.check`, a new function in `probe` that both the
  verb and the page call: the probe plus its `check` row, returning `Checked`. `cli._check` now uses
  it, and its output is unchanged.
- The status answer is the common keys plus `{job, act, phase, outcome, code, refusal, passed,
  failed, unsigned_status, steps}`.

Tests:
- `test_uipage_acts.py`, 25 tests: every Revoke outcome and code, a job id refused, a press sent
  twice, a press reused for another act, the status of an unknown job, an act from another home
  refused with nothing written, ui's own check refusing a different `XDG_STATE_HOME`, ui's check
  that can't load, every Check again refusal, passed, failed for each unsigned answer, and the route.
- `test_uipage.py` now covers the acts too: none is gateway or confirmed, and no answer, act or
  read holds a seeded secret or the text of a failed place check.
- `test_uipage_acts_server.py`: `test_the_page_server_doesnt_exit_idle_while_a_job_runs`. It runs a
  real `python -P -m moxi_ui.loopback.serve` process of a module made for the test that announces
  `moxi_connector.uipage:PAGE`, with an idle time of 0.5 s. A Revoke waits on the grants file's lock,
  which the test holds. The server stays alive through 6 idle times and the job reads `running`.
  Once the lock is let go the job ends `revoked`, and the server exits 0, idle. It passed 5 times
  out of 5 at -n 2, about 5 s each.

Runs: the connector suite passed, 1167. ruff clean. names clean after two renames (MX3).

The next slice needs to know: tests swap `uipageacts.JOBS` for a runner of their own and close it to
wait. Nothing submitted after `close` runs.

## S3: Shut off, its three steps, the switch step and what it reads after it

Commit `490b2aa79` "connector: the page's Shut off".

Built: `POST /api/shut-off {job}` (single) runs `SHUT_STEPS` in order, each whatever the one before
did. Each step is reported as it starts (`running`) and as it ends.
- `revoke`: `shut.revoke_every_grant(by="page")`. Fails as `unreadable`, `write` or `raised`.
- `switch`: `shut.switch_off(by="the connector's page")`.
  - A `ConfigError` with exit 75 is `locked`; any other `ConfigError` is `config`; any other
    exception is `raised`. An `Applied` that isn't ok is `units`.
  - Then it asks the control socket every 0.1 s for up to `SWITCH_WAIT` (5 s). It is done only on
    `nobody`. Otherwise it ends `still-on` (the server answered) or `unknown`.
- `address`: in S3, an entry is removed with `confirm` answering yes, none is `skipped`, and an
  unreadable record is `record`. Any raise is read again, and an entry gone is `done`/`gone`.
- The job ends `failed` when any step failed, else `done`.

Tests, `test_uipage_shut.py`, 14:
- A posted Shut off revokes every grant by `page`, turns the switch off, reads nobody, reports each
  step and leaves no live sign-in.
- Each step is reported as it starts and ends.
- Every revoke code, with the next steps still running.
- Every switch code, with no exception text in the answer.
- `units`, `still-on` and `unknown`, each after the full wait.
- A switch step held behind the core lock, which another process holds. The act answers 202 at
  once and reads `running` with revoke done. The switch is already written false while it waits.
- A sign-in made between the steps stays live in `/api/signins` and the page's Revoke ends it.
- Shut off is single.

Runs: all 14 passed 5 times out of 5 at -n 2, and the suite passed, 1181. ruff and names clean.

Found while building: a core lock held by another thread of the same process doesn't hold the
step, because `core_lock` is taken `nested=True`. The test holds it from a process of its own, as
an install does.

## S4: Shut off's address step, every row of its table

Commit `e9339175d` "connector: Shut off's address step codes every failure of the remove". The
hand-in fix to its tests is commit `ac004eab2`, below.

Built: `address_failure(exc, before)` reads tunnel's record again, then takes the first match:
- `record`: the record can't be read
- `unit`: the entry is gone, it was a Cloudflare one, and the error was `ApplyError` or unexpected
- done with code `gone`: any other entry that is gone
- `locked`: `LockTimeout`
- `busy`: `Busy`
- `half`: the entry is left `removing`
- `unread`: `ReadError`
- `kept`: `ApplyError`
- `refused`: `Refused`
- `raised`: anything else

tunnel's errors are known by class name (and their bases), since the connector reaches tunnel only
through its interface. `ADDRESS_FIXES` maps each code to the commands section 5 gives.

Tests, `test_uipage_address.py`, 16, against the real tunnel module (`acts`, `record`, `locks`,
`api.remove`) over a fake Tailscale provider in place of `provider.get("tailscale")` and a fake
Cloudflare step:
- removed, skipped, and gone already;
- `record` before the remove, `record` after it, `unit`, `locked`, `busy`, `half`, `unread`,
  `kept`, `refused` and `raised`, each reached for real through tunnel;
- each row's command run in that state, in process, with `--yes` (decision 12). `remove` and
  `repair` exit 0 and the entry is gone. `moxi doctor tunnel` runs and names the fault;
- every code has its commands;
- a core `LockTimeout` is read as `locked`;
- a posted Shut off with an entry takes it down, with all three steps done.

How each state was reached:
- `locked`: tunnel's lock is held by another process, and the test wraps `locks.held` with a 0.2 s
  timeout in place of its 60 s.
- `busy`: the fake's serve config flips on every read, so the plan changes twice under the lock.

Runs: 16 passed 5 times out of 5 at -n 2, and the suite passed, 1197.

## S5: `moxi connector enable` starts a server that is down

Commit `a22b2538b` "connector: enable starts a server that is down".

Built, in `cli._on`:
- After the switch it asks the control socket (`_answers`, every 0.1 s, each ask at most
  `checks.ASK_WAIT`) for up to `ENABLE_WAIT` = 5 s.
- With no answer, from a stopped or a hung server, it calls `moxi.units.restart("connector",
  ["server"])` once and asks for up to `RESTART_WAIT` = 10 s more.
- Answered after a restart, it prints `The connector's server was started again.` first, then what
  it printed before.
- Not answered, it prints the core's lines to stdout, then what the restart said, `STILL_DOWN` and
  `  fix: moxi doctor connector` to stderr, and exits 1. A restart that raises is a restart that
  said its error.
- A server that answers is never restarted.

`checks.RESTART` is now `moxi connector enable`, so the doctor's process row and `check`, `code` and
`key` name it. README (Commands) and CHANGELOG (two bullets at the top of Unreleased: enable, and
the page server's acts) say so.

Tests: `test_enable.py`, 8:
- a server that answers is left alone;
- a stopped one and a hung one are each started again once, with the line first;
- with the switch off before, enable turns it on and starts the server;
- a restart that fails, as not ok and as ok-but-still-down, ends in 1 with its words and the doctor;
- a restart that raises;
- the doctor's row names enable.

The two old `test_cli.py` enable tests gained an answering control socket. Its `fix` assertion and
the one in `test_doctor.py` now read `moxi connector enable`. All 8 passed 5 times out of 5 at
-n 2, and the suite passed, 1205.

## Hand-in checks

- Whole connector suite, last run at the tip: 1205 passed (-n 2, about 30 s).
- Connector browser tests in Chromium (`-m browser`): 1 passed (`test_browser_signin.py`).
- Tests of other packages that read the connector: 533 passed in comms (`test_api.py`,
  `test_asks.py`, `test_connector_tools.py`, `test_settings.py`, `test_steer_told.py`,
  `test_mcp_listen.py`), and 159 passed in memory (`test_connector.py`, `test_recent_sessions.py`).
- `moxi-dev check --static` at `a22b2538b`: exit 0 (names, ruff, refs, release, pronouns, machine,
  times, reads, starts all pass).
- `moxi-dev check --only lint`:
  - First run: it failed for connector, because `test_uipage_address` imported `moxi_tunnel`
    directly, which the import contract for an optional module forbids. Commit `ac004eab2` fixed it:
    the test loads tunnel through `moxi.modules.load` and takes its parts by `importlib`, as
    `test_uipage_tunnel.py` does.
  - Rerun at the fix with `moxi-dev check --only lint packages/connector`: lint pass, exit 0.
  - The same whole run also failed for moxi-dev: `tests/test_kit.py:960 DEP001 '_wmi'`. This
    branch doesn't touch moxi-dev (no diff from the base), so that failure was already there at the
    base.
- Render test: none added. This stage changes no `web/` folder, `page.py` or `pagehandlers.py`. The
  connector's page has no web build yet (that is B6).

## Decisions the design left open

1. **Revoke's `already` and `unknown` end the job `done`, not `refused`.** Only failures are
   `failed`. Weight: minor. It forecloses nothing; B8 words them from `outcome`.
2. **The status answer carries `unsigned_status`**, beside the keys section 5 lists. Check again
   gives it, and 6.5 words "got status N" from it. Minor; it adds one key.
3. **`shut` swaps no stream, but `set_value` prints the core's unit lines** to the process's stdout.
   In a page server that is its log. The design names `set_value`, so I kept it. Minor; it
   forecloses nothing.
4. **Shut off's `steps` lists only the steps that have started.** One waiting to run isn't listed.
   The confirm lines come from the Door read (6.5). Minor.
5. **An address entry gone already is `done` with code `gone`**, so the page can tell it from a
   removal ("Tunnel no longer held an address"). A skipped step is state `skipped`. Minor.
6. **`ADDRESS_FIXES`** holds each address code's commands on the server side, as data for the tests
   and the page. The status answer still carries only codes. Minor.
7. **Check again when the socket stops answering during the probe** is refused `no-answer`
   (NotServing) or `unknown` (any other IPC error), and no row is written. Minor.
8. **tunnel's errors are read by class name** over the exception's bases, because the connector may
   not import tunnel. Minor. A renamed tunnel error would fall to `raised`.
9. **The switch step's `units`** is decided before the socket is asked, and ends the step there.
   Minor.
10. **`enable` prints its started-again line before the core's unit lines** (the design says
    "first"). On a failure the core's lines still go to stdout. Minor.
11. **The real page-server test serves the connector's declaration under a module made for the
    test**, because the connector announces no page before B8. Minor. When B8 announces the page,
    the test can serve `connector` itself.
12. **The table's commands are run in the tests with `--yes`**, since a test has no terminal. A
    person at the terminal answers y. Minor.
13. **For `half`, tunnel's `repair` ends the state only when the live config is gone or still as
    applied.** When a failed removal leaves the port partly changed, repair holds the entry and
    prints a by-hand fix (`tailscale funnel --https=443 off`, then `moxi tunnel remove
    connector/mcp --forget`). That still meets rule 8 ("names what does"), but it is less than
    section 5's "repair finishes an entry left removing". The test drives the case repair finishes.
    Weight: medium, for B8's words. It forecloses nothing.
14. **An act's job id must be lower-case hex**, and the status route refuses any other with a 400.
    Minor.
15. **A job id reused for another act is a 422** with the line `This press was already used for
    another act; press again.` That is the jobs module's example (`Refused`), not a 409. Minor.

No restriction or lost capability was added. No switch was added, so none is recorded. There is no
deploy step.

## The cloud session

- **The notes copy:**
  - Where it was and its size: `/home/user/moxi-notes`, beside the checkout. 746M by `du -sh`,
    35,858 files (`.git` left out).
  - How long its clone took: I can't tell; it was there at the first command.
  - Files read in full: `notes/designs/ui-page-connector/cloud-prompt-b5.md`,
    `brief-b5-build-1.md`, `base-b5-1.md`, `note-b5.md` and `slices-b5.txt`.
  - Files read in part: `design.md` (sections 1, 3, 4, 5 with 5.2, 6.5 and 9), `lead-notes.md` (its
    B5 lines), and `b1-build.md` and `b3-build.md` (searched for B5 notes; nothing bore on B5).
- **Named but not in the copy** (I could go on without each):
  - the drawing `~/crafts/moxi-ui/pages/connector/`, named in `design.md`'s opening. It isn't
    needed: the acts aren't drawn in B5.
  - `~/tmp/fleet-helper/msg/qk-upc-b1-calls.txt`, named in `lead-notes.md`. `note-b5.md` carries
    its point (the real-process test).
  - `b5-build.md`: it doesn't exist yet, so this file stands in for it.
- **What a builder on the lead's computer does that this session didn't:**
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store
    here.
  - Windows (mini-2) and macOS (mac-1) runs and proofs.
  - Firefox and WebKit browser runs, and a render set.
  - The commit step with `moxi repo rules` and its Commit-Check trailer: commits here carry
    `[skip ci]` and no trailers.
  - The skills: module-shaping and commit aren't here. Without module-shaping, I kept the new
    public surface (`shut`, `uipageacts`, `probe.check`) in the package that uses it, with
    `__all__` and module docstrings, and followed CONTRIBUTING.md's CHANGELOG rules. I read
    CONTRIBUTING.md after S5, not before the first code as the brief asks, and checked the build
    against it.
- **Installs and workarounds:**
  - `/etc/uv/uv.toml` with `native-tls`, the `checker` user, uv and the CA bundle: about 1 minute.
  - `tini` from apt, in the background: about 1 minute.
  - Playwright asked for revision 1248 and the sandbox has 1243, so I symlinked
    `/opt/pw-browsers/*-1243` under both names in `/home/checker/.cache/ms-playwright`: about 2
    minutes.
  - One full connector run past 120 s was moved to the background by the harness; I waited for it.
- **Times (UTC):**
  - First command: 2026-12-29 23:31:29.
  - Last code push: 2026-12-30 00:15:56. This report's push follows it.
  - Test and check runs took about 14 minutes of the roughly 45 minutes of wall time: suites about
    3 min, repeats about 2 min, static 3 min, lint about 5 min, comms and memory about 1 min.
- **Tokens:** taken at 2026-12-30 00:16:02 UTC from
  `/root/.claude/projects/-home-user/f5a94520-4eef-510d-aec8-4739ec68f9eb.jsonl`, summed once per
  message id. They cover the session up to that time, not the report's own writing.

  | figure | count |
  |---|---|
  | input_tokens | 262 |
  | cache_read_input_tokens | 25,121,733 |
  | cache_creation_input_tokens | 255,633 |
  | output_tokens | 101,356 |
  | requests | 138 |

## Hand-in

state: done
left: none
owed: Windows (mini-2) run of the changed tests, in a work folder: `timeout -s INT -k 30 900 uv run --locked python -m pytest packages/connector/tests/test_shut.py packages/connector/tests/test_cli.py packages/connector/tests/test_doctor.py packages/connector/tests/test_enable.py packages/connector/tests/test_uipage.py packages/connector/tests/test_uipage_acts.py packages/connector/tests/test_uipage_acts_server.py packages/connector/tests/test_uipage_address.py packages/connector/tests/test_uipage_shut.py -n 2`, and the timed ones five times: `test_uipage_acts_server.py`, `test_uipage_shut.py`, `test_enable.py`, `test_uipage_address.py`
owed: macOS (mac-1) run of the same command, and the same five repeats
owed: the live proof of 5.2 on Linux, Windows and macOS, in a test home with a real supervisor (this sandbox has no systemd user manager, so it is owed on Linux too): `moxi install connector`, `moxi connector enable`, then stop the server's unit (`moxi services stop connector/server` where services is installed, otherwise the system's own stop of the connector's unit), then `moxi connector enable` prints `The connector's server was started again.` and `moxi connector status` shows the process answering
owed: connector browser tests in Firefox and WebKit: `timeout -s INT -k 30 1200 uv run --locked python -m pytest packages/connector -m browser --ui-browser firefox` and the same with `--ui-browser webkit`
owed: `moxi rounds check moxi/ui-page-connector B5 --wait` by the lead or the queue, at the tip

All five slices are built: S1 `212cde6f6`, S2 `c75cb7d7e`, S3 `490b2aa79`, S4 `e9339175d` with
`ac004eab2`, S5 `a22b2538b`. Nothing is uncommitted. The design puts the drawn acts, the page's
words, 5.1's security text and the announcement in B8, so none of them is here. Decision 13 (what
repair does with a half removal) is for B8's words. The brief's finish is the lead's to queue.

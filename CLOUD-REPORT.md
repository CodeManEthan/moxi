# B1 fix pass: tunnel-person-yes (cloud session)

Branch `claude/cloud-build-tos-b1-f1`, from `1ef9acedf0d9ea004ee626a5c0d963ff7b4cca74` (the first builder's tip on
`claude/cloud-build-tos-b1`; its code is the brief's `e4f3659c37`). Every run below was on Linux (this cloud
sandbox, 4 cores, Python 3.12), one pytest run at a time, at most `-n 2`.

## Fix pass (tos-b1-f1)

Merge: none. The lead's note says no merge of main, and the cloud prompt forbids it, so nothing came in and no
finding's code moved under the fix.

Commit `c27f280ec` (tunnel: an act gives the yes back only when it changed nothing).

- **L38** (fixed). `_Act` now has a `changed` flag and a `changing()` call. The act calls `changing()` itself
  before each call that changes the record, a pending copy, Tailscale or cloudflared. `_Act.commit` calls it before
  `record.commit`, so a record write that fails half way also counts as a change. `_run` gives the yes back only
  when `act is None or not act.changed`. Before, the test was `act.last is None`, so it looked only at record writes.
  `changes.notify` still keys on `act.last`. The calls I looked at in `acts.py`, each now preceded by
  `act.changing()` (or reached only after an `act.commit`, which marks it):
  - `_do_add`: `record.write_pending`, `record.delete_pending` (the port changed under it), `ts.remove_copy`,
    `record.rename_pending`, `ts.apply`.
  - `_fail`: `act.commit` (restore or detail), `record.rename_pending`.
  - `_do_add_cloudflare`: `act.commit` (with the Cloudflare step), `cf_.Cloudflare().apply`.
  - `_do_switch`: `act.commit`, `cf_.Cloudflare().apply`, `ts.remove`, `ts.apply`. `_fail_switch` and `_rollback`
    and `_restore` reach the record only through `act.commit`.
  - `_do_remove`: `act.commit`, `ts.remove`. Its undo branch: `act.commit`, then `_settle`.
  - `_drop`: `act.commit`, `cf_.Cloudflare().remove`, `ts.remove`.
  - `_settle`: `record.delete_pending` (no naming entry, and after the undo commit), `ts.remove_copy` (the finishing
    branch, which is the finding's path), and `record.rename_pending` (finished, and nothing or our own left).
    `_hold` writes only through `act.commit`.
  - `_finish_switch_from_tailscale`: `ts.remove`. `_finish_remove`: `ts.remove`.
  - `_cloudflare_step`: `cf_.step()`, which can write `cloudflared.yml` and move the unit even when it gives back no
    record.
  - `_repair_cloudflare`: `act.commit`, then `_cloudflare_step`.
  - `_reapply`: `act.commit`, `ts.apply`. `_move`: `act.commit`, `ts.remove`, `ts.apply`.
  - Read only, so not marked: `ts.serve_config`, `ts.host`, `ts.status`, `declare.read`, `record.read`,
    `record.read_copy`, `record.listing`, and `record.event` (the event log, which is no record or provider state).

  Tests, in `tests/test_requests.py`:
  - `test_a_repair_that_failed_after_finishing_a_replace_keeps_the_yes_used`: a `--replace` is stopped after its
    `applying` commit. `repair --request` then settles the copy (`remove_copy` runs and its own read answers), and
    repair's next fresh `serve_config` raises. The yes stays used and nothing frees it. Without the fix it fails:
    `door.named("free") == [('free', 'tunnel', 'r1')]`.
  - `test_a_repair_that_failed_before_any_change_gives_the_yes_back`: `repair --request` on a missing entry, whose
    first read under the locks raises. No Tailscale change, the same record, and the yes is freed and still
    `allowed`.
- **L39** (fixed: the gap was tests only, so no code changed). The module-level `LOAD_LAUNCHER` in
  `tests/test_requests.py` keeps the real `asking.launcher`, captured at import before the autouse fixture stands in
  for it. The fixture still stands in for it in every other test. A stand-in `moxi-launcher` distribution is written
  on the `site` fixture, so `moxi.modules.load` runs for real against it and no real launcher is loaded or called.
  Tests:
  - `test_the_launcher_at_its_interface_with_every_call_is_asked`: interfaces {11, 12} with every call in `CALLS`
    give its API.
  - `test_an_older_launcher_is_none_to_ask`: interface 11.
  - `test_a_launcher_that_lacks_a_call_is_none_to_ask`: interface 12 without `use_approval`.
  - `test_a_launcher_whose_load_raises_is_none_to_ask`: the reason is given on one line.
  - `test_an_unfenced_write_in_the_launchers_load_passes_through`: `UnfencedTest` is raised.

  A check that the tests catch errors: I removed the `UnfencedTest` re-raise, dropped the `CALLS` check and loaded
  with no interface. Three of the five failed (older, lacks a call, unfenced). The other two pass whatever those
  three lines do.
- **L40, L41**: no action, as the note says. Nothing changed for them.
- Citations moved: none. README, CHANGELOG and docstrings are unchanged: the README's "An act refused before it
  changed anything gives the yes back" now holds as written, and the change is inside the Unreleased entry B1 added.
- No switch, no deploy step, no new restriction or lost capability.

Runs (Linux, this sandbox):
- At the base, the first builder's runs give tunnel 425 passed. I didn't run it again here.
- `tests/test_requests.py` with the fix: 39 passed (18 s). Without the `acts.py` change, the two new repair tests
  give 1 failed (L38's) and 1 passed.
- tunnel whole: **432 passed** (200 s, `-n 2`), with `test_contract.py` among them. tunnel `-m build`: 1 passed
  (10 s). tunnel has no browser tests (none marked `browser`).
- The seven new tests five times, `-n 2`: 7 passed each time (4.7 to 5.0 s). They start the fake `tailscale`.
- `moxi-dev check --only names packages/tunnel`: exit 0. `ruff check packages/tunnel`: all checks passed.
  `moxi-dev check --only lint packages/tunnel`: `tunnel | sync pass | lint pass | exit 0`.
- `moxi-dev check --static`: exit 1. Every step passes but `machine`, which refuses only the first builder's
  `CLOUD-REPORT.md` (lines 156, 157 and 202 name this sandbox's test user's home folder). This report replaces that
  file and names no home folder. The line for the code commit was `commit c27f280ecb96 | tags pass | refs pass |
  names pass | ruff pass | release pass | pronouns pass | machine fail | times pass | reads pass | starts pass`.

New tip: `c27f280ec` for the code. This report's commit (`cloud report [skip ci]`) comes after it.

## The cloud session

- **The notes copy**: `../moxi-notes`, beside the checkout. It is 835M with 39705 files (`git ls-files` and
  `find` agree). I can't tell from here how long its clone took. I read:
  - `notes/designs/tunnel-own-servers/cloud-prompt-tos-b1-f1-fix.md`
  - `cloud-brief-tos-b1-f1-fix.md` (whole)
  - `verify-b1-tos-b1-vb1.md` (whole; it has no probes beyond its text)
  - `b1-build.md` (whole)

  No file I was sent to was missing, and no picture was named.
- **What a builder on the lead's computer does that this session could not**, each from the brief:
  - The `moxi rounds` commands (claim, next, check, merge-target, finish, switch).
  - `merge-target` (the note said no merge anyway).
  - The helper scripts `vm-suite.sh`, `vm-static.sh` and `mini2-turn.sh`, and the mini-1, mac1-vm, mini-2 and mac-1
    runs.
  - The commit step's `moxi repo rules` and its Commit-Check trailer. The commit has no trailers and ends in
    `[skip ci]`.
  - The commit and module-shaping skills. Without them I followed CONTRIBUTING.md:
    - `changing()` is a method that says what it does;
    - no bool parameter was added;
    - nothing went into a shared list;
    - no CHANGELOG line, since the fix is inside B1's Unreleased entry and makes the README true.
- **Installed or worked around**:
  - About 1 minute: uv's `native-tls` in /etc/uv/uv.toml, the `checker` user, uv and the CA bundle in /usr/local,
    tini from apt, and `safe.directory` for the checkout.
  - About 1 minute: the first `uv run` built the workspace.
  - About 2 minutes in all: each `moxi-dev` run with the scratch HOME rebuilt the environment.
  - Commands that ran past 2 minutes were moved to the background by the harness, and I waited for each. The static
    check and lint ran detached with a log, as the prompt says. Nothing of mine is still running.
  - Playwright's Chromium wasn't needed: tunnel has no browser tests.
- **Times (UTC)**: first command 14:11:39, last push about 14:37 (the report commit). Test and check runs took
  about 15 minutes of the wall time: suite 3.5, names 2.5, static 5.5, lint 1, repeats and short runs 2.5.
- **Tokens**, taken 14:34:38 UTC over 52 requests: input 99, cache read 5,583,509, cache creation 114,309, output
  22,384.

## Hand-in

state: done
left: none
owed: tunnel's whole suite on macOS: ssh mac-1, in ~/moxi-work/<job id>: uv run --locked python -m pytest packages/tunnel -n 2
owed: tunnel's whole suite on Windows: ssh mini-2, in $HOME\moxi-work\<job id>: uv run --locked python -m pytest packages/tunnel -n 2
owed: tunnel's changed test file on Windows and macOS, the five repeats: uv run --locked python -m pytest packages/tunnel/tests/test_requests.py -n 2 (five times)
owed: the scoped check at the tip: moxi rounds check moxi/tunnel-own-servers B1 --wait
owed: moxi-dev check --static at the report's tip (its machine step refused only the old CLOUD-REPORT.md, which this commit replaces)
owed: the live refusals of section 7 on Linux, macOS and Windows, as b1-build.md's Hand-in writes them (unchanged by this pass)

The fix touches only `packages/tunnel` (`src/moxi_tunnel/acts.py` and `tests/test_requests.py`). It made no real
call to Tailscale, cloudflared or the launcher, and sent no request to a person.

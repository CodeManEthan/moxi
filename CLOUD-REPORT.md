# b1-build: launchd-install-again, stage B1

Written in a cloud session in place of b1-build.md in the round folder. One slice, one package: packages/moxi.

## Slice 1: the whole of scope.md

Commit: `cd56775b2` on `claude/cloud-build-lia-b1` (base 0ea338773ce6fd3e396a292be76bc690f43bc0fe).

The commit message has no blank line after its subject, so git reads its first paragraph as part of the subject. It was pushed before I saw this, and a pushed commit is not amended. The lead may want to fix the message when the branch lands.

### What changed

- `units/_load_again.py`: new `gone(listed)`, the one wait. It reads the domain every `POLL_S` until the label is gone, for at most `UNLOADED_WAIT_S` (5 s). The detached restart now uses it too. If the label is still listed at the bound, the restart fails with the label and `moxi install <module> --units-only`, and bootstraps nothing. Before, it bootstrapped anyway.
- `units/_launchd.py`:
  - `_unload` is now `_boot_out` plus `_left` (the wait). Every bootout of the backend waits: `_write` for a changed unit, the new `_remove` for a removed unit (also used by uninstall), the `stop` and `disable` acts, and `stop_id`. A bootout of a label that was not loaded does not wait.
  - At the bound the step fails with "`launchctl bootout gui/<uid>/<label>` failed: <label> was still loaded 5 s after its bootout; launchd may still be ending it". It never reports ok. A changed unit's plist is still written, with the remedy "once the job has ended, `moxi install <module> --units-only` loads it". A removed unit's plist is still deleted. `disable` still sets the override after a bootout that was sent.
  - `_load`: a bootstrap refused while the label is listed now waits by the same `gone`. If the label goes, the plist is bootstrapped again and that answer counts. If it is still listed at the bound, the job stays loaded and the start is done.
  - New `loads_kept = True` and `_load_kept`. A `keep` of a unit declared enabled whose label is not in the domain read, and which the domain does not list disabled, is bootstrapped from its plist with the line "<label> was not loaded; loaded it from its current plist". One `print gui/<uid>` serves every unit (`_domain`, which also returns the disabled block).
- `units/_apply.py`: a `keep` goes to the backend without `restart` only where the backend has `loads_kept` (`_loader`). systemd and Task Scheduler don't have it, so nothing changes for them. `units/_backend.py` documents the optional attribute. It is left out of the runtime-checkable Protocol on purpose, because adding it would break `isinstance` for the other backends.
- `_settle.py`:
  - `--units-only` adds to its current line: "…nothing was written, and the 1 that the supervisor had not loaded was loaded".
  - `--setup-only` runs `_load_current` after SETUP, and also when the module declares no SETUP. It plans the module, applies only the keeps, writes nothing, and a failed load makes the exit 1.
  - `install.py` docstrings are updated to match.
- `doctor/_run.py`: a launchd unit that is `inactive` with detail `not loaded` and is not listed disabled now reads `inactive (not loaded)`, with the problem "… is not loaded". Its fix is the words "Load the background jobs for <module> again" plus the command `moxi install <module> --units-only`. Every other `inactive` keeps its log path.
- README (how a unit is brought back, and the wait on macOS) and CHANGELOG (Unreleased).

### Why no path is left without the wait

The wait sits in the bootout itself (`_left`), not in the start. So every path that boots out and then loads finds the label gone before it moves on, whether the load comes from this process or another:

- a changed unit: bootout, then write, then bootstrap
- stop, then start
- disable, then enable
- a remove or an uninstall followed by an install
- the restart while a put-back's mark counts (`_load_again`)

A bootout made outside Moxi (by hand, or by an older Moxi) is covered by `_load`'s own wait.

### Tests

Added, all with the stand-in launchd. `FakeLaunchctl` gained `lingers` and `ending`: a label stays listed for N domain reads after a bootout, or forever with -1. Bounds are patched to 0.3 s and the poll to 0.01 s, so there is no fixed sleep and no test waits out the real bound.

In `test_units_launchd.py`:
- test_a_changed_unit_waits_for_its_old_job_to_go_before_its_bootstrap
- test_a_start_right_after_a_stop_finds_the_label_gone_and_loads_it[0-4]: five stop/start pairs in each of five cases
- test_an_uninstall_then_an_install_at_once_loads_the_new_unit
- test_a_label_that_never_goes_fails_the_change_with_its_plist_written
- test_a_label_that_never_goes_fails_a_stop_a_disable_and_a_remove
- test_a_start_during_a_bootout_by_hand_waits_and_loads_the_plist_again
- test_a_bootstrap_refused_with_exit_5_while_the_label_stays_is_already_loaded
- test_a_bootstrap_that_fails_after_the_label_went_fails_the_start
- test_a_current_unit_that_is_not_loaded_is_loaded_again_by_apply
- test_each_install_loads_a_current_unit_launchd_has_not_loaded[install, units-only, setup-only]
- test_a_setup_only_whose_load_fails_exits_1
- test_units_that_must_stay_down_stay_down (enabled = false)
- test_a_unit_the_person_disabled_or_a_hold_disabled_stays_down
- test_a_daemon_whose_switch_is_off_stays_down
- test_a_loaded_keep_daemon_is_left_alone
- test_a_failed_domain_read_loads_nothing_and_fails_no_keep

In `test_doctor_run.py`:
- test_on_launchd_a_unit_written_and_not_loaded_is_fixed_by_the_units_only_install[daemon, timer]
- test_an_inactive_unit_that_is_not_launchds_unloaded_one_keeps_its_log[3 cases]

Changed for the new domain reads after a bootout, or the new row:
- in `test_units_launchd.py`: test_keep_reads_the_domain_once_and_a_change_is_booted_out_and_bootstrapped (renamed from test_keep_makes_no_call_…), test_a_removed_unit_is_booted_out_and_deleted_loaded_or_not, test_replace_moves_a_foreign_plist_aside_and_boots_its_job_out, test_enabled_false_is_written_and_disabled_and_a_flip_takes_effect_now, test_a_daemon_that_gains_a_socket_is_booted_out_and_loads_idle
- in `test_units_load_again.py`: test_a_turn_on_told_already_loaded_keeps_the_mark
- in `test_doctor_run.py`: test_on_launchd_a_label_not_loaded_shows_its_socket_in_the_daemon_row
- The `mac` fixtures of `test_units_launchd.py` and `test_units_load_again.py` now patch the bound.

### Runs (Linux sandbox, 4 cores, -n 2)

- **Base, whole packages/moxi:** 8102 passed, 12 failed, 205 skipped (279 s). All 12 failures are environmental: `test_install_person.py` (10) and `test_terminal_walk.py` (2), which need a person at a terminal or this sandbox's process tree.
- **Tip, whole packages/moxi:** 8129 passed, the same 12 failed (same names, compared with diff), 205 skipped (264 s).
- **The touched test files** (units_launchd, units_load_again, doctor_run, settle, units_put_back_whole, units_acts, units, install): all passed apart from the expected updates, then green.
- **Five repeats** under -n 2 of the waiting tests (`-k` over the new and changed ones, 55 tests): 55 passed each time (4.7 s, 3.1 s, 13.3 s, 3.3 s, 3.3 s).
- **Checks:** `ruff check` on the touched files passed; `moxi-dev check --only names packages/moxi` exit 0; `--only lint packages/moxi` passed (import contracts kept, deptry clean); `moxi-dev check --static` exit 0, with tags, refs, names, ruff, release, pronouns, machine, times, reads and starts passing. For `--static` the local `main` ref was pointed at the base and then put back; nothing was pushed.
- **Browser tests:** packages/moxi has none.

## Decisions the scope left open

1. **Where the wait sits: in every bootout, not before every start** (weight: medium; forecloses nothing). A stop now takes as long as launchd needs to end the job, up to 5 s. `_load` waits too, but only after a refused bootstrap with the label listed.
2. **The cost of a start on a job that is already loaded and stays** (weight: low to medium). The refused bootstrap is told apart from a job on its way out only by waiting, so `start`/`enable`/`start_id` on a running daemon now take up to `UNLOADED_WAIT_S` (5 s) before they answer ok. The same applies when the settle step's resume (after a home move) starts a unit the unit step has just loaded. A reader of `launchctl print gui/<uid>/<label>` that says the job is ending would remove this cost. That needs a live Mac to learn its text, and is not built.
3. **Which layer asks launchd: the launchd backend's `apply`, behind an optional `loads_kept`** (weight: medium; forecloses nothing). The plan still compares the file alone. So `doctor`'s shown plan reads `keep`, while its status row says `inactive (not loaded)` with the command. Nothing that only shows a plan loads anything.
4. **`--setup-only` loads too** (weight: medium). The note asks for it. It now runs a plan and applies only the keeps after SETUP. It writes no unit, and a failed load makes the exit 1. It also runs for a module that declares no SETUP.
5. **What stays down:**
   - declared `enabled = false` (never loaded)
   - a switch off (planned `skip` or `remove`, never a keep)
   - anything the domain lists disabled (a person's `moxi services disable`, a hold)
   - a loaded `upgrade = "keep"` daemon, which is left alone
   - a kept timer that is not loaded is loaded, like a daemon (its gate still reads its switch)
6. **A unit stopped with Moxi's own `stop`** is a bootout with no record. The code can't tell it from a bootout by hand, so the next install, `--units-only` or `--setup-only` loads it again. No new record was built.
7. **A failed domain read** loads nothing and fails no keep (a restart served by the same read still says the failure). This keeps an all-current `--units-only` from failing when the read fails.
8. **At the bound, the plan's outcome stands:** a changed unit's plist is written and a removed unit's plist is deleted, and the step fails. The next `--units-only` then loads the written plist.
9. **Linux and Windows, from the code, unchanged.** On systemd and Task Scheduler, a `keep` reaches the backend only with `restart=True`, so a current unit that is stopped (systemd) or not running (a registered task) is left as it is by the next install. A systemd unit stays enabled and starts at the next login; a registered task starts at its trigger. A task whose XML is current but which is not registered is not re-registered. Point 2's change is in the launchd backend, so it was not built for them.

## Deploy steps for the lead

None: no config, preset or migration.

## The cloud session

**The notes copy**
- It was at /home/user/moxi-notes, beside the checkout: 760M, 36,634 files (without .git). Its clone time can't be told from here.
- Files read, all in notes/designs/launchd-install-again: cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md (read whole, through the base brief, which holds it whole), lead-notes.md, round-note.md, slices-b1.txt, and the head of queue-lia-b1-vb1.md (the checker's brief; only enough to see it was not mine).
- Files I was sent to that were missing: none. There are no earlier stage reports, which is right for a one-stage round. The live-proof log the scope cites (live-d131-door-service.md of the tracker round) was not needed.

**What this session could not do that a builder on the lead's computer does**
- The rounds commands (claim, next, check, merge-target, finish, switch).
- The live macOS proof on mac-1, and any Windows run on mini-2.
- The commit step's `moxi repo rules` and its Commit-Check trailer.
- The skills (commit, module-shaping). Without the module-shaping skill, I added no public surface beyond the optional backend attribute `loads_kept` and `_load_again.gone`; both are private modules' names.
- Firefox and WebKit runs, and a render set (no page changed).

**Installs and workarounds**
- uv native-tls, a `checker` user, uv and the CA bundle copied: about 1 minute.
- tini from apt: about 30 s, in the background.
- `moxi-dev check --static` can't take `--base`, so the local `main` ref was pointed at the base for that run and then restored: about 1 minute.
- The Playwright symlink was not needed: there are no browser tests in moxi.

**Times (UTC)**
- First command 09:36:40. Last push: see the report commit (about 10:05).
- Test and check runs took about 15 of the session's roughly 29 minutes: base 4.7 min, tip 4.4 min, the targeted runs about 2 min, static 3 min.

**Tokens** (at 10:02:48 UTC, from /root/.claude/projects/-home-user/<session>.jsonl, each message id counted once)
- input_tokens 186
- cache_read_input_tokens 15,078,807
- cache_creation_input_tokens 194,759
- output_tokens 59,616
- 98 requests

## Hand-in

state: done
left: none
owed: the live proof on a Mac (macOS) before the build lands, with a throwaway home: `export HOME=$(mktemp -d) MOXI_HOME=$HOME/moxi MOXI_ANCHOR_HOME=$HOME/anchor; moxi install comms` → change PATH (for example `export PATH=$HOME/bin:$PATH; moxi terminal record` from your terminal) → `moxi install comms` (the daemon is booted out, waited for, bootstrapped, and answers: `moxi doctor comms`) → `launchctl bootout gui/$(id -u)/<comms daemon label>` → `moxi install comms --units-only` (says it was loaded; the daemon answers) → five times `moxi services stop comms/<daemon> && moxi services start comms/<daemon>`, each followed by `launchctl print gui/$(id -u) | grep <label>` and the daemon answering; then `moxi uninstall comms && moxi install comms`.
owed: the real-launchctl rows on a Mac: `MOXI_TEST_REAL_SUPERVISOR=1 uv run --locked python -m pytest packages/moxi/tests/test_units_launchd.py -k proof`
owed: a Windows run of the touched files on mini-2: `uv run --locked python -m pytest packages/moxi/tests/test_units_launchd.py packages/moxi/tests/test_units_load_again.py packages/moxi/tests/test_doctor_run.py packages/moxi/tests/test_settle.py -n 2`
owed: the scoped cloud check by the queue: `moxi rounds check moxi/launchd-install-again B1 --wait`

The slice is built in cd56775b2 and its tests are green apart from the 12 environmental tests that were already red at the base. The brief says the builder finishes; per its repo lines, I hand in instead and the lead queues the finish.

## Fix pass (tos-b2-f1)

Branch `claude/cloud-build-tos-b2-f1`, from 1e0957cbc9 (the first builder's tip; the same files as 3f0f3371c1). Package
`services` alone; nothing of the core, tunnel or any other package changes. No merge: the brief says no merge of main,
and none was made. The fix is c4291dfc2 `services: a removal listener runs in a child, and a removal acts on its own
row`, and 0ab139cfb marks its run tag for the times step. Every run below ran in this cloud sandbox (Linux, 4 cores), as a non-root user, at -n 2, one pytest run
at a time. Design v10 section 3 ("Removing a service") and the lead's notes #v8-removals and #v10-removals rule where
they differ from the check's proposals.

Baseline at the base, the plain suite: 2294 passed, 1 skipped (119 s).

### Each finding

- **L1 (blocker), fixed.** A removal holds a claim on its row's name from before the mark to its end
  (`acts._claim`): a lock file of services' own under its state folder, `removing/<name>.lock`, taken with
  `timeout_s=0` and never waited for, so a second removal while one runs is refused (exit 3, "another removal of it is
  running"); the system lets it go when the process ends however it ends, so a removal that died leaves its mark and no
  claim, and `remove` again goes on. The mark returns the row as marked, read under the core lock; from there the
  removal acts only on that row, told by its `created` (exact after L6): `_same_row` checks it under the core lock
  before the mark comes off and before the last step, and `_forget(name, created=...)` checks it again inside the
  delete's transaction. The last step holds the core lock from the identity check through the unit, the status read
  and the row's delete, for written, wrapped and plain adopted rows alike. Tests:
  `test_a_second_removal_while_one_runs_is_refused`,
  `test_a_removal_never_acts_on_a_service_added_under_its_name_meanwhile[None]` and `[refuse]` (the row replaced past
  every guard while the first removal's listener waits; the replacement is left as it was, both on success and on
  refusal).
- **L2 (blocker), fixed by decision M6 of the design.** The uninstall calls no listener. `lifecycle.teardown` first
  reads the listener list (`removals.listing`, by entry, nothing imported); while it has any entry, or can't be read
  whole, and any of the user's services remains (written or adopted, of this system or another), it refuses before
  changing anything, naming `moxi services remove NAME` for each and `moxi uninstall <package>` of each listener's
  package as the way out when a broken listener refuses every removal. Without such a package it is as before. Nothing
  in the core changes. Tests: `test_an_uninstall_is_refused_while_a_package_with_a_listener_is_installed[_written]`,
  `[_adopted_daemon]`, `[_adopted_of_another_system]` (no listener called, the row unchanged),
  `test_an_uninstall_refused_for_a_listener_changes_nothing_of_an_adopted_timer` (Linux: the drop-in stays; after an
  ordinary remove, which calls the listener, the uninstall goes on),
  `test_an_uninstall_with_a_list_that_cant_be_read_whole_is_refused`,
  `test_an_uninstall_without_a_listener_goes_as_before` (Linux, no listener called),
  `test_an_uninstall_with_a_listener_and_no_services_goes_on`.
- **L3 (major), fixed with decision M10.** `removals.listing()` reads `moxi.services.removals` from every
  distribution's metadata itself and says when it can't be read whole (`Listing.problem`); the removal then refuses,
  calling the listeners it could read all the same, and the mark comes off. The child loads the entry and catches every
  `BaseException` there, so a `SystemExit` at import is a broken load with its reason, and the refusal names both ways
  out: `install widgets again (moxi install widgets), or uninstall it first: moxi uninstall widgets`. Tests:
  `test_a_list_of_listeners_that_cant_be_read_whole_refuses`,
  `test_a_listener_that_cant_be_loaded_leaves_the_service_as_it_was[...]` (a missing module, a missing attribute, a
  target with no `on_remove`, an import that raises, `SystemExit` at import).
- **L4 (major), fixed.** A marked written row now stays declared (`units.declared`), so an install while the
  listeners run keeps its unit; it leaves the declarations only inside `units.leaving(name)`, which the removal's last
  step holds, in its own process, while it plans and applies the unit away under the core lock. A refusal therefore
  re-applies nothing, so neither the running state nor the switch can change; if the unit is missing all the same (taken
  by hand), the refusal says so (`is kept, but its unit is not there; moxi install services writes it again`) in place
  of "left as it was". Tests: `test_a_listener_that_refuses_leaves_the_service_as_it_was` (no apply, start, stop or
  enable after the mark; the same unit object), `test_an_install_while_the_listeners_run_keeps_the_unit`,
  `test_a_refusal_with_the_unit_gone_says_so`; `test_declared.py`'s
  `test_adopted_rows_are_left_out_and_a_row_being_removed_until_its_last_step` replaces the test that pinned the old rule.
- **L5 (major), fixed.** `_remove_wrapped` decides about the switch only while the drop-in is there: once
  `units.wraps` no longer holds it, the schedule is as it was before the adoption and is left alone, the key unset and
  the row deleted. Test: `test_a_stop_after_an_on_timers_key_went_leaves_it_on` (Linux: a stop after the drop-in and
  key went, then remove again: no disable, the timer stays enabled).
- **L6 (major), fixed.** A new row's `created` is to the microsecond (`YYYY-MM-DDTHH:MM:SS.ffffffZ`) and always later
  than every `created` given before in the store: `store.created_stamp` takes the larger of the clock and one
  microsecond past the latest stamp given, which it keeps in `services.created` beside the store (and reads from the
  rows' own stamps too). A row of an older services keeps its whole-second stamp. No schema change. Tests:
  `test_a_service_added_again_under_its_name_has_another_created` (the clock stands still),
  `test_a_row_of_an_older_services_keeps_its_created_and_a_new_one_comes_after`. `test_store.py` and `test_times.py`
  had pinned a `created` equal to `changed` and a patched `store.now`: they now compare the second, and set the clock.
- **L7 (major), fixed.** `acts._still(row)` reads the row again under the core lock and refuses one gone, added again
  (another `created`) or marked meanwhile; it runs in the user-row branch of start, stop and restart, and in
  `_switch_written`, `_switch_adopted` and `_switch_wrapped`; the disable path (`_turn_off`) checks the mark under its
  lock too. `note` now reads the row under the core lock and refuses one being removed. Tests:
  `test_an_act_that_read_the_row_before_the_mark_is_refused[start|stop|restart|disable]`,
  `test_an_act_on_a_row_removed_and_added_again_meanwhile_is_refused`, `test_a_note_on_a_row_being_removed_is_refused`.
- **L8 (major), fixed by decision M9 of the design.** Each listener, its import included, runs in a child process of
  its own, `python -P -m moxi_services.removals`, through `moxi.proc.run(argv, timeout_s=60, end_leftovers=True,
  tag=..., no_window=True)`; no runner of services' own. The tag is `moxi-services-removal:<name>:<created>`. After the
  run services looks itself for any process still carrying the tag (`removals.running`, psutil and
  `moxi.proc.process_env`): while one runs the mark stays, even one this run set, and the refusal says what still runs;
  a later `remove` calls nothing while one runs. A timeout refuses naming the package, the limit and `moxi services
  remove NAME`. On Linux and macOS the child watches services by pid and start time (`moxi.proc.identity`/`alive`) and,
  once services is gone, kills every tagged process and its own process group; on Windows `end_leftovers` makes the
  run's job kill-on-close. Tests: `test_a_listener_that_hangs_is_ended_and_leaves_the_service_as_it_was[...]` (hangs in
  its import, in its call, with a child of its own, with a child that left the process group: each refused, the mark
  off, every process of it gone), `test_a_call_of_which_something_cant_be_ended_keeps_the_mark`,
  `test_services_ended_while_a_listener_runs_ends_it_then_remove_again[child]` and `[escaping child]` (services, a real
  process, killed mid-call: the call and its child end, the row stays marked, `remove` again finishes).
- **L9 (major), fixed by decision M6 of the design**, with L2: the teardown stands before `--purge` (the core runs the
  teardown first), so a purge finds no such row while a listener package is installed. After `--skip-teardown`
  services calls nothing; the README says nothing of an address staying on.
- **L10 (minor), fixed.** `service()` reads with `store.get(name, strict=True)`: a store a first write made and not yet
  set up raises `Unreadable`; a missing store still gives None. Test:
  `test_a_store_not_set_up_yet_is_unreadable_and_a_missing_one_gives_none`.
- **L11 (minor), fixed.** `is_on` is `state.flag(row)`, the switch services itself reads (an adopted Linux timer's
  key); a key that can't be read raises `Unreadable`, which the docstring and the README say. Test:
  `test_an_adopted_linux_timer_is_on_by_its_key`; `test_an_adopted_service` sets the key, as an adopt does.
- **L12 (minor), fixed.** `runs.cwd` gives every working folder of an adopted definition joined by `; `, and for a
  Windows task with several actions each action's folder in its commands' order, `-` for one with none
  (`approvals._Parts.action_dirs`, which the approval block doesn't read). The docstring and README call both values
  display text, not shell input, and say when `cwd` is None. Tests:
  `test_every_working_dir_of_an_adopted_definition_is_given`,
  `test_a_windows_task_gives_each_actions_working_dir_beside_its_command`.
- **L13 (minor), fixed.** The tests' listener is a made-up package, `moxi-widgets`, with made-up reasons and fixes;
  no tunnel and no Tailscale in services' tests or code. No test is needed.

Tests that fail without the fix: with the source of the base put back in place and the new tests kept, the six new
`test_api.py` tests fail, and `test_removals.py` can't be imported (its new module `removals` is missing); every new
removal test asserts a behaviour the base lacks.

Citations moved: none (no Citations rows in services' tests at these paths).

New tip: 0ab139cfb (the fix c4291dfc2, then the run tag's mark for the times step); the report commit follows it.

### Runs (all Linux, this cloud sandbox)

- services' plain suite after the fix: 2327 passed, 1 skipped (135 s); the files touched after it, `test_removals.py`
  and `test_contract.py`: 65 passed.
- services' `tests/test_contract.py`: passed (it found a file write and an environment read by a computed key in
  `removals.py` first; both were changed: the child writes its answer with `os.write`, and gets the tag as an
  argument).
- services' browser tests in Chromium, all of them in one run (`-m browser`, -n 2): 226 passed (614 s). Firefox and
  WebKit are owed below.
- The new tests that wait on a process, a socket or time (the hang, ended-while, second-removal, replacement,
  install-while, unit-gone and can't-be-ended tests, and the page's remove), five times at -n 2: 13 passed each time.
- `moxi-dev check --only names packages/services`: clean. ruff on `packages/services`: clean.
- `moxi-dev check --only lint packages/services`: pass (import rules kept, deptry clean). `moxi-dev check --static`:
  every step passes but `tags`, which flags only this file, `CLOUD-REPORT.md`, for the finding ids the brief asks it to
  give; its first run also found a stamp in text at the run tag in `acts.py`, marked in 0ab139cfb (`machine` and
  `times` pass after it).

### Decisions

1. **Minor.** The child's tie to services' life on Linux and macOS is the child's own watch of services' pid and start
   time (`moxi.proc.identity` and `alive`), not `moxi.proc.tie`: `run` starts the child itself and `tie` can't wrap
   an already started child, and `run` keeps no lifeline for it. It needs nothing from the core.
2. **Minor.** A second removal while one runs is refused, not made to wait: the claim is a lock file tried once.
3. **Minor.** `created` stays a stamp, to the microsecond; its strict order across removals is kept in a small file
   beside the store, `services.created`, not in a new schema step, so an older services still reads the store.
4. **Minor.** A listener whose process ends with no answer (killed, `os._exit`) refuses like one that raised, and the
   mark comes off when nothing of it still runs.
5. **Minor.** An adopted Linux timer whose key can't be read makes `service()` raise `Unreadable`, as a store that
   can't be read does, rather than guess `is_on`.
6. **Minor.** The uninstall's refusal counts every one of the user's rows, of another system too, as the design says
   ("any of the user's services"); a row of another system then needs `moxi services remove` here first.

## The cloud session

- The notes copy was at /home/user/moxi-notes, beside the checkout: 807M, 38,788 files; its clone's time can't be told
  here. Read from it: `notes/designs/tunnel-own-servers/cloud-prompt-tos-b2-f1-fix.md`, `cloud-brief-tos-b2-f1-fix.md`,
  `verify-b2-tos-b2-vb1.md`, `design.md` (sections 3 and 7), `lead-notes.md` (#v8-removals, #v10-removals) and
  `b2-build.md` (its first sections). Every file the brief and the design named was there; the helper scripts under
  ~/tmp, the gate file and the comms messages are of the lead's computer, as the prompt says, and nothing
  depended on them.
- Not possible here: the moxi rounds commands (claim, next, check, merge-target, finish, switch); the test machines
  (mini-2, mac-1, mini-1, mac1-vm) and `moxi remote run`; the commit skill's `moxi repo rules` and its Commit-Check
  trailer; the skills (CONTRIBUTING.md was read in their place: the naming rules, `-P` for a started helper, the
  CHANGELOG bullet at the top of Unreleased, `keep-sorted` lists untouched).
- Installed or worked around: uv's native TLS in /etc/uv/uv.toml, a `checker` user with uv and the CA bundle, tini
  (about 1 minute together); Playwright's Chromium 1248 linked to the preinstalled 1243 under
  the checker user's Playwright cache (1 minute); long runs started detached with logs in the checker user's home.
- Times (UTC, 2026-12-31): first command 05:21:44; last push 06:14 (the report). Test and check runs took about 35 minutes
  of the wall time.
- Tokens, from this session's transcript (/root/.claude/projects/-home-user/<session>.jsonl), each assistant message
  counted once, taken at 06:12:41 UTC: input_tokens 236, cache_read_input_tokens 25,748,911, cache_creation_input_tokens 255,187, output_tokens
  107,110, requests 126.

## Hand-in

state: done
owed: services' plain suite on macOS: `flock -w 600 -E 75 ~/tmp/moxi-lead/waits/mac-1.lock moxi remote run mac-1 -- uv run --locked python -m pytest packages/services -n 2`
owed: services' plain suite on Windows: `~/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 -- uv run --locked python -m pytest packages/services -n 2`, with `tests/test_removals.py` and `tests/test_api.py` read first (the child's end on Windows is the job's)
owed: services' browser tests in Firefox and WebKit: `VM_SUITE_MACHINE=mini-1 ~/tmp/rl-checks/vm-suite.sh services -m browser`, for each browser the lane runs
owed: `moxi-dev check --static` and `--only lint` on the lead's machine through `~/tmp/rl-checks/vm-static.sh` (here they passed but for this file's finding ids)
owed: the render set: none of services' render tests changed; the lead's step at the tip as usual
owed: the live removal on Linux and macOS (design section 7, B2): a small service removed with a listener that refuses, then with one that doesn't; on Windows it is part of B3's live round
owed: `moxi rounds check moxi/tunnel-own-servers B2 --wait` by the lead, then the finish

All thirteen findings are fixed in c4291dfc2, with 0ab139cfb marking one line for the times step; nothing is left in
the tree. The tip with code is 0ab139cfb. A switch: none was added, and no deploy step.

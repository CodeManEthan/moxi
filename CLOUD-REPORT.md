## Fix pass (tos-b2-f2)

Branch `claude/cloud-build-tos-b2-f1-tos-b2-f2`, from 72e1d0f336 (the first fixer's tip; the same files as e6de1a0b50).
Package `services` alone; nothing of the core, tunnel or any other package changes. No merge: the brief says no merge
of main, and none was made. The fix is 53ad1328f `services: a removal marks only the row it resolved, and a unit taken
away stays away`; b96600b5e marks the new record's stamp for the times step. Every run below ran in this cloud sandbox
(Linux, 4 cores), as a non-root user, at -n 2, one pytest run at a time. Design v11 section 3 ("Removing a service")
and the lead's notes #v8-removals and #v10-removals hold as they stand; the brief's lead note rules each fix.

Baseline at the base: not run again here; the first fixer's run at this very tree is 2327 passed, 1 skipped.

### Each finding

- **L14 (minor), fixed.** `acts._mark_removing` now compares, under the core lock, the row there with the one the
  command resolved, by its `created`, before it looks at the mark: on a mismatch it refuses (exit 3) with nothing
  marked and no listener called, saying `services/NAME was added again meanwhile, so this removal is refused and
  nothing is marked; moxi services remove NAME removes the one there now`, with `moxi services remove NAME` as its
  fix. An earlier run's mark on a replacement is refused the same way. Test:
  `test_removals.py::test_a_removal_refuses_a_service_added_again_before_its_mark` (the row is replaced after the
  resolve and before the claim is taken, so the claim is free, as after a first removal that ended; the replacement
  is left unmarked and no listener is called).
- **L15 (minor), fixed, by the report's second way** (the settle step skips a row whose removal passed its last
  step), which keeps L4's fix whole. `units.leaving(row)` now records, under the core lock and before the removal
  plans its unit away, that the removal of this very row (its `created`) takes its unit away: a small file of
  services' own beside the claim, `removing/<name>.unit-gone` under its state folder. `declared()` leaves out a marked
  written row whose record names its `created`, in every process and after the removal's process has died, so an
  install or an upgrade then neither writes its unit again nor starts it. A marked row whose last step has not begun
  keeps its unit, as L4 asks. The record goes with the row (on leaving the block once the row is gone); one left by a
  killed run names a `created` no later row has (L6), so it never touches a row added again. Test:
  `test_removals.py::test_an_install_after_a_stop_once_the_unit_went_writes_it_not_again` (the removal stopped after
  its unit was applied away and before its row went; the services plan and apply an install runs: no change for the
  row, no unit, no start; then `remove` again finishes, and a row added again under the name is declared).
  `test_declared.py::test_adopted_rows_are_left_out_and_a_row_being_removed_until_its_last_step` keeps its meaning
  for L4 (a marked row stays declared until its last step); its last line, which pinned the row declared again after
  the block, now pins it left out while it stays marked.

Tests that fail without the fix: with the base's `acts.py` and `units.py` put back and the new tests kept, these
three fail and the other 77 of the two files pass: the two new tests and the changed `test_declared.py` test.

The README's removal section and the CHANGELOG's Unreleased say both rules. Citations moved: none.

New tip: b96600b5e (the fix 53ad1328f, then the mark); this report commit follows it.

### Runs (all Linux, this cloud sandbox)

- `test_removals.py` and `test_declared.py` after the fix: 80 passed (19 s).
- services' plain suite after the fix, its `tests/test_contract.py` in it: 2329 passed, 1 skipped (97 s).
- services' browser tests in Chromium, all of them in one run (`-m browser`, -n 2): 226 passed (428 s). Not run again
  after b96600b5e, which changes a comment alone.
- The tests that wait on a process (the two new ones, and the install-while, stop-between-steps, second-removal and
  replaced-row tests they sit beside), five times at -n 2: 9 passed each time.
- `moxi-dev check --only names packages/services`: clean. `ruff check packages/services`: clean (`ruff format` would
  reformat `acts.py` at the base too; the repo doesn't run it).
- `moxi-dev check --only lint packages/services`: pass (import rules kept, deptry clean).
- `moxi-dev check --static`: the first run's `times` step found the record's stamp in text in `units.py`, marked in
  b96600b5e; the second run passes every step but `tags`, which flags only `CLOUD-REPORT.md` (the first fixer's,
  then this one) for the finding ids the brief asks it to give.

### Decisions

1. **Minor.** The record that a removal takes its unit away is a file beside the claim, not a store column: `removing`
   is a 0/1 column with a check, and a schema step would stop an older services reading the store.
2. **Minor.** A last step that stops after the record and before its unit went (the plan failed, say) leaves the row
   out of later plans too, so the next install takes that unit away: its listeners have all said yes, and `remove`
   again finishes either way.

## The cloud session

- The notes copy was at /home/user/moxi-notes, beside the checkout: 811M, 38,927 files; its clone's time can't be told
  here. Read from it: `notes/designs/tunnel-own-servers/cloud-prompt-tos-b2-f2-fix.md`, `cloud-brief-tos-b2-f2-fix.md`,
  `recheck-b2-tos-b2-f1.md` (whole; it holds no probes beyond its text), `b2-build.md` (its last section, the first fix
  pass and its cloud session), `slices-b2-tos-b2-f2.txt`, `design.md` (section 3, "Removing a service") and
  `lead-notes.md` (#v8-removals, #v10-removals). Every file the brief named was there; the helper scripts under the
  lead's tmp folder, the gate file and the comms messages are of the lead's computer, and nothing depended on them.
- Not possible here: the moxi rounds commands (claim, next, check, merge-target, finish, switch); the test machines
  (mini-2, mac-1, mini-1, mac1-vm) and `moxi remote run`; the commit skill's `moxi repo rules` and its Commit-Check
  trailer; the skills (CONTRIBUTING.md was read in their place: the noqa mark for a stored stamp, the CHANGELOG bullet
  at the top of Unreleased, no keep-sorted list touched).
- Installed or worked around: uv's native TLS in /etc/uv/uv.toml, a `checker` user with uv and the CA bundle, tini
  (about 1 minute, run detached while reading); Playwright's Chromium 1248 linked to the preinstalled 1243 under the
  checker user's Playwright cache (under 1 minute); runs past 2 minutes started detached with logs in the checker
  user's home.
- Times (UTC): first command 06:37:41; first push 06:46:45; last push, this report's, about 07:05. Test and check
  runs took about 17 minutes of the wall time.
- Tokens, taken at 07:00:26 UTC from this session's transcript: input 87, cache read 4,501,066, cache creation
  95,053, output 16,437; 46 requests.

## Hand-in

state: done
left: none
owed: services' plain suite on macOS: `flock -w 600 -E 75 ~/tmp/moxi-lead/waits/mac-1.lock moxi remote run mac-1 -- uv run --locked python -m pytest packages/services -n 2`
owed: services' plain suite on Windows: `~/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 -- uv run --locked python -m pytest packages/services -n 2`, with `tests/test_removals.py` and `tests/test_declared.py` read first (the record file and its removal on Windows)
owed: services' browser tests in Firefox and WebKit: `VM_SUITE_MACHINE=mini-1 ~/tmp/rl-checks/vm-suite.sh services -m browser`, for each browser the lane runs
owed: `moxi-dev check --static` and `--only lint` on the lead's machine through `~/tmp/rl-checks/vm-static.sh` (here they passed but for this file's finding ids)
owed: the render set: none of services' render tests changed; the lead's step at the tip as usual
owed: the live removal on Linux and macOS (design section 7, B2): a small service removed with a listener that refuses, then with one that doesn't; on Windows it is part of B3's live round
owed: `moxi rounds check moxi/tunnel-own-servers B2 --wait` by the lead, then the finish

Both findings are fixed in 53ad1328f, with b96600b5e marking one line for the times step; nothing is left in the tree.
The tip with code is b96600b5e. A switch: none was added, and no deploy step.

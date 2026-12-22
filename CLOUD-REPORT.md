# Cloud report: check_due waits for a verdict

Start commit: 088fc7e45fea773276b686eaeb8b1e67dbaf3bc9. Branch:
claude/cloud-fd-b3-check-due-waits-verdict. Build commit: acd221b33a12 (one commit).

Nothing of this stage was in the start commit: `check_due` had six reasons and no
`early`, and `INTERFACES` was 1 to 9 and 11. Nothing there conflicts with it.

## What was built, file by file (packages/rounds)

- `src/moxi_rounds/step_launch.py`: `CHECK_WAITS_VERDICT = "check-waits-verdict"`,
  last in `DUE_REASONS`. `check_due` reads it after `check-step-owned`: the build's
  own repo's check table (`settings.build_setting(settings, build.repo, "check")`,
  no table read as `{}`, as precheck_owed's `_table_of` does) sets
  `wait_for_verdict = true`, and the stage's `verify-build` step, taken from the
  `every` list `check_due` already reads, is present and not `settled` (done or
  skipped). No such step in the flow counts as verified, like `_Run._counts`.
  `detail`: "the check of B1 waits for a publishable verdict at its tip <12 hex>".
  The answer gains `early`: false in `said` (so on every answer, due included), true
  with the new reason only where `precheck_before_verdict` is a non-empty list.
  Module and function docstrings name the reason and the field. Still no lock, no
  write. precheck_owed.py is unchanged.
- `src/moxi_rounds/api.py`: module docstring says interfaces 1 to 9, 11 and 12, with
  an "Interface 12" paragraph; `check_due`'s docstring names `early` and the reason.
- `src/moxi_rounds/module.py`: `INTERFACES` gains 12; docstring says so.
- `README.md` ("The read API"): an "Interface 12" paragraph after interface 11's. The
  sentence that 10 is not offered is unchanged.
- `CHANGELOG.md`: one bullet, first under "## Unreleased".
- `tests/test_step_launch.py`: see below.

Two files outside the six (a decision, minor): `tests/test_module.py` asserted that
interface 12 does *not* load, and `tests/test_api.py` lists the offered interfaces.
The repo rule (update every test that pins a set you add to) required both: 12 moved
into the offered list in each, and test_module.py now checks 10 and 13 are not offered.
One line changed in each.

## Launcher (read, not changed)

`packages/launcher/src/moxi_launcher/queued_check.py`: `_due` returns the rounds
answer as it is when `due` is false and gives a `reason` (any string, so
`check-waits-verdict` passes through); `_decide` then, on `not due.get("due")`, writes a
`check-not-queued` (`NOT_QUEUED`) event with `reason`, `detail` and `run` and returns
no job. So a launcher reading interface 4 writes a `check-not-queued` event with the
new reason and queues nothing. Confirmed. `early` is ignored there.

## Tests added (tests/test_step_launch.py)

- `test_rounds_announces_interface_12_with_check_due_beside_4_and_11_but_not_10`:
  12 loads with `check_due`; 4 and 11 load; 10 doesn't.
- `test_check_due_names_its_reasons_in_their_order` (updated): new reason last.
- `test_check_due_reads_due_...writes_nothing` (updated): the due answer carries
  `early: False`.
- `test_with_parts_named_a_build_with_no_verdict_waits_for_one_early_and_writes_nothing`:
  no verdict, parts named: not due, `check-waits-verdict`, early true, the detail,
  cwd/tip/lead read; `snapshot` unchanged.
- `test_with_no_part_named_a_build_waits_for_its_verdict_with_early_false`
  [left out, empty]: same reason, early false.
- `test_a_publishable_verdict_at_the_tip_makes_it_due_until_a_new_commit`: due with
  early false after a publishable verdict at the tip; after a new commit,
  `check-waits-verdict` again at the new tip.
- `test_a_flow_with_no_verify_build_step_counts_as_verified`: a user flow of build
  and finish only: due.
- `test_a_stage_whose_verify_build_step_is_skipped_counts_as_verified`: skip ruled:
  due.
- `test_each_older_reason_wins_over_the_wait_for_a_verdict` [7 cases]: with the wait
  on and no counting verdict, `build-ended`, `check-passed-at-tip`,
  `check-failed-at-tip`, `check-not-ready` (uncommitted change, and a fold-first
  verdict with an open major finding), `check-in-line`, `check-step-owned` each win,
  early false.
- `test_with_no_wait_for_a_verdict_every_answer_reads_as_before_with_early_false`
  [8 cases x 3 tables: left out, false, false with parts named]: the whole answer
  equals the answer with no check keys, early false, and due/reason as before.

None waits on time, a process or a socket. They were still run five times under -n 2
(with test_module.py and test_api.py): 115 passed each time (15.6 s, 18.2 s, 15.9 s,
17.9 s, 16.6 s).

## Suites run (Linux sandbox, Python 3.12.3, umask 022, as an ordinary user)

- packages/rounds, whole default suite, -n 4: 8250 passed, 68 failed, 5 skipped,
  549 s. All 68 failures are in tests/test_rule.py, and the same 68 fail at the start
  commit with these changes stashed: `moxi rounds rule ROUND Q1 ...` exits 2 with
  "unrecognized arguments: Q1" under this sandbox's Python 3.12.3 argparse. Sandbox's,
  not this change's.
- packages/rounds, -m browser (PLAYWRIGHT_BROWSERS_PATH a folder of symlinks naming
  build 1248 for the installed 1243): 139 passed, 230 s.
- test_step_launch.py + test_module.py + test_api.py: 115 passed.
- `moxi-dev check --only lint`: only the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py (exit 1 for that alone); ruff, import contracts
  and rounds' deptry pass.
- `moxi-dev check --static`: first run found two in my files, both fixed: `times`
  (MX7) read "at {at}" in the new detail line as a stamp (variable renamed), and
  `renames` read a new `"round": ROUND` line not in renames.tsv (rewritten to the line
  text renames.tsv already keeps for this file; renames.tsv untouched). After the
  fixes `--only renames` and `--only times` exit 0. Every other static step passed in
  the first run (tags, refs, names, ruff, release, pronouns, machine, reads).

## The real thing, in a scratch home

HOME, MOXI_HOME and every XDG folder in a fresh `mktemp -d`; a throwaway git repo as
project proj-a with `check = { command, precheck, precheck_run, settings,
wait_for_verdict = true, precheck_before_verdict = ["lint"] }`; a fix-flow round, B1
commissioned, one commit. Printed (scratch path shortened to `$S`):

    NO VERDICT: {"round": "proj-a/a-round", "stage": "B1", "due": false, "reason": "check-waits-verdict", "detail": "the check of B1 waits for a publishable verdict at its tip b6d418c5b053", "cwd": "$S/moxi/data/rounds/worktrees/proj-a/work", "lead": null, "tip": "b6d418c5b053d1124eaff56808e2e5b364045f6f", "run": null, "early": true}
    PUBLISHABLE VERDICT: {"round": "proj-a/a-round", "stage": "B1", "due": true, "reason": null, "detail": null, "cwd": "$S/moxi/data/rounds/worktrees/proj-a/work", "lead": null, "tip": "b6d418c5b053d1124eaff56808e2e5b364045f6f", "run": null, "early": false}

## Decisions

- Minor: the two interface-pinning tests outside the six files (above). Forecloses
  nothing.
- Minor: `detail` names the tip's first 12 hex digits as the other `-at-tip` details
  do ("at its tip" alone where the tip can't be read). Forecloses nothing.
- Minor: `check_due`'s verify-build read uses its own `seen` (no `tips` pin), where
  precheck_owed pins the tip it read; both read the branch's tip now, so they agree.

## Deploy

None: no config, settings key or store migration. `moxi rounds next` is unchanged.

## Owed by the lead

- tests/test_step_launch.py on Windows and on macOS.
- After install, the first build job that ends (in a project with
  `wait_for_verdict = true` and no verdict yet) has a `check-not-queued` event with
  reason `check-waits-verdict` and no check job from the tick.
- Before the local checks: the static/lint runs here preceded the two small fixes;
  ruff and the renames and times steps were re-run on the final files and pass.

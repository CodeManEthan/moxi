## Fix pass (suc-b2-f1)

Branch `claude/cloud-build-suc-b2-f1`, started at 6d993eb7e5 (the same files as
cab4f4a57e plus the first builder's cloud report). The fix is one commit, bba81ab2a, in a
Linux cloud sandbox (4 cores, Python 3.12). Every test ran as the user `checker`.

**Merge.** None. The brief's lead note says no merge of main, and this session's prompt
forbids one. Main has moved since f621d79: merge-target is still owed before finish.

**L1 (fixed, bba81ab2a).** `small_fixes.commission_unmet` now takes the opening's
`broken` only where that opening told the project's lead: the flow the round followed
once open has no design step. The new `small_fixes._told(state, event)` reads that flow's
steps from what the opening recorded: the steps of the `flow.changed` that carries
`marked` (the step up its checklist marks made), else the `round.opened` event's own
`steps`. It judges them with `flows.has(steps, DESIGN)`, never by a flow's name. `--asked`
and an opening on a flow without a design step are let past as before.
- New tests, in `packages/rounds/tests/test_small_fixes.py`, each in a project with
  `small_fixes = "grouped"`:
  - `test_broken_on_small_ruled_to_fix_lets_no_build_past_the_list`: open `small` with
    `--broken`, rule `flow:fix`, commission. It is refused, and the refusal is word for
    word that of the same round opened without `--broken`, so it is the list's own
    refusal (`fix add`). **Fails without the fix.**
  - `test_broken_whose_marks_stepped_it_up_ruled_back_to_fix_lets_no_build_past_the_list`:
    `ABOVE_FULL` tiers and a checklist. A `fix` opening whose marks step it up to `full`
    (which takes the mark) tells nobody. Ruled back to `fix`, then commission: refused
    with the list's line, and no branch is made. **Fails without the fix.**
  - `test_broken_on_fix_that_told_the_lead_is_let_past_the_list`: a plain `fix` opening
    with `--broken` tells the lead once, and its commission is let past, as before.
  - `test_broken_on_an_opening_from_before_the_mark_on_a_design_flow_is_let_past`: an
    opening written straight to the log, as an older rounds wrote it (flow `fix`,
    `broken`, no `flow.changed`), is let past.
  - The helper `commissioned(name)` was added beside them.
- **A round opened before this change.** `steps` is a required field of `round.opened`
  (`events.check` refuses an opening without it), so every log holds it. A log with no
  `flow.changed` carrying `marked` (any log from before checklist step-ups, or a round
  its marks never stepped up) is judged on the opening's own steps. Before this build,
  `--broken` was refused on every flow with a design step, so every older opening with
  `--broken` is on a flow without one, told the lead, and **is let past, as it was**. A
  `flow.changed` with `marked` but no `steps`, and steps of no known shape, also count
  as told. That keeps the older reading, and nothing is refused that was taken before.
  The last test above holds this.

**L2 (fixed, same commit).** The comment on `BROKEN` in
`packages/rounds/src/moxi_rounds/index.py` now names all three ids: `opening`, `marked`
for a later mark, and `asked`. It is a comment change only and needs no test. It went
into the one commit since the commit is small.

**Changelog.** Unchanged. The Unreleased entries say that a design-step opening tells
nobody, and that the commission decides the list. They still fit.

**Citations moved rows.** None.

**Changed test files, for the Windows and macOS runs:** `packages/rounds/tests/test_small_fixes.py`.

**Runs (cloud sandbox, Linux, `-n 2`).**
- The new tests were also run at the base sources. The two refusal tests failed there
  and the told-lead one passed. The older-log test, in its final form, wasn't run at the
  base; at the base every opening with `--broken` is let past, which is what it asserts.
  All four pass with the fix.
- test_small_fixes, test_index, test_contract and test_commission: 324 passed.
- **The whole rounds suite** (not browser): 13505 passed, 68 failed, 7 skipped in 2616 s.
  - All 68 failures are in `tests/test_rule.py` ("moxi rounds: error: unrecognized
    arguments: Q1").
  - They are the same 68 the first builder found red at the base in this sandbox. They
    come from this Python's argparse, not from the fix.
  - 13505 is the first builder's 13501 plus the 4 new tests.
- **Rounds browser tests** in Chromium (`-m browser -n 2`): 244 passed, 2 failed in 893 s.
  - The 2 are
    `test_browser_page.py::test_a_ruling_of_a_round_with_no_docket_opens_from_both_addresses[12-hour]`
    and `[24-hour]`.
  - They fail with the same "unrecognized arguments: Q1" from `rule`, and are **red at
    the base too**: both failed again with packages/rounds checked out at 6d993eb7e5.
  - The first builder reported 246 passed. I can't tell why these two passed in their
    run; the cause is the same argparse fault as test_rule.py, in code this fix doesn't
    touch.
- `moxi-dev check --static`: exit 0 (every gate pass, 343 s). `moxi-dev check --only lint`:
  exit 0 (sync pass, lint pass). `--only names packages/rounds` and ruff on the touched
  files: pass, before the commit.
- No added test waits on time, a process or a socket, so no five repeats were owed.

**Decisions.**
- No new restriction: only openings that never told anyone lose a way past the list,
  which is the finding itself.
- Without the module-shaping and commit skills I read CONTRIBUTING.md. The helper is
  private to small_fixes.py, beside its one caller, and is no new public surface.

**New tip:** bba81ab2a (code). This report follows in its own commit.

## The cloud session

- **The notes copy.**
  - It was at /home/user/moxi-notes, beside the checkout: 838M, 39852 files. It was
    there at my first command, so I can't tell how long its clone took.
  - Read, in notes/designs/step-up-count: cloud-prompt-suc-b2-f1-fix.md,
    cloud-brief-suc-b2-f1-fix.md, verify-b2-suc-b2-vb1.md and b2-build.md, whole.
  - No file the brief or the check report sent me to was missing. The probes the check
    report names (probe/p.py, q.py) were in a launch scratch that is gone, and the
    report quotes what they showed. The lead's helper scripts and comms messages are
    not in the copy by design. The brief's text was enough.
- **What this session could not do that a builder on the lead's computer does.**
  - No `moxi rounds` claim, next, check, merge-target, finish or switch: there is no
    round store here.
  - No Windows (mini-2), macOS (mac-1), mini-1 or mac1-vm runs, and no `moxi remote run`.
  - No `moxi repo rules` and no Commit-Check trailer. Messages end with `[skip ci]`.
  - No module-shaping or commit skill; CONTRIBUTING.md stood in.
  - No Firefox or WebKit runs, and no render set.
- **What I installed or worked around, with the time each cost.**
  - The uv config, the `checker` user, uv and the CA bundle copied, safe.directory and
    tini: about 1 min.
  - Chromium symlinked as revision 1248 to the installed 1243, for checker: under 1 min.
  - The long runs went detached into one log (/home/checker/run.log), one after the
    other, since a foreground command stops at 10 min.
- **Times (UTC).**
  - First command: 17:35:39. Fix pushed: 17:44.
  - Last push: this report's, about 18:56.
  - About 72 of the roughly 80 minutes of wall time went to test and check runs: whole
    suite 43.6 min, browser 14.9 min, static 5.7 min, lint 1.2 min, targeted runs and
    names about 4 min, and the base re-run of the two browser tests about 1 min.
- **Tokens**, from /root/.claude/projects/-home-user/<session>.jsonl, summed once per
  message id at 18:53:38 UTC:
  - input_tokens: 80
  - cache_read_input_tokens: 3,641,923
  - cache_creation_input_tokens: 76,466
  - output_tokens: 16,499
  - requests: 42

## Hand-in

state: done
left: none
owed: moxi rounds merge-target (main has moved since f621d79; no merge was made here)
owed: uv run --locked python -m pytest packages/rounds -n 2 (on Windows, mini-2; changed test file packages/rounds/tests/test_small_fixes.py)
owed: uv run --locked python -m pytest packages/rounds -n 2 (on macOS, mac-1; changed test file packages/rounds/tests/test_small_fixes.py)
owed: uv run --locked python -m pytest packages/rounds -m browser -n 2 --ui-browser firefox
owed: uv run --locked python -m pytest packages/rounds -m browser -n 2 --ui-browser webkit
owed: moxi rounds check moxi/step-up-count B2 --wait (the lead or the queue sends it)

L1 and L2 are fixed in bba81ab2a, and L3 and L4 stay no-action. In this sandbox, the only
reds are test_rule.py (68) and the two docket-less ruling browser tests. All of them fail
on `rule ... Q1` argparse, and they are red at the base as well. They should be green on
the lead's computer, and the check will show it. No render set is owed: no page's files
changed. The lead queues the finish.

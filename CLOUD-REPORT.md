## Fix pass (lcc-b1-f1)

Branch `claude/cloud-build-lcc-b1-f1`, from `6caf5f27643ab736d398339631382815501cc656`
(the same files as `95e0cd6604`). Fix commit `8d5fa77d2` (moxi-dev: clear an earlier
receipt first, and let a refused early write pass). All runs are on the cloud sandbox:
Linux, 4 cores, Python 3.12, as the user `checker`, under `tini` and `timeout`, at most
`-n 2`, one pytest run at a time, with HOME, MOXI_HOME, the XDG folders and
MOXI_ANCHOR_HOME in a throwaway folder and a fresh `/tmp/mx-*` temp root for each run.

Merge: none. The lead's note says no merge of main, and the cloud prompt forbids it.

Findings:

- L1, fixed. `check()` now calls `_clear_receipt(receipt)` as the first thing in its
  `try`, before the temp, the workspace, git or the base is read. It removes what an
  earlier run left at PATH (`unlink(missing_ok=True)`); when that fails it is a
  `CheckError`, so the check prints "could not remove the earlier receipt PATH (...)"
  and exits 2 before anything runs. A check that stops before its pick now leaves no
  receipt at all; one that gets past the pick writes its own, as before. The module doc
  (The receipt), README and CHANGELOG say so. New tests in `tests/test_check.py`:
  - `test_a_check_that_fails_before_its_pick_leaves_no_earlier_receipt[kw0-...]`: an
    earlier `complete: true` receipt and `base="no-such-revision-xyz"` (the check
    report's probe): exit 2, "no merge base of no-such-revision-xyz", no receipt, no
    pytest run.
  - `test_a_check_that_fails_before_its_pick_leaves_no_earlier_receipt[kw1-...]`: the
    same with another error before the pick (`--package no-such-package`).
  - `test_an_earlier_receipt_that_cannot_be_removed_stops_the_check_before_anything_runs`:
    the unlink refused with PermissionError: exit 2, the message, no step run at all,
    no packages picked, and the earlier file left as it was.
- L2, fixed. The kit's write of the part entry at the cut (`_Part` in `testing.py`) moved
  into `_early_part_write`. An `OSError` there (mkdir, the part file's write or the
  `os.replace`) now passes in silence and removes the part file: another worker's write
  says the same, and the run's end writes the entry whole. I chose this over "one
  process alone writes it", because a single chosen worker that dies before its write
  would leave no early entry at all. The module doc (Selection) and CHANGELOG say so.
  New and changed tests in `tests/test_kit.py`:
  - `test_an_early_write_the_system_refuses_ends_no_collection[None]` and `[2]`: a
    conftest makes `os.replace` raise PermissionError for the whole of collection, so
    the write at the cut is refused on every system; the run exits 0, the end's entry
    reads 3 collected, 2 selected, 2 ran, `agree` true, and no `.part` file is left.
    Without xdist and with `-n 2`.
  - `test_a_run_cut_in_the_middle_has_already_said_what_it_collected` now runs
    `[None]` and `[2]`: the entry is in the file before the first test runs, with
    workers too (read in a worker, since the controller collects nothing).
- L3 and L4 are notes and stay as they are. Decisions M1 to M6 stand.

Each new test fails without the fix: with the source changes stashed, the five new
tests (three for L1, two for L2) failed and the two cut tests passed (they hold what
must stay); with them, all seven passed.

Runs:

- The seven new or changed tests, five times at `-n 2`: 7 passed each time
  (1.80 to 1.85 s).
- `tests/test_check.py` and `tests/test_kit.py`, `-n 2`: 533 passed, 1 skipped (60.9 s;
  again on the final tree, 62.6 s, the same).
- The whole moxi-dev package, `-n 2`, on the final tree: 3350 passed, 19 skipped
  (216 s). The run before it, with the code fix in but before Chromium was linked, had
  3350 passed, 18 skipped and 1 error,
  `empty_page/test_empty_page.py::test_each_named_page_on_an_empty_shell`, Playwright's
  browser missing: a sandbox matter, as the first builder found. Red at the base as well
  in the first builder's own run.
- moxi-dev's browser tests, `-m browser -n 2`, Chromium: 2 passed.
- `tests/test_contract.py`: 1 passed.
- `moxi-dev check --only` refs, names, ruff, pronouns, machine on `packages/moxi-dev`:
  exit 0 each. `ruff check packages/moxi-dev`: all checks passed.
- `moxi-dev check --only lint packages/moxi-dev`: sync pass, lint pass, exit 0.
- `moxi-dev check --static`: exit 1 on one step only, `tags fail`, every other step
  pass. Both hits were in the first builder's `CLOUD-REPORT.md` at the start (line 237,
  two stage tags), not in code. This report replaces that file, but the finding ids
  the brief asks for here (L1 to L4) are tags to that step too, so at this tip `tags`
  still fails on `CLOUD-REPORT.md` alone (7 hits, every one a finding id). The code,
  tests and docs of the fix hold none. Taking this file out of the tree before landing
  clears it.

Not done here, by the brief's own order: no CONTRIBUTING change, no Citations rows
moved (none were touched). Note for the lead, not built: `_ShardCount` in `testing.py`
makes the same unguarded early write onto the durations file under xdist; it is outside
this pass's two findings.

New tip: `8d5fa77d2` for the code; this report is the commit after it.

## The cloud session

- The notes copy: beside the checkout, at `../moxi-notes`. 757 MB, 36,477 files. How
  long its clone took I can't tell: it was there when the session started. Files I
  read, all in `notes/designs/long-cloud-check-in-two`: `cloud-prompt-lcc-b1-f1-fix.md`,
  `cloud-brief-lcc-b1-f1-fix.md`, `verify-b1-lcc-b1-vb1.md` and `b1-build.md` (its first
  120 lines, its two slices). Files I was sent to that were not there: none in the
  notes. The brief's helper scripts (`vm-suite.sh`, `vm-static.sh`, `mini2-turn.sh`), its
  gate file and the comms messages it cites are on the lead's computer only; I went on
  from the brief's text without them.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store here; no switch was added;
  - the test machines: no mini-2, mac-1, mini-1 or mac1-vm, no `moxi remote run`;
  - the commit step: no `moxi repo rules`, so no Commit-Check trailer; the messages
    follow the repo's style and end with `[skip ci]`;
  - skills: none here. The checklist's module-shaping was read as CONTRIBUTING.md's
    rules: the new helper sits in the package that uses it, with no new public name,
    and names follow its "Names in code" (a caught `exc`, a name that sounds like a read
    never writes).
- What I installed or worked around: uv's `native-tls` in `/etc/uv/uv.toml`, the
  `checker` user, uv and the CA bundle copied, the safe directory, tini from apt (about
  1 minute in all); a run script giving every command its throwaway home and temp root;
  Playwright's Chromium linked from `/opt/pw-browsers` (revision 1243) under the name it
  asks for (1248) (about 1 minute, and one suite run with an error before it).
  Commands past 2 minutes went to the background by the harness; I waited on each.
- Times (UTC): first command 07:31:22; first push 07:51; last push about 07:58. Test
  and check runs took about 17 of the 27 minutes.
- Token count, taken 07:56:58 UTC from this session's transcript, each assistant
  message once: input 113, cache read 5,581,193, cache creation 91,652, output 22,918,
  60 requests.

## Hand-in

state: done
left: none
owed: the Windows run of moxi-dev's new tests, which proves L2 where it was seen: `moxi remote run mini-2 -- uv run --locked python -m pytest packages/moxi-dev/tests/test_kit.py packages/moxi-dev/tests/test_check.py -n 2 -k "early_write or cut_in_the_middle or earlier_receipt or fails_before_its_pick"`
owed: the same on macOS: `moxi remote run mac-1 -- uv run --locked python -m pytest packages/moxi-dev/tests/test_kit.py packages/moxi-dev/tests/test_check.py -n 2 -k "early_write or cut_in_the_middle or earlier_receipt or fails_before_its_pick"`
owed: moxi-dev's browser tests in Firefox and WebKit, which this place can't run: `uv run --locked python -m pytest packages/moxi-dev -m browser -n 2` with each of those browsers
owed: the lead's `moxi rounds check moxi/long-cloud-check-in-two B1 --wait` on this tip, and the re-check

Both findings are fixed with tests that fail without the fixes, and the whole moxi-dev
suite, its browser tests in Chromium, its contract test, lint and the static check
(apart from the tags step's hits in this report file) pass here. The builder
finishes, by the commission; the lead queues the finish.

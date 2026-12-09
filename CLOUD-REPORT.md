# Cloud report: a scoped check that can't compare a changed page's built files fails

## Start commit
`7b8491c9dd51f0e08a6d0833e2d9593ba053274f` (present; branched from it directly).
Branch: `claude/cloud-cws-b1-check-web-skip`.

## What was built (one commit, packages/moxi-dev only)
- `src/moxi_dev/check.py`: `_web` gains a keyword-only `changed: Sequence[str] | None`
  (default None). `_Steps.all` passes `self.changed` (None under `--full`). When node, npm
  or the root's `node_modules` is missing and any changed path is a web input
  (`stamp.is_input`), the printed line keeps its existing reason (`no node_modules at the
  root (run \`npm ci\`)` / `no node on PATH` etc.) and appends
  `; the change touched web inputs, so the check fails`; `result.web = "fail"` and `_web`
  returns False (the check stops before the sync). Otherwise unchanged: the line,
  `web skipped`, pass. `--package` still never calls `_web`. The module docstring's step 4
  says the same.
- `README.md` (the web build's stamp section) says the same.
- `CHANGELOG.md`: an Unreleased entry. Version not bumped (the repo dates versions at
  release; the Unreleased section is where changes go).
- `tests/test_check.py`: four new tests (below).
- `tests/test_stamp.py`: `test_check_fails_a_stale_stamp_before_the_sync` changed. After
  rebuilding the page it expected a scoped check that changed `packages/alpha/web/src/page.ts`
  to pass with no Node: exactly what the new rule forbids. It now expects
  `| stamps pass | web fail | sync not run |` and exit 1, with a comment. (A 5th file,
  beyond the design's "about 3".)

## Tests added (test_check.py, using the existing `_with_page`, `_tools`, `Runs` fakes; no real npm)
1. `test_a_scoped_check_that_changed_a_web_input_and_cant_compare_fails` (2 params: no node;
   no node_modules): a committed `packages/sessions/web/src/page.ts`, scoped check: exit 1,
   `| web fail | sync not run |`, no suites, npm never run, and the line with the reason plus
   "the change touched web inputs, so the check fails".
2. `test_a_scoped_check_with_no_web_input_changed_leaves_the_compare_out`: a changed `.py`
   only, no node_modules: exit 0, `web skipped`, today's line unchanged.
3. `test_full_without_node_leaves_the_compare_out_whatever_changed`: `--full`, a web
   change on the branch, no node: exit 0, `web skipped`, no "touched" clause.
4. `test_a_scoped_check_that_changed_a_web_input_compares_with_node`: node, npm and
   node_modules: `npm run check` runs once (the `which` path), `web pass`, no skip line.

None waits on time, a process or a socket, so no five-times run applies.

## Runs (as user `builder`, per the sandbox notes)
- New tests before the change (check.py at the start commit): 2 failed (test 1, both
  params: exit 0 where 1 is required), 3 passed (tests 2-4: unchanged behaviour).
- New tests after: 5 passed, 0.85 s.
- moxi-dev whole suite (`pytest -q -n 4`): first run 1 failed (the stamp test above,
  fixed), then **2484 passed, 17 skipped, 0 failed, 52 s**.
- `moxi-dev check --static`: all static steps pass, exit 0, 209 s.
- `npm ci` worked in this sandbox (Node 22 is installed); `npm run check`: "13 package(s),
  types and built files match", 3 s.
- `moxi-dev check --base 7b8491c…` at the tip, without node_modules: `stamps pass | web
  skipped` (this change touches no web input, so the new rule correctly does not fire),
  then `lint fail (moxi-dev)`, exit 1, 205 s.
- Same, with node_modules: `stamps pass | web pass | sync pass | lint fail (moxi-dev)`,
  exit 1, 213 s.

## Failures and causes
- `lint fail (moxi-dev)`: deptry `DEP001 '_wmi' imported but missing` at
  `tests/test_kit.py:820`, a Windows-only stdlib import in a test skipped off Windows.
  Not in a file this build touches; the line exists at the start commit. Judged this
  sandbox's / pre-existing (deptry on Linux does not count `_wmi` as stdlib). Because the
  lint failed, the check ran no suites; the suite was run directly instead (above).

## Scan
First run (exit 3): one hit, `session-link` on the build commit's message line 16, a
`Claude-Session:` trailer the session's attribution default added. The repo's provenance
rule wins, so the trailer was dropped from the message (code unchanged), both commits
were remade, and the scan rerun over both commits and the tree: **exit 0**, no hits.
Own read of `git diff 7b8491c..HEAD`: no home path, machine name, user name, token or key.

## Decisions the design left open
- How `_web` gets the changed paths: a keyword-only `changed` argument defaulting to None
  (minor; forecloses nothing).
- Line wording: kept the existing reason text verbatim and appended
  "; the change touched web inputs, so the check fails" (minor).
- A scoped check whose web-input change picks no package never reaches `_web`
  (`result.web = "skipped"` when nothing is chosen). In practice every web input picks a
  package (a `web/` path its package; `tools/web/` and `package-lock.json` every package),
  so this is unreachable today; left as is (minor).

## Deploy steps
None.

## Before the local checks
- The stamp test change in `tests/test_stamp.py` is behavioural: a reviewer should agree a
  scoped check with a changed `web/` source and no node_modules must fail.
- The `_wmi` deptry failure will show on Linux lanes regardless of this build.

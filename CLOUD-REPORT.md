## Fix pass (pbc-b1-f2)

Fix pass pbc-b1-f2-fix of the round's B1, in a cloud sandbox (Linux, Chromium). Base
f233dd352 (the first cloud builder's tip on claude/cloud-build-pbc-b1-f1, the same files
as c89b8ad475 apart from CLOUD-REPORT.md). Branch claude/cloud-build-pbc-b1-f1-pbc-b1-f2.

- **Merge**: none. The brief's note asks for no merge of main, and none was made.
- **L21 (minor)**: fixed in 887b35d82. In `packages/ui/tests/test_browser_fixed_text.py`,
  `test_the_temp_path_reads_one_path_of_100_characters_so_a_path_that_clips_still_clips`
  no longer reads `tmp_path` at all. It makes its text from `MADE_UP_TEMP =
  "/tmp/pytest-of-someone/pytest-7/test_clip0"`, a made-up folder of 42 characters, the
  same on every system. The test also hands that folder to `FixedText(temp_dirs=...)`.
  The bound now sits on that folder (`len(MADE_UP_TEMP) < len(FIXED_TEMP)`), so it holds
  whatever the run's temp root is. I also checked the clip part, as the lead asked. It
  used the real folder too, both for the text that must clip and for the text after the
  fix, so under a temp folder longer than 100 characters the fixed text got shorter and
  could stop clipping. It now reads the made-up folder as well. The test is the only
  change: nothing in `browser.py` or any other shipped code. No new test was added. The
  changed test is the one that fails without the fix: at the base it fails under a long
  temp root (below).
- **Shown under a long and a short temp root** (this sandbox, Linux, Chromium,
  `PYTEST_DEBUG_TEMPROOT` from `mktemp -d`):
  - fix, temp root of 125 characters (under a parent of 115): test_browser_fixed_text.py
    `-m browser`: 6 passed.
  - fix, short root `/tmp/mx-XXXXXX` (14 characters): 6 passed.
  - base f233dd352, the same long root, `-k 100_characters`: 1 failed,
    `AssertionError: assert 184 < 100` (the test's own folder was 184 characters long).
  - base, short root: 1 passed.
- **Citations moved**: none.
- **Switches**: none.
- **New tip**: 887b35d82 (the fix), then this report as its own commit.

### Runs (cloud sandbox, Linux, 4 cores, Chromium), at 887b35d82

- ui plain suite, `uv run --locked python -m pytest packages/ui/tests -n 2`: 2302 passed,
  16 skipped, 194 s. This includes tests/test_contract.py.
- ui browser tests, part A (`test_browser_[a-m]*.py`, `-m browser -n 2`): 288 passed,
  2 skipped, 291 s.
- ui browser tests, part B (`test_browser_[n-z]*.py`, `-m browser -n 2`): 331 passed,
  7 skipped, 550 s.
- test_browser_fixed_text.py `-m browser -n 2`, five runs: 6 passed each time (about
  8.5 s each). The changed test waits on no clock, process or socket; the five runs are
  there anyway.
- `moxi-dev check --only names packages/ui`: pass. `ruff check` on the changed file: pass.
  `ruff format --check` would reformat lines of this file that were there before the fix.
  The repo's check runs no formatter (its ruff step passed), so nothing was reformatted.
- `moxi-dev check --only lint`: exit 1, from moxi-dev alone:
  `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from the dependency
  definitions`. That file is untouched since the base (its last change is 02d9b20d4), so
  the same red shows at the base. ui's import rules and deptry pass.
- `moxi-dev check --static`: exit 1, from `tags fail` alone. Every hit is in
  CLOUD-REPORT.md (finding ids in the previous cloud report). That file is the cloud
  session's report and not part of the fix; the fix's diff holds no tag. names, ruff,
  refs, release, pronouns, machine, times, reads and starts pass.

## The cloud session

- **The notes copy**: /home/user/moxi-notes, beside the checkout. 764M, 36,840 files
  (outside .git). I can't tell how long its clone took: it was cloned before my first
  command. Files I read in notes/designs/pictures-beside-checks:
  cloud-prompt-pbc-b1-f2-fix.md, cloud-brief-pbc-b1-f2-fix.md,
  recheck-b1-pbc-b1-f1.md (whole), and the headings of b1-build.md. I used the start
  checkout's CLOUD-REPORT.md for the earlier pass's Hand-in shape.
- **Files named but not here**: the helper scripts under /home/jpluto/tmp (vm-suite.sh,
  vm-static.sh, mini2-turn.sh) and the gate file /home/jpluto/tmp/rl-checks/gate/no-lane-here.
  Both were named in the brief, and both were replaced by local runs as the prompt says.
  The comms messages the brief cites are not here either; I worked from the brief's own
  text. lead-notes.md is cited by the re-check and is in the copy, but I did not need it.
  None of this stopped the work.
- **What this session could not do** that a builder on the lead's computer does:
  - the moxi rounds commands (claim, next, check, merge-target, finish, switch, render);
  - Windows (mini-2) and macOS (mac-1) runs, and runs on mini-1 or mac1-vm;
  - Firefox and WebKit runs, and a look at a render test's picture;
  - the commit skill and `moxi repo rules`: I committed in the repo's style with
    `[skip ci]` as the last line and no trailers;
  - skills: none was here. I worked from CONTRIBUTING.md's rules and the brief's: a
    test-only change, no tags in code or commit prose, no machine or home path.
- **Installs and workarounds**: uv native-tls config, the checker user, the CA bundle
  copy and tini: about 1 min. The preinstalled Chromium is revision 1243 but Playwright
  asks for 1248, so I symlinked both chromium and headless-shell under 1248: about 1 min.
  The CA bundle path must be the readable copy for checker, or uv can't build its HTTP
  client.
- **Times (UTC)**: first command 11:55:12. Fix pushed 11:59. Last push: the report
  commit, about 12:25. Tests and checks ran from about 11:56 to 12:23, about 25 of the
  roughly 30 minutes of wall time.
- **Tokens** (taken 12:23:55 UTC, summed once per message id over this session's
  transcript): input_tokens 73, cache_read_input_tokens 2,776,752,
  cache_creation_input_tokens 58,590, output_tokens 11,218, requests 39.

## Hand-in

state: done
left: none
owed: Windows run (mini-2): uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py -m browser -n 2
owed: macOS run (mac-1), where L21 failed at c89b8ad475: uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py -m browser -n 2
owed: Firefox run: uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py -m browser --ui-browser firefox -n 2
owed: WebKit run: uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py -m browser --ui-browser webkit -n 2
owed: the render step at the tip: moxi rounds render moxi/pictures-beside-checks B1
owed: the check: moxi rounds check moxi/pictures-beside-checks B1 --wait

L21 is fixed in the test alone and committed (887b35d82), with nothing uncommitted. The
test reads a made-up 42-character folder instead of its own, so both its length check and
its clip check hold under any temp root. It is green here under a 125-character root and a
14-character root, and at the base it fails under the long one. ui's whole plain and
browser suites pass here in Chromium. The static and lint reds come from CLOUD-REPORT.md's
tags and moxi-dev's `_wmi` deptry line, and neither is from this fix. The finish is the
builder's in the commission, but this pass hands in and the lead queues it.

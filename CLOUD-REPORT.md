## Fix pass (hd-b30-f1)

One finding, L241 of lead-finding-b30-l241.md, on branch `claude/cloud-build-hd-b30-f1`,
started at `570f142b3` (the first cloud builder's tip; the same files as `67fa873283` on the
lead's computer). Every run below was made in this cloud sandbox: Linux, 4 cores, Chromium
only.

**Merge:** none. The brief's note says no merge of main, and this session fetched none.

**L241 (major), fixed in `4d425b12f`.** The three tests gave a project setup the folder
`/work/mine` or `/work/queue`. On Windows such a path has no drive, so
the catalog's path check (`catalog._path`) reads it as relative and refuses it: "cwd is the relative path ...; give an
absolute path, or one starting with ~". The setup was refused before the test reached
`listed`. That refusal is right, so no product code changes and the pass is not blocked. Each
of the three now takes a folder under its own `tmp_path`, written with `.as_posix()`, as its
neighbour `test_an_agent_whose_work_dir_is_gone_says_so` does:
- `test_listed_is_no_launch_setting_and_a_value_not_true_or_false_is_an_error`: the setup's
  folder is `tmp_path/mine` in both files the test writes. The `LaunchRequest` it resolves now
  starts in `tmp_path` instead of `/work`.
- `test_the_page_sets_and_clears_listed_and_another_edit_keeps_it` and
  `test_the_page_is_refused_a_listed_that_is_not_true_or_false`: `QUEUE_FILE`'s
  `/work/queue` becomes `tmp_path/queue`, and every `was` the page sends says the same folder.

What each test asks for is unchanged. No test was added: the fix is to tests whose red shows
only on Windows. On Linux, `/work/...` is absolute, so the old tests are green there and no
Linux run can make them fail. The Windows run that proves the fix is owed (Hand-in).

**The same kind of path elsewhere:** I read the build's other changed tests once
(`git diff f98e33c 570f142b3` over `packages/*/tests`). No other changed file gives a setup or
a launch a POSIX-only absolute folder. In test_agents_read.py, other tests still write
`/work/mine`, `/work/queue` or `/work` into a presets file, a launch row or `api.Running`.
Each of those is only read back and never checked as a folder, and all of them passed in the
Windows run that found L241 (1,214 passed, 3 failed). I left them as they are, since the brief
says to change nothing else.

**Citations moved:** none.

**Runs at `4d425b12f`** (Linux sandbox, `-n 2`, each with its own `PYTEST_DEBUG_TEMPROOT`):
- `packages/launcher/tests/test_agents_read.py`, before the commit: 51 passed, 4.7 s.
- The whole non-browser launcher suite (`test_contract.py` included): 15198 passed,
  14 skipped, 0 failed, 1031 s.
- Launcher's browser tests in Chromium (`-m browser`), 610 tests in five parts of at most
  140, one after another: 610 passed, 0 failed.
  The parts were 88 passed (355 s), 124 passed (715 s), 136 passed (584 s), 140 passed (628 s)
  and 122 passed (460 s). The brief asks for four parts of at most 140, but 610 tests don't
  fit in four, so I made five.
- `moxi-dev check --only names packages/launcher`: exit 0. `ruff check` on the touched file:
  all checks passed.
- `moxi-dev check --static`: exit 1, and the only failure is in this report. Before the report:
  every check passed but `machine`, which flagged a home folder in the first builder's
  CLOUD-REPORT.md, the file this one replaces. With this report: `machine` passes, and `tags`
  fails only on this report's own finding ids. The brief asks the report to cite each finding
  by id, and the tags check refuses ids in any file of the repository. No code or test file
  has a hit. The report goes to the notes, so it should not land.
- `moxi-dev check --only lint`: exit 0 (sync pass, lint pass).

**New tip:** `4d425b12f` (the fix). This report is the commit after it.

## The cloud session

- **The notes copy:** a clone of moxi-notes beside the moxi checkout, 807 MB with 38,788
  files (all tracked). Its clone was made before this session started, so I can't tell how
  long it took. Files of it I read: `notes/designs/home-design/cloud-prompt-hd-b30-f1-fix.md`,
  `cloud-brief-hd-b30-f1-fix.md`, `lead-finding-b30-l241.md`, and `b30-build.md` (its
  headings, its S5 runs and its Hand-in). Files I was sent to that were not there: none the fix
  needed. The brief's helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh), its gate
  file, and the comms messages it cites are on the lead's computer only, and the prompt said
  so. I went on from the brief's text.
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round
    store here. No switch was added.
  - The test machines (mini-2 Windows, mac-1 macOS, mini-1, mac1-vm) and `moxi remote run`:
    the Windows run that proves L241 is owed.
  - The commit step (`moxi repo rules` and its Commit-Check trailer): commits are in the repo's
    style, end in `[skip ci]` and carry no trailers.
  - Skills: none of the skills the brief names exist here. I read CONTRIBUTING.md's naming
    rules instead. The test names are unchanged and the new local names (`mine`, `queue`)
    follow the file's own words.
  - Firefox, WebKit, the render set and a look at its pictures. No page changed, so none is
    owed for this fix beyond what the first builder's Hand-in already lists.
- **Installed or worked around**, about 5 minutes in all:
  - uv set to trust the system certificates (`native-tls`, reported as deprecated but it
    works).
  - A non-root `checker` user, uv and the CA bundle copied where that user can read them, and
    the checkout given to that user before each run.
  - tini installed from apt.
  - The preinstalled Chromium (revision 1243) and its headless shell symlinked under the names
    Playwright asks for (1248), in that user's Playwright cache.
  - The first browser chain ran nothing, because the paths were relative to the package (exit
    5, under a minute). I fixed the paths and started it again.
  - Long runs (the plain suite and the browser parts) went detached with a log, since a
    foreground command here ends at 10 minutes.
- **Times (UTC, 2026-12-31):** first command 05:21:45. Fix pushed 05:27:41. Last push: this report's, at about 06:44.

  Test and check runs took about 85 minutes of the wall time.
- **Tokens**, summed once per message id from the newest transcript under the root user's
  Claude projects folder, taken at 06:42 UTC: input 95, cache read 4,525,115, cache creation
  82,415, output 19,100, over 51 requests.

## Hand-in

state: done
left: none
owed: the Windows run of the fixed file on mini-2: `uv run --locked python -m pytest packages/launcher/tests/test_agents_read.py -n 2`
owed: the same file on mac-1 (macOS): `uv run --locked python -m pytest packages/launcher/tests/test_agents_read.py -n 2`
owed: the scoped cloud check at the new tip: `moxi rounds check moxi/home-design B30 --wait`

L241 is fixed in one commit, `4d425b12f`, which changes test code only. Nothing is in the tree
uncommitted. The first builder's own owed runs (Firefox and WebKit browser suites, the render
set) stand as its Hand-in lists them; this pass changes no page. The finish is the lead's to
queue.

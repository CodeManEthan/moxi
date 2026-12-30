## Fix pass (hpf-b4-f1)

The fix starts at `8eb554bffb2db7993224ab74cde660e4bd92b948` (the cloud form of
16a71a72e1), branch `claude/cloud-build-hpf-b4-f1`. **No merge**: main was neither
fetched nor merged, as this session's prompt says, so the merge brought nothing and
touched no finding's code. One commit holds the five fixes (`df73a5bb4`); a second,
`e4cd388cd`, only corrects the new constant's comment (the built files' stamp follows,
the built code is the same). This report is its own commit after them.

**L1 (fixed).** The shared place is ui's test shell (`moxi_ui.testing.shell`), which
every browser test shell of every package starts from. `write_stand_ins` now writes a
`gh` signed in nowhere into the shell's stand-in folder (`<home>/bin`): a `/bin/sh`
script on Linux and macOS and a `gh.cmd` on Windows, as the harness stand-ins are,
which prints gh's own "To get started with GitHub CLI, please run:  gh auth login" and
exits 4. That folder comes after a test's own programs under the test temp root and
before the rest of PATH, so a test's own `gh` (projects' `test_browser_home_github.py`
stand-in) still wins, and the machine's `gh` is never found. `shell_env` also takes
`GH_TOKEN`, `GITHUB_TOKEN`, `GH_ENTERPRISE_TOKEN` and `GITHUB_ENTERPRISE_TOKEN` out of
the shell's environment, also when a test's `env` names them. (The shell already kept
only a fixed list of this process's variables, none of them a token; the drop covers a
test's `env`.) projects' kit (`projects_page_kit.signed_out_gh`) and the copy of it in
`test_browser_components.py` are removed, since the shell does it for them. ui's
CHANGELOG has a line for module authors.
- Which test files mount the form: the form (`<moxi-projects-add>`) is rendered only
  inside Home's add `<dialog>` (`home-projects.ts` renders `#dialog()` only while the
  window is open or kept), and it reads `/api/github-account` when it connects. I found
  the files by grepping every package's tests for `add-dialog`, `moxi-projects-add`
  and `Add project`: launcher `test_browser_home_added.py`; projects
  `test_browser_home_projects.py`, `test_browser_home_github.py`,
  `test_browser_components.py`, `test_browser_folders.py`, `test_browser_page.py`,
  `test_browser_panel.py`, `test_browser_frame.py`, `test_browser_whole.py` (the last
  several only name the words; the first three open the window). No comms test names
  any of them, so no comms file mounts the form. moxi-dev `test_page_readers.py` and
  projects `test_for_path.py` name it in text only, with no shell. With the stand-in in
  ui's shell, all of them are covered, in any package, with no per-file copy.
- Tests (red at the base, green now): ui
  `test_testing.py::test_a_shell_finds_a_gh_signed_in_nowhere_and_no_token` (a `gh`
  on the outer PATH that records a call is not found; the stand-in answers exit 4 with
  gh's words; no token variable is in the env, from this process or a test's `env`)
  and `test_a_shell_keeps_a_tests_own_gh_ahead_of_its_stand_in`.

**L2 (fixed).** `github_new._origin` takes its deadline when it starts; its second git
call (`git remote`) gets the time left until then, and none is started when nothing is
left (it answers `""`, "git didn't say", as for a timeout). Test:
`test_github_new.py::test_one_read_of_origin_with_a_slow_git_stays_inside_its_budget`,
a git that spends 0.6 s of a 1 s budget on each call: the two calls' budgets sum to at
most the budget. Red at the base (the second call got the whole 1.0 s again).

**L3 (fixed).** `first_line` is `last_line`, in the code, `__all__` (sorted) and the
tests. New test `test_the_line_gh_failed_on_is_its_last`.

**L4 (fixed, by doubling).** `shellWord` in `github-model.ts` doubles the same
characters the core's `pasted_line` doubles for PowerShell (its `_PS_QUOTES`): the plain
quote and the four typographic ones, U+2018, U+2019, U+201A and U+201B. Why not the
ready-made line: no answer the page has before the act carries the project's folder
and could carry the line with no new route. `/api/github-account` names no project, and
the only other is the add's own answer, projects' general one, used by every caller of
the add; putting a publishing-tied line in it would widen M1's tie to every add. So the
page's quoter keeps the core's rule. The node test "a path is one word in either shell"
now checks a Windows folder with all four typographic quotes and a POSIX one with U+2019
(left bare inside single quotes there). Red at the base (1 of 13 failed). The built
files were rebuilt with `npm run build` (only projects' `add.js`, `home-projects.js`
and stamp changed) and `npm run check` matches.

**L5 (fixed, test only).** `test_github_new.py::
test_a_ticked_check_on_a_repo_gh_stopped_on_and_not_read_again_says_it_is_off`: Public
with the check, `gh repo create` and the second read of the name both hang, the act's
limit stops them: `state` `timeout`, `marked` false, `enable` the
`moxi publishing enable ROOT --github someone/robotics` line, the name was read again,
and no mark was made. It passes at the base too: the finding was a missing test, and
the code already did this.

L6, L7 and L8 stay no-action, and M1 to M3 stay as built. Nothing calls `gh` with
`--push`, the host is still the one constant, the project stays whatever gh says. No
test made a real repo or reached GitHub.

**Citations moved:** none.

**Runs (cloud container, Linux, 4 cores, Chromium only).**
- Base, from the first builder's report: projects suite 992 passed, 28 skipped.
- projects plain suite, `-n 2`: **995 passed, 28 skipped** (35 s). The three new tests
  are the difference.
- projects browser suite, `-m browser -n 2`, whole, in one run: **212 passed** (248 s).
  Run again since the first builder's run because the kit and the shell changed.
- projects web `npm test`: **249 passed** (the L4 check extends a test). Red at the base:
  1 of 13 in `github-model.test.mjs`. `npm run build` and `npm run check`: types and
  built files match.
- New tests red at the base, run against the base's code: the L2 test failed (the
  second call's budget was 1.0 s); the L1 ui test failed (the outer `gh` was found);
  the L3 test fails by name. The L5 test passes at the base (a missing test, not a bug).
- ui plain suite, `-n 2`: **2307 passed, 15 skipped** (215 s).
- ui browser suite, `-m browser -n 2`, in three parts by file: 274 passed (491 s),
  220 passed (239 s), 200 passed and 9 skipped (249 s): **694 passed, 9 skipped**.
- launcher `test_browser_home_added.py`, `-m browser -n 2`: **14 passed** (114 s), with
  the stand-in now under its shells. The rest of launcher's browser suite was not run.
- Five repeats under `-n 2` of the timed tests of `test_github_new.py` (the L2 and L5
  tests, the hang, the late answer and the too-little-time test): 6 passed each time.
  Five repeats of the two new ui tests (they wait on a process): 2 passed each time.
- `tests/test_contract.py`: projects 1 passed, ui 1 passed.
- `moxi-dev check --only names packages/projects packages/ui`: exit 0. `ruff check
  packages/projects packages/ui`: clean. `moxi-dev check --only lint packages/projects
  packages/ui`: sync pass, lint pass, exit 0.
- `moxi-dev check --static`: exit 1, from `CLOUD-REPORT.md` alone: the first builder's
  report text (round tags and a home folder) failed its tags and machine steps; names,
  ruff, refs, pronouns, times, reads, starts and release passed, and no code file was
  named. This report names the findings by id, which the tags step also refuses in a
  file of the repo: the report is for the lead's build report, not for main.

## The cloud session

**The notes copy.**
- It was at `moxi-notes` beside the moxi checkout: 781M (`du -sh`) and 37835 files
  (outside `.git`). It was cloned before my first command, so its clone time isn't
  known.
- Files read: `notes/designs/home-project-form/cloud-prompt-hpf-b4-f1-fix.md`,
  `cloud-brief-hpf-b4-f1-fix.md`, `verify-b4-hpf-b4-vb1.md` and `note-b4.md` in full;
  `b4-build.md`, its slices and decisions (about its first 150 lines).
- Not read: `design.md` sections 6, 6.4 and 10, which the lead's note names; the check
  report quotes what each finding needs, and I went on from it. Every file named was in
  the copy: none was missing. The comms messages, logs and helper scripts the brief
  names are on the lead's computer, and the brief's text was enough.
- The repo's `CONTRIBUTING.md` was read in place of the commit and module-shaping
  skills.

**What this session could not do that a builder on the lead's computer does.**
- No `moxi rounds` command (merge-target, check, finish, switch): no round store here.
  No switch was added.
- No mini-2, mac-1, mini-1 or mac1-vm runs, and no `vm-suite.sh` or `vm-static.sh`.
- No commit step with `moxi repo rules` and no Commit-Check trailer: commits are under
  the container's identity, with `[skip ci]` as the last line.
- No skills. Without module-shaping: the one shared place for the stand-in was ui's
  test shell, which every browser test shell already starts from; it adds no public
  name (two private constants and a docstring line) and only changes test kits.
- No Firefox, WebKit or render set, and no look at a picture.

**What I installed or worked around, and what each cost.**
- uv's native TLS in `/etc/uv/uv.toml`, the `checker` user, uv and the CA bundle copied
  for it, the safe directory, and tini from apt: about 1 minute.
- Node was on the machine but not on the checker's PATH: linked into `/usr/local/bin`,
  then `npm ci` at the root: about 1 minute.
- Playwright wanted Chromium revision 1248 and the machine has 1243: the preinstalled
  folders were linked under the revision Playwright asks for. Under a minute; every
  Chromium run passed with it.
- Runs past ten minutes went in the background, detached, with logs in the scratch
  folder; nothing of mine runs now.

**Times (UTC).** First command 21:44:26; the code's last push 22:32; this report's push
follows. Test and check runs took about 33 minutes of the wall time (browser runs about
22 of them).

**Tokens**, taken at 22:32 from this session's transcript (each assistant message
counted once): input 177, cache read 12050077, cache creation 146346, output 36014;
94 requests.

## Hand-in

state: done
left: none
owed: the rest of launcher's browser suite in Chromium, run in four parts as the brief says (`uv run --locked python -m pytest packages/launcher/tests -m browser -n 2`), since ui's test shell changed under it; only `test_browser_home_added.py` ran here
owed: every other package's browser suite that starts a ui test shell, for the same reason (the queue's batch CI covers them)
owed: Windows (mini-2): `~/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 uv run --locked python -m pytest packages/ui/tests/test_testing.py -k "gh_signed_in_nowhere or own_gh_ahead"` (the `gh.cmd` stand-in)
owed: Windows (mini-2): `~/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 uv run --locked python -m pytest packages/projects/tests/test_github_new.py`
owed: Windows (mini-2): `~/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 uv run --locked python -m pytest packages/projects/tests/test_browser_home_github.py packages/launcher/tests/test_browser_home_added.py -m browser`
owed: macOS (mac-1): `moxi remote run mac-1 uv run --locked python -m pytest packages/ui/tests/test_testing.py packages/projects/tests/test_github_new.py` (one package per run)
owed: Firefox and WebKit: `uv run --locked python -m pytest packages/projects/tests/test_browser_home_github.py -m browser --browser firefox` and `--browser webkit`
owed: the render set and its judge for projects' three render tests of the box, unchanged in code here: `uv run --locked python -m pytest packages/projects/tests/test_browser_home_github.py -m ui_render --ui-shots`
owed: `moxi-dev check --static` on the lead's computer through `vm-static.sh`, and `moxi rounds check` at the tip
owed: the real run on the operator's GitHub account (a private repo made and removed), as before

All five findings are fixed, each with a test; L1 to L4 are red without their fix and L5
is a new test of code that already held. The fix touched ui's test shell besides
projects, since the shell is the one place every browser shell starts from: ui's plain
and browser suites passed whole here. No question for the operator.

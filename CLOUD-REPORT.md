## Fix pass (pbc-b2-f2)

Start: 9aa51745db (the first builder's tip; on the lead's computer 6df038a330). No
merge: the brief says no merge of main, and none was made. Fix commit: 350650aae.

The product is right in all three; only packages/rounds/tests/test_render_step.py
changes. No file under packages/rounds/src changes; no changelog line; no Citations
rows moved; no switch.

### Each finding

- L33 (minor), fixed. A new helper `listed_worktrees(repo)` in the test file reads
  `git worktree list --porcelain`, takes its `worktree ` lines and returns them as
  `Path`s.
  - `test_both_halves_are_shot_in_the_kept_worktree_and_compared`: now
    `kept in listed_worktrees(repo)`, not `str(kept) in` the text of `git worktree list`.
  - `test_the_kept_worktree_is_moved_to_the_next_tip_or_made_again`: now
    `listed_worktrees(repo).count(kept) == 1`, so it still means "listed exactly once".
  - `test_the_base_argv_is_recorded_with_home_paths_contracted`: now
    `Path(shots_word).name == "base"`, and it still asserts the `~` at the start.
  - Nothing is loosened for Linux or macOS, and no skip is added.
  - The Windows proof is a throwaway `PureWindowsPath` probe, run here. A kept path
    `C:\Users\u\AppData\Local\Temp\mx-ab\scratch\render-worktree` against porcelain text
    that lists `C:/Users/u/AppData/Local/Temp/mx-ab/scratch/render-worktree`: the old
    text check gives False, the new check gives True with a count of 1. The word
    `~\.local\share\moxi\shots\proj-a\a-round\B1\abc\base`: the old `endswith("/base")`
    gives False, `PureWindowsPath(word).name == "base"` gives True, and
    `startswith("~")` gives True.
  - New tests: none. The three tests above are the ones that changed. They failed
    without the fix on Windows (mini-2, the finding's run). On Linux they passed before
    the fix and after it.

### The same kind of comparison elsewhere

I read the rest of test_render_step.py, and the B2 changes to render_v1.py,
test_report_block.py and test_verdict.py, for path text compared with text the OS or
git formats. I found no other case, so nothing else changed:
- The `f"{shots_dir}/compare.json"`, `f"{shots_dir}/base"` and
  `f"{opened.parent}/render-B1.md"` strings (lines about 822–841, 961–1047, 1287, 1494)
  are compared with text the product writes itself, with a literal "/". They passed on
  mini-2, so they are not this fault.
- `any(str(kept) in one.why ...)` (about line 1272) reads the product's own `str()` of
  the same path, and it passed on Windows.
- The `"folder": str(shots_dir)` values in test_verdict.py are built with `str()` on both
  sides.

### Runs (this cloud sandbox, Linux, Chromium-less runs only)

- test_render_step.py, whole, -n 2: 106 passed in 20.3 s.
- tests/test_contract.py of rounds: 1 passed.
- ruff on the file: all checks passed. `moxi-dev check --only names packages/rounds`:
  pass.
- `moxi-dev check --static` exited 1, on tags only (every other step passed or did not
  run): `tags fail`. Every hit is in CLOUD-REPORT.md, the first builder's report at the
  start, which cites finding ids. That file is the same at the base, and this report
  cites them too. No hit is in code or tests.
- No browser tests, whole suite or repeats, as the cloud prompt says for a tests-only
  pass.

## The cloud session

- The notes copy: /home/user/moxi-notes, 767M, 36990 files. I can't tell how long its
  clone took, since it was there at the start.
- Files I read: notes/designs/pictures-beside-checks/cloud-prompt-pbc-b2-f2-fix.md,
  cloud-brief-pbc-b2-f2-fix.md, lead-finding-b2-l33.md, and the outline of b2-build.md
  (its headings).
- I did not read b2-build.md whole. The finding and the brief's scope were enough for a
  tests-only fix.
- Missing: nothing. The helper scripts the brief names under /home/jpluto/tmp are the
  lead's computer's, and the cloud prompt says they are not here.
- Not done here, which a builder on the lead's computer does:
  - the moxi rounds commands (claim, next, check, merge-target, finish, switch);
  - the runs on mini-2, mac-1, mini-1 and mac1-vm;
  - moxi repo rules and its Commit-Check trailer (I committed in the repo's style and
    ended the message with [skip ci]);
  - the skills (I read CONTRIBUTING.md's ways where needed);
  - vm-suite.sh and vm-static.sh (I ran their checks here).
- Installed or worked around, about 1 minute in all: uv's native-tls, the checker user,
  uv and the CA bundle copied, and tini.
  - A probe run without SSL_CERT_FILE failed to build uv's HTTP client and was run again.
- Times (UTC): first command 13:55:41; fix pushed 14:02:50; last push follows this
  report, at about 14:04. Test and check runs took about 5.5 minutes of the wall time,
  most of it the static check (185.6 s).
- Tokens at 14:03:12 UTC, from
  /root/.claude/projects/-home-user/2b42d5e5-64ad-59b8-b662-73bb5da1247e.jsonl:
  - input 45
  - cache read 1,516,914
  - cache creation 51,145
  - output 9,014
  - requests 23

## Hand-in

state: done
left: none
owed: the Windows run of the file on mini-2: `moxi remote run mini-2 -- uv run --locked python -m pytest packages/rounds/tests/test_render_step.py -n 2`
owed: the macOS run of the file on mac-1: `moxi remote run mac-1 -- uv run --locked python -m pytest packages/rounds/tests/test_render_step.py -n 2`
owed: the lead's whole check of the tip (`moxi rounds check moxi/pictures-beside-checks B2 --wait`)

L33's three tests now compare paths, not path text. The fix is test-only, at 350650aae.
Its Linux runs are green, and a PureWindowsPath probe shows that the new comparisons
hold for the two Windows texts in the finding.

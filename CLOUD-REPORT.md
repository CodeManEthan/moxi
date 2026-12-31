## Fix pass (fxca1-f1)

Base: `c7e391a895` on `claude/cloud-build-fxca1` (the same files as `99bbc3228b` on the lead's computer). Branch `claude/cloud-build-fxca1-f1`.

- Merge: none. The lead's note says no merge of main, and the cloud prompt forbids it.
- L1 (minor), fixed: commit `7437715c1` (`cache: a changelog line for the watcher's read times`). One bullet was added at the top of `## Unreleased` in `packages/cache/CHANGELOG.md`. It says that a session whose last request came during a slow Watcher tick keeps its clock, because each session is read at the time of its own read. That time is the record's `read_at`, and a stamp past its read by more than the skew limit still reads `future-stamp`. I read it against `watch.py`'s diff in `58bcd4afe`. No test: it is a changelog line, and the brief owes none.
- L2 and L3: no action, as the lead's note says.
- Citations moved rows: none.
- New tests: none.
- Runs, all on the cloud sandbox (Linux, 4 cores, run as user `checker`, homes redirected to a scratch folder):
  - `moxi-dev check --only names packages/cache`: exit 0. `--only pronouns` and `--only machine`: exit 0.
  - `moxi-dev check --only lint packages/cache`: sync pass, lint pass, exit 0.
  - `moxi-dev check --static`: exit 0. Tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass.
  - `packages/cache/tests/test_contract.py`: 2 passed.
  - cache plain suite, `pytest packages/cache -n 2`: 1027 passed, 8 skipped (25.7 s).
  - cache browser tests in Chromium, `-m browser -n 2`, one file per run: chip 21, homes 1, others 17, page 21, questions 27. That is 87 passed, 0 failed. No other cache test file has browser tests.
- New tip: `7437715c1` (code), followed by this report's commit.

## The cloud session

- The notes copy was at `/home/user/moxi-notes`, beside the checkout: 838M, 39860 files. I can't tell how long the clone took, because it was ready before my first command.
- Files I read: `notes/designs/fixes-cache-1/cloud-prompt-fxca1-f1-fix.md`, `cloud-brief-fxca1-f1-fix.md` and `verify-b1-fxca1-vb1.md`. I took `b1-build.md` from the first builder's CLOUD-REPORT.md in the checkout (same content, first lines read) and did not open it in the notes copy.
- Missing from the copy: nothing I needed. The brief's helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh) and the comms messages it cites live on the lead's computer. I went on without them.
- What this session could not do:
  - No `moxi rounds` commands (claim, next, check, merge-target, finish, switch): there is no round store here.
  - No mini-2, mac-1, mini-1 or mac1-vm, and no `moxi remote run`.
  - The commit skill's `moxi repo rules` step and its Commit-Check trailer could not run. I committed in the repo's style with `[skip ci]` as the last line.
  - No skills. CONTRIBUTING.md's "Versions and the CHANGELOG" rules were followed in their place: a new bullet at the top of Unreleased, and no other line changed.
- What I installed or worked around, each in about a minute or less:
  - uv `native-tls` in /etc/uv/uv.toml.
  - A `checker` user, with uv and the CA bundle copied for it.
  - tini.
  - Chromium 1243 symlinked as the revision Playwright asks for (1248). The browser tests ran on it.
  - My first `--static` call also passed `--base`, which the tool refuses. I ran it again without `--base`.
- Times (UTC):
  - First command: 17:17:48.
  - Code push: 17:21:01.
  - Report push: about 17:33.
  - Test and check runs: about 12 of the roughly 15 minutes of wall time.
- Tokens, taken at 17:31:47 UTC: input 40, cache read 1,291,531, cache creation 46,024, output 7,765, requests 21.

## Hand-in

state: done
owed: Windows cache suite: moxi remote run mini-2 packages/cache (plain and -m browser)
owed: macOS cache suite: moxi remote run mac-1 packages/cache (plain and -m browser)
owed: Firefox and WebKit browser runs: pytest packages/cache -m browser --browser firefox --browser webkit
owed: moxi repo rules Commit-Check on 7437715c1 (not available in the cloud)

The fix pass is one changelog line for L1. Nothing is left uncommitted.

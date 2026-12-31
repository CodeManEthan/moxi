## Fix pass (mpg-b2-f1)

Branch `claude/cloud-build-mpg-b2-f1`, from 9aa2e20c2e (the first builder's tip; the same files as 93659341a1 on the lead's computer). The fix is one commit, 0e40d91e3. Every run below was on the cloud sandbox: Linux, 4 cores, Python 3.12, pytest at `-n 2`, one run at a time, Chromium 1243 linked under the revision Playwright asks for (1248).

Merge: none. The brief's note says this fix takes no merge, and main was neither fetched nor merged.

### L1 (minor): fixed

`with_state=1` answered `missing` when a live folder couldn't be read (`Found.unknown`).

What changed (packages/sessions/src/moxi_sessions/pagehandlers.py):
- `_SessionMissing` carries `unknown`: None when every folder answered, else sessions' reason for each folder that couldn't be read. `_source` sets it from the `Found` (`_unknown`): for each probe whose outcome is `unreadable: <why>`, `<root> couldn't be read, so Moxi couldn't look there: <why>.`
- `window_route` answers a `_SessionMissing` with `unknown` set as `unreadable` with that line. `missing` is left for a lookup in which every folder answered.
- The archived path still catches `_SessionMissing` and goes on to the archives. A session an archive holds opens from there, as before. An archive that isn't answering is still `offline`. When no archive holds the session, or no archive is configured, it raises `_SessionMissing` again with the live lookup's `unknown`. Before, it raised a plain `_Missing`.
- Without `with_state`, every answer keeps its 422 and its text, letter for letter. The refusal's text is the live lookup's text, as before, and `unknown` is not part of it. The new tests check this.
- README (the block's states): `missing` is now said to mean every folder asked answered and none has the session, and `unreadable` is said to include a live folder that couldn't be read. No web file changed; the fix doesn't need one.

Tests (packages/sessions/tests/test_page.py):
- New:
  - `test_with_state_a_live_root_that_cant_be_read_is_unreadable_with_why`
  - `test_with_state_an_unreadable_live_root_and_no_archive_holding_it_is_unreadable`: `archived=1`, an answering archive without the session, then the same with an archive that isn't answering, which stays `offline`.
  - `test_with_state_an_unreadable_live_root_opens_what_an_archive_holds`
- The live root is made unreadable by `_unlistable`, which puts a file where the harness's folder goes. That holds on Windows and macOS and for root, as the package's other absent-root tests do. It doesn't use file modes.
- Changed: `test_with_state_an_archived_session_is_shown_and_one_nowhere_is_missing` now makes the live Claude root. Before, that root was absent, which `find` probes as `unreadable`, so with the fix the test would have answered `unreadable`. With every root readable it stays `missing`, which is the case the brief asks to keep. `test_with_state_a_session_nowhere_sessions_reads_is_missing` (live only, root present) is unchanged and still `missing`.
- Without the fix (the base's pagehandlers.py with these tests): two tests are red, the live one and the `archived=1` one. The archive-holds test passes either way: it guards that the fix keeps opening from the archive.

Runs (cloud sandbox):
- test_page.py: 135 passed.
- sessions whole, no browser (`uv run --locked python -m pytest packages/sessions -n 2`): 3385 passed, 13 skipped (81 s). That is the builder's 3382 plus the three new tests, test_contract.py included.
- sessions browser suite, Chromium, `-m browser -n 2`, in three parts by file:
  - 274 passed, 2 skipped (560 s)
  - 124 passed (302 s)
  - 103 passed, 22 skipped (268 s)
  - In all: 501 passed, 24 skipped, the same count as the builder's.
- `moxi-dev check --only` names, refs, pronouns, machine and times on packages/sessions: clean. The first try at names flagged the three new test names for "folder" (MX3), so they say "root" now. ruff on both touched files: clean.
- `moxi-dev check --only lint packages/sessions`: sync pass, lint pass, exit 0.
- `moxi-dev check --static` at 0e40d91e3: every step passes except `machine`. Its only hits were lines 97 and 98 of the first builder's CLOUD-REPORT.md, which named this sandbox's test user's home folder. That file is replaced by this report, which names no home folder. It is not code of the fix.
- No test added or changed waits on time, a process or a socket, so there were no five repeats.

Citations moved: none.

New tip: 0e40d91e3 (the fix). This report follows it as its own commit.

Decisions: none new. M1 to M9 stay as built. The line's wording (`<root> couldn't be read, so Moxi couldn't look there: <why>.`) follows the archive side's `<root> isn't answering, so Moxi couldn't look there.`. `<why>` is the probe's own reason, with its `unreadable: ` prefix dropped.

## The cloud session

- The notes copy:
  - It was at `/home/user/moxi-notes`, beside the checkout: 836 MB (`du -sh`) and 39,780 files (`find -type f`). It was cloned before this session's first command, so how long the clone took can't be told.
  - Read: `notes/designs/memory-page/cloud-prompt-mpg-b2-f1-fix.md`, `cloud-brief-mpg-b2-f1-fix.md`, `verify-b2-mpg-b2-vb1.md` and `b2-build.md`.
  - Named but not in the copy: the helper scripts `vm-suite.sh`, `vm-static.sh` and `mini2-turn.sh` (the prompt says they don't exist here; I ran their runs directly), the commit and module-shaping skills, and the comms messages the brief cites. I went on without each.
- Not done here that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): none run. No switch was needed: no setting was added and there is no deploy step.
  - the test machines: no mini-2, mac-1, mini-1 or mac1-vm, and no moxi remote run. They are owed below.
  - the commit step: there is no `moxi repo rules`, so there is no Commit-Check trailer. The commit has the repo's subject and body and ends in `[skip ci]`, under this place's own identity.
  - skills: there was no commit skill (the step above) and no module-shaping skill. I read CONTRIBUTING.md's naming rules and added no public name: `_unknown` and `_SessionMissing.unknown` are private to pagehandlers.
- Installed or worked around, and the time each took:
  - `native-tls = true` in `/etc/uv/uv.toml`, the `checker` user, uv and the CA bundle copied, safe.directory, and tini from apt, all in the background while I read: about 1 minute.
  - The Playwright 1248 links to the preinstalled Chromium 1243 under the checker user's `~/.cache/ms-playwright`: under 1 minute.
  - Runs longer than the tool's foreground bound went to detached runs with logs, which I waited on to their end. Nothing of mine still runs.
- Times (UTC, 2026-12-31): first command 15:20:34. The fix was pushed at 15:28:20, and the last push is this report's commit, just after 15:59. Of the about 40 minutes, about 32 were test and check runs: about 19 of browser suite, 4 of static check and lint, 5 of name checks with uv rebuilds, and the rest pytest.
- Token count, taken at 15:58:20 UTC from this session's transcript (`/root/.claude/projects/-home-user/<session>.jsonl`, the newest), every assistant record summed once per message id:
  - input_tokens: 96
  - cache_read_input_tokens: 4,743,021
  - cache_creation_input_tokens: 92,039
  - output_tokens: 17,335
  - requests: 50

## Hand-in

state: done
left: none
owed:
- Windows (mini-2), from the repository's root: `uv run --locked python -m pytest packages/sessions/tests/test_page.py -n 2`, then `uv run --locked python -m pytest packages/sessions -n 2`
- macOS (mac-1), from the repository's root: `uv run --locked python -m pytest packages/sessions/tests/test_page.py -n 2`, then `uv run --locked python -m pytest packages/sessions -n 2`
- Firefox: `uv run --locked python -m pytest packages/sessions -m browser --ui-browser firefox -n 2`, by file in parts
- WebKit: `uv run --locked python -m pytest packages/sessions -m browser --ui-browser webkit -n 2`, by file in parts
- the picture set at the tip: `moxi rounds render moxi/memory-page B2`
- the round's check at the tip: `moxi rounds check moxi/memory-page B2 --wait`, from the lead or the queue

L1 is fixed in 0e40d91e3 with three new tests and one changed test, all in test_page.py. Every run here is green. Nothing is left uncommitted in the tree. The brief's block says the builder finishes. Per the repo's lines, this pass is handed in instead, and the lead queues the finish after the check.

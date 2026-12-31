## Fix pass (rcl-b1-f1)

Fixer: a cloud session on branch `claude/cloud-build-rcl-b1-f1`, from
f4e68aa33b262d4399ef9d47bacd91c47d7917d4 (the first builder's tip, the same files as
39aeca6af7). One finding, L1 of verify-b1-rcl-b1-vb1.md.

Merge: none. The brief says no merge of main, and none was made.

### L1 (major): fixed

Commit 218f8fce0 `turns: Pi tells the run limit of its removal stand-in's refusals`.

- `packages/turns/src/moxi_turns/pi-extension/moxi-turns.ts`, `guardCall`: when the
  removal stand-in refuses a call while a good table's line names `removal`
  (`S.standInRemoval`), the call now goes through `refusedHere` with the stand-in's reason
  (`REMOVAL_DENY`), the way the extension's other refusals do. When a `turns.run-limit`
  judge entry covers the call, that is one `/ask/guard` trip naming that entry alone, with
  `refused`. Under the bound the removal reason stays word for word. At the bound the
  endpoint's `deny`, the words to finish, replaces it. With no run-limit entry,
  `refusedHere` returns the reason and makes no trip.
- The table's `decide` is run inside a try. If it throws, the call stays refused with the
  removal reason, is not counted, and the problem is logged. Without that guard, an error
  there would fall to the catch path, which can let the call through when no entry has
  `on_error` deny.
- The comment block on the guards says the stand-in is now told as well.
- The extension gets no second road, no new field and no new setting.

Tests (`packages/turns/tests/test_pi_extension.py`):

- `test_a_call_the_removal_stand_in_refuses_is_told_to_the_run_limit`: two removal calls
  in a session whose table holds `turns.run-limit` and whose hello names
  `stand_in: ["removal"]`. Each is told once (one `/ask/guard` per call id, naming
  `turns.run-limit` alone, `refused` = the removal reason). Under the bound the result
  is the stand-in's own reason; at the bound it is the endpoint's words to finish. **Red
  without the change**: run against the base extension, the second call reads the
  removal reason instead of the words to finish.
- `test_without_a_run_limit_the_removal_stand_in_makes_no_trip`: the same stand-in with
  a covering judge entry that is not the run limit. The call is refused with the removal
  reason and no `/ask/guard` trip is made. This pins behaviour that hasn't changed, so it
  passes at the base as well.

### Every place Pi's extension ends a call refused

| Where | Told to the run limit? |
|---|---|
| `guardCall`, `!S.tableSeen \|\| !S.guardsOk`: removal by the record | No: the table isn't good, so a run limit can't be judged there (the same as Claude's `tableGood()` false) |
| `guardCall`, `S.standInRemoval` with a good table: removal stand-in | **Told** (this fix) |
| `judge`, a covering data-only entry (`d.deny`) | Told (already, `refusedHere`) |
| `judge`, an entry broken with `on_error` deny | Told (already, `refusedHere`) |
| `judge`, the trip failed or timed out: removal by the record, or `breakDeny` of an `on_error` deny entry | No: the trip to the endpoint failed, so the endpoint can't be told |
| `judge`, the endpoint's `deny` answer | Counted by the endpoint itself (`GuardRunner._answer`); a second tell would count it twice |
| `guardCall` catch: `CANNOT_CHECK` | No: an error path with no table decision to trust, the same as Claude's catch path, which makes no trip |

### Claude's runner, looked at once

From the list in the check's section "Ways a call ends refused": `earlyDenyNow` (the
tool-list stand-in, the cover stand-ins by `coverDeny`, and `noTableDeny` without a good
table, where `refusedHere` sends nothing) and `judge`'s `here` refusals all go through
`refusedHere`. `NO_RUN_LIMIT_DENY` sends nothing, by design. The catch path, a failed
main trip and the ask step make no trip. I found no stand-in that isn't told, the same
as the check.

### What stays as built

The decisions M1 to M5 and the two questions (lead-notes.md #b1-questions) stay as
built. The changelog's and README's sentences are still true, since they name no
exception for Pi's stand-in, so I left them as they are. No Citations rows moved. No
switch, no deploy step.

### Runs (Linux cloud sandbox, 4 cores, as an unprivileged user, Chromium)

- `test_pi_extension.py`, `-n 2`: 58 passed. The two new tests against the base
  extension: 1 failed (the told test), 1 passed (the no-trip test), as described above;
- turns' whole plain suite, `-n 2`: 8272 passed, 45 skipped, 722 s;
- turns' browser tests, `-m browser`, Chromium, `-n 2`: 86 passed, 151 s;
- `packages/turns/tests/test_contract.py`: 123 passed;
- `ruff check` on the touched test file: pass. `ruff format --check` would reformat that
  file at the base as well, since the repo doesn't use ruff's formatter, so I left it;
- `moxi-dev check --only names packages/turns`: exit 0;
- `moxi-dev check --only lint packages/turns`: sync pass, lint pass, exit 0;
- `moxi-dev check --static` (local `main` pointed at 37e9325 for the run, then put
  back; never pushed): exit 1. Every step passes except `machine`, which flags a home
  path in the first builder's CLOUD-REPORT.md at that tip (line 217). This report
  replaces that file and names no home path. The code commit passes every step.

New tip: 218f8fce0 (the code), then this report's commit.

The code commit's message lacks a blank line between its subject and body, so git reads
the whole first paragraph as the subject. It was pushed before I saw it, and pushed
commits are not amended. The lead may reword it when the branch is remade.

## The cloud session

- The notes copy: `moxi-notes`, beside the moxi checkout. 810M, 38,741 files. Its clone
  time can't be told from here, since it was already there at my first command. Read:
  `notes/designs/refused-calls-limit/cloud-prompt-rcl-b1-f1-fix.md`,
  `cloud-brief-rcl-b1-f1-fix.md`, `verify-b1-rcl-b1-vb1.md`, `design.md`,
  `lead-notes.md`, `b1-build.md`. Sent to and not there: the queue-keeper's question
  notes (`~/tmp/queue-keeper/notes/rcl-b1-report.md`, named in lead-notes.md; not
  needed, since the questions stay as built) and the comms messages the brief cites, which
  are not files. I went on without both.
- Not done here that a builder on the lead's computer does:
  - the rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`):
    there is no round store here. No switch was needed, and no merge was made;
  - the test machines: no mini-2, mac-1, mini-1 or mac1-vm runs, and no `moxi remote run`;
    `vm-suite.sh` and `vm-static.sh` aren't here either, so the suite and the static check
    ran in this sandbox;
  - the commit step: there is no `moxi repo rules`, so there is no Commit-Check trailer;
    commits end with `[skip ci]`;
  - skills: there is no commit or module-shaping skill. The fix adds no public name and no
    helper; it reuses `refusedHere` and `decide` in the same file, so module shaping
    decided nothing here;
  - Claude Code's plugin tests, Firefox and WebKit runs, a render set.
- Installed or worked around:
  - `native-tls = true` in `/etc/uv/uv.toml`; the `checker` user; `uv` and the CA bundle
    copied for it; ownership of the checkout given back before each run: about 1 min;
  - `tini` from apt, in the background while I read: no wait;
  - Playwright wants Chromium revision 1248 and 1243 is installed, so I symlinked it under
    that user's Playwright cache as `-1248`: under 1 min;
  - `moxi-dev check --static` reads the diff from local `main`, which is far from the base:
    I pointed it at the base for the run and put it back: no extra cost.
- Times (UTC, 2026-12-31): first command 04:51:52; code pushed 04:59; last push: this
  report's, at about 05:20. Test and check runs took about 22 min of the about 28 min of
  wall time (turns whole 12 min, browser 2.5 min, static 3 min, the rest under 3 min).
- Tokens, taken at 05:17 UTC from this session's transcript, once per message id:
  input 66, cache read 2,821,895, cache creation 73,235, output 12,512; 35 requests.

## Hand-in

state: done
left: none
owed: Windows run (mini-2) of the changed test file: `uv run --locked python -m pytest -n 2 packages/turns/tests/test_pi_extension.py` (most of it skips on Windows, since Node can't open the leg's Unix socket there)
owed: macOS run (mac-1) of the same: `uv run --locked python -m pytest -n 2 packages/turns/tests/test_pi_extension.py`
owed: turns' browser tests in Firefox: `uv run --locked python -m pytest -n 2 -m browser --ui-browser firefox packages/turns/tests`
owed: WebKit runs where CI has them; no page changed, so the render set has nothing new
owed: the static check at the tip on the lead's machine (`vm-static.sh`), which here failed only on the first builder's report text that this report replaces

L1 is fixed in 218f8fce0 on `claude/cloud-build-rcl-b1-f1`. Turns' whole suite, its
Chromium browser tests, test_contract, names and lint pass here. The lead queues the
re-check and the finish.

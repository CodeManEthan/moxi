## Fix pass (trk-b4-f1)

Base: 922441014b (the first builder's tip; the same files as 0a30b962b6). No merge of main, as the lead's note says. Fix commit: `1719992e1`.

- **L50 (fixed).** `Door.take_in` no longer runs the pass itself: when it stored something it calls `Door.want_pass()`, which marks a pass wanted and starts one thread of the door's own if none runs. The thread runs `notify.after_report` until no pass is wanted, so reports that come while a pass waits on comms are stored and answered at once, and one more pass after it checks them (passes coalesce; there is never more than one pass thread per door). No new process and no new setting. `server_close` waits up to `PASS_WAIT_S` (10 s) for a pass still running; the timer covers one cut off there. A report stays stored first and still leads to a pass; a pass that fails prints its one line as before.
  - Test: `test_the_door_answers_the_phone_at_once_while_a_telling_waits` (test_notify_pass.py). Two asks; the teller blocks; a first report over HTTP gets 200 at once, the teller is held, a second report gets 200 at once and both are stored, nothing is told yet; on release both asks are told, in order. Red at the base (the first call times out on its 5 s HTTP timeout).
- **L51 (fixed).** `uv.lock` line 2 is `revision = 5` again; the rest of the lock's change (the `comms` extra) stays. `uv lock --check`: "Resolved 100 packages", clean; `uv run --locked` runs. No test (lock only).
- **M1 (built, per lead-notes #b4-m1).**
  - `run_pass`: the read of untold ended asks adds `AND until >= now - TELL_BOUND_S`. No new column, no store step; `told` stays NULL. `retry_told` is unchanged.
  - `telling(teller, ask, *, now)`: `told` NULL and `now > until + TELL_BOUND_S` gives state `too-old`, words "not told: it ran out more than 24 hours before it could be told"; before that, "not told yet" as before. `cli._notify` passes its `now`; the text line (`views.ask_line`) and the `--json` view both carry these words through the `told` dict.
  - Module docstring and README's notify part say it in one sentence each. The CHANGELOG entry doesn't describe the telling rule, so it is unchanged.
  - Tests, red at the base: `test_an_ask_more_than_a_day_past_its_hours_is_ended_and_not_told` (switch off, on again 25 h after the last hour; ended by hours, nothing sent, `--ended` text and JSON say too-old, a second pass sends nothing), `test_a_change_more_than_a_day_past_the_hours_is_ended_and_not_told` (a change inside the hours while off; ended by the change, nothing sent). Green before and after: `test_an_ask_less_than_a_day_past_its_hours_is_told_once` (23 h, told once), `test_a_change_while_off_is_told_when_the_switch_comes_on_in_the_hours`.
- Red without the fix: with the three source files put back to the base and the new tests kept, test_notify_pass.py gave 3 failed, 21 passed (the door test and the two M1 tests above).
- Decision (minor): an `UnfencedTest` from the pass is now raised on the door's pass thread, not through `take_in`; under the test fence it shows as a thread exception rather than in the test's own frame. Reports and the CLI's `add` path are unchanged.
- Citations moved: none.

Runs, all on this cloud sandbox (Linux, 4 cores), as a non-root user, fenced homes, a fresh mktemp temp root each:
- tracker whole suite, -n 2: 236 passed (18.4 s).
- tracker `-m "browser or slow or build or live"`: no tests ran (the package has none).
- tracker tests/test_contract.py: 3 passed.
- test_notify_pass.py + test_door.py, 5 repeats at -n 2 (the new door test waits on threads and a socket): 41 passed each time.
- `moxi-dev check --only names packages/tracker`: pass. `ruff check packages/tracker`: all checks passed.
- `moxi-dev check --static` (on the fix's files, before the commit): exit 0, total 188 s; tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass.
- `moxi-dev check --only lint`: exit 1, but tracker's import contracts and deptry pass; the one failure is moxi-dev's own `tests/test_kit.py:960: DEP001 '_wmi'`, a file this branch doesn't touch. I did not run it at the base, so "red at the base" is inferred from the diff, not seen.

## The cloud session

- Notes copy: /home/user/moxi-notes, 752M, 36230 files (git ls-files and find agree). Clone time not known (cloned before my first command).
- Read from it: notes/designs/tracker/cloud-prompt-trk-b4-f1-fix.md, cloud-brief-trk-b4-f1-fix.md, verify-b4-trk-b4-vb1.md (whole), lead-notes.md (the #b4-m1 part whole, with the log lines round it), b4-build.md (its headings and S2). Files sent to that were not there: none. Not read: the design itself (the brief named none to read beyond these; the fix is bounded by the findings and #b4-m1).
- Not done here, that the lead's computer does: the rounds commands (claim, next, check, merge-target, finish, switch; no switch added in this pass); vm-suite.sh / vm-static.sh on mac1-vm, mini-1, mini-2, mac-1; the commit skill's `moxi repo rules` and its Commit-Check trailer (committed with a plain message ending in [skip ci], per the cloud prompt); skills (none here; CONTRIBUTING.md read for naming and shared-list rules).
- Installed or worked around: /etc/uv/uv.toml native-tls, a `checker` user, uv and the CA bundle copied (about 1 min); tini from apt in the background (about 1 min); no Playwright link needed (tracker has no browser tests). The static check passed the 2-minute foreground limit of this harness and was moved to the background by it; I waited for it.
- Times (UTC, 2026-12-30): first command 04:53:13; fix pushed 05:02; report pushed after 05:04. Test and check runs: about 5 minutes of the wall time, most of it the static check (188 s).
- Tokens, taken at 05:04:14 UTC from /root/.claude/projects/-home-user/<session>.jsonl, once per message id: input 70, cache read 3,042,458, cache creation 78,095, output 15,461, requests 37.

## Hand-in

state: done
left: none
owed: Windows suite: moxi remote run mini-2 with `uv run --locked python -m pytest packages/tracker -n 2` (above all tests/test_notify_pass.py::test_the_door_answers_the_phone_at_once_while_a_telling_waits, which uses a socket and threads)
owed: macOS suite: moxi remote run mac-1 with `uv run --locked python -m pytest packages/tracker -n 2`
owed: the plain suite and static check on mac1-vm: `/home/jpluto/tmp/rl-checks/vm-suite.sh tracker` and `/home/jpluto/tmp/rl-checks/vm-static.sh`
owed: `moxi repo rules` and the Commit-Check trailer the commit skill adds; the moxi-dev `_wmi` lint red seen on Linux, to be confirmed at the base

L50, L51 and M1 are fixed in one commit, `1719992e1`, with tests that are red at the base. The re-check reads `git diff 922441014b 1719992e1` (the same as against 0a30b962b6 on the lead's computer).

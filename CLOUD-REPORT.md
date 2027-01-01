# Fix pass (wje-b1-f1)

## Entry 3 first: the host is at fault, so nothing is built for it

**Question:** once a delete that kept failing can succeed again, may the host behave as it did
here? **No.** The guess was that a retried delete succeeds and the mail is posted again.
That guess is wrong. The red comes with the delete **still broken**. The cause is a race in
the host between its reconcile thread and its event stream. The reconcile ties the mail to
the person's open turn, even though a step of that turn has already run.

What the host promises (packages/turns/src/moxi_turns/opencode.py, `_delivered_locked`,
lines 2131-2162, docstring at 2132-2137): "the host's post is tied to a turn when its own id
is delivered, and when that comes after a step ran in the open turn, the open turn ends as
one nobody posted and the post's own turn opens at once". The wire posts mail as `queue`
(opencode_wire.py 408-411) so that "a prompt the person typed in the same instant finishes
first and gets its own answer".

The order of events (seen here, forced):

1. The mail waits in the inbox after the interrupt. Its delete fails (500), so the post is
   `uncertain` and a reconcile is wanted (`_settle_waiting`, 2321-2336). The reconcile then
   raises "an item of the host's is not settled yet" (2721) and runs again and again. This is
   the log line the entry quotes.
2. The person types "next" (`steer`). OpenCode runs one execution for it. First it delivers
   "next", and the host opens a turn under next's id, held because the mail is out
   (`_open_turn_2_locked`, 2177-2179). Then a step runs and `session.step.ended` goes out.
   Then it delivers the mail.
3. The reconcile reads the messages after the mail went in, but before the stream thread
   has handled `session.step.ended`. So `_stepped` is still False, since only the stream
   sets it (line 2059).
4. The reconcile sees the mail's id among the messages and calls `_delivered_locked(post.mid)`
   (lines 2644-2651). It does this whether or not its reading is `fresh`. It does not look at
   the reading's own assistant message before the mail. The check at 2152
   (`self._turn_id is not None and self._held and not self._stepped`) passes, and
   `_tie_locked` (1961-1964) ties the mail's delivery to next's turn.
5. When the stream later handles the step and the mail's `delivered`, `self._post` is
   already None, and nothing puts it right.

What a person sees: the mail is neither lost nor run twice. It runs once, inside the
execution the person's prompt started. But its delivery is **tied to the wrong turn**: its
`Started` names the person's typed prompt's turn, and the reply to the mail is counted in
that same turn. The person's prompt does not get "its own answer" as the wire's comment
promises.

Proof (a probe test, not committed). The setup is the test's own: `mail_in_turn`, DELETE
broken, interrupt, at least two deletes seen. The probe then holds the host's handling of
`session.step.ended`, sets `auto`, types "next", waits until the mail is in the messages,
calls `h._reconcile_2()`, and lets the stream go. It was red in **3 of 3** runs, with the
CI error. `started.turn_id` was the typed prompt's id (checked `== type_prompt(...)`'s
return; no `moxiturns` mark). The delivery ended `answer`, and `ran(mail) == 1`. The DELETE
route was still broken throughout.

Build: nothing, as the brief says. This entry's state is blocked (see Hand-in). A fix in the
host would go at lines 2644-2651: the reconcile should tie a post only from a fresh reading,
or should judge "a step ran in the open turn" from the reading itself, for example with an
assistant message between the open turn's item and the post. That is for the lead to
commission. I built none of it.

## Entry 1: invocations-life-test-sleeps-inside-a-fifth-of-a-second

- Was it already on the branch? No. `git log 601cb5061f..HEAD` of test_invocations.py is
  empty (the earlier commit 2af732e84 changed only test_opencode_host.py).
- Cause (by reading, as the entry says): real sleeps of 0.15 s and 0.1 s against bounds of
  0.2 s and 0.1 s.
- Repair, commit 0efe70cf3: the test sets its own clock (`made(clock=...)`) and wakes the
  timer through `invs._cond`, as the next test does.
  - It asserts `life_by == 100.35`, so the life bound counts from `launched`.
  - A marker invocation `m1` has a launch bound that ends in the same timer pass in which
    the time since register (but not since launch) has passed 0.2 s. Once `m1` is told,
    `i1` is checked still open and not told. Then the clock passes launch + 0.2 s and `i1`
    ends `capped ... from launch`.
  - The accepted half works the same way, with a marker `m2`: once `m2` is told, `i2` is
    still `in-flight`.
  - No sleep decides. The cap moment is 100.4, not 100.35, because 100.15 + 0.2 is a hair
    over 100.35 in floating point.
- Red: not reproduced. The brief asks for no red for this entry, and the old test's red
  needs a slow runner.
- Green: the test 20 of 20 in a row. The whole file 3 of 3 at -n 2 (42 passed each).

## Entry 2: opencode-reconcile-test-lifts-its-stall-before-the-post-is-over

- Cause: as the entry proved. The stall is lifted as soon as the post is recorded. The
  stand-in's busy can then go out on the old stream before `close_streams`.
- Repair, commit b32adfd64: before the stall is lifted,
  `assert until(lambda: world.fake.sessions[h.session_id]["running"] is not None)`.
- Forced order: a copy of the test, not committed, in which the stand-in's `set_status(...,
  "busy")` waits 0.2 s and the test waits 0.23 s between lifting the stall and
  `close_streams`, so busy goes out on the old stream 0.03 s before it. Without the line it
  was red **10 of 10**, with the CI error (`started.turn_id == mid` at the last assert).
  With the line, in the same forced order, it was green **10 of 10**. The forced copy is
  removed; the committed diff is the one line and its comment.
- Green: the test 20 of 20 in a row. The whole file 3 of 3 at -n 2 (139 passed each).

## Runs at the tip (b32adfd64), Linux cloud sandbox

- turns' whole suite once, -n 2: 8262 passed, 46 skipped, 0 failed, in 822 s.
- turns' browser tests (`-m browser`), Chromium: 86 passed, in 340 s.
- `moxi-dev check --static`: exit 0 (names, ruff, refs, tags, pronouns, machine, times,
  reads, starts pass).
- `moxi-dev check --only lint packages/turns`: exit 0 (sync, lint, deptry).
- `moxi-dev check --only names packages/turns` and ruff on each touched file before each
  commit: pass.
- No file under src changed, and no changelog line.

## The cloud session

- The notes copy was at /home/user/moxi-notes: 842M, 40051 files. I could not tell how long
  its clone took (it was there before my first command).
  - Read: notes/designs/windows-job-end-waits/cloud-prompt-wje-b1-f1-fix.md,
    cloud-brief-wje-b1-f1-fix.md, small-fixes-2.md and lead-notes.md.
  - b1-build.md was not read through: this pass's scope is the three entries, and its
    runs section is in the first builder's report.
  - Not there, and not needed: the helper scripts under /home/jpluto/tmp, the CI logs on
    GitHub, and the module-shaping and commit skills. This pass adds no public surface.
    Commits follow git log's style, with [skip ci] as the last line.
- What this session could not do:
  - The moxi rounds commands (claim, next, check, merge-target, finish, switch).
  - `moxi repo rules` and its Commit-Check trailer.
  - Runs on mini-2 (Windows) and mac-1 (macOS), and Firefox and WebKit runs.
  - Skills.
- What I installed or worked around:
  - uv native-tls, the checker user, uv and the CA bundle copied: about 1 min.
  - tini from apt: under 1 min.
  - The Playwright Chromium revision 1248, symlinked to the preinstalled 1243: about 1 min.
  - Long runs went to the background through setsid, or through the harness, with their
    logs under /home/checker.
- Times (UTC): first command 2027-01-01 00:19:37, last push after 00:54 (the report
  commit). About 35 min of the wall time was test and check runs. The suite, the browser
  run and the static check took 13.7 + 5.7 + 3.8 min by their own timers; this sandbox's
  `date` seemed to run behind those timers.
- Token count, taken at 00:54:06 from
  /root/.claude/projects/-home-user/cefd27e2-7b4c-5bf6-a961-cedc6092f1c5.jsonl, once per
  message id:
  - input_tokens 121
  - cache_read_input_tokens 5385493
  - cache_creation_input_tokens 84737
  - output_tokens 22679
  - requests 64

## Hand-in

state: blocked: entry 3 is the host's fault. The reconcile ties a mail to the person's
open turn after a step ran in it (opencode.py 2644-2651 with 2152); entries 1 and 2 are
handed in.
left: entry 3's fix in the host (opencode.py `_reconcile_2` / `_delivered_locked`), for
the lead to commission.
owed:
owed: Windows (mini-2): `uv run --locked python -m pytest packages/turns/tests/test_invocations.py packages/turns/tests/test_opencode_host.py -n 2`
owed: macOS (mac-1): `uv run --locked python -m pytest packages/turns/tests/test_invocations.py packages/turns/tests/test_opencode_host.py -n 2`
owed: Firefox: `uv run --locked python -m pytest packages/turns -m browser --ui-browser firefox`
owed: WebKit: `uv run --locked python -m pytest packages/turns -m browser --ui-browser webkit`

Commits: 0efe70cf3 (entry 1) and b32adfd64 (entry 2), tests alone. Nothing was recorded
as a switch, and there is no deploy step.

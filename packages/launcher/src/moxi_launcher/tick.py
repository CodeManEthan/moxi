"""The run queue's tick: one pass that settles ended runs, sends what they owe, and
launches the next queued jobs whose rotation entry has a place and room.

The launcher's timer `queue` runs `moxi-launcher-queue` every minute behind the switch
`queue.enabled`; `moxi launcher queue tick` runs one by hand. A tick, in order:

1. takes the queue's lock (`queue.lock` beside the launch log) without waiting; a tick
   that finds it held does nothing. A tick that took it writes `queue-tick.json` beside
   the launch log when its locked pass ends, before sending notices
   (`{"at", "outcome", "enabled", "failed_passes"}`, and
   for a failed pass `step`, `words`, `launched`, `launched_in_row` and `since`,
   atomically; `write_stamp`), which
   the launcher's watch reads to tell a tick that runs but never takes the lock, or
   whose passes fail. It says
   which entries in rotation have a preset run limit at or over their own `wall_clock_s`
   (`wall-clock-under-run-limit`), a warning, since a job's own side can make a pair
   that holds;
2. reaps: first every Moxi scope whose waiter is gone (`moxi.proc.reap`, the switch on
   or off), so a job scope whose binder died with its waiter outlives it by at most a
   tick; then a `launching` job whose launch row is missing launches again with the same
   request id (the launcher starts nothing twice for one id), once the switch is on (a
   base job only after the displacement pass in step 5, unless that pass ended it, and
   only once presets.toml reads; one whose entry is gone ends `no-entry-accepts`); a
   run that has ended and was not settled by its waiter is settled here (`settle`);
   then reads, for each job of a stage's build, verification or check step that ended
   `done` (by its waiter or here), and for each early job or check job the tick queued
   that ended at all, whether the stage's check follows it, and queues the early job or
   the check job if so, at most one check job per tip; a reading that failed to read is
   read again a minute later, up to ten tries (`moxi_launcher.queued_check`); then
   reads, in one call to rounds, whether the runs of the agent jobs not ended have their
   claimed step's result recorded, and ends each running one that has through
   `queue.end_launch` (its tree a tick later, if its harness still lives) and each
   continuing, waiting or held one `done` at once, so it is never launched again
   (`moxi_launcher.step_result`);
3. sweeps ended jobs older than `queue.keep_days` and their hand-off folders;
   then pulls round work (`moxi_launcher.round_pull`): with rounds there, a job for each
   step it gives to the queue and not yet queued, each unlaunched one whose step left
   that list removed, and a refused pull written once per step and code;
4. skips picking through wrap-up while the switch is off;
5. picks. First the displacement pass: each job below, walked as if no base job held a
   lane or a place, that would take an entry a launching or running base job fills, or
   a place it holds, ends that base (`forkbase`): its build `displaced`, its job
   `removed` (`displaced`) at once, so it no longer counts, its run ended, and its base
   asked for again; the job is told. Then the continuing and waiting jobs together, by
   the urgency level of the build each is tied to (`moxi_launcher.levels_read`, read
   once per round for the pass): the level's order, its rank, continuing before
   waiting, the job's own urgent mark, `queue first`'s order, added order. A job whose
   build's level runs `never` is passed over, keeping its state, its stale wait words
   dropped; one whose level can't be read is passed over and keeps its place, each cause
   written and told once (`levels-unread`).
   That order is merged project by project, so each lane's places are shared between
   projects (`moxi_launcher.share`, `queue_store.shared_order`): the jobs at a level that
   runs `alone` first, then, by turns, the next job of the project with the fewest jobs
   running. A job that would take an entry or the command lane passes it over
   (`share <entry>`, `share commands`) while another project with fewer jobs running
   there has a job waiting that it can take; after the walk, the jobs passed over only
   for that are walked again, without the jobs that were walked and could not start, until
   a pass changes nothing more.
   Those places are the positions `queue list` prints. A command job needs no rotation
   entry and runs on its own lane, up to `queue.commands_max`; past it, or while a job
   out of the count wants in, the job waits `commands-full` (`counting`). A watcher
   (`queue add --watcher`) started while `queue.watchers_max` is above 0 counts against
   that cap instead and waits `watchers-full` at it; one with no `--one-per` holds no
   folder place. An agent job follows the rotation walk. Every job is held, before the
   walk, by `after <id>`, `after-failed <id>` (never for the check job the tick queued,
   which lets the jobs after it go on whatever its end), `after-unknown <id>`,
   `folder-busy <id>`, `harness-not-in-rotation <h>...` (only when no
   harness of its list has an entry in rotation) and `no-entry-accepts <work>`. Otherwise
   the walk: a list's harnesses in its order, each harness's entries in rotation order
   (every entry, for `any`); a harness with no entry is skipped with its
   `harness-not-in-rotation <h>`; an entry out of rotation, refused by its checks, or not
   accepting the job's work is not walked; one whose harness can't carry a row the job
   sets, or whose wall-clock bound would cut the job's run limit short (each side the
   job's own, else the entry's), is passed over (`row-refused <entry>: <row>`), as is
   one whose harness a round step's tier names no model for (`no-tier-model <entry>`);
   then `full <entry>` or `no-room <entry>: <why>`. The job goes to the first entry with a
   place and room. A round step's tier is read from rounds only at an entry with a place
   that has room, or that the tier kept on the job keeps it from; when it changed it is
   kept on the job and the walk starts again. rounds reads a round's builds in git to give
   it, and for a job no lane can take it decides nothing. Where that entry has a fork-base table for the job's work and model
   (`forkbase.Bases.decide`; the pick first reads the builds whose base jobs ended), the
   job forks an eligible base (the one its `--base` file names, else the table's own) or
   starts fresh naming why on its run (`fresh_because`); no
   job waits for a base. Base jobs are not walked there: after every other job, the
   base-only pass ends each waiting base that the read shows no entry accepts or whose
   entry's wall-clock bound passes it over (`row-refused <entry>: run_limit_s`), makes the
   base jobs asked for where no base counts for the entry and it has a free lane, and
   walks the waiting ones, each only on its own entry (`_base_pass`). A tick that can't
   read presets.toml, or finds it missing, ends, counts and builds no base and reads no
   ended build;
6. asks the memory gate (`moxi.memgate.admit`) before each launch, a launch made again
   with its request id included, without waiting for its lock: a held launch waits
   `memory-gate <reason>: <words>` and is tried again at the next tick (`jobcap.need_mib`
   says what each launch needs; with `memory_gate.reserve_mib` 0, as shipped, the gate
   admits every launch). The gate is told the job scopes of the short moxi commands
   running then, each with its verb (`jobcap.command_scope`), and is handed the pass's
   one reader of the running checks' expected peaks (`jobcap.CheckPeaks`), which loads
   rounds only when the gate first calls it. A job whose last run was lost waits `scope-lives <unit>` while
   that run's job scope still holds a process once the reaper has run, so it never runs
   twice. While a run lives each tick keeps its job scope's highest use on its row
   (`peak_mib`); a lost run whose scope was bound to its waiter ends with
   `cause = "waiter-gone"`;
7. launches it: on a job's first run its `--pre-merge` refs merged first (a conflict is
   left for the run; another failure, or a merge past `MERGE_WAIT_S`, which is ended and
   aborted, ends the job `failed` `pre-merge-failed`, told); the request id minted and
   stored on the job (`launching`) before the launcher's `launch` is called, the run's
   hand-off file cleared, and a declaration made for the name the chosen lane's launch
   takes. A refusal before the
   launch row, a hand-off folder that can't be made, or a launch row that fails, ends the
   job `failed`, told;
8. tells a job that has waited without an entry past `queue.stall_notice_minutes`, once
   per cause (the set of its reasons' codes and entries, never usage's words), when what
   holds it is room or an entry: the walk's reasons, or a hold no entry can lift
   (`harness-not-in-rotation`). A job held by hand, behind its `after`
   chain or by a busy folder is not told a stall, nor is a base job. A job waiting
   `no-entry-accepts`, whatever else holds it, is told instead once it has waited on it
   `NO_ENTRY_FIRST_MINUTES`, then again every `NO_ENTRY_EVERY_MINUTES` while it still
   waits on it, each kept once by its hour's key; the notice names what holds it and the
   entries out of rotation that would take its work, or that none would;
9. asks each running job except a fork-base build to wrap up, once per run, when its
   entry's rule answers `wrap` (a wrap mark over): one steer through turns
   (`wrapup.ask`), which a run turns can't reach doesn't get. An ask that reads
   `unconfirmed` or `unreachable` writes a notice for the job's notify name once, and
   `listing`'s running row says the run may go on to its wall clock (`wrapup.warning`);
10. reads the allow list's answers, even with the queue off, and keeps their notices
    and reply-mark removals. Counts the locked pass's faults, writes the room file
    if enabled, stamps the pass and releases the lock;
11. sends the allow list's notices, retries the queue's sends held by the teller, then
    tells the queue's untold notices, even with the queue off. Each send uses its kept
    key. A short transaction with the stamp guarded counts faults of the notice act
    if this tick still owns the stamp. Its notices go out after the transaction.
    The entire delivery pass has one `NOTICE_TIMEOUT_S` deadline.

Every read or act on one job goes through one guard (`_Tick._guarded`), and the work on a
job is split into acts (`ACTS`, `_Tick._act`), each a part that can fail for a reason of
its own: `reap`, `settle`, `check`, `holds` with `after`, `scope` and `place` inside it
(the reads only some jobs make there), `room <entry>`, `walk`, `fork base <entry>`,
`start <harness>`, `command`, `base build`, `base entry`, `displace`, `wrap-up`, `notice`,
`stall`, `no-entry` and `reminder`. An error the store can't be used by
(`store_unusable`: `store.Busy`, `store.NoLaunchLog`, the core's `StoreTooNew` and a
plain `StoreError`, sqlite3's `OperationalError` and plain `DatabaseError`) rolls back and
ends the walk; a launch it stops leaves its job `launching`, never `failed`. Every other
`StoreError` refuses one request (`TooLarge`, `SessionTaken`, `SessionLive`,
`DeclarationUsed`, `RunOpen`) and ends or holds that job as the steps above say. Any other
error is kept on the job that was read, under the name of the innermost act it was raised
in: the guard rolls back an open transaction and reads
the job again, a job the store now says launches or runs is counted on its lane and its
place, and the pass goes on with the rest. A job whose `holds`, or an act inside it,
faulted reads as held by `fault` at each of its callers (the walk, the displacement pass,
the share of lanes) for the rest of the pass, and a job that faulted is passed over by
the rest of the pick.
A job goes through an act only where the code says that act is finished
(`_Tick._finished`), never by default: a start or a command only when it launches (a
launching job started again from the reap is guarded as its start, never as `reap`), a
reap once its row and end were read, a settle once it came back, a walk only when it
comes out with an entry, a wrap-up only when it asks, a notice only when it is told, an
`after` only for a job with a binding not yet released, a `scope` only for one whose last
run was lost, a `place` only for one with a place. One that waited, was held, passed
over or refused there goes through nothing, and its `faults` key stays. A fault raised in no act (a wait kept, a failed launch row failed,
a generation latched: parts only some jobs do) is the pass's.
After the locked work or notice delivery (`_Tick._keep_faults`), each fault is counted
on its job's `faults`
settings key (`queue_store.FAULTS`): the act, the passes in a row it faulted there, since
when, the words, and whether another job finished that act in a pass of the streak; a
pass that takes the job through the act removes the key. At the `FAULT_PASSES`th fault in
a row with another job through the act, a waiting or continuing job is put
aside: held as `queue hold` holds it, reason `put aside: <words>`, with one notice that
needs a lead naming `moxi launcher queue release`; a launching, running or ended job keeps
its state and is told once in the streak. With no other job through the act nothing is
held or told, and the pass has failed. A job is put aside or told only as the only job at
its act (by the act's full name): while another job faulted there in this pass, or is
put aside already for a fault there (held, `put aside: `, its key at that act, until
`queue release` or its removal), the fault is the pass's for each job that faulted
there; each keeps its state and goes on counting on its key, and is blamed in the pass
where it is alone there. A job held when it is read again is left as it is, unless no
other job finished its act: then it is the pass's.

Each step that belongs to no job (`PASS_STEPS`: the rotation's read, the scopes' reap, the
marks' sweep, the store's sweep, rounds' pull, results, the allow list's answers, the
room file, and the loops around the jobs' guards) runs through `_Tick._step`: a fault in
one fails the pass and the later steps still run. When the rotation can't be read the
pick runs as with a presets.toml that can't be: command jobs start, and what needs an
entry waits. Each fork-base build the pick reads, and each base asked for, goes through
the guard on its own, so one that breaks holds up no other. A store that can't be used
ends the pass where it is met: every later step, the telling with them, is passed over.
A pass has failed when it met such a fault, a job's fault raised in no act, or one with no
other job through its act in the streak, or with another job at that act; it says
`this tick failed at <step>: <words>` (for a job's fault, the words end with the jobs
whose fault is the pass's at that step: three ids at most, then how many more), its
outcome and stamp read `raised` with that first fault, how many jobs it launched and `failed_passes`, the
passes in a row that failed, and it exits 0 while `watch.queue_stop` is on, since the
watch then tells it, and 1 while it is off. A tick that raises out of its pass stamps
`raised` too, at step `tick`, and ends non-zero.

A queued run's waiter settles its own job when its run ends (`on_run_end`), under the
lock, waiting up to `SETTLE_WAIT_S` for it; it leaves the end to the next tick otherwise.
The waiter sends its job's notices after releasing the lock, with the same deadline.
While the run lives it watches the switch (`wrapup.watch`): at the switch-off it asks the
run to wrap up, or lets it finish, as `queue.on_switch_off` says. A fork-base build is
never asked and finishes its short run. A slot run's waiter exits the session once its
first turn has ended, unless the job set `--keep-open`. A build job's waiter ends its run
once it is past its stop and makes no hand-in progress for `queue.stop_grace_minutes`,
writing the run's hand-off for it when it wrote none, and copies `stop_end` and
`in_hand_in` from the `ended` event to the run as it settles. A build job's run with no
marks records the marks it would have had (`OUTSIDE_MARKS`), for its waiter to read from
outside; while `queue.no_notice_text` is on its first turn is told to keep its hand-off
current (`NO_NOTICE_HANDOFF`).
Each run has its own hand-off file, `queue/<job id>/<run n>.md` beside the launch log,
named on its launch as `handoff_to`. A run reads only a hand-off written by that run: the
tick removes the run's file before it launches (on a job's first run, the job's whole
folder, so a job given an ended or swept job's id never reads that job's files), and a
sweep removes the folders of the jobs it deletes. Only the file's first line is read:
`state: done`, `state: left` or `state: blocked: <why>`.

For an agent job the outcomes, first match wins: off its branch, or with a commit that was
there when the job began gone from its history (a job may amend or rebase its own
commits), `failed` `off-branch`; ended by `queue remove --end`, `removed`; a last run the
tick marked with its step's recorded result, `done` `result-recorded`, whatever its end;
a run its waiter
ended at a held screen past `queue.held_screen_end_s`, `failed` `held-screen`, naming the
screen; ended with no end written, the
first time `continuing` `lost`, the second `failed` `lost`; a hand-off that reads
`state: blocked`, `failed` `blocked`; ended at its wall-clock bound, `done` when its
hand-off reads `state: done`, else `continuing` as a cut-off, reason
`cut-off (wall-clock)`, told (", from its hand-off" when the run wrote one), and the
cut-off that makes `queue.wall_clock_cutoffs` (default 3) in a row `failed`
`wall-clock-loop`; ended by its waiter past its stop for making no hand-in progress
(`waiter.STOP_IDLE`), with no completed turn needed and its turn's end not read as a
failure: by its hand-off as below, `state: left` (or no state, where the queue could not
write the hand-off it leaves for a run that wrote none) `continuing` `left`, told how
long after its last hand-in step the queue ended it, the run recording `stop_end` and,
for a build job, spending `queue.context_handoffs` as a context end below; a
completed turn whose hand-off reads `state: left`, `continuing`
`left` (after a wrap-up the queue asked for, with no count; after its context notice or
queue stop fired inside the run, spending one of `queue.context_handoffs`, and the one
that reaches it `failed` `context-handoff-loop`), and the third such hand-off in a row
that no wrap-up asked for, each from a run that made no progress, `failed` `hand-off-loop`
(a run that made progress breaks the row: a build job's run that left a new tree or
work tree, any other run that committed; a run its run limit stopped counts too; a run
whose progress git gave no answer about is stepped over, neither counting nor breaking
it; the notice names the three counted hand-off files); the third run in a row whose
progress git gave no answer about that would go on by its hand-off or its context stop,
`failed` `git-unread`, told why git was silent and the row's hand-offs; a
hand-off that reads `state: done`, `done`, whatever mark fired, told that the run limit
stopped it after it said it was done when the run had a run-limit refusal; no hand-off from a run whose queue stop fired inside
it, `continuing` `context-stop`, spending `queue.context_handoffs` the same way (a run
whose 1x notice alone fired goes on below and spends nothing); no hand-off from a run
with a run-limit refusal (asked of turns' `run_limit_reached` only when the launch set
`run_limit_s` or `run_limit_calls`, and an answer turns can't give counts as a refusal),
whatever its status, `failed` `run-limit`, told, unless it ended non-zero while usage
reads a window of its plan harness (its entry's `limit.plan`, else its own harness) at
its limit, a cut-off as below; status 0, or a slot run's
end (which has no status), `done` only when the brief turn completed;
`brief-failed`, a host stopped before that completion, or a later harness turn ending in
error before the session ends, `failed` with the turn's error; a turn error reported as
HTTP 429 or 529, `server_overloaded`, at capacity, overloaded, or the harness's own
rate-limit error, `waiting` for another launch under the same job id and a fresh brief,
through five retries after the first attempt; non-zero
while usage reads a window of its plan harness at its limit, `continuing` as a cut-off; other
non-zero, `failed` `exit <n>` (or `signal <n>`). A `failed` end for a reason not the
work's fault (`requeue.py`: a quota card, a rate limit past its retries, an outage, a lost
run, a round command's exit 75) is re-queued instead, in the same write: `waiting`
`requeued <cause>`, held `requeued-until <time>`, at most `queue.requeue_max` times
counting all but quota cards, after the caps below, and never for a base job. A base job never continues: an
outcome that would continue it fails it `base-not-done`. A fix job, one whose brief
carries rounds' fixed line with role fix, has at most `FIX_SESSIONS` runs: an outcome
that would continue it after that many fails it `session-cap`, whatever the run ended
with, told with that reason and the run's hand-off when it wrote one. No other job has
that cap. A build job (`round_step.is_build_job`: the same line's role build or fix,
and a `hand_in_root` of its own) whose run would continue it, or leave it waiting, once
it has had `queue.marked_runs` runs (0, the default, bounds none) fails
`marked-run-bound`, told with the count, the run's reason and its hand-off when it wrote
one; every run counts, whatever it did, and a lower bound comes before the fix job's
cap. A build job's run made progress when its HEAD's tree or its work tree, what its
folder holds uncommitted included (`run_trees`), is none the job's runs started on or
left; a fix or build job without a `hand_in_root` reads its run's commits instead,
progress being a known commit list that is not empty. Either
spends `queue.context_handoffs` only for a context end with no progress, including a
tree or commit list git refused and a run outside git, and nothing for one whose
progress git gave no answer about (`git_unread`); a build job's run its
waiter ended past its stop is such a context end, a mark fired or not, and records
`stop_idle` on `context_handoff`. A run that made progress records `spent` false on
`context_handoff` and spends nothing. Every other job spends on each such end. A record
with no `spent` key counts as spent. A continuation starts fresh with
the brief and the last run's hand-off when it wrote one (forking its fork base again
where one serves it), never resuming the run it follows. The run right after a `queue
replace --fresh` reads no earlier run's hand-off, launched again with its request id too,
and while that replace stands no run reads a hand-off the job took over (`queue.FRESH`). A run is ended only by its one
`ended` event, written by a live process that saw it end; one gone with no such event
and no live waiter is `lost`, headless or slot. A cut-off writes a `cut-off` event
naming its reason, `limit` or `wall-clock` (with the bound, where it came from, `job` or
`entry`, and who ended the run).

Marks: every Claude run and every `build` job's run is intended to get the 1x notice
and its harness's queue stop (`mark_choice`), from queue facts alone. It gets them only where
usage and turns are installed at the interfaces the marks need, the harness's catalog
offers `warn_at` and `stop_at`, and usage reads that harness's sessions; otherwise it
runs unmarked on the same entry and records the missing part as `marks_missing`, a known
unbounded-run gap. A marked run's stop is the queue's: usage is given the run's exact
hand-off file, and the run's way out is the queue's next run, never a self relaunch. A
marked round job also gets its confirmed round directory as a stop root where usage
offers it; a `hand_in_root` the job carries decides over that one.
Each agent run in a git repository records the HEAD it ended on and its commits
(`run_commits`); a build job's run also records the trees it started on and left
(`start_tree`, `end_tree`, each where git reads it), the work trees it started on and
left (`start_work_tree` at its launch, `end_work_tree`; `work_tree` reads them by
content, untracked files included and ignored ones not, through a second index outside
the folder, so nothing a person or a build sees changes), and `progress`, true or
false, read by `run_trees` within `TREE_WAIT_S` a read. A run with no
`start_work_tree` is read by its HEAD's tree alone. The commit list decides nothing
about a build job's loop caps; a run without `progress` is read by its commits. A job that
first settles `done` with other than one commit across its runs tells its notify name
once. The count changes nothing else but this: a job whose work
is `build` (a fork base's included) that would end `done` with no commit, and whose last
run's log holds the line its harness writes when it stops background work still running
at the run's end (`background_stopped`), ends `failed` `background-stopped`, so the jobs
after it don't start on a half-built tree. A job's first run
reads how many paths its folder holds uncommitted (`worktree_baseline`, before any
pre-merge), which its later runs carry; where that was 0, each run's end records what is
uncommitted (`uncommitted`), and a job that ends `done` with any tells its notify name
once. Every headless run carries its job id (`queue_job`).

A run's start gives its git reads `START_GIT_S` in all (`GitReads`, which counts git's
own time and none between two reads): its branch and HEAD, its baseline, its work tree.
`--pre-merge` keeps its own limit. The merge changes what the baseline counts, so with one
the baseline is read before it, in half that time at most, and the rest after it. The run
starts as before when git gives no answer, recording `git_unread` at `start`; a run with
no starting HEAD so recorded asks git nothing at its settle, its branch and commits
(and a build job's `progress`) not known. A run whose last run's branch git left
unanswered at its end, starting in the same folder on another branch, tells the tender
once (`moved_unseen`). A tick waits out a silent git once: after a settle whose reads ran
out of time it settles no other ended run, whose end is written already, and picks
no job; after such a start it starts no other agent job (`git_silent`). The next tick
goes on. A git that couldn't be started took no time and holds back nothing, and neither
does a job whose settle faulted in the pass before. A message sent about a run whose
commits git didn't list says so, naming the branch too unless git read it
(`_unchecked_words`); `queue show` names those runs.

Every run of a job, agent or command, works with the job's one scratch folder,
`job-<seq>-<created_at digits>` under the launcher's scratch root (`scratch.make`): its
first run that gets past every refusal makes it, and a later run, or the same run made
again, reuses it, making it again when it is gone. An agent run's request names the job
(`scratch_job`) and `api.launch` makes the folder; a command job's run makes it after its
launch row is written, just before its waiter starts, and sets `MOXI_LAUNCHER_SCRATCH` in
the command's environment over any the tick's own process carries. A folder that can't
be made, or something else at its place, fails the run and the job (`no-scratch`,
`scratch-taken`).

Each retry writes an event with the attempt, error and delay. Every rate-limited attempt
also writes the lane's backoff, including the final attempt after the job exhausts its
retries. Its rotation entry launches nothing new during that delay: 60 seconds for the
first rate-limited attempt, doubling to at most 900 seconds. A launch whose brief turn
completes resets the entry's delay. An adapter that cannot identify a turn error as
rate-limited reports an ordinary failure, which is never retried and never releases jobs
waiting with `--after`; one the harness's own error line names an outage is re-queued. A
re-queued job's next run starts its retries afresh.

A Claude run whose session has no model request and only synthetic API-error replies
ends `synthetic-error`, never `done`. It writes a hand-off naming the reply and its reset,
keeps jobs waiting with `--after` bound to it, and runs once more after usage's stated
reset or the lane's same 60-to-900-second backoff. A second such run in a row fails the
job and keeps the lane's backoff. A real model request anywhere in the session, a
rate-limited adapter result, or a transcript read that cannot prove the result keeps its
ordinary outcome.

A command job never continues: status 0 is `done`; non-zero, a signal, `spawn-failed`, a
wall clock or a lost waiter is `failed`, told with its first argv words and run log; a
lost waiter, and exit 75 from one carrying a round step, are re-queued as above. Its
bound is its `--wall-clock-s`, else `queue.command_wall_clock_s`.

Each run is launched with its wall-clock bound (the job's `--wall-clock-s`, else its
entry's `wall_clock_s`), which its waiter enforces. A running job whose waiter is gone and
whose harness is past its bound is ended at the reap by the same tree ender, its `ended`
event written by the tick, and settled as a wall-clock cut-off; while its waiter lives,
only the waiter ends it. With the switch off no tick runs unless one is run by hand, so
such a run goes on until then.

Every notice is classed when it is made (`queue_store.notice`, `needs` required): it needs
a lead, the queue's tender, or nothing (`notice_needs` classes a job's end). One that
needs nothing is kept and sent to no one, its `told` reading `not-sent` "needs nothing".
One for the tender goes to comms' queue owner alone while comms names one; with none, to
the job's notify name. One for a lead goes to the job's notify name, the queue owner
copied. A round job's `done` end, and its `failed` end for a reason not its work's,
carry rounds' `next_line` for its stage as their last line. A stall notice carries its subject as the
tell's `heads_up` where comms takes one (`HEADS_UP_INTERFACE`), so a cold notify name's
alert gets the heads-up name a line.

Notices go through comms' shared teller under the launcher's send-only name `console`,
each kept once as a queue event by its once key and told once, keyed by that event
(`("queue", <event id>, <event time>)`), one send per name, tried again after
`name-reserved` too. Each tick first lets the teller try again the queue's sends it still
holds. A send the teller ends without a post is written as a `notice-refused` event and
counts as told; a tell that raises before its key is written is told at the next tick.
Without the teller (`TELLER_INTERFACE`, comms not installed, or comms loading without it)
nothing is sent and each notice's `told` reads `not-sent`.
"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any

from moxi import exit as codes
from moxi import files, git, times
from moxi import modules
from moxi import store as core_store
from moxi.config import ConfigError
from moxi.paths import UnfencedTest

from . import (accounts, catalog, counting, jobcap, levels_read, live, notice_needs, own_key,
               pass_deadline, presets, queue, queue_store, queued_check, quota, requeue,
               room, rotation, round_drive, round_pull, round_step, run_limit, scratch,
               share, step_result, store, targets, usage_client, waiter)
from .tick_stamp import LOCK_NAME, STAMP_NAME, read_stamp, stamp_path, state_dir

#: The warning an entry gets whose own preset's run limit its wall-clock bound would cut
#: short.
UNDER_RUN_LIMIT = "wall-clock-under-run-limit"
#: The end of a limited run turns refused a call of (or can't tell) that wrote no hand-off.
RUN_LIMIT = "run-limit"
#: The warning an entry gets whose wrap marks no steer can reach its runs with.
WRAP_UNREACHABLE = "wrap-unreachable"
#: The file holding each entry's last room answer, beside the launch log (the queue's
#: lock file, `LOCK_NAME`, is named in `tick_stamp`, which the watch reads).
ROOM_NAME = "queue-room.json"
#: How long a queued run's waiter waits for the lock before it leaves its end to a tick.
SETTLE_WAIT_S = 60.0
NOTICE_TIMEOUT_S = 35.0
STAMP_WAIT_S = 1.0
#: How often a slot run's waiter reads whether its session still runs, in seconds.
SLOT_POLL_S = 5.0
#: How long a launch row may stay `spawning` with no pid before the reap reads its run
#: lost: a launch is made under the queue's lock, so a tick that finds one past this saw
#: the process making it die.
SPAWN_GRACE_S = 120.0
#: A job's wait while the memory gate holds its launch, and while its lost run's job
#: scope still holds a process.
MEMORY_GATE = "memory-gate"
SCOPE_LIVES = "scope-lives"
#: The reason and outcome of a build job that made no commit and whose harness stopped
#: background work still running at its last run's end.
BACKGROUND_STOPPED = "background-stopped"
#: The acts of a tick's work on one job (`_Tick._act`): each a part that can fail for a
#: reason of its own, which a job goes through only where the code that does it says it
#: is finished. `fork base`, `room` and `start` are named for what they act on:
#: `fork base <entry>`, `room <entry>` and `start <harness>`.
ACTS = ("after",
        "base build",
        "base entry",
        "check",
        "command",
        "displace",
        "fork base",
        "holds",
        "no-entry",
        "notice",
        "place",
        "reap",
        "reminder",
        "room",
        "scope",
        "settle",
        "stall",
        "start",
        "walk",
        "wrap-up")
#: The acts of `_Tick._holds`: `holds`, and inside it the reads only some jobs make,
#: `after` (a binding not yet released), `scope` (a lost last run) and `place` (a place).
HOLDS_ACTS = ("after",
              "holds",
              "place",
              "scope")
#: The acts of `ACTS` that name what they act on, as `<act> <name>`.
NAMED_ACTS = ("fork base",
              "room",
              "start")
#: The steps of a tick that belong to no job, each through `_Tick._step`: a fault in one
#: fails the pass, and the later ones still run, unless the store can't be used.
PASS_STEPS = ("rotation", "scopes", "reap", "marks", "checks", "results", "drives",
              "reminders", "sweep", "pull", "release", "pick", "wrap-up", "allow",
              "notice", "faults", "room")
#: What a job whose `holds`, or an act inside it (`HOLDS_ACTS`), faulted in a pass reads
#: as held by, at every caller.
FAULT = "fault"
#: The passes in a row a job faults at one step before it is put aside or told, when
#: another job went through that step in the streak (`_Tick._keep_faults`).
FAULT_PASSES = 3
#: The bounds of `queue.stall_notice_minutes` and `queue.keep_days`.
STALL_MINUTES = (10, 1440)
KEEP_DAYS = (1, 365)
#: A job waiting `no-entry-accepts` is told once it has waited this long on it, then
#: again every `NO_ENTRY_EVERY_MINUTES` while it still waits on it.
NO_ENTRY_FIRST_MINUTES = 5
NO_ENTRY_EVERY_MINUTES = 60
#: The settings a job keeps only while it waits: since when it has waited without an
#: entry, and since when on `no-entry-accepts`. A launch or a settled run drops them.
WAIT_KEYS = ("no_entry_since", "waits_since")
#: The bounds and default of `queue.wall_clock_cutoffs`.
WALL_CLOCK_CUTOFFS = (1, 20)
WALL_CLOCK_CUTOFFS_DEFAULT = 3
#: The bounds and default of `queue.context_handoffs`.
CONTEXT_HANDOFFS = (1, 20)
CONTEXT_HANDOFFS_DEFAULT = 3
#: The roles of rounds' fixed line whose jobs commit once for each slice: they spend one
#: only for a run with no known commit, and several commits are as expected.
COMMITTING_ROLES = ("build", "fix")
#: The roles of rounds' fixed line whose job checks or judges and never commits.
CHECKING_ROLES = ("check", "judge")
#: A round step's own roles (rounds' `by` for the step) whose job checks or judges and
#: never commits.
CHECKING_STEP_ROLES = ("check", "checker", "judge")
#: How many runs a fix job has in total: one that would continue after them fails.
FIX_SESSIONS = 10
#: The bounds and default of `queue.marked_runs`, a build job's runs in total; 0 is none.
MARKED_RUNS = (0, 100)
MARKED_RUNS_DEFAULT = 0
#: The reason of a build job that reached `queue.marked_runs`.
MARKED_RUN_BOUND = "marked-run-bound"
#: The reason of a job whose runs git gave no answer about `GIT_UNREAD_RUNS` times in a
#: row, each going on by its hand-off or its context stop.
GIT_UNREAD = "git-unread"
GIT_UNREAD_RUNS = 3
#: The run outcomes that go on by a hand-off or a context stop, which a row of runs git
#: gave no answer about is counted over.
GOES_ON_BY_HANDOFF = ("context-stop", "left")
#: The bounds and default of `queue.held_screen_end_s` above zero.
HELD_SCREEN_END = (60, 86400)
HELD_SCREEN_END_DEFAULT = 1800
#: The bounds and default of `queue.stop_grace_minutes`.
STOP_GRACE = (1, 120)
STOP_GRACE_DEFAULT = 10
#: The bounds and defaults for command-job concurrency and wall-clock time.
COMMANDS_MAX = (1, 64)
COMMANDS_MAX_DEFAULT = 4
COMMAND_WALL_CLOCK_S = (60, 86400)
COMMAND_WALL_CLOCK_DEFAULT_S = 14400
#: A rate-limited brief gets this many retries after its first attempt. Its lane waits
#: from the first delay, doubling to the cap until a brief completes on that lane.
BRIEF_RETRIES = 5
BRIEF_BACKOFF_S = 60
BRIEF_BACKOFF_MAX_S = 900
#: Account choices that the queued run deliberately pinned. A resolved default account
#: is not enough to make a synthetic API-key failure wait for subscription usage.
_SYNTHETIC_USAGE_ACCOUNT_SOURCES = frozenset({
    "the command",
    "the preset's account",
    "the rotation entry's usage_account",
})
#: Characters whose meaning in `cmd.exe` prevents a batch file from preserving an argv
#: word boundary. Plain spaces are safe because `subprocess.list2cmdline` quotes them.
BATCH_ARGV_SPECIAL = frozenset('&|<>^%!"()\r\n')
#: How many ended jobs `queue list` shows.
LIST_ENDED = 10
#: How long a quick git read (a branch, a HEAD, an ancestor) may take.
GIT_WAIT_S = 10.0
#: How long one read of a commit's tree (`<rev>^{tree}`) at a build job's settle may take.
TREE_WAIT_S = 2.0
#: How long a pre-merge's `git merge` may run before it is stopped and aborted: a merge in
#: a large repository, or one a virus scanner slows, takes far longer than a read.
MERGE_WAIT_S = 900.0
#: How long a stopped merge is given to exit once asked, before it is ended.
MERGE_STOP_S = 10.0
#: How long all the git reads of one settle may take together (`GitReads`), git's own
#: time alone.
SETTLE_GIT_S = 40.0
#: How long all the git reads of one start may take together, its pre-merge apart.
START_GIT_S = 20.0
#: comms' interface that offers the shared teller and queue owner. None: no teller
#: is named, so every notice is kept in the queue's events, `not-sent`.
TELLER_INTERFACE: int | None = 5
#: comms' interface that offers a tell's `heads_up`: a stall told to a cold lead gets
#: the heads-up name a line saying so.
HEADS_UP_INTERFACE = 6
#: Claude Code keeps its static prompt sections stable across queue worktrees.
CLAUDE_STABLE_PREFIX_FLAG = "--exclude-dynamic-system-prompt-sections"
_CLAUDE_STABLE_PREFIX_SUPPORT: dict[
    tuple[str, tuple[int, int, int, int]], bool] = {}


def _claude_stable_prefix_supported(executable: str,
                                    install_key: tuple[int, int, int, int]) -> bool:
    """Whether one Claude Code install lists the stable-prefix flag in its help. Only a
    read that exits 0 with output is cached; any other read answers False and the next
    call reads again."""
    key = (executable, install_key)
    if key in _CLAUDE_STABLE_PREFIX_SUPPORT:
        return _CLAUDE_STABLE_PREFIX_SUPPORT[key]
    try:
        read = catalog._read_help(  # noqa: SLF001 -- the catalog owns harness help reads
            [executable, "--help"], remove=catalog.load("claude").env_remove)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return False
    if read is None:
        return False
    status, text = read
    if status != 0 or not text.strip():
        return False
    supported = CLAUDE_STABLE_PREFIX_FLAG in catalog.help_flags(text)
    _CLAUDE_STABLE_PREFIX_SUPPORT[key] = supported
    return supported


def claude_stable_prefix_supported(
        env: Mapping[str, str] | None = None) -> bool:
    """Whether the Claude Code install on `env`'s PATH supports the queue layout."""
    found_env = dict(os.environ if env is None else env)
    try:
        executable = targets.find("claude", found_env)
        found = os.stat(executable)
    except (OSError, targets.NoCommand):
        return False
    install_key = (int(found.st_dev), int(found.st_ino), int(found.st_size),
                   int(found.st_mtime_ns))
    return _claude_stable_prefix_supported(executable, install_key)


#: The queue's instruction for a run whose usage warning fires.
CONTEXT_HANDOFF = (
    "When the 1x context notice arrives, finish the current unit and commit it. For a job "
    "that runs a build slice, the current unit is the whole slice: if the slice cannot be "
    "finished before the queue stop, commit nothing. Commit once means once in this run: "
    "when an earlier run of this job has already committed, make a new commit on top of "
    "it or amend that commit. Never amend, rebase or drop a commit that was on the branch "
    "before the job began, since the queue fails a job that loses one. If this job's own "
    "brief is carried out, write `state: done` and return: a check is done once its report "
    "is written, whatever it found, and what it leaves open is not this job's work. If the "
    "queue stop ends the run with work this job's own brief still asks of it left, write "
    "`state: left` to this run's hand-off with done, left, and where, then return. The "
    "queue starts a fresh run only for work that remains."
)
#: The queue's instruction for a build job's run that gets no context notice, while
#: `queue.no_notice_text` is on.
NO_NOTICE_HANDOFF = (
    "This run gets no context notice. Rewrite your hand-off file (done, left, where) after "
    "each step of your slice, so the run can end at any point without losing work."
)
#: The run record's key for the marks a build job's unmarked run would have had, which
#: its waiter reads from outside the run; never `marks`, so the run reads as unmarked.
OUTSIDE_MARKS = "outside_marks"
#: The notice and default stop for a marked queue run, as multiples of its restart point.
QUEUE_WARN_AT, QUEUE_STOP_AT = "1x", "1.5x"
#: A harness whose marked queue runs stop somewhere other than the default.
QUEUE_STOP_AT_BY_HARNESS = {"codex": "2.5x"}


def queue_stop_at(harness: str) -> str:
    """The queue stop for a marked run on `harness`."""
    return QUEUE_STOP_AT_BY_HARNESS.get(harness, QUEUE_STOP_AT)


#: The usage interface a marked run needs: the queue stop's stamps, `session_readers` and
#: `fired_purposes`; and the turns interface that delivers the notice and holds the stop.
MARK_USAGE_INTERFACE = 9
#: The usage interface that offers the stop's extra hand-in root.
STOP_ROOT_USAGE_INTERFACE = catalog.STOP_ROOT_USAGE_INTERFACE
#: The rounds API's field for its confirmed directory.
_ROUND_DIR_FIELD = "fol" + "der"
#: The directories rounds has confirmed during the tick under way, by round name; None
#: outside a tick. rounds works out a round's whole state to give one, which takes
#: seconds for a long round, and a tick asks several times for each job.
_ROUND_DIRS: ContextVar[dict[str, Path] | None] = ContextVar("_ROUND_DIRS", default=None)
MARK_TURNS_INTERFACE = 2
#: usage's names for the two purposes `fired_purposes` reads.
NOTICE_PURPOSE, QUEUE_STOP_PURPOSE = "notice", "queue-stop"
#: The teller's record, the send-only name, the first segment of the queue's keys, and
#: the send states that end without a post.
MODULE, SENDER, KEY_SEGMENT = "launcher", "console", "queue"
#: Why a notice that needs nobody was sent to no one.
NEEDS_NOTHING_WHY = "needs nothing"
#: The longest heads-up subject comms takes.
HEADS_UP_MAX = 200
ENDED_WITHOUT_POST = ("refused", "error", "unknown", "unsent")

#: The reasons that hold a job before the walk, by their code.
HOLDS = ("held", "after", "after-failed", "after-unknown", "folder-busy",
         "harness-not-in-rotation", "no-entry-accepts", requeue.REQUEUED_UNTIL)
#: The hold of a job no entry in rotation takes: told by its own clock, not as a stall.
NO_ENTRY = "no-entry-accepts"
#: The holds that are no stall: a job held by hand, behind its chain or by a busy folder
#: waits on a person or a job, and one re-queued waits out its own time, not room or an
#: entry, so it is never stall-told.
NOT_STALLS = ("held", "after", "after-failed", "after-unknown", "folder-busy",
              "backoff", requeue.REQUEUED_UNTIL)


@dataclass(frozen=True)
class Ticked:
    """What a tick did: its lines, its data and its exit code."""

    lines: tuple[str, ...]
    data: Mapping[str, Any]
    exit_code: int = codes.OK


@dataclass(frozen=True)
class Fault:
    """A fault on one job in a pass (`_Tick._guarded`): the act it was raised in, else
    the pass's step it was raised at (`in_act` False), the job's
    `seq`, the error's words, and the job as the store holds it after the roll back (None
    once it is gone)."""

    step: str
    seq: int
    words: str
    job: queue_store.Job | None
    #: Whether it was raised in an act (`ACTS`), else in none: the pass's fault.
    in_act: bool = True


def act_of(name: str) -> str:
    """The act of `ACTS` that act name `name` is (`room a1` is `room`); ValueError for
    a name that is none."""
    if name in ACTS and name not in NAMED_ACTS:
        return name
    for act in NAMED_ACTS:
        if name.startswith(act + " ") and name[len(act) + 1:].strip():
            return act
    raise ValueError(f"no act is named {name!r}")


#: What `_Tick._step` gives for a step that raised.
_FAILED = object()


def store_unusable(exc: BaseException) -> bool:
    """Whether `exc` says the store can't be used, the pass's fault at once and never
    one job's: `store.Busy`, `store.NoLaunchLog`, the core's `StoreTooNew` and a plain
    `StoreError` (an open that failed), and sqlite3's `OperationalError` and plain
    `DatabaseError`. Every other `StoreError` refuses one request."""
    if isinstance(exc, (store.Busy, store.NoLaunchLog, core_store.StoreTooNew,
                        sqlite3.OperationalError)):
        return True
    return type(exc) in (core_store.StoreError, sqlite3.DatabaseError)


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    return state_dir(env) / LOCK_NAME


def _clamp(value: object, bounds: tuple[int, int], default: int) -> int:
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(bounds[0], min(bounds[1], number))


def held_screen_end_s(found: Mapping[str, Any] | None = None) -> int:
    """`queue.held_screen_end_s` from settings `found` (read here when not given):
    0 ends none, a value below 0 reads as 0, any other value reads 60 to 86400,
    and an unreadable value reads the default."""
    source = _settings() if found is None else found
    try:
        number = int(_get(source, "queue.held_screen_end_s",  # type: ignore[arg-type]
                          HELD_SCREEN_END_DEFAULT))
    except (TypeError, ValueError):
        return HELD_SCREEN_END_DEFAULT
    if number <= 0:
        return 0
    return max(HELD_SCREEN_END[0], min(HELD_SCREEN_END[1], number))


def stop_grace_minutes(found: Mapping[str, Any] | None = None) -> int:
    """`queue.stop_grace_minutes` from settings `found` (read here when not given): 1 to
    120, a value outside read as the nearer end, an unreadable one as the default."""
    source = _settings() if found is None else found
    return _clamp(_get(source, "queue.stop_grace_minutes", STOP_GRACE_DEFAULT),
                  STOP_GRACE, STOP_GRACE_DEFAULT)


def no_notice_text(found: Mapping[str, Any] | None = None) -> bool:
    """`queue.no_notice_text` from settings `found` (read here when not given)."""
    source = _settings() if found is None else found
    return _get(source, "queue.no_notice_text", default=False) is True


def _unmarked_handoff(job: queue_store.Job) -> str | None:
    """The first-turn words a run of `job` that gets no context notice is given:
    `NO_NOTICE_HANDOFF` for a build job's run while `queue.no_notice_text` is on, else
    None."""
    return NO_NOTICE_HANDOFF if no_notice_text() and round_step.is_build_job(job) else None


def outside_marks(job: queue_store.Job, harness: str,
                  choice: MarkChoice) -> dict[str, Any]:
    """What a build job's run that carries no marks records for its waiter to read from
    outside (`OUTSIDE_MARKS`): the 1x mark and `harness`'s queue stop a marked run would
    have had. Nothing for a marked run or a run of any other job."""
    if choice.marked or not round_step.is_build_job(job):
        return {}
    return {OUTSIDE_MARKS: {presets.WARN_AT: QUEUE_WARN_AT,
                            catalog.STOP_AT: queue_stop_at(harness)}}


def _listing_held_screen_end_s() -> int | None:
    """The held-screen bound for one queue listing, or None when settings fail."""
    from . import settings

    try:
        return held_screen_end_s(settings.current())
    except Exception:  # noqa: BLE001 -- an unread bound must not advertise an end
        return None


def _settings() -> Mapping[str, Any]:
    from . import settings

    try:
        return settings.current()
    except Exception:  # noqa: BLE001 -- unreadable settings: the shipped defaults
        return {}


def _get(found: Mapping[str, Any], key: str, default: Any = None) -> Any:
    try:
        value = found[key]
    except (KeyError, TypeError):
        return default
    return default if value is None else value


# -- the tick ----------------------------------------------------------------------------


def tick(*, env: Mapping[str, str] | None = None, room_api: Any = ...,
         teller: Any = ..., launch: Callable[..., Any] | None = None,
         at: datetime | None = None, rounds_api: Any = ...,
         check_api: Any = ..., result_api: Any = ..., drive_api: Any = ...) -> Ticked:
    """Run one tick. `room_api` is usage's room interface, `teller` comms' teller (None:
    none), `launch` the launcher's `api.launch`, `rounds_api` rounds' read API at
    interface 2, `check_api` at interface 12, `result_api` at interface 10 and
    `drive_api` at `round_drive.DRIVE_INTERFACE` (None: none); each found as installed
    when left out."""
    round_dirs = _ROUND_DIRS.set({})
    try:
        lock = lock_path(env)
        conn = None
        try:
            try:
                with files.lock(lock, timeout_s=0):
                    try:
                        conn = store.connect(env=env)
                        ticking = _Tick(conn, env=env, room_api=room_api,
                                        teller=teller, launch=launch, at=at,
                                        rounds_api=rounds_api, check_api=check_api,
                                        result_api=result_api, drive_api=drive_api)
                        with _rounds_reading(ticking.rounds_api, ticking.check_api):
                            done = ticking.run()
                    except BaseException as exc:
                        _publish_stamp(None, env, error=exc)
                        raise
                    before, stamped = _publish_stamp(done, env)
            except files.LockTimeout:
                return Ticked(("another tick holds the queue's lock: nothing done",),
                              {"outcome": "busy"})
            if ticking.store_down is None:
                with pass_deadline.exit_after(NOTICE_TIMEOUT_S, "queue notices",
                                              exit_code=done.exit_code):
                    return ticking.deliver(before, stamped)
            return done
        finally:
            if conn is not None:
                conn.close()
    finally:
        _ROUND_DIRS.reset(round_dirs)


def _rounds_reading(rounds_api: Any, check_api: Any) -> AbstractContextManager[Any]:
    """The block the tick's whole pass runs in, so its calls of rounds' read API share
    one read of each round: rounds' `reading()` on `rounds_api`, else on `check_api`
    where it is an API object, when that API offers it; a block that does nothing
    otherwise."""
    api = rounds_api if rounds_api is not None else check_api
    if api is None or api is ...:
        return nullcontext()
    reading = getattr(api, "reading", None)
    return reading() if callable(reading) else nullcontext()


def _stamp_lock(env: Mapping[str, str] | None) -> AbstractContextManager[None]:
    """Serialize stamp writes and the notice fault fold, independent of the queue lock."""
    return files.lock(stamp_path(env).with_suffix(".lock"), timeout_s=STAMP_WAIT_S)


def _publish_stamp(done: Ticked | None, env: Mapping[str, str] | None, *,
                   error: BaseException | None = None
                   ) -> tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]:
    try:
        with _stamp_lock(env):
            before = read_stamp(env)
            return before, write_stamp(done, env=env, error=error, before=before)
    except (OSError, files.LockTimeout):
        return None, None


def write_stamp(done: Ticked | None, *, env: Mapping[str, str] | None = None,
                error: BaseException | None = None, before: Any = ...,
                stamped_at: str | None = None) -> dict[str, Any] | None:
    """Write the stamp of a tick that took the lock: when it left, its outcome (`raised`
    for a failed pass, and for a tick that raised `error` with `done` None, else
    `ticked`), whether the switch was on, and `failed_passes`, the passes in a row that
    failed, read on from the stamp before it. A failed pass adds its first fault's
    `step` and `words` (`tick` and the error's words for a tick that raised),
    `launched`, how many jobs it launched, `launched_in_row`, how many the failed passes
    in a row launched, and `since`, when the first of them left. A stamp that can't be
    written changes nothing of the tick. Returns the stamp if written. The notice
    fold uses the locked pass's time and its predecessor to replace that stamp."""
    data = dict(done.data) if done is not None else {}
    outcome = data.get("outcome") or "raised"
    body: dict[str, Any] = {"at": stamped_at or store.stamp(datetime.now(timezone.utc)),
                            "outcome": outcome, "enabled": data.get("enabled"),
                            "failed_passes": 0}
    if outcome == "raised":
        before = (read_stamp(env) if before is ... else before) or {}
        count = before.get("failed_passes")
        count = count if isinstance(count, int) and not isinstance(count, bool) \
            and before.get("outcome") == "raised" else 0
        fault = data.get("fault") if isinstance(data.get("fault"), Mapping) else {}
        words = fault.get("words") if done is not None or error is None \
            else _words(error) or type(error).__name__
        launched = len(data.get("launched") or ())
        earlier = before.get("launched_in_row", before.get("launched")) if count else 0
        earlier = earlier if isinstance(earlier, int) and not isinstance(earlier, bool) \
            else 0
        since = before.get("since") or before.get("at") if count else None
        body.update({"failed_passes": count + 1,
                     "step": fault.get("step") or "tick", "words": words or "",
                     "launched": launched, "launched_in_row": earlier + launched,
                     "since": since if isinstance(since, str) else body["at"]})
    try:
        files.atomic_write(stamp_path(env), json.dumps(body) + "\n")
    except OSError:
        return None
    return body


class _Tick:
    def __init__(self, conn, *, env, room_api, teller, launch, at,
                 rounds_api: Any = None, check_api: Any = ...,
                 result_api: Any = ..., drive_api: Any = ...) -> None:
        self.conn, self.env = conn, env
        #: The job and entry whose request the last room check could not resolve.
        self.request_refused: tuple[int, str] | None = None
        self.rounds_api = round_step.rounds_api() if rounds_api is ... else rounds_api
        #: rounds' read API with `check_due`, looked up only when a build job owes it.
        self.check_api = check_api
        #: rounds' read API with `launch_results`, looked up when a job not ended has a
        #: run, or a done end asks.
        self.result_api = result_api
        #: rounds' read API with `drive_due`, looked up once a tick.
        self.drive_api = drive_api
        self.room_api = room_api
        self.usage_api = usage_client.api() if room_api is ... else room_api
        self.teller = teller
        self.launch_call = launch
        self.at = at or datetime.now(timezone.utc)
        self.settings = _settings()
        self.lines: list[str] = []
        self.data: dict[str, Any] = {"settled": [], "launched": [], "waiting": [],
                                     "told": 0}
        self.answers: dict[str, room.Answer] = {}
        self.shown: dict[str, room.Answer] = {}
        self.found: presets.Presets | None = None
        self.entries: list[rotation.Entry] = []
        #: Whether this tick read its entries: presets.toml is there and reads valid.
        #: A tick that did not ends, counts and builds no base, and reads no ended build.
        self.entries_read = False
        self.refused: dict[str, list[str]] = {}
        self.held_places: dict[str, str] = {}
        #: Where this tick met a git that ran out of time, once it did: `end` at a settle
        #: (no other ended run is settled and no job picked), `start` at a start (no
        #: other agent job starts). The next tick goes on.
        self.git_silent: str | None = None
        # The job the memory gate held last, and why.
        self.gate_held: tuple[queue_store.Job | None, list[str]] = (None, [])
        #: The command job its count refused at its first write in this pass, and why.
        self.not_admitted: tuple[queue_store.Job, list[str]] | None = None
        #: Base jobs found `launching` with no launch row: launched again after the
        #: displacement pass, unless it ended them.
        self.relaunch: list[tuple[queue_store.Job, rotation.Entry, str]] = []
        #: The fork-base keys whose base this tick displaced: built again at a later tick.
        self.displaced: set[queue_store.BaseKey] = set()
        #: The running checks' expected peaks, read from rounds at most once a pass.
        self.check_peaks = jobcap.CheckPeaks()
        #: The first fault of each job in this pass, by its `seq` (`_guarded`).
        self.faults: dict[int, Fault] = {}
        #: The jobs that went through each act in this pass, by the act's name (`_finished`).
        self.through: dict[str, set[int]] = {}
        #: The acts open now, innermost last, each with its job's `seq` (`_act`).
        self.open_acts: list[tuple[str | None, int]] = []
        #: The last error raised out of an act, and the innermost act it was raised in
        #: (None for a part in no act).
        self.raised_in: tuple[BaseException, str | None] | None = None
        #: The pass's step running now (`_step`): a job's fault raised in no act is the
        #: pass's, at this step.
        self.where = "tick"
        #: The pick's jobs on each entry, its command lane's counts and caps, kept for a
        #: fault's job that holds a lane after its roll back.
        self.running: dict[str, int] | None = None
        self.counts: Any = None
        self.caps: Any = None
        #: Each fault of this pass in order, as (step, words, the job's seq or None for a
        #: step that belongs to no job): a job's first fault only.
        self.noted: list[tuple[str, str, int | None]] = []
        #: The jobs whose fault this pass is the pass's: no other job went through its
        #: step in the streak (`_keep_fault`).
        self.on_pass: set[int] = set()
        #: The error a store that can't be used raised in this pass: the later steps are
        #: passed over, the telling with them.
        self.store_down: BaseException | None = None

    # -- the guard -----------------------------------------------------------------------

    def _guarded(self, act: str | None, job: queue_store.Job | int,
                 call: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run `call(*args, **kwargs)`, a read or act on `job` (the job, or its `seq`),
        inside act `act` (`_act`; None for none of its own), and give its answer. The
        call says where each act is finished (`_finished`): nothing counts by itself. An
        error the store can't be used by (`store_unusable`) rolls back and is raised: it
        ends the walk. Any other error rolls back an open transaction, reads the job
        again from the store, keeps the fault on that job under the name of the innermost
        act it was raised in (in none, it is the pass's), and gives the `Fault`: a job the
        store now says launches or runs, from waiting, is counted on its lane and its
        place, so it is never started twice and its lane is not given away."""
        seq = job if isinstance(job, int) else job.seq
        was = None if isinstance(job, int) else job.state
        try:
            if act is None:
                return call(*args, **kwargs)
            with self._act(act, seq):
                return call(*args, **kwargs)
        except UnfencedTest:
            raise
        except Exception as exc:
            if self.conn.in_transaction:
                self.conn.rollback()
            tagged = self.raised_in is not None and self.raised_in[0] is exc
            name = self.raised_in[1] if tagged and self.raised_in is not None else None
            if store_unusable(exc):
                if self.store_down is None:
                    self._pass_fault(name or self.where, exc)
                    self.store_down = exc
                raise
            fault = Fault(name or self.where, seq, _words(exc) or type(exc).__name__,
                          queue_store.get(self.conn, seq), in_act=name is not None)
            self._faulted(fault, was)
            return fault

    @contextmanager
    def _act(self, name: str | None, job: queue_store.Job | int) -> Iterator[None]:
        """Do one act (`ACTS`, by its name: `room a1`) on `job`, or with `name` None a
        part in no act: an error raised in it and not in an act inside it takes this
        name (`_guarded`). A job goes through the act only where the code says it is
        finished (`_finished`)."""
        if name is not None:
            act_of(name)
        seq = job if isinstance(job, int) else job.seq
        self.open_acts.append((name, seq))
        try:
            yield
        except Exception as exc:
            if self.raised_in is None or self.raised_in[0] is not exc:
                self.raised_in = (exc, name)
            raise
        finally:
            self.open_acts.pop()

    def _finished(self, name: str, job: queue_store.Job | int) -> None:
        """Count `job` through act `name`, open on it now (`_act`), at the point where
        that act's part is finished."""
        seq = job if isinstance(job, int) else job.seq
        if (name, seq) not in self.open_acts:
            raise ValueError(f"act {name} is not open on job {seq}")
        self.through.setdefault(name, set()).add(seq)

    def _no_act(self, job: queue_store.Job | int) -> AbstractContextManager[None]:
        """A part of the work on `job` that is in no act: a fault in it is the pass's."""
        return self._act(None, job)

    def _faulted(self, fault: Fault, was: str | None) -> None:
        """Keep `fault` as its job's first in this pass, say it, and count a job that
        holds a lane or a place now that it did not hold before the step."""
        if fault.seq not in self.faults:
            self.noted.append((fault.step, fault.words, fault.seq))
        self.faults.setdefault(fault.seq, fault)
        now = fault.job
        name = now.job_id if now is not None else f"job {fault.seq}"
        self.lines.append(f"{name}: fault at {fault.step}: {fault.words}")
        self.data.setdefault("faults", []).append(
            {"job": name, "step": fault.step, "words": fault.words})
        if now is None or now.state not in ("launching", "running") \
                or was not in queue_store.PICKABLE:
            return
        if now.place:
            self.held_places[now.place] = now.job_id
        if now.is_command and self.caps is not None:
            self.counts = counting.counts(self.conn, self.caps)
        elif now.entry and not now.is_command and self.running is not None:
            self.running[now.entry] = self.running.get(now.entry, 0) + 1

    def _step(self, step: str, call: Callable[[], Any]) -> Any:
        """Run `call()`, a step of `PASS_STEPS` that belongs to no job, and give its
        answer, or `_FAILED` when it raised: the fault fails the pass, the transaction is
        rolled back, and the later steps still run. Once the store can't be used
        (`store_unusable`, here or in a job's guard) every later step is passed over."""
        if self.store_down is not None:
            return _FAILED
        where, self.where = self.where, step
        try:
            return call()
        except UnfencedTest:
            raise
        except Exception as exc:
            if self.conn.in_transaction:
                self.conn.rollback()
            if exc is not self.store_down:
                self._pass_fault(step, exc)
                if store_unusable(exc):
                    self.store_down = exc
            return _FAILED
        finally:
            self.where = where

    def _pass_fault(self, step: str, exc: BaseException) -> None:
        """Keep and say a fault of the pass at `step`."""
        words = _words(exc) or type(exc).__name__
        self.noted.append((step, words, None))
        self.lines.append(f"fault at {step}: {words}")
        self.data.setdefault("faults", []).append({"job": None, "step": step,
                                                   "words": words})

    def _each_base(self, seq: int | None, call: Callable[..., Any], *args: Any,
                   act: str | None = "base build") -> Any:
        """`call(*args)` for one build or one ask of `forkbase.Bases`, through the guard
        in act `act` on its base job `seq`, else as a step of its own: None when it
        broke. A build goes through `base build` once it was read as ended."""
        if seq is None:
            found = self._step("base", lambda: call(*args))
            return None if found is _FAILED else found

        def read(*given: Any) -> Any:
            found = call(*given)
            if act is not None and found is not None:
                # `_reconcile_one` read the ended build (None while its job runs).
                self._finished(act, seq)
            return found

        found = self._guarded(act, seq, read, *args)
        return None if isinstance(found, Fault) else found

    def _failure(self) -> tuple[str, str] | None:
        """The step and words of this pass's first fault that is the pass's, or None when
        the pass did not fail. A fault is the pass's at a step of no job, at a store that
        can't be used, and for a job's raised in no act; and since a job's is its own only
        when another job finished the same act in the streak and the job is the only one
        at that act (`_keep_fault`), for one with no other job through its act, or with
        another job that faulted there in this pass or is put aside for it. For a job's,
        the words end with the jobs whose fault this pass is the pass's at that step, by
        id: three at most, then how many more."""
        for step, words, seq in self.noted:
            if seq is None:
                return step, words
            if seq in self.on_pass:
                return step, f"{words} ({self._faulted_there(step)})"
        return None

    def _faulted_there(self, step: str) -> str:
        """The jobs whose fault this pass is the pass's at `step`, by id, in the order
        they faulted: `job a`, `jobs a, b, c and 2 more`."""
        ids = [self._name_of(seq) for at, _, seq in self.noted
               if seq is not None and at == step and seq in self.on_pass]
        named = ", ".join(ids[:3]) + (f" and {len(ids) - 3} more" if len(ids) > 3 else "")
        return f"job {named}" if len(ids) == 1 else f"jobs {named}"

    def _name_of(self, seq: int) -> str:
        """The id of the job of this pass's fault `seq`, or `job <seq>` once it is gone."""
        fault = self.faults.get(seq)
        return fault.job.job_id if fault is not None and fault.job is not None \
            else f"job {seq}"

    def _running(self) -> dict[str, int]:
        """The pick's jobs on each entry (empty outside the pick)."""
        if self.running is None:
            self.running = {}
        return self.running

    def _held(self, job: queue_store.Job, held_places: Mapping[str, str]) -> list[str]:
        """`_holds` of `job` through the guard, for each of its callers (the walk,
        `_displace`, `share.Share`): a job whose `holds` faulted in this pass reads as held
        by `FAULT` at every caller, and so does one whose fault was in an act inside it
        (`HOLDS_ACTS`)."""
        if job.seq in self.faults and self.faults[job.seq].step in HOLDS_ACTS:
            return [FAULT]
        found = self._guarded("holds", job, self._holds, job, held_places)
        return [FAULT] if isinstance(found, Fault) else found

    def _tell_guarded(self, seq: int, call: Callable[..., bool], *args: Any) -> Any:
        """`call(*args)`, the telling of one notice of job `seq`, through the guard in act
        `notice`: through it once the notice is told."""

        def tell() -> bool:
            told = call(*args)
            if told is True:
                self._finished("notice", seq)
            return told

        return self._guarded("notice", seq, tell)

    def _keep_faults(self, earlier: frozenset[int] = frozenset()) -> list[int]:
        """Keep this pass's faults on their jobs' `queue_store.FAULTS` keys, remove the
        key of a job this pass took through its act, and put aside or tell each job at
        its `FAULT_PASSES`th fault in a row at an act another job finished in the
        streak, when it is the only job at that act (`_keep_fault`). Returns the jobs
        it wrote notices for. Skips faults already kept in the locked pass."""
        seqs = set(self.faults).union(*self.through.values()) - earlier
        claims = self._claims() if seqs & self.faults.keys() else {}
        noticed: list[int] = []
        for seq in sorted(seqs):
            fault = self.faults.get(seq)
            if fault is not None:
                if self._keep_fault(fault, claims):
                    noticed.append(seq)
                continue
            job = queue_store.get(self.conn, seq)
            kept = job.settings.get(queue_store.FAULTS) if job is not None else None
            if isinstance(kept, Mapping) and seq in self.through.get(str(kept.get("step")),
                                                                     ()):
                queue_store.update(self.conn, seq, settings=lambda now: {
                    k: v for k, v in now.items() if k != queue_store.FAULTS})
        return noticed

    def _claims(self) -> dict[str, set[int]]:
        """The jobs put aside already for a fault, by the act it was at: each `held` job
        whose reason starts `put aside: ` and whose `FAULTS` key's `step` is that act.
        `queue release` and removing the job end its claim."""
        out: dict[str, set[int]] = {}
        for job in queue_store.jobs(self.conn, ("held",)):
            kept = job.settings.get(queue_store.FAULTS)
            if (job.reason or "").startswith(f"{queue_store.PUT_ASIDE}: ") \
                    and isinstance(kept, Mapping) and kept.get("step"):
                out.setdefault(str(kept["step"]), set()).add(job.seq)
        return out

    def _keep_fault(self, fault: Fault, claims: Mapping[str, set[int]]) -> bool:
        """Count `fault` on its job's `FAULTS` key, and at the `FAULT_PASSES`th pass in
        a row at its act, with another job through that act in the streak, put a
        waiting or continuing job aside (held, as `queue hold` holds it, reason
        `put aside: <words>`, one notice that needs a lead with the release command) or
        tell a job whose run may be alive, or an ended one, once in the streak. A job's
        own fault at an act is no other job through it. It is put aside or told only as
        the only job at that act (the act's full name): with another job that faulted
        there in this pass, or one put aside already for a fault there (`claims`), the
        fault is the pass's for each job that faulted there, and each keeps its state
        and goes on counting on its key, to be blamed in the pass where it is alone there.
        A job gone, or held when it is read again, is left as it is; a fault raised in
        no act, or a held job's with no other job through its act, is the pass's. True
        when it wrote a notice."""
        job = queue_store.get(self.conn, fault.seq)
        if job is None:
            return False
        others = any(seq != fault.seq and (seq not in self.faults
                                           or self.faults[seq].step != fault.step)
                     for seq in self.through.get(fault.step, ()))
        if not fault.in_act or job.state == "held" and not others:
            # Raised in no act, or held with no other job through its act: the pass's.
            self.on_pass.add(job.seq)
            return False
        if job.state == "held":
            return False
        kept = job.settings.get(queue_store.FAULTS)
        if isinstance(kept, Mapping) and kept.get("step") == fault.step:
            try:
                passes = int(kept.get("passes") or 0) + 1
            except (TypeError, ValueError):
                passes = 1
            since = str(kept.get("since") or store.stamp(self.at))
            others = others or kept.get("others_through") is True
        else:
            passes, since = 1, store.stamp(self.at)
        record = {"step": fault.step, "passes": passes, "since": since,
                  "words": fault.words, "others_through": others}
        # The only job at its act: no other faulted there in this pass, none is put
        # aside for a fault there.
        alone = not (claims.get(fault.step, set()) - {fault.seq}) and not any(
            seq != fault.seq and other.in_act and other.step == fault.step
            for seq, other in self.faults.items())
        if not others or not alone:
            self.on_pass.add(job.seq)

        def keep(now: Mapping[str, Any]) -> dict[str, Any]:
            return {**now, queue_store.FAULTS: record}

        key = f"{job.seq}:{since}"  # noqa: MX7 -- a notice key
        if passes < FAULT_PASSES or not others or not alone:
            queue_store.update(self.conn, job.seq, expect=(job.state,), settings=keep)
            return False
        if job.state in queue_store.PICKABLE:
            why = f"{queue_store.PUT_ASIDE}: {fault.words}"
            hold_number = 1 + sum(event.kind == "held"
                                  for event in queue_store.events(self.conn, job.seq))
            text = (f"queue: {job.chain}: {job.job_id} put aside after {passes} passes in "
                    f"a row that fault at {fault.step}, while other jobs went on past it: "
                    f"{fault.words}. Jobs after it wait. Once it is fixed, moxi launcher "
                    f"queue release {job.job_id} lets it go back to {job.state}.")
            new = queue_store.update(
                self.conn, job.seq, expect=queue_store.PICKABLE, state="held", reason=why,
                at=store.stamp(self.at),
                settings=lambda now: {**keep(now), "held_from": job.state},
                events=[queue_store.NewEvent("held", {"reason": why, "from": job.state,
                                                       "hold": hold_number,
                                                       "fault": fault.step}),
                        *notices(self.conn, job, text, f"put-aside:{key}",
                                 needs=queue_store.NEEDS_LEAD)])
            if new is not None:
                self.lines.append(f"{job.job_id}: put aside: {fault.words}")
            return new is not None
        text = (f"queue: {job.chain}: {job.job_id} is {job.state} and faults at "
                f"{fault.step} {passes} passes in a row, while other jobs went on past "
                f"it: {fault.words}. "
                + ("Its run may be alive, so it keeps its state; "
                   if job.state in ("launching", "running") else "")
                + "each pass tries it again.")
        new = queue_store.update(
            self.conn, job.seq, expect=(job.state,), settings=keep,
            events=notices(self.conn, job, text, f"fault:{key}",
                           needs=queue_store.NEEDS_LEAD))
        return new is not None

    # -- steps ---------------------------------------------------------------------------

    def run(self) -> Ticked:
        """One pass: each step that belongs to no job through `_step`, each read or act on
        one job inside it through `_guarded`."""
        enabled = _get(self.settings, "queue.enabled", default=False) is True
        if self._step("rotation", self._load_rotation) is _FAILED:
            # As with a presets.toml that can't be read: no entry has work.
            self.found, self.entries, self.entries_read, self.refused = None, [], False, {}
        self._step("scopes", lambda: self.lines.extend(jobcap.reap_scopes()))
        self._step("reap", lambda: self._reaps(enabled=enabled))
        self._step("marks", lambda: self.lines.extend(counting.sweep_marks(self.conn)))
        self._step("checks", self._checks)
        self._step("results", self._results)
        driven = self._step("drives", self._drives)
        self._step("reminders", self._hold_reminders)
        self._step("sweep", self._sweep)
        self._step("pull", lambda: self.lines.extend(round_pull.pull(
            self.conn, self.rounds_api, env=self.env, levels=self._level_reader())))
        if driven is not _FAILED:
            self._step("release", lambda: self.lines.extend(round_drive.release(
                self.conn, driven, self.drive_api, at=store.stamp(self.at))))
        self.data["enabled"] = enabled
        if enabled:
            self._step("pick", self._pick)
            self._step("wrap-up", self._wrap_ups)
        self._step("allow", self._allow_answers)
        self._step("faults", self._keep_faults)
        if not enabled:
            self.lines.append("the queue is off (queue.enabled): nothing launched")
            return self._done()
        self._step("room", self._write_room)
        return self._done()

    def _reaps(self, *, enabled: bool) -> None:
        """Reap each launching or running job, through the guard at `reap`."""
        for job in queue_store.jobs(self.conn, ("launching", "running")):
            self._guarded("reap", job, self._reap, job, enabled=enabled)

    def _sweep(self) -> None:
        """Sweep ended jobs older than `queue.keep_days`, and their hand-off folders."""
        keep = _clamp(_get(self.settings, "queue.keep_days", 90), KEEP_DAYS, 90)
        gone = queue_store.sweep(self.conn, keep, at=store.stamp(self.at))
        if gone.get("queue_jobs"):
            self.lines.append(f"swept {gone['queue_jobs']} ended job(s)")
            sweep_handoffs(self.conn, env=self.env)

    def deliver(self, before: Mapping[str, Any] | None,
                stamped: Mapping[str, Any] | None) -> Ticked:
        """Send with the queue unlocked. Fold notice faults only while this pass
        still has the latest stamp, so a slow sender can't overwrite a newer pass."""
        from . import allow

        earlier = frozenset(self.faults)
        noted_before = len(self.noted)
        self.through.clear()
        self.teller = _teller(self.teller)
        self._step("allow", lambda: self.lines.extend(allow.tell_at_tick(
            self.conn, self.teller)))
        self._step("notice", self._tell)
        if not self.through and len(self.noted) == noted_before:
            return self._done()
        noticed: list[int] = []
        try:
            with _stamp_lock(self.env):
                current = read_stamp(self.env)
                if current == stamped:
                    if self.store_down is None:
                        def keep() -> list[int]:
                            with store.writing(self.conn):
                                return self._keep_faults(earlier)

                        kept = self._step("faults", keep)
                        if kept is not _FAILED:
                            noticed = kept
                    done = self._done()
                    if stamped is not None and any(
                            stamped.get(key) != (done.data.get("fault") or {}).get(key)
                            for key in ("step", "words")):
                        write_stamp(done, env=self.env, before=before,
                                    stamped_at=str(stamped["at"]))
        except (OSError, files.LockTimeout):
            pass
        for seq in noticed:
            self.data["told"] += tell_notices(self.conn, self.teller, retry=False,
                                              seq=seq, guard=self._tell_guarded)
        return self._done()

    def _tell(self) -> None:
        """Tell the notices not yet told, each through the guard at `notice`."""
        self.data["told"] = tell_notices(self.conn, self.teller,
                                         guard=self._tell_guarded)

    def _allow_answers(self) -> None:
        """Read the answer to every request the allow list holds asked (`allow`): a
        launch's while the list is on, a change's always; the declarer of each answer is
        told once. Nothing here stops the tick."""
        from . import allow

        self.lines += allow.read_at_tick(self.conn, found=self.settings,
                                         at=self.at)

    def _done(self) -> Ticked:
        """What the pass did. A failed pass (`_failure`) is `raised`, with its first
        fault's step and words, and says so; it exits 0 while `watch.queue_stop` is on,
        since the watch then tells it, and 1 while it is off."""
        failed = self._failure()
        if failed is None:
            return Ticked(tuple(self.lines) or ("nothing to do",),
                          {**self.data, "outcome": "ticked"})
        step, words = failed
        launched = len(self.data["launched"])
        line = f"this tick failed at {step}: {words}" + (
            f"; it still launched {launched} job(s)" if launched else "")
        data = {**self.data, "outcome": "raised", "fault": {"step": step, "words": words}}
        told = _get(self.settings, "watch.queue_stop", default=True) is True
        return Ticked((*self.lines, line), data,
                      exit_code=codes.OK if told else codes.ERROR)

    def _load_rotation(self) -> None:
        there = presets.path(self.env).is_file()
        try:
            self.found = presets.read(env=self.env)
        except (ConfigError, OSError) as exc:
            self.lines.append(f"presets.toml can't be read, so no entry has work: {exc}")
            self.found, self.entries = None, []
            return
        self.entries_read = there
        self.entries = rotation.entries(self.found)
        checker = room.rule_checker(self.usage_api)
        account_checker = usage_client.account_checker(self.usage_api, env=self.env)
        if self.usage_api is not None:
            usage_client.record_state_home(self.usage_api, env=self.env)
        for item in self.entries:
            problems = rotation.check_entry(item, self.found, check_rule=checker,
                                            check_account=account_checker, env=self.env)
            self.refused[item.name] = [p.problem for p in problems
                                       if p.level == presets.ERROR]
            for problem in problems:
                if problem.code == UNDER_RUN_LIMIT and item.in_rotation:
                    self.lines.append(f"rotation entry {item.name}: {problem.problem}; a "
                                      "job that sets no --wall-clock-s, --run-limit-s or "
                                      "--preset of its own is passed over on it")
                elif problem.code == WRAP_UNREACHABLE and item.in_rotation:
                    self.lines.append(f"rotation entry {item.name}: {problem.problem}")

    def _usable(self) -> list[rotation.Entry]:
        """The entries in rotation that their checks don't refuse, in rotation order."""
        return [e for e in self.entries if e.in_rotation and not self.refused.get(e.name)]

    # -- reap ----------------------------------------------------------------------------

    def _reap(self, job: queue_store.Job, *, enabled: bool = True) -> None:
        """Reap launching or running `job`, in act `reap`: read its run's row and end,
        then settle it once its run has ended (act `settle`). A job found `launching`
        with no launch row is launched again (in act `start <harness>` or `command`, as
        the pick starts one), or waits; a job whose launch row failed is failed. Neither
        goes through `reap`, and a write that only some jobs make is in no act."""
        run = job.last_run or {}
        request_id = run.get("request_id") or job.request_id
        run_entry = next((e for e in self.entries
                          if e.name == (run.get("entry") or job.entry)), None)
        entry_limit = run_entry.limit if run_entry is not None else None
        row = store.get(self.conn, request_id) if request_id else None
        if row is None and job.state == "launching" and request_id:
            self._launch_again(job, request_id, enabled=enabled)
            return
        if row is None:
            if self._settles_later(job):
                return
            with self._act("settle", job):
                new = settle(self.conn, job, None, {"lost": True}, room_api=self.room_api,
                             env=self.env, at=self.at, limit=entry_limit,
                             result_api=self._result_reader(),
                             on_git_timed_out=partial(self._met_silent_settle, job))
                self._finished("settle", job)
            self._settled(new)
            return
        if row.state == "failed":
            with self._no_act(job):
                self._failed_row(job, row, request_id)
            return
        with self._no_act(job):
            if job.state == "launching":
                job = queue_store.update(self.conn, job.seq, expect=("launching",),
                                         state="running") or job
            _learn_opencode_run_session(self.conn, row, env=self.env)
        row = store.get(self.conn, request_id) or row
        end = end_of(self.conn, row)
        self._finished("reap", job)
        with self._no_act(job):
            if end is None:
                jobcap.keep_peak(self.conn, row)
            bound = end is None and waiter.past_bound(row) and not waiter_alive(row)
        if end is None and not bound:
            return
        with self._act("settle", job):
            if end is None:
                end = end_at_bound(self.conn, row)
            if end is not None and end.get("lost") and _bound_scope(row):
                # Its scope ended with its waiter: the binder, or the reaper behind it.
                end = {**end, "cause": jobcap.WAITER_GONE}
            if end is None or self._settles_later(job):
                # Its end is written: the next tick settles it.
                return
            new = settle(self.conn, job, row, end, room_api=self.room_api, env=self.env,
                         at=self.at, limit=entry_limit, result_api=self._result_reader(),
                         on_git_timed_out=partial(self._met_silent_settle, job))
            self._finished("settle", job)
        self._settled(new)

    def _met_silent_git(self, met_at: str) -> None:
        """Keep that git ran out of time at a settle (`end`, which holds back the most) or
        a start (`start`) of this tick."""
        if self.git_silent != "end":
            self.git_silent = met_at

    def _met_silent_settle(self, job: queue_store.Job) -> None:
        """Keep that git ran out of time at `job`'s settle, unless its settle faulted in
        the last pass too: one that faults at every pass would hold back every other
        ended job for good, and with no other through the act it would never be told."""
        kept = job.settings.get(queue_store.FAULTS)
        if not (isinstance(kept, Mapping) and kept.get("step") == "settle"):
            self._met_silent_git("end")

    def _settles_later(self, job: queue_store.Job) -> bool:
        """Whether `job`'s ended run is settled at the next tick, not this one: a settle
        in this tick met a git that ran out of time."""
        if self.git_silent != "end":
            return False
        self.lines.append(f"{job.job_id}: settled at the next tick, after a git that gave "
                          "no answer")
        return True

    def _launch_again(self, job: queue_store.Job, request_id: str, *,
                      enabled: bool) -> None:
        """Launch `job`, found `launching` with no launch row, again with its request id
        (in act `command` or `start <harness>`), or keep why it waits; in no act of the
        reap, which it never goes through."""
        run = job.last_run or {}
        with self._no_act(job):
            if not enabled:
                # A tick with the switch off launches nothing: the first tick with it on
                # launches again with the same request id.
                self.lines.append(f"{job.job_id}: launching again once the queue is on")
                return
            if job.is_command:
                # A start, not a reap: guarded as the pick guards one.
                self._guarded("command", job, self._start_again, job, None, request_id)
                return
            item = next((e for e in self.entries if e.name == run.get("entry")), None)
            if job.settings.get("base") and not self.entries_read:
                self.lines.append(f"{job.job_id}: launching again once presets.toml can "
                                  "be read")
                return
            if job.settings.get("base") and item is None:
                self._unaccepted(job, f"no-entry-accepts {job.work}")
                return
            if item is None:
                self._fail(job, "entry-gone", f"its entry {run.get('entry')} is no longer "
                           "in presets.toml", expect=("launching",), never_started=True)
                return
            if job.settings.get("base"):
                # Not before the displacement pass, which may end it unstarted.
                self.relaunch.append((job, item, request_id))
                return
            self._guarded(f"start {item.harness}", job, self._start_again, job, item,
                          request_id)

    def _failed_row(self, job: queue_store.Job, row: Any, request_id: str) -> None:
        """Fail `job`, whose launch row failed."""
        if job.is_command:
            self._end_command_tree(row)
            self._fail_command(job, row.reason or "spawn-failed",
                               f"its command could not be started: "
                               f"{row.reason or 'spawn-failed'}",
                               expect=("launching", "running"), request_id=request_id)
        else:
            self._fail(job, row.reason or "failed",
                       _launch_failed_words(self.conn, request_id, row.reason),
                       expect=("launching", "running"), request_id=request_id)

    def _result_reader(self) -> Any:
        """rounds' read API at `step_result.ROUNDS_INTERFACE`, looked up once a tick."""
        if self.result_api is ...:
            self.result_api = step_result.rounds_api()
        return self.result_api

    def _results(self) -> None:
        """Read whether the runs of the jobs not ended have their step's result recorded,
        and end each that has (`step_result`)."""
        if not any(step_result.readable(job) for job in
                   queue_store.jobs(self.conn, step_result.FOLLOWED)):
            return
        self.lines += step_result.follow(self.conn, self._result_reader(), at=self.at,
                                         env=self.env)

    def _checks(self) -> None:
        """Read, for each ended job that owes it (`queue_store.CHECK_OWED`), whether its
        stage's check follows it (`queued_check`); a job whose last reading failed less
        than `queued_check.READ_EVERY_S` ago is passed over."""
        owed = queue_store.owed_checks(self.conn)
        if not owed:
            return
        if self.check_api is ...:
            self.check_api = queued_check.rounds_api()
        for job in owed:
            line = self._guarded("check", job, queued_check.follow, self.conn, job,
                                 self.check_api, at=self.at,
                                 on_written=lambda job=job: self._finished("check", job))
            if line and not isinstance(line, Fault):
                self.lines.append(line)

    def _drives(self) -> list[round_drive.Owed]:
        """Hand rounds each owed drive and the sweep (`round_drive.drive`): the jobs whose
        end the tick releases after its pull."""
        why = None
        if self.drive_api is ...:
            self.drive_api, why = round_drive.rounds_api()
        return round_drive.drive(self.conn, self.drive_api, why, env=self.env,
                                 at=store.stamp(self.at))

    def _settled(self, job: queue_store.Job | None) -> None:
        if job is None:
            return
        self.lines.append(f"{job.job_id}: {job.state}"
                          + (f" ({job.reason})" if job.reason else ""))
        self.data["settled"].append({"job": job.job_id, "state": job.state,
                                     "reason": job.reason})

    def _fail(self, job: queue_store.Job, code: str, words: str, *,
              expect: Sequence[str], request_id: str | None = None,
              never_started: bool = False) -> None:
        """Fail `job` with `code` and `words`. With `never_started`, the job's last run
        ended at its launch before its harness started, and is marked so
        (`queue_store.NEVER_STARTED`): it began no agent session."""
        text = (f"queue: {job.chain}: {job.job_id} failed ({code}: {words}). "
                f"{_held_behind_words(self.conn, job)}"
                + (f" Run log: {_run_log(request_id, self.env)}." if request_id else ""))
        new = queue_store.update(
            self.conn, job.seq, expect=expect, state="failed", reason=code,
            **({"runs": _never_started} if never_started else {}),
            events=[queue_store.NewEvent("ended", {"state": "failed", "cause": code,
                                                   "words": words}),
                    *notices(self.conn, job, text, f"failed:{job.seq}",
                             needs=notice_needs.refused(job), behind=True)])
        self._settled(new)

    def _fail_command(self, job: queue_store.Job, code: str, words: str, *,
                      expect: Sequence[str], request_id: str | None = None) -> None:
        shown = queue.command_line(job.command[:3])
        log = _run_log(request_id, self.env) if request_id else "-"
        text = (f"queue: {job.chain}: {job.job_id} command {shown} failed ({code}: "
                f"{words}). {_held_behind_words(self.conn, job)} Run log: {log}.")
        new = queue_store.update(
            self.conn, job.seq, expect=expect, state="failed", reason=code,
            events=[queue_store.NewEvent("ended", {"state": "failed", "cause": code,
                                                   "words": words,
                                                   "request_id": request_id}),
                    *notices(self.conn, job, text, f"failed:{job.seq}",
                             needs=notice_needs.refused(job), behind=True)])
        self._settled(new)

    # -- pick ----------------------------------------------------------------------------

    def _pick(self) -> None:
        running: dict[str, int] = {}
        caps = counting.caps(self.settings)
        found = counting.counts(self.conn, caps)
        held_places: dict[str, str] = {}
        for job in queue_store.jobs(self.conn, queue_store.HOLDING):
            if job.state in ("launching", "running") and job.entry and not job.is_command:
                running[job.entry] = running.get(job.entry, 0) + 1
            if job.place:
                held_places[job.place] = job.job_id
        self.held_places = held_places
        self.running, self.counts, self.caps = running, found, caps
        from . import forkbase

        bases = forkbase.Bases(self)
        if self.entries_read:
            bases.reconcile(each=self._each_base)
        order = self._by_level(queue_store.jobs(self.conn, queue_store.PICKABLE))
        sharing = self.share = share.Share(
            [*order, *queue_store.jobs(self.conn, ("launching", "running"))],
            levels=self._level_reader().place(order),
            is_held=lambda one: bool(self._held(one, held_places)))
        self._displace(order, running, held_places)
        for job, item, request_id in self.relaunch:
            self._guarded(f"start {item.harness}", job, self._relaunch, job, item,
                          request_id)
        stalled: list[tuple[queue_store.Job, list[str]]] = []
        for job in sharing.walk(order):
            if self.git_silent == "end" or self.git_silent and not job.is_command:
                # One silent git for each hold of the lock: the next tick picks on.
                continue
            if job.settings.get("base") or job.seq in self.faults:
                continue
            holds = self._held(job, held_places)
            if holds:
                sharing.note_held(job)
                if holds != [FAULT]:
                    self._guarded(None, job, self._held_waits, job, holds, stalled)
                continue
            if job.is_command:
                self._guarded("command", job, self._pick_command, job, stalled)
                continue
            walked = self._guarded("walk", job, self._walk_one, job, stalled)
            if walked is None or isinstance(walked, Fault):
                continue
            job, item = walked
            self._guarded(f"start {item.harness}", job, self._pick_start, job, item, bases,
                          stalled)
        self._stalls(stalled)
        self._base_pass(bases, running, held_places)

    def _relaunch(self, job: queue_store.Job, item: rotation.Entry,
                  request_id: str) -> queue_store.Job | None:
        """Launch base job `job`, found `launching` with no launch row, again with its
        request id, unless the displacement pass ended it."""
        now = queue_store.get(self.conn, job.seq)
        if now is not None and now.state == "launching":
            return self._start_again(now, item, request_id)
        return None

    def _start_again(self, job: queue_store.Job, item: rotation.Entry | None,
                     request_id: str) -> queue_store.Job | None:
        """Launch `job`, found `launching` with no launch row, again with its request id
        once the memory gate admits it: an agent job on `item`, a command job (`item`
        None) on the command lane. The gate's admission is freed when the start raises.
        Through its act (`start <harness>` or `command`) once it launched."""
        admission = self._admit(job)
        if admission is None:
            return None
        self.lines.append(f"{job.job_id}: launching "
                          + ("command " if item is None else "")
                          + "again with its request id")
        try:
            started = (self._start_command(job, request_id=request_id) if item is None
                       else self._start(job, item, request_id=request_id))
        except BaseException:
            self._admitted(admission, None)
            raise
        started = self._admitted(admission, started)
        self._launched(started, "command" if item is None else f"start {item.harness}")
        return started

    def _launched(self, job: queue_store.Job | None, act: str) -> None:
        """Count `job` through act `act` (`start <harness>` or `command`) when its start
        launched it: only a launch finishes a start."""
        if job is not None and job.state in ("launching", "running"):
            self._finished(act, job)

    def _held_waits(self, job: queue_store.Job, holds: list[str],
                    stalled: list[tuple[queue_store.Job, list[str]]]) -> None:
        """Keep why held `job` waits, for its stall: no walk, and in no act."""
        stalled.append((self._waits(job, holds), holds))

    def _walk_one(self, job: queue_store.Job,
                  stalled: list[tuple[queue_store.Job, list[str]]]
                  ) -> tuple[queue_store.Job, rotation.Entry] | None:
        """The walk of agent job `job` in the pick: the job and the entry it goes on to
        start on, or None when it found none (its wait kept) or found one but is walked
        again for `share`. Only a job that came out with an entry is through `walk`."""
        reasons, item, job = self._walk(job, self._running(), ask_tier=True,
                                        shared=True)
        if item is not None:
            self._finished("walk", job)
        if self.share.walked(job, reasons, lane=item, to_start=item is not None):
            return None
        if item is None:
            stalled.append((self._waits(job, reasons), reasons))
            return None
        return job, item

    def _pick_start(self, job: queue_store.Job, item: rotation.Entry, bases: Any,
                    stalled: list[tuple[queue_store.Job, list[str]]]
                    ) -> queue_store.Job | None:
        """Start agent job `job` on `item` in the pick, once the memory gate admits it:
        forking a base where the entry's table decides so (act `fork base <entry>`), and
        counted on its lane; through `start <harness>` once it launched."""
        decided = self._decide(bases, job, item)
        admission = self._admit(job)
        if admission is None:
            stalled.append(self.gate_held)
            return None
        try:
            started = self._start(
                job, item,
                fork=decided.base if decided is not None and decided.kind == "fork" else None,
                fresh_because=decided.why if decided is not None else ())
        except BaseException:
            self._admitted(admission, None)
            raise
        started = self._admitted(admission, started)
        self._launched(started, f"start {item.harness}")
        self.share.note_started(started, item)
        self._started(started, item, self._running(), self.held_places)
        return started

    def _decide(self, bases: Any, job: queue_store.Job,
                item: rotation.Entry) -> Any:
        """`bases.decide` of `job` walked to `item`, in act `fork base <entry>`: through it
        once it read a table of the entry's and answered."""
        name = f"fork base {item.name}"
        with self._act(name, job):
            read: list[bool] = []
            decided = bases.decide(job, item, on_read=lambda: read.append(True))
            if read:
                self._finished(name, job)
        return decided

    def _pick_command(self, job: queue_store.Job,
                      stalled: list[tuple[queue_store.Job, list[str]]]
                      ) -> queue_store.Job | None:
        """Walk and start command job `job` in the pick, on the command lane; through
        `command` once it launched."""
        full = _count_full(job, self.counts, self.caps) or self.share.passes(job, None)
        if self.share.walked(job, [full] if full else [], to_start=not full):
            return None
        if full:
            stalled.append((self._waits(job, [full]), [full]))
            return None
        admission = self._admit(job)
        if admission is None:
            stalled.append(self.gate_held)
            return None
        try:
            started = self._start_command(job)
        except BaseException:
            self._admitted(admission, None)
            raise
        started = self._admitted(admission, started)
        self._launched(started, "command")
        self.share.note_started(started, None)
        if started is not None and started.state in ("launching", "running"):
            self.counts = counting.counts(self.conn, self.caps)
            if started.place:
                self.held_places[started.place] = started.job_id
        elif self.not_admitted is not None:
            stalled.append(self.not_admitted)
        return started

    def _level_reader(self) -> levels_read.Reader:
        """The pass's one read of the levels, from `rounds_api` when it offers them."""
        reader = getattr(self, "_levels", None)
        if reader is None:
            reader = self._levels = levels_read.Reader(self.rounds_api)
        return reader

    def _by_level(self, jobs: list[queue_store.Job]) -> list[queue_store.Job]:
        """`jobs` in walk order by their levels, without those the walk passes over: a
        parked job loses its stale wait words, and each cause of a level unread is
        written and told once."""
        reader = self._level_reader()
        levels = reader.place(jobs)
        order = []
        for job in queue_store.walk_order(jobs, levels):
            if levels[job.seq].walks:
                order.append(job)
            elif levels[job.seq].parked:
                self._parked(job)
        self._levels_unread(reader, [job for job in jobs if not levels[job.seq].read])
        return order

    def _parked(self, job: queue_store.Job) -> None:
        """Drop a parked job's stored reason and wait clocks, in one write with no
        event, so nothing stale is shown and its stall clock starts anew."""
        settings = {k: v for k, v in job.settings.items() if k not in WAIT_KEYS}
        if job.reason is None and len(settings) == len(job.settings):
            return
        queue_store.update(self.conn, job.seq, expect=(job.state,), reason=None,
                           settings=settings)

    def _levels_unread(self, reader: levels_read.Reader,
                       unread: list[queue_store.Job]) -> None:
        """Say each cause of a level unread that holds a job of the walk, and write and
        tell it once."""
        for cause in reader.unread.values():
            mine = [job for job in unread if cause.round_name is None
                    or (levels_read.tie(job) or ("",))[0] == cause.round_name]
            if not mine:
                continue
            if cause.round_name is None:
                text = (f"queue: rounds' urgency levels can't be read ({cause.kind}: "
                        f"{cause.words}); no job tied to a build is picked until they can "
                        "be.")
            else:
                text = (f"queue: the levels of {cause.round_name} can't be read "
                        f"({cause.kind}: {cause.words}); its jobs are not picked until "
                        "they can be, or until they are removed.")
            detail = {"cause": cause.key, "round": cause.round_name, "kind": cause.kind,
                      "words": cause.words, "jobs": [job.job_id for job in mine]}
            queue_store.levels_unread(self.conn, cause.key, detail, text,
                                      at=store.stamp(self.at))
            where = cause.round_name or "rounds' levels"
            self.lines.append(f"{len(mine)} job(s) not picked: {where} can't be read "
                              f"({cause.kind})")

    def _displace(self, order: Sequence[queue_store.Job], running: dict[str, int],
                  held_places: dict[str, str]) -> None:
        """End each launching or running base job an ordinary job of `order` needs: walked
        with every base job's lane and place taken out, and the jobs walked before it
        counted, the job would take an entry the bases fill, or a place one holds. Each
        ended base stops counting in `running` and `held_places` at once."""
        live = [j for j in queue_store.jobs(self.conn, ("launching", "running"))
                if j.settings.get("base") and j.entry]
        if not live:
            return
        free = dict(running)
        for base_job in live:
            free[base_job.entry] = free.get(base_job.entry, 1) - 1
        theirs = {base_job.place for base_job in live if base_job.place}
        places = {p: j for p, j in held_places.items() if p not in theirs}
        planned: dict[str, int] = {}
        for job in order:
            if not live:
                return
            if job.is_command or job.settings.get("base") or job.seq in self.faults \
                    or self._held(job, places):
                continue
            # A base ends only for a job its lane can take, so the tier is asked for here too.
            walked = self._guarded("walk", job, self._walk_to, job, free)
            if walked is None or isinstance(walked, Fault):
                continue
            _, item, job = walked
            taken = running.get(item.name, 0) + planned.get(item.name, 0)
            planned[item.name] = planned.get(item.name, 0) + 1
            free[item.name] = free.get(item.name, 0) + 1
            place = self._place_on(job, item)
            if place:
                places[place] = job.job_id
            ended = []
            if taken >= item.max_running:
                ended += [b for b in live if b.entry == item.name][:1]
            if place:
                ended += [b for b in live if b.place and b not in ended
                          and _overlap(place, b.place)]
            for base_job in ended:
                if self._guarded("displace", base_job, self._displace_one, base_job,
                                 job) is True:
                    live.remove(base_job)
                    running[base_job.entry] = running.get(base_job.entry, 1) - 1
                    if base_job.place:
                        held_places.pop(base_job.place, None)

    def _walk_to(self, job: queue_store.Job, running: Mapping[str, int]) -> Any:
        """`_walk` of `job` for the displacement pass, the tier asked too; None when it
        found no entry. Only a job that came out with one is through `walk`."""
        found = self._walk(job, running, ask_tier=True)
        if found[1] is None:
            return None
        self._finished("walk", job)
        return found

    def _place_on(self, job: queue_store.Job, item: rotation.Entry) -> str | None:
        """The place `job` would hold on `item`: its own, else that of the folder its
        request resolves to there; None when that can't be read."""
        place = job.place or job_place(job, env=self.env)
        if place:
            return place
        request = launch_request(job, item, f"probe-{uuid.uuid4()}", first=not job.runs,
                                 run_n=len(job.runs) + 1)
        try:
            resolved = presets.resolve(request, env=self.env, draw_name=False)
        except (catalog.Refused, ConfigError, ValueError):
            return None
        return held_place(str(resolved.values.get("cwd") or job.cwd),
                          job.settings.get("one_per") or "repo")

    def _displace_one(self, base_job: queue_store.Job,
                      job: queue_store.Job) -> bool:
        """End base job `base_job` for `job`: its build `displaced` and the job `removed`
        at once, `job` told, then its run ended, a failed end said on the tick's lines
        and never undone; through `displace` once it was ended. False when it had
        already ended."""
        from . import forkbase

        built = base_job.settings.get("base") or {}
        base = queue_store.get_base(self.conn, int(built["id"])) if built.get("id") else None
        if base is None:
            return False
        run = base_job.last_run or {}
        request_id = run.get("request_id") or base_job.request_id
        text = (f"queue: {job.chain}: fork base "
                f"{forkbase.base_name(base.entry, base.work, base.model)} run "
                f"{base_job.job_id} (request {request_id or '-'}) was ended so "
                f"{job.job_id} could take its lane; the base is built again when a lane "
                "is idle.")
        new = queue_store.displace(
            self.conn, base, base_job, why=f"displaced by {job.job_id}",
            events=[queue_store.NewEvent("removed", {"by": "queue",
                                                     "displaced_by": job.job_id}),
                    *notices(self.conn, job, text, f"displaced:{base.id}",
                             needs=queue_store.NEEDS_NOTHING)],
            at=store.stamp(self.at))
        if new is None:
            return False
        self.displaced.add(base.key)
        row = store.get(self.conn, request_id) if request_id else None
        how = (queue.end_launch(row, env=self.env) if row is not None
               else "cancelled before its harness started")
        self.lines.append(f"{base_job.job_id}: displaced by {job.job_id}; its run: {how}")
        if how.startswith(("failed", "not exited")):
            self.lines.append(f"{base_job.job_id}: base cleanup problem: its run may still "
                              f"run ({how}); its lane and place are released")
        self.data.setdefault("displaced", []).append(
            {"job": base_job.job_id, "by": job.job_id, "ended": how})
        self._finished("displace", base_job)
        return True

    def _base_pass(self, bases: Any, running: dict[str, int],
                   held_places: dict[str, str]) -> None:
        """After every other job, the base jobs: queue jobs like any other, each walked
        only on its own entry. A base counts against its entry while it launches or runs,
        or while it waits and this tick's read of the entries shows that entry accepts
        it; at most one counts per entry, the first in walk order. A waiting base the
        read shows no entry accepts ends (`no-entry-accepts <work>`), as does one its
        entry's wall-clock bound passes over (`row-refused <entry>: run_limit_s`), no
        failed build. A
        base is made only where no base counts for its entry, the entry has a free lane
        and this tick displaced none of that key; a waiting base starts only where it is
        the one that counts and the walk finds a lane, room and its place. A tick that
        did not read its entries ends, counts and makes none: its bases wait as ordinary
        jobs wait."""
        from . import forkbase

        counted: dict[str, int] = {}
        for job in queue_store.jobs(self.conn, ("launching", "running")):
            if job.settings.get("base") and job.entry:
                counted.setdefault(job.entry, job.seq)
        if self.entries_read:
            for job in self._waiting_bases():
                self._guarded("base entry", job, self._base_accepted, bases, job,
                              counted)

            def may(now: Any) -> bool:
                name = now.item.name
                if now.key in self.displaced or name in counted \
                        or running.get(name, 0) >= now.item.max_running:
                    return False
                counted[name] = 0
                return True

            for made, build in bases.make_demanded(may, each=self._each_base):
                counted[build.entry] = made.seq
                name = forkbase.base_name(build.entry, build.work, build.model)
                self.lines.append(f"made base job {made.job_id} for {name} "
                                  f"({build.cause})")
        for job in self._waiting_bases():
            if job.seq in self.faults:
                continue
            holds = self._held(job, held_places)
            if holds == [FAULT]:
                continue
            self._guarded(None, job, self._base_start, job, holds, counted, running,
                          held_places)

    def _base_accepted(self, bases: Any, job: queue_store.Job,
                       counted: dict[str, int]) -> None:
        """End waiting base job `job` when the read shows no entry accepts it, else count
        it against its entry when none counts there yet; through `base entry` once
        `bases.refusal` answered, and its end in no act."""
        why = bases.refusal(job)
        self._finished("base entry", job)
        if why is not None:
            with self._no_act(job):
                self._unaccepted(job, why)
        else:
            counted.setdefault(_base_entry(job), job.seq)

    def _base_start(self, job: queue_store.Job, holds: list[str], counted: dict[str, int],
                    running: dict[str, int], held_places: dict[str, str]
                    ) -> queue_store.Job | None:
        """Walk waiting base job `job` on its own entry (act `walk`) and start it there
        (act `start <harness>`), or keep why it waits, in no act: the acts any other
        job's walk and start are."""
        if holds:
            self._waits(job, holds)
            return None
        own = _base_entry(job)
        if counted.get(own, job.seq) != job.seq:
            self._waits(job, [f"entry-has-base {own}"])
            return None
        with self._act("walk", job):
            reasons, item, job = self._walk(job, running)
            if item is not None:
                self._finished("walk", job)
        if item is None:
            self._waits(job, reasons)
            return None
        with self._act(f"start {item.harness}", job):
            admission = self._admit(job)
            if admission is None:
                return None
            try:
                started = self._start(job, item)
            except BaseException:
                self._admitted(admission, None)
                raise
            started = self._admitted(admission, started)
            self._launched(started, f"start {item.harness}")
            self._started(started, item, running, held_places)
        return started

    def _waiting_bases(self) -> list[queue_store.Job]:
        bases = [job for job in queue_store.jobs(self.conn, ("waiting",))
                 if job.settings.get("base")]
        levels = self._level_reader().place(bases)
        return [job for job in queue_store.walk_order(bases, levels)
                if levels_read.walks(levels, job)]

    def _unaccepted(self, job: queue_store.Job, why: str) -> None:
        """End base job `job`, waiting or launching, which no entry accepts or its
        entry's wall-clock bound passes over: `removed` with `why`, its build `displaced`
        (no failed build, nothing asked again), and its asker told."""
        from . import forkbase

        built = job.settings.get("base") or {}
        base = queue_store.get_base(self.conn, int(built["id"])) if built.get("id") else None
        said = ("its entry's wall_clock_s is at or under the run limit its preset gives, "
                "so no run of it could start there; no base is asked for until that pair "
                "holds" if why.startswith("row-refused ")
                else "its entry no longer takes that work or keeps that table")
        name = (forkbase.base_name(base.entry, base.work, base.model) if base is not None
                else f"{built.get('entry') or job.entry}/{job.work}")
        text = (f"queue: {job.chain}: fork base {name} job {job.job_id} was ended before "
                f"it ran ({why}): {said}.")
        new = queue_store.end_unaccepted(
            self.conn, base, job, why=why,
            events=[queue_store.NewEvent("removed", {"by": "queue", "cause": why}),
                    *notices(self.conn, job, text, f"unaccepted:{job.seq}",
                             needs=queue_store.NEEDS_TENDER)],
            at=store.stamp(self.at))
        self._settled(new)

    def _wrap_ups(self) -> None:
        """Ask each running non-base job, once per run, to wrap up when its entry's rule
        answers `wrap` this tick (`wrapup.ask`)."""
        from . import wrapup

        for job in queue_store.jobs(self.conn, ("running",)):
            run = job.last_run or {}
            if job.is_command or job.settings.get("base") or not job.entry \
                    or run.get(wrapup.EVENT):
                continue
            self._guarded("wrap-up", job, self._wrap_up, job)

    def _wrap_up(self, job: queue_store.Job) -> None:
        """Ask running job `job` to wrap up when its entry's rule answers `wrap` (its
        room read in act `room <entry>`); through `wrap-up` once it was asked."""
        from . import wrapup

        item = next((e for e in self.entries if e.name == job.entry), None)
        if item is None or not (item.limit or {}).get("wrap_marks") \
                or self.refused.get(item.name):
            return
        with self._act(f"room {item.name}", job):
            answer = self._room(item, job)
            self._finished(f"room {item.name}", job)
        if not answer.wrap:
            return
        why = f"{item.name}'s wrap mark is over: {answer.why or answer.reason}"
        said = wrapup.ask(self.conn, job.request_id, why, lock=None)
        self._finished("wrap-up", job)
        asked = queue_store.find(self.conn, job.job_id)
        words = wrapup.warning(asked) if asked is not None else None
        self.lines.append(f"{job.job_id}: " + (words or f"asked to wrap up ({said})"))
        self.data.setdefault("wrapped", []).append({"job": job.job_id,
                                                    "outcome": said})

    def _started(self, started: queue_store.Job | None, item: rotation.Entry,
                 running: dict[str, int], held_places: dict[str, str]) -> None:
        """Count a job `_start` launched against its entry and its place."""
        if started is not None and started.state in ("launching", "running"):
            running[item.name] = running.get(item.name, 0) + 1
            if started.place:
                held_places[started.place] = started.job_id
            for key in tuple(self.answers):
                if key == item.name or key.startswith(item.name + ":"):
                    self.answers.pop(key, None)

    def _holds(self, job: queue_store.Job, held_places: Mapping[str, str]) -> list[str]:
        """What holds `job` before the walk, in act `holds` (`_held`). The reads only some
        jobs make are acts of their own inside it, each finished only by a job that made
        it: `after` (`_after`, a binding not yet released), `scope` (`_scope_left`, a
        lost last run) and `place` (a place read and checked). `holds` is finished at
        the end, by an agent job that made the entries' check."""
        out: list[str] = []
        with self._act("after", job):
            out += self._after(job)
        with self._act("scope", job):
            left = self._scope_left(job)
        if left:
            out.append(f"{SCOPE_LIVES} {left}")
        until = requeue.held_until(job, self.at)
        if until:
            out.append(until)
        with self._act("place", job):
            place = job.place or job_place(job, env=self.env)
            busy = _busy(place, job, held_places) if place else None
            if place:
                self._finished("place", job)
        if busy:
            out.append(f"folder-busy {busy}")
        if job.is_command:
            # A command job skips the entries' reads: it never finishes `holds`.
            return out
        harnesses = job.harnesses
        usable = self._usable()
        if harnesses and not any(e.harness in harnesses for e in usable):
            out.append("harness-not-in-rotation " + " ".join(harnesses))
        elif not any(e.takes(job.work) and (not harnesses or e.harness in harnesses)
                     for e in usable):
            out.append(f"no-entry-accepts {job.work}")
        self._finished("holds", job)
        return out

    def _after(self, job: queue_store.Job) -> list[str]:
        """What `job`'s `after` bindings hold it by, in act `after`: finished once the
        bindings not yet released were read, never by a job with none."""
        out: list[str] = []
        bindings = [dict(b) for b in job.settings.get("after") or []]
        pending = any(not binding.get("released") for binding in bindings)
        changed = False
        for binding in bindings:
            if binding.get("released"):
                continue
            end = binding.get("end")
            dep = queue_store.get(self.conn, binding["seq"]) if binding.get("seq") else None
            if dep is None and binding.get("seq") is None and end is None:
                dep = queue_store.find(self.conn, binding["id"])
                if dep is not None:
                    binding["seq"], changed = dep.seq, True
            if dep is not None:
                end = dep.state if dep.ended else None
            if dep is None and end is None:
                out.append(f"after-unknown {binding['id']}")
                text = (f"queue: {job.chain}: {job.job_id} waits on {binding['id']}, "
                        "which no job has.")
                _add_notices(self.conn, job, text, f"after-unknown:{job.seq}:"
                             f"{binding['id']}", needs=_after_needs(job))
            elif end is None:
                out.append(f"after {binding['id']}")
            elif end != "done" and dep is not None and queued_check.is_tick_check(dep):
                binding["released"], changed = end, True
                mark = dep.settings[round_step.ROUND_STEP]
                text = (f"queue: {job.chain}: {job.job_id} waited on {binding['id']}, the "
                        f"check the tick queued for {mark.get('round')} "
                        f"{mark.get('stage')}, which ended {end}; a check the tick queued "
                        f"holds no job, so {job.job_id} goes on. A landing released this "
                        "way is refused at the finish gate, because no check has passed "
                        "at the tip.")
                _add_notices(self.conn, job, text, f"after-released:{job.seq}:"
                             f"{binding['id']}", needs=queue_store.NEEDS_TENDER)
            elif end != "done":
                out.append(f"after-failed {binding['id']}")
                if dep is not None and dep.reason == step_result.NO_RESULT:
                    end = f"{end} ({step_result.NO_RESULT})"
                text = (f"queue: {job.chain}: {job.job_id} waits on {binding['id']}, "
                        f"which ended {end}; it launches only after a job that ended done.")
                _add_notices(self.conn, job, text, f"after-failed:{job.seq}:"
                             f"{binding['id']}", needs=_after_needs(job))
        if changed:
            queue_store.update(self.conn, job.seq,
                               settings={**job.settings, "after": bindings})
            # The pass goes on with this `job`, and what it writes next starts from its
            # settings: they hold the bindings as written.
            job.settings["after"] = bindings
        if pending:
            self._finished("after", job)
        return out

    def _scope_left(self, job: queue_store.Job) -> str | None:
        """The job scope of `job`'s lost last run while it still holds a process after the
        reaper has run: its run is launched again only once that scope is gone, so a job
        never runs twice at once. In act `scope`, finished once that scope was read; a
        job whose last run was not lost never reads it."""
        run = job.last_run or {}
        if (run.get("end") or {}).get("outcome") != "lost" or not run.get("request_id"):
            return None
        left = jobcap.scope_left(store.get(self.conn, str(run["request_id"])))
        self._finished("scope", job)
        return left

    def _admit(self, job: queue_store.Job) -> Any:
        """The memory gate's admission of a launch of `job` now (`moxi.memgate.admit`),
        or None when the gate holds it: its reason is kept as the job's wait and the
        tick says why. A gate that can't read its settings or the memory holds it; a
        need figure below 0 is read as 0 here, and a gate that is on refuses it."""
        from moxi import proc

        try:
            gate_need = max(0, proc.cap_policy(self.env).job_need_mib)
        except ConfigError:
            gate_need = 0
        need = jobcap.need_mib(job, settings=self.settings, gate_need=gate_need)
        commands = self._command_scopes() if need is not None else None
        try:
            found = jobcap.admit(need, env=self.env, commands=commands,
                                 expect_tags=self.check_peaks)
        except (ConfigError, OSError) as exc:
            found = SimpleNamespace(admitted=False, reason="unread",
                                    words=f"the gate can't read its settings: {_words(exc)}")
        if found.admitted:
            return found
        self.lines.append(f"{job.job_id}: held by the memory gate ({found.words})")
        reasons = [f"{MEMORY_GATE} {found.reason}: {found.words}"]
        self.gate_held = (self._waits(job, reasons), reasons)
        return None

    def _command_scopes(self) -> dict[str, str]:
        """The job scopes of the short moxi commands running now, each with its verb
        (`jobcap.command_scope`), read as the gate is asked, so a command this pass
        started counts too."""
        found = {}
        for one in queue_store.jobs(self.conn, ("launching", "running")):
            request_id = (one.last_run or {}).get("request_id") or one.request_id
            if not one.is_command or not request_id:
                continue
            scope = jobcap.command_scope(one, store.get(self.conn, str(request_id)))
            if scope is not None:
                found[scope[0]] = scope[1]
        return found

    def _admitted(self, admission: Any, started: queue_store.Job | None
                  ) -> queue_store.Job | None:
        """Free the gate's lock an admission holds once its launch has failed, or has
        started in a job scope the gate now counts; a launch with no scope keeps it
        until the gate's own release, so its start shows in the available memory."""
        from moxi import memgate

        if getattr(admission, "lease", None) is None:
            return started
        if started is None or started.state not in ("launching", "running"):
            memgate.release(admission, env=self.env)
            return started
        row = store.get(self.conn, started.request_id) if started.request_id else None
        if jobcap.lives(str((jobcap.cap_of(row) or {}).get("cgroup") or "")):
            memgate.release(admission, env=self.env)
        return started

    def _walk(self, job: queue_store.Job, running: Mapping[str, int], *,
              ask_tier: bool = False, shared: bool = False,
              ) -> tuple[list[str], rotation.Entry | None, queue_store.Job]:
        """Why each entry passed over can't take `job`, the first that can, or None, and
        the job. Without `ask_tier` the tier kept on a round step's job stands. With it,
        rounds is asked once, at the first entry with a place that has room or that only the
        kept tier keeps from the job; when the tier changed, the job comes back with it and
        the answer is a new walk's. With `shared`, an entry with a place and room is passed
        over for another project's contender (`share.Share.passes`)."""
        reasons: list[str] = []
        usable = self._usable()
        own = (job.settings.get("base") or {}).get("entry")
        if own:
            # A base job walks only the entry whose table made it.
            usable = [e for e in usable if e.name == own]
        for name in job.harnesses or [None]:
            mine = [e for e in usable if name is None or e.harness == name]
            if name is not None and not mine:
                reasons.append(f"harness-not-in-rotation {name}")
                continue
            for item in mine:
                if not item.takes(job.work):
                    continue
                # The entry's own reads, to its room's answer: act `room <entry>`, which
                # an entry passed over before its room is read does not finish.
                act = f"room {item.name}"
                with self._act(act, job):
                    if until := lane_backoff(self.conn, item.name, at=self.at):
                        reasons.append(f"backoff {item.name} until {store.stamp(until)}")
                        continue
                    refused_row = row_refused(job, item, self.found)
                    if refused_row:
                        reasons.append(f"row-refused {item.name}: {refused_row}")
                        continue
                    no_model = f"{round_step.NO_TIER_MODEL} {item.name}"
                    refused_tier = tier_refused(job, item)
                    if refused_tier and not ask_tier:
                        reasons.append(no_model)
                        continue
                    if running.get(item.name, 0) >= item.max_running:
                        reasons.append(no_model if refused_tier else f"full {item.name}")
                        continue
                    answer = self._room(item, job)
                    self._finished(act, job)
                if ask_tier and (answer.has_room
                                 or self.request_refused == (job.seq, item.name)):
                    fresh, ask_tier = self._fresh_tier(job), False
                    if fresh.settings.get(round_step.ROUND_TIER) \
                            != job.settings.get(round_step.ROUND_TIER):
                        return self._walk(fresh, running, shared=shared)
                if refused_tier:
                    reasons.append(no_model)
                    continue
                if not answer.has_room:
                    why = answer.why or answer.reason or "no room"
                    expected = (f" (room expected {room.expected(answer.room_at)})"
                                if answer.room_at else "")
                    reasons.append(f"no-room {item.name}: {why}{expected}")
                    continue
                if shared and (passed := self.share.passes(job, item)):
                    reasons.append(passed)
                    continue
                return reasons, item, job
        return reasons, None, job

    def _fresh_tier(self, job: queue_store.Job) -> queue_store.Job:
        """A round step job with its tier and models as rounds gives them now, kept on
        it when they changed since add; as it is when rounds can't say (not installed,
        or the step refused: the pull removes a pulled job whose step left the queue)."""
        mark = job.settings.get(round_step.ROUND_STEP)
        if not isinstance(mark, Mapping) or self.rounds_api is None:
            return job
        try:
            tier = round_step.tier_of(round_step.from_json(self.rounds_api.step_launch(
                mark.get("round"), mark.get("step"), mark.get("stage"))))
        except Exception:  # noqa: BLE001 -- unread: the kept tier stands
            return job
        if tier == job.settings.get(round_step.ROUND_TIER):
            return job
        changed = queue_store.update(self.conn, job.seq, expect=queue_store.PICKABLE,
                                     settings={**job.settings,
                                               round_step.ROUND_TIER: tier})
        return changed or job

    def _room(self, item: rotation.Entry, job: queue_store.Job) -> room.Answer:
        """Room for the account this job would launch on: a configured core account
        by its id, and otherwise as before the list, accountless or with the entry's
        own `usage_account`. A cross-harness plan reads that plan harness's compatible
        account because the launch account id belongs to the entry harness. A run that
        bills the person's own key (`own_key`) is not held to its harness's plan."""
        selected = None
        recorded = (_run_account_choice(job.last_run, item.harness)
                    if job.state in ("launching", "running") else None)
        if recorded is None and item.usage_account:
            try:
                selected = usage_client.select(item.harness, item.usage_account,
                                               api=self.usage_api, env=self.env)
            except (LookupError, ValueError):
                if not accounts.configured(item.harness, self.env):
                    answer = room.Answer(
                        has_room=False, wrap=False, reason=room.USAGE_ERROR,
                        why=f"account {item.usage_account} cannot be resolved")
                    self.shown[item.name] = answer
                    return answer
        request = launch_request(job, item, "room-check", first=not job.runs,
                                 selected=selected)
        selected_env = usage_client.launch_env(selected, self.env)
        try:
            base = presets.resolve(request, env=selected_env, draw_name=False)
            choice = recorded or accounts.choose(
                base, selected_env,
                rotation_account=item.usage_account, selected=selected,
                usage_api=self.usage_api)
            resolved = accounts.apply(base, selected_env, choice=choice,
                                      caller_env=self.env)
            account_id = str(resolved.values.get(accounts.ACCOUNT) or accounts.UNLISTED)
        except (catalog.Refused, ConfigError, LookupError, ValueError) as exc:
            self.request_refused = (job.seq, item.name)
            answer = room.Answer(has_room=False, wrap=False, reason=room.USAGE_ERROR,
                                 why=str(exc))
            self.shown[item.name] = answer
            return answer
        quota_hold = quota.hold(self.conn, item.harness, account_id, at=self.at)
        if quota_hold is not None:
            answer = room.Answer(
                has_room=False, wrap=False, reason=quota.REASON,
                why=f"agy's quota card: {quota_hold.card}",
                room_at=quota_hold.room_at,
                detail={"event": quota_hold.event.id})
            self.shown[item.name] = answer
            return answer
        plan = item.limit.get("plan") if item.limit is not None else None
        cross_plan = isinstance(plan, str) and plan != item.harness
        if room.has_rule(item.limit) and not cross_plan \
                and self._bills_own_key(item, job):
            self.shown[item.name] = room.BILLS_OWN_KEY
            return room.BILLS_OWN_KEY
        key = f"{item.name}:{account_id}"
        if room.has_floor(item.limit):
            key += f":{job.work}"
        if key not in self.answers:
            if account_id == accounts.UNLISTED and not cross_plan:
                self.answers[key] = room.no_readings(item.harness, item.limit,
                                                     account=accounts.UNLISTED)
            else:
                configured_ids = {row.id for row in
                                  accounts.configured(item.harness, self.env)}
                ask_account = (None if cross_plan else
                               account_id if account_id in configured_ids
                               else item.usage_account)
                self.answers[key] = room.ask(
                    item.harness, item.limit, usage_account=ask_account, work=job.work,
                    api=self.usage_api)
            self.shown[item.name] = self.answers[key]
        return self.answers[key]

    def _bills_own_key(self, item: rotation.Entry, job: queue_store.Job) -> bool:
        """Whether `job`'s run on `item` bills the person's own API key: as its launch
        recorded for a run already made, else as a launch from here would."""
        if job.state in ("launching", "running") and job.request_id:
            row = store.get(self.conn, job.request_id)
            if row is not None:
                return own_key.is_billed(row.values)
        env = os.environ if self.env is None else self.env
        return own_key.kept(item.harness, env) is not None

    def _waits(self, job: queue_store.Job, reasons: list[str]) -> queue_store.Job:
        """Keep why `job` waits: its reason, one event when the reasons' cause changed,
        since when it has waited without an entry, and since when on
        `no-entry-accepts`; in no act, as only a job that waits writes it."""
        with self._no_act(job):
            return self._keep_waits(job, reasons)

    def _keep_waits(self, job: queue_store.Job, reasons: list[str]) -> queue_store.Job:
        text = "; ".join(reasons)
        self.data["waiting"].append({"job": job.job_id, "reasons": reasons})
        settings = dict(job.settings)
        changed = False
        if not settings.get("waits_since"):
            settings["waits_since"], changed = store.stamp(self.at), True
        no_entry = any(r.split(" ", 1)[0] == NO_ENTRY for r in reasons)
        if no_entry and not settings.get("no_entry_since"):
            settings["no_entry_since"], changed = store.stamp(self.at), True
        elif not no_entry and settings.pop("no_entry_since", None):
            changed = True
        before = cause(job.reason.split("; ") if job.reason else [])
        events = []
        if cause(reasons) != before:
            kind = "hold" if reasons and reasons[0].split(" ", 1)[0] in HOLDS else "waits"
            events.append(queue_store.NewEvent(kind, {"reason": text}))
        if text == (job.reason or "") and not changed and not events:
            return job
        new = queue_store.update(self.conn, job.seq, expect=(job.state,), reason=text,
                                 settings=settings, events=events)
        return new or job

    def _stalls(self, stalled: list[tuple[queue_store.Job, list[str]]]) -> None:
        minutes = _clamp(_get(self.settings, "queue.stall_notice_minutes", 60),
                         STALL_MINUTES, 60)
        for job, reasons in stalled:
            no_entry = any(r.split(" ", 1)[0] == NO_ENTRY for r in reasons)
            self._guarded("no-entry" if no_entry else "stall", job, self._stall, job,
                          reasons, minutes)

    def _stall(self, job: queue_store.Job, reasons: list[str], minutes: int) -> None:
        """Keep the notice of `job`'s stall on `reasons` once it has waited `minutes` on
        them (act `stall`), or of its wait on `no-entry-accepts` (act `no-entry`);
        through it once the notice is kept."""
        if any(r.split(" ", 1)[0] == NO_ENTRY for r in reasons):
            self._no_entry(job, reasons)
            return
        if any(r.split(" ", 1)[0] in NOT_STALLS for r in reasons):
            return
        since = job.settings.get("waits_since")
        if not since or (self.at - store.parse_time(since)).total_seconds() < minutes * 60:
            return
        said ="; ".join(_stall_words(r) for r in reasons)
        count = 1 + len(_held_behind(self.conn, job))
        text = f"queue: {job.chain}: {count} job(s) wait on {said}."
        key = f"stall:{job.seq}:{since}:" + "|".join(cause(reasons))
        subject = f"queue job {job.chain} waiting on {', '.join(cause(reasons))}"
        _add_notices(self.conn, job, text, key, needs=queue_store.NEEDS_TENDER,
                     extra={"heads_up": subject[:HEADS_UP_MAX]})
        self._finished("stall", job)

    def _hold_reminders(self) -> None:
        """Keep one reminder notice for each hold still in force past the queue's stall
        threshold: one by hand, the queue's own (`_hold_past_size`), or of a job put
        aside. A release and later hold has a different `held` event."""
        minutes = _clamp(_get(self.settings, "queue.stall_notice_minutes", 60),
                         STALL_MINUTES, 60)
        for job in queue_store.jobs(self.conn, ("held",)):
            self._guarded("reminder", job, self._hold_reminder, job, minutes)

    def _hold_reminder(self, job: queue_store.Job, minutes: int) -> None:
        """Keep the reminder of held `job` once its hold is `minutes` old; through
        `reminder` once it is kept."""
        held = queue_store.last_event(self.conn, job.seq, "held")
        if held is None or (self.at - store.parse_time(held.at)).total_seconds() < \
                minutes * 60:
            return
        aside = (job.reason or "").startswith(f"{queue_store.PUT_ASIDE}: ")
        if aside:
            text = (f"queue: {job.chain}: {job.job_id} remains put aside after {minutes} "
                    f"minutes: {job.reason.removeprefix(queue_store.PUT_ASIDE + ': ')}; "
                    f"moxi launcher queue release {job.job_id} lets it go back.")
        else:
            how = "by the queue" if held.detail.get("by") == "queue" else "by hand"
            text = (f"queue: {job.chain}: {job.job_id} remains held {how} after "
                    f"{minutes} minutes: {job.reason or 'held ' + how}.")
        _add_notices(self.conn, job, text, f"hold-reminder:{job.seq}:{held.id}",
                     needs=queue_store.NEEDS_TENDER)
        self._finished("reminder", job)

    def _no_entry(self, job: queue_store.Job, reasons: list[str]) -> None:
        """Tell a job waiting `no-entry-accepts` once it has waited on it
        `NO_ENTRY_FIRST_MINUTES`, then once in each `NO_ENTRY_EVERY_MINUTES` after, each
        send kept once by its slot's key. The notice names what holds it and the entries
        out of rotation that would take its work."""
        since = job.settings.get("no_entry_since")
        if not since:
            return
        waited_s = (self.at - store.parse_time(since)).total_seconds()
        first_s = NO_ENTRY_FIRST_MINUTES * 60
        if waited_s < first_s:
            return
        slot = int((waited_s - first_s) // (NO_ENTRY_EVERY_MINUTES * 60))
        out = [item for item in (queue.entries_taking(self.found, job.work, job.harnesses)
                                 if self.found is not None else ())
               if not item.in_rotation]
        held = "; ".join(_stall_words(r) for r in reasons)
        on = queue._harness_words(job.harnesses)
        text = (f"queue: {job.chain}: {job.job_id} waits on {held}: no entry in rotation "
                f"can take work {job.work} on {on}; "
                + (f"out of rotation, {queue.entry_words(out)} would take it."
                   if out else "no entry out of rotation takes it either.")
                + f" {_held_behind_words(self.conn, job)}")
        _add_notices(self.conn, job, text, f"{NO_ENTRY}:{job.seq}:{since}:{slot}",  # noqa: MX7 -- a notice key
                     needs=queue_store.NEEDS_TENDER)
        self._finished("no-entry", job)

    # -- launch --------------------------------------------------------------------------

    def _start_command(self, job: queue_store.Job, *,
                       request_id: str | None = None) -> queue_store.Job | None:
        """Start a command job under the headless waiter, with no rotation entry."""
        again = request_id is not None
        request_id = request_id or str(uuid.uuid4())
        runs = [dict(run) for run in job.runs]
        self.not_admitted = None
        if not again:
            place = (held_place(job.cwd, job.settings.get("one_per") or "repo")
                     if holds_place(job) else None)
            busy = _busy(place, job, self.held_places) if place else None
            if busy:
                self._waits(job, [f"folder-busy {busy}"])
                return None
            bound_s, bound_from = command_bound_for(job, self.settings)
            log = _run_log(request_id, self.env)
            runs.append({"n": 1, "request_id": request_id, "entry": "command",
                         "harness": "command", "cwd": job.cwd, "bound_s": bound_s,
                         "bound_from": bound_from, "log": log})
            try:
                stored = queue_store.update(
                    self.conn, job.seq, expect=queue_store.PICKABLE, state="launching",
                    reason=None, request_id=request_id, entry="command", place=place,
                    runs=runs, settings={k: v for k, v in job.settings.items()
                                         if k not in WAIT_KEYS},
                    admit=counting.admit(counting.caps(self.settings),
                                         watcher=job.settings.get(counting.WATCHER) is True),
                    events=[queue_store.NewEvent("launch", {
                        "request_id": request_id, "entry": "command",
                        "harness": "command", "run": 1})])
            except counting.NotAdmitted as exc:
                job = self._waits(job, [exc.code])
                self.not_admitted = (job, [exc.code])
                return None
            if stored is None:
                return None
            job = stored
        bound_s = int((job.last_run or {}).get("bound_s") or
                      command_bound_for(job, self.settings)[0])
        child_env = counting.run_env(request_id, self.env)
        from . import targets

        try:
            program = targets.find(job.command[0], child_env, cwd=job.cwd)
        except targets.NoCommand:
            exc = targets.NoCommand(job.command[0], "the command", cwd=job.cwd)
            self._fail_command(job, exc.code, _words(exc), expect=("launching",),
                               request_id=request_id)
            return None
        command = [program, *job.command[1:]]
        if program.lower().endswith(targets.BATCH_ENDINGS) and any(
                BATCH_ARGV_SPECIAL.intersection(word) for word in command[1:]):
            self._fail_command(
                job, "batch-argv",
                f"{program} can't take these words through a batch file safely; "
                "run an .exe, or pass the words another way",
                expect=("launching",), request_id=request_id)
            return None
        try:
            inserted = store.insert(
                self.conn, request_id=request_id, by=job.actor, harness="command",
                target="headless", cwd=job.cwd, values={waiter.BOUND: bound_s},
                argv=command, env={}, posture="")
        except store.TooLarge as exc:
            self._fail_command(job, "too-large", str(exc), expect=("launching",),
                               request_id=request_id)
            return None
        if not inserted.new:
            row = inserted.row
            if row.state == "failed":
                self._fail_command(job, row.reason or "spawn-failed",
                                   "its command could not be started",
                                   expect=("launching",), request_id=request_id)
                return None
            if row.state != "spawning":
                return queue_store.update(self.conn, job.seq, expect=("launching",),
                                          state="running",
                                          **_ends_by(self.conn, job, request_id)) or job
        output = Path(_run_log(request_id, self.env))
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            made = scratch.make(request_id, scratch.JobOwner(job.seq, job.job_id,
                                                             job.created_at), env=self.env)
        except scratch.NotMade as exc:
            targets.fail(self.conn, request_id, exc.code, exc.problem)
            self._fail_command(job, exc.code, exc.problem, expect=("launching",),
                               request_id=request_id)
            return None
        child_env[scratch.SCRATCH_ENV] = str(made)
        launch = SimpleNamespace(request_id=request_id, deliverer_env=self.env,
                                 cwd=job.cwd, conn=self.conn, env=child_env)
        try:
            pid = waiter.start(launch, command, output)
        except (OSError, TimeoutError) as exc:
            targets.fail(self.conn, request_id, targets.SPAWN_FAILED,
                         f"{program} was not started: {exc}")
            row = store.get(self.conn, request_id)
            if row is not None:
                self._end_command_tree(row)
            self._fail_command(job, "spawn-failed", str(exc), expect=("launching",),
                               request_id=request_id)
            return None
        if pid is None:
            row = store.get(self.conn, request_id)
            self._fail_command(job, (row.reason if row else None) or "spawn-failed",
                               "its command could not be started", expect=("launching",),
                               request_id=request_id)
            return None
        new = queue_store.update(self.conn, job.seq, expect=("launching",),
                                 state="running", **_ends_by(self.conn, job, request_id))
        self.lines.append(f"{job.job_id}: launched command, request {request_id}")
        self.data["launched"].append({"job": job.job_id, "entry": "command",
                                      "request_id": request_id})
        return new

    @staticmethod
    def _end_command_tree(row: store.LaunchRow) -> None:
        """End a command launch's recorded process tree before its job releases room."""
        if row.pid is None or row.pid_started is None:
            return
        from moxi import proc

        proc.end_tree(proc.ProcId(int(row.pid), float(row.pid_started)))

    def _start(self, job: queue_store.Job, item: rotation.Entry, *,
               request_id: str | None = None, fork: queue_store.Base | None = None,
               fresh_because: Sequence[str] = ()) -> queue_store.Job | None:
        """Launch `job`'s next run on `item` (with `request_id`, its stored run made
        again). With `fork`, the run forks that base build when the launcher's row
        comparison allows, else starts fresh naming why (`fresh_because`). None, with
        nothing started, once this tick met a git that ran out of time (`git_silent`)."""
        from . import api, declare

        if self.git_silent is not None:
            self.lines.append(f"{job.job_id}: started at a later tick, after a git that "
                              "gave no answer")
            return None
        again = request_id is not None
        request_id = request_id or str(uuid.uuid4())
        runs = [dict(r) for r in job.runs]
        first = not runs or (again and len(runs) == 1)
        last_run = job.last_run or {}
        stored_marks = _run_mark_choice(last_run) if again else None
        preliminary_marks = ((stored_marks or MarkChoice(intended=False)) if again else
                             mark_choice(job, item, points=False))
        selected_id = last_run.get("usage_account") if again else item.usage_account
        recorded_choice = (_run_account_choice(last_run, item.harness)
                           if again else None)
        try:
            selected_seed = usage_client.select(item.harness, selected_id,
                                                api=self.usage_api, env=self.env)
        except (LookupError, ValueError) as exc:
            if recorded_choice is None and not accounts.configured(item.harness, self.env):
                self._fail(job, "usage-account", _words(exc), expect=(job.state,),
                           never_started=again)
                return None
            selected_seed = None
        if recorded_choice is not None and selected_seed is not None:
            recorded_choice = (_run_account_choice(last_run, item.harness,
                                                   selected=selected_seed)
                               or recorded_choice)
        selected_env = usage_client.launch_env(selected_seed, self.env)
        request = launch_request(job, item, request_id, first=first,
                                 run_n=len(runs) if again else len(runs) + 1,
                                 selected=selected_seed, choice=recorded_choice,
                                 marks_choice=preliminary_marks)
        planned = ({"session_id": fork.session_id, "request_id": fork.request_id,
                    "base": fork.id} if fork is not None and fork.session_id
                   and fork.request_id else None)
        if again and runs and runs[-1].get("fork_base"):
            planned = dict(runs[-1]["fork_base"])
        fresh_why = [str(w) for w in fresh_because]
        try:
            base = presets.resolve(request, env=selected_env)
            choice = recorded_choice or accounts.choose(
                base, selected_env,
                rotation_account=item.usage_account, selected=selected_seed,
                usage_api=self.usage_api)
            resolved = accounts.apply(base, selected_env, choice=choice,
                                      caller_env=self.env)
            selected = self._usage_selection(choice, selected_seed)
            from .compose import common

            mark_env = common.launch_env(
                resolved.values, dict(os.environ if self.env is None else self.env))
            observed = self._usage_observation(choice, selected, mark_env)
            marks_choice = ((stored_marks or MarkChoice(intended=False)) if again else
                            mark_choice(job, item, env=mark_env))
            request = launch_request(
                job, item, request_id, first=first,
                run_n=len(runs) if again else len(runs) + 1,
                selected=selected, choice=choice, marks_choice=marks_choice)
            request = _account_request(request, choice, selected_seed, selected,
                                       env=self.env)
            cwd = str(resolved.values.get("cwd") or job.cwd)
        except (catalog.Refused, ConfigError) as exc:
            self._fail(job, getattr(exc, "code", "refused"), _words(exc),
                       expect=(job.state,), never_started=again)
            return None
        if planned is not None:
            drawn = (resolved.identity
                     if resolved.sources.get("identity") == presets.FILLED else None)
            forked = dataclasses.replace(
                request, reuse=api.Reuse(str(planned["session_id"]), "fork"),
                sequence_identity=drawn)
            try:
                mismatch = api.reuse_mismatch(forked, str(planned["request_id"]),
                                              env=self.env)
            except catalog.Refused as exc:
                mismatch = (getattr(exc, "code", None) or "refused",)
            if mismatch:
                fresh_why, planned = list(mismatch), None
            else:
                request, fresh_why = forked, []
        if not again:
            place = held_place(cwd, job.settings.get("one_per") or "repo")
            busy = _busy(place, job, self.held_places)
            if busy:
                # Its place known only now, from the folder its preset resolved to.
                self._waits(job, [f"folder-busy {busy}"])
                return None
            # All of the start's git reads take START_GIT_S; the merge keeps its own limit.
            git_reads = partial(GitReads, cwd, at="start",
                                on_timed_out=partial(self._met_silent_git, "start"))
            baseline = _carried(runs[0], "dirty_at_start") if runs else None
            before_merge: GitReads | None = None
            if not runs and (refs := job.settings.get("pre_merge")):
                # The merge changes what is uncommitted, so the baseline comes before it.
                # It leaves time for the branch and HEAD, read once the merge is through.
                before_merge = git_reads(budget_s=START_GIT_S / 2)
                baseline = worktree_baseline(cwd, before_merge)
                failed = pre_merge(cwd, [str(ref) for ref in refs])
                if failed is not None:
                    self._fail(job, "pre-merge-failed", failed,
                               expect=queue_store.PICKABLE)
                    return None
            reads = git_reads(budget_s=START_GIT_S
                              - (before_merge.used_s if before_merge is not None else 0))
            began = where(cwd, reads)
            if not began.known:
                reads.leave_open("branch")
                reads.leave_open("commits")
            if baseline is None:
                baseline = worktree_baseline(cwd, reads)
            started_tree = start_work_tree(job, cwd, reads)
            unread = reads.unread()
            if unread is None and before_merge is not None:
                unread = before_merge.unread()
            moved = moved_unseen(job, cwd, began)
            bound_s, bound_from = bound_for(job, item)
            runs.append({"n": len(runs) + 1, "request_id": request_id, "entry": item.name,
                         "harness": item.harness, "cwd": cwd, "bound_s": bound_s,
                         "bound_from": bound_from,
                         "usage_account": resolved.values.get(accounts.ACCOUNT),
                         "account_env": dict(choice.env),
                         "account_source": choice.source,
                         **({"usage_started_at": time.time()}
                            if selected or isinstance(observed, usage_client.Selected)
                            else {}),
                         **began.record(), **started_tree, **baseline,
                         **({"git_unread": unread} if unread is not None else {}),
                         **_reuse_marks(planned, fresh_why),
                         **marks_choice.as_run(item.harness),
                         **outside_marks(job, item.harness, marks_choice)})
            launch_detail = {"request_id": request_id, "entry": item.name,
                             "harness": item.harness, "run": len(runs)}
            inherited_handoff = _inherited_handoff(job, len(runs))
            if inherited_handoff is not None:
                launch_detail["handoff"] = inherited_handoff
                if "handoff" not in request.typed:
                    launch_detail["handoff_missing"] = True
            stored = queue_store.update(
                self.conn, job.seq, expect=queue_store.PICKABLE, state="launching",
                reason=None, request_id=request_id, entry=item.name, place=place,
                runs=runs, settings={k: v for k, v in job.settings.items()
                                     if k not in WAIT_KEYS},
                events=[queue_store.NewEvent("launch", launch_detail),
                        *(notices(self.conn, job, moved, f"moved:{job.seq}:{len(runs)}",
                                  needs=queue_store.NEEDS_TENDER,
                                  extra={queue_store.KEEPS_CLASS: True})
                          if moved else ())])
            if stored is None:
                return None
            job = stored
        elif runs and (bool(runs[-1].get("fork_base")) != (planned is not None)
                       or (fresh_why and runs[-1].get("fresh_because") != fresh_why)):
            job = queue_store.mark_last_run(
                self.conn, job.seq, expect=("launching",),
                **_reuse_marks(planned, fresh_why, clear=True)) or job
        existing_handle = (job.last_run or {}).get("usage_job")
        if (selected is not None and existing_handle is not None
                and existing_handle.get("source_root") != selected.source_root):
            self._fail(job, "usage-account",
                       "the usage account's source root changed before launch",
                       expect=("launching",), never_started=True)
            return None
        if selected is not None and existing_handle is None:
            started_at = (job.last_run or {}).get("usage_started_at")
            if started_at is None:
                fresh_runs = [dict(run) for run in job.runs]
                fresh_runs[-1]["usage_started_at"] = started_at = time.time()
                stored = queue_store.update(self.conn, job.seq, expect=("launching",),
                                            runs=fresh_runs)
                if stored is None:
                    return None
                job = stored
            try:
                handle = usage_client.begin(
                    self.usage_api, request_id, item.name, selected, job.work,
                    str(resolved.values.get("model")) if resolved.values.get("model")
                    else None, float(started_at), label=round_step.run_label(job),
                    env=self.env)
            except Exception as exc:  # noqa: BLE001 -- usage owns this boundary
                self._fail(job, "usage-begin", _words(exc), expect=("launching",),
                           never_started=True)
                return None
            fresh_runs = [dict(run) for run in job.runs]
            fresh_runs[-1]["usage_job"] = handle
            stored = queue_store.update(self.conn, job.seq, expect=("launching",),
                                        runs=fresh_runs)
            if stored is None:
                return None
            job = stored
        if observed is not None:
            job = self._begin_observation(job, item, request_id, observed, resolved)
            if job is None:
                return None
        launch_call = self.launch_call or api.launch
        current = job.runs[-1] if job.runs else {"n": 1}
        try:
            clear_handoff(job, current)
        except OSError as exc:
            self._finish_usage(job, "launch-failed")
            self._fail(job, "handoff-folder", f"its hand-off file "
                       f"{handoff_path(job, current)} can't be made ready: {exc}",
                       expect=("launching",), never_started=True)
            return None
        name = api.launch_name(resolved)
        declaration_id = None
        kept_id = current.get("declaration") if again else None
        if name is not None and kept_id is not None:
            kept = store.get_declaration(self.conn, str(kept_id))
            if kept is not None and kept.request_id is None and kept.name == name:
                declaration_id = kept.declaration_id
        if name is not None and declaration_id is None:
            declaration_id = declare.declare_queued(
                name, owner=job.notify or job.actor, by=job.actor,
                env=self.env).declaration_id
        sequence_identity = (resolved.identity
                             if resolved.sources.get("identity") == presets.FILLED
                             else None)
        request = dataclasses.replace(request, declaration=declaration_id,
                                      sequence_identity=sequence_identity)
        if current.get("declaration") != declaration_id:
            marked = queue_store.mark_last_run(
                self.conn, job.seq, expect=("launching",), declaration=declaration_id)
            if marked is None:
                return None
            job = marked
        try:
            try:
                result = launch_call(
                    request, env=usage_client.launch_env(selected, self.env))
            except catalog.Refused as exc:
                code = getattr(exc, "code", None)
                if request.reuse is None or code not in REUSE_REFUSALS:
                    raise
                # The same run, with the same request id no row holds yet, fresh.
                request = dataclasses.replace(request, reuse=None)
                job = queue_store.mark_last_run(
                    self.conn, job.seq, expect=("launching",),
                    **_reuse_marks(None, [str(code)], clear=True)) or job
                result = launch_call(
                    request, env=usage_client.launch_env(selected, self.env))
        except (catalog.Refused, core_store.StoreError, ConfigError) as exc:
            if store_unusable(exc):
                # The pass's fault: the job stays `launching`, launched again with its
                # request id at a later tick.
                raise
            if not (_past_size(exc) and "handoff" in request.typed):
                self._finish_usage(job, "launch-failed")
                self._fail(job, getattr(exc, "code", "refused"), _words(exc),
                           expect=("launching",), never_started=True)
                return None
            # Its hand-off given by its path, as one line; still past a limit, held.
            request = dataclasses.replace(request, handoff_by_path=True)
            try:
                result = launch_call(
                    request, env=usage_client.launch_env(selected, self.env))
            except (catalog.Refused, core_store.StoreError, ConfigError) as by_path_exc:
                if store_unusable(by_path_exc):
                    # The pass's fault, as above: the job stays `launching`.
                    raise
                self._finish_usage(job, "launch-failed")
                if _past_size(by_path_exc):
                    self._hold_past_size(job, _words(exc), _words(by_path_exc))
                else:
                    self._fail(job, getattr(by_path_exc, "code", "refused"),
                               _words(by_path_exc), expect=("launching",),
                               never_started=True)
                return None
            job = queue_store.mark_last_run(self.conn, job.seq, expect=("launching",),
                                            handoff_by_path=True) or job
        if result.state == "failed":
            self._finish_usage(job, "launch-failed",
                               session_id=getattr(result, "session_id", None))
            self._fail(job, result.reason or "failed",
                       _launch_failed_words(self.conn, request_id, result.reason, result),
                       expect=("launching",), request_id=request_id,
                       never_started=getattr(result, "pid", None) is None
                       and not getattr(result, "duplicate", False))
            return None
        session_id = getattr(result, "session_id", None)
        if session_id:
            job = queue_store.mark_last_run(self.conn, job.seq, expect=("launching",),
                                            session_id=session_id) or job
        new = queue_store.update(self.conn, job.seq, expect=("launching",),
                                 state="running", **_ends_by(self.conn, job, request_id))
        forked = (f", forked from base {request.reuse.session_id}"
                  if request.reuse is not None else "")
        self.lines.append(f"{job.job_id}: launched on {item.name} ({result.target}), "
                          f"request {request_id}{forked}")
        self.data["launched"].append({"job": job.job_id, "entry": item.name,
                                      "request_id": request_id})
        if result.target == "slot":
            start_slot_waiter(request_id, env=self.env, conn=self.conn)
        return new

    def _hold_past_size(self, job: queue_store.Job, with_text: str,
                        by_path: str) -> None:
        """Hold `job`, whose run's launch is past a size limit with its hand-off's text
        (`with_text`, the refusal's words) and with the hand-off by its path
        (`by_path`). The run that never launched is dropped, and a release lets the job
        go back to `continuing`, or `waiting` when no run is left."""
        runs = [dict(run) for run in job.runs][:-1]
        back = "continuing" if runs else "waiting"
        why = (f"its launch is past a size limit with the hand-off's text ({with_text}) "
               f"and with the hand-off by its path ({by_path}); shorten its brief "
               f"(moxi launcher queue replace {job.job_id} --brief-file FILE) and "
               f"release it (moxi launcher queue release {job.job_id})")
        hold_number = 1 + sum(event.kind == "held"
                              for event in queue_store.events(self.conn, job.seq))
        text = f"queue: {job.chain}: {job.job_id} held by the queue: {why}."
        queue_store.update(
            self.conn, job.seq, expect=("launching",), state="held", reason=why,
            runs=runs, request_id=runs[-1].get("request_id") if runs else None,
            settings=lambda now: {**now, "held_from": back},
            events=[queue_store.NewEvent("held", {"reason": why, "from": back,
                                                   "hold": hold_number, "by": "queue"}),
                    *notices(self.conn, job, text, f"held:{job.seq}:{hold_number}",
                             needs=notice_needs.refused(job), behind=True)])

    def _usage_selection(self, choice: accounts.Choice,
                         selected: usage_client.Selected | None
                         ) -> usage_client.Selected | None:
        """Usage's optional observation account for the resolved launch choice."""
        if choice.id == accounts.UNLISTED:
            return None
        if choice.selected is not None:
            return choice.selected
        if selected is not None and selected.id == choice.id:
            return selected
        if not accounts.configured(choice.harness, self.env):
            return None
        try:
            return usage_client.select(choice.harness, choice.id, api=self.usage_api,
                                       env=self.env)
        except (ConfigError, LookupError, OSError, ValueError):
            return None

    def _usage_observation(self, choice: accounts.Choice,
                           selected: usage_client.Selected | None,
                           launch_env: Mapping[str, str]
                           ) -> usage_client.Selected | str | None:
        """The account usage watches a launch under when it selects none: when the
        choice is `unlisted`, or the core accounts list has no row of its harness. It is
        the account whose source root the launch's own environment (`launch_env`) gives,
        and it never changes the launch. That environment is handed to usage only when
        it differs from the queue's, so a root set in sessions' config still holds.
        Returns the account, the words of a usage fault (`_words`, else the
        exception's type), or None."""
        if selected is not None or (choice.id != accounts.UNLISTED
                                    and accounts.configured(choice.harness, self.env)):
            return None
        queue_env = dict(os.environ if self.env is None else self.env)
        try:
            return usage_client.observe(
                choice.harness, api=self.usage_api, env=self.env,
                launch_env=None if dict(launch_env) == queue_env else launch_env)
        except Exception as exc:  # noqa: BLE001 -- usage owns this boundary
            return _words(exc) or type(exc).__name__

    def _begin_observation(self, job: queue_store.Job, item: rotation.Entry,
                           request_id: str, observed: usage_client.Selected | str,
                           resolved) -> queue_store.Job | None:
        """Begin usage's watch of a run it observes (`_usage_observation`) and keep the
        handle on the run, or keep a usage fault there as `usage_error`; the run
        launches either way. A run made again keeps a handle it has, and says so when the
        account's source root changed meanwhile. None when the run's row moved on."""
        runs = [dict(run) for run in job.runs]
        run = runs[-1]
        handle = run.get("usage_job")
        if isinstance(observed, str):
            run["usage_error"] = observed
        elif handle is not None:
            if handle.get("source_root") == observed.source_root:
                return job
            run["usage_error"] = "the usage account's source root changed before launch"
        else:
            started_at = run.get("usage_started_at")
            if started_at is None:
                run["usage_started_at"] = started_at = time.time()
            model = resolved.values.get("model")
            try:
                run["usage_job"] = usage_client.begin(
                    self.usage_api, request_id, item.name, observed, job.work,
                    str(model) if model else None, float(started_at),
                    label=round_step.run_label(job), env=self.env)
                run.pop("usage_error", None)
            except Exception as exc:  # noqa: BLE001 -- usage owns this boundary
                run["usage_error"] = _words(exc) or type(exc).__name__
        return queue_store.update(self.conn, job.seq, expect=("launching",), runs=runs)

    def _finish_usage(self, job: queue_store.Job, outcome: str, *,
                      session_id: str | None = None) -> None:
        """Close a passive observation for a launch that failed before settlement."""
        runs = [dict(run) for run in job.runs]
        handle = runs[-1].get("usage_job") if runs else None
        if handle is None or self.usage_api is None:
            return
        try:
            runs[-1]["usage_result"] = usage_client.finish(
                self.usage_api, handle, time.time(), outcome, session_id, env=self.env)
        except Exception as exc:  # noqa: BLE001 -- launch failure still must be recorded
            runs[-1]["usage_error"] = _words(exc) or type(exc).__name__
        queue_store.update(self.conn, job.seq, expect=("launching",), runs=runs)

    def _write_room(self) -> None:
        if not self.shown:
            return
        held = read_room(self.env)
        for name, answer in self.shown.items():
            held[name] = {**answer.as_json(), "at": store.stamp(self.at)}
        try:
            files.atomic_write(state_dir(self.env) / ROOM_NAME,
                               json.dumps(held, sort_keys=True))
        except OSError:
            pass


# -- the pieces a tick and a waiter share ------------------------------------------------


#: The outcomes of a run that carried no work on: the next run starts from what that run
#: was given, never from its own hand-off.
_NO_WORK_OUTCOMES = ("rate-limited", "synthetic-error")


def _inherited_handoff(job: queue_store.Job, run_n: int) -> str | None:
    """The hand-off path a replacement fix job's run `run_n` inherits from the job it
    replaced: its first run's, and a later run's while every run before it ended
    rate-limited or with only a synthetic error, as none of those carried the work on.
    None while the job stands replaced with `--fresh` (`queue.FRESH`)."""
    found = job.settings.get(queue.HANDOFF_OF)
    if not isinstance(found, Mapping) or queue.fresh_after(job.settings) is not None:
        return None
    if any((run.get("end") or {}).get("outcome") not in _NO_WORK_OUTCOMES
           for run in job.runs[:run_n - 1]):
        return None
    path = found.get("handoff")
    return str(path) if isinstance(path, str) and path else None


def launch_request(job: queue_store.Job, item: rotation.Entry, request_id: str, *,
                   first: bool, run_n: int | None = None,
                   selected: usage_client.Selected | None = None,
                   choice: accounts.Choice | None = None,
                   marks_choice: MarkChoice | None = None,
                   mark_env: Mapping[str, str] | None = None):
    """The one `LaunchRequest` a job's run on `item` is: the job's preset, else the
    entry's; the job's rows typed; its brief with posture `go` where the harness carries a
    start posture (a plain harness carries none); off-posture only through the entry's
    own preset; and no declaration (the tick writes that after the lane is chosen). A
    marked run (`mark_choice`) is
    typed `warn_at` 1x and its harness's queue stop over any preset, told the slice words
    (`CONTEXT_HANDOFF`), and its stop is the queue's (`queue_stop`, its hand-off file);
    a marked round job also carries its confirmed round directory as usage's stop root,
    unless its own `hand_in_root` names one; an unmarked one carries none of them. A
    `queue.BUILD_ROWS` row the entry's harness doesn't offer is left out. Every headless
    run, marked or not, carries its job id (`queue_job`), which stamps its session for the
    queue-foreground guard, and every run on any target is marked as the queue's
    (`queued`) and carries the name its job notifies (`notify`), its lead where it
    declares no director (`lead.find`). A
    round step job with no model of its own runs on its tier's model for the entry's
    harness, and its row records its mark. A round job on a harness whose catalog
    names a `reach` row also carries its scratch folder (`queue_dirs`): its stage's
    for a staged job, its step's for a round's own step, or why none was passed
    (`queue_dirs_line`); a harness with no `reach` row is not read for it. Every run
    names its job (`scratch_job`), whose one scratch folder it works with."""
    from . import api
    from .compose import plain

    found = job.settings
    preset = found.get("preset") or item.preset
    kind, _, name = (preset or "").partition(".")
    run = {"n": run_n or len(job.runs) + 1}
    chosen_marks = (marks_choice if marks_choice is not None else
                    mark_choice(job, item, env=mark_env))
    marked = chosen_marks.marked
    typed: dict[str, object] = {
        "harness": item.harness, "brief": job.brief,
        "handoff_to": str(handoff_path(job, run)),
        "target": found.get("target") or item.target,
    }
    inherited_handoff = _inherited_handoff(job, int(run["n"]))
    # The run right after a `queue replace --fresh` starts from its brief alone, also
    # when it is launched again with its request id.
    starts_fresh = queue.fresh_after(found) == int(run["n"]) - 1
    if inherited_handoff is not None and Path(inherited_handoff).is_file():
        typed["handoff"] = inherited_handoff
    elif not first and run["n"] > 1 and not starts_fresh:
        # The run before this one: on a launch made again with its request id, the job's
        # runs already hold this run, so it is not the last of them.
        prior = (job.runs[int(run["n"]) - 2]
                 if len(job.runs) >= int(run["n"]) - 1 else {})
        if (prior.get("end") or {}).get("outcome") not in _NO_WORK_OUTCOMES:
            last_handoff = handoff_path(job, {"n": run["n"] - 1})
            if last_handoff.is_file():
                typed["handoff"] = str(last_handoff)
    if not catalog.plain(item.harness) or plain.not_carried(item.harness, "posture") is None:
        typed["posture"] = "go"
    unoffered = set(queue.BUILD_ROWS) - set(catalog.launcher().offered(harness=item.harness))
    for row in queue.TYPED_ROWS:
        if found.get(row) is not None and row not in unoffered:
            typed[row] = found[row]
    tier_model = round_step.job_model(found, item.harness)
    if typed.get("model") is None and tier_model is not None:
        typed["model"] = tier_model
    if marked:
        typed.update(chosen_marks.as_marks(item.harness))
    if found.get("cwd"):
        typed["cwd"] = found["cwd"]
    stable_prefix = (claude_stable_prefix_supported()
                     if item.harness == "claude" else None)
    stamps = ({selected.stamp: selected.id} if selected is not None else {})
    if marked and not catalog.is_set(typed.get(catalog.HAND_IN_ROOT)):
        stamps.update(_round_stop_stamp(job))
    queue_dirs, queue_dirs_line = _queue_dirs(job, item, found)
    return api.LaunchRequest(
        seat=name if kind == "seat" else None,
        project_preset=name if kind == "project" else None, typed=typed,
        off_posture=bool(item.off_posture and preset == item.preset),
        cwd=found.get("caller_cwd") or job.cwd, request_id=request_id, actor=job.actor,
        declaration=None,
        wall_clock_s=bound_for(job, item)[0],
        append_flags=((CLAUDE_STABLE_PREFIX_FLAG,) if stable_prefix else ()),
        stable_prefix=stable_prefix,
        context_handoff=CONTEXT_HANDOFF if marked else _unmarked_handoff(job),
        queue_stop=str(typed["handoff_to"]) if marked else None,
        queue_job=job.job_id if typed["target"] == "headless" else None,
        scratch_job=scratch.JobOwner(job.seq, job.job_id, job.created_at),
        queued=True,
        notify=job.notify or None,
        stamps=stamps,
        round_step=found.get(round_step.ROUND_STEP),
        rotation_account=item.usage_account, selected_account=selected,
        account_choice=choice,
        queue_dirs=queue_dirs, queue_dirs_line=queue_dirs_line)


def _launch_failed_words(conn, request_id: str, reason: str | None,
                         result: Any = None) -> str:
    """What a job whose launch ended `failed` is told: the reason and the launch's own
    words. `result` is the launch just made, whose line carries them; without one, or for
    a request id launched before, they are the stored ones: the newest `start-failed`
    event's, and what came of ending its session at a startup screen (`screen-ended`). A
    row with neither gives the reason alone."""
    reason = reason or "failed"
    detail = ""
    if result is not None and not getattr(result, "duplicate", False):
        detail = (getattr(result, "line", "") or "").removeprefix(
            f"launch {request_id} failed: ")
    if not detail:
        failed = store.last_event(conn, request_id, "start-failed")
        ended = store.last_event(conn, request_id, targets.SCREEN_ENDED)
        detail = "; ".join(str(words) for words in (
            failed.detail.get("why") if failed is not None else None,
            ended.detail.get("outcome_why") if ended is not None else None) if words)
    return f"its launch failed: {reason}" + (f": {detail}" if detail else "")


def _run_account_choice(run: Mapping[str, object] | None, harness: str, *,
                        selected: usage_client.Selected | None = None
                        ) -> accounts.Choice | None:
    """The exact account choice persisted before a queue launch was attempted."""
    if not isinstance(run, Mapping):
        return None
    account_id = run.get("usage_account")
    raw_env = run.get("account_env")
    if not isinstance(account_id, str) or not account_id:
        return None
    if isinstance(raw_env, Mapping) and all(
            isinstance(name, str) and (value is None or isinstance(value, str))
            for name, value in raw_env.items()):
        account_env = dict(raw_env)
    elif selected is not None and selected.id == account_id:
        account_env = ({} if selected.variable is None
                       else {selected.variable: selected.value})
    else:
        return None
    source = str(run.get("account_source") or "the queue run's recorded account")
    return accounts.Choice(account_id, harness, MappingProxyType(account_env), source,
                           selected.value if selected is not None else None, selected)


def _account_request(request, choice: accounts.Choice,
                     before: usage_client.Selected | None,
                     selected: usage_client.Selected | None, *,
                     env: Mapping[str, str] | None):
    """Put the final account choice and its usage stamp on a queue request."""
    stamps = dict(request.stamps or {})
    if before is not None:
        stamps.pop(before.stamp, None)
    if selected is not None:
        stamps[selected.stamp] = selected.id
    caller_env = MappingProxyType(dict(os.environ if env is None else env))
    return dataclasses.replace(request, account_choice=choice,
                               account_caller_env=caller_env,
                               selected_account=selected, stamps=stamps)


def _canonical_dir(raw: str) -> Path:
    path = Path(raw).expanduser()
    try:
        return path.resolve()
    except (OSError, ValueError):
        return path


def _queue_dirs(job: queue_store.Job, item: rotation.Entry,
                found: Mapping[str, Any]) -> tuple[tuple[str, ...], str | None]:
    """A round job's scratch folder for its launch, and why none was passed.

    Only a harness whose catalog names a `reach` row is read for one, and only a
    job whose settings carry `round_step` or whose brief carries rounds' fixed
    line counts as a round job. For a staged job the folder is passed only when
    the stage's build is open (`building` or `empty`), the job's resolved folder
    (`found`'s `cwd`, not `job.cwd` with its caller fallback) is the build's
    worktree, compared canonically, and the scratch folder exists. A mark that
    names no stage is a round's own step, read by `_step_dirs`. Any rounds error
    counts as no folder; it never refuses the launch.
    """
    try:
        reach = catalog.load(item.harness).reach
    except Exception:  # noqa: BLE001 -- an unreadable catalog takes no scratch folder
        return (), None
    if reach is None:
        return (), None
    kept = found.get(round_step.ROUND_STEP)
    if isinstance(kept, Mapping):
        round_name, stage = kept.get("round"), kept.get("stage")
    else:
        fixed = round_step.brief_round(job.brief or "")
        if fixed is None:
            return (), None
        round_name, stage = fixed.round, fixed.stage
    if not isinstance(round_name, str) or not round_name:
        return (), None
    if stage is None and isinstance(kept, Mapping):
        return _step_dirs(round_name, kept.get("step"), found)
    if not isinstance(stage, str) or not stage:
        return (), f"no scratch folder for {round_name}: it names no stage"
    label = f"{round_name} {stage}"
    rounds = round_step.stage_build_api()
    if rounds is None:
        return (), (f"no scratch folder for {label}: rounds with interface "
                    f"{round_step.STAGE_BUILD_INTERFACE} is not available")
    try:
        built = rounds.stage_build(round_name, stage)
    except Exception:  # noqa: BLE001 -- any rounds error counts as no folder
        return (), f"no scratch folder for {label}: rounds could not read its build"
    if not isinstance(built, Mapping):
        return (), f"no scratch folder for {label}: rounds could not read its build"
    if built.get("state") not in ("building", "empty"):
        return (), (f"no scratch folder for {label}: "
                    f"its build is {built.get('state') or 'unreadable'}")
    worktree, scratch = built.get("worktree"), built.get("scratch")
    if (not isinstance(worktree, str) or not worktree
            or not isinstance(scratch, str) or not scratch):
        return (), (f"no scratch folder for {label}: "
                    "rounds names no worktree or scratch folder for its build")
    resolved = found.get("cwd")
    if not isinstance(resolved, str) or not resolved:
        return (), (f"no scratch folder for {label}: "
                    "the job names no folder to compare with its worktree")
    if _canonical_dir(resolved) != _canonical_dir(worktree):
        return (), (f"no scratch folder for {label}: the job runs in {resolved}, "
                    f"not the build's worktree {worktree}")
    scratch_dir = Path(scratch).expanduser()
    try:
        exists = scratch_dir.is_dir()
    except (OSError, ValueError):
        exists = False
    if not exists:
        return (), f"no scratch folder for {label}: {scratch} is not a folder"
    return (str(scratch_dir),), None


def _step_dirs(round_name: str, step: object,
               found: Mapping[str, Any]) -> tuple[tuple[str, ...], str | None]:
    """A round's own step's scratch folder for its launch, and why none was passed.

    rounds makes the folder where it is missing (`make_step_scratch`). It is passed
    only when rounds reads it `open`, the job's resolved folder (`found`'s `cwd`) is
    the round's folder rounds names, compared canonically, and the folder exists.
    Any rounds error counts as no folder; it never refuses the launch.
    """
    if not isinstance(step, str) or not step:
        return (), f"no scratch folder for {round_name}: its mark names no step"
    label = f"{round_name} {step}"
    rounds = round_step.step_scratch_api()
    if rounds is None:
        return (), (f"no scratch folder for {label}: rounds with interface "
                    f"{round_step.STEP_SCRATCH_INTERFACE} is not available")
    try:
        made = rounds.make_step_scratch(round_name, step)
    except Exception:  # noqa: BLE001 -- any rounds error counts as no folder
        return (), f"no scratch folder for {label}: rounds could not make its folder"
    if not isinstance(made, Mapping):
        return (), f"no scratch folder for {label}: rounds could not make its folder"
    state = made.get("state")
    if state != "open":
        why = made.get("why")
        return (), (f"no scratch folder for {label}: rounds reads it "
                    f"{state or 'unreadable'}" + (f": {why}" if why else ""))
    round_dir, scratch = made.get("round_dir"), made.get("scratch")
    if (not isinstance(round_dir, str) or not round_dir
            or not isinstance(scratch, str) or not scratch):
        return (), (f"no scratch folder for {label}: "
                    "rounds names no round folder or scratch folder for it")
    resolved = found.get("cwd")
    if not isinstance(resolved, str) or not resolved:
        return (), (f"no scratch folder for {label}: "
                    "the job names no folder to compare with its round's folder")
    if _canonical_dir(resolved) != _canonical_dir(round_dir):
        return (), (f"no scratch folder for {label}: the job runs in {resolved}, "
                    f"not the round's folder {round_dir}")
    scratch_dir = Path(scratch).expanduser()
    try:
        exists = scratch_dir.is_dir()
    except (OSError, ValueError):
        exists = False
    if not exists:
        return (), f"no scratch folder for {label}: {scratch} is not a folder"
    return (str(scratch_dir),), None


def _confirmed_round_dir(rounds: Any, round_name: str) -> Path:
    """The directory rounds gives for a round, read once in a tick. A read that raises is
    not kept, so the next job asks again."""
    known = _ROUND_DIRS.get()
    if known is not None and round_name in known:
        return known[round_name]
    found = Path(str(rounds.round_data(round_name).get(_ROUND_DIR_FIELD) or ""))
    if known is not None:
        known[round_name] = found
    return found


def _round_stop_stamp(job: queue_store.Job) -> dict[str, str]:
    """A marked job's confirmed round folder stamp, or nothing when unavailable."""
    kept = job.settings.get(round_step.ROUND_STEP)
    explicit = isinstance(kept, Mapping)
    if explicit:
        round_name = kept.get("round")
        fixed = None
    else:
        fixed = round_step.brief_round(job.brief)
        round_name = fixed.round if fixed is not None else None
    if not isinstance(round_name, str) or not round_name:
        return {}
    usage = modules.load("usage", interface=STOP_ROOT_USAGE_INTERFACE)
    if not usage.ok or usage.api is None:
        return {}
    rounds = round_step.rounds_api()
    if rounds is None:
        return {}
    try:
        round_dir = _confirmed_round_dir(rounds, round_name)
    except Exception:  # noqa: BLE001 -- an optional rounds read leaves the stamp off
        return {}
    if not round_dir.is_absolute() or not round_dir.is_dir():
        return {}
    if fixed is not None and Path(fixed.round_dir) != round_dir:
        return {}
    return {str(usage.api.STOP_ROOT_ENV): str(round_dir)}


@dataclass(frozen=True)
class MarkChoice:
    """Whether a job's run gets the 1x notice and its harness's queue stop: `intended`
    for every Claude run and every `build` job's run, and `missing`, the capability whose
    absence leaves an intended run unmarked (None when it is marked, or not intended).
    A restored choice carries its recorded mark values so a retry uses the same ones."""

    intended: bool
    missing: str | None = None
    warn_at: str | None = None
    stop_at: str | None = None

    @property
    def marked(self) -> bool:
        return self.intended and self.missing is None

    def as_marks(self, harness: str) -> dict[str, str]:
        """The marked values, keeping restored values over `harness`'s defaults."""
        if not self.marked:
            return {}
        return {
            presets.WARN_AT: self.warn_at if self.warn_at is not None else QUEUE_WARN_AT,
            catalog.STOP_AT: (self.stop_at if self.stop_at is not None
                              else queue_stop_at(harness)),
        }

    def as_run(self, harness: str) -> dict[str, Any]:
        """What a run records of the choice: its `marks`, or its `marks_missing` gap."""
        if self.marked:
            return {"marks": self.as_marks(harness)}
        return {"marks_missing": self.missing} if self.intended else {}


def _run_mark_choice(run: Mapping[str, object] | None) -> MarkChoice | None:
    """The mark choice persisted when a queue run was picked, or None for an older
    or unintended run that recorded neither marks nor a missing capability."""
    if not isinstance(run, Mapping):
        return None
    marks = run.get("marks")
    if isinstance(marks, Mapping):
        warn_at = marks.get(presets.WARN_AT)
        stop_at = marks.get(catalog.STOP_AT)
        return MarkChoice(
            intended=True,
            warn_at=warn_at if isinstance(warn_at, str) else None,
            stop_at=stop_at if isinstance(stop_at, str) else None,
        )
    missing = run.get("marks_missing")
    return MarkChoice(intended=True, missing=missing) if isinstance(missing, str) else None


def mark_choice(job: queue_store.Job, item: rotation.Entry, *,
                env: Mapping[str, str] | None = None, points: bool = True) -> MarkChoice:
    """The marks a run of `job` on `item` is asked for, from queue facts alone: intended
    on a Claude entry or for `build` work, never from the brief's words. An intended run
    is marked only when `marks_missing` finds every part of the path; otherwise it runs
    unmarked on the same entry, the gap recorded. Marks never make a run ineligible.
    With `points` false, OpenCode's tool points, which need the run's resolved
    environment, are left unread."""
    intended = _marks_intended(job, item)
    return MarkChoice(intended, marks_missing(item.harness, env=env, points=points)
                      if intended else None)


def _marks_intended(job: queue_store.Job, item: rotation.Entry) -> bool:
    """Whether queue facts ask this run to carry marks, without reading capability."""
    return not job.is_command and (item.harness == "claude" or job.work == "build")


def marks_missing(harness: str, *, env: Mapping[str, str] | None = None,
                  points: bool = True) -> str | None:
    """The first part of the mark path a `harness` run lacks here, in words, or None:
    usage at `MARK_USAGE_INTERFACE` and turns at `MARK_TURNS_INTERFACE` installed, the
    harness's catalog offering both `warn_at` and `stop_at`, and usage reading the
    harness's sessions (`session_readers`). An OpenCode run also needs turns' host and,
    when `points`, turns reporting both tool points for the run's `env`."""
    for name, interface in (("usage", MARK_USAGE_INTERFACE),
                            ("turns", MARK_TURNS_INTERFACE)):
        if modules.load(name).state == modules.ABSENT:
            return f"{name} is not installed"
        if not modules.load(name, interface=interface).ok:
            return f"{name} lacks interface {interface}"
    offered = catalog.offered(harness)
    for row in (presets.WARN_AT, catalog.STOP_AT):
        if row not in offered:
            return f"{harness}'s catalog offers no {row}"
    usage = modules.load("usage", interface=MARK_USAGE_INTERFACE).api
    try:
        readers = tuple(usage.session_readers())
    except Exception:  # noqa: BLE001 -- an unreadable optional answer is a missing part
        return "usage can't say which sessions it reads"
    if harness not in readers:
        return f"usage reads no {harness} sessions"
    if harness == "opencode":
        if presets.opencode_host() is None:
            return "turns' OpenCode host can't start here; run moxi install turns"
        if not points:
            return None
        turns = modules.load("turns", interface=MARK_TURNS_INTERFACE).api
        points_read = getattr(turns, "opencode_points", None)
        if not callable(points_read):
            return "turns can't report OpenCode's tool points; run moxi install turns"
        try:
            points = points_read(env)
        except Exception as exc:  # noqa: BLE001 -- an unreadable optional answer is a gap
            return (f"turns can't report OpenCode's tool points: {_words(exc)}; "
                    "run moxi install turns")
        if not (points.get("pre") is True and points.get("after") is True):
            reason = str(points.get("reason") or "turns reports no pre and after points")
            return f"{reason}; run moxi install turns"
    return None


#: The launcher's refusals of a fork that send the same run fresh.
REUSE_REFUSALS = ("reuse-mismatch", "headless-fork-claude-only")


def _reuse_marks(planned: Mapping[str, Any] | None, fresh_because: Sequence[str], *,
                 clear: bool = False) -> dict[str, Any]:
    """A run's reuse marks: `fork_of` and `fork_base` for a planned fork, else
    `fresh_because` when a fork base's table served its work, or the job names a base, and
    it starts fresh. With `clear`, the marks it does not set are written empty."""
    out: dict[str, Any] = {}
    if planned is not None:
        out.update(fork_of=planned["session_id"], fork_base=dict(planned))
    elif clear:
        out.update(fork_of=None, fork_base=None)
    if fresh_because and planned is None:
        out["fresh_because"] = list(fresh_because)
    elif clear:
        out["fresh_because"] = None
    return out


def _never_started(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`runs`, as the row holds them, with the last marked `queue_store.NEVER_STARTED`."""
    if runs:
        runs[-1][queue_store.NEVER_STARTED] = True
    return runs


def _ends_by(conn, job: queue_store.Job, request_id: str) -> dict[str, Any]:
    """The job's runs with the last one's `ends_by` set from its harness's start time, as
    an update's change; nothing when the row has no start time yet."""
    row = store.get(conn, request_id)
    runs = [dict(r) for r in job.runs]
    if row is None or row.pid_started is None or not runs or not runs[-1].get("bound_s"):
        return {}
    runs[-1]["ends_by"] = store.stamp(datetime.fromtimestamp(
        float(row.pid_started) + int(runs[-1]["bound_s"]), tz=timezone.utc))
    return {"runs": runs}


def bound_for(job: queue_store.Job, item: rotation.Entry) -> tuple[int, str]:
    """The wall-clock bound a run of `job` on `item` runs under, in seconds, and where it
    comes from: the job's own `--wall-clock-s`, else the entry's `wall_clock_s`."""
    own = job.settings.get("wall_clock_s")
    if rotation.wall_clock_ok(own):
        return int(own), "job"
    return item.wall_clock_s, "entry"


def command_bound_for(job: queue_store.Job,
                      settings: Mapping[str, Any] | None = None) -> tuple[int, str]:
    """A command job's wall-clock bound and its source: its own flag, else the setting."""
    own = job.settings.get("wall_clock_s")
    if rotation.wall_clock_ok(own):
        return int(own), "job"
    found = settings if settings is not None else _settings()
    value = _clamp(_get(found, "queue.command_wall_clock_s",
                        COMMAND_WALL_CLOCK_DEFAULT_S), COMMAND_WALL_CLOCK_S,
                   COMMAND_WALL_CLOCK_DEFAULT_S)
    return value, "setting"


def row_refused(job: queue_store.Job, item: rotation.Entry,
                found: presets.Presets | None) -> str | None:
    """The first of `job`'s rows that `item`'s harness can't carry, or None. A run on
    `item` whose wall-clock bound would cut its run limit short (each side the job's own,
    else the entry's: `rotation.run_pair`) is `run_limit_s`."""
    if not rotation.pair_holds(*rotation.run_pair(job.settings, item, found)):
        return "run_limit_s"
    cannot = queue.harness_can(item.harness, job.settings,
                               job.settings.get("target") or item.target)
    if cannot is not None:
        return cannot[0]
    preset = job.settings.get("preset")
    if preset and found is not None and preset != item.preset:
        kind, _, name = preset.partition(".")
        held = found.table(kind).get(name) if kind in presets.KINDS else None
        if held is None:
            return "preset"
        own = held.harness or found.defaults.get("harness") or item.harness
        if own != item.harness or rotation.ungranted_rows(
                held, found.defaults, str(own),
                str(job.settings.get("target") or item.target)):
            return "preset"
    return None


def tier_refused(job: queue_store.Job, item: rotation.Entry) -> bool:
    """Whether `job` is a round step with no `--model` of its own whose tier names no
    model for `item`'s harness."""
    if job.settings.get(round_step.ROUND_STEP) is None or job.settings.get("model"):
        return False
    return round_step.job_model(job.settings, item.harness) is None


def _base_entry(job: queue_store.Job) -> str | None:
    """The entry whose table made base job `job`."""
    return (job.settings.get("base") or {}).get("entry") or job.entry


def holds_place(job: queue_store.Job) -> bool:
    """Whether a job holds a folder place: every job but a watcher added with no
    `--one-per`."""
    return not (job.settings.get(counting.WATCHER) is True and not job.settings.get("one_per"))


def _count_full(job: queue_store.Job, found: counting.Counts,
                caps: counting.Caps) -> str | None:
    """The quick skip before a command job's first write: the reason it waits while its
    count is full. The first write's own read decides (`counting.admit`)."""
    if job.settings.get(counting.WATCHER) is True and caps.watchers_max > 0:
        return counting.WATCHERS_FULL if found.watchers >= caps.watchers_max else None
    return counting.COMMANDS_FULL if found.full or found.wanting_in else None


def job_place(job: queue_store.Job, *, env: Mapping[str, str] | None = None) -> str | None:
    """The place a waiting job would hold, when it is known before the walk: its
    `--cwd`'s. A job with no `--cwd` runs where its entry's preset resolves to, so its
    place is known only once the walk gives it an entry, and is checked then (`_start`).
    A watcher with no `--one-per` holds none."""
    work_dir = job.settings.get("cwd")
    if not work_dir or not holds_place(job):
        return None
    return held_place(str(work_dir), job.settings.get("one_per") or "repo")


def _busy(place: str, job: queue_store.Job, held_places: Mapping[str, str]) -> str | None:
    """The job holding a place that overlaps `place`, other than `job`, or None."""
    for other_place, other in held_places.items():
        if other != job.job_id and _overlap(place, other_place):
            return other
    return None


def held_place(work_dir: str, one_per: str) -> str:
    """What a job in `work_dir` holds: its git repository's top level (`repo`), else, or
    with `--one-per folder`, its real path."""
    if one_per == queue.ONE_PER[1]:
        return os.path.realpath(work_dir)
    from . import seed

    return str(seed.trust_root(work_dir))


def _overlap(one: str, other: str) -> bool:
    a, b = Path(one), Path(other)
    return a == b or a in b.parents or b in a.parents


def cause(reasons: Sequence[str]) -> list[str]:
    """A reason list's cause: each reason's code and what it names (an entry, a harness,
    a job), never usage's words or a time, so a moving number is no new cause."""
    out = []
    for reason in reasons:
        head = reason.split(":", 1)[0].split(" (", 1)[0].strip()
        out.append(head)
    return out


def _stall_words(reason: str) -> str:
    """A stall reason in a reader's words: `full` says the lane's run slots are busy
    (not that an account is used up), and a no-room answer that expects room at a time
    says the queue starts the job then by itself."""
    code, _, rest = reason.partition(" ")
    if code == round_step.NO_TIER_MODEL:
        return f"{rest}: {code}"
    if code == "no-room":
        name, _, why = rest.partition(": ")
        later = (", and the queue starts the job by itself then"
                 if why.endswith(")") and " (room expected " in why else "")
        return f"{name}: {why}{later}"
    if code == "row-refused":
        name, _, why = rest.partition(": ")
        return f"{name}: row-refused: {why}"
    if code == "full":
        return f"{rest}: all of {rest}'s run slots are busy"
    if code == "harness-not-in-rotation":
        return f"{rest}: harness-not-in-rotation"
    return reason


def _seconds(length_s: float) -> str:
    """A time limit for a person: "10 seconds", "1 second", or under ten with one decimal
    where it has one, "2.5 seconds"."""
    shown = f"{length_s:.0f}" if round(length_s, 1) >= 10 else \
        f"{length_s:.1f}".removesuffix(".0")
    return f"{shown} {'second' if shown == '1' else 'seconds'}"


#: The least time worth starting a git for: with less of its limit left, a read is out of
#: time.
LEAST_TRY_S = 0.1


class GitReads:
    """All the git reads of one settle or one start, in one folder, in the order they are
    asked: a read gets its own limit, cut to what is left of `budget_s` for them all. Only
    the time inside the reads counts (`used_s`), none that passes between two of them. The
    first read git gives no answer for (not `answered`) is asked once more; when that
    fails too, or the budget is spent, git is silent: every later read is not known at
    once (None), and `said` says why. `at` is `start` or `end`, for `unread`.

    `on_timed_out` is called once, as git goes silent, when it ran out of time: not for a
    git that couldn't be started or that something ended, which kept no one waiting."""

    def __init__(self, work_dir: str, *, budget_s: float, at: str,
                 on_timed_out: Callable[[], None] | None = None) -> None:
        self.work_dir, self.budget_s, self.at = work_dir, budget_s, at
        #: How long the reads have taken, answered or not, and those git answered alone.
        self.used_s = self.answered_s = 0.0
        self._on_timed_out = on_timed_out
        self._timed_out = False
        self._asked_again = False
        #: Why git is silent, once it is: None while it answers.
        self.said: str | None = None
        #: Which of `UNREAD_PARTS` the reads left open.
        self.open: list[str] = []

    @property
    def silent(self) -> bool:
        return self.said is not None

    def ask(self, *args: str, wait_s: float = GIT_WAIT_S,
            env_of_try: Callable[[], Mapping[str, str]] | None = None,
            tell_no_repo: bool = False) -> git.Answer | None:
        """git's answer to `git -C <work_dir> <args>`, or None once git is silent.
        `env_of_try` is called for each try and gives its `extra_env`: a command that
        writes gets files of its own there, since a git ended at its limit may leave a
        lock that the next one would be refused by."""
        found: git.Answer | None = None
        while self.said is None:
            left_s = self.budget_s - self.used_s
            if left_s < LEAST_TRY_S:
                self.run_out(f"its git reads used their {_seconds(self.budget_s)}")
                break
            extra_env = env_of_try() if env_of_try is not None else None
            asked_at = time.monotonic()
            found = git.run(self.work_dir, *args, timeout_s=min(wait_s, left_s),
                            extra_env=extra_env, tell_no_repo=tell_no_repo)
            took_s = time.monotonic() - asked_at
            self.used_s += took_s
            if found.answered:
                self.answered_s += took_s
                return found
            self._timed_out = self._timed_out or found.state == git.TIMED_OUT
            if self._asked_again:
                self._go_silent(f"git gave no answer in {_seconds(found.timeout_s)}"
                                if found.state == git.TIMED_OUT else found.said)
                break
            self._asked_again = True
        return None

    def run_out(self, said: str) -> None:
        """Make git silent from here on for lack of time: the budget's, or that of a read
        made of several."""
        self._timed_out = True
        self._go_silent(said)

    def _go_silent(self, said: str) -> None:
        if self.said is not None:
            return
        self.said = said
        if self._timed_out and self._on_timed_out is not None:
            self._on_timed_out()

    def leave_open(self, part: str) -> None:
        if part not in self.open:
            self.open.append(part)

    def unread(self) -> dict[str, Any] | None:
        """The run's `git_unread` record: when git was silent (`at`), which of
        `UNREAD_PARTS` it left open, in that order, and `said`; None while git answered."""
        if self.said is None:
            return None
        return {"at": self.at, "open": [one for one in UNREAD_PARTS if one in self.open],
                "said": self.said}


#: What a run's `git_unread` can leave open, in the order the record names them.
UNREAD_PARTS = ("branch", "commits", "progress")


@dataclass(frozen=True)
class Where:
    """Where a folder's git repository stands: its `branch` and `head` when git named
    both; else `refused`, git's answer that named none, with `no_repo` for a folder in
    no repository or one that is gone; or neither when git gave no answer (`known`
    false), with `branch` still set when git named it before it went silent."""

    branch: str | None = None
    head: str | None = None
    refused: git.Answer | None = None
    no_repo: bool = False

    @property
    def known(self) -> bool:
        return self.head is not None or self.refused is not None

    def record(self) -> dict[str, str]:
        return ({"branch": self.branch, "head": self.head}
                if self.branch and self.head else {})

    def why(self) -> str:
        """Why it names no HEAD, for a person."""
        if self.refused is None:
            return "git gave no answer"
        if self.no_repo:
            return "the folder is in no git repository"
        return f"git can't read the folder: {self.refused.said}"


def where(work_dir: str, reads: GitReads | None = None) -> Where:
    """The branch and HEAD of `work_dir`'s git repository, through `reads` (a reader of
    its own when None, at `GIT_WAIT_S` a read)."""
    reads = reads or GitReads(work_dir, budget_s=2 * GIT_WAIT_S, at="end")
    found = []
    for args in (("rev-parse", "--abbrev-ref", "HEAD"), ("rev-parse", "HEAD")):
        answer = reads.ask(*args, tell_no_repo=True)
        if answer is None:
            return Where(branch=found[0] if found else None)
        if not answer.ok or not answer.shown.strip():
            return Where(refused=answer, no_repo=answer.state == git.NO_REPO
                         or not os.path.isdir(work_dir))
        found.append(answer.shown.strip())
    return Where(branch=found[0], head=found[1])


def uncommitted(work_dir: str,
                reads: GitReads | None = None) -> tuple[int, list[str]] | None:
    """How many paths `work_dir`'s git worktree holds changed or untracked, and the first
    five, as `git --no-optional-locks status --porcelain` lists them, through `reads`
    when given; None outside a git worktree, when git fails, or when it gives no answer.
    The paths are `shown`, so no path name can make the read fail."""
    found = (reads.ask if reads is not None else partial(
        git.run, work_dir, timeout_s=GIT_WAIT_S))(
            "--no-optional-locks", "status", "--porcelain", "-z")
    if found is None or not found.ok:
        return None
    paths: list[str] = []
    fields = iter(found.shown.split("\0"))
    for entry in fields:
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if "R" in entry[:2] or "C" in entry[:2]:
            next(fields, None)  # a rename's or copy's source path, from either column
    return len(paths), paths[:5]


def worktree_baseline(work_dir: str, reads: GitReads | None = None) -> dict[str, int]:
    """A job's baseline, read at its first run, before its pre-merge: how many paths
    its folder held uncommitted (`dirty_at_start`), or nothing outside a git worktree or
    when git gave no answer; through `reads` (the start's) when given."""
    found = uncommitted(work_dir, reads)
    return {"dirty_at_start": found[0]} if found is not None else {}


def _carried(first: Mapping[str, Any], key: str) -> dict[str, Any]:
    return {key: first[key]} if key in first else {}


def pre_merge(work_dir: str, refs: Sequence[str], *,
              wait_s: float = MERGE_WAIT_S) -> str | None:
    """Begin one no-commit merge of `refs` in `work_dir`. A conflict is left for the
    queued run and counts as success; another git failure returns git's words.

    A merge an earlier try of this job left in progress (its `MERGE_HEAD` names exactly
    the commits `refs` name now) is aborted first and made again; a merge of anything
    else in progress is not touched, and git's refusal is returned. A merge still running
    after `wait_s` is stopped (asked first, then ended) and aborted, its index lock
    removed, so the folder is left with no merge in progress."""
    if any(str(ref).startswith("-") for ref in refs):
        return "a --pre-merge ref starts with '-', which git would read as an option"
    left = _merge_head(work_dir)
    if left and left == _commits(work_dir, refs):
        _git(work_dir, "merge", "--abort", wait_s=wait_s)
    began = time.time()
    # A merge may fetch by itself (a partial clone), and a person may answer what it asks.
    merging = git.run(work_dir, "merge", "--no-ff", "--no-commit", "--", *refs,
                      timeout_s=wait_s, grace_s=MERGE_STOP_S, asks=True)
    if merging.state == git.TIMED_OUT:
        _abort_cut_merge(work_dir, began)
        return (f"git merge was still running after {wait_s:g} s; it was stopped and "
                "aborted")
    if not merging.answered:
        return merging.said
    if merging.ok or _git(work_dir, "ls-files", "-u"):
        return None
    return (merging.err.decode("utf-8", "replace").strip() or merging.shown.strip()
            or f"git merge exited {merging.code}")


def _abort_cut_merge(work_dir: str, began: float) -> None:
    """Leave no lock and no merge in progress after a merge stopped part-way: remove the
    index lock it took (one made since it began; git removes its own when it is asked to
    stop, and a process ended outright can't), then abort the merge if it got as far as
    `MERGE_HEAD`."""
    lock = _git_path(work_dir, "index.lock")
    try:
        if lock is not None and lock.stat().st_mtime >= began - 1:
            lock.unlink()
    except OSError:
        pass
    if _merge_head(work_dir):
        _git(work_dir, "merge", "--abort", wait_s=MERGE_WAIT_S)


def _git_path(work_dir: str, name: str) -> Path | None:
    """Where file `name` of `work_dir`'s git directory is (`git rev-parse --git-path`)."""
    found = _git(work_dir, "rev-parse", "--git-path", name)
    return Path(work_dir, found) if found else None


def _merge_head(work_dir: str) -> list[str]:
    """The commits a merge in progress in `work_dir` merges, or none."""
    path = _git_path(work_dir, "MERGE_HEAD")
    try:
        return path.read_text(encoding="utf-8").split() if path is not None else []
    except OSError:
        return []


def _commits(work_dir: str, refs: Sequence[str]) -> list[str]:
    """The commit each of `refs` names in `work_dir`, in order; a ref that names none
    gives an empty entry."""
    return [_git(work_dir, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") or ""
            for ref in refs]


def _git(work_dir: str, *args: str, wait_s: float = GIT_WAIT_S) -> str | None:
    """What `git -C <work_dir> <args>` printed (`text`, stripped) when it exited 0, else
    None: for the reads no run is judged by."""
    found = git.run(work_dir, *args, timeout_s=wait_s)
    return found.text.strip() if found.ok else None


def began_on(runs: Sequence[Mapping[str, Any]]) -> str | None:
    """The HEAD a job began on: the starting HEAD of its earliest run in the same folder
    and on the same branch as its last run, or None when the last run recorded none."""
    if not runs or not runs[-1].get("head"):
        return None
    last = runs[-1]
    return next(str(run["head"]) for run in runs
                if run.get("head") and run.get("cwd") == last.get("cwd")
                and run.get("branch") == last.get("branch"))


def moved_unseen(job: queue_store.Job, work_dir: str, now: Where) -> str | None:
    """The tender's notice when `job`'s next run starts in the folder of its last run,
    whose branch git gave no answer for at its end, and git now names another branch
    than that run started on; None otherwise. Who moved it is not known, and not said."""
    last = job.runs[-1] if job.runs else {}
    if (last.get("cwd") != work_dir or not left_unread(last, "branch")
            or not last.get("branch") or now.head is None or not now.branch
            or now.branch == last["branch"]):
        return None
    return (f"queue: {job.chain}: {job.job_id}'s folder {work_dir} is on {now.branch}; "
            f"its run {last.get('n') or len(job.runs)} started on {last['branch']}, and "
            f"git gave no answer about its branch when it ended. Run "
            f"{len(job.runs) + 1} starts there.")


def off_branch(run: Mapping[str, Any], began: str | None = None, *,
               reads: GitReads | None = None, now: Where | None = None) -> str | None:
    """Why a run left its branch, or None: the folder's branch changed, or neither the HEAD
    it started on nor `began`, the HEAD its job began on, is an ancestor of its HEAD now.
    A run may rewrite the commits its own job made, and one that keeps what it started on
    lost nothing, whoever rewrote the branch before it.

    Read through `reads` (a settle's), `now` being its `where` when read already. A branch
    git named as another one is a move, whatever it left unanswered after; when git gave
    no answer for the rest, the run isn't judged by its branch (None), and `reads` leaves
    `branch` open."""
    if not run.get("branch") or not run.get("head") or not run.get("cwd"):
        return None
    work_dir = str(run["cwd"])
    reads = reads or GitReads(work_dir, budget_s=SETTLE_GIT_S, at="end")
    now = now or where(work_dir, reads)
    if now.branch is not None and now.branch != run["branch"]:
        return f"its folder moved from {run['branch']} to {now.branch}"
    if now.refused is not None:
        return ("its folder is no longer in a git repository" if now.no_repo else
                f"git can't read its folder: {now.refused.said}")
    if not now.known:
        reads.leave_open("branch")
        return None
    start = began or str(run["head"])
    kept = []
    for oid in dict.fromkeys((start, str(run["head"]))):
        kept.append(_is_ancestor(work_dir, oid, str(now.head), reads))
        if kept[-1]:
            return None
    if None in kept:
        reads.leave_open("branch")
        return None
    return f"{run['branch']}'s history lost {start[:12]}, the HEAD the job began " \
           "on: it is no longer an ancestor of its HEAD"


def _is_ancestor(work_dir: str, oid: str, head: str,
                 reads: GitReads | None = None) -> bool | None:
    """Whether `oid` is `head` or one of its ancestors, through `reads` when given: no
    when git answered anything but yes (exit 1 is no, and 128 that it doesn't know the
    commit); None when git gave no answer."""
    if oid == head:
        return True
    found = (reads.ask if reads is not None else partial(
        git.run, work_dir, timeout_s=GIT_WAIT_S))("merge-base", "--is-ancestor", oid, head)
    if found is None or not found.answered:
        return None
    return found.ok


def background_stopped(harness: object, request_id: object,
                       env: Mapping[str, str] | None = None) -> str | None:
    """The last line in the tail of a run's log that says `harness` stopped background
    work still running at the run's end (its catalog's `background_stop_line`). None when
    the log holds none, or the catalog names no such line."""
    if harness not in catalog.HARNESSES or not request_id:
        return None
    pattern = catalog.load(str(harness)).background_stop_line
    if pattern is None:
        return None
    lines = _log_tail(str(request_id), env)
    return next((line for line in reversed(lines) if pattern.search(line)), None)


def end_of(conn, row: store.LaunchRow) -> dict[str, Any] | None:
    """How a queued run's launch ended, or None while it runs, read in this order: its
    one `ended` event (a headless waiter's, a slot waiter's that saw the session end, or
    the ender's at the bound); a live harness; a live recorded waiter, left to write the
    end; a row still `spawning` with no pid for `SPAWN_GRACE_S` after its last write;
    otherwise `lost`, headless and slot alike: the run ended where nobody saw it. A row
    left `spawning` past that (the process launching it died before the harness or its
    waiter started) is lost too, so its job does not keep its place and folder for ever.
    """
    event = waiter.ended_event(conn, row.request_id)
    if event is not None:
        return dict(event.detail)
    if live.alive(row):
        return None
    if waiter_alive(row):
        return None
    if row.state == "spawning" and not row.pid and _younger_than(row, SPAWN_GRACE_S):
        return None
    event = waiter.ended_event(conn, row.request_id)
    if event is not None:
        return dict(event.detail)
    return {"lost": True}


def _younger_than(row: store.LaunchRow, seconds: float) -> bool:
    try:
        written = store.parse_time(row.updated_at)
    except (TypeError, ValueError):
        return False
    return (datetime.now(timezone.utc) - written).total_seconds() < seconds


def _bound_scope(row: store.LaunchRow) -> bool:
    """Whether launch `row` ran in a job scope bound to its waiter."""
    cap = jobcap.cap_of(row)
    return cap is not None and cap.get("backend") in ("scope", "job")


def waiter_alive(row: store.LaunchRow) -> bool:
    """Whether the waiter launch `row` records still runs; False when it records none."""
    from moxi import proc

    mine = waiter.waiter_of(row)
    if not mine or not mine.get("pid"):
        return False
    started = mine.get("started")
    return (proc.alive(proc.ProcId(int(mine["pid"]), float(started))) if started
            else proc.identity(int(mine["pid"])) is not None)


def end_at_bound(conn, row: store.LaunchRow, *, by: str = "tick",
                 extra: Mapping[str, Any] | None = None,
                 reopen: Callable[[], Any] | None = None) -> dict[str, Any]:
    """End launch `row`'s run at its wall-clock bound with the tree ender and write its
    `ended` event, as a tick does for a run whose waiter is gone (and a slot run's waiter
    for its own, `extra` adding what its watch read: `in_hand_in`; the waiter writes it
    through `waiter.write_end`, `reopen` its fresh connection). Returns the event's
    detail."""
    waiter.end_at_bound(row)
    detail: dict[str, Any] = {"status": None, "signal": None,
                              **waiter.bound_detail(row, by), **(extra or {}),
                              "at": store.now()}
    if row.target == "slot":
        detail["slot"] = True
    if by == waiter.WAITER:
        return waiter.write_end(conn, row.request_id, detail, reopen=reopen)
    store.add_event(conn, waiter.ENDED, detail, request_id=row.request_id)
    return detail


def end_at_stop(conn, row: store.LaunchRow, stop: Mapping[str, Any], *,
                reopen: Callable[[], Any] | None = None) -> dict[str, Any]:
    """End a slot run its waiter's watch found idle past its stop (`stop`, the
    `waiter.stop_due` part): its tree ended with the tree ender, its hand-off written for
    it when it wrote none, then its `ended` event, through `waiter.write_end`. Returns the
    event's detail."""
    waiter.end_at_bound(row)
    detail: dict[str, Any] = {"status": None, "signal": None, **stop,
                              "by": waiter.WAITER}
    waiter.write_stub(conn, row, detail)
    detail["at"] = store.now()
    if row.target == "slot":
        detail["slot"] = True
    return waiter.write_end(conn, row.request_id, detail, reopen=reopen)


def settle(conn, job: queue_store.Job, row: store.LaunchRow | None,
           end: Mapping[str, Any], *, room_api: Any = ...,
           env: Mapping[str, str] | None = None,
           at: datetime | None = None,
           limit: Mapping[str, object] | None = None,
           result_api: Any = ..., line_api: Any = ...,
           on_git_timed_out: Callable[[], None] | None = None) -> queue_store.Job | None:
    """Settle `job`'s ended run by the outcomes, once: None when the job is no longer
    `launching` or `running` (another settled it). `limit` is the run's entry's limit
    rule: a `plan` naming another harness makes the cut-off test read that harness's
    limit, accountless as the room check does, instead of the run's own harness. A run
    that billed the person's own key (`own_key`) is not cut off by its harness's plan.
    `result_api` is rounds' read API at `step_result.ROUNDS_INTERFACE` (None: none), found
    as installed when left out and asked only at an end read `done`; `line_api` is its
    read API at `notice_needs.NEXT_LINE_INTERFACE`, found the same way, and no longer
    asked for a round job, whose end notice is classed at its release. `on_git_timed_out`
    is called when the settle's git reads run out of time (`GitReads`)."""
    runs = [dict(r) for r in job.runs]
    run = runs[-1] if runs else {}
    request_id = run.get("request_id") or job.request_id
    harness = run.get("harness") or (row.harness if row else None)
    status, signal = end.get("status"), end.get("signal")
    moment = at or datetime.now(timezone.utc)
    lost_before = sum(1 for r in runs[:-1] if (r.get("end") or {}).get("outcome") == "lost")
    log_words = f" Run log: {_run_log(request_id, env)}." if request_id else ""
    tell, behind = None, False
    done_tell: str | None = None
    unread: str | None = None
    marked = run.get(step_result.RESULT) if not job.is_command else None
    cut: dict[str, Any] | None = None
    began = began_on(runs)
    # All of the settle's git reads, in this order: branch, commits, trees, uncommitted
    # paths. What git leaves unanswered is not known, and nothing is decided from it.
    # A run git gave no answer for at its start, with no starting HEAD, asks git nothing.
    began_unread = run.get("git_unread") if isinstance(run.get("git_unread"), Mapping) \
        and run["git_unread"].get("at") == "start" else None
    reads = (GitReads(str(run["cwd"]), budget_s=SETTLE_GIT_S, at="end",
                      on_timed_out=on_git_timed_out)
             if run.get("cwd") and not job.is_command
             and not (began_unread and not run.get("head")) else None)
    now = (where(str(run["cwd"]), reads)
           if reads is not None and run.get("head") else None)
    moved = None if job.is_command else off_branch(run, began, reads=reads, now=now)
    # Read once, before the outcome: a hand-off from a run that committed is no loop.
    commits = (run_commits(run, began, reads=reads, now=now)
               if run and not job.is_command and not moved else {})
    # A build job's run is read by the tree it left instead; it carries `progress`.
    build_job = round_step.is_build_job(job)
    if run and build_job and not moved:
        commits = {**commits, **(run_trees(runs, reads=reads) if reads is not None
                                 else {"progress": None})}
    if reads is not None and began_unread:
        for part in began_unread.get("open") or ():
            reads.leave_open(str(part))
    if reads is not None and reads.unread() is not None:
        commits["git_unread"] = reads.unread()
    elif began_unread:
        commits["git_unread"] = began_unread
    handoff = HandoffResult(None) if job.is_command else handoff_result(job, run, env)
    quota_event = quota.for_request(conn, str(request_id)) if request_id else None
    from . import wrapup

    held_end_event = None
    if request_id:
        for event in queue_store.events_log(conn, kinds=(wrapup.HELD_ENDED_EVENT,)):
            if event.detail.get("request_id") == request_id:
                held_end_event = event
                break
    fired = (marks_fired(row, end)
             if not job.is_command and handoff.state in ("left", None) else MarksFired())
    turn_result = None
    if not job.is_command and request_id:
        from . import brief

        recorded = brief.read(str(request_id), env=env)
        if recorded is not None:
            turn_result = recorded
        elif not end.get("lost") or (row is not None and brief.wrapped_headless(row.argv)):
            turn_result = brief.from_end(
                str(request_id), argv=row.argv if row is not None else (), status=status,
                signal=signal, slot=bool(end.get("slot")), env=env)
    # Asked only of a launch that set a run limit; None (turns can't tell) counts as a
    # refusal, so a missing answer never makes the run done.
    limit_answer = (None if job.is_command or not _run_limited(job, row) else
                    run_limit.reached(str(harness or ""), _session_ids(conn, row)))
    limit_refused = (not job.is_command and _run_limited(job, row)
                     and limit_answer is not False)
    completed = turn_result is not None and turn_result.completed
    # Ended by its waiter for making no hand-in progress past its stop: a signal ended
    # it, so no turn finished, and it settles by its hand-off.
    stop_idle = end.get("cause") == waiter.STOP_IDLE
    plan = limit.get("plan") if isinstance(limit, Mapping) else None
    cross_plan = isinstance(plan, str) and bool(plan) and bool(harness) \
        and plan != harness
    plan_harness = plan if cross_plan else harness
    bills_own_key = (not cross_plan and row is not None
                     and own_key.is_billed(row.values))
    retry_attempt = 0
    backoff_delay = 0
    backoff_until: datetime | None = None
    synthetic_event: dict[str, Any] | None = None
    synthetic_backoff: dict[str, Any] | None = None
    synthetic_handoff_unwritten: str | None = None
    if moved:
        state, reason, outcome = "failed", "off-branch", "off-branch"
        tell, behind = f"failed (off-branch: {moved}).", True
    elif run.get("ended_by_hand"):
        state, reason, outcome = "removed", "removed by hand", "removed"
    elif isinstance(marked, Mapping):
        state, reason, outcome = "done", step_result.RECORDED, step_result.RECORDED
        done_tell = step_result.done_words(marked, ended=bool(marked.get("end_asked")))
    elif quota_event is not None:
        state, reason, outcome = "failed", quota.REASON, quota.REASON
    elif held_end_event is not None:
        state, reason, outcome = "failed", "held-screen", "held-screen"
    elif job.is_command and end.get("lost"):
        state, reason, outcome = "failed", "lost", "lost"
        tell, behind = "failed (lost: its waiter ended without writing an end).", True
    elif (turn_result is not None and not turn_result.completed
          and turn_result.reported and not stop_idle):
        retry_attempt = 1 + sum(
            1 for prior in requeue.since_last(runs[:-1])
            if (prior.get("end") or {}).get("outcome") == "rate-limited")
        failure_cause = ("brief-failed" if turn_result.phase == "brief"
                         else "turn-failed")
        if turn_result.rate_limited:
            entry = str(run.get("entry") or job.entry or "")
            streak = 0 if turn_result.brief_completed else lane_retry_streak(conn, entry)
            backoff_delay = min(BRIEF_BACKOFF_S * (2 ** streak),
                                BRIEF_BACKOFF_MAX_S)
            backoff_until = moment + timedelta(seconds=backoff_delay)
        if turn_result.rate_limited and retry_attempt <= BRIEF_RETRIES:
            state, reason, outcome = "waiting", "rate-limited", "rate-limited"
        else:
            state, reason, outcome = "failed", failure_cause, failure_cause
            tell, behind = f"failed ({failure_cause}: {turn_result.error}).", True
    elif end.get("lost"):
        outcome = "lost"
        if lost_before:
            state, reason = "failed", "lost"
            tell, behind = "failed (lost: its run ended with no end written, twice).", True
        else:
            state, reason = "continuing", "lost"
            tell = ("was lost: its run ended with no end written; it goes on once more, "
                    "fresh.")
    elif job.is_command and end.get("cause") == waiter.WALL_CLOCK:
        state, reason, outcome = "failed", waiter.WALL_CLOCK, waiter.WALL_CLOCK
        tell, behind = (f"failed ({waiter.WALL_CLOCK}: its {run.get('bound_s')} s bound "
                        "ended its process tree).", True)
    elif handoff.state == "blocked":
        state, reason, outcome = "failed", "blocked", "blocked"
        why = f": {handoff.why}" if handoff.why else ""
        tell, behind = f"failed (blocked{why}).", True
    elif end.get("cause") == waiter.WALL_CLOCK and handoff.state == "done":
        state, reason, outcome = "done", None, "done"
    elif end.get("cause") == waiter.WALL_CLOCK:
        outcome = "cut-off"
        bound = end.get("bound_s") or run.get("bound_s")
        source = run.get("bound_from") or "entry"
        cut = {"reason": waiter.WALL_CLOCK, "bound_s": bound, "from": source,
               "by": end.get("by") or "waiter"}
        row_of = 1 + _wall_clock_row(runs[:-1])
        if row_of >= wall_clock_cutoffs():
            word = f"wall-clock-loop: {row_of} runs in a row cut off at {bound} s"
            state, reason = "failed", "wall-clock-loop"
            tell, behind = f"failed ({word}).", True
        else:
            state, reason = "continuing", "cut-off (wall-clock)"
            carried = (", from its hand-off" if run and handoff_path(job, run, env).is_file()
                       else "")
            tell = (f"was cut off at its wall-clock limit ({bound} s, from its {source}) on "
                    f"{run.get('entry') or job.entry}; it continues at the next tick with "
                    f"room{carried}.")
    elif (handoff.state == "left" or stop_idle and handoff.state is None) and (
            turn_result is None or turn_result.completed or stop_idle):
        outcome = "left"
        state, reason = "continuing", "left"
        if fired or stop_idle and build_job:
            looped, tell = _settle_context_handoff(
                job, runs, fired, commits,
                _stop_idle_words(end) if stop_idle else
                f"handed off after its context {fired.words()}",
                stop_idle=stop_idle and build_job)
            if looped:
                state, reason, outcome = ("failed", "context-handoff-loop",
                                          "context-handoff-loop")
                behind = True
        elif not run.get("wrap_asked") and _made_progress(commits) is False:
            # A hand-off the queue asked for continues with no count, as does one from a
            # run that made progress (a new tree or work tree for a build job's run, else
            # a commit) or one whose progress git gave no answer about; one nobody asked
            # for from a run with none counts toward the hand-off loop.
            counted = [run, *_self_handoff_runs(runs[:-1])]
            if len(counted) >= 3:
                state, reason, outcome = "failed", "hand-off-loop", "hand-off-loop"
                paths = ", ".join(str(handoff_path(job, one, env))
                                  for one in reversed(counted[:3]))
                none_made = ("none leaving a new tree" if "progress" in commits
                             else "none with a known commit")
                tell, behind = ("failed (hand-off-loop: 3 runs in a row handed off "
                                f"without being asked, {none_made}). "
                                f"Read their hand-offs first: {paths}.", True)
        if stop_idle and tell is None:
            tell = f"{_stop_idle_words(end)}."
    elif handoff.state == "done" and not job.is_command:
        state, reason, outcome = "done", None, "done"
    elif handoff.state is None and fired.stop is not None:
        # The queue stop ended the run before it wrote a hand-off: it continues.
        outcome = "context-stop"
        state, reason = "continuing", "context-stop"
        marks = run.get("marks")
        stop_at = marks.get(catalog.STOP_AT) if isinstance(marks, Mapping) else None
        stopped_at = (f"its {stop_at} context mark"  # noqa: MX7 -- a context mark, not a time
                      if isinstance(stop_at, str) and stop_at else "its queue stop")
        looped, tell = _settle_context_handoff(
            job, runs, fired, commits,
            f"was stopped at {stopped_at} with no hand-off; it continues")  # noqa: MX7 -- a context mark, not a time
        if looped:
            state, reason, outcome = ("failed", "context-handoff-loop",
                                      "context-handoff-loop")
            behind = True
    elif job.is_command and status == 0:
        state, reason, outcome = "done", None, "done"
    elif completed and not (limit_refused and handoff.state is None):
        state, reason, outcome = "done", None, "done"
    elif not job.is_command and harness and not completed and not bills_own_key and (
            reached := room.limit_reached(
                plan_harness,
                usage_account=None if cross_plan else run.get("usage_account"),
                api=room_api)) is not None:
        state, reason, outcome = "continuing", "cut-off", "cut-off"
        cut = {"reason": "limit", "harness": plan_harness}
        when = (f" (expected {room.expected(reached.room_at)})" if reached.room_at else "")
        tell = f"was cut off by {plan_harness}'s limit; it continues when room returns{when}."
    elif limit_refused and handoff.state is None:
        state, reason, outcome = "failed", RUN_LIMIT, RUN_LIMIT
        known = ("turns refused a call at its run limit" if limit_answer else
                 "turns can't tell whether its run limit refused a call")
        tell, behind = f"failed ({RUN_LIMIT}: {known}, and it wrote no hand-off).", True
    else:
        word = (f"signal {signal}" if signal else
                f"exit {status}" if status is not None else "exit unknown")
        state, reason, outcome = "failed", word, word
        tell, behind = f"failed ({word}).", True
    if state == "continuing" and outcome in GOES_ON_BY_HANDOFF \
            and _made_progress(commits) is None \
            and 1 + _unread_row(runs[:-1]) >= GIT_UNREAD_RUNS:
        # A job can't go round for ever on a git that gives no answer: this is decided by
        # what is known, that git was silent, and says only that.
        state, reason, outcome = "failed", GIT_UNREAD, GIT_UNREAD
        tell, behind = _git_unread_words(job, runs, commits, env), True
    session_id = ((row.session_id if row is not None else None)
                  or run.get("session_id"))
    synthetic = None
    qualifies = (outcome == "done" or outcome in ("brief-failed", "turn-failed")
                 and turn_result is not None and not turn_result.rate_limited)
    if not job.is_command and row is not None and session_id and qualifies \
            and not moved and handoff.state is None and not fired \
            and not commits.get("commits"):
        from . import api as launcher_api
        from . import brief as brief_adapter

        synthetic = brief_adapter.synthetic_only(
            str(harness or row.harness), str(session_id), row,
            env=launcher_api.launch_env(row))
    if synthetic is not None:
        synthetic_harness = str(harness or row.harness)
        entry = str(run.get("entry") or job.entry or "")
        account = _synthetic_usage_account(run, row, synthetic_harness)
        reset_at = None
        if account is not None:
            reached = room.limit_reached(
                synthetic_harness, usage_account=str(account), api=room_api)
            if reached is not None:
                reset_at = _future_room_at(reached.room_at, moment)
        streak = lane_retry_streak(conn, entry)
        if reset_at is not None:
            synthetic_from = "usage"
            synthetic_until = reset_at
            reset_words = f"usage states room at {times.moment(store.stamp(synthetic_until))}"
        else:
            synthetic_from = "backoff"
            delay = min(BRIEF_BACKOFF_S * (2 ** streak), BRIEF_BACKOFF_MAX_S)
            synthetic_until = moment + timedelta(seconds=delay)
            reset_words = ("no reset stated; the lane waits until "
                           f"{times.moment(store.stamp(synthetic_until))}")
        again = bool(runs[:-1] and
                     (runs[-2].get("end") or {}).get("outcome") == "synthetic-error")
        state = "failed" if again else "waiting"
        reason = outcome = "synthetic-error"
        behind = again
        repeat_words = ("a second run in a row, so it is not run again by itself"
                        if again else "requeued once")
        own_handoff = handoff_path(job, run, env)
        if not own_handoff.is_file():
            line = (f'state: blocked: synthetic-error: {synthetic_harness}\'s only reply was '
                    f'"{synthetic.words}", with no model turn; {reset_words}; '
                    f'{repeat_words}\n')
            try:
                files.private_dir(own_handoff.parent)
                files.atomic_write(own_handoff, line)
            except OSError as exc:
                synthetic_handoff_unwritten = _words(exc)
        if again:
            tell = (f'failed (synthetic-error: its run {run.get("n") or len(runs)} got '
                    f'no model turn again; {synthetic_harness}\'s only reply was '
                    f'"{synthetic.words}"; it is not run again by itself; queue it '
                    f'again with --again {job.job_id}).')
        else:
            source_words = ("usage states the reset" if synthetic_from == "usage"
                            else "no reset stated")
            tell = (f'run {run.get("n") or len(runs)} got no model turn: '
                    f'{synthetic_harness}\'s only reply was a synthetic error '
                    f'("{synthetic.words}"). It is not counted as done and runs again '
                    f'once its lane has room, not before '
                    f'{times.moment(store.stamp(synthetic_until))} '
                    f'({source_words}). Hand-off: {own_handoff}.')
        synthetic_event = {
            "request_id": request_id, "entry": entry, "harness": synthetic_harness,
            "session_id": session_id, "words": synthetic.words,
            "replies": synthetic.replies, "until": store.stamp(synthetic_until),
            "from": synthetic_from, "again": again,
        }
        synthetic_backoff = {
            "entry": entry, "request_id": request_id, "attempt": streak + 1,
            "error": synthetic.words,
            "delay_s": max(0, int((synthetic_until - moment).total_seconds())),
            "until": store.stamp(synthetic_until),
        }
    run.update(commits)
    if run and reads is not None and run.get("dirty_at_start") == 0:
        # Only a job whose folder was clean at its first run is read: what is uncommitted
        # now is then what the job left, or what another session changed there meanwhile.
        left_now = uncommitted(str(run["cwd"]), reads)
        if left_now is not None:
            run["uncommitted"] = {"count": left_now[0], "first": left_now[1]}
    # git may have gone silent only at the uncommitted paths, which the outcome never reads.
    unread_now = reads.unread() if reads is not None else None
    if unread_now is not None:
        run["git_unread"] = unread_now
    elif "git_unread" in commits:
        run["git_unread"] = commits["git_unread"]
    # Read before the caps, which come first: a job at one is not re-queued. A base job
    # never is: it is built again by its own path.
    cause = (requeue.cause_of(job, str(reason), end, turn_result=turn_result,
                              status=status)
             if state == "failed" and not job.settings.get("base") else None)
    if job.settings.get("base") and state == "continuing":
        # A base job never continues: its build failed.
        tell, behind = (f"failed (base-not-done: a base never continues, and its run "
                        f"ended {reason}).", True)
        state, reason = "failed", "base-not-done"
    elif (state in ("continuing", "waiting") or cause) and build_job \
            and 0 < (bound := marked_runs()) <= len(runs):
        # Every run counts, whatever it did; the run keeps its own outcome.
        path = handoff_path(job, run, env)
        written = f"; its hand-off is {path}" if path.is_file() else ""
        tell, behind = (f"failed ({MARKED_RUN_BOUND}: {len(runs)} runs in total, "
                        f"queue.marked_runs is {bound}; the last one ended {reason})"
                        f"{written}.", True)
        state, reason, cause = "failed", MARKED_RUN_BOUND, None
    elif (state in ("continuing", "waiting") or cause) and len(runs) >= FIX_SESSIONS \
            and _brief_role(job) == "fix":
        # A rate-limited run leaves its job waiting: its next try is a run too.
        path = handoff_path(job, run, env)
        written = f"; its hand-off is {path}" if path.is_file() else ""
        tell, behind = (f"failed (session-cap: {FIX_SESSIONS} sessions in total, the last "
                        f"one ended {reason}){written}.", True)
        state, reason, cause = "failed", "session-cap", None
    requeued = requeue.decide(job, cause, _settings(), at=moment)
    if requeued.requeued:
        failed_words = (f"{reason}: {turn_result.error}"
                        if turn_result is not None and turn_result.error
                        and reason in ("brief-failed", "turn-failed") else str(reason))
        state, reason = "waiting", f"requeued {requeued.cause}"
        tell, behind = requeue.words(requeued, failed_words), False
    elif requeued.spent and tell:
        tell = f"{tell.removesuffix('.')} {requeue.spent_words(requeued)}."
    extra_events: list[queue_store.NewEvent] = []
    if state == "done" and not job.is_command and not job.settings.get("base") \
            and not step_result.has_result(job):
        # A run of a step that records its own result is no pass without that result.
        api = step_result.rounds_api() if result_api is ... else result_api
        read = step_result.read_end(job, api)
        if read is not None and read.recorded:
            outcome = reason = step_result.RECORDED
            rid = str(read.request_id)
            run[step_result.RESULT] = step_result.mark(rid, read.answer, end_asked=False)
            extra_events.append(step_result.recorded_event(job, rid, read.answer))
            done_tell = step_result.done_words(read.answer, ended=False)
        elif read is not None:
            state = "failed"
            outcome = reason = step_result.NO_RESULT
            unread = read.error
            extra_events.append(step_result.no_result_event(read))
            tell, behind = step_result.no_result_words(job, read), True
    if state == "done" and job.work == rotation.WORKS[0] \
            and all("commits" in one for one in runs) and not job_commits(runs) \
            and (stop_line := background_stopped(harness, request_id, env)) is not None:
        state, reason, outcome = "failed", BACKGROUND_STOPPED, BACKGROUND_STOPPED
        count = (run.get("uncommitted") or {}).get("count")
        left_words = (f"; {count} uncommitted paths left in {run['cwd']}" if count else "")
        tell, behind = (f"failed ({BACKGROUND_STOPPED}: its run ended with background work "
                        f"still running, which {harness} stopped (\"{stop_line}\"), and "
                        f"the job made no commit{left_words}).", True)
    if state in ("done", "removed"):
        tell = f"ended {state}."
    if state == "done" and done_tell:
        tell = done_tell
    if state == "done" and outcome == "done" and limit_refused and handoff.state == "done":
        tell = ("ended done: the run limit stopped it after it said it was done."
                if limit_answer else "ended done: it said it was done, and turns can't "
                "tell whether its run limit stopped it after.")
    memory_words = jobcap.end_words(row, end)
    if run:
        run["end"] = {"outcome": outcome, "status": status, "signal": signal,
                      "at": end.get("at") or store.now(),
                      **({"reason": cut["reason"]} if cut else {}),
                      **({"by": cut["by"]} if cut and "by" in cut else {})}
        if synthetic is not None:
            run["end"]["error"] = synthetic.words
        elif turn_result is not None and turn_result.error:
            run["end"]["error"] = turn_result.error
        if synthetic_handoff_unwritten is not None:
            run["end"]["handoff_unwritten"] = synthetic_handoff_unwritten
        if end.get("cause") == waiter.WALL_CLOCK and not cut:
            run["end"].update(reason=waiter.WALL_CLOCK, by=end.get("by") or "waiter")
        if quota_event is not None:
            run["end"]["reason"] = quota.REASON
        if held_end_event is not None:
            run["end"]["reason"] = "held-screen"
            run["end"]["screen"] = str(held_end_event.detail.get("screen", ""))
        if end.get("cause") in (jobcap.MEMORY, jobcap.WAITER_GONE):
            run["end"]["cause"] = end["cause"]
        if memory_words:
            run["end"]["words"] = memory_words
        if unread is not None:
            run["end"][step_result.UNREAD] = unread
        if requeued.requeued:
            run["end"][requeue.RUN_MARK] = requeued.cause
        if limit_refused:
            run["end"][RUN_LIMIT] = "refused" if limit_answer else "unknown"
        handle = run.get("usage_job")
        active_api = usage_client.api() if room_api is ... else room_api
        if handle and active_api is not None:
            try:
                run["usage_result"] = usage_client.finish(
                    active_api, handle, moment.timestamp(), outcome,
                    getattr(row, "session_id", None) if row is not None else None,
                    env=env)
            except Exception as exc:  # noqa: BLE001 -- settlement itself must continue
                run["usage_error"] = _words(exc) or type(exc).__name__
    for key in ("stop_end", "in_hand_in"):
        if run and key in end:
            run[key] = end[key]
    events = [queue_store.NewEvent("ended", {"state": state, "cause": outcome,
                                             "request_id": request_id}), *extra_events]
    if synthetic_event is not None:
        events.append(queue_store.NewEvent("synthetic-error", synthetic_event))
    if synthetic_backoff is not None:
        events.append(queue_store.NewEvent("lane-backoff", synthetic_backoff))
    if synthetic is None and turn_result is not None and turn_result.brief_completed:
        events.append(queue_store.NewEvent("brief-completed", {
            "entry": run.get("entry") or job.entry, "request_id": request_id}))
    if backoff_until is not None:
        backoff = {
            "entry": run.get("entry") or job.entry, "request_id": request_id,
            "attempt": retry_attempt, "error": turn_result.error,
            "delay_s": backoff_delay, "until": store.stamp(backoff_until)}
        if state == "waiting":
            events.append(queue_store.NewEvent("retry", backoff))
        events.append(queue_store.NewEvent("lane-backoff", backoff))
    if cut:
        events.append(queue_store.NewEvent("cut-off", {**cut, "request_id": request_id}))
    if requeued.requeued:
        events.append(requeue.event(requeued, moment))
    if state == "done" and not job.is_command and not job.settings.get("base") \
            and any("commits" in one for one in runs) \
            and not any(one.get("commit_notice") for one in runs[:-1]) \
            and not any(left_unread(one, "commits") for one in runs):
        # Told only where git counted the commits; a run outside a repository counts none,
        # and a run whose commits git gave no answer for leaves the count unknown.
        # A build or fix brief asks for a commit for each slice: several are as expected.
        # A check or a judge never commits: none is as expected, and any is told.
        made = job_commits(runs)
        checks = _checks(job)
        if (bool(made) if checks else
                not made or (len(made) > 1 and _brief_role(job) not in COMMITTING_ROLES)):
            run["commit_notice"] = {"count": len(made)}
            oids = f": {', '.join(oid[:12] for oid in made)}" if made else ""
            expected = "none" if checks else "one"
            events += notices(
                conn, job, f"queue: {job.chain}: {job.job_id} ended done with "
                           f"{len(made)} commits, where {expected} is expected{oids}.",
                f"commits:{job.seq}", needs=queue_store.NEEDS_TENDER,
                extra={queue_store.KEEPS_CLASS: True})
    if state in ("done", "failed") and (
            shut := round_pull.cloud_shut(job, _log_tail(request_id, env))):
        # The send's command shut its project's cloud: told to the notify name whatever
        # the end's own notice needs, in the words the command printed.
        events += notices(
            conn, job, f"queue: {job.chain}: {job.job_id}: " + "\n".join(shut),
            f"cloud-shut:{job.seq}:{request_id}", needs=queue_store.NEEDS_LEAD,
            extra={queue_store.KEEPS_CLASS: True})
    left_paths = run.get("uncommitted") or {}
    if state == "done" and not job.is_command and left_paths.get("count"):
        events += notices(
            conn, job, f"queue: {job.chain}: {job.job_id} ended done with "
                       f"{left_paths['count']} uncommitted paths in {run['cwd']} (first: "
                       f"{', '.join(left_paths.get('first') or ())}). Its next job reads "
                       "the branch without them: commit them or drop them before that "
                       "job runs.",
            f"uncommitted:{job.seq}", needs=queue_store.NEEDS_TENDER,
            extra={queue_store.KEEPS_CLASS: True})
    if tell or memory_words:
        if job.is_command and not requeued.requeued:
            shown = queue.command_line(job.command[:3])
            if state == "removed":
                result = "removed"
            elif state == "done":
                result = (f"done (exit {status})" if status is not None else "done")
            else:
                status_words = (f"exit {status}" if status is not None else
                                f"signal {signal}" if signal is not None else outcome)
                result = f"failed ({status_words})"
                if requeued.spent:
                    result += f" {requeue.spent_words(requeued)}"
            text = (f"queue: {job.chain}: {job.job_id} command {shown} {result}. "
                    f"Run log: {_run_log(request_id, env)}.")
        else:
            text = f"queue: {job.chain}: {job.job_id} {tell or ''}".rstrip()
            if reason != GIT_UNREAD and (checked := _unchecked_words(run)):
                text += f" {checked}"
        if memory_words:
            text += f" {memory_words}"
        if behind:
            text += f" {_held_behind_words(conn, job)}"
        if state == "failed" and not job.is_command:
            text += log_words
        # A round job's end is classed again at its release, once it reads ended to
        # rounds (`_Tick._drives`); any other is read before the write below.
        classing = dict(rate_limited=turn_result is not None and turn_result.rate_limited,
                        outage=bool(getattr(turn_result, "outage", False)),
                        status=status if job.is_command else None)
        if notice_needs.step_of(job) is not None:
            classed = notice_needs.site(job, state, str(reason or outcome), **classing)
        else:
            classed = notice_needs.ended(job, state, str(reason or outcome),
                                         api=line_api, **classing)
        events += notices(conn, job, classed.text(text),
                          f"{outcome}:{job.seq}:{request_id}", needs=classed.needs,
                          behind=behind, extra=classed.extra())
    changes: dict[str, Any] = {"state": state, "reason": reason, "runs": runs}
    if state in ("continuing", "waiting"):
        changes["settings"] = {k: v for k, v in job.settings.items()
                               if k not in WAIT_KEYS and k != requeue.REQUEUE_AT}
        if requeued.requeued:
            changes["settings"] = requeue.settings_of(job, changes["settings"], requeued)
    if state == "done" and queued_check.read_step(job.settings) is not None:
        # The next tick reads whether the stage's check follows it, from no tries.
        changes["settings"] = queued_check.owing(job.settings)
    new = queue_store.update(conn, job.seq, expect=("launching", "running"),
                             events=events, at=store.stamp(moment), **changes)
    return new


def _run_limited(job: queue_store.Job, row: store.LaunchRow | None) -> bool:
    """Whether the run's launch set a run limit: its recorded values, else the job's rows
    when no launch row is known."""
    return run_limit.is_limited(row.values if row is not None else job.settings)


def _opencode_session_in(event: object) -> str | None:
    """The session id one `opencode run --format json` event names, or None: the
    id under `sessionID`, `sessionId` or `session_id`, at the top or under
    `properties`, `session` or `part`."""
    if not isinstance(event, dict):
        return None
    for key in ("sessionID", "sessionId", "session_id"):
        value = event.get(key)
        if isinstance(value, str) and value:
            return value
    for key in ("properties", "session", "part"):
        inner = event.get(key)
        if isinstance(inner, dict):
            found = _opencode_session_in(inner)
            if found:
                return found
        elif key == "session" and isinstance(inner, str) and inner:
            return inner
    return None


def opencode_run_session_id(log_path: str | Path) -> str | None:
    """The session id an OpenCode `run --format json` launch printed in its run
    log, or None when the log holds none yet or can't be read. Each line that
    parses as a JSON object is one event; other lines are skipped."""
    try:
        text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        found = _opencode_session_in(event)
        if found:
            return found
    return None


def _learn_opencode_run_session(conn, row: store.LaunchRow | None, *,
                                env: Mapping[str, str] | None = None) -> None:
    """Record the session id of an OpenCode `run` launch that printed it in its
    JSON events, when the row knows none yet, so the waiter's wrapper can read
    that run's record. Only a `run` launch with `output_format = "json"` prints
    one; any other row is left alone."""
    if row is None or row.harness != "opencode" or row.session_id:
        return
    values = row.values or {}
    if values.get("mode") != "run" or values.get("output_format") != "json":
        return
    found = opencode_run_session_id(_run_log(row.request_id, env))
    if found:
        store.learn_session(conn, row.request_id, found, "sender")


def _session_ids(conn, row: store.LaunchRow | None) -> list[str | None]:
    """Every session id a run's launch was known by: the row's own, and each it learned
    after (a clear, a compaction, a session id learned late)."""
    if row is None:
        return []
    return [row.session_id, row.newest_session_id,
            *(one for one, _ in store.session_ids(conn, row.request_id))]


#: The events a lane's retry hold and streak read: only these are fetched, so the read
#: doesn't grow with the store's other events.
LANE_KINDS = ("brief-completed", "lane-backoff", "retry")


def _future_room_at(value: Any, moment: datetime) -> datetime | None:
    """A usage reset strictly after `moment`, normalized to UTC, or None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, datetime):
        found = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    elif isinstance(value, (int, float)):
        found = datetime.fromtimestamp(float(value), timezone.utc)
    else:
        try:
            found = store.parse_time(str(value))
        except (TypeError, ValueError):
            return None
    found = found.astimezone(timezone.utc)
    return found if found > moment.astimezone(timezone.utc) else None


def _synthetic_usage_account(
        run: Mapping[str, Any], row: store.LaunchRow | None, harness: str,
) -> str | None:
    """The pinned subscription account whose reset may hold a synthetic retry.

    A resolved default is not a pin. A launch that actually ran with an API key helper
    also uses the lane backoff, even when its account was pinned, because subscription
    usage does not state when that key has room.
    """
    account = run.get("usage_account")
    if not isinstance(account, str) or not account \
            or run.get("account_source") not in _SYNTHETIC_USAGE_ACCOUNT_SOURCES \
            or row is None:
        return None
    settings = catalog.read_settings(
        harness, {catalog.EXTRA: row.argv}, cwd=row.cwd)
    if settings is not None:
        if settings.content is None or settings.content.get("apiKeyHelper"):
            return None
    return account


def lane_retry_streak(conn, entry: str) -> int:
    """The rate-limited attempts on `entry` since its latest completed brief."""
    attempts: set[str] = set()
    for event in queue_store.events_log(conn, kinds=LANE_KINDS):
        if event.detail.get("entry") != entry:
            continue
        if event.kind == "brief-completed":
            break
        if event.kind in ("lane-backoff", "retry"):
            request_id = event.detail.get("request_id")
            attempts.add(str(request_id) if request_id else f"event:{event.id}")
    return len(attempts)


def lane_backoff(conn, entry: str, *, at: datetime | None = None) -> datetime | None:
    """The future retry hold on `entry`, or None when it is reset or elapsed."""
    moment = at or datetime.now(timezone.utc)
    for event in queue_store.events_log(conn, kinds=LANE_KINDS):
        if event.detail.get("entry") != entry \
                or event.kind not in ("brief-completed", "lane-backoff", "retry"):
            continue
        if event.kind == "brief-completed":
            return None
        try:
            until = store.parse_time(str(event.detail["until"]))
        except (KeyError, TypeError, ValueError):
            return None
        return until if until > moment else None
    return None


def wall_clock_cutoffs() -> int:
    """`queue.wall_clock_cutoffs`: how many wall-clock cut-offs in a row end a job."""
    return _clamp(_get(_settings(), "queue.wall_clock_cutoffs", WALL_CLOCK_CUTOFFS_DEFAULT),
                  WALL_CLOCK_CUTOFFS, WALL_CLOCK_CUTOFFS_DEFAULT)


def context_handoffs() -> int:
    """`queue.context_handoffs`: context ends that end one job: verified context
    hand-offs, and a build job's run its waiter ended past its stop.

    A build job (`round_step.is_build_job`) spends one only for a run that left no new
    tree (`run_trees`); another fix or build job only for a run with no known commit. The
    count stays a total across the job.
    """
    return _clamp(_get(_settings(), "queue.context_handoffs", CONTEXT_HANDOFFS_DEFAULT),
                  CONTEXT_HANDOFFS, CONTEXT_HANDOFFS_DEFAULT)


def marked_runs(found: Mapping[str, Any] | None = None) -> int:
    """`queue.marked_runs` from settings `found` (read here when not given): how many runs a
    build job has in total, whatever each did. 0 bounds none, a value below 0 reads as 0,
    one above 100 as 100, and an unreadable value reads the default."""
    source = _settings() if found is None else found
    return _clamp(_get(source, "queue.marked_runs", MARKED_RUNS_DEFAULT),
                  MARKED_RUNS, MARKED_RUNS_DEFAULT)


@dataclass(frozen=True)
class MarksFired:
    """The marks that fired inside one run, by usage's reading under its launch row: the
    1x notice's and the queue stop's `fired_at`, each None when it did not fire
    between the row's start and the run's end."""

    notice: float | None = None
    stop: float | None = None

    def __bool__(self) -> bool:
        return self.notice is not None or self.stop is not None

    def as_json(self) -> dict[str, float]:
        """The run's record of them: `notice_at` and `stop_at`, each only when it fired."""
        return {name: value for name, value in (("notice_at", self.notice),
                                                ("stop_at", self.stop))
                if value is not None}

    def words(self) -> str:
        if self.notice is not None and self.stop is not None:
            return "notice and queue stop"
        return "queue stop" if self.stop is not None else "notice"


def _stop_idle_words(end: Mapping[str, Any]) -> str:
    """What a job is told of a run its waiter ended past its stop for making no hand-in
    progress: how long after its last hand-in step, and that it continues."""
    found = end.get("stop_end")
    found = found if isinstance(found, Mapping) else {}
    idle_s = found.get("idle_s")
    minutes = (round(float(idle_s) / 60) if isinstance(idle_s, (int, float))
               and not isinstance(idle_s, bool) else None)
    after = (f"{minutes} minute{'' if minutes == 1 else 's'} after its last hand-in step"
             if minutes is not None else "once it made no hand-in progress")
    stub = ", from the hand-off the queue wrote for it" if found.get("stub") is True else ""
    return f"was ended by the queue {after}, past its queue stop; it continues{stub}"


def marks_fired(row: store.LaunchRow | None, end: Mapping[str, Any]) -> MarksFired:
    """Which of a run's marks fired during it, read by usage's `fired_purposes` under the
    launch row's own environment: the notice and the queue stop each independently, a
    time outside the row's start and the run's end not counted. Nothing fired when the
    row has no session id, usage lacks `MARK_USAGE_INTERFACE`, or the reading fails."""
    if row is None or not row.session_id:
        return MarksFired()
    usage = modules.load("usage", interface=MARK_USAGE_INTERFACE)
    if not usage.ok or usage.api is None:
        return MarksFired()
    from . import api

    try:
        found = usage.api.fired_purposes(row.session_id, harness=row.harness,
                                         env=api.launch_env(row))
        times_at = [found.purpose(name).fired_at
                    for name in (NOTICE_PURPOSE, QUEUE_STOP_PURPOSE)]
        started_at = store.parse_time(row.created_at).timestamp()
        ended_at = store.parse_time(str(end.get("at") or store.now())).timestamp()
    except Exception:  # noqa: BLE001 -- an unsupported optional reading is unverified
        return MarksFired()
    inside = [float(at) if isinstance(at, (int, float)) and not isinstance(at, bool)
              and started_at <= float(at) <= ended_at else None for at in times_at]
    return MarksFired(inside[0], inside[1])


def _brief_role(job: queue_store.Job) -> str | None:
    """The role in rounds' fixed line of `job`'s brief, or None for a brief without the
    line and for a command job."""
    if job.is_command:
        return None
    found = round_step.brief_round(job.brief)
    return None if found is None else found.role


def _checks(job: queue_store.Job) -> bool:
    """Whether `job` checks or judges, and so never commits: its brief's rounds fixed line
    names a role of `CHECKING_ROLES`, or, for a brief without the line, its round step's
    own role is one of `CHECKING_STEP_ROLES`. A command job is none."""
    if job.is_command:
        return False
    found = round_step.brief_round(job.brief)
    if found is not None:
        return found.role in CHECKING_ROLES
    step = job.settings.get(round_step.ROUND_STEP)
    return isinstance(step, Mapping) and step.get("role") in CHECKING_STEP_ROLES


def _spends_context_handoff(job: queue_store.Job, commits: Mapping[str, Any]) -> bool:
    """Whether this context end spends one of `queue.context_handoffs`.

    A fix or build job spends only when its run is known to have made no progress
    (`_made_progress` false): for a build job's run, no new tree or work tree; for
    another's, a commit list known and empty, or a run outside git. A run whose progress
    git gave no answer about spends nothing. Every other job spends. `commits` is what
    `run_commits` returned for the run, with what `run_trees` returned for a build job's
    run."""
    if _brief_role(job) not in COMMITTING_ROLES:
        return True
    return _made_progress(commits) is False


def left_unread(record: Mapping[str, Any], part: str) -> bool:
    """Whether a run's record says git left `part` (one of `UNREAD_PARTS`) unanswered."""
    unread = record.get("git_unread")
    return isinstance(unread, Mapping) and part in (unread.get("open") or ())


def _made_progress(record: Mapping[str, Any]) -> bool | None:
    """Whether a run made progress, by its record or its settle's reading: its `progress`
    where it has one (a build job's run), else whether its commit list is known and not
    empty. None when it is not known: a `progress` of None, or commits git gave no
    answer for (`git_unread`); nothing is counted from that."""
    if "progress" in record:
        progress = record["progress"]
        return None if progress is None else progress is True
    if left_unread(record, "commits"):
        return None
    known = record.get("commits")
    return isinstance(known, list) and len(known) > 0


def _settle_context_handoff(job: queue_store.Job, runs: list[dict[str, Any]],
                            fired: MarksFired, commits: Mapping[str, Any],
                            words: str, *, stop_idle: bool = False) -> tuple[bool, str]:
    """Record the marks on the last of `runs` and say whether the cap is reached.

    The record is the marks that fired, and `stop_idle` true for a build job's run its
    waiter ended past its stop (`stop_idle`). A run that spends nothing adds `spent`
    false. A fix or build job's run that made progress continues and spends nothing; the
    job is told `words` with that progress (that a build job's run left a new tree or work
    tree, else the commit count) and `context_handoffs not spent`.
    """
    run = runs[-1]
    run["wrap_asked"] = True
    record = {**fired.as_json(), **({"stop_idle": True} if stop_idle else {})}
    if _spends_context_handoff(job, commits):
        run["context_handoff"] = record
        return _spend_context_handoff(runs, words, by_tree="progress" in commits)
    record["spent"] = False
    run["context_handoff"] = record
    used = _context_handoffs(runs[:-1])
    cap = context_handoffs()
    if _made_progress(commits) is None:
        said = words + "; git gave no answer about its progress:"
    elif "progress" in commits:
        said = words + "; it left a new tree:"
    else:
        known = commits.get("commits")
        count = len(known) if isinstance(known, list) else 0
        said = words + f" with {count} {'commit' if count == 1 else 'commits'};"
    return False, (f"{said} context_handoffs not spent, "
                   f"{used} used, {cap - used} left.")


def _spend_context_handoff(runs: Sequence[Mapping[str, Any]], words: str, *,
                           by_tree: bool = False) -> tuple[bool, str]:
    """Spend one of `queue.context_handoffs` for the last of `runs`: whether that reaches
    the cap, which ends the job `context-handoff-loop`, and the words the job is told,
    `words` with the count when it goes on. `by_tree` (a build job's run) names the ends
    counted as context ends that left no new tree."""
    used = 1 + _context_handoffs(runs[:-1])
    cap = context_handoffs()
    if used >= cap:
        counted = ("context ends that left no new tree" if by_tree
                   else "verified context hand-offs")
        return True, f"failed (context-handoff-loop: {used} {counted} reached its cap)."
    return False, f"{words}; context_handoffs {used} used, {cap - used} left."


def run_commits(run: Mapping[str, Any], began: str | None = None, *,
                reads: GitReads | None = None, now: Where | None = None) -> dict[str, Any]:
    """A run's ending HEAD (`end_head`) and the commits it made (`commits`): those on the
    first-parent line from the HEAD it started on to its ending HEAD, oldest first. A
    merge it made counts once, not the commits it brought in. A run that rewrote its
    job's commits (its starting HEAD is gone from its history, and `began`, the HEAD the
    job began on, is not) reads them from `began`, the job's commits as the branch now
    holds them, and records `rewrote`. Nothing outside a git repository or for a run with
    no starting HEAD.

    Read through `reads` (a settle's), `now` being its `where` when read already. When
    git gave no answer for a read they need, `commits` is left out and `reads` leaves
    `commits` open."""
    if not run.get("head") or not run.get("cwd"):
        return {}
    work_dir = str(run["cwd"])
    reads = reads or GitReads(work_dir, budget_s=SETTLE_GIT_S, at="end")
    now = now or where(work_dir, reads)
    if not now.known:
        reads.leave_open("commits")
        return {}
    if now.head is None:
        return {}
    start, end_head = str(run["head"]), now.head
    if start == end_head:
        return {"end_head": end_head, "commits": []}
    rewrote = {}
    if began and began != start:
        kept = _is_ancestor(work_dir, start, end_head, reads)
        moved_on = (_is_ancestor(work_dir, began, end_head, reads) if kept is False
                    else None)
        if kept is None or kept is False and moved_on is None:
            reads.leave_open("commits")
            return {"end_head": end_head}
        if moved_on:
            start, rewrote = began, {"rewrote": True}
    listed = reads.ask("rev-list", "--first-parent", "--reverse", f"{start}..{end_head}")
    if listed is None:
        reads.leave_open("commits")
        return {"end_head": end_head}
    if not listed.ok:
        return {"end_head": end_head}
    return {"end_head": end_head, "commits": listed.shown.split(), **rewrote}


def run_trees(runs: Sequence[Mapping[str, Any]], *,
              reads: GitReads | None = None) -> dict[str, Any]:
    """The last of a build job's `runs`, read at its settle: the tree of its folder's HEAD
    (`end_tree`), the tree of the HEAD it started on (`start_tree`, from its `head`), the
    tree of its folder's work tree (`end_work_tree`, by `work_tree`) where its launch read
    the one it started on (`start_work_tree`), and whether it made progress (`progress`).

    It made progress when its end tree is none of the trees the job's runs started on or
    left, the first run's read from its `head` where its record holds no `start_tree`, or
    when its end work tree is none of those trees and none of the work trees the job's
    runs started on or left. A run with no `start_work_tree` (a launch that couldn't read
    it, or a record from before the launch read one) is read by its HEAD alone. A tree
    git refused (no folder, no `head`, outside git, a read that fails) is no progress by
    itself, a HEAD tree it refused no progress at all, and each tree read is recorded.

    Read through `reads` (a settle's). A tree git gave no answer for leaves `progress`
    None, not known, unless what git did answer shows progress, and `reads` leaves
    `progress` open."""
    run = runs[-1]
    if not run.get("cwd"):
        return {"progress": False}
    work_dir = str(run["cwd"])
    reads = reads or GitReads(work_dir, budget_s=SETTLE_GIT_S, at="end")

    def no_progress(found: dict[str, Any]) -> dict[str, Any]:
        # git is silent only after a read it gave no answer for: once, and for good. A
        # start whose work tree git gave no answer for leaves it open too.
        if not reads.silent and not left_unread(run, "progress"):
            return {**found, "progress": False}
        reads.leave_open("progress")
        return {**found, "progress": None}

    end_tree = _tree(work_dir, "HEAD", reads)
    start_tree = _tree(work_dir, str(run["head"]), reads) if run.get("head") else None
    found = {**({"start_tree": start_tree} if start_tree else {}),
             **({"end_tree": end_tree} if end_tree else {})}
    end_work = work_tree(work_dir, reads) if run.get("start_work_tree") else None
    if end_work:
        found["end_work_tree"] = end_work
    if not end_tree or not start_tree:
        return no_progress(found)
    seen = {start_tree}
    for one in runs[:-1]:
        seen.update(str(one[key]) for key in ("start_tree", "end_tree") if one.get(key))
    first = runs[0]
    if first is not run and not first.get("start_tree") and first.get("head"):
        first_tree = _tree(work_dir, str(first["head"]), reads)
        if first_tree is None:
            return no_progress(found)
        seen.add(first_tree)
    if end_tree not in seen:
        return {**found, "progress": True}
    if not end_work:
        return no_progress(found)
    seen_work = seen | {str(one[key]) for one in runs
                        for key in ("start_work_tree", "end_work_tree") if one.get(key)}
    return {**found, "progress": end_work not in seen_work}


def _tree(work_dir: str, rev: str, reads: GitReads) -> str | None:
    """The tree `rev` names in `work_dir`'s repository, through `reads`, or None when git
    can't read it within `TREE_WAIT_S` (`reads` is then silent when git gave no
    answer)."""
    if rev.startswith("-"):
        return None
    found = reads.ask("rev-parse", "--verify", "--quiet", f"{rev}^{{tree}}",
                      wait_s=TREE_WAIT_S)
    if found is None or not found.ok:
        return None
    return found.shown.strip() or None


def start_work_tree(job: queue_store.Job, work_dir: str,
                    reads: GitReads | None = None) -> dict[str, str]:
    """A build job's run's `start_work_tree`, read at its launch by `work_tree` (through
    `reads`, the start's, when given); nothing for another job, outside git, or when the
    read fails. A read git gave no answer for leaves `progress` open in `reads`."""
    if not round_step.is_build_job(job):
        return {}
    found = work_tree(work_dir, reads)
    if found is None and reads is not None and reads.silent:
        reads.leave_open("progress")
    return {"start_work_tree": found} if found else {}


def work_tree(work_dir: str, reads: GitReads | None = None) -> str | None:
    """The tree of what `work_dir`'s git work tree holds, by content: every tracked file
    as it is on disk, deleted ones left out, and every untracked file that isn't ignored.
    A clean work tree reads as its HEAD's tree.

    It is read through a second index file in a temporary folder outside the work tree,
    begun as a copy of the work tree's own index (else from HEAD), with `git add --all`
    and `git write-tree`: the work tree's index, refs and files stay as they were, and so
    do its submodules'. What it leaves is objects: the blobs of files that differ from
    HEAD and the trees, loose in the repository's object store, reachable from no ref, for
    git's own `gc` to prune. Each try of a step works on a new copy of the index the step
    before it left, so a git ended part-way leaves nothing the next one meets. The copy is
    named to git in `extra_env`, never through its folder's own.
    None outside git, when a step fails, or when what git answered took `TREE_WAIT_S` in
    all; through `reads` when given, which is then silent when git gave no answer in
    time."""
    reads = reads or GitReads(work_dir, budget_s=TREE_WAIT_S, at="end")
    answered_before_s = reads.answered_s
    found = reads.ask("rev-parse", "--absolute-git-dir", wait_s=TREE_WAIT_S)
    if found is None or not found.ok or not found.line.strip():
        return None
    git_dir = found.line.strip()
    # Without `--no-optional-locks` the add has each submodule's index written anew.
    quiet = ("--no-optional-locks", "-c", "core.fsmonitor=false",
             "-c", "index.splitIndex=false", "-c", "gc.auto=0")
    with tempfile.TemporaryDirectory(prefix="moxi-work-tree-",
                                     ignore_cleanup_errors=True) as temp_dir:
        indexes = [Path(temp_dir) / "index-0"]

        def copy_index() -> dict[str, str]:
            indexes.append(Path(temp_dir) / f"index-{len(indexes)}")
            if left.is_file():
                shutil.copyfile(left, indexes[-1])
            return {"GIT_INDEX_FILE": str(indexes[-1])}

        try:
            shutil.copyfile(Path(git_dir) / "index", indexes[0])
            steps: list[tuple[str, ...]] = []
        except OSError:
            indexes[0].unlink(missing_ok=True)
            steps = [("read-tree", "HEAD")]
        steps += [("add", "--all"), ("write-tree",)]
        for step in steps:
            # The index the step before this one left: its last try's, which git answered.
            left = indexes[-1]
            left_s = TREE_WAIT_S - (reads.answered_s - answered_before_s)
            if left_s < LEAST_TRY_S:
                reads.run_out(f"git gave no answer in {_seconds(TREE_WAIT_S)}")
                return None
            try:
                found = reads.ask(*quiet, *step, wait_s=left_s, env_of_try=copy_index)
            except OSError:  # no room for the copy
                return None
            if found is None or not found.ok:
                return None
        return found.shown.strip() or None


def job_commits(runs: Sequence[Mapping[str, Any]]) -> list[str]:
    """A job's commits: each run's in run order, every commit once. The list starts again
    at a run that rewrote the job's commits (`rewrote`), which holds them all."""
    made: list[str] = []
    for run in runs:
        if run.get("rewrote"):
            made = []
        made += run.get("commits") or ()
    return list(dict.fromkeys(made))


def _wall_clock_row(runs: Sequence[Mapping[str, Any]]) -> int:
    """How many of `runs`, counted back from the last, ended as wall-clock cut-offs."""
    count = 0
    for one in reversed(runs):
        end = one.get("end") or {}
        if end.get("outcome") != "cut-off" or end.get("reason") != waiter.WALL_CLOCK:
            break
        count += 1
    return count


def _self_handoffs(runs: Sequence[Mapping[str, Any]]) -> int:
    """How many runs back ended with an unasked hand-off and no progress
    (`_self_handoff_runs`)."""
    return len(_self_handoff_runs(runs))


def _self_handoff_runs(runs: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The runs back, latest first, that ended with an unasked hand-off and no progress
    (`_made_progress`): a build job's run that left a new tree or work tree, or another
    run whose commits are known and not empty, breaks the row, and one whose tree or
    commits can't be read counts. A run whose progress git gave no answer about, gone on
    by its hand-off or its context stop, is stepped over: it neither counts nor breaks
    the row."""
    counted: list[Mapping[str, Any]] = []
    for one in reversed(runs):
        end = one.get("end") or {}
        made = _made_progress(one)
        if made is None and end.get("outcome") in GOES_ON_BY_HANDOFF:
            continue
        if end.get("outcome") != "left" or one.get("wrap_asked") or made:
            break
        counted.append(one)
    return counted


def _git_unread_words(job: queue_store.Job, runs: Sequence[Mapping[str, Any]],
                      commits: Mapping[str, Any],
                      env: Mapping[str, str] | None) -> str:
    """What the job is told when it fails `git-unread` at the last of `runs`: the row, why
    git was silent at this run, and the hand-offs of the row's runs that wrote one."""
    unread = commits.get("git_unread")
    said = unread.get("said") if isinstance(unread, Mapping) else None
    why = f" ({said})" if said else ""
    paths = [path for one in runs[-GIT_UNREAD_RUNS:]
             if (path := handoff_path(job, one, env)).is_file()]
    read = (f" Read their hand-offs first: {', '.join(str(one) for one in paths)}."
            if paths else " None of them wrote a hand-off.")
    return (f"failed ({GIT_UNREAD}: git gave no answer about its folder in "
            f"{GIT_UNREAD_RUNS} runs in a row{why}).{read}")


def _unchecked_words(run: Mapping[str, Any]) -> str | None:
    """The sentence a message about `run` gets when git left its commits unanswered:
    its branch too unless git read it."""
    if not left_unread(run, "commits"):
        return None
    what = "Its branch and commits weren't" if left_unread(run, "branch") else \
        "Its commits weren't"
    said = (run.get("git_unread") or {}).get("said") or "git gave no answer"
    return f"{what} checked: {said}."


def _unread_row(runs: Sequence[Mapping[str, Any]]) -> int:
    """How many runs back, in a row, went on by their hand-off or their context stop with
    a progress git gave no answer about (`_made_progress` None)."""
    count = 0
    for one in reversed(runs):
        end = one.get("end") or {}
        if end.get("outcome") not in GOES_ON_BY_HANDOFF or _made_progress(one) is not None:
            break
        count += 1
    return count


def _context_handoffs(runs: Sequence[Mapping[str, Any]]) -> int:
    """How many runs spent the verified context-hand-off counter.

    A record with `spent` false did not. A record with no `spent` key did, so a run
    from before that mark counts.
    """
    count = 0
    for run in runs:
        record = run.get("context_handoff")
        if not record:
            continue
        if isinstance(record, Mapping) and record.get("spent") is False:
            continue
        count += 1
    return count


def handoff_path(job: queue_store.Job, run: Mapping[str, Any],
                 env: Mapping[str, str] | None = None) -> Path:
    """A run's own hand-off file: `queue/<job id>/<run n>.md` beside the launch log."""
    return (state_dir(env) / "queue" / job.job_id / f"{run.get('n') or 1}.md").absolute()


def clear_handoff(job: queue_store.Job, run: Mapping[str, Any]) -> Path:
    """Make run `run`'s hand-off file ready before its launch, so that the run reads only
    what it writes itself: on a job's first run, its whole folder removed (a job given an
    ended or swept job's id never reads that job's files), else the run's own file; then
    the folder made. Returns the file's path; raises `OSError` when it can't."""
    path = handoff_path(job, run)
    if int(run.get("n") or 1) == 1:
        if path.parent.is_dir():
            shutil.rmtree(path.parent)
    elif path.is_file():
        path.unlink()
    files.private_dir(path.parent)
    return path


def sweep_handoffs(conn, *, env: Mapping[str, str] | None = None) -> int:
    """Remove each hand-off folder under `queue/` whose name no job in the store holds,
    as the sweep deletes the jobs: an id is compared without case, as Windows and macOS
    name folders. Returns how many went; a folder that can't be removed is left."""
    root = state_dir(env) / "queue"
    try:
        found = [p for p in root.iterdir() if p.is_dir()]
    except OSError:
        return 0
    held = {job.job_id.casefold() for job in queue_store.jobs(conn)}
    gone = 0
    for job_dir in found:
        if job_dir.name.casefold() in held:
            continue
        try:
            shutil.rmtree(job_dir)
        except OSError:
            continue
        gone += 1
    return gone


@dataclass(frozen=True)
class HandoffResult:
    """What a run's hand-off file's first line says: its `state` (`done`, `left` or
    `blocked`; None for no file, or a first line that names none of them) and, for
    `blocked`, the reason after it (`why`), when one is given."""

    state: str | None
    why: str | None = None


def handoff_result(job: queue_store.Job, run: Mapping[str, Any],
                   env: Mapping[str, str] | None = None) -> HandoffResult:
    """The state and blocked reason named by a run's hand-off first line. The file is
    read as UTF-8 with or without a byte-order mark, as Windows tools may write one."""
    try:
        with handoff_path(job, run, env).open(encoding="utf-8-sig") as handoff_fh:
            first = handoff_fh.readline().strip()
    except (OSError, UnicodeDecodeError):
        return HandoffResult(None)
    word, colon, rest = first.partition(":")
    if not colon or word.strip() != "state":
        return HandoffResult(None)
    state, separator, why = rest.strip().partition(":")
    state = state.strip()
    if state not in ("done", "left", "blocked"):
        return HandoffResult(None)
    return HandoffResult(state, why.strip() if separator and why.strip() else None)


def _held_behind(conn, job: queue_store.Job) -> list[queue_store.Job]:
    """The jobs not ended held behind `job` through any number of `after` links, in the
    order added."""
    open_states = [state for state in queue_store.STATES if state not in queue_store.ENDED]
    waiting = [j for j in queue_store.jobs(conn, open_states) if j.seq != job.seq]
    behind: list[queue_store.Job] = []
    seqs = {job.seq}
    grew = True
    while grew:
        grew = False
        for other in waiting:
            if other in behind:
                continue
            if any(b.get("seq") in seqs for b in other.settings.get("after") or []):
                behind.append(other)
                seqs.add(other.seq)
                grew = True
    return sorted(behind, key=lambda j: j.seq)


def _after_needs(job: queue_store.Job) -> str | None:
    """The class of the notice that `job` waits on a job that failed or that no job has:
    a lead for a job with no round step whose submitter named itself, as it will not
    run; else the tender."""
    if notice_needs.step_of(job) is None and notice_needs.named_itself(job):
        return queue_store.NEEDS_LEAD
    return queue_store.NEEDS_TENDER


def _held_behind_words(conn, job: queue_store.Job) -> str:
    behind = _held_behind(conn, job)
    if not behind:
        return "Held behind it: 0 job(s)."
    if queued_check.is_tick_check(job):
        return (f"Waiting on it: {len(behind)} job(s), first {behind[0].job_id}; a check "
                "the tick queued holds none of them. A landing released this way is "
                "refused at the finish gate, because no check has passed at the tip.")
    return f"Held behind it: {len(behind)} job(s), first {behind[0].job_id}."


def notices(conn, job: queue_store.Job, text: str, key: str, *,
            needs: str | None, behind: bool = False,
            extra: Mapping[str, Any] | None = None) -> list[queue_store.NewEvent]:
    """The notice event `text` makes, kept once by `key` and classed by `needs`
    (`queue_store.NEEDS_VALUES`): to `job`'s notify name and, with `behind` for a
    notice that needs a lead, to the notify name of every chain with a job held behind
    it, its detail laid over with `extra`. With nobody to tell, its names are empty and
    the event keeps the text."""
    names: list[str] = []
    if job.notify:
        names.append(job.notify)
    if behind and needs == queue_store.NEEDS_LEAD:
        for other in _held_behind(conn, job):
            if other.notify and other.notify not in names:
                names.append(other.notify)
    return [queue_store.notice(names, text, key, needs=needs, extra=extra)]


def _add_notices(conn, job: queue_store.Job, text: str, key: str, *,
                 needs: str | None, extra: Mapping[str, Any] | None = None) -> None:
    for event in notices(conn, job, text, key, needs=needs, extra=extra):
        queue_store.add_event(conn, job, event.kind, event.detail,
                              once_key=event.once_key)


def teller_api() -> Any | None:
    """comms' teller (`tell`, `retry_told`), or None: comms not installed, or loading
    without the teller's interface."""
    if TELLER_INTERFACE is None:
        return None
    from moxi import modules

    if not modules.available("comms"):
        return None
    found = modules.load("comms", interface=TELLER_INTERFACE)
    return found.api if found.ok else None


def _teller(teller: Any) -> Any:
    return teller_api() if teller is ... else teller


def heads_up_offered(teller: Any) -> bool:
    """Whether `teller` is comms' at `HEADS_UP_INTERFACE`, which takes `heads_up`."""
    from moxi import modules

    if teller is None or not modules.available("comms"):
        return False
    found = modules.load("comms", interface=HEADS_UP_INTERFACE)
    return found.ok and found.api is teller


def teller_key(event: queue_store.QueueEvent) -> tuple[str, str, str]:
    """The teller's key for the notice `event`: `("queue", <id>, <at>)`, the
    `queue_events` row's `id` and `at` columns (its time, UTC to the microsecond)."""
    return (KEY_SEGMENT, str(event.id), event.at)


def tell_notices(conn, teller: Any, *, retry: bool = True,
                 seq: int | None = None, guard: Callable[..., Any] | None = None) -> int:
    """Tell every notice not yet told (only job `seq`'s when given) through comms'
    teller, each once, keyed by its event; first, with `retry`, the teller's own tries
    again of the queue's sends. Returns how many were told. A send the teller ends
    without a post is written as a `notice-refused` event and counts as told; a tell that
    raises before its key is written leaves the notice for the next tick. Without a
    teller nothing is sent: each notice's `told` reads `not-sent`. With `guard` (the
    tick's `_Tick._tell_guarded`), each notice of a job is told through it in act
    `notice`, so one that faults is kept on its job and the rest are told."""
    if teller is not None and retry:
        try:
            for told in teller.retry_told(MODULE, prefix=(KEY_SEGMENT,)):
                _record_told(conn, told)
        except Exception:  # noqa: BLE001 -- the teller's record unreadable: next tick
            pass
        _read_trying(conn, teller)
    count = 0
    heads_up: dict[str, bool] = {}
    for event in queue_store.untold(conn, seq):
        if guard is not None and event.job_seq:
            told = guard(int(event.job_seq), _tell_through, conn, teller, event,
                         heads_up)
        else:
            told = _tell_one(conn, teller, event, heads_up)
        count += told is True
    return count


def _tell_through(conn, teller: Any, event: queue_store.QueueEvent,
                  heads_up: dict[str, bool]) -> bool:
    """`_tell_one`, looked up as it is called (a test replaces it), through the tick's
    guard."""
    return _tell_one(conn, teller, event, heads_up)


def _tell_one(conn, teller: Any, event: queue_store.QueueEvent,
              heads_up: dict[str, bool]) -> bool:
    """Tell notice `event` (`tell_notices`); True when it counts as told. `heads_up`
    keeps, for the pass, whether the teller takes a heads-up."""
    names = [str(n) for n in event.detail.get("to") or []]
    text = str(event.detail.get("text") or "")
    needs = queue_store.needs_of(event)
    if needs is queue_store.NEEDS_NOTHING:
        queue_store.set_told(conn, event.id, {"state": "not-sent",
                                              "why": NEEDS_NOTHING_WHY})
        return False
    if teller is None:
        queue_store.set_told(conn, event.id, {
            "state": "not-sent", "why": "comms is not installed, or offers no teller"})
        return False
    key = teller_key(event)
    owner = _owner_name(teller)
    if owner and needs == queue_store.NEEDS_TENDER:
        # The tender alone hears it; with none named, the names do.
        names = []
    options: dict[str, Any] = {}
    if isinstance(event.detail.get("heads_up"), str) and names:
        if "offered" not in heads_up:
            heads_up["offered"] = heads_up_offered(teller)
        if heads_up["offered"]:
            options["heads_up"] = event.detail["heads_up"]
    try:
        told = teller.tell(MODULE, SENDER, key, names, text, split=True,
                           to_queue_owner=True, retry_reserved=True,
                           why_nobody="no queue owner or named recipient", **options)
    except ValueError:
        return _tell_each(conn, teller, event, names, text, owner=owner,
                          options=options)
    except Exception:  # noqa: BLE001 -- nothing written: told at the next tick
        return False
    _record_told(conn, told, event, owner=owner)
    return True


def _tell_each(conn, teller: Any, event: queue_store.QueueEvent, names: Sequence[str],
               text: str, *, owner: str, options: Mapping[str, Any] | None = None) -> bool:
    """Tell `event` to each name on its own, under the event's key and the name, when
    one tell to them all raised `ValueError`: a name comms would refuse is logged as
    refused and the rest are told. False when a tell raised before its key was written,
    so the event stays untold for the next tick."""
    states: list[str] = []
    owner_state = "not-configured"
    if owner:
        try:
            told = teller.tell(MODULE, SENDER, (*teller_key(event), "owner"), None, text,
                               split=True, to_queue_owner=True, retry_reserved=True,
                               why_nobody="no queue owner configured")
        except Exception:  # noqa: BLE001 -- nothing written: next tick tries the event
            return False
        owner_state = str(getattr(told, "state", "") or "")
        states.append(owner_state)
    for name in names:
        key = (*teller_key(event), name)
        try:
            told = teller.tell(MODULE, SENDER, key, [name], text, split=True,
                               to_queue_owner=False, retry_reserved=True,
                               why_nobody="the named recipient did not resolve",
                               **dict(options or {}))
        except ValueError as exc:
            _refused(conn, event, [name], "refused", None, str(exc))
            states.append("refused")
            continue
        except Exception:  # noqa: BLE001 -- nothing written for this name
            return False
        states.append(str(getattr(told, "state", "") or ""))
        for send in getattr(told, "sends", ()) or ():
            if getattr(send, "state", None) in ENDED_WITHOUT_POST:
                _refused(conn, event, list(getattr(send, "to", ()) or ()), send.state,
                         getattr(send, "code", None), getattr(send, "why", None))
    state = ("sent" if all(x == "sent" for x in states) else
             "trying" if "trying" in states else "incomplete")
    queue_store.set_told(conn, event.id, {
        "key": list(teller_key(event)), "state": state, "each": True,
        "resolved": owner_state == "sent" if owner else "sent" in states,
        "owner": {"name": owner, "state": owner_state},
    })
    return True


def _read_trying(conn, teller: Any) -> None:
    """Read again, from the teller's records, each notice it last said was `trying`, so
    a send it ended outside this process (a waiter's, or past its bound) is still kept
    and, ended without a post, logged."""
    reader = getattr(teller, "told_records", None)
    if reader is None:
        return
    for event in queue_store.trying(conn):
        key = tuple((event.told or {}).get("key") or teller_key(event))
        try:
            found = reader(MODULE, key=key) if not (event.told or {}).get("each") else \
                reader(MODULE, prefix=key)
        except Exception:  # noqa: BLE001 -- the record unreadable: read at the next tick
            continue
        if not (event.told or {}).get("each"):
            for told in found:
                _record_told(conn, told, event)
            continue
        states = [str(getattr(told, "state", "") or "") for told in found]
        for told in found:
            for send in getattr(told, "sends", ()) or ():
                if getattr(send, "state", None) in ENDED_WITHOUT_POST:
                    _refused(conn, event, list(getattr(send, "to", ()) or ()),
                             send.state, getattr(send, "code", None),
                             getattr(send, "why", None))
        if states and "trying" not in states:
            queue_store.set_told(conn, event.id, {
                **dict(event.told or {}),
                "state": "sent" if all(x == "sent" for x in states) else "incomplete"})


def _record_told(conn, told: Any, event: queue_store.QueueEvent | None = None, *,
                 owner: str | None = None) -> None:
    """Keep the teller's state on the notice it tells, and a `notice-refused` event for
    each send it ended without a post."""
    key = tuple(getattr(told, "key", ()) or ())
    if event is None:
        if len(key) < 2 or key[0] != KEY_SEGMENT or not str(key[1]).isdigit():
            return
        event = queue_store.get_event(conn, int(key[1]))
        if event is None:
            return
        if (event.told or {}).get("each"):
            # One name's key of a notice told name by name: its refusals are logged here,
            # and `_read_trying` reads the names together for the notice's own state.
            _refused_sends(conn, event, told)
            return
    state = str(getattr(told, "state", "") or "")
    before = dict(event.told or {})
    owner = str(owner if owner is not None else
                (before.get("owner") or {}).get("name") or "")
    sends = list(getattr(told, "sends", ()) or ())
    recipient_states: list[dict[str, str]] = []
    owner_reached = False
    for send in sends:
        send_state = str(getattr(send, "state", "") or "")
        deliveries = getattr(send, "deliveries", {}) or {}
        for name in getattr(send, "to", ()) or ():
            name = str(name)
            if owner and name == owner and send_state == "sent":
                owner_reached = True
            recipient_states.append({"name": name,
                                     "state": str(deliveries.get(name) or send_state)})
    owner_state = next((one["state"] for one in recipient_states
                        if owner and one["name"] == owner),
                       str((before.get("owner") or {}).get("state") or
                           ("not-configured" if not owner else state)))
    copies = [one for one in recipient_states if not owner or one["name"] != owner]
    resolved = (owner_reached if owner else
                any(str(getattr(send, "state", "")) == "sent" for send in sends))
    with store.writing(conn):
        queue_store.set_told(conn, event.id, {
            "key": list(key) or list(teller_key(event)), "state": state,
            "resolved": resolved,
            "owner": {"name": owner, "state": owner_state}, "copies": copies,
        })
        _refused_sends(conn, event, told)


def _refused_sends(conn, event: queue_store.QueueEvent, told: Any) -> None:
    """A `notice-refused` event for each send of `told` that ended without a post."""
    for send in getattr(told, "sends", ()) or ():
        send_state = getattr(send, "state", None)
        if send_state in ENDED_WITHOUT_POST:
            _refused(conn, event, list(getattr(send, "to", ()) or ()), send_state,
                     getattr(send, "code", None), getattr(send, "why", None))


def _owner_name(teller: Any) -> str:
    read = getattr(teller, "queue_owner", None)
    if read is None:
        return ""
    try:
        return str(read() or "")
    except Exception:  # noqa: BLE001 -- the send records the unreadable owner policy
        return ""


def _refused(conn, event: queue_store.QueueEvent, names: Sequence[str], state: str,
             code: str | None, why: str | None) -> None:
    with store.writing(conn):
        if queue_store.get_event(conn, event.id) is None:
            return
        job = queue_store.get(conn, event.job_seq) if event.job_seq else None
        queue_store.add_event(conn, job, "notice-refused", {
            "event": event.id, "to": list(names), "state": state, "code": code,
            "words": why}, once_key=f"notice-refused:{event.id}:{','.join(names)}")


def _run_log(request_id: str | None, env: Mapping[str, str] | None) -> str:
    return str(targets.run_log(request_id or "", env))


def _log_tail(request_id: str | None, env: Mapping[str, str] | None) -> list[str]:
    """The non-empty lines of the tail of a run's log; none without a request id."""
    if not request_id:
        return []
    from . import brief

    return brief._log_lines(str(request_id), env)  # noqa: SLF001 -- the one tail read


def _past_size(exc: BaseException) -> bool:
    """Whether a launch was refused for a size past a limit `common.check_sizes`
    keeps: the launch log's cap (`store.TooLarge`) or the system's (`common.TooLong`)."""
    from .compose import common

    return isinstance(exc, (store.TooLarge, common.TooLong))


def _words(exc: BaseException) -> str:
    problem = getattr(exc, "problem", None)
    return str(problem or exc or type(exc).__name__)


# -- a queued run's waiter --------------------------------------------------------------


def _entry_limit(job: queue_store.Job) -> Mapping[str, object] | None:
    """The limit rule of `job`'s run's rotation entry, as presets.toml reads now;
    None when the entry or its rule can't be read."""
    name = (job.last_run or {}).get("entry") or job.entry
    if not name:
        return None
    try:
        item = next((e for e in rotation.entries(presets.read()) if e.name == name),
                    None)
    except (ConfigError, OSError):
        return None
    return item.limit if item is not None else None


def on_run_end(conn, request_id: str, detail: Mapping[str, Any], *, lock: Path,
               room_api: Any = ..., teller: Any = ...,
               wait_s: float = SETTLE_WAIT_S,
               result_api: Any = ...) -> queue_store.Job | None:
    """A waiter's settling of its own job, once its run ended: under the queue's lock,
    waiting up to `wait_s` for it, else left to the next tick. Nothing for a launch no
    queued job made."""
    job = queue_store.of_request(conn, request_id)
    if job is None or job.request_id != request_id:
        return None
    try:
        with files.lock(lock, timeout_s=wait_s):
            job = queue_store.of_request(conn, request_id)
            if job is None or job.state not in ("launching", "running") \
                    or job.request_id != request_id:
                return None
            new = settle(conn, job, store.get(conn, request_id), detail,
                         room_api=room_api, limit=_entry_limit(job),
                         result_api=result_api)
    except files.LockTimeout:
        return None
    with pass_deadline.exit_after(NOTICE_TIMEOUT_S, "queue waiter notices",
                                  exit_code=codes.OK):
        tell_notices(conn, _teller(teller), retry=False, seq=job.seq)
    return new


def start_slot_waiter(request_id: str, *, env: Mapping[str, str] | None = None,
                      conn: Any = None) -> None:
    """Start a slot run's waiter, detached, and record its identity on the row as it is
    spawned, so a reap before the waiter records itself leaves the end to it. One that
    can't be started records nothing: the run then reads `lost` once it is gone."""
    from moxi import paths, proc

    from . import targets

    db = store.path(env)
    argv = [str(paths.script("moxi")), "launcher", "wait", request_id, "--db", str(db),
            "--slot"]
    try:
        pid = targets._spawn(argv, detached=True, output=_run_log(request_id, env),
                             env=dict(os.environ if env is None else env),
                             cwd=str(db.parent))
    except OSError:
        return
    ident = proc.identity(pid) if isinstance(pid, int) else None
    if conn is not None and ident is not None:
        store.add_values(conn, request_id, **{waiter.WAITER: {
            "pid": ident.pid, "started": ident.started}})


#: The state slots gives a registered slot with no session: what every slot reads when
#: no slots server answers.
SLOT_MISSING = "missing"


def listed_slot(row: store.LaunchRow) -> tuple[bool, Any]:
    """Launch `row`'s slot as slots lists it now: (read, slot). `read` is False when
    slots could not read its slots this time (nothing can be said yet); `slot` is None
    when the listing has no such slot, or slots is not there to list it."""
    from . import slots

    try:
        found = slots.api()
        if found is None:
            return True, None
        listing = found.list_slots()
    except Exception:  # noqa: BLE001 -- a slots that can't answer: nothing read
        return False, None
    if listing is None or not getattr(listing, "ok", False):
        return False, None
    for slot in getattr(listing, "slots", ()):
        if str(getattr(slot, "number", "")) == str(row.slot):
            return True, slot
    return True, None


def _slot_live(slot: Any) -> bool:
    return (slot is not None and getattr(slot, "state", SLOT_MISSING) != SLOT_MISSING
            and not getattr(slot, "crashed", False))


def slot_server_answers(row: store.LaunchRow) -> bool:
    """Whether the slots server of launch `row`'s slot still answers: slots lists the
    run's slot with a session (not `missing`, which is how every registered slot reads
    with no server up) and not crashed. False without slots, when slots can't list its
    slots, or when the run's slot is not listed."""
    read, slot = listed_slot(row)
    return read and _slot_live(slot)


def pane_now(conn, row: store.LaunchRow) -> tuple[str, store.LaunchRow | None]:
    """What the slots' listing says of the harness of slot row `row`, which recorded no
    pid: `unread` (slots could not read its slots: ask again), `gone` (the slot has no
    session or crashed, or slots is not there: its server went down, so no end was
    seen), `ended` (the slot answers and its run pane is dead or is no longer the row's:
    an end seen), or `running` with the row, the run pane's pid and start time now
    written on it."""
    from moxi import proc

    read, slot = listed_slot(row)
    if not read:
        return "unread", None
    if not _slot_live(slot):
        return "gone", None
    same = row.pane_id is None or getattr(slot, "pane_id", None) == row.pane_id
    pid = getattr(slot, "pane_pid", None) if same else None
    ident = proc.identity(int(pid)) if pid else None
    if ident is None:
        return "ended", None
    store.set_facts(conn, row.request_id, pid=ident.pid, pid_started=ident.started)
    return "running", store.get(conn, row.request_id)


def follow_slot(request_id: str, *, db: str,
                after: Callable[[Any, str, dict], Any] | None = None,
                poll_s: float = SLOT_POLL_S,
                watch: Callable[[Any, str], Callable[[Any], None] | None] | None = None
                ) -> int:
    """`moxi launcher wait REQUEST_ID --slot`: record this waiter on the row, wait while
    the slot run's session runs, write the run's one `ended` event, then
    `after(conn, request_id, end)`. Seeing the harness gone, it then reads the slot from
    slots: only with the slot still listed with a session and not crashed (its slots
    server answers) does it write the end, with `slot` true and no status. With the server
    gone (a crash or a restart, when slots lists every slot `missing`), or slots unable to
    read its slots, it writes nothing and settles nothing, and the run reads `lost`.

    A row that recorded no pid has its harness's pid read from the slot's run pane and
    written on it (`pane_now`); until one is read the waiter writes no end from the row,
    only from the pane: a run pane dead or replaced while its server answers is an end
    seen, a server gone is not. At the row's wall-clock bound, read at each poll, it ends
    the harness's tree from the pid in the slot (never by `exit-session`) and writes the
    end with its cause; once its watch says a build job's run is idle past its stop
    (`waiter.stop_due`) it ends it the same way (`end_at_stop`). Each end is written
    through `waiter.write_end`, which tries again while the launch log is busy; one it
    could not write in `waiter.END_WRITE_S` is said in one line and the waiter exits
    `waiter.UNWRITTEN`. The end is written before the settling, so a waiter that can't
    take the lock, or meets a busy log there, leaves it for the next tick (`waiter.after_end`).
    `watch(conn, request_id)`, when given, makes
    the watch called with the row at each poll while the run lives (`wrapup.watch`)."""
    from moxi import proc

    conn = store.connect(db)

    def reopen():
        return store.connect(db)

    try:
        me = proc.identity(os.getpid())
        store.add_values(conn, request_id, **{waiter.WAITER: {
            "pid": os.getpid(), "started": me.started if me is not None else None}})
        end: dict[str, Any] | None = None
        watching = watch(conn, request_id) if watch is not None else None
        while True:
            row = store.get(conn, request_id)
            if row is None or row.state == "failed":
                break
            if not row.pid:
                seen, found = pane_now(conn, row)
                if seen == "unread":
                    time.sleep(poll_s)
                    continue
                if seen != "running" or found is None:
                    if seen == "ended" and waiter.ended_event(conn, request_id) is None:
                        end = _write_slot_end(conn, request_id, reopen=reopen)
                    break
                row = found
            if not live.alive(row):
                if waiter.ended_event(conn, request_id) is None and slot_server_answers(row):
                    end = _write_slot_end(conn, request_id, reopen=reopen)
                break
            if waiter.past_bound(row):
                end = end_at_bound(conn, row, by=waiter.WAITER,
                                   extra=waiter.in_hand_in(watching), reopen=reopen)
                break
            if watching is not None:
                watching(row)
                if (stop := waiter.stop_due(watching)) is not None:
                    end = end_at_stop(conn, row, stop, reopen=reopen)
                    break
            time.sleep(poll_s)
        if end is not None:
            waiter.after_end(after, conn, request_id, end)
        return codes.OK
    except waiter.EndUnwritten as exc:
        waiter.say(str(exc))
        return waiter.UNWRITTEN
    finally:
        conn.close()


def _write_slot_end(conn, request_id: str, *,
                    reopen: Callable[[], Any] | None = None) -> dict[str, Any]:
    """Write a slot run's one `ended` event, as its waiter saw it: no status, through
    `waiter.write_end`."""
    end = {"status": None, "signal": None, "slot": True, "at": store.now()}
    return waiter.write_end(conn, request_id, end, reopen=reopen)


# -- queue list ----------------------------------------------------------------------------


def _file_stamp(path: Path) -> tuple[int, int] | None:
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


def queue_stamps(env: Mapping[str, str] | None = None) -> tuple[tuple[int, int] | None,
                                                                 tuple[int, int] | None]:
    """`(queue-room stamp, presets stamp)`, each `(mtime_ns, size)` or None when absent."""
    return _file_stamp(state_dir(env) / ROOM_NAME), _file_stamp(presets.path(env))


def read_room(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    try:
        held = json.loads((state_dir(env) / ROOM_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return held if isinstance(held, dict) else {}


def wrap_marks_note(item: rotation.Entry, found: presets.Presets | None = None, *,
                    links: frozenset[str] | None = None,
                    host: str | None = ...) -> str | None:
    """One line saying why `item`'s `wrap_marks` can't reach its runs, or None when it
    has no `wrap_marks` or a wrap-up steer can reach them."""
    limit = item.limit or {}
    if not limit.get("wrap_marks"):
        return None
    if item.harness not in catalog.HARNESSES:
        return None
    if catalog.traits(item.harness).turns == "none":
        return f"wrap_marks can't reach its runs: {item.harness} runs without turns"
    own_links = catalog.linked(item.harness)
    if own_links is not None and "turns" not in own_links:
        return f"wrap_marks can't reach its runs: {item.harness} runs without turns"
    from . import compose

    installed = compose.installed() if links is None else links
    if "turns" not in installed:
        return "wrap_marks can't reach its runs: turns is not installed"
    if item.harness == "codex" and item.target == "headless":
        host_path = compose.host_script() if host is ... else host
        if not host_path:
            reason = presets.codex_host_refusal()
            return ("wrap_marks can't reach its runs: turns' Codex host can't start here"
                    + (f" ({reason})" if reason else ""))
        values: dict[str, object] = {"target": item.target}
        if found is not None and item.preset:
            kind, _, name = item.preset.partition(".")
            held = found.table(kind).get(name) if kind in presets.KINDS and name else None
            if held is not None and held.values.get("identity"):
                values["identity"] = held.values["identity"]
        ctx = compose.Context(request_id="", modules=installed, host=host_path)
        try:
            chosen_mode, _ = compose.codex.mode(values, ctx)
        except compose.NotYet:
            chosen_mode = "exec"
        if chosen_mode != "host":
            return "wrap_marks can't reach its runs: headless Codex runs as codex exec"
    return None


def _running_facts(conn: Any, job: queue_store.Job) -> dict[str, Any]:
    """Facts of a running job's current run, enriched from its launch row when present."""
    last_run = job.last_run or {}
    request_id = last_run.get("request_id") or job.request_id
    row = store.get(conn, request_id) if (conn is not None and request_id) else None
    row_values = row.values if (row is not None and isinstance(row.values, Mapping)) else {}
    model = row_values.get("model") or job.settings.get("model")
    session_id = row.session_id if row is not None else None
    run_harness = (row.harness if row is not None else None) or last_run.get("harness")
    since = (last_run.get("started_at")
             or (row.created_at if row is not None else None)
             or job.updated_at)
    return {
        **job.as_json(),
        "model": str(model) if isinstance(model, str) and model else None,
        "session_id": session_id,
        "run_harness": str(run_harness) if isinstance(run_harness, str) and run_harness else None,
        "since": str(since) if since else None,
        "ends_by": str(last_run["ends_by"]) if last_run.get("ends_by") else None,
        "bound_s": last_run.get("bound_s") if isinstance(last_run.get("bound_s"), int)
        and not isinstance(last_run.get("bound_s"), bool) else None,
        "bound_from": str(last_run["bound_from"]) if last_run.get("bound_from") else None,
        "ended_by_hand": bool(last_run.get("ended_by_hand")),
        "wrap": (dict(last_run["wrap"])
                 if isinstance(last_run.get("wrap"), Mapping) else None),
    }


def listing(*, env: Mapping[str, str] | None = None, room_api: Any = ...,
            levels: levels_read.Reader | None = None) -> queue.Said:
    """`queue list`: each rotation entry, then the jobs running, waiting in pick order
    with their reasons, positions and projects, and the last ended. The waiting jobs walk
    as the pick walks them: by the level each stands at (`levels`, read from the
    installed rounds when left out, once the launch log is closed), its rank,
    continuations before waiting jobs, each urgent first, then by `queue first`'s order
    and added order; a held job by the group it waits in; that order merged project by
    project (`queue_store.shared_order`, the projects read once, `share.read`). Only the
    jobs not ended and the last `LIST_ENDED` ended ones are read (`queue_store.jobs`,
    `queue_store.last_ended`). Writes nothing."""
    lines: list[str] = ["entries:"]
    entries_data: list[dict[str, Any]] = []
    presets_error: str | None = None
    try:
        found = presets.read(env=env)
        items = rotation.entries(found)
    except (ConfigError, OSError) as exc:
        found, items = None, []
        presets_error = str(exc)
        lines.append(f"  presets.toml can't be read: {exc}")
    answers = read_room(env)
    from . import wrapup

    checker = room.rule_checker(room_api)
    held_by_seq: dict[int, tuple[str, str]] = {}
    held_ends_by_seq: dict[int, str] = {}
    held_screen_by_seq: dict[int, str] = {}
    wrap_by_seq: dict[int, str] = {}
    conn = None
    try:
        try:
            conn = store.connect(env=env, create=False)
        except core_store.StoreError as exc:
            if isinstance(exc, core_store.StoreTooNew):
                raise
            conn = None
        jobs = [] if conn is None else queue_store.jobs(conn, queue_store.OPEN)
        ended = [] if conn is None else queue_store.last_ended(conn, LIST_ENDED)
        for item in items:
            checked = (rotation.check_entry(item, found, check_rule=checker)
                       if found is not None else [])
            problems = [p.problem for p in checked if p.level == presets.ERROR]
            warnings = [p.problem for p in checked if p.level != presets.ERROR]
            wrap_note = wrap_marks_note(item, found)
            is_pulled = room.pulls(item.harness, api=room_api)
            count = sum(1 for j in jobs if j.entry == item.name
                        and j.state in ("launching", "running"))
            answer = answers.get(item.name)
            room_expected = (room.expected(answer["room_at"])
                             if answer and answer.get("room_at") is not None else None)
            said = ("room" if answer and answer.get("has_room") else
                    f"no room: {answer.get('why') or answer.get('reason')}" if answer else
                    "unread")
            if room_expected:
                said += f", room expected {room_expected}"
                if not is_pulled:
                    said += " (early clear shows after a run by hand)"
            where = "in rotation" if item.in_rotation else "out of rotation"
            line = (f"  {item.name}  {item.harness}, {where}, running {count} of "
                    f"{item.max_running}, {said}, wall clock {item.wall_clock_s} s")
            if problems:
                line += "; refused: " + "; ".join(problems)
            if warnings:
                line += "; warning: " + "; ".join(warnings)
            if wrap_note:
                line += "; " + wrap_note
            lines.append(line)
            entries_data.append({
                **item.as_json(),
                "has_rule": item.has_rule,
                "running": count,
                "answer": answer,
                "room_expected": room_expected,
                "pulled": is_pulled,
                "refused": problems,
                "warnings": warnings,
                "wrap_marks_note": wrap_note,
            })
        if not items:
            lines.append("  none: agent jobs need a rotation entry; command jobs need none")
        running = [j for j in jobs if j.state in ("launching", "running")]
        count_words = {j.seq: counting.words(j) for j in running}
        found_counts = counting.tally(
            [counting.seat_of(j) for j in running if j.is_command],
            counting.caps(_settings()))
        running_data = [{**_running_facts(conn, j), "count": count_words[j.seq]}
                        for j in running]
        held_bound_s = _listing_held_screen_end_s()
        for j in running:
            relevant = [e for e in queue_store.events(conn, j.seq)
                        if e.kind in ("held-screen", "held-screen-cleared")
                        and e.detail.get("request_id") == j.request_id]
            if relevant and relevant[-1].kind == "held-screen":
                detail = relevant[-1].detail
                held_by_seq[j.seq] = (str(detail.get("screen", "")),
                                      str(detail.get("at", "")))
                if held_bound_s:
                    try:
                        due = store.parse_time(str(detail.get("at", ""))) \
                            + timedelta(seconds=held_bound_s)
                    except (TypeError, ValueError):
                        due = None
                    ends_by = (j.last_run or {}).get("ends_by")
                    wall_first = False
                    if due is not None and ends_by:
                        try:
                            wall_first = due >= store.parse_time(str(ends_by))
                        except (TypeError, ValueError):
                            wall_first = False
                    if due is not None and not wall_first:
                        held_ends_by_seq[j.seq] = store.stamp(due)
            words = wrapup.warning(j)
            if words:
                wrap_by_seq[j.seq] = words
        for j in ended:
            if j.reason != "held-screen":
                continue
            for e in queue_store.events(conn, j.seq):
                if e.kind == wrapup.HELD_ENDED_EVENT \
                        and e.detail.get("request_id") == j.request_id:
                    held_screen_by_seq[j.seq] = str(e.detail.get("screen", ""))
    finally:
        if conn is not None:
            conn.close()
    placed = _listed_levels(jobs, levels)
    projects = share.read(jobs)
    waiting = queue_store.shared_order(
        (j for j in jobs if j.state in queue_store.PICKABLE or (
            j.state == "held"
            and (j.settings.get("held_from") or "waiting") in queue_store.PICKABLE)),
        placed, projects)
    pos = queue_store.positions(jobs, placed, projects)
    lines.append(f"running: {counting.header(found_counts)}")
    lines += [f"  {j.job_id}  on {j.entry}, {_job_kind(j)}, "
              + ("no folder held" if j.is_command and not j.place and not holds_place(j)
                 else f"folder {j.cwd}") + ", "
              f"since {times.moment(j.updated_at, show_seconds=True)}"
              + (f", ends by {times.moment(j.last_run['ends_by'], show_seconds=True)}"
                 if (j.last_run or {}).get("ends_by") else "")
              + (f", held at {held_by_seq[j.seq][0]} since "
                 f"{times.moment(held_by_seq[j.seq][1], show_seconds=True)}"
                 if j.seq in held_by_seq else "")
              + (f", ends {times.moment(held_ends_by_seq[j.seq], show_seconds=True)}"
                 if j.seq in held_ends_by_seq else "")
              + (f", {wrap_by_seq[j.seq]}" if j.seq in wrap_by_seq else "")
              + (f"; {count_words[j.seq]}"
                 if count_words[j.seq] not in (None, counting.IN_COUNT) else "")
              for j in running] or ["  none"]
    lines.append("waiting:")
    lines += [f"  {j.job_id}  {j.state}"
              + (f", {placed[j.seq].said}" if placed[j.seq].said else "")
              + (", urgent" if j.urgent else "")
              + (", first" if j.first_rank is not None else "")
              + (f", position {pos[j.seq]} of {len(pos)}" if j.seq in pos
                 else ", no position")
              + f", work {j.work}, {_job_kind(j)}"
              + f", project {projects.of.get(j.seq) or share.NO_PROJECT}"
              + (f": {_listed_reason(j, placed)}" if _listed_reason(j, placed) else "")
              for j in waiting] or ["  none"]
    lines.append("ended:")
    lines += [f"  {j.job_id}  {j.state}, {_job_kind(j)}"
              + (f" ({j.reason})" if j.reason else "")
              + (f" at {held_screen_by_seq[j.seq]}"
                 if j.seq in held_screen_by_seq else "")
              + (f" at {times.moment(j.ended_at, show_seconds=True)}" if j.ended_at else "")
              for j in ended] or ["  none"]
    data = {"outcome": "listed", "entries": entries_data, "presets_error": presets_error,
            "counts": found_counts.as_json(),
            "running": running_data,
            "waiting": [{**j.as_json(), "position": pos.get(j.seq),
                         "moved_first": j.first_rank is not None,
                         "urgent": j.urgent, "reason": _listed_reason(j, placed),
                         "level": placed[j.seq].level, "rank": placed[j.seq].rank,
                         "level_read": placed[j.seq].read,
                         "project": projects.of.get(j.seq)} for j in waiting],
            "walked": len(pos),
            "ended": [j.as_json() for j in ended]}
    return queue.Said(tuple(lines), data)


def _listed_levels(jobs: Sequence[queue_store.Job],
                   levels: levels_read.Reader | None) -> dict[int, levels_read.Placed]:
    """Where each waiting, held or continuing job of `jobs` stands, as the pick reads it."""
    reader = levels if levels is not None else levels_read.Reader()
    return reader.place([j for j in jobs if j.state in ("waiting", "held", "continuing")])


def _listed_reason(job: queue_store.Job,
                   placed: Mapping[int, levels_read.Placed]) -> str | None:
    """Why a listed job waits: the walk's words for a parked or unread job that is not
    held by hand, else its stored reason."""
    found = placed.get(job.seq)
    if found is not None and not found.walks and job.state != "held":
        return found.reason
    return job.reason


def _job_kind(job: queue_store.Job) -> str:
    """The harness column and command preview one queue-list row shows."""
    if job.is_command:
        return "command " + queue.command_line(job.command[:3])
    return queue._harness_words(job.harnesses)


# -- the timer's command -------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-launcher-queue`: one tick, its lines printed."""
    done = tick()
    for line in done.lines:
        print(line)
    sys.stdout.flush()
    return done.exit_code


__all__ = ["ACTS",
           "BACKGROUND_STOPPED",
           "CLAUDE_STABLE_PREFIX_FLAG", "CONTEXT_HANDOFF", "CONTEXT_HANDOFFS",
           "CONTEXT_HANDOFFS_DEFAULT", "ENDED_WITHOUT_POST", "HELD_SCREEN_END",
           "HELD_SCREEN_END_DEFAULT", "HOLDS",
           "HOLDS_ACTS",
           "LOCK_NAME",
           "NAMED_ACTS",
           "NOT_STALLS",
           "NO_ENTRY",
           "NO_ENTRY_EVERY_MINUTES",
           "NO_ENTRY_FIRST_MINUTES",
           "PASS_STEPS",
           "REUSE_REFUSALS", "ROOM_NAME", "SETTLE_WAIT_S", "SLOT_POLL_S", "SPAWN_GRACE_S",
           "STAMP_NAME",
           "TREE_WAIT_S",
           "WAIT_KEYS",
           "WALL_CLOCK_CUTOFFS", "WALL_CLOCK_CUTOFFS_DEFAULT", "TELLER_INTERFACE",
           "HEADS_UP_INTERFACE",
           "FAULT",
           "FAULT_PASSES",
           "Fault",
           "HandoffResult",
           "MARKED_RUNS",
           "MARKED_RUNS_DEFAULT",
           "MARKED_RUN_BOUND",
           "MARK_TURNS_INTERFACE",
           "MARK_USAGE_INTERFACE",
           "MERGE_WAIT_S",
           "MarkChoice",
           "MarksFired",
           "NEEDS_NOTHING_WHY",
           "NOTICE_PURPOSE",
           "QUEUE_STOP_AT",
           "QUEUE_STOP_AT_BY_HARNESS",
           "QUEUE_STOP_PURPOSE",
           "QUEUE_WARN_AT",
           "Ticked",
           "act_of",
           "background_stopped",
           "began_on",
           "bound_for", "cause",
           "clear_handoff", "context_handoffs", "end_at_bound",
           "end_of", "follow_slot", "handoff_path", "handoff_result", "held_place",
           "held_screen_end_s",
           "job_commits",
           "job_place", "launch_request", "left_unread", "listing", "lock_path", "main",
           "mark_choice",
           "marked_runs",
           "marks_fired",
           "marks_missing", "opencode_run_session_id",
           "notices",
           "off_branch", "on_run_end", "pre_merge", "queue_stamps", "queue_stop_at",
           "read_room", "read_stamp",
           "row_refused",
           "run_commits",
           "run_trees",
           "settle", "stamp_path",
           "store_unusable",
           "write_stamp",
           "heads_up_offered",
           "listed_slot", "pane_now", "slot_server_answers", "start_slot_waiter", "state_dir", "sweep_handoffs", "tell_notices", "teller_api", "teller_key",
           "tick", "uncommitted", "waiter_alive", "wall_clock_cutoffs",
           "start_work_tree", "work_tree",
           "worktree_baseline", "wrap_marks_note"]

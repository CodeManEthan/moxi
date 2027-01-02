"""One pass of the lander over a repo's queue (`step`): take members, build a candidate,
check it, read its CI, and land it.

Every pass reads the queue file and git afresh and does the next thing they call for,
so a lander killed anywhere is finished by the next one. The lander's records name it
`rounds` (`LANDER`). The lander holds a quiet-gate ticket around the whole call to
`step`, so every command and candidate check the pass starts inherits that ticket.

**Take** (`take`), in the waiting order (`queue_file.Queue.waiting`: band, level order,
rank, join line): a member at a level that runs alone, the first one, by itself, and only
while no batch runs (its batch recorded `alone`); else every old urgent member that waits
(marked urgent with no level, `queue_file.Member.old_urgent`), and no other; else every
member at a batched level. A member at the level that never runs is never taken. While
the queue is paused, only old urgent members and members whose level lands while paused
are taken. `take_batched` takes the same but never a member at a level that runs alone:
`stack`, `build_beside` and `stack_beside` take through it, so a member that runs alone
is built only on the target's head with no batch running. With no member at a level,
both take what was taken before levels: the urgent ones alone, else, unless paused,
every one.

**Build** the candidate on a local branch `queue-<B12>-<n>` (`BRANCH_PREFIX`) from its
base `B`, in the lander's own worktree `<worktree_dir>/<repo>/.queue`
(`place_of`), merging each member's joined tip `T` in turn with `git merge --no-ff` and
the finish's message, so each merge runs the repo's commit hooks. A member whose round
or build has ended, or whose branch moved off `T`, is recorded `left`. A member that
conflicts is ejected with the member before it whose change it conflicts with (or the
target, when none is); its merge is aborted and the rest go on.

**A merge that fails** with no conflict is aborted and the worktree put back on its
branch at the commit that merge began from (`checkout --force -B`, `clean -fd`), so
nothing a command committed in it stays under the next merge, every member tried first. A member is blamed only once another
build's merge went through at the same head in the same pass: one that failed on top of
another member is tried once more at the base `B` (not one past its time limit), and one
that goes through there waits for the next batch, uncounted. Every retry and trial is
made at `B` and dropped, the worktree detached at `B` again after it, whether it went
through or not. With members failed and none
merged, the merges of up to `MERGE_TRIALS_MAX` other waiting members are tried at `B`,
those not tried in this streak of failed passes first, each dropped, until one goes
through; a trial counts against nobody. A merge past its time limit, with none through,
makes no trials: each one would wait up to an hour before the stop is told. Then, with
a merge through: exit 1 with
`MERGE_HEAD` there is a hook's refusal, ejected with its output; past the time limit, the
member is held at once (`hold`, `cause: merge`, written before the cleanup the killed
git's `index.lock` may stop); any other failure is a `merge failed` event, held at the
`MERGE_FAILS_MAX`th in a row. With none through, the pass fails at `MERGE_STEP` with
git's words and nobody leaves; its stop goes to the leads of those builds too, at once
for a merge past its time limit. The candidate is the same commit after the trials as
before them. `B` is the target's head for an ordinary batch,
or the newest running batch's candidate when the project has an open
`batches_at_once` slot (beside a hunt, the newest running batch of the beside tree, for
urgent members). A stacked batch records that lower batch as `on`. Members are
batched only with members of the same target. No batch stacks on a split half or on a
batch with a red, cancelled or absent read. The batch is recorded `batch` (state
`built`) with its candidate, and each member's round log gets `queue.batch`.

**A round that can't be read** (no log, a log that can't be read, or git failing to
read the build's branch) keeps its member where it is: it isn't merged into a new batch,
its hold stays, and a batch that holds it doesn't move on or land in that pass, as with a
busy round lock (`_MemberUnread`). At the pass's end (`judge_reads`), where another
member's round was read in the pass, each such member gets a `merge failed` event of its
own (`unread`), held at the `MERGE_FAILS_MAX`th in a row (`hold`, `cause: merge`), and a
batch it was in ends at the next pass with the others as a survivors group; else the pass
fails at `ROUND_STEP` and nobody is blamed. A held member's round that can't be read is
only said. A round that is closed or dropped, an ended build and a moved branch leave as
before.

In a repo with `generated_files`, a merge whose every unmerged path is generated is
rebuilt (`rebuilding.rebuild`): the commands remake the generated files on the merged
sources and the merge is committed with them, and its `queue.batch` names every path the
rebuild staged as `rebuilt`. A later member's rebuild runs on the candidate with the
earlier members in it. A rebuild that fails gives the conflict's outcome: the merge is
aborted, the worktree cleaned of what git doesn't ignore (`git clean -fdq`), and the
member ejected for the conflict, the reason naming the failure and the record holding the
failing step's output. Before the worktree is reset for a batch, every process a killed
lander's rebuild left there is ended (`rebuilding.end_leftovers`); one that can't be
ended holds the build until a later pass, which says so.

In a repo with `settled_files`, a merge whose two sides both changed a path of them is
stopped before its commit, conflict or none, the project's own commands settle those files
there, and the merge is committed with what they wrote (`rebuilding.to_settle`,
`rebuilding.rebuild`), every such path named in `rebuilt` too. The candidate's build, the
carry and their trials all merge so (`merge_at`). A command that fails there is a failed
merge, judged apart from the others under **A merge that fails**: it counts against its
build only where the same commands went through for another merge at that head in that
pass and changed a file. A merge with nothing to settle, and a run that changed nothing,
show nothing about them. Without that, up to `MERGE_TRIALS_MAX` waiting builds whose merge
has files to settle are tried, until the commands change one's file; with none, nothing
is counted, the builds stay in the line, and the pass fails at `SETTLE_STEP`, told to
their leads too, while the builds that merged go on into their batch. A carry then leaves
its batch and green run as they are.

**Check**: push the candidate to the ref the repo's `ci.ref` gives the branch (the
branch's own name with no `ref`), so each batch has a ref of its own and the ref carries
a local branch of the same name. A push the publishing scan refuses ejects each member
whose joined tip or changed path the refusal names, and the batch ends to be rebuilt
without them. A refusal that names none (the scan's own, the network, a ruleset) is
tried again at the next pass, and a second pauses the queue with it as the reason. Then
the batch's local check starts (`start_local_check`): `ci.local` at the candidate, beside
the passes in a thread of the lander (`queue_ci.QueueCi.start_local`), in a worktree of
its own (`LOCAL_PLACE`) under a quiet ticket of its own, holding a place of the machine's
check lock like a check's run, its ticket ahead of every check's in line; its start is
recorded (`local check`). The first step of every pass, short ones too
(`resolve_local_check`), records its end: its result (`local`), a stalled line (`local
wait`), or `local check ended` with `why` for one that was stopped, gave way, could not
run, or ran at `M`; a failure counts as a red job `local`. A batch owes its check
(`owes_local`) while it has no result, or exactly one and that one red, and nothing lands
while it owes one; one lost with its lander, to an update or to a stalled line starts
anew at a later pass, and a lander that finds a check an ended lander left ends it first
(`sweep_local`). While it waits or runs, every step of the other batches goes on. A
repo with no `ci` setting has no CI to read a candidate by: the queue pauses, saying so.

**Read** CI each pass until it reads `green`, `red`, `cancelled`, or `absent` for
`ABSENT_S` after the push. A batch is read by the runs of its own recorded push.
Each `read` event carries the pass's clock as `at_s`. A pending gating job or matrix keeps the read pending, and
its `read` event names the gates still waited for. Once every gate has ended, green
stands at once while jobs that gate nothing still go. If a gate is red or cancelled,
the lander records a cancel of every run in the read that still goes, waits for those
runs to read completed, and only on a later pass reruns their failed and cancelled jobs.
An accepted cancel is asked again only after its recorded command bound; a refusal is
asked again on the next pass. A cancellation the lander recorded does not turn a gate
cancelled, while a gating job cancelled elsewhere does. A second red after the one rerun
takes the focused-retest path, after the same cancel and wait, once no red job is owed
its try (**Red**). An absent read ends the
batch, so the next pass pushes it again under the next batch number; a second absent in
a row pauses the queue. Rounds sets no limit on a pending gate; the CI's own job limits
end one. A read that fails
(`ci.ReadFailed`) is tried again at each pass, and the queue pauses once `READ_FAILS_MAX`
count in a row. A read whose command said a server error (`ci.ReadFailed.is_server_error`)
is waited out: it does not count, and CI is read again only after `SERVER_WAIT_S`,
doubled at each further one up to `SERVER_WAIT_MAX_S`, until the project's
`ci_server_error_minutes` have passed since the first of them; the next one then pauses
the queue, saying the CI host kept answering with a server error. A GitHub CLI command
that needs a locked keyring waits for a later pass without counting toward the limit.
The queue records the wait so it can show the unlock hint while comms owes the notice.
A read that goes, at any word but `red`, ends a run of failed reads. A finish lock
another holds is tried again at the next pass. A batch that owes its local check has
its CI read and recorded,
and a red read its one rerun asked, then waits: nothing else of its red path runs until
its check's result is in, since that path judges both together.

**Green: land** (`_land`), under the repo's finish lock, taken as `queue/<repo>` and
the batch's id. Read again: the target is still at `M`; each member is still in this
batch at its joined tip, its round and build open, and passes every finish gate but the
check (3), the drift (5) and the target (6) at `T`. Drift was read at join against `J`,
and `J` does not move. The checkout that has the target is clean and at `M`. If the
target moved and the batch is not carried (**Carry**), the batch ends and is rebuilt
on it, with a new run. If a member fails,
it is recorded `left` with the gate, and the batch ends and is rebuilt without it. If
the checkout is not clean, `waiting` is recorded once and the landing is tried again
at the next pass. Otherwise the checkout is fast-forwarded to the candidate, or to
the merge when the batch was carried (`git merge --ff-only`). Still under the lock,
each member in batch order gets its check records at
`T` naming the candidate (`ci.read` and, where `ci.local` ran, `check.ran` under
`check.local`, naming the check lock's place the run held) and is finished by `finishing.finish_member`. Then the lock is released,
each member is recorded `landed` at its own merge commit, and the batch ends. Every
member the candidate holds lands at the tip it had there, whatever its queue state
reads: one that left, or joined again at a new tip, after the fast-forward has its
`landed` name `left_late`. One that joined again stays queued at its new tip, and its
build, finished at the old one, has the next pass record it `left`.

A candidate found on the target already (a lander killed after the fast-forward) is
landed from its member finishes on, with no re-read.

A stacked batch lands only after every older batch ends. When the batch below lands by
fast-forward, the stacked batch's base is then the target's head, so its green candidate
lands by fast-forward with no new run. When the batch below lands carried, the stacked
batch goes through **Carry** and reads that carry as main's change.

**Carry** (`carry_and_land`). A green batch, not behind an older one, whose target
moved off `M` to `H`, is merged onto `H` and landed with no new CI run when nothing but
bookkeeping meets, git merges it, and the check of the merge passes. Main's change is the
paths of `M..H` when `M` is an ancestor of `H`. When `M` is the candidate of a batch that
landed carried at `K` and `K` is an ancestor of `H`, it is that carry's recorded paths
joined with the paths of `K..H`; a recorded path leaves the count only when that carry
listed it in its `ignored.main`, or it is a checked lockfile. Otherwise the target was
rewritten and nothing is carried.

Each side's bookkeeping paths (`bookkeeping.ignored`, over `M..C` for the batch and
over main's change for main) leave the tests, and so does each path a name of the
project's `checked_lockfiles` matches; the check of the merge reads them. The carry is
refused when main's change holds a shared path (one a glob of `drift.shared_globs`
matches, or the path of a workflow `ci` names), or the two sides change a path in
common. It runs no reach: two changes to different files of one package are carried,
and the check of the merge tests that package.

The members are then merged, in order, onto `H` on the local branch `<branch>-carry`,
by git's own merge and the finish's message. In a repo with `generated_files`, a merge
whose every unmerged path is generated is rebuilt (`rebuilding.rebuild`), as the
candidate's build rebuilds it. Any other conflict, or a rebuild that fails short of its
commit, ends the carry; the worktree is cleaned after every merge that fails. A merge that
fails with no conflict obeys the build's table: it is judged only once another merge went
through at `H` in the pass, the batch's other members first, then trials of other waiting
members. A hook's refusal then ends the carry; a merge past its time limit is held and
ends it; any other failure is a `carry merge failed` run of the batch, with the head, and
at the third at that head the member is held and the carry ends. A failure only on top
of the others, which then merges alone, is the same event with `only_on_top` set, counted
for itself: the batch and its green run stay until the third, and then the carry ends
without holding the member. With none through, the
pass fails at `merge` and the batch, its green run and the batches beside it stay as they
are. A trial is never kept as the carry's merge. A merge past its time limit with none
through makes no trials. The merge is made once and recorded
(`carry merge`, before its check starts), and every later attempt onto the same `H` uses
that commit while git has it (`kept_merge`): after a `carry wait`, a lander that ended, a
check line that wasn't clear or a carry worktree that wasn't ready, `K` is the same
commit. The path rule is asked again at each attempt, with the settings of that pass, and
which check runs (`check_plan`) is decided anew.

The check of the merge (`check_plan`) starts at the carry's own step (`start_carry`), and
the rest of that pass is short, as below, so nothing that pass builds stands on the `H`
the carry is about to move. It runs in the background (`queue_ci.QueueCi.start_check`) in
a worktree of its own, `CARRY_PLACE`, reset at `K` (`checkout --force --detach`, `git
clean -fdq`), the run's tag in that worktree's git folder. In a repo with
`generated_files` its first command runs there first when the lockfiles at `K` are not
the ones it last ran with (`rebuilding.install`), as it does in the local check's
worktree; one that fails is said, and the check starts at a later pass, the batch and its
run kept. One check runs per repo, and
it enters the check line only when nothing else of this lander is in it (`clear_line`):
a newer batch's local check gives way to it. The
first step of every later pass (`resolve_carry`), before the message retries, reads it,
and the check's quiet ticket stands until then (a lander an install update holds back
reads it with `read_carry`, which lands nothing):
an ended check is settled as below (`check_outcome`, `settle_carry`) and a passed carry
lands there; a batch that ended, a target off `H` or a member gone ends the check
(`queue_ci.Background.end`), records its end (`carry check ended`, with `why`) and no
`carry`, and the batch's own step goes on as today, a moved target's carrying it onto the new head. While the check still runs the
pass is short: it reads CI, takes the red path's steps that need no local run, build,
push or ranking, with a rerun, a failure log and a ref's removal bounded by
`ci.status_timeout_s` (`remote_bound`; a failure log that runs out is read again at the
next pass, not counted), tells, and reads the target with no push. It starts no local
check, retests, ranks and lands nothing, and takes no place of the check lock; the first
pass after the check's end takes every step it put off up to the next carry's start, if
one starts, and the rest at the first pass that starts none. It builds, merges and
pushes only at its last step (`build_during_carry`), with no critical hold: one batch,
by `stack`'s rule, on the newest running batch's place, the commit the target will be
at once the batches before it have landed (`place_after`), recorded `on` that batch. It
is of the waiting members, or of a survivors group whose source batch belongs to no
hunt, built with its `source`, `role` and `group_id` when it goes before the waiting
members as in a full pass (`_carry_group`, `_grouped`); while any other group waits
nothing is built, since such a group is judged against the target's own head and a
base that hasn't landed would falsify that comparison. A batch on the merge lands after
the carried batch, by fast-forward when that one lands; when that one ends without
landing, the batch on it ends too (`cascade`) and its members wait again in their
places. A `carry check` run records the start: `onto`, `commit`, `base`, `check_kind`,
`argv`, `place` and `tag`. The check holds a place of the machine's check lock first in
line and waits at most
`CARRY_WAIT_S` for it. It is the repo's scoped check (`checking.scoped`), placeholders
filled for the batch at `K` and `{base}` filled with `M`, for at most the check's
`timeout_s`. When `K`'s tree is the tree of a commit this repo's queue log records as
read green by CI (a candidate whose newest read is green, or a target head with a green
full run) and no rebuild ran at the merge, `ci.local` runs in its place, under the same
wait limit, and nothing runs where `ci.local` is not declared. Exit 0 carries the batch.
A machine's end leaves the batch for the next pass, which carries it again: no place in the
line within the wait or a stalled line, a run ended for memory, at its time limit, by a
signal or unable to start, or exit `MACHINE_EXIT`. Each is recorded as a `carry wait`
run; once a batch has `CARRY_WAITS_MAX` of them, the next machine's end refuses the
carry. Any other exit refuses it.

One `carry` run records each attempt that ended: what each side left out (`ignored`), the
paths each rebuild staged (`rebuilt`) and the check (`check`). The batch then lands as a
green one does, with `H` and `K` in place of `M` and `C`: the re-read requires the
target still at `H` (moved again, the next pass carries onto the new head from the
start), and the checkout is fast-forwarded to `K`. Each member's landing is its merge in
`K`. A refused carry ends the batch `the target moved`, and the next pass builds it
again. The path rule (`carry_rule`) is also asked of a batch whose CI still reads
pending, outside a critical hold, with no rerun of its red path and built of no group
but a survivors group outside a hunt (a hunt's halves keep their run), as soon as its
target moved off `M` to an `H` that `M` is an ancestor of (`refused_while_running`): a
shared path or a path both change ends it there, its `carry` recorded with `reading`
pending, so it is built again without waiting for its run. One the rule carries, or whose rule git cannot read,
goes on as before. A red batch is never carried. A lander killed after the `carry`
event lands that `K` on the next pass when the target is still at its `onto` and `K` is
in git; one killed after the fast-forward resumes the member finishes, as it does when
`C` is already on the target. A lander that ends while the check runs leaves its `carry
check` with no end: under a systemd unit the unit's end ends the check, and started
detached the check runs on, holding its place in the line. The next lander's first pass,
with no check of its own, finds that start (`sweep_carry`), ends every process carrying
its tag and the tag file it left, says so once, records the killed run's end (`carry check
ended`, `LANDER_ENDED_WHY`) and counts nothing; the batch's step starts over (its kept
merge, the carry worktree reset, a new check). A process it can't end holds the batch's carry,
said once and named in that record (`left`): the batch waits, no check starts, and the
pass is not short.

**Red** (`red`): a candidate whose CI reads red, or whose `ci.local` failed, has its
failed jobs rerun once (for `local`, its local check started again at once, beside the
pass); green then lands. Before the rerun is asked, what the red attempt showed is
written into the batch's own file (`keep_first_red`, `first_red_file`): each failed
job with its link, the tests its log names as failed and their error lines, and the
`rerun` record names the file as `first_red`. Still red once its local check is known and green, while every
red gating job ended cancelled in its attempt before (it gave no verdict there), each is
rerun alone by job, one at a time, at most `UNTRIED_RERUNS_MAX` times, and the run read
again (`rerun_untried_jobs`); the target's full run does the same. Still red,
its failures are listed (`failures.of_run`, the local job as `local`). When the project
declares `ci.retest`, every named test from an accepted job runs twice at the batch's
base before the lander ranks or asks for a full run. A test that fails there is
target-own; one that passes twice runs once at the candidate and is new only when it
fails there. A new test file is new without a run. Any incomplete run or a test that
passes at both commits records the fallback and takes the path below in the same pass.
So does a retest whose waits for the check line add up to `ABSENT_S`, or that has held
the pass for `RETEST_PASS_S` when a run is due. Each run's report goes to a temporary
folder of its own.

With no focused retest, or after its fallback, two or more members whose base has no
full run read and whose main is not known red are ranked at once. The lander ranks test
ids against exact changed paths and each member's recorded `ci.reach`, run at its tip
with `{ignore}` its bookkeeping paths (recorded as its `ignored`; a recorded reach is
reused only while that equals the paths it would be handed now). One implicated
member ends the parent as `diagnosing`: the rest are built together first and the
suspect alone second. No implicated member, or several, ends it as `halved` with two
`half` groups (`failures.split`): in merge order when none is implicated, else with the
implicated members dealt across the halves. Half one is built first, so it lands first
when both are green. A half is an ordinary candidate: red with two or more members, it
is ranked and halved again; red with one, it goes to the comparison below. The red path
never makes one group per member. A job with no test id names nobody. A source group
records its own base as its comparison; with `ci.retest` it does not push that base
until its focused retest falls back. An `each-alone` group recorded before halving is
finished as its role says.

For one member, or when the target's full run at `M` is already read (green or red), or
main is known red, the failures are compared with the target's full run at `M`
(`target_failures`) and, for a local failure, one local check at `M`, beside the pass,
its result recorded on the target's head and the batch's comparison going on in the pass
that reads it. An ordinary
candidate requests that comparison only after its rerun stays red. Once requested, it
remains wanted even if the target moves, unless every push of `M` was refused and its
run reads absent: then the batch is rebuilt on the tip. A comparison records each
failure as target-own, new or not compared. Target-own failures are excused. A new lone failure
builds one confirmation candidate; only a new failure after that candidate's rerun and
its own base comparison ejects the member. A not-compared or unavailable lone comparison
ends the batch and holds the member aside, out of running batches and queue selection. A
later hand-started target run or a lead's finish or leave releases that hold. With two
or more members, new failures are ranked; when none is new, the not-compared failures
are ranked instead.

A red stacked batch reruns and lists its failures, then waits while its batch below still
runs. If the lower batch lands by fast-forward, `M` is the target and the red path above
continues. If the lower batch lands carried, the red stacked batch ends because the
target moved, with nothing pushed.

**The target's full runs.** The lander pushes a head of the target to its `ci` ref for
a full run when a red batch needs the target's own failures at its `M`, a focused retest
found a test failing twice there, or main is known red and the head is a landing never
pushed, so the fix's landing gets a run whose green read ends the spell
(`main_afterwards`). A green landing pushes nothing. One helper does every push
(`push_head`), and pushes nothing while an older owed head's run still goes, since a
newer push to the ref cancels it. An owed head (`owed_heads`), one pushed and neither
read nor given up, or one whose full run was read going (pushed by hand or on a
schedule), is read each pass until its run ends, also after the target moved; one read
going stops being owed once its read says no run is there, or once a newer full run
is read first, so its result never follows a newer one. A push that shows no run
`ABSENT_S` after it is pushed again once while its run is still wanted, else given up
quietly; after a second push with no run it is given up and the director told. Each
pass also reads the target's head with no push, so a full run there (pushed by hand, or
a candidate's run of the full workflows) is read and starts or ends a red spell. Each
run read is recorded `green` or `red` with the landings it covers, which with sparse
reads can be several; the owner of a spell is the lead of the earliest covered landing
with a lead, a likely owner, told what the full run covers. Red full runs finish
before a rerun or a failure-log read.
While the critical hold is on, a head is neither pushed nor rerun unless it is
the base or the comparison of the running alone batch
(`head_put_off`): a green or pending read of it is recorded, any other is left with
nothing written, and a head left owed is read again once the hold lifts.

**Several batches** may run as a stack, up to the project's `batches_at_once`, as
source groups from an ended batch, or as one batch beside a hunt. A pass advances them
in the landing order (`queue_file.Trees.order`), and a batch lands only when no batch
ahead of it in that order still runs. With no beside batch that order is oldest first.
One run of the lander is in the machine's check line at a time (`clear_line`), from its
start until it is gone and its end is on record (`_IN_LINE`): a newer batch's local
check, waiting or begun, gives way to an older batch's local check, check at `M`,
carry's check or focused retest (ended, recorded `local check ended` and started again
from the beginning at a later pass), and an older batch's check makes a newer batch's
check or retest wait for a later pass, with no wait recorded.
A waiting member is stacked eagerly when the newest batch has been pushed, its newest
local run did not fail, and it has no red, cancelled or absent reading, or has one and
its one rerun has started with no job open but those that were red or cancelled before
it (`rerun_on_red_jobs`). If that batch ends without landing, after its rerun read red
too or for any other cause, the batch on it ends as well (`cascade`) and its members
wait again at their places. Source groups are built whatever the cap and run alone:
nothing stacks while one runs or remains unbuilt, except on a survivors group outside a
hunt (what is left of a batch a member left), which takes a stack as any batch does and
then counts against the cap, and the stack beside a hunt below. A survivors group
outside a hunt is itself treated as an ordinary batch (`_survivors_outside_hunt`). A full
pass builds it, before the waiting members it goes before, on the newest running batch
where a stack may stand (`survivors_place`), recorded `on` that batch and ended with it
(`cascade`); with no such place it is built on the target's head at once, whatever the
cap. During a carry's check it is built only as a stack is, on the newest batch's place
(**Carry**). Every other source group is built on the target's head.

**Beside a hunt** (`build_beside`). A tree of batches that holds one ended `halved`
and still has one running is a hunt (`queue_file.Trees`). In a pass
that built no source group, when exactly one hunt runs, every running batch belongs to
it, and `take` gives members, those members are built as one ordinary batch on the
target's head, recorded `beside`. It does not count against `batches_at_once`, and no
second one starts while it, or any batch of its tree, runs without a halving, nor while
two hunts run. A group the pause keeps back does not stop it, so a paused queue still
lands an urgent member beside a hunt. Every tree whose root is not a beside batch comes
first in the landing order, then each beside tree by its root's number: a hunt's
batches never wait on a beside tree, and a beside batch lands only when no batch of an
older tree runs, carried onto what landed meanwhile or rebuilt when it can't be.

**A stack beside a hunt** (`stack_beside`). In a pass that built no source group and no
beside batch, while exactly one hunt runs and every other running batch belongs to one
beside tree (`queue_file.Trees.beside_tree`), the old urgent members that wait, with
those at a batched level that stands before the plain one, are built as
one ordinary batch on that tree's newest running batch, recorded `on` it, when the tree
runs fewer than `batches_at_once` batches and that batch is no source group and may take
a stack (`stackable`). The beside tree's batches count against the cap among themselves;
the hunt's do not, and with a cap of 1 nothing stacks beside. Only members of that
batch's target are taken; a member that is not urgent waits until the beside tree or the
hunt ends. A group the pause keeps back does not stop it, and one pass builds at most one
such batch. It belongs to the beside tree and lands after the batch below it; a beside
batch that ends without landing ends it too (`cascade`). Once no hunt runs, `stack`
takes over with its own rule.
A hold released into a hunt is built as that hunt's own group, with no cap.
A source group whose target moved, or that lost a member at the re-read, ends naming
its remaining members as one group (`regroups_of`): a survivors group outside a hunt as a
survivors group again, any other as a group with no role, which the next pass rebuilds on
the target's head. Role-less halves of an old split keep that regroup rule. A `half`,
`each-alone` or `confirmation` group that ends with no verdict (absent, paused, a carry that failed, or
a target that moved before a red group asked for its comparison) is rebuilt with its
role and group id.
While the queue is paused, a group with no urgent member is not built and keeps no
urgent member waiting. A group is built only of members at batched levels (or none);
a member at a level that runs alone or never is taken out of a group that holds others
and waits at its join line, and a group of one member that runs alone is built by
itself, alone, only in a pass that started with no batch running. A group goes before
the first waiting member outside every group only when it holds a member at that
member's level order or before it.

**The critical hold** (`critical_hold`). A pass whose start finds an alone member in
the queue file (`queue_file.Queue.critical_hold`: a running batch built alone, else the
first member at a level that runs alone waiting in line or in an unbuilt source group,
else one in a running batch; a member a presence hold set aside does not count) holds
for that pass, and a `critical hold` event `on` records its start once (`mark_hold`);
the first pass whose start finds none records it `off`, as does the pass whose alone
batch lands. While it holds, no batched batch is built (no take, stack, beside batch,
stack beside or source group of batched members); the alone member is built alone on
the target's head once no other batch runs, and nothing stacks on it. Each other running
batch is decided once per hold, oldest first in the landing order, and the decision
recorded as a `run` event of kind `held` (`DECIDED`) naming the hold by its `on` event's
line. A batch is let finish (`finish`) only while its pushed run is pending with no red
read, or its one red rerun runs, and the CI it has left is under the project's
`let_finish_minutes`: the estimate is the median push-to-green time of the repo's newest
five batches that read green with no rerun, less the time since its newest push (or its
rerun). It records `left_s` and `until`; green, it lands; anything else, or still
running at `until`, ends it. A green batch with no CI left is landed (`land`), once any
lower batch lands. Every other batch is ended at once (`end`): built and not pushed, no
estimate, too long, red past its rerun, or waiting on a comparison, a full run, a
ranking, a confirmation or the local check, which is stopped with it; one that ended
since the pass began is read first and counts. An end (`end_for_hold`) is `end_batch` with
the why `CRITICAL_WHY`, its source groups kept with their roles, so its members wait at
their own join lines; nothing is ejected or left, and its unfinished runs are cancelled
as any ended batch's are. While the hold is on a held batch's read neither moves,
cancels nor reruns jobs, and its red path is not taken.

When a batch ends, its ref is removed from the remote, its local branch deleted,
and the carry's branch `<branch>-carry` with it,
and each member still in it, back to waiting in its place, gets `queue.requeued` in its
round's log with the batch and why it ended. Every batch stacked on one that ended
without landing ends too, oldest first, with the lower batch's id and reason. The next
pass completes that cascade after a killed lander.

With `ci.cancel_landed_runs` on, a landing records cancellation of its unfinished
candidate runs as owed. The lander tries it even while the queue is empty or paused.
It gives up after three attempts and reports an unfinished cancellation once.

**Telling** (`telling`, through comms where it is installed): a member's end (landed,
ejected, left) goes to its round's lead (`leads.of`: the round's own, else the
project's), except a landing while a queue owner is set, which the owner and the
Landed line carry instead, and to its builder (the build's current builder field, or
for a build whose `queued` flag is set the comms name bound to its builder claim's
session, read through comms' `owner`), only while comms reads that name held by a running session; with no
claim or no bound name for a queued build, no builder is told and that reason is carried
if the notice reaches nobody. The configured queue owner is a primary recipient of every
notice, with those names as de-duplicated copies. A notice whose named copies all fail
goes to the project's director once, naming who it could not reach and why. When a member
ends, each member ejected for a conflict with it is told too, with what to do now: after
a landing, merge the target and finish again; after an ejection or a leave, finish again
as it is. A member's notice out of the queue or under a red batch (`STAYING_NOTICES`)
names the level its build stays at and how its fix is built (`staying`), nothing for
a plain build. In a repo with `generated_files`, each text that tells a builder to merge the
target names `moxi rounds merge-target` to do it. A red target's notices name the kinds
its fix is commissioned with (`kind_guards.red_target_fix`). A pause, which names what
still lands (`queue_view.still_lands`), and a
wait on the target's checkout, go to the project's director (`director`), and "no
director set" is recorded where none is. Each message is recorded per recipient as
`told`. Comms' shared teller retries delivery under the original key. A refused
preview gets a separate try with just the notice's file pointer. A batch
excused for a test that failed only one of the two focused runs records the test as
flaky at main and names it in the landing notice. Its second excuse in seven days lists
it and tells the director once; seven quiet days remove it from the computed list.
The critical hold's start and
its lift go to the queue owner and the director once each, and each member of a batch
it ended goes to its round's lead and builder once, saying it keeps its place.
Once a landed
member's finish is on record, its Landed line (`landed`) goes to each `landed_to` name
the notice of its end did not reach. A resumed landing sends it again, under the same
key, for each member already recorded landed whose finish is on record, to the names
the recorded notice of its end did not go to, so a lander that died between the
member's end and its Landed line still sends it once.
"""

from __future__ import annotations

import dataclasses
import json
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path

from moxi import files
from moxi import times

from . import (bookkeeping, build_usage, builds, check_line, check_wait, checking, ci,
               claiming, critical_hold, drift, finish_gates, finish_lock, finishing, folders, gh_auth,
               index_lock, kind_guards, landed, leads, levels, log, places, queue_ci, queue_file, queue_log, quiet, rebuilding,
               removal, retesting, small_fixes,
               queue_view, step_workers, telling, workers, write)
from . import failures as failing
from . import settings as own
from . import state as states
from .errors import Locked, Refused, RoundsError, UnfencedTest, Unmet
from .gitreads import GitError

#: Who the lander's records name.
LANDER = "rounds"
#: The steps of a pass its record of failed passes (`pass_record`) names: reading
#: rounds' config, a build's merges with no merge of any build through (`MERGE_STEP`),
#: the commands of `settled_files` failing with no run that shows they work (`SETTLE_STEP`),
#: the pass as a whole, the queue's rounds with none of them read (`ROUND_STEP`), and the
#: work that starts in one of the lander's own worktrees (git's leftover `index.lock`,
#: the install, a check's start).
CONFIG_STEP = "config"
MERGE_STEP = "merge"
PASS_STEP = "pass"
ROUND_STEP = "round"
SETTLE_STEP = "settle"
WORKTREE_STEP = "worktree"
#: The lander's worktree's folder name in `<worktree_dir>/<repo>`.
QUEUE_PLACE = ".queue"
#: The folder name, in `<worktree_dir>/<repo>`, of the worktree a carry's check runs in.
CARRY_PLACE = ".queue-carry"
#: The folder name, in `<worktree_dir>/<repo>`, of the worktree a batch's local check
#: runs in, beside the passes.
LOCAL_PLACE = ".queue-local"
#: The start of a candidate's local branch name.
BRANCH_PREFIX = queue_file.BRANCH_PREFIX
#: How long after its push a candidate's run may read absent before it is pushed again.
ABSENT_S = 600.0
#: How long one focused retest may hold a pass, in seconds: no run of it starts later.
RETEST_PASS_S = 1200.0
#: The start of the name of the temporary folder a focused retest's report goes to.
RETEST_DIR_PREFIX = "moxi-rounds-retest-"
#: The local run's job name, as a red candidate names it.
LOCAL_JOB = ci.LOCAL_JOB
#: Why a batch ended.
LANDED_WHY = "landed"
MOVED_WHY = "the target moved"
ABSENT_WHY = "absent"
SCAN_WHY = "the publishing scan refused its push"
PAUSED_WHY = "paused"
RED_WHY = "red"
SPLIT_WHY = "split"
DIAGNOSING_WHY = "diagnosing"
HALVED_WHY = queue_file.HALVED
CONFIRM_WHY = "confirm"
HELD_WHY = "held"
#: What a notice of main green again after a red spell is about, as its record names it.
GREEN_ABOUT = "green"
#: Why the critical hold ended a batch built of others, whatever the level's name.
CRITICAL_WHY = "held for a critical build"
#: The kind of the `run` event that records the critical hold's decision on a batch.
DECIDED = critical_hold.DECIDED
#: Roles of source groups created by the red path. `each-alone` is read only: the red
#: path makes no such group, and one already recorded keeps its comparison and restart.
REST, SUSPECT, HALF, EACH_ALONE, CONFIRMATION, SURVIVORS = (
    "rest", "suspect", "half", "each-alone", "confirmation", "survivors")
#: The `run` events' kinds: the push, the local run, a read, a rerun, a push refused
#: with no member named, a read that failed, a red candidate's failures, and the
#: failures it lands with as the target's own.
PUSHED, LOCAL, READ, RERUN = "pushed", "local", queue_file.READ_KIND, "rerun"
#: A queued-job move, its route window and its rerun. These are `run` records of their
#: own so none spends or clears the ordinary failed-job rerun.
MOVE, MOVE_RERUN, MOVE_ROUTE, MOVE_UNROUTE, MOVE_WAIT = (
    "move", "move rerun", "move route", "move unroute", "move wait")
#: How many refused reruns a move may record before its ordinary CI read continues.
MOVE_RERUN_REFUSALS_MAX = 2
#: The folder, in the repo's queue folder, of the files that keep what a batch's red
#: attempt showed before its failed jobs were rerun, one a batch.
FIRST_RED_DIR = "first-red"
#: A check of whether a failed-jobs rerun left a cancelled job carried from its old
#: attempt, or one job-specific fallback rerun it owed.
RERUN_CANCELLED = "rerun cancelled"
#: Why a `rerun` reran one job of a run still red after its one rerun: the job ended
#: cancelled in its attempt before, so it had not had its try (`rerun_untried_jobs`).
#: How many such reruns one job of a run may have, and how many of its asks the host
#: may refuse before the red path goes on.
UNTRIED_WHY = "untried"
UNTRIED_RERUNS_MAX = 2
UNTRIED_REFUSALS_MAX = 2
#: The readings of a batch's CI that stop a stack on it until its one rerun goes on
#: the jobs that were red or cancelled before it (`_Pass.rerun_on_red_jobs`).
_STOPPED = frozenset({ci.ABSENT, ci.RED, queue_ci.CANCELLED})
#: A job's conclusions, before the rerun, that gave no red or cancelled verdict: a job
#: of one of them still open in the rerun keeps a stack off its batch.
_NO_RED_VERDICT = frozenset({None, "", "neutral", "skipped", "success"})
#: One attempt to carry a batch onto a moved target, and a carry's check that ended for
#: the machine, which leaves the batch for the next pass.
CARRY, CARRY_WAIT = "carry", "carry wait"
#: A carry's check started in the background, and one ended with no result: by the
#: lander that runs it, or by the next lander when the one that started it ended.
CARRY_CHECK, CARRY_CHECK_ENDED = "carry check", "carry check ended"
#: A batch's merge onto a commit, made once and kept while that commit is where the
#: batch goes (`_Pass.kept_merge`).
CARRY_MERGE = "carry merge"
#: A carry's merge of a member that failed with no conflict while another merge went
#: through at the same head, counted per batch, head and member. One of the member's
#: own is held at the third; one only on top of the others is counted apart and held
#: by nobody.
CARRY_MERGE_FAILED = "carry merge failed"
#: Why a `carry check ended` the next lander records ended.
LANDER_ENDED_WHY = "the lander that started it ended"
#: How long a carry's check waits for its place in the check line, in seconds, and how
#: many `carry wait` events one batch may record before the next machine end refuses
#: its carry.
CARRY_WAIT_S = 900.0
CARRY_WAITS_MAX = 2
#: The exit code a check gives to say the machine failed it, not the tree: EX_TEMPFAIL.
MACHINE_EXIT = checking.TRY_AGAIN_EXIT
#: The kinds of a carry's check: the repo's scoped check, `ci.local` at a tree CI read
#: green, or nothing, at such a tree in a repo with no `ci.local`.
SCOPED_CHECK, LOCAL_CHECK, NO_CHECK = "scoped", "local", "none"
#: How a carry's check ended when the check line gave it no place.
LINE_END = "line"
PUSH_FAILED, READ_FAILED = "push failed", "read failed"
#: A local check that kept its batch in place because the check line stalled.
LOCAL_WAIT = "local wait"
#: A batch's local check started beside the passes, and one that ended with no result:
#: stopped, given way, unable to start, at `M` with its result on the target's head,
#: ended by an install update, or left by a lander that ended.
LOCAL_STARTED, LOCAL_ENDED = "local check", "local check ended"
#: The local records of a batch, which a run of failed reads passes over.
LOCAL_KINDS = (LOCAL, LOCAL_WAIT, LOCAL_STARTED, LOCAL_ENDED)
#: Why a `local check ended` ended: its result at `M` went to the target's head, and an
#: install update held the lander back.
AT_HEAD_WHY = "its result at the batch's base went to the target's head"
UPDATE_WHY = "an install update ended it"
FAILURES, EXCUSED, EVIDENCE, COMPARISON, RETEST = (
    "failures", "excused", "evidence", "comparison", "retest")
#: A target's head given up: no longer pushed, nor owed a read.
GAVE_UP = "gave up"
#: What a local run's event, and the `check.ran` written from it, say of the place of
#: the machine's check lock the run held and the test workers it declared
#: (`checking.lock_fields`).
LOCK_FIELDS = ("check_lock", "available_mib", "need_mib", "estimate_mib",
               "reserved_mib", "measure", "places_held", "cap_mib", "cap_end", "workers")
#: Why a head is given up with no push: the `ci` setting names no ref to push it to.
NO_REF_WHY = "no ref"
#: Why a pushed head is given up quietly: its push showed no run and nothing still
#: wants its run (`_Pass.needed`). A red batch that needs it later pushes it again.
UNNEEDED_WHY = "no batch needs it"
#: The notices about a member out of the queue or under a red batch's diagnosis: one
#: about a build that is not plain says the level it stays at and how its fix is built
#: (`staying`).
STAYING_NOTICES = (queue_file.EJECTED, queue_file.LEFT, "held", "diagnosis", "halved",
                   "confirmation", "blocker")
#: How many reads of a candidate's CI may fail in a row before the queue pauses.
READ_FAILS_MAX = 5
#: How many attempts the lander makes to cancel a landed candidate's remaining runs.
LANDED_CANCEL_ATTEMPTS_MAX = 3
#: The wait, in seconds, before a candidate's CI is read again after a read that failed
#: with a server error; it doubles at each further one in a row, up to the second.
SERVER_WAIT_S, SERVER_WAIT_MAX_S = 60.0, 240.0
#: How long one member's round lock may keep refusing the lander before the queue tells
#: its recipients, in seconds. The member stays waiting after this bound.
LOCK_NOTICE_S = 600.0
#: The field of a `read failed` event that marks a server error.
IS_SERVER_ERROR = "is_server_error"
#: The identity state comms reads for a name a running session holds.
HELD = "held"
#: The finish gates the landing re-read does not read.
NOT_REREAD = (finish_gates.CHECKED, finish_gates.DRIFT, finish_gates.TARGET)


def server_wait_s(served: int) -> float:
    """The wait before CI is read again after `served` reads in a row that failed with a
    server error: `SERVER_WAIT_S`, doubled for each one past the first, up to
    `SERVER_WAIT_MAX_S`."""
    return min(SERVER_WAIT_S * 2 ** max(served - 1, 0), SERVER_WAIT_MAX_S)


def _failed_reads(runs: list[dict]) -> list[dict]:
    """The `read failed` events at the end of a batch's `runs`, oldest first; a local
    record between them (`LOCAL_KINDS`), written as a local check ends, a carry's merge
    that failed (`CARRY_MERGE_FAILED`), a merge made ahead (`CARRY_MERGE`) and the
    critical hold's decision (`DECIDED`) are passed over."""
    found: list[dict] = []
    for one in reversed(runs):
        if one.get("kind") in LOCAL_KINDS or one.get("kind") in (
                CARRY_MERGE, CARRY_MERGE_FAILED, DECIDED):
            continue
        if one.get("kind") != READ_FAILED:
            break
        found.append(one)
    return found[::-1]


def _stands_on(queue: queue_file.Queue, batch: queue_file.Batch, carried: str) -> bool:
    """Whether `batch`'s chain of batches below (`on`) reaches batch `carried`."""
    seen: set[str] = set()
    below = batch.on
    while below is not None and below not in seen:
        if below == carried:
            return True
        seen.add(below)
        found = queue.batch(below)
        below = None if found is None else found.on
    return False


def place_of(settings, repo: str) -> Path:
    """The lander's worktree for `repo`."""
    return places.worktree_dir(settings) / repo / QUEUE_PLACE


def carry_place_of(settings, repo: str) -> Path:
    """The worktree a carry's check runs in for `repo`."""
    return places.worktree_dir(settings) / repo / CARRY_PLACE


@dataclasses.dataclass
class _RetestTime:
    """One pass's focused retest in time: when it `began_s`, and how long the batch has
    waited for the check line for it (`waited_s`), all its waits together."""

    began_s: float
    waited_s: float = 0.0

    def held_out(self, now_s: float) -> str | None:
        """Why no run may start at `now_s`, however free the line is, or None."""
        if now_s - self.began_s >= RETEST_PASS_S:
            return f"the retest held the pass for {RETEST_PASS_S / 60:g} minutes"
        return None

    def waited_out(self, now_s: float) -> str | None:
        """Why a wait that ended with no place at `now_s` was the last, or None."""
        if self.waited_s >= ABSENT_S:
            return "the check line stayed busy"
        return self.held_out(now_s)

    def left_s(self, now_s: float) -> float:
        """How long a run asked for at `now_s` may wait for its place."""
        return max(0.0, min(ABSENT_S - self.waited_s,
                            RETEST_PASS_S - (now_s - self.began_s)))


@dataclasses.dataclass(frozen=True)
class _CheckPlan:
    """A carry's check to run: its `kind` (`SCOPED_CHECK`, `LOCAL_CHECK`), the commit
    CI read green at the same tree (`same`), the words (`argv`, the scoped check's), the
    values they are filled from, how a refusal names it (`what`), its `timeout_s`, and
    the check table's `memory_mib`, `workers` and `alone`."""

    kind: str
    same: str | None
    argv: tuple[str, ...]
    values: dict
    what: str
    timeout_s: float
    memory_mib: int | None = None
    workers: int | None = None
    alone: bool = False


@dataclasses.dataclass(frozen=True)
class _Carrying:
    """A carry's check: the batch's id, the head it carries onto (`onto`), the merge
    (`commit`), the carry's record so far (`common`) and the plan; `handle` and its
    quiet `ticket`, once it runs in the background."""

    batch: str
    onto: str
    commit: str
    common: dict
    plan: _CheckPlan
    handle: queue_ci.Background | None = None
    ticket: _CarryTicket | None = None

    def release(self) -> None:
        """Say that nothing more reads this check: its quiet ticket goes now, or with
        the check's end when it still runs."""
        if self.ticket is not None:
            self.ticket.release()


class _CarryTicket:
    """The quiet ticket of a carry's check. It stands until the check has ended and its
    result has been read or given up, whichever comes last, so an install update neither
    runs beside the check nor comes between its end and the read of it."""

    def __init__(self, ticket: quiet.Ticket):
        self.ticket = ticket
        self._lock = threading.Lock()
        self._ended = False
        self._released = False

    def on_done(self) -> None:
        """The check's run ended (called from its thread)."""
        with self._lock:
            self._ended = True
            done = self._released
        if done:
            quiet.remove(self.ticket.path)

    def release(self) -> None:
        """The check's result was read, or nothing will read it."""
        with self._lock:
            self._released = True
            done = self._ended
        if done:
            quiet.remove(self.ticket.path)


#: The carry's checks running in this process, by the carry worktree's path.
_CARRYING: dict[str, _Carrying] = {}
#: The tags of the carry's checks this process started or swept: a `carry check` with
#: no end whose tag is not here was left by a lander that ended.
_KNOWN_TAGS: set[str] = set()


def carrying(place: Path) -> _Carrying | None:
    """The carry's check this process runs in the carry worktree at `place`."""
    return _CARRYING.get(str(place))


def holds_carry(repo: str) -> bool:
    """Whether this process holds a carry's check of `repo` whose end no pass has read."""
    return any(one.ticket is not None and one.ticket.ticket.repo == repo
               for one in _CARRYING.values())


def release_carry(repo: str) -> None:
    """Give up the carry's check of `repo` this process holds, if any: nothing here reads
    it any more, and its quiet ticket stands no longer than the check runs. The next
    lander ends what is left of it (`_Pass.sweep_carry`)."""
    for place, one in list(_CARRYING.items()):
        if one.ticket is not None and one.ticket.ticket.repo == repo:
            del _CARRYING[place]
            one.release()


def read_carry(repo: str, *, wait_s: float, settings=None, env=None,
               comms=telling.LOAD, say: Callable[[str], None] = print,
               clock: Callable[[], float] = time.time,
               lock_wait_s: float = write.WAIT_S) -> bool:
    """For a lander an install update holds back: the part of a pass that reads the
    carry's check this process runs for `repo`, under that check's quiet ticket. An ended
    check's result is recorded (`_Pass.settle_carry`) and nothing lands: the next lander
    lands a carried merge from its record. One whose batch, target or members no longer
    want it is ended. Any other is waited for, at most `wait_s`. Whether the check is
    still to be read."""
    settings = own.load() if settings is None else settings
    one = _Pass(repo, settings=settings, candidate_ci=None, env=env, comms=comms, say=say,
                clock=clock, lock_wait_s=lock_wait_s)
    held = carrying(one.carry_place)
    if held is None or held.handle is None or held.ticket is None:
        return False
    with quiet.passing(held.ticket.ticket):
        try:
            one.resolve_carry(land=False)
        except _MemberWait as exc:
            say(f"lander of {repo}: {exc}; the next lander reads it again")
        except RoundsError as exc:
            say(f"lander of {repo}: {exc}")
            if held.handle.ended():
                return False
    if carrying(one.carry_place) is not held:
        return False
    held.handle.wait(wait_s)
    return True


@dataclasses.dataclass(frozen=True)
class _LocalCheck:
    """A batch's local check this process runs beside its passes: its repo, its batch's
    id, the commit it checks (the candidate, or the batch's base with `head`), its handle
    and its quiet ticket."""

    repo: str
    batch: str
    commit: str
    head: bool
    handle: queue_ci.Background
    ticket: _CarryTicket


@dataclasses.dataclass
class _InLine:
    """A run this process started in the background (a local check, or the carry's check
    `carry`), held to be in the machine's check line until it is gone and its end is
    on record (`_Pass.clear_line`): its handle, repo and batch; once it was told to end,
    why (`told`), and whether that end is on record (`recorded`)."""

    handle: queue_ci.Background
    repo: str
    batch: str
    carry: _Carrying | None = None
    told: str | None = None
    recorded: bool = False


#: The local checks running in this process, by their worktree's path.
_LOCAL_CHECKS: dict[str, _LocalCheck] = {}
#: Every background run this process started, a carry's check too, by its tag, from its
#: start until it is gone and its end is on record. The line holds no second run of one
#: process: a waiting run takes each place's lock for a moment, and `moxi.files.lock`
#: refuses a second thread of the process that holds it.
_IN_LINE: dict[str, _InLine] = {}


def owes_local(batch: queue_file.Batch, *, has_local: bool) -> bool:
    """Whether `batch` owes a local check, read from its records: with `ci.local`
    declared (`has_local`), while it has no `local` result, or exactly one and that one
    is red, which gets one second run. A local check that gave way, was lost or could
    not start is none of its results."""
    if not has_local:
        return False
    results = [one for one in batch.runs if one.get("kind") == LOCAL]
    return not results or (len(results) == 1 and results[0].get("exit_code") != 0)


def release_local(repo: str, *, settings=None, env=None,
                  say: Callable[[str], None] = print,
                  clock: Callable[[], float] = time.time) -> None:
    """For a lander an install update holds back, while it holds the lander lock: a local
    check of `repo` this process runs that has ended is read, so its result is on record
    for the successor; one still in the line is ended and its end recorded (`local check
    ended`, `UPDATE_WHY`). Its quiet ticket goes with its end, so the update waits for
    that end only. An error is said, and never keeps the lander from stopping."""
    if not any(one.repo == repo for one in _LOCAL_CHECKS.values()):
        return
    try:
        settings = own.load() if settings is None else settings
        _Pass(repo, settings=settings, candidate_ci=None, env=env, comms=None, say=say,
              clock=clock).end_local_check(UPDATE_WHY)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the lander stops whatever this raises
        say(f"lander of {repo}: the local check could not be ended for the install "
            f"update: {exc}")


def first_red_file(repo: str, batch: str, env=None) -> Path:
    """The file that keeps what the batch `batch` of the repo's queue showed in its red
    attempt, written before its failed jobs are rerun (`_Pass.keep_first_red`)."""
    return queue_file.queue_dir(repo, env) / FIRST_RED_DIR / f"{batch}.json"


def take(queue: queue_file.Queue) -> list[queue_file.Member]:
    """The members the next batch takes: the first member at a level that runs alone,
    by itself, while no batch runs (none while one does); else `take_batched`. Members
    of a group an ended batch named and no batch was built from are left to it."""
    alone = [one for one in _takeable(queue) if one.band == queue_file.ALONE_BAND]
    if alone:
        return [] if queue.running_batches() else alone[:1]
    return take_batched(queue)


def take_batched(queue: queue_file.Queue) -> list[queue_file.Member]:
    """The members a batched batch takes: the old urgent ones that wait, if any, else
    every one at a batched level; never one at a level that runs alone or never. While
    the queue is paused, only old urgent members and members whose level lands while
    paused."""
    waiting = _takeable(queue)
    urgent = [one for one in waiting if one.band == queue_file.URGENT_BAND]
    if urgent:
        return urgent
    return [one for one in waiting if one.band == queue_file.BATCHED_BAND
            and (queue.paused is None or one.lands_while_paused)]


def _takeable(queue: queue_file.Queue) -> list[queue_file.Member]:
    """The waiting members, in order, that a take may give: those of no group an ended
    batch named and no batch was built from (`regrouped`), and none at the level that
    never runs, or, while paused, at a level that runs alone and doesn't land while
    paused."""
    grouped = {one.key for _source, members in queue.regrouped() for one in members}
    return [one for one in queue.waiting() if one.key not in grouped
            and one.band != queue_file.NEVER_BAND
            and not (one.band == queue_file.ALONE_BAND and queue.paused is not None
                     and not one.lands_while_paused)]


def _grouped(members: list[queue_file.Member], *, paused: bool,
             started_idle: bool) -> tuple[list[queue_file.Member], bool]:
    """The members of a source group that are built as it, and whether alone: one member
    at a level that runs alone, by itself, when the pass started with no batch running;
    else those at batched levels (or none), while paused only old urgent ones and those
    whose level lands while paused. A member at a level that runs alone or never is left
    out of a group that holds others and waits at its join line."""
    if len(members) == 1 and members[0].band == queue_file.ALONE_BAND:
        lands = not paused or members[0].lands_while_paused
        return (members if started_idle and lands else []), True
    return [one for one in members
            if one.band in (queue_file.URGENT_BAND, queue_file.BATCHED_BAND)
            and (not paused or one.band == queue_file.URGENT_BAND
                 or one.lands_while_paused)], False


def _goes_first(queue: queue_file.Queue, groups, *, idle: bool) -> list:
    """The groups of `groups` that go before the first waiting member outside every
    group that this pass could take (`_takes_now`; `idle` when the pass started with no
    batch running): those that hold a member at its level order or before it, an old
    urgent member counting at the plain level on either side. All of them when no such
    member waits, or when no waiting member carries a level."""
    grouped = {one.key for _source, members in groups for one in members}
    waiting = queue.waiting()
    first = next((one for one in waiting if one.key not in grouped
                  and _takes_now(queue, one, idle=idle)), None)
    if first is None or not any(one.level is not None for one in waiting):
        return list(groups)
    order = queue.level_order(waiting)
    return [(source, members) for source, members in groups
            if any(order(one) <= order(first) for one in members)]


def _survivors_outside_hunt(queue: queue_file.Queue, source: tuple[str, int],
                            role: str | None) -> bool:
    """Whether the group `source` names, of `role`, is a survivors group whose source
    batch belongs to no hunt (`queue_file.Trees.hunting`): what is left of a batch a
    member left. It is treated as an ordinary batch: it stands on the newest batch when
    that one takes a stack, and it ends early once its target's change can't be carried
    past it (`_Pass.refused_while_running`). Any other group (a half, suspect, rest,
    each-alone or confirmation group, a survivors group of a hunt, or one with no role)
    is judged against the target's own head, and a base that hasn't landed would falsify
    that comparison."""
    batch = queue.batch(source[0])
    return batch is not None and role == SURVIVORS and not queue.trees().hunting(batch)


def _carry_group(queue: queue_file.Queue,
                 groups) -> tuple[bool, tuple[str, int] | None]:
    """Whether a short pass builds while `groups` wait (`queue_file.Queue.regrouped`)
    during a carry's check, and the source of the group it builds, None for the waiting
    members. Every group must be a survivors group outside a hunt
    (`_survivors_outside_hunt`), which is built on the newest batch's place as a stack
    is; while any other group waits nothing is built. The group built is the first that
    goes before the waiting members (`_goes_first`) and keeps a member `_grouped` builds;
    with none going first the waiting members are stacked and the groups built at a later
    pass, and with one going first that keeps no member nothing is built."""
    if not all(_survivors_outside_hunt(queue, source, queue.group_fields(source).get("role"))
               for source, _members in groups):
        return False, None
    first = _goes_first(queue, groups, idle=False)
    if not first:
        return True, None
    group = next((source for source, members in first
                  if _grouped(members, paused=queue.paused is not None,
                              started_idle=False)[0]), None)
    return group is not None, group


def _takes_now(queue: queue_file.Queue, member: queue_file.Member, *,
               idle: bool) -> bool:
    """Whether a take could give waiting `member` in this pass: never one at the level
    that never runs; one that runs alone only in a pass that started `idle`; while the
    queue is paused, only an old urgent one or one whose level lands while paused."""
    if member.band == queue_file.NEVER_BAND:
        return False
    if member.band == queue_file.ALONE_BAND and not idle:
        return False
    return (queue.paused is None or member.band == queue_file.URGENT_BAND
            or member.lands_while_paused)


@dataclasses.dataclass(frozen=True)
class Outcome:
    """How one pass went, for the lander's record of failed passes (`pass_record.end`):
    `failed` is the step it failed at and the words, None when it failed at none;
    `through` the steps it got through; `counts` False when it only met a busy round
    lock, which changes nothing; `also` the names its stop is told to beside the
    lander's (the leads of the builds whose merge failed), `at_once` that its stop is
    told now, not at the third failed pass, and `tried` the waiting builds it tried a
    merge of (`<round> <stage> <tip>`)."""

    failed: tuple[str, str] | None = None
    through: frozenset[str] = frozenset()
    counts: bool = True
    also: tuple[str, ...] = ()
    at_once: bool = False
    tried: tuple[str, ...] = ()


def step(repo: str, *, settings=None, candidate_ci=None, env=None,
         comms=telling.LOAD, say: Callable[[str], None] = print,
         clock: Callable[[], float] = time.time,
         lock_wait_s: float = write.WAIT_S) -> Outcome:
    """One pass of the lander over `repo`'s queue, and how it went. `candidate_ci`
    stands in for the candidate's CI (`queue_ci.QueueCi` from the repo's `ci` setting
    when left out), `comms` for comms' API (None for none installed; loaded when left
    out), `clock` for the time now, and `lock_wait_s` for each member round-lock
    attempt. Rounds' config that can't be read fails the pass at `CONFIG_STEP`, a
    failure of rounds or git at `PASS_STEP`; each is said, and the next pass tries
    again. A pass that only met a busy round lock doesn't count."""
    if settings is None:
        try:
            settings = own.load()
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- counted as a failed pass
            words = f"rounds' config can't be read: {exc}"
            say(f"lander of {repo}: {words}")
            return Outcome(failed=(CONFIG_STEP, words))
    work: _Pass | None = None
    try:
        work = _Pass(repo, settings=settings, candidate_ci=candidate_ci, env=env,
                     comms=comms, say=say, clock=clock, lock_wait_s=lock_wait_s)
        work.run()
    except _MemberWait as exc:
        say(f"lander of {repo}: {exc}; the next pass reads it again")
        return _outcome(work, waited=True)
    except RoundsError as exc:
        say(f"lander of {repo}: {exc}")
        return _outcome(work, failed=(PASS_STEP, str(exc)))
    return _outcome(work, through={PASS_STEP})


def _outcome(work: _Pass | None, *, failed: tuple[str, str] | None = None,
             through: set[str] = frozenset(), waited: bool = False) -> Outcome:
    """The pass's outcome: the first step it failed at, and the steps it got through."""
    failed = (work.failed if work is not None else None) or failed
    done = {CONFIG_STEP, *through, *(work.through if work is not None else ())}
    if work is not None and work.unsettled:
        done.discard(SETTLE_STEP)
    merge_failed = (work is not None and failed is not None
                    and failed[0] in (MERGE_STEP, SETTLE_STEP))
    return Outcome(failed=failed, through=frozenset(done),
                   counts=failed is not None or not waited,
                   also=tuple(work.also) if merge_failed else (),
                   at_once=merge_failed and work.at_once,
                   tried=tuple(work.tried) if work is not None else ())


def pass_telling(repo: str, *, comms=telling.LOAD, env=None,
                 say: Callable[[str], None] = print,
                 lock_wait_s: float = write.WAIT_S):
    """How the lander of `repo` tells that its passes fail (`pass_record.Telling`): to
    comms' queue owner and the project's director, or, with neither set, to the lead of
    each round with a member waiting. Rounds' config is read when a name is asked
    for, so a config that can't be read at the start is no fault here."""
    from . import pass_record

    if comms is telling.LOAD:
        try:
            comms = telling.comms_api()
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- the count still shows in the doctor
            say(f"lander of {repo}: comms can't be loaded, so its failed passes are "
                f"told to nobody: {exc}")
            comms = None

    def named() -> list[str]:
        director = own.build_setting(own.load(), repo, "director")
        return [director] if director else []

    def waiting_leads() -> list[str]:
        settings = own.load()
        found: list[str] = []
        for member in queue_file.read(repo, env).live():
            lead = _round_lead(member.name, settings, wait_s=lock_wait_s, env=env)
            if lead:
                found.append(lead)
        return found

    return pass_record.Telling(
        f"the lander of {repo}", comms, named=named, leads=waiting_leads,
        fix=f"moxi doctor's row queue {repo} shows the count, and {repo}'s lander.log "
            "the words of each pass.",
        say=lambda line: say(f"lander of {repo}: {line}"))


#: The failed merges in a row, each while another went through, at which a member is
#: held; the trial merges a pass makes at most; the exit code a merge past its time
#: limit gives (`finishing.MergeGit.merge`, a rebuild's commit); and how much of git's
#: words a line says.
MERGE_FAILS_MAX = 3
MERGE_TRIALS_MAX = 5
TIMED_OUT_CODE = 124
GIT_WORDS_MAX = 600


@dataclasses.dataclass(frozen=True)
class _Merge:
    """One merge of a build at a head: `merged`, with the paths a rebuild or the commands
    of `settled_files` staged (`staged`); a conflict (`conflicts`), with the rebuild of
    generated files that failed short of its commit (`rebuild_failed`); else a failed
    merge, with git's `code` and `output` and whether `MERGE_HEAD` was there after it
    (`merging`). `settled` holds the paths the commands of `settled_files` changed, None
    where none ran to its end; `unsettled` says that they are what failed."""

    merged: bool = False
    staged: tuple[str, ...] = ()
    conflicts: frozenset[str] = frozenset()
    rebuild_failed: rebuilding.Rebuilt | None = None
    code: int = 0
    output: str = ""
    merging: bool = False
    settled: tuple[str, ...] | None = None
    unsettled: bool = False

    @property
    def failed(self) -> bool:
        """Whether it failed with no conflict."""
        return not self.merged and not self.conflicts

    @property
    def timed_out(self) -> bool:
        return self.failed and self.code == TIMED_OUT_CODE

    @property
    def refused(self) -> bool:
        """Whether a hook refused it: exit 1 with the merge still under way."""
        return self.failed and self.code == 1 and self.merging


@dataclasses.dataclass
class _AtBase:
    """What the failed merges of a batch came to at its base (`_Pass.merges_at_base`):
    whether any merge went through there (`proved`), and whether the commands of
    `settled_files` went through for one and changed a file (`settles`); the merges to
    judge, `kept`, apart from those the commands failed in, `unsettled`; those that
    failed on top and then merged alone (`alone`), and those whose retry conflicted."""

    proved: bool
    settles: bool
    kept: list[tuple[queue_file.Member, _Merge]] = dataclasses.field(default_factory=list)
    unsettled: list[tuple[queue_file.Member, _Merge]] = dataclasses.field(
        default_factory=list)
    alone: list[tuple[queue_file.Member, _Merge]] = dataclasses.field(default_factory=list)
    conflicted: list[tuple[queue_file.Member, _Merge]] = dataclasses.field(
        default_factory=list)

    @property
    def blamed_on_none(self) -> list[tuple[queue_file.Member, _Merge]]:
        """The merges the commands failed in with nothing that shows they work."""
        return [] if self.settles else [
            *self.unsettled, *(one for one in self.alone if one[1].unsettled)]


def _trial_key(member: queue_file.Member) -> str:
    return f"{member.name} {member.stage} {member.tip}"


def _git_words(output: str) -> str:
    """git's words on one line, cut at `GIT_WORDS_MAX` characters."""
    words = " ".join((output or "").split()) or "(git said nothing)"
    return words if len(words) <= GIT_WORDS_MAX else words[:GIT_WORDS_MAX] + "..."


def _branch_message(branch: str) -> str:
    """The finish's merge message for a build's `branch`."""
    return f"Merge branch '{branch}'"


def _rebuild_said(failed: rebuilding.Rebuilt | None) -> str:
    """What a conflict's notice says of the rebuild of its generated files that failed
    short of its commit: the step and why, and that the merge is settled by hand."""
    if failed is None:
        return ""
    return (f"; the rebuild of the generated files failed at its {failed.step} step: "
            f"{failed.failure}, so settle the generated files of that merge by hand")


def _round_lead(name: str, settings, *, wait_s: float, env=None) -> str | None:
    """The lead of the round `name`, None when none is recorded or it can't be read."""
    try:
        project, _slug = folders.split(name)
        home = folders.home(project, settings)
        view = write.look(_where(name, settings), wait_s=wait_s, env=env)
    except RoundsError:
        return None
    lead = leads.of(view.state, home.lead)
    return None if lead is None else lead["name"]


def _not_landed(member) -> str:
    """The tail of a leave whose member can no longer land: its commits stay on its
    branch, and the lead or builder lands them in a build of their own."""
    return (f"; its commits at {member.tip[:12]} are on its branch, not on the target: "
            "land them in a new build")


class _MemberGone(Exception):
    """A member no longer to be merged: `why` says why, `kind` is the queue event."""

    def __init__(self, why: str, kind: str = queue_file.LEFT):
        super().__init__(why)
        self.why = why
        self.kind = kind


class _MemberWait(Exception):
    """A member's round lock was busy, so this batch's step waits for another pass."""

    def __init__(self, member: queue_file.Member, words: str | None = None):
        self.member = member
        super().__init__(words or f"{member.name} {member.stage} waits for its round lock")


class _MemberUnread(_MemberWait):
    """A member's round couldn't be read (`why`): it stays where it is, and its batch's
    step waits for another pass as for a busy lock. The pass judges it at its end
    (`_Pass.judge_reads`)."""

    def __init__(self, member: queue_file.Member, why: str):
        self.why = why
        super().__init__(member, f"{member.name} {member.stage}'s round can't be read: "
                                 f"{why}")


class _Pass:
    #: The newest round-lock wait event of each member and action, read once a pass.
    _lock_waits: dict[tuple[str, str, str, str], dict] | None = None
    #: Whether a process of a local check an ended lander left can't be ended this pass:
    #: it counts as a run in the check line, so no run of this pass enters it.
    local_held = False

    def __init__(self, repo: str, *, settings, candidate_ci, env, comms, say, clock,
                 lock_wait_s: float = write.WAIT_S):
        self.repo, self.settings, self.env, self.say, self.clock, self.lock_wait_s = (
            repo, settings, env, say, clock, lock_wait_s)
        #: The first step this pass failed at and its words, None while none; and the
        #: steps it got through (`Outcome`).
        self.failed: tuple[str, str] | None = None
        self.through: set[str] = set()
        #: Whether it stopped at `SETTLE_STEP`, whatever step it failed at first.
        self.unsettled = False
        #: The leads its stop at `MERGE_STEP` or `SETTLE_STEP` is told to beside the
        #: lander's names, whether it is told now, and the waiting builds it tried a merge of.
        self.also: list[str] = []
        self.at_once = False
        self.tried: list[str] = []
        #: The lander's worktrees git may not write in this pass (`free_place`).
        self.not_free: set[str] = set()
        #: The members whose round this pass read, and those whose round it couldn't
        #: read, with why (`read_member`, judged by `judge_reads`).
        self.rounds_read: set[tuple[str, str]] = set()
        self.unread: dict[tuple[str, str], tuple[queue_file.Member, str]] = {}
        self.teller = telling.Teller(repo, env=env, comms=comms, clock=clock, say=say)
        _key, self.root = folders.root(repo)
        self.place = place_of(settings, repo)
        self.carry_place = carry_place_of(settings, repo)
        self.local_place = places.worktree_dir(settings) / repo / LOCAL_PLACE
        #: Whether a carry's check runs through this pass, or from its carry's step on,
        #: which then takes only its short-bounded steps; and the batches whose carry
        #: ended for the machine in this pass.
        self.short = False
        #: Whether `stack` builds and pushes a batch in a short pass, during a carry's
        #: check.
        self.building = False
        self.waited: set[str] = set()
        self.keyring_waited = False
        #: The batches whose carry a process of a check an ended lander left holds.
        self.carry_held: set[str] = set()
        found = ci.declared(settings, repo)
        self.ci = candidate_ci
        if self.ci is None and found is not None:
            self.ci = queue_ci.QueueCi(
                found, local_log=queue_file.queue_dir(repo, env) / "local.log",
                limits=checking.LockLimits(settings), env=env,
                say=lambda line: say(f"lander of {repo}: {line}"),
                new_alert=self.new_alert)
        self.declared = found
        self.cancel_landed_runs = found is not None and found.cancel_landed_runs
        self.ref_template = None if found is None else found.ref
        self.has_local = found is not None and found.local is not None
        self.batches_at_once = own.build_setting(settings, repo, "batches_at_once")
        self.server_error_s = 60.0 * own.build_setting(settings, repo,
                                                       "ci_server_error_minutes")
        self.let_finish_s = 60.0 * own.build_setting(settings, repo, "let_finish_minutes")
        #: The critical hold as this pass found it at its start (`Queue.critical_hold`),
        #: None while it is off; and the line of its `on` event in the queue file.
        self.critical: queue_file.CriticalHold | None = None
        self.hold_line: int | None = None

    # -- the pass ------------------------------------------------------------------------

    def fail_at(self, at: str, words: str) -> None:
        """Record that the pass failed at the step `at`, with `words`, unless it failed
        at an earlier step already: the first failure is the pass's."""
        if self.failed is None:
            self.failed = (at, words)

    def free_place(self, place: Path) -> bool:
        """Whether git may write in the lander's worktree at `place`: git's
        `index.lock` left there is removed by `index_lock`'s rule and said; one that
        stays fails the pass at `WORKTREE_STEP`, is said once a pass, and nothing is
        done in that worktree. Asked before anything else there."""
        from . import lander

        key = str(place)
        if key in self.not_free:
            return False
        done = index_lock.free(place, places.worktree_git_dir(place),
                               holding=lander.holds(self.repo, self.env))
        if done.removed is not None:
            self.say(f"lander of {self.repo}: removed git's {done.removed}, which a git "
                     "that ended before it was done left there")
        if done.ok:
            return True
        self.not_free.add(key)
        words = f"nothing is done in {place} this pass: {done.why}"
        self.fail_at(WORKTREE_STEP, words)
        self.say(f"lander of {self.repo}: {words}")
        return False

    @gh_auth.group()
    def run(self) -> None:
        """The pass's steps, then the judgement of the rounds it couldn't read, also
        when a busy round lock ended its steps early."""
        try:
            self.steps()
        except ci.KeyringLocked:
            self.wait_for_keyring()
        except _MemberWait:
            self.judge_reads()
            raise
        self.judge_reads()
        if not self.keyring_waited:
            self.clear_keyring_wait()

    def wait_for_keyring(self) -> None:
        """Record the wait once and submit its notice under a stable key."""
        if self.keyring_waited:
            return
        self.keyring_waited = True
        queue = queue_file.read(self.repo, self.env)
        waited = queue.keyring_wait
        if waited is None:
            reason = f"GitHub CI waits because {gh_auth.LOCKED}. {gh_auth.UNLOCK}"
            waited = queue_file.append(self.repo, {
                "event": queue_file.KEYRING_WAIT, "state": queue_file.WAITING, "reason": reason,
                "notice": f"keyring-wait:{len(queue.events) + 1}"}, self.env)
            self.say(f"lander of {self.repo}: {reason}")
        self.tell_keyring_wait(queue, waited)

    def tell_keyring_wait(self, queue: queue_file.Queue, waited: dict) -> None:
        if not telling.sends_of(queue, waited["notice"]):
            self.tell_director(queue_file.KEYRING_WAIT, waited["notice"],
                               f"{self.repo}'s queue: {waited['reason']}")

    def clear_keyring_wait(self) -> None:
        queue = queue_file.read(self.repo, self.env)
        if queue.keyring_wait is not None:
            self.tell_keyring_wait(queue, queue.keyring_wait)
            queue_file.append(self.repo, {"event": queue_file.KEYRING_WAIT,
                                          "state": queue_file.RESUMED}, self.env)
            self.say(f"lander of {self.repo}: resuming GitHub CI after the keyring wait")

    def steps(self) -> None:
        # A file that takes no event is refused here, before the pass pushes or lands
        # what it then couldn't record.
        with queue_file.appending(self.repo, self.env):
            pass
        try:
            if self.ci is not None and not self.recover_move_route():
                return
        except ci.KeyringLocked:
            self.wait_for_keyring()
            self.retry_notices()
            return
        self.retry_owed_finishes()
        self.retry_owed_round_writes()
        if self.ci is not None:
            self.retry_owed_cancels()
        self.resolve_local_check()
        self.resolve_carry()
        queue = self.retry_notices()
        if self.ci is None:
            if queue.queued() and queue.paused is None:
                self.pause(f"{self.repo} has no ci setting, so a candidate has no CI to "
                           "be read by", queue.running())
            return
        self.critical = queue.critical_hold()
        self.mark_hold()
        try:
            self.holds()
            self.batches(queue)
        finally:
            self.lift_after_landing()
            self.main_afterwards()

    def retry_notices(self) -> queue_file.Queue:
        retried = self.teller.retry(reread=self.reread_owner)
        self.retry_timer_notices()
        handled: set[str] = set()
        for ended in retried:
            if ended.get("delivery") != telling.UNSENT:
                continue
            source = _member_source_key(ended)
            if source is None or source in handled:
                continue
            self.tell_unsent(ended)
            handled.add(source)
        queue = queue_file.read(self.repo, self.env)
        if self._escalate_unsent(queue, handled=handled):
            return queue_file.read(self.repo, self.env)
        return queue

    def retry_timer_notices(self) -> None:
        """With `notices.timer` off, try again the notices only its pass would: the
        Landed lines (`landed.retry`) and the small fixes' ones, `broken` among them
        (`small_fixes.pass_due`'s retry), each within the bound comms keeps for it. With
        the timer on they are left to it; and comms' write rule makes one try of a send
        however many passes retry it at once."""
        comms = self.teller.comms
        if comms is None or self.settings["notices.timer"]:
            return
        try:
            landed.retry(comms)
        except UnfencedTest:
            raise
        except Exception:  # a later pass retries the same durable teller keys
            pass
        small_fixes._retry_told(comms)

    def remote_bound(self) -> float | None:
        """The bound of a rerun, a failure log and a ref's removal: `ci.status_timeout_s`
        in a short pass, else None, the CI's own (`queue_ci.PUSH_TIMEOUT_S`)."""
        if not self.short or self.declared is None:
            return None
        return self.declared.status_timeout_s

    @staticmethod
    def move_id(*, batch: str | None = None, head: str | None = None) -> str:
        """The stable identity of the one move allowed for a candidate or target head."""
        return f"batch:{batch}" if batch is not None else f"head:{head}"

    @staticmethod
    def move_fields(*, batch: str | None = None,
                    head: str | None = None) -> dict:
        """The queue fields that place a move record on a candidate or target head."""
        return ({"batch": batch} if batch is not None else {"head": head})

    def append_move_run(self, kind: str, *, batch: str | None = None,
                        head: str | None = None, **fields) -> dict:
        """Append one `run` record of a queued-job move."""
        return queue_file.append(self.repo, {
            "event": queue_file.RUN, **self.move_fields(batch=batch, head=head),
            "kind": kind, "move": self.move_id(batch=batch, head=head), **fields}, self.env)

    def move_events(self, *, batch: str | None = None,
                    head: str | None = None) -> list[dict]:
        """The move and move-cancel records for one candidate or target head."""
        move_id = self.move_id(batch=batch, head=head)
        return [one for one in queue_file.read(self.repo, self.env).events
                if one.get("move") == move_id]

    def recover_move_route(self) -> bool:
        """Unroute one recorded route left on; whether ordinary pass work may begin."""
        if self.declared is None or self.declared.move is None:
            return True
        open_routes: dict[str, dict] = {}
        for event in queue_file.read(self.repo, self.env).events:
            move_id = event.get("move")
            if event.get("event") != queue_file.RUN or not move_id:
                continue
            if event.get("kind") == MOVE_ROUTE and event.get("code") == 0:
                open_routes[str(move_id)] = event
            elif event.get("kind") == MOVE_UNROUTE and event.get("code") == 0:
                open_routes.pop(str(move_id), None)
        if not open_routes:
            return True
        route = next(iter(open_routes.values()))
        fields = self.move_fields(batch=route.get("batch"), head=route.get("head"))
        said = self.ci.route(self.place, undo=True)
        ended_s = self.clock()
        self.append_move_run(MOVE_UNROUTE, **fields, code=said.code, said=said.said,
                             at_s=ended_s, recovered=True)
        what = (f"batch {route.get('batch')}" if route.get("batch") is not None
                else f"the target at {str(route.get('head'))[:12]}")
        if said.code != 0:
            self.say(f"lander of {self.repo}: {what}: a queued-job route has been on "
                     f"since {times.moment(route.get('at'))}; unroute failed: "
                     f"{said.said}")
            return False
        self.append_move_run(
            MOVE, **fields, state="recovered", jobs=list(route.get("jobs") or ()),
            runs=list(route.get("runs") or ()), label_count=route.get("label_count"),
            window_start_s=route.get("at_s"), window_end_s=ended_s)
        self.say(f"lander of {self.repo}: {what}: removed a queued-job route left on "
                 f"since {times.moment(route.get('at'))}")
        return True

    def move_read(self, read: queue_ci.Read, commit: str, *,
                  batch: str) -> bool:
        """Advance a batch's queued-job move; whether this read stops here."""
        if self.declared is None or self.declared.move is None:
            return False
        events = self.move_events(batch=batch)
        completed = next((one for one in reversed(events)
                          if one.get("event") == queue_file.RUN
                          and one.get("kind") == MOVE), None)
        if completed is not None:
            rerun = next((one for one in reversed(events)
                          if one.get("event") == queue_file.RUN
                          and one.get("kind") == MOVE_RERUN), None)
            if rerun is not None and rerun.get("code") == 0:
                return False
            runs = tuple(str(one) for one in completed.get("runs") or ()
                         if str(one) in read.runs)
            if not runs:
                return False
            jobs = tuple(queue_ci.MoveJob(
                str(one["run"]), str(one["name"]), float(one.get("wait_s") or 0))
                for one in completed.get("jobs") or ())
            try:
                latest = self.ci.latest_jobs(self.place, commit, runs)
            except ci.KeyringLocked:
                raise
            except ci.ReadFailed as exc:
                self.record_move_wait(
                    "restoration read refused", jobs,
                    int(completed.get("label_count") or 0), str(exc),
                    batch=batch)
                return True
            job_keys = {(one.run, one.name) for one in jobs}
            cancelled_keys = {
                (str(one.get("run")), str(one.get("name"))) for one in latest
                if one.get("conclusion") == ci.CANCELLED
            }
            if not job_keys & cancelled_keys:
                self.append_move_run(
                    MOVE_RERUN, batch=batch, runs=list(runs), code=0,
                    said="", restoring=True, observed=True)
                return False
            refusals = [one for one in events
                        if one.get("event") == queue_file.RUN
                        and one.get("kind") == MOVE_RERUN
                        and one.get("code") not in (None, 0)]
            if any(one.get("stopped") for one in refusals):
                return False
            what = f"batch {batch}"
            if len(refusals) >= MOVE_RERUN_REFUSALS_MAX:
                self.append_move_run(
                    MOVE_RERUN, batch=batch, runs=list(runs),
                    code=rerun.get("code"), said=rerun.get("said"), restoring=True,
                    stopped=True)
                self.say(f"lander of {self.repo}: {what}: stopped restoring the run "
                         f"after {MOVE_RERUN_REFUSALS_MAX} refusals: "
                         f"{rerun.get('said')}")
                return False
            if any(one in read.going for one in runs):
                return True
            said = self.ci.rerun(self.place, runs, failed=True,
                                 timeout_s=self.remote_bound())
            stopped = (said.code != 0
                       and len(refusals) + 1 >= MOVE_RERUN_REFUSALS_MAX)
            self.append_move_run(MOVE_RERUN, batch=batch,
                                 runs=list(runs), code=said.code, said=said.said,
                                 restoring=True, **({"stopped": True} if stopped else {}))
            if stopped:
                self.say(f"lander of {self.repo}: {what}: stopped restoring the run "
                         f"after {MOVE_RERUN_REFUSALS_MAX} refusals: {said.said}")
            return not stopped
        cancels = [one for one in events if one.get("event") == queue_file.CANCEL
                   and one.get("purpose") == MOVE]
        if cancels:
            return self.advance_move_cancel(read, commit, cancels, batch=batch)
        try:
            checked = self.ci.move_check(self.place, commit, read, self.clock())
        except ci.KeyringLocked:
            raise
        except ci.ReadFailed as exc:
            self.record_move_wait("read refused", (), 0, str(exc), batch=batch)
            return False
        if checked.blocked or (not checked.jobs and not checked.missed):
            return False
        if checked.missed:
            self.record_move_wait("label under full", checked.missed,
                                  checked.label_count, None, batch=batch)
            return False
        if not checked.to_free:
            self.record_move_wait("destination unavailable", checked.jobs,
                                  checked.label_count, None, batch=batch)
            return False
        jobs = tuple(job for job in checked.jobs if job.run in read.runs)
        if not jobs:
            return False
        runs = sorted({one.run for one in jobs})
        said = self.ci.cancel(self.place, runs, timeout_s=self.remote_bound())
        state = "asked" if said.code == 0 else "refused"
        queue_file.append(self.repo, {
            "event": queue_file.CANCEL, "batch": batch,
            "purpose": MOVE, "move": self.move_id(batch=batch),
            "state": state, "runs": runs, "jobs": [dataclasses.asdict(one) for one in jobs],
            "label_count": checked.label_count, "asked_s": self.clock(),
            "bound_s": self.remote_bound() or queue_ci.PUSH_TIMEOUT_S,
            "code": said.code, "said": said.said}, self.env)
        what = f"batch {batch}"
        if said.code == 0:
            self.say(f"lander of {self.repo}: {what}: cancelling run "
                     f"{', '.join(runs)} to move {', '.join(one.name for one in jobs)}")
        else:
            self.say(f"lander of {self.repo}: {what}: cancellation for a queued-job "
                     f"move failed: {said.said}")
        return True

    def record_move_wait(self, state: str, jobs: Sequence[queue_ci.MoveJob],
                         label_count: int, said: str | None, *,
                         batch: str | None = None, head: str | None = None) -> None:
        """Record one distinct old queued-job wait and say it once."""
        events = self.move_events(batch=batch, head=head)
        keys = sorted([one.run, one.name] for one in jobs)
        if any(one.get("event") == queue_file.RUN and one.get("kind") == MOVE_WAIT
               and one.get("state") == state and one.get("job_keys") == keys
               for one in events):
            return
        self.append_move_run(
            MOVE_WAIT, batch=batch, head=head, state=state, job_keys=keys,
            jobs=[dataclasses.asdict(one) for one in jobs], label_count=label_count,
            **({} if said is None else {"said": said}))
        what = f"batch {batch}" if batch is not None else f"the target at {str(head)[:12]}"
        names = ", ".join(one.name for one in jobs) or "its queued jobs"
        detail = f": {said}" if said else ""
        self.say(f"lander of {self.repo}: {what}: {names}: queued-job move waits: "
                 f"{state}{detail}")

    def advance_move_cancel(self, read: queue_ci.Read, commit: str,
                            cancels: list[dict], *, batch: str) -> bool:
        """Wait out a move's cancel, then execute its bounded route window."""
        first, latest = cancels[0], cancels[-1]
        runs = tuple(str(one) for one in first.get("runs") or () if str(one) in read.runs)
        if not runs:
            return False
        going = [one for one in runs if one in read.going]
        if going:
            if latest.get("state") == "asked":
                asked_s = float(latest.get("asked_s") or 0)
                bound_s = float(latest.get("bound_s") or queue_ci.PUSH_TIMEOUT_S)
                if self.clock() - asked_s < bound_s:
                    return True
            said = self.ci.cancel(self.place, going, timeout_s=self.remote_bound())
            queue_file.append(self.repo, {
                "event": queue_file.CANCEL, "batch": batch,
                "purpose": MOVE, "move": self.move_id(batch=batch),
                "state": "asked" if said.code == 0 else "refused", "runs": list(runs),
                "jobs": list(first.get("jobs") or ()),
                "label_count": first.get("label_count"), "asked_s": self.clock(),
                "bound_s": self.remote_bound() or queue_ci.PUSH_TIMEOUT_S,
                "code": said.code, "said": said.said}, self.env)
            return True
        if latest.get("state") != "done":
            queue_file.append(self.repo, {
                "event": queue_file.CANCEL, "batch": batch,
                "purpose": MOVE, "move": self.move_id(batch=batch),
                "state": "done", "runs": list(runs),
                "jobs": list(first.get("jobs") or ()),
                "label_count": first.get("label_count")}, self.env)
            return True
        jobs = tuple(queue_ci.MoveJob(str(one["run"]), str(one["name"]),
                                      float(one["wait_s"]))
                     for one in first.get("jobs") or () if str(one["run"]) in runs)
        self.execute_move(commit, runs, jobs, int(first.get("label_count") or 0),
                          batch=batch)
        return True

    def execute_move(self, commit: str, runs: Sequence[str], jobs: Sequence[queue_ci.MoveJob],
                     label_count: int, *, batch: str | None = None,
                     head: str | None = None) -> None:
        """Route, rerun once, read the destination, and unroute in one bounded window."""
        fields = self.move_fields(batch=batch, head=head)
        started_s = self.clock()
        route = self.ci.route(self.place)
        self.append_move_run(
            MOVE_ROUTE, **fields, code=route.code, said=route.said, at_s=started_s,
            runs=list(runs), jobs=[dataclasses.asdict(one) for one in jobs],
            label_count=label_count)
        latest: list[dict] = []
        try:
            rerun = self.ci.rerun(self.place, runs, failed=True,
                                  timeout_s=self.remote_bound())
            self.append_move_run(MOVE_RERUN, **fields, runs=list(runs),
                                 code=rerun.code, said=rerun.said)
            state = "route refused" if route.code != 0 else "rerun refused"
            if route.code == 0 and rerun.code == 0:
                try:
                    moved, latest = self.ci.wait_moved(self.place, commit, runs, jobs)
                except ci.KeyringLocked:
                    self.wait_for_keyring()
                    state = "waiting for the keyring"
                except ci.ReadFailed as exc:
                    state = "read refused"
                    latest = [{"said": str(exc)}]
                else:
                    state = "moved" if moved else "did not take"
        finally:
            unroute = self.ci.route(self.place, undo=True)
            ended_s = self.clock()
            self.append_move_run(MOVE_UNROUTE, **fields, code=unroute.code,
                                 said=unroute.said, at_s=ended_s)
        self.append_move_run(
            MOVE, **fields, state=state, runs=list(runs),
            jobs=[dataclasses.asdict(one) for one in jobs], label_count=label_count,
            window_start_s=started_s, window_end_s=ended_s,
            unroute_code=unroute.code, result=latest)
        what = f"batch {batch}" if batch is not None else f"the target at {str(head)[:12]}"
        self.say(f"lander of {self.repo}: {what}: queued-job move {state}; route was on "
                 f"for {max(0.0, ended_s - started_s):g} s"
                 + ("" if unroute.code == 0 else f"; unroute failed: {unroute.said}"))

    def read_cancel_records(self, *, batch: str | None = None, head: str | None = None,
                            read: queue_ci.Read | None = None) -> list[dict]:
        """The recorded cancels of one running batch or target read since its rerun.
        Given the `read`, a run it finds at a later attempt than the attempt a record
        cancelled was run again by hand since, so it is left out of that record, and a
        record left with no run is left out (`_rerun_by_hand`)."""
        return self._read_cancels(batch=batch, head=head, read=read)[0]

    def _read_cancels(self, *, batch: str | None, head: str | None,
                      read: queue_ci.Read | None) -> tuple[list[dict], set[str]]:
        """`read_cancel_records`, and the runs it left out as run again by hand."""
        found: list[dict] = []
        for event in queue_file.read(self.repo, self.env).events:
            same = (event.get("event") == queue_file.CANCEL
                    and event.get("purpose") == READ
                    and event.get("batch") == batch and event.get("head") == head)
            if same:
                found.append(event)
                continue
            rerun = (event.get("event") == queue_file.RUN
                     and event.get("kind") == RERUN
                     and event.get("batch") == batch and event.get("head") == head)
            if rerun:
                found.clear()
        if read is None:
            return found, set()
        kept: list[dict] = []
        by_hand: set[str] = set()
        for event in found:
            later = _rerun_by_hand(event, read)
            if not later:
                kept.append(event)
                continue
            by_hand |= later
            runs = [run for run in event.get("runs") or () if str(run) not in later]
            if runs:
                kept.append({**event, "runs": runs})
        return kept, by_hand

    def guard_read_cancel(self, read: queue_ci.Read, *, batch: str | None = None,
                          head: str | None = None) -> queue_ci.Read:
        """Leave a lander-cancelled gating job out of the read that caused its cancel, so
        a red job beside it still reads red. A run read at a later attempt than its
        cancel's was run again by hand, and is read as itself. A gating job the lander
        cancelled gave no verdict, so it never counts as green, whether the run's attempt
        is known or not: a read that would be green only with it left out stays
        cancelled."""
        records = self.read_cancel_records(batch=batch, head=head, read=read)
        accepted = {
            str(run)
            for event in records
            if event.get("state") in ("asked", "done", "owed")
            and event.get("code") in (None, 0)
            for run in event.get("runs") or ()
        }
        preserved = {
            str(run)
            for event in records if event.get("preserve_cancelled")
            for run in event.get("runs") or ()
        }
        active = tuple(run for run in read.going if run in accepted)
        if active:
            return dataclasses.replace(read, word=ci.PENDING, cancelling=active)
        own = (accepted - preserved).intersection(read.runs)
        if read.word != queue_ci.CANCELLED or not own:
            return read
        word = queue_ci.without_cancelled(read, own)
        if word == ci.GREEN:
            return read
        return dataclasses.replace(read, word=word)

    def cancel_running_read(self, read: queue_ci.Read, *, batch: str,
                            start: bool = False) -> bool:
        """Cancel ungated work after a red read; whether this read still waits.

        A successful ask is made again only when its recorded bound has passed. A
        refusal is tried again on the next pass. Once the runs have ended, the cancel
        is recorded done and the caller may rerun or read their failures. Each record
        keeps the attempt of each run it names, where the read gives one; a run read at
        a later attempt was run again by hand, and is cancelled only as `start` would
        cancel any run, its own attempt recorded then.
        """
        records, by_hand = self._read_cancels(batch=batch, head=None, read=read)
        if not records and not start:
            return False
        if not read.going:
            asked = [event for event in records if event.get("state") == "asked"]
            if asked and (not records or records[-1].get("state") != "done"):
                runs = sorted({str(run) for event in asked
                               for run in event.get("runs") or ()})
                queue_file.append(self.repo, {
                    "event": queue_file.CANCEL, "state": "done", "purpose": READ,
                    "batch": batch, "runs": runs,
                    **_attempts_field(_recorded_attempts(asked), runs)}, self.env)
                return True
            return False

        latest: dict[str, dict] = {}
        for event in records:
            for run in event.get("runs") or ():
                latest[str(run)] = event
        now = self.clock()
        due: list[str] = []
        for run in read.going:
            if run in by_hand and not start:
                continue
            event = latest.get(run)
            if event is None or event.get("state") != "asked":
                due.append(run)
                continue
            asked_s = float(event.get("asked_s") or 0)
            bound_s = float(event.get("bound_s") or queue_ci.PUSH_TIMEOUT_S)
            if now - asked_s >= bound_s:
                due.append(run)
        if not due:
            return True
        bound_s = self.remote_bound() or queue_ci.PUSH_TIMEOUT_S
        cancelled = self.ci.cancel(self.place, due, timeout_s=self.remote_bound())
        state = "asked" if cancelled.code == 0 else "refused"
        queue_file.append(self.repo, {
            "event": queue_file.CANCEL, "state": state, "purpose": READ,
            "batch": batch, "runs": due, "asked_s": now,
            "bound_s": bound_s, "code": cancelled.code, "said": cancelled.said,
            "preserve_cancelled": read.word == queue_ci.CANCELLED,
            **_attempts_field({run: read.attempt_of(run) for run in due}, due)},
            self.env)
        what = f"batch {batch}"
        if cancelled.code != 0:
            self.say(f"lander of {self.repo}: {what}: cancellation of run "
                     f"{', '.join(due)} failed: {cancelled.said}")
        else:
            self.say(f"lander of {self.repo}: {what}: cancelling run "
                     f"{', '.join(due)} after every gating job ended")
        return True

    def _escalate_unsent(self, queue: queue_file.Queue, *, handled: set[str]) -> bool:
        """Tell the director once for any final-unsent member notice not yet escalated.

        Scans `queue` in memory so historic unsent notices that already have a local
        director row, reached another recipient, or were dropped cause no extra queue
        reads or comms sends even after comms' keep window expires.
        """
        if self.teller.comms is None:
            return False
        newest: dict[str, dict] = {}
        dropped: set[str] = set()
        director_done: set[str] = set()
        for one in queue.told:
            local = str(one.get("key") or "")
            newest[local] = one
            if one.get("delivery") == telling.DROPPED:
                dropped.add(local)
            source = _director_source_key(one)
            if source is not None:
                director_done.add(source)
        by_source: dict[str, list[dict]] = {}
        for one in newest.values():
            if not one.get("member"):
                continue
            source = _member_source_key(one)
            if source is None:
                raw = one.get("source_key")
                source = (raw if isinstance(raw, str) and raw
                          else str(one.get("key") or "").rsplit(":", 1)[0])
            by_source.setdefault(source, []).append(one)
        escalated = False
        for source, rows in by_source.items():
            if source in handled or source in director_done:
                continue
            unsent = next((one for one in rows
                           if one.get("delivery") == telling.UNSENT
                           and str(one.get("key") or "") not in dropped
                           and _member_source_key(one) is not None), None)
            if unsent is None:
                continue
            tried = [one for one in rows
                     if not one.get("owner") or one.get("delivery") == telling.NOBODY]
            if not tried or any(
                    one.get("delivery") not in telling.NOT_DELIVERED
                    or one.get("delivery") == telling.OFFLINE
                    or one.get("retryable") is True for one in tried):
                continue
            self.tell_unsent(unsent, queue=queue)
            director_done.add(source)
            escalated = True
        return escalated

    def batches(self, queue: queue_file.Queue) -> None:
        """Advance each running batch in the landing order, cascade a batch whose lower
        batch did not land, build each waiting group (a survivors group outside a hunt
        where `survivors_place` says, any other on the target's head), and build a beside
        batch, a stack beside a hunt, a stack, or take waiting members. While the critical
        hold is on, each batch built of others is decided first (`held_step`), and only
        the member the hold is for is built (`build_alone`)."""
        running = queue.trees().landing_order()
        held = carrying(self.carry_place)
        for batch in running:
            if self.short and held is not None and batch.id == held.batch:
                if self.critical is not None and not batch.alone:
                    self.held_carry_step(batch)
                continue
            now = queue_file.read(self.repo, self.env)
            found = now.batch(batch.id)
            if found is not None and not found.ended:
                try:
                    if self.critical is not None and not found.alone:
                        if self.held_step(now, found):
                            continue
                        # The decision may have read its CI and its local check.
                        now = queue_file.read(self.repo, self.env)
                        found = now.batch(batch.id) or found
                    if self.cascade(now, found):
                        continue
                    self.advance(now, found)
                except _MemberWait:
                    continue
                except ci.KeyringLocked:
                    self.wait_for_keyring()
        if self.short:
            self.build_during_carry()
            return
        if self.critical is not None:
            self.build_alone(running)
            return
        built = False
        now = queue_file.read(self.repo, self.env)
        groups = now.regrouped()
        for source, members in _goes_first(now, groups, idle=not running):
            paused = queue_file.read(self.repo, self.env).paused
            members, alone = _grouped(members, paused=paused is not None,
                                      started_idle=not running and not built)
            if members:
                latest = queue_file.read(self.repo, self.env)
                fields = latest.group_fields(source)
                self.build(latest, members, source=source,
                           role=fields.get("role"), group_id=fields.get("group_id"),
                           alone=alone,
                           **({} if alone else self.survivors_place(latest, source)))
                built = True
                if alone:
                    return
        if built:
            return
        now = queue_file.read(self.repo, self.env)
        still_running = now.running_batches()
        if still_running:
            if self.build_beside(now):
                return
            if self.stack_beside(now):
                return
            if not groups:
                self.stack(now, still_running)
            return
        if running:
            return
        members = take(now)
        if members:
            self.build(now, members, alone=members[0].band == queue_file.ALONE_BAND)

    def build_during_carry(self) -> None:
        """The last step of a short pass while a carry's check this process started runs:
        with no critical hold, `stack` builds the next batch on the newest batch's place
        and pushes it: the survivors group `_carry_group` names, else waiting members.
        Nothing is built beside a hunt (`build_beside`, `stack_beside`), and the carry's
        check is not touched: builds use the lander's worktree, the check runs in the
        carry's."""
        held = carrying(self.carry_place)
        if held is None or held.handle is None or self.critical is not None:
            return
        now = queue_file.read(self.repo, self.env)
        group = None
        groups = now.regrouped()
        if groups:
            builds, group = _carry_group(now, groups)
            if not builds:
                return
        self.building = True
        try:
            self.stack(now, now.trees().landing_order(), group=group)
        finally:
            self.building = False

    def build_beside(self, queue: queue_file.Queue) -> bool:
        """Build one batch beside a hunt, on the target's head, when exactly one hunt
        runs, every running batch belongs to it, and `take` gives members; whether one
        was built. The caller has built no source group this pass, so every group still
        unbuilt is one the pause keeps back."""
        if not queue.trees().beside_open():
            return False
        members = take_batched(queue)
        if not members:
            return False
        self.build(queue, members, beside=True)
        return True

    def stack_beside(self, queue: queue_file.Queue) -> bool:
        """Build one batch of the old urgent members that wait, with those at a batched
        level before the plain one (while paused, only those whose level lands while
        paused), on the newest running batch of
        the beside tree while one hunt runs (`queue_file.Trees.beside_tree`), when that
        tree runs fewer than `batches_at_once` batches and its newest is no source group
        and may take a stack (`stackable`); whether one was built. `build` takes only the
        members of that batch's target. The caller has built no source group this pass,
        so every group still unbuilt is one the pause keeps back."""
        tree = queue.trees().beside_tree()
        if not tree or len(tree) >= self.batches_at_once:
            return False
        below = tree[-1]
        if below.source is not None or not self.stackable(below):
            return False
        members = [one for one in _takeable(queue)
                   if one.band == queue_file.URGENT_BAND
                   or (one.band == queue_file.BATCHED_BAND and one.before_plain
                       and (queue.paused is None or one.lands_while_paused))]
        if not members:
            return False
        self.build(queue, members, base=str(below.candidate), target=below.target,
                   on=below.id)
        return True

    def holds(self) -> None:
        """Apply member exits to every hold, and later-comparison exits to every presence
        hold (not to one with `cause: merge`, which only its finish or leave ends). Each
        comparison head is read once, and every hold at it is judged on that read: a
        run the pass records is new to all of them, not only the first."""
        queue = queue_file.read(self.repo, self.env)
        heads: dict[str, dict | None] = {}
        for member in queue.held():
            hold = next((one for one in reversed(queue.events)
                         if one.get("event") == queue_file.HOLD
                         and one.get(write.ROUND) == member.name
                         and one.get("stage") == member.stage
                         and one.get("tip") == member.tip), None)
            if hold is None:
                continue
            try:
                self.read_member(member)
            except _MemberUnread as exc:
                # Held already: it holds up nobody, so it is only said.
                self.unread.pop(member.key, None)
                self.say(f"lander of {self.repo}: {exc}; its hold stays")
                continue
            except _MemberWait:
                continue
            except _MemberGone as exc:
                self.end_member(member, exc.kind, reason=exc.why,
                                batch=hold.get("batch"))
                continue
            if hold.get("cause") == queue_file.MERGE_CAUSE:
                continue
            head = str(hold.get("comparison") or "")
            if not head:
                continue
            if head not in heads:
                heads[head] = self.read_hold_head(head)
            known = heads[head]
            if known is None:
                continue
            own = list(known.get("failures") or [])
            compared = failing.comparison(hold.get("failures") or [], known, own)
            new = [one["failure"] for one in compared if one["result"] == "new"]
            uncertain = [one for one in compared if one["result"] == "not compared"]
            if uncertain and not new:
                continue
            if new and hold.get("role") == CONFIRMATION:
                self.end_member(member, queue_file.EJECTED,
                                reason=f"CI red: confirmation failed: {failing.said(new)}",
                                batch=hold.get("batch"), failures=new,
                                confirmation=hold.get("batch"), comparison=head)
                continue
            role = CONFIRMATION if new else "released"
            group_id = f"{hold.get('batch')}:{role}:{member.line}"
            queue_file.append(self.repo, {
                "event": queue_file.RELEASED, write.ROUND: member.name,
                "stage": member.stage, "tip": member.tip, "batch": hold.get("batch"),
                "role": role, "group_id": group_id,
                "why": "a later comparison proved the failure new" if new
                else "a later comparison showed the target's own failure"}, self.env)
            self.mirror(member.name, member.stage, queue_log.RELEASED,
                        {"tip": member.tip, "batch": hold.get("batch"),
                         "why": "a later comparison proved the failure new" if new
                         else "a later comparison showed the target's own failure"})
            self.tell_member(member, "released", f"released:{group_id}:{member.line}",
                             f"{member.name} {member.stage} was released from its hold "
                             f"because a later comparison {'proved the failure new' if new else 'showed the target had the failure too'}.")

    def read_hold_head(self, head: str) -> dict | None:
        """Read a later hand-started full run at a held comparison head."""
        queue = queue_file.read(self.repo, self.env)
        before = queue.main_at(head)
        try:
            read = self.ci.read_full(self.place, head)
        except ci.KeyringLocked:
            raise
        except ci.ReadFailed:
            return None
        if before is not None and list(before.get("run") or ()) == list(read.runs):
            return None
        if read.word == ci.GREEN:
            return self.main_read(queue_file.GREEN, head, read, [])
        if read.word != ci.RED:
            return None
        try:
            failures = self.ci.failures(self.place, head, read,
                                        timeout_s=self.remote_bound())
        except queue_ci.RanOut:
            if not self.short:
                raise
            return None
        return self.main_read(queue_file.RED, head, read, failures)

    def cascade(self, queue: queue_file.Queue, batch: queue_file.Batch) -> bool:
        """End stacked `batch` when its batch below ended without landing, or when its
        base can no longer reach the target: it is neither on the target nor the
        candidate of its batch below, and no longer that batch's place (`places`)."""
        if batch.on is None:
            return False
        below = queue.batch(batch.on)
        if below is not None and not below.ended and self.given_up(queue, batch, below):
            self.end_batch(batch, f"the merge it stood on, {batch.main[:12]}, was given up")
            return True
        if below is None or not below.ended or below.why == LANDED_WHY:
            return False
        if below.why == CRITICAL_WHY:
            self.end_for_hold(batch)
            return True
        why = f"the batch below, {below.id}, ended: {below.why}"
        self.end_batch(batch, why)
        return True

    def given_up(self, queue: queue_file.Queue, batch: queue_file.Batch,
                 below: queue_file.Batch) -> bool:
        """Whether stacked `batch`'s base can no longer reach the target: it is not the
        candidate of `below`, the batch it is on, nor on the target's head, nor `below`'s
        place."""
        if batch.main == below.candidate:
            return False
        git = QueueGit(self.root)
        head = None if batch.target is None else git.branch(batch.target)
        if (head is not None and git.present([batch.main])
                and git.is_ancestor(batch.main, head)):
            return False
        return self.places(queue).get(below.id) != batch.main

    def places(self, queue: queue_file.Queue) -> dict[str, str | None]:
        """Each running batch's place, by id: where the target will be once it has
        landed, in the landing order. The first batch's is its merge onto the target's
        head when one is recorded and in git (`kept_merge`), else its candidate; a later
        one's is its candidate when it was built on the place before it, else its merge
        onto that place, else None, and so is every place after one that is None. A batch
        whose landing commit is on the target already (`on_target`) has the target's head
        as its place."""
        git = QueueGit(self.root)
        found: dict[str, str | None] = {}
        prior: str | None = None
        for index, batch in enumerate(queue.trees().landing_order()):
            head = None if batch.target is None else git.branch(batch.target)
            if head is not None and self.on_target(batch, head) is not None:
                place: str | None = head
            elif index == 0:
                kept = None if head is None else self.kept_merge(batch, head)
                place = batch.candidate if kept is None else str(kept["commit"])
            elif prior is None:
                place = None
            elif batch.main == prior:
                place = batch.candidate
            else:
                kept = self.kept_merge(batch, prior)
                place = None if kept is None else str(kept["commit"])
            found[batch.id] = place
            prior = place
        return found

    def place_after(self, queue: queue_file.Queue, *, merge: bool = True
                    ) -> tuple[queue_file.Batch, str] | None:
        """While a carry's check runs, the newest running batch and its place, once each
        missing merge onto a place has been made, oldest first: the carry's path rule
        (`carry_rule`) is asked for the batch onto the place before it, then the batch is
        merged there (`merge_onto`) and the merge recorded (`carry merge`). A batch on the
        carried batch's stack that has no place and is sure to end (listed failures, a
        refused rule, or a merge `merge_onto` ends: a conflict, a hook's refusal, a
        member put aside, or a third failure only on top) is ended now as `the target
        moved`, and its members wait for the next batch. A failure still being counted
        leaves the batch. Without `merge` (no member waits) only those
        with listed failures are ended. None when nothing may be built on: a batch off
        that stack has no place, or the lander's worktree is left for the next pass."""
        held = carrying(self.carry_place)
        if held is None:
            return None
        for _ in range(len(queue.batches) + 1):
            now = queue_file.read(self.repo, self.env)
            running = now.trees().landing_order()
            if not running:
                return None
            if any(self.cascade(now, one) for one in running):
                continue
            places = self.places(now)
            missing = next((one for one in running if places[one.id] is None), None)
            if missing is None:
                newest = running[-1]
                return newest, str(places[newest.id])
            index = running.index(missing)
            if index == 0 or not _stands_on(now, missing, held.batch):
                return None
            prior = str(places[running[index - 1].id])
            if _newest(missing.runs, FAILURES) is not None:
                self.end_moved(missing)
                continue
            if not merge or not self.merge_ahead(missing, prior):
                return None
        return None

    def merge_ahead(self, batch: queue_file.Batch, onto: str) -> bool:
        """Merge `batch` onto `onto`, the place of the batch before it, by the same
        table as `merge_onto`, and record it (`carry merge`). End it as `the target
        moved` when the carry's path rule refuses it or `merge_onto` says the carry
        ends, recording why. False when the rule can't be read, the worktree is left
        for the next pass, or a failure is still being counted, so the batch stays."""
        try:
            common, why = self.carry_rule(batch, onto)
        except GitError:
            return False
        if common is None:
            return False
        if why is not None:
            self.run_event(batch, CARRY_MERGE, why=why, **common)
            self.end_moved(batch)
            return True
        commit, why, rebuilt = self.merge_onto(batch, onto)
        if commit is None and why is None:
            return False
        if why is not None:
            self.run_event(batch, CARRY_MERGE, why=why, **common)
            self.end_moved(batch)
            return True
        self.run_event(batch, CARRY_MERGE, commit=commit,
                       **({"rebuilt": rebuilt} if rebuilt else {}), **common)
        self.say(f"lander of {self.repo}: batch {batch.id}: merged onto {onto[:12]} "
                 f"ahead, at {commit[:12]}")
        return True

    def stack(self, queue: queue_file.Queue, running: list[queue_file.Batch], *,
              group: tuple[str, int] | None = None) -> None:
        """Build one batch where `stack_place` says a stack may stand, if anywhere. The
        batch is of the members `take_batched` gives, or, with `group` (a survivors group
        `_carry_group` named during a carry's check), of that group's members as
        `_grouped` builds them, with its `source`, `role` and `group_id`; a waiting group
        counts as members waiting. Making the places of a carry's check can end a
        survivors batch, whose group is then asked for as `_carry_group` does, so it is
        built before the members it goes before."""
        waiting = group is not None or bool(take_batched(queue))
        if not waiting and not self.building:
            return
        found = self.stack_place(queue, running, merge=waiting)
        if found is None:
            return
        below, base = found
        if self.building:
            queue = queue_file.read(self.repo, self.env)
            groups = queue.regrouped()
            if group is None and groups:
                builds, group = _carry_group(queue, groups)
                if not builds:
                    return
        if group is not None:
            members = next((found for source, found in queue.regrouped()
                            if source == group), [])
            members, _alone = _grouped(members, paused=queue.paused is not None,
                                       started_idle=False)
            if members:
                fields = queue.group_fields(group)
                self.build(queue, members, source=group, role=fields.get("role"),
                           group_id=fields.get("group_id"), base=base,
                           target=below.target, on=below.id)
            return
        members = take_batched(queue)
        if members:
            self.build(queue, members, base=base, target=below.target, on=below.id)

    def stack_place(self, queue: queue_file.Queue, running: list[queue_file.Batch], *,
                    merge: bool = True) -> tuple[queue_file.Batch, str] | None:
        """The newest of the `running` batches and the commit a batch stacked on it is
        built on, when fewer than `batches_at_once` batches run, a survivors group among
        them counting, no other source group runs, and that batch may take a stack
        (`stackable`); else None. A survivors group of a hunt's tree runs alone like the
        hunt's other groups. The commit is the batch's recorded place when it has one,
        else its candidate. While a carry's check runs, the count leaves out a batch whose
        deciding jobs are over (`queue_file.deciding_jobs_run`), and the commit is the
        newest batch's place, made when missing unless `merge` is false (`place_after`).
        At a `batches_at_once` of 1 nothing stacks."""
        counted = [one for one in running
                   if not self.building or queue_file.deciding_jobs_run(one)]
        if not running or self.batches_at_once < 2 or len(counted) >= self.batches_at_once:
            return None
        trees = queue.trees()
        if any(one.source is not None
               and (one.role != SURVIVORS or trees.hunting(one)) for one in running):
            return None
        if self.building:
            found = self.place_after(queue, merge=merge)
            if found is None:
                return None
            below, base = found
        else:
            below = running[-1]
            base = self.places(queue).get(below.id) or str(below.candidate)
        return (below, base) if self.stackable(below) else None

    def survivors_place(self, queue: queue_file.Queue, source: tuple[str, int]) -> dict:
        """The `base`, `target` and `on` a full pass builds the group `source` with: for
        a survivors group outside a hunt (`_survivors_outside_hunt`), where `stack_place`
        says a stack may stand now, when that batch lands on the target the group's own
        batch was built for. Empty for any other group and when there is no such place:
        the group is built on the target's head at once, so it waits for no place."""
        batch = queue.batch(source[0])
        if batch is None or not _survivors_outside_hunt(
                queue, source, queue.group_fields(source).get("role")):
            return {}
        found = self.stack_place(queue, queue.running_batches())
        if found is None or found[0].target != batch.target:
            return {}
        below, base = found
        return {"base": base, "target": below.target, "on": below.id}

    def stackable(self, batch: queue_file.Batch) -> bool:
        """Whether a new batch may be built on `batch` now: never on one built alone,
        one not pushed or one whose newest local run failed. One with a red, cancelled
        or absent reading takes one only while its one rerun goes on the jobs that were
        red or cancelled before it (`rerun_on_red_jobs`)."""
        if batch.alone or batch.candidate is None or batch.target is None:
            return False
        if not any(one.get("kind") == PUSHED for one in batch.runs):
            return False
        local = _newest(batch.runs, LOCAL)
        if local is not None and local.get("exit_code") not in (None, 0):
            return False
        if not any(one.get("kind") == READ and one.get("reading") in _STOPPED
                   for one in batch.runs):
            return True
        return self.rerun_on_red_jobs(batch)

    def rerun_on_red_jobs(self, batch: queue_file.Batch) -> bool:
        """Whether `batch`'s one rerun of its red run has started and every job still
        open is one that was red or cancelled before it. The rerun must have been asked
        of CI runs and taken, and no reading after it be red, cancelled or absent; a
        reading after it must show the run going again or green, and the latest jobs of
        its runs must show a job the jobs before it (its `before_jobs`) did not hold, so
        the new attempt is the one read. A job still open that was green, skipped,
        neutral or not yet ended before, or that the jobs before it did not list, keeps
        the stack off, as does a rerun with no jobs recorded before it (one an older
        lander wrote) or a failed read of the jobs. The log and CI's jobs are all it
        reads, so a restarted lander decides the same."""
        rerun = _newest(batch.runs, RERUN, why=RED_WHY)
        if (rerun is None or not rerun.get("runs") or rerun.get("code") not in (None, 0)
                or rerun.get("local")):
            return False
        after = batch.runs[next(index for index, one in enumerate(batch.runs)
                                if one is rerun) + 1:]
        reads = [one.get("reading") for one in after if one.get("kind") == READ]
        if not reads or any(one in _STOPPED for one in reads):
            return False
        before = [one for one in rerun.get("before_jobs") or ()
                  if isinstance(one, Mapping)]
        if not before:
            return False
        try:
            latest = self.ci.latest_jobs(
                self.place, str(batch.candidate),
                tuple(str(one) for one in rerun.get("runs") or ()))
        except ci.KeyringLocked:
            raise
        except ci.ReadFailed:
            return False
        before_ids = {(str(one.get("run")), str(one.get("job"))) for one in before}
        if all((str(one.get("run")), str(one.get("job"))) in before_ids for one in latest):
            return False
        had = {(str(one.get("run")), str(one.get("name"))): one for one in before}
        for job in latest:
            if job.get("status") == "completed":
                continue
            was = had.get((str(job.get("run")), str(job.get("name"))))
            if (was is None or was.get("status") != "completed"
                    or was.get("conclusion") in _NO_RED_VERDICT):
                return False
        return True

    # -- the critical hold ---------------------------------------------------------------

    def mark_hold(self) -> None:
        """Keep the critical hold's place in the queue file as this pass found it: a
        `critical hold` event `on` when it is on and the file leaves none open, `off`
        when it is off and the file leaves one open. Then tell its start and lift, and
        the members of each batch it ended, what is not yet told."""
        with queue_file.appending(self.repo, self.env) as (queue, add):
            found = critical_hold.newest(queue)
            is_open = found is not None and found[1].get("state") == critical_hold.ON
            if self.critical is not None and not is_open:
                member = self.critical.member
                add({"event": queue_file.CRITICAL_HOLD, "state": critical_hold.ON,
                     write.ROUND: member.name, "stage": member.stage,
                     "at_s": self.clock()})
                self.say(f"lander of {self.repo}: critical hold for {member.name} "
                         f"{member.stage}: other batches wait")
            elif self.critical is None and is_open:
                add({"event": queue_file.CRITICAL_HOLD, "state": critical_hold.OFF,
                     "at_s": self.clock()})
                self.say(f"lander of {self.repo}: critical hold lifted")
            self.hold_line = critical_hold.open_hold(queue)
        self.tell_hold()

    def tell_hold(self) -> None:
        """Tell the queue owner and the director (`tell_director`) of the newest hold's
        start and of its lift, each once under a key named by its event's line, and
        each member of a batch it ended (`tell_ended_for_hold`) not yet told."""
        queue = queue_file.read(self.repo, self.env)
        start = next((line for line in range(len(queue.events), 0, -1)
                      if queue.events[line - 1].get("event") == queue_file.CRITICAL_HOLD
                      and queue.events[line - 1].get("state") == critical_hold.ON), None)
        if start is None:
            return
        began = queue.events[start - 1]
        key = f"critical hold:{critical_hold.ON}:{start}"
        if not telling.sends_of(queue, key):
            self.tell_director(
                "critical hold", key,
                f"{self.repo}'s queue holds its other batches for the critical build "
                f"{began.get(write.ROUND)} {began.get('stage')}: no other batch runs CI "
                "until it lands, is ejected, leaves, is lowered or is set aside. A "
                "running batch whose CI ends within let_finish_minutes may finish; the "
                "others are ended, and their members keep their places.")
        lifted = next((line for line in range(len(queue.events), start, -1)
                       if queue.events[line - 1].get("event") == queue_file.CRITICAL_HOLD
                       and queue.events[line - 1].get("state") == critical_hold.OFF),
                      None)
        if lifted is not None:
            key = f"critical hold:{critical_hold.OFF}:{lifted}"
            if not telling.sends_of(queue_file.read(self.repo, self.env), key):
                self.tell_director(
                    "critical hold", key,
                    f"{self.repo}'s queue lifted its critical hold: the waiting builds "
                    "go on in level order.")
        for event in queue.events[start:]:
            if (event.get("event") == queue_file.BATCH
                    and event.get("state") == queue_file.ENDED
                    and event.get("why") == CRITICAL_WHY):
                self.tell_ended_for_hold(str(event.get("id")),
                                         list(event.get("critical") or ("", "")))

    def lift_after_landing(self) -> None:
        """Before the target's full runs are read at the pass's end: when the queue file
        shows no critical hold any more, the hold is over for the rest of the pass, so a
        landing that ends a red spell is pushed for its full run now, and the lift is
        recorded and told."""
        if self.critical is None:
            return
        if queue_file.read(self.repo, self.env).critical_hold() is not None:
            return
        self.critical = None
        self.mark_hold()

    def critical_names(self) -> list[str]:
        """The round and stage of the build the hold is for, as this pass found it, else
        as the open hold's `on` event names it."""
        if self.critical is not None:
            return [self.critical.member.name, self.critical.member.stage]
        queue = queue_file.read(self.repo, self.env)
        line = critical_hold.open_hold(queue)
        began = {} if line is None else queue.events[line - 1]
        return [str(began.get(write.ROUND) or ""), str(began.get("stage") or "")]

    def held_step(self, queue: queue_file.Queue, batch: queue_file.Batch) -> bool:
        """The critical hold's step for a running batch built of others: decide it once
        for this hold (`decide_held`), end it at once when so decided, and end it at its
        `until` when it has not landed by then, after one more step that may land it,
        and end it with the batch below it when that one ended (`cascade`); whether the
        pass's own step for it is done. A batch whose landing commit is on
        the target already is left to that step, which finishes it as landed."""
        record = critical_hold.decision(batch, self.hold_line)
        if record is None:
            record = self.decide_held(queue, batch)
            if record is None:
                return True
            batch = queue_file.read(self.repo, self.env).batch(batch.id) or batch
        if record.get("decision") == critical_hold.END:
            if self.landed_already(batch):
                return False
            self.end_for_hold(batch)
            return True
        if self.cascade(queue_file.read(self.repo, self.env), batch):
            return True
        if self.clock() < float(record.get("until") or 0):
            return False
        try:
            self.advance(queue_file.read(self.repo, self.env), batch)
        except _MemberWait:
            pass
        found = queue_file.read(self.repo, self.env).batch(batch.id)
        if found is not None and not found.ended and not self.landed_already(found):
            self.end_for_hold(found)
        return True

    def held_carry_step(self, batch: queue_file.Batch) -> None:
        """In a short pass, for the batch whose carry's check runs in the background:
        decide it once for this hold, and end it when so decided or once its `until`
        has passed; `resolve_carry` then ends its check at the next pass."""
        record = critical_hold.decision(batch, self.hold_line)
        if record is None:
            record = self.decide_held(queue_file.read(self.repo, self.env), batch)
            if record is None:
                return
        if (record.get("decision") == critical_hold.END
                or self.clock() >= float(record.get("until") or 0)):
            found = queue_file.read(self.repo, self.env).batch(batch.id)
            if found is not None and not found.ended and not self.landed_already(found):
                self.end_for_hold(found)

    def decide_held(self, queue: queue_file.Queue, batch: queue_file.Batch) -> dict | None:
        """Decide `batch` for this hold on a fresh read of its CI (one that fails is
        recorded as any is) and of its local check, when that has ended since the pass
        began, so a result in hand counts; and record the decision
        (`critical_hold.decide`) as its `held` run. The record, None when the read ended
        the batch."""
        if (batch.candidate is not None and not self.waiting_out(batch)
                and any(one.get("kind") == PUSHED for one in batch.runs)):
            try:
                self.record_read(batch, self.read_batch(batch))
            except ci.KeyringLocked:
                raise
            except ci.ReadFailed as exc:
                self.read_failed(batch, exc)
        check = _LOCAL_CHECKS.get(str(self.local_place))
        if check is not None and check.batch == batch.id:
            self.resolve_local_check()
        queue = queue_file.read(self.repo, self.env)
        found = queue.batch(batch.id)
        if found is None or found.ended:
            return None
        ended = {one.id for one in queue.batches if one.ended and one.why == CRITICAL_WHY}
        ended |= {one.id for one in queue.running_batches()
                  if (critical_hold.decision(one, self.hold_line) or {}).get("decision")
                  == critical_hold.END}
        now_s = self.clock()
        fields = critical_hold.decide(queue, found, now_s=now_s,
                                      let_finish_s=self.let_finish_s,
                                      has_local=self.has_local, ended=ended)
        self.run_event(found, DECIDED, **fields, at_s=now_s, hold=self.hold_line)
        left = fields.get("left_s")
        self.say(f"lander of {self.repo}: batch {found.id} under the critical hold: "
                 f"{fields['decision']}"
                 + ("" if left is None else f", about {left / 60:.0f} min of CI left"))
        return critical_hold.decision(found, self.hold_line) or fields

    def landed_already(self, batch: queue_file.Batch) -> bool:
        """Whether a landing commit of `batch` is on its target already (`on_target`),
        so it is finished as landed and never ended; false while its target can't be
        read."""
        try:
            target = self.batch_target(batch)
        except _MemberWait:
            return False
        head = None if target is None else QueueGit(self.root).branch(target)
        return (head is not None and head != batch.main
                and self.on_target(batch, head) is not None)

    def end_for_hold(self, batch: queue_file.Batch) -> None:
        """End `batch` for the critical hold, as a pause ends a batch (a half,
        confirmation or each-alone group keeps its role), each member waiting again in
        its place; and tell each member's lead and builder."""
        critical = self.critical_names()
        self.end_batch(batch, CRITICAL_WHY, groups=self.restart_groups(batch),
                       extra={"critical": critical})
        self.say(f"lander of {self.repo}: batch {batch.id} ended: {CRITICAL_WHY}")
        self.tell_ended_for_hold(batch.id, critical)

    def tell_ended_for_hold(self, batch_id: str, critical: list[str]) -> None:
        """Tell each member of `batch_id`, ended for the critical build `critical`, once
        (`tell_member`) that it keeps its place."""
        queue = queue_file.read(self.repo, self.env)
        batch = queue.batch(batch_id)
        if batch is None:
            return
        for name, stage, tip in batch.members:
            member = queue.member(name, stage)
            key = f"critical hold:{batch_id}:{name} {stage}"
            if member is None or member.tip != tip or telling.sends_of(queue, key):
                continue
            self.tell_member(
                member, "critical hold", key,
                f"batch {batch_id} was ended for the critical build {' '.join(critical)}; "
                f"{name} {stage} keeps its place; nothing to do.")

    def build_alone(self, running: list[queue_file.Batch]) -> None:
        """While the critical hold is on, build the member it is for, alone on the
        target's head, in a pass that started with no batch running and when none runs
        now: as its source group when it waits in one, else as `take` gives it. Nothing
        else is built."""
        queue = queue_file.read(self.repo, self.env)
        if running or queue.running_batches():
            return
        found = queue.critical_hold()
        if found is None or found.batch is not None:
            return
        member = found.member
        for source, members in queue.regrouped():
            if member.key in {one.key for one in members}:
                members, alone = _grouped(members, paused=queue.paused is not None,
                                          started_idle=True)
                if members and alone:
                    fields = queue.group_fields(source)
                    self.build(queue, members, source=source, role=fields.get("role"),
                               group_id=fields.get("group_id"), alone=True)
                return
        if member.key in {one.key for one in _takeable(queue)}:
            self.build(queue, [member], alone=True)

    def head_put_off(self, head: str) -> bool:
        """Whether the critical hold puts off a run on the target at `head`: it is on,
        and `head` is neither the base nor the comparison of a running batch built
        alone."""
        if self.critical is None:
            return False
        return not any(one.alone and head in (one.main, one.comparison)
                       for one in queue_file.read(self.repo, self.env).running_batches())

    def read_member(self, member: queue_file.Member) -> tuple[write.Where, builds.Build]:
        """The member's round's place and its build; raises `_MemberGone` when the
        round or the build has ended or its branch is no longer at the joined tip,
        `_MemberWait` when its round lock is busy, and `_MemberUnread`, kept for
        `judge_reads`, when its round or its branch can't be read."""
        try:
            where = _where(member.name, self.settings)
            view = write.look(where, wait_s=self.lock_wait_s, env=self.env)
        except Locked as exc:
            self.wait_for_member(member, "read", exc)
            raise _MemberWait(member) from None
        except RoundsError as exc:
            raise self.not_read(member, exc.reason) from None
        self.clear_member_wait(member, "read")
        if view.state.status != states.OPEN:
            raise _MemberGone(f"its round is {view.state.status}{_not_landed(member)}")
        build = builds.current(view.state, member.stage)
        if build is None or build.ended is not None:
            raise _MemberGone(f"its build has ended{_not_landed(member)}")
        try:
            at = QueueGit(self.root).branch(build.branch)
        except GitError as exc:
            raise self.not_read(member, exc.reason) from None
        self.rounds_read.add(member.key)
        if at != member.tip:
            raise _MemberGone(queue_file.MOVED)
        return where, build

    def not_read(self, member: queue_file.Member, why: str) -> _MemberUnread:
        """Keep that the member's round couldn't be read in this pass, for
        `judge_reads`; the exception to raise."""
        self.unread[member.key] = (member, why)
        return _MemberUnread(member, why)

    def judge_reads(self) -> None:
        """Judge the members whose round this pass couldn't read. Where it read
        another member's round, each that still waits at its tip, in line or in a
        running batch, gets a `merge failed` event of its own (`unread`) and is held at
        the `MERGE_FAILS_MAX`th in a row; else the pass fails at `ROUND_STEP` and no
        build is blamed. A pass that read a round and failed at none got through
        `ROUND_STEP`."""
        unread, self.unread = list(self.unread.values()), {}
        proved = bool(self.rounds_read - {member.key for member, _why in unread})
        if proved:
            self.through.add(ROUND_STEP)
        if not unread:
            return
        if not proved:
            said = "; ".join(f"{member.name} {member.stage}: {why}"
                             for member, why in unread)
            words = (f"no round of the builds in the queue could be read: {said}. No "
                     "build is blamed yet: mend the round's log, or git here; each "
                     "build stays where it is")
            self.fail_at(ROUND_STEP, words)
            self.say(f"lander of {self.repo}: {words}")
            return
        queue = queue_file.read(self.repo, self.env)
        for member, why in unread:
            now = queue.member(member.name, member.stage)
            if (now is None or now.tip != member.tip
                    or now.state not in (queue_file.QUEUED, queue_file.IN_BATCH)):
                continue
            count = now.merge_failures + 1
            queue_file.append(self.repo, {
                "event": queue_file.MERGE_FAILED, write.ROUND: now.name,
                "stage": now.stage, "tip": now.tip, "unread": why}, self.env)
            self.say(f"lander of {self.repo}: {now.name} {now.stage}'s round can't be "
                     f"read while others' were ({count} in a row): {why}")
            if count >= MERGE_FAILS_MAX:
                self.read_held(now, why, count)

    def read_held(self, member: queue_file.Member, why: str, count: int) -> None:
        """Hold `member` with `cause: merge`: its round couldn't be read in `count`
        passes in a row while other rounds were. Told with why and the ways back."""
        reason = (f"its round couldn't be read {count} times in a row while other "
                  f"builds' rounds were: {why}")
        queue_file.append(self.repo, {
            "event": queue_file.HOLD, write.ROUND: member.name, "stage": member.stage,
            "tip": member.tip, "cause": queue_file.MERGE_CAUSE, "unread": why,
            "reason": reason}, self.env)
        self.mirror(member.name, member.stage, queue_log.HELD,
                    {"tip": member.tip, "batch": None, "reason": reason})
        self.say(f"lander of {self.repo}: {member.name} {member.stage} held: {reason}")
        text = (f"{member.name} {member.stage} is held aside in {self.repo}'s queue: "
                f"{reason}. Other builds keep landing. Once its round reads again, retry "
                f"it with moxi rounds finish {member.name} {member.stage}, or leave with "
                f"moxi rounds finish {member.name} {member.stage} --leave.")
        self.tell_member(member, "held", f"held:unread:{member.line}", text)

    @staticmethod
    def wait_key(member: queue_file.Member, action: str) -> tuple[str, str, str, str]:
        """The key of one member's round-lock wait for `action`."""
        return member.name, member.stage, member.tip, action

    def lock_waits(self) -> dict[tuple[str, str, str, str], dict]:
        """The newest round-lock wait event of each member and action, read from the
        queue's file once a pass and kept as this pass appends: only the lander writes
        them."""
        if self._lock_waits is None:
            self._lock_waits = {}
            for one in queue_file.read(self.repo, self.env).events:
                if one.get("event") == queue_file.LOCK_WAIT:
                    self._lock_waits[(str(one.get(write.ROUND)), str(one.get("stage")),
                                      str(one.get("tip")), str(one.get("action")))] = one
        return self._lock_waits

    def append_wait(self, member: queue_file.Member, action: str, fields: dict) -> dict:
        """Append one round-lock wait event and keep it as the newest of its key."""
        appended = queue_file.append(self.repo, {
            "event": queue_file.LOCK_WAIT, write.ROUND: member.name,
            "stage": member.stage, "tip": member.tip, "action": action, **fields},
            self.env)
        self.lock_waits()[self.wait_key(member, action)] = appended
        return appended

    def active_member_wait(self, member: queue_file.Member, action: str) -> dict | None:
        """The member's newest round-lock wait event for `action`, if any."""
        return self.lock_waits().get(self.wait_key(member, action))

    def wait_for_member(self, member: queue_file.Member, action: str,
                        exc: Locked) -> None:
        """Record one continuing round-lock wait and tell once past its notice bound."""
        active = self.active_member_wait(member, action)
        if active is not None and active.get("state") == "ready":
            active = None
        if active is None:
            active = self.append_wait(member, action, {
                "state": "waiting", "file": str(exc.file), "holder": exc.holder,
                "since_s": self.clock(), "told": False})
        since_s = float(active.get("since_s") or 0)
        if active.get("told") or self.clock() - since_s < LOCK_NOTICE_S:
            return
        waited = self.append_wait(member, action, {
            "state": "waiting", "file": str(exc.file), "holder": exc.holder,
            "since": active.get("since") or active.get("at"), "since_s": since_s,
            "told": True})
        holder = f"pid {exc.holder}" if exc.holder else "another process"
        self.tell_member(
            member, "lock wait",
            f"lock-wait:{member.name} {member.stage}:{member.line}:{action}:{waited['at']}",  # noqa: MX7 -- at is part of a message key
            f"{member.name} {member.stage} is still in {self.repo}'s queue after its "
            f"round lock {exc.file} held by {holder} kept the lander's {action} waiting "
            f"for {int(LOCK_NOTICE_S / 60)} minutes. The lander keeps it in place and "
            "tries again each pass.")

    def clear_member_wait(self, member: queue_file.Member, action: str) -> None:
        """End the member's active round-lock wait for `action`."""
        active = self.active_member_wait(member, action)
        if active is None or active.get("state") == "ready":
            return
        self.append_wait(member, action, {"state": "ready"})

    @staticmethod
    def newest_state(events: list[dict], kind: str, record_id: str) -> dict | None:
        """The newest event of `kind` with `record_id`."""
        return next((one for one in reversed(events)
                     if one.get("event") == kind and one.get("id") == record_id), None)

    @staticmethod
    def round_write_id(name: str, stage: str, kind: str, fields: dict) -> str:
        """A stable identity for one mirrored round-log write."""
        body = json.dumps(fields, sort_keys=True, separators=(",", ":"))
        return f"{name}:{stage}:{kind}:{body}"

    def retry_owed_round_writes(self) -> None:
        """Retry every mirror a round lock left owed."""
        queue = queue_file.read(self.repo, self.env)
        newest: dict[str, dict] = {}
        for event in queue.events:
            if event.get("event") == queue_file.ROUND_WRITE and event.get("id"):
                newest[str(event["id"])] = event
        for record in newest.values():
            if record.get("state") != "owed":
                continue
            name, stage = str(record.get(write.ROUND)), str(record.get("stage"))
            fields = dict(record.get("fields") or {})
            member = queue_file.read(self.repo, self.env).member(name, stage)
            try:
                self.write_mirror(name, stage, str(record.get("kind")), fields)
            except Locked as exc:
                if member is not None:
                    self.wait_for_member(member, "write", exc)
                continue
            except RoundsError as exc:
                self.say(f"lander of {self.repo}: {record.get('kind')} of {name} "
                         f"{stage} is still not in its round's log: {exc}")
                continue
            queue_file.append(self.repo, {
                "event": queue_file.ROUND_WRITE, "state": "done",
                "id": record["id"], write.ROUND: name, "stage": stage}, self.env)
            if member is not None:
                self.clear_member_wait(member, "write")

    def finish_id(self, batch: str, name: str, stage: str, tip: str) -> str:
        """The identity of one landed member's owed finish."""
        return f"{batch}:{name}:{stage}:{tip}"

    def retry_owed_finishes(self) -> None:
        """Finish landed members whose batches already ended, under the finish lock, and
        with it let go close each one's build in usage (`build_usage.after_landing`)."""
        queue = queue_file.read(self.repo, self.env)
        newest: dict[str, dict] = {}
        for event in queue.events:
            if event.get("event") in (queue_file.FINISH_OWED,
                                       queue_file.FINISH_DONE) and event.get("id"):
                newest[str(event["id"])] = event
        for record in newest.values():
            if record.get("event") != queue_file.FINISH_OWED:
                continue
            target = str(record.get("target") or "")
            if not target:
                continue
            try:
                taken = finish_lock.take(
                    self.root, finish_lock.ref_of(self.settings, self.repo, target),
                    by=LANDER, name=f"queue/{self.repo}",
                    stage=str(record.get("batch") or "landing"))
            except Refused:
                continue
            try:
                self.finish_owed(record)
            finally:
                finish_lock.release(taken)
            build_usage.after_landing(str(record.get(write.ROUND)),
                                      str(record.get("stage")), settings=self.settings)

    def finish_owed(self, record: dict) -> bool:
        """Try one recorded landed member's round writes and notices; whether done. A
        busy round lock leaves the finish owed. A finish refused for any other cause is
        said once and the member recorded landed without its Landed notice, as a landing
        did before finishes were owed."""
        name, stage, tip = (str(record.get(write.ROUND)), str(record.get("stage")),
                            str(record.get("tip")))
        batch_id = str(record.get("batch"))
        queue = queue_file.read(self.repo, self.env)
        batch = queue.batch(batch_id)
        member = queue.member(name, stage)
        if batch is None or member is None:
            return False
        refused: str | None = None
        try:
            self.write_check_records(batch, name, stage, tip,
                                     carried=record.get("read_carried"))
            finished = finishing.finish_member(
                name, stage, tip=tip, by=LANDER, settings=self.settings,
                wait_s=self.lock_wait_s, env=self.env)
        except Locked as exc:
            self.wait_for_member(member, "write", exc)
            return False
        except RoundsError as exc:
            refused = str(exc)
            self.say(f"lander of {self.repo}: {name} {stage} landed and is not "
                     f"finished: {exc}")
        else:
            if finished is not None and finished.unrecorded is not None:
                self.say(f"lander of {self.repo}: {name} {stage} finished; "
                         f"{finished.unrecorded}")
            if finished is not None and finished.install is not None:
                self.say(f"lander of {self.repo}: {name} {stage}: {finished.install}")
            if finished is not None and finished.later is not None:
                self.say(f"lander of {self.repo}: {name} {stage}: {finished.later}")
        self.clear_member_wait(member, "write")
        queue = queue_file.read(self.repo, self.env)
        member = queue.member(name, stage)
        if member is None:
            return False
        landed_here = (member.state == queue_file.LANDED and member.batch == batch_id
                       and member.tip == tip)
        if landed_here:
            reached = self.end_reached(member)
        else:
            reached = self.end_member(
                dataclasses.replace(member, tip=tip), queue_file.LANDED,
                batch=batch_id, landing=record.get("landing"),
                excused=record.get("excused"), carried=record.get("landed_carried"),
                left_late=(member.tip != tip or not member.waiting) or None)
        if refused is None:
            self.tell_landed(name, stage, tip, target=str(record.get("target")),
                             commit=str(record.get("landing") or record.get("commit")),
                             batch=batch_id, reached=reached)
        queue_file.append(self.repo, {
            "event": queue_file.FINISH_DONE, "id": record["id"],
            write.ROUND: name, "stage": stage, "tip": tip, "batch": batch_id,
            **({} if refused is None else {"refused": refused})}, self.env)
        return True

    def retry_owed_cancels(self) -> None:
        """Retry cancellations owed by ended batches."""
        queue = queue_file.read(self.repo, self.env)
        newest: dict[str, dict] = {}
        for event in queue.events:
            if (event.get("event") == queue_file.CANCEL and event.get("batch")
                    and event.get("purpose") is None):
                newest[str(event["batch"])] = event
        for batch_id, record in newest.items():
            batch = queue.batch(batch_id)
            if record.get("state") == "owed" and batch is not None and batch.ended:
                self.cancel_ended_batch(batch)

    def cancel_ended_batch(self, batch: queue_file.Batch) -> None:
        """Cancel unfinished candidate runs, including after an opted-in landing."""
        if (self.ci is None or batch.candidate is None
                or _newest(batch.runs, PUSHED) is None):
            return
        landed = batch.why == LANDED_WHY
        if landed and not self.cancel_landed_runs:
            return
        queue = queue_file.read(self.repo, self.env)
        latest = next((one for one in reversed(queue.events)
                       if one.get("event") == queue_file.CANCEL
                       and one.get("batch") == batch.id
                       and one.get("purpose") is None), None)
        if latest is not None and latest.get("state") in ("done", "refused"):
            return
        record = {"event": queue_file.CANCEL, "state": "owed", "batch": batch.id,
                  "candidate": batch.candidate}
        if latest is None:
            queue_file.append(self.repo, record, self.env)
        prior = latest or {}
        attempts = prior.get("attempts", 0)

        def failed(reason: str) -> None:
            if not landed:
                self.say(f"lander of {self.repo}: batch {batch.id}: {reason}")
                return
            tried = min(attempts + 1, LANDED_CANCEL_ATTEMPTS_MAX)
            exhausted = tried == LANDED_CANCEL_ATTEMPTS_MAX
            asked = {key: prior[key] for key in ("runs", "asked_s", "bound_s", "code")
                     if key in prior}
            queue_file.append(self.repo, {
                **record, **asked, "state": "refused" if exhausted else "owed",
                "attempts": tried, "said": reason}, self.env)
            if exhausted:
                self.say(f"lander of {self.repo}: batch {batch.id}: cancellation of unfinished "
                         f"candidate runs stopped after {tried} attempts: {reason}")

        try:
            read = self.read_batch(batch)
        except ci.KeyringLocked:
            self.wait_for_keyring()
            return
        except ci.ReadFailed as exc:
            failed(f"its ended candidate's runs could not be read for cancellation: {exc}")
            return
        if not read.going:
            queue_file.append(self.repo, {
                **record, "state": "done",
                "runs": list(prior.get("runs") or ())}, self.env)
            return
        now = self.clock()
        bound_s = self.remote_bound() or queue_ci.PUSH_TIMEOUT_S
        asked = set()
        if prior.get("code") == 0:
            if now < float(prior.get("asked_s") or 0) + float(prior.get("bound_s") or bound_s):
                asked.update(prior.get("runs") or ())
        due = [run for run in read.going if run not in asked]
        if not due:
            return
        if landed and attempts >= LANDED_CANCEL_ATTEMPTS_MAX:
            failed(f"run {', '.join(due)} still going")
            return
        try:
            cancelled = self.ci.cancel(self.place, due, timeout_s=self.remote_bound())
        except ci.KeyringLocked:
            self.wait_for_keyring()
            return
        if cancelled.code != 0:
            failed(f"cancellation of run {', '.join(due)} failed: {cancelled.said}")
            return
        if landed:
            record["attempts"] = attempts + 1
        queue_file.append(self.repo, {
            **record, "runs": sorted(asked | set(due)),
            "asked_s": now, "bound_s": bound_s, "code": cancelled.code, "said": cancelled.said},
            self.env)
        self.say(f"lander of {self.repo}: batch {batch.id}: cancelling unfinished run "
                 f"{', '.join(due)}")

    # -- build ---------------------------------------------------------------------------

    def build(self, queue: queue_file.Queue, members: list[queue_file.Member], *,
              source: tuple[str, int] | None = None, base: str | None = None,
              target: str | None = None, on: str | None = None,
              role: str | None = None, group_id: str | None = None,
              beside: bool = False, alone: bool = False) -> None:
        """Build a batch of `members` on the target's head, or on `base` when stacked
        on batch `on`; `source` names an ended batch's group, `beside` marks a batch
        built beside a hunt, and `alone` one built of a member that runs alone. A short
        pass builds only while `stack` builds during a carry's check (`building`)."""
        if self.short and not self.building:
            return
        git = QueueGit(self.root)
        wanted_target = target
        ready: list[tuple[queue_file.Member, builds.Build]] = []
        for member in members:
            try:
                _place, build = self.read_member(member)
            except _MemberUnread:
                continue
            except _MemberWait:
                return
            except _MemberGone as exc:
                self.end_member(member, exc.kind, reason=exc.why)
                continue
            wanted_target = wanted_target or build.target
            if build.target == wanted_target:
                ready.append((member, build))
        if not ready:
            return
        main = base or git.branch(str(wanted_target))
        if main is None:
            self.say(f"lander of {self.repo}: the target {wanted_target} is not a branch")
            return
        n = max((one.n for one in queue.batches), default=0) + 1
        batch_id = f"{main[:12]}-{n}"
        branch = BRANCH_PREFIX + batch_id
        if not self.ready_place(branch, main):
            return
        there = QueueGit(self.place)
        generated_files = own.generated_files(self.settings, self.repo)
        merged: list[tuple[queue_file.Member, builds.Build]] = []
        rebuilt: dict[str, tuple[str, ...]] = {}
        settles = False
        failed: list[tuple[queue_file.Member, builds.Build, _Merge, bool]] = []
        for member, build in ready:
            at_base = not merged
            began = there.head() or main
            tried = self.merge_at(there, member.tip, _branch_message(build.branch),
                                  generated_files)
            if tried.merged:
                merged.append((member, build))
                settles = settles or bool(tried.settled)
                if tried.staged:
                    rebuilt[member.line] = tried.staged
                continue
            held = tried.timed_out and not at_base
            if held:
                # Written down before the cleanup, which the killed git's index.lock
                # may stop.
                self.merge_held(member, tried, main)
            if not self.clean_merge(there, began, branch=branch):
                if tried.timed_out and not merged:
                    self.merge_stop(main, [(member, tried)], first=True)
                return
            if tried.conflicts:
                failed_rebuild = tried.rebuild_failed
                blocker = self.blocker(tried.conflicts, merged, main, str(wanted_target),
                                       on=on)
                self.end_member(member, queue_file.EJECTED, reason=(
                    f"conflict with {blocker}: once that has landed or left, "
                    f"{self.merge_line(str(wanted_target))}, run moxi rounds check, make any "
                    "drift re-check owed, and finish again" + _rebuild_said(failed_rebuild)),
                    blocker=blocker,
                    output=None if failed_rebuild is None else failed_rebuild.output)
            elif not held:
                failed.append((member, _branch_message(build.branch), tried, at_base))
        if failed:
            candidate_before = there.head()
            done = self.merges_at_base(there, main, branch, failed, generated_files,
                                       proved=bool(merged), settles=settles,
                                       skip={one.key for one, _build in ready})
            if done is None:
                return
            if there.head() != candidate_before:
                self.say(f"lander of {self.repo}: the batch's candidate moved in its trial "
                         "merges; it is built at the next pass")
                self.fail_at(MERGE_STEP, "the batch's candidate moved in its trial merges")
                return
            if done.proved:
                for member, tried in done.kept:
                    self.judge_merge(member, tried, main)
            elif done.kept:
                self.merge_stop(main, done.kept)
            if done.settles:
                for member, tried in done.unsettled:
                    self.judge_merge(member, tried, main)
            elif done.blamed_on_none:
                self.settle_stop(main, done.blamed_on_none)
        if merged:
            self.through.add(MERGE_STEP)
        if not merged:
            self.drop_branch(branch, None)
            return
        candidate = there.head()
        queue_file.append(self.repo, {
            "event": queue_file.BATCH, "state": queue_file.BUILT, "id": batch_id, "n": n,
            "main": main, "branch": branch, "candidate": candidate,
            "target": str(wanted_target),
            "members": [{"round": one.name, "stage": one.stage, "tip": one.tip}
                        for one, _build in merged],
            **({} if source is None else {"source": list(source)}),
            **({} if role is None else {"role": role}),
            **({} if group_id is None else {"group_id": group_id}),
            **({} if role not in (CONFIRMATION, EACH_ALONE, HALF, REST, SUSPECT)
                else {"comparison": main}),
            **({} if on is None else {"on": on}),
            **({"beside": True} if beside else {}),
            **({"alone": True} if alone else {})}, self.env)
        for member, _build in merged:
            paths = rebuilt.get(member.line)
            self.mirror(member.name, member.stage, queue_log.BATCHED,
                        {"tip": member.tip, "batch": batch_id, "main": main,
                         "candidate": candidate,
                         **({"rebuilt": list(paths)} if paths else {})})
        self.say(f"lander of {self.repo}: batch {batch_id} built with "
                 f"{len(merged)} member(s)")
        batch = queue_file.read(self.repo, self.env).batch(batch_id)
        if batch is not None:
            self.check(batch)
            if (batch.comparison is not None
                    and (self.declared is None or self.declared.retest is None)):
                self.read_said(str(wanted_target), batch.comparison, push=True)

    def merge_at(self, there: QueueGit, tip: str, message: str, generated_files, *,
                 rebuild: bool = True) -> _Merge:
        """Merge `tip` at the worktree's head with `message`, as the finish does, with the
        rebuild of generated files when `rebuild`, and with the project's own commands
        over its `settled_files` where the merge owes them (`rebuilding.to_settle`); what
        came of it, the worktree left as git left it (`clean_merge` puts it back)."""
        settled_files = own.settled_files(self.settings, self.repo)
        head = there.head() if settled_files is not None else None
        settles = None if head is None else rebuilding.to_settle(
            there, settled_files, target=head, tip=tip)
        if settles is None:
            code, output = there.merge(tip, message)
        else:
            code, output = there.start_merge(tip)
        if code == 0 and settles is None:
            return _Merge(merged=True)
        if code == 0:
            done = rebuilding.rebuild(self.place, None, message, settled_files=settles)
            if done.ok:
                return self.made_merge(done)
            return self.failed_merge(done)
        conflicts = there.conflict_paths()
        failed = None
        if conflicts and rebuild and generated_files is not None and there.merging():
            done = rebuilding.rebuild(self.place, generated_files, message,
                                      settled_files=settles)
            if done.ok:
                return self.made_merge(done)
            if done.state == rebuilding.FAILED:
                failed = done
        if conflicts and not (failed is not None and (failed.refused or failed.unsettled)):
            return _Merge(conflicts=conflicts, rebuild_failed=failed)
        if failed is not None:
            return self.failed_merge(failed)
        return _Merge(code=code, output=output, merging=there.merging())

    def made_merge(self, done: rebuilding.Rebuilt) -> _Merge:
        """The merge a rebuild committed, with what the commands of `settled_files`
        changed in it."""
        if done.settled is not None:
            self.through.add(SETTLE_STEP)
        return _Merge(merged=True, staged=done.staged, settled=done.settled)

    @staticmethod
    def failed_merge(failed: rebuilding.Rebuilt) -> _Merge:
        """The failed merge a rebuild that ended short of a conflict's outcome gives: its
        commit's, with the commit's code; else, `merging` left False so it reads as no
        hook's refusal, that of the commands of `settled_files`, their failure first in
        `output`."""
        if failed.refused:
            return _Merge(code=failed.code if failed.code is not None else 1,
                          output=failed.output, merging=True)
        said = f"the commands of settled_files failed: {failed.failure}"
        return _Merge(code=1, unsettled=True,
                      output="\n".join(one for one in (said, failed.output) if one))

    def clean_merge(self, there: QueueGit, commit: str, *, branch: str | None = None
                    ) -> bool:
        """Drop a merge made or left in the lander's worktree and put the worktree back
        at `commit`, the commit that merge began from: on `branch` (`checkout --force
        -B`), detached where it is None (`checkout --force --detach`), then `clean -fd`,
        since a hook or a command may have written files. Never a reset to `commit`: a
        command that switched branches would have it move a branch not the lander's.
        False, with the pass failed, when git's leftover `index.lock` stays
        (`free_place`) or git can't do it."""
        if not self.free_place(self.place):
            return False
        try:
            if branch is None:
                there.run_git("checkout", "--quiet", "--force", "--detach", commit)
            else:
                there.run_git("checkout", "--quiet", "--force", "-B", branch, commit)
            there.run_git("clean", "-fdq")
        except GitError as exc:
            words = f"the worktree {self.place} can't be cleaned after a merge: {exc}"
            self.say(f"lander of {self.repo}: {words}")
            self.fail_at(WORKTREE_STEP, words)
            return False
        return True

    def merges_at_base(self, there: QueueGit, main: str, branch: str,
                       failed: list[tuple[queue_file.Member, str, _Merge, bool]],
                       generated_files, *, proved: bool, settles: bool, skip: set
                       ) -> _AtBase | None:
        """What the merges in `failed` come to at the batch's base `main`; `proved` and
        `settles` say what the batch's own merges showed (`_AtBase`). `failed` holds
        each member, its merge message, its merge and whether
        it was tried at that base. One that failed on top of another member is tried
        once more there (not one past its time limit). One that goes through or conflicts
        there is not judged: a build leaves it for the next batch, and a carry counts a
        merge that goes through (`alone`) or ends on a conflict (`conflicted`). With no
        merge through, other waiting members are tried there (`trial_merges`), and with
        the commands of `settled_files` failed and no run that shows they work, those
        waiting members whose merge has files to settle; except after a merge past its
        time limit, which makes no trials. Every retry and trial is made at `main`, and
        every result is dropped, the worktree detached at `main` again after each; then
        it is back on `branch`. None when the worktree can't be used."""
        found = _AtBase(proved, settles)
        moved = False
        for member, message, tried, at_base in failed:
            if at_base or tried.timed_out:
                (found.unsettled if tried.unsettled else found.kept).append((member, tried))
                continue
            if not moved:
                there.run_git("checkout", "--quiet", "--force", "--detach", main)
                moved = True
            again = self.merge_at(there, member.tip, message, generated_files)
            if not self.clean_merge(there, main):
                return None
            if again.merged:
                found.proved = True
                found.settles = found.settles or bool(again.settled)
                found.alone.append((member, tried))
                self.say(f"lander of {self.repo}: {member.name} {member.stage} merges at "
                         f"the base {main[:12]}; it waits for the next batch")
            elif again.failed:
                (found.unsettled if again.unsettled else found.kept).append((member, again))
            else:
                found.conflicted.append((member, again))
                self.say(f"lander of {self.repo}: {member.name} {member.stage} conflicts "
                         f"at the base {main[:12]}; it waits for the next batch")
        for settling in (False, True):
            if (not (found.blamed_on_none if settling else found.kept and not found.proved)
                    or any(one.timed_out for _member, one in found.kept)):
                continue
            if not moved:
                there.run_git("checkout", "--quiet", "--force", "--detach", main)
                moved = True
            if not self.trial_merges(there, main, skip, found, settling=settling):
                return None
        if moved:
            there.run_git("checkout", "--quiet", "--force", branch)
            there.run_git("clean", "-fdq")
        return found

    def trial_merges(self, there: QueueGit, main: str, skip: set, found: _AtBase, *,
                     settling: bool = False) -> bool:
        """Try the merges of other waiting members at `main`, the worktree's head, one by
        one, dropping each and going back to `main` after it, until one goes through: at most `MERGE_TRIALS_MAX`, those not
        tried in this streak of failed passes first. With `settling`, only those whose
        merge has files to settle, until the commands change one's file. A trial that
        fails or conflicts counts against nobody and is told to nobody. What one shows is
        written into `found`; False when the worktree can't be used."""
        from . import pass_record

        before = set(pass_record.read(pass_record.lander_loop(self.repo), self.env).tried)
        waiting = [one for one in queue_file.read(self.repo, self.env).waiting()
                   if one.key not in skip]
        waiting.sort(key=lambda one: _trial_key(one) in before)
        settled_files = own.settled_files(self.settings, self.repo)
        count = 0
        for member in waiting:
            if count >= MERGE_TRIALS_MAX:
                break
            if settling and not rebuilding.paths_to_settle(
                    there, settled_files, target=main, tip=member.tip):
                continue
            branch = self.trial_branch(member)
            if branch is None:
                continue
            count += 1
            self.tried.append(_trial_key(member))
            tried = self.merge_at(there, member.tip, _branch_message(branch), None,
                                  rebuild=False)
            if not self.clean_merge(there, main):
                return False
            if tried.merged:
                found.proved = True
                found.settles = found.settles or bool(tried.settled)
                self.through.add(MERGE_STEP)
                if not settling:
                    self.say(f"lander of {self.repo}: a trial merge of {member.name} "
                             f"{member.stage} went through, so merging works here")
                    break
                if found.settles:
                    self.say(f"lander of {self.repo}: a trial merge of {member.name} "
                             f"{member.stage} was settled, so the commands of "
                             "settled_files work here")
                    break
        return True

    def trial_branch(self, member: queue_file.Member) -> str | None:
        """The branch of a waiting member's open build at its joined tip, for a trial
        merge's message; None when its round can't be read now or its build is no
        longer there. Nothing is recorded."""
        try:
            view = write.look(_where(member.name, self.settings), wait_s=self.lock_wait_s,
                              env=self.env)
        except RoundsError:
            return None
        build = builds.current(view.state, member.stage)
        if view.state.status != states.OPEN or build is None or build.ended is not None:
            return None
        return build.branch

    def judge_merge(self, member: queue_file.Member, tried: _Merge, head: str) -> None:
        """Judge a member's failed merge at `head` once another merge went through
        there: a hook's refusal ejects it, a merge past its time limit holds it, and any
        other failure is a `merge failed` event, held at the `MERGE_FAILS_MAX`th in a
        row."""
        if tried.refused:
            self.end_member(member, queue_file.EJECTED,
                            reason="a commit hook refused its merge", output=tried.output)
            return
        if tried.timed_out:
            self.merge_held(member, tried, head)
            return
        now = queue_file.read(self.repo, self.env).member(member.name, member.stage)
        count = (now.merge_failures if now is not None else 0) + 1
        queue_file.append(self.repo, {
            "event": queue_file.MERGE_FAILED, write.ROUND: member.name,
            "stage": member.stage, "tip": member.tip, "head": head, "code": tried.code,
            "output": tried.output}, self.env)
        self.say(f"lander of {self.repo}: {member.name} {member.stage}'s merge failed at "
                 f"{head[:12]} while another went through ({count} in a row): "
                 f"{_git_words(tried.output)}")
        if count >= MERGE_FAILS_MAX:
            self.merge_held(member, tried, head, count=count)

    def merge_held(self, member: queue_file.Member, tried: _Merge, head: str, *,
                   count: int = 0) -> None:
        """Hold `member` with `cause: merge` for its merge at `head`, and tell it with
        git's words and the ways back."""
        reason = (f"its merge gave no answer in {finishing.MERGE_TIMEOUT_S:g} seconds "
                  "while another build's merge went through" if tried.timed_out
                  else f"the commands of settled_files failed in its merge {count} times "
                  "in a row while they went through for other builds" if tried.unsettled
                  else f"its merge failed {count} times in a row while other builds' "
                  "merges went through")
        queue_file.append(self.repo, {
            "event": queue_file.HOLD, write.ROUND: member.name, "stage": member.stage,
            "tip": member.tip, "cause": queue_file.MERGE_CAUSE, "head": head,
            "code": tried.code, "output": tried.output, "reason": reason}, self.env)
        self.mirror(member.name, member.stage, queue_log.HELD,
                    {"tip": member.tip, "batch": None, "reason": reason})
        self.say(f"lander of {self.repo}: {member.name} {member.stage} held: {reason}")
        text = (f"{member.name} {member.stage} is held aside in {self.repo}'s queue: "
                f"{reason}. {'They' if tried.unsettled else 'git'} said: "
                f"{_git_words(tried.output)}. Other builds keep "
                f"landing. Retry it with moxi rounds finish {member.name} {member.stage}, "
                f"or leave with moxi rounds finish {member.name} {member.stage} --leave.")
        self.tell_member(member, "held", f"held:merge:{head[:12]}:{member.line}", text)

    def merge_stop(self, head: str, kept: list[tuple[queue_file.Member, _Merge]], *,
                   first: bool = False) -> None:
        """Fail the pass at `MERGE_STEP`: no build's merge went through at `head`, so no
        build is blamed. Its stop goes to the leads of the builds whose merge failed
        too, and at once for a merge past its time limit. `first` puts this failure
        before one this pass already met (the cleanup after that merge)."""
        said = "; ".join(f"{member.name} {member.stage}: {_git_words(tried.output)}"
                         for member, tried in kept)
        words = (f"no build's merge went through at {head[:12]}: {said}. No build is "
                 "blamed yet: mend the merge setup here (its hooks, signing or git "
                 "config), or fix the build and finish it again; moxi rounds finish "
                 "ROUND STAGE --leave takes a build out")
        if first and self.failed is not None and self.failed[0] == WORKTREE_STEP:
            self.failed = None
        self.at_once = self.at_once or any(tried.timed_out for _member, tried in kept)
        self.stop_with(MERGE_STEP, words, kept)

    def settle_stop(self, head: str, failed: list[tuple[queue_file.Member, _Merge]]) -> None:
        """Fail the pass at `SETTLE_STEP`: the commands of `settled_files` failed at
        `head` in the merges `failed` and changed a file in no other, so no build is
        blamed. Its stop goes to those builds' leads too."""
        said = "; ".join(f"{member.name} {member.stage}: {_git_words(tried.output)}"
                         for member, tried in failed)
        self.unsettled = True
        self.stop_with(SETTLE_STEP, (
            f"a merge could not be settled at {head[:12]}: {said}. No build is blamed "
            "yet, since the commands settled no other build's files in this pass: mend "
            "the project's settled_files command, or take the build out with moxi rounds "
            "finish ROUND STAGE --leave. Builds with nothing to settle go on"), failed)

    def stop_with(self, step: str, words: str,
                  failed: list[tuple[queue_file.Member, _Merge]]) -> None:
        """Fail the pass at `step` with `words`, told to the leads of the builds in
        `failed` too."""
        self.fail_at(step, words)
        for member, _tried in failed:
            _builder, lead = self.people(member.name, member.stage)
            if lead and lead not in self.also:
                self.also.append(lead)
        self.say(f"lander of {self.repo}: {words}")

    def ready_place(self, branch: str, main: str, *, action: str = "built") -> bool:
        """The lander's worktree, made when missing, on a new branch `branch` at
        `main`, holding nothing else; False, with nothing done there, while a process of
        an earlier rebuild there can't be ended."""
        git = QueueGit(self.root)
        if places.worktree_git_dir(self.place) is None:
            git.run_git("worktree", "prune")
            self.place.parent.mkdir(parents=True, exist_ok=True)
            git.run_git("worktree", "add", "--quiet", "--detach", str(self.place), main)
        left = rebuilding.end_leftovers(self.place)
        if left:
            self.say_leftovers(left, action)
            return False
        if not self.free_place(self.place):
            return False
        there = QueueGit(self.place)
        there.drop_merge()
        there.run_git("checkout", "--quiet", "--force", "-B", branch, main)
        there.run_git("clean", "-fdq")
        self.through.add(WORKTREE_STEP)
        return True

    def say_leftovers(self, left: list[int], action: str) -> None:
        """Say that the processes in `left` leave the batch for `action` next pass."""
        self.say(f"lander of {self.repo}: {rebuilding.leftovers_line(left)}; the "
                 f"batch is {action} at the next pass")

    def merge_line(self, target: str) -> str:
        """How a builder is told to merge `target` into the branch."""
        has_merge_target = own.has_merge_target(self.settings, self.repo)
        way = rebuilding.merge_way(target, has_merge_target=has_merge_target)
        return (f"merge {target} into the branch ({way})" if has_merge_target
                else f"merge {target} into the branch")

    def blocker(self, conflicts: frozenset[str], merged, main: str, target: str, *,
                on: str | None = None) -> str:
        """The newest member below the refused merge whose own change meets
        `conflicts`; the target when none does."""
        git = QueueGit(self.root)
        for member, _build in reversed(merged):
            if self.member_paths(git, main, member.tip) & conflicts:
                return f"{member.name} {member.stage}"
        queue = queue_file.read(self.repo, self.env)
        below_id = on
        while below_id is not None:
            below = queue.batch(below_id)
            if below is None:
                break
            for name, stage, tip in reversed(below.members):
                if self.member_paths(git, below.main, tip) & conflicts:
                    return f"{name} {stage}"
            below_id = below.on
        return target

    @staticmethod
    def member_paths(git: QueueGit, base: str, tip: str) -> frozenset[str]:
        """One member's paths from its one merge base with `base`."""
        bases = git.merge_bases(base, tip)
        return git.changed_paths(bases[0], tip) if len(bases) == 1 else frozenset()

    # -- check ---------------------------------------------------------------------------

    def read_batch(self, batch: queue_file.Batch) -> queue_ci.Read:
        """Read only CI started by the recorded push of this batch's candidate."""
        pushed = _newest(batch.runs, PUSHED)
        ref = (pushed or {}).get("ref")
        if not ref:
            return queue_ci.Read(ci.ABSENT)
        return self.ci.read_batch(self.place, str(batch.candidate), str(ref))

    def check(self, batch: queue_file.Batch) -> None:
        if self.short and not self.building:
            return
        ref = (batch.branch if self.ref_template is None
               else ci.ref_for(self.ref_template, batch.branch))
        pushed = self.ci.push(self.place, str(batch.candidate), ref)
        if pushed.code != 0:
            named = [one for one in batch.members if self.names(pushed.said, one, batch)]
            for name, stage, tip in named:
                member = queue_file.read(self.repo, self.env).member(name, stage)
                if member is not None:
                    self.end_member(member, queue_file.EJECTED, reason=SCAN_WHY,
                                    output=pushed.said, batch=batch.id)
            first = checking.refusal_line(pushed.said) or "no output"
            if named:
                self.end_batch(batch, SCAN_WHY)
            elif any(one.get("kind") == PUSH_FAILED for one in batch.runs):
                self.pause(f"the push of {ref} was refused twice: {first}", batch)
            else:
                self.run_event(batch, PUSH_FAILED, said=pushed.said)
            return
        self.run_event(batch, PUSHED, ref=ref, pushed_s=self.clock())
        self.start_local_check(batch, str(batch.candidate))

    def start_local_check(self, batch: queue_file.Batch, commit: str, *,
                          head: bool = False) -> None:
        """Start `ci.local` at `commit` for `batch` beside the passes
        (`queue_ci.QueueCi.start_local`): the batch's own check at its candidate, or, with
        `head`, its check at its base `M`. The run waits for its place in the machine's
        check line first in line, with no limit of its own, in the worktree
        `LOCAL_PLACE` reset at `commit`, under a quiet ticket of its own, and its start is
        recorded on the batch (`local check`: `commit`, `argv`, `place`, `tag`, and `head`
        for one at `M`). Nothing starts with no `ci.local`, while the line is not clear
        for the batch (`clear_line`), or when the worktree can't be reset or the run
        can't start, which is said: the batch still owes the check, and a later pass
        starts it."""
        if not self.has_local or self.ci is None:
            return
        try:
            target = self.batch_target(batch) or ""
        except _MemberWait:
            return
        if not self.clear_line(batch, "local check"):
            return
        values = {"round": f"queue/{self.repo}", "stage": batch.id, "repo": self.repo,
                  "root": str(self.root), "branch": target if head else batch.branch,
                  "tip": commit, "into": target, "base": batch.main}
        try:
            if not self.ready_check_place(self.local_place, commit, "an earlier local check"):
                return
        except (GitError, OSError) as exc:
            words = (f"batch {batch.id}: the local check's worktree could not be reset at "
                     f"{commit[:12]}: {exc}")
            self.fail_at(WORKTREE_STEP, words)
            self.say(f"lander of {self.repo}: {words}; it starts at a later pass")
            return
        ticket = quiet.write_ticket("local check", repo=self.repo, kind="local",
                                    env=self.env)
        held_ticket = _CarryTicket(ticket)
        try:
            handle = self.ci.start_local(
                self.local_place, values, command_env={quiet.TICKET_ENV: str(ticket.path)},
                on_done=held_ticket.on_done)
        except (OSError, GitError, ValueError) as exc:
            quiet.remove(ticket.path)
            words = f"batch {batch.id}: the local check at {commit[:12]} could not start: {exc}"
            self.fail_at(WORKTREE_STEP, words)
            self.say(f"lander of {self.repo}: {words}; it starts at a later pass")
            return
        self.through.add(WORKTREE_STEP)
        place = str(self.local_place)
        _LOCAL_CHECKS[place] = _LocalCheck(self.repo, batch.id, commit, head, handle,
                                           held_ticket)
        _IN_LINE[handle.tag] = _InLine(handle, self.repo, batch.id)
        _KNOWN_TAGS.add(handle.tag)
        self.run_event(batch, LOCAL_STARTED, commit=commit, argv=list(handle.argv),
                       place=place, tag=handle.tag, **({"head": commit} if head else {}))
        self.say(f"lander of {self.repo}: batch {batch.id}: the local check at "
                 f"{commit[:12]}" + (" (its base)" if head else "")
                 + " waits for its place or runs beside the passes")

    def resolve_local_check(self) -> None:
        """The first step of every pass, before the carry's (`resolve_carry`), short
        passes too: look once whether each run of this repo told to end is gone; read the
        local check this process runs when it has ended by itself (`read_local_check`),
        or end it when its batch ended; with none, end what a lander that ended left of
        one (`sweep_local`)."""
        for tag, one in list(_IN_LINE.items()):
            if one.repo == self.repo and one.told is not None:
                self.look_told(tag, one)
        held = _LOCAL_CHECKS.get(str(self.local_place))
        if held is None:
            self.sweep_local()
            return
        one = _IN_LINE.get(held.handle.tag)
        if one is not None and one.told is not None:
            return
        batch = queue_file.read(self.repo, self.env).batch(held.batch)
        if batch is None or batch.ended:
            self.end_local_check("its batch ended")
        elif held.handle.ended():
            self.read_local_check(held)

    def read_local_check(self, held: _LocalCheck) -> None:
        """Record how the local check `held`, ended by itself, ended, then let its handle
        and its quiet ticket go: its `local` on its batch, or, at `M`, on the target's
        head with a `local check ended` on the batch; a stalled line (`check_line.NotFree`)
        as a `local wait`; an error that kept it from starting, said and as a `local check
        ended`, so the batch still owes it, and but for a stop asked by `Background.end`
        a pass failed at `WORKTREE_STEP`. Anything else that ended its thread is recorded
        so too and raised. A record that can't be written keeps the handle for the next
        pass."""
        batch = queue_file.read(self.repo, self.env).batch(held.batch)
        tag = held.handle.tag
        head = {"head": held.commit} if held.head else {}
        what = f"batch {held.batch}: the local check at {held.commit[:12]}"
        try:
            ran = held.handle.result()
        except ci.KeyringLocked:
            if batch is not None:
                self.run_event(batch, LOCAL_ENDED, commit=held.commit, tag=tag,
                               why=gh_auth.LOCKED, **head)
            self.wait_for_keyring()
        except check_line.NotFree as exc:
            if batch is not None:
                self.run_event(batch, LOCAL_WAIT, commit=held.commit, reason=exc.words)
            self.say(f"lander of {self.repo}: {what}: local CI {exc.words}; trying again "
                     "at the next pass")
        except queue_ci.RUN_RAISES as exc:
            if batch is not None:
                self.run_event(batch, LOCAL_ENDED, commit=held.commit, tag=tag,
                               why=f"it could not run: {exc}", **head)
            self.say(f"lander of {self.repo}: {what} could not run: {exc}; it starts "
                     "again")
            if not isinstance(exc, queue_ci.Ended):
                self.fail_at(WORKTREE_STEP, f"{what} could not run: {exc}")
        except UnfencedTest:
            raise
        except BaseException as exc:
            try:
                if batch is not None:
                    self.run_event(batch, LOCAL_ENDED, commit=held.commit, tag=tag,
                                   why=f"it ended with an error: {exc!r}", **head)
            finally:
                self.drop_local(held)
            raise
        else:
            fields = {"argv": list(ran.argv), "exit_code": ran.exit_code,
                      "duration_s": ran.duration_s, "output": ran.output, **ran.held}
            if held.head:
                queue_file.append(self.repo, {"event": queue_file.RUN, "head": held.commit,
                                              "kind": LOCAL, **fields}, self.env)
                if batch is not None:
                    self.run_event(batch, LOCAL_ENDED, commit=held.commit, tag=tag,
                                   why=AT_HEAD_WHY, **head)
            elif batch is not None:
                self.run_event(batch, LOCAL, **fields)
        self.drop_local(held)

    def drop_local(self, held: _LocalCheck) -> None:
        """Let go of the local check `held`, whose end is on record and which is gone: its
        handle leaves `_LOCAL_CHECKS` and `_IN_LINE`, and its quiet ticket goes with its
        run's end."""
        place = str(self.local_place)
        if _LOCAL_CHECKS.get(place) is held:
            del _LOCAL_CHECKS[place]
        _IN_LINE.pop(held.handle.tag, None)
        held.ticket.release()

    def end_local_check(self, why: str, *, of: str | None = None) -> bool:
        """Stop the local check this process runs (only `of`'s, when given), every way it
        is stopped: its batch ended, it gives way, an install update. One that had ended
        already is read (`read_local_check`), so a result in hand counts. Any other is told
        to end first (`queue_ci.Background.end`): it leaves the line at its next poll, or
        its processes are ended, and whatever it gives after that is dropped, exit 0
        too. Its end is recorded (`local check ended`, with `why`, and `left`, the pids
        that could not be ended) and its quiet ticket goes with its run's end. Whether it
        is gone, so nothing of it is in the line; one that isn't stays held
        (`look_told`) and is not told again."""
        held = _LOCAL_CHECKS.get(str(self.local_place))
        if held is None or (of is not None and held.batch != of):
            return True
        tag = held.handle.tag
        one = _IN_LINE.setdefault(tag, _InLine(held.handle, held.repo, held.batch))
        if one.told is not None:
            return False
        if held.handle.ended():
            self.read_local_check(held)
            return True
        one.told = why
        left = held.handle.end()
        gone = held.handle.ended() and not left
        held.ticket.release()
        self.record_told(one, held.commit, head=held.head, left=left)
        self.say(f"lander of {self.repo}: batch {held.batch}: ended the local check at "
                 f"{held.commit[:12]}: {why}"
                 + ("" if gone else
                    f"; {', '.join(map(str, left)) or 'its run'} could not be ended, and "
                    "nothing of this lander enters the check line until it has"))
        if gone:
            self.drop_local(held)
        return gone

    def record_told(self, one: _InLine, commit: str, *, head: bool,
                    left: list[int]) -> None:
        """Record the end of the local check `one`, told to end (`local check ended`), on
        its batch, once."""
        batch = queue_file.read(self.repo, self.env).batch(one.batch)
        if batch is not None:
            self.run_event(batch, LOCAL_ENDED, commit=commit, tag=one.handle.tag,
                           why=one.told, **({"head": commit} if head else {}),
                           **({"left": left} if left else {}))
        one.recorded = True

    def look_told(self, tag: str, one: _InLine) -> None:
        """Look once whether the run `one`, told to end, is gone: its thread has ended and
        no process carries its tag (`rebuilding.end_tagged`). An end not yet on record is
        written first. Once gone and on record, its handle leaves
        `_IN_LINE` and `_LOCAL_CHECKS`."""
        held = _LOCAL_CHECKS.get(str(self.local_place))
        mine = held if held is not None and held.handle is one.handle else None
        if not one.recorded and mine is not None:
            self.record_told(one, mine.commit, head=mine.head, left=[])
        if not one.recorded and one.carry is not None:
            self.record_carry_end(one.carry, str(one.told))
            one.recorded = True
        if not one.handle.ended() or rebuilding.end_tagged(tag):
            return
        if not one.recorded:
            return
        _IN_LINE.pop(tag, None)
        if mine is not None:
            del _LOCAL_CHECKS[str(self.local_place)]
            mine.ticket.release()
        self.say(f"lander of {self.repo}: batch {one.batch}: the "
                 + ("carry's" if one.carry else "local") + " check told to end has ended")

    def clear_line(self, batch: queue_file.Batch, what: str) -> bool:
        """Whether a run for `batch` (its `what`: its local check, its carry's check or
        its focused retest) may enter the machine's check line now. A run is in the line
        from its start until it is gone and its end is on record (`_IN_LINE`), and
        nothing of this process starts while one is: the line can't hold two runs of one
        process. Not in a short pass, nor while a process an ended lander's local check
        left can't be ended (`local_held`), a carry's check runs, a run told to end isn't
        gone, or a run of another repo or of `batch` itself is in it. A local check of a
        batch after `batch` in the landing order (`queue_file.Trees.order`) gives way:
        ended (`end_local_check`), naming whom it made way for, and the answer is yes once
        it is gone; one that had ended by itself is read first and counts. One of a batch
        before it, or of `batch` itself, waits: the next pass reads it, or starts this
        one."""
        if self.short or self.local_held:
            return False
        queue = None
        for one in list(_IN_LINE.values()):
            if one.told is not None or one.carry or one.repo != self.repo:
                return False
            held = _LOCAL_CHECKS.get(str(self.local_place))
            if held is None or held.handle is not one.handle or one.batch == batch.id:
                return False
            queue = queue or queue_file.read(self.repo, self.env)
            other = queue.batch(one.batch)
            if other is None or other.ended:
                if not self.end_local_check("its batch ended"):
                    return False
                continue
            trees = queue.trees()
            if trees.order(batch) >= trees.order(other):
                return False
            if one.handle.ended():
                self.read_local_check(held)
                continue
            if not self.end_local_check(f"it made way for batch {batch.id}'s {what}"):
                return False
        return True

    def sweep_local(self) -> None:
        """With no local check of its own, end what a lander that ended left of one: for
        each running batch whose newest local record, with a tag this process neither
        started nor swept, is a `local check`, or a `local check ended` naming processes
        it could not end (`left`), every process carrying that tag, and the tag file in
        `LOCAL_PLACE`; then whatever a tag file left there names, which a lander killed
        between a start and its record leaves (`rebuilding.end_leftovers`). Its end is
        recorded once (`local check ended`, `LANDER_ENDED_WHY`) and said once, and the
        batch owes its check, which starts anew. A process that can't be ended is named
        in that record and said once, and holds the line for the pass (`local_held`)."""
        queue = queue_file.read(self.repo, self.env)
        tree = places.worktree_git_dir(self.local_place) is not None
        for batch in queue.running_batches():
            newest = next((one for one in reversed(batch.runs)
                           if one.get("kind") in LOCAL_KINDS), None)
            tag = None if newest is None else newest.get("tag")
            if newest is None or not isinstance(tag, str):
                continue
            held = newest.get("kind") == LOCAL_ENDED and bool(newest.get("left"))
            if tag in _KNOWN_TAGS or not held and newest.get("kind") != LOCAL_STARTED:
                continue
            left = rebuilding.end_tagged(tag)
            if not left and tree:
                left = rebuilding.end_leftovers(self.local_place)
            commit = str(newest.get("commit") or "")
            fields = {"commit": commit, "tag": tag, "why": LANDER_ENDED_WHY,
                      **({"head": newest["head"]} if newest.get("head") else {})}
            if left:
                self.local_held = True
                if not held:
                    self.run_event(batch, LOCAL_ENDED, left=left, **fields)
                    self.say(f"lander of {self.repo}: batch {batch.id}: a process of the "
                             f"local check at {commit[:12]} a lander before this one "
                             f"started still runs and could not be ended (pid "
                             f"{', '.join(map(str, left))}); no check starts until it ends")
                continue
            _KNOWN_TAGS.add(tag)
            self.run_event(batch, LOCAL_ENDED, **fields)
            self.say(f"lander of {self.repo}: batch {batch.id}: "
                     + ("the last process of the local check at " if held
                        else "the local check at ")
                     + f"{commit[:12]} a lander before this one started "
                     + ("has ended" if held else
                        "has no end recorded; ended what was left of it")
                     + ", and the check starts anew")
        if self.local_held or not tree:
            return
        tag_file = rebuilding.git_dir(self.local_place) / rebuilding.TAG_FILE
        try:
            tag = tag_file.read_text(encoding="utf-8").strip()
        except OSError:
            return
        left = rebuilding.end_leftovers(self.local_place)
        if left:
            self.local_held = True
            if tag not in _KNOWN_TAGS:
                _KNOWN_TAGS.add(tag)
                self.say(f"lander of {self.repo}: a process of a local check a lander "
                         f"before this one started still runs in {self.local_place} and "
                         f"could not be ended (pid {', '.join(map(str, left))}); no check "
                         "starts until it ends")

    def names(self, said: str, member: tuple[str, str, str],
              batch: queue_file.Batch) -> bool:
        """Whether a refusal's words name the member: its joined tip, or a path its
        change touches."""
        _name, _stage, tip = member
        if tip[:12] in said:
            return True
        return any(path in said
                   for path in QueueGit(self.root).changed_paths(batch.main, tip))

    # -- read ----------------------------------------------------------------------------

    def advance(self, queue: queue_file.Queue, batch: queue_file.Batch) -> None:
        git = QueueGit(self.root)
        if batch.candidate is None:
            self.end_batch(batch, "no candidate was recorded")
            return
        try:
            target = self.target_of(batch)
        except _MemberWait:
            if self.departed(batch):
                return
            raise
        head = None if target is None else git.branch(target)
        if head is not None and head != batch.main:
            found = self.on_target(batch, head)
            if found is not None:
                self.land(batch, target=str(target), resumed=True, **found)
                return
        if self.departed(batch):
            return
        if not any(one.get("kind") == PUSHED for one in batch.runs):
            self.check(batch)
            return
        if owes_local(batch, has_local=self.has_local):
            self.start_local_check(batch, str(batch.candidate))
        if self.waiting_out(batch):
            return
        try:
            read = self.read_batch(batch)
        except ci.ReadFailed as exc:
            self.read_failed(batch, exc)
            return
        held = self.critical is not None and not batch.alone
        if not held and self.move_read(read, str(batch.candidate), batch=batch.id):
            return
        read = self.record_read(batch, read)
        local = next((one for one in reversed(batch.runs) if one.get("kind") == LOCAL),
                     None)
        word = read.word
        local_red = local is not None and local.get("exit_code") != 0
        if held and (word != ci.GREEN or local_red):
            # Under the critical hold a batch built of others reruns nothing and takes
            # no red path: it lands on green, waits while pending, and ends otherwise.
            if word != ci.PENDING:
                self.end_for_hold(batch)
            return
        if not held and self.cancel_running_read(
                read, batch=batch.id,
                start=word in (ci.RED, queue_ci.CANCELLED) and bool(read.going)):
            return
        rerun = _newest(batch.runs, RERUN, why=RED_WHY)
        if (not held and rerun is not None and self.rerun_cancelled_jobs(
                batch.runs, rerun, read, commit=str(batch.candidate), batch=batch)):
            return
        if word == ci.PENDING:
            if not held and rerun is None:
                self.refused_while_running(batch, head)
            return
        if word == ci.ABSENT:
            pushed = next(one for one in batch.runs if one.get("kind") == PUSHED)
            if self.clock() - float(pushed.get("pushed_s") or 0) < ABSENT_S:
                return
            ended = [one for one in queue.batches if one.ended]
            if ended and ended[-1].why == ABSENT_WHY:
                self.pause("the candidate's run was absent twice", batch)
                return
            self.end_batch(batch, ABSENT_WHY, groups=self.restart_groups(batch))
            return
        if target is None:
            return
        if word == ci.GREEN and not local_red and not owes_local(
                batch, has_local=self.has_local):
            if self.behind(batch):
                return
            if head is None or head == batch.main or self.declared is None:
                self.land(batch, target=str(target))
                return
            if batch.id not in self.waited:
                self.carry_and_land(batch, str(target), head)
            return
        if owes_local(batch, has_local=self.has_local) and not (
                word in (ci.RED, queue_ci.CANCELLED) and rerun is None):
            return
        try:
            self.red(batch, read, target=target, local_red=local_red)
        except queue_ci.RanOut as exc:
            if not self.short:
                self.read_failed(batch, exc)
                return
            self.say(f"lander of {self.repo}: batch {batch.id}: {exc}; reading it again "
                     "at the next pass")
        except ci.ReadFailed as exc:
            self.read_failed(batch, exc)

    def record_read(self, batch: queue_file.Batch, read: queue_ci.Read) -> queue_ci.Read:
        """Record `read` of the batch's CI, with the clock's time (`at_s`), when it
        differs from the newest read recorded or ends a run of failed reads, and say what
        it still waits for; the read, with a cancellation the lander recorded taken out
        (`guard_read_cancel`)."""
        read = self.guard_read_cancel(read, batch=batch.id)
        last = next((one for one in reversed(batch.runs) if one.get("kind") == READ), None)
        if _read_differs(last, read) or (_failed_reads(batch.runs)
                                         and read.word != ci.RED):
            self.run_event(batch, READ, reading=read.word, runs=list(read.runs),
                           workflows=[dict(one) for one in read.workflows],
                           status_argv=list(read.status_argv),
                           ids_argv=list(read.ids_argv), at_s=self.clock(),
                           **_running(read))
            self.say_running(f"batch {batch.id}", last, read)
        return read

    def departed(self, batch: queue_file.Batch) -> bool:
        """End `batch` before any other step when one of its members has gone."""
        queue = queue_file.read(self.repo, self.env)
        gone = False
        waited: _MemberWait | None = None
        for name, stage, tip in batch.members:
            member = queue.member(name, stage)
            if (member is None or member.state != queue_file.IN_BATCH
                    or member.batch != batch.id or member.tip != tip):
                gone = True
                continue
            try:
                self.read_member(member)
            except _MemberWait as exc:
                waited = waited or exc
            except _MemberGone as exc:
                self.end_member(member, exc.kind, reason=exc.why, batch=batch.id)
                gone = True
        if not gone and waited is not None:
            raise waited
        if not gone:
            return False
        now = queue_file.read(self.repo, self.env)
        survivors = [[one.name, one.stage, one.tip] for one in now.members.values()
                     if one.state == queue_file.IN_BATCH and one.batch == batch.id]
        groups = ([] if not survivors else [{"id": f"{batch.id}:survivors",
                                             "role": SURVIVORS,
                                             "members": survivors}])
        self.end_batch(batch, "a member left", groups=groups)
        return True

    def say_running(self, what: str, last: dict | None, read: queue_ci.Read) -> None:
        """Say once which gates, or which cancellation, a read still waits for."""
        before = last or {}
        if read.waiting and list(read.waiting) != list(before.get("waiting") or ()):
            self.say(f"lander of {self.repo}: {what}: waiting for gating jobs "
                     f"{', '.join(read.waiting)}")
        elif read.cancelling and not before.get("cancelling"):
            self.say(f"lander of {self.repo}: {what}: waiting for cancellation of run "
                     f"{', '.join(read.cancelling)} to finish")

    def read_failed(self, batch: queue_file.Batch, exc: ci.ReadFailed) -> None:
        """Keep a locked keyring wait off the failed-read count. Wait out a server
        error (`wait_out`) while the project's `ci_server_error_minutes` is above 0.
        Count other failures, and pause the queue once `READ_FAILS_MAX` count in a row."""
        if isinstance(exc, ci.KeyringLocked):
            self.wait_for_keyring()
            return
        failed = _failed_reads(batch.runs)
        if exc.is_server_error and self.server_error_s > 0:
            self.wait_out(batch, exc, [one for one in failed if one.get(IS_SERVER_ERROR)])
            return
        if sum(1 for one in failed if not one.get(IS_SERVER_ERROR)) + 1 >= READ_FAILS_MAX:
            self.pause(f"CI could not be read {READ_FAILS_MAX} times in a row: {exc}",
                       batch)
        else:
            self.run_event(batch, READ_FAILED, said=str(exc))

    def wait_out(self, batch: queue_file.Batch, exc: ci.ReadFailed,
                 served: list[dict]) -> None:
        """Record a read that failed with a server error, `served` being the ones
        before it in the same run of failed reads, uncounted, so CI is read again after
        `server_wait_s`; once the first of them is `ci_server_error_minutes` old, pause
        the queue instead, saying so."""
        now = self.clock()
        first = float(served[0].get("at_s") or now) if served else now
        if now - first >= self.server_error_s:
            self.pause(f"CI answered with a server error on every read for "
                       f"{(now - first) / 60:.0f} minutes ({len(served) + 1} reads), "
                       f"past the {self.server_error_s / 60:g} minutes "
                       f"ci_server_error_minutes waits out: {exc}", batch)
            return
        self.run_event(batch, READ_FAILED, said=str(exc), at_s=now, **{IS_SERVER_ERROR: True})
        if not served:
            self.say(f"lander of {self.repo}: batch {batch.id}: CI answered with a server "
                     f"error; reading it again with a growing wait, for up to "
                     f"{self.server_error_s / 60:g} minutes before the queue pauses: {exc}")

    def waiting_out(self, batch: queue_file.Batch) -> bool:
        """Whether the batch's newest event is a read that failed with a server error
        whose wait (`server_wait_s`) has not yet passed, so CI is not read this pass. The
        wait ends early where `ci_server_error_minutes` end first."""
        failed = _failed_reads(batch.runs)
        if not failed or not failed[-1].get(IS_SERVER_ERROR):
            return False
        served = [one for one in failed if one.get(IS_SERVER_ERROR)]
        due = min(float(served[-1].get("at_s") or 0) + server_wait_s(len(served)),
                  float(served[0].get("at_s") or 0) + self.server_error_s)
        return self.clock() < due

    def behind(self, batch: queue_file.Batch) -> bool:
        """Whether a batch ahead of this one in the landing order still runs, so this one
        may not land yet: with no beside batch in the file, an older batch."""
        trees = queue_file.read(self.repo, self.env).trees()
        place = trees.order(batch)
        return any(trees.order(one) < place for one in trees.running)

    def batch_target(self, batch: queue_file.Batch) -> str | None:
        """The target `batch` recorded when built; read from its members' rounds for a
        batch that recorded none, raising `_MemberWait` when a round lock is busy."""
        return batch.target or self.target_of(batch)

    def target_of(self, batch: queue_file.Batch) -> str | None:
        queue = queue_file.read(self.repo, self.env)
        for name, stage, _tip in batch.members:
            member = queue.member(name, stage)
            try:
                view = write.look(_where(name, self.settings), wait_s=self.lock_wait_s,
                                  env=self.env)
            except Locked as exc:
                if member is not None:
                    self.wait_for_member(member, "read", exc)
                    raise _MemberWait(member) from None
                continue
            except RoundsError:
                continue
            if member is not None:
                self.clear_member_wait(member, "read")
            build = builds.current(view.state, stage)
            if build is not None:
                return build.target
        return None

    # -- red -----------------------------------------------------------------------------

    def keep_first_red(self, batch: queue_file.Batch, read: queue_ci.Read) -> str | None:
        """Write what the red attempt of `batch`'s candidate showed into the batch's own
        file (`first_red_file`), before its failed jobs are rerun: the candidate, the
        runs, and each failed job with its link, the tests its log names as failed and
        their error lines (`queue_ci.QueueCi.red_jobs`). The file's name, or None when
        no job read as failed or the jobs could not be read, which is said and holds the
        rerun back from nothing."""
        try:
            jobs = self.ci.red_jobs(self.place, str(batch.candidate), read,
                                    timeout_s=self.remote_bound())
        except ci.KeyringLocked:
            raise
        except ci.ReadFailed as exc:
            self.say(f"lander of {self.repo}: batch {batch.id}: its red attempt could "
                     f"not be kept before the rerun: {exc}")
            return None
        if not jobs:
            return None
        path = first_red_file(self.repo, batch.id, self.env)
        path.parent.mkdir(parents=True, exist_ok=True)
        files.atomic_write(path, json.dumps(
            {"batch": batch.id, "candidate": str(batch.candidate),
             "runs": [str(run) for run in read.runs], "jobs": jobs}, indent=2) + "\n")
        return path.name

    def red(self, batch: queue_file.Batch, read: queue_ci.Read, *, target: str,
            local_red: bool) -> None:
        """The next step for a red candidate: keep what its red attempt showed
        (`keep_first_red`), rerun it once, list its failures, and
        then use a declared focused retest before it ranks or asks for a full run. A
        complete retest becomes the existing comparison results; a fallback takes the
        old path in the same pass. That path either ranks the members (`diagnose`), or
        compares the failures with the target's at `M` and lands excused, confirms or
        ejects a lone member, holds it aside, or ranks over what the comparison left.
        With no retest, two or more members are ranked at once while `M`'s run is not
        read and main is not known red. Otherwise the comparison at `M` is requested
        once the rerun stays red while the target is still at `M`; a source group
        requested it when built. A requested comparison stays wanted after the target
        moves, unless every push of `M` was refused and this pass reads its full run
        absent: then the batch ends as moved and is rebuilt on the tip, keeping its
        role. A target that moved before either request ends the batch with nothing
        pushed. A batch whose `M` has its full run read compares with it at once."""
        ci_red = read.word in (ci.RED, queue_ci.CANCELLED)
        rerun = _newest(batch.runs, RERUN, why=RED_WHY)
        if rerun is None:
            before_jobs = None
            if ci_red:
                try:
                    before_jobs = self.ci.latest_jobs(
                        self.place, str(batch.candidate), read.runs)
                except ci.KeyringLocked:
                    raise
                except ci.ReadFailed as exc:
                    self.say(f"lander of {self.repo}: batch {batch.id}: its jobs could "
                             f"not be read before the rerun: {exc}")
                    return
            kept = self.keep_first_red(batch, read) if ci_red else None
            said = (self.ci.rerun(self.place, read.runs, failed=True,
                                  timeout_s=self.remote_bound()) if ci_red else None)
            self.run_event(batch, RERUN, why=RED_WHY, runs=list(read.runs) if ci_red else [],
                           before_jobs=before_jobs or [],
                           **({} if kept is None else {"first_red": kept}),
                           local=local_red, at_s=self.clock(),
                           code=None if said is None else said.code,
                           said=None if said is None else said.said)
            return
        if not self.rerun_over(batch.runs, rerun, batch=batch.id):
            return
        if self.rerun_untried_jobs(batch.runs, rerun, read, commit=str(batch.candidate),
                                   batch=batch, local_red=local_red):
            return
        found = _newest(batch.runs, FAILURES)
        if found is None:
            failures = (self.ci.failures(self.place, str(batch.candidate), read,
                                         timeout_s=self.remote_bound())
                        if ci_red else [])
            if local_red:
                failures.append({"job": LOCAL_JOB, "test": None})
            self.run_event(batch, FAILURES, failures=failures, runs=list(read.runs))
        else:
            failures = list(found.get("failures") or [])
        if batch.on is not None:
            below = queue_file.read(self.repo, self.env).batch(batch.on)
            if below is not None and not below.ended:
                self.wait(f"the batch below, {below.id}, to land", batch, on=below.id)
                return
        git = QueueGit(self.root)
        head = git.branch(target)
        moved = head not in (None, batch.main)
        # A batch standing on the merge its lower batch was carried at compares at that
        # merge, a real head of the target, after a later move too.
        below_carried = (batch.on is not None and below is not None
                         and any(one.get("kind") == CARRY
                                 and one.get("carried") is True for one in below.runs)
                         and not (head is not None and git.present([batch.main])
                                  and git.is_ancestor(batch.main, head)))
        if below_carried and moved:
            self.end_batch(batch, MOVED_WHY)
            return
        members = self.batch_members(batch)
        known_before = queue_file.read(self.repo, self.env).main_at(batch.main)
        requested = (batch.comparison is not None
                     or _newest(batch.runs, COMPARISON) is not None)
        retest = _newest(batch.runs, RETEST)
        declared_retest = None if self.declared is None else self.declared.retest
        eligible = (declared_retest is not None and known_before is None
                    and (not moved or requested) and bool(failures)
                    and all(failure.get("test") and (
                        not declared_retest.jobs or any(
                            ci.matches(pattern, str(failure.get("job") or ""))
                            for pattern in declared_retest.jobs))
                            for failure in failures))
        if retest is not None and retest.get("state") == "read":
            compared = self.retest_comparison(retest)
            self.record_comparison(batch, compared)
            self.decide(batch, read, target=target, members=members, compared=compared)
            return
        if retest is None and eligible:
            retest = self.retest_batch(batch, read, failures)
            if retest is None:
                return
            if retest.get("state") == "read":
                compared = self.retest_comparison(retest)
                self.record_comparison(batch, compared)
                self.decide(batch, read, target=target, members=members, compared=compared)
                return
        if len(members) >= 2 and known_before is None \
                and not _main_red(queue_file.read(self.repo, self.env)):
            self.diagnose(batch, members, failures)
            return
        if not moved and not requested:
            self.run_event(batch, COMPARISON, head=batch.main, state="requested")
            requested = True
        own, stalled, going = self.target_failures(batch, local=local_red,
                                                   push=requested)
        if stalled:
            return
        if own is None:
            head_runs = [one for one in queue_file.read(self.repo, self.env).head_runs
                         if one.get("head") == batch.main]
            if moved and not going and _never_pushed_out(head_runs):
                refused = _newest(head_runs, PUSHED)
                self.say(f"lander of {self.repo}: batch {batch.id}: "
                         f"{refused.get('ref')} refused the push of "
                         f"{batch.main[:12]} ({_first_line(refused.get('said'))}) and the "
                         "target moved past it: rebuilt on the target's tip")
                self.end_moved(batch)
            elif _given_up(head_runs):
                if len(members) == 1:
                    self.hold(batch, members[0], failures, "unavailable")
                else:
                    self.diagnose(batch, members, failures)
            elif moved and not requested:
                self.end_moved(batch)
            else:
                self.wait(self.waits_for(target, batch.main), batch)
            return
        target_event = dict(queue_file.read(self.repo, self.env).main_at(batch.main) or {})
        if local_red:
            target_event["local_reached"] = True
        compared = failing.comparison(failures, target_event, own)
        self.record_comparison(batch, compared)
        self.decide(batch, read, target=target, members=members, compared=compared)

    def record_comparison(self, batch: queue_file.Batch, compared: list[dict]) -> None:
        """Record one read comparison, naming a focused retest when it made it."""
        if any(one.get("kind") == COMPARISON and one.get("state") == "read"
               for one in batch.runs):
            return
        fields = {"head": batch.main, "state": "read", "results": compared}
        retest = _newest(batch.runs, RETEST)
        if retest is not None and retest.get("state") == "read":
            fields["by"] = RETEST
        self.run_event(batch, COMPARISON, **fields)

    def decide(self, batch: queue_file.Batch, read: queue_ci.Read, *, target: str,
               members: list[queue_file.Member], compared: list[dict]) -> None:
        """Finish the red path from either a full-run or focused comparison."""
        target_own = [one["failure"] for one in compared
                      if one["result"] == "target-own"]
        undecided = [one["failure"] for one in compared
                     if one["result"] != "target-own"]
        new = [one["failure"] for one in compared if one["result"] == "new"]
        not_compared = [one["failure"] for one in compared
                        if one["result"] == "not compared"]
        if not undecided:
            if _newest(batch.runs, EXCUSED) is None:
                self.run_event(batch, EXCUSED, failures=target_own)
            retest = _newest(batch.runs, RETEST)
            if retest is not None and retest.get("state") == "read":
                self.record_flakes(batch, retest)
            if not self.behind(batch):
                self.land(batch, target=target)
            return
        if len(members) < 2:
            if not members:
                self.end_batch(batch, "a member left")
            elif new and batch.role == CONFIRMATION:
                member = members[0]
                self.end_member(member, queue_file.EJECTED,
                                reason=f"CI red: confirmation failed: {failing.said(new)}",
                                batch=batch.id, run=list(read.runs), failures=new,
                                initial=batch.source, confirmation=batch.id,
                                comparison=batch.main)
                self.end_batch(batch, RED_WHY)
            elif new:
                self.confirm(batch, members[0], new)
            elif not_compared:
                self.hold(batch, members[0], not_compared, "not compared")
            return
        self.diagnose(batch, members, new or not_compared)

    def retest_batch(self, batch: queue_file.Batch, read: queue_ci.Read,
                     failures: list[dict]) -> dict | None:
        """Run a focused comparison at the batch's main head and candidate.

        None means the check line was busy and the next pass tries again. Every other
        end records one ``retest`` run event and returns it. A short pass runs none
        and gives None. The batch's waits for the check line last at most `ABSENT_S`
        together, and no run starts once the retest has held the pass for
        `RETEST_PASS_S`; either limit is a fallback.
        """
        if self.short:
            return None
        declared = None if self.declared is None else self.declared.retest
        if declared is None:
            raise ValueError("the project declares no retest")
        git = QueueGit(self.root)
        placed, _groups, why = retesting.place(
            failures, git.tracked_paths(str(batch.candidate)),
            git.tracked_paths(batch.main), read.workflows, declared.jobs)
        if why is not None:
            tests = [{**dict(failure), "path": None, "dir": None, "main": [],
                      "candidate": None, "class": None, "reused": False}
                     for failure in failures]
            return self.record_retest(batch, tests, [], why=why)
        tests = [{key: value for key, value in one.items() if key != "not_at_main"}
                 | {"main": [], "candidate": None, "class": None, "result": None,
                    "reused": False}
                 for one in placed]
        for source, target_test in zip(placed, tests, strict=True):
            if source.get("not_at_main"):
                target_test["class"], target_test["result"] = retesting.classed(
                    (), None, not_at_main=True)
            else:
                reused = self.reused_retest(batch, target_test, declared.command)
                if reused is not None:
                    target_test["main"] = list(reused)
                    target_test["reused"] = True
        runs: list[dict] = []
        spent = self.retest_time(batch)
        for try_n in (1, 2):
            groups = self.retest_groups(
                tests, lambda one, n=try_n: one.get("class") is None
                and len(one.get("main") or ()) < n)
            for group in groups:
                run, results, problem, busy = self.retest_group(
                    batch, batch.main, "main", try_n, group, spent)
                if busy:
                    return None
                if run is not None:
                    runs.append(run)
                if problem is not None:
                    return self.record_retest(batch, tests, runs, why=problem)
                for test in tests:
                    if (test.get("job"), test.get("dir")) == (
                            group["job"], group["dir"]) and test.get("test") in results:
                        test["main"].append(results[str(test["test"])])
        for test in tests:
            if test.get("class") is None and retesting.FAILED in test["main"]:
                test["class"], test["result"] = retesting.classed(test["main"], None)
        groups = self.retest_groups(
            tests, lambda one: one.get("class") is None
            and one.get("main") == [retesting.PASSED, retesting.PASSED])
        for group in groups:
            run, results, problem, busy = self.retest_group(
                batch, str(batch.candidate), "candidate", 1, group, spent)
            if busy:
                return None
            if run is not None:
                runs.append(run)
            if problem is not None:
                return self.record_retest(batch, tests, runs, why=problem)
            for test in tests:
                if (test.get("job"), test.get("dir")) == (group["job"], group["dir"]) \
                        and test.get("test") in results:
                    test["candidate"] = results[str(test["test"])]
                    test["class"], test["result"] = retesting.classed(
                        test["main"], test["candidate"])
        if any(test.get("class") == retesting.NOT_REPRODUCED for test in tests):
            return self.record_retest(batch, tests, runs,
                                      why="not reproduced at the candidate")
        if any(test.get("result") is None for test in tests):
            return self.record_retest(batch, tests, runs, why="no result for a test")
        return self.record_retest(batch, tests, runs)

    @staticmethod
    def retest_groups(tests: list[dict], take: Callable[[dict], bool]) -> list[dict]:
        """Group the selected placed tests by job and run directory."""
        groups: list[dict] = []
        for test in tests:
            if not take(test):
                continue
            group = next((one for one in groups if (one["job"], one["dir"]) == (
                test.get("job"), test.get("dir"))), None)
            if group is None:
                group = {"job": test.get("job"), "dir": test.get("dir"), "tests": []}
                groups.append(group)
            group["tests"].append(str(test.get("test")))
        return groups

    def reused_retest(self, batch: queue_file.Batch, test: dict,
                      command: tuple[str, ...]) -> list[str] | None:
        """Two main results already read for this id, head and command, if any."""
        queue = queue_file.read(self.repo, self.env)
        for earlier in reversed(queue.batches):
            if earlier.id == batch.id:
                continue
            for run in reversed(earlier.runs):
                if (run.get("kind") != RETEST or run.get("state") != "read"
                        or run.get("head") != batch.main
                        or run.get("command") != list(command)):
                    continue
                found = next((one for one in run.get("tests") or ()
                              if one.get("test") == test.get("test")
                              and one.get("path") == test.get("path")), None)
                main = [] if found is None else found.get("main") or []
                if len(main) == 2 and all(one in (retesting.PASSED, retesting.FAILED)
                                          for one in main):
                    return list(main)
        return None

    def retest_time(self, batch: queue_file.Batch) -> _RetestTime:
        """A focused retest that begins now. A wait an earlier pass recorded counts from
        its start."""
        now_s = self.clock()
        waited = self.retest_wait(batch)
        return _RetestTime(now_s, 0.0 if waited is None else max(
            0.0, now_s - float(waited.get("at_s") or 0)))

    def retest_group(self, batch: queue_file.Batch, commit: str, at: str, try_n: int,
                     group: dict, spent: _RetestTime
                     ) -> tuple[dict | None, dict[str, str | None], str | None, bool]:
        """Run one retest group: its run's record, its results, why the retest falls
        back (None when it goes on), and whether the check line was busy with time left
        in `spent`, so the next pass tries again. The run writes its report to a
        temporary folder of its own, gone once the report is read: a test run may not
        write to rounds' state folder."""
        over = spent.held_out(self.clock())
        if over is not None:
            return None, {}, over, False
        if not self.clear_line(batch, "retest"):
            return None, {}, None, True
        problem = self.ready_retest_place(commit)
        if problem is not None:
            return None, {}, problem, False
        try:
            made = tempfile.TemporaryDirectory(prefix=RETEST_DIR_PREFIX,
                                               ignore_cleanup_errors=True)
        except OSError as exc:
            return None, {}, f"no temporary folder for the report: {exc}", False
        with made as report_dir:
            return self.retest_run(batch, commit, at, try_n, group, spent,
                                   Path(report_dir) / "retest.xml")

    def retest_run(self, batch: queue_file.Batch, commit: str, at: str, try_n: int,
                   group: dict, spent: _RetestTime, report: Path
                   ) -> tuple[dict | None, dict[str, str | None], str | None, bool]:
        """`retest_group`'s run, its JUnit file at ``report``."""
        declared = None if self.declared is None else self.declared.retest
        if declared is None:
            raise ValueError("the project declares no retest")
        values: dict[str, object] = {
            write.ROUND: f"queue/{self.repo}", "stage": batch.id, "repo": self.repo,
            "root": str(self.place), "tests": group["tests"],
            "job": group["job"], "dir": group["dir"],
        }
        words = retesting.argv(declared.command, {**values, "report": str(report.absolute())},
                               group["tests"])
        if retesting.too_long(words):
            return None, {}, "the ids are too long for one command line", False
        asked_s = self.clock()
        try:
            ran = self.ci.retest(self.place / str(group["dir"]), values, report,
                                 wait_s=spent.left_s(asked_s))
        except check_line.NotFree:
            now_s = self.clock()
            spent.waited_s += max(0.0, now_s - asked_s)
            over = spent.waited_out(now_s)
            if over is None:
                self.record_retest_wait(batch, now_s - spent.waited_s)
            return None, {}, over, over is None
        spent.waited_s += max(0.0, self.clock() - asked_s - ran.duration_s)
        results, report_state = retesting.read_report(report, group["tests"])
        record = {"at": at, "try": try_n, "commit": commit, "dir": group["dir"],
                  "job": group["job"], "argv": list(ran.argv),
                  "exit_code": ran.exit_code, "ended": ran.ended,
                  "duration_s": ran.duration_s, "report": report_state,
                  **{key: ran.held[key] for key in LOCK_FIELDS if key in ran.held}}
        if ran.ended != "exit":
            why = {"time": "a run ran past its limit",
                   "memory": "a run ended for memory",
                   "signal": "a run ended by a signal",
                   "could not start": "a run could not start"}.get(
                       ran.ended, "a run could not start")
            return record, {}, why, False
        if report_state == retesting.MISSING:
            return record, results, f"the run wrote no report; read {ran.output}", False
        if any(result == retesting.SKIPPED for result in results.values()):
            return record, results, "a test was skipped", False
        if any(result is None for result in results.values()):
            return record, results, "no result for a test", False
        return record, results, None, False

    def retest_wait(self, batch: queue_file.Batch) -> dict | None:
        """The batch's first recorded wait for the check line for its retest."""
        reason = f"the check line, for the retest at {batch.main[:12]}"
        queue = queue_file.read(self.repo, self.env)
        return next((one for one in reversed(queue.events)
                     if one.get("event") == queue_file.WAITING
                     and one.get("batch") == batch.id and one.get("reason") == reason),
                    None)

    def record_retest_wait(self, batch: queue_file.Batch, at_s: float) -> None:
        """Record the batch's wait for the check line for its retest, begun at ``at_s``,
        unless one is recorded."""
        if self.retest_wait(batch) is None:
            queue_file.append(self.repo, {"event": queue_file.WAITING,
                                          "reason": f"the check line, for the retest at "
                                                    f"{batch.main[:12]}",
                                          "batch": batch.id, "at_s": at_s}, self.env)

    def record_retest(self, batch: queue_file.Batch, tests: list[dict], runs: list[dict],
                      *, why: str | None = None) -> dict:
        """Record one focused retest's result or fallback and say it in the log."""
        declared = None if self.declared is None else self.declared.retest
        if declared is None:
            raise ValueError("the project declares no retest")
        state = "fell back" if why is not None else "read"
        verdict = None if why is not None else (
            "excused" if all(one.get("result") == "target-own" for one in tests)
            else "new")
        self.run_event(batch, RETEST, head=batch.main, candidate=batch.candidate,
                       command=list(declared.command), state=state,
                       **({} if why is None else {"why": why}),
                       **({} if verdict is None else {"verdict": verdict}),
                       tests=tests, runs=runs)
        event = _newest(batch.runs, RETEST) or {}
        outcome = (f"falling back: {why}" if why is not None else
                   "landing excused" if verdict == "excused" else "blaming the batch")
        self.say(f"lander of {self.repo}: batch {batch.id}: retest at "
                 f"{batch.main[:12]}: {retesting.said(tests)}: {outcome}")
        return event

    @staticmethod
    def retest_comparison(retest: dict) -> list[dict]:
        """A focused retest's results in ``failures.comparison`` shape."""
        kept = ("job", "test", "stands_for")
        return [{"failure": {key: test[key] for key in kept if key in test},
                 "result": test.get("result")}
                for test in retest.get("tests") or ()]

    def record_flakes(self, batch: queue_file.Batch, retest: dict) -> None:
        """Write each flaky-at-main test once for an excused batch."""
        grouped: dict[str, dict] = {}
        for test in retest.get("tests") or ():
            if test.get("class") != retesting.FLAKY_MAIN:
                continue
            key = retesting.flake_key(test)
            found = grouped.setdefault(key, {"test": test.get("test"),
                                             "path": test.get("path"), "jobs": []})
            job = test.get("job")
            if job not in found["jobs"]:
                found["jobs"].append(job)
        if not grouped:
            return
        now_s = self.clock()
        at = log.stamp(now_s)
        with queue_file.appending(self.repo, self.env) as (queue, add):
            active = {one["key"] for one in retesting.flake_list(queue.events, now_s)}
            for key, test in grouped.items():
                if any(one.get("event") == queue_file.FLAKY
                       and one.get("batch") == batch.id and one.get("key") == key
                       for one in queue.events):
                    continue
                count = retesting.flake_count(queue.events, key, now_s) + 1
                listed = count >= 2 and key not in active
                add({"event": queue_file.FLAKY, "at": at, "key": key,
                     "test": test["test"], "path": test["path"],
                     "jobs": test["jobs"], "batch": batch.id, "head": batch.main,
                     "candidate": batch.candidate, "count": count,
                     **({"listed": True} if listed else {})})
                if listed:
                    active.add(key)
                    self.say(f"lander of {self.repo}: {key} on the flake list: excused "
                             "twice within seven days")

    def batch_members(self, batch: queue_file.Batch) -> list[queue_file.Member]:
        """The members still in ``batch``, in its merge order."""
        queue = queue_file.read(self.repo, self.env)
        return [one for one in (queue.member(name, stage)
                               for name, stage, _tip in batch.members)
                if one is not None and one.state == queue_file.IN_BATCH
                and one.batch == batch.id]

    def confirm(self, batch: queue_file.Batch, member: queue_file.Member,
                failures: list[dict]) -> None:
        """End an initial lone failure and name its one confirmation group."""
        group_id = f"{batch.id}:confirmation"
        groups = [{"id": group_id, "role": CONFIRMATION,
                   "members": [[member.name, member.stage, member.tip]]}]
        self.end_batch(batch, CONFIRM_WHY, groups=groups)
        self.say(f"lander of {self.repo}: batch {batch.id}: testing {member.name} "
                 f"{member.stage} alone once more to confirm")
        self.tell_member(
            member, "confirmation", f"confirmation:{group_id}:{member.line}",
            f"{member.name} {member.stage} is being confirmed alone in {self.repo}'s "
            "queue because it failed alone twice.", red_batch=batch, failures=failures)

    def hold(self, batch: queue_file.Batch, member: queue_file.Member,
             failures: list[dict], comparison_state: str) -> None:
        """End ``batch`` and set its lone member aside under the presence rule."""
        self.end_batch(batch, HELD_WHY)
        queue_file.append(self.repo, {
            "event": queue_file.HOLD, write.ROUND: member.name, "stage": member.stage,
            "tip": member.tip, "batch": batch.id, "role": batch.role or "initial",
            "failures": failures, "comparison": batch.main,
            "comparison_state": comparison_state,
            "reason": "comparison did not prove the failure new"}, self.env)
        self.mirror(member.name, member.stage, queue_log.HELD,
                    {"tip": member.tip, "batch": batch.id,
                     "reason": "comparison did not prove the failure new"})
        text = (f"{member.name} {member.stage} is held aside in {self.repo}'s queue: "
                "the comparison did not prove its failure new; other builds keep "
                f"landing. Retry it with moxi rounds finish {member.name} {member.stage}, "
                f"or leave with moxi rounds finish {member.name} {member.stage} --leave.")
        self.tell_member(member, "held", f"held:{batch.id}:{member.line}", text,
                         red_batch=batch, failures=failures)

    def diagnose(self, batch: queue_file.Batch, members: list[queue_file.Member],
                 failures: list[dict]) -> None:
        """Rank a red group and name the source groups its result requires; a short
        pass ranks nothing."""
        if self.short:
            return
        record = self.rank(batch, members, failures)
        rank = str(record["rank"])
        if rank == "unique":
            key = record.get("suspect")
            suspect = next(one for one in members if [one.name, one.stage] == key)
            rest = [one for one in members if one is not suspect]
            groups = []
            if rest:
                groups.append(self.group(batch, REST, rest))
            groups.append(self.group(batch, SUSPECT, [suspect]))
            self.end_batch(batch, DIAGNOSING_WHY, groups=groups,
                           extra={"rank": rank, "suspect": key})
            self.say(f"lander of {self.repo}: batch {batch.id}: pulled out "
                     f"{suspect.name} {suspect.stage} as the likely cause")
            for member in rest:
                self.tell_member(member, "diagnosis", f"diagnosis:{batch.id}:rest:{member.line}",
                                 f"{member.name} {member.stage} is being tested in the rest "
                                 f"group because {suspect.name} {suspect.stage} is the likely "
                                 "cause of the recorded failure.",
                                 red_batch=batch, failures=failures)
            self.tell_member(suspect, "diagnosis",
                             f"diagnosis:{batch.id}:suspect:{suspect.line}",
                             f"{suspect.name} {suspect.stage} is being tested alone as the "
                             "likely cause of the recorded failure.",
                             red_batch=batch, failures=failures)
            return
        self.halve(batch, members, record, failures)

    def halve(self, batch: queue_file.Batch, members: list[queue_file.Member],
              record: dict, failures: list[dict]) -> None:
        """End a red group no failure pins on one member as two half groups
        (`failures.split`), telling each member once unless the group is a half."""
        rank = str(record["rank"])
        implicated = failing.implicated(record) if rank == "several" else []
        keys = [[one.name, one.stage] for one in members]
        halves = [[one for one in members if [one.name, one.stage] in half]
                  for half in failing.split(keys, implicated)]
        groups = [{"id": f"{batch.id}:{HALF}:{index}", "role": HALF,
                   "members": [[one.name, one.stage, one.tip] for one in half]}
                  for index, half in enumerate(halves, start=1)]
        self.end_batch(batch, HALVED_WHY, groups=groups,
                       extra={"rank": rank,
                              **({"implicated": implicated} if implicated else {})})
        found = ("several possible members" if rank == "several"
                 else "no failure names a member")
        self.say(f"lander of {self.repo}: batch {batch.id}: {found}: halving into "
                 f"{len(halves[0])} and {len(halves[1])}")
        if batch.role == HALF:
            return
        why = ("several builds may have caused the recorded failure" if rank == "several"
               else "no recorded failure names one build")
        for index, (half, group) in enumerate(zip(halves, groups, strict=True), start=1):
            for member in half:
                self.tell_member(
                    member, "halved", f"halved:{group['id']}:{member.line}",
                    f"{member.name} {member.stage} is being tested in half {index} of red "
                    f"batch {batch.id} ({len(half)} of {len(members)} builds) because "
                    f"{why}; a half that passes lands, and a half that fails is narrowed "
                    "again.", red_batch=batch, failures=failures)

    @staticmethod
    def group(batch: queue_file.Batch, role: str,
              members: list[queue_file.Member]) -> dict:
        """One additive source-group record."""
        suffix = len(members) if role == REST else members[0].line
        return {"id": f"{batch.id}:{role}:{suffix}", "role": role,
                "members": [[one.name, one.stage, one.tip] for one in members]}

    def rank(self, batch: queue_file.Batch, members: list[queue_file.Member],
             failures: list[dict]) -> dict:
        """Record and return the evidence rank of ``failures`` over ``members``.

        Each member is reached at its tip over its own change, its bookkeeping paths
        handed to the reach as `{ignore}` and recorded as its `ignored`. A recorded rank
        is returned as it is when every member's recorded reach was handed the paths it
        would be handed now; a member whose record differs, or has no `ignored`, is
        reached again and the rank recorded anew."""
        found = _newest(batch.runs, EVIDENCE)
        git = QueueGit(self.root)
        recorded = {(tuple(one.get("key") or ()), one.get("tip")): one
                    for one in ((found or {}).get("evidence") or {}).get("members") or ()}
        described = []
        reused = found is not None
        for member in members:
            bases = git.merge_bases(batch.main, member.tip)
            base = bases[0] if len(bases) == 1 else None
            paths = sorted(git.changed_paths(base, member.tip)) if base is not None else []
            reaches = (base is not None and self.declared is not None
                       and self.declared.reach is not None)
            ignore = (list(ci.reach_ignores(self.declared, bookkeeping.ignored(
                git, self.settings, self.repo, paths, base, member.tip)))
                if reaches else [])
            before = recorded.get(((member.name, member.stage), member.tip))
            if before is not None and before.get("ignored") == ignore:
                described.append(dict(before))
                continue
            reused = False
            reach = None
            reach_error = None
            if reaches:
                self.at_commit(member.tip)
                reached = ci.run_reach(self.declared, cwd=self.place, base=base,
                                       ignore=ignore)
                reach, reach_error, ignore = (reached.packages, reached.error,
                                              list(reached.ignored))
            described.append({"key": [member.name, member.stage], "tip": member.tip,
                              "merge_base": base, "paths": paths, "reach": reach,
                              "reach_error": reach_error, "ignored": ignore})
        if reused:
            return dict(found.get("evidence") or {})
        read = _newest(batch.runs, READ) or {}
        workflows = list(read.get("workflows") or [])
        record = failing.evidence(failures, git.tracked_paths(str(batch.candidate)),
                                  workflows, described)
        self.run_event(batch, EVIDENCE, evidence=record)
        return record

    def rerun_over(self, runs: list[dict], rerun: dict, *, batch: str | None = None,
                   head: str | None = None) -> bool:
        """Whether the rerun `rerun` has been read past: it reran nothing, it was
        refused, a read after it found the run going again, that run's later
        cancellation finished, an untried job was rerun after it, or `ABSENT_S`
        passed."""
        if not rerun.get("runs") or rerun.get("code") not in (None, 0):
            return True
        after = runs[next(index for index, one in enumerate(runs) if one is rerun) + 1:]
        if any(one.get("kind") == READ and one.get("reading") == ci.PENDING
               for one in after):
            return True
        if _newest(after, RERUN, why=UNTRIED_WHY) is not None:
            return True
        if any(one.get("state") == "done"
               for one in self.read_cancel_records(batch=batch, head=head)):
            return True
        return self.clock() - float(rerun.get("at_s") or 0) >= ABSENT_S

    def rerun_cancelled_jobs(self, runs: list[dict], rerun: dict,
                             read: queue_ci.Read, *, commit: str,
                             batch: queue_file.Batch | None = None,
                             head: str | None = None) -> bool:
        """Rerun cancelled jobs carried through a failed-jobs rerun; whether to wait.

        The first latest-attempt job list whose ids differ from the pre-rerun list is
        the failed-jobs rerun. A cancelled job with its old start time was carried
        instead of rerun, so its run and name are fixed in that check. Its job id is
        read from the latest attempt before each job-specific rerun, which is asked one
        at a time, only while no run is going.
        """
        before = list(rerun.get("before_jobs") or [])
        cancelled = [one for one in before if one.get("conclusion") == ci.CANCELLED]
        if not cancelled or rerun.get("code") not in (None, 0):
            return False
        start = next(index for index, one in enumerate(runs) if one is rerun) + 1
        records = [one for one in runs[start:]
                   if one.get("kind") == RERUN_CANCELLED]

        rerun_runs = tuple(str(one) for one in rerun.get("runs") or ())
        try:
            latest = self.ci.latest_jobs(self.place, commit, rerun_runs)
        except ci.KeyringLocked:
            raise
        except ci.ReadFailed as exc:
            what = (f"batch {batch.id}" if batch is not None
                    else f"the target at {str(head)[:12]}")
            self.say(f"lander of {self.repo}: {what}: the rerun's jobs could not be "
                     f"read: {exc}")
            return True

        checked = next((one for one in records if one.get("state") == "checked"), None)
        if checked is None:
            old_ids = {str(one.get("run")): {
                str(job.get("job")) for job in before
                if str(job.get("run")) == str(one.get("run"))
            } for one in before}
            changed_runs = {
                str(one.get("run")) for one in latest
                if str(one.get("job")) not in old_ids.get(str(one.get("run")), set())
            }
            cancelled_runs = {str(one.get("run")) for one in cancelled}
            if not cancelled_runs <= changed_runs:
                return True
            by_name = {(str(one.get("run")), str(one.get("name"))): one
                       for one in latest}
            carried = []
            for old in cancelled:
                current = by_name.get((str(old.get("run")), str(old.get("name"))))
                if (current is not None
                        and current.get("conclusion") == ci.CANCELLED
                        and old.get("started_at") is not None
                        and current.get("started_at") == old.get("started_at")):
                    carried.append(current)
            fields = {"state": "checked", "jobs": carried}
            if batch is not None:
                self.run_event(batch, RERUN_CANCELLED, **fields)
                runs = batch.runs
            else:
                queue_file.append(self.repo, {
                    "event": queue_file.RUN, "head": head,
                    "kind": RERUN_CANCELLED, **fields}, self.env)
                runs = [one for one in queue_file.read(self.repo, self.env).head_runs
                        if one.get("head") == head]
            if not carried:
                return False
            checked = next(one for one in reversed(runs)
                           if one.get("kind") == RERUN_CANCELLED
                           and one.get("state") == "checked")
            records = [one for one in runs[start:]
                       if one.get("kind") == RERUN_CANCELLED]

        carried = list(checked.get("jobs") or [])
        asked = {(str(one.get("run")), str(one.get("name"))) for one in records
                 if one.get("state") == "asked" and one.get("code") == 0}
        previous = next((one for one in reversed(records)
                         if one.get("state") == "asked" and one.get("code") == 0), None)
        if previous is not None:
            before_ids = {str(one) for one in previous.get("before_job_ids") or ()}
            previous_run = str(previous.get("run"))
            if not any(str(one.get("run")) == previous_run
                       and str(one.get("job")) not in before_ids for one in latest):
                return True
        due = next((one for one in carried
                    if (str(one.get("run")), str(one.get("name"))) not in asked), None)
        if due is None:
            return False
        if read.going:
            return True
        due_key = (str(due.get("run")), str(due.get("name")))
        current = next((one for one in latest
                        if (str(one.get("run")), str(one.get("name"))) == due_key), None)
        if current is None:
            return True
        said = self.ci.rerun_job(
            self.place, str(current.get("run")), str(current.get("job")),
            timeout_s=self.remote_bound())
        state = "asked" if said.code == 0 else "refused"
        fields = {"state": state, "run": str(current.get("run")),
                  "job": str(current.get("job")), "name": str(current.get("name")),
                  "before_job_ids": [str(one.get("job")) for one in latest
                                     if str(one.get("run")) == str(current.get("run"))],
                  "code": said.code, "said": said.said}
        if batch is not None:
            self.run_event(batch, RERUN_CANCELLED, **fields)
            what = f"batch {batch.id}"
        else:
            queue_file.append(self.repo, {
                "event": queue_file.RUN, "head": head,
                "kind": RERUN_CANCELLED, **fields}, self.env)
            what = f"the target at {str(head)[:12]}"
        if said.code == 0:
            self.say(f"lander of {self.repo}: {what}: rerunning cancelled job "
                     f"{due.get('name')} by job")
        else:
            self.say(f"lander of {self.repo}: {what}: rerun of cancelled job "
                     f"{due.get('name')} failed: {said.said}")
        return True

    def rerun_untried_jobs(self, runs: list[dict], rerun: dict, read: queue_ci.Read, *,
                           commit: str, batch: queue_file.Batch | None = None,
                           head: str | None = None, local_red: bool = False) -> bool:
        """Rerun a red job that has not had its try, alone; whether to wait.

        Called once a red read is past its one rerun `rerun`. A job ended cancelled
        has given no verdict, so a gating job (picked as `queue_ci.QueueCi.failures`
        picks them) that is red now and ended cancelled in its attempt before is rerun
        by job (`queue_ci.QueueCi.rerun_job`), one at a time and only while no run
        goes, at most `UNTRIED_RERUNS_MAX` times. Each ask is a `rerun` record with
        `why` `UNTRIED_WHY` naming the job's attempt it follows, so its next attempt is
        told by its start time; until that shows, for `ABSENT_S` at most, the lander
        waits. Nothing is rerun, and the red path goes on, when any red gating job
        failed in its attempt before, has no attempt before it, has had its reruns or
        has had `UNTRIED_REFUSALS_MAX` asks refused; and when `ci.local` is red, the one
        rerun was refused or the failures are listed already. A refused ask is asked
        again on the next pass; a failed read of the jobs waits for it.
        """
        if local_red or read.word not in (ci.RED, queue_ci.CANCELLED):
            return False
        if not rerun.get("runs") or rerun.get("code") not in (None, 0):
            return False
        before = {(str(one.get("run")), str(one.get("name"))): one
                  for one in rerun.get("before_jobs") or ()}
        if not any(one.get("conclusion") == ci.CANCELLED for one in before.values()):
            return False
        after = runs[next(index for index, one in enumerate(runs) if one is rerun) + 1:]
        if any(one.get("kind") == FAILURES for one in after):
            return False
        records = [one for one in after
                   if one.get("kind") == RERUN and one.get("why") == UNTRIED_WHY]
        what = (f"batch {batch.id}" if batch is not None
                else f"the target at {str(head)[:12]}")
        try:
            latest = self.ci.latest_jobs(
                self.place, commit, tuple(str(one) for one in rerun.get("runs") or ()))
        except ci.KeyringLocked:
            raise
        except ci.ReadFailed as exc:
            self.say(f"lander of {self.repo}: {what}: its jobs could not be read for an "
                     f"untried job's rerun: {exc}")
            return True
        asked = [one for one in records if one.get("state") == "asked"]
        if asked:
            newest = asked[-1]
            now_job = next((one for one in latest
                            if str(one.get("run")) == str(newest.get("run"))
                            and str(one.get("name")) == str(newest.get("name"))), None)
            if now_job is None or now_job.get("started_at") == newest.get("started_at"):
                if self.clock() - float(newest.get("at_s") or 0) < ABSENT_S:
                    return True
                self.say(f"lander of {self.repo}: {what}: the rerun of untried job "
                         f"{newest.get('name')} showed no new attempt in "
                         f"{int(ABSENT_S)} s: the run is read red")
                return False
        names = None
        if read.workflows and all("jobs" in one for one in read.workflows):
            names = {str(job.get("name")) for one in read.workflows for job in one["jobs"]}
        due = None
        for job in latest:
            key = (str(job.get("run")), str(job.get("name")))
            if ((names is not None and key[1] not in names)
                    or job.get("status") != "completed"
                    or job.get("conclusion") in ("success", "skipped", "neutral")):
                continue
            mine = [one for one in records
                    if (str(one.get("run")), str(one.get("name"))) == key]
            tries = [one for one in mine if one.get("state") == "asked"]
            refusals = [one for one in mine if one.get("state") == "refused"]
            if (len(tries) >= UNTRIED_RERUNS_MAX
                    or len(refusals) >= UNTRIED_REFUSALS_MAX):
                return False
            first = before.get(key)
            if tries:
                earlier = tries[-1].get("conclusion")
            elif first is None or first.get("started_at") == job.get("started_at"):
                return False
            else:
                earlier = first.get("conclusion")
            if earlier != ci.CANCELLED:
                return False
            due = due or job
        if due is None:
            return False
        if read.going:
            return True
        said = self.ci.rerun_job(self.place, str(due.get("run")), str(due.get("job")),
                                 timeout_s=self.remote_bound())
        state = "asked" if said.code == 0 else "refused"
        fields = {"why": UNTRIED_WHY, "state": state, "runs": [str(due.get("run"))],
                  "run": str(due.get("run")), "job": str(due.get("job")),
                  "name": str(due.get("name")), "started_at": due.get("started_at"),
                  "conclusion": due.get("conclusion"), "at_s": self.clock(),
                  "code": said.code, "said": said.said}
        if batch is not None:
            self.run_event(batch, RERUN, **fields)
        else:
            queue_file.append(self.repo, {"event": queue_file.RUN, "head": head,
                                          "kind": RERUN, **fields}, self.env)
        if said.code == 0:
            count = 1 + sum(1 for one in asked
                            if str(one.get("run")) == fields["run"]
                            and str(one.get("name")) == fields["name"])
            self.say(f"lander of {self.repo}: {what}: rerunning job {fields['name']} by "
                     f"job, {count} of {UNTRIED_RERUNS_MAX}: it ended cancelled in its "
                     "attempt before, so it has not had its try")
        else:
            self.say(f"lander of {self.repo}: {what}: rerun of untried job "
                     f"{fields['name']} failed: {said.said}")
        return True

    def target_failures(self, batch: queue_file.Batch, *, local: bool,
                        push: bool) -> tuple[list[dict] | None, bool, bool]:
        """The target's failures at the batch's `M`: those of its full run there
        (`head_state`, which, with `push`, pushes `M` when it has no run), and, with
        `local`, `local` when `ci.local` fails at `M`. The failures (None until the
        full run is known), whether the local check at `M` is still owed (started beside
        the pass, `start_local_check`, when none is on record: the pass that reads its
        result goes on), and whether this pass's read of `M` found its full run still
        going."""
        head = batch.main
        known, going = self.head_state(head, push=push)
        if known is None:
            return None, False, going
        own = list(known.get("failures") or [])
        if local:
            ran = _newest([one for one in queue_file.read(self.repo, self.env).head_runs
                           if one.get("head") == head], LOCAL)
            if ran is None:
                self.start_local_check(batch, head, head=True)
                return None, True, False
            if ran.get("exit_code") != 0:
                own.append({"job": LOCAL_JOB, "test": None})
        return own, False, False

    def waits_for(self, target: str, head: str) -> str:
        """What a red batch whose `M` is `head` waits on, naming `M` as given up when
        the lander pushes it no more."""
        said = f"the full run of {target} at {head[:12]}"
        runs = [one for one in queue_file.read(self.repo, self.env).head_runs
                if one.get("head") == head]
        if _given_up(runs):
            said += (", which the lander gave up on: a run there pushed by hand is "
                     "read, and the batch goes on")
        return said

    # -- the target's full runs ---------------------------------------------------------

    def read_head(self, head: str, *, push: bool = False) -> dict | None:
        """The target's full run at `head` as read: its `green` or `red` event, read once
        green, or once every gate has ended and, when red, after unfinished runs are
        cancelled and one rerun of its failed jobs, and of each job owed its try
        (`rerun_untried_jobs`). None until then. Only the full run's
        workflows are read (`read_full`), so
        a candidate's scoped run at the same commit never stands in for it, while a
        candidate's run of the full workflows there is that run. A head given up is
        still read, with no push, so a run pushed there by hand is read like any other.
        A head that shows no run is pushed for one only by `no_run`'s rules: with `push`
        when it was never pushed, and as an owed head."""
        return self.head_state(head, push=push)[0]

    def head_state(self, head: str, *, push: bool = False) -> tuple[dict | None, bool]:
        """`read_head`'s reading of `head`, and whether its full run still goes: read
        pending, or red and not yet read past its one rerun, which a push to the same
        ref would cancel. While the critical hold puts off runs at `head`
        (`head_put_off`), it is read with no move, cancel, rerun or push: a pending or
        green reading is recorded as any is, and any other is left with nothing written,
        its run still going only while one there is unfinished."""
        queue = queue_file.read(self.repo, self.env)
        known = queue.main_at(head)
        if known is not None:
            return known, False
        runs = [one for one in queue.head_runs if one.get("head") == head]
        read = self.ci.read_full(self.place, head)
        if read.going and read.word == ci.ABSENT:
            read = dataclasses.replace(read, word=ci.PENDING)
        if self.head_put_off(head):
            return self.head_state_put_off(head, runs, read)
        last = _newest(runs, READ)
        if _read_differs(last, read):
            runs.append(queue_file.append(self.repo, {
                "event": queue_file.RUN, "head": head, "kind": READ,
                "reading": read.word, "runs": list(read.runs), "at_s": self.clock(),
                **_running(read)}, self.env))
            self.say_running(f"{self.target_name() or 'the target'}'s full run at "
                             f"{head[:12]}", last, read)
        if read.going and read.word in (ci.RED, queue_ci.CANCELLED):
            return None, True
        rerun = _newest(runs, RERUN, why=None)
        if (rerun is not None and self.rerun_cancelled_jobs(
                runs, rerun, read, commit=head, head=head)):
            return None, True
        if read.word == ci.GREEN:
            return self.main_read(queue_file.GREEN, head, read, []), False
        if read.word in (ci.RED, queue_ci.CANCELLED):
            if rerun is None:
                try:
                    before_jobs = self.ci.latest_jobs(self.place, head, read.runs)
                except ci.KeyringLocked:
                    raise
                except ci.ReadFailed as exc:
                    self.say(f"lander of {self.repo}: the target at {head[:12]}: its "
                             f"jobs could not be read before the rerun: {exc}")
                    return None, True
                said = self.ci.rerun(self.place, read.runs, failed=True,
                                     timeout_s=self.remote_bound())
                queue_file.append(self.repo, {
                    "event": queue_file.RUN, "head": head, "kind": RERUN,
                    "runs": list(read.runs), "at_s": self.clock(), "code": said.code,
                    "said": said.said, "before_jobs": before_jobs}, self.env)
                return None, True
            if not self.rerun_over(runs, rerun, head=head):
                return None, True
            if self.rerun_untried_jobs(runs, rerun, read, commit=head, head=head):
                return None, True
            return self.main_read(queue_file.RED, head, read,
                                  self.ci.failures(self.place, head, read,
                                                   timeout_s=self.remote_bound())), False
        if read.word == ci.ABSENT:
            self.no_run(head, runs, push=push)
        return None, read.word == ci.PENDING

    def head_state_put_off(self, head: str, runs: list[dict], read: queue_ci.Read
                           ) -> tuple[dict | None, bool]:
        """`head_state` for a head whose runs the critical hold puts off."""
        if read.word not in (ci.GREEN, ci.PENDING):
            return None, bool(read.going)
        last = _newest(runs, READ)
        if _read_differs(last, read):
            queue_file.append(self.repo, {
                "event": queue_file.RUN, "head": head, "kind": READ,
                "reading": read.word, "runs": list(read.runs), "at_s": self.clock(),
                **_running(read)}, self.env)
            self.say_running(f"{self.target_name() or 'the target'}'s full run at "
                             f"{head[:12]}", last, read)
        if read.word == ci.GREEN:
            return self.main_read(queue_file.GREEN, head, read, []), False
        return None, True

    def no_run(self, head: str, runs: list[dict], *, push: bool) -> None:
        """What a head whose full run shows none gets. A head given up after its pushes
        (or with no ref) is not pushed again. One never pushed, or
        given up quietly, is pushed only with `push`, by a red batch that needs it. An
        owed head (`owed_heads`) waits `ABSENT_S` after its push; then it is pushed
        again once while its run is still wanted (`needed`), else given up quietly
        (`UNNEEDED_WHY`, no notice); after a second push it is given up and the
        director told. Nothing at all while the critical hold puts off runs at `head`
        (`head_put_off`)."""
        if self.head_put_off(head):
            return
        given_up = _newest(runs, GAVE_UP)
        if _given_up(runs):
            return
        since = runs
        if given_up is not None:
            since = runs[next(at for at, one in enumerate(runs) if one is given_up) + 1:]
        pushes = [one for one in since if one.get("kind") == PUSHED]
        if not pushes:
            if push:
                self.push_head(head, runs)
            return
        if self.clock() - float(pushes[-1].get("pushed_s") or 0) < ABSENT_S:
            return
        target = self.target_name()
        if target is None:
            return
        if len(pushes) >= 2:
            ref = pushes[-1].get("ref")
            queue_file.append(self.repo, {"event": queue_file.RUN, "head": head,
                                          "kind": GAVE_UP, "ref": ref}, self.env)
            self.tell_director("main run", f"gave up:{head}",
                               self.gave_up_words(head, target, pushes[-1]))
            return
        if push or self.needed(head):
            self.push_head(head, runs)
            return
        queue_file.append(self.repo, {"event": queue_file.RUN, "head": head,
                                      "kind": GAVE_UP, "why": UNNEEDED_WHY}, self.env)
        self.say(f"lander of {self.repo}: {head[:12]}'s push showed no run and no batch "
                 "needs it: no longer waited for")

    def gave_up_words(self, head: str, target: str, pushed: dict) -> str:
        """The director's notice for `head`, given up after two pushes whose newest is
        `pushed`. A refused push is quoted; a push by hand is named only while the
        target is still at `head`, since the ref takes no other commit."""
        ref = pushed.get("ref")
        if not _refused(pushed):
            return (f"{target}'s full run at {head[:12]} never started: {ref} was pushed "
                    f"twice and no run showed {int(ABSENT_S)} s after either push. The "
                    f"lander pushes it no more but still reads that commit: push "
                    f"{head[:12]} to {ref} by hand and the lander reads that run, and a "
                    "red batch waiting on it goes on.")
        said = (f"{target}'s full run at {head[:12]} never started: {ref} refused the "
                f"push ({_first_line(pushed.get('said'))}). The lander pushes it no more "
                "but still reads that commit")
        if QueueGit(self.root).branch(target) == head:
            return (said + f": once what refused it is cleared, push {head[:12]} to "
                    f"{ref} by hand and the lander reads that run, and a red batch "
                    "waiting on it goes on.")
        return said + f"; {target} has moved past it."

    def needed(self, head: str) -> bool:
        """Whether the target's full run at `head` is still wanted: main is known red,
        so the run may end the spell; a running red batch's `M` is `head` and its
        failures are listed (it stayed red after its rerun); or a running batch's
        comparison is `head`, the base a source group requested when built; or a
        focused retest found a test failing twice there."""
        queue = queue_file.read(self.repo, self.env)
        if not _main_red(queue) and not any(
                (one.main == head and _newest(one.runs, FAILURES) is not None)
                or one.comparison == head for one in queue.running_batches()) \
                and not self.retest_failed_head(head, queue=queue):
            return False
        return True

    def retest_failed_head(self, head: str, *, queue: queue_file.Queue | None = None
                           ) -> bool:
        """Whether a focused retest found a test failing twice at main at ``head``."""
        queue = queue_file.read(self.repo, self.env) if queue is None else queue
        return queue.main_at(head) is None and head in _retest_failed_heads(queue)

    def push_head(self, head: str, runs: list[dict]) -> None:
        """Push `head` to the target's `ci` ref, forced: the one way any caller pushes
        a head. Nothing is pushed while an older owed head's run still goes
        (`head_state`), since a newer push to the ref would cancel it; one with no run
        going does not hold it up. With no ref to push to, give `head` up once it has
        read absent for `ABSENT_S`. A push owed to a focused retest records why. Nothing
        is pushed while the critical hold puts off runs at `head` (`head_put_off`)."""
        if self.head_put_off(head):
            return
        target = self.target_name()
        if target is None:
            return
        if self.ref_template is None:
            self.give_up_unpushed(head, target, runs)
            return
        owed = owed_heads(queue_file.read(self.repo, self.env))
        older = owed[:owed.index(head)] if head in owed else owed
        if any(self.head_state(one)[1] for one in older):
            return
        if self.short:
            return
        ref = ci.ref_for(self.ref_template, target)
        pushed = self.ci.push(self.place, head, ref)
        why = "retest found failures at main" if self.retest_failed_head(head) else None
        queue_file.append(self.repo, {"event": queue_file.RUN, "head": head,
                                      "kind": PUSHED, "ref": ref, "pushed_s": self.clock(),
                                      "code": pushed.code, "said": pushed.said,
                                      **({} if why is None else {"why": why})}, self.env)
        self.say(f"lander of {self.repo}: pushed {head[:12]} to {ref}"
                 + ("" if pushed.code == 0 else f", refused: {pushed.said}"))

    def give_up_unpushed(self, head: str, target: str, runs: list[dict]) -> None:
        """Give up `head`, which the `ci` setting names no ref to push it to, once its
        read has said `absent` for `ABSENT_S`, and tell the director once."""
        last = _newest(runs, READ)
        reading = None if last is None else last.get("reading")
        if reading != ci.ABSENT \
                or self.clock() - float(last.get("at_s") or 0) < ABSENT_S:
            return
        queue_file.append(self.repo, {"event": queue_file.RUN, "head": head,
                                      "kind": GAVE_UP, "why": NO_REF_WHY,
                                      "reading": reading}, self.env)
        what = (f"never showed: no run of its full workflows was there {int(ABSENT_S)} s "
                "after it was first read")
        self.tell_director(
            "main run", f"gave up:{head}",
            f"{target}'s full run at {head[:12]} {what}, and {self.repo}'s ci setting "
            "names no ref the lander could push it to. The lander stopped waiting for it "
            "but still reads that commit: run the full workflows there by hand and the "
            "lander reads that run, and a red batch waiting on it goes on.")

    def target_name(self) -> str | None:
        """The target the queue lands on: the newest batch's. None, for this pass, when
        that batch recorded none and a member's round lock is busy."""
        for batch in reversed(queue_file.read(self.repo, self.env).batches):
            try:
                target = self.batch_target(batch)
            except _MemberWait:
                return None
            if target:
                return target
        return None

    def main_afterwards(self) -> None:
        """Read the target's full runs at the pass's end: each owed head
        (`owed_heads`), oldest first, by the rules every read of a head follows
        (`head_state`), then the target's head, so a full run that exists there
        (pushed by hand, or a candidate's run of the full workflows) is read and starts
        or ends a red spell. A focused retest's newest head is also pushed when it found
        a test failing twice there. Otherwise the target head is pushed only while main
        is known red and it is a landing never pushed (`after_landing`), so the fix's
        landing gets a run whose green read ends the spell."""
        if self.ci is None:
            return
        target = self.target_name()
        if target is None:
            return
        head = QueueGit(self.root).branch(target)
        for one in owed_heads(queue_file.read(self.repo, self.env)):
            if one != head:
                self.read_said(target, one)
        queue = queue_file.read(self.repo, self.env)
        failed = _retest_failed_heads(queue)
        retested = next((one.main for one in reversed(queue.batches)
                         if one.main in failed and queue.main_at(one.main) is None), None)
        if retested is not None and retested not in owed_heads(queue):
            self.read_said(target, retested, push=True)
        if head is not None:
            self.read_said(target, head, push=self.after_landing(head))

    def read_said(self, target: str, head: str, *, push: bool = False) -> None:
        """Read the target's full run at `head` (`read_head`); a read that fails is
        said, and tried again at the next pass."""
        try:
            self.read_head(head, push=push)
        except ci.KeyringLocked:
            self.wait_for_keyring()
        except ci.ReadFailed as exc:
            self.say(f"lander of {self.repo}: {target}'s run at {head[:12]} can't be "
                     f"read: {exc}")

    def after_landing(self, head: str) -> bool:
        """Whether the target's head `head` is pushed for a full run at the pass's end:
        main is known red (the newest `green` or `red` event is `red`), `head` is a
        landing of the queue, the `ci` setting names a ref, and `head` has no full run
        read and was never pushed nor given up. While a run the lander pushed still
        goes, the push helper waits; a newer landing meanwhile is pushed in its place."""
        queue = queue_file.read(self.repo, self.env)
        if self.ref_template is None or not _main_red(queue) \
                or queue.main_at(head) is not None:
            return False
        if any(one.get("head") == head and one.get("kind") in (PUSHED, GAVE_UP)
               for one in queue.head_runs):
            return False
        return any(one.get("event") == queue_file.LANDED and one.get("landing") == head
                   for one in queue.events)

    def main_read(self, kind: str, head: str, read: queue_ci.Read,
                  failures: list[dict]) -> dict:
        """Record the target's full run at `head` as read, `green` or `red`, with the
        landings it covers and, for red, its spell: where it started (`since`), its owner
        and the build that owns it; and tell who section 6.5 names."""
        queue = queue_file.read(self.repo, self.env)
        before = queue.mains[-1] if queue.mains else None
        covers = self.covers(queue, head)
        fields: dict = {"event": kind, "head": head, "run": list(read.runs),
                        "covers": covers,
                        "workflows": [dict(one) for one in read.workflows]}
        if kind == queue_file.RED:
            fields["failures"] = failures
            if before is not None and before.get("event") == queue_file.RED:
                fields.update({"since": before.get("since") or before.get("head"),
                               "owner": before.get("owner"),
                               "owning": before.get("owning")})
            else:
                owner, owning = self.owner_of(covers)
                fields.update({"since": head, "owner": owner, "owning": owning,
                               "starts": True})
        event = queue_file.append(self.repo, fields, self.env)
        self.tell_main(event, before)
        return event

    def covers(self, queue: queue_file.Queue, head: str) -> list[dict]:
        """The landings since the head of the full run read before: each member landed
        at a commit `head` has and that head has not, in the order they landed."""
        git = QueueGit(self.root)
        before = next((one.get("head") for one in reversed(queue.mains)
                       if one.get("head") != head and git.present([str(one.get("head"))])
                       and git.is_ancestor(str(one.get("head")), head)), None)
        found = []
        for event in queue.events:
            landing = event.get("landing")
            if event.get("event") != queue_file.LANDED or not landing \
                    or not git.present([landing]) or not git.is_ancestor(landing, head):
                continue
            if before is not None and git.is_ancestor(landing, before):
                continue
            extra = {"landing": landing}
            if event.get("carried"):
                extra["carried"] = event["carried"]
            found.append({"round": event.get("round"), "stage": event.get("stage"),
                          **extra})
        return found

    def owner_of(self, covers: list[dict]) -> tuple[str | None, list | None]:
        """Main's owner for a spell that starts at a run covering `covers`: the lead of
        the earliest covered landing whose round has a lead recorded; None when none has
        (only hand commits, or no lead anywhere), and the director is told instead."""
        for one in covers:
            _builder, lead = self.people(str(one["round"]), str(one["stage"]))
            if lead is not None:
                return lead, [one["round"], one["stage"]]
        return None, None

    def tell_main(self, event: dict, before: dict | None) -> None:
        """Tell what a full run on the target means: a spell's start to every covered
        lead and its owner (or the director), naming every landing the run covers and
        its lead, since with sparse reads the owner is only the likely one; a red run
        that differs from the one before to the owner; a green one after red to the
        owner, the spell over, and to the director as `director_notice` says it of green."""
        head = str(event["head"])
        if event["event"] == queue_file.GREEN:
            if before is not None and before.get("event") == queue_file.RED:
                self.reach_owner(before, GREEN_ABOUT, f"green:{head}",
                                 f"main is green again at {head[:12]}, run "
                                 f"{_runs(event)}: the red spell since "
                                 f"{str(before.get('since'))[:12]} is over.")
            return
        failures = event.get("failures") or []
        intro = f"main is red at {head[:12]}, run {_runs(event)}, after its one rerun: "
        said = intro + (failing.said(failures) or "no failure listed") + "."
        runs = telling.preview(event.get("run") or [], str) or "unknown"
        summary = (f"main is red at {head[:12]}, run {runs}, after its one rerun: "
                   f"{failure_preview(failures)}.")
        owner = event.get("owner")
        if event.get("starts"):
            owns = (f"{owner} likely owns the fix, as the lead of the earliest landing "
                    f"it covers ({' '.join(event.get('owning') or [])}); if another "
                    "landing it covers broke main, hand the fix to its lead" if owner else
                    "no landing with a lead owns the fix, so the director gives it to a lead")
            covers = self.cover_phrases(event)
            covered = self.cover_words(covers)
            cover_summary = self.cover_words(covers, short=True)
            told_leads = {owner}
            for one in event.get("covers") or []:
                _builder, lead = self.people(str(one["round"]), str(one["stage"]))
                if lead is not None and lead not in told_leads:
                    told_leads.add(lead)
                    landing = (f" It covers your landing of {one['round']} "
                               f"{one['stage']} at {str(one['landing'])[:12]}. ")
                    self.teller.tell_many(
                        [lead], "red", f"red:{head}:{lead}",
                        f"{said}{landing}{covered} {owns}.{self.red_fix()}",
                        summary=f"{summary}{landing}{cover_summary} {owns}.{self.red_fix()}")
            keeps_landing = " The queue keeps landing builds that add no new failure meanwhile."
            self.reach_owner(
                event, "red", f"red:{head}",
                f"{said} {covered} {owns}.{self.red_fix()}{keeps_landing}",
                summary=f"{summary} {cover_summary} {owns}.{self.red_fix()}{keeps_landing}")
            return
        if sorted(map(str, event.get("failures") or [])) != sorted(
                map(str, (before or {}).get("failures") or [])):
            changed = (" Its failures differ from the run before. The red spell since "
                       f"{str(event.get('since'))[:12]} is still yours.")
            self.reach_owner(event, "red", f"red:{head}", said + changed,
                             summary=summary + changed)

    def reach_owner(self, red: dict, about: str, key: str, text: str, *,
                    summary: str | None = None) -> None:
        """Send `text` to the owner of the spell `red` names, and, when comms reads no
        running session for the owner (`offline`, comms not reached, included) or no
        owner is recorded, the director's notice. Both records name the spell (`spell`,
        its red run's head, and `spell_key`), so each try of either reads the owner's
        state again (`reread_owner`). A notice `about` green tells the director that the
        spell is over and nothing is owed."""
        owner = red.get("owner")
        state = self.identity(owner) if owner else "no owner"
        if owner:
            self.teller.tell_many([str(owner)], about, key, text, summary=summary, owner_state=state,
                                  spell_owner=owner, spell=red.get("head"), spell_key=key)
        self.tell_no_session(red, key, text, owner, state, summary=summary,
                             green=about == GREEN_ABOUT)

    def tell_no_session(self, red: dict, key: str, text: str, owner: str | None,
                        state: str, *, summary: str | None = None,
                        green: bool = False) -> None:
        """The director's notice of the spell `red` names, once, when `state`, the
        owner's as comms reads it, is no running session; with `green`, of its end."""
        if state == HELD or self.teller.comms is None:
            return
        director = self.director()
        self.teller.tell_many(
            [director] if director else [], "director", f"{key}:director",
            self.director_notice(red, text, owner, state, green=green),
            summary=(self.director_notice(red, summary, owner, state, short=True,
                                          green=green)
                     if summary is not None else None),
            why_nobody="no director set", spell_owner=owner, owner_state=state,
            spell_director=director,
            director_state=self.identity(director) if director else None,
            spell=red.get("head"), spell_key=key)

    def reread_owner(self, record, fields: dict) -> str | None:
        """Before a red spell's notice is tried again, read its owner's state again: an
        owner with no running session now gets the director told, once; a director's
        notice whose owner has one now is no longer owed, and that is why."""
        head = fields.get("spell")
        if head is None:
            return None
        to_director = fields.get("about") == "director"
        owner = fields.get("spell_owner")
        if not owner:
            return None
        state = self.identity(str(owner))
        fields["owner_state"] = state
        if to_director:
            director = fields.get("spell_director")
            fields["director_state"] = self.identity(str(director)) if director else None
            return f"{owner} has a running session now" if state == HELD else None
        red = queue_file.read(self.repo, self.env).main_at(str(head))
        if red is not None:
            text = str(getattr(record, "text", ""))
            path = fields.get("notice_file")
            if path:
                summary = text.rpartition("\n")[0] or text
                try:
                    text = Path(path).read_text(encoding="utf-8").rstrip("\n")
                except OSError:
                    pass
            else:
                summary = None
            self.tell_no_session(red, str(fields.get("spell_key")), text, str(owner), state,
                                 summary=summary, green=fields.get("about") == GREEN_ABOUT)
        return None

    def identity(self, name: str) -> str:
        """What comms reads of `name`: one of its identity states, or `error` when the
        read raised, which reads as no running session."""
        try:
            return str(self.teller.comms.identity_state(name).state)
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001  (a read that raises reads as no session)
            return "error"

    def cover_phrases(self, red: dict) -> list[str]:
        """Each landing this full run covers, with carried landings first."""
        covers = red.get("covers") or []
        ordered = ([one for one in covers if one.get("carried")]
                   + [one for one in covers if not one.get("carried")])
        return [self.cover_phrase(one) for one in ordered]

    @staticmethod
    def cover_words(phrases: list[str], *, short: bool = False) -> str:
        """The landings a full run covers, in full or with a count after the first few."""
        if not phrases:
            return "The run covers no landing of the queue: only commits made by hand."
        names = telling.preview(phrases, str, separator="; ") if short else "; ".join(phrases)
        return f"The run covers: {names}."

    def cover_phrase(self, one: dict) -> str:
        """One landing in a red spell's notice: a carried one names the head and the
        check that decided it, and either names its lead."""
        _builder, lead = self.people(str(one["round"]), str(one["stage"]))
        lead = lead or "none"
        carried = one.get("carried")
        phrase = (
            f"{one['round']} {one['stage']} at {str(one['landing'])[:12]} (lead "
            f"{lead})")
        if not carried:
            return phrase
        check = self.carry_of(carried.get("commit")).get("check") or {}
        onto = str(carried.get("onto") or "")[:12]
        detail = f"carried onto {onto}, {_check_words(check)}, "
        return phrase.replace("(lead ", f"({detail}lead ", 1)

    def director_notice(self, red: dict, text: str, owner: str | None, state: str, *,
                        short: bool = False, green: bool = False) -> str:
        """The director's notice about a red main whose owner has no running session.
        With `green`, the notice that main is green and the spell `red` began is over:
        it says nothing is owed, and asks for no launch and no fix."""
        lines = [f"For the director of {self.repo}: {text}"]
        if green:
            lines.append("Nothing is owed: no fix to give and no lead to bring back.")
            return " ".join(lines)
        if not red.get("starts"):
            lines.append(self.cover_words(self.cover_phrases(red), short=short))
        if owner and state == telling.OFFLINE:
            lines.append(f"{owner} likely owns the fix, and comms could not be reached to read "
                         "whether that name has a running session.")
        elif owner:
            lines.append(f"{owner} likely owns the fix, and comms reads no running session for "
                         f"that name ({state}).")
            lines.append(f"Bring {owner} back (moxi launcher sessions lists its launches; "
                         "moxi launcher resume SESSION_ID --brief-file FILE brings one "
                         "back with this notice as its brief), or give the fix to another "
                         "lead.")
        else:
            lines.append("No landing with a lead owns the fix: give it to a lead.")
        fix = self.red_fix().strip()
        if fix and fix not in text:
            lines.append(fix)
        lines.append("The queue keeps landing builds that add no new failure.")
        return " ".join(lines)

    def red_fix(self) -> str:
        """The red target's notices' sentence on its fix (`kind_guards.red_target_fix`),
        with the space before it; empty with no kinds in the settings."""
        fix = kind_guards.red_target_fix(self.settings)
        return "" if fix is None else f" {fix}"

    def regroups_of(self, batch: queue_file.Batch) -> dict:
        """How `end_batch` names the members still in a source group's batch when it ends
        with no fault found in them: as one group with no role (`regroups`), or for a
        survivors group outside a hunt (`_survivors_outside_hunt`) as a survivors group
        again, with its id (`groups`). With no role that one would take no stack and keep
        every build during a carry's check off until it lands; the role changes nothing
        in how the batch built of it is tested or judged. Empty for a batch of no source
        group, whose members wait in their places, and for one no member is still in."""
        if batch.source is None:
            return {}
        queue = queue_file.read(self.repo, self.env)
        group = [[name, stage, tip] for name, stage, tip in batch.members
                 if (one := queue.member(name, stage)) is not None
                 and one.state == queue_file.IN_BATCH and one.batch == batch.id]
        if not group:
            return {}
        if _survivors_outside_hunt(queue, batch.source, batch.role):
            return {"groups": [{"id": batch.group_id or f"{batch.id}:{SURVIVORS}",
                                "role": SURVIVORS, "members": group}]}
        return {"regroups": [group]}

    def restart_groups(self, batch: queue_file.Batch) -> list[dict] | None:
        """Keep a half, each-alone or confirmation role across an end with no verdict."""
        if batch.role not in (CONFIRMATION, EACH_ALONE, HALF):
            return None
        members = self.batch_members(batch)
        if not members:
            return None
        return [{"id": batch.group_id or f"{batch.id}:{batch.role}:restart",
                 "role": batch.role,
                 "members": [[one.name, one.stage, one.tip] for one in members]}]

    def wait(self, reason: str, batch: queue_file.Batch, *, on: str | None = None) -> None:
        """Record that the lander waits on `reason`, once while it lasts."""
        if (queue_file.read(self.repo, self.env).waiting_on or {}).get("reason") != reason:
            queue_file.append(self.repo, {"event": queue_file.WAITING, "reason": reason,
                                          "batch": batch.id,
                                          **({} if on is None else {"on": on})}, self.env)

    # -- carry ---------------------------------------------------------------------------

    def on_target(self, batch: queue_file.Batch, head: str) -> dict | None:
        """When a landing commit is already on `head`, the `land` arguments that resume
        its member finishes: the newest carried merge when that commit is on `head`,
        else the candidate when it is."""
        git = QueueGit(self.root)
        carry = _newest(batch.runs, CARRY)
        if carry is not None and carry.get("carried") is True:
            commit = carry.get("commit")
            if (isinstance(commit, str) and git.present([commit])
                    and git.is_ancestor(commit, head)):
                return {"onto": carry.get("onto"), "commit": commit}
        candidate = batch.candidate
        if (isinstance(candidate, str) and git.present([candidate])
                and git.is_ancestor(candidate, head)):
            return {"commit": candidate}
        return None

    def carry_and_land(self, batch: queue_file.Batch, target: str, head: str) -> None:
        """Carry `batch` onto `head` and land the merge, or land a merge already
        recorded for this head. A carry that already failed ends the batch. A short pass
        carries nothing."""
        if self.short:
            return
        git = QueueGit(self.root)
        carry = _newest(batch.runs, CARRY)
        if carry is not None and carry.get("carried") is False:
            self.end_moved(batch)
            return
        if carry is not None and carry.get("carried") is True:
            commit = carry.get("commit")
            if (carry.get("onto") == head and isinstance(commit, str)
                    and git.present([commit])):
                self.land(batch, target=target, onto=head, commit=commit)
                return
        commit = self.attempt_carry(batch, head)
        if commit is not None:
            self.land(batch, target=target, onto=head, commit=commit)

    def attempt_carry(self, batch: queue_file.Batch, head: str) -> str | None:
        """One carry of `batch` onto `head`: the merge `K` when nothing but bookkeeping
        meets, the merge goes through and its check passes, else None after the batch has
        been ended or left for the next pass."""
        if batch.id in self.carry_held:
            return None
        left = rebuilding.end_leftovers(self.place)
        if left:
            self.say_leftovers(left, "carried")
            return None
        common, why = self.carry_rule(batch, head)
        if common is None:
            self.record_carry(batch, onto=head, base=batch.main, carried=False, why=why)
            self.end_moved(batch)
            return None
        if why is not None:
            self.record_carry(batch, carried=False, why=why, **common)
            self.end_moved(batch)
            return None
        kept = self.kept_merge(batch, head)
        if kept is not None:
            commit, merge_why = str(kept["commit"]), None
            rebuilt = dict(kept.get("rebuilt") or {})
        else:
            commit, merge_why, rebuilt = self.merge_onto(batch, head)
            if commit is None and merge_why is None:
                return None
            if merge_why is None:
                self.run_event(batch, CARRY_MERGE, commit=commit,
                               **({"rebuilt": rebuilt} if rebuilt else {}), **common)
        if rebuilt:
            common["rebuilt"] = rebuilt
        if merge_why is not None:
            self.record_carry(batch, carried=False, why=merge_why, **common)
            self.end_moved(batch)
            return None
        plan, done = self.check_plan(batch, commit, rebuilt=bool(rebuilt))
        if plan is None:
            return self.settle_carry(batch, head, commit, common, *done)
        self.start_carry(batch, _Carrying(batch.id, head, commit, common, plan))
        return None

    def kept_merge(self, batch: queue_file.Batch, onto: str) -> dict | None:
        """The newest `carry merge` of `batch` onto `onto` whose commit git still has:
        its merge, made once and used again while `onto` is where the batch goes, so the
        merge is the same commit after a `carry wait`, a lander that ended, a check line
        that wasn't clear or a carry worktree that wasn't ready. Only its commit and
        `rebuilt` are used again; the path rule is asked anew. None when there is none."""
        kept = _newest(batch.runs, CARRY_MERGE, onto=onto)
        commit = None if kept is None else kept.get("commit")
        if not isinstance(commit, str) or not QueueGit(self.root).present([commit]):
            return None
        return kept

    def carry_rule(self, batch: queue_file.Batch, head: str) -> tuple[dict | None, str | None]:
        """The carry's path rule for `batch` onto `head`: the fields each `carry` record
        of it holds (`onto`, `base`, main's `paths`, the `shared` and `meeting` paths and
        each side's `ignored`), and why the two changes may not be carried past each
        other, None when they may. None and why when the target was rewritten and main's
        change cannot be read."""
        change, rewritten = self.main_change(batch, head)
        if change is None:
            return None, rewritten
        batch_ignored = self.side_ignored(
            QueueGit(self.root).changed_paths(batch.main, str(batch.candidate)),
            batch.main, str(batch.candidate))
        shared, meeting = self.overlap(batch, change["paths"], batch_ignored=batch_ignored,
                                       main_ignored=change["ignored"])
        common = {"onto": head, "base": batch.main, "paths": change["paths"],
                  "shared": shared, "meeting": meeting,
                  "ignored": {"batch": batch_ignored, "main": change["ignored"]}}
        return common, _disjoint_why(shared, meeting)

    def refused_while_running(self, batch: queue_file.Batch, head: str | None) -> bool:
        """End a batch whose CI still runs as `the target moved` when its target moved
        off its base to `head` and the carry's path rule (`carry_rule`) already refuses
        it, so it is built again now and not when its run is green. Only a batch whose
        base is an ancestor of `head` is asked, which leaves out one stacked on a batch
        that has not landed or that landed carried, and only one built of no group (no
        `source`) or of a survivors group outside a hunt (`_survivors_outside_hunt`), so
        a hunt's halves keep their run; one the rule carries, or whose rule git cannot
        read, goes on. The refusal is recorded as a `carry` with `reading` pending.
        Whether the batch ended."""
        if (head is None or head == batch.main or self.declared is None or self.short
                or batch.id in self.carry_held):
            return False
        if batch.source and not _survivors_outside_hunt(
                queue_file.read(self.repo, self.env), batch.source, batch.role):
            return False
        git = QueueGit(self.root)
        try:
            if not (git.present([batch.main]) and git.is_ancestor(batch.main, head)):
                return False
            common, why = self.carry_rule(batch, head)
        except GitError:
            return False
        if common is None or why is None:
            return False
        self.record_carry(batch, carried=False, why=why, reading=ci.PENDING, **common)
        self.say(f"lander of {self.repo}: batch {batch.id}: the target moved to "
                 f"{head[:12]} and its change can't be carried past the batch's ({why}); "
                 "building it again without waiting for its run")
        self.end_moved(batch)
        return True

    def settle_carry(self, batch: queue_file.Batch, head: str, commit: str, common: dict,
                     check: dict, check_why: str | None, machine: str | None) -> str | None:
        """Record how the check of the carry's merge `commit` onto `head` ended: a
        machine's end is a `carry wait` while the batch has fewer than `CARRY_WAITS_MAX`,
        and refuses the carry past them; a refusal ends the batch. The merge when it
        carries, else None."""
        if machine is not None:
            waits = sum(1 for one in batch.runs if one.get("kind") == CARRY_WAIT)
            if waits < CARRY_WAITS_MAX:
                self.run_event(batch, CARRY_WAIT, onto=head, commit=commit, reason=machine,
                               check=check)
                self.say(f"lander of {self.repo}: batch {batch.id}: {machine}; carrying "
                         "it again at the next pass")
                self.waited.add(batch.id)
                return None
            check_why = (f"the check at {commit[:12]} ended for the machine {waits + 1} "
                         f"times: {machine}")
        if check_why is not None:
            self.record_carry(batch, carried=False, why=check_why, commit=commit,
                              check=check, **common)
            self.end_moved(batch)
            return None
        self.record_carry(batch, carried=True, commit=commit, check=check, **common)
        return commit

    # -- a carry's check in the background -----------------------------------------------

    def resolve_carry(self, *, land: bool = True) -> None:
        """The first step of every pass while a carry's check runs here: read its batch,
        the target's head and the check's handle. An ended check is settled
        (`settle_carry`) and a carried merge lands at once, or with `land` false is left
        to the next lander, which lands it from its record; a batch that ended, a target
        off the carry's `onto` or a member gone ends the check, and the batch's own step
        goes on as today. Otherwise the pass is short."""
        held = carrying(self.carry_place)
        if held is None:
            self.sweep_carry()
            return
        if held.handle is None:
            return
        batch = queue_file.read(self.repo, self.env).batch(held.batch)
        if batch is None or batch.ended:
            self.end_carry(held, "its batch ended")
            return
        if not land and held.handle.ended():
            self.read_for_next_lander(held, batch)
            return
        try:
            target = self.batch_target(batch)
        except _MemberWait:
            return
        head = None if target is None else QueueGit(self.root).branch(target)
        if held.handle.ended():
            if not land:  # it ended since the look above
                self.read_for_next_lander(held, batch)
                return
            commit = self.read_ended(held, batch)
            if commit is not None and target is not None:
                self.land(batch, target=target, onto=held.onto, commit=commit)
            return
        if head != held.onto:
            self.end_carry(held, f"the target moved off {held.onto[:12]}")
            return
        gone = self.member_gone(batch)
        if gone is None:
            self.short = True
            return
        if gone:
            self.end_carry(held, "a member left", then=lambda: self.departed(batch))
            return
        self.short = True

    def read_for_next_lander(self, held: _Carrying, batch: queue_file.Batch) -> None:
        """Read and settle the ended check `held` of `batch`, and land nothing: an install
        update waits, and the next lander lands a carried merge from its record."""
        commit = self.read_ended(held, batch)
        if commit is not None:
            self.say(f"lander of {self.repo}: batch {batch.id}: the check at "
                     f"{commit[:12]} passed while an install update waits; the next "
                     "lander lands it")

    def read_ended(self, held: _Carrying, batch: queue_file.Batch) -> str | None:
        """Read and settle the ended check `held` of `batch` (`settle_carry`), then let
        its quiet ticket go. The merge when it carries, else None."""
        _CARRYING.pop(str(self.carry_place), None)
        try:
            _IN_LINE.pop(held.handle.tag, None)
            try:
                ran = held.handle.result()
            except ci.KeyringLocked:
                self.record_carry_end(held, gh_auth.LOCKED)
                self.wait_for_keyring()
                return None
            except check_line.NotFree as exc:
                ran = exc
            except queue_ci.Ended:
                return None
            check, check_why, machine = self.check_outcome(held.plan, ran)
            return self.settle_carry(batch, held.onto, held.commit, held.common, check,
                                     check_why, machine)
        finally:
            held.release()

    def sweep_carry(self) -> None:
        """With no carry's check of its own running, end what a lander that ended left
        of one: for each running batch whose newest carry record is a `carry check`
        whose tag this process neither started nor swept, or a `carry check ended` that
        names processes it could not end (`left`), every process carrying that tag, and
        the tag file it left in the carry worktree. Its end is recorded once (`carry
        check ended`, `LANDER_ENDED_WHY`), counts nothing, and is said once; the batch's
        own step starts over as today. A process that can't be ended holds the batch's
        carry (`carry_held`) and is named in that record, and the record that follows once
        none is left says so."""
        queue = queue_file.read(self.repo, self.env)
        for batch in queue.running_batches():
            newest = next((one for one in reversed(batch.runs)
                           if one.get("kind") in (CARRY, CARRY_WAIT, CARRY_CHECK,
                                                  CARRY_CHECK_ENDED)), None)
            tag = None if newest is None else newest.get("tag")
            if newest is None or not isinstance(tag, str):
                continue
            held = newest.get("kind") == CARRY_CHECK_ENDED and bool(newest.get("left"))
            if not held and (newest.get("kind") != CARRY_CHECK or tag in _KNOWN_TAGS):
                continue
            left = rebuilding.end_tagged(tag)
            if not left and places.worktree_git_dir(self.carry_place) is not None:
                left = rebuilding.end_leftovers(self.carry_place)
            commit = str(newest.get("commit") or "")
            fields = {"onto": newest.get("onto"), "commit": commit, "tag": tag,
                      "why": LANDER_ENDED_WHY}
            if left:
                self.carry_held.add(batch.id)
                if not held:
                    self.run_event(batch, CARRY_CHECK_ENDED, left=left, **fields)
                    self.say(f"lander of {self.repo}: batch {batch.id}: a process of the "
                             f"check at {commit[:12]} a lander before this one started "
                             f"still runs and could not be ended (pid "
                             f"{', '.join(map(str, left))}); the batch waits and no check "
                             "starts until it ends")
                continue
            _KNOWN_TAGS.add(tag)
            self.run_event(batch, CARRY_CHECK_ENDED, **fields)
            self.say(f"lander of {self.repo}: batch {batch.id}: "
                     + ("the last process of the check at " if held else "the check at ")
                     + f"{commit[:12]} a lander before this one started "
                     + ("has ended" if held else
                        "has no end recorded; ended what was left of it")
                     + ", and the batch is carried again")

    def end_carry(self, held: _Carrying, why: str, *,
                  then: Callable[[], object] | None = None) -> None:
        """End the carry's check `held` (`queue_ci.Background.end`), record its end
        (`carry check ended`, with `why`) on its batch, say so once, and do `then`. The
        check's quiet ticket goes last: a lander that an install update holds back has no
        other, and the update may run once it is gone. Its run leaves the check line's
        record of this process (`_IN_LINE`) once it is gone and that end is on record; any
        other stays there, told to end, and the passes look at it (`look_told`)."""
        _CARRYING.pop(str(self.carry_place), None)
        one = None if held.handle is None else _IN_LINE.get(held.handle.tag)
        try:
            if one is not None:
                one.told = why
            left = [] if held.handle is None else held.handle.end()
            self.record_carry_end(held, why)
            if one is not None:
                one.recorded = True
                if held.handle.ended() and not left:
                    _IN_LINE.pop(held.handle.tag, None)
            self.say(f"lander of {self.repo}: batch {held.batch}: ended the check at "
                     f"{held.commit[:12]}: {why}"
                     + ("" if not left else
                        f"; pid {', '.join(map(str, left))} could not be ended"))
            if then is not None:
                then()
        finally:
            held.release()

    def record_carry_end(self, held: _Carrying, why: str) -> None:
        """Record the end of the carry's check `held` (`carry check ended`) on its batch."""
        batch = queue_file.read(self.repo, self.env).batch(held.batch)
        if batch is not None:
            self.run_event(batch, CARRY_CHECK_ENDED, onto=held.onto, commit=held.commit,
                           tag=None if held.handle is None else held.handle.tag, why=why)

    def member_gone(self, batch: queue_file.Batch) -> bool | None:
        """Whether a member has gone; None when its round lock is busy."""
        queue = queue_file.read(self.repo, self.env)
        for name, stage, tip in batch.members:
            member = queue.member(name, stage)
            if (member is None or member.state != queue_file.IN_BATCH
                    or member.batch != batch.id or member.tip != tip):
                return True
            try:
                self.read_member(member)
            except _MemberWait:
                return None
            except _MemberGone:
                return True
        return False

    def start_carry(self, batch: queue_file.Batch, pending: _Carrying) -> None:
        """The carry's step, once `batch` is merged onto the target's head: start the
        check of the merge in the background, in the carry worktree reset at the merge,
        record its start (`carry check`), and make the rest of the pass short. Nothing
        starts, and the pass goes on whole, while another check runs here or a process a
        killed check left there can't be ended; the next pass carries again."""
        if carrying(self.carry_place) is not None:
            return
        if not self.ready_carry_place(pending.commit):
            return
        if not self.clear_line(batch, "carry's check"):
            return
        plan = pending.plan
        values = {**plan.values}
        ticket = quiet.write_ticket("carry check", repo=self.repo, kind="carry",
                                    env=self.env)
        command_env = {quiet.TICKET_ENV: str(ticket.path)}
        held_ticket = _CarryTicket(ticket)
        try:
            if plan.kind == LOCAL_CHECK:
                handle = self.ci.start_local(
                    self.carry_place, values, wait_s=CARRY_WAIT_S,
                    command_env=command_env, on_done=held_ticket.on_done)
            else:
                handle = self.ci.start_check(
                    self.carry_place, plan.argv, values, timeout_s=plan.timeout_s,
                    memory_mib=plan.memory_mib, workers=plan.workers, alone=plan.alone,
                    wait_s=CARRY_WAIT_S, command_env=command_env, on_done=held_ticket.on_done)
        except (OSError, GitError) as exc:
            quiet.remove(ticket.path)
            words = (f"batch {batch.id}: the check at {pending.commit[:12]} could not "
                     f"start: {exc}")
            self.fail_at(WORKTREE_STEP, words)
            self.say(f"lander of {self.repo}: {words}")
            return
        self.through.add(WORKTREE_STEP)
        started = dataclasses.replace(pending, handle=handle, ticket=held_ticket)
        _CARRYING[str(self.carry_place)] = started
        _IN_LINE[handle.tag] = _InLine(handle, self.repo, batch.id, carry=started)
        _KNOWN_TAGS.add(handle.tag)
        self.run_event(batch, CARRY_CHECK, onto=pending.onto, commit=pending.commit,
                       base=batch.main, check_kind=plan.kind, argv=list(handle.argv),
                       place=str(self.carry_place), tag=handle.tag)
        self.say(f"lander of {self.repo}: batch {batch.id}: the check at "
                 f"{pending.commit[:12]} onto {pending.onto[:12]} runs in the background")
        self.short = True

    def ready_carry_place(self, commit: str) -> bool:
        """The carry worktree, ready at `commit` (`ready_check_place`)."""
        return self.ready_check_place(self.carry_place, commit, "an earlier carry's check")

    def ready_check_place(self, place: Path, commit: str, what: str) -> bool:
        """The worktree at `place` (the carry's, or the local check's), made when missing,
        detached at `commit` with nothing git doesn't ignore, and, in a project with
        `generated_files`, what its first command installs there for the lockfiles at
        `commit` (`rebuilding.install`). False, said, while a process `what` left there
        can't be ended, or when the install fails: the fault is the lander's place, not
        the batch's, so the check starts at a later pass."""
        if places.worktree_git_dir(place) is None:
            git = QueueGit(self.root)
            git.run_git("worktree", "prune")
            place.parent.mkdir(parents=True, exist_ok=True)
            git.run_git("worktree", "add", "--quiet", "--detach", str(place), commit)
        left = rebuilding.end_leftovers(place)
        if left:
            self.say(f"lander of {self.repo}: a process of {what} still runs in {place} "
                     f"and could not be ended (pid {', '.join(map(str, left))}); the check "
                     "starts at a later pass")
            return False
        if not self.free_place(place):
            return False
        there = QueueGit(place)
        there.run_git("checkout", "--quiet", "--force", "--detach", commit)
        there.run_git("clean", "-fdq")
        generated_files = own.generated_files(self.settings, self.repo)
        if generated_files is None:
            return True
        why, _output = rebuilding.install(place, generated_files)
        if why is not None:
            words = (f"the first command of generated_files could not install in {place} "
                     f"at {commit[:12]}: {why}")
            self.fail_at(WORKTREE_STEP, words)
            self.say(f"lander of {self.repo}: {words}; the check starts at a later pass")
            return False
        return True

    def side_ignored(self, paths, base: str, head: str) -> list[str]:
        """The paths of `paths`, one side's change from `base` to `head`, that leave the
        carry's count: its bookkeeping paths on that side, and each path a name of the
        project's `checked_lockfiles` matches. Sorted."""
        checked = bookkeeping.checked_lockfiles(self.settings, self.repo)
        listed = bookkeeping.ignored(QueueGit(self.root), self.settings, self.repo, paths,
                                     base, head)
        return sorted(set(listed) | {path for path in paths
                                     if drift.is_shared(path, checked)})

    def main_change(self, batch: queue_file.Batch, head: str) -> tuple[dict | None, str | None]:
        """Main's change from the batch's base to `head`: its `paths`, and the paths of
        them that leave the carry's count (`ignored`). None and why, when the target was
        rewritten and the change cannot be read."""
        git = QueueGit(self.root)
        base = batch.main
        if git.present([base]) and git.is_ancestor(base, head):
            paths = sorted(git.changed_paths(base, head))
            return {"paths": paths, "ignored": self.side_ignored(paths, base, head)}, None
        carried = self.carried_below(base, head)
        if carried is None:
            return None, f"the target was rewritten under {base[:12]}"
        commit = str(carried["commit"])
        recorded = {str(one) for one in carried.get("paths") or []}
        # A recorded path leaves the count when the recorded carry listed it as main's
        # bookkeeping, or when it is a checked lockfile, read from the table now.
        checked = bookkeeping.checked_lockfiles(self.settings, self.repo)
        recorded_ignored = {one for one in recorded if drift.is_shared(one, checked)}
        listed = carried.get("ignored")
        if isinstance(listed, dict):
            recorded_ignored |= {str(one) for one in listed.get("main") or []} & recorded
        extra = git.changed_paths(commit, head)
        extra_ignored = set(self.side_ignored(extra, commit, head))
        counted = (recorded - recorded_ignored) | (set(extra) - extra_ignored)
        paths = sorted(recorded | set(extra))
        return {"paths": paths, "ignored": [one for one in paths if one not in counted]}, None

    def carried_below(self, base: str, head: str) -> dict | None:
        """The newest carry, or merge made ahead (`carry merge`), whose batch's candidate
        is `base` and whose merge is an ancestor of `head`. A merge given up is neither
        on the target nor under a place, so it is never found."""
        git = QueueGit(self.root)
        found = None
        for batch in queue_file.read(self.repo, self.env).batches:
            if batch.candidate != base:
                continue
            for run in batch.runs:
                commit = run.get("commit")
                kind = run.get("kind")
                if (not (kind == CARRY and run.get("carried") or kind == CARRY_MERGE)
                        or not isinstance(commit, str) or not git.present([commit])):
                    continue
                if git.is_ancestor(commit, head):
                    found = run
        return found

    def overlap(self, batch: queue_file.Batch, main_paths: list[str], *,
                batch_ignored: list[str], main_ignored: list[str]
                ) -> tuple[list[str], list[str]]:
        """The shared paths on main's side, and the paths both sides change, each sorted,
        with each side's ignored paths left out: a path ignored on either side meets on
        neither."""
        git = QueueGit(self.root)
        batch_paths = git.changed_paths(batch.main, str(batch.candidate)) - set(batch_ignored)
        counted = set(main_paths) - set(main_ignored)
        globs = drift.shared_globs(self.settings, self.repo)
        workflows = {one.path for one in self.declared.workflows} if self.declared else set()
        shared = sorted(path for path in counted
                        if drift.is_shared(path, globs) or path in workflows)
        meeting = sorted(batch_paths & counted)
        return shared, meeting

    def merge_onto(self, batch: queue_file.Batch, head: str
                   ) -> tuple[str | None, str | None, dict[str, list[str]]]:
        """Merge each member's joined tip onto `head` on `<branch>-carry`, by the table
        `build` keeps. A merge that stops with every unmerged path generated is rebuilt
        (`rebuilding.rebuild`), as the candidate's build does, and any other conflict
        ends the carry. A merge that fails with no conflict is judged only once another
        merge went through at `head` in this pass: the batch's other members first, then
        trials of other waiting members (`merges_at_base`), whose results are dropped.
        Then a hook's refusal ends the carry, a merge past its time limit is held and
        ends it, and any other failure is a `carry merge failed` run of the batch, held
        and ending the carry at the `MERGE_FAILS_MAX`th at that head. One that fails
        only on top of the others and then merges alone is counted apart (`only_on_top`):
        the batch stays until the third, which ends the carry and holds nobody. A
        conflict on the retry at the head ends the carry. A failure of the commands of
        `settled_files` counts only where they settled another merge at `head`; else the
        pass fails at `settle` and the batch stays as it is. With none through,
        the pass fails at `merge` and the batch stays as it is. The merge, or None and
        why the carry ends; two Nones when the batch stays for the next pass; and the
        paths each rebuild staged, by member (`<round> <stage>`)."""
        rebuilt: dict[str, list[str]] = {}
        try:
            messages = [self.merge_message(name, stage)
                        for name, stage, _tip in batch.members]
        except _MemberUnread as exc:
            self.say(f"lander of {self.repo}: {exc}; batch {batch.id} is carried at "
                     "a later pass")
            return None, None, rebuilt
        branch = f"{batch.branch}-carry"
        if not self.ready_place(branch, head, action="carried"):
            return None, None, rebuilt
        there = QueueGit(self.place)
        generated_files = own.generated_files(self.settings, self.repo)
        queue = queue_file.read(self.repo, self.env)
        merged = settles = False
        failed: list[tuple[queue_file.Member, str, _Merge, bool]] = []
        for (name, stage, tip), message in zip(batch.members, messages, strict=True):
            began = there.head() or head
            tried = self.merge_at(there, tip, message, generated_files)
            if tried.merged:
                merged = True
                settles = settles or bool(tried.settled)
                if tried.staged:
                    rebuilt[f"{name} {stage}"] = list(tried.staged)
                continue
            member = queue.member(name, stage)
            if member is None:
                self.clean_merge(there, began, branch=branch)
                return None, None, rebuilt
            held = tried.timed_out and merged
            if held:
                # Written down before the cleanup, which the killed git's index.lock
                # may stop.
                self.merge_held(member, tried, head)
            if not self.clean_merge(there, began, branch=branch):
                if tried.timed_out and not merged:
                    self.merge_stop(head, [(member, tried)], first=True)
                return None, None, rebuilt
            if held:
                return None, self.carry_held_why(member), rebuilt
            if tried.conflicts:
                failed_rebuild = tried.rebuild_failed
                return None, (f"merging {name} {stage} conflicted on "
                              + ", ".join(sorted(tried.conflicts))
                              + _rebuild_said(failed_rebuild)), rebuilt
            failed.append((member, message, tried, not merged))
        if merged:
            self.through.add(MERGE_STEP)
        if not failed:
            commit = there.head()
            if commit is None:
                return None, "the merge of the batch left no commit", rebuilt
            return commit, None, rebuilt
        done = self.merges_at_base(there, head, branch, failed, generated_files,
                                   proved=merged, settles=settles,
                                   skip={(name, stage)
                                         for name, stage, _tip in batch.members})
        if done is None:
            return None, None, rebuilt
        if done.conflicted:
            member, tried = done.conflicted[0]
            return None, (f"merging {member.name} {member.stage} conflicted on "
                          + ", ".join(sorted(tried.conflicts))
                          + _rebuild_said(tried.rebuild_failed)), rebuilt
        why = None
        stopped = done.blamed_on_none
        if stopped:
            self.settle_stop(head, stopped)
        for member, tried in done.alone:
            if tried.unsettled and not done.settles:
                continue
            why = self.judge_carry_merge(
                batch, member, tried, head, only_on_top=True) or why
        if why is not None:
            return None, why, rebuilt
        if done.kept and not done.proved:
            self.merge_stop(head, done.kept)
            return None, None, rebuilt
        for member, tried in (*done.kept, *(done.unsettled if done.settles else ())):
            why = self.judge_carry_merge(batch, member, tried, head) or why
        return None, why, rebuilt

    def judge_carry_merge(self, batch: queue_file.Batch, member: queue_file.Member,
                          tried: _Merge, head: str, *, only_on_top: bool = False
                          ) -> str | None:
        """Judge a member's failed merge onto `head` in a carry of `batch` once another
        merge went through there: why the carry ends, else None while the failure is
        counted. A hook's refusal, a merge past its time limit, or the
        `MERGE_FAILS_MAX`th own failure holds the member and ends the carry. A failure
        only on top (`only_on_top`: it then merged alone) is counted for itself and
        never holds the member; at the third the carry ends."""
        if not only_on_top and tried.refused:
            first = (tried.output.splitlines() or ["no output"])[0]
            return f"a commit hook refused the merge of {member.name} {member.stage}: {first}"
        if not only_on_top and tried.timed_out:
            self.merge_held(member, tried, head)
            return self.carry_held_why(member)
        count = 1 + sum(1 for one in batch.runs
                        if one.get("kind") == CARRY_MERGE_FAILED and one.get("head") == head
                        and one.get(write.ROUND) == member.name
                        and one.get("stage") == member.stage
                        and (one.get("only_on_top") is True) == only_on_top)
        self.run_event(batch, CARRY_MERGE_FAILED, head=head,
                       **{write.ROUND: member.name}, stage=member.stage, tip=member.tip,
                       code=tried.code, output=tried.output, only_on_top=only_on_top)
        if only_on_top:
            self.say(f"lander of {self.repo}: batch {batch.id}: {member.name} "
                     f"{member.stage}'s merge fails only on top of the others at "
                     f"{head[:12]} ({count} in a row): {_git_words(tried.output)}")
            if count < MERGE_FAILS_MAX:
                return None
            return (f"the merge of {member.name} {member.stage} fails only on top "
                    f"of the batch's other members at {head[:12]}")
        self.say(f"lander of {self.repo}: batch {batch.id}: {member.name} {member.stage}'s "
                 f"merge onto {head[:12]} failed while another went through ({count} in "
                 f"a row): {_git_words(tried.output)}")
        if count < MERGE_FAILS_MAX:
            return None
        self.merge_held(member, tried, head, count=count)
        return self.carry_held_why(member)

    @staticmethod
    def carry_held_why(member: queue_file.Member) -> str:
        return f"{member.name} {member.stage} was held aside for its merge"

    def merge_message(self, name: str, stage: str) -> str:
        """The finish's merge message for the member, or a plain one when its branch
        can no longer be read."""
        member = queue_file.read(self.repo, self.env).member(name, stage)
        if member is None:
            return f"Merge {name} {stage}"
        try:
            _place, build = self.read_member(member)
        except _MemberUnread:
            raise
        except (_MemberGone, _MemberWait):
            return f"Merge {name} {stage}"
        return f"Merge branch '{build.branch}'"

    def check_plan(self, batch: queue_file.Batch, commit: str, *, rebuilt: bool
                   ) -> tuple[_CheckPlan | None, tuple]:
        """The check of the carry's merge `commit`: the repo's scoped check with `{base}`
        the batch's base, or, when the merge's tree is one CI read green and nothing was
        rebuilt at the merge, `ci.local` where declared and nothing where not. Its plan;
        or None and, where nothing runs, its record (`check`), why it refuses the carry
        and why the machine ended it, as `check_outcome` gives them."""
        target = self.batch_target(batch) or ""
        values = {"round": f"queue/{self.repo}", "stage": batch.id, "repo": self.repo,
                  "root": str(self.root), "branch": batch.branch, "tip": commit,
                  "into": target, "base": batch.main}
        same = None if rebuilt else self.same_tree(commit)
        at = commit[:12]
        if same is not None and not self.has_local:
            return None, ({"kind": NO_CHECK, "same_tree": same}, None, None)
        if same is not None:
            return _CheckPlan(LOCAL_CHECK, same, (), values,
                              f"ci.local at {at}",  # noqa: MX7 -- at is a commit id
                              self.declared.local_timeout_s
                              or queue_ci.LOCAL_TIMEOUT_S), ()
        words = checking.scoped(self.settings, self.repo)
        what = f"the check at {at}"  # noqa: MX7 -- at is a commit id
        if words is None:
            return None, ({"kind": SCOPED_CHECK, "same_tree": None},
                          f"{what} can't run: {self.repo} declares no scoped check", None)
        table = own.build_setting(self.settings, self.repo, "check") or {}
        argv = checking.fill_base(checking.fill(words, values), batch.main)
        return _CheckPlan(SCOPED_CHECK, None, tuple(argv), values, what,
                          float(table.get("timeout_s") or checking.DEFAULT_TIMEOUT_S),
                          own.memory_mib(table), own.workers(table),
                          own.alone(table)), ()

    @staticmethod
    def check_outcome(plan: _CheckPlan, ran) -> tuple[dict, str | None, str | None]:
        """How the carry's check `plan` ended, from what its run gave (`ran`, or the
        `check_line.NotFree` its wait for a place raised): its record (`check`); why it
        refuses the carry, None when it passed; and why the machine ended it, None when
        it did not."""
        if plan.kind == LOCAL_CHECK:
            if isinstance(ran, check_line.NotFree):
                return ({"kind": LOCAL_CHECK, "same_tree": plan.same, "ended": LINE_END},
                        None, f"{plan.what} got no place in the check line: {ran.words}")
            check = {"kind": LOCAL_CHECK, "same_tree": plan.same,
                     **_ran_fields(ran, ran.ended)}
            return (check, *_check_end(plan.what, ran.exit_code, ran.ended, plan.timeout_s))
        if isinstance(ran, check_line.NotFree):
            return ({"kind": SCOPED_CHECK, "same_tree": None, "argv": list(plan.argv),
                     "ended": LINE_END},
                    None, f"{plan.what} got no place in the check line: {ran.words}")
        check = {"kind": SCOPED_CHECK, "same_tree": None, **_ran_fields(ran, ran.ended)}
        return (check, *_check_end(plan.what, ran.exit_code, ran.ended, plan.timeout_s))

    def same_tree(self, commit: str) -> str | None:
        """A commit this repo's queue log records as read green by CI whose tree is
        `commit`'s: a batch candidate whose newest read reads green, or a target head
        with a green full run read. None when none is; a commit git no longer has is
        skipped."""
        queue = queue_file.read(self.repo, self.env)
        green = []
        for one in queue.batches:
            read = _newest(one.runs, READ)
            if read is not None and read.get("reading") == ci.GREEN and one.candidate:
                green.append(str(one.candidate))
        green += [str(one["head"]) for one in queue.mains
                  if one.get("event") == queue_file.GREEN and one.get("head")]
        green = [one for one in dict.fromkeys(green) if one != commit]
        if not green:
            return None
        git = QueueGit(self.root)
        try:
            tree = git.tree(commit)
            trees = git.trees(green)
        except GitError:
            return None
        return next((one for one in green if trees.get(one) == tree), None)

    def at_commit(self, commit: str) -> None:
        """The lander's worktree, detached at `commit`, with no merge in progress; a
        `GitError` while git may not write there (`free_place`)."""
        if not self.free_place(self.place):
            raise GitError(["git", "-C", str(self.place)],
                           "git's index.lock stays in the lander's worktree")
        git = QueueGit(self.place)
        git.drop_merge()
        if git.head() != commit:
            git.run_git("checkout", "--quiet", "--force", "--detach", commit)

    def ready_retest_place(self, commit: str) -> str | None:
        """Put the lander's own worktree at `commit` with its untracked files gone;
        why no retest may run there, or None when it is ready. Ignored files stay."""
        expected = place_of(self.settings, self.repo)
        git_dir = places.worktree_git_dir(self.place)
        try:
            root_git = Path(QueueGit(self.root).run_git(
                "rev-parse", "--absolute-git-dir")[1].strip()).resolve()
        except GitError as exc:
            return f"the lander's worktree could not be checked: {exc.reason}"
        if (self.place.absolute() != expected.absolute() or git_dir is None
                or git_dir.resolve().parent != (root_git / "worktrees").resolve()):
            return (f"refused to clear {self.place}: it is not the lander's own "
                    f"worktree at {expected}")
        git = QueueGit(self.place)
        try:
            common = Path(git.run_git("rev-parse", "--git-common-dir")[1].strip())
            if not common.is_absolute():
                common = self.place / common
            top = Path(git.run_git("rev-parse", "--show-toplevel")[1].strip())
            if common.resolve() != root_git or top.resolve() != self.place.resolve():
                return (f"refused to clear {self.place}: it is not the lander's own "
                        f"worktree at {expected}")
            self.at_commit(commit)
            git.run_git("clean", "-ffd")
        except GitError as exc:
            return f"the lander's worktree could not be cleared: {exc.reason}"
        return None

    def record_carry(self, batch: queue_file.Batch, **fields) -> None:
        """Record one `carry` run on the batch."""
        self.run_event(batch, CARRY, **fields)

    def end_moved(self, batch: queue_file.Batch) -> None:
        """End the batch because the target moved, so the next pass builds it again: a
        half, each-alone or confirmation group with its role, any other source group as
        `regroups_of` names it."""
        groups = self.restart_groups(batch)
        self.end_batch(batch, MOVED_WHY,
                       **({"groups": groups} if groups else self.regroups_of(batch)))

    def carry_of(self, commit) -> dict:
        """The carried `carry` event whose merge is `commit`; empty when none is."""
        for batch in reversed(queue_file.read(self.repo, self.env).batches):
            for run in reversed(batch.runs):
                if (run.get("kind") == CARRY and run.get("carried")
                        and run.get("commit") == commit):
                    return run
        return {}

    def carried_sentence(self, carried: dict) -> str:
        """The landing notice's account of a carry: the head, and the check that
        decided."""
        onto = str(carried.get("onto") or "")[:12]
        check = self.carry_of(carried.get("commit")).get("check") or {}
        return f"It was carried onto {onto} with no new run; {_check_words(check)}."

    # -- land ----------------------------------------------------------------------------

    def land(self, batch: queue_file.Batch, *, target: str, resumed: bool = False,
             onto: str | None = None, commit: str | None = None) -> None:
        if self.short:
            return
        try:
            taken = finish_lock.take(self.root,
                                     finish_lock.ref_of(self.settings, self.repo, target),
                                     by=LANDER, name=f"queue/{self.repo}", stage=batch.id)
        except Refused as exc:
            self.say(f"lander of {self.repo}: the finish lock is held: {exc}")
            return
        landing_commit = commit or str(batch.candidate)
        landed_carried, read_carried = self.carried_marks(batch, onto, landing_commit)
        try:
            if not resumed and not self.reread(batch, target, onto=onto):
                return
            if not resumed and not self.fast_forward(batch, target, commit=landing_commit):
                return
            queue = queue_file.read(self.repo, self.env)
            excused = (_newest(batch.runs, EXCUSED) or {}).get("failures") or None
            for name, stage, tip in batch.members:
                record_id = self.finish_id(batch.id, name, stage, tip)
                latest = self.newest_state(queue.events, queue_file.FINISH_OWED, record_id)
                done = self.newest_state(queue.events, queue_file.FINISH_DONE, record_id)
                if done is None and latest is None:
                    landing = QueueGit(self.root).bringing_merge(tip, landing_commit)
                    latest = queue_file.append(self.repo, {
                        "event": queue_file.FINISH_OWED, "id": record_id,
                        write.ROUND: name, "stage": stage, "tip": tip,
                        "batch": batch.id, "target": target, "commit": landing_commit,
                        "landing": landing, "excused": excused,
                        "landed_carried": landed_carried,
                        "read_carried": read_carried}, self.env)
                if done is None and latest is not None:
                    self.finish_owed(latest)
        finally:
            finish_lock.release(taken)
        for name, stage, _tip in batch.members:
            build_usage.after_landing(name, stage, settings=self.settings)
        self.end_batch(batch, LANDED_WHY, extra={"keeps_members": True})
        self.say(f"lander of {self.repo}: batch {batch.id} landed at "
                 f"{landing_commit[:12]}")

    def carried_marks(self, batch: queue_file.Batch, onto: str | None,
                      landing_commit: str) -> tuple[dict | None, dict | None]:
        """The `carried` object of a landing and the one written on `ci.read`. Both
        None when the landing is not a carry. `ci.read` names the kind of the check that
        decided the carry and its exit code (`check`)."""
        if onto is None:
            return None, None
        landed = {"onto": onto, "commit": landing_commit,
                  "candidate": str(batch.candidate)}
        read = {"onto": onto, "commit": landing_commit}
        carry = next((one for one in reversed(batch.runs)
                      if one.get("kind") == CARRY and one.get("commit") == landing_commit
                      and one.get("carried")), None)
        check = (carry or {}).get("check")
        if isinstance(check, dict) and check.get("kind"):
            read["check"] = {"kind": check["kind"], "exit_code": check.get("exit_code")}
        return landed, read

    def reread(self, batch: queue_file.Batch, target: str, *,
               onto: str | None = None) -> bool:
        """The landing re-read under the finish lock: whether the batch may land now.
        When it may not, what was found is recorded and the batch is ended or left to
        wait. A carry whose target has moved off `onto` waits: the next pass carries
        onto the new head."""
        expected = onto if onto is not None else batch.main
        git = QueueGit(self.root)
        if git.branch(target) != expected:
            if onto is None:
                self.end_batch(batch, MOVED_WHY, **self.regroups_of(batch))
            return False
        queue = queue_file.read(self.repo, self.env)
        failed = []
        waited = False
        for name, stage, tip in batch.members:
            member = queue.member(name, stage)
            if (member is None or member.state != queue_file.IN_BATCH
                    or member.batch != batch.id or member.tip != tip):
                failed.append(f"{name} {stage}")
                continue
            try:
                why = self.gate_problem(member)
            except _MemberWait:
                waited = True
                continue
            if why is not None:
                self.end_member(member, queue_file.LEFT, reason=why, batch=batch.id)
                failed.append(f"{name} {stage}")
        if failed:
            self.end_batch(batch, "rebuilt without " + ", ".join(failed),
                           **self.regroups_of(batch))
            return False
        if waited:
            return False
        checkout = finishing.MergeGit(self.root).checkout_of(target)
        if checkout is not None:
            there = QueueGit(checkout)
            if there.has_changes() or there.head() != expected:
                reason = f"{places.contract_home(str(checkout))} not clean"
                if (queue.waiting_on or {}).get("reason") != reason:
                    waited = queue_file.append(self.repo, {
                        "event": queue_file.WAITING, "reason": reason, "batch": batch.id},
                        self.env)
                    self.tell_director(
                        "waiting", f"waiting:{waited['at']}",  # noqa: MX7 -- at is part of a message key
                        f"{self.repo}'s queue waits to land batch {batch.id}: {reason} "
                        f"(it must be clean and at {expected[:12]}). The lander tries "
                        "again each minute.")
                return False
        return True

    def gate_problem(self, member: queue_file.Member) -> str | None:
        """Why the member may not land now, in words: its round or build ended, its
        branch moved, or a finish gate the re-read reads does not hold at its joined
        tip. None when it may."""
        try:
            where, _build = self.read_member(member)
        except _MemberWait:
            raise
        except _MemberGone as exc:
            return exc.why
        try:
            view = write.look(where, wait_s=self.lock_wait_s, env=self.env)
        except Locked as exc:
            self.wait_for_member(member, "read", exc)
            raise _MemberWait(member) from None
        self.clear_member_wait(member, "read")
        tips = {member.stage: member.tip}
        seen = finishing.seen_now(view, member.name, member.stage, self.settings,
                                  refuse=False, tips=tips)
        if isinstance(seen, Unmet):
            return seen.reason
        for gate in finishing.gates_now(view, member.name, member.stage, seen, member.tip,
                                        self.settings):
            if gate.number not in NOT_REREAD:
                return f"gate {gate.number}: {gate.unmet.reason}"
        return None

    def fast_forward(self, batch: queue_file.Batch, target: str, *,
                     commit: str | None = None) -> bool:
        """Move the target to `commit` (the candidate, when none is given) by
        `git merge --ff-only` in the checkout that has it, or in a checkout added for
        it at finish's own place and removed after."""
        landing = commit or str(batch.candidate)
        git = finishing.MergeGit(self.root)
        checkout = git.checkout_of(target)
        added = checkout is None
        if added:
            checkout = (places.worktree_dir(self.settings) / self.repo
                        / f"{finishing.CHECKOUT_PREFIX}{places.encode(target)}")
            git.add_checkout(checkout, target)
        try:
            code, said = QueueGit(checkout).run_git("merge", "--ff-only", "--quiet",
                                                    landing, ok=(0, 1, 128))
        finally:
            if added:
                removal.checkout_removal(self.root, checkout, settings=self.settings,
                                         repo=self.repo)
        if code != 0:
            queue_file.append(self.repo, {"event": queue_file.WAITING, "batch": batch.id,
                                          "reason": f"the fast-forward failed: {said}"},
                              self.env)
            return False
        return True

    def write_check_records(self, batch: queue_file.Batch, name: str, stage: str,
                            tip: str, *, carried: dict | None = None) -> None:
        """The member's check records at its joined tip, naming the candidate, once.
        `carried`, when the landing is a carry, is written on `ci.read` and not as a
        `check.local` of the merge."""
        read = next((one for one in reversed(batch.runs) if one.get("kind") == READ), {})
        local = next((one for one in reversed(batch.runs) if one.get("kind") == LOCAL),
                     None)
        bases = QueueGit(self.root).merge_bases(tip, batch.main)
        merge_base = bases[0] if len(bases) == 1 else None
        same = {"stage": stage, "commit": tip, "merge_base": merge_base,
                "candidate": batch.candidate, "batch": batch.id}
        recorded = {
            **same, "run": read.get("runs") or [], "reading": read.get("reading"),
            "excused": (_newest(batch.runs, EXCUSED) or {}).get("failures") or [],
            "workflows": read.get("workflows") or [],
            "status_argv": read.get("status_argv") or [],
            "ids_argv": read.get("ids_argv") or []}
        if carried is not None:
            recorded["carried"] = carried
        entries = [write.Entry(ci.READ, recorded)]
        if local is not None:
            entries.append(write.Entry(checking.RAN, {
                **same, "step": ci.LOCAL, "place": checking.HERE,
                "argv": checking.recorded_argv(local["argv"]),
                "exit_code": local.get("exit_code"),
                "duration_s": local.get("duration_s"),
                "output": places.contract_home(str(local.get("output") or "")),
                **{key: local[key] for key in LOCK_FIELDS if key in local}}))

        def event(view, _result):
            done = ci.newest(view.state, stage, tip)
            if done is not None and done.get("candidate") == batch.candidate:
                return None
            build = builds.current(view.state, stage)
            first = (None if build is None
                     else checking.first_commit_at(QueueGit(self.root), build.base, tip))
            if first is None:
                return entries
            return [one if one.type != checking.RAN else
                    write.Entry(one.type, {**one.fields, "first_commit_at": first})
                    for one in entries]

        write.record(_where(name, self.settings), by=LANDER, event=event,
                     wait_s=self.lock_wait_s, env=self.env)

    # -- records -------------------------------------------------------------------------

    def run_event(self, batch: queue_file.Batch, kind: str, **fields) -> None:
        queue_file.append(self.repo, {"event": queue_file.RUN, "batch": batch.id,
                                      "kind": kind, **fields}, self.env)
        refreshed = queue_file.read(self.repo, self.env).batch(batch.id)
        if refreshed is not None:
            batch.runs[:] = refreshed.runs
            batch.run = refreshed.run

    def end_member(self, member: queue_file.Member, kind: str, **fields) -> list[str]:
        """Record the member's end in the queue file, mirror it into its round's log and
        tell it (`tell_end`); the names that notice was sent to."""
        fields = {key: value for key, value in fields.items() if value is not None}
        queue_file.append(self.repo, {"event": kind, "round": member.name,
                                      "stage": member.stage, "tip": member.tip,
                                      "by": LANDER, **fields}, self.env)
        mirrored = {queue_file.LEFT: queue_log.LEFT, queue_file.EJECTED: queue_log.EJECTED,
                    queue_file.LANDED: queue_log.LANDED}[kind]
        allowed = {queue_log.LEFT: ("reason", "batch"),
                   queue_log.EJECTED: ("batch", "reason", "blocker", "run", "failures",
                                       "output"),
                   queue_log.LANDED: ("batch", "landing", "excused", "left_late",
                                      "carried")}[mirrored]
        self.mirror(member.name, member.stage, mirrored,
                    {"tip": member.tip, **{key: fields[key] for key in allowed
                                           if key in fields}}
                    | ({"by": LANDER} if mirrored == queue_log.LEFT else {}))
        self.say(f"lander of {self.repo}: {member.name} {member.stage} {kind}"
                 + (f": {fields['reason']}" if fields.get("reason") else ""))
        return self.tell_end(member, kind, fields)

    def tell_landed(self, name: str, stage: str, tip: str, *, target: str, commit: str,
                    batch: str, reached: list[str]) -> None:
        """Send the Landed line of a member the lander landed and finished at `tip` to
        each `landed_to` name the notice of its end (`reached`) did not go to; one that
        says anything of the stage's switches goes to every `landed_to` name, since that
        notice says nothing of them."""
        every = landed.names(self.settings, self.repo)
        if not every:
            return
        try:
            off = landed.off_of(write.look(_where(name, self.settings),
                                           env=self.env).state, stage)
        except RoundsError:
            off = None
        to = every if off is not None and off.said() else [
            one for one in every if one not in reached]
        if not to:
            return
        landed.tell(name, stage, tip, target=target, commit=commit, to=to, batch=batch,
                    off=off, comms=self.teller.comms,
                    say=lambda line: self.say(f"lander of {self.repo}: {line}"))

    def end_reached(self, member: queue_file.Member) -> list[str]:
        """The names the recorded notice of `member`'s landing was sent to, the queue
        owner's included; empty when no send of it is on record."""
        key = f"{queue_file.LANDED}:{member.name} {member.stage}:{member.line}"
        return list(dict.fromkeys(
            str(one.get("to")) for one in telling.sends_of(
                queue_file.read(self.repo, self.env), key) if one.get("to")))

    def finished_at(self, name: str, stage: str, tip: str) -> bool:
        """Whether the build of `name`'s `stage` has its finish on record at `tip`;
        false when the round can't be read."""
        try:
            view = write.look(_where(name, self.settings), wait_s=self.lock_wait_s,
                              env=self.env)
        except RoundsError:
            return False
        build = builds.current(view.state, stage)
        return (build is not None and build.ended == builds.FINISHED
                and tip in build.tips)

    def mirror(self, name: str, stage: str, kind: str, fields: dict) -> None:
        record_id = self.round_write_id(name, stage, kind, fields)
        try:
            self.write_mirror(name, stage, kind, fields)
        except Locked as exc:
            queue = queue_file.read(self.repo, self.env)
            active = self.newest_state(queue.events, queue_file.ROUND_WRITE, record_id)
            if active is None or active.get("state") != "owed":
                queue_file.append(self.repo, {
                    "event": queue_file.ROUND_WRITE, "state": "owed", "id": record_id,
                    write.ROUND: name, "stage": stage, "kind": kind, "fields": fields},
                    self.env)
            member = queue.member(name, stage)
            if member is not None:
                self.wait_for_member(member, "write", exc)
        except RoundsError as exc:
            self.say(f"lander of {self.repo}: {kind} of {name} {stage} is not in its "
                     f"round's log: {exc}")
        else:
            queue = queue_file.read(self.repo, self.env)
            active = self.newest_state(queue.events, queue_file.ROUND_WRITE, record_id)
            if active is not None and active.get("state") == "owed":
                queue_file.append(self.repo, {
                    "event": queue_file.ROUND_WRITE, "state": "done", "id": record_id,
                    write.ROUND: name, "stage": stage}, self.env)
            member = queue.member(name, stage)
            if member is not None:
                self.clear_member_wait(member, "write")

    def write_mirror(self, name: str, stage: str, kind: str, fields: dict) -> None:
        """Write one mirror idempotently, raising a busy round lock to the caller."""
        expected = {"stage": stage, **fields}

        def event(view, _result):
            if any(one.get("type") == kind
                   and all(one.get(key) == value for key, value in expected.items())
                   for one in view.state.history):
                return None
            return write.Entry(kind, expected)

        write.record(_where(name, self.settings), by=LANDER, event=event,
                     wait_s=self.lock_wait_s, env=self.env)

    def end_batch(self, batch: queue_file.Batch, why: str, *,
                  regroups: list | None = None, groups: list[dict] | None = None,
                  extra: dict | None = None) -> None:
        """End the batch, naming the groups of its members to build as batches of their
        own (`regroups`), and remove its ref and branch. Each member still in it waits
        again, and its round's log says so. Its local check, when one runs here, is
        stopped first (`end_local_check`), while the batch still runs."""
        self.end_local_check(f"its batch ended: {why}", of=batch.id)
        queue = queue_file.read(self.repo, self.env)
        back = [one for one in queue.members.values()
                if one.state == queue_file.IN_BATCH and one.batch == batch.id]
        cancel_landed = (why == LANDED_WHY and self.cancel_landed_runs
                         and batch.candidate is not None)
        if why != LANDED_WHY:
            for member in back:
                self.mirror(member.name, member.stage, queue_log.REQUEUED,
                            {"tip": member.tip, "batch": batch.id, "why": why})
            if self.ci is not None:
                self.cancel_ended_batch(batch)
        elif cancel_landed:
            queue_file.append(self.repo, {
                "event": queue_file.CANCEL, "state": "owed", "batch": batch.id,
                "candidate": batch.candidate}, self.env)
        ref = (batch.branch if self.ref_template is None
               else ci.ref_for(self.ref_template, batch.branch))
        self.drop_branch(batch.branch, ref if any(
            one.get("kind") == PUSHED for one in batch.runs) else None)
        self.drop_branch(f"{batch.branch}-carry", None)
        queue_file.append(self.repo, {
            "event": queue_file.BATCH, "state": queue_file.ENDED, "id": batch.id,
            "why": why, **({"regroups": regroups} if regroups else {}),
            **({"groups": groups} if groups else {}), **(extra or {})}, self.env)
        if cancel_landed:
            self.cancel_ended_batch(dataclasses.replace(batch, ended=True, why=why))

    def pause(self, reason: str, batch: queue_file.Batch | None) -> None:
        paused = queue_file.append(self.repo, {"event": queue_file.PAUSED,
                                               "reason": reason}, self.env)
        if batch is not None:
            self.end_batch(batch, PAUSED_WHY, groups=self.restart_groups(batch))
        self.say(f"lander of {self.repo}: the queue is paused: {reason}")
        lands = queue_view.still_lands(queue_file.read(self.repo, self.env))
        self.tell_director(
            "paused", f"paused:{paused['at']}:{len(queue_file.read(self.repo, self.env).events)}",  # noqa: MX7 -- at is part of a message key
            f"{self.repo}'s queue is paused: {reason}. "
            + ("No build lands" if lands is None else f"Only {lands} land")
            + f" until it is resumed: moxi rounds queue --repo {self.repo} --resume, once "
            "that is dealt with.")

    # -- telling -------------------------------------------------------------------------

    def new_alert(self) -> check_wait.Alert:
        """The alert of one `ci.local` wait in the check line, to the director."""
        return check_wait.Alert(
            checking.lock_file(self.env), at_once=checking.lock_setting(self.settings,
                                                                        "at_once"),
            minutes=check_wait.minutes(self.settings),
            recipient=lambda fields: self.director(), lander=True,
            say=lambda line: self.say(f"lander of {self.repo}: {line}"))

    def director(self) -> str | None:
        """The project's director, None when none is set."""
        return own.build_setting(self.settings, self.repo, "director") or None

    def tell_director(self, about: str, key: str, text: str, *,
                      summary: str | None = None) -> None:
        """Tell the project's director about the queue as a whole."""
        to = self.director()
        self.teller.tell_many([to] if to else [], about, key, text,
                              summary=summary, why_nobody="no director set")

    def _builder_of(self, name: str, round_state: states.State,
                    build: builds.Build) -> tuple[str | None, str | None]:
        """The comms name to tell for `build`, and why none when a queued build has none
        to tell."""
        bw = step_workers.build_worker(round_state, build)
        if not bw.queued:
            return bw.builder or None, None
        bid = workers.build_id(round_state, build)
        claimed = [one for one in workers.read({name: round_state.history}).of(name, bid)
                   if one["role"] == claiming.BUILDER
                   and (one["ended"] is None or one["ended"]["why"] == workers.BUILD)]
        if not claimed:
            return None, "queued build: no builder claim yet"
        session = claimed[0].get("session")
        if not session:
            return None, "queued build: builder claim has no session"
        bound = self.teller.owner_of(session)
        if not bound:
            return None, f"queued build: no comms name bound to session {session}"
        return bound, None

    def people_detail(self, name: str, stage: str
                      ) -> tuple[str | None, str | None, str | None]:
        """The build's builder (or bound session name when queued), its round's lead,
        and why no builder could be resolved when queued; each None when absent or when
        the round can't be read."""
        builder, lead, builder_why, _facts = self.people_level(name, stage)
        return builder, lead, builder_why

    def people_level(self, name: str, stage: str
                     ) -> tuple[str | None, str | None, str | None, dict | None]:
        """`people_detail`'s three, then what its round says of the level of the stage's
        open build (`levels.of_build`), from the same read; the fourth is None when the
        round can't be read or holds no open build of the stage."""
        try:
            project, _slug = folders.split(name)
            home = folders.home(project, self.settings)
            view = write.look(_where(name, self.settings), wait_s=self.lock_wait_s,
                              env=self.env)
        except RoundsError:
            return None, None, None, None
        build = builds.current(view.state, stage)
        builder, builder_why = (self._builder_of(name, view.state, build)
                                if build is not None else (None, None))
        lead = leads.of(view.state, home.lead)
        return (builder or None, None if lead is None else lead["name"], builder_why,
                levels.of_build(view.state, stage))

    def people(self, name: str, stage: str) -> tuple[str | None, str | None]:
        """The build's builder (or bound session name when queued), and its round's lead;
        either None when none is recorded or the round can't be read."""
        builder, lead, _why = self.people_detail(name, stage)
        return builder, lead

    def tell_member(self, member: queue_file.Member, about: str, key: str,
                    text: str, *, lead_copy: bool = True,
                    red_batch: queue_file.Batch | None = None,
                    failures: list[dict] | None = None,
                    summary: str | None = None) -> list[str]:
        """Tell the member's round's lead (left out when `lead_copy` is false), and its
        builder only while comms reads that name held by a running session
        (`telling.Teller.can_receive`), each once, beside the queue owner, a notice of
        `STAYING_NOTICES` with the sentence of the level the build stays at
        (`staying`, from the same read of its round); a builder passed
        over is neither sent nor recorded. With no lead recorded, that is recorded. Then
        the director is told when no send reached a name (`tell_unreached`). The names
        the notice was sent to, the queue owner's included."""
        builder, lead, builder_why, facts = self.people_level(member.name, member.stage)
        if about in STAYING_NOTICES:
            text += staying(member, facts)
        if red_batch is not None:
            names = [f"{name} {stage}" for name, stage, _tip in red_batch.members]
            heading = f"Red batch {red_batch.id} at {red_batch.candidate}."
            reds = failures or []
            summary = (f"{heading} Failures: {failure_preview(reds)}. Builds: "
                       f"{telling.preview(names, str)}. {text}")
            text = (f"{heading} Failures: {failing.said(reds) or 'no failure listed'}. "
                    f"Builds: {', '.join(names)}. {text}")
        told_lead = lead if lead_copy else None
        passed = None
        if builder and builder != told_lead and not self.teller.can_receive(builder):
            passed, builder = builder, None
        recipients = [one for one in dict.fromkeys((told_lead, builder)) if one]
        self.teller.tell_many(
            recipients, about, key, text, summary=summary,
            why_nobody=(f"{member.name} has no lead recorded" if lead is None
                        else f"{member.name} has no live recipient recorded"),
            member=[member.name, member.stage])
        self.tell_unreached(key, text, passed=passed, passed_why=builder_why)
        owner = self.teller.queue_owner()
        return [*recipients, *([owner] if owner and owner not in recipients else [])]

    def tell_unsent(self, ended: dict, *,
                    queue: queue_file.Queue | None = None) -> None:
        """After the send `ended` was recorded `unsent`: when it was a send of a
        member's notice, tell the director if no send of that notice reached a name."""
        key = _member_source_key(ended)
        if key is None:
            return
        member = ended.get("member")
        current = queue_file.read(self.repo, self.env) if queue is None else queue
        builder, lead, builder_why = self.people_detail(str(member[0]), str(member[1]))
        sent = {one.get("to") for one in telling.sends_of(current, key)
                if one.get("member")}
        passed = builder if builder and builder != lead and builder not in sent else None
        self.tell_unreached(key, str(ended.get("text")), passed=passed,
                            passed_why=None if passed or builder in sent else builder_why,
                            queue=current)

    def sends(self, key: str) -> list[dict]:
        """The newest record of each send of the member's notice `key`."""
        return [one for one in telling.sends_of(queue_file.read(self.repo, self.env), key)
                if one.get("member")]

    def tell_unreached(self, key: str, text: str, *, passed: str | None,
                       passed_why: str | None = None,
                       queue: queue_file.Queue | None = None) -> None:
        """When no send of the member's notice `key`, whose text is `text`, reached a
        name (none was a delivery, and none is still tried) and no director follow-up
        is already recorded, tell the director once, under `<key>:director`, naming
        who was not reached and why; `passed` is the builder passed over, never sent
        to, and `passed_why` why a queued build had no builder to send to."""
        current = queue_file.read(self.repo, self.env) if queue is None else queue
        if telling.sends_of(current, f"{key}:director"):
            return
        tried = [one for one in telling.sends_of(current, key)
                 if one.get("member")
                 and (not one.get("owner") or one.get("delivery") == telling.NOBODY)]
        if self.teller.comms is None or not tried or any(
                one.get("delivery") not in telling.NOT_DELIVERED
                or one.get("delivery") == telling.OFFLINE
                or one.get("retryable") is True for one in tried):
            return
        reasons = [f"{one.get('to') or 'no lead'}: {one.get('delivery')}"
                   + (f" ({one['why']})" if one.get("why") else "") for one in tried]
        if passed is not None:
            reasons.append(f"{passed}: not sent (comms reads no running session for it: "
                           f"{self.identity(passed)})")
        elif passed_why is not None:
            reasons.append(f"builder: not sent ({passed_why})")
        director = self.director()
        self.teller.tell_many(
            [director] if director else [], "director", f"{key}:director",
            f"For the director of {self.repo}: {text} It reached nobody: "
            + "; ".join(reasons) + ".", why_nobody="no director set")

    def tell_excused(self, member: queue_file.Member, who: str, fields: dict) -> None:
        """Tell main's owner, while a red spell holds, that a member landed past the
        target's own failures."""
        mains = queue_file.read(self.repo, self.env).mains
        red = mains[-1] if mains and mains[-1].get("event") == queue_file.RED else None
        if red is None or not red.get("owner"):
            return
        owner = str(red["owner"])
        intro = (f"{who} landed in {self.repo}'s queue at "
                 f"{str(fields.get('landing') or '')[:12]} past failures main has too, "
                 f"in the red spell since {str(red.get('since'))[:12]} you own: ")
        failures = fields["excused"]
        flakes = self.flaky_sentences(str(fields.get("batch") or ""))
        self.teller.tell_many(
            [owner], "excused", f"excused:{who}:{member.line}",
            f"{intro}{failing.said(failures)}.{''.join(flakes)}",
            summary=(f"{intro}{failure_preview(failures)}."
                     f"{telling.preview(flakes, str, separator=' ')}"))

    def flaky_events(self, batch_id: str) -> list[dict]:
        """The focused retest's flaky excuses for one batch, in record order."""
        return [one for one in queue_file.read(self.repo, self.env).events
                if one.get("event") == queue_file.FLAKY and one.get("batch") == batch_id]

    def flaky_sentences(self, batch_id: str) -> list[str]:
        """The landing notice's sentences for one batch's flaky excuses."""
        parts = []
        for flaky in self.flaky_events(batch_id):
            count = int(flaky.get("count") or 0)
            sentence = (f" {flaky.get('key')} fails at main now and then: excused here "
                        f"as flaky at main, {count} time{'s' if count != 1 else ''} in "
                        "the last seven days.")
            if flaky.get("listed"):
                sentence += " It is on the flake list for the next flake-fix round."
            parts.append(sentence)
        return parts

    def tell_listed_flakes(self, batch_id: str) -> None:
        """Tell the director from persisted listing events when the batch lands."""
        active = {one["key"]: one for one in retesting.flake_list(
            queue_file.read(self.repo, self.env).events, self.clock())}
        for flaky in self.flaky_events(batch_id):
            if not flaky.get("listed"):
                continue
            key = str(flaky.get("key"))
            listed = active.get(key)
            if listed is None:
                continue
            batches = [str(one) for one in listed["batches"] if one is not None]
            start = (f"For the director of {self.repo}: {key} was excused as flaky at main "
                     "twice within seven days (batches ")
            end = (") and is on the flake list for the next flake-fix round; "
                   f"`moxi rounds queue --repo {self.repo}` lists it.")
            self.tell_director(
                "flake", f"flake:{key}:{flaky.get('at')}",  # noqa: MX7 -- a notice key
                start + ", ".join(batches) + end,
                summary=start + telling.preview(batches, str) + end)

    def tell_end(self, member: queue_file.Member, kind: str, fields: dict) -> list[str]:
        """Tell a member's end, and tell each member ejected for a conflict with it
        that its blocker is out of the way; the names the end was sent to. A landing
        goes to the lead only while no queue owner is set: with one, the owner and the
        Landed line carry it, and the lead hears of ejections and leaves."""
        who = f"{member.name} {member.stage}"
        key = f"{kind}:{who}:{member.line}"
        failures = fields.get("failures") or []
        red_batch = (queue_file.read(self.repo, self.env).batch(str(fields.get("batch")))
                     if kind == queue_file.EJECTED and failures else None)
        summary = None
        if kind == queue_file.LANDED:
            text = (f"{who} landed in {self.repo}'s queue at "
                    f"{str(fields.get('landing') or '')[:12]}, batch {fields.get('batch')}.")
            if fields.get("carried"):
                text += " " + self.carried_sentence(fields["carried"])
            if fields.get("excused"):
                excused = fields["excused"]
                intro = text + " It landed past failures the target has too: "
                flakes = self.flaky_sentences(str(fields.get("batch") or ""))
                text = f"{intro}{failing.said(excused)}.{''.join(flakes)}"
                summary = (f"{intro}{failure_preview(excused)}."
                           f"{telling.preview(flakes, str, separator=' ')}")
                self.tell_excused(member, who, fields)
        elif kind == queue_file.EJECTED:
            reason = ("CI red: confirmation failed" if red_batch else fields.get("reason"))
            text = f"{who} was ejected from {self.repo}'s queue: {reason}."
        else:
            text = f"{who} left {self.repo}'s queue: {fields.get('reason')}."
        reached = self.tell_member(
            member, kind, key, text,
            lead_copy=kind != queue_file.LANDED or not self.teller.queue_owner(),
            red_batch=red_batch, failures=failures, summary=summary)
        if kind == queue_file.LANDED:
            self.tell_listed_flakes(str(fields.get("batch") or ""))
        how = {queue_file.LANDED: "landed", queue_file.EJECTED: "was ejected",
               queue_file.LEFT: "left the queue"}[kind]
        queue = queue_file.read(self.repo, self.env)
        for blocked in queue.members.values():
            if blocked.state != queue_file.EJECTED or blocked.blocker != who:
                continue
            what = (f"{self.merge_line('its target')}, run moxi rounds check, make "
                    "any drift re-check owed, and finish again"
                    if kind == queue_file.LANDED else
                    "finish again as it is: the conflict may not come back")
            self.tell_member(
                blocked, "blocker", f"blocker:{blocked.name} {blocked.stage}:{blocked.line}",
                f"{blocked.name} {blocked.stage} was ejected from {self.repo}'s queue for "
                f"a conflict with {who}, which {how}. Next: {what}.")
        return reached

    def drop_branch(self, branch: str, ref: str | None) -> None:
        """Remove a batch's ref from the remote, when it was pushed, and its local
        branch."""
        if ref is not None and self.ci is not None:
            self.ci.remove(self.place, ref, timeout_s=self.remote_bound())
        try:
            if (places.worktree_git_dir(self.place) is not None
                    and self.free_place(self.place)):
                there = QueueGit(self.place)
                there.drop_merge()
                there.run_git("checkout", "--quiet", "--detach")
            QueueGit(self.root).run_git("branch", "-D", "--quiet", branch, ok=(0, 1))
        except GitError as exc:
            self.say(f"lander of {self.repo}: {branch} is not deleted: {exc}")


def failure_preview(failures: list[dict]) -> str:
    """Name the first failures by job and test, then count the rest."""
    return telling.preview(failures, lambda failure: failing.said([failure])) or "no failure listed"


def staying(member: queue_file.Member, facts: dict | None) -> str:
    """The sentence, with the space before it, that a notice of `STAYING_NOTICES` about
    `member` ends with; empty for a plain build (`levels.plain_facts`). `facts` is what
    its round says of its open build (`levels.of_build`); None, where the round can't be
    read or holds none, reads the member's own level and rank, with no kind. A build
    marked urgent before levels stays urgent (`queue_log.STAYS_URGENT`); one whose level
    never runs, by its `as_set`, waits for a release by `mark`; any other stays at its
    level (`levels.words`), and a fix job tied to its stage walks at that level."""
    if facts is None:
        record = (None if member.level is None else
                  {"level": member.level, "as_set": member.as_set, "rank": member.rank})
        facts = levels.reading(record, (member.urgent_by or member.by or "")
                               if member.old_urgent else None)
    if levels.plain_facts(facts):
        return ""
    if facts["old_urgent"]:
        return f" {queue_log.STAYS_URGENT[0].upper()}{queue_log.STAYS_URGENT[1:]}."
    said = levels.words(facts["level"], facts["kind"], facts["rank"])
    if facts["as_set"].get("runs") == queue_file.NEVER:
        return (f" It is {said}: nothing builds its fix until a lead releases it with "
                f"moxi rounds mark {member.name} {member.stage} --level LEVEL --reason "
                "TEXT.")
    return (f" It stays {said} until it lands or is dropped: queue its fix job with moxi "
            f"launcher queue add --brief-file FILE --round {member.name} --stage "
            f"{member.stage} --step build, then finish it again.")


def _member_source_key(record: dict) -> str | None:
    """The logical notice key of a member send record, or None for any other row."""
    to, member = record.get("to"), record.get("member")
    if not to or not member or len(member) != 2:
        return None
    source = record.get("source_key")
    if isinstance(source, str) and source:
        return source
    return str(record.get("key") or "").removesuffix(f":{to}")


def _director_source_key(record: dict) -> str | None:
    """The member notice key a director follow-up row belongs to, or None."""
    source = record.get("source_key")
    if isinstance(source, str) and source.endswith(":director"):
        return source.removesuffix(":director")
    if record.get("about") != "director":
        return None
    local = str(record.get("key") or "")
    to = record.get("to")
    base = local.removesuffix(f":{to}") if to else local.rsplit(":", 1)[0]
    return base.removesuffix(":director") if base.endswith(":director") else None


def _disjoint_why(shared: list[str], meeting: list[str]) -> str | None:
    """Why the two changes may not be carried past each other: a shared path on main's
    side, or a path both change. None when neither is."""
    if shared:
        return "main's change holds a shared path: " + ", ".join(shared)
    if meeting:
        return "the batch and main both change " + ", ".join(meeting)
    return None


def _ran_fields(ran, ended: str) -> dict:
    """What a carry's `check` records of a run: its argv, exit code, end, duration and
    output, and the check lock's place it held."""
    return {"argv": list(ran.argv), "exit_code": ran.exit_code, "ended": ended,
            "duration_s": ran.duration_s, "output": ran.output,
            **{key: ran.held[key] for key in LOCK_FIELDS if key in ran.held}}


def _check_end(what: str, code: int | None, ended: str, timeout_s: float
               ) -> tuple[str | None, str | None]:
    """How a carry's check `what` ended: why it refuses the carry, and why the machine
    ended it; both None when it passed. An end for memory, at the time limit, by a
    signal, a run that could not start and `MACHINE_EXIT` are the machine's."""
    if ended == "exit" and code == 0:
        return None, None
    if ended == "exit" and code == MACHINE_EXIT:
        return None, f"{what} exited {MACHINE_EXIT}, which says the machine failed it"
    machine = {"memory": f"{what} ended for memory",
               "time": f"{what} ran past its {timeout_s:g} s limit",
               "signal": f"{what} ended by a signal",
               "could not start": f"{what} could not start"}.get(ended)
    if machine is not None:
        return None, machine
    return f"{what} exited {code}", None


def _check_words(check: dict) -> str:
    """What decided a carry, as its landing notice says it."""
    took = check.get("duration_s")
    took = "" if took is None else f" in {float(took):g} s"
    same = check.get("same_tree")
    if same:
        tree = f"its tree is {str(same)[:12]}'s, which CI read green"
        if check.get("kind") == LOCAL_CHECK:
            return f"{tree}, and ci.local passed{took}"
        return f"{tree}, and no local check is declared"
    if check.get("kind") == SCOPED_CHECK:
        return f"the scoped check of the merge passed{took}"
    return "no check of the merge is recorded"


def _retest_failed_heads(queue: queue_file.Queue) -> set:
    """The heads at which a focused retest found a test failing twice at main."""
    return {run.get("head") for batch in queue.batches for run in batch.runs
            if run.get("kind") == RETEST and run.get("state") == "read"
            and any(test.get("class") == retesting.FAILS_MAIN
                    for test in run.get("tests") or ())}


def _newest(runs: list[dict], kind: str, **fields) -> dict | None:
    """The newest of `runs` of `kind` whose `fields` match."""
    return next((one for one in reversed(runs) if one.get("kind") == kind
                 and all(one.get(key) == value for key, value in fields.items())), None)


def _read_differs(last: dict | None, read: queue_ci.Read) -> bool:
    """Whether `read` is to be recorded after the read event `last`: there is none, or
    its reading, pending gates or cancelling runs differ."""
    return (last is None or last.get("reading") != read.word
            or list(last.get("running") or ()) != list(read.running)
            or list(last.get("waiting") or ()) != list(read.waiting)
            or list(last.get("cancelling") or ()) != list(read.cancelling))


def _recorded_attempts(events: Iterable[dict]) -> dict[str, int]:
    """The attempt each run of the cancel `events` was cancelled at, the last naming it
    winning."""
    found: dict[str, int] = {}
    for event in events:
        attempts = event.get("attempts")
        if isinstance(attempts, Mapping):
            found.update({str(run): attempt for run, attempt in attempts.items()
                          if queue_ci.is_attempt(attempt)})
    return found


def _attempts_field(attempts: Mapping[str, int | None], runs: Iterable[str]) -> dict:
    """A cancel's `attempts`, each of `runs` with the attempt it was cancelled at; no
    field where none is known. A reader that knows no attempts reads past it."""
    known = {str(run): attempts[str(run)] for run in runs
             if queue_ci.is_attempt(attempts.get(str(run)))}
    return {"attempts": known} if known else {}


def _rerun_by_hand(event: dict, read: queue_ci.Read) -> set[str]:
    """The runs of the cancel `event` that `read` finds at a later attempt than the one
    the event recorded; none where either side gives no attempt."""
    recorded = _recorded_attempts([event])
    return {str(run) for run in event.get("runs") or ()
            if str(run) in recorded and queue_ci.is_attempt(read.attempt_of(str(run)))
            and read.attempt_of(str(run)) > recorded[str(run)]}


def _running(read: queue_ci.Read) -> dict:
    """A read event's pending run, gate and cancellation fields, where present."""
    return {
        **({"running": list(read.running)} if read.running else {}),
        **({"waiting": list(read.waiting)} if read.waiting else {}),
        **({"cancelling": list(read.cancelling)} if read.cancelling else {}),
    }


def _runs(event: dict) -> str:
    return ", ".join(map(str, event.get("run") or [])) or "unknown"


def owed_heads(queue: queue_file.Queue) -> list[str]:
    """The target's heads owed a read, oldest first, none of them read to its end: each
    the lander pushed for a full run and has not given up since, and each whose full run
    was read going, by hand or on a schedule as much as by the lander. A head read going
    is owed while its newest read says a run is there (anything but `absent`) and no
    full run of the target, at any head, has been read to its end since it was first
    read so: a newer result already says what the target is, and an older one recorded
    after it would turn it."""
    first: dict[str, int] = {}
    pushed: set[str] = set()
    going: dict[str, int] = {}
    ended = -1
    for index, one in enumerate(queue.events):
        if one.get("event") in (queue_file.GREEN, queue_file.RED):
            ended = index
            continue
        if one.get("event") != queue_file.RUN or not one.get("head") or one.get("batch"):
            continue
        head, kind = str(one.get("head")), one.get("kind")
        if kind == GAVE_UP:
            first.pop(head, None)
            pushed.discard(head)
            going.pop(head, None)
            continue
        if kind == PUSHED:
            pushed.add(head)
            first.setdefault(head, index)
        elif kind == READ and one.get("reading") == ci.ABSENT:
            going.pop(head, None)
            if head not in pushed:
                first.pop(head, None)
        elif kind == READ:
            going.setdefault(head, index)
            first.setdefault(head, index)
    return [head for head in sorted(first, key=first.__getitem__)
            if queue.main_at(head) is None
            and (head in pushed or going.get(head, ended) > ended)]


def main_owed(queue: queue_file.Queue) -> bool:
    """Whether a head is still owed a read (`owed_heads`), so the lander stays. A head
    the lander pushed is read or given up within one full run, or two `ABSENT_S`
    windows after its pushes; one read going is read until its run ends, its read says
    no run is there, or a newer full run is read first."""
    return bool(owed_heads(queue))


def _main_red(queue: queue_file.Queue) -> bool:
    """Whether main is known red: the newest full run read on the target is `red`."""
    return queue.is_target_red()


def _given_up(runs: list[dict]) -> bool:
    """Whether a head's `runs` give it up for good: its newest give-up is after two
    pushes, or for want of a ref, not a quiet one (`UNNEEDED_WHY`)."""
    given_up = _newest(runs, GAVE_UP)
    return given_up is not None and given_up.get("why") != UNNEEDED_WHY


def _refused(pushed: dict) -> bool:
    """Whether a `pushed` run records a push the remote refused; one recorded with no
    code reads as gone out."""
    return pushed.get("code") not in (None, 0)


def _never_pushed_out(runs: list[dict]) -> bool:
    """Whether a head's `runs` push it at least once, every push refused, and its
    newest read finds its full run absent."""
    pushes = [one for one in runs if one.get("kind") == PUSHED]
    last = _newest(runs, READ)
    return (bool(pushes) and all(_refused(one) for one in pushes)
            and last is not None and last.get("reading") == ci.ABSENT)


def _first_line(said) -> str:
    """The line that quotes a refusal's words: its first `repo:` line, else its first
    non-blank line (`checking.refusal_line`)."""
    return checking.refusal_line(said) or "no words given"


def _where(name: str, settings) -> write.Where:
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    return write.Where(home.project, home.rounds_dir, slug)


class QueueGit(finishing.MergeGit):
    """The git calls of the lander, in the repo or worktree at `root`."""

    def run_git(self, *args: str, ok: tuple[int, ...] = (0,)) -> tuple[int, str]:
        return self._run(*args, ok=ok)

    def drop_merge(self) -> None:
        """Drop a merge under way in the lander's own worktree, with whatever a command
        run in it wrote to a tracked file: `git merge --abort` refuses over such a file,
        and nothing there is anyone's work."""
        if self.merging():
            self._run("reset", "--quiet", "--hard")

    def conflict_paths(self) -> frozenset[str]:
        """The paths a stopped merge left unmerged, read with `-z`, so a path is named
        as `changed_paths` names it whatever bytes it holds."""
        return frozenset(rebuilding.unmerged(self))

    def trees(self, commits) -> dict[str, str]:
        """The tree of each commit of `commits` git has, by commit, read in one call;
        a commit git no longer has is left out."""
        wanted = list(dict.fromkeys(commits))
        if not wanted:
            return {}
        _code, out = self._run("cat-file", "--batch-check",
                               stdin_data="".join(f"{one}^{{tree}}\n" for one in wanted))
        found = {}
        for one, line in zip(wanted, out.splitlines(), strict=False):
            parts = line.split()
            if len(parts) == 3 and parts[1] == "tree":
                found[one] = parts[0]
        return found

    def tracked_paths(self, commit: str) -> tuple[str, ...]:
        """The paths tracked by ``commit``, in tree order."""
        _code, out = self.run_git("ls-tree", "-r", "--name-only", "-z", commit)
        return tuple(one for one in out.split("\0") if one)


__all__ = ["CARRY_MERGE_FAILED",
           "CONFIG_STEP",
           "LANDER",
           "Outcome",
           "PASS_STEP",
           "ROUND_STEP",
           "WORKTREE_STEP",
           "QUEUE_PLACE", "BRANCH_PREFIX", "ABSENT_S", "LOCAL_JOB", "NOT_REREAD",
           "CARRY", "CARRY_WAIT", "CARRY_WAIT_S", "CARRY_WAITS_MAX", "MACHINE_EXIT",
           "READ_FAILS_MAX", "SERVER_WAIT_S", "SERVER_WAIT_MAX_S", "IS_SERVER_ERROR", "server_wait_s",
           "GAVE_UP", "NO_REF_WHY", "UNNEEDED_WHY", "place_of", "take",
           "FIRST_RED_DIR", "first_red_file",
           "take_batched",
           "pass_telling",
           "step", "owed_heads", "main_owed", "QueueGit"]

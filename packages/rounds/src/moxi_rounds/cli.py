"""`moxi rounds`: the rounds command.

    moxi rounds open ROUND --description TEXT [--flow NAME] [--record PTR] [--lead NAME]
                     [--asked PTR | --broken use|data|landings --proof PTR] [--as NAME]
    moxi rounds fix add PROJECT NAME --package P [--package P] --file PATH...
                        --text TEXT [--see PTR] [--after ROUND:B<n>] [--as NAME]
    moxi rounds fix list PROJECT [--json]
    moxi rounds fix group PROJECT [--open] [--as NAME]
    moxi rounds fix back PROJECT NAME --reason TEXT [--as NAME]
    moxi rounds fix off PROJECT NAME --reason TEXT [--as NAME]
    moxi rounds later add PROJECT|ROUND TEXT --until WAIT... [--owner NAME] [--record PTR]
                          [--as NAME]
    moxi rounds later wait PROJECT ID --until WAIT... [--as NAME]
    moxi rounds later done PROJECT ID --record PTR [--as NAME]
    moxi rounds later remove PROJECT ID --reason TEXT [--record PTR] [--as NAME]
    moxi rounds later list [PROJECT|ROUND] [--due] [--ended] [--json]
    moxi rounds fold ROUND [--records-only --record PTR] [--as NAME]
    moxi rounds verdict ROUND REPORT.md [--as NAME]
    moxi rounds commission ROUND STAGE --builder NAME --kind KIND [--record PTR] [--existing]
                           [--rank N] [--unblocks REF] [--reason TEXT]
    moxi rounds commission ROUND --repo KEY --branch NAME --builder NAME --kind KIND
                           [--slice ID=TEXT --minutes N]... [--record PTR] [--existing]
                           [--rank N] [--unblocks REF] [--reason TEXT]
                           [--as NAME]
    moxi rounds brief ROUND STAGE --role build|fix|merge|check [--slices FILE]
                      [--report FILE] [--base-read PATH]... [--note TEXT] [--out FILE]
                      [--as NAME]
    moxi rounds claim [ROUND STAGE] [--role ROLE] [--no-session] [--as NAME]
    moxi rounds check [ROUND STAGE] [--step NAME | --full] [--timeout-s N] [--no-wait]
                      [--here | --lane NAME] [--first] [--as NAME]
    moxi rounds check [ROUND STAGE] --if-due [--early] [--first] [--timeout-s N]
                      [--no-wait] [--as NAME]
    moxi rounds precheck [ROUND STAGE] [--part ID | --wait] [--as NAME]
    moxi rounds render [ROUND STAGE] [--max-pages N] [--no-wait] [--as NAME]
    moxi rounds finish [ROUND STAGE] [--again ID | --leave] [--as NAME]
    moxi rounds merge-target [ROUND STAGE] [--as NAME]
    moxi rounds ask ROUND|PROJECT TEXT --from PTR [--blocks LIST|none] [--record PTR]
                    [--option K=TEXT]... [--see PTR]... [--tags LIST] [--as NAME]
    moxi rounds ask ROUND TEXT --build B<n> [--blocks LIST|none] [--option K=TEXT]...
                    [--see PTR]... [--tags LIST] [--as NAME]
    moxi rounds ask ROUND|PROJECT ID [--option K=TEXT]... [--retire K]... [--see PTR]...
                    [--as NAME]
    moxi rounds ask ROUND|PROJECT ID --prepared FILE [--as NAME]
    moxi rounds ask ROUND --adopt P<n> [--blocks LIST [--record PTR]] [--as NAME]
    moxi rounds ask PROJECT --move ROUND:Q<n> [--record PTR] [--as NAME]
    moxi rounds rule ROUND|PROJECT [ITEM] --record PTR [--text TEXT] [--said SAID]
                     [--chose K] [--reason TEXT] [--standing] [--scope SPEC] [--stages LIST]
                     [--until WHAT] [--supersedes C<n>|S<n>] [--tags LIST]
                     [--build-kind KIND] [--as NAME]
    moxi rounds rule ROUND|PROJECT Q<n>|P<n> --answered-by REF [--tags LIST] [--as NAME]
    moxi rounds mark ROUND Q<n> --blocks LIST|all | --reopen [--as NAME]
    moxi rounds mark PROJECT P<n> --reopen [--as NAME]
    moxi rounds mark ROUND|PROJECT Q<n>|P<n> --put --record PTR [--as NAME]
    moxi rounds mark ROUND --flow NAME [--as NAME]
    moxi rounds mark ROUND --lead NAME [--as NAME]
    moxi rounds mark ROUND --broken use|data|landings --proof PTR [--as NAME]
    moxi rounds mark ROUND C<n> --tags LIST [--as NAME]
    moxi rounds mark PROJECT S<n> --tags LIST [--as NAME]
    moxi rounds mark ROUND B<n> --after LIST [--as NAME]
    moxi rounds mark ROUND B<n> --needs LIST [--as NAME]
    moxi rounds mark ROUND B<n> [--start-builder NAME]
                     [--start-queued --brief FILE [--harness H[,H...]]]
                     [--start-kind KIND [--unblocks REF] [--reason TEXT] [--record PTR]]
                     [--as NAME]
    moxi rounds mark ROUND B<n> --start-clear [--as NAME]
    moxi rounds mark ROUND B<n> --park|--release --record PTR|--reason TEXT [--as NAME]
    moxi rounds mark PROJECT --park|--release --record PTR|--reason TEXT [--as NAME]
    moxi rounds mark ROUND B<n> --brief FILE [--as NAME]
    moxi rounds mark ROUND B<n>.L<k> --fixed --commit SHA [--commit SHA]...
                     --no-behaviour-change [--as NAME]
    moxi rounds mark ROUND B<n> --done-when yes|wait --ran TEXT --saw TEXT
                     [--until TEXT] --record PTR [--as NAME]
    moxi rounds mark ROUND B<n>.W<k>|B<n>.M<k> --done --record PTR [--as NAME]
    moxi rounds mark ROUND B<n>.W<k> --misfiled --record PTR [--as NAME]
    moxi rounds mark ROUND B<n>.M<k> --accept|--reject|--major --record PTR [--as NAME]
    moxi rounds mark ROUND thread:NAME --close|--accept-risk --record PTR [--as NAME]
    moxi rounds mark ROUND B<n> --resync [--as NAME]
    moxi rounds mark ROUND REPORT.md --reread [--as NAME]
    moxi rounds mark ROUND --restamp --record PTR [--as NAME]
    moxi rounds drop ROUND --by lead|operator --record PTR [--withdraw-questions]
                     [--as NAME]
    moxi rounds drop ROUND B<n> --by lead|operator --record PTR [--as NAME]
    moxi rounds drop --leftovers [--refs] [--remove] [--json]
    moxi rounds next [ROUND] [--json]
    moxi rounds queue [--repo KEY] [--resume | --drop-undelivered] [--since WHEN] [--json]
                      [--as NAME]
    moxi rounds line --first ROUND STAGE [--as NAME]
    moxi rounds line --hold REPO --name NAME [--workers N] [--wait-s S] -- COMMAND...
    moxi rounds land --repo KEY
    moxi rounds quiet [--patience-minutes N] [--give-up-minutes N] -- COMMAND ...
    moxi rounds throughput [--repo KEY] [--days N] [--round ROUND | --since WHEN] [--json]
    moxi rounds place ROUND STAGE [--json]
    moxi rounds serve [--probe]
    moxi rounds next --schema design|build|step|majors|retro|answer
    moxi rounds show ROUND [--json]
    moxi rounds list [PROJECT] [--closed] [--lead NAME] [--json]
    moxi rounds list [PROJECT] --waiting [--summary] [--json]
    moxi rounds list [PROJECT] --numbers [--json]
    moxi rounds list ROUND --questions [--view docket|ratify] [--json] [--out DIR]
    moxi rounds list PROJECT --questions [--json] [--out DIR]
    moxi rounds list [PROJECT] --tags [--json]
    moxi rounds search PROJECT [WORDS...] [--tags LIST] [--untagged] [--all] [--json]

`ROUND` is `<project>/<slug>` and `PROJECT` a project's key. `PTR` is a pointer: to
where the operator said something, or to where a question came from. It is
`comms:<digits>`, `<session>@<UTC time>`, an `https://` URL, `file:<path>#<anchor>` or
`page:<page>/<act id>@<UTC time>`, the operator's act on a page.
`ITEM` is what a ruling is on: a question's id for its answer, `park:Q<n>`,
`narrow:Q<n>=LIST|none` or `withdraw:Q<n>`; with none the ruling stands on its own.
`skip:STEP`, or `skip:STEP:B<n>` for a step of one stage, says a step is not done; a
skip of the questions step, `skip:docket:B<n>`, lets that stage past the questions that
hold it then, and a question asked or widened onto the stage later holds it. A round
follows the flow its log recorded, whatever the config says since. `mark --flow NAME`
moves it up: to a later tier that has every step it follows, or to the config's
current steps of its own flow when those have every step it follows. Any other move is
the operator's, `flow:NAME`, and a change of flow is corrected by another.
A stage is out of the plan by the item `unstage:B<n>`, while it has no open or finished
build; it does not come back, and the same work planned again takes a new id.
`mark ROUND B<n> --after LIST` makes a stage wait for more stages, which anyone may do,
and the item `unafter:B<n>=B<m>` takes one off. `mark ROUND B<n> --needs LIST` makes
it wait for builds of other rounds, each `<project>/<slug>:B<m>`, and the item
`unafter:B<n>=<project>/<slug>:B<m>` takes one off. Neither of those two rulings is taken
back. Where `start_when_ready` is on, rounds commissions a stage by itself once what it
waits for has finished, and tells the round's lead: `mark ROUND B<n> --start-builder
NAME` names the builder it gets (else the round's lead), `--start-queued --brief FILE`
gives the body of its builder's brief, so it is also queued, `--start-kind KIND` gives
its kind (else the round's kind, else `start_kind`), with `--unblocks`, `--reason` and
`--record` as a commission takes them, and `--start-clear` takes all of it back. `mark ROUND B<n> --park --record PTR` parks a stage, which waits on purpose,
PTR where that was said (or `--reason TEXT`), and `--release` takes that off; on a
PROJECT either is of every stage of it, later ones too, but a stage's own mark wins over
its project's. A stage with an open build is parked by its level: the build goes to the
level that never runs, and its release puts it back at its kind's level, or the one it
had. A park mark is shown and refuses nothing, and a commission of the stage releases it.
`--hold` is refused, naming `--park`.
`mark ROUND B<n> --brief FILE` sizes a worker's brief before the worker gets it:
its data block names the stage and one slice the stage declares, given no more than
the project's `slice_minutes`, or one verification (`verify = "build"`, `"design"` or
`"retro"`), or, for a stage that declares no slices and so is one, neither; a pass is
recorded with the brief's SHA-256.
A ruling is corrected by a later one: `--supersedes` names the earlier ruling of the
same thing that this one replaces, and the item `revoke:C<n>` (`revoke:S<n>` on a
project) takes a ruling back with nothing in its place.
`rule` prints each ruling as it was recorded, with its tags.
A ruling or a question may carry tags, `--tags LIST`: short index words, lower-case
letters, digits and `-`, up to 8, separated by commas. An answer to a question takes
the question's tags before any given. `mark ROUND C<n> --tags LIST` (`mark PROJECT S<n>`
for the register) sets a ruling's tags from then on, with no pointer, on any round and
any ruling, replaced or taken back included; `--tags ""` takes them away. `rule` and
`mark` note a tag no other ruling or question of the project carries, and `list --tags`
lists the tags in use, with how many rulings and questions carry each.
`search PROJECT` finds the rulings of substance of a project, its register and every
round of it: each query word starts a word of a ruling's sentence, its tags or the
sentence of the question it answers, case and accents folded, and a ruling matches
when every word does; `--tags` matches a ruling carrying any of them, and either
matches when both are given; `--untagged` lists the rulings that stand with no tags.
A replaced ruling is found as the one that stands in its place, and one taken back is
left out, unless `--all` lists both. Hits are `S<n>` or `<project>/<slug>:C<n>`, the
register first and then the rounds by when they opened.
`fix add` puts a small fix on its project's list: a name, the package it is in (or two),
each file it is expected to change, relative to the repo's root, and what is wrong.
`fix list` shows the waiting ones by package, oldest first, with what holds each, then
those in a group. `fix group` prints the groups the list would make, and with `--open`
makes them: one round each, `fixes-<package>-<n>`, in the flow `fix`, with the note
`small-fixes.md` holding each fix's text and its one stage commissioned. A group takes
the waiting fixes of one package, or of two a fix shares, oldest first, within
`small_fixes_files` files and `small_fixes_most` fixes, and is made with at least
`small_fixes_least` of them or once its oldest has waited `small_fixes_days` days. The
build's landing makes its fixes fixed; `fix back` sends one it left out back to wait
before the finish, a dropped round sends all back, and `fix off` takes a waiting one off.
Where the project's `small_fixes` is `grouped`, a round in a flow with no design step is
opened and commissioned only by a group, or opened with `--asked PTR` for what the person
asked to have now (an agent's own find goes on the list, however small) or `--broken
use|data|landings --proof PTR` for something broken now; a commission goes by the
project the build is in.
The notice timer's pass makes the due groups; while `notices.timer` is off, `list` ends
with a line for each project that has one due.
`later add` puts work off until what it waits for has come: an item with its words, one
`--until` or more (a build, `installed:` a build, `round:` a round, or a date), and an
owner to hear of it first. It goes on its project's list, never a round's, so a round's
close neither waits for it nor takes it away. When what it waits for comes, can never
come or can't be read for a day, the item is due and its owner is told, or else its
round's lead, the project's lead or comms' queue owner. `later wait` sets a new wait,
`later done` ends it with what shows it, `later remove` takes it off with the reason, and
`later list` shows the due ones first, then those waiting. A small fault never goes on
this list: it goes on the small-fix list (`fix add`, with `--after` for a build).
`fold` freezes the round's design: it copies `design.md` in the round's folder to
`versions/design-v<N>.md` and records that version with what the design's data block
declares. A question, a stage, a stage another waits for and a wider hold are added to
the round at once; what the block takes away is recorded as pending and changes
nothing until a verdict or the operator's ruling applies it. Freezing a design again
leaves it with no standing until a re-check reads what changed. `fold --records-only
--record PTR` is the lead's call that the new version changes records only: no pass is
asked for, and the design keeps the standing it had, a design that was sent back
standing at the lead's decision from then on. It is refused when the block's
questions, its stages, what a question holds up or what a stage waits for differ from
the version before. A question since ruled or withdrawn that the block leaves out is
no difference. The block's ruling searches, `[[search]]`, are run at each freezing and
stored with their hits; where the trace check holds the round to them, each hit outside
the round is owed a trace row or a place in `passed`, and a row may cite another
round's ruling as `<project>/<slug>:C<n>`.
`verdict` records the verdict of a report, run by whoever wrote it: it reads the
report's data block and records it against the version of the design the report says
its pass read, whatever was frozen or edited since. A report of a design, of a build,
of a report step of your own, a majors report and a retro report are the kinds
recorded. A verdict that finds its version publishable takes
out of the round what that version's block took away; one that sends the design back
takes out nothing. The design's standing is the newest verdict of its current version,
and `none` after a design is frozen again. One full pass reads a design; a second
report of a full pass is recorded with the flag `extra-full-pass`. A report whose model is in a weaker tier
of the `models` setting than its pass is held to is recorded with the flag
`model-below-tier`. A report of a build is recorded against the head it read, the tip
of the build's branch or an ancestor of it, and not from the build's builder. It lists
every finding the build holds as open, in some state, and the newest report that lists
a finding sets its state: `open`, `fixed` or `no-action`. A finding new to the build
takes an id no earlier report of the stage used. The lead may mark a `minor` or `note`
finding fixed without a re-check, `mark ROUND B<n>.L<k> --fixed --commit SHA...
--no-behaviour-change`, naming every commit of the fix and stating that it changes no
behaviour. A build's verification counts at its tip when its newest report is
`publishable` and every commit since the head it read is named by such a mark or is a
merge of the target that brought no change to the build's paths; otherwise a re-check
of the commits since is owed. Where the step that would answer a stage's done-when
line is skipped or absent, the lead answers it with `mark ROUND B<n> --done-when
yes|wait --ran TEXT --saw TEXT [--until TEXT] --record PTR`, and finish refuses the
landing until that answer counts at the tip by the same rule. A `wait` is a waiting
item that holds the close. Each `[[wait]]` of a build's report, work that waits on
the operator, is an open waiting item of the round, `B<n>.W<k>`, from the moment the
report is recorded. It holds the round's close and is listed by `list --waiting` until
`mark ROUND B<n>.W<k> --done --record PTR` names what shows it done, PTR a pointer
or the id of a commit the build's repo holds. A later report of the same build may list
the item again with the same sentence; it is the same item. A waiting item is work only
the operator can do; an agent's own work is a finding, and `verdict` says so under any
report that lists a waiting item. Once the build whose report filed agents' work as a
waiting item has ended, the lead repairs it with `mark ROUND B<n>.W<k> --misfiled
--record PTR`: it stays open and holds the close until `--done`, and is listed as agents'
work, never among the operator's. Each
`[[decision]]`, an as-built choice the operator would notice, is a record of the round,
`B<n>.M<k>`, with the options `accept` and `reject`. One the close waits for the
operator to rule (the flow has an unskipped `ratify` step, the project's `ratify`
setting names its weight, and its build is finished and declared it) is the operator's
to rule with `rule ROUND B<n>.M<k>=accept|reject --record PTR`; any other minor one of a
finished build is the lead's to settle with `mark ROUND B<n>.M<k> --accept|--reject
--record PTR`, and `mark ROUND B<n>.M<k> --major --record PTR` makes a decision major.
A later report may list it again as heavy or heavier, never lighter. A rejected
decision owes a fix, a waiting item `B<n>.M<k>` until `mark ... --done --record PTR`
names it. A report of `kind = "majors"`, by a
checker who built none of the stages it names, declares the decisions no build report
carries.
The lead repairs a record by deriving it again, never by giving a value: `mark ROUND
B<n> --resync` moves the base of the stage's open build to the newest commit of it the
target still has, only after the target's history was rewritten under it; `mark ROUND
REPORT.md --reread` reads a recorded report again at the bytes its verdict recorded
and adds the findings, waiting items and decisions its record lacks, and is refused
when it would take away or change anything. Neither names a ruling, a skip or a
verdict word. `mark ROUND --restamp --record PTR` re-stamps the design's current
version with the digest of its frozen copy, when an edit outside the round rewrote
the copy and `design.md` alike; `--record` names where the lead said what edited them.
It changes no standing, and is the one repair an ended round takes.
`commission` authorizes the build of a stage of the plan once its step waits for
nothing: it reads the target (the repo's `into` setting, else the branch checked out
at the project's root) and takes the target's head as the build's base, cuts the
stage's branch from it and adds its worktree under `worktree_dir` as
`<repo>/<branch>`, makes its scratch folder in rounds' cache directory, writes a
marker naming the build in each, and records the build. A `/` or `%` in a branch is
written `%2F` or `%25` in a path. `--existing` builds on a branch that is there: one
strictly inside or around another open build's branch is taken, and `finish` orders the
two; one that overlaps another open build's, or that came onto the target by another
build's finish, is refused. A repo's branch has one
open build at a time, across every round. In a flow that does not verify its design,
a round builds one stage in a repo, and `commission ROUND --repo KEY --branch NAME`
declares the stage as it commissions it, under the lowest `B<n>` the round has not
used, with the slices `--slice ID=TEXT --minutes N` give; it is refused while the repo
has a stage with no open or finished build, which is commissioned by its id, and
while a question open on every stage would hold the new one. A stage whose build was
dropped is commissioned again under its id. A commission stopped before
it recorded the build is run again: it keeps the worktree whose marker names its own
stopped run, and refuses any other folder at either place, naming it. It prints the
commission block, which goes first in the builder's brief: the build's folders, the
commands the builder runs, who finishes and after what, what the build step reads, the
rulings the design cites for the stage as they stand now, the slices, the operator's
skips, and the brief lines: `defaults.brief`'s, then the repo's own `brief`. Then it
tells the lead which standing rulings name the repo in their scope and are cited by no
row. `next` prints, with a stage whose
build is open, each ruling recorded since its block that reaches the stage.
`brief` writes, for a stage's open build, the briefs its workers are handed
(`briefing`): one for a build, holding every slice of the `--slices` file in order,
after the stage's base brief; one for a fix, holding every open finding of the
`--report` in order, or one per group when `--slices` splits them; one for a merge or a
check. Each holds the data block, a fixed line naming the round, stage, role, lead and
round folder, the commission block and the rulings changed since, the role's paragraph,
the slice list (a split fix's or a merge's own slice marked), or for a fix with no
`--slices` the findings in order (for a check, what `next` prints for the verification
step), the stop line (not for a check), the repo's `role_brief` lines and the `--note`.
Each worker's brief is sized as `mark --brief` sizes one, and no file is written over.
`check` runs the repo's declared check for a build at its tip and records the run: in
the build's worktree, which must be clean with the build's branch checked out, on a
build that has work, with no shell, stdin closed, no `GIT_` variable, its output in
`check-<n>.log` in the build's scratch folder, and its whole process tree ended at the
check's `timeout_s` (or `--timeout-s`, else 3600 s): SIGINT, then SIGKILL 30 s later.
Up to `check_lock.at_once` runs at a time on the machine (one by default) hold a place
of the check lock: a run waits in line, taking a place in the order the runs asked (a
lander's first) and beside others only when memory allows, or with `--no-wait` is
refused while no place can be taken now. Everything the run started is ended before its
place frees. In a project that names lanes (`[projects.<key>.lanes.<name>]`), a run of
its check that can't take a place here at once goes to the first of those lanes that is
free now, over ssh, under that machine's own check lock, and else waits here;
`--here` (or `--urgent`, its other name) keeps it here and `--lane NAME` sends it to
that lane. A project that sets `check_places` names those lanes and this machine in its
own order instead, and a check goes to the first of them that fits the build and can
start it. A check by CI and a step of your own run here. Each ticket a run takes carries
its build's urgency level and rank, and the check of a parked build is refused. The run
is recorded with its commit, the place it held, that
commit's merge-base with the target, the argv as it ran, its exit code and its
duration; when the tip moved or the worktree changed while it ran, nothing is
recorded. Run with no round in a build's worktree, it checks that build. A check
counts for a gate only at the tip being finished, with the command the repo declares
then.
`check --if-due` runs nothing when a run of the check stands at the tip, green or red;
else it runs every part the build's pre-check still owes, then the check. Where the project waits for a
verdict it runs only the parts allowed before one until the build's verification counts,
and `--early` runs those alone, never the check. `--first` puts the run's tickets ahead
of every check waiting in the line.
`precheck` runs one part of a build's pre-check at its tip through the command the
repo's check table names in `precheck_run`, and records the part's result in the round's
log: in the build's worktree, clean on the build's branch, with no `GIT_` variable, a new
run id in `MOXI_ROUNDS_PRECHECK_RUN`, the parts recorded at the tip under its merge-base
and the settings fingerprint read now on stdin, and its output in `precheck-<n>.log` in
the scratch folder. It holds one place of the machine's check lock for its run. A result is recorded
only when it carries the run id rounds made for it; a part that runs on detached is
recorded as started, and `--wait` records its result once it ends.
`line --first` raises a waiting check in the machine's check line above its peers, the
tickets of its own level and rank.
`line --hold REPO --name NAME -- COMMAND...` waits for one place of that line, runs the
command in it and exits with its exit code: for work as heavy as a check that rounds does
not start itself.
`render` runs the project's `render.command` for a build at its tip and at its merge
base, in a worktree of its own in the build's scratch folder, under a place of the
machine's check lock, compares the two halves picture by picture, and records the run
as `render.ran`. With
`render.memory_mib` set it may start beside running checks, as a check may; without it,
it runs only alone. The screenshots of the pages the build changes go to rounds' `shots`
store with an `index.json`, which it checks (the rounds README's "The render index") and
copies into the round's folder. It runs only while the build owes the render step; open
findings don't refuse it, and nothing is shot while a set serves the tip. `--at base`
is refused with the plain command. It keeps the build's two newest sets;
finish and drop remove them all.
`finish` finishes a build at its branch's tip once every gate of finish holds there:
it takes the repo's finish lock (a ref, `refs/rounds/finishing/<into>` or the repo's
`lock_ref`), reads the gates the target's moves can change again, runs the repo's
finish actions in order, each recorded under its id before the next starts, and records
the finish when the gates read on the log still hold. The merge action merges the tip,
by its commit id, into the target with a merge commit. A failed action is recorded and
undoes nothing; a conflict is aborted and refused with the way through. After a merge
it removes the build's worktree, scratch folder and branch where rounds made them and
nothing would be lost, and with no merge only the scratch folder. Run with no round in
a build's worktree, it finishes that build. In a repo whose `land` is `queue` it merges
nothing: it reads the same gates but the target's, the check met by the scoped local
check, and joins the repo's queue at the tip, printing its position; the repo's lander
merges it. A build's level says how urgent it is, and it changes by `mark`: `--urgent`
is refused for every build, before anything is written, with the `mark` that sets a
level, or for a build marked urgent before levels, which keeps its place, the plain
finish that joins it urgent. `--leave` takes it out of the queue at once.
`mark ROUND thread:NAME --close` or `--accept-risk`, with `--record` naming where the
lead wrote why, is the lead's decision on a thread of the design's verification, made
once the last two verdicts each sent the design back and it was frozen since: no
further pass is run, and the design stands at `lead-decision`.
No verb closes a round. A round closes itself on the write that leaves its close
nothing to wait for: in a flow with no `build` step, every step done or skipped, no
question open or parked, and no stage left in its plan. `show` says what the close
of an open round waits for. A round whose flow has a `build` step closes once every
stage is finished, no build is open, and every major decision of a finished build is
ruled, unless `ratify` is skipped or off; in a flow with a `retro` step, it also
waits for the retro report.
`drop` ends a round short of its work: the operator drops any round, and the lead one
that holds none of the operator's acts. Its open and parked questions go to the
project's list, where they hold up nothing, and `open` of a later round of the project
prints them, to be adopted by the round that takes the work up. A round that was dropped
or closed takes no new question, no change to a question and no new ruling; a
correction of one of its rulings is still recorded. The builds still open end with it,
each branch's tip recorded.
`drop ROUND B<n>` drops the open build of one stage: the lead's only when git reads
it `gone`, or `empty` with no commit of its own, sharing with no other build; any
other is the operator's. The stage stays owed. A drop deletes no branch; it removes
the folders of the builds it ends where the removal rule proves they may go, and
`drop --leftovers` sweeps what that kept once it may: a dry run, and with `--remove` the
removal, unless `sweep.armed` was set to false; with `--refs --remove` it also removes
CI's own stale refs on the remotes, once `sweep.refs_armed` is true. `rule ROUND credit:B<n>` is the operator's word that what the target
gained under the head of a build `unclear` by a fast-forward is that build's work:
it then reads `merged`, owing its check, verification and ratification, until
`revoke:` takes the credit back.
A builder with a question for the operator tells its lead, and the lead asks it with
`--build B<n>` in place of `--from`: its origin is that stage's open build at its
branch's tip, and every listing says the lead asked it for the build's builder.
`ID` is a question on record, `Q<n>` in a round and `P<n>` on a project: `ask` with an
id adds options to it or retires them, and with `--prepared FILE` records an answer
prepared for it, from the file's `answer` block (`next --schema answer`), which no gate
reads. `ask --adopt` brings a question of the project's
list into a round, and `ask --move` puts a round's question on its project's list; the
operator's pointer goes with a move that ends what the question holds up, and with a
list of stages for a question that came from a round; a move or an adoption with
the operator's pointer is a ruling, and is printed as `rule` prints one. `list
--questions` writes out the questions that wait on the operator, of one round or of one
project with its open rounds: as markdown, with `--json` as data, and with `--out DIR`
as both, in the files `questions.md` and `questions.json`.
A round's questions have two views, both with no `--view`: the docket, its open and
parked questions; and the ratification, the decisions not yet ruled of its finished
builds, which it names, as the project's `ratify` setting picks them (`majors`, or
`majors+minors` with the minor ones as one group of ids, or `off`), with the major
decisions of unfinished builds listed as later. A decision that forecloses a
capability is always an entry of its own.
`next` says what is done next in a round: the step it is at, who does it and at which
tier, with the model the `models` setting names for that tier, what they read, the
command that completes the step and what the step waits for; then what the lead
should know and nothing waits for. For the step that verifies the design it says
which pass is asked for, a full pass or a re-check with the two frozen files to
compare, or what is done in place of a pass; for the questions step, the command that
writes the questions out and the `rule` line of each open one. A step this version
does not have is printed as not built. `next --schema KIND` prints the empty data
block of a report of that kind, or with `answer` of a prepared answer, a comment on
each key. Run with no round in a
build's worktree, `next` finds the open build on the branch checked out there and
prints its round's next step. `next` records nothing.
`show` shows one round: what it is for, its flow, the step it is at, what its close
waits for, its stages and builds with their checks, verdicts, findings, waiting items
and decisions, its questions by state, its rulings, its history and, once it has ended,
its numbers. `list` with no flag lists the open
rounds, each with its flow, its step and its counts, and with `--closed` the rounds
that have ended; `list --waiting` lists what waits on the operator, the operator's own
items first (open questions, decisions put to the operator and jobs) and then agents'
work (questions marked answered, owed fixes, misfiled waiting items, decisions not put
to the operator, parked questions and builds to look at), and with `--summary` counts
the operator's items in one line; `list --numbers` sums the numbers of the closed
rounds. Each is of every project, or of the one named, and `--json` gives it as data.
`show` and `list` record
nothing. A verb that writes takes `--as NAME`, who is doing it; without it that is the
user the command runs as.

Exit codes: 0 done; 1 an error; 2 bad arguments or a bad setting; 3 refused. A refusal
says what stopped the verb and the command that fixes it, and has written nothing.

Each verb is three things here: a function that declares its arguments on the verb
group (`_declare_<verb>`, listed in `_DECLARE`), a function that runs it as
`fn(args, out) -> int` (listed in `_VERBS`), and the module that does its work, which
the second calls.
"""

from __future__ import annotations

import argparse
import os
import shlex
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from moxi import exit as codes
from moxi import times
from moxi.config import ConfigError

from .errors import BadArgument, Locked, Refused, RoundsError, UnfencedTest, Unmet

# -- what every writing verb shares ------------------------------------------------------

def _writes(parser: argparse.ArgumentParser) -> None:
    """Give a writing verb the option that says who is doing it."""
    parser.add_argument("--as", dest="actor", metavar="NAME",
                        help="who is doing this, kept with what is recorded (default: "
                             "the user the command runs as)")


def _actor(args) -> str:
    """Who the verb is done by: the name given with `--as`, else the OS user, as
    `actors.default` gives it."""
    from . import actors

    if args.actor is not None:
        if not args.actor.strip():
            raise BadArgument("--as names nobody", "give a name: --as NAME")
        return args.actor
    try:
        return actors.default()
    except BadArgument:
        raise BadArgument("the user this command runs as has no name",
                          "say who is doing this with --as NAME") from None


def _warn_of(failed, prog: str, verb: str) -> None:
    """Say which work after the record failed. What was recorded stands, and that work
    is redone by the next verb that writes, so the verb itself is done."""
    for _callback, error in failed:
        print(f"{prog} {verb}: warning: recorded, but what is kept from the record was "
              f"not brought up to date ({error}); the next command that writes does it "
              "again", file=sys.stderr)


def _say_closed(writes, out) -> None:
    """Say, in a line, each round a write of the verb closed, then a line for each
    decision of a finished build it left open, with whether the project's `ratify`
    setting puts it to the operator. The close line names the round's open put-off
    items."""
    from . import closing, decisions, later
    from . import settings as own
    from . import state as states

    for written in writes:
        if written.closed is None:
            continue
        name = f"{written.where.project}/{written.where.slug}"
        items = later.fold(written.project_events).of_round(name)
        remains = ("; put-off work stays open: " + ", ".join(one.id for one in items)
                   if items else "")
        print(f"closed {name}: nothing is left for its close to wait for{remains}",
              file=out)
        try:
            setting = closing.ratify_of(own.load(), name)
        except ConfigError:
            # The close read it a moment ago; what it leaves open is in show.
            continue
        for one in decisions.left_open(states.fold(written.round_events), setting):
            print(f"  {decisions.left_open_line(one)}", file=out)


# -- open --------------------------------------------------------------------------------

def _declare_open(verbs) -> None:
    said = ("Open a round: make its folder in the project's rounds folder and record "
            "what it is for and the flow it follows from then on.")
    parser = verbs.add_parser("open", help=said, description=said)
    parser.add_argument("round", metavar="ROUND",
                        help="the new round's name, <project>/<slug>: a project's key "
                             "and a slug of lower-case letters, digits and -")
    parser.add_argument("--description", metavar="TEXT", required=True,
                        help="what the round is for, in a line")
    parser.add_argument("--flow", metavar="NAME",
                        help="the flow the round follows (default: the project's flow "
                             "setting)")
    parser.add_argument("--record", metavar="PTR",
                        help="a pointer to where the operator gave the go")
    parser.add_argument("--inherits", metavar="LIST",
                        help="the standing rulings of the project the round starts "
                             "from, as S1,S2: each one that says what is built and "
                             "still stands")
    parser.add_argument("--lead", metavar="NAME",
                        help="the agent who leads the round: letters, digits, . _ -, "
                             "and at most one @scope (default: none of its own, so the "
                             "round reads its project's lead)")
    parser.add_argument("--checklist", metavar="LIST|none",
                        help="for a flow with no design step, the checklist items that "
                             "apply, as public-surface,proj-b:core-code: a bare id for "
                             "an item of the round's project, <key>:<id> for an item of "
                             "another, such as the project the round will build in; "
                             "none for no item. Required when the round's project has a "
                             "checklist")
    parser.add_argument("--broken", metavar="use|data|landings",
                        help="for a round whose flow, once open, has a level above it "
                             "in the tiers or no design step: what the fix is for is "
                             "broken now, in use, losing messages or data, or stopping "
                             "other builds from landing; recorded and shown, and, where "
                             "the flow has no design step, told to the project's lead, "
                             "since there it goes past the small fixes' list "
                             "(small_fixes = \"grouped\"). It never speaks for "
                             "something that may break later: that goes on the list, "
                             "moxi rounds fix add. Given with --proof")
    parser.add_argument("--proof", metavar="PTR",
                        help="with --broken, a pointer to what shows it broken")
    parser.add_argument("--asked", metavar="PTR",
                        help="for a flow with no design step (--flow fix) where the "
                             "project keeps small fixes on its list (small_fixes = "
                             "\"grouped\"): a pointer, of a shape --record takes, to "
                             "where the person asked to have this now; recorded, shown "
                             "and told to the project's lead. It is for what the person "
                             "asked to have now: an agent's own find goes on the list, "
                             "however small, moxi rounds fix add. Not with --broken")
    _writes(parser)


def _open(args, out) -> int:
    from . import opening

    opened = opening.open_round(args.round, description=args.description,
                                by=_actor(args), flow=args.flow, record=args.record,
                                inherits=_listed(args.inherits), lead=args.lead,
                                checklist=_marked(args.checklist), broken=args.broken,
                                proof=args.proof, asked=args.asked)
    steps = ", ".join(step["step"] for step in opened.steps) or "no steps"
    print(f"opened {opened.name}   flow {opened.flow} ({steps})", file=out)
    print(f"folder: {opened.round_dir}", file=out)
    if args.lead is not None:
        print(f"lead: {args.lead}", file=out)
    if opened.inherits:
        print(f"inherits: {', '.join(opened.inherits)}", file=out)
    if "marked" in opened.event:
        print(f"checklist: {', '.join(opened.event['marked']) or 'none marked'}", file=out)
    if opened.stepped is not None:
        steps = ", ".join(step["step"] for step in opened.stepped["steps"]) or "no steps"
        print(f"stepped up to {opened.stepped['flow']} ({steps}): the checklist marks "
              f"{', '.join(opened.stepped['marked'])}", file=out)
    for line in _broken_lines(opened):
        print(line, file=out)
    for line in _left(opened):
        print(line, file=out)
    _warn_of(opened.failed, args.prog, args.verb)
    return codes.OK


# -- idea and go -------------------------------------------------------------------------

def _person_words(parser: argparse.ArgumentParser, what: str) -> None:
    """Give a verb the person's words and their pointer."""
    parser.add_argument("--said", metavar="TEXT",
                        help=f"the person's words, as said, {what}; marked typed unless "
                             "they were read from a message")
    parser.add_argument("--record", metavar="PTR",
                        help="a pointer to where the person said it, one token: "
                             "comms:<digits>, whose message's words are read, "
                             "<session>@<UTC time>, an https:// URL, file:<path in the "
                             "round's folder>#<anchor>, or page:<page>/<act id>@<UTC "
                             "time>; left out, the moment in the session above the "
                             "command, else one act through rounds' own door")


def _words_of(args, again: str):
    from . import ideas

    return ideas.words(said=args.said, record=args.record, again=again)


def _declare_idea(verbs) -> None:
    said = ("Write an idea down at its first mention, with the person's words: a round "
            "that is open and not started, which goes on no list of open or ended "
            "rounds; or add a note to an idea there already.")
    parser = verbs.add_parser("idea", help=said, description=said)
    parser.add_argument("round", metavar="ROUND",
                        help="the idea's name, <project>/<slug>, which its round keeps")
    parser.add_argument("--description", metavar="TEXT",
                        help="at its first mention, what it is in one line")
    _person_words(parser, "required with no --record that carries them")
    parser.add_argument("--asked", metavar="TEXT",
                        help="for an agent's own idea, what the agent told the person; "
                             "the person's words are the answer to it")
    parser.add_argument("--so-far", dest="so_far", metavar="TEXT",
                        help="how far the talk got")
    parser.add_argument("--next", dest="next_", metavar="TEXT",
                        help="the next thing to settle")
    parser.add_argument("--new", action="store_true",
                        help="write a new idea past the double look when a standing "
                             "entry shares most of its words")
    parser.add_argument("--for", dest="for_round", metavar="ROUND",
                        help="an open round this idea belongs inside: tells its lead "
                             "once, and go makes that round the parent")
    parser.add_argument("--taken-into", dest="taken_into", metavar="ROUND|IDEA",
                        help="end this idea by taking it into an open round or another "
                             "idea, which lists it as taken in (requires --record)")
    parser.add_argument("--later", dest="later_until", metavar="DATE",
                        help="put this idea off until DATE (2027-01-15, 3d, 12h); it "
                             "comes back as an idea by itself on that date")
    _writes(parser)


def _idea(args, out) -> int:
    from moxi import times

    from . import ideas

    if args.taken_into is not None:
        conflict = [flag for flag, val in (
            ("--later", args.later_until), ("--for", args.for_round),
            ("--description", args.description), ("--new", args.new),
            ("--asked", args.asked), ("--so-far", args.so_far),
            ("--next", args.next_)) if val]
        if conflict:
            raise BadArgument(
                f"--taken-into cannot be combined with {', '.join(conflict)}",
                f"moxi rounds idea {args.round} --taken-into {args.taken_into} "
                "--record PTR")
        if args.record is None:
            raise BadArgument(
                "--taken-into requires --record PTR",
                f"moxi rounds idea {args.round} --taken-into {args.taken_into} "
                "--record PTR")
        extra_words = (None if args.said is None else
                       ideas.words(said=args.said, record=args.record,
                                   again=f"moxi rounds idea {args.round}"))
        taken = ideas.take_in(args.round, into=args.taken_into, record=args.record,
                              by=_actor(args), words_=extra_words)
        print(f"idea taken in: {taken.name} -> {taken.into}   "
              f"record: {taken.event['record']}", file=out)
        return codes.OK

    unmet = ideas.heard_unmet(args.round)
    if unmet is not None:
        raise Refused([unmet])
    words = _words_of(args, f"moxi rounds idea {args.round}")
    if args.later_until is not None:
        conflict = [flag for flag, val in (
            ("--for", args.for_round), ("--description", args.description),
            ("--new", args.new), ("--asked", args.asked), ("--so-far", args.so_far),
            ("--next", args.next_)) if val]
        if conflict:
            raise BadArgument(
                f"--later cannot be combined with {', '.join(conflict)}",
                f"moxi rounds idea {args.round} --later {args.later_until} --said TEXT")
        put = ideas.put_off(args.round, until=args.later_until, words_=words,
                            by=_actor(args))
        print(f"idea put off: {put.name}   until: {times.moment(put.until)}   "
              f"record: {put.event['record']}", file=out)
        return codes.OK

    noted = ideas.note(args.round, words_=words, by=_actor(args),
                       description=args.description, asked=args.asked,
                       so_far=args.so_far, next_=args.next_, new=args.new,
                       for_round=args.for_round)
    first = "idea written" if noted.opened else "note added"
    print(f"{first}: {noted.name}   record: {noted.event['record']}"
          f"{'   typed' if noted.event.get('typed') else ''}", file=out)
    if args.for_round is not None:
        told = ("the round's lead was told" if noted.untold is None
                else f"the round's lead was not told: {noted.untold}")
        print(told, file=out)
    if noted.opened:
        print(f"when the person says go: moxi rounds go {noted.name} --said TEXT",
              file=out)
    return codes.OK


def _declare_go(verbs) -> None:
    from .ideas import GO_WORDS

    said = ("Record the person's go and ask for a worker. A second go asks again "
            "when nobody holds the step. A job the queue holds is held by hand. "
            "The answer gives its reason when the queue recorded one, and the "
            "command moxi launcher queue release JOB.")
    parser = verbs.add_parser("go", help=said,
                              description=f"{said} Give the go with ROUND {GO_WORDS}.")
    parser.add_argument("round", metavar="ROUND", help="the idea, <project>/<slug>")
    _person_words(parser, "required with no --record that carries them")
    parser.add_argument("--checklist", metavar="LIST|none",
                        help="for a flow with no design step, the checklist items that "
                             "apply, as open takes them; required when the round's "
                             "project has a checklist")
    parser.add_argument("--broken", metavar="use|data|landings",
                        help="what is broken now, as open takes it: for a flow with "
                             "a level above it or no design step; given with --proof")
    parser.add_argument("--proof", metavar="PTR",
                        help="with --broken, a pointer to what shows it broken")
    parser.add_argument("--description", metavar="TEXT",
                        help="the line of a new round opened by this go")
    parser.add_argument("--here", action="store_true",
                        help="claim the design for the session above this command, "
                             "with no words needed if the go is already recorded")
    _writes(parser)


def _go(args, out) -> int:
    from . import going

    words = (None if args.here and args.said is None and args.record is None
             else _words_of(args, f"moxi rounds go {args.round}"))
    went = going.go(args.round, words_=words, by=_actor(args), here=args.here,
                    description=args.description, checklist=_marked(args.checklist),
                    broken=args.broken, proof=args.proof)
    for line in went.lines:
        print(line, file=out)
    _warn_of(went.failed, args.prog, args.verb)
    return codes.OK


def _broken_lines(opened) -> list[str]:
    """What an opening with `--broken` or `--asked` prints: what is broken or where
    the person asked for it, and whether the project's lead was told; an opening that
    tells nobody, in a flow with a design step, prints the first alone."""
    from . import small_fixes

    state = _opened_state(opened)
    found = small_fixes.broken_of(state)
    line = (small_fixes.broken_line(found) if found is not None
            else small_fixes.asked_line(small_fixes.asked_of(state)))
    if line is None:
        return []
    if not opened.tells:
        return [line]
    told = ("the project's lead was told" if opened.untold is None
            else f"nobody was told: {opened.untold}")
    return [line, told]


def _opened_state(opened):
    from . import state as states

    return states.fold([opened.event])


def _marked(text: str | None) -> tuple[str, ...] | None:
    """The marks `--checklist` gives: () for none; None when it was not given."""
    from . import checklist
    from .errors import BadArgument

    if text is None:
        return None
    marks = checklist.parse(text)
    if marks is None:
        raise BadArgument("--checklist names no item",
                          "give the marks, as --checklist public-surface, or none")
    return marks


def _listed(text: str | None) -> list[str] | None:
    """The ids of a list given as one argument, `S1,S2`; None when none was given."""
    if text is None:
        return None
    return [one.strip() for one in text.split(",") if one.strip()]


def _left(opened) -> list[str]:
    """What an opening prints of the questions a dropped round left on the project's
    list: each with where it came from, who asked it and when, and the command that
    brings one into the round just opened."""
    from . import questions

    if not opened.left:
        return []
    project = opened.name.partition("/")[0]
    lines = ["", f"questions on the list of {project} that came from a dropped round; "
                 "adopt the ones whose work this round takes up:",
             f"  moxi rounds ask {opened.name} --adopt P<n>"]
    for one in opened.left:
        found = one.question
        said = [f"from: {found.origin}", f"blocks: {questions.said(found.blocks)}",
                f"state: {one.state}", f"by: {questions.asker(found.by, found.builder)}",
                f"at: {times.moment(found.at)}"]
        if one.state == questions.PARKED and found.until is not None:
            said.append(f"until: {found.until}")  # noqa: MX7 -- until is a stage
        said.append(f"moved from: {found.moved_from}")
        if found.held is not None:
            said.append(f"held up there: {questions.said(found.held)}")
        lines += [f"  {found.id}: {found.text}", f"    {'   '.join(said)}"]
    return lines


# -- rule --------------------------------------------------------------------------------

def _declare_rule(verbs) -> None:
    said = ("Record a ruling of the operator's: one plain sentence, with a pointer to "
            "where the operator said it and the operator's own words with the ask "
            "they answered: copied from the message for a comms pointer, given in "
            "--said for any other; a sentence given with --text is refused without "
            "them. On a round it is the round's own; with --standing, or on "
            "a project, it goes in the project's register and outlasts the round. With "
            "an ITEM it rules a question: answers it, parks it, narrows what it holds "
            "up, or withdraws it. A later ruling corrects an earlier one: with "
            "--supersedes it replaces it, and the ITEM revoke:C<n> takes it back. "
            "The ITEM skip:STEP says a step is not done, skip-action:B<n>=ID that "
            "finish does not run one finish action for a stage and treats it as done, "
            "skip-precheck:B<n> that the stage's check runs without the pre-check's "
            "gate, and flow:NAME moves the round to another flow. credit:B<n> credits to "
            "a build what its target gained by a fast-forward. unstage:B<n> takes a "
            "stage out of the plan, and "
            "unafter:B<n>=B<m> takes one stage off what another waits for, and "
            "unafter:B<n>=<project>/<slug>:B<m> one build of another round off what it "
            "needs. "
            "B<n>.M<k>=accept or B<n>.M<k>=reject rules a decision a build's report "
            "declared; a rejected one is a waiting item until its fix is marked done. "
            "N<n>=on or N<n>=off answers a switch: on approves turning it on at "
            "landing, off keeps it off. "
            "In a round with a stage not yet commissioned, a plain ruling needs "
            "--build-kind while the round has no kind. "
            "The ruling is printed as it was recorded, to show the operator, ending "
            "with the level the round's work goes in at. With "
            "--answered-by, a question is closed by an earlier ruling that answers it. "
            "A question's asker is told when it is ruled by someone else.")
    parser = verbs.add_parser("rule", help=said, description=said)
    parser.add_argument("target", metavar="ROUND|PROJECT",
                        help="the round the ruling is on, <project>/<slug>, or a "
                             "project's key for a standing ruling with no round")
    parser.add_argument("item", metavar="ITEM", nargs="?",
                        help="what is ruled, when it is a question: Q<n> (P<n> on a "
                             "project) for its answer, given with --text; park:Q<n>; "
                             "narrow:Q<n>=LIST or narrow:Q<n>=none, the stages it "
                             "holds up from then on; withdraw:Q<n>; or revoke:C<n> "
                             "(revoke:S<n> on a project), which takes that ruling back "
                             "and puts nothing in its place; skip:STEP for a "
                             "step of the round (verify-design, ratify, retro) or "
                             "skip:STEP:B<n> for a step of one stage (docket, "
                             "check, verify-build, a step of your own); "
                             "skip-action:B<n>=ID, the finish action ID that finish "
                             "does not run for B<n> and treats as done; "
                             "skip-precheck:B<n>, the stage whose check runs "
                             "without the pre-check's gate; flow:NAME, "
                             "the flow the round follows from then on; "
                             "credit:B<n>, the head of B<n>'s open build credited "
                             "as its work, for a build unclear because its target "
                             "was fast-forwarded with no reading; "
                             "unstage:B<n>, a stage with no open or finished build "
                             "that leaves the plan for good; unafter:B<n>=B<m>, a "
                             "stage B<n> that waits for B<m> no longer, or "
                             "unafter:B<n>=<project>/<slug>:B<m>, one that needs "
                             "that build no longer; N<n>=on or N<n>=off, the "
                             "operator's answer for a switch")
    parser.add_argument("--record", metavar="PTR",
                        help="a pointer to where the operator said it, one token: "
                             "comms:<digits>, <session>@<UTC time>, an https:// URL, "
                             "file:<path in the round's folder>#<anchor>, or "
                             "page:<page>/<act id>@<UTC time>, the operator's act on a "
                             "page; a ruling without one is refused")
    parser.add_argument("--text", metavar="TEXT",
                        help="the ruling, in a sentence or a few that read on their own")
    parser.add_argument("--said", metavar="SAID", help=(
        "for a --record that is not a comms message: the operator's words, and the ask "
        "they answered where no question on record holds it, copied unchanged as whoever "
        "heard them wrote them, as 'Asked: \"...\" Said: \"...\"'; up to 2,000 "
        "characters, a quote and not a transcript. A comms pointer's words come from the "
        "message, copied by rounds, and --said beside one is refused. A ruling given with "
        "--text is refused without the operator's words"))
    parser.add_argument("--chose", metavar="K",
                        help="with Q<n>, the key of the option the operator chose, one the "
                             "question offers now; with no --text the option's line "
                             "is the sentence recorded")
    parser.add_argument("--reason", metavar="TEXT", help="why, in short")
    parser.add_argument("--standing", action="store_true",
                        help="record a round's ruling in the project's register")
    parser.add_argument("--scope", metavar="SPEC",
                        help="the repos and paths a standing ruling applies to: KEY or "
                             "KEY:GLOB, several separated by commas")
    parser.add_argument("--stages", metavar="LIST",
                        help="the stages a round's ruling applies to, as B2,B3 "
                             "(default: every stage)")
    parser.add_argument("--until", metavar="WHAT",
                        help="with park:Q<n>, what the question waits for: a stage "
                             "of the round, B<n>, or another round, "
                             "round:<project>/<slug>; it reads as open again once "
                             "that stage is finished or that round is closed")
    parser.add_argument("--supersedes", metavar="C<n>|S<n>",
                        help="the earlier ruling of the same thing that this one "
                             "replaces: C<n> of the round, S<n> of the project's "
                             "register; a second ruling of a thing is refused "
                             "without it")
    parser.add_argument("--answered-by", dest="answered_by", metavar="REF",
                        help="with Q<n> or P<n>, the earlier ruling that answers it: C<n> "
                             "of the same round, S<n> of the project's register, or "
                             "<project>/<slug>:C<n> of another round; the answer "
                             "recorded is that ruling's sentence, with its pointer, so "
                             "--text, --chose and --record are left out; refused when "
                             "that ruling was replaced or taken back")
    parser.add_argument("--tags", metavar="LIST",
                        help="the ruling's tags, short index words separated by commas, "
                             "as comms,page-acts: lower-case letters, digits and -, "
                             "starting with a letter or digit, at most 32 characters, "
                             "up to 8; an answer to a question takes the question's "
                             "tags before these; a ruling is taken with none")
    parser.add_argument("--build-kind", dest="build_kind", metavar="KIND",
                        help="on a round's plain ruling or answer to a question, the "
                             "kind of build the round's work is: a configured kind, "
                             "whose guards that need no build run first; a kind whose "
                             "level asks puts the operator its question, and words of "
                             "the operator's that ask for haste, beside a kind at the "
                             "plain level or lower, put a question whether the work "
                             "goes first. The newest such ruling that stands is the "
                             "round's kind. A plain ruling needs it in a round with a "
                             "stage not yet commissioned while the round has no kind; "
                             "an answer to a question never needs it")
    _writes(parser)


def _rule(args, out) -> int:
    from . import ruling, tagging

    ruled = ruling.rule(args.target, by=_actor(args), record=args.record,
                        text=args.text, reason=args.reason, standing=args.standing,
                        scope=args.scope, stages=args.stages, item=args.item,
                        until=args.until, chose=args.chose,
                        supersedes=args.supersedes, said=args.said,
                        answered_by=args.answered_by, tags=args.tags,
                        build_kind=args.build_kind, asks_kind=True)
    for line in _recorded(ruled):
        print(line, file=out)
    _tell_asker(ruled, _actor(args), out)
    _note_new_tags(args, ruled.holder.partition("/")[0], ruled.holder, ruled.id,
                   tagging.of(ruled.event))
    if ruled.long:
        print(f"{args.prog} {args.verb}: note: {ruled.id} is {len(ruled.text)} "
              f"characters long and is recorded as given; a ruling is meant to be "
              f"short, {ruling.LONG} characters or fewer", file=sys.stderr)
    if ruled.ended is not None:
        print(f"{args.prog} {args.verb}: note: {ruled.name} was {ruled.ended} and "
              f"stays as it ended; {ruled.id} is recorded, and what follows from it "
              "is new work, in a new round", file=sys.stderr)
    if ruled.note is not None:
        print(f"{args.prog} {args.verb}: note: {ruled.note}", file=sys.stderr)
    if ruled.warning is not None:
        print(f"{args.prog} {args.verb}: warning: {ruled.warning}", file=sys.stderr)
    _warn_of(ruled.failed, args.prog, args.verb)
    return codes.OK


def _note_new_tags(args, project: str, log_name: str, ruling_id: str,
                   tags: Sequence[str], had: Sequence[str] = ()) -> None:
    """Note each of `tags`, the ruling's just written, that is new to the project: no
    other ruling or question of it carries it, and the ruling did not before. A note
    only: what can't be read is not noted."""
    from . import folders, searching

    if not set(tags) - set(had):
        return
    try:
        home = folders.home(project)
        new = searching.new_tags(home.project, home.rounds_dir, tags, log_name=log_name,
                                 ruling_id=ruling_id, had=had)
    except (RoundsError, ConfigError, OSError):
        return
    for tag in new:
        print(f"{args.prog} {args.verb}: note: the tag {tag} is new to {home.project}; "
              f"{args.prog} list {home.project} --tags lists the tags in use",
              file=sys.stderr)


def _tell_asker(ruled, by: str, out) -> None:
    """Tell the asker of the question a ruling answers that it is ruled, when the asker
    is a comms name other than the one recording, and say so in a line."""
    from . import answering, telling

    if ruled.answers is None or not ruled.asked_by or ruled.asked_by == by:
        return
    told = answering.tell_asker(ruled, by=by, comms=telling.comms_api())
    if told is not None:
        print(f"told {told}, who asked {ruled.answers['id']}, that it is ruled", file=out)


def _recorded(ruled) -> list[str]:
    """What is printed for a ruling just recorded: its id and its sentence, exactly as
    the log now holds it, or what it rules when it has no sentence; the operator's
    words kept with it, marked when whoever recorded it typed them, a line break in
    them indented under its label; the sentence
    of the question or decision it answers, and the option it chose; its tags, or
    `tags: none` for a ruling of substance that carries none; what else the
    ruling changed; and last, where the ruling has one, the line that says the level
    the round's work goes in at (`Ruled.goes_in_at`)."""
    from . import answering, ruling, stages, tagging

    lines = [f"Recorded as {ruled.id}: "
             f"{ruled.event['rules'] if ruled.text is None else ruled.text}"]
    lines += [line.replace("\n", "\n  ")
               for line in answering.lines(ruled.said, ruled.answers,
                                           said_from=ruled.said_from,
                                           widens=ruled.widens)]
    carried = tagging.of(ruled.event)
    if carried or ruled.event.get("kind") == ruling.SUBSTANCE:
        lines.append(f"tags: {tagging.shown(carried)}")
    if "covers" in ruled.event:
        stage = ruled.event["rules"].rpartition(":")[2]
        past = ", ".join(ruled.event["covers"]) or "no question, since none holds it"
        lines.append(f"it lets {stage} past {past}; a question asked later, or made "
                     f"to hold up {stage} later, holds it")
    if "steps" in ruled.event:
        steps = ", ".join(str(step.get("step")) for step in ruled.event["steps"])
        lines.append(f"{ruled.name} follows the flow {ruled.event['flow']} "
                     f"({steps or 'no steps'}) from now on; it followed "
                     f"{ruled.event.get('was')}")
    rules = ruled.event.get("rules") or ""
    if rules.startswith(stages.UNSTAGE):
        lines.append(f"{rules[len(stages.UNSTAGE):]} left the plan of {ruled.name} "
                     "and does not come back; the same work planned again takes a "
                     "new id")
    if rules.startswith(stages.UNAFTER):
        stage, _equals, waited = rules[len(stages.UNAFTER):].partition("=")
        lines.append(f"{stage} waits for {waited} no longer; anyone adds the wait "
                     f"again: moxi rounds mark {ruled.name} {stage} --after {waited}")
    goes = [] if ruled.goes_in_at is None else [ruled.goes_in_at]
    return lines + _kind_lines(ruled) + goes


def _kind_lines(ruled) -> list[str]:
    """What a ruling that bears on its round's kind printed of it: the kind and level
    the round's work has now, the questions its kind put or named, and why an option
    chosen set no level."""
    if not ruled.kind_bears:
        return []
    now = ruled.round_kind
    if now is None:
        lines = [f"{ruled.name} has no kind for its work now"]
    else:
        level = ("no level: the kind or its level is no longer configured"
                 if now.level is None else f"level {now.level}")
        agreed = "" if now.agreed is None else f", agreed by {now.agreed}"
        lines = [f"{ruled.name}'s work: kind {now.kind} (given by {now.ruling}), "
                 f"{level}{agreed}"]
    lines += [f"asked the operator as {one}" for one in ruled.kind_put]
    lines += [f"the operator's question is open: {one}" for one in ruled.kind_named]
    if ruled.kind_note is not None:
        lines.append(ruled.kind_note)
    return lines


# -- ask ---------------------------------------------------------------------------------

def _declare_ask(verbs) -> None:
    said = ("Put a question to the operator: one sentence, with a pointer to where it "
            "came from. On a round it holds up every stage unless --blocks says "
            "otherwise; on a project, with no round yet, it goes on the project's "
            "list. A question may offer options, two to four, a line each under a "
            "short key, and carry references, --see PTR, to what bears on it. With the "
            "id of a question on record in place of the sentence, add options to it or "
            "retire them, or add references: a key keeps its line, a retired key is "
            "never used again, and a reference is never taken out; or with --prepared "
            "FILE record an answer prepared "
            "for it, which changes nothing a gate reads. With --adopt, bring a "
            "question of the project's list "
            "into the round; with --move, put a round's question on the project's "
            "list, where it holds up nothing.")
    parser = verbs.add_parser("ask", help=said, description=said)
    parser.add_argument("target", metavar="ROUND|PROJECT",
                        help="the round the question is asked in, <project>/<slug>, or "
                             "a project's key")
    parser.add_argument("text", metavar="TEXT|ID", nargs="?",
                        help="the question, one sentence on one line; or the id of a "
                             "question on record, Q<n> or P<n>, to change its options; "
                             "left out with --adopt and --move")
    parser.add_argument("--from", dest="origin", metavar="PTR",
                        help="a pointer to where the question came from, one token: "
                             "comms:<digits>, <session>@<UTC time>, an https:// URL, "
                             "page:<page>/<act id>@<UTC time>, or file:<path in the "
                             "round's folder>#<anchor>, as file:design.md#<anchor> for "
                             "a section of the design; a question with no origin is "
                             "refused")
    parser.add_argument("--record", metavar="PTR",
                        help="in place of --from, for a question that is the "
                             "operator's own: a pointer to where the operator asked it; "
                             "with --move, or with --adopt and a list, a pointer to "
                             "where the operator said so")
    parser.add_argument("--build", metavar="B<n>",
                        help="in place of --from, for a question that came up in the "
                             "open build of this stage: its builder told you, and you "
                             "ask it; it is recorded as from that build at its branch's "
                             "tip now, asked by you for the builder")
    parser.add_argument("--blocks", metavar="LIST|none",
                        help="the stages the question holds up, as B2,B3, or none "
                             "(default: all, every stage the round has or gains); an "
                             "adopted question takes no none")
    parser.add_argument("--option", dest="options", metavar="K=TEXT", action="append",
                        default=[],
                        help="an option the question offers: a short key and its one "
                             "line; give it once for each option, two to four in all")
    parser.add_argument("--retire", metavar="K", action="append", default=[],
                        help="with an ID, take the option under this key out; to "
                             "correct a line, retire its key and add the right line "
                             "under a new one")
    parser.add_argument("--see", metavar="PTR", action="append", default=[],
                        help="a reference: a pointer, of a shape --from takes, to a "
                             "file, design section, message or session that bears on "
                             "the question; give it once for each, at most 8 in all. "
                             "With an ID, the ones it does not have are added")
    parser.add_argument("--tags", metavar="LIST",
                        help="the question's tags, short index words separated by "
                             "commas, as comms,page-acts: lower-case letters, digits "
                             "and -, starting with a letter or digit, at most 32 "
                             "characters, up to 8; its answer or pick takes them")
    parser.add_argument("--prepared", metavar="FILE",
                        help="with an ID, record the answer prepared for it in FILE, "
                             "whose one data block is the one `next --schema answer` "
                             "prints: the key it recommends, how sure it is, what it "
                             "read, and each option's costs and what it forecloses; "
                             "for a question with no options, each option's line too")
    parser.add_argument("--adopt", metavar="P<n>",
                        help="on a round, in place of a sentence: bring this question "
                             "of the project's list into the round, in the state it "
                             "has. It holds up every stage unless --blocks names "
                             "some; for a question that came from a round a list "
                             "needs the operator's pointer, --record PTR")
    parser.add_argument("--move", metavar="ROUND:Q<n>",
                        help="on a project, in place of a sentence: put this question "
                             "of one of its rounds on the project's list. That ends "
                             "what it holds up, so it needs the operator's pointer, "
                             "--record PTR, unless the question is parked and every "
                             "stage it holds up is finished or out of the plan")
    _writes(parser)


def _ask(args, out) -> int:
    from . import asking, questions, tagging
    from . import options as choices

    if args.adopt is not None or args.move is not None:
        return _carry(args, out)
    if args.text is None:
        raise BadArgument("nothing is asked",
                          f"give the question as one sentence: {args.prog} ask "
                          f"{args.target} TEXT --from PTR")
    if choices.QUESTION_ID.fullmatch(args.text):
        return _prepare(args, out) if args.prepared is not None else _fill(args, out)
    if args.prepared is not None:
        raise BadArgument("--prepared records an answer for a question on record",
                          "name the question by its id in place of a sentence: "
                          f"{args.prog} ask {args.target} ID --prepared FILE")
    asking.not_a_decision(args.text, args.target)
    if args.retire:
        raise BadArgument("--retire takes an option out of a question on record",
                          "name the question by its id in place of a sentence: "
                          f"{args.prog} ask {args.target} ID --retire K")
    asked = asking.ask(args.target, args.text, by=_actor(args), origin=args.origin,
                       record=args.record, build=args.build, blocks=args.blocks,
                       options=args.options, see=args.see, tags=args.tags)
    print(f"{asked.id}: {asked.text}", file=out)
    print(f"blocks: {questions.said(asked.blocks)}   from: {asked.origin}", file=out)
    if asked.builder is not None:
        print(f"by: {questions.asker(asked.by, asked.builder)}", file=out)
    for key, line in asked.options:
        print(f"{key}: {line}", file=out)
    for pointer in asked.see:
        print(f"see: {pointer}", file=out)
    if asked.tags:
        print(f"tags: {tagging.shown(asked.tags)}", file=out)
    _warn_of(asked.failed, args.prog, args.verb)
    return codes.OK


def _fill(args, out) -> int:
    """`ask` with the id of a question on record: change the options it offers, add
    references, or both."""
    from . import options as choices

    for flag, given in (("--from", args.origin), ("--record", args.record),
                        ("--build", args.build), ("--blocks", args.blocks),
                        ("--tags", args.tags)):
        if given is not None:
            raise BadArgument(f"{flag} is given when a question is asked, and "
                              f"{args.text} is a question on record",
                              f"leave {flag} out to change its options or "
                              "references")
    filled = choices.fill(args.target, args.text, by=_actor(args),
                          options=args.options, retire=args.retire, see=args.see)
    found = filled.question
    print(f"{found.id}: {found.text}", file=out)
    for key, line in found.options:
        print(f"{key}: {line}", file=out)
    if found.retired:
        print(f"retired: {', '.join(found.retired)}", file=out)
    for pointer in found.see:
        print(f"see: {pointer}", file=out)
    _warn_of(filled.failed, args.prog, args.verb)
    return codes.OK


def _prepare(args, out) -> int:
    """`ask ID --prepared FILE`: record an answer prepared for a question on record."""
    from . import preparing, questions

    for flag, given in (("--from", args.origin), ("--record", args.record),
                        ("--build", args.build), ("--blocks", args.blocks),
                        ("--option", args.options or None),
                        ("--retire", args.retire or None),
                        ("--see", args.see or None), ("--tags", args.tags)):
        if given is not None:
            raise BadArgument(f"{flag} is not given with --prepared, which records an "
                              "answer and nothing else", f"leave {flag} out")
    recorded = preparing.prepare(args.target, args.text, args.prepared, by=_actor(args))
    found = recorded.question
    print(f"{found.id}: {found.text}", file=out)
    for line in questions.prepared_lines(questions.prepared_data(found)):
        print(line, file=out)
    _warn_of(recorded.failed, args.prog, args.verb)
    return codes.OK


def _carry(args, out) -> int:
    """`ask --adopt` and `ask --move`: carry a question on record to the other log of
    its project."""
    from . import moving, questions, ruling

    flag = "--adopt" if args.adopt is not None else "--move"
    if args.adopt is not None and args.move is not None:
        raise BadArgument("--adopt brings a question into a round and --move takes "
                          "one out", "give one of the two")
    for other, given in (("the sentence", args.text), ("--from", args.origin),
                         ("--build", args.build),
                         ("--option", args.options or None),
                         ("--retire", args.retire or None),
                         ("--see", args.see or None),
                         ("--tags", args.tags),
                         ("--prepared", args.prepared),
                         ("--blocks", args.blocks if args.move is not None else None)):
        if given is not None:
            raise BadArgument(f"{flag} carries a question as it is on record, and "
                              f"{other} is not for it", f"leave {other} out")
    if args.adopt is not None:
        moved = moving.adopt(args.target, args.adopt, by=_actor(args),
                             blocks=args.blocks, record=args.record)
    else:
        moved = moving.move(args.target, args.move, by=_actor(args),
                            record=args.record)
    found = moved.question
    print(f"{found.id}: {found.text}", file=out)
    print(f"blocks: {questions.said(found.blocks)}   from: {found.origin}", file=out)
    was = (f", where it held up {questions.said(found.held)}"
           if found.held is not None else "")
    print(f"moved from: {moved.source}{was}", file=out)
    if moved.ruling is not None:
        # With the operator's pointer the move is a ruling, in the log the question left: it
        # is printed as `rule` prints one, since its id is what a mark names.
        left = moved.events[-1]
        adopted = args.adopt is not None
        ruled = ruling.Ruled(
            id=moved.ruling, standing=adopted, text=left.get("text"), event=left,
            name=moved.name if adopted else moved.source.rpartition(":")[0])
        for line in _recorded(ruled):
            print(line, file=out)
    _warn_of(moved.failed, args.prog, args.verb)
    return codes.OK


# -- switch ------------------------------------------------------------------------------

def _declare_switch(verbs) -> None:
    said = ("Record a switch of a round: something that must be done after landing "
            "before the work runs as built, such as a config key set away from its "
            "default, a unit installed, a table row filled in or a command run on a "
            "machine. It is a config key, --key MODULE:KEY, or, with no key, a line "
            "saying what it is, --what TEXT; --how says the step that turns it on and "
            "--needs who can do it; --pick is the lead's recommendation, on or off, which "
            "a new switch an agent can turn on needs while no answer stands for it. "
            "With N<n> it says a switch again: attaches a stage "
            "with --stage, or restates --how, --needs or --pick. Anyone may record one, "
            "at any time while the round is open; the round's close waits for every "
            "open switch. The operator answers one with the ruling N<n>=on or N<n>=off.")
    parser = verbs.add_parser("switch", help=said, description=said)
    parser.add_argument("target", metavar="ROUND", help="the round, <project>/<slug>")
    parser.add_argument("id", metavar="N<n>", nargs="?",
                        help="a switch of the round, to say again; left out to record "
                             "a new one")
    parser.add_argument("--key", metavar="MODULE:KEY",
                        help="the config key the switch sets, as moxi config MODULE "
                             "show --json names it, such as rounds:notices.timer; a "
                             "row of a table that show --json lists as one key is not "
                             "a key: give --what")
    parser.add_argument("--what", metavar="TEXT",
                        help="with no key, what the switch is, in one line; one per "
                             "machine for a step owed on more than one")
    parser.add_argument("--how", metavar="TEXT",
                        help="the command or step that turns it on, in one line")
    parser.add_argument("--needs", metavar="lead|operator",
                        help="lead when an agent can do it, operator when only the "
                             "operator can; a key whose timer the core keeps for the "
                             "operator takes operator")
    parser.add_argument("--stage", metavar="B<n>",
                        help="the stage of the round's plan it lands with (default: "
                             "none, so it is due once every stage of the plan is "
                             "finished)")
    parser.add_argument("--pick", metavar="on|off", choices=("on", "off"),
                        help="the lead's recommendation for the operator's answer; it "
                             "turns nothing on and changes no answer that stands")
    _writes(parser)


def _switch_lines(written) -> list[str]:
    """What is printed for a switch after a verb: what it is, who can do it, the stage
    it lands with and its state; how it is turned on, or, while it is open, how its
    step is done as the core reads its key (`switches.step_how`); and, while it is
    open, the operator's answer when none stands, on record or read from the core, and
    its step when it is due: an off the core reads answered is only marked."""
    from . import switches

    name, one = written.name, written.switch
    lines = [f"{one.id} of {name}: {one.line()}   needs: {one.needs}   "
             f"stage: {one.stage or 'none'}   {one.state}"]
    if not one.is_open:
        if one.how is not None:
            lines.append(f"  how: {one.how}")
        return lines
    reading = switches.reading_of(one)
    how = switches.step_how(one, reading)
    if how is not None:
        lines.append(f"  how: {how}")
    if switches.answer_of(one, reading) is None:
        lines.append(f"  the operator's answer, on or off: "
                     f"{switches.rule_line(name, one.id)}")
        if one.pick is not None or one.pick_pending:
            lines.append(f"  {switches.pick_said(one)}")
    if not written.due:
        return lines
    owed = switches.obligation(one, due=True, reading=reading)
    if owed is not None and owed.what == switches.MARK_OWED:
        lines.append(f"  due now, answered {switches.OFF}; mark it: "
                     f"{switches.mark_line(name, one.id)}")
    else:
        lines.append(f"  due now, a step that turns it {one.step}: "
                     f"{switches.mark_line(name, one.id)}")
    return lines


def _switch(args, out) -> int:
    from . import switches

    if args.id is not None:
        if args.key is not None or args.what is not None:
            raise BadArgument("a switch's key, or what it is, is given when it is "
                              "recorded and not again",
                              f"{args.prog} switch {args.target} {args.id} "
                              "(--stage B<n> | --how TEXT | --needs lead|operator | "
                              "--pick on|off)")
        written = switches.restate(args.target, args.id, by=_actor(args), how=args.how,
                                   needs=args.needs, stage=args.stage, pick=args.pick)
        said = "said again"
    else:
        if args.how is None or args.needs is None:
            raise BadArgument("a switch is recorded with the step that turns it on and "
                              "who can do it",
                              f"{args.prog} switch {args.target} (--key MODULE:KEY | "
                              "--what TEXT) --how TEXT --needs lead|operator "
                              "[--stage B<n>] [--pick on|off]")
        written = switches.record(args.target, how=args.how, needs=args.needs,
                                  by=_actor(args), key=args.key, what=args.what,
                                  stage=args.stage, pick=args.pick, require_pick=True)
        said = "recorded"
    print(f"{said}: {written.switch.id}", file=out)
    for line in _switch_lines(written):
        print(line, file=out)
    _warn_of(written.failed, args.prog, args.verb)
    return codes.OK


# -- fix ---------------------------------------------------------------------------------

def _declare_fix(verbs) -> None:
    said = ("Keep a project's small fixes on a list and make group builds of them: "
            "faults too small for a round of their own, each with a name, its package, "
            "the files it is expected to change and what is wrong. A group is one round "
            "in the flow fix with one build that makes several of them.")
    parser = verbs.add_parser("fix", help=said, description=said)
    forms = parser.add_subparsers(dest="form", metavar="FORM")

    said = ("Put a small fix on the project's list. A name used once, in any state, is "
            "never used again.")
    add = forms.add_parser("add", help=said, description=said)
    add.add_argument("project", metavar="PROJECT", help="the project's key")
    add.add_argument("name", metavar="NAME",
                     help="the fix's name: lower-case letters, digits and -")
    add.add_argument("--package", dest="packages", metavar="P", action="append",
                     default=[], required=True,
                     help="the package the fix is in, plain text; given a second time "
                          "for a fix in two packages")
    add.add_argument("--file", dest="files", metavar="PATH", action="append", default=[],
                     required=True,
                     help="a file the fix is expected to change, relative to the repo's "
                          "root; once for each file")
    add.add_argument("--text", metavar="TEXT", required=True,
                     help="what is wrong, in a few lines")
    add.add_argument("--see", metavar="PTR", help="a pointer to what bears on it")
    add.add_argument("--after", metavar="ROUND:B<n>",
                     help="a build, <project>/<slug>:B<n>, that must finish before a "
                          "group takes the fix")
    _writes(add)

    said = ("Show the project's small fixes: the waiting ones by package, oldest first, "
            "each with its age, files and what holds it, then those in a group, then the "
            "number fixed and taken off.")
    listed = forms.add_parser("list", help=said, description=said)
    listed.add_argument("project", metavar="PROJECT", help="the project's key")
    listed.add_argument("--json", dest="as_json", action="store_true",
                        help="print one object, with every fix of every state")

    said = ("Print the groups the project's list would make, and each waiting fix left "
            "out with why; with --open, make them: one round each in the flow fix, its "
            "note of the fixes and its one stage commissioned. A group cut off part-way "
            "by an earlier run is finished first.")
    group = forms.add_parser("group", help=said, description=said)
    group.add_argument("project", metavar="PROJECT", help="the project's key")
    group.add_argument("--open", dest="make", action="store_true",
                       help="make the groups that are due, built by the project's lead, "
                            "else by whoever runs this")
    _writes(group)

    said = ("Send a fix of a group back to wait, before the group's build has finished: "
            "one the builder left out. It may go into a later group.")
    back = forms.add_parser("back", help=said, description=said)
    back.add_argument("project", metavar="PROJECT", help="the project's key")
    back.add_argument("name", metavar="NAME", help="the fix's name")
    back.add_argument("--reason", metavar="TEXT", required=True,
                      help="why it goes back")
    _writes(back)

    said = "Take a waiting fix off the project's list, with the reason."
    off = forms.add_parser(  # noqa: MX4 -- the list's own word: a fix taken off it
        "off", help=said, description=said)
    off.add_argument("project", metavar="PROJECT", help="the project's key")
    off.add_argument("name", metavar="NAME", help="the fix's name")
    off.add_argument("--reason", metavar="TEXT", required=True,
                     help="why it is taken off")
    _writes(off)
    parser.set_defaults(fix_parser=parser)


def _fix(args, out) -> int:
    from . import small_fixes

    if args.form is None:
        args.fix_parser.print_usage(sys.stderr)
        print(f"{args.prog} fix: name a form: add, list, group, back or off",
              file=sys.stderr)
        return codes.USAGE
    if args.form == "list":
        import json

        planned = small_fixes.plan(args.project)
        if args.as_json:
            out.write(json.dumps(small_fixes.list_data(planned), indent=2,
                                 ensure_ascii=False) + "\n")
        else:
            out.write(small_fixes.list_as_text(planned))
        return codes.OK
    if args.form == "group":
        return _fix_group(args, out)
    if args.form == "add":
        done = small_fixes.add(args.project, args.name, packages=args.packages,
                               files_given=args.files, text=args.text, by=_actor(args),
                               see=args.see, after=args.after)
        said = "added"
    elif args.form == "back":
        done = small_fixes.send_back(args.project, args.name, reason=args.reason,
                                     by=_actor(args))
        said = "sent back"
    else:
        done = small_fixes.take_off(args.project, args.name, reason=args.reason,
                                    by=_actor(args))
        said = "taken off"
    print(f"{said}: {done.fix.line(done.event['at'])}", file=out)
    _warn_of(done.failed, args.prog, f"{args.verb} {args.form}")
    return codes.OK


def _fix_group(args, out) -> int:
    from . import small_fixes

    if not args.make:
        planned = small_fixes.plan(args.project)
        out.write(small_fixes.plan_as_text(
            planned, slugs=small_fixes.preview_slugs(planned)))
        return codes.OK
    making = small_fixes.make(args.project, by=_actor(args))
    if making.why is not None:
        print(making.why, file=out)
        return codes.OK
    for one in making.made:
        for line in one.lines:
            print(line, file=out)
    if making.plan is not None:
        left = {name: why for name, why in making.plan.held.items()}
        for group in making.plan.groups:
            if not group.due:
                for one in group.fixes:
                    left[one.name] = f"its group waits: {group.why}"
        if left:
            print("left waiting:", file=out)
            for name, why in left.items():
                print(f"  {name}: {why}", file=out)
        for line in making.plan.notes:
            print(f"note: {line}", file=out)
    if not making.made:
        print(f"no group of {args.project} is due", file=out)
    return codes.OK if all(one.whole for one in making.made) else codes.REFUSED


def _small_fixes_note(name: str) -> list[str]:
    """The line naming a group's note of its small fixes, when the round's folder holds
    one, then a line for each fix the group left out since a build of it was dropped
    (`small_fixes.left_out_lines`)."""
    from . import folders, small_fixes

    project, slug = folders.split(name)
    found = folders.home(project).round_dir(slug) / small_fixes.NOTE_FILE
    return [*([f"small fixes: {found}"] if found.exists() else []),
            *small_fixes.left_out_lines(name)]


# -- later -------------------------------------------------------------------------------

#: Which list takes a small fault, said in the help of `later` and of `later add`.
LATER_WHICH_LIST = (
    "A small fault never goes here, also when it has to wait for a build: put it on the "
    "project's small-fix list (moxi rounds fix add PROJECT NAME ..., with --after "
    "ROUND:B<n> for the build), or where the project keeps its small faults. If it keeps "
    "no such list, mend the fault now.")


def _declare_later(verbs) -> None:
    said = ("For work that has to wait for something: put it on its project's list with "
            "what it waits for, and when that has come, can never come or can't be read "
            "for a day, its owner is told, or else its open round's lead, the project's lead "
            "or comms' queue owner. " + LATER_WHICH_LIST + " A later said only in a chat "
            "or a report is not caught: write the item.")
    parser = verbs.add_parser("later", help=said, description=said)
    forms = parser.add_subparsers(dest="form", metavar="FORM")

    said = ("Put work off until what it waits for has come. It prints the item's id, what "
            "it waits for and who will hear. A stage (B<n> of the round, or "
            "<project>/<slug>:B<n>) may stand in for the words: once its waits came and it "
            "is all planned, its brief given ahead with mark --start-queued --brief, the "
            "queue's next tick starts it, with start_when_ready off too; --until is then "
            "optional. " + LATER_WHICH_LIST)
    add = forms.add_parser("add", help=said, description=said)
    add.add_argument("target", metavar="PROJECT|ROUND",
                     help="the project, or a round <project>/<slug>, which becomes the "
                          "item's round")
    add.add_argument("text", metavar="TEXT|STAGE",
                     help="what is put off, in words, or the stage to start")
    _until(add)
    add.add_argument("--owner", metavar="NAME",
                     help="the comms name that hears of it first (default: its round's "
                          "lead while the round is open, else the project's lead, else "
                          "comms' queue owner)")
    add.add_argument("--record", metavar="PTR",
                     help="where the user asked for the work; it is then removed only "
                          "with a pointer to where they said it can go")
    _writes(add)

    said = ("Set what an item waits for again: it waits anew, it is told anew when that "
            "comes, and it belongs to the machine this runs on.")
    wait = forms.add_parser("wait", help=said, description=said)
    _item(wait)
    _until(wait)
    wait.add_argument("--here", action="store_true",
                      help="for an item that starts a build: move it to this machine, "
                           "which then starts it; with no --until it keeps its waits")
    _writes(wait)

    said = "End an item as done, with what shows it."
    done = forms.add_parser("done", help=said, description=said)
    _item(done)
    done.add_argument("--record", metavar="PTR", required=True,
                      help="what shows it is done: a pointer, a commit, or the stage the "
                           "work became, <project>/<slug>:B<n>, which must be in a plan")
    _writes(done)

    said = ("Take an item off the list, with the reason. One the user asked for goes only "
            "with a pointer to where they said it can.")
    remove = forms.add_parser("remove", help=said, description=said)
    _item(remove)
    remove.add_argument("--reason", metavar="TEXT", required=True, help="why it goes")
    remove.add_argument("--record", metavar="PTR",
                        help="where the user said it can go, for an item they asked for")
    _writes(remove)

    said = ("Show the items: the due ones first, with why, then the waiting ones with what "
            "they wait for and their age; of one project, of one round's items, or of "
            "every project.")
    listed = forms.add_parser("list", help=said, description=said)
    listed.add_argument("target", metavar="PROJECT|ROUND", nargs="?",
                        help="the project, or a round of it (default: every project)")
    listed.add_argument("--due", action="store_true", help="show only the due ones")
    listed.add_argument("--ended", action="store_true",
                        help="show the ended ones too, after the rest")
    listed.add_argument("--json", dest="as_json", action="store_true",
                        help="print one object, with every item shown")
    parser.set_defaults(later_parser=parser)


def _until(parser) -> None:
    parser.add_argument("--until", metavar="WAIT", action="append", default=[],
                        help="what it waits for (needed for words); given again, it "
                             "waits for all: a build "
                             "<project>/<slug>:B<n> (B<n> alone in the item's round), "
                             "installed:<project>/<slug>:B<n> for a build installed here, "
                             "round:<project>/<slug> for a round's close, a switch "
                             "(<project>/<slug>:N<n>), a question "
                             "(<project>/<slug>:Q<n> or <project>:P<n>), or a date "
                             "(2027-01-15, 2027-01-15T09:00 in local time, 3d, 12h). What "
                             "code can't read goes in the words, with the date to ask "
                             "again")


def _item(parser) -> None:
    parser.add_argument("target", metavar="PROJECT", help="the item's project")
    parser.add_argument("item_id", metavar="ID", help="the item's id, D<n>")


def _later(args, out) -> int:
    from . import later

    if args.form is None:
        args.later_parser.print_usage(sys.stderr)
        print(f"{args.prog} later: name a form: add, wait, done, remove or list",
              file=sys.stderr)
        return codes.USAGE
    if args.form == "list":
        return _later_list(args, out)
    if args.form == "add":
        done = later.add(args.target, args.text, until=args.until, owner=args.owner,
                         record=args.record, by=_actor(args))
        item = done.item
        print(f"added: {done.project} {item.id}, waiting for {later.waits_said(item)}"
              + ("" if item.stage is None else f", then starts {item.stage} once it is "
                 "all planned, at the queue's next tick"), file=out)
        print(f"  hears of it when due: {later.hears_at_add(item, done.project)}", file=out)
        if any(one.startswith("installed:") for one in item.until) \
                and not later.installs_seen(done.project):
            print(f"  installed: here means no more than finished, since no install of "
                  f"{done.project} is recorded in this environment's source record",
                  file=out)
    else:
        if args.form == "wait":
            done = later.wait(args.target, args.item_id, until=args.until,
                              here=args.here, by=_actor(args))
            said = f"waiting for {later.waits_said(done.item)}"
        elif args.form == "done":
            done = later.done(args.target, args.item_id, record=args.record,
                              by=_actor(args))
            said = f"done ({args.record})"
        else:
            done = later.remove(args.target, args.item_id, reason=args.reason,
                                record=args.record, by=_actor(args))
            said = "removed"
        print(f"{done.project} {done.item.id}: {said}", file=out)
    _warn_of(done.failed, args.prog, f"{args.verb} {args.form}")
    return codes.OK


def _later_list(args, out) -> int:
    import json
    import time

    from . import later

    rows, unread = later.gather(args.target, ended=args.ended)
    if args.due:
        rows = [row for row in rows if row[1].state == later.DUE_STATE]
    now_s = time.time()
    if args.as_json:
        out.write(json.dumps({"items": [later.data(item, project, now_s)
                                        for project, item in rows],
                              "unread": unread}, indent=2, ensure_ascii=False) + "\n")
        return codes.OK
    if not rows:
        print("no item is put off" if args.target is None
              else f"no item of {args.target} is put off", file=out)
    many = len({project for project, _ in rows}) > 1 or args.target is None
    for project, item in rows:
        print(f"{project} " * many + later.line(item, now_s), file=out)
    for one in unread:
        print(f"not read: {one}", file=out)
    return codes.OK


# -- installed ---------------------------------------------------------------------------

def _declare_installed(verbs) -> None:
    said = ("Close the install steps this environment carries. Reads this "
            "environment's source record and, when that record's state is done, "
            "marks done each open install switch of every open round whose prefix "
            "and host are this environment's and whose landing the record carries. "
            "A record that is missing, unreadable or not done closes nothing. "
            "Prints each step it closed.")
    parser = verbs.add_parser("installed", help=said, description=said)
    _writes(parser)


def _installed(args, out) -> int:
    """`installed`: mark done the install steps this environment carries."""
    from . import install_steps

    result = install_steps.installed(by=_actor(args))
    for one in result.marked:
        stage = f" {one.stage}" if one.stage else ""
        print(f"closed {one.name} {one.switch_id}{stage}: the install at "
              f"{one.prefix} on {one.host} is at {one.commit[:12]}", file=out)
    for line in result.skipped:
        print(f"not closed: {line}", file=out)
    if not result.marked:
        detail = f": {result.pending}" if result.pending else ""
        print(f"nothing closed{detail}", file=out)
    return codes.OK


# -- finished ----------------------------------------------------------------------------

def _declare_finished(verbs) -> None:
    said = ("List the finished rounds ready to use, or with --line record a round's "
            "finished line, the one sentence that tells the operator what they can use "
            "once its work has landed and is installed: --line TEXT, at most 320 "
            "characters, or quiet for a round that changes nothing they use. The line "
            "works from the round's opening on, before any commission, and also after "
            "the round closed or was dropped; a later line replaces it. The list reads "
            "the rounds of every project, or of PROJECT, and consumes nothing; the "
            "rounds ready when it was first read are not listed until --backfill "
            "admits one. It lists the rounds not yet marked seen, each with its "
            "notice ID and what its switches need; --told lists the seen ones. Read "
            "the list only when the person asks what is finished; --ack ID [ID ...] "
            "marks seen the items the person has heard. A read marks nothing, and a "
            "line marked seen does not change.")
    parser = verbs.add_parser("finished", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", nargs="?",
                        help="with --line, the round's name, <project>/<slug>; without, "
                             "the project to keep the list to")
    parser.add_argument("--line", metavar="TEXT",
                        help="the sentence, or quiet")
    parser.add_argument("--backfill", action="store_true",
                        help="admit a round that was ready when the list was first "
                             "read, with --line and --record")
    parser.add_argument("--record", metavar="PTR",
                        help="with --backfill, the pointer that says why its line is "
                             "owed")
    parser.add_argument("--historical", action="store_true",
                        help="also list the rounds ready when the list was first read")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the list as JSON")
    parser.add_argument("--told", action="store_true",
                        help="list the rounds already marked seen, with when and by whom")
    parser.add_argument("--ack", metavar="ID", nargs="+", action="extend",
                        help="mark seen the items with these notice IDs, once the person "
                             "has heard them")
    _writes(parser)


def _finished_ack(args, out) -> int:
    """`finished --ack ID [ID ...]`: mark the items seen."""
    from . import finished_talk

    for flag, given in (("--line", args.line is not None), ("--backfill", args.backfill),
                        ("--record", args.record is not None), ("--json", args.as_json),
                        ("--told", args.told), ("--historical", args.historical),
                        ("ROUND", args.round is not None)):
        if given:
            raise BadArgument(f"{flag} doesn't go with --ack",
                              "moxi rounds finished --ack ID [ID ...]")
    try:
        for notice, seen in finished_talk.mark(args.ack, by=_actor(args)).items():
            print(f"{notice}: seen (marked by {seen.get('by')} in the "
                  f"{seen.get('route')})", file=out)
    except finished_talk.StoreError as exc:
        raise RoundsError(str(exc)) from exc
    return codes.OK


def _finished(args, out) -> int:
    """`finished [PROJECT]`: list the ready lines; `finished ROUND --line TEXT`: record
    the round's finished line; with `--backfill --record PTR`, admit a historical
    round."""
    import json

    from . import finished, finished_talk

    if args.ack:
        return _finished_ack(args, out)
    if args.line is None:
        for flag, given in (("--backfill", args.backfill),
                            ("--record", args.record is not None)):
            if given:
                raise BadArgument(f"{flag} goes with --line",
                                  "moxi rounds finished ROUND --backfill --line TEXT "
                                  "--record PTR")
        found = finished.listed(args.round, by=_actor(args))
        try:
            notices = finished_talk.read()
        except finished_talk.StoreError as exc:
            notices = {}
            print(f"note: {exc}; no round shows as seen", file=sys.stderr)
        found = finished_talk.with_seen(found, notices, seen=args.told)
        from . import switches

        with switches.one_show_per_module():
            if args.as_json:
                data = found.data()
                for line, said in zip(found.lines, data["lines"], strict=True):
                    said["actions"] = finished_talk.actions(line)
                out.write(json.dumps(data, indent=2, sort_keys=False) + "\n")
            else:
                out.write(finished.listed_as_text(
                    found, historical=args.historical, actions=finished_talk.actions,
                    title="finished and seen" if args.told else "finished, ready to use"))
        return codes.OK
    if args.round is None or "/" not in args.round:
        raise BadArgument("--line records the line of one round",
                          "moxi rounds finished <project>/<slug> --line TEXT")
    for flag, given in (("--historical", args.historical), ("--json", args.as_json),
                        ("--told", args.told)):
        if given:
            raise BadArgument(f"{flag} is for the list", f"leave {flag} out")
    if args.backfill:
        event = finished.backfill(args.round, args.line, record=args.record or "",
                                  by=_actor(args))
        print(f"admitted {args.round}: {event['line']}", file=out)
        return codes.OK
    if args.record is not None:
        raise BadArgument("--record goes with --backfill",
                          f"moxi rounds finished {args.round} --line TEXT")
    event = finished.write_line(args.round, args.line, by=_actor(args))
    print(f"finished line of {args.round}: {event['line']}", file=out)
    return codes.OK


# -- mark --------------------------------------------------------------------------------

def _declare_mark(verbs) -> None:
    said = ("Change a record in a way that is not the operator's ruling: make a "
            "question of a round hold up more stages, reopen a parked one or one "
            "marked answered, make a "
            "stage wait for more stages, park or release a stage or a project, "
            "mark a minor finding of a build fixed, answer a stage's done-when line, mark "
            "a waiting item done or misfiled, mark a switch's step done, settle a minor decision that is not the "
            "operator's or make a decision major, move a round up to a heavier flow, "
            "mark a round as a fix for something broken, decide a "
            "thread of the design's "
            "verification, size a worker's brief, record that a message put a question, "
            "set a ruling's tags, or repair a record: "
            "read a build's base again from git, a recorded report again, or the "
            "frozen copy of the design's current version for its digest.")
    parser = verbs.add_parser("mark", help=said, description=said)
    parser.add_argument("target", metavar="ROUND|PROJECT",
                        help="the round, <project>/<slug>")
    parser.add_argument("id", metavar="ID", nargs="?",
                        help="what is marked: with --done-when, a stage, B<n>; a question, "
                             "Q<n>; with --after, a "
                             "stage, B<n>; with --fixed, a build's finding, "
                             "B<n>.L<k>; with --done, a waiting item, "
                             "B<n>.W<k>, a rejected decision's fix, "
                             "B<n>.M<k>, or a switch, N<n>; with --misfiled, a waiting item, "
                             "B<n>.W<k>; with --put, a question, Q<n> or P<n>; "
                             "with --accept, --reject or --major, a "
                             "decision, B<n>.M<k>; with --close or --accept-risk, a "
                             "thread "
                             "of the design's verification, thread:NAME, the name "
                             "in letters, digits and . _ -; with --resync, a stage, "
                             "B<n>; with --brief, the stage the brief is of, B<n>; "
                             "with --step, the stage B<n> for a stage's step and left "
                             "out for a round's own step; "
                             "with --reread, a recorded report's file; with --tags, "
                             "a ruling, C<n> of a round or S<n> of a project; with "
                             "--park or --release, a stage, B<n>, or left out for "
                             "every stage of a PROJECT; left "
                             "out with --flow, --lead and --restamp, which mark the "
                             "round")
    form = parser.add_mutually_exclusive_group(required=False)
    form.add_argument("--blocks", metavar="LIST|all",
                      help="the stages the question holds up from now on, as B2,B3, "
                           "or all; it must hold up every stage it did before, since "
                           "only the operator narrows it (rule narrow:Q<n>=LIST)")
    form.add_argument("--reopen", action="store_true",
                      help="make a parked question open again, or take back the mark "
                           "that the operator answered a question (Q<n>, or P<n> on a "
                           "project) when the answer missed it")
    form.add_argument("--put", action="store_true",
                      help="record that the message named by --record put this "
                           "question to the operator, after a send that posted and "
                           "could not write that; Q<n> in a round, or P<n> on a "
                           "project")
    form.add_argument("--after", metavar="LIST",
                      help="the stages the stage B<n> waits for from now on, as "
                           "B1,B3, beside the ones it waits for already; each must "
                           "be a stage of the round, and none may wait for B<n>; "
                           "only the operator takes one off (rule "
                           "unafter:B<n>=B<m>)")
    form.add_argument("--needs", metavar="LIST",
                      help="the builds of other rounds the stage B<n> waits for from "
                           "now on, as moxi/x:B1,moxi/y:B2, beside the ones it needs "
                           "already; only the operator takes one off (rule "
                           "unafter:B<n>=<project>/<slug>:B<m>)")
    form.add_argument("--park", action="store_true",
                      help="park the stage B<n>, or with a PROJECT every stage of it, the "
                           "ones added later included: it waits on purpose, shown as on "
                           "hold, and refuses nothing; a stage with an open build is set "
                           "at the level that never runs; a stage's own mark, parked or "
                           "released, wins over its project's; needs --record or --reason")
    form.add_argument("--hold", action="store_true", help=argparse.SUPPRESS)
    form.add_argument("--release", action="store_true",
                      help="release the stage B<n>, which then stays released whatever "
                           "its PROJECT's mark says, and its open build parked by its "
                           "level, back at its kind's level or the one it had; or "
                           "release a PROJECT; a commission of the stage releases it "
                           "too; needs --record or --reason")
    form.add_argument("--step", metavar="STEP",
                      help="set or clear who works a step of the round or of an open "
                           "build, with --worker NAME|none or --queued --brief FILE "
                           "[--harness H[,H...]]")
    form.add_argument("--fixed", action="store_true",
                      help="the lead's mark that a minor or note finding of a build "
                           "is fixed, with no re-check; needs every commit of the fix "
                           "as --commit and --no-behaviour-change")
    form.add_argument("--done-when", choices=("yes", "no", "wait"),
                      help="the lead's answer to the done-when line of the stage B<n>, "
                           "where the step that would answer it is skipped or absent; "
                           "needs --ran, --saw and --record, and --until with a wait")
    form.add_argument("--done", action="store_true",
                      help="a waiting item is done: the work a build's report said "
                           "waits on the operator; needs --record, a pointer or "
                           "the id of a commit the build's repo holds; or a "
                           "switch's step is done: a keyed switch is read on this "
                           "machine with moxi config MODULE show --json and needs "
                           "--record only when the read can't show it; an install "
                           "switch is read from this environment's source record "
                           "and refused while that record does not carry its "
                           "landing; a keyless one needs --record")
    form.add_argument("--misfiled", action="store_true",
                      help="the lead's repair of a waiting item, B<n>.W<k>, that is "
                           "agents' work filed as the operator's: it stays open and "
                           "holds the close until --done, and is listed as agents' "
                           "work; only once the build whose report declared it has "
                           "ended; needs --record")
    form.add_argument("--accept", action="store_true",
                      help="the lead's settlement of a minor decision that is not the "
                           "operator's to rule: accepted as built; needs --record")
    form.add_argument("--reject", action="store_true",
                      help="the lead's settlement of a minor decision that is not the "
                           "operator's to rule: rejected, which owes a fix, marked "
                           "with --done; needs --record")
    form.add_argument("--major", action="store_true",
                      help="the lead's raise of a decision to major, as a later "
                           "report listing it heavier would; a settlement of it "
                           "lapses; needs --record")
    form.add_argument("--flow", metavar="NAME",
                      help="move the round up to this flow: one later in the tiers "
                           "that has every step the round follows, or the round's "
                           "own flow, to take the steps the config has for it now "
                           "when they have every step it follows; any other move "
                           "is the operator's (rule flow:NAME)")
    form.add_argument("--broken", metavar="use|data|landings",
                      help="mark the open round as a fix for something broken now, in "
                           "use, losing messages or data, or stopping other builds "
                           "from landing, as --broken at its opening does; with "
                           "--proof; refused on a flow with no level above it that has "
                           "a design step, on a small-fix group's round, on one opened "
                           "with --asked and on one marked already; it tells nobody and "
                           "opens no way past the small fixes' list")
    form.add_argument("--lead", metavar="NAME",
                      help="the agent who leads the round from now on: letters, "
                           "digits, . _ -, and at most one @scope; anyone may name "
                           "it, and it carries no pointer")
    form.add_argument("--close", action="store_true",
                      help="the lead's decision that the thread thread:NAME is "
                           "closed: no further pass is run on it; only after the "
                           "last two verdicts each sent the design back and it was "
                           "frozen since; needs --record")
    form.add_argument("--accept-risk", action="store_true",
                      help="the lead's decision that what is left of the thread "
                           "thread:NAME is a risk taken; as --close otherwise")
    form.add_argument("--resync", action="store_true",
                      help="read git again for the base of the open build of the "
                           "stage B<n>: when the target's history was rewritten so "
                           "the base is no longer on it, move the base to the newest "
                           "commit of it the target still has; else change nothing "
                           "and say so")
    form.add_argument("--reread", action="store_true",
                      help="parse the recorded report REPORT.md again, at the bytes "
                           "its verdict recorded, and add to that verdict's record "
                           "the findings, waiting items and decisions its block "
                           "holds and the record lacks; refused when it would take "
                           "away or change anything")
    form.add_argument("--tags", metavar="LIST",
                      help="the tags of the ruling C<n> of a round, or S<n> of a "
                           "project's register, from now on, separated by commas, "
                           "or \"\" for none; carries no pointer and is taken on a "
                           "round that ended and on a ruling replaced or taken back")
    form.add_argument("--restamp", action="store_true",
                      help="re-stamp the design's current version: when design.md "
                           "and its frozen copy hold the same bytes and neither holds "
                           "the digest recorded at its freeze, record the copy's "
                           "digest as the version's; needs --record; changes no "
                           "standing, and an ended round takes it")
    level = parser.add_argument_group(
        "a build's level", "change the kind, level or rank of the open build of the "
        "stage B<n>, as a lead or the operator, never its own builder, with --reason "
        "and optionally --record PTR where the reason was given; a level that asks the "
        "operator first puts the question on the round's record, and until the operator answers "
        "the build does what that level's unanswered setting says")
    level.add_argument("--kind", metavar="KIND",
                       help="the build's kind from now on, and the level it gives; its "
                            "guards run as at a commission")
    level.add_argument("--level", metavar="LEVEL",
                       help="the build's level from now on, keeping its kind; parked "
                            "holds it in every line, and another level releases it")
    level.add_argument("--rank", metavar="N",
                       help="the build's rank within its level, a whole number from "
                            "-99 to 99, higher first")
    level.add_argument("--unblocks", metavar="REF",
                       help="with --kind or --start-kind, what a kind that names what it "
                            "unblocks unblocks: B<n>, Q<n>, <round>:B<n> or <round>:Q<n>")
    level.add_argument("--reason", metavar="TEXT",
                       help="with --kind, --level or --rank, why, in words; required; "
                            "with --park or --release, why, where no --record says; "
                            "with --start-kind, why, needed for a kind at another level "
                            "than the round's kind")
    parser.add_argument("--brief", metavar="FILE",
                        help="size a worker's brief for the stage B<n> before the "
                             "worker gets it, or with --step ... --queued the brief "
                             "file the queue runs for the step")
    parser.add_argument("--start-builder", metavar="NAME",
                        help="the builder the self-start commissions the stage B<n> "
                             "for, in place of the round's lead")
    parser.add_argument("--start-queued", action="store_true",
                        help="the self-start also queues the stage B<n>, with the "
                             "builder's brief written as its commission block followed "
                             "by --brief FILE, sized now; takes an optional --harness "
                             "H[,H...]")
    parser.add_argument("--start-kind", metavar="KIND",
                        help="the kind the self-start commissions the stage B<n> with, "
                             "in place of the round's kind or start_kind; its guards run "
                             "now, a level that asks puts its question now, and a new "
                             "--start-kind replaces --unblocks, --reason and --record "
                             "with it")
    parser.add_argument("--start-clear", action="store_true",
                        help="take back what --start-builder, --start-queued and "
                             "--start-kind gave for the stage B<n>")
    parser.add_argument("--worker", metavar="NAME|none",
                        help="with --step, the worker named for the step, or none to "
                             "withdraw a non-build step's worker record")
    parser.add_argument("--queued", action="store_true",
                        help="with --step, mark the step for the run queue; requires "
                             "--brief FILE and takes an optional --harness H[,H...]")
    parser.add_argument("--harness", metavar="H[,H...]",
                        help="with --step ... --queued, the harness or comma-separated "
                             "harness list kept as given for the queue")
    parser.add_argument("--commit", metavar="SHA", action="append", default=[],
                        help="with --fixed, a commit of the fix, on the build's "
                             "branch; once for each")
    parser.add_argument("--no-behaviour-change", action="store_true",
                        help="with --fixed, the lead's statement that the fix "
                             "changes nothing a command, hook or page reads, "
                             "decides, writes, refuses or accepts; a fix that does "
                             "gets a re-check of its diff")
    parser.add_argument("--proof", metavar="PTR",
                        help="with --broken, a pointer to what shows it broken")
    parser.add_argument("--ran", metavar="TEXT",
                        help="with --done-when, what was run, in one line")
    parser.add_argument("--saw", metavar="TEXT",
                        help="with --done-when, what was seen, in one line")
    parser.add_argument("--until", metavar="TEXT",
                        help="with --done-when wait, what the answer waits for, "
                             "in one line")
    parser.add_argument("--record", metavar="PTR",
                        help="with --done-when, a pointer to where the lead gave the "
                             "answer; with --done, a pointer to the report, commit or "
                             "message that shows the waiting item done, to where "
                             "a switch was turned on or off, or to where an "
                             "install step's landing was installed elsewhere; "
                             "with --misfiled, a pointer to where the lead wrote why; "
                             "with --close or --accept-risk, a pointer to where the "
                             "lead wrote why; with --kind, --level or --rank, a "
                             "pointer to where the reason was given; with "
                             "--start-kind, a pointer to where it was said, the origin "
                             "of a level question it puts; one token: "
                             "comms:<digits>, "
                             "<session>@<UTC time>, an https:// URL, file:<path "
                             "in the round's folder>#<anchor>, or page:<page>/<act "
                             "id>@<UTC time>; "
                             "with --accept, --reject or --major, a pointer to "
                             "where the lead wrote why, of those shapes; "
                             "with --restamp, a pointer to where the lead named what "
                             "edited the design, of those shapes; "
                             "with --put, a pointer to the message that put the "
                             "question, of those shapes; "
                             "with --park or --release, a pointer to where it was "
                             "said, of those shapes")
    _writes(parser)


def _mark(args, out) -> int:
    from . import marking, questions

    if args.hold:
        # A project's park names no stage; a round's names one.
        stage = args.id or ("B<n>" if "/" in args.target else None)
        named = " ".join([args.target, *([stage] if stage else [])])
        raise BadArgument("the mark is now --park",
                          f"{args.prog} mark {named} --park --record PTR")
    if args.park or args.release:
        return _mark_park(args, out)
    if args.broken is not None or args.proof is not None:
        return _mark_broken(args, out)
    if (args.start_builder is not None or args.start_queued or args.start_clear
            or args.start_kind is not None):
        return _mark_start(args, out)
    if any(value is not None for value in (args.kind, args.level, args.rank,
                                           args.unblocks, args.reason)):
        return _mark_level(args, out)
    if args.step is not None:
        return _mark_step(args, out)
    if args.worker is not None or args.queued or args.harness is not None:
        raise BadArgument("--worker, --queued and --harness go with --step",
                          f"{args.prog} mark ROUND [B<n>] --step STEP "
                          "(--worker NAME|none | --queued --brief FILE)")
    if args.done_when is None and any(
            value is not None for value in (args.ran, args.saw, args.until)):
        raise BadArgument("--ran, --saw and --until go with --done-when",
                          f"{args.prog} mark ROUND B<n> --done-when yes --ran TEXT "
                          "--saw TEXT --record PTR")
    other = any((args.blocks is not None, args.reopen, args.put, args.after is not None,
                 args.fixed, args.done, args.misfiled, args.accept, args.reject,
                 args.major, args.flow is not None, args.lead is not None, args.close,
                 args.needs is not None, args.tags is not None,
                 args.done_when is not None,
                 args.accept_risk, args.resync, args.reread, args.restamp))
    if not other and args.brief is None:
        raise BadArgument("nothing says what mark to make",
                          f"{args.prog} mark --help")
    if other and args.brief is not None:
        raise BadArgument("--brief is its own mark, or goes with --step ... --queued",
                          f"{args.prog} mark ROUND B<n> --brief FILE")
    if args.flow is not None:
        return _mark_flow(args, out)
    if args.lead is not None:
        return _mark_lead(args, out)
    if args.restamp:
        return _mark_restamp(args, out)
    if args.tags is not None:
        return _mark_tags(args, out)
    if args.id is None:
        if args.done_when is not None:
            raise BadArgument("a done-when answer names the stage",
                              f"{args.prog} mark {args.target} B<n> --done-when "
                              f"{args.done_when} --ran TEXT --saw TEXT --record PTR")
        raise BadArgument("nothing says what is marked",
                          "name the question, Q<n>, with --after the stage, B<n>, "
                          "with --fixed the finding, B<n>.L<k>, with --done the "
                          "waiting item, B<n>.W<k>, or the switch, N<n>")
    if not args.fixed and (args.commit or args.no_behaviour_change):
        raise BadArgument("--commit and --no-behaviour-change go with --fixed, the "
                          "lead's mark of a finding", "leave them out, or mark the "
                          "finding with --fixed")
    if args.done_when is not None:
        return _mark_done_when(args, out)
    if args.resync or args.reread:
        return _mark_repair(args, out)
    if args.accept or args.reject or args.major:
        return _mark_decision(args, out)
    if args.fixed:
        return _mark_fixed(args, out)
    if args.done:
        return _mark_done(args, out)
    if args.misfiled:
        return _mark_misfiled(args, out)
    if args.close or args.accept_risk:
        return _mark_thread(args, out)
    if args.after is not None:
        return _mark_after(args, out)
    if args.needs is not None:
        return _mark_needs(args, out)
    if args.brief is not None:
        return _mark_brief(args, out)
    if args.put:
        return _mark_put(args, out)
    if args.record is not None:
        raise BadArgument("--record is not used for a change to a question that "
                          "anyone may make",
                          "leave --record out")
    if args.reopen:
        marked = marking.reopen(args.target, args.id, by=_actor(args))
    else:
        marked = marking.widen(args.target, args.id, args.blocks, by=_actor(args))
    found = marked.question
    print(f"{found.id}: {found.state}   blocks: {questions.said(found.blocks)}",
          file=out)
    _warn_of(marked.failed, args.prog, args.verb)
    return codes.OK


def _mark_level(args, out) -> int:
    """`mark ROUND B<n> (--kind KIND [--unblocks REF] | --level LEVEL | --rank N)
    --reason TEXT [--record PTR]`: change a build's kind, level or rank."""
    from . import marking

    if args.kind is None and args.level is None and args.rank is None:
        raise BadArgument("--unblocks and --reason go with --kind, --level or --rank",
                          f"{args.prog} mark ROUND B<n> --level LEVEL --reason TEXT")
    others = [flag for flag, given in (
        ("--blocks", args.blocks is not None), ("--reopen", args.reopen),
        ("--put", args.put), ("--after", args.after is not None),
        ("--needs", args.needs is not None), ("--park", args.park),
        ("--release", args.release), ("--step", args.step is not None),
        ("--fixed", args.fixed), ("--done", args.done),
        ("--done-when", args.done_when is not None), ("--misfiled", args.misfiled),
        ("--accept", args.accept), ("--reject", args.reject), ("--major", args.major),
        ("--flow", args.flow is not None), ("--lead", args.lead is not None),
        ("--close", args.close), ("--accept-risk", args.accept_risk),
        ("--resync", args.resync), ("--reread", args.reread),
        ("--tags", args.tags is not None), ("--restamp", args.restamp),
        ("--brief", args.brief is not None)) if given]
    if others:
        raise BadArgument(f"--kind, --level and --rank are a mark of their own, and "
                          f"{', '.join(others)} is another",
                          f"{args.prog} mark ROUND B<n> --level LEVEL --reason TEXT")
    if args.id is None:
        raise BadArgument("a level is set on a stage's build", f"{args.prog} mark "
                          f"{args.target} B<n> --level LEVEL --reason TEXT")
    done = marking.set_level(args.target, args.id, by=_actor(args), kind=args.kind,
                             level=args.level, rank=args.rank, unblocks=args.unblocks,
                             reason=args.reason, record=args.record)
    _say_level(done, out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _say_level(done, out, *, unchanged: str = "level unchanged") -> None:
    """What `mark` prints of a level set on a build (`marking.LevelSet`)."""
    where = f"{done.name} {done.stage}"
    if done.event is None:
        print(f"{where}: {unchanged}", file=out)
    else:
        kind = done.event.get("kind")
        said = ", ".join([*([f"kind {kind}"] if kind else []),
                          f"rank {done.event.get('rank', 0)}"])
        agreed = done.event.get("agreed")
        print(f"{where}: level {done.level} ({said})"
              + (f", agreed: {agreed}" if agreed else ""), file=out)
    if done.question is not None:
        put = "asked the operator as" if done.asked else "the operator's question is open:"
        why = f"; {done.why}" if done.why else ""
        print(f"{put} {done.question}{why}", file=out)
    if done.queue is not None:
        print(done.queue, file=out)
    if done.leave is not None:
        print("it lands with that batch if the batch reads green; to take it out now: "
              f"{done.leave}", file=out)
    if done.lander is not None:
        print(f"lander: started for {done.lander}, since a member waits and none ran",
              file=out)


def _mark_step(args, out) -> int:
    """`mark ROUND [B<n>] --step STEP (--worker NAME|none | --queued --brief FILE
    [--harness H[,H...]])`: record who works a step."""
    from . import step_workers

    if args.commit or args.no_behaviour_change:
        raise BadArgument("--commit and --no-behaviour-change go with --fixed, the "
                          "lead's mark of a finding", "leave them out")
    if args.record is not None:
        raise BadArgument("a step's worker is a lead's record and carries no pointer",
                          "leave --record out")
    done = step_workers.mark(
        args.target, args.step, stage=args.id, worker=args.worker,
        queued=args.queued, brief=args.brief, harness=args.harness, by=_actor(args))
    where = f"{done.name} {done.stage}" if done.stage else done.name
    if done.queued:
        harness = f"   harness: {done.harness}" if done.harness else ""
        print(f"{where}   step {done.step}: queued   brief: {done.brief}   "
              f"sha256: {str(done.brief_sha256)[:12]}{harness}", file=out)
    elif done.worker is not None:
        print(f"{where}   step {done.step}: worker {done.worker}", file=out)
    else:
        print(f"{where}   step {done.step}: none", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_put(args, out) -> int:
    """`mark Q<n>|P<n> --put --record PTR`: the message that put the question, written
    after a send that posted and could not record it."""
    from . import answering, asks, pointers, questions

    on_a_list = "/" not in args.target
    kind = questions.PROJECT_ID if on_a_list else questions.ROUND_ID
    which = "P<n> on a project" if on_a_list else "Q<n> in a round"
    if not isinstance(args.id, str) or kind.fullmatch(args.id) is None:
        raise BadArgument(f"{args.id!r} is not a question",
                          f"name the question as {which}")
    fix = f"moxi rounds mark {args.target} {args.id} --put --record PTR"
    why = pointers.unmet(args.record, fix, names="the message that put the question")
    if why is not None:
        raise BadArgument(why.reason, why.fix)
    name, held, _lead = answering.read(args.target, None)
    if questions.find(held, args.id) is None:
        show = (f"moxi rounds list {name} --questions" if on_a_list
                else f"moxi rounds show {name}")
        raise BadArgument(f"{name} has no question {args.id}", show)
    asks.put(name, args.id, record=args.record, by=_actor(args))
    print(f"{args.id} put by {args.record}", file=out)
    return codes.OK


def _mark_repair(args, out) -> int:
    """`mark B<n> --resync` and `mark REPORT.md --reread`: the lead's repairs."""
    from . import repairs

    if args.record is not None:
        raise BadArgument("a repair derives a record again from git or from a report, "
                          "and carries no pointer", "leave --record out")
    if args.resync:
        done = repairs.resync(args.target, args.id, by=_actor(args))
    else:
        done = repairs.reread(args.target, args.id, by=_actor(args))
    print(f"{done.name}: {done.said}", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_restamp(args, out) -> int:
    """`mark ROUND --restamp`: the lead's re-stamp of the design's current version."""
    from . import repairs

    if args.id is not None:
        raise BadArgument("--restamp re-stamps the round's current version of its "
                          "design, and names nothing else", "leave the ID out")
    done = repairs.restamp(args.target, record=args.record, by=_actor(args))
    print(f"{done.name}: {done.said}", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_decision(args, out) -> int:
    """`mark B<n>.M<k> --accept|--reject|--major`: the lead's settlement of a minor
    decision, or its raise to major."""
    from . import decisions, settling

    if args.major:
        done = settling.make_major(args.target, args.id, record=args.record,
                                   by=_actor(args))
    else:
        done = settling.settle(args.target, args.id,
                               decisions.ACCEPT if args.accept else decisions.REJECT,
                               record=args.record, by=_actor(args))
    one = done.decision
    print(f"{done.name} decision {one.key}: {one.weight}, {one.state}"
          + (f"   {decisions.settled_line(one)}" if one.state == decisions.SETTLED
             else ""), file=out)
    if one.state == decisions.SETTLED and one.chose == decisions.REJECT:
        print(f"a fix is owed: moxi rounds mark {done.name} {one.key} --done --record "
              "PTR", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_done_when(args, out) -> int:
    """`mark B<n> --done-when yes|wait`: the lead's answer to the stage's line."""
    from . import done_when

    marked = done_when.answer(
        args.target, args.id, args.done_when, ran=args.ran, saw=args.saw,
        record=args.record, until=args.until, by=_actor(args))
    print(f"{marked.name} {marked.stage}: done-when {marked.answer} at "
          f"{marked.head[:12]}", file=out)
    if args.until is not None:
        from . import reaching

        try:
            reaching.parse(args.until, round_name=marked.name)
        except BadArgument:
            print(_until_unread(), file=out)
    _warn_of(marked.failed, args.prog, args.verb)
    return codes.OK


def _until_unread() -> str:
    """The note for a done-when wait whose `until` code can't read."""
    from . import reaching

    return ("code can't read this wait, so no look tells the lead when it comes; one it "
            f"reads is {reaching.FORMS}")


def _mark_fixed(args, out) -> int:
    """`mark B<n>.L<k> --fixed`: the lead's mark of a minor finding fixed."""
    from . import fixes

    if args.record is not None:
        raise BadArgument("the lead's mark of a finding carries no pointer: it names "
                          "the commits of the fix", "leave --record out")
    done = fixes.fix(args.target, args.id, args.commit,
                     no_behaviour_change=args.no_behaviour_change, by=_actor(args))
    found = done.finding
    already = (f"   (fixed already by the mark on line {done.event['n']}: nothing was "
               "written)" if done.found else "")
    print(f"finding {found.key}: {found.severity}, {found.state}   commits: "
          f"{', '.join(one[:12] for one in done.event['commits'])}{already}", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_done(args, out) -> int:
    """`mark B<n>.W<k> --done`: a waiting item is done."""
    from . import switches, waits

    if switches.ID.fullmatch(args.id) is not None:
        return _mark_switch(args, out)
    done = waits.done(args.target, args.id, record=args.record, by=_actor(args))
    one = done.wait
    already = (f"   (done already, {times.moment(one.done_at)} by {one.done_by}: nothing was written)"
               if done.found else "")
    print(f"{done.name} {one.key}: {one.state}   record: {one.record}{already}",
          file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_switch(args, out) -> int:
    """`mark N<n> --done`: a switch's step is done, read on this machine or shown by
    the pointer."""
    from . import switches

    done = switches.mark(args.target, args.id, record=args.record, by=_actor(args))
    one, event = done.switch, done.event
    if done.found:
        print(f"{done.name} {one.id}: {one.state}   (closed already: nothing was "
              "written)", file=out)
    elif event["type"] == switches.ANSWERED:
        print(f"{done.name} {one.id}: {one.state}   the core reads {one.key} answered "
              f"{event['chose']} on {event['host']}, the operator's later word", file=out)
    else:
        if event.get("read") and one.kind == switches.INSTALL:
            commit = event.get("value")
            short = commit[:12] if isinstance(commit, str) else commit
            shown = f"read the install at {short} on {event['host']}"
        elif event.get("read"):
            shown = f"read {one.key} = {event['value']!r} on {event['host']}"
        else:
            shown = f"record: {event['record']}"
        print(f"{done.name} {one.id}: {one.state}   turned {event['turn']}   {shown}",
              file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_misfiled(args, out) -> int:
    """`mark B<n>.W<k> --misfiled`: the lead's repair of a waiting item that is
    agents' work."""
    from . import waits

    done = waits.misfile(args.target, args.id, record=args.record, by=_actor(args))
    one = done.wait
    already = (f"   (misfiled already, {times.moment(one.misfiled_at)} by {one.misfiled_by}: nothing "
               "was written)" if done.found else "")
    print(f"{done.name} {one.key}: {one.state}, {waits.AGENTS_WORK}   record: "
          f"{one.misfiled}{already}", file=out)
    print(f"it still holds the close: {waits.mark_line(done.name, one.key)}", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_thread(args, out) -> int:
    """`mark thread:NAME`: the lead's decision on a thread of the design's
    verification."""
    from . import brake

    if not args.id.startswith(brake.PREFIX):
        raise BadArgument(f"{args.id!r} names no thread",
                          f"name the thread as {brake.PREFIX}NAME, the name in "
                          "letters, digits and . _ -")
    done = brake.decide(args.target, args.id[len(brake.PREFIX):],
                        brake.CLOSE if args.close else brake.ACCEPT_RISK,
                        record=args.record, by=_actor(args))
    one = done.decision
    already = (f"   (recorded already, {times.moment(one.at)} by {one.actor}: nothing was written)"
               if done.found else "")
    print(f"{done.name} {brake.PREFIX}{one.thread}: {one.decision}   record: "
          f"{one.record}{already}", file=out)
    print(f"standing: {done.standing}", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_after(args, out) -> int:
    """`mark --after`: make a stage wait for more stages, which anyone may do."""
    from . import stages

    if args.record is not None:
        raise BadArgument("--record is a pointer to the operator's word, and a wait "
                          "added to a stage is anyone's and carries none",
                          "leave --record out")
    marked = stages.wait(args.target, args.id, args.after, by=_actor(args))
    print(f"{marked.stage.id}   after: {', '.join(marked.stage.after)}   added: "
          f"{', '.join(marked.added)}", file=out)
    _warn_of(marked.failed, args.prog, args.verb)
    return codes.OK


def _mark_needs(args, out) -> int:
    """`mark --needs`: make a stage wait for builds of other rounds, which anyone may
    do."""
    from . import needs

    if args.record is not None:
        raise BadArgument("--record is a pointer to the operator's word, and a need "
                          "added to a stage is anyone's and carries none",
                          "leave --record out")
    marked = needs.add(args.target, args.id, args.needs, by=_actor(args))
    print(f"{marked.stage.id}   needs: {', '.join(marked.stage.needs)}   added: "
          f"{', '.join(marked.added)}", file=out)
    _warn_of(marked.failed, args.prog, args.verb)
    return codes.OK


def _mark_start(args, out) -> int:
    """`mark B<n> --start-builder NAME | --start-queued --brief FILE | --start-kind KIND
    [--unblocks REF] [--reason TEXT] [--record PTR] | --start-clear`: what the
    self-start of a stage uses."""
    from . import starting

    others = [flag for flag, given in (
        ("--blocks", args.blocks is not None), ("--reopen", args.reopen),
        ("--put", args.put), ("--after", args.after is not None),
        ("--needs", args.needs is not None), ("--fixed", args.fixed),
        ("--done", args.done), ("--misfiled", args.misfiled), ("--accept", args.accept),
        ("--reject", args.reject), ("--major", args.major),
        ("--flow", args.flow is not None), ("--lead", args.lead is not None),
        ("--close", args.close), ("--accept-risk", args.accept_risk),
        ("--resync", args.resync), ("--reread", args.reread), ("--restamp", args.restamp),
        ("--worker", args.worker is not None), ("--queued", args.queued),
        ("--commit", bool(args.commit)),
        ("--no-behaviour-change", args.no_behaviour_change),
        ("--kind", args.kind is not None), ("--level", args.level is not None),
        ("--rank", args.rank is not None), ("--step", args.step is not None),
        ("--tags", args.tags is not None),
        ("--done-when", args.done_when is not None)) if given]
    if others:
        raise BadArgument("--start-builder, --start-queued, --start-kind and --start-clear "
                          "are a mark of their own, with --brief and --harness, and "
                          "--unblocks, --reason and --record with --start-kind, alone, "
                          f"and {', '.join(others)} is another",
                          f"{args.prog} mark ROUND B<n> --start-builder NAME, "
                          "--start-queued --brief FILE, or --start-kind KIND")
    if args.id is None:
        raise BadArgument("nothing says which stage", "name the stage, B<n>")
    done = starting.set_start(args.target, args.id, builder=args.start_builder,
                              queued=args.start_queued, brief=args.brief,
                              harness=args.harness, kind=args.start_kind,
                              unblocks=args.unblocks, reason=args.reason,
                              record=args.record, clear=args.start_clear,
                              by=_actor(args))
    now = done.given
    kind = ""
    if done.kind is not None:
        kind = f", kind {done.kind.kind}" + (f" ({done.level})" if done.level else "")
    if now is None and done.kind is None:
        print(f"{done.name} {done.stage}   self-start: the round's lead, not queued",
              file=out)
    else:
        queued = ("not queued" if now is None or not now.is_queued
                  else f"queued, body {now.brief}   sha256: {str(now.brief_sha256)[:12]}"
                  + (f"   harness: {now.harness}" if now.harness else ""))
        builder = None if now is None else now.builder
        print(f"{done.name} {done.stage}   self-start: builder "
              f"{builder or 'the round lead'}, {queued}{kind}", file=out)
    if done.question is not None:
        put = "asked the operator as" if done.asked else "the operator's question is open:"
        print(f"{put} {done.question}; {done.why}", file=out)
    elif done.agreed is not None:
        print(f"agreed: {done.agreed}; {done.why}", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_park(args, out) -> int:
    """`mark ROUND B<n>|PROJECT --park|--release --record PTR|--reason TEXT`: a stage, or
    every stage of a project, is parked, or released."""
    from . import marking, state

    if any((args.start_builder is not None, args.start_queued, args.start_clear,
            args.start_kind is not None, args.worker is not None, args.queued, args.harness is not None,
            args.brief is not None, args.commit, args.no_behaviour_change,
            args.kind is not None, args.level is not None, args.rank is not None,
            args.unblocks is not None)):
        raise BadArgument("--park and --release are a mark of their own, with --record "
                          "or --reason alone",
                          f"{args.prog} mark ROUND B<n> --park --record PTR")
    done = marking.set_hold(args.target, args.id, held=args.park, record=args.record,
                            reason=args.reason, by=_actor(args))
    if done.level is not None:
        _say_level(done.level, out)
    mark = done.mark
    if mark is not None and (done.level is None or not args.park):
        stands = "parked" if mark.state == state.HELD else "released"
        covers = ("" if done.stage is not None
                  else ", every stage with no mark of its own")
        why = "".join([*([f"   record: {mark.record}"] if mark.record else []),
                       *([f"   reason: {mark.reason}"] if mark.reason else [])])
        already = ("" if done.event is not None or done.level is not None
                   else "   (project's mark already stands)" if done.project_levels is not None
                   else "   (marked so already: nothing was written)")
        print(f"{' '.join(filter(None, (done.name, done.stage)))}   {stands}{covers}"
              f"{why}{already}", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    project_levels = done.project_levels
    if project_levels is not None:
        for build in project_levels.builds:
            unchanged = "left alone" if build.queue is None else "level unchanged"
            _say_level(build, out, unchanged=f"{unchanged} ({build.why})")
            _warn_of(build.failed, args.prog, args.verb)
        for repo in project_levels.landers:
            print(f"lander: started for {repo}, since a member waits and none ran", file=out)
        if project_levels.errors:
            for name, error in project_levels.errors:
                print(f"{name}: {error}", file=sys.stderr)
            print("Run the same mark command again to finish.", file=sys.stderr)
            return codes.ERROR
    return codes.OK


def _mark_brief(args, out) -> int:
    """`mark B<n> --brief FILE`: size a worker's brief before the worker gets it."""
    from . import sizing

    if args.record is not None:
        raise BadArgument("a sized brief is the lead's check of a file, and carries no "
                          "pointer", "leave --record out")
    done = sizing.size(args.target, args.id, args.brief, by=_actor(args))
    one = done.sized
    within = ("" if done.limit is None
              else f" ({done.minutes} of {done.limit} minutes)")
    print(f"{done.name} {one.stage} {one.piece}{within}: sized   brief: {one.brief}   "
          f"sha256: {one.sha256[:12]}", file=out)
    if done.found:
        print(f"sized already, {times.moment(one.at)} by {one.actor}: nothing was written", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _mark_flow(args, out) -> int:
    """`mark --flow`: move a round up to a heavier flow, which is the lead's to do."""
    from . import stepping

    if args.id is not None:
        raise BadArgument("--flow moves the round itself and names nothing in it",
                          f"leave {args.id} out: {args.prog} mark ROUND --flow NAME")
    if args.record is not None:
        raise BadArgument("--record is a pointer to the operator's word, and a step "
                          "up is the lead's and carries none", "leave --record out")
    stepped = stepping.step_up(args.target, args.flow, by=_actor(args))
    steps = ", ".join(str(step.get("step")) for step in stepped.steps) or "no steps"
    print(f"{stepped.name}   flow {stepped.flow} ({steps})   was: {stepped.was}",
          file=out)
    _warn_of(stepped.failed, args.prog, args.verb)
    return codes.OK


def _mark_broken(args, out) -> int:
    """`mark ROUND --broken use|data|landings --proof PTR`: mark an open round as a fix
    for something broken, which anyone may do."""
    from . import small_fixes

    if args.id is not None:
        raise BadArgument("--broken marks the round itself and names nothing in it",
                          f"leave {args.id} out: {args.prog} mark ROUND --broken "
                          f"{'|'.join(small_fixes.BROKEN_REASONS)} --proof PTR")
    if args.record is not None:
        raise BadArgument("--record is not used with --broken: --proof is the pointer "
                          "to what shows it broken", "leave --record out")
    marked = small_fixes.mark_broken(args.target, args.broken, args.proof,
                                     by=_actor(args))
    print(f"{marked.name}   {small_fixes.broken_line(marked.event)}", file=out)
    _warn_of(marked.failed, args.prog, args.verb)
    return codes.OK


def _mark_tags(args, out) -> int:
    """`mark --tags`: set a ruling's tags, which anyone may do."""
    from . import marking, tagging

    if args.id is None:
        raise BadArgument("nothing says which ruling is tagged",
                          f"{args.prog} mark ROUND C<n> --tags LIST, or "
                          f"{args.prog} mark PROJECT S<n> --tags LIST")
    if args.record is not None:
        raise BadArgument("--record is a pointer to the operator's word, and a "
                          "ruling's tags are the recorder's index and carry none",
                          "leave --record out")
    tagged = marking.tag(args.target, args.id, args.tags, by=_actor(args))
    shown = tagging.shown(tagged.ruling.tags)
    if tagged.event is None:
        print(f"{tagged.ruling.id} of {tagged.name} carries tags: {shown} already; "
              "nothing was written", file=out)
    else:
        print(f"{tagged.ruling.id} of {tagged.name}   tags: {shown}   was: "
              f"{tagging.shown(tagged.was)}", file=out)
        _note_new_tags(args, tagged.name.partition("/")[0], tagged.name,
                       str(tagged.ruling.id), tagged.ruling.tags, had=tagged.was)
    _warn_of(tagged.failed, args.prog, args.verb)
    return codes.OK


def _mark_lead(args, out) -> int:
    """`mark --lead`: name the agent who leads the round, which anyone may do."""
    from . import leads

    again = f"{args.prog} mark ROUND --lead NAME"
    if args.id is not None:
        raise BadArgument("--lead marks the round, and takes no ID", again)
    if args.record is not None:
        raise BadArgument("--record is a pointer to the operator's word, and a round's "
                          "lead is the leads' record and carries none",
                          "leave --record out")
    led = leads.mark(args.target, args.lead, by=_actor(args))
    if led.found:
        print(f"{led.lead} leads {led.name} already; nothing was written", file=out)
    else:
        print(f"{led.name}   lead: {led.lead}   was: {led.was or 'none'}", file=out)
    _warn_of(led.failed, args.prog, args.verb)
    return codes.OK


# -- fold --------------------------------------------------------------------------------

def _declare_fold(verbs) -> None:
    said = ("Freeze the round's design as its next version: copy design.md to "
            "versions/design-v<N>.md and record the version with what its data block "
            "declares. What the block adds is added at once; what it takes away "
            "waits for a verdict or the operator's ruling. The block's ruling "
            "searches, [[search]], are run and stored with their hits. Where the "
            "project's trace setting is on, the version's trace rows are checked, "
            "and in a round whose opening holds it to the search each hit is owed a row "
            "or a place in passed; what the check found is recorded with it. Each "
            "build stage still to finish needs an [[exists]] row where the project's "
            "exists_check is on, and each path a row names is a file at exists_at.")
    parser = verbs.add_parser("fold", help=said, description=said)
    parser.add_argument("round", metavar="ROUND",
                        help="the round's name, <project>/<slug>")
    parser.add_argument("--records-only", action="store_true",
                        help="the lead's call that this version changes records "
                             "only: no pass is asked for over it, and the design "
                             "keeps the standing it had; refused when the block's "
                             "questions, its stages, what a question holds up or "
                             "what a stage waits for differ from the version "
                             "before; needs --record")
    parser.add_argument("--record", metavar="PTR",
                        help="with --records-only, a pointer to the record of the "
                             "change, one token: file:<path in the round's "
                             "folder>#<anchor> as a rule, or comms:<digits>, "
                             "<session>@<UTC time>, an https:// URL, "
                             "page:<page>/<act id>@<UTC time>")
    _writes(parser)


def _fold(args, out) -> int:
    from . import finished, freezing, later_words, sizing, tracing, versions

    frozen = freezing.freeze(args.round, by=_actor(args),
                             records_only=args.records_only, record=args.record)
    print(f"froze the design of {frozen.name} as v{frozen.version}", file=out)
    print(f"file: {frozen.file}", file=out)
    print(f"sha256: {frozen.digest}", file=out)
    if args.records_only:
        print(f"records only: {args.record}", file=out)
        print(f"standing: {frozen.standing}", file=out)
    for line in _frozen(frozen.plan):
        print(line, file=out)
    for line in tracing.lines(frozen.trace):
        print(line, file=out)
    for one in frozen.oversized:
        print(sizing.oversized_line(one, frozen.slice_minutes), file=out)
    for one in frozen.over_cap:
        for line in sizing.over_cap_lines(one, frozen.caps):
            print(line, file=out)
    previous = (versions.file(frozen.file.parent.parent, frozen.version - 1)
                if frozen.version > 1 else None)
    for line in later_words.notes(frozen.file, frozen.name.partition("/")[0], before=previous):
        print(line, file=sys.stderr)
    if not (frozen.event.get("declared") or {}).get(finished.KEY):
        print(f"note: the block gives no {finished.KEY}; the round's first commission "
              f"takes it as {finished.OPTION} TEXT, or record it now: moxi rounds "
              f"finished {frozen.name} --line TEXT", file=sys.stderr)
    _warn_of(frozen.failed, args.prog, args.verb)
    return codes.OK


def _frozen(plan) -> list[str]:
    """What a freezing prints of what it did to the record: what it added, what waits,
    and what of the block it left as the record has it."""
    from . import done_when, freezing, versions
    from . import state as states

    added = plan.added
    lines = [f"added: {what} {', '.join(added[key])}"
             for key, what in (("questions", "questions"), ("stages", "stages"))
             if added.get(key)]
    lines += [f"added: {stage} now has the done-when line its block gives it"
              for stage in added.get("done_when", ())]
    lines += done_when.changed_lines(added)
    lines += [f"added: {stage} now waits for {', '.join(more)} too"
              for stage, more in added.get("after", {}).items()]
    lines += [f"added: {stage} now needs {', '.join(more)} too"
              for stage, more in added.get("needs", {}).items()]
    lines += [f"added: {question} now holds up "
              f"{blocks if isinstance(blocks, str) else ', '.join(blocks)}"
              for question, blocks in added.get("blocks", {}).items()]
    for question, change in added.get("options", {}).items():
        parts = []
        if change.get("options"):
            parts.append(f"gains {', '.join(change['options'])}")
        if change.get("retired"):
            parts.append(f"retires {', '.join(change['retired'])}")
        lines.append(f"options: {question} {' and '.join(parts)}")
    lines += [f"prepared: {question} by {body.get('by')}, recommends "
              f"{body.get('recommend')}"
              for question, body in added.get("prepared", {}).items()]
    lines += [f"pending: {versions.said(one)}" for one in plan.pending]
    if plan.pending:
        lines.append("what is pending changes nothing until a verdict finds this "
                     "version publishable or the operator rules it")
    lines += [f"not used: the key {key} of {question} was retired and is never used "
              "again" for question, key in plan.refused]
    lines += [f"kept: {question} keeps the sentence on record, which is not the "
              "block's" for question in plan.reworded]
    for one in plan.kept_off:
        does = {states.BLOCKS: "does not hold up",
                freezing.NEEDS: "does not need"}.get(one.what, "does not wait for")
        why = (f"{one.ruling} took it off" if one.ruling is not None
               else "the block listed it before this edit")
        lines.append(f"kept off: {one.id} still {does} {one.stage}: {why}")
    if plan.kept_off:
        lines.append("what is kept off is held again by mark, with --blocks for a "
                     "question and --after for a stage")
    if any(one.what == freezing.NEEDS for one in plan.kept_off):
        lines.append("a need kept off is held again by mark --needs")
    return lines


# -- verdict -----------------------------------------------------------------------------

def _declare_verdict(verbs) -> None:
    said = ("Record the verdict of a report, from its data block: for a report of a "
            "design, against the frozen version it says its pass read. A verdict "
            "that finds that version publishable takes out of the round what the "
            "version's block took away. For a report of a build, against the head it "
            "read, with its findings; it prints what the build's finish still waits "
            "for. The report's file is not changed.")
    parser = verbs.add_parser("verdict", help=said, description=said)
    parser.add_argument("round", metavar="ROUND",
                        help="the round's name, <project>/<slug>")
    parser.add_argument("report", metavar="REPORT.md",
                        help="the report's file, with its data block")
    _writes(parser)


def _verdict(args, out) -> int:
    from . import decisions, later_words, switches, verdicts, versions, waits

    done = verdicts.record(args.round, args.report, by=_actor(args))
    one = done.verdict
    if one.kind == "majors":
        stages = ", ".join(done.event.get("stages") or ())
        print(f"recorded for {done.name}: the major decisions of {stages}, by "
              f"{one.by}, model {one.model}", file=out)
    elif one.kind == "retro":
        print(f"recorded for {done.name}: the retrospective, by {one.by}, model "
              f"{one.model}", file=out)
    elif one.stage is not None:
        base = "none" if one.merge_base is None else one.merge_base[:12]
        print(f"recorded for {done.name}: {one.verdict} for {one.stage} at "
              f"{one.head[:12]}, {one.pass_} pass by {one.by}, model {one.model}",
              file=out)
        print(f"merge-base with the target: {base}", file=out)
        if done.set_said is not None:
            print(f"set: {done.set_said}", file=out)
    else:
        print(f"recorded for {done.name}: {one.verdict} for v{one.design} of its "
              f"design, {one.pass_} pass by {one.by}, model {one.model}", file=out)
    print(f"report: {one.report}", file=out)
    print(f"sha256: {one.sha256}", file=out)
    for line in later_words.notes(Path(args.report), done.name.partition("/")[0]):
        print(line, file=sys.stderr)
    if one.flags:
        print(f"flags: {', '.join(one.flags)}", file=out)
    for decision in done.decisions:
        foreclosing = ", forecloses" if decision.forecloses else ""
        print(f"decision {decision.key}: {decision.weight}{foreclosing}, "
              f"{decision.state}: {decision.text}", file=out)
        if decision.key in done.open_as:
            print(f"  {done.open_as[decision.key]}", file=out)
    if one.kind in ("majors", "retro"):
        # Neither names a design version or a build: no standing or gates to print.
        _warn_of(done.failed, args.prog, args.verb)
        return codes.OK
    if one.stage is not None:
        for finding in done.findings:
            print(f"finding {finding.key}: {finding.severity}, {finding.state}: "
                  f"{finding.text}", file=out)
        for wait in done.opened:
            print(f"waiting item {wait.key}, open: {wait.text}", file=out)
            print(f"  waits on the operator; once done: "
                  f"{waits.mark_line(done.name, wait.key)}", file=out)
            if wait.until and waits.until_of(wait, done.name) is None:
                print(f"  {_until_unread()}", file=out)
        if done.event.get("waits"):
            print(waits.NOTE, file=out)
        for changed in done.hows:
            print(f"switch {changed.id}: this report changed its how", file=out)
            print(f"  was: {changed.before}", file=out)
            print(f"  now: {changed.now}", file=out)
            print(f"  to put the old one back: "
                  f"{switches.how_line(done.name, changed.id, changed.before)}",
                  file=out)
        if done.waits:
            print(f"finish of {one.stage} waits for:", file=out)
            for line in done.waits:
                print(f"  {line}", file=out)
        else:
            print(f"finish of {one.stage} waits for nothing: its gates hold",
                  file=out)
        _warn_of(done.failed, args.prog, args.verb)
        return codes.OK
    for taken in one.applied:
        print(f"applied: {versions.said(taken)}", file=out)
    for taken, why in one.not_applied:
        print(f"not applied: {versions.said(taken)}: {why}", file=out)
    print(f"standing: {done.standing}", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


# -- commission --------------------------------------------------------------------------

def _declare_commission(verbs) -> None:
    said = ("Commission a stage of the round's plan: cut its branch from the target, "
            "add its worktree and make its scratch folder, each with a marker naming "
            "the build, and record the build. With --repo and --branch in place of a "
            "stage, in a flow that does not verify its design, the stage is declared "
            "as it is commissioned, under the lowest B<n> the round has not used.")
    parser = verbs.add_parser("commission", help=said, description=said)
    parser.add_argument("round", metavar="ROUND",
                        help="the round's name, <project>/<slug>")
    parser.add_argument("stage", metavar="STAGE", nargs="?",
                        help="the stage to build, B<n>; left out with --repo and "
                             "--branch")
    parser.add_argument("--repo", metavar="KEY",
                        help="with no stage: the project whose repo the stage is "
                             "built in, by key")
    parser.add_argument("--branch", metavar="NAME",
                        help="with no stage: the stage's branch")
    parser.add_argument("--slice", metavar="ID=TEXT", action="append", default=[],
                        dest="slices",
                        help="with no stage: one worker's piece of it, its id and "
                             "what it builds; each is followed by its --minutes")
    parser.add_argument("--minutes", metavar="N", action="append", default=[],
                        type=int, dest="minutes",
                        help="how many minutes the --slice before it is given")
    parser.add_argument("--render-page", metavar="PAGE", action="append", default=[],
                        dest="render_pages",
                        help="with no stage: a page the build's shots always take in, "
                             "<module> or <module>:<route>; repeat it for each page")
    parser.add_argument("--system", metavar="SYSTEM", action="append", default=[],
                        dest="systems",
                        help="with no stage: a system other than Linux the fix targets, "
                             "macos or windows; repeat it for each system")
    parser.add_argument("--builder", metavar="NAME", required=True,
                        help="who builds it")
    parser.add_argument("--record", metavar="PTR",
                        help="a pointer to where the operator gave the go, if the operator did")
    parser.add_argument("--existing", action="store_true",
                        help="build on the stage's branch that is already there, in "
                             "place of cutting it; refused when it overlaps another "
                             "open build (a branch inside or around one is taken), or "
                             "came onto the target by another build's finish")
    parser.add_argument("--kind", metavar="KIND",
                        help="required; the build's kind, a configured one. It sets the "
                             "level the build goes in at, after its guards run. A level "
                             "that asks the operator first puts the question on the "
                             "round's record. A kind "
                             "whose level differs from the level the round's kind goes "
                             "in at needs --reason; the round's own kind needs none")
    parser.add_argument("--rank", metavar="N",
                        help="with --kind, the build's rank within its level, a whole "
                             "number from -99 to 99, higher first; the kind's when left "
                             "out")
    parser.add_argument("--unblocks", metavar="REF",
                        help="with --kind, what a kind that names what it unblocks "
                             "unblocks: B<n>, Q<n>, <round>:B<n> or <round>:Q<n>")
    parser.add_argument("--reason", metavar="TEXT",
                        help="with --kind, why, in words; required when the kind's level "
                             "differs from the level the round's kind goes in at, and "
                             "recorded whenever it is given")
    parser.add_argument("--finished-line", metavar="TEXT", dest="finished_line",
                        help="the round's finished line: one sentence, at most 320 "
                             "characters, on what the operator can use once its work "
                             "lands and where, or quiet for a round that changes "
                             "nothing they use. A round's first commission needs it "
                             "unless the line is recorded already (moxi rounds finished "
                             "ROUND --line TEXT) or the design gives finished_line")
    _writes(parser)


def _commission(args, out) -> int:
    from . import commissioning, sizing

    if args.kind is None:
        _refuse_commission_without_kind(args)
    _refuse_commission_without_line(args)
    if len(args.slices) != len(args.minutes):
        raise BadArgument(f"{len(args.slices)} --slice and {len(args.minutes)} "
                          "--minutes are given, and each slice has its minutes",
                          "follow each --slice ID=TEXT with its --minutes N")
    slices = []
    for given, minutes in zip(args.slices, args.minutes, strict=True):
        slice_id, equals, what = given.partition("=")
        if not equals:
            raise BadArgument(f"--slice {given!r} gives no text after an id and '='",
                              "--slice ID=TEXT, as --slice 1a=the log")
        slices.append((slice_id.strip(), what, minutes))
    made = commissioning.commission(args.round, args.stage, builder=args.builder,
                                    by=_actor(args), repo=args.repo,
                                    branch=args.branch, slices=slices,
                                    render_pages=args.render_pages,
                                    systems=args.systems,
                                    record=args.record, existing=args.existing,
                                    kind=args.kind, rank=args.rank,
                                    unblocks=args.unblocks, reason=args.reason,
                                    finished_line=args.finished_line)
    for line in made.block.lines:
        print(line, file=out)
    for line in made.notes:
        print(line, file=out)
    print("", file=out)
    print(f"commissioned for {made.builder}   build {made.build}   host {made.host}",
          file=out)
    if made.adopted:
        print("kept: the worktree a stopped run of this commission left", file=out)
    if made.record is not None:
        print(f"go: {made.record}", file=out)
    for line in _small_fixes_note(made.name):
        print(line, file=out)
    for line in made.block.lead_lines():
        print(line, file=out)
    for one in made.oversized:
        print(sizing.oversized_line(one, made.slice_minutes), file=out)
    for one in made.over_cap:
        for line in sizing.over_cap_lines(one, made.caps):
            print(line, file=out)
    _warn_of(made.failed, args.prog, args.verb)
    if made.act_line is not None:
        print(made.act_line, file=out, flush=True)
    return codes.OK


def _refuse_commission_without_line(args) -> None:
    """Refuse a typed first commission when none of the finished line's three sources
    is there, printing the same command with the option added. A round that can't be
    read is left to the commission's own refusal."""
    from . import checking, finished, folders, log, needs
    from . import settings as own

    try:
        project, slug = folders.split(args.round)
        home = needs.home(project, own.load())
        state = needs.round_state(log.round_log(home.round_dir(slug)))
    except UnfencedTest:
        raise
    except RoundsError:
        return
    again = f"{args.prog} " + " ".join(checking._pasted(word)
                                         for word in args.commission_argv)
    unmet = finished.typed_unmet(state, args.finished_line, again)
    if unmet is not None:
        raise Refused([unmet])


def _refuse_commission_without_kind(args) -> None:
    from . import checking, commissioning, folders, kind_guards, log, needs
    from . import settings as own

    settings = own.load()
    kinds = kind_guards.configured(settings)
    suggestion = None
    try:
        project, slug = folders.split(args.round)
        home = needs.home(project, settings)
        state = needs.round_state(log.round_log(home.round_dir(slug)))
        suggestion = commissioning.suggested_kind(state, settings=settings, kinds=kinds)
    except UnfencedTest:
        raise
    except Exception:
        # The optional suggestion can fail at any point without losing the refusal.
        pass
    kind_words = ["--kind", commissioning.KIND_WORD]
    # The retry uses the placeholder for a kind that depends on the merge queue.
    if suggestion is not None and not suggestion.needs_target_red:
        kind_words[1] = suggestion.name
        if suggestion.names_unblocked and args.unblocks is None:
            kind_words.extend(["--unblocks", commissioning.UNBLOCKS_WORD])

    words = args.commission_argv.copy()
    position = words.index("--") if "--" in words else len(words)
    words[position:position] = kind_words
    retry = " ".join(checking._pasted(word) for word in words)

    reason = "give --kind for the build"
    if kinds:
        reason += f". Configured kinds: {kind_guards.listed(kinds)}"
    raise BadArgument(reason, f"{args.prog} {retry}")


# -- brief -------------------------------------------------------------------------------

def _declare_brief(verbs) -> None:
    from .settings import BRIEF_ROLES

    said = ("Write the briefs a worker of an open build is handed: one for a build, "
            "holding every slice in order, after the stage's base brief; one for a fix, "
            "holding every open finding in order (with --goes fix, those the checker "
            "sent to a fixer), or one per group when --slices splits "
            "them; one for a merge or a check. Each worker's brief is sized as "
            "mark --brief sizes one. Prints the paths one a line, in order, the base "
            "brief first, after 'base: '.")
    parser = verbs.add_parser("brief", help=said, description=said)
    parser.add_argument("round", metavar="ROUND",
                        help="the round's name, <project>/<slug>")
    parser.add_argument("stage", metavar="STAGE", help="the stage, B<n>, with an open build")
    parser.add_argument("--role", required=True, choices=list(BRIEF_ROLES),
                        help="whom the brief is for")
    parser.add_argument("--slices", metavar="FILE",
                        help="a build's slices, one a line, in the order they run, all "
                             "held by its one brief; for a fix, the groups of the "
                             "report's open findings a lead splits on purpose, each line "
                             "starting with their ids, then what they share; without it "
                             "a fix is one brief holding every open finding, in order")
    parser.add_argument("--report", metavar="FILE",
                        help="for a fix, the check or verification report whose open "
                             "findings it fixes; for a check, the earlier report a "
                             "re-check restates")
    parser.add_argument("--base-read", metavar="PATH", action="append", default=[],
                        dest="base_reads",
                        help="for a build, what its stage base brief gives the builder: "
                             "a file of the round folder, whose text it holds, or a path in "
                             "the repo, read as it was at the build's base commit; repeat "
                             "for more")
    parser.add_argument("--note", metavar="TEXT", help="a lead note, last in the brief")
    parser.add_argument("--out", metavar="FILE",
                        help="for a merge or a check, the brief's file in the round folder "
                             "(a relative path is read from the round folder)")
    parser.add_argument("--goes", metavar="WORD",
                        help="for a fix, the one word fix: only the report's open "
                             "findings the checker tagged goes = \"fix\", in order, with "
                             "a line naming those left for later")
    _writes(parser)


def _brief(args, out) -> int:
    from . import briefing

    done = briefing.write(args.round, args.stage, role=args.role, by=_actor(args),
                             slices=args.slices, report=args.report,
                             base_reads=args.base_reads, note=args.note, out=args.out,
                             goes=args.goes)
    if done.base is not None:
        print(f"base: {done.base}", file=out)
    for path in done.briefs:
        print(path, file=out)
    for one in done.sized:
        _warn_of(one.failed, args.prog, args.verb)
    return codes.OK


# -- claim -------------------------------------------------------------------------------

def _declare_claim(verbs) -> None:
    said = ("Record yourself as working on a build (or a round's own step with --step) "
            "in a role its flow gives: the session turns serves above this command, the "
            "launcher request id when stamped, and the act's id printed last; with no "
            "session found it still records the claim. A step claim also makes the "
            "step's scratch folder and prints its line before the act line. With "
            "--no-session it records, for a builder working elsewhere, that the "
            "building began, with no session and nothing that looks for one.")
    parser = verbs.add_parser("claim", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", nargs="?",
                        help="the round, <project>/<slug>; left out in a build's "
                             "worktree, the round of the open build on the branch "
                             "checked out there")
    parser.add_argument("stage", metavar="STAGE", nargs="?",
                        help="the stage whose open build you work on, B<n>; given "
                             "with ROUND for a build claim, and left out with --step")
    parser.add_argument("--step", metavar="STEP",
                        help="a round's own step to claim (design, verify-design, "
                             "retro, ...), with ROUND and no STAGE")
    parser.add_argument("--role", metavar="ROLE",
                        help="the role you work in, one the round's flow gives a "
                             "stage's step from build on (default: builder) or the "
                             "round step's role with --step")
    parser.add_argument("--no-session", dest="no_session", action="store_true",
                        help="for a builder working where this machine can't see it "
                             "(a cloud session): record the build's start in the flow's "
                             "build-step role, with no session, launch id or settler; "
                             "run once, by whoever starts that builder, when its session "
                             "starts. Not with --step, and --role may name only the "
                             "build step's role")
    _writes(parser)


def _claim(args, out) -> int:
    from . import acts, claiming

    name, stage = args.round, args.stage
    if args.no_session and args.step is not None:
        raise BadArgument("--no-session claims a build for its builder, not a round's own "
                          "step", f"{args.prog} claim [ROUND B<n>] --no-session")
    if args.step is not None:
        if name is None:
            raise BadArgument("--step needs a round",
                              f"{args.prog} claim ROUND --step {args.step}")
        if stage is not None:
            raise BadArgument("a round's own step takes no stage",
                              f"{args.prog} claim {name} --step {args.step}"
                              + (f" --role {args.role}" if args.role else ""))
        claimed = claiming.claim_step(name, args.step, by=_actor(args),
                                      role=args.role)
        _warn_of(claimed.failed, args.prog, args.verb)
        if not claimed.caller.has_session:
            print(acts.no_session_line("claim", of="step"), file=out)
        if claimed.scratch_line:
            print(claimed.scratch_line, file=out)
        print(claimed.line, file=out, flush=True)
        return codes.OK

    if name is None:
        from . import by_branch

        found = by_branch.find(os.getcwd(), verb="claim")
        name, stage = found.round, found.stage
    elif stage is None:
        raise BadArgument(f"{name} is named with no stage, and a claim is of one build",
                          f"moxi rounds claim {name} B<n>, or moxi rounds claim in the "
                          "build's worktree")
    claimed = claiming.claim(name, stage, by=_actor(args), role=args.role,
                             no_session=args.no_session)
    _warn_of(claimed.failed, args.prog, args.verb)
    if not claimed.caller.has_session and not claimed.no_session:
        print(acts.no_session_line("claim"), file=out)
    print(claimed.line, file=out, flush=True)
    return codes.OK


# -- check -------------------------------------------------------------------------------

def _declare_check(verbs) -> None:
    said = ("Run the repo's declared check for a build at its tip, in the build's "
            "worktree, and record the run: its commit, that commit's merge-base with "
            "the target, the argv, its exit code and duration. With --step, run a "
            "command step of the round's flow the same way, recorded under its name. "
            "Its output goes to check-<n>.log in the build's scratch folder. Nothing is "
            "recorded when the tip or the worktree changed while it ran. In a repo that "
            "declares ci, it pushes the tip to ci.remote when set (forced, to the "
            "branch name ci.ref gives, where it names one, never to ci.full_ref's), runs "
            "the local part unless it passed at the tip, and reads CI; --full runs the "
            "full check instead. In a queue project checked in a cloud session "
            "(check_by = \"cloud\"), it runs nothing here: it asks for the check, "
            "recording the request and the branch its code and result go to, and exits "
            "1 while it is pending; once the result is on that branch it reads it and "
            "records it, exiting 0 when it is green and 1 otherwise; one that says the check "
            "didn't run to its end is recorded as unfinished, never as red. For a stage that "
            "names target systems, a check that finds the tip checked also prints the "
            "git commands that push the tip to its proof ref, <full_ref prefix><B12>-"
            "<branch>, and remove it; rounds pushes nothing. With --systems it runs no "
            "check: it reads the proof run of the tip on each target system and the "
            "target's reference run, records the read, prints each system's reading with "
            "its own and excused failures, and exits 0 when every system is met, 1 "
            "otherwise, pending included.")
    parser = verbs.add_parser("check", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", nargs="?",
                        help="the round, <project>/<slug>; left out in a build's "
                             "worktree, the round of the open build on the branch "
                             "checked out there")
    parser.add_argument("stage", metavar="STAGE", nargs="?",
                        help="the stage whose build is checked, B<n>; given with ROUND")
    form = parser.add_mutually_exclusive_group()
    form.add_argument("--step", metavar="NAME",
                      help="run the command step NAME of the round's flow, a step of "
                           "your own, in place of the repo's check")
    form.add_argument("--full", action="store_true",
                      help="run the repo's declared check (check.command): in a repo "
                           "that declares ci, in place of reading CI; in a queue "
                           "project, in place of the scoped one")
    parser.add_argument("--timeout-s", metavar="N", type=float, dest="timeout_s",
                        help="end the run's whole process tree after N seconds, in place "
                             "of the check's or the step's own timeout_s (3600 when "
                             "neither is set)")
    parser.add_argument("--no-wait", action="store_true", dest="no_wait",
                        help="refuse at once when no place of this machine's check "
                             "lock can be taken now (every place held, a run waiting in "
                             "line, or too little memory), nor of a lane's, in place of "
                             "waiting in line; in a project that sets check_places, also "
                             "while another check of the same build runs or waits; where "
                             "the cloud is in that list it takes no --wait or --if-due, "
                             "unless with --local, --lane or --early")
    where = parser.add_mutually_exclusive_group()
    parser.add_argument("--here", "--urgent", action="store_true", dest="urgent",
                        help="run the check on this machine, waiting in its line, and "
                             "ask no lane, whatever the project's check_places says; "
                             "--urgent is its other name, and has nothing to do with a "
                             "build's urgency level; refused beside --lane")
    where.add_argument("--lane", metavar="NAME",
                       help="run the check on the lane NAME, one the project's "
                            "[projects.<key>.lanes.NAME] names, waiting in that "
                            "machine's line; refused when it can't be reached or isn't "
                            "ready; the order and the limits of check_places don't hold "
                            "it back; for a build checked in a cloud session, only where "
                            "the project's check_places names the cloud")
    parser.add_argument("--again", action="store_true",
                        help="for a check in a cloud session: ask for a fresh run at the "
                             "same tip, on a branch of its own (-r<n>), after a result "
                             "that was not green, a check that didn't finish or a run "
                             "that left no result; where the project's cloud_check.start "
                             "is set it only records the request, once however often it "
                             "is run before the request is sent, --wait sends it, and the "
                             "two are never given together; it changes nothing for a "
                             "build whose pick has it checked here, but where the "
                             "project's check_places names the cloud it asks whatever "
                             "the cloud's limits are, and --wait then goes to no other "
                             "place")
    parser.add_argument("--wait", action="store_true",
                        help="for a check in a cloud session: read a pending result again "
                             "every 60 s until it is there or the project's "
                             "cloud_check.wait_s pass; where cloud_check.start is set, "
                             "ask for the check if nothing has, send it to a cloud "
                             "session, wait and record the result, and exit 75 when it is "
                             "worth running again; it changes nothing for a build whose "
                             "pick has it checked here; where the project's check_places "
                             "names the cloud, run the check at the first of its places "
                             "that fits the build and can take it")
    parser.add_argument("--local", action="store_true",
                        help="for a build checked in a cloud session: run its scoped "
                             "check here, as a project checked here would, in place of "
                             "the cloud's; its pass meets the check; in a project that "
                             "sets check_places: run the check on this machine, whatever "
                             "the order there, waiting in its line")
    parser.add_argument("--systems", action="store_true",
                        help="for a stage that names target systems: run no check; read "
                             "the proof run of the build's tip on those systems and "
                             "record the read, which the check step and finish need")
    parser.add_argument("--if-due", action="store_true", dest="if_due",
                        help="run nothing and record nothing when the build is finished "
                             "or a run recorded at the tip stands, green or red: the "
                             "newest that ran to its end, or the newest of all where "
                             "every one was cut, but no green here that a change of the "
                             "project's command has ended; with --step and for a check "
                             "by CI, the newest run there, a cut included. It is read "
                             "before the check takes its place in the check line and "
                             "again once it holds the check lock; it then says "
                             "so and exits with that run's exit code (0 for a finished "
                             "build with no run at the tip). Else run every part the "
                             "build's pre-check owes, each in a place of its own in the "
                             "check line, then the check; a part that fails ends it, exit "
                             "1. Where the project's check table sets wait_for_verdict, "
                             "only the parts precheck_before_verdict names run until a "
                             "publishable verdict counts at the tip, and it exits 0. "
                             "For a check in a cloud session it reads for a run at the "
                             "tip once, at its start, then does what --wait does")
    parser.add_argument("--early", action="store_true",
                        help="with --if-due: run only the parts precheck_before_verdict "
                             "names, whatever the verdict, and never the check; nothing "
                             "where the project does not set wait_for_verdict")
    parser.add_argument("--first", action="store_true",
                        help="put this run ahead of every other waiting check in this "
                             "machine's check line among tickets of its own level and "
                             "rank, its pre-check parts too, as moxi rounds line --first "
                             "does, and of those that wait to be sent to a cloud "
                             "session; a running check is not changed")
    _writes(parser)


def _check(args, out) -> int:
    from . import checking, cloud_check, precheck_owed

    name, stage = args.round, args.stage
    if name is None:
        from . import by_branch

        found = by_branch.find(os.getcwd(), verb="check")
        name, stage = found.round, found.stage
    elif stage is None:
        raise BadArgument(f"{name} is named with no stage, and a check is of one build",
                          f"moxi rounds check {name} B<n>, or moxi rounds check in the "
                          "build's worktree")
    if args.systems:
        return _systems_read(name, stage, args, out)
    ran = checking.check(name, stage, by=_actor(args), step=args.step,
                         full=args.full, timeout_s=args.timeout_s, wait=not args.no_wait,
                         say=lambda line: print(line, file=sys.stderr, flush=True),
                         urgent=args.urgent, lane=args.lane, if_due=args.if_due,
                         ask_again=args.again, wait_for_result=args.wait,
                         local=args.local, early=args.early, first=args.first,
                         on_done_when=lambda one: _done_when_ran(one, name, stage, out))
    if isinstance(ran, precheck_owed.Stopped):
        for line in ran.lines:
            print(line, file=out)
        return ran.exit_code
    if isinstance(ran, checking.CiChecked):
        code = _ci_checked(ran, args, out)
        if ran.passed and ran.reading is not None:
            _proof_push(ran.name, ran.stage, ran.commit, ran.reading.get("merge_base"), out)
        return code
    if isinstance(ran, cloud_check.CloudChecked):
        code = _cloud_checked(ran, args, out)
        if ran.passed:
            _proof_push(ran.name, ran.stage, ran.commit, ran.merge_base, out)
        return code
    if isinstance(ran, checking.NotRun):
        print(ran.line, file=out)
        code = ran.exit_code
        if (code == 0 and ran.step == checking.CHECK and ran.run is not None
                and ran.run.get("commit") == ran.commit):
            _proof_push(ran.name, ran.stage, ran.commit, ran.run.get("merge_base"), out)
        return code if isinstance(code, int) and 0 <= code <= 255 else codes.ERROR
    if isinstance(ran, checking.Cut):
        print(ran.line, file=out)
        print(f"output: {ran.output}", file=out)
        _warn_of(ran.failed, args.prog, args.verb)
        return ran.exit_code
    code = ran.exit_code
    how = ("passed" if ran.passed else "was ended at its time limit" if code is None
           else f"failed: exit {code}")
    on = "" if ran.lane is None else f" on lane {ran.lane} ({ran.lane_host})"
    print(f"{ran.step} {ran.name} {ran.stage} at {ran.commit[:12]}{on}: {how}, in "
          f"{ran.duration_s:g} s", file=out)
    print(f"ran: {shlex.join(ran.argv)}", file=out)
    print(f"output: {ran.output}", file=out)
    _warn_of(ran.failed, args.prog, args.verb)
    if ran.passed and ran.step == checking.CHECK:
        _proof_push(ran.name, ran.stage, ran.commit, ran.merge_base, out)
    return codes.OK if ran.passed else codes.ERROR


def _done_when_ran(one, name: str, stage: str, out) -> None:
    """Print the run of a stage's `done-when` step that followed its check's pass, or
    why it did not run here; its answer never changes the check's exit code."""
    from . import done_when

    if isinstance(one, Refused):
        print(f"{done_when.STEP} {name} {stage}: not run here, so it is left to be run "
              f"by hand: moxi rounds check {name} {stage} --step {done_when.STEP}",
              file=out)
        for unmet in one.unmet:
            print(f"  {unmet.reason}", file=out)
        return
    code = one.exit_code
    said = ("yes" if one.passed else "no, ended at its time limit" if code is None
            else f"no, exit {code}")
    print(f"{done_when.STEP} {one.name} {one.stage} at {one.commit[:12]}: {said}, in "
          f"{one.duration_s:g} s", file=out)
    print(f"ran: {shlex.join(one.argv)}", file=out)
    print(f"output: {one.output}", file=out)


def _proof_push(name: str, stage: str, tip: str, merge_base: str | None, out) -> None:
    """Print, for a stage that names target systems, the commands that push its checked
    tip to its proof ref and remove it (`system_check.push_lines`); nothing for a stage
    that names none."""
    from . import system_check

    for line in system_check.push_lines(name, stage, tip=tip, merge_base=merge_base):
        print(line, file=out)


def _systems_read(name: str, stage: str, args, out) -> int:
    """`check --systems`: read the proof run of the build's tip on its target systems
    and record the read (`system_check.read`); exit 0 when every system is met."""
    from . import system_check

    system_check.refuse_with(**{
        "--step": args.step is not None, "--full": args.full, "--again": args.again,
        "--wait": args.wait, "--local": args.local, "--lane": args.lane is not None,
        "--here (or --urgent)": args.urgent})
    done = system_check.read(name, stage, by=_actor(args))
    event = done.event
    run = ("no proof run" if event.get("run") is None
           else f"run {event['run']} on {event.get('ref')}")
    print(f"systems {done.name} {done.stage} at {done.commit[:12]} (base "
          f"{str(done.merge_base)[:12]}): {run}" + (f"   {event['url']}" if event.get("url")
                                                    else ""), file=out)
    reference = event.get("reference_run")
    if reference is not None:
        print(f"reference: run {reference} on {event.get('reference')}", file=out)
    for system in event.get("systems") or ():
        one = (event.get("readings") or {}).get(system) or {}
        own_ids = _failure_ids(one.get("own"))
        excused = _failure_ids(one.get("excused"))
        met = "met" if system_check.is_met(one) else "not met"
        print(f"  {system}: {one.get('reading')}, {met}; own: {own_ids or 'none'}; "
              f"excused: {excused or 'none'}", file=out)
    for line in done.push:
        print(line, file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK if done.met else codes.ERROR


def _failure_ids(failures) -> str:
    """The ids of `failures`, each its test or, with none named, its job."""
    return ", ".join(str(one.get("test") or one.get("job")) for one in failures or ())


# -- render ------------------------------------------------------------------------------

#: How many of the render command's last output lines a run with no set prints.
RENDER_TAIL_LINES = 20


def _declare_render(verbs) -> None:
    said = ("Run the project's render.command for a build at its tip, in the build's "
            "worktree, to take a set of screenshots of the pages it changes for the "
            "render judge, then check the set's index.json and record the run. Refused, "
            "with nothing run, unless the build owes the render step at its tip, the "
            "project sets render.command, and the build's worktree is on this machine. "
            "It shoots the tip and then the merge base in a worktree of its own in the "
            "build's scratch folder, leaving the build's worktree as it is, and "
            "compares the two by the bytes of each picture. Each half's output goes to "
            "a render-<n>.log of its own in the build's scratch folder. It keeps the build's two newest sets; the build's finish or "
            "drop removes them all, and the round's folder keeps each set's index copy. "
            "It holds a place of the machine's check lock, beside running checks where "
            "the project's render.memory_mib lets it, else alone. "
            "It exits non-zero when it took no set.")
    parser = verbs.add_parser("render", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", nargs="?",
                        help="the round, <project>/<slug>; left out in a build's "
                             "worktree, the round of the open build on the branch "
                             "checked out there")
    parser.add_argument("stage", metavar="STAGE", nargs="?",
                        help="the stage whose build is shot, B<n>; given with ROUND")
    parser.add_argument("--max-pages", metavar="N", type=int, dest="max_pages",
                        help="shoot at most N pages this run, in place of the recorded "
                             "render.max_pages")
    parser.add_argument("--at", metavar="WHERE", dest="shot_where",
                        help="refused: every run shoots the tip and the merge base, so "
                             "--at base is no longer needed")
    parser.add_argument("--no-wait", action="store_true", dest="no_wait",
                        help="refuse at once when no place of this machine's check "
                             "lock can be taken now, in place of waiting in line")
    _writes(parser)


def _render(args, out) -> int:
    from . import render_step

    name, stage = args.round, args.stage
    if args.shot_where is not None:
        plain = (f"moxi rounds render {name} {stage}" if name and stage
                 else "moxi rounds render ROUND B<n>")
        raise BadArgument(f"--at {args.shot_where} is refused: every run shoots both the tip and "
                          "the merge base, so there is no separate run at the base",
                          plain)
    if name is None:
        from . import by_branch

        found = by_branch.find(os.getcwd(), verb="render")
        name, stage = found.round, found.stage
    elif stage is None:
        raise BadArgument(f"{name} is named with no stage, and a set is of one build",
                          f"moxi rounds render {name} B<n>, or moxi rounds render in the "
                          "build's worktree")
    ran = render_step.render(name, stage, by=_actor(args), max_pages=args.max_pages,
                             wait=not args.no_wait,
                             say=lambda line: print(line, file=sys.stderr, flush=True))
    where = f"{ran.name} {ran.stage} at {ran.head[:12]}"
    code = ran.exit_code
    if ran.empty:
        print(f"render {where}: nothing to shoot at {ran.tip[:12]}, in "
              f"{ran.duration_s:g} s", file=out)
    elif ran.has_set:
        print(f"render {where}: {ran.pages} page{'' if ran.pages == 1 else 's'} shot, in "
              f"{ran.duration_s:g} s", file=out)
    else:
        how = ("was ended at its time limit" if code is None
               else f"was ended for memory at its cap, {ran.cap['cap_mib']} MiB "
                    "(render.memory_mib)"
               if code != 0 and ran.cap.get("cap_end") == "memory"
               else f"failed: exit {code}" if code != 0
               else "wrote no index the judge can read")
        print(f"render {where}: no set, the command {how}, in {ran.duration_s:g} s",
              file=out)
    print(f"ran: {shlex.join(ran.argv)}", file=out)
    print(f"output: {ran.output}", file=out)
    if ran.has_set:
        print(f"set: {ran.shots_dir}", file=out)
        print(f"index: {ran.shots_dir / render_step.INDEX_FILE}", file=out)
        print(f"copy: {ran.copy}", file=out)
        if ran.compare is not None:
            print("compare: " + ", ".join(f"{count} {word}" for word, count in
                                          ran.compare.items()) + f" ({ran.compare_copy})",
                  file=out)
            if render_step.is_equal_set(ran.event):
                print("read: every picture is the same as at the merge base, so no judge "
                      "looks unless a render finding is open", file=out)
        elif ran.base_half is not None:
            from . import places

            print(f"base: no set at {str(ran.merge_base)[:12]} (exit "
                  f"{ran.base_half.get('exit_code')}), so no compare: see "
                  f"{places.expand_home(str(ran.base_half.get('output')))}", file=out)
        for one in ran.missing:
            print(f"missing: {one.get('page')} ({one.get('why')})", file=out)
    elif ran.problems:
        for problem in ran.problems:
            print(f"index: {problem}", file=out)
    else:
        for line in _last_lines(ran.output, RENDER_TAIL_LINES):
            print(f"  {line}", file=out)
    for place in ran.removed:
        print(f"removed: {place}", file=out)
    for kept in ran.kept:
        print(f"kept: {kept.place}: {kept.why}", file=out)
    _warn_of(ran.failed, args.prog, args.verb)
    return codes.OK if ran.has_set else codes.ERROR


def _last_lines(path: os.PathLike, count: int) -> list[str]:
    """The last `count` lines of the file at `path`, none when it can't be read."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 64 * 1024))
            text = fh.read().decode(errors="replace")
    except OSError:
        return []
    return text.splitlines()[-count:]


# -- precheck ----------------------------------------------------------------------------

def _declare_precheck(verbs) -> None:
    said = ("Run one part of a build's pre-check at its tip, in the build's worktree, "
            "through the command the repo's check table names in precheck_run, and record "
            "the part's result: its commit, that commit's merge-base with the target, the "
            "part, the run id rounds made for it and the settings fingerprint. A result "
            "is recorded only when it carries that run id. Its output goes to "
            "precheck-<n>.log in the build's scratch folder. It waits for one place of the "
            "machine's check lock and holds it for the part's run; a part it leaves "
            "running detached holds none, and --wait takes none. Nothing is recorded when the tip or the worktree "
            "changed while it ran. Exits as the part's command did: 0 when the part "
            "passed or nothing is owed, 1 when it failed, 2 when it couldn't run, 3 when "
            "it runs on detached, or when refused.")
    parser = verbs.add_parser("precheck", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", nargs="?",
                        help="the round, <project>/<slug>; left out in a build's "
                             "worktree, the round of the open build on the branch "
                             "checked out there")
    parser.add_argument("stage", metavar="STAGE", nargs="?",
                        help="the stage whose build is pre-checked, B<n>; given with ROUND")
    form = parser.add_mutually_exclusive_group()
    form.add_argument("--part", metavar="ID",
                      help="run the part ID, as the pre-check names it, in place of the "
                           "first one owed")
    form.add_argument("--wait", action="store_true",
                      help="read the part rounds started detached in this worktree, and "
                           "record its result once it has ended")
    _writes(parser)


def _precheck(args, out) -> int:
    from . import precheck_owed, prechecking

    name, stage = args.round, args.stage
    if name is None:
        from . import by_branch

        found = by_branch.find(os.getcwd(), verb="precheck")
        name, stage = found.round, found.stage
    elif stage is None:
        raise BadArgument(f"{name} is named with no stage, and a pre-check is of one build",
                          f"moxi rounds precheck {name} B<n>, or moxi rounds precheck in "
                          "the build's worktree")
    if args.wait:
        done = prechecking.precheck(name, stage, by=_actor(args), part=args.part, wait=True)
    else:
        done = precheck_owed.one_part(
            name, stage, by=_actor(args), part=args.part,
            say=lambda line: print(line, file=sys.stderr, flush=True))
    for line in done.lines:
        print(line, file=out)
    print(f"moxi rounds precheck: {_precheck_words(done)}", file=out)
    if done.exit_code not in (prechecking.PASSED, prechecking.DETACHED):
        print(f"output: {done.output}", file=out)
    _warn_of(done.failed, args.prog, args.verb)
    return done.exit_code


def _precheck_words(done) -> str:
    """What `precheck` says of a part's run, last: what became of the part, how many are
    owed and the command to run next."""
    from . import prechecking

    if done.not_needed is not None:
        return (f"{done.stage} of {done.name}: no pre-check is needed, {done.not_needed}; "
                f"moxi rounds check {done.name} {done.stage} is its check")
    where = f"{done.stage} of {done.name} at {done.commit[:12]}"
    wait = f"{done.again} --wait"
    if done.exit_code == prechecking.NOT_RUN:
        why = f": {done.said}" if done.said else ""
        return (f"{where}: the pre-check part could not run (exit 2){why}, so nothing is "
                "recorded")
    if done.part is None:
        return (f"{where}: nothing owed at {done.commit[:12]}; moxi rounds check {done.name} "
                f"{done.stage} may take its place")
    if done.exit_code == prechecking.DETACHED:
        how = "still running" if done.recorded is None else "running detached"
        return f"{where}: {how}: {done.part}; wait with {wait}"
    how = ("pass" if done.exit_code == prechecking.PASSED
           else "cut" if done.entry.get("cut") else "fail")
    kept = ("recorded" if done.recorded is not None
            else "recorded before" if done.already else "not recorded")
    return (f"{where}: {done.part} {how}, {kept} | owed {done.owed} | next: "
            f"{done.again}")


# -- hand-in -----------------------------------------------------------------------------

def _declare_hand_in(verbs) -> None:
    said = ("Record the hand-in of a build or fix pass: the block FILE holds (its first "
            "line `state: done`, `state: left` or `state: blocked: <why>`, then optional "
            "`left:` and `owed:` lines), read from a hand-off file or from the last "
            "`## Hand-in` section of a build report, with the count of the files the "
            "build changed at its branch's tip, read from git: every path changed since "
            "the merge-base with the target, less generated files and one-line edits. A "
            "typed `files:` line is not the count. Nothing stops on the count. Until a "
            "driver hands in each end of a queued job, a lead runs this by hand.")
    parser = verbs.add_parser("hand-in", help=said, description=said)
    parser.add_argument("target", metavar="ROUND", help="the round, <project>/<slug>")
    parser.add_argument("stage", metavar="STAGE", help="the stage of the build, B<n>")
    parser.add_argument("file", metavar="FILE",
                        help="the hand-off file, or the build report; a relative "
                             "name not found here is read in the round folder, as "
                             "b<n>-build.md")
    parser.add_argument("--job", metavar="ID",
                        help="the queued job whose run this is; a second hand-in of the "
                             "same job and run writes nothing and prints the first")
    parser.add_argument("--run", metavar="N", type=int,
                        help="the job's run, from 1 (default: 1); given with --job")
    _writes(parser)


def _hand_in(args, out) -> int:
    from . import hand_in

    done = hand_in.hand_in(args.target, args.stage, args.file, by=_actor(args),
                           job=args.job, run=args.run)
    record = done.record
    said = "handed in" if done.written else "already handed in, nothing written"
    print(f"{done.name} {args.stage}: {said}", file=out)
    print(f"hand-in: {hand_in.line(record)}", file=out)
    owed = hand_in.owed_lines(record)
    for item in owed if len(owed) > 1 else ():
        print(f"  owed: {item}", file=out)
    if record.get("tip"):
        base = record.get("base") or "?"
        print(f"counted: {str(base)[:12]}..{str(record['tip'])[:12]}", file=out)
    for _callback, exc in done.failed:
        print(f"warning: written, but an after-write step failed: {exc}", file=out)
    return 0


# -- merge-target ------------------------------------------------------------------------

def _declare_merge_target(verbs) -> None:
    said = ("Merge a build's target into its branch, in the build's worktree, rebuilding "
            "the generated files the merge left conflicted and settling the files of "
            "settled_files both sides changed with the repo's own commands, in a repo that "
            "names generated_files or settled_files. A conflict on generated files alone is rebuilt by the "
            "repo's commands and committed as the merge. A conflict on a source is left "
            "under way for you: resolve and stage the sources, then run it again, and it "
            "rebuilds the generated files and commits the merge. A rebuild that fails "
            "commits nothing and puts the generated files back as git's merge left them. "
            "Records nothing; exits 0 when the branch holds the target, 1 when a conflict "
            "or a failed rebuild is left or the target moved on past the commit merged, "
            "3 when refused.")
    parser = verbs.add_parser("merge-target", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", nargs="?",
                        help="the round, <project>/<slug>; left out in a build's "
                             "worktree, the round of the open build on the branch "
                             "checked out there")
    parser.add_argument("stage", metavar="STAGE", nargs="?",
                        help="the stage whose build's branch takes the target, B<n>; "
                             "given with ROUND")
    _writes(parser)


def _merge_target(args, out) -> int:
    from . import merging

    name, stage = args.round, args.stage
    if name is None:
        from . import by_branch

        found = by_branch.find(os.getcwd(), verb="merge-target")
        name, stage = found.round, found.stage
    elif stage is None:
        raise BadArgument(f"{name} is named with no stage, and a merge is into one "
                          "build's branch",
                          f"moxi rounds merge-target {name} B<n>, or moxi rounds "
                          "merge-target in the build's worktree")
    _actor(args)
    done = merging.merge_target(name, stage)
    at = f"{done.target} at {(done.merged_commit or done.head)[:12]}"  # noqa: MX7 -- at names a target and commit
    if done.outcome == merging.ALREADY:
        print(f"the branch already holds {at}; nothing to merge", file=out)  # noqa: MX7 -- at names a target and commit
    elif done.outcome == merging.MERGED:
        print(f"merged {at}: {str(done.commit)[:12]}", file=out)  # noqa: MX7 -- at names a target and commit
        if done.rebuilt:
            print(f"settled: {', '.join(done.rebuilt)}", file=out)
        if done.no_line is not None:
            print(f"no Commit-Check line: {done.no_line}", file=out)
    elif done.outcome == merging.REBUILT:
        print(f"merged {at}, rebuilding the generated files: {str(done.commit)[:12]}",  # noqa: MX7 -- at names a target and commit
              file=out)
        print(f"rebuilt: {', '.join(done.rebuilt) or 'nothing changed'}", file=out)
        if done.no_line is not None:
            print(f"no Commit-Check line: {done.no_line}", file=out)
    elif done.outcome == merging.CONFLICT:
        print(f"merging {at} conflicts on sources; the merge is left under way in "  # noqa: MX7 -- at names a target and commit
              f"{done.worktree}", file=out)
        print(f"unmerged sources: {', '.join(done.sources)}", file=out)
        print(f"unmerged generated files: {', '.join(done.generated_paths) or 'none'}", file=out)
        print("next: resolve the sources and git add them, then run moxi rounds "
              "merge-target again", file=out)
    elif done.outcome == merging.FAILED:
        if done.output:
            print(done.output, file=out)
        what = ("settling files" if done.unsettled
                else "the rebuild of the generated files")
        print(f"{what} failed: {done.failure}", file=out)
        fix = "command" if done.unsettled else "sources"
        if done.moved_from is not None:
            print("the worktree is left as the command left it: git reset --hard "
                  f"{done.moved_from} in {done.worktree} takes it back to before the merge",
                  file=out)
            print(f"next: fix the {fix} so that it commits nothing, then run moxi rounds "
                  "merge-target again", file=out)
        else:
            print("nothing was committed: the merge is under way as before, your staged "
                  "resolution kept and every other file as git's merge left it",
                  file=out)
            print(f"next: fix the {fix} and run moxi rounds merge-target again, or git "
                  "merge --abort", file=out)
    else:
        if done.output:
            print(done.output, file=out)
        print(f"merging {at} stopped with nothing unmerged and was aborted: "  # noqa: MX7 -- at names a target and commit
              f"{done.failure}", file=out)
    if done.target_moved:
        print(f"{done.target} has moved on to {done.head[:12]} since that merge began; "
              "next: run moxi rounds merge-target again to merge it", file=out)
    return codes.OK if done.holds_target else codes.ERROR


# -- finish ------------------------------------------------------------------------------

def _declare_finish(verbs) -> None:
    said = ("Finish a build at its branch's tip, once every gate of finish holds there: "
            "take the repo's finish lock, run the repo's finish actions in order, each "
            "recorded under its id before the next starts, and record the finish. The "
            "merge action merges the tip into the target with a merge commit. A failed "
            "action is recorded and undoes nothing; run finish again once it is fixed. "
            "After a merge, the build's worktree, scratch folder and branch are "
            "removed where rounds made them and nothing would be lost; with no merge, "
            "only its scratch folder.")
    parser = verbs.add_parser("finish", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", nargs="?",
                        help="the round, <project>/<slug>; left out in a build's "
                             "worktree, the round of the open build on the branch "
                             "checked out there")
    parser.add_argument("stage", metavar="STAGE", nargs="?",
                        help="the stage whose build is finished, B<n>; given with ROUND")
    parser.add_argument("--again", metavar="ID",
                        help="run once more the command action ID, which started and "
                             "has no result at the tip, once you have looked at what "
                             "it did; taken for no other action")
    parser.add_argument("--urgent", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--leave", action="store_true",
                        help="in a repo that lands through its queue, take the build "
                             "out of the queue at once")
    _writes(parser)


def _refuse_urgent(name: str, stage: str) -> None:
    """Refuse `finish --urgent`, for every build: a build's level says how urgent it is,
    and it changes by `mark`, with a reason. A build with a level on record is told so;
    one marked urgent before levels (`levels.stage_level`'s `old_urgent`) stays so until
    it lands or is dropped, and a plain finish joins it urgent."""
    from . import levels

    placed = levels.build_levels([(name, stage)])[0]
    mark = f"moxi rounds mark {name} {stage} --level LEVEL --reason TEXT"
    if placed is None:
        unmet = Unmet("finish takes no --urgent: a build's level says how urgent it is, "
                      "and it changes by mark", mark)
    elif placed["old_urgent"]:
        unmet = Unmet(f"{stage} is marked urgent already, and stays so until it lands or "
                      "is dropped: finish it with no flag", f"moxi rounds finish {name} {stage}")
    else:
        unmet = Unmet(f"{stage} has a level on record ({placed['level']}); a level "
                      "changes by mark", mark)
    raise Refused([unmet])


def _finish(args, out) -> int:
    from . import finishing, joining

    name, stage = args.round, args.stage
    if name is None:
        from . import by_branch

        found = by_branch.find(os.getcwd(), verb="finish")
        name, stage = found.round, found.stage
    elif stage is None:
        raise BadArgument(f"{name} is named with no stage, and a finish is of one build",
                          f"moxi rounds finish {name} B<n>, or moxi rounds finish in the "
                          "build's worktree")
    if args.urgent:
        _refuse_urgent(name, stage)
    repo = joining.queue_repo(name, stage)
    joining.refuse_flags(leave_=args.leave, repo=repo, name=name, stage=stage)
    if repo is not None:
        return _queue_finish(args, name, stage, out)

    def on_action(one) -> None:
        # Said as it is recorded, so it is seen even when the finish is refused after.
        if one.hand_merge:
            print(f"found hand merge {str(one.landing)[:12]}: {one.output}", file=out)
        elif one.state == finishing.STARTED and one.again is not None:
            why = ("its repeat is set" if one.again == finishing.REPEAT
                   else "--again asked for it")
            # Said before it runs, since what it prints follows.
            print(f"{one.id}: started at {times.moment(one.started_at)} and has no result; run "
                  f"again, as {why}", file=out, flush=True)

    try:
        done = finishing.finish(name, stage, by=_actor(args), on_action=on_action,
                                again=args.again)
    except finishing.ActionFailed as exc:
        if exc.output:
            print(exc.output, file=out)
        raise
    print(f"finish {done.name} {done.stage} at {done.tip[:12]}", file=out)
    if done.cleared is not None:
        print(f"cleared the finish lock of a holder that had ended: {done.cleared}",
              file=out)
    for one in done.actions:
        how = (f"skipped by the operator, {one.skipped_by}; not run"
               if one.skipped_by is not None
               else one.state if one.ran else f"{one.state} before, not run again")
        landed = ("" if one.landing is None else
                  f": {one.landing[:12]} on the target, which was at "
                  f"{str(one.target_before)[:12]}")
        print(f"{one.id}: {how}{landed}", file=out)
        if one.not_settled:
            print(f"{one.id}: both sides changed {', '.join(one.not_settled)}, which "
                  "settled_files names and finish's own merge doesn't settle; look at "
                  "them on the target. moxi rounds merge-target before the check settles "
                  "them", file=out)
        if one.kept is not None:
            print(f"{one.id}: kept the checkout it added, {one.kept.place}: "
                  f"{one.kept.line()}", file=out)
    print(f"finished {done.stage}" if done.event is not None
          else f"{done.stage} was already recorded as finished", file=out)
    if done.owed is not None:
        print(f"render: {done.owed}", file=out)
    if done.install is not None:
        print(done.install, file=out)
    if done.later is not None:
        print(f"later: {done.later}", file=out)
    _cleanup_lines(done.removed, done.kept, out, done.unscanned)
    if done.branch is not None:
        print(f"branch: {done.branch}", file=out)
    _ref_lines(done.refs, out)
    if done.landed:
        print(f"Landed line: {', '.join(done.landed)}", file=out)
    if done.landed_unsent is not None:
        print(f"{args.prog} finish: warning: {done.landed_unsent}; the finish stands",
              file=sys.stderr)
    for one in done.started:
        print(f"self-start: {one.line}", file=out)
    if done.unrecorded is not None:
        print(f"{args.prog} finish: warning: {done.unrecorded}; the finish stands",
              file=sys.stderr)
    if not done.released:
        print(f"{args.prog} finish: warning: the finish lock no longer pointed at this "
              "finish's own and was left as it is; moxi doctor rounds names it if it "
              "stays", file=sys.stderr)
    _warn_of(done.failed, args.prog, args.verb)
    return codes.OK


def _queue_finish(args, name: str, stage: str, out) -> int:
    """`finish` in a repo that lands through its queue: join it and start its lander,
    or with `--leave` leave it."""
    from . import finishing, joining, lander

    if args.again is not None:
        raise BadArgument("--again runs a finish action again, and a queued build's "
                          "finish runs none: the lander merges it",
                          f"moxi rounds finish {name} {stage}")
    if args.leave:
        try:
            left = joining.leave(name, stage, by=_actor(args))
        except Locked as exc:  # its one record was not written
            raise finishing.Held.of(exc) from None
        print(f"left the queue: {left.name} {left.stage} at {left.tip[:12]}", file=out)
        if left.rebuilds is not None:
            print(f"it was in batch {left.rebuilds}: the lander builds that batch again "
                  "without it, and its members' CI runs again", file=out)
        if left.held:
            started = lander.start(left.repo)
            print(f"lander: started ({started.how}); it reads the held member's exit "
                  f"and logs to {started.log}", file=out)
        return codes.OK
    try:
        joined = joining.join(name, stage, by=_actor(args))
    except Locked as exc:  # its one record was not written
        raise finishing.Held.of(exc) from None
    started = lander.start(joined.repo)
    if joined.moved is not None:
        print(f"left the queue at {joined.moved[:12]}: the branch moved", file=out)
    how = ("made urgent where it waits" if joined.made_urgent
           else "already queued" if joined.already else "queued")
    urgent = ", urgent" if joined.urgent else ""
    if joined.urgent and joined.marked:
        urgent += " (the build is marked urgent until it lands or is dropped)"
    print(f"{how}: position {joined.position}{urgent}, {joined.name} {joined.stage} at "
          f"{joined.tip[:12]}; the lander merges it, and moxi rounds next names what "
          "becomes of it", file=out)
    print(f"lander: started ({started.how}); it exits at once if another runs, and "
          f"logs to {started.log}", file=out)
    return codes.OK


def _ci_checked(ran, args, out) -> int:
    from . import ci

    print(f"check {ran.name} {ran.stage} at {ran.commit[:12]}, by CI", file=out)
    if ran.pushed is not None and ran.already:
        print(f"pushed: nothing, {ran.pushed} {ran.ref or 'the branch'} is already at "
              "the tip", file=out)
    elif ran.pushed is not None:
        print(f"pushed: {ran.pushed}" + ("" if ran.ref is None else f" {ran.ref}, forced"),
              file=out)
    local = ran.local
    if local is not None:
        code = local["exit_code"]
        how = ("passed" if code == 0 else "was ended at its time limit" if code is None
               else f"failed: exit {code}")
        print(f"{ci.LOCAL}: {how}, in {local['duration_s']:g} s; ran: "
              f"{shlex.join(local['argv'])}; output: {local['output']}", file=out)
    elif ran.is_build:
        print(f"read: the runs of ci.build_workflows at {ran.commit[:12]}; nothing runs "
              "here for a build checked by CI", file=out)
    else:
        print(f"{ci.LOCAL}: not run; it passed at this tip before, or none is declared",
              file=out)
    if ran.read_failed is not None:
        print(ran.read_failed, file=out)
        print(f"  fix: moxi rounds check {ran.name} {ran.stage} --full meets the gate "
              "without CI", file=out)
    reading = ran.reading
    if reading is not None:
        print(f"ci: {reading['reading']}", file=out)
        for one in reading["workflows"]:
            url = "" if one["url"] is None else f"   {one['url']}"
            print(f"  {one['path']}: {one['reading']}{url}", file=out)
            for job in one.get("jobs") or ():
                if job["reading"] not in (ci.GREEN, ci.SKIPPED):
                    url = "" if job["url"] is None else f"   {job['url']}"
                    print(f"    {job['name']}: {job['reading']}{url}", file=out)
        for line in _ci_way_on(ran.name, ran.stage, reading["reading"]):
            print(f"  fix: {line}", file=out)
    _warn_of(ran.failed, args.prog, args.verb)
    return codes.OK if ran.passed else codes.ERROR


def _result_file(recorded) -> str:
    """The file a cloud check's outcome `recorded` was read from, as the read line names
    it: a part's file with its part's branch for a pair (`cloud_split.result_place`)."""
    from . import cloud_split

    file, branch, part = cloud_split.result_place(recorded)
    return file if part is None else f"{file} of part {part} on {branch}"


def _cloud_checked(ran, args, out) -> int:
    from . import cloud_check

    again = f"moxi rounds check {ran.name} {ran.stage}"
    # What asks for a fresh session, and what sends it where rounds does.
    afresh = f"{again} --again" + (f", then {again} --wait," if ran.sends else "")
    print(f"check {ran.name} {ran.stage} at {ran.commit[:12]} (base "
          f"{ran.merge_base[:12]}), in a cloud session: {ran.state}", file=out)
    print(f"branch: {ran.branch}", file=out)
    if ran.state == cloud_check.ASKED and ran.sends:
        print(f"asked: request {ran.request['n']}, not sent yet; nothing runs", file=out)
        print(f"  next: {again} --wait sends it to a cloud session and waits for the result",
              file=out)
    elif ran.state == cloud_check.ASKED:
        print(f"asked: request {ran.request['n']}, for a cloud-check lane to push the tip "
              f"to {ran.branch} and run it; nothing runs here", file=out)
        print(f"  next: {again} reads its result, or {again} --wait waits for it",
              file=out)
    elif ran.state in (cloud_check.PENDING, cloud_check.UNUSABLE):
        read = f" at {ran.read.head[:12]}" if ran.read and ran.read.head else ""
        print(f"read{read}: {ran.state}, nothing recorded", file=out)
        for line in ran.why:
            print(f"  {line}", file=out)
        if ran.state == cloud_check.UNUSABLE:
            print(f"  next: {afresh} asks for a fresh run", file=out)
        elif ran.sends:
            print(f"  next: {again} --wait sends it where nothing has, waits for the result "
                  "and records it", file=out)
        else:
            print(f"  next: {again} reads again, or {again} --wait waits for it",
                  file=out)
    elif ran.state == cloud_check.UNFINISHED:
        how = "recorded before" if ran.already else "recorded"
        cause = cloud_check.cut_cause(ran.ran)
        print(f"read: {_result_file(ran.ran)} at "
              f"{str(ran.ran.get('result_commit'))[:12]}, exit "
              f"{ran.ran.get('result_exit')}; {how} as a check that didn't run to its end"
              if cause == cloud_check.UNFINISHED else
              f"read: no result that can be used; {how} as {cause}", file=out)
        for line in ran.why:
            print(f"  why: {line}", file=out)
        if ran.left is not None and not ran.left.is_used_up:
            print(f"  next: {ran.left.way_on(again)}", file=out)
        else:
            print(f"  next: {again} --again, then {again} --wait, for a fresh session",
                  file=out)
            print(f"  or: {again} --local runs the build's scoped check here, and its pass "
                  "meets the check", file=out)
    else:
        recorded = ran.ran
        how = "recorded before" if ran.already else "recorded"
        print(f"read: {_result_file(recorded)} at "
              f"{str(recorded.get('result_commit'))[:12]}, "
              f"exit {recorded.get('result_exit')}; {how} as exit "
              f"{recorded.get('exit_code')}", file=out)
        for one in recorded.get("environment_failures") or ():
            if isinstance(one, dict):
                print(f"  environment failure {one.get('id')}: {one.get('kind')}, rerun "
                      f"{one.get('rerun')}: {one.get('why')}", file=out)
        flaky = recorded.get("flaky") or ()
        if flaky:
            print(f"  flaky: {', '.join(str(one) for one in flaky)}", file=out)
        for line in ran.why:
            print(f"  not green: {line}", file=out)
        not_run = cloud_check.not_run_there(recorded.get("environment_failures") or [])
        if ran.state == cloud_check.RED and not_run:
            print(f"  not run in the cloud: {', '.join(not_run)}", file=out)
            print(f"  fix: {again} --local runs the build's scoped check here, and its "
                  "pass meets the check", file=out)
        if ran.state == cloud_check.RED and (recorded.get("failed_ids") or not not_run):
            checks = f"{again} --wait" if ran.sends else again
            print(f"  fix: fix and commit, then {checks}; or {afresh} for a fresh "
                  "run at this tip", file=out)
    if ran.waited_s:
        print(f"waited: {ran.waited_s:.0f} s", file=out)
    _warn_of(ran.failed, args.prog, args.verb)
    return codes.OK if ran.passed else codes.ERROR


def _ci_way_on(name: str, stage: str, whole: str) -> list[str]:
    from . import ci

    again, full = f"moxi rounds check {name} {stage}", f"moxi rounds check {name} {stage} --full"
    return {ci.PENDING: [f"once CI ends, {again} reads again; the local part is not run "
                         "again at this tip"],
            ci.ABSENT: [f"push the branch or set ci.remote, see that the workflow runs on "
                        f"a branch push, then {again}"],
            ci.RED: [f"fix and commit, then {again}", f"or {full}"]}.get(whole, [])


# -- drive -------------------------------------------------------------------------------

def _declare_drive(verbs) -> None:
    said = ("Run the driver: the steps of a round that are decided from records alone, "
            "each through the verb that owns it, where the round's project has a switch "
            "of the driver's on (drive, start_when_ready, land_command). With a round, "
            "drive that round; with none, drive the rounds due, the sweep's included, up "
            "to drive.per_tick. --dry-run says, for each step, the row that would act "
            "and why, and writes and tells nothing. Exits 0 when done or when there is "
            "nothing to do, 3 when a row's verb refused, the round can't be found or no "
            "switch is on, 2 for a bad argument.")
    parser = verbs.add_parser("drive", help=said, description=said)
    parser.add_argument("target", metavar="ROUND", nargs="?",
                        help="the round, <project>/<slug>; left out, the rounds due")
    parser.add_argument("--dry-run", action="store_true",
                        help="say what each row would do, and write and tell nothing")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print what was decided as JSON")


def _drive(args, out) -> int:
    import json

    from . import driving

    if args.target is not None:
        done = [driving.drive(args.target, dry_run=args.dry_run, say=None)]
    elif args.dry_run:
        done = [driving.drive(name, dry_run=True) for name in driving.open_rounds()]
    else:
        done = driving.drive_rounds()
    if args.as_json:
        out.write(json.dumps([one.data() for one in done], indent=2, sort_keys=True)
                  + "\n")
    else:
        if not done:
            print("no round is due for the driver", file=out)
        for one in done:
            for line in driving.lines(one):
                print(line, file=out)
    return codes.REFUSED if any(one.refused for one in done) else 0


# -- drop --------------------------------------------------------------------------------

def _declare_drop(verbs) -> None:
    said = ("Drop a round, or with a stage the open build of that stage: end it short "
            "of its work. The operator drops any round or build, with a pointer to "
            "where the operator said so; the lead drops only a round that holds none of the "
            "operator's acts, or a build that is gone or empty with no commit of its "
            "own, as git reads it now, with a pointer to why. A round's open and "
            "parked questions go to the project's list as they are, where they hold "
            "up nothing, or with --withdraw-questions are withdrawn. A dropped round "
            "takes no new work; a correction of one of its rulings is still recorded. "
            "A dropped build's stage stays "
            "owed. No branch is deleted; the ended builds' folders are removed where "
            "the removal rule proves they may go. With --leftovers: the sweep of the "
            "folders ended builds left on this machine, a dry run without --remove, "
            "and always one while sweep.armed is false.")
    parser = verbs.add_parser("drop", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", nargs="?",
                        help="the round, <project>/<slug>")
    parser.add_argument("stage", metavar="STAGE", nargs="?",
                        help="the stage, B<n>, whose open build is dropped; left out, "
                             "the whole round is")
    parser.add_argument("--by", choices=("lead", "operator"),
                        help="whose drop it is: the operator's, of any round or "
                             "build, or the lead's, of a round that holds no ruling, "
                             "no skip, no question asked with the operator's "
                             "pointer, no opening on the operator's go, no build that "
                             "reached its target or may have, no decision on such a "
                             "build, "
                             "no open waiting item and no open build the lead may not "
                             "drop; or of a build git reads as gone, or empty with "
                             "no commit of its own, that shares with no other")
    parser.add_argument("--record", metavar="PTR",
                        help="with --by operator, a pointer to where the operator dropped it; "
                             "with --by lead, a pointer to why; one token: "
                             "comms:<digits>, <session>@<UTC time>, an https:// URL, "
                             "file:<path in the round's folder>#<anchor>, or "
                             "page:<page>/<act id>@<UTC time>, the operator's act on a "
                             "page; a drop without one is refused")
    parser.add_argument("--said", metavar="TEXT",
                        help="for an idea, the person's words: the idea is dropped as "
                             "the operator's drop, with no --by, its pointer --record "
                             "when given, else found as for moxi rounds idea")
    parser.add_argument("--withdraw-questions", action="store_true",
                        help="withdraw the round's open and parked questions, where "
                             "they would go to the project's list; the operator's "
                             "alone")
    parser.add_argument("--leftovers", action="store_true",
                        help="sweep the worktrees and scratch folders that ended builds "
                             "left on this machine: say what would go, and what stays "
                             "and why; it takes no round, --by or --record")
    parser.add_argument("--refs", action="store_true",
                        help="with --leftovers, also give the account of CI's own refs "
                             "on the remote of each project whose ci names a ref: each "
                             "branch under the prefix of ref, or of full_ref where set, "
                             "that no build that has not ended, nor the target, owns; "
                             "it reaches the network")
    parser.add_argument("--remove", action="store_true",
                        help="with --leftovers, remove what would go; refused, after "
                             "the dry run, while sweep.armed is false, and with --refs "
                             "until sweep.refs_armed is true as well, when no folder "
                             "goes either")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="with --leftovers, print the account as JSON")
    _writes(parser)


def _drop_idea(args, out) -> int:
    from . import ideas

    if args.round is None or args.stage is not None or args.by is not None \
            or args.withdraw_questions:
        raise BadArgument("--said drops an idea, with no stage, --by or "
                          "--withdraw-questions",
                          "moxi rounds drop ROUND --said TEXT [--record PTR]")
    words = _words_of(args, f"moxi rounds drop {args.round}")
    dropped = ideas.drop(args.round, words_=words, by=_actor(args))
    print(f"dropped {dropped.name}   by: {dropped.by}   record: {dropped.record}",
          file=out)
    _warn_of(dropped.failed, args.prog, args.verb)
    return codes.OK


def _drop(args, out) -> int:
    from . import dropping

    if args.leftovers:
        return _leftovers(args, out)
    if args.remove or args.as_json or args.refs:
        raise BadArgument("--remove, --refs and --json are for the sweep of leftover "
                          "folders", "add --leftovers, or leave them out")
    if args.said is not None:
        return _drop_idea(args, out)
    if args.round is None or args.by is None:
        raise BadArgument("a drop names the round and whose drop it is",
                          "moxi rounds drop ROUND [B<n>] --by lead|operator --record PTR")
    if args.stage is not None:
        return _drop_build(args, out)
    dropped = dropping.drop(args.round, by=args.by, record=args.record,
                            run_by=_actor(args),
                            withdraw_questions=args.withdraw_questions)
    project = dropped.name.partition("/")[0]
    print(f"dropped {dropped.name}   by: {dropped.by}   record: {dropped.record}",
          file=out)
    withdrawn = [one for one, where in dropped.went if where == dropping.WITHDRAWN]
    moved = [f"{one} as {where}" for one, where in dropped.went
             if where != dropping.WITHDRAWN]
    if moved:
        print(f"questions now on the list of {project}: {', '.join(moved)}", file=out)
    if withdrawn:
        print(f"questions withdrawn: {', '.join(withdrawn)}", file=out)
    if not dropped.went:
        print("it had no open or parked question", file=out)
    for one in dropped.event.get("tips") or ():
        print(f"ended {one['stage']}: {one['branch']} at "
              f"{'no branch' if one['tip'] is None else one['tip'][:12]}, kept in git",
              file=out)
    _cleanup_lines(dropped.removed, dropped.kept, out, dropped.unscanned)
    _ref_lines(dropped.refs, out)
    _warn_of(dropped.failed, args.prog, args.verb)
    return codes.OK


def _drop_build(args, out) -> int:
    """`drop ROUND B<n>`: drop the open build of one stage."""
    from . import dropping

    if args.withdraw_questions:
        raise BadArgument("a build's drop changes no question: --withdraw-questions is "
                          "for a round's drop", "leave --withdraw-questions out")
    dropped = dropping.drop_build(args.round, args.stage, by=args.by,
                                  record=args.record, run_by=_actor(args))
    [tip] = dropped.event["tips"]
    print(f"dropped {dropped.name} {dropped.stage}   by: {dropped.by}   record: "
          f"{dropped.record}", file=out)
    print(f"branch: {tip['branch']} at "
          f"{'no branch' if tip['tip'] is None else tip['tip'][:12]}, kept in git; "
          f"the stage stays owed: commission it again, or take it out of the plan",
          file=out)
    _cleanup_lines(dropped.removed, dropped.kept, out, dropped.unscanned)
    _ref_lines(dropped.refs, out)
    _warn_of(dropped.failed, args.prog, args.verb)
    return codes.OK


def _leftovers(args, out) -> int:
    """`drop --leftovers [--refs] [--remove]`: the sweep of ended builds' folders, and
    with `--refs` the account of CI's own refs on the remotes. `--remove` removes while
    `sweep.armed` is true; with `--refs` it needs `sweep.refs_armed` too, and while
    either is false it removes nothing, prints both lists and is refused."""
    import json

    from . import settings as own
    from . import sweeping

    given = [flag for flag, value in (("ROUND", args.round), ("--by", args.by),
                                      ("--record", args.record), ("--as", args.actor))
             if value is not None]
    if args.withdraw_questions:
        given.append("--withdraw-questions")
    if given:
        raise BadArgument(f"the sweep changes no record of any round, so it takes no "
                          f"{', '.join(given)}", f"{sweeping.DRY_RUN} [--remove]")
    settings = own.load()
    # With --refs, a removal needs both keys: while either is off, no folder goes either.
    held = _held_keys(settings) if args.refs and args.remove else ()
    swept = sweeping.run(remove=args.remove and not held, settings=settings)
    refs = None
    if args.refs:
        from . import ci_refs

        refs = ci_refs.account(
            settings, removing=swept.removing and bool(settings["sweep.refs_armed"]))
    if args.as_json:
        found = swept.as_json()
        if refs is not None:
            found["refs"] = refs.as_json()
        print(json.dumps(found, indent=2), file=out)
    else:
        _account_lines(swept, out, held)
        if refs is not None:
            _ref_account_lines(refs, swept, out, _held_keys(settings))
    if held:
        raise Refused([_refs_unmet(settings, held)])
    if args.remove and not swept.armed:
        raise Refused([Unmet("the sweep is switched off (sweep.armed is false), so it "
                             "removes nothing; above is what it would remove",
                             "to let it remove, set armed = true under [sweep] in "
                             "rounds' config (moxi config set rounds sweep.armed true), "
                             f"then run {sweeping.REMOVE}")])
    return codes.OK


#: The keys a removal of CI's refs on the remotes needs, in the order they are named.
_REFS_KEYS = ("sweep.armed", "sweep.refs_armed")


def _held_keys(settings) -> tuple[str, ...]:
    """Each key a removal of CI's refs on the remotes needs that is false."""
    return tuple(key for key in _REFS_KEYS if not settings[key])


def _set_words(keys) -> str:
    """How to set each of the sweep's `keys` true, in words: `set armed = true under
    [sweep] in rounds' config`."""
    names = " and ".join(f"{key.partition('.')[2]} = true" for key in keys)
    return f"set {names} under [sweep] in rounds' config"


def _refs_unmet(settings, held) -> Unmet:
    """The refusal of `--refs --remove` while one of the keys it needs is false: it
    names each such key, and that no folder went either. While `sweep.armed` is true it
    names the command that removes the folders alone."""
    from . import ci_refs, sweeping

    off = " and ".join(f"{key} is false" for key in held)
    said = (f"removing CI's own refs on a remote needs sweep.armed and "
            f"sweep.refs_armed both true, and {off}, so nothing was removed, no "
            "folder either; above is what would go")
    fix = f"{_set_words(held)} (moxi config rounds shows the file), then run {ci_refs.REMOVE}"
    if settings["sweep.armed"]:
        fix += f"; {sweeping.REMOVE}, without --refs, removes the folders alone"
    return Unmet(said, fix)


def _account_lines(swept, out, held=()) -> None:
    """The sweep's account: each leftover folder and trash entry, what became of it, and
    the command that removes what would go. `held` are the false keys that kept a run
    with `--refs --remove` from removing."""
    from . import sweeping

    if swept.removing:
        print("leftover folders of ended builds on this machine", file=out)
    else:
        off = held or (() if swept.armed else ("sweep.armed",))
        why = ": " + " and ".join(f"{key} is false" for key in off) if off else ""
        print(f"leftover folders of ended builds on this machine (dry run{why})",
              file=out)
    for line in swept.lines():
        print(line, file=out)
    if swept.clear:
        print("no folder of an ended build is left on this machine", file=out)
    if swept.timed_out:
        print("the run stopped starting removals after "
              f"{sweeping.TIME_LIMIT_S:g} seconds; run it again for the rest", file=out)
    goes = swept.would_go or [one for one in swept.trash
                              if one.fate == sweeping.WOULD_DELETE]
    if goes and not swept.removing:
        arm = "" if swept.armed else f"{_set_words(('sweep.armed',))}, then: "
        print(f"then: {arm}{sweeping.REMOVE}", file=out)


def _ref_lines(refs, out) -> None:
    """Say what became of each of CI's own refs of an ended build."""
    for one in refs:
        print(one.line(), file=out)


def _ref_account_lines(refs, swept, out, off=()) -> None:
    """The account of CI's own refs on the remotes, and the command that removes what
    would go. `off` are the keys a removal of refs needs that are false."""
    from . import ci_refs

    why = ""
    if not swept.removing:
        named = " and ".join(f"{key} is false" for key in off)
        why = f" (dry run: {named})" if off else " (dry run)"
    print(f"CI's own refs on the remotes{why}", file=out)
    for line in refs.lines():
        print(line, file=out)
    if not refs.refs and not refs.unlisted:
        print("no ref of CI's own is on a remote", file=out)
    if refs.would_go and not swept.removing:
        arm = f"{_set_words(off)}, then: " if off else ""
        print(f"then: {arm}{ci_refs.REMOVE}", file=out)


def _cleanup_lines(removed, kept, out, unscanned=()) -> None:
    """Say where the scratch gate was not run, which of an ended build's folders were
    removed, and which the removal rule kept, with the check that kept each."""
    for line in unscanned:
        print(line, file=out)
    for removed_dir in removed:
        print(f"removed {removed_dir}", file=out)
    for one in kept:
        print(f"kept {one.place}: {one.line()}; it is left for the sweep of leftover "
              "folders", file=out)


# -- next --------------------------------------------------------------------------------

def _declare_next(verbs) -> None:
    from . import next_step

    said = ("Say what is done next in a round: the step it is at, who does it, at "
            "which tier, what they read, the command that completes it and what it "
            "waits for, then what the lead should know. With --schema, print the "
            "empty data block of a report of that kind, or of a prepared answer. "
            "Nothing is recorded; where a "
            "build of the round waits in a queue that no lander runs, a lander is "
            "started and said.")
    parser = verbs.add_parser("next", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", nargs="?",
                        help="the round, <project>/<slug>; left out in a build's "
                             "worktree, the round of the open build on the branch "
                             "checked out there")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the same as data, not as lines")
    parser.add_argument("--schema", metavar="KIND",
                        help="print the empty data block of this kind of report, "
                             f"{', '.join(next_step.SCHEMAS[:-1])}, or with "
                             f"{next_step.ANSWER} of a prepared answer")


def _next(args, out) -> int:
    from . import next_step

    if args.schema is not None:
        out.write(next_step.schema(args.schema))
        return codes.OK
    name = args.round
    if name is None:
        from . import by_branch

        name = by_branch.find(os.getcwd(), verb="next").round
    found = next_step.read(name)
    started = _start_landers(found)
    if args.as_json:
        out.write(next_step.as_json({**found, "landers_started": started} if started
                                    else found))
        return codes.OK
    out.write(next_step.as_text(found))
    for repo in started:
        print(f"lander: started for {repo}, since a member waits and none ran", file=out)
    return codes.OK


def _start_landers(found: dict) -> list[str]:
    """Start a lander for each repo a group of `found` names a queued member in, where
    none runs; the repos started for."""
    from . import lander

    repos = {group["queue"]["repo"] for group in found.get("groups") or ()
             if group.get("queue") is not None}
    return sorted(repo for repo in repos if lander.ensure(repo) is not None)


# -- the queue and its lander ------------------------------------------------------------

def _declare_queue(verbs) -> None:
    said = ("Show each queue project's queue: whether its lander runs, a pause and its "
            "reason, its running batches, stack cap and CI readings, the members in the "
            "queue in the order they are taken with each one's level, kind and rank, the "
            "builds out of it still urgent or ahead of the plain level, and the "
            "target's last full run. Where a "
            "member waits and no lander runs, start one and say so. With --resume, lift "
            "a pause. Under each queue, how many of the repo's builds aren't completed, "
            "started or not, and in how many rounds; the started ones by step (building, "
            "being fixed, in checks, waiting to land, quiet); and how many are new, "
            "landed and dropped since a time, with whose the builds started since are. "
            "It exits 1 when those don't add up. They are read from every round's log, "
            "never from git or GitHub.")
    parser = verbs.add_parser("queue", help=said, description=said)
    parser.add_argument("--repo", metavar="KEY",
                        help="the queue project; left out, every project whose land is "
                             "queue")
    parser.add_argument("--resume", action="store_true",
                        help="lift the repo's pause, once what paused it is dealt with")
    parser.add_argument("--drop-undelivered", action="store_true",
                        help="resolve every listed undelivered notice as dropped, without "
                             "deleting the queue log")
    parser.add_argument("--since", metavar="WHEN",
                        help="count the builds new, landed and dropped after WHEN: an "
                             "ISO time, UTC when it names no zone, or a length back from "
                             "now, as 90m, 6h or 2d (default 6h)")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the figures and each queue's critical hold, "
                             "members and builds out of it with their levels, as data, "
                             "and start no lander")
    _writes(parser)


def _queue(args, out) -> int:
    import json
    import time

    from . import build_count, lander, pass_record, queue_file, queue_view, telling
    from . import settings as own

    settings = own.load()
    repos = [args.repo] if args.repo else lander.queue_repos(settings)
    if args.resume and args.drop_undelivered:
        raise BadArgument("--resume and --drop-undelivered each change the queue",
                          "give one of them")
    if args.as_json and (args.resume or args.drop_undelivered):
        raise BadArgument("--json only reads the queue, and --resume and "
                          "--drop-undelivered change it",
                          "run the change without --json, then --json alone")
    now = build_count.utc_now()
    since = build_count.since_of(args.since, now)
    if args.as_json:
        logs = build_count.read(settings) if repos else build_count.Logs((), (), ())
        level_of = build_count.level_of(logs)
        queues = [queue_file.read(repo) for repo in repos]
        found = [build_count.count(logs, repo, members=[one.key for one in queue.queued()],
                                   since=since, now=now)
                 for repo, queue in zip(repos, queues, strict=True)]
        said = build_count.as_json(found, now)
        now_s = time.time()
        for shown, queue in zip(said["repos"], queues, strict=True):
            shown.update(queue_view.data(queue, now_s, level_of=level_of))
        out.write(json.dumps(said, indent=2) + "\n")
        return codes.OK if all(one.adds_up for one in found) else codes.ERROR
    # Read once for every repo shown; a failure is said after the queues' own lines.
    logs, failed = None, None
    if repos:
        try:
            logs = build_count.read(settings)
        except RoundsError as exc:
            failed = exc
    if args.resume:
        if len(repos) != 1:
            raise BadArgument("--resume lifts one repo's pause, and none is named",
                              "moxi rounds queue --repo KEY --resume")
        queue = queue_file.read(repos[0])
        if queue.paused is None:
            raise BadArgument(f"{repos[0]}'s queue is not paused",
                              f"moxi rounds queue --repo {repos[0]}")
        queue_file.append(repos[0], {"event": queue_file.RESUMED, "by": _actor(args),
                                     "was": queue.paused})
        print(f"resumed {repos[0]}'s queue, paused for: {queue.paused}", file=out)
    if not repos:
        print("no project lands through a queue: set land = \"queue\" in its table",
              file=out)
    adds_up = True
    for repo in repos:
        if args.drop_undelivered:
            actor = _actor(args)
            queue = queue_file.read(repo)
            old = telling.unresolved(queue)
            for one in old:
                queue_file.append(repo, {
                    "event": queue_file.TOLD, "key": one.get("key"), "to": one.get("to"),
                    "about": one.get("about"), "text": one.get("text"),
                    "delivery": telling.DROPPED, "by": actor,
                })
            if old:
                print(f"dropped {len(old)} undelivered notice(s) from {repo}", file=out)
        started = lander.ensure(repo)
        queue = queue_file.read(repo)
        for line in queue_view.lines(queue, lander_runs=started is not None
                                     or lander.held(repo),
                                     started=None if started is None else started.how,
                                     now_s=time.time(),
                                     batches_at_once=own.build_setting(
                                         settings, repo, "batches_at_once"),
                                     level_of=build_count.level_of(logs),
                                     passes=pass_record.read(
                                         pass_record.lander_loop(repo))):
            print(line, file=out)
        if logs is None:
            continue
        found = build_count.count(logs, repo, members=[one.key for one in queue.queued()],
                                  since=since, now=now)
        for line in queue_view.count_lines(found):
            print(line, file=out)
        adds_up = adds_up and found.adds_up
    if failed is not None:
        raise failed
    return codes.OK if adds_up else codes.ERROR


def _declare_line(verbs) -> None:
    from . import write

    said = ("Raise a waiting check ticket above its peers in the machine's check line "
            "(--first; a running check is not changed), or run a command of your own in "
            "one place of the line (--hold).")
    parser = verbs.add_parser("line", help=said, description=said)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--first", action="store_true",
                        help="raise the ticket's priority above the other waiting checks "
                             "among tickets of its own level and rank")
    action.add_argument("--hold", metavar="REPO",
                        help="wait in line for one place, run the COMMAND after -- in it, in "
                             "this folder, and exit with its exit code. It is bounded by the "
                             "check's timeout_s of REPO, a project's key, and starts by "
                             "memory, whatever the load. Inside a place of the line it runs "
                             "at once")
    parser.add_argument(write.ROUND, metavar="ROUND", nargs="?",
                        help="with --first: the round naming the ticket")
    parser.add_argument("stage", metavar="STAGE", nargs="?",
                        help="with --first: the stage naming the ticket")
    parser.add_argument("--name",
                        help="with --hold: what the command is called in the line; the "
                             "memory it reached is kept under this name")
    parser.add_argument("--workers", metavar="N", type=int,
                        help="with --hold: how many test workers the command uses (1 when "
                             "left out)")
    parser.add_argument("--wait-s", metavar="S", type=float, dest="wait_s",
                        help="with --hold: give up after S seconds in line, with nothing "
                             "run and exit code 3")
    _writes(parser)


def _hold(args) -> int:
    """`line --hold`: run the command after `--` in one place of the check line."""
    from . import checking, write

    usage = "moxi rounds line --hold REPO --name NAME -- COMMAND..."
    if getattr(args, write.ROUND) is not None:
        raise BadArgument("--hold names no round and no stage; its command goes after --",
                          usage)
    if args.actor is not None:
        raise BadArgument("--hold records nothing in a round, so --as has nothing to say",
                          f"name the command with --name: {usage}")
    if args.name is None or not args.name.strip():
        raise BadArgument("--hold needs a name for its command", usage)
    if not args.command:
        raise BadArgument("--hold has no command to run", usage)
    if args.workers is not None and args.workers < 1:
        raise BadArgument(f"{args.workers} is no number of workers", "give 1 or more")
    if args.wait_s is not None and not args.wait_s >= 0:
        raise BadArgument(f"{args.wait_s!r} is no time to wait",
                          "give a number of seconds, 0 or more")
    return checking.hold(args.hold, args.name, args.command,
                         workers=1 if args.workers is None else args.workers,
                         wait_s=args.wait_s,
                         say=lambda line: print(line, file=sys.stderr, flush=True))


def _line(args, out) -> int:
    from . import check_line, checking, write

    if args.hold is not None:
        return _hold(args)
    usage = "moxi rounds line --first ROUND STAGE"
    if args.stage is None:
        raise BadArgument("--first needs the round and the stage of the ticket", usage)
    for flag, given in (("--name", args.name), ("--workers", args.workers),
                        ("--wait-s", args.wait_s), ("a command after --", args.command)):
        if given is not None:
            raise BadArgument(f"{flag} goes with --hold", usage)
    actor = _actor(args)
    round_name = getattr(args, write.ROUND)
    try:
        raised = check_line.prioritize(checking.lock_file(), round_name, args.stage, by=actor)
    except ValueError as exc:
        raise BadArgument(str(exc), "wait until that check has a live ticket") from None
    if isinstance(raised, check_line.Held):
        print(f"raised {round_name} {args.stage}, which holds place {raised.k}: its next "
              f"ticket takes priority {raised.record['priority']} (by {actor})", file=out)
        return codes.OK
    print(f"prioritized {round_name} {args.stage} in the check line at priority "
          f"{raised.fields['priority']} (by {actor})", file=out)
    return codes.OK


def _declare_land(verbs) -> None:
    said = ("Run a queue project's lander, the one process that builds its queued "
            "builds into candidates, reads their CI and lands them. finish, next and "
            "queue start it; it exits at once when another holds the repo's lock, and "
            "by itself once nothing waits.")
    parser = verbs.add_parser("land", help=said, description=said)
    parser.add_argument("--repo", metavar="KEY", required=True,
                        help="the queue project whose lander this is")


def _land(args, out) -> int:
    from . import batching, lander, throughput

    def say(line: str) -> None:
        print(line, file=out, flush=True)

    watcher = throughput.Watcher(args.repo, say=say)

    def step(repo: str) -> batching.Outcome:
        outcome = batching.step(repo, say=say)
        watcher.tell_if_due()
        return outcome

    lander.run(args.repo, say=say, step=step,
               teller=batching.pass_telling(args.repo, say=say))
    return codes.OK


def _declare_quiet(verbs) -> None:
    from . import quiet

    said = ("Run a command only while no gated rounds process (check holding its slot, "
            "finish, verdict or lander pass) is at work. Waits up to --patience-minutes "
            "without holding new work back, then writes pending.json, confirms no live "
            "ticket stands, and runs the command; exits 75 at --give-up-minutes.")
    parser = verbs.add_parser("quiet", help=said, description=said)
    parser.add_argument("--patience-minutes", type=float,
                        default=quiet.DEFAULT_PATIENCE_MINUTES, metavar="N",
                        help="minutes to wait for live tickets before writing pending.json "
                             f"to hold new gated work back (default "
                             f"{quiet.DEFAULT_PATIENCE_MINUTES:g})")
    parser.add_argument("--give-up-minutes", type=float,
                        default=quiet.DEFAULT_GIVE_UP_MINUTES, metavar="N",
                        help="minutes to wait before removing pending.json and exiting 75 "
                             f"without running the command (default "
                             f"{quiet.DEFAULT_GIVE_UP_MINUTES:g})")
    parser.add_argument("command", nargs=argparse.REMAINDER, metavar="COMMAND",
                        help="the command and its arguments, after --")


def _quiet(args, out) -> int:
    from . import quiet

    command = list(args.command or ())
    if command[:1] == ["--"]:
        command = command[1:]
    return quiet.run(command, patience_minutes=args.patience_minutes,
                     give_up_minutes=args.give_up_minutes)


# -- ci ----------------------------------------------------------------------------------

def _declare_ci(verbs) -> None:
    said = ("Look at a project's CI: where its repo is and as whom gh is signed in there, "
            "its workflow files and what each runs for, the checks GitHub requires for "
            "the branch a build lands on or why they can't be known, and what a build "
            "would wait for. It only reads, through gh on github.com, and writes nothing.")
    parser = verbs.add_parser("ci", help=said, description=said)
    parser.add_argument("key", metavar="KEY", help="the project, by its key")


def _ci(args, out) -> int:
    from . import ci_look
    from . import settings as own

    return ci_look.run(args.key, settings=own.load(),
                       say=lambda line: print(line, file=out, flush=True))


# -- throughput --------------------------------------------------------------------------

def _declare_throughput(verbs) -> None:
    said = ("Show a queue project's build throughput, worked out each time from its "
            "queue's records, its rounds' logs and its CI runs' job times: per UTC day "
            "and over the last 7 days against the 7 before, the stages landed, "
            "check-to-land time, the batch red rate and each red's cause, runner wait "
            "and CI run length; the last 24 hours against the 7 days before, with the "
            "standing rulings and landings of the 48 hours before a figure that "
            "worsened; and the expected effects of the rounds landed in the last 14 "
            "days. Run times are read from GitHub once and kept in a cache.")
    parser = verbs.add_parser("throughput", help=said, description=said)
    parser.add_argument("--repo", metavar="KEY",
                        help="the queue project; left out, every project whose land is "
                             "queue")
    parser.add_argument("--days", type=int, default=None, metavar="N",
                        help="how many UTC days to print a row for (default 14)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--round", dest="round_name", metavar="ROUND",
                       help="in place of the table, the round's expected effects: the "
                            "7 days before its newest landing against the 7 after")
    group.add_argument("--since", metavar="WHEN",
                       help="in place of the table, every figure the 7 days before WHEN "
                            "against the 7 days after; WHEN is an ISO time, UTC when it "
                            "names no zone, or a standing ruling's id S<n>")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the figures as data, not as lines")


def _throughput(args, out) -> int:
    import json

    from . import lander, throughput
    from . import settings as own

    settings = own.load()
    queue_repos = lander.queue_repos(settings)
    if args.repo is not None and args.repo not in queue_repos:
        raise BadArgument(f"{args.repo} does not land through a queue: its figures come "
                          "from the queue's records",
                          "name a project whose land is queue, or leave --repo out")
    if args.days is not None and args.days < 1:
        raise BadArgument(f"--days {args.days} is not a number of days",
                          "give --days 1 or more")
    days = throughput.DAYS if args.days is None else args.days
    now = throughput.utc_now()
    err = sys.stderr if args.as_json else out

    def reading(count: int) -> None:
        print(f"reading {count} CI runs from GitHub, once", file=err, flush=True)

    if args.round_name is not None:
        return _throughput_round(args, out, settings, queue_repos, now, reading)
    repos = [args.repo] if args.repo else queue_repos
    if not repos:
        print("no project lands through a queue: set land = \"queue\" in its table",
              file=out)
        return codes.OK
    if args.since is not None:
        at = throughput.since_of(args.since)
        if at is None:
            resolved = []
            for repo in repos:
                try:
                    resolved.append((repo, throughput.ruling_at(repo, args.since,
                                                                 settings)))
                except BadArgument:
                    if args.repo is not None:
                        raise
            if not resolved:
                raise BadArgument(f"no queue project has standing ruling {args.since}",  # noqa: MX7 -- echoes a standing ruling id
                                  "give an ISO time, or name the ruling's project with "
                                  "--repo KEY")
        else:
            resolved = [(repo, at) for repo in repos]
        found = []
        for repo, at in resolved:
            records = throughput.load(repo, now=now, since=at - throughput.WEEK,
                                      settings=settings, on_reading=reading)
            label = f"since {args.since}" + (f" ({at:%Y-%m-%d %H:%M} UTC)"  # noqa: MX7 -- throughput windows are UTC
                                             if throughput.STANDING.fullmatch(args.since)
                                             else "")
            found.append((repo, records, throughput.effects(
                records, label, at, [(one, None) for one in throughput.METRICS])))
        if args.as_json:
            out.write(json.dumps({"repos": [
                {"repo": repo, "effects": [throughput.effect_json(one) for one in each],
                 "not_read": records.timings.unread} for repo, records, each in found]},
                indent=2) + "\n")
            return codes.OK
        for repo, records, each in found:
            print(f"{repo}: the 7 days before against the 7 days after", file=out)
            for line in throughput.as_words(each):
                print(f"  {line}", file=out)
            unread = throughput.unread_line(records)
            if unread:
                print(unread, file=out)
        return codes.OK
    reports = []
    for repo in repos:
        records = throughput.load(repo, now=now, since=throughput.since_for(now, days),
                                  settings=settings, on_reading=reading)
        reports.append(throughput.report(records, settings, days=days))
    if args.as_json:
        out.write(json.dumps({"repos": [throughput.as_json(one) for one in reports]},
                             indent=2) + "\n")
        return codes.OK
    for index, one in enumerate(reports):
        if index:
            print(file=out)
        for line in throughput.as_text(one):
            print(line, file=out)
    return codes.OK


def _throughput_round(args, out, settings, queue_repos, now, reading) -> int:
    """`throughput --round`: the round's expected effects."""
    import json

    from . import folders, throughput, write

    name = args.round_name
    folders.split(name)
    rows = throughput.expected_of(name, settings)
    if not rows:
        raise BadArgument(f"{name}'s design names no expected effect",
                          "give its design's data block an [[expect]] row with metric "
                          "and way")
    landed = throughput.round_landing(
        name, [args.repo] if args.repo else queue_repos)
    if landed is None:
        raise BadArgument(f"{name} has no stage landed through a queue project's queue",
                          "its expected effects are checked once a stage of it lands "
                          "through a queue: moxi rounds finish")
    repo, at = landed
    records = throughput.load(repo, now=now, since=at - throughput.WEEK, settings=settings,
                              on_reading=reading)
    found = throughput.effects(records, name, at, rows)
    if args.as_json:
        out.write(json.dumps({"repo": repo, write.ROUND: name,
                              "effects": [throughput.effect_json(one) for one in found],
                              "not_read": records.timings.unread}, indent=2) + "\n")
        return codes.OK
    for line in throughput.as_words(found):
        print(line, file=out)
    unread = throughput.unread_line(records)
    if unread:
        print(unread, file=out)
    return codes.OK


# -- serve -------------------------------------------------------------------------------

def _declare_serve(verbs) -> None:
    said = ("The far side of a lane: run by another machine over ssh, not by hand. It "
            "reads one request on stdin, takes a place of this machine's check lock, "
            "takes the build's commit and brought private files, runs the check in a "
            "tree of its own and sends its output and result on stdout, in frames. With "
            "--probe it answers the doctor's round trip instead.")
    parser = verbs.add_parser("serve", help=said, description=said)
    parser.add_argument("--probe", action="store_true",
                        help="answer the doctor's probe: the payload as read, whether "
                             "stdin's end was seen, this machine's name, memory and "
                             "check lock, and each preflight line's result")


def _serve(args, out) -> int:
    from . import serving

    return serving.main(probe_only=args.probe)


# -- build -------------------------------------------------------------------------------

def _declare_build(verbs) -> None:
    said = ("Send a stage's build that is placed in the cloud to a Claude cloud session: "
            "its start commit is pushed to the build's cloud branch, the project's "
            "cloud_build.start task is started with the build's brief, and the send is "
            "recorded. With --wait it reads the round's log and the branch again every "
            "90 s until a report is at the branch's tip or the build ends. A gate that "
            "fails places the build here and exits 3; a session that gave no report in "
            "cloud_build.wait_s, or a branch that holds anything else, places it here "
            "and exits 1; a refusal that may pass exits 75, and running it again joins "
            "what is going. With --take-in it takes in a report that came after the "
            "command ended, refused unless the worktree is still clean at the build's "
            "base.")
    parser = verbs.add_parser("build", help=said, description=said)
    parser.add_argument("target", metavar="ROUND", help="the round, <project>/<slug>")
    parser.add_argument("stage", metavar="STAGE", help="the stage, B<n>")
    parser.add_argument("--cloud", action="store_true",
                        help="send the build to a cloud session (the only form)")
    parser.add_argument("--wait", action="store_true",
                        help="wait for the session, reading again every 90 s")
    parser.add_argument("--take-in", dest="take_in", action="store_true",
                        help="take in a report that came late, and nothing else")
    _writes(parser)


def _build(args, out) -> int:
    from . import cloud_build

    if not args.cloud:
        raise BadArgument("build sends a build to a cloud session only",
                          f"moxi rounds build {args.target} {args.stage} --cloud")
    def say(line: str) -> None:
        print(line, file=out, flush=True)

    if args.take_in:
        if args.wait:
            raise BadArgument("--take-in takes a report in and waits for nothing",
                              f"moxi rounds build {args.target} {args.stage} --cloud "
                              "--take-in")
        cloud_build.take_in(args.target, args.stage, by=_actor(args), say=say)
        return codes.OK
    cloud_build.send(args.target, args.stage, by=_actor(args), wait=args.wait, say=say)
    return codes.OK


# -- place -------------------------------------------------------------------------------

def _declare_place(verbs) -> None:
    said = ("Say where a stage's build would be placed now, here on this computer or in a "
            "Claude cloud session, and why: the first thing that keeps it here, read from "
            "the stage, its project's cloud_build settings and, where cloud_build."
            "week_stop is above 0, the week usage reads of cloud_build.account. What "
            "reads the brief is not known until its brief is given. Nothing is written "
            "to the round; where the week is read, usage's own store of readings is "
            "opened as at any read of it, and no account's reading is refreshed. A "
            "queued build is placed by its mark, before it. With --here or --cloud, "
            "record a new placing of a build whose step is not marked for the queue and "
            "that no claim holds: --here places it here and marks it to build here, "
            "--cloud takes that mark off and places it as its mark would, taking a cloud "
            "place where one is free and the week allows it. With --cloud-open and a "
            "project in place of the round, open the project's cloud to its builds "
            "again after a cloud build's report named a connector.")
    parser = verbs.add_parser("place", help=said, description=said)
    parser.add_argument("target", metavar="ROUND",
                        help="the round, <project>/<slug>; with --cloud-open, the project")
    parser.add_argument("stage", metavar="STAGE", nargs="?", help="the stage, B<n>")
    moved = parser.add_mutually_exclusive_group()
    moved.add_argument("--here", action="store_true",
                       help="place the build here and mark it to build here")
    moved.add_argument("--cloud", action="store_true",
                       help="take the mark to build here off and place the build again, "
                            "in a cloud session where it fits and a place is free")
    moved.add_argument("--cloud-open", dest="cloud_open", action="store_true",
                       help="open the project's cloud to its builds again")
    parser.add_argument("--record", metavar="PTR",
                        help="with --here or --cloud: the pointer to why it is placed so")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the answer as data, not as lines")
    _writes(parser)


def _place(args, out) -> int:
    import json

    from . import build_place

    if args.cloud_open:
        if args.stage is not None or "/" in args.target:
            raise BadArgument("--cloud-open names a project, not a round's stage",
                              "moxi rounds place PROJECT --cloud-open --record PTR")
        if not args.record:
            raise BadArgument("--cloud-open needs --record PTR",
                              f"moxi rounds place {args.target} --cloud-open --record PTR")
        found = build_place.open_cloud(args.target, record=args.record)
        print(f"{args.target}: its cloud takes builds again" if found is not None
              else f"{args.target}: its cloud was open to builds already", file=out)
        if found is not None:
            print(f"it was shut for: {found['why']}", file=out)
        return codes.OK
    if args.stage is None:
        raise BadArgument("place names a round's stage",
                          f"moxi rounds place {args.target} B<n>")
    if args.here or args.cloud:
        flag = "--here" if args.here else "--cloud"
        if not args.record:
            raise BadArgument(f"{flag} needs --record PTR",
                              f"moxi rounds place {args.target} {args.stage} {flag} "
                              "--record PTR")
        moved = build_place.move(args.target, args.stage, here=args.here,
                                 record=args.record, by=_actor(args))
        if args.as_json:
            print(json.dumps({**moved, "recorded": True}, indent=2), file=out)
        else:
            where = ("in a cloud session" if moved["place"] == build_place.CLOUD
                     else "here, on this computer")
            print(f"{moved['round']} {moved['stage']}: placed {where}", file=out)
            print(f"why: {moved['why']}", file=out)
        return codes.OK
    if args.record:
        raise BadArgument("--record goes with --here or --cloud",
                          f"moxi rounds place {args.target} {args.stage} --here "
                          "--record PTR, or leave --record out")
    found = build_place.of_stage(args.target, args.stage)
    if args.as_json:
        print(json.dumps(found.as_dict(), indent=2), file=out)
    else:
        for line in found.lines():
            print(line, file=out)
    return codes.OK


# -- show --------------------------------------------------------------------------------

def _declare_show(verbs) -> None:
    said = ("Show one round: what it is for, its status, its flow and the steps "
            "recorded for it, the step it is at and what its close waits for, its "
            "design, its stages and builds with their checks, verdicts, findings, "
            "waiting items and decisions, the round's open put-off work, "
            "each open build's level and what the merge "
            "queue and the launcher's queue hold of it, its questions by state, its "
            "rulings, its history and, once it has "
            "ended, its numbers; to a person, with no launch stamp, each open build's "
            "usual usage too. Wakes the look that follows a go. A project's rounds are listed "
            "with list.")
    parser = verbs.add_parser("show", help=said, description=said)
    parser.add_argument("round", metavar="ROUND", help="the round, <project>/<slug>")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the round as data, not as lines")


def _show(args, out) -> int:
    import json

    from . import showing, standing

    found = showing.show(args.round, reads_core=True, reads_queues=True)
    lines = standing.of(found.state, found.name, found.round_dir, settings=found.settings)
    if args.as_json and lines:
        out.write(json.dumps({**showing.data(found), "go_standing": lines},
                             indent=2, ensure_ascii=False) + "\n")
    else:
        out.write(showing.as_json(found) if args.as_json else showing.as_text(found))
        out.writelines(f"{line}\n" for line in lines)
    if not args.as_json and found.state is not None:
        from . import build_usage

        out.writelines(f"{line}\n" for line in build_usage.show_lines(
            found.name, found.state.history))
    return codes.OK


# -- list --------------------------------------------------------------------------------

def _declare_list(verbs) -> None:
    said = ("List rounds, or what waits on the operator. With no option: the open "
            "rounds of every project, or of the one named, each with its flow, the "
            "step it is at and how many questions it has open and parked; with "
            "--closed, the rounds that have ended; with --ideas, the ideas, which are "
            "in neither. With --waiting: what waits on you "
            "first, the open questions with the rulings made since each was asked, the "
            "decisions put to you, the jobs and put-off work that needs an answer; "
            "then agents' work, the questions you "
            "answered that are to be worded, the owed fixes, the misfiled waiting "
            "items, the decisions not put to you, the parked questions and the builds "
            "to look at; with --summary, one line that counts what waits on you. "
            "With --numbers: the numbers of the "
            "closed rounds, summed. With --questions: the questions of one round or "
            "one project written out, the open ones and then the parked ones; a "
            "round's in two views, its docket and its ratification. With --tags: the "
            "tags in use in every project, or the one named, each with how many "
            "rulings and questions carry it. Nothing is recorded.")
    parser = verbs.add_parser("list", help=said, description=said)
    parser.add_argument("name", metavar="ROUND|PROJECT", nargs="?",
                        help="a project's key, to keep the listing to that project; "
                             "with --questions, the project or the round, "
                             "<project>/<slug>, whose questions are listed")
    parser.add_argument("--waiting", action="store_true",
                        help="list what waits on the operator")
    parser.add_argument("--summary", action="store_true",
                        help="with --waiting, print one line that counts what waits on "
                             "you, by kind and by project, and nothing else")
    parser.add_argument("--closed", action="store_true",
                        help="list the rounds that have ended, not the open ones")
    parser.add_argument("--ideas", action="store_true",
                        help="list the ideas: rounds written down and not started, "
                             "each with whose it is, the person's newest words, how far "
                             "it got and what's next; an idea is in neither the open "
                             "nor the ended listing")
    parser.add_argument("--lead", metavar="NAME",
                        help="keep the rounds listing to the rounds NAME leads, their own "
                             "lead or else their project's, any @scope left off")
    parser.add_argument("--numbers", action="store_true",
                        help="sum the numbers of the closed rounds: passes, folds, "
                             "time in each step, findings, questions, decisions, "
                             "skips and the rest")
    parser.add_argument("--questions", action="store_true",
                        help="list the questions of the round or the project")
    parser.add_argument("--tags", action="store_true",
                        help="list the tags in use in every project, or in the one "
                             "named: each with how many rulings, standing or not, and "
                             "questions carry it")
    parser.add_argument("--view", metavar="docket|ratify", choices=("docket", "ratify"),
                        help="with --questions, for a round, which of its questions: "
                             "docket, every open one and after them the parked ones; "
                             "ratify, the decisions of its finished builds; both "
                             "when left out; a project's questions have no view")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the same rows as data")
    parser.add_argument("--out", metavar="DIR",
                        help="with --questions, write both forms into this folder, as "
                             "questions.md and questions.json, and print the two paths")


def _list(args, out) -> int:
    from . import listing

    kinds = [flag for flag, given in (("--waiting", args.waiting),
                                      ("--closed", args.closed),
                                      ("--ideas", args.ideas),
                                      ("--numbers", args.numbers),
                                      ("--questions", args.questions),
                                      ("--tags", args.tags)) if given]
    if len(kinds) > 1:
        raise BadArgument(f"{' and '.join(kinds)} are each a listing of their own",
                          "give one of them")
    if args.summary and not args.waiting:
        raise BadArgument("--summary counts what waits on you",
                          "add --waiting, or leave --summary out")
    if args.lead is not None and (args.waiting or args.numbers or args.questions
                                  or args.tags):
        raise BadArgument("--lead keeps the rounds listing to a lead's rounds",
                          "list the open or --closed rounds with it, or leave it out")
    if args.questions:
        return _list_questions(args, out)
    for flag, given in (("--view", args.view), ("--out", args.out)):
        if given is not None:
            raise BadArgument(f"{flag} is for the questions of one round or one "
                              "project", f"add --questions, or leave {flag} out")
    if args.tags:
        from . import searching

        found = searching.tag_listing(args.name)
        out.write(listing.as_json(found) if args.as_json
                  else searching.tag_listing_as_text(found))
        return codes.OK
    if args.summary:
        # Counts only: no build is listed, so git is not read.
        found = listing.summary(listing.waiting(args.name, read_git=False))
        as_text = listing.summary_as_text
    elif args.waiting:
        found = listing.waiting(args.name)
        as_text = listing.waiting_as_text
    elif args.numbers:
        found = listing.numbers(args.name)
        as_text = listing.numbers_as_text
    else:
        found = listing.rounds(args.name, ended=args.closed, ideas=args.ideas)
        if args.lead is not None:
            found = listing.led_by(found, args.lead)
        as_text = listing.rounds_as_text
    out.write(listing.as_json(found) if args.as_json else as_text(found))
    if as_text is listing.rounds_as_text and not (args.closed or args.ideas
                                                   or args.as_json):
        from . import small_fixes

        for one in small_fixes.due_unmade(args.name):
            print(one.line, file=out)
    return codes.OK


def _list_questions(args, out) -> int:
    """`list --questions`: the questions of one round or one project, written out."""
    from . import export

    found = export.questions_of(args.name, view=args.view)
    if args.out is not None:
        for path in export.write(found, args.out):
            print(path, file=out)
    else:
        out.write(export.as_json(found) if args.as_json else export.as_markdown(found))
    return codes.OK


# -- search and find ---------------------------------------------------------------------

def _declare_find(verbs) -> None:
    said = ("Find ideas, open rounds, ended rounds, put-off items, waiting small fixes "
            "and open questions together, in all projects or one. Matches any of the "
            "words, best first, at most eight rows and a count, each with where it "
            "stands. Reads rounds' index and writes no log.")
    parser = verbs.add_parser("find", help=said, description=said)
    parser.add_argument("words", metavar="WORDS", nargs="*",
                        help="words to find across names, descriptions, notes, "
                             "questions and rulings; left out, lists the newest ideas")
    parser.add_argument("--project", metavar="KEY",
                        help="keep the look to one project, by its key")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the matches as data")


def _find(args, out) -> int:
    from . import finding

    found = finding.find(args.words, project=args.project)
    out.write(finding.as_json(found) if args.as_json else finding.as_text(found))
    return codes.OK


def _declare_search(verbs) -> None:
    said = ("rulings only: find the rulings of substance of a project, in its register "
            "and every round of it, open, closed or dropped, by words, by tags, or the "
            "ones with no tags. Each word starts a word of a ruling's sentence, its "
            "tags or the sentence of the question it answers, case and accents folded, "
            "and a ruling matches when every word does; --tags matches a ruling "
            "carrying any of them, and given both, a ruling matching either is found. "
            "Only rulings that stand are found: a replaced one as the ruling that "
            "stands in its place, and one taken back not at all, unless --all. Hits "
            "are in log order, the register first, then the rounds by when they "
            "opened, and nothing is ranked. Nothing is recorded.")
    parser = verbs.add_parser("search", help=said, description=said)
    parser.add_argument("project", metavar="PROJECT", help="the project's key")
    parser.add_argument("words", metavar="WORDS", nargs="*",
                        help="the words to find, each the start of a word of the ruling")
    parser.add_argument("--tags", metavar="LIST",
                        help="tags, separated by commas: a ruling carrying any is found")
    parser.add_argument("--untagged", action="store_true",
                        help="find every ruling of substance that stands with no tags")
    parser.add_argument("--all", dest="every", action="store_true",
                        help="find replaced and taken back rulings too, each with what "
                             "replaced or took it back")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the hits as data, with the operator's words, the "
                             "pointer, the time and the question of each")


def _search(args, out) -> int:
    from . import searching

    wanted = searching.query(args.words, args.tags, untagged=args.untagged)
    found = searching.search(args.project, wanted, every=args.every, full=args.as_json)
    out.write(searching.as_json(found) if args.as_json else searching.as_text(found))
    return codes.OK


# -- the command -------------------------------------------------------------------------

#: The function that declares each verb's arguments, in the order `--help` lists them.
_DECLARE: tuple[Callable, ...] = (
    _declare_open,
    _declare_idea,
    _declare_go,
    _declare_fold,
    _declare_verdict,
    _declare_commission,
    _declare_brief,
    _declare_build,
    _declare_claim,
    _declare_check,
    _declare_precheck,
    _declare_render,
    _declare_finish,
    _declare_hand_in,
    _declare_merge_target,
    _declare_ask,
    _declare_rule,
    _declare_switch,
    _declare_fix,
    _declare_later,
    _declare_installed,
    _declare_finished,
    _declare_mark,
    _declare_drop,
    _declare_drive,
    _declare_next,
    _declare_queue,
    _declare_line,
    _declare_land,
    _declare_quiet,
    _declare_ci,
    _declare_throughput,
    _declare_place,
    _declare_serve,
    _declare_show,
    _declare_list,
    _declare_find,
    _declare_search,
)

#: Each verb's name -> the function that runs it, as `fn(args, out) -> int`.
_VERBS: dict[str, Callable] = {
    # keep-sorted start
    "ask": _ask,
    "brief": _brief,
    "build": _build,
    "check": _check,
    "ci": _ci,
    "claim": _claim,
    "commission": _commission,
    "drive": _drive,
    "drop": _drop,
    "find": _find,
    "finish": _finish,
    "finished": _finished,
    "fix": _fix,
    "fold": _fold,
    "go": _go,
    "hand-in": _hand_in,
    "idea": _idea,
    "installed": _installed,
    "land": _land,
    "later": _later,
    "line": _line,
    "list": _list,
    "mark": _mark,
    "merge-target": _merge_target,
    "next": _next,
    "open": _open,
    "place": _place,
    "precheck": _precheck,
    "queue": _queue,
    "quiet": _quiet,
    "render": _render,
    "rule": _rule,
    "search": _search,
    "serve": _serve,
    "show": _show,
    "switch": _switch,
    "throughput": _throughput,
    "verdict": _verdict,
    # keep-sorted end
}


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog, description="Track a piece of work from design to landing: its "
                               "questions, rulings, builds and gates.")
    parser.set_defaults(prog=prog)
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    for declare in _DECLARE:
        declare(verbs)
    return parser


def _split_command(argv: Sequence[str]) -> tuple[list[str], list[str] | None]:
    """The words the parser reads, and the command `line` was given after its first `--`,
    which the parser never sees; None for no `--`, and for every other verb."""
    words = list(argv)
    if words[:1] != ["line"] or "--" not in words:
        return words, None
    at = words.index("--")
    return words[:at], words[at + 1:]


#: The verbs whose writes can make a step of the driver's ready: it drives each round
#: they wrote to once they exit 0.
_WAKES_DRIVER = frozenset({"drop", "hand-in", "rule", "verdict"})


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi rounds") -> int:
    parser = _parser(prog)
    words, command = _split_command(sys.argv[1:] if argv is None else argv)
    try:
        args = parser.parse_args(words)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    if args.verb == "commission":
        args.commission_argv = words
    if command is not None or not hasattr(args, "command"):
        # `line`'s command after `--`; a verb that parses its own (quiet) keeps it.
        args.command = command
    if args.verb is None:
        parser.print_usage(sys.stderr)
        print(f"{prog}: name a verb", file=sys.stderr)
        return codes.USAGE
    from . import needs, quiet, write

    try:
        if args.verb in {"find", "show"}:
            from . import go_look

            go_look.look()
        with write.watching() as writes, needs.reading():
            code = _VERBS[args.verb](args, sys.stdout)
        if args.verb == "go":
            from . import go_look

            go_look.look()
        _say_closed(writes, sys.stdout)
        if code == 0 and args.verb in _WAKES_DRIVER:
            from . import driving

            driving.after_writes(writes)
        from . import later_look

        later_look.after_command(writes)
        return code
    except quiet.Restarted as exc:
        # A gated verb started again on Windows as a child; exit with its code.
        return exc.code
    except Refused as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return exc.exit_code
    except RoundsError as exc:
        print(f"{prog} {args.verb}: {exc.reason}", file=sys.stderr)
        if exc.fix:
            print(f"  fix: {exc.fix}", file=sys.stderr)
        return exc.exit_code
    except ConfigError as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return exc.exit_code
    except UnfencedTest as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.ERROR

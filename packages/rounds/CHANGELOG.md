# Changelog

## Unreleased

- Name no builder whose session does not run. The self-start fills in a lead's name
  as a stage's builder only while a session of that name runs, and otherwise leaves
  the stage uncommissioned, reading "ready, nobody on it". A round with a go turns
  `start_when_ready` on for its own round where the setting stands as shipped; an
  `off` the person wrote is honoured and the go's answer says so.
- In a round with a go, write the builder's brief from the stage and the design when
  none was given ahead, with its files and its part of the design's prose, and mark
  the stage for the queue with no worker named, its commission recording the queue
  as its builder. A builder given ahead by name counts only while a session of that
  name runs, and then nothing is queued. Without comms, or where its read of a name
  raises, no name is filled in. The
  driver queues the design's check from a brief it writes, and a design job with the
  report after a check sent the design back, at most twice before the lead is told;
  both rows run also with the project's `drive` off and where `start_when_ready`
  was written off, a fold wakes them, and the sweep finds a round with a go. A
  `step.worker` mark whose job has ended, or that a claim, a fold or a verdict has
  taken up, no longer holds its step. The designer's brief ends with
  its fold, then giving each first stage its builder's brief ahead.

- Owned CI branches send the build's first-parent commits since its commission base
  plus eligible landed history. Each push or removal rechecks approval and uses the
  named GitHub login. Git confirms the destination and ref status, and every owned
  name stays available for cleanup under its original commission.

- `moxi rounds rule ROUND skip-ci-wait:B<n> --record PTR` records the person's own skip of
  the wait for a project's CI for one stage, taken back with `revoke:`. It covers that
  wait and nothing else: a skip of the check step doesn't cover it, and it skips no step
  and no pre-check. No gate reads it yet.
- Rounds can push a build to a branch of its own on its project's repo on GitHub, under
  the person's yes, and remove it at the build's end; no command uses it yet. The yes is
  one entry, `KEY=OWNER/NAME:VISIBILITY@LOGIN`, read again before every write: origin's
  addresses, GitHub's name and visibility for the repo, the push right and gh's account.
  A difference ends it and a failed read stops the write, each in its own words. Only the
  build's own commits, those a landed build had sent there by a push recorded as made,
  and the merges of such landings go out, to a branch `moxi/<branch>-<6 characters>`
  written down before it is made, under one address (git 2.46.0 or later), with no tags
  and no submodules. The removal works from the records alone, and one that fails is
  tried again by `drop --leftovers --refs --remove` where `sweep.armed` and
  `sweep.refs_armed` let it. Its records are `owned.branch` events, which no reader of the
  `ci` table meets.

- Retry a design job that ends before it produces a design. List late and stuck
  design work and ring the go's linked chat. Mail to agents starts when comms can
  report how it would deliver to each name before sending.

- Follow a go when the queue or notice timer ticks, a session starts, or you run
  `go` or `show`. Ask for a first job when a draft lane becomes available and show
  where the queue job stands while it has yet to claim the design. A held job is
  held by hand in the queue. The line gives the reason the queue recorded, when it
  recorded one, and `moxi launcher queue release JOB`. When no round follows a go,
  a session's start makes no folder and writes no file for the look.

- Show whether a design claim is live and when an unverified session last showed
  work. A quiet unverified claim expires after 30 minutes by default.

- `moxi rounds go` writes a design brief and asks the launcher queue for a worker.
  Use `--here` to claim the design in this session, or `--description` to start a new
  round. Design timing starts at the go for work that began as an idea.
- `moxi rounds open --broken use|data|landings --proof PTR` is taken in every project, on
  every flow with a level above it and on every flow with no design step, judged on the
  flow the round follows once its checklist marks have stepped it up: with the shipped
  flows `track`, `fix` and `small`, and no longer only where a project keeps its small
  fixes on a list. `full` refuses it, and so does `fix` with marks that step it up to
  `full`; the refusal names the flow to give. Every other refusal names the round's own
  flow, without `--checklist none` for a flow with a design step. An opening with a
  design step tells nobody and prints the `broken:` line alone.
- `moxi rounds mark ROUND --broken use|data|landings --proof PTR` marks an open round as
  a fix for something broken after its opening, with the new event `round.broken`.
  `show` and `list` read it as they read the mark from the opening. It is refused
  without `--proof`, on a flow that takes no mark, on a small-fix group's round, on a
  round opened with `--asked`, on a round marked already and on one that has ended. It
  sends no message and opens no way past the small fixes' list, which the opening and
  the commission decide as before. An older rounds reads a log with the event as before,
  without the mark.
- Identify pull-request jobs in `ci look` when their conditions read a bracketed event
  number, a workflow environment value, or a needed job output tied to pull requests.

- Report unknown required checks when GitHub returns a malformed branch protection
  checks list.

- Retry unfinished landed-run cancellations up to three attempts and report once if
  they are still unfinished.

- Cancel unfinished candidate runs after a landing even when the queue is empty or paused,
  if the project has enabled landed-run cancellation.

- A landed build's usage words stay on its open round's page once newer acts push it off
  the strip; its step's popover or sheet, a round's card (where a closed round opens) and
  the phone's recent builds give them as text, their longer form behind the section's
  button, by keyboard and by touch. An incomplete build's longer form says its total is at
  least its counted part. A repo whose openings can't be read keeps its range's words.
- A landed build on its round's page says how it held against the range of usage saved
  at its commission, in place of that range: `B2 landed: inside its usual range: about
  0.3 of the 100 points of acct-a's week, if it had all run there (usual: 0.1 to 0.5)`,
  or `above` or `below`, one part per account and never added, with no figures where an
  account's rate is not steady; a build whose runs weren't all counted reads `above its
  usual range` or `not known: at least ...`, its title saying it is a lower bound and how
  many runs weren't counted; a build with no saved guess gives its figure and `no guess
  was saved`; and `cloud checks not counted` ends the words where rounds sent one. The
  same words show on the strip card's hover. Only for the landed builds among the builds
  last acted on, with usage installed, in the page's route alone (`landed_usage`), never
  in usage's own size; usage's openings of a repo are read once for its open and landed
  builds together.
- Ideas: `moxi rounds idea` writes an idea down at its first mention, as a round that is
  open and not started, with the person's words, which are required; `list --ideas`
  lists the ideas, which are in neither the open nor the ended listing; `show` prints an
  idea's entry and `next` names its go. `moxi rounds go` records the person's go as a
  ruling and `round.started`, takes the gates the idea left out (`--checklist`,
  `--broken` with `--proof`), puts nobody on it and says so; a second go writes nothing.
  `drop --said` drops an idea with the person's words. Every other write on an idea is
  refused, naming the go. The words never need a pointer: one is found or minted. The
  index's rows are made again (`index.DERIVED`). After the update, restart a server
  that keeps running, such as the connector or the ui shell, and update rounds on every
  other machine: until then they show an idea as an open round at its design step.
- `moxi rounds ci KEY` waits for a job whose condition reads a job that calls another
  workflow, directly or through the jobs it needs; names as skipped with a skipped job only
  the jobs with no condition of their own, and never one that needs a job meant for a pull
  request; holds a job that reads `github.*` or `github[*]`; reads a `}}` in single quotes
  as text inside a `${{ }}`; and says a filter pattern Python can't read, such as `[z-a]`,
  is not known, as is a branch whose protection is anything but missing, null or an
  object.

- `moxi rounds ci KEY` names each job that a skip would hold, since what decides it reads
  a field of the run's event that a build may write: its commits' messages and authors, a
  pull request's title, description, labels or draft state, whether the push was forced,
  any other field outside a short list of the repo, branches, commits, number, who started
  the run and how, and a read it can't tell apart (`toJSON(github.event)`). It reads the
  job's `if:`, each job that `if:` reads with every job that one needs, and the file's
  top-level `env`, in any letter case, and such a job is never excused. The look also says
  that what a step looks up by itself and a `vars` value are not compared.
- `moxi rounds ci KEY` looks at a project's CI on GitHub and says what it found: the
  repo and its visibility, the account gh is signed in as, each workflow file and what it
  runs for, the checks GitHub requires for the branch a build lands on (by branch
  protection and rulesets, none, or why they can't be known), what a build would wait
  for, the jobs whose own condition may skip them and the jobs that need them, and where a build would be held for
  ever. It reads through gh on github.com alone and writes nothing. A project on another
  host is named with it.
- `moxi doctor rounds`'s `ci <repo>` row warns when the repo's `ci.status` command
  names the fields it prints with `--json` and `attempt` is not among them, naming the
  word to add: the lander tells a run repeated by hand by its attempt. The built-in
  command prints it; a command that names no `--json` fields is not read for it.
- A gating job the lander cancelled itself before it gave a verdict never counts as
  green, whether the run's attempt is known or not: a batch's read that would be green
  only with that job left out stays cancelled, so the batch reruns it, waits or goes
  red, and doesn't land. A red job beside it still reads red, as before.
- A commission of a small fixes' group's round holds the project's lock as well as the
  round's, as a claim of fixes does, so a claim of one of its fixes comes wholly before
  or after it and no fix is left with two groups' builders. A dropped group's stage
  commissioned again once every fix it held is in another group is refused, with
  nothing to build. A round that is no group's takes the locks it took before.
- The rounds page's Last acted on cards keep their state word on the dots' line at
  every width, its first line level with the dots, and a state of two words wraps
  between them. Where a word can't fit beside a card's rail, every card of that row
  puts its state on a line of its own under its rail, so no word breaks inside itself
  and a row's rails and words each stand at one height.
- Where a project sets no `render.command`, a build's reviewer opens its changed pages in
  a browser and lists each in the build report as a `[[look]]` (`page`, `saw`): `moxi
  rounds verdict` refuses a publishable build report with none while a look is owed at
  its head, naming the changed files, and the `verify-build` row, which `finish` reads,
  is not done while one is owed at the tip, so a later commit that changes a page file
  owes another. `moxi rounds next` and the check's brief ask for it on a `look:` line
  beforehand, in place of the warning `changes web files ... so no agent looks at its
  pages`, which is gone. A commission now records `config_keys`, the keys of the
  project's render table; a build commissioned before owes no look. The render
  command question's `off` option now says that it ends the look too.
- Chat hold notices follow a question's full move history. Puts, completed calls and
  set-asides hand notices to one sender thread, and each drain limits when it can start
  an attempt, including retries.
- A question put through comms now keeps whom it was put to, and a chat app identity of
  the Moxi connector holds the ones put to it. Three settings, each off as shipped, let
  those holds go back on the operator's list, still open: `notices.chat_quiet_minutes`
  after the app has been quiet that long (with `notices.timer` on), `asking.held_max`
  past that many held, and `asking.set_aside`, a new `set-aside` kind of the connector's
  `answer` that takes the operator's exact words. Each agent that put one is told once,
  as held mail that asks nothing and never expires. Needs comms' interface 16 for the
  first two.
- Cloud build placings can send again after a previous session ends. A failed
  take-in restores the worktree, oversized reports are refused, and the connector
  warning names the project whose cloud was shut.

- `moxi rounds build ROUND B<n> --cloud --wait` sends a build placed in the cloud to a
  Claude cloud session: it pushes a start commit to the build's cloud branch, starts the
  project's `cloud_build.start` task with the build's brief in its text, waits, and
  takes the session's commits in, each committed again with the repo's hooks and line,
  once the tree equals the session's. It records `build.sending`, `build.sent`, the
  build's cloud claim and `build.taken_in`, writes the session's report as the build's
  report, and, run by hand, records the hand-in. Every end but a build taken in and exit
  75 places the build here. `--take-in` takes in a report that came late. A report that
  names a connector shuts the project's cloud to builds until `moxi rounds place
  PROJECT --cloud-open --record PTR`. With `cloud_build.start` empty, as it ships,
  nothing is sent.
- The finished rounds are read on request and marked seen by notice ID. Each ready
  round has a notice ID, and `seen.json` beside the index keeps which are seen, when, by
  whom and by which way. `moxi rounds finished` lists the rounds not seen, each with
  its ID and what its switches need (its JSON adds `notice`, `seen` and `actions`);
  `--ack ID [ID ...]` marks them seen; `--told` lists the seen ones. A line marked seen
  takes no new `--line`. The connector's new `finished_rounds` tool gives at most ten
  unseen items, oldest first, older admitted ones after the current ones, with how
  many more there are and how many it can't give, and marks the IDs it is given first.
  A mark waits a bounded time for the store's lock and marks nothing when it isn't had.
  The moxi-rounds skill names the commands. The index's rows are made again once.
- A render finding raised marked `before = true` can be set `no-action` without the
  mark again: the base half of a run of both halves recorded since it was raised counts
  as a look at the base, with the demands of a run of its own (exit 0, no problem, pages
  listed, the page not missing), so `verdict` no longer refuses it while `--at base` is
  refused. A base half that took no set, or one recorded before the finding was raised,
  shows nothing, and the finding still needs a `[[wait]]` that names it. The refusal
  names a way past that works: `moxi rounds render` for a finding an older report raised
  with no picture, and `before = true` with its picture and base for one raised with its
  picture. `next` reads the base half the same way for an older report's `before`
  finding.
- The `moxi-rounds` skill says how to cut a round into builds: small things in the same
  round go into one build.
- A render set has a mark made from its content, its index and the hashes of its
  pictures, kept as `mark` in its `render.ran` and printed by `moxi rounds next` and the
  judge's brief. A render report names the set its judge read with `set = "<mark>"`, and
  its verdict counts for that set alone: when a retry at the same tip published a
  differing set before the verdict landed, the verdict is recorded, the step stays open
  and `moxi rounds verdict` says a newer set waits for a judge; an equal set keeps the
  verdict. A report with no `set` counts as before, and the verb says it names no set; a
  mark that matches no recorded set is refused.
- `moxi doctor rounds`'s `ci <repo>` row reads `gh auth status --active`, with
  `--hostname` when `GH_HOST` names the host, so a second stored account whose token is
  invalid no longer reads as a lost login while the active account reads CI. A gh that
  refuses `--active` is read with `gh auth status` as before, and the keyring check
  follows the command that runs.
- `moxi rounds open ROUND --flow fix --asked PTR` opens a round past the small fixes'
  list of a project with `small_fixes = "grouped"`, for what the person asked to have
  now; an agent's own find still goes on the list, however small. `PTR` points to where
  they asked, in a shape `--record` takes. It stands beside `--broken`, can't be given
  with it, and goes the same way: the same flows, `--checklist none` where the project
  has a checklist, and the commission's gate. `round.opened` records it as `asked`;
  `show` prints `asked for now, record PTR`, `show --json` and the list's JSON row carry
  `asked` (the pointer or null, as for an older log), and the project's lead is told.
  The refusals that name the ways past the list name both. The index's rows are made
  again once.
- The Rounds page says how much a build usually uses beside how long building usually
  takes: under a stage not yet commissioned its repo's usual building time and usage as
  they stand today, and under an open build, started or not, the range saved for it at its
  commission, with `no guess was saved`, `usual usage not known yet` and `rate not steady
  yet`; the title says what the range rests on and what it leaves out. A build not yet
  started shows its repo's usual building time too. With usage installed only, in the
  page's route alone (`usual_usage`, `build_usage`), never in usage's own size, and asked
  beside the gather so a usage that is missing, busy or failing leaves the page as it was.
  `moxi rounds show` reads a range whose ends are both under 0.1 as `usually under 0.1`,
  one whose ends read alike as one figure (`usually 0.3`), and the range of a repo whose
  landed builds have none counted whole as `usual usage not known yet: builds made outside
  the queue are not counted`.
- `is_tracked_lead(env)` in `tracked_leads.py` says whether a session's agent is the
  lead of a project in `tracked_projects`, by its comms name alone with any `@scope`
  left off on both sides; no without comms, a name, projects or a lead.
- rounds' link with projects is at interface 3. A project's add asks "Keep track of
  this project's work with rounds?", yes suggested: yes puts its key in
  `tracked_projects`, no takes it out, and an add with nobody to ask turns nothing on
  and names the command. A removed project's key goes from the list; its own
  `[projects.<key>]` table stays. The remove refusal is unchanged. Where a no
  can't read or write the list, the reply names `moxi config set rounds
  tracked_projects --remove KEY`; a yes that can't still names `--add KEY`.
- A new setting, `tracked_projects`, lists the projects tracked with rounds, empty as
  shipped: `moxi config set rounds tracked_projects --add KEY` adds one. A round opened
  with no `--flow` takes the project's own `flow`, else `track` while the project is in
  the list, else `defaults.flow`.
- A switch carries the lead's pick, `on` or `off`: `moxi rounds switch ... --pick on|off`
  records it and says it again, and a build report's `[[switch]]` row may give it as
  `pick`, which its verdict's event carries. The typed command refuses a new switch with
  `--needs lead` and no pick while no answer stands for it, printing the same command
  with `--pick` added; an install step, a row with `needs = "none"`, an answered switch
  and a step only the operator does need none. The pick turns nothing on and changes no
  answer or owner. `list --waiting`, `--json`, `waiting()`, `operator_items()`,
  `open_questions` and `show` give it beside the switch's question, and say `the lead's
  pick: still pending` for a switch with none, as an older log or report has. The
  index's rows are made again once.
- A dropped or closed round takes the answer (`moxi rounds rule ROUND N<n>=on|off`, the
  page's answers and the connector's `answer` tool) and the mark
  (`moxi rounds mark ROUND N<n> --done`) for an open switch of its landed work, without
  reopening the round or admitting another switch. Such a switch stays in
  `list --waiting` and `open_questions` until it is settled. A switch whose stage never
  landed, or that left the plan, takes neither.
- A long check in the cloud can run in two parts, a session each, that deal its tests out
  between them (`cloud_check.split = { parts = 2, with = [...], start = "..." }`). At the
  check's turn two free places are booked at once and the request becomes a
  `check.split-requested` naming two branches of its own; with one free place the
  ordinary whole check goes as before, and with no setting nothing changes. Both parts
  are sent with no wait between them, a part is never sent twice, one unsent after a
  restart is sent while its place is still its own, and each part gives back its own
  place once it ends. Rounds reads both parts' `CLOUD-CHECK-PART.json` and their
  receipts, and records one ordinary `check.ran` or `check.unfinished` for the pair, with
  `parts` beside the ordinary fields: red once a part is red, green only when both
  receipts cover the whole check and the ordinary rules pass, else unfinished with why.
  A part's result counts only on top of the commit sent to its branch, and only once its
  receipt names its part, the tip and the base; each picked package's own suite session
  and its outcome must be there, a session that ended with failed tests must be answered
  by a failed or rerun test, and a receipt with no session is never green. A cut or
  unusable part waits for its peer, whose red still decides, until the deadline; a part
  whose command refuses the part flags writes a mark that ends the pair at once, and
  every request at that tip then goes whole. A pair none of whose parts can bring a
  result any more (a refused start, or a part never sent whose place is gone) ends at
  once. A part's place is given back by its own end alone, never by the pair's outcome,
  and an unsent part keeps its booking for a resume, also at a full cloud among a
  project's places and across the split's record.
  An older rounds keeps the new request in its history and reads the outcome as a whole
  check's. A result's branch is read by the commit `git ls-remote` names, so readers in
  one worktree never take each other's fetch. Turn the setting on only once the part
  task and the tips carry it; README has the task's prompt.
- With usage installed (the new `usage` extra), a build's commission saves its repo's
  usual usage ranges as its guess, its landing closes its group with every agent run of
  the round's log and of the launcher's queue jobs tied to it and saves what it used,
  and its drop closes it as dropped; the notice timer's pass closes the builds landed in
  the last 90 days once; `moxi rounds show` prints each open build's usual usage to a
  person, never to a launched agent.
- `moxi rounds render` shoots each build twice in one run, at its tip and at its merge
  base, and compares the two picture by picture. For a project with a `render.command`
  a run takes about twice as long. Both halves run in a worktree kept in the build's
  scratch folder, so the build's own worktree may hold uncommitted work while it runs.
  `compare.json` reads each picture `same`, `differs`, `new` or `gone` by the bytes of
  its tiles, and is copied to the round's folder. A set whose every picture is the same
  needs no judge; else the judge looks only at the pictures that differ, are new or are
  gone, each beside its base picture, and at the page of each open render finding. A set
  keeps serving later tips while no commit since it owes pictures, and the verb shoots
  nothing while one does. A render finding marked `before = true` now names its
  `picture` and its `base`, and `verdict` refuses it unless `base` is the base picture
  of the same key; the judge sets such an old fault `no-action` with a `[[wait]]` in the
  report that raises it. `--at base` is refused, naming the plain command; a base run
  already on record still answers the finding an older report marked `before`.
  Each half is shot from a checkout cleaned of everything git does not track, ignored
  build output included, so a project's environment is built again for each half; a
  path the clean leaves fails the half. A set that leaves a page, a width or the index's
  clipped reads unseen goes to the judge whole. A finding on a file two pictures share
  names the picture's `id`. One run of a build at a time, and a published set stays
  until its replacement is recorded.
- The base half of `moxi rounds render` can shoot a page whose test the build added.
  If the base lacks a test the tip's index names, the base half uses the tip's whole
  test file and includes the resulting base pictures in the compare. The run names
  the files it lays and those it refuses because the destination is a link or leads
  out of the worktree.
- A mark of a round's install step, a round's drop, a build's drop, a stage taken out
  of the plan and a design's verdict take the project's first use of finished lines
  before they write, as a finish and the install sweep do, so a round one of them
  leaves ready is listed and not filed as historical. The ready-stage notice prints the
  commission `moxi rounds next` prints, and it and every refusal that prints a
  commission add `--finished-line TEXT` where the typed first commission would be
  refused without it.
- A round has a finished line: one sentence, at most 320 characters, on what the
  operator can use once its work has landed and is installed, or `quiet`. It comes from
  `--finished-line TEXT` on `moxi rounds commission`, from
  `moxi rounds finished ROUND --line TEXT` (also on a closed or dropped round), or from
  a new optional `finished_line` key of the design's data block; `fold` notes a block
  without it and refuses nothing. A typed first commission with none of the three is
  refused before a build is made and prints the command with `--finished-line TEXT`; the
  self-start and every other program go ahead, the small-fix maker gives `quiet`, and a
  round whose first commission is on record is refused nowhere. Finish, the queue and
  the lander never ask.
- `moxi rounds finished [PROJECT]` lists the rounds ready to use, oldest first: landed,
  every build stage of the plan landed, no install step open, a dropped round's landed
  work included once installed. Each shows its line, or its description where none
  came (`Landed part of:` for a dropped round), and its switches still open. It reads
  the index, ended rounds included, and consumes nothing; `--json` gives the same. The
  rounds ready when a project's list is first read (or a finish or the install sweep
  first runs there) are recorded as historical and not listed; `--historical` names
  them, and
  `moxi rounds finished ROUND --backfill --line TEXT --record PTR` admits one under
  `Also available`. The index's rows are derived again once.
- A round that went ahead without a line asks its lead and the queue keeper for one,
  each once, through comms: at the commission a program made, or once it is ready for
  a round commissioned before this version. Without comms the list keeps the request.
- A finish appends the install step it owes before `finish.done`, in the same write, so
  a cut write leaves the finish undone and its retry reuses the step. A new project key,
  `projects.<key>.manual_install` (false as shipped), records a manual install step for
  every landing of a project deployed outside managed sources, which only
  `mark ROUND N<n> --done --record PTR` closes. A project with no managed source is told
  at landing unless its lead sets `manual_install`.
- `moxi rounds installed` now walks dropped and closed rounds too, and an install step
  is marked in an ended round without reopening it. A queue landing no finish can follow
  (its build or round dropped first) is checked as a finish checks it and recorded with
  a new `install.checked` event.
- A group of small fixes stops holding its packages' other fixes once the lander has
  merged its build, with or without a `finish.done` after it, and at once when its build
  is dropped, though its round stays open. The dropped build's fixes wait again, and
  `moxi rounds fix list` says beside each that its group's build was dropped; another
  group may take them. When the dropped stage is commissioned again, the group holds
  again only those of its fixes no other group took, the hold is back, and the
  commission names each fix it left out.
- Every queued build is placed before its mark, here or in a Claude cloud session, and
  the place and its reason are recorded as `build.placed` and shown by `moxi rounds show`
  and on the board. A build that fits takes one of its project's `cloud_build.at_once`
  places in a count of its own on this machine, while one is free and the week is under
  `cloud_build.week_stop`; taking its mark off, or dropping it, gives the place back.
  `moxi rounds place ROUND B<n> --here --record PTR` marks a build to build here and
  `--cloud --record PTR` takes that mark off, both only while the build is not marked
  for the queue and no claim holds it. The launcher's queue is given, for a build placed
  in the cloud, the command that sends it. With `cloud_build.start` empty, as it ships,
  every build is placed here and nothing else changes.
- `moxi rounds render --at base` shoots a page whose render test the build itself added:
  where the base lacks the test the tip's set names for a page, or holds its file without
  that test, the tip's test file is written over the base's detached worktree before the
  render command runs, and the run says which files it laid. A finding marked `before`
  on such a page can then be answered at the base. A file whose place in the base's
  worktree is a link, or whose folder there leads out of it by a link, is not laid, and
  the run says so.
- When main turns green after a red spell whose owner has no running session, the
  director's notice says main is green, the spell is over and nothing is owed. It no
  longer names who likely owns the fix, asks to bring that lead back or to commission a
  red-main fix; its short summary and a notice tried again later say the same.
- The account of CI's refs on the remotes reads `sweep.armed` and `sweep.refs_armed`
  itself, and removes no ref while either is false, whoever asks it to remove; only
  the command `drop --leftovers --refs --remove` read them before.
- A verb run by a user with no name to give is refused as a bad argument on Windows too,
  where `getpass.getuser` fails to import `pwd` when no variable names the user; it was
  a traceback, or a 500 from the page.
- The sweep of leftover folders gets a timer of its own, `sweep`, every hour, which runs
  the new command `moxi-rounds-sweep`, so the sweep also runs where turns is not
  installed. It does nothing while `sweep.armed` or `sweep.at_start` is false, or within
  ten minutes of another removing run, and never touches CI's refs on a remote. It has no
  switch: a full `moxi install rounds` installs it, on, and `moxi install rounds
  --units-only` asks first and, with nobody at the keyboard, leaves it out. To keep the
  sweep off, run `moxi config set rounds sweep.armed false` before you update.
  `sweep.at_start` now covers both the timer and a session's start.
- A whole check Moxi started by itself, the one the launcher's queue runs with
  `--if-due`, takes no place of the machine's check lock while another whole check of any
  build holds one, and says why it waits. It keeps its ticket and its turn and stands
  ahead of nobody meanwhile, so checks you or an agent ask for, lander runs, pre-check
  parts and picture sets start as before.
- `check_due` reads a whole check of the stage that already runs or waits elsewhere as
  not due, each with its own reason: `check-on-lane` for one placed on a lane from the
  machine's check line, `check-in-cloud` for a cloud request at the tip that is asked,
  being sent or sent with no recorded end, for up to the project's `cloud_check.wait_s`,
  and `check-driven` while another check of the build holds its build's lock. Once that
  check ends with no result, the check reads as due again.
- The cloud check's sender takes what it sends as one description, `cloud_place.SendKind`:
  its record types, its settings table, its count file, its ticket's word at the quiet
  gate and the words it says. The steps every cloud sender shares (a request's sends and
  state, the read of a booking to give away, the answer to a start) are in
  `cloud_place`, and a booking is judged only as a request of its own kind. A check
  records, reads, writes and says what it did before, in the same files.
- A hand-in keeps every run a report owes. `moxi rounds hand-in` reads `owed:` under a
  list mark, in bold or with a capital, its wrapped lines, several `owed:` lines and the
  list under an empty `owed:`, where it used to stop at the first such line and record
  the build as owing nothing. `none` counts only as the whole value. `hand-in`, `show`
  and `next` name each owed item on a line of its own, and the record keeps them in a
  new `owed_lines` beside `owed`; records written before read as they did.
- `moxi rounds place ROUND B<n>` previews where a stage's build would be placed now,
  here or in a Claude cloud session, and why. It places no build and writes nothing to
  the round; where it reads the week, usage's own store of readings is opened as at any
  read of it, and no account's reading is refreshed. This release routes no build: every
  build is still built here, whatever the table says. A project's new `cloud_build`
  table says which builds the preview would send to the cloud: `start`, `at_once`,
  `week_stop`, `account`, `wait_s`, `branch`, `push_env`, `slices_max` and
  `not_touches`. `start` is empty by default. A build would be kept here by a stage that targets a system, a stage that touches a word of
  `not_touches`, a brief of more slices than `slices_max` or longer than 60,000
  characters with its base brief, or, with `week_stop` above 0, an account's week at or
  past the stop. The mark to build here can't be set yet. The new `usage` extra reads
  the week; without it, or with no reading or one too old, the preview says such a
  build would be placed here and why.
- The sweep of leftover folders is on from install. `sweep.armed` and `sweep.at_start`
  now default to true, so an update turns the sweep on wherever the config file sets
  neither key: with turns installed, each session's start removes the worktrees and
  scratch folders ended builds left, once each may go. The first runs take everything
  already due, which may be months of folders. To keep it off, run
  `moxi config set rounds sweep.armed false` before you update;
  `moxi rounds drop --leftovers` still lists what it would take. A config file that
  sets either key keeps its value. If you set `sweep.armed = true` to run the sweep by
  hand only, set `sweep.at_start = false` to keep it by hand.
- `moxi rounds drop --leftovers --refs --remove` deletes CI's own stale refs on a
  remote only once the new `sweep.refs_armed` is true; it ships false. While it or
  `sweep.armed` is false the command removes nothing, no folder either, prints both
  lists and is refused, naming the key. If you armed the sweep and use
  `--refs --remove`, run `moxi config set rounds sweep.refs_armed true` once. A finish
  and a drop still remove the refs of the build they end.
- A reply to a message that put a question marks it answered or replied to only when
  comms marks the reply as sent by the person at their own terminal or page, or when it
  carries the operator's words from a name that may carry them. Any other reply marks
  nothing and messages nobody: its sender gets one line with the open questions' ids,
  newest first, at most five and how many more, why the reply didn't count and what to
  do, worded for the door it came through. When comms can't be asked, nothing is marked
  and the send gives the `rule` command for each question, at most five.
- The Rounds page stands in the ui kit's column under the title `Rounds`, in every state
  of the page, with a summary line of the picked project's counts: the open rounds, then
  what waits on you, what is stuck and what is running, each the number of its list's
  heading, a list still being read left out. No round open draws the kit's empty state,
  and a board that can't be read the kit's failure notice.
- Each card waiting on you has the amber diamond before its words, and `Go through in
  order` is the page's primary button. `Last acted on` is a section with the time icon,
  and the rounds' sentence is their section's heading, with the round icon, the link to
  the usual times, `Expand all`, `Collapse all` and the project picker at its right.
- The page's boxes, buttons and pickers take the ui kit's look: its strong edge and large
  corners, its button and primary button beside the page's own class, and its 36 px
  field for the pickers and the popovers' fields. The answers block draws as before.

- The lander uses shorter notice filenames to leave room for the temporary file suffix
  within Windows path limits.
- The lander cancels only CI started by a batch's own push. Target runs finish before
  the lander reruns them. Red notices link to the full text, and failed short retries
  appear in the queue and doctor.
- A new round setting, `drive_load_line`, is the load line of the machine the driver's
  queue jobs run on: each fix and check brief the driver writes carries it in a section
  of its own, which holds over any other line on tests and workers. Empty as shipped,
  which carries none.
- A new round setting, `drive_rounds`, keeps the driver's `drive` switch to the rounds it
  names, by slug or as `<project>/<slug>`, so it can be tried on one round; the
  project's other rounds are driven as with `drive` off. Empty as shipped, which is
  every round.
- `drive --dry-run` reads row 1 as the self-start's pass reads it: a parked stage says
  it is parked, with its hold, and is passed over, where the dry run said the self-start
  would commission it.
- `verdict` refuses a report named `round-note.md` or `retro.md` in the round's folder,
  and names another name to give it: rounds writes those files itself, and a
  retrospective kept as `retro.md` was written over by the round's numbers at its
  close.
- A merge of the target into a build's branch owes the render step only for the render
  paths where the merged tree differs from the target's side as well, so a clean merge
  of main no longer owes a whole picture set.
- The lander keeps what a batch's red attempt showed before it reruns the failed jobs:
  `first-red/<batch>.json` in the repo's queue folder names each failed job with its
  link, the tests its log names as failed and their error lines, and the batch's `rerun`
  record names the file as `first_red`.
- A project's check table takes `memory_high_mib` and `memory_max_mib`, the memory
  figures of the scope its tests run in, and fills `{memory_high_mib}` and
  `{memory_max_mib}` in its command lines with them, as `{workers}` is filled. Written as
  keys, a change of them leaves every recorded check counting.
- The refusal for a comms message that isn't held says an older message may have been
  trimmed only where `local.retain_days` was set to a positive number.
- `check --if-due --early` runs owed early parts locally for builds checked by CI or
  in the cloud.
- Set `ci.cancel_landed_runs = true` to free runners from landed batches while another
  batch runs or a build waits.
- A new built-in flow, `track`, keeps a record of work nobody checks: `build`, then
  `finish`. A round opened with `--flow track` closes by itself once its build is
  finished. No page judge looks at the build and its decisions are not put to the
  operator; the project's check still runs where it has one. `track` is the first of
  `tiers`, so a round on it can be moved up to `fix`, `small` or `full`.
- A flow's `build` entry takes `without = ["render", "ratify"]`, either name or both, to
  leave out a step that otherwise comes with `build`. `moxi config rounds check` refuses
  another name, and a step the same flow lists.
- `moxi rounds next` for a round at no step prints each thing its close waits for on a
  line of its own, with the command that ends it under it; `--json` has the commands as
  `ends` in `close`.
- `moxi rounds commission` in a repo with no commit says so and gives the command that
  makes the first one, in place of the advice to set `into`.
- An open round on the Rounds page shows how long it has taken as one bar under its
  path, with the longest single thing marked and named. `Show each build's time` opens
  a bar for the design and each started build, each with its longest stretch named.
  `How long does a build usually take?` opens a box above the rows with the usual time
  of a build and of each of its five parts, for the projects the picker shows. The
  addresses `usual`, `usual/<project>` and `times/<project>/<slug>` open them.
- Installing rounds lists the watched-paths guard as off by default. Turn it on with
  `moxi config set rounds watched_paths_guard.enabled true`.
- A round can be pinned from its row on the Rounds page. Each row's header line ends in
  `Pin`, shown while the line is hovered or holds the focus, and `Pinned` once the round
  is pinned; pressing it pins or unpins the round and does not open or close the row.
- Rounds doctor explains warnings and failures in plain language and gives
  commands to copy where they can run on their own. Rounds has a short module
  description, and its notice timer has a display name and purpose.
- Open a round to see its builds in dependency columns, connected to the builds
  they wait for. On the phone, the columns are a list. A build's caret opens its
  record, and the round card links to the round's own step records.
- The CI doctor warnings say why Moxi cannot read CI and how to restore access.
  The GitHub CLI sign-in command can be copied on its own.

- Rounds can be pinned on Home's left side. The `round-pin` component, the kind of pin
  `round` keyed by `<project>/<slug>`, offers the shell's finder the open rounds, then
  the closed ones, and draws a pinned round's row: its step and that step's state as the
  Rounds page says them, the amber mark and `N questions` while questions wait on the
  operator, counted as Home's Questions row counts them, and `closed`, greyed, once the
  round closes. A round no longer on the board is sent as gone. Every pin and the finder
  share one read of `/api/rounds` and one subscription to the topic `rounds`.
- Remind the owner and project lead when due put-off work goes unanswered. Show it
  in `list --waiting` after another interval, or when nobody can receive it.
  `fold` and `verdict` point out prose that may need a put-off item or small fix.
- The merge queue waits for the desktop keyring before running GitHub CLI commands
  that need it and resumes automatically after the unlock. The queue and doctor
  show how to clear the wait.
- The Rounds page draws each round that still has a build as a row of boxes. A row
  opens in place and stays open through a later board. Expand all and Collapse all
  open or close those rows. Rounds with nothing left share two lines. A `round/`
  address opens the row. `card/` opens the card, and `switch/` still does. A row
  opened from its button is not written into the address. The walk follows the asks
  list and leaves switches out. A recent build's card says `Show its round`. The
  filter chips and the group headings are gone. The strip of recent builds stays.
  At 720 px and under the same rows are read-only, the desk line grid is not drawn
  in the row, and the card opens as a sheet.

- Finish reports a landing reminder write error and carries on. A retry completes
  a partially written reminder under the same item ID.

- A landed build that leaves something puts one item, due at once, on its project's
  put-off list: what its hand-in says is still owed and the findings its checker left
  for later. Its lead gets one message, which says that small faults go on the
  small-fix list. A build that leaves nothing gets no item. A done-when wait whose
  `until` is a build, a round, an install, a switch, a question or a date is told to
  its round's lead when it comes; one in other words gets the forms that can be read.
  `mark --accept --record PROJECT:D<n>` names a filed put-off item as an accepted
  decision's follow-up.
- A slow GitHub CLI login check gives its own doctor warning and lets the other
  rounds checks report their results.

- The doctor's leftovers scan starts after it reads the logs and checks candidates'
  Git state concurrently. A slow scan gives its own warning at the lanes' deadline.

- Build timing keeps readable landings and stretches when a passing check's time
  cannot be read. The build clock starts at the first builder claim, or at commission
  if there is no claim. Landing times with ISO offsets count by their UTC instant.
  A question's spans split whenever the stages it blocks change.

- `GET /api/rounds` carries each build's time. Each line has `times`: its stage's newest
  build's stretches, each with its step or a name for what the log can tell, and its two
  ends. The stretch going on now is the same one `doing` names. Each round has `spans`:
  its design's, and each question's and decision's from when it was put to when it
  closed, with the stages it holds up. Each ended round has `from_at` and `to_at`, its
  opening and its last landing, and the board has `usual_parts`: the middle time of a
  build and of each of its parts over the newest 40 landed builds, by project and for all
  together. The new module `build_times` keeps a build's stretches in the index, so an
  ended round's log isn't read again. Waiting to be merged starts at the newest passing
  check of the landed commit, the same rule `moxi rounds throughput` uses, so its figures
  stay the same. The page looks the same.

- Rounds' doctor rows come in a few seconds with hundreds of long round logs. The
  leftovers row reads only the logs that name a folder still on this machine, and the
  queue file is parsed once. The index row holds every log against the bytes the index
  was made from, works out the 50 logs written last again, and says so. A lane's
  preflight that a check got through there in the last 12 hours is not run again: the
  row says when it passed.
- Put-off builds still start on the writing machine after another machine sends the
  notice. The start limit applies across repeated looks in one queue tick, and adding
  a second open item for the same stage identifies the existing item across projects.
- `moxi rounds later add ROUND B7` puts off a build: once its waits came and the stage
  is all planned, its brief given ahead, the queue's next tick starts it with the
  self-start's own steps, also with `start_when_ready` off. Only the tick starts it, up to
  `drive.per_tick`; a parked stage starts nothing until its release, and what is missing
  is told once. `later wait PROJECT D4 --here` moves such an item to this machine. A
  question parked until a stage that left its plan, or until a round that was dropped,
  now reads as open.
- `moxi rounds render` can run beside a check. `projects.<key>.render` takes `memory_mib`,
  the most memory one run of the render command holds, and `workers`, how many test workers
  it uses, checked as the same keys of `check` are. A run that declares `memory_mib` takes a
  place of the machine's check lock by the rules a check is held to, and is capped at that
  figure where `memory_cap.checks` is on. Both are read when a run starts, so builds
  commissioned earlier take them too, and they fill `{memory_mib}` and `{workers}` in the
  command. A run that declares no `memory_mib` still runs only alone.
- The Rounds page opens on Right now: what waits on the operator (questions, decisions,
  jobs and switches, each with its button), what is stuck and what is running, read from
  the board's `doing`, in place of the waiting line; then how many builds wait their turn
  and how many are parked. The running list is never folded. A round's card lists its
  switches, and `switch/<project>/<slug>/<id>` opens the card at one. Running builds
  show the worker's session and activity when known, and say why a check or the merge
  queue sent work back. Last acted on follows the waiting-turn sentence. The phone
  shows the lists, jobs and switches read only.

- The board uses the current check, verification and render steps to say what a build
  is waiting for. Build history keeps each claim's recorded role and applies a step
  skip from the ruling onward. An edited design with settled verification shows as
  being written while it awaits a new freeze.

- `GET /api/rounds` says what each started build and each unfinished design of an open
  round is doing (`doing`): one entry each, with its step (`to-build`, `building`,
  `to-check`, `checking`, `to-fix`, `fixing` or `merging`) and since when, when something
  last happened to it, whether its check or the merge queue sent it back, the operator's
  questions that stop its step, and the one place it stands in (`running`, `parked`,
  `ask` or `stuck`). The new module `stretches` works out from a round's log what a build
  was doing at every moment from its commission to its end, and `right_now` the places.
  The page looks the same.
- Put-off work can wait for a switch to be turned on or for a question to be ruled,
  including after a move. `show` lists the round's due and waiting items, `next`
  counts its waiting items, and its close names the items that stay open.
- Rounds' doctor passes test fence refusals from lane and leftovers threads to the
  reader of the affected row.
- Rounds' doctor starts the leftovers scan after the check lock row and gives local
  checks and lane answers while the scan runs. After the lane wait ends, an answer
  already present still gives its lane's result.
- `moxi doctor` asks the lanes of whole checks side by side, from the start of rounds'
  rows on. Lanes that answer within 6 seconds of being asked stand after the check lock
  row. Slower lanes stand after rounds' other rows. If a lane has yet to answer 8.5
  seconds into rounds' checks, it gets its own warning. The doctor ends any probe still
  open when it exits, even if the grace wait is interrupted.
- Put-off work can be delivered after a machine takes over a pending send. Batches fit
  in a Comms message and carry excess items to the next look. The all-project list
  includes items written on other machines, unreadable-log alerts retry until delivery,
  and an invalid calendar wait reports a usage error.
- `moxi rounds later` keeps put-off work: `later add PROJECT|ROUND TEXT --until WAIT`
  puts an item on the project's list, in the project's own log, with what it waits for: a
  build (`proj/x:B3`), its install (`installed:proj/x:B3`), a round's close
  (`round:proj/x`) or a date. `later wait`, `later done` and `later remove` set another
  wait or end it, and `later list` shows the due items first, then the waiting ones;
  `next ROUND` ends with a line for each due item. The helps and the README say that a
  small fault never goes here but on the small-fix list. The look, run after every rounds
  command that wrote and at each tick of the queue and pass of the notices timer, with no
  switch, marks an item due once its wait came, can never come, or could not be read for
  a day, and messages the first name of its owner, its round's lead, the project's lead
  and comms' queue owner that can get mail, once, with a message that never expires.
  Another machine that reads the same logs sends it once it has been due for a day and
  nobody was told.
- Commission retries put kind options before `--` and quote arguments for the
  current platform. A missing kind still lists the choices when the round log is
  unreadable, and the retry uses `KIND` when a suggestion needs the merge queue.
- Scripts that run `moxi rounds commission` must pass `--kind`. Use `--kind work`
  for the plain level with the shipped kinds. A missing flag lists the configured
  kinds and gives a command to retry.
- A survivors group outside a hunt is treated as an ordinary batch: it is built on the
  newest running batch when that one takes a stack, else on the target's head as before,
  and it ends without waiting for its CI once the target's change can't be carried past it.
- Reversing an interrupted project park or release repairs the merge queue.
  A project mark reports inaccessible rounds and queue lock timeouts, continues
  through the other rounds, and shows how to retry. Repeating a park still
  prints the leave command for a build in a running batch.
- Parking a project parks its covered open builds. Releasing the project restores
  the levels it parked. A project parked before this version parks none of its open
  builds until its mark is written again.
- A check whose cloud session was sent records its result beside a worktree that holds
  changes not committed, whether it waits, starts again at that tip or reads once; such
  changes still refuse a new request, its push, `--again` and a run on a machine.
- `cloud_check.full_wait_s` (default 1800 s) is how long a check waits for a full cloud
  before the machines `check_places` names after the cloud are asked too; 0 asks them
  as soon as it has to wait.
- The start preview opens the rounds index read-only and counts the placed skill's
  decoded YAML name and description. Its read deadline includes the time spent looking
  up the time limit, and a recorded test fence refusal takes precedence over other errors.
- rounds answers turns' start count (the group `moxi.turns.start_previews`, turns'
  interface 16): `moxi_rounds.start_preview` gives a launch's start lines, read as a
  start reads them less git, the seat's handoff and `start_skipped`, with each round's
  short line from the index and counted from the last day, and the `moxi-rounds`
  skill's line where it is placed for the agent's tool. A read late at the bound or
  failing makes rounds unknown in the count. `start_lines.preview` and
  `start_lines.listed` serve it; what a start gives is the same.
- A stage that waits on purpose is called parked in every view: `next` prints `parked:
  own mark, record PTR` (a stage's own mark is `own mark`, the project's stays
  `project's mark`), and the list, `show`, the self-start's line, the driver and the
  Rounds page say the same. The module is `parked` now; `on_hold` gives the same names.
  A self-start that passes over a parked stage gives the outcome `passed over`. The list
  names each parked stage whose open build still stands at a level that runs, with the
  mark that parks its build too (`parked, but its build still runs: B1 (moxi rounds mark
  ROUND B1 --park --reason TEXT)`), and its JSON row has `parked_running`. The JSON field
  `on_hold` of `list`, `show`, `next` and the page's feed keeps its name.
- While a carry's check runs, the lander builds a waiting survivors group outside a hunt
  on the newest batch's place, as a stack, instead of building nothing until the check
  ends; a batch so built belongs to the tree of the batch it stands on.
- A check that ends no longer removes the ticket another check took at its number in the
  machine's check line once it had its place. Each ticket holds its wait's tag, and a wait
  removes, rewrites or gives up only a ticket that holds it. A wait whose ticket is gone
  takes a new one where it stood, at its level, rank and priority, and says so.
- Home's right side shows rounds' Live tile, the lines with an open build, over a feed of
  the questions and decisions that wait on you and the builds' events of the last day,
  which gains a line when a build moves, with no reload. The board gives those events as
  `acts`, and the new `GET /api/feed` gives the side what it reads of the board.
- A lane no longer refuses every check of a project after its first one there was cut off
  while git made the lane's repository. The repository is now made beside its name and
  renamed once it is whole, and one left half made earlier is made anew at the next check.
- `finish` takes no `--urgent`: it is refused for every build, before anything is
  written, with `moxi rounds mark ROUND B<n> --level LEVEL --reason TEXT`, or for a build
  marked urgent before levels, which keeps its place, with the plain finish that joins it
  urgent. The lander's notices name the level: an ejected, left, held or halved member,
  one under a red batch's diagnosis or confirmation and one ejected for a conflict say
  the level the build stays at and how its fix job is queued (`--round`, `--stage`,
  `--step build`), or, at the level that never runs, the `mark` that releases it; one
  marked urgent before levels says it stays urgent, and a plain build's notices are as
  they were. A red target's notices to its owner, its covered leads and the director
  name the kinds that declare `needs_target_red` and the `mark` that gives an open build
  one; the pause's notice and `queue`'s `paused:` line name the levels that land while
  paused, and the builds marked urgent before levels while one waits. If a notice written
  before the upgrade still names `--urgent`, the refusal says what to run.
- Plain tool guard checks skip loading the Rounds page's row recorder. The project home
  and root lookups load it when called.
- The Rounds page's server no longer grows each time a branch moves. The answers kept from
  git about a commit go once a branch leaves that commit, in every process that reads a
  repo's branches, and a round's row that is made again reads that round's log and no
  longer the log of each round it needs or cites, while those are unchanged.
- The Rounds page's server keeps each open round's row, not its log (`kept_rows`): a row
  is made under a recording of every answer its making used, files read or looked for,
  folders listed, homes, closes asked, open builds, git, modules' settings and timers, and
  made again only when one differs, so a change shows within seconds and the server no
  longer holds every log, also not while it reads them first: each round's fold goes once
  its row is made (`needs.let_go`), a log is read a line at a time, and what needs every
  round is laid over the finished rows (`board.handed`). A record is made when opened, from the log and the row's git
  reads, and the last 8 rounds opened, closed ones too, are kept 60 seconds after their
  last use (`pagehandlers.Keep`; the unbounded keep of closed cards is gone).
  `GET /api/name` reads what each row keeps for it (`by_name.facts`) and reads no open
  round's log. While the first board is read, `GET /api/rounds` gives `so_far` beside
  `reading`: what waits on the operator, what of it is counted, the closed rounds and the
  queue notices, whole, and the rows made so far, answered once there is one and at least
  1 second after the request (`FIRST_ROWS_AFTER_S`). The first reading reads the operator's
  rounds first, most items first, with the open builds read beside them
  (`at_once.Beside`, `at_once.each`'s `after`). The page draws those rows under the count,
  and a press there opens once the board is whole; Home's questions row reports from
  `so_far`'s `counted`.
- After a merge that didn't go through, the lander puts its worktree back on its branch at
  the commit that merge began from, and makes each retry and trial at the base afresh,
  even after one that went through, so nothing a hook or command committed stays under
  the next merge. A command of `generated_files` or `settled_files` that commits, ends the
  merge, or stages a path outside `paths` fails, and a path of `paths` it staged itself
  counts as one it wrote. `merge-target` leaves the worktree of such a commit as the
  command left it and names `git reset --hard` to the old commit as the way back.
- Every git call of rounds that reaches a remote goes through one function,
  `gitreads.remote`: the pushes of a finish, a check, a cloud request and the queue, the
  reads and fetches of a cloud result, and the listing and removal of CI's refs. The
  merge, a rebuilt merge's commit and a lane's own git go through `moxi.git` too. The time
  limits, the environment and the words stay as they were, but for two on a lane: a git
  past its time limit or ended from outside gave no answer, where it `could not run` or
  `failed`, and a commit git gives no answer about is no longer told as one that was not
  sent. Output that is not UTF-8 no longer stops a push, a merge, a commit or a listing of
  CI's refs with a decoding error.
- The views say a build's level, its kind and its rank, in one set of words
  (`critical (kind red-main, rank 2)`, `urgent (marked before levels)` for an urgent
  mark with no level), and a plain build adds nothing. `show` gives an open build's
  `level:` line, its changes oldest first, a parked build's `release:` line, one
  `merge queue:` line where the queue holds it otherwise and a `builder queue:` line for
  each launcher job tied to it; `list` gives `levels:` and `kind ruled:` parts, and its
  `parked: N` is now `parked questions: N`; `next` gives a `level:` line and a held
  stage's `release:` line; `queue` says each member's level and lists the builds out of
  the queue that keep a level ahead of the plain one. New JSON keys: `queue --json`'s
  `hold`, `members` and `out` on each repo; `show --json`'s `level`, `level_changes`,
  `merge_queue` and `jobs` on each build and `builder_queue_unread` on the round; `list
  --json`'s `levels` and `kinds_ruled`; `next --json`'s `level` and `release`. The index
  keeps each open round's levels and kinds ruled (`level` items).
- rounds' tools in the chat apps need a connector with provider interface 8, which the
  released connector 0.1.2 is the first to offer. Beside an older one, a connector
  installed from the repository before mid-December, rounds' tools and its section of
  `startup` are gone from the chat app and `moxi connector status` shows a failed `rounds`
  row. Such a connector may give its version as 0.1.2 too. The cure is to install
  connector 0.1.2 or later from its release.
- A project can name files its own commands settle in a merge: `settled_files`, with
  `paths`, `commands` (`{target}` and `{tip}` filled in with the two commits merged) and
  `timeout_s`. Where both sides changed one, the lander's merges (a batch's candidate and
  the carry of a green batch onto a target that moved) and `moxi rounds merge-target` stop
  before the commit, run the commands and commit what they wrote. A command that fails
  counts against a build only where the same commands changed a file in another build's
  merge in that pass; else the pass fails at the new step `settle` and blames none, while
  builds with nothing to settle go on landing. `merge-target` also works in a repo that
  names `settled_files` alone, and `finish` prints a line when its own merge, which settles
  nothing, had such a file. Without the setting every merge is as before.
- The Rounds page's first board, and each later one, take less work: inside one gather
  each round's log, each project's own log and each index summary is read once while
  unchanged and let go when the gather ends; what a reader asks of every stage of a round
  is worked out in one pass and kept beside the round's state while its history holds;
  the board's listing asks for no step; the strip reads each round's acts once; the open
  rounds' parts, with their reads of git, and the module settings a listing reads are
  read up to `at_once.AT_MOST` (8) at a time; and the queue files are read in a short
  form that leaves out what no reader of the board reads (`queue_file.SHORT_LEFT_OUT`). A
  queue file with a line that is no event, or one that can't be read, no longer takes the
  board down: that repo has no members and no notices on it, the failure is logged once,
  and the other repos' are there.
- `moxi rounds rule` refuses a plain ruling of a round that has a stage not yet
  commissioned and no kind for its work, with nothing written and exit 3, listing the
  kinds configured; a script that records plain rulings by the command line may now be
  refused, and adds `--build-kind KIND` to the first plain ruling of such a round (a later
  one needs none once a kind stands). An answer to a question, a correction with
  `--supersedes`, a ruling of an item and a standing ruling are never refused for it, nor
  is a call of `ruling.rule` without `asks_kind`, the page or the connector. A plain
  ruling, a correction of one and an answer to a question of a round with a kind and a
  stage not yet commissioned print last the level the round's work goes in at
  (`goes in at: normal (kind work, the round's kind); say another level to change it`),
  which `Ruled.goes_in_at` holds. `level_asks` gains `has_uncommissioned`, `owes_kind`,
  `kind_ruling` and `goes_in_at`, `kind_guards` gains `listed`, and `ruling` gains
  `kinds_owed`. The command the page and the connector give a lead for the operator's
  words on an item that is no question carries `--build-kind KIND` in such a round, with
  the kinds listed under it, and so does the way out from correcting a taking back of a
  plain ruling, on the page and at the command line.
- A self-started build has a kind: the start kind a lead set ahead with the new `mark
  ROUND B<n> --start-kind KIND [--unblocks REF] [--reason TEXT] [--record PTR]`, else the
  round's kind, else the new round setting `defaults.start_kind` (`work` as shipped). A
  kind that can't be given is passed over for the next, and with none the build has no
  kind, at the plain level; the self-start is never refused and never waits for a kind,
  `wait` reading as `below` there. `build.commissioned` records `kind_from` and
  `passed_over`, and `stage.start_set` `unblocks`, `reason` and `record`; the block and
  the line told to the lead name the kind and where it came from, and the mark that
  changes it, with who runs it (`--as NAME`, the operator or another lead) where the lead
  is the build's builder. A kind whose level never runs is commissioned parked and told
  once, and queued after its release. A self-started
  build now has a level on record, so `finish --urgent` is refused for it and `mark
  --level` is the way. `moxi config rounds check` refuses a `start_kind` that names no
  configured kind. A `--start-*` mark beside `--kind`, `--level`, `--rank`, `--step`,
  `--tags` or `--done-when` is refused, where the builder was dropped before.

## 0.1.7 (2026-12-24)

- **A check in a cloud session that rounds starts itself (`cloud_check.start`) needs a
  moxi-cloud newer than 0.1.0,** the newest on PyPI when this version came out. Until then
  rounds refuses such a check, says what is missing and sends nothing;
  `moxi rounds check --local` runs it on this machine.
- The round notice timer's pass and the driver tell what they stand. Each error the
  driver, the timer, a finish's driver run (`_start_next`) and the small fixes' pass
  dropped is now one line: in the timer's log, or on stderr as `rounds driver: ...` after
  a verb; an install step `installed` skipped is said too. The driver's due file gains a
  key `failed`: the calls in a row that put each round back with an error, counted once
  another round's drive went through in the same call or since the round was last put
  back (`through_at`); at the third its lead is told once per streak, and a round put back
  with an error goes behind the rounds that wait. A full call, another drive's lock and a
  refusal already told neither count nor clear, and a sweep clears no count of a round
  still due. A round's fault that is the timer pass's names the round. The
  timer keeps a record of its passes (`passes/notices.json`): each of its steps is
  guarded, a fault fails the pass at that step and the later steps still run, the third
  failed pass in a row is told once to comms' queue owner (else the leads of the rounds
  due) and its end once, and a pass that counted its fault exits 0 where a fault in the
  stall reading ended it with 1. The timer's step `lander look` tells the lander's names
  once when two passes in a row find builds waiting with no lander, and once when one runs
  again or nothing waits. `pass_record.Telling` takes a loop's own words and count. The
  doctor gains a `notice timer` row, and its queue row says, with `notices.timer` off,
  that nobody is told of a member waiting with no lander.
- The Rounds page updates live and never answers a first opening with a 504. The topic
  `rounds` carries the board's `mark`, `read_at` and the first reading's count, not the
  board, so it stays under ui's cap at any number of rounds. `GET /api/rounds` waits at
  most 3 seconds for one shared gather, then gives the last whole board marked `behind`
  with its own read time, or before the first board how far it is (`reading`).
  `GET /api/record` answers `reading` and `GET /api/name` an error before the first
  board. The page shows `Reading 120 of 222 rounds`, then `Read 222 rounds, putting the
  page together`, until the board is whole, says
  "reading again" in its foot while a newer board is made, and keeps an address, a round
  block's step and a stale board until then; Home's questions row reports unread.

- The lander's turn is guarded: the config, the pass and the reads of the queue file after
  it. Any error but the test fence's is a failed pass at a step (`config`, `pass`,
  `read`, `merge`, `round`, `worktree`, or `ended` for a pass whose process died in it),
  and the lander stays and tries again each minute. A line of the queue file that can't be
  read no longer ends the lander. The count is kept in `passes/lander-<repo>.json` in
  rounds' state directory (`pass_record`), rebuildable. At the third failed pass in a row
  comms' queue owner and the project's director are told once (with neither, the leads of
  the waiting rounds), and again once when the failed step goes through or nothing waits
  any more. A pass counted at `ended` ends when a later pass gets through `pass`. A busy
  round lock or an install update counts nothing. The doctor's queue row
  warns with the count, its old words for a bad queue line ("the lander stops at it") now
  say each pass fails at it, and `moxi rounds queue` prints a `failing:` line.
- A merge that fails with no conflict blames a build only once another build's merge went
  through at the same head in the same pass. Every member is tried first, each failed
  merge aborted and the worktree cleaned; one that failed on top of another is tried again
  at the batch's base; with none through, up to 5 other waiting members are tried there
  and dropped. A merge past its time limit with none through makes no trials. Then a
  hook's refusal (exit 1 with `MERGE_HEAD`) ejects as before, a merge
  past its time limit is held at once, and any other failure is a new queue event `merge
  failed`, held at the third in a row with the `hold` event and `cause: merge`. With none
  through, the pass fails at `merge`, nobody leaves, and the stop goes to the leads of
  those builds too. The release of holds by comparison passes over `cause: merge`. Before,
  a hook that failed for every build (signing broken, say) ejected each build in turn.
- A carry's merge follows the same table at the head it merges onto. A failure still being
  counted is a new run event of the batch, `carry merge failed`, with the head, counted per
  head and member and held at the third. A failure only on top of the others, which then
  merges alone, is that event with `only_on_top` set and is counted for itself: the batch
  and its green run stay until the third, which ends the carry and holds nobody. The count
  of failed CI reads passes over the event. With none through, the pass fails at `merge`
  and the batch and its green run stay.
- A round that can't be read (no log, a log that can't be read, git failing to read the
  branch) keeps its member in line, where before it left: no batch with it moves on or
  lands in that pass. Beside a round that was read it counts as a `merge failed` of its
  own and is held at the third; with none read, the pass fails at `round`.
- A rebuild of generated files names the step it failed at (`Rebuilt.step`); a rebuilt
  merge whose commit a hook refuses is a failed merge, and any other failed rebuild ejects
  for the conflict with a notice that names the step.
- The lander removes git's leftover `index.lock` from its own worktrees (`index_lock`)
  while it holds the lander lock, when the file is over 2 minutes old and no process of
  the user works in that worktree; else that pass fails at `worktree`. A failed install in
  the check's worktree, a local check's worktree that can't be reset and a check that
  can't start fail the pass at `worktree` too.
- Every `moxi rounds commission` line rounds prints carries `--kind`. Where the round
  has a kind and that kind's guards pass, the line names it, and adds `--unblocks REF`
  when the kind names what it unblocks; otherwise it says `--kind KIND` and names the
  configured kinds, each as `name (level): doc`. `--kind` on the command stays optional.
  A kind whose level differs from the level the round's kind goes in at needs
  `--reason`; the round's own kind needs none.

- Home's Questions row gives one item for every open question and one for every decision
  put to the operator, each linked to it on the Rounds page, and `also` for the jobs and
  switches that wait there; on Home's desk layout it reports `unread` while the board
  can't be read. The new `session-facts` component tells Home which build a session works
  on and which rounds a lead leads. The board carries what of the operator's is counted
  (`counted`, by the summary's own rule) and those facts (`work`). The items, `also`,
  `unread` and `work` need the moxi-ui released with this.
- `telling.undelivered` and `telling.stale` are gone: nothing called them. The queue's
  display, the page and `--drop-undelivered` read `telling.unresolved`, as before, which
  reads old queue records too.
- What git gives no answer for is no longer told as a no. `moxi rounds brief
  --base-read` says why git couldn't look for the path, where it said the path isn't at
  the base commit; it also takes a submodule's path, and a path in a partial clone that
  can't fetch the file. `stage_build`'s `origin_why` says the root has no origin remote only
  when git says so, and else why git couldn't read it. A bundle for a lane counts as empty
  by the commits it would hold, not by git's English words, so a lane that lacks nothing
  is served with a git in any language.
- rounds' reads of a repo's git go through `moxi.git`. The environment and the time limits
  stay as they were. Five sentences for a git that is missing or too slow changed: a
  missing one is `no git is on PATH` in place of the system's words, and a slow one gave
  no answer in so many seconds, which a trial merge said before too. They are the ones
  for a commission's worktree (`commissioning`), a lane's bundle (`sending`),
  `stage_build`'s origin (`step_launch`), the landings `throughput` reads and a trial
  merge (`trial`). On Windows, output of git's that is not UTF-8 now fails the read, where
  it was read as empty.
- `moxi rounds fold` refuses a design that adds a build stage with no `done_when`, and one
  whose plan holds two or more builds while the round has no `done_when` of its own.
  `done_when = "tests"` is enough where the tests passing is all a stage shows; a stage that
  names `touches` or `systems` can't use it. A stage already on record is not asked for one.
- `moxi rounds verdict` refuses a build or step report with an open finding that has no
  `goes`, and one that gives `goes` on a finding that isn't open.
- `moxi rounds check` started from inside a place of the machine's check line, by another
  check or a held command, is refused at once with the command to run outside it. It used to
  wait for the run it was a part of. A check on a named lane, or one read from CI, is not
  changed.
- A commit message, a lockfile's diff or a finish lock's blob that is not UTF-8 no longer
  stops a command with a decoding error: the commit still gives its date, the diff counts
  as more than version lines, and the blob as one that holds no holder's line.
- A build report's `[[switch]]` row that changes the `how` of a switch on record, by
  its id or by the key of an open switch, no longer replaces it unseen. `moxi rounds
  verdict` still records the verdict, and names the switch with the old and the new
  text and the `moxi rounds switch ROUND N<n> --how TEXT` that puts the old one back,
  quoted for the platform's shell; the same text, or a difference in white space alone,
  says nothing. `moxi rounds show` gives the earlier text and the report under an open
  switch so changed (`how before: ...   replaced by: ...`), and `--json` gives it as
  the switch's `how_replaced`, until `moxi rounds switch` states `how` again.
- The merge queue's carry makes a batch's merge onto the moved target once and keeps
  it (a `carry merge` record): after a machine's end of its check, a lander that ended,
  a check line that wasn't clear or a carry worktree that wasn't ready, the next attempt
  checks that same commit and merges nothing. The path rule is still asked at every
  attempt, with that pass's settings. A `carry merge` between failed CI reads keeps
  their count.
- While a carry's check runs, the merge queue builds and pushes the next batch on the
  commit the target will be at once the batches before it have landed (their place):
  the carried batch's merge, or a later batch's merge onto it, made ahead. The cap
  then counts only batches whose deciding jobs still run; at a `batches_at_once` of 1
  nothing stacks. A batch on the carried batch's stack that has no place and is sure
  to end (failures listed, a refused path rule, or a merge that ends the carry: a
  conflict, a hook's refusal, a member put aside, or a third failure only on top) ends
  at once and its members are built on the merge. A failure still being counted leaves
  the batch. A batch whose base can no longer reach the target
  ends ("the merge it stood on, ... was given up"). A red batch on its lower batch's
  merge compares at that merge after a later move of the target too.
- `moxi rounds queue` says `on <id>'s merge` for a batch built on its lower batch's
  merge rather than its candidate, and while a carry's check runs its stack line counts
  the batches whose deciding jobs still run, which is what the cap counts then.
- `moxi rounds mark ROUND B<n> --done-when yes|wait --ran TEXT --saw TEXT --record PTR`
  records the lead's answer to a stage's done-when line, one `done_when.answered`
  event, where the step that would answer it is skipped or absent. A `wait` needs
  `--until` and is a waiting item `B<n>.W<k>` that holds the close; the same `until`
  later keeps that id, and another `until` is another item. The item may be marked
  `--misfiled` while the build is open. Finish's gate 12 refuses a landing whose line
  nobody answered, naming the lead and that command. The answer counts at the tip it
  was given at, and after it by the same commit rule a verification counts by. `no` is
  refused: a build whose line is not met is not ready.
- The Rounds page says a parked stage is `parked`, with what parks it in the words
  `next` and the list give: `B1, B3 parked (project's mark, record PTR)`, or `B2
  parked (level parked, kind backlog, record PTR)` for a build parked by its level. Its
  history says `park marked` for an old `hold.marked` event as for `stage.parked`. The
  feed's field keeps its name, `on_hold`.
- A push that runs past its time limit gives the command to push once by hand.
- Helper processes start with `-P`, so they run the same from every folder.
- Programs start with the environment the command was given.
- A cloud session's booking names the request it is for. A check that finds the cloud
  full gives that booking away, at its own polls, once nothing is going for the request:
  it was never sent, or its session has given its result. A booking someone is sending,
  one whose session may still be going and one that can't be read keep the place until
  `cloud_check.wait_s`. One look over the bookings reads the remote for 30 seconds at most
  and ends at the first read that fails, so a remote that hangs never holds up the
  machines' polls or lets the check's ticket go stale; the next look starts at the booking
  after that one.
- A check whose cloud is full waits in the machines' line, beside the machines named
  ahead of the cloud, and the first free place takes it. A try gives the turn back at
  once when the turn is taken or the cloud is full, and records a request only when a
  place looks free. While the cloud takes checks, full or not, only the machines named
  ahead of it are asked, and a check goes to the cloud only when no earlier check waits
  for a place there: a full cloud, a place that goes to an earlier check waiting for it,
  and another check being sent are not reasons to ask a machine named after the cloud.
  A session that ends, or a place that is taken, starts the stall clock again. A project
  that names no machines still waits inside the turn.
- `moxi rounds commission ... --kind KIND [--rank N] [--unblocks REF] [--reason TEXT]`,
  and the same four on `commission()`, give a build its kind when it is made: its guards
  run once the stage may be commissioned, and it goes in at its kind's level as the
  round's kind and the operator's answers give it (`level_asks.kind_placed`, which a
  release from parked reads too), recorded in `build.commissioned` (`kind`, `level`,
  `as_set`, `rank`, `unblocks`, `reason`) and a `build.level` line in the same append.
  A level that asks puts or names its question; under `wait` the commission puts the
  question alone and is refused. The block names the level in one line, and at a level
  that never runs how it is released; `brief` adds `level now` where it moved. A
  build commissioned with a kind has a level on record, so `finish --urgent` is refused
  for it. An answer to a hurry question now sets the level of the builds that carry it.
  `--unblocks` with a kind that names nothing, or naming the build's own stage, is
  refused, by `mark` too.
- `moxi rounds next` and `next_line` say when a job the queue re-queued runs again:
  `job X waiting: re-queued (2), runs at <time>`, `re-queued (2), due, waiting for room`
  once that time has passed, and `re-queued` for a re-queue with no time, such as a quota
  card's. They read the launcher's `requeued`, `requeues` and `requeue_at` row fields
  (launcher interface 17) where a row has them; with an older launcher the line says the
  job's plain state as before. Each job in `next --json`'s `jobs` gains `requeued`: None,
  or `{"count", "at"}`.
- `moxi rounds rule ROUND ... --build-kind KIND` records the kind of build a round's
  work is, as `build_kind` on `ruling.recorded` and `state.Ruling`; the newest such
  ruling that stands is the round's kind (`level_asks.round_kind`: the kind, the ruling,
  the level its work goes in at and the ruling that agreed to it). The kind's guards
  that need no build run first. A kind whose level asks puts its level question for the
  round in the same append. Words of the new `defaults.hurry_words` setting in the
  ruling's words (`--said`, the ask included) or its sentence, beside a kind at the plain
  level or lower, put a hurry question (`kind:decision`) offering the levels above with
  what each costs; its answer sets the round's level, and choosing a level that asks is
  a yes to it.
  Refused on a project, with `--standing`, an act, a decision, a switch, an answer to a
  level or hurry question, and on an ended round.
- `moxi rounds mark ROUND B<n>|PROJECT --park|--release` parks a stage or a project, or
  releases it, with `--record PTR` or `--reason TEXT`, as the new `stage.parked` log
  event. A stage's own mark wins over the project's, and a commission releases the stage.
  `next`, the list, `show` and the page name what parks a stage, and `show` lists each
  mark in the round's history. An older rounds ignores the marks and shows none. A stage
  with an open build is parked by its level (the level that never runs), which `on_hold`'s
  read, `next`, the list and `show` now name (`level parked`); its release puts it back at
  its kind's level, or the level it had before. A mark that takes a build out of that
  level starts its repo's lander, a kind or level that runs on a stage a park mark covers
  writes the stage's `released` mark (a rank alone leaves the mark), and a build parked in
  a running batch is told `finish --leave`. `build_levels` gives the level that never runs
  for a stage with no open build that a park mark covers, and None for a stage whose
  build finished, as the list reads it. The index is derived again.
- A check that waits to be sent to a cloud session carries its build's urgency level and
  rank, so an urgent build no longer waits behind plain ones for the project's turn to
  send; its ticket moves when the level changes while it waits, and leaves the line while
  the build is parked. `moxi rounds check --first` now counts there in a project with
  `check_by = "cloud"` and no `check_places` too. A ticket with no level stands at the
  plain level.
- The notice timer's pass names each repo whose lander notices it had to leave to a
  later pass, with the error, once a pass, where before it skipped the repo and said
  nothing.
- With `notices.timer` off, each lander pass tries again the Landed lines and the small
  fixes' messages (a round opened with `--broken` among them) that comms couldn't take
  yet, as when the command ran inside a session, each within its bound. Before, only the
  timer's pass did, so with it off they ended unsent.
- A full run of the target's head that the lander did not push, such as a nightly one,
  is read to its end once the lander has read it going, also after the target moved,
  and its `green` or `red` is recorded; the lander stays for it. It stops waiting when
  its read says no run is there or a newer full run of the target is read first, so an
  older result never turns a newer one.
- When the target moves while a batch's CI still runs, the lander asks the carry's path
  rule at once: a batch whose change meets main's, or main's change holds a shared path,
  ends there as `the target moved` and is built again without waiting for its run to go
  green. A batch the rule would carry, one of a red batch's groups, or one the rule can't
  be read for, waits for its run as before.
- The lander's carry and local check worktrees run the first of a project's
  `generated_files.commands` before a check when the commit's lockfiles differ from the
  ones it last ran with there, so a batch that changes web files is no longer refused
  for a worktree with nothing installed. An install that fails holds the check to a
  later pass and keeps the batch and its run.
- A driver: rounds runs the steps of a build that need no judgment by itself, through
  the verbs that own them, as `next` names them. With the new `defaults.drive` on (off
  as shipped) it writes the check brief and queues `verify-build` once the newest
  hand-in at the tip reads `state: done`, queues each fix below
  `defaults.drive_fix_passes` (2) passes on a stage with no slices, and queues each
  re-check; with `defaults.land_command` set (empty as shipped) it marks a ready
  `finish` for the queue with no brief, and `queue_work` gives that row the command,
  filled for the build, and its tip (a queued `finish` with no brief is refused where
  `land_command` is empty). It leaves a step a person marked or named, or an open job
  carries, and a build claimed since its commission until the queue run that claimed it
  ends (a `drive.ended` carrying the claim's `launch`; a claim by hand holds until a
  `--worker none` of the step); queues one job per step at one tip; and records
  `drive.did` and `drive.ended` under the actor `driver`. It runs the self-start too,
  whose ready line, with `drive` on, says what the driver takes from the hand-in. Woken
  after a finish, after `verdict`, `hand-in`, `rule` and `drop` where `drive` or
  `land_command` is on, at each pass of the
  round notice timer, by the sweep (`drive.sweep_minutes`, 30) and by the new `moxi
  rounds drive [ROUND] [--dry-run] [--json]`, at most `drive.per_tick` (4) rounds a call.
  A build or fix job that ends with no hand-off file is handed in from its build report's
  `## Hand-in` section, else from the end's own state. The read API's interface 14 adds
  `drive_due(ended)`, for the launcher's queue.
- `next_line`'s `driver` is true where the driver queued the step at the tip and no job
  carries it yet, which makes `needs` `none`; a step whose key a job's end spent names
  the job and how to free it.
- `finish` exits 75, not 3, when a round's lock holds it out before it recorded anything
  or ran an action, the merge queue's join and leave included, and when another finish
  running on this machine holds the repo's finish lock; another machine's holder, or a
  ref in no format it reads, stays exit 3.
- A lead's or the queue tender's session starts with a few lines of its rounds, through a
  new `start` row on turns: each round's next step (its `next` line), what landed or
  failed since the seat's newest handoff (else in the last day), and for the tender the
  queue notices that need it and how many rounds the queue carries. The lines end within
  70% of turns' `listen.wait_ms`; what wasn't read by then says so. turns asks it only
  with `rounds` on its `start.order`, which ships without it. New keys `start_lines.max`
  (8) and `start_lines.rounds` (5). `moxi rounds list --lead NAME` keeps the rounds
  listing to one lead's rounds.
- `moxi rounds hand-in ROUND B<n> FILE [--job ID [--run N]]` records a build or fix
  pass's hand-in (`build.handed_in`): the block of a hand-off file or of a report's last
  `## Hand-in` section (`state:`, then optional `left:` and `owed:`), and the count of
  the files the build changed, read from git at the tip against the merge-base with the
  target, less generated files and one-line edits, binaries counted. A typed `files:`
  line is kept apart, not read as the count. `next`'s `verify-build` group, `show` and
  the check brief print the newest hand-in; `next` names the command while none is at
  the tip. The build, fix and merge briefs' stop lines name the hand-off's keys in one
  sentence, and the build and fix briefs ask for the `## Hand-in` section.
- `rule` flags a `--text` sentence that holds an entry of the new
  `defaults.widening_words` setting (scope and time words such as `standing` and
  `from now on`) that neither the operator's words nor the ask hold: the ruling is
  recorded with them as `widens` and one warning; `--answered-by` carries them.
  `Recorded as`, `show`, the round note and `rulings.md` print a `widens:` line.
- `moxi rounds next` reads the launcher's queue once for a round with an open build:
  each group of such a stage lists the open queue jobs of its step and those that
  failed since the build's commission (`jobs`; `queue: job X running`), an open `fix`
  job makes `verify-build` wait, and a stage whose check waits while its re-check is
  ready gets a group for each, which `queue_work` now gives. Without the launcher, or
  where it can't be read, `next` says `queue: not read (...)` once and nothing else
  changes. Interface 13 adds `next_line(name, stage=None)`, one line of what is next
  and who must act. The notice pass reads the queue through the same reader.
- rounds' page says under each open build's line when its builder started and how long
  building usually takes in its project, from rounds' own logs: `usually built in` a
  repo's range once it has 20 build times, else for a project that tracks fewer than
  1,000 files `a guess: built in 5m to 45m`, else `usual time not known yet`; once handed
  over only the start, and with no start on record when it was commissioned. The phone's
  list, a round's sheet, the Key and the placed round block show them too. The board's
  `usual` entries gain `guess`, and `gitreads.Git` gains `file_count`.
- The watched-paths guard sees Antigravity's `write_file` and `edit_file`. Grok's writes
  aren't seen, since the names of its write tools aren't known.
- `moxi rounds mark ROUND B<n>` takes `--kind KIND [--unblocks REF]`, `--level LEVEL`
  and `--rank N`, with a required `--reason` and an optional `--record`: a lead or the
  operator, never the build's own builder, sets the open build's kind and the level it
  gives, its level, or its rank, after the kind's guards, with one `build.level` line.
  `--rank N` alone keeps the urgent place in the merge queue of a build marked urgent
  before levels. A member waiting in the merge queue moves at once with a queue `level`
  event; one in a running batch stays at the level the batch was built with until the
  batch ends, and the mark names that level. A level that asks puts one
  question for the round and level (tags `urgency`, `level-ask`, `kind:permission`;
  `about` `level:<name>`; options a and b, and the reason it has no recommendation), or
  names the open one, and the level's `unanswered` decides what the build takes until
  the operator answers; under `unanswered = "wait"` the mark says to mark again after a
  yes. The operator's answer sets the level of every build it was asked for
  in the same append, and moves those waiting. `build.level` gains an optional `asked`.
- `moxi rounds rule ROUND kind:KIND` opens a configured kind that declares
  `needs_ruling` to the round's builds; `revoke:` takes it back. `corrections.KINDS`
  gains `a kind opened`.
- `finish --urgent` is refused for a build with a level on record, with the `mark
  --level` fix.
- A build with an urgency level on record joins the queue with it at every join, its
  `level`, `as_set` and `rank` in the queue file and in `queue.join`, and `urgent` false.
  Every check ticket carries the build's level and rank, and the check line stands by them
  after the landers and before priority, so `line --first` and `check --first` raise a
  ticket among its own level and rank only. The check of a parked build is refused before
  anything runs; one already waiting leaves the line until the build is released, then
  takes a ticket again. `check --here` is a second name of `check --urgent`.
- A verdict recorded inside a launch carries the launch's request id, and the read API's
  `launch_results` says, for each launch that claimed a step recording its own result or
  was queued for one, whether that result is recorded.
- A correction sent from rounds' page (`Not what I said…`) by a page signed in at the
  operator's own terminal, which ui's person mark (ui interface 4) shows, and one sent
  through the connector's `answer` tool go to the lead with a command that records at the
  act that brought them, `--said SAID --supersedes C<n> --record
  page:rounds/<act id>@<time>` (or `page:connector/...`), the same in the message and the
  receipt, so it records as printed once TEXT and SAID are filled in. A correction from
  a page without the mark gets no command: the message, the receipt and the row say how it
  can still count, and the page offers `Not what I said…` again. Through the connector,
  `said` is the quote SAID stands for, for a correction and for the user's words on a
  question; a differing `words` is shown as the app's own wording, and `words` alone is
  quoted under a line saying it is no exact quote.
- rounds prints a command for the operator's words only in a form `moxi rounds rule`
  takes. Words on an item that is no question (a decision, a job, a switch), from rounds'
  page or the connector's `answer` tool, get the command for a plain ruling at the act
  that brought them, `moxi rounds rule ROUND --text TEXT --said SAID --record
  page:<door>/<act id>@<time>`, whose TEXT names the item, which stays open; from the
  page, only a request with ui's person mark gets it, as for a correction. Words on an
  item of an ended round get no command, and say why. A correction of a ruling that no
  second ruling replaces (each kind of `corrections.KINDS` whose `again` is False) gets
  no command, and the message and the receipt give the reason and the way on; for a
  taking back, the act's pointer to rule again what it took back.
- With `batches_at_once` above 1, the merge queue stacks the next batch on a batch whose
  one rerun has started once every job still open in it was red or cancelled before,
  instead of waiting for the rerun to end. A rerun that reads red, or one with a job open
  that had no verdict yet, still keeps the stack off it, as does a red local run. If the
  batch below then ends without landing, the batch on it ends and its builds wait again
  at their places, as when a member leaves the batch below.
- A batch may also stack on a survivors group, what is left of a batch a member left, by
  the same rule; that group then counts against `batches_at_once`. The halves of a hunt,
  a suspect, a confirmation and every other source group, and a survivors group of a
  hunt, still run alone.
- The operator's words under a ruling say where they came from: `said (typed): ...` for
  words whoever recorded the ruling typed with `--said`, and `said: ...` for words copied
  from a comms message or kept before rulings said which. The mark shows in what `rule`
  prints, `show`, the round note, `rulings.md`, the commission block and `next`'s
  `changed since your block` lines. `show --json`, `next --json` and `search --json`
  carry `said_from` beside `said`.
- A command rounds prints for recording the operator's words at a comms message holds no
  `--said SAID`, since `rule` copies the words from that message: the command in the
  message that tells an agent of an answer or a reply, the fix of a question marked
  answered already, a reply's mark that failed, and the command for a correction or own
  words that the page sends with its message as the pointer, with the text around each
  saying so. One at any other pointer keeps `--said SAID` and its line. With comms not
  installed, the command a correction is kept with, and the one the page's tray shows,
  read `--text TEXT [--said SAID unless PTR is comms:<digits>]`.
- The board's value says how long building usually takes: each line serves its open
  build's `building`, when its builder first claimed it and when it was handed over, and
  the board serves `usual`, each repo's range of its newest 40 build times, from 20 on,
  worked out from the logs the index keeps, with no setting. `moxi rounds claim
  --no-session` records the claim for a builder working where this machine can't see it,
  run once by whoever starts it, so its build has a start.
- A project can say which machines its checks run on, and in what order: `check_places`
  lists `"here"` and the names of its lanes. A check then goes to the first of them that
  fits the build and can start it, so a project can use its lanes before this machine. A
  lane's new `packages_max` and `not_packages` keep a build off it by the packages it
  picks. A build that fits no place is refused with each place's reason. All three ship
  unset, and a project without the list is checked as before.
- In such a project one check at a time runs or waits for a build. A second one waits for
  the first, and for a run left behind by a check that was killed; with `--first` it raises
  the first one's ticket. A result another command records while a check waits ends that
  check, which exits with the run's own code. `--local` runs the check on this machine
  whatever the order, as `--urgent` does and `--lane` on a lane. `--no-wait` is refused
  while another check of the build runs or waits. A check whose line hasn't moved for six
  hours exits 75.
- A run's record in such a project names each place passed over with its reason
  (`passed_over`), and the record of a full check says so (`full`) in every project.
- A project checked in a cloud session can name the cloud as one place among its machines:
  `"cloud"` in `check_places`, with `check_by = "cloud"` and `cloud_check.start` set. A
  build outside the cloud's `packages_max` and `not_packages` then goes to the next place
  that fits, a lane included, where it always ran here. A cloud with `at_once` sessions
  going is waited for, beside the machines named ahead of it. A cloud that takes nothing is
  noted for the whole project: its checks wait for their machines meanwhile, one at a time
  tries again, and the rest follow in their order.
- In such a project a check starts no session beside a whole check on record at the tip, and
  makes no more than three requests there; `--again` goes past both. A plain check never
  sends: it reads once what a session left, or records the request. `--lane NAME` works for
  a cloud-checked build, `--first` counts in the cloud's line too, and `--no-wait` is
  refused beside `--wait` and `--if-due`, unless with `--local`, `--lane` or `--early`. A
  check with only the cloud left exits 75 when it
  took nothing for `cloud_check.wait_s`. A project without the list is checked as before.
- In a project with `check_places`, a check that a place cuts goes on to its next place in
  the same command: a run ended for memory, at its time limit, by a signal or with exit 75,
  a lane lost mid-run, and a cloud session with no usable result. The cut is recorded as a
  `check.unfinished` with its `place`, `cause` and output, never as a red. A place that cut
  the check is used up at that tip, after a second time for a signal, a lost lane or a silent
  session. With no place left the check exits 75 where one may start it later, 3 where the
  cloud needs a person, and 1 where all are used up, with each place, its cause and the ways
  on. `next`, `show` and the board say the same, and `check_due` reads such a tip as failed.
- There the lead of a build is told once when its check passed only after a cut that may be
  the build's own fault. The queue's owner is told once a day of each place that lost a check
  or needs a person.
- A merge queue batch's local check (`ci.local`) runs in the background, in a thread of
  the lander and a worktree of its own (`.queue-local`), so a check that waits for its
  place in the machine's check line, or runs, no longer holds the lander's pass: the
  other batches are read, built, pushed and landed meanwhile, and only that batch waits
  for its result, which the next pass records. A batch with no result, or one red
  result, owes its check and lands nothing; a red one is started again at once. Each
  start is recorded (`local check`), and each end that gives no result too (`local check
  ended`, with `why`). The lander keeps one of its runs in the check line at a time: a
  newer batch's check gives way to an older batch's local check, check at the base,
  carry's check or focused retest, and starts again later. An install update ends a
  waiting check and lets its ticket go before the lander's lock; the next lander ends a
  check an ended lander left. `moxi rounds queue` names a check that waits or runs. A
  critical hold ends a running batch whose check has not passed yet, and its check.
- The lander reruns alone, at most twice, a job still red after a red run's one rerun
  that ended cancelled in its attempt before, before it lists failures or halves.
- A green check lasts as long as what it checked. The newest whole check at a build's tip
  now decides, on this machine, on a lane or in the cloud and by either `check_by`, for the
  check step, finish, join, the read API's `check_due` and what `show` and the board
  print. So a lane's green still counts after the lane's words change or the lane is
  removed, a green here after the check's `workers` or `memory_mib` change, and a green in
  the cloud after the project goes back to `check_by = "local"`. A later red at the same
  tip now also ends a green from the cloud. A green here still ends when the project's own
  `check.scoped` or `check.command` changes; `check_due` then reads due, and `moxi rounds
  check --if-due` runs the check again, or asks the cloud afresh in a project checked
  there. A run that
  was cut (its time limit, memory, a signal, exit 75) hides no earlier result. Every
  `check.ran` names its `place`, a run here also the words it was declared with
  (`declared`), and a build's `check` in `show --json` its `place`; records without them
  are read as before. A check by CI is read as before.
- A command rounds prints with `PTR` for its pointer, in `next`, `show`, the board's data,
  the round note and the fixes `rule` names, writes `--text TEXT [--said SAID unless PTR
  is comms:<digits>]`: beside a comms message `rule` copies the operator's words from it
  and refuses `--said`. The fixes that name `PTR` in a sentence say it is the pointer given
  to `--record`.
- The rounds notice pass lists the stages that read ready with nobody on them. A stage
  of an open round whose commission reads ready, with no build, recorded start, open
  queue job or hold, keeps a `ready` row in `stalls.jsonl`; once it has read ready for
  `defaults.ready_notice_days` (new, 7, 0 through 90, project-overridable; 0 sends no
  list), the queue owner and the round's lead are told it once, in a list sent at most
  once a day to each. `moxi rounds list` shows each such stage on its round's line, and
  its JSON row has `ready_stages`. `moxi-rounds-notices --ready-list` prints what a pass
  would send, and to whom, and writes nothing. `notices.tell_stalls` switches it too.
- The next `moxi rounds fold` of a design needs an `[[exists]]` row naming every build
  stage it still has to finish: for each mechanism the design adds, the existing code or
  command that does the same or nearly the same (`found`, paths read at `exists_at`), and
  whether it is reused, extended or built new and why. A design already verified gains
  its rows with `fold --records-only --record PTR`. A full design pass over a version
  with rows says `exists = "searched"` in its report, and a finding of what the rows
  missed is major with `missed`. A project turns the rows off with `exists_check =
  false` in its `[projects.<key>]` table.
- rounds' guards file names, beside `GUARDS`, the settings the watched-paths guard's verdict
  depends on (`SETTING_KEYS`): its switch, `watched_paths_guard.enabled`. turns reads them
  to carry the guard to a Claude Code cloud session; a turns that knows no `SETTING_KEYS`
  loads the file as before.
- The failures of a red run, for the lander and `moxi rounds check --systems`, are read
  from each failed job's own log by its id, one after another within the read's one
  bound; a run whose failed jobs don't all have an id is read by
  `gh run view <run> --log-failed`. A job concluded `startup_failure` whose log
  the host doesn't have counts as failed with no test named.
- The lander holds a critical hold while a member at a level that runs alone is in the
  queue: no other batch is built, each running batch is let finish when its CI left is
  under the new `let_finish_minutes` (10 by default; 0 to 240) or else ended with its
  members back in their places, and the target's full runs are put off but for those the
  alone batch needs. The queue file records the hold's start and lift (`critical hold`)
  and each decision (a `held` run); each `read` run carries its time (`at_s`); the owner
  and director are told of the start and lift, and `moxi rounds queue` shows the hold.
- `moxi rounds quiet [--patience-minutes N] [--give-up-minutes N] -- COMMAND ...` runs an
  install update only while no check, pre-check part, finish, verdict or lander pass is at
  work. It waits 30 minutes before it holds new work back, and after 180 minutes exits 75
  with nothing run. A run holds an update off from the moment it has its place until its
  result is on record, on this machine or a lane; one that only waits holds none off, and
  starts itself again after the update. A carry check that ends meanwhile is recorded
  first, so it isn't run twice. An install record left `updating` for 10 minutes with no
  update running is read as `failed`, and is named once on stderr.
- In a job of the launcher's queue, a pre-check part that `check --if-due` runs leaves the
  queue's command count while it waits in the check line and is back in before it runs, as
  the check does; and a check that waits for a cloud session of the project's own lanes
  leaves it at its first wait. A check sent with `--lane` stays in the count, as before.
- A project can keep its small fixes on a list and have group builds take them:
  `moxi rounds fix add`, `list`, `group [--open]`, `back` and `off`. A group is one round
  in the flow `fix` with one build for several fixes of a package. With `small_fixes =
  "grouped"`, a round in a flow with no design step is opened and commissioned only by a
  group, or with `open --broken use|data|landings --proof PTR` for something broken now,
  which `show` and `list` show and the project's lead is told of; the notice timer's pass
  makes the due groups by itself. Five new keys: `small_fixes`, `small_fixes_files`,
  `small_fixes_most`, `small_fixes_least` and `small_fixes_days`. A commission goes by
  the project the build is in, whichever project's round it is made from. `moxi config
  set` and `unset` refuse an agent that would set `small_fixes` back to `"any"`, or have a
  group made of each fix alone (`small_fixes_least` 1, `small_fixes_days` 0); the person
  at the keyboard can. While `notices.timer` is off, `moxi rounds list` and the doctor name each due group with the
  command that makes it.
- A ruling with a `comms:<digits>` pointer takes the operator's words from that message:
  `moxi rounds rule` reads comms' `operator_words` (comms interface 8) before it locks
  anything and copies them as `said`, and the event records `said_from` (`message`, or
  `typed` for a `--said` given with any other pointer). A `--said` beside a comms pointer
  is refused; a ruling given with `--text` whose message carries no words that count is
  refused with the cure for its cause; a pick, a switch's answer or an act on the process
  is recorded without them and with a note; a message rounds can't read refuses the
  ruling. `--answered-by` carries the earlier ruling's `said` and `said_from`.
- rounds can send a project's cloud checks itself. With `cloud_check.start` naming a cloud
  task, `moxi rounds check --wait` and `--if-due` ask for the check, push the tip to the
  check's branch, start the task, wait for its result and record it; `at_once` bounds the
  sessions going at once and `push_env` sets variables for that push alone. One request
  starts at most one session, held by two new records, `check.sending` and `check.sent`.
  There, `--again` records one request and ends, and is refused beside `--wait` and
  `--if-due`; an end worth running again exits 75. A waiting check holds no update of the
  install up and starts itself again after one. It needs the new `cloud` extra and the cloud
  release that offers interface 3. The README gives the task's contract and a prompt to fill
  in. With `start` empty, its default, a check does what it did.
- The rounds notice pass tells work that started and then sat free, once it has been
  untouched for `defaults.stall_notice_minutes`. A stage nobody has taken up is not a
  stall. The queue owner gets every stall of a pass in one message, and each round's
  lead gets its own, once; a lead who is the owner is told once. Where comms offers
  the heads-up, the subject is `<round> <stage> stuck at <step>`, or `N stages stuck`
  for several. The record is `stalls.jsonl`. `notices.jsonl` is no longer read or
  written and may be deleted; it stays declared so uninstalling rounds still removes
  it. `moxi rounds list` marks a stage whose only jobs have been held for over 3 days
  (`job held since DATE`) and sends nothing for it. With the launcher installed, the
  pass reads its jobs through interface 7; an older launcher tells no stall and ends
  none. Every message of a pass is written before the first is sent, and a stall
  counts as told for each recipient apart, so a pass that stops part way tells each
  recipient once. The pass row confirms the stalls still free, so `stalls.jsonl` gains
  a stall's row only when its step changes, and a pass folds the record once. A job or
  session folder spelled in another case holds the work on macOS and Windows. The
  stalls and held jobs of a round that ended or is no longer listed end. An install
  that is behind still gets one notice per prefix, host and step owner, and its steps
  are not stalls. The pass that tells reads each repo's open builds once.
- `moxi rounds queue` says under each queue how many of the repo's builds aren't
  completed, started or not, and in how many rounds; the started ones by step (building,
  being fixed, in checks, waiting to land, quiet); and how many are new, landed and
  dropped since a time, with the sum that bridges the two and whose the builds started
  since are. `--since` sets the time (6 hours back by default), and `--json` prints the
  figures alone, as data.
- A checker sends each open finding of a build or step report where it goes: `goes =
  "fix"`, `"design"`, `"question"` or `"later"` (never `later` on a blocker or a major).
  A new `fix` step of a stage, after `verify-build`, is ready when a report sent the
  build back with code fixes only, and `moxi rounds next` prints the command that writes
  the fixer's one brief, `moxi rounds brief ROUND B<n> --role fix --report R --goes
  fix`; it waits on the lead while the report also holds a design change, a question or
  an untagged finding, and no re-check is asked for until the fix moves the tip. `moxi
  rounds show` lists the findings left for later. A `fold-first` verdict recorded before
  the key has untagged findings, so its fix and re-check wait on the lead until a commit
  or a new report.
- A build stage says what can be run or seen once it does what it is for: `done_when` in
  its `[[stage]]`, with `touches` and an optional `done_run`, and a round of two or more
  builds a `done_when` of its own. `moxi rounds check` runs a stage's `done_run` as the
  `done-when` step once its check passes, a build report and a retrospective answer the
  rest in `[done_when]`, finish's new gate 12 waits for the answer at the tip, and gate 2
  also waits while a rejected decision of the build owes its fix.
- A lane's session asks ssh to end (SIGTERM) when it doesn't end by itself in its time,
  and kills it only if it is still there after machines' `SSH_END_GRACE_S` (3 s where
  machines offers no interface 2), so ssh closes its connection and the far side's session
  goes at once; a second interrupt does the same and is still raised.
- A write whose update of the index found it locked by other commands writing tries once
  more, waiting up to 2 s, before it warns that what is kept was not brought up to date.
- A removal's walk of a folder is the core's (`moxi.owned.mount_points` and
  `tree_problem`); `removal.mount_points` and rounds' own copy of the mount table are gone.
  An entry whose error gives no reason is now named with the error's own words.
- The lander keeps each run's attempt in a cancel of a red read, and the built-in `status`
  command asks gh for `attempt`. A run read at a later attempt was run again by hand: it is
  not held as being cancelled or cancelled again past the bound, and its own result counts.
- A changed path whose name is not UTF-8 is read with each odd byte written as `\xNN`, so
  a cloud check's result commit that also adds such a file reads as unusable and names it,
  where every read of it ended in a traceback.
- `moxi doctor rounds` names a queue file it can't read in a `warn` row `queue <repo>`,
  with the file, the line and the way back: a line that is not JSON, JSON that is no
  object, or bytes that are not UTF-8 (`queue_file.bad_line`). It goes on with the other
  queues and rows, where it raised before and showed one `fail` row for the module. The
  lander still stops at such a line.
- The doctor's `check lock` row reads who is first in line, and what holds it, as the
  line's own poll does (`check_line.front`): a stale ticket is passed over, the window
  after a whole check orders the line and is named when it holds a whole check back, a
  lander's ticket leaves out the places of pre-check parts and held commands, and the
  gate before any start (the free memory floor, the load and the spacing) is named, with
  no place held too.
- A run that has just started no longer reads as gone: in the instant of its exec its
  environment can read empty, which says nothing of its tag now, and a run seen only by
  its tag reads again those that read empty. The check line could give such a run's
  place away.
- The doctor's lane probe runs a project's preflight lines in a tree of its own, made
  from the branch a send named last, when the lane holds one repository of the project,
  and removes it after; else in an empty folder, where a line that exits other than 0 is
  said not to be tried, in place of a warning that a working lane is broken. The answer
  gains `preflight_where`; an older doctor or far side reads as before.
- A signal that comes while a change to the check line takes or lets go its lock, a
  Ctrl-C included, is raised once the change is over, in every command that waits in the
  line. A Ctrl-C at that moment could leave the lock taken, and the command then waited
  for ever, its place still held. `moxi rounds line --hold` sent a signal then still
  exits 128 plus its number and leaves no ticket.
- A project with no shot runner of its own can set `render.command` to `moxi ui shots`
  (moxi-ui), whose index `moxi rounds render` takes as any command's. The README's "The
  render index" points to the line to copy.
- A check in a cloud session whose result says it didn't run to its end is recorded as a
  new `check.unfinished`, never as red: an exit other than 0 and 1 with no failed test
  named, or an exit of 0 or 1 with nothing named that failed. It ends its request, meets
  no gate and takes no green away; the check step stays owed, and `next`, `show` (a build's
  new `check_unfinished`) and the check itself say why and name the ways on. Every other
  result that isn't green stays red.
- `cloud_check` takes `packages_max` (0, no limit) and `not_packages` (none): a build whose
  `check.pick` holds more packages, or one of those named, is checked on this machine, as
  `check --local` checks it, whether or not `--wait`, `--again` or `--if-due` is given. So is a
  build whose pick holds no package, whatever the two say, since a cloud result that names
  no package is never green. A project checked in the cloud that declares a pick now runs
  it at each check there; one that fails says so, and the check goes to the cloud.
- `moxi rounds check --if-due` on a build checked in a cloud session waits for the result as
  `--wait` does, and first yields to a run on record at the tip. It only asked before, and
  exited 1. After a check that didn't finish it says so and asks for nothing. With `--again`
  it does what it did.
- The watched-paths guard covers Copilot's `Write` and `Edit` and Muse's `write_file`
  and `edit_file`. It reads the file from `path`, with `file_text`, `new_str`, `content`
  or `replace`.
- The lander orders and takes queue members by level, from a join's `level`, `as_set`
  and `rank` or a new queue `level` event: a member at a level that runs alone by
  itself, only while no batch runs (its batch recorded `alone`); then members marked
  urgent with no level, as before; then the batched levels in level order, rank and join
  order; never a member at the level that never runs, which keeps no lander running and
  no doctor row. While paused, only urgent members and levels that land while paused are
  taken. Stacks and batches beside a hunt never take a member that runs alone, and a
  source group of others leaves it, and one that never runs, to wait at its own join
  line.
- Read API interface 12: `check_due` answers `check-waits-verdict`, read last, where the
  project's check table sets `wait_for_verdict` and the stage's verification does not
  count at the tip, and every answer carries `early`, true with that reason where
  `precheck_before_verdict` names any part. With `wait_for_verdict` off or left out,
  every answer reads as before with `early` false. Interface 4 is still offered.
- The machine's check line reads each check's own figure: with `check_lock.by_package`,
  a run with no recorded estimate needs its declared `memory_mib` plus the two headroom
  figures, and a held run with no `expect_mib` is expected to reach its `memory_mib`
  (interface 3's `check_runs` reads the same), `need_mib` only standing in for a run that
  declares none. With more than one place, a whole check that fits starts ahead of runs
  that wait only on their own memory, workers, disk or pressure, and of pre-check parts,
  plain pre-checks and held commands waiting their turn behind them (`check_lock.pass`, on
  as shipped, and `check_lock.pass_max_s`); each waiting ticket writes why
  (`waiting_on`, `waiting_since`).
- A round's log takes a `build.level` event (a build's kind, level and rank, what the
  level declared when it was set, why and who set it), and `queue.join` a `level`, `as_set`
  and `rank`. Once a build has a level on record its urgent mark counts for nothing:
  `show`, `next` and `queue` no longer say it stays urgent. A build that already waits in
  the queue as urgent keeps its place and its `urgent` word.
- `moxi rounds check --if-due` runs every part a build's pre-check still owes, then the
  check, so one job takes a build through both. With `wait_for_verdict` in a project's
  check table it runs only the parts `precheck_before_verdict` names until the build's
  verification counts at the tip; `--early` runs those alone and never the check, and
  `check --first` puts a run's tickets ahead of the waiting checks of its own level and
  rank. Each part holds one place of the machine's check lock, on a memory figure of its
  own and with `precheck_workers` test workers, and so does a plain `moxi rounds
  precheck`, which took no place before. `moxi rounds line --hold` runs a command of your
  own in a place. A lander never waits for a part or a held command.
  `check_lock.start_spacing_s`, `load_wait_max_s`, `start_free_mib` and
  `hold_spacing_max_s`, all off, space the line's starts by the machine's load while the
  run started last holds its place, and hold them while memory is short.
  `check_lock.between_checks_s`, also off, gives the parts, plain pre-checks and held
  commands a set time after a whole check ends to start ahead of the next whole check
  waiting, ending early when none of them can use it.
- A check in a queued command job of the launcher tells the run queue when it waits
  for the check lock and when it runs (launcher interface 8), so with the launcher's
  `queue.run_waits_max` above 0 it waits outside `queue.commands_max`. It first tries
  for a place at once, and once it holds one it rejoins the count before its command
  starts; a lane's placement it can't take for a full count is asked again after 30 s.
  With the launcher's caps at 0 (their default) a check prints and does what it did.
- `finish`, and the lander's finish of a queue member, now opens one question on the
  project's list, `P<n>`, the first time a build finishes with web files under a repo
  key whose commission recorded the render judge on and no `render.command`. It names
  the round, the build, its tip, the web files it brings to the target, their pages and
  the address of the README's "The render index", offers `command` and `off`, and is
  written before `finish.done` in the same write, which now takes the project's lock
  too. A later build under the key opens none, whatever became of the first, and the
  finish prints `render:` with what it did. `question.asked` gains an optional `about`.
- The lander no longer waits on a red batch's comparison head that it can't push: once
  the target has moved past it, every push of it was refused and no run shows there, the
  batch ends as moved and is rebuilt on the target's tip, keeping its role. The notice
  for a head given up after a refused push quotes the refusal and names a push by hand
  only while the target is still at that head.
- Urgency levels and kinds of build are configuration: `[levels]` (shipped: critical,
  priority, normal, low, parked) and `[kinds]` (seven kinds, each giving a level and a
  starting rank), each replaced whole by a table of your own. `moxi config rounds check`
  refuses a table that breaks a rule, naming the rule, and notes each open build whose
  recorded level the config has since changed. The read API's interface 11 adds
  `levels()` and `build_levels(stages)`.
- Each command a check runs (the check, `ci.local`, a lane's run, the lander's candidate
  runs, a pre-check part) gets a `PYTEST_DEBUG_TEMPROOT` folder of its own (`mxc-*`, in
  the caller's root, the system temp folder or `/tmp`, whichever first is short enough for
  a test's Unix socket), removed when it passes and kept when it fails (the newest 3), so
  concurrent checks can't remove each other's temp trees.
- The self-start passes over a stage that is parked, including a park marked after
  the pass first read the stage, after commission but before its queued mark, and a
  start cut off after commission. If the project's log cannot be opened or parsed, it
  starts nothing in that project and continues with the others. A release lets
  its next pass proceed, and a hand commission or queued mark still works.
- Open install steps belong to the project's director, or the round lead when no
  director is set, and no longer appear as work waiting on the operator. A Landed line
  leads with its not-installed clause; an installed run sends one `Installed:` summary,
  naming each closed stage with the source commit that carries it, and no redundant
  `On:` line. The stall timer sends one notice for each install that
  is behind to each director (or round lead) who owns a step there, listing every
  missing stage and, across projects, whose each is. It does not send again for an
  owner's later landings until an installed run brings the install current.
- A round whose stage needs another round's stage no longer folds that round's log again
  for every need, step and past event in one call: `moxi rounds next` on such a round at
  its retro took minutes and now takes seconds. A fold no longer copies each frozen
  version's design block. The read API offers `reading()` (interface 9).
- `moxi rounds brief --role build` writes one brief, `brief-<b>-build-<n>.md`, holding
  every line of `--slices` in order, where it wrote one brief per line. Its stop line has
  the builder commit each slice and hand off between slices, once the session says the
  context passed its mark or where the next slice works in another area. The stage's base
  brief, a split fix and a merge are written as before.
- A render's lock wait no longer gives up a few ms early on Windows under Python 3.13
  and later.
- A lane that can't be reached is told with ssh's own words again on a loaded machine:
  rounds reads ssh's stderr to its end before it says why.
- One unreadable queue file no longer ends the notice timer's pass. The timer skips that
  repo until the next pass, then continues retries for other repos, Landed lines and the
  self-start.
- `notices.tell_stalls` (true by default) turns off the stall part of the notice timer
  alone. While it is false the timer closes install steps, retries notices and starts
  ready stages, but reads no round for stalls, and `next`, the list and the page show
  none, those found before included.
- The notice timer retries a repo's lander notices only when one is owed: comms has a
  send left to try, holds a result the queue file lacks, a row was never submitted, or
  comms can't say what it keeps. A pass with nothing owed reads each repo's queue file
  and comms' record of its notices once.
- The focused retest gives a result: its report goes to a temporary folder a test run may
  write to, where rounds' state folder refused it, and a lander keeps the `TMPDIR`, `TEMP`
  and `TMP` of whoever started it. `ci.retest` takes `workers`, the test workers one run
  uses, which it declares to the check line and which fills `{workers}`; left out, it
  counts as every CPU. A batch's waits for the line add up to at most ten minutes, and no
  run starts once the retest has held the pass for twenty. A run that wrote no report is
  recorded with the name of its log. Each run now starts from its commit with untracked
  leftovers removed, and a lander whose inherited temporary folder disappears falls
  back to the system temporary folder.
- A lander pass reads the queue's record once, however many notices are kept: the lander
  keeps the events it has parsed and parses only what was appended since, and folding
  them takes time in step with the file. A notice's result is written only after a second
  look under the file's lock, and after `--drop-undelivered` only a result that reached
  someone is, so a dropped notice is not listed as undelivered again. Nothing is appended
  to a queue file that ends in a line with no line end.

## 0.1.6 (2026-12-18)

- A round's own step gets a scratch folder at `<cache dir>/step-scratch/<project>/<slug>/<step>`,
  with a `.rounds-step` marker naming the round, step, host and time. The read API gains
  `make_step_scratch(name, step)` at interface 8, its one writing call, which makes the
  folder at the first ask; a claim of the step makes it too and prints its line before
  the act line. The sweep removes an ended round's step folders through the trash, each
  with a fresh trash entry, and a marked temporary folder beside a step's place that is
  older than an hour.

- `show` and a round's note read a finished stage with an open install step as
  `landed, not installed yet: N3 (how: update this environment from /opt/app)`, with
  the step's id and how, until the step closes. A finished stage with any other open
  switch still reads `landed, still off`. `show --json` lists the open install steps
  of a stage as `install_steps`, each with `id` and `how`, and `still_off` still lists
  every open switch's id. The project's `director` owes an open install step, or the
  round's lead when that name is empty.
- A finish that lands a change under a path this environment's source record names
  records an install step with the finish. The finish completes when the record or
  the diff cannot be checked. `moxi rounds installed` marks done each open
  install step of every open round that this environment carries once its source
  record is `done`, and the notices timer does that on each pass. `mark N<n> --done`
  on an install step refuses while the record does not carry the landing, and names
  the record's commit. `--record PTR` marks a landing installed elsewhere.
- A Questions row on Home: the new `questions` component (`home_as: "row"`, `order` 150)
  reports how many questions wait on the operator, with `needs` 20, the figure `open
  questions` and one item that names the first two questions and their rounds, each
  round by its slug, or as `<project>/<slug>` once the open rounds and the questions'
  holders are of more than one project. It reports nothing when no question is open, and nothing on the phone.
- `moxi rounds render [ROUND B<n>] [--max-pages N] [--at base] [--no-wait]` runs a
  project's new `projects.<key>.render.command` at a build's tip, in its worktree, under
  the machine's check lock and `render.timeout_s`, to take the screenshots the render
  judge reads. It runs only while the build owes the render step; open findings don't
  refuse it. The command writes the shots and `index.json` into the set's folder, filled
  from the check's placeholders and its own: `{shots}`, `{widths}`, `{dark_widths}`,
  `{pages}`, `{max_pages}`, `{since}` and `{shot_at}` (`tip` or `base`). The verb checks
  the index, copies it into the round's folder as `shots-B<n>-<head>.json` and records
  `render.ran`; a run that exits non-zero or writes an index that fails a check takes no
  set and exits 1. A valid set with no page, taken while no render finding is open,
  prints `nothing to shoot at <tip>` and is the render verdict at that tip. `--at base`
  shoots the pages of the open findings marked `before` at the build's merge base, in a
  detached worktree in the scratch folder, for the judge to tell an old defect from a
  new one. The set's folder is emptied, and the base's worktree made, only once the check
  lock is held, so a run refused for a busy lock leaves the last set as it was. The
  README's new "The render index" gives the index's version 1 and every check.
- The sets live in rounds' new `shots` store, `<rounds data>/shots/<project>/<slug>/B<n>/`.
  An open build keeps its two newest; `finish`, merged or not, and `drop`, of a round or
  of a build, remove the build's folder, and the round's folder keeps the index copies.
  A folder that can't be removed is named and stays; finish records it as `kept shots`.
- With a render step owed, `next` names the verb, the judge with the newest set's folder
  and index, the report to write, rounds' criteria and the project's `render.brief`
  lines, the run `--at base`, or a fix first. A finding marked `before` asks for the run
  `--at base` until a clean base run recorded after it was marked answers its page: a
  set of the page, once a render report lists the finding after it, or the page named
  missing, at once; a failed base run answers nothing, and `next` names it with its two
  ways past. It warns when a build changes web files
  and its project set no `render.command` at commission, and `moxi config rounds check`
  warns of each project whose render judge is on with no command.
- The render settings are now documented: `defaults.render.enabled`, `paths`, `widths`,
  `dark_widths`, `pages`, `max_pages` and `timeout_s`, each also settable in
  `[projects.<key>.render]` with `command` and `brief`; a `[[stage]]`'s `render_pages`;
  and `commission --render-page`.
- A render of a round's note reads each repo's branch heads once, in one `git
  for-each-ref`, in place of one `git rev-parse` per branch for each open build, and
  writes a generated file (the note, the numbers, the register, the questions) only when
  its text differs from the file on disk: an unchanged file keeps its time and inode.
  The listing of open builds reads each repo's heads once per read the same way. The
  text of every file, and when it is made, are as before.
- A stage that names target systems is now proved on them before it finishes. The
  `ci` table takes `systems`, the full run's jobs that test each of macOS and Windows,
  and `systems_reference`, the branch of the target's reference run. Once `moxi rounds
  check` finds such a build's tip checked, it prints the git commands that push the tip
  to its proof ref, `<full_ref prefix><B12>-<branch>`, and remove it; rounds pushes
  nothing. `moxi rounds check ROUND B<n> --systems` reads that proof run on each target
  system, excuses the failures the reference run shares on the same system, and records
  `systems.read`; the check step and join's or finish's gate 3 hold until that read is
  met at the tip, whatever `check_by` is. Commission and the design's fold refuse such a
  stage when its repo declares no `ci`, its `ci.systems` misses a target system, or gh
  is not on PATH. The commission block's target-systems line now names the proof ref.
- The read API's interface 7 adds an open build's `worktree` and `scratch` folders
  to `stage_build`, each None where the stage has no open build.
- Rulings and questions carry tags: short index words of lower-case letters, digits and
  `-`, up to 8 each. `rule --tags LIST` and `ask --tags LIST` take them on every form,
  and a design's `[[question]]` takes `tags`. An answer or a pick takes its question's
  tags, then any given. No ruling is refused for carrying none; `rule` prints `tags:
  none` under a ruling of substance recorded without them. The tags are stored in the
  `ruling.recorded` and `question.asked` events, and shown by `show`, `show --json`,
  the round note and the project's `rulings.md`.
- `moxi rounds mark ROUND C<n> --tags LIST` (`mark PROJECT S<n> --tags LIST` for the
  register) sets a ruling's tags from then on with a new `ruling.tagged` event. It takes
  no pointer and is taken on a round that ended and on a ruling replaced or taken back.
  `--tags ""` takes the tags away. `rule` and `mark` note a tag new to the project.
- `moxi rounds list [PROJECT] --tags [--json]` lists the tags in use, each with how many
  rulings and questions carry it.
- `moxi rounds search PROJECT [WORDS...] [--tags LIST] [--untagged] [--all] [--json]`
  finds a project's rulings of substance in its register and every round, open, closed
  or dropped. Each word starts a word of a ruling's sentence, its tags or its question's
  sentence, case and accents folded by the core's `moxi.words`, and every word must
  match; `--tags` matches any tag given, and words or tags find a ruling either way.
  `--untagged` lists the rulings that stand with no tags. Only rulings that stand are
  found, a replaced one as what stands in its place, unless `--all`. Hits are `S<n>` or
  `<project>/<slug>:C<n>`, in log order, unranked. It writes no log.
- The index's standing items carry each ruling's kind, tags, the sentence of the
  question it answers and the rulings it replaced, and every index is rebuilt once.
- A design's block declares the ruling searches it ran in `[[search]]` (`words`,
  `tags`, `passed`). `fold` runs them over the project's rulings and stores them with
  their hits in `design.frozen` (`searches`); `show --json` gives them under each
  version. Where the project's `trace` setting is on, a round opened from this version on
  is held to them: a version passes the trace check only if it declares a search, one
  search gives words, and every hit outside the round is cited by a trace row or listed
  in `passed`. The stored result gains `unsearched`, `unread` and `unfound`. The check
  proves that much and no more; whether the searches cover the design's subject is the
  verifier's to judge. `next` prints a `search:` line at the design step.
- `round.opened` records `ruling_search: true`. A round opened before has no such field
  and is not held to the search.
- A trace row may cite a ruling of another round of the project as
  `<project>/<slug>:C<n>`. Its chain of replacements is followed in that round's log, it
  is given to the stages the row names, under its full id, it goes stale when replaced
  or taken back there, and `next`'s changed-since lines tell a build of a change to it.
  `fold` refuses a row naming another project, a round with no log, or this round by its
  full id.
- The shipped `moxi-rounds` skill tells the drafter how to search past rulings and tag
  new ones, and the verifier how to judge a design's searches.
- The rounds page's board serves each stage's `repo`, the child round it stands for,
  `after`, `needs` with how each reads (`finished`, `waiting` or `gone`) and its
  commission's `waits`, each with a `kind` and a `subject` beside rounds' own words; and
  each round's `opened_at` and frozen `versions`. The page's model reads a round as its
  design, its builds and its close, gives each build one status, and works out where
  each came from, which started together, which versions handed builds off and the
  header's summary.
- The connector provider serves two read-only tools beside `open_questions`:
  `list_rounds`, the rounds of every project or of one, open or closed, a page at a time,
  found by the starts of words in their names, reading no git; and `show_round`, one
  round's summary or one of its parts (`stages`, `rulings`, `questions`, `waits`,
  `decisions`) a page at a time. Each answer opens with a source line and a one-sentence
  summary, stays under 6,000 characters, and sends no path, commit id, login or command.
  `listing.rounds` and `checking.seen_of` take `read_git=False`, which starts no process.
- Switches reach the operator where the operator already looks. A finish that lands a
  stage with switches names them in its Landed line, `Landed, still off: <round>
  <stage> is on <target> (...). Yours: ... Lead's: ... Your answer, on or off: ... Off
  by your ruling: ... Not switches: ... (why).`, sent to every `landed_to` name whenever
  it says anything of switches. A switch recorded after its stage landed, or given a
  landed stage later, sends `Still off: <round> <stage>.` with the same groups, once; a
  mark that closes a landed stage's last open step sends `On: <round> <stage>, N1 N2
  done.`. With `landed_to` empty, as shipped, none is sent.
- A stall clock whose cause is a switch (`{"kind": "switch", "id": "N<n>"}`) counts as
  the operator's work, and tells no one, while that step is the operator's or waits on
  the operator's answer.
- What waits on the operator lists switches: each open switch with no answer, due or
  not, and each due step only the operator does, once each, with its `how` and the
  `rule` or `mark` command that answers it. A step the lead owes is not listed. `moxi
  rounds list --waiting` lists them under `Waiting on you` and `--summary` counts them;
  the read API's `waiting()` and `operator_items()` carry `switches`; the index keeps
  each open switch as an item of kind `switch` (rows made before are made again). When
  the log has no answer for a key, these lists read it from the core, one `moxi config
  <module> show --json` per module in a listing, and omit it when the core says its
  install question is answered. A `needs = "lead"` key the core reads answered off is
  the lead's to mark: the Landed line names it under Lead's, `next` gives the lead the
  mark, and these lists omit it.
- The connector's `startup` section counts the operator's switches and lists them among
  its newest items; `open_questions` lists them as kind `switch`, with `asks` and a
  `switches` count; and the `answer` tool takes `on` and `off` for a switch, recorded as
  the ruling `N<n>=on|off` with a `page:connector/` pointer. `on` or `off` on an item that
  is no switch, and `accept` or `reject` on a switch, are refused.
- The page's answers route takes the kinds `on` and `off`, recorded as the switch's
  ruling with a page pointer. The board carries the operator's switches under
  `waiting.switches` and as a record (`what=switch`); a round with any is in the `yours`
  group and its close cell counts them, a due step the lead owes makes the close cell
  `owed` with the word `switch`, and a finished stage with an open switch has a finish
  cell worded `still off`, its record listing the open ids, until the last is closed.

- A build report carries a fourth list, its switches: `switches = "listed"` with
  `[[switch]]` rows, or `"none"`; blank is refused. `moxi rounds verdict` refuses a build
  report that leaves a switch of its stage unrestated, misnames a switch, gives the lead a
  key the core keeps for the operator, or leaves unnamed a key the build's
  `settings.toml` adds or turns off by default. `moxi rounds repair --reread` adds
  switches too, and still reads a build report written before the field. The commission
  block and `next` at the design step name `moxi rounds switch`, and `next` gives a
  `switch N<n>` group for each due step the lead owes.
- `moxi rounds brief --role fix` with no `--slices` writes one brief holding every open
  finding of the report, in order, and a stop line that hands off between findings once
  the session says the context passed its mark. `--slices` still writes one brief per
  group.
- A queue project's optional `ci.move` table can move named jobs that have waited on a
  full runner label to an online, idle runner with another label. The lander cancels
  the run, waits for it to end, runs the route command, reruns its cancelled jobs once,
  checks that the moved jobs took the destination label, and always runs the unroute
  command. It recovers an open route before other work after a restart, moves each run
  at most once, and shows in-flight moves, route windows and under-full waits in
  `moxi rounds queue`.
- The merge-queue lander now decides candidate and target runs by their gating jobs
  while the rest of a run continues. Once every gate has ended red, it records a cancel
  of unfinished runs, waits for completion, and reruns failed and cancelled jobs on a
  later pass; green and skipped gates stand without that wait. Pick logs are read by
  job through GitHub's REST API as soon as the pick ends. This removes the wait that
  held one batch about 34 minutes after its last gate ended, 66 minutes from its first
  red, on jobs that gated nothing.
- On Windows a read of a check lock place's holder record that lands while the record is
  being replaced is made again for up to 0.2 s, so it gives the record instead of saying
  there is none: a served check's stop at its client's end and the guard against a second
  check of the same stage no longer pass over a live holder for that moment. A record not
  there, one that can't be parsed, and one still refused after 0.2 s read as none, as
  before; on Linux and macOS the read is unchanged.
- A busy member round lock now makes the merge-queue lander wait and retry instead of
  dropping the member. Owed mirrors and landed finishes survive in the queue log, a
  ten-minute wait is told once and shown by `moxi rounds queue`, and the landing notice
  follows the recovered finish once.
- When a queue batch ends without landing, the lander now cancels each unfinished
  GitHub Actions run of its candidate and retries failed reads or cancellations until
  no run is going. Runs of a landed batch are left alone.
- Round and project log locks are released before generated Markdown is rebuilt. A
  render lock for each round and project orders those rebuilds across threads and
  processes; a failed or timed-out render leaves the append in place, and the next
  write rebuilds the files.
- Closing a round keeps the decisions computed from one unchanged history and reuses
  them across its finished builds, close conditions and nested retrospective read.
- The watched-paths guard covers Pi's `write` and `edit`, the model's own and each call a
  `codemode` script makes, which reaches it as its own call. Each path is read as Pi's
  tools read it, through the core's reader `moxi.paths.pi_path`: a leading `@` dropped,
  `~` in Pi's home, a `file://` URL made a path. A path the reader can't place is in no
  project, with one debug line, and the call runs: the guard still never refuses.
- The built-in read of a run's jobs asks GitHub for at most 50 jobs per page and joins
  every page. A configured `ci.jobs` command still runs as written and prints one JSON
  array.
- The doctor treats a lander process that vanishes during its command-line read as no
  lander running, including macOS's error for a process that ends during that read.
- While the lander hunts a red batch's failing build and one batch runs beside the hunt,
  urgent members that wait are built at once as one batch stacked on that beside batch
  (or the newest batch stacked on it), while its tree runs fewer than `batches_at_once`
  batches and that batch has been pushed with no red, cancelled or absent reading, no red
  local run, and is no source group. The stacked batch lands after the beside batch, so
  the landing order is unchanged; it costs one more CI run during a hunt. Members that are
  not urgent still wait, and with `batches_at_once = 1` nothing stacks beside a hunt.
  `moxi rounds queue`'s `beside:` line says, for a beside tree, its count against
  `batches_at_once` and whether urgent members stack on it or wait at the cap.
- A carry's check runs in the background, in a thread of the lander and a worktree of
  its own (`.queue-carry`), started at the carry's step, so the lander no longer stops
  for the whole check; the rest of that pass is short, so nothing it builds stands on the
  head the carry moves. Each later pass reads the check's end
  first: a passed carry lands at the start of that pass, a target that moved off the
  carry's head or a member gone ends the check, and the batch is carried again with no
  CI run, or ends. While the check runs a pass reads CI, tells, reads the target and takes
  a red batch's path as far as it needs no local run, build, push or ranking, with a
  rerun, a failure log and a ref's removal bounded by `ci.status_timeout_s` (a failure log
  that runs out is read again at the next pass); it builds, merges, pushes, runs
  `ci.local`, retests, ranks and lands nothing and takes no place of the check lock. A
  new `carry check` run records the check's start (`onto`, `commit`, `base`,
  `check_kind`, `argv`, `place`, `tag`). A lander that ends during the check leaves that
  start with no end, and the next lander ends the processes carrying its tag, says so
  once, records a `carry check ended` run and carries the batch again; one it can't end
  holds the batch's carry. A check the lander ends (a moved target, a member gone) is a
  `carry check ended` too. `moxi rounds queue` says `carry check at <merge> onto <head>
  running for <time>` with the check's log for a batch whose check runs, `started <time>
  ago by a lander that has ended` when no lander runs, and `carry held` while a process
  of an ended check holds the carry.
- Tests: the stage-build row that removes a build's `.git` clears each read-only bit
  git leaves on its object files before the removal, so it runs on Windows.
- The lander's throughput alert counts a message on the UTC day of the check that sent
  it, which its `told` record now holds as `day`, not on the day the record was written:
  a check that ran just before midnight UTC and wrote its message just after no longer
  keeps the next day's alert of the same metric from being sent. A record without `day`
  is still counted on the day of its `at`.
- A queue project may set `check_by = "cloud"`, with an optional `cloud_check` table
  (`branch`, `wait_s`, `remote`). `moxi rounds check` then runs nothing here: it records
  a new `check.requested` (tip, merge-base, branch) and exits 1 while pending, and once a
  cloud session has pushed `CLOUD-CHECK.json` to that branch it reads it, refusing a
  result of the wrong shape, and records a `check.ran` with `by = "cloud"`, exit 0 for a
  green result. The result is the build's check, so it is green only when every
  environment failure passed its rerun, whatever its kind, an exit of 1 has a flaky test
  or such a failure to account for it, and every package is `"passed"` (a package whose
  only failures were flaky or passed their rerun reads `"passed"`). An environment
  failure that didn't pass keeps it red, and the check prints the tests the cloud couldn't run and
  the fix, `moxi rounds check --local`, which runs the build's scoped check here
  (refused for a build not checked in the cloud) and whose pass meets the check step and
  gate 3. `--wait` reads every 60 s up to `wait_s`, through a failed `ls-remote` or
  `fetch`, which it says once; `--again` asks afresh on the next `-r<n>` branch. The check step and join's gate 3 read that record. `moxi rounds
  show --json` gives each build's open `check_request`, and interface 6 of the read API
  adds `check_requests()` across every round. `moxi rounds precheck` on a build checked by
  CI or in the cloud says none is needed and exits 0, and `moxi rounds check` on a build
  checked by CI says what it read in place of `ci.local: not run`.
- A queue project may set `check_by = "ci"` (default `"local"`), with a `ci.ref` and the
  new `ci.build_workflows` list, the workflows a build's check reads. `moxi rounds check`
  then pushes the tip to CI's own ref and reads those workflows' runs there, recording
  the `ci.read` with its run ids and, for a green or red reading, a `check.ran` with
  `by = "ci"`, its workflows, run ids and exit code. That record meets the check step and
  the join's gate 3 at the tip under the build workflows named now. Such a build runs no
  pick, `ci.local`, pre-check gate or `skip_passed` hand-on, its commission block leaves
  `moxi rounds precheck` out, and a branch named `main` or starting `queue-` is refused
  before any push. The doctor's `ci` row names a project checked this way.
- A stage may name the systems other than Linux its fix targets: `systems = ["macos"]`,
  `["windows"]` or both in the design's `[[stage]]`, or `moxi rounds commission ...
  --system SYSTEM`, once for each, for a stage declared at its commission. The stage records
  them, and a later design that gives it other systems is refused. Its commission block
  carries `target systems: <system>: prove the fix on <machine> with moxi remote run;
  before finish your lead pushes <ref> at your tip`, the machine being the first test
  machine of that system in the machines record, left out without one, and the ref the
  repo's `ci.full_ref` with `{branch}` filled in; a repo with no `full_ref` gets the line
  without its push clause.
- A round keeps a record of its switches: what must be done after landing before the
  work runs as built, a config key set away from its default or a step with no key.
  `moxi rounds switch ROUND (--key MODULE:KEY | --what TEXT) --how TEXT --needs
  lead|operator [--stage B<n>]` records one as `N<n>`, and `switch ROUND N<n>` attaches
  a stage or says `how` or `needs` again. A build report's `[[switch]]` rows are read
  from its verdict, and a row with `needs = "none"` records that a setting is not a
  switch, with why. A key that switches a timer is the operator's to turn on.
- The operator answers a switch with the ruling `N<n>=on` or `N<n>=off`, at any time;
  `off` keeps it off. An `off` given at the keyboard install after an `on` ruling is the
  later word. `moxi rounds mark ROUND N<n> --done` closes a switch's step: a keyed
  switch is read on this machine and needs `--record PTR` only when the read can't show
  it on. An `off` after a switch was turned on opens a step that turns it off. An `off`
  for a key that is an install question, or may be one, stays open until the core reads
  it answered `off`; its mark names the `moxi config answer` that writes it.
- The round's close waits for every open switch, due or not. `show` and the round's
  note list the switches, and read a finished stage with an open one as `landed, still
  off: N1, N2`. The log gains the event types `switch.recorded`, `switch.changed`,
  `switch.marked` and `switch.answered`, and `verdict.recorded` holds a report's switch
  rows; `show --json` has `switches`, and each stage's `still_off`.
- The read API offers interface 5, which adds `stage_build(name, stage)`: one stage's
  build state (`building`, `empty`, `gone`, `merged`, `unclear`, `finished`, `dropped`,
  `round closed`, `not commissioned`, `no such stage` or `unreadable`), the repo it
  builds in, that repo's `origin` URL and the round's lead, reading git for that stage
  only. It takes no lock and writes nothing.
- The process table the sweep and the scratch gate of `finish` and `drop` read treats a
  process that changes or ends while it is read as unreadable on macOS too: psutil's
  `SystemError` there now costs only the field it fails on, or skips the process when
  its user or name fails, as `AccessDenied` and `NoSuchProcess` do. Before, one process
  ending mid-read crashed the gate.
- A sample of a run's memory gives no reading when none of the run's processes yields
  one (each gone, unreadable, or read as ended right after its read), as when its first
  process is gone. Before, such a sample read 0 MiB, which happened on Windows when the
  run's processes ended between the first process's check and their reads.
- The read API offers interface 4, which adds `check_due(name, stage)`: whether a
  stage's check is due to be run now, or the first reason it isn't (`build-ended`,
  `check-passed-at-tip`, `check-failed-at-tip`, `check-not-ready`, `check-in-line`,
  `check-step-owned`), with the build's worktree, the round's lead, the branch's tip and
  the run at the tip a reason names. It takes no lock and writes nothing.
- `moxi rounds check --if-due` runs nothing and records nothing when a run is already
  recorded at the tip, of any result, or the build is finished, read again once it holds
  the check lock. It prints `not run: ROUND B<n> already checked at TIP (run N, exit E)`
  and exits with that run's exit code, so a check queued behind a build yields to one
  that ran while it waited.
- With `check_lock.by_memory` on, a run waiting for the check lock no longer makes a
  new `check-<k>.lock` at each poll. A missing place file reads as a free place, and only
  the run that takes the place makes its file, so the files never number more than the
  most runs that held places at once. Before, a waiter's polls added a file each time,
  and a later check under a low open-file limit could fail opening them all.
- The check line reads a run's memory in PSS on Linux, so a page that several of the
  run's processes map (uv's Python, a venv's libraries, the pages forked test workers
  share) counts once; on macOS and Windows it stays RSS. The holder record names its
  `measure`, `check.ran` names it beside `estimate_mib` or `reserved_mib`, and the
  doctor's row names it. Peaks of each measure are kept in a file of their own:
  `check.peaks.pss.json` and `check.package-peaks.pss.json` for PSS, the old names for
  RSS. On Linux the RSS peaks stop counting, so a repo needs `check_lock.peak_min_runs`
  PSS runs before its expected peak reads again. A process that refuses the PSS read
  makes the sample give no figure (`use_mib` null) and the run records no peak.
- `alone = true` in a project's `check` or `ci.local` keeps its run apart: it takes a
  place of the check lock only when none is held, and nothing starts beside it while it
  runs. `check_lock.disk_need_mib` (0, unread, by default) holds a run beside others
  while the filesystem it runs on has less free than that, read with `at_once` above 1
  as well as with `by_memory`. The waiting lines and a `--no-wait` refusal name each,
  and the doctor's row gives the free disk against the figure and names a holder that
  runs alone.
- The read API offers interface 3, which adds `check_runs()`: each run that holds a place
  of this machine's check lock and still lives (a live holder, or an orphan whose run
  still runs), as `{"check_lock", "run_tag", "expect_mib", "orphan"}`. `expect_mib` is
  the peak the check line expects of the run: its holder record's `expect_mib`, else
  `check_lock.need_mib` when above 0, else None. It reads files only and takes no lock.
  The launcher's queue hands it to the core memory gate, which counts a running check's
  scopes up to that peak.
- Every brief `moxi rounds brief` writes carries a foreground line: run every command in
  the foreground and wait for its result, give a long run a longer timeout or split it,
  and never end the turn while a shell runs, since the session ends with the turn. A
  build, fix or merge brief adds "Commit what this brief has you commit before you
  report."; a check brief, which commits nothing, carries the line alone.
- `verdict` records the judge's render report, a step report with `step = "render"`.
  Each of its findings names its `page`, and may give `before = true` for a defect the
  page had before the build; it takes `[[wait]]` entries. `verdict` refuses a render
  finding with no page, `page` or `before` on any other report's finding, a waiting item
  in another step's report, a `fold-first` render report that leaves no blocker or major
  open, a report of the build that lists a render finding in another state than the one
  on record, and a render report that sets `no-action` a finding raised or listed with
  `before = true`, with no set of its page shot at the build's base since the finding was
  raised (a base set that names the page missing, or shot no page, does not count) or no
  `[[wait]]` naming it.
  `finish`'s gate 8 waits for the render step where the flow has it, and the commission
  block's finish line names it for a build that may owe it.
- A flow with `build` has a new step, `render`, after `check`: the judge looks at the
  pages a build draws. Its row reads `done` unless the build's commission recorded render
  settings with a `render.command`; then it is owed by an open render finding, or by a
  commit since the last render verdict that changes a path `render.paths` matches (every
  commit, on a stage that names pages). The board gains its column, `skip:render:B<n>`
  skips it for one stage, and a flow may list it with its own `by` and tiers. A config
  flow's own step named `render` is now refused.
- With `check_lock.by_memory` on, a run beside others also waits while memory pressure is
  above the core memory gate's figure, `memory_gate.psi_some_avg60_max` in the core's
  config (0, read nothing, as shipped); rounds reads the gate's own pressure reading and
  adds no key. Where the gate reads none (macOS, Windows) the limit passes. The waiting
  line says `waiting for memory pressure: 14.0 over 10.0`, the line where a run got in
  and a `--no-wait` refusal give the reading, and the doctor's check lock row gives the
  reading against the figure, says the gate reads none there, or says no pressure limit
  is read while the figure is 0. While the core's config can't be read the figure read
  last stands; before one is read a run beside others waits, as the core gate refuses
  its launches then, and its line says the limit can't be read.
- The lander releases every member held at one comparison head when a later full run
  there settles them, not only the first: a pass reads each held head's full run once
  and judges every hold at that head on the same read, each on its own failures. A run
  recorded in an earlier pass still releases nothing again.
- `ci.reach`'s command takes a word `{ignore}`, which becomes `--ignore PATH` for each
  bookkeeping path of the member the lander ranks, or nothing when there is none; the
  config check refuses it inside a longer word. A member that only bumped versions in
  a `version_only` lockfile no longer reaches, and is no longer named for, every
  failure. A reach that exits non-zero with paths passed runs once more without them.
  Each member's evidence record names its `ignored` paths, and a recorded rank is
  reused only while those equal the paths the member would be handed now.
- A lane session that closes its output before it exits now has its input closed before
  Moxi reads the exit status, so an unreachable ssh client is reported by its status
  instead of as a failed start on Windows.
- The git reader keeps, for the life of the process, the answers only the commit
  graph decides (a commit's tree, parents and date; ranges, ancestries and merge
  bases): commits are immutable, so a kept answer cannot go stale, and the
  queue's passes no longer start a git process for each re-read. A branch's
  position is still read fresh every time, and so is whether the repo holds a
  commit it lacked before, since a fetch or an unbundle can bring it.

- A finish lock whose holder's process this account can't read (another user's, where
  the system hides other users' processes) is no longer cleared as dead on Linux and
  macOS: signal 0 tells such a process from none, as before the lock read its holder
  through `moxi.proc.identity`.
- A worktree a finish or drop keeps because git did not remove it says so when the
  command runs inside it: the system keeps a folder in use (Windows does), and a later
  sweep removes it once no process works there.
- On Windows the sweep, and the scratch gate of `finish` and `drop`, read which
  processes hold a file open under a folder in a child process, ended after 30 s,
  that reads the system's handle table once and names only disk files. psutil's read
  there kills a thread of its own when a handle doesn't answer, which could hang the
  command for good, in that read or at its next thread start, and it walked the whole
  table again for each process, about 25 s on a loaded machine. A read the child
  doesn't finish counts as nothing, as an unreadable field always did. A handle whose
  name doesn't answer within half a second, as a folder a watcher such as watchdog
  watches doesn't, counts as nothing too, and the child reads every other handle.
- On Windows a sweep or drop removes a build's folders again. The removal's walk read each
  entry's device from its folder listing, which on Windows holds none, so every folder
  read as holding another device and was kept. A scratch folder's trash entry, which the
  delete read the same way, is deleted there again too; it stayed whole in the trash.
- Where `systemd-run` can't start the lander, it starts detached through the core's
  `moxi.proc.spawn`, with no shell, its output appended to `lander.log`. It started
  through `sh -c`, so `finish` in a queue project failed on Windows.
- The finish lock clears a dead holder's lock on every system: the holder is gone when no
  process of this machine has its pid, or when the process that has it started after the
  lock was taken (`moxi.proc.identity`). On Windows it never cleared one, and on POSIX a
  pid given to another process since kept the lock.
- The lander builds one batch beside a hunt (a red batch being halved), so members
  that join while it runs keep landing: only while exactly one hunt runs and nothing
  else does, never while two run. Its `built` event records `beside`. Batches now land
  in an order that puts every beside tree after the others, so a hunt never waits for a
  beside batch; with no beside batch it is batch-number order. `moxi rounds queue` says
  `beside:` when members wait at that cap.
- The notice timer's switch, `notices.timer`, is off by default, as the core asks of
  every timer switch; at `true` it failed `moxi doctor` and the core read it as off. The
  15-minute pass that retries notices and finds stalled rounds runs once you set
  `notices.timer = true` in rounds' config.
- The page shows each step's times: an owed step's marker shows how long its line has
  been on it, every marker's name and title says when its step was done and how long it
  took or how long it has been due, a step's record gains `Times`, a strip card reads
  `check 14m`, and a build's line gives how long since its commission. Every length on
  the page, a check run's included, is worded by the shell's shared `duration` form.
- A check sent to a lane sends what the run is with its request: its pick, the pick's
  folder and its test workers. The lane puts them on its ticket and holder record, so
  its own `check_lock` settings admit the run by its estimate and its workers, and its
  samples teach that machine's own package peaks. A lane or a sender of older Moxi works
  as before, the run admitted by the repo's figure.
- A project's new `bookkeeping` table names its bookkeeping files: `paths` (globs, such
  as package CHANGELOG and README files), `version_only` (lockfiles that count as
  bookkeeping on a side whose diff changes only `version = "..."` lines) and
  `checked_lockfiles` (lockfiles the project's check enforces). Every key defaults to
  empty; a project with no table reads as before. The config check refuses another key,
  an empty or match-everything entry and a lockfile name rounds does not know.
- The lander carries a green batch onto a moved target with no `reach`: each side's
  bookkeeping files and checked lockfiles leave the count, and the carry is refused only
  when main's change holds a shared path or both sides change a path in common, so two
  changes to different files of one package are carried. A merge whose every conflict is
  a generated file is rebuilt, as the candidate's build does. The merge is then checked
  by the repo's scoped check (`{base}` the batch's base), or by `ci.local` alone when its
  tree is one CI read green and nothing was rebuilt; the check waits at most 15 minutes
  for a place in the check line. A check the machine ended (no place in time, memory,
  the time limit, a signal or exit 75) is recorded as a `carry wait` run and the batch is
  carried again at the next pass, twice at most. A `carry` run now records `ignored`,
  `rebuilt` and `check`, and the landing notice and a red spell's notice name the check
  that passed. `reach` is read only to rank a red batch's members.
- The drift gate reads the `bookkeeping` table: its files, and a `version_only` path on a
  side whose diff changes only version lines, leave the count of meeting and shared
  paths, generated files still left out beside them. In a queue project, whatever its
  `drift_merge`, a meeting of bookkeeping files alone is read by the trial merge: clean
  or generated-only owes nothing, any other conflict or a trial not read owes the
  re-check. `show --json` gives the drift's `bookkeeping_meeting`.
- `drift_ignore` is a legacy key: its globs are read as more `bookkeeping.paths`, in
  every gate. `moxi config rounds check` and `moxi doctor rounds` warn about it, with the
  fix of moving its globs to `bookkeeping.paths`; nothing refuses it.

- A stage may wait for builds of other rounds: `needs` in its `[[stage]]`, or `mark ROUND
  B<n> --needs <project>/<slug>:B<m>`. `commission` waits and refuses
  (`needs-unfinished`) until each is finished; `unafter:B<n>=<project>/<slug>:B<m>`
  takes one off, and a later `fold` keeps it off until `mark --needs` adds it again.
  `fold` prints an `added:` line for each need a block adds.
- With the new `defaults.start_when_ready` on (off as shipped), rounds commissions a stage
  by itself once what it waits for has finished, at each finish and each notice timer
  pass, and tells the round's lead; a stage whose lead gave a brief body ahead (`mark
  --start-queued --brief FILE`) is also queued. `mark --start-builder` names its builder
  and `--start-clear` takes both back.
- `check_lock.by_memory` (off by default, read with `need_mib` above 0) lets memory decide
  how many checks run at once: `at_once` is not read, and a run beside others takes the
  lowest free place of any number while every running check's expected peak and its own
  need fit the memory there is, the room for growth always kept. `check_lock.workers_max`
  (0, no budget, by default) holds a run beside others while its `workers` and those of
  every running check would pass it, a run that declares none counting as every logical
  CPU; it is read with `at_once` above 1 as well as with `by_memory`. The waiting lines
  name each limit, the line where a run got in names the workers in use, a run started
  beside others records `places_held` in its `check.ran`, and the doctor's row says when
  places follow memory, that no memory pressure limit is read then, and the workers in
  use against the budget.
- The Landed line: `defaults.landed_to` (a project's `landed_to` replacing it) lists
  comms names told `Landed: <round> <stage> is on <target> (<commit>, batch <id>).` once
  per finish that puts a build on its target, by a plain `moxi rounds finish` and by the
  lander alike; the lander leaves out each name its own notice of the landing reached.
  Shipped empty.
- While a queue owner is set, the lander no longer tells a round's lead of a landing:
  the owner and the Landed line carry it. Ejections and leaves still go to the lead, and
  with no owner set the lead is told of a landing as before.
- The round-stall notice passes its subject as comms' heads-up where comms offers it, so
  a lead whose copy is held cold gets one heads-up sent to comms' heads-up name.
- A project's `check`, its `ci.local` and its lane tables may declare `workers`, how many
  test workers one run uses (a whole number of at least 1). It fills a new `{workers}`
  placeholder in that table's command lines, as `memory_mib` fills `{memory_mib}`, and the
  run's ticket, holder record and `check.ran` name it, a lander's `ci.local` run's too,
  whatever the `check_lock` settings say: no project declares it until you set it.
- A queue project's optional `ci.retest` table lets the lander judge a red batch by
  running its named pytest failures twice at main's head and once at the candidate when
  they pass there. Main failures excuse the batch; candidate-only failures continue
  through confirmation or halving; an incomplete or unreproduced result falls back to
  the existing full-run path. Excused fail-once tests are recorded as flaky at main,
  listed after two excuses in seven days, printed by `moxi rounds queue`, and removed
  after seven quiet days. Projects without the table are unchanged.
- With the core setting `memory_cap.checks` on, each admitted local check, lander's
  `ci.local` run and focused `ci.retest` run starts in a run scope whose MemoryMax is its
  `memory_mib`, in the checks group and bound to the process holding its check-line
  place. Cap planning failures and a required check with no `memory_mib` refuse before
  taking a place; a refused retest runs nothing and the lander takes the full-run path.
  `check.ran` records `cap_mib` and an end by memory.
- Urgency belongs to a build, not to one join of the merge queue. `finish --urgent`
  marks the build urgent in its round's log, with who marked it; every later finish of
  it joins urgent, with `--urgent` or without, through an ejection, a moved branch and
  every re-check, until it lands or is dropped. `finish --urgent` on a member already
  waiting at its tip, not urgent, now makes it urgent where it stands (it moves ahead of
  every member that is not) where it used to say `already queued` and change nothing.
  `show` gives a build's queue line and who marked it urgent, `next` and `queue` say an
  urgent build out of the queue stays urgent (`queue` lists it under `urgent, out of the
  queue`), and the lander's ejection and red-batch notices for an urgent build say it
  stays urgent and that its fix job is queued with `moxi launcher queue add --urgent`.
- A lander no longer pauses its queue on a short CI host outage. A read of a candidate's
  CI that fails with a server error (`HTTP 502` and the like) is read again after a
  growing wait, up to four minutes, and does not count toward the five failed reads that
  pause the queue, until `ci_server_error_minutes` (default 15, per project or in
  `[defaults]`) have passed; then the queue pauses, saying the CI host kept answering
  with a server error. A read that goes, at any word but red, now ends a run of failed
  reads, so failures on either side of it are no longer counted as one run.
- Every merge-queue notice now goes to comms' configured queue owner while retaining
  de-duplicated lead, live-builder and director copies. Per-recipient results remain in
  the queue log, sender errors retry under their original shared teller key, and an
  absent comms module leaves a visible durable record.
- A shipped 15-minute notice timer records independent semantic clocks for unchanged
  round and stage obligations. `defaults.stall_notice_minutes` defaults to 60 and is
  project-overridable from 10 through 1440. One owner notice, with a current-lead copy,
  is sent per stalled revision; list, next and the Rounds page show open stalls.
- Upgrades hand unresolved old-format lander failures to the first configured owner once
  without acknowledging them. Queue output selects unresolved sources from the full
  append-only record, and `queue --drop-undelivered` explicitly resolves that full set.
- A lane is now a machine of the machines record (`moxi machines`, the new `machines`
  extra), named by the machine's name. The record keeps how to reach it, how Moxi runs
  there and how long reaching it may take; `[lanes.<name>]` holds only `shared_lock` and
  is optional, and a project's `[projects.<key>.lanes.<name>]` needs no `[lanes]` table.
  A `[lanes.<name>]` that still holds `host`, `moxi`, `ssh` or `connect_timeout_s` is
  refused with the commands that move them into the record, quoted for this system's
  shell. rounds reads no role of a machine.
- machines builds a lane's ssh session, to which rounds adds its two `ServerAlive`
  settings, now after `ControlPath=none`, and says why ssh couldn't start or reach the
  machine. Each fix about reaching a lane's machine names the `moxi machines` command that
  changes it; serve missing there names `moxi machines set <name> --moxi`.
- A lane whose machine can't be used (machines not installed, the record lacking it, its
  `reach` none, or the record unreadable) is passed over by a plain check with one line
  and its fix, refuses `--lane` before anything is sent, and gets a `warn` doctor row;
  `moxi config rounds check` notes it and never refuses it. With machines absent and
  lanes named, one `lanes` doctor row warns. The doctor's lane rows cover the lanes the
  projects name.
- The holder of a check-lock place now learns each picked package's memory: when its
  run names a pick, each sample places every process in the package whose folder holds
  its working directory (else its parent's, else the run's own part), and each part's
  peak is kept in `check.package-peaks.json` beside the check lock. With the new
  `check_lock.by_package` on and `need_mib` above 0, a run's need to start beside others
  is its estimate, the highest figure among its pick's packages and its own part (a
  part with too few runs reads as its repo's figure), plus the new `reserve_mib` and
  `growth_mib`; that estimate is its holder's `expect_mib` and `check.ran`'s
  `estimate_mib`, and the waiting lines and the doctor name it. The growth reserve's
  peak counts become `check_lock.peak_runs` (20) and `check_lock.peak_min_runs` (5).
  Everything new ships off or at 0, so admission is unchanged until you set it.
- A queue project may set `drift_merge = "on_conflict"`: a drift re-check owed at a tip
  that holds no merge of the target is then read once more by a trial merge of the tip
  and the target (`git merge-tree --write-tree`, with the target's own attributes).
  Clean, or conflicting only on `generated_files.paths`, it owes no merge and no
  re-check, and the build joins the queue at its unmerged tip; any other conflict, or a
  git below 2.40, owes them as before. The default, `"always"`, keeps today's rule, and
  the config check refuses `"on_conflict"` outside a queue project. `finish`, `next`
  and `verdict` run the trial and keep git's answer in rounds' cache folder; `show`, the
  listing, the page, the lander and `queue_work` read what is kept. The drift's line and `show
  --json` say what the trial read, and the doctor's git row warns of a git too old for
  it where a project sets the value.

- A run that waits in the machine's check line past the new
  `check_lock.stall_notice_minutes` (120 by default, 10 to 1440) tells its round's lead
  once, through comms' teller under `rounds`: how long it has waited, how many are ahead,
  what runs (a holder quiet for 30 minutes reads `may be hung`) and each lane its wait
  could not reach. A lander's `ci.local` wait tells the project's director. Against comms
  interface 6 the alert passes a heads-up subject, so a cold lead's alert gets the
  heads-up name told. Without comms the lines go to the run's output only.

- `moxi rounds brief ROUND B<n> --role build|fix|merge|check` writes the briefs a
  worker of an open build is handed: one per slice of a build (`--slices FILE`) or of a
  fix (the `--report`'s open findings, grouped by `--slices` or one each), one for a
  merge or a check, each with the data block, a fixed line naming the round, stage,
  role, lead and round folder, the commission block and the rulings changed since, the
  role's paragraph, the slice list with its own slice marked, the stop line (not for a
  check), the repo's lines for the role and a lead note. A build also gets its stage
  base brief, which `--base-read` fills. Each worker's brief is sized in the same call,
  and no file is written over. `next` prints the commands at a stage's build, check and
  verification steps.
- `defaults.role_brief` and a project's `role_brief` hold lines for each role's briefs,
  the project's after the defaults'; both ship empty.
- A queue project's scoped check can declare `check.pick`, a short package-list
  command run in the worktree before the check takes a ticket. It reuses `ci.reach`'s
  runner and failure words, records a successful pick in the ticket, holder and
  `check.ran`, and never fails the check when the pick cannot be read. Full checks,
  command steps and `ci.local` runs do not run it; no project declares one by default.
- `moxi rounds throughput` prints a queue project's build throughput per UTC day and
  over 7 days, from its queue's records, its rounds' logs and its CI runs' job times
  (kept in the new `ci_times` cache store): stages landed, check-to-land time, the batch
  red rate and each red's cause, runner wait and run length. The lander compares the
  last 24 hours with the 7 days before at most once an hour and tells the project's
  director when a figure worsened, naming the standing rulings and landings of the 48
  hours before. A design's `[[expect]]` rows name the figure it expects to move; seven
  days after the round lands, `--round` and one message to the director say whether it
  did, and `--since S<n>` checks a ruling the same way.
- A `ci.workflows` entry's `stands_for` key may be a matrix pattern
  (`"scoped (*)" = "linux"`): a failed job is compared with the job its own name maps
  to, else with that of the first pattern it matches (`ci.stood_for`). A matrix of
  per-package jobs then compares its whole-job failures with the target's full job.
- A design's `[[stage]]` may declare its size, `files` (a whole number) and `packages`
  (a list of names), as the design counts them. With the new round settings
  `stage_files` and `stage_packages` set above 0 (the default, no cap), `fold` and
  `commission` warn of a stage that declares more than a cap, and of a build stage that
  declares no count while a cap is set. They refuse nothing.
- The lander halves a red batch it can't pin on one build instead of testing each
  member alone: two `half` groups, the implicated members dealt across them, each an
  ordinary candidate that lands when green and is ranked and halved again when red, down
  to one build that goes through the confirmation. A batch of 18 costs about 11 candidate
  runs, two at a time, rather than 18 at once. Each member's lead is told once, at the
  first halving. Groups recorded as `each-alone` still finish as before.
- `check.precheck` turns on the pre-check's gate: `moxi rounds check` runs that command
  in the worktree, with the parts `moxi rounds precheck` recorded at the tip under the
  settings fingerprint read now on stdin, before the run takes a place in the check
  lock, goes to a lane or pushes to CI, and refuses unless it says the tip passed. The
  run's record keeps how the gate let it go (`precheck`). `precheck`, `precheck_run`
  and `settings` now come together; `check.precheck_timeout_s` bounds the gate and the
  settings command (120 s by default); a build whose merge-base is before
  `check.precheck_from` runs no gate. The operator's `skip-precheck:B<n>` ruling lets
  one stage's check past it. With no `precheck` key nothing changes.
- No command rounds runs inherits `MOXI_ROUNDS_PASSED`: `gitreads.git_env`, the
  environment of every command rounds runs, drops it beside every `GIT_` variable.
- `check.skip_passed = true` (it needs `precheck`, `precheck_run` and `settings`)
  hands a build's line passes on: each run of the repo's check here records the
  settings it read and their fingerprint, and the gate's command, the part's command
  and the check run here get, in `MOXI_ROUNDS_PASSED`, the build's passing checks run
  here under the same fingerprint, newest first, the tip's own included, joined with
  `,`, each `<commit>:<merge-base>:clean` or `:hand`: `clean` when every merge since
  is a merge of the target a trial merge remakes with the same tree. The run's record
  keeps the list (`passed`). A run on a lane gets none. Off by default; with it off
  nothing changes.
- `moxi rounds precheck ROUND B<n> [--part ID | --wait]` runs one part of a build's
  pre-check through the command a project's check table names in `precheck_run`,
  and records its result in the round's log as `precheck.ran` (or a detached part
  as `precheck.started`), with the tip, its merge-base and a settings fingerprint
  made from the `settings` command's object and this machine's name. A result is
  recorded only when it carries the run id rounds handed that call in
  `MOXI_ROUNDS_PRECHECK_RUN`. `check.precheck_from` limits it to builds whose
  merge-base holds a commit. With none of these keys set, nothing changes.
- A question can carry references: `moxi rounds ask ... --see PTR`, repeatable, up to 8
  pointers of the shapes `--from` takes, each place once. `ask ROUND|PROJECT Q<n>|P<n>
  --see PTR` adds more to an open or parked question, alone or with `--option` and
  `--retire`; none is taken out. They show after the origin in `show`, `list
  --questions`, `list --waiting --json`, the read API, `operator_items()`, the page and
  the comms block, and adopt and move keep them. A comms send's `--see` gives them to
  each new question it asks. The chat's `open_questions` items gain `see` (each a
  `pointer` and a `note`) and `from_note`: the path `read_note` opens for a round
  question's `file:` pointer under the notes root. The index re-derives each row once.
- `check_lock.reserve_growth` (off by default) keeps room for running checks to grow:
  a run starts beside others only when the available memory, less what each running
  check is still expected to grow by, covers `check_lock.need_mib`. The holder of a
  place samples its run's process-tree memory every 2 seconds into its holder record,
  and remembers each run's peak in `check.peaks.json` by repo and step; a running check
  is expected to reach the highest of its last 20 peaks, or `need_mib` with fewer than
  5. The waiting, got and refusal lines, the doctor's row and `check.ran`
  (`reserved_mib`) name the room kept.
- A run waiting for the machine's check lock reads `check_lock.at_once` and `need_mib`
  again at every poll, here, on a lane's far side and in the lander's local run, so an
  edit to rounds' settings reaches runs already waiting. Before, each kept the figures
  its verb read at start until it was restarted. The settings are loaded again only
  when the file has changed; while it can't be read, a waiter keeps the last good
  figures and says so once.
- The shipped `moxi-rounds` skill points to round and launcher configuration for step
  routing instead of prescribing a tier or model.
- Reader-facing times in rounds commands, refusals, connector prose and the page follow
  the core time zone and clock settings. Generated round Markdown keeps UTC ISO stamps.
- The board fits a desk-width page with a busy operator's rounds: its name, stage and
  where-it-is columns share the width, and when they don't all fit a round's project
  wraps under its name, a branch under its stage id and where it is between its codes,
  each whole, the line growing to hold them. Only on a board too narrow for its grid with
  every branch whole does a branch break after its hyphens. Before, the columns took their longest
  entry's width, and the board ran past the page's right edge, its where-it-is codes and
  ages out of sight but for a letter or two.
- The page's browser tests read a board shaped as a busy operator's with ui's
  clipped-text check at 1280, 1440, 1920 and 390 px, the shell's band of pages hidden and
  shown.

- A plain check that waits locally now keeps polling every eligible lane it heads, so a
  lane that becomes free can take it. Per-lane stored ownership preserves queue order;
  `--no-wait` no longer bypasses an earlier ticket on a shared eligible lane, ordinary
  `--lane` runs and probes remain compatible with older Moxi versions, and no bundle or
  output file is made before final admission.
- rounds now uses the core's pytest-run detector and re-exports the core's
  `moxi.paths.UnfencedTest`. An imported pytest module alone is no longer a run, while a
  live pytest process named by `MOXI_TEST_RUN_PID` is; the CLI prints either core or
  rounds refusal and exits 1.
- `moxi rounds mark ROUND B<n>.W<k> --misfiled --record PTR` marks a waiting item from
  an ended build as agents' work while leaving it open and holding the close. The
  verdict teaches that agents' work is a finding, not a wait. `list --waiting` now puts
  the operator's items under `Waiting on you` and agents' work under `Owed by agents,
  not you`; `--summary` counts the operator's questions, decisions and jobs by project
  without reading git.
- Open questions carry the rulings made since they were asked and any still-unpaired
  reply. An answer in comms or on the page marks a paired question answered and tells
  its asker or lead to word it; a reply to a message that put several questions leaves
  each listed until an agent pairs it. `rule --answered-by REF` closes a question from
  an earlier standing ruling or round ruling, and `mark --reopen` takes back an
  answered mark.
- rounds joins `moxi.comms.asks`: questions named by a comms send are checked before the
  post, rendered with it, recorded after it, and matched against every question in the
  project so an open or already-answered question is not asked again.
- The `connector` extra now also serves the `answer` tool by default: it records picks,
  accepts, rejects, parks, unparks and dones through the page's act engine with a
  `page:connector/` pointer, marks a question answered by the user's words, and sends
  an `answered-by`, a correction, an explain request or words on another item, quoted
  with the user's words, to the item's lead to record, recording nothing itself for
  those kinds. `open_questions`' description gains its sentence on `answer`.
- The `connector` extra now serves the read-only `open_questions` tool, with optional
  project, round and comms-message filters, structured counts and items, a 6,000-character
  answer bound, and chat redaction with local-path cutting. The `startup` questions
  section also counts waits marked as agents' work.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- New project setting `batches_at_once`, also available under `[defaults]`, sets how
  many merge-queue batches may run at once. It is a whole number of at least 1 and
  defaults to 1. With a higher value, a pass eagerly builds one batch on the newest
  running candidate when that batch has been pushed and has no red, cancelled or
  absent reading. The stacked batch records the batch below as `on`, uses its candidate
  as the base in its id and branch, and lands only after older batches. A fast-forwarded
  lower batch lets it land with no new run; a carried lower batch sends it through the
  carry rule.
- A batch stacked above one that ends without landing ends too, removes its ref and
  branch, and puts its members back in their queue places. The cascade resumes from the
  queue file after a killed lander. A red stacked batch reruns first, then waits for its
  lower batch; it continues normally after a fast-forward landing and ends as moved
  after a carried landing. Split halves run alone and do not count against the cap.
  `moxi rounds queue` names a stacked batch's lower batch and shows the stack count when
  members wait at the cap.
- A red merge-queue batch now ranks recorded test failures against each member's exact
  paths and reached units. It pulls out a uniquely implicated build and reruns the rest
  together; otherwise it tests each build alone. A build that fails alone twice gets
  one confirmation run before removal. A comparison that cannot prove the failure new
  holds the build aside without blocking the queue until a lead acts or a later target
  run resolves it. Departures rebuild the surviving members before any CI verdict.
- `moxi rounds queue --drop-undelivered` records stale notice records as dropped without
  deleting the queue log. Queue output ignores refusals before the lander's last
  successful send and notices held for a cold session.
- A check-line waiter is refused after six hours with no ticket, holder or run progress,
  naming the place or lane it waited for and how to retry. Progress restarts the clock,
  so a moving line has no total wait limit. This bounds the check line here and on a
  lane's machine; the near side's wait for lane frames and the far side's wait for its
  `shared_lock` remain unbounded.
- `moxi rounds line --first ROUND STAGE` raises a waiting ticket's priority, records who
  set it, orders higher priorities first and keeps equal priorities FIFO. Waiters
  already running older code keep their old order until they end.

- `moxi rounds claim [ROUND B<n>] [--role ROLE]`: a worker records itself on a build, in
  a role the round's flow gives a stage's step from `build` on (`builder` by default). It
  records the session turns finds above the command and whether only the session's main
  loop could have run it, as `build.claimed`, and prints the act's line last. A
  commission records its own session the same way, as `started_in` on
  `build.commissioned`. The commission block names `claim` as the builder's first
  command, and `next` names it, with the checker's role, where it says who verifies a
  build.
- Each claim and each commission run in a session starts the act's settler: one
  detached process, alive at most 60 s, that reads the session's records through
  sessions and records which agent ran the act (`act.agent`), a subagent by its own
  record's id, or the main loop only when no subagent was busy at the act. The optional
  `sessions` extra brings it.
- A build's workers: each claim is a worker, whose record ends when its role is claimed
  again (`superseded`), when the agent that started the build claims a role another
  agent holds (`yielded`, at once), when the same known agent claims another build of
  any open round (`moved`), or when the build ends (`build`). The page's board serves
  each line's `workers` and `started_in`, each recent build's exact workers, each
  round's `started_in` and a stage step's two; `moxi rounds show` lists them for each
  open build, and `--json` for every build.
- With turns installed, the page marks an owed build step moving while its current
  recorded worker is busy and stalled when that worker has ended or gone idle. The
  board, recent-build strip and phone use the same reading. With sessions installed,
  stage headings and worker facts link to their recorded session, and a round name
  links to its live lead or newest build start. The phone puts each round in a box and
  keeps `Open round details` separate from that session link.
- Each step's times: every cell of the page's board carries `from_at`, when its step
  last became due, and `done_at`, when it last became settled, each null where rounds
  can't name it. A build's step settles when its first commit past its base was
  committed, read from git while its branch is there; `check.ran` and `finish.done`
  record that time as `first_commit_at`, so it stays known once the branch is gone.
- Ruling showing is retired: `mark --shown`, `rule PROJECT readback=TIME`, the
  read-back correction kind, shown-state counts and data (`not_shown`, `read_back`,
  `shown`, `shown_record`), and the page's read-back act are gone. A ruling can still
  be corrected everywhere it could be before. Old `ruling.shown` events and
  `readback=` rulings still load and are listed as recorded.
- With the optional `repo` extra installed, `moxi rounds check` reads commit proof for
  the build's commits before any check suite starts. A repo with the commit-proof piece
  refuses an unproved commit and names each repair; a missing repo module or a repo
  without the piece keeps the existing check behaviour.
- A ruling keeps the operator's words. `rule --said SAID` stores, with any ruling, what
  the operator said, and the ask it answered where no question on record holds it, as
  whoever heard the operator wrote them down; rounds writes none itself. Up to 2,000
  characters; past that, or blank, it is refused with the fix. A ruling given with
  `--text` is refused without `--said`, and the refusal names the fix. A pick (`--chose
  K`, a decision's `accept` or `reject`, the page's pick, accept and reject) keeps its
  question and option in its record and needs none; an act on the process takes `--said`
  when the words are at hand and is never refused for lacking them.
- Every print of a ruling gives, under its sentence, the operator's words kept with it
  (`said:`) and the question or decision it answers with the option it chose (`answers
  Q<n>:`, `chose K:`): `rule`'s own print, `show`, the round note, `rulings.md`, the
  commission block, `next`'s `changed since your block` lines, the questions export and
  the Rounds page. `show --json`, `next --json`'s `changed`, the export's rows of
  rulings not yet shown and the page's ruling records carry `said` and `answers`. `rule`
  prints `answers Q<n>:` where it printed `in answer to Q<n>:`.
- The command a lead runs for the page's own-words answer or correction gains `--said
  SAID`, and the message says to put the quoted words there unchanged.
- The moxi-rounds skill's "Writing a ruling" says to give the operator's words in
  `--said`, to ask back for an ask that is missing, and, reading a ruling, to ask which
  where its sentence and the words kept with it read differently.
- New setting `defaults.brief`: lines every build's commission block carries, in every
  project, printed before the project's own `brief` lines. A project's `brief` adds to
  them rather than replacing them, and `build_setting(..., "brief")` gives both, the
  defaults first. It ships empty, and the config check refuses a value that is not a list
  of strings, as it does a project's `brief`.
- A project's `ci` takes `reach`, a table `{ command, timeout_s }`. The command is
  one string, split with no shell, and names the packages a change reaches: every
  unit whose own checks the change could alter, dependents included. It prints one
  JSON object with `packages`, a list of strings. `{base}` in the command is an
  ancestor of the commit the command runs at. `timeout_s` defaults to 300 seconds
  and must be a number above 0. With no `reach`, a moved target ends a batch as
  before. A carry also reads `shared_paths` and the path of every workflow `ci`
  names, and does not read `drift_ignore`.
- A green batch whose target moved is carried onto the new head and landed with
  no new CI run when `ci.reach` is set and the batch's change is disjoint from
  main's: no shared path, no path in both, and no package in both reaches. The
  merges are git's own, on `<branch>-carry`, and any conflict or a hook that
  refuses a merge ends the carry. So does a reach that fails, a rewritten
  target, or a `ci.local` that fails at the merge. The batch then ends because
  the target moved and is built again. A red batch is never carried. The
  landing records the head it was carried onto and the candidate whose run was
  read; the member's check records keep naming that candidate. `moxi rounds
  queue` says `carrying onto` while that landing is still to do, and `carried
  onto` on the landing line. A red spell's notice names each carried landing
  first, with the two reaches.
- The page needs moxi-ui 0.2.9, the first to define the kit's popover that its record
  box hangs in, so the `ui` extra asks for moxi-ui 0.2.9 or later.
- New project setting `generated_files = { paths, commands, timeout_s }`: the files a
  merge rebuilds instead of conflicting on them, the command lines that remake them (run
  in order with no shell, each found on `PATH`), and how long they may run in all, 300
  seconds by default. A merge whose every unmerged path matches `paths` is rebuilt: each
  conflicted path is written as git's merge left it, the commands run, every path they
  change must match `paths` and every conflicted one must be removed or rewritten with
  no conflict markers, and the merge is committed with them. Two merges rebuild: the lander's
  candidate build, where a rebuild that fails ejects the member for the conflict as
  before, its reason naming the failure, after `git merge --abort` and `git clean -fdq`,
  and whose `queue.batch` event names the paths a rebuild staged as `rebuilt`; and the
  new `moxi rounds merge-target`. finish's merge action never rebuilds. Processes a killed
  rebuild left are ended, by the tag in their environment, before the next reset, merge
  or rebuild in that checkout. The config check refuses other keys, paths that are no
  relative globs and commands that are no command lines.
- New command `moxi rounds merge-target [ROUND B<n>]`: in a repo with `generated_files`,
  merge the build's target into its branch in the build's worktree, rebuilding the
  generated files the merge left conflicted. A source conflict is left under way for the
  builder, and the next run rebuilds and commits; a rebuild that fails commits nothing and
  puts the generated files back as git's merge left them, the builder's staged
  resolution kept. The commission block lists it among the builder's commands in such a
  repo, and finish's drift and target gates, its refusal of a conflicted merge and the
  lander's ejection and follow-up name it as the way to merge the target.
- The drift gate leaves out every path `generated_files.paths` matches, as it leaves out
  `drift_ignore`'s.
- New optional extra `repo` (moxi-repo 0.1.3 or later): with it, a rebuilt merge carries
  the `Commit-Check:` line `moxi_repo.api.rules` gives for its staged tree where repo's
  commit-proof piece is registered; without it, or with no such line, it carries none.
- The lander reads the paths a stopped merge left unmerged with `-z`, so a conflicted
  path whose name holds bytes outside ASCII is matched to the member it conflicts with.
- The lander no longer pushes the target's head for a full run after every landing. It
  pushes a head to the target's `ci` ref only when a red candidate, still red after its
  rerun, needs the target's own failures at its base, or when main is known red and the
  head is a landing never pushed, so the fix's landing gets a run whose green read ends
  the spell. A red batch checks for a moved target before it pushes its base. One push
  helper never pushes while an older pushed head's run still goes; a pushed head that
  shows no run is pushed again once only while its run is still wanted, else given up
  quietly (`gave up` with `why` "no batch needs it", no notice), and a batch that needs it
  later pushes it again. A head given up after two pushes is still read, with no push,
  and the director's notice says a run pushed there by hand is read. The lander exits
  once no head it pushed is owed a read; a full run it did not push keeps it for nothing.
  `batching.main_owed` takes only the queue. The head is still read each pass with no
  push. The message that starts a red spell names every landing its run covers and each
  one's lead, and the spell line in `queue` and `next` names the commit last read and how
  many landings came after it unread. With no `ci.ref`, a base a red batch needs whose
  full run reads `cancelled` is given up after `ABSENT_S` as one that reads `absent` is,
  rather than waited on for good.
- New project setting `drift_ignore`: globs of paths the drift gate leaves out, matched
  as `shared_paths` globs are. A path on the list no longer meets the build, counts as a
  shared path (a lockfile included) or stops a merge of the target from counting as
  verified. `Drift` gains `ignored`, the paths a reading left out: `show --json` and the
  board's drift section carry it, and the drift line counts them (`1 ignored path
  changed`) after the shared paths. The config check refuses an entry that is empty,
  holds a backslash, starts with `/` or `./`, or would match every path.
- New settings `check_lock.at_once` (how many runs may hold the machine's check lock at
  once, default 1) and `check_lock.need_mib` (the free memory, in MiB, a run needs to
  start beside running ones; 0, the default, sums their `memory_mib`). A project's
  `check` table and its `ci.local` take `memory_mib`, the most memory one run of that
  command holds, a whole number of MiB of at least 64, and `{memory_mib}` in that table's
  command lines is filled with it; left out, the placeholder stays as written. rounds
  needs `moxi>=0.1.12`.
- The machine's check lock counts places: up to `check_lock.at_once` runs hold it at
  once, the first place `check.lock` and the k-th `check-<k>.lock`, each with its holder
  record. A run that would be alone takes the first and reads no memory; one beside
  others starts only when it and every holder declare `memory_mib` and the free memory
  covers `check_lock.need_mib`, or their sum. Every held place counts, whatever
  `at_once` says now, so lowering it starts nothing beside a running check. The waiting
  lines say each reason once (places held, memory short with the reading and the need,
  no `memory_mib`, an orphan's run) and which place the run got; with one place they
  read as before. `--no-wait` decides under the line's lock, and its refusal names each
  holder, and the reading and the need when memory is short.
- A run ends whole. `moxi rounds check` runs each command with a tag of the run's own
  (`MOXI_RUN_TAG`), names its first process in the holder record, and on a normal end, a
  timeout and an interrupt ends its process group and every process carrying the tag
  before it lets its place go; an interrupt now sends SIGINT and waits the grace before
  SIGKILL. When the rounds process dies, the place stays taken while the run's first
  process or a tagged process still runs. On Windows the run's job ends the tree when
  the rounds process dies.
- `check.ran` names the place the run held (`check_lock`), and for a run started beside
  others the free memory read then and the need it met (`available_mib`, `need_mib`).
- The lander's `ci.local` run takes the check lock like a check's run, its ticket ahead
  of every check's in line, admitted beside a running check by `ci.local`'s own
  `memory_mib`; with one place, landing now waits for a running check. Its queue event
  and the `check.ran` written from it name the place it held.
- The doctor's `check lock` row reads every place: each holder, or an orphan's run, the
  line in order with a lander's first, and the reading and the need when the first in
  line waits for memory. It warns for each place as before, and for an orphan's run
  still running, naming its pid.
- Lanes: other machines a check can run on, reached over ssh, each a machine of the
  machines record (above), and a project sends checks only to the lanes its
  `[projects.<key>.lanes.<name>]` tables name, each with its own `command`, `scoped`,
  `timeout_s`, `memory_mib` and `preflight` if it gives them. `moxi config rounds check`
  refuses a bad lane table, and prints a project's words and a lane's under each other
  where the lane gives its own.
- A check that can't take a place here now runs on the first lane its project names
  that is free now, else waits here as before. `check --urgent` keeps it here, and
  `check --lane NAME` sends it to that lane, waiting in its line. Only the repo's
  declared check goes: a queue project's scoped check and `--full`, a CI project's
  `--full`, or a plain project's command; the lander's run, a command step and a check
  by CI stay here. A run on a lane holds no place of this machine's check lock.
- A lane's run is one ssh session to `moxi rounds serve` there, which takes a place of
  that machine's own check lock (and its `shared_lock`), takes the build's commit as a
  git bundle of what it lacks and the build's brought private files, checked by SHA-256,
  runs the preflight lines and the check in a tree of its own, streams the output back
  and removes the tree. Nothing else of the worktree is sent. An interrupt here ends the
  run there; a lane lost mid-run records nothing and never falls back. The output file
  here trails the run by up to 2 s.
- `check.ran` for a lane run names `lane`, `lane_host` and `lane_check_lock` in place of
  `check_lock`. The gate compares it with that lane's words, and counts nothing for a
  lane the project no longer names. `check`, `show` and the board say `on lane NAME`.
- The doctor has a `lane <name>` row per lane, a real round trip to `serve --probe`
  there that warns, never fails, for no ssh client, a host not reached, a `serve` missing,
  of another version or failing to start, a session that changes bytes or loses the
  input's end, no git there and a failing preflight line. Its `check lock` row names the
  machine a holder or waiter came from, when another machine sent it.
- `finish` records what it leaves behind. Each folder its cleanup keeps (a worktree that
  holds files git doesn't track, a scratch folder a process uses) and the branch,
  whenever it stays, goes on the round's log as a `finish.kept` event of its own, with
  where it is and why in the words finish prints. A checkout of the target that the
  merge added and could not remove is recorded in the merge's own record. The build
  still finishes. A queue landing records them the same way.
- `moxi rounds show` lists what each build's finish left, under the build, and `--json`
  gives them as the build's `kept`. A round's card on the page counts them. Show's
  history and the page's events give a kept folder as the place it names on this
  machine, as the build's lines do; the record and the round's note keep it from `~`.
- `GET /api/name?name=&since=&until=`: the rounds one agent's name leads or builds in,
  with the step each is at, their events in the span and the operator's open questions
  asked in it that are the name's (those it asked, and those of the rounds it leads). The
  name is matched exactly, in comms' qualified form.
- The `round` block: one round as the page draws it, its lines, its open questions and
  the step opened with `Next` folded, placed by `round` and `stage`, live on the topic
  `rounds`, one vertical rail at 720 px and under. The page draws its own round lines with
  the same code.
- The `answers` block: the operator's open questions of one agent's name in a span
  (`name`, `since`, `until`, read as `/api/name` reads them: ISO 8601, UTC when no zone
  is named), or one `question`, each with its options, the recommended one marked, and own
  words. Picks and typing go into the page's tray as they are made; a
  document's blocks and the page share one tray, so a change shows in each at once.
  `Send N answers` posts only the block's own drafts, to the name, and shows each
  receipt. Desk only. The page draws its tray's rows with the same code.
- The board cuts no text. Its lines share one grid of five columns (name, stage, rail,
  where it is, age), each as wide as its longest entry, so the full flow's board with
  names of a busy project's length fits a 1280 px window; a board wider than its page
  scrolls sideways with the names held at the left. A name or branch over 40 characters breaks
  once, after the hyphen nearest its middle, onto two lines inside its line; the stage
  cell shows the stage id, the whole branch and `+N`. Every part of where it is shows,
  strip cards and the phone's strip rows wrap, and nothing on the page ends in an
  ellipsis. An unreadable round's reason wraps inside the board's shown width.
- Where it is reads as short codes, space apart, each in its weight with its words as
  its hover title and accessible name: `2Q`, `1D`, `1J`, `design back`,
  `B2 CI red`, `B2 back`, `B2 check failed`, `B2 waits`, `design changed`,
  `B7 start L`, `3 start L`, `check B`, `B3 verify C`, `3 check` and `-`. Roles read
  `L`, `B` and `C`, any other in full, and a stage's own line leaves out its stage id.
  `Key` lists every code with its words. `GET /api/rounds` gives each phrase part its
  `code` beside its `text` and `weight`.
- Each open round's lines, folds and opened lines sit in one box, 6 px from the next;
  the `round` block draws the same box.
- A `Last acted on` card reads the step its build is on in place of its last act:
  `check owed`, `verify waits`, `finish not due`, `landed` or `dropped`; and, when a step
  of its stage failed, `check failed`, `CI red` or `sent back` in its place, the red mark
  kept on its rail. `GET /api/rounds` gives each recent build its `on`, the step and its
  state. The record popover's events keep their act words.


- The read API gains `operator_items()`: what waits on the operator's answer, read with
  no git and no other process. It gives the open questions and the unruled major
  decisions as items, each with its project, round, id, text and time, and the open
  waiting items and logs that can't be read as counts.
- The `connector` extra, which brings the new `secrets` and `sessions` extras with it,
  gives the connector's `startup` tool its `questions` section, `Questions and decisions for you`: the counts,
  one line counting the open waiting items, which says they may be agents' own work,
  the rounds with questions and with decisions, most first, a line when logs couldn't
  be read, and the newest items, in at most six lines. Every line passes secrets' chat
  redaction with each local path cut to its last segment; while either can't run the
  section is off and its status row says why. rounds serves no tool there.
- The page's popover is moxi-ui's `<moxi-ui-popover>`: it hangs from its marker or card as
  before, under its line, else over it, else beside it, and Escape closes it. Needs the
  moxi-ui that defines it.
- The page acts, at a desk. An item's popover and the walk take the operator's answer:
  an option picked, an answer in the operator's own words, a request to explain, a park,
  an unpark, a ruling corrected, a decision accepted or rejected, a job done. Answers
  wait in a tray, `Your answers`, kept in the browser's storage, and
  `Send` sends it, or `Send now` one row. The page records the picks, decisions,
  done jobs, parks and unparks itself through rounds' own calls, each with a page
  pointer; own words and corrections go in the message to the agent chosen in the
  To picker (each round's lead by default, a project's lead marked `(the project's)`),
  who words and records them, and the row reads recorded once the agent's ruling
  appears. The message quotes the words as written and gives the command with
  `--text TEXT` for the agent's wording, so no shell reads the words. With comms
  installed one message goes to each recipient under rounds' send-only name; without it
  nothing is sent and the row shows the command a lead would run. Each draft gets a
  receipt, and `Sent` lists the sent drafts and the messages sent. A draft longer than
  the answers route takes stays in the tray with its row saying so. A draft of a round
  or project with no lead, as the board shows or the page server answers, offers no send
  to a lead: it stays in the tray until an agent is picked in the To picker.
- An act posted twice runs once: each act carries an act id, the page server answers a
  repeat from the receipts it keeps, and after a restart an event whose pointer holds
  the act id is that act's record, so it is not recorded again.
- `Unpark` on a parked question takes back the parking that stands, a ruling of
  `revoke:` that parking, whoever recorded it. A question offers `Unpark` while parked
  and its answer form while open, whatever its row in the tray says.
- `Drop this build…` on a step of a stage with an open build opens a confirm that names
  what the drop ends, removes and keeps, read fresh; the drop is recorded as the
  operator's with the page as the pointer, and with comms installed and a lead for the
  round, the lead is told what the drop removed and kept. A drop whose post gets no
  answer offers `Drop again` under the same act id.
- The page reads each round's lead, a question's prepared answer (its recommended option
  marked `recommended`), a question's record in every state with the ruling that put it
  there, and the parked questions, which the foot's count opens.
- A sent correction's row finds the ruling that replaced the corrected one through the
  record route's new `what=ruling` record, which gives a ruling of a round or project
  from its log, with the newest ruling that replaces it: the row reads `Recorded as
  C<n>` with who recorded it, and `Ruled as C<n> from <pointer>, not from this message`
  for a ruling recorded from another pointer. Every sent row, a round's as a project's,
  is read again at each new board value the page takes.
- New page routes, none open to the phone gateway: `GET /api/agents`, `GET /api/drop`,
  `POST /api/answers` and `POST /api/drop/build`. Nothing acts at phone width.
- `pointers.page_act` gives the act id a page pointer holds.
- A board line's stage name, its id and branch with the round's `+N`, is drawn in a
  cell of its own between the round's name and the rail, and the column labels put
  `stage` there too. The rail holds only its steps' markers, so its line runs unbroken
  from the round's own steps into the stage's, and no text sits on it. An unreadable
  round's line grows to hold its reason, which no longer spills onto the line above.
- Board lines are 38 px high, up from 34, around the same 34 px rail, so the ▼ over a
  line's current step stays 5 px clear of the step words of the line above, where it
  stood 1 px from them. An unreadable round's line keeps at least that height.


- A project's table takes three settings of its own, empty by default and with no
  `defaults.` form: `checklist`, items of an `id`, a line of `text` and the `skills` to
  load; `watched_paths`, entries of a `pattern`, a `note`, `skills` and optionally
  `only_new`; and `verifier_brief`, lines for a verifier. `moxi config rounds check`
  refuses a value that breaks their rules, with the key and the fix.
- A design's block gains a top-level `checklist` key, the items its work touches: a bare
  id for the round's project, `<key>:<id>` for a project a stage names. `fold` refuses a
  mark of no item and a block with no key while a weighed checklist is not empty; a
  change of marks is no change of records only. `open --checklist LIST|none` marks for a
  round with no design step, required while its project has a checklist, and any mark
  steps the round up to `full` at its opening: `flow.changed` by the lead with the marks
  as `marked`, counted in the numbers as `checklist_step_ups`, apart from `step_ups`.
- `next` names the marked items' skills: the design group lists the items to mark, the
  design's verification gives the marks, their skills and every item, and a build's
  steps give the marks and their skills; the commission block carries the same line
  above the repo's `brief`. A verifying group prints each `verifier_brief` line of its
  projects as `brief: <line>`. `show`, `show --json` and the round note give the
  round's marks with where they come from, under the same condition as `next`.
- The watched-paths guard, `rounds.watched-paths`, registered with turns through the
  `moxi.turns.guards` entry `rounds`: after a write to a path a project watches it adds
  one line with the note and the skills, once per agent, and never refuses. It runs
  only while `watched_paths_guard.enabled` is on, which `moxi install` asks about. The
  `turns` extra needs turns 0.2.8, whose `touched_files` it reads the written files
  with.

- A `ci.workflows` entry can read jobs by name pattern (`matrix = ["browser (*)"]`), name
  its run's `pick` job, and carry `reads_candidates = true`: a merge queue's candidate is
  then read by the entries so marked, and a build's check and the target's full run by
  the others. Where the pick job reads green, a matrix job it did not run reads
  `skipped`, which counts as green, and so does a pattern no job matches once the run
  has completed, when the pick picked nothing for it (its log's
  `picked for <pattern>:` line, else its `picked:` line, is an empty list); a pattern
  it picked something for reads `absent`. A job the entry names as itself never reads
  `skipped`: skipped, it reads `red`, and missing, `absent`. The packages the pick
  picked, from the `picked:` line of its log, are recorded in `ci.read`. The lander
  reads the target's head by the full run's workflows alone, so a candidate's scoped run
  at the same commit never stands in for it.
- A `ci.workflows` entry can carry `stands_for`, a table from a job of its run to the
  job of the target's full run it stands for (`stands_for = { scoped = "linux" }`); the
  config check refuses a value that is not a table of job names. The lander compares a
  red candidate's failures with the job each stands for, else the job of its own name.
  A failure whose log names no test is now the target's own only when that job failed
  in the target's run with no test named either, so a candidate's whole-tree failure is
  no longer excused because the target's job fails some test; and a failed test is the
  target's own only when the target's run fails that same test, so a job of the
  target's that failed with no test named no longer excuses a candidate's new test.
- A project's `private_files` lists files its repo neither tracks nor shows, such as an
  `AGENTS.md` that `.git/info/exclude` hides. `commission` copies each into the new
  worktree, never linking it, records each copy's source and `sha256` in
  `build.commissioned` as `brought`, and names each in the commission block. It refuses
  an entry that is missing, not a file, tracked at the commit the worktree checks out,
  or not ignored. The removal rule lets an unchanged copy go with the worktree and keeps
  the worktree for an edited one. A new finish gate, 11, refuses while any commit
  finishing would bring into the target holds a private file, a path under one, or a
  file where its folder would be; `check` reads it before it runs and `finish` again
  under its lock. `moxi rounds doctor` gains a private files row.
- The merge queue acts on a red, cancelled or absent CI reading only once its run has
  finished. Until every run such a read names reads `completed`, the candidate, rerun
  and main paths read it as pending: they rerun nothing, read no failure log, push
  nothing again and count nothing toward the failed reads. A reading green on the jobs it reads stands at once,
  while other jobs of the run still go. A batch or head `read` event held pending names
  the runs still going in `running`, and the lander's log and `moxi rounds queue` say
  the run is still running.
- With no `ci.ref`, a head that shows no run of the full workflows for ten minutes is
  given up (`no ref`) and the director told, so the lander can exit. `moxi rounds
  queue` names the last landing and its candidate's run, and where main's last full run
  was a candidate's run of the full workflows, says so with the ref it was pushed to.
- The lander tells a member's builder only while comms reads the builder's name as held
  by a live session; a builder passed over is neither sent to nor recorded. A member's
  notice that no name received goes once to the project's director, saying who it could
  not reach, also when that is known only once a send comms could not take ends
  `unsent`. A message counts as undelivered only when no name got its text, and
  `moxi rounds queue` names each send and a fix for a never-bound name and for a refused
  credential.
- `moxi rounds check --full` runs in a queue project: it runs and records the repo's
  `check.command` at the tip without reading or changing `land`, and a passing run meets
  the check step, the join's gate 3 and finish's, also after `land` is flipped to
  `finish`.
- The machine's check lock is taken in the order the checks asked for it, through a line
  of ticket files beside the lock (`check.line/`). A ticket whose process is gone (pid
  and start time, read the same way on every system) is removed at the next poll; one
  not touched for a minute is passed over until it is touched again. `--no-wait` is
  refused while a ticket waits, and the waiting line names the holder's round and stage,
  how long it has held the lock and how many are ahead. The holder keeps
  `check.holder.json` beside the lock, and `moxi doctor`'s new `check lock` row shows the
  holder, its output's size and last write and the line in order, and warns of a holder
  whose output has been quiet for 30 minutes, of a stale ticket and of a lock held with no
  holder record. A ticket or holder record that can't be removed while another process
  has it open, as on Windows, is tried again for a second and then left, so a removal
  never ends a check or loses its record.

## 0.1.3 (2026-11-23)

- Under a test, rounds refuses its own directories when no Moxi variable places them
  (`MOXI_ROUNDS_<KIND>_HOME`, `MOXI_ROUNDS_HOME` or `MOXI_HOME`), and a project's folders
  when no Moxi variable places the projects registry: those are the real ones. It raises
  `UnfencedTest`, an error that is not a `RoundsError`, before anything is written, and a
  command prints it and exits 1. A test is running when `PYTEST_CURRENT_TEST` or
  `PYTEST_VERSION` is set or pytest is imported. A process without those signs, another
  agent writing the same notes folder among them, is never refused.
- Every fixture of the tests' conftest that a test file elsewhere can borrow checks at
  setup that the test fence's homes are in the test's own tmp, so a borrowed fixture
  fails before it writes.
- Stacked builds: of two open builds where one's commits are strictly part of the
  other's, `finish` lets the one whose work reaches the target first go first and holds
  the other until that work is on the target, in place of refusing both for sharing
  commits. Normally the inner build goes first; an outer build already merged by hand
  goes first and records the landing. Builds that overlap, or hold the same commits, are
  refused as before. The rule holds under the finish lock too. `next` gives a held
  finish as waiting with the build to finish first; `show`, `list` and the drop refusal
  word each share as `inside`, `contains` or `shares with`, and each share in `--json`
  gains `relation`.
- `commission --existing` takes a branch strictly inside or around another open build's,
  and refuses one that overlaps or holds the same commits, naming the build and the
  relation, and one a recorded landing of another build already brought onto the
  target.
- A frozen copy edited after its freeze, as `design.md` was, is said to be so, with the
  new repair `mark ROUND --restamp --record PTR`, in place of asking for a fold. It
  records the copy's digest as the version's re-stamped one in a `repair` event,
  changes no standing, and an ended round takes it. `show` lists it under Repairs and
  on the versions line.
- The numbers: the step times are labelled as overlapping, and the numbers gain
  `round_time_s`, open to close, and `longest_gap`, the longest stretch with nothing
  logged with the steps due across it. `show` computes both for a round that ended
  before them; `list --numbers` sums `round_time_s` and says how many rounds hold it.
- One rule says whose an open decision is: the operator's exactly when the close waits
  for the operator's ruling of it, that is when the round's flow has a `ratify` step
  that is not skipped, the project's `ratify` setting names its weight, its stage is
  finished, and the build that finished it declared it. The close, the `ratify` step,
  the labels, the ratify export and `list --waiting` all read it. Under each open
  decision `show`, the note, `verdict` and `list --waiting` say `the operator's to
  rule`, `not yet put to the operator` while only its stage is unfinished, `not put to
  the operator (<why>)` for a major one, or `the lead's to settle` for a minor one, and
  in an ended round that it is left open. Under `majors+minors` the minor decisions
  of a finished build hold the close and the `ratify` step until the operator rules
  them. A round whose flow has no `ratify` step, or whose `ratify` is skipped, puts no
  decision in its export, which says why in `not_ratified`. The write that closes a
  round lists each decision of a finished build it left open, and `show` of an ended
  round keeps the list.
- The rounds page counts and walks only the decisions put to the operator, and a round
  whose open decisions are all not put to the operator is no longer drawn as the
  operator's turn. `list --waiting` and a project's export head their decision rows
  `decisions not yet ruled`, since the operator's minor decisions are among them. A
  round's ratify export with no decision to draw no longer says its flow ratifies.
- The lead settles a minor decision that is not the operator's:
  `mark ROUND B<n>.M<k> --accept|--reject --record PTR`, one `decision.settled` event.
  The close waits for every such one, in every flow, and a reject owes a fix as the
  operator's does. `mark ROUND B<n>.M<k> --major --record PTR` raises a decision to
  major, one `decision.raised` event; a settlement lapses once the weight rises. The
  operator's ruling of a settled decision replaces it and names its line,
  `settlement`. The numbers gain `settled`, read as zero in numbers written before it.
- User-facing wording names the operator neutrally: output, refusals, help, the export,
  the README and the shipped skill say "the operator" in place of a pronoun.
- `commission --existing` refused on a branch another build's landing brought onto the
  target now gives a second way that works: delete the branch, then commission without
  `--existing`.
- Tests: the rounds tests fail at setup when the test fence is not loaded, and a config
  path outside the test's own tmp fails the test.
- Answers prepared ahead: `next --schema answer` prints the block of a prepared
  answer, and `ask ROUND|PROJECT ID --prepared FILE` records one on a question that is
  open or parked: the key it recommends, how sure it is (`low`, `medium` or `high`) and
  why, the fact that would flip it, what it read, and each option's costs and what it
  forecloses. It has one option for each the question offers and no other; a question
  with no options takes them from the answer. A design's `[question.prepared]` is
  recorded by `fold` the same way, a records-only fold included, where it was refused
  before. No gate reads an answer. The newest is shown, and reads `prepared for other
  options` once an option is added or retired. `show`, its `--json`, the questions
  export, `list --questions` and the read API's `questions()` carry it, and `list
  --waiting` says of each open question whether its answer is current. The index keeps
  it, so rows written before read as stale and are answered from the logs. A question
  moved to another log takes its answers with it.

## 0.1.2 (2026-11-21)

- The rounds page, with the `ui` extra (`moxi-ui` 0.2.4 or later): at `/m/rounds/` in the
  browser UI shell, every open round as one line of its steps, the steps in columns lined
  up across rounds, with a line for each build in flight. It shows what waits on the
  operator with `Go through in order`, the ten builds last acted on, the rounds grouped
  as `Your turn`, `Stuck or red`, `Moving` and `Wrapping up`, the closed rounds folded,
  and the key. A marker opens its step's record, a question, decision or job in place,
  and the address keeps what is open. It reads only and writes nothing. At 720 px and
  under it is a column of rounds, each opening a sheet with a vertical rail. Its routes
  are `/api/rounds`, `/api/record` and the stream `/api/events`, none open to the phone
  gateway.

## 0.1.1 (2026-11-21)

- A round's lead: `open --lead NAME` names the agent who leads the round, and `mark
  ROUND --lead NAME` names a new one, written as `lead.changed` with the one before. A
  name is checked for its shape only. A round with no lead of its own reads its
  project's. `show` gives it in a line and in its `--json` head, each row of `list
  --json` and of the read API's `rounds()` carries it, and the round note has a line for
  it. The index gains a column for it, so rows written before read as stale and are
  answered from the logs.
- A page's act as a pointer: `page:<page>/<act id>@<UTC time>`, taken wherever a pointer
  is. `mark --shown` refuses a page's act from before a ruling it marks was recorded.
- `moxi_rounds.actors.default()`: the OS user an act is recorded as done by when no
  name is given, one answer for the command line and for a page that calls the verbs'
  functions in process.

## 0.1.0 (unreleased)

The first version. It keeps the record of a round and takes it from its design through
its builds, their checks, verification and finish, to the ratification of their
decisions and the round's close.

- Every setting carries page fields, which `moxi config rounds show --json` prints
  and the settings page draws: a plain label, a line where the label can't carry it,
  the unit of each number, and words for each value of `defaults.ratify` and
  `defaults.check_on`. rounds needs moxi 0.1.9 or later.
- A round's log writes a path under the home folder as `~/<rest>`, and the home folder
  itself as `~`: a build's worktree and scratch folder, a check run's argv words and
  output file, the argvs of a read of CI, the argv words of a command step in the
  round's flow, and a report or brief kept outside the round's folder. A path read from
  the log is expanded before it is used, so a log whose paths were written with `~` is
  checked, finished and swept, and an older log that holds the whole paths reads as
  before. Only `~` and a path that starts with `~` and a separator are expanded; `~user`
  is read as written. A check run recorded with `~` counts against the command that
  names the whole path, and the other way round. A word of a command step's argv in the
  round's flow that is `~` or starts with `~/` runs as the path under the home folder.
  A rounds without this change reads a log written with `~` paths as relative paths, so
  it shows builds as not clean or not there and keeps their folders rather than
  removing them; update rounds first on every machine that reads the same notes.
- `moxi rounds finish` is refused while a process uses the build's scratch folder,
  naming the process. `finish` and `drop` don't move a scratch folder a process uses:
  it stays for the sweep of leftover folders, named with the process, and a drop goes
  through.
- `moxi rounds check` holds the machine's check lock while its command runs, so one
  check runs at a time on the machine; another run waits for it, or with `--no-wait`
  is refused. A run with no `timeout_s` from the call, the check or the step stops at
  3600 s, and a run at its limit gets SIGINT and 30 s later SIGKILL. rounds needs moxi
  0.1.11 or later.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_rounds.api`: `round` is now `round_data`.
- `moxi rounds open`, `fold`, `verdict`, `commission`, `check`, `finish`, `ask`, `rule`,
  `mark`, `next`, `show`, `list` and `drop`.
- A round's log and a project's log, in the project's rounds folder, with the generated
  `round-note.md`, `rulings.md` and `questions.md` beside them.
- Questions with options, in a round or on a project's list, adopted into a round and
  moved out of one.
- Rulings of a round and standing rulings of a project, each with a pointer to where the
  operator said it; a later ruling replaces or revokes an earlier one.
- Each ruling is printed as recorded, marked once it was shown to the operator, and
  listed until then; a read-back covers a project's whole list.
- `list --waiting` across projects, and the questions of a round or a project written
  out as markdown and as data.
- Flows: a round follows the steps its log recorded. `mark --flow` moves it up to a
  heavier flow, the ruling `flow:NAME` moves it anywhere, and the ruling `skip:STEP`
  says a step is not done. `skip:docket:B<n>` lets one stage past the questions that
  hold it.
- `fold` freezes `design.md` as a numbered version and records what its data block
  declares. It adds questions, stages and wider holds at once, and keeps what the block
  takes away as pending until a verdict or a ruling applies it.
- `verdict` records a design report's verdict against the version its pass read. The
  design's standing is the newest verdict of its current version.
- Verification is bounded: one full pass, then re-checks of what changed; `publishable`
  is final; `fold --records-only` needs no pass; after two verdicts in a row that send
  the design back, the lead decides with `mark thread:NAME --close` or `--accept-risk`.
  A second full pass and a report by a model below its pass's tier are recorded with a
  flag and refused nothing.
- Stages: a design plans its builds, each with a repo, a branch and the stages it waits
  for. `mark B<n> --after` adds a wait, and the rulings `unafter:` and `unstage:` take
  a wait off and take a stage out of the plan. A question holds up the stages it names,
  and may be parked until one is finished.
- The trace check, for a project that sets `trace`: a design carries a row for every
  ruling it follows and every commitment it makes, checked when the version is frozen.
  `open --inherits` names the standing rulings a round starts from.
- `commission` builds a stage once its step waits for nothing: the branch cut from the
  target, its worktree and scratch folder each with a marker, the build recorded with
  its id and host; a rerun keeps only its own stopped run's worktree and the base its
  branch was cut from. `show`, the round note and `list --waiting` give each build with
  its state read from git.
- `commission` prints the commission block for the builder's brief, with the rulings the
  design cites for the stage as they stand now, then tells the lead which of them the
  operator has not been shown and which standing rulings in the repo's scope no row
  cites. `next` tells an open build each ruling recorded since its block that reaches
  its stage.
- `commission ROUND --repo KEY --branch NAME`, in a flow that does not verify its
  design, declares the stage as it commissions it, with `--slice ID=TEXT --minutes N`.
  Such a flow builds one stage in a repo. A repo's branch has one open build across
  every round. A stage whose build was dropped is commissioned again under its id.
  `next` points a plan of five or more builds at child rounds.
- `check` runs the repo's declared check for a build at its tip, in its clean worktree,
  with no shell, stdin closed and no `GIT_` variable, its output in the build's scratch
  folder and its process tree ended at its time limit, and records the run with its
  commit, merge-base, argv, exit code and duration. A run whose tip moved or whose
  worktree changed meanwhile records nothing. A check counts only at the tip it ran at
  and with the command the repo declares now; `show` and the round note give each
  build's newest run.
- A project may declare `ci`: in its repo `check` pushes the tip to `ci.remote`, runs
  the local part under `check.local` unless it passed at the tip, and reads CI through
  two commands printing JSON, by workflow file path, recording `ci.read`. A green
  reading with the local part passed meets the check step; `check --full` runs the full
  check, which meets it whatever CI reads. `next` and `show` give each build's newest
  reading, `next` says what each form still owes, and the doctor's `ci` row says
  whether CI can be read.
- `check --step NAME` runs a command step of the user's own from the round's flow the
  way `check` runs the repo's check, and records the run under the step's name. The
  step is done once its newest run passed at the build's tip; `next` prints the command,
  and `show` and the round note give each such step's newest run.
- A stage's `build` step is not due until it is commissioned, ready until git reads its
  build as holding work or merged, and done from then on. `next`, `show`, `list` and the
  read API read git for it, so a round moves from `commission` through `build` to
  `check`.
- `verdict` records a build report against the head it read, the tip of the build's
  branch or an ancestor of it, and refuses the builder's own. Its findings become the
  build's, and the newest report that lists one sets its state; a report lists every
  open finding, and a new one takes an id no earlier report of the stage used. The
  verb prints what the build's finish still waits for, and `show` and the round note
  give each build's newest verdict and findings.
- A user command step waits, as `check` does, for a clean worktree.
- `mark ROUND B<n>.L<k> --fixed --commit SHA... --no-behaviour-change`: the lead marks
  a minor or note finding fixed without a re-check, naming every commit of the fix. A
  build's `verify-build` step is done once its newest report is publishable and every
  commit since the head it read is named by such a mark or is a merge of the target
  that brings no change to the build's paths; otherwise `next` says a re-check is owed
  and the range it reads.
- `show` and the round note say how far the target moved under each open build since
  its newest verdict, and whether that owes a re-check: one is owed when the target
  changed a path the build changes, or a lockfile or a path of the repo's
  `shared_paths`, or when a merge of the target into the branch after the verdict
  brought such a change or came with commits of the build's own.
- Waiting items: each `[[wait]]` of a build's report, work that can't be done without
  the operator, is an open item of the round, `B<n>.W<k>`, from the moment the report
  is recorded. It holds the round's close and no finish, shows in `show`, the round
  note and `list --waiting`, and ends with `mark ROUND B<n>.W<k> --done --record PTR`,
  PTR a pointer or a commit of the build's repo. A later report of the same build may
  list the item again with the same sentence.
- Decisions: each `[[decision]]` of a build's report, and of a majors report for the
  ones no build report carries, is a record of the round in a question's basic form,
  `B<n>.M<k>`, with the options `accept` and `reject`. A later report may list one again
  as heavy or heavier, never lighter. `rule ROUND B<n>.M<k>=accept|reject --record PTR`
  rules it, a later ruling replaces it and `revoke:` takes it back; a rejected one is a
  waiting item until its fix is marked done. Unruled majors show in `list --waiting` and
  a project's export; every decision shows in `show` and the round note.
- `verdict` records a report of a report step of your own (`kind = "step"`): its
  findings are the build's, kept with the step that raised them; a step's report lists
  and sets only its own step's findings; the step is done once its own newest report
  is `publishable` and counts at the tip.
- The lead's two repairs, each one `repair` event, shown in `show` and the round note:
  `mark ROUND B<n> --resync` reads git again for the base of the stage's open build
  and, only once the target's history was rewritten under it, moves it to the newest
  commit of it the target still has; `mark ROUND REPORT.md --reread` reads a recorded
  report again at the bytes its verdict recorded and adds the findings, waiting items
  and decisions the record lacks, refused when it would take away or change anything.
  Neither names a ruling, a skip or a verdict word.
- The `finish` step of a stage reads its ten gates at the build's tip: verification that
  counts there, no open finding, the check (or CI's form of it), no question holding
  the stage, no drift re-check owed, the tip holding the target where `check_on` is
  `merged` or the check was met by CI alone, a clean worktree and a branch still at the
  tip, every step of your own done, a build with work, and no commits shared with
  another build. `next`, `show` and `list` read it, and `verdict` prints each gate that
  does not hold, by number, with the command that meets it.
- `moxi rounds finish`: once a build's gates hold at its tip, it takes the finish lock,
  reads again the gates a move of the target can change, merges the tip by its commit
  id into the target with a merge commit, recording the action under its id with where
  it landed and the target before it, and records the build finished when the gates
  read on the log still hold at the tip it merged, even if the branch has moved since. A conflict is aborted and refused; a failed action is
  recorded and undoes nothing, and the next finish runs it again; an action recorded
  `ok` at the tip is not run again. A merge already on the target, made by hand, by a
  fast-forward of the target or by a finish that stopped before recording it, is
  recorded `found` with where it landed and the target before it, and is not made
  again; a hand merge is printed as `found hand merge <commit>:` with what it put on
  the target. A `push` action pushes the target at the merge's landing, or with no
  merge before it the build's branch at the tip, both by commit id; a `command` action
  runs in the build's worktree with its placeholders filled and its output the
  caller's, `started` recorded before it runs. A command that started and has no
  result is run again when its `repeat` is true, or once with `finish --again ID`, and
  is refused otherwise, naming both ways on; the finish row in `next` and `show` waits
  where `finish` would refuse. The ruling `skip-action:B<n>=ID` is the operator's
  skip of one finish action for one stage: `finish` passes it as done, `show` lists
  it with the other skips, and it is replaced or taken back like any skip.
- The removal rule: a build's worktree or scratch folder is removed only when rounds
  made it on this machine (its place under rounds' roots, no link below them, its
  marker naming the build) and no work is lost (git read with the settings that hide
  work overridden: no change, untracked or hidden path, ignored path outside the
  `disposable` globs, unreachable commit, checked-out submodule, lock or mount inside).
  `finish` removes the folders and deletes the branch after a merge while the branch is
  at the tip it finished, and only the scratch folder with no merge; both drops remove
  the folders of the builds they end. A folder kept is named with the check that kept
  it. `defaults.disposable` sets the globs. The finish gate on the worktree reads git
  the same way.
- `drop --leftovers [--remove] [--json]`, the sweep of the folders ended builds left on
  this machine: candidates only from finished and dropped builds' records, the removal
  rule's two halves, then every log read, no process using the folder (through psutil,
  now a dependency) and nothing in it changed within `sweep.grace_hours`. A dry run
  until `sweep.armed` is true; one run at a time, starting no removal after 60 seconds;
  each removal and trash move and delete is a line of `sweep.jsonl`, the store `sweeps`.
  `finish` and `drop` write a line there for each trash move and delete of theirs, so a
  trash entry one of them left when stopped is deleted by the next sweep. The doctor's
  `leftovers` row is its dry run.
- A round whose flow has a `build` step closes itself once every stage in its plan is
  finished, no build is open, every major decision of a finished build is ruled and
  every finished build has a report that declares its decisions, unless `ratify` is
  skipped or the project's `ratify` is `off`.
- The `ratify` step: ready while a major decision of a finished build is unruled, each
  named with the command that rules it; done once none is left and the plan is
  finished, or when the project's `ratify` is `off`.
- A round's numbers, counted from its log, in the `round.closed` or `round.dropped`
  event that ends it, with the time it spent at each step; `show` gives them, `retro.md`
  is written beside the round's note from them, and `list --numbers` sums those of the
  closed rounds.
- The retro step: due once a round's close waits for nothing else, with the numbers as
  they stand in `next`; a retro report recorded with `verdict` makes it done, and the
  round closes on it.
- The sweep at a session's start: with turns installed, a listener on `ready` starts the
  sweep in a detached process when `sweep.at_start` and `sweep.armed` are both on and
  the last removing run began more than ten minutes ago, and returns at once.
- `mark ROUND B<n> --brief FILE` sizes a worker's brief: its data block names one
  slice of the stage within `slice_minutes`, or one verification, or neither for a
  stage that declares no slices, which is one slice; the pass is recorded as
  `brief.sized` with the brief's SHA-256. `fold`, and `commission` where it declares
  the stage's slices, warn of a slice over the limit; `show` and the round note say which slices of an open build have a sized
  brief, and `next` names the ones that have none.
- `drop ROUND B<n>` drops one open build: the lead's when git reads it gone, or empty
  with no commit of its own and sharing with none, else the operator's. It records the
  branch's tip, deletes nothing and keeps the build's folders; the stage stays owed. A
  round's drop ends its open builds the same way, and the lead's is refused while one
  is not the lead's. `show` and `list --waiting` name who drops each build to look at.
- `rule ROUND credit:B<n>` credits to a build what its target gained by a fast-forward
  with no reading of the build's: the build reads `merged` until `revoke:` takes it
  back.
- The finish lock: one finish at a time per repo and target, held as the ref
  `refs/rounds/finishing/<into>` (or the repo's `lock_ref`) pointing at a blob with the
  holder's line. A holder on this machine whose process has ended is cleared in one
  swap that git lets only one finish make; any other holder is named with the git
  command that clears it. The doctor names a lock older than an hour.
- A round's export has two views, both when `--view` is left out: `docket`, its open
  and parked questions, and `ratify`, the unruled decisions of its finished builds,
  which it names under `covers`, as the project's `ratify` setting picks them (`majors`,
  `majors+minors` with the minor ones as one group of ids, or `off`). The major
  decisions of builds not yet finished are listed under `later`. A build answers only
  for the decisions its own reports declared, so one only a dropped build declared is
  in neither list. A decision that forecloses a capability is always an entry of its
  own, marked `alone`.
- `ask ROUND TEXT --build B<n>`: the lead asks a question that came up in a build; it
  comes from the build at its branch's tip, and is listed as asked by the lead for the
  builder.
- `next` says the step a round is at, who does it and at which tier, what they read,
  the command that completes it and what it waits for; `next --schema` prints the empty
  data block of a report.
- `next` with no round, run in a build's worktree, finds the open build by its repo
  and branch and says its round's next step.
- A round whose flow has no `build` step closes itself, on the write that leaves every
  step done or skipped, no question open or parked and no stage in its plan. The verb
  whose write closes it says so in its last line. `show` says what an open round's
  close waits for, and `list --closed` lists a closed round with when it closed.
- The read API, interface 1: `rounds`, `round`, `waiting`, `questions`, and `builds`,
  each open build with its state read from git.
- Doctor rows for git, each project's rounds folder, each log, the index, CI in each
  repo that declares it, finish locks and the sweep's dry run.
- One shipped skill, `moxi-rounds`, placed for each harness at install: the judgment the
  gates leave to the lead and the checkers, with no command manual.
- Config: `defaults.dir`, `defaults.flow`, `defaults.trace`, `defaults.idle_days`, `flows`,
  `tiers`, `models` and per-project tables. `defaults.dormant_days` and
  `defaults.sitting_at`, for parts not built yet, are declared and checked, and nothing
  reads them.
- Not in this version: prepared answers, the suggestion of a sitting, parent and child
  rounds, and `list --dormant`.
- rounds needs moxi 0.1.7 or later and moxi-projects 0.1.4 or later. The `notes` extra
  gives a project that names no notes folder notes' default one.

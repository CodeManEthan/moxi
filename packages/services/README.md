# moxi-services

Moxi's services: one list of every daemon and timer on the machine, with start, stop,
enable, disable, add, remove and watch.

[Moxi](https://github.com/CodeManEthan/moxi) is a harness for running many AI
coding-agent sessions as one system, built as modules that plug together; services is the
module that shows and runs the daemons and timers they, and you, keep on the machine.

```
moxi install services
```

## Three kinds of row

- **A module's** daemons and timers, as each installed Moxi module declares them:
  `notes/snapshot`. They come and go with their module. Enable and disable flip the
  switch the module declares for them (`moxi config set`); one that declares none can be
  stopped, not turned off. services' own timer is one of these too: `services/alerts`.
- **A command you add**, which Moxi writes as a unit for your system's supervisor
  (systemd, launchd or the Windows Task Scheduler): `services/web`, or just `web`.
- **A unit already on your system** that you adopt: a systemd user unit, a launchd agent
  in `~/Library/LaunchAgents`, or a scheduled task. Its own file is never written.

Names are unique across projects, and `alerts` is taken: it is services' own timer.

## Commands

```
moxi services list [--project KEY] [--kind daemon|timer|triggered] [--health] [--json]
moxi services show ID [--json]
moxi services add NAME [--timer (--every N | --at TIME[,TIME...] [--days mon,...])]
                       [--cwd DIR] [--health "CMD ARGS"] [--project KEY]
                       [--launches-session] [--doc TEXT] [--enable] -- ARGV...
moxi services add NAME --unit REF (--enable | --disable)
                       [--timer [--every N | --at TIME[,TIME...] [--days mon,...]]]
                       [--health "CMD ARGS"] [--project KEY] [--launches-session]
                       [--doc TEXT]
moxi services add NAME --unit REF.service --triggered [--project KEY] [--doc TEXT]
moxi services remove ID
moxi services start ID...
moxi services stop|restart ID... [--force]
moxi services enable ID...
moxi services enable ID --approved comms:<id>
moxi services enable ID --request RID
moxi services disable ID...
moxi services pause ID... [--for 1h | --keep "WHY"]
moxi services resume ID... [--kept]
moxi services approve ID
moxi services decline ID
moxi services revoke ID
moxi services note ID --approval PTR
moxi services watch [ID...] [--every-s SECONDS] [--json]
moxi services alerts [--dry-run] [--json]
```

A command you add starts off unless you give `--enable`. `stop` stops a daemon until the
next login or start, and is remembered; it changes nothing about whether the service is
on. Adopting a unit takes `--enable` or `--disable`, so the row says what is true; with
neither, `add` tells you what the supervisor reads now. The exception is `--triggered`:
a systemd service that runs when another unit's run ends (an `OnSuccess` or `OnFailure`
unit). It takes no `--enable`, `--disable`, `--timer` or schedule, and the row is stored
on. It takes no `--health` either, since a health check runs only on a running daemon,
nor `--launches-session`, since only a timer's run asks before it spends usage. `enable`
and `disable` of that row are refused; turn off the unit whose run starts it. `start`
runs it once and `stop` stops a run. Off systemd, `--triggered` is refused.
On Windows an adopted task is a daemon, judged by whether its process runs, unless you
give `--timer`; give it for a
scheduled task, or for a launcher whose action starts a program and exits.

An adopted timer may take `--every`, or `--at` with `--days`: the schedule its unit
already runs on. Moxi records it on the row and never writes it into the unit, whose own
schedule still decides when it runs. The terminal's `list` and `show` print the recorded
schedule. At the desk, opening the row reads the supervisor's schedule. If a completed
read gives no usable schedule, the row can show the recorded one. The alerts pass counts
a timer's silence by that period, so an adopted
timer the gate wraps is counted only when it has one, and a schedule that is wrong makes
the count early or late for that row alone. No verb changes it later: `remove` the row
and `add` it again.

A timer's `--at` times are times of day in either clock (`--at "9:00 AM, 5:30 PM"` or
`--at 09:00,17:30`), and a schedule runs in the machine's own time zone. Every time
services shows (when a daemon started, a timer's runs, a stop by hand, `watch`'s lines, a
schedule's times, and the page's) follows the core's `time.zone` and `time.clock`
settings; a schedule's times say `machine time` when `time.zone` names another zone than
the machine's. `--json` keeps UTC ISO 8601 times.

Turning a timer or a daemon on (`enable`, or `add --enable`) needs the operator's
approval of exactly what it runs and when, unless the operator runs the command at their
own terminal. That is one test, the core's `moxi.terminal.person()`: terminals on standard
input and output, no agent harness (Claude Code, Codex or OpenCode) above the run, and a
process walk that finds nothing of Moxi's above it and nothing it can't place. Their
turn-on acts at once and records an approval of the row as it then stands. Any other run
of `moxi services` (an agent's session, a pipe, a unit, a scheduled run, a run with no
terminal) goes through only on an approval of the row as it is now, and so does the page,
unless it carries your mark (below). Without one, `add` adds the row off, and
services records a request, prints a block that says what the row runs, where and when,
with a two-word code, names the ways to approve that work here, and exits 3. Once the
operator has approved it, the same command goes through. A row has one request at a time;
asking again shows the same code until the row changes. A timer of a module turned on
with `moxi services enable` whose unit is not written yet gets one more line, naming
`moxi install <module> --units-only`, which writes it. A module's timer with no switch
has no on and off, and `enable` of it is refused, but while its unit is not written as
declared `enable` is the write of that unit, which `moxi install <module> --units-only`
keeps for the person at the keyboard: at your own terminal it writes at once, and from
any other run it takes the same request, block, code and ways to approve (the launcher's
door aside). Such an approval covers that one timer as declared, is used by one write
and ends with it, and turns no switch. It is a fence,
not a lock: a program that clears its environment and runs outside the agent's process
tree is not caught.

- `moxi services approve ID` shows the block and asks `Approve? [y/N]`; the end of the
  input is a no. It approves the waiting request, or the row as it is now when none
  waits, and turns nothing on: it prints the `enable` command that does. When the row
  changed while the question stood, it approves nothing and records a new request.
- `moxi services decline ID` asks the same way, ends the waiting request and any
  approval, and keeps the decline by the row's name. The same turn-on of the unchanged
  row is then refused with the decline's words; a changed row, or one removed and added
  again, asks anew, and its block says when the operator declined.
- `moxi services revoke ID` ends an approval or a waiting request, for anyone, and
  leaves the row on or off as it is; `disable` turns it off.
- `moxi services enable ID --approved comms:<id>` takes one ID and reads that comms
  message (comms' interface 8) as the approval. It counts when comms attributes its
  author as verified and the author is comms' connector identity, or is the operator
  with comms' person mark; it was sent after the request; and its text says `approve`
  and the request's two words, with no `no`, `not`, `don't`, `never`, `deny`, `decline`
  or `disapprove`. Then the approval is recorded and the row turned on in one command.
  The refusal names this way only when comms reads the connector's chat as linked. From
  the operator's own terminal `--approved` isn't needed, and the message isn't read.
- A typed yes: in a Claude session, the operator may type `approve` and the request's two
  words to the agent that asked, at its terminal or from the Claude apps through Remote
  Control. services' prompt-approval guard (`services.prompt-approval`, a turns guard)
  reads that turn's prompts before the agent's next `moxi services enable ID` or `add NAME
  ... --enable`, records the approval when the words are there with no word of refusal and
  the row is unchanged, and the command goes through. A prompt sent from the Sessions page,
  another agent's message, the prompt the session was launched with and a subagent's call
  approve nothing. The guard runs only while `prompt_approval.enabled` is on, and it ships
  off. The refusal names this way only in a Claude session that has a window and runs the
  guard now (turns' interface 13). Another program can type that yes into an agent's
  session, and Moxi can't tell: to Claude Code, words a program types or pastes into the
  terminal look the same as the operator's own.
- A plain yes, through the launcher: with the launcher installed (the `launcher` extra,
  interface 12), an agent's refused turn-on also asks the operator through the launcher's
  door, and the request keeps that ask's id (RID) beside its code. A plain "yes" there,
  or one the operator types to the agent and it quotes with `moxi launcher answer RID yes
  --said "THEIR WORDS"`, approves the request; the agent then runs `moxi services enable
  ID --request RID`, or the same command without `--request`. The command exits 75 while
  the ask waits at a door, and 3 when it reached none. A "no" there is a decline. The code
  and every way above still work beside it; the refusal names the plain yes where the ask
  takes one, and the code only for a way where it doesn't. A request longer than the
  launcher takes is asked only by the ways above. Of a yes and a no for one request, the
  later counts. The operator's own act on the row (`approve`, `decline`, their `enable`
  or `disable`, `revoke`, `remove`) ends the request and its ask alike, so a yes given
  before it counts for nothing; services then tells the launcher to let the ask go, at
  once and again on each later changing command and watch pass until it can. A row behind
  a settings switch counts a yes only while the core's settings history shows no change
  of the switch since the request, `moxi services`' own aside; otherwise it is asked
  again.

`approve` and `decline` work only at the operator's own terminal; from any other run they
exit 3 with nothing asked or written. An approval holds while the row's digest is the one
approved: a written row's kind, command, directory, schedule and `--launches-session`; an
adopted row's unit definition as the supervisor holds it (the gate services adds left out,
a pending daemon-reload read as a change) and `--launches-session`; a module row's
declaration of every unit its switch turns on here. It ends when the row changes, when the
operator turns it off with `moxi services disable`, when it was turned off some other way
than through `moxi services` after it was used (the operator's own turn-on, and an
approval given while the row is on, are uses), and on `revoke`, `decline` or `remove`. A
`disable` from any other run of a row that is on is a pause: the unchanged row may be
turned on again on the same approval. Its `disable` of a row already turned off some other
way pauses nothing: the approval has ended. A pause lasts only while the row stays off: a
paused row turned on some other way keeps its approval, and the next off made some other way
ends it. An on and an off both made some other way during a pause go unseen, and leave the
approval standing, when no `enable`, `disable` or alert pass of services came while the row
was on, except on a module row and an adopted Linux timer, whose switch's last change the
settings history names. `show`, `list --json` and the doctor read a changed row as
changed since approved, and change nothing.

**The operator is told.** A timer they approved that changes is turned off, its approval
ends, and they are told: at once when a `moxi services` command finds the change (it
prints so), else at the next pass of the approval watch, up to 15 minutes later; until
then the changed timer runs. What counts as a change is the row's digest, and for a
timer services or a module writes also a unit whose program is no longer the one Moxi
wrote; a module timer is compared with what the core last wrote for it, so an install
that kept the old unit ends nothing. A changed daemon they adopted keeps its running
process, and its new definition is held back (`moxi.units.hold`) until they approve it
and it is turned on, or the row is removed. A daemon that a Moxi module ships is never held
back, since it may carry the messages and the page. When the program its unit starts,
read past Moxi's own gate, is no longer the one Moxi wrote (`moxi.units.written`), and
the operator didn't approve it as it stood, the approval watch puts Moxi's back
(`moxi.units.put_back`) and tells them, naming the copy of each file it changed: the
whole old file, kept in its own folder under `put-back` in services' state. The message
says what went by the files that were put back: from a systemd drop-in only its program
lines go and its other lines stay; a systemd unit file or socket, a plist or a task is
written again whole as recorded, so any other edit in it goes too. The process that runs
is not stopped; what was put back starts next. A put-back that didn't finish, or left a
file that still sets another program, is told as that, once, and not tried again until
something changes. Any other change stays, as the core's `moxi.units.definition` reads
it: on systemd the environment wherever it is set (`Environment`, `EnvironmentFile`,
`PassEnvironment`, `UnsetEnvironment`), the working directory and the other commands;
on launchd any other plist key. The row reads changed since approved, they are told once
of it (naming `PATH`, `PYTHONPATH`, `LD_PRELOAD`, an environment file, another command
and the like), and approving it covers it. A put-back that leaves such a change tells of
both in one message, and where the page offers it the message names its Put it back
("Approving on the page", below), which puts every such change back for them. A row whose
approval stands but whose files couldn't be read reads not known, and the watch tells
nothing of it. On Task Scheduler only the program is compared, since the task
Windows gives back holds more than Moxi wrote. A change approved as it stood that goes
again is told the same way, as a version not approved, unless `moxi install` wrote the
unit since. A change `moxi install` wrote keeps the approval when every unit of the
switch is the one its declaration asks for and was among those the approval covered, and
the approval held no change of the operator's own, and they are told; an approval that
held one is for that version alone, so the install's message lists that daemon as
changed and not approved, with its request; a unit an upgrade takes away leaves the approval going on. An approval
covers the units its block showed, so an upgrade that adds a daemon under an approved
switch (a renamed one counts as new) leaves the approval as it was given: the row reads
changed since approved, both daemons run, they are told once that `moxi install` added
it, and approving that version covers both. The new daemon's own row has no approval
until then. Each pass tells one message of each kind, and the
delivery joins what is owed into one. They are told too
when an approved row is turned off outside Moxi (not by them, and not by an agent's
pause), when an approved row is removed by any run but theirs, when a row or a timer no
row holds is found running without approval, and when the approval watch was off or
missing while something was approved; never of their own off, removal or decline, or of
an agent's pause or resume. What they must hear is recorded with the approval's end,
before anything is turned off, and is owed until it is delivered: as comms mail to the
connector identity through comms' teller, then a ring of their chat ("a message about
your timers is in your comms mail (check_messages)"), tried again with no end date until
a ring is accepted. The agent that asked under a comms name gets a copy. Each message
gives the row's code ("Its code is amber fox") and never the words of an approval, so a
message quoted back approves nothing. A setting that changes what an approved timer does
is in neither its declaration nor its unit, so it isn't seen.

**The approval watch**, `services/approvals` (or the first free `approvals-2` and on,
when a row of yours already has that name), runs every 15 minutes while any approval, a
turn-off still to finish or a message not yet delivered is on record, and has no unit
otherwise. Each pass reads every approved row against its supervisor, finishes what a
stopped run left, delivers what is owed, and looks for what runs without approval. Only
the operator can stop, disable or remove it; the schedule guard refuses the raw
`systemctl`, `launchctl`, `schtasks` and `ScheduledTask` forms that would. A `moxi
services` command that changes something delivers what is owed before and after its own
work, and puts the watch back when it finds it missing or off, telling the operator; a
delivery that fails never fails the command. `moxi install services` tells, in one
message, of everything already running without approval, records each as told so it is
told once (a row approved since is told of again), and approves nothing. With the watch
stopped from outside Moxi and no `moxi services` command run, nothing is checked or
delivered until one runs; `moxi doctor` shows it.

`moxi services note ID --approval PTR` keeps a pointer to a record of the operator's yes
beside a row, with who wrote it; `show` and `list --json` give it. It approves nothing.

An adopted unit that another run adds with `--enable` while the supervisor reads it fully
on (a timer's schedule armed, a daemon starting at login and running) is registered on
with nothing changed, and reads as running without approval until the operator approves
it or it is turned off; any other is stored off and left as the supervisor has it. `show`
and `list --json` give each timer's and daemon's approval state: `none`, `waiting`,
`declined`, `approved`, `running without approval`, `changed since approved` or `ended`,
and a waiting request's launcher RID where it has one.
The page asks for approval too. On a page that carries the operator's mark, turning a row
on, or adding one turned on, acts at once and records their approval. A page without the
mark, one an agent's session opened included, asks for approval as an agent's `enable`
does, and its turn-off only pauses an approval ("Approving on the page", below).

Exit codes: 0 done; 1 an act failed, or the state read after it doesn't match; 2 asked
wrongly; 3 refused; 75 busy, try again. Given several ids, a verb acts on each and exits
with the worst.

`moxi doctor services` also warns of the rows running without approval, in one
`approvals` row that counts them and names the first few, and of each row changed since
it was approved. It fails for each message the operator hasn't heard ("the operator
hasn't been told that services/NAME was turned off"), and while something is approved
and the approval watch is off or missing. It warns for each timer this account has armed that no services
row or Moxi unit holds. Its fix is a
`moxi services add NAME --unit REF --timer --enable` command: `--timer` preserves its
kind on every system, and `--enable` keeps the already-running schedule on while services
registers it. When the account's armed timers can't all be read, or the read takes too
long, one `timer inventory` warning says so and why.

## Alerts

services has one timer of its own, `alerts`, which runs a pass every 15 minutes once you
turn it on (`moxi config set services alerts.enabled true`; it ships off). It needs the
`comms` extra and a queue owner in comms (`moxi config set comms policy.queue_owner
NAME`). Each pass runs `moxi doctor --json` as a child process, bounded at 300 s, and
reads services' own verdicts, and tells the queue owner, under services' send-only name,
when a doctor row reads `fail` (or a timer's last run failed) in two passes in a row. It
reminds once a day while the row keeps failing and says once when it clears. A pass
that can't run doctor, or a previous pass that did not finish, is told too. A pass that
couldn't read where a row comes from (the doctor child failed or ran past its bound, the
supervisor gave no unit a state, or services' store can't be read) says nothing of that
row: it is neither cleared nor counted, and an alert already told is not told again when
the source answers. An alert the
owner doesn't read now (its session is cold, or the send was refused) is copied to
comms' connector identity and rings the operator's chat once, if ringing is on in comms.

`moxi services alerts` runs one pass by hand; `--dry-run` prints what would be told and
changes, sends and rings nothing. `moxi doctor services` shows the `alerts` row: `off`
while the switch is off; `warn` without comms or a queue owner, or when a ring in the
last day answered `off` or `failed`; `ok` with the last day's alerts counted by who
read them. The pass keeps its record in `alerts.json` in services' state directory;
losing it only starts the counts again.

The timer is a row like any other: `moxi services list` shows it as `services/alerts`,
`moxi services enable services/alerts` and `disable` set `alerts.enabled`, and its
silence is counted like any timer's. A pass that crashed is told once, as `alerts pass`,
never also as the row's last run. Its name is taken, so `moxi services add alerts` is
refused. A row you added under that name before it was taken is hidden: `list`, `show`,
the page and the pass read the timer in its place, `moxi doctor services` warns of it,
and `moxi services remove alerts` removes it, leaving the timer and its switch as they
are.

## The schedule guard

With turns installed (the `turns` extra) and its switch on (`moxi config set services
schedule_guard.enabled true`; it ships off), services gives turns two guards that work as
one, `services.schedule` and `services.schedule-scripts`. Before an agent's shell call runs (Claude Code's `Bash`, `Monitor`
and `PowerShell`, Codex's `Bash`, OpenCode's `bash` and `shell`, Pi's `bash` and
`powershell`), it refuses a command that would make something run later, again, or at
login without the agent there, and names the `moxi services` command that does the same
as a registered service, which asks the operator's approval:

- a timer or a scheduled job: `systemctl enable`, `start` and the other turn-on verbs on a
  `.timer` or a `.target`, `systemctl edit` of a timer, `systemd-run --on-calendar` and
  the other `--on-*` options, a D-Bus call to `systemd1` that starts or enables,
  `crontab -e`, `crontab -` and `crontab FILE`, `at` and `batch`, `launchctl load`,
  `bootstrap`, `enable` and `submit` of a scheduled job, `schtasks /create` and
  `/change`, and `Register-ScheduledTask` and its kin;
- something that starts at login: `systemctl enable` of any other unit, `loginctl
  enable-linger`, a launchd job with `RunAtLoad` or `KeepAlive`, `brew services start`,
  a `Run` or `RunOnce` registry key, and a Windows service set to start on its own.

Where services can't hold the thing (the system instance, another machine or account, a
registry key, `at`), the refusal says to ask the operator to run it. It also refuses a
shell call that would answer an approval request: `moxi services approve` or `decline`,
or `moxi launcher answer`, handed on by `script`, `setsid`, `ssh`, `tmux` and the like or
typed into a terminal (`tmux send-keys`, `screen -X stuff`, `xdotool type`, `wtype`,
`kitty @ send-text`, `SendKeys`, osascript's `keystroke`), `--said` or not, and a waiting
request's code typed into a terminal. Stopping, disabling, listing and reading pass, and so
does every plain `moxi` command, an agent's own `moxi launcher answer ID yes --said WORDS`
among them: the launcher judges that one.

A call that names such a command itself is read by `services.schedule`; one it can't check
is refused. A call that only runs a script file (`bash setup.sh`, `./setup.sh`, `source
x.sh`, `pwsh x.ps1`) is read by `services.schedule-scripts`, which opens the script, and the
scripts that one runs, three levels deep; one it can't check runs.

Not read: a unit file's enable link made with `ln -s` or a file write; a plist or a
Startup-folder shortcut copied into place; `crontab` fed through `eval`, an alias or a
function; a scheduler called from another language (`python -c`); and a script the guard
doesn't open: past its depth, written in the same call, on `PATH`, named relative to a
folder the call changes to first (`cd x && ./setup.sh`), over 256 KB, or run by a path that
ends in neither `.sh` nor `.ps1` with no shell named.

With turns but without services, there is no schedule guard: such a command runs with no
refusal and no line about it. With services but without turns, `moxi services` still asks
for approval and nothing refuses a shell command; `moxi doctor services` shows it in its
`schedule guard` row, `off` with `moxi install turns` as the fix, and `off` naming the
switch while it is off.

## Background shell reminder

With turns installed, `services.background-shell` is on by default. It is not carried
into a Claude Code cloud session. After the first
Claude Code `Bash` or `PowerShell` call marked to run in the background, it tells the
agent to use `moxi services add` for a program that should outlive the session. It uses
the project of the call's working directory when one is known. Subagents share the
session's reminder, and a clear or compaction lets it appear again.

The reminder allows the shell call to run. The operator still approves turning on a
registered service. Put `services` among a launch's `start_text_off` names to silence the
reminder. Claude Code supplies the background flag. Other harnesses and shell syntax
such as `&`, `nohup` and `setsid` inside a command don't trigger it.

## One verdict per row

Every row reads `ok`, `warn`, `fail` or `off`, with a reason and the command that fixes
it, the same in `list`, `show`, `watch` and `moxi doctor`. A timer is judged by whether
its schedule is armed and how its last run went, never by whether a process is running.
A triggered row is judged by its last run: waiting is `ok`, a run in progress is `ok`,
and a failed run is `warn`. The alerts pass tells that failure as the row's last run and
clears it once a later run leaves the unit inactive. The silence count does not include
it.
A daemon that is on and not running is `fail`, unless you stopped it by hand (`warn`):
services records each stop it makes, of your daemons and of Moxi's own, until the daemon is
started, restarted or turned on again, or the machine boots. A
value the supervisor can't give is `warn`, "unknown", with the reason. A health check you
give with `--health` runs when asked (`show`, `watch`, `list --health`, the doctor),
only for a running daemon, for five seconds at most: exit 0 is healthy.

A verdict's `cause`, in `--json` and on the page's reads, is one word that tells a reader
which case gave it without reading the reason. Each case has its own:

- `elsewhere`: a row added on another system (`off`);
- `no-supervisor`: this system has no supervisor (`off`);
- `removing`: a remove that did not finish (`warn`);
- `switched-off`: one of Moxi's rows whose module switch is off (`off`);
- `unknown`: a value the supervisor can't give (`warn`, "unknown");
- `not-here`: a unit that is not for this system (`off`);
- `missing`: a unit that is missing (`fail` while on, `warn` while off); one of Moxi's
  rows is fixed by `moxi install <module> --units-only`, which writes its module's units;
- `not-wrapped`: an adopted Linux timer whose drop-in is gone (`warn`);
- `listening`: a daemon idle under its listening socket (`ok`);
- `idle`: a triggered row waiting until another unit's run starts it (`ok`);
- `stopped`: a daemon you stopped by hand, since the last boot (`warn`);
- `not-running`: a daemon that is on and not running, with no stop by hand that holds
  (`fail`);
- `no-login`: a running daemon that won't start at login (`warn`);
- `running`: a daemon that is on and running (`ok`);
- `running-off`: a daemon that is off but running until the next login (`warn`);
- `login-off`: a daemon that is off but starts at login (`warn`);
- `off`: a daemon or timer that is off (`off`);
- `armed-off`: a timer that is off whose schedule is armed (`warn`);
- `not-armed`: a timer that is on whose schedule is not armed (`fail`);
- `schedule-failed`: a timer whose schedule failed (`fail`);
- `paused`: a timer that is on and paused, as its pause reads: `off` while only timed
  pauses stand, `warn` with a kept one, `fail` when its pause record can't be read;
- `last-run`: a timer whose last run failed, or a triggered row whose last run failed
  (`warn`);
- `armed`: a timer that is on and armed, its last run fine or none yet (`ok`);
- `health`: a running daemon whose health check failed (`fail`) or warned (`warn`).

The set may grow, so a reader names the words it knows and treats every other word, and
null, as its fallback.

## Pausing a timer

`moxi services pause ID...` holds a timer's runs: its gate reads the timer's pause
record (`STATE/moxi/pauses/<module>-<name>.json`) and skips each run while an entry
stands, with a `paused` run line, which is no failure. Nothing is turned off, so no
schedule, unit, switch or approval changes, and what runs afterwards is what was on
before. `--for` is how long, from `1m` to `24h`, an hour when not given; the gate itself
compares the time, so the runs go on with nobody acting. `--keep "WHY"` has no end. A
script that replaces Moxi's environment pauses its timers first and resumes them after;
`moxi install` itself stops no timer and needs no pause.

| The timer | An agent's `pause` |
|---|---|
| approved | paused |
| a module's timer with no switch (the launcher's `watch`) | paused: nothing ever approves it, as it came on with its module |
| off | paused, and said to be off; it stays off afterwards |
| on, and never approved, or changed since | refused (exit 3), naming `moxi services enable ID` |
| an adopted one on macOS or Windows, or on Linux with its wrap gone | refused to everyone: its runs don't go through Moxi's gate |
| the approval watch, a daemon, a triggered row | refused to everyone |

The operator, at their own terminal, may pause any timer with the gate. Every id is
checked first, and none is paused when one is refused.

Each caller has entries of its own, at most one timed and one kept, and the timer is
paused while anybody's stands. A caller is known by its comms name or by its harness's
session id, either one, so a script's two calls are one caller even when comms answers
differently between them; a caller with neither is known by its harness. `pause` again
moves the caller's own timed end, earlier or later, and `--keep` puts its kept entry in
place of its own. `resume` ends the caller's own timed entry and names every entry that
still stands; when it ends nothing of the caller's while somebody else's stands, it exits
3, so a script doesn't take the timer for running. `resume --kept` also ends every
agent's kept entry. The operator's `resume` ends every entry, and empties a record that
can't be read, which an agent's `pause` and `resume` refuse.

The operator is told, by comms mail, of an agent's pause that ran out before it was
ended (an update may have died or overrun), and of an agent's kept pause at once. A pause
ended in time, and the operator's own, are told to nobody, and one of a timer that is off
by then is dropped without a word. The approval watch tells of a pause that ran out, or
the next `moxi services` command that changes something: each records the message before
it removes the entry. A pause record with an entry keeps the approval watch declared, so
`pause` writes services' store and the watch's unit where there are none yet. `pause`,
`resume` and any changing command that finds a pause that ran out take the core lock, and
may wait up to 30 s for it beside an install.

`start` and `restart` of a paused timer, and Run on the page, are refused (exit 3);
`enable` of one does its work and says the runs wait. Pausing a timer whose runs were
failing makes the alert pass tell that the failure cleared, since a `paused` line is no
failure.

## Adopted timers on Linux

An adopted systemd timer is wrapped: Moxi writes one drop-in beside the service it
triggers, so each run goes through Moxi's gate and leaves a run line. Its on/off is a
switch in services' config, `adopted.<name>`:

```
moxi config set services adopted.backup false
```

does what `moxi services disable backup` does. While it is off the schedule stays armed
and the gate holds each run. `remove` takes the drop-in away again and leaves the timer
as it was before (disabled first if its switch was off, since without the gate it would
run). A timer whose service has several `ExecStart` lines, a `Type` other than `oneshot`,
`simple` or `exec`, or a systemd older than 243 can't be wrapped, and so can't be
adopted. A timer and the service it triggers belong to one row: a service is not adopted
while another row holds the timer that triggers it, nor a timer while another row holds
its service.

## Projects

With `moxi-projects` installed (`moxi install services --with projects`), `--project
KEY` files a row under a project, and a project isn't removed while a service names it.

## The page

With the `ui` extra (`moxi-ui`, the browser UI shell), services has a page in the shell,
at `/m/services/`, and a block under its Components on the shell's Modules page that
counts the rows that are `ok`, `warn`, `fail` and `off`, each verdict as `moxi services
list` gives it, and links to the page. Each act on the page runs the same code as the
`moxi services` command you would run in a terminal, and refuses where that command
refuses.

With projects' page in the shell too, each project's row there shows the services filed
under it that is down or failed (`docs down`, `web failed`), one you stopped by hand
(`docs stopped by hand at 18:00`) and a timer whose last run failed, each as its verdict
gives it; an opened project lists every service filed under it in a `Services` row,
first while one fails, and its `Services` link opens this page filtered to the project.

- **The list.** The page opens in the UI kit's frame with a `Services` header (its
  summary line saying `Nothing is down.` with a done mark or how many are down with a
  failed mark, the total count, any rows it can't tell, when the supervisor was read, and
  `Add a service` at the desk), four summary tiles (`Running`, `On schedule`, `Off` and
  `Down`), and a toolbar with a find field (`/` puts the cursor in it) and an `All`,
  `Daemons` and `Timers` control. Under them stands one boxed table (`Service`, `What it
  does`, `Kind`, `State`, the closed row's act and a chevron) whose groups are heading
  rows: `Needs attention` for the rows that rise worst first, then the rows you added or
  adopted by project and those with no project (or `Yours` without projects installed),
  and `Moxi`'s own rows by module. Each row carries a plain status mark before its name
  and opens in place by its chevron or a click on its line; a risen row in trouble keeps
  its problem line under it. Narrower boxes drop `What it does` and then `Kind`, and on a
  phone each row stacks into a card with its column labels. An open row keeps its place
  while its state changes; once closed, it moves to `Needs attention` if it needs
  attention. The down ones rise in the order they went down, the oldest first. Each row
  says in plain words what it is doing: since when it runs, since when a daemon is down
  and the code it exited with, when a timer last ran and when it runs next, that its runs
  spend usage. Each of those times and codes shows only where the supervisor says it: a
  timer whose enablement is unknown can read `can't tell · next 00:15` while it is active
  and on. A timer that is off, paused or failing shows no next run in the list, and a
  next run that has passed drops out. At the desk, a row whose runs launch sessions also
  names the last session one of them started and, when each of this week's launches has a
  known cost, what those sessions cost this week. Opened, each of its five runs names the
  session it launched. The phone shows neither, and neither is read for it. Open a row
  to see its state, command, unit,
  folder, schedule, health check, last runs and the supervisor's own words. At the desk,
  a Moxi row uses its module's title when it has one, and find matches the title and the
  id in `Details`. `For` shows the module's purpose or description. On a daemon,
  `Needs it` shows what depends on it when known. The slots server's line lists what's
  using its slots. A Moxi row's
  `Switch` line leads with the plain words its setting carries as its `label` in the
  module's settings (`Alert on failing checks: off`), its key dim after it; a setting
  with no label, and the phone, show the key alone. With no row
  of your own the page draws an empty state under `Yours` saying what a service is and
  offering `Add a service`; when the page server isn't answering or the store or
  supervisor can't be read, it draws a failure notice over the last rows (dim and with no
  acts where they stay). The page, the Modules page's block and the Projects page's
  project facts
  follow the rows as they change: while any of them is open, services' page server
  reads the supervisor every 5 seconds and runs the health checks every 30, at most
  eight at a time, and it keeps doing so for a while after the last one closes, until
  the server stops when idle.
- **Addresses.** `/m/services/row/<id>` opens a row (`<id>` as the command line takes
  it: a bare name for yours, `<module>/<name>` for Moxi's), `project/<key>` shows one
  project's rows until `Show all`, `project/<key>/row/<id>` does both, and `add` and
  `adopt` open the panel on that way. The page writes its address as you open and close
  things. An address naming a row it doesn't have opens the page and says so; a project
  key no row names keeps the filter and says `No service belongs to <key>.`
- **Acts.** A closed row offers the one act that fits its state (`Start` on a stopped
  daemon, `Restart` on one failing its health check, `Run now` on a timer whose last run
  failed), and an opened row's foot the rest: start, stop and restart for a daemon, run
  now for a timer with `Run again` and `Stop run` tucked under it, turn on and turn off,
  and remove for a row you added or adopted. A press acts at once and the row follows it
  to its end. Three ask first, in place: a run whose runs launch an agent session says
  it spends usage, `Remove` says what goes and, for a row you added, the command that
  adds it back, and stopping or restarting slots' server says what it ends. Stopping
  ui's shell would close the page, so the page gives its command instead; restarting it
  reloads the page. The page doesn't turn one of Moxi's own rows on or off: that is the
  module's setting, under `Settings › <module>`, and `moxi services enable` and
  `disable` still do it in a terminal.
- **Stopping slots' server.** With `moxi-slots` installed (the `slots` extra), stopping
  or restarting slots' server ends every session, open slot and job in its slots. Before
  either, the page server reads through slots' API what is in use there. With nothing in
  use the act goes ahead; with something in use, the page asks in the warning colour,
  naming what ends (each session as slots labels it, `planner in slot 4`, or `slot 4`),
  and the act goes ahead only when you were shown at least that much:
  when more is in use by then, it is refused and the page asks again with the new count.
  When the slots can't be read, no count is given: the act may end sessions in them, so
  it goes ahead only after you confirm that. At the desk, with launcher installed, the
  warning also reads launcher's running launches beside what slots says, and a session
  takes the name of the one launch running in its slot (two in one slot name neither).
  With turns installed too, it reads turns' sessions and, where turns' facts of that
  launch's session can be trusted, says `fix the tests in slot 4, working` or `fix the
  tests in slot 4, last active 18:52`, from launcher's time of the session's latest
  message. The warning adds `, 1 subagent busy` or `, 2 subagents busy` whenever launcher
  reports that count, even with the parent turn closed. It waits up to 1.5 s for launcher
  when slots lists sessions, and for turns when a named launch has a session to look up.
  What the press sends and what the guard refuses come from slots alone. The phone reads
  neither. The row is known by its id,
  `slots/server`: no other module says what stopping its daemon ends, so no other row is
  guarded this way. `moxi services stop slots/server` and `restart slots/server` read the
  same and judge by the same rule. With nothing in use they go ahead. Otherwise they say
  how many sessions, open slots and jobs would end, or, when the slots can't be read,
  that stopping it may end sessions in them, and at your own terminal (the test
  `approve` asks under) they ask `Stop it? [y/N]` or `Restart it? [y/N]`; the end of the
  input is a no. After a yes the slots are read again, and when more is in use than you
  were shown, the command says the new count and asks again. Any other run, an agent's
  session or a pipe among them, is refused (exit 3) with nothing stopped, and the
  refusal names `--force`, which acts without reading or asking. Given several ids, the
  command asks, or refuses, before it acts on any of them, and a refusal acts on none;
  `--force` changes nothing for the other rows.
- **One at a time.** The page server runs its acts one at a time, each as a job, and
  answers at once with the job's status. The page follows that status until the job ends,
  shows what the command printed, and keeps every act's control off while one runs. If
  the answer is lost, the page says the act may have been done and reads the rows again.
  The server keeps its jobs only while it runs: after it restarts, a status it holds no
  record of says so, and the row's state shows the outcome.
- **Add.** `Add a service` opens a panel at the window's right edge with the two ways
  `moxi services add` takes: a command to run, or a unit already on this computer to
  adopt, with its schedule, folder, health check, project and description. Once you type
  a unit, the panel reads what your system says of it: found, and whether it is a timer or
  a service and on or off, or missing, or why it can't be adopted. A timer's schedule
  appears when the system gives it. Where your system
  can't tell a unit's kind (launchd, Task Scheduler), the panel asks whether it keeps
  running or runs on a schedule, and reads it again as that. A command line's first word
  must be a full path (`/usr/bin/python3`, not `python3`), and the page refuses one that
  isn't. The page server runs under your service manager, whose `PATH` isn't your
  shell's, so it doesn't search one; `command -v python3` in your shell prints the full
  path. Give a health command's first word in full too, since the checks run with that
  same `PATH`. As in a terminal, a command you add starts off: turn on "Turn it on now"
  to start it now and at every login. Adopting a unit asks you to say whether it is on
  or off. A done add leaves the panel open and empty, and the row in the list.
- **On the phone.** Through the shell's gateway the phone shows the list and the modules
  view's block. When the gateway lets the phone act, each row carries `Open` and its
  closed-row act, and an opened row's foot every act the desk offers but `Remove`; each
  goes through the shell's confirm sheet, which says what the desk's confirm says, and
  stopping or restarting slots' server reads what it ends first and shows the count.
  When the gateway lets the phone read but not act, the phone shows no act, and the shell
  says so. Adding and removing a row stay at the desk, and the phone doesn't see the
  projects list. Every text that carries the supervisor's or a command's words is
  redacted on the way out, and a store that can't be read is named on the phone without
  its path. The page's announcement says it is a page for the phone with `phone_needs`, the
  other modules its phone screen is made of: an empty list, since that screen reads and
  acts through services' own routes.
- **Approving on the page.** An opened timer's or daemon's row shows its approval, in
  its `Approval` line: waiting, approved, running without approval, declined, changed or
  ended. A page opened with `moxi ui open` at your own terminal carries your person mark.
  On it, an opened row that can be approved shows the block you are asked for, whole,
  with its code and `Approve` and `Decline`; Approve records an approval of exactly that
  block and turns nothing on, and `Turn on` then turns the row on. If the request was
  replaced or what the row runs changed since the page drew it, nothing is approved and
  the row is drawn again. A block too long to show whole has no Approve: the row gives
  the `moxi services approve` command for your terminal. `Turn on`, and an add with
  "Turn it on now", turn the row on and record your approval. A page without the mark,
  such as one an agent's session opened, says so in the row and can't approve or
  decline; its `Turn on` asks for your approval as an agent's would, its `Turn off` only
  pauses an approval, and removing an approved row tells you. **A paired phone with your
  mark shows the whole command line of the block it approves**, though the phone sees
  no command line elsewhere: a yes must be to the block as it is.
- **Putting a daemon back.** A module daemon's row that reads changed since approved,
  whose approval stands, and whose files differ from what Moxi wrote (the core's
  `moxi.units.differs`), shows on a page with your mark every line that goes, by file,
  and `Put it back` beside Approve. A line the approved block held too is marked "you
  approved this": it goes as well. Files the act can't change are named as set outside
  the unit. The press (`POST /api/put-back`, with the digest the page drew; on the
  phone through the confirmed route) reads the row again and does nothing when it has
  changed since it was drawn, its approval has ended, or nothing differs, and the row is
  drawn again. Otherwise every daemon of the switch that differs is put back whole: each
  file is copied first into a folder of its own under `put-back` in services' state,
  whose name ends in `-whole`, then the unit is written as recorded (on systemd the
  drop-ins added for it are removed and the user manager reloaded). It approves nothing
  and sends no message; a request or a told change for a version the row no longer is
  goes, so the same change made again is told again. The answer names each file's copy
  and says how the row stands: approved again when it is the approved version, "You
  approved another version." when a change you approved went too (the row reads changed
  since approved, with Approve), or what still differs. The running process isn't
  stopped: the change is gone from its next start, with Restart beside it. On macOS the
  loaded job may keep the change until it is restarted there or you log in again, and
  `/api/row`'s `restarted` gives how a restart run apart from the page went; one that
  failed reads so on the row and the watch tells it once. A press cut off before the
  row was settled is finished and told once by the next watch pass. A page without your
  mark has no button, and an agent can't do it; there is no command for it.

## For other modules

Another Moxi module reaches services through `moxi.modules.load("services",
interface=1).api`, which is `moxi_services.api`. A services older than this has no
interface 1: the caller treats it as too old and says to update it.

`service(name)` gives one of your own services, one you added or adopted, by its name
(`web`) or its id (`services/web`), as a `Service`: `id`, `kind` (`daemon`, `timer` or
`triggered`), `is_on` (for an adopted Linux timer its key, the switch services reads),
`is_here` (added on this system), `is_adopted`, `created` (when it was added, UTC, to the
microsecond; each service added gets a later one than any before it, so a new service
under an old name never has the old one's) and `runs`, what services shows you for it:
`runs.command` and `runs.cwd`, display text and not input for a shell, each on one line
and escaped. An adopted definition gives each of its commands and folders, joined by
`; `; a Windows task with several actions gives each action's folder in its commands'
order, `-` for one with none. `runs.command` is `?` for an adopted unit whose definition
can't be read, and `runs.cwd` None when it names no folder. It gives None when there is no
such service, while its removal has started and not finished, and for a module's own
daemon or timer, which goes with its module. It reads the store alone, takes no lock and
starts nothing; it raises `ServicesError` (with `reason` and `fix`) when the store can't
be read, one a first write has made and not yet set up included, and when an adopted
Linux timer's key can't be read.

A module that must act before one of your services goes declares a removal listener, one
entry named after itself in the extension group `moxi.services.removals`, whose target is
a module with `on_remove(service_id)`:

```toml
[project.entry-points."moxi.services.removals"]
mymodule = "moxi_mymodule.services_removal"
```

Every removal of one of your services, of every form, takes three steps. Under the core
lock it marks the service as being removed: from then on `service()` gives None for it,
every act but `remove` is refused and no service of its name can be added; its unit stays
in place, an install meanwhile included. Then, with no lock held (neither the core lock
nor services' own), it calls every listener, in name order, with `services/<name>`; a
listener may take its own locks, the core lock among them. Each runs in a child process
of its own, with 60 seconds for its import and its call. Last, under the core lock, held
to the end, it takes the unit and the service away. `moxi services remove` and a remove on
the page take these steps, for a service of another system and on a computer with no
supervisor too. A second removal of a service while one runs is refused, so neither ever
acts on a service of that name added after, and a removal acts only on the service your
command named: one added again under its name before the mark is refused, with nothing
marked and no listener called.

A listener stops the removal by raising: the exception's `reason` and `fix`, when it has
them, else its text, are what the refusal says (exit 3). One that can't be loaded (a
`SystemExit` at its import too), whose target has no `on_remove` or that doesn't answer
within its 60 seconds stops it too, and so does a list of listeners that can't be read
whole. For a listener that can't be loaded the fix names both ways out: install its
module again, or uninstall it first with `moxi uninstall NAME`. Every listener is called
even after one has failed. A call past its time is ended with everything it started. A
stopped removal takes off the mark it set, and the service is left as it was. While
something of a listener's call may still run the mark stays, and the refusal says what
runs. A mark an earlier run left stays too.

A removal stopped at any step (a crash, services ended while a listener runs, which ends
the listener's call too, a refusal after an earlier run's mark) leaves the service marked,
and the list, the doctor and every act say `remove not finished`. `moxi services remove
NAME` again calls every listener again and finishes. Once a removal has begun taking the
unit away, no install or upgrade writes it again or starts it while the service is left
marked. So a listener with nothing left to do
does nothing and returns: calling it twice is always safe. What a call ended before it
finished left half done is the listener's to finish or undo at its next call.

The Services page does one act at a time, so its other acts can wait 60 seconds for each
listener of each removal before them.

## Uninstalling

`moxi uninstall services` calls no removal listener. While a module with a removal
listener is installed (by its entry, whether it loads or not), it refuses as long as any of
your services is on the list, added or adopted, of this system or another, before it
changes anything, and names the `moxi services remove` for each; it also names
`moxi uninstall` of that module, the way out when a listener that can't be loaded refuses
every removal. With `--purge` it is the same, since the purge comes after.

Without such a module, it refuses while a command you added still has its unit, naming
the `moxi services remove` for each, and gives every adopted Linux timer back as it was.
Other adopted units are left untouched. It ends every timer's pause, of every module,
and names each one it ended, since no command would be left to end a kept one.

## Install

Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/). services drives the
systemd user manager (`systemctl --user`); adopting a systemd timer needs systemd 243 or
later. It also has code for launchd on macOS and the Task Scheduler on Windows, which the
repository's CI tests without gating and nobody runs yet: treat both as untested.

```sh
uv tool install moxi
moxi install services
```

The first line installs Moxi's core, which provides the `moxi` command. The second
adds services. The list at the end names the extras you can add, including `comms`
for alert messages, `projects` for project keys on rows, `slots` for warnings about
what stopping the slots server ends and `ui` for the page. Pass `--with ui` for the
page or `--all` for every extra.
The repository's README, at [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi),
covers the `moxi` command and lists the other modules.

## Dependencies

`moxi`, Moxi's core, and `psutil`, which reads a running daemon's uptime, memory and
CPU time, and when the machine booted. The `comms` extra (`moxi-comms`) carries the alert
pass's messages, copies and rings. The `projects` extra (`moxi-projects`) files rows
under projects, the `slots` extra (`moxi-slots`) says what stopping slots' server ends,
the `turns` extra (`moxi-turns`) runs the shell guards, and the `ui` extra (`moxi-ui`,
the browser UI shell) adds the page.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-services-v0.1.4/packages/services/LICENSE).

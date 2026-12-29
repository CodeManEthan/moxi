# moxi-machines

A record of your machines: how Moxi reaches each one from here, how Moxi runs there, its
system and what it is for.

The record is your own config. `moxi machines check` asks each machine over ssh whether
it answers. With turns installed, the session start text tells an agent which machines
you have and how to run checks on them.

```sh
moxi install machines
moxi machines add build-box --role test
moxi machines add win-test --host tester@win-test.example --role test
moxi machines check
```

## The record

The record is the `machines` table of machines' config file (`moxi config machines path`
names the file). Each machine is a table of its own:

```toml
[machines.build-box]
os = "linux"
roles = ["test"]

[machines.win-test]
host = "tester@win-test.example"
os = "windows"
shell = "powershell"
moxi = 'C:\Users\you\moxi\.venv\Scripts\moxi.exe'
roles = ["test"]

[machines.lab-pc]
reach = "none"
os = "windows"
```

| key | what it holds | default |
|---|---|---|
| (the table's name) | the machine's name | required |
| `reach` | how Moxi reaches it from here: `ssh`, or `none` | `ssh` |
| `host` | the ssh destination as your ssh client takes it: a `Host` of your ssh config, or `user@host` | the machine's name |
| `ssh` | the words that run the ssh client here, a list used as given and never split, so a Windows path keeps its backslashes | `["ssh"]` |
| `connect_timeout_s` | how long reaching the machine may take before it counts as not answering, in seconds, above 0 and at most 86400 | 10 |
| `moxi` | the command line that runs Moxi there, as that machine's login shell reads it | `"moxi"` |
| `os` | its system: `linux`, `macos` or `windows` | required |
| `shell` | the shell an ssh session lands in there: `posix` (sh, bash, zsh and the like), `powershell` or `cmd` | `posix` on Linux and macOS, `cmd` on Windows (Windows OpenSSH's own default) |
| `path_form` | Windows only: how paths are written there, `windows` (`C:\Users\you\...`) or `posix` (`/c/Users/you/...`) | `windows`, or `posix` when `shell` is `posix` |
| `roles` | what the machine is for: a list of words | `[]` |

A name holds letters, digits, `.`, `_` and `-`, starts with a letter or a digit, doesn't
end with `.`, is at most 64 characters and isn't a Windows device name (`con`, `nul`,
`com1`). Names are unique ignoring case and looked up ignoring case, so any name works as
a folder name on every system. `moxi config machines check`, and every write, refuses a
bad value, naming its key and the fix.

**A machine not reached from here.** `reach = "none"` records a machine Moxi has no way
to, such as one whose files reach this machine by a sync tool. It holds only its name,
`os`, `path_form` (on Windows) and `roles`; an ssh key (`host`, `ssh`,
`connect_timeout_s`, `moxi`, `shell`) on it is refused. `check` and `add` don't ask it,
`check` never fails it, and the start line lists it as "not reached from here" with no
command. `moxi machines set NAME --reach ssh --host HOST` records a way there.

**Roles** are your own words, of lower-case letters, digits and `-` (`test`, `backup`,
`gpu`, `check-lane`). machines reads one of them: `test`, a machine where checks for its
system run, which the start line sends checks to. Every module that acts on a role says
which roles it reads in its own README; rounds and moxi-dev read none.

**No secrets.** The record holds no key, password or passphrase. Put an identity file in
your ssh config (`IdentityFile` under the machine's `Host`), not in `ssh`'s words.

**On Windows**, write `moxi` as a full path: cmd doesn't expand `~`. PowerShell runs a
quoted first word only after `&`, so a command whose first word holds a space reads
`& "C:\Program Files\..."` there.

**Hand edits.** You may edit the file by hand; a file that no longer reads is refused at
the next read, naming the file. `add`, `set` and `remove` rewrite the `[machines.*]`
tables from their values, so a comment inside one of them is not kept; comments
elsewhere in the file are.

## Commands

Every verb takes `--json`. Exit codes: 0 done; 1 an error (the record can't be read, or
`check` found a machine that doesn't answer or differs from the record); 2 asked wrongly;
3 refused (a name taken or unknown, or `add` with no `--os` for a machine that doesn't
answer); 75 the config file stayed locked, or another watch pass is running. A refusal
prints its reason and the command that fixes it.

| Command | Does |
|---|---|
| `moxi machines list [--role ROLE] [--start-line]` | every machine, in the record's order, with its system, shell, ssh command and roles; `--role` only those with it; `--start-line` prints exactly the line a session started here reads, or nothing |
| `moxi machines show NAME` | one machine, every field, each default marked as one |
| `moxi machines add NAME [--reach ssh\|none] [--host HOST] [--ssh WORD]... [--connect-timeout-s N] [--moxi COMMAND] [--os OS] [--shell SHELL] [--path-form FORM] [--role ROLE]... [--no-check]` | add a machine |
| `moxi machines set NAME [the same field flags] [--no-roles]` | change a machine's fields; a flag left out keeps the field; `--ssh` and `--role` replace the whole list; `--no-roles` empties it; `--reach none` drops the ssh keys, `--reach ssh` gives them their defaults unless flags give them |
| `moxi machines remove NAME` | take a machine out of the record; prints it as it was |
| `moxi machines check [NAME]...` | ask each named machine, or every machine, whether it answers; writes nothing |
| `moxi machines watch [--dry-run]` | run one pass of the watch by hand; `--dry-run` asks the machines and prints what it would record and tell, writing nothing; `--json` prints one object per machine read: `name`, `answers`, `since`, `failures`, `reason`, `told` |

**`add`** asks a machine reached by ssh as `check` does, unless `--no-check` is given, and
fills `os` and `shell` from its answer where no flag gives them. A flag that differs from
what the machine says is kept, with a warning naming both. A machine that doesn't answer
is still added when `--os` is given, with a line saying why; without `--os` the add is
refused. `--no-check` and `--reach none` need `--os`.

## The check

`moxi machines check` asks each machine reached by ssh, at most 8 at once, in up to three
ssh sessions: which shell answers (cmd, PowerShell or a POSIX shell), which system it is
(`uname -s` in a POSIX shell), and whether `<moxi> --version` runs there. Each session is
`<ssh words> -T -o BatchMode=yes -o ConnectTimeout=<n> -o ControlMaster=no -o
ControlPath=none <host> <command>`, ended at `connect_timeout_s` plus 15 s, so a check
never waits on a prompt or a stuck connection.

When ssh ends, it tells the far machine, which then closes its session. On Linux and macOS
ssh is started with SIGHUP ignored, so a `ProxyCommand` or `ProxyJump` on the way stays up
long enough to pass that on. Its supervisor gives the jump 3 s, then ends any survivor;
a timeout or terminal interrupt asks ssh alone first. If the supervisor itself is killed,
ssh and the jump are ended the same way. An ssh that is killed outright tells the far
machine nothing. A machine reached through a proxy that doesn't pass a closed connection
on needs `ClientAliveInterval` set in its sshd's configuration, or the sessions of killed
clients stay open there.

```
build-box: answers in 1.4 s: Linux, posix shell, moxi 0.1.12
win-test: answers in 2.6 s: Windows, PowerShell, no Moxi at 'moxi': ...
old-box: doesn't answer: ssh could not reach old-box: ssh: connect to host old-box port 22: Connection timed out; fix: check that ssh old-box works here with no prompt, or moxi machines set old-box --host <host>
mac-b: answers in 1.1 s, but differs from the record: its system is linux, the record says macos; fix: moxi machines set mac-b --os linux
```

A machine passes when it answers and its system and shell match the record. Moxi missing
there is said and fails nothing: a test machine needs no Moxi. `path_form` isn't read
there.

fish reads as `posix`: it answers the shell probe as a POSIX shell does, so the start
line tells agents to use POSIX syntax on a machine whose login shell is fish.

**Why a machine didn't answer.** ssh's own words are given whole, and three failures get a
fix of their own:

- no ssh client here: install OpenSSH's client (on Windows, the OpenSSH Client optional
  feature), or `moxi machines set NAME --ssh <the client's path>`;
- `Permission denied (publickey...)`: ssh refused the key. With `BatchMode` it can't ask
  for a passphrase, so load the key into your ssh agent and run the check where the agent
  is reachable (`SSH_AUTH_SOCK` on Linux and macOS, the ssh-agent service on Windows), or
  give the machine a key that needs none;
- `Host key verification failed`: the machine's host key was never accepted here; run
  `ssh <host>` once by hand and accept it.

Any other failure's fix is to check that `ssh <host>` works here with no prompt, or
`moxi machines set NAME --host <host>`.

**The ssh agent.** Reaching a machine depends on the environment of the process that runs
ssh, and Moxi sets none of it. A key with a passphrase works only where that process can
reach the agent holding it; machines reads no agent socket and writes no variable. That
is your environment and your ssh config.

## The watch

The watch is a timer, `moxi-machines-watch`, every five minutes once you turn it on:

```sh
moxi config set machines watch.enabled true
```

Each pass asks every machine reached by ssh that holds a role of `watch.roles` (default
`["test"]`) whether it answers, with the same bounded check `moxi machines check` runs. A
machine with `reach = "none"` is never asked; a machine that answers with another system
or shell than the record's is no stall here (`moxi machines check` reports it). If you run
check lanes, give their machines a role of their own (`lane`) and add it to `watch.roles`,
so a lane that stops answering is told whether or not a check waits on it.

When a machine fails `watch.notice_after_failures` passes in a row (default 2, 1 to 20),
the queue owner, comms' `[policy] queue_owner`, is told once for that drop, with the
check's own reason and fix:

```
machines: win-test (Windows, test) hasn't answered since 10:35 (2 checks): ssh could not reach win-test: ssh: connect to host win-test port 22: Connection timed out. Fix: check that ssh win-test works here with no prompt, or moxi machines set win-test --host <host>.
Check it: moxi machines check win-test
```

When it answers again, one more line: `machines: win-test answers again (down 40m).` Both
go through comms' teller under machines' reserved send-only name `machines`, once per
drop: a pass that stops after a send and before its record never sends twice. With the
queue owner unset nothing is sent, and `moxi doctor comms` says the owner is unset.

`STATE/machines/watch.json` keeps, per watched machine: `answers`, `since` (the first pass
that saw this answer), `failures` (passes in a row it didn't answer), `reason` and `told`
(the key of the drop's alert, once told). Losing it only starts the counts again. Without
the `comms` extra the watch keeps the record and prints what it would tell.

## The start line

With turns installed, every session turns gives start context to reads one paragraph and
then one line per machine, whether `machines` is on turns' `start.order` or not: the
list only sets the line's place among the start texts. This example is
from Linux with remote installed and two test machines reached by ssh.

```
Your machines (moxi machines list). This machine runs Linux. A check that needs Windows runs on a Windows test machine below, and a Linux check asked to run off this machine runs on a Linux test machine below: run it there yourself with moxi remote run NAME -- <command> (or --line TEXT for one far-shell line). It ships this worktree's tracked and unignored files, runs the command in a work folder of its own on that machine, returns its output and exit code, and removes the folder however the run ends. Use plain ssh only when moxi remote run can't do the check; moxi machines list gives each machine's ssh command. Mark a step "user required" only if it needs the person, such as a desktop sign-in or a password typed at the machine. Record a check as waiting for a machine only when that machine doesn't answer (moxi machines check NAME), and say so in the wait.
- build-box (Linux, test)
- win-test (Windows, PowerShell, Windows paths, test)
- nas (Linux, roles backup)
- lab-pc (Windows, Windows paths): not reached from here
```

The paragraph sends a check to a test machine only when it needs a system other than
this one's, or was asked to run off this machine. A test machine counts only when it is
reached by ssh; with none, the paragraph says to run nothing on the machines unless you
ask. If remote is missing or too old to supply its instructions, the paragraph tells
you to connect over ssh and look up the command with `moxi machines list`. Test machines
reached by ssh come first, then the others, each group in the record's order. The text
lists up to 12 machines and counts the rest on the last line. Each machine's line gives
its system, any non-default shell, its path form when recorded, and its roles.

The line reads the record and asks no machine: whether one answers now is `moxi machines
check`'s to say. With no machine recorded there is no line. A record that can't be read
gives one line saying so and naming `moxi config machines check`. When turns cuts the
text at a line break, it keeps the paragraph and drops machine entries from the end.

turns' start count asks machines for this text before a launch (the group
`moxi.turns.start_previews`, with a turns of interface 16), with a note that counts every
machine in the record. Asking changes nothing: it reads the record, writes nothing,
starts no program and asks no machine.

**Workers and subagents.** A subagent, or a `claude -p` worker, gets no start context
from turns. A lead that sends one to run a check puts the machines in its brief:
`moxi machines list --start-line` prints the exact text to paste.

### Getting onto the start list

The start list, turns' `start.order`, only sets the line's place: a listed module's text
comes in the list's order, and one the list leaves out comes after the listed entries.
turns' default `start.order` holds `machines`, so if you never set the list, the line has
its place there. If you set it, the first install of machines in a home adds `machines` to your list
(after `memory`, or at the end when `memory` isn't on it) and prints one line saying so
and how to take it off. A marker in machines' state directory says the step has run; from
then on the list is yours, and later installs and upgrades leave it alone, whether you
took `machines` off, wrote a new list without it, or installed turns after machines. When
turns' config doesn't read, the step leaves the list alone, names `moxi doctor turns`, and
the next install tries again. `moxi uninstall machines --purge` asks before removing the
marker, because it can't be rebuilt: say yes and the next install counts as a first one;
a no keeps it.

To give the line a place on the list at any time:

```sh
moxi config set turns start.order --add machines
```

Taking `machines` off the list does not take the line from a start. turns' setting
`start.left_out` names the modules whose start text no session on the computer gets:

```sh
moxi config set turns start.left_out --add machines
```

## The doctor

`moxi doctor machines` gives three rows, none of which reaches a machine:

- `record`: how many machines the record holds and their names; `off` with none. A record
  that can't be read is the core's settings row to report.
- `ssh client`: whether the ssh client of every machine reached by ssh is found here;
  `warn` naming the machines whose client is missing, with the fix. `off` when no machine
  is reached by ssh.
- `start line`: with turns installed and a machine recorded, `ok` when turns' start plan
  holds machines or says only that it is not on `start.order`, since every session's
  start names the machines either way and the list only sets the line's place. `warn`
  when the plan skips machines for another reason, in the plan's words, with
  `moxi install machines` as the fix where the reason is machines' listener
  registration, and `warn` naming `moxi doctor turns` when turns is installed but
  broken. `off` without turns or without a machine.

## The library

`moxi_machines.api`, interfaces 1 and 2, reads the record and never writes:
`machines(env=None)`, `machine(name, env=None)`, `Machine`, `ssh_argv(machine, command,
options=())`, `unreached(machine, stderr=, error=)`, `client_found(machine)`,
`check(machine)` and `start_line(env=None)`, with `RecordError` for a record that can't be
read. Interface 2 adds `SSH_END_GRACE_S`, how long, in seconds, Moxi lets an ssh it must
stop end by itself before anything stronger. Another module reaches it through
`moxi.modules.load("machines", interface=1).api` while machines is optional for it, with
`interface=2` when it reads `SSH_END_GRACE_S`.

## Install

Python 3.12 or later and [uv](https://docs.astral.sh/uv/), with an OpenSSH client here for
`check` and `add`. The record, the command, the doctor rows and the start line run on
Linux, macOS and Windows; the tests run on all three in CI with a stand-in ssh.

```sh
uv tool install moxi
moxi install machines
```

The first line installs Moxi's core, which provides the `moxi` command. The second
adds machines. The list at the end names the extras you can add, including `turns` for
the start line and `comms` for watch messages. Pass `--with turns` for the start line or
`--all` for every extra.
The repository's README, at [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi),
covers the `moxi` command and lists the other modules.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-machines-v0.1.1/packages/machines/LICENSE).

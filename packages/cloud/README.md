# moxi-cloud

Set up a Claude Code cloud session with your chosen Moxi modules and the project's data.

A cloud session runs on a fresh virtual machine with your project's repo cloned. cloud
gives that machine Moxi, the modules you pick, your loadout folder (skills and global
instructions) and, with memory, the project's past sessions. Your data reaches the
session as GitHub repos the session clones: the loadout repo, and a memory export repo
per project.

```sh
moxi cloud script            # paste into the cloud environment's Setup script box
moxi cloud script --env      # paste into its Environment variables box
moxi cloud start --task "fix the failing test"
```

## Commands

| Command | Does |
|---|---|
| `moxi cloud script [--env]` | print the setup script for a cloud environment, the same for every project; with `session_guards.enabled` on it carries your guards too (see [Your guards in a cloud session](#your-guards-in-a-cloud-session)); `--env` prints the `NAME=value` lines for its Environment variables box instead |
| `moxi cloud start [KEY] [--task TEXT] [--open \| --cli]` | on your machine: get the project's data ready, then print the session link, or with `--cli` run `claude --cloud` |
| `moxi cloud setup` | inside a cloud session: take the script's block out of `CLAUDE.md`, find the attached repos, place loadout, hand the export to memory, say whether your guards decide there; safe to run again after attaching a repo |
| `moxi cloud past-sessions [ID...] [--all] [--json]` | inside a cloud session: list this project's past sessions from its sessions repo, or pull the ones named whole so `moxi sessions read` opens them (see [Past sessions](#past-sessions)) |
| `moxi cloud triggers check [--all]` | join the trigger ledger with the gate's admissions and tell each line once (see [The trigger ledger and its check](#the-trigger-ledger-and-its-check)); `--all` prints every line again |

`start` checks your loadout folder is current on GitHub and names the fix when it isn't
(`moxi loadout push` when loadout's push is on, else the git push, which no secrets scan
checks). It pushes nothing of yours. With memory installed and a `memory_repo` set for
the project, it has memory export the project's past sessions first. The link it
prints opens claude.ai with the project's repo and its data repos cloned. `--open`
opens it in your browser. With a projects `KEY` (needs projects) it works from any
folder; without one it uses the git checkout it runs in.

The project's `origin` remote must name a GitHub repo, in one of these forms:
`https://github.com/<owner>/<name>`, `git@github.com:<owner>/<name>`,
`ssh://git@github.com/<owner>/<name>`, either SSH form with `ssh.github.com` (GitHub's
SSH host on port 443), or an SSH host alias whose hostname is `github.com` or
`ssh.github.com`.

Other modules start sessions through cloud's interface 1, `moxi_cloud.api`:
`start(*, key=None, root=None, task=None, how="link") -> Started`, which returns every
line the command prints as data and never raises for a case it refuses, and
`fire(name, text) -> Started`, which starts a run of a scheduled task (see
[Fire a task](#fire-a-task)).

## Where each piece runs

| Piece | Windows | macOS | Linux |
|---|---|---|---|
| `moxi cloud script` | runs | runs | runs |
| `moxi cloud start` | runs; it leaves the memory export step out and says it is skipped | runs | runs |
| `moxi cloud start --open` | runs | runs | runs |
| `moxi cloud start --cli` | runs where `claude` is on `PATH`; with no person at a terminal it needs a pseudo-console (Windows 10 1809 or later) and refuses without one | runs where `claude` is on `PATH` | same as macOS |
| `moxi cloud setup` | refuses: it runs only in a cloud session | refuses | runs in the cloud session's machine |
| `moxi cloud past-sessions` | refuses: it runs only in a cloud session | refuses | runs in the cloud session's machine |
| `moxi_cloud.api.fire` | runs | runs | runs |

`start` needs `git` on `PATH` on every system.

## `start --cli` and what it costs

`moxi cloud start --cli --task TEXT` runs `claude --cloud TEXT` in the project's root.
Before it runs, it says what it costs:

- `claude --cloud` takes one repo, so the session starts with the project's repo alone
  and attaches each data repo itself. `moxi cloud setup` in the session names each one
  to attach. Each attach waits for a person to approve it in the session, on claude.ai or
  the Claude app, and an unattended session can expire while it waits.
- The session runs in your default cloud environment (`/remote-env` in Claude Code), not
  the one cloud's `environment` setting names. That environment needs the script
  `moxi cloud script` prints.

Which terminal `claude` gets:

- **Yours**, when a terminal is on stdin and on stdout and the core's agent test finds
  no agent session the run was started in. `claude` runs as if you had typed it: you see
  its checklist and answer its questions, its folder trust question included, and the
  exit code is its own. Nothing bounds it.
- **A private one**, in every other case: an agent's shell, a script, a pipe. `claude`
  runs on a pseudo-terminal cloud opens for that run, and nothing is typed into it.
  When Claude Code asks whether to trust the project's folder, the run ends at once and
  `start` refuses, saying how to trust it: run `claude` in that folder once and answer
  the question yourself. Trusting a folder is your call, so nothing in Moxi answers it.
  The run also ends at `cli_wait_s` and refuses with its last lines, so a question no
  one can see never hangs it.

The agent test is a fence, not proof: it knows only the agents the core names (Claude
Code, Codex and OpenCode). An agent it doesn't know gets your terminal's path, which
has no bound.

With sessions installed (the `sessions` extra), a session link the private terminal's
`claude` printed is handed to sessions' list of cloud sessions, also when `claude` then
ended badly or ran past `cli_wait_s`. sessions records it only while its `cloud.enabled`
is on, and then copies the session's transcript to this machine
(`moxi sessions cloud list` shows it). Without sessions nothing is handed over and
nothing is said; when sessions refuses or fails, the start gains one `warning` line and
is otherwise the same. On your own terminal cloud doesn't see `claude`'s output, so it
knows no link and hands nothing over: record the session with
`moxi sessions cloud add <link>`.

## Settings

`moxi config cloud` shows them; `moxi config set cloud KEY VALUE` changes one.

| Key | Default | What it does |
|---|---|---|
| `modules` | `["loadout"]` | the modules a session installs besides the core and cloud; loadout is always added |
| `extras` | `{}` | per module, the extras a session installs with it |
| `install_from` | empty | where a session installs Moxi from: empty for the package index, which holds only released modules, or `git+https://github.com/<owner>/<repo>@<ref>` |
| `environment` | empty | the cloud environment the session link names |
| `loadout_repo` | empty | the GitHub repo, `owner/name`, that holds your loadout folder |
| `env` | `{ CLAUDE_CODE_PROMPT_CACHE_TTL = "1h" }` | the lines `moxi cloud script --env` prints; anyone who uses the environment can read them, so no secrets |
| `cli_wait_s` | `120` | how long, in seconds, `start --cli` lets `claude --cloud` run on a private terminal |
| `tasks` | `{}` | the scheduled tasks `moxi_cloud.api.fire` may start, name to the Fire URL of the task's API trigger (see [Fire a task](#fire-a-task)) |
| `triggers_guard.round` | `false` | the trigger gate's round half: a cloud build starts only from a commissioned stage of a round (needs turns and rounds) |
| `triggers_guard.setup` | `false` | the trigger gate's setup half: a trigger's environment and sources must carry your loadout (needs turns) |
| `session_guards.enabled` | `false` | carry your guards, their settings and your guard files into cloud sessions through `moxi cloud script`, where what they don't refuse runs without asking you (see [Your guards in a cloud session](#your-guards-in-a-cloud-session)); it takes effect when you print and paste the script |
| `triggers_check.tell` | `[]` | the comms names `moxi cloud triggers check` tells of skipped rounds, non-builds, refusals, each list page that did not feed the ledger and a ledger no page fed recently; empty prints only |
| `triggers_check.fresh_s` | `3600` | seconds the trigger ledger stays fresh after a `RemoteTrigger` list page feeds it; past them the check says it isn't fed |

The `env` default asks Claude Code for the 1-hour prompt cache, which needs Claude Code
2.1.242 or later. A subscription within its included usage already gets the 1-hour cache.
With an API key or usage credits, a 1-hour cache write bills at a higher rate than the
5-minute one; set `env` to `{}` to leave it out.

Per project, the `repos` table holds what no other module knows, one row per project
repo:

```sh
moxi config set cloud repos.acme/api '{ memory_repo = "acme/api-memory" }'
```

A row may set `memory_repo` (the repo memory exports this project to), `environment`
and `loadout_repo` (each in place of the module key for this project), and the three keys
of [Past sessions](#past-sessions): `sessions_repo`, `sessions_folders` and
`sessions_most`. A row without them works as before.

## Past sessions

`moxi cloud past-sessions` lets a cloud session read its own project's past sessions, as
whole transcripts and up to a number of the newest, from a private GitHub repo that holds them.
It is off until the project's `repos` row names that repo:

```sh
moxi config set cloud repos.acme/api '{ sessions_repo = "acme/transcripts", sessions_folders = ["/home/you/api", "C:\\Users\\you\\api"], sessions_most = 1000 }'
```

| Key | Default | Holds |
|---|---|---|
| `sessions_repo` | empty: the command is off | `owner/name` of the repo |
| `sessions_folders` | empty: the command refuses and names the key | the project's folders on the computer where its sessions ran, as absolute paths, Windows paths included |
| `sessions_most` | 1000 | the limit, the most sessions listed: the project's newest by their last line |

A row that still holds `sessions_days`, the limit in days that `sessions_most` took the
place of, is set and read without failing; its days count for nothing, and `moxi cloud script`
and `moxi cloud past-sessions` each say so in one line on stderr. The script carries
the row into the session without it.

A session belongs to the project when the folder it was started in is one of
`sessions_folders` or inside one. Each folder is compared as a path of its own system,
whatever system the command runs on: a Windows path without case and with `/` and `\`
alike, a Linux or macOS path as it is written. A folder that only begins with the same
letters (`/home/you/api-old` for `/home/you/api`) is not inside.

The script carries the row into the session as it carries every row, and with
`sessions_repo` set in any row it also installs sessions with its `secrets` extra.
`moxi cloud setup` then says, in one line, `past sessions: moxi cloud past-sessions lists
this project's newest 1000 sessions`. The repo is a data repo for the trigger gate, as
a `memory_repo` is, and it is not in the link `moxi cloud start` prints: a session given
it at its start would clone it whole.

| Call | Does |
|---|---|
| no argument | gets the repo's newest state and lists the project's newest sessions up to the limit, newest first: last change, start, size, id and name; the last line says how many and how to pull |
| `ID...` | pulls each session whole, with its subagents and tool results, and prints `moxi sessions read <id>` for each; an ID may be the start of an id that fits only one |
| `--all` | pulls every listed session |
| `--json` | the same as data |

An ID not among the project's newest up to the limit, of another project, or a start
that fits two sessions is refused with the reason, and nothing is pulled. This keeps a session to its own project
by default; it is no lock, since whoever can read the repo can read all of it. A pull
goes in parts of about 200 MB by the list's sizes, each with 5 minutes, and says when each
is done; a command cut off partway is run again, and a second `--all` goes on from what
is already there. It adds the folder above each pulled session's project folder to
sessions' `claude.archives`, keeping what is there, so `moxi sessions read` finds it.

When git is refused because the repo is not attached to the session, the command prints

```
attach: acme/transcripts (past sessions)
acme/transcripts is only to be attached, not cloned, whatever the attach tool answers; run this same command again once it is attached
```

and exits 3. Attach the repo and run the same command again. It exits 1 when it refuses,
and 75 while another run holds its lock.

### The repo's layout

Any repo laid out like this works, however it is filled:

- Session files sit under project folders, as Claude Code keeps them:
  `<project folder>/<session>.jsonl`, with the session's subagents and tool results in
  `<project folder>/<session>/`. Project folders may sit at the top or in folders of
  their own (`backup/<project folder>/...`).
- At the top, `sessions.jsonl` holds one JSON object per main session, sorted by `path`:

| Field | Holds |
|---|---|
| `session` | the session's id |
| `path` | its file in the repo, `/`-separated |
| `folder` | the folder it was started in: the first `cwd` in the file |
| `started`, `changed` | the first and the last `timestamp` in the file, ISO 8601 with a zone |
| `size_bytes` | the size of its file and everything beside it |
| `name` | its title, or null |
| `left_out` | optional: paths of files beside it that a pull leaves out, each named when it is pulled |

A session's age is read from `changed`, never from the commits, so the list is how the
command knows it without pulling it. A row it can't use (no id, a path outside the repo,
a `changed` without a zone) is passed over. A session the list doesn't name is never
offered.

### The command's own clone

The command works in a clone of its own in cloud's state folder, and never reads, changes
or speaks of a clone of the repo anyone else made, one beside it included. Nothing in it
is yours, so after every call that ends well, whatever cut the calls before it, it holds
exactly the pulled paths, each with the content of the newest commit fetched, and
nothing else:

- It is of depth 1, without contents and without a checkout, made under another name
  and renamed once git ended well. A git that reaches the remote has cloud's limit of 60
  s; a checkout that fetches a part has the part's 5 minutes.
- One lock of its own stands around its git work, and it runs one git at a time; a
  second run waits for it up to the time of one part, then says who holds it.
- Under that lock each call first ends a git an earlier run left running, then removes a
  left unfinished clone and every `*.lock` file in the clone's git folder.
- Then every call, a list or a pull, fetches the default branch, sets the sparse
  checkout (`--no-cone`, each path anchored with a leading `/`) to `sessions.jsonl` and
  the pulled sessions less their `left_out` files, checks the commit out with force and
  runs `git clean -fdx`. A step that fails for another reason than the network, a
  refusal or its time limit has the clone made again and the steps tried once more.
- On Windows every git of the command runs with `-c core.longpaths=true`, so a pulled
  file whose path passes 260 characters, deep under a project folder with a long name,
  is still fetched, checked out and cleaned; no git setting of yours or the system's is
  changed. On every system a pulled file holds the commit's bytes, whatever git's
  line-end settings or the repo's `.gitattributes` say. Each pulled file is then opened as `moxi sessions read` opens it, and one that
  can't be (on Windows, a path over the limit while long paths aren't switched on for
  programs) is named with its reason in a `can't be opened here:` line, and in
  `unopened` with `--json`; it is never left out silently.

## Fire a task

A scheduled task you make on claude.ai can have an API trigger: a Fire URL and a bearer
token. `moxi_cloud.api.fire(name, text)` POSTs to it and starts one run of the task, from
any process on your machine: a script or a queued command starts a cloud session with no
agent session of its own. The run gets `text` in a `<routine-fire-payload>` block marked
as data, so the task's own prompt must say what to do with it. It returns a `Started`
with `how="fire"` and the run's link in `session`, or `code` 1 and one line in `refused`;
it never raises.

1. On claude.ai/code/routines, make the task (its repo, environment and prompt), add an
   API trigger and generate its token. The web shows the token once; no command can make
   a trigger or its token.
2. Name the task in cloud's settings, by a name of yours (letters, digits, `.`, `_` and
   `-`). The `tasks` setting is set as a whole table, so this replaces any tasks
   already in it:

   ```sh
   moxi config set cloud tasks '{ "check" = "https://api.anthropic.com/v1/claude_code/routines/<id>/fire" }'
   ```

3. Write the token, alone, to the file `check.token` in the `tasks` folder of cloud's
   state folder. `moxi_cloud.fire.token_path("check")` gives the path:

   | System | Token file |
   |---|---|
   | Linux and macOS | `$XDG_STATE_HOME/moxi/cloud/tasks/check.token`, `~/.local/state/moxi/cloud/tasks/check.token` when `XDG_STATE_HOME` is unset |
   | Windows | `%LOCALAPPDATA%\moxi\state\cloud\tasks\check.token` |
   | any, with `MOXI_HOME` set | `$MOXI_HOME/state/cloud/tasks/check.token` |

   Keep it readable by you alone: `chmod 600` on Linux and macOS; on Windows your own
   local application data folder is already private to you.

cloud reads the token at each fire and never prints it, logs it, keeps it in a setting or
puts it on a command line; an answer or error that holds it shows `<token>` in its place.
Each request carries the beta header `anthropic-beta: experimental-cc-routine-2026-04-01`
and `anthropic-version: 2023-06-01`, and may take 60 seconds (`FIRE_TIMEOUT_S`).

It refuses, before any request, a task `tasks` doesn't name and a token file that is
missing, empty or not one header-safe line, and a Fire URL no request can be made to (a
port that is no number, or a user in it, say) and a proxy setting that can't be used,
each naming the fix; and after one, an answer that isn't 200 (with its status and the
first 300 characters of its body; a redirect is answered as its 3xx status and never
followed), a request that failed or got no answer in time, and a 200 that gives no
`https://` session link.

A caller that must know whether to fire again asks for cloud's interface 3 and reads
four more fields of the `Started`. Each is None on a start that isn't a fire:

| Field | What it says |
|---|---|
| `ready` | False when a person must fix something first: cloud's settings, the task's row, its URL, its token or the machine's proxy setting. True once a request was tried |
| `sent` | False when nothing was sent: `ready` is false, a name that doesn't resolve, a refused connection, a certificate that fails. True once the request may have reached the service, so a run may have started even where `ok` is false |
| `status` | the answer's HTTP status, or None when no answer came |
| `retry_after_s` | the answer's `Retry-After` header in whole seconds, or None when it is absent or isn't a whole number of seconds |

Limits: Claude allows 30 runs an hour per task (a run started on the web counts too) and
100 API fires an hour per account. The API trigger is a research preview: its beta
header can change.

The trigger gate (`triggers_guard`) does not see a fire. It judges `RemoteTrigger` calls,
`claude --cloud` and `moxi cloud start --task`; a fired task was made on the web, where
the gate never sees it either, so what it may do is what you gave it there.

## The trigger gate

An agent can start work in Claude's cloud in three ways: a trigger it makes or changes
(Claude Code's `RemoteTrigger`), a `claude --cloud` command, or `moxi cloud start --task`.
Work started there can change a repository as work on your machine can, out of sight of
your local checks. The trigger gate holds such work to the same rule as any other build
when you use rounds: a cloud build starts only from a commissioned stage.

It is a turns guard, `cloud.triggers`, so it needs turns
(`moxi install cloud --with turns`), and its round half needs rounds too. Two switches turn it on, both off by
default; a switch takes effect for agent sessions started after it is set:

- `triggers_guard.round`, the round half. A task whose repositories, less your data repos
  (the loadout repo and each `memory_repo` and `sessions_repo`), are not empty is a build. Its brief must
  hold, on a line of its own, the first line of the block `moxi rounds commission`
  prints:

  ```
  round <project>/<slug>   stage B<n>   flow <flow>
  ```

  The stage must be an open build, and the repositories the task attaches must be
  exactly the stage's repo. A task that changes no repository says so with a line
  `Not a build: <what it does>` instead, and passes. With rounds missing, every build is
  refused, since a gate that admits because its reader is gone is no gate.
- `triggers_guard.setup`, the setup half. A trigger made or changed must name an
  environment cloud's settings name (as an `env_` id) and attach the loadout repo, so
  every trigger session gets your skills and global instructions. The loadout check is
  off while `loadout_repo` is empty, and the environment check while `environment` is
  empty or not an `env_` id.

Calls that only read or fire a trigger already judged pass without the gate reading
anything: `list`, `get`, `list_runs`, `get_run_log`, `create_webhook_trigger`, a `run`
with no body, and an `update` that sets only its name, schedule, enabled state or MCP
connections. A `create` is judged whole. With the round half on, an `update` or `run`
that changes the brief or the sources must send both, plus
`job_config.ccr.environment_id`, so the brief is judged against the repositories it will
run with and RemoteTrigger accepts the partial `job_config`; the setup half alone judges
only the environment and the sources it sets. An action or a body field the gate doesn't
know is refused until cloud names it.

In a shell command, the gate reads Claude Code's `Bash` and `PowerShell` calls and each
other harness's shell call, Pi's `bash` and `powershell` among them. A `PowerShell` call,
Pi's `powershell` call, and Codex's shell call on Windows, where Codex runs PowerShell,
are read as PowerShell; the rest as a POSIX shell, Pi's `bash` included (on Windows it
runs Git Bash or another `bash.exe`). A call a Pi `codemode` script makes is judged as the
model's own. On Pi the gate runs only where turns serves Pi's endpoint, which is not on
Windows, and only once turns' guard table lists Pi: until then cloud declares Pi's calls
to turns not at all. A
`claude --cloud` start's task is `--cloud`'s own argument, the word right after it (or
`--cloud=<task>`), as Claude Code reads it; a start that gives `--cloud` none and has
more than one other word that is no option is refused, asking for the task right after
`--cloud`.

A refusal tells the agent each reason and its fix. A gate that errors or runs out of
time refuses what it would judge, naming `moxi doctor cloud`; a broken gate never stops a
read or a disable. `moxi cloud start` judges its own task only when an agent session
started it; a person at their own terminal is not judged.

The gate keeps records under cloud's state folder, in `triggers/`: `admitted.jsonl`
(each build admitted, with its round, stage, the round's lead and a hash of the brief),
`refusals.jsonl` (each refusal and its reasons), and `round_on.json` (when the round half
was first found on).

What it can't see:

- shell indirection: a `claude --cloud` inside `bash -c` is read, but one in a script
  file, behind a variable or inside `eval` is not seen, and one after a `cd` is judged
  against the folder the command started in;
- a command or flag spelt through an expansion, such as `--cl$'o'ud` or `--c${X}loud`:
  the shell builds `--cloud` only when it runs, so the gate never sees it;
- a trigger made on claude.ai or in the Claude app, outside an agent's tools;
- a bodiless `run` or a webhook firing a trigger that was made around the gate;
- a repo whose `origin` is an SSH host alias: the stage's repo is read from the URL
  without resolving the alias, so the build is refused; use a `github.com` origin.

## Your guards in a cloud session

Your guards (turns' guards, those of other modules and your own guard files) can decide
in Claude Code's cloud sessions as they do on your computer. Turn it on, then print the
script again and paste it into the cloud environment's Setup script box:

```sh
moxi config set cloud session_guards.enabled true
moxi cloud script
```

In cloud sessions your guards will decide, and what they don't refuse runs without asking
you. That includes pushes to any branch of the attached repos, writes through your
connectors (mail, calendar, chat), and everything in scheduled runs, where Claude's own
safety check can be skipped. Two things differ from your computer. Writes to folders like
.claude, .git and .vscode still ask, or are refused if you have a guard that refuses such
questions. And a guard file of yours that needs a program the session doesn't have may
let calls through, unless it is written to stop with an error. Change a guard later, and
cloud sessions keep the old one until you print and paste the script again.

The switch takes effect only when the script is printed and pasted; it says nothing in
the session itself. Turning it off is the same: set it to `false`, then print and paste
the script again.

**What is carried.** On your machine the script asks turns (interface 11,
`cloud_guards`) which guards are on for Claude Code and what each needs. It carries the
modules those guards come from, installed as the session's other modules are (with
`install_from`'s `--from` lines and the `extras` table's extras); each setting the
guards name, set with `moxi config set` as it is here; each guard file of yours, written
under turns' config folder in the session; turns' `guards.run`, set to those guards and
files, so each runs there whatever its switch says (your own `guards.run` isn't
carried); and the *expectations*, a digest of each of these. Its last step, `moxi turns
cloud-hook enable --expect -`, places turns' hook in Claude Code's settings and writes the
seal only where everything there matches. A step that fails prints its line and the
script goes on: what a guard needs and didn't arrive means no call is allowed without
asking, and a refusal still stands. `moxi cloud script` names each guard, setting
(module and key) and file it carries, on stderr and in the script's first comments.
Anyone who uses the environment can read the script, so these and their values, paths of
your machine included.

The script is refused, with nothing to paste, when turns isn't installed, doesn't load or
is too old to carry guards; when a guard can't be carried whole (turns says why, one line
each); and when the script passes the 64,000 bytes the Setup script box takes from a
file, naming its size and what takes the most room. A user who asked for guards never
gets a script without them.

**What needs a new paste.** Any change to a guard, its settings or its file; turning
this off; and a newer Moxi whose guard names other settings. A setting changed in the
session and put back matches again.

**What follows by itself.** With `install_from` empty or naming a branch, new sessions
get the newest Moxi within about two days, so whoever can publish what it names runs code
as root in them; released versions are the safer choice. With a commit id, sessions stay
on that Moxi whatever is fixed later, and the doctor warns.

This script is for Claude's hosted environments. Run on a computer of your own that
serves cloud sessions (a self-hosted runner), it opens that computer: sessions there run
what your guards don't refuse, without asking.

In a session, `moxi cloud setup` says `guards: deciding here (N guards)`, or `refusing
only` and why, or `not placed`. `moxi turns cloud-hook disable` takes the hook and the
seal out of a session, and Claude Code asks as usual again.

To be tighter than your guards alone:

- leave connectors off a session that doesn't need them;
- turn on branch protection on GitHub for the branches a session must not push;
- write a guard file of your own that refuses what you don't want to run unasked;
- start the session in plan mode;
- add an `ask` or `deny` rule to the repo's own Claude settings. It holds with one repo
  attached, not with several.

## The trigger ledger and its check

With turns installed, cloud registers an after-tool row that names Claude Code's
`RemoteTrigger`, so each of its calls hands the row the call's input and the tool's whole
result (turns' `tools` option). On a `list`, `get`, `create` or `update` the row writes
each trigger it finds to `triggers/ledger.jsonl`, one line each time a trigger changes:
its id, name, when and how it was made, its environment, its repos, the lines of its
brief that say what it is, and the same hash of the brief the gate's admissions hold. It
keeps no brief text. `RemoteTrigger list` returns only the newest page. Each `list` writes
a line saying whether that page fed the ledger and, for a newest-first page, the trigger
ids in page order. A whole list feeds the ledger. Otherwise a page feeds it only when
its oldest trigger was on an earlier newest-first page, which proves nothing sat between
the page and what the ledger already held. The first page does not feed unless it is the
whole list. A page that does not feed still keeps its ids, so the next page can reach
back to it. A result that doesn't read writes one line saying why; so does a result turns
dropped for passing the 4 MiB it carries in a message. The doctor warns while the newest
ledger line is unread, counts the dropped ones, and says when a list page last fed the
ledger. The row reads nothing else, rounds included, and a fault in it never stops the
call.

`moxi cloud triggers check` joins the ledger with `admitted.jsonl` by brief hash and finds:

- **skipped round**: a build no admission covers, with its name, repos and when it was
  made. A trigger is a build when it attaches a repo other than a data repo and its brief
  has no `Not a build:` line standing alone. Builds made before the round half was first
  on (`round_on.json`) get one line counting them, not one each. While that file is
  missing, a larger count is shown again so later builds do not go quiet;
- **not a build**: each trigger whose brief says `Not a build:`, with that line, so a
  false declaration is seen;
- **admitted**: each build an admission covers, with its stage and the session that sent
  it. This one goes to the round's lead the admission names;
- **refusals**: how many calls the gate refused per session since the last check;
- **not fed**: one line for each `list` page that did not feed the ledger, keyed by that
  list's time, even if a later page fed it before the check ran; and a separate line when
  no page fed it within `triggers_check.fresh_s`, since an empty check would otherwise
  read as all clear. Both lines name the one-page limit and say to run `list` more often.

With comms installed, each line goes through comms' teller under cloud's reserved name
`cloud`, to `triggers_check.tell` (or the lead), and is tried again while comms can't be
reached. Without comms, or with no one to tell, it is printed. The check keeps its own
record, `triggers/check.json`, of each line shown, so each is shown once; a trigger given
a new brief is a new line. `--all` prints every line again. The check reads no rounds.

What the ledger can't see: a trigger no `RemoteTrigger` result in a session with this row
has shown. A trigger made on claude.ai, in the Claude app or by a session on a machine
without cloud and turns is seen only when a later `list` page reaches it. A trigger older
than the newest page is known only when its own `create`, `update` or `get` result reached
the row, or a chain of newest-first pages reached back to it. More triggers made between
two lists than one page holds leave a gap, which the check reports as not fed. Codex and
OpenCode have no `RemoteTrigger`, and their events carry no input or result.

## Notes

A cloud session gets no notes yet. cloud attaches a project's notes only through a
per-project export from notes, which notes doesn't have yet; `start`, `setup` and the
doctor each say so.

## Doctor

`moxi doctor cloud` checks the settings and the `repos` rows, the loadout folder's
remote, loadout's push (a warning when it is off, naming the install line that turns it
on), the notes line, each `memory_repo`'s export folder, what `start --cli` needs here
(`claude` on `PATH` and signed in, and a private terminal), `install_from`, your guards in
cloud sessions (`off` with `session_guards.enabled` off; else how many guards the script
would carry and that a change, or turning it off, needs a new print and paste; a warning
when `install_from` ends in a commit id; an error with the reasons where the script would
be refused), the trigger
gate (an error when a switch is on and turns is missing, or the round half is on and
rounds is missing or too old), the setup half's checks (a warning for each one left
off by an empty `loadout_repo` or an `environment` that is not an `env_` id), the trigger
ledger's row (a warning when it isn't registered with turns or its newest line is
unread, else how many triggers the ledger holds and when a list page last fed it; while
none has, the row names the one-page limit), and
the results turns dropped before they reached the ledger (a warning naming how many).

## Notes in a session

With notes at interface 2 (`moxi install cloud --with notes`), a session gets its
project's notes export by default. `moxi cloud start --notes NAME` (repeatable, or a
comma list) gives it other projects' exports too, and `--no-own-notes` leaves its own
out. The same choices are `api.start(notes=, own_notes=)`, and a launch picker builds
on `api.notes_choices()`. A start inside your notes repo is refused: a session there
would get every note.

For a start made by hand, put `run moxi cloud setup --no-own-notes` in the task to leave
the project's own notes out. If that flag is dropped, a GitHub export gets an `attach:`
line, while an export on your own server is cloned without an attachment approval.

In the session, `moxi cloud setup` brings the project's own export in however the
session started, unless the launch left it out. `moxi cloud notes NAME` pulls another
project's export in; an export on your own git server is cloned from its URL, and
every line that names one says the bound: this session can read and write every repo
the environment's token for that host can. Give each environment a token that reads
and writes only the exports its sessions should get, with write access to each export
whose notes a session should send home; a read-only token leaves a session's notes
unpushed, which the watcher's doctor row shows.

Notes written in a session come home on their own only while the session's notes
watcher runs. It does from the session's start or resume where the session reads
Moxi's session-start hook, and otherwise after any shell command, `moxi cloud setup`
or `moxi cloud notes`. Where the session reads no hook, after it resumes from idle or
in a session that runs none of those, what is written stays in the session until one
runs.

The watcher looks at each notes clone about every five seconds and saves what the session
wrote there, whatever branch the clone is on and whoever commits. It saves from its own
work tree in cloud's state folder under `notes-trees/`, which `git worktree list` in the
clone shows beside the branch `notes-cloud/<id>`. The clone keeps its files, index, branch
and HEAD. The watcher registers the push gate through the clone's local Git configuration
or hooks directory, depending on the Git version.

- **New text is saved:** what is in a note's file, and what a commit brings that the
  export doesn't have yet, whether an agent made it, on its own branch too, or it was merged,
  pulled or picked from somewhere else.
- **An older text or a deletion needs a clear sign:** git can put an older text into a file,
  or take the file away, just as a person can. So a note goes back to an older text, or is
  deleted, in what is saved only when git did nothing but commit since the last look:
  no switch of branch, pull, reset, stash or cherry-pick, and no merge or rebase begun or
  ended. Then it was done by hand, as with an editor, `rm`, `git restore`,
  `git checkout -- <file>` or `git clean`. `git revert` counts as done by hand too. When it isn't clear, the
  saved note stays as it is and the doctor's row names it. Delete the note on its own, or
  put the older text in, a few seconds away from other git commands.
- **What is taken back is taken back:** when such a deletion or older text is undone in the
  clone, by hand or by a reset or a stash, or a merge or rebase is aborted, the saved note
  has its earlier text again.
- **When:** a commit goes out at the next look, a changed file once it has held still for 15
  seconds, or 45 seconds after the first change. A push that fails is tried again about
  every minute. When the watcher is stopped, it saves what is left.
- **Where to:** each clone, and each work tree an agent adds to one with `git worktree add`,
  has a branch of its own, `notes-cloud/<id>`. The id contains only lowercase ASCII letters,
  digits and hyphens. Landing reads that branch prefix as the contract for notes written in
  a cloud session.
- **Two texts of one note:** a text replaces only the text it was made from. An edit of an
  older text, as on an older branch, is saved beside the newer one as a second copy, such as
  `plan.copy-2.md`, and lands under that name for you to merge. So is an edit when the
  watcher can't tell what it was made from.
- **What isn't saved:** these stay in the session:
  - a note with a credential finding in its text or new name, subject to the file text
    allowance below;
  - a file over 10 MB (10,485,760 bytes), until it is smaller;
  - a new note that git ignores, by a line in `.gitignore` for one. A note that was saved
    before such a line was added is still saved when it changes;
  - a link or a nested repository under `notes/`;
  - a note with git's conflict markers in it, until they are gone;
  - a text that was written and undone again before the watcher's next look, about five
    seconds, and never committed;
  - a text a commit brings when the saved note already has the one that followed it: an edit
    the commit left out, or the earlier text, put back before that look.

`moxi doctor cloud` in the session has a `notes watcher` row. It is `ok` while the watcher
runs and nothing keeps a note back. It warns, with the clone and the reason, when a note has
waited more than two minutes, a push is refused, a file is held, a note has conflict markers,
or a clone can't be read or saved. A note on its way only shows in the count of paths not
pushed. The row names these without a warning:

- a second copy;
- a note whose older text or missing file in the clone didn't change what is saved;
- a new note that git ignores;
- a clone whose export the session's catalogue doesn't list: it comes home only where a
  machine has an export row for it.

### The notes push gate

The watcher registers `cloud/notes-push-gate` in each watched clone. The gate needs
`moxi-repo` interface 6 and the `credentials` scan in `moxi-secrets`. It checks changed
files, commit messages and new file names in outgoing commits, even when a later commit
removes the credential. A refusal names the rule and where to look. If the name itself has
a finding, the refusal uses a number for the path. If Git or the scanner can't supply what
the gate needs to check the push, it refuses with the reason.

The watcher checks note text and new names before it commits. Both checks can reuse a
credential in note text if any file under `notes/` at the last fetched default tip has the
same finding. This requires exactly one origin fetch address and one origin push address,
and they must match. A manual push must also go to that address. A new name or a commit
message gets no such allowance.

The last fetched default tip may be out of date: you changed the origin URLs, or the
remote's history was rewritten. So before the gate lets a credential through, it asks the
destination whether it has every commit of that tip. If it doesn't, or it gives no answer,
the push is refused.

When the watcher first pushes a new branch, the gate asks the destination whether it
already has the branch's base and the last fetched default tip. If it lacks either, the
gate scans every commit the push would send, older ones too. The destination has 90 seconds
to answer, including the time to fetch what the gate needs to compare. In the watcher's last
pass, when it is stopped, it has 5 seconds, so that a slow destination doesn't hold up the
other clones. Without an answer the gate refuses that push, and the watcher tries again on a
later pass, about a minute after the refusal.

If the commits the gate scans have a credential the destination lacks, the export's history
was rewritten or its address changed. The row then says where this session's notes still
are. Set the address back if it is wrong, or make a fresh clone of the export and copy the
notes into it.

The watcher holds a note that fails its scan and keeps saving other notes. If it holds a
new note, deletions wait too. Take the credential out of that note, or rename it if the
finding is in its name. The deletions go with the next save. The `notes watcher` row gives
the clone's path and a numbered reference for any held name that has a finding.

Git 2.54 and newer run the gate from a local config entry. Older Git uses a small script in
the hooks directory when that directory is inside Git's directory. If an older Git uses an
external hooks directory, the `notes watcher` row gives the line to add to its pre-push hook.
The row also warns when the gate is disabled or can't be registered. The watcher leaves a
disabled gate off.

The gate runs only through Git's pre-push hook. It can't check pushes that bypass the hook,
writes through a hosting API or connector, or pushes made before the watcher registers the
gate. The scan covers outgoing commits. It skips tag annotations, branch and tag names,
author and committer lines, and changes a clone's commit hooks add to the watcher's commits
after its scan.

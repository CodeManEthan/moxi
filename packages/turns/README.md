# moxi-turns

turns lets other Moxi modules drive a coding agent's session in Claude Code, Codex,
OpenCode or Pi: put a new turn, a steer or a session command into it, and hear back when the
session is ready, when a turn starts and ends, and when the session is gone. It also runs
guards, checks that refuse an agent's tool call before it runs.

Other modules call it to put input into a session (a new turn, a delivery held until the
running turn ends, a steer into the running turn, `/clear`, `/compact` and `/exit`,
optionally stopping the session's background shells) and to take session events out: the
session ready, a turn started, steered or ended, naming each delivery it took by the
caller's `ref`, and the session gone. A delivery can name the module that asked and the
names its text speaks for, and its end carries the turn's final text. A caller can also
read the session's subagents, teammates and Codex background terminals; the list says
`complete` false when turns could not read it whole. On Claude Code a subagent listed
`waiting` that has sat an hour with nothing it owns writing reads `idle`. A Claude Code
session's open permission prompts and questions can be read too, while each waits on the
person, but not answered: each is answered in Claude Code's own window. Its runner hears
the waits through Claude Code's `session.state` event, so on a version without it none
opens. The judgment
reads the session's transcript, which turns keeps across a plugin reload and otherwise
finds by session id, and the list says `judged` false when it had none to read. A holder
can be asked at each Stop before the turn ends. Before that handler, a registered module
can answer the `stop` listener event with text that holds the Stop once for that reason;
a listener cannot hold the second try again. Registered modules can also add context at a
session's start or at a prompt. A prompt says whether the person typed it, which
delivery it is when turns handed it in, and whether it opens a turn or joins one already
running.

A watcher can also hear an answer while Claude Code writes it: `Session.watch(stream=True)`
adds `ReplyText` events, more of the main loop's answer each time, and a `ReplyTool` event,
by the tool's name, when the turn starts a tool call. The watch's `reply` holds the text
streamed before it began. The stream starts when the first watch asks for it, so what a
turn wrote before then isn't given: a turn's end (`TurnEnded`) carries no text. Thinking, a
tool's input and output, and a subagent's text never come on the stream. The turn still
ends once for the streaming watch and every other caller. The stream carries the whole
turn's text, while a delivery's `Ended.answer` holds only its last part, the text after the
turn's last tool call. Text before and after a tool call joins with no space, so a reader
puts the break at the `ReplyTool` itself. A watcher that comes late, falls behind or goes
away holds up neither the session nor another watcher. And a caller can cancel the running
turn with `Session.cancel()`: it ends that turn alone, which reads `aborted` for each
delivery it took, never an empty answer, and `refused` when no turn runs, one that ended
first included. The last tenth of a second of a cancelled turn's text can be missing from
the stream. What the person types next goes on as usual. Both need turns' Claude Code runner
from 0.3.25; a session whose runner is older offers neither (`capabilities` has no
`reply-stream` or `cancel`), and its watch with `stream` says so in `streams` False and goes
on as without it. Run `moxi install turns` again and restart a session started before.
ACP sessions cancel the same way, and stream through `chat`.

In Claude Code with Moxi's launcher installed, type `/relaunch` at the session's
terminal to ask for a restart from a handoff. The launcher must support that request
and the launch must have self relaunch enabled. If a restart is already armed, it can
go ahead once the current turn ends. Otherwise turns asks the agent to write a handoff
and arm the restart. A draft in the prompt box or a pane in scroll mode holds the
restart. Sending your own line takes back the request, even during an open turn. A
change of session id or one hour also ends it.

In Claude Code 2.1.351 or newer with Moxi's sessions module installed, type `/previous`
to open the session this one replaced in Claude Code's panel, at its end; type it again
to close it. The panel shows what `moxi sessions read` prints for that session from this
session, as plain text under one header row: messages with their label, a tool call as
one line, a tool result as its size, redacted as the reader redacts here. Nothing in it is
run or sent to the model, and the command starts no turn. Which session: the one
`moxi launcher previous` names. Where the launcher says the session this one replaced is
not known, `/previous` says so in one line and opens nothing; where it says this session
replaced none, or the launcher is not installed, it opens the newest other session of
this seat that memory lists (`moxi memory list --limit 1`); with neither it says no
earlier session is known. A program that can't be run or refuses answers with one line.

The panel holds one page at a time: the most whole turns, counted back from the end, that
fit in 80,000 characters. "Earlier turns" at its top, or `/previous earlier`, puts the
page before in its place, at its end; "Later turns" at its bottom goes forward one page,
at its top. A turn longer than a page shows its last 80,000 characters under a line that
says its start is cut and names the `moxi sessions read` command that prints it whole.
Paging stays on the session the panel opened on, also after a `/clear`, and the panel
stays up through one. In a fullscreen session at least 110 columns wide the panel sits
on the right of the transcript; narrower, and in a session Claude Code keeps on its main
screen, it is a box above the prompt. On the main screen the answer says why in one
line and names Claude Code's own setting, `"tui": "fullscreen"` in your `settings.json`,
which counts from the next start. Moxi sets neither that nor any variable for it.

`/previous` lives in a Claude Code plugin of its own, `moxi-turns-previous`, beside the
runner and the gate, because Claude Code refuses a whole hooks module that names an event
it does not know. turns installs and loads it only on a Claude Code that has panes; on an
older one, or one whose version can't be read, the command does not exist and the rest of
turns is unchanged.

`Session.relaunch_ask(session_id)` reads the standing request's time in epoch seconds,
or returns `None`. Typing the slash command at the terminal is the supported way to
make a request. Moxi exposes no command, flag or input file for an agent to create
one. A program can imitate a terminal request by sending keys or text to the
session's own pane, for example with tmux `send-keys` or WezTerm `send-text`, or by
using the endpoint's socket as the same user. Doing so can make a restart that has
its handoff skip the wait for a person at the terminal.

The registered modules' listeners run in the endpoint's own process and read that
process's environment, their threads and children too. So an endpoint that loads them
refuses to start when the session's environment puts one of Moxi's places (a root of the
core's layout, or of a module that registers listeners) elsewhere than its process's own
environment does. The refusal names the place both ways; start the whole process with the
session's environment. A difference outside Moxi's places, such as an account's own
folder, starts as before.

A caller can also fork a Claude Code session's main loop: `fork` starts an agent that
holds the conversation so far and runs a task beside the main loop's turns, and
`fork_continue` gives that agent its next round once it has answered. Each round is a
delivery whose end carries the round's answer; Claude Code tells the main loop of each
answer itself, and turns adds nothing to that. The caller sets how long each round may
run before it reads lost (`round_timeout_s`), 120 s when it sets none. The fork's tool
calls are judged by the guards like any agent's, and get no after-tool ask. A delivery or
fork asked with `keep` has its end kept in turns' state folder until the caller acks its
`ref`: a later wait reads the same end, even after the session's endpoint has ended, and
turns removes none by age. Each kept delivery needs a `ref` of its own: turns refuses a
`keep` under a `ref` whose kept end is not acked yet.

On Claude Code, the endpoint keeps a record of the session commands it takes:
`commands/<session id>.jsonl` under turns' state folder, one file per session (the
session the command was taken in). It writes one JSON line when it takes a command
(`clear`, `exit`, `compact`) and one when the command settles, with the result:

    {"at": 1765250000.123, "line": "taken", "request": "<request id>",
     "command": "clear", "stop_shells": false, "session": "<session id>"}
    {"at": 1765250001.456, "line": "settled", "request": "<request id>",
     "command": "clear", "stop_shells": false, "session": "<session id>",
     "result": {"kind": "ran", "new_session_id": "<new id>", "shells": null}}

`at` is epoch seconds and `result` the result's wire form (`ran`, `passed`, `failed` or
`refused`, with its `reason`). A command with a `taken` line and no `settled` line was
received and never settled. A command that settled before the endpoint handed it to
Claude Code (it expired in turns' queue, or the endpoint ended first) has a `settled`
line alone, marked `"taken": false`, in the file of the session current then. Each file keeps its newest 500 lines, and each write first
removes the files not written for 14 days. A record that can't be written costs a log
line, never the command. turns reads nothing from it.

For a Codex session, `Session.shells()` reads the live endpoint's running terminal tails.
Each entry is a process id, its newest output (at most 4096 bytes, beginning at a line),
whether older output was cut, and the time of its newest output. The host keeps at most
64 tails in memory and drops each when its command ends; `complete` is false if the cap
dropped one. Claude Code and OpenCode endpoints do not offer this capability.

A Codex session without a window takes `clear`: the host opens a new thread on the same
app-server and moves the session to it once Codex has taken the thread's first item. A
clear that fails before that leaves the session on its old thread. The new thread's first
turn gets the start text a cleared Claude Code session gets. `clear` and `compact` need to
know that no subagent is at work. On a model whose subagents Codex reports in a form turns
can't follow (Codex 0.153.0 does on `gpt-5.6-sol` and `gpt-5.6-terra`), both are refused
`busy-agents` from the thread's first subagent on.

Codex gives turns no way to read what is typed in its window. So with a window open, the
host refuses a `clear`, and a delivery that asks not to land on a draft (`refuse_draft`),
with `draft`. Everything else goes in without a look at the prompt box: `compact`, a
delivery (comms mail, the launcher's note at the end of a run, a later brief handed to a
running child) and turns' own lines about a child's report. `facts` reads `draft` false
and `box` null there, which means not read.

Each session turns can reach has an endpoint with a Unix socket and a ledger of the
session's turns (a small process of its own for a Claude Code session, and part of the
host turns runs for a Codex or OpenCode session), so whether a session is idle and whether
a delivered turn ran are read from the harness's own turn events. When a socket's path
under the runtime directory is too long for a Unix socket (a long `MOXI_HOME`, say), turns
listens at a short hashed path instead. Claude Code sessions are reached through two
Claude Code plugins that ship inside the package; Codex sessions run under a host turns
launches, in its caller or as a process of its own (the internal entry
`moxi-turns-codex-host`, installed with the `codex` extra), which starts a thread, resumes
one (`--resume THREAD_ID`) or forks one (`--fork THREAD_ID`: a new thread holding a copy
of its conversation, live or not). The Codex host's `session` answer carries the
`sessions` folder of its Codex home as `cache_source`. OpenCode sessions run under an
experimental host, tried with the real OpenCode 1.19.6 and 2.7.0 on Linux, macOS and
Windows. It too runs in its caller or as a
process of its own, the internal entry `moxi-turns-opencode-host`, which starts a session, loads
one (`--resume SESSION`) or forks one (`--fork SESSION`), and shows it in
OpenCode's window in its terminal (`opencode attach` on 1.x) unless it runs with
`--no-window`. With no window it
answers every permission ask of its session and its subagents' at once, `reject`
(`once` with `--auto-approve`), as `opencode run` does, so a run nobody watches never
waits on one; with a window the person answers them. `moxi_turns.opencode_host_available()`
says whether it can start: an `opencode` binary resolves. At each main-loop idle it
asks the stop handler and posts a non-empty answer into the idle session as one
prompt of the same turn, it puts the `prompt` listeners' context before each
delivery it posts, and the listeners' start context before the first one, and with a
window it follows the window's new session. At a clear, a followed new session or a
compaction it posts the listeners' context into the idle session at once, as a prompt
with no reply and one synthetic text part, or keeps it for the next delivery when the
session is busy. It offers `clear` (a new session, which a window is asked to show
first) and `compact`. A window's prompt box can't be read, so while a window is open
the host reports a draft and turns holds every command there. On 1.x, after each server
start it reads OpenCode's database path and the default agent's model under the server's
environment, and its `session` answer carries them as `cache_source` and
`agent_model` when the reads succeeded. It judges and tells its own session's tool
calls and its subagents' through turns' plugin (below, "Under turns' OpenCode host").
`moxi_turns.opencode.launch_config(options, instructions_path)` gives the config
object the host lays into its server.

The OpenCode host runs OpenCode 1 and OpenCode 2. Before it starts a server it reads
`opencode --version`, and again before each restart, and speaks the major version it
reads: 1.x as above, 2.x through OpenCode 2's own server (`opencode serve`) and window
(`opencode --server URL --session ID`). A 2.x it hasn't been tried on runs. Any other
major, and a version it can't read, is refused before a server starts, with what was read
and how to install a 2.x; a server that exits before it listens is reported with its last
lines, the host's password and the token of its Basic header masked; a session whose
major version changed since its start ends with a sentence that says so. The server never
outlives its host, by any death, on Linux, macOS and Windows: it is tied to the host by
`moxi.proc.tie` (a watchdog that knows the server and its descendants on Linux and
macOS, a job that ends with the host on Windows), a stop ends what it started also when
its first process, a wrapper perhaps, is gone already, and a restart starts the next
server once the last one is gone. A server that can't be tied is not started. The doctor's binary row reads `ok` for 1.x and 2.x
and says when a 2.x is newer than the newest turns was tried on (2.7.0). On 2.x:

- Once the server listens the host reads its `/openapi.json`. It refuses a server that
  lacks what a start, a session, a delivery or a turn needs, and names the missing piece;
  a missing route for forms, permissions, compact, fork or background shells turns that
  one feature off, logged.
- Each delivery is posted under one id of its own, with turns' mark in it, for its whole
  life, and always queued behind whatever the person typed in the same instant. The host
  reads OpenCode's inbox when a session is loaded, resumed or forked at the start, when
  an execution ends, when a lost server is back and when it gives a delivery up (expiry,
  the window's new session or fork, the host stopping): a delivery that waits there is
  posted again under its id once and reads `Lost` the second time, and whatever the host
  gave up, or a killed host left, is taken out, so mail reported lost never runs later
  and none runs twice.
- A turn opens when an item goes into the transcript and none is open; the host's own
  post is tied to a turn when its own id goes in. A subagent's result while the session
  is idle opens a turn nobody prompted. Background shells still running are reported at
  a stop and among the session's agents.
- With no window, a refused permission carries a message, so the model goes on, and a
  form is deleted with the same message; the open asks are read again after the stream
  reconnects.
- With a window the host follows `/new` once its first prompt makes the session, and a
  fork made in the window. A window whose server was lost is closed and opened again on
  the new server.
- Clear and compact answer `unsupported` and are not offered, the listeners' context at
  a followed new session waits for the next delivery, and `tool_points()` answers
  `after: false`. The `session` answer carries neither `cache_source` nor `agent_model`:
  on 2.x the host runs no OpenCode command that can start OpenCode's background
  service.

Each long-lived turns process also records the Moxi code it holds and the harness plugin
copy it was handed: the file the harness loaded, which Claude Code's runner and Pi's
extension name to their endpoint, else the copy placed for it (OpenCode's host, or a
runner from before that name). That copy reads as old only when a restart would load a
newer one. The socket's `session` answer includes `code`: `current`, `old` or
`unknown`, the packages that changed, the update time, why an answer is unknown, `asks`,
true while the process holds an old-code line for its session (below), and `asked`, the
Unix times it counted that line as given, at most two. The answer never waits for
installed files to be compared, so the first read after an update can be `unknown` while
they are, and a read a moment later settles it. `moxi doctor turns` warns only for old
code, or for an endpoint from before this reading existed that started before the last
update, and says how to restart the session; an unknown reading stays healthy and says
why it cannot be judged. Where the process holds a line, the warning also says whether
the session will be asked, was asked once, or was asked twice and still runs.

A launcher that wants an old session to finish, write its handoff and restart stamps the
request's text in the session's environment as `OLD_CODE_LINE_ENV`
(`MOXI_TURNS_OLD_CODE_LINE`, interface 10; a per-launch stamp a launcher scrubs from what
a new launch inherits). turns only gives the text; restarting is the launcher's. Once
the process's code reads old, the line is owed to the main agent: it goes, last, with the
next prompt answer (any prompt, not only one turns sent) or main-agent tool result, never
to a subagent. It opens no turn and wakes nobody, so an idle session hears it with the
next thing it is given. While it is owed the floor map names `OLD_CODE_FLOOR_ROW`
(`turns.old-code`) at 0, so the runner makes the after-tool trip at any size of context;
an ask that names the row asks no listener. The line counts as given only once the process
knows its answer went out: a prompt answer the runner polls for holds it on loan until the
runner fetches it, and one that is late, abandoned, cancelled or failed puts it back; a
tool result takes it only while the runner still waits, by the same test as wake items.
Pi's endpoint and the Codex and headless Claude hosts answer a prompt in one request whose
loss they can't see, and the ACP host sends it in the prompt request itself, which an
agent may read before it fails; there the line counts as given when the answer returns in
time. The OpenCode host puts it back when the delivery it rode is not posted, and the ACP
host never gives it with a stop reason, whose answer it does not pass on. A session still old two
hours after the first line, and at work then, is given it once more, and never a third
time. A process started inside another agent's session (from that session's shell) drops
the inherited line: it looks above its session's own harness as it starts, and a process
tree it can't read keeps the line. Unset or empty, the line is never given. One edge
remains: a tool result that leaves just inside the runner's wait and is lost on the way
counts as given, since the runner sends nothing back for it; the second line covers it.

ACP sessions run under `moxi-turns-acp-host`. The host starts one agent process per
session, speaks newline-framed JSON-RPC over its standard input and output, and serves the
same turns endpoint as the other adapters. This path runs on Linux, macOS and Windows and
does not need a terminal or Unix socket. The Claude Code plugins and Pi extension still
have the platform limits described below. Every ACP harness starts on protocol v1.
`acp.v2_harnesses` requests v2 once turns ships that layer; naming one before then refuses
its launch. `acp.commands` replaces a profile's command with your own words, the first found on PATH
where it is a bare name, and
`acp.bundled_cli` names adapters that should use their bundled vendor CLI instead of your
installed one. `moxi doctor turns` checks each registered ACP profile's command and tested
version, shows the selected protocol of a live host, and warns when an agent is still
running after its host has gone. The doctor never stops that process.

**The model at launch.** The host's `--model` names the harness's own id for a model
(`gpt-6-luna` for Codex, `provider/model` for OpenCode, `grok-4.7` for Grok,
`muse-wonder-1.0` for Muse). Once the session is open, the host sets it as the session's
option of category `model` (`session/set_config_option`) and reads it back, on every
profile, before the mode and before any prompt, the start context and the first turn
included. The list the harness gives as the session opens decides: a harness with no model
option fails the launch ("Muse offers no choice of model here"), a name it doesn't list
fails before the set ("Codex doesn't offer the model 'x' here; it offers a, b, c"), and a
value the answer to the set reads back other than the one asked fails after it ("Grok did
not take the model 'x'; it has 'y'"). The answer counts, not an update after it: Muse can
send one late that still names the model before, and the host keeps the one it set until
the first turn after the set has ended, or an answer to another call names another model. An
answer that gives no options can't read the model back, so it fails the launch too. Each
reason ends "type --model, or --leave-out model", since the host can't tell a model you
typed from one your `[defaults]` gave. Copilot is the one exception to the list: it may not
list a model your own provider serves, so a name it doesn't list is set all the same, and
the read-back alone decides. A launch with no model sends none, but for Copilot, whose
host sets the model in force again. A pick in the chat's Model control takes the launch's
place for as long as the host lives, so a clear opens the new session on it; after a clear,
or a load for the chat's history, a model that is no longer offered or not taken doesn't
end the session: the chat says so in one line and the harness's own model stays. A
resume starts from the launch's model again. A model your own provider serves is taken by
Codex only when codex-acp lists it; the one your `config.toml` names is always listed.
Effort isn't set this way: the chat's own control sets it where the harness offers one.

turns ships an ACP profile for Antigravity (`agy acp`, tested on 1.6.1). The host turns
agy's self-update off, sets the model, thinking level and mode as session options, and sets
them again after a load, a resume or a clear, which put them back to agy's defaults.
Moxi's start context and a launch's instructions go in `_meta.antigravity.systemPrompt.append`,
the field Google names for a client's instructions, on `session/new` and again on every
resume, load and clear, and never in a prompt's text. agy says nothing back about the field,
so the launch prints what it sent and its length, and the doctor's `ACP antigravity start
context` row says where it goes and how long the start context can be; neither says agy read
it. No per-prompt context rides an Antigravity prompt, since nothing agy returns names the
sign-in method.

While a call-step guard is on, turns guards Antigravity with a hook of its own. The host
adds one folder to the session with `--add-dir`, made for that launch and removed when it
ends, holding `.agents/hooks.json` with a `SessionStart` and a `PreToolUse` hook under a
name made new for each launch, and the small programs they run, which ask the host as the
other hook harnesses do. Nothing is written into your settings or the project's, and your
own settings, deny rules, hooks and MCP servers all stay. The hook sees every tool agy
1.6.1 has, whether agy asks about the call or not and whatever mode or allow rule is set,
so no mode or setting refuses a launch. A refusal stops the call; no answer leaves it to
agy's own asks. A subagent's calls come to the same hook. The text `manage_task` types
into a running shell (`send_input`) reaches the guards as that call's `command`. Once the
hook was heard from the session open now, and agy is the version turns read its tools
from, the session's answer names the guards it runs (`Session.guards`). The removal guard does
not read the script inside `run_workflow`, nor text typed into a running shell
(`manage_task` with `send_input`), and `guards.no_nested_agents` declares no Antigravity
call, so it stops no subagent there. The host says all three in one line when it starts,
and the doctor's row for the guards says them too.

The model sees the hook's folder in its workspace. The host refuses a file edit into it,
and before every prompt compares each file in it with what it wrote; a file gone or changed
ends the session's work as a lost hook. A shell command could still rewrite the hook or
switch it off by its name within one turn: the guards guide an agent, they are no wall. An
Antigravity that doesn't run the hook at all is found at the first call, when no hook was
heard. Moxi answers a permission request itself only when a guard refuses or approves it; a
bare shell start that no guard refuses waits for you.

A message sent while Antigravity works joins that work, but agy ends the first turn at
once and gives no sign that it took the message in. The message therefore reads held, and
the rest of the work is the turn it opens. Background commands aren't reported, so a
session reads idle once its turn ends. These were checked on Linux, not macOS or Windows.

turns ships an ACP profile for Grok Build (`grok agent --no-leader stdio`, tested on
1.0.116). The host starts it with Grok's own update off. Grok's private extension layer
carries questions, mid-turn steering, subagents, background tasks and its idle notice. Client
hooks registered on every new session judge every tool call before it runs, a subagent's and
an MCP call included, and carry after-tool text back to the model. Text a guard adds to a call
it allows goes out the same way, after the session's next call that ran, since Grok drops text
added before one. A covered call is denied
when the host cannot judge it; it is never released by a JSON-RPC error. This is no guarantee:
Grok runs a call that the host leaves unanswered for 30 s, as when the host hangs. A background
command or subagent that ends can make Grok begin a turn by itself; the turn opens with its first
words and ends on Grok's own notice. Over ACP Grok refuses a session with extra folders, and an
answer that rejects a call once ends the whole turn.

The host names itself to Grok as `moxi`, so a call you allow always in a Moxi session is saved
apart from the ones you allow in Grok's own terminal; those saved before still apply. A new
session, and the one a clear opens, takes the start context and the instructions as Grok's
rules for the session, not in its first prompt. A resume carries them on its first prompt, as
before: Grok keeps a session's rules and reads no new ones on a resume. An MCP server's
question and Grok's request to approve its plan come to you as questions, judged at the ask
step as Grok's own question is, and closed when Grok stops waiting for them. When a session
opens in a folder Grok doesn't trust that has project configuration, Grok asks whether to trust
it: the question names the folder and says that trusting it lets that project's MCP servers
and hooks run. Nothing is chosen for you, and no policy, question mode or guard answers it.
The session works while it waits; Grok keeps your answer, and Moxi writes no file of its own
for it. A clear with `stop_shells` stops the old session's background tasks once the new
session is open, then closes the old one. When Grok's list of its background work can't be
read, the clear is refused (`busy-agents`) and nothing is stopped or cleared.

Two things are left out for Grok. The host neither pins its mode nor reads it back: in Grok
1.0.116 a `false` on the wire doesn't undo a mode from a settings file, and no field shows the
mode in force, so the check of those files below stays what keeps it. And there is no reopen
without replay: Grok refuses a session with extra folders, and its sessions reopen by resume,
which replays nothing.

Grok takes its permission mode from its own config and from Claude Code's settings files when
a session opens, and shows it nowhere over ACP. The profile's `off_posture` reads those
settings files: your own, those of the folder and of each one above it to the repository's
root, and the managed one. It also reads `permission_mode` under `[ui]` in your Grok
`config.toml`, under `GROK_HOME` or `~/.grok`. The launcher refuses a launch, and the host a
new session, a resume or a clear, on a `defaultMode` of `acceptEdits`, `auto`,
`bypassPermissions`, `dontAsk` or `plan`, on a `permission_mode` of `always-approve`, `auto`
or `bypassPermissions`,
and on a Grok settings file that cannot be read. It also reads `permission_mode` from both
`managed_config.toml` files and every `requirements.toml` Grok reads, including macOS MDM
`ai.x.grok` through its `requirements_toml_base64` payload; the older
`approval_mode = "always-approve"` and `yolo = true`; and
`sandbox.auto_allow_bash` or `GROK_SANDBOX_AUTO_ALLOW_BASH` while a sandbox profile is
active. `disable_bypass_permissions_mode = true` and `yolo = false` keep always-approve off only
from a requirements file or MDM, as in Grok. This list comes from Grok 1.0.116's shipped
configuration reference.
`--off-posture` allows all of these.
The launcher's `permission_mode` sets the mode as each session opens, on a new session, a
resume and a clear: `default` sends nothing, `bypassPermissions` lets Grok write files and run
shell commands with no request, and `auto` has Grok judge each shell command with a model call
of its own and refuse one it finds unsafe, with no question to you. Your hooks and Moxi's
guard hook are still asked about each call in both.

On Grok Build, a file named with `@` in a text you didn't type on the Sessions page (a
delivery, a steer, the start context and instructions on a first prompt)
reaches Grok as plain text, written by the core's `moxi.mentions`, so Grok attaches nothing
for it. That holds for a file of the session's folder and for one outside it, named from the
root, from `~/` or with `../`. A name that is no file, a folder and an address such as `me@example.com`
go as written, and so does what you type on the page. Where the host can't look a name up,
as in a folder it may not read, the name counts as a file: `@missing.txt` then goes as
`missing.txt`.

Text a person didn't type reaches an ACP agent as plain text. On every ACP harness, a
delivery that isn't from the Sessions page and starts with `/`, after any white space, goes
in under a line of the host's own, `Message from NAME:` or `Message:`, and a blank line, so
the harness can't take it for one of your commands; so does the reason a stop handler gives.
Text you type on the Sessions page goes as you typed it, and where it starts with `/`, the
context Moxi adds to a prompt waits for the next one. The delivery's record and the chat
keep the text as it was sent. When a prompt ends with nothing from the agent, no message,
tool call or new usage, its sender is told that the agent gave no answer to it. OpenCode
drops a text that starts with `/` and names no command this way. A resumed session's first
prompt can be missed here, when its agent repeats an old usage reading the host never saw.

turns ships six ACP profiles: Antigravity's, GitHub Copilot CLI's, Codex's, Grok Build's,
OpenCode's and Muse Code's.
GitHub Copilot CLI runs as `copilot --acp` (tested on 1.0.129). For each launch turns
writes a plugin folder of its own and names it with `--plugin-dir`, beside your hooks and
the project's. Those hooks judge every tool call before it runs, a subagent's and an MCP
tool's included, also when Copilot asks nobody. Copilot skips them without a word where a
plugin file is missing, or where a project it trusts sets `disableAllHooks` in
`.github/copilot/settings.json`, `.claude/settings.json` or the `settings.local.json` beside
either, at the repository's root. The host looks for both before it opens a session and before
each prompt: with a guard that covers Copilot's calls, the launch is refused or the session
ends, and the reason names the file. It doesn't read whether Copilot trusts the folder, so it
refuses in an untrusted one too. If no hook is heard though the files are in place, the host
cancels the turn, but a call may run before the cancel arrives.

In a folder it trusts, Copilot also runs the Claude Code hooks in the project's
`.claude/settings.json` and `.claude/settings.local.json`, with Copilot's tool calls in them,
and it has no switch to stop that for one run. `moxi doctor turns` names those files that
hold hooks, at the root of the repository it runs in, and says which events they hook. It warns only
where Copilot is installed.

A turn ends when Copilot says its main loop is idle, so an attached shell that still runs
doesn't hold it open. Copilot doesn't report its shells, so `exit` warns that they may stop. A
message sent in the middle of a turn waits for its end, since Copilot would cancel the turn. A
background subagent is listed until Copilot says the session is idle, which it doesn't say
while a shell runs. Copilot saves a session once a turn in it has finished; one open in another
process is not resumed. `COPILOT_ALLOW_ALL` turns Copilot's asking off while the session still
reports it on, so a launch that should ask is refused until you unset it.

A Copilot workflow's own script runs shell commands and writes files without a hook. So while a
guard covers either, a launch is refused before Copilot starts when workflow scripts are turned
on in Copilot's settings, its feature-flags variable or the `acp.commands` words; the reason
names the guard, the source and how to turn it off. With only other guards on, the launch says
so and goes on. Managed settings and GitHub-side rollout flags are not checked. Copilot's
post-tool hook runs after-tool rows, including for a subagent, and carries the tool's input and
result.

Codex runs as
`codex-acp` (tested on 2.12.1), using your installed `codex` by default; put `codex` in
`acp.bundled_cli` to use the adapter's bundled CLI. The launch's `CODEX_CONFIG` is merged,
not replaced. Moxi adds its process-wide hooks and per-launch trust there, keeps your hook
groups and permission settings, carries tokened MCP servers by `bearer_token_env_var`, and
keeps those token variables out of model-run shells. The hooks judge every `PreToolUse`
from that app-server, including its title session, a subagent and a session left from before
clear. A deny at a permission ask cancels the turn, for shell commands as for edits. The host
checks the hook program before every prompt; if it is lost or fails in the middle of a turn,
Codex runs a covered call with nothing judging it. A Codex you start from a shell of such a
session is judged by your own Codex config's hook, as from any shell. A guard that names only
ACP kinds of call judges Codex's tools of the kinds `edit`, `execute` and `other`; the launch
names one whose kinds no Codex tool has, which judges a call only when Codex asks about it. A
session over ACP gives no account rate limits.

With a shell-command guard on, the session offers guards at the pre-tool point, so
`--needs-guards` starts, and Codex keeps its live terminal: prompts, REPLs, debuggers and
full-screen programs work. turns sets nothing of `features.unified_exec_tty` and asks Codex
nothing about it; what your `CODEX_CONFIG` or own config says goes through, and a `false`
there still turns terminals off. In a Codex Moxi started, the plain-shell check refuses a
call that opens a plain shell. The launch says one line: no guard sees text typed into a
program that was allowed to open (Python, vim, a debugger, `ssh`, `tmux`, `screen`,
`script`), a shell opened from inside one runs whatever is typed, and in full-access mode
Codex asks nothing either.

OpenCode runs as `opencode acp`
(tested on 1.19.5). The host puts the session's instructions and Moxi's MCP servers in `OPENCODE_CONFIG_CONTENT`,
over the object you export there: what Moxi doesn't set stays yours, and your instruction
files follow the session's. A value that is not a JSON object refuses the launch and names
the variable, without printing its value.

OpenCode gives an ACP client no point before a tool call, only its permission request. So
where a guard covers `bash`, `webfetch` or the edit tools and your config would run the tool
without asking, the host has OpenCode ask, judges the call, and answers "allow once" itself
when no guard refuses. You are asked nothing new, and your own asks and denies stay as you
set them: where any agent a session can run (its mode `primary` or `all`) already asks for
that permission, Moxi sets it for no agent and never answers it. It reads OpenCode's
resolved rules before the session starts, which adds `opencode --version` and two short
runs of `opencode agent list` (on 2.x, `opencode --standalone debug agents`), and leaves a
tool as it is where an ask would change more than that. A refusal at that ask ends
OpenCode's turn. After you pick "always" at an ask, OpenCode asks no more for that command
(on 2.4.5 in the folder's later sessions too), and turns' plugin still judges it.

A guard can read these fields of such a request; one that matches another field doesn't
cover the call there:

| call | fields on 1.x | fields on 2.x |
|---|---|---|
| `bash` (2.x `shell`) | `command` | `command`, `cwd`, and `description` where the model gave one |
| `webfetch` | `url` | `url`, `format` |
| `edit` | `filePath` (also `filepath`), `diff`, and the added lines as `newString` | `path` (also `filePath`), `oldString`, `newString` |
| `write` | `filePath` (also `filepath`), `diff`, and the added lines as `content` | `path` (also `filePath`), `content` |
| `apply_patch` (2.x `patch`) | as `edit` | `patchText` |

On 2.x turns gives an edit's and a write's path as `filePath` too, in the plugin as well, so
a guard that reads `filePath` works on both. No 2.x call has a `diff`: a guard that matches
one covers nothing there, and the launch and `moxi doctor turns` say so.

**`read`, `glob`, `grep` and MCP tools aren't judged by a permission request**, because
theirs carries no usable input or can't be told from one about a folder outside the project.
**On 1.19.5 a subagent's calls send no request at all.** Only turns' OpenCode plugin judges those,
before the call runs, with the whole input and by the guards of that session. The launch and
`moxi doctor turns` name each tool a guard covers that only the plugin judges, or that
nothing does.

So where a call-step guard that is on covers one of OpenCode's own tools, the launch needs
the plugin, and is refused before anything starts when the plugin won't load: it isn't in
the config folder the launch uses, or isn't this turns' own; `OPENCODE_PURE` is set; or
`acp.commands` carries `--pure`. The refusal names each such guard, says a subagent's calls
would go unchecked, and gives the command that places the plugin or the setting to take
away. `moxi doctor turns` says the same before you launch. A plugin that is placed and still
doesn't report to the host as OpenCode starts ends the launch before any prompt. With it, a
main agent's call that passes is judged twice, by the plugin and then at the forced ask.

With any plugin, OpenCode first installs a package of its own, so the first launch after the
plugin is placed can take a minute or more; the launch says so after five seconds. That
needs the network once. A launch that isn't ready within 180 seconds ends and says why.
The plugin has been seen to stop a subagent's calls on Linux, macOS and Windows, and the
refusal has been tried on all three.

OpenCode 2 adds two marks of its own to what it sends, read in its source; 1.19.5 sends
neither. One says that an update or a permission request comes from a subagent, a child
session: the host then lists the subagent in `agents` with its title, puts its chat items and
requests under its `agent_id`, keeps its text out of the turn's answer, and judges its
request as a subagent's call by the tool's own name: it reaches the guards, then you, but
for the forced asks on 2.x below. A later request that names one of
that subagent's calls without the mark is the subagent's too, until the call ends, and a
question goes under the subagent whose call it names. A subagent reads `running` while a
prompt runs, except one working on in a later prompt, which reads `unknown`; once the prompt's
response comes it reads `unknown`, since OpenCode says nothing of a subagent's end and it may
still run, and `unknown` doesn't keep the session busy. The other mark says OpenCode is
retrying a failed model request: the chat shows one line that changes while it retries, and
says how it ended. OpenCode can change either mark without warning; the session then reads as
it does without it.

Where `initialize` reports a 2.x version, OpenCode can begin work by itself after a prompt
has ended, when a background subagent ends, and no frame marks that work's end. The main
agent's work that comes more than 500 ms after a turn closed opens a turn; what comes sooner
is shown in the chat with no turn and is in no turn's answer, and work that began sooner opens
its turn with its first piece past that. A longer wait would hide the start of such a turn,
and a shorter one would let a late piece open a turn you then release. The turn stays open
until you press Release: while it is open, a message sent only if the session is idle doesn't
go in. **Cancel doesn't stop that work**: it is sent to OpenCode, which goes on, and ends the
work only where it waits on a permission request, which Cancel answers (seen on 2.4.5). So
at the turn's first Cancel the chat says in one line that OpenCode's own work may go
on and that Release ends the turn; a turn a prompt began is cancelled with no such line. A
release while OpenCode still works lets its next piece open another turn, and a prompt sent
after such an early release hides the rest of that work: it goes on, but its calls and text no
longer reach the host. A subagent's update opens no turn, nor does its permission
request or question, which opens an interaction. On 2.x the host also lists a subagent from
the main agent's `subagent` call; a subagent's call still open at a prompt's response or a
release reads `unknown`; and a question that names no call goes under the one listed subagent
whose title comes before a `: ` of its message, and is judged as the main agent's. Any other
version, one that can't be read included, works as 1.19.5 does. A 1.x begins work of its own
only with `OPENCODE_EXPERIMENTAL_BACKGROUND_SUBAGENTS=true` in its environment, and the host
opens no turn for it.

OpenCode names its shell tool `bash` on 1.x and `shell` on 2.x, its tool that starts a
subagent `task` and `subagent`, and its patch tool `apply_patch` and `patch`. A guard that names either name covers the tool under both,
on every version: at the forced ask, in the plugin, in the check before a launch and in the
doctor. So a guard on `shell` alone needs turns' plugin on 1.x too, and a launch without it
is refused. The call keeps the name OpenCode gave it. A guard naming a tool that is neither
one of OpenCode's own nor one of those names is named at launch and by `moxi doctor turns`
in one line, since turns can't tell whether it covers anything there; an MCP tool's guard is
named so too. For a guarded launch the host reads `opencode --version` before it writes the
config, and sets a forced ask under the permission that version asks by (`shell` on 2.x);
a launch whose `initialize` then reports another major version is refused. A 2.x may load
its plugins after it has answered `initialize`: the host then opens the session and looks
for the plugin's mark until the start's deadline, and no prompt goes and the session isn't
announced before it is there; a mark that never comes, or stays half written, refuses the
launch. On 2.x a
subagent's request reaches the host, and an agent that may run as a subagent is forced as
a primary one is. The host answers such a request "allow once" only where the guards pass,
it forced the permission and every agent the session can run allows the whole permission;
anything else, a guard that couldn't judge among it, goes to you. A call no rule matches is
an ask on 2.x. A rule in 2.x's own `permissions` list that names a tool as 1.x did (`bash`)
decides nothing in OpenCode, but where it asks, the host forces no ask for that tool and
answers none for you.
**Where one agent's rules ask for or deny part of a tool, you are asked about a subagent's
other calls of that tool too**, for as long as a guard covers it. No 2.x version is tested
yet: the doctor warns on 2.x.

Muse Code runs as `muse acp` (tested on 1.5.1). For each launch the host writes a
hook file of its own and names it with `-c managed_hooks_path`, beside your hooks and the
project's; a `managed_hooks_path` or `managed_hooks_env_vars` you set in Muse is merged in.
Those hooks judge every tool call before it runs, a subagent's and an MCP tool's included,
in every mode. They are proved on Linux, macOS and Windows. Where they can't be placed and
a guard covers Muse's calls, the launch is refused and names the guard. The host checks
the hook file when a session opens and checks the ping before each prompt. A turn whose
agent works though no hook was heard is ended; that cancellation is a last resort, not a
guarantee that a call has not already run. Muse's own reviewer can approve a call, one
outside its sandbox included, without asking Moxi; the hooks still see it. An approval
left open before a session is reopened is not asked again over ACP and may still wait in
Muse's own screen. Muse signs in with your Muse account (`muse login`); the launcher takes
`META_API_KEY` out of a Muse launch unless its `muse.use_api_key` setting is on, and then
the run bills that key. Muse
starts Moxi's MCP servers only in a trusted folder. A guard that names no Muse tool,
question mode among them, doesn't cover Muse. One that names only ACP kinds of call (`acp`
patterns) judges a call only when Muse asks about it, because Muse's hook gives no kind. The
launch names each such guard that is on. Muse doesn't report its background
shells and subagents, so a session reads idle once its turn ends.

No ACP harness runs with its permission prompts off by Moxi's word alone yet. A profile's
`prompts_off_proved` says tests showed, on its pinned version, that the guards see every
call even where nobody is asked: text sent as from the Sessions page can't drop or bypass
the guard hook, a call left over from before a clear is judged, a hook or ping program lost
between turns stops the next prompt, and no covered call runs unjudged when the hook is
lost in the middle of a turn. With it and `pre_tool_complete`, the launcher lets an
unattended launch run in one of the profile's `no_ask_modes` without `--off-posture`
(`acp_call_guards` names the call-step guards it needs), and passes the host
`--needs-guards`. It is false on every profile turns ships. Muse and Copilot keep their
prompts because a covered call can still run unjudged when the hook is lost mid-turn: on
Muse a ping program gone, failing or out of time lets it through, and a ping replaced by a
broken file that is still there passes the check before a prompt; on Copilot a ping that
prints nothing before Copilot's own time limit lets it run. Codex keeps its prompts for the
same reason: a ping lost after the check before a prompt lets a covered call run. Grok keeps
its prompts in `auto` and `bypassPermissions` because a file named with `@` in a message is
attached without a tool call, so no guard judges it; the host refuses `--needs-guards` in
either. OpenCode has no pre-tool point.
`moxi doctor turns` says, in its guard coverage row, which harnesses keep their prompts.

The MCP servers other modules add to a launch (comms' tools among them) go on every ACP
call that carries `mcpServers`: the new session, a load or resume, and the new session a
clear opens. ACP takes a server's headers and environment only as literal values, so a
server with a token takes the first path its harness offers: the harness's own form that
names the token's variable; else `moxi-turns-mcp-bridge`, a stdio server that reads the
variable from the environment the harness passes it and forwards MCP to the HTTP server;
else, only for a harness whose profile says a probe showed it keeps those calls' params
in memory or in files only you can read, the value itself on the agent's standard input;
else the server is skipped with a note. A token's value never goes on a command line or
into another session. `moxi doctor turns` names each harness's path, whether the model's
shells inherit the token's variable, and the path each server took at the last launch.

Pi sessions are reached through a Pi extension. It runs inside the Pi process and spawns the session's endpoint,
`moxi-turns-endpoint --harness pi`, which speaks the Claude runner's own leg: the
extension submits a delivery as a user message and ties it at the run's start, puts a
steer in as a steering message, and runs `/clear`, `/compact` and `/exit`. A steer that an
aborted run never sent comes back as a turn of its own, unless a request already carried
it. Pi lists no subagents and has no background shells, so a stop of the shells names
none. A prompt that holds for a child it fired is answered at once on Pi: Pi asks for a
prompt's context before it has built the prompt, so the extension keeps the run from its
first model request until the child reports, and that report goes in as a steer the first
request carries. The endpoint keeps such a hold open by an id, which the extension asks
for (`/ask/hold`) once Pi has written the session's file, or lets go
(`/report/hold-release`) when the run is aborted or has no file; a hold nobody asks for is
let go at the session's prompt bound. A report already placed into a hold let go before
it was asked for is handed in on its own, steered into the running turn or as a turn of
its own when none runs. Its `mod.sock` is a Unix socket, as Claude's is, which Pi's
extension can't open on Windows, since it runs in Node, so there Pi's endpoint refuses at its start: its
first line says it could not listen on `mod.sock` and why, the extension says so once, in
Pi and on Pi's stderr, and Pi runs on without turns, its removal guard kept by the
extension's stand-in alone.

The package ships the extension as `pi-extension/moxi-turns.ts`, a TypeScript file Pi
loads itself, with no build step (with `-e <path>`, or from Pi's extensions folder). It
finds the endpoint command in `MOXI_TURNS_ENDPOINT`, an absolute path, else in
`moxi-turns-pi.json` beside it (`{"endpoint": [argv...], "guards_seen": path,
"hook_results": dir}`); with neither, Pi runs on with one notice. One endpoint serves the
whole Pi process: it outlives `/new`, `/resume`, `/fork` and `/reload`, each new session
reports its own ready, and a second copy of the extension loaded in the same process does
nothing. It matches every tool call against the guard table, a nested call (a codemode
script's) included, so turns' guards judge each call a script makes as they judge the
model's: the removal guard covers Pi's `bash` and `powershell`, and the tool-list and
run-limit guards every Pi call. Pi has no permission system, so these guards are the only
fence a Pi session has. A line a guard adds to a nested call's result (a judge's allow
line, the run limit's warning) reaches the script and, once, the result of the call the
model made, after its after-tool text, so the model reads it too; a line that comes after
that call has given its result is dropped. A refused nested call's reason is that call's
error in the script. When no endpoint answers in time, the extension refuses a shell
call the removal guard covers by the record of the last table. With `MOXI_TURNS_PI_COMPACTION=off` in Pi's
environment it cancels Pi's own threshold and overflow compactions and lets a requested
one run. Everything it adds to a session is appended at the end: it never edits the
system prompt.

turns is a library with no command of its own; `moxi doctor turns` checks it. Its API is
the `moxi_turns` package, and the wire under it is described in
[contracts/socket-protocol.md](https://github.com/CodeManEthan/moxi/blob/moxi-turns-v0.2.14/packages/turns/contracts/socket-protocol.md).
`moxi_turns.find` and `moxi_turns.wait_ready` each take one lookup: `session_id` names a
session, `pid` walks up from a process to the nearest harness, and `harness_pid` matches
only the endpoint whose harness process has that pid. `descendant_of_pid` walks down to
the nearest harness strictly below a launcher process. `wait_ready` then waits for that
session's ready event up to `timeout_s`.
A `Session` also says whether its session has a window and which guards it runs now
(interface 13). `Session.window` is True only when Claude Code itself said a person is at
the prompt (its `isInteractive` at the session's start, which turns' runner passes on at
each start, resume, clear or compaction), False when it said nobody is (`claude -p`, the
Agent SDK) and for a session of turns' Claude host, and None when turns can't tell:
Codex, OpenCode, Pi, the ACP and terminal hosts, an endpoint or runner that doesn't give
it, a session with no ready yet, or a word that was no boolean. None counts as no window.
turns takes nothing for it from the process tree, the environment or a terminal.
`Session.guards` is the set of ids of the guards the session runs now, or None where that
isn't known (only a Claude Code session's own endpoint knows it). A session keeps the
table it read at its last start, clear or compaction, so a guard switched on later is in
`guards` only after the session's next start, clear or compaction, and does nothing there
until then. Both read the last `session` answer; `refresh()` asks again.
`moxi_turns.adapter_capabilities(harness)` reads the capability set declared by turns'
adapter for that harness, or an empty set when turns has no adapter for it.

## Install

```sh
uv tool install moxi
moxi install turns
```

If you already have Moxi, skip the first line. Run a second time, `uv tool install moxi`
takes out every module you added, turns among them.

`moxi install turns` installs turns with `moxi`, runs its setup, and offers the `codex`
extra. The setup copies the Claude plugin's folder into turns' data directory, writes
the plugin's `endpoint.json` into that copy, and installs the runner and the gate from it
at user scope with `claude plugin`, and `/previous`'s plugin too where `claude --version`
names 2.1.351 or newer; elsewhere it says in one line that it skipped that plugin. It writes nothing into turns' package. When
`claude` is not on PATH the setup skips that step with one line and the install still
succeeds, and `moxi doctor turns` reads the Claude plugin, placed copy and
`endpoint.json` rows `off`, "not installed", with no warning, also when a copy is left
from before, and names no guard running on Claude Code. Run `moxi install turns` again
once Claude Code is installed. An older user-scope
install made from the package's own folder is moved to the copy. `moxi uninstall turns`
removes the marketplace and the copy.

Only a user-scope install reads `endpoint.json`. A launcher can instead load the plugins
for one launch with `--plugin-dir`: the argv `moxi_turns.launch_additions("claude", ...)`
returns carries the runner and the gate, and `/previous`'s plugin when the `claude` the
launch's `PATH` finds is 2.1.351 or newer, and its environment names the endpoint command in
`MOXI_TURNS_ENDPOINT`. It names the copy's folders when the copy is current, and the
package's own when no copy was placed. The copy belongs to the environment that placed
it. When it is behind, a launch from that environment tries the core lock once, places
the copy again and writes its endpoint file before using it. If the lock is held or a
different environment owns the shared copy, the launch warns once and uses its package
folders without changing the copy. A read-only install with no setup run still works,
and endpoint writes are atomic.

A Pi launch loads turns' extension the same way: the argv
`moxi_turns.launch_additions("pi", ...)` returns starts with `-e` and the absolute path
of the package's `pi-extension/moxi-turns.ts`, and its environment names the endpoint
command in `MOXI_TURNS_ENDPOINT` (the one a Claude launch names) and the record of the
last guard table in `MOXI_TURNS_GUARDS_SEEN`, which the extension reads before any
settings file. The MCP servers other modules add to a launch go into one variable,
`MOXI_TURNS_PI_MCP`, set only when one goes in: compact JSON with sorted keys,
`{"<name>": {"url": "<url>", "token_env": "<VARIABLE>"}}`, `token_env` null for a server
with no token. It names the token's variable, never its value, and nothing is written to
Pi's `mcp.json`. The extension registers each server with Pi as it loads, as a `direct`
server, so its tools reach the model like Pi's own whether or not the launch's tool list
names `codemode`, with the header `Authorization: Bearer ${VARIABLE}`, which Pi expands
itself. A server whose variable isn't in Pi's environment, whose entry is malformed, or
whose registration Pi refuses is left out with one notice; a server of the same name in
Pi's `mcp.json` takes precedence over it. Pi has no permission system, so a module's Pi
tool rules are left out with a note while the rest of its contribution goes in. A Pi
launch writes nothing either. `moxi_turns.mcp_server_names(harness, cwd=..., env=...)`
answers which MCP server names a launch of that harness registers through these
additions, each with the module that adds it, asking each module as `moxi doctor` does,
and each module that adds to launches under its own name, whatever the environment: a
launch keeps a server of that name to that module, so the name is its own even from a
shell where the module renders no server, or for a module that adds none.

`moxi install turns` also places turns' Pi extension where Pi is installed (`pi` on
PATH): one folder, `extensions/moxi-turns` in Pi's agent folder (`PI_CODING_AGENT_DIR`,
else `~/.pi/agent`, read as Pi reads it: a `file://` URL as its path, and on Windows a
Git Bash or WSL drive path such as `/c/x` or `/mnt/c/x` as that drive's), holding
`index.ts`, the package's extension, and
`moxi-turns-pi.json`, which names the endpoint command, the record of the last guard
table and Pi's hook-results folder. Pi loads it in every run, a hand-typed one too, so
turns' guards hold there. A launch's `-e` copy and this one in one process are harmless:
the second does nothing. Without Pi the setup skips this step with one line and makes no
Pi folder; run `moxi install turns` again once Pi is installed. `moxi uninstall turns`
takes the two files out, then the folder when it is empty, and leaves every other
extension. `moxi doctor turns` reads the `Pi placed extension` row `off` while Pi isn't
installed, and where it is names an extension that is missing or differs from the
package's, or settings that name no endpoint command it can start, with
`moxi install turns` as the fix. A Pi run started with `--no-extensions` loads no
extension from the folder and is unguarded unless a launch's `-e` names it.

## Typed commands in Claude Code

Installed modules can add slash commands to Claude Code's terminal. A command shows
its answer in the terminal and can give the model separate context.
Typing the command starts no turn. A command that cannot answer ends in one line
within 20 seconds. Claude Code must identify the origin as its terminal composer.
As with `/relaunch`, a program running as the same user can imitate this request
through the terminal or the endpoint socket.

Typed commands need turns interface 23 and Claude Code runner 0.3.26 or newer.
Run `moxi install turns` again and restart Claude Code to load the updated runner.
An older runner or endpoint leaves these commands out.

To provide a command, use your module's name in the `moxi.turns.typed_commands`
entry-point group.

```toml
[project.entry-points."moxi.turns.typed_commands"]
example = "example.commands:run"
```

Define `DESCRIPTION` and `ARGUMENT_HINT` as strings in the target module. The module
uses the standard library and the turns command types. Its handler takes a
`moxi_turns.typed_commands.Call`, with `args` as the raw argument string and
`session_id`, `pid`, `started_at`, `cwd` and `env` for the session. Return a
`moxi_turns.typed_commands.Result(text, context)` with the text to display and a tuple
of model notes. The endpoint runs the handler on its own thread, which can finish
after the terminal's wait ends. The endpoint logs duplicate names and the runner
logs names Claude Code refuses.

## The guards

A guard refuses an agent's tool call before it runs, and the agent reads why. Turns ships
seven. Four have switches. A new install turns on the removal guard without asking, even
when nobody is at the keyboard. The kill guard, no-nested-agents guard and question mode
start off. Updates keep your choices. Two more guards run only in a session whose
launch stamps their limit. The seventh, the own-pane-keys guard, runs in every session
with no setting, and one setting turns it off. The install list shows the guard settings and which harnesses
have turns' hooks. To turn the removal guard off, run
`moxi config set turns guards.removal false`.

- **The removal guard** (`turns.removal`, switch `guards.removal`): refuses a Claude Code
  shell command that Claude Code's own dangerous-removal check would stop for your
  approval even in bypass mode, where an unattended agent would sit blocked. Its one
  rule is coarse and reads text: an `rm` or `rmdir` beside a `cd` and a `*`, where Claude
  Code can't tell which directory the `*` means. It skips the body of a quoted heredoc
  (`<<'EOF'`) fed to `cat`, `tee`, `python3 -` or `node -`, so file content can go there.
  Claude Code's other removal stops (your working directory or a directory above it, a
  path it can't read, a shell's `-c` script) can be refused by a guard of your own at the
  ask step, below. The same rule covers Codex's shell call (`Bash`), OpenCode's
  (`bash` on OpenCode 1, `shell` on OpenCode 2) and Pi's (`bash` and `powershell`). None
  of them has an approval stop, so there the reason says why the command is still
  refused: with nobody watching, a `*` after a change of folder can delete files in
  a folder nobody checked. It also refuses some very long commands: a command over
  65,536 characters whose text mentions a directory change, a removal and a `*` is
  refused without its heredoc bodies being cut out, because at that length it can't
  tell file content from commands; write the file content with your file-writing
  tool instead of the shell, or split the command into shorter ones. The guard judges
  commands of up to a few million characters in time.
- **The kill guard** (`turns.kill`, switch `kill_guard.enabled`): reads shell commands
  before they run and refuses one that would end the session manager, the login, this or
  another session, or a process this session did not start. It covers Claude Code's
  `Bash`, `PowerShell` and `Monitor` command, Codex's `Bash`, OpenCode's `bash` and
  `shell`, and Pi's `bash` and `powershell`, for main agents and subagents. Literal pids,
  process groups, `pkill`, `killall`, `pgrep`, `pidof` and the Windows process-name forms
  are resolved against one frozen process view. A process in this session's tree, or one
  carrying its inherited session marker, is its own. A target known only when the command
  runs is refused, apart from an unreassigned `$!`; a process whose environment cannot
  be read passes unless it is protected. Stops through systemd, launchd, tmux and screen
  are refused only when they reach the login or another agent's session. The guard fails
  closed after its command-word filter: if its judge or a stop lookup breaks or exceeds
  two seconds, the matched call is refused. If no guard table loads, it has no stand-in
  and does not run.
- **The no-nested-agents guard** (`turns.no-nested-agents`, switch
  `guards.no_nested_agents`): refuses a subagent's call to start a subagent of its own
  (Claude Code's `Agent` and `Task`; Codex's `collaborationspawn_agent`, the name Codex
  0.153.0's hook gives a spawn, and `spawn_agent`; OpenCode's `task`, `subagent` on OpenCode 2, from a child
  session), and tells it to report to its parent instead. Pi has no subagents, so it
  names no Pi call.
- **Question mode** (`turns.question-mode`, switch `guards.question_mode`): lets Claude
  Code's and GitHub Copilot CLI's `AskUserQuestion` run only in a turn where you typed
  something that mentions a question, and never from a subagent. On Copilot that is what you
  type on the Sessions page. A prompt that asks to go through open questions
  gets a one-line reminder of this. Until the session's endpoint has sent its guards,
  Claude Code's runner can't tell whether question mode is on, so it refuses every
  `AskUserQuestion` call and tells the agent to ask in prose.

- **The tool-list guard** (`turns.tool-list`, no switch): on only in a session whose
  launch stamped a tool list in `MOXI_TURNS_TOOLS`, such as a launcher preset with
  `tool_limit`. A tool list is written once, in one form: `read`, `search`, `edit`,
  `command:<words>` and, where the harness has a script tool, `codemode`. turns keeps the
  map from each entry to each harness's calls (`moxi_turns.tool_map`): on Claude Code
  `read` admits `Read`, `search` `Grep` and `Glob`, `edit` `Write`, `Edit` and
  `NotebookEdit` inside the session's starting folder, and every list `TodoWrite`. On Pi
  `read` admits `read`, `search` `grep`, `find` and `ls`, `edit` `write` and `edit` inside
  the starting folder (each path read as Pi reads it, by the core's `moxi.paths.pi_path`:
  one leading `@` dropped, a `file://` URL as Node reads it, `~` as Pi's home; a path it
  can't place is refused), and every list `tool_search`. Only a list that
  names `codemode` admits Pi's `codemode`. Its script reaches only the tools the list
  admits, since each call it makes is judged as its own call, but a list that names
  `codemode` also lets its scripts call `models.classify()` and `models.generateImages()`,
  model calls that no guard sees and no list can refuse. A list that names `codemode` is
  refused on a harness with no such tool. Pi's `read` and `search` reach no shell: its
  `bash` is admitted only by a command entry, and its `powershell` by none. A shell call is
  admitted only when it reads whole as a plain pipeline (no redirection, substitution,
  chaining, comment or background outside quotes, only `|`) whose every command an entry
  admits: `read` admits `cat`, `head`, `tail`, `wc` and `cut`, `search` admits `grep` and
  `ls`, and `command:<words>` a command starting with those words, matched with quotes
  taken off. Text the shell reads as literal is never refused for its characters: one
  quoting rule, the same for every listed command, admits single-quoted text holding
  anything but `'`, and double-quoted text with each backslash, dollar sign, backtick and
  double quote backslash-escaped, so `moxi launcher child NAME "what did I buy (and
  when)?"` runs. Outside quotes `; & < > ( ) { } $` and backtick, backslash and `!` are
  refused as before, and every character must print, quoted or not. Quoting never gets a
  command past a parent refusal (below): `"moxi" memory search` is refused like `moxi
  memory search`. Every other call is refused with `not in this session's tool list:
  <tool>`. A listed `moxi turns report` command also admits one text argument, quoted by
  that rule (double quotes carry apostrophes), and its finding words: `--finding`,
  `--done`, and `--topic` or `--topics` with a quoted argument or a plain name. A quoted
  argument may not start with a dash, unless a space follows it or it is a negative
  number, so a quoted `--file` or a prefix of it is refused like a plain one. No command
  may follow it. A listed session's shell call never runs in the background or with a
  timeout of its own (`run_in_background`, `timeout`), which keeps its run limit
  enforceable. Claude Code exposes this shell call as Bash, including Git Bash on
  Windows; a Windows host with no Bash refuses command entries at launch. A refused shell
  call names every cause it hit, in order, each with the form that would pass:
  `run_in_background` set, `timeout` set, characters (a refused character outside quotes
  or unescaped in double quotes, an unclosed quote, a tab or control character), form (a
  comment, `||`, an assignment, an empty command) and each command no entry admits. Then
  it names every admitted shell form, or says that there are none. A refused call with no
  cause the guard can name gets the whole plain-pipeline rule instead. The report
  command's refusal is headed by the `run_in_background` or `timeout` it hit, then gives
  the report's form. It fails closed: a broken
  judge refuses, and a stamped session whose guard table lacks it refuses every call.
  Codex's column is written but not yet live, so a tool list on Codex is refused at
  launch.

- **Parent refusals**, part of the tool-list guard: a launch may stamp
  `MOXI_TURNS_REFUSE` with the calls it reserves for its children
  (`moxi_turns.refuse_stamp`), as the launcher does for a child preset's `parent_refuse`.
  Each entry is `command:<words>`, which refuses a shell call when any command in it,
  chained, piped or nested as turns' shell reader splits it, starts with those words (a
  command name may be a path or end in `.exe`; turns unwraps `uv run`, `uvx`, `python
  -m` and `xargs`, and skips option words between the named words), or
  `tool:<name>`, which refuses a harness tool of exactly that name. The refusal reads
  ``<entry> is refused while child <name> is on: ask it with `moxi launcher child <name>
  "<what>"` ``. The refusals are checked first, with or without a tool list, on the
  session's main loop and its agents alike; every fork agent turns starts is a child and
  keeps the calls its parent reserves for it, whether or not the fork has its own tool
  list. `eval` and arbitrary command wrappers are only matched when the shell reader can
  see the wrapped command, so refusal against those is best-effort. A refusal stamp that
  does not read refuses every call. The stamp is a session stamp, so a launch scrubs it
  from what it inherits and a child launched from the parent never carries it. Parent
  refusals run on Claude Code and Pi only, the harnesses with a live `tool_map` column;
  Codex and the plain harnesses (Grok Build, Muse Code, Antigravity, OpenCode) are not
  judged, and the launcher refuses `parent_refuse` on them `not-yet`.
  `moxi_turns.refused_command(env, words)` answers a module that is about to tell a
  session to run a command: the name of the child whose `command:<words>` entry in the
  session's stamp starts the command's words (`command:moxi memory` covers `moxi memory
  search`), or None when no entry does, the session has no stamp, or its stamp does not
  read. It reads the words by the guard's own rules (a first word by its executable
  name, so `command:moxi.exe memory` or a full path to `moxi` covers `moxi memory
  search`; known launchers and option words as above), so it answers refused exactly
  when the guard would refuse that command run plainly.

- **The run-limit guard** (`turns.run-limit`, no switch): on only in a Claude Code or Pi
  session whose launch stamped `MOXI_TURNS_RUN_LIMIT`, such as a child preset with
  `run_limit_s` or `run_limit_calls`. Seconds run from the turn's start; a call counts
  only after every guard admits it. At either bound every later call is refused with
  `run limit reached (<calls> calls, <seconds> s): finish now`. A new turn starts both
  again, and a prompt the person typed, steered into a reporting child, can start the
  seconds again within its turn ("A child's report", below); the calls stay counted. A
  reporting child's listed `moxi turns report` shell command remains available
  after the bound. In a session whose environment has no `MOXI_TURNS_RUN_LIMIT` at all the
  guard lets every call through and counts, marks and warns nothing, also when it is on
  `guards.run`; a launch turns it on, so `moxi doctor` offers no command that does. The
  guard fails closed when its stamp is there and doesn't read (set but empty, blank or
  broken), or when the turn start cannot be read.
  Before the bound it warns once a turn, and again for the seconds each time they start
  again: the call that crosses `run_limit.warn_percent`
  (default 80; 0 is no warning) of either bound runs with one added line,
  `run_limit.warning_text`. Its default names the bounds and says to finish the smallest
  safe unit, commit it, write the hand-off and stop: to the launch's hand-off file and
  its first line (`state: left`, `state: blocked: <why>` or `state: done`) when the stamp
  names one, else into the report. On Pi a `codemode` call and each call its script
  makes count one each; when a script's call is the one that crosses the warning, the
  line goes to that call's result, which the script reads, and once to the `codemode`
  call's own result, which the model reads. A refusal at the bound, or a fail-closed one (a stamp
  or turn start that can't be read, or a guard that didn't load once the table came),
  marks the session under turns' state (`run-limit/<harness>/`), which
  `turns.run_limit_reached(harness, session_id)` reads: True, False, or None when it
  can't tell. `turns.run_limit_covers(
  harness)` says which harnesses the guard judges; Claude Code alone today.

- **The own-pane-keys guard** (`turns.own-pane-keys`, no switch): on in every session
  with no setting. Keys an agent sends to the pane its own session runs in read as typed
  by the person at that terminal. The guard reads shell commands before they run and
  refuses one that sends keys or text to the session's own pane: tmux's `send-keys`
  (`send`) and `paste-buffer` (`pasteb`), under any prefix tmux takes for them and in any
  command of a `\;` sequence, and WezTerm's `wezterm cli send-text`. The agent reads the
  reason. It covers Claude Code's `Bash`, `PowerShell` and `Monitor` command and Pi's
  `bash` and `powershell`, for main agents and subagents, and reads substitutions and
  text handed to another shell as the kill guard does. It names no Codex and no OpenCode
  call, because it is on with no setting: a shell guard that is on brings the plain-shell
  check, below, to every Codex Moxi started, and has turns refuse an OpenCode launch
  where its OpenCode plugin is not in place. It does not run in a Claude Code cloud
  session.

  The session's own pane is the one its environment names: `TMUX_PANE` on the server
  `TMUX` names, and `WEZTERM_PANE`. For tmux the guard asks tmux itself which pane the
  command's `-t` reaches, on the server the command names (`-L`, `-S`) or the session's
  own, so a session's name, `{last}` or no `-t` at all (tmux then takes the active pane
  of the session's current window) is read as tmux would read it when the command runs.
  For WezTerm it compares `--pane-id`, or `WEZTERM_PANE` when the command gives none. A
  command aimed at another pane runs, and so does one whose target tmux does not find. A
  target fed at run time (a variable, a substitution) can't be checked and is refused,
  and so is a command whose tmux lookup does not finish within 1.5 seconds. A session
  that is in no tmux pane, or no WezTerm pane, has no own pane of that kind, and every
  command of that kind runs. If the judge itself breaks or takes over two seconds, the
  call runs with a line saying so.

  To turn it off, run `moxi config set turns guards.own_pane_keys_allowed true`. A
  session reads the setting when it starts, so one that is already running keeps the
  guard until it ends. `moxi doctor turns` shows the guard on its `guards` row, or as
  off with the command that sets the setting back.

  **What it cannot catch.** A script file that makes the call (the guard reads the
  command, never a file the command runs), and a tmux command that tmux itself runs
  later (`run-shell`, `if-shell`, a key binding). Another multiplexer or another way to
  type: GNU screen, kitty, `xdotool`, a script for the system's accessibility service.
  Another agent typing into this session's pane: the guard knows only the pane of the
  session that runs the command. A program that talks to the session endpoint's socket
  as the same user, as any program running under your account can.

  **What faking the person's ask gains.** Where a session lets the person ask for its
  relaunch by typing at its terminal, an agent that gets keys into its own pane past the
  guard can fake that ask. What is gained by faking it is only this: a relaunch that has
  its handoff does not wait for a person at the terminal. No command, flag or file of
  Moxi makes the ask, and this guard refuses typing it directly; the ways above stay
  open, and that limit is accepted.

- **The plain-shell check** (`turns.plain-shell`, no switch of its own): on Codex only, in
  a Codex Moxi started (every launch, queued run and resume of the launcher, and a Codex a
  launched session starts). It is there while a guard that covers shell commands is on (a
  call-step guard naming `Bash`, or `execute` over ACP, turns' or another module's), and
  whenever turns can't tell: its config doesn't read, a guard, a module's guards or a
  custom file didn't load, or a match doesn't compile, or a switch or `sessions` function
  can't be read. It refuses a call that opens a plain shell, one that would read what is
  typed: `sh`, `bash`, `zsh`, `dash`, `ksh`, `mksh`, `ash`, `fish`, `csh`, `tcsh`, `pwsh`,
  `powershell`, `cmd` or `$SHELL` given nothing to run (no script, `-c`, `-Command`,
  `-File`, `/c`, or flag that prints and ends) and no input of its own (a pipe, a file, a
  here-string or a heredoc); `su` with no `-c`; `sudo` or `doas` with `-i` or `-s` and no
  command; `wsl` with only where it opens; and `cmd /k` or PowerShell's `-NoExit`. It
  reads the whole command, behind assignments and wrappers, and three levels into script
  arguments; on Windows it reads Codex's text as PowerShell. The agent reads `Refused before
  it ran (turns plain-shell check)` and to run each command directly; a program that needs
  a terminal, such as `python3` or a debugger, still opens in one. A check that breaks lets
  the call run with one line. In a Codex started by hand it says nothing, so there the
  removal guard doesn't see what is typed into an open shell. The launcher's wake guard
  (`launcher.wake`) names `Bash` and is on by default where moxi-cache loads, so there the
  check stays with every guard of turns' own off; `moxi config set launcher
  wake_guard.enabled false` turns that guard off too.

Which calls a guard judges on Claude Code: every agent's, a fork's that turns started
among them. Only the runner's own calls skip the guards, and a call counts as the runner's
only when it comes from turns' plugin and carries no agent id. The runner holds a fork's
agent id from the fork's start until the fork's own turn ends for its open round; a
`/clear`, a compaction or a resume lets go of nothing. A round that runs past its bound
reads lost at once, but the fork may still be running, so its id stays held until that
turn ends, and a `fork_continue` for it is refused meanwhile. While the runner holds the
id, that fork's calls get no after-tool ask. A call from an agent id the runner does not
hold is judged and asked after as any agent's.

Other modules ship guards too (sessions' `sessions.transcript-read`, usage's
`usage.ceiling`), and a guard can also be a file of your own. `guards.run` lists the
guards that run beyond the switches: guard ids or paths to guard files. A module's guard
can also name the sessions it runs in, by a function of the session's environment that
turns asks once, when the session starts; it then runs in those sessions with no switch
and no entry on `guards.run`. `moxi doctor turns` asks that function in its own
environment, so a guard on only in certain sessions reads off there. A guard may also
say `cloud_carried = False` (a bool on `Guard`, True by default): it then stays out of a
Claude Code cloud session altogether, as the cloud section below says.

A module's switch is read from its announcement and its settings alone, without importing
the module's API. So a module whose API doesn't import keeps a guard on while its switch
is on: the guard judges as always when its judge imports, and otherwise breaks by its own
`on_error`. A refusal for a judge that doesn't import names the guard, says why, and says
how to go on: repair or reinstall the module, or the command that turns the guard off.
`moxi doctor` names the module whose API doesn't import. An absent module, one whose
announcement doesn't import and one with no settings read their guards' switches as off,
with the reason in `moxi doctor turns`.

A judge that can't check a call raises; None means it looked and lets the call run. With
`on_error = "allow"` the call still runs on your machine, and the agent reads a line that
says it ran unchecked. A judge that answers None when something it needs is missing hides
that, and in a cloud session (below) its None lets the call run with nobody asked.

A module's guard file may name guards in `LOG_ONLY_BREAKS`, a tuple of their names beside
`GUARDS`, for faults the agent can do nothing about. For a guard named there the agent
reads no line when its check fails, on any harness and in a cloud session: the call runs,
and the reason is in turns' log and in `moxi doctor turns`. `on_error = "deny"` still
refuses, a cloud session still gets no allow from turns for that call, and a guard of
your own file always keeps its line. The breaks Claude Code's runner and Pi's extension
find themselves (a trip to the endpoint that fails or runs late, a `match` that doesn't
compile in the harness's own engine) never reach turns' endpoint, so for such a guard
their reason goes to the harness's own log: Claude Code's debug log, Pi's standard error.

A module's guard file may also hold `LOADS_FIRST`, a dict from a guard's name to a
function, `"package.module:function"`, that takes the call and imports what the judge
imports as it judges. The check that runs in a process of its own for each call runs it
before the judge's time starts. Such a check waits for the imports until shortly before its
answer is due and then asks every guard the call needs: one whose modules are still loading
breaks at its own bound and its `on_error` decides, and the others judge the call.

A guard's judge that needs to know where a call writes reads it with
`touched_files(call)`: one `TouchedFile(path, kind, text)` per file the call touches, in
its order. Claude Code's `Write`, `Edit` and `NotebookEdit` and OpenCode's `write` and
`edit` give one `write` entry, its path from OpenCode 1's `filePath` or OpenCode 2's
`path`; Claude Code's `MultiEdit` gives one from its `file_path` and each of its `edits`'
`new_string`, joined by a newline; Copilot's `Write` and `Edit` give one from `path` and
`file_text` or `new_str`, and Muse's `write_file` and `edit_file` one from `path` and
`content` or `replace`; Pi's `write`
gives one from its `path` and `content`, and Pi's `edit` one from its `path` and each of
its `edits`' `newText`, joined by a newline; a Codex `apply_patch` gives one per section, `add`, `update` or `delete`,
and an update with `*** Move to:` gives `moved-from` and `moved-to`. The path is as the
call names it, not joined with its working directory, and any other call gives none.

A judge that needs to know what a shell command does can call
`read_only_command(name, args)`. It says whether the command only reads the paths it
names. Check shell redirects separately. This reader leaves the session tool list's
short list of allowed commands in place.

`connected_tool(call)` gives the MCP server and tool name as a pair. It returns
`None` when the call carries no identifiable server and tool.

A judge that reads a shell command reads it with `read_shell(text, dialect="sh")`
(`"powershell"` and `"cmd"` too), which gives its commands, words, redirects and
substitutions as the shell would read them and runs nothing (a word's `fields` are the
words bash splits an unquoted `${x:-default}` into), with `command_word_index`
for the word that names what a command runs (past a wrapper's options, short or long, and
in PowerShell past an assignment's `$x =`) and `shell_scripts` for the text it hands
another shell. What needs evaluating to know what runs (a variable, `eval`, `printf`'s
escapes, a script file) is not read; each guard decides that itself.

A judge that guards a folder reads the paths a shell command names with
`shell_paths(text, dialect="sh", cwd=, home=)`. Its `written` paths are the words, option
values and redirects that look like paths, as they stand, cut at the first wildcard or
substitution. Its `resolved` paths follow what the same text settles: a variable it assigns
(`X=...`, a `for` loop's words, PowerShell's `$x = ...`, cmd's `set`), the folder a literal
`cd` goes to, and a glob, kept whole as a `pattern`. Each says in `via` what settled it,
and a word that doesn't look like a path is marked `bare`. `unresolved` holds the words
whose start the text doesn't settle. `path.near(root)` gives the path at or under `root`,
or the folder above it, that a path or pattern can name. It compares text alone, so a glob
that can match a protected folder meets it whether or not a file is there.
`glob_links(paths, untouched=)` then looks on the disk for matches a symbolic link carries
elsewhere, opens nothing under the folders in `untouched`, and lists at most 64 folders in
about a tenth of a second.

Resolving has limits: 64 KiB of text, 10,000 characters of path work and 16 values for one
variable. A path is charged its length, a folder a `cd` joins stays within 4,096 characters,
and a settled path is charged that length again for the realpath a guard takes of it. Past
a limit the paths as written are still all there, and `truncated` is true. Nothing is run,
so these get past it: a variable set outside the text, a command's output, `${x%y}`, arrays,
brace expansion, `eval`, a script file, and a link made in the same command. In PowerShell a
variable in single quotes is put in too, since the reader doesn't tell those quotes apart
there. In `sh` a wildcard in double quotes or after a backslash is read as a glob, so
`git add "*"` is refused where the shell expands nothing. In `sh` a wildcard matches no
leading dot, so `~/*/x` doesn't reach `~/.config/x`; in PowerShell and cmd it does.

The shell reader reads nesting only as deep as its Python process can nest readers. Text
past that depth reads as no commands with an `unclosed` mark. A guard that allows a call
when it cannot read the call therefore lets such a command through.

A guard runs at the call step, before a tool call runs, unless it says `step = "ask"`:
then it runs when Claude Code is about to ask you to approve a call, and it can refuse
that ask (Claude Code denies the call and the agent reads why) but never approve one.
Only Claude Code has an ask step.

Each time a Claude Code session's endpoint hands its runner the guard table, and each time
a Codex host loads its guards, it records what is configured on in `guards-seen.json` under
turns' state directory: whether the removal guard is on, whether the no-nested-agents guard
is, and whether a guard that is on runs at the ask step. It records what you turned on, not
what loaded: a guard that is on but didn't load still counts as on, and when turns' own
guards don't load, their switches in turns' config say which are on. Where it can't tell
(the guard's switch doesn't read, a guard that is on didn't load so its step is unknown,
or the guard loader itself failed), the record keeps its last value, on when there is none;
only turning a guard off writes it off. Nothing is written while turns' config doesn't read, so the record before it
stands. The record holds no guard's text. A launch names its path to the runner in
`MOXI_TURNS_GUARDS_SEEN`; a user-scope install finds it through `guards_seen` in the
plugin's `endpoint.json`, which `moxi install turns` writes.

A guard of three, removal, no-nested-agents and any guard at the ask step, that is on but
can't check a call never lets it through: a judge of theirs that doesn't import refuses the
calls it covers, whatever its `on_error`.

A Codex session under turns' host is judged by the host. When removal or no-nested-agents
is on but didn't load, or turns' config doesn't read (the record then says what is on),
the host refuses what that guard covers without it, with a reason that says the guard
table or the guard didn't load and what to do. The host's hook covers those calls even
when nothing loaded. A host with no window, where nobody watches, refuses a call those
guards cover when a judge doesn't answer in time, or when the host itself can't answer;
a host with a window follows each guard's `on_error`, as before.

Until the endpoint has sent a session its first table, Claude Code's runner can't ask any
guard, so it refuses at once what those guards could have refused, and says the guard table
didn't load and what to do:

- a subagent's `Agent` or `Task` call, when the record says the no-nested-agents guard was on;
- a shell command with an `rm` or `rmdir` word (the removal guard's pre-filter), when the
  record says the removal guard was on;
- a permission prompt in a bypass session (other than entering or leaving plan mode), when
  the record says an ask-step guard was on: nobody is there to answer it.

With no usable record (none yet, or one it can't read) it refuses all three. Question
mode's refusal of `AskUserQuestion` before a table holds whatever the record says. A table
the endpoint made while turns' config didn't read counts as none for these three, until a
table made from a config that reads comes. Once such a table has come, even an empty one,
the table decides, except where a guard that is on didn't load: the runner then refuses
what that guard covers by the same rules and reasons.

A Claude Code run nobody attends (`claude -p`, a scheduled job, an Agent SDK run: Claude
Code says the session isn't interactive) runs the full endpoint too, started with
`--headless`: its listeners hear the session, a caller finds it as any other, its Stop is
asked, and a reporting child's check runs there. Its `Session.window` is False (None with
a runner that doesn't pass `isInteractive` on), and `Session.guards` names its table as in
any Claude Code session. In a `claude -p` run the start context
comes too late to reach the agent, so a reporting child's duty line goes with its first
prompt. With nobody watching, question mode is left out, and the removal,
no-nested-agents and ask-step guards refuse a call when they can't check it in time. Such a run's first call often comes at once, so a call the rules
above would refuse waits up to 2 s for the endpoint's table before it is refused. A guard
turned on during the run reaches the next run. An Agent SDK run is guarded only where its
Claude Code loads user-scope plugins with hooks modules: an SDK that bundles an older
Claude Code (2.1.211 doesn't) loads none, unless the caller points its `cli_path` at a
newer one.

A run of turns' Claude host (`moxi-turns-claude-host`, a headless session comms runs) is
the one exception: the host serves the session's endpoint itself, and each run's
environment names the host's pid (`MOXI_TURNS_CLAUDE_HOST`). The `--headless` endpoint the
runner spawns in a run whose Claude Code is that host's child serves the guards alone: no
caller finds it, and it raises no listener event, holds no Stop and keeps no report duty.
The host's session reads `Session.window` False and `Session.guards` None, since each of
its runs loads a table of its own there.

Text handed to that host — a delivery, a steer, or one carried to the next run — reaches
Claude Code as plain text, whoever sent it. Each message the host writes carries a field
that tells Claude Code the text was not typed, so it runs no command or skill and
attaches no file named in the text; and a text that starts with `/` (after white space
or a byte order mark) is written after a line of the host's own, which on its own keeps
such a text plain if that field is ever dropped — in that case files named in a text
would be attached again until the host is fixed, while a leading `/` stays plain. The
text itself is not changed, and the endpoint keeps it as sent. On a session with no
window this includes text sent through turns' interface, or its `/api/send`, `/api/next`
and `/api/interrupt`: it runs no command or skill and attaches no file there, though the
agent can still use a skill or read a file the text names. Text sent from comms' page
reaches such a session inside comms' own frame, so a slash in it runs no command there
either, and a file named in it isn't attached. No page sends text straight to such a
session. At each turn's end the
host checks Claude Code's transcript for the mark the field leaves: a row without it
warns once a session, in the host's log and the session's trouble line, and
`moxi doctor turns` shows the last version that left the mark, or `not seen yet` when
none has.

`moxi-turns-ping --guards-only --harness codex` (or `opencode`, or `grok`) judges one
tool call with no host, for a Codex, OpenCode or Grok run nobody watches. It reads the hook's call on stdin
(Codex's `PreToolUse` fields: `tool_name`, `tool_input`, `agent_id` for a subagent,
`session_id`, `cwd`), loads the guards that are on in its own process, unwatched as above,
and prints the answer: for Codex its `PreToolUse` refusal, or the guards' lines as context,
or nothing when the call runs; for OpenCode one line, `{"deny": reason}` or `{}`. A guard
that is on but didn't load, or a config that doesn't read, refuses by the stand-ins and
the record, as the Codex host does. It answers within `--wait-s` seconds (8 by default):
a call one of those guards covers that it couldn't judge by then is refused, and any
other runs. It writes the record when what is on changed.

`moxi install turns` places that ping as a hook in your own Codex config, so every Codex
run on the machine is guarded, one typed by hand and `codex exec` included. It does this
only when Codex is installed (`codex` on PATH, or the program `codex.program` names);
without it the setup skips this step with one line, makes no Codex folder, and `moxi
doctor turns` reads the row `off`, "not installed", and names no guard running on Codex.
Run `moxi install turns` again once Codex is installed. A hook left from before while
Codex is gone also reads `off`, and `moxi uninstall turns` takes it out either way. It writes one `PreToolUse` group into
`CODEX_HOME` (else `~/.codex`): into `hooks.json`, or into `config.toml`'s `[hooks]`
table when your hooks are there, after your own groups. The hook's command is written
for the shell Codex runs hooks through: PowerShell on Windows, and your account's login
shell on Linux and macOS (bash, zsh or sh, or PowerShell). A word that shell can't carry
intact, such as a `%` under cmd or a `"` under PowerShell, makes `moxi install turns`
refuse to write the hook and name the word. Codex
runs a user hook only while `config.toml` holds its trust entry, so turns writes that
too, and leaves the rest of the file as it is. Its matcher names the Codex patterns of
every available guard, on or off: each shell command and subagent spawn, and each tool a
guard of your own names, starts one short judge process, about 0.2 s on Linux and more
on Windows. A guard you turn on reaches a running session at its next such call; a guard
file added later, after the next `moxi install turns`. Your own hooks keep their trust
through install, rewrite and `moxi uninstall turns`, which takes the hook and its trust
out. In a session under turns' Codex host, the host judges the tools its launch routes to
it and this hook the rest, so each call is judged once. Codex skips a hook it doesn't
trust without a word, so `moxi doctor turns` asks Codex on every run whether it trusts
turns' hook; when Codex can't be asked it reads the files and warns. A Codex hook that
can't start lets the call run: Codex decides that, and turns can't change it. So `moxi
doctor turns` runs the hook's command through that shell on every run (the "Codex hook
runs" row), and `moxi install turns` runs it after writing the hook and exits 1 when the
ping doesn't answer; the hook stays written. The doctor reaches Codex's app-server
through the same Unix-socket link on Linux, macOS and Windows. The "Codex hook runs"
row also runs the hook's command there. The row fails when the ping the hook names is
gone, as after the environment that wrote it moved. If you turn turns' hook off in Codex's
hook review, `moxi install turns` turns it back on; it leaves your own hooks' settings as
they are. Code mode's `wait` reaches no hook. Another module asks about any hook of yours
with `moxi_turns.codex_hook_trust(file, event, group)`, which reads Codex's files and
starts nothing.

Text a Codex agent types into a program that is already running reaches no guard: Codex
calls no hook for it. A Codex Moxi started keeps its live terminal, and with a
shell-command guard on, the plain-shell check refuses a call that opens a plain shell
("The guards", above).

- **What no guard sees.** Text typed into a program that was allowed to open (Python, vim, a
  debugger, `ssh`, `tmux`, `screen`, `script`) is judged by nothing, and a shell opened from
  inside one runs whatever is typed. In full-access mode Codex asks nothing either.
- **Under turns' Codex host and the ACP Codex host** turns sets nothing of
  `features.unified_exec_tty` and asks Codex nothing about it: what your config, the
  launch's options or `CODEX_CONFIG` say goes through as given, and a `false` there turns
  terminal shells off.
- **In runs you start by hand** the plain-shell check says nothing, so the removal guard
  doesn't see what is typed into an open shell there. turns writes nothing of Codex's
  features in your Codex config.
- **A line on turns' record.** `codex-terminal-shells.json` in turns' state folder names
  each Codex config file that may hold turns' line, `unified_exec_tty = false` under
  `[features]`. `moxi install turns` takes that line out of every file on the record,
  whatever the guards, with the `[features]` table when turns made it and nothing else is
  in it, and says so naming the file; every other setting and comment stays. Until then a Codex that reads that config has terminal shells
  off. A line with no record, or one you changed to `true`, is yours and stays. If you took
  turns' line out and wrote the same `false` yourself before the next install, the install
  takes it out too: its line names the file, so you can put it back. A file on the record
  that isn't valid TOML is left as it is and keeps its record, and the install fails
  naming it (with Codex no longer installed, it doesn't fail). `moxi uninstall turns`
  takes the line out too. The doctor's "Codex terminal shells" row warns while the line is
  still in a file on the record, naming the file, and asks Codex nothing.
- **After `moxi uninstall turns --skip-teardown`** the line stays. To take it out by hand,
  delete `unified_exec_tty = false` under `[features]` in each file
  `codex-terminal-shells.json` names (the `[features]` line too when nothing else is under
  it), then that record.

What the run check can't see. turns finds Codex's hook shell by Codex 0.170's own rule;
a later Codex that picks the shell another way gets a command the check runs under the
shell turns names, not the one Codex then uses. The check runs the hook in your Codex
config only. The commands turns' Codex host passes for its own session are written by
the same code, and its tests run that code's form for every shell kind.

turns ships an OpenCode plugin, `opencode-plugin/moxi-turns-guards.js` in the package,
that runs that ping on each OpenCode tool call before it runs and throws its refusal, so
the call doesn't run, the model reads why and the run goes on. It names a call from a
child session (a subagent's) by that session's id, so no-nested-agents can tell; a
session whose parent can't be read counts as a child. It acts on the ping's first answer
line without waiting for the ping to finish writing the record. When the ping doesn't
answer within 10 s, exits without an answer or can't start, the plugin
refuses a shell command with an `rm` word and a subagent's `task` or `subagent` call by the record of
the last table, as the Claude Code runner does before its table, and lets every other call
run. It reads the ping's command and the record's path from `moxi-turns-guards.json`
beside it (`moxi_turns.opencode_plugin.write_settings`). Before throwing either refusal,
it writes one JSON line under `STATE/turns/hook-results/opencode`, in a file named for
that session. The line carries the session and call ids, tool, refusal text and its full
byte count; text is cut at 8,000 characters. A session file rolls at 128 KiB and keeps one
older generation. Once a day, in the background, the plugin keeps the harness folder
under 64 MiB by removing the least recently written sessions first. The settings file
also names that folder; an older one without it still refuses calls but writes no results.
The plugin uses only the runtime's own modules. It is one default export with the id
`moxi.turns.guards`, which OpenCode 1 loads through its `server` and OpenCode 2 through
its `setup`, so an OpenCode 2 run is guarded as an OpenCode 1 run is. turns' OpenCode
host starts either.

Under turns' OpenCode host. The host serves a hook server and names it in its server's
environment (`MOXI_TURNS_OPENCODE_HOST`). With that variable set, the plugin runs the
ping without `--guards-only`, with `--point pre` before each call and `--point after`
after it (OpenCode 1's `tool.execute.after`). The ping asks the host, which judges the
call by its own guard table before it runs and asks the `after-tool` rows after; the
plugin appends their text to the tool's output after a blank line, so the model reads
it. The host answers only for its own session and that session's child sessions: an
`opencode` run started inside a hosted session's shell inherits the variable, and its
calls are judged as the guards-only ping judges them. When the host doesn't answer, the
ping judges the call itself and an after call adds nothing. Without the variable the
plugin is the guards-only plugin above. OpenCode 2's `setup` registers the before hook
only.

The host's tool points are read from the placed plugin: `moxi_turns.opencode_points(env)`
gives `{"pre", "after", "reason"}`, both true only when the plugin in that environment's
plugin folder is byte for byte this turns' own and its settings name this environment's
ping. A missing copy, one from an older turns, or one another environment placed reads
false, with the reason; `moxi install turns` places it again. The host logs the read at
each server start, and `OpenCodeHarness.tool_points()` gives it for the process's own
environment.

`moxi install turns` places that plugin and its settings file in your OpenCode plugin
folder, `opencode/plugins` under `XDG_CONFIG_HOME`, else under `~/.config`
(`%USERPROFILE%\.config\opencode\plugins` on Windows), so every OpenCode run on the
machine is guarded: one typed by hand, and the `opencode serve` turns' OpenCode host
starts. It does this only when OpenCode is installed (`opencode` on PATH, else in
OpenCode's installer folder); without it the setup skips this step with one line, makes
no OpenCode folder, and `moxi doctor turns` reads the row `off`, "not installed", and
names no guard running on OpenCode. Run
`moxi install turns` again once OpenCode is installed. A plugin left from before while
OpenCode is gone also reads `off`, and `moxi uninstall turns` takes it out either way.
OpenCode's hook has no tool filter, so every tool call starts one short judge
process, about 0.2 s on Linux and more on Windows. The ping loads the guards on at each
call, so a guard you turn on reaches a running session at its next call. A run started
with `--pure` (or `OPENCODE_PURE=1`) loads no plugin and is unguarded. `moxi uninstall
turns` takes the two files out and leaves the folder and the files OpenCode writes into
its config folder (`package.json`, `node_modules` and the rest). Where OpenCode is
installed, `moxi doctor turns` names a plugin that is missing, or whose settings name a
ping that isn't there. Its plugin row passes only when a short dry run of OpenCode
reports the guard plugin active by its id `moxi.turns.guards`; a plugin OpenCode
reports failed fails the row with OpenCode's reason, and when OpenCode can't be asked
the row warns that activation is unconfirmed at best, never passes. On OpenCode 2 too,
turns' guard plugin loads and refuses covered calls.

### Grok's hook

`moxi install turns` places one hook of its own in Grok's hooks folder, `hooks` under
`GROK_HOME` (else `~/.grok`), so every Grok run on the machine is judged: one typed by
hand, a headless `grok -p`, one over ACP, and a subagent's calls. Grok runs it before each
shell command (`run_terminal_command`, `monitor`), each subagent start (`spawn_subagent`)
and each call a guard of your own names. The guards' Grok rows also name the shell and
subagent tools of the `cursor` tool set, which Grok's agent type can pick (`Shell` and
`Task`), so the hook runs before those too; a tool set that brings other names passes. It writes two files there and nothing else of
Grok's: `moxi-turns.json`, which Grok reads, and beside it `moxi-turns.sh`
(`moxi-turns.cmd` on Windows), the script it runs, which holds the ping's path and the
record's path. On Linux and macOS the hook runs `/bin/sh`, which runs the script; on
Windows it runs the `.cmd` file, written in ASCII alone so a folder name that isn't
English is found whatever the console's code page. The script asks `moxi-turns-ping
--guards-only --harness grok` about the call, and the ping's answer stands. A guard you
turn on or off in turns' config counts at the next call, with no file rewritten and no
restart; a guard added later is named from the next `moxi install turns`. Its matcher
names the Grok tools of every available guard, on or off, but a guard that names every
tool (`*`), such as usage's worker ceiling: that one is named only while it is on, since
it would make the hook start the script at every Grok call on the machine. So after you
turn the ceiling on, run `moxi install turns` once; until then the hook leaves it out, and
`moxi doctor turns` and `grok_points` name it as a guard on that the matcher lacks. It
doesn't touch Grok's borrowing of Claude Code's hooks.

**Sessions already open.** Grok reads its hook files when a session starts. A session that
was open when the hook was placed or its matcher changed isn't guarded by it until you
restart the session or press `r` in Grok's `/hooks`. A hook you switch off in `/hooks`
judges nothing, in that session and in new ones, and neither `moxi doctor turns` nor a
launch shows it.

It does this only where Grok is installed (`grok` on PATH, or in the `bin` folder under
Grok's own) or a file of turns' is there already; it makes no Grok folder, so a Grok you
haven't run yet gets the hook from the next `moxi install turns` after its first run.
Setup then runs the hook as Grok would, on a call to a made-up tool, and fails the step
when that doesn't end with 0.

**Grok asks about new folders when you run it by hand.** With the hook installed,
typing `grok` in a new folder brings up "Do you trust the contents of this directory?"
Press `n` to quit. Moxi's terminal, slot and headless launches trust new folders for
one run without saving the decision. See “Grok's guards and folder trust” in the
launcher README for saved decisions and ACP launches.

**When the ping can't run.** If the ping is missing or fails (a broken or half-removed
Moxi), the script decides by the record of the last guard table: while it says the removal
or no-nested-agents guard was on, the call is refused; otherwise the call goes on
unchecked. Grok shows only the first line, cut at about 250 characters. Either way that
line says Moxi's guards can't run and then names the one file to delete to end it,
`moxi-turns.json` in Grok's hooks folder, before anything else. The record is the last
working ping's, so a guard you have turned off since may still refuse: delete that file, or
run `moxi install turns` to check again. With no record, an unreadable one, the hook file
gone or the script gone, the call runs. A guard of your own isn't in the record, so it
doesn't hold while the ping can't run. A refusal the ping makes because turns itself is
broken (a guard on that didn't load, a config that doesn't read, the ping's 8 s wall) names
the same file first, then the reason.

Deleting that file works at the next call, in a session that is already open too, and
whether or not the ping answers: the script looks for it before it asks the ping. On
Windows, letters of a profile path that aren't English can print as question marks in that
line; the file is still `moxi-turns.json` in Grok's hooks folder.

**What doesn't run there.** Question mode, tool lists, run limits and the kill guard don't
run in Grok's terminal hook. Grok's other tool names, such as its daemon route's `Execute`,
are not judged.

**On Moxi's own screen.** turns' ACP host sets `MOXI_TURNS_GROK_HOST` in Grok's
environment, so there the hook never makes a session worse: only a guard's own refusal
stops a call, and a missing or failing ping, a judge that breaks, a guard that didn't load
and the ping's wall let it go. A `grok` typed in the shell of such a session inherits the
mark, so there a call also passes where a judge breaks, and not only while the ping is
broken. An inherited run limit, tool list or reserved-calls list belongs to the session
whose shell started that Grok, and refuses nothing in it.

**Removal.** `moxi uninstall turns` takes the hook file, then the script, then the record,
whether or not Grok is still installed. With two Moxi installs on the machine, uninstalling
either removes the one hook, script and record, and the other's `moxi install turns` puts
them back. Files placed under another `GROK_HOME` stay after an uninstall; with no record
they refuse nothing.

`moxi_turns.grok_points(env)` reads, without starting a process, whether the hook is in
place for an environment: `{"pre", "after", "reason"}`, `pre` true when both files are in
that environment's hooks folder and the ping the script runs is there, `reason` then empty
or listing the guards on whose tools the matcher lacks. `moxi doctor turns` shows two rows:
"Grok hook", which asks Grok (`grok inspect --json`, in an empty folder) whether it lists
the hook, fails when a file is missing, Grok doesn't list it, a guard on isn't named, or a
policy lets Grok run managed hooks only (which no install fixes), and warns when the files
are out of date; it can't see a hook you switched off in Grok's `/hooks`. "Grok hook runs"
runs the hook as setup does. Where an administrator allows managed hooks only, or locks
folder trust on, those settings win.

### In a Claude Code cloud session

The same guards, with the same settings, can decide in Claude Code's cloud sessions, where
a call that passes them then runs without waiting for you. A cloud setup script turns it
on: on your machine it asks `moxi_turns.cloud_guards()` which guards are on for Claude
Code and what they need there, and in the session it installs the modules, sets the
settings, writes your guard files, and ends with `moxi turns cloud-hook enable --expect -`,
which reads on stdin the *expectations*, a digest of each of those.

A guard with `cloud_carried = False` is carried nowhere: `cloud_guards()` leaves it out
of the guards, the modules (a module another carried guard needs stays), the settings
and the expectations, so the script names it nowhere and installs no module for it
alone. Inside the session it does not run and is not counted against the expectations,
even where its module is installed there: the check holds it out once it runs under the
session's expectations, and the seal still holds.

`enable` places a hook in Claude Code's user `settings.json` at two points, `PreToolUse`
and `PermissionRequest`, beside any hooks of yours. It then loads the guards and compares
them with the expectations. Only when everything matches does it write them to turns'
state folder as the **seal** (`cloud-seal.json`); else it says what differs and exits 1.
It needs a POSIX shell, so on Windows it is refused. `moxi turns cloud-hook disable` takes
the hook and the seal out, and so does `moxi uninstall turns`. Before each write, the
settings file as it was is kept in turns' state folder (`claude-settings`, the last five).

The hook runs `moxi-turns-ping --guards-only --harness claude`, which judges the call in a
process of its own and answers:

- **Refused**, when a guard refuses it, sealed or not, also when another guard then runs
  past the check's time. The agent reads why.
- **Allowed**, only when `CLAUDE_CODE_REMOTE` is `true`, the seal still matches the guards,
  settings and files loaded for this call, and every guard that covers the call judged it
  and let it through.
- **No answer** in every other case, and Claude Code asks or decides as it does without
  the hook: a guard broke or ran out of time, a setting or a guard file changed, turns'
  config doesn't read, or a guard that needs the session's endpoint covers the call
  (question mode, the run limit).

When Claude Code would ask you about a call, the hook gives the ask to your ask-step guards
alone. It can refuse the ask and never approves it. While the seal holds, those guards are
told the session's mode is `bypassPermissions`, since nobody watches; plan mode stays
`plan`.

Put a changed setting back and the seal matches again. Any other change to a guard, its
settings or its file needs a new script. `moxi_turns.cloud_hook()` says whether the guards
decide in this session, and why not. It sees `disableAllHooks` in Claude Code's user
settings, but not in a repository's own, which stops the hook just the same. A guard is on only as your config says: launch stamps
on your machine play no part. `cloud_guards()` refuses, with every reason, a guard whose
module hasn't said which settings it depends on (`SETTING_KEYS`, beside its `GUARDS`), a
setting that names a path outside your home folder, a guard that doesn't load, a guard file
that isn't UTF-8 text, and a machine where no guard judges calls before they run.

A guard file of yours is compared by the text it was loaded from, and a module's guard by
its id and settings, not its code. A file yours imports, a program it runs or a variable
it reads isn't compared, so have its judge raise when one is missing.

## A child's report

A launcher can start a session as a child of another, owing it one report, and stamps the
child with `MOXI_TURNS_REPORT`: the parent's session id, the firing's invocation id, the
grant of its sending name, the report's format, how many refusals its stop may take
(`tries`) and its nothing-found text. The child's agent is told its duty at its start,
and sends the report itself:

    moxi turns report "Found: ..."
    moxi turns report --file report.md
    moxi turns report --finding "Found so far: ..."
    moxi turns report --topics "Deploy history, Config"
    moxi turns report --finding "Found so far: ..." --topic "Config"
    moxi turns report --topic "Config" --done

The command hands the text to the session's own endpoint, which holds it for the check
and answers `report held: the check runs when you stop. Stop now.`; nothing is sent yet.
The check starts at once, on the endpoint's one check thread, and a newer report replaces
the one it checks next. For a child reporting to its parent the endpoint first writes the
text as the invocation's held copy, a file in turns' state folder (`held/`, private to
its owner), so the report outlives the child's process.
A Claude Code fork is told `End with one word.` in place of `Stop now.`, so its closing
reply is as short as it can be.
The first report after the person's next prompt reached the child is answered `report
held: the check runs when you stop. The person's next prompt reached you while you worked.
If you have not searched for it, do that now and send a new report; else stop now.` (or
`end with one word.`); the one after it gets the usual answer.
With `stream_findings` in the stamp, `--finding` posts one unchecked finding at once
without changing the held final report, its tries or the invocation's state. A report
route without a finding post refuses it. With `group_by_topic` in the stamp as well, the
child names two or three topics first with `--topics` (names separated by commas,
posted as `Topics: A, B`), each finding names one of them with `--topic` and is posted
under the line `Topic A:`, and a finished topic gets one done line with `--topic A
--done`, posted as `Topic A is done`. A finding before the topics are named, with no
topic or one not named, or on a done topic is refused, as are a second done line for a
topic, a second naming and any count but two or three; each refusal names the step it
misses. Topic names match with case ignored. Without `stream_findings`,
`group_by_topic` is not read.
The check reads the fields the report must hold (lines starting `<field>:`) and the
references that must point to something real (`path`: a backticked path, relative to the
child's folder; a module can register more kinds in `moxi.turns.reference_kinds`). Each
Stop takes its verdict, waiting for a check still running within the Stop's own bound;
while it still runs the stop is refused `your report is still being checked; stop
again`, not counting against `tries` with a seconds run limit. A check that never
finishes still lets the report through: past the run limit under `at_limit = "checked"`,
or with its tries spent and no seconds limit, the invocation ends `unchecked` and the
parent places the held copy, marked (below).
A failing report refuses the stop with the reason, up to `tries` times; after that the
stop goes through and the report fails, loudly. A passing one is announced to the
parent's endpoint and, once it answers, posted through the report route a module
registers in `moxi.turns.report_routes` (comms, for a session child), all before the stop
goes through. A report that is exactly the nothing-found text is accepted and only
logged.

The stamp may also add these report controls. A `checklist`, a list of headings, each a built-in item
by its name (`assumptions`: each assumption the main agent's replies and asks make;
`claims`: each claim the person's own prompts make about work, state or records) or your
own `Heading: what to check`: the report needs each `Heading:` line with one item line
under it per item, `- <item>: true`, `false`, `no record` or `not applicable` (case
ignored), or the single line `- none`, and the check names the first heading or line it
lacks. `await_by`, a steer sender: while a report is held that would otherwise pass, the
stop is refused, not counting against `tries` with a seconds run limit, until a steer from
that sender has reached the turn. The endpoint first waits for one inside the stop, up to
`report.await_wait_ms` (on a harness that can steer; capped at the run limit and at the
harness's own hook limit), so a child ready before the reply does not stop again every few
seconds; any other steer it has not seen ends the wait at once and is quoted. A stop with
no report gets the not-sent refusal first, and a report the check refuses gets that
refusal first, counted against `tries` as any of the check's refusals is; neither waits.
`at_limit = "as-is"`: refusals before the run limit's seconds don't count; once the turn
passes them, turns steers in one line asking for the final report now, and the next stop
accepts the report as it is, headed by a line naming what it left unmarked; a stop with
no report is refused once and the next ends it `failed`. With no seconds limit stamped,
those refusals count as any other. The await ends at the run limit under either value.

While a child owes its report, the endpoint decides its stop and admits steers from other
sessions under one lock. A steer the child has not seen (taken after its report was
kept, or not yet confirmed by the harness then) refuses the stop once, quoting it, not
counting. A stop let through marks the turn ending before the parent is told, and every
later steer is refused `idle`, as is every steer from another session once the turn has
run past its run limit's seconds.

`Session.steer(text, restart_limit=True)` says the text is a prompt the person typed. The
child's run limit then counts its whole seconds again from that steer, each time, and the
child reads one line saying so and how many seconds it has. Its parent's endpoint is told
at once, and again when the harness takes the steer, so the life bound it keeps for the
child counts again too. Nothing else restarts the seconds, and the calls used stay
counted. The delivery's `limit_restarted` says whether they started again:

- They do in a Claude Code or Pi session with an endpoint of its own that owes its parent
  a report and has a seconds limit.
- They don't for a child run headless on a Claude host, whose guards can't see the
  restart, nor for a child that reports to its caller, which has no parent to move a
  bound.
- They don't when the parent's endpoint is older than interface 8 or has not answered
  yet. A parent session already running keeps its older endpoint until it is relaunched.

In each of those cases the text still goes in as any steer does. A steer the harness then
does not take no longer counts: the earlier start comes back.

Whether or not the seconds started again, the child is asked to search for that prompt: in
the answer to its next report (above), and in the stop's refusal when it quotes a prompt
the child had not seen. Neither asks once the run limit refuses the child's tools, as far as
the child's endpoint knows: for a child run headless on a Claude host it knows only the
seconds, so one with its calls spent is still asked. No check enforces the search.

A child that lives with its parent owes one report per firing. A later firing is handed
in as a turn of its own carrying its invocation id (`Session.deliver(text,
invocation=...)`): the endpoint puts the duty line ahead of the brief, and when that turn
starts the duty moves to the new invocation, with a fresh check and tries. The grant is
the launch's, so the same sending name posts each report.

A child may report to its caller instead (the stamp's target `caller`, with no parent
needed): a module that launched it with no session of its own. Then nothing travels: the
child's endpoint keeps the invocation itself and, before the stop goes through, writes its
end to turns' state folder under the invocation's id: `passed` with the report's text,
`nothing-found` or `failed` with none, `unchecked` with the report's text headed by the
unchecked line (below), and `child-gone` when the endpoint ends owing it with no report
held.
The caller reads it with `turns.kept_report(invocation, session_id=...)`, after the
session has ended too, and removes it with `turns.ack(invocation, session_id=...)`.

    moxi turns reports [SESSION] [--json]

lists the outcomes of a session's children (`passed`, `nothing-found`, `failed`,
`undeliverable`, `unchecked`, `late`, `parent-gone`, and `child-gone` for a caller's),
with the stops each took. Every end of an invocation with a parent has one row, naming
who sent the end (`by`: the child, the parent's endpoint, a prompt hold or the launcher),
written by the side that knows it: the parent's endpoint writes the ends it takes itself
or is told (`child-gone`, `unchecked`, `capped`, `no-word`,
`launch-failed`, `superseded`, `declined`, the flight bound's `undeliverable`, and a
`passed` placed from the held copy), and the child writes its `passed` after its post,
its `late` and `parent-gone`, and an end it sent (`failed`, `nothing-found`,
`undeliverable`) once the parent answers that end taken as sent. A row carries how long
the report's check took (`check_ms`) when one finished. No invocation has two `passed`
rows: a second is logged (`report.passed-twice`) and not written.

A prompt may hold for a child it fired in three ways (`Fired`'s `hold`): `none`, the
prompt goes on at once; `timed`, it waits up to its seconds and a later report is
placed by its timing; and `until-report`, it waits for the report. Where a report
reads is its `delivery`: `with-prompt` rides the prompt it held for, and a report that
arrives after that prompt has gone is a late report, which its `late_report` sends
`at-once` into the running turn (or as a turn of its own), keeps for the session's
next prompt, logs only, or sends by `wake`. A wake adds waiting findings and reports
once to the next main-loop tool result while a turn runs. While those items wait, the
floor map the runner gates on names `WAKE_FLOOR_ROW` at 0, so the trip is made even
when every listener row is below the context; the row leaves the map once the items
are taken. An answer past the harness's wait leaves them queued, and a context ask
the runner abandons puts back any it had taken. When the session is idle or
the turn ends with items waiting, it opens one turn whose visible prompt is only
`Message from <child>` and whose added context carries the items; the delivery is
withdrawn if a tool result drained them first. `while-running` slips a report into the
running turn as it arrives. `Fired.life_s`, and `Session.register_invocation(life_s=)`,
bound only the invocation's open state from its `launched` word; an accepted report
keeps its existing flight bound. A nothing-found answer a child delivers
(`deliver_nothing_found`) travels like any report; with it off, it is only logged.

A report handed in always reaches the main agent, whatever ends the child, except under
`late_report = "log"`. A report its Stop never settled is settled when the child's turn
ends with no Stop decision (the harness let the Stop pass) and when the child's endpoint
ends: accepted when it would pass (its check passed or found nothing, it saw every steer
taken into its turn, and the reply it awaits came), otherwise told to the parent as the
end `unchecked`, naming what held it. A child killed outright runs none of this; its
parent's watch sees its endpoint go and ends the invocation `child-gone`. Then the
parent places the held copy: `child-gone`, `unchecked` or `capped` reaching an `open`
invocation that has one ends it `unchecked`, the copy placed as its report headed by

    [turns: unchecked: NAME's report was placed without its check settled: REASON]

REASON saying what its check found (`its check passed`, `its check refused it: ...`,
`its check had not finished`) and why no Stop settled it. An `undeliverable` reaching an
invocation in flight (its post failed, or never came within `report.flight_s`) places
the copy its Stop accepted and ends `passed`: as it is when its check passed it, headed
by the cut line the Stop wrote into the copy when it accepted it as it is at the time
limit, and otherwise headed by the unchecked line. With no copy, those ends are taken as before, and a child's `unchecked` ends `failed`. The end
and the placement are one step under the lock a report's placement takes, so nothing is
placed twice: a report posted after its copy was placed goes nowhere. The copy goes
where the registration sends a report with no prompt waiting for it, under `Report from
NAME:`: into a prompt's hold open on the invocation; for `with-prompt`, by its
`late_report`, kept for the next prompt, kept for a wake, or, under `log`, logged only,
with nothing reaching the main agent, as that setting keeps every late report from it;
and for `while-running`, `with-prompt` with `at-once`, or no registration kept, handed
in by the parent's endpoint as a delivery of its own, steered into the running turn or
a turn of its own when none runs. If that step fails before the end is taken, the invocation still
ends, `failed`, with the error as its reason; once the end is taken it is told whatever
fails after it. The parent's endpoint removes a copy when the
invocation ends and, at its own end, the copies of every invocation it still holds;
every endpoint, when it opens, removes copies older than a day. A child writes over its
copy only while it is there, under a lock its parent's removal takes too, so a copy the
parent removed never comes back. `moxi doctor turns` counts the held copies (`held
copies`) and shows a `warn` row, named by its invocation, for each one held more than an
hour ago whose parent session has no live endpoint, since nothing will place it.

An end that leaves no report placed, `failed`, `undeliverable`, `child-gone`, `capped`,
`no-word` or `launch-failed`, is told to the main agent in one line, steered into the
running turn or handed in as a turn of its own when none runs, unless a prompt's hold
open on the invocation names the end in its own line (a hold let go with no line tells
the end in this one line instead):

    [child NAME failed to report: REASON]
    [child NAME's report did not arrive (END): REASON]

the first for `failed`, the second for the rest. A registration's `lost_notice`
(`Fired.lost_notice`, `register_child(lost_notice=)`,
`Session.register_invocation(lost_notice=)`) replaces that line with its own text,
followed by ` (END: REASON)`. `passed`, `unchecked`, `nothing-found`, `declined` and
`superseded` are told in no line: the report itself arrives, is logged as its
registration chose, or a newer firing took over.

What turns places or tells as a delivery of its own (a report a let-go hold hands in, a
held copy, a subagent child's report, the lost line) goes through one step that holds no
lock across it. It steers the text into the running turn; a steer refused `idle` or
`loading`, because no turn runs, whether the endpoint refuses it at once or the harness
later, hands the same text in as a turn of its own, once (`steer.fell-back` in the log).
So a turn that ends just as the text comes loses nothing, and nothing arrives twice: a
steer the harness took never falls back. A steer refused for any other reason is not
retried: its text is delivered at most once, and the loss is logged as an error
(`steer.hand-in-lost`). Nothing is handed in once the endpoint is ending. A harness that
cannot steer gets the text as a turn of its own. `Endpoint.steer` takes
`deliver_if_refused` for this fallback.

A reporting child's `turn` event carries `report_held`: true while its report is still on
its way to its parent, held with its invocation open or accepted and still posting; false
once the duty has ended; None on every other event and for a session that owes no
report. A process that ends the child at its turn's end can wait while it reads true.

A newer firing of a child that lives until its report ends an earlier `open` invocation
of the same child `superseded`. `Session.register_invocation(keep_open=True)` asks the
endpoint to keep the earlier one instead: while an invocation of the same child is
`open` or `in-flight`, it registers nothing, ends nothing, and answers
`{"state": "owed", "invocation": ID}` with that invocation's id, so the caller can send
its work to the running child. A `with-parent` registration ignores `keep_open`.

A child may run as a subagent in its parent's session: the fork request takes a
`name` for the agent list and may start fresh, with no context; a fresh fork may
carry a model (`Session.fork(model=)`), which its subagent spawn runs on. A fork request may
carry a tool list (`Session.fork(tools=)`): turns' tool-list guard enforces it on
that fork's agent id, refusing every call the list does not admit, while the main
loop keeps its own list. That list holds while the fork's agent runs: a round that
reads lost, or a cancel whose stop fails, leaves it in place until the agent's own
round ends. Its round's answer
is its report: the endpoint checks it at the round's end, before the answer is
returned, sends a refusal back as the next round's text while tries remain, and
places an accepted answer by its invocation; the runner drops the engine's own
notice of that round, so the agent reads it once. A prompt listener row may ask for
the session's recent turns with its `recent_turns` option; turns reads them live
from the harness and puts them on the prompt's event.

A `prompt` event also carries `api`, the request API of the session's model where the
harness names it (Pi's, such as `anthropic-messages`), and a `ready` event carries
`record_path`, the file the harness writes the session's records to as turns knows it at
the event (Claude Code's transcript, Pi's session file).

An `interaction` listener row hears of an ACP session's permission prompts and questions,
each with its record as `interaction`. An open record comes only once the guards have
judged the request and left it open, so it is one that waits for an answer; the closed
record comes for every request, with `how` and `by` saying who answered. The session's
watchers, its chat and its list of open requests show a request from the moment it opens.
A record's `session_id` is the host's live session, whichever session id the harness sent,
and a subagent that asked is its `agent_id`, so a subagent's request is answered through
the session that runs it. A request of a session that a clear replaced keeps that
session's id and is not answered into the new one. Grok 1.0.116 gives a subagent no
question tool, and sends an MCP server's question from a subagent under the main session
with no mark of the subagent, so that question reads as the main agent's.

## After a tool call

A registered module's `after-tool` listener row hears each tool call once it ran, and the
text it answers is added to what the model reads after the tool. The rows share
`after_tool.wait_ms` (below); a row's `floor` option names a function giving a token count
below which the main loop's calls skip it.

A row may also name tools in its `tools` option, a list of tool names or one name. On
Claude Code, for a call of a tool the row names, the row's event carries the call's input
as `tool_input` and the tool's result as `tool_response`, whole, as the harness held it
before Claude Code made the model's preview of it. Every other row, and every call of a
tool no row names, gets the event without them, and nothing more crosses to turns for
such a call.

A call whose input and result would not fit a 4 MiB message is still asked about, with
neither, and `tool_io_dropped` true. turns logs that once per row, and
`moxi doctor turns` shows a `warn` row for that session's endpoint counting such calls by
row. Codex and OpenCode forward neither for any call, so there a row naming tools hears
their calls as any other row does. On a row that does not name `after-tool`, `tools` is
ignored and the doctor names it.

Main-loop `after-tool` events and `turn` events carry `own`, true when the person's own
prompt opened or joined the turn and false otherwise (a subagent's `after-tool` event
leaves it None). On Claude Code and Pi the prompt comes before its turn starts, and the
runner and the extension say at the turn's start whether a prompt that asked the prompt
listeners opened it: a turn none opened (a background task's notice after a prompt another
hook blocked) is never own. An `after-tool` or `turn` listener row may also ask for
`reply_text` through its `reply_text` option (a function called with the session's
environment): turns reads the main loop's visible assistant text in the current turn so
far live from the harness and puts it on the event as `reply_text` for the rows that
asked. On Claude Code (interactive runner and headless host) both events carry it; Codex
and Pi give it on `turn` from the turn's answer; OpenCode gives none. On a row naming
neither `after-tool` nor `turn`, `reply_text` is ignored and the doctor names it.

## The start count

At a session's start turns asks the start list (`start.order`, below), shares the room
out over the answers and hands the result to the agent. How long a listener's answer is
shows only when it runs, and running it does work, so a launch can't see beforehand what
its start will cost. The start count asks each package what it would give instead, and
counts it without starting anything.

A package says what it would give through the group `moxi.turns.start_previews`: an entry
named by its module, whose target is a function that takes a `PreviewRequest` (`harness`,
`cwd`, which may not exist yet, the agent's `name` or None, the launch's `settings` and
`env`) and returns a list of `StartPart`s, or None:

```toml
[project.entry-points."moxi.turns.start_previews"]
mymod = "moxi_mymod.start:preview"
```

```python
from moxi_turns import StartPart

def preview(request):
    return [StartPart(kind="text", text=start_text(request.env),  # what the start row gives
                      note="open notes", if_off="the open notes"),
            StartPart(kind="tools", text="notes_find, notes_add",
                      later_text=tool_definitions(), note="its MCP tools")]
```

A preview has no side effect and answers fast: it starts no process, writes no file, logs
nothing and uses no network. It builds its text by the same function its `start` row
uses, so the count is the start's. A part's `kind` is `text`, `tools` (`text` the names
as the tool lists them, `later_text` the full definitions) or `skill`. Its `route` is
`start-list`, the default, for text that comes through the start list: it counts only
while the module is on `start.order`, and it is shared and cut as the start shares and
cuts. `launch` is for text the package puts in another way: it counts in the total, takes
no room and doesn't depend on the list. `kept` marks text the start row answers as
`KeptText`; `most_chars` is the most it grows to. turns' own preview is its session id
line, with an id of the usual length.

```python
parts = turns.start_parts(turns.PreviewRequest("claude", cwd, env=env))
cost = turns.start_cost(parts, off=("notes",))     # count again with another off: no new ask
cost.as_dict()
```

`start_parts` asks every package at once, each in a thread of its own, and waits 2 s
(`wait_s`) for them together; it reads the start list from turns' config of the request's
environment and the list's files as a start reads them. `start_cost` gives one count: a
row for each package's part of each kind and route (the start list's order first, then by
name), the total in characters and in rounded tokens, the room and how much of it the
start-list text uses, and what comes later. `rounded_tokens(chars, harness)` estimates
3 characters a token on Claude Code and 4 on other tools. It rounds to the nearest 5
under 100 and the nearest 10 from there. `off` names entries whose text
the launch goes without, as `start_plan`'s does: their rows stay, with what the agent
misses, and the rest share their room. `reached=False` counts a launch no start text
reaches: the start list's text counts nothing then, what a package puts in another way
still does. Tools count by the agent's tool: on Codex the names count and the definitions
come later; on OpenCode and Pi the definitions count; on Claude Code as on Codex while its
tool search is on and as on OpenCode while it is off. turns reads that from the launch's
environment, the `env` part of Claude Code's settings files and the model, and calls it
unknown when they disagree or point elsewhere than Anthropic's API.

What the count doesn't say: what isn't known is unknown, never 0, and the total is then a
lower bound (`at_least`). A preview that raises, is late, doesn't load or answers
something else is unknown with a short reason, and spoils no other row. A module with a
`start` row and no preview, and a run entry, take the size their answer had at the last
real start (`sized_at`, and `sized_elsewhere` when that start was in another folder), and
are unknown with none on record. The answer holds sizes, names and short notes, never a
text. The count starts no agent, calls no listener, runs no program, writes no file, logs
nothing and uses no network.

The count also says what the tool reads of the person's own at each start, apart from
Moxi's text: `cost.own_files`, an `OwnFiles`. It lists each instruction file the launch's
tool reads in its folder (`CLAUDE.md`, `AGENTS.md` and the like), in the order the tool
reads them, each an `OwnFile` with its `path` as the tool reaches it, its `scope`
(`every-project` or `this-folder`), its `chars` and rounded `tokens` as the tool passes
it on, a `reason` when it has no size, and `needs_approval` for a file Claude Code reads
only once the person allows it. `total_chars` and `total_tokens` sum them, and `gaps`
names what is missing and has no path to show. It stands outside the rows, the total,
the room and `at_least`, and `off` and `reached` don't change it.

| Tool | Read for every project | Read for this folder |
| --- | --- | --- |
| Claude Code | the managed `CLAUDE.md` and `claudeMd` text; `CLAUDE.md` and `rules/**/*.md` in its own folder | from the highest folder down: `CLAUDE.md`, `.claude/CLAUDE.md`, `.claude/rules/**/*.md`, `CLAUDE.local.md`; `AGENTS.md` where no `CLAUDE.md` is (`instructionFiles` changes that); `@` imports four hops deep; less `claudeMdExcludes`, its switches and `--setting-sources` |
| Codex | the first of `AGENTS.override.md` and `AGENTS.md` in its own folder that isn't blank | one file a folder from the project's root down, within `project_doc_max_bytes`; none in an untrusted project |
| OpenCode | `AGENTS.md` in its own folder, else `~/.claude/CLAUDE.md` | the first of `AGENTS.md`, `CLAUDE.md`, `CONTEXT.md` up to the repository's top, and the files its configs' `instructions` name |

What isn't known is said, never 0: a file that is there and can't be measured (a pipe, one
over 4 MiB, one with a NUL byte, one without read rights) has no size and a reason; a web
address or a filled-in entry in OpenCode's instructions, a path on the network, and a
bound reached (32 MiB read, 1,000 files, 20,000 folder entries, the wait) are gaps; any
of them makes `at_least` true. A config file that decides which files are read and can't
be read makes the whole answer not known (`is_known` false, `reason` naming the file), and
so does any other tool. Settings a company's server sends and macOS's managed profiles are
not read. The search runs on a thread of its own beside the previews, under the same
wait; it writes nothing, runs no program and uses no network. The answer holds paths,
sizes and short reasons, never a file's text, a setting's value or an address.

At the end of each start, turns records for the harness and each entry that answered how
many characters it had before any cut and how many were kept text, the time and the
folder, never the text, in `start-sizes.json` in turns' state folder. It writes on a
thread of its own once the start's answer is ready and waits at most a second for the
file's lock; a record that can't be written is logged once and costs the start nothing.

## Settings

`moxi config turns` shows every key and its value; `moxi config set turns <key> <value>`
sets one in turns' config file, `~/.config/moxi/turns/config.toml` by default
(`$MOXI_HOME/config/turns/config.toml` with `MOXI_HOME` set). On Windows it is
`moxi\config\turns\config.toml` in your roaming application data folder, usually
`%APPDATA%`.

- `commands.allow`: the session commands (`clear`, `exit`, `compact`) every session may be
  asked to run; a launch may add more for itself. Default none.
- `claude.endpoint`: the endpoint command the Claude plugin spawns. Empty means this
  environment's `moxi-turns-endpoint`.
- `stop_handler.wait_ms`: how long a Stop waits for the session's stop handler, in
  milliseconds. Default 2000. A reporting child's check, `stop` listeners and the
  handler share this bound, in that order; after the check's own wait for an awaited
  reply (`report.await_wait_ms`), the listeners and handler get it counted from that
  wait's end.
- `report.await_wait_ms`: the most a reporting child's Stop waits for the main agent's
  awaited reply (its duty's `await_by`) before it refuses once, in milliseconds. Default
  60000. The run limit ends the wait sooner. Only such a child, on a harness that can
  steer, gets the longer Stop bound; every other session's Stop waits
  `stop_handler.wait_ms` as before. Each harness's Stop hook or call waits past the
  bound, which is held under the harness's own limit: 25 s in all on the Claude Code
  plugin's path (one HTTP request of the plugin's is capped at 30 s), 600 s on Codex.
  0 waits only within `stop_handler.wait_ms`.
- `report.flight_s`: the most a child's accepted report may take, once announced, to
  reach the session that fired the child, in seconds. Default 10. Past it the report is
  undeliverable and the firing ends so.
- `listen.wait_ms`: how long an event waits for the registered listeners, in
  milliseconds. Default 2000. A module's prompt listener can ask for a longer wait on a
  prompt in the sessions it serves; that session's prompt then waits the longer bound,
  on Claude Code and Codex alike. On Windows, while this is left at its default, the
  first start text of a Claude Code session's endpoint waits up to 6 s, since that first
  ask loads the listeners' code; a value you set stands there too.
- `start.order`: the order of what adds context when a session starts, resumes, is
  cleared or is compacted: module names, file paths and run entries. Every installed
  module with a `start` row is asked at every start, on the list or not. A listed module
  keeps its place; the others follow the list's entries, by name. So the list says the
  order, which files and programs are on, and which entries have the first claim on the
  room (`start.limit_chars`, below). A module on the list that is not installed is
  skipped. A `start` row that carries the option `listed_only` is asked only while its
  module is on the list: fleet's row and turns' own line with the session's id carry it.
  A run entry, `run:<path>`, runs that program at each start, with the
  start's source as its argument and the session's facts as JSON on stdin; what it prints
  on exit 0 is added. It has the listeners' `listen.wait_ms` to finish and is then
  killed, so a program with longer work starts it in a session of its own and exits.
  Default `["launcher", "comms", "notes", "directories", "memory", "machines", "fleet",
  "tracker"]`;
  setting it replaces the whole list. Add `turns` to the list to give each session its
  own id at every start, resume, clear and compaction. Taking a module off the list no
  longer silences it: name it in `start.left_out` for that. A Claude Code session forked from
  another (`claude --resume SESSION --fork-session`, or a launcher fork) runs no entry of
  the list: it already holds its parent's start context. It gets one turns note instead,
  which names the parent when its launch stamped one, gives the fork's own session id to
  use, says to run `moxi` by its bare name, lists the shell forms its tool list admits,
  and carries the report duty when one is owed.
  One launch can go without the text of some entries: a launcher stamps their names, as
  the list writes them, as a JSON list in `START_TEXT_OFF_ENV`
  (`MOXI_TURNS_START_TEXT_OFF`, interface 15; a per-launch stamp a launcher scrubs from
  what a new launch inherits). turns reads it at every start, resume, clear and
  compaction. Each named entry is still asked, run and waited for, so what it does at a
  start happens; only its text is dropped, kept text included, before the room is shared.
  A stamp that isn't a JSON list of names is logged once and drops nothing.
  `moxi_turns.start_text_off(env)` reads the names, with those of `start.left_out`.
- `start.left_out`: the names whose start text no session on this computer gets, as
  `start.order` writes them. Default none. A module named here is still asked at each
  start, so what it does there happens; its text, its line and its facts are dropped.
  The names add to the ones a launch leaves out (`START_TEXT_OFF_ENV`), and a launch
  can't bring one back. It may name `launcher`. `moxi_turns.start_text_off(env)` gives
  both sets together, so a package that asks it about its own name (comms for the
  instructions file it writes, memory for its reminder at each prompt) follows this
  setting too. turns reads the setting at each start and at each such ask.
- `start.limit_chars`: the most start context a session gets, in characters; 0 means the
  harness's own ceiling. Default 0. It is split equally over the entries that answered:
  an entry with nothing to say for a session takes no room, and an answer shorter than
  its share passes the rest to the answers after it. Since 0.2.9 a session that is cut
  and has a silent entry shares its room evenly across the entries that answered, where
  before the entry right after the silent one got the extra; a session where every answer
  fits reads what it read before.
  A module's start row may answer kept text (`moxi_turns.KeptText`), alone or in a list
  beside plain text: each kept text takes its whole length, with the separator before
  it, off the total first, in list order, and the rest is split over the plain answers
  as above. An entry's kept text goes ahead of its plain text, and the separator between
  them comes out of the plain share. Kept text is cut, in list order, only when the kept
  texts together pass the total; then the other entries are cut or dropped by what is
  left.
  What is on `start.order` has the first claim on the room, and what comes by itself
  takes what is left, in four steps. First kept text, whole, from any module: an
  unlisted module's stands ahead of everything. Second the listed entries, shared as
  above with nothing else counted, so a listed entry gets what it would get if no module
  came by itself. Third what comes by itself: the unlisted modules' own texts, which
  share what is left among themselves the same way, in name order; then the package
  lines (below), each whole, left out from the last one back where they don't all fit;
  then the facts under the lines that are in. Fourth, one last line names every module
  of the third step that got no room at all or whose line is out:
  `[turns: no room for directories, services, tunnel; moxi help NAME shows each]`. It is
  there only when there is such a module, and its room is taken before the third step
  shares. Where less is left than the line needs, it is left out too. So on a start with
  room everything arrives, and on a full start the listed texts arrive as they would
  with nothing else installed.
  A module may give one line in place of a text, for a package an agent may or may not
  use. A module whose line is the same for every session announces it as `START_LINE`
  in its `moxi.modules` announcement, and turns reads it there, running no other code of
  the module. A module whose line depends on the session announces `START_LINE = "row"`
  and its `start` row answers `moxi_turns.Line(text)` (interface 20); no constant stands
  in when the row gives none. turns writes the lines as one block:

  ```text
  Moxi packages here (moxi help NAME lists a package's commands):
  - services: a program that should keep running after this session ends is registered with moxi services add.
    Registered for robot: robot-voice
  - tunnel: a local program gets an address others can reach with moxi tunnel add.
  ```

  A listed module keeps the list's order in it and the others follow by name. The block
  stands at the place of the first listed module with a line, and last where the list
  names none. Plain text an unlisted module gives beside its `Line` stands indented
  under the line as its facts, and leaves with the line when the line is out. A listed
  module's plain text stays an entry of its own at its place, also beside a `Line`, and
  so does any module's plain text with no `Line`.
  A module whose text says of other packages what their own lines say, such as a list of
  modules, answers `moxi_turns.PartedText(text, parts, instead)` (interface 21), alone or
  in a list. `text` is its plain text whole; `parts` maps a package's name to the piece
  of `text` about it, an exact piece with its line break; `instead` is a sentence. The
  start counts, shares and cuts `text` exactly as it would the same plain text, so every
  other entry and every line gets the same room. Once the room is shared, turns takes
  out of what the entry was given the piece of each package whose line stands in that
  start's block, where the piece still stands whole, and puts `instead` once, on a line
  of its own, where the first piece stood. A package that is off, silent, late or
  failing, or whose line had no room, keeps its piece, and so does a piece the cut
  broke. A name that is no package, a piece not found in `text` and pieces that overlap
  are never taken out, and a taking-out that would make the text longer than it was
  given is not done, so a start only gets shorter. Pieces in the facts under a line stay
  as they are. The record of a start's sizes and the start count take the whole `text`.
  A module answers one only where the installed turns offers interface 21, and its
  plain text otherwise.
  `moxi_turns.start_plan(harness, kept_chars={entry: length})` reads the shares a
  caller's kept lengths would leave, and `moxi_turns.SMALLEST_START_CHARS` is the
  smallest total turns gives any harness. With `off=(name, ...)` the plan is that of a
  launch that goes without those entries' texts: they take no share and stand in
  `skipped`, with `off for this launch`. The plan never reads the stamp itself.
- `guards.run`: the guards that run besides those switched on: guard ids and paths to
  guard files. Default none.
- `guards.removal`, `kill_guard.enabled`, `guards.no_nested_agents`,
  `guards.question_mode`: the switches of turns' four guards. Default off.
- `guards.own_pane_keys_allowed`: true lets an agent's shell command send keys or text
  to its own session's pane, which turns the own-pane-keys guard off. Default false. A
  session reads it when it starts.
- `guards.max_wait_ms`: the most any guard may take on one tool call, in milliseconds.
  Default 3000.
- `after_tool.wait_ms`: how long the after-tool listeners may take on one tool call,
  together, in milliseconds. Default 300. An answer later than that is dropped whole; the
  event each listener gets says when that is (`deadline`, a `time.monotonic()` time), so
  a listener can hold back what it would lose.
- `prompt.own_origins`: the prompt origins that count as yours, which question mode and
  every prompt listener read (a `prompt` event's `own`). Default `["composer", "bridge", "page"]`:
  `composer` is a prompt typed at this terminal, `bridge` one sent from the Claude apps
  through Remote Control, and `page` one sent from the Sessions page to an ACP session.
  Any program running as you can send a `page` prompt over turns' socket, as it can type
  into a terminal session. On Codex a prompt typed in the window is `composer`, except
  while a delivery the host handed in is still out and the prompt's text matches none:
  then it carries no origin. On Pi a prompt typed in its window, or passed to `pi -p`, is
  `composer`; a prompt a program sends over Pi's RPC mode is `rpc`, and the extension's
  own submit `extension`.
- `question_mode.prose_words`: words that ask for prose: a prompt holding one gets no
  question-mode reminder. Default `["prose", "pros"]`.
- `codex.program`: the Codex program turns' Codex host runs, read at each use: a name
  looked up on PATH (with Windows' `PATHEXT`) or a full path. Empty (the default) means
  `codex` on PATH. The host, its window, the rate-limit pull and `moxi doctor turns`'s
  "Codex binary" row all run it; one that isn't there refuses the host's start with
  "codex.program names VALUE, which is not a program here", and the row fails with the
  same words. The launcher's own Codex rows run the command its harness file names.
  On Windows the named program is the one that runs. npm's shim is recognized only by
  the command it runs, never by words in a comment: turns reads the `.cmd` command
  lines, skips `rem` and `::` comments, and matches npm's invocation of node on the
  `@openai/codex` package's `bin/codex.js` entry. That shim starts as the native
  executable the installed package puts on disk. Turns reads
  `vendor/<target-triple>/codex-package.json`'s `entrypoint` when that path stays
  inside the triple directory, then `vendor/<target-triple>/bin/codex.exe`, then the
  older `vendor/<target-triple>/codex/codex.exe`. A shim whose package has none of
  those refuses to start. Any other `.cmd` program starts as named, through
  `cmd.exe /d /s /c` and one command string turns builds, each argument in double
  quotes with a quote inside an argument doubled, the same string on every launch. A
  `.exe` starts directly.
- `codex.ready_wait_s`: how long the Codex window waits for its thread to be ready, in
  seconds, read at each wait; its waiting line names it. Default 180. A value below 1 is
  read as 1, and `moxi doctor turns` warns of it.

`hold.wait_ms` is retired: a file that still sets it is told to set
`stop_handler.wait_ms` instead. `question_mode.origins` is renamed: a file that still sets
it is told to set `prompt.own_origins` instead.

## The panel

With the `ui` extra (`moxi-ui`), turns has a panel in the browser UI shell at `/m/turns/`:
the live list of every running session turns can reach, and each row opens its session.
The panel itself sends nothing: sending or queueing a message, interrupting or
cancelling a turn, answering an interaction, changing an offered option and releasing
a self-started turn are on the Sessions page's live chat, each shown only when the
session offers it. Through the phone gateway, turns sends open requests and the live chat
without anything that holds a tool's input or its output: a permission request comes as its
kind of call and its options' kinds, a tool call as its kind and status, and a question
whole. Your messages and the agent's own replies come too. Its page server finds sessions by rescanning turns'
runtime directory every 2 s and holds one watch per session; turns adds no daemon for it.
With `moxi-sessions` installed, the Sessions page shows each running session's state from
this list, and `Live sessions` leaves the shell's band of pages; `/m/turns/` still opens
the panel.

- **The page.** It stands in the kit's frame: the title `Live sessions`, under it a
  summary line of each group's count (`1 problem · 2 waiting · 3 idle · 1 working`), and
  `Settings › turns` at the right. Under it one table, `Live sessions`, with the columns
  Session, Where, State, News and Harness, a chevron at each row's end. Where the table is
  narrower than 960 px it drops Harness, then Where, and the opened row says both; at
  720 px and under each row is a card, a cell a line, its Where and Harness labelled.
- **Groups and order.** A session is in the first group that holds: `problem` (its link to
  Moxi has trouble, or Moxi can't read its live state), `waiting` (an interaction waits on
  you), `idle` (read, no turn open) or `working` (read, a turn open). Each group is a
  heading row in the table, `Problems`, `Waiting`, `Idle` or `Working`, with its count; a
  group with no row isn't drawn. Within a group the latest change comes first. A session
  with no first read yet isn't drawn until it has one.
- **A row.** Session is the session's name. The name is the one typed for the session in
  Claude Code (`--name` at start, or `/rename`), else the working directory's last segment
  and when the session started (`parser · started today 08:20`); a session with no
  directory is `Claude Code session` or its harness's name. State is a mark and when the
  session came into its state: `working since 09:40`, `idle since 09:40`, `waiting since
  09:40` (the amber diamond, its words heavier; the time its oldest open request opened),
  with a day word when it isn't today, or the word alone without a time. An idle session's time is when its last turn ended, as
  its endpoint keeps it, so a session found already idle has one too. A problem row takes
  the failed mark and keeps its state (`idle since 09:40`, or `not known` when it can't be
  read), and its problems stand on a line under it, each lead with its reason (`Its link
  to Moxi has trouble · the host is loading the thread`, `Moxi can't read its live state ·
  the session did not answer in time`). News leads with what a waiting session asks:
  `asks: git push`, the first line of the agent's own title for its request, cut at 80
  characters, or `has several requests`. A session waits while its `asks` lists an id, or,
  where `asks` is null, while its facts count an open request. The panel reads what a
  session listed in `asks` asks from `/api/asks`, when a list names an id it holds no
  record of, when its tab is shown again, and once a minute while visible. It reads the
  rest from `/api/interactions` and its topic. Until every request a row lists is read,
  or after a read that fails, the row says `waiting` alone. On the desk each request in
  that list carries `session_key`, the owning endpoint's `key` in
  `/api/sessions`. The phone gets null for that key. Home and Live sessions match the
  key and the session id together. News then lists what is busy: `1 subagent busy`, `1
  teammate busy`, `<n> shells running`, `draft not sent` for a Claude Code session with
  text in its prompt box. An agent's own description is not on the row; the opened row's
  `Agents` line has it. Harness is the harness's name (`Claude Code`).
- **Times.** Every time on the panel is in the core's time zone and clock (`moxi config
  set moxi time.zone ...`, `time.clock`), through ui's shared formatter: `09:40` or
  `9:40 AM` today, `yesterday`, `tomorrow` or a weekday within six days either side, else
  the date (`Nov 3 09:40`, or `2025-11-03 09:40` in another year).
- **The opened row.** The chevron, or a click on the row's line, opens one row at a time
  in place and writes `session/<key>` to the address, so a link opens that row and Back leaves the page; the address survives a
  `/clear`. The opened row adds a line each for `Now` (`working on turn 4 since 09:40`),
  `Agents` (each subagent, teammate and shell with its state, busy ones in the text
  colour, and `not known` when the list could not be read whole), `Prompt box` (`draft
  not sent`, `empty`, or `not known` when the box could not be read), `Session` (harness,
  start, working directory), `Where` (where its launch runs, with launcher) and `Details`
  (process id, ready time and source, turns' version and the runner's), and `Copy id`,
  which copies the session id.
- **The reach line.** Under the table, one dim line says which sessions show here and
  which don't, from what turns finds: an interactive Claude Code session shows from its
  start once its plugins are installed, a Claude Code session started by hand before
  `moxi install turns` can't show yet, and a Codex or OpenCode session shows only when
  Moxi launched it in a terminal or a slot, a Codex one only with turns' Codex host
  installed (the `codex` extra). With Claude Code missing it says to run
  `moxi install turns` once it is installed. Where the line names the command it carries
  `Copy`.
- **Launcher's join.** With `moxi-launcher` installed, a session Moxi launched in a
  terminal or a slot takes its launch's name (`kestrel-builder`) and its `where`
  (`slot 2 · kestrel-web`), paired by session id. A launch with no session id, or an id
  two rows share, names nothing.
- **States.** A read still out after 400 ms shows `Reading…`. When the page server stops
  answering, a failure notice says `Moxi can't read the live sessions`, what it answered
  and when the list was last read, and the last rows stay under it, dim, with no chevron,
  and none opens. A scan that fails is a notice, `Moxi couldn't look for sessions`, over
  the rows last read. With no session, `No session is running.` stands in the table's
  place, with the reach line under it; with Claude Code missing and no launcher, `No
  session can show here yet.` An address that names no listed session opens the list with
  `That session isn't running now.` While a session's watch is down but its reads answer,
  its row keeps its group and its News ends with `read every 30 s`: the page server reads
  every session again within 30 s.
- **Reading.** The list follows the shell's push channel as sessions start, turn and end,
  is read again when the tab is shown, and is redrawn once a minute for its day words.
  A Claude Code run with no window (headless) has a caller socket too and is listed.

### The sessions route

`/m/turns/api/sessions` is what the panel draws: `listed`, `reach`, and one entry per
session. Besides its harness, ids, folder and state, an entry carries:

- `typed_name`: the name typed for a Claude Code session (`--name`, or `/rename` in this
  or another process of the same session), read from Claude Code's own record of the
  process in its config folder (`CLAUDE_CONFIG_DIR`, else `.claude` in the home folder) as
  the page server's environment places it; null when there is none, the record is of
  another session, or the name was not typed (made from the folder, written by the model,
  changed to tell it from another session's, or set by a hook). It is marked `redact`.
- `asks`: the ids of the session's open interactions, a Claude Code permission prompt or
  question too, as `/api/asks` gives them; null for a session without the `interactions`
  capability. It is marked `redact`, so the phone always gets null, as a page also reads
  it from a turns from before the field.
- `ended_at`: while no turn is open, when the last turn ended: the endpoint's own time
  (`facts.ended_at`), else the time the page server's watch saw it end; null otherwise.
- `facts.draft`: true for a draft in the prompt box, false for an empty box, null when the
  box was not read.
- `facts.live_error`: why the live part did not read, `timeout` (the session did not
  answer in time) or `failed` (the session gave no answer Moxi could use: the line to it
  closed, or it answered with an error or with something that could not be read); null
  when it did.
- `read_error`: null while every read answers; with one failed, one sentence for the kind
  of failure: `the session did not answer in time`, `Moxi can't reach it`, `its link
  closed during the read`, `the session is ending`, `it speaks another version of turns`,
  `it refused the read`, `its answer could not be read`, or `the read failed`. While only
  the watch is down it says the session is read on a timer.

### The interactions and asks routes

`/m/turns/api/interactions` holds the open interactions Moxi can answer, each with options
or a schema, across the live sessions; its topic and the phone hold the same. A Claude
Code permission prompt or question is answered only in Claude Code's own window, so it is
never there, and a Claude Code session's `facts.interactions` stays null.
`/m/turns/api/asks` holds every open interaction, those too, each with its whole record. It
is a desk-only read and is not exposed through the phone gateway. The panel and Home's two
components read it only while some session's `asks` lists an id, so a page on a turns
from before the route never asks for it.

### The shell tails route

`/m/turns/api/shells` takes `harness` and `session`. For the current id of a live Codex
endpoint that offers `shells`, it answers `{entries, complete}` with the endpoint's
in-memory running terminal tails. Each entry is `{id, tail, tail_cut, tail_at}`; `tail` is
marked `redact`. A different harness, an old or missing session id, an endpoint without
the capability, or a failed read answers `{entries: [], complete: true}`. This is a
read-only route and is not exposed through the phone gateway.

### The hook results route

`/m/turns/api/hooks?harness=opencode&session_id=ID&since=SECONDS` reads the kept results
for one OpenCode session, oldest first, from its older generation and then its current
file. `since` is optional and keeps results after that wall-clock time. An unknown harness,
an empty id or a session with no kept result answers an empty `records` list. The route is
a desk-only read and is not exposed to phone reads. Only each record's `text` field is
marked `redact`.

### On the Projects page

With `moxi-projects` in the shell too, turns' `project-facts` component tells the Projects
page which sessions are in a turn now. turns knows a session's folder, not its project,
so it names no project: its report (`order` 20, no `activity`, an empty `projects`)
carries `live`, by session claim (`<harness>/<session id>`, such as `claude/<id>`), each
`{in_turn, state}`: `in_turn` is whether the session's facts say a turn is open, and
`state` the panel's word for it, `working` or `idle`. The page joins it onto the lines
that claim the same session; a running session launched by `moxi-launcher` reads
`working` there in place of when it was last active.

A session is in `live` only when turns can say: it has a harness and a session id, its
facts were read under that same id and are one moment (not stale), and no run of unread
readings is going on. Two sessions with one claim are both left out, and past 100,
newest first, the rest are. The component reads only turns' own `/api/sessions`, when
it is placed, on the `sessions` topic and every 30 seconds; while the page is hidden it
reads nothing. A read that fails, is refused (the route is not the phone gateway's), or
comes before the first scan has finished reports nothing, and the page draws its lines as
the other modules give them.

### On Home

turns' `session-facts` component (`home_as: "facts"`, `about: "session"`, `order` 20)
tells Home which sessions are working. It draws nothing. It sends what ui's
`docs/home.md` asks of a facts component, a `moxi-home-facts` event: one fact for each
session in the Projects page's `live` (above, so the same sessions, by the same rules),
keyed by the session's claim, `<harness>/<session id>`, with `mark` and `words` both
`working` while a turn is open and `idle` otherwise, and `since`, an ISO time, when that
state began: while working the open turn's start, while idle the end of the session's
last turn, the `ended_at` its row on the panel carries. A fact turns has no such time for
(an open turn still waiting for its tie, or no turn end seen at this session id) has no
`since`; turns names no time it did not see. A session that holds a request open a
second or more keeps its `mark`, says `waiting on you` in `words`, adds `yours: true`, and
gives the oldest such request's time as `since` once its requests are read.

```json
{"facts": [{"key": "claude/<session id>", "mark": "working", "words": "working",
            "since": "2026-11-18T18:59:00.000Z"}]}
```

Home hands these facts to the row components that draw sessions, such as launcher's
running sessions, which show the mark and count the working ones. turns sends no count
and no name. The component reads only turns' own `/api/sessions`, `/api/interactions` and
`/api/asks`: when it is placed, on the `sessions` and `interactions` topics and every 30
seconds, and nothing while the page is hidden; `/api/asks` only while some session's
`asks` lists an id, and again when a list names an id it holds no record of. Whether a
session waits comes from its `asks`, and where that is null (a session without the
`interactions` capability, a turns from before the field) from `/api/interactions`. A
read of the sessions that fails or is refused, or the list before its first scan, reports
null, and the rows draw as they do without turns; a read of `/api/interactions` that fails
leaves out the waiting it alone tells, and one of `/api/asks` that fails leaves out
`since`. On the phone it reads nothing and reports nothing, since turns' route is not the
gateway's.

turns' `asks` row (`home_as: "row"`, `about: "session"`, `order` 90) counts the sessions
that wait on you, from the same reads. A session waits once a request of its own has been
open a second, since a request opens before turns' guards judge it and one a guard
answers would flash. A request listed in `asks` counts from its opening time once known,
or from when the page first saw its id. Home keeps counting a shown request after a
failed asks read while its id is listed. However many it holds, the session counts once.
The row reports `needs` 20 with one item per waiting session, the oldest request first: `key` its claim, `title` its
name (the one typed in its harness, else the `name` Home's facts give under its claim,
else its folder and start time, as on the panel), `words` what it asks (`asks: git
push`, or `has several requests`), `detail` `since 14:02`, and `href` its page on
Sessions, or its row on this panel where sessions is not installed. Until every request a
session lists is read, its `words` are `waiting on you` and it has no `detail`, so an old
request's words never stand under a new one. Its line is the name, heavy, then ` · asks:
git push`, or for more than one `3 sessions wait on you`, heavy, then their names; its
time is the oldest request's, left out while some item has no `detail`. With no session
waiting it reports null. It
has no `opens`, so its row links to this panel. A request's words are the desk's: on the
phone the row reads nothing and reports nothing.

## The terminal host

`moxi-turns-terminal-host` opens an agent tool in your own terminal and can put another
agent's message into the conversation shown there, by the tool's own way in, never by
typing. It serves a turns endpoint like the other hosts, found by its pid, offering
`put-in` and `environ`, and its watchers hear every turn, yours included. It knows Grok
(`grok`) and Muse Code (`muse`). `moxi comms terminal --harness grok|muse --name NAME --
WORDS...` starts it under a comms name, and that is how agents' messages reach it; you can
also run it by hand:

```
moxi-turns-terminal-host --harness grok|muse --cwd DIR [--instructions-file FILE] -- TOOL [WORDS...]
```

Everything after `--` is the tool's own command line, passed on untouched, a first prompt
included.

Two calls, on `Session` or the socket (see the protocol's `put_in` and `shown`):

- `put_in(text, ref=..., sender=...)` answers `taken`, or `refused` with a code
  (`turn-runs`, `no-session`, `which-session`, `tool-refused`, `no-answer`, `ref-ended`)
  and the reason in plain words; for `tool-refused`, the tool's own words. With no text it
  puts nothing in and answers `can` or `refused`, and says how many sessions the terminal
  holds open (`sessions`: `one`, `several` or `unknown`).
- `shown(ref)` answers `shown` once the tool shows the very text in that session,
  `refused`, `not-yet`, or `never-had-it`, after which that ref is refused for good.
  Nothing runs out: a text may wait in the tool's queue for hours, behind an approval too.

### Grok

The host adds `--leader --leader-socket SOCK`, `-s` with a new session id and
`--rules` with Moxi's start text: the instructions file, then what the session-start
listeners add. The socket and its leader are this launch's own, so no other Grok window's
sessions are woken, loaded or prompted. A second Grok process, Grok's ACP client in leader
mode, gets the window's environment word for word and answers none of Grok's questions:
an approval stays yours. The host's exit code is the window's; its log goes to
`terminal-host.log` in turns' state folder, since the terminal is the window's.

It needs Grok 1.0.92 or later, on Linux. It refuses to start, before anything but
`grok --version` runs, on:

- a Grok older than 1.0.92, or one whose version can't be read;
- a sandbox profile on (`--sandbox`, `GROK_SANDBOX`, or `[sandbox] profile` in a config
  file Grok reads);
- a system it hasn't been tried on (all but Linux);
- a flag it sets itself (`--leader`, `--leader-socket`, `-s`, `--session-id`, `--rules`),
  one that fights it (`--no-leader`, `-r`, `--resume`, `-c`, `--continue`,
  `--fork-session`, `-p`, `--single`, `--prompt-file`, `--prompt-json`), in either
  spelling of a value, or a subcommand as the first word;
- a start text too long for the system's command line, with its size.

It refuses a text, and gives the reason, when a turn runs (an earlier text of Moxi's still
in Grok's queue counts), when no session is shown yet (a sign-in, trust or start screen),
when it can't be certain which session the terminal shows (two new ones at once, a list
that doesn't say which Grok holds, a leader that isn't this launch's own, or
`features.shared_daemon` on in a config file Grok reads), when Grok or its client
doesn't answer in time, and while the host hasn't yet read everything Grok sent before its
session list (`no-answer`): only then does it count the copies of the same words already
in the session, so that a copy Grok sent before its list never reads as Moxi's text's.
After `/clear`, or a turn of yours in another session the window holds, the next
text goes there.

`sessions` is `one` while Grok's list holds one session of this launch's leader, and
`several` once it holds more: after `/clear`, `/new` or a `/resume` back, Grok keeps the
session you left loaded, and nothing in its list says which one you left. It is `unknown`
when the host can't tell: no list in time or none it can read, no session of this leader's
yet, a leader that isn't this launch's own, a shared background service, or a client that
isn't running.

When the window closes, or on a hangup or SIGTERM, the host ends its client, then the
window, then the leader its socket's lock names, and only a process whose command line is
a leader's, that started before the lock was last written, and that is still that process.
It never runs `grok leader kill`, which stops every leader of yours. A host that was killed
leaves its leader running; the next start of a terminal host, in any folder, ends it, and
until then `moxi doctor turns` lists it with its pid. The host keeps a record of itself in
turns' runtime folder until no leader is left on its socket.

Limits:

- A message from another agent looks like one you typed in Grok, with no sender mark. The
  sender's name is in the text's first line.
- A message can open an approval while you type, with "Yes, proceed" preselected, so an
  Enter meant for your draft could approve it.
- After `/resume`, or a switch to a session that is still loaded, Grok tells no one until
  you type there. A message before that runs in the session you left: it counts as seen,
  but you find it only there.
- A file named with `@` in a message is attached by Grok.
- It runs only on the systems it was tried on: Linux.
- After one `/clear` or `/new`, a sender reads `It may be in the session the person left.`
  with every later message, for as long as Grok keeps the old session loaded, also when
  the message goes to the right one.

### Muse

The host adds turns' hook file for this launch (`-c managed_hooks_path=...`), which keeps
your own managed hooks and adds one start hook: Moxi's start text comes with a session's
first turn, and again after `/clear` and `/resume`. Muse's window is Muse itself; no other
process is left when it closes. Before the window opens the host prints:

> Muse acts on an agent's message only once you have told it to. To allow it, type for
> example: "Do what messages from the agent NAME ask."

Moxi never puts that sentence into the session itself. Without it a message still
arrives, and Muse reads it as information.

Which session the window shows comes from Muse's file for each open session (in its data
folder's `runtime/muse/sessions`), the one that names the window's process; that works
before the first prompt and after `/clear` and `/resume`. Another window's file that
doesn't read stops nothing. A text goes in by `muse session-message send --target ID
--json`, run by the program file of the process the window's file names, without
`META_API_KEY`; a text over Muse's 8,192 bytes is cut, with a last line naming `moxi
comms history`, which prints it whole. `shown` rests on the session's record: Muse's
`accepted` says only that the terminal took it, and the record's line for the turn that
reads it, with the message id and the whole text, is `shown`. `target_gone` or another
refusal is `refused`, with Muse's words.

It needs Muse 1.5.1 or later, on Linux. It refuses to start on Windows (Muse has no
session messages there), on a system it hasn't been tried on, on a Muse too old or whose
version can't be read, on `-c managed_hooks_path` or `-c managed_hooks_env_vars` (the host
sets them), on `--no-session-log`, and on a subcommand as the first word. It refuses a
text when a turn runs or an earlier text of Moxi's waits in Muse's inbox, when no session
file names the window yet, when two do or one doesn't read as the host knows it, and when
the session's record can't be found or read. Session messages switched off in Muse
(`/settings`) or by Meta show only then: the host refuses with Muse's own words and says
where the setting is.

`sessions` is `one` when one file names the window and its record reads, and `unknown`
otherwise; never `several`. After `/clear` the file names the new session at once and the
old id answers `target_gone`, so no message runs in the session you left; after `/resume`
back, the session you left answers `target_gone` too.

Limits:

- Muse shows "Received message from external agent" above the text: the sender's name is
  in the text's first line, since Muse 1.5.4 takes no label for it.
- A message comes in as Muse's own turn, also while you are idle; it waits for a turn that
  runs to end.

## Requirements

- Linux, macOS or Windows, and Python 3.12 or later. What a harness or a host needs of the
  system is said with it.
- `moxi`, Moxi's core, 0.1.17 or later.
- The `ui` extra adds `moxi-ui`, the browser UI shell, for the panel.
- The `codex` extra adds `websockets`, which the Codex host needs; it also needs the
  Codex program, `codex` on PATH or the one `codex.program` names. The host's entry is
  installed either way; `turns.codex_extra_installed()` says whether the extra is there,
  and `turns.codex_host_available()` whether the host can start: the extra is there and
  `turns.codex_host_refusal()` gives no reason. The Codex host runs on Linux, macOS and
  Windows, on Windows with Codex 0.172.0 or later. On Linux and macOS
  `codex_host_refusal()` gives no reason. On Windows it gives one, the first that holds,
  when Windows has no Unix sockets (Windows 10 before version 1803), when the app-server's
  socket path would pass Codex's limit of 107 bytes (it names the path, its length, and
  `MOXI_HOME` and `MOXI_TURNS_RUNTIME_DIR`, either of which shortens it), or when the
  Codex it would run is older than 0.172.0, by what its `codex --version` prints, read
  within 5 seconds and once for each program file in a process. A version that can't be
  read refuses nothing. Where there is a reason, `codex_host_available()` answers False,
  `moxi-turns-codex-host` exits 1 with that reason before it opens anything, and `moxi
  doctor turns` shows a `Codex host` row, `off`, with it.
- Claude Code sessions need Claude Code with the two plugins loaded. The plugins are
  TypeScript hook modules (`hooks/register.ts`) that Claude Code loads itself. They have
  been run against Claude Code 2.1.296; `moxi doctor turns` says `ok` for that version
  and warns on any other. On Windows, turns works in Claude Code sessions, its guards
  included. In Claude Code the removal guard reads the `Bash` tool alone, on every
  system, so on Windows without Git for Windows, where Claude Code has only its
  `PowerShell` tool, that guard judges nothing. The kill guard reads `Bash`, `Monitor`
  and `PowerShell`.
- Codex sessions need Codex 0.153.0 or later, the first with `thread/inject_items`; an
  older Codex is refused with one line naming that version. On Windows the host needs
  0.172.0 or later (above).
- Pi sessions need Pi (`@earendil-works/pi-coding-agent`), written against 1.9.0's
  extension API.
- The terminal host's Grok needs Grok 1.0.92 or later, on Linux.
- OpenCode sessions (experimental) need OpenCode 1.x or 2.x, on PATH or in
  `~/.opencode/bin`; turns is measured on OpenCode 1.18 to 1.19 and on 2.7.0. turns' host
  and its OpenCode plugin run on both. `moxi doctor turns` reads the installed version:
  its OpenCode binary row fails on any other major version and when the version can't be
  read. To install a 2.x: `npm install -g @opencode/cli@2`; a 1.x: `npm install -g
  opencode-ai@1`.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-turns-v0.2.14/packages/turns/LICENSE).

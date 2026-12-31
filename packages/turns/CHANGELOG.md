# Changelog

## Unreleased

- OpenCode 1 and 2 compact with a window open and leave its prompt box alone.
  Moxi refuses clear with `draft` because it can't read what you typed in the
  window. Use `/new` there or launch with `--no-window` to clear through Moxi.
- OpenCode 2 reports a failed compaction when its server exits before compaction ends.
- **Clear and compact on OpenCode 2.** With no window, Moxi's clear creates and follows
  the new session. Mail handed in during the clear goes to the new session.
  Compact posts OpenCode 2's compact route with
  no model and ends with `Ready(compact)`, or fails with OpenCode's words. The listeners'
  text at a clear, a followed `/new` or a compaction waits in the inbox as one synthetic
  item of turns' and goes in with the person's next prompt, or in front of the host's
  own post when that comes first. The plugin's `execute.after` hook brings the
  after-tool rows' text to OpenCode 2, and `tool_points()` reads the placed plugin there
  as on 1.x. The `session` answer on 2.x carries `cache_source`, from `opencode debug
  paths`, and `agent_model`, from the host's own server; `moxi_turns.opencode` names
  `database_of` and `agent_model_2`, the readers of both.
- **The OpenCode host runs OpenCode 2.** It reads `opencode --version` before each
  server start and speaks 1.x or 2.x by the major version; any other major, and a
  version it can't read, is refused before a server starts, with the way on. On 2.x it
  checks the server's `/openapi.json` once, refuses one that lacks what a session needs
  and turns off a feature whose route is missing. Each delivery keeps one id, marked as
  turns', for its whole life and is queued behind the person's own prompt; the host reads
  OpenCode's inbox at a load, at each execution's end, after a lost server and when it
  gives a delivery up, so mail reported lost never runs later and none runs twice. With
  no window a refused permission carries a message, so the model goes on; a window
  follows `/new` and a fork made in it.
  A server that exits before it listens is reported with its last lines, the password
  masked. The doctor's binary row reads `ok` for 1.x and 2.x.

## 0.2.14 (2026-12-30)

- The OpenCode 2 host reconciles an unanswered or failed inbox delete before settling
  its mail or held prompt, and follows the event stream when status reads fall behind.
- **The OpenCode host runs OpenCode 2.** It reads `opencode --version` before each
  server start and speaks 1.x or 2.x by the major version; any other major, and a
  version it can't read, is refused before a server starts, with the way on. On 2.x it
  checks the server's `/openapi.json` once, refuses one that lacks what a session needs
  and turns off a feature whose route is missing. Each delivery keeps one id, marked as
  turns', for its whole life and is queued behind the person's own prompt; the host reads
  OpenCode's inbox at a load, at each execution's end, after a lost server and when it
  gives a delivery up, so a delivery it reported lost never runs later and it runs none
  twice. After a turn that was cut off or lost, comms may still send the message again, as
  a new delivery. With no window a refused permission carries a message, so the model goes on; a window
  follows `/new` and a fork made in it. Clear and compact are not offered on 2.x yet.
  A server that exits before it listens is reported with its last lines, the password
  masked. The doctor's binary row reads `ok` for 1.x and 2.x.
- The OpenCode server no longer stays behind when its host ends, on Linux, macOS or
  Windows, however the host ends: the server and what it started are ended right after it.
  Before, only Linux ended the server when its host was killed. A server that can't be tied to its host is not started.
- A first OpenCode launch waits while OpenCode installs its plugins' packages, up to 15
  minutes, and says so in its terminal after 5 s. Before, the launch gave up after 10 s
  and the next one began the install again.
- The terminal host hears a turn you type in Grok right after `/clear`. Before, it could
  miss that turn's start and end.
- turns' Codex host runs on Windows, with Codex 0.172.0 or later. `codex_host_refusal(env)`
  says why it can't start on a system, or None: on Linux and macOS always None; on Windows
  a reason when Windows has no Unix sockets, when the app-server's socket path would pass
  Codex's limit (with the path, its length and the settings that shorten it), or when the
  Codex it would run is older than 0.172.0 (by its `--version`, read once for each program
  file in a process). `codex_extra_installed()` says whether the `codex` extra is there,
  and `codex_host_available()` is the extra with no reason. Where there is a reason,
  `moxi-turns-codex-host` exits 1 with it before it opens anything, and `moxi doctor turns`
  keeps the extra row `ok` and adds a `Codex host` row, `off`, with the reason.
- The `session` answer of an ACP host carries `agent_version`, the version the agent
  reported of itself in its `initialize` answer, when it reported one.
- The `session` answer carries `cache_store`, the kind of store the session is kept in,
  when the harness names one (`opencode-2` for an OpenCode 2 session). A reader compares
  it with the stores it can read; the answer never says what a reader can do.
- Claude Code gets `/previous`: the session this one replaced, read-only in Claude Code's
  panel at its end, one page of at most 80,000 characters at a time, with "Earlier
  turns" and "Later turns"; typed again it closes. It is registered where sessions is
  installed, and its plugin, `moxi-turns-previous`, is installed and loaded only on
  Claude Code 2.1.351 or newer.
- `tracker` joins the shipped `start.order`, last. A list you set is yours: the
  tracker's first install in a home adds it there once, and says so.
- For a Codex window opened by the launcher with seat instructions, `/clear` gives
  those instructions in the new thread's start context.
- Opening a turns endpoint clears relaunch request files older than a day. Claude
  Code's `/relaunch` reports launcher timeouts and unreadable replies directly.
- Claude Code's `/relaunch` passes a terminal request to turns. Interface 22 lets the
  launcher read that request and the command names the launcher version it needs.
- A start row may answer `PartedText(text, parts, instead)` (interface 21) for a text
  that repeats what other packages' lines say. The text gets the room plain text gets;
  after the room is shared turns takes out the piece of each package whose line stands
  in the block of that start, and puts the row's sentence once where the first piece
  stood. A package with no line in the block keeps its piece.
- **A package you left off `start.order` speaks again.** A start now asks every
  installed package's `start` row, on the list or not: the list sets the order, a
  listed package keeps its place and the others follow by name. If you set your own
  list and left a package out, by accident or on purpose, its start text comes back
  until you name it in the new setting `start.left_out`
  (`moxi config set turns start.left_out --add machines`). No setting of yours is
  rewritten, and the shipped list is unchanged. A file or a `run:` program is still on
  only while the list names it, and so are fleet's text and turns' own line with the
  session's id, whose rows carry the new option `listed_only`. Update fleet together
  with turns: an older fleet has no `listed_only`, so beside this turns its text comes
  by itself for a session launched as the fleet lead on a computer whose list leaves
  fleet out.
- `start.left_out` lists the names whose start text no session on the computer gets.
  `start_text_off(env)` returns these names together with the ones a launch stamped, so
  comms' instructions file, memory's reminder at each prompt and every other caller
  follow the setting with no change of their own.
- A package can give one line at a start in place of a text. A constant line is announced
  as `START_LINE` and read from the announcement; a line that depends on the session is
  a `start` row's answer `Line(text)`, which turns exports beside `KeptText` at
  interface 20. turns writes the lines as one block under the header
  `Moxi packages here (moxi help NAME lists a package's commands):`, with the plain
  text an unlisted package gives beside its line indented under it.
- The start's room goes to the list first. Kept text is whole as before, the listed
  entries share the room exactly as before, and what comes by itself takes what they
  left: unlisted packages' texts, then the lines, then the facts under them. A last line,
  `[turns: no room for <names>; moxi help NAME shows each]`, names each package that
  got no room or lost its line.
- A new guard, `turns.own-pane-keys`, is on in every session with no setting: it refuses
  a shell command of an agent that sends keys or text to its own session's pane (tmux's
  `send-keys` and `paste-buffer`, WezTerm's `wezterm cli send-text`), since keys typed
  there read as the person's. A command aimed at another pane runs. It covers Claude
  Code's and Pi's shell calls, not Codex's or OpenCode's, and does not run in a Claude
  Code cloud session. `moxi config set turns guards.own_pane_keys_allowed true` turns it
  off for sessions started after that. The README says what it cannot catch.
- Guard judges can use `read_only_command` to recognize commands that only read the
  paths they name and `connected_tool` to read the server and tool name of an MCP call.
- A guard may say `cloud_carried = False` (interface 19): `cloud_guards` then leaves it
  out of a Claude Code cloud session's guards, modules, settings and expectations, and
  the guard does not run or count against the seal inside the session. The default
  True carries a guard as before.
- The doctor's rows for Codex, OpenCode, Grok and Pi say what is wrong in one sentence.
  Where one command repairs it, that command is separate from the words. A policy that
  lets Grok run managed hooks only still has no command: the words say to ask whoever
  manages the policy. A Codex config file on record that cannot be read is named in the
  words, with the install command left out, because the file has to be readable first.
  An unreadable turns setting keeps that error's own fix beside the sentence.
- The Grok hook setup message explains that Grok asks about new folders when you run
  it by hand. Moxi's terminal, slot and headless launches trust new folders for one run.
- A new install turns on the removal guard without asking. Updates keep your guard
  settings. The install list names the harnesses with turns' hooks in place.
- The doctor describes turns' warnings and failures in plain language and shows repair
  commands separately from the steps in words. Guard repair commands keep paths with
  spaces or backslashes intact. The module's short line is
  `drives a session's turns on any harness`.

- Interface 18 takes the launch's harness as a required argument to
  `rounded_tokens(chars, harness)` and uses it throughout the start estimate.
- The doctor runs harness probes side by side and shares version and plugin-list
  answers within one run. A probe that misses the deadline gives its own retry warning.

- `moxi_turns.codex_hook_trust(file, event, group, handler=0, env=None)` says whether Codex
  runs one hook of your own, from Codex's files alone: trusted, untrusted, changed since it
  was trusted, switched off, every hook switched off, or not there. This is interface 17.
- Live sessions retries the asks read on its minute timer while visible. A failed asks
  read leaves already shown requests counted on Home, with their words and times hidden
  until a good read. A queued read is dropped if all requests have since closed.

- A Claude Code session that waits on a permission prompt or a question now shows on Home
  and Live sessions as an ACP session does: Home counts it and names what it asks, its
  Home fact says it waits on you, and its Live sessions row is in the waiting group with
  the ask's time and words. Whether a session waits comes from its `asks`, and what it
  asks from `/api/asks`, read when a list names an id the page holds no record of; until
  that read is in, the session waits with no words, so a second ask never shows the
  first one's. Where `asks` is null, as on a turns from before the field, the pages read
  `/api/interactions` and the facts' count as before. The phone reads neither.

- The Claude Code runner, 0.3.22, keeps only the real request when a permission wait
  gains one and formats its input after the guards and other hooks have decided.
  The desk keeps watch changes that arrived during an asks read, and a dropped
  runner report owes a fresh snapshot even when no asks are open.

- A Claude Code session's open permission prompts and questions are now known while they
  wait on the person. The runner, 0.3.21, keeps them from Claude Code's permission
  requests and its state, which it hears on Claude Code versions that have the
  `session.state` event, and reports the whole set as `asks`; the endpoint offers
  `interactions` for Claude Code, with records that have no options and no schema, since
  each is answered in Claude Code's own window. The desk reads them at the new
  `/api/asks` and in each session's new `asks` field, which the phone gets as null.
  `/api/interactions`, its topic and `facts.interactions` hold only what Moxi can answer,
  so the phone gets nothing of these, and `facts.interactions` stays null for Claude
  Code. The guards judge every call as before, and the runner still loads on a Claude
  Code without the event, where nothing opens.

- Start preview requests omit launch settings from their repr, keeping inline
  instructions out of it.
- The start count skips invalid Windows instruction paths. Claude Code's count strips
  comments in a single pass, handles inline backticks, and recognizes the same user
  instruction directory when the home and project paths differ in case.
- The start count says what the tool reads of the person's own at each start:
  `StartCost.own_files`, an `OwnFiles` of `OwnFile`s, lists the instruction files
  (`CLAUDE.md`, `AGENTS.md` and the like) Claude Code, Codex or OpenCode reads for the
  launch's folder, each with its path, scope, characters and rounded tokens, and what is
  not known as reasons and gaps. It stands outside the rows, the total, the room and
  `at_least`; `as_dict()` gives it under `own_files`. The search reads files alone and
  holds no text. This is interface 17.
- The page's reads of a session's chat and options answer 422 with `refused` where the
  session doesn't offer them, such as one in a terminal, in place of a 500 and a traceback
  in the log.
- A read of an open chat that answers late no longer sets an item back to an older state.
- The phone is no longer sent what a tool printed, which could hold a secret: a chat tool
  row's `content` is null there, as `whole_content` is. It still gets the kind of call and
  its status, your messages and the agent's own replies. The desk is sent all it was.
- Live sessions reports a failed read even when a newer update arrived during the read.
- Home and Live sessions keep the latest request update when a read arrives late.
  Requests follow their owning endpoint even when harnesses return the same session id.
- A session that holds a request open says so on Home and on Live sessions. A new Home row,
  `asks`, counts each waiting session once at `needs` 20, names it and says what it asks
  (`asks: git push`, or `has several requests`) since when, a second after the request
  opened. turns' Home facts say `waiting on you` with the request's time and `yours: true`.
  On Live sessions a waiting row's time is its oldest request's, no longer its turn's
  start, and its news leads with the request. The phone gets none of these words.
- The start count: `start_parts(PreviewRequest(...))` asks each package's preview in the
  new group `moxi.turns.start_previews` what it would give an agent at its start
  (`StartPart`s of text, tools and skills), and `start_cost(parts, off=(), reached=True)`
  gives one count of it, `StartCost`: a row per package (`StartCostRow`), the total in
  characters and rounded tokens (3 characters a token on Claude Code and 4 on other tools),
  whether it is a lower bound, the room and how much of it is used, and what comes later.
  Counting starts no agent, calls no listener, runs no program, writes no file and logs
  nothing; its answer holds no text.
  turns' own preview is its session id line. At the end of each start turns records each
  entry's sizes, never its text, in `start-sizes.json` in its state folder, which the
  count reads for an entry with no preview. A start's text and log lines are unchanged.
  This is interface 16.
- The phone is no longer sent a tool's input in other words. Before, only the raw input was
  hidden, and the same command, with any secret in it, could reach the phone in a permission
  request's title and option names and in a chat tool row's title, paths and edit diffs. Now
  the phone gets the kind of call and its status. The desk is sent all of
  it, a call's content in full as `whole_content` where `content` leaves some out.
- A session can go without the text of some start entries: a launcher stamps their names in
  `MOXI_TURNS_START_TEXT_OFF` (`START_TEXT_OFF_ENV`, read by `start_text_off(env)`), and
  turns drops their answers at each start, resume, clear and compaction, before the room is
  shared. The entries are still asked, run and waited for. `start_plan` takes the names as
  `off` and lists them under `skipped`. This is interface 15; without the stamp nothing
  changes.
- The Live sessions panel is drawn in ui's kit: a header with the title, a summary line of
  the groups' counts and `Settings › turns`, then one table with the columns Session,
  Where, State, News and Harness, each group a heading row with its count. A row's
  chevron opens it in place, in place of `Open` and `Close`; a narrow table drops Harness,
  then Where, and at 720 px and under a row is a stacked card. A row's state carries a
  mark, and a problem row's problems stand on a line under it. A busy agent's own
  description is no longer on the row, only in the opened row's `Agents` line, and the
  opened row adds `Where` for a launch. A failed read or scan is a failure notice, and no
  session is ui's empty state. What the panel reads is unchanged.
- On Windows the Claude Code runner, 0.3.20, starts the endpoint, so turns works in
  Claude Code sessions there. It takes an absolute command in Windows' form (a drive letter
  with a slash of either kind, or two backslashes first), names Claude Code's process with
  `--claude-pid`, waits up to 12 s for the endpoint's first line where it waits 2 s
  elsewhere, and up to 6 s for the first start text of the endpoint's life where it
  waits `listen.wait_ms` (a `listen.wait_ms` you set stands there too), and at a
  session's end asks the endpoint to settle a report it holds, within
  the hook's limit, but not at a clear, a resume or an unload. Linux and macOS keep their
  behaviour. On Windows `moxi doctor turns` adds `claude session socket`, a fail with the
  reason when a trial listen through the endpoint's code fails. The guards refuse calls
  in Claude Code sessions there too; the removal guard reads Claude Code's `Bash` tool
  alone, as on every system, and the kill guard `Bash`, `Monitor` and `PowerShell`.
- `moxi-turns-ping --guards-only` starts faster: it reads whether a guard runs only for the
  guards that could cover the call, and loads a Codex host's code only when its environment
  names a host. It imports the judges the call needs before their time starts. A module's
  guard file may name, in `LOADS_FIRST` beside `GUARDS`, a function that imports what a
  guard's judge imports as it judges. The imports have until shortly before the check's
  answer is due; then every guard the call needs is asked, one whose modules are still
  loading breaks at its own bound and its `on_error` decides, the others judge the call, and
  the log names the guard that was still loading.

## 0.2.13 (2026-12-24)

- On Windows the Claude Code endpoint ends with the Claude Code process `--claude-pid`
  names and when nobody reads its leg, settles a held report at `/report/session-end`, and
  sweeps once after it starts. Endpoints there hold their life lock too, and a sweep
  clears a dead one's directory, moved `mod.sock`, life lock file and pipe lock files.
  Nothing starts the endpoint on Windows yet.
- turns' `session-facts` gives each session's fact for Home a `since`, an ISO time: the
  open turn's start while it works, the end of its last turn while idle. A session with
  neither known has no `since`. It needs the moxi-ui released with it, which reads the field.
- On OpenCode 2, a Cancel of a turn the agent began by itself says in the chat, in one
  line, that OpenCode's own work may go on and that Release ends the turn: `session/cancel`
  ends only a prompt in flight, and on 2.4.5 the agent ran its next commands after it. The
  line is a `moxi` chat item with `event` `goes-on`, given once a turn, at its first Cancel.
  A turn a prompt began, OpenCode 1 and every other harness are cancelled as before. A
  profile says this with its new field `cancel_spares_own_work`.
- Text handed to a session on turns' headless Claude host (a delivery, a steer, or text
  sent through `/api/send`, `/api/next` or `/api/interrupt`) reaches Claude Code as plain
  text: it runs no command or skill and attaches no file it names. A text that starts with
  `/` goes in under a line naming its sender. `moxi doctor turns` has a
  `claude transcript mark` row for it.
- The removal guard refuses a command over 65,536 characters whose text mentions a
  directory change, a removal and a `*`, without reading its heredocs apart, and says to
  write file content with the file-writing tool or to split the command.
- The reader the shell guards share takes time in step with a command's length.
- The kill guard (`turns.kill`, switch `kill_guard.enabled`, off by default) refuses a shell
  command that would end the session manager, the login, another session or a process the
  session did not start. It covers the shell tools of Claude Code, Codex, OpenCode and Pi,
  for main agents and subagents. A target known only when the command runs is refused,
  apart from an unreassigned `$!`, and so is a call the guard can't check within two
  seconds. `moxi install turns` asks about it, suggesting no.
- On Windows, a Claude Code session's endpoint can serve its Unix socket, through Winsock
  (Windows 10 version 1803 or later). It refused at its start there before.
- Once turns' hook is in Grok's hooks folder, Grok's terminal asks once in each new folder
  whether you trust it, if you had no hook of your own there before. A Grok session already
  open isn't judged by the hook until you restart it or press `r` in Grok's `/hooks`.
- The run-limit guard lets every call through in a session whose environment has no
  `MOXI_TURNS_RUN_LIMIT`, also when the guard is on `guards.run`, where it refused every
  call before; a stamp that is there and doesn't read (empty, blank or broken) still
  refuses every call. `moxi doctor`'s rows for the run-limit and tool-list guards, which a
  launch turns on, say so and no longer offer `moxi config set turns guards.run --add`.
- On Grok Build over ACP, text a guard adds to a call it allows, such as the worker
  ceiling's warning, reaches the model. Grok drops what a hook before a call adds, so turns
  gives the text with its answer after the session's next call that ran.
- Programs start with the environment the command was given.
- An ACP request's record names the host's live session as `session_id` and the subagent
  that asked as `agent_id`, whichever session id the harness sent, so the Sessions page can
  answer a subagent's request that comes under the subagent's own id, which it refused
  before as no longer live. Grok 1.0.116 sends an MCP server's question from a subagent
  with no mark of the subagent, so that one still reads as the main agent's. A request of a
  session a clear replaced keeps that session's id, as before. The ACP wire leaves a
  response with a string id unread, as Grok 1.0.116 sends for its own skills reload, where
  it ended the session before.
- turns' ACP host sets a launch's `--model` the same way on every profile: once the
  session is open, before the mode and before any prompt, it sets the session's `model`
  option and reads it back from the answer to the set. A harness with no model option, a
  name it doesn't list (but on Copilot, which may not list a model of your own provider),
  and a value read back other than the one asked fail the launch, naming the models it
  offers; so does an answer that gives no options. A late update that still names the
  model before no longer undoes the set (Muse sends one), until the first turn after the
  set has ended or an answer to another call names another model. A pick in the chat's Model
  control now outlives a clear on every harness, and after a clear or a load a model that
  is gone says so in the chat in one line and the session goes on.
- A `chat` read of an ACP host carries at most what fits one socket line. When more
  changed, it carries the oldest changes that fit, its `cursor` is the last one's, and the
  new field `more` is true; the reader asks again from there. The page reader reads on
  until `more` is false, so a long session's live chat opens whole on the Sessions page
  where the read used to fail. An item that alone is over the bound comes shortened and
  marked `cut: true`.
- An ACP host's live chat keeps only the latest state of each item, so a long answer
  that streams in small pieces no longer fills the host's memory with a copy of the
  answer so far for every piece. A `chat` read gives each changed item once, at its
  latest state, as the contract always said; it used to give every state in between, so a
  first read of the Sessions page's live chat failed, and showed an empty chat, after an
  answer of about 10,000 characters.
- The guards' Grok rows also name the tools of the `cursor` tool set, which Grok's agent
  type can pick: the removal guard covers its `Shell`, no-nested-agents its `Task` and
  question mode its `AskQuestion`, beside Grok's own `run_terminal_command`,
  `spawn_subagent` and `ask_user_question`. Grok's hook names `Shell` and `Task` from the
  next `moxi install turns`. A tool set that brings other names still passes the guards.
- On Windows, turns' page asks `claude` whether a session started by hand runs with
  turns, and ends that `claude` and anything it started once the time limit passes.
  It used to give no answer there.
- Pi's endpoint on Windows refuses at its start because Pi's extension runs in Node, which
  can't open turns' Unix socket there; its `failed` line and the README say so.
  `pi_leg_available()` is false on Windows. A Claude Code session's endpoint whose
  directory can't be made ends with a `failed` line saying why on every system.
- Antigravity: the text `manage_task` types into a running shell (`send_input`) reaches
  the guards as the call's `command`, and the session's answer names the guards it runs
  (`Session.guards`) once Moxi's hook was heard from the session open now, on the agy
  version turns read its tools from.
- A module's guard switch is read from the module's announcement and settings alone, so
  loading the guards no longer imports each switched module's whole API. A module whose
  API doesn't import now keeps a guard on that its switch turns on, where it read off
  with a problem before: the guard judges as always when its judge imports, and breaks by
  its own `on_error` when it doesn't. `moxi doctor` still names the module. A refusal for
  a judge that doesn't import now also says how to go on: repair or reinstall the module
  (or fix the guard's file), or the command that turns the guard off. `moxi cloud
  script`'s read of the modules' settings goes the same way.
- A Codex window that is closed or killed just after it opens, while the host's launch
  is still finishing, ends the session as any window's end does: the host exits 0 and
  logs why the session ended. It used to say the launch failed ("the Codex endpoint
  opened but could not be found") and exit 1.
- A module's guard file may name guards in `LOG_ONLY_BREAKS`, beside `GUARDS`: when such a
  guard can't check a call, the agent reads no line about it, on any harness and in a
  cloud session, and the reason goes to turns' log and `moxi doctor turns`. The table's
  entries carry `log_only`; a runner that gets none gives the line as before. Every other
  guard, a file of your own among them, keeps its line, and `on_error = "deny"` still
  refuses. Claude Code's runner and Pi's extension leave out the lines they make
  themselves for such a guard (a failed or late trip, a `match` that doesn't compile
  there) and write the reason to their own log.
- The Claude Code runner is 0.3.19, so that `moxi install turns` updates an installed copy.
  An older copy doesn't pass on whether a person is at the prompt, and `Session.window` is
  None there.
- Antigravity sessions take Moxi's start context and a launch's instructions in
  `_meta.antigravity.systemPrompt.append`, on `session/new` and again on every resume,
  load and clear, never in a prompt. The host prints what it sent and its length, and the
  doctor's new `ACP antigravity start context` row says where it goes and the start
  context's most characters. A profile's `rules_meta_key` may name a nested `_meta` key,
  and its `start_context` and `instructions` take `meta`, for text sent there on every
  open.
- The terminal host knows Muse Code (`--harness muse`, `terminal/muse.py`), on Linux, Muse
  1.5.1 or later: turns' hook file gives Moxi's start text by Muse's start hook, keeping
  the person's own hooks; Muse's file for each open session says which session the
  window shows; a text goes in by `muse session-message send`, cut to 8,192 bytes, and is
  `shown` once the session's record has read it. The host prints, before Muse opens, that
  Muse acts on an agent's message only once the person has said it may. A tool with no
  leader (`HAS_LEADER`) leaves no record or leader to end. `window_argv` takes the host's
  `Start`.
- `put_in` with no text also says how many sessions the terminal holds open:
  `PutIn.sessions` (`results.PUT_IN_SESSIONS`: `one`, `several`, `unknown`), left off the
  wire when not given and never given with a text. Grok says `several` once its leader
  holds more than one session, and `unknown` whenever it can't tell; Muse says `one` or
  `unknown`. turns offers interface 14 for it.
- turns now guards Grok in a terminal: `moxi install turns` places a `PreToolUse` hook
  (`moxi-turns.json` and its `moxi-turns.sh`, or `moxi-turns.cmd` on Windows) in Grok's
  hooks folder that runs the ping with `--harness grok`, naming the tools of every
  available guard, on or off. A guard that takes every tool (`*`), such as usage's worker
  ceiling, is named only while it is on: after turning one on, run `moxi install turns`
  once; until then `moxi doctor turns` names it as a guard the hook's matcher lacks. When
  the ping can't run, a call is refused only while the guards record says a refusing guard
  was on. Each refusal made because Moxi's guards can't run names the one file to delete
  first, and deleting it works at the next call, in an open session too. Grok's ACP
  host sets `MOXI_TURNS_GROK_HOST`, under which only a guard's own refusal stops a call.
  `moxi uninstall turns` takes the hook out, `turns.grok_points` answers the launcher, and
  doctor gains `Grok hook` and `Grok hook runs` rows.
- `Session.window` and `Session.guards` (interface 13): whether a session has a window,
  True only when Claude Code itself said a person is at the prompt, False when it said
  nobody is and for turns' Claude host, None when turns can't tell; and the ids of the
  guards the session runs now, the table it read at its last start, clear or compaction.
  The runner passes Claude Code's `isInteractive` on with each ready, and the `session`
  answer gives `window` and `guards` where they are known; `hello.json` leaves both out.
- Antigravity can run under the shared ACP host (`agy acp`, tested on 1.6.1). A launch
  that names no mode runs where commands, file writes and MCP calls ask. While a
  call-step guard is on, the host adds a folder of its own to the session holding a hook
  under a name new for each launch, so turns' guards judge every call, a subagent's
  included, whatever the mode or the person's settings; the folder is removed with the
  launch, a file edit into it is refused, and a hook file gone or changed is found before
  the next prompt. A steer goes in as a prompt and reads held, then opens its own turn
  without being sent twice or marking an active subagent done; `compact` goes as
  `/compact`. The model, thinking level and mode are set again after each load, resume and
  clear. It gets no per-prompt context.
- `moxi-turns-acp-host` takes `--model`, `--effort`, `--mode` and `--add-dir`. A value the
  agent doesn't offer ends the launch and names what it offers.
- `moxi turns cloud-hook enable --expect -` lets the guards decide in a Claude Code cloud
  session: it places the guards' hook in Claude Code's user settings, and seals the
  expectations on its stdin when the guards, settings and files there match them. `moxi
  turns cloud-hook disable`, and turns' uninstall, take both out.
  `moxi_turns.cloud_hook()` says whether the guards decide in this session, and why not.
- The README says what a guard's judge owes: one that can't check a call raises, and None
  means it looked and lets the call run.
- `moxi_turns.cloud_guards()` (interface 11) reads which guards are on for Claude Code and
  gives a cloud setup script what they need in the session: the modules, each setting the
  guards name, the user's own guard files, and the expectations, a digest of each. It
  refuses, with every reason, a guard that hasn't said which settings it depends on, a
  setting whose path isn't under the home folder, and a machine where no guard judges
  calls before they run. The cloud check compares those expectations, kept as the seal in
  turns' state folder, with what is loaded at each call.
- `moxi-turns-ping --guards-only --harness claude` judges one Claude Code call in a cloud
  session, before it runs (`--point pre`) or when Claude Code would ask the person
  (`--point ask`). It refuses as the guards do. It allows a call only in a cloud session
  whose guards are sealed as they were set up, when every guard that covers the call
  judged it and let it through. A refusal stands whatever the other guards do after it,
  also when one of them holds the check past its time. At the ask step it refuses or gives no answer. What Codex
  and OpenCode get is unchanged.
- `moxi_turns.guards.SETTING_KEYS` names, beside `GUARDS`, the settings each shipped guard
  depends on. Another module's file of guards may hold the same name; a turns that
  doesn't know it never reads it.
- The ACP host writes plain, through the core's `moxi.mentions` and a lookup on the
  session's folder, each file Grok Build would attach for an `@` before its name in a
  delivery, a steer and the context of a first prompt; what you type on the Sessions page
  goes as typed. A name it can't look up is written plain too. It needs a core with
  `moxi.mentions`; with an older one, each text goes as given.
- A guard that names one name of an OpenCode tool covers it under both, on every version:
  `bash` and `shell`, `task` and `subagent`, and `apply_patch` and `patch` (`TOOL_NAMES`,
  `tool_names`). A guard that names only `shell`, only `subagent` or only `patch` now covers
  1.x's `bash`, `task` or `apply_patch`, so it needs
  turns' OpenCode plugin there too, and a launch without the plugin is refused. A guard
  naming a tool OpenCode doesn't list is named at launch and by `moxi doctor turns`. On
  OpenCode 2 the host sets a forced ask under that version's permission name, read with
  `opencode --version`, and refuses a launch whose `initialize` reports another major
  version; waits, with the session open and unannounced, for the plugin's mark until the
  start's deadline; and answers a subagent's forced ask only where every agent of the
  session allows the whole permission and every guard judged the call. It reads the agents'
  rules there from `opencode --standalone debug agents`, since 2.x has no `agent list`, and
  gives an edit's and a write's path, `path` on 2.x, to guards as `filePath` too. A guard
  that matches a field 2.x's requests don't carry is named at launch and by the doctor.
- A Grok Build session names itself `moxi` to Grok, so an "always allow" given in Moxi is
  saved apart from Grok's own terminal (those saved before still apply); takes the start
  context and the instructions as its rules on a new session and a clear; opens in the
  launcher's `default`, `auto` or `bypassPermissions` mode; asks you an MCP server's question,
  Grok's plan approval and whether to trust a folder whose MCP servers and hooks would run;
  and offers `stop-shells`, which stops the old session's background tasks on a clear, and
  refuses that clear when Grok's list of them can't be read. The
  host refuses `--needs-guards` in Grok's `auto` and `bypassPermissions` modes.
- `moxi-turns-terminal-host` opens Grok (1.0.92 or later, on Linux) in your own terminal
  and puts another agent's message into the conversation shown there by Grok's own way in,
  never by typing, under the new capability `put-in`: `put_in` answers `taken` or
  `refused` with a code and a reason, and `shown` says from Grok's evidence whether the
  text showed. turns' interface 12; the socket protocol stays at version 2.
- Interface 10 adds `OLD_CODE_LINE_ENV` (`MOXI_TURNS_OLD_CODE_LINE`), a per-launch stamp
  with the line a launcher wants an old session's main agent to read. Once the process's
  held code reads old, turns gives it with the next prompt answer or main-agent tool
  result, never to a subagent, opening no turn and waking nobody, and names the floor row
  `turns.old-code` at 0 while it is owed. It counts as given only once its answer went
  out: a lost prompt answer puts it back. A session still old two hours later is given it
  once more, never a third time; one started inside another agent's session drops it.
  The `session` answer's `code` gains `asks`, and `asked` lists the times it was given;
  `moxi doctor turns` says whether an old session holding a line will be asked, was
  asked, or was asked twice.
- The Sessions page's live chat no longer misses what changed before turns' page server
  began to watch the session: once its watch is live, the server reads an open chat's
  changes since its last read, so a message delivered in that moment shows with the rest
  of its turn.
- A Codex that Moxi started keeps its live terminal with a guard on. With a shell-command
  guard on, Codex's guard table ends with the plain-shell check (`turns.plain-shell`),
  which refuses a call that opens a plain shell and tells the agent to run each command
  directly, over ACP, under turns' Codex host and through the guards-only ping. It is there
  too whenever turns can't tell what is on, and says nothing in a Codex started by hand.
  Codex calls no hook for text typed into a program that is already running; a guarded ACP
  launch and the doctor say what no guard sees. The removal guard's install question and
  setting say that a Codex Moxi started can't open a plain shell while it is on.
- The doctor's `ACP copilot borrowed hooks` row names the project's `.claude` settings files that
  hold Claude Code hooks, which Copilot runs in a folder it trusts with no per-run switch to
  stop them, and the events they hook.
- `moxi doctor turns` no longer warns about the own settings of a harness that isn't installed here;
  a row that would warn reads `off` there and says so.
- On an OpenCode that reports a 2.x version, work OpenCode begins by itself after a prompt
  has ended opens a turn the Sessions page can release, once 500 ms have passed since the
  last turn closed; Cancel is sent to it, but ends it only where it waits on a permission
  request, and a message sent only if the session is idle is refused until the turn is
  released. A subagent is listed from the call that starts it, a subagent's call still
  open when its prompt ends or the turn is released reads `unknown` and stays the
  subagent's for a later request that names it, and a question that names no call goes
  under the one subagent whose title starts it. Any other version works as before.
- The Turns page shows a name typed with `/rename` in an idle Claude Code session within
  about two seconds. It took up to 30, until the session's next timed read.
- `touched_files` reads a Copilot `Write` and `Edit` from `path` and `file_text` or
  `new_str`, and a Muse `write_file` and `edit_file` from `path` and `content` or
  `replace`.
- On Windows the shell-path reader (`shell_paths`) reads a Git Bash drive path in an `sh`
  command (`/c/Users/...`) as that drive's (`C:\Users\...`), as Git Bash does, so the
  guards and checks built on it see a call that names a protected folder that way. A
  bare `/c` is still read as before, since it is far more often `cmd`'s switch.
- The held-code reading compares the plugin file the harness loaded: Claude Code's runner
  and Pi's extension name their own file to the endpoint (`moxi-turns-endpoint
  --plugin-file`), so a session's plugin copy reads as old only when a restart would load
  a newer one. With no file named, the placed copy counts as before.
- An ACP profile now says whether tests showed its guards see every call with its prompts
  off (`prompts_off_proved`) and which launcher modes ask nobody (`no_ask_modes`), and
  `acp_call_guards` names the call-step guards an ACP host would load for a harness. The
  launcher reads them, through interface 9, to let an unattended launch run with prompts
  off. No profile is proved yet, so every harness keeps its prompts; the doctor's guard
  coverage row says so.
- On OpenCode 2, a subagent's work is shown as its own: the subagent is listed with its
  title, its text, calls and permission requests carry its `agent_id` and stay out of the
  main agent's answer, and its requests are judged as a subagent's calls. While OpenCode
  retries a failed model request, the chat shows a `retry` line until the retry is over.
- On Windows the Codex host's window can open on the console the host has, be ended
  with its job, and give the console's modes back whatever ended it, a stopped host
  included. There a host whose standard input or output is not a console refuses a
  window, with exit 1 and the reason, before it starts anything. The Codex host itself is
  still refused on Windows. An OpenCode window with no terminal on Windows now says so
  instead of failing with an AttributeError.
- On Windows the Codex host's hooks can be answered over a named pipe, by the
  `moxi.ipc` hook server the other hosts use, with the same answers, refusals and
  first-start handling as its Unix socket on Linux and macOS. The Codex host itself is
  still refused on Windows.
- Every long-lived turns process now reports whether it holds Moxi code or a placed
  harness plugin from before an update. The socket `session` answer carries `code`, and
  `moxi doctor turns` warns for old sessions with their changed packages and how to
  restart them, while leaving an unknown reading healthy. Neither waits for installed
  files to be compared, so a first read after an update can be unknown and a later one
  settles it.
- turns can open Codex's Unix-socket app-server on Windows through Winsock. The link's
  handle is private to the process, its connect is bounded, and a failed connect closes
  it. The doctor can ask Codex about its hook there, and the short Codex rate-limit pull
  works there. The Codex host itself remains unavailable on Windows.
- The launcher's `muse.api-key` doctor row, not turns' Muse rows, warns about a set
  `META_API_KEY`: the launcher takes the key out and has the setting that keeps it.
- An endpoint that loads the registered modules' listeners refuses to start when the
  session's environment puts one of Moxi's places elsewhere than its own process's
  environment does, before any listener is imported. The listeners, their threads and
  their children read the process's environment, so they would have used another home
  than the session's. An endpoint given a registry of its own isn't compared.
- Grok Build's private ACP extensions now carry questions, mid-turn steering, session
  notifications, subagents and background tasks. Client hooks registered on every session
  give Grok pre- and after-tool points, including in always-approve mode and in subagents;
  a covered call is denied if its guard cannot be judged. Grok's own tool names now cover
  turns' removal, no-nested-agents, question-mode, tool-list and run-limit guards. The
  posture check also reads every permission switch documented by Grok 1.0.116 from its
  managed and requirements layers, including macOS MDM, and refuses unread files.
- Grok Build can run under the shared ACP host. The host knows it by the extensions it
  names, keeps its own update off, and ends a turn Grok began by itself on Grok's own notice.
  Before each session it opens, a clear's included, the host reads the files Grok takes its
  permission mode from. It refuses where one sets another mode, unless it was started with
  `--off-posture`. The doctor has rows for the guards, the sandbox and xAI's
  terms. A call Grok doesn't answer in time is named with Grok's name, and Grok says how to
  sign in, that it ended before it answered, or that it didn't take its API key.
- A permission option over ACP is named by its `optionId`, in what is read and in every
  answer, and a guard with only `acp` entries matches a call by its ACP kind where the
  harness's tool names are read.
- turns runs GitHub Copilot CLI over ACP (`copilot --acp`, tested on 1.0.129). Its hooks go
  in a plugin folder for the launch and judge every tool call, a subagent's included, on
  Linux, macOS and Windows; a launch whose calls a guard covers is refused where they can't
  run, and a session that loses them ends before its next prompt. Copilot's session events
  end a turn while an attached shell still runs. The removal, no-nested-agents and question
  mode guards cover Copilot. `moxi-turns-acp-host` takes `--mode`, `--keep-stricter`,
  `--model` and `--agent-arg`, and reads back what it set. A covered launch is refused when
  workflow scripts can bypass the hooks. Copilot's post-tool hook runs after-tool rows.
- turns' new `session-facts` component tells Home which sessions are working: it draws
  nothing and reports, in a `moxi-home-facts` event, a fact per session the Projects
  page's `live` holds, keyed by the session's claim (`<harness>/<session id>`), with `mark`
  and `words` `working` while a turn is open, else `idle`. It reads only turns'
  `/api/sessions`, and nothing on the phone.
- On Windows, turns says its Codex host doesn't run there yet. `codex_host_refusal()` gives
  that reason, `codex_extra_installed()` says whether the `codex` extra is there, and
  `codex_host_available()` answers False on Windows. `moxi-turns-codex-host` exits 1 with
  the reason before it opens anything, and `moxi doctor turns` keeps the extra row `ok`
  and adds a `Codex host` row, `off`, with the reason.
- turns runs Codex over ACP (`codex-acp`, tested on 2.12.1), defaulting to the person's
  installed Codex or the bundled CLI by setting. Its merged `CODEX_CONFIG` carries AIR,
  block-form instructions, token-referenced MCP servers and process-wide trusted hooks.
  A guarded launch keeps Codex's live terminal and offers guards at the pre-tool point.
- A Codex, Claude, OpenCode or ACP host keeps a stop ask that lands during launch, in a
  weak-reference callback or in a Python finalizer, and repeated asks leave cleanup whole.
- The Codex host offers `clear` on a session with no window: it opens a new thread on the
  same app-server (`thread/start` with `sessionStartSource` `clear`), moves the session to
  it once Codex has taken its first item, and follows it with one `Ready(clear)`. A clear
  that fails before that leaves the session on its old thread. The new thread's first turn
  gets the start text of a cleared session, its MCP servers are settled, and with
  `stop_shells` the old thread's background terminals are stopped.
- In a Codex window the host refuses a delivery with `refuse_draft`, and a `clear`, with
  `draft`: what is typed there can't be read. A delivery with `refuse_draft` went in
  before. Every other act in a Codex window works as it did, and `facts` still reads
  `draft` false and `box` null there.
- The Codex host's `session` answer carries `cache_source`, the `sessions` folder of its
  Codex home.
- turns runs Muse Code over ACP (`muse acp`, tested on 1.5.1). Its hooks go in a hook file
  of turns' own for the launch, beside yours, and judge every tool call; a launch whose
  calls a guard covers is refused where they can't be placed, and a turn ends when none
  of them runs. `moxi-turns-acp-host` takes `--mode` and `--agent-arg`, sends a prompt
  Muse refused as busy again, and says in plain words why Muse would not start.
- A delivery to an ACP session that isn't from the Sessions page and starts with `/` goes
  in as plain text, under a line naming its sender. What you type on the page goes as typed.
  A prompt that ends with nothing from the agent is reported to its sender as unanswered.
- OpenCode runs under the shared ACP host. Its profile lays the session's instructions, MCP
  servers and guarded permissions over the `OPENCODE_CONFIG_CONTENT` you export and loosens
  no ask or deny of yours; a value that isn't a JSON object refuses the launch. Permission
  answers carry ACP's `optionId`. Call-step guards match OpenCode's tools by name, and a
  guard with only an `acp` row by the call's kind.
- An OpenCode ACP launch is refused before anything starts when a call-step guard covers one
  of OpenCode's own tools and turns' OpenCode plugin won't load in it. The launch and
  `moxi doctor turns` give the same reason and the way out. A launch waits up to 180 seconds
  for OpenCode to install what its plugins need.
- Interface 9 adds `shell_paths`, the paths a shell command's text names: as written, and as
  its own assignments, literal `cd` and globs settle them, in sh, PowerShell and cmd.
  `ShellPath.near` says where one meets a folder, by text alone, and `glob_links` finds,
  within fixed limits, the globs a symbolic link carries elsewhere. A guard that protects a
  folder reads commands with these in place of a reader of its own. `shell_paths` charges
  each step by the length of the path it handles, keeps a working directory a `cd` joins
  within a fixed length, and counts the realpath a guard takes of a settled path. Past that
  bound it stops resolving, and the paths as written are still all there.
- A time limit on an OpenCode command ends everything the command started, on Windows too.
- The `interaction` listener event for an open permission prompt or question comes only
  once policy has judged the request and left it open. A listener is no longer told that a
  request a guard allows or denies is waiting; it still hears of it when it closes.

## 0.2.12 (2026-12-19)

- `Session.steer` and the wire's `steer` take `restart_limit`, which says the text is a
  prompt the person typed. In a child that owes its parent a report, the run limit's
  seconds count again from that steer, for the run-limit guard, the child's Stop and the
  refusal of late steers alike; the child reads one line naming its seconds, and the
  seconds' warning can come again. The calls used stay counted. `Delivery.limit_restarted`
  says whether the seconds started again. They do on Claude Code and Pi sessions with an
  endpoint of their own; not for a child run headless on a Claude host, nor for one that
  reports to its caller. A steer the harness does not take brings the earlier start back.
- The child's endpoint then tells its parent's, through the new call
  `invocation.renew_life` (`Session.renew_life`), so the child's life bound there counts
  again too: at once, and again when the harness takes the steer. Where the parent's
  endpoint is too old for the call, or has not answered, nothing restarts and the steer
  goes in as before. The module's interface number is 8.
- The first report a child hands in after such a steer is answered with a request to
  search for the prompt and send a new report, where before it was only told to stop, and
  a Stop that quotes such a steer asks the same. Neither does once the run limit refuses
  the child's tools, except that a child run headless on a Claude host is still asked with
  its calls spent: its endpoint knows only the seconds.

## 0.2.11 (2026-12-18)

- Known problem: the Codex host doesn't start on Windows yet. It reaches Codex's
  app-server by a Unix socket, which Python doesn't have there, so it ends with "module
  'socket' has no attribute 'AF_UNIX'". `codex_host_available()` still answers True.
- turns offers interface 7, which adds `acp_profile(name)`, the ACP profile registered for
  a harness or None, and `acp_command(profile, env)`, the command the ACP host starts for
  it, with the `acp.commands` setting read.
- An ACP session keeps a chat in its host's memory: the person's messages with their
  delivery state (`queued`, `delivered`, `steered`, `held` or `failed`), the agent's
  text and thoughts, its plan, its tool calls, its permission prompts and questions, and
  what Moxi did (a held stop, a cancel, a release). New socket methods `chat`, `options`,
  `options.set`, `cancel` and `turn.end`, with the capabilities of the same names, and a
  `chat.items` notification on `watch`; the client gains `Session.chat`, `options`,
  `option_set`, `cancel`, `turn_end`, `interactions` and `answer_interaction`. A session
  resumed with `session/load` replays its history into the chat on the first read.
- turns' page gains the chat and its acts: `/api/chat`, `/api/interactions` and the
  `chat` and `interactions` topics on `/api/events`; `/api/send` (a steer where the
  session offers one, else the next turn), `/api/next`, `/api/interrupt` (cancel, then
  send), `/api/cancel`, `/api/release`, `/api/options` and `/api/options/set`; and
  `/api/answer` for the desk. The phone reaches the stream, the chat and interactions
  reads and `/api/answer-phone`, a confirmed act; a tool's input never reaches it, and
  paths and text are marked for the gateway's redaction.
- The chat the page reads now says whether its open turn is one the agent began by
  itself: `turn_self_started` on the socket `chat` answer, the page reader's chat and
  `/api/chat` (and its `chat` topic), false when no such turn is open.
- `prompt.own_origins` now includes `page` by default, so a prompt sent from the
  Sessions page counts as yours.
- A listed command in a session with a tool list is no longer refused for characters
  inside its quotes. One quoting rule, shared by `moxi turns report` and every other
  listed command, admits single-quoted text holding anything but `'`, and double-quoted
  text with each backslash, dollar sign, backtick and double quote backslash-escaped
  (`!` in double quotes is literal), so `moxi launcher child NAME "...(e.g. a, b)..."`
  runs where before its parentheses refused it. Outside quotes the refused characters and
  the shell reader's marks refuse as before; a tab or newline is refused quoted or not;
  quoting never gets a command past a parent refusal. A refused shell call now names every
  cause it hit, in order (`run_in_background` set, `timeout` set, characters, form, each
  command no entry admits), each with the form that would pass, before the admitted
  forms; one with no cause the guard can name gets the whole plain-pipeline rule as
  before. The report command's refusal is headed by the `run_in_background` or `timeout`
  it hit. Both fields stay refused on a listed session.

- What turns places or tells as a delivery of its own (a report a let-go hold hands in,
  a held copy, a subagent child's report, the lost line) is no longer lost when the turn
  ends just as it comes. One step steers it, holding no lock across the steer or the
  hand-in; a steer refused `idle` or `loading`, by the endpoint at once or by the
  harness's `on_refused` later, hands the same text in as a turn of its own, once
  (`steer.fell-back`). A steer refused for another reason is delivered at most once and
  logged as an error (`steer.hand-in-lost`); one refused `gone` hands in nothing.
  `Endpoint.steer` takes `deliver_if_refused`. A subagent child's report is placed under
  the endpoint's lock.

- `touched_files` reads Claude Code's `MultiEdit` (its `file_path`, and each edit's
  `new_string` joined by a newline) and `NotebookEdit` (its `notebook_path` and
  `new_source`), each as one `write` entry, where before they gave none.
- The OpenCode host reads its database path (`opencode db path`) and the default agent's
  model (`opencode debug config`) under its server's environment after each server
  start; the `session` answer carries them as `cache_source` and `agent_model` when the
  reads succeeded, and `Session.cache_source` and `Session.agent_model` read them.
  `moxi_turns.opencode.default_agent_model` names the agent from the merged config.
- The OpenCode host offers `clear`: it creates a session, asks a window to show it
  (`POST /tui/select-session`) and follows it with one `Ready(clear)`; a window the
  server would not ask leaves the host on the old session and the clear `failed`. The
  host's own new session is never followed as a window's `/new`.
- The OpenCode host gives the listeners' context to the session at every `Ready`: at a
  clear, a followed `/new` or a compaction it posts it at once with no reply as one
  synthetic text part, or keeps it for the next delivery when the session is busy or the
  post fails. Before, it dropped it.
- The OpenCode host reports a window's prompt box as unread: `draft` is True while a
  window is open, so turns refuses every command there `draft`, and a delivery that
  refuses a draft too. Before, it reported no draft.

- Every end of a child's invocation now has one outcome row in turns' reports store,
  written by the side that knows the end: the parent's endpoint writes `child-gone`,
  `unchecked`, `capped`, `no-word`, `launch-failed`, `superseded`, `declined`, the flight
  bound's `undeliverable` and a `passed` placed from the held copy; the child writes its
  `passed` after its post, `late`, `parent-gone`, and an end it sent only when the parent
  answers it taken as sent, so it no longer writes `unchecked` itself. Rows carry `by`
  and `check_ms`; `moxi turns reports` shows `by` and leaves out `tries` a row does not
  count. A store keeps at most one `passed` row per invocation (`report.passed-twice`
  logs a second). An end that leaves no report placed (`failed`, `undeliverable`,
  `child-gone`, `capped`, `no-word`, `launch-failed`) is told to the main agent in one
  line, where before only `failed` was: `[child NAME's report did not arrive (END):
  REASON]`, or the registration's new `lost_notice` text followed by ` (END: REASON)`.
  `Fired`, `Endpoint.register_child`, `Session.register_invocation` and the wire's
  `invocation.register` take `lost_notice`. The `turn` event carries `report_held`, true
  while a reporting child's report is held or still posting. `moxi doctor turns` lists
  the held copies, warning for each one held over an hour whose parent session has no
  live endpoint. A report placed into a prompt's hold that is let go before anyone asked
  for it (`/report/hold-release`, or the prompt bound) is handed to the main agent on its
  own, where before it went nowhere.

- A report a child hands in with `moxi turns report` now reaches the main agent whatever
  ends the child. Its check starts at hand-in, on the endpoint's one check thread, so a
  slow reference lookup no longer runs inside the Stop: a Stop takes the verdict, waiting
  within its own bound, and while the check still runs it is refused `your report is
  still being checked; stop again`, not counted with a seconds run limit. A child
  reporting to its parent writes its report as the invocation's held copy in turns'
  state folder (`held/`) before the command answers; a copy that can't be written is
  logged (`report.copy-failed`) and the report still goes the Stop's way. A report no
  Stop settled, because the turn ended first, the endpoint ended, the check had not
  finished at the run limit under `at_limit = "checked"`, or the tries ran out on a check
  that never finished, is accepted when it would pass and is otherwise told to the parent
  as the new end `unchecked` (in `ENDS`, the report outcomes and the wire's list of ends).
  The parent then places the held copy as the invocation's report, headed by `[turns:
  unchecked: NAME's report was placed without its check settled: REASON]`, for
  `unchecked`, for `child-gone` (a child killed outright) and for `capped`; for an
  in-flight `undeliverable` it places the copy and ends `passed`, the copy headed by the
  cut line of a Stop that accepted it as it is, or by the unchecked line when its check
  had not passed it. A child's
  `unchecked` with no copy ends `failed`. The end and the placement are one step under
  the endpoint's lock, so nothing is placed twice. The copy goes where the registration
  sends a report with no prompt waiting: into an open hold, by `late_report` for
  `with-prompt` (`next-prompt`, `wake`, and `log`, which logs it and keeps it from the
  main agent as it keeps every late report), and otherwise handed in by the parent as a
  delivery of its own under `while-running`, `with-prompt` with `at-once`, or with no
  registration kept for the invocation. A failure in that step still ends the
  invocation, `failed`, and an end it has taken is told whatever fails after it. The parent removes a copy when its invocation ends and at its own
  end; every endpoint removes copies older than a day when it opens. A child writes over
  its copy only while it is there, under the held folder's lock, so a removed copy never
  comes back. A child's endpoint
  now settles its report before its parent hears that it has gone.
  `Invocations` takes `on_copy_end`, and `Invocations.ended` takes `settling`.

- A reporting child whose duty awaits the main agent's reply (`await_by`) now waits for it
  inside its Stop, up to the new setting `report.await_wait_ms` (default 60000), instead
  of within `stop_handler.wait_ms` alone. A child that is ready before the reply no longer
  stops again every couple of seconds, a model turn each time: the wait ends when the
  reply is steered in, at the run limit, or at the bound, where the Stop is refused once
  as before. Only a Stop whose sole refusal would be the await waits: a steer the child
  has not seen ends the wait at once and is quoted, and a report the check refuses gets
  that refusal at once, ahead of the await, counted against `tries` as any of the check's
  refusals is. A report sent during the wait is the one decided. The endpoint names each
  session's Stop bound (`Endpoint.stop_bound_s`), and the Claude host's Stop hook, Codex's
  Stop ping and the first line the Claude Code plugin and Pi's extension read are written
  from it, each held under its harness's own limit (`Harness.stop_ceiling_s`: 25 s on the
  plugin's path, 600 s on Codex). Every other session, and every harness that cannot
  steer, keeps `stop_handler.wait_ms` as before. 0 turns the longer wait off.
- `Session.register_invocation` and the wire's `invocation.register` take `keep_open`.
  With it, a registration for a child that lives until its report, made while an
  invocation of the same child is `open` or `in-flight`, registers nothing and ends
  nothing, and answers `{"state": "owed", "invocation": ID}` with that invocation's id.
  Without it, a registration supersedes an earlier `open` invocation as before.
- A Claude host run's end is told only after its state is cleared, so a reader that
  sees the run ended no longer reads its agents.

- `moxi_turns.refused_command(env, words)` names the child whose parent refusal in a
  session's `MOXI_TURNS_REFUSE` stamp covers a command (a `command:<words>` entry whose
  words start the command, read by the guard's own word rules, so it answers refused
  exactly when the guard would refuse that plain command), or None with no stamp or one
  that does not read,
  so a module can leave out text that tells a session to run a command it is refused.
- A module's `start` row may answer kept text, `moxi_turns.KeptText`, alone or in a list
  beside plain text. Kept text is accounted first, whole, in list order with the
  separator before it, and the rest of the start total is shared over the plain answers
  as before; it is cut only when the kept texts together pass the total. In the output
  an entry's kept text goes ahead of its plain text. `start_plan` takes `kept_chars`, a
  map of entry to kept length from its caller, and its `StartEntry` gains `kept_chars`;
  `share` is then the plain text's room. `SMALLEST_START_CHARS` names the smallest start
  total turns gives any harness.
- The OpenCode host tells every stop handler that it has no background tasks or crons,
  so reply reminders can hold an owing turn.
- On Windows, turns' OpenCode window now restores the console's input and output modes
  after the window exits, its server is replaced, or the host stops.
- The fake OpenCode server used by turns and cross-package tests now starts without a
  hostname lookup, so launch timing is independent of the system resolver.
- turns' OpenCode host judges and tells its own session's tool calls. It serves a hook
  server, named in its server's environment (`MOXI_TURNS_OPENCODE_HOST`), and turns'
  OpenCode plugin then sends each call there through `moxi-turns-ping --harness opencode`
  before it runs (a refusal is thrown) and after it runs (the `after-tool` rows' text is
  appended to the tool's output). The host answers only for its own session and its
  child sessions; any other session's call is judged as the guards-only ping judges it.
  The host no longer asks the `after-tool` rows from its event stream, and the
  listeners' start context, dropped before, goes before the first delivery it posts.
  `moxi_turns.opencode_points(env)` reads whether the plugin placed for an environment
  can do this (both points only for this turns' own copy naming that environment's ping),
  and `OpenCodeHarness.tool_points()` gives that read where it was always neither.
  A plugin placed by an older turns keeps judging calls guards-only until `moxi install
  turns` places it again.
- A Claude turn that ends on a reply Claude Code made up, with no model request, says so (`synthetic`), with the API error's kind and the limit's stated reset.
- A reporting child's stamp takes `group_by_topic`, read only with `stream_findings`.
  The child then names two or three topics first with `moxi turns report --topics
  "A, B"`, sends each finding with `--topic A`, and closes a finished topic with one
  `--topic A --done` line. Each is posted as a finding: `Topics: A, B`, the finding
  under `Topic A:`, and `Topic A is done`. A finding before the topics are named, with
  no topic or an unnamed one, or on a done topic, a second done line and any count of
  topics but two or three are refused, each naming the step it misses.
- A listed `moxi turns report` command now admits its finding words in a tool-listed
  session: `--finding`, `--done`, and `--topic` or `--topics` with a quoted argument or
  a plain name. `moxi turns report --finding "..."` was refused there before. One
  quoted text argument stays the limit, and a quoted argument may not start with a
  dash, so `--file` is refused quoted as well as plain.
- The OpenCode host offers `stop-handler`: at each main-loop idle it asks the stop
  handler and posts a non-empty answer into the idle session as one prompt of the
  same turn. It asks the `prompt` listeners before each delivery and puts their
  context before the delivery's text in the same post, and with a window it follows
  the window's new session, rooted there from then on. `opencode_host_available()`
  now decides by the `opencode` binary alone, so the host starts on Windows, and
  `turns.opencode.launch_config` is public. A registered `stop` listener now holds
  an OpenCode turn once through that same post, before the stop handler.

- A Claude launch now uses turns' placed plugin copy when this environment owns it. If
  the copy is behind, the owner's launch tries the core lock once, places it again and
  refreshes `endpoint.json` before loading it. A held lock, failed refresh or copy owned
  by another environment produces one warning and a fallback to this install's package
  folder without changing the shared copy. This keeps a package reinstall from
  rewriting the plugin folder of an already running session.
- A reporting child's stamp takes `stream_findings`; `moxi turns report --finding`
  posts one unchecked finding without changing its candidate, tries or invocation
  state. `late_report = "wake"` keeps findings and final reports hidden: they ride the
  next main-loop tool result once, or one visible `Message from <child>` turn whose
  added context is built as it enters and which is withdrawn when nothing still waits.
  While items wait, the floor map a runner gates on includes `WAKE_FLOOR_ROW` at 0, so
  the main-loop trip is made even when every listener row is below its floor; the row
  leaves the map once the items are taken. An after-tool or prompt answer past the
  harness's wait leaves those items queued, and a context ask the runner abandons
  puts back any it had taken.
  A firing may carry `life_s`, counted from `launched`; it caps only an open invocation,
  while an accepted report keeps the flight bound.
- `moxi_turns.adapter_capabilities(harness)` reads the capabilities declared by turns'
  adapter for a harness, or an empty set when turns has no adapter for it. Adapters that
  can put the main loop's visible assistant text on listener events now declare the
  `reply-text` capability.
- A turn open while Claude's runner is loaded again is carried to the new endpoint, so a
  reload no longer reads the session idle mid-turn. The runner keeps the open turn's id in
  its session record (`turn_id`, written at `turn.start` alongside its report and cleared
  first at `turn.complete`) and names it on the `session` report; the endpoint opens it
  with no delivery before the session id is known. The new `turn.uncarried` report drops
  it when the record no longer holds it 2 s on. The endpoint also ends a carried turn as
  `error` when the transcript's last record ends the turn and nothing has moved for 5 s,
  or after 600 s with no report or ask from the runner and no transcript write. A turn
  end with no turn open now goes out as `turn.ended` with no deliveries, on every
  harness, in place of being dropped. The runner is 0.3.17.
- A reporting child's stamp takes a `checklist` (built-in items `assumptions` and
  `claims`, or `Heading: what to check`, each item marked true, false, no record or not
  applicable), `await_by` (the stop waits for a steer from that sender) and `at_limit`
  (`as-is`: past the run limit's seconds turns asks for the report once and accepts it
  as it is). The endpoint decides a reporting child's stop under the lock it admits
  steers under: a steer the child has not seen refuses the stop once, quoted; a stop let
  through marks the turn ending on every harness; steers from other sessions are refused
  once the turn has run past its run limit's seconds.
- The tool-list guard takes parent refusals: a launch stamps `MOXI_TURNS_REFUSE`
  (`refuse_stamp`, entries `command:<words>` and `tool:<name>`, checked by
  `refuse_entry_problem`) with the calls it reserves for its children, and the guard
  refuses a matching call of that session, its agents included, naming the child and the
  `moxi launcher child` command that asks it. Command names compare by basename without
  `.exe`; known command launchers and intervening option words are normalized. Every
  fork agent turns starts is exempt from its parent's refusals, whether or not it has a
  tool list. A refusal stamp that does not read refuses every call. The variable is a
  session stamp, so a launch's scrub drops it. A Claude Code fork's start note now reads
  only the tool list's own stamp.
- Main-loop `after-tool` and `turn` listener events carry `own` (true when the person's
  own prompt opened or joined the turn, false otherwise; None for a subagent's `after-tool`;
  never for a turn that Claude Code's runner or Pi's extension says no asked prompt opened,
  through the new `prompted` on `turn.start`)
  and, for a row whose `reply_text` option asks for it, `reply_text` (the main loop's
  visible assistant text in the current turn so far, read live from the harness). Claude
  Code's runner (0.3.16, on leg 6 with the new `reply` line and `/reply` path) and headless
  host give both; Codex and Pi give `reply_text` on `turn`; OpenCode gives none.
- Claude's endpoint keeps a record of the session commands it takes, in the new
  `commands` store (`commands/<session id>.jsonl` under turns' state directory): a
  `taken` line when it takes a `clear`, `exit` or `compact`, and a `settled` line with
  the result when the command settles, however it settles. A `taken` line with no
  `settled` line is a command received and never settled; a command that settled before
  it was handed to Claude Code has a `settled` line alone, marked `"taken": false`. Each file keeps its newest 500
  lines; files not written for 14 days are removed at the next write. The core endpoint
  tells its adapter of every command's settle (`Harness.on_command_settled`).

- The tool-list guard reads a Pi `write` or `edit` path through the core's reader,
  `moxi.paths.pi_path`, in place of its own copy: the same paths are admitted, and a path
  the reader can't place is refused as before, now also where Pi's home can't be found
  (no `HOME` and no account home) and, on Windows, a `file://` URL whose host Node
  rewrites (an IPv6, international or numeric one).
- Where the system lacks a signal Claude's endpoint ignores (Windows has no `SIGHUP`),
  `moxi-turns-endpoint` skips it, so on Windows it ends at its start with its `failed`
  line naming `mod.sock` and exit 2, in place of a traceback the runner never reads.
- `moxi install turns` places turns' Pi extension in Pi's global extensions folder where
  `pi` is on PATH: `extensions/moxi-turns` in Pi's agent folder (`PI_CODING_AGENT_DIR`,
  else `~/.pi/agent`, read as Pi reads it, `moxi.paths.pi_agent_dir`), with `index.ts`
  and `moxi-turns-pi.json`, so every Pi run on the
  machine, a hand-typed one too, loads turns' guards. Without Pi the step is skipped with
  one line. `moxi uninstall turns` takes the two files out, then the folder when it is
  empty, and `moxi doctor turns` has a `Pi placed extension` row. When a Moxi launch's
  `-e` copy loads beside the placed one, only one copy registers turns' clear command,
  so `clear` still runs. Pi joins the
  hook-results store's harnesses; nothing writes Pi records there yet.
- `moxi_turns.launch_additions("pi", ...)`: a Pi launch gets `-e` and the package's
  extension file, `MOXI_TURNS_ENDPOINT` and `MOXI_TURNS_GUARDS_SEEN`, the session
  commands grant, and the MCP servers modules add in `MOXI_TURNS_PI_MCP` (compact JSON
  naming each server's URL and its token's variable, never the value). Pi has no
  permission system, so a module's Pi tool rules are left out with a note and the rest of
  its contribution goes in. A Pi launch writes nothing.
- `moxi_turns.mcp_server_names(harness, cwd=, env=)` answers each MCP server name a launch
  of that harness registers through the launch additions, with the module that adds it.
- turns' Pi extension registers the servers `MOXI_TURNS_PI_MCP` names with Pi as it loads,
  as `direct` servers whose tools reach the model like Pi's own, unless a `--tools` list
  leaves them out (Pi then declares only the tools the list names), each token's
  header a `${VARIABLE}` reference Pi expands; a server whose variable is missing, whose
  entry is malformed or whose registration Pi refuses is left out with one notice. A line
  a guard adds to a `codemode` script's call (the run limit's warning, a judge's allow
  line) now also reaches the `codemode` call's own result, once, so the model reads it.
  `mcp_server_names` also answers each module that adds to launches under its own name in
  any environment, and `MOXI_TURNS_PI_MCP` is a per-launch stamp a launcher scrubs from
  what it inherits.
- Pi becomes a harness turns drives, experimental until a real Pi run confirms it.
- turns' guards cover Pi. `moxi_turns.guards.HARNESSES` lists `pi`, so a guard may name
  Pi's tools in `calls.pi` (Pi has no ask step, so an ask-step guard naming a Pi pattern
  is refused). The removal guard covers Pi's `bash` and `powershell` by `command`, with
  the reason for a harness nobody watches, and the tool-list and run-limit guards cover
  every Pi call, so each call a `codemode` script makes is judged and counted as its own.
  `touched_files` reads Pi's `write` and `edit`. `tool_map("pi")` is live: `read` admits
  `read`, `search` `grep`, `find` and `ls`, `edit` `write` and `edit` inside the starting
  folder with each path read as Pi reads it, every list `tool_search`, a new `codemode`
  entry Pi's `codemode` (whose scripts can also make model calls no guard sees), and only
  a command entry reaches Pi's `bash`. `run_limit_covers("pi")` is true and the run
  limit marks Pi sessions. `/api/shells` takes `harness=pi` (it answers no shells), and
  the page names Pi among the sessions started by hand that don't show.
- Pi becomes a harness turns drives.
  `moxi-turns-endpoint --harness pi` (with `--headless` for a session nobody attends)
  runs Pi's endpoint half, which speaks the Claude runner's leg (version 6, unchanged)
  to a Pi extension: submits tied at the run's start by their delivery, steers, held
  steers handed back with their text, `clear`, `compact` and `exit`, live facts with no
  subagents, guards, after-tool and usage. A prompt that holds for a fired child is
  answered at once with the hold named, and the leg gains two paths for it: `/ask/hold`,
  which waits on the hold once Pi has written the session's file, and
  `/report/hold-release`, which lets it go (`aborted`, `no-file`); a hold nobody asks
  for is let go at the session's prompt bound. A Claude request to either path is
  answered 400. `moxi doctor turns` has Pi rows. A prompt typed in Pi, or passed to
  `pi -p`, has the origin `composer`, so it counts as yours, as on Claude Code and Codex.
  Where Python has no Unix socket server (Windows), Pi's endpoint refuses at its start,
  naming the socket it could not listen on, and Pi runs on without turns.
- turns ships its Pi extension, `pi-extension/moxi-turns.ts`: one TypeScript file Pi loads with no build step, which spawns the
  endpoint (`MOXI_TURNS_ENDPOINT`, else `moxi-turns-pi.json` beside it) and runs every
  part of the leg from inside Pi, one endpoint per process. It places the prompt's hold
  after Pi wrote the session's file and sends the child's report as the first steer,
  holds a steer an aborted run never sent, matches nested tool calls against the guards,
  refuses removal by the record when no endpoint answers, asks the Stop at each settle
  boundary (the run Pi starts after a refused Stop is the same turn, so the Stop is
  asked again with `stop_hook_active` and the turn ends once), and cancels Pi's own threshold and overflow compactions under
  `MOXI_TURNS_PI_COMPACTION=off`. It only appends to a session and never edits the
  system prompt. The doctor's "Pi extension" row reads `ok` with it shipped.
- A `prompt` listener event carries `api`, the request API of the session's model where
  the harness names it, and a `ready` event carries `record_path`, the file the harness
  writes the session's records to.
- An after-tool listener row may name tools in its new `tools` option. On Claude Code,
  for a call of a named tool, that row's event carries the call's input and the tool's
  result whole (`tool_input`, `tool_response`); other rows and other tools' calls get
  the event as before. A pair past 4 MiB is left out and the call is still asked about
  with `tool_io_dropped`; the `session` answer counts such calls per row
  (`after_tool_dropped`, an optional field: the socket protocol stays version 2), and
  the doctor shows a `warn` row for an endpoint that has any. The runner reads the tools
  from its hello's `after_tool_io` and is 0.3.15; the host's PostToolUse command names
  them with `--io-tool`. Codex and OpenCode forward neither.
- The run limit warns once a turn before it refuses: the call that crosses
  `run_limit.warn_percent` (default 80, 0 is off) of either bound runs with the line
  `run_limit.warning_text`, whose default names the launch's hand-off file and its first
  line when the stamp carries one (`run_limit_stamp(..., handoff_to=)`), else the report.
  A run-limit refusal, at the bound or fail-closed (a stamp or turn start that doesn't
  read, or the guard missing once the table came), marks its session under the new
  `run-limit` store, read by `run_limit_reached(harness, session_id)`;
  `run_limit_covers(harness)` names the harnesses the guard judges. Interface 5 adds the
  three. Claude's runner tells its endpoint when its own run-limit stand-in refuses a
  call (`/run-limit/refused`), so that refusal marks the session too; the runner is
  0.3.14.
- turns' Claude host ends a turn whose result is not a success with a one-line `error`
  (`result_error`): the rate limit the run's stream last refused (`refused_limit`, a
  `rate_limit_event` whose status is neither `allowed` nor `allowed_warning`), the API
  status, and the result's text. A tool call that failed inside a turn still leaves
  its outcome to the result.
- `moxi-turns-claude-host` is declared in `pyproject.toml` again, so an install has the
  host comms' Claude wrapper execs. A test reads every name the workspace's code hands
  `moxi.paths.script` and fails on one no package declares.
- Interface 4 adds the Codex and OpenCode agent-shell lookups. Codex uses its existing
  shell-selection mirror with model-command arguments; OpenCode mirrors 1.18.34's
  selector and uses the OS default dialect when that pinned choice cannot be read.
- A Claude Code fork (a start whose source is `fork`) runs no `start.order` entry: no
  module, file or run entry adds to the context it inherited. Its `ready` listeners, the
  floors and the report grant run as before. Its start context is one turns note: the
  parent its launch stamped, the fork's own session id to use, `moxi` by its bare name,
  the shell forms its tool list admits, and the report duty when one is owed. A
  report the fork sends is answered `... End with one word.` in place of `Stop now.`.
  A refused shell call now names a command entry by its bare words, without the
  `command:` prefix. Codex sessions are unchanged.
- What a session hook raises on the endpoint and answers is one function,
  `codex_hooks.answer_hook` (`answer_tool` for a tool hook), which the Codex host's
  `HookServer` and the new `IpcHookServer` both call. The Codex server keeps its raw
  socket, its line frames and its socket paths, so no hook command or trust hash
  changes.
- `IpcHookServer` serves a host's hooks over `moxi.ipc`'s whole protocol (JSON-RPC 2.0,
  the `rpc.hello` first) at `moxi.ipc.address("turns", "<endpoint name>-hooks")`, a Unix
  socket on Linux and macOS and a named pipe on Windows. Its method `hook` answers the
  line to print in Claude Code's hook form and whether it is a Stop block; the ping
  calls `hook.printed` once it has printed a block.
- `moxi-turns-ping --hooks NAME` takes that path in place of `--socket PATH` and makes
  the address itself. `hook_command` writes such a hook command in one form that `sh`,
  Git Bash and `cmd.exe` read alike: each word double-quoted, the ping's path with
  forward slashes, and no word holding `"`, `$`, a backquote, `%`, `!`, `\` or a
  control character (`CommandFormError` otherwise).
- The ping forwards a hook's `prompt_id`, and a Stop's background list as `tasks`
  (each entry's `id` and `type`) beside `task_types`.
- The hooks kit's `run` arms no wall on a platform without `SIGALRM` (Windows) and
  reports nothing there: the caller bounds its own blocking calls, as the ping's
  `moxi.ipc` read does. A bound of zero or less is still a caller error.
- A new internal entry, `moxi-turns-claude-host --cwd DIR --session-id U -- <claude
  flags>`, hosts a headless Claude Code session as a process of its own, as
  `moxi-turns-codex-host` hosts a Codex one: comms' Claude wrapper execs it for a named
  headless launch. Its endpoint's harness is `claude` and its pid the host's, so
  `find(pid=)` finds it. It offers `deliver`, `only-if-idle`, `steer`, `stop-handler`,
  `exit`, `agents`, `after-tool` and `usage`.
  - Each run is `claude -p --input-format stream-json --output-format stream-json` on
    the session, started under the core's watch lifeline, with each turn's text written
    on its stdin (a named pipe) and never on a command line. The first run starts the
    session (`--session-id U`), continues it (`--resume U`) or forks another into it
    (`--resume R --fork-session`); every later run resumes it.
  - At most one run lives. Mail delivered while it lives goes onto its stdin as the
    session's next turn, and a steer joins the running turn; turns are told apart by
    Claude Code's `command_lifecycle` lines and the uuids each `result` names. Background
    shells are stopped at each turn's end; a background subagent or monitor holds the
    run, which ends once nothing holds it or after an hour with no turn. An
    only-if-idle delivery a turn of Claude Code's own overtakes is withdrawn
    (`cancel_async_message`) and reads refused `busy-turn`.
  - The host owns the run's one `--settings`: its SessionStart, UserPromptSubmit and
    Stop hooks (and PostToolUse when a listener asks `after-tool`) on the `moxi.ipc`
    path, merged after a passthrough `--settings`' own hooks. The first run's
    SessionStart raises `load` and `ready`; a compaction raises `ready("compact")`;
    `usage` carries the stream's rate-limit windows as `rateLimits` once per run.
  - Refused before anything starts (exit 2): the flags the host owns, a resume it can't
    name, `--no-session-persistence`, `-w`/`--worktree`, `--tmux`, `--bare`,
    `--safe-mode`, a `--settings` that turns hooks or turns' plugin off, and
    `CLAUDE_CODE_SIMPLE` or `CLAUDE_CODE_SAFE_MODE` set in its environment. It exits 1
    for a Claude Code older than 2.1.332, a turns whose endpoint can't serve a host's run
    the guards alone, another `moxi-turns` runner in a passthrough `--plugin-dir`, and a
    run whose hooks don't call (hooks turned off by settings it could not read). Windows
    isn't served yet: the host exits 1 there with its reason.
  - Each run's environment names the host's pid (`MOXI_TURNS_CLAUDE_HOST`). The
    `--headless` endpoint turns' runner spawns in a run whose Claude Code is that host's
    child serves the guards alone (`claude_endpoint.GuardsOnly`): no caller finds it, and
    it raises no listener event, holds no Stop and keeps no report duty, so the host's
    endpoint is the session's one endpoint. A Claude Code a run starts in turn gets the
    full endpoint.
  - `turns.claude_host_refusal(argv, env=None)` says why the host would refuse a line
    (exit 2), or None, so a launch about to exec it refuses before anything starts.
  - At its end the host leaves no endpoint folder, run FIFO, settings file or
    hook-server lock behind, after a signal, a closed lifeline and a failed start alike.
    It waits up to `END_WAIT_S` (12 s) for an ending run to exit first; a run that
    outlives that leaves its folder to the next find, and the host logs it.
- An endpoint holds `protocol.life_lock`, `RUNTIME/turns/v2/<name>.lock`, from before
  it makes its folder until it has removed it (not on Windows). A finder clears a folder
  with no `hello.json` whose lock is free (`protocol.sweep_unopened`): its endpoint
  ended before it opened. One whose lock is held, or that has no lock file, is still an
  endpoint starting and stays.
- A hook's input forwarded once reads the same through `hook_fields` again, so the
  `moxi.ipc` hook server keeps a Stop's `tasks` and `crons`.
- `start.order`'s default gains `directories`, after `notes`: `["launcher", "comms",
  "notes", "directories", "memory", "machines", "fleet"]`. The directories module's line
  (such as the session's media folder) follows notes'. A user without directories
  installed sees no change, since a module not installed is skipped.
- The page's route table and its docstring route list are in path order, and the
  `__all__` of `page` and `pagehandlers` and the test's route-path list are kept one per
  line in sorted order, between `keep-sorted` marks; `tests/test_keep_sorted.py` checks
  them. The routes answer as before.
- turns offers interface 3, which exports `FORK_OF_ENV` (`MOXI_TURNS_FORK_OF`): the
  session id a fork launch copies, stamped by the launcher for that one launch and never
  passed on to a launch made from inside the fork. Interface 2 is unchanged.
- Listener rows may name the new `stop` event. After a reporting child's check and
  before the session's stop handler, a text answer holds a main-loop Stop with that text
  as its reason. A second Stop with `stop_hook_active` still raises the event but ignores
  its answer, so a listener cannot loop a Stop; the report check and the handler act on
  it as before.
- A run-limit call count advances only after every guard admits the call, so a tool-list
  refusal leaves the child's call budget unchanged. A listed report command accepts a
  safe double-quoted argument, so a report may contain an apostrophe; the single-quoted
  form still works. Claude's runner is 0.3.13.
- turns' OpenCode host runs as a process of its own, `moxi-turns-opencode-host`, as
  Codex's does: `--resume SESSION` loads a session and `--fork SESSION` forks one on
  its server's fork route, `opencode attach` shows the session in the host's terminal
  and the host ends when it closes, and with `--no-window` the host answers every
  permission ask of its session and its child sessions at once, `reject`, or `once` with
  `--auto-approve`, and rejects their questions, so no ask is left waiting. Each answer
  is logged. `turns.opencode.launch` takes `resume`, `fork`, `window` and `asks`;
  `turns.opencode.launch_args` reads the entry's flags, and
  `turns.opencode_host_available()` says whether the host can start (an `opencode`
  binary, and Unix sockets). On Windows the server's stop ends its process tree.
- Claude's runner labels a fork in the agent list with the name its request gives, and
  with its subagent type (`fork`, or `general-purpose` for a fresh one) when the request
  names none, where it said `subconscious`. The runner is 0.3.12.
- A reporting child that lives with its parent takes each later brief as a turn of its
  own: `deliver` takes `invocation`, the endpoint puts the duty line ahead of the text,
  and the child's report duty moves to that invocation when its turn starts, with a
  fresh check and tries. An earlier invocation still open then ends `failed`.

- A reporting child is told that its report is checked when it stops: the duty line says
  so, and `moxi turns report` answers `report held: the check runs when you stop. Stop
  now.` in place of `held for check`, which children read as a failure and resent.
- A Claude Code run nobody attends runs the full endpoint (`moxi-turns-endpoint
  --headless`) in place of the guards-only one: its listeners, its Stop, a reporting
  child's check and callers all reach it, and only question mode stays out. The runner
  is 0.3.11. `--guards-only` is still taken and runs the same way. In a `claude -p` run a
  reporting child's duty line goes with its first prompt, since its start context comes
  too late.
- A child's report may go to its caller (`MOXI_TURNS_REPORT`'s target `caller`, no parent
  needed): the child's endpoint keeps the invocation's end in turns' state folder before
  its stop passes, and `turns.kept_report(invocation, session_id=...)` reads it.
- A child's report placed into a held prompt just as the hold's wait ran out no longer
  goes missing: the invocation's end and the placement are one step, so the hold sees
  both or neither.
- Claude's runner is 0.3.10 so installing this release replaces the 0.3.9 cache with
  the runner that enforces launch run limits.
- Every time turns shows follows the core time zone and clock settings: the panel's
  since-times, start times, `Last read` and `can't read since`, through ui's shared
  formatter, and `moxi turns reports` and the doctor's `codex limits` row through
  `moxi.times`. A day on the panel is cut in that zone, not the browser's. A time in
  another year now reads `2025-11-03 09:40`, where the panel said `Nov 3 09:40`.
- Claude's runner polls long context asks in requests below the mod API's 30-second HTTP
  limit, so a held prompt keeps its full configured bound and receives the context that
  ends the hold. An ask the runner abandons is cancelled when its id is known and expires
  from the endpoint at the outer bound when it is not.
- The page names session harnesses from the core harness table.
- The page declares its harness names as a table whose keys are data, so the `ui`
  extra asks for moxi-ui 0.2.9 or later.
- Codex's folder and home-variable name come from the core harness table. The default now
  follows `USERPROFILE` when a Windows environment has no `HOME`; a set value still gets
  Codex's `realpath` treatment after resolving. A quoted `CODEX_HOME="~/x"` therefore
  expands under the supplied environment's home, an edge where Codex itself does not
  expand the tilde.


- `start.order`'s default gains `machines`, after `memory`: `["launcher", "comms",
  "notes", "memory", "machines", "fleet"]`. With machines installed and a machine
  recorded, every session's start names your machines and which run checks for their
  systems. A list you set is yours: machines' first install adds itself to it once.
- A prompt's hold takes `timed` (up to its seconds) and `none` with a report, beside
  `until-report`. A report's delivery is `with-prompt` or `while-running`; a late
  `with-prompt` report goes `at-once`, to the next prompt, or to the log only, by its
  `late_report`. `Fired` carries both, and wire method `invocation.register`
  (`Session.register_invocation`) registers a firing made outside a prompt.
- A fork request may carry a tool list (`Session.fork(tools=)`), enforced on the
  fork's agent id by turns' tool-list guard; the Claude runner is 0.3.10. A lapsed
  round (or a cancel whose stop fails) keeps that list while the fork's agent still
  runs: it drops only when the agent's own round ends. The runner's tool-call catch
  counts a fork's tool-list guard too, so a fork agent's call fails closed there as
  the session's own list does. A fresh fork request may carry a model
  (`Session.fork(model=)`), which the runner passes to the fresh subagent's spawn.
- The fork request takes a `name` and a fresh start (`Session.fork(name=, fresh=,
  report=)`): the runner labels the agent with the name and spawns a general
  subagent for a fresh child, drops the engine's notice of a checked child fork's
  round, and holds that round's completion until the endpoint explicitly accepts,
  retries, or retires its answer. A refusal goes back only after the held completion
  hook returns. Duplicate reports replay the same decision without placing the answer
  twice. A nothing-found answer with delivery on travels on every route.
- A prompt listener row may ask for the session's recent turns (`recent_turns`
  option); on Claude Code the runner reads them from the session's messages.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- A listed `moxi turns report` command now accepts its report as one single-quoted
  argument, including multi-line text and backticked references. Other shell commands
  keep the same restrictions, and malformed report commands name the required form.
- A child's report that failed its check, for an invocation with no hold open, is told to
  the session that fired it: the line `[child NAME failed to report: REASON]` is steered
  into the running turn, or handed in as a turn of its own when none runs.
- Wire method `invocation {invocation}` reads an invocation's state and end, writing
  nothing (`Session.invocation`). Library: `report_flight_s(env)`, turns' flight bound,
  and `CODEX_HOOK_LIMIT_S`, the most Codex lets a turns hook run.
- A prompt row may answer `Fired(invocation, child, hold, wait_s)` (exported from
  `moxi_turns`) for each child it fires: turns registers the invocation and, for an
  `until-report` hold, keeps the prompt until the invocation ends, ending it `capped` at
  its cap unless a report is in flight. A hand-in (`deliver`/`steer`) carrying `report`
  (an invocation id) is placed by that id into the held prompt under
  `Report from NAME:`, ending the invocation `passed`; one for an ended invocation goes
  nowhere. Every other end attaches one line naming it.
- A child session's report, checked at its Stop. A launcher stamps a reporting child with
  `MOXI_TURNS_REPORT` (`report.Duty`); the agent is told its duty at its start and sends
  the report with the new `moxi turns report TEXT` (or `--file`), which the endpoint
  holds for the check (the new `report` call). At each Stop of the main loop, before the
  stop handler, the endpoint checks it (fields, references of the `path` kind and of
  kinds registered in `moxi.turns.reference_kinds`, the nothing-found text), refusing the
  stop up to `tries` times and then failing loudly. A passing report is announced to the
  parent's endpoint and, on `in-flight`, posted through the report route registered in
  `moxi.turns.report_routes`; a refused post is told `undeliverable`; every end is
  answered before the stop passes. The stop handler then waits what is left of its
  bound. A child's endpoint that ends while it still owes its report tells the parent
  `child-gone`. Outcomes go to the new `reports` store, and `moxi turns reports` lists a
  session's children's. turns now has a command line (`moxi turns`).
- A session's endpoint keeps the invocations of the children fired for it: one id per
  firing, `open`, then `in-flight` from its answer to `report.accepted`, then ended with
  exactly one end. The first end that reaches an open invocation is its end; one in
  flight ends only `passed` or `undeliverable`; any other end is logged and changes
  nothing. Three new calls between endpoints, `report.accepted`, `report.ended` and
  `launched` (`Session.report_accepted`, `report_ended`, `launched`), and three ends the
  endpoint decides itself: `undeliverable` past the new `report.flight_s` (default 10 s),
  `no-word` past a firing's launch bound, and `superseded` for an open invocation of the
  same child when a newer firing is registered. `launched` with the child's session id
  makes the endpoint watch the child's, whose end ends the invocation `child-gone`.
  Every end goes to the listeners as the new `invocation` event (`invocation`, `child`,
  `end` on `SessionEvent`), and the endpoint's end logs what is still open as
  `parent-gone` (`invocations`).
- A launch can limit a session to a tool list, written once in one form (`read`,
  `search`, `edit`, `command:<words>`) and stamped in `MOXI_TURNS_TOOLS`: the new
  `turns.tool-list` guard refuses, on Claude Code, every call the list does not admit,
  reading turns' map from each entry to the harness's calls (`moxi_turns.tool_map`,
  `tool_list`). It fails closed, and the Claude runner refuses every call of a stamped
  session until its table holds the guard. A map's column also answers what refuses a
  list there (`Column.problems`), the stamp's value (`Column.stamp`) and `read-only`'s
  list (`Column.read_only`), which the launcher composes from.
- A launch can bound each Claude Code turn's elapsed seconds and admitted tool calls in
  `MOXI_TURNS_RUN_LIMIT`: the new `turns.run-limit` guard refuses every later call at
  either bound with the calls and whole elapsed seconds, then starts both again on the
  next turn. A reporting child's listed `moxi turns report` command remains available.
  Library: `RUN_LIMIT_ENV` and `run_limit_stamp(seconds, calls)`.
- `moxi_turns.find` and `wait_ready` accept `harness_pid` for an exact harness-process
  match, without the ancestor walk used by `pid`, and `descendant_of_pid` for the nearest
  harness strictly below a launcher process.
- Every Codex run on the machine is guarded, one typed by hand and `codex exec`
  included: `moxi install turns` writes a `PreToolUse` hook running
  `moxi-turns-ping --guards-only --harness codex` into your Codex config folder
  (`CODEX_HOME`, else `~/.codex`), in `hooks.json` or in `config.toml`'s `[hooks]` table,
  whichever already holds your hooks, after your own groups, and writes its trust entry
  into your `config.toml`. Its matcher names the Codex patterns of every available
  guard, on or off, so each shell command and subagent spawn, and each tool a guard of
  your own names, starts one short judge process: about 0.2 s on Linux, more on Windows.
  A guard you turn on reaches a running session at its next such call. Your own hooks
  keep their trust through install, rewrite and removal. `moxi uninstall turns` takes
  the hook and its trust out (`codex_user`, `harness_setup`).
- A call in a session under turns' Codex host is judged once: the host answers for its
  thread and the tools its launch's matcher names, and the user-level hook judges the
  rest (`codex_hooks.HOST_ENV`, `CodexHarness.answers_for`).
- The doctor's "Codex hook" row asks Codex (`hooks/list` on a short-lived app-server,
  10 s in all) whether it trusts turns' hook, on every run. When Codex can't be asked
  it reads the files by Codex's rule and warns, never passes; on Windows it can't ask
  yet, since it reaches the app-server by a Unix socket. It fails when the ping the
  hook names isn't there. `moxi install turns` turns turns' own hook back on when
  Codex lists it as disabled, and no other.
- On Windows turns' Codex hook now runs: its command was quoted for cmd, but Codex runs
  hooks through PowerShell, which couldn't start a ping at a path with a space, so Codex
  ran the call. turns writes each Codex hook command, its own in your config and the
  host's, for the shell Codex runs hooks through (PowerShell on Windows, your login shell
  elsewhere), refuses a word that shell can't carry, and finds its own hook in any form
  it wrote. `moxi doctor turns` gains the "Codex hook runs" row, which runs the hook's
  command through that shell; `moxi install turns` runs it after writing and exits 1 when
  it doesn't answer. The host's trust key for its own hooks is
  `C:\<session-flags>\config.toml` on Windows, as Codex forms it, so Codex trusts the
  host's hooks there (`codex_shell`).
- Every OpenCode run on the machine is guarded, one typed by hand included:
  `moxi install turns` places turns' OpenCode plugin and its settings file in your
  OpenCode plugin folder (`opencode/plugins` under `XDG_CONFIG_HOME`, else `~/.config`),
  and the OpenCode host's server loads it from there. OpenCode's hook has no tool filter,
  so every tool call starts one short judge process: about 0.2 s on Linux, more on
  Windows. A run started with `--pure` loads no plugin and is unguarded.
  `moxi uninstall turns` takes the two files out and leaves OpenCode's own files
  (`opencode_plugin.place`, `opencode_plugin.remove`).
- The OpenCode plugin records each refusal it throws under turns' state, by session, for
  the Sessions page. Text is cut at 8,000 characters; a session keeps two 128 KiB
  generations, and a daily background sweep keeps the harness folder under 64 MiB by
  removing the least recently written sessions. A failed write never stops the refusal,
  and settings from before the store was added write nothing (`hookresults`,
  `opencode_plugin.write_settings`).
- The desk-only `/m/turns/api/hooks` read serves one OpenCode session's kept results,
  oldest first and optionally after `since`; only the refusal text is marked `redact`
  (`page`, `pagehandlers`).
- turns' OpenCode plugin loads on OpenCode 2 as well as OpenCode 1: it is one default
  export with the id `moxi.turns.guards`, which OpenCode 1 loads through `server` and
  OpenCode 2 through `setup`. OpenCode 2 refused the named export it was, with one
  warning, and ran every tool call unguarded.
- turns' guards know OpenCode 2's tool names beside OpenCode 1's: the removal guard
  covers `shell` as well as `bash`, no-nested-agents `subagent` as well as `task`, and
  `touched_files` reads OpenCode 2's `write` and `edit` by their `path` field.
- The doctor's "OpenCode plugin" row names a plugin that is missing, or whose settings
  name a ping that isn't there, and passes only when OpenCode reports the guard plugin
  active by its id `moxi.turns.guards`, asked by a short dry run whose log names loaded
  and failed plugins. It fails a placed plugin OpenCode reports failed (its setup
  throws, a named-export-only plugin OpenCode 2 refuses, or one that isn't valid
  JavaScript), naming OpenCode's reason. When OpenCode can't be asked, the Node module
  parse is only a fallback: it can fail such a module, but at best the row warns that
  activation is unconfirmed, and never passes. A guard on reads as running "opencode
  in the plugin" while the plugin is in place and OpenCode is installed.
- `moxi doctor turns` reads the installed OpenCode's version (`opencode --version`): its
  OpenCode row is ok on 1.x, fails on 2 or later, where turns' host doesn't run on
  OpenCode 2 yet (turns' guards still hold there through its plugin), and warns when
  the version can't be read; each names how to install a 1.x. The README states the
  versions turns is measured on, OpenCode 1.18 to 1.19.
- `moxi install turns` places the Codex hook only where Codex is installed (`codex` on
  PATH, or the program `codex.program` names), and the OpenCode plugin only where
  OpenCode is (`opencode` on PATH, else in OpenCode's installer folder), as it already
  skipped Claude Code's step without `claude`. A skipped step says so in one line,
  writes nothing and makes no folder; run `moxi install turns` again once that harness
  is installed. The doctor's "Codex hook" and "OpenCode plugin" rows read `off`, "not
  installed", for a harness that isn't here, with no warning, also when turns' hook or
  plugin is left from before; so does "Codex hook command", and each guard on says, in
  the same words, that it runs nowhere on that harness, which the `guards` row no
  longer lists. `moxi uninstall turns` removes both either way
  (`codex_user.installed`, `opencode_plugin.installed`).
- Without `claude` on PATH, where setup skips Claude Code's step, the doctor's Claude
  plugin, placed copy and `endpoint.json` rows read `off`, "not installed", with no fix,
  also when a copy is left from before; they no longer read the package's plugins `ok`
  or warn on `endpoint.json` with a fix that would skip. Each guard on says it runs
  nowhere on Claude Code, and the `guards` row no longer says it runs there
  (`claude_setup.installed`).
- `moxi install turns` suggests the removal guard on: it asks it `[Y/n]`, so an empty
  answer turns it on (`QUESTIONS_YES`). The no-nested-agents guard and question mode are
  still asked `[y/N]`. The removal question says it covers Claude Code, Codex and
  OpenCode sessions. With no one at the keyboard none is asked or set, and each stays off.
  turns needs `moxi>=0.1.12`, the core that reads `QUESTIONS_YES`.
- New setting `codex.program`: the Codex program the Codex host, its window, the
  rate-limit pull (`codex_rate_limits`) and the doctor's "Codex binary" row run, read at
  each use. A bare name is looked up on PATH, a full path used as it is; empty, the
  default, means `codex` on PATH as before. A set program that isn't there refuses the
  host's start and fails the doctor row, naming the key. `CodexHarness`'s `binary` now
  defaults to None, meaning that setting.
- New setting `codex.ready_wait_s`: how long the Codex window waits for its thread to be
  ready, in seconds, default 180 as before; it replaces the fixed `READY_WAIT`, and the
  waiting line names it. A value below 1 is read as 1, with a doctor warning naming the
  value written and the value used. `WindowSession`'s `ready_wait` now defaults to None,
  meaning that setting.
- A Codex endpoint now offers `shells`: its running background terminals' newest 4096
  output bytes, kept in memory while each command runs and never written to disk. The
  matching `/m/turns/api/shells?harness=codex&session=...` read serves those tails; other
  harnesses, missing sessions and older endpoints read as an empty complete list. Codex
  terminal reads now follow every page, so `agents` counts the whole list and a command
  that stops shells reaches every listed terminal.
- The removal guard covers Codex's `Bash` and OpenCode's `bash` shell calls too. On
  those two its reason drops Claude Code's approval stop, which they don't have, and
  says why the command is still refused: with nobody watching, a `*` after a change of
  folder can delete files in a folder nobody checked. The fixes it names are the same.
- The no-nested-agents guard covers Codex's `collaborationspawn_agent`, the name Codex
  0.153.0's hook gives a subagent spawn, beside `spawn_agent`, so the Codex host's
  matcher names both; before, no spawn on that Codex reached the guard. It covers
  OpenCode's `task` from a child session too.
- The record of the last table (`guards-seen.json`) says what is configured on, not what
  loaded: a guard that is on but didn't load is recorded on, and where it can't be told
  (a switch that doesn't read, a guard that didn't load so its step is unknown) the last
  value stands, on with no record; a guard loader that fails counts as can't be told,
  and when turns' own guards don't load, turns' two switches are read from its config.
  Only a guard turned off writes its fact off. The Codex
  host now writes it too, at attach and each `ready`. `guards.seen.facts_of` is replaced
  by `facts`, `stand_in` and `stand_ins`, and `write_record` takes the facts.
- Each of the three facts has a stand-in: the guard's cover rule as an entry that refuses
  with no judge, applied where the guard is on but didn't load or turns' config didn't
  read (`guards.seen.stand_ins`).
- `GuardRunner` takes `watched`: false gives the removal, no-nested-agents and ask-step
  guards' entries `on_error = "deny"`. In every mode, a judge of those three that doesn't
  import refuses the calls it covers, and its start-context line says they are refused.
  `record_facts` writes the record when turns' config read.
- The Codex host's table holds the stand-ins beside the loaded guards (only the
  stand-ins, by the record, when turns' config doesn't read at a `ready`), and its
  `PreToolUse` hook and matcher are built from that table, so the hook exists even when
  nothing loaded. A host with no window runs its guards unwatched, and its
  `--refuse-unanswered` rule carries the removal, no-nested-agents and ask-step entries
  and the stand-ins; a host with a window carries only the guards that declared
  `on_error = "deny"`, as before.
- `moxi-turns-endpoint --guards-only` serves a Claude Code session nobody attends: it
  loads the guards that are on once, unwatched (question mode left out, the removal,
  no-nested-agents and ask-step entries at `on_error = "deny"`), sends the table on its
  first line, writes the record, and answers `/ask/guard`. It opens no caller socket, so
  no caller finds the session, and raises no listener event. A config that doesn't read
  still gets a first line, with no table of turns' guards, so the runner refuses by the
  record. A `GuardRunner` made with `watched` false leaves question mode out of its table.
- The endpoint's first line and each `guards` line carry `guards_ok`, whether turns'
  config read, and `stand_in`, the facts whose stand-ins the runner applies. An
  `/ask/guard` call may carry `transcript_path` at either step.
- The Claude Code runner (0.3.7) guards headless runs (`claude -p`, scheduled jobs, SDK
  runs): it spawns the endpoint with `--guards-only`, reads the record, and judges tool
  calls and permission asks by the table as in an interactive session; turn reports,
  Stop, ready, after-tool and usage still pass with no trip. A call the pre-table rule
  would refuse waits up to 2 s for the endpoint's first line; with no table by then, or
  no endpoint, it is refused. Question mode is never applied there, even from an older
  endpoint's table.
- In every session the runner reads `guards_ok` and `stand_in`: a table made while
  turns' config didn't read keeps the pre-table refusals on, by the record, and a fact
  `stand_in` names is refused by its cover rule while that table is held. The three
  refusals now say "turns' guard table, or its ... guard, didn't load", the same text as
  `guards.seen.STAND_IN_REASONS`, which a test holds equal.
- `moxi-turns-ping --guards-only --harness codex|opencode` judges one tool call in its
  own process, with no host: it reads the call on stdin in Codex's `PreToolUse` fields,
  loads the guards that are on unwatched (question mode left out, the removal,
  no-nested-agents and ask-step entries at `on_error = "deny"`, the stand-ins where a
  guard or turns' config didn't load), and prints Codex's `PreToolUse` answer or, for
  OpenCode, one line, `{"deny": reason}` or `{}`. Within `--wait-s` (8 s by default) it
  answers; past it, a call an entry at `on_error = "deny"` covers (with no table yet, a
  stand-in by the record) is refused, and any other runs. Judges are bounded below that
  wall. It writes the record when its facts differ from the record's. turns places no
  hook that runs it (`moxi_turns.guards_ping`).
- An OpenCode plugin file ships in turns (`opencode-plugin/moxi-turns-guards.js`): in
  `tool.execute.before` it runs the guards-only ping on the call and throws its refusal,
  acting on the ping's first answer line. A session whose parent can't be read (the read
  throws or returns an error) counts as a subagent's. When the ping doesn't answer within 10 s, exits without an answer or can't start, it
  refuses a call the removal or no-nested-agents guard covers by the record, with its own
  copies of their cover rules and stand-in reasons, which tests hold equal to the Python
  ones, and lets every other call run. `moxi_turns.opencode_plugin.write_settings`
  writes the `moxi-turns-guards.json` beside it that names the ping and the record.
  turns doesn't place it in OpenCode.
- The after-tool event carries `deadline`: the `time.monotonic()` time by which its
  rows' answers must be back, the ask's arrival plus `after_tool.wait_ms`. A listener may
  read it to send only what will arrive in time; one that doesn't is unchanged.
- A `ready` whose source is `compact` or `clear` always begins a floor read of its own,
  carrying that event, even while a read begun for an earlier call still runs, so the
  floor function sees the compaction or clear; the row reads 0 until that read answers.
  A row keeps the value of the newest read begun for it: an older read that finishes
  later no longer overwrites it.


- The doctor's `Codex extra` row, `off` while the `codex` extra is not installed, now
  says so in a field of its own: `moxi doctor --json` writes `"needs": "turns[codex]"`
  on it. Its words are unchanged. turns needs moxi 0.1.10 or later.

- `start.order`'s default gains `fleet` last: `["launcher", "comms", "notes", "memory",
  "fleet"]`. fleet's start row answers only a fleet lead's session, and an entry with
  nothing to say takes no start room, so no other session's start context changes.
- An entry on the start list with nothing to say takes no start room: `share_out` splits
  `start.limit_chars` equally over the entries that answered, as if a silent entry weren't
  on the list, so a start row that answers only in some sessions costs the others no room.
  The total is unchanged, and with every entry answering the shares are what they were. A
  session where every answer fits reads exactly what it read before. A session that is
  cut and has a silent entry reads a different split: the room is now even across the
  entries that answered, where before the entry right after the silent one got the extra
  and a silent last entry's share was lost. So the claim that a row answering only some
  sessions leaves the others' start context unchanged holds where no entry is cut.
  `start_plan`'s shares stay what each entry holds when every entry answers.
- The stale judgment survives a plugin reload. The runner keeps a session record in its
  plugin state (`session`: the session id and the `transcript_path` of the last ready
  that named them), and a runner loaded again in a running session, which gets no
  SessionStart, sends that path on its `session` report when the record is this
  session's. A ready of another session starts the record over; writers merge into it
  through `keepInSession`. The runner is version 0.3.4, so `moxi install turns` updates
  an install at user scope.
- A Claude endpoint that still knows no transcript when its agent list holds a `waiting`
  subagent (its runner never kept the path, as on the first reload after an install)
  looks for `projects/<any>/<session id>.jsonl` under Claude Code's folder, once per
  session id, and judges by it only when exactly one file matches. New
  `claude_endpoint.find_record`.
- `Agents` gains `judged`: false when the endpoint offers `stale-agents` but could not
  judge the list (it holds a `waiting` subagent and no transcript is known), so each such
  entry keeps the harness's status. True otherwise; an older endpoint sends none and the
  library reads it true. The socket protocol's `agents` value carries it.
- `command_word_index` reads every option of each wrapper that still runs the command,
  short and long, as the tool's own manual gives it, with a value in the next word or
  after `=`: `sudo`'s `-B`/`--bell`, `-N`/`--no-update`, `-T`/`--command-timeout`,
  `--askpass`, `--background`, `--set-home`, `--reset-timestamp`, `--non-interactive`,
  `--preserve-groups`, `--stdin`, `--close-from`, `--chdir`, `--host`, `--prompt`,
  `--role`, `--chroot`, `--type` and `--other-user`; `env`'s `-a`/`--argv0`,
  `-v`/`--debug`, `-S`/`--split-string`, `--ignore-environment`, `--null`, `--unset`,
  `--chdir` and the signal options; `nice`'s `--adjustment`; `timeout`'s `-f`, `-p`,
  `--verbose`, `--signal` and `--kill-after`; `setsid`'s `--ctty`, `--fork` and
  `--wait`; `stdbuf`'s `--input`, `--output` and `--error`. So `sudo --non-interactive
  kill 1`, `sudo --bell kill 1` and `env --unset=X kill 1` name `kill`, where the read
  used to end at the option. `env -S`'s value is read as a value: the command line in
  it isn't read.
- In PowerShell, `command_word_index` finds the command word past an assignment: the
  pipeline on the right of `$x = ...`, `$null = ...`, `[int]$x = ...`, `$a, $b = ...`
  (`$a , $b` too), the compound forms (`+=`, `-=`, `*=`, `/=`, `%=`, `??=`) and a chain
  of them is a command. `read_shell` ends a word where an assignment's operator is
  written against the pipeline (`$x=Stop-Process` gives `$x=` and `Stop-Process`, `$x
  =Stop-Process` gives `=` and `Stop-Process`), as PowerShell ends a variable there; a
  quoted or escaped `=`, and one in an argument, stay in their word. `shell_scripts`
  reads the command as any other (`$x = pwsh -c '...'`).


- On Windows a hook's one line ended `\r\n`: `hooks.emit` wrote through the text
  stream, which turns `\n` into `\r\n` there. The process's stdout writes `\n` as it is
  now, so the wire is the same bytes on every system.
- On Windows two `endpoint.json` writes at once could fail one of them ("Access is
  denied" from the replace). A replace Windows refuses is tried again for up to a second,
  through the core's `moxi.files.replace`, so turns needs moxi 0.1.11 or later.
- On Windows a start list's run entry stopped at the bound is logged at once. Turns closed
  the program's output after the stop while the reader thread still read it, which waited
  for any process the program started that still held the output.
- Before a Claude Code session's first guard table, the runner refuses what the last
  table's guards could have refused, with a reason that says the table didn't load: a
  subagent's `Agent` or `Task` call when no-nested-agents was on, a `Bash` command the
  removal guard's pre-filter matches when the removal guard was on, and a bypass-mode
  permission ask (not `ExitPlanMode` or `EnterPlanMode`) when an ask-step guard was on.
  It reads the record once, at the first session start; with no usable record it refuses
  all three. Headless sessions and sessions with a table are unchanged. The runner is
  version 0.3.3, so `moxi install turns` updates an install at user scope.
- The Claude endpoint records the guard table it hands the runner, at its first line and
  at each ready, in `STATE/turns/guards-seen.json`: the time, and whether the table held
  the removal guard, the no-nested-agents guard and any ask-step guard (all false for an
  empty table). A table made while turns' config doesn't read is not recorded, so the
  record before it stands. A launch names the path in `MOXI_TURNS_GUARDS_SEEN` (in `INTERNAL_ENV`
  and `SESSION_ENV`), setup writes it as `guards_seen` in `endpoint.json`, and the store
  is declared as `guards-seen`. `moxi_turns.guards.seen` reads and writes it.
- Setup still replaces its own placed Claude plugin copy whatever it holds, moving the
  old copy to the core's displaced folder: it passes the placer's new `accept_diff`, since
  the copy is turns' own and setup runs with no one to ask. Needs `moxi>=0.1.11`.
- The guard API gains a shell reader, exported from `moxi_turns`: `read_shell(text,
  dialect="sh")` reads `sh`, `powershell` or `cmd` command text (`DIALECTS`) without
  running it, as a `ShellText` of `ShellCommand`s (words, redirects, and the operator
  that ended each, `ended_by`) and `ShellMark`s, everything a strict guard may refuse, in
  text order, each of a kind in `MARK_KINDS`. A `ShellWord` keeps each substitution's text in `subs`, with a NUL in its
  `text`, and in `fields` the words bash makes of it when a `${...}` default or alternate
  outside double quotes (`-`, `:-`, `+`, `:+`, `=`, `:=`) is used and split at its
  blanks; a `ShellRedirect` keeps its operator, fd and target, and a heredoc's `body` and,
  when its delimiter is unquoted, the substitutions in it. `command_word_index` finds the
  word that names what a command runs, past assignments, reserved words and the wrappers
  `sudo`, `doas`, `env`, `nohup`, `builtin`, `exec`, `command`, `nice`, `timeout`,
  `setsid` and `stdbuf` with the options each takes. `shell_scripts` gives the text a
  command hands a shell (`sh`, `bash`, `zsh`, `dash`, `ksh`, `mksh`, `ash`, `pwsh`,
  `powershell`, `cmd`) to run, as a `ShellScript`: its `-c`, `-Command` or `/c` argument,
  a heredoc or here-string on it, or literal text piped into it from `echo` or `cat` (its
  `source`, one of `SCRIPT_SOURCES`), with the indexes of the command's words it was made
  from (`word_indexes`). A shell is named by its command word's last part across `/` and
  `\`, with `.exe` dropped, in any case. A POSIX
  shell's option cluster is all flags, except that each `o` or `O` in it takes the next
  word (`bash -co pipefail 'cmd'`). What needs
  evaluating to know what runs is not read. The reader never raises.
- A `project-facts` component for the Projects page. It reads turns' own `/api/sessions`
  and `sessions` topic, and reports, by session claim, whether each session turns can read
  is in a turn (`live`, `{in_turn, state}`), so the page can mark a running line
  `working`. It names no project. A session turns can't read now, or one whose claim two
  sessions share, is left out; a failed read reports nothing.
- A new capability, `stale-agents`, which Claude Code sessions offer: the endpoint judges
  each `waiting` subagent Claude Code lists, and one whose transcript's last timestamped
  line is at least an hour old, whose last turn record is an assistant `end_turn`, and
  whose own agents and background-task output files wrote nothing within the hour reads
  `idle`. A transcript the endpoint cannot find or read, a record shape it does not know,
  and an entry it has no time for within the list's 0.3 s deadline (the search of its
  whole transcript for output files included, read a piece at a time) keep Claude Code's
  status. Teammates and forks of the main loop are never judged.
- The Claude runner's `/live` answer and the gate's readings send the subagent list's
  entries instead of a count, so a delivery's `refuse_agents`, a session command's
  subagent check and `facts.agents` count the judged list. The endpoint still reads an
  older runner's or gate's integer count, unjudged. The gate is version 0.1.1 and the
  runner 0.3.2, so `moxi install turns` updates an install at user scope.
- `agents` entries gain `is_fork` (a fork of the main loop, which Claude Code lists as a
  subagent) and `last_write_at` (the newest write the judgment read).
- `STALE_AFTER_S` is exported from `moxi_turns`: the seconds a `waiting` subagent must be
  silent to read stale, so a caller can say when an entry's `last_write_at` would make
  it stale.
- The guard API gains `touched_files(call)`, exported from `moxi_turns`: the files a
  write call touches, in the call's order, each a `TouchedFile(path, kind, text)`.
  Claude Code's `Write` and `Edit` and OpenCode's `write` and `edit` give one `write`
  entry; a Codex `apply_patch` gives one entry per section, `add`, `update` or `delete`,
  and an update with `*** Move to:` gives `moved-from` and `moved-to`. `path` is as the
  call names it, `text` what the call puts in the file. A tool it does not know, or
  input of the wrong shape, gives `()`; it never raises.
- On Claude Code, a steer that lands while the model writes its last answer no longer
  waits for the next prompt. Claude Code holds such a note for the session's next
  request when the turn makes no further one; the runner now reads that at the turn's end
  and reports the steer held, and the steer opens a turn of its own, ahead of every queued
  delivery. That turn's prompt is a short line saying a note came with it, since Claude
  Code sends the held note beside it, so the model reads the note once; the session's
  `prompt` listeners read the steer's text as the prompt's `text`. The steer's
  `turn.steered` names the first turn, whose `turn.ended` no longer names it; the new
  turn's `turn.started` and `turn.ended` name it as the delivery that opened it, and its
  `ended` is that turn's end. When another turn's request carried the held note first
  (the person's prompt, or a delivery that went ahead), the steer opens no turn: it joins
  that turn as a steer while it runs, or ends with it once it has ended. When a /clear
  or a compaction dropped the held note before the steer's turn, the steer's own text is
  that turn's prompt, so the message is not lost. When no request of the steer's own
  turn carried the held note (a compaction inside that turn's first request dropped it),
  the runner reads that at the turn's end, and the steer opens one more turn, once, with
  its own text as the prompt where the note is gone; the first turn's `turn.ended` then
  does not name it. A steer a request carried ends with its turn as before. The runner is version 0.3.1, so
  `moxi install turns` updates an install at user scope.
- The panel names a Claude Code session by the name typed for it (`--name` or `/rename`),
  read from Claude Code's own record of the process, ahead of a launch's name and the
  folder. The sessions route sends it as `typed_name`.
- The endpoint keeps when the session's last turn ended and sends it in the facts
  (`Facts.ended_at`), so a session the panel finds already idle says since when.
- The facts say whether the prompt box was read: `Facts.box` is `draft`, `empty`, or None
  when it was not read, and the route's `facts.draft` is null then. The panel says
  `draft not sent` for a draft and `not known` for a box it could not read, which it no
  longer shows as a draft. The runner sends the box (version 0.3.3), so `moxi install
  turns` updates an install at user scope.
- Why a read failed: `Facts.live_error` is `timeout` or `failed` when the live part did
  not read, and `TurnsError.why` names the kind of each failed read (`client.WHYS`). The
  panel gives one reason per kind, such as `the session did not answer in time`, in
  place of one sentence for all.


- A new request, `fork {text, by, ref?}` (the client's `fork(text, by=, ref=)`), and a new
  capability, `fork`: start a fork of the session's main loop with `text` as its task. It
  runs beside the main loop's turns and holds no slot. Its `started` value carries the
  fork's `agent_id` (a new field of `started`, null for every other delivery), its
  `ended` the fork's answer, and a fork the harness refused or that went away reads
  `lost` with a reason starting `denied` or `gone`.
- Claude Code sessions offer `fork`. The runner spawns a background fork of the main
  loop with a one-word warm-up, then sends the task as the fork's first resumed round,
  whose answer Claude Code announces to the main loop as it announces any finished
  subagent; the runner leaves that notice as Claude Code sends it. The delivery's answer
  is that round's. A refused spawn reads `lost` `denied`; a warm-up that does not
  complete within 30 s or ends other than with an answer, a task Claude Code does not
  deliver, and a round with no end within its bound (120 s when the asker sets none) read
  `lost` `gone`.
- The Claude runner tells a fork's tool calls from its own by the call's `agentId`. A
  call counts as the runner's own, judged by no guard, only when it carries no `agentId`;
  every call of a fork the runner started is judged by the guards at the call step and
  the ask step, and gets no after-tool ask. The runner holds a fork's id until the fork's
  own turn.complete for its open round; a /clear, a compaction or a resume lets go of
  nothing, and only the end of the Claude Code process drops it. A round its bound ends
  reads `lost` `gone` at once, but the fork may still be running, so its id stays held
  until that late turn.complete, which lets it go and reports nothing; its calls
  meanwhile are still the fork's, and a `fork.continue` for it is refused. A call with
  an id the runner does not hold is judged and asked after as any agent's. The runner
  speaks leg 5 and is version 0.3.0, so `moxi install turns` updates an install at user
  scope.
- A new request, `fork.continue {delivery, text, ref?}` (the client's
  `fork_continue(delivery, text, ref=)`): give a fork that has answered its next round, a
  new delivery whose `ended` carries the round's answer. It reads `lost` `gone` when the
  endpoint knows no such fork, the fork never started or its round was lost, and `denied`
  while a round of the fork is still open. On Claude Code the runner sends the text to the
  finished fork, which answers again in its own conversation.
- `fork` and `fork.continue` take `round_timeout_ms` (the client's `round_timeout_s=`): how
  long the harness's half waits for the round's answer before the delivery reads `lost`
  `gone`. With none, Claude Code's runner waits 120 s. An endpoint of an older turns
  ignores it and waits its default.
- A new option, `keep` (with a `ref`), on `deliver`, `fork` and `fork.continue`, a new
  request, `ack {ref}`, and a new capability, `keep`, which every session of this version
  offers. A kept delivery's end is written to turns' state folder when it settles, the
  endpoint's own end included, and stays out of the settled deliveries the endpoint drops
  for space, so `wait` reads the same end at every read, after the endpoint has ended too
  (the client reads the state folder then, and a later endpoint of the session answers a
  `wait` by that `ref` from it). `ack` removes it; an ack of a `ref` with no kept end does
  nothing. Nothing removes a kept end by age: `moxi doctor turns` lists each one older than
  a day with its `ref` and asker. The client gains `keep=`, `Session.ack(ref)`, and
  `turns.wait_ref(ref, session_id=)` and `turns.ack(ref, session_id=)` for a caller that
  holds no `Delivery`. An endpoint of an older turns does not offer `keep`, and the client
  refuses to send `keep` to it. One `ref` holds one kept end: a `keep` under a `ref` whose
  kept end in the session is not acked yet is answered invalid params, so no kept end
  replaces another.


- The Codex host takes `--fork THREAD_ID` (`codex.launch(fork=...)`), beside and never
  with `--resume`: its first load forks that thread with `thread/fork`, live or not, into a
  new thread that holds a copy of its conversation, and hosts the new one. The new thread
  is loaded as a resumed one, with no item injected, and its id names the session from
  the fork on, so a later load resumes it and the thread is never forked twice. Ready is
  `resume`, or `startup` when the forked thread has had no turn.
- The page's `Reading…` line, while its first read is out, shows once that read has
  been out 400 ms in every browser. In Firefox it could stay blank until the page's
  next redraw, up to a minute later, since the page checked the wait against
  `Date.now()`, which Firefox coarsens. It now takes the wait from moxi-ui's
  `WaitClock`, so the `ui` extra asks for moxi-ui 0.2.6 or later.
- With `moxi-sessions` installed, `Live sessions` leaves the browser UI shell's band of
  pages: the Sessions page shows the running sessions with turns' live state. `/m/turns/`
  still opens the panel. It needs ui 0.2.5 or later, which reads `band_unless`; an older
  ui keeps the entry.

## 0.2.5 (2026-11-22)

- A new listener event, `load`, observe only like `ready`: a Claude Code endpoint raises
  it once per endpoint process, the first time it learns its session's id. That is
  normally the runner's `session` line at the endpoint's own start, so a module hears of
  an endpoint that replaced another (Claude Code ends and restarts every endpoint when
  its plugins reload) without waiting for the session's next start, resume, clear or
  compaction. When that line carries no id, `load` comes just before the first `ready`.
  Every row naming it is called with the session's id, harness and environment, and its
  answer is ignored. A turns older than this refuses a registration that names `load`.
- `question_mode.origins` is retired and replaced by `prompt.own_origins`, default still
  `["composer", "bridge"]`: the prompt origins that count as the person's own. Each
  `prompt` event carries `own`, true when its origin is on that list, and question mode's
  reminder reads it. The old key is not read as an alias: while a turns config file still
  sets `question_mode.origins`, every turns endpoint refuses to start (a session then has
  no guards and takes no deliveries) and names the key to set. Move the value to
  `prompt.own_origins`, or, when it is the default `["composer", "bridge"]`, delete the
  old key.
  On Codex a prompt typed in the window now carries the origin `composer`, and one the
  host handed in for a delivery carries none. The host places a prompt by its text: one
  that matches no hand-in of its own while any is still out carries no origin either.
- `deliver` and `steer` take `by`, the module that asked, and `senders`, the names the
  text speaks for (the client's `deliver(..., by=, senders=)` and `steer(...)` too). A
  `prompt` event carries `delivery_by` and `delivery_senders` from the delivery that is
  the prompt, both None for a prompt turns did not hand in, and `opens`, false when the
  prompt joins a main-loop turn already running.
- A delivery's `ended` value carries `answer`, the final text of the turn that took it:
  on Claude Code the assistant's final visible text, on Codex the turn's last agent
  message; null when the turn had no text, on both, and where the harness gave none.
- A listener row takes the option `wait_ms`, a function of the session's environment that
  returns the row's own bound on `prompt` for that session, in milliseconds. The session's
  prompt bound, decided at its start, is the longest of `listen.wait_ms` and those: the
  endpoint asks the prompt listeners within it, the Claude runner waits it plus its margin
  (the endpoint's first line carries `prompt_wait_ms`), and a Codex launch bakes it into
  its UserPromptSubmit hook command. The runner plugin is version 0.2.2, so `moxi install
  turns` updates an install at user scope.
- A guard takes `sessions`, `"package.module:function"`: a function of the session's
  environment that answers True to turn the guard on in that session, beside
  `guards.run` and its switch. An endpoint asks it once, at the session's start, and keeps
  the answer through every `ready`. One that does not import, raises or answers something
  other than a bool reads off, is logged, and fails its `moxi doctor turns` row. A custom
  guard file can name none, since the list already turns its guards on.
- Question mode's prompt reminder leaves the agent to judge whether the questions are
  wanted now ("If they are asking now, ..."), and asks it to count any new questions at the
  end of its output once they are answered. "pros", as voice input spells "prose", now
  asks for prose too: the default of `question_mode.prose_words` is `["prose", "pros"]`.
  Question mode's judge may take up to 3000 ms on a call, still clamped by
  `guards.max_wait_ms`, before the call is refused.
- Until a Claude Code session's endpoint has sent its guard table, the runner refuses
  every `AskUserQuestion` call, a subagent's too, with "turns' guards aren't loaded, so
  question mode can't check this call; ask in prose", since it can't tell whether
  question mode is on. Other tools pass as before, and a headless session is not refused.
- Question mode counts a prompt sent from the Claude apps through Remote Control
  (origin `bridge`) as the person's own: the default of `question_mode.origins` is now
  `["composer", "bridge"]`, so such a prompt that mentions a question lets
  `AskUserQuestion` run and gets the question-mode reminder. A `plugin` prompt and one
  with no origin are still refused. To count only prompts typed at the terminal again, set
  `question_mode.origins = ["composer"]`.
- The panel at `/m/turns/` is redrawn as groups of rows. Sessions fall under `problem`,
  `idle` and `working`, latest change first, each row with its name (a launched
  session's launch name with launcher installed, else its folder and start), how long it
  has been in its state, and what is busy or in trouble. `Open` opens one row at a time at
  `session/<key>`, with `Now`, `Agents`, `Prompt box`, `Session`, `Details` and `Copy id`.
  A reach line at the foot says which sessions show here and which don't, with `Copy` on
  `moxi install turns` where it applies, and `Settings › turns` beside it. The page says
  when a read failed, a scan failed, no session runs or an address names none; a row
  whose session's watch is down while its reads answer keeps its group and says
  `read every 30 s` on a dim line of its own. The page
  server sends each session's turn start time, session id, whether it has a prompt box,
  when it ended its last turn, since when it can't be read, and the `reach`; it reads
  every session again within 30 s, and reads `reach` on a thread of its own.
- The Claude runner now takes a session as headless only when Claude Code's own
  `session.start` says nobody is at the prompt (`isInteractive` false). It used to read
  the session's surfaces in whichever start hook ran first, and Claude Code usually runs
  SessionStart first, before the terminal is bound in a new config folder. Such an
  interactive session ran with no endpoint, no ready, no guards and no permission ask
  step, and turns could not find it. SessionStart now waits up to 1 s for the decision,
  except under a print or SDK start (`CLAUDE_CODE_ENTRYPOINT` starting with `sdk-`); when
  it doesn't get it, `session.start` makes the ready ask itself before the first prompt,
  and that ready's context is dropped. The runner plugin is version 0.2.1, so `moxi
  install turns` updates an install at user scope.
- Every setting carries page fields, which `moxi config turns show --json` prints and
  the settings page draws: a plain label, a line where the label can't carry it, the
  unit of each wait and of the start-context limit, six settings shown first under
  Guards (the three guards and the other guards that run) and Sessions (the start list
  and the session commands), the waits under Waits, and a can-hurt mark on turning a
  guard off and on removing a guard from `guards.run`. The schema now lists the guards
  first and the start list before the session commands; no key changed. turns needs
  moxi 0.1.9 or later.
- The Claude runner plugin took a new version, 0.2.0, for the leg it speaks now. Claude
  Code runs a user-scope plugin from a cache kept per version, so `moxi install turns` now
  updates a plugin installed at another version than the one it ships (`claude plugin
  update`) instead of skipping it. Before, an earlier install kept running the old
  runner, which the endpoint refuses, so every session it loaded in ran without turns.
  `moxi doctor turns` has a new row, `claude installed runner`, that reads the leg of the
  runner Claude Code runs at user scope and fails when it is not the endpoint's.
- `start.order`'s default is `["launcher", "comms", "notes", "memory"]`, the
  start-context modules in this repository. A config that sets the key keeps its own list.

## 0.2.4 (2026-11-08)

- Config keys `start.limit` and `guards.on` are now `start.limit_chars` and
  `guards.run`. An old key, set in the config file, is refused, naming the new one.
- `moxi-turns-ping --wait-seconds` is now `--wait-s`, with no alias. A Codex session's
  hook commands are built when it launches, so a session launched after the upgrade
  needs nothing. A Codex session already running keeps the old flag, and each of its
  hook calls fails until it is relaunched.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_turns.Agents.busy`: `shells` is now `include_shells`;
  `moxi_turns.codex_rate_limits`: `timeout` is now `timeout_s`;
  `moxi_turns.Delivery.wait_ended`: `timeout` is now `timeout_s`;
  `moxi_turns.Delivery.wait_started`: `timeout` is now `timeout_s`;
  `moxi_turns.Session`: `directory` is now `endpoint_dir`;
  `moxi_turns.Session.codex_limits`: `timeout` is now `timeout_s`;
  `moxi_turns.Session.command`: `timeout` is now `timeout_s`;
  `moxi_turns.Session.mcp_reload`: `timeout` is now `timeout_s`;
  `moxi_turns.wait_ready`: `timeout` is now `timeout_s`; `moxi_turns.Session`: `environ`
  is now `env`.
- `start.order`'s default is `["launcher", "comms", "notes"]`, the start-context modules
  in this repository. A config that sets the key keeps its own list.
- The README is written for a newcomer: what turns is, its three guards and what each
  refuses, every setting, the Claude Code version the plugins were run against, the Codex
  version it needs, and that it needs moxi 0.1.6 or later. It installs from PyPI and its
  links work from PyPI. The package declares keywords and classifiers.
- The OpenCode host is experimental: no real run has confirmed it.

## 0.2.3 (2026-11-08)

Not published.

- The open turn is shaded with the theme's selected colour.
- The `ui` extra needs moxi-ui 0.2.3 or later, which has that colour.

## 0.2.2 (2026-11-07)

Not published.

- Setup places a copy of the Claude marketplace in turns' data dir, writes
  `endpoint.json` there, and installs the plugins from it. It never writes into the
  package. An older user-scope install made from the package's folder is moved to the
  copy.
- Launches and the doctor's plugin rows use the copy when it is current, else the
  package's folders. A new doctor row, `claude placed copy`, compares it with the
  package.
- New `TEARDOWN`: `moxi uninstall turns` removes the marketplace and the copy.
- Setup without Claude Code on PATH skips its plugin with one line and succeeds.
- A fresh Codex thread is opened with one injected developer item instead of a priming
  turn. No model call is spent, and the window opens on an empty transcript.
- A Codex without `thread/inject_items` (before 0.153.0) is refused with one line naming
  the version that has it.
- A Codex thread reloaded before its first turn is treated as a start: its Ready reads
  `startup`, and the first turn's SessionStart `resume` reaches the listeners as
  `startup`. Each resumed load makes one more `thread/turns/list` call.
- `moxi-turns-codex-host` stopped once its first load is accepted, while the launch
  is still finishing, ends the session and exits 0. It used to exit 1, saying the
  launch was stopped before the session was ready.
- turns needs moxi 0.1.6 or later.

## 0.2.1 (2026-11-07)

Not published.

- The `ui` extra needs moxi-ui 0.2, where the page-server base now lives as
  `moxi_ui.loopback`.

## 0.2.0 (2026-10-30)

Not published; summarised from the repository's history.

- Socket protocol version 2. Deliver and steer are answered before the harness acts, on
  one ordered worker per session. Callers of 0.1 must move to it, and comms needs turns
  0.2.
- Compact, and stopping a command's background shells, on Claude Code, Codex and
  OpenCode. A session's subagents are listed on every harness.
- The start list (`start.order`, `start.limit`): which modules add context at a
  session's start, in what order, and how much.
- `launch_additions()`: what a launcher adds to a launch's argv and environment, from
  turns and from modules that contribute.
- The Codex host runs as a process of its own, `moxi-turns-codex-host`, with the `codex`
  extra; `codex_host_available()` says whether it can start.
- Guards: checks that refuse a tool call before it runs, declared by any module or in a
  file of your own. turns ships three, each off until switched on: removal,
  no-nested-agents and question mode. psutil is now a dependency.
- `moxi doctor turns` rows for the config, the start list, the listeners, the guards, the
  endpoints, the hook times and each harness.
- With the new `ui` extra, a read-only panel of live sessions in Moxi's browser shell.
- Python 3.12 or later.

## 0.1.1 (2026-10-22)

- A README and the MIT license.
- Comments, docstrings and tests state each rule in plain words.
- The unused ping module is removed.
- The source distribution lists the paths it includes.

## 0.1.0 (2026-10-21)

The first public release.

- One turn API over Claude Code, Codex and OpenCode: deliver a turn, steer the running
  one, run a session command, and read the session's events, through an endpoint per
  session over a Unix socket.
- Claude Code sessions are reached through two Claude Code plugins shipped in the
  package; the `codex` extra brings what the Codex host needs.
- Python 3.11 or later.

# Changelog

## Unreleased

- `moxi doctor sessions`' `cloud` row reads the sign-in of every Claude Code account the
  core's `accounts` setting lists, and names each one that isn't signed in with
  claude.ai by its id and config folder. Its fix says that a signed-out default account
  stops pulls for all accounts.
- A session's page whose turns are refused, as an older session's while its folder isn't
  answering, draws no `Subagents` box with the server's raw refusal; the status line says
  why. The older sessions' heading keeps its count chip after its words at every width.
- An older session opens in place and on its own page from the Sessions list: the page asks
  the archive folders once when no live folder has the session, and keeps asking there for
  its earlier turns, subagents, pane and shells. It says where the session is kept and that
  it can't be resumed from there, and draws no `Resume`, command or message box. Shells that
  couldn't all be read are said so; the window block and other pages never ask.
- The Sessions find looks through the older sessions too and shows their matches under
  the group's heading, and the line that said it left them out is gone. The address
  keeps how far the group was opened (`more=archived:N`, `program=archived:N`). A late
  projects lookup of the older sessions no longer names an archive folder as slow.
- The Sessions list ends in one closed group of the older sessions kept in the
  configured archive folders, with its count, `Show`, the sessions a program started
  and a line for each folder that is being read, isn't answering or couldn't be read
  whole. `/api/archived` counts each folder's sessions under the request's filters.
- Antigravity runs keep going when a timer fires while a background command is still
  running.
- Sessions' `window` block opens at a moment: with `at` (epoch seconds) and `kind` it
  shows the records around the moment, marks the nearest with a border, a tint and `The
  moment you opened` for a screen reader, scrolls to it once, and pages with `Show
  earlier` and `Show later` up to 480 records a side, then `Open in Sessions for the
  rest`. `/api/window` takes `at`, `kind`, `earlier` and `later` and answers `here` and
  `has_later` (`view.records_around`). Without `at` both answer as before.
- The `window` block says why a transcript can't be shown and sends its page
  `moxi-window-state` with `{state, line}`: `shown`, `missing`, `offline` or
  `unreadable`. `/api/window?with_state=1` answers those as a 200 with `state` and
  `line`; without it they stay 422s.
- The `window` block's `agent` opens a subagent where its harness keeps it, as the
  session itself for a harness whose subagents are sessions of their own, and its new
  `archived` attribute looks in archive folders too; `Open in Sessions` links the
  usual address, also when the answer came from one.
- When an older session's file is marked as not downloaded and cannot be read, the
  Sessions page and `moxi sessions read` say how to make it available offline.
- Serve older sessions from configured archive folders on opted-in Sessions page
  requests, with filtering, prompt matches and paging from the local index. Open
  their threads, subagents and recorded shells with a bounded wait on separate
  readers.
- Upload Claude's web data export as a zip or `conversations.json`. Each conversation
  appears under Chat in Sessions. The importer reports messages outside the newest
  branch. Interface 23 adds the chat harness, app-qualified chat ids and `ChatSession`
  for import formats.

- A session OpenCode 2 copied from OpenCode 1's store reads with its answers and tool
  calls: a 2.x message with no parts is read from the content it holds itself. A forward
  read of the whole database gives a message both stores hold once, from OpenCode 1's,
  so usage counts a copied history once. On OpenCode 2 the forward cursor counts a
  fork's rows apart from the ordinary ones, so a fork no longer hides a deleted message
  from `gone` or a new one stamped behind the cursor, and a store the cursor read that is
  gone counts as gone. A completed OpenCode 2 compaction's request ends at its row's
  `time_updated`. `OpenCode2Db.copy_of` writes the copy OpenCode 2.7.0 makes.
- OpenCode 2's sessions are listed and read. sessions finds OpenCode 2's store in
  `opencode.db` by its own tables (`session_v2`, `session_message`, `session_part`)
  and maps its rows into the one shape: each assistant message is one request, a
  synthetic message (a subagent's result, a fork's notice) an injected user message, a
  compaction a message, a request and, once it completed, a marker; a message or part
  type the reader doesn't know is passed over as `other`. A database that also holds
  OpenCode 1's tables lists the sessions of both, each once, and OpenCode 1's store
  reads as before. The forward cursor keeps its marks for the second store apart, and a
  cursor written before reads that store whole once. `moxi_sessions.testing` gains
  `OpenCode2Db`, OpenCode 2.7.0's store column for column.
- The strict reading of a tool call's shell text no longer refuses a command for the words
  it opens with, a long PowerShell command, a long word with a `${name:-default}` or many
  `${a[` subscripts: turns' shell reader reads each of these in time that grows with the
  text. `strictread` drops `CHAINED`, `PS_WORDS`, `SPLIT_CHARS` and `INDEX_CHARS`. A long
  text's start is still read before the whole, so one past a bound is refused early.
- `moxi sessions read` pages back: a read that leaves earlier turns out prints where its
  turns start, on a `position:` line and as `position` in `--json`, and
  `--before-position POSITION` reads the turns before it. `--json` also says the
  position a read was asked for, as `before_position`.
- A cloud session made under a Claude Code account that is not the default one of the
  core's `accounts` list is copied: a pull asks each of the list's accounts in turn, the
  default first, keeps the account that held the session for later pulls, and counts "no
  such session" once when every account gave it. The same spending stop applies to every
  account. If a try uses a model, it leaves the stop in place and Moxi asks no account
  until the stop is cleared.
- The doctor gives both remedies when Cowork or Codex has two faults, names the path
  when a sessions folder is a file, and advises updating Moxi when an older sessions
  index was written by a newer version.
- The doctor now explains every Sessions problem in a plain sentence, with the remedy in
  words and a command you can copy when it can be run on its own. The Modules page
  shows Sessions' short line, and the timer that pulls cloud sessions has a name and
  says what it is for.
- A paired phone's Sessions page replaces the no-agent line when the latest request read
  fails and shows the failure in heavier text.
- On a paired phone, the Sessions page that names no session says `No agent is waiting on
  you.` once turns has answered that no request is open, and `Can't read what is waiting
  on you right now.` when that read fails; before an answer it says nothing, and the desk
  is unchanged. The page announces `phone_needs`, `["turns"]`: it is a page a paired phone
  reads, and its phone screen is made of turns' reads and acts. A browser UI shell that
  doesn't read the field shows the page as before.
- The retention lines for Claude Code and Muse Code read a settings file that starts with
  a UTF-8 byte-order mark, as some Windows editors write, in place of saying the file
  cannot be parsed.
- With `CLAUDE_CONFIG_DIR` or `CODEX_HOME` set in the shell that starts the reading
  process, the harness's default folder (`~/.claude`, `~/.codex`) stays a live root when
  it exists, so its sessions no longer leave the Sessions page or read as an archive.
  The retention lines read that folder too, and `moxi sessions root` names it. A root
  setting (`claude.projects`, `codex.sessions`) that names the root leaves it out.
- Sessions threads show the quotes and questions carried by Comms messages.
- Sessions has a local index for older sessions and a read-only walk per archive folder.
  Walks reuse completed reads and keep entries when a folder goes offline. `moxi doctor
  sessions` reports the index and each folder's walk status.
- `moxi install sessions` says nothing of Cowork while `cowork.enabled` is off. An install
  leaves Cowork, the cloud sessions' pull and the transcript-read guard off without asking,
  and the list it ends with names the three switches;
  `moxi config set sessions cowork.enabled true` turns one on. With Cowork on, setup's
  line is as it was.
- Sessions checks older launches for pins as filters or Find reveal their rows, and
  stops paging once the launch history covers the sessions shown.
- A session the launcher launched can be pinned from its row on the Sessions page.
  The control is on that row, including one that is still running, and a session
  started by hand has none. Pinning it shows the session on the left side.
- Sessions keeps ACP answer controls and waiting marks when ask details fail to load.
  When two endpoints share a Sessions route, their cards show the requests without
  links or launcher locations, and the shared row carries no ask summary.
- At the desk, Claude Code requests lead their Sessions rows and appear in Waiting
  on you with the full request and where to answer it.
- Sessions find clears old excerpts from paged name results when prompt search is unavailable.
  Bold text follows the search's case matching for each word.
- Sessions find includes matches from your typed prompts when they can be searched.
  Matching rows show an excerpt with the matched words in bold.
- Waiting on you cards omit the session link and show the subagent ID when two live
  sessions share an ID. Live chat also uses the subagent ID in that case.
- Sessions keeps the Waiting on you cards and row summaries in sync after an ACP request
  opens or closes. Waiting sessions carry their diamond and heavier text in the open picker.
- At the desk, a session with an open ACP request rises to the top of its group and
  shows what it asks and since when in the Sessions list, running column and picker.
- The page server's `/api/list`, `/api/more` and `/api/folders` take `typed=1`: with
  `find`, the sessions in which a person typed the words looked for come in a second group,
  `typed`, each row carries its newest matching prompt's time and line, and the folders
  count them in; `finds_typed` and `typed_late` say whether prompts can be searched and
  whether the answer was late. memory's entry point `moxi.sessions.typed` answers it when
  memory is installed. The page doesn't draw it yet.
- The live chat's note that the agent started work on its own stands in from the box's edge,
  as everything around it does.
- On the phone, a chat tool row no longer shows what the tool printed, which could hold a
  secret. A call that has run, or may have, says that any output is hidden there and can be
  read at the desk.
- On the phone, a permission request and a chat tool row show the kind of call in place of
  the agent's title, which could hold the command and any secret in it. The request says that
  what it would run is hidden and can be read at the desk, its buttons read by their kind
  alone, and an option that allows for good, or options that would read the same, are left
  to the desk.
- Interface 22: one short line for a session. `save_description(harness, session_id,
  text)` keeps it, made one line, without control or format characters, redacted when
  secrets is installed and cut at 120 characters between two words; `descriptions(keys, *,
  timeout_s)` gives the lines of the sessions asked for, redacted again, and `{}` when
  they aren't there within `timeout_s`, when the store is missing, newer or broken, or
  while a cut list is configured. A line that an installed secrets can't redact or scan is
  neither kept nor given. The lines are in a new private store, `descriptions.db` in
  sessions' state folder, made by the first one kept.
- The Sessions list's columns are retuned so a stored row's `not running in Moxi · 2
  subagents` and a running launch's state, cache and launcher state stay on one line from
  1280 px up, in DejaVu Sans too; the Running table has column widths of its own, with room
  for its place and cache time. Its Harness cell leaves a running launch's model out while
  the table is narrower than 1200 px, and the opened row names it on its `Session` line,
  from the launch where the session's read gives none or fails.
- The Sessions list is drawn in the ui kit: the 1200 px page column, a header with
  `Sessions`, the counts (`3 running · 1 working · 62 sessions`) and the `Live sessions`
  and `Upload` acts, a toolbar of the find field and the filter buttons, and a section per
  group (`Running`, `Active recently`, each day, `Earlier`) with an icon, a count chip and
  a note over one boxed table. Each row is a line of six columns (Session, Project, State
  with a plain mark, Last message, Cache, Harness with a running launch's model) and the
  chevron, named `Open <name>`, in place of `Open`; comms' held mail moves to the row's
  problem line beside turns' trouble, and launcher's state chip into the Harness cell. An
  opened row shows the row's own message from the start, before the session's read answers
  and when it fails. The empty list is the kit's empty state.
## 0.2.14 (2026-12-29)

- Tests only: the test of a pull's environment leaves the core's own test-fence name
  (`MOXI_REAL_PLACES`) out of the `MOXI_` names it compares, so it passes in a run against
  the installed wheel. Nothing shipped changes.

## 0.2.13 (2026-12-24)

- A cloud session id a chat's `startup` gives is kept with the identifier the call named
  (the agent's name): the entry's `identity`, which the entries `cloud_sessions()` gives
  hold. The provider takes the id through `on_identified_session(identifier, session)` for
  every grant, and the child takes `--identity NAME`. The previous session a hand-over
  pulls is the one the same identifier gave before; an entry without a name (added by
  hand, or given without one) is nobody's previous session and pulls none. A session
  handed over under another identifier takes the newer one, and when its copy is stored
  the child tells the hearers of `moxi.sessions.stored` its store id at once.
- A stored copy of a cloud session is placed in the folder its repository is checked out
  in on this machine: every stored line's `cwd` names it, and no line keeps the pull's
  `entrypoint`, so the copy lists in the recent group and under its project, and memory
  labels and exports it as a local session. Only a GitHub `owner/name` that Claude Code
  asked a checkout of is looked for, through git alone (`rev-parse` and the `origin`
  remote, an SSH alias's included), in the folder the copy has, then projects' roots, then
  the local sessions' folders, newest first, within 3 seconds a call and 20 a repository,
  after the pulls and outside their locks, once a day for each repository and at once for
  a copy never placed. The entries `cloud_sessions()` gives hold `folder` (`""` when none
  was found) and `folder_looked_at`. A copy reads as a person's session, also one a
  program started. Needs the core version that has `moxi.github`.
- Inside sessions, `claude.find_for_session`, `claude.search_roots`' `archives` option,
  `catalog.GATHERERS` and `SUBAGENT_ENDS`, `antigravity.tracking_files` and
  `strictread.simple_commands`, which nothing used, are gone. None was in the API's
  list of names; `claude.probe_root` finds a session's transcript.
- GitHub Copilot CLI is one of sessions' harnesses (`copilot`, in interface 21): its
  sessions, `<session>/events.jsonl` under `${COPILOT_HOME:-~/.copilot}/session-state`
  or sessions' new `copilot.sessions` setting, are found, listed and read by `find`,
  `list`, `read`, `root`, the doctor, the page and the connector, with the title from
  `workspace.yaml`. A source names its agent as well as its file, so the session's read
  gives the main agent's lines only and a helper, listed by `subagents()` from the
  file's `subagent.started` lines, reads as the session's file with its `agent_id`.
  `records` and `records_since` take `helpers=True` to read every agent's lines of a
  Copilot file; for another harness it changes nothing. `records_since` carries each
  agent's turn in its cursor. A helper whose parent can't be told is named among the
  listing's unreadable parts. The resume line is `copilot --resume <session>`. The
  transcript-read guard refuses a session folder's `events.jsonl` and `workspace.yaml`
  under `session-state` for every harness, and a search of that folder or of
  `session-state`, and leaves the rest of the session folder and Copilot's other files
  alone. A cut list leaves Copilot out, and archive
  folders, cloud pulls and subagent ends don't take it.
- Interface 21: Grok Build's and Muse Code's helpers. `subagents()` lists a Grok
  session's from its `subagents/<id>/meta.json` files and a Muse session's from the
  `child_session_bound` lines of its file; both were `unsupported`. `sources()` gives a
  Grok helper as a `subagent` with its parent when the tying session has a transcript of
  its own in the walk, and leaves it a main session when that transcript is missing or
  unreadable. A helper was a main session of its own before. `sources()` gives each
  Muse helper's file as a `subagent` too, so the list counts them under their session
  and usage, which counts the files `sources()` gives, now counts Muse helpers' tokens,
  which it left out. `ToolCall.context_tokens` holds the size Grok
  writes on each tool call's line (`totalTokens`), never a request, so no token count
  or cost changes. `last_context` and `first_context` give the newest and the first
  size a source gives, a `ContextSize`. The page opens a Muse helper under its parent's
  session, at `muse/<session>/<agent>`, and a Grok helper at its own id.
- A mapper for GitHub Copilot CLI's `events.jsonl` (`moxi_sessions.copilot`, checked on
  1.0.129). Every agent's lines are in the one file, so a mapper gives the lines of the agent it was made for
  only, the main agent's when it names none, and all of them with `helpers=True`, each
  record naming its agent. Each `session.usage_record` is one request, its id
  `accounting.usageId`; the sums in `session.shutdown` and `subagent.completed` are not
  requests. A type Copilot's shipped schema names maps as its table says or is `other`;
  one it doesn't name is `unmapped`. `source.copilot_header` reads `session.start` and
  takes the title from `workspace.yaml`'s `name` when it is one plain line.
  `testing.CopilotSession` writes such files for tests, and `testing.helper_run` one
  with a helper and a helper's helper.
- The cleanup warning (`retention()`, the doctor's `retention` row and the setup's lines)
  answers for each Claude Code and Codex config folder sessions reads: the
  environment's first, then each configured account of the core `accounts` list, each
  naming its folder, and an account folder that doesn't exist or can't be read says so.
  With one account the words are as before. Pi has a line of its own: no setting deletes
  its sessions by age.
- The git repository a cloud pull runs in is made through the core's `moxi.git`. When git
  can't make it, the pull's line says what happened: git's own words, no answer in 30
  seconds, or why git couldn't be started.
- A session page's live chat that turns can't read says "Moxi can't read this chat right
  now." under "No live chat yet.", where it said nothing more before, until a later read
  brings the chat.
- An entry of a list of sessions (`cut_list`) whose file changed or is gone is refused as
  "changed since it was listed" (a copy's refusal: "gone since it was listed"), in place
  of "since the snapshot", so a read in a seat no longer speaks of a snapshot.
- While sessions' config names a list of sessions (`cut_list`), `moxi sessions root`,
  `read`, `find` and `list` say so in plain words: "only the sessions listed in PATH are
  read here", and a session the list doesn't hold "is not among the sessions shown
  here". They no longer say "cut list" or name the key `cut_list`, which stays as it is.
- The transcript-read guard judges the Grok tools of the other tool sets Grok's agent type
  can pick: `Read` (its `path`), `hashline_read` (its `target_file`), `Grep`,
  `hashline_grep` and `grep_files` (their `path`) and `Glob` (its `target_directory`, its
  `glob_pattern` joined up to its first wildcard), each search by the working directory
  when it names none, and `Shell` by its command, in the folder its `working_directory`
  names, read as sh and as PowerShell too on Windows. The codex set's `read_file` is
  judged by its `file_path` and its `list_dir` by its `dir_path` as well as by their own
  fields, a call that names both by both. `named_under` reads them the same way; its
  strict reading takes `Shell` as a shell tool, the other sets' new names by their input,
  and `read_file` and `list_dir` by their own fields only. A tool set that brings other
  names is not judged by them.
- `memory_mode`, which Codex writes on line 1 when memories are off, is on `META_KEYS`:
  a Codex rollout's `session_meta` marker no longer names it in `unlisted_keys`.
- A press on a level in a session page's `Levels` row, such as Background's `Shown`,
  still counts when the dock grows over it before the press comes up, as a button's or a
  link's press already did: the page picks the level if the pointer came up inside the
  box it went down on. The level stayed as it was before.
- The transcript-read guard judges Grok's `read_file` (its `target_file`), `grep` (its
  `path`) and `list_dir` (its `target_directory`), each of the two by the working
  directory when it names none, and its `run_terminal_command` and `monitor`, and
  Antigravity's `read_file` (its `Path`) and `run_command`; their shell tools are read as
  sh, and as PowerShell too on Windows. An Antigravity `read_file` with no `Path` it can
  read makes the judge raise, so the call runs with turns' line that it was not checked.
  `named_under` reads the same tools, and with `strict` raises ValueError for that
  `read_file`.
- A press on one of a session page's buttons or links, a subagent in the Subagents list
  or a chip in the dock, still counts when the dock grows over it before the press comes
  up, as when comms' message box or rounds' answers arrive in it: the page clicks it if
  the pointer came up inside the box it went down on. It did nothing before, since the
  browser's click went to whatever held both points. A press dragged off the box still
  counts for nothing.
- A question listed under two running sessions' names, who asked it and its round's
  lead, raises its toast in the other session when it first shows there, also when the
  read that found it in the session shown read the other one just before it arrived.
  Before, that question raised no toast at all; the count still went up.
- Interface 20: a prompt the person typed while the agent worked reads as their message
  in every read. Claude Code's `queued_command` attachment whose own `origin` says
  `human` is a user message whose writer is `person`, its text the attachment's prompt;
  one of another origin, a task's notification among them, or of none, reads as before.
  `Message.sent` says when a user message was sent: the line's time for a prompt sent as
  typed, `sentAtMs` for one that waited for the turn's end, the attachment's own time for
  one that joined mid-turn, and None where the record doesn't say.
- Interface 19 adds `copy_cut_session(cut_list, session, *, work_dir, env=None)`: a
  session's entries of a cut list, each up to its byte and checked against its hash,
  copied under a new id into the live home the harness has in `env`, where Claude Code,
  Codex or Pi looks for the sessions of `work_dir`, its ids and working folder made the copy's; the new id is
  returned. It is written whole or not at all, never over a file that is there, on Windows
  also where its path passes 260 characters, and a session with no entry or an entry
  changed or gone since the cut is refused with nothing written. `cut_list_holds(cut_list, session, *, harness)` says whether a list
  holds a session.
- A chat's cloud session id given to the connector's `startup` joins the list of cloud
  sessions while `cloud.enabled` is on: the provider's `on_identified_session` (where the
  host offers its interface 11; it answers False, not taken, for every grant) starts one
  detached child, `moxi-sessions-cloud --took SESSION --at TIME [--identity NAME]`, and
  waits on nothing.
  The child records the id and its hand-over (the entry's `handover_at` and
  `next_handover_at`) and pulls at once the session `startup` was given before. A child
  that can't start logs a line and gives the provider a `warn` status row. `cloud_add`
  records nothing for the sources `startup` and `cloud-cli` while `cloud.enabled` is off,
  and returns None.
- Cloud sessions: with `cloud.enabled` on (off by default; `moxi install sessions` asks),
  sessions keeps a list of cloud Claude Code sessions and pulls each one's transcript on
  the `cloud` timer (every 5 minutes, backing off to 2 hours while nothing changes, and
  stopping after `cloud.settle_days`) with `claude -p --teleport --safe-mode
  --strict-mcp-config --tools "" --model haiku` and `/model`, a command Claude Code
  answers itself, using the `claude` and config folder the core's terminal record holds.
  Every pull merges into one stored copy per session under sessions' data folder. No merge
  drops a stored line or puts a shorter version in its place, turns no pull brought are
  recorded as gaps, and the copy Claude Code wrote is removed with `claude purge`.
- No pull starts unless the one before it was proved to have used no model: Claude Code's
  own turns, cost and model use must all be zero, or it must have refused with no answer
  and no transcript. Anything else stops every pull, over restarts, until a person runs
  `moxi sessions cloud enable` in a terminal of their own. `moxi doctor sessions` fails,
  the commands say why, and with the new `comms` extra comms' queue owner is told once,
  under the reserved name `sessions`.
- A pull runs in an empty git repository made anew for each run, with `origin` naming the
  session's repository and nothing fetched, never in a checkout of yours. It takes the
  default Claude Code account's folder where the core's `accounts` setting has a row.
- `moxi sessions cloud add|list|pull|enable|remove` and the timer's script
  `moxi-sessions-cloud --due`. `remove` says the session's rows stay in memory's search
  until `moxi memory reindex`.
- New settings `cloud.enabled`, `cloud.settle_days` (7), `cloud.pull_wait_s` (120) and
  `cloud.keep_days` (0, keep every copy until removed); a negative `cloud.keep_days` is
  refused when the config file is written (`CONFIG_CHECK`).
- The store is read like a Claude Code folder: lists, `find`, `read`, `corpus` and the page
  show a stored copy by its store id, marked `cloud` (`is_cloud`, `link`), with no resume
  command. A row's `gaps` are the turns no pull brought, and `moxi sessions read` (`lacks`
  in its JSON), `read_session` and the page say above a copy what it lacks. A transcript a
  pull left in its own folder is never a session. After a pull
  that stored lines, each entry point of the group `moxi.sessions.stored` hears the store
  ids that changed, as after an upload.
- Interface 18: interface 17 plus `cloud_add`, `cloud_sessions`, `cloud_pull` and
  `CloudRefused`.
- `moxi doctor sessions` has a `cloud` row: `fail` while copying is stopped; `off` while `cloud.enabled` is off; `warn`
  when there is no terminal record, no `claude` or no `git` on the `PATH` it holds, `claude auth
  status` doesn't say it is signed in with claude.ai, the `cloud` timer isn't written, the
  newest pull failed, a session is `failing` or set aside after refusals, or a pull's copy is still on disk; else `ok`
  with the counts by state, the newest pull's time and the sessions with gaps. It checks
  the environment a timed pull uses, never the doctor's own shell's.
- The announcement declares the stores `cloud`, `cloud-list` and `cloud-stop` and the timer `cloud`.
- The transcript-read guard raises when it can't check a call, where it let it run with
  nothing said: turns still runs it, with one line telling the model the guard could not
  check it and why. It raises when sessions' config or the core's list of accounts can't
  be read and when it can't reach turns for its path reader or its refusal; the log says
  so once per kind and process. A call that isn't the guard's still passes with no line.
  The guards file names the settings the guard reads, `SETTING_KEYS`.
- The live chat and `Waiting on you` name the subagent a chat item or request came from:
  its title from the session's list of agents, or its id where there is none, after the
  item's label, in a request's heading and beside a waiting row's session link. The main
  agent's items are drawn as before.
- A turn of an Antigravity session runs from one user message to just before the next,
  the steps before the first being a turn of their own; it was one step. `moxi sessions
  read`, the Sessions page, `window`, `turns_last` and `turns_around` count it so, and
  the catalogue and the lists read a session's model, its newest words and the model's
  last reply from that whole last turn, where a last step with none of them gave none.
  Records' `turn_id` stays the step number.
- Interface 19 is interface 18 plus `ended_tasks(text)`, the task ids whose end the
  Claude Code task notifications a prompt opens with tell, `ended_subagent(tool_response)`,
  the agent id of an `Agent` call's result that is a subagent's end, and
  `Subagent.plugin_steered`, read from a sidecar's `pluginSteered`. The transcript's
  subagent ends are read by the same decoding.
- The strict reading of a call reads Copilot's `Read`, `Grep` and `Glob` and Muse's
  `read_file` and `search` by their own fields, and both harnesses' writes, and
  Antigravity's `write_file` and `edit_file`, by the file they write alone. Copilot's
  `Read` takes `path`. Muse's `search` takes its `path` and each of its `paths`, or the
  working folder when it names none. A Copilot `Bash` on Windows is read as `sh` and as
  PowerShell. A write that names no file raises ValueError.
- Reads, listings, memory's corpus walk and the transcript-read guard use the reading
  process's root first, then every configured account root from the core `accounts` list
  in order, for Claude Code and Codex alike, before Cowork and archive folders. Roots that
  resolve to the same place are read once, and an earlier root wins when two hold the same
  session. With no configured account rows the prior one-root behaviour stays.
  `claude.account_dirs` is retired: a config that still sets it is read as if it didn't,
  so those folders' sessions are missing until you move them to the core `accounts` list.
- Codex 0.172.0's rollouts read as 0.153.0's do: its new line kinds and line-1 keys are
  recognised, so cache reads its sessions' clocks. `moxi doctor sessions` warns on the
  `codex` row when the newest rollout comes from a later Codex that writes a line kind or
  line-1 key sessions doesn't know, and says to update Moxi. The test kit's
  `CodexRollout` writes 0.172.0's shape for that version, and a spawned thread's
  `session_id` is the root thread's at any depth.
- The transcript-read guard covers Copilot and Muse. On Copilot it judges `Read` by its
  `path`, `Grep`, `Glob` and `Bash` as on Claude Code, and on Windows reads `Bash` as
  PowerShell too. On Muse it judges `read_file` by its `path`, `search` by its `paths`
  (or the working directory), and `bash`, `bash_input`, `monitor`, `powershell` and
  `powershell_input` by their command, in the folder `workdir` names. `named_under` reads
  these calls the same way.
- The sessions list has `Upload` at the end of its filter line, at the desk: a panel that
  takes dropped or picked files or a folder and uploads each drop as one set, read by a
  child the page server starts (`moxi sessions upload --run RUN`, for that child only). It
  shows each file's bytes sent and what each brought, and the list reads again when it is
  done. The record keeps a page upload's state and counts by file position, with no name.
  The doctor's `uploads` row warns of an upload run left behind, which the page's next
  upload removes, and shows the last finished upload's counts. Needs a moxi-ui with the
  upload route and the client's `upload()`.
- The API offers interface 17: `check_cut_list(path)` says how the entries of a cut list
  check out now, as a read through the list checks them (`CutListCheck`: the entries, how
  many are changed, gone or in an archive folder that doesn't answer, the sessions, and
  each session with an entry changed or gone). It reads and writes nothing.
- sessions' new `session-facts` component gives Home the name typed in the harness for each
  of the newest sessions: it draws nothing and reports, in a `moxi-home-facts` event, a
  fact per named session, keyed by the session's claim (`<harness>/<session id>`), with
  its `name`. It reads the new route `/api/names` once a minute, and nothing on the phone.
- New route `/api/names` (and `lists.named_sessions`): `{claim, name}` for each of the 100
  Claude Code sessions in their live root that changed most recently and has a typed name,
  newest first, the name read as a list's row reads it.
- Uploads (interface 16): `moxi sessions upload PATH...` reads export
  files (files, zips or folders, as one set) into sessions' private upload store, laid out
  as each harness's own root, which every read reaches as a root of kind `uploaded` once
  made. Built-in formats `claude-code` (transcripts and subagent files copied from a
  projects folder),
  `codex` (rollouts) and `opencode-export` (`opencode export` JSON, into the store's
  database); more through the entry-point group `moxi.sessions.formats`. Each session is
  `added`, `updated`, `unchanged`, `kept`, `here` (a live, Cowork or newer archive copy
  holds it) or `refused`; an upload never deletes. `moxi sessions uploads list|remove`,
  the record `uploads.json`, the lock `uploads.lock`, the settings
  `uploads.max_file_mib` and `uploads.max_read_mib`, the `uploads` doctor row, and the
  group `moxi.sessions.stored`, called with the sessions each upload wrote. The module
  declares the `uploads` and `uploads-record` stores.
- `moxi sessions list` and the sessions page count an Antigravity conversation's
  subagents and no longer list each one as a session of its own. The link is the
  conversation's own tracking files (`tracking_links`, no content read): a conversation
  that another listed one names is its subagent, marked `subagent` in `sources` and
  `corpus` with the new `Listed.parent_id`, and one whose parent isn't there stays a main
  session. `subagents()` lists an Antigravity conversation's direct children, where it
  answered `unsupported`; a child whose transcript isn't there, and an entry that names no
  child, is in `unreadable_parts`. A conversation whose tracking folder can't be listed,
  or whose entries can't be looked at, has no subagent count, and the list says a part
  could not be read; the rest of the listing still answers.
- `turn_end` also holds an Antigravity session's turn while its tracking folder can't be
  listed.
- The API offers interface 14. `named_under` takes `exceptions` and `strict` beside what
  it took. `exceptions` names folders under a root that don't count: a path in one, as
  written and as its real path, doesn't reach that root, while a search from above the
  root still does. `strict` reads the call for a guard that must fail closed: any tool by
  its input, a bare word, a link and a `..` after one by the real path, a brace list, a
  `file:` URL and a path glued to an option, and an escaped command's assignments and
  redirects, with ValueError for a call it can't read or one past its bounds (10,000
  lookups, 8 Mi characters of paths, 1 Mi of command, 64 Ki of shell text inside it,
  20,000 words, and 64 words such as `{`, `!` and `time` opening one command). Each path
  is resolved once however many roots are asked about. A call that gives neither is read
  as before.
- `changed_env(call, names)`, also in interface 14, gives the first of some environment
  variables a command in a tool call may set or unset, or None: one whose whole name a word
  holds, as written or as its brace lists make it, other than to read it (`$NAME`).
- `find_loopback(text)`, also in interface 14, gives the first loopback origin in a text,
  read as `cut_local` reads one, so a guard can refuse a call that names one.
- The API offers interface 15, which adds no name: the number tells a caller that
  Antigravity's reader gives a session's text. A prompt is a user `message` holding what
  the person asked, without the blocks Antigravity adds to it; a response gives its
  thought and its answer as the model's `message`s and its tool calls as `tool_call`s,
  before the `request` it gave already; a tool's output is a `tool_result` with its
  call's id. A prompt and an output came as `unmapped`, so a read whose `kinds` names
  `unmapped` no longer gets them. A record of any other type still comes as `unmapped`,
  with no content. Antigravity's requests, so usage's figures and context marks, and
  `turn_end` are what they were.
- `moxi sessions read`, the Sessions page and the connector's `read_session` show that
  text, redacted as for every harness: `read_session` gives a tool output's size only, and
  a thought only when `thoughts` is asked for.
  `moxi sessions read --results` withholds every output of a response when any of its calls
  names a secret path, and an output the response just before it made no call for, since the
  record ties an output to its call by place alone.
- The backward reader joins a long line's blocks once, so a line many blocks long reads
  in time proportional to its length. It read in time growing with the square of its length.
- The API offers interface 13, which adds no name: the number tells a caller that Grok
  Build's and Muse Code's readers have the four fixes below.
- `records_since` on a Grok Build or Muse Code file that ends on a prompt whose turn
  hasn't started now says `complete`, where it gave the same cursor and "not complete" at
  each call. A caller that reads until complete, as usage's index does, never ended on
  such a file. The prompt still comes, with its turn, from the call that meets the turn.
  `max_bytes` no longer stops a call while a prompt is held, so a call can read past it,
  to the line that releases the prompt or the end of the file. usage's context mark no
  longer takes a read that ends on such a prompt for a catch-up, so it can fire then.
- Grok Build's and Muse Code's answers and thoughts are the model's: `injected` is false,
  and `writer` gives `model` where it gave `harness`. The connector's `read_session` shows
  an answer's text where it gave one line with a size, and a thought, which it left out,
  when `thoughts` is asked for. A prompt's writer stays `unknown`.
- `session_of` gives a Muse Code session's id for a path at or under its folder, where it
  gave the month's folder, and None for the root and the date folders.
- A Muse Code session whose route facts record no `cwd` takes its workspace root as its
  folder. Most Muse sessions had no folder; they now show one on the Sessions page and in
  `moxi sessions list`, and fall under its project there. The page offers such a session's
  resume command, `muse resume <id>`, to run in that folder, where it offered none. usage's
  project figures count one from the next time usage reads its file.
- The transcript-read guard follows what a shell command's own text settles, so it refuses
  more: a glob that can match a transcript root or something under one, a variable set in the
  same command, and a path or word after a literal `cd`. `cat ~/.cl*/projects/*/x.jsonl`,
  `d=~/.claude; ls $d/projects` and `cd ~/.claude && ls projects` got past it before. What it
  refused before it still refuses. The reader's work is charged by the characters a path
  takes, a working directory a `cd` joins has a length limit, and the realpath of a settled
  path counts in that charge, so a long command is still judged from the paths as written.
  It reads commands with turns' `shell_paths` and needs a turns that offers interface 9; with
  an older one, shell commands run unjudged and `moxi doctor sessions` warns that they aren't
  judged until turns is updated. `named_under` gives the answers it gave.
- In the Sessions page's live chat, text you type while a message is still being sent stays
  in the box. It was cleared when the first message's answer came.

## 0.2.12 (2026-12-18)

- With turns installed, the Sessions page gains `Waiting on you` above the list and
  each session page, and a live chat before a main session's stored transcript: every
  permission option the agent offers, questions drawn from their schema and checked
  against it before an answer is sent, mode, model and thought pickers, and Send, Next
  turn, Interrupt, Cancel and, for a turn the agent began by itself, Release. On a
  paired phone the page shows only the waiting list and a session's live chat, and
  answers through the gateway's confirmed answer where acts are mounted; sessions'
  own reads stay desk-only, its one gateway read (`/api/phone`) returning only the
  shape version.

- `turn_end` holds an Antigravity session's turn for its subagents: the children
  are the tracking files in the conversation's `.system_generated/subagents/`
  folder (a regular `*.json` file's presence is the link, its stem the child's
  conversation id, no content read), listed fresh with no cap through the same
  `tracking_links` rule the read gives, each child looked for under the same
  `brain` folder and read by the same rule, its own subagents included. A child
  still running, one that ends after the parent's last record, one whose record
  can't be read, a tracking entry that isn't a link (a symlink or non-file named
  `*.json`, a stem that isn't 1 to 64 ASCII letters, digits, `-` or `_`, or a
  regular `*.json.*` atomic-write temp; any other name is ignored), a link that
  names a record already read, and a last record with no
  time on either side each hold the turn. A whole forward read gives each link
  as one `unmapped` record naming the file with the child's id, and each entry
  that isn't a link as one with its name and no id; the read's cap of 64 such
  records counts the rest as `subagent_tracking_skipped` and is only on what
  the read gives. This replaces the first tracking rule, which read the lines
  of `.jsonl` files in the conversation's folder or one folder below whose name
  held `subagent`. `TurnEnd.links` gives the parent-child links read in an ended
  tree, so the launcher's two reads must agree on the links as well as the last
  record.
- The API offers interface 12. `make_cut_list(at, dest, ...)` writes a cut list: the
  Claude Code, Codex and Pi transcript files as they stood at a moment, each with the byte
  it is read to and the hash of the 4 KiB before it, and no record's text. A file last
  modified 2 seconds or more before the moment is read whole. Any other file is cut
  before its first record dated at or after the moment, whatever its kind, so nothing
  dated at or after the moment is listed, and a record dated before the moment that sits
  after a later-dated one is left out (on Claude Code, the last records before the moment
  of nearly every session that spans it). `session_cuts` cuts a session at an earlier
  moment of its own and `exclude_sessions` leaves one out.
  `find_markers(at, markers, ...)` reads the files such a list would hold for marker
  lines and gives each session's earliest hit, its time, file, record kind and writer.
  The new `cut_list` setting names a list, and while it is set past sessions are read only
  from it, each file up to its entry's byte: `roots()` gives its folders as roots of the
  new kind `cut`; `sources`, `corpus`, `find` and `subagents` answer from it alone, with
  each entry's byte as its size (`Hit.size` for a hit); `locate` gives the entry with its
  bound (`Located.size`), which `moxi sessions read` keeps; and the catalog behind `moxi
  sessions list` and the page reads each row's head, last turn, prompt, start hooks and
  subagents' ends only up to the byte. Every read of a source stops at its entry's byte. An
  entry is read from its live file or else its archive copy, each archive folder tested
  first so one that doesn't answer is refused, not waited on. One that no longer checks
  out is refused as changed since the snapshot (`Located.refused`), and a list that can't
  be read refuses every read. The transcript-read guard covers the list's folders beside
  the live roots, a folder listed from an archive folder compared as written, never
  resolved, and while the list can't be read it refuses every call it judges that names a
  path, and `moxi doctor sessions`' `guard` row warns. `moxi sessions root` prints the list's folders. `moxi doctor sessions`' new `cut
  list` row counts the entries changed or gone since the cut and those in an archive
  folder that doesn't answer, testing each archive folder before it opens anything there.
- `named_under(call, roots, *, reach=False, escapes=())`, also in interface 12, gives the
  roots a tool call reaches, read by the transcript-read guard's own path reader, with
  every file a write call touches read by turns' `touched_files` (a Codex patch's files
  included); with `reach`, also each root under a path the call searches and a shell
  command's working folder. On Windows and macOS paths are compared in any case. Only the
  `moxi` verbs the caller names in `escapes` pass. The transcript-read guard is
  unchanged.
- Muse Code sessions are read in full: each `session.jsonl` under
  `${MUSE_SESSIONS_DIR:-${XDG_DATA_HOME:-~/.local/share}/muse/sessions}` maps to
  messages, reasoning, tool calls and results, turn markers and one request per
  model completion, with a prompt held until its run's started line names its
  turn. The API offers interface 11 (`muse.CHECKED_VERSIONS`,
  `testing.MuseSession`); picking a session up again is `muse resume <id>`, and
  retention reads `session_retention_days` from Muse's settings file.

- Times follow the core's time settings, `time.zone` and `time.clock`: `moxi sessions
  list`'s start and change, each `read` line and its `around` line show the zone and
  clock set (`2026-11-06 2:03:22 PM`), not UTC, and the list's days are cut in that
  zone. `list --since`, `read --around` and the connector tools' `since` and `around`
  take that form back in either clock, and read a time with no zone in that zone.
- The page's times and days follow the same settings through ui's shared formatter: the
  list's day groups and the `When` filter's days are cut in the zone set, and each time
  shows in the clock set. A day in the past week reads as its weekday (`Fri 22:10`), and a
  day of another year as its ISO date (`2025-11-06`). The `ui` extra now needs
  `moxi-ui>=0.2.9`.
- `moxi_sessions.testing.today_at` takes a `zone`, for a test whose page cuts days in a
  zone other than the machine's.
- `records_since` reads a transcript file through the core's forward reader
  (`moxi.files.open_onward`), which now owns the checks that a cursor's file is still the
  same one. Cursors read as before: one stored by an earlier sessions resumes at its
  offset, and the cursor a read hands back is the one it handed back before. A file
  whose `ino` reads 0 on one side (some FAT volumes and network shares) is now checked
  by its size and the hash of its first 4 KiB, where before it always read from the
  start with `reset` true.
- The API offers interface 10: Antigravity's reader keeps every record it doesn't map as
  an `unmapped` record (`Unmapped`) with its type, its key names (a nested object's
  keys as names only) and the values of its top-level metadata keys only, never its
  content, a tool's input or its output; interface 9 gave such a
  record as `other` with nothing of it. A whole forward read also gives the records of
  the conversation's subagent tracking files, each naming its file, or one record saying
  there is none.
- The API offers interface 9: `turn_end` and `TurnEnd` say whether an Antigravity
  session's last turn has ended, read from its own transcript. A turn counts as ended
  only when its last record is a final model answer and no background command it
  started is still to come back.
- sessions reads Pi's paths through the core's reader (`moxi.paths.pi_path` and
  `moxi.paths.pi_agent_dir`) and keeps no copy of its own. The transcript-read guard
  refuses a Pi `read`, `grep`, `find` or `ls` whose path that reader can't place, such as
  a `file://` URL Pi can't open (one with a host off Windows, or with no drive on
  Windows) or a `~` with no home Pi finds; before, such a path counted as naming none and
  the call ran. A leading `$HOME` or `${HOME}`, which the guard places in Pi's home, is
  refused the same way when Pi's home is missing or not absolute. Pi's root reads
  `PI_CODING_AGENT_DIR` as Pi does, so a `file://` or Git Bash drive-form agent folder
  names the same folder in sessions as in Pi. A session
  folder the reader can't place is still taken as given, so the listing goes on and
  finds nothing there, and `moxi sessions root` says the folder can't be placed and what
  named it.
- The transcript-read guard places a `~` in a Pi `read`, `grep`, `find` or `ls` path in
  the home Pi itself uses, `USERPROFILE` on Windows and `HOME` elsewhere (this account's
  home when the variable is unset), so on Windows a Pi read of `~/...` under a transcript
  root is refused even when `HOME` names another folder. Claude Code's and Codex's calls,
  and Pi's `bash` and `powershell` commands, keep the guard's shared home. Pi's row is
  declared now that turns' guard table lists Pi.
- Both connector tools' descriptions name every harness sessions reads, Muse Code and
  Antigravity with the rest, and the README's `list_sessions` harness choices list all
  seven.
- A Pi session filed outside the folder Pi looks in for an id, such as one found only
  under `pi.root`, resumes by its file, `pi --session <file>`, as Pi's own resume line
  gives it; `pi --session <id>` alone answered that no session was found.
- The connector's `read_session` shows a Pi message's file bodies (`pi @file`) as one
  `file` line each and a skill's body (`/skill:`) as one `skill` line, each with its size;
  only what the person typed after them shows.
- The sessions page shows a Pi session's resume command, `pi --session <id>`, run in the
  session's folder. A Pi session whose header names no working directory shows none.
- The connector's `read_session` reads Pi sessions under its usual rules: what a person
  typed and the model's text show, the model's thinking only with `thoughts`, a tool call
  as its one-line summary, a tool result as its size and whether it failed, and an
  extension's or a system message as one `harness` line and its size. A Pi bash execution
  is one `command output` line and its size, the command and its output both unshown. A
  fork's read makes no row for its marker. Both connector tools name Pi in their
  descriptions.
- `moxi sessions read` shows a Pi fork's marker as `Forked from <parent>`, or `Forked`
  when the header names no Pi session file, and the row carries `parent`, the parent's
  session id. The page's record shape holds `parent` too.
- The README tells how Pi's sessions are listed, read, resumed and shown in the connector.

- Pi is one of the harnesses sessions reads. `find`, `list`, `read` and `root` take
  `--harness pi` where they take a harness, and the doctor rows, the page, the connector's
  harness choices and the catalog name Pi. Pi's root is the first live root `root()` and
  `roots()` give for it, and `root` says where it came from: `pi.root`,
  `PI_CODING_AGENT_SESSION_DIR`, Pi's own `sessionDir` setting, `PI_CODING_AGENT_DIR`, or
  the default folder.
- The listing reads both of Pi's layouts alike: a session file in a `--<cwd>--` folder
  under the root, and one kept flat in the root, as Pi keeps it under a set session
  folder. A file whose name isn't a Pi session file's is not listed. `find` looks in both.
- A `fork` marker carries `parent` and `parent_session`, the parent's session id and its
  file. A read of a Pi fork starting past its first line still reads the fork's head.
- The transcript-read guard knows Pi's root, as it knows every other harness's, so a
  direct read under it is refused and the refusal names `moxi sessions read --harness pi`.

- Pi's root: `source.pi_root` reads config `pi.root`, else
  `PI_CODING_AGENT_SESSION_DIR`, else the `sessionDir` of the `settings.json` in Pi's
  agent folder, else `<agent dir>/sessions`, each placed as Pi places it: a leading `~`
  under the home of the environment read, a `file://` URL as its path and, on Windows, a
  Git Bash or WSL drive path as the drive's. A settings file that can't be read gives no
  folder; one with a byte-order mark is read past it. A project's own Pi settings are not
  read.
- Pi's header: `source.pi_header` reads a Pi file's session id, working directory, start
  and fork parent from its line 1, its format version in `extra`; a head that can't be
  read gives the harness and ids alone.
- The `pi.root` setting names Pi's sessions root. It shows under More.
- The api's `pi` is Pi's session-file reader (`moxi_sessions.pi`), one of interface 8's
  names; it reads a file it is handed and lists nothing.
- The transcript-read guard has a Pi row: Pi's `read`, `grep`, `find` and `ls` by their
  path, read as Pi reads it (a leading `@` dropped, a `file://` URL as its path and, on
  Windows, `/c/...` as `C:\...`), and `bash` and `powershell` by their commands. It takes
  effect when turns' guard table lists Pi; until then the guard declares only the
  harnesses turns lists, and loads with no problem.
- On Windows the transcript-read guard refuses what it refuses elsewhere. It read only
  POSIX paths, so a Windows path (`C:\...`) never matched a root and nothing was refused.
  There a path is absolute when it names a drive or a share, either separator divides it,
  paths are compared without regard to case, `~` and `$HOME` take `HOME` else
  `USERPROFILE`, and the escape names this environment's `moxi` with or without `.exe`.
  Shell words are still read by sh's rules, as Git Bash reads them, so a path in a command
  needs its quotes or forward slashes there as it does in Git Bash. Text after a
  substitution that starts with a drive (`$(x)C:/...`) is judged as a path there, as text
  that starts with `/` is. Cowork roots use the same separator and absoluteness rules.
- The path cut for text that leaves the machine cuts a path from any drive's root (`C:\`
  or `C:/`), on every system, and a path's last part is found at `/` or `\`. On Windows
  every local path left whole before, the user's name in it included.
- On Windows a listing's files carry their real identity (device and inode). They were 0
  there, so no read matched its listing: every head and prompt was read again at each
  gather, and the counts of reads doubled.
- On Windows an archive folder with a drive (`D:\arch`) is tested and read; every
  archive folder there was offline as "not an absolute path". A head kept under a root
  that could not be listed for one gather is kept on Windows too.
- `list --folder` and the API's `work_dir` take a folder in Windows' form (`C:\work\app`,
  a drive and its root, or a share), as Claude Code and Codex record it there; its end
  slashes are dropped as they are for a POSIX folder, and `find` matches its last part.
- `read --around` takes any time to the end of year 9999 on Windows too, whose `gmtime`
  stops at year 3000. The time a read prints is computed the same way.
- OpenCode databases named by a Windows UNC path or a `\\?\` extended path now open
  read only. The extended spelling stays intact instead of being normalized, which keeps
  paths over the ordinary length limit readable.
- Muse Code and Antigravity join the session readers alongside Grok Build. Their native
  request usage feeds the usage index, and Grok's direct credit report supplies its
  weekly limit.
- The archive folders' answer test and the walk over them are the core's
  (`moxi.archives`), so sessions requires moxi 0.1.14. On Linux and macOS nothing
  changes. On Windows a drive or UNC archive folder (`E:\old`, `\\nas\old`), which
  read as offline ("is not an absolute path"), is now tested and read by `find`, `corpus`,
  `read` and the listings, and through them by memory and cache; a share that hangs adds
  up to `archives.answer_wait_s` to a call. A folder with no drive (`/old`) or a
  drive-relative one (`E:old`) stays offline untested. `archive_tests`' stand-in now
  reaches setup, doctor and the CLI too.
- With turns installed, an OpenCode session's page draws the refusals turns' OpenCode
  plugin kept for the session as Hooks items, each after its call or by its time, read
  from turns' `/api/hooks` at the open, on a turn's start or end, every 30 s and on
  `Earlier turns`. Without turns, or where its read fails, none is drawn.
- `claude.account_dirs` names every Claude Code account folder on the machine. Reads,
  listings, memory's corpus walk and the transcript-read guard use the reading process's
  own account first, then the other accounts in configured order, before archive folders.
  An earlier account wins when two hold the same session; empty keeps the prior one-account
  behaviour.
- Ordered harness roots (`roots()`, `HarnessRoot`) with root kinds (`held_in`: `live`,
  `cowork`, `cloud`, `uploaded`, `archive`), shadowing across every root, `held_in` on
  listings, list/opened/facts/connector rows and `read --json` headers, no resume command
  off `live`, local-only folder lists for non-live roots, `session_of(harness, root,
  path)`, and `find`/`sources` reading a handed-in root by its kind (interface 8).
- Claude Desktop local Cowork session pickup (`cowork.enabled`, default false, asked at
  install; `cowork.desktop_dirs` override; per-system Desktop folder discovery checked on
  Linux): reads each `local_*` session from its Claude Code transcript where present, else
  from its `audit.jsonl` stream-json log (including inline subagents by
  `parent_tool_use_id`), without opening metadata, `outputs` or `uploads`. Adds the
  `cowork` doctor row, Cowork root counts in `moxi sessions root`, Cowork marks and
  no-Resume handling on the sessions page, and text-only Cowork coverage in the
  transcript-read guard with per-harness refusal flags.
- A new `skill_load` record names the skill mechanisms Claude Code, Codex and OpenCode
  record, with each harness's stable id, folder, outcome, turn and agent. Reads return it
  only when `kinds` names it. Interface 8 adds `SkillLoad` and
  `SKILL_LOAD_VERSION`; the version starts at 1 so a caller that stores loads can reread
  old transcripts when the mapping changes.
- The page server's new `/api/shells` read gives a Claude Code or Codex session's
  background shells, including those started by its subagents or spawned threads: the
  command, start and end, status, exit code and last 4 KiB of output. It reads each
  harness's own records incrementally. An ended Claude Code shell's tail is copied on the
  first read into private `shell-tails.jsonl`, capped at 4 MB with one older generation;
  Codex keeps its tail in the rollout. The module declares that store, doctor reports its
  size, and the retention note names it. OpenCode answers with no entries. A Cowork
  session read from its `audit.jsonl` gives its shells and its inline subagents' shells.
- A session's page draws its background shells: each start and end is a Background item
  in the thread, a running shell is a chip in the dock beside the busy subagents, and a
  shell opens in the pane with its command, folder, times, exit and the last of its output,
  stripped of the terminal's escapes. An open shell reads running only while turns lists
  the session (on Codex, only while turns' whole agent list names it); a running Codex
  shell shows turns' live tail where it is newer, read every 2 seconds while its pane is
  open.
- A Codex subagent thread's and an OpenCode child session's page names its parent session
  in the head as a link to the parent's page, and its `Parent session` header fact is a
  link there too.
- Lines and the page name harnesses from the core harness table, including names added
  or changed in Moxi's settings.
- Harness folders and their home-variable names come from the core harness table. Session
  roots and retention files now follow `USERPROFILE` when a Windows environment has no
  `HOME`; Codex paths also expand a quoted `CODEX_HOME="~/x"`, an edge where Codex itself
  does not expand the tilde.

- The package metadata names Linux, macOS and Windows as the systems CI covers.
- A session's address opens its own page. Its head names the session by the name comms
  bound to it, else by the list's name, with where it runs, launcher's state of a running
  launch, and its facts: `Session` (with the launch's effort, how many prompts a person
  typed in it where sessions counts them, and usage's cost and context), turns' `Now` with the open questions that don't block it, the `Round` step,
  `Cache`, and `Mail from`, who mailed the name, what it sent and the mail held for it,
  each name opening its latest message. Under it, the Activity line counts the thread's
  items in five kinds, with `Just the chat`; the levels are kept in the browser for
  every session. The thread sets hooks, comms' mail, rounds' events and questions and
  subagents' starts and ends by time among the session's messages, with the tool calls
  between two messages folded, each kind's card bordered in its kind's colour. At the
  desk a dock holds rounds' answers, the busy agents and comms' message box while the
  session holds its name. Each module's pieces are read and drawn only where it is
  installed.
- On a session's page, `Resume` says what resuming costs while the session's cache is
  cold: usage's figure for writing the context to the cache again, with the cache-write
  price it used as its hover. Without usage or cache it is not shown.
- The Activity line's chips open a `Levels` row: a `Hidden` / `Minimal` / `Shown` switch
  per kind, `Show only` and `Hide only`. It starts open at a desk's width and closed on a
  narrow screen.
- A session's page has ui's reading pane. A Claude Code subagent opens there from the
  dock, its Background card and the subagents list, and its address
  `claude/<session>/<agent>` now opens the parent's page with the pane on it. At the desk,
  `Questions N` opens the one answer place in the pane, rounds' answers for every running
  session's open questions, and a question that arrives in another running session raises
  ui's toast, whose `Show` opens it.
- A session's page lists launcher's running sessions beside it, a `Running` column at a
  desk's width and a `Session` picker on a narrow screen, each with where it runs, what
  turns says is busy, its held mail, its open questions and launcher's state, opening its
  page. The list's running rows show launcher's state too, a row whose session comms
  binds shows the mail held for the name, and an opened row's `Read the transcript` is now
  `Open`, to the session's page.
- With the `projects` extra, the list's `Project` filter stands in `Folder`'s place, its
  menu the projects that hold the listed sessions' folders, and the address keeps it as
  `project`. A row, and a session's page, name where the session ran by the project that
  holds its folder, else by the folder. The Projects page's `Sessions` link opens the
  list narrowed to that project. Rows of `/api/list`, `/api/more` and `/api/session`
  carry `project`, and `/api/folders` answers `projects` and `projects_detail`.
- An opened session's foot and a session's transcript link `Resume`, which opens Home's
  box on that session, where launcher can resume it: launcher's past-sessions entry for
  the session says so (`/api/sessions?session=<id>`). A session launcher never launched,
  a live one, every session without launcher, and every session on the phone, where Home
  seats no box, draw none, and a Claude Code subagent's transcript draws none. The harness command line stays; on a row that links `Resume`
  its label reads `Resume command`.
- Sessions reads Pi's session files, in the module `moxi_sessions.pi`: a
  `<time>_<id>.jsonl` file it is handed, in either of Pi's layouts (under a `--<cwd>--`
  folder in Pi's `sessions` folder, or flat in a session folder Pi is set to), with the
  folder-name rule and the session id a file's name carries; the header (working directory,
  start, the file a fork came from), the conversation along the last entry's branch, and
  a line mapper into the shared records. Each request names its provider, model, usage
  and Pi's cost, with its API in `extra` under `api`; a fork's copies of its parent's
  entries are marked carried (`is_carried`), and a `fork` marker stands where the fork's
  own entries begin. A mapper whose read starts past line 1 reads the header from the
  file's path. Versions 1 and 2 are read as Pi migrates them; a newer one is unreadable.
  The test kit gains `PiSession`, `fork`, `pi_usage` and `research_pair`. Nothing lists
  or reads Pi's sessions through a command or the api yet.
## 0.2.11 (2026-11-29)

- Grok Build joins the session readers as `grok`: sessions discovers its
  `updates.jsonl` stores, maps messages, thoughts, tools, turn completion and token
  usage, lists and resumes sessions, reads incrementally and backward, and exposes them
  through the CLI, connector, page, window block and read API interface 8.
- The connector's `list_sessions` and `read_session` answers now carry every displayed
  fact in their structured values and render their text from those values. They add
  `around`, `around_shown`, `turns`, `heading`, `source`, `unscanned`, `changed_shown`
  and `at_shown`. Raw `started`, `changed`, `around` and `at` times use ISO 8601 with the
  shown zone's offset; the `_shown` fields follow the configured zone and clock. The
  connector dependencies now require the releases that provide these time and
  answer-contract APIs.
- `Keep warm` is gone from the running group: a waiting session nothing keeps warm is a
  plain warning with `Open` alone, and keep-warm is set at launch. The page no longer
  posts to launcher's `/api/keep-warm`.
- A new record kind, `hook`, reads what Claude Code and Codex record of their hooks.
  Claude Code supplies added text, Stop blocks, denied permissions and refused tool
  calls. Codex supplies hook-context developer messages, Stop prompts and call outputs
  marked by its fixed PreToolUse refusal words; a refused call's result stays a
  `tool_result` too, and a paginated history's duplicate completed Stop item is skipped.
  `moxi sessions read` prints each as `Hook added` or `Hook refused` with its label and
  text. A Codex session's opening hook context in its first turn, through its first
  model response, is included in `start_hooks`.
  Readers that ask for their own kinds get the same records as before.
- The page's routes carry facts its next page draws: `/api/window` rows carry `writer`;
  `/api/session` carries `prompts` (the messages a person wrote) and `start_hooks` (the
  opening hook records); `/api/subagents` entries carry `started`,
  `last_at` and `ended`; and `/api/list`, `/api/more` and `/api/folders` take a
  `project` filter, refused without projects. The count, the start hooks and the
  subagents' ends are kept per transcript and read on as it grows.
- A transcript written again at its path, in place or as a new file that took the old
  one's inode, has its start hooks and its subagents' ends read from its start. A
  longer one was read on from where the old file's read stopped, so it kept the old
  file's hooks and ends. Each read now keeps the SHA-256 of the bytes before where it
  stopped, and reads on only while they are unchanged.
- The list's find (the page's find field, `/api/list`, `/api/more` and `/api/folders`,
  and `find` on `sessions_list`, `sessions_more` and `session_dirs`) also matches part of
  the name typed for a session in Claude Code, without regard to case, as the row shows
  it; a title the harness made up and what was said in a session are not matched. The
  field's placeholder reads `Find a session by its name, id or folder`. A find reads the
  last turn of each Claude Code session its id and folder did not match, once until the
  file changes, and the catalog keeps up to 50,000 names in place of 5,000.
- `read_session`'s 40,000-character cap counts the whole answer, the text and the
  structured rows as JSON together, where it counted the text alone and an answer could
  run to about twice the cap. Past the cap the oldest turns go first on either side of
  `around`, so a turn after `around`'s goes before a newer one; `around`'s turn, or the
  last, still stays.
- The `connector` extra brings the `secrets` extra with it, so
  `moxi install sessions --with connector` alone gives `list_sessions` and
  `read_session` that redact and answer, where before they refused `redaction-off` until
  secrets was installed too.
- `moxi sessions read --results` prints each tool result's output under its `Result:`
  line, and `--json` gives each tool result row `output`, `output_cut_chars` and
  `withheld_why`. The output is redacted with the read's redaction before it is cut to its
  first and last 4,000 characters, and a line names how many characters were cut between
  them. A result whose call names a secret path, or whose call is not in the turns read,
  says its output is withheld. Without the secrets module `--results` refuses (exit 3).
  Without the flag the read prints what it did before; the page and the connector's
  `read_session` are unchanged.
- The transcript-read guard reads shell text through turns' shell reader (`read_shell`)
  in place of a splitter of its own, and finds the scripts a command hands a shell with
  turns' `shell_scripts` in place of its own `-c` finder. It now reads a `$(...)` inside
  double quotes (`echo "$(cat <transcript>)"` is refused) and `$'...'` as the shell does,
  so a command after one is no longer missed. Each word bash makes of an unquoted `${...}`
  default or alternate is judged as a word (`cat ${x:- <transcript> }` and
  `cat ${x:-<transcript>}` are refused). It reads more scripts, each in its shell's
  language: a heredoc or here-string fed to a shell, literal text `echo` or `cat` pipes
  into one, `pwsh` and `powershell` scripts, `cmd /c` scripts, and `-c` after long
  options or with an option that takes a value (`bash --login -c`, `bash -co pipefail`).
  A heredoc's body fed to anything but a shell is no longer read as commands; an unquoted
  one's substitutions still are. `readguard.split` and `readguard.SHELLS` are gone;
  `readguard.commands(text, dialect, depth)` reads a call. The `turns` extra asks for
  moxi-turns 0.2.8 or later.
- With cache installed, a row of `Active recently` ends its first line in `warm until
  <time>` or `cold`, from cache's clock record for the session, and turns cold at its
  time; opened, it has a `Cache` line linking cache's page. A day's rows say nothing of
  cache. On a running launch launcher's cache fact
  wins, and cache's is used only where launcher gives none. The page reads cache's
  `/api/clocks` and follows its topic `clocks` at the desk; without cache, and on the
  phone, nothing of it is drawn and cache is not read.
- The list's find reads the list again through moxi-ui's `readLater`, so the page root's
  `data-reading` mark counts that read from the keystroke until the list it brings is
  drawn, and a test's press waits for it. A user sees no change. The `ui` extra asks for
  moxi-ui 0.2.8 or later.
- With turns installed, a running row on the page says its live state, in the words turns'
  Live sessions panel uses: `working` while a turn is open, what is busy (`1 subagent
  busy`, `2 shells running`), and a dim line when turns can't read the session. An opened
  running row adds turns' `Now`, `Agents` and `Prompt box` lines. The page reads turns'
  `/api/sessions` and follows its topic `sessions` at the desk; without turns, and on the
  phone, nothing of it is drawn and turns is not read. turns' `Live sessions` leaves the
  band of pages while sessions is installed, and the list links it beside its count.
- sessions' connector tools need the secrets release with `chat_redact` (and its
  `between` step) and the connector release with `Limit`. No released version of the two
  carries them yet; the floors rise when they are released.
- The folder's last-part cut runs inside `chat_redact` between its two passes too, so a
  secret that holds `/` can't be split by it; a folder the first pass ends inside a
  placeholder shows the placeholder. In the path cut, a redaction placeholder counts as
  part of the path, so `/home/you/[REDACTED:x]/dir/name` shows `name`. A refusal, an
  `unlisted` root or its reason, and `unknown-session`'s archive folders cut each path
  sessions holds (the root, the archive folder, the session's file and its folder) to its
  last part wherever it occurs, and a path under its top folder, so a path outside the
  cut's roots (`/data/sessions`) no longer leaves whole.
- `read_session` cuts every local path it shows to its last segment and every loopback
  origin to `local`: message text, tool-call lines (`Read(/home/you/x.md)` shows as
  `Read(x.md)`), the title, the folder and refusal texts. The cut runs inside secrets'
  `chat_redact`, between its two passes, so the last redaction sees the text sent; the
  secret-path test still reads the raw input. Interface 7 gains `cut_local`, the one
  cut, which `list_sessions`' refusal reasons use too, the same way. The folder keeps its own
  last-part cut. The gate refuses `redaction-off` when secrets' `chat_redact` takes no `between`.
- `read_session` on the connector: part of one session's transcript, the last turns or
  the turns around a time, a subagent's own transcript with `agent`. A message's text
  shows only where its record names the person at the prompt, the model's own turn or
  another agent's session as its writer, or where the writer isn't recorded and the text
  opens with no tag; a text that opens with an output wrapper never shows. Every other
  message is one line of its kind and size, a tool result its size and whether it failed,
  and a tool call its redacted summary, or its tool and path only when its input names a
  secret path. Text goes through secrets' `chat_redact` whole, then is cut at 4,000
  characters; an answer holds at most 40,000, the oldest turns going first. The redaction
  gate now also needs secrets' `secret_path`, and refuses `redaction-off` without it.
  The README's "In the Claude apps" section covers both tools and the install line,
  `moxi install sessions --with connector,secrets`.
- A `connector` extra and a `moxi.connector.providers` entry: the public MCP host serves
  `list_sessions` to the Claude apps. Each row gives the session, harness, kind (`main`
  or `program`), start and last change in UTC, the name, and the last part of its folder
  only; names and folders go through secrets' `chat_redact`, and roots that couldn't be
  listed are named by their last part with every path in their reason cut the same way.
  Every tool refuses `redaction-off` when secrets or a chat set can't run, and runs
  under the host's shared limit. The `secrets` extra now brings personal-data's
  validators too. `moxi sessions read` finds a session through the new `locate` and
  reads turns through `view.turns_last` and `view.turns_around`, unchanged in what it
  prints.
- Interface 7: `writer(record)`, who a message's harness says wrote it, and `OPENING`
  with `opening(text)`, the characters every test of what a message opens with skips
  first, with `OUTPUT_WRAPPERS`, `opens_with_output` and `opens_with_tag`. A message
  record gains `origin_kind`, the kind its line's own `origin` object names (None when it
  has none), which never falls back to `userType`. Claude Code's and Codex's wrapper tests
  skip the opening set rather than `str.lstrip()`'s, so a wrapper after a zero-width or
  other format character now marks the message injected too.

## 0.2.10 (2026-11-20)

- `records_since`'s batch names the Claude prompt ids its lines moved the turn to,
  in order (`Batch.prompt_ids`), a prompt that drew no request included, whatever kinds
  the read keeps and with no line decoded beyond those a filtered read decodes now. The
  batches of a transcript from no cursor name every prompt id it wrote. A Codex or
  OpenCode batch's is empty.
- `read` and `list --text` redact a secret beside a `gitleaks:allow` mark or on a line a
  rule's allowlist names, and a token an invisible character splits, through secrets'
  `redact`, which no longer keeps either. sessions' code is unchanged; tests pin it.
- The page's list keeps its filters, find text and how far each group was paged in its
  own address (`/m/sessions/?harness=claude&when=7d&more=recent:1`), so Back from a
  transcript, a reload and a shared link bring it back as it was; Back and a reload also
  keep the rows opened and the scroll. A list change rewrites the address and adds no
  history entry. A transcript opened from the list carries the query, and its link back
  uses it. What an address holds that the list does not take is named above the list.
- With launcher installed, the page's list starts with the sessions launcher runs now,
  under `N running`, named, placed and ordered as Home draws them, each with its cache
  fact, and `Keep warm` at the desk for a waiting session whose cache a press would
  cover. The page reads launcher's `/api/running` with each list read, follows its topic
  `running` at the desk, and posts to `/api/keep-warm`. A running session is not drawn
  again in the other groups. A Claude Code transcript reads launcher's
  `/api/state?session=<id>` once, and its start line says `Started ... by hand` where
  launcher refuses the session as never launched and its head names an entrypoint that
  isn't a program's. `by_program` in `/api/list`, `/api/session` and `Details` is now
  false for such a head (it was null), true for a program's, and null where the head
  wasn't read and for Codex and OpenCode. Without launcher the page is as before.

- With the `ui` and `projects` extras, a `project-facts` component reports to the
  Projects page each project's last activity and sessions active recently, the opened
  project's `Sessions` row and Remove's `Stays` line, and the folders worked in this week
  that no project holds. Its read is the page server's new `/api/projects`, which folds
  the sessions into projects through projects' read API. The new optional extra
  `projects` takes `moxi-projects` 0.1.4 or later; one without interface 2 reads as
  absent.

- Archive folders (interface 6): `claude.archives` and `codex.archives` name folders of
  older transcripts, laid out as the harness's root, read after the live root in order;
  a session an earlier folder holds is read from there only. `archives.answer_wait_s`
  (5 seconds) bounds one call's wait for them, tested together in child processes; a
  folder that doesn't answer is offline, never empty or a miss. New in the API: `corpus`,
  `find(..., include_archives=True)`, `Found.unknown`, a listing's `is_archive`,
  `absent`, `empty` and `shadowed`, `archive_dirs`, `archive_answers`, `ArchiveAnswer`,
  and `Retention.archive_dirs`. `find` with no root and `sources` still read the live
  root only. `moxi sessions find` and `read` ask the archives when no live root holds
  the session and say "unknown" when a folder didn't answer; `root` names them;
  setup and the doctor's new `archives` row test them; the transcript-read guard counts
  them as transcript roots by their written path. sessions writes nothing in them.
  `find`'s `--json` and `Found.as_dict` gain `unknown`, `root --json` gains `archives`.
  Callers that compared those documents whole must allow the new keys.

- Every setting carries page fields, which `moxi config sessions show --json` prints
  and the settings page draws: a plain label, a line where the label can't carry it,
  the transcript folders and the transcript-read guard shown first, and a can-hurt mark
  on turning the guard off. sessions needs moxi 0.1.9 or later.
- `moxi_sessions.testing` has `today_at`, which times a record a test means to be today
  so it stays on today's local date in the first minutes after midnight.
- `moxi sessions read` without `--harness` reads the session from whichever harness's
  root holds it, where before it read Claude Code's only. When more than one harness
  holds the id it names them and exits 2; when none does it says what each was asked
  and exits 1. `--harness` reads only that harness, as before.

## 0.2.9 (2026-11-10)

- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_sessions.api`: `sessions_folders` is now
  `session_dirs`; `moxi_sessions.api.sessions_list`: `folder` is now `work_dir`;
  `moxi_sessions.api.sessions_more`: `folder` is now `work_dir`;
  `moxi_sessions.api.sessions_newest`: `folder` is now `work_dir`.
- A list row's `prompt` is the newest message in the whole session that the record marks
  as typed by a person, and nothing else. It was looked for in the last five turns only.
  A session with no such message has no `prompt`. Codex and OpenCode rows have none:
  sessions reads no typed mark from their records (the README says what Codex would
  need).
- The read for it: a session is read from its start once, whatever its size, and where
  that read ended is kept in memory. An unchanged file is not read again, and a file
  that grew is read from the kept place only, so a list over long sessions that are
  being written pays for their new lines and not for their length. A file that shrank,
  was written again or was replaced is read from its start. A last line with no newline
  yet is not read until it has one. The README states what is kept and the two changes
  to a file this read does not see.
- `moxi_sessions.catalog`: `PROMPT_TURNS` is gone, and `Tail` no longer has `prompt`.
  New: `TYPED`, `WINDOW`, `Kept`, `PromptRead`, `read_prompt`, `reads_prompt` and the
  counters `Catalog.prompt_reads`, `prompt_whole` and `prompt_bytes`.
  `moxi_sessions.claude` has `may_be_typed`, which tells from a line's bytes whether
  it can hold a typed message. It says no for no line the decode would read as typed:
  a line that writes the key or the kind with an escape, or is in UTF-16 or UTF-32, is
  left to the decode.

- The page lists the sessions at its own address: the ones started in a terminal that
  changed in the last hour, then a group per day and `Earlier`, each row named by its
  typed name or its folder and start, with the newest typed message as its second line.
  A day folds past eight rows, and the sessions a program started sit behind one line
  under their day. A find field (a session id or part of a folder's name) and three
  filters, Folder, Harness and When, narrow the list, with the count beside them. The
  list is read again every 30 seconds while its tab is visible. A harness whose sessions
  could not be read, and Codex sessions left out because they are compressed, each get a
  line under the list.
- A row of the list opens in place: the newest typed message and the reply after it, the
  session's subagents, a `Session` line (harness, model, start to last change), the
  harness's own resume command with `Copy`, and under them `Read the transcript`, which
  goes to the session's address, and `Copy id`. The session is read when its row is
  opened, and again only when a newer list shows it changed.
- The form that asked for a harness and a session id is gone: type the id in the find
  field.
- A session's own address has a new header: `Sessions`, which goes back to the list, and
  the session's name as the list names it; under it the harness, the model and from when
  to when. The page's heading and its opening sentence are gone. What the old header
  listed (the harness's name, the id, title, directory, last activity, version, parent
  session, entrypoint, the file read) is behind `Details`. A subagent and a session
  another one started keep a heading by id or title, with those facts in the open. The
  turns, "Earlier", `Refresh` and the subagents are as before, without the accent,
  warning and error colours. A tool result that failed starts with `Failed` and the
  message Claude Code writes for a request that failed starts with `Error`, each in the
  heavier weight, here and in the window block. A read on its way and a read that failed
  each say so in words. The header's name and facts come from `/api/session`, the read an
  opened row of the list makes, asked beside the turns: it does not search every
  session's first lines as the list's find does, so on a page server's first open the name
  comes a fraction of a second after the turns rather than seconds after them. A transcript says only its own reason for a read that failed; the list's
  line for a harness whose sessions were not all read is not drawn over it.
- `/api/list` and `/api/session` carry `home`, the home folder of the account the page
  server runs as (null when it has none), marked as a path. `/api/session` also carries
  `today`, the server's local date, as the list does. The page writes a folder
  under it with `~`: the resume line's folder, the path in the Folder menu and the
  directory in `Details`.
- The README says how to read the page and lists what the page leaves out, each with
  what it needs.

## 0.2.8 (2026-11-10)

- Interface 5, which is interface 4 plus `session_facts(keys)`: for up to 200
  `(harness, session)` pairs, each session's name, folder and start, in the order asked.
  The name is the one a list's row carries, read by the same code: the name typed for
  the session in the harness, never a title the harness made up, and None for a Codex or
  an OpenCode session. A pair that is no main session of any root has no item, and the
  answer's `roots` names the roots that were not listed whole. It raises ValueError for
  more than 200 pairs, a key that is not a pair and a harness that is not one, and never
  for a session that cannot be read.
- What it reads: each root's listing, then of each session it answers the first lines
  and one turn, the last; no turn of a Codex or an OpenCode session. It keeps a name or
  None for at most 5,000 sessions, in memory, and no other text of the turn. A session a
  list has read is named with no further read, and a list reads the last turn of a
  session that was only named, so a row loses nothing to the cheaper read.

## 0.2.7 (2026-11-10)

- New command `moxi sessions list [--harness H] [--since TIME] [--folder PATH]
  [--limit N] [--text] [--json]`: the main sessions of the three harnesses, newest change
  first, 30 unless asked, one line each: when it started, when it last changed, its
  harness, its name or folder and its id. It prints what was said in a session only with
  `--text`, redacted when the secrets module is installed.
- Interface 4, which is interface 3 plus the list: `sessions_list` (the sessions counted
  and cut into the ones active recently, seven days and the rest), `sessions_more`,
  `sessions_newest`, `session_dirs` and `session_opened`. Each reads through the
  calling process's own memory and takes no cache from its caller.
- What a list reads: each root's listing; the first lines of every session of the days
  it returns, shown or not, and of every Codex rollout, once each; and the last turn of
  the rows it returns. Asking by folder or by `find` reads every session's first lines
  once. What was read is kept in memory, and nothing is written to disk.
- A list tells a harness that is not on the machine from a root that could not be read.
  A harness whose default root does not exist gives nothing: no count, no reason. A root
  a setting names that does not exist, and any root that exists and cannot be read, is
  named with its reason, and no count is given for that harness. A root listed in part
  is named with how many folders and files under it could not be listed, since its counts
  leave their sessions out; a session whose subagents folder could not be listed has no
  subagent count.
- `Header` has `started`, when the session's record begins, and a Codex header's `meta`
  holds line 1's `timestamp`.
- New setting `list.recent_s` (3600): how many seconds after its last change a session
  counts as active recently.
- With the `ui` extra, the page server answers four more reads, `/api/list`, `/api/more`,
  `/api/session` and `/api/folders`. The page does not show them yet.
- `moxi_sessions.resume` holds each harness's command for picking a session up again,
  checked against Claude Code 2.1.322, Codex 0.153.0 and OpenCode 1.18.34.

## 0.2.6 (2026-11-08)

- Docs name turns' `guards.run` key.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_sessions.api.projects_root`: `environ` is now `env`;
  `moxi_sessions.api.read_back`: `head` is now `read_head`;
  `moxi_sessions.api.records_back`: `head` is now `read_head`;
  `moxi_sessions.api.retention`: `environ` is now `env`; `moxi_sessions.api.root`:
  `environ` is now `env`; `moxi_sessions.api.Window`: `has_earlier` is now keyword-only.
- New setting `guard.transcript_read_escapes`: the verbs of this environment's `moxi`
  whose commands the transcript-read guard lets name a transcript path. The default is
  `["sessions"]`; add a module's verb to let it through too.
- sessions needs moxi 0.1.6 or later.
- The README installs from PyPI, links to the core's README for the `moxi` command, and
  its links work from PyPI. The package declares keywords and classifiers.

## 0.2.5 (2026-11-07)

Not published.

- New guard for turns, `sessions.transcript-read`: once it is on, an agent's Read, Grep or
  Glob of a path under a transcript root, or a shell command naming one, is refused and
  pointed to `moxi sessions read <session>`. A simple command that runs `moxi sessions`
  passes. Off by default; its switch is `guard.transcript_read`, and the install asks
  about it.
- New extra `turns`, which installs moxi-turns to enforce the guard.
- New doctor row, `guard`: `off`, `ok` when the guard is on and turns enforces it, or
  `warn` when it is on and nothing does.

## 0.2.0 to 0.2.4 (2026-10-30 to 2026-11-06)

Not published; summarised from the repository's history.

- One record shape for every harness: `request`, `message`, `tool_call`, `tool_result`,
  `marker`, `limits`, `malformed` and `other`, with an `UNKNOWN` value that is neither
  None nor zero. Claude Code's transcripts, Codex's rollouts and OpenCode's database all
  map into it.
- `find`, `sources` and `subagents` for Claude Code, Codex and OpenCode. `find` names
  every root it asked and what each answered. `moxi sessions find` takes `--harness
  opencode`, and `moxi sessions root` prints all three roots and where each came from.
- The doctor gives one row per harness root.
- `moxi_sessions.api` offers interface 2, imports each name on first use, and exports the
  reads, the shape and the record kinds. A forward read that keeps only some kinds does
  less work per line.
- `moxi_sessions.testing` writes Claude Code transcripts and subagent files for tests.
- A message says who submitted it (`injected`): true when the harness's own field names
  something other than the person at the prompt, false when it names the person or the
  message is the model's, unknown when the harness doesn't say.
- `moxi sessions read SESSION` prints part of one session: its last five turns, `--turns
  N`, the turns `--around` a time, or `--all`; `--json` gives the rows the page gets. With
  the new `secrets` extra it redacts credentials first.
- `retention()` reads how long each harness keeps its transcripts. It changes nothing.
  The doctor has a retention row, and setup prints the same lines. Interface 3 is
  interface 2 plus `retention()`.
- With the new `ui` extra, sessions has a page in Moxi's browser shell that shows one
  session's last turns and its subagents, and a `window` block other pages can place.
  The extra needs moxi-ui 0.2.

## 0.1.1 (2026-10-22)

- A README and the MIT license.
- Test names and docstrings describe the reference readers as what they are.
- The source distribution lists the paths it includes.

## 0.1.0 (2026-10-21)

The first public release.

- Read-only readers of Claude Code transcripts and Codex rollouts, through one line
  decoder, and a backward read of a record.
- `moxi sessions find SESSION [--harness claude|codex]` prints where a session's record
  is, or every root it probed and why none held it. `moxi sessions root` prints the
  Claude Code projects root and where it came from.
- `moxi_sessions.api`, interface 1.
- Python 3.11 or later.

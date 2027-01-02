# Changelog

## Unreleased

## 0.1.3 (2027-01-01)

- 0.1.2 was never published on PyPI. An upgrade from 0.1.1 brings the changes listed
  under it below as well.
- `moxi memory search` answers its filters from the index's own indexes and ranks inside
  them, so a search with a common word on a large index prints in seconds; the hits and
  their order are as before. A session whose project label changed is found whole under
  its new label, rows read before the change included, and each hit shows that label.
  The plain text counts the rows only to say `no match in N rows`. The library's
  `search()` takes `counted=False` to skip the count (`rows` is then None), `timeout_s`
  to bound the whole search, with `Result.partial` saying the time ran out, and
  `should_stop`, which ends it with `SearchStopped`; `moxi_memory.api` offers them as
  interface 6.

- A `moxi memory reindex` typed while another rebuild is going, or is asked for and
  hasn't begun, no longer promises that it drops no session when the index was stored
  under an older redact version. That rebuild runs after the other one, as an ordinary
  rebuild, so it says so and that it then drops each session whose transcript is gone
  (each newer one, with old sessions off). The command records the rebuild it asks for
  before it starts the child, so one typed right after it finds it.
- `moxi-memory-ingest --rebuild`, `--relabel`, `--all` and `--walk --asked` on a machine
  where memory was never set up now say so on stderr, name `moxi install memory
  --setup-only`, and exit 3, so a script that asked for one doesn't take it for done. The
  starts Moxi makes by itself, the timer's plain `--walk` among them, still exit 0.

- Memory indexes uploaded chats by default when sessions offers interface 23. Use
  `moxi memory search WORDS --harness chat` to filter for them. `search_memory`
  gives app-qualified ids that `read_session` can open.

- The doctor now explains every Memory problem in a plain sentence, with the remedy in
  words and a command you can copy when it can be run on its own. Where `moxi memory
  reindex` would lose what the index held from before memory was set up, as with old
  sessions off and an index that can't be read, the command stays in the words with what
  goes, and there is none to copy. Compressed Codex rollouts no longer name `moxi memory
  ingest`, which can't read them. The Modules page shows Memory's short line, and the
  catch-up timer has a name and says what it is for.
- Keep the `start.order` warning and repair in `moxi doctor memory` when an older
  turns requires memory to be listed for its start text to appear.
- `moxi doctor memory`'s `start` row no longer warns when `memory` is not on turns'
  `start.order`: turns asks memory at every start, and the list only sets the place of
  its start line and lists. The row is `ok` there and says so, and its fix
  `moxi config set turns start.order --add memory` is gone. It warns only for a harness
  whose start plan skips memory for another reason, and gives that reason in the plan's
  words. The README names turns' `start.left_out` as the way to turn memory's start
  text off (`moxi config set turns start.left_out --add memory`), and says memory is
  still asked at each start, so it still records the session.
- `moxi install memory` can ask one question, and only you: whether to turn Claude Code's
  own auto memory off, which changes a file that was yours before Moxi. You are asked
  when you type the install at your own terminal, the first time memory is set up here,
  if its settings can be written. Enter leaves auto memory on. An update asks nothing.
  An install that an agent, a timer or a script with nobody at its terminal runs asks
  nothing either and leaves Claude Code's settings file byte for byte as it was.
  Where Claude Code's folder holds only what Moxi put there, setup asks nothing and
  writes nothing. That is an empty folder, a skill Moxi placed, and a settings file that
  holds nothing but the status line Moxi just wrote. Where the folder holds something of
  yours, setup asks even when there is no settings file. A yes then creates the file
  with auto memory off. Enter writes nothing.
  Setup no longer prints the key to
  set by hand: the list the install ends with names auto memory under what is yours, with
  the command that changes it when the settings can be written. Otherwise the list gives
  the reason, including the file or folder to make writable if it lacks write access.
- `moxi memory auto-memory disable` and `moxi memory auto-memory enable`, new, turn Claude
  Code's auto memory off and back on at any time, without a question. Each sets
  `autoMemoryEnabled` in Claude Code's user settings file and keeps the other keys and
  any UTF-8 byte-order mark.
  A file that says so already is left alone. `enable` tells you when
  `CLAUDE_CODE_DISABLE_AUTO_MEMORY` keeps auto memory off all the same. On a machine
  without Claude Code, and where the file can't be parsed or written, they change nothing,
  say why and exit 1.
- The list `moxi install memory` ends with, which `moxi modules --choices memory` shows
  again, has memory's own lines: "Reading your past sessions" with
  `moxi memory old-sessions disable`, Claude Code's auto memory with the command that turns
  it off or back on, and the timer as "Hourly catch-up read", which an install leaves off.
  Each extra that isn't installed opens with what you get from it.
- memory's setup no longer repeats how long each harness keeps its transcripts. sessions'
  setup prints that, and `moxi doctor sessions` shows it at any time.
- A new install starts reading past sessions in the background without asking. To keep
  them out from the start, use `moxi install memory --set ingest.old_sessions=false`.
  Search, status and the doctor show how far the first read has got, and
  `moxi memory search --json` adds `old_sessions` with that progress. A later turn can
  pick up an interrupted read.
- On Windows, an open reader holding the old index file no longer makes a rebuild fail
  when switching to the new index: the old file stays until a later read removes it.
  Turning old sessions on, setup, and `moxi doctor memory` now also say when the file
  naming the index can't be read.
- memory no longer removes its index when `index.current`, the small file naming the index
  in use, is lost: missing, cut off, or naming a file that is gone. It began an empty index
  then, and the sessions whose transcripts are gone couldn't be read again. With one index
  file there it goes on with that one and names it again. With more than one it stops,
  removes nothing and names them, and you write the one to keep into the file.
- Old sessions, those from before memory was set up on the machine, have a switch.
  `moxi memory old-sessions disable` leaves them out from then on, whatever starts a read;
  new sessions are still read. A read of old sessions that is running stops, as a rule
  within seconds, and what was read stays searchable, through a rebuild too: one that can't
  read the index in use, or finds that a newer memory wrote it, stops and leaves it as it is.
  `moxi memory old-sessions enable` reads everything left out, in the background. The
  switch is config `ingest.old_sessions`, on by default. While it is off, new turns in a
  Codex fork of an old thread are missing, as are those of a fork whose first thread can't
  be found.
- `moxi memory old-sessions remove` takes what was read of old sessions out of memory once
  they are off, and `disable --remove` does both. It says how many sessions go (including
  sessions from excluded harnesses and entries held only in the session table) and how
  many of them can't be read again (including files whose folders or files can't be
  opened), and asks first; without a person at a terminal it needs `--yes`.
  Newer sessions stay, also those whose files are gone, but for two things of Codex: a
  session forked from an older one, which can hold copied lines of it and is left out until
  old sessions are read, and lines whose age can't be told in a session without a file. It
  names the memory snapshots and exports that still hold old sessions and leaves them. It
  is finished after a held lock or a kill, and `enable` calls it off. A `moxi memory
  reindex` (with or without `--relabel`) asked for while a removal is pending joins that
  removal so newer sessions whose files are gone stay. Over an index damaged in part,
  `remove` stops cleanly, exits 1 and says how to build anew, and `disable` turns old
  sessions off and says what was read stays.
- An update starts no read of old sessions that you hadn't started: where none had begun,
  it turns `ingest.old_sessions` off, and setup says so and names the command that turns it
  on. Where one had begun it stays on.
- `moxi memory ingest` and `reindex` say from when on sessions are read while old sessions
  are off. Before memory's setup has run nothing is read, and both say so and exit 1.
- A read or rebuild that can't open the small file naming the index in use stops and
  leaves the index as it is. It took that for no index and began an empty one in its place.
  `ingest`, `reindex`, `import`, a search, `status` and `moxi doctor memory` name the file.
- A transcript of more than 8 MiB whose read was cut off is read on at the next walk. It
  counted as read to its end until it grew.

- The maximum text size in an agent's start preview includes the separator even when
  its session list exceeds the estimate.

- memory answers turns' start count (the `moxi.turns.start_previews` group) with its
  start line and its list of past sessions with their kept lines, built by the functions
  its start rows use, read before the launch from stores it leaves as they were, and with
  the most the text grows to for an agent with a name. A launch that goes without
  memory's start text (turns' `start_text_off`) gets no reminder at its prompts either;
  its prompt note still comes, opening with `memory: parts of this prompt that past
  sessions mention`, and `weigh.note` takes `opens_with_reminder=False` for it.

- The index keeps the prompts a person typed in a table of their own, `typed` (schema
  5): each row of kind `user` with writer `person` in a main session. Triggers on the
  rows table keep it in step with every insert, change and delete. A generation at schema
  4 gains it when memory next writes to it: the step reads the rows table once while it
  holds the writer lock, about half a second for a million rows (a 650 MiB index) whose
  file the system has cached, longer from a cold disk; searches go on meanwhile, and no
  transcript is read. An older moxi-memory refuses to read a schema-5 generation
  (`written by a newer version`), and so does a process still running the older code
  until it restarts.
- `moxi_memory.typed.find_typed(text, *, timeout_s)`, the entry point `memory` of the new
  group `moxi.sessions.typed`, finds the sessions whose typed prompts hold every word of
  `text`, each with its newest matching prompt's time and text, within 100 ms on 10,000
  typed prompts. `{}` is no match (or an empty `text`), None says memory can't answer
  now (no index, its first full read unfinished, a schema without `typed`, a file of it
  that can't be opened), and `TimeoutError` says `timeout_s` ran out: every wait, for the
  index's lock and SQLite's, lasts only what is left of it. A search of any length, a NUL
  in it or in a prompt included, is answered. It leaves out a launcher's brief or
  handoff, a slash command's wrapper, output wrappers, and on Pi a message that opens
  with an attached file's or a skill's body.
- `index.open_read` takes `deadline`, a `time.monotonic()` value: each of its waits, for
  the generation's lock and for SQLite, then lasts what is left of it.
- `moxi memory import` writes a row whose key it has already written as an upsert, as
  ingest does, so the full-text index and `typed` keep only the last line's text.
- `moxi memory export` reads a relative local remote address, one with a leading dot or a
  bare name such as `proj-remote.git`, from the folder git reads it from, the top of its
  work tree, on the project's side and the export folder's, so a relative `origin` of the
  project's own repo is refused wherever the export runs.
- Wherever memory lists a session of the caller's own, the row ends with the one line
  sessions keeps for that session (`descriptions`, through a sessions that offers
  interface 22): in the start list (`your last sessions (<name>):`), in `moxi memory list`
  and its `--json` (`description`), and in a chat's `yours:` rows of `Recent sessions`. A
  line that is missing, late or can't be read leaves its row without one, within the
  answer's bound of today. The start line names `moxi memory list` and says
  `moxi sessions read <session>` shows part of one, and the project's list goes only to a
  session with no name of its own; a session whose name comes too late counts the name
  its row holds.
- `moxi memory list` lists your own past sessions, newest first: every session run under
  your comms name, from any project and harness, without the one you are in. `--agent NAME`
  lists another agent's, `--project LABEL` a project's with the agent that ran each,
  `--limit N` changes the 20 shown, and `--json` prints one object. Where comms gives no
  name it lists the folder's project and says so. It reads the session table alone, never
  a transcript or the index, so it answers within a second on a history of 200,000
  sessions, or in up to about a second and a half when comms doesn't answer in time. A
  launch through turns lets it run without an approval prompt, and the `chat-recall` child
  may run it.
- memory indexes GitHub Copilot CLI sessions (`copilot`, last in `harnesses` and its
  default), through a sessions that offers interface 21. A session's file is read whole at
  each change, once per agent: with `index.include_subagents` on, each helper, a helper's
  helpers included, is filed under the session's id with its own agent id and its own
  source key (`<path>#<agent id>`), so each agent's read replaces its own rows alone, and
  a helper no longer in the file leaves the index. A helper whose read fails leaves the
  file to be read again at the next walk; one whose parent can't be told is not indexed.
  A Grok helper is filed under its topmost parent's id, with its own id as the agent, by
  every read: the walk, a reindex, and a read of the parent's or the helper's own id.
  Grok helpers indexed as sessions of their own, or under their own id, move under their
  parent at the next walk and leave the session table, or leave the index while
  `index.include_subagents` is off. A helper filed under its parent stays there while its
  tie can't be read.

## 0.1.2 (2026-12-24)

- A pulled cloud copy's row in the session table takes its identity from the entry of
  sessions' list of cloud sessions with its store id (sessions' interface 18, read once in
  a child's run that reads `claude`): the identifier the chat whose `startup` gave the id
  named. So the copy is in that agent's own start list, with a folder or without one, and
  is named in its project's. Each walk first writes the names on the rows it already has,
  so a copy that hasn't changed is named too, and writes only where a name differs; an
  entry without a name clears nothing. With an older sessions, or a list that can't be
  read (one warning in the log), there are no names and the walk goes on.
- A pulled cloud copy whose lines carry a folder gets its project label from it, so
  `search --project`, the project's start list and the export take it as a local session.
  Its label follows its folder: while the folder exists, a read that finds another label
  replaces it on the session's row and, for lines read from the cloud store under the same
  session, on its rows and tails. A local session keeps its first label, and a line a hand
  teleport owns keeps its session and label. A copy with no folder has no label.
- `moxi memory export` and the doctor's `export` row no longer read a git that gave no
  answer, or that refused to read the folder, as a folder outside git: the refusal or the
  row says all that git said, its own way out included, or that it gave no answer. A `GIT_DIR` or another of git's own
  variables in the shell no longer points either at another repository.
- `moxi memory export`, with the push on, commits and pushes nothing when git can't say
  whether the export folder shares the project's repo, where its `origin` pushes to, or
  which addresses the project's remotes have. The files are written, the line says why,
  the exit code is 1, and the next export tries again. With `--no-push`, or without repo,
  it goes on and says what git couldn't say. The doctor's export row says the same, and
  now also names a project folder that isn't there and an export folder that is the
  project's own checkout.
- `moxi memory export`, with the push on, reads each push address of the export
  folder's `origin` before it writes. It refuses an address of the project's own repo.
  An https form and an ssh form of one address match, and so do a trailing slash, a
  trailing `.git` and another case of its letters. It refuses an address that reads with no credentials, which is a
  public repo. The refusal names the address without its credentials. A local path is
  pushed as before. A remote host that could not be asked is written and not pushed,
  and the next export asks again. `--no-push` writes the files and asks nothing.
  Without repo installed, nothing is pushed, and an address of the project's own repo
  is still refused. The doctor's export row says the same. Its ask is repo's
  `reads_anonymously`, which stops at that function's own time limit.
- An index stored under secrets' redact version 3 asks for one `moxi memory reindex`.
  secrets' version 4 carries a replacement through the end of a run of the rule's value
  characters when a hit ends inside that run. The reindex redacts every stored row again.
- The README ("In a chat") and the connector's `docs/security.md` say that a chat
  recall's agent, though its brief points it at the notes folders and past sessions, may
  read any file your account can, since its tool list names tools, not folders; and that
  what holds is the tool list and the redaction on the way out. Chat recall stays off by
  default.
- A snapshot's copies of memory's, sessions' and notes' config carry no comments: each is
  written from the live file's values. Every key keeps its value, but for the ones memory's
  copy leaves out.
- A snapshot's copy of memory's config leaves out `snapshot.exclude_notes`,
  `snapshot.marker_files`, `snapshot.notes_dirs` and `snapshot.repo_dirs`. Only a cut
  reads them, from the live config.
- memory's connector provider gives `startup` a `Recent sessions` section, keyed by the
  call's identifier, on a connector that offers interface 6: at most 4 lines from the
  session table, 2 of the identifier's own recent sessions and 2 of its project's, the
  other half filling up when one has fewer, each with the id `read_session` opens and
  redacted. Its project is the projects module's project of that key, else the only one
  that names it as lead or associated agent, reached through the new optional `projects`
  extra; without it, or with two projects naming it, the section lists the chat's own
  sessions. It stands after every other section, so it is the first `startup` cuts for
  length. The state store is opened read-only with the start lists' caps; the section is
  `off` with no store, a store another version wrote, a store that doesn't answer in time,
  redaction off, or nothing to show. An older connector serves the tools without it.
- A snapshot's cut list is the file `sessions.jsonl`, where it was `cut-list.jsonl`, and
  snapshots are cut in format 2. One of format 1 is read as before, its list under the old
  name, by `list`, `show`, `check` and a seat without the sandbox; a sandboxed seat refuses
  it, before it makes the run folder, with the fix
  `moxi memory snapshot add NAME --like NAME --replace`.
- The snapshot-read guard covers Grok and Antigravity: every call of either is read in a
  seat, a tool it doesn't name by its input. Their file tools aren't read for a loopback
  address, and Antigravity's `write_file` and `edit_file` are judged by the file they
  write alone: one under the snapshot outside the run's `work/` is refused, and so is one
  that names no file. Grok's write tools aren't known by name, so a Grok write in
  the snapshot isn't refused as a write; one that names a live place still is. An
  Antigravity `read_file` with no `Path` is refused in a seat.
- memory indexes the copies of cloud sessions that sessions pulls, read from sessions'
  store as one more Claude Code folder, in every tier and redacted as the rest. The
  session table records `is_cloud` for such a session (state schema 7). A hit from one
  carries `is_cloud` true in `moxi memory search --json` and `search_memory`, and `cloud`
  beside the harness in the text. A pull that stores lines starts a catch-up walk through
  `moxi_memory.start:stored`, as an upload does. A line a cloud session teleported by hand
  shares with its pulled copy stays one row, under the session read first. A removed
  copy's rows stay until `moxi memory reindex`.
- A seat on a snapshot can run its shell commands in an optional OS sandbox, off by
  default, on Linux and macOS only, which the launcher puts in place. Memory's part:
  `make_snapshot_run(..., sandboxed=True)` gives the run a canary, the Claude Code settings
  folders in its clone and a sandbox record, and is refused on Windows, where the
  snapshot-read guard and the after-run check stand alone; `sandbox_rules(run_dir)` says
  what a sandboxed command may reach; `probe_sandbox` and the new `moxi memory snapshot
  probe` try the canary and the run's `state/` and write a line to
  `sandbox-signs.jsonl`; `record_sandbox_launch` notes the harness version the launch
  read. These join interface 5. A new session variable, `MOXI_MEMORY_SNAPSHOT_SANDBOXED`:
  every memory command started with it probes first and refuses, exit 3, when it can read
  the canary. In a sandboxed seat the guard refuses a Write or Edit of a Claude Code
  settings file in the run's clone or in Claude Code's own folder, and `snapshot check`
  flags a sandboxed run's shell calls with no sign of the sandbox, a probe that read the
  canary, and a shell call that set `dangerouslyDisableSandbox` and ran, and
  lists the shell calls, the harness versions, protected places made after launch and
  settings files changed since it.
- The launch probe of a sandboxed seat, `moxi memory snapshot probe`, tells the seat's
  clone from the run folder `MOXI_MEMORY_SNAPSHOT` names and the folder it was started in,
  and records it in the `launch` line as `work`. Where it can't tell the clone it tries
  nothing else, prints a sentence that starts "the seat's clone can't be told" and names
  the value at fault, writes it as the line's `refused` where the run can be written, and
  exits 1; the public `probe_sandbox` raises `ValueError` for a run folder that is no run
  folder. `snapshot check` lists each `launch` line whose clone isn't the run's own and
  each that told none, and compares the settings files only when the first line's clone is
  the run's.
- memory's guards file names, beside `GUARDS`, the setting the snapshot-read guard's
  verdict depends on (`SETTING_KEYS`): `guard.snapshot_read`. turns reads it to carry the
  guard to a Claude Code cloud session; a turns that knows no `SETTING_KEYS` loads the
  file as before.
- `moxi memory snapshot remove` and the end of `snapshot add` refuse, exit 3, when the
  system doesn't let a snapshot's folder be moved, and leave the snapshot whole and listed.
  On Windows that is so for `remove --force` while a run holds its lock, and the refusal
  names the runs. A snapshot whose replacement can't be put in place is put back.
- `moxi memory snapshot add NEW --like NAME` warns of each repo and notes folder read
  from git that gives another commit for the moment than the one NAME recorded, or that
  is in no git work tree now; a commit made after the moment gives no warning.
- A seat on a snapshot protects the harness history files (Claude Code's `history.jsonl`
  and `file-history/`, Codex's `history.jsonl`) in the folder of every account the core
  `accounts` setting lists, beside the harness's own folder.
- The snapshot-read guard covers Copilot and Muse. It reads Copilot's `Bash`, `Read`,
  `Grep`, `Glob`, `Write` and `Edit` by Copilot's fields, and Muse's `bash`,
  `bash_input`, `monitor`, `powershell`, `powershell_input`, `read_file`, `search`,
  `write_file` and `edit_file`. Other tools of either harness are still not read.
- `moxi memory snapshot check NAME --session ID... [--prompt-file FILE]`, the after-run
  check of a seat on a snapshot: it reads the run's sessions and their subagents through
  the live sessions, outside the seat, and flags a session id the snapshot doesn't hold, a
  call at a protected place or a loopback address that brought something back, a marker
  outside the run's own prompt, text carrying `snapshot.flag_share` of the prompt's word
  weight, and a handoff dated after the moment; it lists the attempts, the skills and
  instructions files loaded, the `moxi` commands run, past sessions with records in the
  `snapshot.near_hours` before the moment, and other seat sessions that ran meanwhile.
  It exits 1 for a run with a flag. New settings `snapshot.flag_share` (0.5) and
  `snapshot.near_hours` (24). It needs moxi-sessions' interface 14, as a seat does.
- memory receives every configured account root from sessions' `corpus()`, which reads
  the core `accounts` list. memory keeps no account list or harness layout of its own.
  A seat on a snapshot is refused while that setting is refused, so no listed account's
  folder is left out of the seat's protected paths.
- A memory snapshot freezes each repo named by `--repo-dir` or `snapshot.repo_dirs`: a
  clone cut to that folder's last commit before the moment, from its own HEAD by first
  parent and committer date, with no remote, reflog or later commit. The cut refuses a
  folder in no git repository, one with no commit before the moment, one that is, holds
  or lies under a notes folder or another protected folder, and one whose tree at that
  commit holds an excluded file, a marker line or the prompt file's opening (its words in
  order, whatever stands between them), naming each file. Each run clones that
  into its `work/` folder with `--no-hardlinks`, and `SnapshotPlan.seat_dir` names the
  seat's working folder, the matching place in that clone. A seat whose working folder
  is in no git repository is refused, a limit of this version, and so is one in a work
  tree the snapshot holds no clone of, naming `--repo-dir`. This needs the repo extra (`moxi install
  memory --with repo`); without it a named repo is refused.
- `moxi memory snapshot list` and `show NAME` print each snapshot's moment, its runs and
  how many still hold their lock, and how many of its transcript files no longer check
  out (with moxi-sessions' interface 17), `show` naming each session with a file changed
  or gone. `list` marks a snapshot cut under an index schema this memory can't read
  `old-schema`, and a seat on one is refused with `moxi memory snapshot add NAME --like
  NAME --replace` as its fix. `moxi memory snapshot remove NAME [--force]` removes a
  snapshot's folder with its runs and keeps the runs ledger, refusing while a run's lock
  is held unless forced. `snapshot add --like NAME` cuts at NAME's moment with the
  parameters it recorded, not today's config lists, and warns of each prompt or marker
  file whose SHA-256 differs from the one recorded; a cut records those files as absolute
  paths. `--replace` replaces a snapshot of the name once the new one is cut whole.
- memory runs on Windows: search, status, the doctor, weigh, ingest, recall, `moxi memory
  snapshot`, and `moxi memory export` and `import`. It ran on Linux and macOS only.
- memory registers `moxi_memory.start:stored` in sessions' `moxi.sessions.stored` group:
  when sessions stores uploaded sessions, memory starts one catch-up walk, which reads
  the upload store as it reads every root, its rows marked `uploaded`.
- A seat on a snapshot (interface 5): `snapshot_plan` reads a snapshot and gives the
  variables a seat runs with and the snapshot's cut list, making nothing; `make_snapshot_run` makes the run folder in
  the snapshot (the session table and recall log copied in, the run's lock, the run's
  clone of the frozen repo the working folder lies in under `work/`, and the
  run's protected paths: live notes folders, every installed module's folders but the
  core's, each live repo the snapshot cloned and, outside it, its linked worktrees and
  common git folder, transcript and archive folders and harness history files, each with
  its kind, memory's data folder with the snapshot's frozen notes and this run's `work/`
  as its exceptions). A launch from
  inside a seat runs on its snapshot, and another snapshot's name or run folder is
  refused there. A snapshot whose cut list can't be read is refused, and so is every seat
  while the moxi-sessions installed doesn't offer interface 14.
- The snapshot-read guard, `memory.snapshot-read`, registered with turns: in a session
  whose launch set `MOXI_MEMORY_SNAPSHOT` (now in memory's `SESSION_ENV`), while the new
  setting `guard.snapshot_read` is on (by default, and in every snapshot's config copy), it
  refuses a call that names or searches above a protected place, a write in the snapshot
  outside the run's `work/`, a command that names a variable the launch set for the seat other than to read
  it, and a loopback address outside the file tools, and refuses a call it can't judge. On
  Claude Code and Pi it reads every tool, one it doesn't know by its input; on Codex the
  shell and patches, and on OpenCode the shell and writes. It needs moxi-sessions'
  interface 14, for the strict `named_under`, `changed_env` and `find_loopback`; cutting a
  snapshot needs interface 12 as before.
- In a seat memory's listener records the session in `snapshots/runs.jsonl`, which every
  later snapshot leaves out, and starts no ingest.
- memory indexes Grok Build and Muse Code sessions: config `harnesses` may name `grok` and
  `muse` and names both by default, and `moxi memory search --harness` and the chat's
  `search_memory` take them. The next ordinary walk reads the sessions already on the
  machine, with no reindex. A config that sets `harnesses` keeps its list; add the two with
  `moxi config set memory harnesses --add grok` and `--add muse`.
- A Grok or Muse file is read from its start to its end each time it changes, and one
  transaction leaves the index holding exactly what that read gave, so turns that left the
  file leave search. A read that fails, is killed or makes no progress changes nothing and
  is done again.
- memory reads the two only through a sessions that offers interface 13. With an older one
  it reads and records nothing of them, and the doctor's `ingest` row says to update
  sessions where their store is there.
- Where Grok or Muse has no store on the machine and nothing in the index, setup, the
  doctor and the text of `moxi memory status` don't mention it.
- A Grok, Muse or Antigravity session that a subagent ran is indexed only with
  `index.include_subagents` on, as other harnesses' subagents are.
- The doctor's `start` row asks only about harnesses turns has a start for.
- memory indexes Antigravity sessions too, as it does Grok's and Muse's, through a sessions
  that offers interface 15: `antigravity` is a name `harnesses`, `--harness` and
  `search_memory` take, in the default list. A config that sets `harnesses` adds it with
  `moxi config set memory harnesses --add antigravity`. These sessions have no project, so a
  search limited to a project doesn't find them.
- An Antigravity tool output is searchable (with `--results`) only when the response
  just before it made a call for it, and not when that response made a call that names a
  secret path, since the file ties an output to its call by place alone.

## 0.1.1 (2026-12-18)

- `moxi memory snapshot add NAME --at TIME` cuts a memory snapshot: a named, read-only
  copy of what recall reads as it stood just before a moment, for hand tests whose
  prompt later sessions have already seen. It holds a copy of the index trimmed to the
  rows and tool-result tails dated before the moment and purged so no byte of it holds
  the text the trims took out; sessions' cut list of the Claude Code, Codex and Pi
  transcript files with the byte each is read to (a record dated before the moment that
  sits after a later-dated one is left out of both); the session table and recall log as
  they stood; each notes folder as at the moment; config copies pointed at those parts;
  and a manifest and `excluded.jsonl` that hold no record text. It lives in the new
  `snapshots` folder of memory's data folder, declared as a store, and an uninstall's
  purge asks about it. The cut runs no ingest, writes nothing live, and refuses until
  the live index has caught up to the moment. Every index writer refuses a snapshot's
  index (meta `snapshot_at`).
- Markers: a session whose records before the moment hold a line of a marker file
  (config `snapshot.marker_files`, `--markers`) or the prompt's opening is cut just
  before the first, keeping its lead-up, and a notes file holding one is left out;
  `--sweep-transcripts` also reads the transcript files. A marker in a message the person
  typed refuses the cut until `--cut-session`, `--keep-session` or `--exclude-session`
  settles it.
- `--prompt-file` turns on the review: the records of the days before the moment most
  likely to carry the prompt or its plan (its opening, and the records sharing most of
  its words, rarer words weighing more), listed for the person to settle before the cut
  runs. The manifest keeps a SHA-256 of the prompt, never its text.
- New settings `snapshot.exclude_notes`, `snapshot.notes_dirs`, `snapshot.marker_files`,
  `snapshot.marker_min_words` (8), `snapshot.review_days` (7) and
  `snapshot.review_shown` (30). memory needs moxi-sessions with interface 12 and
  moxi-notes with interface 3 to cut one.

- A report's `[session <id>]` reference is checked through the index's indexes, so the
  check no longer reads the whole `rows` table and stays quick on a large index. The
  index gains two indexes for it (schema 4): sources by session id, and subagent rows by
  `agent_id`. A generation at schema 3 gains them when memory next writes to it, which
  reads the `rows` table once while it holds the writer lock; searches go on meanwhile.
  Until then an id that names no main session is looked for by reading the whole table.
  An older moxi-memory refuses to read a schema-4 generation (`written by a newer
  version`).
- The recall brief says how a point about a claim or an assumption is written: the
  statement quoted in its speaker's own words, then the verdict and what is true with
  its source, never the statement restated with the verdict in front of it, which can
  turn its sense around.
- memory's start line, start lists and prompt answer leave out what tells a session to
  run a command its launch refuses it (turns' `refused_command`): a session refused
  `moxi memory search` gets the start line's `moxi sessions read` sentence alone and
  nothing at a prompt; one refused `moxi sessions read` gets the search sentences, no
  start lists (its row is still written) and a prompt note without read commands; one
  refused both gets none of them. memory needs the turns release with
  `refused_command`.
- A recall's first search is faster with the same hits: it walks the notes root once
  for both parts of `project-first` (a project notes directory the walk doesn't reach,
  outside the root or through a link, is walked on its own), scores each file without
  case-folding it whole, and runs the parts' session searches and the notes scan at
  once. One difference: a letter outside ASCII that case-folds to ASCII letters (a long
  s, a sharp s, the Kelvin sign, a ligature) no longer matches an ASCII keyword.
- `memory.recall` called with `later_ok` set in the firing's facts returns the brief
  before its first search runs, with a line saying the hits will be steered in, and a
  function that runs the first search and returns its block, so the launcher starts the
  child at once. Called without it, the builder returns the whole brief as before.
- The prompt note can replace the reminder for every session with
  `prompt_note.enabled`, or for the sessions of selected comms identities with
  `prompt_note.identities`; both are off by default. It weighs each prompt inside a
  session bound fixed at the endpoint's start, falls back without blocking or breaking a
  prompt, and keeps a text-free 90-day record of each prompt's outcome. `prompt_note.wait_ms`
  bounds the weighing from 100 to 1500 ms, 800 by default. `moxi memory status` reports
  the scope and seven days of note, partial, fallback and median timing counts. To compare
  noted sessions with others like for like, keep `reminder.enabled` on.
- `moxi memory weigh` prints the short memory note for a prompt or UTF-8 standard input:
  parts mentioned in past sessions, their session counts and last times, new and common
  parts, and the closest sessions. It takes search's project, scratch, fork and subagent
  scope plus `--session` to leave the prompting session out, and offers the same result
  as JSON. The new public `weigh()` and `note()` library calls can share one deadline and
  return a partial result without raising for lateness; the API gains them as interface
  4, which is interface 3 and `weigh`, `note` and `Weighing`. `weigh.glue` can replace the
  packaged English glue-word list. A word in 50 or more sessions is common rather than
  named as history; phrases become common at 200 sessions.
- memory no longer ships the `subconscious` child preset. Its retired marker is hidden
  from preset lists. Turning it on refuses the whole launch. A child preset whose `from`
  names it is refused with the fix: copy the inherited keys into that preset's own table
  and remove `from`. The old preset had these exact values:

  ```toml
  start = "fork"
  route = "session"
  target = ["slot", "headless"]
  trigger = "prompt-submit"
  trigger_prompts = "own"
  hold = "until-report"
  hold_cap_s = 120
  delivery = "with-prompt"
  lifetime = "until-report"
  brief_from = "memory.recall"
  tool_limit = "listed"
  tool_limit_list = ["read", "search", "command:moxi memory search", "command:moxi sessions read", "command:moxi turns report"]
  run_limit_s = 60
  run_limit_calls = 8

  [child.NAME.report]
  to = "parent"
  references = ["path", "session"]
  tries = 3
  nothing_found = "NOTHING"
  deliver_nothing_found = false
  ```

  Put the values you want in a child preset of your own, with `NAME` as its name.
  `chat-recall` now carries every value it inherited before, including the 60-second
  and 8-call limits, directly in its own table. It runs as before.
- memory indexes Pi sessions, read through sessions as the other harnesses' are: config
  `harnesses` may name `pi` and names it by default, `moxi memory search --harness`, the
  search API and `search_memory`'s `harness` take `pi`, and the tool's description names
  Pi. Each Pi session is a main session; a Pi fork's copy of its parent's entries gives no
  rows, so the copied part is found once, under the parent. memory adds no launch rule for
  Pi, which asks nothing.
- The `__all__` of `links` and `table` is kept one per line in sorted order, between
  `keep-sorted` marks; `tests/test_keep_sorted.py` checks it. Nothing it does changes.
- `moxi memory export` writes one project's past sessions to a folder you keep as a clone
  of a private repo (config `export.dirs`): the sessions whose working folder was inside
  the project's root, never picked by label, one JSON-lines file per session and an
  `export.json`. A session in a nested project goes to the nearest root; a session with
  no folder recorded, or launched as scratch or child, is left out and counted. Every text
  and name it writes is redacted again with `export.sets` (by default `credentials`,
  `broad` and `private-names`): a hit is redacted and counted, and a set that can't run
  stops the export before it writes anything. It refuses a folder that is the project's
  own checkout, holds it, or is in a work tree of its repo (a linked worktree, of a
  bare repo too). With the new `repo` extra (moxi-repo 0.1.2 or later) it commits and
  pushes the folder through repo's committer; `--no-push` writes the files only. The API gains `export(root)` as interface 3, which
  is interface 2 and `export`.
- An export takes a fork's own turns: a session launched as a fork gives only its rows
  and tails whose time is at or after the launcher's record of the fork's first launch,
  so the parent's turns it copied stay out (a resumed fork keeps its first time). It
  needs moxi-launcher 0.1.5, whose interface 6 gives that time. Without the launcher,
  with an older one, or for a fork it no longer knows, the fork is left out whole and
  counted, and the export still runs.
- `moxi memory import DIR` builds the index from an export instead of from transcripts,
  refusing an export format or a `redact` version it can't read, and sets the new
  `import.from`; while that is set the ingest child does nothing, and `moxi memory ingest`
  and `reindex` say why and exit 1. `moxi memory status` and the new doctor row `export`
  show it.
- The session table records each session's working folder (`cwd`) when memory reads the
  session, and, for a session in a linked worktree, the same place in its main work tree,
  which a later read keeps once the worktree is gone. A session read before has none
  until `moxi memory reindex`.
- The subconscious is only the `subconscious` child preset: memory runs no recall of its
  own. Gone: the subagent route, the detached recall starter and child, the stream, take,
  discard and guard pieces, memory's turns guards, its own check of whether a session
  still runs, the `subconscious` and `subconscious_gone` listener rows, the on-demand
  start line, the `moxi memory subconscious` commands (and exit code 3) and the
  `moxi-memory-subconscious` script. An agent asks a recall on a topic with
  `moxi launcher child subconscious "TOPIC"`. The old recall log is only read now, so
  those recalls' forks stay out of search. The recall brief builder reads the firing
  session's notes directory override (notes' `MOXI_NOTES_DIR`, set by the launcher's
  `notes_dir` row) from the environment the launcher runs it in, as the old route did.
- `subconscious.chat.enabled`, `.running_max` and `.drop_after_s` are renamed
  `recall.chat.*`. `subconscious.trigger`, `.limit_s`, `.max_tools`, `.max_rounds`,
  `.on_demand_per_prompt`, `.fork_commands` and `.chat.model` are retired; a config that
  sets one is refused with what to set instead (the preset's run and tool limits, among
  them).
- A chat recall counts against its caps until the launcher's `alive` answers that its
  child's session ended, so a conversation no call comes back to frees its places. A
  launcher without `alive`, or one that can't answer, leaves the launch counted.
- memory's API is interface 2: the three `MOXI_MEMORY_SUBCONSCIOUS` variable names are
  gone, and memory reads no environment variable of its own. The doctor's
  `subconscious` row is now `recall`, the chat recall's, and the store is named
  `recall` (its folder, `subconscious/`, stays). Installing memory offers the launcher
  as what runs the subconscious and chat recall.

- A chat recall is the launcher's `chat-recall` child preset, which memory now ships
  beside the subconscious: the recall tool launches it with the launcher's
  `launch_child` (interface 5) and reads its checked report back with `wait_report`,
  through turns. memory starts no session for it and reads no harness output. The
  headless route, the fence and its probe (`recall_fence`, `subconscious/chat/fence.json`)
  are gone; the tool's `skipped` reasons `no-harness` and `fence` with them. A piece's id
  is the launch's request id. Change chat recall's tools, limits or model in
  `[defaults.child.chat-recall]`; `subconscious.chat.model` is no longer read.
- The subconscious preset runs headless where slots don't (`target = ["slot",
  "headless"]`) and has run limits of its own, 60 seconds and 8 tool calls a turn.
- Default search leaves out sessions of the launch kind `child` (the subconscious, a chat
  recall) as it does forks; `--forks` finds them.
- Reads sessions at interface 8: delegates path-to-session mapping to `sessions.session_of`,
  records `held_in` on folder records and indexed rows/tails (schema 3), applies live-root
  absent/first-read/retest rules to `live` roots only, keeps independent source keys
  (`<audit log path>#<agent id>`) for subagents read from Cowork `audit.jsonl` logs, gives
  Cowork sessions no project label, reports `held_in` on `Hit`, `moxi memory search`
  (`--json` and text output) and `search_memory` hits, shows root kinds in `moxi doctor
  memory`'s `folders` row, and its `ingest` timer's install question says that sessions
  that run no hooks, such as Cowork's, are searched only after a walk (the switch,
  `ingest.timer.enabled`, stays off by default).
- Every time memory shows a person follows the core's time settings, `time.zone` and
  `time.clock`: search's hit lines and its "rebuild running since" line, `status`, the
  doctor's rows, the start lists and a recall's lines, as `2026-11-08 19:12` or
  `2026-11-08 7:12 PM` in the setting's zone, where they were the process's local time in
  24 hours. `clock.show` hands each to `moxi.times.moment`. `--json` and stored times
  keep their form. memory now requires `moxi>=0.1.13`.
- `moxi memory search --since` and the chat's `search_memory` `since` read a time back
  through `moxi.times`, so a time memory or any Moxi command prints pastes back in either
  clock: `2026-11-06 7:12 PM`, `2026-11-06 19:12`, `Nov 4 19:12`, `today 4:27 PM`, and a
  day (`2026-11-06`, `Nov 5`, `today`) from its start. A time or day with no zone, and a
  `datetime` with none handed to `search(since=...)`, is read in the zone of the time
  setting, where it was the process's local time. A weekday with no date (`Wed 23:58`)
  is refused with the fix to give the date. Ages, epoch seconds and ISO 8601 with a zone
  read as before.
- The chat recall's status row counts the recalls opened today from midnight in the zone
  of the time setting, where it was the process's local midnight.
- `search_memory`'s text part shows each hit's time in the zone and clock of the time
  settings, as `moxi memory search` does, where it was the connector's local time in 24
  hours. Each hit's `at` in the structured answer is ISO 8601 with the shown zone's
  offset.
- `moxi doctor memory`'s `links` row splits. Each link to a module that isn't installed
  (comms, the launcher or notes) is an `off` row of its own, `<m> link`, with the same
  words as before and `needs` naming the module, so a page that leaves out rows about
  missing modules leaves it out too. The `links` row keeps the links that load, fail to
  load, or reach an installed module without memory's interface, and is not given when
  none of the three is installed. memory's floor on `moxi` rises to 0.1.10, the first
  core whose rows take `needs`.
- Setup names harnesses from the core harness table, including names added or changed in
  Moxi's settings.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- The recall brief tells a child to send its multi-line report as one double-quoted
  argument. Apostrophes need no escape; backslashes, dollar signs, backticks and
  double quotes inside the report must be backslash-escaped.
- memory no longer owns the `subconscious` scoped sender or runs recalls through its
  old slot route. The `subconscious` child preset owns that work now. A session that
  still carries a `slot` route stamp records `slot route moved to the subconscious
  preset` once; terminal recalls otherwise run only as Claude Code subagents.
- memory ships a child preset, `subconscious`: a fork of the session at each of your
  prompts, briefed by `memory.recall`, limited to read, search, `moxi memory search` and
  `moxi sessions read`. It reports to its parent. A session reference in that report is
  written `[session <id>]` and passes when memory's index holds that id. The preset is
  off until a launch turns it on.
- A child preset can take its brief from `memory.recall`. The builder runs the recall's
  first search and returns the brief, or declines when the prompt and the caller's text
  are both empty. It reads `recall.scope`, `recall.prefetch_hits` and `recall.max_points`.
- The brief's settings are `recall.scope`, `recall.prefetch_hits` and `recall.max_points`.
  A config that still sets `subconscious.scope`, `subconscious.prefetch_hits` or
  `subconscious.max_points` is refused and told the new name. A recall's child still
  reads them from its snapshot under the last name.
- The connector's `search_memory` and `recall` answers now carry every displayed fact
  in their structured values and render their text from those values. Search hits add
  `at_shown` and `line`; both answers add `source` and `unscanned`. Raw hit times use ISO
  8601 with the shown zone's offset, while `at_shown` follows the configured zone and
  clock. The recall sentences that turn the chat recall on or say the next call will try
  again now travel in `notes`. `moxi memory search --since` now reads a time with no zone
  in the `time.zone` setting. The connector dependencies now require the releases that
  provide these time and answer checks.
- `moxi memory search` looks for rows holding every word first. When fewer than the
  limit do, it fills the list with rows holding any of the words, in their own order,
  and prints `fewer than N hits had every word; the rest have any word` where those
  begin. With no row holding every word the list is the any-word one, with no line. A
  one-word search is unchanged. `--json` adds `widened` and, on each hit, `every_word`;
  the library's `Result` gains `widened` and `Hit` gains `every_word`. The chat's
  `search_memory` now follows the same order and carries the same flags and line.
- Delivered messages are indexed again: what a plugin (every comms message), a channel,
  a peer, a coordinator or a background task put into a session enters tier 1 with its
  writer (`hook`, `channel`, `peer`, `coordinator`, `task`), also when Claude Code
  flags the line as meta. A message the harness composed, a compaction summary and a
  thought stay out. `moxi memory search` finds them with no new flag, and a hit on one
  prints who delivered it where a typed row prints `user`; `--json` hits gain `writer`.
  A new generation records the rule in its `meta` (`keeps_delivered`); for one without
  it, `moxi memory status` (`keeps_delivered` in `--json`) and `moxi doctor memory` say
  it holds no delivered messages for the sessions it had read and name `moxi memory
  reindex`. Nothing reindexes by itself.
- The subconscious's recall answers stay out of the index: a background task's notice
  whose `<task-id>` is a recall fork's id in memory's recall log gives no row, so search,
  a recall's first search and `search_memory` never return an earlier recall's answer.
  A subagent's or a background command's notice is indexed as before, and a message of
  several notices keeps all but the recall's. On a route that answers by comms, a
  delivered comms message whose id the recall log names as a sent answer gives no row
  either: comms reads the delivered text back into its messages
  (`api.delivered_messages`), and a digest of several keeps the others. The log now keeps
  each sent answer's comms id on its round as well as the newest on the line. Without
  comms, mail is indexed as before. No released index holds recall answers, so no
  reindex is needed for them.
- The chat's `search_memory` returns delivered messages too: rows written by `hook`,
  `channel`, `peer`, `coordinator` and `task` are hits exactly when `moxi memory search`
  would return them, so a task's notice that opens with `<task-notification>` is found.
  `harness` and `summary` rows stay out. A delivered hit's line in the text part reads
  `delivered by <writer>`, and the tool's description lists the writers it returns.
- A chat's subconscious: with the `connector` extra, memory's provider serves a second
  tool, `recall`, listed whether the chat recall is on or off. A chat calls it at the
  start of every turn with a conversation label, the user's words and a short context;
  it returns at once, handing back the pieces earlier recalls of the conversation found
  (each once, oldest first, a line handed in the last six hours cut from later pieces,
  `stale` when a later call carried words first, dropped past
  `subconscious.chat.drop_after_s`, each redacted through secrets' `chat_redact` with sessions' path cut between its
  passes, as `search_memory` is, one that comes back unscanned held back with a note) and starting a chat recall for the
  words, or saying in `skipped` why none started. It runs under a limit of its own and a
  5-second budget for its work, every lock wait inside it. A chat recall is a fresh
  headless Claude Code agent launched, continued and ended through the launcher's
  interface 4, stamped `MOXI_MEMORY_SUBCONSCIOUS_FORK`, with the chat's context before
  the recall brief. Its fence: read tools only (`--tools Read,Grep,Glob`, the web tools
  only where the brief allows the web), no MCP tool or server, `--safe-mode`,
  `--restricted`, `dontAsk` with no permission prompts, and a budget and turn limit;
  every launcher row is typed or left out. A probe checks the fence on the machine at
  the first chat recall after each change of `claude` and keeps the outcome in
  `subconscious/chat/fence.json`; a failed part stops chat recalls there. A chat
  recall's transcript is left out of the index. At most `subconscious.chat.running_max`
  run per conversation and 4 over every conversation. New settings:
  `subconscious.chat.enabled` (off by default), `running_max`, `drop_after_s` and
  `model`. The connector's `memory recall` status row and the doctor's `subconscious` row
  say whether it is on and why none can start; the doctor also shows the fence's outcome.
  `recall_start.begin` takes `keep_running` and `lock_s`, each defaulting to what it did
  before.
- Chat recalls now launch. A recall's child checked its launch with an empty brief,
  which the launcher refuses, and reported that refusal as `claude` missing from the
  PATH, so every chat recall was lost before it started. The child now builds the brief
  first and checks the very launch its first round runs, its brief and notes folders
  included. A launcher refusal is reported as what it is: `no-harness` only when the
  launcher's PATH lookup can't find `claude` (or can't read the one it found), and a new
  `skipped` value and doctor and status reason, `refused`, with the launcher's words,
  for any other. A refusal the child meets ends the recall `lost` with reason `denied`
  and the launcher's words, as a round's refused launch does. So does a refusal of the
  fence probe's own launch, which used to stop the child with an error.

- A recall fork's plain-read test reads the shell text through turns' shell reader
  (`read_shell`) in place of a splitter of its own, after the same character filter. It
  now refuses a comment (`grep x #c`), which it allowed; everything else it allowed or
  refused, it still does. memory asks for moxi-turns 0.2.8 or later.
- With the secrets release whose credentials set finds `sk-` keys and real URL
  passwords, new rows are stored with those redacted. Rows indexed before it keep them
  until `moxi memory reindex` rebuilds the index.
- The subconscious, memory's second way to recall: in a session launched with it on (the
  launcher's `subconscious` row, which stamps `MOXI_MEMORY_SUBCONSCIOUS`, exported as
  `api.SUBCONSCIOUS_ENV`), a second agent searches past sessions and notes and sends the
  main agent what it finds, at each prompt `subconscious.trigger` counts (`automatic`)
  or when the agent runs `moxi memory subconscious recall TOPIC` (`on-demand`, with a
  start line naming it and at most `subconscious.on_demand_per_prompt` between two
  counted prompts). A recall runs on Claude Code as a subagent forked through turns'
  `fork`, or in a slot on the slot route (next entry); a session where no route can run
  has the subconscious off, told by an `off` line in the log at the first try and
  whenever the reason changes, by the on-demand command's refusal and by the doctor.
  A recall's detached child runs a first search (none for a prompt with no keyword,
  never this session's own rows) and reads the notes with notes installed, writes the
  fork's brief, and streams rounds through `fork` and `fork.continue`, each kept by
  turns until memory acks it and bounded at `subconscious.limit_s` plus 30 seconds,
  until `NOTHING`, `End of recall.`, `max_rounds`, `max_tools` or `limit_s`. A line whose
  child died is taken over by the next recall child or by a taker started at session
  end. New settings under `subconscious.*` (`limit_s` held to 1 to 3600 by the config
  check), a log shown by `moxi memory subconscious list`, and `moxi memory subconscious
  discard`, which ends a line still sending and refuses every line on the subagent
  route, since the harness brings every answer back itself. Recall records are swept
  after a day unless their line is still kept.
- The slot route: with the launcher's `subconscious_route = "slot"` (stamped as
  `MOXI_MEMORY_SUBCONSCIOUS_ROUTE`), or on Claude Code when turns offers no `fork`, a
  recall forks the session into a tmux slot through the launcher's interface 3, the
  fork stamped `MOXI_MEMORY_SUBCONSCIOUS_FORK` with the recall's id
  (`api.SUBCONSCIOUS_FORK_ENV`). It needs the launcher, tmux slots here (the launcher's
  interface 3 `slots_here` says so; an older launcher reads as `no slots here`) and
  comms with scoped senders. On Codex only the slot route runs a recall, and
  only where the launch picks it; on `subagent` a Codex session has the subconscious off
  (`Codex: off unless the launch picks the slot route`). A route stamp naming neither
  route runs no recall, with an off reason that names it. No recall starts inside a slot
  fork, and the on-demand command refuses there. Two turns guards hold a slot fork to
  the same reads: `memory.subconscious-slot` (every call, Claude Code's and Codex's,
  whose shell reaches the guard as `Bash`) and `memory.subconscious-slot-ask` (every
  permission ask, Claude Code).
- A recall on the slot route sends each answer by comms, to the session alone, under
  the session's recall sender (`<comms name>-subconscious`, comms' scoped sender for the
  word `subconscious`, which memory declares). The word is declared once memory is
  installed beside comms, subconscious on or not, so from then no session or program on
  the machine can take a name of the form `<comms name>-subconscious`; one held before
  stays its holder's and puts that parent's recall sender in conflict (the slot route
  off for its session, `moxi doctor` naming the holder). After the session has ended, an answer
  still goes to the comms name the session held when the recall started. The line reads
  `sending` until comms
  takes it, tried again every 10 seconds for a minute and then every 5 minutes, each
  refusal on the line; `list` and the doctor show the wait and the last refusal, and a
  discard ends a line comms will never take. A round past its bound is noted
  (`past_bound`) and its answer is still sent if it comes within 300 seconds; past that
  the line is left for a taker, which settles it once the fork's round ends. On Codex
  the message lands as one more request in the same turn, so that turn's final answer is
  the reply to the recall. Under `user-and-comms` a delivery whose senders are all this
  session's recall senders starts no recall; with other senders too, the lines memory
  already sent leave the recall's query and reach its fork as already recalled. The off reasons name comms' trouble, the recall
  sender in conflict among them. Every recall child and taker starts through a detached
  starter, outside every session where the system takes an orphan as its own (Linux,
  macOS); on native Windows, where no such route runs today, comms could not place it.
- A slot fork is exited through the launcher once its recall's last round is settled,
  by the child, a taker, or a discard of a line whose owner is gone, and the line notes
  how (`fork_exit`). The last answer is sent first; when comms refuses it, the fork is
  exited at that refusal, so the slot isn't held while the send is tried again. An exit still held after a minute is left: memory's doctor lists
  the fork with its session, slot and age, and memory never ends it on its own.
- memory's side of Codex's host fork (`host-fork` in the log): its rounds through turns'
  Codex `fork` and `fork.continue`, its answers sent by comms, nothing to exit. No
  session is routed to it.
- A recall's record names the process that holds it from its first write: the
  listener or the on-demand command starts the detached starter under the session's
  lock and names it, the starter names the child, and the child names itself. The
  recall guards wait for a fork's id only while that holder runs and at most
  `subconscious.limit_s` plus 60 seconds from the recall's start; memory's doctor lists
  a record past that wait. On Linux the holder's liveness and these ages are read on
  clocks a wall-clock step doesn't move. Records are ordered by their write sequence
  (`seq`), and a record's `at` later than now is clamped by whoever holds the session's
  lock (each write, the guard's judge, the day sweep). The guards run only in a session
  on the subagent route (`MOXI_MEMORY_SUBCONSCIOUS_ROUTE`, exported as
  `api.SUBCONSCIOUS_ROUTE_ENV`; unset means `subagent`).
- A recall's first search under `subconscious.scope = "project-first"` (the default)
  now runs two parts every time: the project's best `prefetch_hits` hits and notes
  files, then the whole index's best hits and the notes root's best files that the
  project's part didn't already show, each part under its own heading in the brief. It
  no longer waits for the project to find nothing before it widens. The fork's own
  searches run without `--project`, and the brief names the project and its notes
  directory. The notes search reads Markdown files only, reads the notes root whole (no
  cap on how many files), cuts each shown line at 200 characters, takes a notes
  directory that doesn't exist as none, and orders equal matches by path. The log line
  records `project_hits` and `beyond_hits` in place of `widened`; older lines keep
  `widened`.
- A recall's fork gives its first answer as soon as it has one useful point, from the
  first search alone when that holds one, and later answers with only what is new. The
  brief says a backslash, `(`, `)`, `$` or `!` in a shell call is refused, even quoted,
  and points to `grep -E "one|other"` or the Grep tool.
- Two turns guards, run only in sessions with the subconscious on, hold a recall's fork
  to reads: `memory.subconscious-fork` allows Read, Grep, Glob and a foreground shell call
  that is a plain read of `subconscious.fork_commands` (alone or in a pipeline), counted
  against `max_tools` over all rounds and refused past `limit_s`;
  `memory.subconscious-fork-ask` refuses every permission ask of a recall fork, and a
  fault in its judge refuses the ask too.
- A session launched as a fork (`moxi launcher fork`) is left out of search, in every
  tier, unless `--forks` (`forks` in the API and in `search_memory`), and out of both
  start lists, as a scratch launch is. The state store's list indexes are made again for
  it (its schema step 4). A subagent that ran as a recall's fork is never indexed, even
  with `index.include_subagents` on.
- The doctor's new `subconscious` row names each live session launched with the
  subconscious on where no route can run, the recalls stopped since memory's config last
  read cleanly while it is in error, recall lines whose child is gone, recalls whose
  child could not start, and records starting or hurried with no line naming their child; its `links` row
  names notes too.
- A `notes` extra: a recall reads notes files in its first search.
- `search_memory` cuts every local path in what it shows to its last segment and every
  loopback address to `local`, as `read_session` does: sessions' `cut_local` runs inside
  `chat_redact`, after the whitespace squeeze, for snippets, project labels, notes and
  the text part. The words must match the text after the cut, so a row whose only match
  was inside a path is no hit and counts in `hits_dropped`.
- A source a rebuild or a walk couldn't read because its folder raised (an archive folder
  offline, a permission or read error) waits on that folder, in a new `waiting` table of
  the state store (its schema step 3). Every later walk reads it again from its start,
  whatever its time, until a read reaches its end or the file is gone, so a session a
  reindex kept without reading gets its rows' writers. A rebuild with a folder that
  didn't answer lists and reads that harness once more before it decides. The doctor's
  `index` row and the connector's `search` row count the sessions waiting.
- After the upgrade that adds the `waiting` table, an older moxi-memory on the same
  machine refuses the state store as newer than it knows. Installing the newer memory
  again is the way back.
- The rows with no writer are told apart in the doctor's `index` row and the `search`
  row: those a `moxi memory reindex` writes again, which alone get that advice, and those
  of compressed Codex rollouts, which sessions can't read, so no reindex gives them a
  writer and `search_memory` never finds them.
- A `connector` extra and a `moxi.connector.providers` entry: the public MCP host serves
  `search_memory` to the Claude apps. It searches in one reader of the index and returns
  only rows whose writer is the person, the model, or unknown with no tag at the start
  (after the opening characters sessions publishes), never a row with no writer and no
  mail from other sessions. The rows it ranks are the newest 500 holding every word and
  the newest 500 holding any, each still matching once secrets' `chat_redact` has run
  over the whole row, with the text within 64 characters of a stored cut dropped first;
  they are ranked by bm25 over the redacted text, and each snippet is cut from it, at
  most 300 characters, with no marks. `results`, `subagents` and `scratch` are off by
  default. The walk stops 16 seconds after the call began, and the host's shared limit
  runs two calls at once. It refuses `redaction-off` when secrets or a chat set can't
  run or `redact.sets` lacks `credentials` or `broad`, `no-index`, `index-unreadable`
  (a generation still at schema 1 among them), `bad-since`, and `no-sessions` when the
  sessions installed doesn't offer interface 7, which the `search` row then names. The provider's status
  gives the `search` and `redaction` rows. The `connector` extra brings python-stdnum,
  which secrets' personal-data set runs with; the `secrets` extra names that set and adds
  nothing more.
- Each row records its writer (schema 2): who the record's harness says wrote it, from
  sessions' `writer` at interface 7, which memory now reads sessions at. A generation
  still at schema 1 gains the column when memory next writes to it; its rows, like every
  row stored before, have no writer until `moxi memory reindex` reads them again, and a
  rebuild's copy keeps the writer a row was stored with. The doctor's `index` row says
  how many rows have none.
- Each index records which secrets `redact` stored its rows (`redact_version` in its
  meta; an index without it counts as 1). A typed `moxi memory reindex` over an index
  below the installed secrets' `REDACT_VERSION` is a version rebuild: it reads every
  source again and keeps, per source, everything of each source it didn't read to its
  end, redacted again and trimmed at a stored cut to the first whitespace at least 64
  characters away. It drops no session. No ingest starts it. The doctor's `index` row
  shows the redact version and warns while it is below secrets', and `reindex` says first
  what a version rebuild keeps. With this secrets, a secret on a line marked
  `gitleaks:allow` and a token split by an invisible character are redacted in new rows,
  and in old ones after that reindex.
- An index stored under secrets' redact version 2 asks for one `moxi memory reindex`.
  secrets' version 3 redacts a key followed by an escaped quote (`\"`), which a tool
  call's input holds when a command quotes a key inside a string; version 2 stored it
  whole. The reindex redacts every stored row again.
- Archive folders: memory reads every folder sessions names for a harness, its live root
  and then its archive folders (`claude.archives`, `codex.archives`), each from its own
  last walk. A folder that is offline, fails at any depth during a run, or fails the test
  just before the run's decision didn't answer that run; nor does one whose top level
  lists nothing while memory read sources from it or a listing once showed it holding an
  entry, since an unmounted disk can leave its mount point an empty directory. A rebuild
  drops a session only when every folder of its harness answered; otherwise it keeps the
  session's rows, under today's settings and labels, and its session-table row. Offline is
  not gone. Each folder's answer is kept in the index.
- The doctor's new `folders` row names each folder that didn't answer the last run (why,
  since when, its first error), an archive folder never listed whole, and one sessions'
  config no longer names. `status --json` gains `roots` and `kept`. A search names the
  archive folders not read yet in `unread` and one line; `reindex` says when a rebuild
  drops a session and names each folder that didn't answer the last run, and `status`
  says what the last rebuild kept. Callers that compared those documents whole
  must allow the new keys. memory needs the sessions release with archive folders
  (interface 6).
- memory needs the sessions release with interface 7 (`writer` and `opening`), and
  `search_memory` needs the secrets release with `chat_redact` and the connector release
  with `Limit`. No released version of the three carries them yet; memory's floors on
  them rise when they are released.

## 0.1.0 (2026-11-08)

The first public release.

- A keyword index of Claude Code's, Codex's and OpenCode's session transcripts, read
  through sessions where each harness keeps them, with Porter stemming and BM25 ranking.
  Tier 1 holds the messages a person or an agent wrote and every tool call; tier 2 the end
  of each tool result, searched with `--results`; subagent sessions are indexed only with
  `index.include_subagents` on.
- Every stored text is redacted with secrets' sets (`credentials` and `broad` by default)
  before it is cut, and a tool call that names a secret file keeps only the tool and the
  path. A secret that holds a `/` can reach the index under the default sets.
- `moxi memory search`, `ingest`, `reindex` and `status`. A search that ran exits 0 and
  says in one line each when the first full read is still filling the index or a rebuild
  is running; a missing or unreadable index exits 1. `ingest` and `reindex` ask for the
  work in the background and return at once. What they ask for waits, and is not lost,
  while another ingest holds the writer lock; `status` and the doctor show it waiting.
- A detached ingest child, `moxi-memory-ingest`, started when a turn ends and when a
  session ends, by a catch-up walk, and by an optional hourly timer. One child writes at a
  time.
- The index is a series of generation files behind a pointer, in a rebuildable store that
  `moxi uninstall memory --purge` removes: a rebuild builds a new one while searches read
  the old, and drops the sessions whose transcripts are gone.
- Through turns, each session gets one start line, its agent's and its project's recent
  sessions, and a one-line reminder at each prompt. The lists read only memory's session
  table and answer within 1.5 s.
- Optional links: comms for each session's identity, the launcher for each session's
  launch kind, which keeps scratch launches out of default search and the lists.
- Setup counts each harness's sessions, prints how long each harness keeps transcripts,
  offers to turn Claude Code's auto memory off, and offers the first full read.
- Interface 1, `moxi_memory.api`: `search`, `status` and `cut`. A search raises
  `IndexMissing` or `IndexUnreadable`, or `StateUnreadable` when only the state store
  can't be read.
- `moxi doctor memory` rows: `index`, `ingest`, `sets`, `start`, `sessions`, `links` and
  `retention`.
- Linux only. Requires moxi 0.1.7 or later and turns 0.2.4 or later.

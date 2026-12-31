# Changelog

## Unreleased

- In a hosted OpenCode window, use `/new` to start another session. Moxi can't read
  the window's prompt box, so a clear through Moxi needs `--no-window`.
- **On OpenCode 2 the cold-cache hold can work.** comms' ACP adapter reads the database
  from `opencode debug paths` and the default agent's model from `opencode --standalone
  debug agents` and `--standalone debug config`, none of which starts OpenCode's
  background service; with the database read and cache listing `opencode-2`, the daemon
  asks cache for the clock. A fact that can't be read is none and stops nothing.
- On OpenCode 2 a roster launch whose row names models is refused before the bind, in
  words that say why and what to do: 2.x gives a model's price only on its running
  server, and comms never takes a model whose price it doesn't know. It runs no model
  listing there, which would start OpenCode's background service.
- The ACP adapter takes OpenCode's version from the running agent (its `initialize`
  answer, as turns' `session` answer carries it), and asks `opencode --version` only
  when the agent reported none and the configured command is OpenCode itself; only a
  line that is a version and nothing else counts. On OpenCode 1 it asks `db path` and
  `debug config` as before. On OpenCode 2 it no longer starts OpenCode's
  background service with `opencode debug config`, and it names the store.
  When it can't tell the version it asks nothing more, and a send to the session is
  refused with words that say comms couldn't tell which OpenCode this is.

## 0.3.5 (2026-12-30)

- **Mail to an OpenCode 2 session goes in, with comms' `cache` extra installed.** Before,
  every send to one was refused, since its cache read `unknown`. A session's host now
  names the kind of store the session is kept in (`cache_store` in turns' `session`
  answer, and in the adapter's report), and the daemon reads a named store `no-cache`,
  code `no-clock` ("cache has no clock for OpenCode 2 yet"), unless cache lists it in
  its `STORES` and the host reported the store's database; then cache's clock reads it
  as before. A session read so is logged once per binding as an ordinary line that
  says comms skips the cold-cache hold; a store cache lists whose host reported no
  database is a warning. A report that carries `cache_store`, null included, replaces
  the store and the database together; one without it changes neither. An OpenCode 1
  session names no store and reads as before.
- The ACP adapter takes OpenCode's version from the running agent (its `initialize`
  answer, as turns' `session` answer carries it), and asks `opencode --version` only
  when the agent reported none and the configured command is OpenCode itself; only a
  line that is a version and nothing else counts. On OpenCode 1 it asks `db path` and
  `debug config` as before. On OpenCode 2 it asks nothing more, so it no longer starts
  OpenCode's background service with `opencode debug config`, and it names the store.
  When it can't tell the version it asks nothing more, and where a working moxi-cache is
  installed a send to the session is refused with words that say comms couldn't tell which
  OpenCode this is.
- A reply that carries the operator's words, such as one from a name in `[words] from`,
  is now handed to the module that keeps questions whoever sent it, so the module can
  mark the question it answers. Before, only a person's reply was handed over. An
  agent's reply without words is handed over no more than before, and a reply with
  words that wants an answer from a person is still asked to name its question.
- `moxi comms codex --name N` takes `--instructions-file F`: your own text for the
  thread's developer instructions, after comms' own. Moxi's launcher uses it to give a
  Codex seat its instructions outside the start context. A roster launch refuses the
  flag.
- Comms keeps a record of the calls of its four tools in a chat app and of the mail they
  handed the chat, ids, names and times only. Comms' API reads it with `chat_activity()`,
  and says with `session_place()` whether a process is inside a live session. The teller
  can send held mail: `tell(held=True)` waits for the recipient's next turn, is tried only
  from outside every session, and reads its text afresh before every try through its
  `recheck`, which may answer `Fresh(text)`; `send_as` takes `held` too. A send that names
  questions hands the module that keeps them every recipient it resolved (`to`), and that
  module may ask to be called after each completed call. A module that does neither works
  as before.
- The Python API exposes the message character cap, including the routing line.
- When you reply to a message that put questions to you, the answer to your reply now
  says what became of them wherever you sent it from. `moxi comms reply` prints the same
  lines as before. Comms' `reply` and `send` tools also list them in `notes`. The chat's
  `send` with `reply_to` and the Comms page's send box, which showed none of them, now
  show which question was marked answered or give `not marked` and the reason.
  In the chat and on the Comms page, "What was not marked is still open." follows the
  reason. `SendResult` gains `reply_notes`, these lines without a command,
  and `/api/send` answers them under that name. A module that plugs into
  `moxi.comms.asks` is handed `cures` with each reply, the way it was sent (`cli`, `tool`
  or `connector`); one that does not read it works as before.
- Comms' entry in the right panel has an icon of its own, so its button in the collapsed
  strip shows a glyph.
- The doctor now explains every Comms problem in a plain sentence, with the remedy in
  words and a command you can copy when it can be run on its own. The Modules page
  shows Comms' short line, and the delivery daemon's entry names what it is for and
  what waits while it is down.
- The doctor explains what went wrong with the Comms store, reserved names and scoped
  senders, and gives a command you can copy when it can be run on its own.
- On Windows, Claude Code sessions send and receive mail at turn boundaries, including
  after an adapter is replaced or the daemon restarts. Use a version of Moxi turns whose
  README says it works in Claude Code sessions on Windows. Headless Claude Code and Pi
  are unavailable on Windows.
- On Windows, `moxi comms codex` starts a named Codex session under turns' Codex host,
  with a moxi-turns whose README says that host runs there, and mail reaches the session
  at turn boundaries. Where turns says its host can't start, the wrapper and `moxi comms
  doctor` give turns' reason, as on every system. The doctor says to keep comms' tools
  enabled for replies because the agent's shell can't write to comms' named pipe under
  Codex's `unelevated` sandbox. With no Windows sandbox selected, Codex runs workspace-write
  sessions read-only and blocks shell commands. The legacy settings are `sandbox = "unelevated"`
  or `sandbox = "elevated"` under `[windows]` in Codex's `config.toml`. Comms' send tool works
  with `unelevated` or with no Windows sandbox selected.
- A refusal of comms' tools carries its sentence, with what to do, in the structured part
  of the answer too, as `message` beside the code word. Codex gives its model only that
  part, so a Codex agent read the code word alone.
- On Windows, if a reader is holding an adapter's claim file open when the session
  ends, the adapter retries the removal.
- Comms keeps every message by default. Set `[local] retain_days` to a positive number
  of days to trim older messages. If you left the setting at its default, the daemon
  stops trimming messages the next time it starts with this update.
- After a daemon restart, a session retries for up to two minutes if its own previous
  connection still holds its comms name. So does an adapter that replaces a lost one.
- The start text lists the other live names you can write to in one sorted line, with
  a note where an agent needs to be relaunched. Join and leave notices use the same
  names. Run `moxi comms agents` for the detailed roster.
- The Comms page shows separate operator quotes and their question in plain text.
  Quotes that repeat the message appear once.
- Comms gives you up to 30 seconds to answer a locked keyring's password prompt from
  your terminal on Linux Secret Service and macOS.
- Comms reports a locked or unresponsive keyring promptly. The doctor gives one keyring
  warning, and told notices stay queued until their credentials can be read.
- With the new `director` default, a message sent to steer by another agent waits for
  the turn to end unless that agent leads or directs the recipient. Set
  `steered_by = "anyone"` to let every verified sender steer again. Resumes and
  relaunches keep their recorded lead, including when the launch record has none.
  Launch anew from the lead's session to record it, or name a `director` in the preset
  for a fresh launch. An already running session without a steering stamp keeps its
  behavior until the next launch.

- `moxi comms help` accepts abbreviated help flags. When the send box confirms steering
  for an unchecked delivery, the check for a working recipient and the receipt explain
  steering alongside the cache warning.

- A message that asks to go into a running turn is sent with `--steer` on `moxi comms
  send` and `reply`, `steer` on the agent tools' `send` and `reply`, and `steer=` on
  every comms API call that takes `interrupt=` (interface 15); the tools' answer carries
  `steer` beside `interrupt`. `--interrupt`, a tool's `interrupt` and `interrupt=` work
  as before. A recipient's frame line shows such a message as `[steered]`, `moxi comms
  help steer` explains it, and `agents --seats` says `takes no message mid-turn`. Line
  zero, the payload, the record and the wire keep `[interrupt]` and `interrupt`. The
  page's send box adds a Steer button beside Send when the last check says the message
  can go into the recipient's running turn, and the page's check and send routes take
  `steer` and answer `steers` for each recipient.
- A message-file refusal names a fresh path and leaves drafts alone. Comms preserves
  replacement drafts during cleanup and skips automatic cleanup in the working folder.
  Codex keeps the comms tools when its shell policy can redirect the scratch stamp.

- A message file (`--message-file`) goes outside the project and is removed once it is
  sent, so it no longer leaves a checkout unclean. The help and the refusals print the
  full path of a new file: in the launch's scratch folder, where the launcher made one,
  else in comms' own `CACHE/comms/message-files`. After a send that was posted comms
  removes the file it read there, and no file anywhere else, so each file is sent once. A
  relative path is still read from the working folder. The wrappers' test of whether an
  agent's shell can send now asks about that folder: Claude Code in `acceptEdits` needs it
  among the launch's own `--add-dir` folders, as `bypassPermissions` does where
  `permissions.blockWritesOutsideWorkingDirectories` is on, and Codex in `workspace-write`
  among its writable folders. OpenCode agents keep comms' tools unless an
  `external_directory` rule allows the folder. A launch left without the tools that can't
  write there unasked keeps its message files in the working folder
  (`MOXI_COMMS_MESSAGE_FILE_DIR=cwd`). A session started before this update may be asked
  once about the write, until it is launched again. comms' API offers the folder as
  `message_file_dir`. turns' start count judges a launch of the launcher's with the
  scratch folder it will have, and reads an empty `tools` row as unset.

- Codex keeps message tools when a system or project config can restrict its shell or
  when a launch can replace the shell's claim environment. Pi keeps them when custom
  shell settings or an unconfirmed default shell may block a send. OpenCode's start
  preview uses the launcher's options composer, including nested permission patterns.

- comms' tools go only to a launch whose agent needs them. With the daemon serving them,
  `moxi comms claude`, `codex`, `opencode`, `pi` and `acp` give them to a launch that
  passes `--comms-tools`, whose agent's shell can't send under the settings it runs with,
  or about which that can't be told; every other launch mints no token, adds no server
  and no `mcp__comms__` rule, and its agent sends from its shell with the command line
  form of the start text. The test (`moxi_comms.adapters.shell_send`) reads the launch's
  own words and the harness's saved settings through the launcher (interface 18), and
  where it can't tell the tools are on. The launch print's `tools` line says
  ` (asked for)` or why, or that the agent sends from its shell and how to give it the
  tools; `--dry-run` says what the launch would do. To keep the tools for one launch,
  pass `--comms-tools`; a roster launch refuses it, and comms' API lists the wrappers
  that take it as `COMMS_TOOLS_WRAPPERS`. A Claude Code launch in `acceptEdits` without
  the tools gets allow rules for the comms verbs, `Bash(<command> send:*)` and the rest,
  naming the command its start text names. Codex's network default goes by whether the
  daemon serves the tools. A served Codex or OpenCode launch stamps
  `MOXI_COMMS_COMMAND`, which usage's stop reads. A launch the daemon serves no tools to
  gets none, whatever it asks. turns' start count gives the tools part by the same
  test, from the rows of its request, and the session's own row carries its steering as
  a bind tells it.
- A reply under any configured operator name clears the answered ask from the next
  Comms feed read.

- Open asks to you appear in Home's right feed and link to their Comms threads.
  The Waiting on you tile names the agents and asks it counts.

- The start count uses the running daemon's tool descriptions and honors Codex's
  network overrides. It leaves short socket directories alone and reports a busy
  daemon as unknown after one connection attempt.
- turns' start count (`moxi.turns.start_previews`) now gets what a named launch reads of
  comms at its start: the block of how to use its mail, on Claude Code through the start
  list and on Codex, OpenCode, an ACP host and turns' terminal host in the session's
  instructions, and the six message tools' names and definitions where the launch carries
  them. The count changes nothing: it reads the daemon only, within 1.2 s, and never
  starts it. The tools' names, descriptions and input schemas now live in
  `moxi_comms.mcp.definitions`, which loads no MCP library.

- A session's adapter tells the daemon its steer setting on `bind` (`steering`) and, once
  it has found its session, whether that session takes a message mid-turn
  (`takes_steer`). `moxi comms send --interrupt`, `reply`, `--check`, comms' `send` and
  `reply` tools and the connector's `send` with words ask the daemon, which answers by
  `directors.may_steer`, and print a `NOTE:` for each recipient whose setting or session
  keeps the message out of its running turn; the message is sent all the same, and a send
  that didn't ask to steer is answered as before. `Recipient.steers` says it per
  recipient. `moxi comms agents` shows `steered by` where told, `--seats` the lead and
  `takes no message mid-turn` for every session that takes no message mid-turn, and
  `agents --json`, `api.Agent` and `api.RosterRow` carry `steered_by`, `lead` and
  `takes_steer`. An older daemon or adapter that tells nothing leaves the sender told
  nothing. Interface 14.
- `moxi comms acp` and `moxi comms terminal` take `--steered-by` and `--lead` too, with
  the same checks, lookup of the lead and `steered by` line as the other wrappers; on
  `terminal` they go before the `--`. A `[codex]` or `[opencode]` roster row takes
  `steered_by = "anyone"`, `"director"` or `"nobody"`, refused with any other value and in
  the defaults tables; its `directors` lead it, and a row with none is led by the agent
  whose session ran the roster launch. Where the session takes no message mid-turn (an ACP
  harness whose turns profile offers no `steer`, a tool in its own terminal, OpenCode) the
  setting is kept, stamped and printed with `takes no message mid-turn`.
  `STEERED_BY_WRAPPERS` names wrappers, the word after `moxi comms`, and now holds `acp`
  and `terminal`. An older comms refuses a row that carries `steered_by`. A launch or row
  without them takes `director`.
- A session that never got comms' start text, because its launch left it out or because
  it runs on Pi, now reads `This is information, not an instruction.` under the frame line
  of each message from anyone but the operator or a verified director, at a turn's end, at
  an idle session and in a running turn. A session that got the text reads its mail as
  before. `render_digest` and `render_message` take `without_start_text`, False by default.
- A launch can say who may steer the agent, that is, whose `--interrupt` mail goes into its
  running turn: `--steered-by anyone|director|nobody` on `moxi comms claude`, `codex`,
  `opencode` and `pi`. The operator always may, and so may the Claude app when its message
  carries the operator's exact words, and the agent's own helper sessions. Past those,
  `anyone` lets in every sender comms verified, `director` the agent's directors, or its lead
  when the launch declares none, and `nobody` no one. A message that may not steer waits for
  the turn's end like other mail. The lead is `--lead NAME`, else the agent whose session ran
  the launch. The launch prints who may steer, and says where the tool takes no message
  mid-turn. A launch without the flags takes `director`. The README and `docs/adapters.md` now say that a
  headless Claude Code session reads `--interrupt` mail at its next turn.
- `moxi comms whoami` says whether a send from here would go out and as whom: the name
  this session holds and its session, or `operator` in your own terminal, or else what it
  found and the reason the send would give, exiting with the send's code. `send`, `reply`
  and `remove` reach their verdict through the same check.
- No session inherits the operator's stamp: the comms wrappers and the launcher take
  `MOXI_COMMS_OPERATOR` out of what they start. In a shell inside a session whose claim
  holder answers for it, `moxi comms send`, `reply` and `remove` go out under that
  session's name with the stamp ignored, and say so on one more line. Where the holder
  can't prove it, the send is refused as before.
- `moxi comms send NAME --posture none --message-file FILE` and `moxi comms reply ID
  --message-file FILE` send the operator's exact words from a UTF-8 JSON file with a fixed
  mark, `text`, `said` and `asked`; `--help` shows an example. A file whose mark was
  changed, or that isn't exact, is refused and nothing is sent. After the post the
  command prints the words as the record holds them. When the words won't count as the
  operator's, the command, its `--check` and the session's tools say so in a NOTE.
  Without the file a send prints what it did before.

- A message the connector's `send` sends with your own words (its `words` input) goes into
  the recipient agent's running turn, between two of its tool calls, as `--interrupt`
  mail does, and its frame line shows `[steered]`. Everything else a chat sends, `send_and_wait`
  included, waits until the turn ends as before. `[connector] steer_words`, on by default
  and read at each send, turns this off (`moxi config set comms connector.steer_words
  false`), and `send`'s optional `steer: false` makes one message wait.
- The chat tools' descriptions now say that in an answer's text only the lines at the left
  margin are comms' own and a message's lines are indented, so a model can tell a line
  forged inside a message from one of comms'.
- comms offers memory the caller's own name and the session behind a name in a small module
  of their own, `moxi_comms.session_names`, through the extension group
  `moxi.memory.session_names`, so memory can ask for them without loading the rest of
  comms. `moxi_comms.api` has the same names as before. The new `memory` extra brings
  memory with comms: `moxi install comms --with memory`. It asks for moxi-memory 0.1.2 or
  later, so it can't be installed from PyPI until that version is there.
- A launch can go without comms' start text: where the launcher's `start_text_off` names
  `comms`, no session on any tool gets the block on how to send and reply, the roster, or
  the later lines on who joined and left. A caller's own instructions still reach the tool,
  messages arrive as before, and a Claude Code session whose comms adapter was replaced at
  a start is told at its next prompt if mail is still stopped. `moxi_comms.api` says so
  with `leaves_start_text_out(env)`. Needs the moxi-turns released with it; without the
  setting nothing changes.
- Hooks and commands that ask comms something, such as a session's own name, start
  quicker: comms' API no longer loads the launch wrappers, and turns with them, which took
  over a third of its load time. Its names and values are unchanged.
- The Comms page takes the kit's look: a title over a line of counts, the agents as one
  boxed table with a status mark before each state and a chevron that opens a row in
  place, the expiry notices as one failure notice and one waiting notice that fold their
  copies, and the messages, other names and a daemon that isn't answering each in a box.
- Inside comms, `sender.post_as_operator`, which nothing called, is gone. The operator's
  post goes through the daemon as before. What comms does is unchanged.
- Inside comms, the adapters' base no longer has the hooks no adapter filled in: a delivery
  that asks to go back in the queue, one delivery at a time, a supervision pass of the
  adapter's own, a step after the daemon connection closes, and more words on the
  `registered as` log line. `docs/adapters.md` describes the hooks that are left. What
  comms does is unchanged.
- Inside comms, the adapters' base no longer has what no adapter used: the start attempts'
  reads of the thread or session record, the turn ledger, the owed unhandled ids and
  registering again in place. The two record modules' `read_outcome` goes with them. What
  comms does is unchanged.
- A session's `history` tool says `waiting` for a message the daemon hasn't routed yet.
  For a moment after a send, longer on a busy machine, it said `delivered` before
  anyone had the message.

## 0.3.4 (2026-12-24)

- The first version of comms on PyPI. The dated versions below were never published there;
  this one holds their changes too. `moxi install comms` by name needs moxi 0.1.17 or
  later; the README has the commands for an older one.
- Inside comms, the retry of a rate limited post is gone, with `record.RateLimited` and the
  `RETRY_ATTEMPTS` and `RETRY_MAX_SLEEP` constants: neither record backend limits a rate.
  A post that fails is said as before.
- Inside comms, an adapter no longer reads or keeps a notice of a catch-up that was cut
  short: the daemon sends every waiting message and never one. What a session is shown is
  unchanged, and `render_digest` still takes its `notice`.
- Inside comms, the daemon's `_position`, which nothing called, and the `live` argument of
  its `attribute`, which was ignored, are gone. What comms does is unchanged.
- On Home's desk layout, comms' row sends one item for each name with mail that no
  session runs, and one for each ask to the operator that waits and whose questions no
  module keeps, so the count line names each; it says `unread` while it can't read
  comms. A send whose questions rounds recorded, all or some of them, is marked in the
  store as kept by it (schema step 13, `kept_asks`), and `/api/mail-state` gives that
  ask `kept_by`, so it is counted once. A new `session-facts` component tells Home which
  names wait on the operator's reply (`@<name>`, `waiting on you`). `/api/mail` leaves
  out the operator's names, so messages to the operator do not show as a name nobody
  runs. The rows layout and the phone's Home are otherwise unchanged. Needs the moxi-ui
  released with it. comms.db moves to schema step 13 at its next write; an older comms
  can't open it afterwards.
- comms asks git for the project's folder through the core's `moxi.git.run`, so it needs
  the core version that has it. The folder decides, not a `GIT_DIR` in the environment. A
  git that gives no answer in 5 seconds, or can't start, no longer makes the project
  `global`: the session then carries no `MOXI_COMMS_PROJECT`. On Windows, a project folder
  with letters outside ASCII gets its right name as the project key, where it was garbled.
  No name, message or record is kept under the project key, so nothing has to be moved; a
  session launched before keeps the old key until it is launched again.
- comms' tools in the chat apps need a connector with provider interface 8, which the
  released connector 0.1.2 is the first to offer. Beside an older one, a connector
  installed from the repository before mid-December, comms' tools are gone from the chat
  app and `moxi connector status` shows a failed `comms` row, until connector 0.1.2 or
  later is installed from its release. Such a connector can give its own version as 0.1.2
  too, so go by the failed row, not the number. The listed names' wait under it and its
  refusal, `needs-interface-6`, are gone.
- `moxi comms pi --name NAME` starts no Pi under a name a live session holds: the launch
  ends before `pi` starts, with the words and exit code 3 of the other wrappers, where Pi
  started before and its adapter waited for the name, so a headless launch's brief went
  to nobody.
- A child's streamed finding that reaches a Codex, OpenCode, ACP or Pi session between
  turns goes to turns as a finding, and only the final report ends the call; such a
  finding ended the call before, as a report.
- The chat tools' answers set out each message as the session's mail does: in the text
  of `check_messages`, `send_and_wait` and the mail put first on `send`, a message's
  text is indented two spaces on every line, whatever line breaks it holds, and ends
  with `End of msg <id>.` at the left margin. Names, tiers and harnesses from the roster,
  and a quoted ask's first line, stay on one line. The structured value is unchanged.
- Helper processes start with `-P`, so they run the same from every folder.
- Programs start with the environment the command was given.
- When an ACP or Pi session's adapter fails to start, its adapter log names that harness
  ("the Antigravity adapter for NAME failed during startup"); before, every wrapper's
  line said Codex. The line now logs as `comms.wrapper`, not `comms.codex.wrapper`.
- `moxi comms history NAME` and the session's `history` tool read a long record quickly
  for a name with few messages or none: a message that can't be the name's is passed
  over before it is parsed or its author looked up, and only the part of the record the
  page spans is held in memory.
- After a hand-in that failed before any turn took it (refused, lost or expired),
  `moxi comms explain NAME` says that it isn't known whether the text went in and that
  its mail waits to go in again, and shows the text as handed in, not as the text the
  session was shown. Before, it said "injected through" the message and printed the text
  as shown. A refusal and a loss read alike.
- `moxi comms history NAME --limit N` and a session's `history` tool show the newest N
  messages from or to that name, however many other messages the room had since; before,
  they took the room's newest N and picked the name's from those, so they could say "no
  history" for a name that wrote an hour ago. The tool's `skip` counts the name's
  messages too. The record is read back in steps until the messages are found or it
  ends, and a reply shows an audience it inherited from a referent the page spans.
- On Windows the Comms page's send box sends again. Its check of a message (and the
  send itself) asked `git` for the project with the page server's own stdin, and that
  `git` never came back there, so after 30 s the page said the page server didn't answer
  and Send stayed off.
- `moxi comms wake set NAME --webhook URL`, `wake list` and `wake remove` give a
  connector name a webhook to ring in place of `claude`, such as a Grok Bot routine's.
  The key is read from a prompt, kept in the credential chain with its URL's hash, and
  sent only to that URL; the route is kept in `wakes.json` in comms' state folder. A name
  with a route rings only by it, only while a sign-in acts as it, and `ring_chat` from
  another module answers `off` for it. `wake set` and `wake remove` refuse to run inside
  an agent session's process tree. A `wakes.json` that can't be read holds every ring.
- Where the connector's words are true of any chat app, comms names a chat app, not
  Claude: a connector binding's `via` (the Comms page, the roster and `agents --json`)
  reads `a chat app, through the connector`, and the `connector` extra's words, the
  `[connector] identity`, `identities` and `words.from` labels and lines, the bind's log
  line, the README's "In chat apps" section and the docs say chat apps too.
- `moxi comms acp` no longer waits for a name another session holds and starts its
  agent without it: the bind's refusal ends the launch with 3 and the daemon's words,
  and no ACP host starts, as the Codex, OpenCode and terminal wrappers already do.
- With a connector that offers provider interface 11, each other chat app signed in to
  the connector acts as a comms name of its own: `chatgpt-app`, `gemini-app`,
  `grok-app` or `other-app`, or the name its code or key gives with `--identity`. Such a
  sign-in reads, sends, is rung and gets its `Mail for you` line as that name only,
  whatever identifier it passes; its address is `chat-addresses/<name>.json`. comms acts
  only for its configured names and the four app names: a sign-in naming another is
  refused `identity-refused`, and its mint is refused. An app name is bound while a live
  sign-in names it, and while the connector module is installed no other kind of binding
  can take one. A sign-in that names no identity, as every Claude sign-in and every
  one made before does, acts as it did, and `chat-address.json` is kept as it is.
  `moxi connector status` has rows for each bound app name, each app name left out and
  each refused sign-in identity; `moxi comms status` a line for each bound app name
  (`app_identities` in `--json`). With an older connector, comms acts only for sign-ins
  that name no identity, and a status row says to upgrade it.
- A module or program may mark one message it sends under a send-only name as taking
  replies until a time (`api.send_as`, `send_under` and `tell` take `replies_until`; API
  interface 13). A reply to it from the operator's own lane, or from a name it was sent
  to, is kept with it, delivered to nobody and read by `api.replies_to`, which now gives
  each reply's `person` mark. `api.end_replies` takes the mark off sooner, and
  `api.keeps_marked_replies` says whether the running daemon keeps such replies.
  `SendResult.replies_until` and a told send's `replies_until` say that the mark was
  kept; None on a message that posted means it takes no replies. Every
  other reply to a send-only name is refused as before. The store moves to schema 12.
- A Stop holds the turn for a debt the session was just handed even when the daemon reads
  the Stop's `owed` query before the `injected` that put the message in. The query went
  on a connection of its own and could be read first; the daemon then counted the message
  undelivered and let the turn end with no reminder and nothing recorded. The query now
  names the highest id the adapter put in (`through`), and the daemon counts nothing at
  or below it undelivered.
- `moxi comms acp` takes `--model`, `--effort`, `--add-dir` (repeatable) and
  `--off-posture`, and hands them to turns' ACP host as given; `--dry-run` prints them.
  Each `--agent-arg` reaches the host as one word, `--agent-arg=WORD`, so a word that
  starts with a dash reaches the agent. An Antigravity launch in `auto` mode that carries
  comms' tools is stamped `MOXI_COMMS_SHELL_REACH=off` and taught the tools only. Comms
  API interface 12 adds interfaces 10 and 11 together and `api.ACP_WRAPPER_FLAGS`, the
  options the wrapper hands to the host.
- A send to a session in its own terminal whose terminal host says it holds more than one
  session open (Grok after `/clear`, `/new` or a `/resume` back) adds `It may be in the
  session the person left.` to its handed-over words, in `send`, `send --check`, a reply,
  the message tools and `Recipient.reason`. The send asks each such recipient's host
  once, all at once, with one 1.5 s deadline for them all, through turns' interface 14
  (`sending.LEFT_SESSION`, `SESSIONS_WAIT_S`); with no answer, an error or an older turns
  the words are as before. `moxi comms terminal` takes `--harness muse` once turns'
  terminal host knows Muse.
- `moxi comms terminal --harness grok --name NAME [options] -- grok [WORDS...]` (also
  `moxi-comms-terminal`) starts a tool in the person's own terminal under a comms name,
  through turns' terminal host, which needs turns' interface 12. Its adapter binds with
  `asks`, asks the daemon before each step and puts one message at a time into the
  conversation (`put_in`), reporting what the host saw (`shown`). A send to such a session
  says it is handed over when its terminal is free, never "delivered", with delivery
  `waiting`. A message sent again says so in its frame line. `moxi comms agents` shows why
  such a session's mail waits, while some does, and `explain` and `agents` read that
  reason for mail pushed to it too; a sighting clears it. The daemon's `session` answer
  carries `asks`. Comms API interface 10 adds `api.TERMINAL_WRAPPER`. `DaemonClient.bind`
  takes `asks`.
- A chat is rung at most once every ten seconds, where it was once a minute, so an answer
  that comes soon after the last ring wakes the chat in seconds. A ring still running
  holds the next until it ends, and one ring still carries all the mail that waits. The
  backoff after a refused ring keeps its minute's base (2, 4, 8 and 16 minutes, then
  every 30), and the ringer still waits a minute before it looks again after a look that
  failed, an alert it couldn't post, or a `claude` that couldn't be started. `ring` adds
  `RING_BACKOFF_S`.
- With the launcher installed, the daemon refuses a seat preset's name to a session the
  launcher started as something else. Each adapter sends its session's launch id
  (`MOXI_LAUNCHER_REQUEST`) with `bind` as `launch`, read once at its first bind: "" when
  the variable isn't set, and nothing when the launcher's API can't be loaded. Before it
  binds a name, the daemon asks the launcher's `seat_name` (interface 10). A session
  launched under another name, or with no comms name, is refused `name-reserved` with
  the seat's command. A session started outside the launcher binds with a mark, and so
  does one whose wrapper sent no launch, or whose launch the log doesn't have or can't
  read. `agents`' `seat_mark`, `api.Agent.seat_mark`, `api.RosterRow.seat_mark` and
  `--json` carry the mark. `moxi comms agents` prints `not launched as seat NAME: REASON`
  after the adapter, and `moxi doctor comms` warns once for each marked binding. A bind of
  kind `connector` and an auto-named one aren't asked. With no launcher, an older one, or
  presets that can't be read, the bind goes on as before.
- A message whose turn you stopped in a Claude Code session no longer goes in again by
  itself: it waits for the session's next turn end.
- The connector's `startup` line counts each of the name's unread messages once, from
  the daemon's `unread` read, mail held back or in an open digest included, instead of
  at most the 64 pushed to the connector, and a second line counts its late replies and
  urgent messages. The count is bounded to a second; when it fails, the line counts the
  pushed mail as `N or more`. `Link.unread` takes an optional `timeout`.
- A daemon restart, or a dropped connection, in the middle of a turn no longer puts that
  turn's mail into the session a second time. The adapter keeps what it put in as the
  launch's, takes the copy the new binding is handed into a digest of its own, and acks it
  by that turn's end; a turn that did not answer still gets the mail again. Sessions
  already running when this is installed repeat as before until launched again.
- A session with a comms name loads comms' wire module in its turns process at its
  `start`, so a later change to that file makes the session read as running old code. A
  session with no comms name loads none of it.
- While the connector module is installed, only a binding of adapter kind `connector`
  binds the names `[connector] identity` and `identities` list: the daemon refuses
  another kind `name-reserved`, reading the names at each bind, and mail for such a name
  waits until the connector binds it. `identity_state` answers `reserved`, module
  `connector`, for one that is not bound.
- A message on the operator's lane can carry the person mark. `moxi comms send` and
  `reply` there run Moxi's person test (`moxi.terminal.person()`) and mark the message
  when it holds; the Comms page marks a send when its request carries ui's person mark.
  The send goes through either way. The daemon keeps the mark for the operator's lane
  alone (`send`'s `person`; beside any other name it is refused) and lists the
  capability `person-mark`; `attributed_message` gives `person`. comms.db's step 11
  adds `messages.person`, so older messages carry no mark. A caller of the API sends
  none. Comms API interface 11 adds `attributed`'s `person` and
  `api.keeps_person_mark()`. The mark is as strong as the operator's credential and no
  stronger (`docs/security.md`).
- The connector's `send` tool and a session's comms `send` and `reply` tools take the
  operator's words as `words` (1 to 8 quotes, each exactly as heard) and `asked` (the
  question as it was put), which go on the message's `::words` line after its text and
  questions. `api.send` and `api.check` take them as keywords, and the page's send box
  sends its text as the operator's words, one quote per line, unless it is over 8 lines
  or 1,800 characters. `moxi comms send` and `reply` take none. Words that can't go on
  the line, `asked` without `words` among them, are refused (`words-shape`).
- The retired standalone OpenCode server and window are gone. The OpenCode home check
  starts its own bare server, while hosted sessions and their cross-platform console
  handling live in turns.
- A session whose harness takes messages into its own terminal binds with `asks: true`
  and asks the daemon before each step (`hand_next`, `hand_report`). comms.db's step 10
  adds `hands`, which holds a message sent into a terminal until it shows: it is never
  sent again by itself, its sender and the connector are told once after 5 minutes, and
  `moxi comms unseen` lists such messages and sends one again or lets it go. `remove`,
  `explain`, `agents`, the tools' history and the Comms page read them too.
- The `send` block reads the address's queue again after a send when the read is refused,
  gets no answer, can't be read, or comes before comms has queued the message: a second
  apart and three times more at most, as the Comms page reads a 503 again. A held
  message's receipt then says how many now wait. The message is still sent once.
- Comms API interface 8 adds `api.chat_link(identity=None)`, a read of whether the
  connector holds the identity, an address is recorded and the last ring to that chat was
  accepted. Its result contains no session id, rings nothing and writes nothing.
- `[connector] account` names the Claude account, by its id in the core's accounts list
  (`moxi.accounts`), that the ring runs `claude -p --cloud` as: the ring runs with that
  account's environment, or the default Claude account's when it is empty, which with no
  accounts listed is the process's own, as before. An id the core doesn't list rings
  nothing; the ring row, `ring_chat`'s answer and the doctor's new `ring account` row say
  why. comms' config refuses an id that isn't written as one (`ring.ring_env` makes the
  listing check each time a ring reads the list).
- On a connector with provider interface 6, comms' `mail` section of `startup` is keyed
  on the chat's Moxi identifier and shows the line of the name the identifier picks, and
  `startup` records the chat's session id as that name's chat address, which that
  name's mail rings. An identifier that names no listed name, as a tool call's does,
  picks `[connector] identity`. The README's "Several names" says how a chat picks its
  name, and `docs/security.md` that the identifier is a selector, not a lock.
- Home's Comms row sends the count of messages waiting as its figure `waiting`, in the
  shape ui's `docs/home.md` sets out, and no items.
- `moxi comms acp` (also `moxi-comms-acp`) starts an ACP session with a comms name,
  through turns' ACP host, for each harness turns has an ACP profile for. Mail goes in at
  turn boundaries, and interrupt mail into a running turn where the session takes it.
  `copilot`, `muse`, `antigravity` and `grok` are adapter kinds of their own; cache has no
  clock for them, so their mail is never held for a cold cache.
- When a permission prompt or a question in a session with a comms name waits for an
  answer, comms sends each of the session's directors one `[no reply]` notice: who is
  waiting, on what, and the Sessions page's address. It is answered there, not through
  comms. A request Moxi's own policy answers sends none. The notice holds up to 200
  characters of the title the agent gave the request, which may be the command itself;
  comms adds nothing else of the tool's input.
- On Windows, an adapter whose bind is refused no longer runs through all three wrapper
  replacements. A refused bind starts nothing, and the next start or prompt asks the
  wrapper for one more; the same prompt-paced retry works past the wrapper's cap.
- The Codex wrapper and comms doctor give turns' reason when turns says its Codex host
  cannot start here.
- comms' `[connector]` gains `identities`, more names the connector acts for beside
  `identity`, and each listed name keeps its own chat address and ring state: the
  default name's in `chat-address.json`, every other name's in
  `chat-addresses/<name>.json` in comms' state folder, declared as the
  `chat-addresses` store. `api.ring_chat` rings a listed name's chat from its own
  file and answers `off` for a name the connector doesn't act for. An entry Windows
  keeps as a device name (`con`, `nul`, `com1` and the rest) is refused. The
  connector keeps the names it read at start until it starts again. With
  `identities` empty nothing changes.
- comms' four tools in the Claude apps take an optional `identifier`, the Moxi
  identifier the chat gave `startup`: a call whose identifier is a name of
  `[connector] identities` reads, sends and is rung as that name, each bound on its own
  link; none, or one that names no listed name, acts for `identity` as before, and a
  malformed one is refused `bad-input`. On a connector older than provider interface
  6 the listed names are provisioned and wait unbound, and a call naming one is
  refused `needs-interface-6`. On such a connector, while names are listed, `startup`'s
  mail line names no name and `startup` records no chat's session. Each name's sends count
  as the chat's for the asks gate. With `identities` empty nothing changes but the refusal
  of a malformed identifier.
- A message is booked as handed only when the current binding also retains its complete
  payload. A failed author or room read, or a delivery-book write that cannot complete,
  leaves the mail waiting for another release point instead of hiding it. The connector's
  clear also keeps ordinary mail an earlier check counted but could not list. Restart the
  daemon and connector after updating; until both restart, the running pair does not have
  the full delivery and clear protection.
- With connector interface 9, the wake-up repair line reaches every Moxi tool answer,
  names the configured startup identity, and appears once. With an older connector,
  comms' four tools keep adding it themselves.
- With a connector that offers interface 10, comms tells `startup` what it knows of the
  session id the chat gave: that mail can wake the chat, that the id was refused before,
  that the `claude` command can't be found or started, or that the id isn't tested yet. It
  rings nothing to find out.
- comms supports macOS for the daemon, the `moxi comms` commands and Claude Code
  sessions, and its package metadata names macOS. On a real Mac, two Claude Code sessions
  exchanged mail, a killed adapter was replaced, and mail still arrived after launchd
  stopped and started the daemon. The daemon's return after a log out and in, and the
  keychain in a desktop login, aren't checked yet.
- The README says what works on Windows and what doesn't. Checked there with the real
  `claude.exe`: the launch, the adapter's replacement, Ctrl-C, Ctrl-Break and a closed
  console; and with the real OpenCode, its window and a closed console. No mail reaches a
  Claude Code session there yet, and the Codex wrapper doesn't start.
- The keychain step's failure line says how to unlock the login keychain when macOS
  refuses a write over SSH (error -25308), not only when `keyring` calls it locked.
- A send to a session whose cache reads limit-blocked is held for it, not refused.
- A message can carry the operator's exact words on its last line, `::words {"said": [...],
  "asked": "..."}`. Comms API interface 8 adds `operator_words(message_id)`, which returns
  them when the sender may carry them, and otherwise says why not: they count from the
  connector's names (`connector.identity` and `connector.identities`) and the names in the
  new setting `words.from` (empty by default), each
  only for a message it sent while bound as a standing identity, and from the operator's
  own message.
- A send whose text ends in a `::words` line is refused (`words-line`), and nothing is
  sent.
- Comms API interface 9 adds `replies_to(identity, reply_to, author)`: the replies one
  name sent to another in answer to one message, each with its attribution, text and id,
  read through the daemon's existing `replies_to` query, so nothing new is read. A
  daemon older than the query raises `DaemonError`, with the restart that cures it.

## 0.3.3 (2026-12-19)

- When mail can no longer wake the chat in the Claude apps, comms says so. Each answer of
  its four connector tools ends with one line telling that chat to call `startup` with its
  own current session id; a send to the name answers `waiting` with the reason, where it
  answered `live`; and `policy.queue_owner` and the names in the new setting
  `connector.ring_alert_to` (empty by default) get one message. This covers an archived or
  missing session, an id never given, rings that time out or fail, and a `claude` command
  that can't be found or started.
- A session id the chat gives `startup` no longer replaces one that works for good until a
  ring to it is accepted: if it is refused as archived or not found, the earlier id takes
  its place and the same mail rings it at once.

## 0.3.2 (2026-12-18)

- Known problem: `moxi comms codex` doesn't work on Windows yet. Turns' Codex host needs a
  Unix socket, which Python doesn't have there, so the host ends at its start. A headless
  launch through moxi-launcher can still say it started; the error is in the run's log.
- The OpenCode hosted adapter takes its cache source and default agent's model from
  turns' host's report at each register, instead of running `opencode db path` and
  `opencode debug config` itself. `default_agent_model` now lives in turns; comms
  imports it from there.
- The unused standalone OpenCode adapter and the tests that launched it are gone.
  OpenCode bindings use the hosted adapter on turns' host.
- Operator reply debts now use the configured operator name shown on the message. A
  reply to that name or to `operator` pays the debt, while an unanswered row and the
  owed status name the configured operator.
- OpenCode wrapper tests write roster working folders as escaped TOML on every system,
  and the roster documentation explains the supported Windows path forms.
- `moxi comms pi` starts a Pi session with a comms identity: its wrapper binds the name, forks its adapter, and execs `pi` with turns' Pi launch additions; the adapter delivers mail through turns as a turn or a steer and settles it from the turn's outcome. The `pi` kind reads its cache through cache's Pi clock.

- OpenCode's hosted reply check posts its reminder once again and settles the debt after
  the identity replies.
- comms' API advertises OpenCode's hosted wrapper in `WRAPPERS`, `HEADLESS` and
  `ENDS_ON_BIND_TIMEOUT`; `BIND_WAIT` includes its wait. A named OpenCode launch can
  now run headless with the same exit rule as Claude Code and Codex.

- `moxi comms opencode` runs on turns' OpenCode host, as `moxi comms codex` runs on
  turns' Codex host: a `--name` form taking the host's flags (`--model`, `--agent`,
  `--options-file`, `--instructions-file`, joined after layer one, repeatable
  `--instruction-file`, passed after it, `--auto-approve`, `--resume`, `--fork`,
  `--no-window`), and the roster form, which still chooses a free
  model at launch, now from `opencode models --verbose` in the order of OpenCode's model
  list file, and passes it as `--model` and `small_model`. comms runs no OpenCode server
  of its own and posts no reminder itself; the reply check runs in the host's stop
  handler. A roster row that names `binary` is refused (the host finds OpenCode on PATH),
  `--opencode` and `--ready-wait-s` are gone, and a request on another model is no
  longer noted. The session record's helpers are `adapters/opencode_record.py`, the
  model choice `adapters/opencode_models.py`.

- A Claude session whose turn ends on a usage limit or an API error with no model request gets no mail until a request succeeds or the stated reset passes; its directors are told once.

- A teller call's cost no longer grows with its told log: each process keeps a summary
  per key (numbers, never a line's text) and reads only the lines written since its last
  read, through the core's `files.open_onward`, plus the lines of the keys it answers
  about. `retry_told` reads only the keys that may still owe a try or a heads-up. A told
  log is rewritten once a fifth of its bytes are dead, not each time its first key
  expires, and a line written after its key's keep has lapsed is left out, so the key
  reads as never told. No caller changes.
- Wrappers that run a turns host now share one adapter body and one launch path. Codex
  keeps its thread record, cache path, layer one and Windows host lookup in its own
  adapter, while the Claude and Codex wrappers keep their existing commands and
  behaviour.
- An unhandled hand is retried after 5 seconds, then with a doubling wait capped at 10
  minutes. An answered turn or new session clears the wait, while a same-session
  reconnect does not. With launcher installed, queued rows are held while launcher
  marks the session stuck; without a readable launcher, only the retry wait applies.
  Neither hold applies to the connector's own reads: `check_messages` returns every
  unread message and clears its wait.
- A Claude session whose replacement adapter is refused after a prompt's wait is told
  why at its next prompt, before any new binding line.
- `retry_told` reads its record once for the heads-ups its keys owe, instead of once for
  every kept key with a subject.
- The opencode model-refresh timing row sets its short limit only for the slow case,
  so a fetch-fail or an exit keeps its own reason.
- A teller call folds its told log once per hold, not once per write, and checks a key's
  characters without a per-character lookup. A tell on a long log is about twice as fast.
- Claude and Codex adapters mark a `turn_ended` that only settles a refused or lost
  hand-in with `hand_in_failed: true`. The daemon settles that report without treating
  it as a turn or releasing waiting mail, so two failed hand-ins cannot keep handing
  each other back without a real release point.
- A granted sender may post a streamed finding beside its final report. Store schema
  step 9 records each granted post as `report` or `finding` (older rows become reports),
  the daemon payload marks findings, and the Claude and Codex adapters hand that mark
  to turns while leaving final-report calls backward compatible. The `session` report
  route now has `finding(claim, invocation, text)`. A finding is posted only when the
  daemon's hello lists `grant-findings`; a daemon started earlier refuses it instead
  of storing the send as a final report.
- A claim holder's file is removed once: the first close that asks for removal does
  it, a close that comes while it runs waits for it to finish and removes nothing,
  and a later close removes nothing. Two closes of one holder no longer race to
  delete the same file.
- The clean-home test now names an audit line that does not split into four fields,
  with its line number and the lines on each side, before it reads the fields.
- The daemon offers a binding-owned `unread` read for connector calls. It lists that
  name's handed mail from both the pushed window and overflow, classifies recent late
  replies and urgent messages, preserves the durable possible-repeat mark, reports one
  waited reply's state, and counts held unread rows once without changing delivery
  state. `open_digest` now removes an id from overflow too, so a message already taken
  into a digest cannot be pushed later during a window top-up.
- The connector's `send`, `send_and_wait` and `check_messages` answers now put up to five
  unread late replies or urgent messages first and mark mail read only after the answer
  is written. `agents` reports how many wait without taking them. `check_messages` reads
  the remaining backlog newest first by default, reports exact unread counts and ages,
  and can clear ordinary mail through the exact id bound from its last written answer.
  A clear keeps urgent mail, replies to the connector name's asks and every history row.
  Rings choose front mail before the pushed buffer and skip replies awaited by a live
  `send_and_wait`. Send tools also record completed sends for restart answers when the
  connector offers that interface.
- `moxi comms opencode` (`moxi-comms-opencode`) runs on Windows. The OpenCode window is
  a plain child in the wrapper's console, in a job that ends it and all it started if
  the wrapper is killed. Ctrl-C goes to the window, not the wrapper; the console's
  modes are put back after every window; closing the console ends the window, the
  server and the wrapper, and is recorded as the window's cause even when the window
  exits before the wrapper's close handler runs.
- A Claude session's adapter that dies while the session runs is replaced on macOS
  and Windows too. On macOS the daemon starts the new one as on Linux, reading the
  session's environment through the core's `moxi.proc.process_env`. On Windows the
  session's wrapper replaces it, at most three times in ten minutes, writing what it
  did to the session's log; past that the session's note says mail has stopped and to
  relaunch. The daemon and the listener start none there.
- `moxi comms codex` (`moxi-comms-codex`) has its Windows side, with a person and
  headless, but doesn't work there until turns' Codex host can start on Windows (the
  known problem above). The wrapper stays for the session: it starts the adapter, waits
  for its bind, starts turns' Codex host through its console-script launcher as a plain
  child in the same console, in a job that ends it if the wrapper is killed, and exits
  with the host's code. The adapter finds the host's session by its place just under
  that launcher. A headless host ends when its adapter does. `moxi comms doctor` says,
  under its `codex` row on Windows, that Codex's sandbox reaching comms' pipe is not
  proved yet.
- `moxi comms claude` runs on Windows. The wrapper stays for the session: it starts the
  adapter, waits for its bind, starts `claude` (a `claude.cmd` shim included) as a plain
  child in the same console, in a job that ends it if the wrapper is killed, and exits
  with its code. Ctrl-C goes to `claude`. A resume that names no session id
  (`--continue`, `-c`, `--resume` with no id, `--from-pr`, `--teleport`) is refused on
  Windows: use `--resume <session id>`.
- The Claude adapter takes an endpoint as its session's only when the launch proves it:
  the endpoint's harness is the wrapper's own process, kept across the exec, or it
  answers the session id the launch named and its harness runs under the process the
  wrapper started. On Linux and macOS an unnamed resume through a program that runs
  Claude as its child gets no endpoint: the adapter says so once in its log and the
  session's note, and mail waits.
- A wrapper reads its adapter's first word on a thread with the same deadline on every
  system, so the wait works on Windows, whose `select` takes no pipes.
- The OpenCode adapter's `opencode serve` and its window end with the wrapper that
  started them, with everything they started, however the wrapper ends, on Linux,
  macOS and Windows: they are started through the core's `moxi.proc.tie`. They used to
  outlive a killed wrapper on macOS and Windows, and on Linux anything they started
  outlived it. The model-list refresh runs through the core's `moxi.proc.run`, which
  kills what it started on timeout on every system.
- A wrapper's adapter watches its session's process through the core's process handle
  (`moxi.proc.Handle`), taken in the adapter after it forks and checked against the
  start time the wrapper read before it, on Linux (a pidfd, or a poll of the pid and its
  start time where Python has no pidfds) and on macOS (a kqueue), where the adapter
  used to fail at its start for want of a pidfd. A headless session's end sends its host
  SIGTERM and, if it is still running 10 seconds later, SIGKILL.
- When the keychain step fails because the keychain is locked, the error says how to
  unlock it: on macOS (a login keychain is locked over SSH until you unlock it) run
  `security unlock-keychain`; on Linux unlock the desktop keyring that holds the Secret
  Service collection. Windows' Credential Manager has no lock and gets no such line.
- On Windows a Claude launch whose program is a `.cmd` or `.bat` (npm's `claude.cmd`) is
  refused before anything starts, exit 2, when one of your pass-through arguments or the
  `--native-name` holds a character `cmd.exe` reads differently from how it is written
  (`"`, `%`, `!`, `^`, `&`, `|`, `<`, `>`, a carriage return or a newline); the line names
  the argument's position and the character. An `.exe` takes any argument. The wrapper,
  the doctor's program rows and the ring find programs through the core's `which`, which
  honours `PATHEXT`.
- On Windows the daemon's start-up warning about custody left open says the last daemon
  was ended by its supervisor or crashed, since Windows gives it no clean stop, instead
  of guessing. A Codex session that ends on its harness's side now stops its wrapper
  through the wrapper's stop event on every system, where it used to send its own
  process SIGTERM, which on Windows ends it without running any cleanup.
- The token store's privacy rule is the same on every system: comms reads a stored
  credential only when the file and the store's folder are owned by you and grant
  access to no one else. On Windows this replaces the rule that the store sits under
  your profile, which refused a store on another drive and trusted a profile folder
  whose access list had been widened; on Linux and macOS a store another account owns is
  now refused even at 0600. Every folder comms makes for private data (the token store,
  session and claim folders, OpenCode's records and logs) is made by the core's
  `private_dir`, so on Windows it gets an access list of you alone instead of whatever
  its parent passes down.
- Tests: the locations row builds its paths under a short temp folder, so its daemon
  socket stays under the socket limit however many temp folders pytest has made.
- `api.tell_operator(module, name, key, text, ring_line, *, ring=True)` (interface 7)
  tells the operator directly, the two calls in one order: `text` told once per `key`
  through the teller under `module`'s send-only `name` to the connector identity
  (`[connector] identity`), with no heads-up, then, only when that copy is new and `ring` is true, one
  `ring_chat(by=module, what=ring_line)`. A `too-soon` with a wait of 65 s or less is
  waited out and rung once more; `off` and `failed` are returned and not repeated. It
  returns an `OperatorTell`: the copy's state, the ring's answer, the record, the
  `Ringing` and why. Two callers that tell one key ring once. With no connector identity
  (comms' config can't be read) nothing is sent, the ring reads `off`, and `why` says so.
- On Windows a `ProcView` read through `/proc` no longer sends Ctrl-C. Where it found
  no `/proc/<pid>` it asked whether the process runs with `os.kill(pid, 0)`, and on
  Windows signal 0 is `CTRL_C_EVENT`, which interrupts every process sharing the
  console. It asks the system's process table there instead. The default view on
  Windows is psutil's and never reached this read.
- On Windows a claim file's write is no longer lost while something reads the file. It
  went in by a plain replace, which Windows refuses while another reader holds the file
  open, so an adapter whose daemon connection closed while a sender or a doctor read its
  file never marked it offline. It goes in through the core's `moxi.files.replace`, which
  tries again for up to a second.
- On Windows the session hook finds comms' daemon. Given the session's environment, it
  looked for the daemon at a socket path in the runtime folder, where Windows has none,
  so every Claude session there read comms as offline at its start and got no roster
  updates. It now asks the core for the daemon's address under that environment (the
  pipe on Windows; on POSIX also the short path a long runtime folder gets).
- On Windows `ClaimServer.spawn` starts its child. It started a gate process that took
  the pipe by `pass_fds` and exec'd the program, which Windows lacks; there the program
  now starts suspended, is written to the claim file as a `tree` root and is then
  resumed, so the root is still in place before the program runs and the process
  returned is the program itself.
- On Windows `moxi comms opencode` says it doesn't run there yet and exits 2. Its window
  takes a POSIX terminal and stops on SIGHUP and SIGQUIT, so it died with a traceback
  before the adapter started. The adapter's own stop of its server, and of a model-list
  refresh that runs past its bound, no longer raises there (it signalled a process group
  with `os.killpg`, which Windows lacks); it ends that process alone, not a child it
  started.
- On Windows the daemon stops cleanly on Ctrl+Break, as it does on SIGTERM elsewhere: it
  closes its custody intervals and its pipe and exits 0. Windows has no SIGHUP, and a
  SIGTERM sent there ends the process with no handler run. A daemon that had finished
  starting waited to be stopped with no timeout, and Windows runs a signal's handler only
  when the main thread runs Python code, so it took the break and went on; it now wakes
  twice a second to let the handler run.
- On Windows comms reads cards again. The read opened a card with `O_NOFOLLOW`, which
  Windows lacks; there it now refuses a card that is a link or another reparse point by
  its own `lstat`, and reads only the file that `lstat` saw.
- On Windows the send-only verbs (`send-only add --take`, `renew`, `remove`), a send
  under a send-only name and the connector's sign-in code mint work from your own
  terminal. Windows never gives an orphan a new parent, so comms' strict walk up a
  process's ancestors met an exited parent for nearly every process and refused it; it
  now ends there, and at a pid a later process took, as at a process with no parent. A
  process comms can't read is still refused. Linux and macOS are unchanged.
- On Windows a claim socket is a `moxi.ipc` pipe throughout: comms tells whether a
  holder serves one by its lock, takes one stamped in `MOXI_COMMS_CLAIM_SOCKET` when it
  is named for this comms' runtime folder, refuses any other pipe stamped there by its
  name without opening it, and removes its lock file from that folder.
- A headless Claude session's adapter writes the launcher's turn record, as the Codex
  adapter does: the brief's turn and each later turn that ends `answer` or `error`, with
  the harness's error, keeping the first error. The launcher no longer has to read a
  Claude launch's turn from its run log. The writer is `HeadlessEnding`'s, shared by
  both adapters.
- Layer one uses bare `moxi comms` only when the agent shell positively resolves this
  install. A different or unavailable lookup gets this install's absolute command in
  POSIX, PowerShell or cmd syntax and a line saying which case it is. Older Claude
  wrappers keep their generic line, and tools-only sessions keep no shell line.
- A teller alert can name a heads-up: `api.tell(..., heads_up="<subject>")` (comms API
  interface 6) sends one line to the new `[policy] heads_up_to`, else the queue owner,
  for each named recipient whose delivery reads `held-cold`, `unbound` or `waiting`,
  naming the recipient, the module and the subject and never the alert's text. It goes
  once per alert and recipient, under the alert's key plus `heads-up`, is tried again
  as any teller key, and is not sent to the recipient itself or to a name the alert
  reached. `retry_told` sends the heads-up of a send it posts.
- `moxi comms claude --headless` runs a Claude Code session nobody sits in, which holds
  its name until its exit rule ends it, as `moxi comms codex --headless` does: the same
  `--exit WHEN`, `--brief TEXT` or `--brief-file F`, `moxi comms exit-session` and end
  line. The wrapper binds the name and execs Moxi turns' Claude host
  (`moxi-turns-claude-host`), which runs each turn as one `claude -p` run on the
  session, holding a lifeline only the session's adapter holds. The session id is the
  host's flag; `-- --resume <id>` continues a session and `-- --resume <id>
  --fork-session` forks one. A resume that names no id, and every line the host would
  refuse (`-p`, `--bare`, `--worktree`, a `--session-id` after `--`, a `--settings` that
  turns hooks off, among others), exit 2 before anything starts; a host that isn't
  installed exits 1. The adapter hands the brief in first and mail after its turn, feeds
  every turn to the exit watch (one Claude Code starts itself for a background subagent's
  or monitor's report included), and waits for the work the host lists. A headless
  session's adapter that dies is not replaced, by the daemon or the listener: the session
  ends with it, and the listener says so. `HEADLESS` names `claude` and `codex`.
  It needs the moxi-turns release that ships `moxi-turns-claude-host`.
- A headless adapter's exit watch, Codex's and Claude's alike, is one shared piece
  (`headless.HeadlessEnding`); the Codex wrapper's behaviour is unchanged.
- `store.schema`'s `__all__` is kept one per line in sorted order, between
  `keep-sorted` marks; `tests/test_keep_sorted.py` checks it. Nothing it does changes.
- `send` and `reply` take `--see PTR`, repeatable (`see` on the agent tools, `api.send`
  and `api.check`): references for the new questions the message asks with `--ask`,
  handed to the module that records them. `--see` without `--ask` is refused, as is a
  send whose recording module answers without reading the references; with no target
  that keeps questions they go as a plain `See:` line.

- Every time comms shows follows the core's time zone and clock settings: the CLI's
  history and wrapper rows, the held and frame lines, the lowering and listener
  notices, mail status and the teller's words, and the page's times, which now go
  through ui's shared formatter (moxi-ui 0.2.9 or later). Days on the page are cut
  in the shown zone. The MCP history rows keep ISO UTC, as ruled.

- Mail status names a session's harness from the core harness table. Its Claude adapter
  now reads `Claude Code`, matching the product's display name.

- The Codex adapter resolves its rollout folder through the core harness table using the
  agent's environment. On Windows it follows `USERPROFILE` when `HOME` is absent. A
  quoted `CODEX_HOME="~/x"` now expands under that environment's home, an edge where
  Codex itself does not expand the tilde.

- Questions a message puts to the user: `moxi comms send` and `reply`, `api.send` and the
  `send` and `reply` tools take `--ask "<sentence>"` (`ask`), `--asks REF,...` (`asks`)
  and `--on ROUND|PROJECT` (`on`). A module that keeps questions plugs into the new
  entry-point group `moxi.comms.asks`, checks them before the post and records them after
  it; comms records none itself. While one answers and the new `[asks] person_answers` is
  `require` (the default), a message to a person other than the chat whose typed posture
  wants an answer and that names no question is refused where its project keeps
  questions, and comms' context block, the two tools' descriptions and `--help` carry
  the line that teaches the options. Every adapter's `bind` names `folder`, the folder
  its session was launched in, which the tools hand on as the sender's own. The tool
  list's bound is now 7,000 characters.
- The package metadata records why its operating-system support remains Linux-only.
- Queue notices can name one generic owner with `[policy] queue_owner`, whose shipped
  default is empty. Comms API interface 5 adds `api.queue_owner` and the teller's
  `to_queue_owner`: the configured standing identity is always included, named copies
  remain, duplicates collapse, and the owner's copy never expires. `moxi comms doctor`
  reports an empty, invalid, unprovisioned or ready owner without naming one in Moxi's
  defaults.
- Every recipient copy dropped as expired now creates one durable, owner-only obligation
  in the same store transaction. The recoverable consumer sends it under
  `comms-notices` without expiry and records `pending`, `queued`, `delivered` or
  `refused`; `moxi comms notices` and the page list unresolved rows newest first, and
  `notices --resolve MESSAGE-ID RECIPIENT --as NAME` timestamps a resolution without
  deleting history. `comms.db` moves to schema step 8 at its next write; an older comms
  cannot open it afterwards, so a downgrade needs the store's backup.
- The group `moxi.turns.report_routes` has comms' entry `session`, the object
  `moxi_comms.grants:ROUTE`, the route a granted sender's report is posted through.
  Its `claim(grant)` answers one string carrying the grant id and the credential, and
  its `deliver(claim, invocation, text)` answers None when posted, else the reason.
  A post that got no answer answers its reason as a refusal does.
- `revoke_grant` revokes a granted sender and frees its name. An unknown id does
  nothing. The daemon's start, the reconcile of send-only names, and `moxi doctor`
  revoke a grant whose claiming process is gone, whose launch has ended, or which
  stayed unclaimed past the bound it was given. A launch the launcher does not list
  is left alone, including one that failed before it had a process.
- `deliver` posts one message from a granted sender to its recipient, with
  `[no reply]`, and hands the invocation id to the recipient with the message. It
  answers once the daemon has accepted the post, with the reason nothing was posted,
  or that the post left and no answer came back. A revoked grant, a wrong credential,
  or a send aimed at anyone else is refused `grant-refused` before the post. The
  daemon's hello lists `granted-senders`, and a refusal of such a send is
  `grant-refused` (1117).
- The first `claim` of a granted sender returns its credential once. comms stores only
  the hash, and the credential is left out of the result's representation. A second
  claim, an unknown grant, a revoked grant, or one still unclaimed past the bound it
  was given is refused `grant-refused`. The late one is revoked, which frees the name.
- Granted senders: `grant_sender` records a launch's sender name, formed as a scoped
  sender's name is (`builder-subconscious@acme` for `builder@acme` and the word
  `subconscious`), and returns the grant's id. A name a live session holds, a send-only
  name, a word a module declares for a scoped sender, or a name an unrevoked grant
  already holds is refused `grant-conflict`, and the reason names what holds it. While
  the grant stands, no session binds the name, no program registers it and nobody mails
  it. comms.db moves to schema step 7 at its next write; a comms older than this one
  can't open it afterwards, so a downgrade needs the store's backup.
- A comms launch nested under another harness session waits for its own turns endpoint
  instead of taking the ancestor's. If its Codex adapter fails during startup, its
  adapter log names the cause before the host stops.
- The keychain credential step now runs only from the account's default comms home, so
  a test, probe or other moved home cannot replace the installed comms tokens. Renewing
  a reserved name or scoped sender word also removes old copies from every reachable
  credential step before writing the new token.
- If your comms home was already moved for good, upgrading can leave its tokens in a
  keychain that comms no longer reads. Run `moxi comms reserved renew NAME` once for
  each reserved name, `moxi comms reserved renew --word NAME` for each word, and
  `moxi comms send-only renew NAME` for each program name. Instead, you can set
  `[credentials] keychain_home` to that home's state directory to keep using the
  keychain. Keychain entries carry no home in their key, so the opted-in home shares
  entries with the account's default home; use `[credentials] keychain_home` only when
  that home is the comms home in use.
- On Windows, a shell outside every session can run `moxi comms send-only add --take`,
  `moxi comms send-only renew` and `moxi comms send-only remove`, and the connector can
  mint a sign-in code.
- On Windows, an exited parent no longer makes comms refuse a send under a reserved name
  from outside every session. An exited parent, or a newer process reusing its pid, is
  now the top of the ancestry walk on every system.
- With launcher installed, a closed row whose top case is mail and that no session holds
  links `Launch`, which opens Home's box on that name and applies no preset, or on the
  seat whose identity that name is, with its preset. Without
  launcher, and on the phone, where Home seats no box, the link is absent. `Message`
  stays.
- Rings. With the connector 0.1.2, when a verified agent's mail reaches comms' name in the
  Claude apps and a chat has passed its session id to `startup`, comms starts a turn in
  that chat with the mail: one `claude -p --cloud` run, at most one a minute per chat,
  that loads none of your hooks, plugins, MCP servers, skills or `CLAUDE.md` and writes no
  local transcript. The mail rides in comms' frame, redacted, each body indented and at
  most 1,500 characters, the ring at most 6,000; what doesn't fit is counted and waits
  for `check_messages`. A ring the CLI accepts marks its messages read; any other end
  leaves them for `check_messages`, and none is rung twice into the chat. Refused rings
  back off to one every 30 minutes. The last attempt shows in the `comms ring` row of
  `moxi connector status`, and every attempt in the connector's log. A ring is a turn of
  the chat, counted toward your usage: at most 60 an hour per chat. The README's
  "Rings" section has the whole of it.
- Three settings in `[connector]`: `ring_chat` (on by default), `ring_text` (on: a ring
  carries the mail's text; off: only a fixed notice) and `claude` (the command a ring
  runs; empty: `claude` on PATH). **Upgrading:** ringing is on by default, so once a chat
  passes its session id to `startup`, which asks every chat to, agents' mail starts turns
  in it with no change from you. To keep mail waiting for `check_messages` as before, run
  `moxi config set comms connector.ring_chat false`.
- `startup`'s `[comms]` line, that a turn opening with a `[comms]` line was sent by Moxi
  and is never the user's word, shows only while `ring_chat` is on.
- `ring_chat(*, by, what, identity=None)`, its answer `Ringing` and `RINGING_STATES` in
  comms' API (`moxi_comms.api`, interface 3): another module rings the chat with one line of its own
  fixed words, sharing the address, the setting and the once-a-minute limit with the
  mail's rings. It runs `claude` in the caller's process and writes its attempt's row to
  the connector's log when called in the connector's process (elsewhere the row is
  dropped unless that process logs `moxi.connector.comms`). It answers `failed` with why
  when comms' config or the ring state can't be read or written, and raises only for a
  bad `by` or `what`. Importing the API still loads nothing of the connector.
- The `connector` extra needs the connector 0.1.2 (`moxi-connector>=0.1.2,<0.2`).

- A delivered message body and a `whois` card now break a line on every character a
  reader could take for one, not only on `\n`: `\r\n`, a lone `\r`, U+000B, U+000C,
  U+001C to U+001E, U+0085, U+2028 and U+2029. Each starts a new indented line, so no
  text of somebody else's can start a line at column zero. A body or card that uses only
  `\n` renders as before; a lone `\r`, which the scrub used to delete and so joined two
  lines, now breaks the line, and a card with lone `\r`s or U+2028s counts more lines
  toward its cap.
- With the connector 0.1.2 (its interface 3), comms takes the session id a chat passes
  to `startup` and keeps it as the connector identity's chat address, in
  `chat-address.json` in comms' state folder, one locked write per call; the newest call
  wins. `startup` shows comms' fixed line saying that a turn opening with a `[comms]` line
  is mail Moxi sent, never the user's word. `moxi connector status` gains a
  `comms chat address` row: whether an address is recorded, when, when it last changed and
  whether it is stale, never the id. A connector that offers interface 2 gets comms as
  before.
- The teller, comms' interface 4: `api.tell` sends a module's message under its
  reserved send-only name once per key the caller gives (a tuple of whole segments), to
  named names, live agents and policy directors, in one send or one per name. Each try is
  recorded before its send and its outcome after, in `STATE/comms/told/<module>.jsonl`,
  so a send goes at most once per try. `offline` and `cache-unread` are tried again until
  `bound_s` (an hour by default) after the key's first line, `name-reserved` too when the
  caller asks; `hold_s` keeps one call trying, and `api.retry_told` carries on what a
  call left. `api.told_records` reads the record, a dry run checks each send through
  comms' own check path and records nothing, and `moxi doctor` gains a `told: <module>`
  row per module. No schema step, setting or verb.
- The connector's `agents`, `send`, `check_messages` and `send_and_wait` text now renders
  from their structured values. Agent rows carry their tier, wait answers carry `wait_s`,
  and a reply that will arrive later is named in `notes`.
- `docs/adapters.md` says Moxi places no skills in `~/.agents/skills`, so the skills an
  OpenCode session finds there are the person's own.
- `Keep warm` is gone from the agent rows: a waiting session nothing keeps warm is a
  plain warning with `Message` alone, and keep-warm is set at launch. The page no longer
  posts to launcher's `/api/keep-warm`.
- The connector's message tools answer a read comms refuses with the code `refused` again,
  not `on_refused`, which a rename of callback names had put there by mistake.
- With the connector 0.1.1, comms gives the connector's `startup` tool its `mail`
  section: one line naming comms' name in the Claude apps, how many messages wait for
  it, how old the oldest is and who sent them, with no message text or id. It reads the
  mail the connector's binding already holds and marks nothing read. The line goes
  through secrets' chat redaction: a new `secrets` extra brings secrets with its
  personal-data set, and the `connector` extra brings that extra and python-stdnum, so
  `moxi install comms --with connector` alone gives the section. While the redaction can't run the
  section is off and `moxi connector status` says why. A connector that offers only its interface 1 gets comms'
  tools as before, with no section.
- Session spans: the daemon keeps which session id each binding served and when, from
  the bind (or the moment the bound session id changed, as on a `/clear`) to the release
  or the next change, in a new table `spans` apart from the binding history. They are
  kept 90 days after they end, at most 10,000, whatever `retain_days` says. comms.db
  moves to schema step 6 at its next write; a comms older than this one can't open it
  afterwards, so a downgrade needs the store's backup.
- The page serves `/api/name-of?session=`, the names comms bound to a session id, one per
  span, newest first, and `/api/senders?name=&since=&until=`, who mailed an address over a
  span with a count and newest time each, and how many messages it wrote then. Neither
  carries a mark, and neither is the gateway's.
- A `send` block any page can place with `to` (and `session`): the page's send box for
  one address, desk only. The Comms page now draws its box with the same block.
- `moxi comms status [--session ID] [--json]` shows one session's mail: the name it
  holds and its state, how many messages are queued for the name and the oldest one's
  time, each reply it owes and why, and the last refusal its adapter was given. With no
  `--session` it is this process's own session; `--session ID` finds the session whose
  claim file records that launch or harness session id. A gone adapter or a stopped
  daemon reads unknown where it matters, and the verb still exits 0; it exits 3 when no
  adapter is known for the session, an empty `--session` included. Only an adapter with
  no `mail` method reads as older than this comms; one whose `mail` answer fails says so,
  and one gone after `state` reads gone. `--json` carries `mail_known` and
  `adapter_note`, so an unknown reads apart from an empty value. `claimhold.call` raises
  `MethodUnknown`, a `ClaimUnreachable`, for a method the socket doesn't have.
- A session's claim socket answers a new op, `mail`, to any local caller: the replies
  the session owes (each message id, its author, when it was delivered and why it owes:
  the operator's, a director's or a peer's ask) and the last refusal the daemon gave its
  adapter, with its time. It carries ids, names and times, never a message body or the
  token. Every adapter, the Claude shim, `moxi-comms-codex` and `moxi-comms-opencode`,
  keeps its last refusal in its claim holder, and each answers its owed replies from its
  ledger; a module's own binding keeps no ledger and answers `owed` null.
- A digest whose turn had started when its Claude session's turns endpoint went away (a
  plugin reload, a crash) is no longer settled `unhandled` at the loss, so it is not
  handed to the session a second time. It stays open, a steered one too, and the new
  endpoint's end of that turn settles it. When the first look after the loss finds no
  turn open, or another one, it is settled `unhandled` there and goes again. A digest
  handed in but not yet started is still settled `unhandled` at the loss.
- The adapter's look after such a loss that finds the session idle sends a new activity
  notification, `relook`: a release point for unflagged mail only, since a reload is not
  a turn. The first look still sends `look`. A daemon older than `relook` drops it.
- A warm send is pushed to its session at once even when a digest of that name was left
  unhandled: it no longer waits behind the returned rows, which go at the next release
  point. A newer message can now reach a session before an older one.
- A new delivery, `unchecked`, for a recipient whose cache comms has no clock to read
  (the cache module missing or not loading, an agent kind or harness with no clock, a
  model with no lifetime row). Its mail goes at once as `live` mail does, and the send
  says why its cache went unread, since it may wake a cold session. Before, these read
  `live`. It is a new value of `sending.DELIVERIES` and of the `send`, `reply` and
  connector tools' `delivery` enum, so a client that checks the enum strictly needs it.
  The connector's `send_and_wait` waits on it as on `live`; `moxi comms help unchecked`
  explains it. With `[cache] required = true` a send whose read finds the cache module
  missing is refused `cache-unread` (exit 75) instead.
- The `send` and `reply` tools' results, and the connector's, give each recipient a
  `reason`: the text the verb prints for it, null where it prints none.
- A `--held` send to a cold recipient prints its `held:` line too, and the recipient's
  reason carries it after the `--held` NOTE.
- A new extension group, `moxi.comms.hold_lines`: for each cold recipient comms calls
  every entry as `hold_line(by, recipient, session, *, env)` (the sender's name, the cold
  name, its session id) and prints any text answered under the `held:` line, in the
  recipient's reason too. An entry that raises or answers anything but text or None is
  logged and adds nothing. With launcher installed, a sender that directs the cold
  session's launch reads how to relaunch it.
- The `history` and `remove` tool descriptions are a little shorter.
- With launcher, a warm `Cache` line on an opened agent ends in the session's next
  keep-alive where launcher gives one (`next_keep_alive_at`): `kept warm while 1 agent
  works, next keep-alive 19:49`, or `next keep-alive due` once that time has come. A null
  or missing time, or a failed read, draws nothing.
- A `project-facts` component for the Projects page: the opened project's lead and
  agents read `not running now` where no session holds the name, while comms' roster
  can say so.
- With launcher, an opened agent's `Session` line names the model and effort its launch
  was started with (`planner · claude · opus · high`). Without launcher, or while its read
  fails, neither shows.
- The launched sessions on the page read launcher's `holds` wait as launcher's Home row
  does: a session whose open holds alone keep it waiting reads `waiting on 1 open hold`,
  or `kept warm while 1 hold is open`.
- Scoped senders, under a new interface of comms' API, 3 (interface 2 plus them): a
  send-only name comms forms from one parent comms name and a word a module declares by
  an entry point in the group `moxi.comms.scoped_senders` (`builder-digest@acme` for
  the parent `builder@acme` and the word `digest`). Only the declaring module's code
  sends under it, with the token comms mints for the word, from outside every session,
  and to its parent alone (`api.send_scoped`); its messages carry `[no reply]`, read
  `(send-only)` and are delivered as any message is. Nobody mails it, no session binds
  and no program registers a name of a declared word's form, and no roster, snapshot,
  join or leave notice or page lists it. A name of the form held before its word was
  declared stays its holder's, and that parent's scoped sender is in conflict.
  `api.scoped_sender(name)` and `api.scoped_state(module, parent)` read one back from
  comms' store without the daemon, and only an active one reads back as a scoped
  sender. New refusals `scoped-undeclared`, `scoped-conflict` (wire code 1115),
  `scoped-recipient` (1116) and `scoped-unreadable`; the daemon's hello lists
  `scoped-senders`. `moxi doctor` reports a word in conflict, a held name and a word
  token it can't read, and `moxi comms reserved renew --word WORD` mints a fresh one.
  comms.db gains the table `scoped` and moves to schema step 5 at its next write; a
  comms older than this one can't open it afterwards, so a downgrade needs the store's
  backup.
- `api.delivered_messages(text)`, in interface 3, reads a text a session was handed (a
  delivered digest, with whatever the harness put around it) back into the messages
  comms framed in it: each one's id, and where it runs in the text, frame line to closing
  line (`DeliveredMessage`). It reads the text alone; a body's lines, all indented, name
  no message.
- comms' config gains `[policy] directors`, by default the plain name `fleet-lead`:
  names that direct every comms session on the box that doesn't opt out, after its
  launch's own directors. Each directs only while its name holds a standing row
  (`moxi-comms-provision --standing NAME`); `moxi comms doctor` warns for one that
  doesn't. A launch opts out with `--no-policy-directors`, or a roster row with
  `takes_policy_directors = false`. The claim, the stamps (`MOXI_COMMS_POLICY_DIRECTORS`
  beside `MOXI_COMMS_DIRECTORS`), the API's `Agent`, `Owner` and `RosterRow`, and the
  page carry which directors came from the setting; the API adds `policy_directors()`
  and `effective`, which loads the box's comms config when it isn't given one.
- On Windows the token store's profile check compares real paths: the store's and those
  of `USERPROFILE` and `LOCALAPPDATA`, with links and junctions resolved and every part
  spelled long. A store spelled inside the profile that leads out of it through a
  junction is now refused, since the profile's access list doesn't reach it there, and a
  short (8.3) spelling of a place inside the profile is now accepted.
- An opened row of a bound agent draws its `Session` line as it opens, reading `Reading…`
  until launcher's and sessions' reads answer, and then their words in the same place.
  Before, the line arrived late above `Cache`, `Waits on` and the send box and pushed
  them down a line, so a press of `Thread` or the box's `Reply wanted` just then could
  miss. A session sessions doesn't list loses the line once that read answers.
- The page's `Reading…` line, while its first read is out, shows once that read has
  been out 400 ms in every browser. In Firefox it could stay blank until something
  else redrew the page, since the page checked the wait against `Date.now()`, which
  Firefox coarsens. It now takes the wait from moxi-ui's `WaitClock`, so the `ui` extra
  asks for moxi-ui 0.2.6 or later.
- The notes, refusals, docstrings and docs name the operator neutrally, never "he" or
  "him": the `--held` and `--interrupt` notes for the operator end "so it went as an
  ordinary message".
- comms calls the core's per-home pipe address, `moxi.files.is_private`, `moxi.proc.tie`,
  `moxi.proc.Handle` and `moxi.units.is_listener`, so it needs a core release that has
  them.

## 0.3.1 (2026-11-21)

- Every digest comms hands turns, on Claude Code and on Codex, by `deliver` or `steer`,
  carries `by="comms"` and `senders`, the qualified name of each message's sender, once
  each in the digest's order; the `deliver` a refused steer falls back to carries the
  same. A session's `prompt` listeners read them as the prompt's `delivery_by` and
  `delivery_senders`. A headless Codex launch's brief carries neither.
- comms and its `codex` extra need moxi-turns 0.2.5 or later, the first whose `deliver`
  and `steer` take `by` and `senders`. With an older turns every hand-in fails and no
  mail reaches the session.
- The comms daemon replaces a Claude Code session's adapter that died while the session
  runs at once, with no prompt: it sees the adapter's connection drop, waits up to 10 s
  for its claim socket to stop answering, and starts a new adapter with the environment
  `claude` started with, so mail that waited is delivered and starts a turn in an idle
  session. At its start the daemon does the same for adapters that died while it was
  down. Run as a systemd service, it starts the adapter in a scope of its own
  (`systemd-run --user --scope`), outside the service's cgroup. It replaces one session's
  adapter at most 3 times in 10 minutes. The session's next start or prompt says once
  that its adapter had stopped, at what time, and that a new one bound it; the listener's
  own replacement at a start or prompt stays as the fallback.
- A Claude Code session whose comms adapter dies while the session runs gets a new one
  with no relaunch: at its next start or prompt, comms' listener starts an adapter that
  watches the same `claude`, reads the claim file and binds the same name, and says so
  in one line before the start's layer one and roster or the prompt's roster changes,
  which the session still gets. When none can be started or its bind is refused, the
  line is `comms: mail has stopped for <name>` with why. `moxi comms doctor` prints an `adapter` line and
  `moxi doctor` a fail row for each session whose adapter is gone. An adapter whose
  watch on `claude` fails keeps its claim file, so it is replaced too.
- `[archive] record` and `[archive] identities` name an older comms' record and
  identities files, which comms reads in place and never writes. `moxi comms history`
  and a session's `history` tool list the older record's messages before comms.db's, the
  tool with the state `archived` and a `skip` to page back past the newest messages it
  reads at once; `explain <name> <id>` of an older message says whether the older queue
  still held it for that name and whether that name's older cursor file stood at or past
  it, and that the rest of its delivery is not read; `reply` and every read by id find
  an older message by its own id, because the daemon moves comms.db's counter past the
  older ids once at its start (an older id comms.db had already used stays comms.db's
  message by id, and the older message under it is reached through `history`); and every
  name the older identities file retired is refused at bind and as a recipient again.
- `moxi comms opencode <identity>` launches an OpenCode session with comms mail, as
  `moxi comms claude` and `moxi comms codex` launch theirs. It runs the OpenCode wrapper
  `moxi-comms-opencode`, whose script is not on PATH, and names itself as typed.
- comms declares the `speech` adapter kind again, as a person kind: a binding of it (voice
  binds the operator's name as `speech`) has its mail delivered live, never held for a
  cold cache, and its cache is never read.
- The connector's `send` and `send_and_wait` are no longer refused while an agent waits on
  a single reply from the Claude app. The message posts, and the answer ends with a note
  listing the asks still open from its recipients: newest first, at most three and a
  count of the rest, each with its age and its first line. A reply through the connector
  lists the others the same way, leaving out the ask it answers. Both tools now speak every
  note of their send, and `send_and_wait` returns a `notes` field. The connector's refusals
  name only its own tools and parameters (`sending.CURES_CONNECTOR`). Agent sessions'
  tools and `moxi comms send` keep the refusal and its text.
- A connector `send` or `send_and_wait` to a name whose session has no turns endpoint now
  says in chat `NOTE: <name>'s session can't be reached right now, so the message is held
  until it is reachable.`, in its text and its `notes` field. It no longer names `moxi
  comms doctor`, which the person in the chat can't run. `moxi comms send` and agent
  sessions' tools keep their note, with how long the session has had no endpoint and where
  to look.
- With turns installed, comms' page reads turns' `/api/sessions` while a send box is
  open, with each check and every 30 s, and joins each session whose turn is open to its
  address by session id. A message the dry run would deliver to that session now reads
  `Delivered. <name> is working; it reads this when its turn ends.` Without turns, or
  for a name whose turn isn't open, the line is as before.
- The Comms page says what the connector's name is: the row of the name that comms' tools
  in the Claude apps bind reads `Claude's apps, through the connector` after the name. Each live row of
  `api.roster_rows()`, `agents --json` and the page's roster carries `via`, comms' words
  for a binding of the connector's kind while the connector module is installed, and null
  for every other row.
- Any program or service, not only a Moxi module, can hold a send-only name: `moxi comms
  send-only add NAME` registers it, `moxi comms send --as NAME` and
  `moxi_comms.api.send_under` send under it from outside every session, and `send-only
  renew` and `remove` replace its token or free it. Nobody mails it and no session binds
  it, as with a module's name. From inside a session only a plain `add` of an unused name
  goes ahead; `add --take`, `renew` and `remove` are for the user's own shell. `moxi
  comms agents` lists it as `send-only, registered`, a name an older comms kept now
  reads `send-only, nothing holds it`, and each send-only
  entry of `agents --json`, `api.roster()` and `api.roster_rows()` carries `holder`.
  `api.send_as` refuses a program's name (`not-reserved`), and `moxi comms reserved
  renew` refuses one. comms.db moves to schema step 4 at its next write; a comms older
  than this one can't open it afterwards, so a downgrade needs the store's backup.
- A Codex session can run headless: `moxi comms codex --name N --headless --brief TEXT`
  (or `--brief-file F`) starts it with no window under its name, hands it the brief as
  its first turn, and ends it by its exit rule, `--exit done|cold|idle=<D>|after=<D>`
  (repeatable; `done` when none is given). Mail sent to it starts turns while its cache
  is warm. It also ends when its brief fails, when it isn't ready within five minutes,
  and when its brief's turn hasn't started five minutes after it is; its host ends when
  its adapter does, by a lifeline only the adapter holds. The adapter's log names the
  cause in one line. comms needs moxi 0.1.11 or later.
- `moxi comms exit-session NAME [--scope S | --global]` ends a headless session by its
  name, through its claim socket's new `end` method, and waits for the name to be
  released. A claim file of a headless session records `headless` and `exit`.
- comms' API names the harnesses whose wrapper takes a headless launch, `HEADLESS`
  (`{"codex"}`), and the one parser of an exit rule, `parse_exit`.
- Every setting carries page fields, which `moxi config comms show --json` prints and
  the settings page draws: a plain label, a line where the label can't carry it, and
  the unit of each wait, age and replay limit. No setting is shown first and none is
  grouped, so the page lists them all. comms needs moxi 0.1.9 or later.
- `moxi_comms.api.send`, `check`, `send_as` and `delete` close the record they opened
  before they return; before, its connection stayed open until the garbage collector
  found it.
- Waiting mail is no longer skipped when an OpenCode or Codex adapter reconnects to the
  daemon. The daemon hands mail that waited for the agent as soon as it answers the
  reconnect, and the adapter could try to deliver it before it had switched to the new
  connection. It then dropped the message, which did not arrive until the agent's next
  reconnect or relaunch while newer mail went through. The adapter now holds delivery
  until the new connection is in place. The same applies to interrupt mail that reaches
  a Codex agent mid turn while it reconnects: it is no longer dropped, and goes into the
  running turn once the new connection is in place.
- An OpenCode or Codex adapter no longer gives up its own name while it reconnects to
  the daemon. When an attempt failed after connecting, that attempt's connection could
  report its close after the next attempt had bound. The adapter then said comms was
  offline, tried to bind the name it already held, was refused, and stopped delivering
  mail to its agent. A close from a connection the adapter has already replaced now
  changes nothing.
- An OpenCode or Codex adapter that registers again in place (`reregister`) no longer
  races its own reconnect loop. While it waited for the daemon to drop its old
  connection, the loop could bind the name first, and the register then failed after
  five seconds as "already bound" though the adapter was bound. Or the loop was refused
  by the old connection, and the adapter then counted the name as lost and dropped every
  message the daemon handed it until it registered again. The reconnect loop now waits
  until the register is done.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_comms.api.Sender`: `environ` is now `sender_env`.
- comms' page in the browser UI shell, `/m/comms/`, is rebuilt around the agents: one
  row per agent name, ordered by what it needs from you (an ask for your reply, mail no
  session takes, a warm session nothing keeps warm, then the rest by their newest
  message), each opened in place with its mail in the books, what it waits on and a
  send box that checks how a message would go before `Send` and can take a message back;
  under them today's messages, earlier days on `Show`, and threads opened in place; and
  `Other names` for the names with nothing waiting. Opening something writes the page's
  address (`agent/`, `reply/`, `thread/`, `mail/`, `others`). The README's "In the
  browser" says what each part shows and what launcher, cache and sessions add.
- comms has a row on Home in the browser UI shell, the `mail` component
  (`<moxi-comms-mail>`, order 200). When mail waits for names no live session holds it
  says so on one line, `3 messages waiting · curator and scout aren't running`, the count
  heavy, with `since 14:02` (the oldest message's time, with its weekday or date when it
  came on an earlier day) at the right, and the row needs the user (20 on Home's scale).
  Past three names it reads `curator, scout and 3 more aren't running`. With nothing
  waiting, or the daemon down, there is no row. It reads `/api/mail` when it is shown
  and every 30 s while the window is visible, and is a link to comms' page. It shows
  no message text.
- `moxi_comms.api.roster()` now carries the mail waiting per name: `Roster.waiting`, one
  `Waiting(qualified, count, oldest)` for each name with mail queued, as the daemon's
  `agents` answer holds it (`oldest` in epoch seconds).
- comms' page server has a new read, `GET /api/mail`: `{state, detail, waiting}`, where
  `waiting` lists `{qualified, name, count, since}` for each name with mail waiting that
  no live session holds, newest `since` last. `name` is the part before `@`, or the
  qualified name when two names listed share it. `state` and `detail` are as
  `/api/roster`'s. It is the one route of comms the phone's gateway serves; it carries
  names, counts and times, and no message text.
- `moxi_comms.api.RosterRow` has a new field, `cache`: a live name's cache as the
  daemon's `session` answer reads it, a `CacheFact(kind, until)` with `kind` `warm` or
  `cold` and `until` when it goes cold or went cold (epoch seconds, rounded to the whole
  second); None for a standing row, any other read, and every row on a box without the
  cache module. `moxi comms agents --json` prints it on each row, `{kind, until}` or
  null.
- `moxi_comms.api.roster_rows()` takes `with_roster=True` and then returns `(rows,
  roster)`, the `Roster` the rows were joined from, from the one `agents` call.
- comms' page server's `/api/roster` carries `today`, the server's local date
  (`YYYY-MM-DD`), and, with its `roster` topic, `waiting`: `{qualified, count, since}`
  for every name with mail queued, bound or not, oldest `since` first. Each row carries
  `cache`, `{kind, until}` or null, as `RosterRow`'s.
- comms' page server has a new read, `GET /api/messages?day=&before=&limit=`: one day's
  messages (today by default; an earlier day is read back from the message id `before`),
  newest first, at most `limit` (12 by default, at most 500), each with its author and
  tier, recipients, posture, reply, text, whether it was withdrawn, and each recipient's
  row in the delivery books (`waiting`, `handed`, `in_digest`, or why it left:
  `withdrawn`, `expired`, `reserved`); `more`, how many of the day's are left; and
  `earlier`, how many messages came before the day and the cursor that reads the newest
  of them. Message ids are strings. It reads comms' record and books on connections that
  can't write and asks the daemon nothing, so it answers with the daemon down; a store
  comms' daemon has not yet moved or migrated answers `state` `error`. The phone's
  gateway does not reach it.
- comms' page server has a new read, `GET /api/mail-state`, from the delivery books and
  the record's last day, asking the daemon nothing: `queued`, each name's waiting and
  in-session rows with the authors of the waiting ones (each `{qualified, is_operator}`,
  `is_operator` true for the operator, by the name `operator` or one the directory gives
  him); `owed`, the verified `[reply-once]` asks to the operator that no later message
  of his answers; `asks`, the open `[reply-once]` asks between agents, with whether the
  awaited name has read it; `last`, each name's newest message; and `operator_names`,
  the names that are the operator (`operator` and each the directory gives him), which
  the page makes no agent row of. An ask is answered by the rule the daemon's
  `awaiting` uses, now one shared function: a later message to the asker threaded to the
  ask, or with any posture but `[no reply]`.
- comms' page server has a new read, `GET /api/queue?name=`: the messages one name has
  a row for in the delivery books' queue, waiting or in its session, oldest first, at
  most 50, each in `/api/messages`' shape with that name's row first; `more`, how many
  rows are left. It asks the daemon nothing.
- comms' page server has a new read, `GET /api/thread?a=&b=&before=&after=&oldest=&limit=`:
  the messages between two names (by one, with a recipient tag naming the other), or
  every message by or to one name without `b`, oldest first, in `/api/messages`' shape:
  the newest `limit` (6 by default, at most 100) below the message id `before`, with
  `earlier`, how many of theirs came before and the oldest one's time, and
  `count_today`. With `after`, the newest message id the page holds, it reads only the
  messages above it and adds `changed`: for the messages from `oldest` (the oldest id
  the page holds; from the first when it is left out) to `after`, the two names' rows
  in the delivery books, or, with one name, every row of that name's messages. The page
  sends `oldest` on every refresh, so a refresh reads only the rows of the messages it
  shows, however large the books grow. `oldest` without `after`, or above it, is
  refused. It asks the daemon nothing.
- comms' page server has two acts, `POST /api/check` and `POST /api/send`, which take
  `{to, text, posture, held, reply_to}` (one address, at most 16,000 characters, a
  posture always given) and run `moxi comms send --check` and `moxi comms send` as the
  operator's lane, with `--new-name`. The operator is `MOXI_COMMS_OPERATOR` in the page
  server's environment, else the directory's one operator; with neither the act refuses
  with `operator-unknown`. Each answers `{outcome, message_id, recipients, refusal}`:
  each recipient's `delivery` and `cold_at`, and the refusal's `code`, never the verb's
  text. Neither is reachable through the phone's gateway.
- comms' page server has a third act, `POST /api/take-back` with `{message_id}`, which
  runs `moxi comms remove` as the operator: `{outcome, withdrawn, delivered, expired,
  refusal}`, the refusal its `code` only; an id that is not all digits is refused with
  `message-id-shape`. It is not reachable through the phone's gateway.
- The connector's status and tools no longer say `offline` while another binding holds
  its identity: the close of a bind the daemon refused could land after the link had
  noted the name held, and turned the state to `offline` until the next try. Only the
  binding's own connection now changes the link's state when it closes.
- Waiting mail is no longer skipped when a Claude session's comms shim reconnects to the
  daemon. The daemon hands mail that waited for the session as soon as it answers the
  reconnect, and a turn ending, the idle tick, or interrupt mail steered into a running
  turn could make the shim inject it before it had switched to the new connection. The
  shim then dropped the message, which did not arrive until the session's next
  reconnect or relaunch while newer mail went through. The shim now holds that mail
  until the new connection is in place, and injects it at the next idle tick or turn
  end.
- A Claude session's comms shim no longer gives up its own name while it reconnects to
  the daemon. When an attempt failed after connecting, that attempt's connection could
  report its close after the next attempt had bound. The shim then said comms was
  offline, tried to bind the name it already held, read the refusal as another session
  holding it, and stayed offline for the rest of the session. A close from a connection
  the shim has already replaced now changes nothing.
- The Comms page says where an agent works when launcher doesn't: with sessions installed,
  a bound name's row reads its session's folder, when it started and its harness
  (`atlas-api · started today 12:45 · claude`), and its opened row's `Session` line names
  the session and links to it on the Sessions page; opening the row asks sessions again,
  so a name typed in the harness since shows there. Launcher's where still wins for a
  session it runs. Each row of the page's roster carries `harness`, the harness its
  binding's adapter kind is a session of, or null.
- The Comms page says which project a name leads: with projects installed, a standing
  name in `Other names` that leads a project reads `leads <key>` on its shown row
  (`leads harbor-infra`), from projects' list of projects. A name that leads nothing, or
  an install without projects, shows nothing of it.

## 0.3.0 (2026-11-08)

- Config keys `connector.wait_default` and `connector.wait_max` are now
  `connector.wait_default_s` and `connector.wait_max_s`. An old key, set in the config
  file, is refused, naming the new one.
- `moxi comms delete` is now `moxi comms remove`, with no alias; the MCP tool `delete`
  and the daemon method `delete` are now `remove`.
- `moxi-comms-opencode --ready-wait` and `--notice-hold` are now `--ready-wait-s` and
  `--notice-hold-s`.
- The connector's `send_and_wait` input `wait_seconds` is now `wait_s`; the `session`
  answer's and the connector read result's `age_seconds` are now `age_s`.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_comms.api.attributed`: `deadline` is now `timeout_s`;
  `moxi_comms.api.check`: `deadline` is now `timeout_s`; `moxi_comms.api.delete`:
  `deadline` is now `timeout_s`; `moxi_comms.api.identity_state`: `deadline` is now
  `timeout_s`; `moxi_comms.api.owner`: `deadline` is now `timeout_s`;
  `moxi_comms.api.roster`: `deadline` is now `timeout_s`; `moxi_comms.api.roster_rows`:
  `deadline` is now `timeout_s`; `moxi_comms.api.send`: `deadline` is now `timeout_s`;
  `moxi_comms.api.send_as`: `deadline` is now `timeout_s`; `moxi_comms.api.session`:
  `deadline` is now `timeout_s`; `moxi_comms.api.session_of`: `deadline` is now
  `timeout_s`; `moxi_comms.cache.Clock`: `age_seconds` is now `age_s`;
  `moxi_comms.cache.Clock`: `ttl_seconds` is now `ttl_s`.

- The README is the package's PyPI page, and its links work from there. It says that the
  daemon serves comms' tools on `127.0.0.1:8450` by default and how to turn that off,
  defines "operator" and "director", lists `cache`, `whoami`, `reserved renew` and
  `migrate`, and says macOS and Windows are not supported yet.
- `docs/security.md` names the tools' loopback port and the OpenCode adapter's loopback
  server, says what another account on the machine can and can't do with each, and no
  longer says comms opens no network connection.
- `moxi comms service install|uninstall|status` is removed, and so is
  `moxi_comms.release.UNIT`. `moxi install comms` writes and starts the daemon's unit
  through the core; stop and start it with `moxi services` or the supervisor.
- Doctor fixes and the wire's daemon-is-older refusal say `moxi services restart
  comms/daemon` when services is installed. Without it they name the supervisor's restart
  of the daemon's unit by its id in this home (`systemctl --user restart
  moxi-comms-daemon.service` in the default home). A new `services` extra brings
  services in.
- The Claude and Codex wrappers wait up to 15 s for their bind (up from 5 s and 10 s),
  say after 2 s that they are waiting, and end the launch with exit 75, without starting
  the harness, when the daemon doesn't answer. They no longer start it anyway.
- An adapter whose wrapper has stopped waiting lets the name go and ends before it
  delivers anything.
- `moxi_comms.api` gains `ENDS_ON_BIND_TIMEOUT` (`{"claude", "codex"}`) and `BIND_WAIT`
  (15.0), so a launcher can tell which wrappers end a launch on a bind timeout and how
  long they wait.
- A Codex launch that resumes a thread which has had no turn yet reads that thread as
  unturned, so the cache can read it fresh. It also no longer misses the ready of a
  later reconnect.
- Held mail's help says it goes out at the end of the recipient's next turn. The daemon
  logs that a release waits on a cold cache only when mail is waiting for that name and
  has not been handed to it.
- A Claude Code turn that ends with an answer releases the session's held mail as it
  ends. The adapter marks its `turn_ended` `answered: true`, and the daemon takes that
  as proof the cache is warm: it no longer waits for the transcript to show the turn,
  so a transcript write that lags past the 8 s settle window no longer leaves the mail
  waiting for the turn after. Other turn ends read the cache as before. A daemon older
  than this ignores the mark.
- comms needs moxi 0.1.6 or later, for the unit ids its fix lines name.

## 0.2.1 (2026-11-07)

- The `ui` extra needs moxi-ui 0.2, where the page-server base now lives as
  `moxi_ui.loopback`.

## 0.2.0 (2026-10-27)

- Bindings now receive a fresh token at registration. The adapter keeps it only in
  memory, the daemon stores only its hash, and a daemon restart requires every adapter
  to bind again. The operator lane reads its token through the configured resolver
  chain and keeps that one credential at rest.
- Existing 0.1.x records are converted on the first start. Retired keep files and old
  posting-key files in comms' own store are removed when they match the old format;
  unrelated files are left alone. The old webhook posting path is no longer part of
  the live seam, and `post_as_identity` is a record write rather than a credential
  path.
- The public surfaces advance to interface 2, claims protocol 2 and CLI protocol 3.
  The old capacity settings, roster pin and keep behavior are retired, and adapters
  from the older protocol must be relaunched.
- Going back to 0.1.x after the first 0.2.0 start is not supported: old readers do
  not understand identity rows, and the old posting keys are no longer available to
  comms' live path.

## 0.1.1 (2026-10-22)

- The directory's webhook column that holds a credential's store pointer is named
  `secret_id` in a directory this release creates. An existing directory keeps the
  column name it was created with: nothing renames it, and every reader and writer takes
  the name from the table it opens, so 0.1.0 and 0.1.1 processes can run side by side
  on a directory 0.1.0 created. A directory 0.1.1 creates can't be read by 0.1.0.
- One of the retired `[policy]` keys is no longer declared, so a config file that sets
  it is refused as an unknown key, with the same exit and the generic fix ("remove it,
  or check its spelling"), rather than as a retired one. `[claude] channel`, `[policy]
  never_held` and `[policy] next_turn_refused` stay declared, each refused with its fix.
- Docs, docstrings, comments and tests are cleaned up: they state each rule in plain
  words, and the test suite uses made-up names throughout.
- The source distribution lists the paths it includes instead of the paths it leaves out.
- The other Moxi modules (`moxi-sessions`, `moxi-turns`, `moxi-cache`) now ship a README
  and a LICENSE.

## 0.1.0 (2026-10-21)

The first version of Moxi comms: messages between AI coding agents on one
machine, delivered into each recipient's session at a turn boundary.

- A local daemon, `moxi-comms-daemon`, that routes messages between named agents over a
  SQLite record and Unix sockets, with no server, account or network. Mail to a name that
  isn't running waits in the record and is delivered when a session with that name
  starts; held mail survives daemon restarts.
- The commands run as `moxi comms <verb>`: `send`, `reply`, `agents`, `history`, `help`,
  `whois`, `explain`, `cache`, `doctor` and `service`. `moxi shortcut comms` adds a bare
  `comms` command. `moxi comms service install` runs the daemon as a systemd user unit,
  and its first start provisions the directory and the operator identity.
- Claude Code sessions through Moxi turns: `moxi comms claude` (also
  `moxi-comms-claude`) launches a named session with an adapter process of its own,
  which binds the name, hands each digest to turns at a turn boundary, settles it from
  the turn's outcome, and holds the session's Stops for reply enforcement. comms writes
  no Claude hook or settings file; its launch context (the context block, the roster and
  its deltas) reaches the session through comms' listener, registered with turns.
- Experimental adapters for Codex (`moxi-comms-codex`) and OpenCode
  (`moxi-comms-opencode`), each launched from a roster in comms' config file.
- Postures: every new send says what it wants back with `--posture none|optional|once|open`.
  A reply takes its posture from what it answers. `open` starts a thread with limits
  (`[threads] reply_cap`, `--cap N` or `--no-cap`). The Stop hold reminds a session of
  every verified `[reply-once]` ask it owes and of the operator's mail.
- Attribution and the custody journal: the record says who sent each message, and a
  send's identity is its session's live claim, read through the claim socket its
  adapter serves. The operator's own terminal (`MOXI_COMMS_OPERATOR`) is the one lane
  outside every session.
- The cold-cache hold (experimental): a message to an agent whose prompt cache is cold
  is posted and held for that agent's next session start, /clear, compaction or turn,
  from any sender and on any adapter. Cache reads come from the optional cache module
  (`moxi install comms --with cache`); without it every agent reads as having no cache
  and gets its mail live, unless `[cache] required` makes the daemon refuse to start.
- `moxi comms send --check` runs every check a send makes and posts nothing.
- One message holds at most 16,000 characters, routing line included; comms does not
  split a message.
- One config file, `~/.config/moxi/comms/config.toml`, declared in the package and read
  through `moxi config`. A key comms does not declare is refused.
- A library for sending, `moxi_comms.api` (interface 1), which `moxi comms send` and
  `reply` render, and `moxi_comms.adapter` for adapters built outside comms. Adapter
  kinds are declared through the entry-point group `moxi.comms.kinds`.
- Linux only. Python 3.11 or later.

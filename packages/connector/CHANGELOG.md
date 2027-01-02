# Changelog

## Unreleased

- The server's `status`, which `moxi connector status` and the doctor ask for, reads the
  providers' `status()` and the instruction targets in threads, off the loop that answers
  the chats, so a slow read no longer holds every tool call. The read waits 1.5 s for all
  providers together; one that takes longer gives a `warn` row `<module> status` that
  says its rows weren't read, its name is in the answer's new `unread` list, and its call
  isn't started again while it runs. Asks that come while a read runs share its answer.
- The Connector page is shown in the UI shell, among the setup pages after Services. It
  can close the door and never opens it: `Shut off` in the Door's row opens one confirm
  listing what will run, then reports each step as it ends, a failed step with the
  command that works in that state; `Revoke` on a live sign-in's row, and `Check again` on
  the opened Door's Checked line, each with its outcome. Each press is one job; a refusal
  shows the verb that does the same at the terminal, and a press whose end can't be read
  says it may have been done. `shut` and `signed-in/<id>` open the confirms; no address
  presses anything. No act is drawn on the phone. The opened Door and Refused link the
  security notes, which gain a section on the page.
- The Connector page draws Today, Refused and Offers, closed and opened, with the earlier
  days of the first two. Today counts the day's calls by sign-in and how many failed, and
  gives each call what it did and how it ended; a send that was cut or hung up on reads
  as one that may have gone out. Refused counts what the door turned away by kind, with
  wrong codes by client, an earlier day's burns, calls from sign-ins that had ended and
  return addresses refused. Offers lists the served tools by module and, with comms
  installed, the names of the connector's own its sign-ins send under. The page is still
  not shown in the UI shell.
- The Refused read lists the day's burns that dropped codes. The Door names what was
  dropped and offers a replacement command for one labelled code with a matching mint
  record, keeping its identity. The call log digest reopens older day files when their
  listed size or modification time changes.
- The page server's `GET /api/door` gives `last_check`, the newest `moxi connector check`
  of the address set, and the faults that come from it and from the call log: a call
  without a sign-in that the check found let in (`unsigned`), a check that failed
  (`check`), the edge Moxi can't see behind for Cloudflare and a typed address (`edge`),
  and a burn of the sign-in codes today, with who typed the wrong codes and whether
  anyone got in (`burned`). With the switch off it opens no day file.
- The page server answers `GET /api/refused?day=`: what the door turned away that day,
  each request once and none of `moxi connector check`'s: calls with no sign-in the file
  knows, sign-ins that failed, registrations turned away and requests slowed; calls from
  sign-ins that are over; the busiest minute; wrong codes by client; and the return
  addresses registrations were refused for.
- The page server answers `GET /api/calls?day=`: the day's tool calls under a sign-in,
  newest first, each with its sign-in, tool and title, how long it took, how it ended
  (`ok`, `refused`, `failed`, `cut` or `hung-up`) and, for a send, whether it went out
  (`yes`, `no` or `maybe`); and the kept days before it that hold a call. A call with a
  `tool-error` row is one failed call. It reads the call log through a digest that reads
  each day file once, then only what was appended, and holds no file open.
- The `code-burned` row of the call log lists the labels of the live codes the burn
  dropped (`dropped`, null for a code without a label, an empty list when none was
  live), and `moxi connector log` shows them.
- Each failing or warning doctor row of the connector opens with a plain sentence and
  gives its remedy as words and, where one command runs as it stands, that command, which
  `Copy` takes alone; the detail keeps what the check saw, and no row's name, state or
  order changed. A process or health row that gets no status says what the control socket
  did: nothing listened, no answer came in time, something else answered, or the socket
  couldn't be used. The address row while the switch is off says that a public address
  forwards to a port nothing of the user's holds, and its remedy says what removing it
  stops. The address row while on tells a `public_url` that doesn't read and a tunnel
  entry that gives no address from no address at all; the edge row's words follow the
  last check; the grants row's follow stale sign-ins, stale keys or both. The providers
  row gives one fault its own words and several faults words true of all. A row a
  provider gives through its status names that module and points to its own checks
  (`moxi doctor MODULE`), and the rows the connector raises over a provider's
  declarations and its own `startup` row say what is refused and what to do. The record
  a door that can't listen leaves says why for each reason it gives.
- `moxi connector check`, and `code` and `key` when they can't reach the process, give the
  fix the doctor's process row gives for the same silence of the control socket, from one
  place: `moxi connector enable` when nothing listens; the restart's words and
  `moxi doctor connector` when no answer came in time or the socket couldn't be used; the
  restart's words alone when something else answered.
- The announcement gives the Modules page its short line, `an MCP server for the Claude
  apps`, and the server's title, purpose and what stops without it (`ANNOUNCES` 6). The
  unit files and their digest are unchanged.
- `moxi connector enable` starts a server that is down. After it sets the switch it asks
  the server for up to 5 s; then it reads the server's unit once. One that isn't running
  is started again once; one that runs, or whose state can't be read, is still starting:
  `enable` says so on stderr and asks until 30 s have passed before it starts it again as
  hung. It asks once more right before a restart, asks a restarted server for up to 30 s,
  and `The connector's server was started again.` comes first.
  One that still doesn't answer ends `enable` in exit 1 with what the restart said and
  `moxi doctor connector`. A server that answers is never restarted. The doctor and
  `check`, `code` and `key` now name `moxi connector enable` as the fix of a server that
  doesn't answer, in place of `moxi install connector`, which left an unchanged unit as
  it was.
- The page server's acts, not yet shown on any page: `POST /api/revoke` revokes one
  sign-in or key, `POST /api/check` runs the check `moxi connector check` runs,
  `POST /api/shut-off` revokes every sign-in and key, turns the switch off and takes
  down tunnel's public address, and `GET /api/status` says how a press's job stands,
  each step with its code. An act from a page server whose environment places the
  connector's folders where your terminal doesn't is refused, with nothing written.
  `moxi connector disable` takes the same two steps as Shut off and prints what it did
  before.

- The page server serves the Connector page built from `web/`. It draws the page frame,
  the Door with its status, last call, last check, fault notices and turn-on steps, and
  Signed in with live and ended sign-ins and Add a sign-in. The Door opens to show its
  details. The page is available from the page server before it appears in the UI shell.
- The connector's Door shares the doctor's status rules, including unfamiliar status
  levels. A failed place check gives a fixed message.
- The page server answers `GET /api/door`: the switch, whether the server answers on its
  control socket (asked whatever the switch says), the address set and the one served,
  tunnel's record, the tools, and the door's faults, among them sign-ins made under an
  old address, a sign-ins file it can't read and a sign-in revoked for a reused token.
  When this server places the connector's folders where your terminal doesn't, it
  answers only ui's line saying so.
- `moxi connector grants --json` gives each grant `revoked`, when it was revoked, and
  `revoked_by`, by what. The page server answers `GET /api/signins`: every sign-in and
  key, live and ended, with its app, identity and facilitate switch. It reads the
  grants file strictly, so a file it can't read is said to be unreadable, never empty.
- A `ui` extra brings ui's page-server base, which serves the connector's local reads
  (`moxi_connector.uipage`). The browser UI shell shows no page of the connector.
- The call log says more about a call that was refused. A tool call whose answer was a
  refusal has the answer's code as `refusal` on its row, for every tool. A call whose
  token was refused, though its sign-in or key is still in the grants file, has
  `refused_grant` and `refused_why` (`revoked`, `ended`, `stale` or `expired`) on its
  row, and such rows are counted under a class of their own, `mcp-401-<why>`. The row of
  `moxi connector check` holds `unsigned_status`, the HTTP status its call without a
  sign-in got, and `check --json` gives each step's `status`. `moxi connector status
  --json` gives each served tool its `title`.

## 0.1.3 (2026-12-24)

- The README's table of `startup` sections names memory's `Recent sessions`.
- The security doc says Cowork sessions and sessions uploaded with `moxi sessions upload`
  are served like every session.
- A registered app's client keeps only the fields the connector or the MCP library reads
  again: its name, callbacks, sign-in method, grant and response types, scope, and when
  its secret expires. Each text is at most 2,048 characters, a client names at most 8
  callbacks, and its record is at most 8 KiB; past that the registration is refused with
  `invalid_redirect_uri` or `invalid_client_metadata`. The answer to the app is unchanged.
  The grants file is written as one line without indentation, and at its next write a
  client that never held a grant is trimmed the same way, or dropped when it doesn't fit.
  A client that has held a grant is left as it is, so no app has to sign in again.
- A stop of the connector whose config file can't be read (a missing quote, an unknown
  key, a wrong type, a file it may not open) keeps every sign-in and key, and logs why in
  one line. Before, it took the switch as off and revoked them all. A stop with the switch
  read as off still revokes, and `moxi connector disable` still revokes first.
- `startup`'s `session` description, the README and `docs/security.md` say that where
  sessions' copying of cloud sessions is on, Moxi also copies the chat's session
  transcript to the user's machine, and the transcript of the chat before it, and that a
  steered chat that passes another session's id gets that session copied too.
- The setting `facilitate.reminder` puts words of your own in place of the facilitate
  reminder, one text for every sign-in: at most 800 characters after the scrub, read at
  each reply, so a change needs no restart. Each reply carries it twice, so 800
  characters cost 1,600. Empty gives the shipped words, which are unchanged; a longer
  value is refused by `moxi config set`, and one written by hand gives the shipped words
  and a `warn` on the `facilitate` row of `moxi connector status`. The row shows a
  reminder of your own as a second part, and the `facilitate` tool's description no
  longer says what the reminder's words are.
- Facilitate mode belongs to a sign-in's label: a new sign-in with the label, app,
  identity and kind of one that was on starts on, also after a revoke. The switch file
  keeps the labels that are on, and a file from before is brought over at the first
  start. `moxi connector code` refuses a code with no label while a switch could be lost
  that way, and a label that differs only in case from one that is on (exit 3), and says
  after the code what its label brings; `key` does the same for keys.
- The README and `docs/security.md` say that where comms lists several names, the Moxi
  identifier also picks the comms name a chat reads and sends as, and that this is a
  selector, not an authorization boundary.
- Provider interface 11 hands a chat's session id to a provider that declares `identity`
  by the calling grant. A grant that names an identity goes to
  `on_chat_session_as(session, identity)` when the provider declares one, and otherwise to
  `on_identified_session` or else `on_chat_session`. A grant that names none goes to
  `on_identified_session(identifier, session)` when declared, and otherwise to
  `on_chat_session_as(session, None)` or else `on_chat_session`. A provider that does not
  declare `identity`, and one that declares it but not `on_chat_session_as`, is handed the
  id as before. `on_chat_session_as` may answer False, which counts as not taken.
- `startup` says what Moxi knows of the session id it was given: that the chat can be woken,
  that the id was refused before, that the `claude` command that would wake it can't be
  found or started, or that the id is saved and not tested yet. It sends nothing to the
  chat to find out. When a module takes ids but didn't say in time that it has this
  one, `startup` says it can't tell whether the id was saved and asks for one more call;
  before, it said that no module took it. The call log's `session` gains `no-answer` for
  that, and the row gains `session_word`.
- Provider interface 10 adds `SESSION_WORDS`: a provider that takes the chat's session id
  may answer `works`, `refused-before`, `no-command` or `not-tested`. Older providers work
  unchanged.
- Provider interface 9 lets a module declare one bounded reply line under a fixed key.
  Every tool answer can carry the line without waiting more than 0.2 seconds for all
  providers together; a late, failed or invalid provider never replaces the answer.
  Answers given at the same time under one identity share one call, and a call past its
  wait is not started again until it ends. Listed output schemas admit exactly the
  declared keys.
- The call log records the bounded, cleaned names of request headers and top-level
  `_meta` fields of signed-in requests once per new set, never their values, so an
  operator can see whether an app names the chat making a call. Names that hold a session
  id or a token are counted and left out.

## 0.1.2 (2026-12-18)

- The test environment installs every module connector's tests reach (the cache, the
  secrets engines, and the notes, projects, rounds, launcher and usage providers), so a
  scoped run matches CI.
- Chat apps other than Claude. The callbacks the connector allows are now one list per
  app, `callbacks.claude`, `callbacks.chatgpt`, `callbacks.gemini` and `callbacks.grok`,
  plus `redirect_uris` for any other app, whose default is now empty and whose doc says
  so. An entry is an exact `https://` URL or a prefix entry ending in `/*`; `moxi config
  set` refuses loopback, custom-scheme and any other entry. Every listed app's callbacks
  ship allowed, and an install that upgrades takes the same lists as a new one, one that
  had narrowed `redirect_uris` included: entries you set in `redirect_uris` stay, and
  Claude's two callbacks are back in `callbacks.claude` if you had dropped them. Empty an
  app's list to refuse it (`moxi config set connector callbacks.gemini '[]'`).
- A registration keeps the callbacks the lists allow, in the order sent, and drops the
  rest; it is refused only when it keeps none. The `register` log row gains `kept` and
  `dropped` (up to 8, cleaned and cut), and a refused registration writes one too.
- The sign-in page names the app whose list allowed the return address, and the grant
  records it as `app`.
- `scopes_supported` is `["mcp", "offline_access"]`, and a refresh may name either
  scope, as ChatGPT asks.
- A grant signed in through `callbacks.gemini` keeps one refresh token for its life, as
  Google asks: no rotation, no grace window, no reuse revoke. Every other grant rotates as
  before. Every `refresh` log row gains `rotated`.
- A grant can name an identity. `moxi connector code --identity NAME` sets it, and the
  code's output says what the sign-in will act as; a sign-in whose code names none acts
  as its app's own identity (`chatgpt-app`, `gemini-app`, `grok-app`, `other-app`), and a
  sign-in through `callbacks.claude` acts as the default identity, as before. The mint
  refuses `--identity` when no installed module acts as identities.
- `moxi connector key [--label NAME] --identity NAME` mints a bearer key (`moxi_ck_...`)
  for an app that sends a header instead of signing in, behind the same gate as a code.
  It is printed once, kept as a hash, bound to the address and to its identity, lasts
  `refresh_days` past its last use, and is revoked by `revoke`, `revoke --all` and
  `disable`. A stale key's status and doctor line asks for a new key. The call log gains
  a `key-minted` row.
- `moxi connector grants` and `status` show each grant's kind, app and identity, and
  their `--json` adds the three fields.
- Provider interface 8 adds a grant's identity: `Ctx.grant_identity`,
  `Provider.identity` (`"caller"` or `"none"`), `Provider.on_identities`,
  `Provider.check_identity`, `Provider.on_chat_session_as` and `Section.read_as`. A
  provider that leaves `identity` unset is served only to a sign-in that names no
  identity; for a key or a grant that names one its tools are left out, a call answers
  `identity-unsupported`, and a status row names it. Interfaces 1 to 7 are unchanged.
  A key, and a grant that names an identity, keep their token hashes under `tokens`, so
  an older connector answers them 401 and `invalid_grant` and never serves them.
- Text that was true of any app no longer names Claude: the address-change line, the
  doctor's edge row, the port warning, help and descriptions.
- A connector stop now drains calls before it closes the listener: calls in flight get
  5 seconds to finish, then each remaining tool is cut and gets 5 seconds to end before
  its caller receives a `restarting` answer anyway. Calls arriving during the drain are
  refused before their tool runs. Provider interface 7 adds `Ctx.tracks()` and
  `Ctx.did(text, key=None)`, so a cut answer names work already done and only a call with
  no effect is told to retry. On Windows, its announcement schema 5 daemon declares the
  new `moxi-connector-stop` console script as `stop_command`; the core runs it before Task
  Scheduler's hard stop. Linux and macOS enter the drain through their existing signal
  stop paths.

- On macOS the server takes the socket launchd holds for it, which it refused before as
  not listening: it reads a passed socket through the core's `moxi.units.is_listener`.
  Where Python has no `SO_ACCEPTCONN`, a passed socket is no longer taken as listening
  unread.
- Facilitate mode: the connector serves a tool of its own, `facilitate`, that the user
  turns on and off by asking the app. While a sign-in's switch is on, every tool reply
  under it carries a fixed reminder to pass the agents' and the user's words on as they
  are, in the text and as the structured value's `facilitate`, a key the connector now
  reserves. Listed output schemas admit that key, the call log marks reminded answers,
  and `moxi connector status` names the sign-ins that are on.

- Provider interface 6 lets a `startup` section of any kind be keyed on the call's
  identifier, and adds `Provider.on_identified_session(identifier, session)`, which
  `startup` calls in place of `on_chat_session` with the checked identifier and the
  chat's session id. A keyed read joins only a read of the same module, kind and
  identifier; only `last-handoff` goes in the Handoff block. `on_identified_session`
  answering False counts as not taken, not as failed. Providers built for interfaces 1
  to 5 work unchanged.

- Provider interface 5 adds `filekit`, the one copy of the path rules, the safe read,
  the walk and the word search the chat's file tools use: notes' tools and projects' new
  `list_files`, `read_file` and `search_files`. A provider passes it secrets'
  `chat_redact` and `is_secret_path`; it resolves every path strictly, decides inside a
  root by identity, judges a path on its spelling below every root that holds it, refuses
  on Windows the spellings Windows reads as another file or a stream, never walks into a
  junction, and checks the walk's deadline at every entry. The security doc names the
  three new tools, what they reach and what they don't.

- Interface 4 adds the shared Moxi identifier contract and keyed startup sections.
  Identifiers are strict lowercase selectors; a keyed `last-handoff` read receives only
  the validated identifier from the current call.
- Optional layered startup instructions use a global file and one identifier-specific
  file, are disabled by default, and ship with no body. Exact stable reads require each
  body to pass credentials, broad-secret and personal-data scanning unchanged. The
  optional connector `secrets` extra installs `moxi-secrets[personal-data]` for those
  scans.
- `moxi connector instructions propose` validates and stages one global or identifier
  target. `instructions accept` names the pending SHA-256 version and runs through the
  connector control socket behind every installed mint gate before replacing that one
  active file.
- `startup` now requires an identifier. It returns complete global and available
  identifier instructions with explicit authority and precedence, then the exact keyed
  handoff and existing informational context. A missing identifier returns no startup
  content; a missing specific file is an explicit partial result. Store and enablement
  changes take effect without a restart.
- A missing global instructions file is no global layer, not a refusal: `startup` leaves
  it out with a one-line warning and the identifier's own file still returns; with both
  files missing the Instructions block is one line saying none are configured, then the
  handoff and context as before. An empty or otherwise invalid global file still refuses.
- Status prints one app-neutral setup line and instruction versions and counts without
  bodies or absolute paths. The README gives the separate `Moxi identifier: IDENTIFIER`
  declaration and treats Handoff and Start-up context as information.
- The provider interface's `questions` section counts gain `misfiled`: where a section
  counts waits, how many are marked as agents' own work.
- Interface 3, `moxi_connector.provider`: interface 2 plus `Provider.on_chat_session`,
  `Provider.note` and `NOTE_MAX_CHARS`. `on_chat_session`, a plain function of one `str`,
  takes the calling chat's own session id from `startup`; the connector calls it in a
  thread of its own beside the section reads and waits at most 1 second, never past the
  sections' deadline, and one that raises or runs longer is logged and counted, never
  shown and never failing `startup`. `note` is one line of fixed text of at most 160
  characters that `startup` shows above its sections; a longer one, or one with a line
  break, is refused at load with a `warn` row, as is an `on_chat_session` that can't be
  called. Interfaces 1 and 2 are unchanged, so every existing pin still holds.
- Alongside its identifier, `startup` takes optional `session`: the chat's Claude Code
  session id or the claude.ai/code link of its session, at most 200 characters. The connector takes a link's
  prefix and query off, accepts only `session_` or `cse_` followed by 16 to 64 letters and
  digits, stores nothing, and hands an accepted id to every provider that takes one. Its
  text gains one line when the id is refused, and one when no provider took it in time,
  saying agents' mail can't start a turn in that chat; an id a provider took gains no
  line. A call with no input works as before. It stays marked read-only and idempotent.
- `startup` shows the providers' notes on the lines after its source line, before the
  sections: one per module in module-name order, at most three, counted in the 2,400
  characters and never dropped. No section moves.
- `startup`'s call log row gains `session` (`recorded`, `refused`, `not-taken`, or
  `absent` for a call with none),
  `notes` (how many it showed) and `session_failed` (the `on_chat_session` calls that
  raised or ran past their wait). Never the id.
- `startup`'s description asks a chat to pass its session id if it can see it; the
  app-neutral instruction line still asks for one `startup` call and nothing more.
- The README's "Using it from an assistant app" says what the session id is for and what
  happens to it, and "Writing a provider" gives interface 3's two fields.
  `docs/security.md` says, under "Writes, and what they set off", that `startup` records
  one thing, the calling chat's own address, and what a steered chat can do with it; and,
  under "Text that reaches a later session unasked", that a ring puts agents' mail into
  the chat as a user turn it may not show, which a handoff filed in that turn, asked or
  not, carries to later starts; each with its bounds.


- The times the connector shows follow the core's time settings (`time.zone`,
  `time.clock`) through `moxi.times`: `status`'s last call and `log`'s rows to the
  second, a code's "until" as a time of day to the second, `grants`' made and used, the
  doctor's last check, and the `startup` tool's source line, which drops "UTC". The call
  log, `--json` and `startup`'s `as_of` keep their UTC stamps. The connector requires
  `moxi>=0.1.12`.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- Every refused tool answer carries its code as `refusal` and its sentence as `message`
  in the structured value. The connector widens each listed output schema so the
  provider's success value or that refusal shape validates.
- `moxi_connector.testing.check_answer` checks that a provider's success value validates,
  fresh JSON copies render to the answer text plainly and under settings and wall-clock
  contexts, prose-only successes carry no structured value, and refusals carry the code
  and sentence.
- Interface 2, `moxi_connector.provider`: interface 1 plus `Section`, `Reading`,
  `Provider.section` and `SECTION_KINDS`. A provider may declare one section of the
  connector's own tool `startup`: a kind and a fixed title, known when it loads, and a
  read that returns a `Reading` (lines already redacted, counts, `ok` or `off` with a
  why). The interface's doc holds the order of kinds and the shape of the `questions`
  kind. Interface 1 is unchanged, so every existing pin still holds.
- `startup`, the connector's own tool, served while a started provider declares a
  section: a short picture of the user's work for a new chat, with no input. It reads
  every section at once, one read of a section at a time joined by every call, waits at
  most 1.5 seconds, shows a section not read in time or that failed as one line, puts
  the sections in a fixed order, cuts the text to 2,400 characters, and opens with a line
  saying it is information, not instructions. It runs under a `Limit` of its own; its
  name wins over a provider's tool of the same name; `tools.withheld` can withhold it.
  It answers in text alone, with no output schema and no structured value, so clients
  show its text. Its call log rows carry `provider` `connector` and counts only.
- The order of section kinds puts `last-handoff`, notes' last handoff, first, since a new
  session picks up from it, and it is never the section dropped for length; then
  `questions`, `mail`, `work` and `usage`.
- `moxi connector status` prints the app-neutral instruction line under the URL while
  `startup` is served, and has a `startup` row; a refused section and a provider tool
  `startup` left out each get a `warn` row. The control socket's `status` lists the
  sections. The line (`MEMORY_LINE`) has a new session call `startup` once before its
  first reply, and nothing more.
- The README's "Using it from an assistant app" gives the line and the sections, says that
  the app files a handoff with notes' `handoff` only when you ask, that it asks before
  each call unless you set `handoff` to always allow, and that handoffs filed without an
  ask belong in the app's own instructions, in your words, and says how chat handoffs
  relate to the launcher's seat handoffs. `docs/security.md` says what `startup` reaches,
  and names every write a chat can make through `handoff`, asked or not, and every way
  text reaches a later session unasked, each with its bounds: handoffs and the prompt
  before them, the hourly bound a loop can fill, their commit and push with the notes,
  the call-log rows, the last handoff at every start, the other sections, agents' chat
  recall and a pushed handoff.
- The docstrings name the owner neutrally, never "he" or "his".
- `moxi_connector.provider.Limit`, opt-in per provider: at most two calls at once, a third
  waiting up to 5 seconds before it refuses `busy`, each call's work in a thread and
  refused `timeout` 20 seconds after it began, a thread that outlives its call holding its
  place until it ends.
- `docs/security.md`, "What crosses the door", covers the read tools memory, sessions and
  notes give: what each reaches, what is redacted and with which sets, what isn't,
  hostile text and the advice to keep "always allow" off for tools that send or share,
  memory's stored cuts, chat history in the cloud, and what one sign-in now reaches. It
  also says that `read_session` cuts local paths to their last segment, that the read
  tools frame their answers with a source line only, unlike comms' indented envelope,
  and that about 2 in 100 random base64 secrets holding `/` or `+` pass by chance.
- `tools.withheld` lists tools the door serves to no grant: they are left out of
  `tools/list`, a call to one answers as an unknown tool, and `moxi connector status` and
  the doctor's providers row name each one. Read at the connector's start.
- Every tool answer, refusals included, leaves the door with control and format
  characters removed from its text and from every string of its structured value: C0
  controls but newline and tab, DEL, C1 and Unicode format characters (bidi controls,
  zero-width characters, tag characters, the byte order mark). The provider interface's
  doc says a provider that redacts hands over text its last redaction saw in final form:
  it redacts the raw text, removes those characters, then redacts again.
- Every setting carries page fields, which `moxi config connector show --json` prints
  and the settings page draws: a plain label, a line where the label can't carry it,
  and the unit of a sign-in's life. The connector needs moxi 0.1.9 or later.
- `enabled` is marked `terminal`, naming `moxi connector enable` and `disable`: the
  settings page shows it as a word with that command beside it, and its routes refuse to
  write it.

## 0.1.0 (2026-11-08)

- `moxi connector on` and `off` are now `moxi connector enable` and `disable`, with no
  alias.

The first public release.

- An MCP server for the Claude apps' custom connectors: a loopback listener behind its
  `enabled` switch, an OAuth sign-in that needs a one-time code minted at your own
  terminal, grants that last `refresh_days` after their last refresh, and a call log.
- `moxi connector on`, `off`, `status`, `code`, `grants`, `revoke`, `check` and `log`.
- Interface 1, `moxi_connector.provider`: the entry-point group
  `moxi.connector.providers` through which other modules give it tools, standard library
  only.
- The public address comes from the tunnel module (the `tunnel` extra) or from
  `public_url`.
- `docs/security.md` says who can sign in, what the mint gate stops and what it doesn't,
  and what crosses the door.
- Linux only.
- Requires moxi 0.1.6 or later.
- The README covers installing with comms, writing a provider, and says that Claude
  reaching only port 443 is an observation. Its links work on PyPI.

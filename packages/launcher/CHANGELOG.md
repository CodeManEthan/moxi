# Changelog

## Unreleased

- A preset a run queue lane names, and the names the queue starts through it, are on no list
  of Home, the launch box or All agents, unless the preset says `listed = true`; `listed =
  false` leaves out one no lane names. Each launch's row records `queued`, kept by a
  relaunch, a resume and a fork, and read from the wall-clock bound on an older row. Run
  again and From last launch never offer a launch the queue made; Launches keeps them.
  `/api/presets` sends `listed` on every preset, the side sheet has a `Listed` line, the
  queue block names each lane's setup with Edit, and setting or removing a lane prints the
  presets that left the lists or came back (`unlisted` and `listed_again` with `--json`).
- Every row a preset can set says, in `asks_less`, which of its values let something
  run, reach or through that you would otherwise be asked about or refused; `[]` means
  judged and harmless, and a row or a value nobody judged reads as any value, so the
  launcher's tests fail while a shipped row has none, and a value the row's own check
  refuses reads as any value too. `settings` is judged by its keys as the launch judges
  them, with `apiKeyHelper`, `env` and `permissions.additionalDirectories` marked
  besides, and settings that lose a deny or ask rule, a sandbox or a mode your defaults'
  settings hold are marked; Codex `config`, OpenCode `permission` (as the launch reads
  each entry) and passed-on words by the entry; a tool limit by what it lists; the
  folder (`cwd`, `project`) when it differs from the one the launch takes anyway and
  either the tool has settings of its own in it or nobody can tell; and some rows
  against your `[defaults]`, such as a `disallowed_tools` that drops an entry they block
  or a `headless_exit` that drops its `after=` bound. `moxi launcher catalog` prints
  them after `can do harm, asks less:`, in words, every `danger` value among them;
  `--json` and Home's catalog answer gain `asks_less`. A launch and a preset are
  accepted or refused as before.
- Home opens Options automatically only when the side panels leave room beside the box.
  The agent card reports a failed form read for the selected preset, shows Pi's thinking
  level, and links bare comms names to live sessions from the roster. Its Model row opens
  the model menu in front of Options, and its other rows clear the search to show their
  groups. `Use no preset` clears the identity supplied by the pick and keeps a typed one.

- A pick of an agent in the menu of Home's place button shows its card on top of Options:
  whether it runs, its model, permissions, tools and skills as the launch takes them, a
  project preset's names, what its preset sets off your usual and the helpers it starts,
  with `Edit` and `Use no preset`; from 1100 px the pick opens Options beside the column.
  `From last launch` moves from the line above the box into Options, under the card, and
  the Options word counts its values (`Options · 3 from last launch`), in the warning
  colour when one can do harm. The presets file's own faults stand on top of Options, and
  the word stands while a preset is applied even when the launch form can't be read.

- The tick's pull queues the build of a stage rounds places in the cloud as one command
  job, the command rounds names, carrying the build step, and no agent's job. A placing
  that goes back here, or a mark taken off, takes the waiting command out; one that runs
  is left alone. Its end is any build job's: 0 is handed in and its check follows, 75 is
  queued again, any other exit is a failed build told to its notify name. Where the
  command printed that its project's cloud takes no more builds, that line is told to the
  notify name as printed, a `done` end included.

- `moxi launcher catalog` prints under each row the values it takes, or `for example:`
  where they are only suggestions, its shipped default, `yours:` from your `[defaults]`,
  `values here:` with the command that lists this computer's values (`project`,
  `account` and `slot` have one), and `can do harm:`; each group ends with the count of
  rows a preset can set here. `moxi launcher catalog presets` lists the keys each kind
  of preset takes beside the rows, with the case each applies in; a limit's `plan` lists
  the harnesses usage's check takes, asked of usage, or says why it can't. `--json`
  gains each row's `label`, `group`, `danger`, `items`, `since` and `look_up`, and,
  without a harness, the preset keys under `presets`; every field it gave before stays.
- A child preset's `status`, `status_label` and `status_tags` are child keys like the
  rest, each with a check of its own, so Home's child form offers them; their refusals
  keep their words. Home's catalog answer also names a child's
  tables and its `slot` as a list (`table_fields`, `list_forms`).
- Held requests also accept "looks good to me", "sounds good to me" and
  "yes, no worries at all" as clear yeses.

- A held launch, a change of the allow list and a module's request take any clear yes:
  "yes, no problem", "sure, go ahead", "I agree", and the other words and phrases the
  README lists. Phrases that hold a no word and mean none ("no problem", "no worries",
  "why not") are taken out before a reply is read, and one alone is asked again rather
  than read as a no; opening words such as "um" or "well" are passed over. The words that
  put off or drop ("postpone", "skip", "forget", "leave", "put off" and the rest, in all
  their forms) say wait for every yes: "yes, skip it" is asked again. Where the eight
  yes words alone would have read no answer (a yes opened by a new word, or one a
  harmless phrase was taken out of), every word has to be on a short list of known ones,
  so a yes with a condition or a time in it ("sure, if the tests pass", "launch it
  tomorrow", "yes, I don't mind if it slips") is asked again. A door's reply, a chat's
  quoted words, a `--said` quote and a yes typed in the session are all read the same
  way; the eight yes words of before read as they did, but for the words that put off
  or drop.
- A reply that isn't counted is now told to the agent that asked as well:
  `moxi launcher allow --request ID` says why in its `change-held` refusal, and the
  queue's read tells the asker through comms. The answer to the reply no longer closes
  the request's comms thread, and a request goes out with no reply cap, so a later
  reply still counts.

- A launch into a slot, a relaunch, a resume and a fork included, takes the desktop's
  names (`XDG_CURRENT_DESKTOP`, `XDG_SESSION_DESKTOP`, `DESKTOP_SESSION`,
  `KDE_FULL_SESSION`, `KDE_SESSION_VERSION`, `GNOME_DESKTOP_SESSION_ID`,
  `DBUS_SESSION_BUS_ADDRESS`) from the user manager as they are at that moment, over the
  slots' server's and the launch row's, so a program started in a slot finds the
  desktop's key store. `DISPLAY`, `WAYLAND_DISPLAY` and `XAUTHORITY` never come in that
  way. Without systemd, on macOS and Windows, or when the manager doesn't answer within
  2 s, the launch is as before; where the manager shows a screen but no desktop's names,
  the launch warns.
- `Save template` in the title's editor on Home saves the template as typed. Pressed
  before the page had read the last edit, it saved the template before that edit, closed
  the popup and left the old name in the title; it now waits, disabled, until that read
  answers.
- A headless run's waiter, and a queued slot run's, no longer loses the run's end when
  another process holds the launch log's lock just then: it tries the write again for up
  to ten minutes, keeping the time the run ended, and the run reads as running meanwhile,
  so a finished job is no longer taken for lost and run again. This holds for a plain
  end, an end at the wall clock or past the stop, and a harness that couldn't be started.
  Past that bound the waiter says in the run log, in one line, what it couldn't write,
  and exits 75; a busy log when it then settles its job leaves the settling to the next
  tick.
- Codex launches on Windows run under turns' Codex host, as on Linux and macOS, a headless
  launch without an identity included, beside a turns that gives `codex_host_refusal`.
  Where turns gives a reason its host can't start (on Windows: no Unix sockets, a socket
  path too long for Codex, or a Codex older than 0.172.0), a Codex launch with a comms
  identity, any Codex resume or fork, and a Codex launch in a terminal or slot with turns'
  `codex` extra installed are refused (`not-yet`, exit 3) before anything starts, with
  turns' reason; a headless launch without an identity is `codex exec`, with the reason in
  its warning, and a window without the extra opens plain Codex. Beside an older turns,
  a headless launch stays `codex exec` where Python has no Unix sockets, as before.
  `keep_warm` and `recycle_on_expiry` are still refused where Python has no Unix sockets.
- A launch in a project goes without the start text of each package the project leaves
  out, and `start_text_off = []` on the launch or its preset no longer brings one back: a
  launch's own list only adds to the project's. A resume, a relaunch, a queued run and a
  child read the project's list as it is then. `moxi launcher preview` names what comes
  from the project, the page's start count shows such a text with no switch, and
  `launcher` in a project's list is passed over with one line in the preview.
- `moxi launcher previous [--json]` reads the session this one replaced from the launch
  log. It gives the id just before a recorded `/clear` or `/resume`, or the last recorded
  id of the launch that a relaunch replaced. If the order is unknown, it returns no id
  with reason `order-unknown`. A launch already running at install answers
  `order-unknown` until its id has changed twice. A missed ready during an endpoint
  overlap can leave the next event's predecessor one step out of date.
- The check job the tick queues after a build waits on this machine while another whole
  check holds a place of rounds' check lock, so two checks the queue started never run
  side by side here; checks you queue or run yourself start as before.
- The tick no longer drops the check that follows a build while another whole check of
  that stage runs or waits: in the machine's check line, on a lane, in a cloud session,
  driving the build, or as a job of the queue that carries the check step or runs
  `moxi rounds check ROUND B<n>`. The reading waits, says why in a `check-held` event,
  and is read again each minute; once that check ends with no result (cut, given up,
  unfinished, its job ended or removed) the check is queued then.
- The doctor's catalog warning now says only that there's nothing to do when a flag
  the catalog lists is gone or takes another value shape, and mentions an unknown
  flag only when the harness has one.
- The doctor now explains every launcher problem in a plain sentence, with the remedy
  in words and a command you can copy when it can be run on its own. The Modules page
  shows the launcher's short line, and each of its four timers has a name and says
  what it is for.
- A windowed Codex launch gives its saved seat instructions in the new thread's start
  context after `/clear`.
- Turns' Codex host uses launch instructions in place of the Codex config's
  `developer_instructions` when it starts, resumes or forks a thread.
- Under turns' Codex host, a Codex seat's instructions now travel as the thread's
  developer instructions instead of in its start context, so they are no longer cut
  there. This holds for every Codex seat, with or without a comms name; one with a
  comms name needs a comms whose Codex wrapper takes `--instructions-file`, and is as
  before with an older one. The start context keeps the identity block and the launch
  lines. The instructions are read at launch, relaunch and resume, no longer at every
  start and clear. `presets check` no longer warns such a seat at 4,500 characters.
  With `lead_fleet` on, a Codex seat gets fleet's whole text the same way.
- Home's place menu uses singular labels such as `1 more project` when one row remains.
- Where a launch from Home's box works is a button in the box, after the harness and
  model chip, naming the place and the agent on it, as `planner in kestrel`. Its menu is
  one list under headings in place of the four tabs: Agents, Projects, Topics, Inbox and
  Neither, each cut with a row that shows the rest, and one search over all of them. An
  agent picked puts on what All agents' Start would, a seat or a project preset with its
  place, each preset under a name its own row; a running agent has `Open`, also to a
  session the launcher did not start where comms names it. Pick an agent known only from
  the launch log to open the card for its newest launch that can run again. The arrow
  keys, Enter, Shift+Enter and Esc work it with no mouse. The line above the box keeps
  `From last launch` and the preset lists.
- `moxi launcher show` and the page's session state line show when handoff before
  expiry is on and when its prompt went. The `session.clock` doctor row counts live
  launches with the setting on whose sessions the cache watcher doesn't cover.
- A self relaunch the person hurried by typing `/relaunch` in Claude Code no longer waits
  for them to be away from the terminal: while turns gives the session the person's ask,
  neither a client's use of the pane nor their recent turn holds it, at the wait or at
  the exit dialog. An open turn, subagents at work, a draft in the prompt box and copy
  mode still hold it. `relaunch --status` says when a run is asked for by the person, and
  `relaunch --self --dry-run` with no `--handoff` says whether the session can relaunch
  itself and whether a run is open. The handoff skill tells the agent what to do when the
  person typed `/relaunch`.
- A queued run's usage record carries its build: the round and stage from the job's
  round step or the line rounds writes at the top of a brief, and the run's part in it.
  `queue add --counts-for ROUND:STAGE` names the build of a job nothing else ties.
  A job removed while running ends its run's usage record, so its tokens are counted.
  The launcher's read of a stage's jobs gives each job's agent run ids and the round and
  stage of a job tied by its brief's line alone (interface 19). With an older usage the
  runs are recorded as before, with no build.
- On Home's Launches rows, screen readers announce the launch's name and time on
  both Resume and Run again. For an earlier day, they announce the date as well.
- An ended launch you may run again has Run again after Resume on its row in Home's
  Launches list. It opens Home's box on that launch, which shows what will run and runs
  it on one press of its button. Each row of `/api/launches`, and of the `launches`
  topic, gains `again`.
- When you add a project on Home, the launch box shows it at once, with its lead filled
  in as the agent's name: press the button to start the lead. A seat or a project preset
  applied before comes off, and a name you typed there gives way to the lead; with no
  lead it stays. What you typed in the box stays.
- With `handoff_before_expiry` on, an eligible Claude Code session gets one prompt to
  write its handoff before the cache expires. New work makes the session eligible
  again. The setting ships off.
- Long folder names wrap in Home's launch prompt so they fit on a phone.
- All agents on Home starts, edits or runs again what each row names. A name several
  presets start has a line for each preset with its own Start and Edit, a name only a
  project preset starts goes through that preset under its own name, and a name only
  the launch log knows has Run again on its newest launch that can run again
  (`/api/agents` gains `again`). Edit opens the side sheet itself. Helpers get Copy,
  Edit and New helper, and All agents gets New project preset. `All agents` always
  stands and opens with no agent and when the agents couldn't be read. The acts are
  links to Home's box addresses, so they need the moxi-ui released with this.
- Add the off-by-default `tracker_access` launch setting and carry the launch marks
  into Codex tool shells, including under readable include-only policies.

- A self relaunch of a session on old Moxi code waits 3 minutes past a person's turn,
  where it waited 10. The same 3 minutes holds it after a client's use of the session,
  at the exit dialog too. A longer `relaunch.person_s` still wins, the normal 2 minutes
  is as before, and so is the hour such a session waits for quiet.
- Grok's shell commands use their own folder trust when they start another Grok.
  If Moxi can't safely merge your shell exclusions for the launch, it says why.
- A project on Home's launch line whose filled comms name is a seat's starts that agent
  from its seat: picked, opened on as the project used last, or reached by `Start a
  session` on its page. The seat shows on `Seat preset`, `No seat preset` takes it off,
  and a seat you picked yourself stays. The lead settings offer no longer tells you to
  start the lead by its name under Agents.
- Local launches with `writing_skill` ask agents to read the applicable rules before
  saving new drafts, committing, or writing to code sites with `gh` or `glab`.
- When you add a project with a lead or change its lead, Projects offers to save the
  lead's context warning and self-restart settings in its seat. A terminal launch
  that types the lead's name with `--identity` points you to `--seat`.
- With `lead_fleet` on, Claude Code, Pi, hosted OpenCode, and ACP carry the whole
  fleet lead text with the seat's own instructions. The launcher warns if it has
  no way to deliver the text.
- Forks made by hand take the context warning and self-relaunch settings from
  `[defaults]`. Home's Run again carries forward the options you left out and
  reconsiders defaults the earlier launch couldn't use.
- A `recycle_at_limit = relaunch` in `[defaults]` is left out of a launch whose session
  can't relaunch itself, with one line, and the launch goes on. A queue run and a child
  session leave it out and say nothing, in a slot too. A relaunch typed or set by a
  preset is refused or warned as before. `presets check` gives no error for a preset
  that leaves the row alone. Where slots don't run, `moxi config set` takes the value
  with a warning. A `stop_at` from `[defaults]` is left out in the same launches, and a
  queue run or a child session says nothing about that either.
- A relaunched session gets its waiting handoff pointer again after a clear or resume.
- A watch pass reads each keep-warm session at the time of that read, so a request made
  while the pass runs is not a future stamp. An unread cache is recorded on the first
  pass and told to the launch's directors and the operator on the next pass that still
  can't read it, once per spell.
- Recognize systemd-oomd records stamped up to five seconds after a launch ends.
- Recognize a launch's own memory kill when the journal records it just after the launch ends.
- `moxi doctor launcher` suggests a session memory limit and explains how it affects
  the queue when the memory gate is on.
- Show which launches and queue jobs ended at a memory limit, and list up to three
  recent processes killed at a launch's own limit.
- The `moxi-handoff` skill tells agents to register background programs with Moxi
  services if they should keep running after a relaunch.
- Start text and the start count show only the seat's own waiting handoff.
- Approved agents can load a writing skill at startup with `writing_skill` in a preset
  or `--writing-skill` on a local launch. Launches and previews report delivery limits
  and drafts folders without a matching page.
- Grok windows started without a comms name run outside Grok's shared leader so
  turns' guard hook can run.
- Grok launches in a terminal, slot or headless trust a new folder for one run.
  Moxi leaves saved untrusted folders and unreadable trust records to Grok.
- The launcher can warn a comms receiver when memory runs short or a session keeps growing.
  The timer ships off. `moxi launcher memory` shows its last saved reading and shortage update.
- Home's right side shows Ended today and live updates for launches, queued jobs
  and ended sessions.

- Installing the launcher with slots records the three startup screen choices at their
  current values. Change them in Settings or with `moxi config set`.
- In Home's Pinned list, session names have their own line and wrap as needed.
  The harness, time, state and Resume sit below, and facts keep their words whole.

- Home's project preset and place menus fit the launch box beside Options. On phones,
  Launches gives the name the space reserved for the pin on wider screens.

- Recent sessions ranks launches across history before filling its ten unpinned rows.
  Older pins refresh as sessions end, and both lists follow running activity and Comms
  asks, show harness-typed names, and use the tool boxes' going-cold state.

- Home's left side lists your recent launched sessions under Pinned: the launcher's new
  `recent-sessions` component shows ten, by newest activity, each with its name, last
  activity time, harness, folder and state, and `Resume` once ended. `Show all launches`
  adds every other launch's session. The new `session-pin` component is the `session`
  pin kind: a pinned session shows in Pinned and stays there, greyed, once it ends. Home's
  Launches rows and the Recent rows carry the pin control.
- `GET /api/sessions` and `moxi launcher sessions --json` give each entry's `name` and
  `title`, and the route gives `last_at`, read from the transcript for the entries it
  returns alone. The route takes `actor` and `with_session` to keep one actor's launches
  and those known by a session id.
- The launcher sends queue and allow-list notices after releasing the queue lock,
  with a 35-second deadline. The watch, including its dry run, has a 45-second deadline.
- Home's launch box keeps focus on the control you're using when the box appears.
- Home's box addresses escape names and ids in the path, so a copied address opens on a fresh load.
- Home's preset addresses and Run again wait for another press if the launch changes.
  Run again shows its model on the card.
- Home's box opens on more addresses: `/m/ui/box/seat/<seat preset>` and
  `/m/ui/box/preset/<project preset>` (or `<project preset>:<name>`, which fills the comms
  name) put that preset and its place on; `/m/ui/box/again/<request id>` shows what an
  earlier launch would run now and runs that request again at the press;
  `/m/ui/box/edit-seat/<preset>`, `/m/ui/box/edit-preset/<preset>`,
  `/m/ui/box/edit-helper/<helper>`, `/m/ui/box/new/project-preset`, `/m/ui/box/new/helper`
  and `/m/ui/box/new/helper/<helper>` open a side sheet. An address sends nothing before
  the press, and one that can't be followed says why in the box and applies nothing.
  `/m/ui/box/name/<name>` of a project of kind `agent` that is no seat's now puts the line
  on that project. Nothing links to the new addresses yet. They need the moxi-ui released
  with this launcher, whose shell shows them as Home.
- New agent shows each package's estimated start cost, switches for start texts and a
  total that updates when you use them. Your own instruction files have a separate
  estimate. Saving the agent keeps your switch choices even while the count runs. A
  saved agent's side sheet shows the same part under its Preset group, in place of the
  Start texts left out row, and follows the tool set there. Options and a child
  preset's sheet keep that row.
- The doctor's scratch scan starts alongside the harness help checks. When it
  misses its deadline, the other rows still come and the scratch row asks you to retry.

- `moxi doctor`'s launcher rows come in a few seconds with thousands of scratch folders
  too: the harnesses' `--help` commands run side by side, and the scratch row, like
  `moxi launcher scratch list`, reads the mount table once. The rows say the same.
- The page's start count reads older launch logs without migrating them and keeps an id
  only after the figures are ready. Both start routes log unexpected failures by type.
- The launcher's page server adds `GET /api/start-texts`, the start texts a launch's
  switches can take away and what `[defaults]` leaves out, asking no package, and
  `POST /api/start-count`, turns' start count of a launch not saved yet, a folder of its
  own that isn't there yet among them, kept under an id that counts it again with other
  names off without asking the packages. `POST /api/new-agent` takes `start_text_off`
  for the seat preset. A preset may hold `start_text_off = []`, which says that nothing
  is off over `[defaults]`' list. The preset sheet no longer fails to save, rename or
  remove a preset that holds an empty list (it sent `""` for it, refused with 400), and
  emptying `start_text_off` where `[defaults]` gives a list writes it empty.
- Launches that can't use comms accept and ignore `comms_tools` from presets,
  `[defaults]`, `--comms-tools` and `--no-comms-tools`.
- A launch row `comms_tools` (`--comms-tools` or `--no-comms-tools` for one launch, a
  seat, a project preset or `[defaults]`; off by default) gives the agent comms' message
  tools even where its shell can send: the launcher passes comms' wrapper `--comms-tools`
  after the steering flags where the wrapper takes it (`COMMS_TOOLS_WRAPPERS`). Off, comms
  decides as before. A resume, a relaunch and a fork keep it; one of a launch recorded
  before the row was there takes what its preset or `[defaults]` says now. Beside a comms without that
  name it passes nothing; a tool in its own terminal takes no comms tools, with a warning
  where the launch, its seat or its project preset set the row.
- Launcher records the unit that started a session during its run. The desk's
  `/api/run-sessions` read gives those launches for the last seven days.
- The launcher's `session-titles` component gives Home saved titles by session claim
  so rows such as Waiting on you can use them ahead of typed and launch names.
- Home's launcher rows keep their own launch names when the running list and the name
  facts update at different times after a resume.
- Home recognises recorded launch names that look like folder and clock text, and pauses
  queued name reads and retries while the page is hidden.
- The launcher's new `launch-names` component gives Home the name of each running launch by
  its session: its comms identity, else its launch name without its date and time. Home
  ranks saved session titles first, names typed in the harness second, and launch names third.
- Home's Agents row puts the pinned agents first, in the order they were pinned, then the
  rest as before; the pins are ui's (kind `agent`, the name as key and label), heard on
  `ui.pins` with no request of their own. All agents has `<moxi-ui-pin>` beside each
  agent's name, and New agent's `Pin it to Home`, ticked as it opens, pins the agent it
  saves. A pinned name past the names one read gives is read once more with a wider
  `limit`, no wider than the route takes, one such read at a time.
- Launcher passes the lead to comms in one argument so names starting with a hyphen
  reach the wrapper. The queue's `LaunchRequest.notify` field is keyword-only, preserving
  the existing positional arguments.
- A launch row `steered_by` (`anyone`, `director` or `nobody`; `--steered-by` for one
  launch, a seat, a project preset or `[defaults]`) says whose messages may go into the
  agent's running turn, and each launch with a comms name finds its lead (the agent in
  whose session it was asked, as comms proves it, or a queued run's notified name; none
  from Home or another machine), records it under `lead` in its values, and passes comms'
  wrapper `--steered-by` and `--lead` (`--lead=` for none) where the wrapper takes them
  (`STEERED_BY_WRAPPERS`). A resume or a relaunch keeps both; a fork keeps neither. Beside
  an older comms, `anyone` and `nobody` are refused and `director` warns.
- The start estimate counts a placed handoff skill even if the launch log is broken
  when no start-list text reaches the launch. If the estimate needs the log, a
  versioned log missing a required table makes the launcher's share unknown.
- `moxi launcher preview` prints what a launch's agent would read at its start: turns'
  count (interface 18) of every installed package's start preview, one row each, the
  total at 3 characters a token on Claude Code and 4 on other tools, the start text's
  room, what is off for this launch or every agent, and the person's own instruction files
  apart from the total. `--json` adds `start_cost` and `start_cost_problem`. The launcher
  answers for its own share in the group `moxi.turns.start_previews` (`start_preview`): its seat text, a
  Codex or ACP session's start lines, the handoff lines read from the launch log opened
  read-only, its helpers' instructions and lines, and its `moxi-handoff` skill.
  `api.start_count` asks for the count; `api.preview`, `run`, the page and a relaunch
  never count. The start context block that showed turns' plan for `parent_instructions`
  is gone, and so is `Composition.start_kept`; the warnings and `start_plan` stay.
- A queued job whose rounds line or round step names the role `judge` is counted among
  those that never commit: it ends `done` with no commit and no notice, and a commit it
  made is told "where none is expected".
- Reading what runs costs what runs, not what ever ran: `api.running`, the live launches
  (`live.live`, read by names, park, recycle, keep-warm, watch, doctor and the page),
  `running_identities` and the orphaned-children sweep read a few columns of each launch
  that may run, the system's pids once (a process is asked about only when its pid is
  listed), and then the whole rows of the launches they give alone, in one read
  transaction. One rebuild of the page server's feed reads the live launches once for the
  `sessions` and `running` topics. `queue list` reads the jobs not ended and the last ten
  ended ones alone. What each gives is unchanged.
- On Home, a launch's row stays where it is first shown while the agents, projects and tool
  boxes above it fill in: the Agents row reports to Home only once its first read is
  answered, and the address of a launch brings it into view when Home shows the section.
- Home's tool boxes and Agents row draw a session whose fact marks its words `yours`
  (turns' `waiting on you` for a session that asks you something) as they draw words under
  `@<name>`: the amber diamond, heavy in the box, and ranked with them, after New and
  before waiting and going cold. The Agents row keeps its order.
- A launch or a fork whose caller gives `stamps` refuses `MOXI_COMMS_OPERATOR`, the
  operator's own stamp in comms: comms now lists it so that every launch removes it, and
  no session may hold it.
- A handoff can say what its session was about, in one line under its title: `About this
  session: <a sentence>`. With turns and sessions (interface 22), the launcher reads it
  when the turn that wrote the handoff ends, and sessions keeps it as that session's
  description. The `moxi-handoff` skill asks for the line. A handoff without one changes
  nothing, and no agent is told of a missing line or a fault. The README names the
  sessions that give none ("Handoffs").
- An opened project on the Projects page now includes an `Agents here` row from
  launcher's `project-facts` component: each agent that works in that project with its
  state from All agents (at most six lines, with `<n> more` past six), read once from
  `/api/agents` when a project opens, and a link to `/m/ui/#agents?project=<key>` (`All
  agents`, or `Older ones are in All agents` when `/api/agents` left older log-only names
  out; with none in the answer, `no agents work here` with no link when `more` is 0, or
  `no running or saved agents here` with the `All agents` link when `more` is above 0).
  Home's All agents view takes `#agents?project=<key>` to filter to one project (showing
  an empty list for an unknown project).
- A long name in All agents' rows wraps, breaking inside a word where it must, so it no
  longer runs out of the view on a phone; a tile in the Agents row keeps its one line, cut
  with an ellipsis.
- `moxi_launcher.api.saved_asking(harness, cwd, env)` (interface 18) reads what Claude
  Code, Codex, Grok, Muse and OpenCode have saved about asking and their sandbox, in the
  administrator's, the person's and, with a `cwd`, that project's files, and gives each
  value, the weightiest first, each permission rule (Codex's command rules and OpenCode's
  agents' own among them) and each file it couldn't read, as a
  `SavedReading` of `SavedValue` and `SavedRule`. It judges nothing. `moxi doctor`'s
  `asking.<harness>` rows read through it, and the Claude Code row counts a
  `permissions.defaultMode` in the managed settings before the user's and names the
  managed file.
- Home's launch box refreshes the title when the page becomes visible again.
- Home's launch box shows the session's title as its first line, the name a press now
  gives, read with Options closed and again each minute for a template with a date or a
  time. A press on it opens the template's editor there, under a `This launch` field. A
  name typed for a launch now counts for that launch alone: once it starts, or its command
  is copied, the box has the template's name again. The box's height is now a minimum.
  Beside the harness and model, a `Permissions` chip says whether the agent asks before
  acting and a `Tools` chip which tools it may use (Claude Code and Pi), each with a menu
  that sets them. The Options panel's group summaries wrap where they were cut.
- Session titles accept one-line emoji sequences. `moxi launcher log --json` includes
  `title` on each launch, with `null` when no title is set.
- A running session can be given a title on its line in Home's tool boxes: `Rename` opens a
  field, Enter keeps the title and Escape leaves it. The title names the session on its
  line, on the phone's Sessions row and in Launches, for every tool, and carries over to a
  resume or a relaunch. `POST /api/title` keeps it, and `/api/running` and
  `/api/launches` carry `title`. The launch log gains a `title` column; an older launcher
  refuses the newer log as it refuses any newer one.
- More names nothing called are gone from the Python modules:
  `catalog.PASSTHROUGH_CLASSES` and `native_windows`, `store.set_run_job` and
  `entries_log`, and `fork_base_for` of a rotation entry, whose `fork_bases_for` gives
  every table for a work.
- Names nothing called are gone from the Python modules: `children.check_child_keys`,
  `children.codex_hook_bounds` and the `hook_bounds` parameter of `children.check_child`
  and `check_child_problems`, `queue_store.last_once` and `BASE_STATES`, and
  `jobcap.is_check`. A child on Codex is refused as before.
- `start_text_off` (`--start-text-off NAME`, once for each) names the start texts an agent
  goes without, each as turns' start list writes it. The module or program still does its
  work at the start; only its text stays out. It is empty by default, works in presets and
  on every harness, and refuses `launcher`. `moxi launcher preview` prints what is off, and
  a launch warns of what it can't leave out: with a turns or a comms too old for it, or a
  name nothing answers to. It needs the moxi-turns released with it.
- The launcher's `work` section of the connector's `startup` needs a connector with
  provider interface 8, which the released connector 0.1.2 is the first to offer. Beside
  an older one, a connector installed from the repository before mid-December, the section
  is gone from the chat app and `moxi connector status` shows a failed `launcher` row. Such
  a connector may give its version as 0.1.2 too. The cure is to install connector 0.1.2 or
  later from its release.
- New agent on Home's Agents row offers `Its own folder`, picked while projects' agents
  folder is set and can be used: one press makes a folder with the agent's name in the
  agents folder, a project of kind `agent` at it and the seat preset that starts there,
  and leaves none of the three when one fails (`GET /api/agents-dir`,
  `POST /api/new-agent`). While the agents folder can't be used the form says why, with
  `Open Settings`. Needs the moxi-projects released with it (interface 4).
- A queue run's start gives its git reads 20 seconds in all, its `--pre-merge` apart, and
  starts as before when git gives no answer; a slow `git status` can cost it the count of
  uncommitted paths and a build job's progress, but not its branch and HEAD. A run with no
  starting HEAD asks git nothing at its settle. A tick in which git ran out of time
  settles no other ended run and picks no job (after a start, starts no other agent job):
  the next tick does. A git that can't be started takes no time and holds back nothing,
  nor does a job whose settle failed in the tick before. The tender is told once when a
  folder whose branch git didn't read at a run's end is on another branch at the next
  start. A message about a run whose commits git didn't list says what wasn't checked, and
  `queue show` names those runs (`commits_not_known` in its data).
- A queue run whose progress git gave no answer about counts nothing: it adds nothing to
  the hand-off loop, which steps over it and names the three hand-offs it counted, and a
  build or fix job's context end spends nothing of `queue.context_handoffs`. The third
  such run in a row that would go on by its hand-off or its context stop fails the job
  `git-unread`, told why git was silent and the row's hand-offs.
- A queue run's settle reads git through one reader (branch, commits, trees, uncommitted
  paths; one second try, 40 seconds of git's own time in all). What git gives no answer
  for is not known: the run records it as `git_unread`, a job whose branch git didn't
  read settles by its hand-off, no commit count is told from commits git didn't list, and
  a build job's `progress` is null for a tree git didn't give, one it was ended in the
  middle of included: a second try at a work tree works on a new index, not on the one a
  killed git left locked. Reading a work tree no longer rewrites its submodules' indexes.
  A branch git read as another one is still off-branch, and a folder git can't read fails
  with git's own words.
- The launcher's git calls (the trust root and the shared git folder, a fork base's
  folder, a fork base's ref, the preview's tree, `queue add --pre-merge`'s check, the
  tick's reads and its pre-merge) run git through the core's call: stdin closed, UTF-8,
  git's own variables from the caller's shell dropped, a time limit on every call.
  `queue add --pre-merge` in a folder git gives no answer about is refused
  `pre-merge-git-unread`, with why, and a stub hand-off says why it has no HEAD line.
- In a narrow box on Home's desk, the line above it and its buttons go on to a second row
  instead of running out at the right.
- Home's desk is the new page: the launcher's new `tools` component (`home_as: "tools"`)
  turns ui's desk layout on. It draws a box per tool with its plan meters and notes, a line
  per running or starting session (time, name, context against the launch's own limit,
  work and state, `New` for one launched from Home in this browser) and the queued jobs
  only that tool can run, then one line of the other queued jobs; it reports the queue's
  counts and a count per tool to Home's count line. The Sessions row (`running`) is the
  phone's alone: on the desk it reads and reports nothing, and its `needs-drawn` attribute
  is gone. The Launches list is the desk's last section (`home_as: "log"`, no `open`
  attribute): it shows the newest launches that ended, `, the newest that ended` after
  today's count, `Past sessions` with sessions installed, `Resume` on the closed line, and
  `No launch has ended yet.` while only running ones exist. An agent's tile takes the words
  Home's facts give under `@<name>` first, with the amber diamond. The launch box keeps a
  top margin over 720 px so its line of places clears the count line. `/api/running` and
  its topic carry each launch's `round_step` and `warn_at`, and `installed_harnesses`.
  It needs the moxi-ui released with it, which reads 12 figures from a report.

## 0.1.6 (2026-12-24)

- One job that faults no longer stops the run queue: the tick keeps the fault on that job,
  under the name of the part of the work it was raised in, and goes on with the rest. The
  README names the parts ("A fault in a tick"). A job whose holds can't be read is passed
  over. A store that can't be used ends the pass, and a launch it stops leaves its job
  `launching` where it ended `failed`; the store's refusals of one request end or hold that
  job as before.
- A job that faults three ticks in a row at a part another job finished is put aside: held
  with reason `put aside: <words>`, and its notify name gets one notice with the error and
  `moxi launcher queue release ID`. A launching or running job keeps its state and is told
  once. The count is the job's `faults` settings key, which `queue show` prints, `queue
  release` clears and a `queue add --again` copy leaves behind. The held-job reminder says
  "put aside" for such a job, with the release command. A tick in which the job only
  waited doesn't end its count.
- A fault that isn't one job's own (no other job finished that part, another job faulted
  there too or is put aside for it, or the step belongs to no job) fails the tick instead,
  so at most one job is put aside or told for a part at a time. The tick's other steps still
  run; with the rotation unreadable, command jobs still start. A failed tick prints `this
  tick failed at <step>: <words>`, with the ids of three jobs at most, and
  `queue-tick.json` reads `raised` with `step`, `words`, `launched`, `launched_in_row`,
  `since` and `failed_passes`, the ticks in a row that failed. **Such a tick now exits 0
  while `watch.queue_stop` is on, since the watch tells it, where it exited non-zero;**
  with it off it exits 1. A tick that can't run its pass at all still ends non-zero.
- A continued queue run whose launch is past a size limit (the launch log's cap or the
  system's command line) no longer fails its job. It is launched once more with the
  last run's hand-off given by its path, one line that says to read the file first
  (`handoff_by_path` on the run); still past a limit, the job is held with both sizes in
  its reason, to be shortened and released. A first run whose brief alone is too long
  fails as before, and a launch within the limits is unchanged.
- A check job that ends `done` with no commit is no longer told "ended done with 0
  commits, where one is expected": a check never commits, so it is told only when it
  made one or more, now worded "where none is expected". A job is a check when its
  brief's rounds fixed line has role check or, with no fixed line, when its round step's
  role is check or checker. Build, fix and merge jobs, and jobs with no role, are told
  as before.
- A build job's run that leaves work uncommitted now makes progress: the queue reads its
  folder's work tree by content at the run's launch and end (`start_work_tree`,
  `end_work_tree`), untracked files included and ignored ones not, through a second
  index outside the folder, and a run makes progress when its HEAD's tree or its work
  tree is none the job's runs started on or left. Such a run no longer spends
  `queue.context_handoffs` or counts toward the `hand-off-loop`; one that leaves the
  work tree as an earlier run left it still does. A run launched before this reads by
  its HEAD's tree alone.
- On Home's Agents row, a name several seat presets share is one row that names each
  (`seats` in `GET /api/agents`), and the search and New agent know each. A row that is no
  seat and whose folder is gone offers no act and says where its settings come from, and
  Start on a name that is no seat's says it opens the box with the name only. Home's box on
  `box/name/<name>` opens a seat that sets no `identity` by its preset name, with the name
  as its comms name. A negative `limit` counts as 0.
- Home's desk has an Agents row, the `agents` component: running agents first, then the
  last started, as many as fit, then `All N agents` and `New agent`. All agents opens in
  place (`#agents`) with search and filters, and a name that a seat and a project preset
  both hold shows once, saying where its settings come from. New agent saves a seat preset
  under the name. `GET /api/agents` is the list, joined by name from seat presets, project
  presets, the launch log and agent projects, writing nothing; the README gives its shape.
- A new setting, `watch.queue_stop` (on as shipped), alone decides whether the watch tells
  of a queue stop; `watch.enabled` now turns on only the cold-lead check. **Whoever has
  `watch.enabled` off, as shipped, now hears of a queue stop: `moxi config set launcher
  watch.queue_stop false` ends that.** The watch also reads a stop from the tick's stamp,
  `watch.queue_failed_runs` failed passes in a row, and its words name the step and the
  error; when the failed ticks still launched jobs it says the ticks fail at one step and
  the rest goes on. With no queue owner and no `watch.queue_stop_to`, a stop goes to the
  notify names of the jobs that wait or hold a lane, each once, and its end to the same
  names. `--json` adds `queue_checked` and `leads_checked`.
- `moxi doctor launcher`'s `queue` row warns from the first failed tick (how many in a
  row, since when, the step and its words), where it read `ok`, and with nobody named to
  hear of a stop it names `policy.queue_owner` and `watch.queue_stop_to`. It no longer
  names `watch.enabled`. A new `queue.put-aside` row lists the jobs put aside with
  `moxi launcher queue release ID`.
- A Grok launch on `--target acp` that a person starts, from the launcher page or a
  `moxi launcher run`, `preview` or `resume` typed in their own terminal, takes
  `[defaults] permission_mode` as its mode, as Grok's other targets do: `auto` and
  `bypassPermissions` go to turns' ACP host with no `--off-posture`, the row records
  `mode_from_defaults: true`, and the launch says so in one line. Where the launcher can't
  tell a person started it, the saved mode is left out with a line that says so. A resume
  or relaunch of a marked row asks again about whoever makes it. A saved
  `bypassPermissions` skips the check of the files that set a mode and gives the host
  `--off-posture`. `moxi launcher show` prints an ACP launch's recorded mode and mark.
  `LaunchRequest` takes `from_cli`, and `ReplayRequest` and `resume.resume` take
  `from_cli` and `from_page`.
- **The launch log moves to schema version 17.** Once this launcher has opened it, an older
  launcher refuses it: update every launcher that shares it.
- **A flag passed on to a harness that Moxi doesn't know is refused** unless the launch adds
  `--off-posture`, and then the launch prints and records it. A launch passes no prompt on
  to the harness either, so a bare word is refused: `--brief` or `--brief-file` carries the
  prompt. Moxi can't tell who typed a passed-on word, and a brief always reaches the agent
  as text. For a command you typed, the refusal prints it again with the text moved to
  `--brief` where that is unambiguous. The same rule holds for words after `--` and for
  `extra_flags` in a preset, in `[defaults]` and on Home, and passed-on words don't count as
  the brief a `--posture go` launch needs. A resume or relaunch of an earlier launch leaves
  out the words it can't pass on, with a warning.
- A Claude launch's settings are judged key by key, in a file as in inline JSON, given in the
  `settings` row or passed on as `--settings`. A key that sets what a permission row sets is
  refused, and a key Moxi can't judge, such as `hooks` or `sandbox`, needs `--off-posture`.
  The launch reads the file once, from its own
  folder, and gives Claude what it read, so a later change to the file changes nothing for
  that launch. Settings that can't be read are refused, with what to fix. `presets check`,
  saving a preset, a rotation entry and `queue add` judge a file they can read, and say
  when it will be judged at the launch.
- Codex's `profile` row and Muse's `approval_judge` row are posture rows: setting one off its
  default needs `--off-posture`, unless it is your own `[defaults]` value. A preset that sets
  one is checked the same way.
- Two new extras: `moxi install launcher --with cloud` for the `Cloud` choice on Home's box,
  and `--with memory` for launches on a memory snapshot.
- `--target acp` now takes a `model`, for every harness with an `acp` mode: typed, from a
  preset, or from `[defaults]`, which used to refuse every such launch. The host sets it
  on the open session and reads it back before any prompt; a name the harness doesn't list
  or doesn't take fails the launch with the names it offers, and the reason ends "type
  --model, or --leave-out model". `moxi doctor` doesn't expect the host's `--model` in
  `opencode acp --help`.
- On Windows, a queued command given as a bare name needs that program on `PATH`; give one in
  the job's folder as `.\name`. A waiting job whose program isn't found is refused at its
  turn, and the refusal gives the name to write.
- The watch leaves a told queue stop open while the queue's run lines read `paused`,
  rather than telling that the queue runs again, and a pause record the queue's ticks
  can't read is named, with `moxi services resume launcher/queue` as the fix.
- Home's running rows of Grok Build, Muse Code and Antigravity sessions show the time and
  first line of the latest message, read through sessions' own finding and reading as
  for the other tools, where they showed when the session was launched. Without sessions
  nothing changes. An Antigravity row needs sessions' interface 15, which maps its
  prompts and answers; with an older sessions it still shows its launch time.
- On Windows, a launch from the page no longer fails with `FileNotFoundError` where the
  launcher's state folder is deep: its request file was written through two temp files
  with long names beside it, which passed the 260-character path limit first. The temp
  name is now `.<8 hex>.tmp`.
- On Windows, a Claude or Codex launch whose `claude` or `codex` is npm's `.cmd` shim
  runs what the shim runs: its `node` and script, or its `.exe`. Through `cmd.exe` a
  `codex exec` launch got only the first line of its brief, and lost its model, folder and
  `--sandbox` with the rest of the line, while it said exit 0; a window's opening prompt
  was cut the same way. The launch's record and `moxi launcher preview` show that command.
  Another `.cmd` or `.bat` Claude or Codex is refused (`batch-prompt`) when its command
  line would carry the first turn or a line break.
- A job carrying a round step hands its end to rounds before its notices are told. The
  write that ends it marks it `drive_owed` and holds that write's notices; each tick
  hands rounds every marked end through `drive_due` (interface 14), with no ends too,
  and after the pull releases each driven end, its run's end notice classed again by
  `next_line`. A put-back for a lock or an error counts a try, at most one a minute, and
  the tenth sends the notices to the lead with the reason; without rounds or
  `drive_due` they go to the lead at once. A marked job is never swept. **With rounds'
  drive switches off, a round job's notice now waits for the next tick, and its round
  gets a `drive.ended` record;** a job with no round step is told at once, as before.
- The tick's pull adds a command job for a round row with a `command` and no brief,
  matched by its tip too, in the step's worktree with the round's lead. While a job of
  the same round, stage and step is launching, running or continuing, it adds no second
  one. A waiting job with runs is removed only when the list holds another row for its
  round, stage and step, and a replaced job is removed before its replacement is added.
- The queue's stall notice says "all of LANE's run slots are busy" where it said "LANE:
  full", which read as a used-up account, and a wait for room that names a time adds
  that the queue starts the job by itself then. `queue list` still shows `full LANE`.
- Saving a preset in the side sheet puts the saved preset into the page's presets list
  at once. A sheet opened again before the presets are read again now saves, where it
  was refused as "has changed in the presets file" and stayed open.
- On Windows, the launch form's preview no longer hangs for a launch that opens a
  worktree and has a first turn, and the queue's listing no longer hangs when a rotation
  entry has a `fork_base` table. The page server started `git` sharing its own stdin,
  and there that `git` never came back. Every `git` the launcher starts now gets its
  stdin closed.
- Interface 17 adds `requeued` and `requeue_at` to each `stage_jobs` row: whether the
  job waits because the queue re-queued it, for any cause, a quota card included, and
  the earliest time it may run again (None where it has none). Both go once the job
  launches or ends.
- A queued job whose run fails for a reason not its work's fault (a quota card, a turn
  still rate-limited after its retries, an outage in the harness's own error line, a
  lost run, a round command's exit 75) goes back into the queue by itself, as the same
  job, with its place and the jobs waiting after it. It waits `queue.requeue_wait_s`
  (300 seconds, doubled at each later re-queue, at most an hour), and fails after
  `queue.requeue_max` re-queues (3), its notice saying how many. **This changes what a
  running queue does once installed:** such jobs that failed before now run again.
  `queue.requeue_max = 0` turns re-queueing off, quota cards included: such a job fails
  as before. Three changes hold with 0 too: an outage line in the harness's own error is
  taken as the turn's error; a round job's failure for a cause not its work's goes to the
  tender, or to a lead with rounds' line when that line needs a lead or the operator or
  names the failed job's own step; and a lost or quota-card end at `queue.marked_runs`
  or the fix job's session cap fails `marked-run-bound` or `session-cap`. `queue release
  JOB` starts a re-queued job at the next tick; `stage_jobs` rows carry `reason` and
  `requeues` (interface 16).
- A module's words may be 140,000 characters (`words_limit()`). Words longer than one
  message takes go out whole first, in up to ten numbered parts of 14,000 that take no
  reply, by whoever sends the question, then the question in a message of its own: what
  is asked, the words' first line, how many parts to read in order, and that a yes to it
  is to all of them. Such a request reads `untold` until its question went; the first
  part comms doesn't take leaves it `untold` naming that part, asking again sends the
  parts not yet taken (all of them to a door that changed) and then the question, one call
  at a time sends it, and a request ended, answered or out of time meanwhile gets no
  question. The log shows a request's first line and its length.
- Interface 15 adds `seat_handoff(key)`, the newest handoff file of a seat and when it
  was written, and `start_skipped(env)`, whether a session's start shows its seat no
  lines of its own (a headless launch, a fork, a session started inside a launch). Both
  read only.
- A module can ask the user with no agent behind the request (interface 14,
  `ask_approval(no_agent=True)`): the module's words go under the launcher's send-only name,
  marked as taking replies until the request ends, to the chat or the operator's lane, and a
  plain yes there is read as any door's. Nobody is told of its answer, and a yes typed to an
  agent counts only from when that agent's session was shown the request. An open request is
  now found by module and digest whoever asks: a second asker gets the same request, an
  `untold` one is sent then, and the reply mark comes off once the request is answered, used,
  ended or expired.
- A named Grok or Muse launch is taken on acp and, behind comms' terminal wrapper, in a
  terminal or a slot. Its own refusals there end `or start it with --target acp`, and a
  named headless launch's refusal names the terminal, slot and acp targets.
- A Grok or Muse launch with an identity in a terminal or a slot runs behind comms'
  terminal wrapper (`moxi comms terminal`), with its scope, directors, start posture and
  instructions, and both targets watch its bind as for Codex. It is refused before
  anything starts on a system not yet tried, for a Grok with a sandbox profile, for a Grok
  or Muse too old, and for a comms or turns without the terminal wrapper or host. An
  unnamed launch is composed as before. `moxi launcher catalog grok` and the launch form
  offer those rows on the terminal and slot targets, and the form's default for a row
  the launch's target doesn't take is left out rather than refused.
- Queue notices are classed by who they need: a lead, the queue's tender (comms'
  queue owner) or nothing. One that needs nothing is kept and sent to no one (a job held
  or removed by hand, a cut-off the job goes on from, a re-queue, and a `done` end of a
  job outside a round added without `--notify`); one for the tender goes to the queue
  owner alone; one for a lead goes to the notify name with the owner copied. A round job's
  `done` end carries rounds' `next_line` as its last line and needs a lead only where that
  says so. A job outside a round whose `--notify` was given (`notify_given`) hears of
  every end. `queue log` prints each notice's `needs`. Interface 13 adds
  `queue_notices(since, needs=None)`. `tick.OWNER_ALONE` is gone; an old `owner_alone`
  notice reads as one for the tender.
- `queue replace`'s refusal of `--level` and `--rank` names `moxi rounds mark ROUND B<n>
  --level LEVEL` (or `--rank N`) `--reason TEXT` for a build, in a rounds that offers it,
  and for a job tied to no build says to remove it and add it again with `--level`;
  `queue add --level` of a level that asks says the build is marked instead, which puts
  the operator's question.
- A project preset's launch on `--target acp` gets the preset's next free comms name for
  every harness with an `acp` mode, Antigravity, Grok, Muse and Copilot included, since
  comms' ACP wrapper binds it (`catalog.names_by`); the launch's own target decides, so
  the same preset in a terminal or a slot gets none. A preset that sets no target has a
  sequence when some target takes a name: `presets show` marks such names `(on acp only)`,
  and the launch page's button names none where the target's rows leave the identity
  out. A named launch on `acp` can be resumed: comms' ACP wrapper gets `--resume` and
  keeps the name, scope and directors; a comms whose wrapper doesn't hand it on is
  refused (upgrade moxi-comms). A fork on `acp` stays refused.
- A launch on `--target acp` with a comms name runs comms' ACP wrapper (`moxi comms acp`),
  for every harness with an `acp` mode: the launch waits for the bind before the session,
  and an exit 75 or 3 there ends the row unbound with no first turn. A comms without that
  wrapper, or one that doesn't hand on an option the launch needs, is refused before
  anything starts. Antigravity's, Grok's and Muse's `acp` modes link comms, so their
  launches there take a name, a scope, directors, a start posture and instructions, which
  their other targets still refuse, now saying to use `--target acp`. `moxi launcher
  catalog` names the targets a plain harness's row is carried on. A Home card of a launch
  that ran on `acp` runs it again there when the page's default refuses it, and the card
  says so; the launch form's comms switches that are on by default no longer refuse a
  launch on a target that doesn't take them.
- Interface 12: a module's request counts only a whole message of the person's, sent after
  the request, that says a plain yes. A reply on the operator's own lane needs comms'
  person mark; any other door's reply needs the person's quoted words, and the message
  sent there asks for them; `moxi launcher answer ID yes|no` needs the core's person test;
  and a quoted `--said` yes must find, in Claude Code's record, a message the person sent
  at or after the request (by sessions' `sent`) that says yes as a whole. A prompt never
  ends the reading back, so a yes is found whichever side of it an older waiting prompt
  stands. What isn't counted records nothing and exits 3 with why and where an answer
  still counts. New: `typed_yes()`, `Approval.replies` and `Approval.door`,
  `end_approval(module, request, why)`, `words_limit()`, and `use_approval` refuses a
  quoted yes whose message wasn't found. A launch's approval and a change of the allow
  list keep their rules.
- A Claude slot launch or relaunch gets past the question Claude Code 2.1.357 asks before it
  starts about the scratch folder the launcher passes with `--add-dir`: the launcher answers
  "Yes, add it", with no setting. It does so only while the screen names exactly that
  launch's own scratch folder. A folder you passed with `add_dir`, or a name that can't be
  read for sure, ends the launch at once as `screen-not-answered`, with nothing pressed.
- Every launch, resume, relaunch and queued run of every harness is stamped with this
  machine's safety limit on context, usage's `marks.safety_limit_percent`, as
  `MOXI_USAGE_SAFETY_AT=<n>%` (usage's interface 21), whatever its `warn_at`; nothing at
  0, with an older usage, or when the read fails, which is logged. The name is scrubbed
  from what a launch inherits. The watch tells whoever leads a launch whose newest
  session is at or past the limit plus 10, once per launch, session and rise
  (`context-safety`): a queued run's notify name alone, else the launch's directors, the
  policy's and `relaunch.fallback`, else the operator's comms copy without a ring, with
  `watch.enabled` on or off. Its kept tells are rechecked each pass, and a dry run says
  each tell it would make. The unknown-model tell and this one share one function, which
  takes the operator's line.
- Home's name template editor, opened before the session name has been read, opens on the
  template once the read answers, where it opened empty and stayed so.
- An Antigravity launch on the `acp` target writes its identity block, instructions and
  start posture into the host's instructions file, which turns sends in the session's
  `_meta`, and is no longer refused for bringing instructions or records its posture as
  not applied.
- Once its lock is let go, a watch pass hands the models it found with estimated marks to
  usage's `fetch_unknown_prices` (interface 22), which fetches the price table for them
  at most once a day per model with usage's `prices.fetch_unknown` on. A fetch that
  fetched, failed or was refused is one line of the pass's output; a dry run and an
  older usage fetch nothing.
- A sandboxed memory snapshot seat is also refused when a settings source's `env` sets
  `CLAUDE_CODE_SHELL_PREFIX`, and when memory's launch probe says it can't tell the
  seat's clone, quoting its sentence.
- `--memory-snapshot-sandboxed`, the `memory_snapshot_sandboxed` row (off by default):
  a Claude Code seat on a memory snapshot runs its shell calls in Claude Code's own
  sandbox on Linux and macOS, with memory's rules as its `sandbox` settings. Before the
  seat starts, the launch checks the version (2.1.323 or later), reads every settings
  source and refuses one that would widen the reach, and runs a headless probe turn whose
  line must show the canary refused and the run written; the seat starts with Claude
  Code's updates off.
- The watch tells a launch's directors, the policy's directors and `relaunch.fallback`
  (else the operator's comms copy, without a ring) once per launch and model when usage
  told the launch's newest session that its context marks are estimates for a model its
  price table lacks, with `watch.enabled` on or off. It reads usage's interface 18 under
  the launch's own environment, retries its kept tells each pass, and a dry run says each
  tell it would make. `keepwarm.unread_recipients` is the recipients helper's public name.
- A Grok launch in a terminal, a slot or headless asks turns whether its Grok hook is in
  place and warns, still starting, when no guard runs there or a guard that is on isn't
  named. The catalog's new `trust_env` key gives Grok `GROK_FOLDER_TRUST=0` in a slot
  launch alone, so it doesn't ask whether to trust the folder; the launch record and the
  preview's `folder trust:` line say so.
- A rotation entry's limit takes `min_usage_points_left` and `when_usage_points_unknown`
  (`presets set rotation NAME limit.min_usage_points_left=5`). An entry with the floor
  passes the job's work label to usage's room check, which decides it; the queue's room
  JSON carries usage's deciding `floor_window`.
- A queued run whose claimed rounds step has its result recorded is ended at the next
  tick and its job settles done; such a job is never launched again, after a wall-clock
  cut or any other end. One that ends without that result ends no-result (failed), and
  the jobs after it stay held.
- The run queue shares each lane's places between projects. A job counts as its round's
  project, else as the registered project of its folder (projects' `for_paths`), else as
  `(none)`; the pick takes the projects by turns, the fewest running first, a tie to the
  one that has waited longest, and a job passes a free place over (`share <entry>`,
  `share commands`) while another project with fewer jobs running there has a job
  waiting for it. Only a level that runs alone goes ahead of every project; the urgent
  mark, `queue first` and the other levels order the jobs inside their project. `queue
  list` shows the merged order and each waiting job's project (`project` in `--json`),
  and `queue show`, `queue first`, `replace` and `queue add`'s count of the jobs ahead
  follow it.
- A session launched to relaunch itself (`--recycle-at-limit relaunch`) is asked to
  restart once Moxi is updated while it runs: its launch carries a line turns gives the
  session when part of its code is old, unless `relaunch.after_update` is off. A self
  relaunch of such a session waits 10 minutes past a person's turn and up to an hour for
  quiet (`old-code`), and sends the session no note when it ends before the exit. Every
  self relaunch waits while an update is being written or compared (`code-unsettled`),
  and ends `job-old`, the session untouched, when its own job runs old code. `moxi
  doctor` warns about an old launched session not set to relaunch (`old-code.<session
  id>`). The handoff skill gives the update as a reason to recycle.
- `--memory-snapshot-session ID`, the `memory_snapshot_session` row (needs
  `memory_snapshot`; dropped by a fork): the seat's main session resumes a copy of session
  ID as the memory snapshot's cut list holds it, which sessions' `copy_cut_session`
  (interface 19) writes under a new id into the home the launch's account gives the harness,
  for the seat's folder in the run's clone. The row records the copy's id. The launch is refused, with nothing
  written, when the cut list holds no entry for ID, a file of it changed since the
  snapshot, the launcher can't resume a session in the seat's harness, or sessions doesn't
  publish the copy. With the row empty the launch is as before.
- A queued run whose launch selects no account (its harness has no row in the core
  accounts list, or its preset names a home no account holds) is now logged in usage's
  job log too, under the account whose source root its launch's own environment gives
  (usage's `observed_account`, interface 17). This only watches: the launch is what it
  would be without usage, and a usage fault is kept on the run as `usage_error`.
- Antigravity has an `acp` mode for turns' shared ACP host, which takes its model, effort,
  mode and extra folders. A launch that names no mode runs in `default`, where commands
  ask, and a replay keeps the mode it ran in. Its sandbox, skip-permissions and
  settings rows are refused there when chosen.
- Every launch and queued job now gets a scratch folder of its own under `<launcher cache
  dir>/scratch`, made last before its harness or command starts and named in
  `MOXI_LAUNCHER_SCRATCH`; Claude Code, Codex and Antigravity also get it as an added
  folder, and Codex keeps the variable through its shell policy. A folder that can't be
  made fails the launch with `no-scratch`, one already taken with `scratch-taken`. The
  folder takes its name only once its marker is written, and the sweep removes one a crash
  left half made. Codex's include-only policy warning, `moxi doctor` row and host
  `writable_roots` read the profile the launch names and a trusted project's own
  `.codex/config.toml`, and say a file they can't read.
- Interface 11 adds a module's request for one act of the user's: `ask_approval` sends
  the module's own words by the allow list's door (or answers `no-door`), `read_approval`
  gives its state and answer, `use_approval` uses a yes once for that module and digest
  within `allow.wait_hours`, and `free_approval` gives a use back. The request is a
  `declarations` row of kind `request`, read at the tick and answered at
  the terminal whether the allow list is on or off; an agent quotes a yes given in its
  session with `moxi launcher answer ID yes --said WORDS`.
- `warn_at` takes a whole percent of the context window from 1% to 90%, such as `30%`,
  wherever it takes a mark, as usage's interface 20 (`is_mark`) says: a launch that
  relaunches itself is told at that percent, stamped as written. A `warn_at` that names
  no mark is never silent: typed, from a preset or by `moxi launcher fork --warn-at` it
  is refused (`warn-mark`, exit 3), and `presets check`, a preset's save and a
  `[defaults]` write refuse it too; one already in `[defaults]` is left out of each
  launch with a warning, and a replay of a launch recorded with one comes back unset
  with a warning. A
  percent takes no `stop_at` (`stop-mark`).
- The button's menu on Home offers `Sessions page`, a launch on turns' ACP host (the
  `acp` target), while the form names a command for the harness there; the button, the
  preview and the lines on a running launch, a preset's seat and a resume address name it
  so. The box and `Options` draw the rows the catalog gives for the harness and the
  button's launch target, built again when it changes. `/api/catalog`'s fields carry
  `targets`, each launch target's `needs_absent`, `shown` and `note` where they differ,
  and `/api/form` lays the rows some target of the harness takes.
- The wake guard's judge raises `wake.CacheUnread`, where it passed the call, when a kill
  would end processes of another session whose cache can't be read (cache is installed and
  doesn't load, cache says it couldn't read the session's record, a config file or its
  lifetime table, or it knows nothing of the session and the launch log can't be read)
  and no session the kill reaches is cold; a cold one still refuses first. turns lets the
  call run, and the agent reads turns' one line for a broken guard. The launcher's guards
  file names, in `SETTING_KEYS` beside `GUARDS`, the settings each guard's verdict
  depends on.
- `wake_guard.enabled = false` and `foreground_guard.enabled = false` keep their guards
  off while `relaunch.pass_env` or `relaunch.director_pass_env` holds a name it can't
  take; the mistake turned both guards on again.
- A launch an agent makes itself that types a seat's comms name without `--seat` is
  refused (`seat-name`, exit 3), naming the seat's command; a person's launch, a launch
  asked on Home and one the launcher makes are not. Interface 10 adds `seat_name`, whether
  a comms name is a seat's and which name a launch took. The hint of a `reserved` comms
  name reads `no session binds this name`.
- `--memory-snapshot NAME`, the `memory_snapshot` row, with memory's memory snapshot seat
  (the `memory` extra): the launch runs on a memory snapshot, in a new run's clone of the
  repo, its memory, sessions and notes reading only what stood before the snapshot's
  moment, and the run's lock is held while the session runs.
- A Grok launch over ACP takes `permission_mode` when the preset or your flags choose
  `default`, `auto` or `bypassPermissions`, and gives it to turns' host for each session it
  opens, a resume and a relaunch included; `auto` and `bypassPermissions` need
  `--off-posture`, and the prompts-off grant refuses them for Grok, naming the `@`-attached
  file no guard sees. Another value chosen is refused; a saved one applies only to a
  launch a person starts, and is left out of any other. A launch in `auto`, and its
  preview, say that Grok refuses calls it finds unsafe without asking you.
- The run queue walks its jobs by urgency level, read from rounds' levels (interface 11)
  once per round each tick: a job tied to a build by its round step's round and stage
  stands at the build's level and rank, then continuations before waiting jobs, the
  job's own `--urgent` mark, `queue first` and added order. A job of a build whose level
  runs `never` is not picked and keeps its place; one whose level can't be read waits,
  told once per cause as a `levels-unread` event. `queue add --level LEVEL [--rank N]`
  gives a job with no build a level. `queue list`, `show`, `first` and `add` count by the
  same order and name a job's level; `stage_jobs` rows carry `level`; `queue show` says
  `moved first (2nd)` where it said `moved first (rank -3)`.
- The `queue` block shows the command count beside its Running heading, and on each running
  row the words `queue list` prints of that job's place in the count and a `watcher` badge
  on a watcher. `/api/queue` and the `queue` topic carry each job's `count` and `watcher`
  and the count's numbers as `counts`.
- The launcher has an allow list, off as shipped: with `allow.enabled` on, an agent's
  `moxi launcher declare` of a name not on `allow.agents` records a request and sends it
  to `allow.door` (`no-door`, exit 3, when nothing can reach you), and the agent's
  `run --declaration` is held (75), refused or expired until you answer: a verified
  reply, `moxi launcher answer ID yes|no` at a terminal, or a yes the agent quotes with
  `run --said` (looked for in a Claude Code session). A reply from your chat in the Claude
  apps counts only with your own words in quotes (`yes: "Yeah, launch it."`), and is
  recorded as relayed by the chat. A yes that also says no or wait ("Yeah, no, don't
  launch it", and "yes, no problem" too) is no answer. An agent's run with no declaration
  is refused. `allow.enabled`, `allow.agents` and `allow.door` change in an agent's
  process only through `moxi launcher allow`, which asks you the same way; the queue's
  tick reads answers and tells the agent once. Adds `allow.wait_hours`. Uses comms
  interface 9 and sessions interface 7.
- What a plain harness's launch takes is asked by harness and target: a
  `[catalog.modes.<name>]` table may name its own `links`, which replace the file's for
  the targets that mode takes (`catalog.linked(harness, target)`). The parser takes a row
  some target takes; the resolver, the page's launch request and a replay's option rows
  judge it on the launch's own target, settled before the rows are laid; `presets check`
  and a save on the target the preset sets, or on any; the composer cuts the modules by
  the target's links. `moxi launcher catalog <harness> --json` gives each row `targets`,
  set when only some targets take it.
- A launch's scrub of a session's `CLAUDE*` stamps uses the core's keep-list and scrub
  (`moxi.modules.CLAUDE_KEEP`, `scrub_claude`); what it removes is unchanged.
  `SCRUB_NAMES` and `SCRUB_PREFIXES` left `moxi_launcher.compose`'s `__all__`; they live in
  `moxi.modules`.
- A `--recycle-at-limit relaunch` session still past its mark is reminded each time one
  of its main session's subagents ends: usage asks the crossing handler again with
  `is_reminder` true, and the launcher answers `recycle.REMINDER_LINE`, which asks the
  agent to start no new subagents, let running ones finish, then hand off and relaunch
  itself, and records a `recycle-reminded` event. No reminder goes out while the launch
  has an open `relaunch` or `exit` run that isn't stale. Home's last telling still means
  the first line. An older usage, whose crossings carry no `is_reminder`, works as before.
- `moxi launcher queue replace JOB --brief-file FILE` (or `--command -- ARGV`) gives a
  waiting, held or continuing job a new brief or argv and new settings in its own row: it
  keeps its place, chain, urgency, rank, runs and state, and the jobs waiting `--after` it
  keep waiting on it. It takes `queue add`'s settings flags, checks the job as add does,
  and with `--fresh` starts its next run without an earlier run's hand-off.
- The note of a self relaunch that gave up waiting (`expired`) now waits until no turn is
  open, as the note of one a later turn called off does, and isn't sent once the agent has
  asked again, so it no longer calls off a relaunch asked for in the turn still open. Its
  words are unchanged.
- `moxi doctor launcher` has a row `asking.opencode`: it warns when a settings file
  OpenCode merges sets `permission` to `"allow"`, `{"*": "allow"}` or
  `{"external_directory": "allow"}`, and says when one can't be read or parsed. It reads
  the files in OpenCode's config folder, `~/.opencode`, `OPENCODE_CONFIG_DIR` and the
  administrator's folder, and the one `OPENCODE_CONFIG` names.
- A queued forked run whose only replies after its launch are synthetic API errors now
  ends `synthetic-error`: the requests and replies its transcript copied from the session
  it forked, dated before its harness started, no longer count as its own.
- Agy's quota card `Resets tomorrow at 1:24 AM.` (and `today at`) is now read: `tomorrow`
  holds to that time on the next calendar day in the machine's zone, where the card held
  for 24 hours before.
- Keep-warm, recycle on expiry and the other cache reads find the transcript of a Claude
  launch whose recorded environment has no `CLAUDE_CONFIG_DIR` under `~/.claude` of its
  recorded home, not under this process's own Claude home.
- A sign-in read (`signins`, a launch on another machine) of Claude Code goes by the JSON
  answer of `claude auth status`, its `loggedIn` field, as usage reads it, whatever the exit
  code: a "not signed in" goes on to the keychain item and an environment sign-in as a
  failing exit did. An answer it can't read falls back to the exit code, and a reading no
  longer quotes the answer's last line when that answer is JSON.
- The tick reads the ends of a stage's `build`, `verify-build` and `check` jobs, not only a
  build's, with rounds' read API at interface 12 (was 4). Where the project's check table
  waits for a verification's verdict, a build's end queues an early job (`moxi rounds
  check ROUND B<n> --if-due --early`) and the check job follows the end that first finds
  the verdict counting; at most one check job is queued per tip (`check-queued-at-tip`,
  kept by a `check-key` event). A reading that fails to read (`no-rounds`,
  `rounds-refused`, `no-tip`) is kept and tried again a minute later, up to ten tries,
  then told. A check job that finds no counting verdict tells the lead once per tip. An
  open job `--after` a build no longer stands the check aside (`job-after-build` is gone),
  and the early and check jobs of an urgent job's end are urgent and run with `--first`.
- A brief that names an existing file or folder with `@` in front attaches nothing when the
  launcher gives the first turn straight to Claude Code or Grok: the path reaches the
  agent as text. This covers a typed brief, a brief file, a handoff, a preset and a queued
  launch, and paths in the commit a new worktree starts from. `moxi launcher preview` shows
  the turn as sent. To have the agent read a file, name its path without `@` and ask for it.
- The launcher now sweeps owned scratch folders under `<launcher cache dir>/scratch` via
  `moxi.owned`: marker validation, read-only store and owner-end checks, keep and quiet
  windows, process-use checks, a trash log with retry (`scratch-sweep.jsonl`), a 15-minute
  `scratch` timer (`moxi-launcher-scratch`), `moxi launcher scratch list` and `moxi
  launcher scratch remove` (with `--owner-gone`), a `scratch` doctor row
  for overdue removable and `owner gone` folders, and the four settings `scratch.enabled`,
  `scratch.keep_days`, `scratch.done_keep_days` and `scratch.quiet_hours`. The sweep is on
  by default: an ended launch's folder goes after 3 days, a done queue job's once nothing
  has changed in it for an hour.
- An unattended ACP launch whose preset sets the mode where the harness asks nobody can run
  without `--off-posture` where turns' profile shows its guards see every call with
  prompts off, its hook path runs on this system, the launch isn't from the launcher page
  and a call-step guard judges its calls. The host gets `--needs-guards`, the row records
  `needs_guards`, and a resume or relaunch passes it again. Where a condition fails, the
  `off-posture` refusal names it. No harness qualifies yet, so nothing changes until one
  does. The queue's three preset checks read the same grant. Needs turns interface 9.
- A new launch row, `usage_cli` (`off`, the default, `own` or `all`), says which usage
  commands a launched agent may run. Every launch stamps its level under usage's
  `MOXI_USAGE_CLI` once the installed usage offers interface 16, and a launch made inside
  a session takes none of its parent's. Interface 9 adds `own_sessions`, the session ids
  of the caller's launch and of every run of its queued job, read from the launch log.
  **With a usage that reads the stamp, an agent the launcher starts is refused `moxi
  usage` unless its launch sets `usage_cli` to `own` or `all`.**
- A Codex launch with live web search on (`--search`, a preset's or the page's `search`,
  or a `web_search` override of `live` or `indexed`) prints one warning saying Codex
  searches the web without asking and Moxi's guards don't check its searches. Under turns'
  Codex host `--search` is now taken, as the host's `--option web_search="live"`.
- A `stop` listener (`listen_handoff.hold`) holds a build job's marked run once at a Stop
  past its notice mark while its hand-off file's first line names no state, with a line
  naming that file. `round_step.is_build_job` says whether a job is a build job: a build
  or fix brief with a `hand_in_root` of its own.
- A queued build job's run (a build or fix brief with a `hand_in_root` of its own) counts
  as progress toward `queue.context_handoffs` and the `hand-off-loop` only when it leaves
  a tree none of the job's runs started on or left, read at its settle and recorded as
  `start_tree`, `end_tree` and `progress`; an empty commit, an amend that keeps the tree,
  a revert or uncommitted work counts as none. Such a run its waiter ended past its stop
  is a context end whether or not a mark fired. `queue.marked_runs` (default 0, no bound)
  bounds a build job's runs, failing it `marked-run-bound`.
- A queued build job's run past its stop is ended by its waiter once it makes no hand-in
  progress for `queue.stop_grace_minutes` (default 10), its tree ended and its `ended`
  event caused `stop-idle` with `stop_end`; a hand-off is written for a run that wrote
  none, and the run settles by it. A run whose hand-in usage can't see, and a run of any
  other job, run to their wall clock, whose end of a latched build run carries
  `in_hand_in`. A build job's unmarked run records `outside_marks` and is read from
  outside; `queue.no_notice_text` tells such a run to keep its hand-off current.
- An ACP launch (`--target acp`) refuses `keep_warm` on and `recycle_on_expiry` set, on
  every harness, since turns' ACP host doesn't tell cache where the session is kept. From
  `[defaults]` either is left out with a warning and the launch goes on; a resume, relaunch
  or restore of an ACP launch whose row holds one leaves it out with the same warning.
- `moxi doctor` has a row `session.clock`, with cache installed: it fails when a live launch
  with keep-warm on or a clear or compact at expiry set has a session cache's watcher
  doesn't cover, naming the launch, the setting and the folder. It warns when the launch log
  can't be read, when the watcher isn't reading, and beside a moxi-cache without cache's
  interface 2.
- `keep_warm` and `recycle_on_expiry` are offered on each harness cache names in its
  `TIMED_HEADLESS_HARNESSES` too. On Codex they need turns' Codex host, Unix sockets and no
  window: a Codex launch without the host, with a window, or on Windows refuses them
  (`not-carried`), by the same rule OpenCode's composer now shares.
- A `keep_warm` or `recycle_on_expiry` from `[defaults]` that a Codex or OpenCode launch
  would refuse is left out of that launch with a warning, so `[defaults] keep_warm = "on"`
  no longer stops a windowed OpenCode launch.
- A queued run whose only reply is a synthetic API error, with no model turn (a credit
  balance or a usage limit), ends `synthetic-error`, never done. It leaves a hand-off
  line naming the error and its reset, and runs once more after its lane's backoff or the
  stated reset; a second such run in a row fails the job.
- On Codex, the expiry and keep-warm asks, the watch's unread keep-warm cache check,
  `moxi launcher show` and Home's Sessions row read a session's cache with a read-only drift
  store, so `gpt-5.6-sol` and other models on a measured row read warm or cold instead of
  unknown. The reads that guard a kill or a relaunch, and the cold-lead notice, are
  unchanged.
- The expiry ask ends `blocked`, `draft`, for a Codex launch with a window, and a Codex clear
  no longer acts on a cold read whose code is `changed`. The stuck count reads a Codex
  session's requests under its launch's sessions directory.
- The `keep-warm.timer` doctor row says, while it times a launched Codex session, that on
  `gpt-5.6-sol` and `gpt-5.6-terra` a session that has started a subagent is no longer
  nudged for it or recycled on expiry.
- A queued job skips a harness that cannot take one of its settings and runs on the next
  of its list; the add is refused only when none can. Grok's catalog no longer offers
  `add_dir`, which Grok refuses.
- `muse.use_api_key` (off by default) lets Muse runs use your own Meta API key. While it is
  on, a Muse launch on any target keeps `META_API_KEY` where you set it, warns that the run
  bills the key and records it, and a queue lane whose runs bill the key isn't held to
  Muse's plan limits. Off, the key is still taken out of every Muse launch. `moxi doctor
  launcher` has a `muse.api-key` row while the setting is on or a key is set.
- A check the tick queues after a build no longer holds jobs bound `--after` it when it
  fails or is removed: those jobs go on (each told once), the failure notice says none is
  held and that a landing released this way is refused at the finish gate, and an `--again`
  copy still holds its waiters.
- `queue.commands_max` takes up to 64.
- A queued command job's run carries its request id in `MOXI_LAUNCHER_QUEUE_RUN`, and
  interface 8 (`leave_count`, `rejoin_count`, `end_count_wait`) lets a process of that run
  wait outside the command count, up to `queue.run_waits_max` jobs at once.
- `queue add --command --watcher` marks a command that only waits and reads; it counts
  against `queue.watchers_max` instead of `queue.commands_max` and, with no `--one-per`,
  holds no folder place. Both new caps ship at 0, which keeps today's count.
- `queue list`'s `running:` line gives the command count, and `queue show` gains a
  `count:` line for a command job.
- A launch log at the launcher's own version gets the core's store claim when an installed
  launcher opens it, without waiting for its lock. A log this code may not upgrade is refused
  with the core's own words, `[store-upgrade-refused]`, a hint and exit 3, and a crossing that
  meets it logs those words and gives no line, where it said a newer launcher wrote the log.
- Home's `Options` panel shows the `Account` row as a picker of the harness's accounts by
  name when it has more than one, preselecting the account the launch gets without it and
  sending `--account` only when another is picked. `/api/form` gains `accounts` for it.
- A Muse launch over ACP refuses `skills`, as Muse's other targets do.
- Grok has an `acp` mode for turns' shared ACP host. It takes the launch's folder, keeps an
  exported `GROK_SANDBOX`, refuses a chosen row it can't carry and shows a default one as not
  applied. A launch, a resume or a relaunch over ACP is refused (`off-posture`) when a file the
  harness reads, such as a `.claude/settings.json` with a `defaultMode` or Grok's own
  `config.toml` with a `permission_mode`, would change its permission mode; `--off-posture`
  allows it.
- GitHub Copilot CLI launches on the `acp` target. It takes `model`, `effort` and the new
  posture row `session_mode` (agent, plan, allow-all or autopilot). On a harness with an `acp`
  mode in its catalog, a row that mode doesn't take is refused when you chose it.
- Home's Sessions row (`running`) is announced with `about: "session"`, and its reports
  carry Home's `items` and `figures`: an item per session that waits with nothing keeping
  it warm (its request id, name, when it goes cold, harness, model, where it runs and, at
  the desk, where its `Open` goes) and a count figure per harness running a session.
- The Sessions row draws the facts Home hands it, by each session's claim
  (`<harness>/<session id>`): a typed name wins over the launcher's own, a `working` or
  `idle` mark shows beside the harness mark on a session with no state of the launcher's
  own, and the line counts the working sessions (`3 running · 2 working`). It declares
  `needs-drawn`: while Home sets it, the row leaves the waiting sessions out of its line
  and list and says how many Home draws above. It reads no other module's routes.
- A new component, `queue-row`, gives Home a Queue row: `2 running · 3 waiting · 1 held`,
  with `running`, `waiting` and `held` count figures. A held job counts only as held. It
  shows nothing with no such job and on the phone. The `queue` block stays on the Modules
  page.
- `queue add --base FILE` names the fork base a job uses: the base built from that base
  brief, shared by every job of its work and model that names the same file and forked
  again for each continuation. It needs the entry's `fork_base` table for that work and
  model; without a table for that work the job starts fresh with `no-fork-base-table`. No
  commit puts such a base out of date.
- Queue entries with no limit marks still ask usage's room check when usage is installed,
  and hold only when the account's recent stored sign-in is `signed-out`. No usage
  percentage hold is added, and launches outside the queue are not held.
- The launcher's page server adds `GET /api/accounts`, returning each listed account with
  its stored `signin_state` from usage when usage offers interface 15.
- A queued build job that made no commit, and whose harness stopped its background work
  still running at the run's end, now fails `background-stopped` instead of ending
  `done`, so the jobs after it wait. A harness's catalog names the line it logs then
  (`background_stop_line`); Muse's does.
- A queued job that amends or rebases commits it made itself is no longer failed
  `off-branch`. Only losing a commit that was there when the job began is.
- Where turns says its Codex host can't start on this system (on Windows, with a turns that
  gives `codex_host_refusal`), a Codex launch with a comms identity, any Codex resume or
  fork, and a Codex launch in a terminal or slot with turns' `codex` extra installed are
  refused (`not-yet`, exit 3) before anything starts, with turns' reason. Until now such a
  launch failed inside the host, and a headless one with an identity said it had started.
  A headless launch without an identity stays `codex exec`, with the reason in its
  warning; a window without the extra still opens plain Codex. Beside an older turns
  nothing changes.
- Codex launches on the `acp` target. The new `access_mode` posture row selects read-only,
  workspace-write, agent or full-access mode through turns' shared ACP host.
- `moxi launcher queue add` now refuses `fixer-in-queue` when a rounds fix job for the
  same round and stage has not ended. `--handoff-of JOB` atomically replaces a
  continuing fixer, or one held after a run, from its `state: left` hand-off and moves
  jobs waiting after it to the replacement. Deliberately split fix groups therefore
  enter the queue one at a time.
- Home's box offers `Cloud` under the run button's caret where cloud is installed: a
  press sends the place on the line and the box's text to cloud's start for a link, and
  draws every line cloud gives, then `Open the session` or cloud's refusal. New `POST
  /api/cloud-start` does it (desk only, never `how="cli"`, nothing in the launch log), and
  `/api/targets` carries `cloud_offered`.
- Where cloud loads at interface 2, Home's box shows a `Notes` line while `Cloud` is
  picked, to add other projects' notes to the session or leave its own out. New `GET
  /api/cloud-notes` reads cloud's choices for the place (desk only), `/api/targets`
  carries `cloud_notes_offered`, and `/api/cloud-start` takes `notes` and `own_notes`,
  refused `no-cloud-notes` where cloud can't take them.
- A queue tick's reads of rounds share one read of each round for the whole pass.
- A Claude launch whose settings name an `apiKeyHelper` is refused before anything is
  written when its environment holds a credential that takes precedence over the helper.
  A relaunch checks it before it ends its session, and the previews say it.
- Keep-warm tells a launch's directors and the operator, once per spell, when it cannot
  read a session's cache, with cache's reason. It tells again after a read succeeds and
  a later one fails.
- `moxi doctor launcher` warns when Claude Code, Codex, Grok or Muse has a setting it reads
  from saved config that lets calls run without asking (the rows `asking.<harness>`). The
  warning names the file, the key and how to put it back, and says when your launch
  defaults do the same.
- The queue asks rounds for a step's tier only when a lane could take the job, right before
  it starts. It asked for every waiting step at every tick, and each answer reads the
  round's builds in git. Until then a waiting job shows the tier it was last given, and may
  give `no-tier-model` as its reason for a full lane that a newer tier would allow.
- A running fork base is no longer ended for a round step whose tier names no model for the
  base's lane.
- A queued build job with no `hand_in_root` of its own, read from the rounds fixed line in
  its brief, spends `queue.context_handoffs` as a fix job does: only for a context end
  whose run made no known commit.
- A queued fix job runs at most 10 sessions in total. A run that would continue it after
  its 10th, or try it again after a rate limit, fails the job `session-cap`, told with how
  that run ended and its hand-off file. No setting changes the figure, and a build job has
  no cap unless `queue.marked_runs` sets one.
- A queued build or fix job that makes several commits is no longer told that one was
  expected; one that makes none still is.
- Interface 7 adds `stage_jobs(ended_since)`: each queue job still open or ended after
  the given time, with its state, `work_dir`, recorded round step and end time as plain
  values. It opens the launch log read-only, changes no schema and returns an empty tuple
  without creating a store when no queue exists.
- The queue reads a round's folder once a tick, not several times for each job. With many
  queued jobs of long rounds a tick took minutes, and nothing started until it ended.
- An OpenCode launch whose `model` row names a model `keep_warm` or `recycle_on_expiry`
  can never act on says so in one warning line and goes on: a model cache has no lifetime
  for (the line names cache's `[[lifetime]]` rows), a free model, or, for `keep_warm` and
  `recycle_on_expiry = compact`, one whose cache lasts 360 s or less.
- Muse launches on the `acp` target. `trust_cwd` and `disable_request_user_input` reach it
  there, and the new posture row `session_mode` sets when Muse asks before a tool runs. A
  row a harness's `acp` mode doesn't take is refused when you chose it.
- A rotation entry's `fork_base` table may name a `model`. Jobs use only a base that
  resolves to their model, and tables for different models keep separate base records,
  demand, build budgets and failure latches.
- OpenCode has an `acp` mode for turns' shared ACP host. It takes the launch directory and
  compaction control, preserves the person's OpenCode config environment for the host to
  resolve, records default rows the mode leaves out, and refuses chosen rows or extra flags
  the ACP host cannot carry.
- A self relaunch leaves a person `relaunch.person_s` from the end of the last turn no
  delivery opened, where it counted from that turn's start and could exit right after a
  long answer. Any turn after the one the agent asked in now calls the relaunch off: the
  run ends `changed`, word `later-turn`, and the session is told to bring its handoff up
  to date and run the command again, once no turn is open and unless it already has.
- A launch set to relaunch itself is told so at its mark even when the launch log is busy
  (usage asks again; needs a usage with this change) or was moved on by a newer launcher
  while the session's endpoint ran (the log is then read without a write).
- A prompt you typed, steered into a running child (`refire = "feed"`), now asks turns to
  start the child's time limit again: the feeder passes turns' `restart_limit` with it.
  turns does so for a Claude Code or Pi child in a session of its own that reports to its
  parent; its README lists the cases where it doesn't, such as a Codex child. Either way
  the prompt ends with a line telling the child it is a new question to search for and cover
  in its final report, sending a new report if one is already held. Replies, asks, the
  rest of a brief and the deliveries `own-and-deliveries` admits do neither, and a prompt
  that starts a new child has no such line. With a turns older than interface
  8 prompts are steered as before, and the feeder's log says so once a run.
- A slot launch the run queue made no longer keeps its slot when it fails at a startup
  screen: its session is ended once the launch is recorded failed, and the slot takes the
  next launch. With `startup.trust_dialog` off, a queued Claude launch whose folder Claude
  Code does not trust is refused before it takes a slot (`folder-untrusted`). A launch you
  make yourself still stays in its slot for you to attach to.
- The notice of a queued job whose launch failed carries the launch's own words after the
  reason, such as the folder and the setting that would let it through.
- Two launch rows for a session with a stop mark, also `queue add` flags. `stop_at_commit`
  holds it to wrapping up from its first commit past its context notice; `hand_in_root`
  names an existing folder it may still write its `.md` notes in, over the one a queued
  round job gets by itself. `queue add` takes either only for a rounds brief with role
  build or fix, and a run on a harness that doesn't offer one goes without it.
- `declare.names`, a new setting, holds the name patterns `moxi launcher declare`
  admits, with the placeholders `<lane>`, `<lane:new>` and `<n>`. While it holds any, a
  name none matches is refused (`no-name-pattern`), naming the patterns tried, and a name
  that opens a lane no seat has needs `--approved` (`new-lane`), whatever
  `declare.new_name` says. It ships empty, which checks no name. `moxi config set`
  refuses a pattern of another shape. Library: `name_patterns`, `declare.NoNamePattern`,
  `declare.NewLane`.
- `run --declaration`, on this machine or with `--machine`, refuses a mark a job not
  yet ended holds in its settings (`declaration-queued`). A launch that sets
  `declaration_nameless_ok` and takes no name uses its declaration. Library:
  `queue.refuse_queued_declaration`, `api.LaunchRequest.declaration_nameless_ok`.
- While `declare_guard.enabled` is on, `moxi launcher run` (with `--machine` too)
  checks the declaration itself: a process started with a harness's
  tool mark (`CLAUDECODE`, `CODEX_THREAD_ID` and the rest) that gives no
  `--declaration` is refused (`no-declaration`), writing nothing, however the call was
  run. Your own terminal and the launcher's own launches (the queue's tick, relaunch,
  keep-warm, recycle) are never refused, and the setting no longer needs turns. Library:
  `declare_guard.refuse_undeclared`, `declare.Undeclared`.
- A queued Antigravity run that stops at agy's quota card asks usage once for agy's own
  reading, and holds the lane to the used-up window's reset when it agrees with the
  card's, or when the card's reset can't be parsed. Otherwise the card's reset holds, then
  24 hours, as before. The notice and the `quota-card` event's `reset_from` say which.
  The waiter needs usage with its Antigravity reader for this.

## 0.1.5 (2026-12-18)

- Known problem: with turns' `codex` extra installed, a Codex launch on Windows fails in a
  terminal or with a comms name, because turns' Codex host can't start there yet. A
  headless launch with a comms name can still say it started and exit 0; the error is in
  its run log.
- `--target acp` starts a session under turns' ACP host, detached and with no window, for
  a harness turns has an ACP profile for. The brief goes in as the first turn, and resume,
  exit, steer and the wrap-up reach the session. A model, passed-on flags, a fork and a
  comms name are refused on this target for now. GitHub's Copilot CLI is a new harness,
  `copilot`, which launches on this target only. See "The ACP target" in the README.
- A queued slot run held at a screen nobody answers is now ended by its waiter after
  `queue.held_screen_end_s` (1800 seconds by default; 0 only tells, otherwise read as
  60 to 86400) and its job fails `held-screen`, naming the screen, never later than
  its wall clock. The held notice and `queue list` name the end time while it is
  still to come, and the end notice says the worktree is left as it is. Agy's quota
  card keeps its own path.

- A queue run's hand-off instruction now says what done means: `state: done` once this
  job's own brief is carried out, so a check is done once its report is written,
  whatever it found, and what it leaves open is for whoever asked for it; `state: left`
  only for work the job's own brief still asks of it. The marked run's slice words say
  the same. A run that carries the last run's hand-off is told that if the last run
  already finished the job's brief, it writes `state: done` and returns. A
  `hand-off-loop` notice names the three hand-off files. A finished check whose run
  wrote `state: left` three times failed its job `hand-off-loop` before.
- OpenCode launches take `keep_warm` and `recycle_on_expiry` where cache times
  OpenCode sessions (cache's `TIMED_HARNESSES`; an older cache leaves both rows
  unoffered, naming the act). OpenCode's `cache` trait is on: the launcher reads its
  cache, transcripts and request history with the database and agent model turns'
  live host reports, and grants the host `clear` or `compact` as
  `recycle_on_expiry` names. Both rows are refused outside turns' host and on a launch
  with a window, where OpenCode can't show a half-typed prompt. A clear skips an
  OpenCode read whose code is `changed`.
- An `until-report` child whose first turn ends while turns still has its report on the
  way (the `turn` event's `report_held`) is no longer ended at once: its detached
  `end-child` (now with `--report-deadline`) asks the parent's endpoint for the child's
  invocation every half second and ends the child once it reads ended or unknown, or
  once the child's `report_grace_s` has passed since the turn's end. Ending it at once
  revoked its grant under a report still being checked or posted. With nothing held it
  ends at once, as before.
- New child key `lost_notice` (text, empty by default): the line the parent is told when
  the child's report does not arrive, in place of turns' neutral line. It goes with
  every registration of the child (the prompt row's `Fired`, every ask and feed
  registration), as `late_report` does; `presets check` refuses a value that is not
  text. A turns too old to take it registers without it, logged.
- `wait_report` answers `unchecked` for a caller's child whose report turns kept
  unchecked, with its `text` headed by turns' unchecked line. It answered `failed` with
  no text before. `caller.UNCHECKED` joins `caller.OUTCOMES`.
- A queued Antigravity slot run now reads the quota card's reset, records no room for
  that harness and account, tells the run's notify name and ends the run. Both card
  forms are read: the 1.5.x `Resets in` duration and agy 1.6.0's clock time (for
  example `Resets 10:47 PM.`), which holds to that time's next occurrence in the
  machine's local zone. The notice, the event and the no-room line quote the card's
  own first sentence. The tick and
  `queue list` hold every matching rotation entry until that reset. An unread reset
  holds for 24 hours and says so in the notice. `moxi launcher queue release --room
  ENTRY` clears the hold early. The launcher never runs `agy usage` for this check.
- Marked Codex queue runs now stop at `2.5x` their restart point. Their `1x` notice is
  unchanged, and marked runs on every other harness continue to stop at `1.5x`.

- An OpenCode launch with a comms name now runs comms' OpenCode wrapper
  (`moxi comms opencode`), as a Codex launch runs its wrapper: OpenCode's
  `identity` trait is `wrapper`, the composer hands the wrapper the host's
  flags with the options and instructions files, and a headless launch gives
  it the headless flags. Extra flags on a named launch are refused by the
  trait for every wrapper harness, and the brief reader reads a headless
  comms launch of any catalog harness as wrapped.

- OpenCode now takes the `skills` keep-list through `permission.skill`, denying every
  name and allowing the kept names. Every OpenCode launch hashes its full sorted config
  object and records that hash as `skills_hash`; turns' host reads the object from the
  matching hash-named private JSON file.
- A queued OpenCode build gets the queue's `1x` notice and `1.5x` stop only when turns'
  OpenCode host can start and turns reports both tool points for the run's resolved
  profile environment. An unmarked run records the reason and points to `moxi install
  turns`. A lost launch retried with its request id keeps the mark choice stored when the
  run was picked, even if the placed plugin changed meanwhile.
- Pi sessions now run child presets. A Pi fork child waits for its parent's recorded
  session file to hold the prompt it copies, including at the first prompt; it is refused
  before launch on the OpenAI Responses and Codex APIs, and a provider whose fork cache
  read has not been measured adds one warning line to the parent. Tool limits compose
  Pi's `--tools` set through turns' map, keep `bash` for a reporting command, and admit
  `codemode` only when the list names it.
- Child keys `parent_reminder` (text, default empty) and `parent_reminder_calls` (a
  count, default 0). While the child is on, the text is added to each prompt you type
  in the parent, whether or not the child fires, and with a count N above 0 after every
  Nth main-loop tool call of a turn; subagent calls are not counted. The new after-tool
  row's floor keeps turns from asking it on a launch with no such child. `presets
  check` refuses a negative count (`child-key`) and warns about a count with no text. A
  fork child whose preset sets `parent_instructions` or `parent_reminder` ends its first
  turn with a line telling it that it is that child: `You are NAME. Don't call NAME; do
  that work yourself.`
- Child key `fork_notice` (text, default empty): the line a fork child's first turn ends
  with, as written, in place of the general one. A fork that sets it gets the line even
  when its parent is told nothing about it.
- The relaunch handoff's line, the pointer handoff and the director's `handoff` refusal
  leave out `moxi sessions read` for a session its children refuse that command, as
  turns' `refused_command` answers; a turns without that helper refuses nothing.
- An ask by name, `moxi launcher child NAME "<what>"`, no longer ends a running
  `until-report` child. Under `refire = "replace"`, the default, it used to start a new
  firing at once that ended the running one; now every ask of an `until-report` child
  goes through the child's feed whatever `refire` says: it fires only when no child runs
  and nothing waits, and otherwise is queued and steered into the running child's turn
  under `The main agent asks:`. `refire` now decides only what a prompt's firing does.
  The ask and every firing the feed makes register with turns' `keep_open`: while the
  parent's endpoint holds an invocation of the child `open` or `in-flight`, nothing is
  registered or ended and the ask is queued for that child. Under `replace` each
  prompt's firing is the one later asks go to, a failed start frees the feed under
  either value, and a prompt that can't write the feed's state still fires. A child that
  can take a steer (a `session`-route child on a harness turns steers) is told on its
  first turn that asks arrive in its turn; under `feed` the existing line now has the
  same condition. `moxi launcher child --wait` prints `queued for its running fork` for
  a queued ask and does not wait on it. Reply feeds (`parent_replies`) still need
  `refire = "feed"`.
- A child preset's new `brief_add` key adds its own text to the brief its one brief way
  gives (`brief`, `brief_file` or `brief_from`): below that brief after a blank line,
  ahead of the text that fired the child, and in the first text of a brief in two parts.
  It is not a brief way of its own; `presets check` refuses a `brief_add` with no brief
  (`child-key`).
- A Pi launch with a comms identity now runs through comms' Pi wrapper (`moxi comms pi --name ... --session-id ... -- <pi flags>`); a named headless launch gives the wrapper its headless flags and brief.

- OpenCode launches take the launcher's one compaction setting in every mode. With
  compaction off, the default, each launch sets `OPENCODE_DISABLE_AUTOCOMPACT=1` and
  `compaction.auto = false` in its composed config object; with it on, OpenCode keeps
  its own config. A caller's copy of the environment switch is always removed.
- The launcher page's Launches list reads each launch's run from its row: `/api/launches`
  and the `launches` topic carry a `run` field, read as `moxi launcher log` reads it
  (`running`, `ended`, `gone` or `-`, null when it can't be read). A started launch no
  longer reads "ended" while the live launches' states are still loading or failed, a
  running command launch reads "running", and `moxi launcher run --help` says a launch
  into a slot that does not exist is refused, naming `moxi slots create N`.
- `moxi launcher fork` forks a Pi session: the fork runs `pi --fork PARENT_FILE
  --session-id NEW`, naming the parent by the session file its newest ready recorded
  (kept as a `record-path` launch event), and waits up to 30 seconds for that file to
  hold a whole message. It is refused `no-record-file` when the parent recorded no file
  and `no-parent-file` when the file holds no conversation in time. With no model on its
  row it runs the parent file's newest model as `provider/model`.
- A Pi launch settles its folder's trust on the command line, as a Codex launch does:
  the new `trust_cwd` row passes `--approve`; with it off, Pi's own `trust.json` decides
  when it saves a decision for the folder or one above it, and with none the launch
  passes `--approve` for this launch only. The launch records the case as its `trust`
  value and never writes `trust.json`.
- Pi has a sign-in check, `pi auth check --no-refresh --model <model>`. A
  `[catalog.signin]` table may name a `model_flag`, which passes the launch's model to the
  status command; a read with no model is `unknown`.
- An OpenCode launch with turns now runs under turns' OpenCode host
  (`moxi-turns-opencode-host`): with a window in a terminal or a slot, and
  without one headless, where the deliverer ends the host when the turn that
  took its first turn ends. The launch's config object goes in the host's
  private options file, its identity block, instructions and posture in the
  host's instructions file, and its first turn through turns. Resume and fork
  go through the host (`--resume`, `--fork`). Without the host a launch falls
  back to `opencode` or `opencode run` with one warning line. Flags passed on
  are refused under the host, which takes only its own flags. The tick learns
  an `opencode run --format json` launch's session id from its run log.
- A child with `refire = "feed"` and `lifetime = "until-report"` that starts a new
  launch no longer waits for a slow brief. Its `brief_from` builder is called with
  `later_ok` set and may return the brief's first text with a function that builds the
  rest; the child starts on the first text, and the firing steers the rest into its turn
  under "The rest of your brief:" through the feed, as a new `brief` entry bound to that
  firing. A rest that fails, overruns the brief bound or gives nothing sends one line
  saying so. A builder that returns text alone, and every other child, waits for the
  whole brief as before.
- A child's `parent_instructions` reach the parent whole. The `start` row gives them to
  turns as kept text, taken off the start total before the other start entries share
  it, and cut only when they pass the whole total; the lines for children that start
  only when asked stay plain text. `presets check` warns (`child-warning`) when one
  child's instructions pass the smallest start total turns gives any harness, and when a
  seat's children's instructions together pass its harness's start total or take more
  than half of it. `preview` of such a launch prints the start context's shares with
  the instructions kept, and the same seat warnings (`start_plan` in `--json`). With a
  turns too old to keep text whole, the instructions go as plain start text as before,
  and `presets check` and `preview` say so once in place of the shares.
- OpenCode launches now compose with OpenCode's own composer instead of the
  general plain one. In a terminal or a slot a launch starts as
  `opencode <folder>` with its first turn on `--prompt`; headless it runs
  `opencode run` with the first turn as the message words and `--dir <folder>`.
  New rows set one composed config object, handed over in
  `OPENCODE_CONFIG_CONTENT` and never written to OpenCode's config files:
  `small_model`, `steps` and `variant` (per agent, refused `needs-agent` with no
  `agent` row; `variant` stays `--variant` headless), `permission` (a posture
  row of `<tool>[.<pattern>]=allow|ask|deny` settings), `mcp_off`,
  `instruction_files`, `subagent_depth`, and `config` (repeatable
  `<dotted key>=<value>` settings under the rows; a key a row, the posture or an
  owner sets is refused `config-key`, naming it). `--no-read-claude-code`
  keeps a launch from reading Claude Code's folders. A launch takes no comms
  name, standing instructions or skills keep-list in these modes
  (`not-carried`); resume and fork now refuse it `harness-not-reached` in place
  of `plain-harness`. `--dir` is no longer a held OpenCode flag: the launch's
  folder is the `cwd` row's.
- A wrap-up turns can't confirm (`unconfirmed`) or can't hand to the run
  (`unreachable`) is no longer silent: the job's notify name is told once, `queue list`'s
  running row and the waiter's line say the run may go on to its wall clock, with the
  time, and each names `moxi launcher queue remove --end <job>`. The waiter holds one
  wait on an unconfirmed steer's delivery while the run lives, keeps a late start until
  its record is written, and reads it once more at the run's end before `ended`. The
  second `wrap` event (`started`, detail `late`) clears the warning.
  `queue list --json` gives each running job's `wrap` record.
- A rotation limit rule may set `plan` to the harness whose plan readings it reads;
  without it, the entry harness is used as before. A cross-plan entry warns that Moxi
  cannot inspect the lane's sign-in. The queue checks room against the plan harness's
  compatible account while launching on the entry's own account.
- A harness's catalog says in `[catalog.traits]` what the launcher does with its launched
  session: whether turns reads it and how it is found (`turns`), whether a directed wait
  reads its agents list (`agents`), whether the launcher resumes, parks and relaunches
  it (`resume`) and forks it (`fork`), whether it reads its prompt cache (`cache`),
  whether its launches carry a comms name (`identity`), and whether its first turn may
  ride a Windows batch file's command line (`batch_prompt`). Exit, the directed waits,
  the first turn's sender, the screens loop, the batch-file check, resume, fork, park,
  relaunch, keep-warm, recycle, cache and transcript reads, identity defaults and
  sequences, and a queued run's wrap-up (its steer, its first-turn check and its entry's
  `wrap_marks` notes) read these traits (`catalog.traits`) in place of the harness's name
  or its being plain; Claude's and Codex's files declare the answers they had, so neither
  changes, and a plain harness's file takes no table. An act a harness's traits don't
  allow is refused `harness-not-reached`, or `plain-harness` as before for a plain
  harness.
  `catalog.refuse_plain` is removed: `catalog.not_reached` gives the refusal.
- Home marks Pi's five-minute default cache lifetime as estimated, since no launch
  request chose that lifetime.
- A queued round job for a round's own step (`--round` and `--step` with no `--stage`,
  such as a design re-check or a retro) on Antigravity now adds its step's scratch
  folder to agy's reach, after the hand-off folder, as a staged job adds its stage's.
  The launcher asks rounds' interface 8 to make the folder, and passes it only when the
  job runs in the round's folder and the folder is there; otherwise the `reach` line
  says why. Before, such a job got no folder and the line read "a round's own step has
  no stage".
- A queued run whose launch set a run limit never settles `done` on its exit status
  alone: its waiter asks turns (`run_limit_reached`) whether the run's session had a
  run-limit refusal, and a refusal, or no answer, decides by the run's hand-off. With
  `state: done` the job is `done` and its notify name is told the run limit stopped it
  after it said it was done; with no hand-off it fails `run-limit`, told. A `state: left`
  still counts toward `hand-off-loop`, and a cut-off with no hand-off stays a cut-off.
  The run's end records `run-limit` as `refused` or `unknown`.
- A queued slot run's waiter no longer tries its first-turn exit while turns counts an
  agent the session started still running (a subagent, or on Codex a background
  terminal) or can't read the count; before, the exit was tried and held every 30
  seconds until the subagents ended.
- A Pi launch or resume puts its first turn in a run file passed as `@<file>`, so the
  whole multi-line turn reaches Pi where its command is a Windows batch file. One plain
  line beside the file tells the model the file is its request, so it acts on the brief
  rather than reading it as an attachment.
- The launcher can start Pi in a terminal, a slot or headless, and resume a Pi session
  by the id it minted before the first start. Pi has catalog and page rows for its model,
  thinking level, tools, context and extension layers, and session folder. With turns,
  launches load turns' Pi extension and switch off Pi's automatic compaction. A headless
  launch is refused where turns cannot serve Pi's endpoint, because it would run
  unguarded; terminal and slot launches still start there with turns' notice.
- Child reports take `group_by_topic`, passed to turns' report duty: with
  `stream_findings`, the child names two or three topics first, tags each finding with
  one and sends one done line per finished topic. The README's composed helper fork
  turns it on.
- The README's child presets section shows the feed, reply, parent-refusal,
  instructions and report keys composed into one read-and-search helper fork, and a
  test checks that preset clean and fires, feeds, refuses and delivers as it says.
- `presets check` and a launch warn when a `while-running` child sets `late_report`,
  which turns reads only for a `with-prompt` child, or streams findings to its parent,
  which then reach the parent in plain view.
- Every launch now resolves to one account and records it on its launch row:
  `moxi launcher run --account ID` wins over a preset, then a preset's new
  `account` key or its `profile_dir`, a rotation entry's `usage_account`, and
  the core accounts list's default. With no list configured, ids keep
  resolving through usage and the implicit account is the launching process's
  own folder. A preset whose `profile_dir` and `account` name different
  accounts, a rotation entry that disagrees with its preset's pin, and an id
  that names no listed account are refused once the list is configured;
  before that, the pair keeps its old resolution and `moxi doctor` names it
  as a warning. When a launch names no account, the list's default wins over
  an inherited `CLAUDE_CONFIG_DIR`; the printed line names an inherited folder
  that lost, under the harness's own home variable, and the launch row
  records it. A relaunch, repair or resume keeps its recorded account and
  environment, which is applied after `relaunch.pass_env` and
  `relaunch.director_pass_env`; `moxi doctor` names a `CLAUDE_CONFIG_DIR`
  entry in either list as removable. The queue's room check asks about the
  account the job will launch on, by a configured account's id and, with no
  configured row of the harness, accountless or with the entry's own
  `usage_account`, holding `unlisted` launches under the entry's limit rule
  over no readings.
  `moxi doctor` also warns when a launcher or queue service's own environment
  carries `CLAUDE_CONFIG_DIR`, read from the systemd service's effective
  environment or the launchd plist's `EnvironmentVariables`; a Task
  Scheduler task carries no service environment, so it says nothing there.
- A relaunch whose exit dialog is on the pane but can't be answered ends `not-exited`
  (`dialog-unmatched`), not `no-dialog`, and still counts toward stuck.
- A queued round job on Antigravity adds its round stage's scratch folder to agy's
  workspace through `--add-dir`, after its hand-off folder, when the job runs in the
  open build's worktree. When no folder is passed, the launch's reach line says why.
- `moxi_launcher.api.stuck(session_id)` reads whether a launched session's current
  request-free stretch carries a stuck mark, so another module can hold work for it.
- A queued Antigravity run adds its own hand-off folder to agy's workspace through
  `--add-dir`. The plain-harness catalog's `reach` field names that path-list row; the
  launch records and previews the folder, while harnesses without `reach` are unchanged.
- A join pass's deadline starts once it has loaded the modules it reads through, so a
  cold first pass on a slow or loaded machine reads its launches instead of running
  out of time while importing.
- A tick no longer parses every queue event for each entry it walks or every ended job
  for each notice. The watch names the queue lock's holder as running, hung, or gone.
- Any Antigravity question card that holds a queued slot run is marked held and told to
  the run's notify name once per showing, with its question quoted in the notice. The
  existing file-access card keeps its screen-name notice. The waiter presses nothing and
  ends nothing.
- The run queue now declares every agent run after it chooses the rotation entry, for
  the name that entry's launch takes. Each continuation gets its own declaration, while
  a launch made again with the same request id reuses its still-unused declaration.
- `moxi launcher queue add --declaration ID` remains accepted for older callers, but
  warns that the value is not used and stores no declaration on the job.
- The declaration guard now requires `--declaration` only on `moxi launcher run`; queued
  jobs pass because the queue declares them when they launch.
- `moxi launcher queue add --preset` refuses a rotation entry's own preset
  (`entry-preset`), because a job-level preset applies on whichever entry takes it.
- A queued fix job, read from the rounds fixed line in its brief, spends
  `queue.context_handoffs` only for a context end whose run made no known commit. A run
  that committed records `spent: false` on its `context_handoff` and continues. Every
  other job spends on each context end, and a record with no `spent` key still counts.
- Child presets take `refire = "feed"` to queue later prompts and named asks for an
  `until-report` child instead of replacing it, and `parent_replies = "feed"` or
  `"feed-and-wait"` to add the parent's visible reply to that queue. The wait form also
  holds a prompt-fired child's report for its first reply. `parent_instructions` adds
  start context to the parent while the child is on. Preset checks warn when `refire`
  is set on a `with-parent` child or parent replies lack a feed queue, and refuse feed
  refiring where turns cannot steer or parent replies where it can read no reply text.
- Child reports take `checklist`, `stream_findings` and `at_limit`. A child that receives
  parent replies defaults to the built-in assumptions and prompt-claims checklist, and
  an explicit empty list turns it off. `late_report = "wake"` keeps findings and the
  final report hidden until the parent's turn ends, and is refused where turns cannot
  add context to a tool result. Preset checks refuse a checklist entry that is not a
  built-in item or `Heading: what to check`, with turns' own rule. `report_grace_s`
  adds 60 seconds by default to the positive seconds run limit a reporting child
  runs under, its own or, for a fork, its parent's, and registers that sum as its
  life bound.
- A child preset takes `parent_refuse`, a list of `command:<words>` and `tool:<name>`
  entries (default `[]`). The launch that turns the child on stamps the list on the
  parent session through turns' tool-list guard, which refuses those calls there and
  names `moxi launcher child NAME` instead; the child's own launch never carries the
  stamp. An entry outside the form is refused `child-key`, and the key needs turns
  (`child-needs`). A parent harness turns' tool-list guard does not judge (every plain
  harness, a launch without turns, and Codex) is refused `not-yet`, so the key is never
  stamped where nothing enforces it.
- A module can retire a shipped child preset with a marker that is hidden from preset
  lists and the page. Turning it on refuses the whole launch as `retired-child`; a user
  preset that starts from it is reported by `presets check` with the module's migration
  text and a copy-keys remedy. A user's own table of that name still works normally.
- The retired `subconscious` and `subconscious_route` options now point to a child preset
  of your own instead of memory's former shipped preset.
- exit-session reads a session's background shells through the core's
  `moxi.proc.children` and `moxi.proc.cmdline`. A child that has ended but is not yet
  reaped is no longer listed, and a child whose start time the system refuses makes the
  child list unreadable, so the exit holds `unreadable` rather than missing a shell.
- The preset sheet keeps the caret in Name when its names line arrives.
- A queued Antigravity slot run held at agy's file-access card is told to its notify
  name and the chains behind it once per showing, and `queue list` marks it held. The
  waiter presses nothing and ends nothing.
- The waiter's bound and record tests now name the harness's pid, its start time, how
  long the run took and whether the harness still lives (and whether its child or its
  `ran` line was written) when an end is wrong, so a later failure shows which process
  the end came from.
- A queued Antigravity slot run is exited by its waiter once its own transcript shows
  its last turn has ended and no background command it started is still to come back,
  read twice 30 seconds apart with the same last record and tracking links. A run whose
  record can't be read that way, or whose row has no start time, runs to its wall clock
  as before.
- Antigravity slot launches in linked worktrees add session-only read rules for the
  worktree's `.git` file and common git directory when git's files tie all paths together
  in both directions. Saved and per-launch permission rules are preserved, no write rule
  is added, unsafe path forms get no rule, and agy's feedback survey is off unless the
  settings row set it. The common-directory read exposes every branch and the repository
  config; nothing is written to Antigravity's saved settings.
- Antigravity slot launches trust their own folder for that session through one inline
  `--settings` object. A person's `settings` row and `trustedWorkspaces` entries are
  preserved, and neither that file nor agy's saved settings is changed. A settings value
  that cannot be merged is refused `trust-unsettled`. Slot launches no longer show agy's
  folder-trust question; terminal launches still do.
- A marked queued run that belongs to a round now carries the round's confirmed,
  existing folder as a usage stop root. An explicit round decides over the fixed line in
  a rounds-written brief; an older usage, an unavailable rounds read, or an unconfirmed folder
  leaves the stamp off.
- A marked queue run's hand-off stamp is absolute even when the launcher's state home is
  relative. Its first turn now says that one commit means one in this run: a continuation
  makes a new commit on top of an earlier run's commit instead of amending or rebasing it,
  because rewriting the job's history fails it.
- Antigravity slot launches watch for agy's folder-trust screen. If it appears, the
  launch fails `screen-not-answered` with the session left in its slot and nothing
  pressed. Every Antigravity slot launch waits up to `startup.wait_s` (20 s by default)
  when the screen does not appear. This watch needs a slots release that declares
  `AGY_TRUST_DIR`; with an older slots release, it watches no screen, as before.

- The page's catalog listing no longer carries `person_only`, and its launch form no
  longer has a person-only shape.
- The launcher no longer carries the unused person-only fence or the catalog's
  `launched_by` and `reads` metadata. Its rotation checks, queue holds, doctor helpers
  and `loadout` optional link are gone. `store.launched_by`, which checks who started a
  stored launch, is unchanged.
- Agents, leads, the queue, presets and replays may start Antigravity, on any sign-in, as
  any other harness: its catalog no longer marks it `launched_by = "person"`, so no launch
  path refuses it `person-only`. A launch with a first turn passes it as the value of
  `--prompt-interactive`; a queued job therefore starts in its slot with its brief as the
  first turn. A launch without one remains bare `agy`, and no headless mode is added. The
  person guard (`launcher.person`) is gone, so an agent's tool call that starts `agy` is
  no longer refused. The command-starter reader the scope-leave guard uses moved,
  unchanged, into `moxi_launcher.starters`. `moxi doctor` no longer warns about Moxi
  placements in the folders Antigravity reads.
- `moxi launcher relaunch --stop` reads a job as ended through `moxi.proc.alive`: on
  Windows a job that has exited while a handle on it is still open is refused `job-gone`
  instead of failing with an access error. A running job this user may not signal is
  refused `stop-denied`, and nothing is sent.
- Every fired child's first turn holds the text that fired it: a `brief` or `brief_file`
  brief gets it below, under `The text that fired you:`, even when the brief happens to
  contain it, and a builder's brief gets it there unless the builder quoted it on lines
  of its own. A fresh child whose context copies the prompt gets
  nothing more, and an empty text adds nothing.
- A child preset may turn on children of its own (`[child.A.child.B]`), resolved with the
  launch that turns A on and recorded on A's launch row, so `moxi launcher child B` works
  inside A and B reports to A. A child fork one of its own children reports to takes a
  comms name, its parent's with `-fork-` and a tag. A child's fork still drops its
  parent's children. Two levels at most: deeper is refused `child-key`.
- A child preset's `slot` may be a list of slot numbers (`slot = [18, 19]`): the child
  runs in the first registered, free one, and its firing fails naming them when none is.
  A caller's child (`caller.launch_child`) takes its slot the same way.
- `moxi launcher child --wait [--wait-s SECONDS]` waits until each child the session
  fired by name has reported or ended, or the bound passes (300 s by default), and prints
  each child's state; it exits 1 when the bound passed first.
- A child preset's `status = "parent-tools"` puts a status line for the child, and for
  each of its own children, on its parent's tool results while its firing is open:
  `<label> <tags>: <state>`, the label from `status_label`, the tags the `status_tags`
  words the fire text's head holds, the state `fired`, `running`, `reported`, `ended` or
  `fired again`. No text a model wrote reaches it. A firing at a prompt that a status
  line reads is now noted beside the firings by name; `moxi launcher child --wait` still
  leaves it out. A session none of whose children sets `status` is never asked for the
  line.
- A run limit is enforced or refused: a limited launch whose calls turns would not judge
  is refused `run-limit-unreachable` (was `not-yet` for any harness but Claude Code),
  naming why, at the launch, `preview`, `presets check`, `queue add` and `presets set
  rotation`. Codex is refused until turns' run-limit guard covers it; headless Claude
  Code passes (`run_limit.headless_claude_full_endpoint`). The stamp names the launch's
  `handoff_to`, so turns' warning points at it.
- A queued run's unasked `state: left` hand-off counts toward `hand-off-loop` only when
  the run made no commit on the job's folder's first-parent line: a run that committed
  breaks the row, so a sliced build that commits a slice and hands off each run no longer
  fails as a loop. A run whose commits can't be read still counts. The failure reads
  `hand-off-loop: 3 runs in a row handed off without being asked, none with a known
  commit`.
- `queue remove --end` no longer refuses a running job as busy when the job's run,
  ended by that remove, is settled `removed` by its waiter before the remove writes;
  it reports the job removed.
- `/api/running` entries, `/api/queue` jobs and `/api/launches` rows (and the stream's
  `running`, `queue` and `launches` topics) carry `harness_name` beside `harness`: the
  name a person knows the harness by, from `moxi.harnesses.display_name`, and the
  harness itself for a name no harness has (`command`, `any`). Each route's declared
  shape names the field, so the phone's gateway passes it on `/api/running`.
- Home's Sessions list leads each session with its harness mark and shows its model before
  where it runs, at the desk and on the phone. A session is named by its comms identity,
  else its launch name without its leading date and time, else its folder and start time;
  the row's tooltip holds the launch's full name and request id. The closed row names an
  uncovered session the same way.
- Home's Launches rows are led by their harness mark between the time and the name, name
  the harness by `harness_name`, and name each launch as the Sessions list names a session.
  The launch box's harness and model chip, and each harness in its menu, show the mark.
- A job of a stage's build step (`round_step`) that ends `done` is read once at the next
  tick: when rounds' `check_due` (interface 4) says the stage's check is due and no job
  not ended is `--after` the build or carries the stage's check step, the tick queues one
  command job, `moxi rounds check ROUND B<n> --if-due`, in the stage's worktree, telling
  the round's lead of a failure, in a chain of its own. The ended job gets a
  `check-queued` event naming it, or `check-not-queued` with the first reason. A build
  that ends `done` with a failed run at its tip tells the lead once per tip
  (`check-failed-at-tip`).
- `queue add --notify-on failed`: the notify name is told of the job's failure or cut-off
  only; while comms names a queue owner, a `done` end goes to the owner alone.
- A stall notice passes its subject as `heads_up` where comms offers interface 6, so a
  cold notify name's alert gets the heads-up name a line.
- `run`, `preview` and `queue add` take `--round R --step S [--stage B<n>]`
  to launch a round's step. rounds' read API (interface 2, `step_launch`) gives its
  folder, the build's worktree or the round's folder, and its tier's model for the
  harness under a typed `--model`; a typed place is refused `round-cwd`, and a tier with
  no model for the harness `no-tier-model`. The launch row records `round_step`. A queued
  step's job takes the step's work and tells the round's lead unless typed, a round's
  own step holds its folder alone, an `--again` copy reads its step again, and a command
  job takes none of the flags. Without rounds the flags are refused `needs-rounds`.
- Each queue tick pulls round work: a job for each step rounds marks queued and ready
  (`queue_work()`), matched by its round, stage, step and brief digest; an unlaunched
  job whose step left the list is removed; a step add refuses is written as a
  `pull-refused` event and told once to the round's lead.
- The queue's memory gate takes none of its room for a short moxi command: a command job
  whose argv runs the `moxi` program (`moxi` or `moxi.exe`) with `rounds check`,
  `rounds finish` or `rounds merge-target` is held only by the gate's pressure line.
  Before, only `rounds check` was; a finish or merge-target needed the job figure. A
  `moxi` wrapped in `env` or a shell still needs it. While such commands run, the tick
  names their job scopes to the gate with their verbs, so a finish's or merge-target's
  scope keeps no room from later launches, and a check's keeps none once its run has a
  scope the gate counts. With rounds installed at interface 3, the tick hands the gate
  one reader a pass of the running checks' expected peaks (rounds' `check_runs()`),
  loaded only when the gate counts a run's or check's scope, and the gate counts a
  check's scopes up to that peak where it is lower. Without rounds, or with an older
  one, each check's scopes count up to their own bounds. This needs the core with the
  gate's `commands` and `expect_tags` arguments.
- Every headless queue run, marked or not, is stamped with its job id,
  `MOXI_LAUNCHER_QUEUE_JOB`, through the launch request's new `queue_job` field; a slot
  run is not. The stamp is a session stamp, so a launch from inside a queue session
  drops it.
- The queue-foreground guard, `launcher.queue-foreground`: in a stamped session it
  refuses Claude Code's `Bash` or `PowerShell` with `run_in_background` true, every
  `Monitor`, and `Agent` or `Task` unless `run_in_background` is false, each refusal
  saying what to do instead, since the session ends with its turn and background work
  dies with it. The new setting `foreground_guard.enabled` (on by default) turns it off
  from each session's next start.
- A job's first run records how many paths its git folder held uncommitted, before any
  `--pre-merge`; when its folder was clean then, each run's end records the paths
  uncommitted, and a job that ends `done` with any tells its notify name once, naming
  the count, the folder and the first five paths. It changes no state.
- The launcher no longer refuses slot targets on native Windows up front; it delegates
  platform availability to `slots.supported()` and uses backend-neutral wording for slot
  targets.
- A queued run's waiter counts the queue as switched off only when the launcher's config
  reads cleanly with `queue.enabled` not true. A read that fails (a config holding a key
  the waiter's code doesn't know, as after an update the waiter began before, or a file
  that doesn't parse) leaves the switch as it was: the run is not asked to wrap up, and
  the run log gets one line naming the error, once for each distinct error.
- A `skills` launcher row keeps a set of skills on a Claude or Codex launch and switches
  every other skill the session would see off for that launch only (for Claude, the
  skills of the folders it adds with `add_dir` or `--add-dir` too). Claude gets one
  settings file named by the SHA-256 of its bytes under the launcher's state folder,
  holding `skillOverrides` (merged with a `settings` row and the launch's own) and, unless
  `bundled` is kept, `disableBundledSkills`, with `CLAUDE_CODE_DISABLE_BUNDLED_SKILLS=1`
  stamped; plugin skills stay listed, with a warning. Codex gets a `skills.config`
  override that switches skills off by path. `preview` shows the hash and the launch
  records it as `skills_hash`; the run-file sweep removes a file no launch has passed in
  `runs.keep_days`, and `uninstall --purge` removes the folder. Every plain harness
  refuses the row, and `presets check` refuses it in a seat or project preset of a plain
  harness and warns of a `[defaults]` `skills`, which every launch of one is refused for,
  at `[defaults]` and at each of its seat or project presets that doesn't set `skills = []`
  (written with `presets set` or in the file; a page save of another row keeps it).
- The prompt piece's import lists with more than one name (`web/src/prompt.ts`) hold one
  name per line in sorted order, between `keep-sorted` marks, with the import statements
  in the order they were; `tests/test_keep_sorted.py` checks them. The built `prompt.js`
  is the same byte for byte.
- Job scopes and the memory gate. With `memory.job_swap_mib` above 0, each queued run's
  harness starts in a job scope of its own (`moxi-job-*.scope` in `moxi-jobs.slice`),
  bound to its waiter, at `memory.job_max_mib` and `memory.job_swap_mib`; with
  `memory.session_swap_mib` above 0, each other headless or terminal launch does the same
  at `memory.session_*` in `moxi-sessions.slice`. Past its MemoryMax the kernel ends the
  scope's largest process, usually a test the agent runs (`OOMPolicy=continue`). A cap
  that is on and can't be made, a machine with no job-scope backend (macOS, Linux
  without a user manager, WSL2), and, with the core's `memory_cap.required` on, a launch
  with no cap or a job scope with no MemoryMax, end the row `failed`, `spawn-failed`,
  saying why. The row keeps the cap and the queue's tick keeps the scope's highest use
  (`peak_mib`); `moxi launcher show` prints both as `memory:`. An `ended` event counts the
  kernel's kills in the scope (`oom_kills`) and names an end by the cap
  (`cause = "memory"`; on Windows, when the job's memory limit ended the job); a lost
  run whose scope ended with its waiter reads `cause = "waiter-gone"`. Each queue launch,
  a launch made again included, asks the core's memory gate first and waits `memory-gate`
  while it holds; each tick ends the Moxi scopes whose waiter is gone, and a lost run is
  launched again only once its job scope is gone (`scope-lives`). A capped start waits
  for its scope outside the launch log's write lock. Every new setting ships 0, and the
  gate ships off, so nothing changes until a config turns them on; a core cap or gate
  figure no job scope reads, below 0 or of the wrong type, stops no launch while the gate
  is off.

- On Windows, every launch records the profile-folder overrides in its base environment,
  as POSIX launches record their `XDG_` folders. Replaying a launch recorded before base
  environments keeps the overrides in its short environment, so its run files stay under
  that profile.
- A headless wrapper launch with no adapter record reads its run log's last Claude Code
  `result`: a `success` that is not `is_error` is a completed brief. A tool call's
  result in the log (an `is_error` tool_result) is no longer read as the harness's
  error, so a session whose tool call a guard refused no longer fails
  `brief-failed: tool_result`, and a `rate_limit_event` is a rate limit only when its
  status is neither `allowed` nor `allowed_warning`, so Claude Code's informational
  notice no longer reads as `rate-limited`.
- The page server's route table and its docstring's route list are in path order, one
  route per entry, and the `__all__` of `page`, `pagehandlers` and `queue_store` and the
  own-package imports of `page` and `pagehandlers` are kept one per line in sorted order,
  between `keep-sorted` marks; `tests/test_keep_sorted.py` checks them, and a test holds
  the docstring's list to the table's order. Every route answers as before.
- `cli.VERBS`, the own-package imports of `api`, `cli` and `doctor`, and in the tests
  the verb set of `test_cli.py`, the own-package imports of `test_doctor.py` and
  `test_presets.py` and `LABELS` of `test_catalog_panel.py` are kept one per line in
  sorted order, between `keep-sorted` marks. `LABELS` loses its second, identical
  `settings` entry. Nothing they do changes: verbs keep their `--help` order.
- The scope-leave guard, `launcher.scope-leave`: a turns guard on Claude Code's `Bash`
  and `PowerShell` and Codex's `Bash` that refuses an agent's `systemd-run --user`
  outside a `moxi-*.slice`, `systemctl --user start` of a unit not Moxi's, and `ssh` to
  this machine, saying why and how to keep the work under its memory cap. It reads the
  call's text, the scripts it hands a shell and the script files it runs, three levels
  deep; what it can't read runs. It ships off: the new setting `scope_guard.enabled`
  turns it on.
- The three cache-timer subscriptions (`launcher.recycle-on-expiry`,
  `launcher.compact-before-expiry`, `launcher.keep-warm`) no longer set `requires_env`:
  cache's timer asks about every session it times, and `moxi-launcher-job` decides from
  the launch log whether the session is a launch's and whether that launch wants the
  act. No session's environment is read, so the asks run the same on Linux, macOS and
  Windows, and the `cache-timer` catalog condition no longer needs cache to read session
  environments: keep-warm and recycle on expiry are offered on Windows too. The launcher
  still stamps `MOXI_LAUNCHER_REQUEST`, `MOXI_LAUNCHER_KEEP_WARM` and
  `MOXI_LAUNCHER_RECYCLE_ON_EXPIRY`. The `keep-warm.timer` doctor row loses its `off`
  case; a null from cache's `asking` now means a cache older than this one.
- Each expiry and keep-warm ask falls in one class: an act, a block, a fault or a quiet
  end (`job.ask_class`). It writes its verdict line for an act and a fault at every ask
  and for a block once when it starts (a lasting block folds into one run and writes
  nothing more); a quiet end writes nothing. The new setting `asks.quiet_lines` (default
  off) writes every verdict, for a proof or a diagnosis. An ask logs only warnings and
  errors.
- Asks no longer read a failed read as nothing to do: a launch log that exists and will
  not open ends `unreadable` (only a missing log, or one holding no launch log yet, is
  `not-launched`); cache installed and not loading, or not installed, at a launch that
  wants its act ends `cache-unloadable`; an installed turns that cannot answer for a
  session the log does not hold ends `turns-failed`. An ask exits 1 for a fault, where
  before a fault with no outcome exited 0.

- `moxi launcher queue add --urgent` marks a job urgent: the pick takes it ahead of
  every job in its group that is not urgent, while `queue first` ranks still order the
  jobs inside each group. `--again` copies the mark, and `queue list` and `queue show`
  say `urgent`.
- Rotation entries may select a usage account. Queued launches apply only that harness's
  account home, stamp the account id, use it for room checks, and bracket each run with
  usage's passive job observation. Launcher config refuses the usage state-home locator
  in either relaunch environment list, and the doctor reports usage-store agreement.
  A fork base compares its entry's usage account with its rows, so a base built under one
  account is not forked under another.
- Shown times follow the core time settings: the log, the exit log, the past-sessions
  list, a session's state, holds, the run queue (its page and the fork base's budget
  notice included), `log --machine` and `log --all-machines`, and a launch's name are in
  the shown zone and clock, and `--before` reads back what the formatter prints, in either clock.
- A headless Claude launch with an identity is taken where comms' `HEADLESS` names
  Claude: it runs `moxi comms claude --headless` in turns' Claude host, with no `-p`, and
  a continued or forked one passes `--resume <id>` or `--resume <id> --fork-session` to
  it. With a comms that doesn't name Claude it is refused as before. No code changed:
  the launcher follows comms' list.
- The three startup-screen settings, `startup.trust_dialog`, `startup.dev_channels_dialog`
  and `startup.bypass_warning`, are now the launcher's install questions (`QUESTIONS`),
  asked by `moxi install` under the core's rules, suggesting no, in place of the
  launcher's own setup, which is gone. Each needs slots, so install asks them only with
  slots installed. With no one at the keyboard, an agent's terminal included, install
  now records nothing for them and they wait as install choices on the Settings page,
  counted by the shell's review line; `moxi config answer launcher <key> on|off` answers
  one. A key an earlier install wrote into the config file counts as answered and is not
  asked again. The launcher needs moxi 0.1.12, whose install leaves a question whose
  setting needs an absent module alone.
- The Launcher page is gone: the launcher declares no `page` component, so the band has no
  Launcher entry. Its parts live on Home: launching in the box, its Options and preset
  sheet; the launch log in Home's Launches list; past sessions through `Resume` there (and
  on the Sessions page with sessions); running sessions on Home's Sessions row and the
  modules view's `sessions` block. The page server, every route, and every other
  component stay.
- Without sessions installed, Home's Sessions row's `Open` and the Seat palette's `Open`
  go to the launch's row in Home's Launches list, opened (`#launch-<request id>`), read by
  its id when it is older than the list's first page. `All sessions` goes to turns' Live
  sessions, or with turns not installed either to Home's Launches list, at the new address
  `#launches`; on the phone it is then left out.
- The `sessions` block's heading is plain text, and with nothing running it says to start
  a session from Home's box or with `moxi launcher run`.
- The person-only refusal for Antigravity names Home's box where it named the page.
- Claude launches can set `settings` and `strict_mcp_config` in defaults, presets or
  flags. A launch that writes its own run settings file merges the settings row into it:
  every Claude launch while compaction is off (the default), and a bypass slot launch
  always. A `~` in the row's file name is expanded, and a launch with both the row and a
  passed-on `--settings` is refused. The row shares its name with Antigravity's
  `settings` posture row, so a `[defaults]` `settings` value reaches Antigravity
  launches too, passed as written with no `~` expansion. Codex presets can switch MCP servers off through
  their existing `config` row in interactive, exec and turns-host launches; a Codex
  profile remains refused in host mode because turns' host has no profile flag.

- `moxi launcher queue add` refuses an agent job no rotation entry, in rotation or out of
  it, takes on one of its harnesses (`no-entry-accepts`), naming the entries that take its
  work on another harness; a job only entries out of rotation take is added with a
  warning naming them (`warnings` in `--json`). A job the tick holds `no-entry-accepts`
  is told within 5 minutes, then hourly while it still waits, naming the entries out of
  rotation that would take it, rather than after `queue.stall_notice_minutes`.
- The watch: a second timer, `watch` (`moxi-launcher-watch`, every 5 minutes), declared
  at run time with no switch so a launcher config the gate can't read doesn't stop it.
  With `watch.enabled` on it tells the queue owner and each name in
  `watch.queue_stop_to` once when the queue stops (no tick finished for
  `watch.queue_stop_minutes`, the last `watch.queue_failed_runs` ticks failed or
  couldn't read the config, ticks run while the config holds a value of the wrong type,
  ticks never take the lock, or the queue was switched off after running) and once more when it runs again; and, with rounds installed (the new
  `rounds` extra), tells a round's lead once per cold spell when its launched session
  has been cold for `watch.cold_notice_minutes` with work out; a pass whose cold-lead
  half fails still tells the queue's stop, then exits 1. `moxi launcher watch
  [--dry-run] [--json]` runs one pass; under `--json` its said lines go to stderr, and
  the object's `cold_failed` says why the cold-lead half failed. A tick that takes the queue's lock writes
  `queue-tick.json`. `queue.enabled`'s doc and the doctor's new `queue` row name
  `watch.enabled`.
- Two unanswered inputs after the newest model request of a session or its subagents now
  mark the session stuck, keep only a secrets-redacted pane capture, and stop later expiry
  clears. `relaunch.stuck` ships `off`; `tell` also tells awake directors and the
  operator, and `restart` also starts an outside relaunch. Relaunch notices exclude the
  old live session they describe, try `relaunch.fallback`, and use the operator copy when
  no agent remains. Cold-lead alerts follow the same route and tell whoever can relaunch
  the lead. Doctor warns about a live launch with no awake agent route, and `moxi launcher
  show` lists each operator copy and ring result.
- The launcher now has an outside relaunch job for a stuck Claude slot session. On Linux
  and macOS it checks the recorded process, turns, subagents, recent model requests and
  person use of the pane first. The close gives the root process 10 seconds to end,
  watches for new descendants during that grace, and ends each remaining descendant by
  pid and start time before it replays the launch. Windows holds the run without closing
  anything. A held safety check is told once and retried at most every 5 minutes while the
  session remains stuck. A job that is gone or open past 15 minutes is ended and told by
  the watch even when `watch.enabled` is off.
- An outside relaunch carries `relaunch.pass_env` names from the old process, or from the
  launch's recorded base environment when that process cannot be read. It chooses the
  newest valid self-relaunch handoff, then the seat's waiting handoff, and otherwise
  writes a private pointer handoff. The replacement's first turn says why the launcher
  closed it and points to `moxi sessions read` when sessions is installed. When the old
  session was closed but the replacement did not come up, the launcher tells once and
  starts nothing else in that launch chain until a later model request; the ended run can
  still be repaired with `moxi launcher relaunch --from-record`.
- Automatic context compaction is off by default for launches. Claude gets
  `DISABLE_AUTO_COMPACT=1` plus per-run `autoCompactEnabled: false` and
  `idleCompaction: false` settings. Codex has no true off switch, so each launch uses
  its model's full context window from Codex's models cache and compacts only at the
  window edge. A harness with no known per-run control still launches and warns.
- `compaction.enabled = true` restores every harness's own compaction defaults.
  `recycle_on_expiry = compact` is refused while compaction is off.
- Muse launches now take the compaction setting. Muse has no true off, so with
  compaction off each launch sets `context_compaction.soft_threshold=0.99` and
  `context_compaction.hard_threshold=1.0` with `-c`, in both modes, and Muse compacts
  only at the window's edge. A `config` item, a passed-on `-c` or a passed-on
  `--context-compaction-soft-threshold` or `--context-compaction-hard-threshold` flag
  that sets either key is refused while compaction is off (`compaction-off`). A plain catalog's mode table takes
  `compaction_off` (`args` and `env`) for a harness's per-run control. Grok and
  Antigravity still launch with the "compaction stays on" warning.
- Muse, Grok and Antigravity take more per-launch rows, in presets as in flags. Muse's
  `config` (`--config KEY=VALUE`, repeatable) sets one Muse setting for the run; a key
  held or fenced as a posture row when passed on is refused in the row too, in a preset
  and at launch. Grok takes `disallowed_tools` (`--disallowed-tools`, joined with
  commas), `memory` (off composes `--no-memory`) and `minimal` (`--minimal`). Antigravity's
  `settings` (`--settings`, inline JSON or a file) is a posture row. `config` and
  `disallowed_tools` share their names with Codex's and Claude's rows, so a `[defaults]`
  value for them now reaches Muse and Grok launches too. A shared `config` default that
  contains a Muse-held or posture key is left out of the Muse launch in full, with a
  warning; other shared `config` values still reach Muse.

- A Claude or Codex fork launch, fresh or replayed, carries its parent's session id in
  turns' `FORK_OF_ENV` stamp. A turns without interface 3 gets no stamp, and a resume of
  a fork's row is not stamped again.
- A fork with no hand-off target no longer gets a hand-off paragraph in its first turn:
  the empty `handoff_to` its row stores now reads as no target.
- The launcher can start OpenCode (`--harness opencode`), a plain harness for now: its
  TUI, bare `opencode`, in a terminal or a slot, with no first turn, and `opencode run`
  headless, with the first turn as its message. Its rows are `model`, `agent`,
  `auto_approve` (`--auto`, the permission posture) and, headless only, `variant`,
  `title` and `output_format`. A launch refuses `--pure`, the server's flags,
  `--dir` (it runs in the launch's folder) and OpenCode's own resume and fork flags
  (`--continue`, `--session`, `--fork`), and refuses OpenCode's hidden `--yolo` and
  `--dangerously-skip-permissions` like `auto_approve`. The same refusal applies to every
  key yargs derives from another spelling, including `--dangerouslySkipPermissions`,
  `--mdnsDomain`, `--yolo.x`, `--continue.x`, negated flags, aliases and short groups. A
  TUI launch also refuses a word passed on that OpenCode would read as its project folder,
  or as its `serve`, `web` or `attach` command; a word after a `--` it reads as neither,
  and passes on. A caller's
  `OPENCODE_CONFIG_CONTENT`, `OPENCODE_CONFIG`, `OPENCODE_CONFIG_DIR`,
  `OPENCODE_PERMISSION` and `OPENCODE_PURE` never reach the child.
- The launch defaults' lines and the check's warnings name each harness as its
  harness-table row does ("Claude Code", "OpenCode"), not by its name capitalized.
- A session can be launched on another machine of machines' record: `moxi launcher run
  --machine NAME` hands the launch to the launcher there over ssh (the internal `moxi
  launcher serve`), which launches it as one typed there, headless or in a slot, and
  `--request-id ID` asks again without starting it twice. Its `--declaration ID` is
  checked on this machine and not sent. `show` (with a launch's id), `log` and `signins`
  take `--machine NAME`, and `log --all-machines` lists every machine's launches together,
  each run read on the machine it runs on as the run queue reads it. machines is the new
  `machines` extra.
- `moxi launcher signins` reads whether each harness is installed and signed in with its
  own status command (`[catalog.signin]`); a launch from another machine reads it before
  writing anything, refuses a harness that is missing or signed out there, and on macOS
  starts a harness whose sign-in sits in the login keychain in the desktop session.
- A launch or sign-in read asked from another machine also looks for the harness in the
  folders its installers use (`[catalog.search]`), after `PATH`.

- The `__all__` of `api`, `cli`, `children`, `presets` and `selfrecycle`, the own-package
  imports of `children` and `presets`, and the keyword-only parameters of
  `selfrecycle.missing` and `_cannot` with the arguments of the two `_cannot` calls are
  kept one per line in sorted order,
  between `keep-sorted` marks; `tests/test_keep_sorted.py` checks them. Nothing they do
  changes.
- A child may live with its parent (`lifetime = "with-parent"`, the default), no longer
  refused `not-yet`: a later firing hands the running child its brief through turns as
  its next turn, carrying the firing's invocation when the child reports to its parent,
  and the child's report duty moves to it when that turn starts; a child that reports to
  no one takes the brief as a plain turn. A child whose endpoint can't be reached is ended and launched
  anew. `launch_child` refuses one with no parent (`child-no-parent`). A subagent child
  ends with its round, so one left at `with-parent` is refused `not-yet`: it sets
  `lifetime = "until-report"`.
- A session's start context names each child on for its launch with `trigger = "none"`,
  a line apiece, with `moxi launcher child NAME "<text>"`, the command that starts it.
- `fork.recall_fork` is removed: a launch that carries memory's old recall fork stamp is
  an ordinary launch to park, restore, crash discovery and exit. A caller's child
  launched with no parent counts as a child session there (`fork.child_launch` reads its
  `child` mark as well as `child_of`): park leaves it alone, restore drops its entry and
  crash discovery settles its slot. Park's line for a child reads `a child session, which
  the launcher ends; left alone`.

- Muse can launch in a slot. A slot launch passes Muse's per-run workspace-trust flag,
  so its trust screen does not hold the session or write a saved trust choice; an
  explicit no-trust choice is refused for that target. Grok's startup probe found only
  its nonblocking, off-by-default data-sharing card, which Moxi leaves unanswered.
- Interface 6 adds `fork_points(session_ids)`: each fork's parent session id and when the
  launcher wrote its first launch row (`ForkPoint`), read in one opening of the launch
  log. A resumed fork is followed back to the launch that made it, so it keeps its first
  time; an id that is no fork, no launch holds, or whose first launch the log no longer
  holds answers None.
- Interface 5 adds `launch_child(name, parent=None, text=None)`: a caller with no
  session of its own launches a child preset, its invocation minted and turns' report
  duty stamped with the target `caller`, and reads its checked report with
  `wait_report(request_id, timeout_s=...)` (`passed`, `nothing-found`, `failed`,
  `child-gone` or `pending`) through turns' kept end. A child that reports to its caller
  runs only this way; a fork, or a child that reports to a parent, is refused with no
  parent. Its `[defaults.child.NAME]` turns it on for no launch and changes only the
  keys `launch_child` launches it with.
- Interface 5 adds `alive(session_id)`: whether a session still runs, True or False for
  the launch that holds the id (the newest that resumed it), read from the launch log and
  the process table, and None when no launch holds it.
- A child preset's `headless` target is built: a session child runs in the first place
  of its `target` list that can run here, so `["slot", "headless"]` is a slot where slots
  run and headless elsewhere. A headless child that claimed its turns endpoint gets
  `child.end_grace_s` to end on its own before its process tree is ended; one that never
  claimed it is ended through its process tree at once.
- The launcher ends a process tree with the core's `moxi.proc.end_tree`; its own copy is
  gone.
- Interface 4's headless resume and end are removed: `continue_headless`, `run_log`,
  `end_headless`, `Ended` and `NotHeadless`, and the `headless` module. A caller reads a
  headless child's answer through `launch_child` and `wait_report` instead. Interface 4
  keeps a request's `stamps` (still kept in the launch's values), `turn_result_path`,
  `child_env` and `settable_rows`. `moxi launcher queue remove --end` ends a headless
  run's tree with `queue.end_tree`.
- `GET /api/sessions` accepts `request` alone to return one launch's past-session entry,
  and an opened ended resumable row of Home's Launches list offers `Resume`, opening Home's
  box on that session without launching anything itself.

- The page names launch harnesses from the core harness table.
- Harness homes, home-variable names and user agent folders come from the core harness
  table and placer. Launcher paths now follow `USERPROFILE` when a Windows launch has no
  `HOME`; configured `~` paths follow the launch environment rather than the process.
  Codex sites also expand a quoted `CODEX_HOME="~/x"`, an edge where Codex itself does
  not expand the tilde.
- The doctor warns when a launcher catalog has no harness-table row with a program or
  tool mark, and the shipped catalogs are checked against the core's built-in rows.
- The `subconscious` and `subconscious_route` rows are retired: memory's subconscious is
  its child preset (`--child subconscious`). Setting either row is refused with that
  hint, and a stored launch with one replays without it. A launch no longer stamps
  `MOXI_MEMORY_SUBCONSCIOUS` or `MOXI_MEMORY_SUBCONSCIOUS_ROUTE`, and the `memory` extra
  is gone, since nothing of the launcher needs memory now.


- The trust seed sees a write to `.claude.json` made between its read and its rename by
  the file's bytes as well as its time and size. On Windows two writes in one step of the
  clock (about 15 ms) share a time, so a session's write of the same size was missed and
  the rename overwrote it.
- Every queue terminal, failure, hold, stall and chain notice now goes to comms'
  configured queue owner while retaining a de-duplicated named copy. Queue add accepts
  no named recipient when an owner is configured, and otherwise still refuses it.
- A manual hold writes and attempts an immediate notice and one reminder after the
  existing stall interval. Queue events and Home's queue block expose owner/copy results;
  terminal jobs remain retained while their owner notice is unresolved.
- On Claude Code, a child preset may start `fresh`: a launch of its own into a slot (its
  row's kind reads `child`), on the harness its preset names or its parent's, whose context
  (`none`, the firing `prompt`, or the parent's `recent-turns`) goes ahead of its brief
  under `Context from the session that started you:`. A child may run on the
  `subagent` route through turns' fork request, hold `timed` or not at all with a
  report, deliver `while-running`, place a late report as its `late_report` says, and
  deliver a nothing-found answer. Library: `api.LaunchRequest.child`,
  `firing.launch_subagent`, `firing.fire_one`.
- A subagent child's tool limit is enforced on the subagent by turns' tool-list
  guard, keyed by the fork's agent id; a fresh subagent may set `model`, which its
  spawn runs on. Another catalog row on that route is refused, as a subagent has
  no launch of its own to set it on. Child presets are refused on Codex.
- `moxi launcher child NAME` fires one of this session's children by name.
- The launcher can start Antigravity as bare `agy` in a terminal or slot, only from the
  person's own typed `moxi launcher run --harness antigravity` command or the page's
  Launch button, with nothing sent into the session. Its catalog offers `model`, `effort`,
  `mode`, `terminal_sandbox`, `skip_permissions` and `add_dir`; nothing past those rows
  passes on, and the three permission rows use the posture check. Presets, agents, the
  queue, replays and other start paths are refused. A turns guard refuses an agent tool
  call that would start or drive `agy`, and the doctor warns while Moxi placements remain
  in folders Antigravity reads.
- New optional `profile_dir` (`--profile-dir`) and `usage_state_home`
  (`--usage-state-home`) rows set the selected harness's published profile variable and
  usage's published state root in the launch environment. Both work in presets, replay,
  forks and nested launches; an empty row inherits the caller's value.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- Ending a child because its invocation or parent ended now exits it while its turn is
  still running. Its granted sender remains revoked before the exit starts.
- Crash discovery ends a live child whose parent endpoint is gone. `moxi doctor` also
  warns about such a child and gives its `moxi launcher end-child` repair command.
- A child blocked at its prompt trigger now adds one not-started line, repeats it only
  when the reason changes, and starts no detached firing while that reason holds.
- A child preset is refused at check when `report.references` names a kind that neither
  turns nor an installed module provides.
- `subconscious_route`'s `slot` value is retired, pointing to the subconscious child
  preset (`--child subconscious`), which runs a fork in a slot once tool limits run on
  that harness; a stored launch with it replays with the row unset and a warning. If the
  row and child are both on, both run. The catalog's `when` tables no longer take
  `applies_with`, whose one use was that value. Park and restore describe recall forks
  only as rows left by older launches.
- A fired child launches: the firing forks the parent's session into a slot, its brief
  as the first turn, its child preset's rows over the copied ones and its session name
  `<name>-<parent's session name>`. A child that reports to its parent is first granted
  its sender by comms for the new launch, and the launch stamps turns' report duty with
  the firing's invocation and the grant; a refused grant or a failed launch ends the
  firing `launch-failed`, the grant revoked. A fork no longer takes the parent's
  children. Library: `api.ChildMark`, `ReplayRequest.child`, and `fork.start`'s `child`
  and `brief`.
- A child with `trigger = "prompt-submit"` fires at its parent's prompts: the launcher's
  `prompt` row mints an invocation per firing, answers turns a `Fired` for it, raises the
  prompt bound to the longest hold (`wait_ms`), and starts a detached `moxi launcher fire`
  that ends an earlier child of the same name and builds the brief. An `until-report`
  child ends at its turn's end, its invocation's end and its parent's end (`moxi launcher
  end-child`: its granted sender revoked, then `exit_session`). The launch log (schema
  version 8) records a child's `child_of`, `child` and `lifetime`; park, restore and crash
  discovery leave a child out. A Codex child whose hold cap plus turns' flight bound plus
  1 s reaches Codex's hook limit is refused at check.
- A child preset's `brief_from = "<module>.<name>"` names a brief builder a module
  registers in the `moxi.launcher.briefs` entry point group; one no module registers is
  refused at check. The builder is called with the trigger's facts and bounded by the
  child's hold cap, or 30 seconds; it may decline. Library: `children.build_brief`,
  `children.BriefFacts`, `children.session_name`.
- Tool limits: the `tool_limit` row (`none`, `read-only`, `listed`) and `tool_limit_list`
  (entries `read`, `search`, `edit`, `command:<words>`) limit what a session may do. On
  Claude Code a limit composes `--permission-mode dontAsk` with the allowed tools turns'
  map gives for the list, and stamps the list for turns' tool-list guard; it needs turns.
  An entry outside the form (`tool-list-entry`) or one the harness can't express
  (`tool-list-unmapped`) is refused at check, as is a limit typed beside the rows it
  composes; both forms on Codex are refused `not-yet`. A child that owes a report always
  has `command:moxi turns report` in its list. Library: `moxi_launcher.tool_limit`.
- Run limits: a child preset's `run_limit_s` and `run_limit_calls` rows bound each turn's
  elapsed seconds and admitted tool calls. Zero means no limit of that kind. A Claude
  Code launch stamps either nonzero limit for turns' run-limit guard; a reporting child
  can still run its listed report command after the bound. The rows need turns, and a
  nonzero value on another harness is refused `not-yet`. Library:
  `moxi_launcher.run_limit`.
- Child presets: a `[child.NAME]` table in `presets.toml` saves a session another
  session launches, and a module can ship them in the `moxi.launcher.presets` entry point
  group. A seat, project or `[defaults]` turns one on with a nested
  `[<preset>.child.NAME]` table, a launch with `--child NAME`, and `--leave-out
  child.NAME` takes one out. Every Codex child preset is refused; a child on for Claude
  Code is checked with the launch (`unknown-child`,
  `child-conflict`, `child-key`, `child-fork-row`, `child-needs`, `child-no-parent`,
  `child-no-caller`, `not-yet`) and recorded under `children` in the launch row's values.
  `presets` lists them with where each came from, `presets show child.NAME` shows one
  resolved, and `presets check` checks them. Library: `moxi_launcher.children`.
- Every queue job end, including removal, is now told once to that job's notify name,
  independently of the other jobs in its chain. That notice is the job's only end
  notice: a chain sends no summary of its members' results, and
  `queue_store.last_chain_done` is removed.
- Removed `POST /api/keep-warm` and the `keep-warm-cover` launch-log record. A session is
  kept warm only when its launch has `keep_warm` on. Old cover events stay in the log but
  are no longer read. The running-page data no longer carries `coverable`; `covered`
  remains because it reports whether an enabled launch's next keep-warm ask will nudge.

- `moxi launcher queue first JOB [JOB...]` puts waiting, held or continuing jobs ahead
  of the others in their group, in the order named; `--clear` puts them back in added
  order. The integer `first_rank` key lives in a job's settings with no schema step. The
  pick walks continuations first and then waiting jobs, each by rank and added order.
  `queue list` and `queue show` print positions and whether a job was moved. Their JSON
  includes `position`, `walked` and `moved_first`.
- The launcher has a general `handoff_to` row. Its first turn tells the session where to
  write a hand-off and that the first line is `state: left`, `state: blocked: <why>`, or
  `state: done`. Every queued run gets its own file and reads only what that run wrote:
  the tick clears it before the launch (the job's whole folder on its first run, so a
  reused or swept job's id never carries an old hand-off), and the sweep removes swept
  jobs' folders. The first line is read with or without a UTF-8 byte-order mark.
  `blocked` fails and is told; `left` continues, with three unasked hand-offs in a row
  ending `hand-off-loop`. A wall-clock cut-off's notice adds `, from its hand-off` when
  the run wrote one, and `queue show` prints each run's hand-off file and first line
  (`handoffs` in `--json`).
- A job id must be safe as a folder name on Windows, macOS and Linux: not all dots, not
  ending in a dot, not a Windows device name such as `CON` or `NUL`; a job not yet ended
  holds its id in any case.
- A continuation is a fresh launch with the job's original brief, the last run's written
  hand-off, a new hand-off destination and no declaration. A continuation with no file
  carries no hand-off. One launched again with its request id keeps the hand-off it was
  launched from.
- `queue add --pre-merge REF` is available. Before the first run, the launcher starts one
  `git merge --no-ff --no-commit` with the refs in their given order. Conflicts are left
  for the run; another failure ends the job `pre-merge-failed` and launches nothing.
  Continuations do not merge again. A ref may not start with `-`. With no `--cwd` the
  git check waits for the pick. A merge past 15 minutes is stopped and aborted; one an
  earlier try of the job left in progress is aborted and made again.

- On Windows, a terminal launch runs its composed command unchanged and finds turns'
  Codex host at any depth below the child process it started. This preserves the
  installed environment and a comms identity wrapper while excluding ancestor and
  sibling endpoints.
- `moxi doctor launcher` gains `queue.path`: it warns when a harness in rotation is on your
  terminal's PATH but not on the PATH the queue's timer runs with, and names that system's fix.
- `moxi launcher queue add --command -- ARGV` queues a no-shell command in its working
  folder. Command jobs need no rotation entry, have their own `queue.commands_max` lane
  (default 4), use the headless waiter for logs, PID, exit and process-tree wall clocks,
  and default to `queue.command_wall_clock_s` (14400 seconds). Exit 0 is done; every other
  end fails and tells the notify name. Queue list, show, Home and the launcher page show
  command jobs, and `--again` copies their argv and settings. The program is resolved as
  the child sees it in its working folder when it runs, including relative program paths
  and PATH entries; a missing program fails `not-found`. A command too large for the
  launch log fails `too-large` without stopping later jobs. A `.cmd` or `.bat`
  program refuses `batch-argv` when an argument contains `cmd.exe` syntax, instead of
  allowing that syntax to run, while arguments containing plain spaces remain supported.
  A waiter startup failure fails the launch row too, and a late waiter cannot start the
  command after its job has ended.

- A project preset's next comms name skips a name a live launch of this launcher holds,
  even while comms calls it free, so two launches from one name sequence made one after
  the other (two jobs in one queue tick) take two names; the second no longer picks the
  first's name before its wrapper binds it and fails `already bound`. `presets show`,
  `GET /api/agent-names` and the side sheet count those launches the same way.
- The launcher launches Muse (`--harness muse`), a plain harness from one catalog file,
  `muse.toml`: in the terminal (`muse`, its first turn on the command line) and headless
  (`--target headless`, `muse exec`, its first turn in a run file). A Muse slot launch is
  refused `no-mode`, and on Windows a terminal launch with a brief to `muse.cmd` is
  refused `batch-prompt`. The doctor checks `muse --help` and `muse exec --help`.
  `META_API_KEY` is taken out of a Muse launch's environment and of its doctor help runs.
  A passed-on `--contributor-mode off`, or a `-c`/`--config` key starting `contributor`,
  is refused (`HeldValue`, with the new tables `HELD_VALUES` and `HELD_KEYS`); `--yolo`
  is refused standing in for `disable_approval`; and a `-c` key starting `permissions.`,
  `approval` or `sandbox` is refused standing in for a posture row. A `POSTURE_KEYS` key
  ending in `*` is now a prefix, compared case-blind (`catalog.key_matches`); whole keys
  match as before.
- `show` and `exit-session` take a launch's request id. `exit-session` ends a plain
  harness's launch by its process tree at once, where it was refused `plain-harness`, and
  refuses a non-plain launch with no session id `no-session-id`. `log` and `log --json`
  (`end`) say how a launch's process ended, including the waiter's status or signal.
  `catalog` ends each reason with a full stop and calls a retired row `retired`.
- The page and command-line launch forms leave out `identity`, `scope`, `posture`,
  `instructions` and `instructions_file` for plain harnesses, and `/api/preview` adds
  `removes` for environment variables a launch takes out.
- Home's box opens from an address, `/m/ui/box/<state>/<id>`, and applies no preset
  unless it names a seat's comms name.
  `resume/<session id>` puts the box on that one past session: the text in the box is the
  brief a press sends, and the button resumes the session. A line in the box names the
  session (its harness, where it ran, its comms name, its place and when it last ran),
  and the place, the harness and model chip and Options are shown off, since the press
  sends only the session and the brief. Nothing is sent to `/api/resume` until the
  button, and after a press the button waits for the session to be read again. A
  session the launcher never launched leaves the button off and says `Nothing to
  resume`. `name/<name>` fills the box with that comms name, ready to launch; a name that
  is a seat's identity opens that seat instead, with its preset and place. `project/<key>` puts the line on that project. `GET
  /api/sessions?session=<id>`, asked alone, returns the one past entry that id belongs
  to, or none.
- Home's place menu sorts where a launch can start into tabs by kind: `One-offs`
  (`Scratch`, with notes `+ New inbox folder` and the kept inbox folders, the folders
  launched in, a typed path), `Projects`, `Topics` (projects rows of kind `topic`, with
  notes) and `Agents` (rows of kind `agent`, agent homes only; seats stay in the Seat
  preset palette). Typing searches the open tab, each tab counts its matches, and a
  search with no match names the tabs that have one; on a phone the menu fills the
  screen. The line's word follows the kind (`Project`, `Topic`, `Agent`, `One-off`,
  `Folder`). Picking an agent home sets no seat; one a running launch holds reads
  `running` with `Open`, and a line under the box says so once it is picked. Without
  projects the menu is One-offs' list, with no tabs. The box no longer places projects'
  picker.
- New `inbox` row (`--inbox SLUG`, needs notes): the launch starts in a new notes inbox
  one-off, the folder notes keeps for that slug, made through notes at launch after the
  row is written, so a refused launch leaves none. A bad slug is refused at preview in
  notes' words (`bad-value`); a notes that can't be read refuses `notes-unreadable`. A
  relaunch, recycle or resume starts in the recorded folder and makes no new one. A
  preset may name it as its place. Home's `+ New inbox folder` sets it to a slug made
  from the box's first words after today's date, and a line under the box names the
  folder notes will make. Library: `presets.INBOX`, `presets.PLACE_ROWS`,
  `presets.inbox_dir`, `presets.make_inbox` and `presets.NotesUnreadable`.
- `GET /api/places` gains `listed`, every projects row as `{key, kind, root}` (present
  with projects), `inbox`, notes' inbox one-offs as `{slug, path, modified}` (present
  with notes), and `unread`, null or why either list could not be read, that list then
  empty. `root` and `path` are marked paths.
- Every queued run has a wall-clock bound: a rotation entry's `wall_clock_s` (seconds, 60
  to 86400, default 14400) or the job's `queue add --wall-clock-s`, copied by `--again`.
  The tick passes it on the launch (`LaunchRequest.wall_clock_s`, kept in the row's values
  and never in a replay's), and the headless and slot waiters end the harness's tree at
  it with the tree ender and write the `ended` event with `cause = "wall-clock"`. A tick
  ends a run past its bound whose waiter is gone. The run settles by its hand-off file's
  first line (`state: blocked: <why>` fails before the cut-off outcome and `state: done`
  is `done`), else as a cut-off, `continuing`, told; the new
  setting `queue.wall_clock_cutoffs` (default 3) ends the job `failed`, `wall-clock-loop`,
  at that many cut-offs in a row. A cut-off writes a `cut-off` event naming its reason
  (`limit` or `wall-clock`). `queue show` prints each run's bound, its source and when it
  ends by; `queue list` prints a running job's ends-by. An entry whose preset's
  `run_limit_s` is at or over its bound gets a warning (`wall-clock-under-run-limit`).
  A run's end is its one `ended` event, written by a live process that saw it: a slot
  run's waiter writes one (no status) when it sees the session gone while the slot's tmux
  server answers, and the tick records a slot waiter as it spawns it. A run gone with no
  end and no live waiter, slot included, settles `lost`, not `done`. `queue remove --end`
  keeps a job whose run still runs `running`, ended by hand and holding its folder, until
  the run's end settles it `removed`.
  `--keep-open` is refused `not-yet` for now. The tree ender takes `reap`.
- A slot run whose tmux server went down while its waiter lived settles `lost`, not
  `done`: the waiter writes the end only while slots lists the run's slot with a session
  and not crashed (with no server every registered slot reads `missing`). A slot row that
  recorded no pid has its harness's pid read from the slot's run pane by its waiter, and
  ends only when that pane is seen dead or replaced while the server answers. A launch row
  left `spawning` with no pid for two minutes reads `lost`, so its job no longer keeps its
  place. A tick run by hand with the switch off launches no job again. A job with no
  `--cwd` is held `folder-busy` against the folder its entry's preset resolves to, once
  the walk gives it an entry. Stalls are told only for jobs held by room or an entry, not
  by hand, by an `after` chain or by a busy folder, and count the jobs held behind. usage's
  `room_at` prints as a UTC time, and the limit cut-off notice says when room is expected.
  `queue remove --end` marks the run ended by hand only while the job still runs, so an
  end its waiter settled meanwhile is kept. `queue.on_switch_off` says that running jobs
  finish for now. The launcher needs moxi 0.1.12.

- The run queue runs: the launcher's timer `queue` (`moxi-launcher-queue`, every minute,
  behind `queue.enabled`, with `stop = "process"` so its runs outlive it; announcement
  schema 3) runs one tick under the queue's lock. A tick settles ended runs, launches
  again a job whose launch got no row, sweeps, sends notices, and with the switch on picks
  jobs: the holds before the walk, then the walk over the job's harnesses in its order
  and each harness's rotation entries, with every reason kept in the order met; the
  launch with the stored request id; stalls told once per cause. A queued run's waiter
  settles its own job by the outcomes (`off-branch`, `removed`, `lost`, `done`, a
  cut-off, `exit <n>`); a slot run gets a waiter (`moxi launcher wait --slot`). Notices
  go through comms' shared teller, each once, keyed by the queue event it tells; a send
  the teller ends without a post is a `notice-refused` event; a queue event's `sent_at`
  is now `told`. New: `moxi launcher queue tick` and `queue list`.
- Every headless launch runs under a waiter, a detached launcher process (`moxi launcher
  wait`, internal) that starts the harness as its child, records the harness's pid and
  start time on the row as the headless target did (so every reader of the row's pid sees
  the harness, as before), keeps its own pid in the row's values as `waiter`, and writes
  the run's end as an `ended` event: the exit status, or the signal, and the time. A
  harness the waiter can't start ends the row `failed`, `spawn-failed`. The tree ender
  ends the harness and never the waiter. Library: `store.add_values`.
- Claude's `--max-budget-usd` is a catalog row, `max_budget_usd`, offered in its headless
  mode only. A float row may now ship with an unset default (`""`).
- `moxi launcher queue add` queues a launch: a brief, its text copied in, and the launch's
  settings beside it (`--harness`, `--model`, `--effort`, `--cwd`, `--add-dir`,
  `--target`, `--work`, `--after`, `--one-per`, `--chain`, `--notify`, `--preset`,
  `--max-budget-usd`, `--keep-open`, `--again`, `--declaration`), each checked at add
  with nothing written on a refusal. `--harness` takes the harnesses a job may run on in
  the order it prefers them (`claude,codex`), or `any`; each typed row is checked on every
  harness the job may run on (for `any`, each with an entry in rotation that takes its
  work) and refused naming the harness that lacks or refuses it; `--model` and `--preset`
  take a one-harness list (`needs-one-harness`). `--after` binds to the job holding the
  id then; `--again` copies an ended job under the flags given, its harness list
  included. The run limit is refused for now (`not-yet`). `queue show`, `hold`, `release`
  and `remove` (with
  `--end` for a running job) act on one job.
- The declare guard covers a queued launch too: an agent's `moxi launcher queue add` (or
  `launcher queue add`) with no `--declaration` is refused as a bare `launcher run` is.
- The launch log keeps a run queue (schema version 7): `queue_jobs`, one row per queued job
  with its settings, brief, state and runs, and `queue_events`, what happened to each job,
  its notices among them. Ended jobs and their events are swept after `queue.keep_days`
  (default 90). `moxi launcher log --table queue` lists the events, newest first. New
  settings: `queue.enabled` (the queue's switch, off), `queue.on_switch_off` (`wrap` or
  `finish`), `queue.stall_notice_minutes` (60), `queue.keep_days` and
  `queue.notify_default`.
- `presets.toml` takes a fourth table kind, `[rotation.NAME]`: a harness that takes queued
  work and on what terms (`harness`, `in_rotation`, `preset`, `off_posture`,
  `max_running`, `accepts`, `target`, and the limit rule `limit`, whose shape is usage's).
  `moxi launcher presets set rotation NAME KEY=VALUE ...` and `presets remove rotation
  NAME` write one through the presets file's locked writer (`limit.marks='[...]'`,
  `limit.wrap_marks='[...]'`, `limit.when_unknown=wait|go`); `presets list`, `show
  rotation.NAME` and `check` show and check them. A harness whose catalog says
  `launched_by = "person"` is refused `person-only`. A limit rule is checked and asked
  through usage's room interface; usage missing reads `usage-missing` (no room for an
  entry with a rule), and a call that raises or takes past 10 s `usage-error`.
- The launcher launches Grok (`--harness grok`), the first plain harness: one catalog
  file, `grok.toml`, read by a general composer (`compose.plain`) that any harness whose
  `[catalog]` says `composer = "plain"` uses. A plain launch picks its mode by target,
  puts its first turn on the command line or in a run file, `<id>.brief.md` (0600, swept
  with the run log), refuses a comms name, director, scope, start posture and standing
  instructions (`not-carried`), mints no session id, and starts no turns host.
  `Composition` gains `unset_env` (the catalog's `env_remove`, dropped from the child's
  environment after the scrub and shown on `preview`'s new `removes:` line and in
  `--json`) and `brief_file`. Resume, fork, relaunch, `continue_headless`,
  keep-warm and clear-expired refuse a plain launch (`plain-harness`), and park leaves
  one alone. A first turn on the command line of a command found as a `.cmd` or `.bat`
  file is refused (`batch-prompt`). Grok shares Claude's `permission_mode`;
  `--always-approve`, `--yolo` and its allow-rule flags are refused when passed on, and
  `GROK_SANDBOX` is taken out of a Grok launch's environment. Grok's `subagents` row is
  on by default; `--no-subagents` turns it off and composes Grok's `--no-subagents`. A
  catalog row may name its `unset` value (an int or a float row, or `true` on a bool row
  whose flag turns a thing off), which composes no flag. The doctor's `off` line names
  the command, its help runs leave out the catalog's `env_remove` names, and its warn
  hint says an unknown flag is refused for a harness that passes nothing on. `moxi
  launcher catalog grok` marks the launcher rows a Grok launch doesn't take, each with
  why, and `moxi launcher catalog` names them under `grok`; `catalog.describe` takes a
  `harness`. `pagehandlers.DEFAULT_HARNESSES` is now `default_harnesses()`, and
  `defaults.BOTH` is `defaults.read_by(harnesses)`.

- Changed for users: a `[defaults] permission_mode` that Grok's row refuses, such as
  `manual`, now refuses every launch of every harness, Claude and Codex included, until
  it is changed, and `moxi config set` refuses it, as any `[defaults]` value a harness's
  row refuses does. A `[defaults] model` or `effort` now reaches Grok launches by the
  shared row name: `model = "opus"` composes `-m opus`, and `effort` is passed on as
  `--reasoning-effort` unchecked.

- Home draws a project preset's names with comms installed: the Project palette's new
  `Next name` column says `next <name>` on each row, and while a project preset is applied
  and the button names its name, a Names line under the box lists the preset's names in
  order (`kestrel-lead running · kestrel-helper next · then kestrel-worker-1`). A seat whose
  identity comms says a live session holds, with no launch of the launcher holding it, now
  reads `running` in the Seat palette and on its seat line, saying a session this launcher
  did not start holds it, with no `Launch`, and counts among the running seats. With
  sessions installed too, its `Open` goes to that session on the Sessions page, read from
  comms' roster as comms' own page reads it; otherwise it has no `Open`.
  Without comms none of this is drawn.
- A fresh launch of a project preset that sets no `identity` now picks its comms name from
  the project's name sequence (`agent_names`): the project's first name (an `agent`
  project's own key, else its `lead`, else `<project key>-lead`), then its associated
  agents in projects' order or `<stem>-helper`, then `<stem>-worker-1`, `-worker-2` and on
  indefinitely, where `<stem>` cuts a trailing `-lead`. A project preset with no project
  uses its own name as the stem; one that sets `identity` has no sequence, and `moxi
  launcher presets check` warns (`turns-off-sequence`) that it turns the sequence off.
  Without comms installed there is no sequence and the session-name template names the
  session as before.
- `presets.resolve` fills the sequence's next free name into `identity` (recorded as
  `filled`) after checking comms (`identity.check`) in the scope the launch binds it in
  (the scope typed, else the preset's, else `[defaults]`'s, else global), falling back to
  the launcher's own live launches when comms does not answer. When `mode_of` refuses a
  launch under that name (such as Codex without turns' Codex host or a headless Claude
  launch), no name is filled and the preview carries a warning saying why. Replays
  (relaunch, recycle and resume) keep the name their row bound.
- `POST /api/preview` now returns `identity` (the bare name the ticket signs), `scope` (the
  comms scope it binds in, null for global) and `identity_filled`, signs a sequence-filled
  identity into the launch ticket (sent back in `values` and `filled`), and appends
  `--identity <name>` to copied terminal commands. A bind that meets a taken name since the
  preview refuses with comms' words and the hint `preview again for the next free name`
  without substituting another name. `moxi launcher preview` prints the resolved identity
  (`name@scope` outside the global scope; `--json` gives `identity` and `scope` apart),
  and `moxi launcher presets show` prints a project preset's names.
- New `GET /api/agent-names` route returning each project preset's sequence in order
  through one free name past the next (`running`, `taken`, `next`, `then`) with each
  entry's source (`lead`, `associated`, `pattern`), and each seat preset's held state
  (`running`, `taken`, `free`), each name read in the scope its launch binds it in (the
  preset's, else `[defaults]`'s), from one comms read bounded at 2 s (falling back to the
  launcher's own live launches with `checked: false` when comms does not answer, and
  answering no names without comms). Asked with `project=KEY` and `name=NAME`, either or
  both, it answers `asked` instead: the names of a project preset as the side sheet has
  it, saved or not, through its first name and every associated agent, the pattern's
  first name after them, and on through `then` (a free name past `then` reads `free`),
  with the key of the project they come from (null when the preset names none or
  projects doesn't know it).
- Home's launch button labels itself from `/api/agent-names` when a project preset is
  applied (`Launch <name>`), suppresses `/api/last` comms identity fill while a project
  preset is applied, and stops without launching when `/api/preview` shifts to another
  name, relabeling the button (`<was> was taken · Launch <now>`, or `Name changed from
  <was> · Launch <now>` when the preview's name comes before the promised one) for a
  second press. When the preview fills no name (a launch that can't run under one here),
  the box stops the same way and the button names none, with the preview's warning under
  it. A preset's names follow the preset, not a folder picked for one launch. The
  shared preview renderer (`preview.ts`) draws the preview's resolved comms identity for
  every page that uses it.
- New `connector` extra: the launcher gives the `work` section of the connector's
  `startup` tool, which tells a new chat in the Claude apps which agent sessions run now,
  in which projects, each line through secrets' chat redaction. It serves no tools. The
  extra brings the new `secrets` extra with it; while secrets can't redact the section
  is off and the provider's `redaction` row says why. See "In the Claude apps" in the
  README.
- A seat or project preset can be written without editing `presets.toml` by hand. `moxi
  launcher presets set seat|project NAME ROW=VALUE ... [--unset ROW ...]` writes the rows
  given to one preset, making it when the file lacks it, and removes the rows `--unset`
  names; `moxi launcher presets remove seat|project NAME` takes one out. Both take
  `--json`. The page server's `POST /api/preset` and `POST /api/preset-remove` do the
  same for the page, refusing `preset-changed`, with the rows that differ, a save over a
  table changed in the file since the page read it, and `preset-exists` a new preset
  whose name is taken; a save can rename a preset and start a new one from another's own
  rows. A preset holds only the rows set in it: nothing from `[defaults]` or the shipped
  values is copied in. The new table is checked as `presets check` checks a preset, and
  an error refuses the save with nothing written. Every other byte of the file is kept,
  an inline brief or instructions among them. Library: `presets.save`,
  `presets.remove`, `presets.check_preset` and `presets.spelling`.
- Home's box edits a preset in a side sheet. `Edit` on the active row of a palette, and
  `e` while its find field is empty, open the sheet on that preset. `+ New project
  preset` and `+ New seat preset` open it for a new one of that kind. The sheet draws a
  Preset group first (the name, the project, a seat's home and its comms identity, and
  `Start from` on a new preset, which copies your defaults or another preset of the same
  kind) and then every catalog row of the preset's harness. A row your defaults or the
  preset set says so under the row, and a row the preset sets offers `Clear`. `Save
  preset` and `Create preset` call `POST /api/preset` and show a refusal under the row
  it names; a table that changed in the file since the sheet opened is `preset-changed`,
  with `Reopen`. `Remove` asks once, then calls `POST /api/preset-remove`. Where
  projects is installed, a project preset shows its agent names as a line, from
  `/api/agent-names` for the preset as the sheet has it, saved or not: the project's
  lead and every associated agent and the pattern's next name, each marked running,
  taken or next, then `…`, with `from the project` when the names come from a project
  projects knows.
  Opening the sheet
  closes Options, and the reverse. On a narrow page the sheet fills the screen.
- The side sheet takes the focus as it opens, and again at `Reopen`, until its name
  field takes it once the preset's form is read. An Escape pressed while the form is
  still on its way closes the sheet; before, it was lost and the sheet stayed open.
- The lines under Home's box separate a label from the text after it with a space, so
  the two are not read as one word.
- A launched session's identity lines are reordered so its system prompt caches across
  launches. The session id and the start posture, which change at each launch, moved out
  of the identity block into new closing lines, `--- THIS LAUNCH (new at each launch)
  ---`: in Claude's prompt file they now come after the seat's instructions, so two
  launches of one seat share every byte before them. A Codex seat's start context puts
  them right after the identity block, ahead of the instructions, where turns' cut can't
  drop them. `identity_block` no longer takes `session_id` or `posture`; the new
  `launch_lines` builds the closing lines, and `seat_text` takes them third.
- A slot launch that names no slot, when slots made a new slot for it because none was
  free, says so on its line ("made slot N: no slot was free"), even when the launch
  then fails in it, records a `slot-made`
  event with the number, and carries `slot_made: true` (false otherwise) on
  `LaunchResult`, in `resume --json` and `fork --json`, and in the page's answer for
  that launch; the page's follow line and Home's started line say it too. The `slots`
  extra needs moxi-slots 0.1.2, whose `Placed.made_new` this reads.
- comms' send to a cold session now names the call that reaches it: the launcher answers
  comms' new `moxi.comms.hold_lines` group (`notices.hold_line`) with "To reach it now,
  relaunch it fresh from its handoff: moxi launcher relaunch <name>." when the sender is
  one of the directors (the launch's own or the box's policy directors) of the live
  launch holding the cold session, and with nothing otherwise. It reads the launch log
  once per cold recipient and writes nothing.
- Every launcher module imports on its own, in any order: `parks` reaches `fork` only when
  it reads a launch, which ends the import cycle that made `import moxi_launcher.keepwarm`
  or `moxi_launcher.relaunch` fail when imported first.
- Opening the launch log only to read it (`store.connect(create=False)`) no longer
  creates its tables in an empty file: a file that holds no launch log yet raises
  `StoreError`, as a missing one does, and is left as it was. Every reader treats that as
  no launch log. A log at an older schema version is still brought up to date.
- `moxi config set` and the launch defaults writer no longer crash on a valid
  `presets.toml` whose `[defaults.<name>]` table comes before `[defaults]`: the value is
  written under `[defaults]`, and the file keeps its order and comments.
- `Keep warm` is gone from Home's Sessions row: a waiting session nothing keeps warm is a
  plain warning with `Open` alone, and keep-warm is set at launch. `POST /api/keep-warm`
  stays; no page calls it.
- Home has a Launches row, last of its rows and always open under its own heading with
  today's count and `All launches`: the newest launches, each with its time, name,
  preset, harness, model, effort and state, a failed one's reason under it, and opened,
  where it ran, its folder, its request id and its live state.
  `All launches` reads older pages in place, and `#launch-<request id>` on Home opens one
  launch. The phone's Home has no such row. The row is bare (Home draws no line for it),
  so the `ui` extra asks for moxi-ui 0.2.9 or later, the first to read `bare`.
- Each row of `GET /api/launches` and the topic `launches` carries `name`, `model` and
  `effort`.
- Home's lines for a launch that is late or no longer watched link to its row in Home's
  Launches list, in place of the launcher's page.
- The `lead_fleet` row (`--lead-fleet`, off by default, needs turns and fleet) stamps
  `MOXI_FLEET_LEAD=1`, the variable fleet's API names, so fleet's start row makes the
  session the fleet lead. A relaunch and a resume keep it; a fork drops it. A new extra,
  `fleet`, installs moxi-fleet; without fleet the row is not offered. The page draws the
  row under the seat's Role.
- New `moxi launcher declare NAME --owner OWNER --kind lead|one-off [--approved POINTER]
  [--json]`, the step an agent runs before it launches another agent. It prints the
  name's comms state, whether a seat of that name is in `presets.toml` and whether any
  launch has used it, an owner line (hand the work over when the owner runs and is not
  NAME), the kind, the lines of the new setting `declare.rules`, and the mark,
  `--declaration ID`. It refuses, recording nothing, a held, reserved or retired name and
  an owner no one knows (exit 3), and a comms daemon that can't be asked (exit 75). Each
  declaration is a row of the new `declarations` table, listed by `moxi launcher log
  --table declarations`; `records.keep_days` prunes the ones no launch used.
- New `moxi launcher run --declaration ID`. A launch given one checks it before its row is
  written and refuses `declaration-unknown`, `declaration-used` or
  `declaration-other-name` (exit 3, nothing written); a good one is used in the same write
  as the launch's row, so one declaration makes one launch.
- New setting `declare.new_name` (`note`, the default, or `approval`): what `declare`
  does with a name no launch has used. `note` gives the mark with a `note:` line;
  `approval` gives it only with `--approved POINTER` (`comms:<id>` or `<session>@<UTC
  time>`) and refuses the name without one. The step checks only the pointer's shape and
  keeps it on the declaration; it doesn't check that anyone agreed. A pointer of another
  shape exits 2.
- A second turns guard, `launcher.declare`: with the new setting `declare_guard.enabled`
  (off by default), an agent's `moxi launcher run` or `launcher run` without
  `--declaration` is refused, naming `moxi launcher declare`. Where comms isn't installed
  it lets every call through.
- The launch log moves to schema version 6: the `declarations` table, and a launch row's
  `declaration`.
- Home's box has two preset triggers in place of the one `Preset` menu: `Project preset`
  opens a palette of the project presets, sorted by project and then by name, and `Seat
  preset` a palette of the seats, each running seat marked with an `Open`. A palette
  finds as you type, moves with the arrow keys, picks with Enter and launches a row with
  Shift+Enter or its `Launch`; a preset with an error reads `needs a fix`, and the presets
  file's problems show at its foot. A picked seat gets a line under the box saying whether
  and where it runs. On a phone a palette fills the screen.
- A preset applies only when picked: picking a project on Home's line, or opening Home on
  one, no longer applies that project's preset. The Projects page's `Launch` line now
  names the project's presets by name (`presets atlas-api, atlas-api-review`) and no
  longer reads `/api/catalog`.
- `/api/running` gives each entry `seat`, the name of the seat preset the launch was made
  from, or null.
- A relaunch goes past a subagent turns judged stale, with no flag: such an entry is
  listed `idle` with its last write, and holds nothing. The run records each one it went
  past as a `passed-stale` event (`id`, `description`, `last_write_at`, `why`), at a
  director's call and in a self relaunch's wait, once per entry per run; `--status` and
  `show` list them with the run's other events. New `quiet.passed_stale`,
  `quiet.passed_detail` and `Reading.passed_stale`.
- A director's call held only by waiting subagents that turns' endpoint offers to judge
  but could not (`Agents.judged` false: it knows no transcript for the session) is
  refused `unjudged`, exit 3, since trying again won't help; `old-endpoint` stays for an
  endpoint with no judgment. A list turns could not judge holds with words that say so,
  and never with the keep-warm line. The refusal and the held words count the same
  entries: the waiting subagents turns could not judge, never a fork
  (`quiet.unjudged_waiting`). `quiet.Hold` gains `case` (`incomplete`, `unjudged`), and
  `quiet.judged(agents)` reads the mark, true from an older turns.
- Every relaunch refusal and held call names a next step, and none is to wake the
  session or ask anyone to. A director's held call reads `held: <word>: <detail>;
  nothing was done. Next: <step>` (it used to end "try again later"), with the step by
  the hold's word and case (`relaunch.held_next`, `HELD_NEXT`), and `--json` carries
  `next`. A run that ended `held` or `not-exited` says its next step on its `--status`
  line (`relaunch.run_next`). Where the caller can't fix it (`old-endpoint`,
  `unjudged`, `no-slots`, `no-exit`, a launch never claimed or served by another
  endpoint, a read that keeps failing), the step is to send the words, with the session
  or run id, to the launcher's owner (`relaunch.OWNER`; `OWNER_DOCTOR` adds `moxi
  doctor`'s output). `not-director` says to ask a director. The step for subagents at
  work says "Don't message the session or end its shells: either wakes it", and their
  held words no longer say it too; the step for a list read only in part says it as
  well. An exit-session held by subagents ends its line with the relaunch's step for the
  same list, with the exit to run again (`relaunch.subagents_next`, `exits.held_next`,
  `next` in `--json`).
- Interface 4, for a caller that runs its own headless agents: a `LaunchRequest`'s
  `stamps` (a fork's rule), kept in the launch's values; `continue_headless`, a headless
  resume that replays the stored values and stamps, launched by `by` (the caller's
  identity when left out); `run_log`, a launch's run log; and
  `end_headless`, which ends a headless launch's whole process tree on every system and
  leaves a pid whose start time no longer matches. Two reads that start nothing come with
  it: `child_env`, the environment a launch's harness would get, and `settable_rows`,
  every row a request may type or leave out.
- Home's button menu ends in `Preview`: it previews the launch the button would start and
  shows the page's whole preview under the box, with `Launch` while the preview holds a
  ticket and the request is unchanged. The page and Home draw the preview from one file,
  `web/src/preview.ts`.
- A brief your `[defaults]` or the applied preset writes inline is named on a line under
  Home's box, with `Send it too`, which sends it with a launch from an empty box.
- A handoff waits until its seat takes it. A seat's start no longer marks the handoff it
  points to as picked, so the pointer comes back at every start until the handoff is
  taken, given to a launch, or a newer one of the key is. The pointer now ends "then run:
  moxi launcher handoff take <path>". A handoff an older launcher marked as shown stays
  picked.
- The handoff lines show after a `/clear` too (a compaction still shows nothing). A
  launched session keeps its claim across the clear, so it is pointed to its own handoff.
- New `moxi launcher handoff take [FILE] [--key KEY] [--json]` records a handoff as taken:
  this session's waiting one with no FILE. It refuses, writing nothing, with no key, with
  nothing waiting, and for a FILE that is missing, named for another key, or outside the
  session's handoff folder unless `--key` names its key. A session the launcher didn't
  start reads the handoff folder of the folder it started in, where turns knows it,
  so a `cd` after the start doesn't refuse the pointer's own command. The pointer's
  command quotes a path that needs it.
- The launch log moves to schema version 5: the `picks` table is rebuilt so a pick may be
  `taken`, keeping every row.
- Each entry of `/api/running` and of the `running` topic carries `next_keep_alive_at`:
  when keep-warm's next nudge is due, `cache.until` less 900 s (`keepwarm.OPEN_S`), the
  moment keep-warm's window opens, as a UTC time in whole seconds with `Z`. It is set only
  while `covered` is true and null otherwise, and a time already past means the timer's
  next ask nudges. It carries no mark, so the phone's gateway sends it as it is.
  `keepwarm.window_opens(expires_at)` gives that moment for any expiry.
- Each entry of `/api/running` and of the `running` topic carries `model` and `effort`:
  the values the launch's row records, spelled as the command line spells them, null
  where the launch set none. Both are plain strings with no mark, so the phone's gateway
  sends them as they are. `running()`'s `Running` carries them too, None by default.
- The launch defaults, `[defaults]` of `presets.toml`, are a table `moxi config` shows and
  changes (`CONFIG_TABLES`, `moxi_launcher.defaults`): `moxi config launcher show` lists
  them as `defaults.<row>`, and `moxi config set launcher defaults.<row> VALUE` and
  `unset` write one key, keeping every other byte of the file. The Settings page shows
  them as the `Launch defaults` block. The rows are those a launch on this machine takes;
  keys launches refuse or leave out are listed first, under `needs a fix`, to be cleared.
  A write is refused only by the row's own check (its type, the values offered here, a
  refused, unknown or retired name or value) or a file that can't be read; a value that
  fails only on some launches is written, and the row carries the launcher's words for
  it. A key held for a row this machine doesn't offer is kept and not listed. `moxi
  config unset` prints the lines the table still carries. Needs `moxi>=0.1.11` for `moxi
  config` to reach the table; an older core ignores it.
- `moxi launcher presets check` warns, at `defaults`, of what a launch of either harness
  with no preset and nothing typed meets from `[defaults]`: a rule between rows that
  refuses it, or a self-relaunch item that a `recycle_at_limit = "relaunch"` fails before
  the launch has a folder (the harness, a slot target, slots running here, scratch).
- On the Projects page, each running session's line in the opened project's `Sessions`
  row says it runs (`runs`) and its `last active` part that it holds only while the
  session is not in a turn (`idle_only`), so the page can join turns' `working` there.
  The component reads nothing new.
- `recycle_on_expiry = compact` compacts the session shortly before its cache expires,
  no longer after: inside a window from 360 s before the expiry (where keep-warm's
  shuts) to 60 s before it, counted on cache's age plus the last response's length
  (cache's `response_s`), while cache reads it warm, it is quiet and nothing is at work
  by keep-warm's reading (live subagents, the chain's open holds, directed agents),
  whether or not keep-warm is on. An open hold now stops a compact as it stops a clear.
  It compacts at most once in an idle stretch, read from the compact runs of the
  launch's chain, and reads cache again after its run is written, right before it acts.
  A lifetime of 360 s or less has no window. cache's timer asks through a new
  subscription, `launcher.compact-before-expiry`, every 60 s in the window; the
  `launcher.recycle-on-expiry` subscription now asks only sessions stamped `clear`. A
  cache older than 0.1.7 gives no `response_s`, and a compact ask then ends quietly
  `unreadable`.
- keep-warm reads cache again after its run is written and drops the nudge, quietly
  `outside`, once the window has shut, so on one cache clock no nudge comes after the
  compact's window opens.
- The launcher no longer compacts a session at its context limit. `recycle_at_limit`
  takes `off` and `relaunch`; `compact` and the `limit_at` row are retired, refused when
  typed or set by a preset and left out with a warning from `[defaults]`.
  `recycle.limit_wait_s` is retired and left out with a warning. A replay of a launch
  recorded with `compact` runs `off`, with a warning. Pending compacts and open limit
  compacts are ended by the store's prune, and `moxi-launcher-job compact` is a stub
  that ends its run `failed` (`retired`). A relaunch launch grants turns `exit` alone.
- `moxi launcher show` and Home show a relaunch launch's mark again, read from its
  `warn_at` (`at limit relaunch (2x)`), and show a launch recorded with `compact` as
  `compact (no longer acts)`.
- The `cache` extra now needs `moxi-cache>=0.1.7`, the first cache whose clock carries
  `response_s`.
- The launcher needs moxi 0.1.11 or later: its settings mark the retired
  `recycle.limit_wait_s` `left_out`, a field an older core refuses.
- A director's relaunch always carries a handoff, the new session's first turn as a self
  relaunch's is: `moxi launcher relaunch SESSION_ID|IDENTITY --handoff FILE`, else the
  seat's newest waiting handoff written since the old session began, checked against the
  relaunched session's launch; with neither it is refused `handoff`. The new session
  starts `relaunched`, stamped `MOXI_LAUNCHER_RELAUNCH`, and the line after its header
  names the old session and whether it went cold or could not take a message, with `moxi
  sessions read` for it when sessions is installed.
- A director's call held by subagents names each one, with how long ago it last wrote and
  when it would read stale, and says that a message or ending its shells would wake the
  session and whether keep-warm was on for it. One held only by subagents listed waiting,
  on a session whose turns endpoint doesn't judge stale ones (`stale-agents`), is refused
  `old-endpoint`, exit 3, since trying again won't help.
- A relaunch run follows its session to a new turns endpoint. Claude Code replaces a
  session's endpoint when its plugins reload, and applies a pending reload as a turn
  ends, the moment a self relaunch's wait releases; the run used to send its exit to the
  old endpoint, read `gone`, and end `not-exited` (`no-dialog`). A Claude launch's run
  that meets its endpoint gone at the exit, at the end of its wait's watch, or before
  its closing note, while the launch's own `claude` still runs, looks the session up
  again for up to 5 s and goes on with the new endpoint, writing a `moved` event: the
  exit waits again for a fresh turn number (a director's run reads it from the new
  endpoint, whose count restarts), the wait waits on, the note reaches the session. A run
  moves at most 3 times. With `claude` ended, nothing found in time or another harness,
  it goes on as before. `exit-session` is unchanged.
- A launch records the session bus address (`DBUS_SESSION_BUS_ADDRESS`) with its base
  environment when it has one, and a relaunch restores it, so a relaunched seat and the
  jobs it starts can still reach the system keychain on Linux. The replaying process's
  own address wins when it has one, since the address can change at each login.
  Elsewhere the name is absent and nothing changes. A seat already relaunched without it
  gets it back at its next launch or relaunch from a process that has it.
- The wake guard `launcher.wake` (turns' guard, on where cache runs; `wake_guard.enabled`
  turns it off) refuses a shell call that would end a process under another live session
  whose cache reads cold, and names a relaunch command for each such session. It reads
  the call through turns' shell reader: every command `read_shell` gives, each
  substitution's text, and each script `shell_scripts` finds handed to a shell (a `-c`,
  `-Command` or `/c` argument, a heredoc or here-string, literal text piped in), three
  shells deep at most; what the reader doesn't read goes through. It resolves `kill`,
  `pkill`, `killall` (macOS's `-m` as a pattern), `pgrep`/`pidof` substitutions,
  `pgrep | xargs kill`, `taskkill` (`/PID`, `/IM`, and Git Bash's `//PID`, `//IM`) and
  PowerShell's `Stop-Process` (its `-Id:211` and `-Name:x` forms too, and on the right of
  an assignment, `$null = Stop-Process ...`); a redirection is no target, and a `${...}`
  default bash splits gives the words bash gives (`kill ${x:- 211 }`). On Windows a Codex
  shell call is read as PowerShell, and Git Bash's `kill`, `pkill` and `killall`, which
  take the MSYS runtime's pids, are let through unjudged. Without turns, or with a turns
  that has no shell reader, it resolves no target and every call goes through. The
  `turns` extra asks for moxi-turns 0.2.9 or later.
- The `stop_at` row (needs usage, turns and slots; unset unless set) sets a hard stop past
  the relaunch line, a multiple `<k>x` such as `2.5x`. It is taken only on a launch that
  relaunches itself and is warned at a `warn_at` mark below it. A `stop_at` typed or set
  by the preset is refused (`stop-mark`, exit 3) off the `<k>x` form, on a launch with no
  `warn_at` mark (set `warn_at` first), at or below `warn_at`, or on a launch that can't
  relaunch itself; one from `[defaults]` is left out of a launch that can't relaunch
  itself, with a warning. `presets check` flags a preset whose `stop_at` has no
  `warn_at` mark under it or is not past it, and warns of one on a launch it can show
  can't relaunch itself (`recycle_at_limit` not `relaunch`, a Codex preset, a scratch
  folder); the handoff folder is left to the launch. A `[defaults]` `stop_at` is left
  out of what `presets check` tests for a launch it can show can't relaunch itself, as
  the launch leaves it out, so a Codex preset or a launch with no preset that has no
  `warn_at` mark is not flagged for it. Beside a `[defaults]`
  `recycle_at_limit = compact`, which the launch holds `off`, a stop is refused or left
  out as on any launch that can't relaunch itself, and `presets check` names it the same
  way. A launch with a stop stamps
  `MOXI_USAGE_STOP_AT` and `MOXI_USAGE_STOP_HANDOFFS` (its handoff folder) through usage's
  interface 3, and both join the stamps a launch from inside a session scrubs.
- The `subconscious` row (`off`, `automatic`, `on-demand`; needs turns and memory) turns
  memory's subconscious on for one launch, or for every launch of a preset that sets it:
  a launch with it on stamps the mode under memory's `SUBCONSCIOUS_ENV`, read from
  memory's API. A fork drops it. memory joins the optional links, with a `memory` extra.
- The `subconscious_route` row (`subagent`, the default, or `slot`; needs turns and
  memory, and for `slot` with the subconscious on, slots, comms and tmux slots that run
  here) picks where a launch's recalls run, stamped beside the mode under memory's
  `SUBCONSCIOUS_ROUTE_ENV`; nothing is stamped with the subconscious off. On Codex only
  `slot` runs a recall: a Codex launch on `subagent` is accepted and has the
  subconscious off at run time, which memory's log and doctor say. A fork drops it.
- A value's `when` table in a catalog takes `applies_with`, another launcher row: the
  value's needs hold only while that row is set off its default. `subconscious_route`'s
  `slot` applies with `subconscious`, so a route set in `[defaults]` or a seat preset
  doesn't refuse a launch with the subconscious off where slots or comms are missing.
- A recall's slot fork, a launch whose recorded environment carries memory's
  `SUBCONSCIOUS_FORK_ENV`, is memory's to end: park lists it `a recall's fork, which
  memory ends; left alone` and neither exits nor reserves its slot, crash discovery
  settles its slot rather than reserving it, and restore drops an entry made for one
  before this, releasing its slot, without counting it against the exit status.
- A headless launch with an identity keeps `keep_warm = "on"`, with no warning, as any
  other launch does. A nudge is a turn, which starts the exit rule's `idle=` count again,
  so the session ends by its rule once keep-warm stops nudging. `recycle_on_expiry` is
  still left out there with its warning.
- An open hold is work out wherever a live subagent or a directed agent at work is. Home's
  Sessions row reads a session with neither, but holds of its chain open, as waiting on
  them (`waits` kind `holds`, `waiting on 1 open hold`, `kept warm while 1 hold is
  open`), and offers `Keep warm` at its cap; the press counts those holds as work out
  (read as if cover had just been set) and records cover with that wait. A refused
  press with nobody at work now says no hold is open either.
- `moxi launcher show` reads keep-warm off wherever keep-warm can't act on this install
  (`keepwarm.can_act`: the `keep_warm` row isn't offered, with turns or cache missing or
  where cache can't read a session's environment), as the stamp and the start text's
  `keep warm:` line already do.
- The director case no longer needs cover: every ask about a launch keep-warm is on for
  that doesn't nudge for a subagent reads the agents the session directs (the join,
  within 20 s), and with comms absent nobody is directed. A join or agent list not read
  whole, with no case found, ends the ask `unreadable`, quietly.
- Holds are taken and read wherever keep-warm is on, cover included: a launch made with
  `keep_warm` off takes holds while its session is covered, the hold verbs work
  there, `show` lists them, and an open hold keeps the cover as work out does.
- Home's Sessions row and the `Keep warm` press read the agents a session directs
  wherever keep-warm's ask would (`keepwarm.joins`): unless a live subagent's case is
  under its cap. A session whose subagent nudges are spent while an agent it directs
  works reads `kept warm`, and a press there is answered, as the ask nudges it.
- The start text's `keep warm:` line no longer asks for a hold per piece of work: it says
  subagents and directed agents at work keep the session warm, and that a hold covers
  other work.
- A run of nudges counts each case apart, by the word each nudge ended with: the subagent
  case up to `keep_warm.subagent_cap`, then the director case up to
  `keep_warm.director_cap`, so a director whose subagent nudges are spent is still nudged
  while an agent it directs works. A run with every case spent ends `blocked` (`capped`)
  naming each count (`subagents 3/3, director 10/10`). Each case's texts go by its own
  count. A director nudge with agents it directs at work and holds open names both: the
  directing texts, the agents, then `Open holds:`.
- Keep-warm's subagent case and the agents a session directs count the same entries
  (`waits.live_subagents`): a `subagent` or `teammate` entry not final and pending,
  running or waiting, and not a fork of the session's main loop. A directed Claude agent
  whose turn is closed is at work by the subagents its own agent list holds at work, not
  by turns' busy count, so a fork, or a subagent turns' `stale-agents` judgment lists
  `idle`, keeps neither case going. A list turns can't read whole leaves that agent
  unlisted, as before.
- A `compact` launch with `limit_at` unset and no `warn_at` mark crosses at `1x`; it no
  longer reads usage's `marks.default`, which usage no longer has, and
  `compose.common.usage_default_mark` is removed.
- A Claude launch is found by its `claude` process. An act accepts a session served by
  a new endpoint whose parent is the launch's `claude` when the claimed endpoint is gone,
  where it said `changed`; a session id no launch knows resolves to the launch whose
  `claude` serves it, where it said `not-launched`, in `relaunch --self`, exit-session,
  keep-warm, recycle on expiry, `show SESSION_ID` and a director's call by session id. A
  context crossing claims the launch for its endpoint (moving it by parent) and learns
  the session's id before it answers. A self relaunch's handoff of an id the launch never
  learned is checked against the first record of the id's transcript.
- A `relaunch` launch's self relaunch is armed only where its session can recycle
  itself: a Claude launch in a slot, where slots run, not in a scratch folder, with a
  handoff folder. It is told at its `warn_at` mark that it may only where it is also
  warned at a mark. One test (`selfrecycle.missing`, with `told` for the mark) decides
  what the composer stamps, what the crossing tells and what `relaunch --self` accepts.
  A `relaunch` with no warn-at mark is armed and never told, with no refusal and no
  warning; `show` says `at limit relaunch (armed, no warning)`. `recycle_at_limit` still
  ships `off`.
- A `relaunch` launch is told at `warn_at`, never at `limit_at`. A `limit_at` typed or
  set by the preset beside `relaunch` is refused `relaunch-mark`; from `[defaults]` it is
  left out with a warning. A `relaunch` set for a launch that can't act on it, a Codex one
  or one with no handoff folder, is kept and the launch warns, naming why.
- A `relaunch --self` refusal names what the launch fails: not set to `relaunch`, not a
  Claude slot launch, slots not here, a scratch folder, or no handoff folder. A launch with no notes directory is now refused `no-self-recycle` before its
  handoff is read.
- The relaunch line now says to stop your background shells: "write a handoff with the
  handoff skill, stop your background shells, then run `moxi launcher relaunch --self
  --handoff <file>`". It no longer names the mark (usage's notice, which it is appended
  to, does), so `RELAUNCH_AFTER` and `relaunch_line` are gone; the crossing returns
  `RELAUNCH_LINE`. A `relaunch` launch is still told at every rise past the mark, a
  compaction's included, and a `compact` launch still compacts at every rise.
- The `moxi-handoff` skill's recycle steps stop your background shells before the
  relaunch.
- With the `ui` extra, a `project-facts` component reports to the Projects page how many
  launched sessions run in each project, and for the opened project where its lead runs,
  a `Launch` row (its preset, its last launch and how it names sessions) and a `Sessions`
  row of what runs there. It reads only the launcher's existing routes.
- After a topic value the page reads its past sessions again through moxi-ui's
  `readLater`, so the page root's `data-reading` mark counts that read from the moment it
  is scheduled until its answer is drawn, and a test's press waits for the list it
  draws. A user sees no change. The `ui` extra asks for moxi-ui 0.2.8 or later.
- A `launches` value from the stream that leaves out a launch the page shows is read
  again from `/api/launches` instead of drawn. The stream can hand over a list older than
  the page's own read, which took a launch away from `Launches` for a moment and moved
  everything under it, the past sessions' buttons included.
- `moxi launcher fork SESSION_ID [--target slot|terminal] [--slot N] [--json]` starts a
  new session from a copy of a launched session's conversation, live or not, and prints
  its id. Claude Code forks with `--resume PARENT --fork-session`; Codex needs turns'
  Codex host, which forks with `--fork THREAD_ID` from moxi-turns 0.2.6 on, and the
  `turns` extra now requires that version. With an older turns a Codex fork is refused
  `not-yet`, naming it. Every catalog row now carries a fork class, `copy`, `drop` or
  `own`, and a row with none fails the catalog check: the fork copies the rows that shape
  the request the harness sends, unsets those about who the session is, its first turn
  and its life, and composes the launcher's own again. Its environment is a replay's,
  never the asking shell's.
- The launch log moves to schema version 4, adding `launches.fork_of`, the session id a
  fork copies; a log at version 3 upgrades in place. A launch with it has the new launch
  kind `fork`, first in the order `launch_kind` decides by, and a resume of a fork keeps
  it. A fork is pointed to no handoff and marks none picked. An older launcher refuses
  the log once it is at version 4.
- Interface 3 adds `fork(session_id, target=, slot=, stamps=)`,
  `exit_session(session_id, dry_run=)` and `slots_here()`, whether tmux slots run here
  as the launcher reads it, to the API. A fork's `stamps` are set on its
  environment after the scrub; each must be listed in the `SESSION_ENV` of the present
  module its own prefix names, and the launcher's and turns' are refused.
- `exit-session` exits a quiet Codex session under turns' Codex host by stopping the
  host: SIGTERM, then up to 15 seconds for it to end (`not-exited` when it still runs).
  It used to refuse every Codex session `no-exit`; one without the host still is.
- A seat or project preset (or `--no-takes-policy-directors`) opts its sessions out of
  comms' policy directors with the new row `takes_policy_directors = false`, composed as
  `--no-policy-directors` on comms' wrapper. `[defaults]` refuses the row (`per-seat`). A
  launch that opts out under a comms without policy directors is refused, naming the
  upgrade. On the page, a bool row whose default is true sends its unticked box as
  `false`, so the opt-out is kept.
- comms' policy directors count as directors of a launch with a comms identity that
  didn't opt out: they may make a director's relaunch call and they hear of a failed
  relaunch, beside the launch's own directors, each recipient once. The launcher reads
  comms' `policy_directors()` at the call or the notice, so only names provisioned as
  standing identities now, each as comms qualifies it (a bare name is the global
  identity, never read in the launch's scope). A comms without the call adds none.
- A launch follows its Claude session when Claude Code replaces the session's turns
  endpoint (each plugin reload does). A held Claude claim moves only to an endpoint whose
  parent process is the launch's own `claude`, the row's `pid` and `pid_started`
  compared by pid and start time, once the endpoint that held it has ended. No session id
  moves a Claude claim any more, so a session started from inside a launched one never
  takes it, even by naming a known id; a row with no `pid_started` never moves. The
  `reclaimed` event's detail gains `"by": "parent"`. A Codex launch keeps the known-id
  move.
- The ready recorder listens for turns' `load`, raised when an endpoint first learns its
  session id, so the replacing endpoint claims the launch at its own start. An id first
  learned there is recorded with the new source `load`, until a `ready` of the same
  endpoint names that id and gives it the `ready`'s source.
- When the replacing endpoint starts before the old one has ended, its `load` and `ready`
  events are queued in arrival order and handled once the old one ends, checked every
  100 ms for up to 5 s; if it outlives the wait, the next event moves the claim.
- Launches stuck on an ended endpoint heal at their next endpoint start after the
  update, with no repair step. A limit crossing a seat passed while stuck is not
  replayed.
- The `changed` refusal's hint for a claim not yet moved says it moves within seconds.
- The `turns` extra needs moxi-turns 0.2.5 or later: an older turns refuses a listener
  row naming `load`, and with it every launcher listener.

- Crash discovery: before every slot launch, a slot slots reads crashed (its run was
  going when its tmux server went down) whose last launch is a launcher slot launch with
  a session no one has taken up since is reserved for that session (an open-ended hold
  `park-<id>` and a `crash` park entry), and a crashed slot with nothing to restore is
  settled. A launch naming a reserved slot is refused `held by park-<id>`, with the hint
  `moxi launcher restore N` or `moxi launcher unpark N`. Every slot placement tells slots
  whether the harness's exit status can be trusted: not for Codex, which ends with status
  0 on SIGHUP and SIGTERM alike.
- The launch log moves to schema version 3, adding `park_entries`: one row per session
  that belongs back in a slot, at most one open per slot. Open entries are never pruned;
  closed ones follow `records.keep_days`. A park lock (`park.lock` in the state
  directory) names its holder's kind and pid. Needs moxi-slots 0.1.1 or later. An older
  launcher refuses the log once it is at version 3, so restart the launcher's page and
  every process that runs the launcher with the update.
- `moxi launcher park [--wait-s SECONDS] [--dry-run] [--json]` exits every launched
  session in a slot and reserves its slot for it first (an open-ended `park-<id>` hold
  and a park entry). Each exit waits for the session to be quiet, up to `--wait-s` or the
  setting `park.wait_s` (300 s), not counting a client's activity; copy mode, an open
  turn, subagents and a draft still hold it. It exits regardless of background shells,
  which Claude's exit dialog stops. A Codex session is left
  running and reserved, since Codex offers no exit, and so is the session park runs in.
  Exits 75 while another park or restore runs.
- `moxi launcher restore [SLOT ...] [--dry-run] [--json]` resumes each parked session
  into its reserved slot, made again when it is missing, under the reservation. A slot
  that can't take it sends the session to the lowest slot and releases the reservation;
  a session still running, or one taken up by another launch, is said and left or
  closed. A launch that fails keeps the entry and its reservation.
- `moxi launcher unpark SLOT ... | --all [--json]` gives reserved slots up; their
  sessions stay resumable with `moxi launcher resume`. A slot given up that reads
  crashed is settled, so it is not reserved again.
- `moxi launcher resume` of a parked session goes back into its reserved slot as restore
  does, with the brief, brief file or `--plain` it was given. Restore itself is given no
  brief, so it resumes each parked session with no first turn, as `--plain` does, a `go`
  launch's too. A slot resume runs crash discovery first, and a recorded slot another
  session's reservation holds sends the resume to the lowest slot, with a line saying
  why.
- `moxi launcher run --slot N`, the page's slot choice and a resume make a missing slot
  again when no one else holds it; one held by another is refused `held by H`.
  `moxi launcher run --help` has a line for `--slot`.
- The page's targets list marks each slot `choosable`, `crashed` (crash discovery would
  reserve it) and `parked` (the session a park reservation keeps it for), and its
  default slot is the one a launch naming none would take. Home's run menu words them
  `missing, made again at launch`, `crashed, reserved at the next launch` and `held for
  park-<id> · parked <name>`.
- `moxi launcher sessions` marks a session with an open park entry `parked in slot N`
  (`parked` in `--json`).
- Home fills the comms identity with the name the newest launch of the seat, project or
  folder of the harness the form is drawn for bound (a project's include those made
  through its seats), even one comms now reports retired, whatever harness the last launch
  ran, always at the global scope, so a project scope is no longer carried. Where there is
  no such name, and for any harness but Codex, it fills a default: a seat named for one of
  its project's agents that sets no identity gets its own name, else a project of kind
  `agent` its own key, else the project's `lead`, else `<key>-lead` when comms lists that
  name. `/api/last` answers the identity apart from the values, once for each harness, in
  `identities`. A filled identity comms refuses a launch under shows comms' refusal beside
  it, so the page says why that name can't launch; each identity in `/api/last` carries it
  as `refused`. One whose name a live session holds in a project scope shows a note naming
  that binding (`note`). A harness picked by hand fills the comms identity for that
  harness, unless the identity was set by hand.
- `moxi launcher clear-expired [--session ID] [--dry-run]` and `moxi launcher keep-warm
  --session ID [--dry-run]` make the expiry and keep-warm asks by hand; they run the same
  ask cache's timer starts. `clear-expired --session ID` asks only of the launch whose
  current session is ID, and says so and exits 0 when none is. `--dry-run` writes nothing
  and prints each session's verdict and what a run would do, and `keep-warm --dry-run`
  with no session reads every live launch keep-warm is on for.
- Exit-session holds while the session runs a background shell or Monitor, until the
  session has been idle an hour (`held`, word `shells`); only then does it exit and stop
  them at Claude's exit dialog. `--dry-run` says which. Park's exit doesn't wait on them.
- `moxi launcher resume` takes `--brief TEXT` or `--brief-file FILE`, and the page's
  resume a brief or a brief file beside each past session; the brief is sent as the
  resumed session's first turn, as a launch's is. A resume of a `go` launch with no brief
  is refused before anything starts (`posture-brief`), since a resumed session does not
  wake itself either, and a brief under `with:<identity>` is refused as on a launch. The
  posture is the one the launch was configured with, so a `go` launch's relaunch needs a
  brief to resume too, and the resumed launch shows that posture, where the relaunch
  shows its own. A plain resume, `moxi launcher resume --plain` or Home's `Continue the
  last session` with an empty box (`plain` on `/api/resume`), takes no brief and sends no
  first turn, a `go` launch's too; `--plain` with `--brief` or `--brief-file` is refused
  (`bad-value`). Without `--plain` the command line keeps the refusal, and so does the
  page's resume. Home's continue of a session that ran in a terminal copies the resume
  command with `--plain` when the box is empty.
- The start posture checks the brief: `preview` and `run` refuse a `go` launch with no
  brief, brief file or handoff, and a brief under `with:<identity>`, whose director
  sends the first message (`posture-brief`). A handoff under `with:<identity>` is sent
  as the first turn, before the director's message. On a launch that binds no comms
  identity, any words typed after `--` on the command line count as the first turn,
  flags alone included, since they go last on the harness's argv. Other flags passed on
  (unknown flags typed before `--`, a preset's or `[defaults]`' `extra_flags`, the page's
  field) don't count. A brief under `operator` is sent.
- A scratch launch works in `/tmp/scratch-<uid>/<session name>`, a folder named by its
  session name under a parent of the user's own, by the numeric uid, made 0700 if missing;
  `TMPDIR` is no longer read. The folder's name is the session name folded to lowercase
  letters, digits and single dashes (`Foo_Bar` works in `foo-bar`, `My spike` in
  `my-spike`), so the folder stays in the parent. A later launch under the same name works
  in the same folder. On Windows the parent is `scratch-<user name>` in the user's own
  temporary folder.
- A scratch launch keeps no notes: a `notes_dir` typed or set by its preset
  is refused by name (`scratch-notes`), one from `[defaults]` is left out, and a scratch
  folder notes would keep notes for is refused at preview and launch, with a hint that
  names the `notes exclude` setting for the scratch parent.
- With notes installed, a launch notes gives no notes directory (no `notes_dir` and none
  for its folder) has no handoff folder: a self relaunch is refused, saying the launch has
  no `handoffs/` to read from, `moxi launcher handoff dir` and `handoffs` refuse
  (`no-notes-dir`), its start names no folder and points to no handoff, and the
  moxi-handoff skill gives that reason beside a session with no key. The launcher's
  own folder, which these fell back to, is used only without notes. A notes that can't be
  read counts as giving no folder.
- `name.template` ships as `<date>-<time>-<project>-<agent>`, so a launch that sets no
  name is called, say, `20261108-1245-docs-planner`. It shipped as
  `<project>-<model>-<date:mmm-dd hh:mm>`; a template set in the settings is kept.
- A relaunch or repair job no longer fails as it ends: it read `relaunch.fallback` and
  `relaunch.notice_retry_s` in a way the launcher's settings don't support, so every
  note and notice was lost and the job crashed before it told anyone.
- A one-off, project or scratch launch with usage installed warns at `2x` when it sets no
  `warn_at` of its own; the row's default was empty, which left the mark to usage's
  `marks.default` (`off`). A seat launch outside a scratch folder, and a Codex launch,
  still warn only at a mark set in `[defaults]`, a preset or a flag. An install without
  usage neither offers the row nor stamps it.
- Home's line above the box offers `Scratch`, a throwaway folder, beside the folder and
  project picks. Picked, the launch sends `scratch` and neither `cwd` nor `project`; a
  folder or project picked again sends `scratch` off, so a launch from Home never names
  two places. A preset that sets `scratch` moves the line to `Scratch`, and `Continue the
  last session` says there is none to continue there.
- `moxi launcher relaunch --self` needs a launch made with `--recycle-at-limit relaunch`.
  Any other launch, one that compacts at its limit among them, is refused
  `no-self-recycle` (exit 3), a dry run too. A director's call and a repair need no such
  launch.
- The line a `--recycle-at-limit relaunch` launch gets at its mark now opens "This launch
  lets you recycle yourself", names the mark it passed, and tells the agent to recycle only
  when it is mid-work, to let running subagents finish and start nothing new, and to write
  its handoff with its handoff skill. The shipped `moxi-handoff` skill triggers on that
  line, and its last step says to end the turn and make no further tool call.
- `limit_at` has no default of its own: unset, a launch recycles at its `warn_at` mark,
  or at `1x` when it warns at none. `moxi launcher show`, the page and its feed name the
  mark such a launch was stamped with beside "at limit".
- A scratch launch can't set `--recycle-at-limit relaunch` (`scratch-recycle`, exit 3): a
  scratch has no notes directory to keep a handoff in. Its preview refuses it too, on the
  command line and the page, and `presets check` flags a preset that sets it and
  launches in a scratch. A `[defaults]` relaunch holds `off` on a scratch launch, with a
  warning. `compact` is open to it. A scratch
  launch recorded with the option before is refused the self relaunch, gets no recycle
  line, and recycles `off` when it is relaunched or resumed, with a warning. A scratch
  launch refused the self relaunch for any other value is pointed at compacting or a
  launch in a directory, not at the option it can't take.
- A relaunch of a launch that names no model comes back on the model the session last
  used, read from the newest request in its transcript that names one, and records it as
  a `model-pin` event; the new row keeps no model, so a resume of it runs the row's own. The
  arm, the call and the dry run name the model and how it was chosen, in `--json` as
  `model` and `model_how`.
- A relaunch checks that its own launch would be accepted before it touches the session:
  at the arm, at a director's call, in the job just before the exit, and in a repair
  before it launches. A launch that would be refused refuses the relaunch (`launch-check`,
  exit 3) or ends its run `refused`, with the session left as it was. A repair refused so
  launches nothing, and its notice says the session is down and names the `--from-record`
  command that tries it again. The session's own comms name and slot don't count against
  it. `--dry-run` prints the model and the check's verdict.
- A director's relaunch reads the session's cache again just before the exit, and a
  session that warmed up since the call ends the run `held`, word `warm`.
- A self relaunch that ends with its session still running tells the session in one
  turn: when it was not exited, when it stopped with an error before the exit, and when
  the session's id changed (a `/clear`), which now ends the run `changed` with nothing
  exited. The directors hear only when that turn can't be delivered.
- `moxi launcher relaunch --stop RUN` stops an open relaunch or repair run by signalling
  its job: before the exit the run ends `stopped` and a self run's session is told; from
  the exit on, the run ends once the relaunch has been tried. A repair's session is down
  already, so its stop is recorded and its line says so. It is refused for an unknown
  run, one that is not a relaunch, one that has ended, and one whose job is gone.
- A self relaunch refused by turns' pace (`rate`, `in-flight`) waits 60 s before it
  tries again, and every retry waits 2 s, so the run no longer loops at once.
- A relaunch's slot hold lasts 510 s, not `relaunch.wait_s`: it spans the exit, the
  dialog, the name step and the respawn. A hold left by a dead run of the same launch is
  released and taken again, once.
- A run left at the exit dialog (`exit-pending`) can be repaired with `--from-record` once
  a person has answered the dialog and the session has exited; its notice names the
  command.
- `relaunch --status RUN` exits as the run ended: 0 relaunched, 75 held or still running,
  1 any other end. Its lines go to stdout whatever the code. A run still open whose job is
  gone says it has no end coming and exits 1, and it, like a run left at the exit dialog,
  names the `--from-record` command when a repair would take it.
- A director's relaunch that came back names the identity, slot, new session, posture,
  model and whether comms has bound the name, in its line and in the run's `ended` event.
  The job waits up to 60 s for the bind, and a comms read that fails says `unreadable`,
  not "not yet bound".
- The armed text, the dry run and the came-back line say how the model was chosen in
  words: "pinned from your transcript", "the row's", or "default:" and the reason.
- The armed text names the model the session comes back on and ends "End your turn now
  and make no further tool call."
- A self relaunch's handoff must be UTF-8 text and not blank, and when the session's
  start was never seen it must be written since the launch was made.
- A director named without a scope directs only in the launch's own scope.
- A director's relaunch follows its run for `relaunch.follow_s` (300 s shipped);
  `--help` and the README say to give Bash a timeout of at least that plus 30 s.
- Home's `+` has `Handoff from a file`, where the harness's form has the `handoff` row.
  The handoff a launch sends, set there or named by `[defaults]` or the applied preset,
  shows on a line under the box with `Clear`; a cleared one is sent as left out, so no
  layer gives it, for the next launch only: once that launch starts or its command is
  copied, or a preset is picked or picked again, the preset's handoff, or the defaults',
  shows and is sent again. One set through the `+` stays over a preset change and a copied
  command and goes after the launch that sent it, as a brief file does. Home used to leave out every handoff. A handoff alone, with an empty
  box, is a headless launch's first turn.
- Three more Claude Code screens are on the startup list with no setting, so a slot launch
  held on one fails at once, `screen-not-answered`, naming the screen: the first-run
  theme picker and welcome screen (the line says to run `claude` once in a terminal with
  the same `CLAUDE_CONFIG_DIR` and finish its setup) and the "Claude in Chrome extension
  detected" dialog (the line says to answer it once in a terminal session). The launcher
  never answers them. Needs slots with `CLAUDE_THEME_PICKER`, `CLAUDE_WELCOME` and
  `CLAUDE_CHROME_DIALOG`.
- The `no-ready` line now reads "not ready: turns never reported the session ready; a
  screen the launcher does not know may be waiting, or turns may not be running in the
  session; attach to slot N", naming both causes.
- A Claude slot launch watches for every screen on the launcher's startup list (folder
  trust, development channels, the bypass-permissions warning) whatever the settings say.
  A screen whose `startup.*` setting is off now ends the launch at once,
  `screen-not-answered` (exit 1), with nothing pressed, the rows the screen showed and the
  setting that would answer it. Before, the launch waited out its watch. New setting
  `startup.bypass_warning` (off, asked at install) lets the launcher accept the bypass
  warning, after which Claude Code writes `skipDangerousModePermissionPrompt: true` into
  `~/.claude/settings.json`.
- With `startup.trust_dialog` on, a Claude slot launch marks its folder's git root trusted
  in Claude Code's `~/.claude.json` (`$CLAUDE_CONFIG_DIR/.claude.json` when set) just
  before the session starts, and records a `trust-seed` event.
- Every slot launch waits for ready, up to `ready.wait_s`, whether or not it owes a first
  turn. A fresh launch or a resume not ready in time now ends `failed`, `no-ready`, exit 1,
  where it used to end `started`, so a slow but healthy session can read `failed`; the
  session is left running. With nothing that can report ready (no turns) the launch ends
  `started` with the reason `ready-unknown`, and a Claude slot launch then takes
  `startup.wait_s` before it returns.
- A relaunch is flagged, never failed, by a screen the launcher won't answer or no ready:
  its row stays `started` with a `flagged` event and the result's `finding`. A self
  relaunch's run ends `first-turn-not-sent` with the finding as its word (a self
  relaunch's `no-ready` row used to end `failed`); a director's ends `relaunched` with the
  finding as its word and now tells the directors. `relaunch-failed` stays for a new
  session that is not running.
- A `bypassPermissions` Claude slot launch passes `--settings <request id>.settings.json`,
  a run file holding `skipDangerousModePermissionPrompt: true` for that launch only, merged
  with the launch's own `--settings` (a JSON string, or a file read and never changed),
  which it replaces on the argv. The run-file sweep removes it.
- A Codex launch, in interactive, host and exec mode, settles its folder's trust on its
  own argv: `trusted` with `trust_cwd` on; with it off, nothing when your Codex config gives
  the folder or its git project a trust level, else `trusted` for that launch only. The
  launch records the case as its `trust` value and `preview` prints it. Codex no longer
  writes a trust entry for a launch. Earlier Codex launches under turns' host, or headless,
  may have left `[projects."<path>"]` tables with `trust_level = "trusted"` in
  `~/.codex/config.toml` (`$CODEX_HOME/config.toml`), sometimes for a whole repository;
  they look like your own entries, so check that file. The no-ready line of a Codex slot
  launch no longer suggests the trust prompt.
- README: a section "What the launcher changes on your machine".
- A launch whose comms identity is a send-only name a program registered is refused as
  `identity <name> is a send-only name a program registered`, where it used to say the
  name had no owner. A launch whose wrapper ended, or ran out its bind wait, on such a
  name says the same in its failure line.
- A headless launch with a comms identity runs where comms' wrapper takes the headless
  flags: comms' API names those harnesses in `HEADLESS` (read by
  `presets.comms_headless`), today Codex, which then runs `moxi comms codex ...
  --headless [--exit W]... --brief <first turn>` in turns' Codex host (`host` mode),
  detached, its output in the run log. A harness comms doesn't name (Claude, for now) is
  refused as before, at each of the three places that refused it. The launch returns at
  once and starts the detached deliverer with the wrapper's pid, which settles the bind
  (a name the wrapper can't take ends the row `failed`, comms' words being in the run
  log) and sends nothing, since the brief rides `--brief`; a deliverer that can't start
  ends the wrapper (SIGTERM), so no session runs under the name of a `failed` row. New
  launcher row `headless_exit` (`--headless-exit`, repeatable, with comms): one `--exit`
  per value, checked at resolve and by `check` with comms' own `parse_exit`, so a bad
  value is refused (2) in comms' words before anything starts; `idle=` or `after=`
  without `cold` warns that mail held for a cold cache waits for the name's next holder.
  Set by a preset or a flag on any other launch it is left out with a warning; set in
  `[defaults]` it is left out without one, as `director` and `scope` are. `keep_warm`
  and `recycle_on_expiry` are left out of a headless launch with an identity with a
  warning. The size checks count the brief on `--brief` as the opening prompt.
- Every setting but the two name templates carries page fields, which `moxi config
  launcher show --json` prints and the settings page draws: a plain label, a line where
  the label can't carry it, the unit of each wait and count, six settings shown first
  (run files, run records, the fallback agent, the two startup screens and the variables
  a relaunch carries), the rest under Waits, Relaunch and Keep warm, and a can-hurt mark
  on turning on either startup-screen answer (the folder-trust one stays marked while on)
  and on adding a name to `relaunch.pass_env` or `relaunch.director_pass_env`. The
  launcher needs moxi 0.1.9 or later.
- `name.template` and `name.templates` are marked `elsewhere`: the settings page leaves
  them off, and its Find answers a search for either with the sentence that they are
  edited in Home's Options.
- The prompt's menus open inside the page: each one that would pass 16 px from an edge
  is shifted back, after it opens and when the window is resized. On a narrow page the
  plus, the chip and the options word wrap, so no button passes the edge either.
- The handoff lines answer at a resume as at a startup, and a resume of a launch the
  endpoint holds marks the handoff it shows as picked. After the seat's own pointer, one
  line per other seat's waiting handoff in the same folder, newest first, at most 5, then
  `… and N more`; these lines mark nothing picked. A session with no key gets them
  for every waiting handoff in its folder. New `handoffs.others`, `handoffs.keyed` and
  `handoffs.other_lines`: read without a key, a name's trailing `-<n>` is a count only
  when the same date holds the name without it.
- The crossing handler `recycle.on_crossing` is declared on usage's
  `moxi.usage.crossings` group, so a launch with `recycle_at_limit` gets the relaunch line
  or the limit compact when its session passes `limit_at`. Before, nothing called it.
- Home's Sessions row: a new component `running` (`<moxi-launcher-running>`), a row under
  Home's box that says how many launched sessions are running, and none when nothing is.
  Opened, it lists the first four with where each runs, its cache when known and the
  time of its latest message, or of its launch, then `All sessions (N)`. A session waiting
  on agents or subagents with a warm cache and no keep-warm cover comes first, says when
  it goes cold, and puts the row above the rows that need nothing. On the phone the list
  is always open. New route `GET /api/running`, reached by the gateway, with no path in
  its answer, and a third topic `running` on `/api/events`; a call of either starts the
  page server's poller. New optional link `sessions` (an extra of the same name).
  The page server reads each running session's cache (when cache is installed) and its
  latest message (when sessions is) apart from the launch log, for the 24 newest, every
  15 seconds and when the running sessions change, on four threads with an 8 second
  bound; what it read last stands for 45 seconds when a read does not finish. The first
  call of `/api/running` waits up to 3 seconds for the first of these reads.
- Home's Sessions row reads what each running session waits on while its own turn is
  closed: its subagents at work (with turns), else the agents its comms name directs
  that work (with comms too), each comms read bounded at 2 seconds and none after the
  daemon is found down. It reads a waiting session as kept warm only when keep-warm's next
  ask would nudge it at every step it can read, with an ask still certain to come before
  the window shuts. The reads write nothing, send nothing and never ask slots.
- Keep-warm: `keepwarm.signal_of` is the count of the ask's signal on values alone, which
  the ask and Home's row share, and `keepwarm.would_nudge` reads the ask's steps without
  writing. The ask does what it did.
- `target.find(.., slot=False)` finds a launched session without asking slots; the
  default, which every act uses, still asks.
- `Keep warm` for a session that is already running. On Home's Sessions row, opened at
  the desk, a waiting session that nothing keeps warm and that a press would cover has a
  `Keep warm` button before `Open`. Its tooltip says what a press costs, with the most
  nudges in a row. A press sends nothing to the session: it records keep-warm cover, and
  cache's timer's next ask sends the first nudge. The row then turns quiet, `kept warm
  while 1 subagent runs`, with `Open` alone, and the focus moves to that `Open`. The
  button stays disabled until the row's next update after the answer, or 20 s. A refused
  press shows its reason under the row until the row next changes. The phone reads the
  same rows and draws no button.
- `POST /api/keep-warm` (`{"request_id"}`), the press. It reads the session now, within
  8 s, as Home's row reads it. When keep-warm's next ask would nudge the session once
  covered, it writes one `keep-warm-cover` event and wakes the row's reader. On a
  session already covered it writes nothing. Otherwise it is refused with the first step
  that fails: `not-launched`, `no-session`, `unclaimed`, `changed`, `no-turns`,
  `turns-failed`, `not-live`, `run-open`, `no-timer`, `cold`, `no-window`, `too-late`,
  `busy`, `not-waiting`, `unreadable`, `capped`, `draft` or `ask-failed`. The phone's
  gateway does not reach it.
- Cover belongs to one launch and the session id it has now: a `/clear`, a relaunch or a
  resume starts without it. It is an event in the launch log, not a store step, so the
  log's version does not move and an older launcher passes over it. `moxi launcher show`
  reads a covered session as keep-warm on, with no holds listed. Holds still need the
  launch value: `keep-warm hold`, `release` and `holds` refuse a launch with cover alone,
  and an open hold keeps a session warm only when its launch was made with `keep_warm`
  on.
- Under cover a session is also kept warm while agents it directs through comms are at
  work. With no subagent of its own at work, the ask reads those agents and nudges with
  the new `keep_warm.directing_texts`, naming them; the `nudge` event records them as
  `directed`. `keep_warm.director_cap` applies to both of a director's signals, and
  under cover the cap counts only the nudges made since the press. The cover ends at the
  first ask that reads the session's own subagents and its directed agents whole and
  finds nobody at work; a read that falls short keeps the cover and ends the ask
  `unreadable`.
- Cache's timer now asks about every session the launcher started, by the request stamp
  `MOXI_LAUNCHER_REQUEST`, which a press needs, since a running process can't gain the
  old keep-warm stamp. An ask about a launch where keep-warm is off ends at its read of
  the launch log. `cachetimers.KEEP_WARM` names the subscription. After upgrading,
  restart cache's watcher (see the README's "Upgrading").
- `moxi doctor` has a row `keep-warm.timer`, with cache installed: it warns when the
  installed moxi-cache is older than 0.1.6, when cache refuses the keep-warm
  subscription, or when cache's running watcher started before the upgrade and should be
  restarted; it is `off` where a process's environment can't be read.
- The `cache` extra now needs `moxi-cache>=0.1.6`.
- Home's Sessions row reads cover. A waiting session counts as covered when its launch
  keeps warm by the launch value or by cover, cache's watcher says it asks keep-warm about
  it (its clock record's `asks`), and every other step of the next ask passes. A launch
  made with `keep_warm` on is no longer read as covered when the watcher's record says it
  doesn't ask. Each entry of `GET /api/running` and the `running` topic gains
  `coverable`: `{cap}` on a waiting session that isn't covered when a press would cover
  it, `cap` being the most nudges in a row the press would lead to; else null.
- `keepwarm.reading` names the first step at which the next ask would not nudge;
  `would_nudge` and `reading` take `directed` and `pressed`. The agents a session directs
  that are at work are read by one function, `waits.directed`, shared by Home's row, the
  ask and the press; it reports each way its read fell short as its own fact. The row
  reads as before.
- The launcher offers interface 2: `running()` gives the launches running now, newest
  first, each a frozen `Running` with its request id, harness, the session id it was
  last known by, target, slot, project key, folder, name, comms name, start time and
  whether its process runs. It reads only the launch log and the process table.
  `running(live_only=False)` keeps the launches whose process has ended; `limit` caps
  the count (200) and `timeout_s` the wait for a busy log (1 s).
- The launcher offers a piece for Home's main spot in the browser UI shell: a box to say
  what the agent should do, the line above it that picks the project or folder the
  session starts in, a chip that picks the harness, the model and the effort, and a
  button that starts the session. The button names where the launch runs (the lowest
  free slot, a new slot, or the command to copy where no slot can be used) and its caret
  opens the other choices; a launch from Home runs where the button says, whatever
  `[defaults]` set for `target` and `slot`. The lines under the box say how the launch
  went. New component `prompt` (`<moxi-launcher-prompt>`).
- Home's launch piece has `Options` beside the chip: a panel at the window's right edge
  with a find field and the launch form's other rows in the catalog's groups, each group
  saying while closed which of its values differ from the defaults. Each row changed
  there is named on a `Changed` line under the box and counted on the word
  (`Options · 2`); `Reset` puts every changed row back and leaves the box, the place,
  the chip and where the launch runs. A value that can do harm is in the theme's
  `danger` colour wherever it is drawn. Picked by hand it is set only after `Turn on`
  under it, and it holds for the one launch that starts with it or whose command is
  copied. A request from Home
  carries `off_posture: true` when a permission row it sends or leaves out is off the
  user's usual value, so such a launch is not refused for it.
- Home's `Options` panel draws a harness's row only where the place the button launches
  in passes its flag, and lets go of a value set on a row it stops drawing. Its Tools >
  Built-in is a line per built-in tool with `allow` and `deny`: a press changes only that
  tool's own entry in `allowed_tools` or `disallowed_tools`, scoped rules and every other
  entry stay listed in their places with `Remove`, and while `tools` names a set the
  lines it leaves out are dim.
- Home's launch piece has `Preset` on the line above the box once any seat or project
  preset is set up: its menu takes the preset off or applies one, each row saying what it
  sets and where it puts the launch. A project picked there, or the one Home opens on,
  applies that project's own preset; a seat stays applied when a place is picked. The
  applied preset's values are what `Changed` and the count measure from, and a dim line
  under the box names the permission rows it sets off the user's defaults.
- Home's launch piece fills each row the form leaves at its shipped default with the
  value the last launch of the seat, else the project, else the folder on the line above
  the box gave it, the harness first. `From last launch` on that line names the filled
  values, its list gives each with `Clear`, and the panel says under each when that
  launch was made. A filled value is no change, an edited one becomes the user's, and
  one that can do harm is in the `danger` colour, asks nothing and stays after a launch.
  The request names the filled rows in `filled`.
- Home's launch piece lists up to three earlier launches of the same seat, project or
  folder under the box, `Run again`, each by the first words of its brief and when it was
  made. Pointing at one shows a card with what a click runs today and where (the prompt,
  the harness, model and effort, the preset, where and when it ran, each permission row
  off the user's defaults, a value that can do harm in the `danger` colour, and the rows
  this install no longer offers) and what the click does; one click runs it again where
  the button's default places it, or copies its command for the user's terminal.
- Home's `Options` panel shows the session name under Seat > Name & notes: the name the
  template gives, following the seat, the place, the model and the comms name, with a
  sentence saying whose template it is, a folder inside a project naming that project's.
  A name typed over it is a change for that launch, and `Use the template` takes it
  back. Its caret opens the template's editor (pieces, date format, the template as
  written, `Keep for` that project), each edit rendered unsaved; `Save template` writes
  `name.template` or `name.templates` through the shell's own settings route, so a key
  locked for the shell's run is refused there.
- Home's launch piece has a `+` at the left of the chip with two entries. `Brief from a
  file` takes a path: while it is set the box is off and the launch sends that file as
  its first turn (`brief_file`, and no `brief`). `Continue the last session`, read each
  time the menu opens, resumes the newest session the user made in the place the line
  names that can be resumed now, in a slot or by copying its resume command, with the
  lines under the box saying how the resume went. The box's text goes as the resume's
  brief, or the brief file while one is set, and a resume that starts empties the box as
  a launch does; an empty box sends none and resumes the session with no first turn, a
  `go` session too.
- A catalog row takes seven new optional fields, read by the browser's launch options:
  `group` and `sub` (where the row is drawn), `label` (its name in plain words),
  `danger` (its values that can hurt), `carry` (false for a row never filled from an
  earlier launch), `shown_with` (modules the row is drawn only with; no launch rule) and
  `typed_with` (the module a row with listed values needs to take a typed one). Every
  row a user may set has its label, and its group unless another control sets it. New
  `catalog.GROUPS` and `catalog.PANEL_FIELDS`. `GET /api/catalog` sends each field's
  `group`, `sub`, `label`, `danger`, `carry` and `modes` (the commands the row composes
  into), and `shown` and `typed`, which say whether this install draws the row and
  whether it takes a typed value.
- `GET /api/form` takes the query `identity` and answers `modes`: for each value of the
  `target` row, the command a launch of the form's harness composes there under that
  comms name, or null where such a launch is refused. A catalog field's `modes` are
  matched with it. New `pagehandlers.modes` and `page.FORM_MODE`.
- A fresh launch records what its own request gave: its values hold `sources`, where
  each row's value came from (`last` for a typed row the request names in `filled`, a
  value filled in from an earlier launch), and `filled`. A relaunch or resume records
  neither, and the launch log takes no new step. A page request's `filled` is signed
  with its ticket and written to the request file. New `GET /api/last?seat=|project=|cwd=`:
  the values the newest launch of a seat, else a project, else a folder was asked for
  beyond its preset and the defaults, without the place, the first turn, where it ran
  and its name. A launch logged before this records no sources and fills nothing. New
  `pagehandlers.request_of`, `api.LaunchRequest.filled` and `page.LAST`.
- New `GET /api/recents?seat=|project=|cwd=`: the newest three launches of a seat, else
  a project, else a folder that asked for different requests, each with the start of
  its brief (else its model and effort, else its harness) and where it ran. New `GET
  /api/recent?request=&target=&slot=`: that launch's request with where the page would
  run it now, resolved as `/api/preview` resolves a launch but with no ticket, and what
  it would run: harness, model, effort, brief, folder and project, the posture rows off
  the user's defaults, the rows holding a danger value, and the rows this install no
  longer offers. A launch that can't run again (its preset deleted, a value that no longer
  fits) is answered `refused`. New `presets.off_posture_rows`, the comparison the
  resolver's posture check refuses on, and `page.RECENTS`, `page.RECENT`.
- Every launch has a session name. New catalog row `name` (`--name`, or `name` in a
  preset); a launch that sets none is named from a template, the new settings
  `name.template` (shipped `<project>-<model>-<date:mmm-dd hh:mm>`) and `name.templates`
  (a project's own, by project key). The name is recorded in the launch's values, a
  relaunch or resume keeps it, and Claude Code shows it as the display name unless
  `native_name` is set, so every Claude launch now passes `-n`. **`--name` changed
  meaning for `moxi launcher run`:** it was passed on to the harness with a warning and
  is now the launcher's row; a Codex launch is no longer handed it. New module
  `moxi_launcher.names` (the template's pieces, date formats, cleanup and save check,
  `shown(row)`, what a launch is called), which needs no UI shell. `api.preview` names
  the launch as `api.launch` does. The page server answers `GET /api/name`: the name a
  launch of the form would take and the key of the project whose template gave it (for a
  folder, the project it is in), a template being edited rendered unsaved with the save
  check's refusal, and what saving it writes. A taken slot's label in `GET /api/targets`
  is the launch's name.
- Each entry of the past-sessions list (`GET /api/sessions`, `moxi launcher sessions
  --json`) names the project its launch ran in, `project_key` (null for a launch in a
  folder alone), and who made it, `actor`. `resume.Past` and `page.PAST` carry both.
- New module `moxi_launcher.live` holds `alive` and `live`, the read of which launches
  run now. They moved out of `moxi_launcher.pagehandlers`, which still offers both names,
  so a caller on an install without the UI shell can read what is alive.
- Home's launch line names the slot the launch takes when the page reads the slots twice
  at once: a press that reads the slots again waits for the newest read asked, where it
  used to go on with the old listing when a later read passed its own.
- `moxi launcher state` is now `moxi launcher show`, with no alias.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_launcher.api.check`: `environ` is now `env`;
  `moxi_launcher.api.launch`: `environ` is now `env`; `moxi_launcher.api.launch_kind`:
  `timeout` is now `timeout_s`; `moxi_launcher.api.launch_kinds`: `timeout` is now
  `timeout_s`; `moxi_launcher.api.preview`: `environ` is now `env`.
- `moxi launcher handoffs --key KEY` reads KEY's own handoff folder, the one of KEY's
  newest launch, so it finds the handoffs of a seat that works in another project. A key
  with no launch is read in the folder of the caller's directory, as before. It says on
  stderr which folder it read, and its `--json` names that launch as `launch`. Without
  `--key` nothing changes. New `handoffs.folder_of_key` and `handoffs.newest_launch`.
- The page server answers two new reads. `GET /api/places` gives where the user last
  launched (a project or a folder each, newest first, five at most), whether a launch
  here may name a project, and the user's home folder; `GET /api/targets` gives each slot with whether it is free
  and which launch took it, whether a new slot can be made, and the choice a launch
  starts with, which is never headless. New `store.places` and `store.launched_by`.

## 0.1.3 (2026-11-08)

The first public release.

- The launcher needs moxi 0.1.6 or later.
- The `usage` extra needs moxi-usage 0.2, the version in this release; with 0.1
  `moxi-launcher[usage]` could not be installed.
- The `ui` extra needs moxi-ui 0.2.3 or later, which has the colours below.
- A live session that's fine shows in the theme's live colour, and the launch form's
  "Starting…" line in its launching colour.
- A Codex launch with an identity whose comms lacks the Codex wrapper names the comms
  the `comms` extra asks for, read from the launcher's own requirement (it named
  moxi-comms 0.2). New `presets.needed(extra)`.
- The README documents the start postures (`operator`, `go`, `with:<identity>` and a
  self relaunch's `relaunched`) and installs from PyPI with `moxi install`.
- The package metadata gains keywords and classifiers.

## 0.1.2 (2026-11-07)

- The bind wait for a launch under comms' wrapper is comms' own `BIND_WAIT` plus 5 s
  (15 s with a comms that doesn't say).
- A wrapper that never starts its harness without the name, and is still alive when the
  bind wait runs out while comms says the name isn't this launch's, ends the launch
  `comms-failed` (1). Other live wrappers leave it `started`, as before.
- New reason `comms-no-answer` (75): comms' wrapper exited 75 because the daemon didn't
  answer the bind in time.
- The first-turn deliverer waits the full bind wait, and its ready wait counts from the
  bind.
- New extras `notes`, `cache` and `usage`, for the handoff folder, the prompt cache rows
  and the context warning rows. The `comms` extra now needs moxi-comms 0.3.

## 0.1.1 (2026-11-07)

- The launcher offers interface 1: `launch_kind(session_id)` and `launch_kinds(ids)`
  answer scratch, seat, project or one-off from the launch log, or None for a session
  the launcher didn't start.
- The launcher needs moxi 0.1.4 or later, for `moxi.terminal`.
- The `ui` extra needs moxi-ui 0.2, where the page-server base now lives as
  `moxi_ui.loopback`.

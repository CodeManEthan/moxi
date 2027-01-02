# Changelog

## Unreleased

- Pi gets hooks and permission rules through one small extension of loadout's,
  placed in `extensions/moxi-loadout/` in Pi's agent folder only while a hook or a
  rule needs it, with one data file beside it that names the runner, the hook
  table, and for each event the hooks and Pi tools each is started for. The
  runner's `pi` way gives a guard Pi's call in Claude's names and fields and
  answers in loadout's own form; an ask is Pi's confirm dialog, and with nobody
  to ask the call is refused. Every Pi hook and rule reads `partly` until a live
  run through the extension shows it. Pi's agent files still read `off`.
- Antigravity (`agy`) gets skills, agent files, the global text, permission rules, MCP
  servers and hooks. Its home is `~/.gemini/config`, and its permission rules go in
  `~/.gemini/antigravity-cli/settings.json`; it is present while either folder holds
  something loadout didn't place. Agent files are made in Antigravity's form, with
  `tools` as a list of its own names, and read `partly` where it adds tools of its own.
  A rule or a server agy would ignore, or send as written, reads `blocked` and is named.
  In a project its skills and agents are copies in `.agents`; a project skill for it
  stands as the shared copy, and an agent wanted for Muse too is Antigravity's, with
  Muse's row `off`.
- Manifest hooks reach Antigravity through the hook runner, as
  `moxi-loadout-hook antigravity <table> <name>`, under one name of loadout's,
  `moxi-loadout`, in `~/.gemini/config/hooks.json`. The runner gives a guard agy's call
  in Claude's names and fields and writes agy's answer itself: before a call every limit
  becomes agy's deny, and a changed command agy's `overwrite`; after a call a replaced
  result and a block's reason become `overwriteResult`; added text at `SessionStart`
  becomes one step; a block at `Stop` runs one more model call. `PreToolUse`,
  `PostToolUse`, `SessionStart` and `Stop` read `partly`, each naming what it loses; every
  other event reads `off`. A person's hook in that file that agy would drop, or
  `"enabled": false` under loadout's name, makes loadout's rows `partly` and names it.
- `hook_files.runner_command` makes the one command Muse and Antigravity start, where
  `muse_command` made Muse's.
- Muse's strict reader of `settings.json` is shared as `harness.StrictJson`, which reads
  each of Antigravity's files.
- Muse hook refusals, stops and context survive extra Claude response fields.
- The hook runner reports a crashed guard on stderr in Muse and Grok.
- Loadout installs manifest hooks and portable shell ask and deny rules for Muse.
  The hook runner keeps refusals in effect when Muse skips approvals. The page
  and status show coverage gaps and missing hook files.
- Plain `moxi loadout status` lists an `ok` row that carries a reason, with its reason
  (Grok's own line hides the item, or a raw file in a project wins over yours), and the
  opened item's table gives such a row its why. `install` and the doctor print as before.
- The shelf's Show select names the harness of a `show/<harness>` address on load, where
  it read `Show: all`.
- A project's own skill in `.claude/skills` that Codex and Muse both want reads `ok`
  for Muse before the first install, naming that folder, where it read `missing`.
  Codex's row stays `missing` until its copy is placed.
- The shelf's note names a harness once. An item listed for one harness that can't
  take it reads `Not for Codex`, where it read `Codex only · not for Codex`, and
  `Claude Code only · Off for Codex` where the `only` half named Codex too.
- Your own skill or agent that is in place for Grok names each project of the loadout
  where Grok takes another file of that name first, and the file: a project's
  `.claude/agents` file, say, which Grok can run with more tools than yours.
- A project's skill switched off for Codex, OpenCode or Pi names the copy in your own
  shared folder (`~/.agents/skills`, for OpenCode `~/.claude/skills` too) when the
  harness still reads that one in the project.
- A skill or agent that is in place for Grok says so when a line of your own in Grok's
  `config.toml` hides it: its name in `[skills] disabled`, or `false` under
  `[subagents.toggle]`. The row names the line. Loadout never writes it.
- A one-hook install warns when an overlapping shared hook can run twice for one
  call. Status marks the shared hook stale and gives the command to update it.
- Keep Grok hook refusals when child processes outlive the guard or its answer
  contains cut text, and report which hook calls reach a guard.
- Loadout installs manifest hooks for Grok. On Linux and macOS, a hook shared
  with Claude Code gets the same command in both settings files so Grok runs it
  once. The hook pane shows your manifest command and what each harness can
  enforce. Shared Windows hooks receive Grok's own input and show their limits.
- If you use Muse, the next `moxi loadout install` places your skills, agents,
  global instructions and MCP servers for it. The Loadout page and `status`
  show what Muse reads and which agent limits only hold in part, including
  MCP tools a Muse override gives the agent beyond its source limits. Use
  `moxi loadout disable KIND:NAME@muse` to remove an item's Muse
  placement, or list the harnesses you want in the item's `harnesses` setting.
  If Muse still reads a skill from another folder, status gives you the Muse
  setting that hides it.
- If an older Loadout put a project skill in `.agents/skills` for Codex alone
  and you use the default folders, the first install places it in `.codex/skills`
  and the second removes the old copy, so Codex may list it twice in between.
- Doctor warnings and failures say what is wrong in one sentence, and separate
  the instructions from the command. The module has a short summary.
- Loadout installs without asking about the global file. The file starts off unless
  your manifest sets a mode. The install list shows how to change it.
- When a harness still reads an item you switched off, Loadout's shelf, item pane,
  status and doctor show the path and the harness's switch when there is one. Grok's
  row names the skill or agent it takes, including a copy in your home when a project
  has none. It warns when a Claude agent can lose its tool limits. In Grok's
  `config.toml`, `[skills] disabled` and `[subagents.toggle]` hide the named item in
  every project, including your own copy. Remove the item's entry when you switch it
  back on.
- On Windows, Grok denies and asks for bare `Edit`, `Read` and `Write` also
  show as partial because some PowerShell commands fall outside those rules.
- Grok agent hook rows name MCP tools and command follow-ups as Grok sends them.
- Grok `Glob` denies and asks show as partial. Grok applies them to searches
  with `grep` and the rules leave directory listings open.
- Uninstall keeps an empty Grok settings section if you removed its last
  dotted entry while Loadout's entries were still installed.
- Loadout can add and remove rules and servers in Grok settings written with
  dotted keys. Removing the rules also restores your original table layout.
- Grok's global row keeps the state of an edited or out-of-date placement and
  explains which instructions Grok reads. Imports in prose and Claude files
  saved with a UTF-8 byte order mark are recognized.
- Loadout reports temporary file errors when it prepares a change to Grok's settings.
- The module description and example manifest now include Grok.
- The page checks whether Grok would read the same Claude files as in your terminal
  before it applies a change.
- `moxi loadout add --harness` now handles Grok and Pi. An item previously added
  for Claude alone can reach Grok on the next install if Grok is available and
  the item supports it. To keep it out, run
  `moxi loadout disable KIND:NAME@grok` in the item's scope before installing.
- On Windows, a Grok file pattern in a deny or ask shows that the rule only
  covers Grok's file tools.
- An agent's tool hooks show which Grok names to add if a guard checks `tool_name`.
- For an agent without a tool allowlist, Loadout names the denied command tools
  that Grok still gives it with the shell.
- Grok's global row reports when the shared text imports a file that only Claude reads.
- When Grok reads extra text from Claude or misses its own part, loadout names
  Grok's switch for reading Claude's instructions.
- Loadout checks both files Grok reads for global instructions. It keeps Grok's own
  copy when Claude's file cannot supply the text and reports extra or skipped text.
- Loadout keeps your spacing, commas and line endings when it edits Grok's settings.
- Loadout can remove its last Grok MCP server while keeping your empty server table.
- Loadout reports malformed Grok permission rules without interrupting install or status.
- If you use Grok, the next `moxi loadout install` gives it your skills, agents,
  global instructions, permission rules and MCP servers. The Loadout page and
  `moxi loadout status` show what reached Grok and which limits only hold in part.
  Run `moxi loadout disable skill:NAME@grok` to keep a skill's loadout placement
  out of Grok, or list the harnesses you want in the item's `harnesses` setting.
  Grok can still read copies from other harnesses.
- **Some agents and hooks that read `ok` will read `partly` after this update.** Nothing got
  worse: loadout now says what a harness doesn't hold, where it only left a note before or
  said nothing. In Codex that is every agent with a `tools` list, and each
  whose `disallowedTools` names something Codex has, skills included, since Codex takes
  none away, whatever an agent's file says. In both Codex and OpenCode
  it is an agent with `isolation`, `hooks`, or `permissionMode` `plan` or `dontAsk`, or one
  that denies a tool loadout doesn't know. In OpenCode it is also an agent with a `tools`
  list where a plugin of your own may add tools. You can't
  mend those, so they don't count among what needs you: if a limit has to hold, use that
  agent in Claude Code, or switch it off for the other harness. The README's new part, "What
  holds in each harness", lists them, and the ones you can mend, such as an OpenCode config
  that can't be read.
- An agent's `tools` and `disallowedTools` now hold in OpenCode. Before, the agent got every
  tool. Its file denies each tool the source doesn't allow, your MCP servers' tools and your
  own tool files included, and never allows anything, so it lifts no limit of yours. The next
  install rewrites those files. An agent of every project that shouldn't have MCP tools reads
  `partly`, since a project may add servers loadout can't see; the reason gives the key that
  closes that, and what the key leaves open.
- An agent whose `tools` list names nothing OpenCode or Codex has now reads `off` there and
  isn't placed; an older install's file for it is removed.
- A hook in Codex reads `ok` only when you have trusted it in Codex and every call it means
  reaches it. Codex skips one it doesn't trust without a word. The row says how to trust it,
  and it needs turns to tell whether you have. A hook on `Bash`, `Edit` or `Write` reads
  `partly` even then, and one on `Read`, `Grep` or `Glob` alone reads `off`.
- A hook whose matcher works in Claude Code and misses calls in Codex says so and gives the
  matcher that finds them in both: a list with commas or spaces (`Edit, Write`), and an MCP
  server or tool with a `-` in its name, which Codex spells with `_`. Where loadout can't be
  certain what a pattern finds, for a flag such as `(?i)` or a very large pattern, the hook is
  placed, reads `partly` and says so.
- Taking a hook out of Codex's `hooks.json` moves the ones below it up, and Codex then no
  longer trusts them. The run now says how many hooks that aren't loadout's that concerns.
- `moxi loadout take` and the page refuse an agent file from another harness's folder, such as
  OpenCode's: its limits would be lost in Claude Code. A `.md` is taken from Claude Code's
  folder alone, and a `.toml` from Codex's. The file is still listed, and `move-aside` still
  moves it.
- Adding or taking out one MCP server says which agents for OpenCode are out of date by it and
  need a whole `moxi loadout install`.
- The notes that no run had confirmed what loadout writes for Codex and OpenCode are gone:
  runs have. So are the note on each Codex hook about its trust and the doctor's line about
  it, since the hook's own row says it now.
- Fixed: in Replace's confirm, a harness where the item holds only partly was left out of the
  ones that keep what they have.
- Fixed: two patterns for OpenCode that spell the home folder differently, such as
  `~/.ssh/*` and `$HOME/.ssh/*` or the folder's full path, were taken for patterns of two
  places. A deny read `ok` though a later allow undid it, and an ask could go after your own
  deny and lift it. They are now compared as OpenCode compares them, with the home folder
  filled in, and still written as you spelled them.
- A new state, `partly`: an item is in place and doesn't hold in full in that harness. Its
  reason names the part, the exit code stays 0, and `status --json` says in `mendable`
  whether you can mend it. A permission rule for OpenCode that a later, laxer one overrules
  reads so, where it read `ok` with a note; so does an item's own table, such as `edit`,
  whose later entry undoes its deny or ask.
- The page and the doctor know that state. On the page such an item reads `holds partly`,
  with the reason; one you can mend stands under What needs you with what mends it, and
  one you can't is only marked. `moxi doctor` warns of one you can mend and says how.
- Fixed: where an item has several entries in one harness, such as an allow and a deny, the
  opened item on the page showed only the first one's state, so it could say `placed` of one
  that was in the way, changed or out of date. It now shows the state that needs you, with
  every reason, and the counts go by the same one. What still stands of an item that is off
  for a harness is said to go with the next install, not to get a new version.
- The page's shelf says `Not for Pi` (or another harness) of an item loadout has no place
  for there, and the Show lens dims it. Before, it looked as if the harness got it.
- The block on the shell's home counts the items that need you, and says so: `2 items need
  you`, where it said `2 items aren't ok`.
- Fixed: a table such as `edit` in `opencode.json` whose entries had been put in another
  order still read `ok`, although OpenCode obeys the last one that matches. It now reads
  `stale`, and the next install puts it right.
- An item of a kind a harness has no place for now has a row of its own there, `off` with the
  reason: a hook for OpenCode, and a hook or permission rule for Pi. Before, only a note at
  the end said so. The page shows the reason too, and no longer says you switched off an item
  that the harness doesn't take, nor offers to turn it on.
- On a machine without Pi, loadout no longer makes `~/.pi/agent`, and Pi has no rows in
  `status` or on the page. Pi counts as there once its folder holds something loadout didn't
  put in it; an item whose `harnesses` list names Pi goes there either way. If an earlier
  install made the folder for you, what it put there stays and is no longer kept up to
  date: `moxi loadout remove` for an item takes it out, or delete the folder. If Pi's
  folder is gone for a while, nothing of loadout's is forgotten: once it is back, the next
  install goes on where it was.
- Which harnesses loadout writes for, and what each one takes, is now one table in its code,
  and the folders come from the core's harness table. Every file, state and note stays as it
  was.
- Fixed: a hook, rule or global line you had in an account's own file before loadout wrote
  the same one for another account could be removed with its item, once the other account's
  file was a link to yours. It now stays.
- Fixed: of two items that share a permission rule, dropping or disabling one could take the
  rule out although the other still wants it: from a file two account folders share, with a
  third account in use, or while the harness has no row in the harness table.
- Fixed: after a change of account, the install removed an MCP server from the account in
  use instead of the old one. Each server is now removed from the account it was added to.
- Fixed: with two Claude (or Codex) account folders whose `CLAUDE.md` or settings file is a
  link to one file, an install under the other account took loadout's global text, hooks and
  permission rules out of that file, and removed a `CLAUDE.md` left empty. loadout now
  treats one file as one file whichever account folder leads to it, and leaves a file
  another account's folder still reaches when it cleans up after an account you no longer
  use.
- Fixed: in OpenCode, which obeys the last rule that matches, an allow or ask could undo a
  deny written before it. loadout now places its rules so that the stricter of two rules
  for one command holds, yours or another item's; your own entries keep their order. Rules
  in the wrong order read `stale`, and the next `moxi loadout install` puts them right.
  Where a later, laxer rule still wins, `status` and `install` name both. An allow that
  can't be written without lifting a deny or ask, because of a wildcard such as
  `"ba*": "ask"`, is left out and its item reads `blocked`.
- Fixed: a rule for `curl` in OpenCode also held for `curlish`. loadout now writes
  `curl *`, and the next install rewrites the older form; one you edited waits for
  `--replace`.
- Fixed: an item's own `bash` table under its `opencode` key replaced the shell rules of
  every other item. Its patterns now stand beside them.
- An OpenCode rule you had before loadout is changed only by `--replace`, also when the
  item that lists it changes. Of two items that decide one command differently, the
  stricter rule is written and the other item reads `blocked`; before, the item listed
  first won.
- With usage, what the skill counts cover and what they did not read stand under the page's
  tables. They stood above them and came a moment after the rows, so on a wide page the
  rows moved down and a click at that moment was lost or opened the row above.

## 0.1.7 (2026-12-24)

- The push asks each push address of its remote which branches and tags it has, and scans
  every commit one of them lacks, 200 at a time, saying how far it is on a long push. The
  question may ask you to sign in a second time. An address that doesn't answer within 90 s
  fails the push, with git's reason and the command that shows what git says. It needs
  repo's interface 4.
- The page is drawn with the shell's ui kit: a header with its title, its counts, `Add…`
  and `Settings › loadout`; what needs you, the kept lines and the folder each in one box;
  a toolbar over the shelf; and each shelf section one table of the kit's rows, with a
  heading row per module and per project. A row's chevron or line opens the item in the
  pane and stands open while the pane reads it; `j`, `k`, Enter and Escape move, open and
  close as before, and the focus goes back to the row. A read that fails after one that
  didn't is a failure notice over the last shelf, dim and with no act.
- A file `moxi loadout install --replace` moved aside and put back, because placing its own
  failed, is no longer listed as a kept copy with a command to bring it back: nothing is
  kept there.
- The copies an install keeps, what it says of a harness file it can't use or that changed
  while it planned, and uninstall's fix for one come from what the core tells loadout, no
  longer from the core's sentences. This loadout needs the core that tells it.
- Helper processes start with `-P`, so they run the same from every folder.
- Once loadout has placed something, a loadout folder that isn't there, or has no
  `loadout.toml`, stops `moxi loadout install` before it changes anything (exit 3). Its
  lines name the folder and the `source` setting, and what to do when the folder moved,
  when its disk isn't mounted, and to take everything out (an empty `loadout.toml`).
  `status` says the folder isn't there for each row an install would take out, `install
  --dry-run` exits 3, the doctor's manifest row reads `fail`, and the manifest's writes,
  `take`, setup and a module's install write no new manifest in its place. An empty
  `loadout.toml` that is there still removes everything, and `moxi uninstall loadout`
  still takes everything out.
- loadout's git calls go through the core's `moxi.git`. A git that was ended before it
  finished counts as no answer, like one that ran out of time: `install` doesn't place the
  target, and `status` says the would-commit check was skipped for it.
- With usage installed, the page shows how often each skill was loaded in the last 30
  days: a sparkline and count on its shelf row, the figure, the sessions and the last load
  in its pane, a `Most used` sort, and the skills loaded from outside your loadout with
  their counts. A skill no harness loaded reads `unused in 30 days`, and `Unused N`
  narrows the shelf to those and adds up their descriptions' characters. The page says so
  only when usage read every transcript; otherwise a line names what it did not read. A
  skill placed in a harness whose skill loads usage doesn't count (Pi) never reads unused,
  and its pane says so. The page asks usage to count again when the count is over 10 minutes old.
- Fixed: `Claude only` and the Show lens on the page turn off again. Once on, they stayed
  on until you opened another address.

## 0.1.6 (2026-12-18)

- Pi is a shipped loadout adapter. Its agent folder, including `PI_CODING_AGENT_DIR`
  and Pi's `file://` path form, takes the managed `AGENTS.md`, user skills and
  `mcp.json`; project skills default to `.pi/skills`. Pi has no loadout agent, hook or
  permission form. With the optional turns link, loadout refuses MCP names a launch
  registers, including each contributing module's own name even in a plain shell.
- When `push.sets` leaves out `private-names`, `moxi loadout push` checks whether any of
  the remote's push URLs reads without credentials. A public destination is also scanned
  for private names without private allowances; a private or unknown destination keeps
  the setting.
- Tests: the per-harness losses row writes its agent file as bytes, so it holds LF
  endings on Windows too, where a text-mode write gave CRLF and the served text didn't end
  in the row's LF line.
- The push's scan reads every line it judges through repo's shared reader of what a push
  adds (`read_added`, repo's interface 3), which the push now reaches repo through, and
  keeps no git reader of its own. What it refuses, allows and advises is unchanged.
- `moxi loadout push [--json]` commits the loadout folder and pushes its branch to the
  remote `push.remote` (default `origin`), through repo's committer, on demand only.
  Before anything is sent, secrets scans every commit the remote lacks, your own
  commits included (the lines each adds, its author and committer lines at `@author`,
  its message at `@message` and the paths of the files it adds at `@path`), and what
  the pass stages, with the sets `push.sets`
  (default `credentials` and `private-names`). A hit refuses the push and names its
  commit (or `staged`), path, line and rule, never the matched text (a line with several
  matches once, with their count), and says what to do: fix the file, rewrite a commit
  that still holds it (keeping merges, with another identity for a name in an author or
  committer line, and from `--root` for a commit with no parent), or keep a hit that is
  no secret in the repo's
  private allowlist. A push the remote rejects because it has commits this clone lacks
  says to pull them first. It prints `pushed`, `clean`, `refused` or `failed`, exiting
  0, 0, 3 or 1, and keeps the last result in `STATE/loadout/push.json`. It needs repo
  and secrets: the new `secrets` extra beside `repo`, and without either the push
  refuses with the `moxi install loadout --with ...` line that adds it. The `repo` extra
  asks for moxi-repo 0.1.3 or later and the `secrets` extra for moxi-secrets 0.1.1 or
  later, the first versions with the calls the push makes; neither is released yet.
- loadout has an API, interface 1 (`moxi_loadout.api`): `push()`, `push_state()` (on, or
  off with what is missing; never pushed; commits ahead of the remote and behind it; the
  last result) and `reads(harness)` (the global text files a harness reads through
  loadout). `moxi doctor loadout` gains a `push` row from `push_state()`: `off` without
  repo or secrets, `warn` after a refused or failed push or while the remote's branch
  has commits this clone lacks. After a refusal the row counts the hits by commit and
  kind and its fix says what clears them.
- `moxi loadout copy-back <kind>:<name>@<harness> [--user | --project P]` copies a hand
  edit in a harness's copy of an item (where the item is copied, not linked), or a file
  saved over loadout's link, into the item's source in the loadout folder. It acts only
  on a row that reads `blocked` because loadout's own placement was edited, runs under
  install's locks, keeps each of the folder's files it writes over or takes out under the
  core's `displaced/` folder first (`<stamp>/folder/<file name>`, named in `kept`), and
  refuses, writing nothing, when the row reads otherwise, the item's source isn't in the
  folder, the copy can't be read, or the copy holds a link the folder doesn't hold alike.
- A placement of loadout's edited where it stands that holds what its source holds now,
  as one does after `copy-back`, reads `stale`, not `blocked`: install moves it aside
  under `displaced/` and places the item again, with no `--replace`.
- On Windows each way back a run names (`kept`, each `back`) is one PowerShell line that
  ends `# PowerShell`: `Copy-Item`, `Move-Item`, `New-Item -ItemType Directory` for a
  folder to make first, and `; if ($?) { ... }` after a disable, in place of cmd's
  `copy /y`, `move /y` and `&&`, which PowerShell, the shell Windows Terminal opens,
  can't run.
- The page's `changed` problem for an edited copy offers `Copy your edit into the
  folder` beside Replace, through `/api/copy-back` (`{id, user, project, job}`), and
  names where each of the folder's files it wrote over is kept.

- The Loadout page is now a searchable shelf with source, module and project sections,
  a per-harness lens, a Claude-only filter and recent-change sorting. Each item opens in
  the shared reading pane with its description, harness lanes, generated forms, source
  files and recent commits; the pane can pop into a read-only window. The page also
  shows harness-folder strays and can move one into the loadout, records copies kept by
  page jobs until dismissed, and uses the shared keyboard, Markdown and responsive
  reading controls. New bounded reads are `/api/items`, `/api/item` and `/api/kept`;
  `/api/take` and `/api/kept-dismiss` provide the new desk actions.

- Three doctor rows that are `off` because a module is not installed now say which in
  a field of its own, `needs`, which `moxi doctor --json` writes: `projects` (needing
  projects), `git hook` while repo is absent (needing repo), and `module <name>` for an
  adopted skill whose module is not installed (needing that module; one installed but
  broken needs none). Their words are unchanged. loadout needs moxi 0.1.10 or later.

- Lines and the page name harnesses from the core harness table, including names added
  or changed in Moxi's settings.
- The page declares its harness names as a table whose keys are data, so the `ui`
  extra asks for moxi-ui 0.2.9 or later.
- Claude Code, Codex and OpenCode home-variable handling comes from the core harness
  table. Their files now follow `USERPROFILE` when a Windows environment has no `HOME`,
  and configured `~` paths expand under the supplied environment's home. For Codex this
  includes a quoted `CODEX_HOME="~/x"`, an edge where Codex itself does not expand the
  tilde. OpenCode's XDG fallback remains loadout's adapter rule.
- `moxi loadout status --json` gives the skills Codex brings itself as `codex_skills`:
  each folder holding a `SKILL.md` under `skills/.system` in Codex's home
  (`$CODEX_HOME`, else `.codex` in the home folder, on every system), with `name`,
  `path` and `description` (null when its `SKILL.md` gives none that reads). A folder
  that is absent, empty or laid out another way gives none, and an entry that isn't a
  folder holding `SKILL.md` is left out. The text and the exit code don't change, and a
  status scoped to a project section or to one item gives none. `/api/status` and
  `/api/view` give them too; a path is marked `path` and a description `redact`.


- A global block saved with CRLF line endings is loadout's still, as written. A Windows
  editor or git's autocrlf turns LF into CRLF without the text changing, and loadout read
  the block as "edited since loadout wrote it", so every later install left it and the
  run ended refused.
- Codex's rules file saved with CRLF line endings is loadout's still too, for the same
  reason: it no longer reads as edited, so install leaves it as it is and removes it
  when no item writes rules.
- A global block written into a file whose every line ends in CRLF is written in CRLF,
  and taking it out leaves the file's own endings. It went in as LF, so the file was
  left with mixed line endings, and taking it out left stray line breaks.
- The page no longer reads a link someone put over loadout's copy of a folder as an
  edit of the copy. On Windows a skill folder is placed as a copy, so a link to another
  skill there showed as loadout's copy edited; it is in the way, as a link over
  loadout's link already was.
- On Windows, where the account can make symbolic links, loadout reads its own links again:
  a link's target is read through `moxi.paths.link_target`, without the `\\?\` prefix
  Windows reads one back with. A global file's link loadout made read as a user's, and a
  link into a loadout folder that moved read as not loadout's.
- On Windows the preview reads the files of a folder it compares. It took every file
  for one swapped since it was listed, so it read none: a folder listing's stat holds no
  device or file id there, and the preview compared those with the opened file's. Each
  entry is now read again whole on Windows.
- `status`'s line for a failed automatic reinstall shows its time in the core's time
  settings (`time.zone`, `time.clock`) through `moxi.times`; `--json` keeps the record's
  UTC stamp. loadout requires `moxi>=0.1.12`.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- A project's Codex skills go to `.codex/skills` by default (`project_folders.codex.skills`),
  in place of `.agents/skills`, which other harnesses (Antigravity among them) read too.
  At user scope they follow the core's Codex row, now `$CODEX_HOME/skills`, else
  `~/.codex/skills`. The next `moxi loadout install` (or `moxi install`) places them in
  the new folders and removes loadout's own placements, and the ignore file it wrote,
  from the old ones; a file there loadout didn't place is left alone, and a
  `project_folders` entry you set yourself is kept.
- An agent can be a Codex agent's own file, `agents/<name>.toml` in the loadout folder
  (or an item's `source` ending in `.toml`). Codex gets it as it is, at user scope and in
  a project's `.codex/agents`; no other harness gets it, and its row for each reads `off`
  with `<name>.toml is a Codex agent; <harness> doesn't read a .toml agent`, so a
  Markdown form of the agent placed there before is removed. An agent found in both
  forms, a `.toml` file that isn't TOML, or one whose `name` isn't the item's is
  `bad-source`. `moxi loadout list` names the `.toml` source, and the page's Not listed
  shows a `.toml` agent no section lists, and its empty-state hint names
  `agents/<name>.toml`.
- An item's `[agent.<name>.codex]` keys apply to a `.toml` agent too: Codex gets a
  generated copy of the file with those keys laid over its top-level keys (a key the file
  has is replaced whole, comments and order kept), and the source file is never written.
- In a project section, a project's own `.codex/agents/<name>.toml` is found as the
  agent's source and read where it is, as a project's own Markdown agent in
  `.claude/agents` is; no other harness gets it, and its `[agent.<name>.codex]` keys
  aren't used, with a note. A project holding its own agent in both forms reads
  `bad-source` (clash).
- `moxi loadout take` takes a `.toml` agent from a Codex agents folder, copying it to
  `agents/<name>.toml`; it refuses one in another harness's agents folder, and a name
  the folder holds in either form.
- `moxi loadout status` lists, after its rows and under `not loadout's:`, each entry of
  a harness's skills or agents folder that no placement holds (not loadout's, not any
  module's, not tracked by git, not a dotted name), as information that changes no exit
  code. `--json` and `/api/status` give them as `strays`, each with `path`, `harness`
  and `kind`. Two new verbs act on one: `moxi loadout take PATH [--user | --project P]`
  copies it into the loadout folder as a source, lists it and installs it, the original
  kept under `displaced/`; `moxi loadout move-aside PATH` moves it under `displaced/`
  and prints the command that puts it back. When a move across volumes copies it whole
  but removes it only partly, `move-aside` exits 1 saying what is left may be only part
  of it and where the whole copy is.
- `moxi loadout status` says when the git hook's last automatic reinstall failed or ran
  out of time: its first line is `The last automatic reinstall failed (<when>): run moxi
  doctor loadout` until a clean install clears the record. `--json` and `/api/status`
  give it as `reinstall_failed`, `{at, text}`, or null.
- `moxi loadout install --replace` no longer places over a path git tracks, which left a
  deletion in that repo's `git status`. A `--replace` naming one is refused: `<path> is
  tracked by git in <repo>; untracking it is a commit in that repo`. Status shows the
  row as before, `would-commit`, but the page offers no Replace on it, and
  `/api/replace-preview` drops its `tracked` field, which can no longer be true.
- The git hook pieces reinstall only on the repo's main branch: the branch
  `origin/HEAD` points to, else git's `init.defaultBranch` where the repo has that
  branch, else `main` where it has one, else `master` (a repo `git init` made with no
  default set, never cloned), else `main`. A commit or
  merge on another branch, or on a detached HEAD, prints one line saying the change
  reinstalls when it reaches the main branch, and installs nothing.
- `moxi loadout install --replace` asks before it moves aside a skill or agent whose
  contents differ from what it would place, naming the files only on one side and the
  files that differ. Without a terminal (or with `--json`) such a replace is refused,
  naming the new `--accept-diff`, which places over it without asking. An occupant equal
  to loadout's is replaced as before, with no question. The page's Replace passes
  `--accept-diff`, since the page shows what it moves aside before it runs. A place that
  fails after the move puts the occupant back.
- `moxi loadout add --harness H` (it may repeat) lists an item for those harnesses only,
  in that section alone: the section's `disabled` switches it off for each harness not
  named, and its line names the harnesses it is on for. The page's Add has a `For`
  choice, every harness or one on this machine, and `/api/add` takes `harnesses`.
- `moxi loadout remove` takes the item's switches in that section's `disabled` out with
  it, so adding it again starts from every harness.
- The page draws a column only for the harnesses on this machine (a harness's home
  folder is there), and for one that isn't while something of loadout's, or in its way,
  still stands there; one it doesn't draw isn't counted, on the page or in the drift
  block. `/api/view` gives `present` and `shown`.
- A path section at or under a project's folder is that project's, as projects places
  the path: `/m/loadout/project/<key>` shows its items beside the key section's, and the
  Projects page's `Loadout` row names them, so the row and the view it links to agree.
  `/api/list` and `/api/view` give each section's `project`.

- The page's `Reading…` line, while its first read is out, shows once that read has
  been out 400 ms in every browser. In Firefox it could stay blank until something
  else redrew the page, since the page checked the wait against `Date.now()`, which
  Firefox coarsens. It now takes the wait from moxi-ui's `WaitClock`, so the `ui` extra
  asks for moxi-ui 0.2.6 or later.
- With the `ui` extra and projects, a `project-facts` component gives a project opened
  on the Projects page a `Loadout` row of the items its sections list, linked to
  `/m/loadout/project/<key>`. It reads only `/api/list`.
- The page is redrawn around what needs you. Placed comes first: each problem is an
  item and one word (`changed`, `in the way`, `not placed`, `out of date`, `would be
  committed`, `can't be read`), with its section, harnesses and why, and the fix with
  Install or Replace; Install all runs a whole install, and the counts say what each
  harness gets. Then the folder, with the files git hasn't committed, and the items in a
  grid with a column per harness, a section past twelve items folded by kind. An item,
  a kind or the global file opens in place, at an address of its own, with Turn off and
  Turn on, Turn on for every harness, Remove, and the global mode. Not listed shows the
  skills and agents in the folder that no section lists, each with Add. With projects,
  `/m/loadout/project/<key>` shows only what a project's sessions load. While the shell's
  environment differs from the terminal's, every act shows as its command, with Copy.
  The page reads again when shown, after each change and every minute; `Read again`, the
  `Other rows` list and the notes above the items are gone.
- Replace opens in place, not on the shell's sheet: it reads what the Replace would do
  (`/api/replace-preview`: what is moved aside or kept and where, the diff, what else the
  run changes, what the diff leaves out) and runs only once you press Replace. A line
  under each act says how it ended, Show opens its lines and rows, and each copy the run
  kept is named with the command that puts it back.
- No write of loadout's destroys bytes it can't show it wrote. What a write goes over
  that isn't loadout's (an edited or header-less generated agent file under `--replace`,
  an entry you edited or loadout didn't write, Codex's rules file, an occupant, an edited
  copy on a removal) is kept under the core's `displaced/` folder first, until you delete
  it. The run names each copy (`kept a copy of <target> at <copy>`; `--json` `kept`, with
  `back`, the command that puts it back), and `install --help` says how. A generated
  agent file without loadout's header now reads `modified`: install leaves it, and
  uninstall refuses while it is there. A generated file that is a link is refused.
  `--replace global:global@<harness>` keeps the edited generated global file under
  `displaced/` and names it in `kept`, where it went to loadout's backups.
- `moxi loadout global show --json`: each file gains `form`, what loadout adds there
  (`line`, `block`, `instructions`, `placed`, or `left` for a harness file loadout leaves
  as its own). `changes` is false for a file the next install leaves as it is: a JSON
  file whose spacing alone differs from loadout's read true.
- New reads for the page: `/api/view`, the rows `status` gives with what the page draws
  (how each item is placed and what fixes it, the sections and why one is refused, the
  items' notes, the global file); `/api/folder`, the folder's uncommitted and unlisted
  files and whether a commit installs it again; `/api/projects` gains `cause`.
  `/api/replace` and `/api/global-remove` are plain acts that take a `job` id from the
  page, in place of the shell's confirmation; `/api/status` and `/api/job` gain `kept`.
  No route is the gateway's.
- Every setting carries page fields, which `moxi config loadout show --json` prints
  and the settings page draws: a plain label, a line where the label can't carry it,
  and the unit of the backups kept. loadout needs moxi 0.1.9 or later.
- The global instruction file gains a part per harness. `global.md` is what every agent
  gets; `global.claude.md`, `global.codex.md` and `global.opencode.md`, beside it, are one
  harness's own text, found by name with no manifest key. A part is in use while its
  file exists, even empty. Each harness reads the shared text and its own part, never
  another harness's.
- Managed mode: Claude's `CLAUDE.md` gets a second `@` line for its part; the Codex block
  holds the shared text, a blank line and the part's text, and its marker names both
  files. A block of an empty shared text loses its blank line, an update made once.
- Managed mode, OpenCode: loadout writes a marked block in OpenCode's own `AGENTS.md`, as
  for Codex, instead of an `instructions` entry in `opencode.json`. The first install
  after the upgrade takes the old entry out (an emptied `opencode.json` stays as `{}`).
  OpenCode reads Claude's `~/.claude/CLAUDE.md` only while its own `AGENTS.md` is absent,
  so with the block there OpenCode stops reading Claude's text: text for OpenCode goes in
  `global.md` or `global.opencode.md`. A run of OpenCode 1.19.5 confirmed where it reads
  its `AGENTS.md`, so `status`'s note on what no run has confirmed for OpenCode names only
  the `opencode.json` shapes, and shows only while loadout writes into `opencode.json`.
- OpenCode's home is resolved as OpenCode does: `OPENCODE_CONFIG_DIR` when set, else
  `XDG_CONFIG_HOME/opencode`, else `~/.config/opencode`, for its `AGENTS.md` and
  `opencode.json`. A page job whose `OPENCODE_CONFIG_DIR` differs from the terminal's is
  refused.
- If-absent mode: a harness with a part gets a generated file of the shared text and its
  part, under loadout's state folder, placed where its global file is absent; a harness
  with no part still gets a link to `global.md`. The generated file's first line names
  the files and a hash; one edited by hand reads `modified` and keeps its placement until
  `install --replace global:global@<harness>` backs it up and writes it again. Only a
  whole install writes the global file, so a run scoped with `--user` or `--project`
  refuses that `--replace` (exit 3) and leaves the file as it is, and the page's Replace
  on a global row runs the whole install.
- Harness global files that are one real file (one a link to another, or to another
  harness's part) are left as they are and read `blocked`, so no harness reads another's
  part; uninstall refuses while one is recorded.
- `global show` and its `--json` name the files each harness reads (`harness`, `parts`);
  the page's global view lists them under each file. The doctor's global row names each
  harness's state and parts, and warns on Codex's `AGENTS.override.md`, harness files
  that are one file, an OpenCode `instructions` entry naming the global text, and
  OpenCode reading Claude's file while loadout's block isn't in its `AGENTS.md`. A file
  named like a mistyped part is noted.
- The page's confirmed act is `POST /api/global-remove` (was `/api/global-off`), with no
  old route.
- loadout needs moxi 0.1.8 or later, whose terminal record holds `OPENCODE_CONFIG_DIR`.
- loadout needs moxi 0.1.11 or later, for the core's harness file writer.
- A leading `~` in `CLAUDE_CONFIG_DIR` is the home folder, for `settings.json`,
  `CLAUDE.md` and `.claude.json` alike. It was taken as a folder named `~` under the
  folder loadout ran in.
- Claude's folder is found by the core (`moxi.paths.claude_home`), and harness files are
  read and written by the core's writer (`moxi.harnessfile`), which other modules that
  write Claude's `settings.json` share. What loadout writes, its backups and its lines are
  unchanged.

## 0.1.4 (2026-11-08)

- `moxi loadout global off` is now `moxi loadout global remove`, with no alias.

The first public release.

- loadout needs moxi 0.1.6 or later.
- The `ui` extra needs moxi-ui 0.2.3 or later, which has the selected colour.
- A switch that's on is filled with the theme's selected colour.
- Experimental: Codex's `hooks.json` and rules file, and everything loadout writes for
  OpenCode. No real run has confirmed them yet.
- The package metadata gains the README as its long description, keywords and
  classifiers.
- The README gains an install section and points to the example manifest.

## 0.1.3 (2026-11-07)

- A folder a module's own setup places at a path of its choosing (turns' Claude Code
  plugins) is left to that module: loadout's install listener, install and setup no
  longer take it over. New `moxi_loadout.adoption.at_its_folder`.

## 0.1.2 (2026-11-07)

- The `ui` extra needs moxi-ui 0.2, where the page-server base now lives as
  `moxi_ui.loopback`.

## 0.1.1 (2026-11-07)

- A page job asks ui's terminal check (interface 2) before it writes anything, and
  refuses with the check's line when the page's folders differ from the user's
  terminal's. loadout no longer records the harness homes itself.
- loadout needs moxi 0.1.4 or later.

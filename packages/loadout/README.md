# moxi-loadout

Your own skills, agents and settings, placed for each harness: Claude Code, Codex,
Grok, Muse, Antigravity, OpenCode and Pi. You keep one folder of your items and one manifest, `loadout.toml`, that says
which item goes where; `moxi loadout install` puts each item where each harness looks,
and `moxi loadout status` says what has drifted.

1. It reads the manifest: a user section for every session, project sections by path
   (or by project key, with projects installed), and the items' own tables. Every key is
   checked before anything is used, and an unknown one names the closest known key.
2. It writes the manifest through the core's comment-keeping TOML editor, holding a lock
   in its own state directory, so no lock file lands in your folder. Your choices of what
   goes where live in the manifest, so a second machine cloned from the folder installs
   what you chose; `moxi config loadout` holds only facts about this machine: the
   folder's place, how many backups to keep and each harness's project folders.
3. `moxi loadout install` plans the whole manifest through the core's one placer and
   applies what is in scope (`--user`, `--project P`, or one item's verb). Skills go to
   each supported harness's own folder at user scope. In a project they go in the folders
   `project_folders` names. Loadout keeps the folders you name yourself. Codex uses
   `.codex/skills` and `.codex/agents` by default.
   Grok uses `~/.grok` or `GROK_HOME`, with project folders `.grok/skills` and
   `.grok/agents`. Pi's project skills folder is `.pi/skills`. Grok, Muse, Antigravity and Pi
   get items by default when their home holds something loadout didn't put there
   (Antigravity's two folders, `~/.gemini/config` and `~/.gemini/antigravity-cli`, either one). An item whose
   `harnesses` list names one goes there either way. If a harness goes away, loadout
   keeps its existing placements until you remove the item or name the harness in it.
   Pi's agent rows are off. A project's own copies are placed from where they are.
   Codex, Grok, Muse, Antigravity and OpenCode agent files are generated
   from the Markdown one, and a hand
   edit to a generated file is kept and reported. Where a limit of the agent's doesn't hold
   there, its row reads `partly` (see "What holds in each harness"). An agent can instead be a Codex agent's
   own file, `agents/<name>.toml`, or a project's own `.codex/agents/<name>.toml`: Codex
   gets it as it is, and no other harness gets it, since none of them reads a `.toml`
   agent; its row for each other harness reads `off` and says so. An item's
   `[agent.<name>.codex]` keys are laid over the file's top-level keys in a generated
   copy, which is what Codex gets; your file is never changed. A project's own file is
   read where it is, so those keys aren't used there, and a note says so. An agent in
   both forms is `bad-source`. An item it can't resolve this run keeps its placements;
   only an item you drop or disable is removed.

   Muse uses `XDG_CONFIG_HOME/muse`, usually `~/.config/muse`, and requires a skill
   description. For project skills, Loadout places a copy in `.agents/skills` if Muse
   gets the skill and neither Claude Code nor Codex has it in the project. Loadout
   also reads project-owned skills already there. Codex and Muse use the shared copy
   while it stands. Grok, OpenCode and Pi can read it too, even if an item is switched
   off for them in Loadout. With no shared copy, Muse can use a project copy from either
   Codex or Claude Code. When a skill moves, one install places the new copy and a later
   install removes the old one after finding the new copy current.

   Muse reads project items in trusted folders only and reads project skills from the
   folder it starts in. Its project agents go in `.agents/agents` as regular files.
   A link anywhere in the agents folder makes Muse skip every agent in that folder.
   Muse starts neither MCP servers nor agents in untrusted folders.

   Antigravity (`agy`) reads `~/.gemini/config`: skills in `skills/`, agents in
   `agents/`, the global text in `AGENTS.md`, MCP servers in `mcp_config.json`; and its
   permission rules from `~/.gemini/antigravity-cli/settings.json`. No variable moves
   either folder. It reads nothing of Claude's or Codex's. A skill of the same name in
   `~/.gemini/antigravity-cli/skills` or `~/.gemini/skills` wins over loadout's, and the row
   reads `partly` and names that file; a module's skill without frontmatter isn't listed
   there and reads `blocked`. In a project its skills and agents go in `.agents/skills`
   and `.agents/agents`, always as copies: Antigravity ignores a link that leaves the
   project, without a word. A project skill for Antigravity stands as the shared copy in
   `.agents/skills`, which Codex and Muse read too, and a skill placed there for Muse is
   read by Antigravity as well. An agent wanted for both Muse and Antigravity in one
   project is Antigravity's: Muse drops a file with its `mainAgent` key, so Muse's row
   reads `off` and says why, and Muse gets its own file again once Antigravity no longer
   wants it.
4. It writes hooks, permission rules and MCP servers into each harness's own files,
   from the user section only (a project section that lists one is refused with a line):
   Claude's `settings.json`, Codex's `hooks.json` and a rules file of its own, OpenCode's
   `opencode.json` (permission rules and MCP servers; OpenCode takes no hooks, since it
   extends by plugins), Grok's `config.toml` and `hooks/moxi-loadout.json`, Muse's
   `settings.json`, Antigravity's `hooks.json`, `mcp_config.json` and
   `antigravity-cli/settings.json`, and Pi's `mcp.json`. Grok, Muse and Antigravity get
   hooks, permission rules and MCP servers. Pi gets MCP servers in `mcp.json` and its
   hooks and permission rules through loadout's own Pi extension, placed in
   `extensions/moxi-loadout/` in Pi's agent folder with one data file beside it; the
   extension stands only while a hook or a rule needs it and goes with the last one.
   Pi's agent files still read `off`: Pi has no place for them yet.
   With turns
   installed, a Pi MCP name that a Moxi launch
   registers is refused, including each contributing module's own name, so the file
   cannot shadow the launch's server. MCP servers for Claude and Codex go through their
   CLIs. Each file
   is read once and written once per run, backed up first. It removes only what it added:
   an entry you had first stays yours, and one you edited is left and reported until
   `--replace` takes it. A hook in Codex reads `partly` until you trust it there (see
   "What holds in each harness").

   Grok gets shell rules like `Bash(git status:*)` under `[permission]`. Put Grok's
   own rule strings in `[permissions.<name>.grok]`. If an existing `deny` or `ask`
   entry makes Grok skip the allows, loadout names that entry in the allow item's
   `partly` row. Grok expands both `${NAME}` and `$NAME` in MCP server entries.

   Loadout writes optional Muse MCP servers in strict JSON with `"schema_version": 1`.
   Muse supports local commands and HTTP servers. For `env`, `url` and `headers`, Loadout
   supplies an empty default for a bare `${NAME}`. An unset variable then arrives as
   an empty string. Muse passes command arguments through as written.

   Antigravity's servers go under `mcpServers` in `~/.gemini/config/mcp_config.json`,
   as `command`, `args` and `env`, or `url` and `headers`. Antigravity fills nothing in:
   a server with `${NAME}` in any value, or a command starting with `~`, reads
   `blocked`, since the text would reach the server as written. While an old
   `~/.gemini/antigravity-cli/mcp_config.json` stands and `~/.gemini/config/.migrated`
   doesn't, agy's next start moves the old file over the new one and loses what the new
   one held, so loadout writes no server and the rows say to start `agy` once. Each of
   Antigravity's files must stay plain JSON: one with a comment or a trailing comma is
   refused and left as it is, `mcp_config.json` too, though agy itself reads comments
   there.

   A Grok `Glob` deny or ask reads `partly`, with or without a pattern. Grok
   applies the rule to `grep` and the rule leaves directory listings open.

   On Windows, Grok `deny` and `ask` rules for `Edit`, `Read` and `Write` read
   `partly`, as do `Grep` rules with a pattern. Some PowerShell commands fall
   outside these rules, including with `GROK_SHELL=bash`. Shell rules
   can be bypassed through `cmd /c`, `powershell -Command` and `Start-Process`.
   The shell examples are from Grok 1.0.96.

   OpenCode obeys the last permission rule that matches. loadout places its rules so that
   of two rules for one command the stricter one holds, yours or loadout's: a deny over an
   ask, an ask over an allow. `"*"` is the base that the other rules are exceptions to.
   Your own entries keep their order, and only `--replace` changes one. Rules of loadout's
   in the wrong order read `stale`, and an install puts them right. Where a later, laxer
   rule still wins, such as your `"*": "allow"` after `bash`, the item reads `partly`: it is
   in place, it doesn't hold in full, and the reason names both rules. That is no error,
   and the exit code stays 0. An item's table for another tool, such as `edit`, keeps the
   order you give it: a stricter rule there goes after a laxer one, or the item reads
   `partly`. In another order in the file it reads `stale`. An allow or ask that would lift your own limit on `bash`, such as `"ba*": "deny"`
   above it, isn't written into your `bash`, and its item reads `blocked`. So does an allow
   that would cost a deny or ask of loadout's its place: with your `"ba*": "ask"`, a deny
   holds only after it, and an allow there would lift it.

   A shell rule for `curl` is written `curl *`, which OpenCode reads as `curl` alone or
   with arguments. A pattern in a table that is `~`, or starts with `~/` or `$HOME`, is
   compared with your home folder filled in, as OpenCode reads it, and is written as you
   spelled it. An item's own `bash` table under its `opencode` key follows the same
   order, so an allow in it is no exception to a deny. For an exception, take the deny out
   of the item and run `moxi loadout install`, since a deny of loadout's goes last and
   would still win. Then write both in your own `opencode.json`, the deny and after it the
   allow; loadout keeps your order.
5. The global instruction file, `global.md` in your folder, reaches every session in one
   of three modes: `off` (the default), `managed` (a line or a marked block added to your
   own file, which `moxi loadout global remove` takes out exactly) or `if-absent` (placed
   only where a harness has none). Text for one harness goes beside it in
   `global.claude.md`, `global.codex.md`, `global.grok.md`, `global.muse.md`,
   `global.antigravity.md`, `global.opencode.md` or `global.pi.md`. Claude gets an `@`
   line per file. Codex, Grok, Muse, Antigravity, OpenCode and Pi get
   one marked block in their `AGENTS.md`, rewritten by each install. Antigravity's is
   `~/.gemini/config/AGENTS.md`; by its docs it reads the first 24,000 bytes of a file, so
   a larger one reads `partly` and gives both sizes. In
   `if-absent` a harness with a part gets a generated file of both. OpenCode's `AGENTS.md`
   is under `OPENCODE_CONFIG_DIR` when that is set, else `XDG_CONFIG_HOME/opencode` or
   `~/.config/opencode`; while it exists OpenCode doesn't read Claude's
   `~/.claude/CLAUDE.md`, so text for OpenCode goes in `global.md` or its part.
   If Grok reads the shared text inline from `~/.claude/CLAUDE.md`, loadout gives it
   no second copy and its row points there. The row reads `partly` if Grok also reads
   Claude's part or skips `global.grok.md`. Set `agents = false` under
   `[compat.claude]` in Grok's `config.toml`, or set `GROK_CLAUDE_AGENTS_ENABLED=false`,
   to give Grok its own placement. Either setting also stops Grok from reading a
   project's `.claude/CLAUDE.md`. Grok gets its own placement when the file it reads
   from Claude only has an `@` import for the shared text. Grok's row reports an
   unreadable Claude file and keeps any placement error for Grok's own file.
   If you pasted an older copy of the shared text into your own `CLAUDE.md`,
   remove it or turn off Grok's reading of Claude's instructions, because Loadout
   can't recognize that copy and Grok reads it alongside the current text.
   Muse reads its own `AGENTS.md` first, even if that file is empty. Before adding it,
   Loadout warns if Muse will stop reading your text in the first file it finds among
   Muse's `CLAUDE.md`, `~/.claude/CLAUDE.md` and Codex's `AGENTS.md` (including
   `CODEX_HOME`), skipping the last two if `context.foreign_personal_rules` is false.
   Muse counts your text, Loadout's text and the markers after escaping, in
   UTF-8 bytes. The usable budget for the global file is 31,727 bytes in an untrusted
   folder and 65,263 in a trusted one. A project's `AGENTS.md` comes second and shares
   the trusted folder's budget. Muse leaves `@` imports as text.
   Only Claude follows `@` imports in the global text, including imports in prose.
   Grok and Codex receive the import line as written. Use absolute paths for these
   imports, since a relative path resolves against the file Claude reads.
   `global show --diff` previews the next install and names each harness's parts.
6. No placement lands where git would commit it. In a project tree it writes a
   `.gitignore` of its own, which ignores itself, before it places anything there; where
   a `.gitignore` of yours would leave a target committed, the target is not placed and
   the line names the entry to add.
7. It takes over the module skills you said yes to at `moxi install`, and writes them into
   the manifest, so a second machine places them too; there it places each one as its
   module and takes it over, so the module still asks about the rest. A skill the
   manifest disables stays off when its module is installed again. Removing a module
   skill, or dropping one of its harnesses from the manifest, lasts only until the
   module's next `moxi install`, which places it again if you said yes at the module's
   question. A folder a module's own setup places at a path of its choosing (turns'
   Claude Code plugins, say) is not a module skill: loadout leaves it to that module.
8. On install it writes an example manifest, every item commented out, into an empty
   folder and adds an OpenCode row to the core's harness table. Setup runs without
   questions. The global file starts off unless the manifest sets a mode.
9. With repo installed (`moxi install loadout --with repo`) and the folder in a git work
   tree, install registers two git hook pieces there, so a commit or a merge that
   changes the folder runs `moxi loadout install` in that work tree, while it is on the
   repo's main branch (the one `origin/HEAD` names, else git's `init.defaultBranch`
   where the repo has that branch, else whichever of `main` and `master` it has, `main`
   first). On another branch it prints one line and installs nothing; the change
   is placed when it reaches the main branch.
   The install runs with git's own variables taken out of its environment; one that
   fails prints the command to run and leaves a doctor record, which the next clean
   install clears. While the record stands, `moxi loadout status` prints first `The last
   automatic reinstall failed (<when>): run moxi doctor loadout`, and its `--json` gives
   the record as `reinstall_failed` (`{at, text}`, else null). `moxi config set loadout
   reinstall_on_commit false` turns it off, and the next install removes the pieces. Without repo, run `moxi loadout install` after a
   commit.
10. `moxi uninstall loadout` takes out everything it placed or wrote: harness entries, the
    global part, placements, its ignore files and the OpenCode row. Module skills from
    your own yes go back to their module; ones placed only because the manifest listed
    them are removed. When something it wrote was edited since, it refuses and removes
    nothing, naming each with its fix. repo's own uninstall listener takes the git hook
    pieces out.
11. `status`, `add`, `remove`, `enable`, `disable` and `list` show or change the manifest,
    each with `--json`, and `moxi doctor` shows loadout's rows: the manifest, entries
    that need you, the global file, hook programs, the projects link, the git hook pieces,
    the push and Codex's switches. `add --harness H` (it may repeat) lists the item for those harnesses
    only, in that section alone: the section's `disabled` switches it off for each other
    harness, so `enable` and `disable` change it later, and `remove` takes those switches
    out with the item. A plain `add` is for every harness. The line `add` prints names the
    harnesses the item is on for. Grok, Muse, Antigravity and Pi are included as loadout adapters. Any other
    harness the core's table has no row
    for is refused, and so is one an item's own `harnesses` leaves out.
12. `status` lists, after its rows and under `not loadout's:`, each entry of a harness's
    skills or agents folder (the user's, and each project section's) that no placement
    holds: not loadout's, not a module's, not tracked by git, and not a dotted name of
    the harness's or the tools' own. It is information; the exit code doesn't change, and
    `--json` gives them as `strays` (`path`, `harness`, `kind`). `moxi loadout take PATH
    [--user | --project P]` copies one into the folder as a source (`skills/<name>/`, or
    `agents/<name>.md`, or `agents/<name>.toml` for a Codex agent taken from a Codex
    agents folder), lists it in its own section unless you name one, and installs it,
    keeping the original under `displaced/` first. An agent is taken from two places only,
    a `.md` from Claude's agents folder and a `.toml` from Codex's. Any other is refused:
    another harness's names for tools mean nothing to Claude, so the agent's limits would be
    lost. It is still listed, and can be moved aside. `moxi loadout move-aside PATH`
    moves one under `displaced/` and prints the command that puts it back; a move across
    volumes that copies it whole but removes it only partly says so, naming the copy.
13. Where an item is copied rather than linked (a machine that can't link, or the core's
    `skills.form` set to `copy`), an edit made where the harness reads it lands in the
    harness's copy, not in your folder, and `status` reads it `blocked`; so does a file
    an editor saved over loadout's link. `moxi loadout copy-back <kind>:<name>@<harness>`
    (`--user` or `--project P` to name the section) copies that copy into the item's
    source in your folder and writes nowhere else, keeping each of the folder's files it
    writes over first (see "What a write keeps"). It refuses, writing nothing, for a row
    in any other state, an item whose source isn't in the folder, a copy that can't be
    read, and a link in the copy that the folder doesn't hold alike. After it the row
    reads `stale`, and the next install moves the harness's copy aside and places the
    item again, as a link or a copy as usual.
14. `status --json` also gives the skills Codex brings itself, as `codex_skills`: each
    folder holding a `SKILL.md` under `skills/.system` in Codex's home (`$CODEX_HOME`,
    else `.codex` in your home folder), with its `name`, its `path` and the
    `description` its `SKILL.md` gives (null when it gives none that reads). That folder
    is Codex's own, laid out by Codex; loadout only reads it. When it is absent (Codex
    not run yet), empty, or laid out another way, nothing is given for it: an entry that
    isn't a folder holding `SKILL.md` is left out. They are Codex's, not loadout's: the
    text and the exit code leave them out, and a status scoped to a project section or
    to one item gives none. `/api/status` and the page's `/api/view` give them the same
    way.
15. With repo and secrets installed, `moxi loadout push` commits the folder and pushes
    its branch, after secrets scans every line it would send (see "The push" below).

## What holds in each harness

Agents and hooks are written for Claude Code, and `ok` means that everything their source
asks for holds in that harness too. What doesn't makes the row `partly`, and the reason
names it; `status --json` says in `mendable` whether you can do something about it. What
follows is from runs of Codex 0.172.0, Grok 1.0.116, Muse 1.5.5 and OpenCode 1.19.5.

**An agent's limits**

| The source has | OpenCode | Codex | Grok | Muse |
|---|---|---|---|---|
| `tools`, or `disallowedTools` with a tool the harness has | each tool the agent may not have is denied by its name; `partly` for what the next list names | `partly`: no key of an agent file takes a tool away, edits and the shell included | Grok's own tool names, with `partly` for any limit it can't keep | Muse's own tool names. Its subagent tools and `work_status` stay available |
| `disallowedTools` with only tools the harness has nothing like, such as `Grep`, `Glob` or `TodoWrite` in Codex | `ok` | `ok` | `ok` when loadout knows the tool has no counterpart | `ok` when Loadout knows the tool has no counterpart |
| a denied name loadout doesn't know | `partly` | `partly` | `partly` | `partly` |
| a list that leaves out MCP servers | each server you have is denied; `partly` for an agent of every project, whose projects may add servers | `partly` | `mcpInheritance` limits the agent by server. Denying one tool denies its whole server | A `tools` list leaves out all MCP tools unless you name one in the item's `muse` table. Denying one source MCP tool denies them all |
| `isolation`, `hooks`, or `permissionMode` `plan` or `dontAsk` | `partly` | `partly` | keeps `isolation: worktree` and supported command hooks. `partly` for the two permission modes and unsupported hooks | `partly` |
| a `tools` list with nothing in it that the harness has | `off`, not placed | `off`, not placed | `partly`, with `read_file` alone | `off`, no copy placed |

- Loadout writes only denies for OpenCode, never an allow, so an agent file lifts no limit of
  yours. An entry such as `Bash(git:*)` can't be said there: in `tools` it is left out, and
  in `disallowedTools` it takes the whole shell away. A note says so.
- In OpenCode an agent also reads `partly` when it is denied `NotebookEdit`, `SendMessage` or
  `ListSkills` and keeps `edit`, `task` or `skill`, which do that work too; when it has a
  `tools` list and OpenCode a plugin that isn't Moxi's, which may add tools loadout can't
  see; and when one of OpenCode's config files can't be read, and it shouldn't have every
  MCP tool or its own keys allow something. Its own OpenCode keys can close each of these:
  the row then says nothing of it.
- In Codex `Skill` counts as a tool the agent has: Codex gives every agent the list of
  skills. `PowerShell` is the shell in both harnesses.
- An agent of every project that shouldn't have MCP tools reads `partly`, since loadout can't
  see which servers a project adds. `"*_*" = "deny"` in `[agent.<name>.opencode.permission]`
  closes that. It takes every MCP tool away, and OpenCode then refuses its file tools
  outside the project's folder too; a shell command can still reach there. It leaves two
  things open: a project's own plugin, and a tool file of a project's own whose name is one
  word.
- The item's own OpenCode keys come last. A limit of the source's that one lifts by its name
  is your choice. One that lifts a deny or an ask in your `opencode.json` makes the row
  `partly`, and the reason names both.
- The denies name the MCP servers OpenCode has, so an agent's row reads `stale` when you add
  one. `moxi loadout add mcp NAME` writes that server alone, and says which agents need a
  whole `moxi loadout install`.
- A Codex agent's own `.toml` file is Codex's already, and reads `ok`.
- Grok's row describes the agent as a subagent. When you run `grok --agent NAME` as
  the main session, Grok also tells it about the available skills.
- An agent with its own hook on a tool event reads `partly`. Grok sends its own
  names in `tool_name`. If your guard checks that field, add the Grok names shown
  for its matcher. For example, add `run_terminal_command` to a check for `Bash`.
  MCP tools arrive as `server__tool`, so a check for `mcp__own__ping` needs
  `own__ping` too.
  On Windows, agent command hooks run in PowerShell and read `partly` by default.
  Set `GROK_SHELL=bash` to make Grok use Git Bash.
- With `GROK_HOME` set elsewhere, Grok can still run an old agent from
  `~/.grok/agents`.
- Antigravity's file always holds `name`, `description`, `tools` as a list,
  `subagent: true` and `mainAgent: false`, and never a model of Claude's: it drops a
  file with a `tools` line of text or `model: opus` without a word. `tools` holds only the
  names a run of agy 1.6.7 showed to start an agent: `read_file` (for Read, Glob and Grep),
  `run_command` (Bash), `write_file`, `edit_file`, `search_web` (WebSearch and WebFetch),
  `invoke_subagent` (Agent and Task), `send_message`, `manage_task`, `schedule`,
  `define_subagent`, `manage_subagents`, `run_workflow` and `generate_image`. A source with
  no limit gets all thirteen, since leaving `tools` out gives no shell and no edits.
  Antigravity adds `manage_task` and `send_message` to every agent, and `call_mcp_tool`,
  `list_resources` and `read_resource` where an MCP server is set up, so an agent with a
  limit reads `partly` and names them; `manage_task` can type into a running shell. The
  `[agent.<name>.antigravity]` table takes `model` alone, `inherit`, `flash` or `pro`.
  An agent without a description reads `blocked`.
- Muse needs a description and a name made of lowercase letters joined by single
  hyphens. An agent with a tool named in its `muse` table can only start where that
  tool is available. For an MCP tool, its server must be running. For the shell, a
  project agent generated on Linux or macOS uses `bash` and `bash_input`. Windows
  uses `powershell` and `powershell_input`. Both use `monitor`. Run Loadout on the
  system where Muse will use the agent.

**Hooks**

OpenCode takes no manifest hooks. Codex gets manifest hooks as they are, and a hook there reads `ok` only when
you have trusted it and every call it means reaches it:

| The matcher means | In Codex |
|---|---|
| `Bash` | `partly`: text typed into a shell that is already running reaches no hook |
| `Edit` or `Write` | `partly`: an edit arrives as one patch in `command`, with no `file_path` |
| `Agent` | `partly`: it arrives as `spawn_agent`, with `agent_type` for `subagent_type` |
| `Read`, `Grep` or `Glob` alone | `off`, not placed: Codex reads and searches files through its shell |
| an MCP server's tools | holds, but for a name with a `-` (below) |
| `WebSearch`, `WebFetch`, `Skill`, `AskUserQuestion` or `SendMessage` alone | `off`, not placed: no call of theirs reaches a hook |
| everything, or no matcher | `partly`, for the reasons above |

- Codex starts no hook on `Notification` or `PostToolUseFailure`, so such a hook reads `off`.
- Claude Code takes a matcher of names with commas or spaces, such as `Edit, Write`, for a
  list. Codex takes it for a pattern that finds none of them. Write `Edit|Write`.
- Codex has `_` for each `-` in an MCP server's or tool's name. For a server `brave-search`
  write `mcp__brave[-_]search__.*`, which finds its tools in both. A hook that misses calls
  for either reason reads `partly`, or `off` when it would get none; the reason gives the
  matcher to write, and the row counts among what needs you.
- A pattern such as `mcp__[Gg]ithub__.*` is asked of every name an MCP tool can have, so its
  row reads `ok` or `off` only when that is certain. Where it isn't, the hook is placed, and
  the row reads `partly` and says that loadout can't tell which calls start it. That is so for
  a pattern that is very large, and for a form Claude Code and Codex may read differently: a
  flag such as `(?i)`, a named group, `\A` or `\Z`, `a++`, `[[:alpha:]]`. Write `[Bb]ash` for
  `(?i)bash`, and `^` and `$` for `\A` and `\Z`. Look-arounds and back-references Codex
  can't read at all, so a hook with one reads `off`.
- It stops a `SessionEnd` hook after the seconds its `timeout` gives, 3 at most, and after 1
  when it names none.
- A `SubagentStart` or `SubagentStop` matcher that names an agent only Claude Code has, such
  as `Explore`, reads `ok` once trusted, though no agent of that name ever starts in Codex.

**Codex's trust.** Codex skips a hook you haven't trusted, without a word. Start `codex` in a
terminal, type `/hooks` and trust it there; the row says when that is due, and counts among
what needs you. Loadout never writes that trust for you. It reads it through turns: without
turns, or while Codex's `config.toml` can't be read, the row stays `partly`, says that
loadout can't tell, and isn't counted among what needs you.

Codex keeps the trust by a hook's place in `hooks.json`. Loadout adds its hooks after yours
and changes one where it stands, which moves none of yours. Taking one out moves each hook
below it up, and Codex then asks for those again, your own included. The run that takes it
out says how many that aren't loadout's lost their trust.

**Grok's manifest hooks.** Loadout writes `hooks/moxi-loadout.json` in Grok's
folder. The Loadout hook pane shows the command from `loadout.toml` and each
harness's placement and limits. The runner gives your command Claude's event,
tool name and input fields where it can. A `PreToolUse` guard on `Bash` or
`Read` can read `ok`. `Edit` and `Write` read `partly` because a patch or a
hashline edit can omit `old_string` and `new_string`. A patch goes to the guard
once per affected file. One refusal blocks the patch. If Grok cuts a tool input
at 128 KiB, the runner refuses the call and asks you to send smaller pieces.
`Glob` and `LS` read
`partly` because a directory listing can omit the glob pattern. The web tools
also read `partly`: their hook calls have yet to be shown.

If a guard crashes, the runner writes one line to stderr and lets the call go
on in Muse, Grok or Antigravity, unless another part of the call was refused or limited.
Grok records the line in the session's `updates.jsonl` and keeps it off screen.

| Event | Best coverage through the runner in Grok 1.0.121 on Linux and macOS |
|---|---|
| `PreToolUse` | `ok` for tools and input fields covered by the runner |
| `PostToolUse` | `partly`, with Grok's `tool_response`. The runner skips failed shell calls |
| `PostToolUseFailure` | `partly`, for MCP errors only |
| `UserPromptSubmit` | `partly`. Grok drops added text and can start the hook in a subagent |
| `SessionStart` | `partly`. Grok drops added text. `new` maps to `startup` and `load` to `resume` |
| `SessionEnd` | `partly`. Grok also starts the hook for each subagent |
| `Stop` | `ok`. The runner uses the end of the turn |
| `SubagentStart` | `partly`. Grok ignores a stop here |
| `SubagentStop` | `partly`. A stop ends the subagent only |
| `PreCompact` | `partly`. Grok compacts even when the hook refuses |
| `PostCompact` | `ok` for `auto` and `manual` |
| `Notification` | `ok` for `permission_prompt` |
| `PermissionRequest` | `off`. Loadout has no Grok placement for this event |

Grok tool names vary by tool set. The table lists the names a manifest hook can
receive directly. An empty cell means the set has no corresponding name in
Loadout's hook table.

| Claude matcher name | Normal | Cursor | Hashline | Codex |
|---|---|---|---|---|
| `Agent`, `Task` | `spawn_subagent` | `Task` | `spawn_subagent` | |
| `AskUserQuestion` | `ask_user_question` | `AskQuestion` | `ask_user_question` | `ask_user_question` |
| `Bash` | `run_terminal_command`, `monitor` | `Shell` | `run_terminal_command`, `monitor` | `run_terminal_command` |
| `CronCreate` | `scheduler_create` | | `scheduler_create` | |
| `CronDelete` | `scheduler_delete` | | `scheduler_delete` | |
| `CronList` | `scheduler_list` | | `scheduler_list` | |
| `Edit`, `MultiEdit` | `search_replace` | `StrReplace` | `hashline_edit` | `apply_patch` |
| `EnterPlanMode` | `enter_plan_mode` | | `enter_plan_mode` | `enter_plan_mode` |
| `ExitPlanMode` | `exit_plan_mode` | | `exit_plan_mode` | `exit_plan_mode` |
| `Glob` | `list_dir` | `Glob` | `list_dir` | `list_dir` |
| `Grep` | `grep` | `Grep` | `hashline_grep` | `grep_files` |
| `LS` | `list_dir` | | `list_dir` | `list_dir` |
| `LSP` | `lsp` | | `lsp` | |
| `ListMcpResourcesTool` | | `ListMcpResources` | | |
| `Monitor` | `monitor` | | `monitor` | |
| `NotebookEdit` | | `EditNotebook` | | |
| `PowerShell` on Windows | `run_terminal_command`, `monitor` | `Shell` | `run_terminal_command`, `monitor` | `run_terminal_command` |
| `Read` | `read_file` | `Read` | `hashline_read` | `read_file` |
| `ReadMcpResourceTool` | | `FetchMcpResource` | | |
| `TaskOutput`, `BashOutput` | `get_command_or_subagent_output`, `wait_commands_or_subagents` | `AwaitShell` | `get_command_or_subagent_output`, `wait_commands_or_subagents` | `get_command_or_subagent_output` |
| `TaskStop`, `KillShell`, `KillBash` | `kill_command_or_subagent` | | `kill_command_or_subagent` | `kill_command_or_subagent` |
| `TodoWrite` | `todo_write` | `TodoWrite` | `todo_write` | `todo_write` |
| `ToolSearch` | `search_tool` | | `search_tool` | `search_tool` |
| `WebFetch` | `web_fetch` | | `web_fetch` | |
| `WebSearch` | `web_search` | | `web_search` | |
| `Workflow` | `workflow` | `workflow` | `workflow` | |
| `Write` | `write` | `Write` | `write` | `write`, `apply_patch` for new files |
| `mcp__server__tool` | `use_tool` | `CallMcpTool` | `use_tool` | `use_tool` |

For MCP calls the runner uses the server's name and tool name to build
`mcp__server__tool` and gives the guard the server's own input fields.
These hooks read `partly` because the runner lacks Claude's `mcp_server` field.
Grok's direct input can instead name the call `server__tool`, with server fields
in `tool_input` or `arguments`. Tools with no Claude name keep their Grok name,
including Cursor's `Delete`.

| Grok tool sets | Grok tool | Input mapping |
|---|---|---|
| normal, hashline, codex | `ask_user_question` | `questions[].multi_select` → `questions[].multiSelect` |
| normal, hashline, codex | `use_tool` | `tool_input` → `server fields`, `tool_name` → `MCP tool name` |
| normal, hashline | `list_dir` | `target_directory` → `path` |
| normal | `read_file` | `target_file` → `file_path` |
| hashline | `hashline_read` | `target_file` → `file_path` |
| codex | `apply_patch` | `patch` → `patch` |
| codex | `grep_files` | `include` → `glob` |
| codex | `list_dir` | `dir_path` → `path` |
| cursor | `AskQuestion` | `questions[].allow_multiple` → `questions[].multiSelect`, `questions[].prompt` → `questions[].question` |
| cursor | `CallMcpTool` | `arguments` → `server fields`, `server` → `MCP server name`, `toolName` → `MCP tool name` |
| cursor | `EditNotebook` | `target_notebook` → `notebook_path` |
| cursor | `Glob` | `glob_pattern` → `pattern`, `target_directory` → `path` |
| cursor | `Read` | `path` → `file_path` |
| cursor | `Shell` | `working_directory` → `cwd` |
| cursor | `StrReplace` | `path` → `file_path` |
| cursor | `Write` | `contents` → `content`, `path` → `file_path` |

On Linux and macOS, when Grok reads Claude's settings and both get the hook,
Loadout puts the same longer command in both files. If hooks with the same
command could both run for one Claude call, including hooks you added directly
to Claude's settings, Loadout keeps the plain command and the Grok rows read
`partly`. If you install one hook and its command overlaps an installed shared
hook, the shared hook keeps its command and reads `stale` because the command
can run twice for one call until you run `moxi loadout install`. A plain command
receives whatever input Grok supplies, including
cut text. Grok runs identical commands
once. The extra shell test sends Grok's call to the runner when it exists and is
executable. Claude runs your original command. If you remove Moxi by hand,
Claude and Grok still have the shared command and fall back to your original
one. In Grok that fallback gets Grok's own input. A Grok entry that calls the
runner directly needs the Moxi installation to run. Use
`moxi loadout disable hook:NAME@grok` before removal to take out Loadout's Grok
entry and restore the plain Claude command. Use `moxi loadout install` to
rebuild a missing hook table once the runner is available.

On Windows, a hook shared in both files keeps the original matcher and
command. Grok uses PowerShell by default and sends its own event, tool names
and fields. Write a command that works in both harnesses' shells, for example
a script invoked by Python, and accept both sets of names in the script.
For a shell guard, check `Bash`, `run_terminal_command` and `Shell` and read
`command`. For a file read, accept `file_path`, `target_file` and `path`.
The Grok row names the differences for your matcher. Claude matchers can miss
`monitor`, `apply_patch` and `grep_files` calls. A hook with no matcher receives
`apply_patch` in the `patch` field. On Windows a shared command receives cut
input as Grok sends it. A Grok-only entry gets translated input, including
PowerShell text in shell calls. Its row reads `partly` because Windows runs
covered only the normal tool set and a subset of hook answers.

On Windows, Git Bash turns two backslashes in a hook command into one. Quote
the path or use single backslashes.

**Muse's manifest hooks.** Loadout adds hooks to Muse's `settings.json` for all
projects. The runner supplies Claude-style input where it can. Before a tool
call, `Read`, `Write` and `Edit` file guards can read `ok`. A `Bash` guard
covers shell commands and `monitor` and reads `partly` because text typed into
a running shell reaches it only by Muse's own tool name. On Windows, shell
commands are PowerShell. The runner can start from a local Windows drive,
including a path with spaces. A runner on a network path reads `off`.

Muse records the runner's stderr line for a crashed guard in the session's
`session.jsonl` and keeps it off screen. The runner omits Claude-only response
fields such as `sessionTitle` and keeps the fields Muse takes for that event.

| Event | Coverage through the runner in Muse 1.5.5 |
|---|---|
| `PreToolUse` | Can refuse a call or translate changed input back to Muse |
| `PostToolUse` | Receives Muse's `tool_response`. A hook can add context. With `updatedToolOutput` or `updatedMCPToolOutput`, the original tool output stands |
| `PostToolUseFailure` | Runs on failures. A hook can stop the run |
| `PermissionRequest` | A deny refuses the call and the session continues, even with `interrupt`. An allow with `updatedInput` or `updatedPermissions` leaves the approval pending. Muse keeps approvals it requires |
| `UserPromptSubmit` | Can block the prompt or add context |
| `SessionStart`, `SessionEnd` | `startup` and `compact` for start, `other` for end |
| `Stop` | Can block. Muse drops added context |
| `SubagentStart`, `SubagentStop` | Runs for subagents. A matcher on agent type reads `off`. A block at stop is the only answer shown there |
| `PreCompact`, `PostCompact` | Automatic compaction, with Muse's `hard` reported as `auto`. A refusal at `PreCompact` ends the whole run |
| `Notification` | `off`. Muse has yet to be shown to start the hook |

An `ask` before a tool call reaches Muse as an approval request only in
`default` permission mode and with the original input. When approvals are off,
or an ask changes the input, the runner denies the call. A hook that
returns `defer` before a tool call also denies it.

| Muse tool | Input mapping |
|---|---|
| `bash`, `monitor`, `powershell` | `timeout_ms` → `timeout` |
| `edit_file` | `find` → `old_string`, `path` → `file_path`, `replace` → `new_string` |
| `read_file`, `write_file` | `path` → `file_path` |
| `search` | `glob` → `glob`, `paths` → `path` |

Shell `workdir` sets the directory the guard runs in. A hook sees absolute
file paths. Each part of an `edit_file` call's `edits` list is sent as a
separate edit, and one refusal blocks them all. The runner passes `search`
paths and globs to Claude's fields when each list has one entry. Longer
lists stay in Muse's shape. Changing a Claude-only field such as
`run_in_background` or `replace_all` refuses the call.

MCP calls keep the server's input fields. The runner uses server names from
Muse's settings to distinguish dashes from underscores in tool names.
When the spelling is ambiguous it tries both. These hooks read `partly`
because the runner lacks Claude's `mcp_server` field. `WebFetch` receives
the URL alone and `WebSearch` receives the query alone. Tools with no Claude
name keep their Muse name. Muse does not start a guard for `write_todos`
(`TodoWrite`) or its reviewer's `submit_reminder_decision`.

Muse clears most environment variables. Hooks can receive `HOME`, `PATH`,
`TERM`, `TMPDIR`, `TEMP`, `TMP`, `MUSE_SESSION_ID`, `MUSE_THREAD_ID`,
`TRACEPARENT`, proxy variables and `SHELL` when set. Linux and macOS runs also
showed `PWD`, `SHLVL`, `_` and `LANG` or `LC_CTYPE`. Windows runs showed
`PATHEXT`, `COMSPEC`, `SYSTEMROOT`, `WINDIR` and `PROMPT`. Loadout adds
`CLAUDE_PROJECT_DIR` for the session directory. Use absolute paths for
programs your guard needs.

**Muse's permission rules.** With the Moxi turns module installed, portable
`ask` and `deny` shell rules cover commands in every project, including
`monitor`. Prefixes match whole words. A rule for `git push` covers
`/usr/bin/git push`, compound commands, command substitutions and commands
passed to a nested shell. Deny takes precedence over ask. When the reader
cannot follow a command, as with an unclosed quote, a variable in the
command name, code passed to `eval`, or text typed into a running shell,
the rule applies if its first word occurs as a whole word. Without turns,
new placements are blocked. Rules already in place use the same first-word
check until turns is restored. An ask denies the call when approvals are off.
An allow leaves Muse's approvals in place and reads `partly`.

Muse silently lets calls through if you remove Moxi by hand and the hook
runner or table is gone. Use `moxi loadout disable hook:NAME@muse` or
`moxi loadout disable permissions:NAME@muse` to remove a Muse placement.
To recover a missing runner, restore the Loadout installation, then run
`moxi loadout install` to rebuild missing entries and the table.

**Antigravity's manifest hooks.** Loadout adds hooks to `~/.gemini/config/hooks.json`
for all projects, under one hook name of its own, `moxi-loadout`. Your own hooks in that
file stay as they are, and stay at uninstall; a file loadout made goes with its last hook.
Each entry starts the runner alone, which hands your command agy's call in Claude's
event, tool names and input fields, and writes agy's answer itself: agy drops a whole
answer that holds one key it doesn't know. `PreToolUse` and `PostToolUse` get a matcher
group whose matcher lists agy's own names, whole, for each call your matcher means, or
`*`. `SessionStart` and `Stop` get a plain handler, since a matcher group there makes agy
run no hook in the file. The timeout is always written, a second longer than the hook's;
agy's own is 30 seconds. On Linux and macOS the entry is the runner's path and its
arguments as quoted words. On Windows it is Muse's form, `cd /d <folder>&&.\moxi-loadout-hook.exe
antigravity ...`, which cmd.exe runs.

Every hook reads `partly` in Antigravity, and all of it was shown with agy 1.6.7 on
Linux; on Windows each row says so too.

| Event | Coverage through the runner in Antigravity 1.6.7 on Linux |
|---|---|
| `PreToolUse` | `partly`. Antigravity drops text a hook adds before a call, and a changed input is refused except a command's |
| `PostToolUse` | `partly`. Antigravity takes only a replaced result after a call, so a block's reason, a stop's reason and added text follow the tool's result, nothing follows a failed call, and nothing after a call stops Antigravity |
| `SessionStart` | `partly`. Nothing at SessionStart stops an Antigravity session, and only added text reaches it |
| `Stop` | `partly`. Antigravity drops text a Stop hook adds, and a block runs one more model call |
| `UserPromptSubmit` | `off`. No run has shown Antigravity start a UserPromptSubmit hook |
| `SessionEnd` | `off`. No run has shown Antigravity start a SessionEnd hook |

Every other event reads `off`, and so does a matcher on `SessionStart`, since agy's input
names no source. Before a call, exit 2, `deny`, `block`, `ask`, `defer` and
`continue: false` all reach agy as its one answer that surely stops a call,
`{"decision": "deny", "reason": ...}`. A changed `command` goes out as agy's `overwrite`
of `CommandLine`. Any other changed input refuses the call, and so does an `ask` with a
changed input. An `allow` gives agy no answer. After a call, a replaced result goes out as
agy's `overwriteResult`; a block's reason, exit 2's stderr and added text go out there
too, after the tool's own result. At `SessionStart`, added text and plain output become
one `systemMessage` step in agy's `injectSteps`. At `Stop`, a block goes out as
`{"decision": "continue", "reason": ...}`, which runs one more model call with its reason,
and agy's `continuationActive` reaches your hook as `stop_hook_active`.

| Antigravity tool | Claude name | Input mapping |
|---|---|---|
| `edit_file` | `Edit` | `Path` → `file_path`, `Replacement` → `new_string`, `Target` → `old_string` |
| `invoke_subagent` | `Agent`, `Task` | `Prompt` → `prompt` |
| `read_file` | `Read` | `Path` → `file_path` |
| `run_command` | `Bash`, `PowerShell` | `CommandLine` → `command` |
| `write_file` | `Write` | `Content` → `content`, `Path` → `file_path` |

Other fields keep agy's names. Each part of an `edit_file` call's `Edits` list is sent as a
separate edit, and one refusal blocks them all. Changing a Claude-only field such as
`replace_all`, `description`, `run_in_background` or `timeout` refuses the call. A
`search_web` call goes to a hook on `WebSearch` or `WebFetch`, with agy's query and one
domain. An MCP call reaches the hook as `mcp__<ServerName>__<ToolName>` with `Arguments`
as its input, and reads `partly` because the runner lacks Claude's `mcp_server` field.
`ask_question`, `send_message`, `list_resources` and `read_resource` go under Claude's
`AskUserQuestion`, `SendMessage`, `ListMcpResourcesTool` and `ReadMcpResourceTool`, with
agy's fields, and read `partly` since Claude's fields there haven't been shown. Other
tools keep agy's names: `call_mcp_tool` when a field is missing, `define_subagent`,
`generate_image`, `manage_subagents`, `manage_task`, `run_workflow`, `schedule`, `swarm`
and `update_steps`.
A hook on `Bash` reads `partly`: text typed through `manage_task` into a running command
doesn't reach it. On Windows the commands are PowerShell.

agy runs equal hooks twice. An entry of yours with the same command stays, and the row
says it runs twice. One entry of a wrong type in any hook of the file, or
`"enabled": false` under `moxi-loadout`, and agy runs none of loadout's hooks, without a
word: loadout's rows then read `partly` and name the entry. A comment in the file is
refused and the file left as it is.

Antigravity silently lets every call through if you remove Moxi by hand and the hook
runner or table is gone. Use `moxi loadout disable hook:NAME@antigravity` before removal
to take out Loadout's entry. To recover a missing runner, restore the Loadout
installation, then run `moxi loadout install` to rebuild missing entries and the table.

**Antigravity's permission rules.** Rules go under `permissions` in
`~/.gemini/antigravity-cli/settings.json`, beside agy's own keys, as a prefix of whole
words: `command(git status)` matches `git status` and `git status -s`, not `git statuses`.
A star there is a letter, so none is written. On Windows a prefix rule matches only the
whole line by agy's docs, so loadout writes `command(regex:git status( .*)?)`, each word
escaped; that form is known from the docs alone and reads `partly`. The item's own
`[permissions.<name>.antigravity]` takes `allow`, `ask` and `deny` lists in agy's form;
one agy would ignore without a word, such as `Bash(git status:*)`, a trailing ` *` or
`:*`, a leading space or an unknown action, reads `blocked` and is named. Deny beats ask,
and ask beats allow. agy splits `&&` and `;`, but a deny doesn't see inside `$(...)`,
`bash -c '...'` or a command named by its full path, such as `/usr/bin/git push`: agy
asks there instead. A new rule takes effect in a new agy session.

**Pi's manifest hooks and permission rules.** Pi has no hook or rule file of its
own, so loadout places one small extension of its own, `extensions/moxi-loadout/`
in Pi's agent folder (`$PI_CODING_AGENT_DIR`, else `~/.pi/agent`), only while a
hook or a permission rule needs it. It holds `index.ts` and one data file,
`moxi-loadout.json`, beside it that names the runner, the hook table, and for
each event the hooks and the Pi tools each is started for. It stands with
`--replace` rules like every other file loadout places: an edit of `index.ts`
isn't overwritten without `--replace`, the folder goes with the last hook or
rule, and a file of yours in it keeps the folder. Pi reads extensions at start
and at `/reload`, so a new one takes effect then. `pi --no-extensions` runs
without any of it, and an extension runs with your full rights inside Pi, as
Pi's own docs warn for every extension.

The extension starts the runner, `moxi-loadout-hook pi <table> <name>`, with an
argument list and no shell, hands the event over on stdin and applies the
runner's answer, which is loadout's own form: a refusal with its reason, an ask
with its reason, a whole changed input under Pi's names, text to add, a replaced
result, or a stop of the turn. Its fields are `decision` and `reason` for a
refusal or an ask, `updatedInput` for a changed input, `additionalContext` for
text to add, and `updatedToolOutput` for a replaced result; a field outside
that list is a fault and never a yes. It holds no reading of rules, matchers or names
itself. A file, table or runner that is gone or can't be read lets the call go
on, with one warning a session, and `status` tells it. A hook that fails in any
other way lets the call go on too, and the extension shows the runner's one
line about it. Before a call the hooks that match run side by side: a refusal
wins over an ask, an ask over a changed input, and two hooks that change one
input differently refuse the call. A changed input takes the place of the whole
input. An ask is Pi's own confirm dialog with the tool, the whole command or
path, and the reason; with nobody to ask, the call is refused and the reason
says so, and a dialog that is closed, aborted or fails is a no. Several asks
for one call are one dialog. A call inside a `codemode` script comes by the
same way and is judged like any other; what you type with `!` starts no hook.
When Pi's own handlers of other extensions change a call after loadout's, nobody
judges it again.

| Event | Coverage through the runner in Pi |
|---|---|
| `PreToolUse` | partly. No live run has shown this event through loadout's Pi extension yet, and Pi stops early only when every call of a batch is refused with terminate |
| `PostToolUse` | partly. No live run has shown this event through loadout's Pi extension yet |
| `PostToolUseFailure` | partly. No live run has shown this event through loadout's Pi extension yet |
| `UserPromptSubmit` | partly. No live run has shown this event through loadout's Pi extension yet |
| `SessionStart` | partly. No live run has shown this event through loadout's Pi extension yet |
| `SessionEnd` | partly. No live run has shown this event through loadout's Pi extension yet |
| `Stop` | partly. No live run has shown this event through loadout's Pi extension yet |
| `PreCompact` | partly. No live run has shown this event through loadout's Pi extension yet, and text for the summary is lost there |
| `PostCompact` | partly. No live run has shown this event through loadout's Pi extension yet |
| `Notification` | off. Pi starts no Notification hook; only extension dialogs come near it |
| `PermissionRequest` | off. Pi asks nobody by itself, so no PermissionRequest hook starts |
| `SubagentStart` | off. Pi has no subagents for loadout's extension to report |
| `SubagentStop` | off. Pi has no subagents for loadout's extension to report |

The hook sees a prompt's text before Pi opens a `/skill:` or a template. A
prompt an extension sent isn't yours and starts no hook. At `SessionStart`,
`startup`, `resume` and `fork` keep their names, `new` is `clear`, and a
compaction starts the hooks for `compact`; `reload` starts none. At
`SessionEnd`, `new` is `clear`, `resume` is `resume`, `quit` and `fork` are
`other`, and `reload` starts none. After an abort Pi doesn't come to `Stop`.
At `PreCompact`, `manual` is `manual` and `threshold` and `overflow` are
`auto`; a block cancels, and text for the summary is lost. Text a hook adds
before a call reaches the model with that call's result, and for a refused
call it stands in the reason. After a call, the tool's own result stays whole
and first, images too, and its structured content goes back with it; added
text, a block's reason and exit 2's stderr stand behind it, and a replaced
result takes the text's place.

| Pi tool | Claude name | Input mapping |
|---|---|---|
| `edit` | `Edit` | `newText` → `new_string`, `oldText` → `old_string`, `path` → `file_path` |
| `read` | `Read` | `path` → `file_path` |
| `write` | `Write` | `path` → `file_path` |

Pi's `bash` is `Bash` and its `powershell` is `PowerShell`, and a `powershell`
call counts for a matcher on `Bash` too; on Windows Pi's `bash` is Git Bash, as
Claude's is. `grep` is `Grep` and `find` is `Glob`, `ls` is `LS`, and an MCP
tool is `mcp__<server>__<tool>` already; any other tool keeps its own name.
`path` is `file_path` for `read`, `write` and `edit`, always absolute. An
`edit` holds `edits`, whose parts are asked about once each, one refusal
refuses the call, and a changed part goes back to its own place. Fields a
guard gets beside the mapped ones: `command` for `bash` and `powershell`;
`offset` and `limit` for `read`; `content` for `write`; `pattern`, `path` and
`glob` for `grep`; `pattern` and `path` for `find`; and `path` for `ls`. Pi's
`timeout` is in seconds where Claude's is not, so a guard doesn't get it;
`grep`'s `ignoreCase`, `literal`, `context` and `limit`, `find`'s `limit` and
`ls`'s `limit` have no Claude fields, so a guard doesn't get them either, and
each row says so.

**Pi's permission rules.** With turns installed, the runner judges every
`bash` and `powershell` call, after any hook has changed it. Deny beats ask,
and prefixes match whole words, inside compound commands too. An ask asks
through the extension's dialog, and with nobody to ask the call is refused.
An allow rule does nothing in Pi: Pi asks nobody by itself, so an allow lifts
no ask and no deny, and an ask wins over an allow. Without turns the rows read
`blocked` and say what to install.

Pi silently lets calls through if you remove Moxi by hand and the extension,
the runner or the table is gone. Use `moxi loadout disable hook:NAME@pi` or
`moxi loadout disable permissions:NAME@pi` to take a Pi placement out. To
recover a missing runner, restore the Loadout installation, then run
`moxi loadout install` to rebuild the extension, its data and the table.

## The push

`moxi loadout push [--json]` sends the loadout folder to its remote, so another machine
or a cloud session can clone it. It runs only when you run it; nothing pushes on a timer.
It needs repo (the committer) and secrets (the scan): `moxi install loadout --with
repo,secrets`. Without either it refuses, naming the line that adds what is missing.

With the folder in a git work tree and a branch checked out, it:

1. reads that branch's tip on the remote `push.remote` (default `origin`) and fetches
   it. A remote it can't read fails the push (`failed: not pushed: can't read origin's
   tip: ...`);
2. scans every commit the remote lacks, as each push address lists them (on a first
   push, every commit), oldest first and 200 at a time, your own commits included, with the secrets sets `push.sets` (default `credentials` and
   `private-names`, the sets notes' gates judge): the lines it adds, its author and
   committer lines (`name <email>`, scanned at the path `@author`, as notes' push gate
   scans them), its message (at `@message`) and the path of each file it adds (at
   `@path`, line N the Nth new file in git's path order). Repo's shared reader of what
   a push adds (`read_added`, repo's interface 4) reads all of it, and repo's `outgoing`
   asks each push address of the remote which branches and tags it has; a merge brings in
   only what it adds against every parent, and a new file it doesn't add leaves its number
   empty. An address that doesn't answer fails the push with git's reason and the command
   that shows what git says (`git ls-remote ADDRESS`). The question may ask you to sign in
   a second time (a passphrase, a touch key, a name and password), with at most 90 s to
   answer. A long first push can take minutes and says on stderr how far it is; if you end
   it while it scans, nothing has been sent;
   when `push.sets` leaves out `private-names`, it asks whether each of the remote's
   push URLs reads without credentials. If any one does, the push also scans private
   names without private allowances. A private or unknown answer keeps the setting;
3. commits the folder's changes through repo's committer, whose prepare step scans what
   it staged, and the paths of the files it adds, with the same sets, then, in a second
   pass, pushes the branch;
4. prints one line: `pushed N commits to origin main`, `clean: origin main has every
   commit`, `refused: not pushed: ...` with each hit, or `failed: not pushed: ...` with
   the reason. It exits 0 for pushed or clean, 3 refused and 1 failed. `--json` gives the
   whole result, and the last one is kept in `STATE/loadout/push.json`.

A hit refuses the push; nothing is sent, and nothing is rewritten, since the folder is
your own text and a redacted copy would differ from the file on disk. One case sends
something: the branch is scanned before the first committer pass, and a change you stage
after that pass is scanned by the second, whose push still sends the branch already
scanned; the line then reads `refused: pushed N commits to origin main; not committed:
...`. The refusal names each hit's commit (its first 12 characters, or `staged` for a
change not yet committed), path, line and rule (`author`, `committer` or `message line
N` for a commit's own lines, `path N` for the name of the Nth file it adds), never the
matched text; a line with several matches is named once, with their count (`(2
matches)`). It then says what to do:

- **A staged hit**: fix the file (or, for `path N`, rename the Nth new file) and run the
  push again.
- **A hit in a commit**: the commit still holds the secret after you fix the file, and
  the push would send it. Rewrite that commit (`git rebase -i --rebase-merges
  <commit>~1` and edit it, reword its message or rename its file, or `git commit
  --amend` when it is the newest), and revoke the secret if it was real. For `path N`, `git show
  --diff-merges=first-parent --no-renames --diff-filter=A --name-only --format=
  <commit>` lists the commit's new files in that order.
- **A hit in an author or committer line**: set `user.name` and `user.email` to what may
  go out, then rewrite those commits with it (`git rebase --rebase-merges --exec 'git
  commit --amend --no-edit --reset-author --allow-empty' <commit>~1`).
- In a commit with no parent, the first of its history, `<commit>~1` doesn't exist: the
  rewrite starts from `--root` instead (`git rebase -i --rebase-merges --root`), and
  the refusal's advice says so.
- Each rewrite keeps the history's merges (`--rebase-merges`); a plain `git rebase -i`
  would flatten them, and a conflict a merge resolved would come back.
- **A hit that is no secret**: keep it in the repo's private allowlist,
  `<common git dir>/secrets-allow-private`, which git never tracks. The refusal prints
  the line to add for each hit: path, rule and fingerprint (`sha256:` and 16 hex digits
  of the match), then a date and why, tab-separated.

The push reads secrets' allowlist files as notes' judges do: the public `.secrets-allow`
at the work tree's top (credentials lines only, about values already public) and the
private file above. One that can't be read is read as empty, which only takes
allowances away, and the push says why. A set that can't run, such as a private-names
list that can't be read, fails the push, so nothing unscanned goes out.

When `push.sets` leaves out `private-names`, the public-destination check comes from
repo's `reads_anonymously`. A destination that answers anonymously is scanned for
private names without private-name allowances. A refusal or not-found answer leaves the
setting standing. So does an unknown answer: an SSH-only or offline host, a host that
blocks anonymous HTTPS, a local path, or an older repo API without that check. A public
destination's private-name refusal offers no private allowance, since one would not pass
that check.

The committer runs the spec `loadout/push`, built at each push and not saved in the
repo's git config, so `moxi repo commit` never pushes the folder without the scan; `moxi
repo specs` still lists it with its last result. Its commits are by `loadout`, with an
email of this machine's own at `moxi.invalid`. A push you make with git itself is not
scanned, and neither is a commit made by hand in the moment between the scan and the
push.

A failed push leaves a `fail` record in `moxi doctor repo` for `loadout/push`, whose fix
names `moxi repo commit`. That command doesn't run the push, since the spec isn't saved:
the retry is `moxi loadout push`, and a push that goes, or finds nothing to send, clears
the record. When the remote's branch has commits this clone lacks (another machine
pushed), the remote rejects the push, and the push says to take them first: `git -C
<folder> pull origin main` (a merge or a rebase), then `moxi loadout push`.

`moxi doctor loadout`'s `push` row reads the push without reaching the remote: `off`
without repo or secrets or with the folder in no git work tree, `ok` saying never
pushed, how many commits ahead of the remote, or that the remote has every commit, and
`warn` when the last push was refused or failed, or when the remote's branch, as last
fetched, has commits this clone lacks, with the pull as its fix. After a refusal the row
counts the hits rather than naming each (`refused: not pushed: 132 hits in 10 commits
(129 in file lines, 3 in messages)`), and its fix says what clears them: fix the staged
files, rewrite the commits (`git rebase -i --rebase-merges <upstream>`), or keep a hit
that is no secret in the private allowlist; `moxi loadout push` then names each hit and
its allowlist line.

The push runs where repo's committer runs. repo calls Windows and macOS untested, and
so the push is untested there too.

| Setting | Default | What it does |
|---|---|---|
| `push.remote` | `origin` | the git remote the push sends the folder's branch to |
| `push.sets` | `["credentials", "private-names"]` | the secrets sets that scan what it sends |

## The API

Other modules reach loadout through `moxi.modules.load("loadout", interface=1)`.
Interface 1 is `push()`, which runs the push and returns its result; `push_state()`, the
doctor's reading of it (on, or off with what is missing; never pushed; commits ahead of
the remote; the last result); and `reads(harness)`, the global text files that harness
reads through loadout (the shared file, then its part), empty while the global mode is
`off`. `moxi_loadout.api` has the details.

## Install

Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/), with the harnesses you
place for: Claude Code, Codex, Grok, Muse, OpenCode or Pi, each signed in with its own account. MCP
servers for Claude and Codex are added through their commands, so those need to be on
`PATH`, and `git` lets loadout check that nothing it places would be committed. loadout
also has macOS and Windows code, which the repository's CI tests without gating and
nobody runs yet: treat both as untested.

```sh
uv tool install moxi
moxi install loadout
```

The first line installs `moxi`, Moxi's core, which provides the `moxi` command. The
second adds loadout, runs its setup and lists its optional extras. Use `--with` to add
`projects` (project sections by key), `repo` (reinstall on commit; with secrets, the push),
`secrets` (with repo, the push's scan), `turns` (Pi launch-server name protection), and
`ui` (the page). The repository's README, at
[CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), covers the `moxi` command and
lists the other modules. The `turns` extra protects Pi's `mcp.json` from names a Moxi
launch registers; without turns, no such launch server is registered, so Pi's MCP
entries are written normally.

To start using the global file, add `global.md` to your loadout folder and run
`moxi loadout global mode if-absent`. Use `moxi loadout global remove` to turn it off.

The loadout folder is the `source` setting (`moxi config set loadout source DIR`); empty,
it is a folder in loadout's data directory (`moxi paths loadout`). Setup writes an example
manifest into an empty folder, every item commented out; the same file is
[`example/loadout.toml`](https://github.com/CodeManEthan/moxi/blob/moxi-loadout-v0.1.7/packages/loadout/src/moxi_loadout/example/loadout.toml)
in the package. Take the `#` off an item, put the item's files in the folder
(`skills/<name>/SKILL.md`, `agents/<name>.md` or `agents/<name>.toml`, `global.md`), then run
`moxi loadout install`.

Once loadout has placed something, a loadout folder with no `loadout.toml` in it, or no
folder at all, is not read as a manifest that lists nothing. `moxi loadout install`
changes nothing and exits 3; its lines name the folder and the `source` setting, and say
what to do: point the setting at the folder where it went (`moxi config set loadout
source DIR`), mount the disk it is on, or, to take out everything loadout placed, create
an empty `loadout.toml` there and install again. `status` leads with the same lines and
says of each row an install would take out that the folder isn't there, `install
--dry-run` exits 3, the doctor's manifest row reads `fail`, and `add`, `enable`,
`disable`, the global verbs, `take`, the page's changes, setup and a module's install
write no new manifest in its place. `moxi uninstall loadout` still takes everything out.
A `loadout.toml` that is there and lists nothing still removes everything, and a first
install, with nothing placed yet and no folder, runs as before.

## What a write keeps

No write of loadout's destroys bytes it can't show it wrote. Before an install, a
`--replace`, a removal, `enable`, `disable`, `add` or a global verb goes over a file, or an
entry in a file it shares with you, whose bytes aren't what loadout last wrote there, it
keeps those bytes in the core's `displaced/` folder, in Moxi's data folder, as
`<stamp>/<harness>/<file name>` (mode 0600). `copy-back` keeps each file of your folder it
writes over or takes out the same way, as `<stamp>/folder/<file name>`. Nothing in loadout or Moxi deletes there: a
copy stays until you delete it.

- **A generated agent file** (the Codex, Grok, Muse and OpenCode forms of an agent) that was edited by
  hand, or has no loadout header, reads `modified`. Every install leaves it; only a
  `--replace` naming it writes it, after keeping it. A generated file that is a link is
  refused and left as it is.
- **A placement.** What stands where loadout places something, an edited copy, or a file
  saved over loadout's link is moved aside by the core's placer, which says so on its own
  line (`moved <it> to <copy>`). A `--replace` first compares what is there with what
  loadout would place (a file's bytes, a folder's file names and bytes, where a link
  points). Equal, it goes ahead. Different, `moxi loadout install` asks at a terminal,
  naming what differs, and refuses without one; `--accept-diff` goes ahead without
  asking, and the page's Replace, which shows what it moves aside first, passes it. If
  placing fails after the move, the placer puts what was there back. A path git tracks
  is never replaced: the row reads `would-commit`, and a `--replace` naming it is
  refused (`<path> is tracked by git in <repo>; untracking it is a commit in that
  repo`), since placing over it would leave a deletion in that repo's `git status`.
- **An entry in a harness's file** (Claude Code's `settings.json` and `.claude.json`,
  Codex's `hooks.json` and `config.toml`, Grok's `config.toml` and `hooks/moxi-loadout.json`,
  Muse's `settings.json`, OpenCode's `opencode.json`,
  Pi's `mcp.json`, a managed global
  file), when you edited it or loadout didn't write it (one you had before loadout
  included): the whole file is kept before the write, and before the `claude` or `codex`
  command runs for an MCP server. Codex's rules file is kept the same way. The rest of the
  file is carried into the new one value for value; what a write can change there is its
  layout and spelling, and a duplicate key's earlier value. Those exact bytes are in the
  rolling backup every rewrite of a harness file takes, `backups/<harness>/` in loadout's
  data folder: it is what keeps them, and it is pruned to the newest `backups.keep` of
  each file.

`loadout.toml` is outside the rule: each verb that writes it changes the one value it
names and keeps every other byte, comments and order included. So are the three writes
loadout hands to their owners, each guarded by that owner: repo's git hook pieces, the
OpenCode row in the core's harness table, and the core's `skills.harnesses` key.

A run names every copy it kept, `kept a copy of <target> at <copy>` (with `--json`,
`kept`, each with `how` and `back`), and how to put it back:

- a copy loadout wrote before writing the target: `cp <copy> <target>` puts the file back
  as it was. An agent file then reads `modified` again and loadout leaves it; a harness
  file comes back whole, so later changes to it go too, and so does a file of your folder
  `copy-back` wrote over. A file `copy-back` took out together with its folder makes the
  folder first: `mkdir -p <folder> && cp <copy> <target>`.
- moved aside with loadout's placed there: turn the item off there first (`moxi loadout
  disable <id> --user` or `--project=<section>`), then `mv <copy> <target>`.
- moved aside on a removal: `mv <copy> <target>`.

On Windows each way back is one PowerShell line (the shell Windows Terminal opens), and
it ends `# PowerShell` to say so: `Copy-Item -Force -LiteralPath <copy> -Destination
<target>`, `Move-Item` likewise, the folder made first with `New-Item -ItemType Directory
-Force -Path <folder> | Out-Null;`, and the move after a disable inside `; if ($?) { ... }`,
which Windows PowerShell 5.1 runs too. Paths are single-quoted, a `'` in one doubled.
`moxi loadout install --help` says the same.

## The page

With the `ui` extra (`moxi-ui`, the browser UI shell), loadout has a page in the shell,
at `/m/loadout/`, and a block on the shell's home that counts the items that
need you and links to the page. An item counts once, however many of its harnesses
need you. The page is a shelf of everything in the loadout: what each item tells an
agent, which harnesses get it, where it came from and what changed. What needs you rises
to the top in heavier words, without a warning colour.

The page is drawn with the shell's ui kit. Its header names it, `Loadout`, with a line
counting the items, the placements that need you and the items for Claude Code alone,
and at its right `Add…` (at the desk) and `Settings › loadout`. Under it each part is one
box: what needs you, the kept lines, the folder, then the toolbar and the shelf, a table
per section. A row's chevron, or a press on its line, opens the item in the reading pane;
the row then stands open, and its chevron closes the pane.

- **What needs you** says what drifted, one line per problem: the item and one word for its
  state (`changed`, `in the way`, `not placed`, `out of date`, `would be committed`,
  `can't be read`, `holds partly`), its section, harnesses and why, then
  the fix with its act, Install or Replace. An item that holds partly (`partly` in
  `status`) is here only when you can mend it: the fix is then the row's reason, since no
  install does it. An edit in a harness's copy (`changed`, `Copy your edit into the folder to
  keep it, or put the folder's version back`) also offers `Copy your edit into the
  folder`, which runs `copy-back` for that harness at once; under it, the page names
  where each of the folder's files it wrote over is kept, and the problem then reads `out
  of date` until Install places the item again. A problem gathering edited copies on two
  harnesses, which could differ, offers no copy-back: run it in a terminal for the one
  you keep. A section that can't be placed (named by a project key without projects) is
  one problem, with the path to name it by when loadout recorded one. Install all runs a
  whole install. The line over the problems counts the placements (an item for one
  harness) that need you, and the line under them the rest, placed as you chose.
- **Folder** names your loadout folder and, in a git work tree, the files git hasn't
  committed; with repo, that a commit places them again.
  Each skill or agent file in the folder that no section lists has `List it…`, which
  opens Add on it.
- **The shelf** starts with global instructions and Your items, then skills handed over
  by modules (a heading row per module), project-held items (a heading row per project),
  and files loaded by a harness but not listed in the loadout. Each row reads Item, Kind,
  What it does (the description's first sentence), Note, Changed and, with usage, Loads; a
  narrower box leaves out Changed, then Kind, then What it does, and with the pane open
  the list keeps the item and its loads, its kind and note under its name. On a phone a
  row is a card. Find reads names, descriptions and projects. The Show lens dims what a
  harness does not get, `Unused` and `Claude only` filter, and items sort by name or
  recent change. The note says where a harness doesn't get an item (`Claude Code
  only`, `Off for Codex`, `Not read by Codex` for an agent while Codex's agents switch
  is off, or `Not for Pi` where loadout has no place for it), where one holds only partly
  (`Holds only partly for OpenCode`) and when the folder's change to it isn't committed yet.
  When you switch an item off and the harness still reads it, the shelf and the opened
  item show the path and the harness's switch when there is one. Status and the doctor
  give the same reason. The item stays `off` and the note stays out of What needs you.
  For skills and agents, Grok's row points to the copy it takes, including a file you
  put in Grok's own folder. The row warns if Grok can give a Claude agent more tools
  than its file allows.
  In Grok's `config.toml`, put the skill's name in `disabled` under `[skills]`, or set
  the agent's name to `false` under `[subagents.toggle]`. These settings hide the
  named item in every project, including copies in your home and copies Loadout
  placed. Remove the item's entry when you switch it back on for Grok.
  Muse may still read a skill you disabled for it in Loadout. Status names the copy
  Muse reads and the exact activation key to set to `"off"` in Muse's `settings.json`.
  That key hides the skill name even when Muse can see another copy.
- **Use** is there only with usage installed, at the desk, and for skills only: how often
  a harness loaded each one, as a skill, in the last 30 days (usage's README says what a
  load is). A row shows a sparkline and the count, the pane the sessions and the last
  load, and `Most used` sorts by it. A load belongs to the skill whose placement the
  harness loaded, by folder; where the harness named no folder, by name, unless two
  skills share it, and then neither shows any use. Skills loaded from anywhere else (a
  plugin's, a harness's own such as those Codex brings, a project's outside the loadout)
  are listed last with their counts.
- `unused in 30 days` means no harness loaded the skill as a skill in that time; one only
  ever opened by its path is drawn unused. `Unused N` narrows the shelf to those skills
  and adds up their descriptions, which a harness lists to the model. A count can miss
  loads but never add one, so the page says unused only when usage read every transcript
  in the window, and never of a skill that has a load usage could not tell, or that is
  placed in a harness on this machine whose skill loads usage doesn't say it counts (Pi).
  A line under the filters names what was not read, and the pane of a skill placed in such
  a harness says its loads there are not counted. Codex opening a skill it lists counts as
  a load, even to review it.
- When usage's count is over 10 minutes old the page asks it, once for each count, to read
  the transcripts again.
- **The reading pane** shows who holds the item and when it last changed, the full
  description, one lane per harness, placement paths, why an item is off or holds only
  partly there, conversion losses, source files and sizes, and the last five commits.
  It renders the source safely as Markdown; `Read it
  as` switches to a harness's generated form. A hook, permission rule or MCP server shows
  what it writes instead. The global pane shows each harness's composed instructions.
  `j` and `k` walk the shelf, Enter reads, `o` pops the pane into a read-only window,
  where an agent's or the global instructions' forms stand side by side, `/` finds, and
  Esc closes a dialog first, then the pane.
- Open an item to Turn off or Turn on per harness (Turn on for every harness when it is
  off through `@*`), Replace where something stands in the way, or Remove it from the
  section while leaving its files in the folder. A stray offers Move into your loadout, or
  says why it can't be moved in, as with an agent in Grok's or OpenCode's folder.
  Add opens in the pane: the files in your folder that no section lists come first, each
  opening Add on it with the section picker, and the by-name form after them.
- **Replace** says what it would do before it does it: what it moves
  aside or keeps, and where, the diff between what is there and what loadout writes, what
  else the run changes, and what the diff leaves out. Every Replace keeps what it
  replaces (see "What a write keeps").
- When a page job keeps a copy, `Your edit to <target> is kept at <copy>` stays above the
  shelf, and in the item's lane for that harness, across later jobs until the copy no
  longer exists or you dismiss the line. The command under it, with `Copy`, puts the copy
  back.
- With projects installed, `/m/loadout/project/<key>` shows only what that project's
  sessions load: its own sections and your items, with a menu of every project and a link
  to the project's page.

With projects' page in the shell too, a project opened there has a `Loadout` row naming
the items its own section lists, in the manifest's order and with each kind in this
page's words (`skill release-checklist · permission rule git-push`; past eight, the first
seven and how many more), and a `Loadout` link to
`/m/loadout/project/<key>`. A project's sections are the one named by its key and each
one whose path is its folder or a folder under it, as projects places that path. Loadout
places a section under the folder into that subfolder, which only sessions there load, so
the row names the items of each, the key section's first, and an item two list once; that
address shows the same sections, the one at the folder under the project's key and one
under it by its path, which says where its items load. An item switched
off for every harness there reads `off` after its name, as its cells do on this page. A
project loadout lists nothing for has no row. The row comes from loadout's `project-facts`
component, which reads only `/api/list`, from the manifest alone: when the Projects page
places it, every minute while that page is shown, and once when it is shown again. While
the manifest can't be read, the row is left out.

Each change runs the same `moxi loadout` command you would run in a terminal, in a
process of its own, and a line under the act then says the command and how it ended,
with Show for its lines and rows, and, open, each copy it kept with the command that
puts it back. The page runs one change at a time: every control that starts a change is
off while one runs. Replace and Add still open, so you can read what they would do, and
their own button waits. Closing or reloading the page doesn't stop a change. The tab
keeps the change it follows, so after a reload, or another page and back, the page
follows it again and keeps those controls off until it ends; a new tab doesn't, and `moxi loadout status` shows where
things stand. When the shell runs as a service, a change still running when the service
stops, by `moxi ui stop` or because nothing has used the shell for a while, stops with
it; run it again. The page reads again when it is shown, after each change and every
minute.

A change from the page refuses before it writes anything when the shell would read or
write somewhere other than your last `moxi` command in a terminal did. Moxi itself keeps a
record of the environment that command ran in, and the page compares, through the shell's
own check, every folder the change touches: loadout's data and state folders and config
file, Moxi's state folder and settings file, each harness row's skills and agents
folders, Claude Code's, Codex's, Grok's, Muse's, OpenCode's and Pi's homes, projects' or repo's folders when the
change reads them, and your home folder. It also refuses when your terminal found git and
the shell's `PATH` doesn't: without git, nothing could check what git would commit. While
the two differ, the page says so first and shows each change as the command to run in a
terminal, with Copy. The line names each variable to set and its value. Set them where
the shell gets them at every login (a file under `~/.config/environment.d/`, then
`systemctl --user daemon-reload` and `moxi ui stop`, on Linux; your LaunchAgent
environment on macOS or your user environment variables on Windows, then log out and back
in), or run the command in a terminal. With no record yet, the line says to type `moxi
modules` in a terminal of your own, which makes one. `moxi loadout status` and the
home's block show the same comparison as a note, which changes neither the exit code nor
the count; in a terminal, the note says what the page does, and it shows only when the
browser UI is installed.

MCP servers for Claude and Codex are added through their CLIs, so the page needs those
on the shell's `PATH`. Loadout writes Grok's servers to `config.toml`, Muse's to
`settings.json` and Pi's to `mcp.json`. Without a needed CLI, a
change from the page does what the terminal does without it: those servers stand, each
with a note naming the fix, and the rest is written.

The page is for the browser on this machine: none of its routes is offered through the
shell's gateway, so the phone doesn't reach it.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-loadout-v0.1.7/packages/loadout/LICENSE).

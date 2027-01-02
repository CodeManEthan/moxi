# moxi-launcher

Moxi's launcher starts Claude Code, Codex, OpenCode, Pi, Grok, Muse and Antigravity
sessions. A launch is one call: it takes at most one preset, lays the flags you type
over it, checks the result against a catalog of each harness's flags, composes the
command, writes a row to the launch log, and starts the session in this terminal,
headless, or (with slots) in a tmux slot. The CLI calls the same library a script can
import, in its own process; there is no service and no socket.

    uv tool install moxi
    moxi install launcher

The launcher needs only `moxi`, Moxi's core, which the first line installs with the
`moxi` command. Everything else is an optional link (see below). You need the harness you
launch installed and signed in with its own account; the launcher has no account and no
cloud service of its own. Install has the details.

## A launch

    moxi launcher run --model opus --brief "Read the design and start the build."
    moxi launcher run --seat planner
    moxi launcher run --project-preset docs --target headless --brief-file task.md
    moxi launcher run --harness codex --scratch -- --some-new-codex-flag

Each value of a launch comes from, each later one winning: the catalog's shipped default;
your `[defaults]`; the one preset you name; the flags you type. A launch names at most one
preset, a seat (`--seat NAME`: a saved setup for a standing agent) or a project preset
(`--project-preset NAME`: where to work), and never draws values from a second.

`--leave-out ROW`, given once per row, leaves a catalog row out of this launch whatever
your `[defaults]` or the preset sets: the row launches at its shipped default, as if no
layer had set it. Leave out the preset's place and the place in your `[defaults]` stands.
`moxi launcher run --seat planner --leave-out model` starts the planner seat with the
harness's own model. A row both typed and left out, `harness` (a launch needs one), and a
name that is no row of any harness, are refused. A row the harness doesn't offer can be left out too, so a seat that
sets a Codex row can still be launched under Claude.

The flags are the catalog's rows: the launcher's own (`--harness`, `--cwd`, `--project`,
`--scratch`, `--inbox`, `--profile-dir`, `--usage-state-home`, `--brief`, `--brief-file`,
`--handoff`, `--handoff-to`, `--target`, `--slot`, `--instructions`, `--identity` and the
rest) and the harness's (`--model`, `--permission-mode`, `--sandbox`, `--add-dir` and so
on). `moxi launcher catalog` lists every row this install offers, and marks the rows the
launcher sets itself and the rows whose module is not installed. `moxi launcher catalog
grok` (a plain harness, below) also marks the launcher rows a Grok launch doesn't take,
each with why. Under each row it prints the values the row takes, or `for example:` where
they are only suggestions, as a model's are; its shipped default; `yours:`, the value your
`[defaults]` sets, when it sets one (the file is read, never written); `values here:`, the
command that lists the values this computer has, such as `moxi projects list` for
`project`, saying so when that module is not installed; and `can do harm, asks less:`,
in words, the values that let something run, reach or through that you would otherwise
be asked about or refused, the widest grants (`danger`) among them. A row that says
nothing there asks nothing less with any value; a row nobody judged says `any value`.
Each group ends with how many of its rows a preset can set here; a
row the launcher sets itself, a retired one and one not offered here stay in the list
with why, and are not counted. `moxi launcher catalog presets` lists the keys each kind of
preset takes beside the rows, read from the definitions the preset check reads, each with
the case it applies in: a seat's `home`; the `child.NAME` table of a seat, a project or
`[defaults]`, and the two rows `[defaults]` refuses; every key of a child preset, its
`report` table's, its own children and `slot` as a list, a key a fork leaves unused marked
so; and a rotation entry's keys with those of its `limit` and `fork_base` tables, the two
an older fork-base table set marked as accepted and ignored. A limit's `plan` lists the
harnesses usage's own check takes, asked of usage as the list is printed; where usage is
not installed or does not answer, it lists none and says why. `--json` adds each row's
`label`, `group`, `danger`, `items`, `since` and `look_up` to what it gave before, and
without a harness holds the keys of each kind of preset under `presets`. `--name` is the
launcher's own row, the session's name (below); it used to be passed on to the harness
with a warning, which for Claude Code set its display name. Claude Code still shows the
name you give, and Codex, which has no name flag, is no longer handed it. A flag the
catalog does not know is refused as one Moxi does not know, unless the launch adds
`--off-posture`; then it is passed on, last on its argv, and the launch prints and
records it as one Moxi does not know. Every passed-on word must be a flag, or a value whose place the harness documents;
a bare word is refused before the launch is recorded or started. Use `--brief` for a
prompt. Moxi applies the same rule to words typed in a terminal, supplied by Home, or
stored in `[defaults]` and presets because it cannot reliably tell who typed a terminal
command; a brief always reaches the agent as text. For a command-line prompt, the
refusal prints the launch again with the text moved to `--brief` when that rewrite is
unambiguous. A passed-on flag that would set a row
the launcher owns (the session id, a resume) or a permission row is refused, so the
permission check always sees it. So is one that sets what a permission row sets another
way: Claude's `--dangerously-skip-permissions` and a `--settings` JSON string with a
`permissions` mode, allow or deny list; Codex's
`--dangerously-bypass-approvals-and-sandbox` and `--approve-for-me` (and their hidden
aliases `--yolo` and `--not-so-yolo`), and a config override (passed on, or a `--config`
item) keyed `sandbox_mode` or `approval_policy`. Settings are judged key by key, in a
text as in a file, given in the `settings` row or passed on: a key that sets what a
permission row sets is refused always, a key Moxi knows passes, and a key Moxi cannot
judge passes only with `--off-posture` and is printed and recorded as such. A passed-on
`--settings` is judged the same way; it is not a separate way to give settings. The
`settings` row follows that key-by-key judgment: known harmless content needs no extra
consent, while unknown or unreadable content needs `--off-posture`, from `[defaults]` as
from anywhere else. Codex's `profile`
row is a posture row, so setting it off its default needs `--off-posture` unless
it is your own `[defaults]` value. A launch reads its settings file once, a relative name
from the launch's own folder, and what it read is what is judged and what Claude is
given, in the launcher's own run file. Claude never gets the file you
named, so a later change to that file changes nothing for the launch.
Where there is no launch yet (`presets check`, saving a preset, a rotation entry, `queue
add`), a settings text is judged, and so is a file named by its whole path or under `~`
that is there to read. Any other file is judged at the launch, and the check says so.
A relaunch, resume or fork reads the file again from the launch's folder: settings with a
key Moxi cannot judge are kept, and named, and settings that now set what a permission row
sets are left out, with a warning.

Codex's `search` row (`--search`) turns on live web search, and Codex then searches the
web without asking; it needs no `--off-posture`, typed, set in a preset or passed on.
Under turns' Codex host the row is the host's `--option web_search="live"`, so use the
launcher's own `--search` there: the host refuses a `--search` passed on after `--`.
Whenever the composed command turns live search on (the row, or a `web_search` override
of `live` or `indexed` in `-c`, `--config` or the host's `--option`), the launch prints
one warning: `live web search is on: Codex searches the web without asking, and Moxi's
guards don't check its searches`. With `danger-full-access` Codex turns live
search on by its own default, and no warning is printed. The warning doesn't see what a
`--profile`, your own Codex config, a feature switch (`--enable`, or a key under
`features.`) or a key under `profiles.` sets.

Each flag Moxi passes on without `--off-posture` has its reason on record: it was tried
with a scripted model and calls were still asked about, its help says that it only denies,
narrows, names or logs something, or its help says nothing of asking. A flag with no such
reason is one Moxi cannot judge.

Claude presets can set `settings` to a settings file or inline JSON and
`strict_mcp_config = true` to load only the servers named by their `mcp_config` row;
the launch applies the same key-by-key judgment to that value. A
`~` in a settings file's name is expanded for Claude. A launch gives its settings once: a
`settings` row together with a passed-on `--settings` (in `extra_flags` or after `--`) is
refused, since Claude reads only one of them. Antigravity's `settings` row has the same
name, so a `settings` value in `[defaults]` reaches Antigravity launches too, as their
default (no `--off-posture` needed) and passed as written, with no `~` expansion. Put a
Claude-only settings file in a seat or project preset.
Codex presets can switch off an account MCP server with a `config` item such as
`mcp_servers.memory.enabled=false`. The switch is carried in interactive, exec and turns'
host modes. Codex profiles remain available only in interactive and exec modes: turns'
host has no profile flag, so a chosen profile there is refused rather than ignored.

A Claude, Codex or OpenCode preset can keep a set of skills:
`skills = ["commit", "handoff"]`
switches off, for that launch only, every other skill the session would see, a skill
installed later too. The launcher lists them at launch from the harness's folders: for
Claude, the account's skills folder, the `.claude/skills` folder of the launch's folder
and of each one above it, the `.claude/skills` folder of each folder the launch adds
(`add_dir`, or a passed-on `--add-dir`), and the skills of installed and claude.ai-synced
plugins; for
Codex, its home's skills (`.system` included), `~/.agents/skills`, and the `.agents/skills`
and `.codex/skills` folders up to the repository's top. Claude gets one settings file,
named by the SHA-256 of its bytes under the launcher's state folder, that switches each
one off by name in `skillOverrides`, merged with a `settings` row and the launch's own
`skillOverrides`; its bundled skills are off too unless the row keeps `bundled`. Claude
switches no plugin skill off by name, so those stay listed and the launch warns. Codex
gets a `skills.config` override that switches each one off by its `SKILL.md`'s path; a
Codex skill is kept by the `name` in its file or by its folder. Every session of a role
with the same installed skills gets the same file, so `preview` shows the hash (`skills
kept: <sha>`) and the launch records it as `skills_hash`. The files are kept in the
launcher's state for `runs.keep_days` after the last launch that passed one, as run files
are. OpenCode sets `permission.skill` to deny every name and allow each kept name. It
hashes the whole sorted config object, with or without a keep-list, records that hash as
`skills_hash`, and gives a hosted launch the hash-named JSON file under the same launcher
state folder. Every other harness refuses the row, and `presets check` refuses it in that harness's
presets and warns of a `[defaults]` `skills`, which every launch of it is refused for, at
`[defaults]` and at each of its seat or project presets that doesn't set `skills = []`.
The page can't set an empty list: write it with `moxi launcher presets set seat NAME
skills='[]'` or in the file. A page save of another row keeps it.

`--profile-dir DIR` sets the selected harness's published profile variable in the
launch only. A harness that publishes none refuses the row. `--usage-state-home DIR`
sets usage's published state-root variable and is offered when the installed usage
publishes that variable; an explicit override is refused otherwise. Both
rows take an absolute path after `~` expansion, work in defaults and presets as well as
on the command line, and default to empty. Empty inherits the invoking environment;
setting either row leaves that environment unchanged. Native children and nested Moxi
launches inherit the resolved roots, and replay and fork keep them.

**Context compaction.** The launcher turns automatic compaction off for each launch by
default. Claude gets a per-run settings layer with automatic and idle compaction off;
at the context window it refuses a request as too long. Codex has no true off switch,
so the launcher reads the selected model from Codex's `models_cache.json`, launches it
at its full cached context window and moves automatic compaction to that window's edge.
The launcher never writes either harness's configuration. If it cannot read a Codex
model's window, it keeps the model's default window, moves compaction beyond any listed
window and warns. Muse has no true off switch either: each launch passes
`-c context_compaction.soft_threshold=0.99 -c context_compaction.hard_threshold=1.0`,
which moves both of its thresholds to the window's edge, and refuses a `config` item, a
passed-on `-c` or a passed-on `--context-compaction-soft-threshold` or
`--context-compaction-hard-threshold` flag that sets either key. OpenCode has a true off
switch: in every mode each launch sets `OPENCODE_DISABLE_AUTOCOMPACT=1` in its
environment and `compaction.auto = false` in its composed config object, and removes a
caller's own copy of that environment switch. A harness with no per-run control Moxi knows (Grok
and Antigravity today) still launches and warns.

A plain harness's catalog names its control per mode, as `compaction_off` in the mode's
table: `args`, the words added after the rows, and `env`, the names set in the child's
environment. A mode without one launches with the warning.

**Pi.** `moxi launcher run --harness pi` starts Pi's TUI in this terminal. A slot launch
starts the same TUI there. A headless launch runs `pi -p` and needs a brief or handoff.
The launcher mints Pi's session id before the start, records it, adds the seat text with
`--append-system-prompt`, and puts the first turn in a run file it passes as `@<file>`
after `--`, so the whole turn reaches Pi on every system. One plain line before the file
tells the model the file is its request. `moxi launcher resume
SESSION_ID` opens it again with `pi --session SESSION_ID`; an optional resume brief is
the resumed session's first turn, in the same file form.

Pi's form rows set its model, thinking level, built-in tool set, tool denylist, session
folder, and whether it loads context files, discovers skills and prompt templates, and
connects MCP servers. With turns installed, the launch loads turns' Pi extension. The
extension reads the launcher's compaction control and cancels Pi's automatic compaction.
On Windows, where turns cannot serve Pi's endpoint, a headless launch is refused before
it starts because it would run unguarded. Terminal and slot launches still start and Pi's
extension reports that turns is unavailable. `moxi launcher fork` forks a Pi session
(see Fork, below). A Pi launch with a comms identity runs through `moxi comms pi`, so
mail and child reports reach the session through turns.

Set `moxi config set launcher compaction.enabled true` to keep every harness's own
compaction default. While compaction is off, a launch cannot set
`recycle_on_expiry = "compact"`; use `clear`, leave expiry recycling off, or turn
compaction on.

**Sessions that stop taking input.** The launcher counts an expiry clear that came back
unconfirmed, a relaunch exit that found no dialog, or a dialog it could not answer, and
did not exit (`no-dialog` or `dialog-unmatched`), and a self-relaunch note that was lost
or unconfirmed. Two such inputs after the session's or any subagent's newest model
request mark the session stuck. From then on expiry asks end quietly as `stuck` and send
no more clears. The mark keeps the slot pane's last 60 visible rows only when secrets
can redact them; otherwise it records why the pane was not kept.

`relaunch.stuck = "off"`, the shipped default, records the mark and stops the clears.
`"tell"` also tells the launch's awake directors and the operator. Notices are not sent
back to the old live session they describe; `relaunch.fallback` supplies another agent
when excluding it leaves nobody. `moxi doctor` warns when a live launch would reach only
the operator's mail. `moxi launcher show` lists direct operator tells and marks that line
red when its chat ring did not ring, without making the session's overall state red.

`"restart"` sends those notices and starts an outside relaunch. A safety hold before the
close is told once for that reason and retried at most every 5 minutes while the session
stays stuck; a newer or open turn ends that retry path. If the job closes the old session
but the replacement does not come up, or the job disappears or stays open past 15
minutes, the launcher tells once and starts no more outside relaunches in that launch
chain until one of its sessions makes a later model request. This keeps a failed
replacement from becoming a relaunch loop. An error after the close remains repairable
with `moxi launcher relaunch --from-record RUN`.

An outside relaunch is the close path for a stuck Claude slot launch. Before it acts, it
confirms that the recorded process still belongs to the launch. It checks for a newer or
open turn, a live subagent, a model request in the last 10 minutes when turns cannot judge
the subagents, and person use of the pane. Any of those signs leaves the session alone. So
does an unreadable request history or process tree, a failed launch check, a missing
handoff folder, or a pane the launcher cannot read safely.

On Linux and macOS, the close fixes the root process by pid and start time, gives it 10
seconds to end, and reads its descendants throughout that grace. It then ends every
descendant still alive by pid and start time. The launcher starts the replacement only
after slots confirms that the old pane ended. On Windows, the outside close returns
`held platform` and changes nothing.

The replacement takes the newest checked handoff from a self-relaunch of the old session,
then the seat's newest waiting handoff written since that session began. With neither, the
launcher writes a private pointer handoff. The pointer names the stopped session and the
seat's newest earlier handoff, and names `moxi sessions read SESSION_ID` when sessions is
installed. The replacement's first turn says that the old session stopped taking input
and the launcher closed and relaunched it. It includes the same sessions-read hint when
available. Neither names the command when the launch's children refuse its session
`moxi sessions read` (`parent_refuse`, under Child presets).

Every harness catalog also needs a row in the core harness table with at least one
program or tool mark, so Moxi's agent test can distinguish that harness's shells from
yours. Add a built-in row when Moxi ships the catalog, or a `moxi config set moxi
harnesses --add ...` row for a catalog of your own; `moxi doctor` warns when one is
missing.

**Permission rows.** A row that sets how much the session may do without asking (Claude's
permission mode and tool lists, Codex's sandbox and approval) is a posture row. A launch
that sets one to something other than your default (your `[defaults]` value, else the
shipped one) is refused unless you add `--off-posture`. Put the posture you work with in
`[defaults]`.

**What a harness has saved.** A harness can also save in its own settings that it doesn't
ask, and no launch flag shows that. `moxi doctor launcher` reads one key of each and warns
when its value was tried and let a shell command or a file write run that the harness
would otherwise ask about (the row `asking.<harness>`):

| Harness | File and key | Values that warn |
|---|---|---|
| Claude Code | the managed settings (`managed-settings.json` and the files of `managed-settings.d` in `/etc/claude-code`, on macOS in `/Library/Application Support/ClaudeCode`, on Windows in `C:\Program Files\ClaudeCode`; on macOS the managed preferences too, on Windows the registry's `SOFTWARE\Policies\ClaudeCode`), then `settings.json` in `CLAUDE_CONFIG_DIR`, else `~/.claude`: `permissions.defaultMode` | `acceptEdits`, `auto`, `bypassPermissions` |
| Codex | `config.toml` in `CODEX_HOME`, else `~/.codex`: `default_permissions`, then `sandbox_mode`; independently, `approvals_reviewer` | `:danger-full-access`, `:workspace`; `danger-full-access`, and `workspace-write` except on Windows; `auto_review` |
| Grok | `config.toml` in `GROK_HOME`, else `~/.grok`: under `[ui]`, `permission_mode`, then `yolo`, then `approval_mode`; Claude Code's `permissions.defaultMode` too | `always-approve`, `auto`, `bypassPermissions`; `true`; `always-approve`; Claude Code's `bypassPermissions` |
| Muse | `muse/settings.json` in `XDG_CONFIG_HOME`, else `~/.config`: `permissions.default_profile` | `:unrestricted` |
| OpenCode | `opencode.json` and `opencode.jsonc` (comments allowed in both) in `opencode` in `XDG_CONFIG_HOME`, else `~/.config/opencode` (`config.json` there too), in `~/.opencode`, in `OPENCODE_CONFIG_DIR` where it is set, and in the administrator's folder (`/etc/opencode`, on macOS `/Library/Application Support/opencode`, on Windows `opencode` in `ProgramData`); and the file `OPENCODE_CONFIG` names: `permission`, a word or a table, in each file | `"allow"`, `{"*": "allow"}`, `{"external_directory": "allow"}` |

The warning names the file, the key and the value, says how to put it back, and says when
your `[defaults]` do the same. A `permissions.defaultMode` in Claude Code's managed
settings counts before your own, and the row names the managed file only when it holds the
key or can't be read; putting it back is then the administrator's to do. Some of these
values turn off only part of the asking:
`acceptEdits` covers work inside the project, and Codex's `workspace-write` covers edits
in a folder you haven't trusted (in a trusted one it is Codex's own default). Codex's
`default_permissions` takes precedence over `sandbox_mode`. Its
`approvals_reviewer = "auto_review"` lets a model answer an approval in your place.
`approval_policy = "never"` gets no warning: it refuses what Codex would have asked about.
Grok's `permission_mode` takes precedence over its older `yolo` and `approval_mode` keys,
and Grok also reads Claude Code's saved default mode. Which of the two older keys wins
isn't confirmed, so `approval_mode = "always-approve"` warns beside `yolo = false` too. Grok's `auto` is already its default
in a terminal window; it lets calls run unasked in `grok -p` and `grok agent`.
A file that doesn't read warns too, and a value nobody has tried says so. The doctor reads
only the places its own environment gives, writes nothing, and opens no sign-in file. It
doesn't read a project's settings, the single calls you have allowed (Claude Code's
`permissions.allow`). Where Muse keeps its file on macOS isn't confirmed, so there its row
says it wasn't looked at. OpenCode merges all of its files, so each is read, and a value
that warns in any of them warns, whichever of them wins; a table other than the two above
is a value nobody has tried. Copilot has no row in this check.

Other Moxi modules get the same reading from `moxi_launcher.api.saved_asking(harness, cwd,
env)` (interface 18), with a project's files too: Claude Code's `.claude` settings in
`cwd`, a trusted project's `.codex/config.toml` files from the repository's top down to
`cwd`, and OpenCode's project files and `.opencode` folders. It gives every value found,
the weightiest first, OpenCode's `default_agent` among them, the permission rules (Claude
Code's `permissions.ask`, `deny` and `allow`, OpenCode's `permission` and its agents' own,
and Codex's command rules from the `rules` folders beside its config files and from the
administrator's `requirements.toml`), each file that couldn't be read
with its reason, and every file looked for. It reads and doesn't judge: what a value lets
run is the caller's to say, and a launch's own flags are not part of it.

**Grok, and other plain harnesses.** Grok is a plain harness: its catalog file says
everything a launch needs (the command, its modes, the targets each mode runs in, where
the first turn goes, the Moxi modules its launches use, whether unknown flags pass on, and
any environment names taken out of the child's). A catalog may also name `reach`, one
path-list row that takes folders the launcher itself tells a plain harness it may write.
One general composer launches it.
A mode table may name its own `links`, which replace the file's for the targets that mode
takes, as modes of Grok, Muse and Antigravity do. A launcher row that only some targets
take is read by the flags' parser on any of them, and refused, in the words of a row the
harness doesn't take, once the launch's target is settled: typed, else the preset's, else `[defaults]`',
else `terminal`. `presets check` and a save read it on the target the preset sets, or on
any when it sets none, and `moxi launcher catalog <harness>` shows it with its option and
the targets that take it (`targets` in `--json`).
`moxi launcher run --harness grok --target slot --model grok-4.7` starts it in a slot; in
a terminal or a slot the first turn is the first word after `grok`, and headless it is
written to a run file, `<id>.brief.md` (readable by you only, swept with the run log),
passed with `--prompt-file`. Grok shares Claude's `permission_mode` row, so your
`[defaults] permission_mode` serves both, and a Grok launch in a mode other than your
default needs `--off-posture`; over ACP the row takes fewer values, below. A `[defaults]` value that any harness's row refuses is an
error in `[defaults]`: a Claude-only value such as `manual`, which Grok's row lacks,
refuses every launch of every harness, Claude and Codex included, until you change it, and
`moxi config set` refuses it. `--always-approve`, `--yolo` and the allow-rule flags are
refused when passed on, as the posture row they stand in for, and a `GROK_SANDBOX` in your
environment is taken out of the child's, so only the `sandbox_profile` row
(`--sandbox-profile`) sets Grok's sandbox. Grok shares the `model` and `effort` rows too,
so a `[defaults] model` or `effort` reaches every Grok launch, as `model` reaches Codex
launches: `model = "opus"` composes `-m opus` into a Grok launch, and since Grok's effort
is a string row, `effort = "xhigh"` composes `--reasoning-effort xhigh` unchecked, though
Grok's help suggests low, medium and high. Type `--model` or `--leave-out model` on a Grok
launch to choose otherwise. Grok starts subagents unless you pass `--no-subagents` (the
`subagents` row, on by default), and keeps its cross-session memory unless you pass
`--no-memory` (the `memory` row, on by default). `disallowed_tools`
(`--disallowed-tools`, joined with commas) takes built-in tools out of the session; it
shares the name of Claude's row, so a `[defaults] disallowed_tools` reaches Grok launches
too, though Grok's tool names are its own. Grok's permission deny rules are `--deny`, which
passes on. `minimal` (`--minimal`) turns on Grok's experimental scrollback-native
rendering. Grok 1.0.92 lists `--add-dir` but refuses it at session start, so Grok's
catalog does not offer `add_dir`; a Grok launch works only in its own directory. A
headless Grok launch's run log holds Grok's stderr
lines mixed in with its output, so with a JSON `--output-format` keep the lines that parse
as JSON. A plain launch carries no comms name, seat instructions or start posture (each
refused, `not-carried`; the refusal says to launch with `--target acp`, where all three are
carried), mints no session id, and starts no turns host, but for a named Grok or Muse
launch in a terminal or a slot (below); resume, fork,
relaunch, keep-warm and clear-expired refuse it (`plain-harness`: use the harness itself),
and park leaves it alone. `moxi launcher show` and `exit-session` take the launch's
request id; exit-session ends a plain launch's process tree at once. A first turn on the
command line of a command found as a Windows `.cmd` or `.bat` file is refused
(`batch-prompt`). A harness with a headless mode may launch headless; one without needs a
non-batch form of its command. Where `claude` or `codex` is npm's `.cmd` shim, the
launcher runs what the shim runs (its `node` and script, or its `.exe`), never
`cmd.exe`, so the first turn, the folder and the sandbox reach the harness whole, and the
launch's record and `moxi launcher preview` show that command. Another `.cmd` or `.bat` Claude or Codex is refused
(`batch-prompt`) when its command line would carry the first turn or a line break.
`moxi launcher preview` prints a `removes:` line naming the
environment names a launch takes out.

A Grok or Muse launch with an `identity` in a terminal or a slot runs behind comms'
terminal wrapper, `moxi comms terminal --harness grok|muse --name NAME [--scope S]
[--director D]... [--no-policy-directors] [--steered-by WHO] [--lead=NAME]
--cwd DIR --instructions-file F -- grok ...`,
so agents' messages reach the person's own Grok or Muse window; the tool's command line
after `--` is the unnamed launch's, its brief, model and permission mode included. The
instructions file holds the seat text: the identity block, the standing instructions and
the `start posture:` line. Scope, directors, posture and instructions go only with a
name: without one each is refused as before, and an unnamed launch has the words and
environment it had. Both targets watch the wrapper's bind as for Codex, and an
unanswered bind ends the launch `comms-no-answer`. The launch is refused before anything
starts, in the words turns' terminal host would use after the bind, on a system the
named terminal hasn't been tried on (Linux only so far; Muse never on Windows), for a
Grok with `sandbox_profile` set, for a Grok older than 1.0.92 or a Muse older than 1.5.1
(the catalog's command run with `--version`, as the host runs it), and for a comms without the terminal wrapper or a turns without its terminal
host (interface 12). Each of the tool's own refusals (the system, the sandbox profile and
the version) ends `or start it with --target acp`, where a named Grok or Muse launch also
runs. A sandbox profile in Grok's own config files, or in
`GROK_SANDBOX` (which the launch takes out), is the host's to refuse after the bind. A
named headless launch, and a named Copilot launch in a terminal, are refused as before; a
named headless Grok or Muse launch's refusal names the terminal, slot and acp targets.

**Grok's guards and folder trust.** turns judges Grok's calls through a hook it places in
Grok's own hooks folder (turns' README, "Grok's hook"), not through the launch, so a Grok
launch in a terminal, a slot or headless asks turns whether that hook is in place, with
the environment the launch gives Grok (its `GROK_HOME` counts). The launch and its preview
warn, and still start, when no guard runs there ("No Moxi guards run in this Grok launch:
<reason>. Run moxi install turns."), when turns isn't installed or is too old to say, and
when a guard that is on isn't named by the hook ("The <name> guard doesn't run in this
Grok launch: ..."). Turns' ACP host judges calls over ACP.

Moxi trusts a new folder for one terminal, slot or headless Grok launch by setting
`GROK_FOLDER_TRUST=0`. The launch record and the preview's `folder trust:` line show
the choice. Moxi reads Grok's `trusted_folders.toml` and leaves the choice to Grok if
you took back trust for that folder or Moxi can't read the record. The launch prints
the reason. Moxi leaves the record untouched. If you only answered no to Grok's
question, Grok saved no choice and Moxi still treats the folder as new.

Trust a folder from the Sessions page for an ACP launch. Moxi replaces your exported
`GROK_FOLDER_TRUST` when it trusts a folder and removes it when it leaves the choice
to Grok, including over ACP. Grok can therefore ask in a Moxi launch even if your
export would suppress the question when you type `grok` yourself.

When Moxi sets the trust variable, it adds the name to Grok's shell exclusions for
that run. A Grok started by the session's shell commands then uses its own folder
trust record and can ask about a new folder. An inner headless Grok in an untrusted
folder runs without that folder's instructions, skills, MCP servers and hooks.
The launched Grok's environment holds the names and patterns from your exclude
list. Moxi keeps your inline `GROK_CONFIG` settings and passes the merged value
only to the launched process. If Moxi can't safely merge the exclusions, it
prints the reason and an inner Grok still inherits folder trust. This includes
using `GROK_CONFIG_PATH` without a nonempty `GROK_CONFIG`.

Your own `!` commands and Grok's hooks still receive the trust variable. MCP
servers, language servers, the status line, the editor and the pager start with
Grok's whole environment. Grok's daemon route has its own `Shell` tool, where
the exclusion is unverified. Device management and a settings patch from Grok's
server can override the exclusions. Moxi reads Grok's record of experiments from
its server. If an experiment names `shell_environment_policy` or `[env]`, Moxi
leaves your settings as they are and prints the reason. When Moxi adds its list,
it replaces any exclusions from a server campaign if neither your `GROK_CONFIG`
nor `config.toml` sets an `exclude` list. Where an administrator locks folder
trust on, Grok still asks.

A command can set the variable itself. A trusted project's `.grok/config.toml`
`[env]` or its `.envrc` when enabled can set it too, as can Claude `env` settings
when Grok applies them. A login shell startup file can export it after filtering
in Grok's persistent shell. These settings can also change after launch. If your
inline `GROK_CONFIG` travels to an inner Grok under a different Grok home, its
merged list takes precedence over that home's exclusions.

Grok windows Moxi starts without a comms name run outside Grok's shared leader so
turns' hooks can run. Background runs end with the window, and it keeps its sessions
separate from your other Grok windows. Give the launch a comms name for a leader of
its own. Grok's `features.shared_daemon` and administrator settings alongside
`--no-leader` are untested.

**Muse.** Muse is a plain harness too. `moxi launcher run --harness muse --model
muse-wonder-1.0` starts it in this terminal, its first turn (from `--brief`) the first
word after `muse`; `moxi launcher run --harness muse --target headless --brief-file
BRIEF` runs `muse exec` with its first turn in a run file, passed with `--prompt-file`.
A slot launch passes `--trust-workspace` for that run, so Muse's workspace-trust screen
does not hold the slot or write a saved trust choice. Terminal and headless launches keep
the `trust_cwd` row as your choice; a slot launch explicitly given `--no-trust-cwd` is
refused. On Windows, where `muse` is the batch file
`muse.cmd`, a terminal launch with a brief is refused (`batch-prompt`): launch it
headless, or in the terminal without a brief. Muse has no folder flag: it works in the
folder it starts in. `META_API_KEY` is taken out of every Muse launch's environment and
of the doctor's help runs, so a run bills your Muse subscription and Muse must be signed
in to an account. To have Muse runs use your own Meta API key instead, set `moxi config set
launcher muse.use_api_key true`. It is off by default. While it is on:

- A terminal, slot, headless or ACP launch made where `META_API_KEY` is set leaves it in
  the run's environment. Muse uses the key even when it is signed in to an account, so the
  launch warns "this run bills your Meta API key" and its record keeps the same under
  `own_key`, never the key's value.
- Where no key is set, the run uses the account as before.
- A queued job follows it too: the queue's own environment must hold the key. A lane whose
  runs bill the key is not held, wrapped up or cut off by Muse's plan limits. A `limit`
  that names another harness's `plan` still holds.
- Muse can't be relaunched, and only an ACP launch of it can be resumed. A resume carries
  the key only by name, as for any credential: add `META_API_KEY` to `relaunch.pass_env`.
  Without it the resumed run uses the account, and the resume warns that no sign-in
  variable was passed.
- `moxi doctor launcher` shows `muse.api-key`, which says what is billed. With the setting
  off it warns when a key is set that Muse launches won't get.

A passed-on
`--contributor-mode off`, or a `-c`/`--config` key that starts with `contributor`, is
refused: contributor mode stays as you set it in Muse, and `--contributor-mode on`
passes on. Muse's approval and sandbox are posture rows (`approval_mode`,
`approval_judge`, `permission_profile`, `disable_approval`, `disable_sandbox`,
`sandbox_network`), so a
launch that sets one off its default needs `--off-posture`; `--yolo` and a `-c` key that
starts with `permissions.`, `approval` or `sandbox` are refused when passed on, as the
posture rows they stand in for. The `config` row (`--config KEY=VALUE`, repeatable; a
short `-c` passes on as before) sets one Muse setting for the run, with a JSON value, and
its keys are fenced the same way. It is Codex's `config` row too, so a `[defaults] config`
reaches every Muse launch. If that default contains a Muse-held or posture key, such as a
key starting with `contributor`, `permissions.`, `approval` or `sandbox`, the launcher
leaves the whole default out of the Muse launch and warns; Muse-valid items in the same
list are left out with it. Other Codex keys still reach Muse, which refuses a run with a
key it does not know. Put Codex overrides in a Codex preset instead. Nobody answers a
prompt in a headless run, so set
`--approval-mode never --approval-judge off` (or `--disable-approval`), with
`--disable-request-user-input`. `--trust-workspace` is the `trust_cwd` row, shared with
Codex; `emit_json` (`--json`) and `max_model_steps` (a cap on the run's model steps) are
headless only. Muse shares the `model` and `effort` rows, so a `[defaults] model` reaches
every Muse launch; its effort takes none, minimal, low, medium, high, xhigh, max and
ultra.

**Antigravity.** Antigravity starts as bare `agy` when the launch has no first turn. A
brief, handoff or relaunch text starts it as `agy --prompt-interactive "<first turn>"`
in a terminal or a slot. Any launcher path may start it, on any sign-in, as it may any
other harness: your own typed command, a launch from Home's box, a preset, an agent, the
queue or a replay. It has no headless mode. A queued job starts in its slot with its
brief as the first turn. Moxi adds no system text, hook, MCP server or settings of its
own to the session.

Its rows are `model` (`--model`), `effort` (`--effort`), `mode` (`--mode`),
`terminal_sandbox` (`--sandbox`), `skip_permissions`
(`--dangerously-skip-permissions`), repeatable `add_dir` (`--add-dir`) and `settings`
(`--settings`, a JSON object of settings.json keys, inline or as a file path, for this
session only). Nothing past those rows is passed on. `mode`, `terminal_sandbox`,
`skip_permissions` and `settings` are permission posture rows, so setting one off its
default needs `--off-posture`: Moxi can't tell which keys a settings object sets, so the
whole row counts.

For a queued Antigravity run, the launcher adds the folder containing that run's own
hand-off destination to `add_dir`, after any folders the row already holds and once only.
This lets agy write the hand-off file the launcher named without an outside-workspace
card. No other harness catalog names a `reach` row, so their launches are unchanged.

For a queued round job on such a harness, the launcher also adds the round stage's
scratch folder, after the hand-off folder and once only, when rounds names an open
build whose worktree the job runs in and the folder exists. A round's own step, queued
with `--round` and `--step` and no `--stage` (a design re-check or a retro), gets its
step's scratch folder the same way: the launcher asks rounds (interface 8,
`make_step_scratch`) to make it where it is missing, and adds it when rounds reads it
open, the job runs in the round's folder rounds names, and the folder exists. When it
passes none, the launch's `reach` line says why, and the launch goes on as before. A
harness with no `reach` row is not asked, so a Claude or Codex run's folder is made by
its own `moxi rounds claim`.

**OpenCode.** OpenCode has a composer of its own. In a terminal or a slot it starts
as `opencode <folder>` with its first turn on `--prompt`; headless it runs
`opencode run` with the first turn as the message words and `--dir <folder>`.
Each launch composes one config object from its rows and hands it to OpenCode in
`OPENCODE_CONFIG_CONTENT`, never writing OpenCode's own config files: `model`
(`-m`), `agent` (`--agent`), `variant` (its effort: `--variant` headless, else
the agent's `variant` setting, which needs `--agent`), `small_model`, `steps`
(the agent's step cap, which needs `--agent`), `permission` (repeatable
`<tool>[.<pattern>]=allow|ask|deny`, a posture row), `mcp_off` (servers turned
off for the launch), `instruction_files`, `subagent_depth`, and `config`
(repeatable `<dotted key>=<value>`: a key a row, the posture or an owner sets is
refused, naming it). `--no-read-claude-code` keeps the launch from reading
Claude Code's prompt and skills folders. A `skills` keep-list sets
`permission.skill` to deny every skill name except the names it keeps. The launch
records the hash of the full sorted config object as `skills_hash`; turns' host reads
that object from the matching hash-named private JSON file. `auto_approve` (`--auto`) is a posture
row; its hidden spellings `--yolo` and `--dangerously-skip-permissions` are
refused as it. A launch with a comms name runs comms' OpenCode wrapper
(`moxi comms opencode --name N`), which binds the name and execs turns' OpenCode
host with the host's flags; the options file and instructions file go to the
wrapper, and a headless launch gives it `--headless`, one `--exit` per exit-rule
value and the first turn on `--brief`. Extra flags on such a launch are refused,
as for Codex. Standing instructions are
carried by the host and refused in the other modes (`not-carried`); resume and fork refuse it
(`harness-not-reached`) until a launch can run under turns' OpenCode host, and
with turns installed a launch still runs as above and says so in a warning line.
Sign in with `opencode providers login`; the launcher reads no OpenCode sign-in
status.

**Where it runs.** `--target terminal` (the default) becomes the harness in this terminal:
on Linux and macOS the launcher execs it, on Windows it starts the harness and waits for it.
`--target headless` starts the harness's non-interactive mode (`claude -p`, `codex exec`)
detached, with the brief as its prompt, its output going to the launch's run log; a
headless launch needs a brief. It runs under a waiter: a small detached launcher process
that starts the harness as its child, records the harness's pid on the launch's row (so
the row's pid is the harness's), keeps its own pid in the row's values as `waiter`, and
writes the run's end to the launch log as an `ended` event (the exit status, or the
signal on Linux and macOS, and the time). Ending the run (`moxi launcher queue remove
--end`, or a child's end) ends the harness's tree with the core's tree ender
(`moxi.proc.end_tree`), not the waiter, which then writes the end. While another process
holds the launch log's lock, the waiter tries the end again for up to ten minutes, keeping
the time the run ended; the run reads as running meanwhile. Past that it says in the run
log, in one line, what it couldn't write, and the run reads lost. `--max-budget-usd N` is
Claude's own dollar stop, offered in its headless mode only. A headless Codex launch runs
under turns' Codex host, with no window, wherever the host can start (turns' `codex`
extra installed), so turns reaches it and a steer can go into its turn: the host takes no
prompt, so the launch's deliverer sends the brief as its first turn, waits for that turn
to end, records how it ended, and ends the host. Where the host can't start it is
`codex exec`, and the launch says so in a warning line. The host runs on Linux, macOS and
Windows, on Windows with Codex 0.172.0 or later. There turns can still give a reason it
can't start (`codex_host_refusal`): a Windows with no Unix sockets, a socket path too long
for Codex, or an older Codex. Where it does, a Codex launch with a comms identity, any
Codex resume or fork, and, with turns' `codex` extra installed, a Codex launch in this
terminal or a slot are refused (`not-yet`, exit 3) before anything starts, with turns'
reason and what to do instead. A headless one without an identity is `codex exec`, with
the reason in its warning, and one in a window without the extra opens plain Codex with
its warning, as anywhere the host is not installed. Beside a turns too old to give such a
reason, a headless launch stays `codex exec` where Python has no Unix sockets (Windows),
with a warning. `presets check` warns of a
rotation entry whose `limit.wrap_marks` can't reach its runs (`wrap-unreachable`). With a
comms identity it runs comms' wrapper instead (below). `--target slot` starts the session in a tmux slot, and needs
the slots module (Linux and WSL2; macOS untested). `--slot` names the slot; a launch with
any other target that names one is refused, exit 2. A named slot whose tmux session is
gone (`missing`) is made again first; one held by another holder, a park's reservation
among them, is refused `held`. A slot launch that names no slot takes the lowest slot
with no session running and no hold, making a missing one again, else a new slot. A launch
that made a new slot says so on its line ("made slot N: no slot was free"), a launch that
then fails included, records a
`slot-made` event with the number, and carries `slot_made: true` in `resume --json` and
`fork --json` and in the page server's answer for that launch (`/api/launches?request=`). Where
slots' `max_slots` cap is reached, slots refuses the new slot and the launch ends
`failed`, `no-free-slot`, exit 3, with slots' words naming the setting.

**A slot knows the desktop it runs beside.** slots' server starts before the desktop
does, so its environment holds none of the names by which a program finds the desktop,
and a browser started in a slot then can't open the desktop's key store. On Linux each
launch into a slot, a relaunch, a resume and a fork included, asks the user manager for
them as they are at that moment (`systemctl --user show-environment`, read only, with a
2 s limit): `XDG_CURRENT_DESKTOP`, `XDG_SESSION_DESKTOP`, `DESKTOP_SESSION`,
`KDE_FULL_SESSION`, `KDE_SESSION_VERSION`, `GNOME_DESKTOP_SESSION_ID` and
`DBUS_SESSION_BUS_ADDRESS`. Each it holds wins over the launching process's value and the
launch row's recorded one; where it names a desktop, any of them it doesn't hold is left
out, so a desktop changed from KDE to GNOME doesn't leave both named. A value the launch,
its preset or its account sets still wins. `DISPLAY`, `WAYLAND_DISPLAY` and `XAUTHORITY`
never come in from there, so git and ssh open no password window on your screen from a
slot. Without systemd, on macOS and Windows, or when the manager doesn't answer in time,
the launch goes on as before. Where the manager shows a screen but none of the desktop's
names and the launch holds none either, the launch warns that a program in the slot may
not find the desktop's key store. `moxi launcher preview` of a slot launch reads the
names the same way, so it shows what the launch would give.

**A comms name on the ACP target.** A launch on `--target acp` with `--identity` runs
comms' ACP wrapper, `moxi comms acp --harness H --name N`, with `--scope`, each
`--director`, `--no-policy-directors`, `--steered-by` and `--lead` as the launch sets them
(see "Who may steer it" under Presets), then the host's own words; the wrapper binds the
name and then becomes turns' ACP host, so the session never runs without its name. The launch waits for the bind before it waits for the session: a
wrapper that exits 75 ends the row `comms-no-answer` (or `comms-offline` when comms says
its daemon isn't running), one that exits 3 ends it `identity-taken`, and no first turn is
sent. A comms that isn't installed, or that has no such wrapper (`ACP_WRAPPER_FLAGS` in its
API), is refused before anything starts, and so is a launch that needs a host option the
wrapper doesn't hand on, naming the row. This holds for every harness with an `acp` mode;
for Antigravity the name, scope, directors, start posture and instructions are taken on
this target only, for Grok and Muse on this target and in a named launch in a terminal or
a slot, and `skills` on none. A named Antigravity session in
`default` or `accept-edits` waits at its first send until someone allows it on the
Sessions page, since in those modes Antigravity asks before an MCP tool call, comms' own
tools included; receiving needs no one. A session in `auto` (with `--off-posture`) sends
without asking. Made again from its card on Home, a launch that ran on this target and
is refused on the page's default runs again on this target.

**The ACP target.** `--target acp` is one more way in, beside the terminal, headless and
slot launches, which stay as they are. It starts turns' ACP host
(`moxi-turns-acp-host`) detached, under a waiter as a headless launch is, and the host
runs the agent turns' ACP profile names for the harness and serves the session's
endpoint. It needs turns, and a turns that has an ACP profile for the harness; a profile
with no command, or a harness turns' settings move to ACP v2, is refused before the
launch's row is written. The seat's identity block, its instructions and its start
posture go in the host's instructions file; the brief or handoff is sent as the first
turn once the session is ready, and a launch that is not ready in time is ended and its
row fails. The agent names the session id, so the launch learns it at ready (source
`acp`) rather than minting one, and turns finds the session by the host's process for
any harness. Resume, exit, steer and the wrap-up reach such a launch whatever the
harness's own traits say; a resume passes the stored id to the host, and is refused
only when the profile offers neither resume nor load. Every harness with an `acp` mode
takes `model`, the harness's own id for it (`gpt-6-luna`, `provider/model`, `grok-4.7`,
`muse-wonder-1.0`), typed, from a preset, or from `[defaults]` as on every other target:
turns' ACP host sets it once the session is open and reads it back before any prompt. The
row's `values` are only the form's suggestions; the list the harness gives as the session
opens decides, and Moxi translates no name. A name the harness doesn't list, or doesn't
take, fails the launch with the names it offers, the row ends `failed` with the reason in
its run log, and the reason ends "type --model, or --leave-out model". Copilot is the one
exception: it may not list a model your own provider serves, so it is sent all the same
and the read-back decides. A resume and a relaunch set the row's model again; a resume of a
launch with none sends none. OpenCode's `provider/model/variant` form isn't in its list,
so it is refused. Effort is not carried this way. turns' README has the rest. Flags passed
on and a fork are refused on this target for now, never dropped. A resume of a launch with a comms name runs comms' ACP wrapper again with the
row's name, scope, directors and posture, and hands it `--resume`; a comms whose wrapper
doesn't hand `--resume` on is refused (upgrade moxi-comms). So are `keep_warm` on and `recycle_on_expiry` set, on every harness:
turns' ACP host doesn't tell cache where the session is kept, so nothing would keep it warm
or recycle it. From your `[defaults]` either is left out with a warning and the launch goes
on, and a resume or relaunch leaves out, with the same warning, one its row holds.
A harness with an `acp` mode in its catalog (Antigravity, Codex, OpenCode, Copilot, Grok
and Muse) has its other rows checked against it: one you chose that the mode doesn't take
is refused, and one that is only a default is left out and recorded on the launch.
Antigravity's takes the model, effort, mode and extra folders. With no mode chosen it runs
in agy's `default`, where commands ask; any other mode needs `--off-posture`. Its identity
block, instructions and start posture go in the host's instructions file, which turns sends
in the session's `_meta.antigravity.systemPrompt.append`, never in a prompt.
Grok's `acp` mode takes the folder, the model and `permission_mode`, and
keeps a `GROK_SANDBOX` you export. Its `permission_mode` takes `default`, `auto` or
`bypassPermissions` over ACP: another value chosen is refused, and one from `[defaults]`
is left out and recorded, with the line `permission_mode X from your saved defaults is not
applied: Grok over ACP takes default, auto or bypassPermissions`. In a launch you start
yourself, your `[defaults] permission_mode` is the launch's mode, as on Grok's other
targets: `auto` and `bypassPermissions` go to the host with no `--off-posture`, the launch
records `mode_from_defaults: true` beside the mode, and it says so in one line
(`permission_mode bypassPermissions, from your saved defaults: Grok runs tools without
asking you`, or `permission_mode auto, from your saved defaults`). The saved mode is then
the launch's default: a mode typed or set by the preset at the same value needs no
`--off-posture`, and any other, Grok's own `default` included, does. Where Moxi can't tell
that a person started the launch, the saved mode is left out and recorded, with the line
`permission_mode X from your saved defaults is not applied: Moxi can't tell that a person
started this launch`, and `auto` or `bypassPermissions` chosen for it needs `--off-posture`
whatever `[defaults]` holds; with `--off-posture` and a saved mode nobody chose, the mode is
left out too. Turns' prompts-off grant never lets Grok run in a mode where nothing asks
without it, because a file named with `@` in a message is attached without a tool call, so
no guard judges it. In `auto` Grok judges each shell command with a model call of its own
and refuses one it finds unsafe, with no question to you; the launch and its preview say
so. Grok gives no mode back over ACP, so these lines say what Moxi asked the host for.

A launch you start yourself is one from the launcher page (its preview and a recent launch
started again there included, and a resume there), or a `moxi launcher run`, `preview` or
`resume` typed in your own terminal, with or without a preset, whose environment carries no
queue stamp and where the core's person test holds: a terminal on both standard streams,
and no harness and nothing Moxi started above the process. A child, a queued run, a launch
asked from another machine, a relaunch, recycle, keep-warm or restore the launcher makes
itself, and a launch through the Python API are nobody's, and so is any launch where the
process walk fails. Its limits: an agent that types into your own open shell, or opens a
pane in your own tmux server, looks like you. Two of your own shells read as nobody's: one
in a Moxi slot, and one in your own tmux where Moxi's slots run without a service unit; so
does a command whose output goes to a pipe or a file. The saved mode is left out there,
which is the safe side.

A resume or a relaunch of a launch whose row has `mode_from_defaults` asks again, about
whoever makes it: for you, the row's recorded mode goes to the host again, even where
`[defaults]` has changed since; for anyone else it is left out with the line above, and the
new row keeps both values, so your next resume has the mode again. A row whose launch
carried `--off-posture` replays its mode whoever asks, and a clear stays in the same host
and keeps the mode. `moxi launcher show` prints the recorded mode and `mode_from_defaults`.

A launch is also refused, without `--off-posture`, when a
file the harness reads would give it another permission mode, as a `defaultMode` in a
`.claude/settings.json` or a `permission_mode` in Grok's own `config.toml` does for Grok, or
when that `config.toml` can't be read; the refusal names the file. A saved
`bypassPermissions` in a launch you start yourself skips that check and tells the host
`--off-posture`, since no file can make Grok ask less; the row still records
`off_posture: false`. A resume and a relaunch read those files again, and so does the host
before the new session a clear opens.
OpenCode's takes none of its rows but the directory and the model; with `compaction.enabled` off, it
also turns OpenCode's automatic compaction off. turns refuses an OpenCode ACP
launch before anything starts when a call-step guard that is on covers one of OpenCode's own
tools and turns' OpenCode plugin won't load in it; turns' README has the rule. The first
launch after the plugin is placed can take a minute or more. Muse's takes the model, `trust_cwd`,
`disable_request_user_input` and `session_mode`, a posture row that says when Muse asks
before a tool runs; left at its default, Muse
asks on request, or keeps a stricter mode you set in Muse yourself.
GitHub Copilot CLI runs on this target alone. Its mode takes `model`, `effort` and
`session_mode`, a posture row that says when Copilot asks before a tool runs;
`allow-all` and `autopilot` ask nobody, so they need `--off-posture` unless your defaults
set them. A launch that should ask is refused while `COPILOT_ALLOW_ALL` is set, which
would turn the asking off unseen. While a guard covers a shell command or a file write, a
launch is refused before Copilot starts when workflow scripts are enabled through Copilot's
visible settings, feature-flags variable or `acp.commands` words.
Codex's takes the model and `access_mode`, a posture row with `agent` as its default; its adapter uses
your installed Codex unless turns' `acp.bundled_cli` names `codex`.

**Prompts off, unattended.** On this target the mode row (Codex's `access_mode`, Copilot's
and Muse's `session_mode`) set to a mode where the harness asks nobody (the turns profile's
`no_ask_modes`) needs no `--off-posture` when all of these hold: turns' profile says its
pre-tool hook sees every call (`pre_tool_complete`) and that tests showed its guards still
do with prompts off (`prompts_off_proved`); its hook path runs on this system; the value
comes from the preset, not typed or left out; the launch isn't from the launcher page,
whose checkbox stays the consent there; and a call-step guard that is on judges the
harness's calls at its hook (a guard that names only ACP kinds of call doesn't count on a
harness whose hook gives no kind). Only that row is covered: every other posture row off
its default still needs `--off-posture`. Such a launch passes turns' host `--needs-guards`,
which ends it before any prompt if its hooks don't register, and records `needs_guards`
on its row, which a resume or a relaunch passes again without judging the launch anew.
Where a condition fails, the `off-posture` refusal names it, and says when the guards
that cover the harness's calls wouldn't see every call. No harness turns ships passes yet,
so for now every such mode still needs `--off-posture`; turns' README says why for each.
The queue's checks (at `moxi launcher queue add`, a rotation entry's preset and the tick's
job preset) read the same grant, but a queued run's targets are `headless` and `slot`, which
it never covers. A launch the page sends to another machine goes as `moxi launcher run`
words, so that machine judges it as not the page's.

**How a slot launch starts.** Claude Code can open on a screen of its own before the
session runs: the folder-trust screen, the development-channels screen, and in
`bypassPermissions` the bypass-permissions warning. A Claude slot launch watches for every
one of them, whatever your settings say. A screen whose `startup.*` setting is on is
answered; one whose setting is off ends the launch at once, `screen-not-answered`, with
nothing pressed, the rows the screen showed, and the setting that would answer it. With
`startup.trust_dialog` on, the launch first marks its folder's git root trusted in Claude
Code's own config, so the trust screen does not show at all. Claude Code also asks, one
screen each, about every folder passed with `--add-dir` that it doesn't trust, and every
launch passes its own scratch folder that way. The launcher answers "Yes, add it" for that
folder, with no setting, and only while the screen names exactly it. That answer lets
Claude Code load skills, commands and agents from the folder, so a folder you passed with
`add_dir` ends the launch at once, `screen-not-answered`: attach and answer it, or run
`claude` once in that folder and trust it there, and it is not asked about again. A
launch in this terminal watches for none of these screens: you answer them yourself, the
question about the scratch folder too, and the launcher sends no first turn it owes when the
session isn't ready by the end of `ready.wait_s`. A `bypassPermissions` slot
launch passes Claude Code a settings file of its own, `<request id>.settings.json` among
its run files, holding `skipDangerousModePermissionPrompt: true` for that launch only; a
`--settings` you pass is read (never changed) and merged into it, so the session gets one.
A Claude launch whose settings name an `apiKeyHelper` is refused before its run file or
launch row is written when its environment also holds `ANTHROPIC_AUTH_TOKEN`,
`ANTHROPIC_API_KEY` or an enabled Claude provider switch. Those credentials take
precedence over the helper; the refusal names what to unset, or you can drop the helper.
A relaunch checks this before it touches its session. `moxi launcher preview` refuses such
a launch too, as does the page's preview, except for a terminal launch, which runs in your
terminal's environment and not the page server's.
This check covers credentials in the launch's environment. It does not check whether
Remote Control or a saved claude.ai login beside the key changes which account is billed.
A Codex launch settles its folder's trust on its own command line (below), so Codex's
trust screen does not show. A Muse slot launch likewise passes its per-run workspace
trust flag, so Muse's trust screen does not show and no saved trust choice is written.
An Antigravity slot launch watches for agy's folder-trust screen but never answers it.
If it appears, the launch ends `failed`, `screen-not-answered`, with the session left in
its slot for you to attach and answer (unless the run queue made the launch, below). Every Antigravity slot launch now waits up to
`startup.wait_s` when the screen does not appear, then ends `started`, `ready-unknown`.

Three more Claude Code screens are on the watch with no setting, and the launcher never
answers them: the first-run theme picker and the welcome screen ("Security notes ... Press
Enter to continue"), which show in a config folder Claude Code has never run in, and the
"Claude in Chrome extension detected" dialog, which shows once onboarding is done until
it is answered once. Each ends the launch at once, `screen-not-answered`, naming the
screen. For the first two, run `claude` once in a terminal with the same
`CLAUDE_CONFIG_DIR` and finish its setup; for the Chrome dialog, answer it once in a
terminal session.

Then every slot launch waits for its session to be ready, up to `ready.wait_s`, first
turn owed or not. With nothing that can say so (no turns), it ends `started` with the
reason `ready-unknown`: attach to the slot to see it. A launch of a new session (a fresh
launch or a resume) that finds a screen it won't answer, or no ready in time (`no-ready`),
ends `failed`, exit 1, naming the slot. The `no-ready` line names both causes a launch
can't tell apart: a screen the launcher doesn't know, and a session turns isn't running
in. Unless the run queue made the launch, the session is never stopped: it stays in its slot
for you to attach to. A relaunch
has already exited the session it replaces, so the same
findings only flag it: its row stays `started` with a `flagged` event, a self relaunch's
run ends `first-turn-not-sent` (its handoff is not sent), a director's ends `relaunched`
with the finding as its word, and either tells the directors. A relaunch fails only when
its new session is not running.

A slot launch the run queue made is not left at a startup screen, since its job has failed
by then and a session revived by hand would run outside the queue:

- With `startup.trust_dialog` off, a Claude launch reads Claude Code's own config before it
  takes a slot. When nothing there trusts the folder, a folder above it, or a linked
  worktree's main checkout, the launch ends `failed`, `folder-untrusted`, exit 3, and no
  slot is taken. Its line names the folder, the file and the fix. A config that can't be
  read refuses nothing.
- A launch that fails while one of the screens above shows, at the watch or at the end of
  the ready wait, has its session ended, whoever is attached, so the slot takes the next
  launch. Its line says whether the session was ended, and `moxi launcher exits` lists the
  end. One that ends `no-ready` with none of those screens showing keeps its session and
  its slot.

The job's failure notice carries the same words.

**Codex folder trust.** Every Codex launch, interactive, under turns' host or headless,
passes its folder's trust level itself, so Codex neither asks nor writes a `[projects]`
entry into its config. With `trust_cwd` on, the folder runs `trusted`. With it off, your
Codex config (`$CODEX_HOME/config.toml`, else `~/.codex/config.toml`) decides when it gives
the folder, or the git project it belongs to, a trust level; with no entry there, the
folder runs `trusted` for this launch only, written nowhere. A folder you want untrusted
needs one `trust_level = "untrusted"` entry there. `preview` prints which case applied,
and the launch records it as its `trust` value. The launcher never writes Codex's config.

**Pi folder trust.** A Pi launch settles its folder's trust on the command line, so a
launch in a fresh folder never waits at Pi's trust question. With the `trust_cwd` row on
it passes `--approve`, which trusts the folder for this launch only. With it off, your Pi
trust file (`trust.json` in Pi's agent folder) decides when it saves `true` or `false` for
the folder or the nearest folder above it, matched as Pi matches paths (without case on
Windows), and the launcher passes nothing; with no decision there, or a file that can't
be read, the launch passes `--approve` for this launch only. `preview` prints which case
applied, and the launch records it as its `trust` value. The launcher never writes Pi's
trust file.

**Antigravity folder trust.** Every Antigravity slot launch trusts its own folder for
that launch through one inline settings object, so agy's folder-trust question no longer
appears there. The object keeps the person's `settings` row object and trusted workspaces,
then adds the launch folder and its distinct canonical path. In a linked worktree, when
the worktree's own git files point both ways between its `.git` file, git directory and
common directory, the object also adds read-only rules for the `.git` file and common
directory. That common-directory read exposes every branch's objects and refs and the
repository's `config`, which may hold a credential in a remote URL. The person's saved
and per-launch allow, deny and ask rules are kept; no launcher-supplied write rule is
added. A path whose spelling cannot be carried safely gets no rule. The object also
turns off agy's feedback survey unless the row set it. The launcher reads agy's saved
`~/.gemini/antigravity-cli/settings.json` for the launch record and permission rules but
never writes it or a file named by the row. A saved file or row value it cannot read as
the needed JSON is refused `trust-unsettled` before agy starts. A terminal launch still
passes the row as given and shows agy's own trust question for an unseen folder.

**The brief.** Without turns, the brief (or the handoff) is the harness's opening prompt.
With turns, a launch in this terminal or in a slot waits until the session is ready and
sends the brief as its first turn, once. If turns cannot say whether it went in, the
launch log says the brief is unconfirmed; it is never sent twice.

Before a first turn goes directly to Claude Code or Grok, the launcher writes an existing
path with `@` in front in a form that the harness reads as text instead of attaching the
file or folder. Nothing else changes. This covers an inline brief, a brief file, a
handoff, a preset, a queued launch and a replay. A windowed Claude Code launch reached
through turns keeps the text as given because turns already sends it as plain text. The
launch log keeps the brief as given; `preview` shows the prepared first turn. To ask the
agent to read a file, name its path without `@` and ask it to read the file.

The lookup happens in the launch folder on the machine that runs the session. For a
launch that passes `--worktree` (or `-w`), paths tracked in the commit the worktree will
start from also count: for Claude Code, `origin`'s default branch (unless its worktree
`baseRef` setting says `head`), read from the worktree's top even when launched from a
subfolder; for Grok, the ref given to `--worktree-ref` or its ref alias (or `HEAD` when
omitted), read from the same subfolder in the worktree. When the launcher cannot tell
which commit the harness will pick, every candidate commit is checked. If git cannot be
read, only the launch folder decides. A file made after composition but before the
harness reads the first turn can still be attached; changing every possible `@` path
would also change ordinary names that do not name files.

**The start posture.** The `posture` row tells the agent how its session begins. The
launcher writes it as one line, `start posture: <value>`, in the identity lines the
session starts with (see "The identity block" below), or, where a session gets no
identity block (a Codex launch without turns, or a headless one), as the second line of
its opening prompt. Past one check on the brief, the launcher does nothing else with it:
the word is for the agent, and your own instructions can say more about each. Unset, the
default, there is no line.

- `operator`: the operator, the person running Moxi, is at this session and directs it.
  The agent takes its work from that person as it comes. A brief is sent, and the
  session reads it and then waits.
- `go`: nobody is waiting at this session to direct it. The agent starts on its brief at
  once and carries it through. A `go` launch with no brief, brief file or handoff would
  sit idle, so `preview` and `run` refuse it (`posture-brief`). Passed-on words never
  count as its first turn; give a brief, a brief file or a handoff. A relaunch launches
  its row again. A resumed session does
  not wake itself either, so a resume of a `go` launch needs a brief (`--brief` or
  `--brief-file`), and is refused without one (`posture-brief`). That holds for the
  session a `go` launch was relaunched into too: a resume reads the posture the launch was
  configured with, not the `relaunched` or `with:` one its relaunch started on. A plain
  resume takes none: `moxi launcher resume --plain`, and Home's `Continue the last
  session` with an empty box, resume the session with no first turn.
- `with:<identity>` (needs comms): the session works for a director, the comms identity
  named. A director is a session that hands this one its work and hears back through
  comms; a launch lists its directors with `--director`. The director sends the first
  message, so a brief under this posture is refused (`posture-brief`). A typed
  `--handoff` is sent as the first turn, and the director's message comes after it.
- `relaunched (handoff: <file>)`: the launcher's own, never set by a preset. A session
  relaunched with a handoff, by itself or by a director, starts with it, and reads that
  file before anything else; the `moxi-handoff` skill the launcher ships says so.

`moxi launcher preview` takes the same words as `run` and prints the command, the
resolved comms identity (when the launch binds one) and the environment variables the
launch would set, starting nothing. For a launch that sets `start_text_off` (Start texts
left out, below), or in a project that leaves a package out, it prints a `start text
off:` line, unless every text the launch names stays.

It then prints what the agent would read at its start, counted by turns before the
launch: turns asks each installed package what it would give (its start preview, the
launcher's own among them), shares the start text's room as a real start does and adds
it up. The estimate uses 3 characters a token on Claude Code and 4 on other tools.

```text
at its start, about 630 tokens on claude (estimate; start text 510 of 3,170):
  comms         about 360  how it uses its mail
  memory        about 95   past sessions and how to search them; grows to about 400
  launcher      about 80   its name and instructions
  launcher      about 60   its helpers' instructions; the helpers it can start
  comms' tools  about 40   its six message tools, once comms runs; about 1,550 more on first use
off for every agent: remote, rounds, turns
your own instruction files: none
not counted: Claude Code's own prompt and tools, other tools' servers
```

Each row is one package's text, tools or skill, largest first, then those not known (with
why), then those that are off (with what the agent misses); a launch named in comms with
a helper that sets `parent_instructions` gives the block above. A row says when it was cut to
fit the start text's room, when it grows, and what comes only on first use. What isn't
known is never 0: the total then reads `at least`. A launch no start text reaches (one
that runs the tool by itself) counts no start-list text, and says so. Your own
instruction files, such as `CLAUDE.md` and `AGENTS.md`, stand apart from the total. Not
counted are the tool's own system prompt and tools, and other tools' servers. Without
turns, or with one too old to count, the block is one line, `at its start: not counted;
...`; nothing in the count stops the preview. `--json` gives the count as `start_cost`
(`used_tokens` and `room_tokens` beside turns' own figures) and why there is none as
`start_cost_problem`, never a text. The count starts nothing, writes nothing, claims no
launch and picks no handoff; `run`, the page's preview and a relaunch never count.

The launcher's own share is the seat text its launch carries (Claude Code's and Pi's
system prompt file, the instructions file over ACP, under turns' OpenCode host and behind
comms' terminal wrapper, and a Codex seat's instructions under turns' host, which are
never cut), a Codex session's block under turns' host (with its instructions where the
launch could not give them to the host), an
ACP session's launch lines, the handoff lines, its helpers' `parent_instructions` and
lines, and the `moxi-handoff` skill where it is placed for the tool. Before the launch the
session id isn't known, so a text that holds it counts one of a UUID's length.

### On a memory snapshot

`--memory-snapshot NAME` (the `memory_snapshot` row, Config › Roots; needs memory with
its memory snapshot seat) runs the launch on a memory snapshot memory cut: a seat, whose
memory, sessions and notes read only what stood before the snapshot's moment. A preview
and a check of presets make nothing. The launch makes one run of the snapshot, named by
its request id, just before the session starts, and the session works in the run's clone
of the repo, at the place the launch's folder has in the live work tree (a linked
worktree's or a folder below the repo's top included). The launch log keeps the live
folder and the snapshot's name, so a relaunch, a replay and a fork child each make a new
run from the live folder, and a fork child copies the row. A run that can't be made ends
the row `failed` with memory's words and fix.

memory's variables reach the session after the scrub, so a value the caller holds never
does. With notes, `MOXI_NOTES_DIR` is the snapshot's frozen copy of the launch's notes
folder (the `notes_dir` row's, else the one notes gives the live folder); a notes folder
the snapshot froze no copy of is refused, naming `--notes-dir`. The model, the sign-in,
the harness's own home, the launcher's settings and the delivery of turns and comms stay
live.

memory reads a run as going while its lock is held. The launcher hands the lock to a small
holder (`python -m moxi_launcher.memory_seat hold`) that holds it until the session's
process ends. The holder starts first and says in the launch's run log that it waits; only
then does the launcher let the lock go, and the holder, trying in a tight loop, takes it.
For that moment, under a millisecond on an idle machine, the run reads as free, and a
`moxi memory snapshot remove` that lands in it removes the run. The holder then makes
nothing again: it says the run is gone and ends. In this terminal on Linux and macOS the
launch then fails before the harness starts; on any other target the session, whose folder
is gone, is ended, and the row and the run log say the memory snapshot was removed. On
Windows this terminal waits for the harness, and the launcher keeps the lock itself. The
lock is let go only once no process of the session is left. A slot launch that fails
`no-ready`, `screen-not-answered` or `screen-mismatch` leaves Claude Code running in the
slot, so the holder takes the lock as for a started session; when the session's process
can't be found, the launcher keeps the lock while its own process lives and says so. A
start that fails before any process began, or whose process is gone, lets the lock go.

Each run works in a new folder, its own clone, so in a slot Claude Code asks whether to
trust the folder at every launch on a snapshot, even when the live folder is trusted. The
launcher answers it where `startup.trust_dialog` is on; a headless launch is never asked.

A launch from inside a seat that names no snapshot takes the caller's, and works in the
caller's clone; another name is refused there. Before anything is written a launch is
refused, with its fix, when memory doesn't publish the seat, the snapshot isn't there or
was cut under an index schema this memory can't read, the snapshot holds no clone of the
launch's repo (`--repo-dir`), the folder is in no git repository (a limit of this
version), or the harness doesn't take memory. A resume or fork of a Claude Code seat from
a new run is refused too, since Claude Code keeps its transcript under its working folder.
memory's read guard reads every call of Claude Code and Pi; on another harness the launch
and its preview say in one warning line which calls it doesn't read. memory's snapshots,
and so its seats, run on Linux, macOS and Windows.

`--memory-snapshot-sandboxed` (the `memory_snapshot_sandboxed` row, Config › Roots, off by
default; needs a memory that publishes its seat's sandbox calls) also puts the seat's
shell calls in its harness's own OS sandbox. Only Claude Code has one here, from 2.1.323,
on Linux (bubblewrap) and macOS (Seatbelt); the row is refused on Windows, on any other
harness, without a snapshot, and when the launch sets `CLAUDE_CODE_SHELL_PREFIX`. memory's
rules decide what a shell call reaches: its data folder, notes and the canary hidden, the
snapshot's opened parts read-only, the run's `state/`, `data/`, `runtime/` and clone
writable, and the transcripts and every `.claude` settings folder of the clone and the
seat's folder not writable. The launch lays that `sandbox` block over its own settings in
the launch's settings run file, and before the seat starts runs three checks, each of
which fails the launch with the reason:

- the version: the binary the seat starts with must print 2.1.323 or later to
  `--version`, which memory notes in the run's sandbox record;
- the settings loaded: every settings source Claude Code loads for the seat (the managed
  files and, on macOS, managed preferences; the server-managed cache and user settings in
  its home; the project and local files of each settings folder; the launch's own value)
  must read, and none may widen the reach (an excluded command, unsandboxed commands
  allowed, an `allowRead` or `allowWrite` entry reaching a hidden folder, Unix sockets, an
  `Edit(...)` rule, added folder or `--add-dir` reaching one, an `env` key setting
  `CLAUDE_CODE_SHELL_PREFIX`, and the like);
- the probe turn: one headless `claude -p` turn with the seat's binary, settings, model,
  added folders, environment and folder runs `moxi memory snapshot probe` once. Its
  stderr must list no setting that did not load or was skipped, and its line in the run's
  `state/sandbox-signs.jsonl`, read from outside, must show the canary refused (the canary
  there and holding its token) and the run's `state/` written and read back within 120 s;
  a line in which the probe says it can't tell the seat's clone refuses, quoting it.
  The launch reads that line, never the model's reply. The probe turn carries no launch
  request stamp, so its session never takes the launch's row.

The seat starts with `DISABLE_UPDATES=1`, so it runs the version the check read. A fork
child or a launch from inside a sandboxed seat is sandboxed too, and runs all three checks
for its own run.

`--memory-snapshot-session ID` (the `memory_snapshot_session` row, beside it; needs
`memory_snapshot`, and sessions at interface 19) starts the seat's main session as a
resumed copy of session ID as the snapshot's cut list holds it, so a fork forks a real
lead-up; empty, the main session starts fresh. The launch has sessions copy the session's
entries, each up to its byte, under a new id into the home the launch's harness runs with
(its account's or `profile_dir`'s when it has one), where the harness looks for the
sessions of the seat's folder in the run's clone, then resumes the copy there. The session
copied may lie in another home, such as another account's; the row records the copy's id as the launch's session, which memory's start
listener records as the run's. A preview copies nothing and shows the resume of ID, with a
line saying the copy is made at launch. Before anything is written the launch is refused,
with its fix, when the cut list holds no entry of the launch's harness for ID, a file of
it changed or is gone since the snapshot, the launcher can't resume a session of that
harness here (its composer refuses the resume, as a Codex launch without turns' host
does, so every Codex one on Windows), or sessions is missing or doesn't publish the copy.
A fork child and a child preset's launch drop the row and start as they always do, and a
resume of the launch makes no new copy.

### The session's name

Every launch has a name. `--name TEXT` (or `name` in a preset) sets it; a launch that
sets none is named from a template, `<date>-<time>-<project>-<agent>` as shipped,
which gives `20261108-1245-docs-planner` for the seat `planner` in the project `docs`, and
`20261108-1245-docs` for a launch with no seat or agent. The name is recorded with the
launch, a taken slot in the browser is labelled with it, and Claude Code shows it as the
session's display name
unless `--native-name` (or `native_name` in `[defaults]` or a preset) sets another.
Codex has no display name, so there it is the launcher's label only. A relaunch or a
resume keeps the name its launch had.

A template is text with pieces in angle brackets, filled in the order written:

| piece | filled with |
|---|---|
| `<project>` | the project key, else the name of the folder the session starts in |
| `<agent>` | the seat's name when the launch names a seat, else its agent role |
| `<model>` | the model the launch names; empty on the harness's default |
| `<identity>`, `<scope>` | the comms name, and its scope beside one; empty without comms |
| `<instance>` | the lowest number that makes the name differ from every running launch's |
| `<date[:format]>`, `<time[:format]>` | the local date (`yyyymmdd`) and time (`hhmm`), or as the format says |

A format is read by its tokens, in either case: `yyyy`, `yy`, `mmm` (`Nov`), `mm` (the
month, or the minutes after an `hh`), `dd`, `hh` (24 hours), `ss`; a format holding `%`
is taken as `strftime`'s. The filled name is then cleaned: anything outside printable
ASCII becomes a dash, dashes in a row become one (an empty piece leaves two), the name
starts with a letter or a digit and is cut at 63 characters; a name with nothing left is
`launch`.

`name.template` holds the template for every launch, and `name.templates` one of its own
per project, by project key:

    moxi config set launcher name.template '<identity>-<date:mmm-dd-yyyy hh:mm>'
    moxi config set launcher name.templates '{docs = "<project> <time:hh:mm>"}'

A template that names another piece, or holds a `<` or `>` outside a piece, is not used:
the launch is named by the shipped template and warns, naming the setting.

## Presets

Presets live in `presets.toml` in the launcher's config directory. The launcher ships no
seat or project presets; installed modules may ship child presets.

```toml
[defaults]                     # your defaults for every launch
permission_mode = "acceptEdits"

[seat.planner]                 # a seat: a saved setup for a standing agent
harness = "claude"
model = "opus"
settings = "~/agents/planner-settings.json"
strict_mcp_config = true
instructions_file = "~/agents/planner.md"
home = "~/work/site"           # a path, or a project key with projects installed

[project.docs]                 # a project preset: where to work
cwd = "~/work/docs"
harness = "codex"
sandbox = "workspace-write"
```

Every key is a catalog row of the preset's harness or one of the launcher's rows. A seat's
standing text is `instructions` or `instructions_file`, never both, and a preset names at
most one place (`cwd`, `project`, `scratch`, `inbox`, or a seat's `home`).

**Listed.** A seat or project preset may set `listed = true` or `listed = false`, which
says whether Home, the launch box and All agents list it. Without it, a preset is listed
unless a run queue lane (a `[rotation.NAME]` table) names it as its `preset`, in rotation
or not: you never start an agent under such a setup yourself, so the lists leave it out,
and the names the queue starts through it with it. `listed` is no launch setting: no launch
takes it, the Options panel doesn't show it, `[defaults]` refuses it as an unknown key, and
any value but `true` or `false` is an error of `presets check` that the lists read as
unset. `moxi launcher presets set project NAME listed=true` writes it, and the side sheet's
`Listed` line sets it to `Yes` or `No`, or leaves it out with `Not set`. Nothing of this is
stored: each read applies the file as it stands, so a lane taken away lists its setup again
at the next read. `moxi launcher presets list` and a new preset's Start from show every
preset, listed or not.

**The identity block.** A launched session gets a few lines that say who and where it is,
then its seat's instructions, then the lines that are new at each launch:

```text
--- LAUNCH IDENTITY (stamped at launch) ---
project cwd:   /home/you/work/site
project key:   site
identity:      planner@site
handoff dir:   ...
agent role:    reviewer
keep warm:     on; ...

<the seat's instructions>

--- THIS LAUNCH (new at each launch) ---
session id:    5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f
start posture: go
```

A line shows only when it has a value. Claude Code gets all of it as an appended system
prompt file (`<runs>/<request id>.prompt.md`). The session id and the start posture
close the file because they change from one launch of a seat to the next: everything
before them is the same each time, so Claude's prompt cache reuses it instead of writing
it again.

**A Codex seat's instructions.** Under turns' Codex host a Codex seat gets the identity
block and the launch lines in its start context, and its instructions as the thread's
developer instructions. The launcher writes the instructions to a run file
(`<runs>/<request id>.codex.md`, for its owner only) and names it on the host's line with
`--instructions-file`, so they no longer share the start context's room and are not cut
there. A launch with a comms name gives the file to comms' wrapper
(`moxi comms codex --instructions-file F`), which puts comms' own text first and the
seat's after it. The host gives the developer instructions when it starts, resumes or
forks a thread. This holds for every Codex seat under the host, with or without a comms
name. `presets check` no longer warns such a seat at 4,500 characters.

The instructions are read once, when the launch is composed: at a launch, a relaunch and
a resume. Edits to `instructions_file` take effect at the next launch, relaunch or
resume. When you type `/clear` in the window, Codex opens a fresh thread and the host
returns the saved seat instructions through the new thread's start hook. Codex can
show a preview of a long hook response and save its full text to a file.

With a comms whose Codex wrapper takes no instructions file, a launch with a comms name
is as it was: the start context carries the block, the launch lines and then the
instructions, the launch lines ahead since turns cuts a long answer from its end, and
`presets check` warns past 4,500 characters. A session launched before this version
keeps getting its instructions from the start context until it is launched again.
Without turns' host a Codex launch carries no instructions, as before, and says so.

When turns' Codex host starts, resumes or forks a thread with launch instructions,
it uses those instructions in place of `developer_instructions` from your Codex
config for that session. Launch instructions can come from a comms name, a seat's
instructions file or the fleet lead's text. The host leaves your config file as saved.
For instructions across projects, put your guidance in `AGENTS.md` in your Codex home.

In a live check, Codex 0.172.0 kept 7,432 characters of developer instructions
through a compaction.

Not established: the maximum length Codex takes as developer instructions. The
launcher checks no limit.

A launch with a stable prefix (`stable_prefix`, set on the queue's headless Claude runs)
keeps the system prompt file byte for byte the same for every launch of one preset, so
a fork reads its base's cached prefix: the block names no directory, comms name or
scope, and the lines new at each launch, the comms name among them, open the first turn
instead:

```text
--- LAUNCH IDENTITY (stamped at launch) ---
project key:   site
handoff dir:   ...

<the seat's instructions>
```

```text
Brief from launcher, launched by you
--- THIS LAUNCH (new at each launch) ---
project cwd:   /home/you/work/site
session id:    5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f
identity:      site-worker-2
forked from:   session 0d9e...; any THIS LAUNCH block, comms name, roster or ...
start posture: go
```

The `forked from:` line shows only on a fork. It disowns what the fork inherits that was
written for the session it forks: that session's id, always, and the comms name it ran
as when that name differs from the fork's own. An interactive launch with a stable
prefix loses its name at a `/clear`, as it loses its directory and session id.

**Policy directors.** comms' config names policy directors (`[policy] directors`) that
direct every comms session on the box, on top of the directors its launch names. A seat
or project preset opts its sessions out with `takes_policy_directors = false` (needs comms;
`--no-takes-policy-directors` for one launch, an unticked box in Home's `Options`), and the
launcher passes comms' wrapper `--no-policy-directors`. The seat keeps its own `director`
lines. `[defaults]` refuses the row by name (`per-seat`): one line there would opt every
seat out. A launch with an identity that opts out is refused (`not-yet`) when the
installed comms is older than policy directors; upgrade `moxi-comms`.

**Who may steer it.** `steered_by` (needs comms; `--steered-by` for one launch, Home's
`Who may steer it` under Comms) says whose messages may go into the agent's running turn:
`anyone`, `director` (its directors, or its lead where the launch declares none) or
`nobody`. The operator can always steer. Messages from senders outside the policy wait
until the turn ends. A selected seat or project preset overrides `[defaults]`. The typed
flag overrides both. When the row is unset, comms' own default applies. The launcher
passes comms' wrapper `--steered-by VALUE` after the director flags.
A running agent takes a change only at its next launch. A resume or a relaunch keeps
the value its launch recorded, and a fork starts with it unset. When the comms wrapper
lacks `--steered-by` (`STEERED_BY_WRAPPERS` in its API), an unset row composes as before.
`director` composes as before with one warning that anyone can steer the session
until moxi-comms is upgraded, and `anyone` or `nobody` is refused (`not-yet`) with nothing
started. A launch with no identity that chose it gets a warning, as `director` and `scope`
do.

**Always gets comms' tools.** `comms_tools` (`--comms-tools` or
`--no-comms-tools` for one launch, Home's `Always gets comms' tools` under Comms, after
`Who may steer it`) asks for comms' message tools even where the agent's shell can send.
Off, comms decides: it gives them only where the agent's shell can't send, or where it
can't tell. A seat or project preset overrides `[defaults]`, a seat's `false` over the
defaults' `true` too, and the typed flag overrides both. With the row on, the launcher
passes `--comms-tools` to a wrapper that supports it, after the director and steering
flags and before the harness's own. The launcher doesn't judge whether a shell
can send: comms does. A running agent takes a change only at its next launch. A resume,
a relaunch and a fork keep the value its launch recorded, also when `[defaults]` has
changed since; one of a launch recorded before the row was there takes what its preset or
`[defaults]` says now. An older comms without `COMMS_TOOLS_WRAPPERS` in its API uses its own
tool rules. When comms is unavailable for the launch, the launcher ignores the row and
warns once if set by a seat, project preset or typed flag. A tool in its own terminal
(comms' terminal wrapper, which isn't in that set) takes no comms
tools at all and sends from its shell: the row passes nothing there, with one warning
where the launch, its seat or its project preset set it, none where `[defaults]` did. A
launch with no identity that chose it gets a warning, as `steered_by` does.
`comms_tools = true` in `[defaults]` requests tools for named launches that support
them, when the comms daemon serves them.

**Who leads it.** The lead is the agent that counts as a launch's lead where it declares no
director, for steering only: nothing that reads a launch's directors (notices, relaunch
rights, keep-warm, the watch) reads it. It is found, never claimed: an agent's name comes
from comms' proof of the asking process's session (`caller_identity`) or from the queue,
never from a variable, a flag or an actor, and no launcher flag sets it. The launcher
finds it once for each launch or preview with a comms name, records it with the launch
(`lead` in its values) and passes it as one argument, `--lead=NAME`. With no declared
director and no lead, `--lead=` tells the wrapper to start without a lead. A launch that
names a director in its `director` row omits the lead argument. Comms' policy directors
alone leave the lead argument in place. When the launcher asks comms for proof, it waits
for the claim holder's answer or timeout. A failed lookup gives no lead and the launch
goes on.

| The launch | Its lead |
| --- | --- |
| a resume or a relaunch, by anyone (the session, a director, the watch, a repair, the page) | the lead its launch recorded; none where none is recorded |
| one that declares a director | none |
| a queued run | the name its job notifies (`--notify`, else the round step's lead, else `queue.notify_default`); none for the run's own name or a text that is no comms name |
| one from Home or from another machine | none |
| any other (typed in a shell or a slot, headless, a child, a fork) | the agent in whose session it was asked, as comms proves it; none from a person's terminal or where comms can't say |

`moxi launcher presets check` checks the whole file: types and values, rows whose module is
missing, project keys, that an instructions file can be read, and that an agent role a preset names is found in
the harness's agent folders.

**Launch defaults on the Settings page.** `[defaults]` shows on the Settings page as the
launcher's `Launch defaults` block, and at a terminal as `moxi config launcher show`'s
`defaults.<row>` keys; `moxi config set launcher defaults.<row> VALUE` and `moxi config
unset launcher defaults.<row>` change one key, as the page does. The block holds every row
a launch on this machine takes (a row or value whose module is missing or whose condition
fails here is left out), each under its catalog group, or `start` for a row with none
(`cwd`, `project`, `brief`, `brief_file`, `target`, `slot`). A change is checked by the row's own check alone: its type, the values
offered here, a refused, unknown or retired name or value. `recycle_at_limit = "relaunch"`
is written wherever slots run. The row's own description says which launches leave a
default out. Where slots don't run, `moxi config set` takes the value with a warning,
and no launch is refused for it. Keys launches refuse
or leave out (an owned row, `takes_policy_directors`, a typo, a retired row) sit first,
under `needs a fix`, and can only be cleared. A key set for a row this machine doesn't
offer is kept as it is and not shown; a hand edit clears it. The write changes one key
and keeps every other byte of the file, comments included: a new key goes straight after
the table's last own key, above any `[defaults.<x>]` sub-table. A change reaches launches
made after it; a relaunch or resume keeps what its session launched with. `moxi launcher presets check` warns, at `defaults`, of
what a launch with no preset and nothing typed meets from `[defaults]`.

**Which account a launch runs under.** Every launch resolves to one account of its
harness, or to `unlisted`, and records it on its launch row. The first of these that
names one decides: `--account ID` on the command; a preset's `account` key or its
`profile_dir` (the account whose home holds that folder, or `unlisted` when none does),
or a rotation entry's `usage_account`; then the core accounts list's default for the
harness. Accounts are the core list (`moxi config moxi` names its file): an id that
names no listed account is refused, and a preset whose `profile_dir` and `account`
name different accounts is refused once the list is configured. Before the list is
configured, ids keep resolving through usage as they did, a pair that disagrees keeps
its old resolution, and `moxi doctor` names each such pair and pin as a warning, so it
is seen before the list makes it a refusal. When no list is configured at all, the one
implicit account is the folder the launching process itself uses.

When a launch names no account, the list's default wins over a `CLAUDE_CONFIG_DIR`
the launch inherits from whoever started it. A person's own terminal running the
harness directly is not a launch and keeps its folder. When an inherited folder
names a different account than the one resolved, the launch's printed line names
both (`inherited <the harness's home variable> <folder> not used; account <id> from <source>`),
and the launch row records the inherited folder beside the account. `moxi doctor`
also warns when a launcher or queue service's own environment carries
`CLAUDE_CONFIG_DIR` (a systemd service's effective environment, or a launchd
plist's `EnvironmentVariables`; a Task Scheduler task carries no service
environment, so there is nothing to warn about there), since every launch it
starts would print that line.

**Picking the account on Home.** When the harness has more than one listed account,
the `Account` row in Home's `Options` (Config › Roots) is a picker of the accounts by
name. It shows the account the launch gets without it, by the same order: the preset's
pin, marked `from preset` (or `from [defaults]`), else the list's default, marked
`default`. A preset whose `profile_dir` no account holds shows that folder, marked
`unlisted, from preset`. Picking another account launches with `--account` and its id;
leaving the picker alone, or picking the launch's own account again, sends no account,
so the preset and the list decide as they do anywhere else. Where the page server
answers `GET /api/accounts` with a sign-in state, the picker shows it beside the
account; a signed-out account can still be picked. A harness with one account shows
the row as a plain field, as before.

A relaunch, repair or resume keeps its row's recorded account and its recorded
environment, whatever the list or the relaunching shell says now. Its recorded
account's environment is applied after `relaunch.pass_env` and
`relaunch.director_pass_env`, so a `CLAUDE_CONFIG_DIR` entry there does not
change the account; `moxi doctor` names such an entry as removable. The queue's
room check asks about the account the job will launch on, by the same order,
asking usage by a configured account's id and, with no configured row of the
harness, accountless or with the entry's own `usage_account` as before; an
`unlisted` launch is checked under the entry's limit rule over no readings, as
an account with no readings is.

**Writing a seat or project preset.** `moxi launcher presets set seat|project NAME
ROW=VALUE ... [--unset ROW ...]` writes the rows it is given to one preset, making it
at the file's end when the file lacks it, and removes the rows `--unset` names, as `moxi
config set` and `unset` do for `[defaults]`; `moxi launcher presets remove seat|project
NAME` takes one out whole. Each value is read as its row's type (`true`, `5`, a list as
one TOML list: `add_dir='["/a", "/b"]'`); an empty value is refused, since a row you
want gone is unset. With `--json` each prints its outcome (`made`, `changed`,
`unchanged` or `removed`), and `set` the rows set and unset, the values the preset now
holds and its warnings.

```console
$ moxi launcher presets set seat planner model=opus effort=high --unset brief_file
seat.planner: changed: set model, effort; unset brief_file
$ moxi launcher presets remove project docs
project.docs: removed
```

A preset holds only the rows set in it. A save writes the rows named and nothing from
`[defaults]` or the shipped values, which stay in the layers under the preset; a value
the same as those layers is written all the same, so it holds if `[defaults]` changes
later. Every other key of the preset is kept as the file has it, an inline `brief` or
`instructions` byte for byte. The new table is checked as `presets check` checks a preset
before anything is written: an error refuses the save, naming its row, and the file is
left as it was; warnings are printed with the saved preset. The write is one locked edit
of `presets.toml` (its lock is `presets.toml.lock`) that keeps every other byte: a
changed key keeps its place and trailing comment, a new key goes after the table's last
key, an unset key goes with its line, and a removed table's comments under its last key
stay above the next table's header. A preset written as dotted keys (`seat.NAME.model =
...` at the top, or `NAME.model = ...` under `[seat]`) is edited as those keys, a new
one written beside its first; renaming it, or unsetting its every row, is refused
`dotted-preset`, since that can't be done in its place: write it as a `[seat.NAME]` table
first.

The page server writes a preset the same way: `POST /api/preset` takes the preset's
`kind` and `name`, the rows set (`values`, spelled as a launch request spells them) and
the rows taken out (`cleared`), and the table as the caller read it from `/api/presets`
(`was`, with `was_rows` naming every row it held). A table that differs in the file now
is refused `preset-changed`, naming the rows that differ: reopen it to read it as it is
now, and save again. A save with no `was` makes a new preset, refused `preset-exists`
when the name is taken, starting from no rows or, with `start_from` (`seat.NAME` or
`project.NAME`), from another preset's own rows, its inline text among them; `old_name`
renames a preset in its place in the file, and the launch log keeps the old name on the
launches made before. The answer is the preset as `/api/presets` spells it, its inline
text never sent, with its warnings, or the refusal with every problem the check found.
`POST /api/preset-remove` takes one out, with `was` as a save sends it. Both are desk
only: the phone's gateway reaches neither.

### Writes in my name

Set `writing_skill` in an approved agent's preset, or pass `--writing-skill` when you
launch it. In the preset sheet, open **Instructions** and fill in **Writes in my name**.
Use the skill's name or its folder path. For example, a seat could set
`writing_skill = "write-as-anna"` and keep its main rules in `write-as-anna/SKILL.md`.
Leave the field empty to start without writing rules. The setting applies on this
computer only. Cloud sessions start without the rules or the stop.

The launcher adds the main page after the seat's standing instructions. It gives the
whole page up to 6,000 characters, subject to the available start space on hosted
Codex. If the page exceeds that space, the launcher names the file so the agent can
read it. A relaunch or fork keeps the setting and reads the current page.

A Markdown page can name where its rules apply with a `place:` line in its front matter.
For example, `applications.md` with `place: drafts` names the project's
`drafts/applications/` folder. When the project has a notes folder, the agent gets
the drafts path and the page names at startup. Each page that names drafts or a code-site
place has a folder of the same name under `drafts/`. Put new drafts in a page's folder.

The launcher stops writes to a page's drafts folder until the agent reads the page.
Code-site pages use `code commit`, `code pull-request`, `code comment`, or `code release`.
They cover `git commit` and commands in `gh` and `glab` that create or edit pull requests,
comments, reviews, or releases. Reviews use `code comment`. If two pages name the same
place, the agent reads both. Code-site rules also apply to projects without a drafts
folder.

Helpers and sessions that only inherit the setting must read the main page too.
Read marks belong to each agent and session. A resume keeps them. A clear or a fork
starts fresh. When Moxi hears of a compaction, it clears the main agent's read marks.

Launches and `moxi launcher preview` report invalid `place:` lines, existing drafts
folders without pages, and launches that can deliver the main page but have no stop.
The stop needs both turns and sessions.

The stop checks the destination and whether the agent opened the page. Chat text,
scripts, typing into another program, text handed off to another agent, and `gh api`
can pass without a check. The guard can't inspect words in a file, editor, or picture.
Changes to files already directly under `drafts/`, existing folders without pages,
and another project's drafts remain free. The guard takes the page from the folder
the agent chooses. Reads and writes submitted side by side may be checked out of
order. Read marks survive compactions Moxi misses.

### Tool limits

Two rows limit what a session may do, a child preset's included. `tool_limit` is `none`
(the default), `read-only`, or `listed`; with `listed`, `tool_limit_list` holds the list,
each entry one of:

- `read`: read a file's text;
- `search`: find files by name, or lines by their text;
- `edit`: write or change a file inside the session's starting folder;
- `command:<words>`: run a command that starts with these words, word for word.

`read-only` is the list `["read", "search"]`. Every list also allows the harness's
bookkeeping call (Claude Code's `TodoWrite`). A list is written once and means the same
calls on every harness: turns keeps the map from each entry to each harness's calls. A
shell command is allowed only when it is a plain pipeline (no redirection, substitution,
chaining or background) whose every command an entry allows: `read` allows `cat`, `head`,
`tail`, `wc` and `cut`, `search` allows `grep` and `ls`.

On Claude Code a limit composes `--permission-mode dontAsk` with `--allowedTools` naming
the tools the list allows, over whatever the launch's rows set, and stamps the list for
turns' tool-list guard, which refuses every call the list does not allow and fails
closed. They are permission flags, not the tool set, so a fork keeps its parent's tool
definitions and prompt cache. The launch records the rows as asked, so a fork or a replay
composes the limit again. On Pi a limit composes `--tools` from the names turns maps:
`read-only` gets `tool_search`, `read`, `grep`, `find` and `ls`; a command entry adds
`bash`; and only a list that names `codemode` admits it. `codemode` scripts can make
model and image calls that no guard sees, so naming it grants those calls too. A limit
needs turns. On Codex both forms are refused `not-yet` for now.

A launch is refused at check with nothing written for an entry outside the form
(`tool-list-entry`), an entry the map can't express on the launch's harness
(`tool-list-unmapped`, such as a command on a Claude Code with no Bash), a
`tool_limit_list` without `listed`, a `listed` with no list, and a limit typed beside a
row it composes (`--permission-mode` or `--allowed-tools` on Claude Code, `--tools` on
Pi). A child that owes a report always has `command:moxi turns report` added to its list,
so a Pi child's composed set keeps `bash` and a limit never stops it reporting.

### Usage commands

`usage_cli` says which `moxi usage` commands an agent the launcher starts may run: `off`
(none, the default), `own` (only those naming a session of its own launch, or of its
queued job's runs) or `all` (every one). It resolves as any row does: the default `off`, then `[defaults]`, then the
named preset, then a typed `--usage-cli`, so `usage_cli = "own"` in `[defaults]` sets it
for every launch. A fork keeps its parent's level. Like every launch setting it applies
at launch; a session already running keeps the level it started with.

The launch stamps the level, `off` included, under the name usage exports for it
(`MOXI_USAGE_CLI`), on every launch, resume, relaunch and queued run, and a launch made
inside a session takes its own preset's level, never its parent's. A run outside a
launch, such as your own terminal or an agent you opened by hand, carries no stamp and
is never limited. Nothing is stamped until the installed usage offers interface 16, the
one that names the stamp; with an older usage the row is kept and stamps nothing. The
launcher only stamps the level and refuses no usage command itself: reading the stamp
is left to usage.

The row is stamped on a plain harness's launch too (Grok, Muse in plain mode,
Antigravity), though such a launch otherwise composes as if no module it doesn't link
were installed: the stamp is read by `moxi usage`, which runs in that session's shell
wherever usage is installed, not by the harness. So the row needs no module.

The stamp is a guard on honest agents, not a security boundary: an agent can change its
own environment.

### Tracker access

`tracker_access` defaults to false. Set it to true in a seat or preset, or pass
`--tracker-access` for one launch. A fork made by hand starts with access off, and a
child fork can opt in through its child preset. The launcher stamps the launch when
Tracker is installed, and queued jobs get no Tracker stamp.

Codex tool shells receive the Moxi start mark, the launch request id, and the Tracker
stamp. If Codex uses an include-only shell environment policy, the launcher adds the
marks to the allowlist for that launch. It warns when it cannot read a policy layer.
If the process view is blocked and no marks reach the tool shell, Tracker can treat
that shell as hand-opened. This can happen in a session that showed the warning or
started before the launcher preserved the marks. Relaunch after fixing the policy
or updating the launcher. The switch guides honest agents. A launched agent runs
under your account and can open the Tracker store directly.

### Start texts left out

`start_text_off` names start texts an agent goes without. It is empty by default, so a
launch that doesn't set it starts as it always does. In New agent, and on a saved agent's
side sheet, switch a text off in **At its start** to leave it out. The presets file still
holds a list, and the command line still takes one name. The form saves the whole list
when it differs from your defaults, including an empty list when you switch everything
back on.

```toml
[seat.reviewer]
harness = "claude"
start_text_off = ["memory", "notes"]
```

    moxi launcher run --seat reviewer --start-text-off memory

It takes away words, never work: the module still does what it does at a start, and a
program on the start list still runs; only its text stays out. The others share its room.

- A name is written as turns' start list (`start.order`) writes it: a module, a file, or a
  program as `run:<path>`. An installed module that isn't on that list can be named too.
- The nearest list counts whole, as every list does. The launch above goes without
  memory's text only, so notes' text is back.
- An empty list, `start_text_off = []`, says that the launch leaves nothing out: a seat or
  project preset that holds it gets every start text its project doesn't leave out,
  whatever `[defaults]` names. It is the one row a preset may hold empty. The preset sheet keeps it as it is, and writes it when you empty
  the row where `[defaults]` gives it a list; emptying any other list clears the row.
- `launcher` is refused (`launcher-start-text`): its text says who the agent is and what it
  was started for, and nothing else does.
- A fork, a resume and a relaunch keep the list. A launch made inside a session never
  takes that session's list.
- A launch in a project also goes without the packages the project leaves out (projects'
  `packages.left_out_by_project`, which you change and an agent can't). The launch's own
  list only adds to it: nothing a launch or its preset says brings one back. Each launch,
  queued run, child, resume and relaunch reads the project's list as it is at that
  moment. `launcher` in a project's list is passed over, and the launch goes on. With a
  projects too old to say, or none, the project leaves nothing out; when projects' config
  can't be read, it leaves nothing out either, and the launch warns with the reason.
- An agent without comms' text isn't told that other agents' messages are information, not
  orders. Leave `machines` on for an agent that should know your machines and how to run
  a check on one.

The row needs no module and is stamped on every harness, under turns'
`START_TEXT_OFF_ENV` (interface 15), with the names the project leaves out. `moxi launcher
preview` says what is off, the project's names after its key, or that the launch runs the
tool by itself, so that no start text reaches it; and, in one line, a `launcher` its
project's list names:

    start text off: memory, notes
    start text off: notes; from project kestrel: machines
    start text off: nothing to take away here
    project kestrel leaves out launcher, which is passed over: its text tells the agent who it is and what it was started for

Its start count (A launch, above) shows each text the list names as `off`, with what the
agent misses, and leaves it out of the total. On the page, a text the project leaves out
has no switch, and its row says "left out by project" with the project's key.

What can't be left out never stops a launch; the launch and its preview warn instead: of a
turns too old to know the list (every start text stays), of a comms too old to leave its
own text out, when `comms` is named, and of a name that is neither on the start list nor
an installed module. The preview's line leaves out a text that stays for either of the
first two reasons.

### Run limits

A child preset may set `run_limit_s`, the most seconds one turn may run, and
`run_limit_calls`, the most tool calls one turn may make. Each defaults to 0, which means
no limit of that kind. The launcher stamps either nonzero limit for turns' run-limit
guard; after the bound, the guard refuses further calls and tells the child to finish.
Only calls admitted by every guard count toward `run_limit_calls`; refused calls do not.
With `run_limit_s` set to 0, these limits therefore do not bound a child that keeps making
refused calls. Each new turn starts both counts again. A reporting child may still run
its listed `moxi turns report` command after the bound. turns warns once a turn before
the bound (its `run_limit.warn_percent`), naming the launch's hand-off file when it has
one, else the report.

A run limit is enforced or refused, never silently absent. A nonzero limit is taken only
where the launch's tool calls reach turns' full endpoint and turns' run-limit guard judges
its harness: Claude Code attended, or headless (its endpoint is the full one). Every
other limited launch is refused `run-limit-unreachable`, saying why: turns not installed,
a harness turns doesn't reach or whose calls its guard doesn't judge (Codex, until
turns' guard covers it), a Codex launch the composer resolves to `exec` or `interactive`,
or a headless Claude Code launch while its endpoint runs guards only. The launch, its
`preview` and `presets check` refuse it, as do `queue add` (at the job's target,
headless when it names none) and `presets set rotation` and `presets check` for a
rotation entry whose preset sets a limit its harness and target can't hold.

### Child presets

A child preset is a saved setup for a session another session launches: what it starts
from, where it runs, what it is told, when it starts, how its report comes back and how
long it lives. It is a third kind of preset, a `[child.NAME]` table in the same
`presets.toml`:

```toml
[child.reviewer]
target = ["slot"]
trigger = "prompt-submit"
hold = "until-report"
delivery = "with-prompt"
lifetime = "until-report"
brief = "Read the agent's last answer and list any claim it did not check."

[child.reviewer.report]
to = "parent"

[seat.planner]
harness = "claude"

[seat.planner.child.reviewer]   # turns the child on for this seat
hold_cap_s = 60                 # a key here wins over the saved preset's
```

A name is the user's `[child.NAME]` first, else a child preset an installed module ships
in the `moxi.launcher.presets` entry point group (each entry names a TOML file in the
module's package holding `[child.NAME]` tables). A name two modules ship is refused for
both (`child-conflict`) until you save your own table of it; your table of a shipped
name replaces the shipped one whole. `from = "NAME"` starts a child preset from another,
one level deep, its own keys winning key by key, its `report` table's too.

A module can retire a child preset it shipped by leaving a `[child.NAME]` table that
holds only `retired = "TEXT"`. The marker is absent from the CLI and presets page. A
launch that turns the retired child on is refused as a whole (`retired-child`) with the
module's migration text; it is not launched without that child. A user preset whose
`from` names the marker is also refused, with an added remedy to copy the inherited keys
into its own table and remove `from`, and `presets check` reports it. Your own
`[child.NAME]` table still replaces the marker and works normally.

`moxi launcher presets set child NAME KEY=VALUE ...` writes a user child. Child keys,
catalog rows and dotted report keys use their declared types, so a list is one TOML list:

```console
$ moxi launcher presets set child myreviewer from=reviewer \
    report.to=parent report.tries=2
child.myreviewer: made
```

`moxi launcher presets list child` shows each name's origin, whether a user table shadows
a module's table, its base and attachment count. `moxi launcher presets remove child NAME`
removes only the user table. If that table shadows a module's child, removal reveals the
module's table again. A write or removal first checks the complete candidate file; a stale
edit, bad value, missing base or still-referenced removal changes no bytes.

A child is on for a launch when its name is in the launch's nested tables:
`[seat.S.child.NAME]` or `[project.P.child.NAME]` for every launch of that preset,
`[defaults.child.NAME]` for every launch, or `--child NAME` (repeatable) for one launch
with its saved settings. `--leave-out child.NAME` takes one out. The layers resolve as
rows do: the saved preset, then `[defaults.child.NAME]`, then the preset's nested table.
An empty nested table turns the child on as saved. A child that reports to its caller is
the exception: `[defaults.child.NAME]` turns it on for no launch and only changes the
keys `launch_child` launches it with. Installing a module that ships a child
preset turns nothing on. An attachment cannot set `from`; inheritance belongs to the
top-level definition. The page server's routes and the launcher API can save or detach
attachments under defaults, seats and project presets. Saving a seat or project may change its flat rows and
attachments in one locked edit.

A child on for a launch is checked with the launch, and a problem refuses the launch with
nothing written: an unknown name (`unknown-child`), a key no child takes or a value of
the wrong type or range (`child-key`), a row a fork copies from its parent set on a fork
(`child-fork-row`: a fork copies those rows so it reads the parent's prompt cache), a
module or condition the child needs and the machine lacks (`child-needs`: a report to
the parent needs comms and turns, a `target` list none of whose places can run here
(a slot where slots don't run, with no `headless` after it), a `brief_from`
its module, and the modules in its own `requires`), a report to a parent the launch
doesn't have (`child-no-parent`) or to a caller it doesn't have (`child-no-caller`), and
a value this version can't run yet (`not-yet`, such as `parent_refuse` on a parent harness
turns doesn't judge). Each refusal names the child and hints `--leave-out child.NAME`. A child the launch leaves off is never checked. The launch row
records each child on, with every key resolved, under `children` in its values.

`parent_refuse` lists calls the parent session is refused while the child is on, so the
parent asks the child instead: each entry is `command:<words>` (a shell command starting
with those words, wherever it sits in the call; executable paths, `.exe`, `uv run`,
`uvx`, `python -m`, `xargs` and intervening option words are normalized) or `tool:<name>`
(a harness tool of exactly that name), and an entry outside the form is refused
`child-key`. `eval` and arbitrary wrappers are best-effort. The launch that turns the
child on stamps the list on the parent's own session, and turns' tool-list guard refuses
a matching call there with a line naming the child and `moxi launcher child NAME
"<what>"`. The stamp is the parent's only: the child's launch, and any other child's,
never carries it, so a child given `parent_refuse = ["command:moxi memory search"]`
still runs `moxi memory search` itself. It needs turns (`child-needs`). The key is
enforced or refused, never stamped and left unjudged: on a parent harness turns'
tool-list guard does not judge, it is refused `not-yet`. That is every plain harness
(Grok Build, Muse Code, Antigravity, OpenCode), a harness whose launch runs without
turns, and one turns has no live tool-list column for (Codex), so today only a Claude
Code parent takes it.

A child's brief is `brief` (text), `brief_file` (read at launch), or `brief_from =
"<module>.<name>"`: a brief builder a module registers in the `moxi.launcher.briefs`
entry point group, as `<module>.<name> = "package.module:function"`. The builder is
called with the trigger's facts (the prompt's text, the parent's session id, harness and
folder, the child's name) and returns the brief's text, or None to launch no child this
time. It runs in a process that carries the firing session's environment (a caller's
own, for a child with no parent), so it can read what the launch set there. It may run for the child's `hold_cap_s` while the child holds the prompt, else 30
seconds; one that raises or runs past that launches nothing and is logged. A `brief_from`
naming no registered builder is refused at check. A session child is named
`<name>-<parent's session name>`.

`brief_add` is text a preset adds to the brief its one way gives, so a preset can keep a
module builder's brief and add lines of its own. It goes below that brief after a blank
line, ahead of the text that fired the child, and when the brief comes in two parts it
goes with the first. It is not a fourth way: one of the three still sets the brief, and a
`brief_add` with none of them is refused at check (`child-key`).

```toml
[child.helper]
brief_from = "memory.recall"
brief_add = "Quote each claim you check in the words it was made in."
```

A child with `trigger = "prompt-submit"` fires at each prompt of its parent that its
`trigger_prompts` admits: `own`, the prompts you type, or `own-and-deliveries`, those and
turns deliveries such as comms mail, less mail whose every sender is one of this launch's
children. Each firing gets an invocation id, which turns registers with the parent's
session and holds the prompt on as the child's `hold` says, and a detached `moxi launcher
fire` process ends an earlier child of the same name (waiting out a report already on its
way, at most turns' `report.flight_s`), builds the brief and launches the child. The
parent's prompt bound grows to cover the longest hold: an `until-report` child's
`hold_cap_s` plus turns' flight bound. What only the running session can tell (it has no
comms name for a report, or slots don't run here) launches nothing and adds one line,
`[child NAME not started: REASON]`, to the prompt, at the first such prompt and again when
the reason changes.

`refire` says what a prompt's firing does to an `until-report` child that still runs.
`replace` (the default) ends the earlier firing and launches the next one. `feed` fires
immediately when there is no running or queued firing; otherwise it queues the prompt,
then steers it into the running child's turn under its own heading. A prompt that waits
past the earlier child's end starts a new child; a reply never starts one. The child's
first turn says that later prompts, replies and asks may arrive this way. A prompt
you typed, steered in, ends with a line saying it is a new question to search for and
cover in the final report, and the feeder asks turns to start the child's `run_limit_s`
again from that moment. turns does so for a Claude Code or Pi child in a session of its
own that reports to its parent, and not for a Codex child, a child run headless on a
Claude host, or one whose parent session still runs an older turns; its README lists the
cases. Replies, asks and the deliveries `own-and-deliveries` admits get neither. With an
installed turns older than interface 8 the prompt is steered in without the line, the
limit runs on, and the feeder's log says so.
A child harness turns cannot steer is refused `not-yet`. `refire` has no effect with
`lifetime = "with-parent"`, whose later firings already become later turns;
`presets check` warns about that pairing.

Such a child (`refire = "feed"` with `lifetime = "until-report"`) starting a new launch
need not wait for a slow brief. Its builder is called with `later_ok` set in the facts
and may return a pair: the brief's first text, which the child starts on at once, and a
function of no arguments that builds the rest. The first text takes the child's
`brief_add` and the text that fired it. Once the parent has the launch, the
firing runs that function within the same bound as the builder and steers what it
returns into the child's open turn under "The rest of your brief:", waiting for the
child's first turn when it isn't up yet. A rest that fails, runs past the bound or gives
no text sends one line saying it found nothing, so the child never waits on it. The rest
goes only to the firing it was built for: once another firing or none is current, it is
dropped. A builder called without `later_ok` returns the whole brief, as always; a pair
there launches nothing.

An ask by name, `moxi launcher child NAME "<what>"`, never ends a running `until-report`
child, whatever `refire` says. With no child running and nothing queued it fires a new
one, and the command prints `child NAME fired: ID`. Otherwise it queues the ask, prints
`child NAME queued for its running fork`, and the ask is steered into the running
child's turn under `The main agent asks:`; it starts a new child only once that one has
ended. The ask and every firing the feed makes register with turns' `keep_open`, so the
parent's endpoint decides it: while it holds an invocation of the child that is `open`
or `in-flight`, it registers nothing and ends nothing, and the ask is queued for that
child even when the feed had lost track of it. A turns without `keep_open` registers as
it did before. Under `replace` each prompt's firing becomes the one asks go to, and asks
still queued when a prompt replaces the child go to the new one; an ask already steered
into the replaced child goes with it. A prompt under `replace` that can't write the
feed's state is logged and fires all the same.

A child under `replace` is told on its first turn that asks arrive this way, and one
under `feed` that prompts, replies and asks do, only when it can take a steer: a
`session`-route child on a harness turns can steer. A subagent-route child, or a child
harness turns cannot steer, gets no such line, since there an ask waits for the running
child to end and then starts a new one. A child that cannot take a steer and has no life
bound (`run_limit_s = 0`) holds an ask until it reports or its session ends.

`parent_replies` is `none` (the default), `feed`, or `feed-and-wait`. The latter two feed
the not-yet-fed part of the parent's visible reply from the person's own turn into an
open or queued child. The reply is dropped if the child ends first and never starts a
child. `feed-and-wait` also keeps a report from a prompt-fired child waiting for the
first reply, until the child's run limit; an ask-fired child does not wait. This key
needs `refire = "feed"`, which creates the queue: `presets check` warns when it is absent.
A parent harness from which turns can read no reply text is refused `not-yet`.

A report's `checklist` lists the items turns requires the child to mark before accepting
its final report. Each entry is a built-in item (`assumptions` or `claims`) or
`Heading: what to check`; preset checks refuse any other entry with turns' own rule,
and a preset that sets a checklist needs turns installed. A child with
`parent_replies = "feed"` or `"feed-and-wait"` defaults to
`["assumptions", "claims"]` when the checklist is not set; every other child defaults
to `[]`. Writing `checklist = []`
explicitly turns the check off, including when a preset inherits a reply feed.
`stream_findings = true` lets the child send unchecked findings before its final report.
With it, `group_by_topic = true` has the child name two or three topics first, tag each
finding with one of them and send one done line when a topic is finished; turns refuses
every step out of that order, and the parent reads each finding under its topic and
`Topic NAME is done` for a finished one. Without `stream_findings` it has no effect.
`at_limit` is `checked` by default; `as-is` makes turns ask for and accept the report as
it stands once the child's seconds run limit is reached.

`parent_instructions` is text added to the parent session's start context while the
child is on, and added again after the parent clears its context. It can tell the parent
when and how to use `moxi launcher child NAME "<what>"`; the launcher otherwise treats
the text as written. It reaches the parent whole: the launcher gives turns the
instructions of every child on for the launch, one after another, as kept text, which
turns takes off the start context's total before it shares the rest among the other
start entries, so a long instruction leaves those entries less room rather than being
cut. turns cuts kept text only when it passes the whole total. `presets check` and
`preview` warn, as `child-warning`, when one child's instructions pass the smallest start
total turns gives any harness, and when the instructions of the children one seat turns
on together pass its harness's start total (`start.limit_chars` included) or take more
than half of it; each warning names the characters over, or the room left. With a turns
too old to keep text whole, the instructions go to the start context as plain text, as
any other entry's, and `presets check` and `preview` say so in place of those figures.
`preview`'s start count shows them on the launcher's row, kept whole (`start_plan` in
`--json` holds turns' plan for them).

`parent_reminder` is text added to each prompt you type in the parent session while the
child is on, whatever the child's trigger and whether or not the prompt fires it. With
`parent_reminder_calls` set to N above 0 (the default is 0), it is also added after
every Nth tool call of the parent's main loop in a turn, any turn, the count starting
again with each turn; a subagent's calls are not counted. Two children with reminders
give both, in the order the launch lists them. A count with no text has no effect, and
`presets check` warns about it; a negative count is refused `child-key`. A launch with
no child that reminds on tool calls is not asked anything on them. The text is yours,
as written: what the parent should keep in mind, such as when to ask the child.

A fork child whose preset sets `parent_instructions` or `parent_reminder` reads, in its
copy of the parent's conversation, what the parent was told about it. Its first turn
ends with one line telling it that it is that child, so it does what the parent was
told to ask it for. `fork_notice` is that line, as written; left empty (the default),
the line is `You are NAME. Don't call NAME; do that work yourself.`, with the child's
name. A fork that sets `fork_notice` ends its first turn with it whether or not the
parent is told about it. A fresh child, and a later turn of a running child, get no
such line.

The launcher's own texts that name `moxi sessions read` (the relaunch handoff's line and
hints, below) leave the command out for a session its children refuse it, as turns'
`refused_command` answers; with a turns that has no such helper, nothing is refused.

A session child runs in the first place of its `target` list that can run here: `slot`
where slots run, `headless` on every system, so `["slot", "headless"]` is a slot you can
watch where slots run and headless elsewhere. A child starts as its `start` says: `fork`,
a fork of its parent's session into that place, named as above, whose first turn is the brief; or `fresh`, a launch of its own (its
row's kind reads `child`) on the harness its preset names or its parent's. Only a fresh
child takes a `context`: `none`, `prompt` (the prompt that fired it), or `recent-turns`
(its parent's last `context_turns` turns, each prompt and answer, then the firing
prompt), which goes ahead of its brief under `Context from the session that started
you:`. A fork takes neither `context` nor `context_turns`: setting either on a fork is
refused, `moxi launcher presets show child.NAME` marks both `# unused for a fork`, and
the presets page shows them off. With `route = "subagent"` the child runs as a subagent
in its parent's session through turns' fork request, named for the child, a fresh
subagent when it starts fresh; where the harness offers no fork request it is refused
at check. A subagent ends with its round, so it sets `lifetime = "until-report"`: a
subagent child left at `with-parent`, the default, is refused `not-yet`. An agent may fire one of its session's children itself with
`moxi launcher child NAME [TEXT]`, TEXT reaching its brief as the prompt. A child with
`trigger = "none"` starts only that way, so the session's start context names each one,
a line apiece, with the command that starts it. `moxi launcher child --wait [--wait-s
SECONDS]` waits until the newest firing of each child the session fired that way has
reported or ended, at most SECONDS (300 by default), and prints one line per child with
its state: `fired` (no launch yet), `running`, `reported` or `ended`. It waits only on
firings: an ask by name that was queued for a child already running reads `queued for its
running fork`, which the wait does not wait on and is no failure. It exits 1 when the
bound passed first.

A child preset with `status = "parent-tools"` puts a status line on its parent's tool
results: while the child's newest firing is open, each tool result of the parent's main
loop carries one line for the child and one for each of its own children fired since,
`<label> <tags>: <state>`. The label is `status_label` (a few plain words; the child's
name when unset). The tags are the words of `status_tags` (a list of single words) that
the head of the child's fire text holds as whole words, in the list's order; the head is
the text up to its first colon, and the text is read from below the heading of the
child's launch brief, so a child with no launch yet shows none. The state is `fired`,
`running`, `reported`, `ended` or `fired again` (a later firing of a child already fired
since, until it reports or ends). No text a model wrote reaches the line: only the
preset's words and the state words are printed. The lines stop once the child's report is
delivered or it has ended. A session none of whose children sets `status` is never
asked for these lines, and costs nothing per tool call. A part preset fired as `part 1, ruling sessions: <the part>`
with `status_label = "part 1"` and `status_tags = ["ruling", "design", "sessions"]`
reads `part 1 ruling sessions: running`.

Every fired child's first turn holds the text that fired it. A `brief` or `brief_file`
brief gets it below, after a blank line and the line `The text that fired you:`; a
`brief_from` builder's brief gets it there unless the builder quoted it word for word on
lines of its own (met inside a line, or with its spacing changed, it gets it a second
time; a `brief_add` that quotes it does not count); a fresh child whose `context` is
`prompt` or `recent-turns` already has it ahead of its brief and gets nothing more. An
empty text adds nothing. A child's `brief_add` goes between the brief and that line, and
stays when the text is left out.

A child preset may turn on children of its own, as a seat preset does:

```toml
[child.split]
start = "fork"
slot = [18, 19]                  # the first free of these slots

[child.split.child.part]         # on for each launch of split
```

They are resolved and checked with the launch that turns `split` on (`presets check`
checks them the same way), and recorded on
`split`'s own launch row, so inside `split`, `moxi launcher child part "<text>"` fires
`part` as a fork of `split`, reporting to it. A child fork one of its own children
reports to through comms takes a comms name of its own, its parent's with `-fork-` and a
tag, as a fork made by hand does. Two levels at most: a child of a child that names
children of its own is refused `child-key`. `slot` as a list of slot numbers takes the
first that is registered and free (launchable, or gone with no hold) when the child
fires, whether the session or a caller fires it, and the firing fails `launch-failed`
naming them when none is; a list is given
in the presets file, since the presets page takes `slot` as one value.

On Pi, a fork child names the absolute parent session file its ready event recorded and
waits for that file to hold a complete conversation before it starts `pi --fork`. This
also covers a fresh parent's first prompt: turns answers with a later hold, Pi writes the
prompt to its file, and the child starts inside that hold before the first model request.
The prompt event's request API stands in until the file has an assistant request. A fork
on `openai-responses` or `openai-codex-responses` is refused before its comms grant or
launch because it is known or likely to miss the parent's prompt cache. Anthropic's
`anthropic-messages` runs without a warning; another API runs with one line in the
parent saying its fork cache read has not been measured.

On the session route, a fork child runs from its parent's session and a fresh child runs
as a separate child launch. Neither takes the parent's children. A child that reports to its parent is first granted
its sender by comms (`<parent's local name>-<name>@<domain>`) for the new launch,
unclaimed at most the firing's launch bound, and turns' report duty
(`MOXI_TURNS_REPORT`, naming the firing's invocation and the grant) is stamped on it. A
grant comms refuses, or a launch that fails, ends the firing `launch-failed` with the
reason, and a grant already made is revoked. A fork made by hand (`moxi launcher fork`)
keeps the children its session's launch turned on; a child's fork takes the children its
own preset turns on, so it can fire one more level and receive that child's report.
Child presets
are refused on Codex. A subagent child's tool limit is enforced on the subagent by turns'
tool-list guard, keyed by the fork's agent id; a fresh subagent may set `model`, which its spawn runs on, and a subagent child is
refused when it sets another catalog row, which a subagent has no launch of its own
to set on.

`report_grace_s` defaults to 60. When a reporting child runs under a positive
`run_limit_s` — its own row, or, for a fork that sets none, the limit it inherits
from its parent — the launcher registers an invocation life bound of that run limit
plus the grace, counted from turns' `launched` word. A child that owes no report, or
has no seconds run limit, gets no such bound. `late_report = "wake"` keeps a report
or streamed finding hidden during the parent's turn and asks the parent to look once
that turn has ended.
The preset is refused `not-yet` when the parent harness cannot add hidden context to a
tool result. The other late-report values remain `at-once`, `next-prompt`, and `log`.
`late_report` applies only to a child with `delivery = "with-prompt"`. A
`while-running` child's report and findings reach the parent in plain view as
deliveries of their own, whatever `late_report` says, and `presets check` warns when
such a child sets `late_report`, or `stream_findings` with its report to the parent.
`lost_notice` (text, empty by default) is the line the parent is told when the child's
report does not arrive (it failed, or ended with nothing held, or its post never
landed); turns adds ` (END: REASON)` to it. Empty, the parent gets turns'
neutral line naming the child. The launcher passes it with every registration of the
child, at a prompt, an ask or the feed, as it passes `late_report`, and `presets check`
refuses a value that is not text.

These keys compose. A helper fork that reads and searches while the parent answers
fast, and does the parent's recall for it, is one preset:

```toml
[child.helper]
start = "fork"
target = ["slot", "headless"]
trigger = "prompt-submit"
trigger_prompts = "own"          # your own prompts fire it
hold = "none"                    # the parent answers at once
delivery = "with-prompt"         # its findings and report go where late_report says
lifetime = "until-report"        # it ends on its report
refire = "feed"                  # later prompts and asks reach the running fork
parent_replies = "feed-and-wait" # the parent's reply reaches it; its report waits for one
late_report = "wake"             # findings hidden mid-turn, one wake line after
parent_refuse = ["command:moxi memory search", "command:moxi sessions read"]
parent_instructions = """Answer at once from what you know. To recall anything from \
memory or past sessions, ask: moxi launcher child helper "<what>". Tell the person \
what its findings add. You may act on a topic once it is done."""
parent_reminder = "Recall is the helper's: ask it with moxi launcher child helper \"<what>\"."
parent_reminder_calls = 8         # and after every 8th tool call of a turn
brief = "Recall and connect what this session needs. Read and search only."
tool_limit = "listed"
tool_limit_list = ["read", "search", "command:moxi memory search",
                   "command:moxi sessions read"]
run_limit_s = 180
report_grace_s = 60

[child.helper.report]
to = "parent"
stream_findings = true           # findings reach the parent before the report
group_by_topic = true            # under two or three topics, each closed by a done line
at_limit = "as-is"               # at 180 s it is asked for its report and that stands
checklist = ["assumptions", "claims"]

[seat.planner.child.helper]      # on for every launch of the planner seat
```

Each prompt you type fires the fork at once, unheld, while the parent answers. A prompt
or a `moxi launcher child helper "<what>"` ask that comes while it runs is steered into
its turn; one that comes once it is ending, or after it has ended, starts the next fork.
The parent's visible reply is fed in as it appears, and the fork's final report waits
for the first one. The parent's own memory search and sessions read are refused while
the child is on, so it asks the fork, and each prompt you type and every 8th tool call of
a turn remind it so. Code and file search stay its own, and the fork
runs both recall commands itself: its first turn says that what the parent was told
about the helper is about the fork. The fork names its two or three topics first, sends
each finding under one with `moxi turns report --finding "<text>" --topic "<name>"` and
closes a topic with `--topic "<name>" --done`. Each finding reaches the parent hidden
during its turn, or wakes it with one line after the turn, headed by its topic; once a
topic is done the parent may act on it. The fork's report is refused until it marks every assumption in the parent's
reply and every claim in your prompt, unless its 180 seconds pass: then it is asked for
its report, which is taken as it stands, and a fork that sends nothing within the 60
seconds of grace is ended. A `brief_from` builder can stand in for `brief`. Change a key
to change one part; `moxi launcher presets check` checks the whole.

An `until-report` child ends when its first turn ends, when its invocation ends, and
when its parent's session ends; every child ends with its parent. When the first turn
of a child that reports to its parent ends while turns still has its report on the way
(the turn event's `report_held`: a report held while its check runs, or accepted and
still posting), its end waits first: the detached `end-child` asks the parent's endpoint
for the child's invocation every half second and ends the child once it reads ended or
unknown, or once the child's `report_grace_s` has passed since the turn's end. So a
report its turn ended on still reaches the parent, and the child never outlives that
grace. With nothing held it ends at once. A caller's child with no parent ends with its
first turn under `until-report` too. A caller's child never waits: no parent's endpoint
holds its invocation, so it ends at once, and a report it still holds is kept by its own
endpoint as `unchecked`, or `passed` if its check passed first. A `with-parent` child (the
default lifetime) lives until its parent's session ends: a later firing finds it running
and hands it the brief through turns as its next turn. A child that reports to its
parent gets it carrying the new invocation, so its report duty moves to that invocation
when the turn starts and the earlier one runs to its own end; a fork child that reports
to no one owes no report and takes the brief under the same launcher header as its first
turn. A child whose endpoint can't be reached is ended and launched anew,
and a hand-in turns refuses ends the firing `launch-failed`. A caller's child with no
parent can't live with one and is refused `child-no-parent`. Each end runs `moxi
launcher end-child`: the child's granted sender is revoked, then the session exits
without waiting for an active turn to end, and a child already ended is left as it is. A
session that holds its exit because its turn still runs gets `child.end_grace_s`
seconds: the exit is asked again within them, and once they are over the child's
recorded process tree is ended with the core's `moxi.proc.end_tree`. A headless child
has no terminal to exit: one that claimed its turns endpoint gets the same grace to end
on its own before its process tree is ended, and one that never claimed it is ended
through its process tree at once. A newer firing of the same
child waits for that end before it launches, and tells the parent `launch-failed` if
the earlier child still runs. A child whose parent's endpoint crashed is ended the same
way: crash discovery starts a detached `end-child` for each, and `moxi launcher doctor`
names the `end-child` to run. A child's launch row records `child_of` (its parent's
session id), `child` and `lifetime`; a caller's child with no parent records no
`child_of`. Park leaves any child's slot alone, restore drops its entry, and crash
discovery settles its slot, since nothing brings a child back.

`moxi launcher presets` lists the child presets beside the seats and projects, each with
where it came from (`user`, or the shipping module); `moxi launcher presets list child`
shows the child catalogue alone; `moxi launcher presets show
child.NAME` prints one resolved, every key at its value, so you can copy a shipped one,
with each key its start leaves unused marked (`--json` lists them under `unused`);
`moxi launcher presets check` checks a definition against each harness where defaults or
a preset attaches it, and uses the defaults harness for an unattached definition. It also
checks definitions reached through `from` and the resolved children each preset and
`[defaults]` turn on.

**A seat's name typed by an agent.** A launch an agent makes itself that types a seat's
comms name (`--identity planner`, where seat `planner` sets `identity = "planner"` in the
scope its launches bind), without going through that seat, is refused with exit 3 and
nothing written:

    planner is the name of seat planner
    launch it with: moxi launcher run --seat planner, or pick another name

A process is an agent's when the core's agent test names a harness above it, or when it
carries the queue's stamp on a command job's run. A person's launch is never refused for
its name, whatever the name; nor is anyone's launch through `--seat`, a name a preset or
`[defaults]` gives or a project preset draws, a launch asked on Home, or a launch the
launcher makes (a relaunch, restore, resume or fork, a child, a queue run).

**Launch settings for a project lead.** When you add a project in a terminal or change
its lead, Projects can offer to set up the lead's context warning and self-restart.
Your answers go in the lead's seat. The offer skips settings the seat already holds.
Turning on self-restart runs the lead in a slot, so the question appears only where
that launch can use a slot and restart. Without a terminal, the add prints a command
you can run later.

To use the settings on the lead's next start, pick its project on Home or press
`Start a session` on the project's page: the box then starts the lead from its seat,
named on `Seat preset`. Its name under Agents and `moxi launcher run --seat NAME` start
it from the seat too. If you type the lead with `--identity`, the launcher
starts it as typed and points you to `--seat`. A running session and its relaunch
keep the settings it started with.

**Project preset agent names.** With comms installed, a fresh launch of a project preset
that sets no `identity` (and types no `--identity`) fills the next free comms name from
the project's sequence: first the project's own key when its kind is `agent`, else its
`lead`, else `<project key>-lead`; next its associated agents in projects' order, or
`<stem>-helper` when it lists none; then `<stem>-worker-1`, `<stem>-worker-2` and on,
where `<stem>` cuts a trailing `-lead`. A project preset with no project (a folder, a
scratch preset, or projects absent) uses its own name as the stem. The names follow the
preset, not the place one launch of it runs in: a folder picked for a launch leaves them
as they are. A project preset that sets `identity` launches under that one name with no
sequence, and `moxi launcher presets check` warns that it turns the sequence off. Without comms there is no sequence: the
session-name template names the session as usual. A launch gets a name only where its
own target takes one: on `--target acp` every harness does, since comms' ACP wrapper binds
it, and elsewhere the harness's own (Claude, Codex, OpenCode). So an Antigravity, Grok,
Muse or Copilot preset's launch on `acp` gets the next free name, and one in a terminal,
a slot or headless gets none. A preset that sets no target has a sequence when some
target of its harness takes a name; `presets show` then marks its names `(on acp only)`
where only `acp` does, and the launch page's button names none for a launch on a target
whose rows leave the identity out.

A name is free when comms' identity check lets a launch bind it in the launch's scope:
the scope typed for the launch, else the preset's, else `[defaults]`'s, else the global
scope (`GET /api/agent-names` and `presets show` read the preset's, else `[defaults]`'s).
One held by a live session is `running`, and one comms refuses otherwise (reserved,
retired or refused) is `taken`. A name a live launch of this launcher holds is `running` too,
even while comms calls it free: a launch made a moment ago holds its name before its
wrapper binds it, so two launches made one after the other (two jobs in one queue tick)
take two names. When comms does not answer, the next name is the first no running
launch of this launcher holds, marked `checked: false`, and the bind's own check has the
last word. When the launch mode can't run with a comms name on this install (Codex without
comms' Codex wrapper or turns' host; headless for a harness comms' headless wrapper doesn't
take), no name is filled and the preview carries a warning saying why. The name is
resolved at preview (`POST /api/preview` returns `identity`, the bare name the ticket
signs, its `scope`, null for the global scope, and `identity_filled`, and
appends `--identity <name>` to a copied terminal command), signed by the launch ticket in
`values` and `filled`, and checked again at bind: a name taken since the preview is
refused with comms' words and the hint `preview again for the next free name`, and no
other name is substituted. A relaunch, recycle or resume keeps the name its row bound.
`moxi launcher presets show` prints a project preset's names, and `GET /api/agent-names`
returns every project preset's sequence through one free name past `next` (`running`,
`taken`, `next`, `then`, with each entry's source `lead`, `associated` or `pattern`) and
each seat preset's held state (`running`, `taken`, `free`), reading comms once per call
for at most 2 seconds. Asked with `project=KEY`, `name=NAME` or both, it answers instead
`asked`: the names of a project preset not saved yet that names that project (or, naming
none, is called that name), or of the saved preset `NAME` naming that project in place
of its own. They run through the first name and every associated agent, the pattern's
first name after them, and on through `then`; a free name past `then` reads `free`.
`asked.project` is the key of the project the names come from, null when the
preset names none or projects doesn't know it; `projects` and `seats` are then empty.

## The launch log

Every launch writes one row to a SQLite file in the launcher's state directory before the
session starts: who launched what, where, with which argv and stamped environment, and how
far it got (`spawning`, `started`, `ready`, `sending`, `first-sent`, or `failed` with a
reason). A launch refused before its row is written writes nothing. Each session the
launcher starts carries `MOXI_LAUNCHER_REQUEST`, its launch's request id, and a Claude
launch's session id is set at launch, so the session can always be found from its row.
A launch made from inside a session drops that session's stamps from the environment it
passes on: every `CLAUDE*` variable except your own Claude Code configuration and
sign-in (`CLAUDE_CONFIG_DIR`, the provider switches such as `CLAUDE_CODE_USE_BEDROCK`,
`CLAUDE_CODE_OAUTH_TOKEN` and the others in the core's keep-list, `CLAUDE_KEEP` in
`moxi.modules`, whose `scrub_claude` the launcher calls), `AI_AGENT`, and each module's own
session stamps. A scratch launch works in `/tmp/scratch-<uid>/<session
name>`: a folder named by its session name, under a parent of your own, by your numeric
uid, made 0700 if missing, which only you may use. `TMPDIR` is not read. The folder's
name is the session name folded to lowercase letters, digits and single dashes, at most
63 characters (`Foo_Bar` works in `foo-bar`, `My spike` in `my-spike`, `..` in
`launch`), so the folder stays in the parent; the session keeps its own name. A launch
under a name that folds to a folder already there works in it again. A parent that is a
link, not a folder, another user's or open to others is refused (`scratch-root`). On
Windows the parent is `scratch-<user name>` in your own temporary folder. It keeps no notes: a `notes_dir` typed or set by its preset is refused (`scratch-notes`), one from
`[defaults]` is left out, and with notes installed a preview or launch whose scratch
folder notes would keep notes for is refused too. With no notes folder it has no handoff
folder either (see "Handoffs").

With notes installed, `--inbox SLUG` starts the launch in a new one-off: notes' inbox
folder for that slug, which notes makes at launch, after the launch's row is written, so
a refused launch leaves none; a folder of that slug already there is used as it is. The
launch names no project. A slug notes' rule refuses (a lower-case letter or digit, then up
to 62 more lower-case letters, digits and `-`) is refused at preview in notes' own words
(`bad-value`), and a notes that is installed but can't be read refuses the launch
(`notes-unreadable`). The row records the folder as the launch's directory, so a relaunch,
recycle or resume starts there and makes no new folder, and `Run again` names the folder.
Without notes the row is not offered.

Another module can ask the launch log how a session was launched. The launcher offers
interface 1, `moxi.modules.load("launcher", interface=1).api`, whose
`launch_kind(session_id)` answers one of five kinds, the first that holds:

| Kind | When |
|---|---|
| `fork` | the launch is a fork (`moxi launcher fork`), or a resume of one: its row records `fork_of`, the session id it copies |
| `scratch` | the launch works in a scratch folder, whatever its preset |
| `seat` | the launch names a seat preset |
| `project` | the launch names a project, by a project preset or a project key |
| `one-off` | any other launch |

It answers None for a session the launcher didn't start: one started by hand or by a
script, or from inside a launched session. It also answers None for a launch whose session
id it never learned, which is a Codex launch without turns or in `exec` mode. The launcher
learns some ids after the session starts (a Codex launch's, the new one after a `/clear`),
so an id that answers None may answer a kind later. `launch_kinds(session_ids)` answers
many ids in one read. Neither writes to the log, except to bring an older one's
schema up to date; a log held past the wait (1 second)
raises `Busy`, and the caller asks again.

Interface 2 adds what is running now: `running()` gives each launch that recorded a
process and whose process runs, newest first, at most `limit` (200), as a `Running` of
plain values: `request_id`, `harness`, `session_id` (the id the launch was last known by,
None when it never learned one), `target`, `slot`, `project_key`, `cwd`, `name` (the
launch's name, else its comms name, else its folder and start time), `identity`,
`created_at`, `live`, and `model` and `effort` (the values its row records, None where
the launch set none). With `live_only=False` it keeps the launches whose process has
ended, with `live` false. It reads the launch log and the process table and nothing else:
it asks no other module, starts no process, and writes nothing but an older log's schema
update. It reads a few columns of each launch that may run, the system's pids once, and
looks at a process only for a pid listed there; only the rows of the launches it gives are
read whole, so a log of many ended launches costs little more than what runs. With no
launch log it gives none; a log held past `timeout_s` (1 second) raises
`Busy`.

Interface 3 adds two acts and a read.
`fork(session_id, target="terminal", slot=None, stamps=None)` forks a session as `moxi
launcher fork` does (below) and returns the launch's `LaunchResult`, whose `session_id`
is the fork's. `stamps` are variables set on the
fork's environment after the scrub. Each must be one a present module lists in its
`SESSION_ENV`, and its own prefix (`MOXI_<MODULE>_`) says which module that is; the
launcher's and turns' are refused, since the launch stamps those itself, and so is
`MOXI_COMMS_OPERATOR`, the operator's own stamp, which no session may hold. A stamp that
fails is refused, `bad-value`, before anything is written.
`exit_session(session_id, dry_run=False)` exits a quiet launched session as `moxi
launcher exit-session` does and returns its verdict; a refusal is raised. It also adds
one read, `slots_here()`: whether slots run here, as the launcher reads it for a slot
launch (slots installed, and its `supported()` says so: on tmux on Linux, macOS and WSL2,
and on a recorded WezTerm on native Windows).

Interface 4 is for a caller that runs its own agents. A `LaunchRequest` takes `stamps`,
under the same rule as a fork's; the launch's values keep them. Two reads that start
nothing come with it: `child_env(request, composition)`, the whole environment the
launch's harness would get, and `settable_rows(harness)`, every row a request may type or
leave out, from the shipped catalogs.

Interface 5 adds headless conversation reuse. `LaunchRequest.reuse` takes
`Reuse(session_id, "fork")` or `Reuse(session_id, "resume")` for Claude Code. The
launcher resolves the request as a fresh launch, then takes only the named conversation.
`reuse_mismatch(request, parent_request_id)` lists the non-job rows that differ from the
parent; `launch`, `check`, and `preview` refuse reuse before writing a row when that list
is not empty. A comms name drawn from a preset's name sequence compares as that
sequence, which the row records when the name is drawn: two launches that drew from one
sequence match whatever free names they got, a drawn name never matches a fixed one, and
a row recorded before sequences were compares by name. A reused request must also set
`stable_prefix = true`, and its parent row must record the same value. `launch_env(row)` reconstructs the environment recorded by a
launch, and `session_roots(row)` gives that Claude launch's transcript root. Interface 5
also lets `fork` launch headless with a brief or brief file, hand-off destination, usage
warning, and wall-clock bound.

Interface 5 also launches a child for a caller with no session of its own, such as
memory's recall tool answering a chat. `launch_child(name, parent=None, text=None,
cwd=None)` launches the child preset `name` (with `[defaults.child.NAME]` over it), with
`parent` the session it is a child of, if any, and `text` its context: a fresh child
whose `context` is `prompt` gets `text` ahead of its brief, and a brief builder is called
with it. It mints the child's invocation and stamps turns' report duty with the target
`caller`, so the child's own endpoint keeps the end of its checked report; a headless
child is bounded by its `hold_cap_s`. It returns the `LaunchResult` with `invocation`
set; a declined brief, a refused launch or a failed one is the result at once, with
`end` `declined` or `launch-failed`. It raises the child's refusal with nothing launched:
`child-no-parent` for a fork or a child that reports to a parent with no `parent`, and
`child-key` for a child that reports to a parent or runs as a subagent. A child whose
`report.to` is `caller` runs only this way: on in a preset's nested tables or with
`--child` it is refused `child-no-caller`, and its `[defaults.child.NAME]` turns it on
for no launch, so that table is where a user changes its keys. `wait_report(request_id, timeout_s=...)` reads
that child's report through turns (`turns.kept_report`): a `Report` whose `outcome` is
`passed` with its `text`, `unchecked` with its `text` headed by turns' line saying the
report's check was not settled (its session or turn ended first, or its check refused it
or had not finished), `nothing-found`, `failed`, `child-gone` (the launch ended with no
kept end) or `pending` (still running at the timeout). A kept end read is acked, so
it is read once. A launch `launch_child` didn't make is refused `not-a-caller-child`.

Interface 5 also answers whether a session still runs: `alive(session_id)` is True or
False for the launch that holds the id (the newest that resumed it), read from the launch
log and the process table as `running()` reads them, and None when no launch holds the
id or there is no launch log. It asks no other module and writes nothing but an older
log's schema update; a log held past `timeout_s` (1 second) raises `Busy`.

Interface 6 says where each fork began, for a caller that wants a fork's own turns without
the ones it copied (memory's export). `fork_points(session_ids)` reads the launch log once
and gives each id whose launch is a fork a `ForkPoint`: `parent`, the session id it copied,
and `created_at`, when the launcher wrote the fork's first launch row (UTC ISO 8601 text,
as the log stores it). A resume of a fork follows `resume_of` back to the launch that made
the fork, so a resumed fork keeps its first time; a fork of a fork has its own. An id whose
launch is no fork, one no launch holds, and a resume whose first launch the log no longer
holds answer None, as does every id with no launch log. It writes nothing but an older
log's schema update; a log held past `timeout_s` (1 second) raises `Busy`.

Interface 7 gives another module the queue jobs that may still hold work.
`stage_jobs(ended_since)` returns each open job and each job that ended after the given
ISO 8601 time, in added order. `ended_since` takes either `Z` or a numeric UTC offset,
and fractional seconds are optional. A time without an offset is refused. Every item is
an ordinary dictionary with `job_id`,
`state`, `work_dir`, `round`, `stage`, `step`, `ended_at` and `level`. `round`, `stage` and `step`
are None when the job records no round step. `ended_at` is None for an open job. `level`
is the name of the urgency level the queue's walk takes the job at (see "Urgency
levels"): its build's, the plain level's for a build with none, or a job's own
`--level`; None for an ended job, a job with no build and no level of its own, and where
the levels can't be read or rounds offers none. The levels are read once the launch log
is closed, one call per round, and a failure to read them fails nothing; a reader
checks whether the key is there. Open
means every state other than `done`, `failed` and `removed`, including `waiting`, `held`,
`launching`, `running` and `continuing`. From interface 16 each item also holds `reason`,
the job's reason or None, and `requeues`, how many times the queue re-queued it for a
cause that counts. From interface 17 it holds `requeued`, True
while the job waits because the queue re-queued it for any cause, a quota card included,
and `requeue_at`, the earliest time such a job may run again: None for any other job,
for a quota card's re-queue, which sets no time, and once `queue release` let it go.
Both go once the job launches or ends.
From interface 19 it holds `run_ids`, the request ids of the job's agent runs, oldest
first, the ids usage keeps their records by: each run that began an agent session, or may
have, also one usage holds no record of. A run that ended at its launch before its harness
started (a refusal, a fault at usage's begin, a harness that could not be started) began no
session and is left out, and a command job starts none and has none. It also holds
`brief_round` and `brief_stage`, the round and stage of rounds' fixed line in the brief of
a job with no round step: a job tied to its build by that line alone has None for
`round`, `stage` and `step` and its build there. Both are None for a job with a round step
or no such line.

The read opens an existing launch log read-only and does not migrate it. With no launch
log, or one from before the queue existed, it returns an empty tuple and creates no file
or folder. A log held past `timeout_s` (1 second) raises `Busy`, and a log written by a
newer launcher raises `moxi.store.StoreTooNew`.

Interface 9 says which sessions are the caller's own. `own_sessions(env=None)` reads the
launch's request stamp (`MOXI_LAUNCHER_REQUEST`) from `env`, this process's environment by
default, and returns a frozenset of every session id the launch log holds for that
launch: the id minted at launch, a resume's id, and each id learned later (after a
`/clear`, or a host's). When the launch is a run of a queued job, it adds every id of
every run of that job. It is empty when the stamp is absent or blank, there is no launch
log, or no launch holds the request id. It reads the launch log and nothing else, and
writes nothing but an older log's schema update; a log held past `timeout_s` (1 second)
raises `Busy`, and a log written by a newer launcher raises `moxi.store.StoreTooNew`.

Interface 10 adds `seat_name(name, scope=None, request_id=None)`: whether a comms name is
a seat's, and which name the launch with that request id took. It answers None when no
seat preset takes the name, else a `SeatName` with `seats`, the seat presets that take
it, sorted; `launched_as`, `same` when the launch log's row for the id took this name,
`other` when it took another or none, `unlaunched` when no id was given and `unknown`
when the log has no such id or there is no log; and `launched_name`, the name that row
took. A name may come qualified (`planner@team`); names are compared with their scopes,
the global scope bare. The presets are read first, so a name no seat takes opens no log.
It raises `Busy` (a log held past `timeout_s`, 1 second), `moxi.store.StoreTooNew` and
`moxi.config.ConfigError` (the presets file) when it can't read, and writes nothing but
an older log's schema update.

### A launch's scratch folder

Every launch gets a scratch folder of its own, made the last step before its harness
starts, after every check that can refuse the launch and after its row is written. The
session finds its absolute path in `MOXI_LAUNCHER_SCRATCH`. A launch's folder is
`<launcher cache dir>/scratch/launch-<request id>`; a queued job's is
`<launcher cache dir>/scratch/job-<seq>-<created_at digits>`, shared by every run of the
job, agent or command. Each holds a `.moxi-scratch` marker naming its owner, the folder,
this machine and when it was made, and is made 0700 under a root made 0700. A refused
launch makes none; a launch whose start fails after the folder was made keeps it, for the
sweep. This is not the `--scratch` working folder above: that is where a launch works,
this is a place beside it for what the session makes and needs no longer.

What belongs there: probes, logs, test output, downloads, a one-time rebuild, anything
the session throws away. What never does: a worktree, tools or scripts you run again, state
a later run carries on, a handoff, the launch's run files or logs, evidence another note
cites, a database, or a link to any of them. `TMPDIR`, `TEMP` and `TMP` are left as they
are.

The folder goes once its owner has ended and both its keep and quiet time have passed:
`scratch.keep_days` after the end (`scratch.done_keep_days` for a `done` queue job), and
nothing written under it for `scratch.quiet_hours`, with no process of yours using it, by
the `scratch` timer while `scratch.enabled` is on. A process the session left running
carries the variable and keeps the folder while it uses it. `moxi launcher scratch list`
shows every folder, its owner and what keeps it; `moxi launcher scratch remove` sweeps now
under the same checks, and `--owner-gone` also removes folders whose owner row is gone. A folder is
made under a name of its own, `making-<name>-<8 hex>`, holding its marker, and then takes
its name in one rename that never replaces anything, so a folder under a launch's or
job's name always has its marker; one a crash left half made, holding nothing but its
marker, is listed `unfinished` and removed `scratch.keep_days` after its last change.

Two refusals end the launch `failed` with exit 3, its row saying why: `no-scratch` when
the root or the folder can't be made or its marker can't be written (the folder just made
is removed, nothing else), and `scratch-taken` when something is already at the place
that is not this job's own folder: any entry, for a launch; for a queue job, a link, a
file, or a folder whose marker can't be read or names another job or host. What is there
is left as it is.

Where a harness offers `add_dir` the launch adds the folder after the launch's own:
Claude Code, Codex and Antigravity (after its reach folders). A Codex launch also sets
`shell_environment_policy.set.MOXI_LAUNCHER_SCRATCH`, since Codex may filter the
variable out of its shell; a policy with an `include_only` list or an include filter
still keeps it out. The launch reads the settings Codex reads for it: your `config.toml`,
the profile it names (`<CODEX_HOME>/<name>.config.toml`), then each `.codex/config.toml`
from the project's root down to its folder where those settings trust that folder (for a
trust the launch passes itself, Codex reads no project file, and a launch on a memory
snapshot reads none, since Codex starts in the clone), the nearer winning; and
its own items. It warns of such a policy, and `moxi doctor` shows one in
your `config.toml` or a profile as `scratch.codex-policy`; a file of these it can't read
is said too. A Codex `host` launch's `sandbox_workspace_write.writable_roots` replaces
your list, so the launch gives the roots those settings give (or the launch's own
`add_dir`) and then the folder; when one of them can't be read it leaves the folder out
and warns. A read-only sandbox gets
no folder added, and the variable still. Harnesses without `add_dir`, and ACP sessions,
get the variable alone. A launch on another machine through `--machine` makes no folder
here and sends no path: the launcher there makes the folder on that machine.

## Handoffs

A handoff is a short file a session writes for the next session of its seat. Its key is
the session's comms name without its scope, else the seat's name, else the project key; it
is filed as `<YYYY-MM-DD>-<key>.md` (then `-2`, `-3`) in the handoff folder. With notes
installed, that is notes' `handoffs/` folder for the session's directory (or its
`notes_dir`), and a session notes gives no notes directory has no handoff folder: it is
pointed to no handoff, its start names no folder, `moxi launcher handoff dir` refuses
(`no-notes-dir`), and it can't relaunch itself. Without notes, the folder is the
launcher's own. With turns,
a seat's start, resume or `/clear` (not a compaction) is pointed to its newest waiting
handoff:

    Handoff waiting: <path> (<date>). Read it before other work, then run: moxi launcher handoff take <path>

A session with no waiting handoff of its own gets no pointer. Showing a handoff picks
nothing, so the pointer comes back at every start of the seat
until the handoff is taken, given to a launch, or a newer handoff of the key is. A handoff
given to a launch that ended `failed` still waits. A handoff an older launcher marked as
shown stays picked. To place the launcher's `moxi-handoff` skill for Claude Code and
Codex, run `moxi install launcher --skills`.

**The line about the session.** A handoff can hold one line that says what its session was
about, best right under the title:

    About this session: Moved the checkout form to the new layout; tests pass, copy is still open.

With turns and sessions (interface 22) installed, the launcher reads that line when the
turn that wrote the handoff ends, and sessions keeps it as the description of the session
that wrote it: on one line, credentials redacted where secrets is installed, and cut at 120
characters. The shipped skill asks for it, and nothing else does: a handoff without the
line changes nothing, and no session is told of a missing line, a fault, or a sessions
that is absent or older. The words count in any case and after heading, list, quote or
bold marks, within the first 64 KiB of the file; the first such line outside a fenced code
block is the one read.

- It is read from the newest handoff of the seat whose turn ends, and only when that file
  was last written after the session started, was resumed or was cleared, and hasn't been
  given to a launch or taken. So a waiting handoff an earlier session left gives the next
  one nothing, and neither does a late edit of a taken one.
- Sessions that run at the same time under one seat's name share the line of a handoff any
  of them writes. That is two sessions of one seat, one seat name in two projects when notes
  isn't installed (all their handoffs go in one folder), or a session started from inside a
  seat you started by hand, which carries that seat's comms name.
- A line you change replaces the kept one when the turn ends. Taking the line out of the
  file, or leaving it blank, keeps the one there was.
- A headless launch, a fork, a session started from inside a launched one, and a launch
  with neither a comms name nor a seat give no line. A session the launcher didn't start
  gives one under its comms name, once turns has told of its start, resume or clear.
- After its plugins are reloaded, a session, a fork started by hand included, gives a line
  only for a handoff last written since the reload. A line already kept stays.
- `2026-10-29-lead-2.md` can be seat `lead`'s second handoff of the day or seat `lead-2`'s
  first. For this line, `lead` passes it over once `lead-2` was ever launched, or a handoff
  was given to it or taken under its name; `lead-2` passes it over when the folder has a
  `2026-10-29-lead.md`. Where both hold, neither seat gets a line from the file. A seat
  that passes it over is read from its next newest. While `lead-2` was only ever started by
  hand, and none of its handoffs was given or taken, a running `lead` can take the line of
  its handoff, whether or not `lead` wrote one that day.
- In turns' terminal host (Grok, Muse, Antigravity), a clear or a resume typed in the
  window reaches no listener, so the session after it gives no line.

    moxi launcher handoff take [FILE] [--key KEY] [--json]

records a handoff as taken. With no FILE it takes this session's waiting handoff; the key
is the launch's when the session was launched, else its comms name, as the pointer finds
it. It refuses and writes nothing when the session has no key (`no-seat`: pass `--key`),
when nothing waits and no FILE is named (`nothing-waiting`), and when FILE is not a file,
is named for another key (`another-key`), or lies outside this session's handoff folder
(`another-folder`). A session the launcher didn't start reads the handoff folder of the
folder it started in, where turns knows it, so a later `cd` doesn't move it; else this
folder's. The pointer quotes a path that needs it. With `--key KEY` it takes KEY's waiting handoff, read in the folder of
KEY's newest launch, or a FILE named for KEY wherever it lies.

`moxi launcher handoffs` lists this session's handoffs, in its own folder. With `--key KEY`
it lists KEY's handoffs in the folder of KEY's newest launch (that launch's directory and
`notes_dir`), so a seat that works in another project is read where it files; a key with
no launch is read in this directory's folder. It says on stderr which folder it read, and
`--json` gives the launch it took the folder from as `launch` (null when none).

Other modules read a seat's handoffs through the read API (interface 15):
`seat_handoff(key)` gives the newest handoff file of KEY, picked or not, in the same folder
`--key` reads, with when it was last written (`{"path", "written_at"}`, or None), and
`start_skipped(env)` says whether a session's start shows its seat no lines of its own: a
headless launch, a fork, or a session started inside a launch another endpoint holds.
Neither marks a handoff picked or claims a launch; rounds' start lines read both.

## Acting on launched sessions

The launcher can act on a session it launched: relaunch it, exit it, resume it, recycle it
and keep it warm. Every act finds its session the same way, through the launch log and
the turns endpoint that claimed the launch, so it acts only on a session the launcher
started, and only on the one it started. turns does every act inside the session (the
exit, a clear, a compact, a delivered turn); slots does what lies outside it (the pane,
Claude Code's exit dialog, a job that outlives the session). Each act but keep-warm
waits for the session to be quiet first: no turn open, no subagent at work, no draft in
the prompt, and nobody using its pane (copy mode, or typing in an attached terminal) or
opening a turn in the last 2 minutes (`relaunch.person_s`). The pane's own output, such
as Claude Code redrawing its status line, never holds an act. Keep-warm takes its own
reads instead (below), since it nudges because subagents are at work. A background shell
holds only exit-session (below).

**The claim follows the session.** The first turns endpoint to name a launch's session
claims the launch. Claude Code ends a session's endpoint and starts a new one whenever its
plugins reload. The new endpoint takes the launch as soon as it learns the session's id,
because its parent process is the launch's own `claude` (the pid and start time the
launch recorded); when the old endpoint is still ending, the new one waits up to 5 seconds
for it. So an act still finds a launched session after a plugin reload and any `/clear` or
compaction that follows. A session started from inside a launched one (an agent's
`claude -p`, a `claude --resume` in a subshell) runs under another `claude`, so it never
takes the launch, whatever session id it names. A Codex launch's claim moves to a new
endpoint only when that endpoint names a session id the launch already knows. This needs
moxi-turns 0.2.5 or later, which the `turns` extra asks for.

A Claude launch is its `claude` process, so an act finds it before the claim moves too.
When the endpoint the claim names is gone and the one serving the session is a child of
the launch's `claude`, every act accepts it. A session id no launch knows (one the
session took after a reload the launch never saw) is the launch whose `claude` serves
that session, so `relaunch --self`, exit-session, keep-warm, recycle on expiry and a
director's call by session id or comms name all find it, and `show` reads its state.
The new endpoint also takes the launch at its next context crossing, so the session is
told at its mark. A self relaunch's handoff must be written after the session's current
id began: when the launch learned it, else the first record of its transcript, else
when the launch was made.

A launch has one act open at a time. A second one is refused (`run-open`, exit 3), naming
the open run. Each act is a run in the launch log, with its events and its outcome.

**Relaunch** puts a fresh session in the same slot. It needs turns and slots, and a
launch in a slot whose turns session offers exit; comms is needed only for a director's
relaunch. A session relaunches itself only where its launch is set to
`--recycle-at-limit relaunch` and its session can recycle itself (below): any other launch
is refused (`no-self-recycle`, exit 3), naming what it fails.
A launch that names no model comes back on the model its transcript last used; a resume
of it runs the row's own model.

    moxi launcher relaunch --self --handoff FILE

An agent runs this in its own turn, with a handoff it has just written. The launcher
checks the handoff (a readable file of at most 64 KiB, written since this session
started, and with notes installed in the launch's notes `handoffs/` folder, refused when
the launch has no notes directory) and that no subagent is running, starts a job outside the session and prints
what it waits for; the agent then ends its turn. Once the session is quiet the job exits
it, answers the exit dialog, and starts the new session in the same pane with the same
launch values, none of the old session's environment, and the handoff as its first turn.
Its environment is what the launch recorded: the system's basic names and temporary folder, the core's
locations, and your configuration names (a configuration folder, a provider switch, a
region or profile), never a token, key, password or endpoint URL; those come back only
through `relaunch.pass_env` (below).
A relaunch that can't go ahead (the session never goes quiet within
`relaunch.wait_s`, the slot can't be held) leaves the session alone and tells it so in
one turn.

A person who opened the last turn has `relaunch.person_s` (2 minutes) from its end to read
the answer, however long the turn ran. turns can't tell a person's turn from one the
harness opened itself, so a turn no delivery opened counts as a person's. Any turn after
the one the agent asked in calls the relaunch off: a message, a person's prompt, or the
completion notice of a background shell or a subagent. The handoff doesn't know of it, so
the run ends `changed` (`later-turn`) with the session left as it was, and the session is
told to bring its handoff up to date and run the command again. That note waits until no
turn is open, for up to `relaunch.wait_s`, and isn't sent once the agent has asked again, so
it never calls off the next relaunch. The note of a relaunch that gave up waiting
(`expired`) waits the same way, with its own words. An agent that gets one message after
another may have to ask more than once.

**When the person types `/relaunch`.** In a Claude Code session whose turns has the
command, the person can hurry the restart. turns keeps the person's ask (only `/relaunch`
typed at the session's terminal makes one; it ends at their next line of their own, a new
session id or an hour), and the job reads it at each read of its wait and again right
before it answers the exit dialog. While it stands the run doesn't wait for the person
to be away: neither a client's use of the pane nor a turn no delivery opened holds it,
nor an old session's longer window of either. Everything else still holds it: an open
turn (the restart comes once the turn is over), a subagent at work, a draft in the prompt
box, the pane in copy mode, a read that failed, an update being written, and turns' pace.
An ask that ended in between counts no more, and an older turns gives no ask, so the run
waits as before. The run records `asked` when it reads an ask and `ask-ended` when a later
read finds it gone, and `relaunch --status` says "asked for by the person" beside what the
run waits on. Nothing of the launcher makes an ask: no command, flag, environment variable
or file. A program that fakes one gains only this: a relaunch armed with its handoff
doesn't wait for a person at the terminal.

    moxi launcher relaunch --self --dry-run --json

The command asks this first, with no handoff. It answers only whether the session can
relaunch itself and whether a run of its launch is open (`outcome` `dry-run`, a boolean
`run_open` and the open run's `run_id`), or refuses with the reason (`not-slot`: a relaunch
needs a slot; `no-self-recycle`: the launch isn't set to `recycle_at_limit = relaunch`),
writing nothing. It checks no handoff and no subagents: the arm does.

Two gaps are left, both when the session's turns endpoint is replaced while the turn the
agent asked in is still open. If that turn ends before the new endpoint is up, the next turn
is taken for the one the agent asked in and doesn't call the relaunch off. If the new
endpoint is read before it has taken the open turn over, the relaunch is called off without
need, and the agent asks again.

**After a Moxi update.** A session set to relaunch itself is asked to once Moxi is
updated while it runs. A launch whose self relaunch is armed (`--recycle-at-limit
relaunch`, and its session can recycle itself) carries a line turns gives the session once
part of its code is older than the installed copy: finish what it is doing, then at its
next pause write a handoff and run `moxi launcher relaunch --self`, after finishing with the
person first. `relaunch.after_update` (on) is read when a session is launched; off, the
launch carries no line, and a running session goes on as it was launched.

A self relaunch whose session reads old (turns' `session` answer carries `code`) records
`old-code` and waits longer: a person's turn or a client's use of the session holds it 3
minutes, and it waits up to an hour for quiet, unless `relaunch.person_s` or
`relaunch.wait_s` is longer. Such a run that ends before the exit tells the session
nothing, since a message would wake it with its cache perhaps cold: the session is left as
it was, and the run's `note` event says why. A later turn still calls it off with its note,
and a run `refused` or `not-exited` is told to its directors (or `relaunch.fallback`).
While an update is being written or compared, under the session or under the job, the run
waits (`code-unsettled`), and the job goes back to its wait when that holds just before
the exit. The job looks at its own code from its start: a job whose own code is old ends
the run `stopped` (`job-old`) before it exits anything. An update in the seconds between
the job's last look and the new session's start can still leave the session down;
`moxi launcher relaunch --from-record` starts it again.

`moxi doctor`'s row `old-code.<session id>` warns about a session the launcher started that
runs old code and isn't asked to restart only because its launch isn't set to relaunch.
A queue run or a child session is told to set relaunch in its preset, since a default is
left out there. Any other session is told to set it in its preset or in `[defaults]`.
Its fix is to exit the session and run `moxi launcher resume SESSION_ID`, which keeps the
conversation.

Before it touches the session, a relaunch checks that its own launch, on the model it
comes back on, would be accepted now: at the arm, at a director's call, again in the job
just before the exit, and in a repair before it launches. The session's own comms name
and slot don't count against it. A launch that would be refused (its directory gone, its
harness not found, its name held by another session, a credential set beside its
settings' `apiKeyHelper`) refuses the relaunch, `launch-check`
at the command or `refused` in the job, with the session left as it was. A repair's
session is down already: a repair refused so launches nothing, and its notice says the
session is down and names the `--from-record` command that tries the repair again.
`--dry-run` prints the model and the check's verdict. The armed text names the model too, and tells
the agent to end its turn and make no further tool call. When a self relaunch ends with
the session still running (it was not exited, it stopped with an error before the exit,
or the session's id changed after a `/clear`, which ends the run `changed`), the session
is told in one turn; its directors hear only when that turn can't be delivered. A run
refused by turns' pace waits it out before it tries again, and the slot hold it takes for
the exit and the respawn lasts 510 s. A hold left by a dead run of the same launch is let
go and taken again. The handoff must be UTF-8 text and not blank; when the session's
start was never seen, it must be written since the launch was made.

    moxi launcher relaunch SESSION_ID [--handoff FILE]
    moxi launcher relaunch IDENTITY [--handoff FILE]

A director relaunches a session it directs, named by its session id or its comms name.
The caller's comms identity must be one of the directors the session was launched with;
a session whose cache is still warm is refused (`warm`: send it a message instead). A
director's relaunch always carries a handoff, since the old session can't write one
without a turn: `--handoff FILE` (a relative path is read from the director's directory),
else the seat's newest waiting handoff written since the old session began. It is checked
as a self relaunch's is, against the relaunched session's launch: a readable UTF-8 file
of at most 64 KiB, not blank, written since that session began, and with notes installed
in that launch's `handoffs/` folder (`moxi launcher handoffs --key KEY` lists it). With
neither, the call is refused (`handoff`), and with sessions installed it names `moxi
sessions read SESSION_ID`, which shows how the session ended, unless the caller's own
session is refused that command. A session that isn't
quiet now is held (exit 75): `held: <word>: <detail>; nothing was done. Next: <step>`,
and `--json` carries the step as `next`. A subagent at work is named with how long ago it
last wrote and when it would read stale, and the words say whether keep-warm was on for
it; the step says not to message the session or end its shells, since either wakes it. A
subagent turns judged stale holds nothing: the call goes past it with no flag, and the run
records each one it went past as a `passed-stale` event (its id, description, last write
and why), which `--status` lists with the run's other events; a self relaunch's job
records the ones its wait went past the same way. A session held only by waiting subagents
turns did not judge is refused instead (exit 3), since trying again won't help:
`old-endpoint` when its turns endpoint started before turns could judge stale subagents,
`unjudged` when the endpoint can judge but knows no transcript for the session. A list
turns could not judge never gets the keep-warm line. A background shell never holds the
call; the exit dialog stops it.

Every refusal and every held call names a next step the caller can take, and none is to
wake the session or ask anyone to. Where the caller can't fix it (an endpoint that can't
judge, a session the launcher can't exit or didn't start, a platform with no slots, a
read that keeps failing), the step is to send the words as printed, with the session or
run id (and `moxi doctor`'s output where a read failed), to the launcher's owner: whoever
runs the launcher on this machine. A caller that is not a director is told to ask one.
`--status` adds the next step to a run that ended `held` or `not-exited`.

The new session starts with the posture `relaunched` and the handoff as its first turn,
as a self relaunch's does; the line after the header names the old session and whether
it went cold or could not take a message, and, with sessions installed, the `moxi
sessions read` command for it, unless the launch's children refuse the new session that
command. The call follows the run for
`relaunch.follow_s` and prints how it ended; past that it exits 75 and names the run.
An agent making the call gives Bash a timeout of at least `relaunch.follow_s` plus 30 s,
since Bash's own default is shorter. The job reads the session's cache again just before
the exit, so a session that warmed up since the call is left alone (`held`, `warm`). A
relaunch that came back names its identity, slot, new session, posture and model, and
whether comms has bound the name, waiting up to 60 s for the bind, or that comms could
not be read. A director named without a scope is read in the launch's own scope.

The box's policy directors (comms' `[policy] directors`) count as directors too, for a
session launched with a comms identity that didn't opt out (`takes_policy_directors =
false`): they may make the call and they hear of a failed relaunch, once each beside the
session's own directors. The launcher reads the setting at the call or the notice, not
as it was at the session's launch, and takes only the names provisioned as standing
identities now (`moxi-comms-provision --standing NAME`); an unprovisioned name gets
neither. A policy name is comms' own spelling, a bare one the global identity, never read
in the launch's scope.

A director learns it can make the call from its own send. When comms holds a message for
a cold session, it asks the launcher (an entry point in comms' `moxi.comms.hold_lines`)
whether the sender directs the live launch holding that session, by the same check as
the call's, and if so prints one more line under the send's `held:` line: "To reach it
now, relaunch it fresh from its handoff: moxi launcher relaunch <name>." A session no
launch holds, a launch whose endpoint has ended, or a sender that directs nothing gets
no line.

    moxi launcher relaunch --status RUN
    moxi launcher relaunch --stop RUN
    moxi launcher relaunch --from-record RUN

`--status` shows a run and its events, what it waits on first, and exits as the run ended:
0 relaunched, 75 held or still running, 1 any other end. A run still open whose job is
gone will get no end: `--status` says so and exits 1, naming `--from-record` when its
record shows an exit, as it does for a run left at the exit dialog. `--stop` stops an
armed run: before the exit the run ends `stopped` and a self run's session is told; from
the exit on, the run ends once the relaunch has been tried. A repair's session is down
already, so a stop of a repair is recorded and the run ends once its launch has been
tried. A relaunch that exited the session and failed to start the new one tells the
session's directors and policy directors (or the comms identity in `relaunch.fallback`) through comms, naming
the command that repairs it: `--from-record` starts the session again from the run's
record, in its slot, or the lowest free one when someone outside the session's own line of
launches has taken it. It refuses when the slot already runs the relaunched session, and
when the session itself is still live. A run left at the exit dialog (`exit-pending`) can
be repaired too, once a person has answered the dialog and the session has exited.

**Previous.** `moxi launcher previous` prints the session id this session replaced, for
the session it is run in (found as `relaunch --self` finds its caller, and refused in the
same words when the launcher did not launch it). It reads the launch log and writes
nothing; it needs turns to find the caller, and no slot.

    moxi launcher previous [--json]

The launcher records which session id was current each time a ready names a new id.
After a `/clear` or `/resume` inside the session, `previous` gives the id the current one
took over from. If this launch started with a relaunch and is still on its first id,
the command gives the last recorded id of the launch it replaced. That answer is
available after old relaunch runs have left the log (`records.keep_days`).

`--json` prints `outcome` (`found` or `none`), `session_id` (null for none), `how`
(`earlier-id` or `relaunch`), `request_id` (the launch that held the answer), `reason`
and `current_session_id`. An empty answer exits 0 and prints a line starting
`no previous session`. The reason is null when the log records a start that replaced
nothing, including the start of a launch made by `moxi launcher resume` or
`moxi launcher fork`. It is `order-unknown` when the log cannot identify the
predecessor.

A launch already running at install answers `order-unknown` until its id has changed
twice. The first ready after install establishes an id to compare the next change with.
If the recorder misses a ready during an endpoint overlap, the next event can name a
predecessor one step out of date.

**Exit-session** exits one launched session, once it is quiet: `moxi launcher
exit-session SESSION_ID|REQUEST_ID`. Anyone with a shell may run it. Both `show` and
`exit-session` take a launch's request id. A plain harness has no turns session, so
exit-session ends its process tree at once, TERM then KILL after 2 seconds. A non-plain
launch with no session id is refused `no-session-id`. A plain exit with no recorded
process is refused `no-process`, and one whose process is gone is refused `not-live`. A
Claude Code session is exited
through turns, and the consent is the launch's own, the commands it granted turns. A
background shell or Monitor the session runs holds the exit (`held`, `shells`) until the
session has been idle an hour, as cache reads its last request; with cache not installed
the idle time is unknown and the shells hold. Past the hour, Claude's exit dialog stops
them; park's exit doesn't wait on them (below). In a slot the exit dialog is answered too,
with "Exit and stop tasks"; elsewhere the session is left at the dialog for a person
(`at-dialog`). A Codex session under turns' Codex host is exited by stopping its host:
SIGTERM, then up to 15 seconds for the host to end (`not-exited` when it still runs); in
a slot the pane ends with it. A Codex session without the host can't be exited
(`no-exit`). An exit held by subagents ends its line with the relaunch's next step for
the same list, with the exit to run again (`--json`: `next`): for subagents still working,
run the exit again once they finish; for a list read only in part, run it again in a
moment and, if it repeats, send it to the launcher's owner; for a list turns couldn't
judge, trying again won't help, so send it to the owner. Each step says once not to wake
the session. Every exit tried writes a row to the exit log, `moxi launcher exits`:
`exited`, `held` (with what held it), `at-dialog`, `not-exited` or `refused`.

**Resume.** `moxi launcher sessions` lists past launches, newest first, each with whether
it is live and whether it can be resumed, and why not: it is live (attach to its slot
instead), it ran headless, it never learned a session id (a Codex launch made without
turns' host: use `codex resume`), it ran Codex under a comms name off `--target acp` and the
installed comms' Codex wrapper can't resume a thread (upgrade moxi-comms), it ran on
`--target acp` under a comms name and comms' ACP wrapper there doesn't hand `--resume` on
(upgrade moxi-comms), its harness is no longer
launched, or a later launch resumed it since. A session a park entry keeps a slot for is
marked `parked in slot N` (below). `moxi launcher resume SESSION_ID` launches
it again from its launch's values, resumed, keeping its session id (a Codex launch under a
comms name continues its thread through comms' wrapper; a relaunch or recycle starts a
new one): in its own slot when that can take it, else
the lowest that can, with a line saying why its own could not (another session's park
reservation, say); `--slot N` picks one. Or in this terminal for a terminal launch,
where it adds your terminal's names (`TERM`, `COLORTERM`, `TERM_PROGRAM`,
`TERM_PROGRAM_VERSION`) and nothing else of your shell's. The launch's own brief is not
sent again. `--brief TEXT` or `--brief-file FILE` (one of them, the file read as a launch's
is) is sent as the resumed session's first turn, the way a launch sends its brief. The
start posture rules it as it rules a launch's: a resume of a `go` launch with neither, and
without `--plain`, is refused before anything starts (`posture-brief`), and so is a brief under
`with:<identity>`. The posture is the one the launch was configured with, so a `go`
launch's relaunch resumes as `go`, and the resumed launch shows `go` as its posture, not
the `relaunched` or `with:` one its relaunch started on. Under any other posture the brief is optional.
`--plain` resumes with no first turn under any posture, a `go` launch's too, and takes no
brief: with `--brief` or `--brief-file` it is refused (`bad-value`, exit 2). Liveness is checked again
as the new launch is written: while
another launch of the session is still starting or running, the resume is refused, so two
resumes of one session at once launch it once. While a relaunch, exit or recycle of the
launch is under way, the resume is refused `run-open` (exit 3), naming the run.

**Fork.** `moxi launcher fork SESSION_ID` starts a new session from a copy of a launched
session's conversation, live or not, and prints the new session's id; the session forked
goes on as it was. Claude Code gets `--resume PARENT --fork-session` beside the session id
the launcher mints. Codex needs turns' Codex host, which forks the thread with `--fork
THREAD_ID` from moxi-turns 0.2.6 on; with an older turns the fork is refused `not-yet`,
naming the version it needs. Pi gets `--fork PARENT_FILE --session-id NEW`: it names
the parent by the absolute session file its newest ready recorded (turns' Pi adapter
reports it, and the launch keeps it as a `record-path` event), never by id. A Pi parent
with no file recorded is refused `no-record-file`. Before it starts, the fork waits up to
30 seconds for that file to hold a whole user or assistant message, read through
sessions' Pi reader; a file that holds none by then is refused `no-parent-file`, so fire
the fork once the parent's first prompt is under way. A Pi fork with no model on its row
runs the model of the parent file's newest request, as `provider/model`. The fork runs in this terminal (`--target terminal`, the
default), a slot (`--target slot`, `--slot N` for one, else the lowest free one), or
headless (`--target headless`). A headless Claude fork may take `--brief` or
`--brief-file`, `--handoff-to`, `--warn-at`, and `--wall-clock-s`. It uses the prompt
layout recorded by its parent. If the parent used
`--exclude-dynamic-system-prompt-sections`, the fork keeps that flag and puts its cwd,
session id, and posture in the first turn instead of the appended system prompt. If the
parent did not use it, the fork keeps the older layout.

What the fork takes from the launch it copies is each catalog row's fork class. Every row
of the shipped catalogs carries one, and a row without one fails the catalog check:

- `copy`: the rows that shape the request the harness sends (the directory, the model,
  the effort, the tools, comms' tools (`comms_tools`), the permission rows, `extra_flags`
  and the rest) are taken as
  the session ran them, so the fork reads the session's prompt cache. A launch that names
  no model may run another (after `/model`, or a relaunch on the model its transcript
  last used); its fork runs the model the transcript last used, as a relaunch does, and
  the harness's default when none can be read;
- `drop`: the rows about who the session is, what its first turn says and how it lives
  and ends (its name, comms identity, directors, who may steer it, posture,
  instructions, brief, handoff, keep-warm, recycle and usage marks) are unset. Of the
  comms rows, the fork copies `comms_tools` alone, along with the tool lists;
- `own`: the rows the launcher composes for each launch (the session id, the resume, the
  target and slot) are composed again.

So a fork has no start posture, no inherited brief and no preset. A fork made by hand
takes `warn_at` and `recycle_at_limit` when set in `[defaults]`. Its own `--warn-at`
wins. A fork that can't relaunch itself leaves a default relaunch out and says why.
A helper's fork takes its lifecycle settings from its own child preset.

A fork made by hand of a session with a comms name takes a comms name of its own, the
session's name with `-fork-` and the
first eight letters and digits of the fork's request id (`builder@acme` forks as
`builder-fork-3f2a1b9c@acme`), checked with comms as any launch's name is, so the children
it keeps (a subconscious that reports to its parent through comms among them) start as in
any session. Its lead is the agent that asked for the fork, where comms proves one, never
the parent's lead, and its `steered_by` starts unset. A fork comms' wrapper can't run here
(headless, or Codex, where comms has no wrapper for it) takes none, with a warning; a child's fork takes none. Its environment is
built as a resume's is, from what the launch recorded, never from the shell that asks for
the fork. Its row records `fork_of`, and its launch kind is `fork`; a resume of a fork is
still one. A fork is pointed to no handoff at its start. It is refused when no launch holds
the id (`not-launched`), the launch never learned a session id (`no-session-id`), the
launcher no longer launches its harness (`not-catalogued`), or Codex can't fork here
(`not-yet`).

**Park.** `moxi launcher park` gets the slots ready for a reboot. It exits every session
the launcher launched into a slot, records which session was in which slot (a park
entry), and reserves each of those slots with a slots hold `park-<id>` that lasts until
it is released, so no other launch takes the slot. It holds the slot before it exits the
session, so the slot is never free between the two. Each exit is exit-session's, with
three differences: it waits for the session to be quiet, up to `park.wait_s` (300 s, or
`--wait-s`); it does not count a client's activity as a person, at the quiet read or at
the exit dialog, since the person parking is the one at the panes; and it exits
regardless of background shells and Monitors, which Claude's exit dialog stops, since the
reboot would end them anyway. Copy mode in the pane still holds, as do an open turn,
subagents, a draft and a read that failed. Each slot gets one line:

- `exited`: the session ended.
- `not-exited`, with the reason: the wait ran out or the exit failed. The session still
  runs; its entry and reservation stay, so a reboot ends it and running park again tries
  its exit again.
- `left-running`: a Codex session. Park leaves it running: it is recorded and reserved,
  and the reboot ends it. `moxi launcher exit-session` stops one under turns' Codex host
  first, if you want it ended before the reboot.
- The session park itself runs in is recorded `not-exited: the session running park` and
  left for you to exit.
- A child session is listed `a child session, which the launcher ends; left alone`: it
  is neither exited nor reserved, and no entry brings it back.
- A live run the launcher did not launch is `left alone`; a session launched into a
  terminal is listed `not in a slot; left running`; a slot taken by something else since
  park found it is `changed; left alone`; a slot another holder holds is `held by H; left
  running`.

Park exits 0 when every session it found got an entry, and 1 when a slot could not be
reserved or an entry could not be written. `--dry-run` says what park would do and
writes nothing. Park removes no slot. Only one park runs at a time: a second waits 10 s
for the first, then is refused `park or restore is running` (exit 75).

**Restore.** After the reboot, `moxi launcher restore` resumes each parked session into
its reserved slot, making the slot's tmux session again first; `moxi launcher restore 3
5` restores only those slots. Nothing restores by itself: you run it. Restore sends no
first turn: each session comes back as `moxi launcher resume --plain` brings it, a `go`
launch's too. Sessions go one at a time, in slot order, each with one line:

- `restored`: resumed into its slot under the reservation, which the start ends. When its
  slot can't take it (something else runs there, or slots won't make it again), it goes
  to the lowest slot that can, and the reservation is released.
- `still running`: park left it `not-exited` and no reboot came; the entry stays.
- `liveness unread`: whether it runs can't be read; the entry stays.
- `refused`, with the reason: the resume was refused before anything started, such as
  `comms is offline` when the comms daemon is not up yet. The entry and reservation stay;
  run restore again.
- A session resumed some other way since is marked restored, and its slot let go.
- An entry for a child session is `dropped` (`a child session, which nothing brings
  back`): its slot is let go, and it doesn't count against the exit status.

A launch that fails after it was placed takes the reservation again, so the entry stays
open; if something took the slot in between, the entry is closed and the line names the
`moxi launcher resume` command for the session. Restore exits 0 when every entry it took
was restored, else 1, and `--dry-run` says what it would do and writes nothing.
`moxi launcher resume SESSION_ID` of a parked session takes the same path: it goes back
into its reserved slot, or, with `--slot N`, into slot N with the reservation released.
Its `--brief`, `--brief-file` or `--plain` goes with it, and a `go` launch's resume with
none is refused before the whole-run park lock is taken and before its slot is touched.
The launch's own crash discovery runs before that check, under the park lock it takes
around itself, and may reserve crashed slots.

**When the machine went down with no park**, the launcher still finds the sessions that
were running in slots: slots records how each run in a slot ended, and a run that was
still going when its tmux server went down reads `crashed`. Before any launch into a slot,
and at the start of park, restore and unpark, the launcher turns each crashed slot whose
last launch was its own into a park entry with a reservation, so no fresh launch takes the
slot and `restore` brings the session back; a resume of the session, or a relaunch
repair, runs this before it chooses a slot. A crashed slot whose last launch was a child
session is settled instead, since nothing brings one back. A launch that names such a slot is refused
`held by park-<id>`, with the hint to restore or unpark it. A Codex session quit by hand
in the two minutes before an unplanned shutdown, and a run whose window was killed by
hand, read crashed too; unpark them.

**Unpark.** `moxi launcher unpark 3` gives up slot 3's reservation without restoring its
session, and `moxi launcher unpark --all` every one. The session stays resumable with
`moxi launcher resume`. A slot given up, by unpark or by restore, that reads crashed (a
session park left running that the reboot ended) is settled, so it is not reserved
again.

**Recycle.** Two launch options recycle a session on the launcher's own reads. The
launcher never clears or compacts a session at a context limit.

- `--recycle-on-expiry clear|compact` (needs turns and cache): clear the session once
  idle after its prompt cache has expired, or compact it shortly before, once per idle
  stretch, while it is idle and its cache still warm.
  - `clear`: once the cache reads cold and the session is quiet. A clear waits while a
    named hold is open (below). A session idle for an hour has its background shells
    stopped by the clear.
  - `compact`: inside a window that opens where keep-warm's shuts, 360 s before the
    cache expires, and shuts 60 s before it, counted on cache's age of the last request
    plus the length of the last response (cache's age runs from a response's end, the
    lifetime from its request's start). cache's timer asks every 60 s through the
    window. The compact acts only while cache reads the session warm, the session is
    quiet, and nothing is at work by keep-warm's reading (no live subagent, no open hold
    of the launch chain, no directed agent at work), whether or not keep-warm is on for
    the launch. It reads cache again right before it acts. It compacts at most once in
    an idle stretch: after a compaction, the launcher doesn't compact the session again
    until a request the compaction didn't make, so an idle session is compacted once
    and then expires. A lifetime of 360 s or less (Claude's five-minute cache) has no
    window, and a window missed (busy, held or at work through every ask) is not made up
    after the expiry.
- `--recycle-at-limit off|relaunch` (needs turns and usage), `off` unless set: a
  flag, a preset, `[defaults]` or the launch page turns it on. With `relaunch`, once the
  context passes the launch's `warn_at` mark, the agent is told it may relaunch itself
  with a handoff. The line opens "This launch lets you recycle yourself", rides on
  usage's notice as one line, and comes at every rise past the mark: after a compaction,
  the next rise past it is told again. When the launch log is busy, or the answer comes
  too late for that tool call, the line comes on its own with a later tool call or the
  next prompt, and usage's log says so if it is lost. An endpoint that runs an
  older launcher than the one that last moved the launch log on still tells its session: it
  reads the log without writing it, and logs both schema versions once. While the context
  stays past the mark, each end of one of the main session's subagents brings a reminder
  through usage: a line of its own, opening "A subagent finished, and you are still past
  your context limit", that asks the agent to start no new subagents, let running ones
  finish, and then hand off and relaunch itself, or finish as usual when its work is
  nearly done. It comes with each such end, and needs no earlier line; none comes while
  the launch has an open `relaunch` or `exit` run that isn't stale, since the session is
  already on its way out. It stops nothing and starts nothing: the agent still chooses. A launch's self relaunch is accepted only where
  it is set to `relaunch` and its session can recycle itself: a Claude launch in a slot,
  where slots run, not in a scratch folder, with a handoff folder (with notes installed,
  a notes directory for its folder). It is told only where it is also warned at a mark,
  and `moxi launcher show` and Home name that mark (`at limit relaunch (2x)`).
  A `relaunch` launch with no warn-at mark (`warn_at = off`, or a seat that sets no
  `warn_at`, since a seat holds none unless set) launches with no refusal and no
  warning: it is never told, and its agent may still relaunch itself; `moxi launcher
  show` and Home say `at limit relaunch (armed, no warning)`. `off` from any layer, the
  shipped `off` included, leaves it out.
  - A `relaunch` typed or set by the preset needs slots and a slot launch, and is refused
    or warned where the session can't recycle itself. A scratch launch typed or set to
    `relaunch` is refused (`scratch-recycle`, exit 3): the launch and its preview, on the
    command line and the page, refuse the pair, and `presets check` flags a preset that
    sets `relaunch` and launches in a scratch. A `relaunch` from `[defaults]` is left out
    of a launch whose session can't recycle itself: the launch holds `off`, recorded
    `left-out`, says so in one line, and is not refused. A queue run and a child session
    leave that default out and say nothing, in a slot too; one whose preset or own
    settings set `relaunch` keeps it. `presets check` gives no error for a preset that
    leaves the row alone. Where slots don't run, `moxi config set` takes the value with
    a warning.

  **The warn-at mark.** `warn_at` takes `1x`, `1.5x` or `2x`, a whole percent of the
  context window from `1%` to `90%` such as `30%`, or `off`; left unset, a one-off,
  project or scratch launch warns at `2x`, a seat or Codex launch at none. What a mark is,
  usage says (its `is_mark`, interface 20; with an older usage, or none, only the three
  names are marks), and usage's README, "The warn-at mark", says what a percent means.
  The launch stamps the value as it is written, `30%`, as `MOXI_USAGE_WARN_AT`, and on a
  launch told it may relaunch itself as `MOXI_USAGE_CROSSING_AT` too. A value that names
  no mark (`95%`, `3x`, `30`, `030%`) is never silent. Typed (a flag, the launch page, a
  queued launch's own rows, `moxi launcher fork --warn-at`), it is refused (`warn-mark`,
  exit 3) with the forms it takes. Set by a seat or project preset, the launch refuses
  it, and so do `presets check` and a save of the preset. In `[defaults]`, a write
  through Moxi (`moxi config set launcher defaults.warn_at`, the Settings page) is
  refused; one already in the file is left out of each launch with a warning, since
  `[defaults]` serves every launch, and `presets check` and the table's own line show it
  as a warning. A relaunch or resume of a launch recorded with one comes back with
  `warn_at` unset and one warning. A fork drops its parent's mark. A fork made by hand
  uses the mark in `[defaults]` or one given with `--warn-at`.

  **The safety limit on context.** Besides its own mark, every launch is stamped with
  this machine's safety limit, usage's `marks.safety_limit_percent` (0, no limit, as
  shipped), as `MOXI_USAGE_SAFETY_AT=<n>%`: every harness and target, a plain harness's
  too, whatever its `warn_at`, `off` included. The limit is read at each launch, resume,
  relaunch and queued run, so a replay takes the value in force then, and a running
  session keeps its stamp. At 0, with a usage older than interface 21, or when the read
  fails (the failure is logged), nothing is stamped and the launch goes on. The name is
  scrubbed from what a launch inherits, so no launch takes another's stamp. A session with
  no launch above it gets nothing; one started by hand from a launched session's shell
  inherits that session's stamp.
  usage tells the session past n% (usage's README, "The warn-at mark"); the watch tells
  whoever leads it at n + 10 (see "The watch").

  **Retired.** `recycle_at_limit = compact` and the `limit_at` row are retired. Typed
  or set by a preset, each is refused (`retired`, exit 2) with what to do instead; from
  `[defaults]`, each is left out of the launch with a warning naming the fix
  (`recycle_at_limit` holds `off`). `recycle.limit_wait_s` in the launcher's config file
  is left out with a warning too, and `moxi config launcher check` warns of it. A launch
  recorded with `compact` shows `compact (no longer acts)`, and its relaunch, resume or
  fork runs `off`, with a warning; a recorded `limit_at` is dropped.

**Stop.** `--stop-at <k>x` (needs usage and turns), unset unless set, is a hard
stop past the relaunch line: once the session's context passes it, usage holds the
session to wrap-up (git, its handoff, comms, `moxi launcher relaunch --self`) and
refuses every other tool call with what to do next (usage's README, "The stop"). The
mark is a multiple `<k>x` on usage's scale, k a number of at most two decimal places and
at least 1, and it must lie past `warn_at`: with `warn_at = 2x`, `2.5x` or `3x`. Since a
stopped session's one way out is relaunching itself, a stop is taken only on a launch
that relaunches itself and is warned at a mark. A `stop_at` typed or set by the preset
is refused (`stop-mark`, exit 3) when it is not of the form `<k>x`, when the launch has
no `warn_at` mark (hint: set `warn_at` first), when it is not past `warn_at` (naming
that mark), and when the launch can't relaunch itself (naming what it fails). A percent
`warn_at` takes no stop: which of the two a session reaches first isn't known before it
runs, so the pair is refused (`stop-mark`) whichever layer each comes from. One from
`[defaults]` is left out, with a warning, of a launch that can't relaunch itself, and
refused otherwise by the same rules. It is left out wherever a `[defaults]` relaunch is
left out. A queue run and a child session say nothing about that leave-out. A `stop_at`
typed or set by a preset is still refused where the session can't relaunch itself, a
child whose relaunch was only the default included. The queue's own stop is unchanged.
`presets check` flags a preset's `stop_at` by the
same rules, as an error for the form and `warn_at` and as a warning where a launch of
the preset can't relaunch itself (`recycle_at_limit` not `relaunch`, a Codex preset, a
scratch folder); only the handoff folder, which needs the launch's folder, waits for the
launch. It leaves a `[defaults]` `stop_at` out where it can show a launch can't relaunch
itself, as that launch does. The launch stamps the mark as `MOXI_USAGE_STOP_AT` and its handoff folder as
`MOXI_USAGE_STOP_HANDOFFS`. A fork drops it. A queued run's stop is the queue's own and
leaves by the queue's next run, not a self relaunch (see "The queue"): only the queue
asks for it, and no flag, preset or page can.

Two more rows shape a stop, and do nothing on a launch without one; both need usage and
turns, and a fork drops both. `--stop-at-commit`, off unless set, holds the session to
wrapping up from its first commit past `warn_at`, before the stop mark: it stamps
`MOXI_USAGE_STOP_AT_COMMIT=1` where usage offers interface 13. `--hand-in-root DIR` names
one more folder a stopped session may write its `.md` notes in, stamped as
`MOXI_USAGE_STOP_ROOT` where usage offers interface 11; a folder that doesn't exist is
refused (`no-hand-in-root`).

**Keep-warm.** `--keep-warm on` (needs turns and cache) nudges a session shortly before
its prompt cache would expire while it waits on work it handed out. It is off unless a
flag, a preset, `[defaults]` or the launch page sets it on, and `off` from any of them
launches as given. A kept-warm session's start text has a `keep warm:` line saying what
keeps it warm.
Work out is one of two cases. The subagent case: its own subagents or teammates at work;
a fork of its main loop doesn't count. The director case: an agent whose comms claim
names it as a director at work (its turn open, or its turn closed while subagents of its
own work), or an open named hold. Where turns judges stale subagents, one that has sat
waiting an hour with nothing it owns writing counts as idle in both. The nudge is a short
turn delivered only when the session is idle. A run of nudges counts each case apart:
the subagent case first, up to `keep_warm.subagent_cap`, then the director case up to
`keep_warm.director_cap`, then `blocked` (`capped`), naming each spent count. A session
that hands out work neither case shows names each piece with a hold, from its own tool
shell:

    moxi launcher keep-warm hold NAME
    moxi launcher keep-warm release NAME
    moxi launcher keep-warm holds

A hold stays open until it is released, across a relaunch or a resume of the session.

**Asking by hand.** cache's timer makes both asks on its own. To make them now, or to
check a session nobody watches:

    moxi launcher clear-expired [--session ID] [--dry-run] [--json]
    moxi launcher keep-warm --session ID [--dry-run] [--json]
    moxi launcher keep-warm --dry-run [--json]

`clear-expired` makes the expiry ask of every live launch that recycles on expiry;
with `--session ID`, only of the launch whose current session is ID, and when none is,
it says so and exits 0.
`keep-warm --session ID` makes the keep-warm ask of that session; with `--dry-run` and
no session, of every live launch keep-warm is on for. The timer alone can ask a session
to write a handoff before expiry. `--dry-run` takes its reads and writes nothing, and
prints each session's verdict:
the quiet ends as a run would end them, `blocked` with its word, or `would-clear`,
`would-compact` or `would-nudge` where a run would act. Each exits 1 when a verdict is
`blocked`, `failed` or `unconfirmed`.
Keep-warm and recycle on expiry are offered wherever turns and cache are installed, on
each harness whose sessions cache's timer asks about: cache's `TIMED_HARNESSES`, then its
`TIMED_HEADLESS_HARNESSES` (those whose rows a launcher may offer only where it refuses
them on a launch with a window, as this one does), or Claude Code alone with a cache that
names neither; an ACP launch refuses both (above).
A value from your `[defaults]` that a launch would refuse below is left out
of that launch with one warning line, and the launch goes on; the same value typed or set
by the launch's preset is refused. On OpenCode the launcher reads each
session's cache with the database and default agent model turns' live OpenCode host
reports, and grants the host `clear` or `compact` as `recycle_on_expiry` names. An
OpenCode launch outside turns' host refuses both rows, as nothing asks about its session
there, and so does one with a window (a terminal or slot target): OpenCode's window
doesn't show Moxi a half-typed prompt, so turns would hold every clear, compact and
nudge. A clear never acts on an OpenCode read whose code is `changed` (the next request
runs on a model picked in the window, whose cache is the session's own); it ends quietly
`changed`. An OpenCode launch that names its `model` gets one warning line, and goes on,
when a row it sets can never act on that model: cache has no lifetime for it (a
`[[lifetime]]` row in cache's config adds one), it is free, or its cache lasts 360 s or
less, which leaves `keep_warm` and `compact` no window.

On Codex both rows are offered once cache names Codex, and need turns' Codex host, Unix
sockets for it, and no window. A launch without the host (`exec`, `interactive` or `acp`)
refuses them, as nothing asks about its session; so does one with a window, since Codex
doesn't show Moxi a half-typed prompt and Moxi starts no nudge, clear or compact there;
and so does every Codex launch where Python has no Unix sockets, which is Windows: there
keep-warm and recycle on expiry are Linux and macOS only. A headless launch with a comms
name takes `keep_warm` and works; `recycle_on_expiry` is left out of it as on Claude
(below). A headless launch with no name takes both, but the host ends with its first
turn, so neither has idle time to act in. With a turns older than the Codex host's cache
report beside this launcher and cache, `keep_warm` is taken and never acts: cache reads
such a session `unknown`.

On Codex, the asks, the `keep warm:` line of `moxi launcher show` and Home's session lines
(its cache state, `covered` and `next_keep_alive_at`) read the session's cache with a
read-only copy of the lifetimes comms' daemon learns, so a model on a measured row, such
as `gpt-5.6-sol`, reads warm or cold rather than unknown. The wake guard, `exit-session`'s
shell check, the relaunch check and the cold-lead notice still read without it, so on such
a model Home can show a session cold while the wake guard lets a kill through and no
cold-lead mail goes out. The expiry ask never clears or compacts a Codex launch with a
window (a terminal or slot target): Codex doesn't show Moxi a half-typed prompt, so the ask
ends `blocked`, `draft`. A clear never acts on a Codex read whose code is `changed`, as on
OpenCode. The stuck count reads a Codex session's requests under its launch's sessions
directory. On `gpt-5.6-sol` and `gpt-5.6-terra`, once a session has started a subagent,
turns can't list that subagent for the rest of the thread: recycle on expiry then no
longer clears or compacts the session, and keep-warm no longer nudges it for its own
subagent. Open holds and directed agents still keep it warm.

**Handoff before cache expiry.** With `handoff_before_expiry = "on"`, the timer asks
an idle session once to write its handoff shortly before its prompt cache expires. The
setting ships off and needs turns and cache. `handoff_before_expiry.minutes` sets how
many minutes before expiry the prompt window opens. It defaults to 5 and clamps values
to 3 through 6. A five-minute cache has no prompt window.

The prompt starts a turn that keeps a one-hour cache warm for another hour. If the
session stays idle, the next expiry goes ahead and `recycle_on_expiry` acts as set.
New work from you or another agent makes the session eligible for another prompt on
its next idle stretch.

Only a Claude Code session in a terminal or slot takes the setting. It needs a handoff
folder and a comms name or seat of its own. `auto` and `bypassPermissions` can write
the handoff while you are away. `acceptEdits` can write it when the handoff folder is
inside the working folder or one of the `add_dir` folders. `default`, `manual` and
`plan` leave the setting out, as do `dontAsk` and a launch with a tool limit.

`run`, `preview` and Home's preview show the first reason the launch leaves it out.

```text
handoff_before_expiry on is left out: a headless session ends by its own exit rule, and a headless start shows no handoff
handoff_before_expiry on is left out: this launch has no handoff folder
handoff_before_expiry on is left out: this launch has no name of its own
handoff_before_expiry on is left out: this launch asks before it writes a file
handoff_before_expiry on is left out: this launch refuses a file write no rule allows
```

The first line applies to a headless launch of any harness. A scratch launch has no
handoff folder. Codex and OpenCode launches with a window, and ACP launches, leave
the value out of `[defaults]` with a warning and refuse a value set by flag or preset,
as with keep-warm. On a harness outside cache's timer, the launcher leaves the default
out and refuses the setting when chosen. Queue runs and child sessions silently leave
it out of `[defaults]`. A setting from their own presets follows the launch rules above.

**A session cache's watcher doesn't cover.** Keep-warm, a clear or compact at expiry,
and handoff before expiry need a session cache keeps a clock for. Cache's watcher keeps
none for a Claude session in a folder outside the core's accounts list. `moxi doctor`'s
`session.clock` row fails for a live launch with any of these settings when cache names
the session as uncovered. The row counts the launch and names its settings and folder.
Adding the folder to `accounts` in `moxi config moxi` lets the watcher cover it so timer
asks can send a nudge or handoff prompt, clear or compact. A hand-run
`moxi launcher clear-expired` still works. The row warns when the launch log can't be
read, when cache's watcher isn't reading, and when the installed moxi-cache is too old
to say which sessions it doesn't cover. It is `ok` otherwise, and absent without cache
or when no live launch has any of these settings and cache gives no answer.

**What a timer ask writes.** cache's timer asks about every session it times,
launched or not, and the launcher decides from its launch log whether the session is one
of its launches and whether that launch wants the act. Each ask writes its verdict line,
`session <id>: <line>`, into its own output file, whose tail cache copies into its
watcher's log, only when there is something to read:

- an act (`nudged`, `cleared`, `compacted`, `prompted`, `failed`, `unconfirmed`, `error`), at every
  ask;
- a block (`blocked`, with its word), once when it starts: a block that lasts folds into
  the launch's one blocked run, whose repeats `moxi launcher show` counts, and writes
  nothing more;
- a fault, at every ask while it lasts: a launch log that exists and will not open
  (`unreadable`), cache's API that will not load (`cache-unloadable`), turns installed
  and unable to answer for a session the log does not hold (`turns-failed`), cache's
  `unknown`, or a list not read whole (`unreadable`).

When keep-warm cannot read a session's cache (`unknown`, whatever cache's code, or
`cache-unloadable`), it records an unread spell and tells nobody. The next pass that
still cannot read that session tells the launch's directors and the operator once for
that spell, with cache's code and reason. A successful read closes the spell, so a
later unread spell starts again and is told on its second pass. It does not nudge
without a clock, so the pass that only records the spell sends no nudge. The watch
reads each live keep-warm launch at the time of that read, so a request made while the
pass runs is not a future stamp, and the spell is found even when cache's timer cannot
schedule an ask.

An ask with nothing to do (no launch holds the session, the act is off, the cache outside
the window, the session busy or idle) writes nothing and exits 0; an act other than
`nudged`, `cleared` or `compacted`, a block and a fault exit 1. To see every verdict,
quiet ones included, for a proof or a diagnosis:

    moxi config set launcher asks.quiet_lines true

**What keep-warm costs.** Each nudge is a turn: the session reads its whole cached
context and writes a short reply. It comes about once per cache lifetime while the
session waits (every 45 to 54 minutes on an hour lifetime), up to the cap in a row.
cache's timer asks about every session it times, launched or not, shortly before
its cache would go cold: at most 5 short `moxi-launcher-job keep-warm` runs per idle
stretch on an hour lifetime, each ending at its read of the launch log, quietly, when no
launch holds the session or its launch is off.

**State.** `moxi launcher show [SESSION_ID|REQUEST_ID]` shows a launched session's
relaunch, recycle, keep-warm and handoff-before-expiry state (this session's when none
is named). When a launch takes `handoff_before_expiry = "on"`, `show` and the page's
session state line say `handoff before expiry on`. After a prompt, that line reads
`handoff before expiry on; prompted at <time>` until new work makes the session
eligible again. The line appears only when the setting is on for that launch.

Once a launch's process has ended, a `process:` line says how. It reads keep-warm off wherever
keep-warm can't act on this install (turns or cache missing), as the launch's stamp and
start text do. It reads
red, with `failed` or `blocked` and why, when the latest run on the launch failed or was
blocked and nothing has gone well since; a session merely waiting is never red.

## On another machine

With the machines module installed (`moxi install machines`, the launcher's `machines`
extra), a machine in its record is a place to launch a session. The launch is handed to
the launcher installed on that machine, which records, checks, composes and runs it as one
typed there; that machine needs Moxi with the launcher. Nothing is written here: that
machine's launch log holds the launch.

```
$ moxi launcher run --machine win-b --harness codex --target headless --cwd 'C:\work\site' --brief-file fix.md
launched on win-b: headless, codex, request 7f3a..., pid 4412
follow it: moxi launcher log --machine win-b
```

- **The words** after `--machine NAME` are sent as you typed them and read by the launcher
  there, against its own catalog, presets and `[defaults]`. `--brief-file FILE` is the one
  path read here: its text is sent as the brief. Every other path is a path on that
  machine, and must be a full path there (`C:\work`, `\\server\share` or `~\work` on
  Windows; `/srv/work` or `~/work` elsewhere), else it is refused `remote-path`. Quote a
  `~` you mean for that machine (`--cwd '~/work'`): your shell expands an unquoted one to
  this machine's home folder, and a `--cwd` or `--add-dir` under it gets a warning.
- **A declaration** (`--declaration ID`) is made and checked on this machine, where you
  ran `moxi launcher declare`, and is not sent: it is refused here as an unknown or used
  one would be, and marked used by the launch's request id. The name it is for is not
  checked, since the launch takes its name there. A launch refused there, or never taken
  there, leaves it unused.
- **Targets there**: `--target headless` (with a brief) on every system, and `--target
  slot` where slots runs there (Linux, macOS, WSL2). The terminal target is refused
  (`remote-terminal`): it needs a terminal over ssh, which this doesn't open. A launch
  there needs its folder (`--cwd`, `--project`, `--scratch` or a preset with a place), else
  it is refused `remote-place`.
- **Asking again.** Each launch has a request id minted here. When the session to the
  machine is lost before it answered, the line names the id, and `--request-id ID` asks
  again under it: the launcher there answers a launch it already made and starts nothing
  twice. Before that machine took the request it is `not-answering`, after it
  `answer-lost`, both exit 75.
- **No Moxi, no launcher, an older launcher there.** A machine that gives no answer is
  asked once more what it runs, and the refusal says which (`no-moxi-there`,
  `no-launcher-there`, `launcher-too-old-there`) with its fix.
- **Nothing of this machine's environment** is sent: the request holds the words, a brief,
  ids, this machine's host name and the name your record gives that machine, which
  its lines call it by.

`show`, `log` and `signins` take `--machine NAME` too and read that machine's (`show` with
the launch's session id or request id there, which `log --machine NAME` lists). The acts on
a launched session there (`exit-session`, `relaunch`, `resume`, `fork`, `park`,
`keep-warm`) run there over ssh meanwhile: `ssh <host> moxi launcher ...`. A queued job, a
preset or `[defaults]` naming a machine, and a machine choice in Home's box are not there yet.

### Sign-ins

`moxi launcher signins [--harness H]... [--machine NAME] [--json]` reads, for each harness,
where its command is and whether it is signed in, with the harness's own status command
(`claude auth status`, `codex login status`, `pi auth check --no-refresh`), which spends
no model request. Pi's check needs a model: a launch's sign-in read passes the launch's
model with `--model`, and a read with no model, such as `signins` itself, can't tell and
says to pick a model or run `pi auth login <provider>`. A harness's catalog names that
flag as `model_flag` in its `[catalog.signin]` table. Where the core's harness table
declares the command's answer (Claude Code's `loggedIn`), that answer says signed in or
not, whatever the exit code, as usage reads it; an answer that can't be read so, and
every other harness's, goes by the exit code: 0 signed in, 1 signed out. A reading never
repeats a value of that answer (an address, an organisation). A token the
provider revoked shows when the launch fails. Each launch on another machine reads its
harness's sign-in there before anything is written:

| reading | the launch there |
|---|---|
| signed in | launches |
| signed in, in the login keychain (Claude Code on macOS) | headless: runs in the desktop session; slot: refused `keychain-locked-there` |
| not installed | refused `not-installed-there`: install it there, or add its folder to that PATH |
| signed out | refused `signed-out-there`: user required: sign in to it there as the user ssh reaches, then launch again |
| can't tell (a sign-in through the environment, a harness with no check) | launches, with a warning |

"user required" marks a step only you can do, such as signing in or logging in at a
desktop; installing a harness or Moxi over ssh is not one.

**macOS and the login keychain.** Claude Code on macOS keeps its sign-in in the login
keychain, which an ssh session can't open, so over ssh its status reads "Not logged in"
even when it is signed in. The launcher reads the keychain item's presence instead (no
secret is read), and a headless launch from another machine starts in your desktop session
there, as a one-off launchd job (the core's `moxi.units`). With no one logged in at that
Mac's desktop it is refused `no-desktop-there`: log in at the desktop, or give ssh sessions
there a sign-in of their own (`claude setup-token` at the desktop, and
`CLAUDE_CODE_OAUTH_TOKEN` in the environment ssh sessions get). The launcher can't see
whether the login keychain is locked: a launch made while it is starts in the desktop
session and fails in the harness, which `moxi launcher log --machine NAME` shows.

**Search folders.** An ssh session's `PATH` is often shorter than a desktop's (npm's folder
on Windows, `~/.local/bin` on macOS). A launch or a sign-in read asked from another machine
also looks in each harness's install folders, which its catalog lists per system
(`[catalog.search]`), after `PATH`; a command found there runs with its folder first on
`PATH`, and the launch's `harness` event names where it was found. A launch typed on a
machine itself finds the harness on `PATH` as before.

### Every machine's launches

`moxi launcher log --all-machines [--limit N] [--before TIME] [--json]` lists this
machine's launches and every recorded machine's together, newest first, asking up to 8
machines at once. Each row names its machine (`here` for this one), its request id, and
its run as the machine it runs on reads it: `running` while its process lives (or its
waiter is still to write the end), `ended` with its status, `gone` when it ended with no
end written, `-` for a launch with no process. A machine that doesn't answer is one line,
`<name>  not answering: <reason> (<fix>)`, and the list still exits 0. `log --machine NAME`
is the same list for one machine.

**Systems.** This side runs on Linux, macOS and Windows. The far side's proof covers a
POSIX shell and PowerShell; cmd as the shell an ssh session lands in on Windows is untested.

## The wake guard

A session whose cache has gone cold wakes when something outside it ends its background
shells or its subagents' work: the session gets a turn on a cold cache, which means
reading its whole context again uncached. The wake guard, `launcher.wake`, is a turns
guard that refuses that. Before a shell call runs (Claude Code's `Bash` and `PowerShell`
tools, Codex's `Bash`, in a main session or a subagent), it works out which processes a
kill in it would end (`kill`, `pkill`, `killall`, `pgrep ... | xargs kill`,
`taskkill`, PowerShell's `Stop-Process`), finds the session each runs under, and asks
cache whether that session is cold. If one is, the call is refused before it runs,
naming the session and how long its cache has been cold, and saying to relaunch it
(`moxi launcher relaunch NAME`, as its director) or leave it.

The guard reads the call through turns' shell reader, so a kill is found wherever the
shell would run it: after `&&`, `;` or `|`, inside `if`, `while` or `{ }`, behind
`sudo`, `env`, `nohup` or `timeout` and their options, short or long, on the right of a
PowerShell assignment (`$null = Stop-Process -Id:211`), in a `$(...)` or backtick
substitution, in an
unquoted heredoc's body, and in a script handed to another shell (`bash -c '...'`,
`pwsh -Command '...'`, `cmd /c ...`, a heredoc on `bash`, `echo '...' | sh`), three
shells deep. A kill in a quoted heredoc or a single-quoted string is text, and ends
nothing.

What passes: a kill of your own session's processes, of a session's own harness process
(that ends the session rather than waking it), of processes under no session, or under a
session whose cache is warm or fresh, has no cache read (cache isn't installed, or the
session's harness has none), or is unknown for another reason than a failed read: cache
found no record of the session where it looked, was told no place to look (a Codex,
OpenCode or Pi session the launcher didn't start), or read a record that doesn't say.
A command the shell reader doesn't read passes too: one that needs running to know what it does (a variable, `eval`,
`printf ... | sh`, a script file, an option of `sudo` or `env` the reader doesn't know,
such as `sudo --login`), a target the guard can't work out (a file it reads), and a kill
written in another language, which the guard doesn't see. If the guard breaks or runs
late, the call goes ahead.

A cache that can't be read is no verdict: cache is installed and doesn't load, or it
couldn't read the session's record, a config file or its lifetime table. So is a session
cache knows nothing of while the launch log, which says where the session's record is,
can't be read. When a kill would end processes of such a session, the guard looks at
every other session the kill reaches first: a cold one refuses the call. Otherwise the
guard breaks: the call goes ahead, and the agent reads turns' one line saying the guard
couldn't check it. A kill that reaches no other session's processes reads no cache, and
never breaks this way.

The guard is on by default where turns and cache are installed. Turn it off with
`moxi config set launcher wake_guard.enabled false`; naming `launcher.wake` on turns'
`guards.run` turns it on again regardless. A mistake in `relaunch.pass_env` or
`relaunch.director_pass_env` doesn't turn it back on.

**On Windows** Claude Code's `Bash` tool runs Git Bash, whose `kill` takes Git Bash's
own process ids, not Windows ones, and whose `pkill` and `killall` see only Git Bash's
own processes. The guard can't map those to Windows processes, so on Windows `kill`,
`pkill`, `killall` and `xargs kill` go through unjudged: they can wake a cold session.
On the shell there it judges only `taskkill`. PowerShell's `Stop-Process` is judged as
on any system, and Codex's shell tool, which runs PowerShell on Windows, is read as
PowerShell. Each call let through this way is logged at info level, and nothing else
says so.

## Memory limits and how a launch ended

`moxi doctor launcher` suggests memory and swap limits for sessions on this computer
and gives the commands to set them. If the computer cannot limit a session, the
doctor gives the reason. When `memory_gate.reserve_mib` is positive, the doctor
explains how a capped session's unused limit can make queue jobs wait.

When a Linux launch has its own scope, `moxi launcher show` reads the system journal
for up to three recent processes killed at the scope's memory limit, even while the
launch is running. It gives the process names and times. A record for the launch's
own process, or for a unit ended by systemd-oomd, can explain why the launch ended.
If the limit ended the launch, the end names the figure and the setting to change
(`memory.session_max_mib` for a launch, `memory.job_max_mib` for a queue job).

For a headless launch, the waiter records an end it saw. It can say that another
process was killed shortly before the end. If the launch ended with signal 9 and
the journal was unavailable or the computer restarted, the end says the cause
could not be determined. A queue job also shows this information in `queue show`
and its end notice. On Windows the job's exit status identifies an end by its own
memory limit.

## The scope-leave guard

Where Moxi runs an agent under a memory cap, the agent can still take work out of that
cap on purpose: start it in a user unit of its own with `systemd-run --user`, start a user
service with `systemctl --user start`, or `ssh` back into the same machine. The
scope-leave guard, `launcher.scope-leave`, is a turns guard that refuses those calls when
it can read them. Before an agent's shell call runs (Claude Code's `Bash` and `PowerShell`
tools, Codex's `Bash`, in a main session or a subagent), it reads the call through turns'
shell reader, as the wake guard does, and refuses:

- `systemd-run --user` whose slice (`--slice`, or `--property Slice=`) isn't a
  `moxi-*.slice`, or that names none;
- `systemctl --user start` of a unit whose name doesn't start with `moxi-`;
- `ssh` to this machine: `localhost` and other loopback names and addresses, this
  machine's host name, or one of its own addresses.

Each refusal says why and how to run the work under its cap instead. `systemd-run` or
`systemctl` sent to another machine with `--host`, and `ssh` to another machine, pass.
It reads the text inside `bash -c`, a heredoc, a substitution, the command `uv run`,
`xargs` or `tmux new-window` hands on, and a script file the call runs by a shell's name
(`bash x.sh`, `source x`, `pwsh -File x.ps1`) or by a path ending in `.sh` or `.ps1`,
three levels deep. It can't read a script past that depth, one the same call writes, or
one found on `PATH`; a PowerShell script dot-sourced with `. .\script.ps1`;
`Start-Process` commands assembled with `-FilePath` or `-ArgumentList`; `python -c`,
`node -e` or any program that starts processes itself; a command built at run time
(`eval`, a variable, an alias or a function); a compiled program; or anything run
outside a tool call, such as a git hook. Those run. So it turns away the plain cases,
not an agent set on leaving its cap.

It ships off; turn it on with `moxi config set launcher scope_guard.enabled true`, which
takes effect from each session's next start, or name `launcher.scope-leave` on turns'
`guards.run`.

## Declaring a launch

Before an agent launches another agent, it can run one step that says why:

    moxi launcher declare NAME --owner OWNER --kind lead|one-off [--approved POINTER]

`NAME` is the name the launch will take: its comms identity, `name` or `name@scope`, else
its seat's name when it has no identity. `--owner` is who already owns the work: a live
comms name, a seat, a name some launch has used, or `none`. `--kind` is `lead` (a session
that leads lasting work) or `one-off` (a session for one task a subagent can't do).

The step prints three facts of the name: its comms state, read the way the launch's own
identity check reads it; whether a seat of that name is in `presets.toml`; and whether it
is new, which means no launch has used it (`foo@a` is new even after `foo@b` launched).
Then the name pattern that admitted it, when `declare.names` holds any (below); an owner
line, which says to hand the work to the owner instead when the owner is running and is
not NAME; the kind; your own rule lines (`declare.rules`, below) under
`rules:`; and last the mark, `--declaration ID`. It records the answers in the launch log's
`declarations` table, which `moxi launcher log --table declarations` lists. It gives no
mark, and records nothing, for a name no pattern of `declare.names` admits (exit 3), a
name comms says is held, reserved or retired (exit 3), an owner that is none of the above
(exit 3), or a comms daemon that can't be asked or gives
no answer it can read (exit 75: try again). Without comms the name's comms state reads
`absent`, and the owner is looked for among the seats and the launch log.

A new name meets the setting `declare.new_name`. Under `note`, the default, it gets the
mark and a `note:` line saying it has never launched. Under `approval` it gets the mark
only with `--approved POINTER`, where the name was agreed, written `comms:<id>` or
`<session>@<UTC time>` (`planner@2026-11-26T14:05Z`); without one it is refused with exit
3. The step checks the pointer's shape and keeps it on the declaration. It doesn't open
the message or session, so it can't tell whether anyone agreed: the pointer is a record
for a reader, not a proof. A name some launch has used needs no pointer. A pointer of another shape is a bad
argument (exit 2) whatever the setting.

**Name patterns.** `declare.rules` puts your naming rule in front of the agent as words;
`declare.names` is the part of it the step enforces. It holds name patterns, empty by
default, and while it holds any, a name that matches none is refused (`no-name-pattern`,
exit 3), naming every pattern it tried. A pattern is a name in which every character
stands for itself, case and all, except three placeholders:

- `<lane>`: a lane, the part of a seat's name in `presets.toml` that a `<lane:new>`
  pattern matches;
- `<lane:new>`: a lane, or a new one. A pattern holding it is what makes the lanes: each
  seat whose name it matches makes the lane it matches there. A name it matches only with
  a lane no seat has opens a new lane, and is refused without `--approved POINTER`
  (`new-lane`, exit 3), whatever `declare.new_name` says; with one, it gets the mark and
  a `pattern:` line naming the lane it opens. A new lane is letters and digits in words
  joined by single hyphens (`time-format`);
- `<n>`: a positive whole number with no leading zero (`1`, `12`; not `0` or `01`).

A pattern holds each placeholder at most once, and not both lane placeholders; the whole
name is matched, `@scope` included. `moxi config set` refuses a pattern of another shape,
and the step refuses a hand-edited one (`bad-config`). For a rule where leads are standing
seats, `misc-lead` takes work no lane owns, a second agent on a lane is its helper and
then numbered workers, and a one-off with no lane is `misc-helper`:

    [declare]
    names = ["<lane:new>-lead", "misc-lead", "<lane>-helper", "<lane>-worker-<n>",
             "misc-helper"]

With seats `ops-lead` and `web-lead`, that admits `ops-lead`, `ops-helper`,
`web-worker-2` and `misc-helper`; refuses `helper-ops` and `ops-worker-0`; and admits
`docs-lead`, a new lane, only with `--approved`.

The launch carries the mark: `moxi launcher run --declaration ID`. The launch checks it
before its row is written and refuses it, writing nothing, when no declaration has that
id (`declaration-unknown`), when another launch used it (`declaration-used`), or when it
is for another name than the launch takes (`declaration-other-name`): its comms identity,
else its seat's name; a launch with neither takes no name and matches no declaration. A
good one is used
in the same write as the launch's row, so one declaration makes one launch; a launch that
fails used its declaration too, and its retry declares again. `relaunch`, `resume`,
`fork`, `restore` and `unpark` start no new agent and take none.

`queue add` takes no declaration: the queue declares each queued run itself, after it
chooses the entry, for the name that entry's launch takes. A `--declaration` given to
`queue add` is accepted with a warning and not kept. `run --declaration`, with or without
`--machine`, refuses a mark a job not yet ended holds in its settings
(`declaration-queued`).

**The declare check** refuses an agent's launch that carries no `--declaration`, writing
nothing, with words that name the step and the flag, so the agent can declare and run the
launch again. It ships off; turn it on with
`moxi config set launcher declare_guard.enabled true`. Where comms isn't installed it lets
every launch through, since there a launch takes no name but a seat's. It is made in two
places:

- **The verb.** `moxi launcher run` (`--machine NAME` included, before the machine is
  reached) checks it itself at each call: it refuses (`no-declaration`, exit 3) when the process
  started with one of the harness table's tool marks in its environment (`CLAUDECODE`,
  `CODEX_THREAD_ID` and the rest, the variables a harness sets for every command its tools
  run), which is how an agent's call is told. So a launch an agent runs through a variable,
  a substitution or a script file meets it as a typed one does, on every system. A launch
  you type in your own terminal carries no mark and never meets it, nor does one you make
  from Home's box. The launches the launcher makes itself never meet it either: the
  queue's tick launching a queued job (which it declares itself), `relaunch`, `resume`,
  `fork`, `restore`, keep-warm, a recycle and a fired child. `--help` passes.
- **The turns guard**, `launcher.declare`, where turns is installed. Before an agent's
  shell call runs (Claude Code's `Bash` and `PowerShell` tools, Codex's `Bash`, in a main
  session or a subagent), it reads the call through turns' shell reader, as the wake guard
  does, and refuses a `moxi launcher run` (or `launcher run`, the shortcut) that has no
  `--declaration` with a value, so the call never starts. `queue add`, `run --help` and
  every other verb pass. What the reader can't see (a launch inside a script file, a
  command word held in a variable) goes on to the verb, which refuses it there. The guard
  takes the setting from each session's next start, or from turns' `guards.run` naming
  `launcher.declare`.

**The allow list** holds an agent's launch of a name you have not listed until you say yes
to that launch. It ships off; set `allow.agents` and `allow.door` first, then turn it on
with `moxi launcher allow --on` (or `moxi config set launcher allow.enabled true`) in your
own terminal. While it is on:

- An agent's `declare` of a name on `allow.agents` goes as before, and the declaration is
  recorded `listed`. Names compare as comms qualifies them: `ops-lead` and
  `ops-lead@global` are one name, `ops-lead@proj` another.
- An agent's `declare` of any other name records the declaration `asked` and sends you a
  request naming the launch, its kind and owner, who asked, the folder, the machine, the
  time, the request's id and when it stops waiting. It goes by the first door that works:
  a message from the agent's own comms name to `allow.door` (`connector`, your chat in the
  Claude apps, which is rung; or a comms identity), which takes a reply; else a notice to
  that identity you answer at a terminal. The step prints a `held:` line before the mark
  saying where the request went. With no door at all (no comms, comms too old to offer
  interface 9, its daemon down, no connector identity) it gives no mark and exits 3
  (`no-door`), keeps the declaration `untold`, and its words say to ask you in the
  session and run with `--said`.
- `run --declaration ID` reads the answer first. A yes lets the launch go and uses the
  declaration as before. A request still waiting is held (`declaration-held`, exit 75: try
  again later); a no is refused (`declaration-refused`, exit 3) with your words; a request
  past its wait is refused (`declaration-expired`, exit 3: declare again); one that never
  reached you is refused (`declaration-untold`, exit 3). An agent's `run` with no
  `--declaration` is refused (`no-declaration`), whether or not comms is installed and
  whatever `declare_guard.enabled` says.
  `run --machine` reads the answer here, before the machine is reached.
- An answer counts when it is a reply to the request itself that comms attributes as
  `verified`, written by the door's identity or by a name of comms' operator tier (never
  by the agent that asked), after the request and to the agent that asked. Any clear yes
  counts, such as "yes, no problem", "sure, go ahead" or "I agree"; the launcher reads a
  reply by fixed lists, never by a guess, and what the lists don't know is asked again.
  In this order:
  1. Phrases that hold a no word and mean none are taken out first, as whole words, case
     and the apostrophe's mark aside: "no problem", "no problem at all", "not a problem",
     "no worries", "no worries at all", "no objection", "no objections", "no concerns",
     "no need to wait", "don't wait", "why not", "I don't mind", "don't see why not".
  2. Opening words that say nothing are passed over: "um", "uh", "oh", "well", "hey",
     "alright", "right", "so", "I mean", "please".
  3. A yes is what then starts with `yes`, `y`, `yeah`, `yep`, `yup`, `allow`, `ok` or
     `okay`, or with "sure", "absolutely", "definitely", "certainly", "approved",
     "agreed", "fine", "go ahead", "go for it", "do it", "launch it", "start it", "of
     course", "sounds good", "sounds good to me", "looks good", "looks good to me", "I
     agree", "I approve", "I'm fine with", "that's fine", "that works" or "please do",
     each whole: "go" or "do" alone is none.
  4. A yes with a word anywhere in what is left that says no or wait is no answer, and the
     request goes on waiting: "Yeah, no, don't launch it", "sure, but wait" and "go
     ahead, not yet" launch nothing. Those words are the no words, `not`, `never`,
     `cannot`, any word in `n't` (`don't`, and the common ones written without the
     apostrophe), `wait`, `waiting`, `hold`, `hang`, `stop`, `cancel`, `abort`, `reject`,
     `decline`, `nevermind`, `later`, `moment`, `minute`, `sec` and `second`, and the
     words that put off or drop, in all their forms: `postpone`, `delay`, `defer`,
     `pause`, `skip`, `forget`, `drop`, `leave`, `hold off` and `put off` ("postponing",
     "held off", "put it off"). They hold for every yes: "yes, skip it" is asked again.
  5. What starts with `no`, `n`, `nope`, `nah`, `deny` or `refuse` says no.
  6. A phrase of 1 alone, "no problem" or "why not", is asked again.
  7. Where the first eight words alone would have read no answer, every word has to be a
     known one: in a yes opened by a word or phrase of 3 past the first eight or by an
     opening word of 2, and in any yes a phrase of 1 was taken out of. Beside the words
     and phrases of 1 to 3 these are known: "it", "this", "that", "this one", "that
     one", "them", "the", "a", "launch", "start", "run", "go", "ahead", "proceed", "now",
     "and", "you", "can", "with", "by", "for", "me", "is", "good", "great", "perfect",
     "thanks", "thank you", "agent", "session", "launcher". Any other word, or a
     question mark anywhere, and the yes is asked again: a yes with a condition or a time
     in it, such as "sure, if the tests pass", "launch it tomorrow" or "yes, I don't mind
     if it slips", launches nothing. "sounds good, thanks" and "go ahead and launch it"
     count.
  8. A yes that starts with one of the first eight and holds no phrase of 1 is read as
     before, but for the words of 4 that put off or drop: "yes, launch the reader for the
     notes design" counts.
  A reply that is no answer is answered once, saying why and what a clear yes looks like,
  and the agent that asked is told too: the command it runs prints it, and the queue's
  read tells it through comms. That answer is a reply in the request's thread that keeps
  it open, and the request goes out with no reply cap, so a later reply can still count.
  The first counting reply decides, and the answer is written once; replies that did not
  count are named with the reason. A reply sent before the request stopped waiting counts
  when read later; one sent after that doesn't. comms gives the launcher the first 8
  replies to a request from each author, and once those hold no answer the agent is told
  that later ones can't be read. comms keeps a reply readable for a day, which is why
  `allow.wait_hours` is 1 to 24.
- **Your chat in the Claude apps has to quote you.** comms knows that the chat sent a
  reply, not whether you or the chat's model worded it. So the request tells the chat that
  only you can answer, and its reply counts only when it starts with yes or no and gives
  your own words in quotation marks: `yes: "Yeah, launch it."`. Your words are read as
  above. Quoted words that say the opposite don't count, nor does a yes when anything in
  the reply says no or wait, or when your words are a phrase of 1 alone or a yes that 7
  asks again. A bare
  yes or no is no answer: the chat is told once per request to ask you and quote you, and
  the request goes on waiting. The words kept are the quoted ones, and the log and every
  command say `relayed by the chat as the user's words`. The same holds for each name in
  comms' `[connector] identities` and `[words] from`. Words on comms' `::words` line count
  too; no command of comms writes that line yet. If the chat doesn't quote you, answer at
  a terminal.
- At a terminal, `moxi launcher answer ID yes|no [--words TEXT]` answers a request
  (asked or untold) on this machine; it is refused in an agent's process
  (`not-at-terminal`, exit 3) and once a request is answered (`already-answered`).
- In the session, an agent that heard your yes from you can quote it:
  `moxi launcher run --declaration ID --said "YOUR WORDS"`. The words have to start with a
  yes, as a reply does: empty words, words that say no (`said-no`; "don't launch it" is
  one), and words that say neither, or a yes and also no or wait (`said-not-yes`), are
  refused. Where the harness tells a person's message from the agent's (Claude Code), the
  words are looked for, as whole words with case and spaces folded, in a message you wrote
  in that session after the request (after a `/clear`, in the session as it is now); words
  not found are refused (`not-said`). Elsewhere the quote is recorded `unchecked` with the
  reason. A quoted yes is the agent's word: the log records who quoted it and whether it
  was found, and claims nothing more.
- The queue's tick reads waiting requests each minute, writes an answer that came, and
  tells the agent that asked once: allowed, refused, or expired.

`allow.enabled`, `allow.agents` and `allow.door` change only with your approval. In an
agent's process `moxi config` refuses a change to them (exit 3); the agent runs
`moxi launcher allow --add NAME` (or `--remove NAME`, `--on`, `--off`, `--door DOOR`), which
records a request of kind `change`, sends it to you as a launch request is sent, and
changes nothing (exit 75). Once you said yes, `moxi launcher allow --request ID` makes
exactly that change, once, from the file as it is then; a yes older than
`allow.wait_hours`, counted from when you gave it, is not used. In your own terminal
`moxi launcher allow` makes the change at once.

A request never goes to the agent that asks: when `allow.door` names it, `declare` and
`moxi launcher allow` exit 3 (`no-door`).

What you run yourself is not held. These checks guide agents that follow their rules;
they are not a security boundary. In particular, a quote in a chat's reply proves only that
the chat's identity sent it. The launcher can't tell when the chat's model made the quote
up, or when an agent signed in to the same Claude account wrote the reply through the
connector's tools. Nor does it catch an agent that quotes only part of your answer:
"Yeah" out of "Yeah, no, don't launch it" turns your no into a yes.

### A module's request

Another Moxi module can ask you for one act of its own through the launcher, and an agent
then does that act once after your yes. The module calls `ask_approval(module, words,
digest, command)` (interface 11): `words` is what you are asked, written by the module
from what it will do, never an agent's text; `digest` is the module's own digest of the
act and the state it depends on; `command` runs the act after a yes. The request is a
`declarations` row of kind `request`, sent by the allow list's door as above, starting
with the module's name and ending with the answer line. With no door it answers `no-door`
and nothing waits. The same agent asking again for the same act gets its request back.

You answer as above, held to a stricter rule (interface 12): a yes counts only as a whole
message of yours, sent after the request, that says yes and nothing else.

- A reply on your own comms lane counts only when comms marks it as sent by you at your
  own terminal or page (its person mark). An older comms keeps no mark, so there such a
  reply isn't counted, and the launcher says why.
- A reply by any other door, an agent's included, counts only with your words in quotes,
  as a chat's does, and the message sent there asks for them.
- `moxi launcher answer ID yes|no` counts only where Moxi's person test holds: your own
  terminal, not an agent's process or a run with no terminal.
- A yes you typed to the agent counts when it quotes it with
  `moxi launcher answer ID yes --said "YOUR WORDS"`, and only in a Claude session the
  launcher can read: the words have to find a message you sent in that session at or
  after the request, and that whole message has to say a clear yes, read as above ("yes,
  no problem" is one). "Yes" quoted out of
  "Yes, but wait until I've checked" isn't counted. A prompt you typed while the agent
  worked counts by when you typed it, so a yes typed before the request doesn't count,
  nor one whose sending time the record doesn't give.

What falls short records nothing, the request goes on waiting, and the refusal (exit 3)
says why, whether to ask you again there, and where your answer still counts. A quoted
yes is the only `answer` an agent may run, and a no already at the door wins. The tick
tells the agent once: `approved: run COMMAND` (with `--request ID`), refused, or expired.

`typed_yes()` tells a module whether a yes typed in the session that runs it can be found
there (`found`) and whether a person can type in it (`window`). `Approval.replies` says
whether a reply at the door is read and `Approval.door` who that door is. The words asked
may be up to `words_limit()` characters (140,000). Words longer than one message takes
(14,000) reach you whole, in up to ten numbered parts that take no reply, then a question
of their own that says what is asked and how many parts to read; your yes to that
question is to all of it. A module ends its own request that
waits or holds an unused yes with `end_approval(module, request, why)`: it reads `ended`,
no answer counts after that, the same agent asking again gets a new request, and the
agent is told once.

The module reads the answer with `read_approval`, uses a yes once with `use_approval`
(only for its own request, an equal digest and a yes no older than `allow.wait_hours`),
and gives a use back with `free_approval` if it was stopped before it changed anything.
An unanswered request and an unused yes each lapse after `allow.wait_hours`. All of it
works with `allow.enabled` off. `moxi launcher log --table declarations` shows such a row
as `request of MODULE: WORDS` with its state (for words of more than one line, their
first line and how many characters they hold), never as a launch, and `run --declaration`
refuses its ID as unknown.

## The run queue

With comms installed, every queued job must have either the configured comms queue owner
or a named `--notify` recipient. Each notice is classed when it is written by who it
needs, and told by its class:

| needs | what | told to |
| --- | --- | --- |
| a lead | a failed check job; a round job that failed for its work; a job outside a round whose `--notify` was given, at any end; a round job's `done` end where rounds' next step needs a lead or the operator; a round job failed for a cause outside its work, its re-queues spent, where rounds' next step needs a lead or the operator or is the job's own | the job's notify name, the queue owner copied once |
| the tender | a stall, a hold reminder, a launch refused or a job that failed for a cause outside its work after its re-queues (usage, a lost run, a rate-limited turn, an outage, a command's exit 75), commits missing or left uncommitted at a done end, a `--notify-on failed` job's `done` end | the queue owner alone; with none set, the notify name |
| nothing | a job held, removed, displaced or handed off by hand; a job re-queued; a round job's `done` end whose next step is already queued; a `done` end of a job outside a round that named nobody | no one: kept, its `told` `not-sent` "needs nothing" |

A round job's `done` end carries rounds' `next_line` for its stage (rounds' read API
interface 13) as its last line. Where rounds isn't installed, doesn't offer it or can't
read the round, the end needs a lead and its detail's `needs_why` says why. A notice
written before notices were classed is told as it was then. A manual hold writes its
notice at once, then writes one reminder if that same hold is still open after
`queue.stall_notice_minutes` (60 by default). Releasing and holding again starts a new
reminder clock.

Notice obligations and their owner/copy results are queue events, so `queue show --json`,
`queue log` (which prints each notice's `needs`) and Home's queue block keep them visible
when a send fails or comms is unavailable. Terminal jobs are retained past the normal
queue sweep until the owner obligation is resolved; one that needs nothing is resolved
once written. The launcher's read API offers them as `queue_notices(since, needs=None)`
(interface 13), `needs` one of `lead`, `tender` or `nothing`.

The run queue holds agent launches and commands waiting their turn. An agent job is a
brief plus the launch settings passed beside it, never as headers inside it:

    moxi launcher queue add --brief-file fix-typo.md --cwd ~/work/site --notify site-lead
    queued fix-typo-1 (work build, any harness); 2 ahead of it

The brief's text is copied in at add, so a later edit of the file changes nothing.

Each `[rotation.NAME]` table in `presets.toml` may set `usage_account = "ID"`. Once
the core accounts list is configured for the harness, the id must name one of its
accounts, and it must agree with the account its preset pins, or the launch is
refused; before that, it resolves through usage as it did, and `moxi doctor` warns
about a pair that disagrees. The queue applies only that harness's own-directory
variable for the selected account, removes the variable for its default home, and
stamps `MOXI_USAGE_ACCOUNT` on the launch. With two configured accounts for a
harness, every entry of that harness must name one. An account-bearing entry is refused
when usage or the account is unavailable; an accountless entry keeps working without
usage. Every selected run is bracketed in usage's passive job log from before launch
until settlement, and its room checks use the account the run will launch on (above).
A run that selects no account is bracketed too, under the usage account whose source
root its launch's own environment gives, when that root is one account's (usage's
`observed_account`, interface 17); a command job, and a run of a harness usage reads no
sessions of, are not. Watching changes nothing of the launch: its environment, account,
stamps and launch row are what they would be without usage. A usage fault while
watching never fails or holds the run; it is kept on the run as `usage_error`. A
selected run whose begin fails still fails, with `usage-begin`.

Where usage offers labels (its interface 23), each bracketed run is begun with its build's
label: the group, `ROUND:STAGE` (the round's name holds its project), and the run's part
in it. The label comes from the job's round step on a stage, whose part is the step's
role and step (`builder/build`, the step alone where it names no role); else from the
first rounds fixed line in its brief, whose part is the line's role; else from
`--counts-for BUILD`, whose part is `other`. A round's own step, which is no build's, and
a job with none of them have no label. An older usage, or none, brackets the run as
before, with no label and no failure. No queue message, start text or listing carries a
usage figure.

A job removed while running (`queue remove --end`) whose run is gone by then ends its
run's usage record `removed` at the remove, with the run's session as its launch row
holds it, so its tokens are read like any other run's; a fault is kept on the run as
`usage_error` and the job is removed all the same. A run whose session still runs is
ended, and its record with it, when its end is settled.

A rotation entry's `[rotation.NAME.limit]` table may set `plan = "HARNESS"`. The key
names the harness whose plan readings the rule reads and defaults to the entry harness.
A cross-plan OpenCode rule with `plan = "codex"` is correct only when the lane spends
the same ChatGPT account's plan. Another account, an API key or another provider spends
a different limit, and Moxi cannot inspect OpenCode's sign-in. `presets check` warns
instead of refusing the entry. The room check selects the plan harness's compatible
account; the launch still uses the entry's `usage_account`.

The table may also set `min_usage_points_left`, the usage points of each window's 100
that must be left after the job, and `when_usage_points_unknown = "wait" | "go"`. An
entry with the floor passes the job's work label to usage, which predicts the job's share
from that label's profile and decides; the queue does no point math. usage's README
("A floor of usage points") says what makes such an entry wait and what clears it: among
them, an idle Claude account waits over its stale reading until a session runs there.
The floor doesn't apply to an `unlisted` launch, which has no readings: with no marks the
entry has room there, reason `no-rate`.

The settings, each a flag of `queue add`:

| flag | default | what |
|---|---|---|
| `--brief-file FILE` | required | the brief |
| `--id ID` | the brief's file stem, then `-<n>` | the job's name: letters, digits, `.`, `_`, `-`; it names the job's hand-off folder, so it may not be all dots, end in a dot, or be a name Windows keeps for a device (`CON`, `NUL`, `COM1` and the like, with or without an extension). A job not yet ended holds its id in any case (`id-in-use`) |
| `--harness H[,H...]` | `any` | the harnesses it may run on, in the order you prefer them; `any` is every rotation entry in rotation order, and one harness pins the job to it. Each is one the catalog has, named once |
| `--model M`, `--effort E` | the preset's | checked by the catalog's rows on every harness the job may run on (below); `--model` takes a one-harness list (`needs-one-harness`) |
| `--cwd DIR`, `--add-dir DIR` | the preset's place, none | the working folder, and more folders the session may reach |
| `--target headless\|slot` | the rotation entry's | `terminal` is refused (`no-terminal`): the tick that starts a job has none |
| `--work W` | `build` | a label: `build`, `check`, `recheck`, `draft`, `bookkeeping`, `trial`, or a name of your own; a rotation entry takes only the work it accepts |
| `--after ID` | none | launch only once that job ended `done` (repeatable), or ended at all for a check job the tick queued (not its early job); bound at add to the job holding the id then |
| `--pre-merge REF` | none | merge these refs together in the job's folder before its first run; a conflict is left for the job to resolve. A ref may not start with `-`. With `--cwd`, the folder must be in a git repository (`pre-merge-needs-git`, or `pre-merge-git-unread` when git gives no answer about it); with no `--cwd` the folder is known only at the pick, where one outside git fails the job `pre-merge-failed` |
| `--one-per repo\|folder` | `repo` | what one unfinished job holds: its folder's git repository, or only its folder |
| `--chain C` | the job's id | the chain name its notices carry (`queue: C: ...`) |
| `--notify NAME` | `queue.notify_default` | who is told of the job's end; where comms is installed one is required (`no-notify`). Given, a job outside a round tells it of every end, the queue owner copied; an `--again` copy keeps that only while it keeps the name |
| `--notify-on failed` | unset | the notify name is told of a failure only; while comms names a queue owner, a `done` end goes to the owner alone; a cut-off the job goes on from is told to no one, as for any job |
| `--preset P` | the rotation entry's | `seat.NAME` or `project.NAME`; a rotation entry's own preset is refused (`entry-preset`), since the job-level preset would apply wherever the job lands; another preset whose posture rows differ from `[defaults]` is refused (`off-posture-preset`) |
| `--max-budget-usd N` | the preset's | Claude's own dollar stop for a headless run |
| `--run-limit-s N`, `--run-limit-calls N` | the preset's | turns' run limit for each of the run's turns: past either, turns refuses the turn's further tool calls (0 is no limit); a limit turns would not judge at the job's harness and target is refused (`run-limit-unreachable`) |
| `--hand-in-root DIR` | the round's confirmed folder | an existing folder (`no-hand-in-root`) a run past its queue stop may still write its `.md` notes in, over the one the launcher finds for a round's job. Taken only by a build or fix job: one whose brief has the line `moxi rounds brief` writes, with role build or fix (`not-a-build-job`, naming the role read). A run on a harness that doesn't offer the row goes without it |
| `--stop-at-commit` | off | hold a run to wrapping up from its first commit past its 1x notice, before its queue stop; taken and left out as `--hand-in-root` is |
| `--keep-open` | off | a slot run stays open after its first turn, where without it its waiter exits the session once that turn has ended |
| `--wall-clock-s N` | the rotation entry's `wall_clock_s` | how long each of the job's runs may last, in seconds, 60 to 86400, before its waiter ends it |
| `--round R --step S [--stage B<n>]` | none | queue a round's step (below): its folder, work, notify name and tier's model come from rounds |
| `--counts-for BUILD` | none | the build, as `ROUND:STAGE` with no space, that usage counts the job's runs to, for a job nothing else ties to one: it sets the runs' label in usage (above) and nothing else, no place in the order, no tie and no round step. Refused where the value names no build (`bad-value`), beside a round step or a brief with rounds' fixed line, which tie the job already (`counts-for-tied`), and on a command job (`command-takes-no-counts-for`). A replace and an `--again` copy keep it, and either may give another; a replace whose new brief has rounds' line is refused while the job keeps it |
| `--again JOB` | none | copy an ended job's brief and settings, its harness list included, then lay the flags given over them; a `--harness` given replaces the whole list. A base job's copy is an ordinary job: its fork-base build is not copied |
| `--handoff-of JOB` | none | replace an unended fix job of the same round and stage from its newest `state: left` hand-off; the old job must be continuing or held after a run. The new job needs its own id and takes the old job's chain and waiters. `--again` does not copy this mark; a command job takes none. A queued job that needs only a new brief takes it with `queue replace` |
| `--declaration ID` | none | accepted for older callers with a warning, but not checked or kept; it stays unused, and the queue declares each run for the entry that takes it |
| `--urgent` | off | mark the job urgent: the pick takes it ahead of every job of its project, level, rank and group that is not urgent, a job of a build too; it orders the job only within its level and rank. An `--again` copy keeps the mark |
| `--level LEVEL` | the plain level | the urgency level of a job with no build: one of rounds' `[levels]` that runs and doesn't ask the operator (see "Urgency levels"). Needs rounds with its levels (`level-needs-rounds`); refused for a name rounds doesn't configure (`no-such-level`, the line listing each level and its doc), a level that runs `never` (`level-never`), one that asks (`level-asks`), and a job tied to a build, which takes its build's level (`level-of-build`). An `--again` copy keeps it, unless it is given a build of its own |
| `--rank N` | 0 | the job's rank within its level, -99 to 99 (`bad-rank`), higher first; only with a level, given or copied (`rank-without-level`) |
| `--no-reuse` | off | launch every run fresh: the job never forks a fork base or asks for one, and is never made to wait or end for one (below). It is a queue setting, not a launch row, so the job's rows are the same as without it; `queue show` names it. A command job takes none (`command-takes-no-reuse`) |
| `--base FILE` | none | fork the base built from this base brief, shared with every job of its work and model naming the same file (see "A base a job names"). A queue setting too, shown by `queue show`. Refused: a file that is missing, empty, not UTF-8 or too big for a brief (`no-base-brief`), beside `--no-reuse` (`base-without-reuse`), and on a command job (`command-takes-no-base-brief`). An `--again` copy keeps it; `--no-reuse` over the copy drops it |

### One fix job per build

A brief written by rounds carries a fixed line naming its round, stage and role. When
that role is `fix`, `queue add` allows at most one job for that round and stage that has
not ended. Waiting, held, launching, running and continuing fix jobs all count. A second
add is refused `fixer-in-queue`, names the job in the way and tells the lead either to
let it go on, replace it from a hand-off, remove it where its newest run left no
`state: left` hand-off, or wait for it to end. A fix job that waits and needs only a new
brief, with every open finding, takes it in its own row with `queue replace JOB
--brief-file FILE`, keeping its place and its waiters. This also means that
groups from a deliberately split fix are added one at a time; `--after` does not reserve
a later group while the earlier one remains in the queue.

`--handoff-of JOB` is the one replacement by a new job; `queue replace` changes a fix
job in its own row (see "Replacing a queued job"). JOB must be a fix job of the same round and
stage, must have finished a run and now be continuing or held, and its newest hand-off
must begin `state: left`. The new id must differ, and the new job takes no `--after JOB`
(`after-its-handoff`). In one store write, JOB ends `removed`
with reason `handed-off`, jobs waiting `--after JOB` wait after the replacement instead,
and the replacement keeps JOB's chain and hand-off path. Its first run starts from that
file when it remains; if the file has gone, the run starts without it and its launch
event records `handoff_missing`. A later run starts from it the same way while every run
before it ended rate-limited or with only a synthetic error. `queue show --json` exposes
the replacement's `handoff_of` setting. A failed add changes none of these jobs.

The guard reads only rounds' fixed line. A hand-written brief with no such line, a fix
started outside the queue, and command jobs are outside it. It keys a build by round and
stage, so an old unended fixer for a dropped build still blocks a later build of that
stage until it ends or is removed. Fix jobs already queued before this behavior was
installed are not changed; only later adds are checked.

### A round's step

With rounds installed, `run`, `preview` and `queue add` take `--round R --step S`
(the round's name and its step), and `--stage B<n>` for a stage's step, to launch a
round's step. rounds says where it runs: the build's worktree for a stage's step, the
round's folder for a round's own step. A typed place (`--cwd`, `--project`, `--scratch`, `--inbox`) is refused
(`round-cwd`). A typed `--model` wins; else the step's tier names the model for the
launch's harness in rounds' `[models]` table, and a tier with none is refused
(`no-tier-model`), naming the tier and the harness. The launch row records `round_step` (round, stage, step, role); a
replay leaves it out. The launcher writes nothing to rounds: the brief's first command,
`moxi rounds claim`, makes the session the step's holder.

A queued step's job takes the step's work and tells the round's lead unless `--work` or
`--notify` is given. `queue add` checks the tier against every harness the job may run
on, and the pick passes over an entry whose harness the tier has no model for. A round's
own step holds its folder alone (`--one-per folder`) unless `--one-per` is given. An
`--again` copy of a round step's job reads its step from rounds again, with the same
checks, and keeps the copied job's work and notify name. A command job takes none of the
three flags (`command-takes-no-round` and the like).

Refused: no rounds, or one without its read API interface 2 (`needs-rounds`); a round,
stage or step rounds doesn't know, or a build not commissioned or already finished, in
the first condition rounds names (`round-refused`); a step folder that is gone
(`no-worktree`).

Each tick also pulls round work: it reads rounds' list of steps marked `--queued` that
`moxi rounds next` reports ready, and adds a job for each one it hasn't queued, named
`<slug>-<stage>-<step>-<n>`, through `queue add`'s checks. A row is matched to its job by
its round, stage, step and brief digest, so an edited brief queues a new job and the same
one is never queued twice. A row with a `command` and no brief (a step rounds runs as a
command) is matched by its tip too: it adds a command job in the step's worktree, carrying
the round step and notifying the round's lead, and a new tip queues a new one. A row whose
tip can't be read, or whose command is empty, adds nothing. A build row rounds places in
the cloud (`place` `cloud`, with the `command` that sends it) adds that command as a
command job in the same way, carrying the build step, and no agent's job: its brief goes
to the cloud session, not to the job. It is matched by its placing too, so a placing that
goes back here takes the waiting command out and queues the agent's job, and the other
way round; one whose command is empty adds nothing. A build row with no `place`, which
is how rounds gives a build placed here or a rounds that places nothing, is an agent's
job as before. The command leaves the queue's command count at its first wait
(`queue.run_waits_max`), so a cloud build that waits for its session holds no place in
the count another command needs. While a job of the same
round, stage and step is launching, running or continuing, no second one is added, even
at a new tip. A job the pull made that has never run is removed once its row leaves the
list, and queued again if it comes back. One that waits after a run is removed only when
the list holds another row for its round, stage and step: a re-queued build whose step
reads done still has its work. A held job with runs, a running one and a job you queued
yourself stay. A replaced job is removed before its replacement is added.
A step `queue add` refuses queues nothing and stays queued in rounds: the refusal is a
`pull-refused` event, told once to the round's lead, and again only on a new code or a
new brief. A brief whose bytes changed after the step was marked is refused
`brief-changed`. Without rounds, or when its list can't be read, the tick adds and removes
nothing.

A job carrying a round step hands its end to rounds before anyone hears of it. The write
that ends it (`done`, `failed`, `removed`, or `continuing` after a run; a re-queue to
`waiting` and `queue release` are no end) marks it `drive_owed`, with the state, the run,
its launch and its start, and holds that write's notices. Each tick, after its checks
and before the pull, hands rounds every marked end through `drive_due` (interface 14),
with a `continuing` row for each earlier run of the job and the run's hand-off file when
there is one; it calls `drive_due` with no ends too. After the pull it releases each
driven end: the mark is dropped and the held notices are told, the run's end notice
classed again by rounds' `next_line` (a `done` end it needs nobody for is told to nobody,
anything else to the lead; a `failed` end goes to the lead when `next_line` needs a lead
or the operator or can't be read, with the chains held behind it). An end rounds puts
back stays marked for the next tick: a put-back for a lock or an error counts a try, at
most one a minute, one for `per-tick` none, and at the tenth try the notices go to the
lead with the reason. A marked job is never swept. Without rounds, or with a rounds that
doesn't offer `drive_due`, the notices go to the lead at the next tick, with the reason.
With rounds' drive switches off, a round job's notice still waits for the next tick, and
its round gets a `drive.ended` record; a job with no round step is told at once, as
before.

A cloud build's command ends as any job carrying a build step: exit 0 is `done`, handed
in by rounds' drive, and the stage's check follows as below; exit 75 queues the same job
again by the re-queue rule, telling nobody; any other exit is `failed`, which the drive
records, clearing the build's claim, and which is told to the job's notify name once.
Where the command's run log holds the line it prints when its project's cloud takes no
more builds (the line with `moxi rounds place PROJECT --cloud-open --record PTR`), the
job's notify name is told that line as printed, in a notice of its own, at a `done` end
rounds needs nobody for too.

A job whose round step is a stage's `build`, `verify-build` or `check` step (any role,
queued by you, the pull or a chain) and that ends `done` is read at the next tick, and so
are the two jobs the tick adds itself, the early job and the check job, at any end:
`done`, `failed` or `removed`. A reading asks rounds once (its read API interface 12,
`check_due`) whether the stage's check is due: the check step ready in `moxi rounds next`,
no run of any result at the tip, no whole check of the stage running or waiting anywhere
rounds can see (below), no worker record on the step, and, where the project's check table sets `wait_for_verdict`, a
verification that counts at the tip (`check-waits-verdict` otherwise, with `early` true
where the table's `precheck_before_verdict` names parts). It then writes one of:

- the check job, `moxi rounds check ROUND B<n> --if-due`, when the check is due, no job
  not ended arranges it (below), and no check job was
  queued at the tip before (`check-queued-at-tip`): at most one check job per tip;
- the early job, `moxi rounds check ROUND B<n> --if-due --early`, when a `build`-step
  job ended, the check waits for the verdict with `early` true, no job not ended carries
  the stage's check step and no early job was queued at the tip before. It runs only the
  early parts of the pre-check and never the check, and exits 0 when they pass;
- nothing yet, held, while another whole check of the stage at its tip runs or waits:
  rounds says one waits in the machine's check line or holds a place of its lock
  (`check-in-line`), was placed on a lane (`check-on-lane`), is asked, being sent or sent
  in a cloud session with no recorded end (`check-in-cloud`, for up to the project's
  `cloud_check.wait_s`), or drives the build (`check-driven`); or a job not ended carries
  the stage's check step (`job-checks-stage`) or runs `moxi rounds check ROUND B<n>`
  without `--early` (`job-runs-check`, read from its command, round step or not). The job
  keeps its mark with no try counted, gets one `check-held` event for each reason, which
  `queue show` lists, and is read again no sooner than a minute later. So the check that
  isn't queued is not forgotten: once the other ends with no result (cut, given up,
  unfinished, its job ended or removed), the next reading finds the check due and queues
  it; once it ends with a result, rounds' answer says so and nothing is queued;
- nothing, with the reason: rounds' own (`build-ended`, `check-passed-at-tip`,
  `check-failed-at-tip`, `check-not-ready`, `check-step-owned`,
  `check-waits-verdict`), or the queue's `check-queued-at-tip` or `no-worktree`;
- nothing yet, when the reading failed to read: rounds is not installed or lacks
  interface 12 (`no-rounds`), raised (`rounds-refused`), or read no tip where a job or a
  notice needs the tip's key (`no-tip`). The job keeps its mark and is read again no
  sooner than a minute later; at the tenth failed read the tick gives up, writes
  `check-not-queued` with the last reason and tells the round's lead, or the job's
  `--notify` name where the reading named no lead: `ROUND B<n>: JOB ended, but its check
  could not be read after 10 tries (REASON: DETAIL); moxi rounds next names the step`.

In a project that doesn't wait for a verdict the check job follows the build's end, and a
verification's end queues nothing more. Where it waits, the early job follows the build's
end and the check job the end that first finds the verdict counting: a verification's
that ended with a publishable verdict, or the early job's when it ends after that. A
verdict that comes to count with no job ending (a finding marked fixed by hand) is read at
the stage's next job end. Either job runs in the stage's worktree, with the round step
`{round, stage, step: "check"}`, `--one-per folder`, `--notify` the round's lead with
`--notify-on failed`, in a chain of its own; after an urgent job's end it is urgent too
and runs with `--first`. The check job, which runs with `--if-due`, is a check Moxi started
by itself: where its place would be this machine it takes none while another whole check,
of any build, holds a place of rounds' check lock, and says so in its waiting line; it
keeps its ticket and its turn, and checks you or an agent ask for start as they would
without it (see rounds' README, The machine's check lock). The ended job's chain ends and
is told as it would be without it.
The ended job gets one event: `check-queued`, naming the job added (with `early` true for
the early job), or `check-not-queued` with its reason, which `queue show` lists; a job
added also leaves a `check-key` event that keeps the tip's key while the ended job is
kept. A failed run already at the tip tells the round's lead once per tip
(`check-failed-at-tip`): `ROUND B<n>: its build ended, but the check at its tip TIP
failed (exit N): LOG` for a `build`-step job, `ROUND B<n>: JOB ended, ...` for any other,
or `was ended at its time limit` in place of `failed (exit N)` for a run that hit it. A
check-step job that ends `done` and finds no counting verdict at the tip
(`check-waits-verdict` or `check-not-ready`: the tip moved, or a finding was opened,
after it was queued) tells the lead once per tip: `ROUND B<n>: its check job JOB found
no counting verdict at TIP (REASON); the verification at this tip comes first: moxi
rounds next`. A check job that failed or was removed is not queued again at its tip; its
own end's notice tells the lead.

A chain that should wait on the check uses `--after` the check job `check-queued` names:
its job waits until that check has ended, then goes on whatever the end, since the check
job holds no job (after one that failed or was removed the job is told so once, and a
landing released this way is refused at the finish gate because no check has passed at
the tip; an `--again` copy belongs to whoever copied it and still holds its waiters). A
job `--after` the early job waits for it to end `done`, as after any job, so a
verification queued that way waits for the early parts to pass; one queued `--after` the
build stands nothing aside. A job without a round step is never read, and without rounds
at interface 12 nothing is queued.

### Command jobs

`--command -- ARGV` queues a command instead of an agent launch. Its program is resolved
at run time as the child sees it in `--cwd`: a relative program path and every relative
PATH entry start there, while a bare name still searches PATH. Its argv then runs with no
shell in `--cwd` (the folder where `queue add` runs by default). It needs no
brief, harness, model, effort, preset, target, add-dir, budget or declaration; giving one
is refused. Its work defaults to `command`. At most `queue.commands_max` command jobs run
at once (1 to 64, default 4); they take no room from rotation entries, and agent jobs take
no command room. With no `--wall-clock-s`, `queue.command_wall_clock_s` supplies the
bound (60 to 86400 seconds, default 14400). A program resolved as a Windows `.cmd` or
`.bat` file may take plain spaces in an argument, but a word containing `cmd.exe` syntax
is refused (`batch-argv`) because a batch file cannot preserve that argv safely; use an
`.exe`, or pass those words another way.

**The command count.** The jobs counted against `queue.commands_max` are the command
jobs running, less two kinds, each with a cap of its own that ships at 0:

- **A run waiting outside the count.** A command job's run carries its request id in
  `MOXI_LAUNCHER_QUEUE_RUN`. A process of that run may tell the queue, through the
  launcher's interface 8 (`leave_count`, `rejoin_count`, `end_count_wait`), that it waits
  on something before its work, such as another tool's lock or line. While fewer than
  `queue.run_waits_max` jobs wait outside the count, the job leaves it until the run asks
  to rejoin; past that cap it waits inside the count. A run that holds the place it will
  run in and is refused a rejoin wants in, and no new command job starts into the count
  while one does. When the count is full and a job waits inside it, a rejoining holder
  swaps with the oldest such job. A wait that ends without its work puts its job back in
  the count at once, past the cap if it is full; a mark whose process has ended is removed
  at the next tick.
- **A watcher.** `queue add --command --watcher -- ARGV` marks a command that only waits
  and reads (a file, a round's state, a CI run) and then ends; work that follows it goes
  in a job queued `--after` it. The queue can't see what a command does, so nothing
  enforces that. A watcher whose first start finds `queue.watchers_max` above 0 counts
  against that cap instead, until it ends, and waits `watchers-full` at it; one started
  while the cap is 0 counts as a command job until it ends. With no `--one-per`, a
  watcher holds no folder place and waits on none.

`queue list`'s `running:` line gives the counts (`3 of 8 in the command count (1
waiting), 2 of 4 waiting runs outside it, 1 of 2 watchers`, leaving out a part whose cap is
0), and each running command job's row and `queue show`'s `count:` line say where the job
stands. Its events are `left-count`, `stayed-counted` and `rejoined-count`.

The `queue` block names each lane's setup on its row (`setup project.codex-queue`), with
`Edit`, which opens that preset's side sheet on Home (`box/edit-preset/NAME` or
`box/edit-seat/NAME`); a lane that names none says `no setup`. A line under its Rotation
heading says that Home doesn't list a setup a lane uses, and that Listed set to Yes in it
lists it. `moxi launcher presets set rotation NAME` prints a line for each preset the save
took off the lists, with the command that keeps it there:

    $ moxi launcher presets set rotation codex preset=project.codex-queue
    rotation.codex: made
    project.codex-queue is no longer listed on Home, in the launch box or in All agents: a lane uses it. To keep it there: moxi launcher presets set project codex-queue listed=true

It prints one for each preset that is listed again, and so does `presets remove rotation
NAME`; a change that moves no list, such as `max_running`, prints neither. With `--json`
both are lists, `unlisted` and `listed_again`.

The `queue` block shows the same counts beside its Running heading (`6 of 8 in the count ·
3 of 8 waiting runs · 2 of 4 watchers`), leaving out the waiting runs or the watchers when
that cap is 0 and no job counts in it, while the first part always shows. Each running row
gives the words `queue list` prints on that job's row, and a `watcher` badge on a watcher.
A cap changed in the config alone shows at the next change in the queue or the next read.

A merge, check and finish are three jobs joined by `--after`:

    moxi launcher queue add --command --id mrg-x --cwd <worktree> --notify <lead> -- \
        moxi rounds merge-target moxi/x B1
    moxi launcher queue add --command --id chk-x --cwd <worktree> --after mrg-x --notify <lead> -- \
        moxi rounds check moxi/x B1
    moxi launcher queue add --command --id fin-x --cwd <worktree> --after chk-x --notify <lead> -- \
        moxi rounds finish moxi/x B1

`rounds merge-target` exits non-zero when a conflict or failed rebuild is left, so a
conflicting merge fails `mrg-x`, tells the lead and holds the check. `rounds check` exits
non-zero when the check fails, so `fin-x` waits with the failed dependency until someone
removes it and `chk-x` tells the lead. A clean chain needs no lead turn. The argv has no
shell interpretation for native executables, so a pipe or `&&` is passed as an ordinary
argument, not run as syntax. Batch files are refused when an argument contains such
syntax, as described above.

A job's settings are checked on every harness it may run on: each harness of its list,
or, for `any`, each harness with a rotation entry in rotation that takes its work. A
harness that lacks a row, refuses its value, cannot compose it at the target or cannot
enforce its run limit is skipped. When another harness can take all the settings, the job
is added with a warning naming each harness it will skip and why. When none can, the add
is refused naming each harness and what it cannot take. The add's checks of the
rotation's entries, of their wall-clock bounds and of a round step's tier models read
only the harnesses left.
`--preset` names one harness's preset, so it still takes a one-harness list.

    moxi launcher queue add --brief-file flake-hunt.md --harness claude,codex
    queued flake-hunt-1 (work build, harness claude, then codex); 3 ahead of it

An agent job needs an entry to run on: a rotation entry of the presets file, in rotation
or out of it, that takes its work on one of its harnesses (any entry, for `any`). With
none, `queue add` refuses it (`no-entry-accepts`), naming the entries that take the work
on another harness, or saying that none does; an `--again` copy is checked the same way.
When only entries out of rotation take it, the job is added with a warning that names
them (with `--json`, the `warnings` list), and it waits until one is back in rotation:

    moxi launcher queue add --brief-file merge-main.md --work merge --harness codex
    moxi launcher queue: no entry takes work merge on harness codex; it is taken by c1 (claude) [no-entry-accepts]

**Moving jobs to the front.** `queue first` puts the named waiting, held or continuing
jobs ahead of the others of their level, rank and group, in the order named: it orders
jobs within one level and rank, and moves none past another level. A continuation still
comes before every waiting job of its level and rank. In this example `cont-1` is continuing, `a`, `fix-typo-1`, `b`
and `flake-hunt-1` are waiting in added order, and `docs-pass-1` is held:

```console
$ moxi launcher queue first flake-hunt-1 fix-typo-1 docs-pass-1
moved first: flake-hunt-1 (position 2 of 5), fix-typo-1 (position 3 of 5), docs-pass-1 (held, no position)
$ moxi launcher queue first --clear fix-typo-1
fix-typo-1 back in added order (position 4 of 5)
```

The move writes an integer in the job's `first_rank` setting. A lower one comes first,
and each later move gets numbers below the ones already stored; `queue show` says where
the job stands among the jobs moved first that have not started (`moved first (2nd)`).
The move changes no other setting and reserves no entry or folder. A reason can still
hold a moved job while the pick walks on to the jobs behind it. A held job keeps its
place but has no position; after release, it returns where its place puts it. `--clear`
puts a job back in added order (`b was not moved first: left in added order` for one
that was not moved). `--again` copies no place.

**Urgent jobs.** `queue add --urgent` marks a job urgent, for a fix that must not wait
behind the rest (a build marked urgent in moxi rounds asks for its fix job this way).
Within its level, rank and group, continuing or waiting, the pick takes every urgent job
before any job that is not, and `queue first` still orders the urgent jobs among
themselves and the rest among themselves: a job moved first that is not urgent comes
after every urgent one. A continuation still comes before every waiting job of its level
and rank. The mark is the `urgent` setting, written at add and copied by `--again`;
nothing else sets or clears it, and it is the job's own: a job of a build takes it too,
and it moves the job past no job of a higher level or rank. A build marked urgent in
rounds before levels gives its jobs nothing: they walk at the plain level. `queue list`
and `queue show` say `urgent` for such a job.

The command refuses an unknown id (`no-job`), an id named twice (`named-twice`), a
launching or running job on a move (`not-waiting`), and an ended job (`ended`). A refusal
writes nothing for any job named. The rank needs no schema change. During an upgrade,
old and new launcher code can run side by side and lose, ignore or copy a job's place,
but it cannot lose or duplicate a run. Running `queue first` or `--clear` writes the
intended order again.

**Replacing a queued job.** `queue replace JOB` gives a waiting, held or continuing job a
new brief (`--brief-file FILE`), or a command job a new argv (`--command -- ARGV`), and
new settings, in its own row. The job keeps its id, `seq`, chain, place in the walk,
urgent mark, `queue first` rank, runs, state (a held job stays held, a continuing one
continuing), round step and every setting no flag names, and the jobs waiting `--after`
it keep waiting on it, since nothing moves. It takes every settings flag of `queue add`
(the table above, from `--harness` to `--base`, `--watcher` and `--after`): a flag given
replaces that setting, an `--after` given the whole list; a flag sets a setting and
clears none, so to drop a `--model`, an `--after` list or a mark such as `--keep-open`,
remove the job and add it again. The new job is checked as `queue add` checks one, on
the job as it would stand, with add's codes and warnings, and a refusal writes nothing. A
round step's job is not read from rounds again: its folder, step and tier stay. A new
brief or argv is always given: with neither, `no-brief` or `no-argv`.

```console
$ moxi launcher queue replace fix-typo-1 --brief-file fix-typo-v2.md --effort high
replaced fix-typo-1: kept place 3, chain fix-typo-1, 1 job(s) waiting after it
```

A held job prints `held, no place` in place of its place, and one the walk passes over (its
build parked, or its level unread, see "Urgency levels") `no place` and why. `--json` prints
the job's row, its `position` (null with no place), the ids `waiting_after` it, the settings `changed` and
any `warnings`. The job gets one event, `replaced`, naming who replaced it, the first
line of its old brief (a command job's old argv), the settings changed and whether
`--fresh` was given; nobody is told. A job that has run reads its last run's hand-off at
its next run beside the new brief, as a continuation does; `--fresh` starts that next run
from the brief alone, also when that run is launched again with its request id, and runs
after it read hand-offs as before. It also leaves out a hand-off a fix job took over with
`--handoff-of`. The runs stay counted, so a fix job's session cap still counts them.
`--fresh` is kept as the setting `fresh_after_runs`; a replace without it drops it.

`replace` works under the queue's lock, waiting for it as a run's waiter does
(`busy`, exit 75, with nothing written, when a tick holds it past that), and writes in
one store transaction that reads the other jobs again (for `fixer-in-queue` and
`after-cycle`) and the row as it is then: a row whose brief, settings or state changed
since its checks (a `queue first` rank aside, which is kept) is left unwritten, `busy`.
Its refusals:

| code | exit | when |
|---|---|---|
| `no-job` | 3 | no job holds the id |
| `job-ended` | 3 | the job has ended; `queue add --again JOB` makes a new one |
| `job-running` | 3 | the job is launching or running; `queue remove --end JOB` first, or wait |
| `replace-kind` | 2 | `--brief-file` on a command job, `--command` on an agent job, or a fork base's own build job |
| `replace-tie` | 3 | `--round`, `--stage` or `--step` that differ from the job's round step (or any of them on a job with none), or a new brief whose rounds line names another round or stage than the job's round step or its old brief's line: a job keeps its build |
| `after-its-own` | 3 | an `--after` that names the job itself, in any case |
| `after-cycle` | 3 | the new `--after` jobs, followed through their own `--after`, wait on the job: none would ever start (the refusal names the way round) |
| `replace-takes-no-id`, `-again`, `-handoff-of`, `-chain`, `-declaration`, `-urgent`, `-level`, `-rank` | 2 | a flag that is no setting of a queued job; the hint names what does it (`queue first JOB` moves a job ahead; a build's level belongs to rounds, `moxi rounds mark`; a job tied to no build is removed and added again with `--level`) |
| `fixer-in-queue` | 3 | the new brief makes the job a fix job of a build that has another fix job not ended |
| add's own | add's | `no-brief`, `no-argv`, `bad-value`, `needs-one-harness`, `no-entry-accepts`, `wall-clock-under-run-limit`, `no-tier-model`, `round-cwd`, `not-a-build-job`, `pre-merge-needs-git`, `pre-merge-git-unread`, `no-cwd`, a preset's or a base brief's refusals, `too-large` and the rest |

A new brief with no rounds line, on a job whose old brief had one, is taken with a warning
that the job is no longer read as a job of that build; `--pre-merge` on a job that has
run is kept with a warning that refs are merged only before a job's first run.

### Sharing between projects

The queue adds no places: each lane's free place goes to one project at a time. A lane is
a rotation entry, with its `max_running` places, or the command lane, with
`queue.commands_max`. A job counts as the project its work belongs to: its round's
project when it carries a round step (the round key's part before `/`), wherever it runs;
else the registered project of its folder (its held place, else its `--cwd`), read once
per tick for every such folder through projects' `for_paths` (projects' interface 2).
Every other job counts in one group, `(none)`: a job whose folder is in no registered
project, and every job outside a round while projects is not installed, too old to offer
`for_paths`, or its read fails or raises. A failed read stops neither the tick nor `queue
list`. A fork-base job counts for no project.

The pick merges the walk project by project. The jobs at a level that runs alone (`runs =
"alone"` in rounds' `[levels]`, critical as shipped) go first, whatever their project.
Then, by turns, the next job of the project with the fewest jobs running on every lane,
each job already placed counted as one more; a tie goes to the project whose next job has
waited longest: since its last run's end for a continuation or a job waiting again after
a run, else since its add. Inside a project the order is the walk's own (level, rank,
continuations first, the urgent mark, `queue first`, added order), so an urgent job, a job
put first and a job of any level that doesn't run alone go ahead of their own project's
jobs only: a low job of a project with fewer jobs running goes before another project's
normal one. With one project the order, and every pick, is the walk's own.

On a lane, a job passes a free place over, `share <entry>` (`share commands` on the
command lane), while another project has fewer jobs running on that lane and a job waiting
that the lane can take: continuing or waiting, not held, whose work the entry accepts and
whose harnesses include the entry's (any command job, on the command lane), and that the
walk has not already found unable to start there (its row refused, no model for its tier,
no room, a backoff, the memory gate). A job at a level that runs alone is never passed
over. After the walk, the jobs passed over only for that are walked again, without the jobs
that were walked and could not start, until a pass changes nothing more, so a place is not
left empty because the project ahead could not use it. A job that waits on `share` past
`queue.stall_notice_minutes` is told as a stall, as any long wait is: the lane is too
small for the projects that use it. Nothing is ended to make a place, and nothing is
configured.

`queue list` shows the merged order, the one the pick walks, with its positions; each
waiting row names its project before its reason, and `--json` adds `project` (null for a
fork base). A job not walked (held, parked, or its level unread) is listed with its
project's next walked job. `queue show`'s and `replace`'s place, `queue first`'s positions
and `queue add`'s count of the jobs ahead follow the same order:

    moxi launcher queue list
    ...
    waiting:
      b-1  waiting, position 1 of 3, work build, harness claude, project beta
      a-2  waiting, position 2 of 3, work build, harness claude, project alpha: full a1
      a-3  waiting, position 3 of 3, work build, harness claude, project alpha: full a1

### Urgency levels

With rounds installed and offering its levels (its read API interface 11), the queue
walks its jobs by urgency level. The levels are rounds' configuration, `[levels]`: each
declares its order, whether it runs, which one is plain and whether it asks the operator;
the launcher reads no level's name to decide anything. A job is tied to a build by the
round and stage of the round step its settings hold, whatever added it (`queue add
--round R --stage B<n> --step S`, the tick's pull, or the check the tick queues after a
build); a round's own step, with no stage, ties to nothing. A tied job not yet started
stands at its build's level and rank, as rounds reads them now: the plain level at rank
0 for a build with none, or one marked urgent before levels. A job with no build stands
at its `--level` (rank `--rank`), else at the plain level; a stored `--level` that rounds
no longer configures, or that now runs `never`, walks at the plain level with rank 0, and
`queue show` says so.

The pick walks the continuing and waiting jobs together: by the level's order, then the
rank, higher first, then continuations before waiting jobs, then the job's own urgent
mark, then `queue first`, then added order. So a waiting job of a critical build is taken
before a continuing job of a normal one, and a job of a low build after every normal job,
also one added later. With no level on any build and none on any job, the walk is the
one before levels. `queue list`, `queue show`, `queue first` and `queue add`'s count of
the jobs ahead read the same levels as the pick:

    moxi launcher queue list
    ...
    waiting:
      fix-b2  waiting, critical, position 1 of 3, work fix, harness claude, project moxi
      docs-pass-1  continuing, position 2 of 3, work build, harness claude, project moxi
      tidy  waiting, low/2, position 3 of 3, work build, harness claude, project moxi
      b4-build  waiting, no position, work build, harness claude, project moxi: moxi/x B4 is at level parked

A row names its level after the state where there is something to say: the name, and
`/N` for a rank that isn't 0; nothing for the plain level at rank 0. `--json` adds
`level`, `rank` and `level_read` to each waiting row; `queue show` adds a `level:` line
(`level: critical, rank 2 (build moxi/x B2)`, or `(from the add; not tied to a build)`)
and the same keys.

A job of a build whose level runs `never` (as the level declared when it was given to
the build, whatever the config says now) is not picked: it keeps its state, `waiting` or
`continuing`, and its folder, has no position, is told no stall, and ends no fork base.
The tick drops its stored wait reason and wait clocks, so nothing stale shows and its
stall clock starts anew. A job held by hand stays held at any level. The pull is not
moved by a level: the build's queued step stays listed, so its job is neither removed nor
added again. The first tick after the build has another level walks the job at its new
place; `queue add` says when the build of a job it adds is parked.

Each tick reads the levels once, after the pull and the checks have added their jobs,
and asks each round once, for every stage its open jobs are tied to. When a round can't
be read (whatever rounds raises: a round it doesn't know, a folder that is away, a log it
can't read), the tick picks none of that round's jobs, starts nothing that could be
parked, and goes on with the rest; the jobs keep their places, and `queue list` shows
`level unread`. When rounds' levels themselves can't be read, every job tied to a build
waits so, and the jobs with no build walk as without rounds. Each cause, the round (or
the levels) and the error's kind, is written once as a `levels-unread` event and told
once to the queue owner, until the sweep takes the event; the first tick that can read
the levels walks the jobs again.

A run's wall-clock bound is always above its run limit, so turns refuses a turn's tool
calls before the waiter ends the run. Each side is the job's own where it sets it
(`--wall-clock-s`; `--run-limit-s`, or its `--preset`'s `run_limit_s`), else the entry's
(`wall_clock_s`; its preset's `run_limit_s`). A job that sets a side and fails the pair on
an entry in rotation it may run on is refused at add, naming the entry
(`wall-clock-under-run-limit`). An entry whose own pair fails is only warned of, by
`presets check` and each tick: a job that sets no side of its own is passed over on it
(`row-refused <entry>: run_limit_s`), and one with its own larger `--wall-clock-s` runs
there.

A queued slot run is exited by its waiter, with `moxi launcher exit-session`, once its
first turn has ended, turns counts no agent it started still running (a subagent, or on
Codex a background terminal; an unread count holds it too), and the session reads quiet;
a held exit is tried again every 30 seconds. A plain harness's run is read from the harness's own record through sessions
instead: the waiter exits it only when two reads 30 seconds apart both show its last
turn ended, with no background command still to come back and the same last record and
tracking links. A plain run whose record can't be read that way, and a row with no start
time, are read
not at all and run to their wall clock. With `--keep-open` it stays open until someone ends it (the person or the agent
in it, `moxi launcher exit-session`, or `queue remove --end`), and so does a slot run
turns can't reach. Its wall-clock bound ends it either way, and a kept-open run that wrote
`state: done` settles `done` there. While it runs, its job holds its folder and a job
`--after` it waits. A queued slot run whose harness draws a held screen mid-run (agy's
file-access card or any other question card) is marked held in `queue list` and told to
its notify name once per showing. A general agy card's notice quotes its question; the
file-access card keeps its screen-name notice. The waiter presses nothing. A showing
nobody answers within `queue.held_screen_end_s` (30 minutes by default; 0 only tells)
is ended by its waiter and the job fails `held-screen`, naming the screen, never later
than its wall clock; the held notice and `queue list` name that end time while it is
still to come. Agy's quota card is different: the waiter reads its reset — a `Resets in`
duration on the 1.5.x card, or a clock time such as `Resets 10:47 PM.` on agy 1.6.0's
card, read as that time's next occurrence in the machine's local zone, with `today at`
before it read the same way and `tomorrow at` (`Resets tomorrow at 1:24 AM.`) as that
time on the next calendar day there — records that
the run's harness and account have no room until then, sends one notice quoting the
card's own first sentence and ends the run, pressing nothing in 1.6.0's picker below
the input box. Before it records, the waiter asks usage once for that account's
Antigravity limits; usage runs `agy usage` for it when a read is due by its own settings,
and answers from its stored readings otherwise. A used-up window whose reset is within
5 minutes of the card's gives the hold its exact time. When the card's reset cannot be
parsed, the used-up window that resets first gives it. Without an answer from usage the
card's own reset holds, and a reset nobody can read holds room for 24 hours. The notice
and the event's `reset_from` (`agy-usage`, `card` or `fallback`) say which it was. Usage
is never asked twice for one run's card, nor on a schedule. The tick applies that hold to
every rotation entry for the same harness and account before it asks usage, and `queue
list` prints when room is expected.

Every queued run gets its own hand-off destination under the launcher's state directory,
`queue/<job>/<run>.md`, and reads only what that run wrote there: the tick clears the
file before the run launches (on a job's first run, the job's whole folder, so a job
given an ended or swept job's id never reads that job's files), and the sweep removes
the folders of the jobs it deletes. A folder that can't be made fails that job
`handoff-folder`. The first line is read as UTF-8, with or without a byte-order mark. The
first turn names it through the general `handoff_to` launch
row and says its first line is `state: left`, `state: blocked: <why>`, or `state: done`.
It also says what done means: `state: done` once this job's own brief is carried out (a
check is done once its report is written, whatever it found; what it leaves open is for
whoever asked for it), and `state: left` only for work the job's own brief still asks of
it, which a fresh run could pick up. A run that carries the last run's hand-off is also
told that if the last run already finished the job's brief, whatever its hand-off says, it
writes `state: done` and returns.
A run that carries a hand-off and whose launch is refused for a size past a limit (the
launch log's 64 KiB cap, or the system's limit for a command line, `too-long`) is
launched once more with the hand-off given by its path: one line that names the file and
says to read it first, in place of its text; its run records `handoff_by_path`. If that
is still past a limit, the job is held, not failed: the run that never launched is
dropped, the reason names both refusals' sizes, and the job's lead is told. Shorten its
brief with `queue replace JOB --brief-file FILE`, then `queue release JOB` lets it go on.
A first run whose brief alone is too long is refused and fails as before, and a launch
within the limits carries the hand-off's text as before.
For Antigravity, the destination's folder is also passed once as `--add-dir`, so agy can
write the file without asking about a path outside its worktree.
`blocked` fails and is told before any exit-status outcome; `left` continues after a
completed turn, while an ordinary nonzero exit fails. Three unasked hand-offs in a row
from runs that made no progress fail `hand-off-loop`, and the notice names the three
hand-off files, so a lead reads them first. A build job's run (a build or fix brief with a
`--hand-in-root` of its own, as below) made progress when the tree of its folder's HEAD at
its end is a tree none of the job's runs started on or left: an empty commit, an amend
that keeps the tree, a revert, a reset to an earlier tree and uncommitted work are no
progress, and a run that commits real work or merges something new in made progress.
Every other job's run made progress when it made a commit. A run's commits are those on the
first-parent line from the HEAD it started on to the HEAD it ended on in the job's
folder, read when it ends. A run that made one or more breaks the row, as a hand-off the
queue asked for does, so a sliced build that commits a slice per run never loops; a run
whose commits can't be read (a folder outside git, no starting HEAD, a failed read)
counts, since no evidence of work is not work. The line is the folder's, not the
session's: a commit another session makes in the job's folder during the run, or a
fast-forward pull there, counts as the run's and breaks the row too. A continuation is a
fresh launch with the original brief, the last run's hand-off when it wrote one, a new
destination, and a new declaration for the entry that takes it.

Every queued Claude run, and every run of a `--work build` job on any harness, is meant
to get two context marks from usage: a notice at `1x` of the run's own restart point and
the harness's queue stop: `2.5x` for Codex, `1.5x` for every other harness. The queue picks
them from the entry's harness and the job's
work alone, never from words in the brief, and types them over any preset, so a preset
can't move them. A run gets them only where every part of the path is installed: usage
with interface 9, turns with interface 2, a harness catalog that offers `warn_at` and
`stop_at`, and usage reading that harness's sessions. Otherwise the same run launches on
the same entry with neither mark, and records what was missing as `marks_missing`
(`usage is not installed`, `turns lacks interface 2`, `grok's catalog offers no warn_at`,
`usage reads no <harness> sessions`). `queue show` prints it as a known unbounded-run gap;
it never holds, refuses or moves the job. Today a Grok build runs unmarked this way, as
does any Claude run on an install without usage or turns. A Codex run whose work is not
`build` is not meant to get marks.

An OpenCode build also needs turns' OpenCode host and the placed turns plugin to report
both the pre-tool and after-tool points for the run's resolved profile environment. If
either point is missing, the run is unmarked and its `marks_missing` line names the gap
and says to run `moxi install turns`. The tick makes this choice when it picks the run. If
a launch is lost before it starts and the tick tries the same request again, it reuses
the stored choice instead of inspecting a newer plugin copy.

A marked run's first turn says: when the 1x notice arrives, finish the current unit and
commit it; for a build slice the unit is the whole slice, so if it can't be finished
before the queue stop, commit nothing. Commit once means once in that run: when an earlier
run of the job already committed, it makes a new commit on top or amends that commit. It
never amends, rebases or drops a commit that was on the branch before the job began,
because a job that loses one fails. The run writes
`state: done` when the job's own brief is carried out (a check once its report is
written), or `state: left` with done, left and where when the stop ends it with work its
own brief still asks of it. Its stop is the queue's: the launch stamps the mark
(`MOXI_USAGE_STOP_AT`), the way out `queue` (`MOXI_USAGE_STOP_WAY_OUT`) and the run's own
absolute hand-off file (`MOXI_USAGE_STOP_HANDOFF`), and needs no slot and no
`recycle_at_limit = relaunch`. When the marked job belongs to a round, the launch also
stamps that round's existing folder (`MOXI_USAGE_STOP_ROOT`) where usage offers interface
11. An explicit `--round` identifies it; otherwise the launcher reads the fixed line of a
rounds-written brief, and stamps nothing unless rounds confirms the folder. A
`--hand-in-root` the job carries decides over both. What the
stopped run is told and may still do is usage's
(usage's README, "The stop").

A build job's run (a build or fix brief with a `--hand-in-root` of its own, not added with
`--keep-open`) that ends a turn past its notice mark with no state on its hand-off file's
first line has that Stop held once, through turns' `stop` listeners: the launcher answers
"Write your hand-off to <path> before you stop: its first line is `state: left` (or
`state: done`), then done, left and where.", naming the run's own file. A later turn's
Stop is held again while the file still names no state; the second try of the same Stop
goes through. The mark counts as passed once the notice or the queue stop fired for the
session, else when usage's record of the run holds a request at the notice mark. No other
run's Stop is held, and a session started from inside the run gets nothing.

The tick reads which marks fired through usage interface 9, under the launch row's own
environment, counting a mark only when it fired between the row's start and the run's
end. A finished run is `done` whether or not its notice fired, and spends nothing. Only
the stop makes a run continue on its own: with no hand-off written, a run whose stop
fired continues (`context-stop`), and a `state: left` after either mark fired continues
as `left`. Each such continuation records `context_handoff` (`notice_at`, `stop_at`) and
spends one of `queue.context_handoffs` (1 to 20, default 3), a total across the job that
other outcomes in between don't reset; the one that reaches it fails the job
`context-handoff-loop`. A fix or build job, read from the role in the rounds fixed line of
its brief, spends one only for a run with no known commit. A run that committed records
`spent: false` on that `context_handoff` and the count leaves it out; the job is told
that it was not spent. A record with no `spent` key counts, and every other job spends
on each such continuation. A build job's run reads progress by its trees instead: it
spends one only when both the tree of its HEAD and its work tree are ones the job's runs
started on or left, or can't be read (outside git, no starting HEAD, a read that fails
or takes over 2 seconds). The work tree is what the folder holds, read by content:
work left uncommitted counts, so does more work in a file already changed, an untracked
file counts and an ignored one doesn't, and a run that leaves the work tree as an
earlier run left it made none. The queue reads it at the run's launch and at its end
through a second index file outside the folder, so the folder's index, refs and files
stay as they were; the blobs and trees it hashes stay in the repository's objects,
reachable from no ref, until git's `gc` prunes them. A work tree that can't be read is
no progress by itself, and the HEAD's tree still decides. The run records `start_tree`,
`end_tree`, `start_work_tree`, `end_work_tree` and `progress`, which `queue show`
prints; a run whose launch recorded no `start_work_tree` is read by its HEAD's tree
alone, a run recorded without `progress` is read by its commits, and the first run's
starting HEAD still gives the job's first tree. A fix job also runs at most 10 sessions in total: a run that
would continue it after its 10th, whatever that run ended with, fails the job
`session-cap`, told with the run's reason and its hand-off file when it wrote one, and
jobs bound `--after` it are held as after any failure. A 10th run that ends the job ends
it as any run does. A build job's runs are bounded by `queue.marked_runs` (default 0,
no bound; at most 100): a run that would continue the job, or leave it waiting, once it
has had that many runs fails it `marked-run-bound`, told with the count, how the last run
ended and its hand-off file when it wrote one, and jobs bound `--after` it are held. Every
run counts, whatever it did: a cut-off, a rate-limited or a lost run too. A run that ends
the job ends it as any run does, and a lower bound comes before a fix job's 10. With the
bound at 0, a build job whose every run makes progress goes on with no bound on its
runs, each run bounded only by its own wall clock. A `state: done` hand-off is `done`
whatever fired. Off-branch, removal, a turn's failure or rate limit, a lost run, the
wall-clock bound and `blocked` settle as before the marks are read. An unverified
`state: left` keeps the three-in-a-row `hand-off-loop` behavior, where a run that made
progress breaks the row. The next run is a fresh session, or a fresh fork of its clean
fork base, with the last hand-off when one was written, and gets its own marks from its
own restart point; a stopped session is never resumed. A fork base whose run would
continue fails `base-not-done`, as before.

**A build job's run past its stop.** A build job is a queued agent job whose brief's
rounds line names the role build or fix and that carries a `--hand-in-root` of its own;
the round folder the tick stamps by itself makes no job one. Once such a run is past its
stop it may only hand in, and its waiter ends it when it stops doing so: every minute the
waiter reads whether the run is latched (a marked run's queue stop, as the tick reads
which marks fired), and from then on usage's reading of its hand-in steps (usage's
`hand_in`: listed tests, `moxi rounds check` where listed, a commit, `.md` notes in its
hand-in roots, comms). A step that runs within its own limit (a `timeout` or
`--timeout-s` in its words, else the grace) holds the clock; one whose result never comes
counts as ended at its start plus its limit. Once the run has gone
`queue.stop_grace_minutes` (1 to 120, default 10, read at each poll) since the later of
the latch and the end of its last hand-in step, the waiter ends its process tree with the
same tree ender as at the wall clock, and the `ended` event carries the cause
`stop-idle` and `stop_end` (when, the latch's time, the idle seconds, the grace, and
whether a hand-off was written for it). It never ends a run of any other job, a slot run
added with `--keep-open`, a run that is not latched, or a run whose hand-in usage can't
see (a record with no tool calls, a Muse or Grok run, a usage without interface 11): its
wall clock stays its bound, and the waiter says why once in the run log. A reading that
fails is one line in the run log and ends nothing. When the run wrote no hand-off, or one
whose first line names no state, the waiter writes it one before the `ended` event:
`state: left`, that the queue ended it and that it wrote none, its folder's HEAD and
whether its tree was clean; text the file held follows under a line that says the run
wrote it. Such an end settles by the hand-off like any other, with no completed turn
needed: `blocked` fails the job, `done` ends it done, `left` continues it `left`,
as a context end, a mark fired or not: it spends `queue.context_handoffs` when it made no
progress, records `stop_idle` on its `context_handoff`, and never counts toward the
`hand-off-loop`; the notify name is told how many minutes after its last
hand-in step the queue ended it. At the wall clock the waiter of a latched build run
reads the hand-in once more, and the `ended` event and the run carry `in_hand_in`: true
when a step was open or the idle time was under the grace. It is a wall-clock cut-off as
any. A build job's run that gets no marks records those a marked run on its harness would
have had (`outside_marks`, beside `marks_missing`, never `marks`), and where usage can
see its hand-in its waiter reads its record from outside instead: the run counts as
latched from the first poll at which a request is at or past that hard mark, or a
main-loop compaction's own count before it is at or past the 1x mark's tokens (one with
no count, once an earlier poll read the run past 1x). A run whose row names no session
(`codex exec`) is looked for among the sessions under its own root that started at or
after its process and name its folder; none or more than one starts no clock. While
`queue.no_notice_text` is on (default off), such an unmarked run's first turn is told to
rewrite its hand-off file after each step of its slice, so it can end at any point
without losing work.

In a git repository each run records the HEAD it ended on and its commits: the
first-parent line from the HEAD it started on, so a merge it made counts once and a
commit made before a hand-off is not counted again by the next run. A run that rewrote
commits an earlier run of the job made (`rewrote`) records the job's commits as the branch
now holds them, and the job's count starts again there. `queue show` prints
`commits: N` with the short ids. One job is meant to make one commit: when a job first
settles `done` with none or more than one, its notify name is told once, with the count
and the ids. A job whose brief carries rounds' fixed line with role build or fix commits
once for each slice, so it is told only when it made none. A check or a judge never
commits: a job whose fixed line has role check or judge, or, with no fixed line, whose
round step's own role is check, checker or judge, is told only when it made one or more,
"where none is expected". The
count is only reported,
with one exception: a `--work build` job (a fork base's build included) that would end
`done` with no commit fails `background-stopped` when its last run's log says the harness
stopped background work still running at the run's end. Its notice quotes the line and counts the uncommitted paths, and jobs waiting
with `--after` stay waiting. Only a harness whose catalog names that line
(`background_stop_line`) is read so; today that is Muse.

What a job leaves uncommitted is read the same way. At a job's first run, before any
`--pre-merge`, the queue reads `git --no-optional-locks status --porcelain` in the run's
folder and records the count as the job's baseline (`dirty_at_start`), which every later
run of the job carries; a command job and a folder outside git record none. At the end
of each run of a job whose baseline is 0, it reads the status again and records
`uncommitted`, the count of changed and untracked paths and the first five. When the job
ends `done` with that count above zero, its notify name is told once: `queue: <chain>:
<job> ended done with N uncommitted paths in <folder> (first: ...)`, since its next job
reads the branch without them. The count is what is uncommitted at the end that was
clean at the job's start, which may include edits another session made in the same
checkout meanwhile. A job whose folder was dirty at its start is not read again; any
other end, and a status read that fails, sends nothing. The notice never changes the
job's state and holds nothing.

A headless queue run's session ends when its turn ends, and every shell, Monitor or
subagent it still runs dies with it. Every headless run, marked or not, of any harness,
is stamped with its job id, `MOXI_LAUNCHER_QUEUE_JOB`; a run in a slot is not. The
stamp is one of the launcher's session stamps, so a launch made from inside a queue
session drops it, and no session the launcher starts outside the queue has it. In a
stamped session the queue-foreground guard, `launcher.queue-foreground`, a turns guard
on Claude Code's `Bash`, `PowerShell`, `Monitor`, `Agent` and `Task` (main loop and
subagents), refuses a `Bash` or `PowerShell` call with `run_in_background` true, every
`Monitor`, and an `Agent` or `Task` call unless `run_in_background` is false, since
Claude Code runs a subagent in the background when the field is left out. Each refusal
says what to do instead: run the command in the foreground with a longer timeout or in
shorter runs; poll a moved command's output file in a foreground loop; start the
subagent with `run_in_background` false. It assumes a Claude Code whose subagent tool
takes `run_in_background` (2.1.337 does); on one without the field, every subagent call
in a queue session is refused. The guard runs where the session's environment holds the
stamp and the setting `foreground_guard.enabled` (on by default) isn't false, read at
each session's start; its judge also requires the stamp in the call's environment, so
naming it on turns' `guards.run` turns it on nowhere else. A break lets the call run.
Codex's shell call has no background flag, so Codex runs are not guarded. Other ways to
start work a headless run loses are not guarded either: Claude Code's `Workflow` tool, a
`Skill` that runs in a background subagent, an `Agent` with `isolation: "remote"`, and a
shell's own `&`, `nohup` or `setsid`; the worktree notice above catches what they leave
uncommitted.

Before a queued Claude launch adds `--exclude-dynamic-system-prompt-sections`, the
launcher reads that installed `claude` executable's `--help`. It caches the answer per
tick process for that binary, but only from a read that exits 0 with output. If the read
fails (no command, an error, a timeout, a nonzero exit or no output), the next request
tries again. The launch row records `stable_prefix = true` when the flag is present and
`false` when it is absent. Without the flag, the run still starts fresh, with no flag,
but it cannot serve as or reuse a queue base, fork, or chain.

### Fork bases

A fork base is a Claude session that has done the reading every job of one kind of work
in one repository shares. Jobs of that work fork it instead of starting fresh, so each
reads the shared part from the prompt cache. It is off unless a rotation entry has a
`fork_base` table, and Moxi ships none:

    [[rotation.claude.fork_base]]
    work = "check"
    repo = "/home/you/work/site"
    ref = "refs/heads/main"
    brief_file = "/home/you/briefs/check-base.md"
    inputs = ["/home/you/work/site/AGENTS.md", "/home/you/briefs/check-rule.md"]
    model = "opus"
    builds_per_day = 8

Only an in-rotation Claude entry with the `headless` target takes a table
(`fork-base-entry`). `work` must be one the entry accepts; `repo` a readable folder, the
base's own place; `brief_file` and each input readable files; `ref` a ref that names a
commit in `repo` (`fork-base-ref`); `builds_per_day` 1 to 96 (default 8). A table has no
count of jobs and
no age: `min_jobs` and `max_age_s`, which older launchers took, are each warned as ignored
(`fork-base-ignored`), whatever their value, and neither is kept or used. A table written
wrong refuses its entry. A
folder, file or ref that can't be read now (moved, removed, or a git read that fails) is
a warning (`fork-base-unreadable`, `fork-base-ref`): the entry keeps its work, the
table's jobs start fresh naming why, and the tick's output says so. The brief holds only the reading and setup
common to every job of that work; the queue appends the inputs to read and the ask to
write `state: done`.

`model` is optional. When present, it is checked as a launch's model and the base job
runs on it. Write the value exactly as the jobs write it. An alias such as `opus` and a
full model id are different values on purpose. An entry may have several tables for one
repository and work when their `model` values differ. Repeating one model, or repeating a
table with no model, is refused (`fork-base-twice`). A missing model counts as its own
value.

A job uses a base only of its own entry, work, repository and resolved model. Of the
tables in file order, the first whose base resolves to the job's model serves it. If none
fits, the job starts fresh and names `model`. A table with no model resolves as it did
before this key existed. If that table and a later model table both resolve to the same
model, the first serves every matching job, so the second base is never built.

Sibling worktrees count as one repository, matched by their Git common directory (by file
identity where the system gives one, else
by real path, without case on Windows and macOS). No job ever waits for a base: when the
walk gives a job such an entry, the job launches in that tick, and:

- starts fresh with `--no-reuse`, while the installed Claude Code lacks
  `--exclude-dynamic-system-prompt-sections`, while usage interface 8 or turns is
  missing (a fork needs its context warning), while cache is not installed or its
  interface can't be loaded (no base could ever be shown warm, so none is built), in
  another repository, or when a row it
  would launch differs from the base's (its own `--model`, `--effort`, `--add-dir`,
  preset and the like; brief, folder, hand-off, posture, warning, budget and name are the
  job's own and may differ). The entry's `usage_account` counts as such a row: a base
  built under one account is not forked under another. None of these asks for a base;
- forks an eligible base: the run is the job's own request, with its own request id,
  bound, hand-off file, warning and settle, and records `fork_of` and its own
  `session_id`. A fork the launcher refuses (`reuse-mismatch`,
  `headless-fork-claude-only`) launches the same run fresh;
- starts fresh while a base job builds (`its base is building`), while the entry's own
  `wall_clock_s` is at or under the run limit its preset gives (a base job, with no bound
  of its own, would be passed over there: `its base can't run on <entry>`), while the
  build budget is spent or the generation is latched (below), or in the 60 seconds after
  a failed build (300 after a second failure in a row). None of these changes what is
  asked;
- otherwise starts fresh and asks for a base: `no base yet`, or after a base that
  expired, is out of date, failed or was displaced. A ready base found not eligible is
  recorded `expired` there, with why, and the tick's output says so.

A job that starts fresh under a table records why on its run as `fresh_because`. A
continuation forks the base again, with the prior hand-off; it never resumes the session
it ran in. No count of waiting jobs decides anything.

A base is built only in a lane no job needs. The queue keeps one ask per entry, work,
repository, table model and named base file: the first asking job and its notify name,
and the latest cause (`first`, `expiry`, `generation`, `retry`). A base job counts
against its entry while it launches
or runs, or while it waits and the tick's read of presets.toml shows that entry accepts it
(the entry is there, takes its work and keeps its table); at most one base counts per
entry, for any of its tables. After every other job has been tried, the tick's base-only
pass ends each waiting base job the read shows no entry accepts: `removed`
(`no-entry-accepts <work>`), its build `displaced` with that why, its asker told; so does
one whose entry's `wall_clock_s` has come to sit at or under its preset's run limit
(`row-refused <entry>: run_limit_s`). That is no failed build, so it adds nothing to the
failure wait or the latch. It then makes one base job for an ask when no base counts for
its entry, the entry has a free lane, no build of that base is waiting or running, the
entry's wall-clock bound is above its preset's run limit, the generation is not latched,
the failure wait is over and the budget has room; otherwise the ask waits for a later
tick. A tick
that can't read presets.toml (not TOML, not valid, or missing) ends, counts and builds no
base, and reads no ended build: base jobs wait as ordinary jobs wait. A second base job
waiting on an entry where another counts (one released by hand) waits
`entry-has-base <entry>`. The base job is an
ordinary queue job: `work` the table's, folder `repo`, the base brief, actor `queue`, its
notices to the asking job's notify name, the table's model when present, and no preset,
effort, folders, budget, declaration or bound of its own. It walks only its own entry,
after every ordinary job, in added order, and passes
room, lane backoff, `max_running` and the folder gate (a job in `repo` itself makes it
wait `folder-busy`; point `repo` at a worktree of its own to avoid that). Wrap marks and
a switch-off never ask it to wrap up; it finishes its short run without a wrap steer. It
never continues: a run that would continue fails `base-not-done`. Its build is ready when it
ends `done` and the base is eligible; one already out of date as it ends is `expired`;
any other end fails the build.

A base never holds a lane or a place against a job. Before the ordinary walk, each tick
walks the waiting and continuing jobs in queue order as if no base job held a lane or a
place (harness order, `accepts`, row refusal, lane backoff and room all apply, and the
jobs walked before it count). When a job would take an entry whose lanes a launching or
running base job fills, or a place one holds, that base is displaced: its build is
recorded `displaced` and its job `removed` (`displaced`) at once, so it stops counting
toward `max_running` and the folder gate even while its process dies; its run is ended
(a base still launching is cancelled before its harness starts); the job is told which
base run was ended for it; and the base is asked for again, built at a later tick's idle
lane. The job then launches in the same tick. An end that fails is printed as a base
cleanup problem and gives the base nothing back. With spare lanes and its own place, a
base runs beside ordinary jobs. With `max_running = 1`, a base started in an idle tick
is displaced by the first job queued after it, which launches at the next tick and never
waits `full`.

A base is eligible while its session resolves, the ref still names the commit it read,
its brief and inputs are unchanged (SHA-256 over the brief and each input's path and
bytes), its resolved rows are unchanged, and cache reads it `warm`. A fork's first request reads
the base's whole prompt from the provider's cache, and that read keeps the prompt cached
for the next fork, so a base stays warm while its forks run. Cache therefore reads the
base session and each of its live forks, each under its own launch's Claude config
directory, and the newest request among them decides. A live fork is a queue run that
forked this build and whose session still resolves, running or ended. A fork cache can't
read a clock for is passed over; with no clock at all, the base's own reading decides.
A warm fork never keeps a base whose commit, inputs or rows changed: those checks come
first. A `warm` reading is eligible at any age; `cold`,
`unknown`, `fresh`, `no-cache`, a reading that fails or has no clock all count as cold,
and no age stands in for a reading. A changed commit, inputs or rows starts a new
generation; a cold reading is expiry. Neither is a failure. A build that cache can't read
`warm` as it ends is a failed build, so the failure waits and the latch below apply to it.

Every build, for any cause, spends one of the table's `builds_per_day` in any 24 hours,
a displaced one too; a spent budget sends matching jobs fresh, told once per window with
the builds by cause and when the oldest leaves it. Three failed builds of one generation
in a row latch it: its jobs start fresh until its commit, inputs or rows change, and the
job that asked for the last build is told once. A success or an expiry ends a run of
failures; a displaced build neither adds to one nor ends it.

**A base a job names.** `queue add --base FILE` gives a job a base of its own choosing:
a brief holding what a set of jobs all read first, and no task, such as the base brief
`moxi rounds brief` writes for a stage's slices. Every job of one work and model that
names the file forks one base, and so does each continuation; jobs naming different files
never share one. All the rules above hold, with these differences:

- the file's bytes (their SHA-256) decide which base it is, wherever the file lies. The
  queue reads it at each tick, so editing it gives its jobs a new base. While it can't be
  used, its jobs start fresh, naming why;
- the entry still needs a `fork_base` table for the job's work, repository and resolved
  model, which gives the base its folder and its `builds_per_day`, spent together by that
  table's own base and every named one using it. On an entry with no table for the job's
  work, the job starts fresh with `no-fork-base-table`;
- the base's brief is the file and the ask to write `state: done`. The table's
  `brief_file`, `inputs` and `ref` are not read for it, so no commit puts it out of date;
  only a change in its resolved rows does;
- an ask for it is dropped once no unfinished job names the file.

A job that names no base forks the table's own.

**The paired gate** (`forkbase.gate`) judges whether forks pay. It takes any number of
checks, each run once fresh and once on the fork side against the same commit and
inputs. Every fresh control is queued with `--no-reuse`, so the table can't fork it, ask
for a base for it or end one for it. Controls may run before and after the fork side in
any count, but none may overlap a base build or a fork-side run. Each run's weighted
cost is `0.10 × cache read + 1.25 × cache write + 5.00 × output` tokens, as usage points
weigh them. Every base build and every fork-side run that fell back to fresh is charged to
the fork side. The gate passes only when the fork side's weighted cost and its cache
writes per check are each at most 80% of fresh. The read share is recorded but is no
mark. A missing or doubled pair, a control without `--no-reuse`, overlapping phases or a
changed generation make the gate inconclusive, and it is not retried.

What was measured: one sibling-worktree fork, on Claude Code
2.1.333 with no Moxi appended system file, read 13,127 of its parent's 17,457 prompt
tokens (75.196%) from cache and wrote 7,875. Scaled by a model to a 100k-token base, a
fork writes about 125.1k cache tokens against about 180k for a fresh check, and a base
build about 100k. A later paired run of six checks, each once fresh and once forked,
cost about half of fresh under usage points' weights; six is only the size of that
measurement, where the saving became noticeable, and nothing counts jobs or forks.
That forks keep a base warm was measured too: a second fork, made after cache read the
base's own transcript cold but within the lifetime of a first fork's request, read
99.997% of the base's 73,326-token prompt from cache; the same timing with no first fork
read 17.4%.

Before a job's first run, repeated `--pre-merge REF` values are passed in order to one
`git merge --no-ff --no-commit` in its folder. A conflict is left for the run to resolve;
another git failure ends the job `pre-merge-failed`, told, without launching. A merge
still running after 15 minutes is stopped and aborted, leaving no lock or merge in
progress, and fails the job the same way. A merge an earlier try of the same job left in
progress (the tick stopped, or the job was held, between the merge and the launch) is
aborted and made again; a merge of other commits in progress is left alone and fails the
job. A continuation never merges again.

**The wall-clock bound.** Every queued run, on every harness and either target, has one:
the job's `--wall-clock-s`, else its rotation entry's `wall_clock_s` (seconds, 60 to
86400, default 14400, four hours). Its waiter ends the run once the harness has run that
long, with the same tree ender `queue remove --end` uses (on Linux and macOS TERM to the
harness's process group and its tree, KILL to what is left; on Windows each process of
the tree ended), then writes the run's end with the cause `wall-clock`. A waiter that died
leaves the run to the next tick, which ends it the same way once it is past its bound. An
entry whose own preset sets a run limit, `run_limit_s`, at or over its `wall_clock_s` gets
the warning `wall-clock-under-run-limit`. The run is settled by its hand-off file's first
line like any end: `state: blocked: <why>` fails `blocked`, `state: done` makes the job
`done`; otherwise it is a cut-off,
`continuing`, told, and runs again fresh from its last written hand-off at a later tick.
The setting
`queue.wall_clock_cutoffs` (1 to 20, default 3) caps the cut-offs in a row: the one that
reaches it ends the job `failed`, `wall-clock-loop`, told. `queue show` prints each run's
bound, where it came from (`job` or `entry`) and when it ends by.

**A run of a rounds step that records its own result.** A run that claims a rounds step
which records its own result (a design or build re-check, a drift re-check, a retro, a
step report) is read at each tick through rounds' `launch_results` (interface 10): a run
whose claimed rounds step has its result recorded is ended and its job is done
(`result-recorded`), its session ended as `queue remove --end` ends it and its tree a tick
later if its harness still lives; a job `--keep-open` is marked and left open. Such a job
is never run again, after a wall-clock cut or any other end. A run of such a step that
ends where the queue would read it done without its result ends no-result: `failed`
(`no-result`), told, its waiters held `after-failed`, and queued again only by hand
(`queue add --again`). A job queued with `--round`/`--step` for such a step counts even
when its run never claimed it; a job queued by hand that never claimed ends as before.

**The tick.** The launcher's timer `queue`, whose command
`moxi-launcher-queue` runs one tick every minute while the switch `queue.enabled` is on
(`moxi config set launcher queue.enabled true`, refused from inside an agent's session; off
is never refused). While `watch.queue_stop` is on, as shipped, the watch tells the queue
owner when the queue stops (see "The watch"). The tick finds a harness on the PATH its timer runs with, and `moxi doctor
launcher`'s `queue.path` row says when one is missing there. What a tick starts outlives it on every system (the timer's
`stop = "process"`). A tick takes the queue's lock (`queue.lock` beside the launch log)
without waiting, so a slow tick never runs twice, and writes `queue-tick.json` beside
the launch log as it leaves (when, its outcome and whether the switch was on), then:

1. settles each run that ended and was not settled by its waiter, and, with the switch
   on, launches again, with the same request id, a job whose launch never got its row;
   then reads, for each job of a stage's build, verification or check step that ended
   `done`, and each early job or check job the tick queued that ended, whether the
   stage's early job or check follows it, a failed read again a minute later (see "A
   round's step");
2. sweeps ended jobs past `queue.keep_days` and sends the notices not yet sent;
3. with the switch on, picks: `continuing` jobs first, then waiting ones. Within each
   group, ranked jobs come first by rank, then unranked jobs in added order. A command
   job goes through its own lane without a rotation entry, up to `queue.commands_max`,
   and waits `commands-full` when that lane is full. A job waits,
   before the walk, on `after <id>`, `after-failed <id>`,
   `after-unknown <id>`, `folder-busy <id>` (one unfinished job per repository, or per
   folder with `--one-per folder`; a job with no `--cwd` is checked once the walk gives it
   an entry, against the folder its preset resolves to), `harness-not-in-rotation <h>...`
   (only when no harness of its list has a rotation entry in rotation) or
   `no-entry-accepts <work>`. Then the walk: its harnesses in its order (every entry, for
   `any`), each harness's entries in rotation order. A harness with no entry is skipped,
   keeping `harness-not-in-rotation <h>` at its place; an entry whose harness can't carry
   a row the job sets is passed over (`row-refused <entry>: <row>`); an entry is `full`
   at its `max_running`, or has `no-room` by usage's answer. The job launches on the first
   entry with a place and room, its request id stored on the job before the launch. Just
   before each agent run launches, the queue declares it for the name that entry's launch
   takes and keeps the declaration on the run. Where that entry has a fork-base table for the
   job's work, the job forks the base or starts fresh, as "Fork bases" says. Before this
   walk, a displacement pass ends any base job a job here needs the lane or place of;
   after it, a base-only pass makes and walks the base jobs asked for;
4. tells a job that has waited without an entry past `queue.stall_notice_minutes`, once
   for each set of reasons (their codes and entries, never usage's words), when room or
   an entry holds it: the walk's reasons or `harness-not-in-rotation`. A
   job held by hand, behind its `after` chain or by a busy folder, and a base job, is not
   told a stall. A job waiting `no-entry-accepts` (an entry taken out of rotation after it
   was added, say) is told sooner, whatever else holds it: once it has waited on it 5
   minutes, then once an hour while it still does, naming the entries out of rotation
   that would take its work. Where comms offers a tell's `heads_up` (its interface 6),
   a stall notice passes its subject as one, so a notify name whose session is cold
   gets the heads-up name a line saying so.

**A fault in a tick.** Each read or act on one job goes through one guard, and the work on
a job is split into acts, each a part that can fail for a reason of its own: `reap` (its
run's row and end read), `settle`, `check`, `holds` with three acts inside it for the
reads only some jobs make there (`after`, a binding not yet released; `scope`, a lost last
run's job scope; `place`, the job's place), `room <entry>` (that entry's room read for the
job), `walk` (it came out with an entry), `fork base <entry>`, `start
<harness>` (one for each harness), `command`, `base build`, `base entry`, `displace`,
`wrap-up`, `notice`, `stall`, `no-entry` and `reminder`. A fault is kept on the job that
was read under the name of the act it was raised in, and the pass goes on with the rest. Only a store that can't be used (busy, no
launch log, too new, or an SQLite error of the store itself) is the pass's fault at once;
it ends the pass where it is met, and a launch it stops leaves its job `launching`, never
`failed`. The store's refusals of one request (too large, a session taken or live, a
declaration used, a run open) end or hold that job as before. A job counts its faults on
its `faults` settings key: the step, the passes in a row it faulted there, since when, the
words, and whether another job finished that act in the streak. A pass that takes the job
through the act removes the key, and `queue show` prints it. A job goes through an act only
where the code that does it says the act is finished: a start only when it launches (a
launching job started again from the reap counts as its start), a walk only when it comes
out with an entry, a reap only once its row and end were read, a settle only once it came
back, a notice only once it was told, an `after`, a `scope` or a `place` only for a job
that made that read. Nothing counts by itself: a job that only waited
there (held, passed over, held by the memory gate or a full lane) goes through nothing and
keeps its key as it is. A part that only some jobs do and that is no act (keeping why a job
waits, failing a job whose launch failed, latching a base's generation) has no job to blame:
a fault there is the pass's.

At the third fault in a row at an act another job finished, a waiting or continuing
job is put aside: held as `queue hold` holds it, reason `put aside: <words>`, and its
notify name gets one notice with the error and `moxi launcher queue release ID`. A
launching or running job, whose run may be alive, keeps its state and is told once in the
streak, and so is an ended job a check is owed for; each is tried again at every later
tick. A job already held when it is read again is left as it is. Jobs `after` a job put
aside wait, as they do behind one held by hand, and the reminder after
`queue.stall_notice_minutes` says it remains put aside, with the release command.

While no other job has finished the act, the fault is the pass's: nothing is held or
told, the job keeps its state and its count, and the tick has failed. At most one job is
blamed for an act at a time: a job is put aside or told only while it is the only one at
that act (by its full name, `room a1`). While another job faulted there in the same tick,
or is put aside already for a fault there (until `queue release` or its removal), the
fault is the tick's for each job that faulted there: nothing is held or told, each keeps
its state and goes on counting, the rest of the queue goes on, and the tick has failed. A
job alone there again is blamed in that tick once its count allows. So a fault of the
machine that reaches only some jobs holds one job for each act at most. So do faults in the
steps that belong to no job (the marks' sweep, the store's sweep, rounds' pull, results,
the allow list's answers, the room file and the like), each guarded on its own so the
later steps still run. When the rotation can't be read the pick runs as with a
presets.toml that can't be: command jobs start, and what needs an entry waits. Each
fork-base build is guarded on its own, so one that breaks holds up no other. A failed tick
prints `this tick failed at <step>: <words>` (with `; it still launched N job(s)` when it
did; for a job's fault the words end with the jobs that faulted there, `(jobs a, b, c and
2 more)`, since no lead hears of it alone), and `queue-tick.json` reads outcome `raised` with the first fault's `step` and
`words`, `launched`, `launched_in_row`, `since` (the first failed tick's time) and
`failed_passes`, the ticks in a row that failed (0 after a clean one). It exits 0 while
`watch.queue_stop` is on, since the watch then tells it, so services' alerts don't tell it
twice, and 1 while it is off. A tick that can't run its pass at all stamps `raised` at step
`tick` and ends non-zero.

**Wrap-up.** A running job other than a fork-base build is asked to wrap up once per run:
when its rotation entry's rule has `wrap_marks` and usage answers `wrap` (the tick asks
after it picks), and when the switch is turned off with `queue.on_switch_off = "wrap"`
(the default; each run's waiter reads the switch every 30 seconds). The ask is one steer
through turns into the turn now running: stop at a consistent point, commit what is done,
write the hand-off to the run's file, and end the turn. Nothing is interrupted or ended.
A run turns can't reach (a plain harness, a headless Codex run where turns' Codex host
can't start) gets no steer and runs to its end or its wall-clock bound. Each ask is a
`wrap` event on the job, with why and what came of it. When turns can't say within 30
seconds that the steer went in (`unconfirmed`), or the steer can't reach the run
(`unreachable`), the queue says so: the job's notify name is told once, `queue list`'s
running row adds `wrap-up asked <time>, not confirmed: it may run to its end (wall clock
<time>)` or `wrap-up can't reach it: it runs to its end (wall clock <time>)`, and the
waiter's line says the same, each with `moxi launcher queue remove --end <job>` to end
it now. For an `unconfirmed` ask the waiter notices it on its next 30-second wrap check,
then holds one turns wait on the delivery until turns says it started, was refused or
was lost, or the run ends. The waiter keeps a late start until it writes a second `wrap`
event, outcome `started`, detail `late`, and spends at most two seconds collecting and
recording that answer at the run's end before it writes `ended`; the warning then goes
from `queue list`. A headless
Claude run (`claude -p`) takes the steer at its next turn, not mid-turn: turns delivers
and starts it, but Claude Code finishes the turn it is in first, so a long turn can still
run to its end or its wall clock. A run asked that writes `state: left` continues with its hand-off and never counts toward
`hand-off-loop`. With `finish` the switch-off asks
nothing and running jobs run to their end. Either way the switch-off launches nothing
more, and a wrapped-up job continues once the switch is on again.

A queued run's waiter settles its own job when the run ends (a slot run gets a waiter of
its own too), under the lock. The outcomes, first match wins: off its branch, or
with a commit that was there when the job began gone from its history (a job may amend or
rebase its own commits), `failed` `off-branch`; ended by `queue remove --end`, `removed`; ended
with no end written, `continuing` the first time and `failed` `lost` the second; ended at
its wall-clock bound, by its hand-off as above; non-zero while usage reads a window of
its harness at its limit, `continuing` as a cut-off; a run whose launch set a run limit
(`run_limit_s` or `run_limit_calls`) and whose session turns reports a run-limit refusal
for, or can't tell (turns' `run_limit_reached`), never `done` on its status alone: with
`state: done`, `done`, told that the run limit stopped it after it said it was done; with
no hand-off, `failed` `run-limit`, told (a `state: left` from such a run is a hand-off
nobody asked for, toward `hand-off-loop`); status 0, `done`; any other non-zero, `failed`
`exit <n>`. A run's end is known only from the one `ended` event a live process
wrote when it saw it end: the headless waiter, the slot waiter seeing the session gone
while the slot's tmux server still answers (no status, so `done`), or the ender at the
bound. A run gone with no such event and no live waiter, headless or slot (a machine
restart, a crashed tmux server), is `lost`; so is a slot run whose tmux server went down
while its waiter lived, since the waiter writes an end only while the server answers, and
a launch left starting with no process for two minutes. A cut-off writes a `cut-off` event naming its reason, `limit` or `wall-clock`. Job ends,
cut-offs, lost runs, an `after` that can't be met and stalls are told under the launcher's name `console` to the job's notify name (and, for a
failure, every chain held behind it), through comms' shared teller: each notice once,
keyed by the queue event it tells, one send per name. The teller tries a send again only
while comms can't be reached or after its `name-reserved` refusal; any other refusal is
kept as a `notice-refused` event and the notice counts as told. Without comms, or with a
comms that offers no teller, nothing is sent and the queue's events keep the text. The
teller's held sends are tried at every tick, the switch on or off.

An agent job ends `done` only after its brief turn completes and no later harness turn
ends in error before the session ends. A headless session that ends `brief-failed`, whose
host stops before its first turn completes, or whose later turn ends in a harness error
ends `failed`; its notice gives the turn's error in one line, and jobs waiting with
`--after` stay waiting. Claude, Codex, Grok and Muse report each answer through the same
queued-run adapter until the first turn error, which later answers do not replace. If an
adapter cannot tell a rate limit from another turn error, the job fails without a retry.

A queued Claude run whose session contains no model request and only synthetic API-error
replies, such as a credit balance or usage-limit error, ends `synthetic-error`, never
`done`. The queue writes a hand-off line naming the error and its reset, leaves jobs
waiting with `--after` bound to it, and runs it once more after usage's stated reset or
the lane's 60-to-900-second backoff. A second synthetic-only run in a row fails the job
and tells its owner to queue it again with `--again`. A run with a real model request
before or after the synthetic reply keeps its ordinary outcome, as does a transcript
read that cannot prove the narrower result. A forked run's transcript starts with a copy
of the session it forked, so for it only the requests and replies dated after its harness
started count; an undated one counts, and a fork whose start time wasn't recorded keeps
its ordinary outcome.

A plain harness whose process exits 0, and a slot whose end is clean, succeeds regardless
of free text in its run log. Only the harness's structured JSON output with `is_error`
true or type `error`, or the queued-run adapter's recorded turn error, overrides that
success. Text such as 429, 529, `rate limit`, `overloaded`, `Selected model is at
capacity` or `API Error: ...` classifies a run only after a nonzero exit or structured
error has already made it fail; the text then distinguishes rate-limited backoff from an
ordinary failure.

A headless wrapper launch whose adapter wrote no record completed its brief when its run
log's last Claude Code `result` record is a `success` that is not `is_error`. A tool
call's result in the log is never read as the harness's error or a rate limit, and a
Claude Code `rate_limit_event` is a rate limit only when its status is neither `allowed`
nor `allowed_warning`.

HTTP 429 or 529, `server_overloaded`, "at capacity", another overloaded report, and a
harness's own rate-limit error are retried. The job goes back to `waiting` under the same
id and starts its brief afresh. Its rotation entry launches nothing new for 60 seconds,
then 120, 240, 480 and at most 900 seconds for later failures in the same row. A brief
turn that completes resets the entry's delay. Each retry is a queue event. The lane keeps
its backoff after the sixth rate-limited attempt ends the job `failed`, capped at 900
seconds. A job gets at most five retries after its first attempt, and a rate-limited
attempt never releases a job waiting with `--after`.

A job whose run fails for a reason that is not its work's fault goes back into the queue
by itself, as the same job: its id, its place, its chain and the jobs waiting `--after`
it stay as they were, and those jobs wait on it again. The reasons: a quota card; a turn
still rate-limited after its five retries; an outage, read from the harness's own error
line (HTTP 500, 502, 503 or 504 after `http` or an `error:` prefix, "internal server
error", "service unavailable", "bad gateway", "connection error", "connection reset" or
"stream disconnected"), never from what a tool printed; a lost run (an agent job's second, a command job's first, its waiter
gone included); and a command job carrying a round step that exits 75. A run the memory
cap ended, a fix job at its session cap, a build job at `queue.marked_runs` and a fork
base are never re-queued. The job waits `requeued <cause>`, then holds `requeued-until
<time>`, which is no stall: `queue.requeue_wait_s` (300 seconds as shipped) after the end,
doubled at each later re-queue, never past an hour. A quota card sets no time (the
entry's quota hold keeps the job off it) and does not count. After `queue.requeue_max`
counted re-queues (3 as shipped; 0 re-queues nothing) the job fails as it would have,
its notice saying `(re-queued N times)` and going to the tender, and for a round job to
its lead too when rounds' next line for the stage needs one or names the job's own step.
A re-queue tells no one; it writes a `requeued` event, which `queue show` prints, and a
re-queued run starts its five rate-limit retries afresh. `queue release JOB` starts a
re-queued job at the next tick.

Every job's end, success or failure, is told once to that job's notify name, and no
other job's outcome gates or suppresses it. That end notice (`queue: C: ID ended done`,
`queue: C: ID failed (...)`, a command's `... done (exit 0)`, `queue: C: ID ended
removed`) is the only notice a job's end sends: a chain of several jobs sends one per job
and no summary of its own. Older job rows, events and told records stay in the log.

Command jobs use the same headless waiter for their process: stdout and stderr append to
the run log, the process and waiter are recorded, the wall clock or `queue remove --end`
ends the process tree, and its exit event settles the job. Exit 0 is `done`; non-zero, a
signal, a start failure, wall clock or lost waiter is `failed` and is never retried on its
own, but a lost waiter, and exit 75 from a job carrying a round step, are re-queued as
above.

`queue tick` runs one tick now (with the switch off it settles and tells, and launches
nothing). `queue list` shows each rotation entry (running `n of max`, its last room
answer), then the jobs running, waiting (with their walk positions and reasons, ranked
jobs marked `first`, and held jobs with no position) and the last ended.

`queue show JOB` shows a job's settings, state, why it waits, its walk position and
whether it was moved first, its declared name and declaration when it has one, its runs (each with its hand-off file and that file's first
line, or `none written`) and its events; `--json` gives them as `handoffs`. A command has
no hand-off and instead shows its whole quoted argv, folder, exit status and run log.
Launching, running and ended jobs have no position. A job that faults tick after tick at
one step shows a `faults:` line (see "A fault in a tick"), and a `queue add --again` copy
starts without it.
`queue hold JOB [--reason TEXT]` holds a waiting job by hand, and `queue release JOB` lets
it go, a job the queue held for a launch past a size limit too, or a job the tick put aside, its `faults` key cleared; for a job waiting re-queued it clears the wait, and any other waiting job is
refused `not-held`. `queue release --room ENTRY` clears an active quota-card hold for that rotation
entry's harness and account, for example after an upgrade or an early reset. `queue
remove JOB` takes out a job with no run going; a running one is refused
(`running`) unless `--end` is given, which ends its run first (the launcher's exit for a
slot, the tree ender for a headless run). When the run still runs after that, the job
stays `running` (ended by hand), holding its folder, and is removed at the run's end. `moxi launcher log --table queue` lists the
queue's events, newest first.

### The watch

The launcher's second timer, `watch`, runs `moxi-launcher-watch` every 5 minutes. It tells
the queue owner (comms' `policy.queue_owner`) when the queue stops, and a round's lead
when its launched session goes cold with work out. The queue's check acts while
`watch.queue_stop` is on, as shipped (`moxi config set launcher watch.queue_stop false`
turns it off), and the cold-lead check only while `watch.enabled` is on (`moxi config set
launcher watch.enabled true`, off as shipped). Every pass also
reads each live launch keep-warm is on for at the time of that read, records an unread
cache, and tells that spell on the next pass that still can't read it, as described
under "What a timer ask writes," even while `watch.enabled` is off, and tells a launch's
directors when its session runs on a model usage can't price (below), on or off too. With
`relaunch.stuck = "restart"`, every pass also ends and tells stale or overdue outside
relaunch jobs and retries eligible holds, even while `watch.enabled` is off. `moxi
launcher watch` runs one pass by hand, `--dry-run` reads and prints what it would tell and
writes and sends nothing, and `--json` prints `{queue: {reading, at, told}, queue_checked,
leads_checked, cold: [{lead, session, since, told}], cold_failed}` on stdout, where
`queue_checked` and `leads_checked` say whether each check was made, where `cold_failed` is null or why the
cold-lead half failed, and `tells` lists what the pass told or, in a dry run, would
tell; the lines the pass says go to stderr.

**It has no switch of the core's.** A gated timer reads its switch from the launcher's
config file through the core's gate, and a file that won't parse stops every timer gated
on it. So `watch` is declared at run time with no switch, and each pass reads its settings
itself and copies them into its record, `watch.json` beside the launch log. While the
config can't be read (it won't parse, or holds a value of the wrong type), the watch acts
on the settings it copied last. If it never read them, or both the watch and stuck-session
restart were off, it still checks unread keep-warm caches and unknown models, and does
none of the settings-driven work. So a broken config is told too, once the watch was on before it
broke, and copied restart settings can still tend outside jobs.

**A queue stop.** The watch never takes the queue's lock. It reads the queue timer's run
lines (`STATE/launcher/runs.jsonl`, which the core's gate writes when a run ends) and
`queue-tick.json`, and the first of these is a stop:

1. no tick has finished for `watch.queue_stop_minutes` (default 10, 3 to 1440): one hung,
   or none ran;
2. the last `watch.queue_failed_runs` ticks (default 3, 1 to 60) failed, or couldn't read
   the launcher's config; or ticks run while the config holds a value of the wrong type
   (the gate reads only the switch, but a tick reads the whole file, takes the queue as
   off and launches nothing); or the newest tick ran and its fresh `queue-tick.json`
   counts `watch.queue_failed_runs` failed passes in a row (see "A fault in a tick"),
   which a tick that tells its own fault exits 0 for;
3. ticks run but none has taken the queue's lock for `watch.queue_stop_minutes`;
4. the queue was switched off (`queue.enabled`), after the watch has seen it run.

For readings 1 and 3, the watch then reads the pid in the queue's lock file and that
process. A live holder that has used CPU since the pass before (or that a pass sees
for the first time) becomes a fifth reading, `tick-running`, told as its own stop:
the words name the pid, when it started and how much CPU it has used, and
`--json`'s `queue.reading` is `tick-running`. A live holder that used no CPU since
the pass before stays `lock-held`, and its words say the holder looks hung. A pid
that is gone, or that now names a process started after the lock file was written
(so the pid was reused), is told with the words that the lock's last holder is gone
and the lock is free. A `tick-running` stop that turns hung or gone is replaced and
told under the new reading.

`launcher: the queue has stopped: <why>. Jobs waiting: <n>. Check: moxi launcher queue
list` goes once per stop, under `console`, to the queue owner and each name in
`watch.queue_stop_to` (default none); a name that is both is told once, and with no queue
owner set only those names hear. A failed tick's `<why>` names its step and words. When
the failed ticks still launched jobs, the line reads `launcher: the queue's ticks fail at
one step, and the rest goes on: <why>`, and `<why>` ends `; they still launched <n>
job(s)`. With no queue owner and no `watch.queue_stop_to`, the stop goes to the notify
names of the jobs that wait or hold a lane (waiting, continuing, launching or running),
each once; with none of those it goes to nobody. The names a stop went to are kept with
it, and when the queue runs again they get one more line, `launcher: the queue runs again
(stopped <how long>).` (`launcher: the queue's ticks get through again (they failed for
<how long>).` for ticks that still launched). With no run line at all nothing reads as a
stop. What the watch can't cover: with the system's supervisor down, the
machine asleep, or an install so broken neither script runs, both timers stop and nothing
is told; with comms down nothing can be sent. `moxi doctor launcher`'s `queue` row warns
from the first failed tick, by the run lines or `queue-tick.json`: how many in a row,
since when, the step and its words. It warns too while `watch.queue_stop` is off (`on;
nobody is told if it stops`), and while nobody is named to hear (no queue owner, no
`watch.queue_stop_to`, no job's notify name), when it names `policy.queue_owner` and
`watch.queue_stop_to`. Its `queue.put-aside` row is there while the tick has put jobs
aside, and lists each one's id and words with `moxi launcher queue release ID`.

**A cold lead.** With rounds installed, each launch running now whose comms name leads an
open round is read: when cache reads its session cold for `watch.cold_notice_minutes`
past its expiry (default 10, 0 to 1440) while it has work out (subagents at work, agents
it directs at work, or keep-warm holds open, as keep-warm reads them), the lead is told
once per cold spell: `launcher: your session went cold at <time> with work out: <what>.
Their results wait for you; read them now.` comms holds that mail until the lead's next
turn; where comms offers its heads-up, the name it sends heads-ups to hears that the lead
has an alert it hasn't read. A plain harness's session, which cache doesn't read, and a
lead started by hand, which has no launch, are never read. When this half can't run (a
module it reads won't import), the pass says so in one line, still tells the queue's stop
and writes its record, then exits 1, so the watch's own run line reads failed.

**An unknown model.** With usage installed (interface 18), every pass asks it which models
each live launch's newest session was told have estimated context marks (usage tells a
session once per model when its price table lacks the model), reading usage under the
launch's own environment, so a launch with its own usage state home is read there. Each
model is told once per launch, under `("unknown-model", <request id>, <model>)`:
`Moxi launcher: launch <id>[ in slot <slot>] (session <id>) runs on <model>, which usage's
price table lacks. Its context marks are <usage's words>.`, usage's words saying what the
estimate rests on and how the real numbers get in. It goes to the launch's directors, the
policy's directors and `relaunch.fallback`, never to the launch itself; with none of them,
to the operator's comms copy without a ring (comms' interface 7; an older comms tells
nobody). A relaunch is a new launch and is told again; a resume is not. A model whose
prices came in by the time of the pass is not told, and nor is a session usage marks no
estimate for (a harness usage doesn't mark, a launch with no mark, a launch whose marks are
all percents). Each pass first retries
the kept `unknown-model` tells comms couldn't send, with `watch.enabled` on or off and with
a config it can't read; one whose model's prices came in meanwhile is dropped for good, and
one usage can't be asked about (the launch has ended, its session changed, the read fails)
is sent. Without comms nothing is told or kept, so the tell goes out on the first pass with
comms. A launch whose models can't be read is one line of the pass's output, and the other
launches and checks go on; it changes neither the pass's exit nor `watch.json`. A dry run
says each tell comms doesn't already hold, with the names it would go to or "the operator".

**The real numbers.** Once a pass has let its lock go, it hands the models it found with
estimated marks, told now or before, to usage's `fetch_unknown_prices` (usage's interface
22). With usage's `prices.fetch_unknown` on (it ships off), usage fetches its price table
for them as `moxi usage prices update` does, at most once a day per model, so a slow fetch
holds up no other pass and no session or hook waits for it; usage's words then add that
Moxi fetches the price table once a day. The fetch brings the whole table, so other models'
costs can change too. The pass's output has one line when usage fetched, failed or refused
the table, and none when it had nothing to do; a failed fetch changes nothing and tells
nobody, and the next try is a day later. With an older usage, or no model found, nothing is
fetched, and a dry run fetches nothing.

**A context safety limit.** With usage installed (interface 21), every pass also reads
each live launch's newest session against the safety limit its launch was stamped with
(`MOXI_USAGE_SAFETY_AT`, above), under the launch's own environment and harness, with
`watch.enabled` on or off. A session at or past the limit plus 10 is told of once per
launch, session and rise, under `("context-safety", <request id>, <session id>, <rise>)`:
`Moxi launcher: launch <id>[ in slot <slot>] (session <id>) is at 71% of its
200,000-token context window, past this machine's safety limit of 60% plus 10. The
session itself was told at 61%.`, with usage's words after the window when it is borrowed
or assumed, and the last sentence `The session itself has not been told yet.` or
`Whether the session was told can't be read.` where usage says so. The rise is usage's:
the time the session's safety was last armed, so a compaction below the limit starts a
new one; a session with no marks file yet goes by its fold's cycle. It goes to whoever
leads the launch:

1. for a queued run (its request id among its job's runs, the current one or an earlier
   one), the name the job notifies (`--notify`, or `queue.notify_default`) alone,
   whatever its `--notify-on`;
2. for any other launch, and for a queued run whose job's notify name is empty (its end
   goes to comms' queue owner), names the run itself or is no comms name (one line in
   the pass's output), the launch's directors, the policy's directors and
   `relaunch.fallback`, as the unknown model's tell. A run that relaunched itself inside a
   queued run has a request id its job's runs don't hold, and is told of this way too;
3. with none of them, the operator's comms copy without a ring: `Moxi launcher: launch
   <id> is past its context safety limit; details in comms`.

The queue owner is not told of it. Each pass first retries the kept `context-safety`
tells; one whose session usage now reads under the limit plus 10, or on another rise, is
dropped, and one it can't read is sent. A session usage can't size (a harness it has no
reader for, a transcript gone) is one line of the pass's output, and nothing is kept.
Without usage at interface 21 nothing is read; without comms nothing is told or kept. A
dry run says each tell comms doesn't already hold.

## Early memory warning

The launcher has a one-minute memory timer on Linux, macOS and Windows. It ships off.
Set `memory_warning.to` to the comms names to try in order, then enable the timer.
Choose a receiver whose running turn can be interrupted.

```sh
moxi config set launcher memory_warning.to '["receiver"]'
moxi config set launcher memory_warning.enabled true
```

An empty list uses comms' queue owner if set. A held or waiting delivery gives the next
receiver a turn. When no receiver can be reached, comms leaves you a copy without a ring.
If an agent's session drove the growth, the warning also goes to that agent when it has a
comms name. Without comms, the timer still saves the reading and `moxi doctor launcher`
warns that nobody will hear it.

The timer checks available memory, fast drops and sessions that keep growing. It also
takes account of critical memory pressure on macOS and low commit headroom on Windows.
It starts warning when available memory falls below 10% by default. Another message can
follow if the shortage gets worse, and an update follows when it is over. The warning
reports what it can account for and suggests what to do. It only sends messages.

`moxi launcher memory` shows the saved reading and last shortage update. The timer needs
enough memory to start. If the process list stalls, it can send the memory figures alone.
In a day of readings from one Linux machine with 32 GB of RAM, replaying the available
memory readings produced one warning. On that machine, a calm pass took 0.28 seconds of
CPU time and used about 33 MiB at its peak.

So far, only Linux has been tested under a real memory shortage. On Windows, available
memory and commit headroom both tracked a small test fill. Reading the Windows
process list took about 3 seconds of CPU time for about 250 processes, compared with
0.3 seconds on Linux. When the list is that slow, the timer reads it only every five
minutes while memory is healthy. On a Windows machine already short of memory, it reads
the list every five seconds, which costs a lot of CPU time. On macOS, a calm pass took less
than 0.2 seconds of CPU time. Available memory fell by less than half the size of a 1 GB
test fill, so the warning may come later than on Linux. In testing, memory pressure on
macOS stayed below critical and commit headroom on Windows stayed above the low threshold.

## In the UI shell

With the UI shell installed (`moxi install launcher --with ui`), the launcher works on the
shell's Home and has no page of its own: the band shows no Launcher entry. It gives the
shell eleven pieces: the box on Home that starts a session, the tool boxes on Home's desk,
the phone's Sessions row, the Queue row, the Launches section last on Home, the Agents row
on Home's desk, a launched session's state, red when it
needs a look, a block under the launcher's Components on the Modules page listing each
running launched session with its state, a block there listing the run queue's jobs with
their state (see "The run queue"), its facts on the Projects page, and the names of its
running launches, which it gives Home (see "The names it gives Home").

- **Launch** from Home's box (below): the place, a seat or a project preset, the harness
  and model chip, `Options` with every other row of the catalog, and a preview with every
  reason the launch would be refused. Presets are made and changed in the box's side
  sheet.
- **Running sessions** show in the tool boxes on Home's desk, on the phone's Sessions row,
  and in the `sessions` block on the
  Modules page, which gives each one's state, whether it needs a look, and its relaunch,
  recycle and keep-warm lines. The block's heading is plain text; with nothing running it
  reads "No launched session is running. Start one from Home's box, or with `moxi
  launcher run`." With sessions installed, the Sessions page's running rows show the
  same state.
- **The launch log** is Home's Launches section.
- **Past sessions** resume from `Resume` on an ended launch in Home's Launches list, on
  every install, and, with sessions, from an opened row of the Sessions page; both open
  Home's box on that session. An ended launch you may run again has `Run again` there
  too, which opens Home's box on that launch.

The launcher's page server runs what the browser asks. A launch in a slot or headless is
handed to a detached job that runs it, so closing the browser doesn't stop it. A preview can be launched once, within `page.launch_wait_s` seconds (600), and
only as it was previewed. A launch in your terminal is never run from the browser: it
gives the `moxi launcher run` command to copy, with the preset, the rows changed and a
`--leave-out` for each row left out. `GET /api/sessions` lists each launch's session,
newest first, and `?request=ID` reads one launch's entry. `?actor=NAME` keeps one
actor's launches and `?with_session=true` those known by a session id. Each entry carries
`name` (what the launch is called wherever it is listed), `title` (the session's saved
title, or null), its Comms `scope`, and the last turn's `typed_name` and `last_at`.
`last_at` is the newest message's time and is null when unknown. The paged route reads
transcripts only for the entries it returns, reusing the last turn while its file stamp
stands, including OpenCode's write-ahead log. `?recent=true` picks ten across the launch
history, skips the session keys in `exclude` (a JSON list), and checks at most 50 transcripts
in newest possible activity order. `POST /api/resume` resumes a
session that ran in a slot in a detached job, as a launch runs, and answers one that ran in
a terminal with the `moxi launcher resume` command to copy. It takes a brief, or a brief
file (an absolute path), sent as the resumed session's first turn, and `plain`, which
resumes with neither. The refusals `moxi launcher resume` gives (headless, live, a
relaunch or recycle still under way, no brief for a `go` launch that isn't `plain`) come
back at once.

**The box on Home.** The shell's home opens on a box that starts a session. Type what the
agent should do and press the button. A button in the box, after the harness and model
chip, says where the session works, with the agent on it beside, as `planner in kestrel`:
a project, a folder, `inbox/<slug>`, or `Scratch`, a throwaway folder the launcher makes.
The launch starts under the name beside the place, including when the last launch or the
project's lead filled it in.
A long folder is written with its dim middle shortened; the whole path is the button's
title, and a screen reader hears `Where it works: Project kestrel, agent planner`. It opens
on the place you last launched in (after a launch in `Scratch`, which is not kept as a
place, on the place before it), or, on a Home that never launched, on the one project, on
`Agent or project` with several, where the launch button stays off until one is picked,
else on the home folder. Its menu is one list under headings, with a find field on top:
`Agents` (the names `GET /api/agents` lists, in All agents' order; a name several presets
start has a row per preset, saying which, as `seat preset planner-codex` or `project
preset kestrel in kestrel`; an agent home, a projects row of kind `agent`, is reached
through its agent, and one no agent holds stands by itself), `Projects` (rows of every kind
but `topic` and `agent`), `Topics` (rows of kind `topic`, with notes), `Inbox` (with notes,
`New inbox folder` and the kept inbox folders, each with when it last changed) and
`Neither` (`Scratch`, the folders launched in that are no project's, and `Another folder`,
which asks for a folder path in the find field). A group that can't be filled is left out:
without projects there is no Projects or Topics, without notes no Topics or Inbox. Agents
shows its first four names and every other group its first three rows, then a row such as
`6 more projects` that shows the rest; the rows of one name are never parted, and the row
in force, which has the tick, is shown past the cut too. Where the answer left older names
out, Agents ends with `Older ones are in All agents`. Each group of places lists the rows
launched in first, newest first, then the rest by key. Typing searches every group at once
by name, key, folder, slug or preset, case folded, and shows every match; a typed path
starting with `~`, `/` or a drive letter is offered first, under Neither, and a search with
no match says to type a folder path. The up and down arrows move over every group, Enter
picks, Shift+Enter opens a running agent's session and Esc closes, giving the focus back
to the button; Tab goes on to the next control. On a phone the menu fills the screen,
titled `Where this launch goes`, with `Close`. A pick starts nothing; only the launch
button does. An agent picked puts into the box what All agents' Start would: a seat with
its place, a project preset with its place under the row's name, an agent home's folder
with its name, or, for a name only the launch log knows, its newest launch that can run
again; it takes another agent's seat or preset off. A place picked keeps a seat on and
takes a project preset off. A row whose preset has an error says `needs a fix`; one whose
folder is gone says `folder missing` and can't be picked. A running agent says `running`
with `Open`, which goes to the launcher's launch that holds the name, or, for a seat a
session the launcher did not start holds, to that session in sessions where comms' roster
names it, as the Seat palette's `Open` does; with neither known it has no `Open`. An empty
Projects or Topics group names the `moxi projects add` command that adds one, and a read
that failed says so in its group, the rest of the menu still usable. The button's wrapper
keeps the place's word: `Project`, `Topic`, `Agent`, `One-off`, `Folder` or `Scratch`. A
topic or an agent home is picked as a project is: the launch names its key and starts in
its folder. When a running launch holds an agent home's key as its name, picked, the
button stays a launch and a line under the box says it runs, with `Open`. `New inbox
folder` sets the `inbox` row to a slug made from the box: today's date, then the first
three words typed, lower-cased, each run of other characters one `-`, cut to notes' slug
rule (an empty box gives the date alone; a slug already kept takes `-2`, `-3` and on), and
the button says `inbox/<slug>`, following it as you type. The menu reads `GET /api/places`,
the launches running now and `GET /api/agents` each time it opens: the places launched in,
and, with projects, `listed`, every projects row as `{key, kind, root}`; with notes,
`inbox`, the kept inbox folders as `{slug, path, modified}`; and `unread`, null, or why
either list could not be read, that list then empty. Each `root` and `path` is marked a
path, as a place's `cwd` is. A launch names only the place the button shows. The line
above the box holds the preset lists, and is not drawn while none of them is. With any preset
set up, two triggers on that line apply one: `Project preset` at its left lists
the project presets, by project and then by name, case folded, those that name no project
last; `Seat preset` at the line's right end lists the seats by name. A trigger shows while
its kind has a preset, one of its kind is applied, or the presets file has a problem of its
own. Each opens a palette: typing finds by a preset's name, its project and what it sets;
the arrow keys move, Enter picks and Shift+Enter launches. A row's `Launch` picks the
preset and launches at once with no first turn; the text in the box and a brief file stay
for the next launch. `Edit` on the row the keys have reached, and `e` while the find
field is empty, open that preset in a side sheet; any other `e` is typed into the find
field. `+ New project preset` and `+ New seat preset`, at the foot, open the sheet for a
preset that does not exist yet. The sheet is the same form as Options, opened for the
preset. A Preset group comes first: the name, the project, a seat's home and its comms
identity, and, for a new preset, `Start from`, which copies your defaults or another
preset of the same kind into the new one. Under that group, once the form is in, **At its
start** shows what each package adds at the agent's start, a switch where one is
possible, and a total that follows the switches and the tool the sheet is set to. Your
own instruction files are a line of their own, outside that total. The part takes the
place of the Start texts left out row. Options, and a child preset's sheet, keep that
list as a row. The line under the part says where the list came from, and `Clear` drops
it. Then every row of the preset's harness, including the place, the brief and the
handoff. A row your defaults or the preset set says so under the row, and a row the
preset sets offers `Clear`. Where projects is
installed, a project preset shows its agent names on a line with no field to edit: the
names `/api/agent-names` gives the preset as the sheet has it, the ones its launches
would take (see "Project preset agent names"). The line lists the project's lead and
every associated agent and the pattern's next name, marks each `(running)`, `(taken)` or
`(next)`, and ends with `…`. It reads `from the project` when the names come from a
project projects knows; a project it doesn't know gives the preset's own pattern, without
those words. The line follows a Project or a name changed and not yet saved, and shows
on a new preset once it has a name or a project. It is absent without comms and for a
preset that sets `identity`.
`Save preset` and `Create preset` write the preset. A refusal
sits under the row it names. When the preset has changed in the file since the sheet
opened, the sheet says so and offers `Reopen`, which reads it again. `Remove`, on a
preset that exists, asks once and then takes it out; if that preset is the one the
launch is using, it comes off. Opening the sheet closes the palette and Options, and
opening Options closes the sheet. On a phone the sheet fills the screen. A seat that a
running launch holds, one launched from the seat or
under the seat's identity, reads `running`, and its `Open` (and Shift+Enter) goes where the
session's name goes in its tool box. With comms installed, a seat whose identity comms says a live
session holds, with no launch of the launcher holding it, reads `running` too, with the
line `held by a session this launcher did not start` and no `Launch`. With sessions
installed as well, Home reads comms' roster for that session's harness and id, and the
row's `Open` (and Shift+Enter) goes to it on the Sessions page, as comms' own page links
it; without sessions, or while the roster names no session for the name, the row has no
`Open`. With comms the Project palette's `Next name` column says `next <name>` on each
project preset, read from `/api/agent-names` when a palette opens, when a project preset
is applied and as launches start and end. A preset with a problem at level `error` reads
`needs a fix`, and the presets file's own problems show at the palette's foot. On a phone
a palette fills the screen, with `Close`. While a seat is applied a line under the box
names it and says where it runs (`Seat ui-lead · running in slot 3 · Open`), that a
session the launcher did not start holds its name (with `Open` to that session where the
roster names it), or `not running`. A project preset applies only when it is picked, and
picking a project in the place menu takes off one picked before. A project picked fills the
comms name from its last launch, or with its lead's name when no launch there bound one.
When that name is a seat's, the box applies that seat, as the name's own address does,
whether the project was just picked or Home opened on the one used last: the seat shows on
`Seat preset` and on the line under the box, and the line stays on the project. `No seat
preset` takes it off, and that project applies none again until you pick another place.
Another project picked takes it off too and applies its own. A seat you picked in the
palette stays through any place picked. A project whose last launch was another agent's
fills that agent's name, and applies no seat unless that name is one's. A preset that
names a place, `Scratch` among them, moves the line there. The chip in the box sets the
harness, the model and the effort; it, and each harness in its menu, is led by ui's
harness mark. The button names where the launch runs, and its caret
opens the choices: each slot with its state, your terminal, headless, or the `Sessions
page`, a launch on turns' ACP host (the `acp` target), offered while the form names a
command for the harness there, or while it is picked. While a project
preset without a fixed `identity` is applied and comms is installed, Home suppresses
earlier or default comms name fill and labels the button with the preset's next free comms
name from `/api/agent-names` (`Launch <name>`), and a Names line under the box lists the
preset's names in order as far as one past the next (`Names kestrel-lead running ·
kestrel-helper next · then kestrel-worker-1`). Without comms, or when that read fails,
neither the column nor the line is drawn and the button names no name. If `/api/preview` resolves a different
name because that name was taken since, the box does not launch and relabels the button
(`<was> was taken · Launch <now>`) for a second press. A missing slot
reads `missing, made again at launch` and can be picked; a slot the next launch reserves
for the session that was running in it when the machine went down reads `crashed,
reserved at the next launch`; a reserved slot names its holder and, for a park's
reservation, the parked session. With slots it starts at the slot a launch naming none
would take (the lowest with no session running and no hold), without slots at your
terminal, and the choice is not kept from one visit to the next. A launch from the box runs where its button says,
whatever `[defaults]` or the preset sets for `target` and `slot`; every other row is
filled from the preset and `[defaults]` as `Options` shows them. The first turn is what
Home shows: the text in the box, and a handoff on its line under the box. A brief your
`[defaults]` or the preset writes inline does not go with a launch from the box unless you
ask: a dim line under the box names it (`Seat planner's brief is not sent`) with `Send it
too`. Once chosen, a launch with an empty box sends that brief, and text in the box or a
brief file goes in its place, since a launch sends one brief; `Don't send it` takes the
choice back. The choice holds across launches while the same preset is applied, and
applying another preset clears it. Standing instructions written
inline always go. A handoff they
name shows on that line, with `Clear`, and goes with the launch unless you clear it. A
`Clear` covers the next launch only: once it starts or its command is copied, or you pick
a preset, the handoff shows again and goes. A handoff from the `+` stays when you pick a
preset or copy a command, and goes after the launch that sent it, as a brief file does.
An empty box with no handoff starts a session with no first turn. The `+` beside the chip
takes a brief from a file instead, which turns the box off while it is set, takes a
handoff from a file, and offers to continue your last session in the place the button
names; with `Scratch` picked there is none to continue. A continue sends the box's text as
the resume's brief, or the brief file while one is set, and the box empties once the
resume starts, as after a launch. An empty box sends no brief and resumes the session
with no first turn, a `go` session too, as a `plain` resume. A
session that ran in a terminal gives its resume command to copy; from an
empty box the command carries `--plain`, so it resumes the same way when you run it. A
slot or headless launch is
previewed and handed to a detached job, and a line under the box says
where it started, or why it failed or was refused. A terminal launch is not run: its
command is copied for you to paste. A `Sessions page` launch is handed to a job too.

When you add a project on the page, the box shows it at once: the line moves to the new
project, a seat or a project preset applied before comes off, and the project's lead fills
the comms name, with `Clear`, so pressing the button starts the lead. The lead goes before
the name an earlier project of the same key last launched under, and takes the place of a
name you typed in Options or one the page's address gave, since that name was for what the
line held before; a project added with no lead leaves such a name. What you typed in the
box stays, and so does every other row you set. A lead that has a seat gets its seat, as
any project picked does. A box open on a session to resume or on an earlier launch
stays as it is. The box listens for the event projects' add form sends
(`moxi-projects-added`) and imports nothing of projects; an event it can't read is passed
over, and where projects is not installed none arrives.

An address opens the same box on one thing and applies no preset, unless it names a
seat's comms name, a preset, or a project that fills a seat's comms name, as a project
picked in the place menu does. It sends nothing: only a press of the button does.
`/m/ui/box/resume/<session id>` names one past session: the text in the box is the brief
a press sends, and the button resumes that session. A line at the top of the box names
the session: its harness, where it ran, its comms name, its place and when it last ran,
or its id until the launcher has answered or when no launch holds it. The press sends
only the session and the brief, so the place, the harness and model chip and Options
are shown off there. Nothing goes to `/api/resume` until the button. After a press the
button stays off until the session is read again once the resume has ended, and again
whenever a running launch starts or stops holding it, so a session the resume made live
can't be pressed twice. A session the launcher never launched leaves the button off and
says `Nothing to resume`. `/m/ui/box/name/<name>` fills the identity with that comms name,
ready to launch. A name that is a seat's identity (its `identity` row, or, for a name
with no scope, the one seat with that name in any scope) opens that seat instead, with
its preset and its place, as a pick of it in the seat palette does. A name that is no
seat's but the key of a project of kind `agent` puts the line on that project beside the
name. `/m/ui/box/project/<key>` puts the line on that project.
`/m/ui/box/seat/<seat preset>` puts that seat preset and its place on, by the preset's own
name; a seat that sets no `identity` fills its own name as the comms name.
`/m/ui/box/preset/<project preset>` puts that project preset and its place on, and the
launch takes the project's next free name; `/m/ui/box/preset/<project preset>:<name>`
fills `<name>` as the comms name instead. A bare colon separates the preset key from the
comms name. A preset that isn't there says so in one line in the box (`No seat
preset is named planner.`, `No project preset is named crew.`), and the rest of the box is
as on Home; when the presets file can't be read, the line says that, with the problem's
words, and the address is followed once a later read works, unless something was picked
meanwhile.

`/m/ui/box/again/<request id>` is the box on one earlier launch, to run it again. A line
at the top names it (`Run again` and the words of a past session's line, or its id when
the launcher has no entry for it), the place shows where it runs, and above the button
stands what the `Run again` card shows: the prompt whole, harness, model and effort, the
preset, where it ran, the permission rows off the defaults (a value that can do harm
first, in the warning colour) and what this install no longer offers. The button says
what a press does by the button's default place (`Run again in slot 3`, `Run again in a
new slot`, `Run again headless`, `Run again on the Sessions page`, or `Copy command` for
your terminal), and is off until the targets and the launch have been read. A press sends
that launch's request, as the card's `Run again` does, and nothing from the box: the text
box and `+` are off there. What is drawn is read again when the default place changes, on
a new launch and when the tab is shown, and at the press when it is old; an answer that
changed is drawn and the box waits for another press. The launcher checks the resolution
again before starting, for Run again and for a preset opened by address. A launch that
can't run again says why (`Can't run again: ...`) with the button off.

Run again keeps the rows you left out. It checks the defaults afresh for the place you
pick, so running an earlier terminal launch in a slot can pick up a default relaunch.

`/m/ui/box/edit-seat/<seat preset>`, `/m/ui/box/edit-preset/<project preset>` and
`/m/ui/box/edit-helper/<helper>` open Home with that preset's or helper's side sheet, as
its palette's Edit does, `/m/ui/box/new/project-preset` and `/m/ui/box/new/helper` an empty one, and
`/m/ui/box/new/helper/<helper>` a new helper filled from a shipped one, saved under a new
name. The sheet opens once the presets and the catalog have both been read; the box
beside it applies no preset. One that isn't there says so in the box (`No helper is named
tidy.`), as does a helper name two modules ship and a copy of the user's own helper
(`Only a helper that comes with a module can be copied.`). The address stays when the
sheet is closed or saved.

In box addresses, ASCII letters, digits, dots, underscores and hyphens can be written
as they are. A whole `.` or `..` segment uses `~2E` for each dot. Write other characters
as one tilde and two uppercase hex digits per UTF-8 byte, as in
`/m/ui/box/preset/crew:ops~3A2` for the preset `crew` and the comms name `ops:2`.
These addresses need the moxi-ui released with this launcher.

`Preview`, the last entry of the button's menu, previews the launch the button would
start where it points, without starting it, and shows the whole preview under the
box: every reason it would be refused, the harness and where it runs, the resolved comms
identity (when the launch binds one), the command, the
environment stamps, the first turn, the rows not applied or left out, the warnings, and
for your terminal the command to copy. While nothing refuses it and it runs in a slot or
headless, `Launch` under the preview starts it with the preview's ticket, and the line under the box follows it as after a press. Once the box, the place,
the preset, an option or where it runs changes, the preview says so in place of `Launch`.
A press of the button, or another preview, takes it away.

**Cloud.** With cloud installed, the caret offers `Cloud` after headless: a Claude Code
session on claude.ai, started from a link. The button then reads `Launch in the cloud`,
and a press sends only the place picked and the text in the box to cloud's start,
always for a link, never waiting on a session it starts itself. The row is dim, with the
reason, while `Scratch` is picked (a cloud session needs a project or a folder in a
git checkout) or a brief file is set (it starts from the box's text); picked before
either, the button falls back to the default and comes back to `Cloud` once it's gone. Any
other place is sent, and cloud refuses one it can't take. While `Cloud` is picked the
chip, `Options`, `Preset` and the `+` are off, and the lines under the box about the
launch form and `Run again` are hidden, all kept for the next launch; a dim line says what
a cloud session gets, since its permission mode is picked on claude.ai. Under the box
come every line cloud gives, in its order, then `Open the session`, a link you click (the
page never opens it), with its address under it, or cloud's refusal. The box keeps its
text, and nothing goes in the launch log, `Run again` or `Sessions`: the session runs on
claude.ai once you open the link and send the task.

Where cloud can take a notes pick, a `Notes` line under the box opens cloud's choices for
the project or folder picked: its own notes first and picked, each one cloud can't
give dim with its reason, and the button waits until they are read. A press sends only
what you changed from cloud's default; the picks start there each time the box is drawn,
and a move to another place picks its own notes again and keeps the other picks it can
still give.

`Options` beside the chip opens a panel with the form's other rows, in groups, with a
find field. Each row you change there is named on a `Changed` line under the box, with
`Reset`. The rows are those the catalog gives for the harness and the launch target the
button has (`/api/catalog` sends each target's answer where it differs), built again when
that target changes: a row the target doesn't take is not drawn and sends nothing, and a
value set in it is let go, unless the button moved to `Cloud`, which keeps it for the next
launch. The preset sheet, the palettes and a recent's card draw each row some target of
the harness takes, and `/api/form` fills those rows. A value that can do harm (skipping permission checks, no sandbox) is drawn in
the theme's warning colour wherever it shows, and picked by hand it is set only after
`Turn on`, for the one launch that starts with it. The panel also shows the session's
name, with an editor for its template that saves `name.template` or `name.templates`
through the shell's own settings, where a locked key is refused.

While an agent is on in the box (a seat or a project preset applied, or a comms name set),
Options starts with its card, a region named `Agent <name>`: the name, whether it runs
(`running in slot 3 · Open`, `running` in a session this launcher did not start, with `Open`
where one is known, or `not running`), and a row each for its model and effort, its
permissions and its tools in the chips' own words, and its skills: the names kept, or `All
skills` for an empty row, which keeps every skill. A row the harness has no setting for is
not drawn: Pi has no Permissions, only Claude Code and Codex take a list of skills, and
Tools needs a harness a tool limit runs on. A press on a row opens its group in Options. A
project preset that gives names in a row shows them in order, running, taken and next
(with comms, while no name is set); a preset shows what it sets off your usual, a value
that can do harm first, and the helpers a launch with it starts, each with `Edit`, and
`Copy` on a shipped one. `Edit` opens the preset's sheet and `Use no preset` takes the
preset off, keeps the place and lets go of a comms name the pick filled; an agent with no
preset of its own has the card without them. A preset that needs a fix says so on its card
in the presets file's own words, the problem and then the hint; while the form is refused
for it, its rows are not drawn, as the form then holds the harness's shipped values. What
is wrong in the presets file as a whole stands on top of Options in the same words, with
or without a card.

A pick of an agent in the menu of the box's place button opens Options by itself from
1100 px wide when the shell leaves enough room beside Home's column. The caret stays in the
box and the Options word names the agent for a screen reader (`Options, planner`). Closed
after a pick, Options stays closed until another agent is picked. A pick in the lists on
the line above, an address or `Start` in All agents opens nothing: the card is there when
you open Options. Options can be opened whenever it has something to say: with a preset
applied or a problem in the presets file, the word stands even when the launch form can't
be read or the catalog can't draw it, and Options then holds the fault, the card, `Edit`
and `Use no preset`, with no rows. It stays off on a past session and while `Cloud` is
picked.

The box's first line is its title: `Title`, then the name the session gets if you press now,
as its template renders it for the place, the seat, the model and the comms name, or the
name a preset or your defaults set. A template with a date or a time is rendered again each
minute while the page is shown. Pressing the title opens a popup: `This launch`, where a name
you type counts for this one launch (the title then says `for this launch`), then the same
template editor the panel has. Once that launch starts, or its command is copied, the box has
the template's name again; a launch that fails or is refused keeps what you typed. Emptying
the field saves no template. The title is not drawn while the box resumes a past session or
`Cloud` is picked, since neither sends a name.

Beside the harness and model sit two more chips. `Permissions` says whether the agent asks
before it acts, read from the harness's own rows for the place the button points to:
`Asks first`, `Edits without asking`, `Judges by itself`, `Only what's allowed`, `Plans
only`, `Doesn't ask`, Codex's approval and sandbox joined (`Asks first, can write here`),
and, for a value it has no phrase for, the row's own label and value. Any other permission
row set off its shipped value is counted (`Asks first, 2 more`), and the chip is in the
warning colour when one of them can do harm. Its menu lists the choices, then the counted
rows and `All of them in Options`. A value that can do harm asks first with `Turn on` in
the menu and holds for one launch, as it does in Options. A harness with no such row there
(Pi, Copilot) has no Permissions chip. `Tools` says which tools the agent may use, from the
tool limit: `All tools`, `Read-only`, `6 tools`, or `Some tools` when a built-in set or a
denied tool narrows them with no limit. Its menu offers `All tools`, `Read-only` and `A
list…`, which opens Options at the tool limit. It is drawn only on Claude Code and Pi, the
harnesses a limit runs on, and only with turns installed. A limit sets the permission rows
itself, so picking one lets go of the permission mode and allowed tools (on Pi, the
built-in set) and says so; while a limit is on, Claude Code has no Permissions chip. When
the box's row is too narrow for everything on one line, the Tools chip leaves first; at
720 px and under the chips wrap instead. Neither chip is drawn while the box resumes a past
session, and both are off while `Cloud` is picked.

Rows the form leaves at their shipped defaults are filled from the last launch of the
seat, else the project, else the folder picked. Options lists them in a `From last launch`
block, under the card or on top with no agent: each with its label, its value and `Clear`,
then where they came from; `Clear` on the last one takes the block away and leaves Options
open. The Options word counts them (`Options · 3 from last launch`, `Options · 1 · 3 from
last launch` beside a changed row), and is in the warning colour, said for a screen reader
too, when one of them can do harm. Each is also under its row in Options, with where it came
from and `Clear`. The comms identity filled is the one the newest launch
there of the harness the form is drawn for bound (a project's include those made through
its seats), even one comms now reports retired, whatever harness the last launch
ran, so it fills even where `[defaults]` or a preset sets another harness and no other
value does; it is always at the global scope: a project scope is never carried. Where
there is no such name, and for any harness but Codex, a seat named for one of its
project's agents that sets no identity is filled with its own name, else a project of
kind `agent` with its own key, any other with its `lead`, or with `<key>-lead` when
comms lists that name; the block is then headed `Default`, and the word says `by default`. A filled identity comms refuses a
launch under (held by a live session, reserved or retired) shows comms' refusal beside
it, in the block and under its row, as the launch would meet it. One whose name a
live session holds in a project scope shows a note there naming that binding, so you
pick its scope only if you mean it. A harness you
pick in the chip lets go of the values filled and fills the comms identity for that
harness, unless you set the identity yourself. Under the box,
`Run again` lists up to three earlier launches there; pointing at one shows what a click
runs today, and one click runs it again where the button places a launch. A launch that ran
on the Sessions page and that the button's place can't take runs there again, and its card
says so.

**The tool boxes on Home.** The `tools` component (`home_as: "tools"`, titled `Sessions`)
turns Home's desk layout on, so every desk with the launcher installed has it; the phone's
Home doesn't place it. It draws a box per tool (a harness: Claude Code, Codex and so on)
that has a running session, a launch that is starting, a plan meter, a note or a queued
job it alone can run. Tools with running or starting sessions come first, the most first,
then the rest, ties in the order of `installed_harnesses` and then by name. From 960 px of
Home's column the first box stands in a left column and the others under each other in a
right one; under 960 px, or with one box, every box takes the full width. A tool found
with no box is named in one line after the boxes, `Nothing running on`, then each by its
mark and name. With no box at all the first tool found has one that says `Nothing
running`; with no tool found either, `No tool found` and `Install Claude Code, Codex or
another tool Moxi can start, and it shows here.` For a screen reader the section is a
region named `Sessions`, and each box a region named by its heading.

A box's head has the tool's mark and name, and under it `5 running`, `5 running · 1
starting`, `1 starting` or `Nothing running`; at its right a meter for each plan window
Home hands the tool (a figure with a `max`; a figure without one is a count and is never
drawn as a meter), labelled without the tool's name (`5-hour`, `weekly`) and with its
figure (`18%`), and under them each note Home hands it, led by ui's amber diamond (`5-hour
limit fills tomorrow 5:51 PM, resets Wed 11:58 PM`). Its foot, only while queued jobs
wait that this tool alone can run (waiting, no command, not held, and `harnesses` this one
tool), says `1 job waiting. Next: build job 412`, linked to the whole queue.

Each session has one line: the time, its name, its context, its work and its state, on one
line in a wide box, the work on a second line in a box under 620 px, and the state and the
work on their own lines in a box under 380 px. Nothing on it is cut: a long name wraps.

- **Time**: `now` while turns says the session works (its tooltip `working since 3:52 PM`);
  else how long ago its last turn ended (`4m ago`, `3h ago`, `2d ago`; the tooltip `last
  turn ended 4 minutes ago`); else how long ago the last message was read (`last message 4
  minutes ago`); else `—`, `No message read yet`.
- **Name**: the name a fact gives, else the launcher's own, a link to where the phone's
  `Open` goes: the session's transcript on the sessions page, or without sessions its
  launch in the Launches section. `New`, after the name, marks a session launched from Home
  in this browser in the last 10 minutes, until its name is pressed here. A title the user
  gave the session comes before both (see `A session's title` below).
- **Context**: `22% full` from usage's `context` figure; past the launch's own limit
  (`warn_at`: `30%` of the window, `1x` the restart mark, `1.5x` and `2x` usage's own
  marks, none set as `1x`, `off` no limit) with ui's problem mark, the figure heavy and
  `context past its limit` for a screen reader; nothing without the figure or the number
  the limit needs.
- **Work**: the work a fact gives, linked; else the launch's round and stage
  (`billing-export B3`); else the first line of the last message, dim, cut at a word with
  the whole of it in the tooltip, led by `you: ` for the user's own; else nothing.
- **State**, the first that holds: words a fact gives under `@<name>` (comms' `waiting on
  you`, with the amber diamond); the words of the session's own fact when it marks them
  `yours` (turns' `waiting on you` for a session that asks you something), the same way;
  `goes cold 4:12 PM` for a session that waits with nothing
  keeping it warm (the tooltip says what it waits on); `waiting` for one that waits
  otherwise (`kept warm` in its tooltip when covered); turns' `working` or `idle`, or its
  words; `cold` when its cache has gone cold; else `running`. A launch that is starting
  has a line with `now`, its name, its folder's name and `starting`.

A box lists New and starting sessions first, the newest launch first; then those with
words under `@<name>` or words marked `yours`; then those `waiting`; then those that go cold, soonest first; then
the rest by the time since their last turn, working ones first and those with no time
last.

The waiting and held jobs no tool runs alone are one line after the boxes: `110 queued ·
26 builds · 28 checks · 56 commands`, then `2 held` with held ones. Pressed, it lists the
first 10 with what each can run on and its reason, and `The whole queue`. Before the first
answer the section says `Reading what runs…`; when `/api/running` can't be read it says
`Can't read what runs now.` and `Last read 4:12 PM.` over the last boxes; when `/api/queue`
can't be read, `Can't read the queue.` in the jobs line's place. It reports to Home the
queue's counts (`2 jobs running, 110 waiting` on the count line) and a count per tool
running a session, never anything that needs the user, and `unread: true` while
`/api/running` or `/api/queue` can't be read. It reads those two and `/api/launches` when
it is first connected and when the page is shown again, follows the topics `running`,
`queue` and `launches`, and draws its times again every 30 seconds with no read.

**A session's title.** A running session's line has `Rename` beside its name, drawn in
its place before it shows on hover or focus, so nothing on the line moves. It opens a
field in the name's place, with `12/80 · Enter keeps · Esc leaves` beside it. Enter keeps
the title on the launch's row, and an empty one takes the session's name back; Escape
leaves the field with nothing kept. The line shows the title once the page server has kept
it: until then it keeps its name with `Saving` under it, and a refusal's words there
after one. Home uses the saved title first, the name typed in the harness second and
the launch's own name third. The title also appears in Launches and on the phone's
Sessions row. It is the same for every tool, and
nothing is written into the tool or its files. The launch's name, its comms identity and
its request id stay as they were: the tooltips still name the launch in full, and nothing
that finds, wakes, messages or relaunches a session reads the title. A resume or a
relaunch takes its launch's title over; a fork or a child is another session and starts
with none.

`POST /api/title` with `{request, title}` trims and keeps up to 80 characters of
one-line Unicode text, including emoji. It refuses control characters and explicit
directional formatting. An empty or invisible title clears it. The route answers
`{refused: null, title}` with the title kept (null for none), or a `refused` with the code
`bad-title` or, for a request id the log doesn't hold, `unknown-launch`, each with words
the line shows. It takes the same checks as the launcher's other page acts and tells the
topics `running` and `launches`, so other open pages show the title with no reload.
`/api/running`, `/api/launches` and `moxi launcher log --json` carry `title` on each
launch, with `null` when no title is set.

**The Sessions row on Home.** The `running` component is the phone's: on the desk it reads
nothing and reports nothing, and the tool boxes (below) show the sessions. On the phone's
Home the row `Sessions` says how many launched sessions are running (`3 running`), and
shows nothing when none is. Its list is always open: each session led by ui's harness mark
(`<moxi-ui-harness>`, named `<harness_name> · <model>`), with its name, its model and where
it runs (the slot, `terminal` or `headless`, then the project or the folder's name), and
its cache when that is known, with no time, no message and no `Open`. A session's name is
its comms identity; else its launch name without the date and time a name template puts
first (`20261201-1614-hd-draft` shows as `hd-draft`); else, when that leaves nothing or the
launch has no name of its own, its folder and the time it started (`moxi · 04:13 PM`). A
session that waits on agents, subagents or open holds while its cache is warm, with
nothing set to keep it warm, comes first and says in heavy type when its cache goes cold
and what it waits on; the row then rises above the rows that need nothing. `All sessions
(N)` goes to the sessions page's list, or without sessions to turns' Live sessions; with
neither it has no `All sessions`, since the phone's Home shows no Launches list. The row reads
`GET /api/running` and follows the stream's topic `running`; that route is the one the
phone's gateway reaches, and it sends no path: a launch's folder goes by its name alone.
Each entry also carries `round_step` and `warn_at`, from the values its launch recorded:
`round_step` is `{round, stage, step}` for a launch made for a round's step (`stage` null
for a round's own step), and null for any other launch or a recorded value that isn't a
table with a text `round` and `step`; `warn_at` is the recorded context warning as text
(`1x`, `1.5x`, `2x`, `30%`, `off`), null when none was recorded. The answer also carries
`installed_harnesses`, `{harness, harness_name}` of each harness the launcher can start
whose program is found on the page server's `PATH`, in the launcher's catalog order; the
look-up is kept for 60 seconds, and the list is empty on an answer in `state` `error`.
Each entry also carries `model` and `effort`, the values the launch was made with as the
command line spells them, each null where the launch set none, and `harness_name`, the name
a person knows its harness by (`moxi.harnesses.display_name`, which follows a
`display_name` set in the `harnesses` setting); none is marked, so the phone gets them as
the desk does. `seat` names the seat preset the launch was made from,
null for any other launch; it is a name, as `identity` is, and not marked either. Home's
Seat palette reads it, with `identity`, to say which seats run; `/api/agent-names` adds the
seats comms says a session the launcher did not start holds. `next_keep_alive_at` says when keep-warm's next nudge
is due for a session it covers (`covered`): the moment its window opens, 900 seconds
before `cache.until`, written as `until` is (`2026-11-26T14:32:07Z`). A time already
past means the nudge goes at the timer's next ask, within about two minutes. It is null
whenever keep-warm would not nudge the session, and not marked.

**Keep warm on the row.** A session that waits with nothing keeping it warm (one of
those that come first) is a warning and nothing more: `goes cold at …` and `waiting on
…` on the phone's row, `goes cold …` on its line in its tool box, and nothing there to
press. Keep-warm is set when a session
is launched (`--keep-warm on`, a preset, or the launch form's `Keep warm`), not from the
row.

**What the Sessions row sends Home.** The row's component, `running`, is announced with
`about: "session"`, and each line it reports on the phone (see ui's `docs/home.md`, "The
row contract") also carries `items` and `figures`:

- an item for each session that waits with nothing keeping it warm, soonest cold first:
  `key` its launch's request id, `title` its name as the row shows it, `words` when its
  cache goes cold (`goes cold at 05:07 PM`, with `, est.` after a time that is estimated),
  `harness` and `harness_label` (its `harness_name`), `model` when the launch set one,
  `detail` where it runs (`slot 4`, `terminal` or `headless`). Such a session also gives
  the report `needs: 20`.
- a count for each harness that runs a session: `label` and `harness_label` the harness's
  display name, `value` how many, and `harness`; the most sessions first, a tie in the
  order the harnesses first come in the list.

**Facts from other modules.** The row reads only the launcher's own routes; what other
modules know of a session reaches it as facts Home hands it (the `facts` property), looked
up by the session's claim, `<harness>/<session id>`. A launch whose session id the
launcher hasn't learned yet gets none. The row and its item use the saved title, then
the typed name from Home, then the launch's own name. The item's
`key` stays the request id. A fact's `mark`, `working` or `idle`, is drawn as ui's
`<moxi-ui-mark>` beside the harness mark, only on a session with no state of the
launcher's own, so a session that waits, is kept warm or has gone cold keeps its own. The
line counts the sessions a fact says are working: `3 running · 2 working`. With no facts
the row draws what it draws without them.

**The names it gives Home.** The `launch-names` component (`home_as: "facts"`, `about:
"session"`, `order` 50) tells Home what each running launch is called, so that another
module's row can name a launched session. It draws nothing. It sends what ui's
`docs/home.md` asks of a facts component, a `moxi-home-facts` event: one fact for each
running launch, keyed by its session's claim, with `name` its comms identity, else its
recorded launch name without the date and time it leads with:

```json
{"facts": [{"key": "claude/<session id>", "name": "hd-draft"}]}
```

`/api/running` and its `running` topic carry `has_recorded_name` on each launch. The
component uses it to tell a recorded name from the folder and start time the launcher
generates. A launch gives no name when it has neither a comms identity nor a recorded
name, when its session id is unknown, or when another running launch holds that session.
The `session-titles` component gives Home each saved title by the same claim at
`order` 25, ahead of typed names from sessions (30) and launch names (50).

**Home's left side.** The `recent-sessions` component (`panel: "left"`, `order` 100) is
the Recent sessions section under Pinned. It lists the launches of the actor
`/api/places` reports that have a session id, ten of them, by newest activity (`last_at`,
else `created_at`, and then no time is shown). `Show all launches` includes workers.
A session already pinned is not repeated, and an entry a later launch
resumed is left out. A row shows its mark and name, its last activity's time, then its
harness, folder, slot and state. A Comms ask from the launch's address shows
`waiting on you`. A session waiting or about to go cold uses the tool box's words.
Other live sessions show `working` for 120 seconds after their last message, then `idle`.
An ended row shows `Resume` where it can be resumed, else the
launcher's reason. Each row carries `<moxi-ui-pin>`. The section reads `/api/places`
once, then `/api/sessions` and comms' `/api/mail-state`. It follows launch, running,
Comms roster and pin changes and reads again when the page is shown.

The `session-pin` component is the launcher's pin kind, `session`, keyed
`<harness>/<session id>`. With `key` it draws the pinned session's row in Pinned and
sends `moxi-pin-state`; an ended session stays pinned, greyed, with `Resume` where it
can. With `find` it sends `moxi-pin-options` for the Pin finder. All its blocks share
one read of the newest 200 launches with a session. Each refresh looks up pins outside
that page by session id. Home's Launches rows carry the same `<moxi-ui-pin>` beside `Resume`. It shows
on hover and focus and draws nothing on the phone.

When a session has no saved title, the desk tool boxes and the phone's Sessions row use
their own running entry if Home hands them a name or title the launcher reported for that
session while the page was open. If you type a name that exactly matches one of those
reports, the row shows its launch's own name.

Both launcher facts share a read of `/api/running` when placed, when the page is shown again and every
30 seconds while shown. At the desk it also follows the `running` topic. Hiding the page
stops the feed, including pending retries and queued reads. A read that fails or is
refused, or an answer in `state` `error`, reports null. The phone gets the same name facts
and the `has_recorded_name` field through the gateway route.

The count and the names come from the launch log and are never more than a few seconds
behind it. The cache, the latest message and what a session waits on are read by the page
server apart from them, in a pass over the 24 newest running sessions every 15 seconds and
whenever a session starts, ends or changes its id: the cache from cache's own reading of the
transcript, the message from the transcript's newest turn, read again only when the
transcript changed. The message is read for every tool whose transcripts sessions reads:
Claude Code, Codex, OpenCode and Pi, and Grok Build, Muse Code and Antigravity, which have
no cache to read and are found where sessions itself looks for them. A read that takes longer than 8 seconds is left for the next pass,
and the session keeps what was read before for up to 45 seconds. A slow or missing module
never holds up the count. The first look after the page server starts waits up to 3
seconds for these reads.

A session waits only while its own turn is closed. With turns, it waits on its subagents
and teammates at work, counted as keep-warm counts them; with none, and comms installed,
on the agents its comms name directs whose turn is open, or whose turn is closed while
they wait on subagents of their own (a Claude session's; a Codex session counts only by
its open turn); with neither, on the open holds of its launch chain, so a session at its
director cap with only holds open reads as waiting too. The directed agents are read wherever keep-warm's ask would read them,
so a session whose subagent nudges are spent still reads `kept warm` while an agent it
directs works, as the ask nudges it. Each comms read may take 2 seconds, and once comms'
daemon is found down the pass asks it nothing more. A waiting session reads `kept warm` when every step of
keep-warm's next ask that can be read without writing ends in a nudge, with an ask still
certain to come before its window shuts: its launch was made with `keep_warm` on,
cache's watcher says it asks keep-warm about the session, no run open on the launch, no turn open, a live
subagent, a directed agent at work or an open hold, a
case under its cap, nothing typed into the prompt box, and no ask since the session's
last request that ended without a nudge. Any
step it can't read counts against it, so the row says `goes cold` whenever a nudge is
not certain. These reads write nothing, send nothing to a session and never ask slots.

**The Queue row on Home.** The `queue-row` component (`home_as: "row"`, `order` 400, under
the Sessions row and above the shell's Health row) says in one line how many queued jobs
run, wait and are held by hand: `2 running · 3 waiting · 1 held`, naming only the counts
above 0. A held job waits in its group but is counted as held, not as waiting; an ended
job is not counted. Its report carries three count figures, `running`, `waiting` and
`held`, zeros included, and never needs the user. With no such job, and until the queue is
first read, it reports nothing and Home shows no row. When a later read fails, the row
keeps its last line until a read succeeds, as the Sessions row does. The row neither
opens nor links anywhere: the whole queue is still the `queue` block on the Modules page.
On Home's desk the row is placed and draws no line: the count line says the jobs, as the
tool boxes report them.
It reads `GET /api/queue` when it is placed and when the page is shown again, and follows
the stream's topic `queue`. The phone's gateway reaches no queue route, so the phone's
Home shows no Queue row.

**The Launches section on Home.** The `launches` component (`home_as: "log"`, `order`
999) is the last section of Home's desk, under a full-width heading of its own:
`Launches`, how many launches were made today (`5 today`, or `50+ today` when every launch
of the newest page is today's), then `, the newest that ended` (`none today, the newest
that ended` with none today; only the count once `All launches` is pressed), and at its
right `All launches` while there is more to show and, with sessions installed, `Past
sessions`, a link to the sessions page. Under it with no click are the five newest
launches of the page read that neither run nor start: those that ended, failed, went
stale before a session, or whose run isn't known; with fewer on the page read it shows
those and reads no older page. With none of them, and none addressed, it draws nothing,
heading included, unless launches run: then the heading and `No launch has ended yet.`
Each
has the time it was made (its date for an earlier day), ui's mark of its harness, its
name (named as a running session is, its full name and request id in its tooltip), its
preset, harness (by its `harness_name`), model and effort, and its state in a word: `spawning` or `failed` before its session
started, with `(stale)` beside a launch still starting long after it should have, then
`running` while its session is live and `ended` once it isn't. A failed launch has its
reason under it in the error colour. `Resume` stands at the end of the line of an ended
launch that can be resumed, a small button, open or not, and pressing it opens Home's box
without opening the line. `Run again` stands after it on an ended launch you may run
again: one you made that did not fail, is no relaunch, resume or fork, did not work in a
scratch folder and recorded where its values came from; a row that can do only one of the
two has that one. It is a link to `/m/ui/box/again/<request id>`, which shows what will run
and sends nothing until the box's own button is pressed. A screen reader announces each
link's visible words, the launch's name and its time to the minute in the shown zone and
clock. For an earlier day, it announces the date as well, and the date's tooltip shows
the full launch time. If the time is unavailable, it announces the link and launch name
alone. A plain press on either link goes there with no page load,
and one with a modifier key opens a new tab. Click a launch to open it: where it ran and its
comms name, its folder, `launch <request id>`, `Resume` on an ended launch that can be
resumed (opening Home's box on `/m/ui/box/resume/<session id>` without launching anything
itself), its reason, and for a live launch its
session's state, red when it needs a look.
`All launches` shows every launch read, running ones too, and reads the next older page of
the log in place, until there is none. Each launch has an address on Home, `#launch-<request
id>` (`/m/ui/#launch-<request id>`), which shows and opens its row, whatever its state, and
brings it into view; a launch
older than the rows read is read by its id and shown under them. `#launches`
(`/m/ui/#launches`) brings the list itself into view. When the box stops
watching a launch, or one is late, the line under the box names `Launches` with a link
to that launch's row. The section reads `GET /api/launches`, `GET /api/state` and
`GET /api/sessions` (matching each `/api/launches` page on `before`, or `?request=ID` for
an addressed launch, joined on `request_id`, and read again when a launch turns `running`
to `ended` or a new launch arrives; a failed read draws no `Resume` and no error), and
follows the stream's topics `launches` and `sessions`; each row of
`/api/launches` carries `name`, what the launch is called wherever it is listed,
`harness_name`, `model` and `effort` as `/api/running` gives them, and `again`, true when
the reader may run that launch again by the rule `/api/recent` holds to, in every page,
in the read by `?request=` and in the `launches` topic's rows. A row without `again`, from
an older launcher, draws no `Run again`. A log that can't be
read says so, and the report to Home says `unread: true`; else the report has no parts and
no needs. The phone's gateway reaches none of those routes: there the component reads
nothing and reports nothing, so the phone's Home shows no Launches list.

**Home's right side.** Ended today counts sessions that ended since midnight in the
shell's time zone. It opens Sessions, or Home's Launches list when Sessions is absent.
`GET /api/ended?since=<ISO>` answers `{count, items}` from the launch log's `ended` and
`gone` events. Each launch counts under its own session id. A session counts once, at
its newest end, and drops out of the count while it runs again. The items hold the
newest 100 ends. The tile says when the count is unavailable.

The feed shows launches with their harness and where they ran, queue jobs with their
state, and ends from the last 24 hours. Its items open their sessions when available.
The launcher follows its `launches`, `queue` and `sessions` topics while Home is open,
and refreshes the count at midnight.

**The Agents row on Home.** On Home's desk, the `agents` component is one row of agents:
anyone started by name. Pinned agents come first, in the order they were pinned; then
running agents, newest start first, then the rest by their last start, as many as fit the
row, then `All N agents` and `New agent`. `All N agents` always stands, as `All agents`
with no number while there is no agent to count: before the first answer, with none, and
when the agents couldn't be read. A pin is ui's: of the kind `agent`, its key and
label the agent's name, kept with the shell's other pins and heard on the topic `ui.pins`,
so a pin made in another tab moves the tiles at once with no other request; a pin whose
agent the read doesn't hold draws nothing and stays. The first tiles wait for the pins at
most 500 ms after the row's own read, so they don't change places as the page opens. When
a pinned name is one of the names only the log knows that the read left out, the row reads
once more with a `limit` that takes them all in, and keeps it, once for each set of pins.
A tile carries no pin control. Each tile
has the agent's name, where it works and its state (`running`, the word Home's facts give
its session, `not running` or `folder missing`; words a fact gives under `@<name>`, comms'
`waiting on you`, come first while the agent runs, with ui's amber diamond, and so do the
words its newest session's fact marks `yours`), with its acts. Each act is a link to an
address under Home, so it opens in a new tab too and starts nothing by itself: the box
does, on its press. A running agent has `Open` (its newest launch, `#launch-<request id>`).
A seat has `Start` (`/m/ui/box/seat/<seat preset>`) and `Edit`, which opens the preset's
side sheet (`/m/ui/box/edit-seat/<seat preset>`). A name only a project preset starts has
`Start` through that preset under its own name (`/m/ui/box/preset/<preset>:<name>`), so the
launch takes that name and not the preset's next free one, and `Edit`
(`/m/ui/box/edit-preset/<preset>`). A name only the launch log knows has `Run again`
(`/m/ui/box/again/<request id>`), on the newest of its launches that can run again; with
none, `Start` opens the box with the name alone (`/m/ui/box/name/<name>`) and says so, as
it does for an agent project with no preset, where the box takes the project's place too.
An agent whose folder is gone has `Edit` of its preset and no `Start`; an agent project
whose folder is gone has no act.
`All N agents`, or `#agents` (`/m/ui/#agents`), opens All agents in place: search, the
filters All, Running, Own folder and In a project, and a row per agent with the tile's
acts and where its settings come from when two sources hold its name. A name several
presets start, seat or project, has a line under it for each: `settings from seat preset
planner`, `also the seat preset planner-codex`, `also the project preset crew in proj-a`.
Each line has that preset's own `Start` and `Edit`, a project preset's `Start` under the
row's name; while the name runs a line has `Edit` alone, and `folder missing` takes only
the `Start` of the preset the row's settings come from. Each act's name for a screen reader
says what it uses (`Start planner from seat preset planner-codex`, `Edit project preset
crew`), and no name, word or line is cut. `New project preset`
(`/m/ui/box/new/project-preset`) stands under the heading. Helpers (child presets) are at
its foot, each with where it comes from, the shipped one it replaces, the helper it starts
from and how many presets attach it: `Edit` on your own (`/m/ui/box/edit-helper/<helper>`),
`Copy` (`/m/ui/box/new/helper/<helper>`) and `Edit` on one a module ships, none on a name
two modules ship, and `New helper` (`/m/ui/box/new/helper`). All agents opens in every
state: with no agent it says `No agents yet.` in place of the search, the filters and the
list, and `The agents could not be read.` when the read failed; when the helpers couldn't
be read the foot says so, and both New links stand. The helpers are read as All agents
opens, and the agents and the helpers again when the pointer or the focus comes into it, at
most once in 5 seconds, so what a side sheet saved shows there.
Each agent's row has ui's `<moxi-ui-pin>` beside its name, `Pin` or `Pinned`, named `Pin
<name>` or `Unpin <name>`; `Pin` shows while the row is hovered or holds the focus, and
always on a device without hover. Pinning changes the row on Home, not All agents' order;
the helpers have no pin.
`#agents?project=<key>` opens it on the agents that work in that project only, with
`In <key>` and `Show all` beside the filters; a key no agent works in shows none.
`New agent` saves a seat preset under the name, its comms name the same, in its own
folder, in one of your projects or with no set place. `Pin it to Home`, ticked as the form
opens, pins the agent once the save is answered as saved, also when the form was closed
meanwhile; a refused save, or one whose outcome isn't known, pins nothing. When the pin is
refused or not answered, the line under the row says the agent was saved, then what the pin
came to. `Its own folder`, offered and picked
while projects can make one and its agents folder is set and can be used, makes a folder
with the agent's name in the agents folder, adds it to projects as a project of kind
`agent`, and saves the seat preset that starts there, in one press; when any of the three
fails, none is left, and the form says what stays if something does. While the agents
folder can't be used, the form offers the other two choices and says why, with `Open
Settings`. The form waits at most 10 seconds for each of the two reads it makes as it
opens, then goes on as if that read failed. A save has no time limit; while it is out the
form says so. Cancel always closes the form and the save goes on: its outcome, with the
agent's name, comes on the line under the row, and never changes a form opened after it.

**At its start** shows what each package adds and updates Moxi's estimated total when you
change a switch. Your own instruction files appear on a separate line outside that total.
You can save while a count is running or after a count fails. If the form can't read the
list of start texts, it uses your defaults and offers **Try again**.

The row reads `GET /api/agents` when it is placed, when the
page is shown again and on the `launches` topic, at most once in 5 seconds, and keeps its
tiles while a read is out, so the page never waits for it. On a real launch log of about
23,000 launches and 350 names a read takes some hundreds of milliseconds. The phone's Home
has no Agents row.

`GET /api/agents?limit=N` joins four sources by name, writing nothing: seat presets, the
names project presets start (their `identity`, else the first name of their sequence and
their project's associated agents), names in the launch log (a name whose launches all
failed is left out) and projects of kind `agent`. A preset that isn't listed (see
"Listed" under "Presets") gives no row and no line of its own, though a name it shares
with a listed seat stays as the seat's row. Every launch's row records whether the run
queue made it (`queued` in its values; a relaunch, a resume and a fork keep what the row
they come from says, and a row from before the mark is read as the queue's when it holds a
wall-clock bound). A launch the queue made gives its name only through a preset that says
`listed = true`; any other launch gives its name through a listed preset, through none,
through one the file no longer has, or, through a preset that isn't listed, when you made
it. A running queue agent still has its line in its tool's box, which reads the running
launches. It works without projects or comms,
with what it has. It answers `state` (`up`, or `error` with `detail`), `agents`, `total`
(every row), `more` (the names only the log knows, none running, past the newest `limit`,
200 unless given; a limit below 0 counts as 0), `projects` (whether projects is installed) and `unread` (why a source,
the presets file or projects, couldn't be read, or null). Each agent has `name`, `settings` (where its settings
come from: `seat`, `preset`, `log` or `agent`), `sources`, `seat` (the seat preset Home's
box opens on the name, or null), `seats` (every seat preset under the name, by preset name),
`presets` (`{name, project}` of each project preset that starts it), `project_key`,
`cwd`, `works` (`own`, `project`, `folder` or null), `folder_missing`, `harness`, `running`
(how many of its launches run), `open` (the newest running launch's request id),
`session` (`<harness>/<session id>` of that launch), `last_started`, `last_request` and
`again`: the request id of the newest launch under the name, in any spelling the row
joined, that you may run again, or null. It is seldom `last_request`: a failed launch, a
relaunch, a resume, a fork, a scratch launch, another user's and one that recorded no
sources can't run again, and neither can a launch the queue made. The log is read in one
query, however many names it holds, and the rule above is a condition in that query.

`GET /api/agents-dir` says where New agent would make an agent its own folder, making
nothing: `own_folder` (whether projects is installed and offers interface 4; false, with
the rest empty, while it is absent, older or won't load), `path` (the agents folder that
projects' setting `agents_dir` names, or null), `exists`, and `problem` and `hint` (why it
can't be used now, or null). `POST /api/new-agent` with `{name}` makes the folder, the
project and the seat preset `{identity: name, project: name}`, in that order, the preset
last: a seat whose name or `identity` is the name in any case refuses before anything is
made, and a preset that can't be saved takes back the folder and the project. A body's
optional `start_text_off`, a list of at most 256 names, goes into the seat preset as it
is, an empty list too, and into the check before anything is made, so one that names
`launcher` is refused there; left out, the seat has no list of its own. It answers
`refused` (null when made), `name`, `path` (the agent's folder, null when refused),
`left` (a sentence for each thing a refusal leaves) and `warnings`. Neither route is the
phone's gateway's. A page server stopped between the writes leaves the folder, or the
folder and its project, and no seat preset: remove the project on the Projects page, then
the empty folder.

**A launch's start count.** Two routes give the page what `moxi launcher preview` counts
(A launch, above), turns' figures and words as the command line has them; they add up and
round nothing of their own, send no start text and change nothing. Neither is the
phone's gateway's. Both answer `state`, `detail` and `why`: null, or `no-turns`,
`old-turns`, `refused` or `failed`, with `detail` saying why.

`GET /api/start-texts` asks no package: `names`, the entries of turns' start plan in
order, each `{name, label, fixed}` (`fixed` is `always there` for `launcher`, null for
the rest), empty without turns at interface 18; and `off`, the names `[defaults]` leaves
out.

`POST /api/start-count` counts a launch not saved yet. Its body is `launch`, the launch
as `/api/preview` takes it; `own_folder`, true for a folder of its own under projects'
agents folder that may not be there yet, named by `launch.values.identity` (a preset's
name, else refused); `off`, the names switched off (at most 256; left out, the launch's
own list); and `count`, the id an earlier answer gave. The tool and all else the launch
leaves unnamed come from your defaults; a launch with no place is counted in your home
folder, with `is_home` true. It answers `count` (the id), `harness_name`, `is_home`,
`reached`, `total_tokens`, `at_least`, `used_tokens`, `room_tokens`, `rows`, `unlisted`
(the modules off for every agent, by label), `own` (your own instruction files:
`is_known`, `total_tokens`, `at_least`, `every_project_tokens`, `this_folder_tokens` and
up to five `reasons`, then how many more), `estimate` (`Estimated from the text itself.`)
and `not_counted`. Without a count the figures are null and the lists empty. A row has
`key`, `name`, `label`, `kind`, `tokens` (null where not known), `is_off`, `is_locked`
(start-list text on a launch no start text reaches, its tokens null), `about` (its words)
and `fixed`: null for the row that has a name's switch, its first row of text or of no
known kind, whose `key` is the name, else why it has none (`always there`, `no switch
yet` for a skill, `no switch here` for tools, `with the switch above`).

The page server keeps each count in its memory for ten minutes from its asking, eight at
most, under the id it answers: the same `launch` and `own_folder` with that id count again
with another `off` without asking the packages. Any other body is asked anew, with a new
id, so an id that is gone is no error.

**On the Projects page.** With projects' page in the shell too, the launcher's
`project-facts` component gives that page what the launcher knows of each project. A
project's row counts the launched sessions running there (`2 running`). An opened project
shows:

- in `Agents`, after its lead, where the lead runs (`running now in slot 4`), when a
  launch under the lead's name runs there. The launcher knows only its own launches, so it
  says nothing of an agent with none: that agent may still run somewhere else.
- `Agents here`: each agent from `/api/agents` that works in the project (its place is
  the project, or one of the project's presets starts it) with All agents' state word
  (`running`, `2 running`, `not running` or `folder missing`; the page has no session
  words from Home's facts), in All agents' order, at most six lines: past six, the first
  five and `<n> more`. Its link, `All agents`, opens `/m/ui/#agents?project=<key>`, where
  Open and Start are. When no agent works there and `/api/agents` left no older log-only
  names out (`more` is 0), it says `no agents work here` with no link; when `more` is
  above 0, a project with none in the answer says `no running or saved agents here` and
  keeps its `All agents` link, and a project with agents shown links as `Older ones are
  in All agents`.
- `Launch`: the project presets that name the project, by name, in the order Home's
  Project palette lists them (`presets atlas-api, atlas-api-review`; `preset atlas-api`
  for one), or `no preset`. None of them is what a launch there applies: a project preset
  applies only when it is picked on Home. Then when a launch there was last made (`last launched
  today 18:45`), and how a launch there names its session, from the project's own
  template (`names sessions like atlas-api-own, its own template`) or the one for every
  project. The row only shows them: presets are set in the presets file and the template
  on Home.
- `Sessions`: each launched session running there, newest first, with where it runs
  (`slot 3`, `headless`, `terminal`) and, with sessions installed, when it was last
  active. Remove's step says they keep running. Each of these lines says, as a typed
  field, that its session runs now (`runs`), and its `last active` part that it holds
  only while the session is not in a turn (`idle_only`). The launcher reads no turn
  state: with turns installed, the page joins turns' word in place of that part (see
  projects' README, "Facts on the Projects page").

The component reads only the launcher's own routes: `/api/running` when it is placed, on
the launcher's `running` topic and every 30 seconds; `/api/presets` when it is placed
and every 30 seconds; and, for the opened project, `/api/last`, `/api/name` and
`/api/agents` when it opens and every 30 seconds. While the page is hidden it reads
nothing. A read that fails drops only what it fed, until the next one works: the presets
failing drops the preset clause. A time that can't be read is left out, never guessed.
The project's `last active` time comes from the sessions running there, so without
sessions the launcher gives the row no time.

A launch from the box runs with the shell's environment, so its harness
must be on the shell's `PATH`; the preview says which `PATH` it searched when it isn't.
The page server starts when the shell's home, or a page showing one of the launcher's
pieces, is first opened and stops once
nothing has used it for a while.

## In the Claude apps

With its `connector` extra, the launcher gives the `work` section of `startup`, the
connector's own tool that a new chat in the Claude apps calls first. It serves no tools
of its own.

```sh
moxi install launcher --with connector
```

That installs `moxi-launcher[connector]`, which brings the connector, Moxi's public MCP
host, and the launcher's own `secrets` extra: secrets, whose chat redaction every line of
the section goes through. The connector's README, under "Using
it from a Claude app", has the line to put in the app's memory.

The section, titled `Agent sessions running`, reads the launches running now from the
launch log and the process table, and shows:

```text
Agent sessions running
8 sessions run now in 2 projects.
webshop: planner, builder, reviewer, tester and 2 more.
docs: tidy-up and proofread.
```

Each session is named by its comms identity, else by its launch name. Projects with the
most sessions come first, up to four, each naming up to four sessions; launches with no
project key are listed under `no project`, and one more line says how many projects
were left out. With nothing running it says so in one line. A line too long for the chat
names fewer sessions.

While secrets is missing, or one of its chat sets can't run, the section is off: it
shows nothing, and the `launcher redaction` row of `moxi connector status` and `moxi
doctor connector` says why. A launch log that can't be read shows the section as one
line saying it couldn't be read.

## Commands

| Command | Does |
|---|---|
| `moxi launcher run [--seat N \| --project-preset N] [flags] [--leave-out ROW ...] [-- extra]` | launch a session |
| `moxi launcher preview ... [--json]` | print the command, resolved comms identity and environment a launch would use, and an estimate of what its agent reads at its start |
| `--leave-out ROW`, on `run` and `preview`, repeatable | leave a catalog row out of this launch, whatever `[defaults]` or the preset sets |
| `--child NAME`, on `run` and `preview`, repeatable | turn the child preset NAME on for this launch, with its saved settings; `--leave-out child.NAME` takes one out |
| `moxi launcher log [--limit N] [--before TIME] [--json]` | the launch log, newest first; each line ends with how the launch's process ended once it has, in `end` under `--json` |
| `moxi launcher log --table runs\|exits\|holds\|declarations\|queue [...]` | the runs (with their events), the exit log, every hold, the declarations, or the run queue's events, newest first |
| `moxi launcher declare NAME --owner OWNER --kind lead\|one-off [--approved POINTER] [--json]` | the step before an agent launches another: test the name, record the answers, print the mark |
| `--declaration ID`, on `run` | the mark `declare` printed for this launch |
| `--said WORDS`, on `run` with `--declaration` | quote the yes the user gave in this session to a request the allow list holds |
| `moxi launcher allow [--on \| --off] [--add NAME]... [--remove NAME]... [--door DOOR] [--json]` | change the allow list: at once in your own terminal; from an agent, a request for your approval |
| `moxi launcher allow --request ID [--said WORDS] [--json]` | make an approved change of the allow list, once |
| `moxi launcher answer ID yes\|no [--words TEXT] [--json]` | answer a request of the allow list at this machine's terminal |
| `moxi launcher answer ID yes --said WORDS [--json]` | from an agent, quote the yes the user gave in this session to a module's request |
| `--round R --step S [--stage B<n>]`, on `run`, `preview` and `queue add` | launch a round's step, in its folder on its tier's model (see "A round's step") |
| `moxi launcher presets [list [child] \| show NAME \| check] [--json]` | list, show (with a project preset's agent names) or check the presets; `list child` includes origins, shadows and attachment counts |
| `moxi launcher presets set seat\|project\|child NAME [ROW=VALUE ...] [--unset ROW ...] [--json]` | write the rows given to one preset, making it when missing, and remove the rows `--unset` names; child reports use dotted keys such as `report.to` |
| `moxi launcher presets remove seat\|project\|child NAME [--json]` | take one user preset out of the file; removing a child shadow reveals the shipped child |
| `moxi launcher presets --project KEY [--json]` | a project's agents, each beside the seat whose identity is its name (needs projects) |
| `moxi launcher catalog [HARNESS \| presets] [--json]` | the flag rows this install offers, with their values, defaults and yours; with `presets`, the keys each kind of preset takes beside them |
| `moxi launcher handoff dir [--json]` | this session's handoff folder |
| `moxi launcher handoffs [--key KEY] [--json]` | a key's handoffs, newest first, and which still wait; a `--key` in the folder of its newest launch |
| `moxi launcher deliver REQUEST_ID --pid PID` | internal: the detached process that sends a launch's first turn |
| `moxi launcher run --machine NAME [--request-id ID] [the launch's words]` | launch on a recorded machine, through the launcher there (needs machines) |
| `--machine NAME`, on `show`, `log` and `signins` | read that machine's, over ssh |
| `moxi launcher log --all-machines [--limit N] [--before TIME] [--json]` | every recorded machine's launches and this one's, together |
| `moxi launcher signins [--harness H]... [--json]` | whether each harness is installed and signed in, read with its status command |
| `moxi launcher serve` | internal: the far side of a launch or a read another machine asks over ssh |
| `moxi launcher relaunch --self --handoff FILE [--dry-run] [--json]` | arm a relaunch of this session, with its handoff |
| `moxi launcher relaunch --self --dry-run [--json]` | whether this session can relaunch itself, and whether a run is open |
| `moxi launcher relaunch SESSION_ID \| IDENTITY [--handoff FILE] [--dry-run] [--json]` | relaunch a session you direct, with a handoff for its new session |
| `moxi launcher relaunch --status RUN [--json]` | a run and its events |
| `moxi launcher relaunch --stop RUN [--json]` | stop an armed relaunch run |
| `moxi launcher relaunch --from-record RUN [--json]` | start again the session a failed relaunch exited |
| `moxi launcher previous [--json]` | the session id this session replaced, when the launch log can identify it |
| `moxi launcher exit-session SESSION_ID\|REQUEST_ID [--dry-run] [--json]` | exit a launched session |
| `moxi launcher exits [--limit N] [--before TIME] [--json]` | the exit log, newest first |
| `moxi launcher sessions [--limit N] [--before TIME] [--json]` | past launches, and which can be resumed |
| `moxi launcher resume SESSION_ID [--slot N] [--brief TEXT \| --brief-file FILE \| --plain]` | launch a past session again, resumed, the brief its first turn; with `--plain`, none |
| `moxi launcher fork SESSION_ID [--target headless\|slot\|terminal] [--slot N] [--brief TEXT \| --brief-file FILE] [--handoff-to FILE] [--warn-at MARK] [--wall-clock-s SECONDS] [--json]` | start a new session from a copy of a session's conversation |
| `moxi launcher park [--wait-s SECONDS] [--dry-run] [--json]` | exit the sessions in slots and reserve their slots |
| `moxi launcher restore [SLOT ...] [--dry-run] [--json]` | resume parked sessions into their reserved slots |
| `moxi launcher unpark SLOT ... \| --all [--json]` | give up parked slots without restoring them |
| `moxi launcher clear-expired [--session ID] [--dry-run] [--json]` | the expiry ask of every live launch that recycles on expiry, or of the one whose current session is ID, now |
| `moxi launcher keep-warm --session ID [--dry-run] [--json]`, `keep-warm --dry-run [--json]` | the keep-warm ask of one session now; with `--dry-run` alone, of every live launch keep-warm is on for |
| `moxi launcher keep-warm hold NAME`, `release NAME`, `holds [--json]` | this session's named holds |
| `moxi launcher watch [--dry-run] [--json]` | one pass of the watch now: tell a queue stop, its end, a lead gone cold with work out, a keep-warm cache that can't be read, or a launch on a model usage can't price (see "The watch") |
| `moxi launcher memory` | show the memory timer's last saved reading and shortage update |
| `moxi launcher show [SESSION_ID\|REQUEST_ID] [--json]` | a launched session's state, and whether it needs a look |
| `moxi launcher queue add --brief-file FILE [settings] [--json]` | queue a launch: the brief copied in, its settings checked and kept beside it (see "The run queue") |
| `moxi launcher queue tick [--json]` | one tick now: settle ended runs, tell what they owe, and with the switch on launch what has room |
| `moxi launcher queue list [--json]` | the rotation entries, then the jobs running, waiting in walk order (by urgency level, see "Urgency levels") with positions, and last ended |
| `moxi launcher queue first JOB [JOB...] [--clear] [--json]` | put waiting jobs ahead of the rest of their level and rank in the order given; `--clear` puts them back in added order |
| `moxi launcher queue replace JOB (--brief-file FILE \| --command -- ARGV) [settings] [--fresh] [--json]` | give a waiting, held or continuing job a new brief or argv and new settings in its own row, its place, urgency, rank, runs, state and waiters kept (see "Replacing a queued job") |
| `moxi launcher queue show JOB [--json]` | one queued job: settings, state, walk position, level, runs and events |
| `moxi launcher queue hold JOB [--reason TEXT]`, `release JOB` | hold a waiting job by hand, and let it go |
| `moxi launcher queue remove JOB [--end]` | take a job out; `--end` ends a running job's run first |
| `moxi launcher scratch list [--json]` | every folder under the scratch root, its owner, state and what keeps it, and unfinished trash entries (see "A launch's scratch folder") |
| `moxi launcher scratch remove [--owner-gone] [--json]` | sweep removable scratch folders now, under the timer's checks; `--owner-gone` also folders whose owner row is gone |

`--dry-run` takes an act's checks and writes nothing. `--json` prints the verb's data, its
outcome word among it.

Exit codes: 0 done (a relaunch armed or relaunched, a session exited); 1 a start that
failed, or an act that ended in a failed outcome (`at-dialog` among them); 2 bad
arguments or a bad value; 3 refused (with nothing written when it was refused before the
launch's row, else the row says why); 75 a lock held past its wait (the launch log's,
slots' or projects'), comms' daemon not answering, an act held because the session is not
quiet now, or a run still going when the call stopped following it: trying again may
work.
A refusal prints one line ending in a short code, such as `[off-posture]`, and a hint.

## Optional links

| Module | With it | Without it |
|---|---|---|
| turns | the first turn delivered once the session is ready; Codex session ids learned; under its Codex host a Codex seat's identity block in its start context and its instructions as the thread's developer instructions; the handoff lines at a seat's start, resume or clear; the line a handoff holds about its session, read at a turn's end; a line for each child that starts only when asked; every act on a launched session; what each running session waits on, in its tool box and on the phone's Sessions row; with interface 18, `preview`'s estimate of what a launch's agent reads at its start, at 3 characters a token on Claude Code and 4 on other tools, the tool's own prompt and tools and other tools' servers not counted | the brief is the opening prompt; no readiness, no pointer, no line kept about a session; a Codex seat gets only its `AGENTS.md`; Codex session ids unknown; no relaunch, exit-session, recycle or keep-warm; no session reads as waiting; `preview` says in one line that nothing was counted |
| comms | identities, scopes, directors and the `with:` start posture; a headless launch with an identity, and the `headless_exit` row; a director's relaunch, and notices of a failed relaunch; the relaunch line under a held send to a cold session the sender directs; a director waiting on its agents, in its tool box and on the phone's Sessions row; a keep-warm launch kept warm while its agents work; with interface 9, the allow list's requests, read from the replies to them, and its notices | plain harness launches; `with:` and `director` refused; relaunch with `--self` only, its failures recorded only; a session waits on its subagents only; with the allow list on, an agent's `declare` of a name not listed is refused `no-door` |
| slots | `--target slot`, `--slot`, and answering the startup screens you turn on; relaunch, and answering the exit dialog | `terminal` and `headless` only; no relaunch, and an exit stops at the exit dialog |
| cache | the `keep_warm`, `recycle_on_expiry` and `handoff_before_expiry` rows, and a director's relaunch refused while the session's cache is warm; each running session's cache in its tool box and on the phone's Sessions row; the doctor rows `keep-warm.timer` and `session.clock` | the three rows are unavailable; no session reads as kept warm |
| projects | `project` keys, a project's agent listing, a directory's project key; with ui, the launcher's facts on the Projects page; the Projects and Topics groups of Home's place menu and its agent homes; a project added on the page shown in Home's box with its lead | `cwd` paths and scratch launches only; the place menu holds Agents and Neither alone |
| notes | the `notes_dir` row, and notes' handoff folder; a launch notes gives no notes directory has none; the `inbox` row, a launch in a new inbox one-off, with the Inbox group of Home's place menu, `New inbox folder` and the kept inbox folders, and its Topics group | the launcher's own handoff folder; no `inbox` row, Inbox or Topics group |
| memory | the `memory_snapshot`, `memory_snapshot_session` and `memory_snapshot_sandboxed` rows: a launch on a memory snapshot, and its OS sandbox (see "On a memory snapshot") | the rows are not offered |
| usage | the `warn_at`, `recycle_at_limit`, `stop_at`, `stop_at_commit` and `hand_in_root` rows; a queued run's 1x notice and harness-specific queue stop; the watch's tell of a launch on a model usage can't price, with the watch on or off (interface 18, see "The watch"); the safety limit on context, stamped on every launch and told to whoever leads a launch past it plus 10 (interface 21) | the rows are not offered; queued runs run unmarked, the gap shown; no unknown model is told; no safety limit is stamped or told |
| ui | Home's box, tool boxes, Sessions row, Queue row and Launches section, the sessions and queue blocks on the Modules page, and its state views on other pages | the command line only |
| sessions | the latest thing said in each running session, in its tool box; a session's name there, and the phone's `All sessions`, go to the sessions page; the Launches section's `Past sessions`; with interface 7, a yes quoted with `--said` looked for in the session; with interface 22, the line a handoff holds about its session, kept as its description (see "Handoffs") | a session's name goes to the launch's row in Home's Launches list, and the phone's `All sessions` to turns' Live sessions, or with neither it has none; no `Past sessions`; a quoted yes is recorded `unchecked`; no line about a session is kept |
| cloud | `Cloud` under the caret of Home's box: a session started on claude.ai from a link, through cloud's start; with interface 2, its `Notes` line | no `Cloud` choice |
| connector | the `work` section of the connector's `startup` tool in the Claude apps; it brings the `secrets` extra (see "In the Claude apps") | no section |
| secrets | the chat redaction the `work` section's lines go through | the `work` section is off |
| rounds | the watch tells a round's lead whose launched session went cold with work out (see "The watch"); a marked job gets its confirmed round folder as a usage stop root; the queue's memory gate counts a running check's scopes up to the peak the check line expects of it (a rounds that offers interface 3); `--round`, `--step` and `--stage` launch a round's step, and each tick pulls round work into the queue (interface 2, see "A round's step") | no round stop root is stamped; the watch tells no lead, though it still tells a queue stop; the gate counts each check's scopes up to their own bounds; `--round` is refused (`needs-rounds`) and the tick pulls nothing |
| fleet | `--lead-fleet` gives the seat the fleet lead's role, task paths and tool list. The row also needs turns. Relaunches and resumes keep it, and forks drop it. | the row is not offered |

On Claude Code, Pi, hosted OpenCode, and ACP, the launcher puts fleet's full text
before the seat's own instructions. It reads the installed modules at launch,
relaunch and resume. The text stays with the seat across clears and compactions.

Codex under turns' host gets fleet's full text the same way, first in the thread's
developer instructions (see "A Codex seat's instructions"). The list of modules is the
one read at launch, relaunch or resume, where fleet's start row read it again at every
clear. In the live check, Codex kept the full text through a compaction.

A Codex launch with a comms name whose comms wrapper takes no instructions file, and
installs with an older fleet, use fleet's start row.
If neither channel is available, the launcher warns. `moxi fleet show` prints the
current text. `start_text_off = ["fleet"]` turns off fleet's start row. To turn off
delivery with the seat's own instructions, turn off `lead_fleet`.

An agent role a preset names is looked for in the harness's own agent folders, the user's
and the project's.

With comms installed, comms keeps the name `console` for the launcher's own notices, so
no session can take it.

A launch with an identity runs under comms' wrapper, `moxi comms claude` or `moxi comms
codex` (which needs turns' Codex host), in this terminal or a slot, or headless where
comms' wrapper takes its headless flags (see below). Each wrapper (`claude`, `codex`,
`opencode`, `pi`, `acp`, `terminal`) gets `--name`, `--scope`, the director flags, then
`--steered-by` and `--lead` where it takes them (see "Who may steer it" under Presets).
Before anything is written the launcher asks comms about the name: one held by another
session, reserved for a module or retired is refused (3), naming who or
why. When comms can't reach its daemon, or gets an answer from it that it can't read, the
launch is a try-again (75), since the wrapper would stop before the harness starts. A
Codex launch with an identity takes no extra flags, since comms' Codex wrapper takes only
its own. When the wrapper ends before the harness starts (comms' daemon stopped after the
check, say), its words show where it ran and the row ends `failed` with `comms-offline`
(75), `comms-no-answer` (75: the daemon didn't answer the bind in the wrapper's wait),
`identity-taken` (3) or `comms-failed` (1). The launcher waits for the bind as long as
comms says its wrappers wait, and 5 s more. A wrapper that never starts the harness
without the name and is still alive then, the name not its own, ends the row
`comms-failed`. One that starts the harness anyway after its wait leaves the row
`started`. On `--target acp` a new launch knows no session id while it waits, and a holder
that has found no session yet names none, so a hold counts as the launch's own only once
turns also finds the launch's own ACP host, which comms' ACP wrapper starts only after
it has bound the name. Two launches of one name at the same moment then end with one
bound and given its first turn, and the other `identity-taken` (3) with none. A resume
is told by its session id, which its row and its holder both name from the bind on.

**A headless launch with an identity.** Where comms' wrapper for the harness takes
`--headless` (comms' API lists the harnesses in `HEADLESS`: Claude and Codex in a comms
that takes both), `--target headless` with an identity runs `moxi comms claude --name N
... --headless --brief <first turn>` in turns' Claude host, or `moxi comms codex` the same
in turns' Codex host, detached as any headless launch is, its output in the run log. A
headless Claude launch passes no `-p` (the host runs each turn as its own `claude -p`
run), and a continued or forked one works as with a person: `--resume <id>`, or
`--resume <id> --fork-session` beside the new session's id. The session holds its name between turns, takes mail, and ends by its exit
rule: the `headless_exit` row, one `--exit` per value (`done`, `cold`, `idle=<D>`,
`after=<D>`, D like `90m` or `2h`). Unset, comms' default applies: the session ends once
its brief and the mail that reached it are done. The launcher checks the values with
comms' own parser before anything starts, so a bad one is refused (2) in comms' words,
and a rule with `idle=` or `after=` and no `cold` gets a warning: mail sent once the
session's cache is cold waits for the name's next holder. `headless_exit` set by a
preset or a flag on any other launch is left out with a warning; set in your `[defaults]`
it is left out without one, as `director` and `scope` are. `recycle_on_expiry`
is left out with a warning on a headless launch with an identity, since recycling the
session would work against its exit rule. `keep_warm` stays as set: a nudge is a turn,
which starts the rule's `idle=` count again, so the session ends by its rule once
keep-warm stops nudging (nothing at work, or a cap spent). The launch
returns at once; the deliverer watches the bind and ends the row `failed` as above when
the name can't be taken, and sends nothing more. When the deliverer can't be started, the
launcher ends the wrapper (SIGTERM), and its session with it, and the row ends `failed`,
`no-deliverer`. A harness comms doesn't list (Claude, with a comms older than the one
whose Claude wrapper takes `--headless`) is refused headless with an identity.
`moxi comms exit-session NAME` ends such a session.

## What the launcher changes on your machine

Every other answer the launcher gives a harness is for one launch only, on its command
line or in its own run files, which the sweep removes. These are the exceptions:

| Change | Who writes it | When | Where you see it | Undo |
|---|---|---|---|---|
| `~/.claude.json` (`$CLAUDE_CONFIG_DIR/.claude.json` when set): `projects["<git root>"].hasTrustDialogAccepted = true` | the launcher | a Claude slot launch with `startup.trust_dialog` on, in a git root (or folder outside any) not yet trusted; never the home folder | the install choice in Settings and the launch's `trust-seed` event in `moxi launcher log` | leaving it is harmless. To take it out, set that folder's key to false while no Claude session is open (a running session can write its own copy back); the next launch there seeds it again unless the setting is off |
| the same key | Claude Code, after the launcher presses "Yes, I trust this folder" | the seed missed or was refused and the screen showed, with `startup.trust_dialog` on | the launch's `startup-screen` event | as above |
| `~/.claude/settings.json` (`$CLAUDE_CONFIG_DIR/settings.json` when set): `skipDangerousModePermissionPrompt: true`, the file written out again | Claude Code, after the launcher presses "Yes, I accept" | a `bypassPermissions` slot launch with `startup.bypass_warning` on, when the per-launch key did not keep the warning away | the install choice in Settings and the launch's `startup-screen` event, which names the file | remove the key; the next bypass session started without the per-launch key shows the warning again. While the setting is on, a later held launch writes it back |

Nothing goes into Codex's config. Before this release a Codex launch under turns' host, or
headless, could leave `[projects."<path>"] trust_level = "trusted"` tables in
`~/.codex/config.toml` (Codex's own write, sometimes for the whole repository, or the main
checkout of a worktree); the launcher can't tell those from your own entries, so look there
if you want them gone.

## Settings

Set with `moxi config set launcher <key> <value>`:

- `memory_warning.enabled` (false) starts the one-minute memory timer when set to true.
- `memory_warning.low_percent` (10) sets the percentage of physical memory below which
  available memory counts as low.
- `memory_warning.to` (empty list) names the comms recipients in order. An empty list
  uses comms' queue owner if set.
- `page.launch_wait_s` (600): how long a launch made from Home's box may take, and how long
  a preview stays good for launching.
- `ready.wait_s` (60): how long a slot launch, and the first-turn sender, wait for the session to be ready.
- `first.wait_s` (120): how long it then waits for the first turn to start.
- `startup.trust_dialog` and `startup.dev_channels_dialog` (both off): whether a slot
  launch answers Claude's folder-trust and development-channels screens. With
  `startup.trust_dialog` on, a slot launch also marks its folder's git root trusted in
  `~/.claude.json` before the session starts. The launcher presses a key only on a screen
  it has just seen; a screen whose setting is off fails the launch `screen-not-answered`.
  With `startup.trust_dialog` off, a slot launch the run queue made is refused before it
  takes a slot, `folder-untrusted`, when Claude Code does not trust its folder.
- `startup.bypass_warning` (off): whether a slot launch accepts Claude Code's
  bypass-permissions warning when the per-launch key did not keep it away. Claude Code then
  writes `skipDangerousModePermissionPrompt: true` into `~/.claude/settings.json`, which
  turns the warning off for every later bypass session on the machine. Off, the launch
  fails `screen-not-answered`; one bypass launch in a terminal, accepted there, makes the
  same write.
- `startup.wait_s` (20): how long a slot launch watches for those screens. Without turns,
  a Claude or Antigravity slot launch takes this long before it returns.
- `runs.keep_days` (30): how long run logs, prompt files and settings run files are kept.
- `relaunch.wait_s` (900): how long a self relaunch waits for its session to be quiet.
- `park.wait_s` (300): how long park waits for each session to be quiet.
- `child.end_grace_s` (15): how long a child session still in its turn gets to end once
  it is asked to (its invocation or its parent ended, or a newer firing replaces it). Its
  exit is asked again within the grace (a headless child is left to end on its own); once
  the grace is over, its recorded process tree is ended. A newer firing launches nothing beside an earlier child that still runs.
- `relaunch.person_s` (120): how recently a person's use of the pane, or a turn no
  delivery opened, holds an act. A self relaunch counts such a turn from its end.
- `relaunch.after_update` (on): whether a session launched to relaunch itself is asked to
  restart once Moxi is updated while it runs. Read at launch.
- `relaunch.dialog_s` (60): how long a relaunch or an exit waits at the exit dialog.
- `relaunch.name_wait_s` (15): how long a relaunch waits for the old session's comms name
  to be let go.
- `relaunch.follow_s` (300): how long a director's relaunch, or a repair, follows its run.
- `relaunch.stuck` (`off`): what to do after two unanswered inputs mark a session stuck:
  `off` only stops later clears, `tell` also tells awake directors and the operator, and
  `restart` also starts and tends an outside relaunch.
- `relaunch.fallback` (empty): a comms identity told of a failed relaunch when the launch
  has no director, or when the notice to its directors is refused or fails.
- `relaunch.pass_env` (empty): variable names a self relaunch, a repair or a resume
  carries from the environment of the process running it into the new session. An
  outside relaunch reads each named value from the old Claude process. If that read is
  unavailable, it uses the launch's recorded base environment; a name missing there
  leaves the run `held env` before the close. If you sign in with a token or key in the
  environment (`CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, a
  provider's keys), list it here: the launcher never records a credential, so without
  this a relaunched or resumed session starts signed out. `MOXI_USAGE_STATE_HOME` is
  refused here: all usage readers and writers on a machine share one canonical store.
  `CLAUDE_CONFIG_DIR` is refused here too: it would override the launch row's recorded
  account.
- `relaunch.director_pass_env` (empty): the same for a director's relaunch, read from
  the director's environment. Empty, nothing of the director's reaches the session;
  `MOXI_USAGE_STATE_HOME` and `CLAUDE_CONFIG_DIR` are refused here too.
- `relaunch.notice_retry_s` (30): how long a refused notice is tried again.
- `wake_guard.enabled` (on): whether the wake guard runs where cache is installed (see
  "The wake guard").
- `keep_warm.subagent_cap` (3) and `keep_warm.director_cap` (10): how many nudges in a row
  each case gets; `keep_warm.subagent_texts` and `keep_warm.director_texts` are their
  words. `keep_warm.director_cap` also caps the nudges for the agents a director
  directs.
- `keep_warm.directing_texts`: the nudges for a director while agents it directs are at
  work, in order, the last repeating; the agents at work are named after each, then the
  open holds.
- `records.keep_days` (90): how long ended runs, their events, exits, released holds,
  closed park entries and unused declarations are kept. A declaration a launch used stays
  as long as its launch. Open park entries are never deleted by age.
- `declare.rules` (empty): the lines `moxi launcher declare` prints under `rules:`, as
  written: your own naming rule for the agents your agents launch. No code reads them.
- `declare.names` (empty): the name patterns `moxi launcher declare` admits, with
  `<lane>`, `<lane:new>` and `<n>`; a name none matches is refused, and a new lane needs
  `--approved` (see "Declaring a launch"). Empty checks no name.
- `declare.new_name` (`note`): what `moxi launcher declare` does with a name no launch
  has used: `note` gives the mark with a note, `approval` asks for `--approved` (see
  "Declaring a launch").
- `declare_guard.enabled` (off): whether the declare check runs, in `run` and in the
  turns guard (see "Declaring a launch").
- `allow.enabled` (off): whether the allow list holds an agent's launch of a name not on
  `allow.agents` until you said yes to it (see "Declaring a launch"). Set `allow.agents`
  and `allow.door` first.
- `allow.agents` (empty): the names an agent may launch without asking while the list is
  on.
- `allow.door` (`connector`): where a request goes: `connector`, your chat in the Claude
  apps, whose reply has to quote your words; `terminal`, a notice you answer with
  `moxi launcher answer`; or a comms identity whose verified reply answers it.
- `allow.wait_hours` (24): how long a request waits, 1 to 24 hours, and how long a yes to
  a change of the list can be used; a value outside is read as the nearer end.

`allow.enabled`, `allow.agents` and `allow.door` change only with your approval: in an
agent's process `moxi config` refuses a change to them, and the agent asks with
`moxi launcher allow`. None of the four has an environment variable.
- `scope_guard.enabled` (off): whether the scope-leave guard runs (see "The scope-leave
  guard").
- `foreground_guard.enabled` (on): whether the queue-foreground guard runs in headless
  queue sessions (see "The run queue").
- `name.template` (`<date>-<time>-<project>-<agent>`) and `name.templates` (empty):
  the template a launch's session name is made from, and a project's own by project key
  (see "The session's name").

The three `startup.*` screen settings are the launcher's install choices. With slots
installed, `moxi install launcher` records their current values, off by default, and
keeps any values you've set. If slots is absent, the choices wait until you run
`moxi install launcher` with slots installed. Change them under the launcher's
Install choices in Settings or with `moxi config set`.

## Install

Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/), with Claude Code or
Codex. Launching in this terminal and headless needs nothing more. A slot launch needs
the slots module and tmux (Linux and WSL2; macOS untested), and keep-warm and recycle on
expiry need turns and cache, whose timer asks about every session it times; the
launcher decides from its own launch log, reading no session's environment. The launcher
also has macOS and Windows code for the rest, which the repository's CI tests without
gating and nobody runs yet: treat both as untested.

```sh
uv tool install moxi
moxi install launcher
```

The first line installs Moxi's core, which provides the `moxi` command. The second
adds the launcher. The list at the end names the optional links you can add. To add
specific extras, pass `--with` with a comma-separated list, such as
`moxi install launcher --with turns,comms`. Pass `--all` to add every extra.
The repository's README, at [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi),
covers the `moxi` command and lists the other modules.

## Upgrading

After upgrading to this version, restart cache's watcher so it asks about running
sessions: `moxi services restart cache/watch` with services installed, or stop `moxi
cache watch` and start it again. It is harmless where the upgrade already restarted it,
and the asks it started keep running. Until it restarts, a session launched with
`--keep-warm on` is kept warm as before.
`moxi doctor`'s row `keep-warm.timer` warns while the restart is still needed and a
launched session is there to read it by. If it says moxi-cache is older than 0.1.6,
upgrade moxi-cache first: a restart alone doesn't help.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-launcher-v0.1.6/packages/launcher/LICENSE).

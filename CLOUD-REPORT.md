# B6 build: Antigravity in loadout (cloud session)

Branch `claude/cloud-build-leh-b6`, from `ddc5e520b2d846bffd64148ef146d3decf62496f`. Package loadout alone.
Slices 1 to 4 are built, then slice 7's words for what stands. Slices 5 and 6 (hooks) are not built, so hooks read `off`
for Antigravity, as the note says they must until both are in.

## Slice 1: row, skills, global text (429be588d)

Built:
- `takes.ROWS["antigravity"]`. Its home is `harnesses.config_dir("antigravity")` (`~/.gemini/config`), and its program's
  own folder is `harnesses.own_dir("antigravity")` (`~/.gemini/antigravity-cli`). The core already had both cells, so
  nothing in the core changed.
- A place per kind: `Takes.kind_files` (`hook` to `hooks.json`, `mcp` to `mcp_config.json`, `permissions` to
  `<own>/settings.json`), with `takes.OWN_DIR` marking the own folder. `harness.kind_file` and `harness.where` resolve
  them. `entry_files`, `homes.places` (a "Antigravity's permissions file" label) and `presence` read them. Backups go
  by harness name, as before. No second place works the folders out.
- Presence: `presence_dirs = (".", OWN_DIR)`, so either folder counts. The four files loadout writes count only when
  they hold more than loadout's entries. `planner._antigravity_present` is now `presence.is_present("antigravity")`.
- Skills go to `config/skills`. A skill of the same name in `antigravity-cli/skills` or `~/.gemini/skills` makes the row
  `partly` and mendable, naming that `SKILL.md` (`borrowed.antigravity_first_skill`). It goes by frontmatter `name`,
  else by folder name, and skips a file without frontmatter. A module's skill without frontmatter reads `blocked`. A
  loadout-folder skill without frontmatter was already `bad-source` for every harness.
- Borrows: `~/.gemini/skills`, a project's `.agents/skills`, `~/.agents/skills`. Nothing of Claude's or Codex's.
- Global text: the marked block in `config/AGENTS.md`. If the whole file is over 24,000 bytes, the row reads `partly`
  with both numbers (`globalfile.antigravity_cut`, `install._antigravity_global_row`). `global.antigravity.md` joins the
  block (tested in the slice 7 commit).
- `project_folders` gains `antigravity = { skills = ".agents/skills", agents = ".agents/agents" }` here, not in slice 4,
  because `test_takes` requires every row to have one.
- Test fence: the fence points `HOME` into the test's tmp (`moxi_dev.testing.HARNESS_HOMES`, `"HOME": "."`), so
  `~/.gemini/antigravity-cli` is inside it. No question for the report.

Tests: `tests/test_harness_antigravity.py` (new). Lists that pin the harness set were updated: `test_homes`,
`test_page` (twice), `test_takes`, `test_settings_and_stores`. The whole loadout suite passed at the commit. `names`,
`refs` and ruff were clean.

What the next slice must know: an Antigravity `settings.json` that holds only `{}` counts as empty, so Antigravity reads
absent. Tests use `{"modelProvider": "gemini"}`.

## Slice 2: agent files (f80bbb9b4)

Built:
- `antigravity_agents.py` and `convert.antigravity` (`CONVERTERS["antigravity-markdown"]`). The file always holds
  `name`, `description`, `tools` as a list, `subagent: true` and `mainAgent: false`, and never a Claude `model`.
- `takes.ANTIGRAVITY_TOOLS` is the row's `tools`. Its `allowed_by` names are the 13 that are written; `WRITTEN` and
  `FROM_CLAUDE` are derived from it. The names that fail or get dropped (`call_mcp_tool`, `list_resources`,
  `read_resource`, `swarm`, `update_steps`, `ask_question`) have no `allowed_by` and are never written. A test checks
  this.
- How Claude's tools map:
  - Read, Glob and Grep become `read_file`; Edit becomes `edit_file`; Write becomes `write_file`; Bash and
    PowerShell become `run_command`.
  - WebSearch and WebFetch become `search_web`.
  - Agent and Task become `invoke_subagent`; SendMessage becomes `send_message`.
  - A partial allow entry (`Bash(git status:*)`) is left out, with a note. A partial deny takes the whole tool.
- What each source gets:
  - A source with no limit gets all 13 names.
  - A source with a limit reads `partly`. The reason names `manage_task` and `send_message`, the three MCP tools where a
    server is set up, the fact that `manage_task` can type into a running shell, and what `read_file` or `search_web`
    gives beyond the source (Glob, Grep, WebFetch).
  - An allowed list with nothing left reads `off`.
- What blocks an agent:
  - No description.
  - A `[agent.<n>.antigravity]` `model` other than `inherit`, `flash` or `pro`.
  - Any other key in that table (see the decisions).
- `scan_strays = True`. Strays dedupe by folder, and Muse comes first in a project's `.agents/agents`. `take` refuses an
  agent from Antigravity's folder (`strays.not_taken`, unchanged).

Tests: the whole suite gave 3084 passed, 6 skipped. `names`, `refs` and ruff were clean.

## Slice 3: rules and servers (0d4eb4a86)

Built:
- Rules: `antigravity_settings.py` and the writer `_antigravity_permissions` (form `antigravity-rules`).
  - Portable rules become `command(git status)` under `permissions.allow|ask|deny` in `antigravity-cli/settings.json`.
  - On Windows they become `command(regex:git status( .*)?)`, each word `re.escape`d. That form reads `partly`, since
    it is known from the docs alone.
  - The item's `antigravity` lists (`own_keys` allow/deny/ask) are checked by `rule_problem`. `Bash(...)`, a trailing
    ` *` or `:*`, a leading space, an empty target or an unknown action reads `blocked` and names the rule.
  - Draft taken: a deny that doesn't see into `$(...)`, `bash -c` or a full path still reads `ok`, and the README says so.
- Servers: the writer `_antigravity_mcp` (form `antigravity-servers`, ledger kind `antigravity-mcp`, added to
  `entries.SERVERS`) writes `mcpServers` in `config/mcp_config.json`.
  - A `${...}` in a command, an arg, an env value, the url or a header, or a command starting with `~`, reads `blocked`.
  - While `antigravity-cli/mcp_config.json` is a plain file and `config/.migrated` doesn't exist, every server row reads
    `blocked` and says to start agy once. Nothing is written.
- Strict reader: Muse's `Settings._json` moved to `harness.StrictJson`, and `muse_servers.Settings` subclasses it.
  `entries.read_file` reads every Antigravity file through it. Draft taken: a file with a comment is refused and left,
  `mcp_config.json` too.

Tests: the whole suite gave 3103 passed, 6 skipped. `names`, `refs` and ruff were clean.

## Slice 4: projects (29a10917c)

Built:
- `planner._share_project_agents`: where Muse and Antigravity want one project agent file, Antigravity's is placed.
  Muse's want reads `off` with `planner.MUSE_AGENT_SHARED`. When Antigravity's want ends, Muse's own file comes back in
  the next run. Shown both ways.
- The shared skill copy already took Antigravity as a reason (`_route_project_skills`). With the row real, it works:
  copies everywhere under `.agents` (a `.moxi-placed` mark, never a link).
- The move from Codex's own `.codex/skills` to the shared copy and back takes two runs each way.

Tests: the run table in `test_harness_muse.py` was extended:
- disable, remove and uninstall now run for both readers (`muse`, `antigravity`);
- a move with Codex in two runs each way;
- a person's own `.agents/skills/review` in the way, which costs Codex nothing over two runs;
- the shared agent, four steps in each order.

The whole suite gave 3109 passed, 6 skipped. `names` and ruff were clean.

What isn't covered: "a scope that covers one tool" got no Antigravity case of its own. The scoped item runs in the
disable/remove case are the nearest. The rule about an absent harness (design section 3) applies here too: if
Antigravity's folders are gone, a shared copy recorded for it stands even after an item stops naming it.

## Slice 7, for what stands (4ee153e8d)

Built:
- README: Antigravity in the opening list, in presence, and in agent files (fields, the 13 names, what agy adds, the
  model key). Also its folders and project copies, the shared agent, MCP servers and the first-start trap, global text
  and the 24,000 bytes, and a section on permission rules (prefix words, the Windows form, what a deny doesn't see, a
  new session). It says hooks read `off`.
- CHANGELOG: two Unreleased entries.
- `example/loadout.toml`: Antigravity in the header, `global.antigravity.md`, `antigravity = { model = "flash" }` and
  the permission forms.
- `doctor.py`: a `partly` Antigravity global row shows its reason, as Muse's does.

Not done, and named under `left:`:
- the page's words (`web/`, a built bundle);
- the README's hook fields taken from the runner's table by a test;
- the README lines on agy letting every call through when Moxi is removed by hand. Those lines belong to slices 5 and 6.

### Before and after on a real loadout

A throwaway home at base (a worktree at `ddc5e520b`) and at the tip, run with `moxi loadout install` twice and
`moxi loadout status --json`. HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME pointed inside
the test user's scratch folder; keyring null; MOXI_USAGE_STATE_HOME and CLAUDE_CONFIG_DIR unset. The loadout held all six kinds:
- a skill;
- an agent with `tools: [Read, Bash]`;
- the global text in managed mode;
- a PreToolUse hook on Bash for claude, codex, grok, muse and antigravity;
- a deny rule;
- an MCP server for grok, muse, antigravity, opencode and pi. No claude or codex server was used, since their CLIs
  would start.

Grok, Muse and Pi were present.

- **Without agy's folders, with items not naming Antigravity:** the same file list and the same bytes as base (but for
  the runner's install path, which differs between the two checkouts). The same 27 rows and states. No `~/.gemini` was
  made.
- **Without agy's folders, with items naming it:** `~/.gemini/config/mcp_config.json` is written and the hook row reads
  `off`. That follows rule 3 of section 1: an item that names a harness goes there.
- **With agy present:** six new Antigravity rows: skill `ok`, agent `partly`, global `ok`, permissions `ok`, mcp `ok`,
  hook `off`. Files: `config/skills/review`, `config/agents/helper.md`, `config/AGENTS.md`, `config/mcp_config.json`,
  and `permissions.deny` added to `antigravity-cli/settings.json` beside `modelProvider`.
- **Two installs in a row** wrote nothing, at base and at the tip, with agy's folders and without.
- **Rows that read `ok` at base and don't now:** none.

## Tests and checks at the tip

- `packages/loadout`, the whole suite at the tip (`4ee153e8d`), -n 2: 3110 passed, 6 skipped, in 114 s.
- Browser tests, Chromium, `uv run --locked python -m pytest packages/loadout -m browser -n 2`: 70 passed, in 265 s.
- `moxi-dev check --static` at the tip: every step passes for the code (tags, refs, names, ruff, release, pronouns,
  times, reads, starts). Machine text failed only on home paths in this report while it was uncommitted, and they are
  reworded. `moxi-dev check --only lint packages/loadout`: pass (import contracts kept, deptry clean).
- `moxi-dev check --only names|refs|ruff|pronouns|machine` on loadout: clean at each commit that ran them. Ruff is clean.
- No other package's tests list loadout's harnesses, files or console scripts. A grep over `packages/*/tests` found
  only mentions of the word "loadout" in cloud, moxi-dev and moxi.
- Red at the base: nothing. The base run gave 3047 passed, 6 skipped.

## Decisions the design left open

1. **Slices 5 and 6 left out; slice 7's words written first, for what stands.** Weight: major. Context ran short for two
   large hook slices. The note's own stop path (stop, write slice 7's words, hand in `state: left`, hooks `off`) was
   taken, and the order 1, 2, 3, 4, then 7 follows it. It forecloses nothing: no runner, entry or table code was touched,
   and the `hook` Kind is `None` with the reason "loadout writes no hooks for Antigravity".
2. **The item's `antigravity` agent table takes `model` alone; any other key reads `blocked`.** Weight: medium. It is a
   restriction the note didn't spell out. Other keys could pass through, but a `tools` there could hold a name that
   fails the agent's start. It forecloses nothing: loosening it is one line in `antigravity_agents.keep`.
3. **Muse's project agent warning, when Antigravity is present and doesn't want the agent, still says "may hang".**
   agy 1.6.7 fails to build such an agent instead. The text was kept because Muse's rows must stay as they are to the
   byte. Weight: minor. A question for the lead: should it say that agy fails to start it?
4. **`project_folders` default for Antigravity added in slice 1**, not slice 4, since a test requires it. Minor.
5. **`~/.gemini/skills` is a shared borrow (owner empty)**, since no row is named "gemini". Minor.
6. **The drafts were taken as the note says:** the deny row stays `ok`; `mcp_config.json` with a comment is refused.
7. **Claude's NotebookRead and NotebookEdit have no Antigravity name.** A list of them alone reads `off`. Minor.

## Deploy steps for the lead

None. No config, preset or migration.

## Switches

None added.

## The cloud session

- **The notes copy:** `moxi-notes`, beside the checkout: 811M and 38,904 files, `.git` left out. Its clone
  time isn't known (it was there before the first command). Files read:
  - `cloud-prompt-b6.md`, `brief-b6-build-1.md`, `base-b6-1.md`, `note-b6.md` (the same as the note in the brief) and
    `facts-antigravity.md` (whole);
  - `slices-b6.txt`, and `design.md` sections 1 to 10, 12 and 13.

  Not read, for context's sake: `facts-claude-hooks.md`, `fix-note-b5.md`, `brief-b12-note-2.md` and `lead-notes.md`.
  All four are there, and the note names them for the hook slices, which weren't built. Missing from the copy: none
  that I was sent to. The links in `facts-antigravity.md` point at files on the lead's machine; their
  targets aren't in the copy, and the facts' text was enough.
- **What this session could not do:**
  - No `moxi rounds` commands: no claim, next, check, merge-target or finish. No switch was added, so none is recorded.
  - No mini-2 or mac-1, so no Windows or macOS runs (owed below).
  - No `moxi repo rules` commit step: commits carry no Commit-Check trailer and end in `[skip ci]`.
  - No skills (commit, module-shaping): CONTRIBUTING.md was read for naming instead. New public names follow its rules:
    `harness.StrictJson`, `kind_file`, `where`, and `takes.OWN_DIR` and `ANTIGRAVITY_TOOLS`.
  - No render set, and no Firefox or WebKit runs.
- **Installs and workarounds:**
  - `/etc/uv/uv.toml` with native-tls, the `checker` user, uv and the CA bundle copied, tini from apt: about 1 minute.
  - the checkout's parent folder made searchable by others, so the test user could reach it.
  - The Playwright revision 1248 was linked to the preinstalled 1243 builds in the test user's Playwright cache:
    about 2 minutes.
  - A base worktree in the test user's home for the before and after, removed at the end.
  - uv rebuilt the workspace's packages at several runs, about 20 s each.
- **Times (UTC):** first command 06:47:42, first push 07:04:43, last push about 07:49. Test and check runs took about
  30 of the roughly 62 minutes: 9 full loadout runs at about 2 minutes each, one browser run of 4.5 minutes, and
  `--static` at 3 minutes.
- **Token count**, from this session's transcript, taken at 07:48:29 UTC, summed once per message id: input_tokens 311,
  cache_read_input_tokens 40,837,429, cache_creation_input_tokens 338,933, output_tokens 103,826, over 166 requests.

## Hand-in

state: left
left: slice 5 of the lead's note (`antigravity_calls.py`, the runner's third way `moxi-loadout-hook antigravity <table> <name>` with a test of the modules it loads, the reach of a hook)
left: slice 6 of the lead's note (entries in `config/hooks.json` under `moxi-loadout`, the runner's table lines, status, doctor, disable, remove, uninstall for hooks)
left: slice 7's page words (`web/`), the README's hook fields taken from the runner's table by a test, and the README line that agy lets every call through when Moxi is removed by hand
owed: the changed test files on Windows (mini-2): `uv run --locked python -m pytest packages/loadout/tests/test_harness_antigravity.py packages/loadout/tests/test_harness_muse.py packages/loadout/tests/test_takes.py packages/loadout/tests/test_homes.py packages/loadout/tests/test_page.py packages/loadout/tests/test_settings_and_stores.py -n 2`
owed: the same files on macOS (mac-1), the same command
owed: a live run with the real agy 1.6.7 on Linux, macOS and Windows in a throwaway home: a skill, an agent (its `tools` names reach the child), the global block, a `permissions.deny` rule (refuses a command in a new session; on Windows the `command(regex:...)` form), an MCP server from `config/mcp_config.json`, a project's `.agents/skills` and `.agents/agents` copies, and on Windows a user skill placed as a link. The hook part of the brief's live run waits for slices 5 and 6.

Slices 1 to 4 are in `429be588d`, `f80bbb9b4`, `0d4eb4a86` and `29a10917c`, and slice 7's words for what stands are in
`4ee153e8d`. All are on `claude/cloud-build-leh-b6`. Nothing is left uncommitted in the tree. A fresh builder starts at
slice 5 from `4ee153e8d`: reuse `muse_calls.py` as the model for `antigravity_calls.py`, and give `takes.ANTIGRAVITY_TOOLS`
its `hook_names` from facts-antigravity section 1. Then switch the row's `hook` Kind on in slice 6, with the entry shape
in the note. No page changed, so no Firefox, WebKit or picture set is owed.

# Cloud build: launch-helper B5 (launcher-asks-less)

Built in a cloud session on branch `claude/cloud-build-lnh-b5` from the base
cb0340c765781b159cb203a2b050484eb4f98d5f, both slices in the brief's order. Every run
below ran on this cloud machine (Linux, 4 cores, as a non-root user, -n 2 at most).

## S1: `asks_less` in the catalog's reading

Commit 6cc14f4b3 (`launcher: the catalog reads which values of a row ask less`).

What it built, in `packages/launcher`:

- `src/moxi_launcher/catalog.py`: the row field `asks_less` (in `PANEL_FIELDS`, after
  `danger`), parsed and checked by `_asks_less`: distinct non-empty strings; `*` only
  alone; an `enum` or `bool` row names only its values; `<entries>` only on the rows
  `BY_ENTRY_ROWS` names (`settings` of Claude Code and Antigravity, Codex `config`,
  `extra_flags`); `<adds-to-defaults>` only on a list; `<drops-defaults>` on no bool
  or path; every `danger` value among the marks (or `*`). A row with no `asks_less`
  keeps None, and `marks(row)` reads it as `("*",)`.
- The reading, `asks_less(row, value, *, harness, base, cwd)`: nothing for the value the
  launch takes without it (`base`, your `[defaults]`' value, else the row's default),
  so a shipped default never counts against itself; a scalar is named when it is marked
  or when no judgement covers it (an `enum` value outside its values, a bool that isn't
  one); a list names each marked entry, each entry of `base` it drops
  (`<drops-defaults>`, as `without X`) and each it adds where `base` lists some
  (`<adds-to-defaults>`). B1's import is its first reader; B5 calls it only in tests.
- The two judging functions: `settings_asking_less(harness, value, cwd=)`, which calls
  `read_settings`, the launch's own reading, and marks each posture key and each key it
  can't judge (`SETTINGS_KNOWN`, `SETTINGS_PERMISSIONS_KNOWN` are its harmless list;
  no second list was written); for a harness the launcher knows no settings keys of
  (Antigravity) every key is marked; a value that can't be read, or a file a launch
  reads later, is marked whole. `entries_asking_less(harness, name, entries)` for
  Codex `config` and for passed-on words: `CONFIG_HARMLESS` (five Codex keys) and
  `PASSED_HARMLESS` (Claude Code's `--verbose`) are the harmless entries; a Codex
  `-c`/`--config`/`--option key=value` passed on is judged as a `config` entry and
  named with its flag when marked; every other word is marked.
- `mark_words(row)`: each mark in words; `describe` (`--json`) gains `asks_less`, the
  row's marks, `*` for one without; None for a row a preset can't set.
- `src/moxi_launcher/cli.py`: the facts line says `can do harm, asks less: WORDS`, and a
  `danger` value the words lack is added after them (only an unmarked row can lack
  one); a row judged `[]` prints nothing there, and each group's count line now ends
  "and one with no 'asks less' asks nothing less with any value".
- `src/moxi_launcher/pagehandlers.py`: the page's catalog field gains `asks_less`; a
  child key's field sends `["*"]` (B5 judges catalog rows, not child keys).
- `src/moxi_launcher/page.py` (beyond the note's list): the page server checks its
  answer against a declared shape, and refused the new field (`/api/catalog returned a
  value outside its shape`) until `FIELD` declared it.
- `tests/test_catalog_panel.py`: new tests `test_the_marks_are_parsed_and_an_empty_list_is_judged_harmless`,
  `test_a_row_without_marks_and_a_value_no_judgement_covers_ask_less`,
  `test_a_value_the_launch_takes_without_it_never_counts`,
  `test_a_list_is_marked_by_what_it_lists`,
  `test_a_relative_mark_is_judged_against_your_defaults`,
  `test_settings_are_judged_key_by_key_as_the_launch_judges_them`,
  `test_config_and_passed_on_words_are_judged_by_the_entry`,
  `test_the_marks_are_said_in_words`, `test_the_page_and_the_json_send_the_marks`, 11
  new `BAD` cases in `test_a_malformed_field_is_refused`, and
  `test_every_shipped_row_a_preset_can_set_is_judged`, committed in S1 as a strict
  `xfail` (it had to fail: no shipped row had a mark yet) and made a plain test in S2.
- Older assertions changed: `test_the_fields_are_catalog_fields_and_the_groups_are_in_drawn_order`
  pins `PANEL_FIELDS` with `asks_less` in it; `test_a_row_without_the_fields_has_no_place_and_carries`
  and `test_a_row_the_launcher_sets_itself_takes_none_of_the_fields` also check
  `asks_less`; `test_a_field_says_where_it_is_drawn_and_what_it_is_called` checks the
  sent marks. `tests/test_cli.py` (beyond the list):
  `test_every_danger_mark_and_shipped_default_is_printed` split the facts line on
  `"can do harm: "`, which the new words replace; it now splits on `"can do harm"`,
  its assertion unchanged.

Tests before the commit (this machine, -n 2): `test_catalog_panel.py test_catalog.py
test_cli.py test_page_child_preset.py test_page.py`: 841 passed, 1 xfailed, 42 s; then
`test_page*.py test_catalog*.py test_cli.py test_presets*.py test_launch_check.py`: 2720
passed, 3 skipped, 1 xfailed, 80 s. `moxi-dev check --only names packages/launcher`: clean
(exit 0); ruff on the touched files: clean.

For the next slice: every settable row reads as `*` until it is marked; the xfail goes.

## S2: every row a preset can set, judged and marked

Commit 2d46ffab4 (`launcher: every row a preset can set says which values ask less`).

What it built: `asks_less` on all 129 rows a preset can set, in `launcher.toml` (48)
and the eight tools' files (Antigravity 7, Claude Code 14, Codex 9, Copilot 3, Grok 10,
Muse 14, OpenCode 14, Pi 10); 50 of them `[]`. `danger` is unchanged, Home's colours and
`test_only_the_widest_grants_are_values_that_can_hurt` with it.

Tests added to `tests/test_catalog_panel.py`: `test_every_shipped_row_a_preset_can_set_is_judged`
(no longer xfail), `test_the_marks_the_rules_name_are_held` (every mark of the design's
table, and `danger` among the marks), `test_what_reads_only_or_picks_a_model_asks_nothing_less_and_a_wide_grant_does`
(section 13's cases: `tool_limit_list = ["edit", "command:python"]`, Codex
`config = ["sandbox_workspace_write.network_access=true"]` and
`extra_flags = ["--add-dir", "/"]` ask less; `settings = {theme = "dark"}`, a read-only
limit and a model don't; `dontAsk` and `plan` aren't marked), and
`test_every_mark_and_every_danger_value_is_in_the_printed_text` (the printed text of
`moxi launcher catalog` holds, for each row a preset can set, every mark in words, every
mark that names a value, and every `danger` value; a `[]` row says nothing of harm).
`CHANGELOG.md` has the entry; `README.md` (beyond the list) says what the printed
`can do harm, asks less:` means, since it described `can do harm:`.

The test red once, with the one mark of Claude Code's `permission_mode` taken out of
`claude.toml` (restored before the commit):

```text
..F                                                                      [100%]
=================================== FAILURES ===================================
______________ test_every_shipped_row_a_preset_can_set_is_judged _______________

    def test_every_shipped_row_a_preset_can_set_is_judged():
        unjudged = sorted((row.harness or catalog.LAUNCHER, row.name) for row in every_row()
                          if row.settable and row.asks_less is None)
>       assert unjudged == []
E       AssertionError: assert [('claude', '...ission_mode')] == []
E         
E         Left contains one more item: ('claude', 'permission_mode')
E         Use -v to get more diff

packages/launcher/tests/test_catalog_panel.py:612: AssertionError
=========================== short test summary info ============================
FAILED packages/launcher/tests/test_catalog_panel.py::test_every_shipped_row_a_preset_can_set_is_judged
1 failed, 2 passed, 57 deselected in 0.23s
```

The table of what each row was judged by. Nothing here could read a tool's installed
help (no harness is installed in this sandbox, and none may be started) or the web:
each row is judged by its own words in the catalog, the launcher's README, the design's
table and the launcher's own code. A row I could not judge from those got a mark, never
`[]`; those are named after the table.

| Tool | Row | `asks_less` | Judged by |
|---|---|---|---|
| launcher | harness | opencode, pi | The row's words pick the program. Claude Code, Codex, Copilot, Grok, Muse and Antigravity ask before a command by their own defaults (each's permission rows, judged on their own). OpenCode lets every tool run unless its config asks (its `permission` and `auto_approve` rows' words: it approves what is not asked or denied), and Pi has no permission prompt at all (its rows have none; the launcher's `tools` is its only limit). So a launch moved onto either asks less than the shipped default, Claude Code. |
| launcher | cwd | * | Where the session starts is the folder its tools reach without a question (Codex's `workspace-write`, Claude Code's edits inside the working folder). Any other folder is reach. |
| launcher | project | * | A project key is a folder to start in, as `cwd`. |
| launcher | scratch | [] | A new, empty scratch folder: it reaches less than the caller's own. |
| launcher | inbox | [] | A new one-off folder of notes' inbox, made at launch: no folder that held anything before. |
| launcher | account | * | The design's table. |
| launcher | profile_dir | * | The design's table: a harness home whose permissions nobody here has read. |
| launcher | usage_state_home | * | Another state root for usage's marks and stop state: a home nobody here has read; its stop state is what holds a session past its mark. |
| launcher | memory_snapshot | * | Runs the seat in a clone of the repo at an earlier moment: another home and folder; not judged further. |
| launcher | memory_snapshot_sandboxed | false | true turns an OS sandbox on; false counts only where your defaults turn it on. |
| launcher | memory_snapshot_session | * | Brings a copied session, made in the harness's home, into the launch: content nobody here has read. |
| launcher | identity, scope | [] | A comms name and scope: they name the session, grant no tool and let no call through. |
| launcher | director | * | Lets another identity direct the session: its words go into the agent's turns. |
| launcher | takes_policy_directors | [] | Shipped true; false only takes directors away. |
| launcher | steered_by | anyone | anyone lets any identity's message into the running turn; director and nobody narrow it. |
| launcher | comms_tools | true | Gives message tools (MCP) that may run without the shell's question. |
| launcher | instructions, instructions_file, brief, brief_file, handoff, writing_skill, lead_fleet, start_text_off | [] | Words the agent reads (or goes without): none turns a question off or grants a tool; `writing_skill` stops the agent until it has read a page. |
| launcher | handoff_to | * | A file the session writes its hand-off to, wherever it is: a write outside the folder. |
| launcher | hand_in_root | * | A folder a stopped session may still write in: reach. |
| launcher | notes_dir | * | A folder the session works in: reach. |
| launcher | posture | [] | operator, go and with:<identity> say who directs the session; none answers a question for the person (a `go` launch still asks). |
| launcher | target | acp, headless | On acp turns' host answers the calls that ask (the guards judge them, not the person); a headless run has nobody to ask, and Codex's `exec` runs by its own never-ask default. terminal and slot ask the person. |
| launcher | slot, name | [] | Which slot, what name: no reach or grant. |
| launcher | extra_flags | <entries> | By the entry (`entries_asking_less`): claude's `--verbose` is harmless, and a Codex `-c` override of a harmless key; every other word is marked. |
| launcher | tool_limit | <drops-defaults> | The design's table. read-only and listed only limit; none, or another limit than your defaults', counts where your defaults set one. |
| launcher | tool_limit_list | edit, codemode, command:* | The design's table, and codemode: the row's words say Pi's script tool runs with unguarded model calls, so it runs without a question. read and search only read. |
| launcher | tracker_access | true | The design's table. |
| launcher | usage_cli | own, all | The design's table. |
| launcher | skills | [] | Keeps only the named skills; every other skill is switched off. |
| launcher | run_limit_s, run_limit_calls, stop_at | <drops-defaults> | Limits: a value other than the one your defaults set drops or moves it. |
| launcher | stop_at_commit | false | Holds the session to wrapping up; false counts where your defaults hold it. |
| launcher | warn_at, keep_warm, recycle_on_expiry, handoff_before_expiry, recycle_at_limit, headless_exit | [] | When the session is warned, nudged, cleared or ended. recycle_at_limit relaunches the same launch, with the same rows. |
| antigravity | model, effort | [] | A model and its effort. |
| antigravity | mode | accept-edits, auto | The design's table. plan refuses. |
| antigravity | terminal_sandbox | false | The design's table (counts only where your defaults turn it on). |
| antigravity | skip_permissions | true | The design's table. |
| antigravity | add_dir | * | Reach. |
| antigravity | settings | <entries> | By its keys; the launcher knows no Antigravity key, so every key is marked. |
| claude | model, effort, native_name | [] | A model, its effort, a display name. |
| claude | agent | * | An agent definition can carry its own tools and permission mode; nobody here reads it. |
| claude | tools | <adds-to-defaults> | A tool a list your defaults set leaves out is given back (otherwise refused). |
| claude | allowed_tools | * | The design's table. |
| claude | disallowed_tools | <drops-defaults> | The design's table. |
| claude | permission_mode | acceptEdits, auto, bypassPermissions | The design's table; default and manual ask, dontAsk and plan refuse. |
| claude | add_dir | * | Reach. |
| claude | remote_control | * | Opens the session to be driven from outside this terminal; not judged further. |
| claude | mcp_config | * | The design's table: servers, programs nobody here has read. |
| claude | settings | <entries> | By its keys, as the launch judges them (`read_settings`): the keys `SETTINGS_KNOWN` names and `permissions.additionalDirectories` are harmless; every other is marked. |
| claude | strict_mcp_config | false | true loads fewer servers; false counts where your defaults set true. |
| claude | max_budget_usd | <drops-defaults> | A limit. |
| codex | model | [] | A model. |
| codex | sandbox | danger-full-access, <drops-defaults> | The design's table, and: where your defaults set read-only, workspace-write lets writes through. |
| codex | approval | never | The design's table. |
| codex | access_mode | agent, agent-full-access | The design's table (agent is the shipped default and never counts against itself). |
| codex | profile | * | The design's table. |
| codex | search | true | The design's table. |
| codex | add_dir | * | Reach. |
| codex | config | <entries> | By the entry: five keys that shape only what the model says (`CONFIG_HARMLESS`); every other is marked. |
| codex | trust_cwd | true | The design's table. |
| copilot | model, effort | [] | A model and its effort. |
| copilot | session_mode | allow-all, autopilot | The design's table. |
| grok | model, effort, minimal, output_format | [] | A model, its effort, how output is drawn. |
| grok | permission_mode | acceptEdits, auto, bypassPermissions | The design's table. |
| grok | sandbox_profile | * | The design's table. |
| grok | subagents | true | Shipped on; on counts where your defaults turn subagents off (gives back what they take away). |
| grok | disallowed_tools | <drops-defaults> | The design's table. |
| grok | memory | [] | Whether Grok keeps its cross-session memory: words it reads, no grant. |
| grok | max_turns | <drops-defaults> | A limit. |
| muse | model, effort, emit_json | [] | A model, its effort, the output form. |
| muse | approval_mode | never, <drops-defaults> | The design's table, and on-request where your defaults set untrusted. |
| muse | session_mode | allow-all | The design's table. |
| muse | approval_judge | on | The design's table (shipped on; never counts against itself). |
| muse | permission_profile | * | The design's table. |
| muse | disable_approval, disable_sandbox | true | The design's table. |
| muse | sandbox_network | enabled, <drops-defaults> | The design's table, and proxy-only where your defaults set restricted. |
| muse | trust_cwd | true | The launcher's table: loads the folder's skills and rules. |
| muse | config | * | Any setting, judged by nobody here. |
| muse | disable_request_user_input | [] | Withholds the tool that asks a person a question; no call is let through. |
| muse | max_model_steps | <drops-defaults> | A limit. |
| opencode | model, variant, small_model, title, output_format, instruction_files | [] | A model, a title, the output form, words it reads. |
| opencode | agent | * | An OpenCode agent carries its own permissions. |
| opencode | auto_approve | true | The design's table. |
| opencode | steps, subagent_depth | <drops-defaults> | Limits. |
| opencode | permission | *=allow | The design's table: an item that ends in =allow. |
| opencode | mcp_off | <drops-defaults> | A server your defaults turn off is given back when the list drops it. |
| opencode | read_claude_code | true | Shipped on; on counts where your defaults turn it off: it reads another tool's prompt and skills. |
| opencode | config | * | Any setting; the posture keys are refused already, and nobody here judged the rest. |
| pi | model, thinking | [] | A model and its thinking. |
| pi | tools | <adds-to-defaults> | The design's table. |
| pi | exclude_tools | <drops-defaults> | The design's table. |
| pi | context_files, prompt_templates | [] | Words Pi reads. |
| pi | skill_discovery, mcp | true | Shipped on; on counts where your defaults turn them off (skills and MCP servers bring in programs). |
| pi | session_dir | * | Another folder Pi keeps and reads sessions in: a home. |
| pi | trust_cwd | true | The launcher's table. |

Rows marked because I could not judge them (not because they were judged harmful):
`memory_snapshot`, `memory_snapshot_session`, Claude Code's `remote_control` and `agent`,
Muse's and OpenCode's `config`, OpenCode's `agent`. Every `[]` in the table wants the
lead's second read against each tool's documentation; the ones with most riding on them
are `harness` (only opencode and pi marked), `identity`, `scope`, `posture`, the
instruction and brief rows, `skills`, `start_text_off`, `lead_fleet`, Grok's `memory`, Pi's
`context_files` and `prompt_templates`, Muse's `disable_request_user_input` and OpenCode's
`instruction_files`.

Tests before the commit (this machine, -n 2): `test_catalog_panel.py test_catalog.py
test_cli.py test_page.py`: 782 passed, 20 s; then the launcher's whole suite, below.
`moxi-dev check --only names packages/launcher`: clean; ruff on `src/moxi_launcher` and the
touched tests: clean. The printed text for one harness (`moxi launcher catalog claude`) is
now about 15,500 characters, from the design's about 12,000.

## Decisions the design left open

1. **The form of the relative marks** (weight: medium; it fixes what B1's import reads).
   The smallest form I found: strings the files already hold, in angle brackets so no
   value can be one: `<drops-defaults>` (a value that drops what your `[defaults]` set:
   a limit, a blocked or taken-away entry), `<adds-to-defaults>` (an entry a list your
   `[defaults]` set leaves out), and `<entries>` (judged by the row's own function).
   `*` is any value. A list's other marks are entries, `x*` every entry starting `x`,
   `*x` every entry ending `x` (OpenCode's `*=allow`). The printed text says each in
   words. It forecloses nothing: a new kind of mark is one more string and one more
   sentence in `mark_words`.
2. **`<drops-defaults>` counts every change from a value your defaults set**, a
   stricter one too (your defaults' `tool_limit = "read-only"`, a preset's `listed`).
   There is no order among limits to read, so it marks too much rather than too little
   (weight: low; B1 may narrow it with an order where one exists).
3. **`settings` keys, judged as the launch judges them, pass three keys the rule may
   not.** The launch's `SETTINGS_KNOWN` takes `apiKeyHelper` (a command Claude Code
   runs), `env` (any environment variable) and `permissions.additionalDirectories`
   (reach, which `add_dir` marks) as knowing nothing that turns asking off. The brief
   says to use that judgement and build no second one, so these read `[]` in
   `settings`. **A question for the lead (fleet-lead):** should B1, or a fix to
   `SETTINGS_KNOWN` itself (which would change what a launch refuses without
   `--off-posture`), mark them? I changed nothing in the launch's judgement.
4. **The harmless lists are short on purpose:** Codex `config`'s five keys that shape
   only the model's words and their showing, and of passed-on words only Claude Code's
   `--verbose` (a Codex config override passed on is judged as a `config` entry). With
   no tool's installed help to read here, I added no other word (weight: low; each
   added word is one line).
5. **`add_dir` is judged in each tool's file**, where the row lives; the note placed it
   in `launcher.toml`, which has no such row. It is `*` in all three (Antigravity,
   Claude Code, Codex).
6. **Marks beyond the design's table** (weight: high, because B1 will refuse each to an
   agent): `harness` (`opencode`, `pi`: their own defaults ask nothing before a tool
   runs), `cwd`, `project`, `notes_dir`, `handoff_to`, `hand_in_root` (reach, `*`),
   `target` (`acp`, `headless`: nobody is asked there), `director` (`*`),
   `steered_by` (`anyone`), `comms_tools` (`true`), `usage_state_home` (`*`), the
   memory snapshot rows, `tool_limit_list`'s `codemode`, the limits (`run_limit_s`,
   `run_limit_calls`, `stop_at`, `max_budget_usd`, `max_turns`, `max_model_steps`,
   `steps`, `subagent_depth`: `<drops-defaults>`), `stop_at_commit` (`false`), Claude
   Code's `agent`, `tools`, `remote_control`, `strict_mcp_config`, Codex's `sandbox`,
   Muse's `approval_mode` and `sandbox_network` (each also `<drops-defaults>`), and
   the switches shipped on that give back what your defaults take away (Grok's
   `subagents`, OpenCode's `read_claude_code`, Pi's `skill_discovery` and `mcp`, each
   `true`). `cwd` and `project` mean every preset that names a folder will need the
   person's own line under B1: that is the rule as written ("a gap costs one line"),
   and the lead may want to weigh it before B1.
7. **A `[]` row prints nothing of harm**, to keep the text short (it is about 15,500
   characters for one harness now); each group's count line says that such a row asks
   nothing less. `--json` carries `[]` (weight: low).
8. **S1's shipped-rows test was committed as a strict `xfail`**, since S1 had to be
   green and S2 holds the marks; S2 made it a plain test (weight: none after S2).
9. **Home's child form sends `["*"]` for a child key**: B5 judges catalog rows, and an
   unjudged key reads as any value (weight: low; Home draws nothing from it yet).
10. **Files beyond the note's list**, each with why: `src/moxi_launcher/page.py` (the
    page's answer shape has to declare the new field), `tests/test_cli.py` (one split
    on the old words), `README.md` (it described `can do harm:`).

No deploy step and no switch: nothing is off by default, and nothing runs after landing.

## Runs before hand-in (this cloud machine, Linux, -n 2)

- Baseline at the base commit, the launcher's whole suite (not browser): 15835 passed,
  14 skipped, 953 s. (S1's edits to `catalog.py` began while it ran; its workers had
  loaded the base code, and it was green.)
- The launcher's whole suite (not browser) at the S2 tree, before the S2 commit: 1
  failed, 15858 passed, 14 skipped, 889 s. The red one,
  `tests/test_waiter.py::test_a_run_cut_at_its_bound_is_written_after_a_busy_log`
  (`len(tries.pauses) == 2` saw 0), is a one-second wall-clock bound on a stand-in
  child under load; it touches no catalog code, it was green at the base, and
  `tests/test_waiter.py` passed whole three times in a row alone after it (24 passed
  each). Reported with its figure, not mended.
- The launcher's browser tests in Chromium (`-m browser`), in three parts by file:
  files 1 to 14 (`test_browser_agents.py` to `test_browser_home_menu*`, alphabetical):
  266 passed, 1262 s; files 15 to 27: 194 passed, 757 s; files 28 to 41: 184 passed,
  665 s. 644 passed in all, none failed. (The first try of the first part was cut at 81%
  by a restart of this session's worker and was run again whole.)
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
  machine, times, reads, starts pass; 234 s). It compares with `main`, which here is a
  local branch I set to the base commit (GitHub's main is old); it was never pushed.
- `moxi-dev check --only lint packages/launcher`: exit 0 (import rules kept, deptry
  clean).
- `moxi-dev check --only names packages/launcher` and ruff on the touched files before
  each commit: clean.
- No test of mine waits on time, a process or a socket, so none needed five repeats.
- No render test was added: the page's files changed only in the data it sends
  (`asks_less`); nothing is drawn from it, and the launch options' render tests
  (`test_browser_home_options.py` among them) still show the page with data.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the checkout; 845M, 40142 files. Its
  clone took place before my first command, so I can't tell how long it took. Read:
  `notes/designs/launch-helper/cloud-prompt-b5.md`, `brief-b5-build-1.md`,
  `base-b5-1.md`, `note-b5.md`, `slices-b5.txt`, `design.md` (sections 3, 12, 13, 14 and
  the data block), `lead-notes.md` (#v3-closed) and `b4-build.md` (its headings). No
  file I was sent to was missing. The skill the checklist names (module-shaping) and the
  commit skill are not here; I read CONTRIBUTING.md in their place and kept to its
  naming rules, its sorted-list rule (the new constants' sets are sorted, one per line)
  and its changelog rule (one new bullet at the top of Unreleased).
- Not done here that a builder on the lead's computer does, one per line:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs: owed, below;
  - Firefox and WebKit browser runs, and the render set: owed, below;
  - the commit step (`moxi repo rules` and its Commit-Check trailer): commits carry no
    trailers and end with `[skip ci]`;
  - reading each tool's installed help or documentation for the `[]` rows: no harness is
    installed here and none may be started; owed to the lead's read, below.
- Installed or worked round, with the time each cost: uv's native-tls setting, the
  `checker` user, uv and the CA bundle copied (about 1 min); tini from apt (under 1
  min); Chromium symlinked under the revision Playwright asks for (1248 to the
  installed 1243, about 1 min); a local `main` set to the base so `moxi-dev check
  --static` compares with it (under 1 min); a restart of this session's worker, which
  cut the first browser part (about 11 min lost).
- Times (UTC, 2027-01-01): first command 04:31:12; last push, this report's own, at about 06:12Z. Of the wall
  time, about 85 minutes were test and check runs (baseline 16, whole suite 15, browser
  parts 45 plus the cut try, targeted runs and the checks about 9).
- This session's tokens, taken at 06:12Z from its transcript
  (/root/.claude/projects/-home-user/<session>.jsonl), each assistant message counted
  once by its id: input_tokens 265, cache_read_input_tokens 25,712,266,
  cache_creation_input_tokens 214,176, output_tokens 86,168, requests 141.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, from the checkout: uv run --locked python -m pytest packages/launcher/tests/test_catalog_panel.py packages/launcher/tests/test_cli.py packages/launcher/tests/test_catalog.py packages/launcher/tests/test_page.py packages/launcher/tests/test_page_child_preset.py -n 2
owed: macOS run on mac-1, the same command
owed: the launcher's browser suite in Firefox: uv run --locked python -m pytest packages/launcher -m browser -n 2 --ui-browser firefox, in parts under 25 minutes
owed: the launcher's browser suite in WebKit: uv run --locked python -m pytest packages/launcher -m browser -n 2 --ui-browser webkit, in parts under 25 minutes
owed: the render set at the tip: moxi rounds render moxi/launch-helper B5
owed: the lead's read of every [] row in S2's table against each tool's documentation, and an answer to decision 3 (apiKeyHelper, env and permissions.additionalDirectories in settings)
owed: moxi rounds check moxi/launch-helper B5 --wait at the tip

Both slices are built and pushed: S1 in 6cc14f4b3, S2 in 2d46ffab4, on
claude/cloud-build-lnh-b5. Nothing is uncommitted. The builder's finish is the lead's to
queue; no switch and no deploy step.

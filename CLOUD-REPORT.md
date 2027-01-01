## Fix pass (lnh-b5-f1)

Two cloud sessions made this pass on claude/cloud-build-lnh-b5-f1, from ece5ecae27 (the
first builder's report commit; its code is the tip the brief calls 627839414b). The first
session wrote the whole fix as one commit, df938cc5a2, and was cut off by its account
before it wrote a report or ran the suite. The second session read that commit against
ece5ecae27 finding by finding, found each finding mended with a test of its own, changed
no code, and made every run again at the tip. So the fix is df938cc5a2 alone; the commits
after it are notes and this report.

- **Merge:** none. The brief says no merge of main, and none was fetched.
- **Where:** `packages/launcher/src/moxi_launcher/catalog.py`, the catalog files
  `launcher.toml`, `claude.toml`, `grok.toml` and `opencode.toml`, the launcher's
  CHANGELOG (the Unreleased bullet reworded), and `tests/test_catalog_panel.py`.
- **Red without the fix:** with the source of ece5ecae27 put back under the tip's tests,
  `tests/test_catalog_panel.py` gives 11 failed, 57 passed: every test named below, and
  the three older ones whose expected values changed with it
  (`test_settings_are_judged_key_by_key_as_the_launch_judges_them`,
  `test_the_marks_are_said_in_words`, `test_the_marks_the_rules_name_are_held`). At the
  tip: 68 passed. Where one test holds two findings or rows, I read each later assertion
  against the base source (by reading, not by a run): each would return `()` there, so
  each is red by itself too.

### Each finding

- **L1 (settings), mended.** A short list of B5's own, `SETTINGS_ASKING_LESS`, marks
  `apiKeyHelper`, `env` and `permissions.additionalDirectories` beside the launch's
  judgement; `harmless_entries` no longer prints them as harmless. Claude Code's
  `settings` row gains `<drops-defaults>`: `settings_dropped` names each `ask` or `deny`
  rule, and a `permissions.defaultMode` or `sandbox`, that your defaults' settings hold
  and the value in their place loses (`without KEY VALUE`), and your defaults' settings
  whole when they can't be read. `read_settings`, and so what a launch accepts or refuses,
  is unchanged. Test: `test_settings_mark_three_keys_the_launch_takes_and_what_drops_your_defaults`
  (it also asserts that the launch's reading of the three keys still finds no posture key
  and nothing unjudged).
- **L2 (OpenCode permission), mended.** The row's marks become `<entries>` and
  `<drops-defaults>`. Each entry is read by `parse_setting`, as the composer reads it, so a
  quoted or spaced `allow` counts, and an entry that doesn't parse counts; in place of your
  defaults' list, each `ask` or `deny` entry that no entry for the same key keeps at least
  as strict is named. Test: `test_an_opencode_permission_is_judged_as_the_launch_reads_it`.
- **L3 (file and folder reach), mended.** `inbox`, `instructions_file`, `brief_file`,
  `handoff`, `writing_skill` and OpenCode `instruction_files` are marked `*`. Test:
  `test_a_file_the_launch_reads_for_the_session_or_an_old_inbox_asks_less`.
- **L4 (skills, Grok memory, headless exit), mended.** `skills` is marked
  `<adds-to-defaults>`, and an empty list in place of your defaults' keep-list counts (it
  keeps every skill). Grok `memory` is marked `true`: the shipped default is true, so it
  counts only where your defaults turn memory off. `headless_exit` is marked
  `<drops-defaults>` and read with comms' own `parse_exit`: it names your defaults'
  `after=` bound when the new rule drops or lengthens it, and falls back to every entry
  left out when comms can't read either rule. Test:
  `test_what_your_defaults_took_away_or_bounded_is_given_back`.
- **L5 (self-relaunch), mended.** `recycle_at_limit` is marked `relaunch`. Test:
  `test_a_self_relaunch_and_a_comms_binding_or_steering_ask_less`.
- **L6 (Comms binding and steering), mended.** `identity` and `scope` are marked `*`;
  `steered_by` gains `<drops-defaults>` beside `anyone`, so `director` where your defaults
  say `nobody` counts. Test: the same one as L5.
- **L7 (harness): no action**, by fleet-lead's note (comms:4611686018427478477): the mark
  on `opencode` and `pi` stays, and nothing was changed for it.
- **L8 (values no judgement covers), mended.** `asks_less` runs the row's own `check`
  first, and names any value it refuses, of every type: a non-number for `run_limit_s`, a
  string or a list of numbers for `skills`, an OpenCode permission entry that doesn't
  parse. The older enum and bool special cases go, since the check covers them. Test:
  `test_a_value_the_row_refuses_asks_less`.
- **M2 (cwd and project), the rejected part mended.** Both lose `*` and take a mark of
  their own, `<folder>`, with its sentence in `mark_words`: "a folder other than the one
  the launch takes anyway, where its own files for the tool allow something or nobody can
  tell". `asks_less` takes the answer about the folder from its caller
  (`start_dir_allows`) and reads no disk; without an answer the row counts. A `cwd` spelled
  as the folder the launch takes anyway (`base`, else the caller's `cwd`, read with `~` and
  normalised but not resolved on disk) asks nothing less. The catalog refuses `<folder>`
  on any other row. The other reach rows of decision 6 stay as built. Test:
  `test_a_start_dir_asks_less_by_the_callers_answer_about_it`.
- **The test of the other side** (point 5 of #b5-marks-decided):
  `test_plain_presets_with_shipped_defaults_ask_nothing_less` holds three presets on
  Codex and one on Claude Code, each with a name of its own, inline instructions, a model,
  the folder the launch takes anyway and `tool_limit = "read-only"`, to no mark on any
  row. It is red at the base (`cwd` was `*` there). **None of L3 to L6's marks touches
  these presets**, so nothing is left to the lead on that point. One thing for the lead to
  know, not decided here: a preset that names its project by the `project` row, rather
  than standing in the folder, counts until its caller (the import, B1) gives the answer
  about the folder, as the note says; and a seat that sets a Comms `identity` now counts
  by L6.
- **Printed text, `--json` and Home:** all three read the marks from the catalog files, so
  they move with them; `test_cli.py`, `test_page.py` and the rest of the launcher's suite
  pass at the tip. `mark_words` has new sentences for the settings, OpenCode permission
  and headless-exit drops, the permission entries and the folder. No page file changed, so
  nothing was rebuilt.
- **Citations moved rows:** none.
- **A new restriction or lost capability:** none. What a launch or a preset accepts is
  unchanged; no caller reads `asks_less` yet.
- **Timed tests:** no new or changed test waits on time, a process or a socket (the
  headless-exit test uses a stand-in parser), so none needed five repeats.
- **New tip:** the code is at df938cc5a2; the branch's tip is this report's commit.

### Runs at the tip (this cloud machine, Linux, Python 3.12, -n 2, one at a time)

- `tests/test_catalog_panel.py`: 68 passed, 1.7 s. With the base's source put back: 11
  failed, 57 passed (above).
- The launcher's whole suite, not browser (`tests/test_contract.py` among it): 15867
  passed, 14 skipped, 1 warning (an existing `test_relaunch.py::test_env` return value),
  1033 s. None red.
- The launcher's browser tests in Chromium (`-m browser`), 644 in six parts by file,
  alphabetical: `test_browser_agents.py` to `test_browser_home_added.py` 88 passed, 360 s;
  `test_browser_home_address.py` to `test_browser_home_fill.py` 124 passed, 729 s;
  `test_browser_home_launch.py` to `test_browser_home_name.py` 139 passed, 464 s;
  `test_browser_home_options.py` to `test_browser_home_running.py` 136 passed, 573 s;
  `test_browser_home_sheet.py` to `test_browser_title.py` 136 passed, 471 s;
  `test_browser_tools.py` 21 passed, 143 s. 644 passed, none failed. (Six parts rather
  than four, to keep each under 140 tests.)
- `moxi-dev check --only names packages/launcher` and ruff on the two touched Python
  files: clean.
- `moxi-dev check --static`, from the repository's root: exit 0 (tags, refs, names, ruff,
  release, pronouns, machine, times, reads and starts pass; 218 s). Two notes on it. It
  compares with `main`; the local `main` here is an old copy of GitHub's, so for the run
  I pointed the local `main` at the build's base cb0340c and put it back at once after
  (never pushed, nothing fetched). And its tag check reads untracked files too: a first
  run failed only on this report file's finding ids (`CLOUD-REPORT.md:7: tag 'L1'` and
  the like), so it was run again with the report moved out of the tree, and passed. On
  the lead's computer the report goes into the round's folder, outside the repository.
- `moxi-dev check --only lint packages/launcher`: exit 0 (sync and lint pass; deptry
  clean on src and tests).

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the checkout; 848M, 40382 files (outside
  `.git`). Its clone was done before my first command (its `.git` is dated 09:32:10Z), so
  I can't tell how long it took. Read, in `notes/designs/launch-helper/`:
  `cloud-prompt-lnh-b5-f1-fix-2.md`, `cloud-brief-lnh-b5-f1-fix.md`, `lead-notes.md`
  whole, `verify-b5-lnh-b5-vb1.md` whole, `design.md` sections 3 and 4, and
  `b5-build.md` (its headings, its runs and its cloud-session and Hand-in sections). No
  file I was sent to was missing. The first session's notes (the CLOUD-REPORT.md it
  pushed) say it read the same files and design section 3.
- Not done here that a builder on the lead's computer does, one per line:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store; no switch to record;
  - Windows (mini-2) and macOS (mac-1) runs: owed, below;
  - Firefox and WebKit browser runs, and the render set: owed, below;
  - the commit step (`moxi repo rules` and its Commit-Check trailer): this session made no code commit; its notes and report commits carry no trailers and end with `[skip ci]`;
  - the module-shaping and commit skills: not here; I read CONTRIBUTING.md's rules where they apply. Since I changed no code, no naming or sorted-list choice was mine; the first session's new constants follow them (`START_DIR_ROWS` and `SETTINGS_ASKING_LESS` one entry per line, sorted), and `moxi-dev check --only names` passes.
- Installed or worked round, with the time each cost: uv's native-tls setting, the
  `checker` user, uv and the CA bundle copied (under 1 min); tini from apt (under 1 min,
  run beside the reading); Chromium symlinked under the revision Playwright asks for
  (1248, to the installed 1243; about 1 min); the local `main` pointed at the base for the
  static check and put back (under 1 min); the static check made a second time without
  this report in the tree (about 4 min).
- Times (UTC, 2027-01-01): first command 09:32:14; notes pushed 09:34:03; last push, this
  report's own, at about 10:53. Of the wall time, about 75 minutes were test and check
  runs (whole suite 17, browser parts 46, static checks twice and lint 11, targeted runs
  about 1).
- This session's tokens, taken at 10:52:17Z from its transcript
  (/root/.claude/projects/-home-user/<session>.jsonl), each assistant message counted
  once by its id: input_tokens 151, cache_read_input_tokens 8,434,848,
  cache_creation_input_tokens 112,980, output_tokens 22,892, requests 79. The first
  session's own figures are lost with its container.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, from the checkout: uv run --locked python -m pytest packages/launcher/tests/test_catalog_panel.py packages/launcher/tests/test_cli.py packages/launcher/tests/test_catalog.py packages/launcher/tests/test_page.py packages/launcher/tests/test_page_child_preset.py -n 2
owed: macOS run on mac-1, the same command
owed: the launcher's browser suite in Firefox: uv run --locked python -m pytest packages/launcher -m browser -n 2 --ui-browser firefox, in parts under 25 minutes
owed: the launcher's browser suite in WebKit: uv run --locked python -m pytest packages/launcher -m browser -n 2 --ui-browser webkit, in parts under 25 minutes
owed: the render set at the tip: moxi rounds render moxi/launch-helper B5
owed: moxi rounds check moxi/launch-helper B5 --wait at the tip

The fix is df938cc5a2, on claude/cloud-build-lnh-b5-f1; this session verified it finding
by finding, changed no code, and ran the suites above at it. Nothing is uncommitted. No
switch and no deploy step. The builder's finish is the lead's to queue.

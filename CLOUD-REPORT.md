high

# Grok Build over ACP: client identifier, rules, modes, questions, folder trust, stopping tasks

Start commit: 28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f (branch `claude/cloud-acp-b23-group-3-extensions`).
Build commit: 91ba9e815b8c0d4d98e53c9a189ec9f5b87ff09b. This report is the second commit.

The start commit had none of this. No client identifier, rules field, mode field, elicitation,
plan or trust handler, or task kill existed for Grok, and the launcher's Grok `acp` mode took
the folder alone. Everything below was built here.

## What was built, file by file

### packages/turns

- `src/moxi_turns/acp/profiles.py`: five new `Profile` fields, right after `session_meta`.
  - `initialize_meta`: the `_meta` at the top of `initialize`'s params.
  - `rules_meta_key`: the key of a new session's `_meta` that takes the start context and the
    instructions as one text.
  - `modes_at_open`: the profile's `modes` are set as each session opens, as a `_meta` field,
    and never by an option; the host reads no mode back.
  - `stop_shell`: the pair (method and params from the session's id and the task's; reader of
    the answer). With it the host offers `stop-shells`.
  - `prompts_off_gap`: the plain-words reason why prompts-off isn't proved.

  Every other profile keeps the defaults (empty, None, False, None, None), so it reads exactly
  as before.
- `src/moxi_turns/acp/host.py`: the changes are small at the call sites, and new methods sit in
  one block before `close()`.
  - `initialize` carries the profile's `initialize_meta`.
  - A new session and a clear's put the rules in `_meta` (`_session_rules`, `_opening_meta`) and
    leave them off the first prompt. A resume keeps them on the first prompt.
  - The mode field is set true on every new session, resume and load. `posture()` and
    `_apply_posture` neither set nor read a mode for a `modes_at_open` profile.
  - `_start` refuses `--needs-guards` with a mode in `no_ask_modes` on a profile whose
    `prompts_off_proved` is false (`_refuse_unproved_no_ask`), before anything spawns, giving
    the profile's `prompts_off_gap`.
  - `profile_question` takes `judged=False` for a question no guard or question mode answers.
  - Open profile questions are closed at a clear (those open before it) and at an exit.
  - `clear` with `stop_shells` goes through `_clear_stopping_shells`. The host offers
    `stop-shells` where the profile has `stop_shell` and the agent can clear.
- `src/moxi_turns/acp/grok.py`:
  - `MODES` (`default` → no field, `auto` → `autoMode`, `bypassPermissions` → `yoloMode`) and
    `PROMPTS_OFF_GAP`.
  - `mcp_elicit` / `_answer_elicit`: `_x.ai/mcp/elicit`.
  - `exit_plan_mode` / `_answer_plan`: `_x.ai/exit_plan_mode`.
  - `trust_request` / `_answer_trust`: `_x.ai/folder_trust/request`.
  - `stop_task` / `task_stopped`: `_x.ai/task/kill`.
  - In the `PROFILE`: `initialize_meta={"clientIdentifier": "moxi"}`, `rules_meta_key="rules"`,
    `modes_at_open=True`, `stop_shell`, `prompts_off_gap`, and the client capability
    `x.ai/folderTrust: {interactive: true}`. The three new methods are added to the sorted
    extension list. `no_ask_modes=("bypassPermissions", "auto")` and `modes=MODES` are set.
    `spawn_env` is untouched.
- `contracts/socket-protocol.md`: `stop_shells` says what it stops on Grok (the uncompleted
  tasks of the task list, `clear` only) and in which order: new session, kill in the old
  session, close the old one. It also gives what reads stopped, an unreadable list, and a new
  session that fails.
- `README.md`: new paragraphs on the client identifier (grants given in Moxi saved apart,
  earlier ones still apply), rules, MCP and plan questions, folder trust and stop-shells.
  - It names the two things left out (F and G, below).
  - It explains how `permission_mode` sets Grok's mode.
  - The prompts-off paragraph no longer says Grok's no-ask mode has no launcher row. It says
    why Grok keeps its prompts (the `@`-attached file) and that the host refuses
    `--needs-guards` there.
- `CHANGELOG.md`: one bullet, first under "## Unreleased".
- `tests/fake_acp_agent.py`: switches for the new requests. `FAKE_ACP_TRUST` (before or after
  the session/new answer), `FAKE_ACP_FAIL_NEW`, `FAKE_ACP_KILL` (per-task answer: killed,
  not_found, gone, error, silent), `FAKE_ACP_KILL_NOTICES` (late notices from the old session),
  and prompts `ask-mcp`, `ask-mcp-url`, `ask-mcp-child`, `ask-plan`, `ask-plan-null` and
  `ask-plan-child`. The task list answers only for the first session.

### packages/launcher

- `src/moxi_launcher/catalog/grok.toml`: the `permission_mode` row only. It gains
  `acp = { flag = "--mode" }` (the host's own flag, as Muse's and Copilot's `--mode` rows go)
  and a doc that names the three values over ACP and what `auto` does. The head comment is
  updated.
- `src/moxi_launcher/compose/acp.py`: `ACP_MODE_VALUES` (Grok: `permission_mode` at `default`,
  `auto`, `bypassPermissions`) and `_fit_mode_values`, run after `catalog.fit`.
  - Chosen and taken → applied.
  - Chosen and not taken → `NotCarried`, naming the three values.
  - The row's own default, unchosen → left out unrecorded (the host's default sends nothing).
  - Unchosen `auto`/`bypassPermissions` → applied only where the launch carries
    `--off-posture` (a replay of a launch that needed it), else left out and recorded.
  - Any other unchosen value → left out and recorded.
- `src/moxi_launcher/presets.py`:
  - `off_posture_rows` measures Grok's ACP mode against the shipped default, not
    `[defaults]` (`_acp_defaults`).
  - `_settle_acp_mode`: a fresh ACP launch with `--off-posture` whose mode only `[defaults]`
    gives has it reset to `default`, source `left-out`, with a warning.
  - `prompts_off_refusal` reads the profile's `prompts_off_gap` with `getattr`, so an older
    turns still works, and gives it in plain words.
- `src/moxi_launcher/catalog.py` (an extra file, see "Extra files"): the help check of an `acp`
  mode's help skips `--mode` where that help's `others` don't name it.
- `README.md`: "Grok's `acp` mode takes the folder and `permission_mode`", with the values, the
  `[defaults]` rule, `--off-posture`, the grant refusal and `auto`'s behaviour. The Grok
  `permission_mode` paragraph points to it.
- `CHANGELOG.md`: one bullet, first under "## Unreleased".

## Tests added, and what each proves

### packages/turns/tests/test_acp_grok.py

- `test_initialize_names_the_client_at_its_top_and_offers_to_ask_for_trust`: `initialize`
  carries top-level `_meta.clientIdentifier: "moxi"`, and the client capability
  `x.ai/folderTrust`.
- `test_another_profile_keeps_its_initialize_and_offers_no_shell_stop`: another profile's
  `initialize` has no `_meta`, and it offers no `stop-shells`.
- `test_stop_shells_is_offered_for_grok_and_for_no_other_shipped_profile`: only Grok's profile
  has `stop_shell`.
- `test_a_new_session_and_a_clears_take_the_start_context_and_instructions_as_rules`: rules (start
  context first) are in `_meta.rules` on the new session and on the clear's. The first prompt
  holds neither.
- `test_a_resume_sends_no_rules_and_puts_them_on_the_first_prompt`: a resume sends no `rules`,
  and the first prompt carries them.
- `test_a_session_with_neither_sends_no_rules`: an empty text sends no `rules`.
- `test_each_mode_sets_its_field_on_every_session_it_opens`: `auto` → `autoMode: true` and
  `bypassPermissions` → `yoloMode: true`, on the new session, a clear's and a resume.
- `test_the_default_mode_sends_neither_field_and_none_is_ever_sent_false`: `default` sends no
  field, and no field is ever sent `false`.
- `test_no_mode_is_set_by_an_option_or_read_back`: with a mode option offered, the host sets no
  option. The posture is empty, and the agent record holds no mode.
- `test_the_hooks_are_registered_and_deny_a_covered_call_in_every_mode`: the client hooks are
  registered and a deny stops a call in `default`, `auto` and `bypassPermissions`.
- `test_needs_guards_in_a_mode_where_nothing_asks_is_refused_before_a_session_opens`: `--needs-guards`
  with `auto` or `bypassPermissions` refuses before any session/new. The reason names the file
  attached without a tool call.
- `test_needs_guards_in_an_asking_mode_starts`: `--needs-guards` with no mode or `default`
  starts.
- `test_an_mcp_servers_question_carries_its_title_schema_and_server`: the elicitation becomes a
  `question` titled with `message`, with `requestedSchema` and the server's name in detail. An
  accept answers `{"outcome":"accept","content":…}`.
- `test_an_mcp_question_declined_or_cancelled_goes_as_it_is`: decline and cancel are answered
  as such.
- `test_an_mcp_question_in_another_mode_is_refused_as_the_standard_one_is`: a non-form mode is
  refused with -32601, as the standard elicitation is, and no interaction opens.
- `test_question_mode_judges_an_mcp_question_and_a_plan`: a question-mode guard judges both at
  the ask step (two guard forms).
- `test_grok_resolving_an_mcp_question_or_a_plan_withdraws_it`: `interaction_resolved` with the
  `tool_call_id` closes each `withdrawn`.
- `test_a_subagents_mcp_question_or_plan_is_recorded_under_the_child`: a subagent's question or
  plan is under the child's id.
- `test_each_choice_on_the_plan_answers_its_outcome`: approve → `approved`, keep planning →
  `cancelled` (with feedback when given), drop → `abandoned`.
- `test_a_plan_declined_or_cancelled_keeps_planning`: decline and cancel → `cancelled`.
- `test_the_plan_is_one_question_whose_text_the_page_shows`: the plan's text is in the row the
  Sessions page shows.
- `test_a_plan_grok_gave_no_text_for_says_so`: a null plan says Grok gave none.
- `test_the_trust_question_names_the_place_and_what_trusting_it_allows`: the title names the
  folder and says MCP servers and hooks run. It has no agent and no required choice.
- `test_the_trusting_choice_answers_trust`: only accept + the trusting choice →
  `{"outcome":"trust"}`.
- `test_any_other_answer_leaves_it_untrusted`: other choices, an accept with no choice, decline
  and cancel → `{"outcome":"reject"}`.
- `test_the_trust_question_waits_whatever_guards_and_question_mode_are_on`: no policy, question
  mode or guard answers it.
- `test_a_prompt_runs_while_the_trust_question_waits_and_it_is_answered_later`: the session
  works meanwhile, and a later answer reaches Grok.
- `test_a_trust_request_before_the_sessions_answer_is_the_main_sessions`: a request that comes
  before session/new's answer is the main session's.
- `test_the_trust_question_open_at_a_clear_is_closed_as_a_cancel_closes_it`: a clear closes it
  (reject sent), and the new session's own trust question stays open.
- `test_the_trust_question_open_at_an_exit_is_closed_as_a_cancel_closes_it`: an exit closes it.
- `test_a_clear_stopping_shells_opens_the_new_session_kills_then_closes_the_old`: end to end
  through the endpoint. The order is session/new, `_x.ai/task/kill` in the old session, then
  session/close of the old one. It settles `ran` with `Shells(("runs",), (), True)`.
- `test_a_clear_without_stop_shells_keeps_its_order`: close old, then new, as before.
- `test_a_task_grok_no_longer_has_counts_as_stopped`: `not_found` and `session not found` read
  stopped.
- `test_a_kill_that_fails_leaves_the_task_with_why`: an error is `left` with Grok's words.
- `test_a_kill_grok_does_not_answer_in_time_is_left_timeout`: no answer in the stop time →
  `left` `timeout`.
- `test_an_unreadable_list_is_not_vouched_for_and_the_clear_runs`: `unlisted`, not complete,
  and the clear runs.
- `test_a_new_session_that_fails_stops_nothing_and_the_old_session_goes_on`: nothing is killed
  or closed, and the old session answers a prompt.
- `test_a_clear_settled_before_it_took_effect_stops_nothing`: no kill, but the old session is
  closed.
- `test_the_left_sessions_late_notices_open_no_turn_and_list_nothing`: background_tasks,
  queue, turn_completed and a message chunk from the old session open no turn and add nothing.

### packages/turns/tests/test_acp_prompts_off.py

- `test_groks_modes_where_nothing_asks_are_named_and_say_why_they_are_not_proved`: Grok's
  `no_ask_modes`, `prompts_off_proved` false, the gap names the attached file, and no other
  profile has a gap.

### packages/launcher/tests/test_grok_acp.py

- `test_each_mode_value_chosen_is_given_to_the_host_as_its_mode` (×3): the host gets
  `--mode default|auto|bypassPermissions`. There is no `--permission-mode` and nothing is
  recorded not-applied.
- `test_a_mode_value_the_host_does_not_take_is_refused_chosen_and_left_out_unchosen` (×3):
  `acceptEdits`, `dontAsk` and `plan` are refused when chosen, naming the three values. Unchosen,
  they are left out and recorded.
- `test_the_rows_own_default_unchosen_is_sent_as_no_mode_and_not_listed`.
- `test_a_mode_where_nothing_asks_unchosen_is_sent_only_with_off_posture` (×2): the replay
  case.
- `test_the_other_targets_spell_the_mode_as_they_did` (×2): terminal and headless still compose
  `--permission-mode`, with no `--mode`.
- `test_the_help_check_of_grok_agent_does_not_expect_the_hosts_mode`: `grok agent --help`
  without `--mode` diffs clean.
- `test_a_presets_mode_reaches_the_host` (×3): from a preset, through `resolve` and
  `compose.build`.
- `test_a_mode_where_nothing_asks_needs_off_posture_typed_or_from_a_preset` (×2): refused typed,
  from a preset, and where `[defaults]` holds the same value. It composes with `--off-posture`.
- `test_a_mode_from_defaults_alone_is_left_out_and_recorded` (×2): without `--off-posture` it
  is left out and recorded. With it, it is reset to `default` with a warning, and no `--mode`
  is sent.
- `test_a_mode_where_nothing_asks_is_never_granted_for_grok`: uses turns' real Grok profile, a
  preset's mode, unattended, with a call-step guard on. It is refused, the reason names the
  attached file, the hint names `--off-posture`, and with `--off-posture` nothing is composed
  with `--needs-guards`. Together with the turns test of the host's own refusal, this is the
  check that nothing added here lets Grok run with its asking off through `--needs-guards`.
- `test_a_resume_or_relaunch_keeps_the_mode` (×4): a stored launch with `auto` or
  `bypassPermissions` resumes and relaunches with `--mode` and `--off-posture`.

## Tests changed, and why

- turns `test_acp_grok.py::test_the_profile_is_registered_with_its_own_process`: Grok's
  `client_meta` now holds the folder-trust capability, which the test had asserted empty.
- turns `test_acp_grok.py::test_a_session_updates_nothing_and_puts_its_instructions_on_the_first_prompt`
  is renamed `…_takes_its_instructions_as_its_rules`. The instructions now go in `_meta.rules`,
  not the first prompt.
- turns `test_acp_prompts_off.py::test_the_no_ask_modes_are_the_profiles_own_loosest_modes`:
  Grok's line is now `("bypassPermissions", "auto")` (it was empty).
- launcher `test_grok_acp.py::test_a_row_the_mode_does_not_take_is_refused_or_shown_as_not_applied`:
  the `permission_mode-bypassPermissions` case is removed, because the `acp` mode now takes that
  row. The new mode tests above cover it.

## Suites

All runs used umask 022, `uv run --locked pytest -n 4`, one package per run.

- turns, whole suite: **5602 passed, 1 failed, 17 skipped** in 255.8 s (wall 258 s). The
  failure, `tests/test_acp_chat.py::test_the_reader_keeps_interactions_and_an_open_chat_over_its_watch`,
  is a timing test on a generic profile, which none of this touches. It passed alone and in six
  further runs of `test_acp_chat.py` with `test_acp_grok.py` under `-n 4` (222 passed each), so
  I read it as a flake under full-suite load.
- launcher, whole suite: **10860 passed, 0 failed, 2 skipped** in 250.4 s (wall 252 s).
- Five times under `-n 2`, `tests/test_acp_grok.py tests/test_acp_prompts_off.py` (every new
  process, socket and timing test): 186 passed each time, in 14.1 s, 13.7 s, 26.4 s, 13.3 s and
  13.2 s.
- After the full turns run, four new names were renamed for the names check (below), and those
  two files were run again: 186 passed.
- `uv run --locked moxi-dev check --static`: the first run failed `names` (MX3: `folder` in
  `folder_trust`, a binding and four test names). After the renames: **exit 0**, every check
  pass.
- `uv run --locked moxi-dev check --only lint`: **exit 1**, only from the known
  `packages/moxi-dev/tests/test_kit.py:868 DEP001 '_wmi'`. turns and launcher lint pass.

## Scan

`moxi publishing scan --ci --rev HEAD --from 28bfe4fa1… .` on the build commit: **exit 0**,
no output. I also read the diff for home paths, machine names, user names and tokens and found
none. The scan runs again over both commits before the push.

## Decisions (readings a–l)

- **a** (minor; forecloses nothing). The fields are `initialize_meta`, `rules_meta_key` (one
  field, the `_meta` key, in place of a new `instructions`/`start_context` value),
  `modes_at_open`, `stop_shell` (a `(params, reader)` pair) and `prompts_off_gap`, all
  directly after `session_meta`. The launcher reads `prompts_off_gap` with `getattr`.
- **b** (minor). The rules are start context then instructions, joined as a first prompt joins
  them. An empty text sends no `rules`, and the first prompt then carries nothing either.
- **c** (minor). The agent record shows no mode for Grok at all; "may" left that open, and
  nothing is read from Grok. The launch row keeps the chosen value.
- **d** (minor). `acceptEdits`, `dontAsk` and `plan` are refused when chosen, naming
  `default, auto, bypassPermissions`, and left out and recorded as a default.
- **e** (major; forecloses `[defaults]` ever setting Grok's ACP mode). From `[defaults]` alone,
  `auto` and `bypassPermissions` are left out and recorded. A replay chooses no row, so the
  composer can't tell a replay's stored mode from a `[defaults]` one. The composer therefore
  keeps an unchosen no-ask value only with `--off-posture`, which a replay carries from its
  stored row. The fresh `[defaults]` + `--off-posture` case is caught earlier in `resolve`
  (`_settle_acp_mode`: reset to `default`, with a warning). Chosen, both need `--off-posture`,
  also where `[defaults]` holds the same value (`_acp_defaults`).
- **f** (minor). `auto` is offered wherever `bypassPermissions` is, and a watched launch isn't
  refused. The row doc and the launcher README say a call auto mode judges unsafe is refused to
  the model with no question to the person.
- **g** (minor). The host's refusal applies to every profile with `prompts_off_proved` false.
  No existing test broke (the Copilot and Muse `needs_guards` tests use asking modes), so it is
  not limited to Grok. Every shipped profile is unproved, so the launcher never grants
  `--needs-guards` today.
- **h** (minor). Title is `message`, schema is `requestedSchema`, and the server's name is in
  detail. A non-form mode is refused with -32601 "only form elicitation is offered", as the
  standard elicitation handler answers an unsupported mode. Accept carries the content;
  decline and cancel go as they are.
- **i** (minor). The plan is one question with `choice` (three values, not required) and an
  optional `feedback`. Feedback goes only with keep planning. Decline, cancel, a guard's deny, a
  clear, an exit and an accept with no choice all give `cancelled`. A null plan says
  "Grok gave no plan".
- **j** (minor). Two choices, not required. Only accept + "Trust this folder" gives `trust`. The
  question is asked with no agent, recorded as the host's main session (whatever id it holds at
  that moment), never a subagent's. A clear closes the questions open before it (`reject`), not
  the one the new session asks. The title adds "Grok found its mcp configuration." when
  `configKinds` names it.
- **k** (minor). The order is as read: list, new session, `command_took_effect`, kill each
  listed uncompleted task of the old session (10 s in all), close the old session, then
  `command_ran`.
  - **Wrong against the code:** a list that can't be read at the endpoint's busy snapshot still
    refuses the command `busy-agents` before the host sees it. "Not vouched, the clear still
    runs" holds only where the list fails inside the host's own step. That is what the test
    checks at the host level.
- **l** (minor). `not_found`, and `"session not found"` after a close, read stopped, not as
  errors.

## F and G, left out

- **F, pinning and reading the mode.** The host sends no `false` field and reads no mode.
  Grok 1.0.116 doesn't undo a settings-file `defaultMode` for `yoloMode: false`,
  `autoMode: false`, a flag, a prompt or `session/set_mode`. No wire field shows the mode in
  force: the hook payload's `permissionMode` read "default" while calls ran unasked. The
  settings-file check (`off_posture`) is unchanged and stays what keeps the mode.
- **G, the reopen without replay.** No `noReplay` and no `add_dir`. Grok refuses
  `additionalDirectories` on new, load and resume (-32602, "a session works only in its cwd"),
  and its sessions reopen by resume, which replays nothing.

## Facts that didn't fit the code

- The busy snapshot (above, under k).
- The host's chat replay by `session/load` doesn't carry the mode field. Grok reopens by
  resume, which does, so nothing uses that path for Grok today.
- `--keep-stricter` goes to the host where the mode row was not chosen (a replay). The host
  ignores it for a `modes_at_open` profile.

## Extra files

- `packages/launcher/src/moxi_launcher/catalog.py` is needed because the help check expects
  each `acp` spelling's flag in that mode's help. The real `grok agent --help` has no `--mode`
  (it is the host's), so `moxi doctor` would report it removed.
  - Muse's and Copilot's `--mode` rows avoid this by being hidden ACP-only rows. Grok's
    `permission_mode` is shared with its terminal modes and can't be hidden, and the brief
    allows touching no other row.
  - The change is three lines in `_diff_one`: skip an `acp` mode's `--mode` where the help's
    `others` don't name it.

## Deploy

Nothing beyond installing both packages together. No interface number, setting, environment
variable or database change. The launcher reads the gap with `getattr`, so its grant refusal
still works with an older turns. An older turns host given `--mode` for Grok was not tried, so
install both together.

## Things the lead must know

- The host's `--needs-guards` refusal is general (reading g).
- The `busy-agents` limit is in reading k.
- A Grok launch's agent record shows no mode.
- Grok's trust question is the only interaction with `judged=False`. It sits under the main
  session even when Grok asks before the host has the new id.
- The session's own instructions asked for a startup tool call that no tool here offers, so
  none was made.

## Owed by the lead

Test files changed: `packages/turns/tests/test_acp_grok.py`,
`packages/turns/tests/test_acp_prompts_off.py`, `packages/turns/tests/fake_acp_agent.py` and
`packages/launcher/tests/test_grok_acp.py`.

To try on a real Grok 1.0.116:

1. Give an "always allow" in a Moxi session and see it land in `permission_moxi.toml`. An older
   grant in `permission.toml` should still apply.
2. A new session and a clear carry the instructions in `<human_rules>`, not in the first
   message. A resume keeps them.
3. Launch with `permission_mode = "auto"` and with `bypassPermissions` from a preset, with
   `--off-posture`. Writes and shells run unasked, the guard hook still denies, and an
   auto-blocked command reaches the model only. Without `--off-posture` the launch is refused.
4. An MCP server's form question and a plan approval appear on the Sessions page. Each answer,
   including keep planning with feedback, reaches Grok, and both close when Grok resolves them.
5. In an untrusted folder with a project `.mcp.json`: the trust question names the folder. A
   prompt runs while it waits. Trusting starts the servers and Grok stores it; any other answer
   leaves the folder untrusted, and a clear closes the open question.
6. Start a background task, then clear with `stop_shells`. The task is killed with no model
   call, the report lists it stopped, and nothing from the old session opens a turn.
7. Run `moxi doctor` against the real `grok agent --help` and see no `--mode` reported removed.

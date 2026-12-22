# Cloud report: OpenCode's subagent and retry marks over ACP

Start commit: `62b10f606dbd285d9f174c1478c2c3926502b0dd`. Branch:
`claude/cloud-acp-b16-opencode-subagents`. Build commit: the one before this report's.

Nothing of this was in the start commit: no reader of `opencode/child-session` or
`opencode/retry` existed, and OpenCode's profile set no `agent_of`. All of it is built here.

Both marks were seen only against the test fake (`tests/fake_acp_agent.py`), with frames
shaped as OpenCode 2.4.5's source gives them in the design's facts. No OpenCode ran.

## What was built, file by file (all in `packages/turns`)

- `src/moxi_turns/acp/profiles.py`: two optional `Profile` fields directly after `agent_of`.
  `child_of` reads a child record from an update or a tool call: (id, title or None,
  parent's id), or None. `retry_of` reads an update's retry mark: None (no mark, or one of
  another shape), `"over"` (the mark is null), or `(attempt, message)`. Both default to None.
  No other profile sets them.
- `src/moxi_turns/acp/opencode.py`: `CHILD_MARK`, `RETRY_MARK`, and the readers `child_of`,
  `agent_of` (the id from `child_of`) and `retry_of`, set on `PROFILE`; `__all__` gains
  them in sorted order (the list was rewrapped to keep it sorted). The module docstring
  gains a paragraph on both marks. `tested` stays 1.19.5.
- `src/moxi_turns/acp/host.py`: one constant (`RETRY_MESSAGE_CHARS`), three fields in
  `__init__` beside `_children`, one-line calls into new methods, and the new methods in
  one block of their own before the chat section:
  - `_prompt_done`: `self._settle_marks()` right after the prompt is claimed;
  - `_tool_name`: `_child_tool_name` is asked before the title lookup;
  - `_permission`: `self._note_child(call)` before the interaction opens;
  - `_elicitation`: passes `self._question_child(params)` as the agent;
  - `_agent_of`: a child mark naming one of the host's own sessions is no mark
    (`_own_child`, which is False for any profile without `child_of`);
  - `_update`: `self._note_retry(update, session_id)` after the chat projection;
  - `_route_update`: `self._note_child(update)` before the existing child branch.
  The two `self.endpoint.prompt(reason, "stop", opens=False)` lines were not touched, and
  nothing was moved or reflowed.
- `tests/fake_acp_agent.py`: `test/finish` answers the held prompt with a stop reason or an
  error; answers to requests sent by `test/emit` with an id starting `emitted-` are taken
  quietly (the log holds them); `FAKE_ACP_REPLAY_UPDATES` sends given updates during
  `session/load`.
- `tests/test_acp_opencode.py`: the `hosted` fixture takes `resume` and profile fields;
  the tests below.
- `README.md`: in the `opencode acp` part, "A subagent's calls send no request at all"
  now says it of 1.19.5 (nothing else of that paragraph changed; the line was not
  rewrapped); a new paragraph on both marks.
- `CHANGELOG.md`: one bullet first under "## Unreleased".
- `contracts/socket-protocol.md`: the `chat` part's `moxi` events gain `retry` with its
  three states.

No interface number, setting, environment variable, capability or protocol version was
added. No other package was changed.

## Tests added (`tests/test_acp_opencode.py`)

- `test_the_marks_are_read_only_in_their_own_shape`: the readers on good marks, a
  non-string title, null, an empty `_meta`, `attempt: true`.
- `test_a_profile_without_the_mark_readers_has_none`: the test profile has neither field;
  only OpenCode's registered profile sets them.
- `test_a_marked_update_lists_its_child_as_a_running_subagent`: kind `subagent`, `running`,
  busy, title as description; a second-level child's parent is the child's id, a first
  level's is None; a later mark with no title keeps it; a call's title never replaces it.
- `test_a_childs_text_is_its_own_and_not_the_answer`: main text before and after is the
  answer, the child's chunk carries its `agent_id`, `late_pieces` unchanged.
- `test_a_childs_updates_open_no_turn_and_are_no_late_pieces`: with no prompt running.
- `test_the_prompts_response_leaves_a_running_child_unknown[answer|cancel|error]`:
  `unknown`, `final` None, not busy, and an `only_if_idle` + `refuse_agents` delivery goes
  in and is answered.
- `test_a_mark_in_a_later_turn_makes_the_child_running_again`.
- `test_a_clear_forgets_a_marked_child`.
- `test_a_childs_permission_request_is_the_childs[after-update|first-sign|after-response]`:
  the interaction has the child's `agent_id` and the request's session id, all options,
  the child is listed (`unknown` after the response), and the endpoint's answer reaches
  the agent as the chosen option.
- `test_a_request_without_the_mark_beside_a_running_child_is_the_main_sessions`.
- `test_a_guard_on_the_tools_own_name_refuses_a_childs_request[True|False]`: by the
  standard `name`, and without one by the title with the child's prefix taken off.
- `test_a_childs_request_is_judged_as_a_subagents_call[agents|main]`.
- `test_a_forced_permission_is_allowed_by_policy_only_for_the_main_agent`.
- `test_a_childs_question_goes_under_the_child_by_its_call[...]`: by its `toolCallId`; an
  unknown one, none, and an ended call give the main session.
- `test_a_retry_shows_one_line_that_changes_until_it_is_over`: exact words, `retrying`,
  the same item on a higher attempt, `retried` on null, a second step's attempt 1 is a new
  line, the response body is nowhere in the chat.
- `test_a_retry_open_when_the_response_comes_is_ended[answer|cancel|error]`.
- `test_a_childs_retry_is_its_own_line`.
- `test_a_retry_message_is_cut_to_its_first_line`: several lines, and 500 characters cut to
  200.
- `test_a_child_mark_of_another_shape_is_no_mark[...]` (14 cases: `_meta` null, a string,
  a list; the mark null, a string, a list, empty, and each of `id`/`parentID` missing,
  empty or of the wrong type): the text is the answer, the request is the main
  session's, nothing is listed.
- `test_a_child_mark_naming_the_session_itself_is_no_mark`.
- `test_a_retry_mark_of_another_shape_shows_nothing[...]` (14 cases, null included: null
  with no line open does nothing) and `test_a_retry_mark_of_another_shape_leaves_an_open_line[...]`
  (12 cases).
- `test_a_retry_mark_is_not_the_agent_acting_on_the_prompt`: a prompt whose only update is
  a retry mark reads as unanswered, as without the mark, and its line is `ended`.
- `test_a_retry_mark_with_no_prompt_running_shows_nothing`.
- `test_a_replay_lists_no_child_and_shows_no_retry`: through a real `session/load` replay,
  and with `_replaying` set while a prompt runs.

Existing tests that pin an old answer and changed with it: none. The suites of Codex,
Copilot, Grok and Muse pass as they are.

## Suites run (all as an ordinary user, umask 022, UV_PYTHON=3.12)

| run | result | wall time |
|---|---|---|
| `packages/turns` whole suite, `-n 4` | 5510 passed, 17 skipped, 4 warnings | 233 s |
| `packages/turns` `-m browser`, `-n 4` | 72 passed | 65 s |
| ACP suites after the last small edit (`test_acp_{opencode,copilot,interactions,chat,grok,muse,codex}.py`) | 487 passed, 4 warnings | 25 s |
| `moxi-dev check --static` | exit 0 (ruff, renames, names, refs, pronouns, machine, times, reads pass) | 285 s |
| `moxi-dev check --only lint` | fails only on deptry's `_wmi` in `packages/moxi-dev/tests/test_kit.py` (known); turns' lint passes | about 5 min |

The 4 warnings are `PytestUnhandledThreadExceptionWarning` (a reader thread's `readline of
closed file`) in four Copilot and Muse tests; the same 4 appear with this change stashed.

Five times under `-n 2`, `tests/test_acp_opencode.py -k 'child or retry or mark or
forced_permission or replay'` (the new tests, which wait on the fake's process and pipes):
101 passed each time, 8.4 s, 8.5 s, 8.5 s, 8.9 s, 9.3 s.

Browser tests: the pinned Playwright wants Chromium build 1248 and 1243 is installed; a
folder of symlinks naming 1243 as 1248, given as `PLAYWRIGHT_BROWSERS_PATH`, let them start.

## Readings a to j, as built

- a (minor). The child mark counts when it is an object whose `id` and `parentID` are
  non-empty strings; `depth` isn't read; a `title` that isn't a non-empty string is no
  title. An `id` equal to the host's session id or one of its own earlier ids is no mark:
  that check is in the host (`_own_child`), since the profile can't know the ids, and it
  applies only to a profile with `child_of`.
- b (minor). `parent_id` is None when `parentID` is the host's session or one of its own;
  else it is `parentID`.
- c (major). At each prompt response (answered, cancelled, failed, refused as busy, and
  the response before a stop hook sends the agent on), each marked child still `running`
  turns `unknown`, `final` None, not busy. Only children seen through the mark are
  touched; `_end_children` (Copilot's) is not used. The settle sits in `_prompt_done`, so it
  runs before the turn ends and before any waiting delivery is let in. A later mark makes
  it `running` again. Forecloses nothing: a real end signal could set `done` later.
- d (minor). A child's request with no prompt running lists the child as `unknown`.
- e (minor). A question goes under a child where its top-level `toolCallId` is a call an
  update under the mark gave that child, the call hasn't ended (`completed` or `failed`),
  and the child is still listed (so a clear drops it). Otherwise it is the main session's.
  The message's prefix is not read.
- f (minor). `attempt` counts as a whole number of 1 or more; `true` is not; a float
  that is whole (JSON can give `2.0`) counts. `error.message` must be a non-empty string.
  The time and every other field of `error`, `response.body` included, are never read.
- g (minor). The words are as given, with the profile's title. The message shown is its
  first line that isn't blank, stripped, then cut to 200 characters with nothing added.
- h (minor). A higher attempt of the same session or child in the same prompt changes
  the same item back to `retrying`, even after `retried`; one not higher starts a new line.
  An older line still `retrying` when a new one starts stays open until the response ends
  it. A null with no line open does nothing.
- i (minor). The retry mark is read only while a prompt of the host's is running (an open
  turn), for the host's own session id, and not during a replay. `session_info_update` is
  not an answer update, so the mark doesn't count as the agent acting: a prompt whose only
  update is a retry reads as unanswered, as it does without the mark.
- j (minor). A retry mark of another shape leaves an open line as it is.

## Other decisions and things that didn't quite fit

- A child's work updates still mark the prompt as acted on (`_note_answer` runs before
  the child branch, as for Copilot), so a prompt whose only output is a subagent's is not
  read as unanswered. The design was silent; this is how `agent_of` already works.
- "The agent's end" for the retry line is the pending prompt failing as the connection
  closes, which goes through `_prompt_done` like any response, so its open lines read
  `ended`.
- The elicitation's `toolCallId` is read at the top level of its params. If OpenCode puts
  it elsewhere, the question shows under the main session, as today.
- `_child_calls` is not emptied by a clear (the clear's line was left alone); a stale entry
  can't place a question under a child that is no longer listed.
- `self_start` stays False. Consequence seen in the code: if OpenCode begins work with no
  prompt of the host's running (a background child waking the main session), the main
  agent's updates count as late pieces as today, a marked child is listed `unknown`
  rather than `running`, and a retry mark shows no line, since it is read only during a
  prompt. Nothing built for it.
- The page (`packages/sessions/web/src`, not changed). turns' page handler already passes
  `agent_id` and `event` on each chat item and `agent_id` on each interaction
  (`pagehandlers._chat_item`, `_interaction_row`). On the page: `acp-model.ts`'s
  `ChatItem` type has no `agent_id` (nor `event`) and `parseChatItem` drops them;
  `Interaction.agent_id` is parsed but nothing draws it. For a subagent's request to be
  seen under that subagent: add `agent_id` (and `event`) to `ChatItem` and read them in
  `parseChatItem`; in `acp.ts`, have `SessionsChat.#item` show the item's (or its
  interaction's) `agent_id`, or the matching entry's description from the session's
  `agents` list, in the item's label or meta line; and have `SessionsWaiting.render` show
  `one.agent_id` beside the session link in each "Waiting on you" row. The retry line
  already draws as it is: a `moxi` item's text with its `state` in the meta line.
- The `hosted` fixture in `tests/test_acp_opencode.py` gained two keyword arguments; no
  existing test's use of it changed.

## Deploy steps

None: no config, setting, store or migration.

## Owed by the lead

- Windows and macOS runs of the changed test files: `packages/turns/tests/test_acp_opencode.py`
  and `packages/turns/tests/fake_acp_agent.py`. Nothing in them depends on Linux.
- A real OpenCode 2.x run to see both marks; only the fake sent them here.

## Scan

`moxi publishing scan --ci --rev HEAD --from 62b10f606dbd285d9f174c1478c2c3926502b0dd .`,
run after both commits: exit 0, no finding printed (its only output was uv building the
workspace's packages). My own read of `git diff 62b10f606..HEAD` found no home path, machine
name, user name, token or key.

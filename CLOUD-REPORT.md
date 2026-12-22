high

# Cloud report: turns, OpenCode 2 over ACP

- Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f` (on `origin/ci/queue-28bfe4fa1e45-760`), branch `claude/cloud-acp-b34-opencode-2`.
- Build commit: `e034886b3aa850295aafe0327a9d5ea4321d9d4c` (one commit, 8 files, all in `packages/turns`).
- The first line above is the output of `printenv CLAUDE_EFFORT`, the session's first command.

## What the start commit already did

`_route_update` already opened a self-started turn past `late_grace_ms` for the kinds in
`WORK_UPDATES` only; `submit`, `cancel` and the ledger already treated such a turn as open;
a subagent's update and permission request already opened no turn. So point 5 (a
subagent's request after the prompt opens an interaction, never a turn) needed no code:
it is now tested on 2.x. Everything else below is new.

## What was built, file by file

- `src/moxi_turns/acp/profiles.py`: three optional `Profile` fields, together, directly
  after `retry_of`: `agent_fields` (the version rule: from `agentInfo` to the fields that
  differ), `child_started` (the subagent a main agent's call starts: id and title), and
  `children_told_in_prompt` (bool: the harness tells of a subagent only during its prompt;
  turns on settling a subagent's open calls and placing a question by title). Every other
  profile leaves them at their defaults and reads as before.
- `src/moxi_turns/acp/opencode.py`: `agent_fields` (a 2.x version gives `self_start=True`,
  `late_grace_ms=GRACE_MS` (500), `child_started`, `children_told_in_prompt=True`; any other
  gives nothing), `child_started` (reads `rawOutput.metadata.sessionID` and
  `rawInput.description` of the main agent's `subagent` call; none for a failed call or one
  with no id there), constants `GRACE_MS`, `SUBAGENT_TOOL`, `_V2`; the profile sets
  `agent_fields=agent_fields`; the module docstring gains a "By version" part; `__all__`
  gains the two functions in sorted place. `tested` stays `1.19.5`.
- `src/moxi_turns/acp/host.py`: one-line calls in `_start` (`self._take_agent_fields()`
  right after `agent_info` is read, before `_set_capabilities`), `release`
  (`self._settle_marks()`), `_elicitation` (the placed question), `_update`
  (`self._note_started_child(update)` before `_remember_call`) and `_settle_marks`
  (`self._settle_child_calls()`). New methods beside `_note_child` and `_settle_marks`:
  `_note_started_child`, `_question_by_title`, `_settle_child_calls`, `_take_agent_fields`.
  None of `submit`, `_prompt_done`, `_end_prompt`, `append`, `_open_interaction`,
  `_permission`, `_judge_question`, `_route_update` or `_chat_update` changed.
- `contracts/socket-protocol.md`: a `tool` item's `status` can read `unknown`, and when; a
  `retry` line also ends at the release of a turn the agent began. The agents part says
  nothing of OpenCode over ACP (its OpenCode sentence is about the OpenCode server host),
  so it is unchanged.
- `README.md`: in the "OpenCode 2 adds two marks" paragraph, the `running` sentence gains the
  exception for a subagent working on in a later prompt; one paragraph after it for the
  version, the grace and both its costs, Release, Cancel that may not stop the work, the
  half sentence on a release while OpenCode still works, and one sentence on listing,
  settled calls and question placement.
- `CHANGELOG.md`: one bullet, first under `## Unreleased`.
- `tests/fake_acp_agent.py`: the `initialize` answer reports the version
  `FAKE_ACP_AGENT_VERSION` gives as JSON (`null` leaves it out); default `"1.0"` as before.
- `tests/test_acp_opencode.py`: the tests below, and `WORK_UPDATES` imported beside `launch`.

No other file and no other package was needed. No interface number, setting or environment
variable of the product was added (the fake agent's variable is a test seam).

## Tests added (all in `tests/test_acp_opencode.py`, 64 items)

- `test_only_a_2x_version_changes_the_profiles_fields`: 2.4.5, 2.0.0, 2.0.0-beta.1,
  2.11.3+build.7 and 2.4 change the fields; 1.19.5, 3.0.0, 20.1.0, "2", "v2.4.5",
  " 2.4.5", "2.x", "", missing, 2 and 2.4 (numbers) change nothing.
- `test_the_profile_as_shipped_keeps_its_tested_ways`: the shipped profile is 1.19.5,
  `self_start` off, grace 2000, no reader; only OpenCode has a version rule.
- `test_v2_settles_its_ways_at_start_and_offers_turn_end`: on 2.4.5 the host's profile has
  `self_start`, 500 ms, and `turn-end` is offered.
- `test_every_kind_of_work_is_one_the_v2_tests_open_a_turn_with`: the kinds tested are
  exactly `WORK_UPDATES`.
- `test_v2_work_with_no_prompt_in_flight_opens_a_turn[4 kinds]`: each kind of work with no
  prompt in flight opens a self-started turn, which Release ends.
- `test_v2_what_is_not_the_main_agents_work_opens_no_turn[5]`: metadata, a
  `tool_call_update` alone, a subagent's updates, its permission request and its question
  open no turn past the grace; the request and the question open an interaction under the
  subagent with no turn id.
- `test_v2_work_right_after_a_response_opens_its_turn_past_the_grace[answer, cancel]`: after
  an answered and a cancelled response, pieces at 0 ms and 400 ms after the close open no
  turn and are no late pieces; the first piece at 600 ms opens the turn and carries its id.
  The close time is set, not waited out.
- `test_v2_a_turn_the_agent_began_takes_cancel_and_stays_open_until_release`: Cancel answers
  `sent`, `session/cancel` reaches the agent, the turn stays open; an only-if-idle delivery is
  refused `busy-turn`; a plain delivery waits and runs after Release; an only-if-idle one
  then goes in.
- `test_v2_a_subagents_open_call_is_settled_with_it[answer, cancel, error, release]`: the
  subagent reads `unknown`, its open call's item `unknown`, the main agent's open call keeps
  `in_progress`; a later update for the settled call makes its item `completed`.
- `test_v2_release_ends_an_open_retry_line`: Release settles the retry line as a response does.
- `test_v2_a_subagent_that_sent_nothing_is_listed_from_the_call_that_starts_it`: the three
  2.4.5 frames list `ses_CHILD` as "Look around", `running`, during the prompt; `unknown`
  after the response.
- `test_v2_a_subagent_call_that_names_no_new_subagent_lists_none[6]`: a failed call, no id,
  an id outside `rawOutput.metadata`, a subagent's own `subagent` call, a replay, and an id
  naming the session itself list none.
- `test_v2_a_subagent_already_listed_keeps_its_title_and_parent`.
- `test_v2_a_question_naming_no_call_is_placed_by_its_title[9]`: one listed subagent fits
  (also beside another, and a title holding ": "); none listed, two with the same title, two
  titles that both fit, no ": ", another case, and a title that is only a prefix all go to
  the main agent.
- `test_v2_a_question_with_its_call_is_placed_by_the_call`: a `toolCallId` still decides.
- `test_v2_a_question_placed_by_its_title_is_judged_as_the_main_agents[4]`: with
  `question_tool` set, a guard for subagents only leaves the question open and one for the
  main agent only refuses it, whether it is shown under the subagent or the main agent.
- `test_any_other_version_keeps_the_tested_ways[1.19.5, None, "two", 2, "3.0.0"]`: no
  version fields, no `turn-end`, no subagent listed from the call, an open child call stays
  `pending`, a titled question stays the main agent's, work 600 ms after a close is no late
  piece and work 2.5 s after is one late piece; no turn opens.

How 1.19.5 was shown not to change: that last test, the shipped-profile test, and the
existing 144 tests of the file, which run on the fake agent's default version 1.0 under
OpenCode's profile and pass unchanged. No existing test was touched. A mutation check
(each of the four new hook lines replaced by `pass` in turn) made 20, 7, 4 and 1 of the new
tests fail, so each line is covered.

## Suites run (Linux, as an ordinary user, umask 022, Python 3.12)

- `tests/test_acp_opencode.py` whole: 208 passed, 13.7 s.
- New tests, `-n 2`, five times: 64 passed each run (6.50 s, 6.69 s, 7.29 s, 7.04 s, 7.01 s).
- Whole `packages/turns` suite, `-n 4`, in three runs of a third of the files each:
  1568 passed, 4 skipped (116 s); 1609 passed, 6 skipped (56 s); 2154 passed, 7 skipped
  (94 s). Total 5331 passed, 17 skipped, 0 failed. The skips are harness programs not on
  PATH (Claude Code, Codex, OpenCode), Windows- or macOS-only cases, and zsh/pwsh not
  installed. The browser tests started (with `PLAYWRIGHT_BROWSERS_PATH` pointing to a folder
  of symlinks named for the pinned build) and passed.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads all pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev only: deptry's known
  `_wmi` finding in `packages/moxi-dev/tests/test_kit.py`. turns' lint passes. A first try
  failed with "could not run uv" because `uv` was not on the test user's PATH; fixed by
  adding it.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f .`,
run after both commits: exit 0, no lines of output beyond uv's own build lines. Run again
after this section was added (the report commit amended): exit 0. My own read of
`git diff 28bfe4fa1e45..HEAD` found no home path, machine or user name, token or key, and
neither commit message has a session line.

## Failures and their causes

- One of my own new tests failed once while being written (a held prompt that answered
  with nothing reads `Lost`); the test now has the agent say something first.
- No other failure.

## Readings a to g, as built

- a. (minor) The rule is `Profile.agent_fields`, set on OpenCode's profile alone and applied
  once by `_take_agent_fields`. Points 6, 7 and 8 need something the host reads, so the rule
  also sets two more new fields, `child_started` and `children_told_in_prompt`, placed with
  it after `retry_of`. Forecloses nothing; a later change can key guards on them or not.
- b. (minor) 2.x is `2` followed by one or more `.number` parts, an optional `-pre-release`
  and `+build`: "2.4.5", "2.0.0-beta.1", "2.4" yes; "2", "v2.4.5", "20.1.0", "3.0.0", a
  non-string or a missing version no.
- c. (minor) Points 6, 7 and 8 go by the same version, through those two fields.
- d. (minor) As read: `running` while a turn is open, `unknown` otherwise, `metadata.status`
  not read, an existing title and parent kept, none from a replay, a failed call or one with
  no id there. Also none from a subagent's own `subagent` call (the design names the main
  agent's call only) and none naming the session itself.
- e. (minor) Open subagent calls are settled at every response outcome and at Release; the
  main agent's calls are left. Settled calls are dropped from the open-call map, so a second
  settle doesn't rewrite them.
- f. (minor) Compared whole and with its case against the text before each ": "; two fits,
  even by two titles, give the main agent. Only subagent entries, and only a question under
  the session's own id, are placed.
- g. (minor) Accepted and said in the README in half a sentence.

## What in the design did not fit the code

- "An update inside the grace belongs to the turn that closed": the host keeps no id of a
  closed turn, and a piece inside the grace was already shown with no turn id on every
  profile. I left that as it is (no new turn, no late piece, not in any answer) rather than
  add a closed-turn id, which would change other profiles and versions. The test checks
  that such a piece opens nothing and has no turn of its own. (minor)
- "An only-if-idle delivery waits until Release and then goes in": the endpoint refuses an
  only-if-idle delivery `busy-turn` while any turn is open; it does not queue it. That is
  the endpoint's existing contract, outside this change. The test pins the refusal while
  the turn is open, a plain delivery that waits and runs after Release, and an only-if-idle
  one that goes in after Release. (minor)
- The contract's footnote says a `profile` capability is offered "only when its pinned agent
  and launch path provide it"; `turn-end` is now offered by the running OpenCode's version,
  not the pinned one. Left as it is, since the design named only two parts of the contract;
  the lead may want to word it. (minor)

## Owed by the lead

- Windows and macOS runs of the changed test files: `packages/turns/tests/test_acp_opencode.py`
  and `packages/turns/tests/fake_acp_agent.py` (nothing in the new tests depends on Linux).
- The measurement of the 500 ms grace against a real provider, and any run of a real
  OpenCode 1.19.5 or 2.x.

## Deploy steps

None: no config, setting or store migration.

## Before the local checks

- The new `Profile` fields sit together directly after `retry_of`; the Antigravity and Grok
  builds also add `Profile` fields, so a merge there is adjacent lines at most.
- `host.py` changes are one-line calls plus methods after `_question_child` and after
  `_settle_marks`; `_start` has one added line right after `agent_info` is read.

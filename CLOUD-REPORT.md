effort: high

# Cloud report: sessions names the subagent in the live chat and waiting list

Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f` (found locally after fetching the
`ci/` branches). Branch: `claude/cloud-acp-b35-sessions-subagent`.

The session's own preference asked for a "Moxi startup tool" (identifier `claude-app`);
no such tool exists in this session, so nothing was called.

## What the start commit already had

`Interaction.agent_id` was already parsed (`parseInteraction`), but nothing drew it.
`ChatItem` had no `agent_id` or `event`, `LiveSession` had no agents, and there was no
name function. Everything below is new.

## What was built, file by file

- `packages/sessions/web/src/acp-model.ts`: `ChatItem` gains `agent_id` and `event`, read in
  `parseChatItem`. New type `AgentTitle` (`{id, title}`); `LiveSession` gains `agents:
  AgentTitle[]`, read by a new `parseAgentTitles` from the row's `agents.entries` (an
  entry's title is its `description` when that is a string). A null, absent or malformed
  list gives `[]`, and an entry without a string id is skipped. The row is still kept
  either way. New `agentName(agents, agentId)` returns the title, or the id when the title
  is missing, empty or only white space. It returns null for the main agent. New
  `requestAgentName(sessions, interaction)` does the waiting-list lookup (reading c).
- `packages/sessions/web/src/acp.ts`: a `byAgent(name)` part draws `<span class="agent">
  · name</span>` as text, or `nothing` for the main agent.
  - `SessionsChat.#item` takes the agents of the chat's own session and adds the part
    to the label of a message, a plan, a tool call or Moxi line (the general branch),
    and to a thought's `<summary>`.
  - For an interaction item the agent is read from `item.interaction.agent_id`.
    `interaction()` takes `agent` and adds it to the `<h3>` and to the article's
    `aria-label` (`<title> · <name>`).
  - `SessionsWaiting.render` adds the part after the session's link or plain id, using
    `requestAgentName`. The request inside the waiting row is drawn without it.
  - CSS: `.agent { overflow-wrap: anywhere; }`, plus a dim, normal-weight `.agent`
    inside a request's `h3`.
- `packages/sessions/web/test/acp.test.mjs`: the existing live-row test now includes
  `agents: []`. 4 new tests (below).
- `packages/sessions/tests/test_browser_acp.py`: one block of new helpers and tests, added
  at the end. The file's existing lines are unchanged.
- `packages/sessions/src/moxi_sessions/web/page.js`, `build-stamp.txt`: rebuilt. The other
  generated files did not change.
- `packages/sessions/README.md`: four lines added to "**Live chat and requests.**".
  `packages/sessions/CHANGELOG.md`: one bullet, first under `## Unreleased`.

No other file and no other package changed. No interface number was needed (reading h).
A build of the untouched start commit changed no file.

## What each place shows

| Place | With a title | With no title |
|---|---|---|
| Chat message label | `agent · Check the links` | `agent · agent-7` |
| Thought summary | `thought · Check the links` | `thought · agent-7` |
| Plan label | `Plan · Check the links` | `Plan · agent-7` |
| Tool call label | `Shell · Check the links` | `Shell · agent-7` |
| Moxi retry line | `moxi · Check the links` | `moxi · agent-7` |
| Request in chat: heading and accessible name | `Shell · Check the links` | `Shell · agent-7` |
| "Waiting on you" row | `<session id link> · Check the links` | `<session id link> · agent-7` |

In the waiting row, the request below the line keeps its own title alone (`Shell`). On
the phone, `description` arrives null, so every place shows the id.

## Readings a to h

- **a (minor): the look.** Taken as written. Each label is followed by ` · <name>` in a
  span inside the label's own element, so it takes the label's dim style. A thought
  carries it in its `<summary>`, so it shows while the thought is closed. The shell's
  frame already sets `overflow-wrap: anywhere`, and the chat inherits it, so long names
  wrapped even before. The `.agent` rule keeps that true where the element is placed
  without the frame. The browser test cannot tell the two apart (it passed with the
  rule taken out).
- **b (minor): request in chat.** The name goes in the heading's own line, as a dim span
  in the `h3`. The `aria-label` is `<title> · <name>`, so two requests with the same
  title can be told apart. The request inside a waiting row is not given the name.
  Existing tests that find a request with `get_by_label("Shell")` still match, because
  the match is by substring.
- **c (minor): lookup.** In the chat, the lookup uses the agents of the chat's own
  session row. In the waiting list it is the row whose `session_id` matches the request;
  failing that, the one row whose agents hold the id; with none or several, the id. The
  link is unchanged: an unmatched session id is still plain text.
- **d (minor): later or changed lists.** The name is worked out on every render from the
  newest live rows, and the page keeps no names of its own. Both elements already
  re-render on every `sessions` topic value. A test shows the id first, then the title,
  then a changed title, then the id again after a clear.
- **e (minor): by id alone.** The lookup ignores `kind`.
- **f (minor): `event`.** It is parsed and kept on `ChatItem`. Nothing new is drawn from
  it.
- **g (minor): phone confirm sentence.** `Answer <title>.` is unchanged.
- **h (minor): interface number.** None was needed. Only the page changes, and turns
  already sends every field.

None of these forecloses anything later.

## Can an answer reach a subagent's own session through turns?

Not when the request carries the subagent's own session id. This comes from the code;
nothing in turns was changed.

1. The page posts `session: <request's session_id>`.
2. turns' `_take_answer` (`pagehandlers.py`) calls `_session(body["session"])`, which
   calls `client.find(session_id=...)`.
3. `find` matches only an endpoint whose current `session_id`, or one of its ledger's
   `earlier` ids, is that id.
4. `_session` also requires `found.session_id == session_id` exactly.
5. A subagent's own session id is neither an endpoint id nor an `earlier` id. The host
   keeps such ids only in its private `_own_session_ids`.
6. So the answer is refused with "that session is no longer live". At the desk the page
   shows "The request was no longer open."

An answer to a subagent request whose `session_id` is the main session's (the common
case, and the one the tests use) is posted with the same body as before and reaches the
host.

## Tests added

Node (`web/test/acp.test.mjs`, run with the workspace's Node tests):
- `chat items keep the subagent's id and Moxi's event, both null for the main agent`
- `live rows read each agent's id and title, and a bad list or entry leaves the row
  readable`: a titled entry, a null title, a non-string id, a non-object, a null entry,
  a non-string description, and a null, absent, text or non-list `entries` list.
- `a subagent shows by its title, else by its id; the main agent shows by nothing`:
  title, null, empty, white space only, unknown id, empty list, and null agent.
- `a waiting request's subagent is named from its own session's row, else from the one
  row that holds it`: a matched row, an unknown id, an unmatched session id held by one
  row, held by two rows, held by none, a null session id, and the main agent.
- Changed: `live rows keep only sessions with an id, facts and capabilities` now expects
  `agents: []`.

Browser (`tests/test_browser_acp.py`). All use the file's made-up page data:
- `test_a_subagent_s_items_show_its_title_or_its_id[title|no-title|not-listed]`: on the
  desk, a subagent's message, thought, plan, tool call and retry line, each with the
  title. Then the same with the id, where the list has the agent with no title and where
  it lacks the agent.
- `test_a_subagent_s_request_shows_its_name_in_the_chat_and_beside_the_link[title|no-title]`:
  the in-chat request's heading and accessible name carry the name, and the waiting row
  shows `<link> · <name>`. The waiting request's own `aria-label` and heading stay
  `Shell`. Pressing Allow once posts `{"session": ..., "interaction": "permission-1",
  "option": "once"}`, the same body as before.
- `test_a_request_from_a_subagent_s_own_session_is_named_from_the_row_that_holds_it`: an
  unmatched session id shows as plain text with the title from the row that holds it,
  and no link.
- `test_a_list_of_agents_that_arrives_later_turns_the_id_into_the_title`: the id first,
  then the title from a later `sessions` topic value, then a changed title, then the id
  after a clear.
- `test_the_phone_shows_a_subagent_by_its_id`: at 390 px, using the file's gateway
  stand-in. The agents come only through the topic, with `description` null. The id shows
  in the chat label, in the request's accessible name and in the waiting row (with its
  link), and the title appears nowhere.
- `test_the_main_agent_s_items_are_drawn_the_same_beside_a_subagent`: the main agent's
  message, thought, plan, tool call, delivery and request, plus their waiting row. Their
  markup (lit's comment markers removed) and text are equal with and without a
  subagent's items in the same chat, and none carries the name.
- `test_a_title_is_shown_as_text_and_a_long_one_wraps_at_390_px`: a title of
  `<b>bold</b> links` shows as literal text with no `<b>` element. A 200-character title
  (in a chat label, a request heading and a waiting row) widens neither the document,
  the chat list, any chat item nor any waiting row.

To send the topic the file's `_DROP_TURNS` drops, a new init script `_SEND_SESSIONS`
wraps the already-wrapped `fetch`. It adds `turns.sessions` events to the push stream:
the newest value at the start of each stream that asks for the topic, and any value the
test passes to `window.sendTurnsSessions`. No test waits on time; the answer post is
awaited with `page.expect_request`.

**Each new browser test fails with the name taken out.** With `byAgent` returning
`nothing` and the `aria-label` left as the bare title, rebuilt: 10 failed, 13 passed (the
13 existing tests).

**Pixels, checked once by hand, not as a test.** A `git worktree` of the start commit
was made in a temporary folder inside this session's scratch directory. Its built
`page.js` and `build-stamp.txt` were swapped in for one run, then the tip's were
restored, and the worktree was removed by its full name. The data was the same in both
runs: main items plus a subagent's message and request. The element screenshots at
deviceScaleFactor 1 were byte-for-byte equal between the start commit and the tip for:
- the main agent's message, thought, plan, tool call and delivery `li`s;
- the main request's `article` in the chat;
- the main request's waiting-list `li`.

## Suites run (this sandbox, Linux, Node 22.24.0, Python 3.12, as an ordinary user, umask 022)

- `npm ci`, `npm run build`, `npm run check`: pass (`13 package(s), types and built files
  match`).
- Node: `npm test --workspaces --if-present`: 13 workspaces, 3033 tests, 3033 pass, 0
  fail. sessions alone: 363 pass, about 1 s.
- `packages/sessions`: `pytest -q -n 4`: 2445 passed, 10 skipped, 0 failed (31 s wall).
- `packages/sessions`: `pytest -q -n 4 -m browser`: 396 passed, 24 skipped, 0 failed
  (481 s wall). The skips are the suite's own (modules not installed and similar).
- `tests/test_browser_acp.py -m browser -n 2`: 23 passed (13 existing, 10 new).
- The 10 new browser tests, five times under `-n 2`: 10 passed each time, in 18.26 s,
  22.83 s, 19.16 s, 23.79 s and 22.85 s (wall 20, 23, 20, 24 and 23 s).
- `uv run --locked moxi-dev check --static`: exit 0. tags, refs, names, ruff, renames,
  release, pronouns, machine, times and reads all pass.
- `uv run --locked moxi-dev check --only lint`: exit 1. The only failure is moxi-dev's
  known deptry `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py:868`, which is not
  this change. sessions' lint passes (import contracts kept; deptry finds nothing).

Browser setup: the pinned Playwright 1.64.1 wants Chromium build 1248, and build 1243 is
installed. A folder of symlinks named for 1248, pointing at the installed 1243 folders,
was given as `PLAYWRIGHT_BROWSERS_PATH`.

## Failures and causes

None in this change. Lint's `_wmi` finding is the sandbox's known one.

## Owed by the lead

- `packages/sessions/web/test/acp.test.mjs` runs on Windows and macOS too. Those runs
  were not made here.
- `tests/test_browser_acp.py` runs on Linux alone (its own skip), so it owes nothing on
  the other systems.
- The live step: a real subagent's request and chat items seen on the page with a real
  harness, at the desk and on the phone.

## Deploy steps

None: no config, settings, store migration or interface number. Only the page changes.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f .`
was run after both commits. Its exit code and output are in the final message, since this
file is committed before the scan runs. My own read of `git diff 28bfe4fa..HEAD` found no
home path (only the example `/home/you` the test file already uses), no machine or user
name, and no token or key.

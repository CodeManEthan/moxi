# B3 build: OpenCode 2's store in sessions and cache

Stage B3 of the OpenCode 2 host design, built in a cloud session on branch `claude/cloud-build-oc2-b3` from `5af33e29653011a000057d782982955f69b9da8b` (the ci/ ref named in the prompt was gone; the commit was fetched by its hash). Both slices are built, tested and pushed.

- S1 sessions: `d4d9e0dc20a9fd2465f61ea3a276616453cdaa5a`
- S2 cache: `4fa2415248049ab9883b077c1d81af72cc24f4c8`

**Read first:** the free model `opencode/big-pickle` could not be reached from this sandbox (`provider.transport: ERR_PROXY_TUNNEL: Proxy refused to open a tunnel: 403 Forbidden`). The install and the server worked. The turns were run on OpenCode 2.7.0 itself against a local stand-in model server, so every row described below is one 2.7.0 wrote. What that leaves open is listed under the reading.

## The reading of a real OpenCode 2.7.0 store

Read first, in this sandbox only, before any code: `npm install -g @opencode/cli@2.7.0` (npm prefix, HOME, the XDG folders and MOXI_HOME in a scratch folder; no sign-in) installed `opencode v2.7.0`. `opencode debug paths` named the database `<data>/opencode/opencode.db`. `opencode serve --hostname 127.0.0.1 --port <port>` ran with a made-up password in `OPENCODE_SERVER_PASSWORD`; its log said `database schema bootstrap ... migrations=81`. Sessions were made over the API (`POST /api/session`, `POST /api/session/{id}/prompt` with `delivery: queue`, `/fork`, `/compact`, `/synthetic`, `/interrupt`).

**The free model could not be reached here.** A turn on `opencode/big-pickle` retried and failed with `provider.transport: ERR_PROXY_TUNNEL: Proxy refused to open a tunnel: 403 Forbidden` (the sandbox's network refuses opencode.ai and models.opencode.ai). So the turns were run against a local stand-in OpenAI-compatible chat server, given to OpenCode as a provider (`@ai-sdk/openai-compatible`, `baseURL` on 127.0.0.1) in `OPENCODE_CONFIG_CONTENT`: OpenCode 2.7.0 itself wrote every row below; only the model's answers were made up. It ran a turn with a thought and a tool call (`bash`, which 2.7.0 repaired to its `shell` tool), a turn that started a subagent (`subagent` tool, a child session), a fork and a turn in it, a manual compaction (it **failed**: "Compaction summary did not match the required template", since the stand-in's summary was not OpenCode's template), a synthetic item left in the inbox, and the interrupted big-pickle turn. Then the server and the stand-in were stopped by their own pids, no `opencode` process was left (looked for by command line), and a copy of `opencode.db` was read read-only. `opencode debug config` and a plain `opencode models` were never run.

What stays open from this reading: **a completed compaction's row was not seen** (its shape is taken from the running server's own `/openapi.json`, `Session.Message.Compaction.Completed`: `type, id, metadata, time, status: completed, reason: auto|manual, model, credentialID, native, summary, cost, tokens`); nor were rows of the types `system`, `skill`, `shell`, `agent-switched`, `model-switched` and `location-switched` (their shapes are from the same `/openapi.json`; the reader passes them over as `other`); nor a real provider's token figures (the stand-in's were 120 prompt tokens of which 20 cached and 7 completion tokens of which 2 reasoning; OpenCode stored `input 100, cache.read 20, output 5, reasoning 2`, so `input` is without the cache read and `output` without reasoning, as on 1.x).

### The four tables, as 2.7.0 created them

```sql
CREATE TABLE `session_v2` (
  `id` text PRIMARY KEY, `project_id` text NOT NULL, `workspace_id` text, `parent_id` text,
  `fork_session_id` text, `fork_boundary` text, `slug` text NOT NULL, `directory` text NOT NULL,
  `path` text, `title` text, `version` text NOT NULL, `share_url` text,
  `summary_additions` integer, `summary_deletions` integer, `summary_files` integer,
  `summary_diffs` text, `metadata` text, `cost` real DEFAULT 0 NOT NULL,
  `tokens_input` integer DEFAULT 0 NOT NULL, `tokens_output` integer DEFAULT 0 NOT NULL,
  `tokens_reasoning` integer DEFAULT 0 NOT NULL, `tokens_cache_read` integer DEFAULT 0 NOT NULL,
  `tokens_cache_write` integer DEFAULT 0 NOT NULL, `revert` text, `permission` text,
  `agent` text, `model` text, `time_created` integer NOT NULL, `time_updated` integer NOT NULL,
  `time_busy` integer, `time_idle` integer, `time_viewed` integer, `idle_outcome` text,
  `time_compacting` integer, `time_archived` integer, `time_suspended` integer,
  `resume_attempts` integer DEFAULT 0 NOT NULL, `doorbell` integer DEFAULT false NOT NULL,
  CONSTRAINT `fk_session_v2_project_id_project_id_fk` FOREIGN KEY (`project_id`) REFERENCES `project`(`id`) ON DELETE CASCADE);
-- indexes: session_v2_project_idx (project_id), session_v2_workspace_idx (workspace_id),
-- session_v2_parent_time_updated_idx (parent_id, time_updated),
-- session_v2_time_suspended_idx (time_suspended) WHERE time_suspended is not null,
-- session_v2_doorbell_idx (id) WHERE doorbell = 1
CREATE TABLE `session_message` (
  `id` text PRIMARY KEY, `session_id` text NOT NULL, `type` text NOT NULL, `seq` integer NOT NULL,
  `time_created` integer NOT NULL, `time_updated` integer NOT NULL, `data` text NOT NULL,
  CONSTRAINT `fk_session_message_session_id_session_v2_id_fk` FOREIGN KEY (`session_id`) REFERENCES `session_v2`(`id`) ON DELETE CASCADE);
-- indexes: UNIQUE session_message_session_seq_idx (session_id, seq),
-- session_message_session_type_seq_idx (session_id, type, seq),
-- session_message_session_time_created_id_idx (session_id, time_created, id),
-- session_message_time_created_idx (time_created)
CREATE TABLE `session_part` (
  `message_id` text NOT NULL, `session_id` text NOT NULL, `ordinal` integer NOT NULL,
  `type` text NOT NULL, `call_id` text, `time_created` integer NOT NULL,
  `time_updated` integer NOT NULL, `data` text NOT NULL,
  CONSTRAINT `session_part_pk` PRIMARY KEY(`message_id`, `ordinal`),
  CONSTRAINT `fk_session_part_message_id_session_message_id_fk` FOREIGN KEY (`message_id`) REFERENCES `session_message`(`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_session_part_session_id_session_v2_id_fk` FOREIGN KEY (`session_id`) REFERENCES `session_v2`(`id`) ON DELETE CASCADE);
-- index: session_part_session_message_idx (session_id, message_id, ordinal)
CREATE TABLE `session_inbox` (
  `id` text PRIMARY KEY, `session_id` text NOT NULL, `type` text NOT NULL, `payload` text NOT NULL,
  `delivery` text NOT NULL, `wake_on_restart` integer DEFAULT false NOT NULL,
  `enqueued_seq` integer NOT NULL, `time_created` integer NOT NULL,
  CONSTRAINT `fk_session_inbox_session_id_session_v2_id_fk` FOREIGN KEY (`session_id`) REFERENCES `session_v2`(`id`) ON DELETE CASCADE);
-- indexes: session_inbox_session_delivery_seq_idx (session_id, delivery, enqueued_seq),
-- UNIQUE session_inbox_session_enqueued_seq_idx (session_id, enqueued_seq)
```

The fresh store had no `session`, `message` or `part` table. Its other tables (none read): account, account_state, artifact, automation, blob, blob_ref, blob_ref_v2, blob_v2, codemode_repl_*, control_account, credential, env_secret, event, event_sequence, instruction_*, job, kv, machine, migration, permission, project, project_directory, session_asset, space, tool_blob, tool_state, workspace, worktree.

### The rows, with made-up values

`session_v2` (a top-level session; a subagent's has `parent_id` and `agent: "general"`; a fork has `parent_id` null, `fork_session_id` the source and `fork_boundary` `{"type":"through","messageID":"msg_..."}`, and its title ` (fork #1)` added):

```
id ses_d39...  project_id e52...  workspace_id null  parent_id null  fork_session_id null
fork_boundary null  slug "glowing-cactus"  directory "/work/project"  path ""  title "probe two"
version "2.7.0"  share_url null  summary_* null  metadata null  cost 0.0  tokens_input 900
tokens_output 45  tokens_reasoning 18  tokens_cache_read 180  tokens_cache_write 0  revert null
permission null  agent null  model '{"id":"fake-1","providerID":"local"}'
time_created 1798629382503  time_updated 1798629455771  time_busy 1798629445754
time_idle 1798629445782  time_viewed null  idle_outcome "succeeded"  time_compacting null
time_archived null  time_suspended null  resume_attempts 0  doorbell 0
```

The session totals are the sums over its assistant **and compaction** rows' `tokens` and `cost`.

`session_message`, one row per message of any type; `seq` grows per session, by gaps (4, 5, 15, 21, 24, ...); `data` holds no `type` (that is the column):

```
type user       data {"time":{"created":T},"text":"Please use a TOOL now."}
type assistant  data {"time":{"created":T,"firstToken":T,"streamed":T,"completed":T},"agent":"build",
                      "model":{"id":"fake-1","providerID":"local","variant":"default"},"content":[],
                      "finish":"tool-calls","rawFinish":"tool_calls","cost":0,
                      "tokens":{"input":100,"output":5,"reasoning":2,"cache":{"read":20,"write":0}}}
type assistant  (interrupted) {"time":{"created":T,"completed":T},"agent":"build","model":{...},"content":[],
                      "finish":"error","error":{"type":"aborted","message":"Step interrupted"}}
type idle       data {"time":{"created":T},"outcome":"succeeded"}          (or "interrupted", "failed")
type synthetic  data {"metadata":{"source":"subagent","childID":"ses_...","agent":"General","state":"completed"},
                      "time":{"created":T},"text":"<background-result kind=\"subagent\" ...>...</background-result>",
                      "description":"probe child"}
type synthetic  id "msg_fork_notice_<session id>"  data {"time":{"created":T},"text":"<fork-notice>..."}
type compaction data {"time":{"created":T},"status":"failed","reason":"manual",
                      "error":{"type":"compaction.failed","message":"..."},"cost":0,"tokens":{...}}
```

Each assistant row is one model step: a turn with a tool call is two assistant rows. A fork copies the source's rows with ids `msg_<new>_<seq>` and the source's times and seqs, then adds its notice. The first subagent user row reads "You are a subagent spawned by another session.\n<prompt>".

`session_part`, rows of assistant messages only, keyed `(message_id, ordinal)` from 0; `call_id` set for a tool:

```
type text       data {"type":"text","text":"pong"}
type reasoning  data {"type":"reasoning","text":"thinking a bit","native":{"reasoningField":"reasoning_content"},
                      "time":{"created":T,"completed":T}}
type tool       call_id "call_bash1"
                data {"type":"tool","id":"call_bash1","name":"bash","executed":false,
                      "state":{"status":"completed","input":{"command":"echo hi","description":"say hi"},
                               "content":[{"type":"text","text":"hi\n"}],"metadata":{"status":"completed","truncated":false,"exit":0}},
                      "time":{"created":T,"ran":T,"completed":T}}
type tool       (error) "state":{"status":"error","input":{...},"error":{"type":"tool.execution","message":"Invalid arguments ..."}}
type tool       (subagent) "name":"subagent", "state":{"status":"completed","input":{"agent":"general","prompt":"...","description":"..."},
                      "content":[{"type":"text","text":"The subagent is working in the background (sessionID: ses_...)..."}],
                      "metadata":{"sessionID":"ses_...","status":"running","truncated":false}}
```

`session_inbox` (not read by the reader): `id msg_..., session_id, type "synthetic", payload '{"text":"start text for later"}', delivery "steer", wake_on_restart 0, enqueued_seq 76, time_created T`.

All times are epoch milliseconds. The message and part types `/openapi.json` names: messages `user, synthetic, system, skill, shell, assistant, compaction, idle, agent-switched, model-switched, location-switched`; assistant content `text, reasoning, tool`; tool states `streaming, running, completed, error`.

## S1: sessions reads OpenCode 2's store

Commit `d4d9e0dc20a9fd2465f61ea3a276616453cdaa5a`.

**What it built.**
- `moxi_sessions/opencode.py`:
  - `STORES`, `STORE_1`, `STORE_2`, `TABLES` (now the six tables of both stores, all the authorizer allows), `COLUMNS` for `session_v2`, `session_message` and `session_part`, `KNOWN_MESSAGE_TYPES_2` and `KNOWN_PART_TYPES_2`. `CHECKED_VERSIONS` is `("1.18.34", "2.7.0")`.
  - `Snapshot.stores()` finds the stores by their session tables, `session_v2` first. `require_stores()` checks every column of each store found. `store_of(id)` looks in the 2.x store first.
  - `session`, `sessions` (both stores, each id once, the 2.x row winning, oldest change first), `children` (2.x: `parent_id`, the call id from the `subagent` tool part's `state.metadata.sessionID`), `records`, `records_back`, `last_request` and the new `groups` read the store that holds the session.
  - `message_records_2` maps the 2.x rows (see the module docstring). `since` reads each store with its own marks: `Cursor.second` is a `Mark`, and a cursor written before has none and reads the 2.x store whole once.
- `read.py`: the backward read and the window go through `Snapshot.groups`, and the forward read through `require_messages`, instead of naming the 1.x tables.
- `doctor.py`: the OpenCode row checks with `require_stores()`, so a 2.x-only database reads `ok`.
- `testing/opencode.py`: `OpenCode2Db` (with `OpenCode2Session`, `OpenCode2Message`, `OpenCode2Assistant`, `tokens_2`, `SCHEMA_2` and `VERSION_2`) writes 2.7.0's four tables column for column, alone or beside a 1.x database. `OpenCodeDb.write` got `_schema`/`_rows` hooks so that the 2.x builder shares its one write site (the contract's check 8). `testing/__init__.py` exports it.
- README (the roots list) and CHANGELOG.

**Tests.**
- New: `tests/test_opencode_2.py`, 25 tests: the builder against the real tables; a 2.x store found alone; neither store; a missing column named; a column more; only reads, and the file unchanged; a home with both stores; one id in both; find and `sources` across both; `moxi sessions list` and `find` through the CLI; the API read and header; the turn mapping (tokens, times, tool call and result); a step at work; a failed tool; synthetic; unknown types passed over; malformed; compaction failed, running and completed; totals; a subagent as a child; a fork as its own session; the forward cursor (new, changed, gone); the cursor round trip and an older cursor; `records_since`; the backward reads and the window.
- Changed: `tests/test_opencode.py`, where two tests now call `require_stores()` where they called `require(*TABLES)`.

**Runs (this sandbox, Linux, 4 cores, -n 2).**
- sessions whole suite, non-browser: 3306 passed, 13 skipped, 61 s.
- sessions browser tests in Chromium, in two parts: 306 passed, 2 skipped (522 s), then 171 passed, 22 skipped (332 s).
- `moxi-dev check --only` names, refs, pronouns, machine, times and starts on sessions all exit 0. ruff passes on every touched file.

**What the next slice must know.** cache's `tests/test_codex_clock.py::test_the_lists_are_pinned` pins `CHECKED_VERSIONS`. It fails at S1's commit alone and is mended in S2's commit. S1 was committed before the other packages' tests were run: say so if the tips are checked one by one.

## S2: cache reads an OpenCode 2 session's clock; STORES

Commit `4fa2415248049ab9883b077c1d81af72cc24f4c8`.

**What it built.**
- `moxi_cache/opencode.py`: `STORE_2 = "opencode-2"`.
  - `_Session.messages()` takes a request where it comes, and on a 2.x store passes over the rows sessions reads as `other` (idle, switches, a shell, unknown types). A malformed row still makes the read `unknown`.
  - `_qualifies` leaves out `message/compaction`.
  - On 2.x the last request is the newest qualifying assistant message's one request, stamped with that message's creation. The module docstring says so.
- `moxi_cache/api.py`: `STORES = (opencode.STORE_2,)`, in `__all__` in sorted place and in the module's own text. As with `TIMED_HEADLESS_HARNESSES`, no interface number marks it: a caller looks for the name, and an older cache lists none.
- `tests/test_codex_clock.py`: the pin is now `("1.18.34", "2.7.0")`.
- README and CHANGELOG.

**Tests.**
- New: `tests/test_opencode_2_clock.py`, 10 tests: `STORES` in the api and its text; warm and cold by the last step's creation; a step at work and a failed step; a compaction, a subagent and other rows not moving the clock; a malformed row reading unknown; a changed pair and a free pair; `fresh` for a launcher's new 2.x session; a home with both stores; no record; `last_requests` with children and a grandchild.
- With cache's source changes stashed, 7 of the 10 fail. With them, all pass.

**Runs (this sandbox).**
- cache whole suite: 1024 passed, 8 skipped. cache browser tests: 86 passed (233 s).
- The other packages' test files that read sessions' OpenCode reader or its test kit, one package per run:
  - connector `test_join_read_tools.py`: 6 passed
  - launcher `test_page_resume.py`: 70 passed
  - memory `test_ingest.py`, `test_old_sessions.py`, `test_row_writer.py`: 556 passed
  - rounds `test_settler.py`: 21 passed
  - usage `test_ceiling.py`, `test_index.py`, `test_loads_first.py`, `test_mark.py`, `test_page.py`, `test_skill_loads.py`, `test_stop.py`: 1067 passed
- cache's names, refs, pronouns, machine, times and starts checks exit 0, and ruff passes.
- `moxi-dev check --only lint packages/sessions packages/cache`: exit 0.
- `moxi-dev check --static` at `4fa2415248049ab9883b077c1d81af72cc24f4c8`: exit 0. Tags, refs, names, ruff, release, pronouns, machine, times, reads and starts pass. It counted "packages: none" against the local `main`.

**The done-when, on the real store read above** (a copy in a scratch home, HOME, MOXI_HOME, XDG and MOXI_ANCHOR_HOME in scratch):
- `moxi sessions list --harness opencode` lists the three top-level 2.7.0 sessions.
- `find` names the database.
- `moxi sessions read <id> --turns 1` shows the subagent's result and the reply, and for the child session its request line (`fake-1 · 120 in · 20 cache read · 0 cache write · 7 out · 2 reasoning`).
- `moxi_cache.api.read` gives each session its age (about 2,900 s), `no-cache` with code `no-row` ("no documented cache lifetime is known for local/fake-1"). The interrupted big-pickle session gives `no-cache`/`free`. None reads `unknown`. A paid model with a lifetime row was not tried live.

## Decisions the design left open

1. **Unknown 2.x row types are passed over in cache too.** Weight: medium. It forecloses nothing.
   - Unknown 2.x message and part types are `other` in sessions (recognised or not), as the note asks.
   - On a 1.x store an unknown role makes cache's clock `unknown`. On a 2.x store cache passes such rows over too, because a 2.x `unknown` means comms refuses every send once B4 is in.
   - A malformed row still reads `unknown`.
2. **A 2.x request is the assistant message itself.** Weight: minor.
   - `at` is the message row and `request_id` the message id.
   - `start_time` is `time.created` and `time` is `time.completed`.
   - `final` is true once the message is completed or has a `finish`.
   - Tokens are counted as on 1.x: input is input plus cache read plus cache write, and output is output plus reasoning. The real row showed the same split.
3. **A 2.x part's `at` id is `<message id>:<ordinal>`.** The table has no id column. Weight: minor.
4. **The turn id is the id of the newest `user` or `synthetic` message before the row, by `seq`.** 2.x writes no `parentID`. A synthetic item (a subagent's result, a fork's notice, start text) opens a turn. Weight: minor.
5. **User and synthetic messages.**
   - A user message has `model` UNKNOWN (2.x writes none) and `injected` UNKNOWN.
   - A synthetic message is `injected` true.
   - A compaction's message is an assistant message, `injected` true, with the summary as its text.
   - Weight: minor.
6. **A compaction gives the `compaction` marker only once its `status` is `completed`.** Its `trigger` is the row's `reason` (`auto`/`manual`). A failed or running one gives none. A compaction with tokens also gives a request, as a 1.x compaction's steps do. Weight: minor. A completed compaction's row was not seen live.
7. **A 2.x tool's output is the text items of `state.content` joined with nothing between them**, or the error's message. On the real row that includes OpenCode's own `<tool-repair>` note. Weight: minor.
8. **No skill loads are mapped on 2.x** (`kinds=("skill_load",)` yields none there). 2.x has a `skill` message type, which reads as `other`. Memory's intake of skill loads sees none from 2.x. Weight: minor. It forecloses nothing; it is a later build's.
9. **`CHECKED_VERSIONS` gains `2.7.0`**, so `fresh` is possible for a new 2.7.0 session. Any other 2.x reads `unknown` until it has a request. Weight: minor.
10. **One id in both stores lists once, as the 2.x row, and reads from the 2.x store.** Weight: minor.
11. **The cursor.**
    - `Cursor.second` keeps the 2.x marks.
    - A cursor written before has none and reads the 2.x store whole once; its 1.x marks stay valid.
    - A whole-database read gives the 1.x store's records first, then the 2.x store's.
    - A fork's copied message ids (`msg_<id>_<seq>`, `msg_fork_notice_...`) don't grow with time, so such rows are found by their time, not their id.
    - Weight: minor.
12. **Files beyond the note's list.**
    - sessions' `read.py` and `doctor.py` named the 1.x tables, and a 2.x session read through them failed ("no `message` table").
    - `testing/__init__.py` exports the new builder.
    - cache's `test_codex_clock.py` pins the versions.
    - No page file changed.
13. **cache's `STORE_2` is cache's own literal** (`"opencode-2"`), not sessions' constant of the same value: it is the name a host gives. Weight: minor.

No new restriction or lost capability was shipped. An OpenCode 1 store reads as before: the 1.x test suite is unchanged but for the two `require` calls.

**What 2.x sessions now reach by themselves** (by the code and the tests run; no page or index was looked at live):
- The Sessions page lists them through the same sources, with title, folder and times, and its reading pane reads them through `records` and `window`.
- usage's index reads their requests through `records_since`, one request per assistant message, with tokens and cost.
- memory's intake reads their messages through `records`, with no skill loads.
- `opencode export` uploads still write and read the 1.x tables only.
- Once B4 is in, comms finds `opencode-2` in `STORES` and asks cache. Once B2 reports the database and agent model, the hold works.

**Deploy steps for the lead:** none.

**Commit messages.** S1's message has no blank line after its subject, so `git log --oneline` shows the whole first paragraph. It is pushed, so it was not amended. The prompt asked for no trailers here, so neither commit has a Commit-Check trailer.

## The cloud session

**The notes copy.**
- Where: `/home/user/moxi-notes`, beside the checkout. 763M, 36,788 files. How long its clone took can't be told here.
- Read whole: `notes/designs/opencode-2-host/cloud-prompt-b3.md`, `brief-b3-build-1.md`, `base-b3-1.md` (which holds the whole of `design.md` v4 under "From design.md"; that copy was read in place of `design.md`), `note-b3.md`, `slices-b3.txt` and `lead-notes.md`.
- Read in part: `queue-oc2-b3-vb1.md` (lines 90 to 140, the checker's points).
- Searched with grep only: `brief-b4-build-1.md`, `note-b4.md`, `draft-notes.md`, `verify-v1.md`, `recheck-v3.md` and `round-note.md`.
- Not there: `b3-build.md` and any earlier stage's build report. None exists yet, and nothing was missed by going on.
- Not there: the module-shaping skill and the commit skill. CONTRIBUTING.md was read in their place.
- Without the module-shaping skill I added the public name `STORES` as the api's own text says `TIMED_HEADLESS_HARNESSES` was added: a name in `__all__` in sorted place, written in the module docstring, with no interface number.

**What this session could not do that a builder on the lead's computer does.**
- The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here.
- Runs on mini-2 (Windows) and mac-1 (macOS), and `moxi remote run`.
- The commit step (`moxi repo rules` and its Commit-Check trailer).
- The skills named.
- A turn on the free model `opencode/big-pickle`: the network refuses opencode.ai.
- Firefox and WebKit runs, a render set, and a look at a render test's picture.

**What was installed or worked around, with its cost.**
- uv's native-tls, the `checker` user, uv and the CA bundle copied, safe.directory: about 1 min.
- tini through apt: about 1 min, run in the background.
- OpenCode 2.7.0 through npm into a scratch prefix: 8 s.
- A local stand-in model server for the turns, in place of big-pickle: about 5 min.
- Chromium: Playwright asked for revision 1248, and the preinstalled 1243 was symlinked under `/home/checker/.cache/ms-playwright`: about 1 min.
- Runs past 10 min went to the background with logs under `/home/checker`.

**Times (UTC).** First command 11:13:38. The last push is the report commit, about 12:11. About 35 min of the wall time were test and check runs.

**Tokens** (this session's transcript, `/root/.claude/projects/-home-user/<session>.jsonl`, each assistant message id once, taken 12:09:16 UTC):
- input_tokens 243
- cache_read_input_tokens 27,293,863
- cache_creation_input_tokens 281,761
- output_tokens 104,067
- 129 requests

## Hand-in

state: done
left: none
owed: Windows run, on mini-2: `moxi remote run mini-2 -- uv run --locked python -m pytest packages/sessions/tests/test_opencode_2.py packages/sessions/tests/test_opencode.py packages/sessions/tests/test_read.py packages/sessions/tests/test_read_back.py packages/sessions/tests/test_doctor.py -n 2`, then `moxi remote run mini-2 -- uv run --locked python -m pytest packages/cache/tests/test_opencode_2_clock.py packages/cache/tests/test_opencode_clock.py packages/cache/tests/test_codex_clock.py -n 2`
owed: macOS run, on mac-1: the same two commands with `mac-1` in place of `mini-2`
owed: sessions' and cache's browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/sessions -m browser --browser firefox --browser webkit -n 2`, and the same for `packages/cache`
owed: the render set at the tip (no page changed in this build)
owed: `moxi rounds check moxi/opencode-2-host B3 --wait` at the tip, by the lead or the queue
owed: the live run on the lead's machines with a store OpenCode 2 wrote on a real model, a completed compaction among its rows

Changed test files for the Windows and macOS runs:
- sessions: `tests/test_opencode_2.py` (new) and `tests/test_opencode.py`
- cache: `tests/test_opencode_2_clock.py` (new) and `tests/test_codex_clock.py`

Both slices are in, at `d4d9e0dc20a9fd2465f61ea3a276616453cdaa5a` and `4fa2415248049ab9883b077c1d81af72cc24f4c8`, on `claude/cloud-build-oc2-b3`. The brief says the builder finishes, but this build hands in and does not run `moxi rounds finish`: the lead queues the finish.

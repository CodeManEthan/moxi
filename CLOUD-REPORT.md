# B2 build: the rest of the OpenCode 2 host (cloud session)

Round moxi/opencode-2-host, stage B2, role build. Built in a cloud sandbox on branch
`claude/cloud-build-oc2-b2`, from base 6cc5d7c64daa3c56f8bf202347b7e057e603a6bd (the brief's
branch `opencode-2-rest` doesn't exist here). This file stands in for `b2-build.md` in the
round folder. All six slices are built, in the brief's order, each committed and pushed
with its tests green, plus one repair commit after the whole turns suite ran.

| Slice | Commit | Subject |
|---|---|---|
| S1 | 8a2953227 | turns: OpenCode 2 reports its database and the default agent's model |
| S2 | 33840c517 | turns: clear and compact on OpenCode 2 |
| S3 | 564537a6d | turns: text at a clear or a compaction waits in OpenCode 2's inbox |
| S4 | e30d7eafa | turns: the after-tool hook on OpenCode 2 |
| S5 | f7b8c4fee | comms: OpenCode 2's model prices and cache evidence |
| S6 | 53f7c85e1 | turns, comms: document clear, compact and the cache facts on OpenCode 2 |
| fix of S2 | faeda028f | turns: the window's move is a replaced server's road |

Every run below was on this sandbox (Linux, 4 cores, as user `checker`, `-n 2`, one pytest
run at a time, each bounded by `timeout -s INT -k 30`). OpenCode was never installed or
started. Every test runs on the stand-in server (`fake_opencode_2`), the stub binary
(`fake_opencode`), or stores and outputs written by the tests.

Baseline at the base: `pytest packages/turns/tests -k opencode`: 961 passed, 6 skipped
(182 s).

## S1: what OpenCode 2 tells about itself (commit 8a2953227)

**Built.**
- `opencode_wire.py`: `database_of(text)` reads the database from `opencode debug paths`:
  the rest of its `db` line, or None. `default_agent_2(documents)` names the default
  agent: the `default_agent` of the last config document that sets one, else `build`.
  `agent_model_2(agents, documents)` returns `{"agent", "model": "provider/model" or None}`
  for that agent. The agent must be listed (`Agent.Info`, as `GET /api/agent` and
  `--standalone debug agents` list it), be `primary` or `all`, and not be hidden. Its
  model is the `Model.Ref` it names, or None when it names none. `Wire2` holds
  `paths_args`, `agents` (`/api/agent`) and `config` (`/api/config`).
- `opencode.py`: `_read_report_2` runs after every 2.x server start (where 1.x runs
  `_read_report`). It runs `debug paths` through the harness's reader, under the
  server's environment and in its folder. It asks the host's own server for
  `GET /api/agent` and `GET /api/config`. A read that fails leaves its fact None, with one
  log line (`the OpenCode 2.7.0 report read no cache source`), and never stops a start.
  The endpoint already reported `cache_source` and `agent_model` beside `cache_store`, so
  the `session` answer now carries all three on 2.x.
- Stand-in: the fake answers `GET /api/agent` (build with `opencode/big-pickle`, plan,
  general) and `GET /api/config`, with the agents and documents adjustable.
  `opencode_2_openapi.json` gets both routes and their schemas, cut from
  `openapi-2.7.0.json` with descriptions dropped. Existing lines are kept byte for byte,
  and the fake's answers are held to the cut as before.

**Tests** (`test_opencode_host_2.py`):
- `test_on_2_the_report_reads_debug_paths_and_the_servers_own_agents`
- `test_on_2_the_report_is_read_again_after_each_server_start`
- `test_on_2_the_last_config_document_that_names_one_names_the_default_agent`
- `test_on_2_an_agent_that_cant_be_named_leaves_the_agent_model_out` (4 cases)
- `test_on_2_an_agent_with_no_model_of_its_own_names_none`
- `test_on_2_a_database_that_cant_be_read_is_none_in_one_log_line_and_the_start_goes_on`
  (3 cases; mail then goes in)
- `test_on_2_agents_that_cant_be_read_leave_the_agent_model_out`
- `test_on_2_the_report_runs_no_command_that_starts_the_background_service`

In `test_opencode_wire.py`: `test_the_database_is_the_db_line_of_debug_paths`,
`test_the_default_agent_is_build_unless_the_last_document_naming_one_says_else` and
`test_the_default_agents_model_reads_from_the_agents_list`.

**Runs.** `test_opencode_host_2.py`, `test_opencode_wire.py` and
`test_opencode_2_shapes.py`: 181 passed. The new tests ran five times: 37 passed each
time, together with S2's. ruff and `moxi-dev check --only names packages/turns`: pass.

**For the next slice.** `harness2` without a `reader` runs `run_opencode` on `/x/opencode`,
which fails at once: the report then reads no database, which is the old behaviour.

## S2: clear and compact on 2.x (commit 33840c517, repaired in faeda028f)

**Built.**
- `Wire2` offers `Wire1.can` again: clear and compact. A description with no compact
  route takes `compact` out of `can`. `Wire2.compact(sid)` and `compact_body` (`{}`) are
  new.
- **Clear on 2.x** (`_clear`) works as on 1.x: the ledger re-check, the idle check, the
  `_created_noted` mark, then `POST /api/session`, read through `wire.session_of` (the
  2.x answer is `{"data": record}`). There is no `/tui/select-session`. The host follows
  the new session (`_follow_locked`), gives up and sweeps what it put in the old inbox
  (`_let_go`, as for `/new`), and then calls `window.move(new_id)`. `Ready(clear)` then
  settles the command `Ran(new_id)`.
- **The deliberate close.** `OpenCodeWindow.move(session_id)` records the session.
  `_replaced(url)` is now "server gone, or a move names another session", so the loop
  ends the window and opens it again on the harness's session, the road a replaced
  server takes. After the loop, an exit the host didn't cause is still read as the
  person's: the new `_server_gone(url)` and the health answer decide, not the pending
  move. A window the person closed before the loop's look therefore still ends the
  session.
- **Mail during a clear.** While the host's own create runs (`_created_noted` set), a
  2.x post answers "offline" and waits. `_end_create` wakes it, and the mail goes to the
  new session. On `/new` nothing changed: mail goes to the old session until the
  first prompt makes the new one (B1's road and test).
- **Compact on 2.x** (`_compact_2`) needs no model. It runs the ledger re-check and an
  idle check that also counts a post that is out, notes `(request id, session)` in
  `_compacting`, and posts `POST /api/session/ID/compact {}`. A 2xx waits for the event.
  `session.compaction.ended` raises `Ready(compact)`, which settles it in the core.
  `session.compaction.failed` settles it `Failed("OpenCode's compaction failed:
  <OpenCode's message>")`. No server, no answer, 404 `NotFoundError` and other answers
  each settle as on 1.x.
- Stand-in: `POST /api/session/:id/compact` puts a `compaction` item in the inbox. It
  runs as no step of its own and ends with `session.compaction.ended`, or `.failed` after
  `fail_compact`. It writes no message (the cut has no `Session.Message.Compaction`).

**Tests** (`test_opencode_host_2.py`; the B1 test that pinned "unsupported" was replaced):
- `test_clear_and_compact_are_offered_on_2`
- `test_a_server_with_no_compact_route_offers_no_compact`
- `test_clear_on_2_with_no_window_moves_to_a_new_session_and_mail_goes_there`
- `test_clear_on_2_with_a_window_creates_the_session_then_moves_the_window`
- `test_mail_handed_in_during_a_clear_goes_to_the_new_session_once`. It was red before
  the hold above: the mail went to the old session.
- `test_a_clear_on_2_meets_a_busy_session_and_refuses`
- `test_compact_on_2_posts_with_no_model_and_ends_with_ready`
- `test_a_failed_compaction_on_2_settles_failed_with_opencodes_words`
- `test_compact_on_2_meets_a_busy_session_and_refuses`
- `test_compact_on_2_the_server_turns_down_fails_with_its_answer`
- `test_mail_posted_during_a_compaction_on_2_is_delivered_after_it_once`
- On a pty with the stub window: `test_clear_on_2_closes_the_window_and_opens_it_on_the_new_session`
  (the host doesn't end, the second window names the new session) and
  `test_a_window_the_person_closes_as_the_clear_moves_it_still_ends_the_session` (the
  loop is held at a gate, so the person's close and the move meet at one look).
- `test_opencode_wire.py`: `test_on_opencode_2_the_harness_names_its_store_and_offers_clear_and_compact`
  replaces the B1 test that pinned no clear or compact.

**Runs.** The six OpenCode host files (`test_opencode_host_2`, `_wire`, `_2_shapes`,
`_host`, `_host_process`, `_server`): 373 passed. The clear, compact, window and report
tests ran five times: 37 passed each time.

**The repair (faeda028f).** The whole turns suite then failed one test:
`test_codex_window.py::test_opencode_stop_ends_the_window_before_restoring_the_terminal`.
It drives `OpenCodeWindow.run` with a stand-in object. S2's first loop used a new wake
event and a `_moving` check, which that object lacks. It is green at the base. The
repair handles the move inside `_replaced`, where the design puts it ("like a replaced
server"), and waits on `_stop` as before, so that test passes unedited. The gate test
now holds the loop by its `_stop`. Window tests of `test_opencode_host_2.py` and
`test_codex_window.py`, five times: 51 passed, 1 skipped each time. `test_codex_window`,
`test_opencode_host_2`, `_host` and `_host_process`: 368 passed, 1 skipped.

**For the next slice.** `_let_go` at a clear sweeps the old session. S3's text item there
is deleted by that sweep, because the follow drops the host's record of it.

## S3: text at a clear or a compaction as a synthetic item (commit 564537a6d)

**Built.**
- `Wire2.synthetic(sid)` and `synthetic_body(mid, text)`: `{id, text, delivery: "steer",
  resume: false}`.
- `_give_context` on 2.x adds the listeners' text to `_text_due` and calls
  `_place_text()`. That reads the active list. With the session idle and no turn, post
  or clear of the host's in progress, it posts one synthetic item under a marked id
  (`mint_marked_id`) and keeps it as `_Text(sid, mid, text)`. The id goes in
  `_own_mids`, so its delivery opens no turn. A text already waiting is taken out and
  goes in front of the new one, under the new id. A post with no answer counts as
  waiting ("don't know" is never "no"). One the server refused stays due. A busy session
  leaves the text due, and `_execution_ended` calls `_place_text()` after its sweep and
  posts. At a compaction the `Ready` comes inside the compaction's own execution, so its
  text is placed when that execution has ended.
- **The sweep** keeps the item only while `_text` names that id in that session and the
  session is the hosted one. Any other marked item is deleted as before, a killed
  host's included. Following another session drops the record, so the old session's
  sweep deletes it. So does the host stopping (`close`).
- **The host's own post comes first.** Before the first post of a delivery,
  `_submit_loop` calls `_take_texts()`. That takes the due text, deletes the waiting item
  (an unconfirmed delete is given up, so a sweep deletes it), and the delivery's text
  goes in front of the post's. A delivery that ends unposted puts the text back as due.
  The item's `delivered` or a `cancelled` the host didn't ask for clears the record.
- `_submit_text`'s loop moved into `_submit_loop` unchanged, apart from that one step.

**Tests** (`test_opencode_host_2.py`):
- `test_text_at_a_clear_waits_in_the_inbox_as_a_marked_synthetic_item_and_starts_nothing`
- `test_text_at_a_clear_goes_in_with_the_persons_next_prompt_and_opens_no_turn`
- `test_the_sweep_keeps_the_text_this_host_put_there`
- `test_a_delivery_that_comes_first_takes_the_text_out_and_puts_it_in_front`
- `test_a_second_clear_takes_the_first_ones_text_out_of_the_old_session`
- `test_a_marked_synthetic_item_another_host_left_is_deleted_at_the_start`
- `test_text_at_a_compaction_waits_for_its_execution_to_end_then_waits_in_the_inbox`
- `test_mail_posted_during_a_compaction_carries_its_text_in_front_once`
- `test_a_window_new_sessions_text_waits_for_the_persons_prompt_there`

**Runs.** The six OpenCode host files: 382 passed. The S3 and compaction tests ran five
times: 13 passed each time.

**For the next slice.** The stand-in emits no `session.inbox.enqueued` for a synthetic
post, as in B1. The host doesn't need it.

## S4: the after-tool hook and `tool_points()` on 2.x (commit e30d7eafa)

**Built.**
- Plugin (`moxi-turns-guards.js`): `setup` also registers
  `ctx.tool.hook('execute.after', …)`, under turns' host only (`MOXI_TURNS_OPENCODE_HOST`
  set). It sends the call through the ping with `--point after`, from the event's
  `tool`, `input`, `sessionID` and `id`, as `execute.before` does. The host's text goes
  into `event.result.content`: a list gets one `{type: "text", text}` item, a string gets
  the text after a blank line, a missing content becomes that one-item list, and any
  other shape takes nothing. `after()` now takes an `add` function, and OpenCode 1's
  `tool.execute.after` uses `addToOutput`, unchanged in effect. It is still one default
  export, `{id, server, setup}`.
- `OpenCodeHarness.tool_points()` reads the placed plugin on 2.x as on 1.x.
  `_tool_points_2` and the instance override are gone.

**Tests.** In `test_opencode_plugin.py`, under node (`/usr/local/bin/node`):
- `test_on_2_under_a_host_the_after_hook_adds_its_text_to_the_results_content` (list,
  string, missing and foreign shapes; argv `--point after`)
- `test_on_2_without_a_host_the_after_hook_adds_nothing_and_runs_no_ping`

The driver's 2.x context now captures the `execute.after` hook. In
`test_opencode_host_2.py`: `test_on_2_the_tool_points_are_the_placed_plugins_after_included`
(2 cases), and the B1 test that pinned `after: False` now checks the class's answer.

**Runs.** `test_opencode_plugin.py` and `test_opencode_host_2.py`: 258 passed, 2 skipped
(skips that need conditions this place lacks). `node --check` on the plugin: ok.

## S5: comms on 2.x: prices, the roster launch, the ACP adapter (commit f7b8c4fee)

**First step: where 2.x gives a model's price.** From `openapi-2.7.0.json`: `GET
/api/model` answers `{location, data: [Model.Info]}`, and `Model.Info.cost` is a list of
`Model.Cost` (`input`, `output`, `cache.read`, `cache.write`, as
`Money.USDPerMillionTokens`, with an optional `tier` by context size).
`GET /api/model/default` and `GET /api/provider` exist too. So 2.x gives prices only on a
running server. No command comms may run before a launch prints one:
- `--pure` and `--verbose` are gone;
- a plain `models` and `debug config` start the background service;
- `--standalone models` is allowed, but nothing in the notes copy shows that it prints a
  price.

The stand-in has no price either. **What only a live server can show:** whether
`/api/model` fills after the start (it was empty right after it), whether a free model
reads as `cost` entries of 0 or as no entry, and what `--standalone models` prints.

**Built.**
- `opencode_models.py`: the docstring says the above. `NO_PRICE_2` and
  `no_price_words(version)` are new.
- `opencode_wrapper.choose_model` reads `opencode --version` (`version_text`, allowed by
  step 7) before any listing. On 2.x it raises `Refused`, exit `ERROR`, before the bind:
  "`<identity>` was not launched: OpenCode 2.7.0 gives a model's price only on its
  running server, not before the launch, so comms can't tell which of the row's models
  is free, and it never takes a model whose price it doesn't know. Launch it by name with
  the model you choose (moxi comms opencode --name NAME --model provider/model), or
  install OpenCode 1 for the roster's free choice: npm install -g opencode-ai@1". No
  `models` command runs on 2.x. A row with no model list never reaches `choose_model`
  and launches. 1.x, and a version that can't be read, choose as before.
- `adapters/acp.py`: on 2.x, `opencode_evidence` now returns
  `(database, agent model, "opencode-2")` through `_opencode_2_evidence`:
  - `debug paths` gives the database (`moxi_turns.opencode.database_of`);
  - `--standalone debug agents` and `--standalone debug config` give the default agent's
    model (`moxi_turns.opencode.agent_model_2`);
  - a fact that can't be read is None, said in one log line;
  - a turns without those two readers asks nothing more (`getattr`), so an older turns
    beside this comms reads as B4 did.
- `moxi_turns.opencode` imports and lists `agent_model_2` and `database_of` in its
  `__all__`.

**Tests.** In `test_acp_comms.py`:
- `test_opencode_2_reads_both_facts_by_commands_that_start_no_background_service`
  (2 cases; it replaces B4's "asked its version only")
- `test_an_opencode_2_fact_that_cant_be_read_is_none_and_stops_nothing` (5 cases)
- `test_a_turns_that_cant_read_opencode_2s_facts_asks_nothing_more`
- `test_an_opencode_2_acp_session_whose_database_was_read_is_asked_of_a_cache_listing_it`
  (cache lists `opencode-2`: the daemon asks cache with the database; a cache without
  the name reads `no-clock`)
- B4's `test_an_opencode_2_agent_is_asked_nothing_though_its_command_says_1` and
  `test_opencode_itself_is_asked_its_version` now expect `debug paths` and
  `--standalone debug agents` after the version, and nothing else.

In `test_opencode_wrapper.py`:
`test_on_opencode_2_a_roster_launch_asking_for_a_free_model_is_refused_in_words` and
`test_on_opencode_1_or_an_unread_version_the_roster_still_chooses` (2 cases). In
`test_opencode_models.py`: `test_on_opencode_2_the_refusal_says_where_a_price_is_and_the_way_on`.
The comms side of "a cache with `opencode-2` in `STORES` and one without the name" was
already tested by B4 (`test_cache_clock.py`, `lists_store`, both with and without a
database). The ACP test above adds it end to end.

**Runs.** `test_acp_comms.py`, `test_opencode_models.py`, `test_opencode_wrapper.py` and
`test_cache_clock.py`: 357 passed. `test_opencode_host_2.py`, `test_opencode_wire.py`
and `test_acp_opencode.py` (turns, after the re-export): 514 passed. ruff and names on
both packages: pass.

## S6: docs (commit 53f7c85e1)

- turns' README, the "On 2.x" list: the line that said clear and compact are
  unsupported, `after: false`, and no `cache_source` or `agent_model` became four lines.
  They cover clear with the window moved, compact, the text item, the after hook and
  tool points, and the three facts in the `session` answer with the only commands run.
- comms' README: a roster row with a model list still needs OpenCode 1, with why and the
  way on. A row with no model list launches on either.
- Both changelogs get one new entry each under Unreleased. In the same Unreleased
  section, B1's line "Clear and compact are not offered on 2.x yet" (turns) and B4's "On
  OpenCode 2 it asks nothing more" (comms) are taken out, since this build ends them.
  The note says the B9 release adds a dated section, and these lines go under Unreleased
  when main comes in. Main was not merged here (see Hand-in).
- `test_release.py`, `test_keep_sorted.py` and `test_steer_word.py` (comms: 87 passed),
  and `test_keep_sorted.py`, `test_plain_shell.py` and `test_acp_at_names.py` (turns: 317
  passed). `moxi-dev check --only refs|names|pronouns|machine` on both packages: pass.

## The whole suites and checks at the tip

| Run | Result | Time |
|---|---|---|
| `pytest packages/turns/tests -n 2` at 53f7c85e1 | 1 failed (`test_codex_window`, above), 8296 passed, 45 skipped | 734 s |
| `pytest packages/turns/tests -n 2` at faeda028f | 8297 passed, 45 skipped | 738 s |
| `pytest packages/comms/tests -n 2` at faeda028f | 9030 passed, 76 skipped | 800 s |
| `pytest packages/turns/tests -m browser -n 2` (Chromium) | 86 passed | 149 s |
| `pytest packages/comms/tests -m browser -n 2` (Chromium) | 135 passed | 458 s |
| `moxi-dev check --static` | exit 0 (refs, names, ruff, release, pronouns, machine, times, reads, starts pass) | 190 s |
| `moxi-dev check --only lint packages/turns packages/comms` | import contracts 3 kept, deptry clean, exit 0 | |

The turns suite was run twice because code changed between the runs (the window repair).
Chromium here is Playwright's preinstalled revision 1243, linked under the name 1248 that
this Playwright asks for. No timed test failed on its bound. No test that waits on time,
a process or a socket failed in any of its five runs.

## Decisions the design left open

1. **Where the default agent's model comes from on the host** (minor; forecloses
   nothing). The host uses its own server, `GET /api/agent` and `GET /api/config`, rather
   than a `--standalone debug agents` run. The design allowed either. The default agent
   is the `default_agent` of the *last* config document that sets one, else `build`.
   The document order is read as OpenCode's merge order, which is not shown in the notes
   copy; the live proof should check one config with `default_agent` set. An agent with
   no model reports `model: None`, as 1.x's `default_agent_model` does, and cache then
   falls back to the session's own model.
2. **comms' ACP adapter asks `--standalone debug config`** for the same document list
   (minor). Step 7 allows anything under `--standalone`, but that command's output on 2.x
   was not seen in the notes. If it differs, the model reads None, logged, and the clock
   reads as with no model.
3. **Mail handed in during Moxi's own clear waits for the new session** (minor). The
   design says the new session exists first at Moxi's clear, so the 2.x post waits while
   the create is in flight. 1.x is unchanged.
4. **On 2.x the text at a followed `/new` waits in the new session's inbox too**
   (minor). The design names "a clear or a compaction". The host raises
   `Ready(clear)` for a followed `/new` as for a clear, so the same road takes it. It
   replaces B1's "waits for the next delivery".
5. **A due text is placed after an execution ends**, not only when the `Ready` comes
   (minor). Otherwise a compaction's text, whose `Ready` comes inside the compaction's
   execution, would never wait for the person's prompt.
6. **The after hook's content shape** (minor). `event.result.content` is taken as a list
   of `{type: "text", text}` items. A string, and a missing content, are handled too. The
   design says only that text "added" there reached the model, so the item's exact shape
   is for the live proof.
7. **The roster refusal on 2.x is for rows with a model list** (minor). A row with none
   never chose a model and still launches. Exit code `ERROR`, as for a failed listing.
   This is not a new restriction: the launch already failed on 2.x, now with words.
8. **turns' interface number is not raised.** comms reads the two new names with
   `getattr` and falls back to asking nothing, so no package must tell the versions
   apart.
9. **The window repair** handles `move` through `_replaced`, the design's "like a
   replaced server", and keeps the loop's waits as they were.

OpenCode 1 host tests: none was touched. Changed: B1's and B4's own 2.x tests that pinned
"clear and compact unsupported", `after: false` and "asked nothing more" on 2.x.

No switch was added, and no deploy step is owed.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the checkout. 783M, 37,920 files. Its
  clone happened before this session started, so its time is unknown here. Files read:
  - `notes/designs/opencode-2-host/cloud-prompt-b2.md`, `brief-b2-build-1.md`,
    `base-b2-1.md` (its commission and the design copy), `note-b2.md`, `slices-b2.txt`
    and `design.md`, all whole;
  - `lead-notes.md`, whole;
  - `round-note.md`, `draft-notes.md` and `verify-v1.md`, by grep for B2, prices, agents
    and `debug paths`;
  - `live-b*.md`, by grep for "models";
  - `openapi-2.7.0.json`, read with scripts for its routes and schemas.

  Files I was sent to that were not there: none. The brief's worktree and scratch paths
  are the lead machine's. The skills it names (the commit skill, module-shaping) aren't
  files of the copy. The design's pictures aren't needed.
- **What this session could not do that a builder on the lead's computer does:**
  - `moxi rounds claim/next/check/merge-target/finish/switch`: there is no round store
    here, and no switch was added.
  - `moxi repo rules` and the Commit-Check trailer: commits carry `[skip ci]` and no
    trailers.
  - The test machines mini-2 (Windows) and mac-1 (macOS): owed below.
  - Firefox, WebKit and a render set: owed. B2 changes no page.
  - The skills: the commit skill was replaced by CONTRIBUTING.md and the repo's log
    style (a short `package: what` subject and a plain body). For module-shaping, the
    new public names are two readers in `moxi_turns.opencode`'s `__all__`, the module
    comms already reaches. No new module and no core change.
  - `moxi rounds merge-target`: main was not merged. The B9 release's dated changelog
    section may conflict when main comes in.
- **Installed or worked around:**
  - uv system certificates (`/etc/uv/uv.toml`), user `checker`, uv and the CA bundle
    copied, tini from apt: about 1 min together.
  - Playwright's Chromium symlinked under `/home/checker/.cache/ms-playwright`: under
    1 min.
  - Long runs went in the background with logs under `/home/checker`, since a
    foreground command ends at 10 min.
- **Times (UTC):** first command 2026-12-30 23:12:55. First push 23:16:34 (notes). Last
  code push 2026-12-31 00:14:11. Last push: see the report commit. About 75 minutes of
  the wall time were test and check runs (the two whole turns runs 25 min, comms 13 min,
  browser about 10 min, static and lint 4 min, slice runs about 18 min).
- **Tokens** (this session's transcript, the newest `.jsonl` under
  `/root/.claude/projects`, each assistant message id counted once), taken at 00:53:43
  UTC: input 289, cache read 38,972,472, cache creation 373,176, output 128,587, 153
  requests.

## Hand-in

state: done
left: none
owed: Windows run of turns' and comms' touched files on mini-2, from the branch tip: `uv run --locked python -m pytest packages/turns/tests/test_opencode_host_2.py packages/turns/tests/test_opencode_wire.py packages/turns/tests/test_opencode_plugin.py packages/turns/tests/test_codex_window.py -n 2` and `uv run --locked python -m pytest packages/comms/tests/test_acp_comms.py packages/comms/tests/test_opencode_wrapper.py packages/comms/tests/test_opencode_models.py packages/comms/tests/test_cache_clock.py -n 2`, then both whole suites in capped parts
owed: macOS run of the same two commands, and both whole suites, on mac-1
owed: Firefox and WebKit browser runs of turns and comms: `uv run --locked python -m pytest packages/turns/tests -m browser --browser firefox --browser webkit -n 2` and the same for `packages/comms/tests`; no page changed, so no render set
owed: the lead's live proof on Linux, macOS and Windows with that day's OpenCode 2 (section 7, B2's line): a clear asked through Moxi opens the window on a new session, a compact ends with Ready, and mail reaches it after both. Also check what only a live server shows: the `db` line of `opencode debug paths`; `GET /api/agent` and `GET /api/config` naming the default agent (one config with `default_agent` set); what `--standalone debug agents` and `--standalone debug config` print; `event.result.content`'s shape in `execute.after`; and whether `GET /api/model` lists costs after the start
owed: bring main in (`moxi rounds merge-target`) after the B9 release: these changelog lines stay under Unreleased; then `moxi rounds check moxi/opencode-2-host B2 --wait`

The build is done at faeda028f on `claude/cloud-build-oc2-b2`. Its base is 6cc5d7c, not
`opencode-2-rest`. The lead or the queue takes it from here; the finish is not run here.

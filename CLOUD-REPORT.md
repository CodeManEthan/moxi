# B4 build report: mail to a session whose cache has no clock

Branch `claude/cloud-build-oc2-b4`, base `5af33e29653011a000057d782982955f69b9da8b`. Built in a cloud session (Linux, 4 cores), in place of the lead's computer. No slice was on the branch before this build.

## S1: turns: `cache_store` in the session answer

Commit `794d26f32` (turns: name the session's store in the session answer).

What it built:
- `packages/turns/src/moxi_turns/endpoint.py`: `Endpoint.session()` puts the harness's `cache_store` in the answer, beside `agent_model` and `cache_source`, only when it is not None. The change is the one tuple in `session()` and its docstring; nothing near `new_nonce`'s place at the top.
- `packages/turns/tests/test_endpoint.py`: `test_the_session_answer_names_the_store_only_when_the_harness_has_one`. A stand-in harness with no attribute, with None and with `"opencode-2"`; the client `Session.info` carries it.
- `packages/turns/contracts/socket-protocol.md` and `packages/turns/tests/test_contract.py` (`SESSION_OPTIONAL`): the contract test reads the documented fields of the `session` result against the code's fields, so the new optional field had to go into both.
- `packages/turns/CHANGELOG.md`: one line.

Tests (cloud, Linux, `-n 2`):
- `test_endpoint.py` and `test_contract.py`: 182 passed.
- Whole turns suite: 8005 passed, 44 skipped, 676.8 s.
- turns browser tests (`-m browser`, Chromium): 86 passed, 145.3 s.
- `moxi-dev check --only names` (and pronouns, machine, refs) on turns and comms: clean; ruff on the files touched: clean.

What the next slice must know: comms reads the key from the turns `Session.info` dict, which is public. turns' client gets no new property, so the turns change stays in `endpoint.py`.

## S2: comms: the hosted adapter, the daemon's read and the ACP adapter

Commit `6b608f23a` (comms: read a store the host names, and ask OpenCode 2 nothing over ACP).

What it built:
- `adapters/opencode_hosted.py`: `_host_report` gives `(cache_source, agent_model, cache_store)`. The store is read from the turns session's `info["cache_store"]`. `session_report` adds `cache_store` only when the host named one. An OpenCode 1 host, and a host from before this build, name none, so their report is unchanged.
- `client.py`: `REPORT_FIELDS` gains `cache_store`, because `bind` sends only the listed fields.
- `daemon.py`: `Binding.named_store`, taken from a frame's `cache_store`. `_read` passes it to `cache.clock_state(..., cache_store=)`. A named store that reads `no-cache`, code `no-clock`, is logged once per binding, session and reason, as a warning: "its mail goes in at once, with no cold-cache hold".
- `cache.py`: `clock_state` takes `cache_store`. A new step 3, after the module is found and before a kind's evidence, calls `store_clock(api, store, cache_source)`. If cache's api does not list the store in `STORES` (a cache without `STORES` lists none, and that is no error), the read is `no-cache`, code `no-clock`, "cache has no clock for OpenCode 2 yet". If cache lists it but the host reported no database, the read is `no-cache`, `no-clock`, "the host reported no database for its OpenCode 2 store, so cache's clock has nothing to read". If cache lists it and the host reported a database, the read goes on as today. With no store named, nothing changes.
- `adapters/acp.py`: `opencode_evidence` now runs `opencode --version` first and returns `(database, agent_model, store)`.
  - 1.x: `db path` and `debug config`, as before.
  - 2.x: nothing more, and the store `OPENCODE_2_STORE = "opencode-2"`.
  - Any other version: nothing more, and no store (see the decisions).
  - `session_report` adds `cache_store` for OpenCode when there is one. The version is parsed in comms (`_opencode_major`) and not with turns' `major_version`. That name is not in turns' `opencode.__all__`, and comms does not read it today.
- Tests:
  - `test_cache_clock.py` (daemon, on the rig): `test_a_store_cache_lists_no_clock_for_gets_its_mail_at_once[False/True]` (with and without a database; cache's `STORES` removed); `test_a_listed_store_with_its_database_is_read_as_today` (a cold OpenCode 1-schema db with `STORES` patched in waits); `test_a_listed_store_whose_host_reported_no_database_is_sent_and_logged`; `test_an_opencode_1_session_names_no_store_and_reads_as_before[True/False]` (cache present: `unknown` and queued; cache absent: `module-absent` and delivered).
  - `test_opencode_hosted.py`: `test_register_carries_the_store_the_host_names` and `test_a_host_that_names_no_store_reports_none` (the key is missing in a host from before this build). `opencode_host_kit.OpenCodeSession` gains `cache_store=` and `info`.
  - `test_acp_comms.py`: `test_opencodes_evidence_is_asked_of_the_command_the_acp_host_starts` now asks `--version` first and gets a 3-tuple. Also `test_opencode_2_is_asked_its_version_only_and_names_its_store[opencode v2.7.0 / 2.4.3]`, `test_a_version_that_cant_be_read_as_1_or_2_asks_nothing_more` (exit 1, empty output, no number, 3.0.0, 0.9.1), and `test_an_opencode_2_acp_session_takes_mail_with_cache_installed`, which is the "done when" on the stand-in: cache installed, the ACP session names `opencode-2`, and a send is delivered. The stand-in `read_opencode` in `test_an_opencode_acp_session_takes_mail` returns a 3-tuple.
- `docs/protocol.md` (the report's fields) and `CHANGELOG.md`.

Tests (cloud, Linux, `-n 2`):
- The three changed test files: 157 passed.
- The 23 new or changed tests, five times: 23 passed each run (3.4 s to 19.9 s).
- Whole comms suite: 8940 passed, 76 skipped, 787.7 s.
- comms browser tests (`-m browser`, Chromium): 135 passed, 451.2 s.
- `moxi-dev check --static`: exit 0. `moxi-dev check --only lint packages/turns packages/comms`: import contracts kept, deptry clean, exit 0. Ruff on the files touched: clean.

No red test, so nothing to compare with the base.

## Decisions the design left open

- **An OpenCode version the ACP adapter can't read as 1.x or 2.x** (no output, a non-zero exit, no `N.N.N`, a 0.x or a 3.x): the adapter asks nothing more and names no store. Its cache reads `unknown`, so with the cache extra on, mail to that session is refused, as it is today for an OpenCode 1 whose evidence can't be read.
  - Why it can't start the background service: the only command run is `opencode --version`, which the design's section 2 step 7 allows.
  - Weight: minor. It forecloses nothing. A rule for a 3.x can be added when one exists.
  - The other choice was to read an unreadable version as 1.x and ask `db path` and `debug config`. That would risk the service on a 2.x whose `--version` failed.
- **Reading the store in comms**: comms reads it from turns' public `Session.info`, not from a new `Session.cache_store` property in turns' `client.py`, so the turns change stays in the one file. Minor. A later build can add the property without changing comms' behaviour.
- **The binding's field is `named_store`**, not `cache_store`, because the daemon's `cache_store` is already cache's drift store. On the wire, and in the turns answer, the key is `cache_store`, as the design says. Minor.
- **The words for a listed store with no database** ("the host reported no database for its OpenCode 2 store, so cache's clock has nothing to read") and the log line: the design gave the words only for the unlisted case. Both cases use code `no-clock`. Both are logged once per binding, session and reason, at warning level. Before B2, every OpenCode 2 session gets this one line, because its mail has no hold. Minor.
- **Where the store check sits**: after the cache module is found. With cache absent the read stays `module-absent`, as for every agent. Minor.
- **Files beyond the design's list of about 11**, each needed by the change: comms' `client.py` (`REPORT_FIELDS`), comms' `docs/protocol.md`, turns' `contracts/socket-protocol.md` and `tests/test_contract.py` (the contract test pins the documented fields), and `tests/opencode_host_kit.py`.
- Deploy step: none. Switch: none, since nothing is off by default.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the moxi checkout. 763 MB, 36,788 files outside `.git`. Its clone time can't be told from here.
  - Files I read: `notes/designs/opencode-2-host/cloud-prompt-b4.md`, `brief-b4-build-1.md`, `note-b4.md`, `design.md` (sections 1, 2, 5, 6, 7), `base-b4-1.md` (compared with the brief; its added part is the design's text), `lead-notes.md` (the folds and the queue lines).
  - Not there: the round's earlier build reports (`b1-build.md` and others), which the brief's lines say to read. None exist in the copy, and none was needed: B4 shares no code file with B1, and the seam is the attribute name. Also not there: the commit and module-shaping skills, which the brief names; I went on without them (below).
- **What this session could not do** that a builder on the lead's computer does:
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here.
  - Windows (mini-2) and macOS (mac-1) runs: owed, below.
  - The commit step with `moxi repo rules` and its Commit-Check trailer: commits are plain, ending in `[skip ci]`.
  - The skills (commit, module-shaping): I read CONTRIBUTING.md instead. Following it, the new public names are `store_clock` in `cache.__all__` and `OPENCODE_2_STORE` in `acp.__all__`. The version parser and the store words are private.
  - Firefox and WebKit runs, a render set: not made (no page changed).
- **What I installed or worked around**:
  - `/etc/uv/uv.toml` native-tls, the `checker` user, uv, the CA bundle and tini: about 1 minute.
  - Playwright asked for Chromium revision 1248, and 1243 is preinstalled. I linked both names to 1243 under `/home/checker/.cache/ms-playwright`: about 2 minutes (one failed browser run of 18 s).
  - `moxi-dev check --static` takes neither `--base` nor `--package`. Against the old local `main` it picked no packages, so I also ran lint by path: about 3 minutes.
- **Times (UTC)**: first command 11:13:39. Last push: the report commit, about 12:03. About 40 of the 50 minutes of wall time were test and check runs; most of the code was written while they ran.
- **Tokens** (taken 12:00:57 UTC, 96 requests): input 181, cache read 11,402,380, cache creation 138,416, output 39,909.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, from the repository's root: `uv run --locked python -m pytest packages/turns/tests/test_endpoint.py packages/turns/tests/test_contract.py -n 2`, then `uv run --locked python -m pytest packages/comms/tests/test_cache_clock.py packages/comms/tests/test_acp_comms.py packages/comms/tests/test_opencode_hosted.py -n 2` (changed test files: turns `test_endpoint.py`, `test_contract.py`; comms `test_cache_clock.py`, `test_acp_comms.py`, `test_opencode_hosted.py`, `opencode_host_kit.py`)
owed: macOS run on mac-1, the same two commands
owed: Firefox and WebKit runs of comms' browser tests, if the line asks for them: `uv run --locked python -m pytest packages/comms -m browser -n 2 --browser firefox` and `--browser webkit` (no page changed)
owed: the live proof with a real OpenCode 2 and comms' cache extra: mail to an OpenCode 2 session over ACP is delivered, and no `opencode serve --service` is left (the lead's job, design section 7 step 2)
owed: `moxi rounds check moxi/opencode-2-host B4 --wait` at the tip, by the lead or the queue

Both slices are built and committed, each with its tests and the whole suites of turns and comms green on Linux. Nothing is in the tree uncommitted.

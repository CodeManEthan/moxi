## Fix pass (oc2-b4-f1)

Branch `claude/cloud-build-oc2-b4-f1`, from `ff436120c` (the first builder's tip, the same files as `a5809e121e`). Built in a cloud session (Linux, 4 cores). **No merge**: the fix terms say no merge of main, and the cloud prompt forbids one. Packages turns and comms only. None of B1's files was touched (turns' `opencode.py`, `opencode_host.py`, `opencode_server.py`, `opencode_wire.py`, their tests, `test_environ.py`).

Fix commit: `7b23507e1` (comms, turns: take OpenCode's version from the agent, and let the store's key decide). New tip: the `cloud report [skip ci]` commit after it, on the same branch (the report alone).

### L1 (major), with M1: the version comes from the running agent

M1's choice is gone. A failed or unreadable `--version` no longer suppresses OpenCode 1's reads when the agent told its version, and the 1.x-only commands run only on a positive 1.x.

- turns, `acp/host.py`: `AcpHost.agent_version`, the `initialize` answer's `agentInfo.version` (None when it gave none). `endpoint.py`: the `session` answer carries it as `agent_version`, made the way `cache_store` was made (only when there is a value). `contracts/socket-protocol.md`, `tests/test_contract.py` (`SESSION_OPTIONAL`) and the changelog say so. comms never opens `agent.json` for it.
- comms, `adapters/acp.py`:
  - `AcpAdapter.find_session` passes the session answer's `agent_version` to `opencode_evidence(..., agent_version=)`.
  - `_opencode_major`: the agent's version when it gave one, and nothing is run. Only when it gave none and the configured command's first word is OpenCode itself (`opencode`, a path to it, `opencode.exe`/`.cmd`/`.bat`/`.ps1`, any case) is `--version` asked. A wrapper such as `node wrapper.js acp` runs nothing and the version reads unknown.
  - `_printed_major`: of `--version`'s output, only a line that is nothing but a version counts (`1.19.6`, `v2.7.0`, `opencode 2.7.0`, a pre-release or build after it), on any line. `update 2.8.1 available` doesn't count. Two such lines with different majors read unknown.
  - Known 1.x: `db path` and `debug config`, as at the base. Known 2.x: the store `opencode-2`, nothing more asked. Unknown (no version, a wrapper, two majors, a 0.x or 3.x, a failed `--version`): nothing more asked, and the adapter names the store `cache.UNKNOWN_OPENCODE` (`opencode-unknown`).
- comms, `cache.py`: `store_clock` reads `opencode-unknown` as `unknown`, code `evidence-unreadable`, reason "comms couldn't tell which OpenCode this is: its version read as neither 1.x nor 2.x". So the refusal itself says it: `Nothing was sent: comms could not read worker@proj-a's cache (comms couldn't tell which OpenCode this is: its version read as neither 1.x nor 2.x).` With cache absent it stays `module-absent`, as for every agent.
- Tests, in `tests/test_acp_comms.py`, each through the real send gate (`rig.cli send`):
  - `test_an_opencode_1_agent_takes_mail_whatever_its_command_prints[hangs/fails/notice]`: the agent says 1.19.6, `--version` would time out, fail or print a notice; `--version` is never asked, `db path` and `debug config` are, the session reads warm on a real fixture database, and the send is delivered.
  - `test_an_opencode_2_agent_is_asked_nothing_though_its_command_says_1`: the agent says 2.7.0, `--version` would say 1.19.6; no command at all is run, the store is named, and the send is delivered with cache installed.
  - `test_an_opencode_comms_cant_tell_is_asked_nothing_and_its_mail_refused[wrapper/two-majors/agent-says-3]`: the wrapper runs nothing; two majors ask only `--version`; the send is refused with the words above, writes no message and delivers nothing.
  - `test_with_no_version_from_the_agent_a_line_that_is_a_version_counts[...]` (a version below a notice counts) and `test_opencode_itself_is_asked_its_version[...]` (the command names that count as OpenCode itself).
  - Changed: `test_a_version_that_cant_be_read_as_1_or_2_asks_nothing_more` gains the notice-alone and two-majors outputs and now expects `opencode-unknown`; `test_an_opencode_acp_session_takes_mail` expects `cache_store: null` in an OpenCode 1 report.

### L2 (major): the key decides

- comms, `daemon.py` `_take_session`: a frame with the key `cache_store`, null included, replaces `named_store` and `cache_source` together; null (or a non-text value) clears the store, and a database the frame leaves out is withdrawn. A frame without the key leaves both as they are, as at the base: activity frames of an older adapter, Claude, Codex. A new session id alone clears nothing.
- comms, adapters: the hosted OpenCode adapter carries `cache_store` (null for none) in every report once it has a session, from the same `session` answer as its `cache_source`; the ACP adapter does once its evidence is read. Before that, no key, so nothing is replaced. A failed refresh keeps the same host's last answer, as today (point 9); the next answer replaces it. A new host is a new binding and starts empty.
- `docs/protocol.md` says so.
- Tests, in `tests/test_cache_clock.py` (daemon on the rig, mock and local backends): `test_the_same_store_without_its_database_withdraws_the_database` (a cold database A, then the same store with none: the send is no longer held and is delivered), `test_a_null_store_clears_the_store_and_its_database` (then `unknown` and refused), `test_a_frame_without_the_key_keeps_the_store_and_its_database[no-key/new-session-id]`. In `tests/test_opencode_hosted.py`: `test_a_failed_call_keeps_the_hosts_last_answer_and_the_next_replaces_it`; `test_a_host_that_names_no_store_reports_none` now expects `cache_store: null`.

### L3 (minor), with M2

- comms, `daemon.py` `_store_line`: the expected no-clock case (cache lists no clock for the store) logs at info: `coder@proj-a: cache has no clock for OpenCode 2 yet; comms skips the cold-cache hold for it`. No line promises delivery. A store cache lists whose host reported no database stays a warning, with the same ending. `cache.listed_stores()` tells the two apart. The once-only key is now kept on the binding itself (`Binding.store_said`), so after a daemon rebind the line comes once more, also for the same name and session id.
- Tests: `test_a_store_cache_lists_no_clock_for_gets_its_mail_at_once[...]` now checks the one info line and that no line says "at once"; `test_the_store_line_comes_again_for_a_binding_made_again[mock/local]`; `test_a_listed_store_whose_host_reported_no_database_is_sent_and_logged` reads the new words at warning level.

### L4 (minor)

- `test_a_named_store_with_cache_absent_reads_module_absent[mock/local]`: a named store with the cache module absent reads `module-absent`, the real sender delivers, and `cache.required_refusal(required=True, ...)` still refuses.
- `test_a_legacy_session_whose_cache_cant_be_read_is_refused_by_the_sender[mock/local]`: an OpenCode 1 session with an id and no database, through the real sender: exit 75, "Nothing was sent", no message written, nothing queued or delivered.
- The L1 tests above join a failed or noisy version probe to a working legacy database and the send gate.
- These two tests hold behaviour that already held at the base, so they pass there too; the finding was a gap in the tests.

### docs/adapters.md, "Kinds and cache"

Now says what is asked on 1.x (`db path`, `debug config`), on 2.x (nothing; the store is named), and when the version is unknown (nothing; the send is refused with the words that comms couldn't tell which OpenCode this is), and where the version comes from.

### Decisions

- **How the unknown version reaches the refusal**: through the store key, as a reserved store name `opencode-unknown` that `store_clock` reads as `unknown`. No new report field and no new code: the existing `evidence-unreadable` code carries it. The other choice was a new report field with a reason. Minor; a later build can swap it without changing behaviour. An old daemon (before the store key) ignores the key and reads the missing evidence as `unknown`, so it refuses too, in its own words.
- **An agent version that is no version** (`dev`, say): the agent did give one, so `--version` is not asked (point 2, read literally), and it reads unknown. Minor.
- **`2.7` counts as a version** (a line of `N.N`), as the ACP profile's own scanner does. Minor.
- **The hosted adapter's null key** goes only once it has a session, so a register before the session is found replaces nothing. Minor.
- **The once-only log key lives on the binding**, not in the daemon's drift set: the rig's clock gives a rebind the same `bound_at`, so that could not tell two bindings apart. Minor.
- **Citations moved**: none.
- **What the merge brought**: no merge.
- Switch: none. Deploy step: none.

### Tests (cloud, Linux, `-n 2`)

- New and changed test files during the work (turns `test_endpoint.py`, `test_contract.py`, `test_acp_host.py`): 207 passed. comms `test_acp_comms.py`, `test_opencode_hosted.py`, `test_cache_clock.py`: 187 passed.
- Whole turns suite: 8007 passed, 44 skipped, 691.5 s (its `tests/test_contract.py` included).
- Whole comms suite: 8970 passed, 76 skipped, 793.9 s (its `tests/test_contract.py` included).
- turns browser tests (`-m browser`, Chromium): 86 passed, 150.5 s.
- comms browser tests (`-m browser`, Chromium): 135 passed, 458.8 s.
- The new and changed tests that wait on a socket, a daemon or a process, five times at `-n 2`: comms 30 passed each run (5.1 s to 5.2 s); turns 2 passed each run (0.8 s).
- `moxi-dev check --only names packages/turns packages/comms`: exit 0. Ruff on every changed Python file: clean.
- `moxi-dev check --only lint packages/turns packages/comms`: import contracts kept, deptry clean, `sync pass | lint pass | exit 0`.
- `moxi-dev check --static`: exit 1, and the only failure is `tags`, on `CLOUD-REPORT.md` lines 6 to 9: the early notes commit of this report names the findings by id, as the report must. No code, test or doc file has a tag; every other step passed (refs, names, ruff, release, pronouns, machine, times, reads, starts). The file is this session's report, not part of the build: it fails the same way at the tip, and goes away when the lead moves the section into the build report.
- No red test, so nothing to compare with the base beyond the fail-without-fix run below.

The new or changed tests against the B4 code (the fix's `src` stashed, the new tests kept): 29 failed, 158 passed in the three comms files. Every fix-backed test failed there. The L4 tests, the frame-without-the-key case and the failed-call case passed there, as they should: they hold behaviour the base already had.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the moxi checkout. 765 MB, 36,873 files outside `.git`. Its clone time can't be told from here (it was there at the first command).
  - Files I read: `notes/designs/opencode-2-host/cloud-prompt-oc2-b4-f1-fix.md`, `cloud-brief-oc2-b4-f1-fix.md`, `verify-b4-oc2-b4-vb1.md`, `b4-build.md`.
  - Sent to but not there: the lead's comms messages the brief cites (fleet-lead comms:… ids); its helper scripts under the lead's tmp (vm-suite.sh, vm-static.sh, mini2-turn.sh) and the gate file; the check report's probes and logs on the lead's computer. I went on from the brief's text; none was needed.
- **What this session could not do** that a builder on the lead's computer does:
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here. No switch to record.
  - Windows (mini-2), macOS (mac-1), mini-1 and mac1-vm runs: owed, below.
  - The commit step with `moxi repo rules` and its Commit-Check trailer: commits are plain, ending in `[skip ci]`.
  - The skills (commit, module-shaping): without them I kept CONTRIBUTING.md's ways: the new public names are `cache.UNKNOWN_OPENCODE` and `cache.listed_stores` (in `cache.__all__`, beside `store_clock`, which is not a sorted list) and turns' `AcpHost.agent_version`; the version parsers and the command check in `acp.py` are private; the new tuple member `agent_version` in `Endpoint.session` and in `SESSION_OPTIONAL` went in in sorted order.
  - Firefox and WebKit runs, a render set: not made (no page changed).
- **What I installed or worked around**:
  - `/etc/uv/uv.toml` native-tls, the `checker` user, uv, the CA bundle, tini: about 1 minute.
  - Playwright's Chromium: linked revisions 1243 and 1248 to the preinstalled 1243 under `/home/checker/.cache/ms-playwright`: under 1 minute.
  - Runs past 10 minutes went in the background (setsid nohup, logs under `/home/checker`), one pytest at a time; nothing of mine runs now.
- **Times (UTC)**: first command 12:34:32. Fix pushed 13:17; last push, this report, about 13:34. About 45 of the 60 minutes of wall time were test and check runs (the whole chain 12:51 to 13:29, the fail-without-fix run, the five repeats).
- **Tokens** (taken 13:32:40 UTC, 95 requests): input 179, cache read 13,903,448, cache creation 185,784, output 57,317.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, from the repository's root: `uv run --locked python -m pytest packages/turns/tests/test_endpoint.py packages/turns/tests/test_contract.py packages/turns/tests/test_acp_host.py -n 2`, then `uv run --locked python -m pytest packages/comms/tests/test_acp_comms.py packages/comms/tests/test_cache_clock.py packages/comms/tests/test_opencode_hosted.py -n 2` (the `opencode.cmd` and backslash path in `test_opencode_itself_is_asked_its_version` is a string test, but the command check runs on every OS)
owed: macOS run on mac-1, the same two commands
owed: the plain suites of turns and comms and `moxi-dev check --static` on mac1-vm (the brief's load rule), and comms' and turns' browser tests on mini-1 or mac1-vm: `uv run --locked python -m pytest packages/turns -m browser -n 2`, `uv run --locked python -m pytest packages/comms -m browser -n 2`
owed: Firefox and WebKit runs of comms' browser tests, if the line asks for them: `uv run --locked python -m pytest packages/comms -m browser -n 2 --browser firefox` and `--browser webkit` (no page changed)
owed: `moxi rounds check moxi/opencode-2-host B4 --wait` at the tip, by the lead or the queue

The whole slice (L1 with M1, L2, L3 with M2, L4, and the adapters.md sentence) is in `7b23507e1`, with both packages' whole suites and browser suites green on Linux. Nothing is in the tree uncommitted. The re-check reads `git diff a5809e121e` (here `ff436120c`) to the tip. The live pass with real OpenCode 1.19.6 and 2.7.0 is its own job and is not written here as owed.

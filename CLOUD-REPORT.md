# Cloud build report: clear-unanswered B5 (shared reads)

## Start commit

`da392d295119456040dc0111e300152585266f15` (present after fetching the ci/ branches).
Branch `claude/cloud-cu-b5-clear-unanswered-shared`. Build commit `8e58cdc957a2`.

## What was built, file by file

### packages/cache
- `src/moxi_cache/clock.py`: the answer shape. `Requests` (frozen dataclass: `kind`,
  `main_at`, `subagents`, `reason`, `code`; the `newest_at` property; `as_dict`),
  `SubagentRequest` (`agent_id`, `at`), `READ`, `REQUESTS_KINDS = ("read", "unknown")`,
  `unknown_requests(code, reason)`, and a new code `SUBAGENTS_UNREADABLE`
  (`subagents-unreadable`) added to `CODES`. It follows `Clock`'s pattern: a kind, plus
  a code from `CODES` and a reason in words when the read is `unknown`.
- `src/moxi_cache/claude.py`: `last_requests(session_id, *, now, projects_root=None)`.
  The main time comes from cache's own `last_request` (the clock's rule: the main
  conversation, not sidechain, not synthetic). Each subagent's time comes from sessions'
  `subagents(source)` and then `last_request(entry, limit=CLOCK_SCAN_LIMIT,
  block=CLOCK_BLOCK)`. The root lookup that `read` already did is now in a shared
  `_root()` helper, and `read` behaves as before. It reads `unknown` for: no or bad id,
  sessions' config unreadable, no transcript, a transcript `OSError`, scan limit, no
  stamp, malformed lines, a future stamp (main or subagent), a listing that is
  `unreadable` or `unsupported`, a listing with `unreadable_parts`, and a subagent file
  that raises `OSError`, hits the limit, or has a request with no time. Listing state
  `none` reads as a `read` with no subagents. A file with no request gives a time of None.
- `src/moxi_cache/api.py`: `last_requests(harness, session_id, *, projects_root=None,
  now=None)`. A non-Claude harness reads `unknown`/`unknown-harness`, and any exception
  reads `unknown`/`read-failed`, so it never raises. Also exported: `Requests`,
  `SubagentRequest`, `REQUESTS_KINDS`. Module text updated.
- `tests/test_last_requests.py` (new), `tests/test_api.py` (pins the names, the
  signature and the dataclass fields).
- `README.md`, `CHANGELOG.md` (under Unreleased; the version stays 0.1.8, as the repo
  keeps an Unreleased section).

### packages/comms
- `src/moxi_comms/api/operator.py` (new): `tell_operator(module, name, key, text,
  ring_line, *, ring=True)` and `OperatorTell` (`copy_state`, `ring_state`, `told`,
  `ringing`, `rings`, `identity`, `why`). It calls the existing `teller.tell` (to the
  connector identity, `heads_up` left None) and `ring.ring_chat` by module attribute,
  so nothing is copied. Also defined there: `RING_WAIT_MAX_S = 65.0`, `ALREADY_TOLD`,
  `NO_COPY`, `NOT_RUNG`, and a `_sleep` seam for tests.
- `src/moxi_comms/api/__init__.py`: a module-text section, the imports, and
  `tell_operator`, `OperatorTell` and `OPERATOR_RING_WAIT_MAX_S` added to `__all__`.
- `tests/test_tell_operator.py` (new), `tests/test_api.py` (the pinned `__all__` set).
- `README.md`, `CHANGELOG.md` (Unreleased; the version stays 0.3.2).

## Tests added and what they prove

cache `tests/test_last_requests.py` (18 cases):
- newest of the main and of each subagent; the newest of several requests in each file;
- a subagent newer than the main (and the clock still reads the main only);
- no subagents gives `read` with `()` (and `as_dict`);
- a file with no request gives None, and a synthetic main request is passed over;
- an unreadable subagents dir gives `unknown`/`subagents-unreadable`; an unreadable
  subagent file, an unreadable transcript, and no transcript (`no-record`) all read
  `unknown`;
- empty, None and bad ids; a future-stamped subagent request (`future-stamp`);
- a non-Claude harness (`unknown-harness`); an exception becomes `read-failed`.
- Unreadable paths use cache's own `deny_reading` fake. Transcripts come from sessions'
  `ClaudeTranscript` builder and its `subagent()` files.

comms `tests/test_tell_operator.py` (16 cases; the real teller with a fake `send_as`
and a `FakeClock`, plus a scripted `ring.ring_chat` stand-in):
- a new key copies to `claude-app` and rings once, with `by=module`;
- an `already_told` key copies nothing new and does not ring;
- `ring=False` copies and does not ring;
- a `too-soon` of 1, 30 or 65 s is waited out on the fake clock and rung once more;
  a second `too-soon` is returned and not rung a third time; 65.5 s is not waited;
- `off` and `failed` are returned with why, and a second tell does not ring again;
- a copy comms blocked is still a new key, so it rings;
- with no connector identity (config load raises) nothing is sent or recorded, the
  ring reads `off`, and `why` says so;
- a ring line over 120 characters, or one with a line break, is refused before any copy;
- the signature and field pins.

## Suites run (as user `builder`, `-n 4`)

- cache whole suite: 765 passed, 8 skipped, 0 failed, 10.6 s (wall time 11.9 s).
- comms whole suite: 5842 passed, 39 skipped, 4 failed, 273 s (wall time 4 m 34 s).
  The 4 failures were caused by this sandbox (see below). They pass with umask 022.
- After the last test renames, the touched test files were re-run: comms
  `test_tell_operator.py` 16 passed, cache `test_last_requests.py` and `test_api.py`
  35 passed.

## Five-times runs

`tell_operator`'s too-soon wait runs on a fake clock and never sleeps. Run five times
with `-n 2`: 16 passed each time (8.2 s on the first run, then 0.6, 0.7, 0.8 and 0.7 s).

## Failures and causes

- comms `test_claim_adapters.py::test_the_codex_adapter_listens_on_the_wrappers_socket_rooted_at_the_host[mock|local]`
  and `test_claim_server.py::test_a_claim_socket_outside_comms_runtime_dir_is_never_asked[mock|local]`.
  Cause: the sandbox user's umask is 002 (useradd's user-group default), so a test's
  socket dir is mode 775 and the core's IPC server refuses it as group-writable. With
  `umask 022` all 4 pass. This is the sandbox, not the change.
- `moxi-dev check --only lint` exits 1 on moxi-dev alone: `tests/test_kit.py:820 DEP001
  '_wmi'` (a Windows-only stdlib module that deptry doesn't know on Linux). That package
  is untouched and the failure is there before this change. The cache and comms import
  contracts and deptry pass.
- During the build, the static check found an MX3 (`folder` in a test name) and a renames
  leftover (a new `"refused"` string in a test). Both are fixed. `moxi-dev check --static`
  now reports: tags, refs, names, ruff, renames, release, pronouns, machine and times
  pass, exit 0.

## Scan

`moxi publishing scan --ci --rev HEAD --from da392d295119... .` was run on the build
commit and exited 0 with no output. The first run flagged the commit message's
`Claude-Session:` link line (rule `session-link`). That line is removed, and the build
commit keeps `Co-Authored-By` and ends in `[skip ci]`. The scan is run again over both
commits before the push; its exit code is in the final message. My own read of the diff
found no home path, machine name, user name, token or key.

## Decisions the design left open

- **Answer shape for `last_requests`** (minor): a `Requests` dataclass beside `Clock`.
  It has `kind` `read`/`unknown`, `main_at` (None when the main has no request yet), one
  `SubagentRequest(agent_id, at)` per subagent file, and a `newest_at` convenience. A
  later stage can add fields without breaking callers.
- **What counts as unknown** (minor): besides the two causes the design names, a listing
  with `unreadable_parts` (a workflow dir that couldn't be listed), a scan limit, a
  missing stamp, malformed lines and a future stamp also read `unknown`, because each
  leaves a request that can't be ruled out. A missing transcript reads `unknown`
  (`no-record`), never `read`. This forecloses nothing.
- **Non-Claude harness** (minor): reads `unknown`/`unknown-harness`, since only Claude
  writes subagent files that sessions lists. Codex and OpenCode could be added later.
- **`tell_operator` raising** (minor): it raises what `teller.tell` raises before the key
  is recorded (`ValueError`, `OSError`, `LockTimeout`), as `tell` documents. It also
  checks `ring_line` up front (the same rule `ring_chat` applies), so a bad line never
  sends a copy that can't be rung. B1's caller should catch `OSError`/`LockTimeout` if
  it wants no raise.
- **"No connector identity"** (minor): comms' config always has a validated identity
  (default `claude-app`), so in practice "no identity" means comms' config can't be read
  (`ConfigError`). An empty identity is guarded too.
- **A refused or blocked copy is still "new"** (minor): the ring keys off
  `already_told` only, as the design says. A key whose copy comms refused still rings.
- **Interface number** (minor; worth the lead's look): comms' `INTERFACE` stays 6 and
  cache's interface stays 1. Neither was bumped, because the design names no
  `module.py` change. An optional-module caller (the launcher) should check
  `hasattr(api, "tell_operator")` / `hasattr(api, "last_requests")` for an older
  comms or cache. If the lead wants these as comms interface 7, that is a small
  follow-up to `module.py`, `INTERFACE` and the pinned interface tests.

## Deploy steps

None. No config keys and no settings. Nothing changes until a caller uses either read.

## Before the local checks

- The commit message drops the `Claude-Session:` line, because the repo's own scan
  refuses it (`session-link`). The commit is authored as `Claude <noreply@anthropic.com>`;
  the lead re-commits anyway.
- Run the comms suite under a umask of 022 (the default on most machines). The 4
  socket-mode failures above appear only with a group-writable umask.

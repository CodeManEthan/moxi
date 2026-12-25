# Cloud report: a cloud copy carries the identifier its chat gave

effort: high

Start commit: `af0b0c0c4ab1e226ff41c138eef56038243726c4` (on `origin/ci/queue-af0b0c0c4ab1-902`).
Branch: `claude/cloud-ct-b4-names`. Build commit: the commit before this one.

Nothing of this work was in the start commit: sessions dropped the identifier, the list had
no `identity`, and memory set no cloud copy's identity. Every point was built; none was
left as the code had it.

## What was built, file by file

sessions (`packages/sessions`)

- `src/moxi_sessions/connector/__init__.py`: the provider declares `on_identified_session`
  (where the host offers `SESSION_INTERFACE`, 11, unchanged) in place of
  `on_chat_session_as`. `take_chat_session(identifier, session)` hands the id and the
  identifier to `cloudtook.hand_off` and answers False. The host's `_taker` gives it the
  call's identifier for every grant, since the provider declares no `on_chat_session_as`.
  Module text updated.
- `src/moxi_sessions/cloudtook.py`: `hand_off(session, identity=None, *, now=...)` and
  `took_argv(script, key, at, identity=None)`: `--took <key> --at <time> --identity <name>`,
  `--identity` left out for None or an empty name. No new lock, file read or import; the
  identifier's form is not checked again. Module text updated.
- `src/moxi_sessions/cloudcli.py`: `--identity NAME`, refused without `--took` (so with
  `--due`) by `parser.error`, exit 2; missing or blank is no name. `_took` passes it to
  `record_handover`; when the name changed (or was set first) and `lines_stored` is
  non-zero, it calls `cloudpull.tell_stored([store_id])` before the stop check and before
  any pull. Exit codes and log lines unchanged; no line logs the name. Module text updated.
- `src/moxi_sessions/cloud.py`: `IDENTITY = "identity"`, `identity_of(entry)`;
  `record_handover(session, *, at, identity=None, ...)` returns
  `(entry, previous, is_renamed)` from one write under the list lock. `_hand_over`
  compares only with entries of the same identifier; a nameless entry records its time
  and nothing else; a late (at or before its own) hand-over changes nothing, the name
  included; a nameless hand-over keeps a stored name; the already-newest shortcut is not
  taken when the name changed; the old identifier's entries are never rewritten.
  `new_entry` is unchanged (no `identity` key). The module's "Hand-overs" text says all of
  this, and that nothing rewrites the list.
- `README.md`: the "Cloud sessions" bullet on a chat's `startup` (the name kept, previous per
  identifier, a nameless or hand-added id is nobody's previous session, the command line,
  the list holds the name, `name@project` carries the bare name), the command line in the
  verbs paragraph, and interface 18's `cloud_sessions()` entries holding `identity`.
- `CHANGELOG.md`: a new bullet at the top of Unreleased; the bullet that named
  `on_chat_session_as` mended in place to `on_identified_session` and the new command line.

memory (`packages/memory`)

- `src/moxi_memory/ingest.py`: `CLOUD_INTERFACE = 18`, `CLOUD_HARNESS = "claude"`,
  `cloud_names()` (store id to identity from sessions' `cloud_sessions()`; `{}` where the
  sessions installed lacks 18, and `{}` with one warning on the `moxi.memory` logger where
  the list raises). `Ingest.cloud_names()` reads it once per run and only when `claude` is
  among the harnesses; `Ingest.name_cloud_rows()` runs at the start of every walk that is
  not a rebuild; `write_table` names a cloud copy's row after `write_read`. Both write
  through `table.write_identity` only where the row exists, is a cloud row, and holds
  another identity. `SESSIONS_INTERFACE` stays 8. Module text: a new paragraph, "A cloud
  copy's name".
- `src/moxi_memory/table.py`: "Who writes what" and the row's description name the cloud
  copy's identity and who writes it.
- `README.md`: the cloud sessions paragraph (a copy is in its agent's own start list and
  named in its project's; one without a folder is in no project's list or export but is in
  its agent's).
- `CHANGELOG.md`: one bullet at the top of Unreleased.

No source file outside the list the task named was changed. Nothing under
`packages/connector`, `packages/sessions/web` or any other package changed.

## Tests added or changed

Changed test files (to run on Windows and macOS): `packages/sessions/tests/test_cloud_took.py`,
`packages/sessions/tests/test_cloud_list.py`, `packages/memory/tests/test_cloud_memory.py`.

### Red at the start commit, green at the build commit

Run at the start commit with the new tests and the start's `src` (sessions: 35 failed,
memory: 8 failed). Most child tests fail there at their first `took(..., identity)` call:
argparse's `SystemExit: 2`, "unrecognized arguments: --identity alpha".

sessions, `tests/test_cloud_took.py` (new):

- `test_the_hand_off_gives_the_child_the_identifier_and_leaves_it_out_without_one`: the
  argv carries `--identity alpha`, and none for None or "". Start: line 130, `TypeError:
  hand_off() takes 1 positional argument`.
- `test_startup_hands_the_child_the_identifier_for_every_grant_and_is_not_taken[None]` and
  `[someone-else]`: through the real connector `Registry`, a grant naming no identity and
  one naming `someone-else`: the child's argv ends `--identity alpha` (the call's
  identifier, never the grant's identity), `startup` logs `not-taken`, and the taker the
  registry builds answers False. Start: line 579, argv without `--identity`.
- `test_a_child_without_identity_records_the_id_and_one_with_it_records_the_name`, and
  `test_a_blank_identity_is_no_name[""]`/`["   "]`: the older child's form records; a
  blank name is none. Start: argparse `SystemExit: 2`.
- `test_identity_goes_with_took_alone`: `--due --identity alpha` exits 2 with
  "--identity goes with --took". Start: line 478, "unrecognized arguments".
- `test_two_identifiers_in_turn_each_pull_their_own_previous_session`: A, B, A, B, A, B
  with new sessions; each hand-over pulls exactly its identifier's previous session, and
  the `next_handover_at` chain is per identifier. Start: `SystemExit: 2`.
- `test_an_entry_without_a_name_is_nobodys_previous_and_has_none_of_its_own`. Start:
  `SystemExit: 2`.
- `test_the_same_session_under_another_identifier_takes_the_new_name[True]`/`[False]`:
  also when it was the newest; the one before it under the new identifier is pulled; the
  old identifier's entries are unchanged; no hearer told without a stored copy (the
  `[False]` case has a copy from its own earlier pull: told once for the pull and once for
  the name). Start: `SystemExit: 2`.
- `test_a_stored_copy_whose_name_changed_is_told_once_also_while_copying_is_stopped`:
  first name told once with the store id; same name and no name told nothing; another name
  while copying is stopped told once more, the previous session not pulled (no `claude`
  starts) and the stop's words logged. Start: `SystemExit: 2`.
- `test_a_copy_not_stored_is_not_told_when_its_name_changes`. Start: `SystemExit: 2`.
- `test_a_renamed_stored_copy_is_told_before_its_previous_session_is_pulled`. Start:
  `SystemExit: 2`.
- `test_a_late_older_hand_over_leaves_the_name_and_one_without_a_name_leaves_a_stored_one`.
  Start: `SystemExit: 2`.
- `test_children_out_of_order_with_two_identifiers_leave_the_list_as_in_order` (4 orders).
  Start: `SystemExit: 2`.

sessions, `tests/test_cloud_list.py` (new):

- `test_an_entrys_name_is_kept_by_a_hand_over_shown_by_json_and_not_by_list`: a hand-added
  entry and `new_entry` hold no `identity`; `record_handover` reports the change; the
  plain `list` line is the same as before but for the new source; `--json` and
  `cloud_sessions()` show `identity`. Start: line 325, `cloud` has no `IDENTITY`.

memory, `tests/test_cloud_memory.py` (new; line numbers at the start run):

- `test_a_named_copy_is_in_its_agents_start_list_placed_or_not`: with a folder and
  without; `agent_sessions` for the name shows both, for another name none; the
  project's list names it. Start: line 443, `(None, None) == ('scout', 'scout')`.
- `test_a_copy_read_already_and_named_afterwards_is_named_by_the_next_walk` (0 sources
  read). Start: line 463, `None == 'scout'`.
- `test_a_changed_name_replaces_the_old_and_nothing_unchanged_is_written`: a renamed copy
  takes the new name; then a walk with nothing changed leaves every row's `written`; a
  local session's identity and a copy whose entry has no name keep theirs. Start: line
  490, `None == 'ranger'`.
- `test_an_entry_without_a_row_makes_none`. Start: line 509, `[] == [...]`.
- `test_without_the_list_the_walk_reads_the_copies_all_the_same[older]`/`[unreadable]`:
  with interface 18 not offered, and with `cloud_sessions` raising (one warning), the walk
  reads the copy and finds it in search; with the list back the next walk names it.
  Start: line 539, `None == 'scout'`.
- `test_the_list_is_read_once_in_a_run_and_only_when_it_reads_claude`. Start: line 552,
  `0 == 1`.
- `test_a_rebuild_keeps_the_names`. Start: line 569, identities None.

### Tests whose claim changed

- `test_cloud_took.py::test_the_hand_off_returns_at_once_while_both_locks_are_held_and_the_child_records_later`:
  calls `take_chat_session(ALPHA, KEY)` (identifier first) and also checks the name the
  child recorded. Same bound (1 s), same locks.
- `test_cloud_took.py::test_with_an_older_host_the_provider_takes_no_session_id`: checks
  `on_identified_session` (None with an older host, `take_chat_session` otherwise) and that
  `on_chat_session_as` is never declared.
- The child tests that expect a previous session to be pulled now hand over under one
  identifier (`took()` gives `--identity alpha` by default): `test_a_second_id_pulls_the_first`,
  `test_the_same_id_again_moves_only_its_own_time_and_pulls_nothing`,
  `test_a_previous_session_handed_over_again_is_no_longer_previous`,
  `test_children_out_of_order_leave_the_list_as_in_order` (now also asserts the names),
  `test_a_failed_pull_of_the_previous_session_exits_1`,
  `test_while_copying_is_stopped_the_child_records_the_id_and_pulls_nothing`,
  `test_the_child_records_while_a_pull_holds_the_pull_lock_and_a_removed_session_stays_out`
  (its child process gets `--identity`). Their claims are otherwise unchanged. No test was
  removed, loosened or skipped.

## Suites run

All runs as an ordinary user, umask 022, `UV_PYTHON=3.12`, each package in its own folder.

| run | result | wall |
|---|---|---|
| sessions, whole suite, `-n 4` (at the build commit) | 3045 passed, 13 skipped, 0 failed | 56 s |
| memory, whole suite, `-n 4` | 1307 passed, 4 skipped, 0 failed | 55 s |

sessions' 13 skips are Windows-only tests (archive folders, Windows spellings, long paths,
case folding). memory's 4: `bwrap` not on the PATH (snapshot sandbox). The browser tests
ran and passed here.

Five times under `-n 2` (they wait on processes and locks):

| run | sessions `test_cloud_took.py` + `test_cloud_list.py` | memory `test_cloud_memory.py` | proof |
|---|---|---|---|
| 1 | 112 passed, 1 skipped, 7.6 s | 18 passed, 1.8 s | 1 passed |
| 2 | 112 passed, 1 skipped, 14.0 s | 18 passed, 1.7 s | 1 passed |
| 3 | 112 passed, 1 skipped, 12.1 s | 18 passed, 1.6 s | 1 passed |
| 4 | 112 passed, 1 skipped, 7.2 s | 18 passed, 1.6 s | 1 passed |
| 5 | 112 passed, 1 skipped, 7.4 s | 18 passed, 1.4 s | 1 passed |

The one skip is `test_cloud_list.py`'s Windows case-folding test.

Checks from the repo root:

- `moxi-dev check --static`: exit 0 at the build commit (tags, refs, names, ruff,
  release, pronouns, machine, times, reads, starts pass). An earlier run refused one new
  test name for MX3 (`folder`); it was renamed.
- `moxi-dev check --only lint`: exit 1, from the one known finding alone: deptry's `_wmi`
  DEP001 in `packages/moxi-dev/tests/test_kit.py:960`. Every contract kept; no finding in
  sessions or memory.

No failure was seen besides the ones above.

## The proof of the whole

A pytest test outside the repository (below), run from `packages/sessions` with
sessions' own fence and fixtures (`-p moxi_dev.testing -p conftest`, `tests` on
`PYTHONPATH`). The fence gives HOME, every XDG folder and every `MOXI_<MODULE>_HOME` a
temporary folder (it sets module homes and `MOXI_ANCHOR_HOME`, not `MOXI_HOME`); the
`enabled` fixture writes `cloud.enabled = true`; the `fake` fixture puts the tests' fake
`claude` on the terminal record's PATH. `startup` is called through the connector's own
`Registry` by `alpha` and `beta` in turn, each with a new session; the hand-off's real
`moxi-sessions-cloud` child is awaited each time. Each pull's hearer started memory's real
ingest child in that home, which read and named the copies; the test's own walk waits for
the writer lock and reads nothing more. No real cloud session, no model, no sign-in.

Output (temporary paths left out):

```
cloud.enabled config: [cloud]; enabled = true; pull_wait_s = 5

startup identifier=alpha session=session_01AbCdEfGhIjKlMnOpQr: answer not-taken, child exit 0, pulled nothing
  session_01AbCdEfGhIjKlMnOpQr  identity=alpha  handover_at=2026-12-25T02:26:20.717620Z  next_handover_at=None  lines_stored=0

startup identifier=beta session=session_01ZyXwVuTsRqPoNmLkJi: answer not-taken, child exit 0, pulled nothing
  session_01AbCdEfGhIjKlMnOpQr  identity=alpha  handover_at=2026-12-25T02:26:20.717620Z  next_handover_at=None  lines_stored=0
  session_01ZyXwVuTsRqPoNmLkJi  identity=beta  handover_at=2026-12-25T02:26:20.888926Z  next_handover_at=None  lines_stored=0

startup identifier=alpha session=session_01QwErTyUiOpAsDfGhJkLz: answer not-taken, child exit 0, pulled ['session_01AbCdEfGhIjKlMnOpQr']
  session_01AbCdEfGhIjKlMnOpQr  identity=alpha  handover_at=2026-12-25T02:26:20.717620Z  next_handover_at=2026-12-25T02:26:21.069240Z  lines_stored=5
  session_01QwErTyUiOpAsDfGhJkLz  identity=alpha  handover_at=2026-12-25T02:26:21.069240Z  next_handover_at=None  lines_stored=0
  session_01ZyXwVuTsRqPoNmLkJi  identity=beta  handover_at=2026-12-25T02:26:20.888926Z  next_handover_at=None  lines_stored=0

startup identifier=beta session=session_01MnBvCxZaSdFgHjKlPoIu: answer not-taken, child exit 0, pulled ['session_01ZyXwVuTsRqPoNmLkJi']
  session_01AbCdEfGhIjKlMnOpQr  identity=alpha  handover_at=2026-12-25T02:26:20.717620Z  next_handover_at=2026-12-25T02:26:21.069240Z  lines_stored=5
  session_01MnBvCxZaSdFgHjKlPoIu  identity=beta  handover_at=2026-12-25T02:26:21.555404Z  next_handover_at=None  lines_stored=0
  session_01QwErTyUiOpAsDfGhJkLz  identity=alpha  handover_at=2026-12-25T02:26:21.069240Z  next_handover_at=None  lines_stored=0
  session_01ZyXwVuTsRqPoNmLkJi  identity=beta  handover_at=2026-12-25T02:26:20.888926Z  next_handover_at=2026-12-25T02:26:21.555404Z  lines_stored=5

memory told to walk: []
memory walk: walk: 0 sources read, 0 rows and 0 tails written, 0 sessions
```

The proof:

```python
"""The whole of a chat's names, end to end, in the fence's throwaway home: `cloud.enabled`
on, the tests' fake `claude` in place of the real one, `startup` called through the
connector's own registry by two identifiers in turn, each hand-off's real child awaited;
then memory's walk and its start list for one identifier. No real cloud session, no model,
no sign-in."""

import asyncio
import json
import os
from datetime import timedelta

from cloud_kit import cloud_session
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_sessions import cloud, connector

TURNS = [("alpha", "session_01AbCdEfGhIjKlMnOpQr"), ("beta", "session_01ZyXwVuTsRqPoNmLkJi"),
         ("alpha", "session_01QwErTyUiOpAsDfGhJkLz"), ("beta", "session_01MnBvCxZaSdFgHjKlPoIu")]


def test_names_end_to_end(fake, enabled, monkeypatch):
    from moxi_connector import providers
    from moxi_memory import ingest, links, start, state, table

    print("\nhome:", {k: os.environ[k] for k in ("HOME", "MOXI_HOME", "XDG_CONFIG_HOME",
                                                 "XDG_DATA_HOME", "XDG_STATE_HOME",
                                                 "XDG_CACHE_HOME", "XDG_RUNTIME_DIR")
                      if k in os.environ}, {k: v for k, v in os.environ.items()
                                            if k.startswith("MOXI_") and k.endswith("HOME")})
    print("cloud.enabled config:", enabled.read_text().strip().replace("\n", "; "))
    fake.scenario(sessions={key: {"cloud": cloud_session(prefix=f"p{n}")}
                            for n, (_, key) in enumerate(TURNS)})
    told = []
    monkeypatch.setattr(start, "spawn", lambda args: told.append(args) or 1)
    pids = []
    real_spawn = proc.spawn
    monkeypatch.setattr(proc, "spawn", lambda argv, **kw: pids.append(real_spawn(argv, **kw))
                        or pids[-1])
    _, provider = connector.build()
    reg = providers.Registry.of({"sessions": provider})
    asyncio.run(reg.start({}))

    class Ctx:
        fields = {}
        grant_identity = None

        def log(self, **fields):
            self.fields = dict(fields)

    try:
        for identifier, key in TURNS:
            before = len(fake.calls("start"))
            ctx = Ctx()
            asyncio.run(reg.startup.call({"identifier": identifier, "session": key}, ctx))
            pid = pids[-1]
            code = wait_for(lambda: (lambda c: c is not None and (c,))(proc.status(pid)),
                            PROC_WAIT_S + 30, what="the child to end")[0]
            pulled = [c["session"] for c in fake.calls("start")[before:]]
            print(f"\nstartup identifier={identifier} session={key}: answer "
                  f"{ctx.fields.get('session')}, child exit {code}, pulled {pulled or 'nothing'}")
            for e in cloud.entries():
                print(f"  {e['key']}  identity={e.get('identity')}  "
                      f"handover_at={e.get('handover_at')}  "
                      f"next_handover_at={e.get('next_handover_at')}  "
                      f"lines_stored={e['lines_stored']}")
            assert code == 0
    finally:
        asyncio.run(reg.stop())
    print("\nmemory told to walk:", told)
    config = {"harnesses": ["claude"], "index.include_subagents": False,
              "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    def walked():
        report = ingest.run("walk", config=config, launcher=links.Link(links.NONE),
                            then=lambda args: None)
        return None if report.busy else report

    # Each child's pull told memory's hearer, which started an ingest child of its own in
    # this home; the walk here waits until none holds the writer lock.
    report = wait_for(walked, PROC_WAIT_S + 30, what="memory's writer lock to be free")
    print("memory walk:", report.line())
    sc = state.connect()
    try:
        for identifier in ("alpha", "beta"):
            rows = table.agent_sessions(sc, identifier, ("claude", "me"))
            print(f"memory's start list for {identifier}:",
                  [(r.session_id, r.identity) for r in rows])
        alpha = table.agent_sessions(sc, "alpha", ("claude", "me"))
        assert [r.session_id for r in alpha] == [cloud.store_id(TURNS[0][1])]
        print("  store id of", TURNS[0][1], "=", cloud.store_id(TURNS[0][1]))
    finally:
        sc.close()
```

## Scan

`moxi publishing scan --ci --rev HEAD --from af0b0c0c4ab1e226ff41c138eef56038243726c4 .`
over both commits and the tree: exit 0, no output (no hit). It was run again after this
section was written, with the same result. My own read of
`git diff af0b0c0c4ab1..HEAD` found no home path, machine name, user name, token or key.

## Choices

- A rebuild does not run the walk's first step (`name_cloud_rows`); it names each copy as
  it reads it, since a rebuild reads every copy. Otherwise a name that differs on the row
  of a copy that is gone would move its `written` past the rebuild's start and keep the
  row from `remove_unseen`. "A rebuild keeps the names" holds and is tested. Minor;
  forecloses nothing.
- `take_chat_session` keeps its name with the new order of arguments
  `(identifier, session)`, as `on_identified_session` calls it. Minor.
- `record_handover` returns a 3-tuple (`entry, previous, is_renamed`); its only caller is
  `cloudcli._took`. Minor.
- An unnamed entry handed over again keeps whatever `next_handover_at` it holds (from an
  older list); only its `handover_at` moves. That key is a record only. Minor.
- `cloud.identity_of` and `cloud.IDENTITY` were added (added to `cloud.__all__`);
  `HANDOVER_KEYS` is unchanged. memory reads the key as the literal `"identity"`. Minor.
- The child tells the hearers of a renamed stored copy inside its usual error handling,
  before the stop check, so it holds while copying is stopped. `tell_stored` never raises.

## For the lead

- No deploy step: no setting, no store migration, no list rewrite. Entries recorded before
  this change have no name and are nobody's previous session; the first named hand-over
  of an agent pulls nothing, and from the second on the agent's own previous session is
  pulled.
- A connector running with this sessions hands over through `on_identified_session`; a
  host without interface 11 gets nothing declared, as before.
- The changed test files above still need their Windows and macOS runs.

# Cloud report: connector name holder (packages/comms)

Start commit: `70bf32a6adc089b9177c0de19c17b4896c8c8833`. Branch:
`claude/cloud-hn-b1-connector-name-holder`. Build commit:
`35ed15214a1451c02121487f347b055197f3ba9b`.

Nothing of this work was in the start commit: there was no `name_holders` module and no
check of the connector's names at a bind. All of it is built here. Nothing in the start
commit stands in its way.

## What was built, file by file

- `src/moxi_comms/name_holders.py` (new): `connector_installed()` (`moxi.modules.announced("connector")`
  answers any state but absent), `held_names(settings, installed=)` (the connector's names,
  qualified as global names, or none), `is_held(qualified, held)`, `bind_refusal(qualified)`
  (the one-line words), and the constants `CONNECTOR_MODULE` and `HELD_BIND`.
- `src/moxi_comms/daemon.py`: `Daemon._held_names()` reads the module's state, then
  `config.load()`; any failure holds nothing and logs one warning line. `_register` reads it
  before the lock (skipped for kind `connector` and for an auto-named bind) and, under the
  lock, refuses a held name with `wire.NAME_RESERVED`, `name=` the qualified name, after the
  reserved, scoped and grant checks and before the already-bound check.
- `src/moxi_comms/api/__init__.py`: `_held_for_connector(qualified)` (fails to "not held");
  `identity_state` answers `reserved`, `module="connector"`, `registered=False` for a held
  name that is not bound, after the reserved-row answer and ahead of `standing` and `free`.
  Docstrings of `IdentityState` and `identity_state` updated. No new state, no interface
  number change.
- `docs/configuration.md`: rows `[connector] identity` and `[connector] identities`.
- `docs/security.md`: the Connector bullet on binding the name, rewritten to the rule.
- `CHANGELOG.md`: one bullet, first under "## Unreleased".
- Tests changed only in how they bind (listed below), plus the new tests.

## Tests added

`tests/test_name_holders.py` (40 tests; the two that run comms' connector link skip when the
connector module is not installed; the rest stand in for `announced`'s answer):
- the held names are the connector's names as global names; none without the module;
- no scope, an empty scope and `global` qualify to the held bare name; another scope doesn't;
- the refusal is one line naming the name;
- installed is any state but absent (present, broken held; absent not);
- for `identity` and for `claude-call` of `identities`: an ordinary kind is refused with
  `name-reserved` and the words; mail sent meanwhile waits; the connector's link binds and
  gets it;
- the same after a daemon restart: ordinary kind refused, the connector rebound;
- the name asked with no scope, `""` and `global` is held; `name@proj-a` binds;
- module absent: an ordinary kind binds the name; installed and broken: held;
- every kind the daemon accepts but `connector` is refused a held name, `connector` binds it;
  every kind binds a free name; `connector` binds any name it asks for;
- an auto-named bind is never held;
- a config changed while the daemon runs counts at the next bind (both ways); a live binding of
  a name that becomes held stays;
- an unreadable config: the bind goes through, exactly one line is logged;
- a name that is both a reserved row and in the config keeps the reserved row's words (and
  `identity_state` its module `launcher`);
- `identity_state`: `reserved`/`connector` for a held unbound name, standing (`herald`) or not;
  `held` while the connector has it; today's answer with the module absent and with an
  unreadable config.

`tests/test_connector_identities.py` (skips without the connector module, as before):
- `test_on_an_older_host_the_listed_name_that_waits_unbound_is_held_too`: on an interface-3
  host, `claude-call` waits unbound, an ordinary bind of it is refused with the held words, and
  `identity_state` answers `reserved`/`connector`;
- `test_a_provisioned_connector_name_cant_be_registered_send_only`: after the connector
  provisions `claude-call`, `moxi comms send-only add claude-call` exits refused, "it is a
  standing identity".

## Existing tests changed (only how they bind)

- `tests/test_connector_tools.py::test_a_held_name_makes_the_tools_refuse_and_the_status_name_the_holder`:
  the other session binds under a stand-in for the module's absence; the link then runs with
  the module installed.
- `tests/test_send_check.py::test_the_chats_name_held_by_another_kind_of_session_is_no_chat`:
  stand-in for the module's absence for the test.
- `tests/test_asks.py::test_every_name_the_connector_acts_for_sends_as_the_chat`: the
  `claude-call` session binds before the config names it (one more file outside the list in
  the brief: it binds a connector name with another kind while the module is installed).
- `tests/test_api_operator_words.py`: the `held()` helper binds under a stand-in for the
  module's absence (also outside the brief's list, same reason; 9 tests used it on
  `claude-app` or a listed name).

## Runs (Linux sandbox, as an ordinary user, umask 022, UV_PYTHON=3.12)

- Whole comms suite before the new tests (finding affected tests): 6557 passed, 11 failed,
  54 skipped, 402 s. Failures: 9 in test_api_operator_words and 1 in test_asks (fixed as
  above), 1 timing (below).
- Whole comms suite at the end (default markers, -n 4): 6608 passed, 2 failed, 54 skipped,
  374 s wall.
  - `test_mcp_launch.py::test_the_contributor_and_listener_import_light`: an import-time
    budget (10 ms); measured 11.9 ms best of 5 here. `name_holders` is not on that import path
    (checked with `-X importtime`); the sandbox is slow. It normally runs under `moxi-dev timed`.
  - `test_mcp_tools.py::test_history_shows_each_messages_state`: passed in the first full run
    and 3 of 3 times alone; load-dependent, nothing of this work in it.
- Browser tests (`-m browser`, Chromium 1243 under a symlink folder named for 1248):
  112 passed, 1 failed, 242 s. The failure,
  `test_browser_send_block.py::test_a_placed_box_sends_once_and_says_how_it_went[local]`, is a
  status line read under load; the file passed 5 of 5 alone.
- Five runs under -n 2 of test_name_holders.py, test_connector_identities.py and the four
  changed tests (84 tests each): 84 passed every time, 11.4 s, 13.4 s, 13.4 s, 13.1 s, 11.8 s.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release,
  pronouns, machine, times, reads all pass).
- `uv run --locked moxi-dev check --only lint`: fails only on the known deptry `_wmi` finding
  in packages/moxi-dev/tests/test_kit.py; comms clean.

## Decisions

- The check stands after the reserved, scoped and grant checks and before "already bound": a
  session of another kind asking for a held name while the connector holds it is told it is
  held for the connector. (Minor; forecloses nothing.)
- An unreadable config holds nothing for that bind, even though the daemon still has the last
  good settings in `self.settings`; the read is `config.load()`, so the bind goes through and one
  warning line is logged per such bind. (Minor.)
- `identity_state` gives no new state and no new interface number: it reuses `reserved` with
  `module="connector"`. (Minor.)
- Installed is read once in the daemon's life (`announced` keeps its answer), so installing or
  removing the connector module counts from the daemon's next start. (Minor.)
- The module's state is read before the config, so without the connector module the config is
  never read at a bind and nothing is logged for a bad config there. (Minor.)
- The daemon reads the config through `config.load()` with the process environment, the same
  environment its default `config.Config` reads. (Minor.)
- `api.identity_state` treats any failure while finding the held names as "not held", as the
  daemon does. (Minor.)

## Deploy

No config, setting, table, token or migration. A running daemon picks the rule up at its next
start.

## For the lead

- Owed on Windows and macOS: tests/test_name_holders.py, tests/test_connector_identities.py,
  tests/test_connector_tools.py, tests/test_send_check.py, tests/test_asks.py,
  tests/test_api_operator_words.py. Nothing in them depends on Linux (the unreadable config is a
  TOML syntax error, not a file mode).
- Two test files outside the brief's list changed (test_asks.py, test_api_operator_words.py),
  only in how they bind.
- packages/comms/README.md is unchanged: no interface was added.

## Scan

`moxi publishing scan --ci --rev HEAD --from 70bf32a6adc089b9177c0de19c17b4896c8c8833 .`:
exit 0, no output (run from the repo root after both commits, and again after this report
was amended). My own read of `git diff 70bf32a6a..HEAD` found no home path, machine name, user
name, token or key.

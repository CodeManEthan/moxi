# B2 build: services removal listeners (b2-build.md, written in a cloud session)

Branch `claude/cloud-build-tos-b2`, from base ddc5e520b2d846bffd64148ef146d3decf62496f. Package `services` alone; nothing
of tunnel or the core changes. Every test run below ran on Linux (the cloud sandbox, 4 cores), at -n 2, as a non-root user,
one pytest run at a time.

Baseline at the base commit: services' plain suite, 2246 passed, 1 skipped (80 s).

## S1: the read API, `moxi_services.api` at interface 1

Commit 56a6d2b20 `services: a read API, service(name), at interface 1`.

What it built:
- `packages/services/src/moxi_services/api.py` (new): `service(name)` gives `Service(id, kind, is_on, is_here, is_adopted,
  created, runs)` or None when there is no such row, it is marked as being removed, or the name is one of services' own
  units (a stored row under that name is hidden from every read, as elsewhere) or another module's id. `runs` is
  `Runs(command, cwd)`, each value escaped onto one line by `approvals.escape`, the command joined as the approval block
  joins it (`shlex.join`). A written row's come from the row; an adopted row's from `moxi.units.definition` (the
  supervisor's read-only verbs, no lock, nothing started), sorted as the approval block sorts it; `?` when it can't be read
  or the row is of another system. It re-exports `ServicesError`, `Unreadable`, `TooNew`, `Busy`, which a store that can't be
  read raises.
- `module.py`: `INTERFACES = frozenset({1})`, `API = "moxi_services.api"`.
- `tests/conftest.py`: the `fake` fixture puts the fake units into `api` too.

Tests, `tests/test_api.py` (11): `test_the_module_offers_interface_1`, `test_a_written_service`,
`test_a_written_service_that_is_off`, `test_the_command_and_cwd_are_each_on_one_line`, `test_an_adopted_service`,
`test_an_adopted_service_whose_unit_cant_be_read`, `test_a_service_of_another_system_is_given_as_not_here`,
`test_a_missing_service_is_none`, `test_a_service_being_removed_is_none`, `test_a_packages_unit_is_none`,
`test_reading_takes_no_lock_and_calls_no_act`.

Runs: services plain suite 2257 passed, 1 skipped; `moxi-dev check --only names packages/services` clean; ruff on the
touched files clean.

For the next slice: the mark (`row.removing`) is what makes `service()` give None, so the removal had to set it before any
listener runs.

## S2: the group `moxi.services.removals` and the removal's order

Commit fb2642cb9 `services: removal listeners, called between the mark and the removal`.

What it built (`acts.py`, `api.py`):
- `api.REMOVALS = "moxi.services.removals"`, and the listener contract in `api`'s docstring: an entry named after the
  package, whose target is a module with `on_remove(service_id)`; what it gets (`services/<name>`), when (after the mark,
  before the unit and row go), that no lock is held, what it may raise, that every listener is called in name order even
  after one failed, and that a second call is safe by contract.
- `_remove_body` now takes the three steps for every form: (1) `_mark_removing` under `_locked()`, which tells whether this
  run set the mark or an earlier run left it; (2) `_call_listeners` with no lock held, reading the group through
  `moxi.modules.extensions` and loading each entry through `Extension.load()`; (3) the unit and the row, under the core lock,
  through `_remove_written`, `_remove_wrapped` or the plain forget. The `set_removing` calls inside `_remove_written` and
  `_remove_wrapped` moved to step 1. The plain adopted row and the wrapped timer with no systemd here were forgotten with no
  mark and no lock; both now take the steps, the forget under the core lock.
- A listener that raises or can't be loaded (`ExtensionError`, or a target with no callable `on_remove`): `_take_back` takes
  the mark off under the core lock when this run set it, applies a written row's unit again (`units.plan(only=[name])` then
  `apply`) when a unit can exist here, and refuses (exit 3) with one line per failed listener and the first fix one gave. A
  mark an earlier run left stays, and the line says so. A stop (anything that isn't an `Exception`) leaves the mark.
- The callers: `moxi services remove` (`cli.py`), the page's remove (`pagehandlers.py`, a job calling `acts.remove`) and the
  uninstall's teardown (`lifecycle.teardown`, `acts.remove` for each wrapped Linux timer) all reach `_remove_body`, so all
  take the steps; tests go through each.
- The module docstring of `acts.py` states the rule.

Tests, `tests/test_removals.py` (36 on Linux) with `tests/removal_kit.py` (a fake listener package written into the `site`
fixture), and one in `tests/test_page_act.py`:
`test_a_listener_is_called_after_the_mark_with_no_lock_held` (the row is marked, `service()` is None, the unit is still there,
services' lock is not held, and the listener takes the core lock itself), `test_without_a_listener_remove_goes_as_before`,
`test_every_listener_is_called_in_name_order_even_after_one_failed`, `test_a_listener_that_raises_leaves_the_service_as_it_was`
(an install taking the unit away meanwhile; the unit is back), `test_a_plain_exception_gives_its_text_and_no_fix`,
`test_a_listener_that_cant_be_loaded_leaves_the_service_as_it_was` (a missing module, a missing attribute, a target with no
`on_remove`), `test_an_earlier_mark_stays`, `test_a_mark_the_refused_run_set_is_taken_back_under_the_lock`,
`test_a_stop_between_any_two_steps_then_remove_again` (in a listener, after the listeners, between the unit and the row),
`test_a_stop_between_two_listeners_then_remove_again`, `test_a_stop_after_the_mark_then_remove_again`,
`test_every_form_of_removal_calls_the_listeners` and `test_every_form_of_removal_is_stopped_by_a_refusal` (written on, written
off, adopted daemon, written of another system, adopted of another system, no supervisor, editable install; on Linux also a
wrapped timer and a wrapped timer with no systemd), `test_a_module_row_calls_no_listener`,
`test_moxi_services_remove_calls_the_listeners`, `test_an_uninstall_of_services_calls_the_listeners` (Linux), and
`test_page_act.py::test_a_remove_from_the_page_calls_the_listeners`.

Runs: services plain suite 2294 passed, 1 skipped; names clean; ruff clean. The two new tests that wait (the page's job,
the listener's lock) ran five times at -n 2 with the rest of their selection: 15 passed each time.

For the next slice: the listener contract lives in `api`'s docstring; the README had to say the same.

## S3: README, the contract's words, the changelog; the whole suite

Commit cf1c502bd `services: the README and the changelog say what other modules get`.

What it built: README section "For other modules" (the read API; the listener's entry, its three steps, what it gets, when,
that no lock is held, what it may raise and what the refusal says; a stopped removal finished by running it again, so a
listener with nothing to do does nothing); a bullet at the top of `## Unreleased` in `CHANGELOG.md`.

Whole suite of services, in capped runs, at the tip of S3:
- plain: 2294 passed, 1 skipped (80 s);
- browser, Chromium, in two parts: 183 passed (321 s) and 43 passed (119 s);
- `-m "slow or build"`: no tests in services;
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass);
- `moxi-dev check --only lint`: exit 0 (lint pass, sync pass).
No test was red.

### The live run (owed, Linux on katana and macOS on mac-1)

The small listener, a throwaway package (`moxi-removalprobe`), installed beside services in the throwaway install:

`pyproject.toml`
```toml
[project]
name = "moxi-removalprobe"
version = "0.0.1"
requires-python = ">=3.12"

[project.entry-points."moxi.services.removals"]
removalprobe = "moxi_removalprobe"

[build-system]
requires = ["hatchling>=1.27"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["moxi_removalprobe"]
```

`moxi_removalprobe/__init__.py`
```python
"""A throwaway removal listener for a live check: it records each call, and refuses
while the file `refuse` stands in the folder MOXI_REMOVALPROBE_DIR names."""

import os
import time
from pathlib import Path


class Refused(Exception):
    def __init__(self, reason, fix=None):
        super().__init__(reason)
        self.reason, self.fix = reason, fix


def on_remove(service_id):
    probe_dir = Path(os.environ["MOXI_REMOVALPROBE_DIR"])
    from moxi_services import api

    seen = api.service(service_id)
    with open(probe_dir / "calls.log", "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%H:%M:%S')} {service_id} service()={seen!r}\n")
    if (probe_dir / "refuse").exists():
        raise Refused("the probe refuses while its refuse file stands",
                      f"remove {probe_dir / 'refuse'}, then moxi services remove "
                      f"{service_id.partition('/')[2]}")
```

Commands, from the worktree at this branch's tip, with `S` the build's scratch folder, a Moxi home of its own (so its units
carry that home's tag) and the variables the brief names (`PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring`,
`MOXI_USAGE_STATE_HOME` and `CLAUDE_CONFIG_DIR` unset). How HOME and the XDG folders are set so that the real user manager
runs the tagged unit is the live harness's, as for other live checks; it is not settled here.
```sh
export MOXI_HOME=$S/live/moxi-home MOXI_ANCHOR_HOME=$S/live/anchor MOXI_REMOVALPROBE_DIR=$S/live/probe
mkdir -p "$MOXI_HOME" "$MOXI_ANCHOR_HOME" "$MOXI_REMOVALPROBE_DIR"
uv venv "$S/live/venv" --python 3.12
uv pip install --python "$S/live/venv" ./packages/moxi ./packages/services "$S/live/probe-src"   # the package above
M="$S/live/venv/bin/moxi"
"$M" install services
"$M" services add probe --cwd "$S/live" -- "$S/live/venv/bin/python" -m http.server 0 --bind 127.0.0.1
"$M" services start probe ; "$M" services show probe
touch "$MOXI_REMOVALPROBE_DIR/refuse"
"$M" services remove probe ; echo "exit $?"     # 3, "removalprobe refused: ...", "services/probe is left as it was"
"$M" services show probe                         # still there, not "remove not finished", its unit in place
rm "$MOXI_REMOVALPROBE_DIR/refuse"
"$M" services remove probe ; echo "exit $?"     # 0, "services/probe removed"
cat "$MOXI_REMOVALPROBE_DIR/calls.log"           # two calls, each with service()=None
"$M" services list                               # no probe; its tagged unit gone from the user manager
"$M" uninstall services
```
On macOS the same, over `ssh mac-1` in `~/moxi-work/<job id>`. Windows is part of B3's live round.

## Decisions the design left open

1. **`runs` as `Runs(command, cwd)`**, each escaped, `cwd` None when none; an adopted unit's several commands joined with
   `; `; `?` when its definition can't be read or it is of another system. Minor; forecloses nothing (B3 prints
   "It runs: {command}, in {cwd}").
2. **`service()` takes `web` or `services/web`**; any other module's id gives None. Minor.
3. **A store that can't be read raises** `ServicesError` (`Unreadable`, `TooNew`, `Busy`) rather than giving None, so a
   caller tells "can't be read" from "none", which tunnel's orphan read needs (section 3, "In tunnel"). Minor; B3 relies on it.
4. **What a listener raises:** any `Exception`; its `reason` and `fix` attributes, else its text. Always exit 3. A listener
   that can't be loaded gives the fix `moxi install <module>`. Its target is a module with `on_remove`, as `moxi.projects`
   names a module. Minor.
5. **`_wrap_refused`'s mark is left as it is.** It marks a row whose drop-in could not be taken away after a failed adopt,
   so `remove` can retry; that is no removal the person asked for, and no listener is called there: the add ran under the
   core lock throughout and tunnel's add reads the service again under the core lock, so nothing can have been made for that
   row. The later `remove` treats it as an earlier run's mark: it calls the listeners, and a refusal keeps the mark. Minor.
6. **An uninstall of services** runs its listeners for what it removes today, the wrapped Linux timers; it does not start
   removing other adopted rows. The teardown runs under the uninstall's own hold of the core lock, which a nested take in the
   listener joins (`moxi.files.lock(nested=True)`); services itself holds nothing there. Section 3's table says tunnel takes
   an adopted service's address off when services is uninstalled: that is B3's orphan read, not a call from services.
   Major for the lead to confirm; forecloses nothing.
7. **A stop** is anything that isn't an `Exception` (`KeyboardInterrupt`, `SystemExit`, the process dying): it leaves the
   mark. Minor.
8. **A refused removal of a written row applies its unit again** only where a unit can exist here (`_no_unit_here` is None);
   a failure of that apply is a line, and the refusal stays exit 3 with the listener's fix. Minor.

No switch was added; no deploy step.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, 802M, 38283 files outside `.git`. Its clone time can't be told. Files
  read: `notes/designs/tunnel-own-servers/cloud-prompt-b2.md`, `brief-b2-build-1.md`, `note-b2.md`, `lead-notes.md`, `design.md`
  (sections 1 to 3, 7 and the data block), the headings of `base-b2-1.md` (the commission and a copy of the design), and
  `notes/designs/ui-page-connector/b5-live-2.md` (a grep hit, read for what a tag of its own is). Files sent to that were not
  there: none (the lead-notes anchors #v4-recheck and #v7-recheck are sections of `lead-notes.md`, read).
- **Not done here that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store here;
  - Windows and macOS test runs (mini-2, mac-1) and `moxi remote run`;
  - Firefox and WebKit browser runs, a render set and a look at a render's picture;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry `[skip ci]` and no trailers;
  - skills (module-shaping, commit): read CONTRIBUTING.md instead. Without module-shaping I kept the public surface to one
    `api` module at interface 1 and one group, documented in the module's docstring and the README, the way cache's and
    slots' `api` do.
- **Installed or worked around:** the base commit was missing from the shallow clone (the ci/ ref is gone);
  `git fetch --unshallow origin` brought it (about 1 minute). uv's native TLS, the `checker` user, uv and the CA bundle
  copied, tini from apt (about 1 minute, in the background). Playwright asked for Chromium revision 1248; the preinstalled
  1243 was linked under that name in `/home/checker/.cache/ms-playwright` (under a minute). `moxi-dev check --only names`
  rebuilt the workspace's packages each time the checkout's owner changed (about 1 to 2 minutes each).
- **Times (UTC, 2026-12-31):** first command 01:45:29; last push at the report's commit, about 02:25. The sandbox's clock
  ran slow against the work done (a 80 s suite moved it about 20 s), so the wall time it shows is short; of it, test and
  check runs were most: three plain suites at about 80 s each, the browser parts at 321 s and 119 s, `--static` at 192 s
  and lint at about 45 s.
- **Tokens** (this session's transcript, `/root/.claude/projects/-home-user/<session>.jsonl`, summed once per message id,
  at 02:23:44 UTC): input 194, cache read 14,190,988, cache creation 169,997, output 52,548; 103 requests.

## Hand-in

state: done
left: none
owed: services' tests on Windows and macOS: `uv run --locked python -m pytest packages/services -n 2` and `uv run --locked python -m pytest packages/services -m browser -n 2` on mini-2 and mac-1
owed: services' browser tests in Firefox and WebKit, as the lead's computer runs them for services
owed: the live run of section 7 for B2 on katana and mac-1, with the listener and the commands above
owed: `moxi rounds check moxi/tunnel-own-servers B2 --wait` at the tip, by the lead or the queue

S1, S2 and S3 are built and pushed in 56a6d2b20, fb2642cb9 and cf1c502bd on `claude/cloud-build-tos-b2`; nothing is left
uncommitted. Decision 6 (an uninstall of services and adopted rows) wants the lead's word before B3 leans on it. The
brief says the builder finishes; here the lead queues the finish.

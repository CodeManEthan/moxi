# B1 build report: an agent's write of a timer with no switch, on the operator's approval

Branch `claude/cloud-build-uoa-b1`, base `d19ec98dafc193edccc01f9bc73f50f4f78b837a`.
One slice, built. Written by a cloud session in place of `b1-build.md`.

## Slice 1 (B1): the one fix

### Commits

- `8e6ffbbb319add62a1d1ebbda1f9659da727a61a` services: write a module's timer with no
  switch on the operator's approval
- `05064bbaac72a1385943f5f2d2230dd023cb7e52` services, moxi: say the approved write of a
  timer with no switch in the changelogs. A second commit because I read CONTRIBUTING's
  CHANGELOG rule only after the first was pushed, and a pushed commit is not amended.
  It holds the two CHANGELOG lines and nothing else.

Ten files in the first commit, two in the second: under the brief's stop of about 15,
and no new mechanism.

### How each part works today (at the base)

- `packages/moxi/src/moxi/_install_person.py`: who counts as a person for the questions
  of an install. `moxi install` takes `moxi.terminal.person()` once, of itself, and hands
  the answer to each settle child in `MOXI_INSTALL_PERSON` (`hand_over`). The child takes
  it out of its environment as it adopts the core lock claim and keeps a yes only where
  the claim checked (`take`). `person()` in a settle child is True only for a kept yes
  and where the child finds for itself terminals on both standard streams, no agent
  harness above it, and a typed `moxi install` as the process that started it
  (`_walk.under_typed_install`). The variable and the claim never make a person by
  themselves. A yes to a `--units-only` question is recorded as the person's
  (`_settle._mark_person` -> `units._written.mark_person`: `"person": true` on the row of
  `unit-writes.json`, for that exact declaration digest), and services counts it as the
  operator's approval of a switched timer (`approvals.install_yes`).
- `install.py`: `--units-only` installs nothing. `_units_only` checks the module is
  present, takes the core lock and runs `python -m moxi._settle MODULE --units-only` as a
  child (`run_units`), handing over `self.person`. Exit 0, 1 for a failed unit, 3 when a
  timer was held.
- `_settle.py`: `units_only` runs step 3 alone. `_units` plans (`units.plan`), decides
  each timer in `_decide`, and applies with `cleared`, the set of timers it cleared by
  name. A timer `add` or `change` with no switch is asked about at the keyboard
  (`[Y/n]`); a yes marks the person and clears it. With nobody at the keyboard it is
  held: nothing written, one line (`_held_line`), exit 3. At the base that line for a
  timer with no switch was always "ask the operator to run `moxi install MODULE
  --units-only` in their own terminal", services installed or not.
- `packages/moxi/src/moxi/units/`: `plan(module, only=...)` gives one `UnitChange` per
  unit; `apply(changes, cleared=...)` writes a timer `add` or `change` only when its name
  is in `cleared` (given one), under the core lock, through the system's backend
  (systemd, launchd, Task Scheduler). `_written` keeps the last text written per unit and
  the person mark.
- services `acts.py`: `enable` goes to `_switch_body`. A row `approvals.applies` to (a
  user timer or daemon, a module row with a switch) takes the approval rule: the person's
  turn-on acts at once and records an approval (`_person_on`); any other run needs a
  standing approval of the row's digest now, else a request and the refusal
  (`_other_on`). Any other row went straight to `_switch_row`, and for a module row with
  no switch `_switch_module` refused: "declares no switch, so it has no on and off of its
  own" (about line 976 at the base). `approve` and `decline` are the person's alone.
- services `approvals.py`: the approval road. A request per row with a two-word code, a
  digest of what the row runs and when, and a block. An approval is given at the
  operator's terminal (`moxi services approve`), on the services page with the person
  mark, by a comms message (`enable --approved comms:<id>`), by a prompt typed to the
  asking Claude session, or through the launcher's door. All of it was keyed to rows with
  an on and off; a module timer with no switch had no digest of its own and no state.

### What was built

**services** (`acts.py`, `approvals.py`):

- `approvals.writes(row)`: a module's timer with no switch, of any module but services'
  own. What an approval covers there is the write of its unit.
- `approvals._write_digest`: the digest and block of that one timer's declaration (form
  `write`, the row's id, the declaration digest). It holds nothing of any other unit, so
  it differs per timer and per module, and from every turn-on digest. The block ends with
  a line that says what is approved is a write.
- `acts._write_on`: `enable` of such a row while the core's plan would `add` or `change`
  its unit. Under the core lock it reads the row, the plan and the digest. The person's
  own run writes at once and records the approval. Any other run writes only on a
  standing approval of that digest (a comms message read as one first with `--approved`);
  without one it records a request and prints the refusal with the block, the code and
  the ways. A standing approval of another digest is ended as changed. A live decline of
  the same digest refuses with the decline's words.
- `acts._write_unit`: the write itself, through the core's public writer:
  `units.plan(module, only=[name])`, that timer's change alone, `units.apply(...,
  cleared={unit})`. Nothing else of the module is planned or written.
- The approval is used once: the write marks who used it and ends it
  (`ENDED_WRITTEN = "its unit was written"`). The ledger keeps the ended row: who gave it,
  by which way, the pointer, who used it and when.
- `approve` and `decline` take such a row while its unit is unwritten
  (`_approvable`); `approve` writes nothing and says which command writes.
- `state_of` gives such a row a state only while the ledger holds something of it
  (waiting, approved, changed, declined), so `show`, `list` and the page draw the ask.
  With nothing on record it is None, as before.
- A timer whose unit is as declared is refused exactly as before ("declares no switch"),
  for everyone; an ask left open then ends. `disable` is unchanged.

**core** (`_settle.py`): `_held_line` for a timer with no switch, when services is
installed and the write would not replace another program's file, reads:

    demo/tick would run as changed. Run `moxi services enable demo/tick`, which asks the
    operator's approval and then writes it, or ask the operator to run `moxi install demo
    --units-only` in their own terminal.

Nothing else of the core changed: who is a person, what `--units-only` writes, and its
exit codes are as they were.

**Docs**: the two READMEs, `cli.py`'s and `acts.py`'s module docs, `approvals.py`'s
module doc, and a CHANGELOG line in each package.

**Tests**: `packages/services/tests/test_write_approval.py` (new, 29 tests), one test
in `test_page_act.py`, three in `packages/moxi/tests/test_settle.py` in place of the
one that pinned the old line. `tests/fake_units.py` (the test kit's stand-in writer)
now plans another module's units from its real declarations and takes `cleared`.

### Tests and checks, with results

All run as the non-root test user, from the repository's root, one run at a time, `-n 2`.

| run | result |
| --- | --- |
| `packages/services/tests` whole, plain | 2209 passed, 1 skipped (before the page test and the test file's last edits; see the next row) |
| `test_page_act.py` + `test_write_approval.py` + `test_approvals.py` + `test_prompt_approval.py` + `test_asking.py` + `test_watch_ask.py` + `test_acts.py`, at the final code | 624 passed |
| `packages/services/tests -m browser`, Chromium | 217 passed in 434 s |
| `packages/moxi/tests` whole, plain | 8070 passed, 205 skipped, 12 failed |
| `packages/moxi/tests/test_settle.py` | 247 passed |
| `packages/moxi/tests/test_install_person.py` | 40 passed, 10 failed |
| `packages/moxi/tests/test_units_*.py` (21 files) | 1259 passed, 25 skipped |
| `packages/moxi/tests -m browser` | none: the core has no browser test |
| the new tests five times (`test_page_act.py` + `test_write_approval.py`, `-k "write or scribe or no_switch or approv"`) | 51 passed, each of 5 |
| `moxi-dev check --only names packages/services packages/moxi` | exit 0 |
| `ruff check` on the touched files | one finding in the test kit (a positional bool), fixed; clean |
| `moxi-dev check --static` | exit 0 (run twice: before the first commit and with the CHANGELOG lines) |
| `moxi-dev check --only lint packages/services packages/moxi` | sync pass, lint pass, exit 0 |

**The 12 red tests are red at the base as well.** They are
`test_install_person.py` (10: `test_replace_and_units_only_ask_nobody_under_an_agent`,
seven cases of `test_a_shell_line_never_leaves_a_person_s_yes_on_a_timer`,
`test_an_install_whose_python_goes_while_it_runs_asks_its_person[removed]`,
`test_units_only_asks_before_a_changed_timer_runs_and_keeps_the_yes`) and
`test_terminal_walk.py` (2: `test_live_a_run_whose_starter_ended_is_not_a_persons`, both
cases). I stashed the whole change, ran those two files at
`d19ec98`, and got the same 12 failed, 461 passed. They drive a real `moxi install` at
a terminal of the test's own and need what this sandbox does not give; none reads the
line this build changed. So `test_install_person.py` is not green here, and I cannot
say from here that it is green with the change on the lead's computer: that run is owed.

The whole services suite was run once before two test-only edits (the page test, and
expectations in the new file). I did not run the whole suite again after them, since no
shipped code changed in between; the changed test files were run at the final code.

### What the next slice must know

There is no next slice. For whoever reads on:

- The approved write runs through `moxi services enable MODULE/TIMER`, not through a
  second run of `moxi install MODULE --units-only`. See the first decision.
- `approvals.read_digest` of a module timer with no switch now gives its own write
  digest, where before it gave a digest of every no-switch unit of the module that
  nothing used.

## Decisions the fix left open

1. **Where the write sits. Weight: major.** The fix allowed "the core alone" or "a link
   services offers the core". I built neither as worded: the change sits in services,
   which calls the core's public writer (`units.plan`, `units.apply` with `cleared`), as
   it already does for its own rows; the core changed one line of text. Why: services
   declares no interface and no API today (`INTERFACES = frozenset()`, `API = None`), so a
   link would have been new public surface with its contract; and every way to approve
   that exists (`approve`, the page, `--approved comms:<id>`, the typed prompt) already
   ends in "run `moxi services enable ID` again", so the road was whole once `enable`
   could do the write. The core reads nothing of services but `modules.present`, as it
   did. **What this means in use: an agent's `moxi install MODULE --units-only` is still
   refused even after the operator approved; the line it prints names `moxi services
   enable MODULE/TIMER`, and that command writes.** If the lead wants the units-only run
   itself to go through on a standing approval, that needs the link (an interface on
   services the settle child loads by name). It forecloses nothing: the approval's
   record and digest would serve such a link as they are.
2. **The approval is used by one write. Weight: medium.** A turn-on's approval stands
   while the row is unchanged; I ended this one at the write, so an old yes can't write
   the timer again after it was removed. Forecloses nothing.
3. **The operator's own `moxi services enable` of such a timer now writes it. Weight:
   minor.** Before, it was refused for everyone. It is the same rule a turn-on has (the
   person acts at once), and the person could already write it with `--units-only`.
4. **The launcher's door is not asked. Weight: minor.** A refused turn-on also asks
   through the launcher where it is installed; this write does not, and `--request RID`
   finds no yes for it. The fix named code words, the terminal and the page. Leaving it
   out forecloses nothing.
5. **Left to the operator alone, as before:** a write that would replace another
   program's file (`--replace`); services' own module rows; every timer when services
   is not installed. Daemons are untouched. A timer with a switch keeps its road and its
   switch.
6. **The held line names both ways. Weight: minor.** With a services older than this
   change installed beside a newer core, `enable` still refuses; the operator's own run,
   named beside it, stays true.
7. **No render test added.** No page file (`web/`, `page.py`, `pagehandlers.py`)
   changed. That the page draws the ask and that a marked press approves it is shown by
   a test of the page server, not by a browser test or a picture.
8. **Without the skills.** The commit skill and the module-shaping skill are not here.
   I read CONTRIBUTING.md and followed its naming and CHANGELOG rules; the commits carry
   no trailer and no Commit-Check line, and end with `[skip ci]`. I added no public
   surface a module's API exports: `writes` and `WRITE_LINE` are names of services'
   internal `approvals` module, added to its sorted `__all__`.

No switch (a setting off by default, or a step after landing) was added. No deploy
step.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the checkout: 725M, 34,786 files
outside `.git` (34,819 with it). How long its clone took I can't tell: its `.git` files
carry stamps from 08:38:49 to 08:38:52 UTC, the end of it. Read, all in
`notes/designs/listed-fixes-units-only-install-approval-road/`: `cloud-prompt-b1.md`,
`brief-b1-build-1.md`, `base-b1-1.md`, `the-fix.md`, `round-note.md`, `slices-b1.txt`,
`lead-notes.md`, `queue-uoa-b1-vb1.md` (its first 150 lines; the check's brief, read to
know what the check will ask). Sent to and not there: `design.md` (the brief says to
read "the frozen design" and its entry for the stage; the folder has none, and the
brief's own slice names `the-fix.md` as the scope, so I went on with that); `b1-build.md`
and earlier stages' build reports (none exist: first stage). Nothing in the copy was
changed.

**The base.** `refs/heads/ci/queue-a1b34f74b9e9-1098` was gone;
`refs/heads/ci/queue-d19ec98dafc1-1097` fetched and held the commit.

**What this session could not do that a builder on the lead's computer does:**

- The rounds commands (claim, next, check, merge-target, finish, switch): none run.
- The test machines: no Windows and no macOS run; no Firefox or WebKit; no render set.
- The commit step: no `moxi repo rules`, so no Commit-Check line.
- Skills: none of the brief's is here (see decision 8).
- The terminal tests of `test_install_person.py` and `test_terminal_walk.py` do not
  pass here, at the base or with the change.

**Installed or worked around** (each under a minute unless said):

- `native-tls = true` in `/etc/uv/uv.toml`; the `checker` user; uv and the CA bundle
  copied; tini from apt (about 20 s).
- The first `uv run` built the environment (seconds); each `chown` of the checkout made
  uv rebuild the workspace packages (a few seconds each time).
- Chromium: Playwright asks for revision 1248 and the sandbox has 1243; linked
  `chromium-1248` and `chromium_headless_shell-1248` to the 1243 folders under
  `/home/checker/.cache/ms-playwright`. The browser tests passed on it.
- Runs over a few minutes were started detached with their log under `/home/checker`
  and waited on. Nothing of mine is running.

**Times (UTC).** First command 08:38:54. First push 09:09:45, second 09:13:28; the
report's push is after this file is written, about 09:15. Of about 36 minutes of wall
time, about 21 were test and check runs (the core suite 279 s, services' browser tests
434 s, the static check twice at about 180 s, the rest in shorter runs).

**Tokens.** From this session's transcript
(`/root/.claude/projects/-home-user/`, the one `.jsonl`), summed once per message id at
09:13:30 UTC: input_tokens 145; cache_read_input_tokens 13,736,594;
cache_creation_input_tokens 230,812; output_tokens 64,728; 76 requests. The requests
after that moment (this report and its push) are not in the figures.

## Hand-in

state: done

where: services, not the core and not a link: `moxi services enable MODULE/TIMER` does the write for a module's timer with no switch, in `packages/services/src/moxi_services/acts.py` (`_write_on`, `_write_unit`) on the approval road of `approvals.py` (`writes`, `_write_digest`), by calling the core's public writer (`units.plan`, `units.apply` with `cleared`); the core's one change is the text of `_settle._held_line`, which names that command when `modules.present("services")`. Why: services offers no interface today, so a link would be new public surface, and every existing way to approve already ends in running `enable` again. The core imports and loads nothing of services and installs and runs without it; an agent's `--units-only` run itself is still refused after an approval (decision 1).

refused: an agent's ask with no approval is refused, nothing written, a request recorded and the ways named: `test_an_agents_ask_with_no_approval_is_refused_and_names_the_ways`, `test_asking_twice_keeps_one_request_and_writes_nothing`, `test_a_call_that_names_no_caller_is_no_person` (services, `test_write_approval.py`) and `test_with_services_a_held_switchless_timer_names_the_approval_path` (core, `test_settle.py`); no agent approves its own ask: `test_an_agent_cannot_approve_or_decline_its_own_ask`, `test_the_code_said_by_the_agent_itself_approves_nothing`, `test_a_message_of_an_agents_own_approves_nothing` (three authors), and no approval stretches: `test_an_approval_of_one_timer_covers_no_other`, `test_an_approval_of_a_turn_on_is_no_approval_of_a_write`, `test_an_approval_is_used_by_one_write`, `test_a_declaration_changed_since_the_approval_is_asked_again`. Every approval in these tests is recorded as a made-up person's ("Robin Example") or as the test's stand-in operator.

proof: `test_install_person.py` 40 passed, 10 failed, the same 10 failed at the base `d19ec98` in this sandbox; the 21 `test_units_*.py` files 1259 passed, 25 skipped, 0 failed; services' approval tests whole (`test_approvals.py`, `test_prompt_approval.py`, `test_asking.py`, `test_watch_ask.py`, `test_write_approval.py`, with `test_page_act.py` and `test_acts.py`) 624 passed, 0 failed; services' whole suite 2209 passed, 1 skipped; services' browser tests in Chromium 217 passed. No unit was written outside pytest: no `moxi install`, `moxi services`, `systemctl`, `launchctl` or `schtasks` was run by hand, and the services tests write through the test kit's stand-in writer.

left: none

owed: `test_install_person.py` and `test_terminal_walk.py` on the lead's computer, where their terminal tests pass at the base: `uv run --locked python -m pytest packages/moxi/tests/test_install_person.py packages/moxi/tests/test_terminal_walk.py -n 2 -q`

owed: the changed test files on Windows (mini-2), services: `uv run --locked --all-packages pytest packages/services/tests/test_write_approval.py packages/services/tests/test_page_act.py -n 2 -q -p no:cacheprovider`

owed: the changed test files on Windows (mini-2), core: `uv run --locked --all-packages pytest packages/moxi/tests/test_settle.py -n 2 -q -p no:cacheprovider`

owed: the changed test files on macOS (mac-1), services: `uv run --locked --all-packages pytest packages/services/tests/test_write_approval.py packages/services/tests/test_page_act.py -n 4 -q -p no:cacheprovider`

owed: the changed test files on macOS (mac-1), core: `uv run --locked --all-packages pytest packages/moxi/tests/test_settle.py -n 4 -q -p no:cacheprovider`

owed: services' browser tests in Firefox and WebKit, not made here: `uv run --locked python -m pytest packages/services/tests -m browser -n 2 -q` with the suite's browser set to each

owed: a render set and a look at its pictures, not made here; no page file changed, so no new render test: `uv run --locked python -m pytest packages/services/tests -m render -q`

owed: the round's check (`moxi rounds check ROUND B1 --wait`), which the lead or the queue sends; no rounds command was run here

The build is one slice and it is in, in commits `8e6ffbb` and `05064bb` on
`claude/cloud-build-uoa-b1`. The one thing I would have the lead read before the check
is decision 1: the write is reached through `moxi services enable`, and the units-only
command only names it. The exact flags for the Firefox, WebKit and render runs are the
lead's computer's own; I give the plain commands and did not try them.

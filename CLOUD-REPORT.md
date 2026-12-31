# B1 build: refused calls get a limit of their own

Built in a cloud session on branch `claude/cloud-build-rcl-b1`, from base
37e9325fad49866a9392a11d4d711753af851240. One slice.

## Slice 1: the count of refused calls and its bound

Commit: f7ff49bfe `turns: refused calls get a limit of their own`.

### What it built

- `packages/turns/src/moxi_turns/run_limit.py`: a second per-turn count, `_refused`,
  beside `_counts`, keyed the same way (`_turn_key`: session and turn start), kept to
  `_KEPT` turns, under the same `_lock`, cleared by `_reset`. Each entry holds the count
  and the `tool_use_id`s already counted. New: `refuse(call)` (count a call another
  guard refused), `refused_bound(stamp)` (the calls limit, never under
  `REFUSED_FLOOR` = 5; 0 with no calls limit), `REFUSED` = `run limit reached ({refused}
  calls refused in this turn): finish now`. `judge` and `admit` share one helper,
  `_reached`, which refuses with `REFUSAL` past the calls or seconds bound (as before)
  and else with `REFUSED` at the refused bound; both still `_mark` the session.
  `calls_spent` is also true at the refused bound (it feeds the endpoint's
  `_limit_reached`, the report's search, and the restart line: after that bound a steer
  that restarts the seconds admits no call either). The module docstring says the rule.
- `packages/turns/src/moxi_turns/guards/run.py` (`GuardRunner._answer`, at the call
  step): when the run-limit guard judged the call cleanly and admitted it, but another
  guard refused it, `run_limit.refuse(call)` counts it; when the run-limit guard itself
  refused, its reason is the answer (see decision 1); else `admit` as before. `ask` takes
  `refused=`: the reason a harness's own runner already refused the call with, which
  stands as the call's refusal ahead of any other and is counted by the same path.
- `packages/turns/src/moxi_turns/claude_endpoint.py`: `refused_of(body, step)` reads the
  optional `refused` of an `/ask/guard` body at the call step; both `/ask/guard` handlers
  there (the full endpoint and the host's run endpoint) pass it on.
  `pi_endpoint.py` does the same. `claude_leg.py` states the field.
- Claude's runner (`claude/moxi-turns/hooks/register.ts`): a call the runner refuses by
  its own copy of the table (a data-only entry, an entry broken with `on_error` deny,
  the tool-list stand-in, a fact's stand-in), in a session stamped with a run limit whose
  good table holds a `turns.run-limit` judge entry covering the call, makes one
  `/ask/guard` trip naming that entry alone with `refused`: the endpoint counts it and
  answers the words to finish at the bound, which then replace the runner's reason; a
  failed trip keeps the runner's own reason. The run-limit stand-in's own refusal
  (`NO_RUN_LIMIT_DENY`) sends none. New export `runLimitCounter`. The catch (1 s grace)
  makes no trip, as before.
- Pi's extension (`pi-extension/moxi-turns.ts`): the same for a data-only or broken-deny
  refusal while a `turns.run-limit` judge entry covers the call (the table holds that
  entry only in a stamped session, by its `sessions` function).
- Docs: turns' README (the run-limit guard), launcher's README ("Run limits": the
  sentence that such a child isn't bounded is replaced), the help (`doc`) of
  `run_limit_calls` in `catalog/launcher.toml`, both changelogs. `git grep` found no
  other copy of the old sentence and no generated file carrying the help text.

### Which refusals count

By "a call of the turn that a guard refused before the bound, whichever guard it was":

- a guard's deny (judge) — counts;
- a data-only entry's deny — counts (through the GuardRunner where it decides it;
  through `refused` where Claude's runner or Pi's extension decides it);
- a guard that failed with `on_error = "deny"`, including a judge whose module didn't
  load, and a guard's timeout (`STILL_JUDGING` / "took longer than") — counts, as long
  as the run-limit guard itself judged the call cleanly;
- the tool list (session's, and a fork's own list) — counts;
- the cover stand-ins (removal, no-nested-agents, ask-step facts) and the tool-list
  stand-in in Claude's runner — count, through `refused`;
- the run limit's own refusals (`REFUSAL`, `REFUSED`, `BAD_STAMP`, `NO_TURN`, the
  stand-in `NO_GUARD` in Python and `NO_RUN_LIMIT_DENY` in the runner) — don't count;
- a call at the ask step — doesn't count (only the call step calls `refuse`);
- the reporting child's listed `moxi turns report` command — doesn't count.
- A call the run-limit guard did not judge cleanly (it broke or timed out itself) is not
  counted: the run limit can't vouch for it.
- Not counted, by where they are decided: refusals in the Claude runner's catch path
  (no trip there), refusals the runner makes when its trip to the endpoint fails (the
  endpoint can't be told), and data-only refusals decided in Python by the ACP host and
  the guards-only ping before `GuardRunner.ask` (see questions). Launcher refuses run
  limits on those paths today (`run-limit-unreachable`).

### A call judged twice

A call is named by its `tool_use_id`; a refused call is counted once per id per turn.
Claude: the permission ask after the tool hook is the ask step, which never counts; the
runner's `/ask/guard` trips are not retried (only `/report` is). Pi: one `tool_call` a
call, each nested one with its own id. A call with no `tool_use_id` counts each time it
is refused: see question 1.

### Tests

New `packages/turns/tests/test_run_limit_refused.py` (13 tests), one or more per point
of the done_when:

- at the bound the next call is refused with the words to finish and the report command
  runs: `test_at_the_bound_every_call_is_refused_and_marked_but_the_report_command_runs`,
  `test_the_call_that_reaches_the_bound_keeps_its_guards_reason`;
- under it nothing changes: `test_under_the_bound_nothing_changes`;
- limits of 3 and 20 give bounds of 5 and 20:
  `test_the_bound_is_the_calls_limit_and_never_under_five`;
- a new turn starts at zero and a steer doesn't:
  `test_a_new_turn_starts_at_zero_and_a_steer_does_not`;
- with no call limit nothing counts: `test_with_no_calls_limit_nothing_counts`,
  `test_with_no_calls_limit_the_runner_counts_nothing`;
- the run limit's own refusals and the ask step don't count:
  `test_the_run_limits_own_refusals_and_the_ask_step_do_not_count`,
  `test_the_listed_report_command_counts_no_refusal`;
- a call judged twice counts once: `test_a_call_judged_twice_counts_once`;
- refused calls still don't use up the call limit:
  `test_refused_calls_do_not_use_up_the_calls_limit`;
- every kind of refusal counts: `test_every_guard_that_refuses_counts`;
- the leg field: `test_the_leg_carries_the_runners_refusal_only_at_the_call_step`.

With the source at the base (tests kept), 12 of the 13 fail; the one that passes at the
base is `test_with_no_calls_limit_the_runner_counts_nothing`, which pins that nothing
changes there.

Pi: `test_pi_extension.py::test_a_call_refused_here_is_told_to_the_run_limit_whose_words_replace_its_reason`
(fails with the base extension, passes now). Claude's runner: a new `describe` in
`claude/moxi-turns/tests/guards.test.ts` (5 tests: `runLimitCounter`; a data-only refusal
told with `refused` and the endpoint's words replacing it; a failed trip keeps the
reason; an unstamped session tells none; the run-limit stand-in's refusal tells none).
These run only under `claude plugin test`, which needs Claude Code: owed (below). Here
they were only parsed (`bun build --no-bundle`, ok).

Changed: `test_limit_restart.py`, whose fake guard runner's `ask` now takes the new
keyword.

Runs here (Linux, 4 cores, as user `checker`):

- targeted turns run (run-limit, guard runner, restart, Pi extension, Claude plugin
  files, Claude endpoint and leg tests), `-n 2`: 1343 passed, 10 skipped, 2 failed
  before the fix to `test_limit_restart.py`'s fake; that file again: 22 passed;
- `test_run_limit_refused.py`: 13 passed; Pi's new case: 1 passed;
- launcher `test_run_limit.py test_tick_run_limit.py test_catalog.py
  test_catalog_panel.py`, `-n 2`: 447 passed;
- turns' whole suite, `-n 2`: 8270 passed, 45 skipped, 730 s (its plain run deselects `browser` and `slow`); `-m browser` in Chromium: 86 passed, 146 s;
- launcher's whole suite: 15127 passed, 14 skipped, 858 s (launcher changed only in its README, changelog and the help text in `catalog/launcher.toml`);
- launcher's browser tests in Chromium: 607 passed in two parts by file (372 in 1318 s, 235 in 712 s), `-n 2`; `--collect-only -m browser` counts 607, so the parts covered all of them;
- `moxi-dev check --only names packages/turns packages/launcher`: pass;
- `moxi-dev check --only lint packages/turns packages/launcher`: pass (import rules
  kept, deptry clean);
- `moxi-dev check --static` (local `main` pointed at the base for the run, then put
  back): exit 0, every step pass;
- `ruff check` on the touched Python: pass.

### What the next slice must know

There is no next slice in this stage.

## Decisions the design left open

1. **A run limit's refusal comes before another guard's.** Before, the answer's reason
   was the first refusing guard in table order, and `turns.tool-list` sits before
   `turns.run-limit`. A child refused again and again by its tool list would then never
   read the words to finish, which the rule's point 3 requires. So when the run-limit
   guard refuses a call, its reason is the answer, also at the other two bounds and for
   `BAD_STAMP`/`NO_TURN`. Weight: small; it changes which reason a call refused by two
   guards reads. Forecloses nothing.
2. **The harness runners tell the endpoint with a field on `/ask/guard`**
   (`refused`), not a new route or a leg version: an older endpoint ignores the field
   and answers as before, and the runner keeps its own reason unless the answer denies.
   Weight: small, internal leg. Forecloses nothing.
3. **Pi's extension got the same rule** as Claude's runner: it keeps its own copy of the
   table and refuses data-only and broken-deny calls without a trip, and the run-limit
   guard covers Pi. Weight: small. Forecloses nothing.
4. **`calls_spent` is true at the refused bound too**, so the endpoint's
   `_limit_reached` (no report search) and the steer's restart line (left out) treat it
   as the run limit reached. Weight: small; follows "at its bound the turn's run limit is
   reached". Forecloses nothing.
5. **A refused call the run-limit guard did not judge cleanly is not counted** (the
   guard broke or timed out on it). Weight: small.

## Questions

1. (fleet-lead) A harness that names no call: a call with no `tool_use_id` is counted
   each time it is refused, so where a harness asks about one call twice with no id,
   it counts twice. The ACP host (Grok) judges a call at the call step again at its
   permission request (`acp/host.py`, the request's `ToolCall` carries no
   `tool_use_id` and no `turn_started_at`); whether the request's `toolCallId` is the
   id its hook gave can't be told from here, so nothing was guessed. Run limits are
   refused on that path by the launcher today.
2. (fleet-lead) The ACP host and the guards-only ping decide a data-only refusal in
   Python before `GuardRunner.ask`, so such a refusal is not counted there. Launcher
   refuses run limits on both paths today; should they count once a run limit reaches
   them?

## Deploy steps for the lead

None: no setting, stamp, variable, config or migration. No switch.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the moxi checkout; 804M, 38,421
  files. Its clone time can't be told from here (it was there at the first command).
  Read: `notes/designs/refused-calls-limit/cloud-prompt-b1.md`, `brief-b1-build-1.md`,
  `base-b1-1.md`, `note-b1.md`, `design.md`, `lead-notes.md`, `round-note.md`,
  `slices-b1.txt`. Not read: `queue-rcl-b1-vb1.md` (the check's brief) and `versions/`.
  Sent to and not there: none. The brief also names b1-build.md (written here as this
  file), earlier stages' build reports (there are none: this is the only stage), the
  commit and module-shaping skills (not files of the copy), and comms messages, which
  are not files.
- Not done here that a builder on the lead's computer does:
  - the rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`):
    no round store; no switch was needed;
  - the test machines: no Windows (mini-2) or macOS (mac-1) runs, and no `moxi remote
    run`;
  - the commit step: no `moxi repo rules`, so no Commit-Check trailer; commits end with
    `[skip ci]` instead;
  - skills: no commit or module-shaping skill. Without module-shaping I kept the new
    public names in `run_limit` (`refuse`, `refused_bound`, `REFUSED`,
    `REFUSED_FLOOR`) beside the ones they extend and in its `__all__`, and put the
    harness-side helper (`refused_of`) in `claude_endpoint`, beside `guard_ask`, which
    Pi's endpoint already imports from there;
  - Claude Code's own plugin tests (`claude plugin test`), Firefox and WebKit runs, a
    render set.
- Installed or worked around:
  - `native-tls = true` in `/etc/uv/uv.toml`; the user `checker`; `uv` and the CA bundle
    copied for it; ownership of the checkout given back before each run: about 1 min;
  - `tini` from apt, in the background while I read: about 1 min, no wait;
  - Playwright wants Chromium revision 1248 and 1243 is installed: symlinked
    `/opt/pw-browsers/chromium-1243` and `chromium_headless_shell-1243` as `-1248`
    under `/home/checker/.cache/ms-playwright`: about 1 min;
  - `moxi-dev check --only` takes package paths, not names, and neither `--only` nor
    `--static` takes `--base`, and local `main` is far behind the base: for `--static`
    I pointed local `main` at the base for the run and put it back after (never
    pushed): about 3 min;
  - `uv run` re-synced the workspace while a background run used it; later runs used
    `--no-sync`: no cost seen.
- Times (UTC, 2026-12-31): first command 02:32:49; code pushed 02:47; last push 03:55 (this fix of the report; the report itself 03:54).
  Test and check runs took about 75 min of wall time (turns whole 12 min, turns browser
  2.5 min, launcher whole 14.5 min, launcher browser 34 min, static check 3 min,
  targeted runs about 3 min, lint and names under 1 min).
- Tokens, taken at 03:54 UTC from this session's transcript, once per message id:
  input 247, cache read 21,354,819, cache creation 192,625, output 62,708; 130
  requests.

## Hand-in

state: done
left: none
owed: Windows run (mini-2) of the changed tests: `uv run --locked python -m pytest -n 2 packages/turns/tests/test_run_limit_refused.py packages/turns/tests/test_run_limit.py packages/turns/tests/test_guard_run.py packages/turns/tests/test_limit_restart.py packages/turns/tests/test_pi_extension.py`
owed: macOS run (mac-1) of the same: `uv run --locked python -m pytest -n 2 packages/turns/tests/test_run_limit_refused.py packages/turns/tests/test_run_limit.py packages/turns/tests/test_guard_run.py packages/turns/tests/test_limit_restart.py packages/turns/tests/test_pi_extension.py`
owed: Claude's runner tests, including the new ones in `claude/moxi-turns/tests/guards.test.ts`, which need Claude Code: `uv run --locked python -m pytest -m slow packages/turns/tests/test_claude_plugins.py`
owed: launcher's browser tests in Firefox: `uv run --locked python -m pytest -n 2 -m browser --ui-browser firefox packages/launcher/tests`
owed: turns' browser tests in Firefox: `uv run --locked python -m pytest -n 2 -m browser --ui-browser firefox packages/turns/tests`
owed: WebKit runs where CI has them, and the render set: none of the touched pages changed, so no render test was added

The one slice is built and pushed in f7ff49bfe on `claude/cloud-build-rcl-b1`, with
turns' and launcher's whole suites, their Chromium browser tests, names, lint and the
static check passing here. Two questions on the design are above. The lead queues the
check and the finish.

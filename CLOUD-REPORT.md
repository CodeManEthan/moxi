# B1 build: the base half of a picture set counts as a look at the base

The build report of stage B1, written here in place of b1-build.md in the round's folder. Branch claude/cloud-build-rbh-b1, base f621d796121235551e8f5f9aa79fc283b11cc64b. One package touched, packages/rounds, plus one line in the repository's `.residue-allow`.

## S1: is_base_set counts the base half of a recorded run

Commit 977d64aac (`rounds: the base half of a picture set counts as a look at the base`).

### What it built

- `render_step.py`: a private `_at_base(event)` gives what a `render.ran` shot at the base. That is the event itself for an older run with `shot_at = "base"`, its `base_half` where the run holds one, else None. `is_base_set` reads that record with the same demands as before: `made_set` (exit 0, no problem, an index), pages listed, and the page not among the half's own `missing`. So an older base-only run still counts, a half that took no set shows nothing, and a half recorded before the finding was raised doesn't count, because `_before_unmet` keeps its `event["n"] > since` test. The module docstring's "What the older forms read" and "What comes next" paragraphs now say this.
- `verdicts.py`: the refusal in `_before_unmet` now names a way out that works, picked by how the finding was raised:
  - Raised by an older report with no `picture` (the fixes-usage-4 L6 case): "leave it open; or run moxi rounds render NAME Bn, which shoots its page at the tip and at the base, and list it again once the run is recorded". The verb does run then, because the set that serves the tip has no compare and `_old_before` holds the finding.
  - Raised with its `picture` (the current form): "leave it open, or list it again with before = true, its picture and the base file compare.json of the set at the report's head gives for it". Here the verb would shoot nothing, since that set serves the tip.
  - `_raised_before` takes `pictured=` to tell the two apart. A new private `_before_way` writes the fix line.
- Nothing else is loosened. A `no-action` finding still needs a `[[wait]]` that names it, and `before = true` still goes through `base_problem`.
- `CHANGELOG.md`: a new Unreleased entry. `README.md`: the render report's paragraph on old faults now says what counts as a base set and the two ways past the refusal. The paragraph on older runs at the base says the base half answers the same way.
- `.residue-allow`: one line for `packages/rounds/tests/test_render_step.py`'s `L1`. The verdict needs `L<n>` ids and the tag check refuses them in test files that have no allow line; test_verdict.py already had one.

### Other readers of `shot_at = "base"` in the package

- `render_step._old_before` (its `bases`) and `_answers` (the page-missing test): same fault. Both read only base-only runs, so a base half never answered an older report's `before` finding. Mended: both read `_at_base`, and `_answers` reads the half's own `missing`. `move`'s judge-the-base-run branch goes through `is_base_set` and now picks up a run whose half saw the page. `next` already sent such a run to the judge as the set that serves the tip, so what it says doesn't change (`test_an_older_reports_before_finding_takes_both_halves_at_the_same_tip` still passes unchanged).
- `next_step._set_pictures` (`base = shot_at == base`) and `_render`'s `newest_set(at=AT_BASE)`: not the same fault. They show an older base-only run's pictures whole, and a half's pictures are already shown beside the tip's through the compare. Left as they are.
- `stretches._pictured`, `is_empty_set`, `is_equal_set`, `newest_set` (tip), `cli._render` (`--at base` refusal), `cli` line 3414 (reads `base_half` already): not the same fault. Left as they are.

### Tests

New tests in packages/rounds/tests/test_verdict.py:
- `test_the_base_half_of_a_run_since_the_finding_was_raised_settles_it`: the fixture. It is red at the base and green now. It also checks that without a wait the refusal is only for the missing wait.
- `test_a_base_half_recorded_before_the_finding_was_raised_shows_nothing`
- `test_a_base_half_that_took_no_set_of_the_page_shows_nothing[exit|problem|no-index|no-pages|page-missing]`
- `test_a_pictured_finding_raised_before_is_let_through_by_the_way_it_is_told`: follows the pictured-form advice to the end. Red at the base, green now.

New test in packages/rounds/tests/test_render_step.py:
- `test_the_refusal_of_an_unshot_older_fault_names_a_run_that_lets_it_through`: follows the advice to the end through the real verb. An older set with no compare, a `before` finding of the older form, a refused re-check whose fix names `moxi rounds render ROUND B1`, the verb run (both halves), then the same re-check is recorded. At the base the second record is refused again; it is green now. `judged()` gained an `id_=` argument, because a verdict needs an `L<n>` id.

How the fixture was built: `notes/designs/fixes-usage-4/round.jsonl` is not in the notes copy. I built it from scope.md, the History in fixes-usage-4's round-note.md (its numbering matches the lines scope.md names: 14 render.ran, 19 the fold-first that raised L6, 31 the render.ran with the base half, 34 a fold-first after it), render-b1.md (L6 raised `before = true` with no picture on usage:prices), render-b1-3.md (the publishable re-check: L6 `no-action`, `before = false`, picture and base given, a wait naming it) and shots-B1-6481e1cdbfab-base.json (the base half listed usage:prices). Invented names: page `ledger:prices`, finding id `L1` (the tag check allows it in this file), merge base `m`*40. The fixture keeps 14, 19, a re-check left open at the new tip (26 and 34 in kind), the fix's commit, and 31. Its shape should be checked against the real round.jsonl once.

Runs (this sandbox, Linux, 4 cores, -n 2, as user checker):
- Baseline at f621d79: test_verdict.py and test_render_step.py, 218 passed.
- Red check: the new tests with the base's src: 3 failed (the fixture and the two follow-through tests), the guards passed.
- After the change: test_verdict.py and test_render_step.py, 227 passed (135 s).
- The whole rounds suite (non-browser), once: 13468 passed, 68 failed, 7 skipped, 1 error, in 2398 s. The 68 failures are all in test_rule.py (`moxi rounds: error: unrecognized arguments: Q1`). They are red at the base too: test_rule.py and test_connector_answer.py run at the base's tree gave 68 failed, 154 passed, and gave the same with this change. The error was `test_connector_answer.py::test_on_off_and_accept_on_the_wrong_item_and_a_second_answer_are_refused` at setup (`moxi projects set --notes-root` returned 3). It passes on a run of its own, so it is a flake of the full run under load. This run started before two edits that change no behaviour: the keyword-only `pictured` argument and the switch of the fixture's id to L1. The two touched files were run again after them (the 227 above).
- Browser tests of rounds in Chromium (`-m browser packages/rounds/tests`, -n 2, after the commit): 246 passed in 822 s. No page was changed, so no render test was added.
- Checks: `moxi-dev check --only names|refs|ruff|pronouns|machine|times|starts packages/rounds`: all pass. `--only lint packages/rounds`: pass (3 contracts kept, deptry clean). `moxi-dev check --static`: exit 0 (tags pass after the allow line). ruff on the four touched .py files: clean.
- No test I added waits on time, a process or a socket, so the five-repeat rule doesn't apply.

### What the next slice must know

There is no next slice. moxi/render-judge B10 changes render_step.py later. This change touches `is_base_set`, the new `_at_base` above it, `_old_before`, `_answers` and two docstring paragraphs, not the question's text or its `off` option.

## Decisions the scope left open

1. Which way the refusal names. The scope says only "a way out that works today". I named one way per form, chosen from the raising report's entry, because neither way works for both: the verb refuses while a set with a compare serves the tip. Weight: small, wording only, and it takes nothing away.
2. Mending `_old_before` and `_answers`: the same fault, as the lead's note allows. Weight: small. `next` may now name a run whose half saw the page as one for the judge, where before it waited for a base-only run that can no longer be made. Nothing is foreclosed.
3. `_at_base` is private; `is_base_set` stays the public question. No new public surface.
4. One `.residue-allow` line, a root file, which the scope didn't list. The alternative was to dodge the tag check by building the id from parts. Weight: small. It widens a `--with-dependents` pick, since that takes every package when a root file changes.
5. A flaw of mine: commit 977d64aac's message has no blank line between the subject and the body, so git reads the first paragraph as the subject. It is pushed and is not amended. The lead may reword it when landing, or let it stand.

No switch was added. There is no deploy step.

## The cloud session

- The notes copy was at /home/user/moxi-notes, beside the moxi checkout: 829M, 39379 files. I can't tell how long its clone took; it was there when the session started.
- Files of it I read: notes/designs/render-base-half/cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md (whole), note-b1.md, scope.md, lead-notes.md, round-note.md, slices-b1.txt. Also notes/designs/fixes-usage-4/round-note.md (History), render-b1.md (L6 and the block), render-b1-3.md (L6 and the wait), and the page list of shots-B1-6481e1cdbfab-base.json and its head.
- Named but not in the copy: notes/designs/fixes-usage-4/round.jsonl, named by note-b1.md and scope.md. I went on without it and built the fixture as described above. design.md is not there either, which the prompt expects: scope.md is the whole scope.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here;
  - the test machines: no Windows run (mini-2) and no macOS run (mac-1);
  - the commit step: `moxi repo rules` and its Commit-Check trailer. I committed plainly with `[skip ci]`;
  - the skills (commit, module-shaping): I read CONTRIBUTING.md instead. That led to the keyword-only boolean, a private helper rather than new public surface, and comments that say what the code does now;
  - Firefox and WebKit browser runs, and a render set.
- What I had to install or work around:
  - uv native-tls, the checker user, the CA bundle, and tini (apt, in the background): about 1 minute.
  - The Playwright Chromium symlink. Playwright asks for revision 1248 and /opt/pw-browsers holds 1243, so I symlinked both chromium and the headless shell: about 1 minute.
  - The first uv sync of the workspace: about 1 minute.
  - `moxi-dev check --static` refuses `--base`, so it ran against the local main.
  - Every `uv run` reinstalls the 29 workspace packages, so a check started during a test run may disturb that run.
- Times (UTC): first command 10:31:57, last push (this report) about 11:44. Test and check runs took about 70 minutes of the 72-minute wall time (much of it overlapped): the full suite 40 min, the static checks about 9 min, the browser part 14 min, the rest about 6 min.
- Token count, taken at 11:28:58Z from /root/.claude/projects/-home-user/9db79099-86a1-596c-afb4-1f6a2f85298f.jsonl, once per message id: input_tokens 194, cache_read_input_tokens 13426770, cache_creation_input_tokens 157075, output_tokens 42487, requests 103.

## Hand-in

state: done
left: none
owed: a Windows run of the rounds suites touched: `uv run --locked python -m pytest -n 2 packages/rounds/tests/test_verdict.py packages/rounds/tests/test_render_step.py` on mini-2
owed: a macOS run of the same: `uv run --locked python -m pytest -n 2 packages/rounds/tests/test_verdict.py packages/rounds/tests/test_render_step.py` on mac-1
owed: rounds' browser tests in Firefox and WebKit: `uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --browser firefox --browser webkit`
owed: `moxi rounds check moxi/render-base-half B1 --wait` at the tip, by the lead or the queue

S1 is built in 977d64aac and pushed. The fix is in `is_base_set`, which reads a run's base half, and in the refusal of `_before_unmet`, which names a way past that works for each form of finding. Both are tested to the end. test_rule.py's 68 failures are red at the base and not this build's. The fixture should be checked once against the real fixes-usage-4 round.jsonl, which the notes copy lacks.

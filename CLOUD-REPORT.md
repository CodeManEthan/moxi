# Build report: stage B1, the job runner in ui's page library

Branch `claude/cloud-build-upc-b1`, from base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
One slice, one commit. Built in a cloud session, not on the lead's computer; what that
changed is in "The cloud session" below.

## Slice 1: B1, the whole stage

**Commit** `8bb55cc6`, "ui: a job runner in the page library, as interface 5". It touches
the ui package alone.

**What it built**

- `packages/ui/src/moxi_ui/loopback/jobs.py` (new): the runner, built from
  `packages/services/src/moxi_services/jobs.py`. It imports only the standard library.
  - `Jobs(hold, *, name, keep=1024)`: one daemon thread, started with the first job,
    running jobs in the order they came. `hold` is the base's `busy`; each job holds the
    idle exit under the name `act` from `submit` until it ends. `name` is the thread's
    name and the logger's name.
  - `submit(job, act, ident, work, *, single=False)` returns `(record, queued)`. An id
    held for the same act and `ident` returns its record and queues nothing; held for
    another act or `ident` it raises `JobReused`. With `single`, a job of the same act
    that still waits or runs is returned instead.
  - `work(report)` returns `Ended(state, value)`, `state` being `done`, `failed` or
    `refused` and `value` a mapping. `report(value)` replaces the record's value while
    the work runs. Work that raises ends `failed` with the exception's class name in
    `raised`; the exception goes to the log only.
  - `get(job)` returns the record (`Job`: `job`, `act`, `ident`, `state`, `value`,
    `raised`, and `as_dict()`) or None. `close(wait_s)` is for tests.
  - Kept: every running job and the 1,024 that ended last, in memory.
- `loopback/api.py`: `jobs` is imported and listed in `__all__`, so a page reaches it as
  `loopback.jobs`.
- `module.py`: `INTERFACES` is `{1, 2, 3, 4, 5}`. `api.py` (ui's): the docstring names
  interface 5.
- Docs: a "Jobs" section in `docs/loopback.md` after "Confirmed acts", a paragraph in
  the README under "The check a page makes before it writes", a CHANGELOG bullet.
- Tests: `tests/test_loopback_jobs.py` (new, 38 tests). `tests/test_loopback_api.py` and
  `tests/test_snapshot.py` pinned ui's interfaces as 1 to 4 and are updated;
  `test_loopback_api.py` also learns that `jobs` is reached whole, as a module.
- services is not changed.

**The done-when, and where it is proven.** `test_loopback_jobs.py` holds a fixture page
that loads ui at interface 5 as a page module does, with a status route, a confirmed act
and a plain act that carries a key. It is served in process through `guard`, `prove` and
`app`, with strict projection.

- 202 at once, then running, then done:
  `test_a_page_act_answers_202_at_once_and_its_status_reads_running_then_done` (both
  acts). The work waits on a gate the test holds, so the 202 can't have waited for it;
  the status route reads `running`, then `running` with the reported step, then `done`.
  It also asserts the base's real idle hold is held from the 202 until the job ends.
- A second press runs nothing: `test_a_second_press_of_the_same_job_runs_nothing` (both
  acts), pressed again while the job runs and after it ended. On the confirmed act the
  base answers the later presses; on the plain act they reach the handler and the runner
  returns the first record.
- Also on the page: a key sent again for another act is a 422 and runs nothing; an
  unknown job; four presses run in order; `gate_matrix` passes over the page.

The table on its own, by test name: `test_ui_at_interface_5_reaches_the_runner_through_loopback`,
`test_the_runner_imports_only_the_standard_library`, `test_the_states_are_named`,
`test_a_job_is_running_from_submit_and_ends_with_its_value`,
`test_the_work_says_how_its_act_ended`,
`test_an_end_is_one_of_the_three_states_and_its_value_a_mapping`,
`test_an_end_keeps_a_copy_of_its_value`,
`test_a_report_replaces_the_value_while_the_work_runs`,
`test_a_report_after_the_end_changes_nothing`,
`test_each_job_holds_the_idle_exit_from_submit_until_it_ends`,
`test_jobs_run_one_at_a_time_in_the_order_they_came`,
`test_the_thread_carries_the_name_it_was_given`,
`test_a_second_submit_of_a_held_id_gives_its_record_and_queues_nothing`,
`test_a_held_id_sent_for_another_act_or_ident_is_refused`,
`test_single_gives_the_job_of_the_same_act_that_still_waits_or_runs`,
`test_single_still_refuses_a_held_id_sent_for_another_act`,
`test_the_table_keeps_the_newest_ended_jobs_and_every_running_one`,
`test_a_dropped_id_is_a_new_job_again`,
`test_work_that_raises_ends_failed_with_its_class_and_the_thread_runs_on`,
`test_work_that_ends_in_no_end_is_failed`,
`test_close_waits_for_the_jobs_queued_before_it_and_its_thread_to_end`,
`test_close_says_so_when_a_job_never_ends`,
`test_close_of_a_table_that_ran_nothing_returns`.

**Runs.** All in this cloud sandbox (Linux, 4 cores, Python 3.12), as a non-root user,
one pytest run at a time, `-n 2` at most. Nothing was red, at the tip or otherwise, so
no test was compared with the base.

| run | result |
|---|---|
| `pytest packages/ui/tests/test_loopback_jobs.py packages/ui/tests/test_loopback_api.py` | 81 passed |
| `pytest packages/ui/tests/test_loopback_jobs.py -n 2`, five times (it waits on threads) | 38 passed, five times of five |
| `pytest packages/ui/tests -n 2`, the whole plain suite, once | 2226 passed, 16 skipped, 218 s |
| `pytest -m browser -n 2`, Chromium, files `borders` to `harness` | 66 passed, 2 skipped, 104 s |
| the same, files `home` to `push` | 225 passed, 299 s |
| the same, files `pins` to `toggle` | 248 passed, 7 skipped, 505 s |

The browser runs together are every `test_browser_*.py` of ui: 539 passed, 9 skipped.
The 7 skips of the third part are tests for Firefox and WebKit alone
(`test_browser_squat.py`); the reasons of the first part's 2 were not printed. Each run
started from the repository's root as `uv run --locked python -m pytest ...`. The whole
suite and the browser parts ran after the last edit; nothing changed between them and
the commit.

**Checks**, at the tree that was committed:

| check | result |
|---|---|
| `moxi-dev check --only names packages/ui` (and `refs`, `ruff`, `pronouns`, `machine`, `times`, `starts`) | exit 0, nothing found |
| `ruff check` on the seven Python files touched | All checks passed |
| `moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass |
| `moxi-dev check --only lint packages/ui` | exit 0: sync pass, lint pass, 2 import contracts kept, no dependency issues |

`moxi rounds check` was not run: there is no round store here, and the brief leaves it to
the lead or the queue.

**No render test was added.** The stage changes no page's files (no `web/` folder,
`page.py` or `pagehandlers.py`).

**What the next stages must know**

- A page loads ui at `interface=5` and reaches the runner as `lb.jobs`. `Jobs(lb.busy,
  name=...)` is made once per page server, at import of the handlers.
- With `single=True` the record returned may be another job's, under another id: link
  the answer to `record.job`, not to the key the press carried.
- A record's `value` is whatever the work reported last. When the work raises, the value
  stays and `raised` holds the class name, so a status route can show the steps taken.
- An id the runner has no record of is `None` from `get`; the word `unknown` is the
  status route's own.
- The runner keeps 1,024 ended jobs, the same count as the base's key map
  (`server.KEYS_KEPT`); a test asserts the two agree.

## Decisions the design left open

None is major. None forecloses anything, except where said.

1. **`jobs` is reached as a module, not as flat names.** The design says "reached as
   `loopback.jobs`". ui's test held that every public name of every module of the base
   is a name of the API itself. It now lets a module be reached whole. Minor.
2. **The record's fields.** `job`, `act`, `ident`, `state`, `value`, `raised`. services'
   `id` becomes `ident` (the design's word in `submit`, and `id` shadows a builtin);
   `code`, `lines` and `fix` go into the caller's `value`. `as_dict()` is kept. Minor;
   services moving onto the runner later maps its three fields into `value`.
3. **`name` is used as it is for both the thread and the logger.** The design says it
   names both and not how. A caller can't give them different names. Minor.
4. **Work that returns anything but an `Ended` ends `failed`**, with `TypeError` in
   `raised`, as does a `report` of something that is no mapping. An `Ended` with a state
   outside the three raises `ValueError` where it is made. The design names only work
   that raises. Minor.
5. **`single` goes by the act alone**, not the act and `ident`, as the design words it.
   A held id sent for another act still raises `JobReused` under `single`. Minor.
6. **`close`** takes `wait_s` by position or keyword, default 10 s, and nothing
   submitted after it runs, as in services. Minor.
7. **The fixture page lives in the test file**, as a small page package the test writes
   and drives in process, the way `test_loopback_confirmed.py` does. It is not added to
   `tests/fixture/moxi_fixture`, whose route table many tests of ui and of the gateway
   pin. So the done-when is proven through `guard` and `app` in process, not over a page
   server process or in a browser. Weight: the largest of these, still minor. Not
   proven anywhere: a real page server's idle exit staying held across a job (the hold
   itself is asserted held; the exit's timer is the base's own, tested apart).
8. **Values are copied.** `Ended` and `report` keep a shallow copy of the mapping, so
   work that goes on changing its own dict doesn't change the record. Minor.
9. **Ten files, not about nine.** Two of them are the tests that pinned the interfaces.
10. **Without the module-shaping skill** (it is not here), the public surface follows
    `CONTRIBUTING.md`: `single` is keyword-only, `wait_s` carries its unit, no builtin is
    shadowed, `__all__` is one name per line in sorted order, the CHANGELOG bullet is at
    the top of Unreleased. Nothing was moved: services keeps its runner, as the design
    says, so the two exist side by side until services moves.

**Read against the base.** The design's names held: `services/src/moxi_services/jobs.py`,
ui's interfaces 1 to 4 in `ui/src/moxi_ui/module.py`, `busy`, `Accepted`, the 30 s to an
answer's first byte. No gap or clash was found, so no question goes to the lead.

**Switches:** none. The stage adds no setting, and nothing needs doing after it lands.
**Deploy steps for the lead:** none.
**A question for the operator:** none.

## The cloud session

**The notes copy.** `/home/user/moxi-notes`, beside the moxi checkout. 727M by `du -sh`;
34,918 files outside `.git` (34,951 with it). Its clone: `.git/HEAD` is stamped
10:27:48 and `.git` 10:27:51 UTC, so the checkout's end took about 3 s; when the clone
began can't be told from here. Read, all under `notes/designs/ui-page-connector/`:

- `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`,
  `slices-b1.txt`: whole.
- `design.md`: the head and section 1, section 3, the first lines of section 4, sections
  7 to 9, B1's and B2 to B8's stage entries, and the rows R4 and E1.
- `design-records.md`: the table of what moved since v0.2 and the pointers table.
- `lead-notes.md`: from the top through "v4 rewrites", and the last two entries.
- `verify-1.md`, `verify-2.md`, `verify-v2.md`, `verify-v3.md`: only the lines a search
  for the runner gave.

Sent to, and not there:

- `b1-build.md` and earlier stages' build reports (the brief, "Slices" and the repo's
  lines): none exists, B1 being the first stage with no slice committed. Went on.
- The module-shaping skill (the commission's checklist, the repo's lines): not here.
  Went on with `CONTRIBUTING.md`; decision 10.
- `~/crafts/moxi-ui/pages/connector/` (the design's head, the drawing): not in the copy.
  Not needed: B1 draws nothing.

**What this session could not do that a builder on the lead's computer does**

- The rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`): no
  round store. No switch was there to record.
- The test machines: no `mini-2`, no `mac-1`, no `moxi remote run`. Windows and macOS
  runs are owed.
- The commit step: no `moxi repo rules`, so no Commit-Check line. The commit has a
  subject and a plain body in the repo's style, no trailers, under the identity this
  place had, and ends `[skip ci]`.
- Skills: none of the brief's is here (commit, module-shaping).
- Firefox and WebKit runs, a render set, a look at a render test's picture: not made.
- The brief's ban on background runs: the whole suite and the three browser parts ran
  detached, with logs under `/home/checker`, because a foreground command ends at 10
  minutes here. Each was waited for; nothing still runs.

**Installed or worked around**

| what | time |
|---|---|
| `native-tls = true` in `/etc/uv/uv.toml`; a user `checker`; `uv` and the CA bundle copied; the checkout chowned; `safe.directory`; tini from apt | under 1 min together |
| uv building the workspace's environment on the first test run | a few seconds |
| Chromium: Playwright asks for revision 1248, the sandbox holds 1243; `chromium-1248` and `chromium_headless_shell-1248` linked to the 1243 folders under `/home/checker/.cache/ms-playwright`. It started and ran every browser test | about 1 min |
| `moxi-dev check --static` refuses `--base`; run without it, against the clone's own old `main` | under 1 min |
| The first `moxi-dev check --only` runs went with `HOME=/home/checker`, not the scratch home; they write nothing I know of, and were run again with HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME in `/home/checker/scratch` | 1 min |

**Times (UTC).** First command 10:27:53. The build's commit pushed 10:45:11. This
report's push is the last, a few minutes after 11:04. Of about 38 minutes, test and
check runs took about 25: the plain suite 3.7, the five repeats and small runs about 1,
the static check 3.3, the other checks about 1.5, the browser parts 15.2.

**Tokens**, summed from this session's transcript (the newest `.jsonl` under
`/root/.claude/projects`), once per message id, at 11:04:06 UTC, before this report was
written: 43 requests; `input_tokens` 81; `cache_read_input_tokens` 5,122,677;
`cache_creation_input_tokens` 140,319; `output_tokens` 37,918.

## Hand-in

state: done
left: none
owed: `moxi rounds check` on this tip from the lead's computer (the scoped check; no test of a package that reads ui was run here)
owed: Windows, on mini-2, from the repository's root: `uv run --locked python -m pytest packages/ui/tests/test_loopback_jobs.py packages/ui/tests/test_loopback_api.py packages/ui/tests/test_snapshot.py -n 2` under `timeout -s INT -k 30 600`, the first file five times
owed: macOS, on mac-1, the same command
owed: Firefox: `uv run --locked python -m pytest packages/ui/tests -m browser --ui-browser firefox -n 2`
owed: WebKit: `uv run --locked python -m pytest packages/ui/tests -m browser --ui-browser webkit -n 2`
owed: the render step at the tip, the lead's; this stage adds and changes no render test, and no picture was looked at here

Slice 1, the whole of B1, is built in commit `8bb55cc6` on `claude/cloud-build-upc-b1`
and pushed; this report is the commit after it. Nothing is in the tree uncommitted. The
branch name differs from the commission's `page-jobs`: the lead's computer takes the
commit from here. The commission says the builder finishes; this builder hands in and
does not finish, so the lead queues the finish.

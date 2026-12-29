# Build report: stage B1, the turns page test that a refused read is not logged

Branch `claude/cloud-build-ltp-b1`, base `8c36520cd3348fb98016409280e2dfe0c242b46f`.
Built in a cloud session on Linux, 2026-12-29 (UTC).

## Slice 1, B1: the whole stage

Commit `5d52a71404c836cb3754d1185b65241da2ea00f6`, "turns: The refused-read test counts the
page's own log records". One file changed: `packages/turns/tests/test_page.py`. No shipped
code changed, so no CHANGELOG entry.

### The cause

`test_a_session_that_does_not_offer_a_read_is_refused_and_not_logged` ended with

```python
assert [one for one in caplog.records if one.levelno >= logging.WARNING] == []
```

which counts every record of every logger. The test's `make_endpoint()` opens a fake
endpoint whose server runs on a thread of its own under `moxi.aio.run`
(`packages/turns/src/moxi_turns/endpoint.py:710`, `aio.run(main)`, default `slow=0.1`).
That run starts a guard task which wakes every 50 ms and logs on the logger `moxi.aio`
when it wakes more than 0.1 s late (`packages/moxi/src/moxi/aio.py:93-95`,
`_log.warning("the loop was blocked for %.2f s", lag)`). On a slow or busy machine the
endpoint's thread gets no time for a tenth of a second, the guard warns, and the test
counted that warning as if the page had logged the refusal. The page had logged nothing:
the test measured the machine, not the refusal.

### What was built

The assertion now counts the records of the page's own logger only
(`pagehandlers.log.name`, which is `moxi.turns.page`), at WARNING or above. That logger is
where the page's handlers log and also where loopback's app logs a request that failed
(`packages/ui/src/moxi_ui/loopback/server.py:781`, `logging.getLogger(f"moxi.{module}.page")`),
so the fault the test was written against, a 500 with a traceback, is still caught. A
probe showed it: the neighbouring test, where the read fails for another reason, logs
exactly one record, `('moxi.turns.page', 'ERROR')`.

Counting the page's logger was chosen over leaving `moxi.aio` out by name: it says what the
test's name says (the refusal is not logged by the page) and it does not have to be
widened the next time another part logs a warning of its own.

No wait, retry or rerun mark was added, and no bound changed.

### The proof on purpose

With the old assertion, the endpoint's loop was held for 0.4 s in the test's run (two
temporary lines in the test: `ep._call_soon(time.sleep, 0.4)` after `make_endpoint()`, and
a `time.sleep(0.8)` before the assertion so the guard had woken). Five runs of both
parameters:

- old assertion, loop held: failed 10 of 10, each with one
  `<LogRecord: moxi.aio, 30, ... "the loop was blocked for %.2f s">` (0.35 s).
- new assertion, loop held the same way: passed 10 of 10.

The temporary lines were removed before the repeats and the commit; the committed diff is
the assertion and its comment only.

### Other tests in the file with the same weakness

None. `caplog` is used once in `packages/turns/tests/test_page.py`, in this test. Other
files of the package that read `caplog` name their logger (`caplog.at_level(...,
logger=...)`) or look for their own text; they were read, not changed.

### Tests and checks

All on this Linux sandbox (4 cores), as the user `checker`, each run bounded with
`timeout -s INT -k 30 N`, one pytest at a time.

- The one test, 50 repeats after the change: passed 50 of 50 (45 plain runs, 5 under
  `-n 2`; each run is both parameters).
  `uv run --locked python -m pytest "packages/turns/tests/test_page.py::test_a_session_that_does_not_offer_a_read_is_refused_and_not_logged" -q -p no:cacheprovider`
  and the same with `-n 2`.
- The one test at the base, before any edit: passed (it is red only by chance, on a slow
  runner).
- turns' whole suite, plain (browser tests deselected), in two runs that together cover
  every test file:
  - `uv run --locked python -m pytest packages/turns/tests/test_guards_one_call.py -q -n 2 -p no:cacheprovider`:
    31 passed in 26 s.
  - `uv run --locked python -m pytest packages/turns/tests --ignore=packages/turns/tests/test_guards_one_call.py -q -n 2 -p no:cacheprovider`:
    7744 passed, 44 skipped in 644 s.
  - Total 7775 passed, 44 skipped, 0 failed.
- turns' browser tests in Chromium:
  - `uv run --locked python -m pytest packages/turns/tests/test_browser_phone_asks.py -m browser -q -n 2 -p no:cacheprovider`: 1 passed.
  - `uv run --locked python -m pytest packages/turns/tests/test_browser_page.py -m browser -q -n 2 -p no:cacheprovider`: 53 passed in 95 s.
- `uv run --locked moxi-dev check --only names packages/turns`: exit 0.
- `uv run --locked ruff check packages/turns/tests/test_page.py`: all checks passed.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass).
- `uv run --locked moxi-dev check --only lint packages/turns`: sync pass, lint pass, exit 0.

Why the suite was started more than once (no code or test changed between the runs): the
whole suite in one run does not end here. Three attempts were cut or stopped, none with a
failure: one whole run cut by its 1500 s bound at 92 %, a first third cut at 1500 s at
93 %, and a whole verbose run stopped by hand after it stood at 92 % for seven minutes
(7168 passed, 0 failed by then). See the finding below.

### A finding outside this build: `test_guards_one_call.py` stalls a whole-suite run

Not mended, as the terms keep this build to `test_page.py`. The `checked` fixture of
`packages/turns/tests/test_guards_one_call.py` (lines 177-180) joins, for 5 s each, every
live thread whose name starts with `turns-guard`, not only the ones its own test made.
In a whole-suite run the worker process has by then kept guard threads of earlier test
files alive: a stack dump of one stalled worker (py-spy) showed 74 such threads
(`turns-guard-turns.removal`, `turns-guard-records`, ...), idle in
`GuardRunner._work` (`guards/run.py:1071`) and `_Recorder._run` (`guards/run.py:1329`),
and the main thread in that fixture's `worker.join(5)`. Each teardown then costs up to
74 x 5 s, about six minutes, for each of the file's 31 tests on that worker. Alone in a
fresh process the file takes 26 s, and the rest of the suite 11 minutes. Whether the same
happens on the lead's computer or on CI was not found out here; if the check line's turns
suite is slow near its end, this is a place to look. It is the same at the base: this
build changes neither that file nor any thread.

### What the next slice must know

There is no next slice: the stage is one slice.

## Decisions the design left open

- Which of the two mends the note offered: count the page's logger, or leave out the
  blocked-loop warning by its logger. Chosen: count the page's logger. Weight: small. It
  forecloses nothing; the test no longer notices a warning that some other part logs
  during a refused read, which was never what its name promised.
- Nothing else was open. No switch was added (nothing to record in place of
  `moxi rounds switch`), no setting, no deploy step for the lead.

## The cloud session

### The notes copy

- Where: `/home/user/moxi-notes`, beside the moxi checkout `/home/user/moxi`.
- Size: 717M (`du -sh`), 34,309 files outside `.git` (34,339 with it).
- How long its clone took: it was cloned before the session's first command; not known.
- Files of it read, all in `notes/designs/listed-fixes-turns-page-not-logged/`:
  `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `round-note.md`,
  `lead-notes.md`. `queue-ltp-b1-vb1.md` (the checker's brief) was not read.
- Files the brief sent to that were not there:
  - the frozen design ("Read your commission block first, then the frozen design", in the
    brief's repo lines): the round folder holds no design file. Went on without it: the
    brief's Lead note and `round-note.md` carry the whole fix.
  - `b1-build.md` and earlier stages' build reports (the brief's Slices section): none
    there, and none expected, as no slice was committed before this one.

### What this session could not do that a builder on the lead's computer does

- The rounds commands (claim, next, check, merge-target, finish, switch): not run; there is no round store here.
- The test machines (mini-2 for Windows, mac-1 for macOS, `moxi remote run`): not reachable; the runs are owed below.
- The commit step (`moxi repo rules` and its Commit-Check trailer): not run; the commit has a plain message in the repo's style, no trailers, and `[skip ci]` as its last line, under the identity this place has.
- Skills (the commit skill, module-shaping): not here. Decided without them from `CONTRIBUTING.md`: the comment says what the test does now, cites names that exist, and no public surface was added or moved, so module-shaping had nothing to decide.
- Firefox and WebKit runs, a render set and a look at a render picture: not made; owed below.

### What was installed or worked around

- `native-tls = true` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle copied for it, `tini` by apt, the checkout given to `checker`: under 1 minute together.
- Chromium for Playwright: the preinstalled revision 1243 linked under the names of the revision Playwright asks for (1248) in `/home/checker/.cache/ms-playwright`: under 1 minute. The browser tests ran on it.
- The first build of the workspace by `uv run --locked`: about 5 s.
- The whole-suite stall described above: about 75 minutes of wall time in three runs that were cut or stopped, and the split into two runs that worked around it. `py-spy` was fetched with `uvx` to read the stalled worker's stack (a few seconds).
- One `pytest --collect-only` of `test_guards_one_call.py` (22 s) ran while the stalled run was still alive; it ran no test.

### Times (UTC, 2026-12-29)

- First command: 05:12:25.
- Last push: the push of this report; the fix's commit was pushed at about 06:07.
- Wall time to this report: about 98 minutes, of which about 92 were test and check runs (about 75 of those in the runs the stall cut or stopped).

### Token count

Taken at 06:49:14 UTC from this session's transcript (the newest `.jsonl` under
`/root/.claude/projects`), each assistant message counted once by its id:

- input_tokens: 98
- cache_read_input_tokens: 4,110,189
- cache_creation_input_tokens: 76,680
- output_tokens: 20,132
- requests: 51

## Hand-in

state: done
cause: the test counted every logger's records at WARNING or above, and the fake endpoint's own loop runs under `moxi.aio`, whose guard logs "the loop was blocked for N s" on `moxi.aio` when a slow machine holds that loop over 0.1 s; the page itself logged nothing.
repeats: passed 50 of 50, on this Linux sandbox (4 cores; 45 plain and 5 under -n 2), with `uv run --locked python -m pytest "packages/turns/tests/test_page.py::test_a_session_that_does_not_offer_a_read_is_refused_and_not_logged" -q -p no:cacheprovider`. The red was seen on GitHub's Linux runner, which this place is the nearest to.
on purpose: with the endpoint's loop held for 0.4 s, the old assertion failed 10 of 10 and the new one passed 10 of 10.
left: none
owed: macOS run of the touched file, on mac-1 in its work folder: `uv run --locked python -m pytest packages/turns/tests/test_page.py -q -n 2`
owed: Windows run of the touched file, on mini-2 in its work folder: `uv run --locked python -m pytest packages/turns/tests/test_page.py -q -n 2` (the file skips whole on win32 by its own mark, so this shows only that it still collects)
owed: Firefox run of turns' browser tests: `uv run --locked python -m pytest packages/turns/tests -m browser --ui-browser firefox -q -n 2`
owed: WebKit run of turns' browser tests: `uv run --locked python -m pytest packages/turns/tests -m browser --ui-browser webkit -q -n 2`
owed: a render set and a look at its pictures, if the lead wants one for a change that touches no page file: `moxi rounds render` for the round, which runs `pytest -m render --ui-shots DIR` in `packages/turns`
owed: the round's check of the tip, sent by the lead or the queue: `moxi rounds check moxi/listed-fixes-turns-page-not-logged B1 --wait`

The stage is one commit on `claude/cloud-build-ltp-b1` over the base, a change to one
assertion in `packages/turns/tests/test_page.py`, with this report as a second commit. The
branch was not merged with main and no finish was run: the lead queues the check and the
finish. A whole-suite run of turns in one process stalls here in
`test_guards_one_call.py`'s teardown (the finding above); it is not part of this build and
is the lead's to place.

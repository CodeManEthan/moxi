# B1 build report: two memory tests red by the clock

Branch `claude/cloud-build-mtc-b1`, base cb0340c765781b159cb203a2b050484eb4f98d5f. Both
slices are built, each in one commit, in the brief's order. Tests alone: nothing under
`src` changed. Every run below is on this cloud session's Linux machine (4 cores, Python
3.12, as a non-root user under tini), unless it says otherwise.

Baseline at cb0340c: `uv run --locked python -m pytest packages/memory -n 2`:
2355 passed, 6 skipped in 296.76 s. The two files: 95 passed.

## S1: the lines-end test moves the section's clock itself

Commit cc1c3afb3e66042a4f6b4d80c54d94481be50d67,
`packages/memory/tests/test_recent_sessions.py`.

**Forced red first.** A probe (an edit in place, taken back with `git checkout`) kept the
unchanged test and made the rest of the read after the slow start take 0.15 s longer
(`Recent._rows` wrapped with a 0.15 s sleep). Red line, the same as GitHub's Mac:

```text
>       assert len(asked) == 2
E       assert 1 == 2
E        +  where 1 = len([514.755860051])
```

So the cause read in the code is the cause: past 1.4 s the lines are rightly not asked.

**What changed.** After the first, ordinary read (still on the real clock), the test sets
`recent.time` to a namespace whose `monotonic` is a clock the test keeps, starting at 0.0.
The slow start moves that clock 1.3 s instead of sleeping, and nothing else moves it, so
no slowness of the machine takes from the time before the end. The lines' stand-in
records the time the wait ends by the same clock. It asserts:

- the lines were asked (two asks), and the wait ends at exactly `DESCRIPTIONS_END_S`
  (`pytest.approx(1.4, abs=1e-9)`), where the old test allowed 1.3 to 1.45;
- a start that ends at `DESCRIPTIONS_END_S` leaves the lines unasked (still two asks).

The second point is new but holds the same line the test's name does (never waited for
past the end); it adds no code and costs no time. No limit is longer and no assertion
looser than before.

**Green where the unchanged test is red.** The same 0.15 s probe on the changed test:
1 passed.

**Broken for a moment, red.** Two breaks of `connector/recent.py`, each put back:

1. `wait_s = DESCRIPTIONS_WAIT_S` (the end ignored):
   `E       assert 1.5 == 1.4 ± 1.0e-09`
2. `if own_n and wait_s >= 0:` (the lines asked at the end itself):
   `E       assert 3 == 2` (`len([560.341463633, 1.4, 1.4])`)

**Tests and checks.** The test: 1 passed in 0.22 s (it had slept 1.3 s). The file five
times at -n 2: 30 passed each time (7.49 s to 7.63 s). `moxi-dev check --only names
packages/memory`: pass. `ruff check` on the file: pass.

**For the next slice:** nothing it needs; the two slices touch different files.

## S2: SQLite's wait before the query is read by the search's clock

Commit 853339edfa29d3fd8ebea4cf2e0c99c6aa61cc2d, `packages/memory/tests/test_typed.py`.

**Forced red first.** A probe (an edit in place, taken back) replaced `time.monotonic`
for every reader with a clock that moves in steps of 16 ms, with a step at the
search's start (patched just before `find_typed`), on the unchanged test. Red three runs
of three:

```text
E       AssertionError: {('claude', 's1'): Typed(time=1.0, text='409')}
E       assert 409 <= 401
```

A first try of the probe that set the stepped clock at the test's start, before the
index was made, was green three times: where the step falls is chance, which is why
GitHub's Windows is red only sometimes (406).

**What changed.** As the second try's lock wait test does: the slow `meta_get` times its
0.6 s sleep by `time.monotonic`, the clock `find_typed` counts its deadline by, and the
test allows SQLite's wait no more than `math.ceil((1.0 - gone) * 1000 + 1e-6)` ms: what
that clock leaves of the second, rounded up to the next millisecond as
`index.set_busy_wait` rounds it (the 1e-6 ms is the float tolerance, the 1e-9 s of the
lock wait test). The sleep is a lower bound of the time the search's clock saw pass
before the statement, so the bound is sound. With an exact clock it is 400 or 401, no
looser than the old 401; on the real clock here it came out as 400.

**Green where the unchanged test is red.** The stepped-clock probe on the changed test:
1 passed, three runs of three.

**Broken for a moment, red.** `typed._read` without the `statement()` before the query,
so the query runs under the wait set before `meta_get`; put back:

```text
E       AssertionError: ({('claude', 's1'): Typed(time=1.0, text='999')}, 0.6002202580000358)
E       assert 999 <= 400
```

**Tests and checks.** The test: 1 passed. The file five times at -n 2: 65 passed each
time (11.58 s to 13.30 s). `moxi-dev check --only names packages/memory`: pass.
`ruff check` on the file: pass.

## At the tip (853339edf)

- Both files together, five times at -n 2: 95 passed each time (15.36 s to 16.18 s).
- The package's suite once, `uv run --locked python -m pytest packages/memory -n 2`:
  2355 passed, 6 skipped in 299.46 s, the same as the base.
- Browser tests: memory's tests hold none marked `browser`, so none ran and no Chromium
  was set up.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass), 223.3 s.
- `uv run --locked moxi-dev check --only lint`: exit 0 (import contracts 2 kept, deptry
  clean).
- No red test, at the base or the tip.

## Decisions

- **S1 turns the clock rather than giving the start more room.** The brief left the
  choice. Turning the clock makes the test exact (the wait ends at 1.4 s, not somewhere
  up to 1.45) and independent of the machine, and it no longer sleeps 1.3 s. The cost: it
  replaces the `time` name inside `recent`, so it leans on `Recent.__call__` reading the
  time as `time.monotonic()` there. A change to how that module reads its clock would turn
  the test red, not green, so nothing is hidden. Weight: small. Forecloses nothing.
- **S1 adds one assertion**: a start that ends at the end leaves the lines unasked. It is
  stricter, within the same test, and within what the scope asks the test to show. The
  lead may drop it. Weight: small. Forecloses nothing.
- **Without the skills** (commit, module-shaping), CONTRIBUTING.md was read; the changes
  add no public surface, no shared list and no helper, so no rule of it beyond comments
  and names applied. Commits are in the repo's style, with `[skip ci]` last and no
  trailers, as the cloud prompt says, in place of the `moxi repo rules` Commit-Check line.
- No switch and no deploy step.
- No fault in the code was shown by either test.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout; 850M, 40345
  files. Its clone was there before the first command, so how long it took can't be told.
  Files read: `notes/designs/memory-tests-red-by-the-clock-on-github/` `cloud-prompt-b1.md`,
  `brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`, `scope.md`, `terms.md`,
  `lead-notes.md`, `slices-b1.txt`, `round-note.md`, and the head of
  `queue-mtc-b1-vb1.md` (the check's brief; read only to see what it was). Not there:
  `design.md` (the note says there is none; scope.md is the whole scope) and
  `b1-build.md` (written here as this file instead). Nothing was missing that stopped the
  work.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs, and a `moxi remote run`: no such machines;
  - the commit skill's `moxi repo rules` step and its Commit-Check line;
  - the commit and module-shaping skills: not here; CONTRIBUTING.md read instead;
  - the real HOME's `moxi directories list` (no pictures were made, so none needed).
- **Installed or worked around:** uv's `native-tls = true` in `/etc/uv/uv.toml`, the
  `checker` user, uv and the CA bundle copied for it, the checkout's owner and git's
  `safe.directory`, tini from apt: about 1 minute together. The first `uv run` built the
  venv in about 30 s. Nothing else.
- **Times (UTC, Jan 1, 2027):** first command 06:55:08; last push after 07:23 (the report
  commit). Of the about 29 minutes of wall time, about 20 went to test and check runs
  (baseline suite 5 min, tip suite 5 min, static and lint 5 min, the rest probes and
  repeats).
- **Tokens,** summed from this session's transcript under `/root/.claude/projects` at
  07:23:05 UTC, once per message id: input_tokens 70, cache_read_input_tokens 2,883,087,
  cache_creation_input_tokens 75,888, output_tokens 17,748, requests 37.

## Hand-in

state: done
left: none
owed:
owed: Windows (PowerShell), both changed files ten times each: `for ($i = 0; $i -lt 10; $i++) { uv run --locked python -m pytest packages/memory/tests/test_recent_sessions.py packages/memory/tests/test_typed.py -n 2; if ($LASTEXITCODE) { break } }`
owed: macOS, both changed files ten times each: `for i in $(seq 10); do timeout -s INT -k 30 300 uv run --locked python -m pytest packages/memory/tests/test_recent_sessions.py packages/memory/tests/test_typed.py -n 2 || break; done`
owed: the scoped check at the tip: `moxi rounds check moxi/memory-tests-red-by-the-clock-on-github B1 --wait`

Both slices are built and pushed: S1 in cc1c3afb3, S2 in 853339edf, on
`claude/cloud-build-mtc-b1`. Nothing is in the tree uncommitted. The brief says the
builder finishes; handing in all the same, so the lead queues the finish after the check.
No Firefox, WebKit or render run is owed: memory holds no browser or render test and no
page changed.

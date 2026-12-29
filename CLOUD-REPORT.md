# B1 build: comms' start-preview tests where directories is not installed

Branch `claude/cloud-build-cpd-b1`, base 5194f7fe8d5a109912af94e7653d90a2f95b13c0.

## Slice 1 (B1): the one fix

Commit 37742a4f9dac2b64a03714582102afce7e85bc90, "comms: the start-preview tests pass
where directories is not installed". One file: `packages/comms/tests/test_start_preview.py`.
No shipped code, no workflow, no `pyproject.toml`, no `uv.lock`, no CHANGELOG line (tests
only).

### The red, reproduced first

With comms installed alone by the every-os job's own install line
(`.github/workflows/queue.yml` line 525, `uv sync --locked --package moxi-comms` for the
part comms; its test step, line 528, is `uv run --locked --package moxi-comms pytest -n auto`
in `packages/comms`), in a fresh environment under the scratch folder, at the base:

    cd packages/comms
    UV_PROJECT_ENVIRONMENT=/home/checker/scratch/alone-venv uv sync --locked --package moxi-comms
    UV_PROJECT_ENVIRONMENT=/home/checker/scratch/alone-venv uv run --locked --package moxi-comms pytest tests/test_start_preview.py -n 2 -q -p no:cacheprovider

5 failed, 147 passed: the five the fix names, each `KeyError: 'directories'`. That
environment holds comms, turns, the core and what comms' dev group brings (cache,
connector, launcher, projects, publishing, repo, secrets, sessions, ui, moxi-dev); it does
not hold directories. The pointer was checked and is right: directories' answer comes from
its entry `directories` in the group `moxi.turns.start_previews`
(`packages/directories/pyproject.toml` lines 49-50), and nothing comms declares brings
moxi-directories.

### What was built

The three tests (five runs) each asserted `parts.answers["directories"].reason is None`.
They now call one helper in the file, `assert_the_others_answer(parts)`:

- it asserts turns' own answer is good (`parts.answers["turns"].reason is None`): turns
  registers a preview of its own in the same group, and comms requires turns, so this
  "other package beside comms" is there wherever comms is, on every install;
- it asserts directories' answer is good where turns holds one
  (`if "directories" in parts.answers`).

Nothing is skipped: every test runs whole on both installs. Installed alone, each test
keeps all its other assertions and gains the one on turns' answer. In the full workspace
each asserts what it did, and turns' answer besides. The condition is not looser than
"is installed": `moxi_turns.startcost._ask` and `_collected` put an answer in the mapping
for every entry of the group, a broken, slow or raising one included (it gets a reason),
so directories has no key only where its entry is not installed.

`roots()` and the thread-name set in `test_a_preview_changes_nothing` still name
directories: both are plain strings (the core's `Layout` paths and a thread name), need
nothing of directories, and keep that test as strict as it was in the full workspace.

### Tests and checks (Linux, this sandbox, all through `timeout`, at most `-n 2`)

- The file, comms installed alone (command above): 152 passed.
- The file, full workspace, `uv run --locked python -m pytest packages/comms/tests/test_start_preview.py -n 2 -q -p no:cacheprovider`:
  152 passed, five times in a row (the changed tests wait on a daemon and a silent
  socket): 22.8 s, 22.8 s, 22.7 s, 22.9 s, 23.1 s.
- comms' whole plain suite, full workspace, `uv run --locked python -m pytest packages/comms/tests -n 2 -q -p no:cacheprovider`:
  8895 passed, 76 skipped in 776.65 s. This run was made with the first form of the fix
  (see the decisions); the file changed after it, and only the file was run again (the
  runs above), since no other file changed.
- comms' browser tests in Chromium, `-m browser -n 2`: `test_browser_page.py` 64 passed
  in 254 s; the other ten `test_browser_*.py` files together 71 passed in 217 s. Part 1
  ran with the first form of the fix in the tree, part 2 with the committed one; no
  browser file reads the changed file.
- `uv run --locked moxi-dev check --static`: exit 0 at the committed tree (tags, refs,
  names, ruff, release, pronouns, machine, times, reads, starts all pass; 182.9 s).
- `uv run --locked moxi-dev check --only lint packages/comms`: sync pass, lint pass, exit 0.
- `uv run --locked moxi-dev check --only names packages/comms`: nothing found.
- `ruff check packages/comms/tests/test_start_preview.py`: all checks passed.
- No test was red at the tip. At the base, the five are red installed alone and green
  in the full workspace; nothing else was red in either.

### What the next slice must know

There is none: the stage is this one slice.

## Decisions

1. **The way: the tests no longer need directories (the first of the three, in a form
   that skips nothing).** Weight: small, one test file. Forecloses nothing: the dev-group
   way below stays open and would need no change to this commit.

2. **A guard by `importlib.util.find_spec("moxi_directories")` was built first and taken
   out, because the repo's own check refuses it.** That is the form comms' other tests
   use (`WITH_USAGE` in `test_browser_home_mail.py`, the inline `find_spec("moxi_sessions")`
   branches). `moxi-dev check --static` failed its reads step on it: "comms reaches
   directories (tests/test_start_preview.py:47, find_spec) and doesn't declare it; add
   "moxi-directories" to comms' [dependency-groups] dev, or remove the read". The
   difference from those other tests is the rule, not taste: usage, sessions, launcher, ui
   and projects are all in comms' declared set (extras, the dev group, or a registrant of
   a group comms owns), and directories is not. So the read was removed, as the step's
   message allows. The names step also refused the word "directories" in a binding's
   name (MX3); the final helper's name has none. Weight: small.

3. **Not chosen: naming moxi-directories in comms' dev group ("the tests bring what they
   need").** It would make the job green with no test change, and it is how comms' tests
   get cache and projects. It was left out because comms has no link to directories at
   all (no extra, no `modules.load`, nothing shipped), the tests need only "another
   package's answer", which turns gives everywhere, and it costs `pyproject.toml` and
   `uv.lock`, a larger dev environment for every comms job, and comms' tests in the
   scoped pick of every directories change. If the lead wants comms' tests to hold
   directories' preview to account on every install, this is the way, and it is a
   decision for the lead: say so and it is a two-file change on top. Weight: medium if
   taken.

4. **Not chosen: the job installs directories.** The every-os job installs each part
   alone on purpose, and the fix requires comms to pass installed alone; a wider install
   line for one part would hide the next test of this kind.

5. Decided without the commit skill and `moxi repo rules`: the message follows the
   repo's log (a `package: subject` line, a plain body), carries no trailer and no
   Commit-Check line, and ends with `[skip ci]` as this session's prompt requires. The
   module-shaping skill was not needed: no public surface was added or moved.

6. No switch was added; none to record.

7. The check said `packages: none` for the uncommitted tree against the local `main`
   (1395e2aa, GitHub's old main); the static steps read the whole repository all the
   same, as the README of moxi-dev says.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 719M, 34,404
files (34,371 outside `.git`). Its clone was made before the session's first command;
its time can't be told from here. Files read, all in
`notes/designs/listed-fixes-comms-preview-needs-directories`: `cloud-prompt-b1.md`,
`brief-b1-build-1.md`, `base-b1-1.md`, `the-fix.md`, `round-note.md`, `lead-notes.md`,
`slices-b1.txt`, `queue-cpd-b1-vb1.md` (the checker's brief, read for what it will judge).
Files sent to and not there: a frozen design (`design.md` or `versions/design-v*.md`),
named by the brief's repo lines ("the frozen design: its builds section's entry for your
stage") and by the checker's brief; the round has none, the brief says `the-fix.md` "is
the whole fix", and the build went on without it. Earlier stages' build reports and
`b1-build.md`: none, as this is the first build of the only stage. Nothing was changed
in or pushed to moxi-notes; loadout was left alone.

**What this session could not do that a builder on the lead's computer does.**
- The rounds commands (claim, next, check, merge-target, finish, switch): not run; no round store here.
- The test machines: no mac-1, no mini-2, no `moxi remote run`; the Windows and macOS runs are owed below.
- The commit step: no `moxi repo rules`, so no Commit-Check trailer.
- Skills: the commit skill and the module-shaping skill are not here; CONTRIBUTING.md was read whole instead.
- The report: written here as `CLOUD-REPORT.md`, not as `b1-build.md` in the round folder.
- Firefox and WebKit runs, a render set, a look at a render picture: not tried; this change touches no page.

**Installed or worked around.**
- `native-tls = true` in `/etc/uv/uv.toml`; user `checker`; uv and the CA bundle copied; checkout given to checker; `safe.directory`: under 10 s together.
- tini by apt: 7 s.
- Chromium: Playwright asks for revision 1248, the sandbox has 1243; `chromium-1248` and `chromium_headless_shell-1248` under `/home/checker/.cache/ms-playwright` are links to the 1243 folders. Under a minute; the browser tests ran on it.
- Long runs (the plain suite, the two browser parts) were started detached with a log under `/home/checker` and waited on; nothing of this session still runs.
- A foreground wait on the plain suite's log passed the 10-minute bound once and was moved to the background by the harness; it ended by itself when the suite did.
- The alone environment is `/home/checker/scratch/alone-venv`, made with `UV_PROJECT_ENVIRONMENT`; the workspace's own `.venv` and `uv.lock` were not changed for it.
- The first form of the fix cost about 25 minutes of this session (most of it the whole suite, which ran once and was needed anyway) before the reads step refused it.

**Times (UTC, 2026-12-29).** First command 06:11:29. The fix's push 06:43:33; the
report's push follows this file. Of the 32 minutes to the fix's push about 26 were test
and check runs (plain suite 13, static check 3 × 3, file runs 6, lint and names 2; the
browser parts, 8, ran beside the static checks).

**Token count,** from `/root/.claude/projects/-home-user/db9f205f-4aaa-5298-9758-a8d52a7c1e24.jsonl`,
each message id once, taken at 06:43:41 UTC (before this report was written):
input_tokens 76, cache_read_input_tokens 3,703,743, cache_creation_input_tokens 97,529,
output_tokens 20,351, requests 40.

## Hand-in

state: done
left: none
owed: the file on macOS, comms installed alone, at 37742a4f: `uv sync --locked --package moxi-comms`, then in `packages/comms`: `uv run --locked --package moxi-comms pytest tests/test_start_preview.py -n 2 -q -p no:cacheprovider` (with `TMPDIR=/tmp`, as the job sets it)
owed: the file on Windows, comms installed alone, at 37742a4f: `uv sync --locked --package moxi-comms`, then in `packages\comms`: `uv run --locked --package moxi-comms pytest tests/test_start_preview.py -n 2 -q -p no:cacheprovider` (one of the three changed tests is skipped there, as before: the silent daemon is a POSIX socket)
owed: the scoped check of the tip by the lead or the queue (`moxi rounds check ROUND B1 --wait`); not run here
way: the tests skip the directories part where directories is not installed, and skip nothing else: they read turns' own answer, which is there wherever comms is, and directories' answer where turns holds one. A `find_spec` guard like comms' other tests use is refused by the check's reads step for a module outside comms' declared set, and naming directories in comms' dev group or in the job would bring a module comms has no link to.
proof: comms installed alone, by the every-os job's own install line read from .github/workflows (`uv sync --locked --package moxi-comms`, queue.yml line 525, into a fresh environment under /home/checker/scratch), then `uv run --locked --package moxi-comms pytest tests/test_start_preview.py -n 2 -q -p no:cacheprovider` in packages/comms: 152 passed (5 failed, 147 passed at the base)
proof: the full workspace, `uv run --locked python -m pytest packages/comms/tests/test_start_preview.py -n 2 -q -p no:cacheprovider` from the root: 152 passed, five runs of five

The build is done: one commit, one test file. The stage's finish is not the builder's
here: the lead queues the check and the finish. No deploy step, no switch, no question
for the operator. The one call the lead may want to make is decision 3.

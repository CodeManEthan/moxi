# B6 build report: start-line-machines (cloud session)

Stage B6 of moxi/start-line-per-package, built in a cloud sandbox on the branch
`claude/cloud-build-slp-b6`, from the base 0495bbb9de36e5404db827014c92781629dfd2f2.
Two slices, two commits, both pushed. Two packages are touched: `packages/machines` and
`packages/memory`. Nothing else is, turns least of all.

## S1: machines' doctor row `start line`

Commit 5ff028c4 "machines: the doctor's start line row follows turns' start plan".

What it built:

- `packages/machines/src/moxi_machines/doctor.py`, `_start`:
  - `ok`, "every session's start names your machines", when the plan holds machines as an
    entry, and when the plan has no word of machines at all;
  - `ok`, the same words plus "; machines is not on turns' start.order, which only sets
    the line's place", when the plan's only word of machines is the not-listed reason
    (`NOT_LISTED`, "not on start.order");
  - `warn`, "turns skips machines (REASON), so no session's start names your machines",
    when the plan skips machines for any other reason, the reason as the plan gives it;
  - the fix `ON_LIST` is gone. A skip whose reason is "its listener registration does not
    load" or "registers no start row" gets the fix `moxi install machines`; any other
    reason gets no fix;
  - the rows for no machine, no turns and a broken turns are untouched.
- The module docstring of the doctor, and three more docstrings in the package that said
  the same false thing (see the decisions): `listeners.py`, `start.py`, `setup.py`, and
  two comments in `module.py`.
- README: "The start line" (the line reaches a start on the list or off it), "Getting
  onto the start list" (the list only sets the line's place; the command that adds
  machines is kept as the way to give the line a place; `start.left_out` named as what
  takes the line from every start), and the `start line` doctor row.
- CHANGELOG: one bullet at the top of Unreleased.
- Setup is unchanged in code: it still adds `machines` once to a list a person set.

Tests (`packages/machines/tests/test_doctor.py`): the old test that expected the warning
is replaced by eight: ok on the list; quiet off the list with the real turns (either
shape's words accepted); quiet for today's shape of the plan (under `skipped`, not-listed
reason) with a written plan; quiet for the later shape (an unlisted entry); quiet with no
word of machines; a warning with the plan's reason and no fix; the install fix for the
two registration reasons; a not-listed word beside another reason still warns with the
other. The cases for no machine, no turns and a broken turns stand as they were. No test
waits for a time, and none names a machine of anyone's, a home path or a project.

Results here (Linux, Python 3.12, `-n 2`):

- machines' whole suite at the base: 184 passed.
- machines' whole suite at the slice: 191 passed, 17.5 s.
- `moxi-dev check --only names`, `--only refs`, `--only pronouns`, `--only machine` on
  the package: no finding, exit 0. `ruff check packages/machines`: all checks passed.
- machines has no browser test, so no `-m browser` run was made.

What the next slice must know: the quiet case is matched on "not on start.order" only;
every other reason is said as given.

## S2: memory's doctor row `start`

Commit ce26121c "memory: the doctor's start row follows turns' start plan".

What it built:

- `packages/memory/src/moxi_memory/doctor.py`, `_start`: the same rule for each harness
  memory reads that turns has a start for.
  - `ok`, "turns asks memory at each start for its start line and lists; N listener rows
    import"; where a harness's plan says only that memory is not on the list, the words
    "; memory is not on turns' start.order, which only sets their place" stand before the
    listener count;
  - `warn`, "turns skips memory, so it adds no start line or lists for HARNESS (REASON),
    ..." for each harness whose plan skips memory for another reason; the fix is
    `moxi install memory` for the two registration reasons, else none. The old fix
    `moxi config set turns start.order --add memory` is gone;
  - the listener-rows part (`fail` when a row doesn't import) is as it was.
- The doctor's module docstring.
- README: the sentence near the settings table now names `start.left_out` as the way to
  turn the start line and lists off, with `moxi config set turns start.left_out --add
  memory`, says turns still asks memory at each start so memory still records the
  session, and says taking memory off `start.order` turns nothing off. The `start` row of
  the doctor table says the same rule.
- CHANGELOG: one bullet at the top of Unreleased.

Tests (`packages/memory/tests/test_doctor.py`): the old test that expected the warning is
replaced by eight: ok on the list; quiet off the list with the real turns; quiet for
today's shape of the plan; quiet for the later shape; a warning that names the harness
and the plan's reason, with no fix, while another harness is fine; the install fix for
the two registration reasons; a not-listed word beside another reason; and one that reads
the README for the `start.left_out` command, the sentence on still recording the session,
the absence of the old sentence, and the doctor table's row.

Results here:

- memory's whole suite at the base: 2202 passed, 6 skipped, 249 s.
- memory's whole suite at the slice: 2209 passed, 6 skipped, 250 s. The six skips are the
  same at the base.
- `packages/memory/tests/test_doctor.py` alone: 38 passed.
- `moxi-dev check --only names`, `refs`, `pronouns`, `machine`, `ruff` on both packages:
  exit 0 each, no finding. `ruff check packages/memory packages/machines`: passed.
- memory has no browser test, so no `-m browser` run was made.

## Before hand-in

- Each touched package's whole suite ran once at its slice, as above. Nothing in machines
  changed after its run; memory's run was at the final tree.
- `uv run --locked moxi-dev check --static` at ce26121c: exit 0 (tags, refs, names, ruff,
  release, pronouns, machine, times, reads, starts all pass; 188 s). Its summary line
  says "packages: none": the check compares with the local `main`, which here is the old
  GitHub main (1395e2aa) and not the base. `--static` refuses `--base`, so it could not
  be pointed at the base.
- `uv run --locked moxi-dev check --only lint packages/machines packages/memory`: sync
  pass, lint pass, exit 0.
- The landing list's one file, `packages/rounds/tests/test_start_preview.py`: 63 passed.
  It matches on the words "on turns' start list" and reads neither row.
- No red test anywhere, so nothing to compare with the base. No timed test was added or
  changed, so there were no five repeats to run.
- No page file changed, so no render test is owed by this stage.

## Decisions the design left open

1. **Which reasons get a fix.** Weight: small. The lead's brief says to give a skipped
   package the fix that fits its reason where one is plain. I took two of turns' reasons
   as plain: "its listener registration does not load" and "registers no start row",
   both mended by `moxi install machines` / `moxi install memory`. Every other reason
   gets no fix. The two are matched as text, since turns exports no constant for them;
   if turns rewords one, the row still warns with the new words and only loses its fix.
   Forecloses nothing.
2. **A not-listed word beside another reason.** Weight: small. Both rows read every word
   the plan has for the package, not the last one, and warn when any is other than the
   not-listed reason. Today's plan never gives both. Forecloses nothing.
3. **No word at all is `ok`.** Weight: small, and the lead's brief asks for it. With
   today's turns a package whose registration is broken and which is off the list has no
   word in the plan, and the row then says `ok` though no start names it. memory's row
   catches a row that doesn't import by itself (`fail`); machines' row does not. Not
   changed here: the brief says `ok`. For the lead to weigh.
4. **Three more docstrings in machines.** Weight: small. `listeners.py` and `start.py`
   said turns asks machines "only while" it is on `start.order`, and `setup.py` said the
   doctor's row "speaks of" the list after the first install. All three are false since
   B2 or since this slice, and CONTRIBUTING's comment rule 2 asks that every comment that
   describes changed behaviour change in the same commit. I changed those sentences and
   two comments in `module.py`. No code in those files changed. If the lead wants them
   as a small fix of their own, they revert cleanly.
5. **machines' README names `start.left_out`.** Weight: small. The lead's brief asks that
   of memory's README only. Once the README says that taking machines off the list does
   not silence it, a reader needs the setting that does, so it is named with its
   command. Forecloses nothing.
6. **What the rows don't see.** Neither row reads `start.left_out`, as the lead called
   it. Until the plan shows a silenced package, a computer with `machines` or `memory` in
   `start.left_out` gets `ok` from these rows. That gap is the later stage's.
7. **Without the module-shaping skill.** No public surface is added or moved: no new
   name in either `api`, no interface number changed, and neither package asks turns
   for a newer interface. The new constants (`REINSTALL`, `MENDED_BY_INSTALL`, `SEEN` in
   machines' doctor; `REINSTALL`, `NOT_LISTED`, `MENDED_BY_INSTALL` in memory's) are
   module-level names of the doctor modules, outside `__all__`. `ON_LIST` is removed
   from machines' doctor; nothing in the repo read it.
8. **Without the commit skill.** No `moxi repo rules` ran and no Commit-Check trailer is
   on either commit. The messages follow the repo's style: a subject with the package's
   name, a plain body, and `[skip ci]` as the last line, as this session's prompt asks.

No switch was added: no setting, and no step after landing.

No deploy step for the lead.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 732M, 35,102
files outside `.git` (35,135 with it). How long its clone took can't be told from here;
it was there at the first command. Read, all in
`notes/designs/start-line-per-package/`: `cloud-prompt-b6.md`, `brief-b6-build-1.md`
(whole), `base-b6-1.md` (compared with the brief; its parts past the commission are the
lead brief and the design parts, read there), `b6-lead-brief.md`, `design-v7-b6.md`,
`b6-slices.txt`, `b6-landing-list.md`, and the lines of `lead-notes.md` that name B6.
Not read: `design.md` (neither file sent me to a part of it that the B6 cut lacks), the
earlier stages' build reports (`b1-build.md`, `b2-build.md`, `b10-build.md`: other
packages' work), and `queue-slp-b6-vb1.md` (the checker's brief, not mine). No file I was
sent to was missing. `versions/design-v7.md`, which the design cut names as the whole
design, was not looked for: the cut was enough.

**What this session could not do that a builder on the lead's computer does.**

- The rounds commands (claim, next, check, merge-target, finish, switch): not run; there
  is no round store. No switch needed recording.
- The test machines: no Windows run on mini-2 and no macOS run on mac-1 (owed, below).
- The commit step: no `moxi repo rules`, no Commit-Check trailer.
- Skills: neither module-shaping nor commit was here; CONTRIBUTING.md was read whole
  instead (decisions 7 and 8).
- The report: written here as `CLOUD-REPORT.md`, not as `b6-build.md` in the round folder.

**Installed or worked around.**

- `native-tls = true` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle
  copied for it, the checkout given to it, tini from apt: about one minute together.
- `uv sync --locked` as `checker`: 3 s.
- The checkout is given back to `checker` after each edit made as root; uv then rebuilds
  the 29 workspace packages at the next run, a few seconds each time.
- memory's whole suite ran detached with its log under `/home/checker`, twice, since a
  foreground command ends after ten minutes; each took a little over four minutes.
- Chromium was not linked for Playwright: neither touched package has a browser test.
- Nothing of this session is still running.

**Times (UTC, 2026-12-29).** First command 12:42:57. Slice 1 pushed 12:52:51, slice 2
pushed 13:00:51; the report's push follows this file. Of about 23 minutes of wall time,
about 13.5 were test and check runs (memory's suite twice at about 250 s each, the static
check 188 s, the rest under a minute together).

**Tokens.** From the one transcript under `/root/.claude/projects`, summed once per
message id, taken at 13:04:34 UTC, before this report was written: input_tokens 60,
cache_read_input_tokens 3,025,545, cache_creation_input_tokens 98,565, output_tokens
22,493, requests 32.

## Hand-in

state: done
left: none
owed: the changed test files on Windows (mini-2), one pytest call per package: `uv run --locked python -m pytest packages/machines/tests/test_doctor.py` and `uv run --locked python -m pytest packages/memory/tests/test_doctor.py`
owed: the same two commands on macOS (mac-1)
owed: `moxi rounds check` at the tip ce26121c, by the lead or the queue; no check ran in the cloud for this branch, and both commits carry `[skip ci]`
owed: `moxi-dev check --static` on the lead's computer, where `main` is the base, since here it compared with an older main

Both slices are built and pushed: S1 in 5ff028c4 (machines), S2 in ce26121c (memory),
on `claude/cloud-build-slp-b6`, which starts at 0495bbb9de. Nothing is uncommitted but
this report, which is the branch's last commit. The builder does not finish: the lead
queues the check and the finish. No Firefox, WebKit or render run is owed, since neither
package has a browser test and no page file changed.

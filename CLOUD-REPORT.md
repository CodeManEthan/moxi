# B11 build report: the fleet lead's list without the line packages

Stage B11 of moxi/start-line-per-package, built in a cloud session on the branch
`claude/cloud-build-slp-b11`, from the base 0495bbb9de36e5404db827014c92781629dfd2f2.
One package changed: `packages/fleet`. Both slices are built, committed and pushed.

## S1: the list at a start

Commit 715c33da4613235adff569d4fa4b8d282b1c2153, with a small follow-up,
51a1d26d (the list's bool field `line` renamed `has_line`: I read CONTRIBUTING.md's
rule on bool names only after the first push, and a pushed commit is not amended).

What it built:

- `moxi_fleet.belt`: `read` marks each present module that announces a `START_LINE`
  (a constant line or `row`; `Tool.has_line`). A new `at_start(tools, env)` takes
  those modules out unless turns says they are off for the session of `env`, and sets
  `Tools.left_out`. `lines` then adds the sentence, `belt.LEFT_OUT`, exactly
  `Packages with a line of their own above aren't repeated; moxi modules lists all.`
- What is off: `moxi.modules.load("turns", interface=15)` at the call, then
  `start_text_off(env)`, which gives the launch's stamp and `start.left_out` together.
  15 is the lowest interface of turns that offers `start_text_off`
  (`belt.OFF_INTERFACE`). With no turns, or one that does not offer it, the list is
  whole. `env` is the one `parts(env)` is given; None reads this process's.
- `moxi_fleet.api.parts(env)`, and so `text(env)`, `instructions(env)`, the start row
  (`start.answer`) and the preview (`start.preview`), give the start's list. The role
  and the task paths are still rendered for every installed module.
- `moxi fleet show`, with and without `--json`, prints the whole list
  (`api._parts(None, whole=True)`, a private builder that `parts` shares). Its help
  text and the module's docstring say that it lists every module.
- Where no installed package announces a line, the text is today's character for
  character and turns is not loaded for the list.

Tests (new file `packages/fleet/tests/test_line_packages.py`, 18 tests; `test_cli.py`
touched). The tests announce their own two packages, one with a constant line and one
with `row`, over the real installed ones. They cover: both left out with the sentence,
in the text, the parts, the start row, the preview and the launch's instructions; the
text with the sentence removed equal to the text before; no sentence, today's text and
no load of turns where nothing announces a line; a line package named in
`start.left_out` listed with its summary; one named in the launch's stamp listed, and
not listed for a session without the stamp; both off, so no sentence and the whole list;
a name that is off but announces no line changes nothing; without turns and with a turns
that lacks the reader, everything listed; turns offers the reader at interface 15;
`moxi fleet show`, `moxi fleet show --json` and `moxi fleet show` with a package off
list all.

Results, all on Linux in this sandbox, Python 3.12:

- `uv run --locked python -m pytest packages/fleet -q -n 2`: at the base 132 passed;
  at 715c33da 150 passed; at the tip 150 passed. No red test at the base or the tip.
- One of those runs was started detached, with no harness process above it, so the
  tests that need a person at a terminal ran in it: 150 passed there too.
- `uv run --locked ruff check packages/fleet`: passed.
- `uv run --locked moxi-dev check --only names packages/fleet`: exit 0. `--only refs`:
  exit 0.
- No test of mine waits on time, a process or a socket, so there are no five repeats.

What the next slice must know: nothing beyond the names above.

## S2: the README, the docstrings and the changelog

Commit 191786ea (README, CHANGELOG, the module texts of `start.py` and `module.py`).
The docstrings of the code S1 changed (`api.py`, `belt.py`, `cli.py`) went in with
S1, since a comment changes in the commit that changes its code.

- README: a new section, "The tool list at a start"; `moxi fleet show` described as
  listing every module; where the sentence falls when turns cuts the text; the Library
  and Dependencies sections name the session's environment and turns' `start_text_off`.
- CHANGELOG: one bullet at the top of Unreleased. No version and no requirement floor
  changed.

Results at the tip of S2 (and the suite again after the follow-up commit):

- fleet's whole suite: 150 passed. fleet has no browser, slow or build tests
  (`-m "browser or slow or build"` collects none), and no page file changed, so there
  is no browser run and no render test to add.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads and starts pass; total 177.8 s).
- `uv run --locked moxi-dev check --only lint packages/fleet`: exit 0 (import
  contracts 2 kept, 0 broken; deptry clean in and outside tests).
- The five launcher test files of the landing list, which read fleet's text, in one run
  of that one package: 541 passed. They are outside the touched package; I ran them
  once because they are cheap and name the text this build changes.

## Decisions the design left open

1. **Where the sentence stands.** After the last listed module's line and before the
   Not installed line. A cut from the end by turns' limit drops the Not installed line
   first, then the sentence, then module lines. Weight: small. Forecloses nothing; it is
   one line in `belt.lines`.
2. **turns' interface 15, and a turns between 15 and 19.** The lead's call was the
   lowest interface that offers `start_text_off`, which is 15. A turns of interface 15
   to 19 has the reader but no block of package lines, so beside such a turns a line
   package would be left out of the list and named nowhere at the start. The design says
   each line package names the turns with the block as the oldest it works with, which
   makes that pairing uninstallable; I did not verify a pin, since no line package
   exists yet. Asking for interface 20 instead would close it in fleet with one number.
   Weight: small while the line packages pin turns; medium if one ships without the pin.
   Forecloses nothing.
3. **A turns without the reader lists everything.** The brief says that with no turns
   or one without the reader nothing is off, and that without turns the list leaves
   nothing out. I read both cases as "the list is whole": a turns older than 15 has no
   block either. Weight: small. Forecloses nothing.
4. **A `row` package that says nothing to this session is still left out.** The rule
   as written is "announces a START_LINE and isn't off"; fleet can't know whether a
   package's row gave a line to this session. So where a `row` package's row answers
   nothing, the lead reads its name neither in the block nor in the list. Not changed;
   for the lead to weigh. Weight: medium for the fleet lead of a project where rounds or
   services is silent. Forecloses nothing.
5. **The preview reads the request's environment.** The start count's preview leaves
   out by the stamp in `PreviewRequest.env` and by `start.left_out`. I did not check
   whether the launcher puts a launch's stamp into that environment before it asks the
   previews; if it doesn't, the preview's list can differ from the start's by the lines
   of the packages that launch turns off. Weight: small (a count of characters).
6. **`moxi fleet show` no longer equals a lead's start text** where a line package is
   installed: it is the same role and paths with the whole list. Its help and README
   said "exactly what a fleet lead started here would read"; they now say what it
   prints. `--json`'s `tools` and `text` are the whole list too. The heading of the
   launch's instructions still says `moxi fleet show` gives the current list, which
   stays true. Weight: small; it is what parts 1 and 3 together ask.
7. **fleet's interface number did not rise.** `moxi_fleet.api` offers the same names
   with the same signatures (`INTERFACES` stays {1, 2}); the new names are in
   `moxi_fleet.belt`, which is not the API module, and `api._parts` is private.
8. **No guard around turns' reader.** `start_text_off` logs and gives nothing where
   the stamp or turns' config does not read, and fleet calls it bare. If it ever raised,
   the lead's start row would raise with it. Weight: small.

Switches: none. Nothing is off by default and nothing needs a step after landing.
Deploy steps for the lead: none.

Without the module-shaping skill (not present here) I decided from CONTRIBUTING.md:
no new public name in the API module, a keyword-only bool, bools named as a state or a
question, the changelog bullet at the top of Unreleased, no version change.

## The cloud session

The notes copy:

- Where: `/home/user/moxi-notes`, beside the moxi checkout. Size 732M (148M of it
  `.git`); 35,102 files outside `.git`, 35,135 with it. Its clone's files carry times
  from 12:42:52 to 12:42:55 UTC, so the fetch took a few seconds at most; how long the
  whole clone took I can't tell.
- Files read, all under `notes/designs/start-line-per-package`:
  `cloud-prompt-b11.md`, `brief-b11-build-1.md`, `base-b11-1.md` (its commission
  block and rulings are the brief's; I read its two other sections, which are the next
  two files word for word), `b11-lead-brief.md`, `design-v7-b11.md`,
  `b11-slices.txt`, `b11-landing-list.md`, and the lines of `lead-notes.md` that name
  B11 or fleet. `design.md` was not needed: neither file sent me to a part of it.
- Files I was sent to that were not there: none. `b11-build.md` does not exist, as
  expected for a first builder; no earlier slice is on the branch.
- Not read: the earlier stages' build reports (`b1-build.md`, `b2-build.md`,
  `b10-build.md`). The lead's brief states what B1 and B2 left on main, and I read the
  code itself.

What this session could not do that a builder on the lead's computer does:

- The rounds commands (claim, next, check, merge-target, finish, switch): not run;
  there is no round store. No switch was to be recorded.
- The test machines: no mini-2, no mac-1, no `moxi remote run`; the Windows and macOS
  runs are owed below.
- The commit step: no `moxi repo rules`, so no Commit-Check line; commits carry a
  subject, a plain body and `[skip ci]` as their last line, under the identity this
  place already had.
- Skills: the commit skill and module-shaping are not here; CONTRIBUTING.md stood in.
- `moxi rounds check`: not run, as the brief says; the lead or the queue sends the tip.

Installed or worked around:

- `native-tls = true` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle
  copied for it, the checkout handed to it: under a minute together.
- tini by apt: about 6 seconds.
- The first `uv run` built the workspace's environment: about 15 seconds.
- Chromium was not linked for Playwright: fleet has no browser tests.
- Runs past a few minutes were started detached with a log under `/home/checker` and
  waited on; nothing of mine is still running.

Times (UTC): first command 12:42:57; last push of code 12:57:34, the report's push a
few minutes after. Of about 16 minutes of wall time, test and check runs took about 7
(the static check alone 3).

Tokens, summed once per message id from this session's transcript (the newest .jsonl
under `/root/.claude/projects`): input_tokens 72; cache_read_input_tokens 3,889,974; cache_creation_input_tokens 121,530; output_tokens 37,595; requests 38; taken 12:58:26 UTC.

## Hand-in

state: done
left: none
owed: the changed test files on Windows, at the tip, on mini-2: `uv run --locked python -m pytest packages/fleet/tests/test_line_packages.py packages/fleet/tests/test_cli.py packages/fleet/tests/test_belt.py packages/fleet/tests/test_api.py packages/fleet/tests/test_start.py -q`
owed: the same files on macOS, at the tip, on mac-1: `uv run --locked python -m pytest packages/fleet/tests/test_line_packages.py packages/fleet/tests/test_cli.py packages/fleet/tests/test_belt.py packages/fleet/tests/test_api.py packages/fleet/tests/test_start.py -q`
owed: the round's check of the tip: `moxi rounds check moxi/start-line-per-package B11 --wait`

Both slices are built: S1 in 715c33da with its follow-up 51a1d26d, S2 in 191786ea, on
`claude/cloud-build-slp-b11`, three commits over the base 0495bbb9de. Nothing is
uncommitted but this report, which is the branch's last commit. No Firefox, WebKit or
render run is owed: fleet has no browser tests and no page file changed. The builder
does not finish: the lead queues the finish after the check. Decisions 2 and 4 above are
the two for the lead to read first.

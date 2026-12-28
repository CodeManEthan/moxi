# Build report: moxi/fixes-sessions-1, stage B1

Built in a cloud session on the branch `claude/cloud-build-fxs1-b1`, from the base
`a9fd9aa19d87db055505f0c1fcf971290074dc2d`. The brief names this report `b1-build.md` in
the round folder; here it is `CLOUD-REPORT.md` at the root of the repository.

## The fixes, one line each

| Fix | Result | Commit |
|---|---|---|
| sessions-live-folders-follow-the-shell | made otherwise: the default folder is added only when it exists, and three files beyond the named four changed (below) | `ba7552fd`, test names in `4f4d7087` |
| sessions-retention-byte-order-mark | made as written | `9fae6b84` |
| thread-box-squeezed-under-open-levels-panel | left out: it needs a behaviour its text doesn't name or a file of another package, and nothing here can show the page (below) | none |

## Slice 1: every fix of small-fixes.md

### sessions-live-folders-follow-the-shell: made otherwise

Commit `ba7552fd` "sessions: keep the default folder live when the shell names another",
and `4f4d7087`, which only renames its five tests.

What it built:

- `source.py`: `_default_env` and `_default_root`, both private. For Claude Code and
  Codex, while the harness's home variable is set and not empty and no root setting
  (`claude.projects`, `codex.sessions`) names the root, `_roots_of` adds the root the
  harness uses with the variable unset, as live, after the accounts' roots and before
  Cowork, the stores and the archives. The own root stays first. A default folder the
  `archives` setting names is then live and is not listed as an archive too: the existing
  archive loop already leaves out a folder that is live.
- `retention.py`: `account_envs` adds the default config folder the same way, after the
  accounts, with an environment that lacks the variable.
- `README.md`: the one-root line now holds for no account rows and the variable unset,
  and a new paragraph says the default folder stays live, and that a folder only the
  variable names should be listed as an account. Two other passages that list the roots
  and the retention answers name the default folder too.
- `CHANGELOG.md`: one bullet under Unreleased, as CONTRIBUTING.md asks of every change.

How it differs from the fix's text, and why:

1. **The default folder is added only when it exists** (`~/.claude/projects` or
   `~/.codex/sessions` for the roots, `~/.claude` or `~/.codex` for retention). The text
   says to add it; it doesn't say whether a folder that isn't there counts. Added
   always, 26 tests of the package went red: a shell that sets the variable on a machine
   whose default folder was never made got "projects root does not exist (unmounted?)"
   on the Sessions page and the page's state `error` in place of `up`, and the retention
   lines would name a folder that isn't there. A person who only ever used the variable
   would see an error after this fix. The guard's list (`existing_only=False`) still
   holds the default root whether or not it exists, as it holds the stores. Weight:
   small. It forecloses nothing: dropping the `is_dir()` test adds the folder always.
2. **`cli.py` changed, which the fix doesn't name.** `moxi sessions root` labelled every
   live root after the first as "the core accounts list". The default root is not from
   that list, and the notes' entry names `moxi sessions root` with the variable unset and
   set as the evidence, so the command now says "the harness's default folder" for it.
3. **`tests/test_cli.py` and `tests/test_accounts.py` changed, which the fix doesn't
   name.** Three tests there pin the root list with the variable set in a home whose
   default folder exists (`test_root_names_claude_config_dir`,
   `test_root_names_codex_home_and_xdg_data_home`,
   `test_account_homes_expand_tilde_from_the_handed_env`). Each now expects the default
   root as well. No assertion was loosened: each gained the one entry.
4. **`CHANGELOG.md` changed**, by CONTRIBUTING.md's rule, not the fix's file list.
5. The retention tests for this fix are in `tests/test_source.py`, the file the fix
   names, not in `tests/test_retention.py`.

A config that names the root is read for any environment handed in, not only this
process's own: with `claude.projects` set, no default root is added, also where a
caller (the guard) hands `_roots_of` an environment.

Tests added, all in `packages/sessions/tests/test_source.py`, each for Claude Code and
Codex (10 cases):

- `test_the_live_roots_are_the_same_with_the_variable_set_and_unset`
- `test_the_default_root_named_as_an_archive_stays_live_with_the_variable_set`
- `test_a_root_the_config_names_adds_no_default_root`
- `test_a_default_root_that_does_not_exist_is_not_read_beside_the_variables`
- `test_retention_reads_the_default_dir_beside_the_one_the_variable_names`

Against the code without the fix, 6 of the first version's 8 cases failed (the live
roots, the archive case and the retention case, each for both harnesses). The two
"config names the root" cases pass without the fix by design: they hold the condition
that adds nothing. The two "does not exist" cases were added after that run and also
hold a condition that adds nothing.

### sessions-retention-byte-order-mark: made

Commit `9fae6b84` "sessions: read retention settings past a byte-order mark".

`retention.py` `_claude` and `_muse` decode with `utf-8-sig`. Two tests in
`packages/sessions/tests/test_retention.py`:
`test_claude_reads_a_settings_file_that_starts_with_a_byte_order_mark` and
`test_muse_reads_a_settings_file_that_starts_with_a_byte_order_mark`. Both fail without
the fix (run: 2 failed, 36 passed) and pass with it. The Muse test calls `_muse` with
`system="linux"`, so it also runs on Windows, where `_muse` otherwise reads no file. A
changelog bullet went in with it.

### thread-box-squeezed-under-open-levels-panel: left out

Nothing was changed for it. What I found, from the code and the render finding (L50 in
`designs/new-lead-settings/render-b6.md`), with no browser to confirm it:

- `thread-page.ts` has no pane as high as the window and no box that "gets what is
  left". Its host is `display: block`, the thread list has no height or overflow rule,
  and the only window-bound part is the message dock, `position: sticky; bottom: 0`.
  The shell's own window-high layout (`#moxi-shell[data-panels]` in ui's `shell.css`)
  applies only while a side panel is drawn.
- The finding says tile 2 starts lower in the thread, so the page is taller than the
  window and scrolls as a whole already. The strip of about 125 px is the space between
  the tall head (levels panel open, to about y 590) and the sticky dock at the foot of
  the first window (about y 746 of 900).
- The records "in no tile" sit between y 727 and 900 of the page. The shot tool
  (`_tiles` in ui's `testing/browser.py`) takes each tile as a clip of one full-page
  capture without scrolling, so the sticky dock is painted once, at the foot of the
  first window, over those records, and tile 2 starts under it. That is my reading of
  the code; I could not run it.
- So the two likely fixes don't fit this file. A floor height does nothing to a list
  that already has its whole height. "Let the page scroll as a whole" is what it does.
  What would change the picture is one of: un-sticking the dock while the head takes
  more than a share of the window, capping the open levels panel's height, or having
  the shot tool scroll to each tile. The first two are behaviours the fix's text
  doesn't name, and the third is a file of another package (ui). The lead's note says
  to leave such a fix out.
- A change to this page could not be checked here either: there is no browser, and
  the fault is only visible in a picture.

The entry also says to mend it together with
`thread-head-box-squeezed-under-waiting-requests`, which is not on this round's list.

For the lead: `moxi rounds fix back moxi thread-box-squeezed-under-open-levels-panel
--reason "needs a behaviour its text doesn't name (dock or levels panel height) or a
change to ui's shot tool; see the B1 build report"` was not run (no round store here).

### Tests and checks

All from the repository's root, as the non-root user, `-p no:cacheprovider`, bounded with
`timeout -s INT -k 30`.

| Run | At | Result |
|---|---|---|
| `uv run --locked python -m pytest packages/sessions/tests -n 2 -q` | fix 1, first form (folder added always) | 26 failed, 3206 passed, 13 skipped, 80 s: the failures that led to "only when it exists" |
| same | fix 1, exists-only, before the three pinned tests were updated | 3 failed, 3231 passed, 13 skipped, 72 s |
| same | fix 1 as committed | 3234 passed, 13 skipped, 77 s |
| same | `9fae6b84` (both fixes) | 3236 passed, 13 skipped, 75 s |
| same, started detached (no claude process above it) with `-rs` | `9fae6b84` | 3236 passed, 13 skipped, 70 s |
| `pytest packages/sessions/tests/test_source.py -q` | `4f4d7087` (after the renames) | 33 passed |
| `uv run --locked moxi-dev check --static` | `9fae6b84` | exit 1: names failed on my five test names (MX3, "folder" in a definition) |
| `uv run --locked moxi-dev check --static` | `9fae6b84` plus the renames, the tree of `4f4d7087` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass; 214 s |
| `uv run --locked moxi-dev check --only lint` | `9fae6b84` | exit 1, "lint fail (moxi-dev)": `packages/moxi-dev/tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from the dependency definitions`. sessions' import rules and deptry pass |
| `uv run --locked ruff check` on each touched file | before each commit | All checks passed |
| `uv run --locked moxi-dev check --only names sessions` | before commits 1 and 2 | exit 0, and it missed the MX3 names the static check then found; I trust the static run |

Notes on the runs:

- The suite was run again after the second fix because code changed (`retention.py`).
  The detached run of the same tree was made to run tests that skip when a claude
  process is above them; none of the 13 skips is of that kind. All 13 are Windows-only
  tests (`test_archives_windows.py` 8, `test_cloud_checkout.py`, `test_cloud_list.py`,
  `test_cloud_reads.py`, `test_muse_read.py`, `test_opencode.py` 1 each).
- The whole suite was not run again at `4f4d7087`: that commit only renames five test
  functions, and their file passed (33) after it.
- The lint failure is in a file of moxi-dev that this build did not touch. I did not
  run lint at the base, so "red at the base too" is inferred from that, not measured.
- No test I added waits on time, a process or a socket, so the five repeats don't apply.
- No timed test failed on its bound.
- The web package was not built or unit-tested: no file under `web/` changed.

### Changed test files, for the runs on Windows and macOS

- `packages/sessions/tests/test_source.py`
- `packages/sessions/tests/test_retention.py`
- `packages/sessions/tests/test_cli.py`
- `packages/sessions/tests/test_accounts.py`

Owed, since neither machine can be reached from here (the forms are the ones the
round's check brief gives):

- Windows: `/home/jpluto/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 -- uv run --locked --all-packages pytest packages/sessions/tests/test_source.py packages/sessions/tests/test_retention.py packages/sessions/tests/test_cli.py packages/sessions/tests/test_accounts.py -n 2 -q -p no:cacheprovider`
- macOS: `SSH_AUTH_SOCK=/run/user/1000/ssh-agent.socket moxi remote run --system-temp --env UV_PYTHON=3.12 mac-1 -- uv run --locked --all-packages pytest packages/sessions/tests/test_source.py packages/sessions/tests/test_retention.py packages/sessions/tests/test_cli.py packages/sessions/tests/test_accounts.py -n 4 -q -p no:cacheprovider`

What to look at on Windows: `test_cli.py`'s `env` fixture sets `HOME` and not
`USERPROFILE`, and the two tests I changed there now expect the default root under that
home. The neighbouring Grok assertion already places a root under the same home on every
system, so I expect them to hold, but it is not run.

### What the next builder must know

- `_default_env` and `_default_root` in `source.py` are private; `retention.py` and
  `cli.py` import them from the package itself, as `readguard.py` imports `_roots_of`.
  No public name, `__all__` entry, route, setting or event type was added.
- With the variable set and the default folder present, Claude Code and Codex now give
  two retention answers where they gave one, so each names its folder in its lines.
- Dependents of sessions were not run here (memory and whatever else reads
  `source.roots()`); the batch CI runs them.

## Decisions the design left open

1. **A default folder that does not exist is not added.** Weight: small, but it is the
   one place the build departs from the fix's wording. Forecloses nothing. Reason and
   the 26 failures above.
2. **A root setting leaves the default folder out for every environment**, not only for
   a read with no environment of its own. Weight: small. Forecloses nothing.
3. **`moxi sessions root` says "the harness's default folder"** for the new root: new
   output text in a `from` field that already exists, no new field. Weight: small.
   Forecloses nothing; a reader that matched on "the core accounts list" for every
   second root would now see another value for this one.
4. **The third fix is left out**, as above. Weight: it is the lead's call what replaces
   it; nothing was shipped that narrows the choice.

No new restriction and no lost capability. No switch: nothing is off by default and no
step is needed after landing. No deploy step.

Without the commit skill and `moxi repo rules`: commits follow the form in `git log`
(`package: subject`, a plain body), with no trailers and `[skip ci]` as the last line.
Without the module-shaping skill: no public surface was added, so I decided nothing
under it. CONTRIBUTING.md was read whole; its naming rule (`_dir`, never `folder`, in a
definition) is why the third commit exists. I read it after writing the first fix, not
before as the brief asks.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 713 MB on disk
(144 MB of it `.git`), 34,009 files outside `.git` (34,042 with it). How long its clone
took I can't tell: its folder's times are 23:16:20 to 23:16:25 UTC, the seconds before
my first command.

Files of it I read:

- `notes/designs/fixes-sessions-1/brief-b1-build-1.md`, whole
- `notes/designs/fixes-sessions-1/base-b1-1.md`, whole
- `notes/designs/fixes-sessions-1/small-fixes.md`, compared with the base brief's copy: the same text
- `notes/designs/fixes-sessions-1/lead-notes.md`, `round-note.md`, `slices-b1.txt`, whole
- `notes/designs/fixes-sessions-1/queue-fxs1-b1-vb1.md` (the check's brief), its first part and the lead's standing notes, for the command forms on the test machines
- `notes/small-fixes.md`, the two entries of this round it holds (lines 600 and 684)
- `notes/reports/sessions-archived-where-2026-12-27.md`, the first 9,000 of its 9,952 bytes
- `notes/designs/new-lead-settings/render-b6.md`, finding L50 and the decided non-findings under it

Files I was sent to that were not there:

- None is missing. `~/notes/home/moxi/small-fixes.md` is in the copy as
  `notes/small-fixes.md`, and `reports/sessions-archived-where-2026-12-27.md` as
  `notes/reports/...`. The notes' list has no entry named
  `sessions-retention-byte-order-mark` or `thread-box-squeezed-under-open-levels-panel`
  of its own; the second is told inside the head-box entry.
- The fixes cite comms messages (4611686018427465347, 4611686018427466975) and a
  session stamp (b2824ccd). Those are not files and I read none; I could go on without
  them.
- The pictures the render finding names (`tip-2/...-t1.png`) I did not look for.

**What this session could not do that a builder on the lead's computer does.**

- The rounds commands (claim, next, check, merge-target, finish, switch, fix back): none run; there is no switch to record, and the `fix back` line for the third fix is above.
- The test machines: no Windows and no macOS run; both are owed with their commands above.
- The commit step: no `moxi repo rules`, so no Commit-Check trailer; commits carry `[skip ci]`.
- Skills: no commit skill and no module-shaping skill; what I decided without them is above.
- A browser: none used, so nothing of the thread page could be seen or shot.
- `vm-static.sh`: not here; the static and lint checks ran in this sandbox directly.

**What I had to install or work around.**

- uv's certificates, the `checker` user, the uv and CA copies, `chown`, `safe.directory`, tini: about 10 s together, as the prompt lists them.
- First `uv run`: about 10 s to build the 28 packages; each `chown` of the checkout made uv build them again, a few seconds a time.
- `moxi-dev check --only names sessions` passed twice and the static check then refused five names: one more static run (214 s) and one more commit.
- The static, lint and detached suite runs went into the background by the harness's 2-minute foreground limit; I waited on their logs. Nothing of mine was running at the end.
- Two small wrapper scripts in `/usr/local/bin` (`ck`, `ckm`) hold the run-as-checker line and the scratch homes; they are outside the repository.

**Times (UTC).** First command 23:16:25. Last push of code 23:45:47; the push of this
report follows it by a few minutes (the final message has the tip). Of about 30 minutes,
about 17 were test and check runs: five whole-suite runs of 70 to 80 s each, two static
checks of about 3.5 minutes each, the lint check of about 3 minutes, and the short runs.

**Token count.** From the newest transcript under `/root/.claude/projects`, summed once
per assistant message id, taken at 23:46:13 UTC, before this report was written:

- requests: 57
- input_tokens: 110
- cache_read_input_tokens: 7,286,046
- cache_creation_input_tokens: 148,540
- output_tokens: 41,505

## Hand-in

state: done
left: thread-box-squeezed-under-open-levels-panel is left out, with its reason above; it goes back to wait
owed: the Windows and macOS runs of the four changed test files (commands above); the round's check of this tip; `moxi rounds fix back` for the fix left out

Two of the three fixes are built, in `ba7552fd` (with `4f4d7087`) and `9fae6b84`, on
`claude/cloud-build-fxs1-b1`. The third is left out and nothing of it is in the tree.
The sessions suite passes whole at the code of the tip (3236 passed, 13 skipped, all
Windows-only), the static check passes, and lint fails only in moxi-dev's own tests, a
file this build did not touch. The brief's block says the builder finishes; I hand in
all the same and did not run finish.

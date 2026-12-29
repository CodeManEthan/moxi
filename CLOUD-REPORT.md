# B11 build: publishing's `mark_public`

Stage B11 of the Home new-project form, built in a cloud session on branch
`claude/cloud-build-hpf-b11`, from base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
One slice, one commit. Machine for every run below: the cloud sandbox (Linux, 4 cores,
Python 3.12, as user `checker`).

## Slice 1: B11, the whole stage

**Commit:** `adfe9679945a43c7c794208a37d613da473cf35c`, "publishing: offer mark_public on
the link with projects". It changes the publishing package alone.

**What it built**

- `packages/publishing/src/moxi_publishing/projects_link.py`: `mark_public(project,
  github) -> list[str]`. It resolves the project's root to its repo; in a repo marked
  left out (`moxi-publishing.left-out`) it writes nothing and gives back one line that
  says why and names the command; otherwise it calls `flag.enable(project.root,
  github=github)`, the function `moxi publishing enable PATH --github OWNER/REPO` runs,
  and gives back its lines unchanged (the "marked ... public" line, repo's lines, and
  the note or warning `enable` adds, such as the empty private names list). The link's
  `INTERFACE` stays 3. The module's docstring describes the act.
- `packages/publishing/tests/test_project_add.py`: seven tests, below.
- `packages/publishing/README.md`: a short part "A repo projects makes public" under "At
  project add", and one sentence under "Leaving a repo out".
- `packages/publishing/CHANGELOG.md`: one bullet at the top of Unreleased.

**Tests added (all in `packages/publishing/tests/test_project_add.py`)**

- `test_mark_public_marks_an_unmarked_repo_as_the_command_does`: a repo with no mark;
  the flag, clean history, the three pieces and the GitHub name are set, and the lines
  equal what `flag.enable` prints for a second repo that differs only in its path.
- `test_mark_public_gives_back_every_line_the_command_prints`: with no GitHub name and an
  empty private names list, the note and the warning both come back.
- `test_mark_public_on_a_repo_marked_already_keeps_what_it_has`: a repo marked already
  keeps its pieces' settings and its GitHub name.
- `test_mark_public_leaves_a_left_out_repo_alone_and_says_why`: a left-out repo's local
  git config is byte for byte the same afterwards; the one line is checked whole, with
  and without a GitHub name; `flag.enable` itself still acts there.
- `test_mark_public_on_a_path_that_is_no_repo_raises_and_writes_nothing`: a plain folder
  and a missing path each raise `flag.Failure`; nothing is made.
- `test_mark_public_refuses_a_github_name_that_is_no_owner_and_repo`: `enable`'s own
  refusal comes through and nothing is written.
- `test_a_projects_that_reads_interface_3_loads_the_link_with_mark_public`: the projects
  of this base, which knows no such function, loads the real `moxi.projects` group with
  publishing's entry, interface 3, nothing unloadable, questions and answer intact.

No test talks to GitHub or to any network: every repo is the test's own copy of the
package's template repo on disk.

**Runs**

| Run | Command (each under the sandbox's runuser/tini/timeout wrapper) | Result |
|---|---|---|
| publishing's suite at the base, before any edit | `uv run --locked python -m pytest packages/publishing -n 2 -q -p no:cacheprovider` | 1367 passed, 1 skipped, 62.5 s |
| the link's test file, after the edit | `uv run --locked python -m pytest packages/publishing/tests/test_project_add.py -n 2 -q -p no:cacheprovider` | 24 passed |
| the same file five more times, `-n 2` | same | 24 passed each of 5 (1.5 s to 7.5 s) |
| publishing's whole suite at the commit's tree | `uv run --locked python -m pytest packages/publishing -n 2 -q -p no:cacheprovider` | 1374 passed, 1 skipped, 62.1 s |
| publishing's slow tier (one whole-tree test names `packages/publishing/**`) | `uv run --locked python -m pytest packages/publishing -m slow -n 2 -q -p no:cacheprovider` | 10 passed, 72.1 s |
| names, refs, ruff, pronouns, machine | `uv run --locked moxi-dev check --only STEP packages/publishing`, once per step | no finding; names' exit code read as 0 |
| ruff on the two Python files touched | `uv run --locked ruff check <the two files>` | All checks passed |
| static | `uv run --locked moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass; 178.3 s |
| lint | `uv run --locked moxi-dev check --only lint packages/publishing` | exit 0: 4 import contracts kept, deptry clean |

Nothing was red, at the base or after. The one skip is there at the base too. The
suite was run again after the base run because code and tests had changed. The five
repeats were made because the new tests start git processes. publishing has no test
marked browser, build or render, so no browser run applies; its `live` tier was not run
(it is not this stage's, and nothing here may talk to GitHub). The static run printed
`packages: none`: its default base here is the local `main`, which is old, and
`--static` takes no `--base`; its steps read the tree all the same and passed.

**What the next stage (B4) must know**

- Read it as the link's other optional parts: `getattr(target, "mark_public", None)`
  from interface 3 on, callable or the entry won't load.
- Call it as `mark_public(project, "ACCOUNT/NAME")`; `project` needs only `.root`.
- It gives back a list of lines, never empty. A left-out repo is not an error: one line
  comes back that starts `the public mark left off: `, and the repo is not marked.
- It raises `moxi_publishing.flag.Failure` (projects sees a plain `Exception`, with the
  text as `str(exc)`) for a root in no git repo, a GitHub name that is not OWNER/REPO, an
  unreadable publishing config, or a git or repo step that fails. That is the row "the
  check couldn't be switched on".
- It runs git and repo's registering in process and takes no time limit of its own.

## Decisions the design left open

1. **A path that is no repo raises, it gives back no line.** Small. `enable` raises
   there, `answer` on the same link raises too, and section 6.3 has a row for a mark that
   can't be set, which B4 fills from the exception. Forecloses nothing.
2. **The left-out line's words.** Small. It reuses the link's own sentence for a left-out
   repo: `the public mark left off: ROOT is left out of project add
   (moxi-publishing.left-out); to turn it on there, moxi publishing enable ROOT --github
   OWNER/REPO` (the `--github` part only when a name was given). The form shows it as it
   is. Forecloses nothing; the words can change without touching B4.
3. **A repo marked already runs `enable` again**, as the command does, and is not
   short-cut. Small. It keeps "by the same function" literal, and `enable` already keeps
   what a marked repo has. Forecloses nothing.
4. **`github` may be None.** Small. `enable` then uses the name the repo knows or reads
   it from a GitHub `origin`. B4 always has the name; nothing depends on None.
5. **`module.py` is unchanged.** Small. Its `OPTIONAL` text for projects speaks of the
   questions at project add, which is still true; the act is described in the link's
   docstring, the README and the CHANGELOG. This keeps the stage at its four files.
6. **The older-projects test asserts nothing about what projects lacks.** Small. It
   proves the projects of this base loads the link; it does not assert that projects'
   `Contribution` has no `mark_public`, so B4 can add the reading without editing
   another package's test.
7. **Without the module-shaping skill** (not in the sandbox) the public surface was
   judged by CONTRIBUTING.md: the name is the design's and says what it changes; the
   parameter names are the design's; the link has no `__all__` or marked list to add to;
   no config key, flag, verb or setting is new.

No switch was added: nothing is off by default and nothing needs a step after landing.
No deploy step. No question for the operator. No page file changed, so no render test
is owed by this stage. The check (`moxi rounds check`) was not run: it is the lead's or
the queue's.

Not read: the earlier stages' build reports (`b1-build.md`) and `lead-notes.md` whole.
B11 waits for no stage; of `lead-notes.md` the parts that name B11 or `mark_public` were
read (the Q2 note and the fold after the go).

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 731M, 35079
files (outside `.git`). How long its clone took can't be told from inside; its
`.git/HEAD` is stamped 12:12:39 UTC and moxi's 12:12:57. Read, all under
`notes/designs/home-project-form/`: `cloud-prompt-b11.md`, `brief-b11-build-1.md`,
`base-b11-1.md`, `note-b11.md`, `b11-commission.txt` (whole); `design.md` (section 1's
start, 6.2 to 6.4, 9.5's end, 10, 11, the data block's entries for B11, E12 and C9, and
the paragraph of 8.2 on `on_removed`); `lead-notes.md` (the parts named above). No file
the brief, the note or the design sent me to was missing.

**What this session could not do that a builder on the lead's computer does**

- The rounds commands (claim, next, check, merge-target, finish, switch): no round store.
- Windows and macOS runs: no mini-2, no mac-1; owed below.
- The commit step: no `moxi repo rules`, so no Commit-Check trailer; the message is in
  the repo's style, with no trailers.
- Skills: module-shaping and commit were not here; CONTRIBUTING.md was read instead.

**Installed or worked around**

- `/etc/uv/uv.toml` with `native-tls = true`, user `checker`, uv and the CA bundle
  copied, the checkout handed to checker, `safe.directory`: under 10 s.
- tini by apt: about 6 s.
- `uv sync --locked`: about 3 s; each later `uv run` rebuilt the 29 editable packages
  (a few seconds each).
- Two wrapper scripts under `/home/checker` (`run.sh` for pytest, `probe.sh` for
  `moxi-dev`, with HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME in
  `/home/checker/scratch/home`): about a minute to write.
- `moxi-dev check --static --base REV` is refused (`--static` takes no `--base`): one
  lost run of a few seconds; run again plain.
- Chromium was not linked for Playwright: publishing has no browser test.
- Three runs went detached with a log under `/home/checker` (the base suite, the static
  and lint pair, the slow tier); each was waited for, and nothing of mine was running at
  the end.

**Times (UTC, 2026-12-29).** First command 12:12:44. The slice's push 12:27:59; the
report's push follows this file's commit (the final message has the tip). Of about 15
minutes to the slice's push, about 11 were test and check runs or waiting on them.

**Token count.** From the newest transcript under `/root/.claude/projects`, summed once
per message id at 12:28:05 UTC, before this report was written: input_tokens 52,
cache_read_input_tokens 2462145, cache_creation_input_tokens 91451, output_tokens
14848, requests 27.

## Hand-in

state: done
left: none
owed: Windows, publishing's suite at the tip: `uv run --locked python -m pytest packages/publishing -n 2` (under `timeout -s INT -k 30 900` or the machine's own bound)
owed: macOS, publishing's suite at the tip: `timeout -s INT -k 30 900 uv run --locked python -m pytest packages/publishing -n 2`
owed: the check at the tip, by the lead or the queue: `moxi rounds check moxi/home-project-form B11 --wait`
owed: the commit step's Commit-Check, if the lead wants it on the commit: `moxi repo rules` in the worktree

B11 is built in one commit, `adfe9679945a43c7c794208a37d613da473cf35c`, on
`claude/cloud-build-hpf-b11`, which starts at `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`;
the lead's branch for it is `publishing-mark-public`. Nothing is uncommitted but this
report, which is its own last commit. The builder does not finish: the lead queues the
finish after the check. Firefox, WebKit, a render set and pictures do not apply: the
stage changes no page and publishing has no browser test.

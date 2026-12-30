# Build report: past sessions in a cloud session, stage B2 (cloud session)

This is the stage report the brief asks for in the round's folder (`b2-build.md`). Here it is written as `CLOUD-REPORT.md` at the root of the moxi repository, on branch `claude/cloud-build-cps-b2`.

**git 2.43 against the lead's trial (git 2.56).** No step behaved differently here. With git 2.43.0 the four steps (`fetch --depth 1 --filter=blob:none origin HEAD`, `sparse-checkout set --no-cone --stdin`, `checkout -q --force --detach <commit>`, `clean -fdxq`) and the clone (`clone -q --depth 1 --filter=blob:none --no-checkout`) did what the trial says. In the cut-off test (60 rounds), every call after a cut left exactly the wanted files with the commit's content, and the clone never had to be made again. Kills landed while git was running in the fetch, the sparse step and the checkout. Two checks that the test catches a broken recipe:
- Without `--force` on the checkout, the test goes red.
- Without the lock-file clearing, the old test stayed green, because the fallback rebuilt the clone. The test now also asserts that the recovering call never rebuilds the clone, and it goes red: "round 7: the clone was made again".

Base: 5af33e29653011a000057d782982955f69b9da8b. Branch tip at hand-in: the `cloud report` commit after 9e005e01b.

## S1: the clone and the list

**Commit:** ebdaccddd `cloud: list a project's past sessions from its sessions repo`.

**What it built** (all in packages/cloud):
- **`repos.py`** gets three new row keys:
  - `sessions_repo`: `owner/name`, and one of the `REPO_KEYS`.
  - `sessions_folders`: a list of absolute Linux, macOS or Windows paths. `~/x`, relative paths and non-strings are refused.
  - `sessions_days`: a whole number above 0, not a bool. Unset gives `DEFAULT_DAYS = 14` through `repos.days(row)`.

  `row_problem` now checks each key by its own type. `rows()` keeps only well-typed fields. A row without the keys reads as before.
- **New `past_sessions.py`**:
  - **Matching folders:** `inside()` compares each path as a path of its own system: `ntpath` for drive and UNC paths, `posixpath` for `/...`. A folder that only shares a prefix with a project folder is not inside.
  - **Reading the list:** `read_list()` reads `sessions.jsonl` and passes over unusable rows. `project_sessions()` applies the folders and the limit, newest first. A session is listed while its `changed` is strictly younger than `days` × 86,400 s.
  - **The command's own clone:** it lives at `<cloud state>/past-sessions/<owner>--<name>`, beside `.new`, `.lock`, `.gits` and `.pulled.json` files.
  - **Every call, under `moxi.files.lock`:**
    1. End a git an earlier run left alive. Its pid and start time are in `.gits` while it runs; `proc.alive` and `proc.end_tree` work on Windows too.
    2. Remove a left `.new` and every `*.lock` in `.git`.
    3. Run the four steps (`refresh`).
    4. On any other failure, rebuild once.
  - **When git is refused:** the two `attach:` lines and exit 3.
- **`cli.py`:** the `past-sessions` verb, with no argument and with `--json`. Outside a cloud session it refuses with exit 1. It exits 75 when the lock is held.

**Tests** (`packages/cloud/tests/test_past_sessions.py`, 43 at S1, on a made-up local bare repo):
- the keys are set and read;
- an old row works as before;
- 9 bad values are refused;
- 19 cases for both path forms;
- the limit's edge and another project;
- unusable list rows;
- refusal outside a session;
- refusal without the repo or the folders;
- the list (project only, within the limit, `backup/`, not the `-old` folder, the last line, `--json`);
- the row's days;
- the refused clone's two lines and exit 3;
- a refresh;
- a left `.new` and left lock files (`index`, `HEAD`, `config`, `shallow`, a ref, an `objects/info`), with the clone kept;
- a living git of an earlier run ended before clearing;
- a second run that waits, then names the holder's pid, exit 75;
- a whole clone the command didn't make stays byte- and mtime-identical and is never named;
- the cut-off test: 60 rounds, cut in the clone, fetch, sparse, checkout or clean by SIGKILL (TerminateProcess on Windows) or by a git left running, a file cut short by hand every third round; every file's content is compared with the commit.

**Runs (Linux sandbox, 4 cores, git 2.43.0, Python 3.12, `-n 2`):**
- Whole `packages/cloud` before the module-contract fix: 3 failed, 2059 passed, 71 skipped, in 243 s. The fix (`files.replace` for the clone's rename) was then checked with `test_contract.py`, `test_past_sessions.py` and `test_settings.py` all green.
- Two reds are not this build's:
  - `test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]` is red at the base too (a run in a base worktree: 1 failed).
  - `test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it` is red at the base when it runs in this checkout. It passes at the base in a worktree elsewhere. It reads the checkout's parent folder, which here holds the moxi-notes clone with its marker, so it comes from where the sandbox put the checkout.
- `moxi-dev check --only names|refs|pronouns|machine|times|starts|ruff packages/cloud` and ruff: clean.

**What the next slice must know:** `pull` reuses `_locked`, `refresh` and `place`. Pulled sessions are kept in `.pulled.json`, written only after a part ends well.

## S2: the pull and what stands around it

**Commit:** 9e005e01b `cloud: pull past sessions whole and tell the session of them`.

**What it built:**
- **`past_sessions.pull`:**
  - IDs may be given whole or as a start that fits only one, matched against every row of the list. `--all` takes every listed one.
  - `resolve` refuses with every reason: no such session; the start of more than one; another project's (started outside `sessions_folders`); older than the limit (with its last line's time and the key that sets it). Nothing is pulled then.
  - Parts of about `PART_BYTES` (200 MB) by the list's sizes, each a sparse set, a checkout (5 minutes) and a clean. Each part's line is said when it is done, and `.pulled.json` is written after each one, so a second `--all` goes on.
  - `left_out` files become `!/path` patterns, and each is named: `left out of <id>: <path> (the repo holds it back)`.
  - `add_archives` adds the folder above each pulled project folder to sessions' `claude.archives`, keeping what is there: for a typical repo the clone and `clone/backup`.
  - It prints `moxi sessions read <id>` for each. `--json` gives `pulled`, `parts`, `archives` and `archives_skipped`.
- **`setup.py`:**
  - `sessions_line`: `past sessions: moxi cloud past-sessions lists this project's from the last <days> days`, said right after the attach lines. There is no `attach:` line for that repo, and it doesn't count as a repo to attach.
  - `data_repos` takes `sessions_repo`.
- **`gate.py`:** `_repo_sets` takes `sessions_repo` as a data repo. The docs of `gate.py` and `triggers.py` and the `triggers_guard.round` doc in `settings.toml` now name it.
- **`start.py`:** unchanged. Its `data_repos` and its link leave the sessions repo out (tested).
- **`script.py`:**
  - `wants_sessions(rows)`: with a readable row setting `sessions_repo`, sessions is installed in the session part with `secrets` added to any configured extras, once. The flag goes through `unreleased` and `_guards_part` too, so sessions is never installed twice.
  - The row is carried as before: `_row_value` writes the list and the number as JSON, which reads back as TOML (tested with a Windows path).
- **README:**
  - the command in the table and in "Where each piece runs";
  - the row's keys;
  - a new section "Past sessions" with "The repo's layout" (section 2's fields, `left_out` included) and "The command's own clone" (the rules);
  - the trigger gate's data repos.
- **CHANGELOG:** one bullet.

**Tests** (12 more in `test_past_sessions.py`, 55 in all; 3 in `test_setup.py`, 1 in `test_start.py`, 2 in `test_script.py`):
- a pull by a start of an id: only that session's files in the clone, `claude.archives` set, and `moxi sessions read <id>` (sessions' own CLI, in process) opens it and shows its text;
- archives keep `/old/archive`, add the clone and `backup/` once, and a repeated pull adds nothing;
- five refusals with their reasons, nothing pulled;
- ids together with `--all` refused;
- `left_out` named and absent, then brought when a later list drops it;
- `--all` in parts, cut in part 2, and the second `--all` goes on with the remaining parts;
- the JSON of a pull;
- a pull fetches exactly the asked sessions' blobs in one new pack;
- the setup line with the row's days and no attach line; no line without the repo; the data repo in setup and the gate;
- the start link without the repo;
- the script with sessions and secrets, and the row round-tripped; sessions once with configured extras plus secrets.

**Runs (same machine):**
- Whole `packages/cloud`, `-n 2`: 2 failed (the two above, not this build's), 2078 passed, 71 skipped, in 251 s.
- The tests that wait on processes and cuts (`-k "cut or living_git or second_run or second_all or lock_files"`, 5 tests) ran 5 times under `-n 2`: 5 passed each time.
- `moxi-dev check --only names|refs|pronouns|machine|times|starts|ruff packages/cloud`: clean.
- `moxi-dev check --only lint packages/cloud`: import contracts 3 kept, deptry clean, exit 0.
- `moxi-dev check --static`: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass, exit 0. It was run with the local `main` set to the base for the run and set back after; nothing was pushed.
- `-m browser packages/cloud`: 2151 deselected. The package has no browser tests, and no page changed.

## Decisions the design left open

1. **How a refusal is told from a network failure** (minor; forecloses nothing). git runs in the C locale, and a clone or fetch is "refused" when its error text holds one of `REFUSED_WORDS`. Among them are "could not read username", "terminal prompts disabled", "repository not found", "could not read from remote repository" and an HTTP 401, 403 or 404. A failure is "network" when the text holds one of `NETWORK_WORDS`. Anything else is "other", which rebuilds the clone once. The probe saw exit 128 with no credentials before attaching, which these words cover. The live proof will show the exact words in the cloud.
2. **The look for a living git** (minor). One `.gits` file holds the pid and start time of the one git running. The next call ends it with `proc.end_tree`, which signals the process group on Linux and macOS and walks the descendants on Windows. A git child whose parent git already died is not found that way; it would hold no lock git checks. If it can't be ended within 10 s, the call refuses and clears nothing.
3. **What "already pulled" is** (medium; forecloses nothing). It is `.pulled.json`, written only after a part ends well, so a cut part's files are cleaned by the next call. A pulled session takes its newest list row (its `left_out`) when it has one. A pulled session that has left the list is kept with its recorded `left_out`, not dropped. A list call re-places pulled sessions too.
4. **An id refused among several** refuses the whole call, and nothing is pulled (minor).
5. **The other-project refusal** names no folder of the other project, only that it was started outside `sessions_folders` (minor).
6. **The lock wait** is `LOCK_WAIT_S` = 300 s, one part's time. A timeout exits 75 with the holder's pid (minor).
7. **Small choices:**
   - The list line format: changed, started, size, id, name, with `(pulled)` marks. Sizes are in decimal KB, MB and GB.
   - `--json` adds `pulled` per row.
   - The default branch is fetched as `origin HEAD`.
   - The project is the session record's, else worked out as setup does.
   - `sessions_folders` refuses `~` paths.
   - The setup line sits right after the attach lines.
8. **The CHANGELOG bullet is in S2,** as the slice list puts it, so the S1 commit carries none.

No restriction or lost capability beyond the design was added.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the checkout. 763 MB, 36,800 files. How long its clone took can't be told from here.
  - **Files read whole:** `notes/designs/cloud-past-sessions/` `cloud-prompt-b2.md`, `brief-b2-build-1.md`, `note-b2.md`, `design.md`, `cutoff-trial.py`, `slices-b2.txt`, `lead-notes.md`, `draft-notes.md`.
  - **Files read in part:** `base-b2-1.md` (its commission and the start of the design excerpt, which `design.md` holds whole); `round-note.md` (a grep for the findings L11 to L13).
  - **Files missing:** none of those the brief, the note or the design named. Earlier stages' build reports: none exist, since this is the round's only build stage in this repo.
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store. No switch was added; the deploy steps are below.
  - Windows (mini-2) and macOS (mac-1) runs: written below as owed.
  - The commit step's `moxi repo rules` and its Commit-Check trailer: commits are in the repo's style, with no trailers, and end `[skip ci]`.
  - Skills: the module-shaping and commit skills aren't here. In their place I read CONTRIBUTING.md and followed it: units in names, `*_dir`, `noqa: MX3` only on the design's own key and field names, CHANGELOG at the top of Unreleased, `__all__` added where the modules keep one, sorted.
- **What I had to install or work around:**
  - `/etc/uv/uv.toml` native-tls, the `checker` user, uv and the CA bundle copied: about 1 minute.
  - `tini` with apt, in the background: about 1 minute.
  - A uv environment rebuild before each run, because files were chowned back to `checker`: about 15 s a run.
  - A base worktree for the base's reds, removed after.
  - The local `main` moved to the base for `--static`, which can't take `--base`, and put back.
  - Detached notes watchers left by `test_setup`, about 20 across all runs, base runs included, each stopped by its pid. That leak is the existing tests' and is not this build's.
  - The Playwright symlink was not needed: the package has no browser tests.
- **Times (UTC):** first command 10:54:57. First push 11:17:35 (S1). S2 pushed 11:35:31. The report's push follows at about 11:47. Of about 52 minutes, about 30 went to test and check runs: three whole suites of about 4 minutes each, the static check about 3 minutes, lint about 2 minutes, the repeats about 3 minutes, and short runs.
- **Tokens:** from this session's transcript, `/root/.claude/projects/-home-user/<session>.jsonl`, summed once per message id at 11:35:54 UTC:
  - input_tokens 187
  - cache_read_input_tokens 17,703,794
  - cache_creation_input_tokens 231,703
  - output_tokens 88,928
  - 99 requests

## Deploy steps for the lead (after landing, design section 7)

1. Install Moxi with this build on the home computer: its cloud module refuses a row with a key it doesn't know.
2. Set the project's `repos` row with `sessions_repo`, `sessions_folders` and, if wanted, `sessions_days`.
3. Move cloud's `install_from` to a commit that holds this build.
4. Print `moxi cloud script`, which the operator pastes into the environment's Setup script box.
5. The live proof in a new cloud session.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, from the worktree: `uv run --locked python -m pytest -n 2 packages/cloud/tests/test_past_sessions.py packages/cloud/tests/test_setup.py packages/cloud/tests/test_script.py packages/cloud/tests/test_start.py` (the new and changed test files)
owed: macOS run on mac-1: the same command
owed: the scoped cloud check of the tip: `moxi rounds check moxi/cloud-past-sessions B2 --wait`
owed: Firefox and WebKit runs: none apply, since packages/cloud has no browser tests (`-m browser` selects none); no page changed, so no render set or render test is owed
owed: the live proof in a real cloud session after both stages land, by the lead (section 7, step 6)

Both slices are built and pushed in two commits on `claude/cloud-build-cps-b2`. Two tests in packages/cloud are red, neither from this build:
- `test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]` is red at the base too.
- `test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it` fails only because this checkout's parent folder holds a notes clone.

The builder's finish is left to the lead's queue, as the brief says.

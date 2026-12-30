## Fix pass (cps-b2-f2)

Base: 72033156453c (the same files as 0367360ce2). The fix commit is `11c791f6b` on `claude/cloud-build-cps-b2-f1-cps-b2-f2`. Only `packages/cloud` changed: `src/moxi_cloud/past_sessions.py`, `tests/test_past_sessions.py`, `README.md` and `CHANGELOG.md`.

- **Merge:** none. The lead's note says no merge of main, so main was neither fetched nor merged.
- **L24 (major), fixed.**
  - **What changed (a):** `place()` now calls a new `hold_bytes(clone)` before every sparse set, checkout and clean, on every system. It writes `NO_CONVERSION` (`* -text -ident -filter -working-tree-encoding`) into the clone's own `.git/info/attributes`, using its long form and `files.atomic_write`. That file ranks above the repo's `.gitattributes` and above every git setting. No `-c` option was added, and no global or system git setting is changed. A new clone is made `--no-checkout`, so the file is there before its first checkout, and it is written again before every later one.
  - **How files in an older clone get their bytes back:** writing the attributes file alone does not rewrite a file that already stands. I tried this in a throwaway repo with core.autocrlf=true and a non-racy index: after the attributes file was written, `git checkout --force` of the same commit left the CRLF file as it was, because git's index takes it as clean. So when the attributes file doesn't already hold exactly that line, `hold_bytes` first removes everything in the work tree except `.git`, then writes the file. The checkout that follows writes each pulled file again from the local objects. Nothing is fetched again, because the sparse set and the index's skip-worktree bits stay.
  - **Why not drop `.git/index` instead:** I tried it. A checkout with no index ignored the sparse set and checked out every path of the tree. With `blob:none`, that would fetch the whole repo.
  - **Cuts:** the order (empty the tree, then write the file atomically) holds under a cut. A cut before the write empties the tree again next time. A cut after it leaves files missing, which the checkout restores.
  - **Tests (b), each shown red with (a) taken back:**
    - `test_pulled_text_holds_the_commit_s_bytes_with_autocrlf_on`: two text sessions, one with LF and one with CRLF line ends (session file, a tool result and a subagent file each). `GIT_CONFIG_GLOBAL` points at a config file of the test's own with `core.autocrlf = true`. Both a pull and a later list are checked.
    - `test_pulled_text_holds_the_commit_s_bytes_under_the_repo_s_own_eol`: the made-up repo carries a `.gitattributes` with `*.jsonl text eol=crlf` (and `*.txt`).
    - `test_an_older_clone_s_converted_files_get_the_commit_s_bytes_back`: a clone checked out with `hold_bytes` switched off under autocrlf. Its files get an old mtime and `update-index --refresh` runs, so git takes the converted files as clean. The next call must give the commit's bytes back.
  - **Red-first runs:** with the `hold_bytes` call removed, all three were red (3 failed). With only the emptying of the work tree removed, the older-clone test alone was red (1 failed, 2 passed). With the fix, all 3 passed.
  - **The made-up repo (c):** `git_cmd` now passes `-c core.autocrlf=false`. The source work tree gets the same no-conversion line in its own `.git/info/attributes`, so an `eol=crlf` `.gitattributes` committed by a test doesn't change what it commits either. `sessions.jsonl` is written with `write_bytes`. The repo now holds the same bytes on every system.
  - **README and CHANGELOG:** one line each, as the note asks: the pulled files hold the commit's bytes whatever git's line-end settings say.
- **L25 (minor), fixed (d).** In `test_a_second_run_waits_for_the_lock_then_names_its_holder`, the holder now prints `held <os.getpid()>`, and the test expects that pid in the refusal.
  - It can't be shown red here: on Linux, `Popen.pid` is the interpreter's own pid. The Windows run below is owed.
  - The sweep of the four test files found no other `Popen.pid` of a `sys.executable` child. `test_setup.py:82` compares an argv, `test_script.py:679` looks up a path, and the `Popen` in `test_past_sessions.py` (the living-git and cutting tests) starts git, which is no venv launcher. Those were left as they are.
- **The eight Windows reds, by reading (e).** The finding doesn't name the seven L24 tests, and the run's log isn't here.
  - Every test that compares `held()` with `wanted()` now meets the same bytes on both sides. This covers the list, the refresh, the left-clone, cut, pull, left-out, all-parts and long-path tests.
  - `test_a_clone_the_command_did_not_make_stays_as_it_was` clones the user's copy through `git_cmd`, now without conversion. It only compares that copy before and after, and the command never touches it.
  - `test_a_left_clone_and_left_lock_files_are_cleared` uses `write_text` only for stray and lock files, which are removed or left as they are by content.
  - The L25 test reads the holder's line in text mode, which takes CRLF on Windows.
  - I found nothing whose next step would be red on Windows for another cause in this scope's kind. No test was skipped or loosened.
- **Citations moved:** none.

### Runs (all on this cloud sandbox, Linux, 4 cores; none on mini-2, mac-1, mini-1 or mac1-vm)

- Baseline at 72033156453c, `test_past_sessions.py` at -n 2: 59 passed.
- Whole cloud plain suite with the fix, `uv run --locked python -m pytest -n 2 packages/cloud/tests`: 2 failed, 2085 passed, 71 skipped in 250 s. Both reds are in files this pass didn't touch, and both are red at the base too (run alone at 72033156453c with the change stashed: the same 2 failed, 2 passed):
  - `test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it`: `AttributeError: 'types.SimpleNamespace' object has no attribute 'code'`. The test's fake `git.run` result lacks a field the code reads.
  - `test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]`: the setup script hands the value `--` to `moxi config set`, which prints its usage to stderr.
- `test_contract.py` ran within the whole suite and passed.
- Five repeats at -n 2 of the lock test and the three new tests (the lock test waits on a process): 4 passed each time, 5 of 5.
- Browser tests: `packages/cloud` has none (`-m "browser or slow or build or live"` selects 0 of 2158).
- `uv run --locked moxi-dev check --static`: exit 1. Only `tags` fails, and only on CLOUD-REPORT.md, the report file, whose finding ids it reads as tags. Everything else passes (names, ruff, refs, release, pronouns, machine, times, reads, starts).
- `uv run --locked moxi-dev check --only lint packages/cloud`: pass. `--only names packages/cloud`: pass. `ruff check` on the two touched Python files: pass.
- **Clean-up:** the whole-suite run left 6 detached `python3 -P -m moxi cloud watch --run --starter setup` processes, from the existing `test_setup` tests, the same leak the last pass met. I stopped them by their pids, each after reading its command line. Nothing of mine still runs.

### Decisions without the skills

- The commit and module-shaping skills aren't here. I read CONTRIBUTING.md and the module in their place.
  - The new constant `NO_CONVERSION` has a `#:` doc, beside `LONG_PATHS`.
  - The new helper `hold_bytes` stays in cloud, its only user.
  - The CHANGELOG bullet of the build was extended rather than given a second one.
- No switch was added.
- Emptying an older clone's work tree once is the one behaviour beyond the lead's recipe. Without it, the rule fails for a clone made before this change (shown by its test). It removes nothing but files the next checkout writes again.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the checkout. 768 MB, 37,042 files. How long its clone took can't be told from here.
  - **Read whole:** `notes/designs/cloud-past-sessions/` `cloud-prompt-cps-b2-f2-fix.md`, `cloud-brief-cps-b2-f2-fix.md` and `lead-finding-b2-l24.md`.
  - **Read in part:** `b2-build.md` (its headings and its last fix pass, with its cloud-session and hand-in sections).
  - **Missing:** none that the brief named. The Windows run's log (cps-b2-f1-far on mini-2), the throwaway-repo trial of comms:4611686018427473998 and the other comms messages are on the lead's computer. I went on from the brief's text. Without that log, the seven L24 tests can't be named one by one (point e above).
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store. No switch was added.
  - Windows (mini-2) and macOS (mac-1) runs: owed below.
  - mini-1 and mac1-vm (vm-suite.sh, vm-static.sh): the suite and the static check ran here instead.
  - The commit step's `moxi repo rules` and its Commit-Check trailer: the commit has no trailers and ends `[skip ci]`.
  - Skills (module-shaping, commit): CONTRIBUTING.md in their place, as above.
- **What I had to install or work around:**
  - The uv native-tls setting, the `checker` user, uv and the CA bundle: under a minute.
  - tini with apt: under a minute.
  - 6 detached watchers left by the existing test_setup tests: stopped by pid, under a minute.
  - Playwright's Chromium link: not needed, since there are no browser tests.
- **Times (UTC):** first command 14:56:10. Fix pushed 15:12:51. Report pushed about 15:17. Of about 21 minutes, about 10 went to test and check runs: the whole suite about 4 minutes, `--static` about 3 minutes, lint and names about 1 minute, red-first runs, repeats and short runs about 2 minutes.
- **Tokens:** from `/root/.claude/projects/-home-user/<session>.jsonl`, summed once per message id at 15:13:18 UTC:
  - input_tokens 101
  - cache_read_input_tokens 4,866,776
  - cache_creation_input_tokens 91,410
  - output_tokens 24,733
  - 54 requests

## Hand-in

state: done
left: none
owed: Windows run on mini-2, from the worktree: `uv run --locked python -m pytest -n 2 packages/cloud/tests/test_past_sessions.py packages/cloud/tests/test_setup.py packages/cloud/tests/test_script.py packages/cloud/tests/test_start.py` (only test_past_sessions.py changed in this pass; it must show L24's seven tests, L25's lock test and the three new tests green under Git for Windows' own core.autocrlf=true)
owed: macOS run on mac-1: the same command
owed: the scoped cloud check of the tip: `moxi rounds check moxi/cloud-past-sessions B2 --wait`
owed: Firefox and WebKit: none apply, since packages/cloud has no browser tests (`-m browser` selects none) and no page changed

L24 and L25 are fixed in one commit, with three new tests that were red first and a changed fixture. Two tests elsewhere in `packages/cloud` are red, and both are red at the base. The finish is left to the lead's queue.

## Fix pass (fxcl2-f1)

Branch claude/cloud-build-fxcl2-f1, started at 3d6b53845 (the first builder's
report commit; its code is the same as 62e92677e7 on the lead's computer). No merge:
the brief says this fix takes none, and main was neither fetched nor merged.

Commit: 0bdbe8bc9 cloud: the past-sessions tests ask git for a commit's files by id

- L1 (minor): **fixed** (0bdbe8bc9). In packages/cloud/tests/test_past_sessions.py,
  `Repo.tree()` now lists the commit with `git ls-tree -r -z COMMIT` (mode, type, id and
  path for each file, split on NUL and then on the first tab), and sends only the object
  ids, one a line, to `git cat-file --batch`. An id holds no newline, so a name with one
  no longer splits a request. Each answer's header is checked to be the id that was
  asked for and a blob; the output is still checked to be read to its end. No `-z` to
  cat-file. Still one git for the listing and one for the bytes.
  New test: `test_the_made_up_repo_s_tree_digests_each_file_s_own_bytes`, with files
  named `space name.txt`, `café.txt`, `plain.txt` and, off Windows, `line\nname.txt`;
  it asserts each digest is the SHA-1 of the file's own bytes. Shown failing without
  the fix: with the new test put on the old helper, it fails with
  `ValueError: not enough values to unpack (expected 3, got 2)` at the header split
  (the newline name's `line missing` answer).
- Nothing else in the build changed; the two fixes sent back to the list stay out.
- Citations moved: none.

Runs (all Linux, this cloud sandbox, 4 cores, fresh PYTEST_DEBUG_TEMPROOT each):

- packages/cloud/tests/test_past_sessions.py at -n 2: 69 passed, 2 skipped in 14.79 s
  (the first builder's tip: 68 passed, 2 skipped; +1 is the new test).
- The new test and `test_after_any_cut_the_next_call_leaves_exactly_the_pulled_paths`
  (which uses the helper and waits on processes), five times at -n 2: 2 passed each,
  12.08 to 12.55 s.
- cloud whole suite at -n 2: 2 failed, 2092 passed, 73 skipped in 264.66 s. The two
  reds are the same two the first builder found red at the base 537f9e3 as well, in
  files this pass doesn't touch:
  test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it and
  test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--].
- packages/cloud/tests/test_contract.py: 2 passed.
- cloud has no test marked browser, so no Chromium run was needed.
- `moxi-dev check --only names packages/cloud`: exit 0. `ruff check` on the touched
  file: all checks passed. (`ruff format --check` would reformat the file at the base
  too; the repo doesn't use ruff format, so it was left.)
- `moxi-dev check --static`: exit 0. `moxi-dev check --only lint`: exit 0.

New tip: 0bdbe8bc9 (then this report's commit on top).

## The cloud session

- The notes copy: /home/user/moxi-notes, 782M, 37,847 files (`.git` left out). Its
  clone time I can't tell: it was there before my first command. Files I read, all in
  notes/designs/fixes-cloud-2: cloud-prompt-fxcl2-f1-fix.md, cloud-brief-fxcl2-f1-fix.md,
  verify-b1-fxcl2-vb1.md, b1-build.md. Files I was sent to that are not there: the
  lead's comms messages and helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh)
  and the gate file the brief names live on the lead's computer; none was needed.
- Not done here that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - Windows (mini-2) and macOS (mac-1) runs, and the mini-1 / mac1-vm lanes;
  - the commit skill's `moxi repo rules` and Commit-Check trailer: commits carry no
    trailers and end with `[skip ci]`;
  - the skills: none is here; I read the repo's own commit style from git log and
    followed the brief's naming and comment rules.
- Installed or worked around:
  - /etc/uv/uv.toml native-tls, the checker user, uv and the CA bundle copied, safe
    directory: under 1 min;
  - tini from apt: about 20 s;
  - a small wrapper (/home/checker/run.sh) for the checker env, a fresh pytest temp root
    and its removal by exact path: about 1 min;
  - Playwright/Chromium: not needed (no browser tests in cloud).
- Times (UTC): first command 22:13:42; first push 22:18:51; last push at this report's
  commit, about 22:34. Test and check runs took about 14 of the roughly 21 wall
  minutes (suite 4.4 min, static and lint 4.1 min, the file and repeats about 1.5 min).
- Tokens, taken 22:32:17 UTC from
  /root/.claude/projects/-home-user/6f107b90-c3fb-5159-83df-511d72f1b75e.jsonl, each
  message id counted once: input_tokens 51, cache_read_input_tokens 1,791,627,
  cache_creation_input_tokens 51,448, output_tokens 8,478, requests 27.

## Hand-in

state: done
left: none
owed: Windows run of the changed file on mini-2: `uv run --locked python -m pytest packages/cloud/tests/test_past_sessions.py -n 2` (the newline name is skipped there; space and non-ASCII names run)
owed: macOS run of the same on mac-1: `uv run --locked python -m pytest packages/cloud/tests/test_past_sessions.py -n 2`
owed: the queue's check of the tip: `moxi rounds check moxi/fixes-cloud-2 B1 --wait`

L1 is fixed with a test that fails without it. The two reds in cloud's suite are red at
the base too. No process of this pass is left running.

## Fix pass (fxcl3-b1-f1)

Branch `claude/cloud-build-fxcl3-b1-f1`, started at `603704fb9` (the first builder's tip, the same files as `32e03c6a1e` on the lead's computer). The cloud session wrote this section.

- **Merge:** none. The brief says no merge of main, and none was made or fetched.
- **L1 (minor): fixed** in `db2ff2842` (`cloud: the past-sessions CHANGELOG entry says the limit by number`).
  - What changed: in `packages/cloud/CHANGELOG.md`, under Unreleased, the entry that brings in `moxi cloud past-sessions` said it lists the sessions "younger than `sessions_days` (14 by default)". It now says it lists "the newest of those started in one of its `sessions_folders`, up to `sessions_most` (1000 by default)". The entry above it says the same limit, so Unreleased now says one thing.
  - The two entries were not made one. The older one tells of the whole command (the repo, the pull in parts, the clone, Windows); the newer one tells of the change from days to number and of old rows. They no longer say the same.
  - Test: none. It is a docs-only finding, and the brief says no other test.
  - Search for other places: I grepped `packages/cloud/README.md` and `packages/cloud/src` (help and docstrings) for `days`, `sessions_days`, `younger`, `older than`, `age` and `recent`. The only hits are the lines that tell of a row that still holds `sessions_days` (README line 155, `repos.py` line 24, and `REPLACED` in `repos.py`), which stay as the brief says, and one unrelated README line about updates "within about two days". Nothing else needed mending.
- **Citations moved:** none.
- **New tip:** `db2ff2842` for the fix. This report is the last commit after it.

Runs, all here on Linux (cloud sandbox, 4 cores, Python 3.12), as user `checker`:

- `packages/cloud/tests/test_contract.py`, `-n 2`: 2 passed.
- The whole cloud suite at `db2ff2842`, `-n 2`: **2 failed, 2,098 passed, 73 skipped in 247 s**. The two reds are the same two the first builder found red at the base `da7565c94` and at its tip, so they are not from this pass:
  - `test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it`
  - `test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]`
- Browser tests: cloud has none marked browser, so no Chromium run.
- `moxi-dev check --only names packages/cloud`: exit 0. Also refs, pronouns, machine and times: each exit 0.
- `ruff check packages/cloud`: all checks passed.
- `moxi-dev check --only lint packages/cloud`: sync pass, lint pass, deptry clean, exit 0.
- `moxi-dev check --static` at `db2ff2842`: exit 1, because **tags failed** on one hit: `CLOUD-REPORT.md:7: tag '(B1)'`, in the first builder's report, which this report replaces. Every other step passed: refs, names, ruff, release, pronouns, machine, times, reads and starts. The "unread" lines fail nothing and are in packages this pass didn't touch.
  - This report names the finding by its id, as the brief asks. The tag step's `\bL[0-9]+\b` pattern matches that id, so `--static` at the report's commit will flag `CLOUD-REPORT.md` the same way. That comes from the report file and not from the code. At `db2ff2842` with the report left out, the tag step has nothing in the code to flag.

Decisions:

- Without the commit skill or `moxi repo rules`, I followed CONTRIBUTING.md and the repo's log style. The commit has a short `cloud:` subject, a plain body and `[skip ci]` as its last line, with no trailers and no Commit-Check line.
- I kept the two Unreleased entries apart (see L1 above).

## The cloud session

- **The notes copy:**
  - Where: `/home/user/moxi-notes`, beside the moxi checkout. Size: 809 MB, 38,735 files.
  - Its clone was there before my first command, so I can't tell how long it took.
  - Files I read: `notes/designs/fixes-cloud-3/cloud-prompt-fxcl3-b1-f1-fix.md`, `cloud-brief-fxcl3-b1-f1-fix.md`, `verify-b1-fxcl3-b1-vb1.md` and `b1-build.md`.
  - Files I was sent to that are not in the copy:
    - the comms messages the brief cites;
    - the helper scripts under the lead's tmp (`vm-suite.sh`, `vm-static.sh`, `mini2-turn.sh`) and the gate file `no-lane-here`;
    - `moxi repo rules` and the commit skill.

    None was needed: I went on from the brief's text.
- **What this session could not do that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - runs on mini-2 (Windows), mac-1 (macOS), mini-1 and mac1-vm, and `moxi remote run`;
  - the commit step's `moxi repo rules` and its Commit-Check trailer;
  - the skills (I followed CONTRIBUTING.md instead).
- **What I had to install or work around:**
  - uv's `native-tls` in `/etc/uv/uv.toml`, the `checker` user, the uv and CA bundle copies, and the tini install: about 20 s;
  - `uv sync --locked --all-packages`: under 1 min;
  - a first try at reading the tag step's hits failed for want of `SSL_CERT_FILE`; I reran it with the variable: under 1 min.
- **Times (UTC, 2026-12-31):**
  - first command 04:15:02;
  - fix pushed 04:19:08;
  - last push: this report's, right after 04:28.
  - Test and check runs took about 9 of the roughly 13 minutes of wall time: the suite about 4.5 min, lint and static about 3 min, and the smaller checks about 1 min.
- **My token count**, from this session's transcript summed once per message id, taken at 04:27:34 UTC before this report's commit:

  | Figure | Count |
  |---|---|
  | input_tokens | 42 |
  | cache_read_input_tokens | 1,369,355 |
  | cache_creation_input_tokens | 44,655 |
  | output_tokens | 6,809 |
  | requests | 22 |

## Hand-in

state: done
left: none
owed: Windows run of cloud's suite, on mini-2: `uv run --locked python -m pytest packages/cloud -n 2`
owed: macOS run of cloud's suite, on mac-1: `uv run --locked python -m pytest packages/cloud -n 2`
owed: `moxi-dev check --static` on the lead's computer at the tip, through `vm-static.sh`; here its tag step flags the report file only (see above)
owed: the scoped check at the tip: `moxi rounds check moxi/fixes-cloud-3 B1 --wait`
owed: the two reds seen here at the base and the tip, checked on the lead's computer: `uv run --locked python -m pytest packages/cloud/tests/test_notes.py packages/cloud/tests/test_script.py -n 2`

L1 is fixed by rewording the CHANGELOG, with no code change and no new test, as the brief asks. No switch was added. The lead queues the finish.

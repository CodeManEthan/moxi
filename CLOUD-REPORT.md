# Cloud report: Pi in sessions' surfaces (resume, connector, fork row, README)

## Start

- Start commit `c7c32b81f1cde2382e970bb3cc05f588933baab8`; `git rev-parse HEAD` matched it after the checkout.
- Branch `claude/cloud-pi-b13-sessions-surfaces`, pushed as a fast-forward.

## Commits

1. `d9ed89c38` sessions: the sessions page shows a Pi session's resume command (slice 1)
   - `src/moxi_sessions/resume.py`: `LINES[PI] = Line(("pi", "--session"), in_work_dir=True)`. The docstring gets Pi's bullet and one sentence saying why the command runs in the session's folder. "No session was resumed to check a line" is still true.
   - `tests/test_lists.py`: Pi's line added to `test_each_harness_has_its_resume_command`. `resume(PI, "abc")` and `resume(PI, "abc", "")` are None. New `test_an_opened_pi_session_resumes_in_its_headers_work_dir`: an opened Pi session carries `{"command": "pi --session pi-one", "folder": "/work/proj-a"}`, and a session whose header has no `cwd` carries `folder` None and `resume` None.
   - `tests/test_browser_resume.py`: the module's shell env also sets `PI_CODING_AGENT_SESSION_DIR`, and `seeded` also writes one Pi session with `PiSession`. `asked` and `session_head` now take a harness and a session id; their defaults keep the Claude tests as they were. New `test_a_pi_session_shows_its_resume_command_and_no_resume_link`: the opened Pi row shows `pi --session <id>` with the label `Resume`, the foot is `Open` and `Copy id`, there is no box action and no `Resume` link, and `/m/sessions/pi/<id>` draws no `Resume` link.
   - No other source file needed a change. `lists.py` already takes the line from `resume()` using the header's working directory.
2. `81ac1e950` sessions: the connector reads Pi sessions and a fork names its parent (slice 2)
   - `connector/reading.py`:
     - `READ_DESCRIPTION` names Pi.
     - New constant `PI_BASH = "bashExecution"`. In `_message`, a record of harness `pi` whose `content_kinds` holds it becomes `_hidden(record, COMMAND_OUTPUT, len(text))`. The check runs after the reasoning branch and before the writer branches.
     - The module docstring says this.
     - `WHOLE_LISTINGS["pi"]` stays False.
   - `connector/tools.py`: `LIST_DESCRIPTION` names Pi.
   - `view.py`: `MARKER_FIELDS["fork"] = (("parent", "parent", STRING),)`. `marker_line` gives `Forked from <parent>`, or `Forked` when `parent` isn't a string.
   - `page.py`: `RECORD` gains `"parent": _MAYBE`, after `title_source`. The doc comment lists `parent` (fork) and has no mark.
   - `README.md`:
     - The opening paragraph and the roots list now include Pi; the roots entry points to Pi's paragraph.
     - Pi's paragraph covers the listing of both layouts, which commands take Pi, and the fork's `Forked from <parent session id>` row and its `parent`.
     - The three "nothing lists Pi yet" lines are replaced.
     - The `Resume` line now names Pi's `pi --session <id>`, run in the session's folder.
     - The `list_sessions` harness choices gain `pi`.
     - Under `read_session` there is a new line for the Pi bash execution.
   - `CHANGELOG.md`: four lines under "## Unreleased", above the earlier Pi lines. The version is not bumped (it stays 0.2.11).
   - Tests:
     - `tests/test_read_session.py`:
       - `test_a_pi_session_shows_only_what_the_rules_allow` checks each row in turn:
         - typed text shows as `person`, the model's text as `model`;
         - `read(small.txt)`;
         - a secret-path call shows as `bash(.env)`;
         - tool results show size and failure only;
         - a custom message and a system message are one `harness` line each;
         - a bash execution is one `command output` line;
         - no hidden text, and no piece of the token, leaks;
         - thinking shows only with `thoughts`.
       - `test_a_pi_sessions_header_names_pi_and_its_work_dirs_last_part`: `harness` is "pi", `harness_label` is "Pi", the title comes from `session_info`, and `folder` is "site" for both a POSIX and a `C:\work\site` working directory.
       - `test_an_agent_on_a_pi_session_is_refused`: the refusal is `unknown-agent`.
       - `test_a_pi_fork_shows_its_parents_turn_and_its_own_and_no_marker`: the research fork shows the parent's copied turn and its own, with no marker row.
       - `test_the_real_lookup_reads_a_pi_session_in_either_layout`: uses `connector.build()` with no `locate`, under `PI_CODING_AGENT_DIR`, once foldered and once flat.
     - `tests/test_connector.py`:
       - `test_the_real_list_lists_a_pi_session_and_keeps_only_pi`: lists with the real catalog. `folder` is the last part, or None when the header has no cwd, and `harness: "pi"` keeps only the Pi rows. The test resets `catalog._shared` with monkeypatch: the process's shared catalog otherwise keeps the roots of an earlier test in the same worker.
       - `test_both_tools_descriptions_name_pi`.
     - `tests/test_cli.py`:
       - `test_read_a_pi_fork_shows_where_it_began` now asserts that the row's `parent` is "parent1", that it has no `parent_session` key, and that the text shows `-- Forked from parent1 --`.
       - New `test_read_a_pi_fork_whose_parent_file_isnt_pis_says_only_forked`: `parent` is None and the line reads `-- Forked --`.
     - `tests/test_page.py`: new `test_a_pi_forks_window_names_its_parent_session`. Under the strict app, `/api/window` answers the fork row with `parent` "parent1". I checked that this test fails when the `RECORD` key is removed.
3. `63a30155f` sessions: Pi tests name a session's working folder as the checks ask (fix)
   - This fixes what `--static` found in my test lines.
   - The names step (MX3) refused "folder" in two new test names and one parameter name.
   - The renames step flagged `"folder"` string lookups on new lines that are not in `packages/moxi-dev/renames.tsv`'s keep rows. I reworded those lines to forms the tsv already covers instead of touching moxi-dev. The tests prove the same things.
4. The last commit is this report (`cloud report [skip ci]`).

Final file count: 13 files, all in `packages/sessions`. Files beyond the design's list:
- `tests/test_lists.py` (the other harnesses' resume tests live there);
- `connector/tools.py`;
- `page.py`;
- `view.py` (named by the brief);
- `tests/test_read_session.py`;
- `tests/test_cli.py`.

`module.py`, `web/window.js` and `tests/test_harnesses.py` are unchanged. No test showed a gap in the window block. No `.refs-allow` line was needed: the refs step passed with `--session` in the docstring and README.

## Tests run (as user `builder`, `UV_PYTHON=3.12`, `-n 4`)

| run | result | wall |
|---|---|---|
| tests/test_[a-f]*.py | 501 passed, 8 skipped | 10 s |
| tests/test_[g-o]*.py | 278 passed, 1 skipped | 4 s |
| tests/test_[p-z]*.py | 1091 passed | 7 s |

- In total, 1870 tests passed, 9 were skipped, and none failed or errored. This was the final run, at `63a30155f`; the same counts came out after slice 2's commit.
- The skips are Windows-only: 8 in `test_archives_windows.py` and 1 Windows long-path test in `test_opencode.py`.
- Slice 1's gate also passed: `test_lists`, `test_harnesses`, `test_grok_consumers` and `test_page*` gave 221 passed.
- `tests/test_harnesses.py` passes unchanged (13 passed).

### Browser file (`-m browser tests/test_browser_resume.py`, `-n 2`)

- As shipped, every test errored at setup. The error was Playwright's `Executable doesn't exist at .../ms-playwright/chromium_headless_shell-1248/...`; the locked Playwright wants build 1248, and the machine has 1243.
- I made one try, without downloading anything and without changing a test, kit or conftest. I created a scratch `PLAYWRIGHT_BROWSERS_PATH`, outside the repo, whose `chromium_headless_shell-1248` and `chromium-1248` folders link to the preinstalled 1243 builds.
- With that in place, the file ran five times: 5 passed each time (16.7 s, 16.0 s, 16.5 s, 16.4 s, 15.3 s). It passed again after slice 2 (15.6 s).
- The launcher was installed, so the `with_launcher` tests ran.
- The lead should still run it with the real browser.

## Static steps and lint (as root, from the repo root)

- `moxi-dev check --static` at `63a30155f`:
  - tags, refs, names, ruff, renames, release, pronouns, machine, times and reads all pass; exit 0.
  - The first run, at `81ac1e950`, failed names and renames on my test lines, which the fix commit resolved.
  - The run also prints "reads: unread ..." notes for many packages ("fails nothing") and the comms and slots OS classifier exceptions. All of these are pre-existing and informational.
- `moxi-dev check --only lint`:
  - sessions passes: its import contracts are 2 kept and 0 broken, and deptry finds no issues in either src or tests.
  - The run's overall result is fail, on one finding in a package this stage does not touch: `packages/moxi-dev/tests/test_kit.py:820: DEP001 '_wmi' imported but missing`. `_wmi` is a Windows-only stdlib module that deptry can't resolve in this sandbox. The brief names `_wmi` as one of this sandbox's known breakages. It is not this stage's, and I left it alone.

## Decisions

- Pi's resume line runs in the session's folder (`in_work_dir=True`). This is the brief's narrower reading; the design names only `pi --session`. Weight: minor. It forecloses nothing: setting `in_work_dir=False` would hand out the command without a folder.
- A Pi bash execution shows as one `command output` line and its size, the command line included (narrower: the command doesn't show either). Weight: minor. It forecloses nothing: showing the command alone could be added later.
- The fork row carries the parent's session id (`parent`), not its file. The file stays on the record (`parent_session`), so the page gets no new path. Weight: minor. It forecloses nothing: the record still has the path.
- Decisions I took myself:
  - The bash-execution check is keyed on `record.harness == "pi"` together with the content kind, so no other harness's rows change.
  - In the connector's list test I reset the shared catalog with monkeypatch, which touches no source.

None of the existing rules failed to hold for a Pi row. Typed text, model text, thinking, tool calls, secret-path calls, tool results, custom and system messages, the fork marker and `agent` all behaved as the rules say without a change. Only the bash execution needed one.

## Left alone, for the lead

- Stale harness lists I left unchanged:
  - The tool descriptions name only "Claude Code, Codex, OpenCode, Grok Build, Pi"; Muse and Antigravity, which sessions also reads, are not there.
  - In the README, `list_sessions`' `harness` choices now read `claude`, `codex`, `opencode` or `pi`, and grok, muse and antigravity are missing.
  - The README's opening sentence and roots list leave out Muse and Antigravity.
  - The README's first-root settings line names four settings, and the "shows all five settings" line is stale.
- The page's own label for the fork row (`web/src/views.ts` `markerLine`) still reads `Marker fork`. The web sources and bundles are not this stage's.
- Comms mail into a Pi session would show in the connector as one `harness` line until a later stage maps it.
- I found no exact pin in another package that this change breaks. No other package was changed.
- No deploy step is needed.
- Every slice was built.
- Before the local checks, the lead should know:
  - The browser file passed here only through the linked 1243 build; run it with the real browser.
  - The lint failure in moxi-dev's `_wmi` is from this environment.

## Scan

- The first scan exited 3. It had three hits, all `session-link` hits on the session-link trailer line (`Claude-Session:` and a session URL) in the three build commits' messages. The session's commit-attribution guidance had added those lines.
- None of these commits had been pushed. I rewrote only their messages, dropping that one line with `git filter-branch --msg-filter` over `c7c32b81f..HEAD`. The tree did not change: the diff between the old and new heads is empty. `[skip ci]` is still the last line of each message.
- After that rewrite, `moxi publishing scan --ci --rev HEAD --from c7c32b81f... .` exited 0.
- I also read the diff myself. The only home path in it is `/home/someone`, the tests' existing made-up home. It holds no machine name, user name, token or key.
- The commit IDs above are the IDs after the rewrite.

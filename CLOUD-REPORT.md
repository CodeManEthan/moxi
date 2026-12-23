effort: medium

# Cloud build report: Grok and Antigravity in sessions' and usage's guards

Start commit: `f9c841603e35b525dc1dfb919a29d75071ddfa93`. Branch:
`claude/cloud-acp-b25-guards-usage-sessions`. The build is one commit, and this report is
a second.

Nothing the build needed was already on the start commit. No interface number was needed:
`readguard.CALLS`, `readguard.SHELLS` and `allowlist.view` are not part of either
package's API.

## What was built, file by file

### sessions

- `src/moxi_sessions/readguard.py`
  - New `CALLS` rows: `antigravity: (read_file, run_command)` and
    `grok: (grep, list_dir, monitor, read_file, run_terminal_command)`.
  - New `SHELLS` rows: Antigravity's `run_command` and Grok's `run_terminal_command` and
    `monitor`, all read as `sh`.
  - `_EITHER_SHELL`: a new set holding Copilot's `Bash`, Grok's `run_terminal_command` and
    `monitor`, and Antigravity's `run_command`. On Windows these tools are read as sh and
    as PowerShell. Both `_shell_dialects` and strictread's `_command_dialects` read this
    one set, so the two readers agree.
  - `_named` has two new branches:
    - `_grok_named`: `read_file` reads `target_file`. `grep` reads `path` and `list_dir`
      reads `target_directory`; each of the two reaches below what it names, and reads
      the working directory when it names nothing. A `grep`'s `glob` is never joined to
      the path.
    - `_antigravity_named`: `read_file` reads `Path`. It raises `_NoPath` when `Path` is
      missing, empty or not a string.
  - `decide` turns `_NoPath` into a plain `ValueError`. The reason is "Antigravity's
    read_file call has no Path the guard can read": it names the tool and the field, and
    nothing from the call. `judge` logs it and raises it again, so turns runs the call
    with its not-checked line (`on_error = "allow"`).
  - Plain `named_under` treats that same call as one that reaches nothing.
  - `_shell_command`: Antigravity's `run_command` is read by the `command` field turns
    adds, or by `CommandLine` when that field is missing.
  - Updated the docstring: what it refuses, which tools are not judged, what raises, and
    `named_under`.
- `src/moxi_sessions/strictread.py`
  - `read` has new branches for Grok's `read_file`, `grep` and `list_dir` (new
    `grok_search`) and Antigravity's `read_file`, which goes through `exact` and so fails
    closed.
  - The shell branch reads `_shell_command`, and `_command_dialects` reads
    `_EITHER_SHELL`.
  - Updated the docstring. `WRITES` is unchanged.
- `src/moxi_sessions/guards.py`: updated the docstring and the guard's `doc`.
  `DECLARED_CALLS` picks up the new rows by itself, because turns' `HARNESSES` already
  lists both harnesses.
- `README.md`: updated the guard's section, the not-checked paragraph, `named_under`'s
  reach list, and the `strict` paragraph.
- `CHANGELOG.md`: one bullet at the top of Unreleased.
- `tests/test_guard.py`: the declaration pin lists the new rows. A new check asserts that
  every harness in `SHELLS` is also in `CALLS`.
- `tests/test_guard_grok_antigravity.py`: new file (see Tests).

### usage

- `src/moxi_usage/guards.py`: the ceiling's `calls` gain `antigravity: ("*",)`. The stop
  is unchanged. The docstring says the ceiling covers Antigravity but not Grok, and why.
- `src/moxi_usage/allowlist.py`
  - `view` reads an Antigravity call through `_antigravity_view`:
    - `run_command` becomes `Bash`, using `command`, or `CommandLine` when `command` is
      missing.
    - `write_file` and `edit_file` become `Write` and `Edit`, using `file_path`, or `Path`
      when `file_path` is missing.
    - When the two fields disagree, the call keeps its own name and gets no input, so
      `allowed` refuses it. This is the same as OpenCode's two path fields.
    - Antigravity tools named like one of the allowlist's own (`Bash`, `Write`, `Edit`,
      `Read`, `apply_patch`) become `Antigravity's <name>` and are refused.
    - `read_file` passes through unchanged, so past the hard mark it is refused.
  - New constants `ANTIGRAVITY_TOOLS`, `ANTIGRAVITY_COMMAND_FIELDS` and
    `ANTIGRAVITY_PATH_FIELDS` are in the module's `__all__`, in sorted order. This module
    is not usage's API.
  - Added a docstring section on what Antigravity's calls carry.
- `src/moxi_usage/ceiling.py`: updated the docstring (Antigravity's subagent source, and
  `view`).
- `README.md`: one paragraph in the ceiling section, covering:
  - Antigravity's tools and their fields;
  - `read_file` is refused past the mark, so a latched agent can't read its hand-off file
    back;
  - the ceiling doesn't cover Grok, and why.
- `CHANGELOG.md`: one bullet at the top of Unreleased.
- `tests/test_ceiling.py`: the declaration pin now names Antigravity.
- `tests/test_ceiling_antigravity.py`: new file (see Tests).

Nothing in `packages/turns`, `memory` or `rounds` was changed.

## Tests added and what they prove

`packages/sessions/tests/test_guard_grok_antigravity.py`. The roots are a Grok root and an
Antigravity root, each holding a transcript; calls go through `decide`.

- `test_groks_read_file_is_judged_by_its_target_file`: an absolute path under a root is
  refused, and so is a relative one from a working directory under the root. Paths
  outside a root pass. A `path` field (not Grok's own) names nothing.
- `test_groks_grep_and_list_dir_reach_what_they_name_and_below[grep|list_dir]`:
  - the root, a folder under it, or a file under it is refused;
  - a relative path from the root is refused;
  - work paths pass;
  - a search above a root passes, as it does for every harness.
- `test_a_pathless_grok_search_reads_its_working_dir[grep|list_dir]`: with no path (or an
  empty one), a working directory at the root or under it is refused, and one elsewhere
  passes.
- `test_a_grok_greps_glob_filters_names_and_is_not_joined`: a `glob` that points into a
  root, given with no `path`, passes.
- `test_antigravitys_read_file_is_judged_by_its_path`: absolute and relative paths under a
  root are refused; paths outside pass.
- `test_grok_and_antigravity_shell_tools_are_judged_by_their_command[3 tools]`:
  - `cat` of a transcript under either root is refused, and the refusal names that root's
    harness (`the grok transcript root …`, `--harness grok`; the same for antigravity);
  - `moxi sessions find <transcript>` passes;
  - a relative path from the root is refused;
  - ordinary commands pass.
- `test_an_antigravity_command_without_turns_field_is_read_by_its_commandline`: a
  `CommandLine` with no `command` is judged; `moxi sessions read` in it passes.
- `test_another_harnesss_tool_names_are_not_judged`: Claude Code's, Pi's and Muse's names
  are not judged under Grok or Antigravity, the two harnesses' names are not judged under
  each other, and theirs are not judged under Claude Code.
- `test_an_antigravity_read_file_with_no_path_makes_the_judge_raise[5 inputs]`:
  - the inputs are: no `Path`, `""`, a list, an int, and only `file_path`;
  - the judge raises `ValueError` with the tool-and-field reason;
  - the guard's log line is written.
- `test_through_turns_runner_it_runs_with_the_line_that_it_was_not_checked[5 inputs]`:
  turns' own `GuardRunner("antigravity")` does not refuse the call. `broken` is exactly
  `break_line(..., "it raised ValueError: …")`, and it holds none of the call's contents.
- `test_the_strict_reading_raises_and_the_plain_one_reaches_nothing[5 inputs]`.
- `test_named_under_reads_grok_and_antigravity_tools_as_the_guard_does[plain|strict]`:
  every tool, with and without `reach`:
  - a search above a root reaches it only with `reach`;
  - a pathless search reaches through its working directory;
  - a shell command reaches its working folder with `reach`.
- `test_on_windows_their_shell_tools_are_read_as_powershell_too[3 tools]`: this uses the
  tests' own Windows switch (`readguard._WINDOWS`, `_SEP`, `_SEPS`).
  - A PowerShell-only spelling (`Get-Content ~\.claude\…`) is refused by the guard and
    reached by strict `named_under`.
  - Both readers' dialect functions give `("sh", "powershell")`.
  - Claude Code's `Bash` stays sh-only.
- `test_off_windows_their_shell_tools_are_read_as_sh_alone`.

`packages/usage/tests/test_ceiling_antigravity.py`:

- The record. sessions' testing kit has no Antigravity builder, so the test writes the
  smallest record sessions reads, under `sessions.root("antigravity")/brain`:
  - the parent conversation's transcript;
  - a tracking file `.system_generated/subagents/<child>.json`;
  - the child's transcript of `PLANNER_RESPONSE` entries.

  The call has `record_path=None`, so the ceiling finds the session and the subagent the
  way it does in use.
- `test_below_the_warn_mark_every_call_runs`: every wrap-up call and every refused call
  passes below the warn mark.
- `test_between_the_marks_the_warning_comes`: the call gets `Allow(line)`.
- `test_past_the_hard_mark_only_the_wrap_up_runs_by_antigravitys_names`:
  - Allowed: `git status --short` (with both fields), `git add -A` (`CommandLine` only),
    `git commit -a -m '…'`, `write_file` of a `.md` file under the hand-off folder (both
    fields, and `Path` only), and `edit_file` of a relative `handoff/report.md`.
  - Refused: `pytest -q`, a call whose `command` and `CommandLine` disagree, a write
    outside the hand-off folder, a call whose `Path` and `file_path` disagree, a non-`.md`
    edit, `read_file`, and `Bash`, `Write` and `Edit` under Antigravity (the refusal says
    "Antigravity's Bash is not a wrap-up operation").
- `test_the_subagent_is_the_child_its_parent_lists_under_the_calls_agent_id`.
- `test_view_reads_antigravitys_tools_as_the_allowlists`: covers `view` alone, and shows
  that Antigravity's names are not mapped under Claude Code or OpenCode.
- `test_the_ceiling_names_antigravity_and_not_grok_and_the_stop_is_unchanged`.

The test asks for `git status --short`, not a bare `git status`: `GIT_FORMS` has no bare
`status`, on every harness.

## Suites run

All runs were as an ordinary user, with umask 022, `UV_PYTHON=3.12`, and `-n 4` unless
noted.

| Suite | Result | Wall |
|---|---|---|
| packages/sessions (whole) | 2860 passed, 1 failed, 12 skipped | 53 s |
| packages/usage (whole) | 2566 passed, 3 skipped (browser tests ran) | 39 s |
| packages/memory (whole; it reads `named_under`) | 1202 passed | 44 s |
| packages/rounds (whole) | 10176 passed, 68 failed, 5 skipped | 16 min |
| sessions, the guard files after the last rename | 147 passed | 19 s |

- **sessions' one failure:**
  `test_cloud_proof.py::test_a_moxi_killed_in_the_middle_of_a_pull_stops_every_pull`. The
  JSON log line of a process killed mid-write was cut off. Run alone afterwards, it passed
  3 times out of 3. It is a timing test that doesn't touch this build's code.
- **rounds' 68 failures:** all are in `tests/test_rule.py`, where the command under test
  exits 2. With this build's changes stashed (the start commit's code), `test_rule.py`
  fails the same 68 tests (68 failed, 101 passed), so they come before this build. They
  are most likely this sandbox's (git 2.43); I did not look further.
- **Browsers:** they started through a folder of symlinks named for build 1248 that point
  at the installed 1243 build (`PLAYWRIGHT_BROWSERS_PATH`).

**Timing test:** the `GuardRunner` test waits on a judge thread. Five runs of its 5 cases
under `-n 2` all passed (5 passed each: 1.87 s, 1.92 s, 1.79 s, 1.40 s, 1.39 s). An earlier
set of runs, made while the rounds suite was loading the machine, hit its 160 s bound on
the first run; the other four passed.

**Static checks:**
- `uv run --locked moxi-dev check --static`: exit 0. It first found three MX3 names in my
  new sessions test; I fixed them.
- `moxi-dev check --only lint`: fails only on the known deptry `_wmi` finding in
  `packages/moxi-dev/tests/test_kit.py`.

## The scan

`moxi publishing scan --ci --rev HEAD --from f9c841603e35 .` was run after both commits;
the exit code is in the final message. I also read the diff myself and found no home
path, machine name, user name, token or key.

## Decisions

1. **Grok has no ceiling entry** (major). sessions lists no Grok subagents
   (`SUBAGENT_READERS` gives `_no_subagents`), so every Grok subagent's call would end
   unchecked. The ceiling doesn't cover Grok until sessions can list Grok's subagents;
   this leaves that capability out until then. The README and the guards' docstring say
   so.
2. **Windows reading** (minor). Grok's `run_terminal_command` and `monitor` and
   Antigravity's `run_command` are read as PowerShell too on Windows, as Copilot's `Bash`
   is.
   - Both readers now take this from one shared set, `_EITHER_SHELL`.
   - Strict reading already read these tools both ways on Windows before, because their
     names aren't `bash`.
   - Muse's `monitor` is unchanged: the guard reads it as sh and the strict reading reads
     it both ways. That difference was there before this build.
3. **Antigravity `read_file` with no `Path`** (minor).
   - The guard treats it as a call it can't check: the judge raises `ValueError`, and
     turns runs the call with its not-checked line.
   - The strict reading fails closed (`exact`).
   - **Plain `named_under` reaches nothing for it.** The design didn't settle this. I
     chose it so that memory's snapshot check, which uses plain `named_under` and turns a
     `ValueError` into a finding, answers as it does today. It forecloses nothing.
   - The guard still returns None for a call whose input is not a mapping, as it does for
     every tool.
4. **More names refused under Antigravity** (minor). Besides `Bash`, `Write` and `Edit`,
   the allowlist also refuses `Read` and `apply_patch` under Antigravity, as
   `Antigravity's <name>`. No Antigravity tool has these names, so no capability is lost.
5. **The command field in sessions' readers** (minor). Both readers take Antigravity's own
   `CommandLine` when turns' `command` is missing. turns always adds `command`, so this
   only matters for a caller that builds the call itself.
6. **The reason for two disagreeing fields** (minor). The call keeps its own name with no
   input, as OpenCode's does. The reason the model reads is "the tool's input is not an
   object", the same as OpenCode's; it is not more specific.

## What the lead should know

- **Antigravity's subagent ids are not confirmed by the code.**
  - sessions lists a child by the stem of its tracking file
    (`.system_generated/subagents/<child id>.json`, `find._antigravity_subagents`).
  - turns' `call_agent` takes the part of `toolCallId` before the colon
    (`<subagent's id>:<call id>`).
  - Nothing in either package shows these are the same id; turns' fake uses `kid-2`. The
    call's `session_id` is matched the same way, to the parent conversation's folder name,
    and that is unconfirmed too.
  - If either doesn't match, the ceiling's `_agent_source` finds a listing that read whole
    but lacks the agent. It then returns None, which it treats as "record not written
    yet", and the call runs with no check and no line. The test writes matching ids, so it
    can't catch this. The live check below is the only thing that settles it.
- **`call_view` in stop.py is unchanged.** It reaches `view` only for OpenCode. An
  Antigravity record's tool names (`run_command`, `write_file`, …) are not in
  `KNOWN_TOOLS`, so they still give None, as today. The stop's `calls` are unchanged.
- **Grok and Antigravity writes in the strict reading today.** `WRITES` has no row for
  either harness, as asked.
  - A write tool of either is read as any tool the strict reader doesn't know: a string
    under a path-named key (`Path`, `file_path`, `target_file`, …) is a path. So
    `named_under(strict=True)` does give the roots such a write reaches.
  - But it is not a write to a caller that tells writes apart by `WRITES`. memory's
    snapshot guard checks its `written` only for `WRITES` tools, so a Grok or Antigravity
    write into a snapshot folder is not held to that rule there.
  - Grok's write tools' names are not known here.
- **No working-folder field of `run_command` is known.** A command is judged against
  `cwd` alone. If Antigravity sends such a field, a latched agent could point git's
  wrap-up forms at another repository through it, as the Codex `workdir` note in
  allowlist.py describes. The git forms still bound what it can run. No field name was
  guessed.
- **Antigravity has no search or folder-listing tool** in turns' `TOOLS`, so sessions
  judges none for it.
- **No deploy step:** no config, settings or store migration.
- **The build commit's author.** The build commit uses the start commit's author
  identity, because this sandbox has no git identity of its own. The lead re-commits the
  work anyway.

## Owed

- A live check with a real Antigravity and a real Grok, with the transcript-read guard on.
  In it, each harness reads a file under a transcript root with each tool of the table.
  For Antigravity, this also settles which field `read_file` takes.
- For Antigravity, the same live check should confirm that a subagent's call carries the
  child conversation's id as its `agent_id`, and the parent conversation's id as its
  `session_id`, so the ceiling finds the subagent.
- A run on Windows and macOS of the test files added or changed:
  - `packages/sessions/tests/test_guard_grok_antigravity.py`
  - `packages/sessions/tests/test_guard.py`
  - `packages/usage/tests/test_ceiling_antigravity.py`
  - `packages/usage/tests/test_ceiling.py`

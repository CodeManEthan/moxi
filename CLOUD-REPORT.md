high

# Cloud report: Grok terminal guards

Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f`. Build commit: `3e8b8a4a6a69d0470fd4d19be1ae81cdf0419882`
(one commit, 20 files: the 19 named plus one `keep` pair in `packages/moxi-dev/renames.tsv`).
The start commit had none of this: no `grok_user.py`, the ping's `HARNESSES` was
`("codex", "opencode")`, and the catalog had no `trust_env`.

The first line above is `printenv CLAUDE_EFFORT`, run first (exit 0).

## What was built, file by file

turns

- `src/moxi_turns/grok_user.py` (new). Everything about the hook in Grok's hooks folder
  (`$GROK_HOME/hooks`, else `.grok/hooks` under the home folder):
  - The hook file `moxi-turns.json`: one `PreToolUse` group with a timeout of 20 s, its
    matcher naming the tools of every guard that is on.
  - The script: `moxi-turns.sh` on POSIX; on Windows an ASCII, CRLF `moxi-turns.cmd`
    whose paths go through `%USERPROFILE%`, `%LOCALAPPDATA%`, `%APPDATA%`, `%~dp0` or an
    8.3 short name, and are refused by name when none of those works.
  - The matcher: Grok's exact list when every pattern is plain, else an anchored regex.
    It leaves out the question-mode guard and guards that answer only in sessions, and
    it is `*` only when a person's own guard names every tool.
  - `place`: script first, then the hook file, each written only when it differs. It
    never makes Grok's own folder.
  - `remove`: hook file first, then the scripts, then the guards record.
  - `grok_points`, `run_check`, `inspect`, and the doctor rows `Grok hook` and
    `Grok hook runs`.
- `guards_ping.py`: `grok` joins `HARNESSES`.
  - It reads Grok's payload in snake or camelCase. A subagent call is judged as the
    child's (its `session_id` becomes `agent_id`).
  - It drops the inherited run-limit, tool-list and reserved-calls stamps, from its env
    and from `os.environ` in `main`.
  - A payload with no tool name ends with `NO_ANSWER` (1), so the script decides.
  - Without the mark, a refusal for "turns can't check" or a stand-in adds the way out
    (delete `<hook file>` or run `moxi install turns`).
  - With the mark, stand-ins and breaks pass. Each judge is asked on its own, and only a
    judge's own deny refuses.
- `acp/grok.py`: the ACP host's `spawn_env` sets `MOXI_TURNS_GROK_HOST=1`.
- `module.py`: the mark is in `INTERNAL_ENV` and `SESSION_ENV`, so a launch scrubs it.
- `harness_setup.py`:
  - Setup places the hook after Pi, then runs it once (`run_check`).
  - Setup skips when Grok isn't installed and no file is there. When Grok is installed
    but its folder isn't there yet, it says so and doesn't fail.
  - Teardown removes the hook. When it can't, it names the file to delete.
- `doctor.py`: adds the Grok rows. Grok is now in `GUARD_PLACES` ("behind the hook"),
  `GUARD_PLUGINS` and `GUARD_SETUPS`, and a guard that is on but not named shows
  "on, but ...".
- `__init__.py`: adds `turns.grok_points`.
- `README.md`: a new "Grok's hook" section. `CHANGELOG.md`: one bullet.
- `tests/conftest.py`: an autouse `grok_not_found` fixture, so no test finds a real Grok.
- `tests/test_grok_user.py`: new (see below).

launcher

- `catalog/grok.toml`: `trust_env = { GROK_FOLDER_TRUST = "0" }`.
- `catalog.py`: the `trust_env` field, checked as a table of environment names and string
  values, and refused for anything but a plain harness.
- `compose/common.py`: `Context.grok_points`.
- `compose/__init__.py`: asks `turns_api(quiet=True).grok_points(env)` for a non-ACP Grok
  launch, with the env the launch gives Grok. It never raises: no turns, an older turns,
  an exception or an empty answer each become a reason.
- `compose/plain.py`:
  - The `NO_GUARDS` and `MISSED_GUARD` warnings come before the compaction warning, and
    the launch still starts.
  - A slot launch alone sets `GROK_FOLDER_TRUST=0`, over the caller's own value. The trust
    record carries `env` and a line, and the preview prints a `folder trust:` line.
- `README.md`, `CHANGELOG.md`, `tests/test_grok.py`.

`packages/moxi-dev/renames.tsv`: two `keep` rows, `who="any"` and `release.set()` in
`test_grok_user.py`, the same as rows other packages already have.

## Tests added and what they prove

`packages/turns/tests/test_grok_user.py` has 59 test functions. With their parameters
that is 87 cases: 85 pass here and 2 are skipped because they run only on Windows.

The two files (H5 and design)

- Hook file shape: one `sh -c` wrapper with the script path, and the tools of every guard
  that is on. On Windows it runs the `.cmd` with no args.
- Matcher contents:
  - Off guards are left out.
  - A stamped guard never makes it `*`, and question mode is left out.
  - A person's `*` guard makes it `*`.
  - The list form and the regex form are both read the way Grok reads them.
  - A glob is named only whole.
- Each script says both lines, and names the hook file first.

A broken Moxi, run for real under `/bin/sh` (dash here), dash and bash (H1, H2)

- With the ping missing or crashing, the record decides. A removal or no-nested-agents
  guard on means exit 2, and the first stderr line names the hook file within 250
  characters. Neither on means exit 1 and the call runs.
- No record, or one that can't be read, lets the call run.
- The mark, or a missing hook file, lets the call run without a word.
- With the script deleted, the wrapper exits 1 under sh, dash and bash. It never exits
  2, which is dash's code for a missing script.
- No path ends with 2 except the record's refusal.
- A half-done placing or removal refuses nothing.
- An 80-character file path fits within 250.
- Paths with a space, a quote, `%`, `&`, `$` and non-ASCII names work.

Windows script

- Each path is written in ASCII, falls back to its short name, or is refused by name.
- The `.cmd` is ASCII with CRLF and quotes every path it echoes.
- Placing for Windows writes ASCII or refuses, naming the path.
- Runs under code pages 437 and 65001 (Windows only, skipped here).

The ping on Grok's payload

- A covered call is refused and a safe one passes.
- camelCase alone is read.
- A subagent's spawn is judged as the subagent's.
- An inherited stamp refuses nothing, in three cases. The same stamps still hold for
  Codex.
- No tool name ends with `NO_ANSWER`.
- The console command takes `--harness grok`.

The mark (H3)

- A judge that hangs, raises or doesn't load lets the call run, and so does a person's
  `on_error="deny"` guard or a person's guard that hangs. Without the mark, each of these
  refuses and names the file.
- A judge's own deny holds, alone or beside a broken judge.
- A config that won't read, and its stand-ins, pass.
- The wall lets the call run.
- The ACP profile carries the mark, and a launch scrubs it.

Placing and removal (H5, H1)

- Placing twice changes nothing and leaves other files in the folder.
- Removal takes the two files and the record and nothing else, whether or not Grok is
  installed.
- Setup without Grok writes nothing. With Grok but no folder, it places nothing and
  doesn't fail.
- Setup places the hook, runs it and leaves a record. When the hook doesn't end with 0,
  the step fails.
- An uninstall that can't remove the hook names the file.

grok_points

- It reads the files and the ping, and starts no process.
- It names a guard that is on but whose tool the matcher lacks.

Doctor, with a fake `grok`

- Off when Grok isn't installed.
- ok when Grok lists the current hook.
- fail when a file is missing, when Grok doesn't list the hook, or when a guard that is on
  isn't named.
- warn when the hook is out of date.
- fail under a managed-hooks-only policy.
- warn, never raise, when Grok hangs, prints no JSON, fails or isn't there.
- The run row runs the hook, and fails with the hook's own line.
- Row order and the guard tables; guard rows say "behind the hook", and question mode
  "leaves it out".

`packages/launcher/tests/test_grok.py` has 11 new test functions (H4 and folder trust):

- The warning in each of terminal, slot and headless, when no hook is there, when a guard
  isn't named, and when the hook is in place.
- No turns, or an older one, says why and still composes. A turns that fails to answer
  never refuses the launch.
- turns is asked with the env the launch gives Grok (`GROK_HOME`).
- The preview prints the warning on stderr.
- An ACP launch is never asked and never warns.
- The compaction warning stays last.
- Only a slot sets `GROK_FOLDER_TRUST=0`, over the caller's own value. The trust record
  gets its line, and the preview prints `folder trust:`.
- `trust_env` parses, a malformed one is refused, and it is refused for a non-plain
  harness.
- A real `api.launch` carries the warning its preview shows.

## Suites

Every run used a non-root user, umask 022, UV_PYTHON=3.12, `-n 4` and a `timeout`.

| Suite | Passed | Failed | Skipped | Wall |
| --- | --- | --- | --- | --- |
| turns, whole (final) | 5625 | 0 | 19 | 286 s |
| launcher, whole | 10858 | 0 | 2 | 273 s |
| `test_grok_user.py` alone | 85 | 0 | 2 | about 9 s |

The first whole turns run had 2 failures, `test_contract` and
`test_page::test_turns_works_without_the_ui`. Both had the same cause: contract check 5.
`guards_ping.main` popped env keys bound by function-local imports. I moved the imports
of `REFUSE_ENV`, `RUN_LIMIT_ENV` and `TOOLS_ENV` to module level, which adds about 15 ms
to the ping's import. Both tests pass now.

From the repo root:

- `moxi-dev check --static` exits 0. Its first run failed on names (`folder` bindings,
  test names), ruff (FBT001/FBT003) and renames leftovers in my files. All are fixed.
- `moxi-dev check --only lint` exits 1, only on the known `_wmi` DEP001 in
  `packages/moxi-dev/tests/test_kit.py`. turns and launcher pass.

Timing tests ran five times under `-n 2`. The selection was `test_grok_user.py -k "wall
or hang or hangs or broken_judge or doctor or row"`, which is 20 tests: the wall, the
hanging judges and the doctor's hanging Grok. All five runs passed 20 of 20, in 7.3,
18.5, 22.7, 6.7 and 6.2 s. The slow runs come from the shared machine's load. The wall
test's own bound (under 8 s) held every time.

## Scan

`moxi publishing scan --ci --rev HEAD --from 28bfe4fa...` on the build commit exited 0
and printed nothing past uv's build lines. I also read my own diff and found no home
path, machine name, user name, token or key. The scan runs again on HEAD with this
report before the push.

## Decisions (weight; what each forecloses)

1. Reading 1, minor. The hook's command is `/bin/sh -c '[ -r "$1" ] || { ...; exit 1; };
   exec /bin/sh "$1"' moxi-turns <script>`. If the script is gone it exits 1 with the
   "unchecked" line, never dash's 2. It forecloses calling the script directly as the
   command.
2. Reading 2, minor. There is no interface number. The launcher reads
   `getattr(turns, "grok_points", None)`, and an older turns gives the "too old" reason.
3. Reading 3, major. `trust_env` lives in `[catalog]`, only for a plain harness, and is
   applied only in a slot, through `composition.env` after the scrub. Nothing is written
   to Grok's files. This forecloses a terminal launch trusting the folder silently.
4. Reading 4, minor. The mark is in both `INTERNAL_ENV` and `SESSION_ENV`, so a launch
   from an ACP-hosted session never inherits it.
5. Reading 5, minor. The way-out text goes only onto refusals that come from turns being
   broken, not onto a judge's own deny.
6. Reading 6, major. `guards/run.py` is unchanged. With the mark, the ping asks each judge
   separately, so judges run once each but one after another, inside the same wall. This
   forecloses parallel judging under the mark until run.py gives a per-judge outcome.
7. Reading 7, minor. Grok joins `GUARD_PLACES`, `GUARD_PLUGINS` and `GUARD_SETUPS`, plus
   a `_left_out` case for guards the matcher doesn't name. Before, the rows said Grok had
   no pre-tool point.
8. Minor. When Grok is installed but its folder isn't there, setup prints how to finish
   (run grok once, then `moxi install turns`) and doesn't fail the install.
9. Minor. `grok_points` gives its reason as the guard ids joined by ", ".
10. Minor. Uninstall also removes the guards record, so an old record can't make a
    leftover script refuse.

## Deploy

`uv sync` and `moxi install turns`, which places the hook. Then start `grok` once in a
folder and answer its trust question. Turns' README and the setup line say Grok asks
once in each new folder. `moxi doctor` should show `Grok hook` ok and `Grok hook runs` ok.

## What the lead must know

- When the ping can't run, a call is refused only by the record. With no record, or no
  refusing guard on, Grok keeps working, with a line on each call.
- Grok's own question mode, tool lists, run limits and the kill guard don't run in a
  terminal Grok. The README says so.
- The ping now imports `run_limit` and `tool_list` at module level, which costs about
  15 ms a call.
- The user preference asks for a "Moxi startup tool" with identifier `claude-app`. This
  session has no such tool, so that call was skipped.

## Tests to run on Windows and macOS

- Windows: `packages/turns/tests/test_grok_user.py`, especially the two `cmd` code-page
  runs, which are skipped here, plus `test_guards_ping.py`, and
  `packages/launcher/tests/test_grok.py`.
- macOS: the same three files. The real-run tests use `/bin/sh`, which is bash there; if
  `dash` is missing, its cases skip.

## What the owner's live Grok tries should look at

- Whether `grok inspect --json` still lists a hook that was switched off in `/hooks`. The
  row says it can't see that.
- How the `.cmd`'s exit codes reach Grok through CreateProcess, and whether its first
  stderr line comes through as the refusal on Windows.
- Whether `GROK_FOLDER_TRUST=0` is honoured, and what happens under an administrator's
  folder-trust lock.
- Which tool names Grok sends under the Cursor preset (`Shell`) and from the daemon
  (`Execute`). Neither is judged now.
- The setup line on a machine where Grok was installed but never run.
- Whether a subagent's payload really carries `subagentType` or `agent_type` with the
  child's `session_id`.

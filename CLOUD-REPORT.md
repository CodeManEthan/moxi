# Build report: resource-guard, stage B2 (memory-end-words), built in a cloud session

Branch `claude/cloud-build-rg-b2`, from base `4a8de56f94abec450aa3e87b79abd5d0d698fca4`.
The stage has one slice. It is built, committed and pushed.

## Slice 1: the whole stage

**Commit:** `ad89ab0e7d2832d80ee4d3a8ddc17a5417caebb3`, "core: list a scope's memory kills and
suggest a session limit".

**A fault of mine in that commit:** its author and committer read as the repository owner
(`CodeManEthan`), because I passed the last commit's name and address to `git commit` by hand.
The session's own configured identity was `Claude <noreply@anthropic.com>`. The commit was
pushed before I saw it, and a pushed commit is not amended here, so it stands. The content is
not affected. If the name matters, the lead rewrites it when the work is taken over.

### What it built

- **Core, new file `packages/moxi/src/moxi/_kills.py`.** The reading of the kernel's
  `oom-kill:` lines and the sorting of one line, moved out of moxi-dev's `scope.py`
  (`kernel_records`, `tied_record`, `KernelRecord`, `Outer._kernel_record`,
  `Outer._oomd_line`, the four regular expressions). It holds `scope_kills` (pure, over
  handed-in text), `memory_kills` (reads with `journalctl`), `MemoryKill`, `MemoryKills` and
  `KillLog`.
- **Core, `_cap.py`:** `suggested_cap` and `SuggestedCap`, the figure of the design's section 4.
- **Core, `proc.py`:** the names `memory_kills`, `MemoryKill`, `MemoryKills`, `KillLog`,
  `suggested_cap` and `SuggestedCap` are given by `moxi.proc`, loaded at first use as the
  cap's other names are, and are in its `__all__` and its docstring.
- **moxi-dev, `scope.py`:** `Outer.which_cap` asks `proc.memory_kills` through one new method,
  `Outer._memory_kills`, and goes on taking the first kill listed. The moved code is gone
  from it. Its words, and the `journalctl` calls behind them, are the same.
- **Tests:** `packages/moxi/tests/test_kills.py` (new, 20 test functions), four more in
  `packages/moxi/tests/test_proc_cap.py` for the figure, the two pins of `proc.__all__`
  (`test_proc_cap.py`, `test_proc_run_end.py`), and in `packages/moxi-dev/tests/test_scope.py`
  one new pin test and two tests rewritten for the moved names.
- **README and CHANGELOG:** two paragraphs in the core's README (under "What it does outside
  its own folders", after the memory cap's paragraph), one entry in the core's CHANGELOG, one
  in moxi-dev's. moxi-dev's README has no text on which cap ended a run, so it is unchanged.

Nothing calls the two functions yet but moxi-dev. No setting was added or changed.

### The pin of moxi-dev's words

`test_every_word_of_a_memory_kills_end_is_pinned` in `test_scope.py` holds, whole and byte for
byte, the line said and the memory field for each of the five ends (own cap, a group's cap,
the machine, systemd-oomd, unread), and the exact `journalctl` calls of the unread case in
their order (one `-k -b -n 1`, eleven `-k -o short-unix --since=@...`, one `--user --unit=...`).

- **Before the move** (the test added to the base's code, nothing else changed):
  `packages/moxi-dev/tests/test_scope.py`, 128 passed.
- **After the move:** the same file, 128 passed. The pin test is unchanged between the two
  runs. Two other tests in the file changed, only because they called the moved functions
  by name (`scope.tied_record`, `scope.kernel_records`).

### Tests and checks

Every pytest run was one package, bounded by `timeout`, at most `-n 2`, one at a time.

| Run | Result |
|---|---|
| core, `test_kills.py` + `test_proc_cap.py` + `test_proc_run_end.py` | 128 passed, 8 skipped |
| core, `test_kills.py` + `test_proc_cap.py`, five times under `-n 2` | 90 passed, 1 skipped, each time |
| core, whole suite, `-n 2`, detached | 8061 passed, 205 skipped, **12 failed**, 264.65 s |
| the two files of those 12, at the base (my changes stashed), `-n 2`, detached | the same 12 failed, 461 passed |
| moxi-dev, whole suite, `-n 2`, detached | 3217 passed, 18 skipped, 157.81 s |
| `moxi-dev check --only names` on both packages | pass (after one fix, below) |
| `moxi-dev check --only ruff`, `refs`, `pronouns`, `machine`, `times`, `starts` on both | pass, each |
| `moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass |
| `moxi-dev check --only lint packages/moxi packages/moxi-dev` | core pass; **moxi-dev fail**, one finding, below |

- **The 12 red tests are red at the base too.** They are in
  `packages/moxi/tests/test_install_person.py` (10) and
  `packages/moxi/tests/test_terminal_walk.py` (2), files this build does not touch. I did not
  look for their cause; they are the kind that needs a person at a terminal, run detached.
- **The lint finding is in a file this build does not touch:**
  `packages/moxi-dev/tests/test_kit.py:960`, deptry `DEP001 '_wmi' imported but missing from
  the dependency definitions`. I did not run lint at the base; the file is the base's own.
- **The names check found one thing in my code,** fixed before the commit: `KillLog`'s
  parameter `pause` read as a duration without a unit. It is `sleeper` now, as
  `moxi.memgate.Machine` names the same thing.
- The one skip of mine is `test_on_this_system_the_function_itself_says_there_is_no_such_log`,
  which runs only off Linux, since on Linux it would read the real journal.
- No test of mine waits on time, a process or a socket: the clock and `journalctl` are handed
  in, and the hang is made by replacing `subprocess.run`. One test calls
  `proc.suggested_cap()` for real, which asks this machine for its systemd. I ran the five
  repeats all the same.
- No suite was run a second time after it passed.

### The real log lines

Section 10's five cases are in `test_kills.py`, each as a test:

| Case | Test |
|---|---|
| the session's own process at its limit | `test_the_sessions_own_process_at_its_limit` |
| a browser killed at 1 PM, an end by another signal 9 at 5 PM | `test_a_browser_killed_at_1_pm_is_no_record_of_an_end_at_5_pm` |
| a group's kill first and the own limit later | `test_a_groups_kill_first_and_the_own_limit_later_are_both_listed_in_order` |
| a readable log with no record | `test_a_readable_log_with_no_record_says_read_and_lists_none` |
| a terminal session that ended the ordinary way after a kill in it | `test_a_terminal_session_that_ended_the_ordinary_way_after_a_kill_in_it` |

**Where the lines come from.** This session has no journal of the operator's machine. The
lines have the form of the kernel's line that moxi-dev's own tests already hold (the 22:02Z
kill in `test_scope.py`) and the fields `facts.md` F16 lists (`oom_memcg`, `task_memcg`,
`task`, `pid`, the time), with names, pids and times made up. They are not copied fresh from
a log. If the lead wants lines cut from the real journal of December 25 or 27, that is a
change to the test's constants only.

No test reads the machine's journal.

### Windows and macOS: owed

Neither could be run here. On both, `memory_kills` must answer `log == "absent"` and read
nothing. Two tests hold that with the platform handed in (they ran here), and one calls the
function as shipped and runs only off Linux (it has never run).

Changed test files: `packages/moxi/tests/test_kills.py`, `packages/moxi/tests/test_proc_cap.py`,
`packages/moxi/tests/test_proc_run_end.py`, `packages/moxi-dev/tests/test_scope.py`.

- **owed, Windows (mini-2) and macOS (mac-1), from the repository's root:**
  `uv run --locked python -m pytest packages/moxi/tests/test_kills.py packages/moxi/tests/test_proc_cap.py packages/moxi/tests/test_proc_run_end.py`
- **owed, macOS (mac-1):**
  `uv run --locked python -m pytest packages/moxi-dev/tests/test_scope.py`
  (on Windows the file skips itself whole, by its own mark)

### What the next stage must know

- Import from `moxi.proc`, not from `moxi._kills` or `moxi._cap`.
- The function lists every kill in the scope. It never says "memory was the cause". The
  caller looks for its own process: `[k for k in found.kills if k.pid == pid]`.
- Give `pid=` together with `wait_s=` when the end was just seen, so that the wait is not cut
  short by an older kill of another process.
- Filter by the end's time yourself (`kill.at`); the function takes a start, not an end.
- The exact names, arguments and returns are in the last section but two, below.

## Decisions the design left open

Each with its weight and whether it forecloses anything.

1. **No new public module in the core.** The code is in the private `moxi/_kills.py` and its
   names are given by `moxi.proc`, beside `Cap`, `cap_plan` and `capped_here`. A public module
   (say `moxi.memkills`) would have needed a new row in moxi-dev's `contract.CORE_MODULES`.
   Weight: small. Forecloses nothing: the file can be made public later without a caller
   changing. The module-shaping skill was not here; this is decided from the core's own
   pattern for the cap.
2. **One type for a kill, already sorted.** `MemoryKill.cap` is `own`, `group` or `machine`,
   sorted against the scope asked for. `group` means any cgroup other than the scope, which
   is what moxi-dev's code did. So a cgroup inside the scope with a limit of its own reads as
   `group` too; `oom_memcg` says which. Weight: small. Forecloses nothing.
3. **`pid=` only ends the wait.** It does not filter the list. The design says the caller
   names the process; the list stays whole so that the caller can also word "20 seconds
   earlier the system ended codex in it". Weight: small. Forecloses nothing.
4. **"The log doesn't reach back" is told by the computer's start time.** `is_whole` is true
   when the kernel's log was read and `btime` in `/proc/stat` is not later than `since`.
   `journalctl -k` shows this start of the computer only, so that is the case the design
   names ("another start of the computer"). **Not covered:** a journal that was rotated or
   vacuumed within the same start. Then `is_whole` is true and old kills are missing. Weight:
   medium, for B3's row "the log can't be read, or doesn't reach back". Forecloses nothing: a
   second check (the oldest kernel line the journal still holds) fits the same field.
5. **A hung `journalctl`.** The core's own call gives each `journalctl` 10 seconds
   (`JOURNAL_TIMEOUT_S`). A hang at the first call, or in the read of the lines, gives
   `log == "unread"` with the reason, and the lines are not read again. Worst case for a
   caller: about 10 s for the kernel's log, 10 s more for the unit's lines, plus `wait_s`.
   moxi-dev hands in its own `journalctl` call (30 s, as before), so its timing is as it was.
   Weight: small. Forecloses nothing.
6. **`oomd_after_kill=False` exists for moxi-dev.** moxi-dev never read the user journal once
   a kernel record was found, and a test of its holds that. The launcher and slots leave the
   argument alone and get both answers. Weight: small.
7. **systemd-oomd: the line only.** `by_oomd` is whether the user manager's "systemd-oomd
   killed" line stands in the unit's lines. moxi-dev also wants the unit's `Result=oom-kill`
   before it says so; that stays in moxi-dev. The design's table asks for the line alone.
   Weight: small. B3 decides whether it wants the unit's result as well.
8. **The suggested figure says "no limit" by the core's plan for a job cap.** On Windows the
   core can make a job object, so `suggested_cap` gives a figure there. Slots can't limit a
   slot on Windows before B5; saying so there is the slots doctor's own business in B3.
   Weight: medium for B3. Forecloses nothing.
9. **The figure rounds the sixth up.** "A sixth of the memory, at least 4 GiB, rounded up to
   the next 512 MiB": a value already on a step stays (24576 MiB gives 4096). Swap is half
   the rounded figure, rounded up the same way. The design's three examples come out as it
   says: 5632 and 3072 on 32 GB (31744 and 32768 MiB both), 4096 and 2048 on 8 and 16 GB.
   Weight: small.
10. **Names, without the skill.** From CONTRIBUTING.md: sizes and durations carry their unit
    (`wait_s`, `retry_s`, `max_mib`, `swap_max_mib`, `total_mib`, `JOURNAL_TIMEOUT_S`); `since`
    is a time; bools are keyword-only and read as yes or no (`oomd_after_kill`, `is_whole`).
    `MemoryKill.cap` reuses moxi-dev's word for the same three values.

### One thing the brief says that this stage does not do

The lead note says: "It also mends one thing the design names: today any earlier kill in the
scope plus a signal 9 counts as memory; after this stage it doesn't."

That rule is in the launcher (`packages/launcher/src/moxi_launcher/waiter.py`, where
`cause = memory` is set), and the launcher is not one of this stage's two packages. The
design gives the launcher's words to B3. So **this stage makes the mend possible and does not
make it**: the core now lists each kill with its pid, and B3 changes the waiter to look for
its own process.

moxi-dev has a rule of the same kind (`Outer._killed`: a run that ended by signal 9 with any
kill counted in its scope is worded as a memory kill). I left it: the design says moxi-dev
goes on taking the first record and that its words stay as before. Weight: medium. If the
lead reads the note as meaning moxi-dev's rule, that is a small change in `_killed`, and a
question for the lead, not one I settled.

### Switches

None. No setting was added, nothing ships on, and nothing needs a step after landing.

### Deploy steps for the lead

None.

## The two functions: exact names, arguments and returns

Both are read from `moxi.proc`.

### `proc.memory_kills`

```python
proc.memory_kills(scope_path: str, since: float, *, unit: str = "", pid: int | None = None,
                  wait_s: float = 0.0, retry_s: float = 0.2,
                  oomd_after_kill: bool = True,
                  log: proc.KillLog | None = None) -> proc.MemoryKills
```

- `scope_path`: the scope's cgroup path as systemd names it
  (`/user.slice/.../moxi-pane-<hex>.scope`). A trailing `/` is dropped. Empty: no kernel log
  is read.
- `since`: seconds since 1970, the session's start.
- `unit`: the unit's name. Given, the user journal is read for systemd-oomd's line.
- `pid`, `wait_s`, `retry_s`: the kernel's log is read again every `retry_s` until a kill in
  the scope shows (of process `pid`, when given) or `wait_s` have passed. With `wait_s` 0 it
  is read once.
- `oomd_after_kill`: false skips the user journal once a kill is listed.
- `log`: the machine's calls, for tests: `proc.KillLog(journal=..., platform=..., stat=...,
  clock=..., sleeper=...)`. `journal(*args)` takes `journalctl`'s arguments and returns
  `(exit code, output)`.

It raises nothing for a log it can't read. It returns a frozen `proc.MemoryKills`:

| Field | Type | Meaning |
|---|---|---|
| `log` | `str` | `"read"`, `"unread"` or `"absent"` |
| `why` | `str` | why it is unread or absent; empty when read |
| `kills` | `tuple[proc.MemoryKill, ...]` | every kill in the scope or under it since `since`, oldest first |
| `is_whole` | `bool` | the log was read and this start of the computer is not later than `since` |
| `by_oomd` | `bool \| None` | systemd-oomd's line stands for the unit; None: not asked, or the unit's lines can't be read |

Each `proc.MemoryKill` (frozen): `at: float | None` (seconds since 1970), `pid: int | None`,
`task: str` (the process's name), `task_memcg: str`, `oom_memcg: str | None` (None: the whole
machine), `cap: str` (`"own"`, `"group"` or `"machine"`).

What each state returns:

| Case | `log` | `why` | `kills` | `is_whole` | `by_oomd` |
|---|---|---|---|---|---|
| read, kills found | `read` | `""` | the kills | by the start time | True or False with `unit`; None without, or when skipped |
| read, none found | `read` | `""` | `()` | by the start time | as above |
| the user may not read the kernel's log | `unread` | `this user can't read the kernel's log (journalctl -k -b -n 1 gives no line; the groups adm, systemd-journal or wheel can read it)` | `()` | False | still asked for |
| `journalctl` can't be started | `unread` | `journalctl could not be started` | `()` | False | None (the same call fails) |
| `journalctl` hangs | `unread` | `journalctl gave no answer within 10 seconds` | `()` | False | None if that call hangs too |
| no `scope_path` | `unread` | `no scope was named, so no kill could be tied to one` | `()` | False | still asked for |
| macOS, Windows | `absent` | `this system keeps no log of the kernel's memory kills (Linux does)` | `()` | False | None; nothing is read |

With `log == "unread"`, empty `kills` says nothing about the scope. With `log == "read"` and
`is_whole` false, kills before this start of the computer are not in the list.

A read of the lines that fails with another exit code after the first call passed leaves
`log == "read"` with no kills, as moxi-dev's code did.

### `proc.suggested_cap`

```python
proc.suggested_cap(env: Mapping[str, str] | None = None, *, total_mib: int | None = None,
                   system: _cap.System | None = None) -> proc.SuggestedCap
```

- `total_mib`: the machine's memory. None: read here (`MemTotal` on Linux, else the system's
  physical memory by psutil). It raises `OSError` when that can't be read.
- `env`, `system`: as `proc.cap_plan` takes them.

It returns a frozen `proc.SuggestedCap`:

| Field | Type | Meaning |
|---|---|---|
| `max_mib` | `int \| None` | a sixth of the memory, at least 4096, rounded up to the next 512 |
| `swap_max_mib` | `int \| None` | half of `max_mib`, rounded up to the next 512 |
| `total_mib` | `int` | the memory the figures come from |
| `why` | `str` | empty with a figure; where no job cap can be made, both figures are None and this is the plan's reason |

### Also there, for tests

`moxi._kills.scope_kills(text: str, scope_path: str) -> list[MemoryKill]` reads handed-in
lines and reads no log. moxi-dev's tests use it; it is not given by `moxi.proc`.

## The cloud session

### The notes copy

- **Where:** `/home/user/moxi-notes`, beside `/home/user/moxi` and `/home/user/loadout`.
- **Size:** 546M in all, of which `.git` is 110M. **Files:** 31,455 outside `.git`.
- **How long its clone took:** not measured. The task fired at 05:59:58 UTC and the clone's
  files carry 06:00:15 to 06:00:18, so all three clones were done within about 20 seconds.
- **Commit of the copy:** `fd69040747f179f7d4d53e78e645766fd2761b7c`.
- **Read, all under `notes/designs/resource-guard/`:**
  - `brief-b2-build-2.md`, whole.
  - `design.md`, whole, in place of `versions/design-v6.md`.
  - `facts.md`, whole.
  - `lead-notes.md`: its headings, and the sections `#v3`, `#c17-end-1`, `#b12-commissioned`
    and `#c24-fleet`.
  - `base-b2-2.md`: its start, its headings and its end. It is the commission, the design
    and `facts.md` in one file; its lines 59 to 767 differ from `design.md` by one empty line
    at the end, so I read the design in `design.md`.
- **Sent to and not there:**
  - `versions/design-v6.md`, named in the brief's lead note. As told, `design.md` was read in
    its place. I could go on.
  - `b2-build.md`, named in the brief ("read ... their sections in b2-build.md"). Not there.
    The branch had no commit since the base, so there was no earlier section to read. I
    could go on.
  - The module-shaping skill, named in the commission's checklist and the repo's lines. Not
    a file of the copy. I went on with CONTRIBUTING.md; see decision 10.
  - "The earlier stages' build reports in the round folder": B2 has no earlier stage. The
    `build/` folder holds B1's `b1-brief.md`, `b1-g1.md` and `b1-g2.md`; B1 runs beside this
    stage and shares no file with it, so I did not read them.
  - `~/tmp/moxi-lead/rg/` and `~/tmp/moxi-lead/rg3/rules.py`, named in `lead-notes.md` and
    `facts.md`. Not in the copy, and not needed for this stage.
- Nothing in moxi-notes was changed and nothing was pushed to it. loadout was not touched.

### What this session could not do that a builder on the lead's computer does

- **The rounds commands** (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`): none
  run; there is no round store. No switch was owed.
- **The test machines** (mini-2, mac-1, `moxi remote run`): none reached. The Windows and
  macOS runs are owed, with their commands above.
- **The commit step** (`moxi repo rules`, the Commit-Check trailer): not run. The message is
  in the repository's style with `[skip ci]` as its last line.
- **Skills** (module-shaping, the commit skill): not here.
- **The operator's journal:** not here, so the test's lines are shaped after the repo's own
  recorded kill and not cut fresh from a log.
- **The cloud check of the tip** (`moxi rounds check ... --wait`): the lead's or the queue's.

### What had to be installed or worked around

| What | Time it cost |
|---|---|
| `native-tls = true` in `/etc/uv/uv.toml`, the user `checker`, copies of `uv` and the certificate bundle, `safe.directory`, `tini` by apt | about 45 s, in one command |
| The first `uv run`: 93 packages installed | a few seconds; they were cached |
| Every `chown` of the checkout back to `checker` makes uv build the 28 workspace packages again at the next run | 3 to 15 s for each run, about 15 runs |
| moxi-dev commands outside pytest: a wrapper that points HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME into `/home/checker/scratch/home` and sets the null keyring | 1 minute to write |
| `moxi-dev check --only` refuses `--base`: the first pass of seven checks was lost | 3 s |
| The whole suites and the static check ran detached with a log, since a foreground command ends after 10 minutes | none beyond the wait |
| I waited a fixed 7 minutes on moxi-dev's suite, which took 2 min 40 s | about 4 minutes idle |

### Times (UTC, 2026-12-28)

- First command: 06:00:21.
- Push of the build commit: 06:30:28. The report's commit and push follow it; its time is in
  the session's final message.
- Of about 30 minutes to the build's push, about 17 were test and check runs: the core's
  whole suite 4.5, the same two files at the base 1.5, moxi-dev's whole suite 2.7, the static
  and lint checks 3, the seven `--only` checks twice about 3.5, the five repeats and the
  short runs about 2.

## Hand-in

state: done
left: none
owed: the Windows and macOS runs of the changed test files, with the commands under "Windows and macOS: owed"; the cloud check of the tip, which the lead or the queue sends

The stage's one slice is built in `ad89ab0e7d2832d80ee4d3a8ddc17a5417caebb3` on
`claude/cloud-build-rg-b2`, from base `4a8de56f94abec450aa3e87b79abd5d0d698fca4`. Nothing is
uncommitted but this report, which is its own commit after it. No `moxi rounds` command was
run, and the build was not finished or merged.

For the lead to look at before the check:

- The build commit carries the repository owner's name as author and committer, by my error.
- 12 core tests and one lint finding are red here and at the base; none is in a file this
  build touches.
- The mend of "an earlier kill plus a signal 9 counts as memory" is the launcher's and is
  left to B3; whether moxi-dev's own rule of that kind should change is a question for the
  lead.
- `is_whole` does not see a journal that was rotated within one start of the computer.
- The test's log lines are shaped after the repo's recorded kill, not cut fresh from a
  journal.

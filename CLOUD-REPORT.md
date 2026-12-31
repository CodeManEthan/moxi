# B1 build: the connector's status off the loop

Built in a cloud session, on Linux (one container, 4 cores), on branch
claude/cloud-build-cnls-b1 from base 37e9325fad49866a9392a11d4d711753af851240. It stands
in for b1-build.md in the round folder.

## The measurement (before any build)

A throwaway `moxi-connector-server` of this session's own, in a scratch home, with every
provider of the `moxi.connector.providers` group started (comms, launcher, memory, notes,
projects, rounds, sessions, usage; comms without its daemon). memory's index filled by its
own writer (`moxi_memory.index.writer`) with 400,000 rows over 4,000 sessions and 4,000
agents, 8,000 of them with no writer (the file about 1 GB). The other stores empty.

Each provider's `status()` alone, in-process, seconds (first read, then a second):

| provider | warm | cold page cache | cold, a disk writer running |
|---|---|---|---|
| memory | 0.012-0.029 | 0.424, 0.585 | 1.529, 1.569 |
| notes | 0.010 | 0.010 | - |
| every other provider | <= 0.002 | <= 0.002 | - |
| `instructions.status()` | 0.001 | 0.001 | - |
| the rest of `status_rows` | about 0.015 | about 0.016 | 0.016-0.025 |

Against the server's control socket (`checks.ask("status")`): 0.015-0.032 s warm, 0.368 s
cold, 1.720 s cold with the disk writer. The server's own loop guard logged "the loop was
blocked for 0.34 s" and "the loop was blocked for 1.66 s" at those two asks, and nothing
at all over six full `moxi doctor --json` runs on a warm cache (three of them with 12 CPU
hogs and a disk writer running).

What holds the loop: `Control.status`, run on the loop, and in it memory's `search` row
(`moxi_memory.connector.search_row`): `count(*)` over the whole `rows` table and the scan
for rows with no writer, which read the whole index from disk when it isn't cached. It
grows with the index and with a busy disk; a store larger than this one on a machine at
load 21 gives the seconds the server's log shows. A full doctor asks `status` twice (the
`process` row's snapshot and the `server` HEALTH row). The lead is right; comms' status,
untimed before, takes 1 ms here (its store holds no names).

## Slice 1: the whole of note-b1.md

Commit b071d6719 `connector: read status off the loop, bounded`.

aio.py changed: no.

### What was built

1. **Status off the loop, bounded, one read at a time** (packages/connector):
   - `providers.Registry.read_status(wait_s=STATUS_WAIT_S)`: each started provider's
     `status()` runs in a thread of its own, all at once, waited for 1.5 s in all
     (`STATUS_WAIT_S`, under the client's 2 s `checks.ASK_WAIT`). A provider not done by
     then gives one `warn` row `<module> status` ("not read: its status took longer than
     1.5 s, so its own rows are left out of this answer") and is returned among the
     modules not read. The rows keep the order and shape `status_rows()` gives;
     `status_rows()` itself is unchanged in what it returns (split into `_entry_rows`,
     `_provider_rows` and `_own_rows`, which both use).
   - `providers.Runs`: calls in threads, one per key at a time; a key still running is
     handed the running call's future. So a hung `status()` holds one thread, is never
     started twice, and its result serves the next read that comes while it still runs.
   - `control.Control.status`: one read at a time (`_status`, shielded): an ask that
     comes while a read runs gets that read's answer. The instruction targets
     (`instructions.status()`) are read the same way, within the same bound. The answer
     keeps every field it gave and adds `unread`: the modules not read in time, and
     `instructions` when the targets weren't (then `instructions` is null).
   - The doctor needed no change: the `warn` row goes through `status_fault` like any
     provider's row, so the doctor shows "memory status: warn: not read: ..." with
     "see moxi doctor memory", and its `process` row stays ok.
   - `moxi connector status` prints "instructions: not read" when the targets were late.
   - README (the provider contract's `status()`), provider.py's docstring, the module
     docstrings of control.py and providers.py, CHANGELOG under Unreleased.
2. **The loop guard's line names what the loop ran: left out, not cheap.** The guard is
   a task that sleeps 50 ms and measures how late it woke; when it runs again the
   callback that held the loop has ended. asyncio keeps the running handle only in debug
   mode (`loop._current_handle`, private, set only with debug on, which slows every
   callback), so naming it needs either debug mode or a watchdog thread that samples the
   loop thread's stack (`sys._current_frames`) while the loop is late: a new thread and
   more than one line in the core. aio.py is unchanged, so this build doesn't wait on
   moxi/pypi-release B9.
3. **Other places where the connector runs a provider's reading on the loop.** None left:
   sections (`startup` reads), reply lines, identities (`on_identities`), session
   takers, gate `peer` and `check_identity` already run in threads. Places on the loop
   that are not a provider's reading, listed and left as they are:
   - `Registry.serves_startup()` reads and parses the connector's config file
     (`startup.settings.instructions_enabled()`) on the loop at every tool call, and in
     the `startup` row; `facilitate.Switches.is_on` stats its file at every call.
     Small reads; moving them is more than a few lines (every caller is sync).
   - A provider's async tool function runs on the loop until it hands its work to a
     thread; each provider here does (`limit.run`, `to_thread`), but that is the
     provider's code, not the connector's.
   - All offloaded work of the daemon shares the one-thread default executor
     (`moxi.aio.run(workers=1)`): call-log writes (durable, fsync), the grants file, the
     origin's read, the identities push. A slow fsync delays the others, not the loop;
     the guard doesn't see it. Not changed.

### The measurement, after the build

The same throwaway server (scratch home, the filled memory index), on the new code, cold
page cache and a disk writer running, a second client timing `probe_expect` (answered on
the loop) every 20 ms while `status` read:

| run | status took | unread | longest `probe_expect` |
|---|---|---|---|
| 1 | 0.908 s | none | 0.030 s |
| 2 | 1.506 s | memory | 0.019 s |
| 3 | 1.507 s | memory | 0.024 s |

Then three full `moxi doctor --json` runs against it (the first on a cold cache, 16.8 s
in all, the next 3.0 and 2.9 s): the server's guard logged no line at all (none over
0.1 s) over the six asks and the three doctors. The first doctor's connector rows said
"process: ok" and "memory status: warn: not read: its status took longer than 1.5 s, so
its own rows are left out of this answer"; the next two read memory's own rows. On the
base code the same conditions gave "the loop was blocked for 1.66 s" at one ask.

### Tests

New file packages/connector/tests/test_status_off_loop.py:

- `test_a_tool_call_is_answered_while_a_provider_status_takes_3_s`: a provider whose
  `status()` holds 3 s; while a status ask holds it, an echo tool call over HTTP is
  answered in under 0.5 s. **On the base code it fails: "the tool call took 3.01 s while
  status read"** (run with the build's sources stashed).
- `test_status_gives_every_field_it_gave_with_the_rows_in_their_order`: every field, the
  rows equal to `status_rows()`, a level out of range read as fail, a raising
  `status()` a fail row, the instruction targets as `instructions.status()` gives them.
- `test_a_provider_past_the_wait_is_named_unread_and_the_doctor_warns`: with a 0.2 s
  bound, the answer comes in time, names `slow` unread with its warn row, keeps the
  other provider's rows; `doctor.rows()` gives `process` ok and `slow status` warn.
- `test_asks_while_a_read_runs_share_its_answer`: two asks, the second waited for by an
  event at the server, one `status()` call, equal answers.
- `test_a_status_still_running_is_not_started_again`: two late reads call it once; once
  it ends, the next read calls it again and reads its rows.
- `test_instruction_targets_past_the_wait_are_named_unread`.

No fixed sleep in them: each waits on an event, or polls with the kit's bounded
`wait_for`.

Runs, all on Linux in this container, `-n 2`:

| run | result |
|---|---|
| connector, whole default tier, at the base | 1433 passed, 35 s |
| test_status_off_loop.py on the base's sources | 6 failed, 18.2 s (the tool call took 3.01 s) |
| test_status_off_loop.py, five times | 6 passed each time (4.5, 1.8, 1.8, 1.8, 1.8 s) |
| connector, whole default tier | 1439 passed, 32.9 s |
| connector, `-m browser` (Chromium) | 1 passed |
| connector, `-m "slow or timed"` | 4 passed |

### Checks

- `moxi-dev check --only` names, refs, ruff, pronouns, machine, times, starts on
  packages/connector: each clean.
- `moxi-dev check --only lint packages/connector`: import contracts 2 kept, 0 broken;
  deptry no issues in src and tests; exit 0.
- `moxi-dev check --static`: exit 0, 190 s; tags, refs, names, ruff, release, pronouns,
  machine, times, reads and starts pass. It counts changes since main, which here is
  GitHub's old main, and named no package; `--static` takes no `--base`. The queue's
  check at the tip covers the scoped pick.

### For whoever goes on

Nothing is left of the slice. The bound is a module constant, and `Control` takes
`status_wait_s` (tests set it on the running control).

## Decisions the note left open

- **The bound, 1.5 s for all providers together** (weight: low). It must sit under the
  client's 2 s wait, or the doctor fails the `process` row as before. A memory index on
  a cold, busy disk reads past it: then its rows wait for the next ask. Forecloses
  nothing; a setting could follow if one bound doesn't fit every machine.
- **A late provider's rows are left out, not kept from an earlier read** (weight: low).
  The note asks that it be named as not read; showing old rows as current would mislead.
  A read that ends after its answer has gone is dropped. Forecloses nothing.
- **The connector's own rows (identities, startup, reply lines) stay on the loop**
  (weight: low). They read memory the registry holds, but the `startup` row reads the
  config file, as every tool call already does. Listed under 3.
- **Providers' `status()` now run at the same time as each other and as tool calls**
  (weight: medium). Before, they ran one after another on the loop thread, still beside
  tool calls in threads. One provider's `status()` never runs twice at once. A provider
  whose `status()` touches state its tools change without a lock could now see it change
  midway; comms' link reads its state under its lock; the others read files and stores.
  No restriction and no capability lost.
- **The guard's naming is left out** (see 2), so aio.py is unchanged.

No switch: nothing added is off by default, and nothing needs a step after landing.
No deploy step: a restart of the connector's server, which any update gives, puts it in
place.

## Questions

None for the operator. For fleet-lead: the measurement found memory's `search` row, as
read on a cold cache, as what holds the loop; memory's own read (`count(*)` and the
writer scan over the whole index on every status) could be made cheaper in memory, which
is outside this note's scope and isn't built.

## The cloud session

- **The notes copy**: /home/user/moxi-notes, beside the moxi checkout; 806 MB, 38,541
  files. Its clone was done before the first command, so its time isn't known here.
- **Read in it**: notes/designs/connector-loop-stalls/cloud-prompt-b1.md,
  brief-b1-build-1.md, note-b1.md, evidence-b1.md, base-b1-1.md (its commission and its
  copy of the note), lead-notes.md, round-note.md, slices-b1.txt, note-b1-queue.md,
  queue-cnls-b1-vb1.md (its head: a checker's brief, not this build's), and lines 319 and
  704 of notes/small-fixes.md (the same text evidence-b1.md copies).
- **Sent to but not in the copy**: design.md (the round has none, as the prompt says;
  note-b1.md is the scope); b1-build.md (no earlier slice: nothing to read, none needed);
  the comms messages 4611686018427475463, 475464 and 475495, and the watch report
  agents/watch-keeper/reports/2026-12-30-1959-watch.md (evidence-b1.md copies 475463 and
  the report's last section; 475464 and 475495 are not copied, and the work went on
  without them); the commit and module-shaping skills (CONTRIBUTING.md read instead);
  the state of moxi/pypi-release B9 (not needed: aio.py is unchanged).
- **Not possible here that the lead's computer does**: the rounds commands (claim, next,
  check, merge-target, finish, switch); the test machines mini-2 and mac-1 and moxi
  remote run; the commit skill's `moxi repo rules` step and its Commit-Check trailer
  (each commit here carries a plain message ending in [skip ci]); the skills; Firefox
  and WebKit; the real stores and the live server (by the brief, never touched anyway).
- **Decided without a skill**: the commit message in the repo's style (a `connector:`
  subject, a plain body); the new public names follow CONTRIBUTING.md (`wait_s`,
  `status_wait_s`, `STATUS_WAIT_S`, the `unread` field, `__all__` sorted).
- **Installed or worked around**: uv's native TLS in /etc/uv/uv.toml, the `checker` user,
  uv and the CA bundle copied, the checkout chowned (about 1 min); tini from apt (under
  1 min, in the background); Playwright asked for chromium-1248, linked to the
  preinstalled chromium-1243 and its headless shell under
  /home/checker/.cache/ms-playwright (about 1 min); `moxi-dev check --only machine` and
  the lint step ran past the 2-minute foreground bound and were waited on (no cost).
  Dropping the page cache (/proc/sys/vm/drop_caches) worked as root, which the cold
  measurements used.
- **Times (UTC, 2026-12-31)**: first command 03:15:50; the report's push is the last
  push, right after 03:45. Test and check runs: about 12 minutes of the wall time
  (pytest about 3 min, the moxi-dev checks about 8 min, the doctor runs about 1 min).
- **Tokens**, from this session's transcript
  (/root/.claude/projects/-home-user/<session>.jsonl), taken at 03:43:58 UTC, summed once
  per message id: input_tokens 192, cache_read_input_tokens 14,414,231,
  cache_creation_input_tokens 173,130, output_tokens 56,168, 103 requests.
- **Kept for no next run**: the probes and logs of this session (the measure, fill,
  during and doctor scripts under /home/checker) go with the container; what they found
  is in this report.

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the touched package, from the worktree: `uv run --locked python -m pytest packages/connector -n 2` bounded as the lane bounds it, the changed test file being packages/connector/tests/test_status_off_loop.py (also alone, five times: `uv run --locked python -m pytest packages/connector/tests/test_status_off_loop.py -n 2`)
owed: macOS run on mac-1, the same: `timeout -s INT -k 30 900 uv run --locked python -m pytest packages/connector -n 2`, then `timeout -s INT -k 30 300 uv run --locked python -m pytest packages/connector/tests/test_status_off_loop.py -n 2` five times
owed: connector's browser test in Firefox and WebKit: `timeout -s INT -k 30 600 uv run --locked python -m pytest packages/connector -m browser -n 2 --browser firefox` and the same with `--browser webkit`
owed: the measurement against copies of the real stores, on the lead's computer, never the live server: a throwaway `moxi-connector-server` with HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME in a scratch home holding copies of the stores; then, with that env, `uv run --locked python -P measure.py 3` (each provider's `status()` timed alone: `Registry.from_group()`, `start`, then `provider.status()` per entry and `instructions.status()`, as in this report's first table) and three `uv run --locked moxi doctor --json` against it, reading its log for "the loop was blocked for"; remove the copies after
owed: the queue's check at the tip: `moxi rounds check moxi/connector-loop-stalls B1 --wait`

Slice 1, the whole note, is in commit b071d6719 on claude/cloud-build-cnls-b1; this
report is the commit after it. The lead queues the finish; aio.py is unchanged, so the
landing waits on nothing in the core. Windows and macOS runs follow as a queue job.

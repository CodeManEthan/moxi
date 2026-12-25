effort: high

# Cloud report: the whole unit put back

Start commit: `418dc17c0114805a85ec326dfb22c8a0cdee8dc4` (merge of `loadout-asks-the-placer`).
Branch: `claude/cloud-sg-b29-whole-unit`. Build commit: `b08306d9ac9e94a90f4ccd7a6c358ffe6451f2a7`.
Everything is in `packages/moxi`; no other package changed, no version changed.

## What was built, file by file

- `src/moxi/units/_types.py`: `PutBack` gains its last field `copied`. New frozen
  dataclasses `DiffFile`, `LoadTry` and `Difference` (fields below).
- `src/moxi/units/__init__.py`: `differs(module, name, *, runner=None)`;
  `put_back(module, name, keep, whole=False, runner=None)` with `whole` keyword-only;
  `read_env_line(line)` and `plist_json(value)`; the new names in `__all__` (sorted) and
  in the module docstring's table. `differs` takes no lock.
- `src/moxi/units/_backend.py`: the backend protocol gains `differs` and
  `put_back(..., *, whole=False)`.
- `src/moxi/units/_systemd.py`: `user_control_dir`, `user_data_unit_dir`;
  `SystemdBackend(person_dirs)`; `differs` (one `show` of every recorded unit for `Id`,
  `LoadState`, `DropInPaths`, `NeedDaemonReload`; recorded files compared byte for byte;
  every `*.conf` without a Moxi mark in `<unit>.d` of the person's three unit dirs; a
  loaded drop-in outside them is `left` when it sets `ExecStart=` or can't be read, else
  `beside`); `put_back(..., whole=True)`: copies first, writes each recorded file as
  recorded, removes each named drop-in whole, one `daemon-reload` (also for `reload`
  alone). `unquote_env_line` is what `read_env_line` reads with.
- `src/moxi/units/_launchd.py`: `differs` (plist compared by parsed values, so a binary
  rewrite with the same values is no difference; lines `Key=<plist_json>`); `put_back`
  sets the mark after the copies and before the write; restarts while the mark counts
  go through `_load_again`; a bootstrap that itself succeeded (install write, start,
  turn-on, `start_id`) takes the mark off; `login(fence)`; `plist_json`. Module docstring
  describes the mark.
- `src/moxi/units/_load_again.py` (new): the detached process (`bootout`, wait until
  unlisted, `bootstrap`, write the outcome under the record's own file lock), its
  `start`/`launch`/`wait` for the caller, and `main`.
- `src/moxi/units/_fence.py`: launchd verb `bootsession` = `sysctl -n kern.bootsessionuuid`.
- `src/moxi/units/_schtasks.py`: after each `/create` the task is read with
  `/query /tn T /xml` and that text kept (`printed`); `differs` compares the printed text
  (Settings `Enabled` aside), or with no kept text the program; `put_back` (whole or not)
  registers with the switch the task has now, from a temporary copy when it differs.
- `src/moxi/units/_written.py`: new keys kept on every write (below); `row`,
  `keep_printed`, `set_load_again`, `take_load_again`, `end_load_again`.
- `README.md`: the `unit-writes.json` / `moxi.units.put_back` sentences only.
- `CHANGELOG.md`: one bullet at the top of `## Unreleased`.
- Tests: `tests/fake_launchctl.py` (new, a file-backed launchctl shared with the detached
  process), `tests/test_units_load_again.py` (new), `tests/test_units_put_back_whole.py`
  (new), additions in `tests/test_units_schtasks.py`, `tests/test_units_fence.py`,
  `tests/fake_backend.py`, `tests/test_units_definition.py`.

## Public names and fields

- `differs(module, name, *, runner=None) -> Difference`
- `put_back(module, name, keep, whole=False, runner=None) -> PutBack`
- `read_env_line(line: str) -> tuple[str, str]` (ValueError for another form)
- `plist_json(value) -> str`
- `Difference(module, name, backend, files: tuple[DiffFile, ...] = (), left: tuple[Path, ...] = (),
  beside: tuple[Path, ...] = (), reload: bool = False, load_again: bool = False,
  load_try: LoadTry | None = None, problem: str | None = None)`; properties `ok`
  (no problem) and `changed` (files or reload).
- `DiffFile(path: Path, now: tuple[str, ...] | None, recorded: tuple[str, ...] | None)`
  (now None: missing; recorded None: not Moxi's, removed by a whole put-back)
- `LoadTry(at: str, ok: bool, answer: str)`: the last detached restart's outcome.
- `PutBack(..., copied: tuple[tuple[Path, Path], ...] = ())`: (file, its copy).

## New write-record keys (extra keys of a row, `"version": 1` unchanged)

- `printed`: str, Task Scheduler's XML of the task read right after registering; kept
  only while the row's text stays the same.
- `load_again`: `{"id": hex, "at": UTC stamp, "boot": str|null, "asid": str|null}`.
- `load_tried`: `{"id", "mark", "at", "ok": bool, "answer": str, "boot", "asid"}`.

`load_again` and `load_tried` are kept by every row write (`record`, socket rows,
`mark_person`, `keep_printed`); only a successful bootstrap takes them off, and the
detached process only when the row still has the mark id it read.

What an older Moxi's next write drops: its `record()` and `mark_person` rebuild a row from
its own fields, so a row it writes loses `printed`, `load_again` and `load_tried`. Then a
Windows task compares by program until registered again, and a macOS daemon put back but
not yet loaded again is restarted with `kickstart` (the old program runs until the next
load, as before this change). Nothing fails to read.

## Every place that runs `/create`, `bootstrap`, `kickstart` for a module unit

- `_schtasks.py` `_write` `/create` (plan apply): then reads `/query /xml` and keeps it; a
  failed read keeps no text and the registering stands.
- `_schtasks.py` `put_back` `/create` of the recorded file, or `_create_from` of a
  temporary copy with the switch it has now: then the same read and keep.
- `_task.py` `_create` (one-command tasks, no module unit): unchanged.
- `_launchd.py` apply, `upgrade = "restart"`: `kickstart -k`, or while the mark counts the
  detached bootout + bootstrap.
- `_launchd.py` `_write` `bootstrap` (install, changed plist): success takes the mark off.
- `_launchd.py` `_load` `bootstrap` (start, enable, `start_id`): a bootstrap that itself
  succeeded takes the mark off; "already loaded" read as done keeps it.
- `_launchd.py` `_restart` (`restart` act of a daemon): marked unit with a counting mark →
  detached load again, else `kickstart -k`.
- `_launchd.py` timer `start`/`restart`: `kickstart` unchanged.
- `_session.py` `bootstrap` (session jobs, not module units): unchanged.

Max caller wait: the caller waits for the detached process at most `WAIT_S` = 105 s
(three 30 s supervisor calls, the 5 s unlisted wait, 10 s for the start). Before that it
reads the login (`sysctl`, `print`, 30 s limit each), so at most 165 s for one daemon.
On no answer in time the act fails with a line saying the write record will have it.

## Tests added and what each proves (failing line without its rule)

"m" = checked by mutating the rule and running; "r" = by reading the assertion.

`tests/test_units_load_again.py`
- binary plist same values no difference: parsed compare (m, line 109)
- differs → whole → differs names nothing; the put-back marks the row (m, 130)
- whole put-back of nothing differing copies and marks nothing (r, 138)
- copy fails changes nothing (r, 149); write fails names what it did not reach (r, 163)
- unreadable plist is a problem, nothing changes (r, 173); no record differs in nothing (r, 178)
- no mark → restart is kickstart (r, 186)
- put-back marks, restart loads again through the detached process (m, 358)
- bootstrap fails keeps the mark, says not loaded (m, 215)
- already loaded right after bootout is a failure (m, 229)
- turn-on told already loaded keeps the mark (m, 239)
- start that loads takes the mark off (m, 248); install that loads takes it off (m, 265)
- install that writes without loading keeps it (r, 278)
- upgrade restart of an unchanged daemon loads again (m, 289)
- mark of another login counts for nothing (m, 299); login unreadable then / now counts (m, 316)
- caller ended by the bootout still loads (r, 361; m restart-reads-mark fails it)
- failed bootstrap with the caller gone is on record (m, 100: outcome never written)
- second put-back while the process runs keeps its own mark (m, 100)
- the process calls only the program it is given; real launchctl is refused (r, 428)

`tests/test_units_put_back_whole.py`
- untouched unit: nothing (r, 135); env line, limit and unit file go whole, copies paired (m, 156)
- drop-ins in each person dir, service and socket (m, 178 / 181)
- Moxi-marked drop-in no difference (m, 194); system / every-service / prefix / runtime stays,
  program-setting one is left (m, 211); reload alone (m, 225)
- copy fails (m, 238); fails in the middle (m, 261); show fails (r, 271); unreadable drop-in (r, 282)
- no record (r, 287); without whole a non-program drop-in stays (r, 295)
- env line and plist value read back (m, 305; r, 320); refuses another form (m, 324)
- every write keeps the mark (m, 355); load takes only the mark it read (m, 365)
- printed kept only while text stays (m, 386); version stays 1 (r, 394); newer version named (r, 411)

`tests/test_units_schtasks.py`
- Windows prints more → no difference (m, 482)
- a setting / a second trigger differ and are gone (m, 504; m keep-printed 500)
- off stays off, on stays on, whole and not (m, 524)
- no kept text reads by program (r, 538); read fails after registering (r, 562)
- copy fails registers nothing (r, 572); registering fails names reach (r, 581)
- read fails is a problem (r, 593); no record (r, 598)

`tests/test_units_fence.py`: `bootsession` builds `sysctl -n kern.bootsessionuuid`, refuses
any other argument, the launchd verb set is closed (r, 103).

Tests whose claim changed:
- `test_units_definition.py` `test_launchd_put_back_copies_and_restores_the_whole_plist`,
  `test_launchd_put_back_returns_a_failed_restore_write`: "no supervisor call" became "no
  call but the login's two reads" (runner `_login_reads` in place of `_never`).
- `test_units_schtasks.py` `test_a_new_daemon_is_written_utf16_created_and_run`,
  `test_a_new_timer_is_created_and_not_run`, `test_a_changed_daemon_is_ended_recreated_and_run`,
  `test_a_changed_daemon_with_upgrade_keep_is_recreated_without_end_or_run`,
  `test_a_disabled_daemon_is_created_disabled_and_a_flip_takes_effect_now`: each call list
  now has `/query <task> /xml` right after `/create`.

## Suites run

- `packages/moxi`, all 103 test files in 18 parts of 6 files, `-n 4`,
  `uv run --locked --all-packages pytest`: 7158 passed, 0 failed, 198 skipped; 250.9 s wall
  summed over parts.
- `tests/test_units_load_again.py` five times under `-n 2`: 23 passed each time
  (3.67 s, 3.54 s, 3.63 s, 3.39 s, 3.74 s).
- `moxi-dev check --static`: exit 0 (names, refs, ruff, pronouns, machine, times pass).
  The first run named seven MX3 naming findings in my files (folder → `*_dir`,
  environment → env); fixed.
- `moxi-dev check --only lint`: exit 1 on one finding outside my files,
  `packages/moxi-dev/tests/test_kit.py:960` DEP001 `_wmi`, present at the start commit;
  the `moxi` package's lint passes.

Failures met while building and their causes: two launchd put-back tests ran with a runner
refusing every call while the put-back now reads the login (claim changed, above); five
schtasks call lists lacked the new read (above); a second-put-back test reloaded the
label in the fake before the restart (test fixed).

## Choices

- Minor: new names and a keyword-only `whole=False`; every existing call behaves as before
  except the macOS restart after a put-back and the Windows switch, both named in the
  CHANGELOG. Forecloses nothing: the record stays version 1.
- A timer's `.timer.d` drop-ins count with the service's.
- A put-back with no write record keeps today's problem; `differs` with none is empty, ok.
- A drop-in outside the person's dirs that can't be read is `left` with a problem, and the
  whole act then changes nothing.
- The detached restart is for daemons. A timer put back is marked too; its restart stays
  `kickstart`, and its mark comes off at its next real load (install, start, login).
- New fence verb `bootsession` for the boot's id.

## Deploy steps

None beyond a release of `moxi`. Existing rows have no `printed` and no mark: Windows
compares by program until a task is registered again; macOS restarts as before until a
put-back.

## Source files not foreseen

`_fence.py` (the boot id needs its own verb), `_load_again.py` (the process must outlive
a caller the bootout ends), `tests/fake_launchctl.py` (a launchctl two processes share),
`tests/test_units_fence.py` (the closed verb set).

## Scan

`moxi publishing scan --ci --rev HEAD --from 418dc17c0114805a85ec326dfb22c8a0cdee8dc4 .`
exited 0 and printed no finding (only uv's build lines). My own diff was also read for
home paths, machine names, user names, tokens and keys: none.

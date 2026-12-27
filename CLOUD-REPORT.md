# Cloud report: launcher start count routes

effort: high

Nothing in the text had to be left as the code has it: every point is built. One name was
changed to pass CONTRIBUTING's name rules: the body key `own_folder` stays as the text
names it on the wire (as `/api/agents-dir` already sends `own_folder`), but its Python
bindings are `in_own_dir` and `_in_own_dir`, since the names check refuses `folder` in a
code name (MX3).

## Start commit

`c524fa4ab36b7a87da8e59fa0985c044bb7e2b5a` (Merge branch 'filter-waits-for-its-list'),
on branch `claude/cloud-cost-b12-routes`. The start commit had none of this stage: no
routes, no `[]` for `start_text_off`, and `wasOf` still sent `""`.

## What was built, file by file

- `packages/launcher/src/moxi_launcher/start_count_page.py` (new): both handlers.
  `read_start_texts` (`GET /api/start-texts`): `names` from `turns.start_plan(PLAN_HARNESS)`
  entries, `off` from `start_text.names(presets.layered(Request(), some_target=True).values)`;
  asks no start preview. `count_start` (`POST /api/start-count`): own-folder cwd
  (`presets._NAME` in full, else `OwnFolderName`, code `bad-name`), then
  `pagehandlers.launch_request`, `job.placed` (on `NoPlace` the request's `cwd` is the home
  folder, `is_home` true), `api.preview`, `api.start_count`. The kept counts: an
  `OrderedDict` under a lock, a random id (`secrets.token_urlsafe`), `KEEP_S = 600.0` from
  the asking by `time.monotonic`, `KEPT_MAX = 8`, oldest dropped first, nothing kept with a
  problem. Rows: `key`, `label`, `fixed`, `is_locked`, `about` as specified; `own` with
  both scopes (`rounded_tokens` of each scope's characters), reasons capped at 5 plus
  `and N more`, paths shortened by `start_count._shown_path` with the launch env's home.
  Refusals (`pagehandlers.REFUSALS`) are `refused` with their problem; anything else is
  `failed`, logged by type through `pagehandlers._log_once`. `call.busy` is held for the
  call only (`preview` for the act, `read` for the read).
- `start_count.py`: `_about` is public as `about`; new `ESTIMATE`
  (`Estimated from the text itself.`), `NOT_COUNTED` and `not_counted(tool)`. The printed
  block and `--json` are unchanged.
- `page.py`: both routes declared (sorted), neither the gateway's; answer shapes to the
  last key (`START_STANDING`, `START_TEXT`, `START_TEXTS`, `START_COUNT_ASK`, `START_ROW`,
  `OWN_FILES`, `START_COUNT`); `START_TEXTS_MAX = 256`, `START_TEXT_NAMES` (list of
  `PATH_MAX` strings), used by `off` and by `NEW_AGENT`'s `start_text_off`. Reasons
  (`detail`, a row's `about`, `own.reasons`) are marked `scrub`. Route docstring list
  updated.
- `presets.py`: `EMPTY_LIST_ROW = "start_text_off"` with its reason; `_given_ok` lets `[]`
  through for that row alone; `""` and None stay refused there too.
- `new_agent.py`: `start_text_off` from the body (given, an empty list too) goes into the
  seat preset and into `check_seat`'s check before anything is made.
- `web/src/sheet-model.ts`: `wasOf` sends `[]` for a list row held empty, `""` for a
  withheld text, and a row whose field it doesn't know in `was_rows` alone, in a save and a
  removal; `presetSave` sends `[]` for an emptied `start_text_off` where `sheet.base` gives
  a non-empty list from `[defaults]`; every other emptied list clears as before.
  `START_TEXT_OFF` exported.
- Built bundle `src/moxi_launcher/web/prompt.js` and `build-stamp.txt`, by `npm ci` and
  `npm run build` at the root.
- `README.md`: the two routes, `/api/new-agent`'s `start_text_off`, and a bullet on
  `start_text_off = []` under "Start texts left out". No switches in New agent are written
  of. `CHANGELOG.md`: one entry under Unreleased, naming the side sheet's fault.

No source file beyond the list in the text was needed.

## Tests added and changed

New `tests/test_page_start_count.py` (29 tests, all red at the start commit, which has no
such routes):

- the routes' kinds, gateway, body keys and busy holds;
- the same figures and words as `json_fields` and the printed block, with nothing off and
  with `memory` and `notes` off;
- a folder of its own that isn't there: counted at agents/scout, names and bytes of every
  file under the fence's homes and the work folder unchanged (SQLite's `-wal`/`-shm` left
  out); `../x`, `.hidden`, `a/b` and no identity refused; without projects refused;
- the tool and the place from `[defaults]`, the home folder with `is_home` for none; a
  picked project counted at its root;
- the id: a second call asks no package (a stand-in counts `start_parts` calls); a changed
  launch, an unknown id, an id past `KEEP_S` (fake clock) and one dropped for a ninth each
  ask again and give a new id that counts again without asking; two calls at once in
  threads are both right;
- marked texts in a stand-in preview (launch-route text, tools, skill), in `[defaults]`'
  instructions and in a CLAUDE.md are in no answer and no log record;
- both routes with turns absent and at interface 16, a refusal (bad harness, `off` naming
  `launcher`), a count that raises, a handler that raises (logged by type only), a start
  plan that raises, a broken presets file; `/api/start-texts` asks no package;
- `fixed`, `key`, `is_locked` and `label` for the launcher, a skill, tools, two text rows
  of one name, a file, a `run:` entry, a kind not known, and a launch no start text
  reaches (made-up rows, figures invented, no character-per-token rule written);
- `own`: both scopes, none, a note, not known, a gap, a file with no size, one waiting for
  approval, 6 reasons, a path in the home shortened as the command line does;
- presets read, never written.

Changed or extended older test files:

- `tests/test_page.py`: `ROUTES` and the act set name the two routes (claim widened by the
  two new routes only).
- `tests/test_preset_write.py`: new test, `[]` for `start_text_off` written and read back,
  a seat holding it gets every text while `[defaults]` names `memory`; `[]` for `skills`
  and `add_dir`, `""` and None refused.
- `tests/test_new_agent.py`: new tests, without the key, with names, with `[]`; a list
  naming `launcher` refused before anything is made.
- `tests/test_page_preset.py`: new tests that drive the sheet's own `sheet-model.ts`
  through node against the real `/api/catalog`, `/api/presets`, `/api/form`,
  `/api/preset` and `/api/preset-remove`: a seat with `start_text_off = []` changed,
  renamed and removed (red at the start commit: 400); an emptied `start_text_off` saved
  `[]` over a `[defaults]` list and cleared without one; another emptied list clears.
- `web/test/sheet.test.mjs`: the test that expected `was.skills` to be `""` now expects
  `[]` (its claim changed as the text asks); new tests for `wasOf` in a save and a removal
  and for emptying `start_text_off` with and without a `[defaults]` list.

No test was taken out, loosened or skipped.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- launcher, whole suite in three parts with `-n 4`: a–f 4162 passed, 7 skipped (107 s);
  g–o 2424 passed (79 s); p–z 7470 passed, 2 skipped (200 s; skips: Windows registry,
  Windows-only lookup). Total 14,056 passed, 9 skipped, 0 failed. The first p–z run had one
  failure in my own new test (a float sum `x + 599 + 1` that fell short of `x + 600`); the
  fake clock now starts at 1000.0, and the file passed after that.
- launcher browser tests (`-m browser`, Chromium through a folder of symlinks named for the
  pinned build): 437 passed in 1083 s. They ran here.
- `npm test` in packages/launcher/web: 668 passed, 0 failed.
- `npm run check` at the root after the final build: types and built files match.
- `moxi-dev check --static`: exit 0 (names, refs, ruff, pronouns, machine text, times,
  starts all pass).
- `moxi-dev check --only lint`: launcher's contracts and deptry pass; it fails only on the
  known deptry `_wmi` finding in packages/moxi-dev/tests/test_kit.py.

Five runs under `-n 2` of `tests/test_page_start_count.py` (the threaded test and the
kept-count tests among its 29): 29 passed each time (12.9 s, 9.8 s, 16.3 s, 7.8 s, 7.6 s).

## Choices

- `why` set means `state` `error` with `detail` the sentence, `no-turns` and `old-turns`
  included, so `detail` keeps STANDING's meaning (why, when an error). Minor; forecloses
  nothing.
- `off` naming `launcher` in `/api/start-count` is refused through `start_text.refuse`, the
  rule a launch and its preview already apply. A count can't describe a launch that can't
  exist. Minor.
- `/api/start-texts` with a broken presets file answers `failed` with the refusal's problem
  (its `why` set has no `refused`), not logged. Minor.
- A kept count is reused only for the same `launch` table (compared whole, after a deep
  copy) and `own_folder`. `[defaults]` changed in between is not noticed until the id is
  gone. That is the text's rule. Minor.
- For a no-place launch, `job.placed` is asked first and the home folder is put in the
  request's `cwd` only on `NoPlace`. `api.preview` then resolves the launch there.
- A file with no size and no reason shows `<path>: not known`. `own.reason` is listed only
  where there are no files (as the command line prints it). Gaps come before file lines, in
  the text's order. Minor.
- In `wasOf`, "a row whose field isn't known" applies to rows spelled with no value and no
  items, the only ones whose spelling needs the field; rows with a value are sent as before.
  Minor.
- `start_texts` names come from `start_text.PLAN_HARNESS` with this process's environment,
  as `start_text.warnings` reads the list.

## Deploy steps for the lead

None: no config, setting or store migration. The bundles are rebuilt in the commit.

## Before the local checks

- The build commit's author is set in this sandbox (`Claude <noreply@anthropic.com>`); the
  lead re-commits.
- Not run here: Windows, macOS, Firefox, a count held against a real start.

## The scan

See the push section of the final message for the scan's exit code: it runs over both
commits after this report is committed.
